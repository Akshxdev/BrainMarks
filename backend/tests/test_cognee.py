import pytest
import pytest_asyncio
from unittest.mock import patch

from brainmarks.memory.graph_store import GraphMemory, extract_entities
from brainmarks.config import Settings
from brainmarks.main import create_app


def test_extract_entities_heuristic():
    text = "Alice works with Bob on the Quantum Project at Acme Corp."
    entities = extract_entities(text)
    assert "Alice" in entities
    assert "Bob" in entities
    assert "Quantum Project" in entities
    assert "Acme Corp" in entities


@pytest.mark.asyncio
async def test_graph_memory_add_search_clear(tmp_path):
    mem = GraphMemory(tmp_path / "graph")
    await mem.init_db()
    await mem.add("Alice prefers Python and works on the Vector Project.")
    await mem.add("Bob collaborates with Alice on the Vector Project.")

    results = await mem.search("Alice Vector", top_k=5)
    assert results
    assert any("Vector Project" in r["text"] for r in results)
    assert any("Alice" in r["text"] for r in results)

    assert len(await mem.recent()) == 2
    cleared = await mem.clear()
    assert cleared >= 1
    assert await mem.search("Alice") == []
    await mem.close()


def test_cognee_default_off():
    settings = Settings(privacy_mode="strict")
    assert settings.cognee_enabled is False
    settings_on = Settings(privacy_mode="strict", cognee_enabled=True)
    assert settings_on.cognee_enabled is True


def test_cognee_off_uses_local_memory(tmp_path):
    settings = Settings(data_dir=tmp_path / "off", privacy_mode="strict", cognee_enabled=False)
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    from brainmarks.memory.store import LocalMemory
    assert isinstance(app.state.memory, LocalMemory)
    assert app.state.memory is not None


def test_cognee_on_uses_graph_memory(tmp_path):
    settings = Settings(data_dir=tmp_path / "on", privacy_mode="strict", cognee_enabled=True)
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    from brainmarks.memory.graph_store import GraphMemory
    assert isinstance(app.state.memory, GraphMemory)


def test_admin_config_accepts_cognee_toggle(tmp_path):
    from fastapi.testclient import TestClient
    settings = Settings(data_dir=tmp_path / "adm", privacy_mode="strict")
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)
    client = TestClient(app)

    with client:
        cfg = client.get("/api/admin/config").json()
        assert cfg["cognee_enabled"] is False

        res = client.put("/api/admin/config", json={"cognee_enabled": True})
        assert res.status_code == 200
        assert res.json()["cognee_enabled"] is True

        res2 = client.put("/api/admin/config", json={"cognee_enabled": False})
        assert res2.status_code == 200
        assert res2.json()["cognee_enabled"] is False
