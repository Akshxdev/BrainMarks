from typing import List, Dict, Any, Optional
from brainmarks.retrieval.hybrid import HybridRetriever


async def retrieve(
    query: str,
    retriever: HybridRetriever,
    top_k: int = 10,
    dedupe_by_parent: bool = True,
    filters: Optional[Dict[str, Any]] = None
) -> List[Dict[str, Any]]:
    """Callable retrieval function wrapper for AI agent tools."""
    return await retriever.search(
        query=query,
        top_k=top_k,
        dedupe_by_parent=dedupe_by_parent,
        filters=filters
    )
