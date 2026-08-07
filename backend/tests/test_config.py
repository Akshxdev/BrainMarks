import os
import tempfile
import pytest
from pathlib import Path
from brainmarks.config import Settings, load_settings, is_localhost_url, resolve_litellm_model


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    """Ensure environment variables and local .env files don't pollute settings tests."""
    for key in ["PROVIDER", "LLM_PROVIDER", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "EMBEDDING_PROVIDER", "EMBEDDING_MODEL", "PRIVACY_MODE", "PORT", "HOST", "DATA_DIR"]:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "empty_data_dir"))
    monkeypatch.chdir(tmp_path)


def test_is_localhost_url():
    assert is_localhost_url("http://localhost:11434/v1") is True
    assert is_localhost_url("http://127.0.0.1:11434/v1") is True
    assert is_localhost_url("http://[::1]:11434/v1") is True
    assert is_localhost_url("http://0.0.0.0:8008") is True
    assert is_localhost_url("https://api.openai.com/v1") is False
    assert is_localhost_url("http://192.168.1.50:11434") is False
    assert is_localhost_url("https://my-custom-llm.domain.com/v1") is False


def test_resolve_litellm_model():
    # empty passes through; ollama gets prefixed so litellm routes correctly (#263)
    assert resolve_litellm_model("ollama", "llama3.2:3b") == "ollama/llama3.2:3b"
    assert resolve_litellm_model("ollama", "ollama/llama3.2:3b") == "ollama/llama3.2:3b"
    assert resolve_litellm_model("", "llama3.2:3b") == "llama3.2:3b"
    # non-ollama providers get prefixed once
    assert resolve_litellm_model("openrouter", "google/gemma-2-9b-it") == "openrouter/google/gemma-2-9b-it"
    assert resolve_litellm_model("openrouter", "openrouter/google/gemma-2-9b-it") == "openrouter/google/gemma-2-9b-it"
    # custom (OpenAI-compatible endpoint) must be prefixed with openai/ for litellm
    assert resolve_litellm_model("custom", "deepseek-v4-flash") == "openai/deepseek-v4-flash"
    assert resolve_litellm_model("custom", "openai/deepseek-v4-flash") == "openai/deepseek-v4-flash"
    assert resolve_litellm_model("custom", "openai/gpt-4o") == "openai/gpt-4o"


def test_resolve_litellm_base_url():
    from brainmarks.config import resolve_litellm_base_url
    # ollama: /v1 stripped (#263)
    assert resolve_litellm_base_url("ollama", "http://localhost:11434/v1") == "http://localhost:11434"
    assert resolve_litellm_base_url("ollama", "http://localhost:11434") == "http://localhost:11434"
    # other providers pass through
    assert resolve_litellm_base_url("custom", "https://opencode.ai/zen/go/v1") == "https://opencode.ai/zen/go/v1"
    assert resolve_litellm_base_url("openai", "https://api.openai.com/v1") == "https://api.openai.com/v1"
    assert resolve_litellm_base_url("ollama", None) is None


def test_build_llm_uses_custom_provider_prefix():
    from brainmarks.agent.graph import build_llm
    settings = Settings(llm_provider="custom", llm_model="deepseek-v4-flash", privacy_mode="disabled")
    llm = build_llm(settings)
    assert llm.model_name == "openai/deepseek-v4-flash"
    assert llm.api_base == settings.llm_base_url


def test_default_settings():
    settings = Settings()
    assert settings.port == 8008
    assert settings.host == "127.0.0.1"
    assert settings.llm_provider == "ollama"
    assert settings.llm_base_url == "http://localhost:11434/v1"
    assert settings.privacy_mode == "strict"
    assert settings.tagging_enabled is False
    assert settings.backend_url == "http://127.0.0.1:8008"
    assert settings.embedding_base_url is None
    assert settings.embedding_api_key is None


def test_embedding_cloud_fields(monkeypatch, tmp_path):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "openai")
    monkeypatch.setenv("EMBEDDING_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("EMBEDDING_API_KEY", "sk-emb-test")
    monkeypatch.setenv("PRIVACY_MODE", "disabled")
    s = load_settings()
    assert s.embedding_provider == "openai"
    assert s.embedding_base_url == "https://api.openai.com/v1"
    assert s.embedding_api_key == "sk-emb-test"


def test_embedding_strict_privacy_rejects_cloud_base_url(tmp_path):
    from pydantic import ValidationError
    try:
        Settings(
            data_dir=tmp_path / "emb",
            privacy_mode="strict",
            embedding_provider="openai",
            embedding_base_url="https://api.openai.com/v1",
        )
        assert False, "expected ValidationError"
    except ValidationError:
        pass


def test_backend_url_env(monkeypatch, tmp_path):
    monkeypatch.setenv("BACKEND_URL", "https://remote.example.com")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    s = load_settings()
    assert s.backend_url == "https://remote.example.com"


def test_provider_presets_resolution():
    s_openai = Settings(llm_provider="openai", privacy_mode="disabled")
    assert s_openai.llm_base_url == "https://api.openai.com/v1"

    s_groq = Settings(llm_provider="groq", privacy_mode="disabled")
    assert s_groq.llm_base_url == "https://api.groq.com/openai/v1"

    s_anthropic = Settings(llm_provider="anthropic", privacy_mode="disabled")
    assert s_anthropic.llm_base_url == "https://api.anthropic.com/v1"

    s_openrouter = Settings(llm_provider="openrouter", privacy_mode="disabled")
    assert s_openrouter.llm_base_url == "https://openrouter.ai/api/v1"

    s_ollama = Settings(llm_provider="ollama", privacy_mode="strict")
    assert s_ollama.llm_base_url == "http://localhost:11434/v1"


def test_custom_url_override_wins():
    settings = Settings(
        llm_provider="custom",
        llm_base_url="http://localhost:8000/v1",
        privacy_mode="strict"
    )
    assert settings.llm_provider == "custom"
    assert settings.llm_base_url == "http://localhost:8000/v1"


def test_cloud_provider_strict_mode_rejected():
    with pytest.raises(ValueError, match="PRIVACY_MODE=strict blocks non-localhost LLM provider"):
        Settings(llm_provider="openai", privacy_mode="strict")


def test_cloud_embedding_provider_strict_mode_rejected():
    with pytest.raises(ValueError, match="PRIVACY_MODE=strict blocks non-localhost Embedding provider"):
        Settings(embedding_provider="openai", privacy_mode="strict")


def test_privacy_mode_strict_blocks_remote():
    with pytest.raises(ValueError, match="PRIVACY_MODE=strict blocks non-localhost LLM provider"):
        Settings(
            llm_provider="custom",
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
        llm_provider="openai",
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
  provider: "ollama"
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
        assert settings.llm_provider == "ollama"
        assert settings.llm_model == "qwen2.5:7b"
        assert settings.privacy_mode == "strict"
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def test_load_settings_from_data_dir_env(monkeypatch, tmp_path):
    """Verify that load_settings reads data_dir/.env on backend restart."""
    data_dir = tmp_path / "brainmarks_data"
    data_dir.mkdir()
    env_file = data_dir / ".env"
    env_file.write_text(
        "PROVIDER=openrouter\n"
        "LLM_BASE_URL=https://openrouter.ai/api/v1\n"
        "LLM_API_KEY=sk-or-testkey-123\n"
        "LLM_MODEL=anthropic/claude-3.5-sonnet\n"
        "PRIVACY_MODE=disabled\n"
    )

    monkeypatch.setenv("DATA_DIR", str(data_dir))
    settings = load_settings()

    assert settings.llm_provider == "openrouter"
    assert settings.llm_base_url == "https://openrouter.ai/api/v1"
    assert settings.llm_api_key == "sk-or-testkey-123"
    assert settings.llm_model == "anthropic/claude-3.5-sonnet"
    assert settings.privacy_mode == "disabled"


def test_data_dir_env_wins_over_cwd_env(monkeypatch, tmp_path):
    """Admin-managed data_dir/.env must override a repo-level CWD .env (issue: Admin changes appeared not to update)."""
    data_dir = tmp_path / "runtime_data"
    data_dir.mkdir()
    (data_dir / ".env").write_text(
        "PROVIDER=custom\n"
        "LLM_BASE_URL=https://opencode.ai/zen/go/v1\n"
        "LLM_MODEL=deepseek-v4-flash\n"
        "PRIVACY_MODE=disabled\n"
    )

    # Repo-level CWD .env with conflicting values
    cwd = tmp_path / "repo"
    cwd.mkdir()
    (cwd / ".env").write_text(
        "PROVIDER=openrouter\n"
        "LLM_MODEL=google/gemma-4-26b-a4b-it:free\n"
    )

    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.chdir(cwd)
    settings = load_settings()

    assert settings.llm_provider == "custom"
    assert settings.llm_model == "deepseek-v4-flash"
    assert settings.llm_base_url == "https://opencode.ai/zen/go/v1"
