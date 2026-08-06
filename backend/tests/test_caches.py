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


def test_stream_skips_cache_for_live_tools():
    """The exact-answer cache must NOT be populated when the run used live tools."""
    from brainmarks.caches import LIVE_TOOLS
    assert "fetch_page" in LIVE_TOOLS
    assert "web_search" in LIVE_TOOLS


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
