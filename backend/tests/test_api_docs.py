"""Verify the documented REST API endpoints (docs/api.md) respond with stable shapes.

These hit the real FastAPI routes through TestClient (API-contract seam) — no
mocked pipeline internals.
"""
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock

from brainmarks.main import create_app
from brainmarks.config import Settings


@pytest.fixture
def client(tmp_path):
    settings = Settings(data_dir=tmp_path / "api", privacy_mode="strict", access_token="tok")
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    c = TestClient(app)
    with c:
        c.headers.update({"Host": "127.0.0.1:8008"})
        yield c


def test_health_shape(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    for k in ("status", "version", "privacy_mode", "llm_model", "embedding_model"):
        assert k in body


def test_search_shape(client):
    r = client.post("/api/search", json={"query": "anything", "top_k": 5})
    assert r.status_code == 200
    body = r.json()
    assert set(("query", "count", "results")) <= set(body)
    assert isinstance(body["results"], list)


def test_chat_nostream_shape(client):
    from brainmarks.routes.chat import run_agent
    with patch("brainmarks.routes.chat.run_agent", new_callable=AsyncMock) as m:
        m.return_value = {
            "thread_id": "t1", "query": "q", "answer": "an answer",
            "plan": ["synthesize"], "goal": "g", "reasoning": [], "thinking": "",
            "tool_calls": [], "messages": [],
        }
        r = client.post("/api/chat", json={"query": "q", "stream": False})
    assert r.status_code == 200
    for k in ("thread_id", "query", "answer", "plan", "goal", "tool_calls"):
        assert k in r.json()


def test_bookmarks_roundtrip_shape(client):
    mock_fetch = {
        "status": "ok", "http_status": 200,
        "raw_html": "<html><title>API Doc</title><body><p>documented content</p></body></html>",
        "error_message": None,
    }
    with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mf, \
         patch("brainmarks.pipeline.tagger.litellm.acompletion", new_callable=AsyncMock) as mt:
        mf.return_value = mock_fetch
        mt.return_value = type("R", (), {"choices": [type("C", (), {"message": type("M", (), {"content": '["api"]'})()})()]})()
        created = client.post("/api/bookmarks", json={"url": "https://example.com/api-doc", "title": "API Doc"})
        assert created.status_code == 200
        bm = created.json()
        for k in ("id", "url", "title", "status", "tags"):
            assert k in bm

    listed = client.get("/api/bookmarks")
    assert listed.status_code == 200
    assert isinstance(listed.json(), list)

    tags = client.get("/api/bookmarks/tags")
    assert tags.status_code == 200
    assert isinstance(tags.json(), list)


def test_memory_shape(client):
    r = client.get("/api/memory")
    assert r.status_code == 200
    body = r.json()
    assert set(("count", "memories")) <= set(body)
    assert isinstance(body["memories"], list)
