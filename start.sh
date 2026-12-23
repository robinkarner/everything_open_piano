#!/usr/bin/env bash
# Linux and macOS: sets everything up on the first start, afterwards it only starts.
# --no-browser is for machines without a screen. TORCH_INDEX overrides the PyTorch source.
set -euo pipefail
cd "$(dirname "$0")"

if ! cmp -s requirements.txt .venv/ready.txt || ! .venv/bin/python -c "" 2>/dev/null; then
  if [ -z "${TORCH_INDEX:-}" ]; then
    if [ "$(uname)" = Darwin ]; then TORCH_INDEX=https://pypi.org/simple
    elif command -v nvidia-smi >/dev/null; then TORCH_INDEX=https://download.pytorch.org/whl/cu128
    else TORCH_INDEX=https://download.pytorch.org/whl/cpu; fi
  fi
  if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
    PY=${PYTHON:-python3.12}
    command -v "$PY" >/dev/null || { echo "Python 3.12 is missing. Or use: PYTHON=/path/to/python3.12 ./start.sh"; exit 1; }
    echo "[1/5] Creating a separate Python environment ..."
    "$PY" -m venv --clear .venv
  fi
  PIP=".venv/bin/python -m pip install --disable-pip-version-check -q"
  echo "[2/5] PyTorch from $TORCH_INDEX ..."
  $PIP torch==2.11.0 torchaudio==2.11.0 --index-url "$TORCH_INDEX"
  echo "[3/5] Other packages ..."
  $PIP -r requirements.txt
  $PIP --no-deps transkun==2.0.1 moduleconf==0.1.4
  echo "[4/5] Finger number model ..."
  .venv/bin/python models.py
  echo "[5/5] Self-test ..."
  .venv/bin/python selftest.py
  cp requirements.txt .venv/ready.txt
fi

exec .venv/bin/python server.py "$@"
