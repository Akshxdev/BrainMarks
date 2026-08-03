import math
import uuid
from typing import List, Dict, Any, Optional, Callable

from brainmarks.pipeline.chunker import chunk_text


class SessionIndex:
    """In-memory, ephemeral index for session-scoped documents.

    Nothing here touches persistent stores (SQLite/Chroma). Gone on process
    restart or explicit clear.
    """

    def __init__(self, embedding_fn: Optional[Callable[[List[str]], List[List[float]]]] = None):
        self._embedding_fn = embedding_fn
        self._docs: Dict[str, Dict[str, Any]] = {}  # session_id -> doc
        self._chunks: List[Dict[str, Any]] = []     # flat chunk list for search

    def add(self, title: str, text: str) -> str:
        sid = str(uuid.uuid4())
        chunks = chunk_text((text or "").strip())
        embedded = []
        if self._embedding_fn and chunks:
            try:
                vectors = self._embedding_fn([c["text"] for c in chunks])
            except Exception:
                vectors = [None] * len(chunks)
        else:
            vectors = [None] * len(chunks)
        for idx, chunk in enumerate(chunks):
            emb = vectors[idx]
            self._chunks.append({
                "session_id": sid,
                "chunk_id": f"{sid}_{chunk['chunk_index']}",
                "text": chunk["text"],
                "embedding": [float(x) for x in emb] if emb is not None else None,
            })
        self._docs[sid] = {"id": sid, "title": title, "chunk_count": len(chunks)}
        return sid

    def list(self) -> List[Dict[str, Any]]:
        return [dict(v) for v in self._docs.values()]

    def search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        if not self._chunks:
            return []
        q_emb = None
        if self._embedding_fn:
            try:
                q_emb = [float(x) for x in self._embedding_fn([query])[0]]
            except Exception:
                q_emb = None
        scored = []
        for c in self._chunks:
            score = _cosine(q_emb, c["embedding"]) if (q_emb and c["embedding"]) else 0.0
            scored.append((score, c))
        scored.sort(key=lambda x: x[0], reverse=True)
        seen_sessions = set()
        out = []
        for score, c in scored:
            doc = self._docs.get(c["session_id"])
            if not doc:
                continue
            out.append({
                "id": c["chunk_id"],
                "text": c["text"],
                "session_id": c["session_id"],
                "title": doc["title"],
                "url": f"session://{c['session_id']}",
                "source_type": "session",
                "score": float(score),
            })
            seen_sessions.add(c["session_id"])
            if len(seen_sessions) >= top_k:
                break
        return out

    def clear(self) -> int:
        count = len(self._docs)
        self._docs = {}
        self._chunks = []
        return count

    @property
    def is_active(self) -> bool:
        return bool(self._docs)


def _cosine(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)
