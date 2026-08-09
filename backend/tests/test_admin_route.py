import pytest
import asyncio
import re
import json
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock, MagicMock
from brainmarks.main import create_app
from brainmarks.config import Settings


@pytest.fixture
def temp_app(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "data",
        privacy_mode="strict",
        llm_provider="ollama",
        llm_base_url="http://localhost:11434/v1"
    )
    return create_app(settings)


def test_index_stats_reports_honest_counts(temp_app):
    """#279: index-stats returns status breakdown + live Chroma vector count."""
    client = TestClient(temp_app)
    res = client.get("/api/admin/index-stats")
    assert res.status_code == 200
    data = res.json()
    for k in ("total", "active", "dead", "failed", "pending", "indexed", "vectors"):
        assert k in data, f"missing {k} in {data}"
    assert data["indexed"] == 0, "empty index should report 0 indexed bookmarks"
    assert data["vectors"] == 0


def test_get_admin_config(temp_app):
    client = TestClient(temp_app)

    res = client.get("/api/admin/config")
    assert res.status_code == 200
    data = res.json()
    assert data["llm_provider"] == "ollama"
    assert data["llm_base_url"] == "http://localhost:11434/v1"
    assert data["privacy_mode"] == "strict"
    assert data["tagging_enabled"] is False
    # #334: extras-availability flags for install-command UX
    for key in ("langfuse_installed", "mem0_installed", "cognee_installed"):
        assert key in data, f"missing {key} in {data}"


def test_mcp_auth_token_masked_and_preserved(temp_app):
    from brainmarks.config import McpServerConfig
    temp_app.state.settings.mcp_servers = [
        McpServerConfig(name="ext", url="https://mcp.example.com/mcp", auth_token="sekrit")
    ]
    client = TestClient(temp_app)

    # Masked in the dump
    res = client.get("/api/admin/config")
    data = res.json()
    assert data["mcp_servers"][0]["auth_token"] == "******"

    # Re-saving with the masked value preserves the real token
    put = client.put("/api/admin/config", json={"mcp_servers": [
        {"name": "ext", "url": "https://mcp.example.com/mcp", "auth_token": "******", "enabled": True}
    ]})
    assert put.status_code == 200
    assert temp_app.state.settings.mcp_servers[0].auth_token == "sekrit"


def test_langfuse_secret_key_masked_and_preserved(temp_app):
    """#278: Langfuse secret key is masked in GET config; re-saving masked keeps it."""
    temp_app.state.settings.langfuse_host = "https://cloud.langfuse.com"
    temp_app.state.settings.langfuse_public_key = "pk-test"
    temp_app.state.settings.langfuse_secret_key = "sk-sekrit"
    client = TestClient(temp_app)

    res = client.get("/api/admin/config")
    data = res.json()
    assert data["langfuse_host"] == "https://cloud.langfuse.com"
    assert data["langfuse_public_key"] == "pk-test"
    assert data["langfuse_secret_key"] == "******"

    put = client.put("/api/admin/config", json={
        "langfuse_host": "https://cloud.langfuse.com",
        "langfuse_public_key": "pk-test",
        "langfuse_secret_key": "******",
    })
    assert put.status_code == 200
    assert temp_app.state.settings.langfuse_secret_key == "sk-sekrit"


def test_langfuse_null_clears_host_and_public(temp_app):
    """#278: sending null for langfuse host/public clears them (UI can un-set config)."""
    temp_app.state.settings.langfuse_host = "https://cloud.langfuse.com"
    temp_app.state.settings.langfuse_public_key = "pk-test"
    temp_app.state.settings.langfuse_secret_key = "sk-sekrit"
    client = TestClient(temp_app)

    put = client.put("/api/admin/config", json={"langfuse_host": None, "langfuse_public_key": None})
    assert put.status_code == 200
    data = put.json()
    assert data["langfuse_host"] is None
    assert data["langfuse_public_key"] is None
    # Secret untouched (blank/mask = keep current)
    assert temp_app.state.settings.langfuse_secret_key == "sk-sekrit"


def test_put_admin_config_success(temp_app):
    client = TestClient(temp_app)

    put_res = client.put("/api/admin/config", json={
        "llm_model": "qwen2.5:7b",
        "tagging_enabled": True
    })
    assert put_res.status_code == 200
    data = put_res.json()
    assert data["llm_model"] == "qwen2.5:7b"
    assert data["tagging_enabled"] is True

    get_res = client.get("/api/admin/config")
    assert get_res.json()["llm_model"] == "qwen2.5:7b"


def test_put_admin_config_cloud_strict_rejected(temp_app):
    client = TestClient(temp_app)

    res = client.put("/api/admin/config", json={
        "llm_provider": "openai",
        "privacy_mode": "strict"
    })
    assert res.status_code == 400
    assert "PRIVACY_MODE=strict blocks non-localhost LLM provider" in res.json()["detail"]


def test_put_admin_config_unknown_provider_rejected(temp_app):
    client = TestClient(temp_app)

    res = client.put("/api/admin/config", json={
        "llm_provider": "invalid-provider-name"
    })
    assert res.status_code == 400
    assert "Unknown provider" in res.json()["detail"]


def test_post_admin_reindex_with_seeded_data(temp_app):
    client = TestClient(temp_app)

    with client:
        # 1. Seed active bookmark and source text in SQLite
        sqlite_store = temp_app.state.sqlite_store
        bm = client.post("/api/bookmarks", json={
            "url": "https://example.com/reindex-test",
            "title": "Reindex Test Article",
            "source_type": "bookmark"
        }).json()

        bm_id = bm["id"]

        # Manually save source text in SQLite
        import asyncio
        asyncio.run(sqlite_store.save_source(
            bookmark_id=bm_id,
            url="https://example.com/reindex-test",
            raw_html="<html><body><h1>Reindex Test Article</h1><p>Quantum computing architecture and superconductors.</p></body></html>",
            extracted_text="Quantum computing architecture and superconductors.",
            is_truncated=False
        ))
        asyncio.run(sqlite_store.update_bookmark_status(
            bookmark_id=bm_id,
            status="active",
            http_status=200,
            title="Reindex Test Article"
        ))

        # 2. Call admin reindex route (exercises real chunking & vector store rebuild)
        res = client.post("/api/admin/reindex")
        assert res.status_code == 200
        # #340: response is NDJSON (clear → progress… → done)
        lines = [l for l in res.text.splitlines() if l.strip()]
        events = [json.loads(l) for l in lines]
        assert events[0]["type"] == "clear"
        assert events[0]["vectors"] == 0
        assert events[-1]["type"] == "done"
        assert events[-1]["reindexed_count"] == 1

        # 3. Assert search endpoint retrieves the reindexed vector
        search_res = client.post("/api/search", json={"query": "superconductors", "top_k": 5})
        assert search_res.status_code == 200
        results = search_res.json()["results"]
        assert len(results) > 0
        assert results[0]["url"] == "https://example.com/reindex-test"


def test_reindex_retags_untagged_sources(temp_app):
    client = TestClient(temp_app)
    sqlite_store = temp_app.state.sqlite_store

    with client:
        # Seed an active source that was ingested without tags.
        bm = asyncio.run(sqlite_store.add_bookmark(url="https://example.com/retag", title="Retag Doc"))
        asyncio.run(sqlite_store.update_bookmark_status(bm["id"], status="active", http_status=200))
        asyncio.run(sqlite_store.save_source(
            bookmark_id=bm["id"],
            url="https://example.com/retag",
            raw_html="",
            extracted_text="Content about python and machine learning.",
        ))

        # Mock the tagger so the reindex path deterministically assigns tags.
        mock_tagger = MagicMock()
        mock_tagger.tag = AsyncMock(return_value=["python", "ml"])
        temp_app.state.pipeline.tagger = mock_tagger

        res = client.post("/api/admin/reindex")
        assert res.status_code == 200
        # #340: NDJSON stream — parse the trailing 'done' event.
        events = [json.loads(l) for l in res.text.splitlines() if l.strip()]
        assert events[-1]["type"] == "done"
        assert events[-1]["reindexed_count"] == 1

        tags = client.get("/api/bookmarks/tags").json()
        assert "python" in tags
        assert "ml" in tags

        # Chunk metadata carries the tags (searchable/filterable).
        mock_tagger.tag.assert_awaited_once()


def test_model_status_remote_provider(temp_app):
    """Non-ollama providers report kind=remote without introspecting."""
    temp_app.state.settings.llm_provider = "custom"
    client = TestClient(temp_app)
    res = client.get("/api/admin/model-status")
    assert res.status_code == 200
    data = res.json()
    assert data["kind"] == "remote"
    assert data["ready"] is None


def test_reindex_covers_all_bookmarks_including_failed(temp_app):
    """#344: reindex visits ALL bookmarks (failed/pending get a re-fetch attempt)."""
    sqlite_store = temp_app.state.sqlite_store

    # Seed an active bookmark (with text) + a failed bookmark (no text yet).
    with TestClient(temp_app) as client:
        bm_active = asyncio.run(sqlite_store.add_bookmark(url="https://example.com/reindex-active", title="Active Doc"))
        asyncio.run(sqlite_store.save_source(
            bookmark_id=bm_active["id"], url="https://example.com/reindex-active",
            raw_html="", extracted_text="Active content about machine learning.",
        ))
        asyncio.run(sqlite_store.update_bookmark_status(bm_active["id"], status="active", http_status=200))

        bm_failed = asyncio.run(sqlite_store.add_bookmark(url="https://example.com/reindex-failed", title="Failed Doc"))
        asyncio.run(sqlite_store.update_bookmark_status(bm_failed["id"], status="failed", http_status=0))

        # Mock fetch_url_fast so the failed bookmark is now reachable -> recovered.
        from unittest.mock import patch, AsyncMock
        mock_fetch = AsyncMock(return_value={
            "status": "ok", "http_status": 200,
            "raw_html": "<html><body><h1>Recovered</h1><p>Now reachable content.</p></body></html>",
            "error_message": None,
        })

        with patch("brainmarks.routes.admin.fetch_url_fast", mock_fetch):
            res = client.post("/api/admin/reindex")
            assert res.status_code == 200
            events = [json.loads(l) for l in res.text.splitlines() if l.strip()]
            done = events[-1]
            assert done["type"] == "done"
            # Both the active and the recovered failed bookmark are indexed.
            assert done["reindexed_count"] >= 2, done
            assert done["total"] == 2, done

        # The failed bookmark should now be active with extracted text.
        recovered = asyncio.run(sqlite_store.get_bookmark(bm_failed["id"]))
        assert recovered["status"] == "active"
        src = asyncio.run(sqlite_store.get_source(bm_failed["id"]))
        assert src and src["extracted_text"]


@pytest.mark.asyncio
async def test_model_status_ollama_ready_and_missing():
    """Ollama provider reports ready=true when the model is downloaded and
    ready=false with installed list when it is not (#260)."""
    from brainmarks.routes.admin import model_status
    from unittest.mock import patch, AsyncMock, MagicMock

    class FakeResp:
        def __init__(self, models):
            self.status_code = 200
            self._models = models
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        def json(self):
            return {"models": [{"name": m} for m in self._models]}

    # ready case
    app = MagicMock()
    settings = MagicMock()
    settings.llm_provider = "ollama"
    settings.llm_base_url = "http://localhost:11434/v1"
    settings.llm_model = "qwen2.5:0.5b"
    app.state.settings = settings

    def _mock_client(resp):
        client = MagicMock()
        client.get = AsyncMock(return_value=resp)
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        return client

    with patch("httpx.AsyncClient", return_value=_mock_client(FakeResp(["qwen2.5:0.5b"]))):
        req = MagicMock()
        req.app = app
        res = await model_status(req)
        assert res["ready"] is True
        assert "qwen2.5:0.5b" in res["installed_models"]

    # missing case
    with patch("httpx.AsyncClient", return_value=_mock_client(FakeResp(["qwen2.5:0.5b"]))):
        settings.llm_model = "llama3.2:1b"
        req = MagicMock()
        req.app = app
        res = await model_status(req)
        assert res["ready"] is False
        assert "not downloaded" in res["message"]


@pytest.mark.asyncio
async def test_pull_ollama_model_streams_progress():
    """#305: POST /api/admin/models/pull streams Ollama's NDJSON progress back."""
    from brainmarks.routes.admin import pull_ollama_model

    pull_lines = [
        b'{"status":"pulling manifest"}\n',
        b'{"status":"pulling", "total": 100, "completed": 50}\n',
        b'{"status":"success"}\n',
    ]

    class FakeStreamResp:
        status_code = 200
        def __init__(self, lines):
            self._lines = lines
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        def aiter_lines(self):
            async def gen():
                for l in self._lines:
                    yield l.decode()
            return gen()

    class FakeStreamClient:
        def __init__(self, resp):
            self._resp = resp
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        def stream(self, *a, **kw):
            return self._resp

    app = MagicMock()
    settings = MagicMock()
    settings.llm_base_url = "http://localhost:11434/v1"
    app.state.settings = settings

    with patch("httpx.AsyncClient", return_value=FakeStreamClient(FakeStreamResp(pull_lines))):
        req = MagicMock()
        req.app = app
        resp = await pull_ollama_model(req, model="gemma:2b")
        # collect the streaming body
        import json as _json
        body = ""
        async for chunk in resp.body_iterator:
            body += chunk.decode() if isinstance(chunk, bytes) else str(chunk)
        # NDJSON: each yielded item ends with a newline; body_iterator may batch them
        parsed = []
        for line in body.split("\n"):
            line = line.strip()
            if line:
                parsed.append(_json.loads(line))
    assert parsed[0]["status"] == "pulling manifest"
    assert parsed[1]["percent"] == 50
    assert parsed[2]["status"] == "success"


@pytest.mark.asyncio
async def test_delete_ollama_model():
    """#310: POST /api/admin/models/delete proxies to Ollama's DELETE /api/delete."""
    from brainmarks.routes.admin import delete_ollama_model

    class FakeResp:
        status_code = 200
        async def json(self):
            return {}

    class FakeClient:
        def __init__(self, resp):
            self._resp = resp
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        async def request(self, *a, **kw):
            return self._resp

    app = MagicMock()
    settings = MagicMock()
    settings.llm_base_url = "http://localhost:11434/v1"
    app.state.settings = settings

    with patch("httpx.AsyncClient", return_value=FakeClient(FakeResp())):
        req = MagicMock()
        req.app = app
        res = await delete_ollama_model(req, model="gemma:2b")
        assert res["status"] == "ok"
        assert res["model"] == "gemma:2b"


def test_clear_index_clears_vectors_keeps_bookmarks(temp_app):
    """#350: POST /api/admin/index/clear drops vectors only; bookmarks stay."""
    client = TestClient(temp_app)
    with client:
        # Seed + index a bookmark so the index has content.
        bm = client.post("/api/bookmarks", json={"url": "https://example.com/clear-test", "title": "Clear Test", "source_type": "bookmark"}).json()
        import asyncio
        asyncio.run(temp_app.state.sqlite_store.save_source(
            bookmark_id=bm["id"], url="https://example.com/clear-test",
            raw_html="", extracted_text="Some clearable content to index.",
        ))
        asyncio.run(temp_app.state.sqlite_store.update_bookmark_status(bm["id"], status="active", http_status=200))
        # Reindex so vectors exist.
        res = client.post("/api/admin/reindex")
        assert res.status_code == 200
        vs = temp_app.state.vector_store
        assert vs.count() > 0, "index should have vectors before clear"
        assert vs.indexed_bookmark_count() == 1, "one distinct bookmark should be indexed"

        # Clear index.
        clear = client.post("/api/admin/index/clear")
        assert clear.status_code == 200
        assert vs.count() == 0
        assert vs.indexed_bookmark_count() == 0, "clear must drop the indexed-bookmark count too"

        # Bookmark still in library.
        bms = client.get("/api/bookmarks?limit=10").json()
        urls = [b["url"] for b in bms]
        assert "https://example.com/clear-test" in urls
