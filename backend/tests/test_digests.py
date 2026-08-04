import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock, MagicMock

from brainmarks.digests import recent_topics, generate_digest
from brainmarks.db.sqlite import SQLiteStore


@pytest_asyncio.fixture
async def digest_store(tmp_path):
    store = SQLiteStore(tmp_path / "digest.db")
    await store.init_db()
    bm = await store.add_bookmark(url="https://example.com/d1", title="D One")
    await store.update_bookmark_status(bm["id"], status="active", http_status=200)
    await store.set_bookmark_tags(bm["id"], ["python", "ai"])
    bm2 = await store.add_bookmark(url="https://example.com/d2", title="D Two")
    await store.update_bookmark_status(bm2["id"], status="active", http_status=200)
    await store.set_bookmark_tags(bm2["id"], ["python"])
    yield store
    await store.close()


@pytest.mark.asyncio
async def test_recent_topics_uses_configured(digest_store):
    topics = await recent_topics(digest_store, ["ai", "systems"])
    assert topics == ["ai", "systems"]


@pytest.mark.asyncio
async def test_recent_topics_falls_back_to_tags(digest_store):
    topics = await recent_topics(digest_store, [])
    assert "python" in topics


@pytest.mark.asyncio
async def test_generate_digest_persists_and_reports_progress(digest_store):
    from brainmarks.agent.graph import run_agent
    progress = {}
    with patch("brainmarks.digests.run_agent", new_callable=AsyncMock) as m:
        m.return_value = {"answer": "Python bookmarks discuss the language ecosystem. [Source](https://example.com/d1)"}
        digest = await generate_digest(digest_store, ["python"], settings=None, progress=progress)
    assert digest["title"]
    assert "## python" in digest["body"]
    assert "https://example.com/d1" in digest["body"]
    listed = await digest_store.list_digests()
    assert any(d["id"] == digest["id"] for d in listed)
    assert progress["status"] == "done"
    assert progress["generated_id"] == digest["id"]
    assert progress["total_topics"] == 1
    assert progress["current_topic"] == 1


def test_digests_api(tmp_path):
    from brainmarks.main import create_app
    from brainmarks.config import Settings
    settings = Settings(data_dir=tmp_path / "da", privacy_mode="strict", access_token="tok")
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)

    client = TestClient(app)
    with client:
        client.headers.update({"Host": "127.0.0.1:8008"})
        # seed a digest directly
        store = app.state.sqlite_store
        import asyncio
        d = asyncio.run(store.add_digest("Digest — 2026", "# hello digest body"))

        res = client.get("/api/digests")
        assert res.status_code == 200
        assert res.json()["count"] >= 1

        res2 = client.get(f"/api/digests/{d['id']}")
        assert res2.status_code == 200
        assert "hello digest body" in res2.json()["body"]

        # generate endpoint (background start + status)
        with patch("brainmarks.digests.run_agent", new_callable=AsyncMock) as m:
            m.return_value = {"answer": "summarized content"}
            gen = client.post("/api/digests/generate")
            assert gen.status_code == 200
            assert gen.json()["status"] == "started"

        status = client.get("/api/digests/status")
        assert status.status_code == 200
        assert status.json()["status"] in ("running", "idle", "done")
