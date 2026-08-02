import pytest
from fastapi.testclient import TestClient
from brainmarks.main import create_app
from brainmarks.config import Settings


@pytest.fixture
def temp_app(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "data",
        privacy_mode="strict",
        llm_provider="ollama",
        llm_base_url="http://localhost:11434/v1"
    )
    return create_app(settings)


def test_get_admin_config(temp_app):
    client = TestClient(temp_app)

    res = client.get("/api/admin/config")
    assert res.status_code == 200
    data = res.json()
    assert data["llm_provider"] == "ollama"
    assert data["llm_base_url"] == "http://localhost:11434/v1"
    assert data["privacy_mode"] == "strict"
    assert data["tagging_enabled"] is True


def test_put_admin_config_success(temp_app):
    client = TestClient(temp_app)

    put_res = client.put("/api/admin/config", json={
        "llm_model": "qwen2.5:7b",
        "tagging_enabled": False
    })
    assert put_res.status_code == 200
    data = put_res.json()
    assert data["llm_model"] == "qwen2.5:7b"
    assert data["tagging_enabled"] is False

    get_res = client.get("/api/admin/config")
    assert get_res.json()["llm_model"] == "qwen2.5:7b"


def test_put_admin_config_cloud_strict_rejected(temp_app):
    client = TestClient(temp_app)

    res = client.put("/api/admin/config", json={
        "llm_provider": "openai",
        "privacy_mode": "strict"
    })
    assert res.status_code == 400
    assert "PRIVACY_MODE=strict blocks non-localhost LLM provider" in res.json()["detail"]


def test_put_admin_config_unknown_provider_rejected(temp_app):
    client = TestClient(temp_app)

    res = client.put("/api/admin/config", json={
        "llm_provider": "invalid-provider-name"
    })
    assert res.status_code == 400
    assert "Unknown provider" in res.json()["detail"]


def test_post_admin_reindex(temp_app):
    client = TestClient(temp_app)

    with client:
        res = client.post("/api/admin/reindex")
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "ok"
        assert "reindexed_count" in data
