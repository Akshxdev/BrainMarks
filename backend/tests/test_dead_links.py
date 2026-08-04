import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock

from brainmarks.probe import run_probe_pass, probe_sources, _probeable
from brainmarks.db.sqlite import SQLiteStore


def test_probeable_only_web_urls():
    assert _probeable("https://example.com/x")
    assert _probeable("http://example.com/x")
    assert not _probeable("file://notes.md")
    assert not _probeable("doc://abc123")
    assert not _probeable("session://xyz")


@pytest_asyncio.fixture
async def store(tmp_path):
    s = SQLiteStore(tmp_path / "probe.db")
    await s.init_db()
    yield s
    await s.close()


async def _add_active(store, url, title):
    bm = await store.add_bookmark(url=url, title=title)
    await store.update_bookmark_status(bm["id"], status="active", http_status=200)
    await store.save_source(bm["id"], url, "", "content for probing")
    return bm


@pytest.mark.asyncio
async def test_probe_marks_dead(store):
    bm = await _add_active(store, "https://example.com/gone", "Gone")
    with patch("brainmarks.probe.fetch_url", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = {"status": "dead", "http_status": 404, "error_message": "404"}
        dead = await probe_sources(store, ["https://example.com/gone"])
    assert dead == 1
    updated = await store.get_bookmark(bm["id"])
    assert updated["status"] == "dead"
    assert updated["http_status"] == 404


@pytest.mark.asyncio
async def test_probe_keeps_live(store):
    bm = await _add_active(store, "https://example.com/alive", "Alive")
    with patch("brainmarks.probe.fetch_url", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = {"status": "ok", "http_status": 200, "raw_html": "<html></html>", "error_message": None}
        dead = await probe_sources(store, ["https://example.com/alive"])
    assert dead == 0
    updated = await store.get_bookmark(bm["id"])
    assert updated["status"] == "active"


@pytest.mark.asyncio
async def test_run_probe_pass_counts(store):
    await _add_active(store, "https://example.com/g1", "G1")
    await _add_active(store, "https://example.com/g2", "G2")
    with patch("brainmarks.probe.fetch_url", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = {"status": "dead", "http_status": 404, "error_message": "404"}
        result = await run_probe_pass(store)
    assert result["probed"] == 2
    assert result["dead"] == 2


def test_retry_recovers_dead_source(tmp_path):
    from brainmarks.main import create_app
    from brainmarks.config import Settings
    settings = Settings(data_dir=tmp_path / "rd", privacy_mode="strict", access_token="tok")
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)

    client = TestClient(app)
    with client:
        client.headers.update({"Host": "127.0.0.1:8008"})
        bm = client.post("/api/bookmarks", json={"url": "https://example.com/retry", "title": "Retry Me"}).json()
        assert bm["status"] in ("active", "dead")

        mock_fetch = {"status": "ok", "http_status": 200, "raw_html": "<html><title>Recovered</title></html>", "error_message": None}
        with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mf:
            mf.return_value = mock_fetch
            res = client.post(f"/api/bookmarks/{bm['id']}/retry")
            assert res.status_code == 200
            assert res.json()["status"] == "active"


def test_search_excludes_dead_by_default(tmp_path):
    from brainmarks.main import create_app
    from brainmarks.config import Settings
    from brainmarks.db.vector import VectorStore

    settings = Settings(data_dir=tmp_path / "se", privacy_mode="strict", access_token="tok")
    app = create_app(settings)
    client = TestClient(app)

    with client:
        client.headers.update({"Host": "127.0.0.1:8008"})
        store = app.state.sqlite_store
        bm = __import__("asyncio").run(store.add_bookmark(url="https://example.com/dead", title="Dead Doc"))
        __import__("asyncio").run(store.update_bookmark_status(bm["id"], status="dead", http_status=404))
        __import__("asyncio").run(store.save_source(bm["id"], "https://example.com/dead", "", "unique dead content keyword zebra"))
        app.state.vector_store.add_chunks(bm["id"], [{"chunk_index": 0, "text": "unique dead content keyword zebra", "start_char": 0, "end_char": 32, "title": "Dead Doc", "url": "https://example.com/dead"}])

        # default: dead excluded
        r = client.post("/api/search", json={"query": "unique dead content keyword zebra", "top_k": 5})
        assert all(res["title"] != "Dead Doc" for res in r.json()["results"])

        # include_dead: dead included
        r2 = client.post("/api/search", json={"query": "unique dead content keyword zebra", "top_k": 5, "filters": {"include_dead": True}})
        assert any(res["title"] == "Dead Doc" for res in r2.json()["results"])


def test_probe_endpoint(tmp_path):
    from brainmarks.main import create_app
    from brainmarks.config import Settings
    settings = Settings(data_dir=tmp_path / "pe", privacy_mode="strict", access_token="tok")
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    client = TestClient(app)
    with client:
        client.headers.update({"Host": "127.0.0.1:8008"})
        with patch("brainmarks.routes.admin.run_probe_pass", new_callable=AsyncMock) as m:
            m.return_value = {"probed": 3, "dead": 1, "recovered": 0}
            res = client.post("/api/admin/probe")
            assert res.status_code == 200
            assert res.json()["dead"] == 1
