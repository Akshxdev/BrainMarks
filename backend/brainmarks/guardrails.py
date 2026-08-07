"""Guardrail stats (P2-D3): persisted approval-activity counters for the Dashboard
Guardrails tab. Counts tool-permission interrupts and allow/deny decisions."""
import sqlite3
import threading
import time
from pathlib import Path
from typing import Dict


class GuardrailStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS guardrail_stats (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)

    def _incr(self, key: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                "INSERT INTO guardrail_stats (key, value) VALUES (?, '1') "
                "ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + 1",
                (key,),
            )
            conn.execute(
                "INSERT INTO guardrail_stats (key, value) VALUES ('last_activity', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(time.time()),),
            )

    def record_interrupt(self) -> None:
        self._incr("interrupts")

    def record_decision(self, decision: str) -> None:
        if decision == "allow":
            self._incr("approved")
        elif decision == "deny":
            self._incr("denied")

    def stats(self) -> Dict[str, object]:
        with self._conn() as conn:
            def _get(key: str) -> int:
                row = conn.execute("SELECT value FROM guardrail_stats WHERE key=?", (key,)).fetchone()
                try:
                    return int(row["value"]) if row else 0
                except Exception:
                    return 0
            last = conn.execute("SELECT value FROM guardrail_stats WHERE key='last_activity'").fetchone()
        return {
            "interrupts": _get("interrupts"),
            "approved": _get("approved"),
            "denied": _get("denied"),
            "last_activity": float(last["value"]) if last else None,
        }
