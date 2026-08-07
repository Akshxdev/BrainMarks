"""P2-D3 — Guardrail stats: persisted approval-activity counters + endpoint."""
from fastapi.testclient import TestClient
from brainmarks.config import Settings
from brainmarks.main import create_app
from brainmarks.guardrails import GuardrailStore


def test_guardrail_store_counters(tmp_path):
    store = GuardrailStore(tmp_path / "g.db")
    assert store.stats() == {"interrupts": 0, "approved": 0, "denied": 0, "last_activity": None}

    store.record_interrupt()
    store.record_interrupt()
    store.record_decision("allow")
    store.record_decision("deny")

    stats = store.stats()
    assert stats["interrupts"] == 2
    assert stats["approved"] == 1
    assert stats["denied"] == 1
    assert stats["last_activity"] is not None

    # Persists across reopen.
    reloaded = GuardrailStore(tmp_path / "g.db")
    assert reloaded.stats()["interrupts"] == 2


def test_guardrail_stats_route(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", privacy_mode="strict")
    app = create_app(settings)
    store = app.state.guardrail_store
    store.record_interrupt()
    store.record_decision("allow")

    client = TestClient(app)
    res = client.get("/api/guardrails/stats")
    assert res.status_code == 200
    data = res.json()
    assert data["interrupts"] == 1
    assert data["approved"] == 1
    assert data["denied"] == 0


def test_approve_records_decision(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", privacy_mode="strict")
    app = create_app(settings)
    client = TestClient(app)

    # Register a fake mutating tool so /api/approve resolves it.
    from unittest.mock import AsyncMock
    from langchain_core.tools import StructuredTool

    async def _fake(**kwargs):
        return "done"
    fake = StructuredTool.from_function(coroutine=_fake, name="delete_source", description="t")
    app.state.tool_registry["delete_source"] = fake

    client.post("/api/approve", json={"tool": "delete_source", "args": {}, "decision": "allow"})
    client.post("/api/approve", json={"tool": "delete_source", "args": {}, "decision": "deny"})

    stats = app.state.guardrail_store.stats()
    assert stats["approved"] == 1
    assert stats["denied"] == 1
