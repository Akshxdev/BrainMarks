import os
from pathlib import Path
from unittest.mock import patch, MagicMock
from brainmarks.cli import parse_args, main, run_token_show, run_config_set, run_config_get, run_list, run_search, run_status, run_stop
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
    with patch("uvicorn.run"):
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


def test_cli_does_not_import_main_at_module_load():
    """#245: lightweight commands must stay instant — importing brainmarks.cli
    must NOT pull in brainmarks.main (which builds the app and loads ML weights).
    Only start/mcp/eval should import it, lazily, inside their handlers."""
    import subprocess
    import sys
    import os
    from pathlib import Path

    # A fresh interpreter imports the CLI and asserts brainmarks.main stayed out.
    code = (
        "import sys; sys.path.insert(0, 'backend')\n"
        "import brainmarks.cli\n"
        "assert 'brainmarks.main' not in sys.modules, 'cli import must not load brainmarks.main'\n"
        "assert 'brainmarks.vector' not in sys.modules\n"
        "print('OK')\n"
    )
    r = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True,
        cwd=str(Path(__file__).resolve().parents[2]),
    )
    assert r.returncode == 0, f"cli import pulled in heavy deps:\n{r.stderr}"
    assert "OK" in r.stdout


def test_cli_lazy_import_in_handlers():
    """start/mcp/eval import brainmarks.main lazily inside their handler."""
    from brainmarks.cli import run_start, run_eval_cli, run_mcp
    import inspect

    src_start = inspect.getsource(run_start)
    src_eval = inspect.getsource(run_eval_cli)
    src_mcp = inspect.getsource(run_mcp)
    for fn_src, name in [(src_start, "run_start"), (src_eval, "run_eval_cli"), (src_mcp, "run_mcp")]:
        assert "from brainmarks.main import create_app" in fn_src, f"{name} must import create_app lazily"


def test_cli_new_subcommands_parse():
    """#246: the new subcommands (list/search/status/config get) parse correctly."""
    args = parse_args(["list", "--limit", "5"])
    assert args.subcommand == "list" and args.limit == 5
    args = parse_args(["list", "--category", "ai"])
    assert args.subcommand == "list" and args.category == "ai"
    args = parse_args(["search", "vector database", "--top-k", "3"])
    assert args.subcommand == "search" and args.query == "vector database" and args.top_k == 3
    args = parse_args(["status"])
    assert args.subcommand == "status"
    args = parse_args(["config", "get", "LLM_MODEL"])
    assert args.subcommand == "config" and args.config_action == "get" and args.key == "LLM_MODEL"


def test_cli_config_get(capsys, tmp_path):
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}):
        # seed a value in the .env
        env_file = tmp_path / ".env"
        env_file.write_text("LLM_MODEL=test-model\nLLM_API_KEY=sk-super-secret-value\n")
        run_config_get("LLM_MODEL")
        out = capsys.readouterr().out
        assert "LLM_MODEL=test-model" in out
        # secrets are masked
        run_config_get("LLM_API_KEY")
        out = capsys.readouterr().out
        assert "sk-super" not in out or "…" in out


def test_cli_list_hits_server(capsys):
    """run_list surfaces server results; masks secrets, no crash when offline."""
    fake = {
        "bookmarks": [
            {"title": "Alpha", "url": "https://a.com", "tags": ["ai"]},
            {"title": "Beta", "url": "https://b.com", "tags": ["python"]},
        ]
    }
    with patch("brainmarks.cli._server_request", return_value=fake):
        args = parse_args(["list"])
        run_list(args)
        out = capsys.readouterr().out
        assert "Alpha" in out and "Beta" in out
    # offline -> no exception, prints message
    with patch("brainmarks.cli._server_request", return_value=None):
        args = parse_args(["list"])
        run_list(args)
        out = capsys.readouterr().out
        assert out == ""  # error goes to stderr; no crash


def test_cli_search_hits_server(capsys):
    fake = {"results": [{"title": "Hit", "url": "https://h.com", "score": 0.9}]}
    with patch("brainmarks.cli._server_request", return_value=fake):
        args = parse_args(["search", "hello"])
        run_search(args)
        out = capsys.readouterr().out
        assert "Hit" in out


def test_cli_status_offline_ok(capsys, tmp_path):
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}), \
         patch("brainmarks.cli._server_request", return_value=None):
        run_status()
        out = capsys.readouterr().out
        assert "OFFLINE" in out
        assert "Config:" in out


def test_cli_startup_banner(capsys, tmp_path):
    """#301: startup banner prints config summary + optional-extras note."""
    from brainmarks.cli import _print_startup_banner, _print_optional_extras
    from brainmarks.config import load_settings
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}):
        settings = load_settings()
        _print_startup_banner(settings, "http://127.0.0.1:8008")
        _print_optional_extras()
        out = capsys.readouterr().out
    assert "BrainMarks" in out
    assert "#####" in out
    assert "######" in out
    assert settings.llm_model in out
    assert settings.embedding_model in out
    assert "mem0" in out
    assert "deepeval" in out
    assert "chrome://extensions" in out
    assert "Load unpacked" in out
    assert "github.com/Akshxdev/BrainMarks" in out


def test_cli_stop_offline_ok(capsys, tmp_path):
    """#268: stopping a server that isn't running is a friendly no-op, exit 0."""
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}), \
         patch("brainmarks.cli._server_request", return_value=None), \
         patch("brainmarks.cli._pids_on_port", return_value=[]):
        args = parse_args(["stop"])
        run_stop(args)
        out = capsys.readouterr().out
        assert "not running" in out


def test_cli_stop_terminates_listener(capsys, tmp_path):
    """#268: online server -> SIGTERM the listener on the port, wait, report stopped."""
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}), \
         patch("brainmarks.cli._server_request", side_effect=[{"status": "ok"}, None]), \
         patch("brainmarks.cli._pids_on_port", side_effect=[[1234], None]), \
         patch("brainmarks.cli.os.kill") as kill:
        args = parse_args(["stop", "--port", "8008"])
        run_stop(args)
        out = capsys.readouterr().out
        kill.assert_called_once_with(1234, 15)  # SIGTERM
        assert "Server stopped on port 8008" in out


def test_cli_config_set_validation(tmp_path):
    """#247: config set rejects invalid values instead of bricking the CLI."""
    from brainmarks.cli import run_config_set, _validate_config_value

    # unknown embedding model -> rejected
    err = _validate_config_value("EMBEDDING_MODEL", "test-model")
    assert err and "Unknown embedding model" in err
    # valid embedding -> no error
    assert _validate_config_value("EMBEDDING_MODEL", "all-MiniLM-L6-v2") is None
    # enum keys validated
    err = _validate_config_value("PRIVACY_MODE", "nope")
    assert err and "Must be one of" in err
    assert _validate_config_value("PRIVACY_MODE", "strict") is None
    assert _validate_config_value("MEMORY_BACKEND", "bogus")
    assert _validate_config_value("MEMORY_BACKEND", "mem0") is None
    # ports must be ints
    assert _validate_config_value("PORT", "not-a-number")

    # run_config_set refuses the bogus write (exit 1, nothing written)
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}):
        env_file = tmp_path / ".env"
        env_file.write_text("EMBEDDING_MODEL=all-MiniLM-L6-v2\n")
        import pytest
        with pytest.raises(SystemExit) as ei:
            run_config_set("EMBEDDING_MODEL", "test-model")
        assert ei.value.code == 1
        # .env unchanged
        assert "all-MiniLM-L6-v2" in env_file.read_text()
        assert "test-model" not in env_file.read_text()


def test_cli_config_set_works_even_when_config_broken(tmp_path, capsys):
    """#247: config set must not validate the current config — it's the recovery
    path when the .env is already broken (e.g. PRIVACY_MODE=strict + cloud LLM)."""
    from brainmarks.cli import run_config_set
    env_file = tmp_path / ".env"
    # A config that would crash load_settings(): strict privacy + non-local LLM.
    env_file.write_text(
        "PROVIDER=custom\nLLM_BASE_URL=https://example.com/v1\nLLM_MODEL=m\nPRIVACY_MODE=strict\n"
    )
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}):
        run_config_set("PRIVACY_MODE", "disabled")  # must not raise
    assert "PRIVACY_MODE=disabled" in env_file.read_text()


def test_cli_doctor_masks_token(tmp_path, capsys):
    """#247: doctor reports token presence, never the value."""
    from brainmarks.cli import main
    with patch.dict(os.environ, {"DATA_DIR": str(tmp_path)}):
        env_file = tmp_path / ".env"
        env_file.write_text("ACCESS_TOKEN=supersecrettokenvalue\n")
        main(["doctor"])
        out = capsys.readouterr().out
        assert "Access Token: set" in out
        assert "supersecret" not in out


def test_cli_unknown_command_errors(capsys):
    """#247: unknown subcommands error clearly instead of becoming `start`."""
    from brainmarks.cli import main
    import pytest
    with pytest.raises(SystemExit) as ei:
        main(["frobnicate"])
    assert ei.value.code == 2
    out = capsys.readouterr().err
    assert "Unknown command" in out
    assert "frobnicate" in out

