import pytest
import pytest_asyncio
from unittest.mock import patch, AsyncMock, MagicMock

from brainmarks.permissions import is_mutating, default_decision, check_permission, PENDING_APPROVAL_MESSAGE, USER_DENIED
from brainmarks.agent.graph import build_agent_graph, apply_permissions
from brainmarks.config import Settings


def test_mutating_classification():
    assert is_mutating("remember")
    assert is_mutating("delete_source")
    assert is_mutating("clear_memory")
    assert is_mutating("mcp__files__write_file")
    assert not is_mutating("search_bookmarks")
    assert not is_mutating("query_memory")
    assert not is_mutating("fetch_page")


def test_default_decision_and_policies():
    assert default_decision("remember") == "ask"
    assert default_decision("search_bookmarks") == "allow"
    # policy override wins
    assert check_permission("remember", {"remember": "deny"}) == "deny"
    assert check_permission("remember", {"remember": "allow"}) == "allow"
    assert check_permission("remember", {}) == "ask"
    # external wildcard
    assert check_permission("mcp__srv__write", {"mcp__*": "deny"}) == "deny"
    assert check_permission("mcp__srv__write", {}) == "ask"


async def _make_gated_tools():
    from langchain_core.tools import tool

    @tool
    async def remember(text: str) -> str:
        """Save a fact."""
        return "saved"

    @tool
    async def search_bookmarks(query: str) -> str:
        """Search."""
        return "results"

    holder = {"policies": {}, "thread_id": "t1", "pending": None}
    registry = {}
    tools = apply_permissions([remember, search_bookmarks], holder, registry=registry)
    return tools, holder, registry


@pytest.mark.asyncio
async def test_read_only_auto_runs():
    tools, holder, registry = await _make_gated_tools()
    search = next(t for t in tools if t.name == "search_bookmarks")
    res = await search.ainvoke({"query": "x"})
    assert res == "results"


@pytest.mark.asyncio
async def test_mutating_ask_interrupts_and_allow_runs():
    tools, holder, registry = await _make_gated_tools()
    remember = next(t for t in tools if t.name == "remember")

    # default ask -> interrupt (no side effect)
    res = await remember.ainvoke({"text": "hello"})
    assert PENDING_APPROVAL_MESSAGE in res
    assert "NOT been executed" in res  # #254: the agent must know it's pending, not done
    assert holder["pending"]["tool"] == "remember"
    assert holder["pending"]["args"] == {"text": "hello"}
    assert holder["pending"]["thread_id"] == "t1"

    # approved run via registry
    approved = await registry["remember"].ainvoke({"text": "hello"})
    assert approved == "saved"


@pytest.mark.asyncio
async def test_mutating_deny_returns_user_denied():
    tools, holder, registry = await _make_gated_tools()
    holder["policies"] = {"remember": "deny"}
    remember = next(t for t in tools if t.name == "remember")
    res = await remember.ainvoke({"text": "hello"})
    assert res == USER_DENIED
    assert holder["pending"] is None


@pytest.mark.asyncio
async def test_approve_route_allow_and_deny():
    from fastapi.testclient import TestClient
    from brainmarks.main import create_app
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        settings = Settings(data_dir=__import__("pathlib").Path(td), privacy_mode="strict", access_token="tok")
        with patch("brainmarks.main.VectorStore") as MockVector:
            MockVector.return_value._embedding_fn = None
            app = create_app(settings)

        # register a fake mutating tool in the registry
        from langchain_core.tools import tool
        fake_tool = tool(lambda: "side-effect-done", description="fake")
        fake_tool.name = "remember"
        app.state.tool_registry["remember"] = fake_tool

        client = TestClient(app)
        with client:
            client.headers.update({"Host": "127.0.0.1:8008"})
            deny = client.post("/api/approve", json={"tool": "remember", "args": {}, "decision": "deny"})
            assert deny.status_code == 200
            assert deny.json()["status"] == "denied"

            allow = client.post("/api/approve", json={"tool": "remember", "args": {}, "decision": "allow"})
            assert allow.status_code == 200
            assert allow.json()["status"] == "executed"

            notfound = client.post("/api/approve", json={"tool": "nope", "args": {}, "decision": "allow"})
            assert notfound.status_code == 404
