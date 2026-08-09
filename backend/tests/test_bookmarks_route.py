import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock

from brainmarks.main import create_app
from brainmarks.config import Settings
from brainmarks.db.vector import VectorStore


@pytest.fixture
def temp_app(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "data",
        privacy_mode="strict",
        embedding_model="all-MiniLM-L6-v2"
    )
    app = create_app(settings)
    return app


def test_bookmarks_post_get_and_delete(temp_app):
    client = TestClient(temp_app)

    mock_fetch_result = {
        "status": "ok",
        "http_status": 200,
        "raw_html": "<html><head><title>API Test Page</title></head><body><p>Testing FastAPI bookmark ingestion.</p></body></html>",
        "error_message": None
    }

    with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = mock_fetch_result

        with client:
            # 1. POST /api/bookmarks
            response = client.post("/api/bookmarks", json={"url": "https://example.com/api-test"})
            assert response.status_code == 200
            data = response.json()
            assert data["url"] == "https://example.com/api-test"
            assert data["status"] == "active"
            assert data["title"] == "API Test Page"
            assert data["source_type"] == "bookmark"
            bm_id = data["id"]

            # 2. GET /api/bookmarks
            list_res = client.get("/api/bookmarks")
            assert list_res.status_code == 200
            bookmarks = list_res.json()
            assert len(bookmarks) == 1
            assert bookmarks[0]["id"] == bm_id

            # 3. GET /api/bookmarks/{id}
            get_res = client.get(f"/api/bookmarks/{bm_id}")
            assert get_res.status_code == 200
            detail = get_res.json()
            assert detail["id"] == bm_id
            assert detail["source"] is not None
            assert "FastAPI bookmark" in detail["source"]["extracted_text"]

            # 4. DELETE /api/bookmarks/{id}
            del_res = client.delete(f"/api/bookmarks/{bm_id}")
            assert del_res.status_code == 200
            assert del_res.json()["status"] == "deleted"

            # 5. Verify deleted
            get_del = client.get(f"/api/bookmarks/{bm_id}")
            assert get_del.status_code == 404


def test_source_type_creation_and_filtering(temp_app):
    client = TestClient(temp_app)

    mock_fetch_result = {
        "status": "ok",
        "http_status": 200,
        "raw_html": "<html><head><title>Web Page Title</title></head><body><p>Web page content.</p></body></html>",
        "error_message": None
    }

    with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = mock_fetch_result

        with client:
            # Create a bookmark with source_type='webpage'
            res = client.post("/api/bookmarks", json={
                "url": "https://example.com/webpage-source",
                "source_type": "webpage"
            })
            assert res.status_code == 200
            data = res.json()
            assert data["source_type"] == "webpage"


def test_bookmarks_batch_and_delete_by_url(temp_app):
    client = TestClient(temp_app)

    mock_fetch_result = {
        "status": "ok",
        "http_status": 200,
        "raw_html": "<html><head><title>Batch Page</title></head><body><p>Batch content.</p></body></html>",
        "error_message": None
    }

    with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = mock_fetch_result

        with client:
            # 1. POST /api/bookmarks/batch
            batch_res = client.post("/api/bookmarks/batch", json={
                "items": [
                    {"url": "https://example.com/item1", "title": "Item 1", "folder_path": "Bookmarks Bar/Python"},
                    {"url": "https://example.com/item2", "title": "Item 2", "folder_path": "Bookmarks Bar/AI"}
                ]
            })
            assert batch_res.status_code == 200
            res_data = batch_res.json()
            assert res_data["imported_count"] == 2
            assert res_data["already_exists_count"] == 0
            assert res_data["bookmarks"][0]["folder_path"] == "Bookmarks Bar/Python"

            # Re-import same batch: both are already active, so they must be
            # skipped (no re-fetch/re-embed) and reported as already_exists.
            batch_res2 = client.post("/api/bookmarks/batch", json={
                "items": [
                    {"url": "https://example.com/item1", "title": "Item 1", "folder_path": "Bookmarks Bar/Python"},
                    {"url": "https://example.com/item2", "title": "Item 2", "folder_path": "Bookmarks Bar/AI"}
                ]
            })
            assert batch_res2.status_code == 200
            res_data2 = batch_res2.json()
            assert res_data2["imported_count"] == 0
            assert res_data2["already_exists_count"] == 2
            assert res_data2["already_exists"][0]["url"] == "https://example.com/item1"

            # 2. PATCH /api/bookmarks/folder-path (onMoved event simulation)
            patch_res = client.patch("/api/bookmarks/folder-path", json={
                "url": "https://example.com/item1",
                "folder_path": "Bookmarks Bar/Archive"
            })
            assert patch_res.status_code == 200
            assert patch_res.json()["status"] == "updated"

            # 3. GET /api/bookmarks and verify updated folder_path
            list_res = client.get("/api/bookmarks")
            assert list_res.status_code == 200
            bms = list_res.json()
            bm1 = next(b for b in bms if b["url"] == "https://example.com/item1")
            assert bm1["folder_path"] == "Bookmarks Bar/Archive"

            # 4. DELETE /api/bookmarks/by-url
            del_url_res = client.request("DELETE", "/api/bookmarks/by-url", json={"url": "https://example.com/item1"})
            assert del_url_res.status_code == 200
            assert del_url_res.json()["status"] == "deleted"


def test_embedding_model_swap_detection_route(tmp_path):
    data_dir = tmp_path / "data_swap"
    settings_1 = Settings(data_dir=data_dir, embedding_model="all-MiniLM-L6-v2")
    app_1 = create_app(settings_1)
    with TestClient(app_1):
        assert app_1.state.reindex_required is False

    settings_2 = Settings(data_dir=data_dir, embedding_model="custom-swapped-model")
    with patch.object(VectorStore, "__init__", return_value=None):
        app_2 = create_app(settings_2)
        with TestClient(app_2):
            assert app_2.state.reindex_required is True
