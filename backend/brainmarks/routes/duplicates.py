from typing import List, Optional
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel

from brainmarks.duplicates import detect_duplicates, merge_duplicates, undo_merge

router = APIRouter(prefix="/api/duplicates", tags=["duplicates"])


@router.get("", response_model=dict)
async def list_duplicates(request: Request, threshold: float = 0.8):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")
    groups = await detect_duplicates(sqlite_store, threshold=threshold)

    # Recently-merged (reversible) groups so the UI can offer Undo.
    merged = await sqlite_store.list_all_merged()
    return {"count": len(groups), "groups": groups, "merged": merged}


class MergeRequest(BaseModel):
    keep_id: str
    remove_ids: List[str]


@router.post("/merge", response_model=dict)
async def merge(request: Request, payload: MergeRequest):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    vector_store = getattr(request.app.state, "vector_store", None)
    if not sqlite_store or not vector_store:
        raise HTTPException(status_code=500, detail="Store not initialized")
    try:
        return await merge_duplicates(sqlite_store, vector_store, payload.keep_id, payload.remove_ids)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


class UndoRequest(BaseModel):
    keep_id: str


@router.post("/undo", response_model=dict)
async def undo(request: Request, payload: UndoRequest):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    vector_store = getattr(request.app.state, "vector_store", None)
    if not sqlite_store or not vector_store:
        raise HTTPException(status_code=500, detail="Store not initialized")
    return await undo_merge(sqlite_store, vector_store, payload.keep_id)
