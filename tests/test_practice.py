"""Tests the practice logic with simulated players, from the professional to someone who hits everything but the right key.

    .venv/bin/python tests/test_practice.py

Runs the real player in Chrome with its clock turned by hand, so an hour of practice takes seconds.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_player import MIDI, PORT, ROOT, URL, check, failed, wait_server  # noqa: E402

# err: chance of a mistake per spot, many: wrong keys per mistake, learn: what remains of err after every try, react: seconds to find a key
SIM = r"""
window.requestAnimationFrame = f => { window.frame = f; return 1; };
window.simulate = ({err = 0, many = 1, learn = 1, react = .15, seed = 1, hours = 3, away = 0}) => {
  let s = seed; const rnd = () => { s = s * 16807 % 2147483647; return s / 2147483647; }, S = OpenPiano, DT = 1 / 40, tries = new Map(), repeats = []; let t = 0, spot = null, plan = [], wrong = 0, was = null;
  const loops = {}; seek(0); S.playing = true; S.rush = 0; const show = HTMLDialogElement.prototype.showModal; HTMLDialogElement.prototype.showModal = () => {};
  while (S.playing && t < hours * 3600) {
    step(DT); t += DT; const d = S.coach.drill; if (d !== was) { was = d; spot = null; if (d) { repeats.push({rep: d.rep, only: d.only, name: S.coach.name(d.block), from: S.t, len: (d.block.b - S.t) / S.speed}); loops[d.block.i] = (loops[d.block.i] || 0) + 1; } }
    if (!S.waiting.length) { spot = null; continue; }
    const key = S.waiting[0].start; if (spot !== key) { spot = key; const k = tries.get(key) || 0; tries.set(key, k + 1); let at = t + react * (.6 + rnd() * .8) + (away && rnd() < away ? 60 : 0); plan = []; if (rnd() < err * learn ** k) for (let i = 0; i < many; i++) { plan.push([at, S.waiting[0].pitch + [1, -1, 2, -2, 5][Math.floor(rnd() * 5)]]); at += .25; } plan.push([at, 0]); }
    while (plan.length && plan[0][0] <= t) { const [, p] = plan.shift(); if (p) { press(p, 80); lift(p); wrong++; } else for (const w of [...S.waiting]) { press(w.pitch, 80); lift(w.pitch); } }
  }
  HTMLDialogElement.prototype.showModal = show; const all = S.song.notes.filter(mine).length;
  return {finished: !S.playing, minutes: +(t / 60).toFixed(1), wrong, repeats: repeats.length, most: Math.max(0, ...Object.values(loops)), shortest: +Math.min(99, ...repeats.map(r => r.len)).toFixed(1), apart: repeats.filter(r => r.only).length, first: +(1 - S.missed.size / all).toFixed(2), list: repeats.slice(0, 5)};
};
window.setRules = r => { Object.assign(OpenPiano.coach.set, {level: "normal", bars: 4, max: 3, slower: true, apart: true}, r); OpenPiano.coach.cut(OpenPiano.song.duration); };
"""


def main():
    data = Path(tempfile.mkdtemp())
    server = subprocess.Popen([sys.executable, "server.py", "--no-browser"], cwd=ROOT, env=os.environ | {"OPEN_PIANO_PORT": str(PORT), "OPEN_PIANO_DATA": str(data)})
    try:
        assert wait_server(), "server does not start"
        with sync_playwright() as p:
            exe = os.environ.get("CHROME")
            page = p.chromium.launch(executable_path=exe, channel=None if exe else "chrome", args=["--headless=new"]).new_page(viewport={"width": 1440, "height": 860})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.add_init_script(MIDI + SIM + "try { localStorage.setItem('eop.tour', 1); } catch {}")
            page.goto(URL)
            page.wait_for_selector("#gLib .card")
            ev = page.evaluate

            def play(who, rules=None, hand="B", speed=0.8):
                ev("([r, h, s]) => { setRules(r); OpenPiano.hand = h; OpenPiano.speed = s; }", [rules or {}, hand, speed])
                r = ev("w => simulate(w)", who)
                print("       ", {k: v for k, v in r.items() if k != "list"})
                return r

            for key in ("minuet-in-g", "gymnopedie-1", "fur-elise"):
                ev("k => post(`/api/library/${k}`, {}).then(start)", key)
                page.wait_for_function("k => OpenPiano.song && OpenPiano.song.library === k", arg=key)
                blocks = ev("OpenPiano.coach.blocks.map(b => [b.a, b.b, b.j - b.i, OpenPiano.coach.name(b)])")
                check(f"{key}: passages are whole and never tiny", all(b - a >= 3.5 for a, b, *_ in blocks) and all(x[1] == y[0] for x, y in zip(blocks, blocks[1:])), [b[3] for b in blocks[:4]])
                r = play({"err": 0.01, "react": 0.05})
                check(f"{key}: a professional is left alone", r["finished"] and r["repeats"] <= 1)
                r = play({"err": 0.06, "react": 0.3})
                check(f"{key}: now and then a slip changes little", r["finished"] and r["repeats"] <= len(blocks) * 0.4)
                r = play({"err": 0.35, "many": 2, "learn": 0.6, "react": 0.9})
                check(f"{key}: a beginner who learns gets repeats and finishes", r["finished"] and r["repeats"] >= 2 and r["most"] <= 3 and r["shortest"] >= 5)
                r = play({"err": 0.95, "many": 12, "react": 1.2})
                check(f"{key}: someone who hits everything wrong still gets through", r["finished"] and r["most"] <= 3 and r["repeats"] <= len(blocks) + 5)

            who = {"err": 0.25, "many": 2, "learn": 0.8, "react": 0.6}
            n = {lv: play(who, {"level": lv})["repeats"] for lv in ("off", "easy", "normal", "strict")}
            check("stricter means more repeats, off means none", n["off"] == 0 and n["easy"] <= n["normal"] <= n["strict"] and n["strict"] > n["easy"], n)
            a, b = play(who, {"bars": 2}), play(who, {"bars": 8})
            check("the passage length can be set", b["shortest"] > a["shortest"])
            check("the number of repeats can be set", play({"err": .9, "many": 3}, {"max": 1})["most"] == 1)
            r = play({"err": 0, "react": 3})
            check("slow and steady is not a mistake", r["repeats"] == 0)
            r = play({"err": 0, "react": 0.4, "away": 0.02})
            check("leaving for a minute is not a mistake", r["repeats"] == 0)

            run = "n => { for (let i = 0; i < n; i++) step(1 / 40); }"
            ev("() => { setRules({}); OpenPiano.hand = 'R'; OpenPiano.speed = .6; seek(0); OpenPiano.playing = true; OpenPiano.coach.orient = false; }")
            ev(run, 200)
            ev("() => { const p = OpenPiano.waiting[0].pitch; press(p + 1, 60); lift(p + 1); step(.025); press(p, 80); lift(p); }")
            ev(run, 12)
            check("brushing the neighbor key is no mistake", ev("OpenPiano.missed.size") == 0)
            ev("() => { while (!OpenPiano.waiting.length) step(1 / 40); const p = OpenPiano.waiting[0].pitch; press(p + 1, 60); lift(p + 1); }")
            ev(run, 12)
            check("a wrong key is one", ev("OpenPiano.missed.size") == 1)
            ev("() => { for (let i = 0; i < 2; i++) { const p = OpenPiano.waiting[0].pitch - 12; press(p, 60); lift(p); } }")
            check("the wrong octave is explained", "octave" in page.text_content("#msgText"), page.text_content("#msgText"))
            ev("post('/api/library/five-c', {}).then(start)")
            page.wait_for_function("OpenPiano.song.library === 'five-c'")
            fast = ev("""() => { const S = OpenPiano; S.hand = 'R'; S.speed = .5; seek(0); S.playing = true; while (!S.waiting.length) step(1 / 40); let ok = 0; const L = S.song.notes.filter(n => n.hand === 'R').slice(0, 20);
              for (const n of L) { press(n.pitch, 80); lift(n.pitch); if (S.done.has(n.id)) ok++; for (let i = 0; i < 10; i++) step(1 / 40); } return ok; }""")
            check("playing three times faster than the tempo works", fast == 20, f"{fast} of 20 keys counted")
            ev("post('/api/library/minuet-in-g', {}).then(start)")
            page.wait_for_function("OpenPiano.song.library === 'minuet-in-g'")
            ev("() => { $('done').close(); setRules({}); OpenPiano.hand = 'B'; seek(0); OpenPiano.playing = true; oneMore(); frame(performance.now()); }")
            check("a repeat is announced and can be skipped", page.is_visible("#coach") and "Bars" in page.inner_text("#coachT"), page.inner_text("#coach").replace("\n", " / "))
            page.click("#coachN")
            check("skipping goes on behind the passage", not page.is_visible("#coach") and ev("OpenPiano.t > 3"))
            check("no errors in the browser", not errors, errors or "")
    finally:
        server.terminate()
        server.wait(20)
        shutil.rmtree(data, ignore_errors=True)
    print("\nALL OK" if not failed else f"\n{len(failed)} ERRORS: " + ", ".join(failed))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
