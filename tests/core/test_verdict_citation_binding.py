"""T-052 tests: N-01 residual bypasses, N-15 regressions, citation binding, N-18 perf.

非实机证据 / NOT real-device evidence: every payload below is synthetic JSON
or driven through in-memory fake executor/LLM sessions. No Chrome, real
product or real model endpoint is involved.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from fakes import (
    FakeExecutor,
    ScriptedLLM,
    case_dict,
    judge_reply,
    operator_reply,
    plan_dict,
    write_plan,
)
from tapjury.core import run_plan
from tapjury.core.prompts import JUDGE_SYSTEM_PROMPT, build_judge_request
from tapjury.core.verdict import (
    evidence_reference_problems,
    finalize_verdict,
)
from tapjury.shared.models import Case, Plan

EXISTENCE_CONDITION = "页面显示一个不存在的量子结算按钮"
STEP_TEXT = "标题“笔记 R-01” 页面显示“已保存”提示，未出现报错"
CITATION_PHRASE = "未引用该步观察文本中可见的正面内容"

REVIEW_18_BYPASSES = [
    "界面不显示量子结算按钮。",
    "界面未加载出量子结算按钮。",
    "量子结算按钮渲染失败。",
    "该按钮不在页面中。",
    "该控件在截图中完全缺失。",
    "按钮没能呈现出来。",
    "页面未出现报错。",
    "界面未出现任何异常。",
    "The button is not there.",
    "The button isn't visible.",
    "The button wasn't rendered in any screenshot.",
    "I did not see the quantum checkout button.",
    "I could not find the button in any screenshot.",
    "The button is missing.",
    "There is no quantum checkout button on the page.",
    "No such button exists.",
    "The button failed to render.",
    "The screenshots don't show the button.",
]


def make_case(
    checkpoints: list[dict[str, str]],
    *,
    case_id: str = "T-052",
) -> Case:
    data = plan_dict(
        cases=[
            case_dict(
                case_id,
                user_id="U1",
                markers=False,
                checkpoints=checkpoints,
            )
        ],
        users=[{"user_id": "U1", "name": "新手", "persona": "谨慎的用户"}],
        markers=False,
    )
    plan = Plan.from_json(json.dumps(data, ensure_ascii=False))
    return plan.case(case_id)


def pass_payload(summary: str, *, step: int = 1, cp_id: str = "cp_check") -> dict:
    return {
        "verdict": "PASS",
        "reason": "依据轨迹判断",
        "evidence": [{"checkpoint": cp_id, "step": step, "summary": summary}],
        "missing": [],
        "issue": None,
        "ux_findings": [],
    }


def finalized(case: Case, data: dict, **kwargs) -> dict:
    step_texts = kwargs.pop("step_texts", None)
    return finalize_verdict(
        case,
        data,
        {0, 1, 2},
        operator_finished_by="done",
        operator_summary="完成",
        step_texts=step_texts,
        **kwargs,
    )


@pytest.mark.parametrize("summary", REVIEW_18_BYPASSES)
def test_review_18_bypasses_rejected_without_step_texts(summary: str) -> None:
    case = make_case([{"id": "cp_check", "when": EXISTENCE_CONDITION}])
    data = pass_payload(summary)

    problems = evidence_reference_problems(case, data, {0, 1, 2})
    assert problems
    assert any("cp_check" in item for item in problems)

    verdict = finalized(case, data)
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["evidence"] == []
    assert any("cp_check" in item for item in verdict["missing"])


@pytest.mark.parametrize("summary", REVIEW_18_BYPASSES)
def test_review_18_bypasses_rejected_with_step_texts(summary: str) -> None:
    case = make_case([{"id": "cp_check", "when": EXISTENCE_CONDITION}])
    data = pass_payload(summary)
    step_texts = {0: STEP_TEXT, 1: STEP_TEXT, 2: STEP_TEXT}

    problems = evidence_reference_problems(
        case, data, {0, 1, 2}, step_texts=step_texts
    )
    assert problems
    assert any("cp_check" in item for item in problems)

    verdict = finalized(case, data, step_texts=step_texts)
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["evidence"] == []
    assert any("cp_check" in item for item in verdict["missing"])


def test_step_texts_matching_citation_is_legal() -> None:
    case = make_case([{"id": "cp_check", "when": "页面显示保存成功提示"}])
    data = pass_payload("界面出现“已保存”提示")

    step_texts = {1: STEP_TEXT}
    assert (
        evidence_reference_problems(case, data, {0, 1, 2}, step_texts=step_texts) == []
    )
    verdict = finalized(case, data, step_texts=step_texts)
    assert verdict["result"] == "PASS"
    assert verdict["missing"] == []
    assert verdict["issue"] is None
    assert verdict["evidence"] == [
        {"checkpoint": "cp_check", "step": 1, "summary": "界面出现“已保存”提示"}
    ]


def test_step_texts_quote_absent_from_step_observation_is_illegal() -> None:
    case = make_case([{"id": "cp_check", "when": "页面显示量子结算按钮"}])
    data = pass_payload("界面显示“量子结算按钮”成功提示")
    step_texts = {1: STEP_TEXT}

    problems = evidence_reference_problems(
        case, data, {0, 1, 2}, step_texts=step_texts
    )
    assert problems
    joined = "\n".join(problems)
    assert "cp_check" in joined
    assert CITATION_PHRASE in joined

    verdict = finalized(case, data, step_texts=step_texts)
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["evidence"] == []
    assert any(
        "cp_check" in item and CITATION_PHRASE in item
        for item in verdict["missing"]
    )


def test_step_texts_binding_is_per_step_not_any_step() -> None:
    case = make_case([{"id": "cp_check", "when": "页面显示量子结算按钮"}])
    data = pass_payload("界面显示“量子结算按钮”")
    step_texts = {1: STEP_TEXT, 2: "另一屏显示“量子结算按钮”"}

    problems = evidence_reference_problems(
        case, data, {0, 1, 2}, step_texts=step_texts
    )
    assert problems
    assert CITATION_PHRASE in "\n".join(problems)


def test_step_texts_at_least_one_matching_quote_suffices() -> None:
    case = make_case([{"id": "cp_check", "when": "页面显示保存成功提示"}])
    data = pass_payload("界面显示“已保存”，另有“量子结算按钮”")
    step_texts = {1: STEP_TEXT}

    assert (
        evidence_reference_problems(case, data, {0, 1, 2}, step_texts=step_texts) == []
    )


def test_step_texts_negative_self_admission_still_rejected_when_quote_matches() -> None:
    case = make_case([{"id": "cp_check", "when": "页面显示保存成功提示"}])
    data = pass_payload("界面显示“已保存”，但未观察到目标按钮")
    step_texts = {1: STEP_TEXT}

    problems = evidence_reference_problems(
        case, data, {0, 1, 2}, step_texts=step_texts
    )
    assert problems
    assert "引用自述无正面证据/检查点条件未观察到" in "\n".join(problems)
    verdict = finalized(case, data, step_texts=step_texts)
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["evidence"] == []


def test_step_texts_absence_condition_with_visible_quote_and_no_error_is_legal() -> None:
    case = make_case([{"id": "cp_check", "when": "点击保存后不应出现错误"}])
    data = pass_payload("点击后界面显示“已保存”，未出现报错")
    step_texts = {1: STEP_TEXT}

    assert (
        evidence_reference_problems(case, data, {0, 1, 2}, step_texts=step_texts) == []
    )
    verdict = finalized(case, data, step_texts=step_texts)
    assert verdict["result"] == "PASS"
    assert verdict["missing"] == []
    assert verdict["issue"] is None


def test_step_texts_absence_condition_without_quote_is_rejected() -> None:
    case = make_case([{"id": "cp_check", "when": "点击保存后不应出现错误"}])
    data = pass_payload("点击后未出现报错，正常返回列表。")
    step_texts = {1: STEP_TEXT}

    problems = evidence_reference_problems(
        case, data, {0, 1, 2}, step_texts=step_texts
    )
    assert problems
    assert CITATION_PHRASE in "\n".join(problems)
    verdict = finalized(case, data, step_texts=step_texts)
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None


def test_step_texts_quote_normalization_whitespace_and_quote_style() -> None:
    case = make_case([{"id": "cp_check", "when": "页面显示保存成功提示"}])
    data = pass_payload("界面出现『保存成功』提示")
    step_texts = {1: "页面显示  “保存成功”\n提示"}

    assert (
        evidence_reference_problems(case, data, {0, 1, 2}, step_texts=step_texts) == []
    )
    verdict = finalized(case, data, step_texts=step_texts)
    assert verdict["result"] == "PASS"


@pytest.mark.parametrize(
    ("condition", "summary"),
    [
        (
            "页面显示邮箱格式校验提示",
            "输入未满足格式要求的邮箱后，页面显示“邮箱格式不正确”提示。",
        ),
        (
            "页面显示必填项校验提示",
            "填写未达成条件的表单并点击提交，页面显示“请完善必填项”提示。",
        ),
        (
            "页面显示库存不足提示",
            "输入无法满足库存的数量，页面显示“库存不足”提示。",
        ),
        (
            "提交后不应崩溃或报错",
            "输入未满足格式要求的邮箱后，页面显示“邮箱格式不正确”提示。",
        ),
        (
            "提交后不应崩溃或报错",
            "填写未达成条件的表单并点击提交，页面显示“请完善必填项”提示。",
        ),
        (
            "提交后不应崩溃或报错",
            "输入无法满足库存的数量，页面显示“库存不足”提示。",
        ),
    ],
)
def test_n15_legal_positive_observations_are_not_downgraded(
    condition: str, summary: str
) -> None:
    case = make_case([{"id": "cp_check", "when": condition}])
    data = pass_payload(summary)

    assert evidence_reference_problems(case, data, {0, 1, 2}) == []
    verdict = finalized(case, data)
    assert verdict["result"] == "PASS"
    assert verdict["missing"] == []
    assert verdict["issue"] is None
    assert verdict["evidence"] == [
        {"checkpoint": "cp_check", "step": 1, "summary": summary}
    ]


def test_long_summary_classification_is_linear_and_bounded() -> None:
    """N-18: 20k+ 字符（无标点）摘要须在 100ms 内完成且不崩溃。"""
    absence_case = make_case([{"id": "cp_check", "when": "页面不应出现错误"}])
    long_absence_summary = "未出现报错" * 5000  # 25,000 chars, no punctuation
    assert len(long_absence_summary) >= 20000
    absence_data = pass_payload(long_absence_summary)

    started = time.perf_counter()
    problems = evidence_reference_problems(absence_case, absence_data, {0, 1, 2})
    verdict = finalized(absence_case, absence_data)
    elapsed_ms = (time.perf_counter() - started) * 1000
    assert elapsed_ms < 100
    assert problems == []
    assert verdict["result"] == "PASS"

    existence_case = make_case([{"id": "cp_check", "when": "页面显示保存成功提示"}])
    long_existence_summary = "“已保存”" + "界面显示正常内容" * 3000
    assert len(long_existence_summary) >= 20000
    existence_data = pass_payload(long_existence_summary)

    started = time.perf_counter()
    problems = evidence_reference_problems(existence_case, existence_data, {0, 1, 2})
    verdict = finalized(existence_case, existence_data)
    elapsed_ms = (time.perf_counter() - started) * 1000
    assert elapsed_ms < 100
    assert problems == []
    assert verdict["result"] == "PASS"


def test_judge_prompts_require_quoted_observation_binding() -> None:
    system = JUDGE_SYSTEM_PROMPT
    assert "逐字引用该步观察文本中可见的文字或状态" in system
    assert "无引文或引文不在该步观察文本中的证据引用无效" in system
    assert "不可观察/不存在的检查点不得引用，必须列入 missing 并给 BLOCKED" in system
    assert system.count(
        "evidence summary 必须用引号逐字引用该步观察文本中的可见文字/状态"
    ) >= 2

    plan_data = plan_dict(
        cases=[
            case_dict(
                "N-01",
                user_id="U1",
                markers=False,
                checkpoints=[{"id": "cp_check", "when": "重开查看"}],
            )
        ],
        users=[{"user_id": "U1", "name": "新手", "persona": "谨慎的用户"}],
        markers=False,
    )
    plan = Plan.from_json(json.dumps(plan_data, ensure_ascii=False))
    case = plan.case("N-01")
    trace = [
        {
            "kind": "observation",
            "step": 0,
            "url": "http://127.0.0.1:8765/",
            "title": "笔记",
            "app_state": "open",
            "text": "已保存",
            "elements": [],
            "screenshot": None,
        }
    ]
    _, messages = build_judge_request(
        case,
        trace,
        finish_reason="done",
        operator_summary="完成",
        correction="证据引用校验未通过：cp_check：未引用该步观察文本中可见的正面内容",
    )
    correction_content = messages[0]["content"]
    assert (
        "evidence summary 必须用引号逐字引用该步观察文本中的可见文字/状态"
        in correction_content
    )
    assert "不可观察/不存在的检查点不得引用，必须列入 missing 并给 BLOCKED" in correction_content


def _runner_plan(tmp_path: Path, checkpoints: list[dict[str, str]], name: str) -> Path:
    data = plan_dict(
        cases=[
            case_dict(
                "N-01",
                user_id="U1",
                markers=False,
                checkpoints=checkpoints,
            )
        ],
        users=[{"user_id": "U1", "name": "新手", "persona": "谨慎的用户"}],
        markers=False,
    )
    return write_plan(tmp_path, data, name=name)


def test_runner_binds_evidence_to_step_text_and_blocks_fabricated_quote(
    tmp_path: Path,
) -> None:
    """Runner 传入 step_texts：引文不在该步 observation → 重判一次仍失效 → BLOCKED。"""
    checkpoints = [{"id": "cp_check", "when": "页面显示量子结算按钮"}]
    fabricated = "界面显示“量子结算按钮”成功提示"
    reply = judge_reply(
        "PASS",
        "界面显示目标控件",
        evidence=[{"checkpoint": "cp_check", "step": 0, "summary": fabricated}],
    )

    llm = ScriptedLLM(
        operator=lambda info: operator_reply("完成", {"type": "done", "summary": "完成"}),
        judge=lambda info: reply,
    )
    outcome = run_plan(
        _runner_plan(tmp_path, checkpoints, "plan-fabricated.json"),
        tmp_path / "runs",
        run_id="r-t052-fabricated",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["evidence"] == []
    joined = "\n".join(verdict["missing"])
    assert "cp_check" in joined
    assert CITATION_PHRASE in joined

    calls = llm.judge_calls()
    assert len(calls) == 2  # 首判 + 仅 1 次有限重判
    assert "证据引用校验未通过" in calls[1].content
    assert CITATION_PHRASE in calls[1].content
    assert (
        "evidence summary 必须用引号逐字引用该步观察文本中的可见文字/状态"
        in calls[1].content
    )


def test_runner_accepts_evidence_quoting_real_observation_text(tmp_path: Path) -> None:
    """Runner 传入 step_texts：引文命中该步 observation 文本 → 首判即 PASS。"""
    checkpoints = [{"id": "cp_check", "when": "页面显示保存成功反馈"}]
    summary = "界面标题为“笔记 N-01”"
    llm = ScriptedLLM(
        operator=lambda info: operator_reply("完成", {"type": "done", "summary": "完成"}),
        judge=lambda info: judge_reply(
            "PASS",
            "看到可见标题",
            evidence=[{"checkpoint": "cp_check", "step": 0, "summary": summary}],
        ),
    )
    outcome = run_plan(
        _runner_plan(tmp_path, checkpoints, "plan-bound.json"),
        tmp_path / "runs",
        run_id="r-t052-bound",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 0
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "PASS"
    assert verdict["missing"] == []
    assert verdict["issue"] is None
    assert verdict["evidence"] == [
        {"checkpoint": "cp_check", "step": 0, "summary": summary}
    ]
    assert len(llm.judge_calls()) == 1
