#!/usr/bin/env bash
# Publish the brainmarks-agent wheel/sdist to PyPI.
# Reads the PyPI token from .git/brainmarks-pypi-token (untracked, git-internal)
# so credentials never live in the repo. Falls back to UV_PUBLISH_TOKEN env.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOKEN_FILE="$ROOT/.git/brainmarks-pypi-token"

if [ ! -f "$TOKEN_FILE" ]; then
  echo "error: no token at $TOKEN_FILE" >&2
  echo "Save it with:  printf 'pypi-XXX' > .git/brainmarks-pypi-token" >&2
  exit 1
fi

echo "Building webapp + wheel..."
"$ROOT/scripts/build_webapp.sh" >/dev/null
cd "$ROOT" && uv build >/dev/null

echo "Publishing to PyPI..."
UV_PUBLISH_TOKEN="$(cat "$TOKEN_FILE")" uv publish "$@"

echo "Published. Verify: uv tool install brainmarks-agent && brainmarks"
