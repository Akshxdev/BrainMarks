import os
import tempfile
import pytest
from brainmarks.config import Settings, load_settings, is_localhost_url


def test_is_localhost_url():
    assert is_localhost_url("http://localhost:11434/v1") is True
    assert is_localhost_url("http://127.0.0.1:11434/v1") is True
    assert is_localhost_url("http://[::1]:11434/v1") is True
    assert is_localhost_url("http://0.0.0.0:8008") is True
    assert is_localhost_url("https://api.openai.com/v1") is False
    assert is_localhost_url("http://192.168.1.50:11434") is False
    assert is_localhost_url("https://my-custom-llm.domain.com/v1") is False


def test_default_settings():
    settings = Settings()
    assert settings.port == 8008
    assert settings.host == "127.0.0.1"
    assert settings.llm_base_url == "http://localhost:11434/v1"
    assert settings.privacy_mode == "strict"
    assert settings.tagging_enabled is True


def test_privacy_mode_strict_blocks_remote():
    with pytest.raises(ValueError, match="PRIVACY_MODE=strict blocks non-localhost LLM endpoint"):
        Settings(
            llm_base_url="https://api.openai.com/v1",
            privacy_mode="strict"
        )


def test_privacy_mode_strict_blocks_remote_tagger():
    with pytest.raises(ValueError, match="PRIVACY_MODE=strict blocks non-localhost Tagger endpoint"):
        Settings(
            llm_base_url="http://localhost:11434/v1",
            tagger_base_url="https://api.openai.com/v1",
            privacy_mode="strict"
        )


def test_privacy_mode_disabled_allows_remote():
    settings = Settings(
        llm_base_url="https://api.openai.com/v1",
        privacy_mode="disabled"
    )
    assert settings.llm_base_url == "https://api.openai.com/v1"
    assert settings.privacy_mode == "disabled"


def test_load_settings_from_yaml():
    yaml_content = """
server:
  port: 9090
  host: "0.0.0.0"
llm:
  base_url: "http://localhost:11434/v1"
  model: "qwen2.5:7b"
privacy:
  mode: "strict"
"""
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
        f.write(yaml_content)
        temp_path = f.name

    try:
        settings = load_settings(config_path=temp_path)
        assert settings.port == 9090
        assert settings.host == "0.0.0.0"
        assert settings.llm_model == "qwen2.5:7b"
        assert settings.privacy_mode == "strict"
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
