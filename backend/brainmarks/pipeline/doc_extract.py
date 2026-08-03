import io
from pathlib import Path
from typing import Tuple

from bs4 import BeautifulSoup
from docx import Document as DocxDocument
from readability import Document as ReadabilityDocument
import fitz  # PyMuPDF


SUPPORTED_DOC_EXTENSIONS = {".pdf", ".docx", ".md", ".txt", ".html", ".htm"}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB


def is_supported_document(filename: str) -> bool:
    return Path(filename).suffix.lower() in SUPPORTED_DOC_EXTENSIONS


def extract_document(filename: str, content: bytes) -> Tuple[str, bool]:
    """Extract text from an uploaded document.

    Returns (text, is_scanned). is_scanned is True only for image-only PDFs
    (no text layer) — flagged, never OCR'd (v4 decision).
    """
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return _extract_pdf(content)
    if ext == ".docx":
        return _extract_docx(content), False
    if ext in (".html", ".htm"):
        return _extract_html(content), False
    # .md / .txt: raw text
    return _decode(content), False


def _decode(content: bytes) -> str:
    if isinstance(content, str):
        return content
    for encoding in ("utf-8", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _extract_pdf(content: bytes) -> Tuple[str, bool]:
    text = ""
    with fitz.open(stream=content, filetype="pdf") as doc:
        for page in doc:
            text += page.get_text()
    text = text.strip()
    return text, not bool(text)


def _extract_docx(content: bytes) -> str:
    doc = DocxDocument(io.BytesIO(content))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text:
                    parts.append(cell.text)
    return "\n".join(parts).strip()


def _extract_html(content: bytes) -> str:
    html = _decode(content)
    try:
        doc = ReadabilityDocument(html)
        soup = BeautifulSoup(doc.summary(), "html.parser")
        return soup.get_text(separator="\n", strip=True)
    except Exception:
        soup = BeautifulSoup(html, "html.parser")
        return soup.get_text(separator="\n", strip=True)
