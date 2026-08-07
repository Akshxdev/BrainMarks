from typing import List
from fastapi import APIRouter, Request, HTTPException


router = APIRouter(prefix="/api/memory", tags=["memory"])


def _get_memory(request: Request):
    memory = getattr(request.app.state, "memory", None)
    if memory is None or not hasattr(memory, "recent"):
        raise HTTPException(status_code=500, detail="Memory not initialized")
    return memory


@router.get("", response_model=dict)
async def list_memories(request: Request):
    memory = _get_memory(request)
    memories = await memory.recent(limit=100)
    return {"count": len(memories), "memories": memories}


@router.delete("/{memory_id}", response_model=dict)
async def delete_memory(memory_id: str, request: Request):
    memory = _get_memory(request)
    deleted = await memory.delete(memory_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"status": "deleted", "id": memory_id}


@router.delete("", response_model=dict)
async def clear_memories(request: Request):
    memory = _get_memory(request)
    cleared = await memory.clear()
    return {"status": "cleared", "cleared_count": cleared}
