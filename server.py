"""Everything Open Piano: local server.

Listens on 127.0.0.1 only. It has no login, so never expose it to the internet.
"""
import os
import shutil
import socket
import sys
import threading
import time
import uuid
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import pipeline as p

PORT = int(os.environ.get("OPEN_PIANO_PORT", 8077))
MAX_UPLOAD = 300 * 1024 * 1024
app = FastAPI(title="Everything Open Piano", docs_url=None, redoc_url=None, openapi_url=None)
JOBS: dict[str, dict] = {}
AUDIO = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".opus", ".webm", ".mp4", ".aac"}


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


@app.exception_handler(p.PipelineError)
def pipeline_error(_: Request, exc: p.PipelineError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


def public(song: dict) -> dict:
    return {k: v for k, v in song.items() if k not in ("raw", "locks")}


def start_job(**kw) -> dict:
    job = JOBS[uuid.uuid4().hex[:10]] = {"status": "running", "step": "Starting ...", "progress": 3}
    job_id = next(k for k, v in JOBS.items() if v is job)

    def progress(step, pct):
        job.update(step=step, progress=pct)

    def work():
        try:
            song = p.import_song(progress, **kw)
            job.update(status="done", step="Done", progress=100, song_id=song["id"])
        except p.PipelineError as exc:
            job.update(status="error", step=str(exc))
        except Exception as exc:  # unexpected: details to the window, short version to the browser
            import traceback
            traceback.print_exc()
            job.update(status="error", step=f"Unexpected error: {type(exc).__name__}: {exc}"[:300])
        finally:
            if kw.get("file"):
                shutil.rmtree(kw["file"].parent, ignore_errors=True)

    threading.Thread(target=work, daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/status")
def status():
    """Tells the player whether there is a private source for links."""
    return {"links": (p.BASE_DIR / "local_source.py").exists()}


@app.get("/")
def index():
    return FileResponse(p.BASE_DIR / "static" / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/songs")
def songs():
    out = []
    for f in sorted(p.SONGS_DIR.glob("*/song.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            s = p.load(f.parent.name)
            out.append({k: s[k] for k in ("id", "title", "note_count", "duration")})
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
    if suffix not in AUDIO | {".mid", ".midi"}:
        raise HTTPException(400, "Please choose a MIDI or audio file (mid, mp3, wav, m4a, flac, ogg).")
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


app.mount("/static", StaticFiles(directory=str(p.BASE_DIR / "static")), name="static")


def open_browser():
    time.sleep(1.5)
    webbrowser.open(f"http://127.0.0.1:{PORT}")


def already_running() -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


if __name__ == "__main__":
    if already_running():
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
