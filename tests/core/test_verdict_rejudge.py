"""Unit tests for T-024 evidence-reference re-judgment and downgrade rules.

非实机证据 / NOT real-device evidence: every test uses a fake executor and a
scripted fake LLM only. No Chrome, real product or real model endpoint is
involved. Checkpoint ids/styles reproduce the ui-audit-142711 short-id and
alias-name failures with synthetic data.
"""
from __future__ import annotations

import json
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


def make_plan(
    tmp_path: Path,
    *,
    name: str = "plan.json",
    checkpoints: list[dict[str, str]] | None = None,
) -> Path:
    data = plan_dict(
        cases=[
            case_dict(
                "UI-01",
                user_id="U1",
                markers=False,
                checkpoints=checkpoints
                or [{"id": "check", "when": "地址与五人选项均已显示的表单"}],
            )
        ],
        users=[{"user_id": "U1", "name": "新手", "persona": "谨慎的用户"}],
        markers=False,
    )
    return write_plan(tmp_path, data, name=name)


def done_operator(info) -> str:
    return operator_reply("操作完成", {"type": "done", "summary": "完成"})


def valid_evidence(checkpoints: list[str], step: int = 0) -> list[dict]:
    return [
        {"checkpoint": cp, "step": step, "summary": f"第 {step} 步看到“笔记正文”证据 {cp}"}
        for cp in checkpoints
    ]


def fail_issue() -> dict:
    return {
        "category": "functional",
        "signature": "rejudged-failure-signature",
        "title": "重判确认的失败",
    }


def test_judge_prompt_marks_exact_ids_and_short_id_alias_rejudges_to_pass(
    tmp_path: Path,
) -> None:
    """非实机证据：短 id check、首判用检查点描述充当名称 → 重判逐字引用后 PASS。"""

    def judge(info) -> str:
        if info.index == 1:
            assert "【必须引用的证据检查点】" in info.content
            assert (
                "evidence[].checkpoint 必须逐字使用下列精确检查点 id"
                in info.content
            )
            assert "合法检查点 id 列表：check" in info.content
            assert "- check: 地址与五人选项均已显示的表单" in info.content
            assert "可引用的整数步（轨迹中存在 observation）：0、1" in info.content
            return judge_reply(
                "PASS",
                "首判用描述代替 id",
                evidence=[
                    {
                        "checkpoint": "地址与五人选项均已显示的表单",
                        "step": 0,
                        "summary": "表单上地址与人数均已显示",
                    }
                ],
            )
        assert "证据引用校验未通过" in info.content
        assert "未匹配的检查点引用" in info.content
        assert "合法检查点 id 列表（evidence[].checkpoint 必须逐字使用）：check" in info.content
        assert "可引用的整数步（轨迹中存在 observation）：0、1" in info.content
        assert "不新增操作" in info.content
        assert "停止/受阻复核" not in info.content
        return judge_reply(
            "PASS", "重判引用合法", evidence=valid_evidence(["check"], step=0)
        )

    executor = FakeExecutor()
    llm = ScriptedLLM(operator=done_operator, judge=judge)
    outcome = run_plan(
        make_plan(tmp_path),
        tmp_path / "runs",
        run_id="r-rejudge-short",
        executor=executor,
        llm=llm,
    )
    assert outcome.exit_code == 0
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "PASS"
    assert verdict["evidence"] == [
        {
            "checkpoint": "check",
            "step": 0,
            "summary": "第 0 步看到“笔记正文”证据 check",
        }
    ]
    calls = llm.judge_calls()
    assert len(calls) == 2
    assert len(llm.operator_calls()) == 1
    # Re-judgment never adds UI actions: only the operator's done action ran.
    assert [a["action"]["type"] for a in executor.action_log] == ["done"]


def test_long_checkpoint_id_alias_name_rejudges_to_pass(tmp_path: Path) -> None:
    """非实机证据：长检查点 id + 别名检查点名 → 重判逐字引用后 PASS。"""
    long_id = "reopen_after_save_feedback_checkpoint_visible_evidence_0001"
    assert len(long_id) <= 64

    def judge(info) -> str:
        if info.index == 1:
            assert f"- {long_id}: 重开后看到保存内容" in info.content
            return judge_reply(
                "PASS",
                "首判使用别名",
                evidence=[
                    {
                        "checkpoint": "重开后看到保存内容",
                        "step": 0,
                        "summary": "看到保存内容",
                    }
                ],
            )
        assert long_id in info.content
        assert "证据引用校验未通过" in info.content
        return judge_reply(
            "PASS",
            "重判使用精确长 id",
            evidence=valid_evidence([long_id], step=0),
        )

    llm = ScriptedLLM(operator=done_operator, judge=judge)
    outcome = run_plan(
        make_plan(
            tmp_path,
            checkpoints=[{"id": long_id, "when": "重开后看到保存内容"}],
        ),
        tmp_path / "runs",
        run_id="r-rejudge-long",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 0
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "PASS"
    assert verdict["evidence"][0]["checkpoint"] == long_id
    assert len(llm.judge_calls()) == 2


def test_wrong_step_triggers_rejudge_and_uses_corrected_step(tmp_path: Path) -> None:
    """非实机证据：首判 step 无 observation → 重判改引有 observation 的整数步。"""

    def judge(info) -> str:
        if info.index == 1:
            return judge_reply(
                "PASS",
                "首判步号无效",
                evidence=[{"checkpoint": "check", "step": 99, "summary": "不存在的步"}],
            )
        assert "证据引用校验未通过" in info.content
        assert "step 99" in info.content
        assert "不是轨迹中存在 observation 的整数步" in info.content
        return judge_reply(
            "PASS", "重判步号有效", evidence=valid_evidence(["check"], step=1)
        )

    llm = ScriptedLLM(operator=done_operator, judge=judge)
    outcome = run_plan(
        make_plan(tmp_path),
        tmp_path / "runs",
        run_id="r-rejudge-step",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 0
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "PASS"
    assert verdict["evidence"][0]["step"] == 1
    assert len(llm.judge_calls()) == 2


def test_omitted_checkpoint_rejudges_and_passes_only_when_all_cited(
    tmp_path: Path,
) -> None:
    """非实机证据：漏引检查点 → 重判补齐全部检查点后 PASS。"""
    checkpoints = [
        {"id": "prepared_form", "when": "地址与五人选项均已显示的表单"},
        {"id": "app_status", "when": "展开后的 App 平台与能力状态"},
    ]

    def judge(info) -> str:
        if info.index == 1:
            return judge_reply(
                "PASS",
                "只引用了一个检查点",
                evidence=[
                    {
                        "checkpoint": "prepared_form",
                        "step": 0,
                        "summary": "表单已准备",
                    }
                ],
            )
        assert "app_status：缺少该检查点的证据引用" in info.content
        assert "合法检查点 id 列表（evidence[].checkpoint 必须逐字使用）：prepared_form、app_status" in info.content
        return judge_reply(
            "PASS",
            "补齐全部检查点",
            evidence=valid_evidence(["prepared_form", "app_status"], step=1),
        )

    llm = ScriptedLLM(operator=done_operator, judge=judge)
    outcome = run_plan(
        make_plan(tmp_path, checkpoints=checkpoints),
        tmp_path / "runs",
        run_id="r-rejudge-omit",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 0
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "PASS"
    assert {e["checkpoint"] for e in verdict["evidence"]} == {
        "prepared_form",
        "app_status",
    }
    assert len(llm.judge_calls()) == 2


def test_rejudged_fail_is_validated_through_finalize_verdict(tmp_path: Path) -> None:
    """非实机证据：首判 PASS 引用无效 → 重判 FAIL（合法引用+issue）→ 按重判 FAIL。"""
    checkpoints = [
        {"id": "save_feedback", "when": "保存反馈"},
        {"id": "reopen_view", "when": "重开查看"},
    ]

    def judge(info) -> str:
        if info.index == 1:
            return judge_reply(
                "PASS",
                "首判引用无效",
                evidence=[
                    {"checkpoint": "save_feedback", "step": 0, "summary": "已保存"},
                    {"checkpoint": "reopen", "step": 0, "summary": "名称不匹配"},
                ],
            )
        assert "reopen_view" in info.content
        assert "证据引用校验未通过" in info.content
        return judge_reply(
            "FAIL",
            "重开后显示旧内容",
            evidence=valid_evidence(["save_feedback", "reopen_view"], step=1),
            issue=fail_issue(),
        )

    llm = ScriptedLLM(operator=done_operator, judge=judge)
    outcome = run_plan(
        make_plan(tmp_path, checkpoints=checkpoints),
        tmp_path / "runs",
        run_id="r-rejudge-fail",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 1
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "FAIL"
    assert verdict["issue"] is not None
    assert verdict["issue"]["category"] == "functional"
    assert verdict["issue"]["priority"] == "P1"
    assert verdict["issue"]["signature"] == "rejudged-failure-signature"
    assert len(verdict["evidence"]) == 2
    assert all(e["step"] == 1 for e in verdict["evidence"])
    assert len(llm.judge_calls()) == 2


def test_rejudge_failure_downgrades_to_blocked_with_missing_details(
    tmp_path: Path,
) -> None:
    """非实机证据：两次都无完整有效引用 → BLOCKED 且 missing 说明缺什么。"""

    def judge(info) -> str:
        if info.index == 1:
            return judge_reply(
                "PASS",
                "首判步号无效",
                evidence=[{"checkpoint": "check", "step": 99, "summary": "无效步"}],
            )
        assert "证据引用校验未通过" in info.content
        return judge_reply(
            "PASS",
            "重判步号仍无效",
            evidence=[{"checkpoint": "check", "step": 98, "summary": "仍无效步"}],
        )

    llm = ScriptedLLM(operator=done_operator, judge=judge)
    outcome = run_plan(
        make_plan(tmp_path),
        tmp_path / "runs",
        run_id="r-rejudge-fail-twice",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["missing"]
    joined = "\n".join(verdict["missing"])
    assert "check" in joined
    assert "step 98" in joined
    assert "不是轨迹中存在 observation 的整数步" in joined
    assert "降级为 BLOCKED" in verdict["reason"]
    # At most one re-judgment call beyond the initial judgment.
    assert len(llm.judge_calls()) == 2


def test_rejudge_omission_failure_stays_blocked_never_passes(tmp_path: Path) -> None:
    """非实机证据：重判仍漏检查点 → BLOCKED，绝不放宽为 PASS。"""
    checkpoints = [
        {"id": "prepared_form", "when": "表单准备"},
        {"id": "app_status", "when": "App 状态"},
    ]

    def judge(info) -> str:
        if info.index == 1:
            return judge_reply(
                "PASS",
                "漏引 app_status",
                evidence=[
                    {"checkpoint": "prepared_form", "step": 0, "summary": "表单可见"}
                ],
            )
        return judge_reply(
            "PASS",
            "重判仍漏引",
            evidence=[
                {"checkpoint": "prepared_form", "step": 0, "summary": "表单可见"}
            ],
        )

    llm = ScriptedLLM(operator=done_operator, judge=judge)
    outcome = run_plan(
        make_plan(tmp_path, checkpoints=checkpoints),
        tmp_path / "runs",
        run_id="r-rejudge-omit-fail",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert any("app_status" in item for item in verdict["missing"])
    assert len(llm.judge_calls()) == 2


@pytest.mark.parametrize("failure", ["parse", "llm_error"])
def test_rejudge_failure_to_produce_usable_output_stays_blocked(
    tmp_path: Path, failure: str
) -> None:
    """非实机证据：重判输出不可解析或模型出错 → 仍按原 payload 严格降级 BLOCKED。"""

    def judge(info) -> str:
        if info.index == 1:
            return judge_reply(
                "PASS",
                "首判引用无效",
                evidence=[{"checkpoint": "alias_name", "step": 0, "summary": "别名"}],
            )
        if failure == "parse":
            return "not json"
        raise LLMError(f"rejudge endpoint down {failure}")

    llm = ScriptedLLM(operator=done_operator, judge=judge)
    outcome = run_plan(
        make_plan(tmp_path),
        tmp_path / "runs",
        run_id=f"r-rejudge-{failure}",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    joined = "\n".join(verdict["missing"])
    assert "check" in joined
    assert "降级为 BLOCKED" in verdict["reason"]
    assert len(llm.judge_calls()) == 2


def test_stopped_fail_rejudged_then_independent_review_still_runs(
    tmp_path: Path,
) -> None:
    """非实机证据：stopped 首判 FAIL 引用无效 → 重判合法 FAIL → 仍走独立复核。"""
    checkpoints = [
        {"id": "save_feedback", "when": "保存反馈"},
        {"id": "reopen_view", "when": "重开查看"},
    ]
    stop_event = threading.Event()

    def observe_hook(session, step: int) -> None:
        if step == 0:
            stop_event.set()

    def judge(info) -> str:
        if info.index == 1:
            assert "停止/受阻复核" not in info.content
            return judge_reply(
                "FAIL",
                "首判引用无效",
                evidence=[{"checkpoint": "reopen_view", "step": 99, "summary": "坏步"}],
                issue=fail_issue(),
            )
        if info.index == 2:
            assert "证据引用校验未通过" in info.content
            assert "停止/受阻复核" not in info.content
            return judge_reply(
                "FAIL",
                "重判确认失败",
                evidence=valid_evidence(["save_feedback", "reopen_view"], step=0),
                issue=fail_issue(),
            )
        assert "停止/受阻复核" in info.content
        assert "停止/受阻复核" in info.system
        assert "本会话以 stopped 结束" in info.content
        return judge_reply(
            "FAIL",
            "独立复核也确认失败",
            evidence=valid_evidence(["save_feedback", "reopen_view"], step=0),
            issue=fail_issue(),
        )

    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called after stop"),
        judge=judge,
    )
    outcome = run_plan(
        make_plan(tmp_path, checkpoints=checkpoints),
        tmp_path / "runs",
        run_id="r-rejudge-stopped-review",
        executor=FakeExecutor(observe_hook=observe_hook),
        llm=llm,
        stop_event=stop_event,
    )
    assert outcome.exit_code == 1
    calls = llm.judge_calls()
    assert len(calls) == 3
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "FAIL"
    assert verdict["issue"] is not None
    assert verdict["operator"]["finished_by"] == "stopped"
    assert verdict["reason"] == "重判确认失败"


def test_stopped_fail_rejudged_to_pass_returns_pass_without_review(
    tmp_path: Path,
) -> None:
    """非实机证据：stopped 首判 FAIL 引用无效 → 重判合法 PASS → PASS 且不复核。"""
    stop_event = threading.Event()

    def observe_hook(session, step: int) -> None:
        if step == 0:
            stop_event.set()

    def judge(info) -> str:
        if info.index == 1:
            return judge_reply(
                "FAIL",
                "首判引用无效",
                evidence=[{"checkpoint": "check", "step": 99, "summary": "坏步"}],
                issue=fail_issue(),
            )
        assert "停止/受阻复核" not in info.content
        return judge_reply(
            "PASS", "重判确认通过", evidence=valid_evidence(["check"], step=0)
        )

    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called after stop"),
        judge=judge,
    )
    outcome = run_plan(
        make_plan(tmp_path),
        tmp_path / "runs",
        run_id="r-rejudge-stopped-pass",
        executor=FakeExecutor(observe_hook=observe_hook),
        llm=llm,
        stop_event=stop_event,
    )
    assert outcome.exit_code == 0
    assert len(llm.judge_calls()) == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "PASS"
    assert verdict["issue"] is None
    assert verdict["operator"]["finished_by"] == "stopped"


def test_blocked_operator_fail_rejudged_then_review_runs(tmp_path: Path) -> None:
    """非实机证据：blocked 首判 FAIL 引用无效 → 重判合法 FAIL → 仍走独立复核。"""
    checkpoints = [
        {"id": "save_feedback", "when": "保存反馈"},
        {"id": "reopen_view", "when": "重开查看"},
    ]

    def operator(info) -> str:
        return operator_reply(
            "不能执行", {"type": "blocked", "reason": "界面无可继续入口"}
        )

    def judge(info) -> str:
        if info.index == 1:
            assert "停止/受阻复核" not in info.content
            return judge_reply(
                "FAIL",
                "首判引用不匹配",
                evidence=[{"checkpoint": "旧名字", "step": 0, "summary": "别名"}],
                issue=fail_issue(),
            )
        if info.index == 2:
            assert "证据引用校验未通过" in info.content
            assert "停止/受阻复核" not in info.content
            return judge_reply(
                "FAIL",
                "重判确认失败",
                evidence=valid_evidence(["save_feedback", "reopen_view"], step=1),
                issue=fail_issue(),
            )
        assert "停止/受阻复核" in info.content
        assert "本会话以 blocked 结束" in info.content
        return judge_reply(
            "FAIL",
            "复核确认失败",
            evidence=valid_evidence(["save_feedback", "reopen_view"], step=1),
            issue=fail_issue(),
        )

    llm = ScriptedLLM(operator=operator, judge=judge)
    outcome = run_plan(
        make_plan(tmp_path, checkpoints=checkpoints),
        tmp_path / "runs",
        run_id="r-rejudge-blocked-review",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 1
    assert len(llm.judge_calls()) == 3
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "FAIL"
    assert verdict["operator"]["finished_by"] == "blocked"
    assert verdict["reason"] == "重判确认失败"


def test_done_valid_pass_and_blocked_paths_do_not_call_rejudge(tmp_path: Path) -> None:
    """非实机证据：done 合法 PASS 与 BLOCKED 输出均不触发重判。"""
    llm_pass = ScriptedLLM(
        operator=done_operator,
        judge=lambda info: judge_reply(
            "PASS", "合法通过", evidence=valid_evidence(["check"], step=0)
        ),
    )
    outcome = run_plan(
        make_plan(tmp_path),
        tmp_path / "runs",
        run_id="r-no-rejudge-pass",
        executor=FakeExecutor(),
        llm=llm_pass,
    )
    assert outcome.exit_code == 0
    assert outcome.verdicts[0]["result"] == "PASS"
    assert len(llm_pass.judge_calls()) == 1

    llm_blocked = ScriptedLLM(
        operator=done_operator,
        judge=lambda info: judge_reply(
            "BLOCKED", "轨迹不足", missing=["缺少重开后的观察"]
        ),
    )
    outcome_blocked = run_plan(
        make_plan(tmp_path, name="plan2.json"),
        tmp_path / "runs",
        run_id="r-no-rejudge-blocked",
        executor=FakeExecutor(),
        llm=llm_blocked,
    )
    assert outcome_blocked.exit_code == 2
    assert outcome_blocked.verdicts[0]["result"] == "BLOCKED"
    assert len(llm_blocked.judge_calls()) == 1
