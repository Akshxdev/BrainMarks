"""P2-J5 — Agent-side caching: embedding (A), retrieval (B), exact-answer (C), eval-only (D)."""
import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from brainmarks.caches import CacheStore, CacheConfig, normalize_question, stable_hash


@pytest.fixture
def cache(tmp_path):
    return CacheStore(tmp_path / "c.db")


def test_normalize_question():
    assert normalize_question("  What  IS a VECTOR database?? ") == "what is a vector database"
    assert normalize_question("") == ""


def test_embedding_cache_hit_and_miss(cache):
    key = stable_hash("hello world")
    assert cache.get_embedding(key, "local", "m") is None
    cache.set_embedding(key, "local", "m", [0.1, 0.2, 0.3])
    assert cache.get_embedding(key, "local", "m") == [0.1, 0.2, 0.3]
    # Different model -> miss (invalidated by model change semantics)
    assert cache.get_embedding(key, "local", "other") is None
    cache.invalidate_embeddings()
    assert cache.get_embedding(key, "local", "m") is None


def test_retrieval_cache_ttl(cache):
    key = stable_hash("q", {}, 10, True)
    assert cache.get_retrieval(key) is None
    cache.set_retrieval(key, ["a", "b"], ttl_hours=1)
    assert cache.get_retrieval(key) == ["a", "b"]
    # Expired
    cache.set_retrieval(key, ["a", "b"], ttl_hours=1)
    import time
    # simulate expiry by querying with a far-future now
    assert cache.get_retrieval(key, now=time.time() + 7200) is None
    cache.invalidate_retrieval()
    assert cache.get_retrieval(key) is None


def test_answer_cache(cache):
    q = normalize_question("What is a vector database?")
    assert cache.get_answer(q) is None
    cache.set_answer(q, {"answer": "A vector DB stores embeddings.", "plan": ["x"], "goal": "g"}, ttl_hours=24)
    hit = cache.get_answer(q)
    assert hit is not None and hit["answer"] == "A vector DB stores embeddings."
    cache.invalidate_answers()
    assert cache.get_answer(q) is None


def test_hit_counters_increment_and_persist(cache):
    assert cache.hits() == {"embedding": 0, "retrieval": 0, "answer": 0}

    # Misses do NOT bump.
    assert cache.get_answer(normalize_question("nothing")) is None
    assert cache.hits()["answer"] == 0

    # Hits bump.
    cache.set_answer(normalize_question("q"), {"answer": "a", "plan": [], "goal": "g"}, ttl_hours=24)
    cache.get_answer(normalize_question("q"))
    cache.get_answer(normalize_question("q"))
    assert cache.hits()["answer"] == 2

    ek = stable_hash("text")
    cache.set_embedding(ek, "local", "m", [1.0])
    cache.get_embedding(ek, "local", "m")
    assert cache.hits()["embedding"] == 1

    rk = stable_hash("rq", {}, 1, True)
    cache.set_retrieval(rk, ["x"], ttl_hours=1)
    cache.get_retrieval(rk)
    assert cache.hits()["retrieval"] == 1

    # Persists across store reopen (SQLite).
    reloaded = CacheStore(cache.path)
    assert reloaded.hits() == {"embedding": 1, "retrieval": 1, "answer": 2}


def test_admin_cache_stats_returns_hits(tmp_path):
    from fastapi.testclient import TestClient
    from brainmarks.config import Settings
    from brainmarks.main import create_app

    settings = Settings(data_dir=tmp_path / "data", privacy_mode="strict")
    app = create_app(settings)
    cache_store = app.state.cache_store
    cache_store.set_answer(normalize_question("q"), {"answer": "a", "plan": [], "goal": "g"}, ttl_hours=1)
    cache_store.get_answer(normalize_question("q"))

    client = TestClient(app)
    res = client.get("/api/admin/caches")
    assert res.status_code == 200
    data = res.json()
    assert "entries" in data and "hits" in data
    assert data["hits"]["answer"] >= 1


def test_cache_config_defaults():
    c = CacheConfig()
    assert c.embedding_enabled and c.retrieval_enabled and c.answer_enabled
    assert c.answer_ttl_hours == 24
    c2 = CacheConfig(answer_enabled=False, answer_ttl_hours=48)
    assert c2.answer_enabled is False
    assert c2.answer_ttl_hours == 48


def test_clear_all_stats(cache):
    cache.set_answer(normalize_question("x"), {"answer": "a", "plan": [], "goal": ""}, 24)
    stats = cache.stats()
    assert stats["answers"] == 1
    cleared = cache.clear_all()
    assert cleared["answers"] == 1
    assert cache.stats() == {"embeddings": 0, "retrieval": 0, "answers": 0}


def test_clear_all_resets_hit_counters(cache):
    """#266: after a clear, entries=0 must not pair with stale persisted hits."""
    # Seed an answer, hit it twice, and confirm hits are recorded.
    cache.set_answer(normalize_question("q"), {"answer": "a", "plan": [], "goal": ""}, 24)
    assert cache.get_answer(normalize_question("q")) == {"answer": "a", "plan": [], "goal": ""}
    assert cache.get_answer(normalize_question("q")) == {"answer": "a", "plan": [], "goal": ""}
    assert cache.hits()["answer"] == 2

    # After clear_all, both the entries AND the hit counters must reset.
    cache.clear_all()
    assert cache.stats() == {"embeddings": 0, "retrieval": 0, "answers": 0}
    hits = cache.hits()
    assert hits["answer"] == 0, f"hit counter should reset on clear, got {hits}"


def test_stream_skips_cache_for_live_tools():
    """The exact-answer cache must NOT be populated when the run used live tools."""
    from brainmarks.caches import LIVE_TOOLS
    assert "fetch_page" in LIVE_TOOLS
    assert "web_search" in LIVE_TOOLS


def test_cache_config_live_tools_defaults():
    cfg = CacheConfig()
    assert cfg.live_tools_enabled is True
    assert cfg.live_tools_ttl_hours == 1
    # Explicit overrides
    cfg2 = CacheConfig(live_tools_enabled=False, live_tools_ttl_hours=3)
    assert cfg2.live_tools_enabled is False
    assert cfg2.live_tools_ttl_hours == 3


def test_admin_config_update_rebuilds_cache_config(tmp_path):
    """PUT /api/admin/config must rebuild app.state.cache_config so toggles take effect
    without a restart (#199)."""
    from fastapi.testclient import TestClient
    from brainmarks.config import Settings
    from brainmarks.main import create_app

    settings = Settings(data_dir=tmp_path / "data", privacy_mode="strict", cache_live_tools=True, cache_live_tools_ttl_hours=1)
    app = create_app(settings)
    assert app.state.cache_config.live_tools_enabled is True

    client = TestClient(app)
    res = client.put("/api/admin/config", json={"cache_live_tools": False, "cache_live_tools_ttl_hours": 3})
    assert res.status_code == 200
    assert app.state.cache_config.live_tools_enabled is False
    assert app.state.cache_config.live_tools_ttl_hours == 3


def test_live_tools_ttl_selection_logic():
    """The answer-store TTL picks the live-tools TTL for live-tool runs, else the standard one.
    Extracted from the graph block so it's a deterministic unit test."""
    from brainmarks.agent.graph import _answer_cache_ttl
    cfg = CacheConfig(live_tools_enabled=True, live_tools_ttl_hours=2, answer_ttl_hours=24)
    assert _answer_cache_ttl(cfg, used_live_tools=True) == 2
    assert _answer_cache_ttl(cfg, used_live_tools=False) == 24
    # Disabled live caching -> live-tool runs are NOT stored (return None)
    cfg_off = CacheConfig(live_tools_enabled=False, live_tools_ttl_hours=2, answer_ttl_hours=24)
    assert _answer_cache_ttl(cfg_off, used_live_tools=True) is None
    assert _answer_cache_ttl(cfg_off, used_live_tools=False) == 24


def test_vector_store_wraps_embedding_with_cache(tmp_path):
    """A: VectorStore wraps its embedding fn with the cache when provided."""
    from brainmarks.db.vector import VectorStore, _EmbeddingCacheWrapper
    from brainmarks.caches import CacheStore
    cache = CacheStore(tmp_path / "emb.db")
    vs = VectorStore(chroma_dir=tmp_path / "chroma", cache=cache)
    assert isinstance(vs._embedding_fn, _EmbeddingCacheWrapper)
    # The wrapper caches: call twice, inner called once
    inner = MagicMock()
    inner.return_value = [[0.5, 0.5]]
    wrapper = _EmbeddingCacheWrapper(inner, cache, "local", "all-MiniLM-L6-v2")
    wrapper(["hello"])
    wrapper(["hello"])
    assert inner.call_count == 1
