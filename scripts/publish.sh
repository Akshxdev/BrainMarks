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

# Only publish artifacts for the CURRENT version (uv publish uploads whatever is
# in dist/, and stale wheels from prior versions make PyPI reject the batch with
# 'File already exists'). Stage just this version's wheel + sdist into a clean
# dir — the extension zip lives in dist/ too and is NOT a PyPI artifact.
VERSION="$(python3 -c "import tomllib; print(tomllib.load(open('$ROOT/pyproject.toml','rb'))['project']['version'])")"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
for f in "$ROOT"/dist/*.whl "$ROOT"/dist/*.tar.gz; do
  case "$(basename "$f")" in
    "brainmarks_agent-${VERSION}"*) cp "$f" "$STAGE/" ;;
  esac
done

echo "Publishing brainmarks-agent v${VERSION} to PyPI..."
UV_PUBLISH_TOKEN="$(cat "$TOKEN_FILE")" uv publish "$STAGE"/*.whl "$STAGE"/*.tar.gz

echo "Published. Verify: uv tool install --refresh --force brainmarks-agent && brainmarks --version"
