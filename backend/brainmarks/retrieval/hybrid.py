from typing import List, Dict, Any, Optional
from pydantic import PrivateAttr

from llama_index.core import VectorStoreIndex
from llama_index.core.embeddings import BaseEmbedding
from llama_index.core.llms.mock import MockLLM
from llama_index.core.retrievers import QueryFusionRetriever
from llama_index.core.retrievers.fusion_retriever import FUSION_MODES
from llama_index.core.schema import BaseNode, TextNode
from llama_index.retrievers.bm25 import BM25Retriever
from llama_index.vector_stores.chroma import ChromaVectorStore

from brainmarks.db.sqlite import SQLiteStore
from brainmarks.db.vector import VectorStore
from brainmarks.pipeline.chunker import chunk_text


class LocalSentenceTransformerEmbedding(BaseEmbedding):
    """LlamaIndex BaseEmbedding adapter wrapping VectorStore's embedding function."""

    _embedding_fn: Any = PrivateAttr(default=None)

    def __init__(self, embedding_fn: Any = None, **kwargs: Any):
        super().__init__(**kwargs)
        self._embedding_fn = embedding_fn

    def _get_query_embedding(self, query: str) -> List[float]:
        if self._embedding_fn is not None:
            return self._embedding_fn([query])[0]
        return [0.0] * 384

    async def _aget_query_embedding(self, query: str) -> List[float]:
        return self._get_query_embedding(query)

    def _get_text_embedding(self, text: str) -> List[float]:
        if self._embedding_fn is not None:
            return self._embedding_fn([text])[0]
        return [0.0] * 384

    def _get_text_embeddings(self, texts: List[str]) -> List[List[float]]:
        if self._embedding_fn is not None:
            return self._embedding_fn(texts)
        return [[0.0] * 384 for _ in texts]


class HybridRetriever:
    session_index: Any = None

    def __init__(self, vector_store: VectorStore, sqlite_store: SQLiteStore, cache: Optional[Any] = None, cache_config: Optional[Any] = None):
        self.vector_store = vector_store
        self.sqlite_store = sqlite_store
        self.cache = cache
        self.cache_config = cache_config
        self._init_vector_index()

    def _init_vector_index(self) -> None:
        embedding_fn = getattr(self.vector_store, "_embedding_fn", None)
        collection = getattr(self.vector_store, "_collection", None)
        self.embed_model = LocalSentenceTransformerEmbedding(embedding_fn)

        if collection is not None:
            self.chroma_vector_store = ChromaVectorStore(chroma_collection=collection)
            self.vector_index = VectorStoreIndex.from_vector_store(
                self.chroma_vector_store,
                embed_model=self.embed_model
            )
        else:
            self.chroma_vector_store = None
            self.vector_index = None

    async def _build_bm25_nodes(self) -> List[BaseNode]:
        """Fetch all active bookmark sources and construct LlamaIndex TextNodes for BM25."""
        bookmarks = await self.sqlite_store.list_bookmarks(limit=10000, offset=0)
        nodes: List[BaseNode] = []

        for bm in bookmarks:
            if bm.get("status") != "active":
                continue
            source = await self.sqlite_store.get_source(bm["id"])
            if not source or not source.get("extracted_text"):
                continue

            extracted_text = source["extracted_text"]
            item_chunks = chunk_text(extracted_text)

            for c in item_chunks:
                chunk_id = f"{bm['id']}_{c['chunk_index']}"
                nodes.append(
                    TextNode(
                        text=c["text"],
                        id_=chunk_id,
                        metadata={
                            "bookmark_id": bm["id"],
                            "chunk_index": c["chunk_index"],
                            "start_char": c.get("start_char", 0),
                            "end_char": c.get("end_char", len(c["text"])),
                            "title": bm.get("title") or "",
                            "url": bm.get("url") or "",
                            "tags": ",".join(bm.get("tags") or []),
                            "folder_path": bm.get("folder_path") or "",
                            "source_type": bm.get("source_type") or "",
                        }
                    )
                )
        return nodes

    async def search(
        self,
        query: str,
        top_k: int = 10,
        dedupe_by_parent: bool = True,
        filters: Optional[Dict[str, Any]] = None,
        rrf_k: int = 60
    ) -> List[Dict[str, Any]]:
        # P2-J5-B: retrieval result cache (query + filters -> results). Saves the
        # embedding + vector/BM25 stage; the agent still runs and synthesizes.
        cache_hit = None
        if self.cache is not None and self.cache_config is not None and self.cache_config.retrieval_enabled:
            from brainmarks.caches import stable_hash
            key = stable_hash(query, filters or {}, top_k, dedupe_by_parent)
            hit = self.cache.get_retrieval(key)
            if hit is not None:
                cache_hit = hit
        if cache_hit is not None:
            return cache_hit

        target_k = max(top_k * 3, 20)

        # 1. Vector index retriever (dense)
        if self.vector_index is None or getattr(self, "chroma_vector_store", None) is None or self.chroma_vector_store._collection != getattr(self.vector_store, "_collection", None):
            self._init_vector_index()

        if self.vector_index is not None:
            vector_retriever = self.vector_index.as_retriever(similarity_top_k=target_k)
        else:
            dummy_vector_node = TextNode(text="dummy", id_="__empty_vec__", metadata={})
            dummy_index = VectorStoreIndex([dummy_vector_node], embed_model=self.embed_model)
            vector_retriever = dummy_index.as_retriever(similarity_top_k=target_k)

        # 2. BM25 index retriever (sparse)
        bm25_nodes = await self._build_bm25_nodes()
        if bm25_nodes:
            bm25_retriever = BM25Retriever.from_defaults(nodes=bm25_nodes, similarity_top_k=target_k)
        else:
            dummy_node = TextNode(text="dummy text for index initialization", id_="__empty__", metadata={})
            bm25_retriever = BM25Retriever.from_defaults(nodes=[dummy_node], similarity_top_k=target_k)

        # 3. QueryFusionRetriever (Reciprocal Rank Fusion)
        fusion_retriever = QueryFusionRetriever(
            retrievers=[vector_retriever, bm25_retriever],
            similarity_top_k=target_k,
            num_queries=1,
            mode=FUSION_MODES.RECIPROCAL_RANK,
            use_async=True,
            llm=MockLLM()
        )

        fused_nodes = await fusion_retriever.aretrieve(query)

        # 4. Map returned NodeWithScore objects to dict format & apply filters + parent deduplication
        results = []
        seen_bookmarks = set()

        for node_with_score in fused_nodes:
            node = node_with_score.node
            if node.node_id in ("__empty__", "__empty_vec__"):
                continue

            meta = node.metadata or {}
            item_id = node.node_id
            text = node.get_content()
            bookmark_id = meta.get("bookmark_id")

            # Check metadata filters if provided
            if filters:
                match = True
                for k, v in filters.items():
                    if k == "topics":
                        # any-match on comma-joined tags metadata
                        node_tags = set((meta.get("tags") or "").split(","))
                        node_tags.discard("")
                        if not node_tags.intersection(v):
                            match = False
                            break
                    else:
                        if meta.get(k) != v:
                            match = False
                            break
                if not match:
                    continue

            # Apply parent deduplication if requested
            if dedupe_by_parent:
                if bookmark_id and bookmark_id in seen_bookmarks:
                    continue
                if bookmark_id:
                    seen_bookmarks.add(bookmark_id)

            item = {
                "id": item_id,
                "text": text,
                "bookmark_id": bookmark_id,
                "chunk_index": meta.get("chunk_index"),
                "start_char": meta.get("start_char"),
                "end_char": meta.get("end_char"),
                "title": meta.get("title"),
                "url": meta.get("url"),
                "score": float(node_with_score.score) if node_with_score.score is not None else 0.0,
            }
            results.append(item)

            if len(results) >= top_k:
                break

        if self.cache is not None and self.cache_config is not None and self.cache_config.retrieval_enabled:
            from brainmarks.caches import stable_hash
            key = stable_hash(query, filters or {}, top_k, dedupe_by_parent)
            self.cache.set_retrieval(key, results, self.cache_config.answer_ttl_hours)

        return results
