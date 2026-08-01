from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel

from brainmarks.retrieval.hybrid import HybridRetriever
from brainmarks.retrieval.retriever import retrieve


router = APIRouter(prefix="/api/search", tags=["search"])


class SearchRequest(BaseModel):
    query: str
    top_k: int = 10
    dedupe_by_parent: bool = True
    filters: Optional[Dict[str, Any]] = None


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
            filters=payload.filters
        )
        return {
            "query": payload.query,
            "count": len(results),
            "results": results
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
