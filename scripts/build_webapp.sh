#!/usr/bin/env bash
# Build the webapp and copy it into the backend package so a `uv build` wheel
# bundles the UI (T10 / #55 / #196). Run before `uv build`:
#
#   ./scripts/build_webapp.sh
#   uv build
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WEBAPP="$ROOT/webapp"
STATIC="$ROOT/backend/brainmarks/static"

if [ ! -d "$WEBAPP" ]; then
  echo "error: no webapp/ directory at $ROOT (expected a source checkout)" >&2
  exit 1
fi

echo "Installing webapp deps (npm ci)..."
npm ci --prefix "$WEBAPP"

echo "Building webapp (vite)..."
npm run build --prefix "$WEBAPP"

echo "Copying dist -> backend/brainmarks/static..."
rm -rf "$STATIC"
mkdir -p "$STATIC"
cp -r "$WEBAPP/dist/." "$STATIC/"

echo "Done. Wheel will bundle: $(ls "$STATIC/index.html" >/dev/null 2>&1 && echo yes || echo NO)"
