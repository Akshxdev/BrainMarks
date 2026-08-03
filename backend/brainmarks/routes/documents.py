from fastapi import APIRouter, Request, HTTPException, UploadFile, File
import uuid

from brainmarks.pipeline.doc_extract import is_supported_document, extract_document, MAX_UPLOAD_BYTES


router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.post("", response_model=dict)
async def upload_document(request: Request, file: UploadFile = File(...)):
    """Upload and ingest a PDF/DOCX/MD/TXT/HTML document into the library."""
    pipeline = getattr(request.app.state, "pipeline", None)
    if pipeline is None:
        raise HTTPException(status_code=500, detail="Ingestion pipeline not initialized")

    filename = file.filename or "untitled"
    if not is_supported_document(filename):
        raise HTTPException(
            status_code=400,
            detail="Unsupported file type. Supported: pdf, docx, md, txt, html."
        )

    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="File too large (max 20 MB).")

    try:
        text, is_scanned = extract_document(filename, content)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Failed to extract document text: {e}")

    url = f"file://{filename}#{uuid.uuid4().hex[:8]}"
    bookmark = await pipeline.ingest_text(
        url=url,
        title=filename,
        text=text,
        folder_path="Documents",
        source_type="document",
        is_scanned=is_scanned
    )
    bookmark["is_scanned"] = is_scanned
    return bookmark
