"""Verdict validation and construction for TapJury core.

Implements the TJCore validation rules in docs/contracts.md section 6:

1. verdict is PASS, FAIL or BLOCKED (NOT_RUN is only produced by the runner for
   cases that never started).
2. PASS/FAIL require every ``evidence_required`` checkpoint to appear in
   ``evidence`` with an integer step that has an observation event in the trace
   and a non-empty summary; otherwise downgrade to BLOCKED and list what is
   missing.
3. FAIL requires ``issue.category`` in {data_loss, functional, ux} and a
   non-empty ``issue.signature``; otherwise downgrade to BLOCKED with missing
   containing "判定输出不完整：issue".
4. Missing issue title/impact/expected/actual/fix_goal fields are filled from
   the case title, reason and acceptance criteria.
5. BLOCKED always carries a non-empty ``missing`` list.
"""
from __future__ import annotations

from typing import Any, Iterable

from tapjury.shared.models import PRIORITY_BY_CATEGORY, Case
from tapjury.shared.paths import utc_now
from tapjury.shared.redact import redact_text

ALLOWED_VERDICTS = ("PASS", "FAIL", "BLOCKED")
ISSUE_CATEGORIES = ("data_loss", "functional", "ux")


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _dedupe(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        text = str(item).strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def _redact_verdict(verdict: dict[str, Any], literals: tuple[str, ...]) -> dict[str, Any]:
    def r(value: Any) -> str:
        return redact_text("" if value is None else str(value), literals)

    out = dict(verdict)
    out["reason"] = r(out.get("reason", ""))
    out["missing"] = [r(item) for item in out.get("missing") or []]
    out["evidence"] = [
        {
            "checkpoint": item.get("checkpoint"),
            "step": item.get("step"),
            "summary": r(item.get("summary", "")),
        }
        for item in out.get("evidence") or []
        if isinstance(item, dict)
    ]
    issue = out.get("issue")
    if isinstance(issue, dict):
        clean_issue = dict(issue)
        for key in ("title", "signature", "impact", "expected", "actual", "fix_goal"):
            if isinstance(clean_issue.get(key), str):
                clean_issue[key] = r(clean_issue[key])
        out["issue"] = clean_issue
    out["ux_findings"] = [
        {
            "title": r(item.get("title", "")),
            "detail": r(item.get("detail", "")),
            "step": item.get("step"),
        }
        for item in out.get("ux_findings") or []
        if isinstance(item, dict)
    ]
    operator = dict(out.get("operator") or {})
    if isinstance(operator.get("summary"), str):
        operator["summary"] = r(operator["summary"])
    out["operator"] = operator
    return out


def _normalize_evidence(
    raw_evidence: Any,
    required_ids: list[str],
    observed_steps: set[int],
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Return (legal evidence references, failure reason per required id)."""
    entries = raw_evidence if isinstance(raw_evidence, list) else []
    required_set = set(required_ids)
    legal: list[dict[str, Any]] = []
    seen: set[tuple[str, int, str]] = set()
    failures: dict[str, list[str]] = {cp_id: [] for cp_id in required_ids}

    for item in entries:
        if not isinstance(item, dict):
            continue
        checkpoint = item.get("checkpoint")
        if not isinstance(checkpoint, str) or checkpoint not in required_set:
            continue  # unknown checkpoints are not legal references
        checkpoint = checkpoint.strip()
        step = item.get("step")
        summary = item.get("summary")
        step_ok = isinstance(step, int) and not isinstance(step, bool) and step in observed_steps
        summary_ok = isinstance(summary, str) and bool(summary.strip())
        if step_ok and summary_ok:
            key = (checkpoint, step, summary)
            if key not in seen:
                seen.add(key)
                legal.append(
                    {"checkpoint": checkpoint, "step": step, "summary": summary}
                )
            continue
        if not step_ok:
            failures[checkpoint].append(
                f"step {step!r} 不是轨迹中存在 observation 的整数步"
            )
        if not summary_ok:
            failures[checkpoint].append("summary 为空")

    missing_reasons: dict[str, str] = {}
    for cp_id in required_ids:
        if any(entry["checkpoint"] == cp_id for entry in legal):
            continue
        reasons = _dedupe(failures.get(cp_id, []))
        if not reasons:
            reasons = ["缺少该检查点的证据引用"]
        missing_reasons[cp_id] = f"{cp_id}：{'；'.join(reasons)}"
    return legal, missing_reasons


def evidence_reference_problems(
    case: Case,
    data: dict[str, Any],
    observed_steps: set[int],
) -> list[str]:
    """Describe unfinished evidence references for a PASS/FAIL payload.

    Returns an empty list when every ``evidence_required`` checkpoint has at
    least one legal reference (verbatim id, observed integer step, non-empty
    summary). This is used to drive the runner's single limited re-judgment;
    final validation still goes through :func:`finalize_verdict`.
    """
    if not isinstance(data, dict):
        return []
    raw_verdict = data.get("verdict")
    verdict = raw_verdict.strip().upper() if isinstance(raw_verdict, str) else ""
    if verdict not in ("PASS", "FAIL"):
        return []

    required_ids = [cp.id for cp in case.evidence_required]
    _legal, missing_by_checkpoint = _normalize_evidence(
        data.get("evidence"), required_ids, observed_steps
    )
    if not missing_by_checkpoint:
        return []

    problems = [
        missing_by_checkpoint[cp_id]
        for cp_id in required_ids
        if cp_id in missing_by_checkpoint
    ]
    required_set = set(required_ids)
    entries = data.get("evidence")
    if not isinstance(entries, list):
        entries = []

    mismatched: list[str] = []
    non_string = False
    for item in entries:
        if not isinstance(item, dict):
            continue
        checkpoint = item.get("checkpoint")
        if isinstance(checkpoint, str):
            text = checkpoint.strip()
            if text and checkpoint not in required_set:
                if checkpoint not in mismatched:
                    mismatched.append(checkpoint)
        elif checkpoint is not None:
            non_string = True
    if mismatched:
        shown = "、".join(repr(item[:80]) for item in mismatched[:5])
        suffix = " 等" if len(mismatched) > 5 else ""
        problems.append(
            f"evidence 中存在未匹配的检查点引用：{shown}{suffix}；"
            f"合法检查点 id：{'、'.join(required_ids)}"
        )
    if non_string:
        problems.append("evidence 中存在非字符串的 checkpoint")
    return problems


def _normalize_ux_findings(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        title = _text(item.get("title"))
        detail = _text(item.get("detail"))
        if not title and not detail:
            continue
        step = item.get("step")
        if not (isinstance(step, int) and not isinstance(step, bool)):
            step = None
        out.append({"title": title, "detail": detail, "step": step})
    return out


def finalize_verdict(
    case: Case,
    data: dict[str, Any],
    observed_steps: set[int],
    *,
    operator_finished_by: str,
    operator_summary: str,
    redact_literals: Iterable[str] = (),
) -> dict[str, Any]:
    """Validate a parsed judge payload and build the verdicts.json entry."""
    literals = tuple(str(item) for item in redact_literals if str(item))
    if not isinstance(data, dict):
        data = {}

    raw_verdict = data.get("verdict")
    verdict = raw_verdict.strip().upper() if isinstance(raw_verdict, str) else ""
    reason = _text(data.get("reason"))
    judge_missing = _dedupe(data.get("missing") if isinstance(data.get("missing"), list) else [])
    required_ids = [cp.id for cp in case.evidence_required]
    legal_evidence, missing_by_checkpoint = _normalize_evidence(
        data.get("evidence"), required_ids, observed_steps
    )
    ux_findings = _normalize_ux_findings(data.get("ux_findings"))

    issue: dict[str, Any] | None = None
    issue_incomplete = False
    if verdict == "FAIL":
        raw_issue = data.get("issue")
        category = raw_issue.get("category") if isinstance(raw_issue, dict) else None
        signature = raw_issue.get("signature") if isinstance(raw_issue, dict) else None
        if (
            isinstance(raw_issue, dict)
            and category in ISSUE_CATEGORIES
            and isinstance(signature, str)
            and signature.strip()
        ):
            issue = {
                "category": category,
                "priority": PRIORITY_BY_CATEGORY[category],
                "title": _text(raw_issue.get("title")) or case.title,
                "signature": signature.strip(),
                "impact": _text(raw_issue.get("impact"))
                or reason
                or case.acceptance.fail_when,
                "expected": _text(raw_issue.get("expected")) or case.acceptance.pass_when,
                "actual": _text(raw_issue.get("actual"))
                or reason
                or case.acceptance.fail_when,
                "fix_goal": _text(raw_issue.get("fix_goal"))
                or f"使结果满足通过条件：{case.acceptance.pass_when}",
            }
        else:
            issue_incomplete = True

    downgrade_missing: list[str] = []
    if verdict not in ALLOWED_VERDICTS:
        downgrade_missing.append(f"判定输出不完整：verdict={raw_verdict!r}")
        result = "BLOCKED"
        reason_out = (
            f"判定未通过核心校验，降级为 BLOCKED：{reason}"
            if reason
            else "判定未通过核心校验，降级为 BLOCKED"
        )
        issue = None
        missing_out = _dedupe(downgrade_missing + judge_missing)
    elif verdict in ("PASS", "FAIL"):
        evidence_missing = [
            missing_by_checkpoint[cp_id]
            for cp_id in required_ids
            if cp_id in missing_by_checkpoint
        ]
        downgrade_missing.extend(evidence_missing)
        if verdict == "FAIL" and issue_incomplete:
            downgrade_missing.append("判定输出不完整：issue")
        if downgrade_missing:
            result = "BLOCKED"
            reason_out = (
                f"判定未通过核心校验，降级为 BLOCKED：{reason}"
                if reason
                else "判定未通过核心校验，降级为 BLOCKED"
            )
            issue = None
            missing_out = _dedupe(downgrade_missing + judge_missing)
        else:
            result = verdict
            reason_out = reason
            missing_out = []
            if result == "PASS":
                issue = None
    else:  # BLOCKED
        result = "BLOCKED"
        reason_out = reason
        issue = None
        missing_out = judge_missing
        if not missing_out:
            missing_out = [reason or "缺少判定所需的证据或条件"]

    if result == "BLOCKED" and not missing_out:
        missing_out = [reason_out or "缺少判定所需的证据或条件"]

    verdict_dict: dict[str, Any] = {
        "case_id": case.case_id,
        "user_id": case.user_id,
        "result": result,
        "reason": reason_out,
        "missing": missing_out,
        "evidence": legal_evidence,
        "ux_findings": ux_findings,
        "issue": issue if result == "FAIL" else None,
        "operator": {
            "finished_by": operator_finished_by,
            "summary": operator_summary or "",
        },
        "judged_at": utc_now(),
    }
    return _redact_verdict(verdict_dict, literals)


def blocked_verdict(
    case: Case,
    *,
    reason: str,
    missing: Iterable[str],
    operator_finished_by: str,
    operator_summary: str,
    redact_literals: Iterable[str] = (),
) -> dict[str, Any]:
    literals = tuple(str(item) for item in redact_literals if str(item))
    reason_text = _text(reason) or "无法验证"
    missing_list = _dedupe(missing)
    if not missing_list:
        missing_list = [reason_text]
    verdict_dict = {
        "case_id": case.case_id,
        "user_id": case.user_id,
        "result": "BLOCKED",
        "reason": reason_text,
        "missing": missing_list,
        "evidence": [],
        "ux_findings": [],
        "issue": None,
        "operator": {
            "finished_by": operator_finished_by,
            "summary": operator_summary or "",
        },
        "judged_at": utc_now(),
    }
    return _redact_verdict(verdict_dict, literals)


def not_run_verdict(
    case: Case,
    *,
    reason: str = "停止时尚未开始",
    operator_finished_by: str = "stopped",
    redact_literals: Iterable[str] = (),
) -> dict[str, Any]:
    literals = tuple(str(item) for item in redact_literals if str(item))
    verdict_dict = {
        "case_id": case.case_id,
        "user_id": case.user_id,
        "result": "NOT_RUN",
        "reason": _text(reason) or "停止时尚未开始",
        "missing": [],
        "evidence": [],
        "ux_findings": [],
        "issue": None,
        "operator": {
            "finished_by": operator_finished_by,
            "summary": "",
        },
        "judged_at": utc_now(),
    }
    return _redact_verdict(verdict_dict, literals)
