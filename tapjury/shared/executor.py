"""Executor contract (owned by TJLead).

TJCore drives an AI user session against this interface. TJWeb implements it
for real Chrome (tapjury/web). The operator's action space is frozen here; see
docs/contracts.md sections 4-6.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from tapjury.shared.models import Case, UserProfile

ACTION_TYPES = (
    "click",
    "fill",
    "select",
    "press_key",
    "wait",
    "open_app",
    "close_app",
    "done",
    "blocked",
)
APP_STATES = ("open", "closed")


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


@dataclass
class Element:
    """An interactive element observed on the real page.

    `id` is observation-local (e.g. "e1") and only valid until the next
    observation; `name` is the visible label / accessible name; `value` is the
    current value of inputs when present.
    """

    id: str
    role: str
    name: str
    value: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "role": self.role, "name": self.name, "value": self.value}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Element:
        return cls(
            id=str(data.get("id", "")),
            role=str(data.get("role", "")),
            name=str(data.get("name", "")),
            value=str(data.get("value", "")),
        )


@dataclass
class Observation:
    """One real view of the product, captured at `step`.

    `text` is the visible page text (already redacted and length-capped).
    `screenshot` is the run-dir-relative PNG path, or None when the app is
    closed / unavailable.
    `viewport` is the real page viewport in CSS pixels ({"width", "height"})
    when the executor can capture it; live views use it to calibrate cursor
    coordinates. Old runs / executors may leave it None.
    """

    step: int
    url: str
    title: str
    app_state: str
    text: str
    elements: list[Element] = field(default_factory=list)
    screenshot: str | None = None
    ts: str = ""
    viewport: dict[str, int] | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "step": self.step,
            "url": self.url,
            "title": self.title,
            "app_state": self.app_state,
            "text": self.text,
            "elements": [element.to_dict() for element in self.elements],
            "screenshot": self.screenshot,
            "ts": self.ts,
        }
        if self.viewport is not None:
            data["viewport"] = self.viewport
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Observation:
        viewport = data.get("viewport")
        if not (
            isinstance(viewport, dict)
            and isinstance(viewport.get("width"), int)
            and isinstance(viewport.get("height"), int)
            and not isinstance(viewport.get("width"), bool)
            and not isinstance(viewport.get("height"), bool)
        ):
            viewport = None
        return cls(
            step=int(data.get("step", 0)),
            url=str(data.get("url", "")),
            title=str(data.get("title", "")),
            app_state=str(data.get("app_state", "open")),
            text=str(data.get("text", "")),
            elements=[Element.from_dict(item) for item in data.get("elements") or []],
            screenshot=data.get("screenshot"),
            ts=str(data.get("ts", "")),
            viewport=viewport,
        )


@dataclass
class Action:
    type: str
    target: str | None = None
    text: str | None = None
    value: str | None = None
    key: str | None = None
    summary: str | None = None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"type": self.type}
        for attr in ("target", "text", "value", "key", "summary", "reason"):
            item = getattr(self, attr)
            if item is not None:
                data[attr] = item
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Action:
        return cls(
            type=str(data.get("type", "")),
            target=data.get("target"),
            text=data.get("text"),
            value=data.get("value"),
            key=data.get("key"),
            summary=data.get("summary"),
            reason=data.get("reason"),
        )

    def validate(self) -> str | None:
        """Return an error message when the action is malformed, else None."""
        if self.type not in ACTION_TYPES:
            return f"unknown action type: {self.type!r}"
        if self.type in ("click", "fill", "select"):
            if not _is_text(self.target):
                return f"{self.type} requires target element id"
        if self.type == "fill" and self.text is None:
            return "fill requires text"
        if self.type == "select" and not _is_text(self.value):
            return "select requires value"
        if self.type == "press_key" and not _is_text(self.key):
            return "press_key requires key"
        if self.type == "blocked" and not _is_text(self.reason):
            return "blocked requires reason"
        return None


@dataclass
class ActionResult:
    """Result of executing one action.

    `observation` is the fresh view captured at the same `step`, whether the
    action succeeded or failed. It is None only when the executor could not
    produce any view (then TJCore treats the session as errored).

    `meta` carries real execution geometry collected at the hit position for
    live views and the interactive report (all optional, CSS pixels relative
    to the page viewport):
      - click:  {"hit": {"x", "y"}, "element_box": {"x", "y", "width", "height"}}
      - fill:   {"focus": {"x", "y"}, "element_box": {...}}
      - select: {"hit": {"x", "y"}, "element_box": {...}}
      - scroll: {"scroll": {"x", "y"}}
      - wait / open_app / close_app / done / blocked: {} or omitted
    Old runners ignore it; old executors omit it (never fabricate positions).
    """

    ok: bool
    observation: Observation | None = None
    error: str | None = None
    meta: dict[str, Any] | None = None


class Session(Protocol):
    """One AI user's isolated session against the real product.

    Concurrency: each session owns its own browser/profile/process state and
    may run in its own thread.
    """

    case_id: str

    def observe(self, step: int) -> Observation:
        """Capture the current real view at `step` without acting."""
        ...

    def act(self, action: Action, step: int) -> ActionResult:
        """Execute `action` and capture the resulting view at `step`.

        - click/fill/select target an element id from the latest observation;
          a stale or unknown target fails with ok=False and a fresh observation.
        - fill replaces the field's whole content with `text` and fires input
          events (supports input, textarea, contenteditable).
        - close_app closes the app page/tab; the resulting observation has
          app_state="closed", empty url/title/text/elements, screenshot=None.
        - open_app opens the entry URL in a new page of the SAME persistent
          profile, so app data (e.g. localStorage) survives close/reopen.
        - wait lets the page settle briefly, then observes.
        - done/blocked perform no UI action; they observe and return ok=True.
        - Every observation with app_state="open" saves a PNG screenshot at
          evidence/<case_id>/step-<step:04d>.png (run-dir-relative path).
        - User-level failures return ok=False with `error`; they do not raise.
        """
        ...

    def stop(self) -> None:
        """Immediately stop issuing UI actions for this session."""
        ...

    def close(self) -> None:
        """Shut down the browser/profile resources of this session."""
        ...


class Executor(Protocol):
    """Creates isolated sessions for cases of one run (thread-safe)."""

    def start_session(self, case: Case, user: UserProfile) -> Session:
        """Prepare the isolated environment for (case, user), apply user.seed
        when present, launch the real product and open target.entry."""
        ...
