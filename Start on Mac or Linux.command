#!/bin/bash
# Double-click me. The first start installs everything into this folder; later starts take seconds.
cd "$(dirname "$0")" || exit 1
PY=""
for p in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then PY="$p"; break; fi
done
if [ -z "$PY" ]; then echo "Please install Python 3.10 or newer from https://www.python.org/downloads/ and try again."; read -r -p "Press Enter to close."; exit 1; fi
if [ ! -x .venv/bin/spectral-index-studio ]; then
  echo "First start: installing. This takes a minute or two."
  "$PY" -m venv .venv && .venv/bin/python -m pip install --quiet --upgrade pip && .venv/bin/python -m pip install --quiet . || { echo "The installation failed."; read -r -p "Press Enter to close."; exit 1; }
fi
exec .venv/bin/spectral-index-studio
