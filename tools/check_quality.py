"""Mixes pieces with known notes with noise, drums, strings and voices, and compares the report with the number of notes found.

    .venv/bin/python -m pip install mir_eval
    .venv/bin/python tools/check_quality.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["OPEN_PIANO_DATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mir_eval  # noqa: E402
import numpy as np  # noqa: E402
import pretty_midi  # noqa: E402

import pipeline as p  # noqa: E402
import quality  # noqa: E402

SR, SEC = p.SR, 30
NAMES = {0: "C", 3: "Ds", 6: "Fs", 9: "A"}


def samples():
    out = {}
    for f in (ROOT / "static" / "sound").glob("*.mp3"):
        name, o = f.stem[:-1], int(f.stem[-1])
        raw = subprocess.run([p.ffmpeg_exe(), "-v", "error", "-i", str(f), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
        x = np.frombuffer(raw, np.float32)
        out[12 * (o + 1) + next(k for k, v in NAMES.items() if v == name)] = x[np.argmax(np.abs(x) > 0.004):]
    return out


def piano(notes, S):
    y = np.zeros(SR * SEC, np.float32)
    for n in notes:
        k = min(S, key=lambda m: abs(m - n.pitch))
        size = int((n.end - n.start + 0.25) * SR)
        at = np.arange(size) * 2 ** ((n.pitch - k) / 12)
        x = np.interp(at, np.arange(len(S[k])), S[k], right=0) * (n.velocity / 100) ** 1.5
        x[-SR // 5:] *= np.linspace(1, 0, SR // 5)[-len(x):]
        a = int(n.start * SR)
        y[a:a + size] += x[:max(0, len(y) - a)]
    return y / np.abs(y).max() * 0.6


def tone(f, sec, rnd, formants=None):
    t = np.arange(int(sec * SR)) / SR
    ph = 2 * np.pi * np.cumsum(f * (1 + 0.008 * np.sin(2 * np.pi * 5.5 * t))) / SR
    x = np.zeros_like(t)
    for h in range(1, 25):
        if f * h > 8000:
            break
        a = 1 / h if formants is None else sum(np.exp(-((f * h - c) / 180) ** 2) for c in formants) + 0.02
        x += a * np.sin(h * ph + rnd.random() * 6)
    env = np.minimum(1, np.minimum(t / 0.06, (sec - t) / 0.08))
    return x * env


def others(kind, rnd):
    y = np.zeros(SR * SEC)
    if kind == "noise":
        return rnd.standard_normal(len(y))
    if kind == "drums":
        for i in range(int(SEC / 0.25)):
            a = int(i * 0.25 * SR)
            t = np.arange(int(0.2 * SR)) / SR
            x = np.sin(2 * np.pi * 50 * t + 8 * np.exp(-t * 30)) * np.exp(-t * 12) if i % 4 == 0 else rnd.standard_normal(len(t)) * np.exp(-t * (18 if i % 4 == 2 else 60)) * (0.8 if i % 4 == 2 else 0.3)
            y[a:a + len(t)] += x[:len(y) - a]
        return y
    pos = 0.5
    while pos < SEC - 3:
        sec = rnd.uniform(0.6, 2.2) if kind == "strings" else rnd.uniform(0.12, 0.5)
        ps = rnd.choice([55, 59, 62, 64, 67, 71, 74], 3 if kind == "strings" else 1, replace=False)
        for q in ps:
            f = 440 * 2 ** ((q - 69 - (0 if kind == "strings" else 7) + rnd.uniform(-.3, .3) * (kind != "strings")) / 12)
            x = tone(f, sec, rnd, None if kind == "strings" else (rnd.uniform(300, 800), rnd.uniform(900, 2300)))
            y[int(pos * SR):int(pos * SR) + len(x)] += x
        pos += sec + (0 if kind == "strings" else rnd.uniform(0, 0.15))
    return y


def main():
    S, rnd = samples(), np.random.default_rng(3)
    cases = [("piano only", None, 0), ("large hall", "hall", 0), ("noise", "noise", -25), ("strong noise", "noise", -12), ("quiet strings", "strings", -18), ("strings", "strings", 0),
             ("drums", "drums", -3), ("quiet voice", "voice", -15), ("voice", "voice", 0), ("only strings", "strings", 60), ("only voice", "voice", 60), ("only drums", "drums", 60)]
    rows = []
    keys = [a for a in sys.argv[1:] if a[0] != "-"]  # name pieces to check only those
    for key in keys or ("minuet-in-g", "gymnopedie-1", "sonatina-op36-1", "the-entertainer"):
        pm = pretty_midi.PrettyMIDI(str(ROOT / "library" / f"{key}.mid"))
        ref = [n for i in pm.instruments for n in i.notes if n.start < SEC - 1]
        for n in ref:
            n.end = min(n.end, SEC)
        clean = piano(ref, S)
        for name, kind, db in cases:
            y = clean.copy()
            if kind == "hall":
                tail = rnd.standard_normal(2 * SR) * np.exp(-np.arange(2 * SR) / SR * 3.5)
                size = len(y) + len(tail)
                wet = np.fft.irfft(np.fft.rfft(y, size) * np.fft.rfft(tail, size), size)[:len(y)]
                y = y + 0.7 * wet * np.sqrt((y ** 2).mean() / (wet ** 2).mean())
            elif kind:
                o = others(kind, rnd)
                y = y + o * np.sqrt((clean ** 2).mean() / (o ** 2).mean()) * 10 ** (db / 20)
            y = (y / max(1, np.abs(y).max() / 0.9)).astype(np.float32)
            audio = np.stack([y, y], 1)
            with tempfile.TemporaryDirectory() as d:
                est, info = p.transcribe(audio, Path(d) / "x.mid"), None
                got = [n for i in pretty_midi.PrettyMIDI(str(est)).instruments for n in i.notes]
            iv = lambda ns: np.array([[n.start, max(n.end, n.start + .01)] for n in ns]).reshape(-1, 2)
            hz = lambda ns: 440 * 2 ** ((np.array([n.pitch for n in ns], float) - 69) / 12)
            f1 = mir_eval.transcription.precision_recall_f1_overlap(iv(ref), hz(ref), iv(got), hz(got), offset_ratio=None)[2] if got else 0.0
            m = quality.measure(audio, SR, [{"pitch": n.pitch, "start": n.start, "end": n.end, "velocity": n.velocity} for n in got])
            rows.append((name, f1, m))
            if "--raw" in sys.argv:
                print(json.dumps([key, name, f1, m]), flush=True)
            else:
                v = quality.verdict(m)
                print(f"{key:16} {name:15} hits {f1:4.0%}  clarity {v['trust']:3}  {v['sound']}", flush=True)
    for name, *_ in cases:
        r = [(f, m) for n, f, m in rows if n == name]
        print(f"{name:15} F1 {np.mean([f for f, _ in r]):4.0%}  " + "  ".join(f"{k} {np.mean([m[k] for _, m in r]):6.2f} ({min(m[k] for _, m in r):.2f}-{max(m[k] for _, m in r):.2f})" for k in ("explained", "snr", "faint", "short", "density")))
    if "--raw" not in sys.argv:
        f, t = np.array([r[1] for r in rows]), np.array([quality.verdict(r[2])["trust"] for r in rows]) / 100
        print(f"correlation of clarity and hit rate: {np.corrcoef(f, t)[0, 1]:.2f}, highest clarity with under 80% hits: {max([y for x, y in zip(f, t) if x < 0.8], default=0):.0%}")


if __name__ == "__main__":
    main()
