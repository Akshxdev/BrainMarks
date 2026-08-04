"""Scheduled digests (P2-H3): periodic, local-first summaries of saved topics.

Each digest synthesizes the agent's answer per configured topic (or top tags)
over recent bookmarks, with cited sources, and persists it locally.
"""
import logging
from datetime import datetime, timezone
from typing import List, Optional, Any, Dict

from brainmarks.db.sqlite import SQLiteStore
from brainmarks.agent.graph import run_agent

logger = logging.getLogger(__name__)

RECENT_WINDOW_DAYS = 30


async def recent_topics(store: SQLiteStore, configured: List[str]) -> List[str]:
    """Use configured topics if provided, else the most common ingested tags."""
    if configured:
        return configured
    all_bookmarks = await store.list_bookmarks(limit=10000)
    counts: Dict[str, int] = {}
    for bm in all_bookmarks:
        for tag in bm.get("tags") or []:
            counts[tag] = counts.get(tag, 0) + 1
    return [t for t, _ in sorted(counts.items(), key=lambda kv: kv[1], reverse=True)][:5]


async def generate_digest(
    store: SQLiteStore,
    topics: List[str],
    settings: Optional[Any] = None,
    retriever: Optional[Any] = None,
    progress: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Generate a digest: per-topic agent summaries over recent bookmarks, persisted.

    `progress` (optional shared dict) is updated as the job runs so callers can
    surface progress without blocking the request.
    """
    if progress is not None:
        progress["status"] = "running"
        progress["total_topics"] = len(topics)
        progress["current_topic"] = 0
        progress["topic"] = ""
        progress["generated_id"] = None
        progress["error"] = None

    recent = await store.list_bookmarks(limit=1000)
    sections = []
    for idx, topic in enumerate(topics, start=1):
        if progress is not None:
            progress["current_topic"] = idx
            progress["topic"] = topic
        try:
            result = await run_agent(
                query=f"Summarize what my saved bookmarks say about '{topic}'. Cite sources with links.",
                settings=settings,
                retriever=retriever,
            )
            answer = (result.get("answer") or "").strip()
            if answer:
                sections.append(f"## {topic}\n\n{answer}")
        except Exception as e:
            logger.warning("digest topic '%s' failed: %s", topic, e)
            sections.append(f"## {topic}\n\n*summary unavailable*")

    title = f"Digest — {datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    body = "\n\n".join(sections) if sections else "No bookmarks to summarize yet."
    digest = await store.add_digest(title, body)
    if progress is not None:
        progress["status"] = "done"
        progress["generated_id"] = digest["id"]
        progress["current_topic"] = len(topics)
        progress["topic"] = ""
    return digest
