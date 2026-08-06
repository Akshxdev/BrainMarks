"""Named sessions (P2-J7): user-set session names + list + reopen past sessions.

Scope (a) — in-app only: an in-memory store keyed by thread_id records each
conversation's turns (user query + assistant answer). Sessions live for the
running app's lifetime (same as the LangGraph MemorySaver checkpointer) and
are lost on restart — the SQLite checkpointer (scope b) is deferred.

The store operates on the conversation/thread layer, NOT the trace store (J1):
traces remain session-scoped and cleared on session end; sessions persist for
the app lifetime.
"""
import time
from typing import Any, Dict, List, Optional

DEFAULT_NAME_LEN = 48


class SessionStore:
    """In-memory conversation registry: thread_id -> session record."""

    def __init__(self) -> None:
        self._sessions: Dict[str, Dict[str, Any]] = {}

    def record_turn(self, thread_id: str, query: str, answer: str) -> None:
        """Record one user->assistant turn. Creates the session on first use
        (auto-name = first query) and updates it on subsequent turns."""
        if not thread_id:
            return
        now = time.time()
        s = self._sessions.get(thread_id)
        if s is None:
            s = {
                "thread_id": thread_id,
                "name": query[:DEFAULT_NAME_LEN],
                "created_at": now,
                "messages": [],
            }
            self._sessions[thread_id] = s
        s["messages"].append({"role": "user", "text": query})
        if answer.strip():
            s["messages"].append({"role": "assistant", "text": answer})
        s["updated_at"] = now

    def rename(self, thread_id: str, name: str) -> bool:
        name = name.strip()
        if not name or thread_id not in self._sessions:
            return False
        self._sessions[thread_id]["name"] = name[:DEFAULT_NAME_LEN]
        return True

    def get(self, thread_id: str) -> Optional[Dict[str, Any]]:
        s = self._sessions.get(thread_id)
        return self._to_dict(s) if s else None

    def list(self) -> List[Dict[str, Any]]:
        return sorted(
            (self._to_dict(s) for s in self._sessions.values()),
            key=lambda d: d.get("updated_at") or 0,
            reverse=True,
        )

    def _to_dict(self, s: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "thread_id": s["thread_id"],
            "name": s["name"],
            "message_count": len(s["messages"]),
            "created_at": s["created_at"],
            "updated_at": s.get("updated_at", s["created_at"]),
            "messages": s["messages"],
        }
