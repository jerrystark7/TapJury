"""Unit tests for operator/judge prompt information isolation.

非实机证据 / NOT real-device evidence: prompts are rendered with synthetic
plan data and fake observations; no real product or model is involved.
"""
from __future__ import annotations

import json
from pathlib import Path

from fakes import (
    SECRET_ACCEPTANCE_BLOCKED,
    SECRET_ACCEPTANCE_FAIL,
    SECRET_ACCEPTANCE_PASS,
    SECRET_CASE_TITLE,
    SECRET_CHECKPOINT_WHEN,
    SECRET_FEATURE,
    SECRET_GOAL,
    SECRET_PERSONA,
    SECRET_PRECONDITIONS,
    SECRET_PRODUCT_NAME,
    SECRET_TARGET_NOTES,
    SECRET_USER_NAME,
    SECRET_VERSION,
    case_dict,
    plan_dict,
)
from tapjury.core.prompts import (
    build_judge_request,
    build_operator_request,
    render_judge_user_content,
    render_operator_user_content,
)
from tapjury.shared.executor import Element, Observation
from tapjury.shared.models import Plan


def make_plan(tmp_path: Path) -> Plan:
    data = plan_dict()
    data["cases"] = [
        case_dict(
            checkpoints=[
                {"id": "SECRET_CP_ID", "when": SECRET_CHECKPOINT_WHEN},
            ]
        )
    ]
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return Plan.load(path)


def sample_observation(step: int = 0, text: str = "读书会 周六在北门集合 已保存") -> Observation:
    return Observation(
        step=step,
        url="http://127.0.0.1:8765/",
        title="笔记页面",
        app_state="open",
        text=text,
        elements=[
            Element(id="e1", role="textbox", name="笔记正文", value="周六在北门集合"),
            Element(id="e2", role="button", name="保存"),
        ],
        screenshot=f"evidence/N-01/step-{step:04d}.png",
    )


def sample_trace() -> list[dict]:
    return [
        {
            "ts": "2026-12-22T00:00:00Z",
            "case_id": "N-01",
            "kind": "observation",
            "step": 0,
            "url": "http://127.0.0.1:8765/",
            "title": "本地笔记",
            "app_state": "open",
            "text": "读书会 周六在东门集合",
            "elements": [{"id": "e1", "role": "textbox", "name": "笔记正文", "value": ""}],
            "screenshot": "evidence/N-01/step-0000.png",
        },
        {
            "ts": "2026-12-22T00:00:01Z",
            "case_id": "N-01",
            "kind": "decision",
            "step": 1,
            "attempt": 1,
            "thought": "把地点改成北门",
            "action": {"type": "fill", "target": "e1", "text": "周六在北门集合"},
        },
        {
            "ts": "2026-12-22T00:00:02Z",
            "case_id": "N-01",
            "kind": "action",
            "step": 1,
            "action": {"type": "fill", "target": "e1", "text": "周六在北门集合"},
            "ok": True,
            "error": None,
        },
        {
            "ts": "2026-12-22T00:00:03Z",
            "case_id": "N-01",
            "kind": "observation",
            "step": 1,
            "url": "http://127.0.0.1:8765/",
            "title": "本地笔记",
            "app_state": "open",
            "text": "周六在北门集合 已保存",
            "elements": [],
            "screenshot": "evidence/N-01/step-0001.png",
        },
        {
            "ts": "2026-12-22T00:00:04Z",
            "case_id": "N-01",
            "kind": "event",
            "step": 1,
            "event": "operator_done",
            "detail": "已更新并看到保存反馈",
        },
    ]


def test_operator_prompt_excludes_acceptance_evidence_version_and_defect_hints(
    tmp_path: Path,
) -> None:
    plan = make_plan(tmp_path)
    case = plan.case("N-01")
    user = plan.user("U1")
    history = [
        {
            "step": 1,
            "thought": "先看看界面",
            "action": {"type": "wait"},
            "ok": True,
            "error": None,
            "observation": "读书会 周六在东门集合",
        }
    ]
    system, messages = build_operator_request(
        case, user, sample_observation(), history, redact_literals=plan.safety.redact
    )
    assert len(messages) == 1 and messages[0]["role"] == "user"
    rendered = system + "\n" + messages[0]["content"]

    for forbidden in (
        SECRET_ACCEPTANCE_PASS,
        SECRET_ACCEPTANCE_FAIL,
        SECRET_ACCEPTANCE_BLOCKED,
        SECRET_CHECKPOINT_WHEN,
        "SECRET_CP_ID",
        SECRET_VERSION,
        SECRET_TARGET_NOTES,
        SECRET_PRODUCT_NAME,
        "本地笔记",  # target.name
        SECRET_CASE_TITLE,
        SECRET_FEATURE,
        "缺陷",
        "acceptance",
        "evidence_required",
        "pass_when",
        "fail_when",
        "blocked_when",
        "版本",
    ):
        assert forbidden not in rendered, f"operator prompt leaked {forbidden!r}"

    # Allowed information must be present.
    assert SECRET_USER_NAME in rendered
    assert SECRET_PERSONA in rendered
    assert SECRET_GOAL in rendered
    assert SECRET_PRECONDITIONS in rendered
    assert "读书会 周六在北门集合 已保存" in rendered
    assert "e1 | textbox | 笔记正文" in rendered
    assert "先看看界面" in rendered
    assert '{"type": "wait"}' in rendered


def test_judge_prompt_only_contains_criteria_checkpoints_trace_and_status(
    tmp_path: Path,
) -> None:
    plan = make_plan(tmp_path)
    case = plan.case("N-01")
    system, messages = build_judge_request(
        case,
        sample_trace(),
        finish_reason="done",
        operator_summary="已更新并看到保存反馈",
        redact_literals=plan.safety.redact,
    )
    assert len(messages) == 1 and messages[0]["role"] == "user"
    content = messages[0]["content"]
    rendered = system + "\n" + content

    for required in (
        SECRET_ACCEPTANCE_PASS,
        SECRET_ACCEPTANCE_FAIL,
        SECRET_ACCEPTANCE_BLOCKED,
        "SECRET_CP_ID",
        SECRET_CHECKPOINT_WHEN,
        "evidence/N-01/step-0000.png",
        "evidence/N-01/step-0001.png",
        "周六在东门集合",
        "周六在北门集合 已保存",
        "fill",
        "finish_reason: done",
        "已更新并看到保存反馈",
    ):
        assert required in rendered, f"judge prompt missing {required!r}"

    for forbidden in (
        SECRET_USER_NAME,
        SECRET_PERSONA,
        SECRET_GOAL,
        SECRET_PRECONDITIONS,
        SECRET_PRODUCT_NAME,
        SECRET_VERSION,
        SECRET_TARGET_NOTES,
        SECRET_CASE_TITLE,
        SECRET_FEATURE,
        "新手",
        "谨慎",
        "把明天的出门清单",  # not present anyway; goal marker covered above
    ):
        assert forbidden not in rendered, f"judge prompt leaked {forbidden!r}"


def test_prompt_redaction_applies_to_observation_history_and_trace(tmp_path: Path) -> None:
    plan = make_plan(tmp_path)
    plan.safety.redact = ["LITERAL_SECRET"]
    case = plan.case("N-01")
    user = plan.user("U1")
    dirty_obs = sample_observation(
        text="联系 alice@example.com 路径 /Users/alice/secret 密钥 sk-abcdefghijklmnop1234 LITERAL_SECRET"
    )
    history = [
        {
            "step": 1,
            "thought": "我看到了 alice@example.com",
            "action": {"type": "fill", "target": "e1", "text": "Bearer abcdef123456 LITERAL_SECRET"},
            "ok": False,
            "error": "失败 /Users/alice/dir LITERAL_SECRET",
            "observation": "x@y.com",
        }
    ]
    system, messages = build_operator_request(
        case, user, dirty_obs, history, redact_literals=plan.safety.redact
    )
    rendered = system + "\n" + messages[0]["content"]
    for secret in (
        "alice@example.com",
        "/Users/alice",
        "sk-abcdefghijklmnop1234",
        "Bearer abcdef123456",
        "LITERAL_SECRET",
        "x@y.com",
    ):
        assert secret not in rendered
    assert "[redacted-email]" in rendered
    assert "~" in rendered
    assert "[redacted-secret]" in rendered
    assert "[redacted]" in rendered

    trace = sample_trace()
    trace[0]["text"] = "路径 /Users/alice/x 邮箱 bob@example.com LITERAL_SECRET"
    trace[1]["thought"] = "联系 bob@example.com LITERAL_SECRET"
    judge_content = render_judge_user_content(
        case,
        trace,
        finish_reason="done",
        operator_summary="bob@example.com /Users/alice LITERAL_SECRET",
        redact_literals=plan.safety.redact,
    )
    for secret in ("/Users/alice", "bob@example.com", "LITERAL_SECRET"):
        assert secret not in judge_content
