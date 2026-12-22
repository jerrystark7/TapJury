"""Unit tests for T-021 F-01: FAIL guard for stopped/blocked cases.

非实机证据 / NOT real-device evidence: fake executor and scripted fake LLM only.
No Chrome, real product or real model endpoint is involved.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

import pytest

from fakes import (
    FakeExecutor,
    ScriptedLLM,
    case_dict,
    checkpoints_from_judge_content,
    judge_reply,
    operator_reply,
    plan_dict,
    write_plan,
)
from tapjury.core import LLMError, run_plan


def make_plan_dict(case_id: str = "N-03") -> dict:
    return plan_dict(
        cases=[
            case_dict(
                case_id,
                user_id="U1",
                markers=False,
                checkpoints=[
                    {"id": "save_feedback", "when": "最后一次修改后出现保存反馈"},
                    {"id": "reopen_view", "when": "重新打开后看到同一条笔记"},
                ],
            )
        ],
        users=[{"user_id": "U1", "name": "小样", "persona": "谨慎的用户"}],
        markers=False,
    )


def valid_fail_reply(info, *, step: int = 0, reason: str = "首判确认失败") -> str:
    checkpoints = checkpoints_from_judge_content(info.content)
    return judge_reply(
        "FAIL",
        reason,
        evidence=[
            {"checkpoint": cp, "step": step, "summary": f"第 {step} 步证据 “笔记正文” {cp}"}
            for cp in checkpoints
        ],
        issue={
            "category": "functional",
            "signature": "stopped-before-failure-observed",
            "title": "首判失败标题",
        },
    )


def valid_pass_reply(info, *, step: int = 0, reason: str = "复核未确认失败") -> str:
    checkpoints = checkpoints_from_judge_content(info.content)
    return judge_reply(
        "PASS",
        reason,
        evidence=[
            {"checkpoint": cp, "step": step, "summary": f"第 {step} 步证据 “笔记正文” {cp}"}
            for cp in checkpoints
        ],
    )


def run_stopped(tmp_path: Path, llm: ScriptedLLM, run_id: str):
    stop_event = threading.Event()

    def observe_hook(session, step: int) -> None:
        if step == 0:
            stop_event.set()

    return run_plan(
        write_plan(tmp_path, make_plan_dict(), name=f"{run_id}-plan.json"),
        tmp_path / "runs",
        run_id=run_id,
        executor=FakeExecutor(observe_hook=observe_hook),
        llm=llm,
        stop_event=stop_event,
    )


def run_blocked(tmp_path: Path, llm: ScriptedLLM, run_id: str):
    return run_plan(
        write_plan(tmp_path, make_plan_dict(), name=f"{run_id}-plan.json"),
        tmp_path / "runs",
        run_id=run_id,
        executor=FakeExecutor(),
        llm=llm,
    )


def test_stopped_fail_downgrades_when_review_blocked(tmp_path: Path) -> None:
    """非实机证据：首判 FAIL、停止复核 BLOCKED → 最终 BLOCKED 且无 issue。"""

    def judge(info) -> str:
        if info.index == 1:
            assert "停止/受阻复核" not in info.content
            assert "finish_reason: stopped" in info.content
            return valid_fail_reply(info, step=0)
        assert "停止/受阻复核" in info.content
        assert "停止/受阻复核" in info.system
        assert "本会话以 stopped 结束" in info.content
        assert "fail_when" in info.content
        return judge_reply(
            "BLOCKED",
            "停止前仅有一次未保存输入，未直接观察到 fail_when",
            missing=["缺少保存反馈与重开读回证据"],
        )

    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called"),
        judge=judge,
    )
    outcome = run_stopped(tmp_path, llm, "r-review-stopped")
    assert outcome.exit_code == 2
    assert len(llm.judge_calls()) == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["operator"]["finished_by"] == "stopped"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", verdict["judged_at"])
    joined = "\n".join(verdict["missing"])
    assert "独立复核结论：BLOCKED" in joined
    assert "缺少保存反馈与重开读回证据" in joined
    assert "停止前仅有一次未保存输入" in joined
    assert "复核" in verdict["reason"]


def test_stopped_fail_downgrades_when_review_pass(tmp_path: Path) -> None:
    """非实机证据：复核给 PASS 也不能保留 FAIL 或改判 PASS，最终 BLOCKED。"""

    def judge(info) -> str:
        if info.index == 1:
            return valid_fail_reply(info, step=0)
        return valid_pass_reply(info, step=0, reason="停止前未见失败结果")

    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called"),
        judge=judge,
    )
    outcome = run_stopped(tmp_path, llm, "r-review-pass")
    assert outcome.exit_code == 2
    assert len(llm.judge_calls()) == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["operator"]["finished_by"] == "stopped"
    joined = "\n".join(verdict["missing"])
    assert "独立复核结论：PASS" in joined
    assert "停止前未见失败结果" in joined


@pytest.mark.parametrize("mode", ["stopped", "blocked"])
def test_stopped_or_blocked_fail_kept_when_review_also_fail(
    tmp_path: Path, mode: str
) -> None:
    """非实机证据：首判 FAIL 且复核 FAIL（检查点合法）→ 保留 FAIL。"""

    def judge(info) -> str:
        if info.index == 1:
            return valid_fail_reply(info, step=0, reason="首判确认失败")
        assert "停止/受阻复核" in info.content
        assert f"本会话以 {mode} 结束" in info.content
        return valid_fail_reply(info, step=0, reason="复核确认失败")

    if mode == "stopped":
        llm = ScriptedLLM(
            operator=lambda info: pytest.fail("operator must not be called"),
            judge=judge,
        )
        outcome = run_stopped(tmp_path, llm, f"r-review-keep-{mode}")
    else:
        llm = ScriptedLLM(judge=judge)
        # run_blocked needs operator handler; use default ScriptedLLM operator
        # only for blocked case.
        def operator(info) -> str:
            return operator_reply(
                "不能执行删除",
                {"type": "blocked", "reason": "目标要求删除，属于不可逆操作"},
            )

        llm.operator_handler = operator
        outcome = run_blocked(tmp_path, llm, f"r-review-keep-{mode}")

    assert len(llm.judge_calls()) == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "FAIL"
    assert verdict["issue"] is not None
    assert verdict["issue"]["category"] == "functional"
    assert verdict["issue"]["signature"] == "stopped-before-failure-observed"
    assert verdict["operator"]["finished_by"] == mode
    assert verdict["reason"] == "首判确认失败"
    assert all(e["step"] == 0 for e in verdict["evidence"])
    assert verdict["missing"] == []
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", verdict["judged_at"])


def test_done_fail_does_not_trigger_review(tmp_path: Path) -> None:
    """非实机证据：done 路径首判 FAIL 后不追加复核，模型调用次数为 1。"""

    def judge(info) -> str:
        if info.index != 1:
            raise AssertionError("done path must not call the judge again")
        assert "停止/受阻复核" not in info.content
        return valid_fail_reply(info, step=1, reason="完成后的失败")

    llm = ScriptedLLM(
        operator=lambda info: operator_reply("完成", {"type": "done", "summary": "完成"}),
        judge=judge,
    )
    outcome = run_plan(
        write_plan(tmp_path, make_plan_dict(), name="done-plan.json"),
        tmp_path / "runs",
        run_id="r-review-done",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 1
    assert len(llm.judge_calls()) == 1
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "FAIL"
    assert verdict["issue"] is not None
    assert verdict["operator"]["finished_by"] == "done"


def test_review_llm_error_downgrades_to_blocked(tmp_path: Path) -> None:
    """非实机证据：复核抛 LLMError → BLOCKED。"""

    def judge(info) -> str:
        if info.index == 1:
            return valid_fail_reply(info, step=0)
        raise LLMError("review endpoint down")

    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called"),
        judge=judge,
    )
    outcome = run_stopped(tmp_path, llm, "r-review-llmerror")
    assert outcome.exit_code == 2
    assert len(llm.judge_calls()) == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["operator"]["finished_by"] == "stopped"
    joined = "\n".join(verdict["missing"])
    assert "独立复核结论：BLOCKED" in joined
    assert "复核判定模型不可用" in joined
    assert "review endpoint down" in verdict["reason"]


def test_review_parse_failure_retries_then_blocked(tmp_path: Path) -> None:
    """非实机证据：复核解析失败受 JUDGE_PARSE_ATTEMPTS 约束，最终 BLOCKED。"""

    def judge(info) -> str:
        if info.index == 1:
            return valid_fail_reply(info, step=0)
        return "not json"

    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called"),
        judge=judge,
    )
    outcome = run_stopped(tmp_path, llm, "r-review-parsefail")
    assert outcome.exit_code == 2
    calls = llm.judge_calls()
    assert len(calls) == 3  # initial 1 + review JUDGE_PARSE_ATTEMPTS (2)
    assert "停止/受阻复核" in calls[1].content
    assert "停止/受阻复核" in calls[2].content
    assert "上一次输出无效" in calls[2].content
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    joined = "\n".join(verdict["missing"])
    assert "独立复核结论：BLOCKED" in joined
    assert "复核判定输出无法解析" in joined


def test_review_parse_retry_then_valid_fail_keeps_fail(tmp_path: Path) -> None:
    """非实机证据：复核首次解析失败、重试后合法 FAIL → 保留 FAIL。"""

    def judge(info) -> str:
        if info.index == 1:
            return valid_fail_reply(info, step=0, reason="首判确认失败")
        if info.index == 2:
            return "not json"
        assert "上一次输出无效" in info.content
        return valid_fail_reply(info, step=0, reason="复核确认失败")

    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called"),
        judge=judge,
    )
    outcome = run_stopped(tmp_path, llm, "r-review-parseretry")
    calls = llm.judge_calls()
    assert len(calls) == 3
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "FAIL"
    assert verdict["issue"] is not None
    assert verdict["reason"] == "首判确认失败"
