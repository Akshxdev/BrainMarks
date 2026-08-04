"""Near-duplicate detection (P2-F2): MinHash sketches + merge.

MinHash over normalized k-shingles (no heavy deps); Jaccard similarity
estimated from sketch overlap. Sketches persist per source (computed at
ingest / on-demand scan). Merge = keep canonical, union tags, delete others.
"""
import hashlib
import re
from typing import List, Dict, Any, Optional, Tuple

from brainmarks.db.sqlite import SQLiteStore
from brainmarks.db.vector import VectorStore

NUM_PERM = 128
DEFAULT_THRESHOLD = 0.8
MAX_SCAN_SOURCES = 500  # ponytail: O(n^2) pair scan capped; larger corpora need LSH
MIN_CONTENT_TOKENS = 20  # skip near-empty sources (boilerplate/blank pages) that false-positive

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def normalize_text(text: str) -> str:
    return " ".join(_TOKEN_RE.findall((text or "").lower()))


def shingles(text: str, k: int = 5) -> List[str]:
    tokens = normalize_text(text).split()
    if len(tokens) < k:
        return [normalize_text(text)]
    return [" ".join(tokens[i:i + k]) for i in range(len(tokens) - k + 1)]


def _hash_int(text: str, seed: int) -> int:
    return int(hashlib.blake2b((text + str(seed)).encode(), digest_size=4).hexdigest(), 16)


def minhash_sketch(text: str, num_perm: int = NUM_PERM) -> List[int]:
    shs = shingles(text)
    if not shs:
        return [0] * num_perm
    sketch: List[int] = []
    for seed in range(num_perm):
        sketch.append(min(_hash_int(s, seed) for s in shs))
    return sketch


def jaccard(a: List[int], b: List[int]) -> float:
    if not a or not b:
        return 0.0
    return sum(1 for x, y in zip(a, b) if x == y) / len(a)


async def _source_text(store: SQLiteStore, bm_id: str) -> str:
    source = await store.get_source(bm_id)
    return (source or {}).get("extracted_text") or ""


async def detect_duplicates(
    store: SQLiteStore,
    threshold: float = DEFAULT_THRESHOLD,
) -> List[Dict[str, Any]]:
    """Return groups of near-duplicate bookmarks with a similarity preview.

    Sketches are computed on demand for sources missing one. Pair scan is
    capped (MAX_SCAN_SOURCES) — noted ceiling for very large corpora.
    """
    bookmarks = await store.list_bookmarks(limit=MAX_SCAN_SOURCES)
    active = [b for b in bookmarks if b.get("status") in ("active", "ok")]

    sketches: Dict[str, List[int]] = {}
    titles: Dict[str, str] = {}
    urls: Dict[str, str] = {}
    for bm in active:
        bm_id = bm["id"]
        text = await _source_text(store, bm_id)
        if len(normalize_text(text).split()) < MIN_CONTENT_TOKENS:
            continue  # near-empty source: not meaningful to compare (false-positives)
        sketch = bm.get("minhash")
        if not sketch:
            sketch = minhash_sketch(text)
            await store.set_bookmark_minhash(bm_id, sketch)
        sketches[bm_id] = sketch
        titles[bm_id] = bm.get("title") or bm.get("url") or bm_id
        urls[bm_id] = bm.get("url") or ""

    seen: set = set()
    groups: List[Dict[str, Any]] = []
    ids = list(sketches.keys())
    for i in range(len(ids)):
        if ids[i] in seen:
            continue
        members = [ids[i]]
        for j in range(i + 1, len(ids)):
            if ids[j] in seen:
                continue
            if jaccard(sketches[ids[i]], sketches[ids[j]]) >= threshold:
                members.append(ids[j])
                seen.add(ids[j])
        if len(members) > 1:
            seen.add(ids[i])
            groups.append({
                "bookmark_ids": members,
                "items": [
                    {"id": mid, "title": titles[mid], "url": urls[mid]}
                    for mid in members
                ],
                "similarity": round(jaccard(sketches[members[0]], sketches[members[1]]), 3),
            })
    return groups


async def merge_duplicates(
    store: SQLiteStore,
    vector_store: VectorStore,
    keep_id: str,
    remove_ids: List[str],
) -> Dict[str, Any]:
    """Merge duplicates: keep_id stays; tags unioned; others soft-merged (reversible).

    Removed sources are NOT hard-deleted — they are marked `merged_into` (so they
    disappear from the library) and their vectors are dropped. `undo_merge` restores
    them (re-embedding from the saved source text).
    """
    keep = await store.get_bookmark(keep_id)
    if not keep:
        raise ValueError("Canonical bookmark not found")

    merged_tags = set(keep.get("tags") or [])
    removed = []
    for rid in remove_ids:
        if rid == keep_id:
            continue
        bm = await store.get_bookmark(rid)
        if bm:
            merged_tags.update(bm.get("tags") or [])
            removed.append(rid)
            vector_store.delete_bookmark_chunks(rid)
            await store.set_bookmark_merged(rid, keep_id)

    await store.set_bookmark_tags(keep_id, sorted(merged_tags))
    return {"keep_id": keep_id, "removed_ids": removed, "tags": sorted(merged_tags), "reversible": True}


async def undo_merge(
    store: SQLiteStore,
    vector_store: VectorStore,
    keep_id: str,
) -> Dict[str, Any]:
    """Undo a merge: restore every source previously merged into keep_id (reversible)."""
    merged_away = await store.list_merged_away(keep_id)
    restored = []
    for bm in merged_away:
        source = await store.get_source(bm["id"])
        text = (source or {}).get("extracted_text") or ""
        if text.strip():
            chunks = __import__("brainmarks.pipeline.chunker", fromlist=["chunk_text"]).chunk_text(text)
            for c in chunks:
                c["title"] = bm.get("title") or ""
                c["url"] = bm.get("url") or ""
                c["tags"] = bm.get("tags") or []
                c["folder_path"] = bm.get("folder_path")
                c["source_type"] = bm.get("source_type")
            vector_store.add_chunks(bm["id"], chunks)
        await store.set_bookmark_merged(bm["id"], None)
        restored.append(bm["id"])
    return {"keep_id": keep_id, "restored_ids": restored}
