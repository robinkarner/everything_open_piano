"""Downloads the finger number model once from its original repo and verifies the checksums.

The model is not part of this repo, see THIRD_PARTY.md.
"""
import hashlib
import ssl
import sys
import urllib.request
from pathlib import Path

FOLDER = Path(__file__).parent.resolve() / "model"
REVISION = "e03c0da6bfe6b4299dbdacb421bd5792f1721631"
SOURCE = f"https://raw.githubusercontent.com/lumikey/piano-fingering-model/{REVISION}/"
FILES = {
    "python/model.py": ("model.py", "59a61b0e53295770c6f1bc3367582c678dcec53044e381ae0a3d6f13aaf87391"),
    "python/inference.py": ("inference.py", "053adfb6327b57a4beaeb8d9529c40582af88c2e550467c361386a6ec53e7ffe"),
    "checkpoints/fingering_transformer_left.pt": (
        "checkpoints/fingering_transformer_left.pt",
        "f67cc9dc8aed1f169a519f6825324c2ee50186cb36e0f085efdcfc4ed19babb7"),
    "checkpoints/fingering_transformer_right.pt": (
        "checkpoints/fingering_transformer_right.pt",
        "1e14e3c4f7a1b03d3f93740799ac2fd61930e453dfaaa38e88334d549e1a5097"),
}


def download() -> None:
    ctx = None
    if sys.platform == "darwin":  # Python from python.org ships without certificates on macOS
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    for source, (target, checksum) in FILES.items():
        f = FOLDER / target
        if f.exists() and hashlib.sha256(f.read_bytes()).hexdigest() == checksum:
            continue
        with urllib.request.urlopen(SOURCE + source, timeout=60, context=ctx) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != checksum:
            raise RuntimeError(f"Checksum mismatch: {source}")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)


if __name__ == "__main__":
    download()
    print("Finger number model is ready.")
