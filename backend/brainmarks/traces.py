"""Run traces (P2-J1): session-scoped local observability + Langfuse opt-in export.

Every agent run writes its SSE-level events (plan, reasoning, tool calls +
latencies, tokens, outcome, error) to an in-memory per-session store. Session
end clears them — no retention cap, no clear control, minimal privacy surface
(per spec J1). Langfuse is the DURABLE opt-in: when configured, traces are
also posted to the user's own self-hosted instance and live beyond the session.
Langfuse failure NEVER blocks the base install (degrade gracefully).
"""
import json
import logging
import time
import uuid
from typing import Any, Dict, List, Optional

try:
    from langfuse import Langfuse  # type: ignore
except Exception:
    Langfuse = None  # type: ignore

logger = logging.getLogger(__name__)

# Human-readable labels for the tools a non-expert can understand.
HUMAN_TOOLS = {
    "search_bookmarks": "searched your saved bookmarks",
    "fetch_page": "fetched a page",
    "web_search": "searched the web",
    "query_memory": "checked remembered context",
    "remember": "saved a note",
    "list_bookmarks": "listed your bookmarks",
    "list_web_sources": "listed your web sources",
    "list_documents": "listed your documents",
}


def human_tool(name: str) -> str:
    if name.startswith("mcp__"):
        return "ran an external tool"
    return HUMAN_TOOLS.get(name, f"ran {name}")


class RunTrace:
    """One agent run: the frames observed plus aggregated metrics."""

    def __init__(self, thread_id: str, query: str, run_id: Optional[str] = None):
        self.run_id = run_id or str(uuid.uuid4())
        self.thread_id = thread_id
        self.query = query
        self.started_at = time.time()
        self.ended_at: Optional[float] = None
        self.plan: List[str] = []
        self.goal: str = ""
        self.tools: List[Dict[str, Any]] = []  # {name, started_at, ended_at}
        self.reasoning: List[str] = []
        self.answer: str = ""  # the final assistant message text (P2-J4 dropdown)
        self.tokens_in: int = 0
        self.tokens_out: int = 0
        self.provider: Optional[str] = None
        self.base_url: Optional[str] = None
        self.error: Optional[str] = None
        self.outcome: str = "pending"
        self.live_eval: Optional[Dict[str, Any]] = None  # P2-J6 sampled live scores
        self._tool_stack: Dict[str, float] = {}

    def tool_start(self, name: str) -> None:
        self._tool_stack[name] = time.time()

    def tool_end(self, name: str) -> None:
        start = self._tool_stack.pop(name, None)
        self.tools.append({
            "name": name,
            "latency_ms": round((time.time() - start) * 1000) if start else 0,
        })

    def finish(self, outcome: str = "ok", error: Optional[str] = None) -> None:
        self.ended_at = time.time()
        self.outcome = outcome
        self.error = error

    def latency_ms(self) -> int:
        end = self.ended_at or time.time()
        return round((end - self.started_at) * 1000)

    def summary(self) -> str:
        """A plain-English one-liner: what the agent did, for a human."""
        actions = [human_tool(t["name"]) for t in self.tools]
        seen: List[str] = []
        for a in actions:
            if a not in seen:
                seen.append(a)
        if seen:
            first = seen[0]
            rest = seen[1:]
            what = first + (f", then {', '.join(rest)}" if rest else "")
        else:
            what = "answered directly"
        return f"I {what} to answer your question."

    def to_dict(self) -> Dict[str, Any]:
        return {
            "run_id": self.run_id,
            "thread_id": self.thread_id,
            "query": self.query,
            "goal": self.goal,
            "plan": self.plan,
            "summary": self.summary(),
            "tools": self.tools,
            "answer": self.answer,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "cost_usd": estimate_cost(self.tokens_in, self.tokens_out, provider=self.provider, base_url=self.base_url),
            "latency_ms": self.latency_ms(),
            "outcome": self.outcome,
            "error": self.error,
            "live_eval": self.live_eval,
            "started_at": self.started_at,
        }


class TraceStore:
    """Session-scoped run traces keyed by a unique run id.

    Each agent run (one message in a conversation) gets its own trace so a
    multi-turn thread shows every turn, not just the last (#181). `thread_id`
    is kept as a field so turns of the same conversation can be grouped.
    """

    def __init__(self) -> None:
        self._traces: Dict[str, RunTrace] = {}

    def begin(self, thread_id: str, query: str) -> RunTrace:
        t = RunTrace(thread_id, query)
        self._traces[t.run_id] = t
        return t

    def get(self, run_id: str) -> Optional[RunTrace]:
        return self._traces.get(run_id)

    def list(self) -> List[Dict[str, Any]]:
        return [t.to_dict() for t in self._traces.values()]

    def clear(self) -> int:
        n = len(self._traces)
        self._traces.clear()
        return n

    def end_session(self) -> int:
        """Session end: clear all traces (spec J1 — no retention, no control)."""
        return self.clear()


def estimate_cost(tokens_in: int, tokens_out: int, per_1k_in: float = 0.0005, per_1k_out: float = 0.0015, provider: Optional[str] = None, base_url: Optional[str] = None) -> float:
    """Rough cost estimate in USD (configurable-ish default rates; documented in J2).

    DeepSeek-style rough pricing used as a documented default; a per-provider
    rate table can replace these constants without changing the API.

    Local providers (Ollama, localhost endpoints) are FREE — return 0.0 so the
    UI doesn't show a phantom cost for a local model (#327).
    """
    provider = (provider or "").lower()
    base = (base_url or "").lower()
    if provider == "ollama" or "localhost" in base or "127.0.0.1" in base:
        return 0.0
    return round((tokens_in / 1000) * per_1k_in + (tokens_out / 1000) * per_1k_out, 6)


class LangfuseExporter:
    """Opt-in durable export to a user's own self-hosted Langfuse instance.

    Graceful degradation: any failure is logged and swallowed — session traces
    are never affected by Langfuse availability.
    """

    def __init__(self, host: Optional[str] = None, public_key: Optional[str] = None, secret_key: Optional[str] = None):
        self.enabled = bool(host and public_key and secret_key)
        self.host = host
        self.public_key = public_key
        self.secret_key = secret_key
        self._client: Any = None

    def _get_client(self) -> Optional[Any]:
        if not self.enabled:
            return None
        if self._client is not None:
            return self._client
        try:
            if Langfuse is None:
                raise RuntimeError("langfuse SDK not installed")
            self._client = Langfuse(
                public_key=self.public_key,
                secret_key=self.secret_key,
                host=self.host,
            )
            return self._client
        except Exception as e:
            logger.warning("Langfuse client init failed (traces stay local): %s", e)
            self.enabled = False
            return None

    def export(self, trace: RunTrace) -> None:
        client = self._get_client()
        if client is None:
            return
        try:
            data = trace.to_dict()
            langfuse_trace = client.trace(
                name="brainmarks-run",
                input=data.get("query"),
                session_id=data.get("thread_id"),
                metadata={
                    "goal": data.get("goal"),
                    "plan": data.get("plan"),
                    "outcome": data.get("outcome"),
                    "error": data.get("error"),
                    "tokens_in": data.get("tokens_in"),
                    "tokens_out": data.get("tokens_out"),
                    "cost_usd": data.get("cost_usd"),
                    "latency_ms": data.get("latency_ms"),
                },
            )
            for i, tool in enumerate(data.get("tools") or []):
                langfuse_trace.span(name=tool.get("name", "tool"), metadata={"latency_ms": tool.get("latency_ms")}, start_time=time.time())
            langfuse_trace.update(output={"reasoning": data.get("reasoning"), "result": "ok" if data.get("outcome") == "ok" else "error"})
            client.flush()
        except Exception as e:
            logger.warning("Langfuse export failed (session traces unaffected): %s", e)
