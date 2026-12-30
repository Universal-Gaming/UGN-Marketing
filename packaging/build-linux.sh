#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
stage="$PWD/dist/UGN-Marketing-Preview-26-Linux-x64"
mkdir -p "$stage/runtime" "$stage/web"
cp -r workspace/studio workspace/migrations "$stage/"
cp workspace/launch.py workspace/README.md workspace/requirements.txt "$stage/"
cp -r workspace/web/dist "$stage/web/"
prefix="$(python -c 'import sys; print(sys.base_prefix)')"
cp -aL "$prefix/bin" "$prefix/lib" "$stage/runtime/"
# Bundle runtime-specific dependencies, not the build environment's tests or tools.
rm -rf "$stage/runtime/lib/python3.12/site-packages"
python -m pip install --only-binary=:all: --target "$stage/runtime/lib/python3.12/site-packages" -r workspace/requirements.txt
cat > "$stage/UGN-Marketing" <<'LAUNCH'
#!/bin/sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
export PYTHONHOME="$ROOT/runtime"
export LD_LIBRARY_PATH="$ROOT/runtime/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONNOUSERSITE=1
exec "$ROOT/runtime/bin/python3.12" "$ROOT/launch.py" "$@"
LAUNCH
chmod +x "$stage/UGN-Marketing"
find "$stage" -type d -name __pycache__ -prune -exec rm -rf {} +
# Do not package runtime output or users' data.
rm -rf "$stage/data"
mkdir -p dist
tar -C dist -czf "$stage.tar.gz" "$(basename "$stage")"
sha256sum "$stage.tar.gz"
