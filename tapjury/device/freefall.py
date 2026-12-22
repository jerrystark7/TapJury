"""Freefall desktop executor skeleton for TapJury (TJDevice, T-010).

Status: SKELETON ONLY. Desktop is ``not_verified``.
-----------------------------------------------------
No real desktop run was executed or verified. On the T-010 machine
(Apple Silicon, macOS 27.2.1) Freefall.app is not installed and the macOS
permissions it needs (Screen Recording + Accessibility in every mode, Input
Monitoring for the stop/takeover tap) are not granted to it. The real
operation layer is Freefall.app (the Swift client) connected to the Python
brain; without a connected app the brain is dry-run only. Full findings, block
evidence and recovery conditions: ``docs/device/freefall.md``.

Upstream pin (inspected 2026-12-22)
-----------------------------------
* Repository: ``walidboulanouar/freefall`` (MIT, release v0.3.0, 2026-12-17).
* Commit: ``67d375713405aab12cea4bc5eadab121d822af71`` (``main`` head,
  2026-12-18, "Background open tells the model the app stays behind; an
  everyday requests bench").
* MCP tools (``src/freefall/mcp/__init__.py``): ``freefall_observe``,
  ``freefall_run_task``, ``freefall_task_status``, ``freefall_tasks``,
  ``freefall_act``, ``freefall_point``, ``freefall_decide``,
  ``freefall_stop``, ``freefall_set_mode``.
* Modes: ``dry-run`` (default, posts nothing), ``background`` (acts in the
  target app through Accessibility; pointer untouched), ``drive`` (real
  mouse/keyboard, needs explicit app consent), ``guide`` (never acts).
* Command grammar has no shell/exec verb; ``freefall_act`` takes validated
  single-step command lines through the safety gate (``src/freefall/safety/
  gate.py``), which keeps sensitive-action confirmations, hard-deny rules and
  Esc-twice / ``freefall_stop`` cancellation. ``freefall_run_task``,
  ``freefall_decide`` and ``freefall_point`` may call a model or pointer
  server, so this adapter never uses them.

What this module actually provides
----------------------------------
* ``probe_freefall_readiness``: read-only local checks (Freefall.app bundle,
  ``readiness.json`` recorded by the app). It never prompts, launches an app,
  captures the screen or edits configuration.
* ``FreefallExecutor``: implements the frozen Executor protocol shape
  (``start_session(case, user)``). It validates the target, then raises
  ``FreefallUnavailableError`` with concrete blockers: the real MCP backend
  is not implemented and no real run has been verified. It never substitutes
  a fake session for real evidence.
* ``FreefallSession``: Session-protocol skeleton driven by a
  ``FreefallBackend`` (the MCP operation layer). A real backend still has to
  bridge the gaps listed in ``docs/device/freefall.md`` (``freefall_observe``
  returns only a JPEG + label/mode/tasks, no text/element table/app state;
  TapJury evidence must be PNG). Unit tests use a clearly labelled fake
  backend; that is NOT real-device evidence.
* ``action_to_freefall_lines``: strict mapping from TapJury actions to
  permitted Freefall single-step command lines. Arbitrary shell is never
  emitted (Freefall has no shell verb and the mapping allow-lists verbs).

Platform declaration: v0.1 Web only is ``tested_in_this_run``; desktop stays
``not_verified`` until real run evidence exists.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from tapjury.shared.executor import ActionResult, Element, Observation
from tapjury.shared.models import Case, Target, UserProfile
from tapjury.shared.paths import RunPaths, utc_now

FREEFALL_UPSTREAM_REPO = "walidboulanouar/freefall"
FREEFALL_PINNED_COMMIT = "67d375713405aab12cea4bc5eadab121d822af71"
FREEFALL_UPSTREAM_VERSION = "0.3.0"

FREEFALL_MCP_TOOLS = (
    "freefall_observe",
    "freefall_run_task",
    "freefall_task_status",
    "freefall_tasks",
    "freefall_act",
    "freefall_point",
    "freefall_decide",
    "freefall_stop",
    "freefall_set_mode",
)
FREEFALL_MODES = ("dry-run", "background", "drive", "guide")
# Modes in which Freefall can post real UI input (Guide never acts; dry-run
# plans only). The adapter refuses to report acting commands as OK otherwise.
ACTING_MODES = frozenset({"background", "drive"})

# The frozen contract value for desktop in report.platform_support until a
# real, recorded desktop run exists. Never set this to "tested_in_this_run"
# without real-run evidence.
DESKTOP_PLATFORM_STATUS = "not_verified"

TEXT_LIMIT = 8000  # contracts.md section 4
DEFAULT_WAIT_MS = 250
MAX_WAIT_MS = 10_000
MAX_TYPE_CHARS = 2_000  # Freefall commands.MAX_TYPE_CHARS
MAX_OPEN_CHARS = 200  # Freefall commands.MAX_OPEN_CHARS
MAX_ELEMENT_ID = 100_000  # Freefall commands.MAX_ELEMENT_ID
DEFAULT_APP_CANDIDATES = ("/Applications/Freefall.app",)
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
READINESS_REL = Path("Library/Application Support/Freefall/readiness.json")

# Verbs this adapter is allowed to send to freefall_act. Freefall's grammar
# (src/freefall/commands.py) has no shell/exec verb; we still allow-list the
# exact verbs we generate so no "arbitrary shell" path can slip in.
PERMITTED_FREEFALL_VERBS = frozenset({"click", "type", "press", "wait", "open"})
ELEMENT_REF_VERBS = frozenset({"click", "type"})
CLOSE_APP_LINES = ("press cmd+q",)  # Freefall always asks before quitting an app
UI_ACTING_ACTIONS = frozenset({"click", "fill", "select", "press_key", "open_app", "close_app"})

_ELEMENT_ID = re.compile(r"^e([1-9]\d*)$")
_MODIFIERS = {
    "cmd": "cmd",
    "command": "cmd",
    "meta": "cmd",
    "super": "cmd",
    "win": "cmd",
    "ctrl": "control",
    "control": "control",
    "alt": "option",
    "opt": "option",
    "option": "option",
    "shift": "shift",
    "fn": "fn",
}
_NAMED_KEYS = {
    "enter": "return",
    "return": "return",
    "esc": "escape",
    "escape": "escape",
    "tab": "tab",
    "space": "space",
    "spacebar": "space",
    "backspace": "delete",
    "delete": "forwarddelete",
    "del": "forwarddelete",
    "forwarddelete": "forwarddelete",
    "up": "up",
    "arrowup": "up",
    "down": "down",
    "arrowdown": "down",
    "left": "left",
    "arrowleft": "left",
    "right": "right",
    "arrowright": "right",
    "home": "home",
    "end": "end",
    "pageup": "pageup",
    "pgup": "pageup",
    "pagedown": "pagedown",
    "pgdn": "pagedown",
    "help": "help",
    "capslock": "capslock",
    **{f"f{i}": f"f{i}" for i in range(1, 13)},
}
_SINGLE_KEYS = frozenset(
    "abcdefghijklmnopqrstuvwxyz0123456789=-+[]';\\,./`"
)


class FreefallExecutorError(RuntimeError):
    """Executor-level failure for the desktop adapter."""


class FreefallUnavailableError(FreefallExecutorError):
    """Real desktop operation through Freefall cannot start (blocked/unverified)."""


class FreefallActionError(ValueError):
    """An action cannot be mapped to a permitted Freefall single-step command."""


def platform_support_declaration() -> dict[str, str]:
    """Non-web platform statuses as frozen in contracts.md section 12.

    v0.1 only Web is tested in this run; desktop, Android and iOS remain
    ``not_verified`` until real run evidence exists.
    """
    return {"desktop": DESKTOP_PLATFORM_STATUS, "android": "not_verified", "ios": "not_verified"}


def _short(value: BaseException | str, limit: int = 300) -> str:
    text = " ".join(str(value).split())
    if not text:
        text = type(value).__name__ if isinstance(value, BaseException) else "error"
    return text[:limit]


# --------------------------------------------------------------- readiness
@dataclass(frozen=True)
class FreefallReadiness:
    """Read-only snapshot of whether Freefall can act on this Mac.

    ``ready`` only means the local prerequisites this probe can see are met;
    the real MCP backend and a recorded real run are still required before
    desktop can be called verified.
    """

    app_path: str | None
    app_installed: bool
    cli_path: str | None
    readiness_file: str | None
    screen_recording: bool | None
    accessibility: bool | None
    microphone: str | None
    problems: tuple[str, ...]
    blockers: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return not self.blockers

    def to_dict(self) -> dict[str, Any]:
        return {
            "app_path": self.app_path,
            "app_installed": self.app_installed,
            "cli_path": self.cli_path,
            "readiness_file": self.readiness_file,
            "screen_recording": self.screen_recording,
            "accessibility": self.accessibility,
            "microphone": self.microphone,
            "problems": list(self.problems),
            "blockers": list(self.blockers),
            "ready": self.ready,
            "platform_status": DESKTOP_PLATFORM_STATUS,
        }


def _parse_readiness_file(path: Path) -> dict[str, Any] | None:
    """Parse Freefall.app's readiness.json the same way upstream does."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != 1:
        return None
    needed = {"checked_at": str, "screen_recording": bool, "accessibility": bool, "microphone": str}
    if any(not isinstance(data.get(key), expected) for key, expected in needed.items()):
        return None
    return data


def probe_freefall_readiness(
    *,
    home: Path | str | None = None,
    app_path: Path | str | None = None,
    cli: str | None = None,
) -> FreefallReadiness:
    """Read-only local probe. Never launches apps, prompts or captures."""
    home_dir = Path(home) if home is not None else Path.home()
    override_app = str(app_path) if app_path is not None else os.environ.get("TAPJURY_FREEFALL_APP", "").strip()
    found_app: Path | None = None
    if override_app:
        candidate = Path(override_app).expanduser()
        if candidate.is_dir():
            found_app = candidate
    else:
        candidates = [Path(item) for item in DEFAULT_APP_CANDIDATES]
        candidates.append(home_dir / "Applications" / "Freefall.app")
        found_app = next((candidate for candidate in candidates if candidate.is_dir()), None)

    cli_path = cli if cli is not None else (os.environ.get("TAPJURY_FREEFALL_BIN", "").strip() or shutil.which("freefall"))

    status_path = home_dir / READINESS_REL
    status = _parse_readiness_file(status_path) if status_path.is_file() else None

    blockers: list[str] = []
    if found_app is None:
        blockers.append(
            "Freefall.app is not installed in /Applications or ~/Applications; "
            "the macOS app is Freefall's only live input backend (without it the MCP layer is dry-run only)"
        )
    if status is None:
        blockers.append(
            "Freefall.app has not recorded its permissions "
            "(~/Library/Application Support/Freefall/readiness.json missing or unreadable); "
            "open Freefall.app once and grant its permissions"
        )
    else:
        if not status["screen_recording"]:
            blockers.append("Screen Recording is not granted to Freefall.app")
        if not status["accessibility"]:
            blockers.append(
                "Accessibility (called System & App Protection Override on macOS 27.3+) "
                "is not granted to Freefall.app"
            )
    problems = tuple(str(item) for item in (status or {}).get("problems") or [])
    for problem in problems:
        blockers.append(f"Freefall.app reports a problem: {problem}")

    return FreefallReadiness(
        app_path=str(found_app) if found_app is not None else None,
        app_installed=found_app is not None,
        cli_path=cli_path,
        readiness_file=str(status_path) if status is not None else None,
        screen_recording=bool(status["screen_recording"]) if status is not None else None,
        accessibility=bool(status["accessibility"]) if status is not None else None,
        microphone=str(status["microphone"]) if status is not None else None,
        problems=problems,
        blockers=tuple(blockers),
    )


# ---------------------------------------------------------- backend protocol
@dataclass
class FreefallFrame:
    """One view returned by a ``FreefallBackend`` (unit-test or future MCP).

    ``screenshot_png`` must hold PNG bytes: TapJury evidence is PNG at
    ``evidence/<case_id>/step-<step:04d>.png`` (contracts.md section 4).
    Freefall's ``freefall_observe`` returns a JPEG; a real backend has to
    convert it (Pillow or macOS ``sips`` - dependency decision for TJLead).
    ``text`` and ``elements`` likewise need a real source: upstream's MCP
    ``freefall_observe`` returns only JPEG + seq/label/mode/tasks.
    """

    app_state: str = "open"
    mode: str = "dry-run"
    label: str = ""
    seq: int = 0
    title: str = ""
    text: str = ""
    elements: list[Element] = field(default_factory=list)
    screenshot_png: bytes | None = None
    tasks: list[dict[str, Any]] = field(default_factory=list)


class FreefallBackend(Protocol):
    """Thin boundary over Freefall's MCP operation layer.

    Mirrors the three MCP tools this adapter is allowed to call:
    ``freefall_observe``, ``freefall_act`` and ``freefall_stop``. A real
    implementation is NOT included in this skeleton (desktop is blocked).
    """

    def observe(self) -> FreefallFrame:
        ...

    def act(self, lines: list[str]) -> Any:
        ...

    def stop(self) -> Any:
        ...


# ------------------------------------------------------------ action mapping
def element_ref(target: str) -> str:
    """Map a TapJury observation-local element id (``e1``..``eN``) to
    Freefall's ``#N`` element reference. Assumes the adapter numbers elements
    in the same order as Freefall's accessibility table (unverified)."""
    match = _ELEMENT_ID.match(str(target or "").strip())
    if not match:
        raise FreefallActionError(f"target {target!r} is not an observation element id (expected e1..eN)")
    number = int(match.group(1))
    if number > MAX_ELEMENT_ID:
        raise FreefallActionError(f"element id {target!r} exceeds Freefall's limit #{MAX_ELEMENT_ID}")
    return f"#{number}"


def normalize_freefall_key(key: str) -> str:
    """Translate a TapJury press_key value to Freefall's canonical key combo."""
    raw = str(key or "")
    if not raw or any(ch.isspace() for ch in raw):
        raise FreefallActionError(f"invalid key {key!r}: expected one key such as Enter or Cmd+A")
    parts = raw.split("+")
    if raw == "+":
        parts = ["+"]
    elif any(not part for part in parts):
        if raw.endswith("++"):
            parts = parts[:-2] + ["+"]
        else:
            raise FreefallActionError(f"invalid key {key!r}: empty key part")
    out: list[str] = []
    have_main = False
    for part in parts:
        low = part.lower()
        if low in _MODIFIERS:
            out.append(_MODIFIERS[low])
            continue
        if low == "+":
            # Freefall's parse_combo rejects a bare "+" wire token; "plus" is
            # its alias for the plus key and works alone or in a combo.
            out.append("plus")
            have_main = True
            continue
        if low in _NAMED_KEYS:
            out.append(_NAMED_KEYS[low])
            have_main = True
            continue
        if len(part) == 1 and low in _SINGLE_KEYS:
            out.append(low)
            have_main = True
            continue
        raise FreefallActionError(f"invalid key {key!r}: {part!r} is not a supported key")
    if not have_main:
        raise FreefallActionError(f"invalid key {key!r}: needs a non-modifier key")
    return "+".join(out)


def _quote_text(text: str, *, limit: int, what: str) -> str:
    if not isinstance(text, str):
        raise FreefallActionError(f"{what} must be text")
    if "\n" in text or "\r" in text:
        raise FreefallActionError(f"{what} contains a line break; Freefall types one plain line per command")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in text):
        raise FreefallActionError(f"{what} contains control characters")
    if len(text) > limit:
        raise FreefallActionError(f"{what} is {len(text)} characters; Freefall's limit is {limit}")
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _check_line(line: str) -> str:
    if "\n" in line or "\r" in line:
        raise FreefallActionError("mapped command line contains a line break")
    verb = line.split(" ", 1)[0]
    if verb not in PERMITTED_FREEFALL_VERBS:
        raise FreefallActionError(f"mapped command verb {verb!r} is not permitted")
    if verb in ELEMENT_REF_VERBS and " #" not in line:
        raise FreefallActionError(f"{verb} command must reference an element (#N)")
    return line


def action_to_freefall_lines(action: Any, *, app_entry: str = "") -> list[str]:
    """Map one TapJury Action to permitted Freefall command lines.

    Returns ``[]`` for done/blocked (no UI action). Raises
    ``FreefallActionError`` for invalid or unsupported actions. Never emits
    arbitrary shell: only the allow-listed single-step verbs above, and no
    line may contain a line break (Freefall rejects batches with one).
    """
    validation = action.validate()
    if validation:
        raise FreefallActionError(f"invalid action: {validation}")
    kind = action.type
    if kind in ("done", "blocked"):
        lines: list[str] = []
    elif kind == "click":
        lines = [f"click {element_ref(action.target or '')}"]
    elif kind == "fill":
        ref = element_ref(action.target or "")
        text = _quote_text(action.text if action.text is not None else "", limit=MAX_TYPE_CHARS, what="fill text")
        lines = [f"type {ref} {text}"]
    elif kind == "select":
        raise FreefallActionError(
            "select has no verified mapping in Freefall's command grammar (click/type/press only)"
        )
    elif kind == "press_key":
        lines = [f"press {normalize_freefall_key(action.key or '')}"]
    elif kind == "wait":
        lines = [f"wait {DEFAULT_WAIT_MS}"]
    elif kind == "open_app":
        entry = (app_entry or "").strip()
        if not entry:
            raise FreefallActionError("open_app needs the target app name or bundle id (target.entry)")
        lines = [f"open {_quote_text(entry, limit=MAX_OPEN_CHARS, what='target.entry')}"]
    elif kind == "close_app":
        lines = list(CLOSE_APP_LINES)
    else:  # pragma: no cover - Action.validate already rejects unknown types
        raise FreefallActionError(f"unsupported action type: {kind!r}")
    return [_check_line(line) for line in lines]


# --------------------------------------------------------------- executor
class FreefallExecutor:
    """Creates isolated desktop sessions for a run (frozen Executor shape).

    On the T-010 machine every ``start_session`` call is expected to raise
    ``FreefallUnavailableError``; nothing here pretends to operate the desktop.
    """

    def __init__(self, run_dir: Path | str, target: Target) -> None:
        if target.platform != "desktop":
            raise FreefallExecutorError(
                f"FreefallExecutor supports platform='desktop' only (got {target.platform!r})"
            )
        if not isinstance(target.entry, str) or not target.entry.strip():
            raise FreefallExecutorError(
                "target.entry must name the desktop app (app name or bundle id) for the Freefall adapter"
            )
        self.run_dir = Path(run_dir)
        self.target = target

    def start_session(self, case: Case, user: UserProfile) -> "FreefallSession":
        if self.target.seed_scheme != "none" or user.seed is not None:
            raise FreefallUnavailableError(
                "Freefall desktop adapter does not support user.seed or seed_scheme other than 'none' "
                "(seeds are a web url-query-b64json feature; desktop plans must use seed_scheme='none')"
            )
        readiness = probe_freefall_readiness()
        if not readiness.ready:
            raise FreefallUnavailableError(
                "Freefall desktop operation is blocked on this machine: " + "; ".join(readiness.blockers)
            )
        raise FreefallUnavailableError(
            "Freefall desktop adapter is a skeleton: local readiness looks met, but the real MCP backend "
            "is not implemented and no real desktop run has been verified (desktop remains not_verified); "
            "see docs/device/freefall.md"
        )


# ---------------------------------------------------------------- session
class FreefallSession:
    """Session-protocol skeleton for a Freefall-driven desktop session.

    Conforms to ``tapjury.shared.executor.Session`` and is driven by a
    ``FreefallBackend``. It enforces the contract rules that can be enforced
    without the real operation layer: stale targets are never acted on,
    screenshots for open observations are PNG at the contract path, dry-run /
    guide mode never reports an acting command as OK, stop() blocks further
    actions, and user-level failures return ``ok=False`` instead of raising.
    """

    def __init__(
        self,
        *,
        run_dir: Path | str,
        target: Target,
        case_id: str,
        backend: FreefallBackend,
    ) -> None:
        self.case_id = str(case_id)
        self._run_dir = Path(run_dir)
        self._paths = RunPaths(self._run_dir)
        self._target = target
        self._backend = backend
        self._stop_event = threading.Event()
        self._closed = False
        self._app_open = True  # start_session opens the target app before step 0
        self._observed_ids: set[str] = set()
        self._last_mode = "dry-run"  # conservative until an observation says otherwise

    # ------------------------------------------------------------- helpers
    def _closed_observation(self, step: int) -> Observation:
        return Observation(
            step=step,
            url="",
            title="",
            app_state="closed",
            text="",
            elements=[],
            screenshot=None,
            ts=utc_now(),
        )

    def _safe_observe(self, step: int) -> Observation | None:
        try:
            return self.observe(step)
        except Exception:
            return None

    def _capture(self, step: int) -> Observation:
        frame = self._backend.observe()
        if not isinstance(frame, FreefallFrame):
            raise FreefallExecutorError("Freefall backend observe() did not return a FreefallFrame")
        if frame.app_state not in ("open", "closed"):
            raise FreefallExecutorError(f"Freefall backend returned invalid app_state {frame.app_state!r}")
        if frame.app_state == "closed":
            return self._closed_observation(step)
        png = frame.screenshot_png
        if not png or not bytes(png).startswith(PNG_MAGIC):
            raise FreefallExecutorError(
                "open observation needs PNG screenshot bytes; Freefall's freefall_observe returns JPEG, "
                "which a real backend must convert before the adapter can record evidence"
            )
        shot_rel = self._paths.screenshot_rel(self.case_id, step)
        shot_path = self._paths.screenshot_path(self.case_id, step)
        shot_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = shot_path.with_name(shot_path.name + ".tmp")
        tmp.write_bytes(bytes(png))
        os.replace(tmp, shot_path)
        elements: list[Element] = []
        for index, item in enumerate(frame.elements or []):
            if isinstance(item, Element):
                element = item
            elif isinstance(item, dict):
                element = Element.from_dict(item)
            else:
                continue
            if not element.id:
                element = Element(id=f"e{index + 1}", role=element.role, name=element.name, value=element.value)
            elements.append(element)
        self._observed_ids = {element.id for element in elements}
        self._last_mode = frame.mode if frame.mode in FREEFALL_MODES else "dry-run"
        return Observation(
            step=step,
            url="",
            title=str(frame.title or ""),
            app_state="open",
            text=str(frame.text or "")[:TEXT_LIMIT],
            elements=elements,
            screenshot=shot_rel,
            ts=utc_now(),
        )

    # --------------------------------------------------------- Session API
    def observe(self, step: int) -> Observation:
        step = int(step)
        if self._closed or not self._app_open:
            return self._closed_observation(step)
        try:
            observation = self._capture(step)
        except FreefallExecutorError:
            raise
        except Exception as exc:
            raise FreefallExecutorError(f"cannot observe via Freefall: {_short(exc)}") from None
        if observation.app_state == "closed":
            self._app_open = False
            self._observed_ids = set()
        return observation

    def _run_lines(self, lines: list[str], step: int) -> ActionResult:
        try:
            self._backend.act(list(lines))
        except Exception as exc:
            return ActionResult(ok=False, observation=self._safe_observe(step), error=_short(exc))
        try:
            observation = self.observe(step)
        except Exception as exc:
            return ActionResult(ok=False, observation=None, error=_short(exc))
        if observation.app_state == "closed":
            self._app_open = False
        return ActionResult(ok=True, observation=observation)

    def act(self, action: Any, step: int) -> ActionResult:
        step = int(step)
        if self._closed:
            return ActionResult(ok=False, observation=self._closed_observation(step), error="session is closed")
        if self._stop_event.is_set():
            return ActionResult(ok=False, observation=self._safe_observe(step), error="session stopped")
        validation = action.validate()
        if validation:
            return ActionResult(
                ok=False,
                observation=self._safe_observe(step),
                error=f"invalid action: {validation}",
            )
        kind = action.type
        if kind in ("done", "blocked"):
            try:
                observation = self.observe(step)
            except Exception as exc:
                return ActionResult(ok=False, observation=None, error=_short(exc))
            return ActionResult(ok=True, observation=observation)
        if kind == "wait" and not self._app_open:
            return ActionResult(ok=True, observation=self._closed_observation(step))
        if kind == "close_app" and not self._app_open:
            return ActionResult(ok=True, observation=self._closed_observation(step))
        if kind not in ("wait", "done", "blocked"):
            if kind != "open_app" and not self._app_open:
                return ActionResult(
                    ok=False,
                    observation=self._closed_observation(step),
                    error="app is closed: use open_app first",
                )
            if self._last_mode not in ACTING_MODES:
                return ActionResult(
                    ok=False,
                    observation=self._safe_observe(step),
                    error=(
                        f"Freefall mode is {self._last_mode!r}: no real UI action was performed "
                        "(dry-run plans only; Guide never acts)"
                    ),
                )
        if kind in ("click", "fill", "select"):
            target = action.target or ""
            if target not in self._observed_ids:
                return ActionResult(
                    ok=False,
                    observation=self._safe_observe(step),
                    error=f"stale target: {target} is not in the latest observation",
                )
        try:
            lines = action_to_freefall_lines(action, app_entry=self._target.entry)
        except FreefallActionError as exc:
            return ActionResult(ok=False, observation=self._safe_observe(step), error=str(exc))
        if not lines:
            return ActionResult(ok=True, observation=self._safe_observe(step))
        if kind == "open_app":
            # Allow observe() to ask the backend whether the app is back.
            self._app_open = True
        result = self._run_lines(lines, step)
        if kind == "close_app" and result.ok and result.observation is not None:
            if result.observation.app_state != "closed":
                return ActionResult(
                    ok=False,
                    observation=result.observation,
                    error=(
                        "app did not close: Freefall always asks before quitting an app "
                        "(confirmation must be approved; a headless client denies it)"
                    ),
                )
        if kind == "open_app" and result.ok and result.observation is not None:
            if result.observation.app_state != "open":
                return ActionResult(
                    ok=False,
                    observation=result.observation,
                    error="app did not open after the Freefall open command",
                )
        return result

    def stop(self) -> None:
        """Immediately stop issuing UI actions; cancels the Freefall task."""
        self._stop_event.set()
        try:
            self._backend.stop()
        except Exception:
            pass

    def close(self) -> None:
        """Release this session's resources (idempotent)."""
        if self._closed:
            return
        self._closed = True
        self._stop_event.set()
        self._app_open = False
        self._observed_ids = set()
