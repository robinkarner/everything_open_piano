"""The practice library: public domain pieces in library/ and exercises that are generated here.

Exercises carry the standard textbook finger numbers. Pieces get theirs from the model, like every other song.
"""
import json
from pathlib import Path

FOLDER = Path(__file__).parent.resolve() / "library"
STEPS = {"major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 11)}  # minor is harmonic minor

# Two octaves up, right hand and left hand
_C = ("123123412312345", "543213214321321")
_FLAT = "321432132143213"
SCALES = {
    ("C", "major"): (60, 0, *_C), ("G", "major"): (55, 1, *_C), ("D", "major"): (62, 2, *_C), ("A", "major"): (57, 3, *_C), ("E", "major"): (64, 4, *_C),
    ("B", "major"): (59, 5, "123123412312345", "432143213214321"), ("F sharp", "major"): (54, 6, "234123123412312", "432132143213214"),
    ("D flat", "major"): (61, -5, "231234123123412", _FLAT), ("A flat", "major"): (56, -4, "341231234123123", _FLAT),
    ("E flat", "major"): (63, -3, "312341231234123", _FLAT), ("B flat", "major"): (58, -2, "412312341231234", _FLAT), ("F", "major"): (53, -1, "123412312341234", _C[1]),
    ("A", "minor"): (57, 0, *_C), ("E", "minor"): (64, 1, *_C), ("D", "minor"): (62, -1, *_C), ("G", "minor"): (55, -2, *_C), ("C", "minor"): (60, -3, *_C),
}


def _scale(root, mode, right, left):
    deg = [root + 12 * o + s for o in (0, 1) for s in STEPS[mode]] + [root + 24]
    out = []
    for hand, fingers, down in (("R", right, 0), ("L", left, 12)):
        line = list(zip(deg, map(int, fingers)))
        line += line[-2::-1]
        out += [(hand, i * 0.5, 0.5 if i < 28 else 2, p - down, f) for i, (p, f) in enumerate(line)]
    return out


def _arpeggio(root, third):
    deg = [root, root + third, root + 7, root + 12, root + 12 + third, root + 19, root + 24]
    out = []
    for hand, fingers, down in (("R", "1231235", 0), ("L", "5421421", 12)):
        line = list(zip(deg, map(int, fingers)))
        line += line[-2:0:-1]
        for rep in range(2):
            out += [(hand, rep * 4 + i / 3, 1 / 3, p - down, f) for i, (p, f) in enumerate(line)]
        out.append((hand, 8, 4, root - down, int(fingers[0])))
    return out


def _cadence(root, minor):
    t = 3 if minor else 4
    chords = [((0, t, 7), (1, 3, 5), 0, 5), ((0, 5, 5 + t), (1, 2, 5), 5, 2), ((0, t, 7), (1, 3, 5), 0, 5), ((-1, 5, 7), (1, 4, 5), 7, 1), ((0, t, 7), (1, 3, 5), 0, 5)]
    out = []
    for rep in range(2):
        for i, (ch, fi, bass, bf) in enumerate(chords[:4]):
            out += [("R", rep * 8 + i * 2, 2, root + p, f) for p, f in zip(ch, fi)] + [("L", rep * 8 + i * 2, 2, root - 12 + bass, bf)]
    ch, fi, bass, bf = chords[4]
    return out + [("R", 16, 4, root + p, f) for p, f in zip(ch, fi)] + [("L", 16, 4, root - 12, bf)]


def _hanon1():
    white = [36 + 12 * o + s for o in range(6) for s in STEPS["major"]]
    out, q = [], 0.0
    for pattern, starts, right in (((0, 2, 3, 4, 5, 4, 3, 2), range(14), "12345432"), ((0, -2, -3, -4, -5, -4, -3, -2), range(18, 4, -1), "54321234")):
        for s in starts:
            for d, f in zip(pattern, right):
                out += [("L", q, 0.25, white[s + d], 6 - int(f)), ("R", q, 0.25, white[s + d + 7], int(f))]
                q += 0.25
    return out + [("L", q, 2, 36, 5), ("R", q, 2, 48, 1)]


def _five(root):
    line = [0, 2, 4, 5, 7, 5, 4, 2] * 3 + [0, 4, 7, 4]
    out = []
    for hand, down in (("R", 0), ("L", 12)):
        for i, d in enumerate(line):
            f = {0: 1, 2: 2, 4: 3, 5: 4, 7: 5}[d]
            out.append((hand, i * 0.5, 0.5, root - down + d, f if hand == "R" else 6 - f))
        out.append((hand, 14, 2, root - down, 1 if hand == "R" else 5))
    return out


def _chromatic():
    r = {0: 1, 1: 3, 2: 1, 3: 3, 4: 1, 5: 2, 6: 3, 7: 1, 8: 3, 9: 1, 10: 3, 11: 1, 12: 2}
    l = {0: 1, 1: 3, 2: 1, 3: 3, 4: 2, 5: 1, 6: 3, 7: 1, 8: 3, 9: 1, 10: 3, 11: 2, 12: 1}
    line = list(range(13)) + list(range(11, -1, -1))
    return [(h, i * 0.5, 0.5 if i < 24 else 4, root + s, f[s]) for h, root, f in (("R", 60, r), ("L", 48, l)) for i, s in enumerate(line)]


# Reading music, one idea at a time. Every lesson is also a tiny exercise. Notes: hand, start and length in quarter notes, pitch, finger
def _line(hand, items, start=0.0):
    out, q = [], start
    for d, *chord in items:
        out += [(hand, q, d, pitch, finger) for pitch, finger in chord]
        q += d
    return out


LESSONS = [
    ("learn-keys", "Notes and keys", "Every line and every space stands for one white key. Higher on the paper means further right on the keyboard. The note on the small extra line is middle C.",
     _line("R", [(1, (60, 1)), (1, (62, 2)), (1, (64, 3)), (1, (65, 4)), (2, (67, 5)), (2, (60, 1))])),
    ("learn-hands", "Two hands, two staves", "The upper staff is usually for the right hand, the lower one for the left. The signs at the start, treble clef and bass clef, say which keys the lines mean.",
     _line("R", [(1, (60, 1)), (1, (62, 2)), (2, (64, 3))]) + _line("L", [(1, (48, 5)), (1, (50, 4)), (2, (52, 3))], 4)),
    ("learn-length", "How long a note lasts", "A hollow note without a stem lasts four beats, with a stem two. A filled one lasts one beat. With a flag or a beam it is half a beat, with two beams a quarter of a beat.",
     _line("R", [(4, (60, 1)), (2, (62, 2)), (2, (64, 3)), (1, (65, 4)), (1, (64, 3)), (0.5, (62, 2)), (0.5, (64, 3)), (0.25, (62, 2)), (0.25, (64, 3)), (0.25, (62, 2)), (0.25, (64, 3)), (4, (60, 1))])),
    ("learn-rests", "Rests", "Silence is written down too. The squiggle is a rest of one beat, the block on the line lasts two beats, the block hanging from the line a whole bar. Lift your hand and keep counting.",
     _line("R", [(1, (60, 1)), (1,), (1, (64, 3)), (1,), (2, (67, 5)), (2,), (0.5, (64, 3)), (0.5,), (0.5, (62, 2)), (0.5,), (2, (60, 1))])),
    ("learn-dots", "Dots and ties", "A dot makes a note half as long again: two beats become three. A curved line between two equal notes joins them, so you strike once and hold.",
     _line("R", [(3, (64, 3)), (1, (62, 2)), (1.5, (60, 1)), (0.5, (62, 2)), (1, (64, 3)), (3, (67, 5)), (2, (60, 1))])),
    ("learn-bars", "Bars and beats", "The two numbers at the start say how many beats fill a bar. In 3/4, count one, two, three and lean a little on the one. The vertical lines separate the bars.",
     _line("R", [(1, (60, 1)), (1, (64, 3)), (1, (64, 3)), (1, (62, 2)), (1, (65, 4)), (1, (65, 4)), (3, (64, 3))]) + _line("L", [(3, (48, 5)), (3, (55, 1)), (3, (48, 5))])),
    ("learn-black", "Sharps, flats and the black keys", "A sharp means the next key to the right, a flat the next one to the left, often a black key. It counts until the bar ends. A natural sign takes it back.",
     _line("R", [(1, (60, 1)), (1, (61, 2)), (1, (62, 1)), (1, (63, 2)), (1, (64, 3)), (1, (63, 2)), (2, (62, 1)), (4, (60, 1))])),
    ("learn-key", "The key signature", "Sharps or flats right after the clef count for the whole piece. One sharp means: every F is played as F sharp. Here it is the last step before the top.",
     _line("R", [(1, (67, 1)), (1, (69, 2)), (1, (71, 3)), (1, (72, 1)), (1, (74, 2)), (1, (76, 3)), (1, (78, 4)), (1, (79, 5))])),
    ("learn-fingers", "Finger numbers", "1 is the thumb, 5 the little finger, on both hands. In a scale the thumb slips under, so the hand never runs out of fingers. Watch for the 1 in the middle.",
     _line("R", [(1, (60, 1)), (1, (62, 2)), (1, (64, 3)), (1, (65, 1)), (1, (67, 2)), (1, (69, 3)), (1, (71, 4)), (1, (72, 5))])),
    ("learn-chords", "Chords", "Notes stacked on top of each other are struck together. Read them from the bottom up, and let your whole hand fall at once.",
     _line("R", [(2, (60, 1), (64, 3), (67, 5)), (2, (60, 1), (65, 3), (69, 5)), (2, (59, 1), (62, 2), (67, 5)), (2, (60, 1), (64, 3), (67, 5))]) + _line("L", [(2, (48, 5)), (2, (53, 2)), (2, (55, 1)), (2, (48, 5))])),
]


def exercises() -> dict[str, dict]:
    out = {}

    def add(key, title, group, level, notes, fifths=0, minor=False, num=4, bpm=80):
        out[key] = {"title": title, "group": group, "level": level, "notes": notes, "key": fifths, "minor": minor, "num": num, "bpm": bpm}
    add("five-c", "Five-finger warm-up in C", "Warm-up", 1, _five(60))
    add("five-g", "Five-finger warm-up in G", "Warm-up", 1, _five(55), 1)
    add("hanon-1", "Hanon No. 1", "Warm-up", 2, _hanon1(), num=2, bpm=60)
    for (name, mode), (root, fifths, right, left) in SCALES.items():
        level = 1 if abs(fifths) <= 1 and mode == "major" else 2 if abs(fifths) <= 3 else 3
        add(f"scale-{name}-{mode}".lower().replace(" ", "-"), f"{name} {mode} scale", "Scales", level, _scale(root, mode, right, left), fifths, mode == "minor")
    add("chromatic", "Chromatic scale", "Scales", 2, _chromatic())
    for name, root, third, fifths in (("C major", 60, 4, 0), ("G major", 55, 4, 1), ("F major", 53, 4, -1), ("A minor", 57, 3, 0)):
        add(f"arpeggio-{name}".lower().replace(" ", "-"), f"{name} arpeggio", "Arpeggios", 2, _arpeggio(root, third), fifths, third == 3, bpm=60)
    for name, root, fifths, minor in (("C major", 60, 0, 0), ("G major", 55, 1, 0), ("D major", 62, 2, 0), ("F major", 53, -1, 0), ("A minor", 57, 0, 1)):
        add(f"chords-{name}".lower().replace(" ", "-"), f"{name} chord progression", "Chords", 1 if abs(fifths) <= 1 else 2, _cadence(root, bool(minor)), fifths, bool(minor), bpm=66)
    for i, (key, title, text, notes) in enumerate(LESSONS):
        add(key, title, "Learn", 1, notes, 1 if key == "learn-key" else 0, num=3 if key == "learn-bars" else 4, bpm=72)
        out[key]["text"] = text
    return out


EXERCISES = exercises()
PIECES = {p["key"]: p for p in json.loads((FOLDER / "catalog.json").read_text(encoding="utf-8"))}


def listing() -> list[dict]:
    return [{"key": k, "kind": "piece", "group": "Pieces", **{f: p[f] for f in ("title", "composer", "level", "license", "source", "credit")}} for k, p in PIECES.items()] \
        + [{"key": k, "kind": "lesson" if "text" in e else "exercise", "text": e.get("text", ""), **{f: e[f] for f in ("title", "group", "level")}, "composer": ""} for k, e in EXERCISES.items()]


def exercise_notes(key: str) -> tuple[list[dict], dict, dict]:
    """Raw notes, meter and pinned finger numbers of an exercise."""
    e = EXERCISES[key]
    sec = 60 / e["bpm"]
    raw, locks = [], {}
    for i, (hand, q, d, pitch, finger) in enumerate(sorted(e["notes"], key=lambda n: (round(n[1], 4), n[3]))):
        raw.append({"id": i, "pitch": pitch, "start": round(1.5 + q * sec, 4), "end": round(1.5 + (q + d * 0.95) * sec, 4), "velocity": 72,
                    "track": 0 if hand == "R" else 1, "q": round(q, 4), "d": round(d, 4)})
        locks[str(i)] = {"finger": finger, "hand": hand}
    return raw, {"bars": [[0, e["num"], 4]], "pickup": 0, "exact": True, "key": e["key"], "minor": e["minor"]}, locks
