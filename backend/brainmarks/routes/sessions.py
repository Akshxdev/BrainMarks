"""Named sessions endpoints (P2-J7): list, rename, get a session's history."""
from fastapi import APIRouter, Request
from pydantic import BaseModel


router = APIRouter(prefix="/api/sessions", tags=["sessions"])


class RenameRequest(BaseModel):
    name: str


@router.get("", response_model=dict)
async def list_sessions(request: Request):
    """GET /api/sessions — all conversations (named + auto-named), newest first."""
    store = getattr(request.app.state, "session_store", None)
    return {"sessions": store.list() if store else []}


@router.get("/{thread_id}", response_model=dict)
async def get_session(thread_id: str, request: Request):
    """GET /api/sessions/{thread_id} — a session with its full message history."""
    store = getattr(request.app.state, "session_store", None)
    if store is None:
        return {}
    return store.get(thread_id) or {}


@router.patch("/{thread_id}/name", response_model=dict)
async def rename_session(thread_id: str, payload: RenameRequest, request: Request):
    """PATCH /api/sessions/{thread_id}/name — set a user-facing session name."""
    store = getattr(request.app.state, "session_store", None)
    if store is None:
        return {"status": "ok", "renamed": False}
    renamed = store.rename(thread_id, payload.name)
    return {"status": "ok", "renamed": renamed, "name": payload.name.strip()}
