from typing import List
from fastapi import APIRouter, Request, HTTPException

from brainmarks.memory.store import LocalMemory


router = APIRouter(prefix="/api/memory", tags=["memory"])


@router.get("", response_model=dict)
async def list_memories(request: Request):
    memory = getattr(request.app.state, "memory", None)
    if not isinstance(memory, LocalMemory):
        raise HTTPException(status_code=500, detail="Memory not initialized")
    memories = await memory.recent(limit=100)
    return {"count": len(memories), "memories": memories}


@router.delete("/{memory_id}", response_model=dict)
async def delete_memory(memory_id: str, request: Request):
    memory = getattr(request.app.state, "memory", None)
    if not isinstance(memory, LocalMemory):
        raise HTTPException(status_code=500, detail="Memory not initialized")
    deleted = await memory.delete(memory_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"status": "deleted", "id": memory_id}


@router.delete("", response_model=dict)
async def clear_memories(request: Request):
    memory = getattr(request.app.state, "memory", None)
    if not isinstance(memory, LocalMemory):
        raise HTTPException(status_code=500, detail="Memory not initialized")
    cleared = await memory.clear()
    return {"status": "cleared", "cleared_count": cleared}
