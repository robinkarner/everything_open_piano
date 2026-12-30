# Everything Open Piano: notes for further work

Turns a piano recording into practice material with finger numbers and plays along with a MIDI keyboard. Runs locally, the target system is Windows with Chrome or Edge.

## Structure

- `start.bat`, `start.sh`: set everything up on the first start, afterwards they only start. `.venv/ready.txt` is a copy of `requirements.txt` and marks a finished setup.
- `pipeline.py`: load audio, correct tuning, find notes (Transkun), separate hands (`split_hands`, beam search), fit to the keyboard (`KEYS`), plan fingers (lumikey model plus grip rules). `build()` always recomputes everything from the raw notes, the options and the corrections (`locks`).
- `score.py`: sheet music. Notes with `q` and `d` (position and length in quarter notes) become MusicXML, Verovio turns that into SVG, notes keep the ids `n<id>`. MIDI files have an exact grid, for recordings `add_grid` estimates one.
- `library.py`, `library/`: public domain pieces with `catalog.json`, generated exercises with pinned finger numbers, and the lessons about reading music (`LESSONS`).
- `quality.py`: the report after a recording. Calibrated with `tools/check_quality.py`, run it after changes there.
- `server.py`: FastAPI, 127.0.0.1:8077 only (`OPEN_PIANO_PORT` changes the port, `OPEN_PIANO_DATA` the folder with `songs/` and `import/`), no login. Checks Host and Origin.
- `static/index.html`: the whole player in one file, no build step. State lives in `window.OpenPiano`.
- `static/coach.js`: smart repeat. When a passage comes back, how, and when it moves on. The rules are at the top of the file.
- `static/ear.js`, `static/ear-model.js`: microphone mode. It only answers whether an expected key was struck. The net is made by `tools/train_ear.py`, never edit it by hand.
- `models.py`: downloads a fixed revision of the finger number model to `model/` and verifies checksums.
- `selftest.py`: self-test after setup.
- `songs/`, `import/` and `model/` are created locally and do not belong in the repo.

## Testing

```
.venv/bin/python selftest.py
.venv/bin/python -m pip install playwright
.venv/bin/python tests/test_player.py --tab
.venv/bin/python tests/test_practice.py
.venv/bin/python tests/test_ear.py
```

On Windows `.venv\Scripts\python.exe`. Run after every change to the player or the pipeline, `test_practice.py` after changes to `coach.js`, `test_ear.py` after changes to the microphone mode. The tests use their own port and song folder.

## Rules

- No code in the repo that downloads from music or video platforms, not even as an example. Private sources belong in `local_source.py`, which is in `.gitignore`.
- Do not commit other people's model weights or songs. The library takes public domain only, for the piece and for the file, with its source in `catalog.json`. Add new third-party parts to `THIRD_PARTY.md`.
- Install `transkun` only with `--no-deps`: its dependency `ncls` has no ready-made build for Windows with Python 3.12, and it is not needed.
- Always change torch and torchaudio in `start.bat` and `start.sh` together. Also change a line in `requirements.txt`, otherwise existing installations skip the update.
- `.bat` files: ASCII and CRLF only.
- Change accuracy claims in the README only with measured numbers.
- Everything in English, short and friendly. Write "finger numbers", not "fingering".

## Open

- Confirm: macOS, `start.sh` on Linux
- More convenient on Windows: desktop shortcut, own window instead of a browser tab, no console window
- Try the microphone mode with real pianos and rooms
