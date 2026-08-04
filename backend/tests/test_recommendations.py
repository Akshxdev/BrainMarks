import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from unittest.mock import patch

from brainmarks.recommendations import recommend_for
from brainmarks.db.sqlite import SQLiteStore
from brainmarks.db.vector import VectorStore


@pytest_asyncio.fixture
async def rec_store(tmp_path):
    store = SQLiteStore(tmp_path / "rec.db")
    await store.init_db()
    vector_store = VectorStore(chroma_dir=tmp_path / "chroma")

    texts = {
        "python": "Python is a dynamic programming language used for web development, data science and automation. It has a large standard library and a vibrant ecosystem of packages like NumPy and requests.",
        "ml": "Machine learning trains models on data to make predictions. Python is the dominant language for ML with libraries like scikit-learn and PyTorch.",
        "cooking": "Cooking pasta requires boiling water, adding salt, and simmering the sauce. A simple tomato sauce takes twenty minutes to prepare.",
    }
    for key, text in texts.items():
        url = f"https://example.com/{key}"
        bm = await store.add_bookmark(url=url, title=key)
        await store.update_bookmark_status(bm["id"], status="active", http_status=200)
        await store.save_source(bm["id"], url, "", text)
        vector_store.add_chunks(bm["id"], [{"chunk_index": 0, "text": text, "start_char": 0, "end_char": len(text), "title": key, "url": url, "tags": ["t-" + key], "folder_path": "root"}])
    yield store, vector_store
    await store.close()


@pytest.mark.asyncio
async def test_recommendations_proximity_and_self_exclusion(rec_store):
    store, vector_store = rec_store
    python = await store.get_bookmark_by_url("https://example.com/python")
    recs = await recommend_for(store, vector_store, python["id"], limit=5)
    ids = [r["bookmark_id"] for r in recs]
    assert python["id"] not in ids
    # python and ml are related; cooking is not
    ml = await store.get_bookmark_by_url("https://example.com/ml")
    assert any(r["bookmark_id"] == ml["id"] for r in recs[:3])


@pytest.mark.asyncio
async def test_recommendations_exclude_dead(rec_store):
    store, vector_store = rec_store
    python = await store.get_bookmark_by_url("https://example.com/python")
    ml = await store.get_bookmark_by_url("https://example.com/ml")
    await store.update_bookmark_status(ml["id"], status="dead", http_status=404)

    recs = await recommend_for(store, vector_store, python["id"], limit=5)
    assert all(r["bookmark_id"] != ml["id"] for r in recs)


@pytest.mark.asyncio
async def test_recommendations_respect_filters(rec_store):
    store, vector_store = rec_store
    python = await store.get_bookmark_by_url("https://example.com/python")
    recs = await recommend_for(store, vector_store, python["id"], limit=5, filters={"topics": ["t-ml"]})
    ml = await store.get_bookmark_by_url("https://example.com/ml")
    assert all(r["bookmark_id"] == ml["id"] for r in recs)


def test_recommendations_route(tmp_path):
    from brainmarks.main import create_app
    from brainmarks.config import Settings
    settings = Settings(data_dir=tmp_path / "ra", privacy_mode="strict", access_token="tok")
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    client = TestClient(app)
    with client:
        client.headers.update({"Host": "127.0.0.1:8008"})
        res = client.post("/api/bookmarks", json={"url": "https://example.com/ra1", "title": "RA One"})
        assert res.status_code == 200
        bm_id = res.json()["id"]
        recs = client.get(f"/api/bookmarks/{bm_id}/recommendations")
        assert recs.status_code == 200
        assert "recommendations" in recs.json()
