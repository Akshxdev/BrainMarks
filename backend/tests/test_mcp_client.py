import sys
import pytest
import pytest_asyncio
from unittest.mock import patch, AsyncMock, MagicMock

from brainmarks.mcp_client import McpToolRegistry, build_external_tools, _tool_name

SERVER_CODE = """
from fastmcp import FastMCP
m = FastMCP("test-server")
@m.tool()
def echo(text: str) -> str:
    return f"echo:{text}"
@m.tool()
def add(a: int, b: int) -> int:
    return a + b
m.run()
"""


@pytest_asyncio.fixture
async def registry():
    r = McpToolRegistry()
    yield r
    await r.close()


def test_tool_name_prefixing():
    assert _tool_name("My Server", "read_file") == "mcp__my_server__read_file"
    assert _tool_name("a b", "x") == "mcp__a_b__x"
    # two different servers with the same tool name stay distinct
    assert _tool_name("s1", "tool") != _tool_name("s2", "tool")


@pytest.mark.asyncio
async def test_registry_stdio_round_trip(registry):
    server = {"name": "srv", "command": sys.executable, "args": ["-c", SERVER_CODE], "enabled": True}
    tools = await build_external_tools(registry, [server])
    names = {t.name for t in tools}
    assert "mcp__srv__echo" in names
    assert "mcp__srv__add" in names

    echo_tool = next(t for t in tools if t.name == "mcp__srv__echo")
    res = await echo_tool.ainvoke({"arguments": {"text": "hello"}})
    assert "echo:hello" in res

    add_tool = next(t for t in tools if t.name == "mcp__srv__add")
    res2 = await add_tool.ainvoke({"arguments": {"a": 2, "b": 3}})
    assert "5" in res2


@pytest.mark.asyncio
async def test_build_skips_disabled_and_degrades_unreachable(registry):
    enabled = {"name": "on", "command": sys.executable, "args": ["-c", SERVER_CODE], "enabled": True}
    disabled = {"name": "off", "command": sys.executable, "args": ["-c", SERVER_CODE], "enabled": False}
    bad = {"name": "bad", "command": "/nonexistent/binary", "args": [], "enabled": True}

    tools = await build_external_tools(registry, [enabled, disabled, bad])
    names = {t.name for t in tools}
    assert "mcp__on__echo" in names
    assert not any("mcp__off__" in n for n in names)   # disabled excluded
    assert not any("mcp__bad__" in n for n in names)   # unreachable degrades to no tools, no crash


@pytest.mark.asyncio
async def test_external_tools_inject_into_agent_graph():
    from brainmarks.agent.graph import build_agent_graph
    from brainmarks.config import Settings
    from langchain_core.messages import AIMessage
    from langchain_core.tools import tool
    from unittest.mock import MagicMock, AsyncMock

    settings = Settings(privacy_mode="strict")

    @tool
    def external_echo(text: str) -> str:
        """Test external tool."""
        return f"echo:{text}"

    mock_llm = MagicMock()
    mock_llm.bind_tools.return_value = mock_llm
    mock_llm.ainvoke = AsyncMock(return_value=AIMessage(content="ok"))

    graph = build_agent_graph(settings=settings, llm_override=mock_llm, external_tools=[external_echo])
    assert graph is not None
