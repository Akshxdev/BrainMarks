"""MCP client: external MCP servers' tools join the agent loop (P2-D2).

Connections are lazy and cached per server; unreachable servers degrade
gracefully (tool call returns an error string, the loop never hangs).
"""
import asyncio
import logging
import re
from typing import Any, Dict, List, Optional, Tuple
from contextlib import AsyncExitStack

import httpx

from langchain_core.tools import tool

from mcp import ClientSession
from mcp.client.stdio import stdio_client, StdioServerParameters
from mcp.client.streamable_http import streamable_http_client

logger = logging.getLogger(__name__)


def _tool_name(server_name: str, remote_name: str) -> str:
    """Prefix remote tools to avoid collisions with built-ins: mcp__<server>__<tool>."""
    safe_server = re.sub(r"[^a-zA-Z0-9_-]", "_", server_name).lower()
    return f"mcp__{safe_server}__{remote_name}"


class McpToolRegistry:
    def __init__(self) -> None:
        self._stacks: Dict[str, AsyncExitStack] = {}
        self._sessions: Dict[str, ClientSession] = {}
        self._lock = asyncio.Lock()

    async def connect(self, server: Dict[str, Any]) -> Optional[ClientSession]:
        name = server.get("name", "mcp")
        if name in self._sessions:
            return self._sessions[name]
        async with self._lock:
            if name in self._sessions:
                return self._sessions[name]
            try:
                stack = AsyncExitStack()
                if server.get("url"):
                    headers: Dict[str, str] = {}
                    auth = server.get("auth_token")
                    if auth:
                        headers["Authorization"] = f"Bearer {auth}"
                    client = httpx.AsyncClient(headers=headers) if headers else None
                    read, write, _ = await stack.enter_async_context(
                        streamable_http_client(server["url"], http_client=client)
                    )
                else:
                    params = StdioServerParameters(
                        command=server.get("command") or "",
                        args=server.get("args") or [],
                    )
                    read, write = await stack.enter_async_context(stdio_client(params))
                session = await stack.enter_async_context(ClientSession(read, write))
                await session.initialize()
                self._stacks[name] = stack
                self._sessions[name] = session
                return session
            except Exception as e:
                logger.warning("MCP server '%s' unreachable: %s", name, e)
                return None

    async def list_tools(self, server: Dict[str, Any]) -> List[Tuple[str, str]]:
        session = await self.connect(server)
        if session is None:
            return []
        try:
            result = await session.list_tools()
            return [(t.name, t.description or "") for t in result.tools]
        except Exception as e:
            logger.warning("Failed to list MCP tools for '%s': %s", server.get("name"), e)
            return []

    async def call(self, server: Dict[str, Any], tool_name: str, args: Dict[str, Any]) -> str:
        name = server.get("name", "mcp")
        for attempt in (1, 2):
            try:
                session = await self.connect(server)
                if session is None:
                    return f"Error: MCP server '{name}' is unreachable."
                result = await session.call_tool(tool_name, args)
                return _format_result(result)
            except Exception as e:
                if attempt == 1:
                    await self.reset(name)
                    logger.warning("MCP tool '%s' call failed (retrying): %s", tool_name, e)
                else:
                    return f"Error calling MCP tool '{tool_name}' on '{name}': {e}"
        return f"Error calling MCP tool '{tool_name}' on '{name}'."

    async def reset(self, name: str) -> None:
        stack = self._stacks.pop(name, None)
        session = self._sessions.pop(name, None)
        if stack is not None:
            try:
                await stack.aclose()
            except Exception:
                pass

    async def close(self) -> None:
        for name in list(self._stacks.keys()):
            await self.reset(name)


def _format_result(result: Any) -> str:
    parts = []
    for content in getattr(result, "content", []) or []:
        text = getattr(content, "text", None)
        if text:
            parts.append(text)
        elif getattr(content, "type", None) == "image":
            parts.append("[image]")
    if not parts:
        parts.append(str(result))
    return "\n".join(parts)


def _make_external_tool(
    registry: McpToolRegistry,
    server: Dict[str, Any],
    remote_name: str,
    description: str,
    fn_name: str,
):
    """Factory returning a langchain tool bound to one remote MCP tool (closure-safe)."""

    async def _impl(arguments: dict) -> str:
        """Call an external MCP tool. `arguments` is a JSON object of the tool's arguments."""
        return await registry.call(server, remote_name, arguments or {})

    _impl.__name__ = fn_name
    _impl.__doc__ = description or f"MCP tool '{remote_name}' on '{server.get('name', 'mcp')}'"
    return tool(_impl)


async def build_external_tools(
    registry: McpToolRegistry,
    servers: List[Dict[str, Any]],
) -> List[Any]:
    """Build langchain tools wrapping each enabled server's remote tools (prefixed).

    Unreachable/failed servers degrade to an empty tool set (logged, no hang).
    """
    external: List[Any] = []
    for server in servers:
        if not server.get("enabled", True):
            continue
        name = server.get("name", "mcp")
        try:
            remote_tools = await registry.list_tools(server)
        except Exception:
            remote_tools = []

        for remote_name, desc in remote_tools:
            fn_name = _tool_name(name, remote_name)
            external.append(_make_external_tool(registry, server, remote_name, desc or "", fn_name))
    return external
