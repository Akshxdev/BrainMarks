import os
import argparse
import sys
import webbrowser
from typing import Optional, List
import uvicorn

from brainmarks import __version__
from brainmarks.config import load_settings
from brainmarks.main import create_app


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
    "access_token": "ACCESS_TOKEN",
    "token": "ACCESS_TOKEN",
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
    start_parser.add_argument(
        "--port",
        type=int,
        help="Port to listen on (default: 8008)",
    )
    start_parser.add_argument(
        "--host",
        type=str,
        help="Host address to bind to (default: 127.0.0.1)",
    )
    start_parser.add_argument(
        "--config",
        type=str,
        help="Path to YAML or env configuration file",
    )
    start_parser.add_argument(
        "--no-open",
        action="store_true",
        help="Do not auto-open the webapp in browser on startup",
    )

    # 'token' subcommand
    token_parser = subparsers.add_parser("token", help="Access token operations")
    token_subparsers = token_parser.add_subparsers(dest="token_action")
    token_subparsers.add_parser("show", help="Show current access token")

    # 'config' subcommand
    config_parser = subparsers.add_parser("config", help="Configuration management")
    config_subparsers = config_parser.add_subparsers(dest="config_action")
    config_set_parser = config_subparsers.add_parser("set", help="Set configuration key-value pair")
    config_set_parser.add_argument("key", type=str, help="Configuration key")
    config_set_parser.add_argument("value", type=str, help="Configuration value")

    return parser.parse_args(args)


def run_start(parsed: argparse.Namespace):
    settings = load_settings(config_path=parsed.config)

    if parsed.host is not None:
        settings.host = parsed.host
    if parsed.port is not None:
        settings.port = parsed.port

    app = create_app(settings)

    if not parsed.no_open:
        url = f"http://{settings.host}:{settings.port}"
        print(f"Opening BrainMarks in browser at {url}")
        try:
            webbrowser.open(url)
        except Exception as e:
            print(f"Could not auto-open browser: {e}")

    print(f"Starting BrainMarks backend v{__version__} on http://{settings.host}:{settings.port} (Privacy Mode: {settings.privacy_mode})")
    uvicorn.run(app, host=settings.host, port=settings.port)


def run_token_show():
    settings = load_settings()
    print(f"Access Token: {settings.access_token}")


def run_config_set(key: str, value: str):
    settings = load_settings()
    env_key = KEY_MAP.get(key.lower(), key.upper())

    data_dir = settings.data_dir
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


def main(args: Optional[List[str]] = None):
    if args is None:
        args = sys.argv[1:]

    known_top_level = {"start", "token", "config", "-h", "--help", "-v", "--version"}
    if not args or (args[0] not in known_top_level):
        args = ["start"] + args

    parsed = parse_args(args)

    if parsed.subcommand == "start":
        run_start(parsed)
    elif parsed.subcommand == "token":
        if parsed.token_action == "show":
            run_token_show()
        else:
            run_token_show()
    elif parsed.subcommand == "config":
        if parsed.config_action == "set":
            run_config_set(parsed.key, parsed.value)
        else:
            print("Usage: brainmarks config set KEY VALUE")
    else:
        run_start(parsed)


if __name__ == "__main__":
    main()
