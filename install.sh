#!/usr/bin/env bash
set -e

echo "=== BrainMarks Thin Installer ==="

# 1. Check for uv and install if missing
if ! command -v uv >/dev/null 2>&1; then
    if [ -f "$HOME/.local/bin/uv" ]; then
        export PATH="$HOME/.local/bin:$PATH"
    elif [ -f "$HOME/.cargo/bin/uv" ]; then
        export PATH="$HOME/.cargo/bin:$PATH"
    else
        echo "uv is not installed. Installing uv..."
        curl -LsSf https://astral.sh/uv/install.sh | sh
        export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
    fi
fi

if ! command -v uv >/dev/null 2>&1; then
    echo "Error: Failed to locate or install uv. Please install uv manually: https://docs.astral.sh/uv/"
    exit 1
fi

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
INSTALL_TARGET="${SCRIPT_DIR}"

# 2. Pre-PyPI non-repo handling: shallow clone to temp dir and build webapp UI
if [ ! -f "${SCRIPT_DIR}/pyproject.toml" ]; then
    TMP_CLONE_DIR="$(mktemp -d)"
    echo "Cloning BrainMarks repository for build..."
    git clone --depth 1 https://github.com/Akshxdev/BrainMarks.git "${TMP_CLONE_DIR}"
    INSTALL_TARGET="${TMP_CLONE_DIR}"
fi

# Build webapp UI if package.json is present
if [ -d "${INSTALL_TARGET}/webapp" ] && [ -f "${INSTALL_TARGET}/webapp/package.json" ]; then
    if command -v npm >/dev/null 2>&1; then
        echo "Building webapp UI static assets..."
        (cd "${INSTALL_TARGET}/webapp" && npm ci --silent && npm run build)
        mkdir -p "${INSTALL_TARGET}/backend/brainmarks/static"
        cp -r "${INSTALL_TARGET}/webapp/dist"/* "${INSTALL_TARGET}/backend/brainmarks/static/"
    fi
fi

# 3. Install BrainMarks CLI via uv tool install
echo "Installing BrainMarks CLI..."
uv tool install "${INSTALL_TARGET}" --force

export PATH="$HOME/.local/bin:$PATH"
BRAINMARKS_BIN="$(command -v brainmarks || echo "$HOME/.local/bin/brainmarks")"

# 4. Hand off configuration, autostart, and banner display to CLI
"${BRAINMARKS_BIN}" setup "$@"
