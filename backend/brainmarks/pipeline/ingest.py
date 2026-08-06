from typing import Dict, Any, Optional, List
from brainmarks.db.sqlite import SQLiteStore
from brainmarks.db.vector import VectorStore
from brainmarks.pipeline.fetcher import fetch_url
from brainmarks.pipeline.extractor import extract_content
from brainmarks.pipeline.chunker import chunk_text
from brainmarks.pipeline.tagger import Tagger
from brainmarks.duplicates import minhash_sketch


class IngestionPipeline:
    def __init__(self, sqlite_store: SQLiteStore, vector_store: VectorStore, tagger: Optional[Tagger] = None, cache: Optional[Any] = None):
        self.sqlite_store = sqlite_store
        self.vector_store = vector_store
        self.tagger = tagger
        self.cache = cache

    def _invalidate_caches(self) -> None:
        """P2-J5: ANY ingestion invalidates the retrieval + answer caches."""
        if self.cache is not None:
            try:
                self.cache.invalidate_retrieval()
                self.cache.invalidate_answers()
            except Exception:
                pass

    async def ingest_url(
        self,
        url: str,
        title: Optional[str] = None,
        description: Optional[str] = None,
        folder_path: Optional[str] = None,
        source_type: Optional[str] = "bookmark"
    ) -> Dict[str, Any]:
        # 1. Register bookmark in SQLite with pending status
        bookmark = await self.sqlite_store.add_bookmark(
            url=url, title=title, description=description, folder_path=folder_path, source_type=source_type
        )
        bm_id = bookmark["id"]

        # 2. Fetch page HTML
        fetch_res = await fetch_url(url)
        status = fetch_res["status"]
        http_status = fetch_res["http_status"]
        raw_html = fetch_res["raw_html"]
        error_msg = fetch_res["error_message"]

        if status != "ok":
            # Update bookmark as dead or failed
            await self.sqlite_store.update_bookmark_status(
                bookmark_id=bm_id,
                status=status,
                http_status=http_status,
                error_message=error_msg,
                title=title or url
            )
            # Save empty/raw source if any
            if raw_html:
                await self.sqlite_store.save_source(
                    bookmark_id=bm_id,
                    url=url,
                    raw_html=raw_html,
                    extracted_text="",
                    is_truncated=False
                )
            bm = await self.sqlite_store.get_bookmark(bm_id)
            if bm is None:
                raise RuntimeError(f"Bookmark {bm_id} not found")
            return bm

        # 3. Extract content
        extracted = extract_content(raw_html)
        extracted_text = extracted["text"]
        page_title = title or extracted["title"] or url
        is_truncated = extracted["is_truncated"]

        # Save source record
        await self.sqlite_store.save_source(
            bookmark_id=bm_id,
            url=url,
            raw_html=raw_html,
            extracted_text=extracted_text,
            is_truncated=is_truncated
        )

        # 4. LLM categorization (best-effort: primary category, optional second; never blocks)
        tags: List[str] = []
        if self.tagger is not None:
            taxonomy = await self.sqlite_store.list_categories()
            tags = await self.tagger.tag(title=page_title, url=url, text=extracted_text, taxonomy=taxonomy)
        await self.sqlite_store.set_bookmark_tags(bookmark_id=bm_id, tags=tags)
        await self.sqlite_store.set_bookmark_minhash(bookmark_id=bm_id, minhash=minhash_sketch(extracted_text))

        # 5. Chunk content
        chunks = chunk_text(extracted_text)
        for chunk in chunks:
            chunk["title"] = page_title
            chunk["url"] = url
            chunk["tags"] = tags
            chunk["folder_path"] = folder_path
            chunk["source_type"] = source_type

        # 6. Embed and store vectors in ChromaDB
        if chunks:
            self.vector_store.add_chunks(bookmark_id=bm_id, chunks=chunks)

        # 7. Update bookmark status to active
        await self.sqlite_store.update_bookmark_status(
            bookmark_id=bm_id,
            status="active",
            http_status=200,
            title=page_title,
            description=description
        )

        final_bm = await self.sqlite_store.get_bookmark(bm_id)
        if final_bm is None:
            raise RuntimeError(f"Bookmark {bm_id} not found")
        self._invalidate_caches()
        return final_bm

    async def ingest_text(
        self,
        url: str,
        title: str,
        text: str,
        folder_path: Optional[str] = None,
        source_type: str = "document",
        is_scanned: bool = False
    ) -> Dict[str, Any]:
        """Ingest pre-extracted text (document uploads) through the standard pipeline."""
        bookmark = await self.sqlite_store.add_bookmark(
            url=url, title=title, folder_path=folder_path, source_type=source_type
        )
        bm_id = bookmark["id"]

        extracted_text = (text or "").strip()
        await self.sqlite_store.save_source(
            bookmark_id=bm_id,
            url=url,
            raw_html="",
            extracted_text=extracted_text,
            is_truncated=False
        )

        if is_scanned:
            await self.sqlite_store.set_bookmark_scanned(bm_id, True)
            await self.sqlite_store.update_bookmark_status(
                bookmark_id=bm_id,
                status="scanned",
                http_status=200,
                title=title
            )
            final_bm = await self.sqlite_store.get_bookmark(bm_id)
            if final_bm is None:
                raise RuntimeError(f"Document {bm_id} not found")
            return final_bm

        tags: List[str] = []
        if self.tagger is not None and extracted_text:
            taxonomy = await self.sqlite_store.list_categories()
            tags = await self.tagger.tag(title=title, url=url, text=extracted_text, taxonomy=taxonomy)
        await self.sqlite_store.set_bookmark_tags(bookmark_id=bm_id, tags=tags)
        await self.sqlite_store.set_bookmark_minhash(bookmark_id=bm_id, minhash=minhash_sketch(extracted_text))

        chunks = chunk_text(extracted_text)
        for chunk in chunks:
            chunk["title"] = title
            chunk["url"] = url
            chunk["tags"] = tags
            chunk["folder_path"] = folder_path
            chunk["source_type"] = source_type

        if chunks:
            self.vector_store.add_chunks(bookmark_id=bm_id, chunks=chunks)

        await self.sqlite_store.update_bookmark_status(
            bookmark_id=bm_id,
            status="active",
            http_status=200,
            title=title
        )

        final_bm = await self.sqlite_store.get_bookmark(bm_id)
        if final_bm is None:
            raise RuntimeError(f"Document {bm_id} not found")
        self._invalidate_caches()
        return final_bm

