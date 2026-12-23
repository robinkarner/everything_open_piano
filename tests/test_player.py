"""Tests the player in Chrome with a simulated MIDI keyboard.

    .venv/bin/python -m pip install playwright      (Windows: .venv\\Scripts\\python.exe)
    .venv/bin/python tests/test_player.py           without tab recording, about one minute
    .venv/bin/python tests/test_player.py --tab     plus tab recording with real note detection
    .venv/bin/python tests/test_player.py --tab-only      only the tab recording

Uses the installed Chrome, CHROME=/path/to/chrome picks another one. Creates its own songs and deletes them again.
OPEN_PIANO_PORT picks another port. To run both parts at once, use two copies of the folder.
"""
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pretty_midi
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:" + os.environ.get("OPEN_PIANO_PORT", "8077")
MIDI = """
const mk = n => ({name: n, state: "connected", onmidimessage: null});
window.ports = [mk("Test keyboard"), mk("MIDIIN2 (Test keyboard)")];
navigator.requestMIDIAccess = async () => ({inputs: new Map(ports.map((p, i) => [i, p])), onstatechange: null});
window.key = (port, ...d) => ports[port].onmidimessage && ports[port].onmidimessage({data: d});
"""
ROBOT = """() => new Promise(done => { const S = OpenPiano, t0 = performance.now(); let n = 0;
  const f = () => { if (!S.playing || performance.now() - t0 > 60000) return done({pressed: n, finished: !S.playing});
    for (const w of [...S.waiting]) { key(0, 0x90, w.pitch, 80); key(0, 0x80, w.pitch, 0); n++; } requestAnimationFrame(f); }; f(); })"""
failed = []


def check(name, ok, info=""):
    print(("OK      " if ok else "ERROR   ") + name, info)
    if not ok:
        failed.append(name)


def low_piece(path: Path):
    """Short piece with bass notes below C2, which a 61-key keyboard does not have."""
    pm = pretty_midi.PrettyMIDI()
    left, right = pretty_midi.Instrument(0), pretty_midi.Instrument(0)
    for i in range(16):
        left.notes.append(pretty_midi.Note(60, [33, 29, 36, 31][i % 4], i * 0.5, i * 0.5 + 0.45))
        right.notes += [pretty_midi.Note(70, p, i * 0.5, i * 0.5 + 0.45) for p in (72 + i % 5, 76 + i % 5)]
    pm.instruments = [right, left]
    pm.write(str(path))


def wait_server(seconds=120):
    for _ in range(seconds):
        try:
            return urllib.request.urlopen(URL + "/api/status", timeout=2).status == 200
        except OSError:
            time.sleep(1)
    return False


def player_tests(page):
    ev = page.evaluate
    imported = []

    def upload(path, title):
        page.set_input_files("#file", str(path))
        page.wait_for_function("t => OpenPiano.song && OpenPiano.song.title === t", arg=title, timeout=60000)
        imported.append(ev("OpenPiano.song.id"))

    with tempfile.TemporaryDirectory() as d:
        demo, low = Path(d) / "Test run demo.mid", Path(d) / "Test run low.mid"
        demo.write_bytes((ROOT / "demo.mid").read_bytes())
        low_piece(low)
        upload(low, "Test run low")
        check("low notes moved into the 61 keys", ev("OpenPiano.song.moved") > 0 and ev("OpenPiano.song.notes.every(n => n.pitch >= 36)"))
        upload(demo, "Test run demo")
    check("only the keys port is shown", page.inner_text("#midi") == "Test keyboard", page.inner_text("#midi"))

    page.click("#play")
    page.wait_for_function("OpenPiano.waiting.length > 0")
    t = ev("OpenPiano.t")
    first = ev("OpenPiano.waiting[0].pitch")
    ev(f"key(1, 0x90, {first}, 100)")
    page.wait_for_timeout(200)
    check("DAW port does not count as a key", ev("OpenPiano.t") == t)
    ev(f"key(0, 0x90, {first + 1}, 100)")
    page.wait_for_timeout(200)
    check("wrong key does not count", ev("OpenPiano.t") == t and ev("OpenPiano.wrong.size") == 1)
    ev(f"key(0, 0x90, {first}, 100)")
    page.wait_for_timeout(300)
    check("right key moves on", ev("OpenPiano.t") > t)
    page.keyboard.press("Space")
    check("space pauses", not ev("OpenPiano.playing"))

    for song in imported:
        page.select_option("#song", song)
        page.wait_for_function("id => OpenPiano.song.id === id", arg=song)
        for hand in "RLB":
            page.select_option("#hand", hand)
            ev("seek(0); OpenPiano.speed = 6")
            page.click("#play")
            r = ev(ROBOT)
            need = ev(f"OpenPiano.song.notes.filter(n => '{hand}' === 'B' || n.hand === '{hand}').length")
            check(f"played to the end, hand {hand}", r["finished"] and r["pressed"] == need, f"{r['pressed']}/{need}")

    note = ev("OpenPiano.song.notes[0]")
    want = note["finger"] % 5 + 1
    r = ev("""([id, f]) => fetch(`/api/songs/${OpenPiano.song.id}/note`, {method: 'POST', headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({note_id: id, finger: f})}).then(r => r.json()).then(s => s.notes.find(n => n.id === id).finger)""", [note["id"], want])
    check("a finger can be pinned", r == want)
    for song in imported:
        ev("id => fetch(`/api/songs/${id}`, {method: 'DELETE'})", song)


def tab_test(ctx, page):
    src = ctx.new_page()
    src.route("http://source.localhost/**", lambda r: r.fulfill(content_type="audio/webm", path=str(ROOT / "test.webm"))
              if r.request.url.endswith("webm") else r.fulfill(content_type="text/html", body="<title>Open-Piano-Test-Source</title><audio id=a src='/x.webm'></audio>"))
    src.goto("http://source.localhost/")
    page.bring_to_front()
    page.click("#rec")
    page.wait_for_selector("#tape:not([hidden])")
    page.fill("#tapeName", "Test run tab")
    src.bring_to_front()
    src.evaluate("document.getElementById('a').play()")
    page.wait_for_function("!tape", timeout=60000, polling=500)
    check("recording stops by itself on silence", True)
    page.wait_for_function("OpenPiano.song && OpenPiano.song.title === 'Test run tab'", timeout=600000, polling=500)
    n = page.evaluate("OpenPiano.song.note_count")
    check("recording transcribed", 52 <= n <= 62, f"{n} of 57 notes")
    page.evaluate("fetch(`/api/songs/${OpenPiano.song.id}`, {method: 'DELETE'})")


def main():
    server = None
    try:
        urllib.request.urlopen(URL + "/api/status", timeout=2)
    except OSError:
        server = subprocess.Popen([sys.executable, "server.py", "--no-browser"], cwd=ROOT)
    try:
        assert wait_server(), "server does not start"
        with sync_playwright() as p:
            exe = os.environ.get("CHROME")
            args = ["--headless=new", "--autoplay-policy=no-user-gesture-required", "--auto-select-tab-capture-source-by-title=Open-Piano-Test-Source"]
            if sys.platform.startswith("linux"):
                args.append("--no-sandbox")
            browser = p.chromium.launch(executable_path=exe, channel=None if exe else "chrome", args=args, ignore_default_args=["--mute-audio"])
            ctx = browser.new_context(viewport={"width": 1440, "height": 860})
            ctx.add_init_script(MIDI)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(URL)
            page.wait_for_timeout(800)
            if "--tab-only" not in sys.argv:
                player_tests(page)
            if {"--tab", "--tab-only"} & set(sys.argv):
                tab_test(ctx, page)
            check("no errors in the browser", not errors, errors or "")
            browser.close()
    finally:
        if server:
            server.terminate()
    print("\nALL OK" if not failed else f"\n{len(failed)} ERRORS: " + ", ".join(failed))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
