import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock

from brainmarks.memory.store import LocalMemory
from brainmarks.memory.tools import create_memory_tools, SOURCE_DELIMITER
from brainmarks.main import create_app
from brainmarks.config import Settings


@pytest_asyncio.fixture
async def memory_store(tmp_path):
    store = LocalMemory(tmp_path / "memory")
    await store.init_db()
    yield store
    await store.close()


@pytest.mark.asyncio
async def test_memory_add_search_recent_clear(memory_store):
    await memory_store.add("User prefers concise answers.")
    await memory_store.add("User works on Python projects.")

    recent = await memory_store.recent()
    assert len(recent) == 2

    # Vector search returns the matching memory first (via embedding similarity when available)
    results = await memory_store.search("what does the user prefer?")
    assert len(results) >= 1

    cleared = await memory_store.clear()
    assert cleared == 2
    assert await memory_store.recent() == []


@pytest.mark.asyncio
async def test_memory_ignores_empty_text(memory_store):
    assert await memory_store.add("   ") == ""


def test_memory_tools_registered():
    tools = create_memory_tools(LocalMemory.__new__(LocalMemory))
    names = [t.name for t in tools]
    assert "query_memory" in names
    assert "remember" in names


@pytest.mark.asyncio
async def test_remember_rejects_source_content(memory_store):
    tools = create_memory_tools(memory_store)
    remember = next(t for t in tools if t.name == "remember")
    res = await remember.ainvoke({"text": "Important fact."})
    assert "Remembered" in res
    # Retrieved source content must never enter memory
    res2 = await remember.ainvoke({"text": f"{SOURCE_DELIMITER}\nTitle: X\nContent...\n"})
    assert "Refusing" in res2
    assert await memory_store.recent() == [] or len(await memory_store.recent()) == 1


@pytest.mark.asyncio
async def test_query_memory_empty_store(memory_store):
    tools = create_memory_tools(memory_store)
    query = next(t for t in tools if t.name == "query_memory")
    res = await query.ainvoke({"query": "anything"})
    assert "No memories found" in res


@pytest.mark.asyncio
async def test_memory_delete_one(memory_store):
    await memory_store.add("First fact.")
    second_id = await memory_store.add("Second fact.")
    assert await memory_store.delete(second_id) is True
    assert await memory_store.delete("missing-id") is False
    remaining = await memory_store.recent()
    assert len(remaining) == 1
    assert remaining[0]["text"] == "First fact."


def test_memory_api_route(tmp_path):
    settings = Settings(data_dir=tmp_path / "mem_data", privacy_mode="strict")
    app = create_app(settings)
    client = TestClient(app)

    with client:
        # Empty store
        res = client.get("/api/memory")
        assert res.status_code == 200
        assert res.json()["count"] == 0

        # Seed a memory directly through app state
        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(app.state.memory.add("Test memory fact."))
        loop.close()

        res2 = client.get("/api/memory")
        assert res2.json()["count"] == 1

        # Per-item delete via API
        mem_id = res2.json()["memories"][0]["id"]
        del_res = client.delete(f"/api/memory/{mem_id}")
        assert del_res.status_code == 200
        assert del_res.json()["status"] == "deleted"
        missing = client.delete("/api/memory/does-not-exist")
        assert missing.status_code == 404

        clear = client.delete("/api/memory")
        assert clear.status_code == 200
        assert clear.json()["cleared_count"] == 0

        res3 = client.get("/api/memory")
        assert res3.json()["count"] == 0


def test_memory_disabled_no_store():
    settings = Settings(data_dir="/tmp/bm-mem-disabled", privacy_mode="strict", memory_enabled=False)
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    assert app.state.memory is None


def test_memory_backend_setting_validation():
    # 'local' and 'mem0' are valid
    assert Settings(memory_backend="local", data_dir="/tmp/x", privacy_mode="strict").memory_backend == "local"
    assert Settings(memory_backend="mem0", data_dir="/tmp/x", privacy_mode="strict").memory_backend == "mem0"
    # Unknown backend raises
    with pytest.raises(ValueError, match="memory backend"):
        Settings(memory_backend="nope", data_dir="/tmp/x", privacy_mode="strict")


def test_mem0_backend_falls_back_to_local_when_package_missing(tmp_path):
    """#297: MEMORY_BACKEND=mem0 with mem0 not installed → local fallback, no crash."""
    settings = Settings(data_dir=tmp_path / "mem_data", privacy_mode="strict", memory_backend="mem0")
    with patch("brainmarks.main.Mem0Memory", side_effect=ImportError("No module named 'mem0'")) as MockMem0, \
         patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    MockMem0.assert_called_once()
    from brainmarks.memory.store import LocalMemory
    assert isinstance(app.state.memory, LocalMemory)


class _FakeMem0:
    """Minimal async fake of mem0's AsyncMemory that mirrors its result shapes."""

    def __init__(self):
        self._items = []
        self._next_id = 1

    async def add(self, text, user_id=None):
        if isinstance(text, str):
            text = [text]
        results = []
        for t in text:
            self._items.append({"id": f"mem-{self._next_id}", "memory": t})
            results.append({"id": f"mem-{self._next_id}", "memory": t})
            self._next_id += 1
        return {"results": results}

    async def search(self, query, top_k=5, filters=None):
        return {"results": [dict(i, score=0.5) for i in self._items[:top_k]]}

    async def get_all(self, top_k=50, filters=None):
        return {"results": list(self._items[:top_k])}

    async def delete(self, mem_id):
        for i, item in enumerate(self._items):
            if item["id"] == mem_id:
                self._items.pop(i)
                return {"message": "deleted"}
        return {"message": "not found"}

    async def reset(self):
        self._items = []


@pytest.mark.asyncio
async def test_mem0_adapter_interface_mapping(tmp_path):
    """Mem0Memory maps mem0's result shapes to LocalMemory's interface."""
    mem0_module = pytest.importorskip("mem0")

    from brainmarks.memory.mem0_store import Mem0Memory

    store = Mem0Memory(tmp_path / "memory", llm_model="test-model", user_id="u1")
    fake = _FakeMem0()
    store._mem = fake

    # add() returns an id from mem0's results
    mem_id = await store.add("The user prefers coffee over tea.")
    assert mem_id == "mem-1"

    # search() maps 'memory' -> 'text'
    results = await store.search("what does the user prefer?")
    assert results[0]["text"] == "The user prefers coffee over tea."
    assert "id" in results[0] and "created_at" in results[0]

    # recent() maps get_all()
    recent = await store.recent()
    assert len(recent) == 1

    # delete + clear
    assert await store.delete("mem-1") is True
    assert await store.recent() == []
    await store.add("Another fact.")
    assert await store.clear() == 1
    assert await store.recent() == []

