import re
import uuid
from pathlib import Path
from typing import List, Dict, Any, Optional

import aiosqlite

# Lightweight entity-relation memory (opt-in "graph memory").
# Entity extraction is a simple heuristic (capitalized phrases) — adequate for
# relational recall without the Cognee/torch dependency weight. Same tool
# interface as LocalMemory, so the agent memory tools route interchangeably.
ENTITY_RE = re.compile(r"\b([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)*)\b")


class GraphMemory:
    def __init__(self, data_dir: Path):
        self.db_path = Path(data_dir) / "graph_memory.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: Optional[aiosqlite.Connection] = None

    async def get_connection(self) -> aiosqlite.Connection:
        if self._conn is None:
            self._conn = await aiosqlite.connect(str(self.db_path))
            self._conn.row_factory = aiosqlite.Row
        return self._conn

    async def init_db(self) -> None:
        conn = await self.get_connection()
        await conn.executescript("""
            CREATE TABLE IF NOT EXISTS graph_entities (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS graph_relations (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                target TEXT NOT NULL,
                memory_id TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS graph_memories (
                id TEXT PRIMARY KEY,
                text TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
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
        entities = list(dict.fromkeys(extract_entities(text)))
        conn = await self.get_connection()
        await conn.execute("INSERT OR IGNORE INTO graph_memories (id, text) VALUES (?, ?)", (mem_id, text))
        for name in entities:
            await conn.execute(
                "INSERT OR IGNORE INTO graph_entities (id, name) VALUES (?, ?)", (str(uuid.uuid4()), name)
            )
        for i, a in enumerate(entities):
            for b in entities[i + 1:]:
                await conn.execute(
                    "INSERT INTO graph_relations (id, source, target, memory_id) VALUES (?, ?, ?, ?)",
                    (str(uuid.uuid4()), a, b, mem_id),
                )
        await conn.commit()
        return mem_id

    async def search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        conn = await self.get_connection()
        terms = [t for t in re.split(r"\W+", query) if len(t) >= 3]
        if not terms:
            return []
        like_clauses = " OR ".join(["name LIKE ?" for _ in terms])
        params = [f"%{t}%" for t in terms]
        async with conn.execute(
            f"SELECT name FROM graph_entities WHERE {like_clauses} LIMIT ?", params + [20]
        ) as cursor:
            matched = [r["name"] for r in await cursor.fetchall()]

        seen = set()
        results: List[Dict[str, Any]] = []
        for entity in matched:
            # Neighbors of the matched entity
            async with conn.execute(
                "SELECT source, target FROM graph_relations WHERE source = ? OR target = ? LIMIT ?",
                (entity, entity, 20),
            ) as cur:
                rows = await cur.fetchall()
            for row in rows:
                other = row["target"] if row["source"] == entity else row["source"]
                if other in seen or other == entity:
                    continue
                seen.add(other)
                results.append({
                    "id": str(uuid.uuid4()),
                    "text": f"{entity} ↔ {other}",
                    "created_at": "",
                })
            if len(results) >= top_k:
                break
        return results[:top_k]

    async def recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT id, text, created_at FROM graph_memories ORDER BY created_at DESC LIMIT ?", (limit,)
        ) as cursor:
            rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def clear(self) -> int:
        conn = await self.get_connection()
        cursor = await conn.execute("DELETE FROM graph_relations")
        await conn.execute("DELETE FROM graph_entities")
        await conn.execute("DELETE FROM graph_memories")
        await conn.commit()
        return cursor.rowcount


def extract_entities(text: str) -> List[str]:
    return [m.group(1) for m in ENTITY_RE.finditer(text)][:8]
