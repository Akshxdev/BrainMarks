import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock

from brainmarks.db.sqlite import SQLiteStore
from brainmarks.db.vector import VectorStore
from brainmarks.retrieval.bm25 import BM25Index
from brainmarks.retrieval.hybrid import HybridRetriever
from brainmarks.retrieval.retriever import retrieve
from brainmarks.main import create_app
from brainmarks.config import Settings


def test_bm25_index():
    chunks = [
        {"id": "doc1_0", "bookmark_id": "doc1", "chunk_index": 0, "text": "Python Fastapi local web service", "title": "Doc 1", "url": "http://1.com"},
        {"id": "doc2_0", "bookmark_id": "doc2", "chunk_index": 0, "text": "SQLite ChromaDB vector database search", "title": "Doc 2", "url": "http://2.com"},
        {"id": "doc3_0", "bookmark_id": "doc3", "chunk_index": 0, "text": "Fastapi REST API endpoints routing", "title": "Doc 3", "url": "http://3.com"},
    ]

    index = BM25Index()
    index.index_chunks(chunks)

    results = index.search(query="Fastapi Python", top_k=2)
    assert len(results) == 2
    assert results[0]["id"] == "doc1_0"


@pytest_asyncio.fixture
async def temp_retrieval_setup(tmp_path):
    db_file = tmp_path / "retrieval.db"
    chroma_dir = tmp_path / "chroma"

    sqlite_store = SQLiteStore(db_file)
    await sqlite_store.init_db()

    vector_store = VectorStore(chroma_dir=chroma_dir)
    retriever = HybridRetriever(vector_store=vector_store, sqlite_store=sqlite_store)

    # Ingest fixture bookmarks
    bm1 = await sqlite_store.add_bookmark(url="https://example.com/fastapi", title="FastAPI Framework")
    await sqlite_store.update_bookmark_status(bm1["id"], status="active", http_status=200)
    await sqlite_store.save_source(
        bookmark_id=bm1["id"],
        url="https://example.com/fastapi",
        raw_html="<html>...</html>",
        extracted_text="FastAPI is a high performance Python web framework for building APIs."
    )
    vector_store.add_chunks(bm1["id"], [
        {"chunk_index": 0, "text": "FastAPI is a high performance Python web framework for building APIs.", "start_char": 0, "end_char": 70, "title": "FastAPI Framework", "url": "https://example.com/fastapi"},
        {"chunk_index": 1, "text": "FastAPI routing uses Pydantic for data validation and parsing.", "start_char": 71, "end_char": 133, "title": "FastAPI Framework", "url": "https://example.com/fastapi"}
    ])

    bm2 = await sqlite_store.add_bookmark(url="https://example.com/chroma", title="ChromaDB Vectors")
    await sqlite_store.update_bookmark_status(bm2["id"], status="active", http_status=200)
    await sqlite_store.save_source(
        bookmark_id=bm2["id"],
        url="https://example.com/chroma",
        raw_html="<html>...</html>",
        extracted_text="ChromaDB provides local vector search for AI agents and RAG pipelines."
    )
    vector_store.add_chunks(bm2["id"], [
        {"chunk_index": 0, "text": "ChromaDB provides local vector search for AI agents and RAG pipelines.", "start_char": 0, "end_char": 71, "title": "ChromaDB Vectors", "url": "https://example.com/chroma"}
    ])

    yield retriever, sqlite_store, vector_store
    await sqlite_store.close()


@pytest.mark.asyncio
async def test_hybrid_retrieval_deduping(temp_retrieval_setup):
    retriever, sqlite_store, vector_store = temp_retrieval_setup

    # Test deduplication by parent (each resulting bookmark_id must be unique)
    results = await retrieve(
        query="FastAPI framework data validation",
        retriever=retriever,
        top_k=10,
        dedupe_by_parent=True
    )
    bookmark_ids = [r["bookmark_id"] for r in results]
    assert len(bookmark_ids) == len(set(bookmark_ids))

    # Test without deduplication (allows multiple chunks from bm1)
    no_dedupe_results = await retrieve(
        query="FastAPI framework data validation",
        retriever=retriever,
        top_k=10,
        dedupe_by_parent=False
    )
    assert len(no_dedupe_results) > len(results)


@pytest.mark.asyncio
async def test_hybrid_retrieval_metadata_filters(temp_retrieval_setup):
    retriever, sqlite_store, vector_store = temp_retrieval_setup

    # Filter by url
    results = await retrieve(
        query="framework vector search",
        retriever=retriever,
        top_k=10,
        filters={"url": "https://example.com/chroma"}
    )
    assert len(results) == 1
    assert results[0]["url"] == "https://example.com/chroma"


def test_search_api_route(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "search_data",
        privacy_mode="strict"
    )
    app = create_app(settings)
    client = TestClient(app)

    mock_fetch_result = {
        "status": "ok",
        "http_status": 200,
        "raw_html": "<html><head><title>Search API Test</title></head><body><p>Testing search endpoint query functionality.</p></body></html>",
        "error_message": None
    }

    with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = mock_fetch_result

        with client:
            # Ingest via API
            post_res = client.post("/api/bookmarks", json={"url": "https://example.com/search-test", "title": "Search API Test"})
            assert post_res.status_code == 200
            assert post_res.json()["status"] == "active"

            # Execute search API
            search_res = client.post("/api/search", json={
                "query": "search test endpoint",
                "top_k": 5,
                "dedupe_by_parent": True
            })
            assert search_res.status_code == 200
            data = search_res.json()
            assert "results" in data
            assert len(data["results"]) >= 1


@pytest.mark.asyncio
async def test_llamaindex_hybrid_retriever_components(temp_retrieval_setup):
    from llama_index.core import VectorStoreIndex
    from llama_index.vector_stores.chroma import ChromaVectorStore

    retriever, sqlite_store, vector_store = temp_retrieval_setup

    assert isinstance(retriever.vector_index, VectorStoreIndex)
    assert isinstance(retriever.chroma_vector_store, ChromaVectorStore)

    nodes = await retriever._build_bm25_nodes()
    assert len(nodes) > 0
    assert any(n.metadata.get("bookmark_id") for n in nodes)

    results = await retriever.search(query="FastAPI Python", top_k=5)
    assert len(results) > 0
    assert "score" in results[0]
    assert results[0]["score"] > 0

