from typing import List, Dict, Any, Optional
from brainmarks.retrieval.hybrid import HybridRetriever


async def retrieve(
    query: str,
    retriever: HybridRetriever,
    top_k: int = 10,
    dedupe_by_parent: bool = True,
    filters: Optional[Dict[str, Any]] = None,
    include_dead: bool = False,
) -> List[Dict[str, Any]]:
    """Callable retrieval function wrapper for AI agent tools.

    Session-scoped docs (if any) are merged into results so they are queryable
    via the agent and /api/search without persisting to the library.
    Dead/failed sources are excluded by default (P2-F1) unless include_dead.
    """
    results = await retriever.search(
        query=query,
        top_k=top_k,
        dedupe_by_parent=dedupe_by_parent,
        filters=filters
    )
    if not include_dead and getattr(retriever, "sqlite_store", None) is not None:
        try:
            dead_ids = await retriever.sqlite_store.list_dead_bookmark_ids()
            dead = set(dead_ids)
            results = [r for r in results if r.get("bookmark_id") not in dead]
        except Exception:
            pass
    session_index = getattr(retriever, "session_index", None)
    if session_index is not None and session_index.is_active:
        try:
            session_results = session_index.search(query, top_k=max(2, top_k))
            if filters:
                session_results = [
                    r for r in session_results
                    if _session_matches(r, filters)
                ]
            results.extend(session_results[:top_k])
        except Exception:
            pass
    return results


def _session_matches(item: Dict[str, Any], filters: Dict[str, Any]) -> bool:
    for k, v in filters.items():
        if k == "topics":
            continue  # session docs carry no tags
        if item.get(k) != v:
            return False
    return True
