import pytest
import pytest_asyncio
import httpx
from unittest.mock import AsyncMock, patch

from brainmarks.pipeline.fetcher import fetch_url
from brainmarks.pipeline.extractor import extract_content
from brainmarks.pipeline.chunker import chunk_text
from brainmarks.pipeline.ingest import IngestionPipeline
from brainmarks.db.sqlite import SQLiteStore
from brainmarks.db.vector import VectorStore


def test_content_extractor():
    raw_html = """
    <!DOCTYPE html>
    <html>
    <head><title>Article Title</title></head>
    <body>
        <nav>Navigation links should be stripped</nav>
        <main>
            <h1>Article Title</h1>
            <p>This is the main readable content of the article.</p>
        </main>
        <footer>Footer links</footer>
    </body>
    </html>
    """
    extracted = extract_content(raw_html)
    assert extracted["title"] == "Article Title"
    assert "main readable content" in extracted["text"]
    assert extracted["is_truncated"] is False


def test_content_extractor_truncation():
    # Generate HTML with over 80,000 characters
    long_text = "A" * 90000
    raw_html = f"<html><head><title>Long</title></head><body><p>{long_text}</p></body></html>"
    extracted = extract_content(raw_html, max_chars=80000)
    assert len(extracted["text"]) == 80000
    assert extracted["is_truncated"] is True


def test_chunker_text_overlap():
    text = "Word " * 1000  # ~5000 characters
    chunks = chunk_text(text, chunk_size=1000, overlap=100)
    assert len(chunks) > 1
    assert chunks[0]["chunk_index"] == 0
    assert chunks[0]["start_char"] == 0
    # Overlap check
    assert chunks[1]["start_char"] < chunks[0]["end_char"]


@pytest.mark.asyncio
async def test_fetcher_404_dead_link():
    mock_response = httpx.Response(404, request=httpx.Request("GET", "https://example.com/dead"))
    with patch("httpx.AsyncClient.get", return_value=mock_response):
        result = await fetch_url("https://example.com/dead")
        assert result["status"] == "dead"
        assert result["http_status"] == 404


@pytest.mark.asyncio
async def test_fetcher_5xx_retries():
    mock_500 = httpx.Response(500, request=httpx.Request("GET", "https://example.com/err"))
    mock_200 = httpx.Response(200, text="<html><body>Ok</body></html>", request=httpx.Request("GET", "https://example.com/err"))

    # Fail twice with 500, succeed on 3rd attempt
    with patch("httpx.AsyncClient.get", side_effect=[mock_500, mock_500, mock_200]):
        result = await fetch_url("https://example.com/err", max_retries=3, backoff_factor=0.01)
        assert result["status"] == "ok"
        assert result["http_status"] == 200


@pytest_asyncio.fixture
async def temp_pipeline(tmp_path):
    sqlite_db = tmp_path / "test.db"
    chroma_dir = tmp_path / "chroma"

    sqlite_store = SQLiteStore(sqlite_db)
    await sqlite_store.init_db()

    vector_store = VectorStore(chroma_dir=chroma_dir)
    pipeline = IngestionPipeline(sqlite_store=sqlite_store, vector_store=vector_store)

    yield pipeline
    await sqlite_store.close()


@pytest.mark.asyncio
async def test_ingest_fixture_bookmark(temp_pipeline):
    mock_html = """
    <!DOCTYPE html>
    <html>
    <head><title>Fixture Bookmark</title></head>
    <body>
        <p>BrainMarks local-first agentic bookmark RAG ingestion test.</p>
    </body>
    </html>
    """
    mock_response = httpx.Response(200, text=mock_html, request=httpx.Request("GET", "https://example.com/fixture"))

    mock_fetch_result = {
        "status": "ok",
        "http_status": 200,
        "raw_html": mock_html,
        "error_message": None
    }

    with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = mock_fetch_result
        bookmark = await temp_pipeline.ingest_url("https://example.com/fixture")

        assert bookmark["status"] == "active"

        # Verify SQLite metadata
        bm = await temp_pipeline.sqlite_store.get_bookmark(bookmark["id"])
        assert bm["title"] == "Fixture Bookmark"

        source = await temp_pipeline.sqlite_store.get_source(bookmark["id"])
        assert "BrainMarks local-first" in source["extracted_text"]

        # Verify Vector store chunks
        vector_chunks = temp_pipeline.vector_store.search_chunks(query="bookmark RAG", n_results=5)
        assert len(vector_chunks) > 0
        assert vector_chunks[0]["bookmark_id"] == bookmark["id"]
