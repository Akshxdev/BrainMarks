from typing import List, Dict, Any, Sequence
from typing_extensions import TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from typing import Annotated


class AgentState(TypedDict):
    messages: Annotated[Sequence[BaseMessage], add_messages]
    query: str
    context: List[Dict[str, Any]]
    citations: List[Dict[str, Any]]
    plan: List[str]
    goal: str
    tool_steps: int
