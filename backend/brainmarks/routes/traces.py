"""Run traces endpoints (P2-J1): session-scoped trace listing + session-end clear.

Trace data is session-scoped by spec — no retention cap, no per-run clear.
Langfuse export is opt-in config; this route only surfaces local session traces.
"""
from fastapi import APIRouter, Request


router = APIRouter(prefix="/api/traces", tags=["traces"])


@router.get("", response_model=dict)
async def list_traces(request: Request):
    """GET /api/traces — all session-scoped run traces (thread, query, outcome, metrics)."""
    trace_store = getattr(request.app.state, "trace_store", None)
    if trace_store is None:
        return {"traces": []}
    return {"traces": trace_store.list()}


@router.get("/{thread_id}", response_model=dict)
async def get_trace(thread_id: str, request: Request):
    """GET /api/traces/{thread_id} — a single run trace (for the Dashboard expandable view)."""
    trace_store = getattr(request.app.state, "trace_store", None)
    if trace_store is None:
        return {}
    trace = trace_store.get(thread_id)
    return trace.to_dict() if trace else {}


@router.delete("", response_model=dict)
async def end_session(request: Request):
    """DELETE /api/traces — session end: clear all session-scoped traces (spec J1)."""
    trace_store = getattr(request.app.state, "trace_store", None)
    cleared = trace_store.end_session() if trace_store is not None else 0
    return {"status": "ok", "cleared": cleared}
