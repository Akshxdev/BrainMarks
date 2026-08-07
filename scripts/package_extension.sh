#!/usr/bin/env bash
# Package the browser extension for Chrome Web Store upload (T14 / extension shipping).
# Produces dist/brainmarks-extension-<version>.zip from the extension/ dir.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EXT="$ROOT/extension"
VERSION="$(grep -oP '"version"\s*:\s*"\K[^"]+' "$EXT/manifest.json" || echo "0.0.0")"
OUT_DIR="$ROOT/dist"
OUT="$OUT_DIR/brainmarks-extension-$VERSION.zip"

mkdir -p "$OUT_DIR"
rm -f "$OUT"

# Zip only the extension payload — no hidden files, no git metadata.
( cd "$EXT" && zip -r -X "$OUT" . -x "*.DS_Store" -x ".*" >/dev/null )

echo "Packaged: $OUT"
echo "Contents:"
unzip -l "$OUT" | tail -n +2
