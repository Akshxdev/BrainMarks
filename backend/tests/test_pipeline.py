import pytest
import pytest_asyncio
import httpx
from unittest.mock import AsyncMock, MagicMock, patch

from brainmarks.pipeline.fetcher import fetch_url
from brainmarks.pipeline.extractor import extract_content
from brainmarks.pipeline.chunker import chunk_text
from brainmarks.pipeline.ingest import IngestionPipeline
from brainmarks.pipeline.tagger import Tagger
from brainmarks.db.sqlite import SQLiteStore
from brainmarks.db.vector import VectorStore
from brainmarks.config import Settings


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


# ---- #65: LLM tagging at ingestion ----


async def _tagged_pipeline(tmp_path):
    sqlite_store = SQLiteStore(tmp_path / "tag.db")
    await sqlite_store.init_db()
    vector_store = VectorStore(chroma_dir=tmp_path / "chroma")
    settings = Settings(privacy_mode="strict")
    tagger = Tagger(settings)
    pipeline = IngestionPipeline(sqlite_store=sqlite_store, vector_store=vector_store, tagger=tagger)
    return pipeline, sqlite_store


@pytest.mark.asyncio
async def test_tagger_disabled_is_noop():
    settings = Settings(tagging_enabled=False, privacy_mode="strict")
    tagger = Tagger(settings)
    with patch("brainmarks.pipeline.tagger.litellm.acompletion", new_callable=AsyncMock) as mock_acompletion:
        tags = await tagger.tag(title="t", url="u", text="content")
        assert tags == []
        mock_acompletion.assert_not_called()


def test_tagger_chain_resolution_uses_main_llm_when_no_tagger_model():
    from brainmarks.config import resolve_litellm_model
    settings = Settings(tagging_enabled=True, tagger_model=None, privacy_mode="strict")
    tagger = Tagger(settings)
    # #263: ollama provider now prefixes the model + strips /v1 from the base.
    assert tagger._model == resolve_litellm_model(settings.llm_provider, settings.llm_model)
    assert tagger._base_url == "http://localhost:11434"

    # #280: tagger ALWAYS uses the main LLM — tagger_model is ignored.
    settings_with_tagger = Settings(tagging_enabled=True, tagger_model="qwen2.5:1.5b", privacy_mode="strict")
    tagger2 = Tagger(settings_with_tagger)
    assert tagger2._model == resolve_litellm_model(settings.llm_provider, settings.llm_model)
    assert tagger2._base_url == "http://localhost:11434"


def test_tagger_model_provider_prefix():
    # Non-ollama provider requires a provider-prefixed model for litellm.
    settings = Settings(
        tagging_enabled=True,
        llm_provider="openrouter",
        llm_model="google/gemma-2-9b-it",
        privacy_mode="disabled",
    )
    tagger = Tagger(settings)
    assert tagger._model == "openrouter/google/gemma-2-9b-it"

    already_prefixed = Settings(
        tagging_enabled=True,
        llm_provider="openrouter",
        llm_model="openrouter/google/gemma-2-9b-it",
        privacy_mode="disabled",
    )
    assert Tagger(already_prefixed)._model == "openrouter/google/gemma-2-9b-it"


def test_tagger_parse_extracts_json_array():
    res = MagicMock()
    res.choices[0].message.content = '["Python", "Web Framework"]'
    assert Tagger._parse(res) == ["python", "web framework"]

    res.choices[0].message.content = 'prefix {"junk"} ["a", "b", "c"] suffix'
    assert Tagger._parse(res) == ["a", "b"]


def test_tagger_parse_limits_to_two():
    res = MagicMock()
    res.choices[0].message.content = '["one", "two", "three", "four"]'
    assert len(Tagger._parse(res)) == 2


def test_tagger_parse_filters_to_taxonomy():
    res = MagicMock()
    res.choices[0].message.content = '["python", "not-in-taxonomy", "ai"]'
    parsed = Tagger._parse(res, taxonomy=["python", "ai", "web"])
    assert parsed == ["python", "ai"]


@pytest.mark.asyncio
async def test_tagger_failure_returns_empty():
    settings = Settings(tagging_enabled=True, privacy_mode="strict")
    tagger = Tagger(settings)
    with patch("brainmarks.pipeline.tagger.litellm.acompletion", side_effect=RuntimeError("boom")):
        assert await tagger.tag(title="t", url="u", text="c", taxonomy=["python"]) == []


@pytest.mark.asyncio
async def test_tagger_no_taxonomy_returns_empty():
    settings = Settings(tagging_enabled=True, privacy_mode="strict")
    tagger = Tagger(settings)
    with patch("brainmarks.pipeline.tagger.litellm.acompletion", new_callable=AsyncMock) as mock_acompletion:
        assert await tagger.tag(title="t", url="u", text="c", taxonomy=[]) == []
        mock_acompletion.assert_not_awaited()


@pytest.mark.asyncio
async def test_ingest_with_tagger_persists_category(tmp_path):
    pipeline, sqlite_store = await _tagged_pipeline(tmp_path)
    settings = Settings(tagging_enabled=True, tagger_model="qwen2.5:1.5b", privacy_mode="strict")
    pipeline.tagger = Tagger(settings)
    await sqlite_store.set_categories(["python", "machine-learning", "ai"])

    mock_html = "<html><head><title>Tagged Page</title></head><body><p>python and machine learning content.</p></body></html>"
    mock_fetch_result = {"status": "ok", "http_status": 200, "raw_html": mock_html, "error_message": None}
    mock_acompletion = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.choices = [MagicMock()]
    mock_resp.choices[0].message.content = '["python", "machine-learning"]'
    mock_acompletion.return_value = mock_resp

    with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mock_fetch, \
         patch("brainmarks.pipeline.tagger.litellm.acompletion", mock_acompletion):
        mock_fetch.return_value = mock_fetch_result
        bm = await pipeline.ingest_url("https://example.com/tagged")

    assert bm["status"] == "active"
    assert bm["tags"] == ["python", "machine-learning"]

    stored = await sqlite_store.get_bookmark(bm["id"])
    assert stored["tags"] == ["python", "machine-learning"]

    chunks = pipeline.vector_store.search_chunks(query="python machine learning", n_results=5)
    assert chunks and chunks[0]["tags"] == "python,machine-learning"

    assert await sqlite_store.list_distinct_tags() == ["machine-learning", "python"]
    await sqlite_store.close()


@pytest.mark.asyncio
async def test_tagger_title_url_only_no_content_excerpt():
    """#280: categorization input is title+URL only — the text excerpt must NOT be sent."""
    settings = Settings(tagging_enabled=True, privacy_mode="strict")
    tagger = Tagger(settings)
    mock_acompletion = AsyncMock()
    mock_resp = MagicMock()
    mock_resp.choices = [MagicMock()]
    mock_resp.choices[0].message.content = '["python"]'
    mock_acompletion.return_value = mock_resp

    with patch("brainmarks.pipeline.tagger.litellm.acompletion", mock_acompletion):
        tags = await tagger.tag(title="PyTorch Intro", url="https://pytorch.org/intro", text="A long body of content that must NOT be sent to the LLM", taxonomy=["python", "ai"])

    assert tags == ["python"]
    _, kwargs = mock_acompletion.call_args
    user_msg = kwargs["messages"][1]["content"]
    assert "PyTorch Intro" in user_msg
    assert "https://pytorch.org/intro" in user_msg
    assert "A long body of content" not in user_msg


@pytest.mark.asyncio
async def test_tagger_skips_when_no_title_or_url():
    """#280: empty title+URL → Uncategorized, no LLM call."""
    settings = Settings(tagging_enabled=True, privacy_mode="strict")
    tagger = Tagger(settings)
    with patch("brainmarks.pipeline.tagger.litellm.acompletion", new_callable=AsyncMock) as mock_acompletion:
        assert await tagger.tag(title="", url="", text="whatever", taxonomy=["python"]) == []
        mock_acompletion.assert_not_awaited()


@pytest.mark.asyncio
async def test_ingest_tagger_failure_ingests_without_tags(tmp_path):
    pipeline, sqlite_store = await _tagged_pipeline(tmp_path)
    mock_html = "<html><head><title>Failing Tagger</title></head><body><p>content</p></body></html>"
    mock_fetch_result = {"status": "ok", "http_status": 200, "raw_html": mock_html, "error_message": None}

    with patch("brainmarks.pipeline.ingest.fetch_url", new_callable=AsyncMock) as mock_fetch, \
         patch("brainmarks.pipeline.tagger.litellm.acompletion", side_effect=RuntimeError("llm down")):
        mock_fetch.return_value = mock_fetch_result
        bm = await pipeline.ingest_url("https://example.com/failing")

    assert bm["status"] == "active"
    assert bm["tags"] == []
    await sqlite_store.close()


def test_fetch_url_fast_single_attempt():
    """#344: fetch_url_fast is a single-attempt, short-timeout reachability check."""
    from brainmarks.pipeline.fetcher import fetch_url_fast
    import asyncio
    from unittest.mock import patch, AsyncMock

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.text = "<html><body>ok</body></html>"
    mock_client = MagicMock()
    mock_client.get = AsyncMock(return_value=mock_resp)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    with patch("httpx.AsyncClient", return_value=mock_client) as mock_cls:
        result = asyncio.run(fetch_url_fast("https://example.com/ok"))
        assert result["status"] == "ok"
        # Exactly one attempt (max_retries=1) — no retries.
        assert mock_client.get.await_count == 1
