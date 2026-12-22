"""Fixtures and a small local stub HTTP server for T-016 web/site/report tests.

非实机证据 / NOT full end-to-end evidence:
- The stub server serves the real static files under ``web/`` and fake in-memory
  API responses matching ``docs/contracts-live.md`` §4/§7/§8.
- ``tests/report/fixtures/smoke2_buggy`` is a frozen read-only copy of the
  historical smoke2-buggy report JSON / N-03 trace / session / two real N-03
  screenshots (all synthetic notes-app test data). Other PNGs are generated
  placeholders for HTTP serving only.
- Other report fixtures are synthetic JSON built to exercise the front-end.
- Real-Chrome browser tests use these fixtures to verify rendering and request
  wiring only; they are not live model or product acceptance evidence.
"""
from __future__ import annotations

import binascii
import copy
import json
import shutil
import struct
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote, urlsplit

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
SMOKE2_FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "smoke2_buggy"

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml; charset=utf-8",
    ".png": "image/png",
    ".json": "application/json; charset=utf-8",
    ".jsonl": "application/x-ndjson; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}


def minimal_png(width: int = 16, height: int = 10, rgb: tuple[int, int, int] = (248, 248, 244)) -> bytes:
    """Return a valid tiny RGB PNG (no external dependencies)."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", binascii.crc32(tag + data) & 0xFFFFFFFF)
        )

    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


# ---------------------------------------------------------------------------
# Synthetic report fixtures
# ---------------------------------------------------------------------------


def _user(user_id: str, name: str, persona: str) -> dict[str, Any]:
    return {"user_id": user_id, "name": name, "persona": persona}


def synthetic_plan(entry: str = "http://127.0.0.1:8765/") -> dict[str, Any]:
    users = [
        _user("U1", "小禾", "新手，先读明显提示"),
        _user("U2", "阿迅", "急性子，连改两处后立刻切换"),
        _user("U3", "小岚", "回访者，离开后从原入口回来"),
        _user("U4", "阿简", "熟练用户，寻找更短路径"),
        _user("U5", "安安", "容易出错，需要看懂提示并恢复"),
    ]
    cases = [
        {
            "case_id": "A-01",
            "title": "创建并再次阅读中文笔记",
            "feature": "创建、保存、再次阅读",
            "priority": "P1",
            "scope": "must",
            "user_id": "U1",
            "goal": "留一条中文笔记，再回来读读你写的清单。",
            "preconditions": "使用独立合成测试资料",
            "acceptance": {
                "pass_when": "从列表再次进入同一条，标题与完整正文可读",
                "fail_when": "重进后正文被截断、乱码或为空",
                "blocked_when": "没有再次阅读的画面",
            },
            "evidence_required": [{"id": "reread_view", "when": "再次进入同一条的正文画面"}],
        },
        {
            "case_id": "A-02",
            "title": "连续修改并切换笔记",
            "feature": "连续编辑与切换",
            "priority": "P0",
            "scope": "must",
            "user_id": "U2",
            "goal": "先改两处内容，再切换到另一条笔记并返回查看。",
            "preconditions": "两份合成测试笔记已就绪",
            "acceptance": {
                "pass_when": "两次修改都保留，另一条未变",
                "fail_when": "修改回退或内容串写",
                "blocked_when": "未能形成连续修改与切换",
            },
            "evidence_required": [{"id": "switch_view", "when": "切换后可见两条笔记"}],
        },
        {
            "case_id": "A-03",
            "title": "离开后回来查看",
            "feature": "保存与重开",
            "priority": "P0",
            "scope": "must",
            "user_id": "U3",
            "goal": "更新备忘后关掉应用，稍后重新打开查看内容。",
            "preconditions": "唯一一条合成备忘",
            "acceptance": {
                "pass_when": "重开后读到本次保存的最新内容",
                "fail_when": "成功反馈后重开仍读到旧内容",
                "blocked_when": "关闭或重开受阻",
            },
            "evidence_required": [
                {"id": "save_feedback", "when": "最后一次修改后看到保存反馈"},
                {"id": "reopen_view", "when": "重新打开后可见同一记录"},
            ],
        },
        {
            "case_id": "A-04",
            "title": "从多条资料中查找记录",
            "feature": "查找与筛选",
            "priority": "P2",
            "scope": "explore",
            "user_id": "U4",
            "goal": "找出提到蓝伞的记录并读存放地点。",
            "preconditions": "三份合成资料中仅一份含蓝伞",
            "acceptance": {
                "pass_when": "找到并读到地点",
                "fail_when": "明确无结果而资料中可见匹配",
                "blocked_when": "查找入口未确认",
            },
            "evidence_required": [{"id": "found_view", "when": "找到记录的画面"}],
        },
    ]
    return {
        "schema_version": 1,
        "plan_id": "auto-test1234",
        "target": {
            "name": "本地笔记",
            "entry": entry,
            "version": "auto",
            "platform": "web",
            "environment": "local",
            "seed_scheme": "none",
            "notes": "",
        },
        "users": users,
        "cases": cases,
        "safety": {
            "environment": "local",
            "allow_irreversible": False,
            "allow_remote": False,
            "redact": [],
        },
    }


def default_analyze_result(body: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = body or {}
    url = str(payload.get("url") or "http://127.0.0.1:8765/")
    count = int(payload.get("user_count") or 3)
    plan = synthetic_plan(url)
    plan["users"] = plan["users"][: max(1, min(5, count))]
    valid_users = {user["user_id"] for user in plan["users"]}
    for index, case in enumerate(plan["cases"]):
        if case["user_id"] not in valid_users:
            case["user_id"] = plan["users"][index % len(plan["users"])]["user_id"]
    preview = {
        "target": plan["target"],
        "users": plan["users"],
        "cases": [case for case in plan["cases"] if case["scope"] == "must"],
        "explore": [case for case in plan["cases"] if case["scope"] == "explore"],
    }
    return {"analysis_id": "an-test-1", "plan": plan, "preview": preview}


def synthetic_buggy_report() -> dict[str, Any]:
    """Synthetic buggy report: N-01/N-02 PASS, N-03 FAIL (P0 data_loss) + U-01."""
    return {
        "schema_version": 1,
        "report_id": "rep-r-buggy",
        "run_id": "r-buggy",
        "generated_at": "2026-12-22T04:00:00Z",
        "retest_of": None,
        "product": {
            "name": "本地笔记",
            "version": "B",
            "platform": "web",
            "entry": "http://127.0.0.1:8765/",
            "environment": "local",
        },
        "run": {
            "started_at": "2026-12-22T03:59:00Z",
            "finished_at": "2026-12-22T04:00:00Z",
            "status": "completed",
            "interrupted": False,
            "stop_reason": None,
        },
        "scope": {
            "must_cases": 3,
            "explore_cases": 1,
            "explore": [
                {"case_id": "E-01", "title": "从多条笔记中找回资料", "selected": False}
            ],
        },
        "counts": {
            "must_total": 3,
            "attempted": 3,
            "conclusive": 3,
            "pass": 2,
            "fail": 1,
            "blocked": 0,
            "not_run": 0,
        },
        "platform_support": {
            "web": "tested_in_this_run",
            "desktop": "not_verified",
            "android": "not_verified",
            "ios": "not_verified",
        },
        "feature_coverage": [
            {
                "feature": "创建、保存、再次阅读",
                "case_ids": ["N-01"],
                "must_total": 1,
                "denominator": 1,
                "attempted": 1,
                "conclusive": 1,
                "pass": 1,
                "fail": 0,
                "blocked": 0,
                "not_run": 0,
            },
            {
                "feature": "连续编辑与切换",
                "case_ids": ["N-02"],
                "must_total": 1,
                "denominator": 1,
                "attempted": 1,
                "conclusive": 1,
                "pass": 1,
                "fail": 0,
                "blocked": 0,
                "not_run": 0,
            },
            {
                "feature": "修改后关闭并重开应用",
                "case_ids": ["N-03"],
                "must_total": 1,
                "denominator": 1,
                "attempted": 1,
                "conclusive": 1,
                "pass": 0,
                "fail": 1,
                "blocked": 0,
                "not_run": 0,
            },
        ],
        "cases": [
            {
                "case_id": "N-01",
                "title": "创建、保存、再次阅读中文笔记",
                "feature": "创建、保存、再次阅读",
                "scope": "must",
                "priority": "P1",
                "user_id": "U1",
                "user_name": "小禾",
                "result": "PASS",
                "reason": "新建后从列表重进，完整中文正文可读",
                "missing": [],
                "evidence": ["E01", "E02", "E03"],
                "issue_ids": [],
                "ux_finding_ids": [],
                "trace": "sessions/N-01/trace.jsonl",
                "goal": "留一条叫《出门清单》的中文笔记，记下带钥匙、雨伞和水杯。",
                "preconditions": "个人测试空间可写，无同名笔记",
                "acceptance": {
                    "pass_when": "从列表再次进入同一条，标题与正文可读",
                    "fail_when": "重进可见正文被截断、乱码或为空",
                    "blocked_when": "没有再次阅读的画面",
                },
                "operator": {"finished_by": "done", "summary": "再次打开读到了清单。"},
                "attempts": 1,
            },
            {
                "case_id": "N-02",
                "title": "快速连续编辑并切换笔记",
                "feature": "连续编辑与切换",
                "scope": "must",
                "priority": "P0",
                "user_id": "U2",
                "user_name": "阿迅",
                "result": "PASS",
                "reason": "两次修改保留，采购清单仍为茶叶",
                "missing": [],
                "evidence": ["E04", "E05"],
                "issue_ids": [],
                "ux_finding_ids": [],
                "trace": "sessions/N-02/trace.jsonl",
                "goal": "先改行程，再切到采购，再回来核对。",
                "preconditions": "《行程》与《采购》两份测试笔记",
                "acceptance": {
                    "pass_when": "两处修改都保留，另一条未变",
                    "fail_when": "修改回退或内容串写",
                    "blocked_when": "缺少区分两条笔记的画面",
                },
                "operator": {"finished_by": "done", "summary": "切换后两条都正确。"},
                "attempts": 1,
            },
            {
                "case_id": "N-03",
                "title": "修改后关闭并重开应用",
                "feature": "修改后关闭并重开应用",
                "scope": "must",
                "priority": "P0",
                "user_id": "U3",
                "user_name": "小岚",
                "result": "FAIL",
                "reason": "已提示保存，重开后《读书会》仍显示周六在东门集合",
                "missing": [],
                "evidence": ["E06", "E07", "E08", "E09"],
                "issue_ids": ["I-01"],
                "ux_finding_ids": ["U-01"],
                "trace": "sessions/N-03/trace.jsonl",
                "goal": "把《读书会》改到北门集合，关掉应用后重新打开查看。",
                "preconditions": "唯一《读书会》正文为周六在东门集合",
                "acceptance": {
                    "pass_when": "重开后同一笔记仍显示周六和北门",
                    "fail_when": "成功反馈后重开可见旧地点",
                    "blocked_when": "关闭或重开受阻",
                },
                "operator": {"finished_by": "done", "summary": "保存后关掉再打开，还是东门。"},
                "attempts": 1,
            },
        ],
        "issues": [
            {
                "id": "I-01",
                "issue_id": "I-01",
                "category": "data_loss",
                "priority": "P0",
                "severity": "P0",
                "title": "已提示保存，重新打开《读书会》仍显示旧地点",
                "signature": "saved-feedback-but-reopen-shows-previous-content",
                "impact": "用户以为地点已更新，回来可能按旧地点走错门。",
                "expected": "重新打开后读到周六在北门集合。",
                "actual": "重开后同一条记录仍显示周六在东门集合。",
                "fix_goal": "保证已确认保存的修改可在重开后读回。",
                "recommendation": "让保存反馈与真实持久化结果一致；无法保存时明确提示。",
                "trigger_condition": "唯一《读书会》正文为周六在东门集合，允许关闭并重新进入",
                "feature": "修改后关闭并重开应用",
                "features": ["修改后关闭并重开应用"],
                "repro_steps": [
                    {
                        "step": 0,
                        "offset_s": 0.0,
                        "evidence_id": "E06",
                        "text": "打开《读书会》，正文为周六在东门集合。",
                    },
                    {
                        "step": 3,
                        "offset_s": 6.0,
                        "evidence_id": "E07",
                        "text": "在「笔记正文」填写“周六在北门集合”；界面显示已保存。",
                    },
                    {
                        "step": 6,
                        "offset_s": 15.0,
                        "evidence_id": "E09",
                        "text": "关闭并重新打开应用；同一条笔记仍显示周六在东门集合。",
                    },
                ],
                "affected_cases": ["N-03"],
                "affected_users": ["U3"],
                "observation_count": 1,
                "attempt_count": 1,
                "evidence": ["E06", "E07", "E09"],
                "handled": False,
                "status": "open",
                "retest": None,
                "retest_method": "使用相同 case_id 与等价起始资料，更换目标版本后复测。",
            }
        ],
        "ux_findings": [
            {
                "id": "U-01",
                "case_id": "N-03",
                "title": "保存反馈消失太快",
                "detail": "提示一闪而过，用户不确定是否真正保存。",
                "step": 5,
                "evidence_id": "E08",
                "handled": False,
            }
        ],
        "needs_retest": {"blocked": [], "not_run": []},
        "evidence": [
            {
                "id": "E01",
                "case_id": "N-01",
                "user_id": "U1",
                "step": 0,
                "checkpoint": "initial_state",
                "kind": "observation",
                "path": "evidence/N-01/step-0000.png",
                "summary": "列表为空，还没有笔记。",
                "redacted": True,
            },
            {
                "id": "E02",
                "case_id": "N-01",
                "user_id": "U1",
                "step": 2,
                "checkpoint": "save_feedback",
                "kind": "observation",
                "path": "evidence/N-01/step-0002.png",
                "summary": "界面出现已保存，正文为“带钥匙、雨伞和水杯”。",
                "redacted": True,
            },
            {
                "id": "E03",
                "case_id": "N-01",
                "user_id": "U1",
                "step": 4,
                "checkpoint": "reread_view",
                "kind": "observation",
                "path": "evidence/N-01/step-0004.png",
                "summary": "从列表再次进入，标题与完整中文正文可读。",
                "redacted": True,
            },
            {
                "id": "E04",
                "case_id": "N-02",
                "user_id": "U2",
                "step": 0,
                "checkpoint": "initial_state",
                "kind": "observation",
                "path": "evidence/N-02/step-0000.png",
                "summary": "打开《行程》看到“周五去西湖”。",
                "redacted": True,
            },
            {
                "id": "E05",
                "case_id": "N-02",
                "user_id": "U2",
                "step": 3,
                "checkpoint": "switch_to_purchase",
                "kind": "observation",
                "path": "evidence/N-02/step-0003.png",
                "summary": "切到《采购》仍为“茶叶”，返回《行程》为“周六去灵隐”。",
                "redacted": True,
            },
            {
                "id": "E06",
                "case_id": "N-03",
                "user_id": "U3",
                "step": 0,
                "checkpoint": "initial_state",
                "kind": "observation",
                "path": "evidence/N-03/step-0000.png",
                "summary": "《读书会》原文“周六在东门集合”。",
                "redacted": True,
            },
            {
                "id": "E07",
                "case_id": "N-03",
                "user_id": "U3",
                "step": 3,
                "checkpoint": "save_feedback",
                "kind": "observation",
                "path": "evidence/N-03/step-0003.png",
                "summary": "《读书会》显示“周六在北门集合”与“已保存”。",
                "redacted": True,
            },
            {
                "id": "E08",
                "case_id": "N-03",
                "user_id": "U3",
                "step": 5,
                "checkpoint": "ux_finding",
                "kind": "observation",
                "path": "evidence/N-03/step-0005.png",
                "summary": "保存提示一闪而过，用户不确定是否真正保存。",
                "redacted": True,
            },
            {
                "id": "E09",
                "case_id": "N-03",
                "user_id": "U3",
                "step": 6,
                "checkpoint": "reopen_view",
                "kind": "observation",
                "path": "evidence/N-03/step-0006.png",
                "summary": "关闭重开后《读书会》仍显示“周六在东门集合”。",
                "redacted": True,
            },
        ],
        "sessions": [
            {
                "case_id": "N-01",
                "user_id": "U1",
                "status": "finished",
                "steps": 4,
                "trace": "sessions/N-01/trace.jsonl",
                "screenshot_count": 3,
            },
            {
                "case_id": "N-02",
                "user_id": "U2",
                "status": "finished",
                "steps": 3,
                "trace": "sessions/N-02/trace.jsonl",
                "screenshot_count": 2,
            },
            {
                "case_id": "N-03",
                "user_id": "U3",
                "status": "finished",
                "steps": 6,
                "trace": "sessions/N-03/trace.jsonl",
                "screenshot_count": 4,
            },
        ],
        "comparison": None,
        "denominators": {
            "counts": "must_total（本轮计划必测任务总数）",
            "feature_coverage": "该功能下本轮必测任务数",
            "cases": "每项必测任务每轮只计一次",
        },
        "safety": {
            "environment": "local",
            "allow_irreversible": False,
            "allow_remote": False,
            "redact_literal_count": 0,
        },
        "explore_findings": [],
    }


def synthetic_retest_report() -> dict[str, Any]:
    base = copy.deepcopy(synthetic_buggy_report())
    base.update(
        {
            "report_id": "rep-r-retest-c",
            "run_id": "r-retest-c",
            "generated_at": "2026-12-22T04:10:00Z",
            "retest_of": {
                "run_id": "r-buggy",
                "case_ids": ["N-03"],
                "target_version_from": "B",
            },
            "product": {
                "name": "本地笔记",
                "version": "C",
                "platform": "web",
                "entry": "http://127.0.0.1:8765/",
                "environment": "local",
            },
            "scope": {
                "must_cases": 1,
                "explore_cases": 0,
                "explore": [],
            },
            "counts": {
                "must_total": 1,
                "attempted": 1,
                "conclusive": 1,
                "pass": 1,
                "fail": 0,
                "blocked": 0,
                "not_run": 0,
            },
            "feature_coverage": [
                {
                    "feature": "修改后关闭并重开应用",
                    "case_ids": ["N-03"],
                    "must_total": 1,
                    "denominator": 1,
                    "attempted": 1,
                    "conclusive": 1,
                    "pass": 1,
                    "fail": 0,
                    "blocked": 0,
                    "not_run": 0,
                }
            ],
            "cases": [
                {
                    "case_id": "N-03",
                    "title": "修改后关闭并重开应用",
                    "feature": "修改后关闭并重开应用",
                    "scope": "must",
                    "priority": "P0",
                    "user_id": "U3",
                    "user_name": "小岚",
                    "result": "PASS",
                    "reason": "重开后读到周六在北门集合",
                    "missing": [],
                    "evidence": ["E01", "E02", "E03"],
                    "issue_ids": [],
                    "ux_finding_ids": [],
                    "trace": "sessions/N-03/trace.jsonl",
                    "goal": "把《读书会》改到北门集合，关掉应用后重新打开查看。",
                    "preconditions": "唯一《读书会》正文为周六在东门集合",
                    "acceptance": {
                        "pass_when": "重开后同一笔记仍显示周六和北门",
                        "fail_when": "成功反馈后重开可见旧地点",
                        "blocked_when": "关闭或重开受阻",
                    },
                    "operator": {"finished_by": "done", "summary": "重开读到了北门。"},
                    "attempts": 1,
                }
            ],
            "issues": [],
            "ux_findings": [],
            "evidence": [
                {
                    "id": "E01",
                    "case_id": "N-03",
                    "user_id": "U3",
                    "step": 0,
                    "checkpoint": "initial_state",
                    "kind": "observation",
                    "path": "evidence/N-03/step-0000.png",
                    "summary": "《读书会》原文“周六在东门集合”。",
                    "redacted": True,
                },
                {
                    "id": "E02",
                    "case_id": "N-03",
                    "user_id": "U3",
                    "step": 3,
                    "checkpoint": "save_feedback",
                    "kind": "observation",
                    "path": "evidence/N-03/step-0003.png",
                    "summary": "《读书会》显示“周六在北门集合”与“已保存”。",
                    "redacted": True,
                },
                {
                    "id": "E03",
                    "case_id": "N-03",
                    "user_id": "U3",
                    "step": 6,
                    "checkpoint": "reopen_view",
                    "kind": "observation",
                    "path": "evidence/N-03/step-0006.png",
                    "summary": "关闭重开后《读书会》显示“周六在北门集合”。",
                    "redacted": True,
                },
            ],
            "sessions": [
                {
                    "case_id": "N-03",
                    "user_id": "U3",
                    "status": "finished",
                    "steps": 6,
                    "trace": "sessions/N-03/trace.jsonl",
                    "screenshot_count": 3,
                }
            ],
            "comparison": [
                {
                    "case_id": "N-03",
                    "original_run_id": "r-buggy",
                    "original_result": "FAIL",
                    "original_issue_ids": ["I-01"],
                    "current_result": "PASS",
                    "status": "verified_resolved",
                    "evidence_before": ["E06", "E07", "E09"],
                    "evidence_after": ["E01", "E02", "E03"],
                    "note": "本任务本次通过；本问题已验证解决。",
                }
            ],
            "comparison_context": {
                "original_run_id": "r-buggy",
                "original_report_id": "rep-r-buggy",
                "target_version_from": "B",
                "target_version_to": "C",
                "retested_case_ids": ["N-03"],
                "not_retested_cases": [
                    {
                        "case_id": "N-01",
                        "title": "创建、保存、再次阅读中文笔记",
                        "user_id": "U1",
                        "user_name": "小禾",
                        "result": "PASS",
                        "issue_ids": [],
                    },
                    {
                        "case_id": "N-02",
                        "title": "快速连续编辑并切换笔记",
                        "user_id": "U2",
                        "user_name": "阿迅",
                        "result": "PASS",
                        "issue_ids": [],
                    },
                ],
                "resolved_issue_ids": ["I-01"],
                "still_failing_issue_ids": [],
                "unverified_issue_ids": [],
                "new_issue_ids": [],
                "ux_findings_retained": [],
            },
            "needs_retest": {"blocked": [], "not_run": []},
        }
    )
    return base


def synthetic_empty_report() -> dict[str, Any]:
    report = copy.deepcopy(synthetic_buggy_report())
    report.update(
        {
            "report_id": "rep-r-empty",
            "run_id": "r-empty",
            "scope": {
                "must_cases": 0,
                "explore_cases": 1,
                "explore": [{"case_id": "E-01", "title": "查找笔记", "selected": False}],
            },
            "counts": {
                "must_total": 0,
                "attempted": 0,
                "conclusive": 0,
                "pass": 0,
                "fail": 0,
                "blocked": 0,
                "not_run": 0,
            },
            "feature_coverage": [],
            "cases": [],
            "issues": [],
            "ux_findings": [],
            "evidence": [],
            "sessions": [],
            "explore_findings": [],
            "needs_retest": {"blocked": [], "not_run": []},
            "comparison": None,
        }
    )
    return report


def synthetic_good_report() -> dict[str, Any]:
    report = copy.deepcopy(synthetic_buggy_report())
    for case in report["cases"]:
        case["result"] = "PASS"
        case["issue_ids"] = []
        case["ux_finding_ids"] = []
    report["report_id"] = "rep-r-good"
    report["run_id"] = "r-good"
    report["counts"] = {
        "must_total": 3,
        "attempted": 3,
        "conclusive": 3,
        "pass": 3,
        "fail": 0,
        "blocked": 0,
        "not_run": 0,
    }
    for item in report["feature_coverage"]:
        item["pass"] = item["must_total"]
        item["fail"] = 0
    report["issues"] = []
    report["ux_findings"] = []
    return report


def load_smoke2_report() -> dict[str, Any]:
    return json.loads((SMOKE2_FIXTURE_DIR / "report.json").read_text(encoding="utf-8"))


def write_run_fixture(
    tmp_path: Path,
    report: dict[str, Any],
    *,
    copy_from: Path | None = None,
    extra_files: dict[str, bytes] | None = None,
    run_meta_extra: dict[str, Any] | None = None,
) -> Path:
    run_id = str(report["run_id"])
    run_dir = tmp_path / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    if copy_from is not None:
        shutil.copytree(copy_from, run_dir, dirs_exist_ok=True)
    (run_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (run_dir / "report.md").write_text(f"# {report.get('report_id', run_id)}\n", encoding="utf-8")
    run_meta: dict[str, Any] = {
        "schema_version": 1,
        "run_id": run_id,
        "status": (report.get("run") or {}).get("status", "completed"),
        "product": report.get("product"),
    }
    if run_meta_extra:
        run_meta.update(run_meta_extra)
    (run_dir / "run.json").write_text(
        json.dumps(run_meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    # Ensure every evidence path served by the stub is a real non-empty PNG.
    for index, evidence in enumerate(report.get("evidence") or []):
        path = evidence.get("path") if isinstance(evidence, dict) else None
        if not isinstance(path, str) or not path:
            continue
        if path.startswith("/") or ".." in path.split("/") or "\\" in path:
            continue
        target = run_dir / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.stat().st_size == 0:
            rgb = (36 + index * 13 % 180, 80 + index * 17 % 150, 120 + index * 19 % 120)
            target.write_bytes(minimal_png(16, 10, rgb))
    # Empty trace placeholders avoid 404 fetches for synthetic reports whose
    # frames come from report evidence; real fixtures (smoke2) copy their trace.
    for case in report.get("cases") or []:
        if not isinstance(case, dict):
            continue
        trace = case.get("trace")
        if isinstance(trace, str) and trace and ".." not in trace.split("/") and not trace.startswith("/"):
            trace_path = run_dir / trace
            trace_parent = trace_path.parent
            trace_parent.mkdir(parents=True, exist_ok=True)
            if not trace_path.exists():
                trace_path.write_text("", encoding="utf-8")
            session_meta = trace_parent / "session.json"
            if not session_meta.exists():
                session_meta.write_text(
                    json.dumps(
                        {
                            "case_id": case.get("case_id"),
                            "user_id": case.get("user_id"),
                            "status": "finished",
                            "finish_reason": "done",
                            "steps": 0,
                            "started_at": (report.get("run") or {}).get("started_at"),
                            "finished_at": (report.get("run") or {}).get("finished_at"),
                            "operator_summary": "",
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
    for relative, data in (extra_files or {}).items():
        target = run_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return run_dir


def prepare_smoke2_run(tmp_path: Path) -> tuple[dict[str, Any], Path]:
    report = load_smoke2_report()
    run_dir = write_run_fixture(tmp_path, report, copy_from=SMOKE2_FIXTURE_DIR)
    return report, run_dir


# ---------------------------------------------------------------------------
# Stub HTTP server
# ---------------------------------------------------------------------------


def default_capabilities() -> dict[str, Any]:
    return {
        "desktop": {
            "status": "blocked",
            "via": "freefall",
            "reason": "桌面 App 执行器尚未在此环境就绪（未通过实机验证）。",
            "recovery": "检查本机辅助功能与屏幕录制权限，并确认 Freefall 适配器可用后重试。",
        },
        "android": {
            "status": "not_verified",
            "via": "appium",
            "reason": "未连接获准的 Android 真机；该平台尚未验证。",
            "recovery": "连接获准的 Android 测试设备并准备 Appium 后重试。",
        },
        "ios": {
            "status": "not_verified",
            "via": "appium",
            "reason": "未连接获准的 iOS 真机；该平台尚未验证。",
            "recovery": "连接获准的 iOS 测试设备并准备 Appium 后重试。",
        },
    }


def report_run_info(
    report: dict[str, Any],
    *,
    status: str = "completed",
    source: str = "run",
    has_live: bool = False,
    has_report: bool = True,
    pending: bool = False,
) -> dict[str, Any]:
    return {
        "run_id": report.get("run_id"),
        "status": status,
        "pending": pending,
        "live": {"available": has_live, "last_seq": 0},
        "report_available": has_report,
        "counts": report.get("counts"),
        "retest_of": report.get("retest_of"),
        "product": report.get("product"),
        "source": source,
    }


def report_list_entry(
    report: dict[str, Any],
    *,
    status: str = "completed",
    source: str = "run",
    has_live: bool = False,
    has_report: bool = True,
    started_at: str | None = None,
    finished_at: str | None = None,
) -> dict[str, Any]:
    run = report.get("run") or {}
    counts = report.get("counts") or {}
    return {
        "run_id": report.get("run_id"),
        "status": status,
        "started_at": started_at or run.get("started_at"),
        "finished_at": finished_at or run.get("finished_at"),
        "product": report.get("product"),
        "must_total": counts.get("must_total", 0),
        "counts": counts,
        "retest_of": report.get("retest_of"),
        "has_live": has_live,
        "has_report": has_report,
        "source": source,
    }


class StubState:
    def __init__(self) -> None:
        self.health_status = 200
        self.health_body: dict[str, Any] = {
            "ok": True,
            "version": "0.1.0",
            "runs_dir": ".tapjury/runs",
            "allow_remote": False,
        }
        self.capabilities_status = 200
        self.capabilities_body: dict[str, Any] = default_capabilities()
        self.runs: list[dict[str, Any]] = []
        self.reports: dict[str, dict[str, Any]] = {}
        self.run_infos: dict[str, dict[str, Any]] = {}
        self.retests: dict[str, list[dict[str, Any]]] = {}
        self.run_dirs: dict[str, Path] = {}
        self.analyze_error: tuple[int, dict[str, Any]] | None = None
        self.analyze_result: dict[str, Any] | Callable[[dict[str, Any]], dict[str, Any]] | None = None
        self.runs_post_error: tuple[int, dict[str, Any]] | None = None
        self.runs_post_result: dict[str, Any] | Callable[[dict[str, Any]], dict[str, Any]] | None = None
        self.handle_error: tuple[int, dict[str, Any]] | None = None
        self.retest_error: tuple[int, dict[str, Any]] | None = None
        self.retest_result: dict[str, Any] | Callable[[str, dict[str, Any]], dict[str, Any]] | None = None
        self.report_overrides: dict[str, tuple[int, dict[str, Any]]] = {}
        self.run_info_overrides: dict[str, tuple[int, dict[str, Any]]] = {}
        self.model_settings_js: str | None = None
        self.model_settings_css: str | None = None
        self.run_file_overrides: dict[tuple[str, str], bytes] = {}
        self.retests_error: tuple[int, dict[str, Any]] | None = None
        self.requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()

    def record(self, method: str, path: str, body: Any = None) -> None:
        with self.lock:
            self.requests.append({"method": method, "path": path, "body": body})

    def find_requests(self, method: str, path: str) -> list[dict[str, Any]]:
        with self.lock:
            return [
                item
                for item in self.requests
                if item["method"] == method and item["path"] == path
            ]


def _safe_join(base: Path, relative: str) -> Path | None:
    if not relative or relative.startswith("/") or "\\" in relative or "\x00" in relative:
        return None
    parts = relative.split("/")
    if any(part in ("", ".", "..") for part in parts):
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


class _Handler(BaseHTTPRequestHandler):
    server_version = "TapJuryStub/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    @property
    def state(self) -> StubState:
        return self.server.state  # type: ignore[attr-defined]

    @property
    def web_dir(self) -> Path:
        return self.server.web_dir  # type: ignore[attr-defined]

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _send_file(self, path: Path) -> None:
        try:
            data = path.read_bytes()
        except OSError:
            self._send_json(404, {"error": "not found", "code": "not_found"})
            return
        content_type = CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
        self._send(200, data, content_type)

    def _read_json_body(self) -> Any:
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            length = 0
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        state = self.state
        state.record("GET", path)
        if path == "/api/health":
            self._send_json(state.health_status, state.health_body)
            return
        if path == "/api/apps/capabilities":
            self._send_json(state.capabilities_status, state.capabilities_body)
            return
        if path == "/api/runs":
            self._send_json(200, {"runs": state.runs})
            return
        if path.startswith("/api/runs/"):
            rest = path[len("/api/runs/") :]
            parts = rest.split("/")
            run_id = parts[0]
            if len(parts) == 2 and parts[1] == "report":
                if run_id in state.report_overrides:
                    status, body = state.report_overrides[run_id]
                    self._send_json(status, body)
                    return
                report = state.reports.get(run_id)
                if report is None:
                    self._send_json(404, {"error": "报告尚未生成", "code": "report_missing"})
                    return
                self._send_json(200, report)
                return
            if len(parts) == 2 and parts[1] == "retests":
                if state.retests_error is not None:
                    status, body = state.retests_error
                    self._send_json(status, body)
                    return
                if run_id in state.run_dirs and run_id not in state.run_infos and run_id not in state.reports:
                    self._send_json(404, {"error": "未知运行", "code": "not_found"})
                    return
                self._send_json(200, {"retests": state.retests.get(run_id, [])})
                return
            if len(parts) == 1:
                if run_id in state.run_info_overrides:
                    status, body = state.run_info_overrides[run_id]
                    self._send_json(status, body)
                    return
                info = state.run_infos.get(run_id)
                if info is None:
                    self._send_json(404, {"error": "未知运行", "code": "not_found"})
                    return
                self._send_json(200, info)
                return
        if path.startswith("/runs/"):
            rest = path[len("/runs/") :]
            parts = rest.split("/", 1)
            if len(parts) == 2:
                run_id, rel = parts
                base = state.run_dirs.get(run_id)
                if base is not None:
                    if rel.startswith("browser/") or rel == "browser":
                        self._send_json(403, {"error": "禁止访问浏览器 profile", "code": "forbidden"})
                        return
                    override = state.run_file_overrides.get((run_id, rel))
                    if override is not None:
                        self._send(200, override, CONTENT_TYPES.get(Path(rel).suffix.lower(), "application/octet-stream"))
                        return
                    target = _safe_join(base, rel)
                    if target is not None and target.is_file():
                        self._send_file(target)
                        return
            self._send_json(404, {"error": "not found", "code": "not_found"})
            return
        if path.startswith("/report/"):
            name = path[len("/report/") :]
            if name in ("report.css", "report.js"):
                target = _safe_join(self.web_dir / "report", name)
                if target is not None and target.is_file():
                    self._send_file(target)
                    return
            target = self.web_dir / "report" / "report.html"
            if target.is_file():
                self._send_file(target)
                return
        if path.startswith("/site/"):
            relative = path[len("/site/") :]
            if relative == "":
                relative = "index.html"
            if relative == "model-settings.js":
                if state.model_settings_js is None:
                    self._send_json(404, {"error": "not found", "code": "not_found"})
                    return
                self._send(200, state.model_settings_js.encode("utf-8"), "application/javascript; charset=utf-8")
                return
            if relative == "model-settings.css":
                if state.model_settings_css is None:
                    self._send_json(404, {"error": "not found", "code": "not_found"})
                    return
                self._send(200, state.model_settings_css.encode("utf-8"), "text/css; charset=utf-8")
                return
            target = _safe_join(self.web_dir / "site", relative)
            if target is not None and target.is_file():
                self._send_file(target)
                return
            self._send_json(404, {"error": "not found", "code": "not_found"})
            return
        if path.startswith("/assets/"):
            relative = path[len("/assets/") :]
            target = _safe_join(self.web_dir / "assets", relative)
            if target is not None and target.is_file():
                self._send_file(target)
                return
            self._send_json(404, {"error": "not found", "code": "not_found"})
            return
        if path == "/" or path == "/index.html":
            target = self.web_dir / "site" / "index.html"
            if target.is_file():
                self._send_file(target)
                return
        if path.startswith("/live/"):
            run_id = path[len("/live/") :]
            replay = "1" if "replay=1" in parsed.query else ""
            html = (
                "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
                "<link rel='icon' href='/assets/brand/favicon.svg' type='image/svg+xml'>"
                "<title>Live stub · TapJury</title></head><body>"
                "<p id='live-stub'>实况桩页面 run_id=" + run_id + (replay and " · 回放" or "") + "</p>"
                "</body></html>"
            )
            self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            return
        self._send_json(404, {"error": "not found", "code": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        state = self.state
        body = self._read_json_body()
        state.record("POST", path, body)
        if path == "/api/analyze":
            if state.analyze_error is not None:
                status, payload = state.analyze_error
                self._send_json(status, payload)
                return
            result = state.analyze_result if state.analyze_result is not None else default_analyze_result
            payload = result(body if isinstance(body, dict) else {}) if callable(result) else copy.deepcopy(result)
            self._send_json(200, payload)
            return
        if path == "/api/runs":
            if state.runs_post_error is not None:
                status, payload = state.runs_post_error
                self._send_json(status, payload)
                return
            default = {
                "run_id": "r-new-1",
                "status": "queued",
                "live_url": "/live/r-new-1",
                "report_url": "/report/r-new-1",
            }
            result = state.runs_post_result if state.runs_post_result is not None else default
            payload = result(body if isinstance(body, dict) else {}) if callable(result) else copy.deepcopy(result)
            self._send_json(202, payload)
            return
        if path.startswith("/api/runs/"):
            rest = path[len("/api/runs/") :]
            parts = rest.split("/")
            run_id = parts[0]
            if len(parts) == 2 and parts[1] == "handle":
                if state.handle_error is not None:
                    status, payload = state.handle_error
                    self._send_json(status, payload)
                    return
                issue_id = body.get("issue_id") if isinstance(body, dict) else None
                handled = bool(body.get("handled")) if isinstance(body, dict) else False
                report = state.reports.get(run_id)
                if report is not None:
                    for item in report.get("issues") or []:
                        if isinstance(item, dict) and item.get("id") == issue_id:
                            item["handled"] = handled
                    for item in report.get("ux_findings") or []:
                        if isinstance(item, dict) and item.get("id") == issue_id:
                            item["handled"] = handled
                self._send_json(200, {"ok": True, "issue_id": issue_id, "handled": handled})
                return
            if len(parts) == 2 and parts[1] == "retest":
                if state.retest_error is not None:
                    status, payload = state.retest_error
                    self._send_json(status, payload)
                    return
                default = {
                    "run_id": "r-retest-1",
                    "original_run_id": run_id,
                    "live_url": "/live/r-retest-1",
                    "report_url": "/report/r-retest-1",
                }
                result = state.retest_result if state.retest_result is not None else default
                payload = (
                    result(run_id, body if isinstance(body, dict) else {})
                    if callable(result)
                    else copy.deepcopy(result)
                )
                self._send_json(202, payload)
                return
            if len(parts) == 2 and parts[1] == "stop":
                self._send_json(200, {"ok": True, "case_id": body.get("case_id") if isinstance(body, dict) else None})
                return
        self._send_json(404, {"error": "not found", "code": "not_found"})


class StubServer:
    """Small local HTTP stub serving web/ static files + fake contract APIs."""

    def __init__(self, state: StubState | None = None) -> None:
        self.state = state or StubState()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.base_url = ""

    def start(self) -> "StubServer":
        class _StubHTTPServer(ThreadingHTTPServer):
            daemon_threads = True
            request_queue_size = 128
            allow_reuse_address = True

        httpd = _StubHTTPServer(("127.0.0.1", 0), _Handler)
        httpd.state = self.state  # type: ignore[attr-defined]
        httpd.web_dir = WEB_DIR  # type: ignore[attr-defined]
        self._httpd = httpd
        host, port = httpd.server_address[:2]
        self.base_url = f"http://{host}:{port}"
        self._thread = threading.Thread(target=httpd.serve_forever, name="tapjury-web-stub", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def url(self, path: str = "/") -> str:
        return self.base_url + path

    def __enter__(self) -> "StubServer":
        return self.start()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()


# ---------------------------------------------------------------------------
# Fixed sample replay helpers
# ---------------------------------------------------------------------------

SAMPLE_REPLAY_DIR = REPO_ROOT / "samples" / "replay-demo"


def register_replay_sample(state: StubState, replay_dir: Path | None = None) -> str:
    """Register the fixed read-only samples/replay-demo snapshot as source=replay."""
    source = replay_dir or SAMPLE_REPLAY_DIR
    meta = json.loads((source / "run.json").read_text(encoding="utf-8"))
    run_id = str(meta["run_id"])
    state.run_dirs[run_id] = source
    state.runs.append(
        {
            "run_id": run_id,
            "status": "completed",
            "started_at": meta.get("started_at"),
            "finished_at": meta.get("finished_at"),
            "product": meta.get("product"),
            "must_total": len(meta.get("cases_planned") or []),
            "counts": None,
            "retest_of": None,
            "has_live": True,
            "has_report": True,
            "source": "replay",
        }
    )
    return run_id


MODEL_SETTINGS_STUB_JS = """
(function () {
  window.__modelStub = {
    ready: true,
    config: { deepseek: { model: "deepseek-chat", api_key: "test-key" } },
    opens: [],
  };
  window.TapJuryModelSettings = {
    isReady: function () { return Boolean(window.__modelStub.ready); },
    open: function (options) { window.__modelStub.opens.push(options || null); },
    getModelConfig: function () { return window.__modelStub.config; },
  };
})();
"""


def moves_replay_events_jsonl() -> bytes:
    """Deterministic stub sample events WITH real `moves` paths for T-037 tests.

    Structure mirrors the T-058 order ``action(moves) → buffered frames →
    observation``: step-0 frames first, then per case an action with `moves`
    [[x,y,t_ms], ...] around 0.4 s, its buffered activity frames, and its
    observation at ~0.9 s, followed by a final observation at ~1.4 s.
    High-resolution `ts_ms` keeps real millisecond timing; media paths reference
    the regenerated fixed samples/replay-demo snapshot (run_id
    ``r-20261222T123852Z-b13f``), which also carries real `moves` in its own
    events.jsonl.
    """
    base = 1_700_000_000_000
    target = {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "B", "platform": "web"}
    specs = [
        {
            "case_id": "N-01",
            "user_id": "U1",
            "user_name": "新手",
            "moves": [[100, 150, 0], [500, 150, 100], [886, 300, 200]],
            "hit": {"x": 886.0, "y": 300.0},
            "frames": ["evidence/N-01/step-0000.png", "evidence/N-01/step-0004.png", "evidence/N-01/step-0006.png"],
            "frame_paths": ["live/frames/N-01/f-000004.jpg", "live/frames/N-01/f-000005.jpg"],
            "delta": 0,
        },
        {
            "case_id": "N-02",
            "user_id": "U2",
            "user_name": "高频用户",
            "moves": [[200, 200, 0], [486, 567, 200]],
            "hit": {"x": 486.0, "y": 567.0},
            "frames": ["evidence/N-02/step-0000.png", "evidence/N-02/step-0003.png", "evidence/N-02/step-0006.png"],
            "frame_paths": ["live/frames/N-02/f-000002.jpg", "live/frames/N-02/f-000003.jpg"],
            "delta": 2,
        },
        {
            "case_id": "N-03",
            "user_id": "U3",
            "user_name": "回访者",
            "moves": [[150, 300, 0], [300, 400, 100], [486, 567, 200]],
            "hit": {"x": 486.0, "y": 567.0},
            "frames": ["evidence/N-03/step-0000.png", "evidence/N-03/step-0007.png", "evidence/N-03/step-0009.png"],
            "frame_paths": ["live/frames/N-03/f-000009.jpg", "live/frames/N-03/f-000010.jpg"],
            "delta": 4,
        },
    ]
    events: list[dict[str, Any]] = []
    seq = 1

    def emit(case_id: str | None, event_type: str, ts_ms: int, data: dict[str, Any]) -> None:
        nonlocal seq
        events.append(
            {
                "schema_version": 1,
                "seq": seq,
                "ts_ms": ts_ms,
                "ts": "2026-12-22T00:00:00Z",
                "run_id": "r-20261222T123852Z-b13f",
                "case_id": case_id,
                "type": event_type,
                "data": data,
            }
        )
        seq += 1

    emit(
        None,
        "run_started",
        base,
        {
            "target": target,
            "users": [{"user_id": s["user_id"], "name": s["user_name"], "color_index": i} for i, s in enumerate(specs)],
            "cases": [{"case_id": s["case_id"], "user_id": s["user_id"], "user_name": s["user_name"], "title": s["case_id"], "priority": "P0", "scope": "must", "goal": ""} for s in specs],
            "must_total": 3,
            "explore_total": 0,
        },
    )
    for spec in specs:
        delta = spec["delta"]
        emit(
            spec["case_id"],
            "observation",
            base + delta,
            {
                "step": 0,
                "app_state": "open",
                "url": "http://127.0.0.1:8765/",
                "title": "本地笔记",
                "screenshot": spec["frames"][0],
                "viewport": {"width": 1280, "height": 800},
                "text": "初始画面",
            },
        )
        emit(
            spec["case_id"],
            "action",
            base + 400 + delta,
            {
                "step": 1,
                "type": "click",
                "ok": True,
                "error": None,
                "description": "点击「保存」",
                "target": {"id": "e6", "role": "button", "name": "保存"},
                "hit": spec["hit"],
                "focus": None,
                "element_box": {"x": 455.0, "y": 547.0, "width": 62.0, "height": 40.0},
                "moves": spec["moves"],
            },
        )
        # New order: buffered activity frames emitted after the action and before
        # the step observation they were captured during.
        emit(
            spec["case_id"],
            "frame",
            base + 460 + delta,
            {"path": spec["frame_paths"][0], "ts_ms": base + 450 + delta, "step": 1},
        )
        emit(
            spec["case_id"],
            "frame",
            base + 560 + delta,
            {"path": spec["frame_paths"][1], "ts_ms": base + 550 + delta, "step": 1},
        )
        emit(
            spec["case_id"],
            "observation",
            base + 900 + delta,
            {
                "step": 1,
                "app_state": "open",
                "url": "http://127.0.0.1:8765/",
                "title": "本地笔记",
                "screenshot": spec["frames"][1],
                "viewport": {"width": 1280, "height": 800},
                "text": "周六在北门集合 已保存",
            },
        )
        emit(
            spec["case_id"],
            "observation",
            base + 1400 + delta,
            {
                "step": 2,
                "app_state": "open",
                "url": "http://127.0.0.1:8765/",
                "title": "本地笔记",
                "screenshot": spec["frames"][2],
                "viewport": {"width": 1280, "height": 800},
                "text": "重开后的画面",
            },
        )
    events.sort(key=lambda item: (item["ts_ms"], item["seq"]))
    for index, event in enumerate(events, start=1):
        event["seq"] = index
    return ("\n".join(json.dumps(item, ensure_ascii=False) for item in events) + "\n").encode("utf-8")


def ordered_replay_events_jsonl() -> bytes:
    """Stub sample events exercising R9 ordering with T-058 ``action → frames → observation``.

    Media paths point at real files in samples/replay-demo (run_id
    ``r-20261222T123852Z-b13f``):
    - N-01: fill step 1 (moves 300..540 ms, observation at 700 ms) then click
      save step 2 (moves 900..1100 ms, observation at 1250 ms); frames are
      emitted between each action and its observation.
    - N-02: step-1 fill observation is delayed to 1500 ms while step-2 click
      starts at 800 ms (hit 1000 ms, observation 1150 ms), so the stale
      pending step-1 result must be dropped.
    - N-03: click switch (moves 300..540 ms, observation at 650 ms) plus a
      final no-moves done step at 1900 ms to keep the timeline long enough for
      expired-feedback checks.
    """
    base = 1_700_000_000_000
    target = {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "B", "platform": "web"}
    users = [
        {"user_id": "U1", "name": "新手", "color_index": 0},
        {"user_id": "U2", "name": "高频用户", "color_index": 1},
        {"user_id": "U3", "name": "回访者", "color_index": 2},
    ]
    events: list[dict[str, Any]] = []
    seq = 1

    def emit(case_id: str | None, event_type: str, ts_ms: int, data: dict[str, Any]) -> None:
        nonlocal seq
        events.append(
            {
                "schema_version": 1,
                "seq": seq,
                "ts_ms": ts_ms,
                "ts": "2026-12-22T00:00:00Z",
                "run_id": "r-20261222T123852Z-b13f",
                "case_id": case_id,
                "type": event_type,
                "data": data,
            }
        )
        seq += 1

    def observation(case_id: str, ts_ms: int, step: int, screenshot: str, text: str) -> None:
        emit(
            case_id,
            "observation",
            ts_ms,
            {
                "step": step,
                "app_state": "open",
                "url": "http://127.0.0.1:8765/",
                "title": "本地笔记",
                "screenshot": screenshot,
                "viewport": {"width": 1280, "height": 800},
                "text": text,
            },
        )

    def action(
        case_id: str,
        ts_ms: int,
        step: int,
        kind: str,
        description: str,
        moves: list[list[float]],
        *,
        hit: dict[str, float] | None = None,
        focus: dict[str, float] | None = None,
        box: dict[str, float] | None = None,
    ) -> None:
        emit(
            case_id,
            "action",
            ts_ms,
            {
                "step": step,
                "type": kind,
                "ok": True,
                "error": None,
                "description": description,
                "target": {"id": "e" + str(step), "role": "textbox" if kind == "fill" else "button", "name": description},
                "hit": hit,
                "focus": focus,
                "element_box": box,
                "moves": moves,
            },
        )

    def frames(case_id: str, pairs: list[tuple[str, int, int]]) -> None:
        # pairs: (path, event_ts_ms, captured_ts_ms), emitted in sequence after the action.
        for path, event_ts, captured_ts in pairs:
            emit(
                case_id,
                "frame",
                event_ts,
                {"path": path, "ts_ms": captured_ts, "step": None},
            )

    emit(
        None,
        "run_started",
        base - 1000,
        {
            "target": target,
            "users": users,
            "cases": [
                {"case_id": "N-01", "user_id": "U1", "user_name": "新手", "title": "创建中文笔记", "priority": "P0", "scope": "must", "goal": ""},
                {"case_id": "N-02", "user_id": "U2", "user_name": "高频用户", "title": "连改两处", "priority": "P0", "scope": "must", "goal": ""},
                {"case_id": "N-03", "user_id": "U3", "user_name": "回访者", "title": "切换笔记", "priority": "P0", "scope": "must", "goal": ""},
            ],
            "must_total": 3,
            "explore_total": 0,
        },
    )

    # N-01: fill then click save, each action(moves) → frames → observation.
    observation("N-01", base, 0, "evidence/N-01/step-0000.png", "初始画面")
    action(
        "N-01",
        base + 300,
        1,
        "fill",
        "在「标题」输入：出门清单",
        [[200, 300, 0], [500, 220, 120], [800, 146, 240]],
        focus={"x": 800.0, "y": 146.0},
        box={"x": 455.0, "y": 126.5, "width": 690.0, "height": 39.0},
    )
    frames(
        "N-01",
        [
            ("live/frames/N-01/f-000004.jpg", base + 380, base + 360),
            ("live/frames/N-01/f-000005.jpg", base + 480, base + 460),
        ],
    )
    observation("N-01", base + 700, 1, "evidence/N-01/step-0002.png", "出门清单 已输入")
    action(
        "N-01",
        base + 900,
        2,
        "click",
        "点击「保存」",
        [[800, 369.5625, 0], [650, 460, 100], [486, 569.375, 200]],
        hit={"x": 486.0, "y": 569.375},
        box={"x": 455.0, "y": 549.125, "width": 62.0, "height": 40.5},
    )
    frames(
        "N-01",
        [
            ("live/frames/N-01/f-000007.jpg", base + 980, base + 960),
            ("live/frames/N-01/f-000008.jpg", base + 1060, base + 1040),
        ],
    )
    observation("N-01", base + 1250, 2, "evidence/N-01/step-0004.png", "出门清单 已保存")

    # N-02: step-1 observation is stashed/delayed; step 2 starts before it and
    # must discard that stale pending result.
    observation("N-02", base, 0, "evidence/N-02/step-0000.png", "初始画面")
    action(
        "N-02",
        base + 300,
        1,
        "fill",
        "在「正文」输入：迟到的结果",
        [[200, 300, 0], [500, 330, 120], [800, 369.5625, 240]],
        focus={"x": 800.0, "y": 369.5625},
        box={"x": 455.0, "y": 206.0, "width": 690.0, "height": 327.125},
    )
    frames("N-02", [("live/frames/N-02/f-000001.jpg", base + 380, base + 360)])
    action(
        "N-02",
        base + 800,
        2,
        "click",
        "点击「保存」",
        [[800, 400, 0], [650, 480, 100], [486, 569.375, 200]],
        hit={"x": 486.0, "y": 569.375},
        box={"x": 455.0, "y": 549.125, "width": 62.0, "height": 40.5},
    )
    frames("N-02", [("live/frames/N-02/f-000003.jpg", base + 880, base + 860)])
    observation("N-02", base + 1150, 2, "evidence/N-02/step-0006.png", "第 2 步 已保存")
    observation("N-02", base + 1500, 1, "evidence/N-02/step-0003.png", "迟到的第 1 步结果")

    # N-03: click switch (new order) then a no-moves done step.
    observation("N-03", base, 0, "evidence/N-03/step-0000.png", "初始画面")
    action(
        "N-03",
        base + 300,
        1,
        "click",
        "点击「读书会 周六在东门集合」",
        [[600, 300, 0], [430, 270, 120], [264, 258.75, 240]],
        hit={"x": 264.0, "y": 258.75},
        box={"x": 131.0, "y": 226.0, "width": 266.0, "height": 65.5},
    )
    frames("N-03", [("live/frames/N-03/f-000001.jpg", base + 380, base + 360)])
    observation("N-03", base + 650, 1, "evidence/N-03/step-0005.png", "切换后第 1 步")
    action("N-03", base + 1880, 2, "done", "完成", [])
    observation("N-03", base + 1900, 2, "evidence/N-03/step-0010.png", "第 2 步 完成")

    events.sort(key=lambda item: (item["ts_ms"], item["seq"]))
    for index, event in enumerate(events, start=1):
        event["seq"] = index
    return ("\n".join(json.dumps(item, ensure_ascii=False) for item in events) + "\n").encode("utf-8")
