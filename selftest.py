"""Self-test after setup: transcribes the bundled recording and creates the demo song."""
import sys
import tempfile
import time
from pathlib import Path

print("\n--- Everything Open Piano self-test ---")
bad = []
try:
    import torch
    import pipeline as p
except Exception as exc:
    sys.exit(f"ERROR: A package is missing or does not fit: {exc}\nPlease run the setup again.")

if p.DEVICE == "cuda":
    print(f"OK      Graphics card: {torch.cuda.get_device_name(0)}")
else:
    print("NOTE    No NVIDIA card in use. Everything still works, finding the notes just takes longer.")

try:
    audio = p.load_audio(p.BASE_DIR / "test.webm")
    with tempfile.TemporaryDirectory() as d:
        t = time.time()
        notes, _ = p.read_midi(p.transcribe(audio, Path(d) / "t.mid"), from_audio=True)
        sec = time.time() - t
    want = 57
    ok = abs(len(notes) - want) <= 4
    print(f"{'OK     ' if ok else 'ERROR  '} Finding notes: {len(notes)} of {want} notes in {sec:.1f} s "
          f"({len(audio) / p.SR:.0f} s recording)")
    if not ok:
        bad.append("finding notes")
except Exception as exc:
    bad.append("finding notes")
    print(f"ERROR   Finding notes: {type(exc).__name__}: {exc}")

try:
    if not any(p.SONGS_DIR.glob("demo_*/song.json")):
        p.new_song(p.BASE_DIR / "demo.mid", "Demo: quiet ballad", "Demo", from_audio=False)
    print("OK      Hands and finger numbers, demo song is ready")
except Exception as exc:
    bad.append("finger numbers")
    print(f"ERROR   Finger numbers: {type(exc).__name__}: {exc}")

try:
    import score
    song = p.load(next(p.SONGS_DIR.glob("demo_*/song.json")).parent.name)
    if "meter" not in song:
        song = p.build(song)
    svg = "".join(score.to_svg(song))
    missing = sum(f'"n{n["id"]}"' not in svg for n in song["notes"])
    if missing:
        raise RuntimeError(f"{missing} notes are missing")
    print("OK      Sheet music")
except Exception as exc:
    bad.append("sheet music")
    print(f"ERROR   Sheet music: {type(exc).__name__}: {exc}")

print("\nALL READY." if not bad else "\nNOT READY YET: " + ", ".join(bad))
sys.exit(1 if bad else 0)
