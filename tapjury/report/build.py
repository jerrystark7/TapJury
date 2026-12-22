"""Report builder for TapJury (TJReport, T-006).

Implements ``docs/contracts.md`` sections 8-10 and the reading order / copy
rules in ``docs/product/report.md``:

- ``build_run_report(run_dir)`` reads ``plan.json``, ``run.json``,
  ``verdicts.json``, ``sessions/<case_id>/trace.jsonl``,
  ``sessions/<case_id>/session.json`` and optional ``handled.json`` and writes
  ``report.json`` and ``report.md`` into ``run_dir``.
- ``build_retest_report(new_run_dir, original_run_dir)`` builds the new run's
  report, augments it with ``comparison`` (section 10) and never writes a
  single byte into ``original_run_dir``.

All text written to either report is passed through
``tapjury.shared.redact`` (default rules + ``plan.safety.redact`` literals).
"""
from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from tapjury.report.identity import identity_fields, resolve_user_identity
from tapjury.report.render import render_markdown
from tapjury.shared.models import (
    PRIORITY_BY_CATEGORY,
    SCHEMA_VERSION,
    Case,
    Plan,
    UserProfile,
)
from tapjury.shared.paths import RunPaths, utc_now
from tapjury.shared.redact import redact_obj

REPORT_SCHEMA_VERSION = SCHEMA_VERSION
VALID_RESULTS = ("PASS", "FAIL", "BLOCKED", "NOT_RUN")
PRIORITY_ORDER = {"P0": 0, "P1": 1, "P2": 2}
ISSUE_CATEGORIES = ("data_loss", "functional", "ux")


class ReportError(ValueError):
    """Raised when a report cannot be built from a run directory."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _as_step(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if item is None:
            continue
        text = str(item)
        if text:
            out.append(text)
    return out


def _dedupe(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        text = str(item)
        if text not in seen:
            seen.add(text)
            out.append(text)
    return out


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _excerpt(text: Any, limit: int = 120) -> str:
    collapsed = " ".join(str(text or "").split())
    if len(collapsed) > limit:
        return collapsed[:limit] + "…"
    return collapsed


def _safe_case_id(case_id: Any) -> bool:
    if not isinstance(case_id, str) or not case_id.strip():
        return False
    if case_id in (".", ".."):
        return False
    if any(ch in case_id for ch in ("/", "\\", "\x00", "\n", "\r")):
        return False
    if ".." in case_id:
        return False
    return True


def _safe_rel_path(value: Any) -> str | None:
    """Return a clean run-dir-relative POSIX path, or None when unsafe."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw or len(raw) > 512:
        return None
    if any(ch in raw for ch in ("\x00", "\n", "\r", "\\")):
        return None
    if raw.startswith("/") or "://" in raw:
        return None
    if len(raw) >= 2 and raw[1] == ":":
        return None
    parts = raw.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    return raw


def _safe_join(base: Path, *parts: str) -> Path | None:
    """Join relative path segments below ``base`` without escaping it."""
    if not parts:
        return None
    for part in parts:
        if not isinstance(part, str) or part in ("", ".", ".."):
            return None
        if any(ch in part for ch in ("/", "\\", "\x00", "\n", "\r")):
            return None
    try:
        resolved_base = base.resolve()
        candidate = base.joinpath(*parts)
        resolved = candidate.resolve()
    except OSError:
        return None
    if resolved != resolved_base and resolved_base not in resolved.parents:
        return None
    return candidate


def _read_json_required(path: Path, label: str) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ReportError(f"cannot read {label}: {exc.strerror or exc}") from None
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ReportError(f"{label} is not valid JSON: {exc}") from None


def _load_plan(run_dir: Path) -> Plan:
    data = _read_json_required(RunPaths(run_dir).plan, "plan.json")
    if not isinstance(data, dict):
        raise ReportError("plan.json must be a JSON object")
    try:
        return Plan.from_dict(data)
    except Exception as exc:  # noqa: BLE001 - surface as report error
        raise ReportError(f"invalid plan.json: {exc}") from None


def _plan_literals(plan: Plan) -> tuple[str, ...]:
    return tuple(
        _dedupe(
            str(item).strip()
            for item in (plan.safety.redact if plan.safety else [])
            if item is not None and str(item).strip()
        )
    )


def _load_handled(run_dir: Path) -> dict[str, bool]:
    path = RunPaths(run_dir).handled
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, bool] = {}
    for key, value in data.items():
        if isinstance(value, dict):
            out[str(key)] = bool(value.get("handled"))
        elif isinstance(value, bool):
            out[str(key)] = value
    return out


def _load_verdict_records(run_dir: Path) -> list[dict[str, Any]]:
    path = RunPaths(run_dir).verdicts
    if not path.is_file():
        return []
    data = _read_json_required(path, "verdicts.json")
    if isinstance(data, dict):
        items = data.get("verdicts")
    elif isinstance(data, list):
        items = data
    else:
        items = []
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def _normalize_result(value: Any) -> str:
    if isinstance(value, str):
        upper = value.strip().upper()
        if upper in VALID_RESULTS:
            return upper
    return "BLOCKED"


# ---------------------------------------------------------------------------
# Trace access
# ---------------------------------------------------------------------------


@dataclass
class _Trace:
    run_dir: Path
    case_id: str
    events: list[dict[str, Any]]
    started_at: datetime | None
    observations: dict[int, dict[str, Any]]
    actions_by_step: dict[int, list[dict[str, Any]]]
    decisions_by_step: dict[int, list[dict[str, Any]]]

    @classmethod
    def load(cls, run_dir: Path, case_id: str, session_meta: dict[str, Any]) -> "_Trace":
        events: list[dict[str, Any]] = []
        path = _safe_join(run_dir, "sessions", case_id, "trace.jsonl")
        if path is not None and path.is_file():
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except OSError:
                lines = []
            for line in lines:
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(event, dict):
                    events.append(event)
        observations: dict[int, dict[str, Any]] = {}
        actions_by_step: dict[int, list[dict[str, Any]]] = {}
        decisions_by_step: dict[int, list[dict[str, Any]]] = {}
        for event in events:
            kind = event.get("kind")
            step = _as_step(event.get("step"))
            if kind == "observation" and step is not None:
                observations[step] = event
            elif kind == "action" and step is not None:
                actions_by_step.setdefault(step, []).append(event)
            elif kind == "decision" and step is not None:
                decisions_by_step.setdefault(step, []).append(event)
        started_at = _parse_ts(session_meta.get("started_at")) if session_meta else None
        if started_at is None:
            for event in events:
                ts = _parse_ts(event.get("ts"))
                if ts is not None:
                    started_at = ts
                    break
        return cls(
            run_dir=run_dir,
            case_id=case_id,
            events=events,
            started_at=started_at,
            observations=observations,
            actions_by_step=actions_by_step,
            decisions_by_step=decisions_by_step,
        )

    def _valid_screenshot(self, value: Any) -> str | None:
        """Return a safe relative screenshot path only if the PNG exists non-empty."""
        rel = _safe_rel_path(value)
        if rel is None:
            return None
        path = _safe_join(self.run_dir, *rel.split("/"))
        if path is None or not path.is_file():
            return None
        try:
            if path.stat().st_size <= 0:
                return None
        except OSError:
            return None
        return rel

    def screenshot(self, step: int | None) -> str | None:
        if step is None:
            return None
        observation = self.observations.get(step)
        if not isinstance(observation, dict):
            return None
        if observation.get("app_state") == "closed":
            return None
        return self._valid_screenshot(observation.get("screenshot"))

    def has_real_observation(self) -> bool:
        """True when any trace observation carries a non-empty screenshot file."""
        for event in self.events:
            if not isinstance(event, dict) or event.get("kind") != "observation":
                continue
            if event.get("app_state") == "closed":
                continue
            if self._valid_screenshot(event.get("screenshot")) is not None:
                return True
        return False

    def screenshot_count(self) -> int:
        return sum(
            1
            for step in self.observations
            if self.screenshot(step) is not None
        )

    def max_step(self) -> int:
        steps = [
            _as_step(event.get("step"))
            for event in self.events
        ]
        ints = [step for step in steps if step is not None]
        return max(ints) if ints else 0

    def offset_for_step(self, step: int) -> float | None:
        observation = self.observations.get(step)
        ts = _parse_ts(observation.get("ts")) if isinstance(observation, dict) else None
        if ts is None:
            for event in self.events:
                if _as_step(event.get("step")) == step:
                    ts = _parse_ts(event.get("ts"))
                    if ts is not None:
                        break
        if ts is None or self.started_at is None:
            return None
        delta = round((ts - self.started_at).total_seconds(), 1)
        if delta == 0:
            return 0.0
        return delta

    def obs_excerpt(self, step: int, limit: int = 120) -> str:
        observation = self.observations.get(step)
        if not isinstance(observation, dict):
            return ""
        if observation.get("app_state") == "closed":
            return "应用已关闭"
        return _excerpt(observation.get("text"), limit)

    def _action_event(self, step: int) -> dict[str, Any] | None:
        actions = self.actions_by_step.get(step) or []
        if actions:
            return actions[-1]
        decisions = self.decisions_by_step.get(step) or []
        for decision in reversed(decisions):
            action = decision.get("action")
            if isinstance(action, dict) and action:
                return {"action": action, "ok": True, "error": None}
        return None

    def _prior_elements(self, step: int) -> dict[str, str]:
        candidates = [obs_step for obs_step in self.observations if obs_step < step]
        if not candidates:
            candidates = [obs_step for obs_step in self.observations if obs_step <= step]
        if not candidates:
            return {}
        observation = self.observations[max(candidates)]
        names: dict[str, str] = {}
        for item in observation.get("elements") or []:
            if not isinstance(item, dict) or item.get("id") is None:
                continue
            names[str(item.get("id"))] = str(item.get("name") or "")
        return names

    def action_desc(self, step: int) -> str:
        event = self._action_event(step)
        if event is None:
            return ""
        action = event.get("action") if isinstance(event.get("action"), dict) else {}
        ok = bool(event.get("ok", True))
        error = event.get("error")
        if not action:
            if not ok and error:
                return f"动作未执行：{error}"
            return ""
        names = self._prior_elements(step)
        atype = action.get("type")
        target = action.get("target")
        target_id = str(target) if target is not None else ""
        label = names.get(target_id) or target_id or "元素"
        if atype == "click":
            desc = f"点击「{label}」"
        elif atype == "fill":
            value = action.get("text")
            desc = f"在「{label}」填写“{value}”" if value is not None else f"填写「{label}」"
        elif atype == "select":
            value = action.get("value")
            desc = f"在「{label}」选择“{value}”" if value is not None else f"选择「{label}」"
        elif atype == "press_key":
            desc = f"按下按键 {action.get('key')}"
        elif atype == "wait":
            desc = "等待并观察"
        elif atype == "open_app":
            desc = "重新打开应用"
        elif atype == "close_app":
            desc = "关闭应用"
        elif atype == "done":
            summary = _text(action.get("summary"))
            desc = f"结束操作：{summary}" if summary else "结束操作"
        elif atype == "blocked":
            reason = _text(action.get("reason"))
            desc = f"报告受阻：{reason}" if reason else "报告受阻"
        else:
            desc = f"执行动作 {atype}" if atype else "执行动作"
        if not ok and error:
            desc += f"（未执行：{error}）"
        elif not ok:
            desc += "（未执行）"
        return desc


def _load_session_meta(run_dir: Path, case_id: str) -> dict[str, Any]:
    path = _safe_join(run_dir, "sessions", case_id, "session.json")
    if path is None or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _session_paths(run_dir: Path, case_id: str) -> tuple[bool, bool]:
    trace = _safe_join(run_dir, "sessions", case_id, "trace.jsonl")
    meta = _safe_join(run_dir, "sessions", case_id, "session.json")
    return bool(trace is not None and trace.is_file()), bool(meta is not None and meta.is_file())


# ---------------------------------------------------------------------------
# Case state and evidence records
# ---------------------------------------------------------------------------


@dataclass
class _CaseState:
    case: Case
    user: UserProfile | None
    user_id: str
    user_name: str
    verdict: dict[str, Any]
    result: str
    attempts: int
    trace: _Trace
    session_meta: dict[str, Any]
    trace_exists: bool
    session_exists: bool
    plan_index: int


@dataclass
class _Evidence:
    id: str
    case_id: str
    user_id: str
    step: int | None
    checkpoint: str
    source: str  # "checkpoint" | "ux"
    ux_id: str | None
    path: str | None
    summary: str
    order: int

    def to_public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "case_id": self.case_id,
            "user_id": self.user_id,
            "step": self.step,
            "checkpoint": self.checkpoint,
            "kind": "observation",
            "path": self.path,
            "summary": self.summary,
            "redacted": True,
        }


def _mark_unavailable(summary: str) -> str:
    if "证据不可用" in summary:
        return summary
    if summary:
        return f"{summary}（证据不可用）"
    return "证据不可用"


def _repro_text(evidence: _Evidence, trace: _Trace | None) -> str:
    parts: list[str] = []
    if trace is not None and isinstance(evidence.step, int):
        action = trace.action_desc(evidence.step)
        if action:
            parts.append(action)
    if evidence.summary:
        parts.append(evidence.summary)
    elif trace is not None and isinstance(evidence.step, int):
        excerpt = trace.obs_excerpt(evidence.step)
        if excerpt:
            parts.append(excerpt)
    if not parts:
        text = f"第 {evidence.step} 步观察" if isinstance(evidence.step, int) else "证据步骤"
    else:
        text = "；".join(parts)
    if len(text) > 260:
        text = text[:260] + "…"
    return text


def _retest_method_text(case_ids: list[str]) -> str:
    args = " ".join(f"--case {cid}" for cid in case_ids).strip()
    command = "tapjury retest --run <原运行目录>"
    if args:
        command += f" {args}"
    command += " --target-version <新版本>"
    return (
        "使用相同 case_id、原用户角色与等价起始资料，仅更换目标版本后复测："
        f"{command}。复测时重新给出原自然目标，不向操作者发送复现路径、旧画面或缺陷答案。"
    )


def _derive_session_status(state: _CaseState) -> str:
    operator = state.verdict.get("operator")
    finished_by = operator.get("finished_by") if isinstance(operator, dict) else ""
    if finished_by == "stopped":
        return "stopped"
    if finished_by in ("llm_error", "executor_error"):
        return "error"
    if state.attempts == 0 and state.result == "BLOCKED":
        return "error"
    return "finished"


def _count_results(states: list[_CaseState]) -> dict[str, int]:
    return {
        "must_total": len(states),
        "attempted": sum(1 for s in states if s.result in ("PASS", "FAIL", "BLOCKED")),
        "conclusive": sum(1 for s in states if s.result in ("PASS", "FAIL")),
        "pass": sum(1 for s in states if s.result == "PASS"),
        "fail": sum(1 for s in states if s.result == "FAIL"),
        "blocked": sum(1 for s in states if s.result == "BLOCKED"),
        "not_run": sum(1 for s in states if s.result == "NOT_RUN"),
    }


# ---------------------------------------------------------------------------
# Report assembly (pure: reads run_dir, writes nothing)
# ---------------------------------------------------------------------------


def _build_report_with_literals(run_dir: Path) -> tuple[dict[str, Any], tuple[str, ...]]:
    run_dir = Path(run_dir)
    plan = _load_plan(run_dir)
    literals = _plan_literals(plan)

    run_meta = _read_json_required(RunPaths(run_dir).run_meta, "run.json")
    if not isinstance(run_meta, dict):
        raise ReportError("run.json must be a JSON object")

    verdict_records = _load_verdict_records(run_dir)
    verdict_by_case: dict[str, dict[str, Any]] = {}
    attempt_counts: dict[str, int] = {}
    for record in verdict_records:
        case_id = record.get("case_id")
        if not isinstance(case_id, str) or not case_id:
            continue
        attempt_counts[case_id] = attempt_counts.get(case_id, 0) + 1
        verdict_by_case[case_id] = record  # latest attempt wins; never double-count

    user_by_id = {user.user_id: user for user in plan.users}
    must_cases = plan.must_cases()
    explore_cases = plan.explore_cases()

    states: list[_CaseState] = []
    for index, case in enumerate(must_cases):
        case_id = case.case_id
        user = user_by_id.get(case.user_id)
        user_name = user.name if user is not None else ""
        trace_exists, session_exists = _session_paths(run_dir, case_id)
        session_meta = _load_session_meta(run_dir, case_id)
        trace = _Trace.load(run_dir, case_id, session_meta)
        record = verdict_by_case.get(case_id)
        if record is None:
            if trace_exists or session_exists:
                result = "BLOCKED"
                reason = "缺少判定记录：任务已启动但运行未完成或中断"
                missing = ["缺少判定记录（运行未完成或中断）"]
            else:
                result = "NOT_RUN"
                reason = "缺少判定记录：任务未开始或运行未完成"
                missing = []
            verdict: dict[str, Any] = {
                "case_id": case_id,
                "user_id": case.user_id,
                "result": result,
                "reason": reason,
                "missing": missing,
                "evidence": [],
                "ux_findings": [],
                "issue": None,
                "operator": {"finished_by": "", "summary": ""},
                "judged_at": None,
            }
            attempts = 0
        else:
            verdict = dict(record)
            raw_result = record.get("result")
            if isinstance(raw_result, str) and raw_result.strip().upper() in VALID_RESULTS:
                result = raw_result.strip().upper()
            else:
                result = "BLOCKED"
                if not _text(verdict.get("reason")):
                    verdict["reason"] = f"判定结果无效：{raw_result!r}"
                if not verdict.get("missing"):
                    verdict["missing"] = ["缺少有效的判定结果"]
            attempts = attempt_counts.get(case_id, 1)
            verdict["result"] = result
        states.append(
            _CaseState(
                case=case,
                user=user,
                user_id=case.user_id,
                user_name=user_name,
                verdict=verdict,
                result=result,
                attempts=attempts,
                trace=trace,
                session_meta=session_meta,
                trace_exists=trace_exists,
                session_exists=session_exists,
                plan_index=index,
            )
        )

    state_by_case = {state.case.case_id: state for state in states}

    # --- UX findings (collected before evidence so their steps join the index)
    ux_records: list[dict[str, Any]] = []
    ux_by_case: dict[str, list[dict[str, Any]]] = {}
    for state in states:
        raw_ux = state.verdict.get("ux_findings")
        if not isinstance(raw_ux, list):
            continue
        for item in raw_ux:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "")
            detail = str(item.get("detail") or "")
            if not title.strip() and not detail.strip():
                continue
            record = {
                "id": f"U-{len(ux_records) + 1:02d}",
                "case_id": state.case.case_id,
                "title": title,
                "detail": detail,
                "step": _as_step(item.get("step")),
                "evidence_id": None,
                "handled": False,
            }
            ux_records.append(record)
            ux_by_case.setdefault(state.case.case_id, []).append(record)

    # --- Evidence numbering: plan case order, then step ascending
    evidence_by_case: dict[str, list[_Evidence]] = {}
    evidence_by_id: dict[str, _Evidence] = {}
    checkpoint_ev_by_case: dict[str, list[_Evidence]] = {}
    ordered_evidence: list[_Evidence] = []
    ev_counter = 0
    ev_order = 0
    for state in states:
        case_id = state.case.case_id
        sources: list[dict[str, Any]] = []
        raw_evidence = state.verdict.get("evidence")
        if isinstance(raw_evidence, list):
            for item in raw_evidence:
                if not isinstance(item, dict):
                    continue
                checkpoint = item.get("checkpoint")
                raw_summary = item.get("summary")
                sources.append(
                    {
                        "step": _as_step(item.get("step")),
                        "checkpoint": str(checkpoint) if checkpoint is not None else "",
                        "summary": raw_summary if isinstance(raw_summary, str) else (
                            "" if raw_summary is None else str(raw_summary)
                        ),
                        "source": "checkpoint",
                        "ux": None,
                    }
                )
        for ux_record in ux_by_case.get(case_id, []):
            if ux_record["step"] is None:
                continue
            sources.append(
                {
                    "step": ux_record["step"],
                    "checkpoint": "ux_finding",
                    "summary": ux_record["detail"] or ux_record["title"],
                    "source": "ux",
                    "ux": ux_record,
                }
            )
        sources.sort(
            key=lambda s: (s["step"] is None, s["step"] if isinstance(s["step"], int) else 0)
        )
        ev_list: list[_Evidence] = []
        for src in sources:
            ev_counter += 1
            evidence_id = f"E{ev_counter:02d}"
            step = src["step"]
            path = state.trace.screenshot(step) if isinstance(step, int) else None
            summary = src["summary"]
            if path is None:
                summary = _mark_unavailable(summary)
            evidence = _Evidence(
                id=evidence_id,
                case_id=case_id,
                user_id=state.user_id,
                step=step,
                checkpoint=src["checkpoint"],
                source=src["source"],
                ux_id=src["ux"]["id"] if src["ux"] is not None else None,
                path=path,
                summary=summary,
                order=ev_order,
            )
            ev_order += 1
            if src["source"] == "ux" and src["ux"] is not None:
                src["ux"]["evidence_id"] = evidence_id
            evidence_by_id[evidence_id] = evidence
            ordered_evidence.append(evidence)
            ev_list.append(evidence)
        evidence_by_case[case_id] = ev_list
        checkpoint_ev_by_case[case_id] = [ev for ev in ev_list if ev.source == "checkpoint"]

    # --- Product scope (needed for merge key)
    target = plan.target
    run_product = run_meta.get("product") if isinstance(run_meta.get("product"), dict) else {}

    def _product_field(field: str, fallback: str = "") -> str:
        value = run_product.get(field)
        if isinstance(value, str) and value:
            return value
        if target is not None:
            target_value = getattr(target, field, None)
            if isinstance(target_value, str) and target_value:
                return target_value
        return fallback

    product = {
        "name": _product_field("name"),
        "version": _product_field("version"),
        "platform": _product_field("platform", "web") or "web",
        "entry": _product_field("entry"),
        "environment": _product_field("environment", "local") or "local",
    }

    handled = _load_handled(run_dir)

    # --- Issue aggregation: same version + platform + signature
    groups: dict[tuple[str, str, str], dict[str, Any]] = {}
    group_sequence: list[tuple[str, str, str]] = []
    for state in states:
        if state.result != "FAIL":
            continue
        raw_issue = state.verdict.get("issue")
        issue = raw_issue if isinstance(raw_issue, dict) else {}
        signature = _text(issue.get("signature"))
        key = (
            product["version"],
            product["platform"],
            signature if signature else f"__missing_signature__:{state.case.case_id}",
        )
        if key not in groups:
            groups[key] = {
                "key": key,
                "signature": signature,
                "category": None,
                "priority": None,
                "title": "",
                "impact": "",
                "expected": "",
                "actual": "",
                "fix_goal": "",
                "affected_cases": [],
                "affected_users": [],
                "observation_count": 0,
                "features": [],
                "preconditions": [],
                "checkpoint_evidence_ids": [],
                "first_case_index": state.plan_index,
                "insertion_index": len(group_sequence),
            }
            group_sequence.append(key)
        group = groups[key]

        raw_category = issue.get("category")
        if raw_category in PRIORITY_BY_CATEGORY:
            category = raw_category
            priority = PRIORITY_BY_CATEGORY[raw_category]
        else:
            category = "functional"
            raw_priority = issue.get("priority")
            priority = raw_priority if raw_priority in PRIORITY_ORDER else "P1"
        if group["category"] is None:
            group["category"] = category
            group["priority"] = priority
        elif PRIORITY_ORDER.get(priority, 3) < PRIORITY_ORDER.get(group["priority"], 3):
            group["category"] = category
            group["priority"] = priority

        if not group["title"]:
            group["title"] = _text(issue.get("title")) or state.case.title
        if not group["impact"]:
            group["impact"] = (
                _text(issue.get("impact"))
                or _text(state.verdict.get("reason"))
                or state.case.acceptance.fail_when
            )
        if not group["expected"]:
            group["expected"] = _text(issue.get("expected")) or state.case.acceptance.pass_when
        if not group["actual"]:
            group["actual"] = (
                _text(issue.get("actual"))
                or _text(state.verdict.get("reason"))
                or state.case.acceptance.fail_when
            )
        if not group["fix_goal"]:
            group["fix_goal"] = _text(issue.get("fix_goal")) or (
                f"使结果满足通过条件：{state.case.acceptance.pass_when}"
                if state.case.acceptance.pass_when
                else ""
            )
        if state.case.case_id not in group["affected_cases"]:
            group["affected_cases"].append(state.case.case_id)
        if state.user_id not in group["affected_users"]:
            group["affected_users"].append(state.user_id)
        group["observation_count"] += 1
        feature = state.case.feature
        if feature and feature not in group["features"]:
            group["features"].append(feature)
        preconditions = _text(state.case.preconditions)
        if preconditions and preconditions not in group["preconditions"]:
            group["preconditions"].append(preconditions)
        for evidence in checkpoint_ev_by_case.get(state.case.case_id, []):
            if evidence.id not in group["checkpoint_evidence_ids"]:
                group["checkpoint_evidence_ids"].append(evidence.id)
        group["first_case_index"] = min(group["first_case_index"], state.plan_index)

    sorted_groups = sorted(
        groups.values(),
        key=lambda g: (
            PRIORITY_ORDER.get(g["priority"], 3),
            -len(g["affected_users"]),
            g["first_case_index"],
            g["insertion_index"],
        ),
    )

    issues: list[dict[str, Any]] = []
    trace_by_case = {state.case.case_id: state.trace for state in states}
    for idx, group in enumerate(sorted_groups, start=1):
        issue_id = f"I-{idx:02d}"
        affected_cases = list(group["affected_cases"])
        affected_users = list(group["affected_users"])
        evidence_ids = sorted(
            group["checkpoint_evidence_ids"],
            key=lambda eid: evidence_by_id[eid].order if eid in evidence_by_id else 10**9,
        )
        repro_entries: list[tuple[int, dict[str, Any]]] = []
        for case_id in affected_cases:
            trace = trace_by_case.get(case_id)
            for evidence in checkpoint_ev_by_case.get(case_id, []):
                if not isinstance(evidence.step, int):
                    continue
                offset = trace.offset_for_step(evidence.step) if trace is not None else None
                repro_entries.append(
                    (
                        evidence.order,
                        {
                            "step": evidence.step,
                            "offset_s": offset,
                            "evidence_id": evidence.id,
                            "text": _repro_text(evidence, trace),
                        },
                    )
                )
        repro_entries.sort(key=lambda pair: pair[0])
        repro_steps = [item for _, item in repro_entries]

        fix_goal = group["fix_goal"] or "根据预期与本轮实际的差异修复后，使用相同 case_id 复测。"
        features = list(group["features"]) or [""]
        trigger_condition = (
            "；".join(group["preconditions"]) if group["preconditions"] else "未记录前置条件"
        )
        issues.append(
            {
                "id": issue_id,
                "issue_id": issue_id,
                "category": group["category"],
                "priority": group["priority"],
                "severity": group["priority"],
                "title": group["title"],
                "signature": group["signature"],
                "impact": group["impact"],
                "expected": group["expected"],
                "actual": group["actual"],
                "fix_goal": fix_goal,
                "recommendation": fix_goal,
                "trigger_condition": trigger_condition,
                "feature": features[0],
                "features": features,
                "repro_steps": repro_steps,
                "affected_cases": affected_cases,
                "affected_users": affected_users,
                "observation_count": group["observation_count"],
                "attempt_count": group["observation_count"],
                "evidence": evidence_ids,
                "handled": bool(handled.get(issue_id, False)),
                "status": "open",
                "retest": None,
                "retest_method": _retest_method_text(affected_cases),
            }
        )

    issue_ids_by_case: dict[str, list[str]] = {}
    for issue in issues:
        for case_id in issue["affected_cases"]:
            issue_ids_by_case.setdefault(case_id, []).append(issue["id"])

    # --- UX findings public shape
    ux_findings_out: list[dict[str, Any]] = []
    ux_ids_by_case: dict[str, list[str]] = {}
    for record in ux_records:
        ux_findings_out.append(
            {
                "id": record["id"],
                "case_id": record["case_id"],
                "title": record["title"],
                "detail": record["detail"],
                "step": record["step"],
                "evidence_id": record["evidence_id"],
                "handled": bool(handled.get(record["id"], False)),
            }
        )
        ux_ids_by_case.setdefault(record["case_id"], []).append(record["id"])

    # --- Cases
    cases_out: list[dict[str, Any]] = []
    for state in states:
        case = state.case
        case_id = case.case_id
        verdict = state.verdict
        operator = verdict.get("operator") if isinstance(verdict.get("operator"), dict) else {}
        acceptance = case.acceptance
        user_short_name, user_role = resolve_user_identity(state.user_id, state.user_name)
        cases_out.append(
            {
                "case_id": case_id,
                "title": case.title,
                "feature": case.feature,
                "scope": case.scope or "must",
                "priority": case.priority,
                "user_id": state.user_id,
                "user_name": state.user_name,
                "user_short_name": user_short_name,
                "user_role": user_role,
                "result": state.result,
                "reason": str(verdict.get("reason") or ""),
                "missing": _str_list(verdict.get("missing")),
                "evidence": [ev.id for ev in evidence_by_case.get(case_id, [])],
                "issue_ids": issue_ids_by_case.get(case_id, []),
                "ux_finding_ids": ux_ids_by_case.get(case_id, []),
                "trace": f"sessions/{case_id}/trace.jsonl" if _safe_case_id(case_id) else None,
                "goal": case.goal,
                "preconditions": case.preconditions,
                "acceptance": {
                    "pass_when": acceptance.pass_when,
                    "fail_when": acceptance.fail_when,
                    "blocked_when": acceptance.blocked_when,
                },
                "operator": {
                    "finished_by": str(operator.get("finished_by") or ""),
                    "summary": str(operator.get("summary") or ""),
                },
                "attempts": state.attempts,
            }
        )

    counts = _count_results(states)

    # --- Needs retest
    blocked_list: list[dict[str, Any]] = []
    not_run_list: list[dict[str, Any]] = []
    for state in states:
        case_id = state.case.case_id
        verdict = state.verdict
        reason = str(verdict.get("reason") or "")
        if state.result == "BLOCKED":
            missing = _str_list(verdict.get("missing"))
            if not missing:
                missing = [reason or "缺少判定所需的证据或条件"]
            blocked_list.append(
                {
                    "case_id": case_id,
                    "reason": reason or "无法验证",
                    "missing": missing,
                }
            )
        elif state.result == "NOT_RUN":
            not_run_list.append(
                {
                    "case_id": case_id,
                    "reason": reason or "停止时尚未开始",
                }
            )

    # --- Sessions
    sessions_out: list[dict[str, Any]] = []
    for state in states:
        if not (state.trace_exists or state.session_exists):
            continue
        case_id = state.case.case_id
        meta = state.session_meta
        status_value = meta.get("status")
        status = (
            status_value
            if isinstance(status_value, str) and status_value.strip()
            else _derive_session_status(state)
        )
        steps_value = meta.get("steps")
        if isinstance(steps_value, int) and not isinstance(steps_value, bool):
            steps = steps_value
        else:
            steps = state.trace.max_step()
        meta_user = meta.get("user_id")
        user_id = meta_user if isinstance(meta_user, str) and meta_user else state.user_id
        session_profile = user_by_id.get(user_id)
        session_user_name = (
            session_profile.name
            if session_profile is not None
            else (state.user_name if user_id == state.user_id else "")
        )
        session_short_name, session_role = resolve_user_identity(user_id, session_user_name)
        sessions_out.append(
            {
                "case_id": case_id,
                "user_id": user_id,
                "user_name": session_user_name,
                "user_short_name": session_short_name,
                "user_role": session_role,
                "status": status,
                "steps": int(steps),
                "trace": (
                    f"sessions/{case_id}/trace.jsonl"
                    if state.trace_exists and _safe_case_id(case_id)
                    else None
                ),
                "screenshot_count": state.trace.screenshot_count(),
            }
        )

    # --- Feature coverage (denominator = must cases in that feature)
    feature_order: list[str] = []
    feature_states: dict[str, list[_CaseState]] = {}
    for state in states:
        feature = state.case.feature
        if feature not in feature_states:
            feature_states[feature] = []
            feature_order.append(feature)
        feature_states[feature].append(state)
    feature_coverage: list[dict[str, Any]] = []
    for feature in feature_order:
        group_states = feature_states[feature]
        group_counts = _count_results(group_states)
        feature_coverage.append(
            {
                "feature": feature,
                "case_ids": [s.case.case_id for s in group_states],
                "must_total": group_counts["must_total"],
                "denominator": group_counts["must_total"],
                "denominator_basis": "该功能下的必测任务数（探索任务不计入）",
                "attempted": group_counts["attempted"],
                "conclusive": group_counts["conclusive"],
                "pass": group_counts["pass"],
                "fail": group_counts["fail"],
                "blocked": group_counts["blocked"],
                "not_run": group_counts["not_run"],
            }
        )

    # --- Explore scope / findings (never counted in must denominators or issues)
    scope_explore = [
        {"case_id": case.case_id, "title": case.title, "selected": False}
        for case in explore_cases
    ]
    explore_findings: list[dict[str, Any]] = []
    for case in explore_cases:
        record = verdict_by_case.get(case.case_id)
        if record is None:
            continue
        raw_ux = record.get("ux_findings")
        explore_findings.append(
            {
                "case_id": case.case_id,
                "title": case.title,
                "result": _normalize_result(record.get("result")),
                "reason": str(record.get("reason") or ""),
                "missing": _str_list(record.get("missing")),
                "issue": record.get("issue") if isinstance(record.get("issue"), dict) else None,
                "ux_findings": [
                    {
                        "title": str(item.get("title") or ""),
                        "detail": str(item.get("detail") or ""),
                        "step": _as_step(item.get("step")),
                    }
                    for item in (raw_ux if isinstance(raw_ux, list) else [])
                    if isinstance(item, dict)
                ],
            }
        )

    # --- Platform support: web is tested only with a real observation screenshot
    platform_support = {
        "web": "not_verified",
        "desktop": "not_verified",
        "android": "not_verified",
        "ios": "not_verified",
    }
    if product["platform"] == "web" and any(
        state.trace.has_real_observation() for state in states
    ):
        platform_support["web"] = "tested_in_this_run"

    run_status = str(run_meta.get("status") or "unknown")
    stop_reason = run_meta.get("stop_reason")
    interrupted = run_status in ("stopped", "error") or bool(stop_reason)
    run_out = {
        "started_at": run_meta.get("started_at"),
        "finished_at": run_meta.get("finished_at"),
        "status": run_status,
        "interrupted": interrupted,
        "stop_reason": stop_reason,
    }

    run_id = str(run_meta.get("run_id") or run_dir.name)
    retest_of = run_meta.get("retest_of")
    if retest_of is not None and not isinstance(retest_of, dict):
        retest_of = None

    # Actual runtime facts recorded in run.json (never inferred from the plan).
    runtime: dict[str, Any] = {}
    raw_runtime = run_meta.get("runtime")
    if isinstance(raw_runtime, dict) and isinstance(raw_runtime.get("executor"), str):
        executor = raw_runtime.get("executor").strip()
        if executor and re.fullmatch(r"[A-Za-z0-9_.+-]{1,40}", executor):
            runtime["executor"] = executor
    if "executor" not in runtime:
        environment_value = str(product.get("environment") or "local")
        runtime["executor"] = "local-chrome" if environment_value in ("local", "") else environment_value
    raw_model_mode = run_meta.get("model_mode")
    if raw_model_mode is None and isinstance(raw_runtime, dict):
        raw_model_mode = raw_runtime.get("model_mode")
    if isinstance(raw_model_mode, str):
        cleaned_model_mode = raw_model_mode.strip()
        if cleaned_model_mode and re.fullmatch(r"[A-Za-z0-9_.+-]{1,40}", cleaned_model_mode):
            runtime["model_mode"] = cleaned_model_mode

    report: dict[str, Any] = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "report_id": f"rep-{run_id}",
        "run_id": run_id,
        "generated_at": utc_now(),
        "retest_of": retest_of,
        "product": product,
        "runtime": runtime,
        "run": run_out,
        "scope": {
            "must_cases": len(states),
            "explore_cases": len(explore_cases),
            "explore": scope_explore,
        },
        "counts": counts,
        "platform_support": platform_support,
        "cases": cases_out,
        "issues": issues,
        "ux_findings": ux_findings_out,
        "needs_retest": {"blocked": blocked_list, "not_run": not_run_list},
        "evidence": [ev.to_public() for ev in ordered_evidence],
        "sessions": sessions_out,
        "comparison": None,
        # Explicit, self-describing denominators and coverage grouped by feature.
        "denominators": {
            "counts": "must_total（本轮计划必测任务总数）；每个 case_id 只计一次，重试不重复计数；探索任务不计入",
            "feature_coverage": "feature_coverage[].must_total（该功能下本轮必测任务数）；探索任务不计入",
            "cases": "每项必测任务每轮只计一次，重试不重复计数",
            "pass_rate": "pass / must_total（must_total 为 0 时不显示通过率）",
        },
        "feature_coverage": feature_coverage,
        "safety": {
            "environment": plan.safety.environment or product["environment"],
            "allow_irreversible": bool(plan.safety.allow_irreversible),
            "allow_remote": bool(plan.safety.allow_remote),
            "redact_literal_count": len(literals),
        },
        "explore_findings": explore_findings,
    }
    report = redact_obj(report, literals)
    return report, literals


# ---------------------------------------------------------------------------
# Writing reports
# ---------------------------------------------------------------------------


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


def _write_report(run_dir: Path, report: dict[str, Any]) -> None:
    paths = RunPaths(run_dir)
    _atomic_write_text(
        paths.report_json,
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
    )
    _atomic_write_text(paths.report_md, render_markdown(report))


def build_run_report(run_dir: str | Path) -> dict[str, Any]:
    """Build ``report.json`` and ``report.md`` for one run directory."""
    path = Path(run_dir)
    report, _literals = _build_report_with_literals(path)
    _write_report(path, report)
    return report


# ---------------------------------------------------------------------------
# Retest comparison (docs/contracts.md section 10)
# ---------------------------------------------------------------------------


def _orig_issue_ids_for_case(
    orig_report: dict[str, Any], case_id: str, orig_case: dict[str, Any] | None
) -> list[str]:
    ids: list[str] = []
    if isinstance(orig_case, dict) and isinstance(orig_case.get("issue_ids"), list):
        ids.extend(str(item) for item in orig_case["issue_ids"])
    for issue in orig_report.get("issues") or []:
        if not isinstance(issue, dict):
            continue
        if case_id in (issue.get("affected_cases") or []):
            issue_id = issue.get("id")
            if issue_id is not None and str(issue_id) not in ids:
                ids.append(str(issue_id))
    order = [
        str(issue.get("id"))
        for issue in orig_report.get("issues") or []
        if isinstance(issue, dict) and issue.get("id") is not None
    ]
    return sorted(
        _dedupe(ids),
        key=lambda item: order.index(item) if item in order else len(order),
    )


def _comparison_evidence(
    report: dict[str, Any], case_id: str, issue_ids: list[str]
) -> list[str]:
    """Evidence ids for a comparison side, preferring linked-issue evidence."""
    cases = [c for c in report.get("cases") or [] if isinstance(c, dict)]
    case_entry = next(
        (c for c in cases if str(c.get("case_id")) == case_id),
        None,
    )
    case_evidence = (
        [str(item) for item in case_entry.get("evidence") or []]
        if case_entry is not None and isinstance(case_entry.get("evidence"), list)
        else []
    )
    if issue_ids:
        evidence_entries = [e for e in report.get("evidence") or [] if isinstance(e, dict)]
        ev_by_id = {
            str(e.get("id")): e for e in evidence_entries if e.get("id") is not None
        }
        wanted = set(str(item) for item in issue_ids)
        ids: list[str] = []
        for issue in report.get("issues") or []:
            if not isinstance(issue, dict):
                continue
            if str(issue.get("id")) not in wanted:
                continue
            if not isinstance(issue.get("evidence"), list):
                continue
            for evidence_id in issue["evidence"]:
                eid = str(evidence_id)
                evidence = ev_by_id.get(eid)
                if evidence is None:
                    continue
                if str(evidence.get("case_id")) != case_id:
                    continue
                if eid not in ids:
                    ids.append(eid)
        if ids:
            report_order = {
                str(e.get("id")): index for index, e in enumerate(evidence_entries)
            }
            case_order = {eid: index for index, eid in enumerate(case_evidence)}
            ids.sort(
                key=lambda eid: (
                    case_order.get(eid, len(case_order)),
                    report_order.get(eid, 0),
                )
            )
            return ids
    return case_evidence


def _issue_progress_note(
    issue: dict[str, Any],
    new_results: dict[str, Any],
    retested_case_ids: set[str],
) -> str | None:
    affected = _dedupe(str(cid) for cid in (issue.get("affected_cases") or []))
    if not affected:
        return None
    total = len(affected)
    verified = 0
    failing = 0
    unverified = 0
    for case_id in affected:
        if case_id not in retested_case_ids:
            continue
        result = new_results.get(case_id)
        if result == "PASS":
            verified += 1
        elif result == "FAIL":
            failing += 1
        elif result in ("BLOCKED", "NOT_RUN"):
            unverified += 1
    if total == 1:
        if verified == 1:
            return "本问题已验证解决"
        if failing == 1:
            return "原问题仍失败"
        if unverified == 1:
            return "原问题修复效果未确认"
        return None
    if verified == total:
        return f"已验证 {verified}/{total} 项，本问题已验证解决"
    if verified == 0 and failing == 0 and unverified == 0:
        return None
    segments = [f"已验证 {verified}/{total}"]
    pending = total - verified - failing - unverified
    if failing:
        segments.append(f"另 {failing} 项仍失败")
    if pending:
        segments.append(f"另 {pending} 项仍待复测")
    if unverified:
        segments.append(f"另 {unverified} 项尚未确认")
    return "，".join(segments)


def _load_original_report(original_dir: Path) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Read original report.json if present, else compute in memory (no writes)."""
    literals: tuple[str, ...] = ()
    plan_path = RunPaths(original_dir).plan
    if plan_path.is_file():
        try:
            data = json.loads(plan_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                literals = _plan_literals(Plan.from_dict(data))
        except Exception:  # noqa: BLE001 - fall through without literals
            literals = ()
    report_path = RunPaths(original_dir).report_json
    if report_path.is_file():
        try:
            data = json.loads(report_path.read_text(encoding="utf-8"))
            if (
                isinstance(data, dict)
                and isinstance(data.get("cases"), list)
                and isinstance(data.get("evidence"), list)
            ):
                return data, literals
        except (OSError, ValueError):
            pass
    report, extra_literals = _build_report_with_literals(original_dir)
    return report, tuple(dict.fromkeys((*literals, *extra_literals)))


def _apply_retest(
    new_report: dict[str, Any],
    orig_report: dict[str, Any],
    orig_report_dir: Path,
    new_report_dir: Path,
) -> None:
    orig_issues = [i for i in orig_report.get("issues") or [] if isinstance(i, dict)]
    orig_issues_by_id = {
        str(i.get("id")): i for i in orig_issues if i.get("id") is not None
    }
    orig_issue_order = [str(i.get("id")) for i in orig_issues if i.get("id") is not None]
    orig_cases = [c for c in orig_report.get("cases") or [] if isinstance(c, dict)]
    orig_cases_by_id = {str(c.get("case_id")): c for c in orig_cases}
    orig_ux = [u for u in orig_report.get("ux_findings") or [] if isinstance(u, dict)]
    new_ux = [u for u in new_report.get("ux_findings") or [] if isinstance(u, dict)]

    new_cases = [c for c in new_report.get("cases") or [] if isinstance(c, dict)]
    new_results = {str(c.get("case_id")): c.get("result") for c in new_cases}
    retested_case_ids = set(new_results)
    new_issues = [i for i in new_report.get("issues") or [] if isinstance(i, dict)]
    new_issue_order = [str(i.get("id")) for i in new_issues if i.get("id") is not None]

    retest_of = new_report.get("retest_of")
    declared_run_id = None
    if isinstance(retest_of, dict) and isinstance(retest_of.get("run_id"), str):
        declared_run_id = retest_of["run_id"]
    orig_run_id = str(
        orig_report.get("run_id") or declared_run_id or orig_report_dir.name
    )
    new_run_id = str(new_report.get("run_id") or new_report_dir.name)
    orig_product = orig_report.get("product") if isinstance(orig_report.get("product"), dict) else {}
    new_product = new_report.get("product") if isinstance(new_report.get("product"), dict) else {}

    comparison: list[dict[str, Any]] = []
    comparison_status: dict[str, str] = {}
    retained_ux: list[dict[str, Any]] = []
    for new_case in new_cases:
        case_id = str(new_case.get("case_id"))
        orig_case = orig_cases_by_id.get(case_id)
        raw_orig_result = orig_case.get("result") if orig_case is not None else None
        orig_result = raw_orig_result if isinstance(raw_orig_result, str) else None
        orig_issue_ids = _orig_issue_ids_for_case(orig_report, case_id, orig_case)
        current_result = new_case.get("result")
        if current_result not in VALID_RESULTS:
            current_result = _normalize_result(current_result)
        if current_result == "PASS":
            status = "verified_resolved"
        elif current_result == "FAIL":
            status = "still_failing"
        else:
            status = "unverified"
        comparison_status[case_id] = status

        evidence_before = _comparison_evidence(orig_report, case_id, orig_issue_ids)
        if not evidence_before and orig_case is not None and isinstance(orig_case.get("evidence"), list):
            evidence_before = [str(item) for item in orig_case["evidence"]]
        raw_current_issue_ids = new_case.get("issue_ids")
        if isinstance(raw_current_issue_ids, list):
            current_issue_ids = [str(item) for item in raw_current_issue_ids]
        else:
            current_issue_ids = [
                str(issue.get("id"))
                for issue in new_issues
                if issue.get("id") is not None and case_id in (issue.get("affected_cases") or [])
            ]
        evidence_after = _comparison_evidence(new_report, case_id, current_issue_ids)

        orig_ux_case = [u for u in orig_ux if str(u.get("case_id")) == case_id]
        new_ux_case = [u for u in new_ux if str(u.get("case_id")) == case_id]
        retained_for_case: list[dict[str, Any]] = []
        for new_item in new_ux_case:
            title = str(new_item.get("title") or "").strip()
            if not title:
                continue
            match = next(
                (
                    orig_item
                    for orig_item in orig_ux_case
                    if str(orig_item.get("title") or "").strip() == title
                ),
                None,
            )
            if match is None:
                continue
            record = {
                "case_id": case_id,
                "original_id": match.get("id"),
                "current_id": new_item.get("id"),
                "title": title,
            }
            retained_for_case.append(record)
            retained_ux.append(record)

        note_parts: list[str] = []
        if orig_case is None:
            base = "原运行中未找到该任务，无法比对历史结果"
            if current_result == "PASS":
                base += "；本任务本次通过"
            elif current_result == "FAIL":
                base += "；本次失败"
            else:
                base += "；修复效果未确认"
            note_parts.append(base)
        elif current_result == "PASS":
            base = "本任务本次通过"
            if orig_issue_ids:
                progress_notes: list[str] = []
                for orig_issue_id in orig_issue_ids:
                    orig_issue = orig_issues_by_id.get(orig_issue_id)
                    if orig_issue is None:
                        continue
                    progress = _issue_progress_note(
                        orig_issue, new_results, retested_case_ids
                    )
                    if progress and progress not in progress_notes:
                        progress_notes.append(progress)
                if progress_notes:
                    base += "；" + "；".join(progress_notes)
                elif orig_result == "FAIL":
                    base += "；本问题已验证解决"
            else:
                if orig_result == "PASS":
                    base += "；原结果亦为 PASS"
                elif orig_result == "FAIL":
                    base += "；原运行未记录关联问题"
                elif orig_result:
                    base += f"；原结果：{orig_result}"
            note_parts.append(base)
        elif current_result == "FAIL":
            if orig_result == "FAIL":
                base = "仍失败，保留前后证据"
            elif orig_result == "PASS":
                base = "原结果为 PASS，本次出现新失败（新增问题），保留前后证据"
            elif orig_result is None:
                base = "本次失败；原运行中未找到该任务结果"
            else:
                base = "仍失败，保留前后证据"
            if current_issue_ids:
                base += f"；本轮问题：{'、'.join(current_issue_ids)}"
            note_parts.append(base)
        else:  # BLOCKED / NOT_RUN
            if orig_result == "FAIL":
                base = "修复效果未确认，保留前次失败"
            elif orig_result:
                base = f"修复效果未确认（原结果：{orig_result}）"
            else:
                base = "修复效果未确认"
            reason = str(new_case.get("reason") or "").strip()
            if current_result == "BLOCKED":
                missing = _str_list(new_case.get("missing"))
                recovery = "；".join(item for item in missing if item.strip())
                if recovery:
                    base += f"；恢复条件：{recovery}"
                elif reason:
                    base += f"；原因：{reason}"
            else:
                if reason:
                    base += f"；原因：{reason}"
                base += "；确认测试范围后可重新发起"
            note_parts.append(base)
        if retained_for_case:
            titles = "、".join(str(item["title"]) for item in retained_for_case)
            note_parts.append(f"体验观察仍出现：{titles}（保留，不计入缺陷）")
        note = "。".join(part.rstrip("。") for part in note_parts if part)
        if note:
            note += "。"

        comparison.append(
            {
                "case_id": case_id,
                "original_run_id": orig_run_id,
                "original_result": orig_result,
                "original_issue_ids": orig_issue_ids,
                "current_result": current_result,
                "status": status,
                "evidence_before": evidence_before,
                "evidence_after": evidence_after,
                "note": note,
            }
        )

    # --- New-run issue retest linkage
    orig_issues_by_signature: dict[str, list[str]] = {}
    for orig_issue in orig_issues:
        signature = _text(orig_issue.get("signature"))
        if signature and orig_issue.get("id") is not None:
            orig_issues_by_signature.setdefault(signature, []).append(
                str(orig_issue.get("id"))
            )
    for issue in new_issues:
        signature = _text(issue.get("signature"))
        affected = [str(cid) for cid in (issue.get("affected_cases") or [])]
        linked: list[str] = []
        for orig_issue_id in orig_issues_by_signature.get(signature, []):
            if orig_issue_id not in linked:
                linked.append(orig_issue_id)
        for case_id in affected:
            orig_case = orig_cases_by_id.get(case_id)
            if orig_case is None or orig_case.get("result") != "FAIL":
                continue
            raw_ids = orig_case.get("issue_ids")
            case_issue_ids = (
                [str(item) for item in raw_ids] if isinstance(raw_ids, list) else []
            )
            if not case_issue_ids:
                case_issue_ids = [
                    str(orig_issue.get("id"))
                    for orig_issue in orig_issues
                    if orig_issue.get("id") is not None
                    and case_id in (orig_issue.get("affected_cases") or [])
                ]
            for orig_issue_id in case_issue_ids:
                if orig_issue_id in orig_issues_by_id and orig_issue_id not in linked:
                    linked.append(orig_issue_id)
        linked.sort(
            key=lambda item: (
                orig_issue_order.index(item) if item in orig_issue_order else len(orig_issue_order)
            )
        )
        if linked:
            original_result = None
            for case_id in affected:
                orig_case = orig_cases_by_id.get(case_id)
                if orig_case is None:
                    continue
                value = orig_case.get("result")
                if isinstance(value, str) and value in VALID_RESULTS:
                    original_result = value
                    break
            if original_result is None:
                original_result = "FAIL"
            status = "still_failing"
            for case_id in affected:
                if case_id in comparison_status:
                    status = comparison_status[case_id]
                    break
            if status not in ("verified_resolved", "still_failing", "unverified"):
                status = "still_failing"
            issue["retest"] = {
                "of_run_id": orig_run_id,
                "original_result": original_result,
                "status": status,
            }
            issue["status"] = "still_failing" if status == "still_failing" else "open"
            issue["new_in_retest"] = False
        else:
            issue["retest"] = None
            issue["status"] = "open"
            issue["new_in_retest"] = True

    # --- Context: unretested originals, issue-level classifications
    not_retested: list[dict[str, Any]] = []
    for orig_case in orig_cases:
        case_id = str(orig_case.get("case_id"))
        if case_id in retested_case_ids:
            continue
        raw_issue_ids = orig_case.get("issue_ids")
        not_retested_short, not_retested_role = identity_fields(orig_case)
        not_retested.append(
            {
                "case_id": case_id,
                "title": orig_case.get("title"),
                "user_id": orig_case.get("user_id"),
                "user_name": orig_case.get("user_name"),
                "user_short_name": not_retested_short,
                "user_role": not_retested_role,
                "result": orig_case.get("result"),
                "issue_ids": (
                    [str(item) for item in raw_issue_ids]
                    if isinstance(raw_issue_ids, list)
                    else []
                ),
            }
        )
    resolved_issue_ids: list[str] = []
    still_failing_issue_ids: list[str] = []
    unverified_issue_ids: list[str] = []
    for orig_issue in orig_issues:
        issue_id = orig_issue.get("id")
        if issue_id is None:
            continue
        issue_id = str(issue_id)
        affected = _dedupe(str(cid) for cid in (orig_issue.get("affected_cases") or []))
        if not affected:
            continue
        retested_results = [
            new_results.get(cid) for cid in affected if cid in new_results
        ]
        if len(retested_results) == len(affected) and all(
            result == "PASS" for result in retested_results
        ):
            resolved_issue_ids.append(issue_id)
        elif any(result == "FAIL" for result in retested_results):
            still_failing_issue_ids.append(issue_id)
        elif any(result in ("BLOCKED", "NOT_RUN") for result in retested_results):
            unverified_issue_ids.append(issue_id)

    new_issue_ids = [
        str(issue.get("id"))
        for issue in new_issues
        if issue.get("id") is not None and issue.get("new_in_retest")
    ]
    new_issue_ids.sort(
        key=lambda item: (
            new_issue_order.index(item) if item in new_issue_order else len(new_issue_order)
        )
    )

    target_version_from = None
    if isinstance(retest_of, dict):
        value = retest_of.get("target_version_from")
        if isinstance(value, str) and value:
            target_version_from = value
    if target_version_from is None:
        value = orig_product.get("version")
        if isinstance(value, str):
            target_version_from = value
    target_version_to = new_product.get("version")

    report_id = orig_report.get("report_id")
    comparison_context = {
        "original_run_id": orig_run_id,
        "original_report_id": report_id if isinstance(report_id, str) else None,
        "target_version_from": target_version_from,
        "target_version_to": target_version_to,
        "retested_case_ids": [str(c.get("case_id")) for c in new_cases],
        "not_retested_cases": not_retested,
        "resolved_issue_ids": resolved_issue_ids,
        "still_failing_issue_ids": still_failing_issue_ids,
        "unverified_issue_ids": unverified_issue_ids,
        "new_issue_ids": new_issue_ids,
        "ux_findings_retained": retained_ux,
    }

    if not isinstance(new_report.get("retest_of"), dict):
        new_report["retest_of"] = {
            "run_id": orig_run_id,
            "case_ids": [str(c.get("case_id")) for c in new_cases],
            "target_version_from": target_version_from,
        }
    new_report["comparison"] = comparison
    new_report["comparison_context"] = comparison_context


def build_retest_report(
    new_run_dir: str | Path, original_run_dir: str | Path
) -> dict[str, Any]:
    """Build the new run's report with ``comparison`` against the original.

    Never writes to ``original_run_dir`` (reads its artifacts/report only).
    """
    new_path = Path(new_run_dir)
    orig_path = Path(original_run_dir)
    if not orig_path.is_dir():
        raise ReportError(f"original run directory not found: {orig_path}")
    try:
        new_resolved = new_path.resolve()
        orig_resolved = orig_path.resolve()
    except OSError as exc:
        raise ReportError(f"cannot resolve run directories: {exc}") from None
    if new_resolved == orig_resolved or orig_resolved in new_resolved.parents:
        raise ReportError(
            "retest report must be written to a new run directory, outside the original run directory"
        )

    new_report, new_literals = _build_report_with_literals(new_path)
    orig_report, orig_literals = _load_original_report(orig_path)
    _apply_retest(new_report, orig_report, orig_path, new_path)
    literals = tuple(dict.fromkeys((*new_literals, *orig_literals)))
    new_report = redact_obj(new_report, literals)
    _write_report(new_path, new_report)
    return new_report
