"""Category taxonomy routes (v5): one curated category per source across all source types.

Default OFF — when tagging is disabled these endpoints still respond (so the Admin UI
can show the toggle), but expose an empty taxonomy and no category UI.
"""
from typing import List
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel


router = APIRouter(prefix="/api/categories", tags=["categories"])

SAMPLE_LIMIT = 25
SAMPLE_PREFIX_CHARS = 600


class SetTaxonomyRequest(BaseModel):
    categories: List[str]


class RenameRequest(BaseModel):
    name: str


class MergeRequest(BaseModel):
    source: str
    target: str


@router.get("", response_model=dict)
async def list_categories(request: Request):
    """GET /api/categories — taxonomy with per-category source counts + uncategorized count."""
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")
    settings = getattr(request.app.state, "settings", None)
    taxonomy = await sqlite_store.list_categories()
    counts = await sqlite_store.category_counts()
    return {
        "enabled": bool(settings and settings.tagging_enabled),
        "categories": [
            {"name": name, "count": counts["counts"].get(name, 0)}
            for name in taxonomy
        ],
        "uncategorized": counts["uncategorized"],
    }


@router.post("/suggest", response_model=dict)
async def suggest_taxonomy(request: Request):
    """POST /api/categories/suggest — LLM proposes a starter taxonomy from a corpus sample.

    Returns the proposal only; nothing is persisted until the user saves it (PUT /api/categories).
    """
    settings = getattr(request.app.state, "settings", None)
    if not settings or not settings.tagging_enabled:
        raise HTTPException(status_code=400, detail="Categories are disabled — enable them in Admin first")
    pipeline = getattr(request.app.state, "pipeline", None)
    tagger = getattr(pipeline, "tagger", None) if pipeline else None
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if tagger is None or not sqlite_store or not hasattr(tagger, "suggest_taxonomy"):
        raise HTTPException(status_code=500, detail="Tagger/store not initialized")

    samples = await _corpus_samples(sqlite_store, SAMPLE_LIMIT, SAMPLE_PREFIX_CHARS)
    proposed = await tagger.suggest_taxonomy(samples)
    if not proposed:
        raise HTTPException(status_code=502, detail="Taxonomy suggestion failed — no categories returned")
    return {"suggested": proposed}


@router.put("", response_model=dict)
async def set_taxonomy(body: SetTaxonomyRequest, request: Request):
    """PUT /api/categories — replace the taxonomy (user-curated). Existing sources are NOT
    re-assigned here; the UI offers POST /api/categories/retag afterwards."""
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")
    names = [c.strip() for c in body.categories if c and str(c).strip()]
    await sqlite_store.set_categories(names)
    return {"status": "ok", "categories": names}


@router.patch("/{name}", response_model=dict)
async def rename_category(name: str, body: RenameRequest, request: Request):
    """PATCH /api/categories/{name} — rename a category (sources follow)."""
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")
    new_name = (body.name or "").strip()
    if not new_name:
        raise HTTPException(status_code=400, detail="New name cannot be empty")
    existing = await sqlite_store.list_categories()
    if new_name != name and new_name in existing:
        raise HTTPException(status_code=400, detail=f"Category '{new_name}' already exists — use merge instead")
    await sqlite_store.rename_category(name, new_name)
    return {"status": "ok", "old": name, "new": new_name}


@router.post("/merge", response_model=dict)
async def merge_category(body: MergeRequest, request: Request):
    """POST /api/categories/merge — merge `source` into `target`; source disappears."""
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")
    await sqlite_store.merge_category(body.source, body.target)
    return {"status": "ok", "source": body.source, "target": body.target}


@router.delete("/{name}", response_model=dict)
async def delete_category(name: str, request: Request):
    """DELETE /api/categories/{name} — remove from taxonomy; its sources move to 'Uncategorized'."""
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    vector_store = getattr(request.app.state, "vector_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")

    moved = await _clear_category_from_sources(sqlite_store, vector_store, name)
    await sqlite_store.delete_category(name)
    return {"status": "ok", "deleted": name, "moved_to_uncategorized": moved}


@router.post("/retag", response_model=dict)
async def retag_existing(request: Request):
    """POST /api/categories/retag — background re-tag of ALL active sources against the
    current taxonomy (updates sqlite tags + chunk metadata). Responds immediately; poll
    GET /api/categories/status for progress."""
    settings = getattr(request.app.state, "settings", None)
    if not settings or not settings.tagging_enabled:
        raise HTTPException(status_code=400, detail="Categories are disabled — enable them in Admin first")
    progress = getattr(request.app.state, "category_retag_progress", None)
    if progress is None:
        raise HTTPException(status_code=500, detail="Re-tag task state not initialized")
    if progress.get("status") == "running":
        raise HTTPException(status_code=409, detail="Re-tag already running")

    progress.update({"status": "running", "total": 0, "current": 0, "moved": 0, "error": None})
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    vector_store = getattr(request.app.state, "vector_store", None)
    pipeline = getattr(request.app.state, "pipeline", None)
    tagger = getattr(pipeline, "tagger", None) if pipeline else None

    if not sqlite_store or tagger is None or not hasattr(tagger, "tag"):
        progress.update({"status": "error", "error": "Tagger/store not initialized"})
        raise HTTPException(status_code=500, detail="Tagger/store not initialized")

    import asyncio

    async def _run():
        try:
            taxonomy = await sqlite_store.list_categories()
            bookmarks = await sqlite_store.list_bookmarks(limit=10000)
            targets = [b for b in bookmarks if b.get("status") in ("active", "completed")]
            progress["total"] = len(targets)
            moved = 0
            for idx, bm in enumerate(targets, start=1):
                progress["current"] = idx
                source = await sqlite_store.get_source(bm["id"])
                if not source or not source.get("extracted_text"):
                    continue
                tags = await tagger.tag(
                    title=bm.get("title") or "",
                    url=bm.get("url") or "",
                    text=source["extracted_text"],
                    taxonomy=taxonomy,
                )
                if set(tags) != set(bm.get("tags") or []):
                    moved += 1
                await sqlite_store.set_bookmark_tags(bm["id"], tags)
                if vector_store is not None:
                    vector_store.update_bookmark_chunk_tags(bm["id"], tags)
            progress.update({"status": "done", "moved": moved})
        except Exception as e:
            progress.update({"status": "error", "error": str(e)})

    asyncio.get_event_loop().create_task(_run())
    return {"status": "started"}


@router.get("/status", response_model=dict)
async def retag_status(request: Request):
    """GET /api/categories/status — background re-tag progress."""
    progress = getattr(request.app.state, "category_retag_progress", None)
    if progress is None:
        return {"status": "idle"}
    return dict(progress)


async def _corpus_samples(sqlite_store, limit: int, prefix_chars: int) -> List[str]:
    """Grab a spread of active sources (title + text prefix) for taxonomy suggestion."""
    bookmarks = await sqlite_store.list_bookmarks(limit=10000)
    samples: List[str] = []
    for bm in bookmarks:
        if bm.get("status") not in ("active", "completed"):
            continue
        source = await sqlite_store.get_source(bm["id"])
        if not source or not source.get("extracted_text"):
            continue
        text = source["extracted_text"][:prefix_chars]
        samples.append(f"{bm.get('title') or bm.get('url')}\n{text}")
        if len(samples) >= limit:
            break
    return samples


async def _clear_category_from_sources(sqlite_store, vector_store, name: str) -> int:
    """Remove `name` from every source's tags (moving them to Uncategorized)."""
    bookmarks = await sqlite_store.list_bookmarks(limit=10000)
    moved = 0
    for bm in bookmarks:
        tags = [t for t in (bm.get("tags") or []) if t != name]
        if len(tags) != len(bm.get("tags") or []):
            moved += 1
            await sqlite_store.set_bookmark_tags(bm["id"], tags)
            if vector_store is not None:
                vector_store.update_bookmark_chunk_tags(bm["id"], tags)
    return moved
