from fastapi import APIRouter, Request
from brainmarks import __version__

router = APIRouter()


@router.get("/health")
async def health_check(request: Request):
    """Health check endpoint polled by browser extension and webapp."""
    settings = getattr(request.app.state, "settings", None)
    vector_store = getattr(request.app.state, "vector_store", None)
    embedding_ready = vector_store.embedding_ready if vector_store is not None else True

    return {
        "status": "ok",
        "version": __version__,
        "privacy_mode": settings.privacy_mode if settings else "unknown",
        "provider": settings.llm_provider if settings else "unknown",
        "llm_model": settings.llm_model if settings else "unknown",
        "embedding_model": settings.embedding_model if settings else "unknown",
        "llm_base_url": settings.llm_base_url if settings else "unknown",
        "embedding_ready": embedding_ready,
    }
