from brainmarks.cli import parse_args


def test_cli_default_args():
    args = parse_args([])
    assert args.port is None
    assert args.host is None
    assert args.config is None
    assert args.no_open is False


def test_cli_custom_args():
    args = parse_args([
        "--port", "9000",
        "--host", "0.0.0.0",
        "--config", "config.yaml",
        "--no-open"
    ])
    assert args.port == 9000
    assert args.host == "0.0.0.0"
    assert args.config == "config.yaml"
    assert args.no_open is True
