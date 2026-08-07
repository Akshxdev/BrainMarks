"""Guardrails endpoints (P2-D3): approval-activity stats for the Dashboard."""
from fastapi import APIRouter, Request


router = APIRouter(prefix="/api/guardrails", tags=["guardrails"])


@router.get("/stats", response_model=dict)
async def guardrail_stats(request: Request):
    """GET /api/guardrails/stats — persisted approval activity (interrupts, approved, denied, last activity)."""
    store = getattr(request.app.state, "guardrail_store", None)
    if store is None:
        return {"interrupts": 0, "approved": 0, "denied": 0, "last_activity": None}
    return store.stats()
