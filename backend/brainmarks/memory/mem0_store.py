"""Mem0-backed conversational memory store (opt-in via MEMORY_BACKEND=mem0).

Same async interface as LocalMemory: init_db / add / search / recent /
delete / clear / close. Mem0 adds LLM-based fact extraction, de-duplication
and memory updates on add().

Privacy: MEM0_TELEMETRY=False disables mem0's telemetry; embeddings and the
LLM use the same local/configured endpoints as the rest of BrainMarks.
"""

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

# Telemetry must be disabled before mem0's module-level state is touched.
os.environ.setdefault("MEM0_TELEMETRY", "False")


class Mem0Memory:
    def __init__(
        self,
        data_dir: Path,
        llm_provider: str = "openai",
        llm_model: Optional[str] = None,
        llm_base_url: Optional[str] = None,
        llm_api_key: Optional[str] = None,
        embedding_model: str = "all-MiniLM-L6-v2",
        user_id: str = "default",
    ):
        from mem0 import AsyncMemory
        from mem0.configs.base import EmbedderConfig, LlmConfig, MemoryConfig, VectorStoreConfig

        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.user_id = user_id

        # mem0 recognizes a specific set of LLM providers; 'custom' and other
        # BrainMarks aliases are OpenAI-compatible, so route them through mem0's
        # openai provider with the configured base URL.
        mem0_providers = {
            "anthropic", "aws_bedrock", "azure_openai", "deepseek", "gemini",
            "groq", "langchain", "litellm", "lmstudio", "minimax", "ollama",
            "openai", "sarvam", "together", "vllm", "xai",
        }
        provider = llm_provider.lower()
        if provider not in mem0_providers:
            provider = "openai"

        llm_config = {
            "model": llm_model or "deepseek-v4-flash",
            "openai_base_url": llm_base_url,
            "api_key": llm_api_key or "sk-local",
        }
        cfg = MemoryConfig(
            vector_store=VectorStoreConfig(
                provider="chroma",
                config={"collection_name": "mem0_memories", "path": str(self.data_dir / "chroma")},
            ),
            llm=LlmConfig(provider=provider, config=llm_config),
            embedder=EmbedderConfig(provider="huggingface", config={"model": embedding_model}),
        )
        self._mem = AsyncMemory(config=cfg)

    async def init_db(self) -> None:
        # Chroma + mem0 create their own storage lazily; nothing to do.
        return None

    async def close(self) -> None:
        # mem0's AsyncMemory has no explicit close; the underlying clients
        # (chromadb, httpx) are process-scoped.
        return None

    async def add(self, text: str) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        result = await self._mem.add(text, user_id=self.user_id)
        results = result.get("results") or []
        if not results:
            return "mem0"
        return results[0].get("id", "mem0")

    async def search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        result = await self._mem.search(query, top_k=top_k, filters={"user_id": self.user_id})
        out = []
        for item in result.get("results") or []:
            out.append(
                {
                    "id": item.get("id", ""),
                    "text": item.get("memory", ""),
                    "created_at": item.get("created_at"),
                }
            )
        return out

    async def recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        result = await self._mem.get_all(top_k=limit, filters={"user_id": self.user_id})
        out = []
        for item in result.get("results") or []:
            out.append(
                {
                    "id": item.get("id", ""),
                    "text": item.get("memory", ""),
                    "created_at": item.get("created_at"),
                }
            )
        return out

    async def delete(self, mem_id: str) -> bool:
        try:
            await self._mem.delete(mem_id)
            return True
        except Exception:
            return False

    async def clear(self) -> int:
        before = await self.recent(limit=100000)
        await self._mem.reset()
        return len(before)
