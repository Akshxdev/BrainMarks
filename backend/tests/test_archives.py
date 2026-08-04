import pytest
import pytest_asyncio
from pathlib import Path
from unittest.mock import patch, AsyncMock

from brainmarks.archives import create_archive, read_archive, remove_archive, has_archive, storage_usage, fetch_page_with_archive_fallback
from brainmarks.db.sqlite import SQLiteStore


@pytest.mark.asyncio
@pytest.mark.asyncio
async def test_archive_create_read_remove(tmp_path):
    mock_resp = AsyncMock()
    mock_resp.status_code = 200
    mock_resp.text = "<html><head><title>Archived</title></head><body><p>snapshot body</p></body></html>"
    with patch("brainmarks.archives.httpx.AsyncClient.get", return_value=mock_resp):
        path = await create_archive(tmp_path, "https://example.com/arch", "bm1")
    assert path is not None
    assert has_archive(tmp_path, "bm1")
    html = read_archive(tmp_path, "bm1")
    assert "snapshot body" in html
    usage = storage_usage(tmp_path)
    assert usage["archives"] >= 1
    assert usage["bytes"] > 0
    assert remove_archive(tmp_path, "bm1")
    assert not has_archive(tmp_path, "bm1")


@pytest.mark.asyncio
@pytest.mark.asyncio
async def test_archive_fetch_fallback(tmp_path):
    store = SQLiteStore(tmp_path / "a.db")
    await store.init_db()
    bm = await store.add_bookmark(url="https://example.com/live", title="Live")
    await store.update_bookmark_status(bm["id"], status="dead", http_status=404)
    await store.save_source(bm["id"], "https://example.com/live", "", "old")
    import brainmarks.archives as arch
    # seed an archive
    (tmp_path / "archives" / bm["id"]).mkdir(parents=True)
    (tmp_path / "archives" / bm["id"] / "index.html").write_text(
        "<html><head><title>Saved Snapshot</title></head><body><p>archived content body</p></body></html>"
    )
    # live fetch fails
    with patch("brainmarks.archives.fetch_url", new_callable=AsyncMock) as mf:
        mf.return_value = {"status": "dead", "http_status": 404, "error_message": "gone"}
        result = await fetch_page_with_archive_fallback(tmp_path, store, "https://example.com/live")
    assert "archived content body" in result
    assert "archived" in result.lower()
    await store.close()


def test_archive_route(tmp_path):
    from fastapi.testclient import TestClient
    from brainmarks.main import create_app
    from brainmarks.config import Settings
    settings = Settings(data_dir=tmp_path / "ar", privacy_mode="strict", access_token="tok")
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    client = TestClient(app)

    mock_fetch = {
        "status": "ok", "http_status": 200,
        "raw_html": "<html><title>Archivable</title><body><p>page to archive</p></body></html>",
        "error_message": None,
    }
    mock_http = AsyncMock()
    mock_http.status_code = 200
    mock_http.text = mock_fetch["raw_html"]

    with client:
        client.headers.update({"Host": "127.0.0.1:8008"})
        with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mf, \
             patch("brainmarks.archives.httpx.AsyncClient.get", return_value=mock_http):
            mf.return_value = mock_fetch
            bm = client.post("/api/bookmarks", json={"url": "https://example.com/arc", "title": "Arc"}).json()

            res = client.post(f"/api/bookmarks/{bm['id']}/archive")
            assert res.status_code == 200
            assert res.json()["status"] == "archived"

            detail = client.get(f"/api/bookmarks/{bm['id']}")
            assert detail.json()["archived_at"]

            rem = client.delete(f"/api/bookmarks/{bm['id']}/archive")
            assert rem.status_code == 200
