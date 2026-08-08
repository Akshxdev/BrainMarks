"""P2-J1 — Run traces: session-scoped store, metrics capture, Langfuse opt-in."""
import pytest
from unittest.mock import patch, MagicMock

from brainmarks.traces import TraceStore, RunTrace, LangfuseExporter, estimate_cost


def test_trace_records_run_events():
    s = TraceStore()
    t = s.begin("t1", "what topics")
    t.plan = ["search_bookmarks", "synthesize"]
    t.reasoning.append("needs topics -> calling search_bookmarks")
    t.tool_start("search_bookmarks")
    t.tool_end("search_bookmarks")
    t.tokens_in = 100
    t.tokens_out = 250
    t.finish()

    d = t.to_dict()
    assert d["run_id"]
    assert d["thread_id"] == "t1"
    assert d["query"] == "what topics"
    assert d["plan"] == ["search_bookmarks", "synthesize"]
    assert len(d["tools"]) == 1
    assert d["tools"][0]["name"] == "search_bookmarks"
    assert d["tools"][0]["latency_ms"] >= 0
    assert d["outcome"] == "ok"
    assert d["cost_usd"] > 0
    assert d["latency_ms"] >= 0


def test_same_thread_keeps_every_turn():
    """Multi-turn conversation: each message is its own trace, no overwrite (#181)."""
    s = TraceStore()
    first = s.begin("thread-1", "first question")
    second = s.begin("thread-1", "second question")
    traces = s.list()
    assert len(traces) == 2
    assert {t["query"] for t in traces} == {"first question", "second question"}
    assert {t["run_id"] for t in traces} == {first.run_id, second.run_id}
    assert all(t["thread_id"] == "thread-1" for t in traces)
    first_fetched = s.get(first.run_id)
    second_fetched = s.get(second.run_id)
    assert first_fetched is not None and first_fetched.query == "first question"
    assert second_fetched is not None and second_fetched.query == "second question"


def test_trace_keeps_answer_text():
    """The final assistant message text is captured on the trace (#188 dropdown)."""
    s = TraceStore()
    t = s.begin("t3", "q")
    t.answer = "**Local-first** keeps data on the device."
    t.finish()
    d = t.to_dict()
    assert d["answer"] == "**Local-first** keeps data on the device."
    assert t.answer  # non-empty by default is not required, but present when set


def test_trace_error_outcome():
    s = TraceStore()
    t = s.begin("t2", "q")
    t.finish(outcome="error", error="boom")
    d = t.to_dict()
    assert d["outcome"] == "error"
    assert d["error"] == "boom"


def test_session_end_clears_all():
    s = TraceStore()
    s.begin("a", "q1")
    s.begin("b", "q2")
    assert len(s.list()) == 2
    cleared = s.end_session()
    assert cleared == 2
    assert len(s.list()) == 0


def test_langfuse_export_degrades_gracefully():
    exporter = LangfuseExporter()  # no config -> disabled
    assert exporter.enabled is False
    s = TraceStore()
    t = s.begin("x", "q")
    t.finish()
    exporter.export(t)  # no-op, no crash

    # Configured but client init fails -> gracefully disabled, no crash
    exporter2 = LangfuseExporter(host="http://localhost:3000", public_key="pk", secret_key="sk")
    with patch("brainmarks.traces.Langfuse", side_effect=Exception("no langfuse installed")):
        exporter2.export(t)
    assert exporter2.enabled is False


def test_langfuse_export_posts_on_success():
    s = TraceStore()
    t = s.begin("lf1", "q")
    t.plan = ["search_bookmarks"]
    t.tool_start("search_bookmarks")
    t.tool_end("search_bookmarks")
    t.tokens_in = 50
    t.tokens_out = 100
    t.finish()

    mock_trace = MagicMock()
    mock_lf = MagicMock()
    mock_lf.trace.return_value = mock_trace
    exporter = LangfuseExporter(host="http://localhost:3000", public_key="pk", secret_key="sk")
    with patch("brainmarks.traces.Langfuse", return_value=mock_lf):
        exporter.export(t)
    mock_lf.trace.assert_called_once()
    mock_lf.flush.assert_called_once()


def test_estimate_cost():
    assert estimate_cost(1000, 0) == pytest.approx(0.0005)
    assert estimate_cost(0, 1000) == pytest.approx(0.0015)
    assert estimate_cost(0, 0) == 0.0


def test_estimate_cost_local_is_zero():
    """#327: local providers (ollama / localhost) report zero cost."""
    assert estimate_cost(1000, 1000, provider="ollama", base_url="http://localhost:11434") == 0.0
    assert estimate_cost(5000, 2000, provider="ollama", base_url="http://localhost:11434/v1") == 0.0
    assert estimate_cost(1000, 1000, provider="custom", base_url="http://127.0.0.1:8008") == 0.0
    # Cloud still charged
    assert estimate_cost(1000, 1000, provider="openai", base_url="https://api.openai.com") > 0.0
    assert estimate_cost(1000, 1000, provider="custom", base_url="https://opencode.ai/zen/go/v1") > 0.0
