"""Trains the small net behind the microphone mode and writes static/ear-model.js. About ten minutes on a desktop PC.

    .venv/bin/python -m pip install playwright
    .venv/bin/python tools/train_ear.py                 train on both sounds
    .venv/bin/python tools/train_ear.py --only synth    leave the grand piano out, to test on a sound the net has never heard

All training sound is generated here: synthetic pianos with random overtones, and the grand piano samples in static/sound,
each through random rooms, microphones and noise. No recordings of other people are involved.
"""
import argparse
import base64
import functools
import http.server
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SIZE = 61 * 3 + 2


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128

    def handle_error(self, *a): pass


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


def serve() -> int:
    srv = Server(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_port


def in_chrome(port: int, jobs: list[tuple[str, dict]], model: str = "/static/ear-model.js") -> list:
    """Runs functions of ear_sim.js one after the other in one browser."""
    with sync_playwright() as p:
        exe = os.environ.get("CHROME")
        b = p.chromium.launch(executable_path=exe, channel=None if exe else "chrome", args=["--headless=new"])
        page = b.new_page()
        page.goto(f"http://127.0.0.1:{port}/tools/")
        for f in ([model] if (ROOT / model.lstrip("/")).exists() else []) + ["/static/ear.js", "/tools/ear_sim.js"]:
            page.add_script_tag(url=f)
        out = [page.evaluate(f"a => {name}(a)", arg) for name, arg in jobs]
        b.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["grand", "synth"])
    ap.add_argument("--clips", type=int, default=192)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default="static/ear-model.js")
    ap.add_argument("--data", help="reuse or save the generated examples")
    a = ap.parse_args()
    t0 = time.time()
    kinds = ["grand", "synth"]
    if a.data and Path(a.data).exists():
        z = np.load(a.data)
        D, G, S = z["D"], z["G"], z["S"]
    else:
        port = serve()
        clips = [("training", {"timbre": kinds[i % len(kinds)], "seed": 1000 + i, "seconds": 24}) for i in range(a.clips)]
        with ThreadPoolExecutor(a.workers) as ex:
            order = [clips[w::a.workers * 4] for w in range(a.workers * 4)]
            res = [x for r in ex.map(lambda c: in_chrome(port, c), order) for x in r]
        parts = [np.frombuffer(base64.b64decode(r), np.int8).reshape(-1, SIZE + 1) for r in res]
        D = np.concatenate(parts)
        G = np.concatenate([np.full(len(p), i) for i, p in enumerate(parts)])
        S = np.concatenate([np.full(len(p), c["timbre"] == "grand") for p, (_, c) in zip(parts, (c for o in order for c in o))])
        if a.data:
            np.savez(a.data, D=D, G=G, S=S)
    if a.only:
        D, G = D[S == (a.only == "grand")], G[S == (a.only == "grand")]
    print(f"{len(D)} examples, {D[:, -1].mean():.0%} struck, {time.time() - t0:.0f} s", flush=True)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    torch.manual_seed(0)
    X = torch.from_numpy(D[:, :-1].copy()).to(dev).float() / 127
    Y = torch.from_numpy(D[:, -1].copy()).to(dev).float()
    held = torch.from_numpy(G % 10 == 0).to(dev)
    tr, te = torch.nonzero(~held)[:, 0], torch.nonzero(held)[:, 0]
    net = torch.nn.Sequential(torch.nn.Linear(SIZE, 64), torch.nn.ReLU(), torch.nn.Linear(64, 32), torch.nn.ReLU(), torch.nn.Linear(32, 1)).to(dev)
    steps, size = 14000, 2048
    opt = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=0.02)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, 4e-3, total_steps=steps)
    for i in range(steps):
        k = tr[torch.randint(len(tr), (size,), device=dev)]
        x = X[k] + torch.randn(size, SIZE, device=dev) * 0.03
        loss = torch.nn.functional.binary_cross_entropy_with_logits(net(x)[:, 0], Y[k])
        opt.zero_grad()
        loss.backward()
        opt.step()
        sched.step()
    with torch.inference_mode():
        out = net(X[te])[:, 0]
        for lim in (-1, 0, 1, 2):
            print(f"limit {lim}: struck found {(out[Y[te] == 1] > lim).float().mean():.1%}, silent ignored {(out[Y[te] == 0] <= lim).float().mean():.1%}")
    raw, layers = b"", []
    for m in net:
        if isinstance(m, torch.nn.Linear):
            w, b = m.weight.detach().cpu().numpy(), m.bias.detach().cpu().numpy()
            s = float(max(np.abs(w).max(), np.abs(b).max()) / 32767)
            raw += np.round(w / s).astype("<i2").tobytes() + np.round(b / s).astype("<i2").tobytes()
            layers.append([w.shape[1], w.shape[0], s])
    (ROOT / a.out).write_text("// Made by tools/train_ear.py from generated sound. Part of this project, same license.\n"
                              f"const EAR_MODEL = {json.dumps({'layers': layers, 'data': base64.b64encode(raw).decode()})};\n"
                              "globalThis.EAR_MODEL = EAR_MODEL;\n", encoding="utf-8", newline="\n")
    print(f"wrote {a.out}, {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
