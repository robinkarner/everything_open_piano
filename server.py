"""Everything Open Piano: local server.

Listens on 127.0.0.1 only. It has no login, so never expose it to the internet.
"""
import functools
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
import urllib.request
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import library
import pipeline as p
import score

PORT = int(os.environ.get("OPEN_PIANO_PORT", 8077))
MAX_UPLOAD = 300 * 1024 * 1024
app = FastAPI(title="Everything Open Piano", docs_url=None, redoc_url=None, openapi_url=None)
JOBS: dict[str, dict] = {}


def allowed_host(host: str) -> bool:
    return host in ("127.0.0.1", "localhost") or host.endswith(".ts.net")


@app.middleware("http")
async def guard(request: Request, call_next):
    """Own addresses only, and changes only from our own page. Otherwise any website could interfere."""
    host = request.headers.get("host", "")
    origin = request.headers.get("origin")
    if not allowed_host(urlsplit("//" + host).hostname or ""):
        return JSONResponse({"detail": "Unknown address."}, status_code=403)
    if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != host:
        return JSONResponse({"detail": "Request from another site."}, status_code=403)
    if int(request.headers.get("content-length") or 0) > MAX_UPLOAD:
        return JSONResponse({"detail": "The file is larger than 300 MB."}, status_code=413)
    return await call_next(request)


class Link(BaseModel):
    url: str


class NoteEdit(BaseModel):
    note_id: int
    finger: int | None = Field(None, ge=1, le=5)
    hand: str | None = Field(None, pattern="^[LR]$")


class Options(BaseModel):
    split: int | None = Field(None, ge=36, le=84)
    transpose: int = Field(0, ge=-11, le=11)
    meter: int | None = Field(None, ge=2, le=6)  # beats per bar and shifted bar lines, for recordings
    shift: int = Field(0, ge=0, le=5)
    keys: int = Field(61)  # size of the keyboard


class Practice(BaseModel):
    score: int | None = Field(None, ge=0, le=100)  # unknown with the microphone, it cannot tell wrong keys
    seconds: int = Field(ge=0, le=36000)


class Inbox(BaseModel):
    name: str


@app.exception_handler(p.PipelineError)
def pipeline_error(_: Request, exc: p.PipelineError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


def public(song: dict) -> dict:
    return {k: v for k, v in song.items() if k not in ("raw", "locks")}


def stamp() -> str:
    """Changes with every update of the program."""
    files = [*p.BASE_DIR.glob("*.py"), *(p.BASE_DIR / "static").glob("*.*")]
    return format(max(f.stat().st_mtime_ns for f in files), "x")


STAMP = stamp()


def start_job(keep: bool = False, **kw) -> dict:
    job = JOBS[uuid.uuid4().hex[:10]] = {"status": "running", "step": "Starting ...", "progress": 3}
    job_id = next(k for k, v in JOBS.items() if v is job)

    def progress(step, pct):
        job.update(step=step, progress=pct)

    def work():
        try:
            song = p.import_song(progress, **kw)
            if keep:  # from the import folder: move it out of the way, never delete it
                done = p.IMPORT_DIR / "done"
                done.mkdir(exist_ok=True)
                kw["file"].replace(done / kw["file"].name)
            job.update(status="done", step="Done", progress=100, song_id=song["id"])
        except p.PipelineError as exc:
            job.update(status="error", step=str(exc))
        except Exception as exc:  # unexpected: details to the window, short version to the browser
            import traceback
            traceback.print_exc()
            job.update(status="error", step=f"Unexpected error: {type(exc).__name__}: {exc}"[:300])
        finally:
            if kw.get("file") and not keep:
                shutil.rmtree(kw["file"].parent, ignore_errors=True)

    threading.Thread(target=work, daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/status")
def status():
    """Tells the player whether there is a private source for links."""
    return {"app": "everything-open-piano", "links": (p.BASE_DIR / "local_source.py").exists(), "outdated": stamp() != STAMP}


@app.get("/")
def index():
    html = (p.BASE_DIR / "static" / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace('.js"></script>', f'.js?v={stamp()}"></script>'), headers={"Cache-Control": "no-cache"})


@app.get("/api/songs")
def songs():
    out = []
    for f in sorted(p.SONGS_DIR.glob("*/song.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            s = p.load(f.parent.name)
            out.append({k: s[k] for k in ("id", "title", "note_count", "duration")} | {"preview": preview(s["notes"])}
                       | {"library": s.get("library"), "composer": s.get("composer", ""), "practice": s.get("practice"), "source": s.get("source", ""),
                          "trust": (s.get("analysis") or {}).get("trust"), "added": s.get("added") or int(f.parent.stat().st_ctime)})
        except Exception:
            continue
    return out


@app.get("/api/songs/{song_id}")
def song(song_id: str):
    return public(p.load(song_id))


@app.get("/api/songs/{song_id}/midi")
def midi(song_id: str):
    p.load(song_id)
    return FileResponse(p.song_dir(song_id) / "notes.mid", filename=f"{song_id}.mid", media_type="audio/midi")


def with_meter(song_id: str) -> dict:
    s = p.load(song_id)
    return s if "meter" in s else p.build(s)


@app.get("/api/songs/{song_id}/sheet")
def sheet(song_id: str, layout: str = "line", width: int = 1400):
    """Engraved sheet music as SVG. Notes carry the ids n<id>."""
    s = with_meter(song_id)
    return {"svg": score.to_svg(s, "page" if layout == "page" else "line", max(500, min(3000, width))), "exact": s["meter"]["exact"]}


@app.get("/api/songs/{song_id}/musicxml")
def musicxml(song_id: str):
    return Response(score.to_musicxml(with_meter(song_id)), media_type="application/vnd.recordare.musicxml+xml",
                    headers={"Content-Disposition": f'attachment; filename="{song_id}.musicxml"'})


class Rename(BaseModel):
    title: str = Field(min_length=1, max_length=120)


@app.post("/api/songs/{song_id}/title")
def rename(song_id: str, req: Rename):
    s = p.load(song_id)
    s["title"] = req.title.strip() or s["title"]
    p.save(s)
    return {"title": s["title"]}


@app.post("/api/folder/{which}")
def open_folder(which: str):
    """Shows the folder with the songs or the import folder in the file manager of this PC."""
    folder = {"songs": p.SONGS_DIR, "import": p.IMPORT_DIR}.get(which)
    if folder is None:
        raise HTTPException(404, "Unknown folder")
    if sys.platform == "win32":
        os.startfile(folder)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])
    return {"folder": str(folder)}


@functools.cache
def lesson_sheet(key: str) -> str:
    raw, meter, locks = library.exercise_notes(key)
    notes = [n | {"hand": locks[str(n["id"])]["hand"], "finger": locks[str(n["id"])]["finger"]} for n in raw]
    return score.to_svg({"title": "", "notes": notes, "meter": meter, "options": {"transpose": 0}}, "line")[0]


@app.get("/api/lesson/{key}")
def lesson(key: str):
    if not library.EXERCISES.get(key, {}).get("text"):
        raise HTTPException(404, "Unknown lesson")
    return {"svg": lesson_sheet(key)}


practice_lock = threading.Lock()


@app.post("/api/songs/{song_id}/practice")
def practice(song_id: str, req: Practice):
    """Remembers a finished run: how often, the best score and the total time."""
    with practice_lock:  # two runs that end at once must both count
        s = p.load(song_id)
        old = s.get("practice") or {"runs": 0, "best": 0, "seconds": 0}
        s["practice"] = {"runs": old["runs"] + 1, "best": max(old["best"], req.score or 0), "seconds": old["seconds"] + req.seconds, "last": int(time.time())}
        p.save(s)
    return s["practice"]


def preview(notes: list[dict]) -> list[list]:
    """The first seconds of a song as small bars for its cover: start, pitch, length (0 to 1), right hand or not."""
    t0 = min((n["start"] for n in notes), default=0)
    return [[round((n["start"] - t0) / 12, 3), round((n["pitch"] - 36) / 60, 3), round(min(12 - n["start"] + t0, n["end"] - n["start"]) / 12, 3),
             int(n["hand"] == "R")] for n in notes if n["start"] < t0 + 12]


@functools.cache
def covers() -> dict[str, list]:
    out = {}
    for key in library.PIECES:
        notes, _ = p.read_midi(library.FOLDER / f"{key}.mid", from_audio=False)
        two = {n["track"] for n in notes} == {0, 1}
        out[key] = preview([n | {"hand": "R" if (n["track"] == 0 if two else n["pitch"] >= 60) else "L"} for n in notes])
    return out


@app.get("/api/library")
def library_list():
    return [x | {"preview": covers().get(x["key"], [])} for x in library.listing()]


@app.post("/api/library/{key}")
def library_open(key: str):
    return public(p.library_song(key))


def inbox_files() -> list[Path]:
    return sorted((f for f in p.IMPORT_DIR.iterdir() if f.is_file() and f.suffix.lower() in p.AUDIO | p.MIDI | p.SCORES), key=lambda f: f.stat().st_mtime, reverse=True)


@app.get("/api/inbox")
def inbox():
    """Files that any other tool put into the folder import/."""
    return [f.name for f in inbox_files()]


@app.post("/api/inbox")
def inbox_open(req: Inbox):
    f = next((f for f in inbox_files() if f.name == req.name), None)
    if f is None:
        raise HTTPException(404, "This file is no longer in the import folder.")
    return start_job(file=f, title=f.stem, keep=True)


@app.delete("/api/songs/{song_id}")
def delete(song_id: str):
    p.load(song_id)
    shutil.rmtree(p.song_dir(song_id))
    return {"ok": True}


@app.post("/api/import/link")
def import_link(req: Link):
    return start_job(url=req.url.strip())


@app.post("/api/import/file")
async def import_file(file: UploadFile = File(...), title: str = Form("")):
    name = Path(file.filename or "Song").name
    suffix = Path(name).suffix.lower()
    if suffix not in p.AUDIO | p.MIDI | p.SCORES:
        known = {".pdf": "A PDF is a picture of the notes, the player cannot read it. Look for the same piece as MIDI or MusicXML.",
                 ".mscz": "MuseScore files cannot be read directly. In MuseScore, choose File, Export and then MusicXML or MIDI.",
                 ".zip": "Please unpack the ZIP file first and choose the MIDI, MusicXML or audio file inside."}
        raise HTTPException(400, known.get(suffix, f"{suffix or 'This kind of file'} is not supported. These work: MP3, WAV, M4A, FLAC, OGG, MIDI and MusicXML."))
    d = p.SONGS_DIR / f"tmp_{uuid.uuid4().hex[:8]}"
    d.mkdir()
    target = d / f"upload{suffix}"
    target.write_bytes(await file.read())
    return start_job(file=target, title=title.strip() or Path(name).stem)


@app.get("/api/jobs/{job_id}")
def job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "Unknown job")
    return JOBS[job_id]


@app.post("/api/songs/{song_id}/note")
def edit_note(song_id: str, req: NoteEdit):
    """Pin a finger or a hand. All fingers that are not pinned are planned again around it."""
    s = p.load(song_id)
    if not any(n["id"] == req.note_id for n in s["raw"]):
        raise HTTPException(404, "Note not found")
    lock = s["locks"].setdefault(str(req.note_id), {})
    if req.hand:
        lock["hand"] = req.hand
        lock.pop("finger", None)
    if req.finger:
        lock["finger"] = req.finger
    return public(p.build(s))


@app.post("/api/songs/{song_id}/options")
def options(song_id: str, req: Options):
    s = p.load(song_id)
    if req.transpose != s["options"]["transpose"]:  # different key, different fingers
        for lock in s["locks"].values():
            lock.pop("finger", None)
    s["options"] = req.model_dump()
    return public(p.build(s))


class Static(StaticFiles):
    """The browser asks each time whether a file has changed. Otherwise it mixes old scripts with a new page after an update."""

    def file_response(self, *args, **kw):
        r = super().file_response(*args, **kw)
        r.headers["Cache-Control"] = "no-cache"
        return r


app.mount("/static", Static(directory=str(p.BASE_DIR / "static")), name="static")


def open_browser():
    time.sleep(1.5)
    webbrowser.open(f"http://127.0.0.1:{PORT}")


def who_is_there(port: int) -> str:
    """'free', 'us', or 'other' when a different program uses the port."""
    with socket.socket() as s:
        s.settimeout(1)
        if s.connect_ex(("127.0.0.1", port)):
            return "free"
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=3) as r:
            return "us" if "links" in json.loads(r.read(2000)) else "other"
    except (OSError, ValueError, TypeError):
        return "other"


if __name__ == "__main__":
    there = who_is_there(PORT)
    while there == "other":
        print(f"  Port {PORT} is used by another program, trying the next one.")
        PORT += 1
        there = who_is_there(PORT)
    if there == "us":
        print(f"\n  Port {PORT} is already in use. Everything Open Piano is probably open in another window.")
        print(f"  Address: http://127.0.0.1:{PORT}\n")
        if "--no-browser" not in sys.argv:
            webbrowser.open(f"http://127.0.0.1:{PORT}")
        sys.exit(0)
    for old in p.SONGS_DIR.glob("tmp_*"):
        shutil.rmtree(old, ignore_errors=True)
    print(f"\n  Everything Open Piano runs on http://127.0.0.1:{PORT}  ({'graphics card' if p.DEVICE == 'cuda' else 'processor only'})")
    print("  Keep this window open. Close it to quit.\n")
    if "--no-browser" not in sys.argv:
        threading.Thread(target=open_browser, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
