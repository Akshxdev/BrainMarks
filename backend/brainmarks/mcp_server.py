"""MCP server exposing BrainMarks' tool surface over stdio and Streamable HTTP.

Tools wrap the SAME code paths the LangGraph agent uses (retrieve, memory
store, sqlite CRUD, ingestion pipeline) — no re-implementation.
"""
from typing import List, Optional, Dict, Any

from fastmcp import FastMCP

from brainmarks.retrieval.hybrid import HybridRetriever
from brainmarks.retrieval.retriever import retrieve
from brainmarks.memory.store import LocalMemory
from brainmarks.memory.tools import SOURCE_DELIMITER
from brainmarks.db.sqlite import SQLiteStore
from brainmarks.pipeline.ingest import IngestionPipeline

MCP_TOOL_DESCRIPTIONS = {
    "search_bookmarks": "Search saved bookmarks and documents using hybrid vector and BM25 search.",
    "query_memory": "Search conversational memory for facts and preferences from past conversations.",
    "remember": "Save a fact or preference about the user into memory. Never pass retrieved page content.",
    "list_sources": "List all bookmarked sources in the library.",
    "add_source": "Add a URL to the library and ingest it (fetch, extract, chunk, embed).",
    "delete_source": "Remove a source (and its vectors) from the library by URL.",
    "list_documents": "List uploaded documents (source_type=document).",
    "add_document": "Add a document from text content into the library (stored locally).",
}


def create_mcp_server(
    retriever: Optional[HybridRetriever] = None,
    sqlite_store: Optional[SQLiteStore] = None,
    memory: Optional[Any] = None,
    pipeline: Optional[IngestionPipeline] = None,
) -> FastMCP:
    mcp = FastMCP("BrainMarks")

    @mcp.tool(description=MCP_TOOL_DESCRIPTIONS["search_bookmarks"])
    async def search_bookmarks(query: str, top_k: int = 5) -> str:
        if retriever is None:
            return "Error: Bookmark retriever is not initialized."
        try:
            results = await retrieve(query=query, retriever=retriever, top_k=top_k, dedupe_by_parent=True)
            if not results:
                return f"No relevant bookmarks found for query: '{query}'."
            return "\n\n".join(
                f"Title: {r.get('title') or 'Untitled'}\nURL: {r.get('url') or ''}\n{r.get('text') or ''}"
                for r in results
            )
        except Exception as e:
            return f"Error executing search_bookmarks: {e}"

    @mcp.tool(description=MCP_TOOL_DESCRIPTIONS["query_memory"])
    async def query_memory(query: str) -> str:
        if memory is None:
            return "Error: Memory is not enabled."
        try:
            results = await memory.search(query, top_k=5)
            if not results:
                return "No memories found."
            return "\n".join(f"- {r['text']}" for r in results)
        except Exception as e:
            return f"Error querying memory: {e}"

    @mcp.tool(description=MCP_TOOL_DESCRIPTIONS["remember"])
    async def remember(text: str) -> str:
        if memory is None:
            return "Error: Memory is not enabled."
        text = (text or "").strip()
        if not text:
            return "Error: Empty memory text."
        if SOURCE_DELIMITER in text:
            return "Error: Refusing to store retrieved source content in memory (privacy boundary)."
        try:
            mem_id = await memory.add(text)
            return f"Remembered ({mem_id[:8]}…)."
        except Exception as e:
            return f"Error saving memory: {e}"

    @mcp.tool(description=MCP_TOOL_DESCRIPTIONS["list_sources"])
    async def list_sources() -> str:
        if sqlite_store is None:
            return "Error: Database store not initialized."
        try:
            bookmarks = await sqlite_store.list_bookmarks(limit=500)
            if not bookmarks:
                return "No sources yet."
            return "\n".join(
                f"- {b.get('title') or b.get('url')} ({b.get('status')})"
                for b in bookmarks if b.get("source_type") != "document"
            )
        except Exception as e:
            return f"Error listing sources: {e}"

    @mcp.tool(description=MCP_TOOL_DESCRIPTIONS["add_source"])
    async def add_source(url: str, title: Optional[str] = None) -> str:
        if pipeline is None:
            return "Error: Ingestion pipeline not initialized."
        try:
            bm = await pipeline.ingest_url(url=url, title=title, source_type="bookmark")
            return f"Ingested {bm.get('title') or url} — status: {bm.get('status')}."
        except Exception as e:
            return f"Error adding source: {e}"

    @mcp.tool(description=MCP_TOOL_DESCRIPTIONS["delete_source"])
    async def delete_source(url: str) -> str:
        if sqlite_store is None:
            return "Error: Database store not initialized."
        try:
            bm = await sqlite_store.get_bookmark_by_url(url)
            if not bm:
                return f"No source found for {url}."
            await sqlite_store.delete_bookmark(bm["id"])
            return f"Deleted source: {url}"
        except Exception as e:
            return f"Error deleting source: {e}"

    @mcp.tool(description=MCP_TOOL_DESCRIPTIONS["list_documents"])
    async def list_documents() -> str:
        if sqlite_store is None:
            return "Error: Database store not initialized."
        try:
            bookmarks = await sqlite_store.list_bookmarks(limit=500)
            docs = [b for b in bookmarks if b.get("source_type") == "document"]
            if not docs:
                return "No documents yet."
            return "\n".join(
                f"- {b.get('title')} ({b.get('status')})"
                for b in docs
            )
        except Exception as e:
            return f"Error listing documents: {e}"

    @mcp.tool(description=MCP_TOOL_DESCRIPTIONS["add_document"])
    async def add_document(title: str, text: str) -> str:
        if pipeline is None:
            return "Error: Ingestion pipeline not initialized."
        try:
            import uuid
            url = f"doc://{uuid.uuid4().hex[:8]}"
            bm = await pipeline.ingest_text(url=url, title=title or "Untitled", text=text, source_type="document")
            return f"Added document '{bm.get('title')}' — status: {bm.get('status')}."
        except Exception as e:
            return f"Error adding document: {e}"

    return mcp
