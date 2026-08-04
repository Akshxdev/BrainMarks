"""Dead-link probing (P2-F1): background health check of stored sources.

Local-first: probes only HEAD/GET the stored URL; no other data leaves the machine.
Opt-in via config (dead_link_probe_enabled, default off per privacy posture).
"""
import logging
from urllib.parse import urlparse
from typing import List

from brainmarks.db.sqlite import SQLiteStore
from brainmarks.pipeline.fetcher import fetch_url

logger = logging.getLogger(__name__)

MAX_PROBE_WORKERS = 4


def _probeable(url: str) -> bool:
    """Only probe real web URLs — skip file://, session://, doc://, etc."""
    scheme = urlparse(url).scheme.lower()
    return scheme in ("http", "https")


async def probe_sources(
    sqlite_store: SQLiteStore,
    urls: List[str],
    concurrency: int = MAX_PROBE_WORKERS,
) -> int:
    """Probe each web URL and mark dead/failed sources; returns the number marked dead."""
    dead_count = 0
    for url in urls:
        if not _probeable(url):
            continue
        bm = await sqlite_store.get_bookmark_by_url(url)
        if not bm or bm.get("status") not in ("active", "ok"):
            continue
        try:
            result = await fetch_url(url, max_retries=1, backoff_factor=0.01)
        except Exception as e:
            logger.warning("probe failed for %s: %s", url, e)
            result = {"status": "failed", "http_status": None, "error_message": str(e)}
        if result["status"] != "ok":
            await sqlite_store.update_bookmark_status(
                bookmark_id=bm["id"],
                status="dead",
                http_status=result.get("http_status"),
                error_message=result.get("error_message"),
            )
            dead_count += 1
    return dead_count


async def run_probe_pass(sqlite_store: SQLiteStore) -> dict:
    """Probe all active web sources; returns {probed, dead, recovered}."""
    bookmarks = await sqlite_store.list_bookmarks(limit=10000)
    active = [b for b in bookmarks if b.get("status") in ("active", "ok") and _probeable(b.get("url") or "")]
    urls = [b["url"] for b in active]
    dead = await probe_sources(sqlite_store, urls)
    return {"probed": len(active), "dead": dead, "recovered": 0}
