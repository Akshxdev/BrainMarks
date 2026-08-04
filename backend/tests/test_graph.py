import pytest
import asyncio
from fastapi.testclient import TestClient
from unittest.mock import patch

from brainmarks.db.sqlite import SQLiteStore
from brainmarks.routes.graph import MAX_BOOKMARK_NODES


def test_graph_data_endpoint(tmp_path):
    from brainmarks.main import create_app
    from brainmarks.config import Settings
    settings = Settings(data_dir=tmp_path / "gd", privacy_mode="strict", access_token="tok")
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)

    client = TestClient(app)
    with client:
        client.headers.update({"Host": "127.0.0.1:8008"})
        store = app.state.sqlite_store

        bm1 = asyncio.run(store.add_bookmark(url="https://example.com/g1", title="Graph One", folder_path="Dev/Python"))
        asyncio.run(store.update_bookmark_status(bm1["id"], status="active", http_status=200))
        asyncio.run(store.set_bookmark_tags(bm1["id"], ["python", "web"]))

        bm2 = asyncio.run(store.add_bookmark(url="https://example.com/g2", title="Graph Two"))
        asyncio.run(store.update_bookmark_status(bm2["id"], status="active", http_status=200))
        asyncio.run(store.set_bookmark_tags(bm2["id"], ["python"]))

        res = client.get("/api/graph")
        assert res.status_code == 200
        data = res.json()
        nodes = data["nodes"]
        edges = data["edges"]

        types = {n["type"] for n in nodes}
        assert "bookmark" in types
        assert "category" in types
        assert "folder" in types

        # category membership edges (fallback = raw tags when no curated taxonomy)
        has_tag_edges = [e for e in edges if e["type"] == "in_category"]
        assert len(has_tag_edges) >= 3  # python(2) + web(1)
        # folder membership
        assert any(e["type"] == "in_folder" for e in edges)
        # folder hierarchy (Dev/Python -> Dev)
        assert any(e["type"] == "hierarchy" for e in edges)

        assert data["count"]["nodes"] == len(nodes)


def test_graph_uses_curated_taxonomy(tmp_path):
    from brainmarks.main import create_app
    from brainmarks.config import Settings
    settings = Settings(data_dir=tmp_path / "gc2", privacy_mode="strict", access_token="tok")
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)

    client = TestClient(app)
    with client:
        client.headers.update({"Host": "127.0.0.1:8008"})
        store = app.state.sqlite_store
        asyncio.run(store.set_categories(["python"]))

        bm1 = asyncio.run(store.add_bookmark(url="https://example.com/g3", title="Graph Three"))
        asyncio.run(store.update_bookmark_status(bm1["id"], status="active", http_status=200))
        asyncio.run(store.set_bookmark_tags(bm1["id"], ["python"]))

        res = client.get("/api/graph")
        data = res.json()
        labels = {n["label"] for n in data["nodes"] if n["type"] == "category"}
        assert labels == {"python"}
        assert any(e["type"] == "in_category" for e in data["edges"])


def test_graph_caps_bookmark_nodes(tmp_path):
    from brainmarks.main import create_app
    from brainmarks.config import Settings
    settings = Settings(data_dir=tmp_path / "gc", privacy_mode="strict", access_token="tok")
    with patch("brainmarks.main.VectorStore") as MockVector:
        MockVector.return_value._embedding_fn = None
        app = create_app(settings)

    client = TestClient(app)
    with client:
        client.headers.update({"Host": "127.0.0.1:8008"})
        store = app.state.sqlite_store
        n = MAX_BOOKMARK_NODES + 20
        for i in range(n):
            bm = asyncio.run(store.add_bookmark(url=f"https://example.com/cap{i}", title=f"Cap {i}"))
            asyncio.run(store.update_bookmark_status(bm["id"], status="active", http_status=200))

        res = client.get("/api/graph").json()
        bm_nodes = [n for n in res["nodes"] if n["type"] == "bookmark"]
        assert len(bm_nodes) == MAX_BOOKMARK_NODES
