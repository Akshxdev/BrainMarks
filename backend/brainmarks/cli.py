import os
import sys
import getpass
import argparse
import platform
import subprocess
import webbrowser
from pathlib import Path
from typing import Optional, List, Dict, Any

from brainmarks import __version__
from brainmarks.config import Settings, load_settings

# NOTE: brainmarks.main is intentionally NOT imported here. main.py constructs
# the full app (VectorStore → sentence-transformer weights, chroma) at module
# scope, so importing it costs ~26s and loads ML weights. Only commands that
# actually need the backend (start / mcp / eval) import it lazily inside their
# handler. Lightweight commands (--version, doctor, token, config, setup) stay
# instant and weight-free. (#245)


KEY_MAP = {
    "provider": "PROVIDER",
    "llm_provider": "PROVIDER",
    "llm_base_url": "LLM_BASE_URL",
    "llm_api_key": "LLM_API_KEY",
    "llm_model": "LLM_MODEL",
    "embedding_provider": "EMBEDDING_PROVIDER",
    "embedding_model": "EMBEDDING_MODEL",
    "tagging_enabled": "TAGGING_ENABLED",
    "privacy_mode": "PRIVACY_MODE",
    "port": "PORT",
    "host": "HOST",
    "backend_url": "BACKEND_URL",
    "backend-url": "BACKEND_URL",
    "access_token": "ACCESS_TOKEN",
    "token": "ACCESS_TOKEN",
}

PRESETS: Dict[str, List[str]] = {
    "ollama": ["gemma4:e2b", "qwen2.5:3b", "qwen2.5:1.5b", "llama3.2:3b", "gemma:2b"],
    "openrouter": [
        "google/gemma-4-26b-a4b-it:free",
        "meta-llama/llama-3.3-70b-instruct",
        "anthropic/claude-3.5-sonnet",
        "openai/gpt-4o-mini",
    ],
    "openai": ["gpt-4o-mini", "gpt-4o"],
    "groq": ["llama-3.3-70b-versatile", "qwen-2.5-32b"],
    "anthropic": ["claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022"],
    "custom": ["custom"],
}

DEFAULT_BASE_URLS = {
    "ollama": "http://localhost:11434/v1",
    "openai": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "custom": "http://localhost:8000/v1",
}


def parse_args(args: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="brainmarks",
        description="BrainMarks - Local-first agentic bookmark RAG backend server",
    )
    parser.add_argument(
        "--version",
        "-v",
        action="version",
        version=f"BrainMarks {__version__}",
    )

    subparsers = parser.add_subparsers(dest="subcommand")

    # 'start' subcommand
    start_parser = subparsers.add_parser("start", help="Start the BrainMarks backend server")
    start_parser.add_argument("--port", type=int, help="Port to listen on (default: 8008)")
    start_parser.add_argument("--host", type=str, help="Host address to bind to (default: 127.0.0.1)")
    start_parser.add_argument("--config", type=str, help="Path to YAML or env configuration file")
    start_parser.add_argument("--no-open", action="store_true", help="Do not auto-open webapp in browser")

    # 'setup' subcommand
    setup_parser = subparsers.add_parser("setup", help="Run guided configuration wizard or set non-interactive flags")
    setup_parser.add_argument("--provider", type=str, choices=list(PRESETS.keys()), help="LLM Provider")
    setup_parser.add_argument("--model", type=str, help="LLM Model name")
    setup_parser.add_argument("--api-key", type=str, help="LLM API key")
    setup_parser.add_argument("--embedding-model", type=str, help="Embedding model name (default: all-MiniLM-L6-v2)")
    setup_parser.add_argument("--tagger-model", type=str, help="Tagger model name")
    setup_parser.add_argument("--tagging", type=str, choices=["on", "off"], help="Enable tagging (on/off)")
    setup_parser.add_argument("--privacy-mode", type=str, choices=["strict", "disabled"], help="Privacy mode (strict/disabled)")
    setup_parser.add_argument("--port", type=int, help="Port number (default: 8008)")
    setup_parser.add_argument("--data-dir", type=str, help="Path to data directory")
    setup_parser.add_argument("--backend-url", type=str, help="Backend URL clients use for remote access (default: http://127.0.0.1:8008)")
    setup_parser.add_argument("--autostart", type=str, choices=["on", "off"], help="Configure autostart (on/off)")
    setup_parser.add_argument("-y", "--yes", action="store_true", help="Non-interactive setup using defaults/flags")

    # 'autostart' subcommand
    autostart_parser = subparsers.add_parser("autostart", help="Configure background autostart service")
    autostart_parser.add_argument("action", choices=["on", "off", "enable", "disable"], help="Autostart action")

    # 'doctor' subcommand
    subparsers.add_parser("doctor", help="Run system diagnostics and verify webapp static assets")

    # 'token' subcommand
    token_parser = subparsers.add_parser("token", help="Access token operations")
    token_subparsers = token_parser.add_subparsers(dest="token_action")
    token_subparsers.add_parser("show", help="Show current access token")
    mcp_parser = subparsers.add_parser("mcp", help="Run the MCP server (stdio transport) for external AI clients")
    mcp_parser.add_argument("--transport", choices=["stdio", "http"], default="stdio",
                            help="MCP transport (stdio for local clients; http for a localhost Streamable HTTP server)")

    # 'config' subcommand
    config_parser = subparsers.add_parser("config", help="Configuration management")
    config_subparsers = config_parser.add_subparsers(dest="config_action")
    config_set_parser = config_subparsers.add_parser("set", help="Set configuration key-value pair")
    config_set_parser.add_argument("key", type=str, help="Configuration key")
    config_set_parser.add_argument("value", type=str, help="Configuration value")
    config_get_parser = config_subparsers.add_parser("get", help="Read a configuration value")
    config_get_parser.add_argument("key", type=str, help="Configuration key")

    # 'list' subcommand — list saved bookmarks
    list_parser = subparsers.add_parser("list", help="List saved bookmarks (requires a running server)")
    list_parser.add_argument("--limit", type=int, default=25, help="Max bookmarks to list (default 25)")
    list_parser.add_argument("--category", type=str, help="Filter by category (comma-separated)")

    # 'search' subcommand — search saved content
    search_parser = subparsers.add_parser("search", help="Search saved bookmarks (requires a running server)")
    search_parser.add_argument("query", type=str, help="Search query")
    search_parser.add_argument("--top-k", type=int, default=5, help="Max results (default 5)")

    # 'status' subcommand — server + config status
    subparsers.add_parser("status", help="Show server health and configuration status")

    # 'stop' subcommand — gracefully stop the running server
    stop_parser = subparsers.add_parser("stop", help="Stop the running BrainMarks backend server")
    stop_parser.add_argument("--port", type=int, help="Port to stop (default: configured port, 8008)")
    stop_parser.add_argument("--config", type=str, help="Path to YAML or env configuration file")
    stop_parser.add_argument("--force", action="store_true", help="Send SIGKILL instead of SIGTERM if graceful stop fails")

    # 'eval' subcommand
    eval_parser = subparsers.add_parser("eval", help="Run the golden-set evaluation harness (quality gate)")
    eval_parser.add_argument("--golden", type=str, help="Path to a golden-set JSON file (default: evals/golden_set.json)")
    eval_parser.add_argument("--quiet", action="store_true", help="Print only the pass/fail summary")

    return parser.parse_args(args)


def configure_autostart(enable: bool = True) -> bool:
    os_name = platform.system()
    brainmarks_bin = sys.argv[0]
    if not os.path.isabs(brainmarks_bin):
        brainmarks_bin = shutil_which("brainmarks") or sys.executable

    if os_name == "Linux":
        systemd_dir = Path.home() / ".config" / "systemd" / "user"
        systemd_dir.mkdir(parents=True, exist_ok=True)
        unit_file = systemd_dir / "brainmarks.service"

        if enable:
            content = f"""[Unit]
Description=BrainMarks Backend Service
After=network.target

[Service]
ExecStart={brainmarks_bin} start --no-open
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
"""
            unit_file.write_text(content, encoding="utf-8")
            subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
            subprocess.run(["systemctl", "--user", "enable", "--now", "brainmarks.service"], capture_output=True)
            print("Autostart configured via systemd user service (brainmarks.service).")
        else:
            subprocess.run(["systemctl", "--user", "disable", "--now", "brainmarks.service"], capture_output=True)
            if unit_file.exists():
                unit_file.unlink()
            print("Autostart systemd service disabled.")
        return True

    elif os_name == "Darwin":
        agents_dir = Path.home() / "Library" / "LaunchAgents"
        agents_dir.mkdir(parents=True, exist_ok=True)
        plist_file = agents_dir / "com.brainmarks.backend.plist"

        if enable:
            content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.brainmarks.backend</string>
    <key>ProgramArguments</key>
    <array>
        <string>{brainmarks_bin}</string>
        <string>start</string>
        <string>--no-open</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
</dict>
</plist>
"""
            plist_file.write_text(content, encoding="utf-8")
            subprocess.run(["launchctl", "unload", str(plist_file)], capture_output=True)
            subprocess.run(["launchctl", "load", str(plist_file)], capture_output=True)
            print("Autostart configured via macOS launchd plist (com.brainmarks.backend).")
        else:
            subprocess.run(["launchctl", "unload", str(plist_file)], capture_output=True)
            if plist_file.exists():
                plist_file.unlink()
            print("Autostart macOS launchd service disabled.")
        return True

    elif os_name == "Windows":
        appdata = os.environ.get("APPDATA")
        if appdata:
            startup_dir = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
            startup_dir.mkdir(parents=True, exist_ok=True)
            shortcut_vbs = startup_dir / "brainmarks_autostart.vbs"

            if enable:
                content = f'Set WshShell = CreateObject("WScript.Shell")\nWshShell.Run "\"{brainmarks_bin}\" start --no-open", 0, False\n'
                shortcut_vbs.write_text(content, encoding="utf-8")
                print("Autostart configured via Windows Startup folder entry (brainmarks_autostart.vbs).")
            else:
                if shortcut_vbs.exists():
                    shortcut_vbs.unlink()
                print("Autostart Windows entry removed.")
            return True

    print(f"Notice: Autostart configuration not supported automatically on {os_name}.")
    return False


def shutil_which(cmd: str) -> Optional[str]:
    import shutil
    return shutil.which(cmd)


def save_settings_to_env(settings: Settings) -> None:
    data_dir = settings.data_dir
    data_dir.mkdir(parents=True, exist_ok=True)
    env_file = data_dir / ".env"

    lines = [
        f"PROVIDER={settings.llm_provider}\n",
        f"LLM_BASE_URL={settings.llm_base_url}\n",
        f"LLM_API_KEY={settings.llm_api_key}\n",
        f"LLM_MODEL={settings.llm_model}\n",
        f"EMBEDDING_PROVIDER={settings.embedding_provider}\n",
        f"EMBEDDING_MODEL={settings.embedding_model}\n",
        f"TAGGING_ENABLED={'true' if settings.tagging_enabled else 'false'}\n",
        f"PRIVACY_MODE={settings.privacy_mode}\n",
        f"PORT={settings.port}\n",
        f"HOST={settings.host}\n",
        f"BACKEND_URL={settings.backend_url}\n",
    ]
    if settings.access_token:
        lines.append(f"ACCESS_TOKEN={settings.access_token}\n")
    if settings.tagger_model:
        lines.append(f"TAGGER_MODEL={settings.tagger_model}\n")

    with open(env_file, "w", encoding="utf-8") as f:
        f.writelines(lines)

    os.chmod(env_file, 0o600)


def print_banner(settings: Settings) -> None:
    print("\n=======================================================")
    print("  BrainMarks Installed & Configured Successfully!")
    print("=======================================================")
    print(f"  Webapp URL:           http://{settings.host}:{settings.port}")
    print("  Chrome Extension:     https://chromewebstore.google.com/detail/brainmarks")
    print("  Firefox Extension:    https://addons.mozilla.org/firefox/addon/brainmarks")
    print(f"  Access Token:         {settings.access_token}")
    print("=======================================================")
    print("Run 'brainmarks start' anytime to open BrainMarks in your browser.\n")


def run_setup(parsed: argparse.Namespace) -> None:
    print("=== BrainMarks Setup Wizard ===")
    interactive = not parsed.yes and sys.stdin.isatty()

    current_settings = load_settings()

    # Provider selection
    provider = parsed.provider
    if not provider:
        if interactive:
            print("\nSelect LLM Provider:")
            providers_list = list(PRESETS.keys())
            for idx, p in enumerate(providers_list, 1):
                print(f"  {idx}. {p.title()} ({DEFAULT_BASE_URLS.get(p, '')})")
            choice = input(f"Choice [1-{len(providers_list)}] (default 1): ").strip()
            try:
                provider = providers_list[int(choice) - 1]
            except Exception:
                provider = "ollama"
        else:
            provider = current_settings.llm_provider or "ollama"

    base_url = DEFAULT_BASE_URLS.get(provider, current_settings.llm_base_url)

    # API key
    api_key = parsed.api_key
    if api_key is None:
        if interactive and provider != "ollama":
            api_key_in = getpass.getpass(f"Enter API Key for {provider} (leave blank to keep current): ").strip()
            api_key = api_key_in if api_key_in else current_settings.llm_api_key
        else:
            api_key = current_settings.llm_api_key or ("ollama" if provider == "ollama" else "")

    # Model selection
    model = parsed.model
    if not model:
        preset_models = PRESETS.get(provider, [])
        if interactive and preset_models and provider != "custom":
            print(f"\nSelect Model for {provider}:")
            for idx, m in enumerate(preset_models, 1):
                print(f"  {idx}. {m}")
            print(f"  {len(preset_models) + 1}. Enter custom model name")
            choice = input(f"Choice [1-{len(preset_models) + 1}] (default 1): ").strip()
            try:
                ch_idx = int(choice) - 1
                if 0 <= ch_idx < len(preset_models):
                    model = preset_models[ch_idx]
                else:
                    model = input("Enter exact model name: ").strip()
            except Exception:
                model = preset_models[0]
        else:
            model = current_settings.llm_model or (preset_models[0] if preset_models else "gemma4:e2b")

    # Embedding model
    embedding_model = parsed.embedding_model or current_settings.embedding_model or "all-MiniLM-L6-v2"

    # Tagging
    tagging_str = parsed.tagging
    if tagging_str:
        tagging_enabled = (tagging_str == "on")
    elif interactive:
        t_choice = input("Enable tagging at ingestion? [Y/n]: ").strip().lower()
        tagging_enabled = (t_choice != "n")
    else:
        tagging_enabled = current_settings.tagging_enabled

    tagger_model = parsed.tagger_model or current_settings.tagger_model

    # Privacy mode
    privacy_mode = parsed.privacy_mode
    if not privacy_mode:
        if interactive:
            p_choice = input("Privacy Mode [strict/disabled] (default: strict): ").strip().lower()
            privacy_mode = "disabled" if p_choice == "disabled" else "strict"
        else:
            privacy_mode = current_settings.privacy_mode or "strict"

    # Check Cloud + Strict incompatibility
    is_cloud = provider not in ("ollama", "custom")
    if is_cloud and privacy_mode == "strict":
        if interactive:
            print(f"\n[Warning] Provider '{provider}' is a cloud provider, which requires PRIVACY_MODE=disabled.")
            switch_choice = input("Set PRIVACY_MODE to 'disabled' to allow cloud LLM? [Y/n]: ").strip().lower()
            if switch_choice != "n":
                privacy_mode = "disabled"
            else:
                print("Error: PRIVACY_MODE=strict blocks non-localhost LLM provider.")
                sys.exit(1)
        else:
            if not parsed.privacy_mode:
                privacy_mode = "disabled"

    port = parsed.port or current_settings.port or 8008
    data_dir_path = Path(parsed.data_dir) if parsed.data_dir else current_settings.data_dir
    backend_url = parsed.backend_url or current_settings.backend_url or f"http://127.0.0.1:{port}"

    new_settings = Settings(
        llm_provider=provider,
        llm_base_url=base_url,
        llm_api_key=api_key,
        llm_model=model,
        embedding_provider="local",
        embedding_model=embedding_model,
        tagger_model=tagger_model,
        tagging_enabled=tagging_enabled,
        privacy_mode=privacy_mode,
        port=port,
        data_dir=data_dir_path,
        access_token=current_settings.access_token,
        backend_url=backend_url,
    )

    save_settings_to_env(new_settings)

    # Autostart
    autostart_arg = parsed.autostart
    if autostart_arg == "on" or autostart_arg is None:
        configure_autostart(enable=True)
    elif autostart_arg == "off":
        configure_autostart(enable=False)

    print_banner(new_settings)


def run_doctor() -> None:
    print("=== BrainMarks Doctor Diagnostics ===")
    settings = load_settings()
    print(f" [✓] Data directory: {settings.data_dir} (exists: {settings.data_dir.exists()})")

    # Check env file
    env_file = settings.data_dir / ".env"
    print(f" [✓] Configuration file: {env_file} (exists: {env_file.exists()})")

    # Check webapp static assets
    package_static = Path(__file__).parent / "static"
    dev_static = Path(__file__).parent.parent.parent / "webapp" / "dist"

    has_real_static = False
    if package_static.exists() and (package_static / "index.html").exists():
        has_real_static = True
        print(f" [✓] Package static assets: {package_static} (real UI index.html present)")
    elif dev_static.exists() and (dev_static / "index.html").exists():
        has_real_static = True
        print(f" [✓] Dev webapp static assets: {dev_static} (real UI index.html present)")
    else:
        print(f" [✗] Webapp static assets missing! Fallback page will be served.")

    print(f" [✓] Provider: {settings.llm_provider}")
    print(f" [✓] Model: {settings.llm_model}")
    print(f" [✓] Privacy Mode: {settings.privacy_mode}")
    # Never leak the token prefix in plaintext output (#247) — just presence.
    token_state = "set" if settings.access_token else "unset"
    print(f" [✓] Access Token: {token_state}")

    if has_real_static:
        print("\nResult: All diagnostics PASSED! Real UI is ready to serve.")
    else:
        print("\nResult: Diagnostics completed with WARNINGS.")


def _print_startup_banner(settings: Settings, url: str) -> None:
    """Print an ASCII wordmark + key config summary at server start (#301)."""
    art = r"""
######                         #     #                             
#     # #####    ##   # #    # ##   ##   ##   #####  #    #  ####  
#     # #    #  #  #  # ##   # # # # #  #  #  #    # #   #  #      
######  #    # #    # # # #  # #  #  # #    # #    # ####    ####  
#     # #####  ###### # #  # # #     # ###### #####  #  #        # 
#     # #   #  #    # # #   ## #     # #    # #   #  #   #  #    # 
######  #    # #    # # #    # #     # #    # #    # #    #  ####  
"""
    print(art)
    print(f"  BrainMarks v{__version__}  ·  {url}")
    print("  " + "-" * 58)
    print(f"  LLM        {settings.llm_provider} / {settings.llm_model}")
    print(f"  Base URL   {settings.llm_base_url}")
    print(f"  Embedding  {settings.embedding_provider} / {settings.embedding_model}")
    print(f"  Privacy    {settings.privacy_mode}  ·  Memory  {settings.memory_backend}"
          + ("" if settings.memory_enabled else " (off)"))
    token = "set" if settings.access_token else "unset"
    print(f"  Access     token {token}  ·  Data  {settings.data_dir}")
    print("  " + "-" * 58)
    print("\n  Browser extension (Chrome / Edge / Brave / Opera) — needed to import")
    print("  and sync your browser bookmarks. Manual install (until it's on the store):")
    print("    1. chrome://extensions  →  enable Developer mode")
    print("    2. Load unpacked  →  select the repo's extension/ folder")
    print("    3. Open the popup  →  toggle Auto-sync ON  →  One-click import")
    print("  Repo: https://github.com/Akshxdev/BrainMarks")


def _print_optional_extras() -> None:
    """One-line note about optional extras a user can install (#301)."""
    print("\n  Optional extras (install anytime, restart to activate):")
    print("    mem0  — LLM-based memory backend        →  uv tool install brainmarks-agent --extra mem0")
    print("    deepeval — agent/RAG evaluation metrics  →  uv tool install brainmarks-agent --extra deepeval")
    print("    langfuse — trace export (Admin → Observability)")


def run_start(parsed: argparse.Namespace):
    from brainmarks.main import create_app  # lazy: only start needs the app stack

    settings = load_settings(config_path=parsed.config)

    if parsed.host is not None:
        settings.host = parsed.host
    if parsed.port is not None:
        settings.port = parsed.port

    app = create_app(settings)

    url = f"http://{settings.host}:{settings.port}"
    _print_startup_banner(settings, url)
    print("  Loading models (first run may download weights)…", flush=True)

    app = create_app(settings)

    if not parsed.no_open:
        print(f"  Opening BrainMarks in browser at {url}")
        try:
            webbrowser.open(url)
        except Exception as e:
            print(f"  Could not auto-open browser: {e}")

    _print_optional_extras()
    print(f"  Serving at {url} (Ctrl+C to stop)\n", flush=True)
    import uvicorn  # lazy: only `start` needs it — keeps --help/--version/status instant (#281)
    uvicorn.run(app, host=settings.host, port=settings.port)


def run_token_show():
    settings = load_settings()
    print(f"Access Token: {settings.access_token}")


def run_mcp(parsed: argparse.Namespace):
    """Run the MCP server wrapping the BrainMarks tool surface."""
    from brainmarks.main import create_app

    app = create_app()
    server = app.state.mcp_server
    if server is None:
        print("MCP server is disabled (MCP_ENABLED=false).", file=sys.stderr)
        sys.exit(1)

    if parsed.transport == "http":
        port = app.state.settings.mcp_http_port
        print(f"BrainMarks MCP (Streamable HTTP) on http://127.0.0.1:{port}/mcp")
        server.run(transport="http", host="127.0.0.1", port=port)
    else:
        server.run(transport="stdio")


_BOOL_KEYS = {"TAGGING_ENABLED", "COGNEE_ENABLED", "MEMORY_ENABLED", "MCP_ENABLED", "MCP_HTTP_ENABLED"}
# Keys whose values must be one of a fixed set; anything else is free-form.
_ENUM_KEYS = {
    "PRIVACY_MODE": {"strict", "disabled"},
    "PROVIDER": set(PRESETS.keys()),
    "MEMORY_BACKEND": {"local", "mem0"},
    "EMBEDDING_PROVIDER": {"local", "openai", "voyage", "custom"},
}
# Embedding models must be a real sentence-transformers family name — a bogus
# value would make the next server start hang on HuggingFace retries (#247).
_EMBEDDING_MODELS = {
    "all-MiniLM-L6-v2",
    "all-mpnet-base-v2",
    "multi-qa-MiniLM-L6-cos-v1",
    "multi-qa-mpnet-base-dot-v1",
    "all-distilroberta-v1",
    "intfloat/multilingual-e5-small",
    "intfloat/multilingual-e5-base",
    "sentence-transformers/all-MiniLM-L6-v2",
}


def _validate_config_value(env_key: str, value: str) -> Optional[str]:
    """Return an error message if the value is invalid for the key, else None."""
    if env_key in _ENUM_KEYS and value.lower() not in _ENUM_KEYS[env_key]:
        allowed = ", ".join(sorted(_ENUM_KEYS[env_key]))
        return f"Invalid value for {env_key}: {value!r}. Must be one of: {allowed}"
    if env_key in _BOOL_KEYS and value.lower() not in ("true", "false", "1", "0", "yes", "no"):
        return f"Invalid boolean for {env_key}: {value!r}. Use true/false."
    if env_key == "EMBEDDING_MODEL" and value not in _EMBEDDING_MODELS:
        return (
            f"Unknown embedding model {value!r}. Refusing to write it — a bogus "
            f"model makes the next start hang on HuggingFace retries. Known models: "
            f"{', '.join(sorted(_EMBEDDING_MODELS))}"
        )
    if env_key in ("PORT", "MCP_HTTP_PORT"):
        try:
            int(value)
        except ValueError:
            return f"Port must be an integer, got {value!r}"
    return None


def _resolve_data_dir() -> Path:
    """Resolve the data dir WITHOUT validating settings.

    Must not call load_settings() (which validates the full config and can
    crash on a broken .env). config set is the recovery path for exactly that
    situation (#247): if the current config bricks the app, you must still be
    able to change it.
    """
    env_dir = os.environ.get("DATA_DIR")
    return Path(env_dir) if env_dir else Path.home() / ".brainmarks"


def run_config_set(key: str, value: str):
    env_key = KEY_MAP.get(key.lower(), key.upper())

    err = _validate_config_value(env_key, value)
    if err:
        print(f"Error: {err}", file=sys.stderr)
        sys.exit(1)

    data_dir = _resolve_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    env_file = data_dir / ".env"

    lines = []
    if env_file.exists() and env_file.is_file():
        with open(env_file, "r", encoding="utf-8") as f:
            lines = f.readlines()

    updated = False
    new_lines = []
    for line in lines:
        if line.strip().startswith(f"{env_key}="):
            new_lines.append(f"{env_key}={value}\n")
            updated = True
        else:
            new_lines.append(line)

    if not updated:
        if new_lines and not new_lines[-1].endswith("\n"):
            new_lines.append("\n")
        new_lines.append(f"{env_key}={value}\n")

    with open(env_file, "w", encoding="utf-8") as f:
        f.writelines(new_lines)

    os.chmod(env_file, 0o600)
    print(f"Updated configuration: {env_key} = {value}")


def run_eval_cli(parsed: argparse.Namespace) -> None:
    """Run the golden-set evaluation harness — the development quality gate."""
    import asyncio
    from brainmarks.main import create_app  # lazy: eval needs the retriever stack
    from brainmarks.evals import GoldenSet, DEFAULT_GOLDEN_SET, run_eval

    settings = load_settings()
    app = create_app(settings)
    retriever = app.state.retriever

    golden = DEFAULT_GOLDEN_SET
    if parsed.golden:
        golden = GoldenSet(Path(parsed.golden)).load() or golden

    print(f"=== BrainMarks Eval ({len(golden)} cases) ===")
    result = asyncio.run(run_eval(settings, retriever, golden=golden))

    if not parsed.quiet:
        for case in result["cases"]:
            status = "PASS" if case.get("passed") else "FAIL"
            print(f"  [{status}] {case.get('question')}")
            if not case.get("passed"):
                print(f"         retrieval_ok={case.get('retrieval_ok')} citation_ok={case.get('citation_ok')}")

    print(f"\nResult: {result['passed']}/{result['total']} passed "
          f"({result['pass_rate'] * 100:.0f}%) in {result['latency_ms']}ms")
    if result.get("judge_enabled") and result.get("judge_avg") is not None:
        print(f"LLM-as-judge avg: {result['judge_avg']:.2f}")
    if result.get("deepeval"):
        d = result["deepeval"]
        print(f"DeepEval: available={d.get('available')} agent_metrics={d.get('agent_metrics_enabled')} rag_metrics={d.get('rag_metrics_enabled')}")

    sys.exit(0 if result["failed"] == 0 else 1)


def run_config_get(key: str) -> None:
    """Read a config value from the .env file (mask secrets).

    Uses _resolve_data_dir (no settings validation) so it works even when the
    current config is broken — the same recovery guarantee as config set.
    """
    env_key = KEY_MAP.get(key.lower(), key.upper())
    env_file = _resolve_data_dir() / ".env"

    value = None
    if env_file.exists() and env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(f"{env_key}="):
                value = line.split("=", 1)[1]
                break

    if value is None:
        # Fall back to the live settings object (covers defaults not in .env).
        try:
            settings = load_settings()
            value = str(getattr(settings, env_key.lower(), "") or "")
        except Exception:
            value = ""

    if not value:
        print(f"{env_key} is not set")
        return

    if env_key in ("LLM_API_KEY", "ACCESS_TOKEN", "EMBEDDING_API_KEY", "LANGFUSE_SECRET_KEY"):
        value = value[:6] + "…" if len(value) > 6 else "…"
    print(f"{env_key}={value}")


def _api_base() -> str:
    settings = load_settings()
    return getattr(settings, "backend_url", None) or f"http://127.0.0.1:{settings.port}"


def _server_request(method: str, path: str, base: Optional[str] = None, **kwargs) -> Optional[Dict[str, Any]]:
    """Hit the running BrainMarks server; return JSON or None with a friendly error."""
    import httpx
    base = base or _api_base()
    settings = load_settings()
    headers = {}
    if getattr(settings, "access_token", None):
        headers["Authorization"] = f"Bearer {settings.access_token}"
    try:
        with httpx.Client(timeout=15) as client:
            resp = client.request(method, f"{base}{path}", headers=headers, **kwargs)
        if resp.status_code >= 400:
            print(f"Server error {resp.status_code}: {resp.text[:200]}", file=sys.stderr)
            return None
        return resp.json()
    except httpx.HTTPError as e:
        print(f"Cannot reach server at {base} (is 'brainmarks start' running?): {e}", file=sys.stderr)
        return None


def run_list(parsed: argparse.Namespace) -> None:
    """List saved bookmarks via the running server."""
    data = _server_request("GET", "/api/bookmarks", params={"limit": parsed.limit})
    if data is None:
        return
    bookmarks = data if isinstance(data, list) else data.get("bookmarks", [])
    cats = [c.strip().lower() for c in (parsed.category or "").split(",") if c.strip()]
    if cats:
        bookmarks = [b for b in bookmarks if any(
            (t or "").lower() in cats for t in b.get("tags", [])
        )]
    if not bookmarks:
        print("No bookmarks found.")
        return
    print(f"{len(bookmarks)} bookmark(s):")
    for b in bookmarks:
        title = b.get("title") or b.get("url", "")
        tags = ", ".join(b.get("tags") or [])
        extra = f"  [{tags}]" if tags else ""
        print(f"  • {title} — {b.get('url', '')}{extra}")


def run_search(parsed: argparse.Namespace) -> None:
    """Search saved content via the running server."""
    data = _server_request("POST", "/api/search", json={
        "query": parsed.query,
        "top_k": parsed.top_k,
        "dedupe_by_parent": True,
    })
    if data is None:
        return
    results = data.get("results", data) if isinstance(data, dict) else data
    if not results:
        print(f"No results for {parsed.query!r}.")
        return
    print(f"Top {len(results)} result(s) for {parsed.query!r}:")
    for r in results:
        title = r.get("title") or r.get("url", "")
        score = r.get("score", "")
        score_txt = f" (score {score:.2f})" if isinstance(score, (int, float)) else ""
        print(f"  • {title} — {r.get('url', '')}{score_txt}")


def run_status() -> None:
    """Show server health + config status."""
    settings = load_settings()
    base = _api_base()
    data = _server_request("GET", "/health")
    if data is None:
        print(f"Server: OFFLINE at {base}")
    else:
        print(f"Server: ONLINE ({data.get('status')})")
        print(f"  version:      {data.get('version')}")
        print(f"  provider:     {data.get('provider')}")
        print(f"  model:        {data.get('llm_model')}")
        print(f"  privacy_mode: {data.get('privacy_mode')}")
    print("Config:")
    print(f"  data_dir:  {settings.data_dir}")
    print(f"  provider:  {settings.llm_provider}")
    print(f"  model:     {settings.llm_model}")
    print(f"  embedding: {settings.embedding_model}")
    print(f"  privacy:   {settings.privacy_mode}")
    print(f"  memory:    {settings.memory_backend} (enabled={settings.memory_enabled})")


def _pids_on_port(port: int) -> List[int]:
    """Return PIDs of processes listening on `port` (cross-platform, no PID file)."""
    import signal  # noqa: F401  (kept for parity; kill uses signal below)
    if platform.system() == "Darwin":
        cmd = ["lsof", "-ti", f":{port}"]
    else:
        cmd = ["lsof", "-t", f"-i:{port}"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        if out.returncode == 0:
            return [int(p) for p in out.stdout.split() if p.isdigit()]
    except (subprocess.SubprocessError, FileNotFoundError, OSError):
        pass
    # lsof unavailable/odd -> fall back to fuser.
    try:
        out = subprocess.run(["fuser", f"{port}/tcp"], capture_output=True, text=True, timeout=10)
        if out.returncode == 0:
            return [int(p) for p in out.stdout.split()]
    except (subprocess.SubprocessError, FileNotFoundError, OSError):
        pass
    return []


def run_stop(parsed: argparse.Namespace) -> None:
    """Gracefully stop the running BrainMarks server on the configured port."""
    import signal
    settings = load_settings(config_path=parsed.config)
    port = parsed.port if parsed.port is not None else settings.port
    base = f"http://{getattr(settings, 'host', '127.0.0.1')}:{port}"

    if _server_request("GET", "/health", base=base) is None:
        print(f"Server: not running on port {port}. Nothing to stop.")
        return

    pids = _pids_on_port(port)
    if not pids:
        print(f"Server reports ONLINE but no listener found on port {port} (no permission to inspect?).", file=sys.stderr)
        sys.exit(1)

    for pid in pids:
        try:
            if parsed.force:
                os.kill(pid, signal.SIGKILL)
            else:
                os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            continue

    # Wait for the port to free (graceful uvicorn shutdown).
    import time
    for _ in range(50):
        if not _pids_on_port(port):
            break
        time.sleep(0.1)

    if _server_request("GET", "/health", base=base) is None:
        print(f"Server stopped on port {port}.")
    else:
        print(f"Server on port {port} did not stop gracefully.", file=sys.stderr)
        sys.exit(1)


def main(args: Optional[List[str]] = None):
    if args is None:
        args = sys.argv[1:]

    known_top_level = {"start", "setup", "autostart", "doctor", "token", "config", "mcp", "eval", "list", "search", "status", "stop", "-h", "--help", "-v", "--version"}
    # Bare `brainmarks` or `brainmarks --port 9000` (flags only) default to `start`.
    # Unknown positional subcommands error clearly instead of being silently
    # remapped to `start` (#247) — which could otherwise launch the server
    # unexpectedly or produce a confusing argparse message.
    if not args:
        args = ["start"]
    elif args[0] not in known_top_level:
        if args[0].startswith("-"):
            args = ["start"] + args
        else:
            print(
                f"Unknown command: {args[0]!r}\n"
                f"Run 'brainmarks --help' to see available commands.",
                file=sys.stderr,
            )
            sys.exit(2)

    parsed = parse_args(args)

    if parsed.subcommand == "setup":
        run_setup(parsed)
    elif parsed.subcommand == "autostart":
        enable = parsed.action in ("on", "enable")
        configure_autostart(enable=enable)
    elif parsed.subcommand == "doctor":
        run_doctor()
    elif parsed.subcommand == "start":
        run_start(parsed)
    elif parsed.subcommand == "token":
        run_token_show()
    elif parsed.subcommand == "mcp":
        run_mcp(parsed)
    elif parsed.subcommand == "eval":
        run_eval_cli(parsed)
    elif parsed.subcommand == "config":
        if parsed.config_action == "set":
            run_config_set(parsed.key, parsed.value)
        elif parsed.config_action == "get":
            run_config_get(parsed.key)
        else:
            print("Usage: brainmarks config <set KEY VALUE|get KEY>")
    elif parsed.subcommand == "list":
        run_list(parsed)
    elif parsed.subcommand == "search":
        run_search(parsed)
    elif parsed.subcommand == "status":
        run_status()
    elif parsed.subcommand == "stop":
        run_stop(parsed)
    else:
        run_start(parsed)


if __name__ == "__main__":
    main()
