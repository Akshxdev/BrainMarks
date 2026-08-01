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


def test_bookmarks_post_and_get(temp_app):
    client = TestClient(temp_app)

    mock_fetch_result = {
        "status": "ok",
        "http_status": 200,
        "raw_html": "<html><head><title>API Test Page</title></head><body><p>Testing FastAPI bookmark ingestion.</p></body></html>",
        "error_message": None
    }

    # Patch fetch_url in the pipeline fetcher module directly, not httpx globally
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


def test_embedding_model_swap_detection_route(tmp_path):
    data_dir = tmp_path / "data_swap"
    # App 1 with initial model
    settings_1 = Settings(data_dir=data_dir, embedding_model="all-MiniLM-L6-v2")
    app_1 = create_app(settings_1)
    with TestClient(app_1):
        assert app_1.state.reindex_required is False

    # App 2 with swapped model name (mock VectorStore initialization to avoid downloading new model weights in test)
    settings_2 = Settings(data_dir=data_dir, embedding_model="custom-swapped-model")
    with patch.object(VectorStore, "__init__", return_value=None):
        app_2 = create_app(settings_2)
        with TestClient(app_2):
            assert app_2.state.reindex_required is True
