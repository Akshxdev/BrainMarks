import asyncio
from typing import Optional, List
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel

from brainmarks.pipeline.ingest import IngestionPipeline
from brainmarks.recommendations import recommend_for
from brainmarks.archives import create_archive, remove_archive, has_archive


router = APIRouter(prefix="/api/bookmarks", tags=["bookmarks"])


class CreateBookmarkRequest(BaseModel):
    url: str
    title: Optional[str] = None
    description: Optional[str] = None
    folder_path: Optional[str] = None
    source_type: Optional[str] = "bookmark"


class BatchBookmarkRequest(BaseModel):
    items: List[CreateBookmarkRequest]


class DeleteBookmarkByUrlRequest(BaseModel):
    url: str


class UpdateFolderPathRequest(BaseModel):
    url: str
    folder_path: str


class SetCategoryRequest(BaseModel):
    category: str = ""  # empty/Uncategorized clears the primary category


@router.post("", response_model=dict)
async def create_bookmark(payload: CreateBookmarkRequest, request: Request):
    pipeline = getattr(request.app.state, "pipeline", None)
    if not isinstance(pipeline, IngestionPipeline):
        raise HTTPException(status_code=500, detail="Ingestion pipeline not initialized")

    try:
        bookmark = await pipeline.ingest_url(
            url=payload.url,
            title=payload.title,
            description=payload.description,
            folder_path=payload.folder_path,
            source_type=payload.source_type
        )
        return bookmark
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/batch", response_model=dict)
async def batch_create_bookmarks(payload: BatchBookmarkRequest, request: Request):
    pipeline = getattr(request.app.state, "pipeline", None)
    if not isinstance(pipeline, IngestionPipeline):
        raise HTTPException(status_code=500, detail="Ingestion pipeline not initialized")

    results = []
    errors = []
    already = []

    existing = await pipeline.sqlite_store.get_bookmarks_by_urls([item.url for item in payload.items])
    index_populated = pipeline.vector_store.count() > 0

    for item in payload.items:
        existing_bm = existing.get(item.url)
        if existing_bm is not None and existing_bm.get("status") == "active" and index_populated:
            already.append(existing_bm)
            continue
        try:
            bm = await pipeline.ingest_url(
                url=item.url,
                title=item.title,
                description=item.description,
                folder_path=item.folder_path
            )
            results.append(bm)
        except Exception as e:
            errors.append({"url": item.url, "error": str(e)})

    return {
        "imported_count": len(results),
        "already_exists_count": len(already),
        "error_count": len(errors),
        "bookmarks": results,
        "already_exists": already,
        "errors": errors
    }


@router.patch("/folder-path", response_model=dict)
async def update_bookmark_folder_path(payload: UpdateFolderPathRequest, request: Request):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")

    updated = await sqlite_store.update_folder_path(url=payload.url, folder_path=payload.folder_path)
    return {
        "status": "updated" if updated else "not_found",
        "url": payload.url,
        "folder_path": payload.folder_path
    }


@router.get("", response_model=List[dict])
async def list_bookmarks(request: Request, limit: int = 100, offset: int = 0):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")

    return await sqlite_store.list_bookmarks(limit=limit, offset=offset)


@router.delete("/by-url", response_model=dict)
async def delete_bookmark_by_url(payload: DeleteBookmarkByUrlRequest, request: Request):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    vector_store = getattr(request.app.state, "vector_store", None)

    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")

    bm = await sqlite_store.get_bookmark_by_url(payload.url)
    if not bm:
        return {"status": "not_found", "url": payload.url}

    bm_id = bm["id"]
    if vector_store:
        vector_store.delete_bookmark_chunks(bm_id)

    deleted = await sqlite_store.delete_bookmark_by_url(payload.url)
    return {"status": "deleted" if deleted else "failed", "id": bm_id, "url": payload.url}


@router.get("/tags", response_model=List[str])
async def list_tags(request: Request):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")
    return await sqlite_store.list_distinct_tags()


@router.post("/{bookmark_id}/category", response_model=dict)
async def set_bookmark_category(bookmark_id: str, payload: SetCategoryRequest, request: Request):
    """POST /api/bookmarks/{id}/category — manually re-assign a source's category.

    Empty/Uncategorized moves the source to the 'Uncategorized' bucket (clears its
    primary category). Other tags are preserved as secondary categories."""
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    vector_store = getattr(request.app.state, "vector_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")

    bm = await sqlite_store.get_bookmark(bookmark_id)
    if not bm:
        raise HTTPException(status_code=404, detail="Bookmark not found")

    category = (payload.category or "").strip()
    if category:
        # Set primary; keep secondaries that aren't the new category.
        existing = [t for t in (bm.get("tags") or []) if t != category]
        tags = ([category] + existing)[:2]
    else:
        # Move to Uncategorized: keep secondaries but drop the primary slot.
        tags = (bm.get("tags") or [])[1:2]
    await sqlite_store.set_bookmark_tags(bookmark_id, tags)
    if vector_store is not None:
        vector_store.update_bookmark_chunk_tags(bookmark_id, tags)
    return {"status": "ok", "bookmark_id": bookmark_id, "category": category, "tags": tags}


@router.post("/{bookmark_id}/retry", response_model=dict)
async def retry_bookmark(bookmark_id: str, request: Request):
    """Re-fetch and re-ingest a dead/failed bookmark; recovers it if the URL is reachable again."""
    pipeline = getattr(request.app.state, "pipeline", None)
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not pipeline or not sqlite_store:
        raise HTTPException(status_code=500, detail="Pipeline/store not initialized")

    bm = await sqlite_store.get_bookmark(bookmark_id)
    if not bm:
        raise HTTPException(status_code=404, detail="Bookmark not found")

    fresh = await pipeline.ingest_url(
        url=bm["url"],
        title=bm.get("title"),
        description=bm.get("description"),
        folder_path=bm.get("folder_path"),
        source_type=bm.get("source_type") or "bookmark",
    )
    return fresh


@router.get("/{bookmark_id}/recommendations", response_model=dict)
async def get_recommendations(
    bookmark_id: str,
    request: Request,
    limit: int = 5,
    topics: str = "",
    folder_path: str = "",
    source_type: str = "",
):
    """Embedding-proximity recommendations for a bookmark (P2-F3)."""
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    vector_store = getattr(request.app.state, "vector_store", None)
    if not sqlite_store or not vector_store:
        raise HTTPException(status_code=500, detail="Store not initialized")

    filters: dict = {}
    if topics:
        filters["topics"] = [t.strip() for t in topics.split(",") if t.strip()]
    if folder_path:
        filters["folder_path"] = folder_path
    if source_type:
        filters["source_type"] = source_type

    recs = await recommend_for(sqlite_store, vector_store, bookmark_id, limit=limit, filters=filters or None)
    return {"bookmark_id": bookmark_id, "count": len(recs), "recommendations": recs}


@router.post("/{bookmark_id}/archive", response_model=dict)
async def archive_bookmark(bookmark_id: str, request: Request):
    """Archive a bookmark's full page locally (P2-H1, opt-in)."""
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    settings = getattr(request.app.state, "settings", None)
    if not sqlite_store or not settings:
        raise HTTPException(status_code=500, detail="Store/settings not initialized")
    bm = await sqlite_store.get_bookmark(bookmark_id)
    if not bm:
        raise HTTPException(status_code=404, detail="Bookmark not found")
    path = await create_archive(settings.data_dir, bm["url"], bookmark_id)
    if not path:
        raise HTTPException(status_code=502, detail="Could not fetch the page for archiving")
    await sqlite_store.set_bookmark_archived(bookmark_id)
    return {"status": "archived", "bookmark_id": bookmark_id, "path": path}


@router.delete("/{bookmark_id}/archive", response_model=dict)
async def remove_bookmark_archive(bookmark_id: str, request: Request):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    settings = getattr(request.app.state, "settings", None)
    if not sqlite_store or not settings:
        raise HTTPException(status_code=500, detail="Store/settings not initialized")
    removed = remove_archive(settings.data_dir, bookmark_id)
    await sqlite_store.set_bookmark_archived(bookmark_id, archived_at="")
    return {"status": "removed" if removed else "not_found", "bookmark_id": bookmark_id}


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


@router.delete("/{bookmark_id}", response_model=dict)
async def delete_bookmark(bookmark_id: str, request: Request):
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    vector_store = getattr(request.app.state, "vector_store", None)

    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")

    if vector_store:
        vector_store.delete_bookmark_chunks(bookmark_id)

    deleted = await sqlite_store.delete_bookmark(bookmark_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Bookmark not found")

    return {"status": "deleted", "id": bookmark_id}
