import os
import logging
import threading
from pathlib import Path
from typing import List, Dict, Any, Optional, Union, cast

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_IMPLICIT_TOKEN_WARNING", "1")
try:
    import huggingface_hub
    huggingface_hub.logging.set_verbosity_error()
except Exception:
    pass
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)

import chromadb
from chromadb.utils import embedding_functions



class _LazySentenceTransformer:
    """Defer loading the sentence-transformers weights until first use (#311).

    Chroma's SentenceTransformerEmbeddingFunction loads the model synchronously
    in __init__, which blocks server startup for ~25s. This wrapper defers the
    heavy SentenceTransformer(...) call to the first __call__ (embed), so the
    webapp can boot instantly and load the embedding model lazily in the
    background.
    """

    def __init__(self, model_name: str = "all-MiniLM-L6-v2", device: str = "cpu", **kwargs: Any):
        self.model_name = model_name
        self.device = device
        self.kwargs = kwargs
        self._model: Any = None
        self._lock = threading.Lock()
        self._loaded = threading.Event()

    @property
    def ready(self) -> bool:
        return self._loaded.is_set()

    def _ensure(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer(
                    model_name_or_path=self.model_name,
                    device=self.device,
                    **self.kwargs,
                )
                self._loaded.set()
        return self._model

    def __call__(self, input: Any) -> Any:
        model = self._ensure()
        import numpy as np
        texts = input if isinstance(input, list) else [input]
        embeddings = model.encode(
            texts,
            convert_to_numpy=True,
            normalize_embeddings=bool(self.kwargs.get("normalize_embeddings", False)),
        )
        return [np.array(e, dtype=np.float32) for e in embeddings]

    def embed_query(self, input: str) -> Any:
        """Chroma calls embed_query() for queries (#311)."""
        return self(input)[0] if isinstance(input, str) else self(input)

    @staticmethod
    def name() -> str:
        return "sentence_transformer"


class _EmbeddingCacheWrapper:
    """Cache embedding results by text hash (P2-J5-A). Deterministic per model.

    Wraps a chromadb EmbeddingFunction so repeated chunk/query texts reuse the
    stored embedding instead of re-computing (saves cloud-embedding cost + latency).
    """

    def __init__(self, inner: Any, cache: Any, provider: str, model: str):
        self._inner = inner
        self._cache = cache
        self._provider = provider
        self._model = model
        if hasattr(inner, "name"):
            self.name = inner.name

    def __call__(self, input: Any) -> Any:
        texts = input if isinstance(input, list) else [input]
        if self._cache is None:
            return self._inner(input)
        from brainmarks.caches import stable_hash
        result: List[Any] = []
        for text in texts:
            key = stable_hash(text)
            emb = self._cache.get_embedding(key, self._provider, self._model)
            if emb is None:
                emb = self._inner([text])[0]
                self._cache.set_embedding(key, self._provider, self._model, emb)
            result.append(emb)
        if not isinstance(input, list):
            return result[0]
        return result

    def embed_query(self, input: str) -> Any:
        """Chroma calls embed_query() for queries — forward through the cache (#311)."""
        return self([input])[0] if isinstance(input, str) else self(input)


class VectorStore:
    def __init__(
        self,
        chroma_dir: Union[str, Path],
        collection_name: str = "brainmarks_chunks",
        embedding_model_name: str = "all-MiniLM-L6-v2",
        embedding_provider: str = "local",
        embedding_base_url: Optional[str] = None,
        embedding_api_key: Optional[str] = None,
        cache: Optional[Any] = None,
    ):
        self.chroma_dir = Path(chroma_dir)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name
        self.embedding_model_name = embedding_model_name
        self.embedding_provider = (embedding_provider or "local").lower()

        self._client = chromadb.PersistentClient(path=str(self.chroma_dir))
        raw_fn = self._build_embedding_function(
            provider=self.embedding_provider,
            model_name=self.embedding_model_name,
            base_url=embedding_base_url,
            api_key=embedding_api_key,
        )
        self._embedding_fn = raw_fn
        if cache is not None:
            self._embedding_fn = _EmbeddingCacheWrapper(raw_fn, cache, self.embedding_provider, self.embedding_model_name)
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            embedding_function=cast(Any, self._embedding_fn),
            metadata={"embedding_model": self.embedding_model_name}
        )
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            embedding_function=cast(Any, self._embedding_fn),
            metadata={"embedding_model": self.embedding_model_name}
        )

    @staticmethod
    def _build_embedding_function(
        provider: str,
        model_name: str,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
    ) -> Any:
        """Pick the embedding function for the configured provider.

        'local' → in-process sentence-transformers (no credentials).
        'openai'/'custom' → OpenAI-compatible endpoint (api_base + key).
        'voyage' → VoyageAI endpoint (api_base + key)."""
        provider = (provider or "local").lower()
        if provider in ("openai", "custom"):
            return embedding_functions.OpenAIEmbeddingFunction(
                api_key=api_key or "sk-local",
                api_base=base_url or "http://localhost:11434/v1",
                model_name=model_name,
            )
        if provider == "voyage":
            # VoyageAIEmbeddingFunction has no api_base param; base_url is
            # accepted only for OpenAI-compatible endpoints.
            return embedding_functions.VoyageAIEmbeddingFunction(
                api_key=api_key or "",
                model_name=model_name,
            )
        return _LazySentenceTransformer(
            model_name=model_name,
            # Force CPU for local sentence-transformers: some machines have a GPU
            # whose compute capability the installed PyTorch build doesn't support
            # (e.g. GTX 10-series vs torch CC 7.5+), which makes the model hang on
            # CUDA instead of failing fast (#233). CPU is reliable everywhere.
            device="cpu",
        )

    def add_chunks(self, bookmark_id: str, chunks: List[Dict[str, Any]]) -> List[str]:
        if not chunks:
            return []

        ids = []
        documents = []
        metadatas = []

        for chunk in chunks:
            idx = chunk["chunk_index"]
            doc_id = f"{bookmark_id}_{idx}"
            ids.append(doc_id)
            documents.append(chunk["text"])
            metadatas.append({
                "bookmark_id": bookmark_id,
                "chunk_index": idx,
                "start_char": chunk.get("start_char", 0),
                "end_char": chunk.get("end_char", len(chunk["text"])),
                "title": chunk.get("title") or "",
                "url": chunk.get("url") or "",
                "tags": ",".join(chunk.get("tags") or []),
                "folder_path": chunk.get("folder_path") or "",
                "source_type": chunk.get("source_type") or "",
            })

        # Remove existing chunks for this bookmark first to prevent duplicates
        self.delete_bookmark_chunks(bookmark_id)

        self._collection.add(
            ids=ids,
            documents=documents,
            metadatas=metadatas
        )

        return ids

    def search_chunks(
        self,
        query: str,
        n_results: int = 10,
        bookmark_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        where_clause = {"bookmark_id": bookmark_id} if bookmark_id else None

        results = self._collection.query(
            query_texts=[query],
            n_results=n_results,
            where=cast(Any, where_clause)
        )

        formatted = []
        docs_list = results.get("documents") if results else None
        ids_list = results.get("ids") if results else None
        metas_list = results.get("metadatas") if results else None
        dists_list = results.get("distances") if results else None

        if docs_list and ids_list and len(docs_list) > 0 and docs_list[0]:
            docs = docs_list[0]
            ids = ids_list[0]
            metas = metas_list[0] if (metas_list and metas_list[0]) else [{}] * len(docs)
            distances = dists_list[0] if (dists_list and dists_list[0]) else [0.0] * len(docs)

            for doc_id, text, meta, dist in zip(ids, docs, metas, distances):
                formatted.append({
                    "id": doc_id,
                    "text": text,
                    "bookmark_id": meta.get("bookmark_id") if isinstance(meta, dict) else None,
                    "chunk_index": meta.get("chunk_index") if isinstance(meta, dict) else None,
                    "start_char": meta.get("start_char") if isinstance(meta, dict) else None,
                    "end_char": meta.get("end_char") if isinstance(meta, dict) else None,
                    "title": meta.get("title") if isinstance(meta, dict) else None,
                    "url": meta.get("url") if isinstance(meta, dict) else None,
                    "tags": meta.get("tags") if isinstance(meta, dict) else None,
                    "folder_path": meta.get("folder_path") if isinstance(meta, dict) else None,
                    "source_type": meta.get("source_type") if isinstance(meta, dict) else None,
                    "distance": dist,
                })

        return formatted

    def delete_bookmark_chunks(self, bookmark_id: str) -> None:
        try:
            self._collection.delete(where=cast(Any, {"bookmark_id": bookmark_id}))
        except Exception:
            pass

    def update_bookmark_chunk_tags(self, bookmark_id: str, tags: List[str]) -> int:
        """Update the tags metadata on a bookmark's existing chunks (no re-embedding).

        Returns the number of chunks updated. Used by category re-tag so retrieval
        filters see the new category immediately."""
        tag_str = ",".join(tags or [])
        try:
            existing = self._collection.get(where=cast(Any, {"bookmark_id": bookmark_id}))
        except Exception:
            return 0
        ids = existing.get("ids") or []
        if not ids:
            return 0
        try:
            self._collection.update(
                ids=ids,
                metadatas=[{"tags": tag_str} for _ in ids],
            )
        except Exception:
            return 0
        return len(ids)

    @property
    def embedding_ready(self) -> bool:
        """Whether the local embedding model has finished loading (#311)."""
        fn = self._embedding_fn
        while hasattr(fn, "_inner") and fn._inner is not None:
            fn = fn._inner
        if isinstance(fn, _LazySentenceTransformer):
            return fn.ready
        return True

    def count(self) -> int:
        """Number of chunk vectors in the index (live, not cached)."""
        try:
            return self._collection.count()
        except Exception:
            return 0

    def indexed_bookmark_count(self) -> int:
        """Number of DISTINCT bookmarks that currently have vectors in the index.

        Chunk ids encode `{bookmark_id}_{idx}`, so distinct bookmarks derive from
        the id set. This is the honest "indexed" number — 0 after a clear, even
        though SQLite bookmarks remain `active` (#index-stats honesty).
        """
        try:
            ids = self._collection.get(include=[])["ids"] or []
            return len({i.rsplit("_", 1)[0] for i in ids})
        except Exception:
            return 0

    def clear_all(self) -> None:
        try:
            self._client.delete_collection(self.collection_name)
        except Exception:
            pass
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            embedding_function=cast(Any, self._embedding_fn),
            metadata={"embedding_model": self.embedding_model_name}
        )

    @staticmethod
    def check_embedding_model_swap(current_model: str, stored_model: Optional[str]) -> bool:
        if stored_model is None:
            return False
        return current_model.strip().lower() != stored_model.strip().lower()
