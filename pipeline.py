"""Everything Open Piano: audio -> notes -> hands -> finger numbers. Runs entirely on your own computer."""
import importlib.util
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unicodedata
import time
import uuid
import warnings
from pathlib import Path

import numpy as np
import pretty_midi
import torch

import library
import models
import quality
import score

warnings.filterwarnings("ignore", message=r"(?s).*(use_reentrant|requires_grad).*")  # harmless for inference

BASE_DIR = Path(__file__).parent.resolve()
DATA_DIR = Path(os.environ.get("OPEN_PIANO_DATA", BASE_DIR))  # the tests use their own folder
SONGS_DIR = DATA_DIR / "songs"
IMPORT_DIR = DATA_DIR / "import"
MODEL_DIR = models.FOLDER
SONGS_DIR.mkdir(exist_ok=True)
IMPORT_DIR.mkdir(exist_ok=True)

KEYS = {49: (36, 84), 61: (36, 96), 73: (28, 100), 76: (28, 103), 88: (21, 108)}  # lowest and highest key by keyboard size
AUDIO = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".opus", ".webm", ".mp4", ".aac", ".wma", ".aiff", ".aif"}
MIDI = {".mid", ".midi", ".kar", ".rmi"}
SCORES = {".musicxml", ".xml", ".mxl"}
MAX_MINUTES = 15
SR = 44100
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

_gpu_lock = threading.Lock()
_transkun = None
_finger = None


class PipelineError(RuntimeError):
    """Error with a message that is shown directly in the browser."""


# ---------------------------------------------------------------- Loading audio
def ffmpeg_exe() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def link_source():
    """Optional private source for links: a file local_source.py with fetch(url, folder) -> (file, title).

    This project does not ship one. Without that file the player shows no link field.
    """
    f = BASE_DIR / "local_source.py"
    if not f.exists():
        return None
    spec = importlib.util.spec_from_file_location("local_source", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.fetch


def load_audio(path: Path) -> np.ndarray:
    p = subprocess.run(
        [ffmpeg_exe(), "-v", "error", "-i", str(path), "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
        capture_output=True,
    )
    audio = np.frombuffer(p.stdout, np.float32).reshape(-1, 2)
    if not len(audio):
        why = p.stderr.decode(errors="ignore").lower()
        if path.stat().st_size < 1000:
            raise PipelineError("This file is empty. The download was probably interrupted, please get it again.")
        if "does not contain any stream" in why or "matches no streams" in why:
            raise PipelineError("This file has a picture but no sound.")
        raise PipelineError("This file cannot be read as audio. It may be damaged, copy-protected, or have the wrong ending. Try saving it as MP3 or WAV with another program.")
    if len(audio) < SR:
        raise PipelineError("This recording is shorter than one second.")
    if np.abs(audio).max() < 2e-3:
        raise PipelineError("This recording is silent, or almost. Check the volume where it was recorded and try again.")
    if len(audio) > MAX_MINUTES * 60 * SR:
        raise PipelineError(f"The recording is longer than {MAX_MINUTES} minutes.")
    return audio.copy()


# ---------------------------------------------------------------- Audio -> MIDI
def _load_transkun():
    """Loads Transkun V2 directly. The 'transkun' command needs pkg_resources, which recent setuptools lack."""
    global _transkun
    if _transkun is None:
        import moduleconf
        root = Path(importlib.util.find_spec("transkun").submodule_search_locations[0]) / "pretrained"
        conf = moduleconf.parseFromFile(str(root / "2.0.conf"))["Model"]
        model = conf.module.TransKun(conf=conf.config).to(DEVICE)
        ck = torch.load(root / "2.0.pt", map_location=DEVICE, weights_only=True)
        model.load_state_dict(ck.get("best_state_dict") or ck["state_dict"], strict=False)
        _transkun = model.eval()
    return _transkun


def tuning_cents(audio: np.ndarray) -> float:
    """How many cents is the recording off A4 = 440 Hz? 0 if that cannot be told reliably."""
    mono, size = audio.mean(1), 16384
    window = np.hanning(size)
    lo, hi = int(150 * size / SR), int(1200 * size / SR)
    total = weight = 0.0
    for i in range(0, len(mono) - size, max(size // 2, (len(mono) - size) // 400)):
        mag = np.abs(np.fft.rfft(mono[i:i + size] * window))[lo - 1:hi + 2]
        peak = (mag[1:-1] > mag[:-2]) & (mag[1:-1] >= mag[2:]) & (mag[1:-1] > 0.08 * mag.max())
        k = np.nonzero(peak)[0] + 1
        if mag.max() < 1e-3 or not len(k):
            continue
        a, b, c = (np.log(mag[k + d] + 1e-9) for d in (-1, 0, 1))
        freq = (k + lo - 1 + 0.5 * (a - c) / (a - 2 * b + c)) * SR / size
        w = np.sqrt(mag[k])
        total = total + np.sum(w * np.exp(2j * np.pi * 12 * np.log2(freq / 440)))
        weight += w.sum()
    if not weight or abs(total) / weight < 0.35:
        return 0.0
    return float(np.angle(total) / (2 * np.pi) * 100)


def transcribe(audio: np.ndarray, midi_out: Path) -> Path:
    from transkun.Data import writeMidi
    # The model is trained on standard tuning. Correct detuned recordings first.
    cents, stretch = tuning_cents(audio), 1.0
    if abs(cents) > 8:
        stretch = 2 ** (cents / 1200)
        at = np.arange(int(len(audio) * stretch)) / stretch
        audio = np.stack([np.interp(at, np.arange(len(audio)), audio[:, c]) for c in (0, 1)], 1).astype(np.float32)
    with _gpu_lock, torch.inference_mode():
        model = _load_transkun()
        events = model.transcribe(torch.from_numpy(audio).to(DEVICE), discardSecondHalf=False)
        if DEVICE == "cuda":
            torch.cuda.empty_cache()
    for e in events:
        e.start, e.end = e.start / stretch, e.end / stretch
    writeMidi(events).write(str(midi_out))
    return midi_out


# ---------------------------------------------------------------- Cleaning up notes
def score_to_midi(path: Path, out: Path) -> Path:
    """Sheet music files from MuseScore and others (MusicXML) become MIDI."""
    midi = score.to_midi(path.read_bytes(), path.suffix.lower() == ".mxl")
    if midi is None:
        raise PipelineError("This sheet music file cannot be read. Export it from your notation program as MusicXML or MIDI. A PDF or a photo does not work.")
    out.write_bytes(midi)
    return out


def read_midi(path: Path, from_audio: bool, snap: float = 0.035) -> tuple[list[dict], list[dict]]:
    try:
        pm = pretty_midi.PrettyMIDI(str(path))
    except Exception as exc:
        raise PipelineError("This MIDI file cannot be read. It is probably damaged, or not a MIDI file at all. Please get it again.") from exc
    tracks = [i for i in pm.instruments if not i.is_drum and i.notes]
    raw, cc = [], []
    for ti, inst in enumerate(tracks):
        cc += [(c.time, c.value >= 64) for c in inst.control_changes if c.number == 64]
        for n in inst.notes:
            if not 21 <= n.pitch <= 108:
                continue
            raw.append({"pitch": int(n.pitch), "start": float(n.start), "end": float(n.end),
                        "velocity": int(n.velocity), "track": ti if len(tracks) == 2 else -1})
            if not from_audio:  # position and length in quarter notes, for the sheet music
                a, b = pm.time_to_tick(n.start) / pm.resolution, pm.time_to_tick(n.end) / pm.resolution
                raw[-1].update(q=round(float(a), 4), d=round(float(max(0.04, b - a)), 4))
    if from_audio and raw:
        # Ghost notes from the model: extremely quiet compared to the piece, or extremely short
        floor = min(22.0, 0.35 * float(np.median([n["velocity"] for n in raw])))
        raw = [n for n in raw if n["velocity"] >= floor and n["end"] - n["start"] >= 0.03]
    if not raw:
        raise PipelineError("No piano was found in this recording. Look for a version where a piano plays alone, a so-called piano cover." if from_audio
                            else "This MIDI file has no notes for a piano, only drums or nothing at all.")
    raw.sort(key=lambda n: (n["start"], n["pitch"]))

    # Move nearly simultaneous notes to the same time, so that a chord counts as one grip
    clusters: list[list[dict]] = []
    for n in raw:
        if clusters and n["start"] - clusters[-1][0]["start"] <= snap:
            clusters[-1].append(n)
        else:
            clusters.append([n])
    notes = []
    for cl in clusters:
        t = sum(n["start"] for n in cl) / len(cl)
        best: dict[int, dict] = {}
        for n in cl:
            if n["pitch"] not in best or n["velocity"] > best[n["pitch"]]["velocity"]:
                best[n["pitch"]] = n
        for n in sorted(best.values(), key=lambda n: n["pitch"]):
            n["start"], n["end"] = t, max(t + 0.08, n["end"])
            notes.append(n)

    offset = notes[0]["start"] - 1.5
    for i, n in enumerate(notes):
        n["id"] = i
        n["start"], n["end"] = round(n["start"] - offset, 4), round(n["end"] - offset, 4)
    pedals, down = [], None
    for t, on in sorted(cc):
        t = max(0.0, t - offset)
        if on and down is None:
            down = t
        elif not on and down is not None:
            if t > down + 0.05:
                pedals.append({"start": round(down, 4), "end": round(t, 4)})
            down = None
    return notes, pedals


def read_meter(path: Path, notes: list[dict]) -> dict:
    """Bars and key of a MIDI file. Files that were played in freely have no usable grid, there it is estimated."""
    on_grid = sum(min(abs(n["q"] * k - round(n["q"] * k)) / k for k in (8, 6)) < 0.012 for n in notes) / len(notes)
    if on_grid < 0.85:
        return score.add_grid(notes)
    pm = pretty_midi.PrettyMIDI(str(path))
    beat = lambda t: float(pm.time_to_tick(t) / pm.resolution)
    bars = [[beat(s.time), int(s.numerator), int(s.denominator)] for s in pm.time_signature_changes] or [[0, 4, 4]]
    bars[0][0] = 0
    meter = {"bars": bars, "pickup": 0, "exact": True}
    if pm.key_signature_changes:
        k = pm.key_signature_changes[0].key_number
        f = ((k % 12 + (3 if k >= 12 else 0)) * 7) % 12
        meter.update(key=f - 12 if f > 6 else f, minor=k >= 12)
    return meter


# ---------------------------------------------------------------- Left / right hand
HAND = dict(span=6.0, held=0.58, move=0.42, cross=3.0, prior=0.2, idle=0.74, mid=63.0, jump=0.29, win=0.59)


def split_hands(notes: list[dict], beam: int = 24) -> None:
    """Finds the cheapest split over the whole piece: span, travel, held notes, crossings."""
    w = HAND
    clusters: list[list[dict]] = []
    for n in notes:
        if clusters and n["start"] - clusters[-1][0]["start"] <= 0.012:
            clusters[-1].append(n)
        else:
            clusters.append([n])
    # State: cost, left (center, last time, held notes), right (...), path
    states = [(0.0, (48.0, -9.0, ()), (67.0, -9.0, ()), None)]
    for c in clusters:
        c.sort(key=lambda n: n["pitch"])
        t, ps, m = c[0]["start"], [n["pitch"] for n in c], len(c)
        static = []
        for k in range(m + 1):
            x = 0.0
            for left, a in ((True, ps[:k]), (False, ps[k:])):
                if not a:
                    continue
                s = a[-1] - a[0]
                if s > 12:
                    x += w["span"] * (s - 12) + (25 if s > 16 else 0)
                x += 15 * max(0, len(a) - 5)
                x += w["prior"] * sum(max(0, p - w["mid"]) if left else max(0, w["mid"] - p) for p in a)
            static.append(x)
        nxt = []
        for cost, left_s, right_s, path in states:
            for k in range(m + 1):
                x, new = cost + static[k], []
                for s, group in ((left_s, c[:k]), (right_s, c[k:])):
                    mid, last, held = s
                    if not group:
                        if t - last > 1.5:
                            x += w["idle"]
                        new.append(s)
                        continue
                    a = [n["pitch"] for n in group]
                    h = [q for q in held if q[1] > t + 0.06 and q[0] not in a]
                    if h:
                        lo, hi = min(a[0], min(q[0] for q in h)), max(a[-1], max(q[0] for q in h))
                        if hi - lo > 12:
                            x += min(10.0, w["held"] * (hi - lo - 12))
                    cen = (a[0] + a[-1]) / 2
                    d = abs(cen - mid)
                    x += w["move"] * d + w["jump"] * max(0, d - 9)
                    new.append((cen, t, tuple(h) + tuple((n["pitch"], n["end"]) for n in group)))
                (lm, lt, lh), (rm, rt, rh) = new
                top = max((q[0] for q in lh if q[1] > t - w["win"]), default=lm)
                bot = min((q[0] for q in rh if q[1] > t - w["win"]), default=rm)
                if top >= bot and t - lt < 1.5 and t - rt < 1.5:
                    x += w["cross"] * min(6, top - bot + 1) * 0.5
                nxt.append((x, new[0], new[1], (path, k)))
        nxt.sort(key=lambda s: s[0])
        states, seen = [], set()
        for s in nxt:
            key = (s[1][0], s[1][1], s[2][0], s[2][1])
            if key not in seen:
                seen.add(key)
                states.append(s)
                if len(states) >= beam:
                    break
    path = states[0][3]
    for c in reversed(clusters):
        path, k = path
        for i, n in enumerate(c):
            n["hand"] = "L" if i < k else "R"


def assign_hands(notes: list[dict], split: int | None) -> None:
    if split is not None:
        for n in notes:
            n["hand"] = "L" if n["pitch"] < split else "R"
        return
    a = [n["pitch"] for n in notes if n["track"] == 0]
    b = [n["pitch"] for n in notes if n["track"] == 1]
    if a and b:  # MIDI with two tracks: the higher track is the right hand
        right = 0 if sum(a) / len(a) >= sum(b) / len(b) else 1
        for n in notes:
            n["hand"] = "R" if n["track"] == right else "L"
        return
    split_hands(notes)


def fit_to_keyboard(notes: list[dict], size: int = 61) -> tuple[list[dict], int]:
    """Moves notes outside the keyboard in by octaves. Otherwise the player would wait for them forever."""
    low, high = KEYS.get(size, KEYS[61])
    moved = 0
    for n in notes:
        p = n["pitch"]
        while p < low:
            p += 12
        while p > high:
            p -= 12
        if p != n["pitch"]:
            n["pitch"], n["moved"] = p, True
            moved += 1
    out: list[dict] = []
    at: dict[tuple, dict] = {}
    last: dict[int, dict] = {}
    for n in sorted(notes, key=lambda n: (n["start"], n["pitch"], n.get("moved", False))):
        key = (n["start"], n["pitch"])
        if key in at:
            at[key]["end"] = max(at[key]["end"], n["end"])
            continue
        prev = last.get(n["pitch"])
        if prev and prev["end"] > n["start"] - 0.03:
            prev["end"] = round(max(prev["start"] + 0.05, n["start"] - 0.03), 4)
        at[key] = last[n["pitch"]] = n
        out.append(n)
    return out, moved


# ---------------------------------------------------------------- Finger numbers
MAX_SPAN = {(1, 2): 10, (1, 3): 12, (1, 4): 14, (1, 5): 16, (2, 3): 5, (2, 4): 7,
            (2, 5): 10, (3, 4): 4, (3, 5): 7, (4, 5): 5}


def _load_finger_model():
    global _finger
    if _finger is None:
        models.download()
        sys.path.insert(0, str(MODEL_DIR))
        import inference
        inference.PROJECT_ROOT = MODEL_DIR
        _finger = (inference, {"L": inference.load_model("left"), "R": inference.load_model("right")})
    return _finger


def _chord_options(chord: list[dict], hand: str, busy: set[int]) -> list[tuple]:
    """All playable finger combinations for a grip, from the lowest to the highest note."""
    m = len(chord)
    combos = [c if hand == "R" else c[::-1] for c in itertools.combinations(range(1, 6), m)]
    fits = lambda c: all(not n.get("locked") or n["finger"] == f for n, f in zip(chord, c))
    reach = lambda c: all(chord[j + 1]["pitch"] - chord[j]["pitch"] <= MAX_SPAN[tuple(sorted((c[j], c[j + 1])))]
                          for j in range(m - 1))
    free = lambda c: not busy & {f for n, f in zip(chord, c) if not n.get("locked")}
    for rules in ((fits, reach, free), (fits, reach), (fits,)):
        ok = [c for c in combos if all(r(c) for r in rules)]
        if ok:
            return ok
    return []


def predict_fingers(notes: list[dict], beam: int = 8) -> None:
    """Plans the fingers on a single thread. The model is tiny, more threads mostly wait for each other."""
    threads = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        _plan_fingers(notes, beam)
    finally:
        torch.set_num_threads(threads)


def _plan_fingers(notes: list[dict], beam: int) -> None:
    """lumikey model plus grip rules (no finger twice, no twisted chords, no impossible spans).

    Follows several candidates in parallel and takes the most likely one overall instead of deciding
    note by note. That avoids hand shifts that only cause trouble later.
    """
    inf, models = _load_finger_model()
    for hand in "LR":
        seq = sorted((n for n in notes if n["hand"] == hand), key=lambda n: (n["start"], n["pitch"]))
        # State: (log probability, last key per finger, time since release, sounds until, grips, path)
        states = [(0.0, (-1.0,) * 5, (float("inf"),) * 5, (-1.0,) * 5, (), None)]
        j = 0
        for i, n in enumerate(seq):
            t = n["start"]
            chord = [q for q in seq[i:i + 10] if q["start"] == t] if i == 0 or seq[i - 1]["start"] != t else None
            j = 0 if chord else j + 1
            ahead = [{"midi": q["pitch"], "time_until": (q["start"] - t) * 1000,
                      "finger": q["finger"] - 1 if q.get("locked") else None} for q in seq[i + 1:i + 21]]
            tok = np.stack([inf.build_tokens(n["pitch"], s[1], s[2], ahead) for s in states])
            with torch.inference_mode():
                logp = torch.log_softmax(models[hand](torch.from_numpy(tok)), -1).tolist()
            dt = seq[i + 1]["start"] - t if i + 1 < len(seq) else 0.0
            nxt = []
            for s, lp in zip(states, logp):
                opts = s[4]
                if chord:
                    opts = _chord_options(chord, hand, {f + 1 for f in range(5) if s[3][f] > t + 0.06})
                fingers = [n["finger"]] if n.get("locked") else ({c[j] for c in opts if len(c) > j} or range(1, 6))
                for f in fingers:
                    midi, rel, until = list(s[1]), list(s[2]), list(s[3])
                    midi[f - 1], rel[f - 1], until[f - 1] = n["pitch"], -max(0.05, n["end"] - t), n["end"]
                    rel = tuple(x + dt for x in rel)
                    keep = tuple(c for c in opts if len(c) > j and c[j] == f)
                    nxt.append((s[0] + lp[f - 1], tuple(midi), rel, tuple(until), keep, (s[5], f)))
            nxt.sort(key=lambda s: -s[0])
            states = nxt[:beam]
        path = states[0][5]
        for n in reversed(seq):
            path, f = path
            n["finger"] = f


# ---------------------------------------------------------------- Building and saving songs
def song_dir(song_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9_]+", song_id):
        raise PipelineError("Unknown song.")
    return SONGS_DIR / song_id


def build(song: dict) -> dict:
    """Recomputes everything from the raw notes, the options and your corrections."""
    opt, locks = song["options"], song["locks"]
    if "meter" not in song:  # recordings, and songs from older versions
        song["meter"] = score.add_grid(song["raw"])
    notes = [dict(n) for n in song["raw"]]
    assign_hands(notes, opt["split"])
    for n in notes:
        n["pitch"] += opt["transpose"]
        lock = locks.get(str(n["id"]), {})
        if "hand" in lock:
            n["hand"], n["hand_locked"] = lock["hand"], True
        if "finger" in lock:
            n["finger"], n["locked"] = lock["finger"], True
    notes, moved = fit_to_keyboard(notes, opt.get("keys", 61))
    predict_fingers(notes)
    for n in notes:
        n.pop("track", None)
    song.update(notes=notes, moved=moved, note_count=len(notes),
                duration=round(max(n["end"] for n in notes) + 1.5, 3))
    save(song)
    return song


def save(song: dict) -> None:
    d = song_dir(song["id"])
    d.mkdir(exist_ok=True)
    tmp = d / f"song_{uuid.uuid4().hex[:8]}.tmp"
    tmp.write_text(json.dumps(song), encoding="utf-8")
    for i in range(40):  # Windows refuses while someone else is reading the file
        try:
            tmp.replace(d / "song.json")
            break
        except PermissionError:
            if i == 39:
                tmp.unlink()
                raise
            time.sleep(0.05)
    pm = pretty_midi.PrettyMIDI()
    for hand, name in (("R", "Right hand"), ("L", "Left hand")):
        inst = pretty_midi.Instrument(0, name=name)
        inst.notes = [pretty_midi.Note(n["velocity"], n["pitch"], n["start"], n["end"])
                      for n in song["notes"] if n["hand"] == hand]
        for p in song["pedals"]:
            inst.control_changes += [pretty_midi.ControlChange(64, 127, p["start"]),
                                     pretty_midi.ControlChange(64, 0, p["end"])]
        pm.instruments.append(inst)
    pm.write(str(d / "notes.mid"))


def load(song_id: str) -> dict:
    f = song_dir(song_id) / "song.json"
    if not f.exists():
        raise PipelineError("Song not found.")
    return json.loads(f.read_text(encoding="utf-8"))


def new_song(midi: Path, title: str, source: str, from_audio: bool) -> dict:
    notes, pedals = read_midi(midi, from_audio)
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_title).strip("_")[:40] or "song"
    song = {"id": f"{slug}_{uuid.uuid4().hex[:6]}", "title": title[:120], "source": source, "raw": notes,
            "pedals": pedals, "options": {"split": None, "transpose": 0}, "locks": {}, "added": int(time.time())}
    if not from_audio:
        song["meter"] = read_meter(midi, notes)
    return build(song)


def library_song(key: str) -> dict:
    """Opens a piece or an exercise. The first time it is worked out and saved, so corrections and progress stay."""
    song_id = "lib_" + key.replace("-", "_")
    if (SONGS_DIR / song_id / "song.json").exists():
        return load(song_id)
    song = {"id": song_id, "source": "Library", "library": key, "pedals": [], "options": {"split": None, "transpose": 0}, "locks": {}}
    if key in library.EXERCISES:
        raw, meter, locks = library.exercise_notes(key)
        return build(song | {"title": library.EXERCISES[key]["title"], "raw": raw, "meter": meter, "locks": locks})
    if key not in library.PIECES:
        raise PipelineError("Not in the library.")
    piece = library.PIECES[key]
    notes, pedals = read_midi(library.FOLDER / f"{key}.mid", from_audio=False)
    meter = read_meter(library.FOLDER / f"{key}.mid", notes) | {"pickup": piece["pickup"], "key": piece["fifths"], "minor": piece["minor"]}
    return build(song | {"title": piece["title"], "composer": piece["composer"], "raw": notes, "pedals": pedals, "meter": meter})


def import_song(progress, url: str = "", file: Path | None = None, title: str = "") -> dict:
    """progress(text, percent) reports the state to the browser."""
    tmp = SONGS_DIR / f"tmp_{uuid.uuid4().hex[:8]}"
    tmp.mkdir()
    try:
        if file is not None and file.suffix.lower() in MIDI | SCORES:
            progress("Working out hands and finger numbers ...", 60)
            mid = score_to_midi(file, tmp / "score.mid") if file.suffix.lower() in SCORES else file
            return new_song(mid, title or file.stem, "File", from_audio=False)
        if file is None:
            fetch = link_source()
            if fetch is None:
                raise PipelineError("No source for links is set up. Please open a file.")
            progress("Fetching audio ...", 10)
            try:
                file, link_title = fetch(url, tmp)
            except Exception as exc:
                raise PipelineError(f"The link could not be fetched: {exc}"[:400]) from exc
            title = title or link_title
        progress("Reading audio ...", 25)
        audio = load_audio(file)
        where = "graphics card" if DEVICE == "cuda" else "processor, this takes longer"
        progress(f"Finding notes ({where}) ...", 35)
        mid = transcribe(audio, tmp / "raw.mid")
        progress("Checking how clear the recording was ...", 78)
        found = [{"pitch": n.pitch, "start": n.start, "end": n.end, "velocity": n.velocity} for i in pretty_midi.PrettyMIDI(str(mid)).instruments for n in i.notes]
        report = quality.verdict(quality.measure(audio, SR, found, tuning_cents(audio))) if found else None
        progress("Working out hands and finger numbers ...", 85)
        song = new_song(mid, title or file.stem, url or "File", from_audio=True)
        song["analysis"] = report
        save(song)
        return song
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
