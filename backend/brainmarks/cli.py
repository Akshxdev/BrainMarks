import argparse
import sys
import webbrowser
from typing import Optional, List
import uvicorn

from brainmarks import __version__
from brainmarks.config import load_settings
from brainmarks.main import create_app


def parse_args(args: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="brainmarks",
        description="BrainMarks - Local-first agentic bookmark RAG backend server",
    )
    parser.add_argument(
        "--port",
        type=int,
        help="Port to listen on (default: 8008)",
    )
    parser.add_argument(
        "--host",
        type=str,
        help="Host address to bind to (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--config",
        type=str,
        help="Path to YAML or env configuration file",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Do not auto-open the webapp in browser on startup",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"BrainMarks {__version__}",
    )

    return parser.parse_args(args)


def main():
    parsed = parse_args(sys.argv[1:])

    # Load configuration
    settings = load_settings(config_path=parsed.config)

    # CLI flag overrides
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


if __name__ == "__main__":
    main()
