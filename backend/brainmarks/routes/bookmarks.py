from typing import Optional, List
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, HttpUrl

from brainmarks.pipeline.ingest import IngestionPipeline


router = APIRouter(prefix="/api/bookmarks", tags=["bookmarks"])


class CreateBookmarkRequest(BaseModel):
    url: str
    title: Optional[str] = None
    description: Optional[str] = None


@router.post("", response_model=dict)
async def create_bookmark(payload: CreateBookmarkRequest, request: Request):
    pipeline = getattr(request.app.state, "pipeline", None)
    if not isinstance(pipeline, IngestionPipeline):
        raise HTTPException(status_code=500, detail="Ingestion pipeline not initialized")



    try:
        bookmark = await pipeline.ingest_url(
            url=payload.url,
            title=payload.title,
            description=payload.description
        )
        return bookmark
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("", response_model=List[dict])
async def list_bookmarks(request: Request, limit: int = 100, offset: int = 0):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")

    return await sqlite_store.list_bookmarks(limit=limit, offset=offset)


@router.get("/{bookmark_id}", response_model=dict)
async def get_bookmark_detail(bookmark_id: str, request: Request):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")

    bookmark = await sqlite_store.get_bookmark(bookmark_id)
    if not bookmark:
        raise HTTPException(status_code=404, detail="Bookmark not found")

    source = await sqlite_store.get_source(bookmark_id)
    bookmark["source"] = source
    return bookmark
