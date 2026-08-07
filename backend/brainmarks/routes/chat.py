from typing import Optional
import logging
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from brainmarks.agent.graph import run_agent, stream_agent_events, friendly_error_message
from brainmarks.routes.search import SearchFilters, filters_to_dict


router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatRequest(BaseModel):
    query: str
    stream: bool = False
    thread_id: Optional[str] = None
    filters: Optional[SearchFilters] = None


@router.post("", response_model=dict)
async def chat_endpoint(payload: ChatRequest, request: Request):
    settings = getattr(request.app.state, "settings", None)
    retriever = getattr(request.app.state, "retriever", None)
    memory = getattr(request.app.state, "memory", None)
    external_tools = getattr(request.app.state, "external_tools", None)
    tool_policies = getattr(settings, "tool_policies", None) or {}
    tool_registry = getattr(request.app.state, "tool_registry", None)
    data_dir = getattr(settings, "data_dir", None)
    sqlite_store = getattr(request.app.state, "sqlite_store", None)

    if not payload.query or not payload.query.strip():
        raise HTTPException(status_code=400, detail="Query string cannot be empty")

    filters = filters_to_dict(payload.filters)
    trace_store = getattr(request.app.state, "trace_store", None)
    session_store = getattr(request.app.state, "session_store", None)
    langfuse_exporter = getattr(request.app.state, "langfuse_exporter", None)
    cache_store = getattr(request.app.state, "cache_store", None)
    cache_config = getattr(request.app.state, "cache_config", None)

    if payload.stream:
        return StreamingResponse(
            stream_agent_events(
                query=payload.query,
                settings=settings,
                retriever=retriever,
                thread_id=payload.thread_id,
                filters=filters,
                memory=memory,
                external_tools=external_tools,
                tool_policies=tool_policies,
                tool_registry=tool_registry,
                data_dir=data_dir,
                sqlite_store=sqlite_store,
                trace_store=trace_store,
                session_store=session_store,
                guardrail_store=getattr(request.app.state, "guardrail_store", None),
                eval_store=getattr(request.app.state, "eval_store", None),
                langfuse_exporter=langfuse_exporter,
                cache_store=cache_store,
                cache_config=cache_config,
            ),
            media_type="text/event-stream"
        )
    else:
        try:
            result = await run_agent(
                query=payload.query,
                settings=settings,
                retriever=retriever,
                thread_id=payload.thread_id,
                filters=filters,
                memory=memory,
                external_tools=external_tools,
                tool_policies=tool_policies,
                tool_registry=tool_registry,
                data_dir=data_dir,
                sqlite_store=sqlite_store
            )
            return result
        except Exception as e:
            logging.getLogger(__name__).exception("chat request failed")
            raise HTTPException(status_code=500, detail=friendly_error_message(e)["error"])
