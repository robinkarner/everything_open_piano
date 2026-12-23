# Everything Open Piano: notes for further work

Turns a piano recording into practice material with finger numbers and plays along with a MIDI keyboard. Runs locally, the target system is Windows with Chrome or Edge.

## Structure

- `start.bat`, `start.sh`: set everything up on the first start, afterwards they only start. `.venv/ready.txt` is a copy of `requirements.txt` and marks a finished setup.
- `pipeline.py`: load audio, correct tuning, find notes (Transkun), separate hands (`split_hands`, beam search), fit to 61 keys, plan fingers (lumikey model plus grip rules). `build()` always recomputes everything from the raw notes, the options and the corrections (`locks`).
- `server.py`: FastAPI, 127.0.0.1:8077 only (`OPEN_PIANO_PORT` changes the port), no login. Checks Host and Origin.
- `static/index.html`: the whole player in one file, no build step. State lives in `window.OpenPiano`.
- `models.py`: downloads a fixed revision of the finger number model to `model/` and verifies checksums.
- `selftest.py`: self-test after setup.
- `songs/` and `model/` are created locally and do not belong in the repo.

## Testing

```
.venv/bin/python selftest.py
.venv/bin/python -m pip install playwright
.venv/bin/python tests/test_player.py --tab
```

On Windows `.venv\Scripts\python.exe`. Run after every change to the player or the pipeline.

## Rules

- No code in the repo that downloads from music or video platforms, not even as an example. Private sources belong in `local_source.py`, which is in `.gitignore`.
- Do not commit model weights or other people's songs. Add new third-party parts to `THIRD_PARTY.md`.
- Install `transkun` only with `--no-deps`: its dependency `ncls` has no ready-made build for Windows with Python 3.12, and it is not needed.
- Always change torch and torchaudio in `start.bat` and `start.sh` together. Also change a line in `requirements.txt`, otherwise existing installations skip the update.
- `.bat` files: ASCII and CRLF only.
- Change accuracy claims in the README only with measured numbers.
- Everything in English, short and friendly. Write "finger numbers", not "fingering".

## Open

- Confirm: macOS, `start.sh` on Linux
- More convenient on Windows: desktop shortcut, own window instead of a browser tab, no console window
- Microphone instead of MIDI
