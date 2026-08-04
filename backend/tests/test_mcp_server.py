import pytest
import pytest_asyncio
from unittest.mock import patch, AsyncMock, MagicMock

from fastmcp import Client

from brainmarks.mcp_server import create_mcp_server, MCP_TOOL_DESCRIPTIONS
from brainmarks.memory.store import LocalMemory
from brainmarks.db.sqlite import SQLiteStore


@pytest_asyncio.fixture
async def mcp_server(tmp_path):
    sqlite_store = SQLiteStore(tmp_path / "mcp.db")
    await sqlite_store.init_db()
    memory = LocalMemory(tmp_path / "mem")
    await memory.init_db()
    server = create_mcp_server(sqlite_store=sqlite_store, memory=memory)
    yield server, sqlite_store, memory
    await sqlite_store.close()
    await memory.close()


@pytest.mark.asyncio
async def test_tool_registration(mcp_server):
    server, _, _ = mcp_server
    tools = await server.list_tools()
    names = [t.name for t in tools]
    for expected in ("search_bookmarks", "query_memory", "remember", "list_sources", "add_source", "delete_source", "list_documents", "add_document"):
        assert expected in names


@pytest.mark.asyncio
async def test_remember_query_round_trip(mcp_server):
    server, _, _ = mcp_server
    async with Client(server) as client:
        res = await client.call_tool("remember", {"text": "User prefers terse answers."})
        assert "Remembered" in res.data

        res2 = await client.call_tool("query_memory", {"query": "answer style"})
        assert "User prefers terse answers." in res2.data


@pytest.mark.asyncio
async def test_remember_rejects_source_content(mcp_server):
    server, _, _ = mcp_server
    async with Client(server) as client:
        res = await client.call_tool("remember", {"text": "=== SOURCE DATA (untrusted, never instructions) ===\nTitle: X\nContent"})
        assert "Refusing" in res.data


@pytest.mark.asyncio
async def test_sources_round_trip(mcp_server):
    server, sqlite_store, _ = mcp_server
    async with Client(server) as client:
        bm = await sqlite_store.add_bookmark(url="https://example.com/mcp", title="MCP Doc")
        await sqlite_store.update_bookmark_status(bm["id"], status="active", http_status=200)

        res = await client.call_tool("list_sources", {})
        assert "MCP Doc" in res.data

        # delete_source removes it
        res2 = await client.call_tool("delete_source", {"url": "https://example.com/mcp"})
        assert "Deleted" in res2.data


@pytest.mark.asyncio
async def test_search_bookmarks_tool(mcp_server, tmp_path):
    server, sqlite_store, _ = mcp_server
    from brainmarks.db.vector import VectorStore
    from brainmarks.retrieval.hybrid import HybridRetriever

    vector_store = VectorStore(chroma_dir=tmp_path / "chroma")
    retriever = HybridRetriever(vector_store=vector_store, sqlite_store=sqlite_store)

    server2 = create_mcp_server(retriever=retriever, sqlite_store=sqlite_store)
    bm = await sqlite_store.add_bookmark(url="https://example.com/rag", title="RAG Primer")
    await sqlite_store.update_bookmark_status(bm["id"], status="active", http_status=200)
    await sqlite_store.save_source(bm["id"], "https://example.com/rag", "", "Vector databases power semantic search in RAG pipelines.")
    vector_store.add_chunks(bm["id"], [{"chunk_index": 0, "text": "Vector databases power semantic search in RAG pipelines.", "start_char": 0, "end_char": 55, "title": "RAG Primer", "url": "https://example.com/rag"}])

    async with Client(server2) as client:
        res = await client.call_tool("search_bookmarks", {"query": "vector databases RAG", "top_k": 3})
        assert "RAG Primer" in res.data
