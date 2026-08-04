"""Web archiving (P2-H1): opt-in local full-page snapshots.

A bookmark can be archived: its raw HTML is saved under
~/.brainmarks/archives/<id>/index.html. fetch_page falls back to the local
snapshot when the live URL is unreachable.
"""
import logging
import shutil
from pathlib import Path
from typing import Optional, Dict, Any

import httpx

from brainmarks.pipeline.fetcher import fetch_url

logger = logging.getLogger(__name__)

ARCHIVES_DIR_NAME = "archives"


def archives_dir(data_dir: Path) -> Path:
    return data_dir / ARCHIVES_DIR_NAME


def archive_path(data_dir: Path, bookmark_id: str) -> Path:
    return archives_dir(data_dir) / bookmark_id / "index.html"


def has_archive(data_dir: Path, bookmark_id: str) -> bool:
    return archive_path(data_dir, bookmark_id).exists()


async def create_archive(data_dir: Path, url: str, bookmark_id: str) -> Optional[str]:
    """Fetch the page's raw HTML and store a local snapshot. Returns the archive path or None."""
    headers = {"User-Agent": "BrainMarks/1.0 (archive)"}
    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True, headers=headers) as client:
            response = await client.get(url)
            if response.status_code != 200:
                return None
            html = response.text
    except Exception as e:
        logger.warning("archive fetch failed for %s: %s", url, e)
        return None

    dest = archive_path(data_dir, bookmark_id)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(html, encoding="utf-8")
    return str(dest)


def read_archive(data_dir: Path, bookmark_id: str) -> Optional[str]:
    path = archive_path(data_dir, bookmark_id)
    if path.exists():
        return path.read_text(encoding="utf-8", errors="replace")
    return None


def remove_archive(data_dir: Path, bookmark_id: str) -> bool:
    target = archives_dir(data_dir) / bookmark_id
    if target.exists():
        shutil.rmtree(target)
        return True
    return False


def storage_usage(data_dir: Path) -> Dict[str, Any]:
    base = archives_dir(data_dir)
    total = 0
    count = 0
    if base.exists():
        for p in base.rglob("*"):
            if p.is_file():
                total += p.stat().st_size
                count += 1
    return {"archives": count, "bytes": total}


async def fetch_page_with_archive_fallback(
    data_dir: Path,
    store: Optional[Any],
    url: str,
) -> str:
    """fetch_page for the agent: live fetch first; on failure, use the local archive."""
    from brainmarks.agent.tools import format_untrusted_source, extract_page_text
    try:
        result = await fetch_url(url)
        if result["status"] == "ok":
            html = result.get("raw_html") or ""
            title, text = extract_page_text(html, max_chars=80000)
            return format_untrusted_source(title=title, url=url, content=text)
    except Exception as e:
        logger.warning("live fetch failed, trying archive for %s: %s", url, e)

    bookmark_id = None
    if store is not None:
        try:
            bm = await store.get_bookmark_by_url(url)
            bookmark_id = bm["id"] if bm else None
        except Exception:
            bookmark_id = None

    html = read_archive(data_dir, bookmark_id) if bookmark_id else None
    if html:
        title, text = extract_page_text(html, max_chars=80000)
        return format_untrusted_source(title=f"{title} (archived)", url=url, content=text)
    return f"Error fetching webpage '{url}': unreachable and no local archive available."
