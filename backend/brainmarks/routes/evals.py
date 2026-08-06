"""Evaluation endpoints (P2-J3): run evals from the UI + view persisted results."""
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from typing import Optional

from brainmarks.evals import run_eval


router = APIRouter(prefix="/api/evals", tags=["evals"])


class EvalRunRequest(BaseModel):
    golden: Optional[list] = None


@router.post("/run", response_model=dict)
async def run_evals(request: Request, body: Optional[EvalRunRequest] = None):
    """POST /api/evals/run — run the eval harness (golden set + toggled metrics/judge).

    Results are persisted (quality over time — NOT session-scoped)."""
    settings = getattr(request.app.state, "settings", None)
    retriever = getattr(request.app.state, "retriever", None)
    eval_store = getattr(request.app.state, "eval_store", None)
    if not settings or not retriever:
        raise HTTPException(status_code=500, detail="Retriever/settings not initialized")

    result = await run_eval(settings, retriever, golden=(body.golden if body else None))
    if eval_store is not None:
        eval_store.add(result)
    return result


@router.get("", response_model=dict)
async def list_evals(request: Request):
    """GET /api/evals — eval result history."""
    eval_store = getattr(request.app.state, "eval_store", None)
    if eval_store is None:
        return {"results": []}
    return {"results": eval_store.list()}


@router.delete("", response_model=dict)
async def clear_evals(request: Request):
    """DELETE /api/evals — clear eval result history."""
    eval_store = getattr(request.app.state, "eval_store", None)
    cleared = eval_store.clear() if eval_store is not None else 0
    return {"status": "ok", "cleared": cleared}
