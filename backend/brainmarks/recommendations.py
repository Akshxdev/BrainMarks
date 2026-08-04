"""Bookmark recommendations (P2-F3): embedding-proximity 'You might also like'.

Uses the same ChromaDB chunk embeddings — nearest neighbors excluding self and
dead sources, honoring active filters.
"""
from typing import List, Dict, Any, Optional

from brainmarks.db.sqlite import SQLiteStore
from brainmarks.db.vector import VectorStore


async def recommend_for(
    store: SQLiteStore,
    vector_store: VectorStore,
    bookmark_id: str,
    limit: int = 5,
    filters: Optional[Dict[str, Any]] = None,
    include_dead: bool = False,
) -> List[Dict[str, Any]]:
    bm = await store.get_bookmark(bookmark_id)
    if not bm:
        return []
    source = await store.get_source(bookmark_id)
    query_text = (source or {}).get("extracted_text") or ""
    if not query_text.strip():
        return []
    query_text = query_text[:3000]

    raw = vector_store.search_chunks(query=query_text, n_results=max(limit * 4, 12))

    dead_ids: set = set()
    if not include_dead:
        try:
            dead_ids = set(await store.list_dead_bookmark_ids())
        except Exception:
            pass

    topics = set((filters or {}).get("topics") or [])
    folder = (filters or {}).get("folder_path")
    source_type = (filters or {}).get("source_type")

    seen: set = set()
    out: List[Dict[str, Any]] = []
    for r in raw:
        bid = r.get("bookmark_id")
        if not bid or bid == bookmark_id or bid in seen or bid in dead_ids:
            continue
        if topics and not (set((r.get("tags") or "").split(",")) & topics):
            continue
        if folder and r.get("folder_path") != folder:
            continue
        if source_type and r.get("source_type") != source_type:
            continue
        seen.add(bid)
        other = await store.get_bookmark(bid)
        out.append({
            "bookmark_id": bid,
            "title": (other or {}).get("title") or r.get("title") or "",
            "url": r.get("url") or (other or {}).get("url") or "",
            "distance": r.get("distance"),
        })
        if len(out) >= limit:
            break
    return out
