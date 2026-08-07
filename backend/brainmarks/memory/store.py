import json
import math
import uuid
from pathlib import Path
from typing import List, Dict, Any, Optional, Callable

import aiosqlite


class LocalMemory:
    """Local-first conversational memory store (~/.brainmarks/memory, SQLite + vectors).

    Air-gapped: embeddings use the same local sentence-transformer as the corpus.
    """

    def __init__(self, data_dir: Path, embedding_fn: Optional[Callable[[List[str]], List[List[float]]]] = None):
        self.db_path = Path(data_dir) / "memory.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._embedding_fn = embedding_fn
        self._conn: Optional[aiosqlite.Connection] = None

    async def get_connection(self) -> aiosqlite.Connection:
        if self._conn is None:
            self._conn = await aiosqlite.connect(str(self.db_path))
            self._conn.row_factory = aiosqlite.Row
        return self._conn

    async def init_db(self) -> None:
        conn = await self.get_connection()
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY,
                text TEXT NOT NULL,
                embedding TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def add(self, text: str) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        mem_id = str(uuid.uuid4())
        embedding = None
        if self._embedding_fn:
            try:
                emb = self._embedding_fn([text])[0]
                embedding = [float(x) for x in emb]
            except Exception:
                embedding = None
        conn = await self.get_connection()
        await conn.execute(
            "INSERT INTO memories (id, text, embedding) VALUES (?, ?, ?)",
            (mem_id, text, json.dumps(embedding) if embedding is not None else None),
        )
        await conn.commit()
        return mem_id

    async def search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        rows = await self._all_rows()
        if not rows:
            return []
        if self._embedding_fn:
            try:
                q_emb = self._embedding_fn([query])[0]
            except Exception:
                q_emb = None
            if q_emb:
                scored = []
                for r in rows:
                    emb = json.loads(r["embedding"]) if r["embedding"] else None
                    score = _cosine(q_emb, emb) if emb else 0.0
                    scored.append((score, r))
                scored.sort(key=lambda x: x[0], reverse=True)
                rows = [r for _, r in scored]
        # Drop rows with no embedding below vector-scored ones; keep score-only ordering.
        return [
            {"id": r["id"], "text": r["text"], "created_at": r["created_at"]}
            for r in rows[:top_k]
        ]

    async def recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT id, text, created_at FROM memories ORDER BY created_at DESC LIMIT ?", (limit,)
        ) as cursor:
            rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def delete(self, mem_id: str) -> bool:
        conn = await self.get_connection()
        cursor = await conn.execute("DELETE FROM memories WHERE id = ?", (mem_id,))
        await conn.commit()
        return cursor.rowcount > 0

    async def clear(self) -> int:
        conn = await self.get_connection()
        cursor = await conn.execute("DELETE FROM memories")
        await conn.commit()
        return cursor.rowcount

    async def _all_rows(self) -> List[aiosqlite.Row]:
        conn = await self.get_connection()
        async with conn.execute("SELECT id, text, embedding, created_at FROM memories") as cursor:
            rows = await cursor.fetchall()
            return list(rows)


def _cosine(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)
