import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from brainmarks.main import create_app
from brainmarks.config import Settings


@pytest.fixture
def remote_app(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "remotedata",
        privacy_mode="strict",
        access_token="test-token-abc123",
    )
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    return app


def _client(app, host="127.0.0.1"):
    with TestClient(app) as c:
        c.headers.update({"Host": host})
        return c


def test_localhost_zero_auth(remote_app):
    with TestClient(remote_app) as client:
        client.headers.update({"Host": "127.0.0.1:8008"})
        res = client.get("/health")
        assert res.status_code == 200
        res2 = client.post("/api/search", json={"query": "anything"})
        assert res2.status_code == 200  # search works without token on localhost


def test_remote_without_token_401(remote_app):
    with TestClient(remote_app) as client:
        client.headers.update({"Host": "192.168.1.50"})
        res = client.get("/api/bookmarks")
        assert res.status_code == 401
        assert "token" in res.json()["detail"].lower()


def test_remote_with_token_ok(remote_app):
    with TestClient(remote_app) as client:
        client.headers.update({"Host": "192.168.1.50"})
        client.headers.update({"Authorization": "Bearer test-token-abc123"})
        res = client.get("/api/bookmarks")
        assert res.status_code == 200


def test_remote_wrong_token_401(remote_app):
    with TestClient(remote_app) as client:
        client.headers.update({"Host": "192.168.1.50"})
        client.headers.update({"Authorization": "Bearer wrong-token"})
        res = client.get("/api/bookmarks")
        assert res.status_code == 401


def test_remote_token_query_param(remote_app):
    with TestClient(remote_app) as client:
        client.headers.update({"Host": "192.168.1.50"})
        res = client.get("/api/bookmarks?token=test-token-abc123")
        assert res.status_code == 200


def test_remote_health_open(remote_app):
    with TestClient(remote_app) as client:
        client.headers.update({"Host": "192.168.1.50"})
        res = client.get("/health")
        assert res.status_code == 200


def test_regenerate_invalidates_old_token(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "regendata",
        privacy_mode="strict",
        access_token="old-token",
    )
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)

    with TestClient(app) as client:
        client.headers.update({"Host": "192.168.1.50"})
        client.headers.update({"Authorization": "Bearer old-token"})
        # regenerate (authenticated with the current token)
        regen = client.post("/api/admin/token/regenerate")
        assert regen.status_code == 200
        new_token = regen.json()["access_token"]
        assert new_token != "old-token"

        # old token now 401
        client.headers.update({"Authorization": f"Bearer old-token"})
        res = client.get("/api/bookmarks")
        assert res.status_code == 401

        # new token works
        client.headers.update({"Authorization": f"Bearer {new_token}"})
        res2 = client.get("/api/bookmarks")
        assert res2.status_code == 200

        # persisted to data_dir/.env
        env_text = (tmp_path / "regendata" / ".env").read_text()
        assert f"ACCESS_TOKEN={new_token}" in env_text
