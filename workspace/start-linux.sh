#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
.venv/bin/python -m pip install -r requirements.txt
if [ ! -f web/dist/index.html ]; then (cd web && npm ci && npm run build); fi
exec .venv/bin/python launch.py "$@"
