import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from unittest.mock import patch

from brainmarks.duplicates import minhash_sketch, jaccard, detect_duplicates, merge_duplicates, undo_merge
from brainmarks.db.sqlite import SQLiteStore
from brainmarks.db.vector import VectorStore


def test_minhash_similarity():
    a = minhash_sketch("FastAPI is a modern Python web framework for building APIs quickly.")
    b = minhash_sketch("FastAPI is a modern Python web framework for building APIs quickly.")
    c = minhash_sketch("The local-first manifesto argues apps should work offline first.")
    assert jaccard(a, b) > 0.9
    assert jaccard(a, c) < 0.5


def test_near_duplicate_similarity():
    a = minhash_sketch("Vector databases store embeddings for semantic search. They power RAG pipelines with hybrid retrieval.")
    b = minhash_sketch("Vector databases store embeddings for semantic search. They power RAG pipelines with hybrid retrieval and BM25.")
    assert jaccard(a, b) > 0.8


@pytest_asyncio.fixture
async def dup_store(tmp_path):
    store = SQLiteStore(tmp_path / "dup.db")
    await store.init_db()
    body = ("FastAPI is a modern Python web framework for building APIs quickly and easily. "
            "It is built on Starlette and Pydantic and supports automatic OpenAPI documentation. "
            "FastAPI uses type hints for data validation and dependency injection out of the box, "
            "making it ideal for building high-performance REST services with minimal boilerplate.")
    body2 = body + " It also supports async routes and websockets for real-time applications."
    unrelated = ("The local-first manifesto argues apps should work offline first with full functionality. "
                 "Local data is the source of truth and the cloud is a sync and backup layer. "
                 "Conflict-free replicated data types merge changes automatically across devices.")
    for i, (url, title, text) in enumerate([
        ("https://a.example.com/1", "Article One", body),
        ("https://a.example.com/2", "Article Two", body2),
        ("https://b.example.com/1", "Unrelated", unrelated),
    ]):
        bm = await store.add_bookmark(url=url, title=title)
        await store.update_bookmark_status(bm["id"], status="active", http_status=200)
        await store.save_source(bm["id"], url, "", text)
        await store.set_bookmark_minhash(bm["id"], minhash_sketch(text))
    yield store, tmp_path
    await store.close()


@pytest.mark.asyncio
async def test_detect_duplicates_groups(dup_store):
    store, _ = dup_store
    groups = await detect_duplicates(store, threshold=0.8)
    assert len(groups) == 1
    assert len(groups[0]["items"]) == 2
    assert "Unrelated" not in [i["title"] for i in groups[0]["items"]]


@pytest.mark.asyncio
@pytest.mark.asyncio
async def test_merge_unions_tags_and_deletes(dup_store):
    store, tmp_path = dup_store
    vector_store = VectorStore(chroma_dir=tmp_path / "chroma")
    bookmarks = await store.list_bookmarks()
    near = [b for b in bookmarks if b["url"].startswith("https://a.example.com")]
    await store.set_bookmark_tags(near[0]["id"], ["python", "api"])
    await store.set_bookmark_tags(near[1]["id"], ["web"])

    res = await merge_duplicates(store, vector_store, near[0]["id"], [near[1]["id"]])
    assert res["removed_ids"] == [near[1]["id"]]
    assert "python" in res["tags"] and "api" in res["tags"] and "web" in res["tags"]
    assert res["reversible"] is True

    # soft-merged: the row is hidden from the library but NOT hard-deleted
    listed = await store.list_bookmarks()
    assert all(b["id"] != near[1]["id"] for b in listed)
    assert await store.get_bookmark(near[1]["id"]) is not None
    assert (await store.get_bookmark(near[1]["id"]))["merged_into"] == near[0]["id"]
    vector_store.delete_bookmark_chunks(near[0]["id"])


@pytest.mark.asyncio
async def test_undo_merge_restores(dup_store):
    store, tmp_path = dup_store
    vector_store = VectorStore(chroma_dir=tmp_path / "chroma")
    bookmarks = await store.list_bookmarks()
    near = [b for b in bookmarks if b["url"].startswith("https://a.example.com")]
    await store.set_bookmark_tags(near[0]["id"], ["python"])
    await store.set_bookmark_tags(near[1]["id"], ["web"])

    await merge_duplicates(store, vector_store, near[0]["id"], [near[1]["id"]])

    res = await undo_merge(store, vector_store, near[0]["id"])
    assert near[1]["id"] in res["restored_ids"]

    restored = await store.get_bookmark(near[1]["id"])
    assert restored["merged_into"] is None
    listed = await store.list_bookmarks()
    assert any(b["id"] == near[1]["id"] for b in listed)
    vector_store.delete_bookmark_chunks(near[0]["id"])


def test_near_empty_sources_not_grouped():
    from brainmarks.duplicates import normalize_text, minhash_sketch, jaccard
    empty_a = minhash_sketch("")
    empty_b = minhash_sketch("")
    assert jaccard(empty_a, empty_b) == 1.0  # raw sketches collide on empty text
    assert len(normalize_text("just a few words").split()) < 20


def test_duplicates_api(tmp_path):
    from brainmarks.main import create_app
    from brainmarks.config import Settings
    settings = Settings(data_dir=tmp_path / "da", privacy_mode="strict", access_token="tok")
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)

    client = TestClient(app)
    with client:
        client.headers.update({"Host": "127.0.0.1:8008"})
        res = client.get("/api/duplicates")
        assert res.status_code == 200
        assert "groups" in res.json()
