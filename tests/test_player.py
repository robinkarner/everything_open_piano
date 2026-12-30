"""Tests the player in Chrome with a simulated MIDI keyboard and a simulated microphone.

    .venv/bin/python -m pip install playwright      (Windows: .venv\\Scripts\\python.exe)
    .venv/bin/python tests/test_player.py           everything except tab recording, about one minute
    .venv/bin/python tests/test_player.py --only mic      one part: player, extras, menu or mic
    .venv/bin/python tests/test_player.py --tab     plus tab recording with real note detection
    .venv/bin/python tests/test_player.py --tab-only      only the tab recording

Uses the installed Chrome, CHROME=/path/to/chrome picks another one. Runs its own server with its own temporary songs,
so your songs stay untouched and several parts can run at the same time.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pretty_midi
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
URL = f"http://127.0.0.1:{PORT}"
MIDI = """
const mk = n => ({name: n, state: "connected", onmidimessage: null});
window.ports = [mk("Test keyboard"), mk("MIDIIN2 (Test keyboard)")];
navigator.requestMIDIAccess = async () => ({inputs: new Map(ports.map((p, i) => [i, p])), onstatechange: null});
window.key = (port, ...d) => ports[port].onmidimessage && ports[port].onmidimessage({data: d});
"""
ROBOT = """() => new Promise(done => { const S = OpenPiano, t0 = performance.now(); let n = 0;
  const f = () => { if (!S.playing || performance.now() - t0 > 60000) return done({pressed: n, finished: !S.playing});
    for (const w of [...S.waiting]) { key(0, 0x90, w.pitch, 80); key(0, 0x80, w.pitch, 0); n++; } requestAnimationFrame(f); }; f(); })"""
# A piano in front of a simulated microphone: plays what the player waits for, or one wrong key
MIC = """
navigator.mediaDevices.getUserMedia = async () => {
  const ac = new AudioContext(), to = ac.createMediaStreamDestination(), bufs = new Map(), noise = ac.createBufferSource(), nb = ac.createBuffer(1, 96000, 48000);
  nb.getChannelData(0).forEach((_, i, a) => a[i] = (Math.random() - .5) * .002); noise.buffer = nb; noise.loop = true; window.room = ac.createGain(); window.piano = ac.createGain(); room.connect(to); piano.connect(to); noise.connect(room); noise.start();
  for (const o of [2, 3, 4, 5, 6]) for (const [n, k] of [["C", 0], ["Ds", 3], ["Fs", 6], ["A", 9]]) { const b = await ac.decodeAudioData(await (await fetch(`/static/sound/${n}${o}.mp3`)).arrayBuffer()), d = b.getChannelData(0); let i = 0; while (Math.abs(d[i]) < .004) i++; bufs.set(12 * (o + 1) + k, [b, i / b.sampleRate]); }
  window.strike = p => { let k = null; for (const m of bufs.keys()) if (k === null || Math.abs(m - p) < Math.abs(k - p)) k = m; const [b, skip] = bufs.get(k), s = ac.createBufferSource(), g = ac.createGain(); s.buffer = b; s.playbackRate.value = 2 ** ((p - k) / 12); g.gain.setValueAtTime(.5, ac.currentTime); g.gain.setTargetAtTime(0, ac.currentTime + .4, .08); s.connect(g).connect(piano); s.start(0, skip); s.stop(ac.currentTime + 1.2); };
  return to.stream; };
window.pianist = () => new Promise(done => { const S = OpenPiano, t0 = performance.now(); let last = "", at = 0, again = 0, n = 0;
  const f = () => { const now = performance.now(); if (!S.playing || now - t0 > 60000) return done({struck: n, again, finished: !S.playing});
    const key = S.waiting.map(w => w.id).join(); if (key && (key !== last ? now - at > 120 : now - at > 900)) { if (key === last) again++; last = key; at = now; for (const w of S.waiting) { strike(w.pitch); n++; } } setTimeout(f, 15); }; f(); });
"""
# The tests make no sound on your speakers: the player is silent, and the recorded tab only sounds inside the browser
QUIET = """
if (!location.search && localStorage.getItem("eop.tour") === null && !sessionStorage.seen) { sessionStorage.seen = 1; localStorage.setItem("eop.tour", 1); }
addEventListener("DOMContentLoaded", () => { if (window.OpenPiano) OpenPiano.sound = "off"; });
if (navigator.mediaDevices) { const real = navigator.mediaDevices.getDisplayMedia.bind(navigator.mediaDevices); navigator.mediaDevices.getDisplayMedia = o => { o.audio.suppressLocalAudioPlayback = true; return real(o); }; }
"""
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


def wide_piece(path: Path):
    """Uses the whole range of a concert grand."""
    pm, piano = pretty_midi.PrettyMIDI(), pretty_midi.Instrument(0)
    piano.notes = [pretty_midi.Note(70, p, i * 0.5, i * 0.5 + 0.45) for i, p in enumerate([21, 30, 45, 60, 72, 88, 98, 102, 108])]
    pm.instruments = [piano]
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
    check("only the keys port is shown", page.text_content("#midi") == "Test keyboard", page.text_content("#midi"))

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
        ev("id => OpenPiano.openSong(id)", song)
        page.wait_for_function("id => OpenPiano.song.id === id", arg=song)
        for hand in "RLB":
            page.click(f'[data-h="{hand}"]')
            ev("seek(0); OpenPiano.speed = 6")
            page.click("#play")
            r = ev(ROBOT)
            need = ev(f"OpenPiano.song.notes.filter(n => '{hand}' === 'B' || n.hand === '{hand}').length")
            check(f"played to the end, hand {hand}", r["finished"] and r["pressed"] == need, f"{r['pressed']}/{need}")
            page.wait_for_selector("#done[open]")
            if page.inner_text("#doneP") != "100%":
                check("a perfect run gets 100%", False, page.inner_text("#doneP"))
            page.click("#doneX")
    page.click("#back")
    page.wait_for_function("$('cont').textContent.includes('Best 100%')")
    check("progress is remembered", True)
    page.go_back()
    page.wait_for_function("OpenPiano.screen === 'play'")
    check("the back button of the browser works", page.is_visible("#play"))

    note = ev("OpenPiano.song.notes[0]")
    want = note["finger"] % 5 + 1
    r = ev("""([id, f]) => fetch(`/api/songs/${OpenPiano.song.id}/note`, {method: 'POST', headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({note_id: id, finger: f})}).then(r => r.json()).then(s => s.notes.find(n => n.id === id).finger)""", [note["id"], want])
    check("a finger can be pinned", r == want)
    ev("id => fetch(`/api/songs/${id}`, {method: 'DELETE'})", imported[0])
    check("a song can be deleted", len(ev("fetch('/api/songs').then(r => r.json())")) == 1)


def extras_tests(page, data: Path):
    """Library, sheet music and import folder."""
    ev = page.evaluate
    page.wait_for_selector("#gLib .card")
    page.click('#side [data-p="exercises"]')
    exercises = page.locator("#exs .ex").count()
    page.click('#side [data-p="pieces"]')
    pieces = page.locator("#gLib .card").count()
    check("library", pieces >= 14 and exercises >= 30, f"{pieces} pieces, {exercises} exercises")
    check("every piece has a cover", ev("[...document.querySelectorAll('#gLib .art')].every(a => a.querySelectorAll('rect').length > 5)"))
    page.click('[data-l="1"]')
    check("filter by level", page.locator("#gLib .card").count() == 3)
    page.fill("#find", "c major scale")
    page.click('#exs .ex[title="C major scale"]')
    page.wait_for_function("OpenPiano.song && OpenPiano.song.title === 'C major scale'")
    right = ev("OpenPiano.song.notes.filter(n => n.hand === 'R').slice(0, 15).map(n => n.finger).join('')")
    left = ev("OpenPiano.song.notes.filter(n => n.hand === 'L').slice(0, 15).map(n => n.finger).join('')")
    check("scale has textbook finger numbers", right == "123123412312345" and left == "543213214321321", f"{right} {left}")
    for view in ("both", "sheet"):
        ev("v => setView(v)", view)
        page.wait_for_function("document.querySelectorAll('#roll g.note').length > 0 && marks.length > 0 && $('roll').style.opacity == 1")
        page.wait_for_timeout(300)
        check(f"every note is on the paper, view {view}", ev("OpenPiano.song.notes.every(n => document.querySelector('#n' + n.id))"))
        pos = ev("[0, 2, 4, 6, 8].map(t => { seek(t); const h = $('head').getBoundingClientRect(), r = $('roll').getBoundingClientRect(); return Math.round((h.top - r.top) / 60) * 1e5 + h.left - r.left; })")
        check(f"the cursor follows, view {view}", pos == sorted(pos) and pos[-1] > pos[0], [round(x) for x in pos])
    page.click('[data-w="fall"]')
    check("sheet and falling notes can be switched", ev("OpenPiano.view") == "both")
    page.click("#flow")
    page.wait_for_function("sheetKey.includes(',p') && $('roll').style.opacity == 1")
    page.wait_for_timeout(400)
    ev("seek(OpenPiano.song.duration - .5)")
    page.wait_for_timeout(900)
    seen = ev("(() => { const h = $('head').getBoundingClientRect(), b = $('paper').getBoundingClientRect(); return h.top >= b.top - 6 && h.top < b.bottom - 40; })()")
    check("the sheet runs downwards next to the falling notes", seen)
    before, g = ev("$('paper').clientHeight"), page.locator("#grip").bounding_box()
    page.mouse.move(g["x"] + 300, g["y"] + 8)
    page.mouse.down()
    page.mouse.move(g["x"] + 300, g["y"] - 92, steps=4)
    page.mouse.up()
    check("the height can be dragged", abs(before - ev("$('paper').clientHeight") - 100) < 14)
    page.click('[data-w="fing"]')
    check("finger numbers can be hidden", not page.locator("#roll g.fing").first.is_visible())
    page.click('[data-w="fing"]')
    page.click('[data-w="fall"]')
    page.click('[data-w="keys"]')
    check("sheet music fills the whole height", ev("$('paper').clientHeight > innerHeight - 170"))
    page.click('[data-w="keys"]')
    page.click('[data-w="fall"]')
    page.click("#flow")
    page.wait_for_function("sheetKey.endsWith(',l') && $('roll').style.opacity == 1")
    page.wait_for_timeout(400)
    ev("seek(3)")
    box = page.locator("#roll g.note .notehead").first.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    check("a click on a printed note opens the correction", page.is_visible("#pop"), page.inner_text("#popT"))
    page.click("#popX")
    xml = ev("fetch(`/api/songs/${OpenPiano.song.id}/musicxml`).then(r => r.text())")
    check("MusicXML", xml.count("<fingering") == ev("OpenPiano.song.notes.length") and "<score-partwise" in xml, f"{len(xml)} characters")
    shutil.copy(ROOT / "demo.mid", data / "import" / "From another tool.mid")
    box = page.locator("#time").bounding_box()
    y = box["y"] + 20
    page.mouse.move(box["x"] + box["width"] * .3, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * .6, y, steps=5)
    page.mouse.up()
    a, b, d = ev("[OpenPiano.a, OpenPiano.b, OpenPiano.song.duration]")
    check("dragging across the timeline loops a part", a is not None and abs(a / d - .3) < .02 and abs(b / d - .6) < .02)
    page.click("#loop")
    check("the loop can be switched off", ev("OpenPiano.a") is None)
    page.reload()
    page.wait_for_function("OpenPiano.song && OpenPiano.song.title === 'C major scale'")
    check("reload keeps the song", page.is_visible("#play"))
    page.keyboard.press("Escape")
    page.wait_for_selector("#gIn .card")
    page.click("#gIn .card")
    page.wait_for_function("OpenPiano.song.title === 'From another tool'", timeout=60000)
    check("import folder", (data / "import" / "done" / "From another tool.mid").exists() and not (data / "import" / "From another tool.mid").exists())
    page.wait_for_function("$('roll').style.opacity == 1 && marks.length > 0")
    ev("post(`/api/songs/${OpenPiano.song.id}/options`, {split: null, transpose: 2}).then(show)")
    page.wait_for_function("OpenPiano.song.options.transpose === 2 && sheetKey.startsWith([OpenPiano.song.id, OpenPiano.song.rev].join())")
    check("sheet follows a transposed song", ev("OpenPiano.song.notes.every(n => document.querySelector('#n' + n.id))"))


def menu_tests(page, data: Path, errors: list):
    """Introduction, menu, files, error messages, keyboards of all sizes, and the explanations in the sheet."""
    ev = page.evaluate
    ev("localStorage.clear()")
    page.reload()
    page.wait_for_selector("#tour[open]")
    for _ in range(4):
        page.click("#tY")
    page.reload()
    page.wait_for_selector("#gLib .card")
    check("the introduction shows once", not page.is_visible("#tour"))
    check("the first start suggests a piece", page.inner_text("#cont h1") == "Minuet in G")

    def drop(name, content):
        page.set_input_files("#file", {"name": name, "mimeType": "application/octet-stream", "buffer": content})

    wav = lambda x: b"RIFF" + (36 + len(x)).to_bytes(4, "little") + b"WAVEfmt " + bytes([16, 0, 0, 0, 1, 0, 1, 0, 0x44, 0xac, 0, 0, 0x88, 0x58, 1, 0, 2, 0, 16, 0]) + b"data" + len(x).to_bytes(4, "little") + x
    for name, content, word in (("notes.pdf", b"%PDF-1.4", "PDF"), ("song.mscz", b"PK", "MuseScore"), ("broken.mid", b"nothing" * 50, "damaged"), ("broken.mp3", b"nothing" * 500, "cannot be read as audio"),
                                ("empty.mp3", b"", "empty"), ("silent.wav", wav(bytes(400000)), "silent"), ("short.wav", wav(b"\x00\x20\x00\xe0" * 5000), "shorter"), ("broken.musicxml", b"<score", "MusicXML"), ("picture.jpg", b"x", "not supported")):
        drop(name, content)
        page.wait_for_selector("#fail[open]", timeout=30000)
        text = page.inner_text("#fT")
        check(f"clear message for {name}", word in text, text[:70])
        page.click("#fX")
    check("nothing is left behind", not list((data / "songs").glob("*")))

    ev("post('/api/library/minuet-in-g', {}).then(start)")
    page.wait_for_function("OpenPiano.song && OpenPiano.screen === 'play'")
    xml, count = ev("fetch(`/api/songs/${OpenPiano.song.id}/musicxml`).then(r => r.text())"), ev("OpenPiano.song.note_count")
    drop("From MuseScore.musicxml", xml.encode())
    page.wait_for_function("OpenPiano.song.title === 'From MuseScore'", timeout=30000)
    check("MusicXML can be opened", ev("OpenPiano.song.note_count") == count and ev("OpenPiano.song.meter.exact"), f"{count} notes")
    page.click("#back")
    page.click('#side [data-p="mine"]')
    page.click(".file .icon")
    page.click('#acts [data-a="rename"]')
    page.fill("#nameI", "Renamed")
    page.click("#nameY")
    page.wait_for_function("document.querySelector('#files b')?.textContent === 'Renamed'")
    check("a song can be renamed", True)
    page.click('#side [data-p="learn"]')
    page.wait_for_function("document.querySelectorAll('#lessons .pap > svg').length === 10")
    check("ten lessons with sheet music", True)
    page.click('#side [data-p="home"]')
    said = {}
    for state, fake in (("blocked", "async () => { throw new DOMException('no', 'NotAllowedError'); }"), ("none", "async () => ({inputs: new Map(), onstatechange: null})"),
                        ("busy", "async () => ({inputs: new Map([[0, {name: 'Piano', state: 'connected', open: async () => { throw new DOMException('busy', 'InvalidAccessError'); }}]]), onstatechange: null})")):
        ev("async f => { window.real ??= navigator.requestMIDIAccess; navigator.requestMIDIAccess = eval(f); bindMidi = null; await midi(); await new Promise(r => setTimeout(r, 50)); }", fake)
        page.click("#in")
        said[state] = ev("S.link") + ": " + page.inner_text("#lT") + (", again" if page.is_visible("#lB") else "")
        page.click("#in")
    ev("navigator.requestMIDIAccess = real; bindMidi = null; midi()")
    page.wait_for_function("S.link === 'ok'")
    check("the player explains why a keyboard does not work", all(v.startswith(k) for k, v in said.items()) and "again" in said["blocked"] and page.is_hidden("#link2"), said)
    fresh = ev("Promise.all([...document.querySelectorAll('script[src]')].map(s => fetch(s.src).then(r => s.src.includes('?v=') && r.headers.get('Cache-Control'))))")
    check("no old scripts after an update", fresh == ["no-cache"] * 3, fresh)
    ev("setTimeout(() => { throw Error('test mistake'); })")
    page.wait_for_selector("#msgC:not([hidden])")
    check("mistakes in the program are shown", "test mistake" in page.inner_text("#msgText"))
    errors.clear()
    page.click("#msgX")
    page.click('#side [data-p="find"]')
    check("sources for free music", page.locator("#sFind a").count() == 4 and page.is_visible("#sFind"))

    ev("post('/api/library/learn-rests', {}).then(start)")
    page.wait_for_function("OpenPiano.song.library === 'learn-rests' && marks.length > 0 && $('roll').style.opacity == 1")
    page.click("#why")
    said = {}
    for kind, word in (("rest", "Quarter rest"), ("note", "middle C"), ("clef", "Treble clef"), ("meterSig", "Time signature"), ("fing", "Finger number"), ("staff", "Staff")):
        ev("c => document.querySelector(`#sheet g.${c}`).dispatchEvent(new MouseEvent('click', {bubbles: true, clientX: 300, clientY: 300}))", kind)
        said[kind] = page.inner_text("#tipT")
        if word not in said[kind]:
            said["wrong"] = kind
    check("signs in the sheet are explained", "wrong" not in said, said)
    page.click("#why")

    path = data / "wide.mid"
    wide_piece(path)
    drop("Wide.mid", path.read_bytes())
    page.wait_for_function("OpenPiano.song.title === 'Wide'")
    moved = {}
    page.click("#more")
    for size, low, high in ((49, 36, 84), (61, 36, 96), (73, 28, 100), (76, 28, 103), (88, 21, 108)):
        page.select_option("#size", str(size))
        page.wait_for_function("n => (OpenPiano.song.options.keys || 61) === n", arg=size)
        a, b, moved[size], shown = ev("[Math.min(...OpenPiano.song.notes.map(n => n.pitch)), Math.max(...OpenPiano.song.notes.map(n => n.pitch)), OpenPiano.song.moved || 0, Object.keys(keys).length]")
        if a < low or b > high or shown != size:
            moved["wrong"] = size
    check("49 to 88 keys, 88 plays every note as written", "wrong" not in moved and moved[88] == 0 < moved[61], moved)
    page.select_option("#size", "61")

    ev("post('/api/library/five-c', {}).then(start)")
    page.wait_for_function("OpenPiano.song.library === 'five-c'")
    page.click("#more")
    page.select_option("#device", "MIDIIN2 (Test keyboard)")
    page.select_option("#oct", "12")
    page.click("#menuX")
    page.click("#play")
    page.wait_for_function("OpenPiano.waiting.length > 0")
    p = ev("OpenPiano.waiting[0].pitch")
    check("only the chosen device is heard", ev("!ports[0].onmidimessage && !!ports[1].onmidimessage"))
    ev("p => key(1, 0x90, p - 12, 80)", p)
    page.wait_for_function("p => !OpenPiano.waiting.some(w => w.pitch === p)", arg=p, timeout=3000)
    check("a keyboard can be shifted by an octave", True)
    page.keyboard.press("Space")


def mic_tests(page):
    ev = page.evaluate
    ev("post('/api/library/five-c', {}).then(start)")
    page.wait_for_function("OpenPiano.song")
    page.click("#in")
    page.click('[data-in="mic"]')
    page.wait_for_function("window.strike && OpenPiano.ear")
    page.wait_for_timeout(600)
    ev("seek(0); OpenPiano.speed = 1.2")
    page.click("#play")
    page.wait_for_function("OpenPiano.waiting.length > 0")
    page.wait_for_timeout(400)
    ev("strike(OpenPiano.waiting[0].pitch + 1)")
    page.wait_for_timeout(700)
    check("microphone: wrong key does not count", ev("OpenPiano.waiting.length") == 1)
    r = ev("pianist()")
    check("microphone: exercise played to the end", r["finished"] and r["again"] <= 2, r)
    page.click("#doneX")
    ev("post('/api/library/chords-c-major', {}).then(start)")
    page.wait_for_function("OpenPiano.song.title.startsWith('C major chord')")
    page.click('[data-h="B"]')
    ev("seek(0); OpenPiano.speed = 2")
    page.click("#play")
    r = ev("pianist()")
    check("microphone: chords with both hands", r["finished"] and r["again"] <= 2, r)
    page.click("#doneX")
    seen = {"good": ev("OpenPiano.ear.health().state")}
    for state, piano, room in (("quiet", .012, .02), ("room", .1, 300), ("clip", 40, 1)):
        ev("([p, r]) => { piano.gain.value = p; room.gain.value = r; OpenPiano.ear.last = []; OpenPiano.ear.hits = 1; }", [piano, room])
        ev("window.hammer = setInterval(() => [60, 64, 67].forEach(strike), 400)")
        page.wait_for_timeout(5000)
        seen[state] = ev("OpenPiano.ear.health().state")
        ev("clearInterval(hammer)")
        page.wait_for_timeout(1300)
    page.click("#in")
    page.wait_for_timeout(300)
    check("microphone: says when it cannot hear well", all(k == v for k, v in seen.items()) and page.is_visible("#health"), f"{seen}, shows: {page.inner_text('#hT')}")


def tab_test(ctx, page):
    src = ctx.new_page()
    src.route("http://source.localhost/**", lambda r: r.fulfill(content_type="audio/webm", path=str(ROOT / "test.webm"))
              if r.request.url.endswith("webm") else r.fulfill(content_type="text/html", body="<title>Open-Piano-Test-Source</title><audio id=a src='/x.webm'></audio>"))
    src.goto("http://source.localhost/")
    page.bring_to_front()
    page.wait_for_selector("#gLib .card")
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
    page.wait_for_selector("#report[open]")
    check("report about a clear piano recording", page.evaluate("OpenPiano.song.analysis.trust") >= 88, page.inner_text("#rT") + " " + page.inner_text("#rP"))


def main():
    data = Path(tempfile.mkdtemp())
    server = subprocess.Popen([sys.executable, "server.py", "--no-browser"], cwd=ROOT, env=os.environ | {"OPEN_PIANO_PORT": str(PORT), "OPEN_PIANO_DATA": str(data)})
    part = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    try:
        assert wait_server(), "server does not start"
        with sync_playwright() as p:
            exe = os.environ.get("CHROME")
            tab = bool({"--tab", "--tab-only"} & set(sys.argv))
            args = ["--headless=new", "--autoplay-policy=no-user-gesture-required", "--auto-select-tab-capture-source-by-title=Open-Piano-Test-Source"]
            if sys.platform.startswith("linux"):
                args.append("--no-sandbox")
            browser = p.chromium.launch(executable_path=exe, channel=None if exe else "chrome", args=args, ignore_default_args=["--mute-audio"] if tab else None)
            ctx = browser.new_context(viewport={"width": 1440, "height": 860})
            ctx.add_init_script(MIDI + MIC + QUIET)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(URL)
            page.wait_for_timeout(800)
            if "--tab-only" not in sys.argv:
                if part in (None, "player"):
                    player_tests(page)
                if part in (None, "extras"):
                    extras_tests(page, data)
                if part in (None, "menu"):
                    menu_tests(page, data, errors)
                if part in (None, "mic"):
                    mic_tests(page)
            if tab:
                tab_test(ctx, page)
            check("no errors in the browser", not errors, errors or "")
            browser.close()
    finally:
        server.terminate()
        server.wait(20)
        shutil.rmtree(data, ignore_errors=True)
    print("\nALL OK" if not failed else f"\n{len(failed)} ERRORS: " + ", ".join(failed))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
