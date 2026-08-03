from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, Field

from brainmarks.retrieval.hybrid import HybridRetriever
from brainmarks.retrieval.retriever import retrieve


router = APIRouter(prefix="/api/search", tags=["search"])


class SearchFilters(BaseModel):
    topics: List[str] = Field(default_factory=list)
    folder_path: Optional[str] = None
    source_type: Optional[str] = None


class SearchRequest(BaseModel):
    query: str
    top_k: int = 10
    dedupe_by_parent: bool = True
    filters: Optional[SearchFilters] = None


def filters_to_dict(filters: Optional[SearchFilters]) -> Optional[Dict[str, Any]]:
    """Convert the structured SearchFilters into the retriever's metadata-filter dict."""
    if not filters:
        return None
    out: Dict[str, Any] = {}
    if filters.topics:
        out["topics"] = filters.topics
    if filters.folder_path:
        out["folder_path"] = filters.folder_path
    if filters.source_type:
        out["source_type"] = filters.source_type
    return out or None


@router.post("", response_model=dict)
async def search_endpoint(payload: SearchRequest, request: Request):
    retriever = getattr(request.app.state, "retriever", None)
    if not retriever or not isinstance(retriever, HybridRetriever):
        raise HTTPException(status_code=500, detail="Hybrid retriever not initialized")

    try:
        results = await retrieve(
            query=payload.query,
            retriever=retriever,
            top_k=payload.top_k,
            dedupe_by_parent=payload.dedupe_by_parent,
            filters=filters_to_dict(payload.filters)
        )
        return {
            "query": payload.query,
            "count": len(results),
            "results": results
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
