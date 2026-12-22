"""Real-Chrome executor for TapJury (TJWeb, T-004).

Upstream review (2026-12-22)
----------------------------
* ``browser-use/jev-ultrafast`` was inspected at the commit that is ``main``
  in that repository: ``86e0096bf086cc327dccfc365e6cf06af38ac7e6``
  (2026-11-30, "build(deps): browser-harness 0.1.13.1 with Pillow 13.0.0").
  Note: the task text wrote ``86e0096b086...`` (one character shorter); the
  resolved commit is the one above. Its ``jev_ultrafast/snapshot.js``
  (visibility / safe-input / accessible-name / role heuristics) is ported to
  ``tapjury/web/snapshot.js``; its ``jev_ultrafast/browser.py`` drives a
  single shared CDP session through browser-harness and is not used as-is.
* ``browser-harness==0.1.13.1`` (wheel sha256
  ``f4028ddf1f8e579a37113a6c1d09b1371fbf0258f0cd7d0f9777dfea45816587``)
  attaches its daemon to one already-running local Chrome over CDP
  (ports 9222/9223, per-connection "Allow remote debugging" approval) and
  shares that browser's user profile and tabs. It cannot give every AI user
  an isolated Chrome profile without touching the owner's daily browser, and
  it also contains Browser Use cloud paths, so its daemon is not adopted.
* Licences (verified online 2026-12-22): ``browser-use/jev-ultrafast`` is MIT
  ("Copyright (c) 2026 Browser Use"); the reused ``snapshot.js`` notice and
  full MIT text are kept in ``tapjury/web/snapshot.js`` and
  ``tapjury/web/THIRD_PARTY_NOTICES.md``. ``browser-harness==0.1.13.1`` is
  also MIT ("Copyright (c) 2026 Browser Use"); it is recorded for audit only
  and is not vendored or used. ``playwright==1.66.1`` is Apache-2.0
  (Microsoft Corporation).

Real pointer movement and millisecond samples (T-023)
--------------------------------------------------
Before a targeted ``click`` / ``fill`` / ``select`` the real pointer is moved
with CDP ``Input.dispatchMouseEvent`` (``mouseMoved``) along an
``easeInOutCubic`` path from the true current pointer position (viewport centre
for the first action of a session) to the target centre: 120-360 ms, 8-14
segments plus the t=0 start sample (9-15 samples; hover-layout correction may
append one or two real correction samples). After the move the target is
re-verified (connected, visible, enabled, in viewport, ``elementFromPoint``);
if a hover layout shift moved it, one real correction move is dispatched and
re-verified, otherwise the action is not executed and returns ``stale target:
...`` with a fresh observation. ``ActionResult.meta`` gains
``moves: [[x, y, t_ms], ...]`` (relative milliseconds, monotonic, last point
equals the real ``hit`` or ``focus``); click/select keep ``hit`` + ``element_box``,
fill keeps ``focus`` + ``element_box`` (no ``hit``). The live page plays these
samples by milliseconds and leaves old events without ``moves`` static at the
real landing point.

Live geometry and authorized origins (docs/contracts-live.md section 5, T-015)
--------------------------------------------------------------------------
* Every open observation carries ``viewport={"width","height"}`` from the real
  page (innerWidth/innerHeight in CSS pixels); closed observations leave it
  ``None``.
* ``ActionResult.meta`` is captured at the real execution position: click ->
  ``{"hit": {x,y}, "element_box": {x,y,width,height}}`` (hit == the exact
  coordinates passed to ``page.mouse.click``); fill -> ``{"focus": {x,y},
  "element_box": ...}`` (field centre); select -> ``{"hit": {x,y},
  "element_box": ...}`` (validated target centre, the position select_option
  targets). Stale / safety-blocked / failed targeted actions report
  ``element_box`` from the latest real observation or ``None`` and never
  invent a hit point.
* Authorized origins: allowed = entry origin + ``plan.safety.allowed_origins``
  (read defensively from ``<run_dir>/plan.json``); non-loopback http(s) targets
  are blocked unless the plan sets ``allow_remote=true``. Every page attaches
  a CDP session with ``Fetch.enable`` (request stage); every http(s) request
  and every server-side 3xx redirect hop is paused there, so disallowed hops
  are failed with ``BlockedByClient`` before any network contact while allowed
  requests continue normally (no response body rewriting, so local address
  space / WebSocket behaviour is preserved). ``about:`` / ``data:`` / ``blob:``
  pass; other non-http(s) schemes are blocked. WebSockets are enforced with
  ``context.route_web_socket`` against the same allow-list (allowed connects
  to the server, disallowed is closed with code 1008 and recorded). Service
  workers are disabled (``service_workers="block"``) so their requests cannot
  bypass the page-level guard. Cross-site iframes (OOPIF child targets) get
  their own Fetch guard via page-level ``Target.setAutoAttach`` before they
  resume (T-020R R-02). New popup page targets (``target=_blank`` /
  ``window.open``) are detected with a browser-level
  ``Target.setAutoAttach`` and closed at creation before any request leaves
  the browser; the clicked link's out-of-scope href is recorded in
  ``blocked_requests`` (T-020R R-01). New page targets are held with
  ``waitForDebuggerOnStart=True`` so the close always happens before the
  popup's first request (no timing race); ``open_app`` briefly suspends the
  browser-level auto-attach while creating its own page. The executor only
  drives the main page.
  A blocked top-level navigation returns ``ok=False`` with
  ``error="blocked out-of-scope navigation: <redacted url>"`` and a fresh
  observation. Blocked subresources leave ``app_state`` unchanged and are
  reported once (<=5 redacted URLs) in ``ActionResult.meta["blocked_requests"]``.

Safety boundary (docs/contracts.md section 15.1)
------------------------------------------------
Before ``click`` or ``select`` the latest observed target element's ``name``
and ``value`` are checked with ``tapjury.shared.safety.match_irreversible``
(plus ``safety.extra_irreversible_patterns`` read from ``<run_dir>/plan.json``
when present). For ``select`` the chosen option's ``value`` and visible
``label`` are also checked before selecting (T-009R N-01). For activating
``press_key`` keys (``Enter``, ``NumpadEnter``, ``Space``, including modifier
combinations such as ``Shift+Enter`` / ``Control+Enter``) the current
``document.activeElement``'s accessible name/label and current value are
checked before the key is sent (T-009R N-02, T-020 U-06; other keys such as
``Tab`` / ``Escape`` / arrows are unrestricted).
A match is not executed: ``act`` returns ``ok=False`` with
``error="safety-blocked: <pattern> in <element name|option label|focused element>"``
and a fresh observation at the requested step (including its screenshot).

Implementation choice
---------------------
Playwright 1.66.1 (already the only runtime dependency in ``pyproject.toml``)
drives real Google Chrome via ``launch_persistent_context`` with an explicit,
per-case ``user_data_dir`` under ``<run_dir>/browser/<case_id>/``. No browser
profile outside the run directory is ever attached or modified.

Launch modes
------------
* Real Chrome binary: ``TAPJURY_CHROME_PATH`` overrides the binary; otherwise
  ``/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`` on macOS,
  else Playwright's ``channel="chrome"`` discovery on other platforms.
* Headed by default. ``TAPJURY_HEADLESS=1`` (also true/yes/on) runs the same
  real Chrome binary in headless mode. Headless is documented as a real-Chrome
  mode, not a substitute browser; it is useful for automated test runs.
* Fixed viewport 1280x800 at device scale factor 1, light colour scheme,
  locale zh-CN. Screenshots are page-only PNGs of that viewport.

Isolation and evidence
----------------------
* One Chrome process/profile per ``case_id`` (``RunPaths.browser_profile_dir``);
  ``start_session`` is thread-safe and has no shared mutable state.
* Every open observation writes ``evidence/<case_id>/step-<step:04d>.png``.
* Element ids are observation-local ``e1..eN`` in DOM order; the live nodes
  are kept in the page's latest observation table and re-checked for
  attachment, visibility, enabled state, viewport bounds and hit-testing
  before any click/fill/select. Stale or covered targets are not executed and
  return ``ok=False`` with ``error`` starting with ``"stale target: "``.
* ``close_app`` closes the app page; ``open_app`` opens ``target.entry`` in a
  new page of the same persistent context, so localStorage survives.
* ``seed_scheme="url-query-b64json"`` first opens ``entry`` with a
  ``seed=<base64url(no padding, compact UTF-8 JSON)>`` query parameter, lets
  the app store it, then opens the clean ``entry`` for step 0.
"""
from __future__ import annotations

import base64
import json
import math
import os
import shutil
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from playwright.sync_api import (
    BrowserContext,
    ElementHandle,
    Error as PlaywrightError,
    Page,
    sync_playwright,
)

from tapjury.shared.executor import Action, ActionResult, Element, Observation
from tapjury.shared.models import LOCAL_HOSTS, Case, Target, UserProfile, is_safe_identifier
from tapjury.shared.paths import RunPaths, utc_now
from tapjury.shared.redact import redact_text
from tapjury.shared import safety as _shared_safety
from tapjury.shared.safety import match_irreversible

DEFAULT_MACOS_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
VIEWPORT_WIDTH = 1280
VIEWPORT_HEIGHT = 800
TEXT_LIMIT = 8000
ALLOWED_ROLES = frozenset(
    {"button", "link", "textbox", "combobox", "checkbox", "radio", "option", "menuitem", "tab", "other"}
)
NAV_TIMEOUT_MS = 15_000
DEFAULT_TIMEOUT_MS = 5_000
WAIT_ACTION_MS = 250
POST_ACTION_MS = 80
CAPTURE_DEADLINE_S = 5.0

# Activity frames (contracts-v3 section 7, T-049): real Chrome screenshots via
# CDP Page.startScreencast, only enabled when an on_frame callback is given.
SCREENCAST_QUALITY = 55
SCREENCAST_MAX_WIDTH = 1280
SCREENCAST_MAX_HEIGHT = 800
SCREENCAST_MIN_INTERVAL_MS = 200  # <= 5 fps
SCREENCAST_MAX_FRAMES = 400

_SNAPSHOT_JS = (Path(__file__).with_name("snapshot.js")).read_text(encoding="utf-8")

# Resolve an observation-local element id against the latest snapshot table
# inside the page. Read-only: only reports geometry/validity; never mutates.
_RESOLVE_JS = r"""
({id}) => {
  const table = window.__tapjuryObs;
  if (!table || !Array.isArray(table.nodes)) return {error: 'no live observation on the page'};
  const match = /^e(\d+)$/.exec(String(id || ''));
  if (!match) return {error: 'unknown element id ' + JSON.stringify(String(id))};
  const e = table.nodes[Number(match[1]) - 1];
  if (!e) return {error: 'element ' + id + ' is not part of the latest observation'};
  if (!e.isConnected) return {error: 'element is no longer attached to the page'};
  if (e.closest('[aria-hidden="true"],[inert]')) return {error: 'element is hidden'};
  if (typeof e.checkVisibility === 'function' &&
      !e.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) {
    return {error: 'element is not visible'};
  }
  if (e.matches(':disabled') || e.closest('[aria-disabled="true"]')) {
    return {error: 'element is disabled'};
  }
  const r = e.getBoundingClientRect();
  const x = r.x + r.width / 2, y = r.y + r.height / 2;
  if (!r.width || !r.height || x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) {
    return {error: 'element is outside the viewport'};
  }
  const hit = document.elementFromPoint(x, y);
  if (!hit || !(e === hit || e.contains(hit))) {
    return {error: 'element is covered by another element'};
  }
  const type = (e.type || '').toLowerCase();
  const editable = e.isContentEditable || e.tagName === 'TEXTAREA' ||
    (e.tagName === 'INPUT' &&
      !['checkbox', 'radio', 'button', 'submit', 'reset', 'file', 'hidden', 'image',
        'range', 'color'].includes(type));
  const readonly = !!e.readOnly || e.getAttribute('aria-readonly') === 'true';
  let options = null;
  if (e.tagName === 'SELECT') {
    options = [...e.options].map(o => ({
      value: o.value,
      label: (o.label || o.textContent || '').trim(),
      disabled: !!o.disabled || !!o.closest('optgroup[disabled]'),
    }));
  }
  const box = {x: r.x, y: r.y, width: r.width, height: r.height};
  return {x: x, y: y, box: box, tag: e.tagName, editable: editable, readonly: readonly, options: options,
    href: e.href ? String(e.href) : '', target: e.getAttribute('target') || ''};
}
"""

_NODE_JS = r"""
(id) => {
  const t = window.__tapjuryObs;
  if (!t || !Array.isArray(t.nodes)) return null;
  const m = /^e(\d+)$/.exec(String(id || ''));
  if (!m) return null;
  return t.nodes[Number(m[1]) - 1] || null;
}
"""

_TWO_FRAMES_JS = "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))"

# Keys that may activate the currently focused control (docs/contracts.md
# section 15.1 / T-009R N-02). Read-only: describes document.activeElement.
_FOCUSED_JS = r"""
() => {
  const e = document.activeElement;
  if (!e || e === document.body || e === document.documentElement) return null;
  const tag = String(e.tagName || '');
  const type = String(e.type || '').toLowerCase();
  const clean = v => String(v || '').replace(/\s+/g, ' ').trim().slice(0, 300);
  const seen = new Set();
  const name = (node) => {
    if (!node || seen.has(node)) return '';
    seen.add(node);
    const refs = (node.getAttribute('aria-labelledby') || '').split(/\s+/)
      .map(id => name(document.getElementById(id))).filter(Boolean).join(' ');
    if (clean(refs)) return clean(refs);
    const aria = node.getAttribute('aria-label');
    if (clean(aria)) return clean(aria);
    const labels = [...(node.labels || [])].map(l => name(l)).filter(Boolean).join(' ');
    if (clean(labels)) return clean(labels);
    if (['button', 'submit', 'reset'].includes(String(node.type || '').toLowerCase()) && clean(node.value)) {
      return clean(node.value);
    }
    const alt = node.getAttribute('alt');
    if (clean(alt)) return clean(alt);
    if (node.tagName !== 'INPUT' && node.tagName !== 'TEXTAREA') {
      const child = [...node.childNodes].map(n => n.nodeType === 3 ? n.textContent :
        n.nodeType === 1 && n.getAttribute('aria-hidden') !== 'true' ? name(n) : '').join(' ');
      if (clean(child)) return clean(child);
    }
    const title = node.getAttribute('title');
    if (clean(title)) return clean(title);
    const placeholder = node.getAttribute('placeholder');
    if (clean(placeholder)) return clean(placeholder);
    return '';
  };
  let value = '';
  if (tag === 'INPUT') {
    if (['checkbox', 'radio'].includes(type)) value = e.checked ? 'checked' : 'unchecked';
    else if (!['password', 'file'].includes(type)) value = e.value == null ? '' : String(e.value);
  } else if (tag === 'TEXTAREA' || tag === 'SELECT') {
    value = e.value == null ? '' : String(e.value);
  } else if (e.isContentEditable || e.hasAttribute('contenteditable')) {
    value = String(e.innerText || e.textContent || '').trim().slice(0, 2000);
  }
  let role = String(e.getAttribute('role') || '').trim().toLowerCase();
  if (!role) {
    if (tag === 'BUTTON' || tag === 'SUMMARY') role = 'button';
    else if (tag === 'A') role = 'link';
    else if (tag === 'SELECT') role = 'combobox';
    else if (tag === 'TEXTAREA' || e.isContentEditable) role = 'textbox';
    else if (tag === 'INPUT') {
      if (['checkbox', 'radio'].includes(type)) role = type;
      else if (['button', 'submit', 'reset', 'image'].includes(type)) role = 'button';
      else role = 'textbox';
    } else role = tag.toLowerCase();
  }
  const r = e.getBoundingClientRect();
  return {
    tag: tag,
    role: role,
    name: name(e) || role,
    value: value,
    box: {x: r.x, y: r.y, width: r.width, height: r.height},
    href: e.href ? String(e.href) : '',
    target: e.getAttribute('target') || '',
  };
}
"""

_ACTIVATING_KEYS = frozenset({"Enter", "NumpadEnter", "Space"})

_SNAPSHOT_RETRY_HINTS = (
    "execution context was destroyed",
    "cannot find context with specified id",
    "execution context is not available",
    "frame was detached",
    "cannot find context",
)


class WebExecutorError(RuntimeError):
    """Executor-level failure (Chrome missing, page unreachable, capture failed)."""


def _short(value: BaseException | str, limit: int = 300) -> str:
    text = " ".join(str(value).split())
    if not text:
        text = type(value).__name__ if isinstance(value, BaseException) else "error"
    return text[:limit]


def _is_headless() -> bool:
    return os.environ.get("TAPJURY_HEADLESS", "").strip().lower() in {"1", "true", "yes", "on"}


def chrome_available() -> bool:
    """Whether a real Chrome binary can be located without launching it."""
    override = os.environ.get("TAPJURY_CHROME_PATH", "").strip()
    if override:
        return Path(override).expanduser().is_file()
    if sys.platform == "darwin":
        return Path(DEFAULT_MACOS_CHROME).is_file()
    return any(
        shutil.which(name)
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
    )


def _chrome_launch_kwargs() -> dict[str, str]:
    override = os.environ.get("TAPJURY_CHROME_PATH", "").strip()
    if override:
        path = Path(override).expanduser()
        if not path.is_file():
            raise WebExecutorError(f"TAPJURY_CHROME_PATH is not a file: {path}")
        return {"executable_path": str(path)}
    if sys.platform == "darwin" and Path(DEFAULT_MACOS_CHROME).is_file():
        return {"executable_path": DEFAULT_MACOS_CHROME}
    return {"channel": "chrome"}


def _launch_args() -> list[str]:
    args = [
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
        "--disable-extensions",
        "--disable-component-update",
        "--disable-background-networking",
    ]
    if sys.platform == "darwin":
        # Avoid the macOS keychain prompt on the isolated test profile.
        args.append("--use-mock-keychain")
    return args


def encode_seed(seed: dict[str, Any]) -> str:
    """base64url (no padding) of compact UTF-8 JSON, per contracts.md section 2."""
    payload = json.dumps(seed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def entry_with_seed(entry: str, seed: dict[str, Any]) -> str:
    """Return ``entry`` with a ``seed`` query parameter (before any #fragment)."""
    parts = urlsplit(entry)
    token = "seed=" + encode_seed(seed)
    if parts.query:
        prefix = parts.query if parts.query.endswith("&") else parts.query + "&"
        query = prefix + token
    else:
        query = token
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def _is_retryable_snapshot_error(exc: BaseException) -> bool:
    message = str(exc).lower()
    return any(hint in message for hint in _SNAPSHOT_RETRY_HINTS)


def _origin_of(url: str) -> str | None:
    """Return the canonical ``scheme://host[:port]`` origin of an http(s) URL."""
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return None
        host = parts.hostname.lower()
        if ":" in host:
            host = f"[{host}]"
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if port is None or (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


def _is_loopback_origin(origin: str) -> bool:
    try:
        return urlsplit(origin).hostname in LOCAL_HOSTS
    except ValueError:
        return False


def _web_socket_origin(url: str) -> str | None:
    """Map a ws:// / wss:// URL to the origin of its http(s) counterpart."""
    try:
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        if scheme not in ("ws", "wss") or not parts.hostname:
            return None
        mapped = "http" if scheme == "ws" else "https"
        host = parts.hostname.lower()
        if ":" in host:
            host = f"[{host}]"
        port = parts.port
    except ValueError:
        return None
    default = 80 if mapped == "http" else 443
    if port is None or port == default:
        return f"{mapped}://{host}"
    return f"{mapped}://{host}:{port}"


def _is_activating_key(key: str) -> bool:
    """True for Enter / NumpadEnter / Space, including modifier combinations."""
    if not isinstance(key, str) or not key:
        return False
    last = key.rsplit("+", 1)[-1].strip()
    return last in _ACTIVATING_KEYS


def _popup_hint_from_info(info: Any) -> str | None:
    """URL an element would open in a new browsing context (target=_blank etc.)."""
    if not isinstance(info, dict):
        return None
    href = str(info.get("href") or "").strip()
    target = str(info.get("target") or "").strip().lower()
    if not href or not target or target in ("_self", "_parent", "_top"):
        return None
    return href


def _ease_in_out_cubic(t: float) -> float:
    """Deterministic ease-in-out curve for the real pointer path (0..1 -> 0..1)."""
    if t < 0.5:
        return 4.0 * t * t * t
    return 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def resolve_public_host(hostname: str, getaddrinfo: Any = None) -> bool:
    """Runtime DNS guard hook (T-032 V-03); delegates to ``shared.safety``.

    Kept as a module-level wrapper so tests can monkeypatch either this seam or
    ``tapjury.shared.safety.resolve_public_host`` / ``socket.getaddrinfo``.
    """
    return bool(_shared_safety.resolve_public_host(hostname, getaddrinfo=getaddrinfo))


def _load_plan_safety(run_dir: Path) -> dict[str, Any]:
    """Read ``safety`` from ``<run_dir>/plan.json``; missing/broken -> ``{}``."""
    try:
        data = json.loads((Path(run_dir) / "plan.json").read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    safety = data.get("safety")
    return safety if isinstance(safety, dict) else {}


def _load_extra_irreversible_patterns(run_dir: Path) -> tuple[str, ...]:
    """Read ``safety.extra_irreversible_patterns`` from ``<run_dir>/plan.json``.

    Missing file, malformed JSON or unexpected shapes fall back to an empty
    tuple and never crash the executor (contracts.md section 15.1).
    """
    patterns = _load_plan_safety(run_dir).get("extra_irreversible_patterns")
    if not isinstance(patterns, list):
        return ()
    return tuple(
        item.strip() for item in patterns if isinstance(item, str) and item.strip()
    )


def _load_require_public_ips(run_dir: Path) -> bool:
    """Read ``safety.require_public_ips`` (T-032 V-03); missing/broken -> False."""
    return _load_plan_safety(run_dir).get("require_public_ips") is True


def _load_allowed_origins(run_dir: Path) -> tuple[str, ...]:
    """Read ``safety.allowed_origins`` (contracts-live.md section 5)."""
    raw = _load_plan_safety(run_dir).get("allowed_origins")
    if not isinstance(raw, list):
        return ()
    origins: list[str] = []
    for item in raw:
        if isinstance(item, str):
            origin = _origin_of(item.strip())
            if origin is not None:
                origins.append(origin)
    return tuple(origins)


def _load_redact_literals(run_dir: Path) -> tuple[str, ...]:
    raw = _load_plan_safety(run_dir).get("redact")
    if not isinstance(raw, list):
        return ()
    return tuple(item for item in raw if isinstance(item, str) and item)


def _box_dict(raw: Any) -> dict[str, float] | None:
    if not isinstance(raw, dict):
        return None
    try:
        return {
            "x": float(raw["x"]),
            "y": float(raw["y"]),
            "width": float(raw["width"]),
            "height": float(raw["height"]),
        }
    except (KeyError, TypeError, ValueError):
        return None


def _jpeg_sof_dimensions(raw: bytes) -> tuple[int, int] | None:
    """Return ``(width, height)`` from a JPEG SOF marker; ``None`` if unknown."""
    if len(raw) < 4 or raw[:2] != b"\xff\xd8":
        return None
    i = 2
    n = len(raw)
    while i + 3 < n:
        if raw[i] != 0xFF:
            i += 1
            continue
        marker = raw[i + 1]
        if marker == 0xFF:  # fill byte before a marker
            i += 1
            continue
        if marker in (0x00, 0x01, 0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        seg_len = int.from_bytes(raw[i + 2 : i + 4], "big")
        if seg_len < 2:
            return None
        # SOF0..SOF15 carry frame dimensions, except DHT/JPG/DAC.
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if i + 9 > n:
                return None
            height = int.from_bytes(raw[i + 5 : i + 7], "big")
            width = int.from_bytes(raw[i + 7 : i + 9], "big")
            if width <= 0 or height <= 0:
                return None
            return width, height
        if marker == 0xDA:  # scan data began before any SOF marker
            return None
        i += 2 + seg_len
    return None


def _screencast_metadata_reject_reason(
    metadata: Any, viewport_w: int, viewport_h: int
) -> str | None:
    """Return why CDP screencast metadata is inconsistent, or ``None``.

    Normal Chrome screencast metadata reports ``pageScaleFactor=1`` and a
    device size equal to the session viewport. A transient zoom/scale change
    (T-030R3 R11) can render the page shrunk into a corner of an otherwise
    same-size JPEG while the pointer/click overlay stays in viewport
    coordinates; such frames must be dropped. Missing metadata or missing
    fields stay accepted for compatibility, but any present field is
    validated strictly. Scroll-related fields (``offsetTop`` /
    ``scrollOffsetX`` / ``scrollOffsetY``) are intentionally ignored so
    scrolling frames are not rejected.
    """
    if not isinstance(metadata, dict):
        return None
    if "pageScaleFactor" in metadata and metadata["pageScaleFactor"] is not None:
        raw_scale = metadata["pageScaleFactor"]
        scale: float | None = None
        if not isinstance(raw_scale, bool):
            try:
                scale = float(raw_scale)
            except (TypeError, ValueError):
                scale = None
        if scale is None or not math.isfinite(scale) or abs(scale - 1.0) > 0.01:
            return "page_scale_factor"
    for key, expected in (("deviceWidth", viewport_w), ("deviceHeight", viewport_h)):
        if key not in metadata or metadata[key] is None:
            continue
        raw_value = metadata[key]
        value: float | None = None
        if not isinstance(raw_value, bool):
            try:
                value = float(raw_value)
            except (TypeError, ValueError):
                value = None
        if value is None or not math.isfinite(value) or value <= 0:
            return f"invalid_{key}"
        if abs(value - float(expected)) > 0.5:
            return key
    return None


def _validate_case_id(case_id: Any) -> str:
    if not is_safe_identifier(case_id):
        raise WebExecutorError(
            f"unsafe case_id {case_id!r}: allowed letters, digits, '.', '_', '-', "
            "must start with a letter or digit, no '..', max 64 chars"
        )
    return str(case_id)


class WebSession:
    """One AI user's isolated real-Chrome session (implements shared Session)."""

    def __init__(
        self, *, run_dir: Path, target: Target, case_id: str, on_frame: Any = None
    ) -> None:
        self.case_id = _validate_case_id(case_id)
        self._on_frame = on_frame if callable(on_frame) else None
        self._frame_saved = 0
        self._frame_last_bytes: bytes | None = None
        self._frame_last_saved_mono = 0.0
        self._frames_skipped = 0
        self._frames_skipped_reasons: dict[str, int] = {}
        self._screencast_active = False
        self._run_dir = Path(run_dir)
        self._paths = RunPaths(self._run_dir)
        self._target = target
        self._profile_dir = self._paths.browser_profile_dir(self.case_id)
        entry_origin = _origin_of(self._target.entry)
        allowed = {entry_origin} if entry_origin else set()
        allowed.update(_load_allowed_origins(self._run_dir))
        self._allowed_origins = frozenset(allowed)
        self._allow_remote = bool(_load_plan_safety(self._run_dir).get("allow_remote", False))
        self._require_public_ips = _load_require_public_ips(self._run_dir)
        self._redact_literals = _load_redact_literals(self._run_dir)
        self._blocked_requests: list[str] = []
        self._blocked_navigations: list[str] = []
        self._reported_blocked = 0
        self._nav_block_mark = 0
        self._ws_routes: list[Any] = []
        self._cdp: Any = None
        self._main_frame_id: str | None = None
        self._pointer_pos: tuple[float, float] | None = None
        self._viewport_w = VIEWPORT_WIDTH
        self._viewport_h = VIEWPORT_HEIGHT
        self._child_sessions: dict[str, dict[str, Any]] = {}
        self._browser_cdp: Any = None
        self._popup_guard_ready = False
        self._creating_app_page = False
        self._known_page_target_ids: set[str] = set()
        self._popup_events: list[dict[str, Any]] = []
        self._popup_mark = 0
        self._stop_event = threading.Event()
        self._closed = False  # close() was called
        self._app_closed = True  # no open app page yet
        self._page: Page | None = None
        self._context: BrowserContext | None = None
        self._playwright: Any = None
        self._observed_elements: dict[str, Element] = {}
        self._observed_boxes: dict[str, dict[str, float]] = {}
        self._nav_count = 0

    # ------------------------------------------------------------------ setup
    def _launch(self) -> Page:
        chrome_kwargs = _chrome_launch_kwargs()  # validate before starting Playwright
        self._profile_dir.mkdir(parents=True, exist_ok=True)
        pw = sync_playwright().start()
        self._playwright = pw
        kwargs: dict[str, Any] = {
            "user_data_dir": str(self._profile_dir),
            "headless": _is_headless(),
            "viewport": {"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
            "device_scale_factor": 1,
            "locale": "zh-CN",
            "color_scheme": "light",
            "accept_downloads": False,
            "service_workers": "block",
            "args": _launch_args(),
            "timeout": NAV_TIMEOUT_MS,
        }
        kwargs.update(chrome_kwargs)
        try:
            context = pw.chromium.launch_persistent_context(**kwargs)
        except Exception:
            self._playwright = None
            try:
                pw.stop()
            except Exception:
                pass
            raise
        self._context = context
        context.set_default_timeout(DEFAULT_TIMEOUT_MS)
        context.set_default_navigation_timeout(NAV_TIMEOUT_MS)
        # Authorized-origin interception (contracts-live.md section 5): HTTP(S)
        # requests are paused via the page CDP Fetch domain in _attach_page,
        # which also sees every server-side 3xx redirect hop. WebSockets are
        # not seen by Fetch and are governed by route_web_socket (T-020 U-09).
        context.route_web_socket(lambda _url: True, self._on_web_socket)
        page = context.pages[0] if context.pages else context.new_page()
        self._setup_popup_guard(context)
        return page

    def _send_browser_auto_attach(self, enabled: bool) -> None:
        bcdp = self._browser_cdp
        if bcdp is None:
            return
        params: dict[str, Any] = {
            "autoAttach": bool(enabled),
            "waitForDebuggerOnStart": bool(enabled),
            "flatten": True,
        }
        if enabled:
            try:
                bcdp.send(
                    "Target.setAutoAttach",
                    {**params, "filter": [{"type": "page", "exclude": False}, {"exclude": True}]},
                )
                return
            except Exception:
                pass
        bcdp.send("Target.setAutoAttach", params)

    def _setup_popup_guard(self, context: BrowserContext) -> None:
        """Pause new popup page targets before start and close them immediately."""
        try:
            browser = context.browser
            if browser is None:
                raise RuntimeError("persistent context has no browser handle")
            bcdp = browser.new_browser_cdp_session()
            self._browser_cdp = bcdp
            known: set[str] = set()
            try:
                for info in bcdp.send("Target.getTargets").get("targetInfos", []):
                    if isinstance(info, dict) and info.get("type") == "page":
                        tid = info.get("targetId")
                        if tid:
                            known.add(str(tid))
            except Exception:
                pass
            self._known_page_target_ids = known
            bcdp.on("Target.attachedToTarget", self._on_browser_target_attached)
            self._popup_guard_ready = False
            # waitForDebuggerOnStart=True guarantees the popup cannot send any
            # request before this handler closes it (no timing race).
            self._send_browser_auto_attach(True)
            self._popup_guard_ready = True
        except WebExecutorError:
            raise
        except Exception as exc:
            raise WebExecutorError(f"cannot enable popup guard: {_short(exc)}") from None

    def _on_browser_target_attached(self, params: Any) -> None:
        """New paused page target (popup / new tab): record it and close immediately."""
        if not isinstance(params, dict) or not self._popup_guard_ready:
            return
        target_info = params.get("targetInfo") if isinstance(params.get("targetInfo"), dict) else {}
        if str(target_info.get("type") or "") != "page":
            return
        if not params.get("waitingForDebugger"):
            return  # existing pages re-attached after open_app's temporary toggle
        target_id = str(target_info.get("targetId") or "")
        if self._creating_app_page or not target_id or target_id in self._known_page_target_ids:
            return
        self._popup_events.append({"target_id": target_id})
        bcdp = self._browser_cdp
        if bcdp is not None:
            try:
                bcdp.send("Target.closeTarget", {"targetId": target_id})
            except Exception:
                pass

    def _wait_for_popup_event(self, timeout_s: float = 1.0) -> None:
        """Pump CDP events briefly so a popup target created by this action is seen."""
        page = self._page
        if page is None:
            return
        deadline = time.monotonic() + timeout_s
        while len(self._popup_events) <= self._popup_mark and time.monotonic() < deadline:
            try:
                page.wait_for_timeout(10)
            except PlaywrightError:
                return

    def _host_is_public(self, hostname: str | None) -> bool:
        """Resolve a request hostname at runtime and require public unicast (V-03).

        Called for every allowed http(s)/ws(s) request and redirect hop when
        the plan sets ``safety.require_public_ips``; there is deliberately no
        positive DNS cache so a rebinding answer cannot be reused.
        """
        host = (hostname or "").strip()
        if not host:
            return False
        try:
            return bool(resolve_public_host(host, getaddrinfo=socket.getaddrinfo))
        except Exception:
            return False

    def _request_host_allowed(self, url: str) -> bool:
        """Public-IP runtime check for http(s)/ws(s) URLs when required."""
        try:
            host = urlsplit(url).hostname
        except ValueError:
            host = None
        return self._host_is_public(host)

    def _ws_origin_allowed(self, url: str) -> bool:
        origin = _web_socket_origin(url)
        if not (
            origin is not None
            and origin in self._allowed_origins
            and (self._allow_remote or _is_loopback_origin(origin))
        ):
            return False
        if self._require_public_ips and not self._request_host_allowed(url):
            return False
        return True

    def _on_web_socket(self, ws_route: Any) -> None:
        try:
            url = str(ws_route.url)
        except Exception:
            url = ""
        if self._ws_origin_allowed(url):
            try:
                server_route = ws_route.connect_to_server()
                self._ws_routes.append(ws_route)
                if server_route is not None:
                    self._ws_routes.append(server_route)
            except Exception:
                try:
                    ws_route.close()
                except Exception:
                    pass
            return
        self._record_blocked(url or "ws:<unknown>", navigation=False)
        try:
            ws_route.close(code=1008, reason="blocked out-of-scope websocket")
        except Exception:
            try:
                ws_route.close()
            except Exception:
                pass

    def _http_origin_allowed(self, url: str) -> bool:
        origin = _origin_of(url)
        if not (
            origin is not None
            and origin in self._allowed_origins
            and (self._allow_remote or _is_loopback_origin(origin))
        ):
            return False
        if self._require_public_ips and not self._request_host_allowed(url):
            return False
        return True

    def _is_main_frame_request(self, params: dict[str, Any]) -> bool:
        try:
            if str(params.get("resourceType") or "") != "Document":
                return False
            frame_id = params.get("frameId")
        except Exception:
            return False
        if self._main_frame_id is not None:
            return str(frame_id) == self._main_frame_id
        return True

    def _record_blocked(self, url: str, *, navigation: bool) -> str:
        redacted = redact_text(url, self._redact_literals)
        self._blocked_requests.append(redacted)
        if navigation:
            self._blocked_navigations.append(redacted)
        return redacted

    def _cdp_continue(self, request_id: str) -> None:
        cdp = self._cdp
        if cdp is None:
            return
        try:
            cdp.send("Fetch.continueRequest", {"requestId": request_id})
        except Exception:
            pass

    def _cdp_fail(self, request_id: str) -> None:
        cdp = self._cdp
        if cdp is None:
            return
        try:
            cdp.send(
                "Fetch.failRequest",
                {"requestId": request_id, "errorReason": "BlockedByClient"},
            )
        except Exception:
            pass

    def _on_cdp_request_paused(self, params: Any) -> None:
        """CDP Fetch guard: every request and every 3xx redirect hop passes here."""
        if not isinstance(params, dict):
            return
        request_id = str(params.get("requestId") or "")
        if not request_id:
            return
        request = params.get("request") if isinstance(params.get("request"), dict) else {}
        url = str(request.get("url") or "")
        lowered = url.lower()
        scheme = lowered.split(":", 1)[0] if ":" in lowered else ""
        if scheme in ("about", "data", "blob"):
            self._cdp_continue(request_id)
            return
        if scheme in ("ws", "wss"):
            # WebSockets are normally governed by route_web_socket; keep the
            # same allow-list here if a handshake ever reaches Fetch.
            if self._ws_origin_allowed(url):
                self._cdp_continue(request_id)
            else:
                self._record_blocked(url, navigation=False)
                self._cdp_fail(request_id)
            return
        if scheme not in ("http", "https"):
            # ftp:, file:, chrome-extension:, ... are never part of an
            # authorized local test target.
            self._record_blocked(url, navigation=False)
            self._cdp_fail(request_id)
            return
        if self._http_origin_allowed(url):
            self._cdp_continue(request_id)
            return
        self._record_blocked(url, navigation=self._is_main_frame_request(params))
        self._cdp_fail(request_id)

    def _child_send(self, session_id: str, method: str, params: dict[str, Any] | None = None) -> None:
        info = self._child_sessions.get(session_id)
        if info is None:
            return
        cdp = info.get("cdp")
        if cdp is None:
            return
        info["next_id"] = int(info.get("next_id", 0)) + 1
        payload: dict[str, Any] = {"id": info["next_id"], "method": method}
        if params is not None:
            payload["params"] = params
        try:
            cdp.send(
                "Target.sendMessageToTarget",
                {
                    "sessionId": session_id,
                    "message": json.dumps(payload, separators=(",", ":")),
                },
            )
        except Exception:
            pass

    def _on_page_target_attached(self, params: Any) -> None:
        """OOPIF/worker child target of the app page: enable Fetch before resuming."""
        if not isinstance(params, dict):
            return
        session_id = str(params.get("sessionId") or "")
        if not session_id:
            return
        target_info = params.get("targetInfo") if isinstance(params.get("targetInfo"), dict) else {}
        self._child_sessions[session_id] = {
            "cdp": self._cdp,
            "next_id": 0,
            "target_id": str(target_info.get("targetId") or ""),
            "kind": str(target_info.get("type") or ""),
        }
        self._child_send(
            session_id,
            "Fetch.enable",
            {"patterns": [{"urlPattern": "*", "requestStage": "Request"}]},
        )
        if params.get("waitingForDebugger"):
            self._child_send(session_id, "Runtime.runIfWaitingForDebugger")

    def _on_page_target_detached(self, params: Any) -> None:
        if isinstance(params, dict):
            session_id = str(params.get("sessionId") or "")
            if session_id:
                self._child_sessions.pop(session_id, None)

    def _on_child_message(self, params: Any) -> None:
        if not isinstance(params, dict):
            return
        session_id = str(params.get("sessionId") or "")
        if session_id not in self._child_sessions:
            return
        try:
            message = json.loads(str(params.get("message") or "{}"))
        except Exception:
            return
        if not isinstance(message, dict):
            return
        if message.get("method") == "Fetch.requestPaused":
            data = message.get("params") if isinstance(message.get("params"), dict) else {}
            self._handle_child_request_paused(session_id, data)

    def _handle_child_request_paused(self, session_id: str, params: dict[str, Any]) -> None:
        """Same origin allow-list for requests made inside OOPIF/worker targets."""
        if session_id not in self._child_sessions:
            return
        request_id = str(params.get("requestId") or "")
        if not request_id:
            return
        request = params.get("request") if isinstance(params.get("request"), dict) else {}
        url = str(request.get("url") or "")
        lowered = url.lower()
        scheme = lowered.split(":", 1)[0] if ":" in lowered else ""
        if scheme in ("about", "data", "blob"):
            self._child_send(session_id, "Fetch.continueRequest", {"requestId": request_id})
            return
        if scheme in ("ws", "wss"):
            if self._ws_origin_allowed(url):
                self._child_send(session_id, "Fetch.continueRequest", {"requestId": request_id})
            else:
                self._record_blocked(url, navigation=False)
                self._child_send(
                    session_id,
                    "Fetch.failRequest",
                    {"requestId": request_id, "errorReason": "BlockedByClient"},
                )
            return
        if scheme not in ("http", "https") or not self._http_origin_allowed(url):
            self._record_blocked(url, navigation=False)
            self._child_send(
                session_id,
                "Fetch.failRequest",
                {"requestId": request_id, "errorReason": "BlockedByClient"},
            )
            return
        self._child_send(session_id, "Fetch.continueRequest", {"requestId": request_id})

    def _stop_screencast(self, cdp: Any) -> None:
        if cdp is None:
            return
        if self._screencast_active:
            try:
                cdp.send("Page.stopScreencast")
            except Exception:
                pass
        self._screencast_active = False

    def _register_screencast(self, cdp: Any) -> None:
        try:
            cdp.on(
                "Page.screencastFrame",
                lambda params, session=cdp: self._on_screencast_frame(session, params),
            )
        except Exception:
            pass

    def _start_screencast(self, cdp: Any) -> None:
        """Best-effort CDP screencast on the same session as the Fetch guard."""
        if self._on_frame is None or cdp is None:
            return
        self._frame_last_bytes = None
        try:
            cdp.send(
                "Page.startScreencast",
                {
                    "format": "jpeg",
                    "quality": int(SCREENCAST_QUALITY),
                    "maxWidth": int(SCREENCAST_MAX_WIDTH),
                    "maxHeight": int(SCREENCAST_MAX_HEIGHT),
                    "everyNthFrame": 1,
                },
            )
            self._screencast_active = True
        except Exception:
            self._screencast_active = False

    def _on_screencast_frame(self, cdp: Any, params: Any) -> None:
        """Ack every frame (Chrome stops sending otherwise); save best-effort."""
        if not isinstance(params, dict):
            return
        session_id = params.get("sessionId")
        if session_id is not None:
            try:
                cdp.send("Page.screencastFrameAck", {"sessionId": session_id})
            except Exception:
                pass
        if self._on_frame is None or self._closed or self._cdp is not cdp:
            return
        captured_ms = int(time.time() * 1000)
        try:
            self._save_screencast_frame(params, captured_ms)
        except Exception:
            # Frame capture must never disturb observe/act or the live journal.
            pass

    def _skip_screencast_frame(self, reason: str) -> None:
        self._frames_skipped += 1
        self._frames_skipped_reasons[reason] = self._frames_skipped_reasons.get(reason, 0) + 1

    def _save_screencast_frame(self, params: dict[str, Any], captured_ms: int) -> None:
        # T-069 (T-030R3 R11): drop frames whose CDP metadata or actual JPEG
        # dimensions disagree with the session viewport (transient page zoom /
        # scale changes shrink the page into a corner while the pointer and
        # ripple overlays stay in viewport coordinates). The frame has already
        # been Acked by _on_screencast_frame; skip without touching save/
        # dedupe/throttle/callback state so the next normal frame saves promptly.
        expected_w = int(self._viewport_w or VIEWPORT_WIDTH)
        expected_h = int(self._viewport_h or VIEWPORT_HEIGHT)
        metadata_reason = _screencast_metadata_reject_reason(
            params.get("metadata"), expected_w, expected_h
        )
        if metadata_reason is not None:
            self._skip_screencast_frame(metadata_reason)
            return
        encoded = params.get("data")
        if not isinstance(encoded, str) or not encoded:
            return
        raw = base64.b64decode(encoded)
        if not raw or not raw.startswith(b"\xff\xd8"):
            return
        dims = _jpeg_sof_dimensions(raw)
        if dims is not None and dims != (expected_w, expected_h):
            self._skip_screencast_frame("jpeg_dimensions")
            return
        # Same-content dedupe against the last saved frame: a static page or a
        # wait must not produce a stream of fake/repeated activity frames.
        if raw == self._frame_last_bytes:
            return
        now_mono = time.monotonic()
        min_interval_ms = float(SCREENCAST_MIN_INTERVAL_MS)
        if (
            self._frame_last_saved_mono
            and (now_mono - self._frame_last_saved_mono) * 1000.0 < min_interval_ms
        ):
            return
        max_frames = int(SCREENCAST_MAX_FRAMES)
        if self._frame_saved >= max_frames:
            return
        case_id = self.case_id
        if not is_safe_identifier(case_id):
            return
        frames_root = (self._run_dir / "live" / "frames").resolve()
        target_dir = (frames_root / case_id).resolve()
        if target_dir.parent != frames_root:
            return
        target_dir.mkdir(parents=True, exist_ok=True)
        seq = self._frame_saved + 1
        name = f"f-{seq:06d}.jpg"
        path = target_dir / name
        if path.resolve().parent != target_dir:
            return
        tmp = target_dir / (name + ".tmp")
        tmp.write_bytes(raw)
        os.replace(tmp, path)
        self._frame_saved = seq
        self._frame_last_bytes = raw
        self._frame_last_saved_mono = now_mono
        callback = self._on_frame
        if callback is not None:
            rel_path = f"live/frames/{case_id}/{name}"
            try:
                callback(case_id, rel_path, captured_ms)
            except Exception:
                pass

    def _detach_cdp(self) -> None:
        cdp = self._cdp
        self._cdp = None
        self._main_frame_id = None
        self._child_sessions = {}
        if cdp is not None:
            self._stop_screencast(cdp)
            try:
                cdp.detach()
            except Exception:
                pass

    def _start(self, seed: dict[str, Any] | None) -> None:
        try:
            page = self._launch()
        except WebExecutorError:
            raise
        except Exception as exc:
            raise WebExecutorError(f"cannot launch real Chrome: {_short(exc)}") from None
        self._attach_page(page)
        try:
            if seed is not None:
                page.goto(entry_with_seed(self._target.entry, seed), wait_until="load", timeout=NAV_TIMEOUT_MS)
                self._wait_frames(page)
                page.goto(self._target.entry, wait_until="load", timeout=NAV_TIMEOUT_MS)
            else:
                page.goto(self._target.entry, wait_until="load", timeout=NAV_TIMEOUT_MS)
            self._wait_frames(page)
            if self._on_frame is not None and self._cdp is not None:
                self._start_screencast(self._cdp)
        except PlaywrightError as exc:
            if self._blocked_navigations:
                raise WebExecutorError(
                    f"blocked out-of-scope navigation: {self._blocked_navigations[0]}"
                ) from None
            raise WebExecutorError(
                f"cannot open target entry {self._target.entry}: {_short(exc)}"
            ) from None

    def _attach_page(self, page: Page) -> None:
        self._detach_cdp()
        self._page = page
        self._app_closed = False
        self._observed_elements = {}
        self._observed_boxes = {}
        self._nav_count = 0
        page.on("framenavigated", self._on_frame_navigated)
        try:
            cdp = page.context.new_cdp_session(page)
            cdp.on("Fetch.requestPaused", self._on_cdp_request_paused)
            cdp.send("Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Request"}]})
            main_frame_id = None
            try:
                tree = cdp.send("Page.getFrameTree")
                frame = (tree.get("frameTree") or {}).get("frame") or {}
                main_frame_id = str(frame.get("id")) if frame.get("id") else None
            except Exception:
                main_frame_id = None
            self._cdp = cdp
            self._main_frame_id = main_frame_id
            self._child_sessions = {}
            cdp.on("Target.attachedToTarget", self._on_page_target_attached)
            cdp.on("Target.detachedFromTarget", self._on_page_target_detached)
            cdp.on("Target.receivedMessageFromTarget", self._on_child_message)
            # OOPIF child targets (cross-site iframes) get their own Fetch guard
            # before they resume (T-020R R-02).
            cdp.send(
                "Target.setAutoAttach",
                {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": False},
            )
            if self._on_frame is not None:
                # Same CDP session as the Fetch guard; startScreencast itself
                # runs once the app page has loaded (see _start / _act_open_app)
                # so the first real frame is the loaded page, not a blank paint.
                self._register_screencast(cdp)
        except Exception as exc:
            raise WebExecutorError(
                f"cannot enable authorized-origin interception: {_short(exc)}"
            ) from None

    def _on_frame_navigated(self, frame: Any) -> None:
        try:
            if self._page is not None and frame == self._page.main_frame:
                self._nav_count += 1
        except Exception:
            pass

    # ------------------------------------------------------------- observation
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

    def _wait_frames(self, page: Page) -> None:
        try:
            page.evaluate(_TWO_FRAMES_JS)
        except PlaywrightError:
            try:
                page.wait_for_timeout(50)
            except PlaywrightError:
                pass

    def _capture(self, page: Page, step: int) -> tuple[dict[str, Any], str]:
        """Read the real page and save the viewport PNG; retries across navigation."""
        deadline = time.monotonic() + CAPTURE_DEADLINE_S
        last_error: Exception | None = None
        while True:
            if page.is_closed():
                raise PlaywrightError("page closed during observation")
            try:
                data = page.evaluate(_SNAPSHOT_JS)
                if isinstance(data, dict):
                    shot_rel = self._paths.screenshot_rel(self.case_id, step)
                    shot_path = self._paths.screenshot_path(self.case_id, step)
                    png = page.screenshot(full_page=False, type="png", timeout=DEFAULT_TIMEOUT_MS)
                    if not png or not png.startswith(b"\x89PNG\r\n\x1a\n"):
                        raise WebExecutorError("screenshot capture returned no PNG data")
                    shot_path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = shot_path.with_name(shot_path.name + ".tmp")
                    tmp.write_bytes(png)
                    os.replace(tmp, shot_path)
                    return data, shot_rel
                last_error = None
            except WebExecutorError:
                raise
            except PlaywrightError as exc:
                if page.is_closed():
                    raise
                if not _is_retryable_snapshot_error(exc):
                    raise
                last_error = exc
            if time.monotonic() >= deadline:
                detail = _short(last_error) if last_error else "document body never became ready"
                raise WebExecutorError(f"page did not settle for observation: {detail}")
            try:
                page.wait_for_timeout(50)
            except PlaywrightError:
                if page.is_closed():
                    raise
                time.sleep(0.05)

    def _mark_page_gone(self) -> None:
        self._detach_cdp()
        self._page = None
        self._app_closed = True
        self._observed_elements = {}
        self._observed_boxes = {}
        self._nav_count = 0

    # ------------------------------------------------------- live geometry meta
    def _blocked_meta(self, base: dict[str, Any] | None = None) -> dict[str, Any]:
        """Attach blocked-request URLs not yet reported by an earlier action.

        This includes subresources blocked while the page was loading before
        the first action, so the first interception always reaches trace/live.
        """
        meta: dict[str, Any] = dict(base or {})
        fresh = self._blocked_requests[self._reported_blocked :]
        if fresh:
            unique: list[str] = []
            for url in fresh:
                if url not in unique:
                    unique.append(url)
            meta["blocked_requests"] = unique[:5]
            self._reported_blocked = len(self._blocked_requests)
        return meta

    def _new_blocked_navigations(self) -> list[str]:
        return list(self._blocked_navigations[self._nav_block_mark :])

    def _observation_box(self, target: str) -> dict[str, float] | None:
        box = self._observed_boxes.get(target)
        return dict(box) if box else None

    def observe(self, step: int) -> Observation:
        step = int(step)
        if self._closed or self._app_closed or self._page is None:
            return self._closed_observation(step)
        page = self._page
        if page.is_closed():
            self._mark_page_gone()
            return self._closed_observation(step)
        try:
            data, shot_rel = self._capture(page, step)
        except PlaywrightError as exc:
            if page.is_closed():
                self._mark_page_gone()
                return self._closed_observation(step)
            raise WebExecutorError(f"cannot observe page: {_short(exc)}") from None
        elements: list[Element] = []
        boxes: dict[str, dict[str, float]] = {}
        for index, item in enumerate(data.get("elements") or []):
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "other")
            if role not in ALLOWED_ROLES:
                role = "other"
            element_id = str(item.get("id") or f"e{index + 1}")
            elements.append(
                Element(
                    id=element_id,
                    role=role,
                    name=str(item.get("name") or ""),
                    value=str(item.get("value") or ""),
                )
            )
            box = _box_dict(item.get("box"))
            if box is not None:
                boxes[element_id] = box
        self._observed_elements = {element.id: element for element in elements}
        self._observed_boxes = boxes
        url = str(data.get("url") or "")
        if not url:
            try:
                url = page.url
            except PlaywrightError:
                url = ""
        try:
            vw = int(data.get("w") or VIEWPORT_WIDTH)
            vh = int(data.get("h") or VIEWPORT_HEIGHT)
        except (TypeError, ValueError):
            vw, vh = VIEWPORT_WIDTH, VIEWPORT_HEIGHT
        self._viewport_w = vw
        self._viewport_h = vh
        return Observation(
            step=step,
            url=url,
            title=str(data.get("title") or ""),
            app_state="open",
            text=str(data.get("text") or "")[:TEXT_LIMIT],
            elements=elements,
            screenshot=shot_rel,
            ts=utc_now(),
            viewport={"width": vw, "height": vh},
        )

    def _safe_observe(self, step: int) -> Observation | None:
        try:
            return self.observe(step)
        except Exception:
            return None

    # ----------------------------------------------------------------- actions
    def _settle(self, page: Page, nav_before: int, initial_wait_ms: int = POST_ACTION_MS) -> None:
        if initial_wait_ms:
            try:
                page.wait_for_timeout(initial_wait_ms)
            except PlaywrightError:
                return
        if self._nav_count != nav_before:
            try:
                page.wait_for_load_state("load", timeout=NAV_TIMEOUT_MS)
                page.wait_for_timeout(40)
            except PlaywrightError:
                pass
        self._wait_frames(page)

    def _node_handle(self, page: Page, target: str) -> ElementHandle | None:
        handle = page.evaluate_handle(_NODE_JS, target)
        element = handle.as_element()
        if element is None:
            try:
                handle.dispose()
            except Exception:
                pass
            return None
        return element

    def _resolve_target(self, page: Page, target: str) -> dict[str, Any] | None:
        info = page.evaluate(_RESOLVE_JS, {"id": target})
        return info if isinstance(info, dict) else None

    def _finalize_popups(self, hint_url: str | None) -> None:
        """Record the attempted URL of any popup closed during the current action."""
        attempts = len(self._popup_events) - self._popup_mark
        if attempts > 0 and hint_url:
            lowered = hint_url.lower()
            scheme = lowered.split(":", 1)[0] if ":" in lowered else ""
            if scheme in ("http", "https"):
                if not self._http_origin_allowed(hint_url):
                    self._record_blocked(hint_url, navigation=False)
            elif scheme:
                self._record_blocked(hint_url, navigation=False)
        self._popup_mark = len(self._popup_events)

    def _finish_action(
        self, step: int, meta_base: dict[str, Any], popup_hint: str | None = None
    ) -> ActionResult:
        """Observe the resulting view and apply the blocked-navigation rule."""
        observation = self.observe(step)
        self._finalize_popups(popup_hint)
        meta = self._blocked_meta(meta_base)
        blocked_navs = self._new_blocked_navigations()
        if blocked_navs:
            return ActionResult(
                ok=False,
                observation=observation,
                error=f"blocked out-of-scope navigation: {blocked_navs[0]}",
                meta=meta,
            )
        return ActionResult(ok=True, observation=observation, meta=meta)

    def _dispatch_mouse_moved(self, x: float, y: float) -> None:
        cdp = self._cdp
        if cdp is None:
            raise WebExecutorError("pointer move requires a live page CDP session")
        cdp.send(
            "Input.dispatchMouseEvent",
            {
                "type": "mouseMoved",
                "x": float(x),
                "y": float(y),
                "button": "none",
                "buttons": 0,
            },
        )

    def _move_timestamp(self, move_start: float, previous_ms: int) -> int:
        elapsed = int(round((time.monotonic() - move_start) * 1000))
        return max(elapsed, int(previous_ms) + 1)

    def _move_pointer(self, target_x: float, target_y: float) -> tuple[list[list[Any]], float]:
        """Move the real pointer via CDP mouseMoved samples; return [[x, y, t_ms], ...]."""
        vw = float(self._viewport_w or VIEWPORT_WIDTH)
        vh = float(self._viewport_h or VIEWPORT_HEIGHT)
        if self._pointer_pos is None:
            sx, sy = vw / 2.0, vh / 2.0
        else:
            sx, sy = self._pointer_pos
        tx, ty = float(target_x), float(target_y)
        dist = math.hypot(tx - sx, ty - sy)
        duration_ms = int(round(min(360.0, max(120.0, 120.0 + dist * 0.18))))
        segments = 8 if dist < 80 else 10 if dist < 250 else 12 if dist < 600 else 14
        start = time.monotonic()
        # moves[0] is the true current pointer position, dispatched as a real move.
        self._dispatch_mouse_moved(sx, sy)
        moves: list[list[Any]] = [[sx, sy, 0]]
        for index in range(1, segments + 1):
            target_time = start + (duration_ms / 1000.0) * (index / segments)
            remaining = target_time - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            if index == segments:
                px, py = tx, ty
            else:
                eased = _ease_in_out_cubic(index / segments)
                px = sx + (tx - sx) * eased
                py = sy + (ty - sy) * eased
                px = min(max(px, 0.0), max(0.0, vw - 1.0))
                py = min(max(py, 0.0), max(0.0, vh - 1.0))
                px, py = round(px, 2), round(py, 2)
            self._dispatch_mouse_moved(px, py)
            t_ms = max(int(round((time.monotonic() - start) * 1000)), int(moves[-1][2]))
            moves.append([px, py, t_ms])
        self._pointer_pos = (tx, ty)
        return moves, start

    def _move_and_reverify(
        self, page: Page, target: str, info: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, list[list[Any]] | None, str | None]:
        """Move to the target center, then re-check the real DOM/hit target.

        Hover-triggered menus/layout shifts must never cause a click at a stale
        position: if the element moved, dispatch a real correction move to the
        fresh center and verify once more; otherwise return a stale-target error.
        """
        x, y = float(info["x"]), float(info["y"])
        try:
            moves, move_start = self._move_pointer(x, y)
        except (PlaywrightError, WebExecutorError) as exc:
            return None, None, f"stale target: pointer move failed: {_short(exc)}"
        verified: dict[str, Any] | None = None
        for attempt in range(2):
            try:
                recheck = self._resolve_target(page, target)
            except PlaywrightError as exc:
                return None, None, f"stale target: {_short(exc)}"
            if recheck is None or recheck.get("error"):
                reason = recheck.get("error") if isinstance(recheck, dict) else "target could not be resolved"
                return None, None, f"stale target: {reason}"
            fx, fy = float(recheck["x"]), float(recheck["y"])
            lx, ly = float(moves[-1][0]), float(moves[-1][1])
            dx, dy = abs(fx - lx), abs(fy - ly)
            if dx <= 0.5 and dy <= 0.5:
                if dx > 1e-6 or dy > 1e-6:
                    try:
                        self._dispatch_mouse_moved(fx, fy)
                    except (PlaywrightError, WebExecutorError) as exc:
                        return None, None, f"stale target: pointer move failed: {_short(exc)}"
                    moves.append([fx, fy, self._move_timestamp(move_start, int(moves[-1][2]))])
                    self._pointer_pos = (fx, fy)
                verified = recheck
                break
            if attempt == 0:
                try:
                    self._dispatch_mouse_moved(fx, fy)
                except (PlaywrightError, WebExecutorError) as exc:
                    return None, None, f"stale target: pointer move failed: {_short(exc)}"
                moves.append([fx, fy, self._move_timestamp(move_start, int(moves[-1][2]))])
                self._pointer_pos = (fx, fy)
                continue
            return None, None, "stale target: target moved during pointer move"
        if verified is None:
            return None, None, "stale target: target could not be verified after pointer move"
        return verified, moves, None

    def _act_targeted(self, action: Action, step: int) -> ActionResult:
        page = self._page
        if page is None:
            return ActionResult(
                ok=False,
                observation=self._closed_observation(step),
                error="app is closed",
                meta={},
            )
        target = action.target or ""
        element = self._observed_elements.get(target)
        if element is None:
            return ActionResult(
                ok=False,
                observation=self.observe(step),
                error=f"stale target: {target} is not in the latest observation",
                meta=self._blocked_meta({"element_box": None}),
            )
        observation_box = self._observation_box(target)
        extra_patterns = _load_extra_irreversible_patterns(self._run_dir)
        if action.type in ("click", "select"):
            # Runtime irreversible-action guard (docs/contracts.md section 15.1):
            # judged only from the latest real observation of this target.
            matched = match_irreversible(
                element.name,
                element.value,
                extra_patterns=extra_patterns,
            )
            if matched is not None:
                return ActionResult(
                    ok=False,
                    observation=self.observe(step),
                    error=f"safety-blocked: {matched} in {element.name}",
                    meta=self._blocked_meta({"element_box": observation_box}),
                )
        try:
            info = self._resolve_target(page, target)
        except PlaywrightError as exc:
            return ActionResult(
                ok=False,
                observation=self._safe_observe(step),
                error=f"stale target: {_short(exc)}",
                meta=self._blocked_meta({"element_box": observation_box}),
            )
        if info is None or info.get("error"):
            reason = info.get("error") if isinstance(info, dict) else "target could not be resolved"
            return ActionResult(
                ok=False,
                observation=self.observe(step),
                error=f"stale target: {reason}",
                meta=self._blocked_meta({"element_box": observation_box}),
            )
        box = _box_dict(info.get("box"))
        x, y = float(info["x"]), float(info["y"])

        # Validate everything that must fail before the pointer moves.
        chosen_option: dict[str, Any] | None = None
        if action.type == "fill":
            if info.get("readonly"):
                return ActionResult(
                    ok=False,
                    observation=self.observe(step),
                    error=f"target is read-only: {target}",
                    meta=self._blocked_meta({"element_box": box}),
                )
            if not info.get("editable"):
                return ActionResult(
                    ok=False,
                    observation=self.observe(step),
                    error=f"target is not editable: {target} ({info.get('tag')})",
                    meta=self._blocked_meta({"element_box": box}),
                )
        elif action.type == "select":
            options = info.get("options")
            if not isinstance(options, list):
                return ActionResult(
                    ok=False,
                    observation=self.observe(step),
                    error=f"target is not a select element: {target} ({info.get('tag')})",
                    meta=self._blocked_meta({"element_box": box}),
                )
            requested = action.value or ""
            enabled = [o for o in options if isinstance(o, dict) and not o.get("disabled")]
            chosen = next((o for o in enabled if str(o.get("value")) == requested), None)
            if chosen is None:
                chosen = next(
                    (o for o in enabled if str(o.get("label") or "").strip() == requested.strip()),
                    None,
                )
            if chosen is None:
                available = [str(o.get("value")) for o in enabled]
                return ActionResult(
                    ok=False,
                    observation=self.observe(step),
                    error=f"invalid option value for {target}: {requested!r}; available: {available}",
                    meta=self._blocked_meta({"element_box": box}),
                )
            # N-01: the chosen option's value and visible label are also checked
            # before selecting, so a harmless-looking select cannot bypass the guard.
            option_value = str(chosen.get("value") or "")
            option_label = str(chosen.get("label") or "").strip() or option_value
            option_match = match_irreversible(
                option_value,
                option_label,
                extra_patterns=extra_patterns,
            )
            if option_match is not None:
                return ActionResult(
                    ok=False,
                    observation=self.observe(step),
                    error=f"safety-blocked: {option_match} in {option_label}",
                    meta=self._blocked_meta({"element_box": box}),
                )
            chosen_option = chosen

        if action.type not in ("click", "fill", "select"):
            return ActionResult(
                ok=False,
                observation=self.observe(step),
                error=f"unsupported targeted action: {action.type}",
                meta=self._blocked_meta({}),
            )

        # Real controlled pointer movement + post-move hit re-verification.
        verified, moves, stale_error = self._move_and_reverify(page, target, info)
        if verified is None or moves is None:
            return ActionResult(
                ok=False,
                observation=self.observe(step),
                error=stale_error or "stale target: target could not be verified after pointer move",
                meta=self._blocked_meta({"element_box": box}),
            )
        info = verified
        box = _box_dict(info.get("box"))
        x, y = float(info["x"]), float(info["y"])

        if action.type == "click":
            hit = {"x": x, "y": y}
            popup_hint = _popup_hint_from_info(info)
            try:
                nav_before = self._nav_count
                page.mouse.click(x, y)
                self._settle(page, nav_before)
                if popup_hint:
                    self._wait_for_popup_event()
            except PlaywrightError as exc:
                return ActionResult(
                    ok=False,
                    observation=self._safe_observe(step),
                    error=f"click failed: {_short(exc)}",
                    meta=self._blocked_meta({"element_box": box}),
                )
            return self._finish_action(
                step,
                {"hit": hit, "element_box": box, "moves": moves},
                popup_hint=popup_hint,
            )

        if action.type == "fill":
            handle_el: ElementHandle | None = None
            try:
                handle_el = self._node_handle(page, target)
                if handle_el is None:
                    return ActionResult(
                        ok=False,
                        observation=self.observe(step),
                        error=f"stale target: {target} is no longer attached",
                        meta=self._blocked_meta({"element_box": box}),
                    )
                nav_before = self._nav_count
                handle_el.fill(action.text if action.text is not None else "", timeout=DEFAULT_TIMEOUT_MS)
                self._settle(page, nav_before)
            except PlaywrightError as exc:
                return ActionResult(
                    ok=False,
                    observation=self._safe_observe(step),
                    error=f"fill failed: {_short(exc)}",
                    meta=self._blocked_meta({"element_box": box}),
                )
            finally:
                if handle_el is not None:
                    try:
                        handle_el.dispose()
                    except Exception:
                        pass
            return self._finish_action(
                step,
                {"focus": {"x": x, "y": y}, "element_box": box, "moves": moves},
            )

        if action.type == "select" and chosen_option is not None:
            handle_el = None
            try:
                handle_el = self._node_handle(page, target)
                if handle_el is None:
                    return ActionResult(
                        ok=False,
                        observation=self.observe(step),
                        error=f"stale target: {target} is no longer attached",
                        meta=self._blocked_meta({"element_box": box}),
                    )
                nav_before = self._nav_count
                handle_el.select_option(
                    value=str(chosen_option.get("value")), timeout=DEFAULT_TIMEOUT_MS
                )
                self._settle(page, nav_before)
            except PlaywrightError as exc:
                return ActionResult(
                    ok=False,
                    observation=self._safe_observe(step),
                    error=f"select failed: {_short(exc)}",
                    meta=self._blocked_meta({"element_box": box}),
                )
            finally:
                if handle_el is not None:
                    try:
                        handle_el.dispose()
                    except Exception:
                        pass
            return self._finish_action(
                step,
                {"hit": {"x": x, "y": y}, "element_box": box, "moves": moves},
            )

        return ActionResult(
            ok=False,
            observation=self.observe(step),
            error=f"unsupported targeted action: {action.type}",
            meta=self._blocked_meta({}),
        )

    def _act_press_key(self, action: Action, step: int) -> ActionResult:
        page = self._page
        if page is None:
            return ActionResult(
                ok=False,
                observation=self._closed_observation(step),
                error="app is closed",
                meta={},
            )
        key = action.key or ""
        popup_hint: str | None = None
        if _is_activating_key(key):
            # N-02: activating keys (Enter / NumpadEnter / Space) must not
            # activate a focused irreversible control (e.g. Tab -> Enter).
            try:
                focused = page.evaluate(_FOCUSED_JS)
            except PlaywrightError as exc:
                return ActionResult(
                    ok=False,
                    observation=self._safe_observe(step),
                    error=f"press_key safety check failed: {_short(exc)}",
                    meta=self._blocked_meta({}),
                )
            if isinstance(focused, dict):
                focused_name = str(focused.get("name") or "").strip()
                focused_value = str(focused.get("value") or "")
                matched = match_irreversible(
                    focused_name,
                    focused_value,
                    extra_patterns=_load_extra_irreversible_patterns(self._run_dir),
                )
                if matched is not None:
                    label = focused_name or str(focused.get("tag") or "focused element")
                    return ActionResult(
                        ok=False,
                        observation=self.observe(step),
                        error=f"safety-blocked: {matched} in {label}",
                        meta=self._blocked_meta({"element_box": _box_dict(focused.get("box"))}),
                    )
                popup_hint = _popup_hint_from_info(focused)
        try:
            nav_before = self._nav_count
            page.keyboard.press(key)
            self._settle(page, nav_before)
            if popup_hint:
                self._wait_for_popup_event()
        except PlaywrightError as exc:
            return ActionResult(
                ok=False,
                observation=self._safe_observe(step),
                error=f"press_key failed: {_short(exc)}",
                meta=self._blocked_meta({}),
            )
        return self._finish_action(step, {}, popup_hint=popup_hint)

    def _act_wait(self, step: int) -> ActionResult:
        if self._closed or self._app_closed or self._page is None or self._page.is_closed():
            if self._page is not None and self._page.is_closed():
                self._mark_page_gone()
            return ActionResult(ok=True, observation=self._closed_observation(step), meta={})
        page = self._page
        try:
            nav_before = self._nav_count
            page.wait_for_timeout(WAIT_ACTION_MS)
            self._settle(page, nav_before, initial_wait_ms=0)
        except PlaywrightError as exc:
            return ActionResult(
                ok=False,
                observation=self._safe_observe(step),
                error=f"wait failed: {_short(exc)}",
                meta=self._blocked_meta({}),
            )
        return self._finish_action(step, {})

    def _act_close_app(self, step: int) -> ActionResult:
        if self._closed:
            return ActionResult(
                ok=False, observation=self._closed_observation(step), error="session is closed", meta={}
            )
        page = self._page
        if page is None or self._app_closed:
            self._mark_page_gone()
            return ActionResult(ok=True, observation=self._closed_observation(step), meta=self._blocked_meta({}))
        try:
            page.close()
        except PlaywrightError as exc:
            if not page.is_closed():
                return ActionResult(
                    ok=False,
                    observation=self._safe_observe(step),
                    error=f"close_app failed: {_short(exc)}",
                    meta=self._blocked_meta({}),
                )
        self._mark_page_gone()
        return ActionResult(ok=True, observation=self._closed_observation(step), meta=self._blocked_meta({}))

    def _act_open_app(self, step: int) -> ActionResult:
        if self._closed:
            return ActionResult(
                ok=False, observation=self._closed_observation(step), error="session is closed", meta={}
            )
        # An open_app while the app is already open starts a fresh page/tab for
        # target.entry; the old page is closed first so only one app page lives.
        if self._page is not None:
            try:
                if not self._page.is_closed():
                    self._page.close()
            except PlaywrightError:
                pass
            self._page = None
        self._app_closed = True
        self._observed_elements = {}
        self._observed_boxes = {}
        context = self._context
        if context is None:
            return ActionResult(
                ok=False,
                observation=self._closed_observation(step),
                error="open_app failed: no browser context",
                meta={},
            )
        page: Page | None = None
        try:
            self._creating_app_page = True
            self._popup_guard_ready = False
            try:
                # New page targets are paused by the popup guard; briefly turn
                # auto-attach off while creating our own app page, then restore.
                self._send_browser_auto_attach(False)
                page = context.new_page()
            finally:
                self._creating_app_page = False
                try:
                    self._send_browser_auto_attach(True)
                except Exception:
                    pass
                self._popup_guard_ready = True
            self._attach_page(page)
            page.goto(self._target.entry, wait_until="load", timeout=NAV_TIMEOUT_MS)
            self._wait_frames(page)
            if self._on_frame is not None and self._cdp is not None:
                self._start_screencast(self._cdp)
        except (PlaywrightError, WebExecutorError) as exc:
            if page is not None:
                try:
                    page.close()
                except PlaywrightError:
                    pass
            self._mark_page_gone()
            blocked_navs = self._new_blocked_navigations()
            if blocked_navs:
                return ActionResult(
                    ok=False,
                    observation=self._closed_observation(step),
                    error=f"blocked out-of-scope navigation: {blocked_navs[0]}",
                    meta=self._blocked_meta({}),
                )
            return ActionResult(
                ok=False,
                observation=self._closed_observation(step),
                error=f"open_app failed: {_short(exc)}",
                meta=self._blocked_meta({}),
            )
        return self._finish_action(step, {})

    def act(self, action: Action, step: int) -> ActionResult:
        step = int(step)
        if self._closed:
            return ActionResult(
                ok=False, observation=self._closed_observation(step), error="session is closed", meta={}
            )
        if self._stop_event.is_set():
            return ActionResult(
                ok=False, observation=self._safe_observe(step), error="session stopped", meta={}
            )
        validation = action.validate()
        if validation:
            return ActionResult(
                ok=False,
                observation=self._safe_observe(step),
                error=f"invalid action: {validation}",
                meta={},
            )
        kind = action.type
        self._nav_block_mark = len(self._blocked_navigations)
        self._popup_mark = len(self._popup_events)
        try:
            if kind in ("done", "blocked"):
                observation = self.observe(step)
                self._finalize_popups(None)
                return ActionResult(ok=True, observation=observation, meta=self._blocked_meta({}))
            if kind == "close_app":
                return self._act_close_app(step)
            if kind == "open_app":
                return self._act_open_app(step)
            if kind == "wait":
                return self._act_wait(step)
            if self._app_closed or self._page is None:
                return ActionResult(
                    ok=False,
                    observation=self._closed_observation(step),
                    error="app is closed: use open_app first",
                    meta=self._blocked_meta({}),
                )
            if self._page.is_closed():
                self._mark_page_gone()
                return ActionResult(
                    ok=False,
                    observation=self._closed_observation(step),
                    error="app is closed: use open_app first",
                    meta=self._blocked_meta({}),
                )
            if kind in ("click", "fill", "select"):
                return self._act_targeted(action, step)
            if kind == "press_key":
                return self._act_press_key(action, step)
            return ActionResult(
                ok=False,
                observation=self._safe_observe(step),
                error=f"unsupported action: {kind}",
                meta=self._blocked_meta({}),
            )
        except WebExecutorError as exc:
            return ActionResult(
                ok=False, observation=self._safe_observe(step), error=_short(exc), meta=self._blocked_meta({})
            )
        except PlaywrightError as exc:
            return ActionResult(
                ok=False, observation=self._safe_observe(step), error=_short(exc), meta=self._blocked_meta({})
            )

    # --------------------------------------------------------------- lifecycle
    def stop(self) -> None:
        """Stop issuing UI actions immediately (thread-safe; read-only observes stay allowed)."""
        self._stop_event.set()

    def close(self) -> None:
        """Shut down this session's Chrome process and profile resources."""
        if self._closed:
            return
        self._closed = True
        self._stop_event.set()
        context, pw = self._context, self._playwright
        self._context = None
        self._page = None
        self._playwright = None
        self._detach_cdp()
        self._app_closed = True
        self._observed_elements = {}
        self._observed_boxes = {}
        self._ws_routes = []
        self._browser_cdp = None
        self._popup_guard_ready = False
        self._child_sessions = {}
        if context is not None:
            try:
                context.close()
            except Exception:
                pass
        if pw is not None:
            try:
                pw.stop()
            except Exception:
                pass


class WebExecutor:
    """Creates isolated real-Chrome sessions for web cases of one run."""

    def __init__(self, run_dir: Path | str, target: Target, on_frame: Any = None) -> None:
        if target.platform != "web":
            raise WebExecutorError(
                f"WebExecutor supports platform='web' only (got {target.platform!r}); "
                "desktop/mobile platforms are not verified"
            )
        parsed = urlsplit(target.entry)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise WebExecutorError(f"target.entry must be an http(s) URL (got {target.entry!r})")
        if on_frame is not None and not callable(on_frame):
            raise WebExecutorError("on_frame must be callable or None")
        self.run_dir = Path(run_dir)
        self.target = target
        self.on_frame = on_frame

    def start_session(self, case: Case, user: UserProfile) -> WebSession:
        """Launch an isolated real Chrome for (case, user).

        Each case gets its own persistent profile under
        ``<run_dir>/browser/<case_id>/``. When the target uses
        ``seed_scheme="url-query-b64json"`` and the user carries a seed, the
        seed URL is opened first and the clean entry becomes step 0.
        An unsafe ``case_id`` raises ``WebExecutorError`` before any profile
        directory or browser resource is created.
        """
        case_id = _validate_case_id(getattr(case, "case_id", None))
        session = WebSession(
            run_dir=self.run_dir,
            target=self.target,
            case_id=case_id,
            on_frame=self.on_frame,
        )
        seed = user.seed if self.target.seed_scheme == "url-query-b64json" else None
        try:
            session._start(seed)
        except Exception:
            session.close()
            raise
        return session
