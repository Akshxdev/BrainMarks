"""Category taxonomy (v5): taxonomy CRUD, counts, assignment scoping, and source lifecycle."""
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock, MagicMock

from brainmarks.main import create_app
from brainmarks.config import Settings


@pytest.fixture
def client(tmp_path):
    settings = Settings(data_dir=tmp_path / "cat", privacy_mode="strict", access_token="tok", tagging_enabled=True)
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    c = TestClient(app)
    with c:
        c.headers.update({"Host": "127.0.0.1:8008"})
        yield c


def test_categories_disabled_by_default(tmp_path):
    settings = Settings(data_dir=tmp_path / "d", privacy_mode="strict", access_token="tok", tagging_enabled=False)
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    c = TestClient(app)
    with c:
        c.headers.update({"Host": "127.0.0.1:8008"})
        r = c.get("/api/categories")
        assert r.status_code == 200
        body = r.json()
        assert body["enabled"] is False
        assert body["categories"] == []
        assert body["uncategorized"] == 0


def test_suggest_requires_enabled(tmp_path):
    settings = Settings(data_dir=tmp_path / "d", privacy_mode="strict", access_token="tok", tagging_enabled=False)
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    c = TestClient(app)
    with c:
        c.headers.update({"Host": "127.0.0.1:8008"})
        r = c.post("/api/categories/suggest")
        assert r.status_code == 400


def test_taxonomy_crud_and_counts(client):
    # Empty taxonomy
    r = client.get("/api/categories")
    assert r.json()["categories"] == []

    # Seed a source with a category
    client.put("/api/categories", json={"categories": ["python", "ai"]})
    r = client.get("/api/categories")
    cats = r.json()["categories"]
    assert cats == [{"name": "python", "count": 0}, {"name": "ai", "count": 0}]

    # Rename
    r = client.patch("/api/categories/python", json={"name": "python-dev"})
    assert r.status_code == 200
    r = client.get("/api/categories")
    assert [c["name"] for c in r.json()["categories"]] == ["python-dev", "ai"]

    # Merge ai into python-dev
    r = client.post("/api/categories/merge", json={"source": "ai", "target": "python-dev"})
    assert r.status_code == 200
    r = client.get("/api/categories")
    assert [c["name"] for c in r.json()["categories"]] == ["python-dev"]

    # Delete
    r = client.delete("/api/categories/python-dev")
    assert r.status_code == 200
    assert r.json()["deleted"] == "python-dev"
    r = client.get("/api/categories")
    assert r.json()["categories"] == []


def test_rename_into_existing_is_rejected(client):
    client.put("/api/categories", json={"categories": ["python", "ai"]})
    r = client.patch("/api/categories/python", json={"name": "ai"})
    assert r.status_code == 400
    r = client.get("/api/categories")
    assert [c["name"] for c in r.json()["categories"]] == ["python", "ai"]


def test_suggest_returns_proposal(client):
    from brainmarks.main import app as _  # noqa
    # Mock the tagger's suggest_taxonomy through the app pipeline.
    mock_tagger = MagicMock()
    mock_tagger.suggest_taxonomy = AsyncMock(return_value=["python", "ai", "web", "databases"])
    with patch.object(client.app.state.pipeline, "tagger", mock_tagger):
        r = client.post("/api/categories/suggest")
    assert r.status_code == 200
    assert "python" in r.json()["suggested"]


def test_manual_category_reassignment(client):
    # Seed a bookmark with tags, then move it to Uncategorized via the endpoint.
    with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = {
            "status": "ok", "http_status": 200,
            "raw_html": "<html><head><title>X</title></head><body><p>content here</p></body></html>",
            "error_message": None,
        }
        r = client.post("/api/bookmarks", json={"url": "https://example.com/cat-manual"})
        assert r.status_code == 200
        bm_id = r.json()["id"]

    # Manually assign a category
    r = client.post(f"/api/bookmarks/{bm_id}/category", json={"category": "python"})
    assert r.status_code == 200
    assert r.json()["tags"][0] == "python"

    # Move to Uncategorized (clear primary)
    r = client.post(f"/api/bookmarks/{bm_id}/category", json={"category": ""})
    assert r.status_code == 200
    assert r.json()["tags"] == []

    r = client.get("/api/bookmarks")
    assert all(b["id"] != bm_id for b in r.json()) or any(b["tags"] == [] for b in r.json() if b["id"] == bm_id)


def test_delete_category_moves_sources_to_uncategorized(client):
    client.put("/api/categories", json={"categories": ["python"]})
    # Seed an active source, then manually categorize it
    with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = {
            "status": "ok", "http_status": 200,
            "raw_html": "<html><head><title>Y</title></head><body><p>content here</p></body></html>",
            "error_message": None,
        }
        r = client.post("/api/bookmarks", json={"url": "https://example.com/cat-del"})
        bm_id = r.json()["id"]
    client.post(f"/api/bookmarks/{bm_id}/category", json={"category": "python"})

    r = client.get("/api/categories")
    assert r.json()["categories"] == [{"name": "python", "count": 1}]

    r = client.delete("/api/categories/python")
    assert r.json()["moved_to_uncategorized"] == 1

    r = client.get("/api/categories")
    assert r.json()["categories"] == []
    assert r.json()["uncategorized"] == 1


def test_untagged_sources_count_as_uncategorized(client):
    # A source with NO tags at all must count as Uncategorized.
    with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = {
            "status": "ok", "http_status": 200,
            "raw_html": "<html><head><title>Plain</title></head><body><p>no taxonomy</p></body></html>",
            "error_message": None,
        }
        r = client.post("/api/bookmarks", json={"url": "https://example.com/no-tags"})
        assert r.status_code == 200

    client.put("/api/categories", json={"categories": ["python"]})
    r = client.get("/api/categories")
    assert r.json()["uncategorized"] >= 1


def test_search_categories_filter_scopes_results(client):
    from brainmarks.routes.search import SearchFilters, filters_to_dict

    # Categories map to the same any-match metadata filter as topics.
    f = SearchFilters(categories=["python", "Uncategorized"])
    out = filters_to_dict(f)
    assert out is not None and out["topics"] == ["python"]  # Uncategorized excluded from server-side scoping

    # No categories + no topics → no filter (All = full library)
    assert filters_to_dict(SearchFilters()) is None

    # Both topics and categories combine
    f2 = SearchFilters(topics=["ai"], categories=["python"])
    out2 = filters_to_dict(f2)
    assert out2 is not None and out2["topics"] == ["ai", "python"]

    # Endpoint accepts the categories field
    r = client.post("/api/search", json={"query": "x", "filters": {"categories": ["python"]}})
    assert r.status_code == 200
    assert r.json()["count"] == 0
