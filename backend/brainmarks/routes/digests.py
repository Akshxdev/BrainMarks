import asyncio
from fastapi import APIRouter, Request, HTTPException

from brainmarks.digests import generate_digest, recent_topics
from brainmarks.db.sqlite import SQLiteStore

router = APIRouter(prefix="/api/digests", tags=["digests"])


@router.post("/generate", response_model=dict)
async def generate(request: Request):
    """Start a digest generation in the background; poll GET /api/digests/status."""
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    settings = getattr(request.app.state, "settings", None)
    retriever = getattr(request.app.state, "retriever", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")

    progress = getattr(request.app.state, "digest_progress", None)
    if progress and progress.get("status") == "running":
        raise HTTPException(status_code=409, detail="A digest is already generating.")

    topics = await recent_topics(sqlite_store, getattr(settings, "digest_topics", None) or [])
    if progress is None:
        progress = {"status": "idle"}
        request.app.state.digest_progress = progress

    asyncio.create_task(
        generate_digest(sqlite_store, topics, settings=settings, retriever=retriever, progress=progress)
    )
    return {"status": "started", "total_topics": len(topics)}


@router.get("/status", response_model=dict)
async def digest_status(request: Request):
    progress = getattr(request.app.state, "digest_progress", None) or {"status": "idle"}
    return progress


@router.get("", response_model=dict)
async def list_digests(request: Request):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")
    digests = await sqlite_store.list_digests(limit=20)
    return {"count": len(digests), "digests": digests}


@router.get("/{digest_id}", response_model=dict)
async def get_digest(digest_id: str, request: Request):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")
    conn = await sqlite_store.get_connection()
    async with conn.execute("SELECT id, title, body, created_at FROM digests WHERE id = ?", (digest_id,)) as cursor:
        row = await cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Digest not found")
    return dict(row)
