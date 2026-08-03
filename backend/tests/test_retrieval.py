import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock, MagicMock

from brainmarks.db.sqlite import SQLiteStore
from brainmarks.db.vector import VectorStore
from brainmarks.retrieval.hybrid import HybridRetriever
from brainmarks.retrieval.retriever import retrieve
from brainmarks.main import create_app
from brainmarks.config import Settings


@pytest_asyncio.fixture
async def temp_retrieval_setup(tmp_path):
    db_file = tmp_path / "retrieval.db"
    chroma_dir = tmp_path / "chroma"

    sqlite_store = SQLiteStore(db_file)
    await sqlite_store.init_db()

    vector_store = VectorStore(chroma_dir=chroma_dir)
    retriever = HybridRetriever(vector_store=vector_store, sqlite_store=sqlite_store)

    # Ingest fixture bookmarks
    bm1 = await sqlite_store.add_bookmark(url="https://example.com/fastapi", title="FastAPI Framework", folder_path="Python/Web")
    await sqlite_store.update_bookmark_status(bm1["id"], status="active", http_status=200)
    await sqlite_store.set_bookmark_tags(bm1["id"], ["python", "web"])
    await sqlite_store.save_source(
        bookmark_id=bm1["id"],
        url="https://example.com/fastapi",
        raw_html="<html>...</html>",
        extracted_text="FastAPI is a high performance Python web framework for building APIs."
    )
    vector_store.add_chunks(bm1["id"], [
        {"chunk_index": 0, "text": "FastAPI is a high performance Python web framework for building APIs.", "start_char": 0, "end_char": 70, "title": "FastAPI Framework", "url": "https://example.com/fastapi", "tags": ["python", "web"], "folder_path": "Python/Web", "source_type": "bookmark"},
        {"chunk_index": 1, "text": "FastAPI routing uses Pydantic for data validation and parsing.", "start_char": 71, "end_char": 133, "title": "FastAPI Framework", "url": "https://example.com/fastapi", "tags": ["python", "web"], "folder_path": "Python/Web", "source_type": "bookmark"}
    ])

    bm2 = await sqlite_store.add_bookmark(url="https://example.com/chroma", title="ChromaDB Vectors", source_type="webpage")
    await sqlite_store.update_bookmark_status(bm2["id"], status="active", http_status=200)
    await sqlite_store.set_bookmark_tags(bm2["id"], ["ai", "vector"])
    await sqlite_store.save_source(
        bookmark_id=bm2["id"],
        url="https://example.com/chroma",
        raw_html="<html>...</html>",
        extracted_text="ChromaDB provides local vector search for AI agents and RAG pipelines."
    )
    vector_store.add_chunks(bm2["id"], [
        {"chunk_index": 0, "text": "ChromaDB provides local vector search for AI agents and RAG pipelines.", "start_char": 0, "end_char": 71, "title": "ChromaDB Vectors", "url": "https://example.com/chroma", "tags": ["ai", "vector"], "folder_path": None, "source_type": "webpage"}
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


@pytest.mark.asyncio
async def test_search_tag_any_match_filter(temp_retrieval_setup):
    retriever, sqlite_store, vector_store = temp_retrieval_setup
    bm1 = await sqlite_store.get_bookmark_by_url("https://example.com/fastapi")

    results = await retrieve(
        query="framework vector search",
        retriever=retriever,
        top_k=10,
        filters={"topics": ["python"]}
    )
    assert results and all(r["bookmark_id"] == bm1["id"] for r in results)

    # any-match: "vector" only matches bm2
    results2 = await retrieve(
        query="framework vector search",
        retriever=retriever,
        top_k=10,
        filters={"topics": ["vector"]}
    )
    assert results2 and results2[0]["title"] == "ChromaDB Vectors"


@pytest.mark.asyncio
async def test_search_folder_and_source_type_filters(temp_retrieval_setup):
    retriever, sqlite_store, vector_store = temp_retrieval_setup

    folder_results = await retrieve(
        query="framework vector search",
        retriever=retriever,
        top_k=10,
        filters={"folder_path": "Python/Web"}
    )
    assert folder_results and all(r["title"] == "FastAPI Framework" for r in folder_results)

    source_results = await retrieve(
        query="framework vector search",
        retriever=retriever,
        top_k=10,
        filters={"source_type": "webpage"}
    )
    assert source_results and all(r["title"] == "ChromaDB Vectors" for r in source_results)


def test_search_api_filters_and_tags_route(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "search_data",
        privacy_mode="strict"
    )
    mock_tagger = MagicMock()
    mock_tagger.tag = AsyncMock(return_value=["python", "web"])
    with patch("brainmarks.main.Tagger", return_value=mock_tagger):
        app = create_app(settings)
    client = TestClient(app)

    mock_fetch_result = {
        "status": "ok",
        "http_status": 200,
        "raw_html": "<html><head><title>Filtered API Test</title></head><body><p>Tagged python content.</p></body></html>",
        "error_message": None
    }

    with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = mock_fetch_result

        with client:
            post_res = client.post("/api/bookmarks", json={"url": "https://example.com/filter-test", "title": "Filter API Test"})
            assert post_res.status_code == 200

            # Tags endpoint returns distinct ingested tags
            tags_res = client.get("/api/bookmarks/tags")
            assert tags_res.status_code == 200
            assert isinstance(tags_res.json(), list)

            # Search with structured filters (topics)
            search_res = client.post("/api/search", json={
                "query": "tagged python content",
                "top_k": 5,
                "filters": {"topics": ["python"]}
            })
            assert search_res.status_code == 200
            data = search_res.json()
            assert "results" in data
            assert len(data["results"]) >= 1

            # Filtering is metadata-driven, not query-text: an empty-match topic returns nothing
            empty_res = client.post("/api/search", json={
                "query": "tagged python content",
                "top_k": 5,
                "filters": {"topics": ["nonexistent-tag"]}
            })
            assert empty_res.status_code == 200
            assert empty_res.json()["count"] == 0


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

