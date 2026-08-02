#!/usr/bin/env bash
set -e

echo "=== BrainMarks Installer ==="

# 1. Detect OS
OS="$(uname -s)"
case "${OS}" in
    Linux*)     PLATFORM=Linux;;
    Darwin*)    PLATFORM=Mac;;
    *)          PLATFORM="UNKNOWN:${OS}"
esac
echo "Detected platform: ${PLATFORM}"

# 2. Check for uv and install if missing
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
echo "Using uv at: $(command -v uv)"

# 3. Build webapp frontend if building from source repository
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
if [ -d "${SCRIPT_DIR}/webapp" ] && [ -f "${SCRIPT_DIR}/webapp/package.json" ]; then
    if command -v npm >/dev/null 2>&1; then
        echo "Building webapp UI..."
        (cd "${SCRIPT_DIR}/webapp" && npm ci --silent && npm run build)
        mkdir -p "${SCRIPT_DIR}/backend/brainmarks/static"
        cp -r "${SCRIPT_DIR}/webapp/dist"/* "${SCRIPT_DIR}/backend/brainmarks/static/"
    fi
fi

# 4. Install BrainMarks CLI via uv tool install
if [ -f "${SCRIPT_DIR}/pyproject.toml" ]; then
    echo "Installing BrainMarks CLI from local directory..."
    uv tool install "${SCRIPT_DIR}" --force
else
    echo "Installing BrainMarks CLI..."
    uv tool install brainmarks --force || uv tool install git+https://github.com/Akshxdev/BrainMarks.git --force
fi

export PATH="$HOME/.local/bin:$PATH"
BRAINMARKS_BIN="$(command -v brainmarks || echo "$HOME/.local/bin/brainmarks")"

# 5. Setup background autostart service
if [ "${PLATFORM}" = "Linux" ]; then
    SYSTEMD_USER_DIR="$HOME/.config/systemd/user"
    mkdir -p "${SYSTEMD_USER_DIR}"
    cat <<EOF > "${SYSTEMD_USER_DIR}/brainmarks.service"
[Unit]
Description=BrainMarks Backend Service
After=network.target

[Service]
ExecStart=${BRAINMARKS_BIN} start --no-open
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
EOF
    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user daemon-reload >/dev/null 2>&1 || true
        systemctl --user enable --now brainmarks.service >/dev/null 2>&1 || true
        echo "Autostart configured via systemd user service (brainmarks.service)."
    fi

elif [ "${PLATFORM}" = "Mac" ]; then
    LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
    mkdir -p "${LAUNCH_AGENTS_DIR}"
    PLIST_PATH="${LAUNCH_AGENTS_DIR}/com.brainmarks.backend.plist"
    cat <<EOF > "${PLIST_PATH}"
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.brainmarks.backend</string>
    <key>ProgramArguments</key>
    <array>
        <string>${BRAINMARKS_BIN}</string>
        <string>start</string>
        <string>--no-open</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
</dict>
</plist>
EOF
    if command -v launchctl >/dev/null 2>&1; then
        launchctl unload "${PLIST_PATH}" >/dev/null 2>&1 || true
        launchctl load "${PLIST_PATH}" >/dev/null 2>&1 || true
        echo "Autostart configured via macOS launchd plist (com.brainmarks.backend)."
    fi
fi

# 6. Fetch Token & Print Success Banner
TOKEN_OUTPUT="$("${BRAINMARKS_BIN}" token show 2>/dev/null || echo "Access Token: (run 'brainmarks token show' to view)")"

echo ""
echo "======================================================="
echo "  BrainMarks Installed Successfully!"
echo "======================================================="
echo "  Webapp URL:           http://127.0.0.1:8008"
echo "  Chrome Extension:     https://chromewebstore.google.com/detail/brainmarks"
echo "  Firefox Extension:    https://addons.mozilla.org/firefox/addon/brainmarks"
echo "  ${TOKEN_OUTPUT}"
echo "======================================================="
echo "Run 'brainmarks start' anytime to open BrainMarks in your browser."
