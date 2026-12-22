"""Unit tests for TJCore verdict validation/downgrade rules.

非实机证据 / NOT real-device evidence: verdict payloads are synthetic JSON
objects; no product, browser or model is involved.
"""
from __future__ import annotations

import json

import pytest

from fakes import case_dict, plan_dict
from tapjury.core.verdict import blocked_verdict, finalize_verdict, not_run_verdict
from tapjury.shared.models import Case, Plan

OBSERVED = {0, 1, 2}


def make_case(
    checkpoints: list[dict[str, str]] | None = None,
    *,
    case_id: str = "N-01",
) -> Case:
    if checkpoints is None:
        checkpoints = [
            {"id": "save_feedback", "when": "最后一次修改后出现保存反馈"},
            {"id": "reopen_view", "when": "重新打开后看到同一条笔记"},
        ]
    data = plan_dict(cases=[case_dict(case_id=case_id, checkpoints=checkpoints, markers=False)])
    plan = Plan.from_json(json.dumps(data, ensure_ascii=False))
    return plan.case(case_id)


def payload(verdict: str, **overrides) -> dict:
    base = {
        "verdict": verdict,
        "reason": "依据轨迹判断",
        "evidence": [
            {"checkpoint": "save_feedback", "step": 1, "summary": "看到“已保存”反馈"},
            {"checkpoint": "reopen_view", "step": 2, "summary": "重开后看到“最新内容”"},
        ],
        "missing": [],
        "issue": None,
        "ux_findings": [],
    }
    base.update(overrides)
    return base


def finalize(case: Case, data: dict, **kwargs) -> dict:
    kwargs.setdefault("operator_finished_by", "done")
    kwargs.setdefault("operator_summary", "完成")
    return finalize_verdict(case, data, OBSERVED, **kwargs)


def test_valid_pass_keeps_legal_evidence_and_ignores_issue() -> None:
    case = make_case()
    data = payload(
        "PASS",
        evidence=[
            {"checkpoint": "save_feedback", "step": 1, "summary": "看到“已保存”反馈"},
            {"checkpoint": "reopen_view", "step": 2, "summary": "重开后看到“最新内容”"},
            {"checkpoint": "reopen_view", "step": 1, "summary": "看到“最新内容”重复检查点也合法"},
            {"checkpoint": "unknown_cp", "step": 1, "summary": "不该出现"},
            {"checkpoint": "save_feedback", "step": 99, "summary": "不存在的步"},
        ],
        issue={"category": "data_loss", "signature": "x"},
        ux_findings=[{"title": "多点了两次", "detail": "找入口耗时", "step": 2}],
    )
    verdict = finalize(case, data)
    assert verdict["result"] == "PASS"
    assert verdict["issue"] is None
    assert verdict["missing"] == []
    assert [e["checkpoint"] for e in verdict["evidence"]] == [
        "save_feedback",
        "reopen_view",
        "reopen_view",
    ]
    assert all(e["step"] in OBSERVED for e in verdict["evidence"])
    assert verdict["ux_findings"] == [
        {"title": "多点了两次", "detail": "找入口耗时", "step": 2}
    ]
    assert verdict["operator"] == {"finished_by": "done", "summary": "完成"}
    assert verdict["case_id"] == "N-01" and verdict["user_id"] == "U1"


@pytest.mark.parametrize(
    ("bad_evidence", "needle"),
    [
        (
            [{"checkpoint": "save_feedback", "step": 1, "summary": "看到“已保存”反馈"}],
            "reopen_view",
        ),
        (
            [
                {"checkpoint": "save_feedback", "step": 1, "summary": "看到“已保存”反馈"},
                {"checkpoint": "reopen_view", "step": 99, "summary": "重开后看到“最新内容”"},
            ],
            "step 99",
        ),
        (
            [
                {"checkpoint": "save_feedback", "step": 1, "summary": "看到“已保存”反馈"},
                {"checkpoint": "reopen_view", "step": "2", "summary": "重开后看到“最新内容”"},
            ],
            "step '2'",
        ),
        (
            [
                {"checkpoint": "save_feedback", "step": 1, "summary": "看到“已保存”反馈"},
                {"checkpoint": "reopen_view", "step": True, "summary": "重开后看到“最新内容”"},
            ],
            "step True",
        ),
        (
            [
                {"checkpoint": "save_feedback", "step": 1, "summary": "看到“已保存”反馈"},
                {"checkpoint": "reopen_view", "step": 2, "summary": "   "},
            ],
            "summary 为空",
        ),
    ],
)
def test_pass_downgrades_when_checkpoint_evidence_is_missing_or_illegal(
    bad_evidence: list[dict], needle: str
) -> None:
    case = make_case()
    verdict = finalize(case, payload("PASS", evidence=bad_evidence))
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["missing"], "BLOCKED must carry non-empty missing"
    joined = "\n".join(verdict["missing"])
    assert needle in joined
    assert "降级为 BLOCKED" in verdict["reason"]


def test_fail_requires_all_checkpoint_evidence_too() -> None:
    case = make_case()
    data = payload(
        "FAIL",
        evidence=[
            {"checkpoint": "save_feedback", "step": 1, "summary": "看到“已保存”反馈"},
        ],
        issue={
            "category": "data_loss",
            "signature": "saved-feedback-but-reopen-shows-previous-content",
        },
    )
    verdict = finalize(case, data)
    assert verdict["result"] == "BLOCKED"
    assert any("reopen_view" in item for item in verdict["missing"])
    assert verdict["issue"] is None


def test_valid_fail_maps_priority_and_fills_issue_from_case_and_acceptance() -> None:
    case = make_case()
    data = payload(
        "FAIL",
        reason="已提示保存，重开后显示旧内容",
        issue={
            "category": "data_loss",
            "signature": "saved-feedback-but-reopen-shows-previous-content",
        },
    )
    verdict = finalize(case, data)
    assert verdict["result"] == "FAIL"
    issue = verdict["issue"]
    assert issue is not None
    assert issue["category"] == "data_loss"
    assert issue["priority"] == "P0"
    assert issue["signature"] == "saved-feedback-but-reopen-shows-previous-content"
    assert issue["title"] == case.title
    assert issue["impact"] == "已提示保存，重开后显示旧内容"
    assert issue["expected"] == case.acceptance.pass_when
    assert issue["actual"] == "已提示保存，重开后显示旧内容"
    assert "再次进入同一条笔记" in issue["fix_goal"]
    assert all(
        isinstance(issue[key], str) and issue[key]
        for key in ("title", "impact", "expected", "actual", "fix_goal")
    )


def test_valid_fail_keeps_provided_issue_fields_and_priority_mapping() -> None:
    case = make_case()
    issue_in = {
        "category": "functional",
        "title": "自定义标题",
        "signature": "custom-signature",
        "impact": "自定义影响",
        "expected": "自定义预期",
        "actual": "自定义实际",
        "fix_goal": "自定义修复目标",
    }
    verdict = finalize(case, payload("FAIL", issue=issue_in))
    assert verdict["result"] == "FAIL"
    assert verdict["issue"] == {
        "category": "functional",
        "priority": "P1",
        "title": "自定义标题",
        "signature": "custom-signature",
        "impact": "自定义影响",
        "expected": "自定义预期",
        "actual": "自定义实际",
        "fix_goal": "自定义修复目标",
    }
    ux_issue = finalize(
        case,
        payload("FAIL", issue={"category": "ux", "signature": "slow-entry"}),
    )
    assert ux_issue["issue"]["priority"] == "P2"


@pytest.mark.parametrize(
    "bad_issue",
    [
        None,
        {},
        {"category": "functional"},
        {"signature": "only-signature"},
        {"category": "functional", "signature": ""},
        {"category": "functional", "signature": "   "},
        {"category": "other", "signature": "sig"},
        "not-an-object",
    ],
)
def test_fail_with_incomplete_issue_downgrades_to_blocked(bad_issue) -> None:
    case = make_case()
    verdict = finalize(case, payload("FAIL", issue=bad_issue))
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert "判定输出不完整：issue" in verdict["missing"]


def test_blocked_always_has_non_empty_missing_and_drops_issue() -> None:
    case = make_case()
    data = payload(
        "BLOCKED",
        reason="重开画面不足",
        missing=[],
        evidence=[{"checkpoint": "save_feedback", "step": 1, "summary": "看到“已保存”反馈"}],
        issue={"category": "data_loss", "signature": "should-be-ignored"},
        ux_findings=[{"title": "提示不明显", "detail": "花费更多时间", "step": 1}],
    )
    verdict = finalize(case, data)
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["missing"]
    assert "重开画面不足" in verdict["missing"]
    assert verdict["ux_findings"] == [
        {"title": "提示不明显", "detail": "花费更多时间", "step": 1}
    ]

    explicit = finalize(case, payload("BLOCKED", reason="", missing=["缺重开画面"]))
    assert explicit["missing"] == ["缺重开画面"]


@pytest.mark.parametrize("bad_verdict", ["NOT_RUN", "PASS?"])
def test_unknown_verdict_is_downgraded_and_never_not_run(bad_verdict: str) -> None:
    case = make_case()
    verdict = finalize(case, payload(bad_verdict))
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert any("verdict" in item for item in verdict["missing"])


def test_evidence_cannot_cite_a_step_without_observation_event() -> None:
    case = make_case()
    # step 3 consumed a round with invalid operator output: no observation event.
    verdict = finalize_verdict(
        case,
        payload(
            "PASS",
            evidence=[
                {"checkpoint": "save_feedback", "step": 1, "summary": "看到“已保存”反馈"},
                {"checkpoint": "reopen_view", "step": 3, "summary": "重开后看到“最新内容”"},
            ],
        ),
        {0, 1, 2},
        operator_finished_by="done",
        operator_summary="完成",
    )
    assert verdict["result"] == "BLOCKED"
    assert verdict["evidence"] == [
        {"checkpoint": "save_feedback", "step": 1, "summary": "看到“已保存”反馈"}
    ]
    assert any("reopen_view" in item and "step 3" in item for item in verdict["missing"])


def test_ux_findings_never_change_verdict_and_bad_steps_become_none() -> None:
    case = make_case()
    ux = [
        {"title": "多一步", "detail": "需要返回列表", "step": 2},
        {"title": "坏步骤", "detail": "没有 step", "step": "2"},
    ]
    pass_verdict = finalize(case, payload("PASS", ux_findings=ux))
    assert pass_verdict["result"] == "PASS"
    assert pass_verdict["ux_findings"][0]["step"] == 2
    assert pass_verdict["ux_findings"][1]["step"] is None

    blocked = finalize(case, payload("BLOCKED", missing=["缺证据"], ux_findings=ux))
    assert blocked["result"] == "BLOCKED"
    assert len(blocked["ux_findings"]) == 2


def test_verdict_redaction_applies_to_all_text_fields() -> None:
    case = make_case()
    literals = ["SECRET_LITERAL"]
    data = payload(
        "FAIL",
        reason="联系 bob@example.com 路径 /Users/bob/x SECRET_LITERAL",
        evidence=[
            {
                "checkpoint": "save_feedback",
                "step": 1,
                "summary": "“邮箱” bob@example.com sk-abcdefghijklmnop1234",
            },
            {
                "checkpoint": "reopen_view",
                "step": 2,
                "summary": "“路径” /Users/bob/y SECRET_LITERAL",
            },
        ],
        missing=["缺少 bob@example.com"],
        issue={
            "category": "data_loss",
            "signature": "sig-SECRET_LITERAL",
            "title": "标题 bob@example.com",
            "impact": "影响 /Users/bob/z",
            "expected": "预期 SECRET_LITERAL",
            "actual": "实际 bob@example.com",
            "fix_goal": "目标 SECRET_LITERAL",
        },
        ux_findings=[{"title": "体验 bob@example.com", "detail": "细节 SECRET_LITERAL", "step": 1}],
    )
    verdict = finalize(
        case,
        data,
        operator_summary="总结 /Users/bob/z SECRET_LITERAL",
        redact_literals=literals,
    )
    dumped = json.dumps(verdict, ensure_ascii=False)
    for secret in ("bob@example.com", "/Users/bob", "sk-abcdefghijklmnop1234", "SECRET_LITERAL"):
        assert secret not in dumped
    assert verdict["case_id"] == "N-01"
    assert verdict["result"] == "FAIL"
    assert "[redacted]" in dumped


def test_blocked_and_not_run_helpers() -> None:
    case = make_case()
    blocked = blocked_verdict(
        case,
        reason="模型不可用：未配置 X",
        missing=[],
        operator_finished_by="llm_error",
        operator_summary="",
    )
    assert blocked["result"] == "BLOCKED"
    assert blocked["missing"] == ["模型不可用：未配置 X"]
    assert blocked["evidence"] == []
    assert blocked["issue"] is None
    assert blocked["operator"] == {"finished_by": "llm_error", "summary": ""}

    not_run = not_run_verdict(case)
    assert not_run["result"] == "NOT_RUN"
    assert not_run["reason"] == "停止时尚未开始"
    assert not_run["missing"] == []
    assert not_run["operator"]["finished_by"] == "stopped"
