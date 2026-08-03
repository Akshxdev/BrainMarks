import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock, MagicMock

from brainmarks.pipeline.doc_extract import (
    extract_document, is_supported_document, MAX_UPLOAD_BYTES,
)
from brainmarks.pipeline.ingest import IngestionPipeline
from brainmarks.db.sqlite import SQLiteStore
from brainmarks.db.vector import VectorStore
from brainmarks.main import create_app
from brainmarks.config import Settings


def test_is_supported_document():
    assert is_supported_document("report.pdf")
    assert is_supported_document("notes.docx")
    assert is_supported_document("README.md")
    assert is_supported_document("data.txt")
    assert is_supported_document("page.html")
    assert is_supported_document("page.HTM")
    assert not is_supported_document("image.png")
    assert not is_supported_document("archive.zip")


def test_extract_txt_and_md():
    text, scanned = extract_document("note.txt", b"Hello plain text content.")
    assert text == "Hello plain text content."
    assert scanned is False
    text2, _ = extract_document("note.md", "# Title\n\nSome markdown body.")
    assert "Title" in text2 and "markdown body" in text2


def test_extract_html():
    html = b"<html><head><title>Doc</title></head><body><main><p>HTML body text here.</p></main></body></html>"
    text, _ = extract_document("page.html", html)
    assert "HTML body text here" in text


def test_extract_pdf_born_digital_and_scanned():
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Born-digital PDF text layer.")
    pdf_bytes = doc.tobytes()
    png_bytes = page.get_pixmap().tobytes("png")
    doc.close()

    text, scanned = extract_document("digital.pdf", pdf_bytes)
    assert "Born-digital PDF text layer" in text
    assert scanned is False

    # Image-only PDF: a page with no text layer but an image -> flagged, not OCR'd
    blank = fitz.open()
    blank.new_page()  # empty page, no text
    img = blank.new_page()
    img.insert_image(img.rect, stream=png_bytes)
    scanned_bytes = blank.tobytes()
    blank.close()

    text2, scanned2 = extract_document("scanned.pdf", scanned_bytes)
    assert scanned2 is True
    assert text2 == ""


def test_extract_docx():
    import io
    from docx import Document as DocxDocument
    d = DocxDocument()
    d.add_paragraph("First paragraph of the docx.")
    d.add_paragraph("Second paragraph.")
    buf = io.BytesIO()
    d.save(buf)
    text, scanned = extract_document("doc.docx", buf.getvalue())
    assert "First paragraph of the docx." in text
    assert "Second paragraph." in text
    assert scanned is False


@pytest.mark.asyncio
async def test_ingest_text_pipeline(tmp_path):
    sqlite_store = SQLiteStore(tmp_path / "doc.db")
    await sqlite_store.init_db()
    vector_store = VectorStore(chroma_dir=tmp_path / "chroma")
    mock_tagger = MagicMock()
    mock_tagger.tag = AsyncMock(return_value=["document", "notes"])
    pipeline = IngestionPipeline(sqlite_store=sqlite_store, vector_store=vector_store, tagger=mock_tagger)

    bm = await pipeline.ingest_text(
        url="file://note.md#abc", title="note.md",
        text="Vector databases store embeddings for semantic search.",
        folder_path="Documents", source_type="document",
    )
    assert bm["status"] == "active"
    assert bm["source_type"] == "document"
    assert bm["tags"] == ["document", "notes"]

    stored = await sqlite_store.get_bookmark(bm["id"])
    assert stored["tags"] == ["document", "notes"]
    source = await sqlite_store.get_source(bm["id"])
    assert "semantic search" in source["extracted_text"]

    chunks = vector_store.search_chunks(query="vector databases embeddings", n_results=3)
    assert chunks and chunks[0]["bookmark_id"] == bm["id"]
    assert chunks[0]["source_type"] == "document"
    await sqlite_store.close()


def test_upload_document_route(tmp_path):
    settings = Settings(data_dir=tmp_path / "up_data", privacy_mode="strict")
    mock_tagger = MagicMock()
    mock_tagger.tag = AsyncMock(return_value=["upload"])
    with patch("brainmarks.main.Tagger", return_value=mock_tagger):
        app = create_app(settings)
    client = TestClient(app)

    with client:
        # TXT upload
        res = client.post(
            "/api/documents",
            files={"file": ("notes.txt", b"Uploaded document text for search.", "text/plain")},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "active"
        assert data["source_type"] == "document"
        assert data["title"] == "notes.txt"

        # Searchable via /api/search
        search = client.post("/api/search", json={"query": "uploaded document text", "top_k": 5})
        assert search.status_code == 200
        titles = [r["title"] for r in search.json()["results"]]
        assert "notes.txt" in titles

        # Listed in library with document source_type
        lib = client.get("/api/bookmarks").json()
        assert any(b["source_type"] == "document" for b in lib)

        # Removable
        dels = client.request("DELETE", "/api/bookmarks/by-url", json={"url": data["url"]})
        assert dels.status_code == 200
        lib2 = client.get("/api/bookmarks").json()
        assert not any(b["id"] == data["id"] for b in lib2)

        # Unsupported type rejected
        bad = client.post("/api/documents", files={"file": ("evil.exe", b"MZ", "application/octet-stream")})
        assert bad.status_code == 400
        assert "Unsupported file type" in bad.json()["detail"]

        # Oversized rejected
        big = client.post(
            "/api/documents",
            files={"file": ("big.pdf", b"x" * (MAX_UPLOAD_BYTES + 1), "application/pdf")},
        )
        assert big.status_code == 400
        assert "too large" in big.json()["detail"]


def _scanned_pdf_bytes() -> bytes:
    import fitz
    blank = fitz.open()
    blank.new_page()  # no text layer
    data = blank.tobytes()
    blank.close()
    return data


@pytest.mark.asyncio
async def test_ingest_scanned_pdf_sets_status_and_flag(tmp_path):
    sqlite_store = SQLiteStore(tmp_path / "scan.db")
    await sqlite_store.init_db()
    vector_store = VectorStore(chroma_dir=tmp_path / "chroma")
    pipeline = IngestionPipeline(sqlite_store=sqlite_store, vector_store=vector_store)

    bm = await pipeline.ingest_text(
        url="file://scanned.pdf#1", title="scanned.pdf",
        text="", folder_path="Documents", source_type="document", is_scanned=True,
    )
    assert bm["status"] == "scanned"
    assert bm["is_scanned"] is True

    stored = await sqlite_store.get_bookmark(bm["id"])
    assert stored["status"] == "scanned"
    assert stored["is_scanned"] is True

    # No chunks were written for a scanned doc
    chunks = vector_store.search_chunks(query="anything", n_results=5)
    assert not chunks
    await sqlite_store.close()


def test_upload_scanned_pdf_flagged_not_dropped(tmp_path):
    settings = Settings(data_dir=tmp_path / "scan_up", privacy_mode="strict")
    mock_tagger = MagicMock()
    mock_tagger.tag = AsyncMock(return_value=[])
    with patch("brainmarks.main.Tagger", return_value=mock_tagger):
        app = create_app(settings)
    client = TestClient(app)

    with client:
        res = client.post(
            "/api/documents",
            files={"file": ("scan.pdf", _scanned_pdf_bytes(), "application/pdf")},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "scanned"
        assert data["is_scanned"] is True

        # Still listed (not silently dropped), metadata-searchable
        lib = client.get("/api/bookmarks").json()
        assert any(b["id"] == data["id"] and b["status"] == "scanned" for b in lib)
        detail = client.get(f"/api/bookmarks/{data['id']}")
        assert detail.status_code == 200
        assert detail.json()["is_scanned"] is True
