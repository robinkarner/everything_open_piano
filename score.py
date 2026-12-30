"""Turns the notes of a song into sheet music: notes -> MusicXML -> SVG (engraved by Verovio).

MIDI files and the library carry an exact grid, so their sheet music is exact too. Recordings have no bar lines.
There, beats, meter and key are estimated, so the sheet is a readable draft.
"""
import bisect
import re
import threading
from xml.sax.saxutils import escape

import numpy as np

DIV = 24  # ticks per quarter note: 32nds are 3, triplet 16ths are 4
TYPES = {96: ("whole", 0), 72: ("half", 1), 48: ("half", 0), 36: ("quarter", 1), 24: ("quarter", 0),
         18: ("eighth", 1), 12: ("eighth", 0), 6: ("16th", 0), 3: ("32nd", 0)}
TRIPLET = {16: ("quarter", 0), 8: ("eighth", 0), 4: ("16th", 0)}
FLAGS = {"eighth": 1, "16th": 2, "32nd": 3}
_lock = threading.Lock()
_kit = None


# ---------------------------------------------------------------- Beats, meter and key of a recording
def estimate_beats(notes: list[dict]) -> list[float]:
    """Beat times that cover the whole piece. Follows slow tempo changes."""
    at: dict[float, float] = {}
    for n in notes:
        at[n["start"]] = at.get(n["start"], 0) + 0.5 + n["velocity"] / 127 + (0.6 if n["pitch"] < 55 else 0)
    times = np.array(sorted(at))
    w = np.array([at[t] for t in times])
    if len(times) < 4:
        return list(np.arange(0, times[-1] + 2, 0.6))
    step = 0.01
    env = np.zeros(int(times[-1] / step) + 60)
    for t, x in zip(times, w):
        i = int(round(t / step))
        for d in range(-4, 5):
            if 0 <= i + d < len(env):
                env[i + d] += x * np.exp(-(d / 2.0) ** 2)
    ac = [float(np.dot(env[:-lag], env[lag:])) * np.exp(-0.5 * (np.log2(lag * step / 0.62) / 0.75) ** 2) for lag in range(30, 125)]
    period = 30 + int(np.argmax(ac))
    lo, hi = int(period * 0.7), int(period * 1.4)
    pen = np.array([-6.0 * np.log(lag / period) ** 2 * 12 for lag in range(lo, hi)])
    score, back = env.copy(), np.full(len(env), -1)
    for i in range(lo, len(env)):
        lags = np.arange(lo, min(hi, i + 1))
        c = score[i - lags] + pen[:len(lags)]
        k = int(np.argmax(c))
        if c[k] > 0:
            score[i], back[i] = env[i] + c[k], i - lags[k]
    i = len(env) - period + int(np.argmax(score[-period:]))
    beats = []
    while i >= 0:
        beats.append(i * step)
        i = back[i]
    beats.reverse()
    p = period * step
    while beats[0] > times[0] + 0.05:
        beats.insert(0, beats[0] - p)
    while beats[-1] < max(n["end"] for n in notes) + p:
        beats.append(beats[-1] + p)
    return beats


def estimate_key(notes: list[dict]) -> tuple[int, bool]:
    """(sharps or minus flats, minor?) from the pitch classes, after Krumhansl."""
    major = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
    minor = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
    h = np.zeros(12)
    for n in notes:
        h[n["pitch"] % 12] += min(2.0, n["end"] - n["start"])
    best = max(((np.corrcoef(np.roll(prof, k), h)[0, 1], k, m) for k in range(12) for m, prof in ((False, major), (True, minor))),
               key=lambda x: x[0])
    k = (best[1] + (3 if best[2] else 0)) % 12
    f = (k * 7) % 12
    return (f - 12 if f > 6 else f), best[2]


def add_grid(notes: list[dict]) -> dict:
    """Writes q (start) and d (length) in quarter notes into notes without a grid, and returns the meter."""
    beats = estimate_beats(notes)
    idx = np.arange(len(beats))
    for n in notes:
        a, b = np.interp([n["start"], n["end"]], beats, idx)
        n["q"], n["d"] = round(float(a), 4), round(float(max(0.1, b - a)), 4)

    def accent(num, shift):
        on = [n for n in notes if abs(n["q"] - round(n["q"])) < 0.2 and (round(n["q"]) - shift) % num == 0]
        low = sum(1.5 if n["pitch"] < 52 else 0.4 for n in on) + sum(min(n["d"], 4) * 0.25 for n in on)
        return low / (len(beats) / num)
    num, shift = max(((m, s) for m in (4, 3) for s in range(m)), key=lambda x: accent(*x) * (1.06 if x[0] == 4 else 1))
    return {"bars": [[0, num, 4]], "pickup": float(shift), "exact": False}


# ---------------------------------------------------------------- Rhythm
def _snap(notes: list[dict], exact: bool) -> list[dict]:
    """Moves every note to the simplest grid that fits its beat."""
    beats: dict[int, list] = {}
    for n in notes:
        beats.setdefault(int(np.floor(n["q"] + (0.02 if exact else 0.12))), []).append(n)
    steps = ((12, 0), (6, 0.2), (8, 0.35), (3, 0.6), (4, 0.7)) if exact else ((12, 0), (6, 1.1), (8, 1.5))
    out = []
    for b, group in beats.items():
        pos = [(n["q"] - b) * DIV for n in group]
        step = min(steps, key=lambda s: sum(abs(x - s[0] * round(x / s[0])) for x in pos) / len(pos) + s[1])[0]
        for n, x in zip(group, pos):
            m = dict(n)
            m["t"] = b * DIV + step * round(x / step)
            m["len"] = n["d"] * DIV
            m["step"] = step
            m["grace"] = exact and n["d"] < 0.13 and abs(n["q"] * 8 - round(n["q"] * 8)) > 0.05  # LilyPond steals time for grace notes
            out.append(m)
    return out


def _voices(notes: list[dict], exact: bool) -> list[list[dict]]:
    """Up to two voices per hand. A second one only appears when a note is held under or over others."""
    groups: dict[int, list] = {}
    for n in notes:
        groups.setdefault(n["t"], []).append(n)
    ts = sorted(groups)
    voices: list[list[dict]] = [[], []]
    for i, t in enumerate(ts):
        gap = (ts[i + 1] - t) if i + 1 < len(ts) else 4 * DIV
        short, long = [], []
        for n in groups[t]:
            fine = 3 if n["step"] in (3, 6, 12) else 4
            d = max(fine, fine * round(n["len"] / fine))
            if exact and 0 < gap - d <= 3:
                d = gap
            if not exact:
                reach = bisect.bisect_left(ts, t + n["len"] * 0.85) - i
                held = reach >= 3 and n["len"] >= 1.5 * DIV
                d = max(fine, 6 * round(n["len"] / 6)) if held else gap if gap - n["len"] < 0.75 * DIV else max(6, 6 * round(n["len"] / 6))
                d = min(d, 8 * DIV)
            (long if d > gap else short).append((n, d))
        parts = []
        for part in (short, long):
            by: dict[int, list] = {}
            for n, d in part:
                by.setdefault(d, []).append(n)
            parts += [{"t": t, "d": d, "notes": ns} for d, ns in by.items()]
        while len(parts) > 2:  # one hand, two voices: join the two most similar lengths
            parts.sort(key=lambda p: p["d"])
            a = parts.pop(0)
            parts[0]["notes"] += a["notes"]
            parts[0]["d"] = a["d"]
        parts.sort(key=lambda p: -np.mean([n["pitch"] for n in p["notes"]]))
        free = [v for v in (0, 1) if not voices[v] or voices[v][-1]["t"] + voices[v][-1]["d"] <= t]
        if len(parts) == 1:
            if len(free) == 2 and parts[0]["d"] > gap and i + 1 < len(ts):  # held while others move on: leave them their side
                above = np.mean([n["pitch"] for n in groups[ts[i + 1]]]) > np.mean([n["pitch"] for n in parts[0]["notes"]])
                free = [1] if above else [0]
            v = free[0] if free else min((0, 1), key=lambda v: voices[v][-1]["t"] + voices[v][-1]["d"])
            order = [v]
        else:
            order = [0, 1]
        for v, p in zip(order, parts):
            if voices[v] and voices[v][-1]["t"] + voices[v][-1]["d"] > t:
                voices[v][-1]["d"] = t - voices[v][-1]["t"]
            voices[v].append(p)
    return [v for v in voices if v]


def _split(pos: int, dur: int, beat: int, bar: int) -> list[tuple[int, int, str, int, bool]]:
    """Cuts a length into notes that show the beat. Returns (position, ticks, type, dots, triplet)."""
    out = []
    while dur > 0:
        off = pos % beat
        if beat == 24 and (pos % 3 or dur % 3 and off + dur < beat or (off % 8 == 0 and off % 3)):
            room = min(dur, beat - off)
            d = next((v for v in (16, 8, 4) if v <= room), None)
            if d is None:
                break
            out.append((pos, d, *TRIPLET[d], True))
        else:
            d = 3
            for v in (96, 72, 48, 36, 24, 18, 12, 6, 3):
                if v > dur:
                    continue
                if beat == 36:
                    good = v <= 36 - off if off else v in (72, 36, 24, 18, 12, 6, 3)
                elif v >= 48:
                    good = off == 0 and (pos % 48 == 0 or bar == 72)
                elif v in (36, 24):
                    good = off == 0 or (v == 24 and off == 12 and pos % 48 != 36)
                else:
                    good = v <= 24 - off and pos % (3 if v == 3 else 6) == 0
                if good:
                    d = v
                    break
            if dur < 3:
                break
            out.append((pos, d, *TYPES[d], False))
        pos, dur = pos + d, dur - d
    return out


def _rests(pos: int, dur: int, beat: int, bar: int) -> list[tuple[int, int, str, int, bool]]:
    """Like _split, but rests never hide a beat."""
    if pos % 3 or dur % 3:
        return _split(pos, dur, beat, bar)
    out = []
    while dur > 0:
        sizes = (36, 12, 6, 3) if beat == 36 else (24, 12, 6, 3) if bar == 72 else (48, 24, 12, 6, 3)
        d = next(v for v in sizes if v <= dur and pos % v == 0)
        out.append((pos, d, *TYPES[d], False))
        pos, dur = pos + d, dur - d
    return out


# ---------------------------------------------------------------- MusicXML
def _spell(pitch: int, fifths: int, minor: bool) -> tuple[str, int, int]:
    """Letter, sharps (+) or flats (-), octave. Picks the name that is closest to the key."""
    lo = fifths - (2 if minor else 3)
    line = next(p for p in range(lo, lo + 12) if (p * 7) % 12 == pitch % 12)
    step, alter = "FCGDAEB"[(line + 1) % 7], (line + 1) // 7
    return step, alter, (pitch - alter) // 12 - 1


def _beams(items: list[dict], beat: int, bar: int) -> None:
    """Joins flags within a beat, and plain eighths over half a bar."""
    runs, run = [], []
    for it in items:
        can = it["notes"] and it["type"] in FLAGS
        if run and (not can or it["pos"] // beat != run[-1]["pos"] // beat):
            runs.append(run)
            run = []
        if can:
            run.append(it)
    if run:
        runs.append(run)
    wide = 72 if bar == 72 else 48
    merged: list[list[dict]] = []
    plain = lambda r: beat == 24 and len(r) == 2 and all(i["type"] == "eighth" and not i["dots"] and not i["trip"] for i in r)
    for r in runs:
        if merged and plain(r) and all(plain(merged[-1][k:k + 2]) for k in range(0, len(merged[-1]), 2)) \
                and merged[-1][-1]["pos"] + 12 == r[0]["pos"] and merged[-1][0]["pos"] // wide == r[0]["pos"] // wide:
            merged[-1] += r
        else:
            merged.append(list(r))
    for r in merged:
        if len(r) < 2:
            continue
        n = [FLAGS[i["type"]] for i in r]
        for k, it in enumerate(r):
            for lv in range(1, n[k] + 1):
                left, right = k > 0 and n[k - 1] >= lv, k + 1 < len(r) and n[k + 1] >= lv
                it["beams"].append((lv, "continue" if left and right else "begin" if right else "end" if left else "backward hook" if k else "forward hook"))


def to_musicxml(song: dict) -> str:
    meter = song.get("meter") or {"bars": [[0, 4, 4]], "pickup": 0, "exact": False}
    exact, notes = meter["exact"], _snap(song["notes"], meter["exact"])
    shift = song["options"]["transpose"]
    if meter.get("key") is not None:
        fifths, minor = meter["key"], meter.get("minor", False)
        fifths = (fifths + shift * 7 + 5) % 12 - 5 if shift else fifths
    else:
        fifths, minor = estimate_key(song["notes"])
    end = max(n["t"] + max(3, n["len"] if exact else 3) for n in notes)
    bars, t, pickup = [], 0, round(meter["pickup"] * DIV)  # (start, length, num, den)
    sigs = sorted(meter["bars"])
    cur = sigs[0]
    size = lambda s: s[1] * 4 * DIV // s[2]
    if not exact and song["options"].get("meter"):
        cur = [0, song["options"]["meter"], 4]
        sigs = [cur]
    if not exact:
        pickup = (pickup + song["options"].get("shift", 0) * DIV) % (cur[1] * DIV)
    if pickup:
        bars.append((pickup - size(cur), size(cur), cur[1], cur[2]))
        t = pickup
    while t < end - 1:
        cur = [s for s in sigs if s[0] * DIV <= t + 1][-1]
        bars.append((t, size(cur), cur[1], cur[2]))
        t += size(cur)
    starts = [b[0] for b in bars]

    # cells[bar][staff][voice] = list of items
    cells = [[[[], []], [[], []]] for _ in bars]
    grace: dict[tuple, list] = {}
    for staff, hand in enumerate("RL"):
        mine = [n for n in notes if n["hand"] == hand]
        real = [n for n in mine if not n["grace"]]
        for g in (n for n in mine if n["grace"]):
            nxt = next((n["t"] for n in real if n["t"] >= g["t"]), None)
            if nxt is not None:
                grace.setdefault((staff, nxt), []).append(g)
        for v, line in enumerate(_voices(real, exact)):
            for ev in line:
                t, left, first = ev["t"], ev["d"], True
                while left > 0:
                    b = max(0, bisect.bisect_right(starts, t) - 1)
                    b0, blen, num, den = bars[b]
                    part = min(left, b0 + blen - t)
                    if part <= 0:
                        break
                    beat = 36 if den == 8 and num % 3 == 0 else 24
                    pieces = _split(t - b0, part, beat, blen)
                    for k, (pos, d, typ, dots, trip) in enumerate(pieces):
                        more = k + 1 < len(pieces) or (left > part and b + 1 < len(bars))
                        cells[b][staff][v].append(dict(pos=pos, d=d, type=typ, dots=dots, trip=trip, notes=ev["notes"], first=first,
                                                       tie_in=not first, tie_out=more, beams=[], t=ev["t"]))
                        first = False
                    t, left = t + part, left - part
                    if b + 1 >= len(bars):
                        break

    clefs, now = [], ["G", "F"]
    for b in range(len(bars)):
        for staff in (0, 1):
            ps = [n["pitch"] for v in cells[b][staff] for it in v for n in it["notes"]]
            if ps:
                mean = np.mean(ps)
                if staff == 0:
                    hi = mean >= 57 if now[0] == "F" else mean >= 52
                else:
                    hi = mean >= 64 and min(ps) >= 57 if now[1] == "F" else mean >= 60 and min(ps) >= 53
                now[staff] = "G" if hi else "F"
        clefs.append(tuple(now))

    x = ['<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
         '"http://www.musicxml.org/dtds/partwise.dtd">\n<score-partwise version="4.0">'
         f'<work><work-title>{escape(song["title"])}</work-title></work>'
         f'<identification><creator type="composer">{escape(song.get("composer", ""))}</creator>'
         '<encoding><software>Everything Open Piano</software></encoding></identification>'
         '<part-list><score-part id="P1"><part-name print-object="no">Piano</part-name></score-part></part-list><part id="P1">']
    for b, (b0, blen, num, den) in enumerate(bars):
        beat = 36 if den == 8 and num % 3 == 0 else 24
        up = b == 0 and pickup
        x.append(f'<measure number="{b if pickup else b + 1}"{" implicit=" + chr(34) + "yes" + chr(34) if up else ""}>')
        attrs = ""
        if b == 0:
            attrs += f'<divisions>{DIV}</divisions><key><fifths>{fifths}</fifths><mode>{"minor" if minor else "major"}</mode></key>'
        if b == 0 or bars[b - 1][2:] != (num, den):
            attrs += f'<time><beats>{num}</beats><beat-type>{den}</beat-type></time>'
        if b == 0:
            attrs += "<staves>2</staves>"
        for staff in (0, 1):
            if b == 0 or clefs[b][staff] != clefs[b - 1][staff]:
                c = clefs[b][staff]
                attrs += f'<clef number="{staff + 1}"><sign>{c}</sign><line>{2 if c == "G" else 4}</line></clef>'
        if attrs:
            x.append(f"<attributes>{attrs}</attributes>")
        begin = blen - pickup if up else 0
        written = 0
        for staff in (0, 1):
            seen: dict[tuple, int] = {}
            letters = {s: (1 if fifths > 0 and "FCGDAEB".index(s) < fifths else -1 if fifths < 0 and "BEADGCF".index(s) < -fifths else 0) for s in "ABCDEFG"}
            lines = [v for v in cells[b][staff] if v] or [[]]
            if len(lines) == 2:
                mean = [np.mean([n["pitch"] for it in v for n in it["notes"]]) for v in lines]
                if mean[0] < mean[1] and not any(it["tie_in"] or it["tie_out"] for v in lines for it in v):
                    lines.reverse()
            filled = []
            for line in lines:  # fill the gaps with rests
                items, pos = [], begin
                for it in line + [None]:
                    to = it["pos"] if it else blen
                    if to > pos:
                        if pos == 0 and to == blen:
                            items.append(dict(pos=0, d=blen, type=None, dots=0, trip=False, notes=[], beams=[]))
                        else:
                            items += [dict(pos=p, d=d, type=ty, dots=do, trip=tr, notes=[], beams=[]) for p, d, ty, do, tr in _rests(pos, to - pos, beat, blen)]
                    if it:
                        items.append(it)
                        pos = it["pos"] + it["d"]
                _beams(items, beat, blen)
                filled.append(items)
            acc = {}  # accidentals follow the order of time across both voices
            for it, n in sorted(((it, n) for items in filled for it in items for n in it["notes"]), key=lambda z: (z[0]["pos"], z[1]["pitch"])):
                step, alter, octave = _spell(n["pitch"], fifths, minor)
                if it["tie_in"]:
                    continue
                if seen.get((step, octave), letters[step]) != alter:
                    acc[id(it), n["id"]] = {0: "natural", 1: "sharp", -1: "flat", 2: "double-sharp", -2: "flat-flat"}[alter]
                    seen[step, octave] = alter
            for v, items in enumerate(filled):
                if written:
                    x.append(f"<backup><duration>{written}</duration></backup>")
                written = 0
                voice = staff * 4 + v + 1
                stem = "" if len(filled) == 1 else f'<stem>{"up" if v == 0 else "down"}</stem>'
                trips = [it for it in items if it["trip"]]
                edge = {}
                for k, it in enumerate(trips):
                    if k == 0 or trips[k - 1]["pos"] // 24 != it["pos"] // 24:
                        edge.setdefault(id(it), []).append("start")
                    if k + 1 == len(trips) or trips[k + 1]["pos"] // 24 != it["pos"] // 24:
                        edge.setdefault(id(it), []).append("stop")
                for it in items:
                    mod = "<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>" if it["trip"] else ""
                    tup = "".join(f'<tuplet type="{e}" bracket="{"no" if it["beams"] else "yes"}"/>' for e in edge.get(id(it), []))
                    written += it["d"]
                    if not it["notes"]:
                        hidden = ' print-object="no"' if v == 1 else ""
                        rest = '<rest measure="yes"/>' if it["type"] is None else "<rest/>"
                        typ = "" if it["type"] is None else f'<type>{it["type"]}</type>' + "<dot/>" * it["dots"]
                        x.append(f'<note{hidden}>{rest}<duration>{it["d"]}</duration><voice>{voice}</voice>{typ}{mod}<staff>{staff + 1}</staff>'
                                 + (f"<notations>{tup}</notations>" if tup else "") + "</note>")
                        continue
                    if it["first"]:
                        for g in grace.pop((staff, it["t"]), []):
                            step, alter, octave = _spell(g["pitch"], fifths, minor)
                            x.append(f'<note id="n{g["id"]}"><grace slash="yes"/><pitch><step>{step}</step><alter>{alter}</alter><octave>{octave}</octave></pitch>'
                                     f'<voice>{voice}</voice><type>eighth</type>'
                                     + ({0: "", 1: "<accidental>sharp</accidental>", -1: "<accidental>flat</accidental>"}.get(alter, "") if letters[step] != alter else "")
                                     + f'<staff>{staff + 1}</staff></note>')
                    for k, n in enumerate(sorted(it["notes"], key=lambda n: n["pitch"])):
                        step, alter, octave = _spell(n["pitch"], fifths, minor)
                        a = acc.get((id(it), n["id"]))
                        ties = ('<tie type="stop"/>' if it["tie_in"] else "") + ('<tie type="start"/>' if it["tie_out"] else "")
                        nota = ('<tied type="stop"/>' if it["tie_in"] else "") + ('<tied type="start"/>' if it["tie_out"] else "") + (tup if k == 0 else "")
                        if it["first"] and n.get("finger"):
                            nota += f'<technical><fingering placement="{"above" if staff == 0 else "below"}">{n["finger"]}</fingering></technical>'
                        x.append(f'<note id="n{n["id"]}{"" if it["first"] else "t" + str(b) + "p" + str(it["pos"])}">' + ("<chord/>" if k else "")
                                 + f"<pitch><step>{step}</step><alter>{alter}</alter><octave>{octave}</octave></pitch><duration>{it['d']}</duration>{ties}"
                                 f"<voice>{voice}</voice><type>{it['type']}</type>" + "<dot/>" * it["dots"] + (f"<accidental>{a}</accidental>" if a else "")
                                 + mod + stem + f"<staff>{staff + 1}</staff>"
                                 + ("".join(f'<beam number="{lv}">{s}</beam>' for lv, s in it["beams"]) if k == 0 else "")
                                 + (f"<notations>{nota}</notations>" if nota else "") + "</note>")
        if b + 1 == len(bars):
            x.append('<barline location="right"><bar-style>light-heavy</bar-style></barline>')
        x.append("</measure>")
    x.append("</part></score-partwise>")
    return "".join(x)


def to_midi(data: bytes, zipped: bool) -> bytes | None:
    """MusicXML from other programs as MIDI."""
    global _kit
    import base64

    import verovio
    with _lock:
        if _kit is None:
            verovio.enableLog(verovio.LOG_OFF)
            _kit = verovio.toolkit()
        _kit.resetOptions()
        try:
            ok = _kit.loadZipDataBuffer(data) if zipped else _kit.loadData(data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"))
            return base64.b64decode(_kit.renderToMIDI()) if ok else None
        except Exception:
            return None


# ---------------------------------------------------------------- Engraving
_FING = re.compile(r'(<g id="\w+" class="fing">\s*<text x=")(-?\d+)(" y=")(-?\d+)(")')
_STEM = re.compile(r'class="stem">\s*<path d="M(-?\d+) (-?\d+) L-?\d+ (-?\d+)"')
_LINE = re.compile(r'class="staff">\s*<path d="M-?\d+ (-?\d+) ')


def _clear_stems(svg: str) -> str:
    """The engraver prints finger numbers on the tips of the stems. Move them past the tip, whole columns at once."""
    out = svg.split('class="measure"')
    for i, m in enumerate(out[1:], 1):
        staffs = sorted(int(y) for y in _LINE.findall(m))
        if len(staffs) != 2:
            continue
        middle = (staffs[0] + 720 + staffs[1]) / 2
        stems = [(int(x), *sorted((int(a), int(b)))) for x, a, b in _STEM.findall(m)]
        cols = {}
        for f in _FING.finditer(m):
            x, y = int(f[2]), int(f[4])
            above = y < middle
            key = next((k for k in cols if k[1] == above and abs(k[0] - x) < 60), (x, above))
            cols.setdefault(key, []).append(y)
        move = {}
        for (x, above), ys in cols.items():
            near = [s for s in stems if abs(s[0] - x) < 125 and (s[1] < middle) == above]
            if above:  # y is the foot of a digit, digits are about 210 high
                low = max(ys)
                tips = [t for _, t, b in near if t < low + 60 and b > min(ys) - 210]
                move[x, above] = min(0, min(tips, default=low + 60) - 60 - low)
            else:
                top = min(ys)
                tips = [b for _, t, b in near if b > top - 270 and t < max(ys)]
                move[x, above] = max(0, max(tips, default=top - 270) + 270 - top)

        def put(f):
            x, y = int(f[2]), int(f[4])
            above = y < middle
            return f[1] + f[2] + f[3] + str(y + next(v for k, v in move.items() if k[1] == above and abs(k[0] - x) < 60)) + f[5]
        out[i] = _FING.sub(put, m)
    return 'class="measure"'.join(out)


def to_svg(song: dict, layout: str = "line", width: int = 1400) -> list[str]:
    """layout "line": one endless line for scrolling. "page": lines that fit the width, as one tall page each."""
    global _kit
    import verovio
    with _lock:
        if _kit is None:
            verovio.enableLog(verovio.LOG_OFF)
            _kit = verovio.toolkit()
        scale = 42
        opts = {"scale": scale, "font": "Bravura", "header": "none", "footer": "none", "svgViewBox": True, "svgHtml5": False,
                "adjustPageHeight": True, "spacingStaff": 8, "pageMarginTop": 90, "pageMarginBottom": 90, "pageMarginLeft": 40, "pageMarginRight": 40,
                "breaks": "none" if layout == "line" else "auto", "adjustPageWidth": layout == "line",
                "pageWidth": 100000 if layout == "line" else int(width * 100 / scale), "pageHeight": 60000}
        _kit.resetOptions()
        _kit.setOptions(opts)
        if not _kit.loadData(to_musicxml(song)):
            raise RuntimeError("The sheet music could not be engraved.")
        return [_clear_stems(_kit.renderToSVG(i + 1)) for i in range(_kit.getPageCount())]
