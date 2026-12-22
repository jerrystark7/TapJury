"""Plan runner for TapJury core.

Implements docs/contracts.md sections 5-7 and 11:

- validates the plan and creates the run directory with ``plan.json`` and
  ``run.json``;
- runs every ``must`` case concurrently in its own isolated session (at most 3
  worker threads);
- drives the operating AI user through the executor and the LLM client;
- writes ``sessions/<case_id>/trace.jsonl`` and ``session.json``;
- judges each case independently and validates the judge output;
- honours ``control.json`` and ``stop_event``;
- writes ``verdicts.json`` and the final ``run.json`` and returns a
  ``RunOutcome`` including the CLI exit code.
"""
from __future__ import annotations

import json
import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

from tapjury import __version__
from tapjury.core.llm import LLMClient, LLMError  # noqa: F401  (LLMError re-exported)
from tapjury.core.models import ModelConfig, make_llm_client
from tapjury.core.prompts import build_judge_request, build_operator_request
from tapjury.core.verdict import (
    blocked_verdict,
    evidence_reference_problems,
    finalize_verdict,
    not_run_verdict,
)
from tapjury.shared.executor import Action, Element, Observation
from tapjury.shared.models import (
    SCHEMA_VERSION,
    Case,
    Plan,
    PlanError,
    Platform,
    Result,
    Scope,
    UserProfile,
)
from tapjury.shared.live import LiveJournal
from tapjury.shared.paths import RunPaths, is_safe_run_id, new_run_id, utc_now
from tapjury.shared.redact import redact_text
from tapjury.shared.safety import SAFETY_BLOCKED_PREFIX

MAX_WORKERS = 3
DEFAULT_MAX_STEPS = 20
OPERATOR_MAX_TOKENS = 1024
JUDGE_MAX_TOKENS = 2048
JUDGE_PARSE_ATTEMPTS = 2  # initial call + one retry on unparseable output
JUDGE_EVIDENCE_REJUDGE_ATTEMPTS = 1  # one limited re-judgment for invalid evidence refs


@dataclass
class RunOutcome:
    """Result of ``run_plan`` (frozen shape in docs/contracts.md section 11)."""

    run_dir: Path
    run_id: str
    status: str
    verdicts: list[dict[str, Any]]
    exit_code: int


class _StopState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._reason: str | None = None

    def record(self, reason: str) -> None:
        if not reason:
            return
        with self._lock:
            if self._reason is None:
                self._reason = reason

    @property
    def reason(self) -> str | None:
        with self._lock:
            return self._reason

    @property
    def triggered(self) -> bool:
        return self.reason is not None


_RESERVED_EVENT_KEYS = frozenset(
    {"ts", "case_id", "kind", "step", "attempt", "event", "ok", "screenshot", "viewport"}
)


def _redact_event_value(value: Any, literals: tuple[str, ...], key: str | None = None) -> Any:
    if key in _RESERVED_EVENT_KEYS:
        return value
    if isinstance(value, str):
        return redact_text(value, literals)
    if isinstance(value, list):
        return [_redact_event_value(item, literals) for item in value]
    if isinstance(value, dict):
        return {
            k: _redact_event_value(v, literals, k) for k, v in value.items()
        }
    return value


class _TraceWriter:
    def __init__(self, path: Path, case_id: str, literals: Iterable[str]) -> None:
        self.path = path
        self.case_id = case_id
        self.literals = tuple(str(item) for item in literals if str(item))
        self.events: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = path.open("w", encoding="utf-8")

    def _write(self, fields: dict[str, Any]) -> None:
        payload: dict[str, Any] = {
            "ts": utc_now(),
            "case_id": self.case_id,
        }
        payload.update(fields)
        payload = _redact_event_value(payload, self.literals)
        with self._lock:
            if self._fh is None:
                return
            self.events.append(payload)
            self._fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self._fh.flush()

    def observation(self, obs: Observation, step: int | None = None) -> None:
        fields: dict[str, Any] = {
            "kind": "observation",
            "step": int(obs.step if step is None else step),
            "url": obs.url,
            "title": obs.title,
            "app_state": obs.app_state,
            "text": obs.text,
            "elements": [element.to_dict() for element in obs.elements],
            "screenshot": obs.screenshot,
        }
        if obs.viewport is not None:
            fields["viewport"] = obs.viewport
        self._write(fields)

    def decision(self, step: int, attempt: int, thought: str, action: dict[str, Any]) -> None:
        self._write(
            {
                "kind": "decision",
                "step": int(step),
                "attempt": int(attempt),
                "thought": thought,
                "action": dict(action or {}),
            }
        )

    def action(self, step: int, action: dict[str, Any], ok: bool, error: str | None) -> None:
        self._write(
            {
                "kind": "action",
                "step": int(step),
                "action": dict(action or {}),
                "ok": bool(ok),
                "error": error if error else None,
            }
        )

    def event(self, step: int, name: str, detail: str = "") -> None:
        self._write(
            {
                "kind": "event",
                "step": int(step),
                "event": name,
                "detail": str(detail or ""),
            }
        )

    def close(self) -> None:
        with self._lock:
            if self._fh is not None:
                try:
                    self._fh.close()
                finally:
                    self._fh = None


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _write_json(path: Path, data: Any) -> None:
    _atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _session_meta(
    case: Case,
    status: str,
    finish_reason: str,
    steps: int,
    started_at: str,
    finished_at: str,
    operator_summary: str,
    literals: tuple[str, ...] = (),
) -> dict[str, Any]:
    return {
        "case_id": case.case_id,
        "user_id": case.user_id,
        "status": status,
        "finish_reason": finish_reason,
        "steps": int(steps),
        "started_at": started_at,
        "finished_at": finished_at,
        "operator_summary": redact_text(operator_summary or "", literals),
    }


def _collect_literals(plan: Plan, llm: Any) -> tuple[str, ...]:
    literals: list[str] = []
    for item in plan.safety.redact:
        text = str(item).strip() if item is not None else ""
        if text:
            literals.append(text)
    secret_fn = getattr(llm, "secret_literals", None)
    if callable(secret_fn):
        try:
            for item in secret_fn():
                text = str(item)
                if text:
                    literals.append(text)
        except Exception:
            pass
    return tuple(dict.fromkeys(literals))


def _error_detail(exc: BaseException, literals: tuple[str, ...]) -> str:
    text = str(exc).strip() or type(exc).__name__
    text = redact_text(text, literals)
    if len(text) > 1000:
        text = text[:1000] + "…"
    return text


def _llm_unavailable_reason(llm: Any, literals: tuple[str, ...]) -> str | None:
    missing = None
    missing_fn = getattr(llm, "missing_config", None)
    if callable(missing_fn):
        try:
            found = missing_fn()
            if found:
                missing = [str(item) for item in found if str(item)]
        except Exception:
            missing = None
    if missing:
        reason_fn = getattr(llm, "unavailable_reason", None)
        if callable(reason_fn):
            try:
                reason = reason_fn()
                if isinstance(reason, str) and reason.strip():
                    return redact_text(reason.strip(), literals)
            except Exception:
                pass
        reason = "模型不可用：未配置 " + "、".join(missing)
        return redact_text(reason, literals)

    available = getattr(llm, "available", True)
    if callable(available):
        try:
            available = available()
        except Exception:
            available = True
    configured = getattr(llm, "configured", None)
    if available is False or configured is False:
        reason_fn = getattr(llm, "unavailable_reason", None)
        if callable(reason_fn):
            try:
                reason = reason_fn()
                if isinstance(reason, str) and reason.strip():
                    return redact_text(reason.strip(), literals)
            except Exception:
                pass
        return "模型不可用：未配置 LLM 客户端"
    return None


def _read_control(path: Path) -> tuple[str, str] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    action = data.get("action")
    if action == "stop_all":
        return ("stop_all", "")
    if action == "stop_case":
        case_id = data.get("case_id")
        if isinstance(case_id, str) and case_id.strip():
            return ("stop_case", case_id.strip())
    return None


def _active_stop(
    case_id: str,
    paths: RunPaths,
    stop_event: threading.Event | None,
) -> str | None:
    if stop_event is not None and stop_event.is_set():
        return "signal:SIGINT"
    control = _read_control(paths.control)
    if control is not None:
        action, target = control
        if action == "stop_all":
            return "control:stop_all"
        if action == "stop_case" and target == case_id:
            return f"control:stop_case:{case_id}"
    return None


def _normalize_obs(raw: Any, step: int) -> Observation:
    if raw is None:
        raise ValueError("executor returned no observation")
    if isinstance(raw, dict):
        raw = Observation.from_dict(raw)
    elements: list[Element] = []
    for item in getattr(raw, "elements", None) or []:
        if isinstance(item, Element):
            elements.append(
                Element(id=item.id, role=item.role, name=item.name, value=item.value)
            )
        elif isinstance(item, dict):
            elements.append(Element.from_dict(item))
    viewport_raw = getattr(raw, "viewport", None)
    viewport: dict[str, int] | None = None
    if isinstance(viewport_raw, dict):
        width = viewport_raw.get("width")
        height = viewport_raw.get("height")
        if (
            isinstance(width, int)
            and not isinstance(width, bool)
            and isinstance(height, int)
            and not isinstance(height, bool)
        ):
            viewport = {"width": width, "height": height}
    return Observation(
        step=int(step),
        url=str(getattr(raw, "url", "") or ""),
        title=str(getattr(raw, "title", "") or ""),
        app_state=str(getattr(raw, "app_state", "open") or "open"),
        text=str(getattr(raw, "text", "") or ""),
        elements=elements,
        screenshot=getattr(raw, "screenshot", None),
        ts=str(getattr(raw, "ts", "") or ""),
        viewport=viewport,
    )


def _observation_brief(obs: Observation, literals: tuple[str, ...]) -> str:
    if obs.app_state == "closed":
        return "应用已关闭"
    text = redact_text(obs.text or "", literals)
    if len(text) > 200:
        text = text[:200] + "…"
    return text


def _truncate_text(text: str, limit: int) -> str:
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _redact_live_data(value: Any, literals: tuple[str, ...]) -> Any:
    if isinstance(value, str):
        return redact_text(value, literals)
    if isinstance(value, list):
        return [_redact_live_data(item, literals) for item in value]
    if isinstance(value, dict):
        return {
            key: _redact_live_data(item, literals) for key, item in value.items()
        }
    return value


def _emit_live(
    journal: LiveJournal,
    event_type: str,
    literals: tuple[str, ...],
    *,
    case_id: str | None = None,
    data: dict[str, Any] | None = None,
) -> None:
    journal.emit(
        event_type,
        case_id=case_id,
        data=_redact_live_data(data or {}, literals),
    )


def _live_status(
    journal: LiveJournal,
    literals: tuple[str, ...],
    case_id: str,
    state: str,
    label: str,
) -> None:
    _emit_live(
        journal,
        "status",
        literals,
        case_id=case_id,
        data={"state": state, "label": label},
    )


def _live_case_started(
    journal: LiveJournal,
    literals: tuple[str, ...],
    case: Case,
    user: UserProfile,
) -> None:
    _emit_live(
        journal,
        "case_started",
        literals,
        case_id=case.case_id,
        data={
            "case_id": case.case_id,
            "user_id": case.user_id,
            "user_name": user.name,
            "goal": case.goal,
            "priority": case.priority,
            "title": case.title,
        },
    )


def _live_observation(
    journal: LiveJournal,
    literals: tuple[str, ...],
    case_id: str,
    obs: Observation,
    step: int | None = None,
) -> None:
    text = _truncate_text(redact_text(obs.text or "", literals), 400)
    _emit_live(
        journal,
        "observation",
        literals,
        case_id=case_id,
        data={
            "step": int(obs.step if step is None else step),
            "app_state": obs.app_state,
            "url": obs.url,
            "title": obs.title,
            "screenshot": obs.screenshot,
            "viewport": obs.viewport,
            "text": text,
        },
    )


def _describe_action(
    action: Action,
    element: Element | None,
    literals: tuple[str, ...],
) -> str:
    def target_name() -> str:
        if element is not None and element.name:
            return redact_text(element.name, literals)
        if action.target:
            return redact_text(str(action.target), literals)
        return "元素"

    kind = action.type
    if kind == "click":
        return f"点击「{target_name()}」"
    if kind == "fill":
        text = redact_text(str(action.text or ""), literals)
        text = text.replace("\r", " ").replace("\n", " ")
        text = _truncate_text(text, 60)
        return f"在「{target_name()}」输入：{text}"
    if kind == "select":
        return f"选择「{target_name()}」"
    if kind == "press_key":
        return f"按键 {redact_text(str(action.key or ''), literals)}"
    if kind == "wait":
        return "等待"
    if kind == "open_app":
        return "重新打开应用"
    if kind == "close_app":
        return "关闭应用"
    if kind == "done":
        return "完成"
    if kind == "blocked":
        reason = redact_text(str(action.reason or ""), literals).strip()
        return f"受阻：{reason}" if reason else "受阻"
    return redact_text(str(kind), literals)


MAX_ACTION_MOVES = 64
MAX_BLOCKED_REQUESTS = 5


def _is_finite_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def _validated_moves(raw: Any) -> list[list[Any]] | None:
    """Return validated pointer samples or None when the whole field is invalid.

    Contract v3 §2 samples are ``[[x, y, t_ms], ...]``; two-value ``[x, y]``
    samples are also accepted for compatibility. Values are kept as provided
    (finite int/float, no bool), ``t_ms`` must be non-decreasing, and lists
    longer than ``MAX_ACTION_MOVES`` are rejected. Any invalid entry
    invalidates the field so the runner drops ``moves`` without failing the
    action event.
    """
    if not isinstance(raw, list) or len(raw) > MAX_ACTION_MOVES:
        return None
    moves: list[list[Any]] = []
    last_t: int | float | None = None
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) not in (2, 3):
            return None
        if not all(_is_finite_number(value) for value in item):
            return None
        if len(item) == 3:
            t_ms = item[2]
            if last_t is not None and t_ms < last_t:
                return None
            last_t = t_ms
        moves.append(list(item))
    return moves


def _validated_blocked_requests(
    raw: Any, literals: tuple[str, ...]
) -> list[str] | None:
    if not isinstance(raw, list):
        return None
    if not all(isinstance(item, str) for item in raw):
        return None
    return [redact_text(item, literals) for item in raw[:MAX_BLOCKED_REQUESTS]]


def _validated_optional_ms(value: Any) -> int | float | None:
    if not _is_finite_number(value) or value < 0:
        return None
    return value


def _live_action(
    journal: LiveJournal,
    literals: tuple[str, ...],
    case_id: str,
    step: int,
    action: Action,
    ok: bool,
    error_text: str | None,
    observation: Observation | None,
    meta: Any,
) -> None:
    element: Element | None = None
    if observation is not None and action.target:
        for item in observation.elements:
            if item.id == action.target:
                element = item
                break
    target_data = (
        {"id": element.id, "role": element.role, "name": element.name}
        if element is not None
        else None
    )
    meta_dict = meta if isinstance(meta, dict) else {}

    def geometry(key: str) -> dict[str, Any] | None:
        value = meta_dict.get(key)
        return value if isinstance(value, dict) else None

    data: dict[str, Any] = {
        "step": int(step),
        "type": action.type,
        "ok": bool(ok),
        "error": error_text if error_text else None,
        "description": _describe_action(action, element, literals),
        "target": target_data,
        "hit": geometry("hit"),
        "focus": geometry("focus"),
        "scroll": geometry("scroll"),
        "element_box": geometry("element_box"),
    }
    if "moves" in meta_dict:
        moves = _validated_moves(meta_dict.get("moves"))
        if moves is not None:
            data["moves"] = moves
    if "blocked_requests" in meta_dict:
        blocked_requests = _validated_blocked_requests(
            meta_dict.get("blocked_requests"), literals
        )
        if blocked_requests is not None:
            data["blocked_requests"] = blocked_requests
    for key in ("t_ms", "duration_ms"):
        if key in meta_dict:
            number = _validated_optional_ms(meta_dict.get(key))
            if number is not None:
                data[key] = number

    _emit_live(
        journal,
        "action",
        literals,
        case_id=case_id,
        data=data,
    )


def _live_verdict(
    journal: LiveJournal,
    literals: tuple[str, ...],
    verdict: dict[str, Any],
) -> None:
    issue = verdict.get("issue")
    issue_data = None
    if isinstance(issue, dict):
        issue_data = {
            "category": issue.get("category"),
            "priority": issue.get("priority"),
            "title": issue.get("title"),
        }
    _emit_live(
        journal,
        "verdict",
        literals,
        case_id=verdict.get("case_id"),
        data={
            "case_id": verdict.get("case_id"),
            "result": verdict.get("result"),
            "reason": verdict.get("reason") or "",
            "issue": issue_data,
            "missing": list(verdict.get("missing") or []),
        },
    )


def _live_terminal_status(finish_reason: str) -> tuple[str, str]:
    mapping = {
        "done": ("done", "已完成"),
        "blocked": ("blocked", "受阻"),
        "max_steps": ("done", "达到步数上限"),
        "stopped": ("stopped", "已停止"),
        "llm_error": ("error", "模型连接中断"),
        "executor_error": ("error", "执行器错误"),
    }
    return mapping.get(finish_reason, ("error", "出错"))


def _emit_run_started(
    journal: LiveJournal,
    plan: Plan,
    literals: tuple[str, ...],
) -> None:
    users_by_id = {user.user_id: user for user in plan.users}
    users_data = [
        {
            "user_id": user.user_id,
            "name": user.name,
            "color_index": index % 5,
        }
        for index, user in enumerate(plan.users)
    ]
    cases_data = []
    for case in plan.cases:
        user = users_by_id.get(case.user_id)
        cases_data.append(
            {
                "case_id": case.case_id,
                "user_id": case.user_id,
                "user_name": user.name if user is not None else "",
                "title": case.title,
                "priority": case.priority,
                "scope": case.scope,
                "goal": case.goal,
            }
        )
    target = plan.target
    _emit_live(
        journal,
        "run_started",
        literals,
        data={
            "target": {
                "name": target.name,
                "entry": target.entry,
                "version": target.version,
                "platform": target.platform,
            },
            "users": users_data,
            "cases": cases_data,
            "must_total": len(plan.must_cases()),
            "explore_total": len(plan.explore_cases()),
        },
    )


def _emit_run_finished(
    journal: LiveJournal,
    literals: tuple[str, ...],
    status: str,
) -> None:
    try:
        _emit_live(
            journal,
            "run_finished",
            literals,
            data={"status": status},
        )
    except Exception:
        pass


def _parse_json_object(text: Any) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(text, str):
        return None, "模型输出不是文本"
    raw = text.strip()
    if not raw:
        return None, "模型输出为空"
    candidates: list[str] = [raw]
    if raw.startswith("```"):
        lines = raw.splitlines()
        body_lines = lines[1:]
        if body_lines and body_lines[-1].strip().startswith("```"):
            body_lines = body_lines[:-1]
        if body_lines:
            candidates.append("\n".join(body_lines).strip())
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end > start:
        candidate = raw[start : end + 1]
        if candidate not in candidates:
            candidates.append(candidate)
    last_error = "无法解析为 JSON 对象"
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except (json.JSONDecodeError, TypeError) as exc:
            last_error = f"JSON 解析失败：{getattr(exc, 'msg', str(exc))}"
            continue
        if isinstance(parsed, dict):
            return parsed, None
        last_error = "JSON 输出必须是对象"
    return None, last_error


def _parse_operator_output(
    raw: Any,
) -> tuple[str | None, dict[str, Any] | None, str | None]:
    data, err = _parse_json_object(raw)
    if data is None:
        return None, None, err
    thought_value = data.get("thought", "")
    thought = thought_value if isinstance(thought_value, str) else (
        "" if thought_value is None else str(thought_value)
    )
    action_value = data.get("action")
    if not isinstance(action_value, dict):
        return thought, None, "缺少 action 对象"
    return thought, action_value, None


def _observed_steps(trace_events: list[dict[str, Any]]) -> set[int]:
    steps: set[int] = set()
    for event in trace_events:
        if (
            isinstance(event, dict)
            and event.get("kind") == "observation"
            and isinstance(event.get("step"), int)
            and not isinstance(event.get("step"), bool)
        ):
            steps.add(event["step"])
    return steps


def _safe_stop(session: Any) -> None:
    try:
        session.stop()
    except Exception:
        pass


def _safe_close(session: Any) -> None:
    if session is None:
        return
    try:
        session.close()
    except Exception:
        pass


REVIEW_FINISH_REASONS = frozenset({"stopped", "blocked"})


def _format_rejudge_correction(
    case: Case,
    problems: list[str],
    observed_steps: set[int],
) -> str:
    required_ids = [cp.id for cp in case.evidence_required]
    steps = [str(step) for step in sorted(observed_steps)]
    lines = [
        "证据引用校验未通过（同一证据、同一轨迹重判；不新增操作，不臆测轨迹之外的内容）：",
    ]
    lines.extend(f"- {problem}" for problem in problems)
    lines.append(
        "合法检查点 id 列表（evidence[].checkpoint 必须逐字使用）："
        + ("、".join(required_ids) or "（无）")
    )
    lines.append(
        "可引用的整数步（轨迹中存在 observation）："
        + ("、".join(steps) or "（无）")
    )
    lines.append(
        "要求：仅为每个必须检查点引用上述合法 id（逐字一致），step 只能取上述整数步，"
        "summary 非空；FAIL 仍需完整 issue。请基于同一轨迹重新输出完整 JSON。"
    )
    return "\n".join(lines)


def _request_judge_verdict(
    case: Case,
    trace_events: list[dict[str, Any]],
    observed_steps: set[int],
    *,
    finish_reason: str,
    operator_summary: str,
    llm: Any,
    literals: tuple[str, ...],
    review: bool,
) -> dict[str, Any]:
    label = "复核判定" if review else "判定"
    correction: str | None = None
    last_error = ""
    parse_attempts_left = JUDGE_PARSE_ATTEMPTS
    rejudge_left = JUDGE_EVIDENCE_REJUDGE_ATTEMPTS
    rejudge_pending: dict[str, Any] | None = None
    in_rejudge = False

    def finalize(data: dict[str, Any]) -> dict[str, Any]:
        return finalize_verdict(
            case,
            data,
            observed_steps,
            operator_finished_by=finish_reason,
            operator_summary=operator_summary,
            redact_literals=literals,
        )

    def blocked_unavailable(detail: str) -> dict[str, Any]:
        reason = f"{label}模型不可用：{detail}"
        return blocked_verdict(
            case,
            reason=reason,
            missing=[reason],
            operator_finished_by=finish_reason,
            operator_summary=operator_summary,
            redact_literals=literals,
        )

    def blocked_unparseable(error: str) -> dict[str, Any]:
        reason = f"{label}模型输出无法解析：{error}"
        return blocked_verdict(
            case,
            reason=reason,
            missing=[f"{label}输出无法解析：{error}"],
            operator_finished_by=finish_reason,
            operator_summary=operator_summary,
            redact_literals=literals,
        )

    while True:
        system, messages = build_judge_request(
            case,
            trace_events,
            finish_reason=finish_reason,
            operator_summary=operator_summary,
            redact_literals=literals,
            correction=correction,
            review=review,
        )
        try:
            raw = llm.complete(system=system, messages=messages, max_tokens=JUDGE_MAX_TOKENS)
        except Exception as exc:
            detail = _error_detail(exc, literals)
            if in_rejudge and rejudge_pending is not None:
                # The limited re-judgment itself failed. Keep strict validation:
                # the earlier PASS/FAIL still lacks complete legal references
                # and is downgraded to BLOCKED by finalize_verdict.
                return finalize(rejudge_pending)
            return blocked_unavailable(detail)

        data, parse_error = _parse_json_object(raw)
        normalized: str | None = None
        if data is not None:
            raw_verdict = data.get("verdict")
            if (
                isinstance(raw_verdict, str)
                and raw_verdict.strip().upper() in {"PASS", "FAIL", "BLOCKED"}
            ):
                normalized = raw_verdict.strip().upper()

        if data is None or normalized is None:
            error = (
                parse_error
                if data is None
                else "verdict 必须是 PASS、FAIL 或 BLOCKED"
            )
            last_error = error or f"{label}输出无法解析"
            if in_rejudge:
                # At most one re-judgment call: never retry it again. Fall back
                # to the original payload so finalize_verdict reports exactly
                # which checkpoint references are missing/invalid.
                if rejudge_pending is not None:
                    return finalize(rejudge_pending)
                return blocked_unparseable(last_error)
            parse_attempts_left -= 1
            if parse_attempts_left > 0:
                correction = last_error
                continue
            return blocked_unparseable(last_error)

        data = dict(data)
        data["verdict"] = normalized

        if normalized in ("PASS", "FAIL"):
            problems = evidence_reference_problems(case, data, observed_steps)
            if problems and rejudge_left > 0:
                rejudge_left -= 1
                rejudge_pending = data
                in_rejudge = True
                correction = _format_rejudge_correction(
                    case, problems, observed_steps
                )
                continue
            return finalize(data)
        return finalize(data)


def _blocked_after_review(
    case: Case,
    *,
    finish_reason: str,
    operator_summary: str,
    review_verdict: dict[str, Any],
    literals: tuple[str, ...],
) -> dict[str, Any]:
    review_result = str(review_verdict.get("result") or "BLOCKED")
    review_reason = str(review_verdict.get("reason") or "").strip()
    review_missing = [
        str(item).strip()
        for item in (review_verdict.get("missing") or [])
        if str(item).strip()
    ]
    missing = [f"独立复核结论：{review_result}"]
    if review_reason:
        missing.append(f"复核理由：{review_reason}")
    missing.extend(review_missing)
    reason = (
        f"停止/受阻会话（{finish_reason}）的独立复核未维持 FAIL"
        f"（复核结论：{review_result}）"
    )
    if review_reason:
        reason += f"：{review_reason}"
    return blocked_verdict(
        case,
        reason=reason,
        missing=missing,
        operator_finished_by=finish_reason,
        operator_summary=operator_summary,
        redact_literals=literals,
    )


def _judge_case(
    case: Case,
    trace_events: list[dict[str, Any]],
    *,
    finish_reason: str,
    operator_summary: str,
    llm: Any,
    literals: tuple[str, ...],
) -> dict[str, Any]:
    observed_steps = _observed_steps(trace_events)
    verdict = _request_judge_verdict(
        case,
        trace_events,
        observed_steps,
        finish_reason=finish_reason,
        operator_summary=operator_summary,
        llm=llm,
        literals=literals,
        review=False,
    )
    if verdict.get("result") != "FAIL":
        return verdict
    finished_by = str((verdict.get("operator") or {}).get("finished_by") or finish_reason)
    if finished_by not in REVIEW_FINISH_REASONS:
        return verdict
    review_verdict = _request_judge_verdict(
        case,
        trace_events,
        observed_steps,
        finish_reason=finish_reason,
        operator_summary=operator_summary,
        llm=llm,
        literals=literals,
        review=True,
    )
    if review_verdict.get("result") == "FAIL":
        # Both independent judgments agree on FAIL with complete checkpoint
        # evidence: keep the original FAIL verdict, updating judged_at to
        # include the review pass.
        kept = dict(verdict)
        kept["judged_at"] = utc_now()
        return kept
    return _blocked_after_review(
        case,
        finish_reason=finish_reason,
        operator_summary=operator_summary,
        review_verdict=review_verdict,
        literals=literals,
    )


def _run_case_worker(
    case: Case,
    user: UserProfile,
    paths: RunPaths,
    executor: Any,
    llm: Any,
    max_steps: int,
    stop_event: threading.Event | None,
    stop_state: _StopState,
    literals: tuple[str, ...],
    journal: LiveJournal,
) -> dict[str, Any]:
    _live_case_started(journal, literals, case, user)
    # Stop control is checked before a session is ever started.
    pre_stop = _active_stop(case.case_id, paths, stop_event)
    if pre_stop:
        stop_state.record(pre_stop)
        verdict = not_run_verdict(
            case,
            reason="停止时尚未开始",
            operator_finished_by="stopped",
            redact_literals=literals,
        )
        _live_status(journal, literals, case.case_id, "stopped", "停止时尚未开始")
        _live_verdict(journal, literals, verdict)
        return verdict

    started_at = utc_now()
    paths.session_dir(case.case_id).mkdir(parents=True, exist_ok=True)
    trace = _TraceWriter(paths.trace_path(case.case_id), case.case_id, literals)
    session: Any = None
    finish_reason: str | None = None
    finish_detail = ""
    operator_summary = ""
    last_thought = ""
    current_step = 0
    current_obs: Observation | None = None

    try:
        try:
            session = executor.start_session(case, user)
        except Exception as exc:
            detail = _error_detail(exc, literals)
            trace.event(0, "executor_error", detail)
            trace.event(0, "session_end", "executor_error")
            trace.close()
            _write_json(
                paths.session_meta(case.case_id),
                _session_meta(
                    case, "error", "executor_error", 0, started_at, utc_now(), "", literals
                ),
            )
            verdict = blocked_verdict(
                case,
                reason=f"执行器无法启动会话：{detail}",
                missing=["执行器未能启动会话"],
                operator_finished_by="executor_error",
                operator_summary="",
                redact_literals=literals,
            )
            _live_status(journal, literals, case.case_id, "error", "执行器错误")
            _live_verdict(journal, literals, verdict)
            return verdict

        trace.event(0, "session_start", "")
        try:
            raw_obs = session.observe(0)
            current_obs = _normalize_obs(raw_obs, 0)
        except Exception as exc:
            detail = _error_detail(exc, literals)
            trace.event(0, "executor_error", detail)
            trace.event(0, "session_end", "executor_error")
            trace.close()
            _write_json(
                paths.session_meta(case.case_id),
                _session_meta(
                    case, "error", "executor_error", 0, started_at, utc_now(), "", literals
                ),
            )
            verdict = blocked_verdict(
                case,
                reason=f"执行器未产生任何观察：{detail}",
                missing=["未获得初始界面观察"],
                operator_finished_by="executor_error",
                operator_summary="",
                redact_literals=literals,
            )
            _live_status(journal, literals, case.case_id, "error", "执行器错误")
            _live_verdict(journal, literals, verdict)
            return verdict
        trace.observation(current_obs)
        _live_observation(journal, literals, case.case_id, current_obs)

        history: list[dict[str, Any]] = []
        retry_attempt = 1

        for round_no in range(1, max_steps + 1):
            stop_reason = _active_stop(case.case_id, paths, stop_event)
            if stop_reason:
                stop_state.record(stop_reason)
                trace.event(current_step, "stopped", stop_reason)
                _safe_stop(session)
                finish_reason = "stopped"
                finish_detail = stop_reason
                operator_summary = last_thought
                break

            system, messages = build_operator_request(
                case,
                user,
                current_obs,
                history,
                redact_literals=literals,
            )
            _live_status(
                journal, literals, case.case_id, "thinking", "正在判断下一步"
            )
            try:
                raw = llm.complete(
                    system=system,
                    messages=messages,
                    max_tokens=OPERATOR_MAX_TOKENS,
                )
            except Exception as exc:
                detail = _error_detail(exc, literals)
                trace.event(current_step, "llm_error", detail)
                finish_reason = "llm_error"
                finish_detail = detail
                operator_summary = last_thought
                break

            thought, action_dict, parse_error = _parse_operator_output(raw)
            if parse_error or action_dict is None:
                error_text = parse_error or "缺少 action 对象"
                thought_text = (
                    thought
                    if thought is not None
                    else (raw if isinstance(raw, str) else "")
                )
                last_thought = thought_text
                trace.decision(round_no, retry_attempt, thought_text, {})
                trace.action(round_no, {}, False, error_text)
                history.append(
                    {
                        "step": round_no,
                        "thought": thought_text,
                        "action": {},
                        "ok": False,
                        "error": error_text,
                        "observation": None,
                    }
                )
                current_step = round_no
                retry_attempt += 1
                continue

            thought = thought or ""
            last_thought = thought
            trace.decision(round_no, retry_attempt, thought, action_dict)
            action = Action.from_dict(action_dict)
            validation_error = action.validate()
            if validation_error:
                trace.action(round_no, action_dict, False, validation_error)
                history.append(
                    {
                        "step": round_no,
                        "thought": thought,
                        "action": action_dict,
                        "ok": False,
                        "error": validation_error,
                        "observation": None,
                    }
                )
                current_step = round_no
                retry_attempt += 1
                continue

            stop_reason = _active_stop(case.case_id, paths, stop_event)
            if stop_reason:
                stop_state.record(stop_reason)
                trace.action(round_no, action_dict, False, "stopped before action")
                trace.event(round_no, "stopped", stop_reason)
                _safe_stop(session)
                current_step = round_no
                finish_reason = "stopped"
                finish_detail = stop_reason
                operator_summary = last_thought
                break

            if action.type in ("click", "fill", "select"):
                allowed_ids = (
                    {element.id for element in current_obs.elements}
                    if current_obs.app_state == "open"
                    else set()
                )
                if action.target not in allowed_ids:
                    error_text = (
                        f"invalid target: {action.target!r} "
                        "not in latest observation elements"
                    )
                    trace.action(round_no, action_dict, False, error_text)
                    history.append(
                        {
                            "step": round_no,
                            "thought": thought,
                            "action": action_dict,
                            "ok": False,
                            "error": error_text,
                            "observation": None,
                        }
                    )
                    current_step = round_no
                    retry_attempt += 1
                    continue

            try:
                result = session.act(action, round_no)
            except Exception as exc:
                detail = _error_detail(exc, literals)
                error_text = f"executor error: {detail}"
                trace.action(round_no, action_dict, False, error_text)
                _live_action(
                    journal,
                    literals,
                    case.case_id,
                    round_no,
                    action,
                    False,
                    error_text,
                    current_obs,
                    None,
                )
                trace.event(round_no, "executor_error", detail)
                current_step = round_no
                finish_reason = "executor_error"
                finish_detail = detail
                operator_summary = last_thought
                break

            if result is None:
                detail = "执行器未返回结果"
                error_text = f"executor error: {detail}"
                trace.action(round_no, action_dict, False, error_text)
                _live_action(
                    journal,
                    literals,
                    case.case_id,
                    round_no,
                    action,
                    False,
                    error_text,
                    current_obs,
                    None,
                )
                trace.event(round_no, "executor_error", detail)
                current_step = round_no
                finish_reason = "executor_error"
                finish_detail = detail
                operator_summary = last_thought
                break

            ok = bool(getattr(result, "ok", False))
            error_raw = getattr(result, "error", None)
            error_text = (
                redact_text(str(error_raw), literals) if error_raw else None
            )
            safety_blocked = error_raw is not None and str(error_raw).startswith(
                SAFETY_BLOCKED_PREFIX
            )
            if safety_blocked:
                ok = False
            trace.action(round_no, action_dict, ok, error_text)
            if safety_blocked:
                trace.event(round_no, "safety_blocked", error_text or "")
            _live_action(
                journal,
                literals,
                case.case_id,
                round_no,
                action,
                ok,
                error_text,
                current_obs,
                getattr(result, "meta", None),
            )
            current_step = round_no
            new_obs_raw = getattr(result, "observation", None)
            if new_obs_raw is None:
                detail = "执行器未返回观察"
                trace.event(round_no, "executor_error", detail)
                finish_reason = "executor_error"
                finish_detail = detail
                operator_summary = last_thought
                break
            try:
                new_obs = _normalize_obs(new_obs_raw, round_no)
            except Exception as exc:
                detail = _error_detail(exc, literals)
                trace.event(round_no, "executor_error", detail)
                finish_reason = "executor_error"
                finish_detail = detail
                operator_summary = last_thought
                break

            trace.observation(new_obs)
            _live_observation(journal, literals, case.case_id, new_obs)
            current_obs = new_obs
            history.append(
                {
                    "step": round_no,
                    "thought": thought,
                    "action": action_dict,
                    "ok": ok,
                    "error": error_text,
                    "observation": _observation_brief(new_obs, literals),
                }
            )
            retry_attempt = 1

            if action.type == "done":
                operator_summary = (
                    action.summary
                    if isinstance(action.summary, str) and action.summary.strip()
                    else thought
                )
                trace.event(round_no, "operator_done", operator_summary)
                finish_reason = "done"
                break
            if action.type == "blocked":
                blocked_text = (
                    action.reason
                    if isinstance(action.reason, str) and action.reason.strip()
                    else thought
                )
                operator_summary = blocked_text
                trace.event(round_no, "operator_blocked", blocked_text)
                finish_reason = "blocked"
                break
            if round_no == max_steps:
                trace.event(round_no, "max_steps", f"达到步数上限 {max_steps}")
                finish_reason = "max_steps"
                operator_summary = last_thought
                break

        if finish_reason is None:
            # Loop exhausted through invalid/retried rounds at the step limit.
            trace.event(current_step, "max_steps", f"达到步数上限 {max_steps}")
            finish_reason = "max_steps"
            operator_summary = last_thought

        trace.event(current_step, "session_end", finish_reason)
        session_status = (
            "stopped"
            if finish_reason == "stopped"
            else ("error" if finish_reason in ("llm_error", "executor_error") else "finished")
        )
        finished_at = utc_now()
        trace_events = list(trace.events)
        trace.close()
        _safe_close(session)
        session = None
        _write_json(
            paths.session_meta(case.case_id),
            _session_meta(
                case,
                session_status,
                finish_reason,
                current_step,
                started_at,
                finished_at,
                operator_summary,
                literals,
            ),
        )

        observed_steps = _observed_steps(trace_events)
        live_state, live_label = _live_terminal_status(finish_reason)
        _live_status(journal, literals, case.case_id, live_state, live_label)
        if finish_reason == "llm_error":
            reason = f"操作者模型不可用或出错：{finish_detail}"
            verdict = blocked_verdict(
                case,
                reason=reason,
                missing=[reason],
                operator_finished_by="llm_error",
                operator_summary=operator_summary,
                redact_literals=literals,
            )
        elif not observed_steps:
            reason = (
                f"执行器未产生任何观察：{finish_detail}"
                if finish_detail
                else "执行器未产生任何观察"
            )
            verdict = blocked_verdict(
                case,
                reason=reason,
                missing=["未获得任何界面观察"],
                operator_finished_by=finish_reason,
                operator_summary=operator_summary,
                redact_literals=literals,
            )
        else:
            verdict = _judge_case(
                case,
                trace_events,
                finish_reason=finish_reason,
                operator_summary=operator_summary,
                llm=llm,
                literals=literals,
            )
        _live_verdict(journal, literals, verdict)
        return verdict
    finally:
        if session is not None:
            _safe_close(session)
        trace.close()


def _write_unavailable_cases(
    cases: list[Case],
    paths: RunPaths,
    reason: str,
    literals: tuple[str, ...],
    journal: LiveJournal,
    plan: Plan,
) -> list[dict[str, Any]]:
    verdicts: list[dict[str, Any]] = []
    for case in cases:
        user = plan.user(case.user_id)
        _live_case_started(journal, literals, case, user)
        _live_status(journal, literals, case.case_id, "blocked", "模型不可用")
        case_started = utc_now()
        paths.session_dir(case.case_id).mkdir(parents=True, exist_ok=True)
        trace = _TraceWriter(paths.trace_path(case.case_id), case.case_id, literals)
        trace.event(0, "llm_error", reason)
        trace.event(0, "session_end", "llm_error")
        trace.close()
        _write_json(
            paths.session_meta(case.case_id),
            _session_meta(
                case,
                "error",
                "llm_error",
                0,
                case_started,
                utc_now(),
                "",
                literals,
            ),
        )
        verdict = blocked_verdict(
            case,
            reason=reason,
            missing=[reason],
            operator_finished_by="llm_error",
            operator_summary="",
            redact_literals=literals,
        )
        verdicts.append(verdict)
        _live_verdict(journal, literals, verdict)
    return verdicts


def _compute_exit_code(verdicts: list[dict[str, Any]]) -> int:
    if not verdicts:
        return 2
    results = [str(item.get("result", "")) for item in verdicts]
    if any(result == Result.FAIL.value for result in results):
        return 1
    if any(result != Result.PASS.value for result in results):
        return 2
    return 0


def _cases_run(verdicts: list[dict[str, Any]]) -> list[str]:
    return [
        str(item.get("case_id"))
        for item in verdicts
        if item.get("result") != Result.NOT_RUN.value
    ]


def run_plan(
    plan_path: Path | str,
    runs_dir: Path | str,
    *,
    run_id: str | None = None,
    max_steps: int = DEFAULT_MAX_STEPS,
    executor: Any = None,
    llm: Any = None,
    retest_of: dict[str, Any] | None = None,
    case_ids: list[str] | None = None,
    stop_event: threading.Event | None = None,
    model_config: ModelConfig | Mapping[str, Any] | None = None,
) -> RunOutcome:
    """Run a TapJury plan and write all run artifacts (see docs/contracts.md)."""
    plan = Plan.load(plan_path)

    if not isinstance(max_steps, int) or isinstance(max_steps, bool) or max_steps < 1:
        raise PlanError("max_steps must be a positive integer")
    if retest_of is not None and not isinstance(retest_of, dict):
        raise PlanError("retest_of must be an object or null")

    snapshot = plan
    if case_ids is not None:
        if not isinstance(case_ids, (list, tuple)) or not case_ids:
            raise PlanError("case_ids must be a non-empty list of must case ids")
        requested = [str(item).strip() for item in case_ids]
        if any(not item for item in requested):
            raise PlanError("case_ids must not contain empty ids")
        by_id = {case.case_id: case for case in plan.cases}
        for cid in requested:
            if cid not in by_id:
                raise PlanError(f"unknown case_id in case_ids: {cid}")
            if by_id[cid].scope != Scope.MUST.value:
                raise PlanError(f"case {cid} is not a must case")
        selected = set(requested)
        plan_data = plan.to_dict()
        plan_data["cases"] = [
            case.to_dict()
            for case in plan.cases
            if case.case_id in selected and case.scope == Scope.MUST.value
        ]
        snapshot = Plan.from_dict(plan_data)
        snapshot.validate()

    if executor is None and snapshot.target.platform != Platform.WEB.value:
        raise PlanError(
            f"平台 {snapshot.target.platform!r} 尚未支持/未验证；当前仅支持 web"
        )

    if llm is not None:
        llm_client = llm
    else:
        try:
            llm_client = make_llm_client(model_config)
        except (TypeError, ValueError) as exc:
            raise PlanError(f"模型配置无效：{exc}") from None

    if run_id is not None:
        if not is_safe_run_id(run_id):
            raise PlanError(f"invalid run_id: {run_id!r}")
        chosen_run_id = run_id
    else:
        chosen_run_id = new_run_id()
        if not is_safe_run_id(chosen_run_id):
            raise PlanError(f"invalid run_id: {chosen_run_id!r}")

    runs_root = Path(runs_dir).resolve()
    run_dir = Path(runs_dir) / chosen_run_id
    try:
        resolved_run_dir = run_dir.resolve()
    except OSError as exc:
        raise PlanError(f"cannot resolve run directory {run_dir}: {exc}") from None
    if resolved_run_dir == runs_root or not resolved_run_dir.is_relative_to(runs_root):
        raise PlanError(f"run directory escapes runs_dir: {run_dir}")
    if run_dir.exists():
        raise PlanError(f"run directory already exists: {run_dir}")
    try:
        run_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise PlanError(f"run directory already exists: {run_dir}") from None
    except OSError as exc:
        raise PlanError(
            f"cannot create run directory {run_dir}: {exc.strerror or exc}"
        ) from None

    paths = RunPaths(run_dir)
    run_started = utc_now()
    _atomic_write_text(
        paths.plan, json.dumps(snapshot.to_dict(), ensure_ascii=False, indent=2) + "\n"
    )
    must_cases = snapshot.must_cases()
    planned_ids = [case.case_id for case in must_cases]

    def build_run_meta(
        *,
        status: str,
        finished_at: str | None,
        stop_reason: str | None,
        cases_run: list[str],
    ) -> dict[str, Any]:
        target = snapshot.target
        return {
            "schema_version": SCHEMA_VERSION,
            "run_id": chosen_run_id,
            "plan_id": snapshot.plan_id,
            "tapjury_version": __version__,
            "product": {
                "name": target.name,
                "version": target.version,
                "platform": target.platform,
                "entry": target.entry,
                "environment": target.environment,
            },
            "started_at": run_started,
            "finished_at": finished_at,
            "status": status,
            "stop_reason": stop_reason,
            "retest_of": retest_of,
            "cases_planned": planned_ids,
            "cases_run": cases_run,
        }

    _write_json(
        paths.run_meta,
        build_run_meta(
            status="error", finished_at=None, stop_reason=None, cases_run=[]
        ),
    )

    literals = _collect_literals(snapshot, llm_client)
    journal = LiveJournal(run_dir, chosen_run_id, redact_literals=literals)
    _emit_run_started(journal, snapshot, literals)

    try:
        unavailable_reason = _llm_unavailable_reason(llm_client, literals)
        if unavailable_reason:
            verdicts = _write_unavailable_cases(
                must_cases,
                paths,
                unavailable_reason,
                literals,
                journal,
                snapshot,
            )
            _write_json(
                paths.verdicts,
                {
                    "schema_version": SCHEMA_VERSION,
                    "run_id": chosen_run_id,
                    "verdicts": verdicts,
                },
            )
            status = "completed"
            exit_code = _compute_exit_code(verdicts)
            _write_json(
                paths.run_meta,
                build_run_meta(
                    status=status,
                    finished_at=utc_now(),
                    stop_reason=None,
                    cases_run=_cases_run(verdicts),
                ),
            )
            _emit_run_finished(journal, literals, status)
            return RunOutcome(
                run_dir=run_dir,
                run_id=chosen_run_id,
                status=status,
                verdicts=verdicts,
                exit_code=exit_code,
            )

        actual_executor = executor
        if actual_executor is None:
            try:
                from tapjury.web import WebExecutor
            except Exception as exc:  # pragma: no cover - integration with TJWeb
                raise PlanError(
                    f"无法加载 Web 执行器 tapjury.web.WebExecutor：{exc}"
                ) from None
            actual_executor = WebExecutor(run_dir, snapshot.target)
        stop_state = _StopState()
        results: list[dict[str, Any] | None] = [None] * len(must_cases)

        def submit_worker(index: int, case: Case) -> tuple[int, dict[str, Any]]:
            user = snapshot.user(case.user_id)
            verdict = _run_case_worker(
                case,
                user,
                paths,
                actual_executor,
                llm_client,
                max_steps,
                stop_event,
                stop_state,
                literals,
                journal,
            )
            return index, verdict

        workers = min(MAX_WORKERS, max(1, len(must_cases)))
        with ThreadPoolExecutor(
            max_workers=workers, thread_name_prefix="tapjury-core"
        ) as pool:
            futures = [
                pool.submit(submit_worker, index, case)
                for index, case in enumerate(must_cases)
            ]
            for future in as_completed(futures):
                index, verdict = future.result()
                results[index] = verdict

        verdicts = [item for item in results if item is not None]
        _write_json(
            paths.verdicts,
            {
                "schema_version": SCHEMA_VERSION,
                "run_id": chosen_run_id,
                "verdicts": verdicts,
            },
        )
        status = "stopped" if stop_state.triggered else "completed"
        exit_code = _compute_exit_code(verdicts)
        _write_json(
            paths.run_meta,
            build_run_meta(
                status=status,
                finished_at=utc_now(),
                stop_reason=stop_state.reason,
                cases_run=_cases_run(verdicts),
            ),
        )
        _emit_run_finished(journal, literals, status)
        return RunOutcome(
            run_dir=run_dir,
            run_id=chosen_run_id,
            status=status,
            verdicts=verdicts,
            exit_code=exit_code,
        )
    except PlanError:
        _emit_run_finished(journal, literals, "error")
        raise
    except Exception:
        try:
            _write_json(
                paths.run_meta,
                build_run_meta(
                    status="error",
                    finished_at=utc_now(),
                    stop_reason=None,
                    cases_run=[],
                ),
            )
        except Exception:
            pass
        _emit_run_finished(journal, literals, "error")
        return RunOutcome(
            run_dir=run_dir,
            run_id=chosen_run_id,
            status="error",
            verdicts=[],
            exit_code=4,
        )
    finally:
        try:
            journal.close()
        except Exception:
            pass
