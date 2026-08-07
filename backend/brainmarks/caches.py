"""Agent-side caching (P2-J5): transparent, quality-preserving caches.

Four layers, each toggleable in Admin:
  A. Embedding cache — text hash -> embedding (deterministic per model). Invalidated
     on embedding model/provider change. Zero quality risk.
  B. Retrieval result cache — query + metadata-filters hash -> chunk ids. TTL.
     Invalidated on ANY ingestion (new/updated source clears all entries — recorded
     choice: simple, safe, small single-user library).
  C. Exact-answer cache — normalized question -> final answer. TTL, invalidated on
     ingestion, opt-out. NOT used when the run called live tools (fetch_page /
     web_search). Serves the ENTIRE run result on hit.
  D. LiteLLM response cache — enabled INSIDE the eval harness ONLY (golden-set
     re-runs hit identical requests); never in the live chat loop.

Caches are local SQLite in the data dir. Content never leaves the machine.
Memory (Mem0) is NOT a cache and is untouched by this module.
"""
import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def normalize_question(q: str) -> str:
    """Normalize a question for exact-answer caching: lowercase, strip punctuation."""
    return " ".join("".join(ch for ch in q.lower() if ch.isalnum() or ch.isspace()).split())


def stable_hash(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


class CacheConfig:
    def __init__(
        self,
        embedding_enabled: bool = True,
        retrieval_enabled: bool = True,
        answer_enabled: bool = True,
        answer_ttl_hours: int = 24,
        live_tools_enabled: bool = True,
        live_tools_ttl_hours: int = 1,
    ):
        self.embedding_enabled = embedding_enabled
        self.retrieval_enabled = retrieval_enabled
        self.answer_enabled = answer_enabled
        self.answer_ttl_hours = answer_ttl_hours
        self.live_tools_enabled = live_tools_enabled
        self.live_tools_ttl_hours = live_tools_ttl_hours


class CacheStore:
    """SQLite-backed cache tables for embeddings, retrieval results, and answers."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._lock, self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS embedding_cache (
                    text_hash TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    embedding TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS retrieval_cache (
                    query_hash TEXT PRIMARY KEY,
                    result TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS answer_cache (
                    question_norm TEXT PRIMARY KEY,
                    answer TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS cache_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
            """)

    # --- A. Embedding cache ---
    def get_embedding(self, text_hash: str, provider: str, model: str) -> Optional[List[float]]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT embedding FROM embedding_cache WHERE text_hash=? AND provider=? AND model=?",
                (text_hash, provider, model),
            ).fetchone()
        if row is not None:
            self._bump_hit("embedding_hits")
            return self._parse_embedding(row["embedding"])
        return None

    @staticmethod
    def _parse_embedding(raw: str) -> Optional[List[float]]:
        try:
            return json.loads(raw)
        except Exception:
            return None

    def _bump_hit(self, key: str) -> None:
        """Increment a persisted hit counter in cache_meta (P2-J6/J8)."""
        with self._lock, self._conn() as conn:
            conn.execute(
                "INSERT INTO cache_meta (key, value) VALUES (?, '1') "
                "ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + 1",
                (key,),
            )

    def set_embedding(self, text_hash: str, provider: str, model: str, embedding: List[float]) -> None:
        # Normalize numpy arrays to plain floats for JSON serialization.
        try:
            embedding = [float(x) for x in embedding]
        except Exception:
            embedding = list(embedding)
        with self._lock, self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO embedding_cache (text_hash, provider, model, embedding, created_at) VALUES (?,?,?,?,?)",
                (text_hash, provider, model, json.dumps(embedding), time.time()),
            )

    def invalidate_embeddings(self) -> int:
        """Clear the embedding cache (called on embedding model/provider change)."""
        with self._lock, self._conn() as conn:
            cur = conn.execute("DELETE FROM embedding_cache")
        return cur.rowcount

    # --- B. Retrieval cache ---
    def get_retrieval(self, query_hash: str, now: Optional[float] = None) -> Optional[List[str]]:
        now = now or time.time()
        with self._conn() as conn:
            row = conn.execute(
                "SELECT result, expires_at FROM retrieval_cache WHERE query_hash=?", (query_hash,)
            ).fetchone()
        if not row or row["expires_at"] < now:
            return None
        self._bump_hit("retrieval_hits")
        try:
            return json.loads(row["result"])
        except Exception:
            return None

    def set_retrieval(self, query_hash: str, result: List[str], ttl_hours: int) -> None:
        now = time.time()
        with self._lock, self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO retrieval_cache (query_hash, result, created_at, expires_at) VALUES (?,?,?,?)",
                (query_hash, json.dumps(result), now, now + ttl_hours * 3600),
            )

    def invalidate_retrieval(self) -> int:
        """Clear the retrieval cache (called on ANY ingestion)."""
        with self._lock, self._conn() as conn:
            cur = conn.execute("DELETE FROM retrieval_cache")
        return cur.rowcount

    # --- C. Answer cache ---
    def get_answer(self, question_norm: str, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
        now = now or time.time()
        with self._conn() as conn:
            row = conn.execute(
                "SELECT answer, expires_at FROM answer_cache WHERE question_norm=?", (question_norm,)
            ).fetchone()
        if not row or row["expires_at"] < now:
            return None
        self._bump_hit("answer_hits")
        try:
            return json.loads(row["answer"])
        except Exception:
            return None

    def set_answer(self, question_norm: str, answer: Dict[str, Any], ttl_hours: int) -> None:
        now = time.time()
        with self._lock, self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO answer_cache (question_norm, answer, created_at, expires_at) VALUES (?,?,?,?)",
                (question_norm, json.dumps(answer), now, now + ttl_hours * 3600),
            )

    def invalidate_answers(self) -> int:
        with self._lock, self._conn() as conn:
            cur = conn.execute("DELETE FROM answer_cache")
        return cur.rowcount

    # --- Global ---
    def clear_all(self) -> Dict[str, int]:
        with self._lock, self._conn() as conn:
            emb = conn.execute("DELETE FROM embedding_cache").rowcount
            ret = conn.execute("DELETE FROM retrieval_cache").rowcount
            ans = conn.execute("DELETE FROM answer_cache").rowcount
            # Reset persisted hit counters too, so the dashboard stays consistent
            # (entries 0 should never pair with stale hits, #266).
            conn.execute("DELETE FROM cache_meta WHERE key IN ('embedding_hits','retrieval_hits','answer_hits')")
        return {"embeddings": emb, "retrieval": ret, "answers": ans}

    def stats(self) -> Dict[str, int]:
        with self._conn() as conn:
            emb = conn.execute("SELECT COUNT(*) AS n FROM embedding_cache").fetchone()["n"]
            ret = conn.execute("SELECT COUNT(*) AS n FROM retrieval_cache").fetchone()["n"]
            ans = conn.execute("SELECT COUNT(*) AS n FROM answer_cache").fetchone()["n"]
        return {"embeddings": emb, "retrieval": ret, "answers": ans}

    def hits(self) -> Dict[str, int]:
        """Persisted hit counts per cache type (embedding/retrieval/answer)."""
        with self._conn() as conn:
            def _get(key: str) -> int:
                row = conn.execute("SELECT value FROM cache_meta WHERE key=?", (key,)).fetchone()
                try:
                    return int(row["value"]) if row else 0
                except Exception:
                    return 0
            return {
                "embedding": _get("embedding_hits"),
                "retrieval": _get("retrieval_hits"),
                "answer": _get("answer_hits"),
            }


LIVE_TOOLS = {"fetch_page", "web_search"}
