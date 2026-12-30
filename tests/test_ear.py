"""Tests the microphone mode with generated piano sound: are the right keys accepted and wrong ones ignored?

    .venv/bin/python tests/test_ear.py          about half a minute
    .venv/bin/python tests/test_ear.py --talk 0.15      while people talk
    .venv/bin/python tests/test_ear.py -v       also lists every mistake

Half of the runs go through a simulated room with a cheap microphone and noise. A real room and a real piano will differ.
"""
import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from train_ear import in_chrome, serve  # noqa: E402

GOOD = ("single", "chord", "both hands", "repeat")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", action="store_true")
    ap.add_argument("--only", choices=["grand", "synth"])
    ap.add_argument("--talk", type=float, default=0, help="people talk and fingers tap meanwhile: 0.05 is quiet, 0.15 clear, 0.3 loud")
    ap.add_argument("--model", default="static/ear-model.js")
    a = ap.parse_args()
    port = serve()
    jobs = [("exam", {"timbre": t, "rough": r, "trials": 40, "seed": s, "talk": a.talk}) for s in (5, 6) for t in ([a.only] * 2 if a.only else ["grand", "synth"])
            for r in (False, True)]
    for i, (_, j) in enumerate(jobs):
        j["seed"] += i * 10
    total, lat = {}, []
    with ThreadPoolExecutor(8) as ex:
        for (_, j), (r,) in zip(jobs, ex.map(lambda j: in_chrome(port, [j], "/" + a.model), jobs)):
            lat += r["lat"]
            if a.v:
                print(j["timbre"], "room " if j["rough"] else "clean", *r["bad"], sep="\n   ")
            for k, (x, n) in r["R"].items():
                q = total.setdefault(k, [0, 0])
                q[0] += x
                q[1] += n
    print("  ".join(f"{k} {x}/{n}" for k, (x, n) in total.items()))
    lat.sort()
    rate = lambda good: tuple(sum(v[i] for k, v in total.items() if (k in GOOD) == good) for i in (0, 1))
    (g, gn), (w, wn) = rate(True), rate(False)
    print(f"right keys accepted: {g}/{gn} = {g / gn:.0%}   wrong keys ignored: {w}/{wn} = {w / wn:.0%}   "
          f"reaction: median {lat[len(lat) // 2] * 1000:.0f} ms, 95% within {lat[int(len(lat) * .95)] * 1000:.0f} ms")
    ok = g / gn >= .9 and w / wn >= .9
    print("ALL OK" if ok else "ERROR: below 90%")
    sys.exit(not ok)


if __name__ == "__main__":
    main()
