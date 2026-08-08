import pytest
from pathlib import Path
from brainmarks.db.vector import VectorStore


@pytest.fixture
def temp_vector_store(tmp_path):
    chroma_dir = tmp_path / "chroma"
    store = VectorStore(chroma_dir=chroma_dir, embedding_model_name="all-MiniLM-L6-v2")
    return store


def test_vector_store_add_and_search(temp_vector_store):
    bookmark_id = "bm-123"
    chunks = [
        {
            "chunk_index": 0,
            "text": "FastAPI is a modern web framework for Python.",
            "start_char": 0,
            "end_char": 44,
            "title": "FastAPI Guide",
            "url": "https://fastapi.tiangolo.com"
        },
        {
            "chunk_index": 1,
            "text": "SQLite and ChromaDB power local-first vector search.",
            "start_char": 45,
            "end_char": 97,
            "title": "FastAPI Guide",
            "url": "https://fastapi.tiangolo.com"
        }
    ]

    doc_ids = temp_vector_store.add_chunks(bookmark_id=bookmark_id, chunks=chunks)
    assert len(doc_ids) == 2
    assert doc_ids[0] == "bm-123_0"

    # Search query
    results = temp_vector_store.search_chunks(query="Python web framework", n_results=2)
    assert len(results) >= 1
    assert "FastAPI" in results[0]["text"]
    assert results[0]["bookmark_id"] == "bm-123"


def test_vector_store_count_and_clear(temp_vector_store):
    """#279: count() reflects live index size; clear_all() drops it to 0."""
    assert temp_vector_store.count() == 0
    temp_vector_store.add_chunks(bookmark_id="bm-a", chunks=[{"chunk_index": 0, "text": "one", "start_char": 0, "end_char": 3, "title": "A", "url": "https://a.com"}])
    temp_vector_store.add_chunks(bookmark_id="bm-b", chunks=[{"chunk_index": 0, "text": "two", "start_char": 0, "end_char": 3, "title": "B", "url": "https://b.com"}])
    assert temp_vector_store.count() == 2
    temp_vector_store.clear_all()
    assert temp_vector_store.count() == 0


def test_vector_lazy_embedding_ready(temp_vector_store):
    """#311: local embedding model loads lazily — not ready until first embed."""
    assert temp_vector_store.embedding_ready is False
    temp_vector_store.add_chunks(bookmark_id="bm-lazy", chunks=[{"chunk_index": 0, "text": "lazy test", "start_char": 0, "end_char": 9, "title": "L", "url": "https://l.com"}])
    temp_vector_store.search_chunks(query="lazy", n_results=1)
    assert temp_vector_store.embedding_ready is True


def test_vector_store_delete(temp_vector_store):
    bookmark_id = "bm-456"
    chunks = [
        {
            "chunk_index": 0,
            "text": "Sample document content for deletion test.",
            "start_char": 0,
            "end_char": 42,
            "title": "Delete Me",
            "url": "https://example.com/delete"
        }
    ]

    temp_vector_store.add_chunks(bookmark_id=bookmark_id, chunks=chunks)
    assert len(temp_vector_store.search_chunks(query="deletion", n_results=5)) == 1

    temp_vector_store.delete_bookmark_chunks(bookmark_id)
    assert len(temp_vector_store.search_chunks(query="deletion", n_results=5)) == 0


def test_embedding_model_swap_detection():
    store = VectorStore(chroma_dir=Path("/tmp/dummy"), embedding_model_name="all-MiniLM-L6-v2")
    assert store.check_embedding_model_swap("all-MiniLM-L6-v2", "all-MiniLM-L6-v2") is False
    assert store.check_embedding_model_swap("all-MiniLM-L6-v2", None) is False
    assert store.check_embedding_model_swap("bge-small-en", "all-MiniLM-L6-v2") is True
