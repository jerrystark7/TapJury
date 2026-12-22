"""Fixtures for TapJury report CONTRACT UNIT tests.

非实机证据 / NOT real-device evidence: these helpers write synthetic run
artifacts under ``tmp_path`` only. No Chrome, no real LLM, no real product and
no real user are involved; nothing here is evidence of live UI behavior.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

FEATURE_SAVE = "创建、保存、再次阅读中文笔记"
FEATURE_SWITCH = "快速连续编辑并切换笔记"
FEATURE_REOPEN = "修改后关闭并重开应用"
FEATURE_FIND = "从多条笔记中找回资料"

START_TS = "2026-12-22T00:00:00Z"


def _ts(base: datetime, offset_s: float) -> str:
    moment = base + timedelta(seconds=float(offset_s))
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _base_dt(start: str = START_TS) -> datetime:
    raw = start[:-1] + "+00:00" if start.endswith("Z") else start
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def default_users() -> list[dict[str, Any]]:
    return [
        {"user_id": "U1", "name": "新手", "persona": "谨慎，先读提示", "seed": {"notes": []}},
        {
            "user_id": "U2",
            "name": "高频用户",
            "persona": "熟练、节奏快",
            "seed": {"notes": [{"title": "行程", "body": "周五去西湖"}]},
        },
        {
            "user_id": "U3",
            "name": "回访者",
            "persona": "信任保存反馈",
            "seed": {"notes": [{"title": "读书会", "body": "周六在东门集合"}]},
        },
        {
            "user_id": "U4",
            "name": "谨慎的回访者",
            "persona": "面对多条记录先查找再核对",
            "seed": {"notes": [{"title": "雨天备忘", "body": "蓝伞放在玄关鞋柜上层"}]},
        },
    ]


def make_case(
    case_id: str = "N-01",
    *,
    user_id: str = "U1",
    scope: str = "must",
    priority: str = "P1",
    title: str = "创建中文笔记",
    feature: str = FEATURE_SAVE,
    goal: str = "留一条中文笔记，再回来读读你写的清单。",
    preconditions: str = "个人测试空间可写，无同名笔记",
    checkpoints: list[dict[str, str]] | None = None,
    pass_when: str = "再次进入同一条，标题与完整中文正文可读",
    fail_when: str = "已确认写入后重新进入可见正文被截断、乱码或为空",
    blocked_when: str = "没有再次阅读的画面",
) -> dict[str, Any]:
    if checkpoints is None:
        checkpoints = [{"id": "reread_view", "when": "再次进入同一条笔记的正文画面"}]
    return {
        "case_id": case_id,
        "title": title,
        "feature": feature,
        "priority": priority,
        "scope": scope,
        "user_id": user_id,
        "goal": goal,
        "preconditions": preconditions,
        "acceptance": {
            "pass_when": pass_when,
            "fail_when": fail_when,
            "blocked_when": blocked_when,
        },
        "evidence_required": checkpoints,
    }


def three_case_plan(
    *,
    version: str = "B",
    plan_id: str | None = None,
    redact: list[str] | None = None,
    product_name: str = "本地笔记",
    entry: str = "http://127.0.0.1:8765/",
    platform: str = "web",
) -> dict[str, Any]:
    cases = [
        make_case(
            "N-01",
            user_id="U1",
            priority="P1",
            title="创建、保存、再次阅读中文笔记",
            feature=FEATURE_SAVE,
            checkpoints=[
                {"id": "initial_state", "when": "初始列表可确认不存在《出门清单》"},
                {"id": "save_feedback", "when": "界面出现已保存并显示完整正文"},
                {"id": "reread_view", "when": "从列表再次进入同一条可见完整正文"},
            ],
        ),
        make_case(
            "N-02",
            user_id="U2",
            priority="P0",
            title="快速连续编辑并切换笔记",
            feature=FEATURE_SWITCH,
            preconditions="《行程》写着周五去西湖，《采购》写着茶叶",
            checkpoints=[
                {"id": "initial_state", "when": "打开《行程》可见周五去西湖"},
                {"id": "second_edit", "when": "两次修改后《行程》含周六和灵隐"},
                {"id": "switch_to_purchase", "when": "切换到《采购》仍为茶叶"},
                {"id": "return_to_trip", "when": "切回《行程》可见最新正文"},
            ],
        ),
        make_case(
            "N-03",
            user_id="U3",
            priority="P0",
            title="修改后关闭并重开应用",
            feature=FEATURE_REOPEN,
            preconditions="唯一《读书会》正文为周六在东门集合，允许关闭并重新进入",
            checkpoints=[
                {"id": "initial_state", "when": "修改前《读书会》显示周六在东门集合"},
                {"id": "save_feedback", "when": "最后一次修改后显示周六在北门集合及已保存"},
                {"id": "reopen_view", "when": "关闭并从原入口重开后可见同一笔记正文"},
            ],
        ),
        make_case(
            "E-01",
            user_id="U4",
            scope="explore",
            priority="P2",
            title="从多条笔记中找回资料",
            feature=FEATURE_FIND,
            preconditions="三份资料中仅一份含蓝伞",
            checkpoints=[{"id": "found_record", "when": "找到含蓝伞记录并读到存放地点"}],
        ),
    ]
    return {
        "schema_version": 1,
        "plan_id": plan_id or f"notes-local-{version}",
        "target": {
            "name": product_name,
            "entry": entry,
            "version": version,
            "platform": platform,
            "environment": "local",
            "seed_scheme": "url-query-b64json",
            "notes": "",
        },
        "users": default_users(),
        "cases": cases,
        "safety": {
            "environment": "local",
            "allow_irreversible": False,
            "allow_remote": False,
            "redact": list(redact or []),
        },
    }


def make_verdict(
    case_id: str = "N-01",
    *,
    user_id: str = "U1",
    result: str = "PASS",
    reason: str = "依据轨迹满足全部检查点",
    evidence: list[dict[str, Any]] | None = None,
    missing: list[str] | None = None,
    issue: dict[str, Any] | None = None,
    ux_findings: list[dict[str, Any]] | None = None,
    operator: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "user_id": user_id,
        "result": result,
        "reason": reason,
        "missing": list(missing or []),
        "evidence": list(evidence or []),
        "ux_findings": list(ux_findings or []),
        "issue": issue,
        "operator": operator
        if operator is not None
        else {"finished_by": "done", "summary": "完成了任务"},
        "judged_at": "2026-12-22T00:00:10Z",
    }


def make_issue(
    *,
    category: str = "data_loss",
    signature: str = "saved-feedback-but-reopen-shows-previous-content",
    title: str = "已提示保存，重新打开《读书会》仍显示旧地点",
    impact: str = "用户以为地点已更新，回来可能走错门。",
    expected: str = "重新打开后读到周六在北门集合。",
    actual: str = "重开后同一条记录仍显示周六在东门集合。",
    fix_goal: str = "保证已确认保存的修改可在重开后读回。",
    priority: str | None = None,
) -> dict[str, Any]:
    issue: dict[str, Any] = {
        "category": category,
        "signature": signature,
        "title": title,
        "impact": impact,
        "expected": expected,
        "actual": actual,
        "fix_goal": fix_goal,
    }
    if priority is not None:
        issue["priority"] = priority
    return issue


def ev(checkpoint: str, step: int, summary: str) -> dict[str, Any]:
    return {"checkpoint": checkpoint, "step": step, "summary": summary}


def write_session(
    run_dir: Path,
    case_id: str,
    *,
    steps: list[dict[str, Any]],
    user_id: str = "U1",
    start: str = START_TS,
    session_status: str = "finished",
    finish_reason: str = "done",
    steps_count: int | None = None,
    operator_summary: str = "完成了任务",
    create_pngs: bool = True,
    write_trace: bool = True,
    write_session_json: bool = True,
) -> None:
    """Write synthetic trace.jsonl / session.json for one case.

    Each step spec: {"step": int, "offset_s": float, "text": str,
    "app_state": "open"|"closed", "screenshot": "auto"|None|str,
    "action": {...} optional, "elements": [...] optional}.
    """
    session_dir = run_dir / "sessions" / case_id
    session_dir.mkdir(parents=True, exist_ok=True)
    base = _base_dt(start)
    events: list[dict[str, Any]] = []
    offsets: list[float] = [0.0]
    ordered_steps = sorted(steps, key=lambda item: int(item.get("step", 0)))
    if write_trace:
        events.append(
            {
                "ts": _ts(base, 0),
                "case_id": case_id,
                "kind": "event",
                "step": 0,
                "event": "session_start",
                "detail": "",
            }
        )
        for spec in ordered_steps:
            step = int(spec.get("step", 0))
            offset = float(spec.get("offset_s", 0.0))
            offsets.append(offset)
            action = spec.get("action")
            if action is not None:
                events.append(
                    {
                        "ts": _ts(base, offset),
                        "case_id": case_id,
                        "kind": "decision",
                        "step": step,
                        "attempt": 1,
                        "thought": spec.get("thought", "执行下一步"),
                        "action": action,
                    }
                )
                events.append(
                    {
                        "ts": _ts(base, offset),
                        "case_id": case_id,
                        "kind": "action",
                        "step": step,
                        "action": action,
                        "ok": spec.get("ok", True),
                        "error": spec.get("error"),
                    }
                )
            app_state = spec.get("app_state", "open")
            raw_screenshot = spec.get("screenshot", "auto")
            if app_state == "closed":
                screenshot = raw_screenshot if isinstance(raw_screenshot, str) and raw_screenshot != "auto" else None
            elif raw_screenshot == "auto":
                screenshot = f"evidence/{case_id}/step-{step:04d}.png"
            elif raw_screenshot is None:
                screenshot = None
            else:
                screenshot = str(raw_screenshot)
            if screenshot is not None:
                if create_pngs and not screenshot.startswith("/") and ".." not in screenshot.split("/"):
                    png_path = run_dir / screenshot
                    png_path.parent.mkdir(parents=True, exist_ok=True)
                    if not png_path.exists():
                        png_path.write_bytes(b"\x89PNG\r\n\x1a\nsynthetic-test-png")
            events.append(
                {
                    "ts": _ts(base, offset),
                    "case_id": case_id,
                    "kind": "observation",
                    "step": step,
                    "url": "" if app_state == "closed" else "http://127.0.0.1:8765/",
                    "title": "" if app_state == "closed" else "本地笔记",
                    "app_state": app_state,
                    "text": spec.get("text", ""),
                    "elements": spec.get(
                        "elements",
                        [
                            {"id": "e1", "role": "textbox", "name": "笔记正文", "value": ""},
                            {"id": "e2", "role": "button", "name": "保存", "value": ""},
                        ],
                    ),
                    "screenshot": screenshot,
                }
            )
        last_step = int(ordered_steps[-1].get("step", 0)) if ordered_steps else 0
        last_offset = max(offsets)
        if finish_reason == "done":
            events.append(
                {
                    "ts": _ts(base, last_offset),
                    "case_id": case_id,
                    "kind": "event",
                    "step": last_step,
                    "event": "operator_done",
                    "detail": operator_summary,
                }
            )
        events.append(
            {
                "ts": _ts(base, last_offset),
                "case_id": case_id,
                "kind": "event",
                "step": last_step,
                "event": "session_end",
                "detail": finish_reason,
            }
        )
        trace_path = session_dir / "trace.jsonl"
        trace_path.write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
            encoding="utf-8",
        )
        max_step = last_step
        last_ts = _ts(base, last_offset)
    else:
        max_step = int(ordered_steps[-1].get("step", 0)) if ordered_steps else 0
        last_ts = _ts(base, max(offsets))
    if write_session_json:
        meta = {
            "case_id": case_id,
            "user_id": user_id,
            "status": session_status,
            "finish_reason": finish_reason,
            "steps": max_step if steps_count is None else steps_count,
            "started_at": _ts(base, 0),
            "finished_at": last_ts,
            "operator_summary": operator_summary,
        }
        (session_dir / "session.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


def make_run(
    tmp_path: Path,
    *,
    run_id: str = "r-test-0001",
    plan: dict[str, Any] | None = None,
    verdicts: list[dict[str, Any]] | None = None,
    sessions: dict[str, dict[str, Any]] | None = None,
    handled: dict[str, Any] | None = None,
    status: str = "completed",
    stop_reason: str | None = None,
    retest_of: dict[str, Any] | None = None,
    product_overrides: dict[str, Any] | None = None,
    cases_planned: list[str] | None = None,
    cases_run: list[str] | None = None,
    write_verdicts: bool = True,
    run_dir: Path | None = None,
) -> Path:
    plan = plan if plan is not None else three_case_plan()
    verdicts = verdicts if verdicts is not None else []
    run_dir = run_dir if run_dir is not None else tmp_path / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    (run_dir / "plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    target = plan.get("target") if isinstance(plan.get("target"), dict) else {}
    product = {
        "name": target.get("name", "本地笔记"),
        "version": target.get("version", "B"),
        "platform": target.get("platform", "web"),
        "entry": target.get("entry", "http://127.0.0.1:8765/"),
        "environment": target.get("environment", "local"),
    }
    if product_overrides:
        product.update(product_overrides)
    must_ids = [
        str(case.get("case_id"))
        for case in plan.get("cases") or []
        if isinstance(case, dict) and case.get("scope", "must") == "must"
    ]
    if cases_planned is None:
        cases_planned = must_ids
    if cases_run is None:
        cases_run = [
            str(item.get("case_id"))
            for item in verdicts
            if item.get("result") != "NOT_RUN"
        ]
    run_meta = {
        "schema_version": 1,
        "run_id": run_id,
        "plan_id": plan.get("plan_id", "notes-demo"),
        "tapjury_version": "0.1.0",
        "product": product,
        "started_at": "2026-12-22T00:00:00Z",
        "finished_at": "2026-12-22T00:01:00Z",
        "status": status,
        "stop_reason": stop_reason,
        "retest_of": retest_of,
        "cases_planned": cases_planned,
        "cases_run": cases_run,
    }
    (run_dir / "run.json").write_text(
        json.dumps(run_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if write_verdicts:
        (run_dir / "verdicts.json").write_text(
            json.dumps(
                {"schema_version": 1, "run_id": run_id, "verdicts": verdicts},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    for case_id, kwargs in (sessions or {}).items():
        params = dict(kwargs or {})
        params.setdefault(
            "user_id",
            next(
                (
                    str(case.get("user_id"))
                    for case in plan.get("cases") or []
                    if isinstance(case, dict) and case.get("case_id") == case_id
                ),
                "U1",
            ),
        )
        write_session(run_dir, case_id, **params)
    if handled is not None:
        payload: dict[str, Any] = {}
        for key, value in handled.items():
            if isinstance(value, dict):
                payload[key] = value
            else:
                payload[key] = {"handled": bool(value), "updated_at": "2026-12-22T00:00:05Z"}
        (run_dir / "handled.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return run_dir


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def snapshot_dir(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in sorted(path.rglob("*")):
        if item.is_file():
            out[str(item.relative_to(path))] = hashlib.sha256(item.read_bytes()).hexdigest()
    return out


def standard_buggy_run(tmp_path: Path, *, run_id: str = "r-buggy", handled: dict | None = None) -> Path:
    """N-01 PASS, N-02 PASS, N-03 FAIL (P0 data_loss), E-01 explore unselected."""
    plan = three_case_plan(version="B")
    verdicts = [
        make_verdict(
            "N-01",
            user_id="U1",
            result="PASS",
            reason="新建后从列表重进，完整中文正文可读",
            evidence=[
                ev("initial_state", 0, "空列表，无《出门清单》"),
                ev("save_feedback", 2, "编辑器显示《出门清单》与“已保存”"),
                ev("reread_view", 4, "从列表再次进入，正文完整可读"),
            ],
        ),
        make_verdict(
            "N-02",
            user_id="U2",
            result="PASS",
            reason="两次连续修改后切《采购》仍为茶叶，切回《行程》含周六、灵隐",
            evidence=[
                ev("initial_state", 0, "《行程》显示“周五去西湖”"),
                ev("second_edit", 4, "第二次修改后显示“周六去灵隐”与“已保存”"),
                ev("switch_to_purchase", 5, "《采购》仍为“茶叶”"),
                ev("return_to_trip", 6, "切回《行程》显示“周六去灵隐”"),
            ],
        ),
        make_verdict(
            "N-03",
            user_id="U3",
            result="FAIL",
            reason="已提示保存，重开后《读书会》仍为周六在东门集合",
            evidence=[
                ev("initial_state", 0, "《读书会》原文“周六在东门集合”"),
                ev("save_feedback", 3, "修改后显示“周六在北门集合”与“已保存”"),
                ev("reopen_view", 6, "关闭重开后《读书会》仍为“周六在东门集合”"),
            ],
            issue=make_issue(),
        ),
    ]
    sessions = {
        "N-01": {
            "user_id": "U1",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "还没有笔记"},
                {
                    "step": 1,
                    "offset_s": 2.0,
                    "action": {"type": "fill", "target": "e1", "text": "带钥匙、雨伞和水杯"},
                    "text": "出门清单 带钥匙、雨伞和水杯",
                },
                {
                    "step": 2,
                    "offset_s": 3.0,
                    "action": {"type": "click", "target": "e2"},
                    "text": "已保存",
                },
                {
                    "step": 3,
                    "offset_s": 4.0,
                    "action": {"type": "click", "target": "e1"},
                    "text": "出门清单 带钥匙、雨伞和水杯",
                },
                {"step": 4, "offset_s": 5.0, "text": "出门清单 带钥匙、雨伞和水杯", "action": {"type": "done", "summary": "读回完成"}},
            ],
        },
        "N-02": {
            "user_id": "U2",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "行程 周五去西湖"},
                {
                    "step": 4,
                    "offset_s": 4.0,
                    "action": {"type": "fill", "target": "e1", "text": "周六去灵隐"},
                    "text": "行程 周六去灵隐 已保存",
                },
                {"step": 5, "offset_s": 5.0, "action": {"type": "click", "target": "e2"}, "text": "采购 茶叶"},
                {"step": 6, "offset_s": 6.0, "text": "行程 周六去灵隐", "action": {"type": "done", "summary": "检查完成"}},
            ],
        },
        "N-03": {
            "user_id": "U3",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "读书会 周六在东门集合"},
                {
                    "step": 3,
                    "offset_s": 6.0,
                    "action": {"type": "fill", "target": "e1", "text": "周六在北门集合"},
                    "text": "读书会 周六在北门集合 已保存",
                },
                {
                    "step": 4,
                    "offset_s": 9.0,
                    "action": {"type": "close_app"},
                    "app_state": "closed",
                    "screenshot": None,
                    "text": "",
                },
                {
                    "step": 6,
                    "offset_s": 15.0,
                    "action": {"type": "open_app"},
                    "text": "读书会 周六在东门集合",
                },
            ],
        },
    }
    return make_run(
        tmp_path,
        run_id=run_id,
        plan=plan,
        verdicts=verdicts,
        sessions=sessions,
        handled=handled,
    )
