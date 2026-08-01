from typing import List, Dict, Any, Optional
from brainmarks.db.vector import VectorStore
from brainmarks.db.sqlite import SQLiteStore
from brainmarks.retrieval.bm25 import BM25Index, tokenize
from brainmarks.pipeline.chunker import chunk_text


class HybridRetriever:
    def __init__(self, vector_store: VectorStore, sqlite_store: SQLiteStore):
        self.vector_store = vector_store
        self.sqlite_store = sqlite_store
        self.bm25_index = BM25Index()

    async def _build_bm25_from_db(self) -> None:
        """Fetch all active bookmark sources and build/update the in-memory BM25 index."""
        bookmarks = await self.sqlite_store.list_bookmarks(limit=10000, offset=0)
        chunks = []

        for bm in bookmarks:
            if bm["status"] != "active":
                continue
            source = await self.sqlite_store.get_source(bm["id"])
            if not source or not source.get("extracted_text"):
                continue

            extracted_text = source["extracted_text"]
            item_chunks = chunk_text(extracted_text)

            for c in item_chunks:
                chunks.append({
                    "id": f"{bm['id']}_{c['chunk_index']}",
                    "bookmark_id": bm["id"],
                    "chunk_index": c["chunk_index"],
                    "text": c["text"],
                    "start_char": c["start_char"],
                    "end_char": c["end_char"],
                    "title": bm.get("title") or "",
                    "url": bm.get("url") or "",
                })

        self.bm25_index.index_chunks(chunks)

    async def search(
        self,
        query: str,
        top_k: int = 10,
        dedupe_by_parent: bool = True,
        filters: Optional[Dict[str, Any]] = None,
        rrf_k: int = 60
    ) -> List[Dict[str, Any]]:
        # 1. Vector Search (Dense)
        vector_results = self.vector_store.search_chunks(query=query, n_results=max(top_k * 3, 20))

        # 2. BM25 Search (Sparse)
        await self._build_bm25_from_db()
        bm25_results = self.bm25_index.search(query=query, top_k=max(top_k * 3, 20))

        # 3. Combine results using Reciprocal Rank Fusion (RRF)
        # Map: chunk_id -> dict with cumulative score and metadata
        combined: Dict[str, Dict[str, Any]] = {}

        # Process vector ranks
        for rank, res in enumerate(vector_results, start=1):
            cid = res["id"]
            if cid not in combined:
                combined[cid] = dict(res)
                combined[cid]["score"] = 0.0
            combined[cid]["score"] += 1.0 / (rrf_k + rank)

        # Process BM25 ranks
        for rank, res in enumerate(bm25_results, start=1):
            cid = res["id"]
            if cid not in combined:
                combined[cid] = dict(res)
                combined[cid]["score"] = 0.0
            combined[cid]["score"] += 1.0 / (rrf_k + rank)

        ranked_list = list(combined.values())

        # 4. Apply metadata filters if specified
        if filters:
            filtered_list = []
            for item in ranked_list:
                match = True
                for k, v in filters.items():
                    if item.get(k) != v:
                        match = False
                        break
                if match:
                    filtered_list.append(item)
            ranked_list = filtered_list

        # Sort by combined RRF score descending
        ranked_list.sort(key=lambda x: x["score"], reverse=True)

        # 5. Deduplicate by parent bookmark if requested
        if dedupe_by_parent:
            deduped = []
            seen_bookmarks = set()
            for item in ranked_list:
                bm_id = item.get("bookmark_id")
                if bm_id and bm_id not in seen_bookmarks:
                    seen_bookmarks.add(bm_id)
                    deduped.append(item)
                elif not bm_id:
                    deduped.append(item)
            ranked_list = deduped

        return ranked_list[:top_k]
