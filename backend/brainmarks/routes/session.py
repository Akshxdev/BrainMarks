from typing import Optional
from fastapi import APIRouter, Request, HTTPException, UploadFile, File

from brainmarks.pipeline.doc_extract import is_supported_document, extract_document, MAX_UPLOAD_BYTES
from brainmarks.retrieval.session import SessionIndex


router = APIRouter(prefix="/api/session/documents", tags=["session"])


@router.post("", response_model=dict)
async def upload_session_document(request: Request, file: UploadFile = File(...)):
    """Upload a document for the current session only. Not saved to the library."""
    session_index = getattr(request.app.state, "session_index", None)
    if not isinstance(session_index, SessionIndex):
        raise HTTPException(status_code=500, detail="Session index not initialized")

    filename = file.filename or "untitled"
    if not is_supported_document(filename):
        raise HTTPException(status_code=400, detail="Unsupported file type. Supported: pdf, docx, md, txt, html.")

    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="File too large (max 20 MB).")

    try:
        text, _is_scanned = extract_document(filename, content)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Failed to extract document text: {e}")

    sid = session_index.add(filename, text)
    return {"status": "session", "session_id": sid, "title": filename, "saved": False}


@router.get("", response_model=dict)
async def list_session_documents(request: Request):
    session_index = getattr(request.app.state, "session_index", None)
    if not isinstance(session_index, SessionIndex):
        raise HTTPException(status_code=500, detail="Session index not initialized")
    docs = session_index.list()
    return {"count": len(docs), "documents": docs, "persisted": False}


@router.delete("", response_model=dict)
async def clear_session_documents(request: Request):
    session_index = getattr(request.app.state, "session_index", None)
    if not isinstance(session_index, SessionIndex):
        raise HTTPException(status_code=500, detail="Session index not initialized")
    cleared = session_index.clear()
    return {"status": "cleared", "cleared_count": cleared}


@router.get("/search", response_model=dict)
async def search_session_documents(request: Request, query: str, top_k: int = 5):
    session_index = getattr(request.app.state, "session_index", None)
    if not isinstance(session_index, SessionIndex):
        raise HTTPException(status_code=500, detail="Session index not initialized")
    results = session_index.search(query, top_k=top_k)
    return {"query": query, "count": len(results), "results": results}
