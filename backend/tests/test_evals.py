"""P2-J3 — Evaluation: golden-set harness + toggles + judge + persistence."""
import pytest
from unittest.mock import patch, AsyncMock, MagicMock

from brainmarks.evals import (
    EvalStore,
    GoldenSet,
    DEFAULT_GOLDEN_SET,
    run_golden_set,
    run_eval,
    _source_match,
    _citation_present,
)


def test_source_match():
    assert _source_match(["https://www.pinecone.io/learn/vector-database/"], ["pinecone.io/learn/vector-database"])
    assert not _source_match(["https://example.com"], ["pinecone.io"])


def test_citation_present():
    assert _citation_present("See [Pinecone](https://www.pinecone.io/learn/vector-database/)")
    assert _citation_present("More at https://example.com")
    assert not _citation_present("No links here")


def test_evals_store_persists(tmp_path):
    store = EvalStore(tmp_path / "eval.json")
    store.add({"harness": "golden-set", "passed": 2, "total": 3})
    store2 = EvalStore(tmp_path / "eval.json")  # reload from disk
    assert len(store2.list()) == 1
    assert store2.clear() == 1
    assert store2.list() == []


def test_golden_set_load(tmp_path):
    gs = GoldenSet(tmp_path / "missing.json")
    assert gs.load() == []


@pytest.mark.asyncio
async def test_run_golden_set_with_mocked_retriever():
    from brainmarks.config import Settings
    settings = Settings(privacy_mode="disabled", llm_provider="ollama")

    retriever = MagicMock()

    async def fake_retrieve(query, retriever=None, top_k=5, dedupe_by_parent=True):
        return [{"url": "https://www.pinecone.io/learn/vector-database/", "title": "Vector DB"}]

    async def fake_run_agent(query, settings=None, retriever=None):
        return {"answer": "A vector database indexes embeddings for similarity search. [Pinecone](https://www.pinecone.io/learn/vector-database/)"}

    with patch("brainmarks.retrieval.retriever.retrieve", side_effect=fake_retrieve), \
         patch("brainmarks.agent.graph.run_agent", side_effect=fake_run_agent):
        result = await run_golden_set(settings, retriever, golden=DEFAULT_GOLDEN_SET)

    assert result["harness"] == "golden-set"
    assert result["total"] == 3
    assert result["passed"] >= 1  # at least the vector-db case matches
    assert "cases" in result


@pytest.mark.asyncio
async def test_run_eval_toggles_and_judge(tmp_path):
    from brainmarks.config import Settings
    settings = Settings(privacy_mode="disabled", llm_provider="ollama", eval_llm_judge=False)

    retriever = MagicMock()
    async def fake_retrieve(query, retriever=None, top_k=5, dedupe_by_parent=True):
        return [{"url": "https://www.pinecone.io/learn/vector-database/", "title": "Vector DB"}]
    async def fake_run_agent(query, settings=None, retriever=None):
        return {"answer": "A vector database indexes embeddings. [Pinecone](https://www.pinecone.io/learn/vector-database/)"}

    with patch("brainmarks.retrieval.retriever.retrieve", side_effect=fake_retrieve), \
         patch("brainmarks.agent.graph.run_agent", side_effect=fake_run_agent):
        result = await run_eval(settings, retriever, golden=DEFAULT_GOLDEN_SET)

    assert "deepeval" in result
    assert result["deepeval"]["available"] is False  # deepeval not installed
    assert result["judge_enabled"] is False
    assert result.get("judge_avg") is None
