"""Tool-permission policy (P2-D3): allow / ask / deny per tool.

Read-only tools auto-run; mutating tools default to 'ask' (interrupt for user
approval). Policies persist per tool; external MCP tools are treated as mutating
(side effects).
"""
from typing import Dict, Optional

REQUIRES_APPROVAL = "[REQUIRES_APPROVAL]"
# Human-readable version the agent sees as a tool result. It must make the
# agent understand the action is PENDING — not executed — so it asks the user
# instead of claiming the action already happened (#254).
PENDING_APPROVAL_MESSAGE = (
    "This action requires the user's approval before it runs. It has NOT been "
    "executed yet. Tell the user you'd like to perform it and ask for their "
    "permission — do NOT claim it was done."
)
USER_DENIED = "user denied"

# Local tools with side effects — interrupt for approval by default.
MUTATING_TOOLS = {
    "remember",
    "delete_source",
    "delete_bookmark",
    "clear_memory",
    "add_document",
}


def is_mutating(tool_name: str) -> bool:
    """External MCP tools (mcp__*) are mutating by default; local mutators are enumerated."""
    if tool_name.startswith("mcp__"):
        return True
    return tool_name in MUTATING_TOOLS


def default_decision(tool_name: str) -> str:
    return "ask" if is_mutating(tool_name) else "allow"


def check_permission(tool_name: str, policies: Dict[str, str]) -> str:
    """Resolve a tool's decision: allow / ask / deny."""
    if tool_name in policies:
        return policies[tool_name]
    # External MCP tools share a wildcard policy (mcp__*), e.g. configured in Admin.
    if tool_name.startswith("mcp__") and "mcp__*" in policies:
        return policies["mcp__*"]
    return default_decision(tool_name)
