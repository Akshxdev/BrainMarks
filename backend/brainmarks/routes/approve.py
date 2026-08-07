"""Tool-approval endpoint (P2-D3): execute a mutating tool after user consent."""
from typing import Optional, Dict, Any
import logging

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel

from brainmarks.permissions import USER_DENIED

router = APIRouter(prefix="/api/approve", tags=["approve"])


class ApproveRequest(BaseModel):
    thread_id: Optional[str] = None
    tool: str
    args: Dict[str, Any] = {}
    decision: str = "allow"  # allow | deny
    remember: bool = False   # persist 'allow' policy for this tool


@router.post("", response_model=dict)
async def approve_tool(payload: ApproveRequest, request: Request):
    registry = getattr(request.app.state, "tool_registry", None)
    if not registry or payload.tool not in registry:
        raise HTTPException(status_code=404, detail=f"Tool '{payload.tool}' not found.")

    guardrail_store = getattr(request.app.state, "guardrail_store", None)
    if guardrail_store is not None:
        guardrail_store.record_decision(payload.decision)

    if payload.decision == "deny":
        return {"status": "denied", "tool": payload.tool, "result": USER_DENIED}

    if payload.remember:
        settings = getattr(request.app.state, "settings", None)
        if settings is not None:
            policies = dict(settings.tool_policies)
            policies[payload.tool] = "allow"
            settings.tool_policies = policies
            request.app.state.settings = settings

    tool = registry[payload.tool]
    try:
        result = await tool.ainvoke(payload.args)
        if not isinstance(result, str):
            result = str(result)
        return {"status": "executed", "tool": payload.tool, "result": result}
    except Exception as e:
        logging.getLogger(__name__).exception("approved tool failed")
        return {"status": "error", "tool": payload.tool, "result": f"Error executing {payload.tool}: {e}"}
