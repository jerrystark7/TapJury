"""Live event journal contract for TapJury realtime views (owned by TJLead).

See docs/contracts-live.md section 3. The runner (TJCore, via LiveJournal)
appends filtered, redacted, real execution events to
``<run_dir>/live/events.jsonl``; the local web service (TJLead, tapjury/server)
streams them over SSE; the live page (TJWeb, web/live) renders them.

Events never contain raw model output or thinking — only visible action
descriptions, geometry captured at the real execution position, frame paths
and verdict summaries.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from tapjury.shared.paths import utc_now

LIVE_SCHEMA_VERSION = 1
DEFAULT_SERVER_HOST = "127.0.0.1"
DEFAULT_SERVER_PORT = 8790
# Fixed per-user color tokens shared by the live page and the report page
# (assigned by user order in the plan; CSS defines the actual colors).
USER_COLOR_TOKENS = ("c1", "c2", "c3", "c4", "c5")
LIVE_EVENT_TYPES = (
    "run_started",
    "case_started",
    "status",
    "observation",
    "action",
    "verdict",
    "run_finished",
)
STATUS_STATES = ("thinking", "waiting", "acting", "blocked", "done", "stopped", "error")


def live_dir(run_dir: Path | str) -> Path:
    return Path(run_dir) / "live"


def live_events_path(run_dir: Path | str) -> Path:
    return live_dir(run_dir) / "events.jsonl"


def read_events(run_dir: Path | str, since: int = 0) -> list[dict[str, Any]]:
    """Read live events with seq > since; tolerate a partially written tail."""
    path = live_events_path(run_dir)
    events: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if (
                    isinstance(event, dict)
                    and isinstance(event.get("seq"), int)
                    and not isinstance(event.get("seq"), bool)
                    and event["seq"] > since
                ):
                    events.append(event)
    except OSError:
        return []
    return events


class LiveJournal:
    """Append-only, flushed JSONL journal at ``<run_dir>/live/events.jsonl``."""

    def __init__(self, run_dir: Path | str, run_id: str) -> None:
        self.run_dir = Path(run_dir)
        self.run_id = run_id
        self.path = live_events_path(self.run_dir)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        existing = read_events(self.run_dir, 0)
        self._seq = int(existing[-1]["seq"]) if existing else 0
        self._fh = self.path.open("a", encoding="utf-8")

    @property
    def last_seq(self) -> int:
        with self._lock:
            return self._seq

    def emit(
        self,
        event_type: str,
        *,
        case_id: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if event_type not in LIVE_EVENT_TYPES:
            raise ValueError(f"unknown live event type: {event_type!r}")
        with self._lock:
            self._seq += 1
            event: dict[str, Any] = {
                "schema_version": LIVE_SCHEMA_VERSION,
                "seq": self._seq,
                "ts": utc_now(),
                "run_id": self.run_id,
                "case_id": case_id,
                "type": event_type,
                "data": dict(data or {}),
            }
            if self._fh is not None:
                self._fh.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
                self._fh.flush()
            return event

    def close(self) -> None:
        with self._lock:
            if self._fh is not None:
                try:
                    self._fh.close()
                finally:
                    self._fh = None
