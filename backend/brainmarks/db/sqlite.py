import sqlite3
import hashlib
import uuid
import json
from pathlib import Path
from typing import Optional, List, Dict, Any, Union
import aiosqlite


class SQLiteStore:
    def __init__(self, db_path: Union[str, Path]):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: Optional[aiosqlite.Connection] = None

    async def get_connection(self) -> aiosqlite.Connection:
        if self._conn is None:
            self._conn = await aiosqlite.connect(str(self.db_path))
            self._conn.row_factory = aiosqlite.Row
            await self._conn.execute("PRAGMA foreign_keys = ON;")
        return self._conn

    async def init_db(self) -> None:
        conn = await self.get_connection()
        await conn.executescript("""
            CREATE TABLE IF NOT EXISTS bookmarks (
                id TEXT PRIMARY KEY,
                url TEXT UNIQUE NOT NULL,
                title TEXT,
                description TEXT,
                folder_path TEXT,
                source_type TEXT NOT NULL DEFAULT 'bookmark',
                status TEXT NOT NULL DEFAULT 'pending',
                http_status INTEGER,
                error_message TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS sources (
                bookmark_id TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                raw_html TEXT,
                extracted_text TEXT,
                char_count INTEGER,
                is_truncated INTEGER DEFAULT 0,
                content_hash TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (bookmark_id) REFERENCES bookmarks(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS system_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS digests (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS categories (
                name TEXT PRIMARY KEY,
                position INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        await conn.commit()

        # Idempotent migrations
        async with conn.execute("PRAGMA table_info(bookmarks)") as cursor:
            cols = [row["name"] for row in await cursor.fetchall()]
            if "folder_path" not in cols:
                await conn.execute("ALTER TABLE bookmarks ADD COLUMN folder_path TEXT;")
                await conn.commit()
            if "source_type" not in cols:
                await conn.execute("ALTER TABLE bookmarks ADD COLUMN source_type TEXT DEFAULT 'bookmark';")
                await conn.commit()
            if "tags" not in cols:
                await conn.execute("ALTER TABLE bookmarks ADD COLUMN tags TEXT;")
                await conn.commit()
            if "is_scanned" not in cols:
                await conn.execute("ALTER TABLE bookmarks ADD COLUMN is_scanned INTEGER DEFAULT 0;")
                await conn.commit()
            if "minhash" not in cols:
                await conn.execute("ALTER TABLE bookmarks ADD COLUMN minhash TEXT;")
                await conn.commit()
            if "archived_at" not in cols:
                await conn.execute("ALTER TABLE bookmarks ADD COLUMN archived_at TEXT;")
                await conn.commit()
            if "merged_into" not in cols:
                await conn.execute("ALTER TABLE bookmarks ADD COLUMN merged_into TEXT;")
                await conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def add_bookmark(
        self,
        url: str,
        title: Optional[str] = None,
        description: Optional[str] = None,
        folder_path: Optional[str] = None,
        source_type: Optional[str] = "bookmark"
    ) -> Dict[str, Any]:
        conn = await self.get_connection()
        bm_id = str(uuid.uuid4())
        st = source_type or "bookmark"
        await conn.execute(
            """
            INSERT INTO bookmarks (id, url, title, description, folder_path, source_type, status)
            VALUES (?, ?, ?, ?, ?, ?, 'pending')
            ON CONFLICT(url) DO UPDATE SET
                title = COALESCE(excluded.title, bookmarks.title),
                description = COALESCE(excluded.description, bookmarks.description),
                folder_path = COALESCE(excluded.folder_path, bookmarks.folder_path),
                source_type = COALESCE(excluded.source_type, bookmarks.source_type),
                updated_at = CURRENT_TIMESTAMP
            """,
            (bm_id, url, title, description, folder_path, st)
        )
        await conn.commit()
        bm = await self.get_bookmark_by_url(url)
        if bm is None:
            raise RuntimeError(f"Failed to fetch bookmark for URL: {url}")
        return bm

    async def update_bookmark_status(
        self,
        bookmark_id: str,
        status: str,
        http_status: Optional[int] = None,
        error_message: Optional[str] = None,
        title: Optional[str] = None,
        description: Optional[str] = None,
        folder_path: Optional[str] = None,
        source_type: Optional[str] = None
    ) -> None:
        conn = await self.get_connection()
        fields = ["status = ?", "updated_at = CURRENT_TIMESTAMP"]
        params: List[Any] = [status]

        if http_status is not None:
            fields.append("http_status = ?")
            params.append(http_status)
        if error_message is not None:
            fields.append("error_message = ?")
            params.append(error_message)
        if title is not None:
            fields.append("title = ?")
            params.append(title)
        if description is not None:
            fields.append("description = ?")
            params.append(description)
        if folder_path is not None:
            fields.append("folder_path = ?")
            params.append(folder_path)
        if source_type is not None:
            fields.append("source_type = ?")
            params.append(source_type)

        params.append(bookmark_id)
        sql = f"UPDATE bookmarks SET {', '.join(fields)} WHERE id = ?"
        await conn.execute(sql, params)
        await conn.commit()

    async def update_folder_path(self, url: str, folder_path: str) -> bool:
        conn = await self.get_connection()
        cursor = await conn.execute(
            "UPDATE bookmarks SET folder_path = ?, updated_at = CURRENT_TIMESTAMP WHERE url = ?",
            (folder_path, url)
        )
        await conn.commit()
        return cursor.rowcount > 0

    async def set_bookmark_tags(self, bookmark_id: str, tags: List[str]) -> None:
        conn = await self.get_connection()
        await conn.execute(
            "UPDATE bookmarks SET tags = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (json.dumps(tags), bookmark_id)
        )
        await conn.commit()

    async def set_bookmark_scanned(self, bookmark_id: str, scanned: bool = True) -> None:
        conn = await self.get_connection()
        await conn.execute(
            "UPDATE bookmarks SET is_scanned = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (1 if scanned else 0, bookmark_id)
        )
        await conn.commit()

    async def set_bookmark_minhash(self, bookmark_id: str, minhash: List[int]) -> None:
        conn = await self.get_connection()
        await conn.execute(
            "UPDATE bookmarks SET minhash = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (json.dumps(minhash), bookmark_id)
        )
        await conn.commit()

    async def set_bookmark_archived(self, bookmark_id: str, archived_at: Optional[str] = None) -> None:
        conn = await self.get_connection()
        if archived_at is None:
            import datetime
            archived_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
        await conn.execute(
            "UPDATE bookmarks SET archived_at = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (archived_at, bookmark_id)
        )
        await conn.commit()

    async def set_bookmark_merged(self, bookmark_id: str, merged_into: Optional[str]) -> None:
        conn = await self.get_connection()
        await conn.execute(
            "UPDATE bookmarks SET merged_into = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (merged_into, bookmark_id)
        )
        await conn.commit()

    async def list_merged_away(self, keep_id: str) -> List[Dict[str, Any]]:
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT * FROM bookmarks WHERE merged_into = ?", (keep_id,)
        ) as cursor:
            rows = await cursor.fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["tags"] = self._parse_tags(d.get("tags"))
            d["merged_into"] = d.get("merged_into")
            out.append(d)
        return out

    async def list_all_merged(self) -> Dict[str, List[Dict[str, Any]]]:
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT * FROM bookmarks WHERE merged_into IS NOT NULL"
        ) as cursor:
            rows = await cursor.fetchall()
        out: Dict[str, List[Dict[str, Any]]] = {}
        for r in rows:
            d = dict(r)
            d["tags"] = self._parse_tags(d.get("tags"))
            out.setdefault(d["merged_into"], []).append({
                "id": d["id"], "title": d.get("title") or d.get("url"), "url": d.get("url"),
            })
        return out

    @staticmethod
    def _parse_minhash(value: Optional[str]) -> Optional[List[int]]:
        if not value:
            return None
        try:
            parsed = json.loads(value)
            return [int(x) for x in parsed] if isinstance(parsed, list) else None
        except Exception:
            return None

    @staticmethod
    def _parse_tags(value: Optional[str]) -> List[str]:
        if not value:
            return []
        try:
            parsed = json.loads(value)
            return [str(t) for t in parsed] if isinstance(parsed, list) else []
        except Exception:
            return []

    async def list_distinct_tags(self) -> List[str]:
        conn = await self.get_connection()
        async with conn.execute("SELECT tags FROM bookmarks WHERE tags IS NOT NULL AND tags != ''") as cursor:
            rows = await cursor.fetchall()
        seen: Dict[str, bool] = {}
        for row in rows:
            for tag in self._parse_tags(row["tags"]):
                seen[tag] = True
        return sorted(seen.keys())

    async def list_dead_bookmark_ids(self) -> List[str]:
        conn = await self.get_connection()
        async with conn.execute("SELECT id FROM bookmarks WHERE status IN ('dead', 'failed')") as cursor:
            rows = await cursor.fetchall()
        return [r["id"] for r in rows]

    async def save_source(
        self,
        bookmark_id: str,
        url: str,
        raw_html: str,
        extracted_text: str,
        is_truncated: bool = False
    ) -> None:
        conn = await self.get_connection()
        char_count = len(extracted_text)
        content_hash = hashlib.sha256(extracted_text.encode("utf-8")).hexdigest()

        await conn.execute(
            """
            INSERT INTO sources (bookmark_id, url, raw_html, extracted_text, char_count, is_truncated, content_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(bookmark_id) DO UPDATE SET
                raw_html = excluded.raw_html,
                extracted_text = excluded.extracted_text,
                char_count = excluded.char_count,
                is_truncated = excluded.is_truncated,
                content_hash = excluded.content_hash,
                created_at = CURRENT_TIMESTAMP
            """,
            (bookmark_id, url, raw_html, extracted_text, char_count, 1 if is_truncated else 0, content_hash)
        )
        await conn.commit()

    async def get_bookmark(self, bookmark_id: str) -> Optional[Dict[str, Any]]:
        conn = await self.get_connection()
        async with conn.execute("SELECT * FROM bookmarks WHERE id = ?", (bookmark_id,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
            d = dict(row)
            d["tags"] = self._parse_tags(d.get("tags"))
            d["is_scanned"] = bool(d.get("is_scanned"))
            d["minhash"] = self._parse_minhash(d.get("minhash"))
            d["merged_into"] = d.get("merged_into")
            return d

    async def get_bookmark_by_url(self, url: str) -> Optional[Dict[str, Any]]:
        conn = await self.get_connection()
        async with conn.execute("SELECT * FROM bookmarks WHERE url = ?", (url,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
            d = dict(row)
            d["tags"] = self._parse_tags(d.get("tags"))
            return d

    async def get_bookmarks_by_urls(self, urls: List[str]) -> Dict[str, Dict[str, Any]]:
        """Return existing bookmarks keyed by url, for a batch of urls (one query)."""
        if not urls:
            return {}
        conn = await self.get_connection()
        placeholders = ",".join("?" for _ in urls)
        found = {}
        async with conn.execute(
            f"SELECT * FROM bookmarks WHERE url IN ({placeholders})", urls
        ) as cursor:
            async for row in cursor:
                d = dict(row)
                d["tags"] = self._parse_tags(d.get("tags"))
                found[d["url"]] = d
        return found

    async def get_source(self, bookmark_id: str) -> Optional[Dict[str, Any]]:
        conn = await self.get_connection()
        async with conn.execute("SELECT * FROM sources WHERE bookmark_id = ?", (bookmark_id,)) as cursor:
            row = await cursor.fetchone()
            if row:
                d = dict(row)
                d["is_truncated"] = bool(d["is_truncated"])
                return d
            return None

    async def list_bookmarks(self, limit: int = 100, offset: int = 0) -> List[Dict[str, Any]]:
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT * FROM bookmarks WHERE merged_into IS NULL ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ) as cursor:
            rows = await cursor.fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["tags"] = self._parse_tags(d.get("tags"))
            d["is_scanned"] = bool(d.get("is_scanned"))
            d["minhash"] = self._parse_minhash(d.get("minhash"))
            d["merged_into"] = d.get("merged_into")
            out.append(d)
        return out

    async def bookmark_status_counts(self) -> Dict[str, int]:
        """Count bookmarks per status (total/active/dead/failed/pending) for the dashboard overview."""
        counts: Dict[str, int] = {"total": 0, "active": 0, "dead": 0, "failed": 0, "pending": 0}
        try:
            conn = await self.get_connection()
            async with conn.execute(
                "SELECT status, COUNT(*) AS n FROM bookmarks WHERE merged_into IS NULL GROUP BY status"
            ) as cursor:
                rows = await cursor.fetchall()
        except Exception:
            return counts
        for r in rows:
            status = (r["status"] or "pending").lower()
            counts["total"] += r["n"]
            if status in counts:
                counts[status] = r["n"]
        return counts

    async def delete_bookmark(self, bookmark_id: str) -> bool:
        conn = await self.get_connection()
        cursor = await conn.execute("DELETE FROM bookmarks WHERE id = ?", (bookmark_id,))
        await conn.commit()
        return cursor.rowcount > 0

    async def delete_bookmark_by_url(self, url: str) -> bool:
        conn = await self.get_connection()
        cursor = await conn.execute("DELETE FROM bookmarks WHERE url = ?", (url,))
        await conn.commit()
        return cursor.rowcount > 0

    async def get_system_metadata(self, key: str) -> Optional[str]:
        conn = await self.get_connection()
        async with conn.execute("SELECT value FROM system_metadata WHERE key = ?", (key,)) as cursor:
            row = await cursor.fetchone()
            return row["value"] if row else None

    async def set_system_metadata(self, key: str, value: str) -> None:
        conn = await self.get_connection()
        await conn.execute(
            """
            INSERT INTO system_metadata (key, value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = CURRENT_TIMESTAMP
            """,
            (key, value)
        )
        await conn.commit()

    async def add_digest(self, title: str, body: str) -> Dict[str, Any]:
        import uuid
        d_id = str(uuid.uuid4())
        conn = await self.get_connection()
        await conn.execute(
            "INSERT INTO digests (id, title, body) VALUES (?, ?, ?)",
            (d_id, title, body),
        )
        await conn.commit()
        return {"id": d_id, "title": title, "body": body}

    async def list_digests(self, limit: int = 20) -> List[Dict[str, Any]]:
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT id, title, created_at FROM digests ORDER BY created_at DESC LIMIT ?", (limit,)
        ) as cursor:
            rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    # --- Category taxonomy (v5: one curated category per source) ---

    async def list_categories(self) -> List[str]:
        """Curated taxonomy, ordered by position."""
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT name FROM categories ORDER BY position ASC, name ASC"
        ) as cursor:
            rows = await cursor.fetchall()
        return [r["name"] for r in rows]

    async def set_categories(self, names: List[str]) -> None:
        """Replace the whole taxonomy (delete all + reinsert in given order)."""
        conn = await self.get_connection()
        await conn.execute("DELETE FROM categories")
        for idx, name in enumerate(names):
            if not name or not str(name).strip():
                continue
            await conn.execute(
                "INSERT OR REPLACE INTO categories (name, position) VALUES (?, ?)",
                (str(name).strip(), idx),
            )
        await conn.commit()

    async def delete_category(self, name: str) -> None:
        conn = await self.get_connection()
        await conn.execute("DELETE FROM categories WHERE name = ?", (name,))
        await conn.commit()

    async def rename_category(self, old: str, new: str) -> None:
        new = new.strip()
        if not new or old == new:
            return
        conn = await self.get_connection()
        await conn.execute(
            "UPDATE categories SET name = ? WHERE name = ?", (new, old)
        )
        # Rewrite sources that carried the old category (primary or secondary).
        await self._rewrite_category_tag(old, new)
        await conn.commit()

    async def merge_category(self, source: str, target: str) -> None:
        """Merge `source` into `target`; the source name disappears."""
        if source == target:
            return
        conn = await self.get_connection()
        await conn.execute("DELETE FROM categories WHERE name = ?", (source,))
        async with conn.execute("SELECT name FROM categories WHERE name = ?", (target,)) as cursor:
            target_exists = await cursor.fetchone()
        if not target_exists:
            await conn.execute(
                "INSERT OR IGNORE INTO categories (name, position) VALUES (?, 0)",
                (target,),
            )
        await self._rewrite_category_tag(source, target)
        await conn.commit()

    async def _rewrite_category_tag(self, old: str, new: str) -> None:
        """Replace a category name inside every source's tags JSON list."""
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT id, tags FROM bookmarks WHERE tags IS NOT NULL AND tags != ''"
        ) as cursor:
            rows = await cursor.fetchall()
        for row in rows:
            tags = self._parse_tags(row["tags"])
            rewritten = [new if t == old else t for t in tags]
            if rewritten != tags:
                await conn.execute(
                    "UPDATE bookmarks SET tags = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (json.dumps(rewritten), row["id"]),
                )
        await conn.commit()

    async def category_counts(self) -> Dict[str, Any]:
        """Count of sources per category by primary tag (tags[0]).

        'Uncategorized' covers sources whose primary tag is not a taxonomy member
        (or that carry no tags at all)."""
        taxonomy = await self.list_categories()
        known = set(taxonomy)
        counts: Dict[str, int] = {name: 0 for name in taxonomy}
        uncategorized = 0
        conn = await self.get_connection()
        async with conn.execute("SELECT tags FROM bookmarks") as cursor:
            rows = await cursor.fetchall()
        for row in rows:
            tags = self._parse_tags(row["tags"])
            primary = tags[0] if tags else ""
            if primary in known:
                counts[primary] += 1
            else:
                uncategorized += 1
        return {"counts": counts, "uncategorized": uncategorized}
