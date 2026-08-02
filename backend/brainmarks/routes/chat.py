from typing import Optional
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from brainmarks.agent.graph import run_agent, stream_agent_events


router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatRequest(BaseModel):
    query: str
    stream: bool = False
    thread_id: Optional[str] = None


@router.post("", response_model=dict)
async def chat_endpoint(payload: ChatRequest, request: Request):
    settings = getattr(request.app.state, "settings", None)
    retriever = getattr(request.app.state, "retriever", None)

    if not payload.query or not payload.query.strip():
        raise HTTPException(status_code=400, detail="Query string cannot be empty")

    if payload.stream:
        return StreamingResponse(
            stream_agent_events(
                query=payload.query,
                settings=settings,
                retriever=retriever,
                thread_id=payload.thread_id
            ),
            media_type="text/event-stream"
        )
    else:
        try:
            result = await run_agent(
                query=payload.query,
                settings=settings,
                retriever=retriever,
                thread_id=payload.thread_id
            )
            return result
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
