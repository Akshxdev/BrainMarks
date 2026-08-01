from typing import Dict, Any, Optional, cast

from bs4 import BeautifulSoup
Document = None
try:
    from readability import Document  # type: ignore
    HAS_READABILITY = True
except ImportError:
    HAS_READABILITY = False



def extract_content(raw_html: str, max_chars: int = 80000) -> Dict[str, Any]:
    if not raw_html or not raw_html.strip():
        return {
            "title": "",
            "text": "",
            "is_truncated": False,
            "char_count": 0
        }

    soup = BeautifulSoup(raw_html, "html.parser")
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()

    main_html = raw_html
    if HAS_READABILITY and Document is not None:

        try:
            doc = cast(Any, Document)(raw_html)
            if doc.title():
                title = doc.title().strip()
            main_html = doc.summary()
        except Exception:
            main_html = raw_html


    # Clean script, style, nav, footer tags
    clean_soup = BeautifulSoup(main_html, "html.parser")
    for tag in clean_soup(["script", "style", "nav", "footer", "header", "noscript"]):
        tag.decompose()

    extracted_text = clean_soup.get_text(separator="\n")
    # Normalize extra blank lines
    lines = [line.strip() for line in extracted_text.splitlines() if line.strip()]
    full_text = "\n\n".join(lines)

    is_truncated = False
    if len(full_text) > max_chars:
        full_text = full_text[:max_chars]
        is_truncated = True

    return {
        "title": title,
        "text": full_text,
        "is_truncated": is_truncated,
        "char_count": len(full_text)
    }
