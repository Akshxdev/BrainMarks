import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock

from brainmarks.retrieval.session import SessionIndex
from brainmarks.main import create_app
from brainmarks.config import Settings


def test_session_index_add_list_search_clear():
    index = SessionIndex()
    sid = index.add("notes.md", "Session document about vector databases and embeddings.")
    assert sid
    assert index.is_active
    assert len(index.list()) == 1

    results = index.search("vector embeddings", top_k=3)
    assert len(results) >= 1
    assert results[0]["title"] == "notes.md"
    assert results[0]["source_type"] == "session"

    cleared = index.clear()
    assert cleared == 1
    assert not index.is_active
    assert index.search("anything") == []


def test_session_index_multiple_docs_search():
    index = SessionIndex()
    index.add("a.md", "Python web framework tutorial.")
    index.add("b.md", "Machine learning model training notes.")
    results = index.search("python framework", top_k=1)
    assert results and "a.md" in results[0]["title"]


@pytest_asyncio.fixture
async def session_retrieval(tmp_path):
    from brainmarks.db.sqlite import SQLiteStore
    from brainmarks.db.vector import VectorStore
    from brainmarks.retrieval.hybrid import HybridRetriever
    from brainmarks.retrieval.retriever import retrieve

    sqlite_store = SQLiteStore(tmp_path / "s.db")
    await sqlite_store.init_db()
    vector_store = VectorStore(chroma_dir=tmp_path / "chroma")
    retriever = HybridRetriever(vector_store=vector_store, sqlite_store=sqlite_store)
    index = SessionIndex()
    retriever.session_index = index

    bm = await sqlite_store.add_bookmark(url="https://example.com/lib", title="Library Doc")
    await sqlite_store.update_bookmark_status(bm["id"], status="active", http_status=200)
    await sqlite_store.save_source(bm["id"], "https://example.com/lib", "", "Library content about rivers and lakes.")
    vector_store.add_chunks(bm["id"], [{"chunk_index": 0, "text": "Library content about rivers and lakes.", "start_char": 0, "end_char": 40, "title": "Library Doc", "url": "https://example.com/lib"}])

    yield retrieve, retriever, index
    await sqlite_store.close()


@pytest.mark.asyncio
async def test_retrieve_merges_session_results(session_retrieval):
    retrieve, retriever, index = session_retrieval
    index.add("session.pdf", "Session-only content about quantum tunneling experiments.")

    # Query matching the session doc: session result present alongside library
    results = await retrieve("quantum tunneling experiments", retriever=retriever, top_k=5)
    titles = [r.get("title") for r in results]
    assert any("session.pdf" in t for t in titles if t)

    # Library still works standalone
    lib_results = await retrieve("rivers and lakes", retriever=retriever, top_k=5)
    assert any("Library Doc" in r.get("title", "") for r in lib_results)


def test_session_api_lifecycle(tmp_path):
    settings = Settings(data_dir=tmp_path / "sess_data", privacy_mode="strict")
    app = create_app(settings)
    client = TestClient(app)

    with client:
        # Upload to session
        res = client.post(
            "/api/session/documents",
            files={"file": ("ephemeral.txt", b"Session-only research notes on cryptography.", "text/plain")},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "session"
        assert body["saved"] is False

        # Listed as session docs
        listed = client.get("/api/session/documents").json()
        assert listed["count"] == 1
        assert listed["persisted"] is False

        # Queryable via session search
        search = client.get("/api/session/documents/search", params={"query": "cryptography", "top_k": 3})
        assert search.status_code == 200
        assert search.json()["count"] >= 1

        # NOT in the library (persistent stores untouched)
        lib = client.get("/api/bookmarks").json()
        assert not any(b["title"] == "ephemeral.txt" for b in lib)

        # Clear (session end / GC)
        cleared = client.delete("/api/session/documents")
        assert cleared.json()["cleared_count"] == 1
        assert client.get("/api/session/documents").json()["count"] == 0
        assert client.get("/api/session/documents/search", params={"query": "cryptography"}).json()["count"] == 0
