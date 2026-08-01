import re
from typing import List, Dict, Any, Optional
from rank_bm25 import BM25Okapi


def tokenize(text: str) -> List[str]:
    if not text:
        return []
    return re.findall(r"\w+", text.lower())


class BM25Index:
    def __init__(self):
        self.chunks: List[Dict[str, Any]] = []
        self._bm25: Optional[BM25Okapi] = None

    def index_chunks(self, chunks: List[Dict[str, Any]]) -> None:
        self.chunks = chunks
        if not chunks:
            self._bm25 = None
            return

        corpus = [tokenize(c.get("text", "")) for c in chunks]
        self._bm25 = BM25Okapi(corpus)

    def search(self, query: str, top_k: int = 10) -> List[Dict[str, Any]]:
        if not self._bm25 or not self.chunks:
            return []

        query_tokens = tokenize(query)
        if not query_tokens:
            return []

        scores = self._bm25.get_scores(query_tokens)
        results = []

        for idx, score in enumerate(scores):
            if score > 0:
                chunk_copy = dict(self.chunks[idx])
                chunk_copy["bm25_score"] = float(score)
                results.append(chunk_copy)

        results.sort(key=lambda x: x["bm25_score"], reverse=True)
        return results[:top_k]
