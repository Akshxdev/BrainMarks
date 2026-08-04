import os
from pathlib import Path
from unittest.mock import patch, MagicMock
from brainmarks.cli import parse_args, main, run_token_show, run_config_set
from brainmarks.config import load_settings


def test_cli_default_args():
    args = parse_args(["start"])
    assert args.subcommand == "start"
    assert args.port is None
    assert args.host is None
    assert args.config is None
    assert args.no_open is False


def test_cli_custom_args():
    args = parse_args([
        "start",
        "--port", "9000",
        "--host", "0.0.0.0",
        "--config", "config.yaml",
        "--no-open"
    ])
    assert args.subcommand == "start"
    assert args.port == 9000
    assert args.host == "0.0.0.0"
    assert args.config == "config.yaml"
    assert args.no_open is True


def test_cli_token_show(capsys, tmp_path):
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}):
        run_token_show()
        captured = capsys.readouterr()
        assert "Access Token:" in captured.out
        assert len(captured.out.strip().split(":")[-1].strip()) == 32


def test_cli_config_set(capsys, tmp_path):
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}):
        run_config_set("PRIVACY_MODE", "disabled")
        captured = capsys.readouterr()
        assert "Updated configuration: PRIVACY_MODE = disabled" in captured.out

        # Verify persisted in .env
        env_file = tmp_path / ".env"
        assert env_file.exists()
        content = env_file.read_text()
        assert "PRIVACY_MODE=disabled" in content


def test_cli_main_routing(tmp_path):
    with patch("brainmarks.cli.uvicorn.run"):
        with patch("webbrowser.open"):
            with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}):
                main(["start", "--no-open", "--port", "8008"])


def test_cli_setup_non_interactive(tmp_path, capsys):
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}):
        main([
            "setup",
            "--yes",
            "--provider", "openrouter",
            "--model", "google/gemma-4-26b-a4b-it:free",
            "--privacy-mode", "disabled",
            "--port", "8008",
            "--data-dir", str(tmp_path),
            "--autostart", "off"
        ])
        captured = capsys.readouterr()
        assert "BrainMarks Installed & Configured Successfully!" in captured.out

        env_file = tmp_path / ".env"
        assert env_file.exists()
        content = env_file.read_text()
        assert "PROVIDER=openrouter" in content
        assert "PRIVACY_MODE=disabled" in content
        assert "LLM_MODEL=google/gemma-4-26b-a4b-it:free" in content


def test_cli_setup_backend_url_persisted(tmp_path, capsys):
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}):
        main([
            "setup",
            "--yes",
            "--provider", "ollama",
            "--backend-url", "https://myhost.example.com:8008",
            "--data-dir", str(tmp_path),
            "--autostart", "off"
        ])
        content = (tmp_path / ".env").read_text()
        assert "BACKEND_URL=https://myhost.example.com:8008" in content


def test_cli_doctor(tmp_path, capsys):
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}):
        main(["doctor"])
        captured = capsys.readouterr()
        assert "BrainMarks Doctor Diagnostics" in captured.out
        assert "Data directory:" in captured.out


def test_cli_autostart():
    from brainmarks.cli import configure_autostart
    # Test autostart function without crashing on current OS
    res = configure_autostart(enable=True)
    assert res in (True, False)

