#!/usr/bin/env bash
set -eu
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
export PYTHONPATH="$root/src/layer/python:$root${PYTHONPATH:+:$PYTHONPATH}"
python="$root/.venv/bin/python"
if [ ! -x "$python" ]; then
  printf '%s\n' 'Create .venv and install requirements-dev.txt first.' >&2
  exit 1
fi
exec "$python" -u -m local.server --host 0.0.0.0 --port 8000 --https --seed 25
