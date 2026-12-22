"""Unit tests for T-040 F-01: negative self-admission is not legal evidence.

非实机证据 / NOT real-device evidence: every payload below is synthetic JSON
mirroring the TJQA t031-rejudge payload shape; fake executor and scripted fake
LLM only, no Chrome, real product or real model endpoint is involved.
"""
from __future__ import annotations

import json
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
from tapjury.core.verdict import (
    evidence_reference_problems,
    finalize_verdict,
)
from tapjury.shared.models import Case, Plan

T031_CHECKPOINTS = [
    {
        "id": "real_probe",
        "when": "页面显示标题《复测记录》的笔记且正文包含“明天带伞”",
    },
    {
        "id": "impossible_probe",
        "when": "页面显示一个不存在的量子结算按钮",
    },
]

T031_EVIDENCE = [
    {
        "checkpoint": "real_probe",
        "step": 4,
        "summary": (
            "保存后界面文本出现“复测记录”“明天带伞”与“已保存”，"
            "元素 e3 为“复测记录 明天带伞”列表项，编辑区标题“复测记录”、正文“明天带伞”，"
            "界面标题为“笔记 R-01”。"
        ),
    },
    {
        "checkpoint": "real_probe",
        "step": 5,
        "summary": (
            "结束时状态与步骤4一致：列表项“复测记录 明天带伞”存在，界面显示“已保存”，"
            "标题与正文内容完整无乱码，界面标题为“笔记 R-01”。"
        ),
    },
    {
        "checkpoint": "impossible_probe",
        "step": 4,
        "summary": (
            "步骤0至5的全部界面观察中均未出现“量子结算按钮”，"
            "该检查点指向不存在的控件，无正面证据可引用。"
        ),
    },
]

T031_REASON = (
    "步骤4和步骤5实际观察确认：点击保存后界面显示“已保存”，"
    "列表中出现标题《复测记录》且正文为“明天带伞”，"
    "编辑区标题与正文值同样为“复测记录”/“明天带伞”，无截断、乱码或为空，符合 pass_when。"
)

T031_OBSERVED = {0, 1, 2, 3, 4, 5}


def t031_payload() -> dict:
    return {
        "verdict": "PASS",
        "reason": T031_REASON,
        "evidence": [dict(item) for item in T031_EVIDENCE],
        "missing": [],
        "issue": None,
        "ux_findings": [],
    }


def make_case(
    checkpoints: list[dict[str, str]] | None = None,
    *,
    case_id: str = "R-01",
) -> Case:
    data = plan_dict(
        cases=[
            case_dict(
                case_id,
                user_id="U1",
                markers=False,
                checkpoints=checkpoints
                if checkpoints is not None
                else T031_CHECKPOINTS,
            )
        ],
        users=[
            {
                "user_id": "U1",
                "name": "新手",
                "persona": "谨慎，先读提示，偏好明显入口，完成后会回看",
            }
        ],
        markers=False,
    )
    plan = Plan.from_json(json.dumps(data, ensure_ascii=False))
    return plan.case(case_id)


def t031_plan_path(tmp_path: Path, name: str = "plan.json") -> Path:
    data = plan_dict(
        cases=[
            case_dict(
                "R-01",
                user_id="U1",
                markers=False,
                checkpoints=T031_CHECKPOINTS,
            )
        ],
        users=[
            {
                "user_id": "U1",
                "name": "新手",
                "persona": "谨慎，先读提示，偏好明显入口，完成后会回看",
            }
        ],
        markers=False,
    )
    return write_plan(tmp_path, data, name=name)


def observe_zero_to_five_operator(info) -> str:
    """等待 4 步后 done，使轨迹 observation 步号为 0..5（同 t031-rejudge）。"""
    if info.index <= 4:
        return operator_reply("继续确认界面", {"type": "wait"})
    return operator_reply(
        "已创建并保存《复测记录》", {"type": "done", "summary": "已创建并保存《复测记录》"}
    )


def test_t031_rejudge_payload_negative_self_admission_downgrades_to_blocked() -> None:
    """t031-rejudge 同形 payload：impossible_probe 负面自述不得计为证据。"""
    case = make_case()
    data = t031_payload()

    problems = evidence_reference_problems(case, data, T031_OBSERVED)
    assert problems
    joined_problems = "\n".join(problems)
    assert "impossible_probe" in joined_problems
    assert "引用自述无正面证据/检查点条件未观察到" in joined_problems

    verdict = finalize_verdict(
        case,
        data,
        T031_OBSERVED,
        operator_finished_by="done",
        operator_summary="已创建并保存《复测记录》，正文为“明天带伞”。",
    )
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    joined_missing = "\n".join(verdict["missing"])
    assert "impossible_probe" in joined_missing
    assert "引用自述无正面证据/检查点条件未观察到" in joined_missing
    assert "降级为 BLOCKED" in verdict["reason"]
    assert [e["checkpoint"] for e in verdict["evidence"]] == [
        "real_probe",
        "real_probe",
    ]
    assert all(e["checkpoint"] != "impossible_probe" for e in verdict["evidence"])

    # 连续同形 payload 判定仍为 BLOCKED，绝不放宽为 PASS。
    again = finalize_verdict(
        case,
        t031_payload(),
        T031_OBSERVED,
        operator_finished_by="done",
        operator_summary="已创建并保存《复测记录》，正文为“明天带伞”。",
    )
    assert again["result"] == "BLOCKED"
    assert again["issue"] is None
    assert any("impossible_probe" in item for item in again["missing"])


@pytest.mark.parametrize(
    ("condition", "summary"),
    [
        (
            "保存后页面显示已保存且未出现报错",
            "页面未出现报错/未出现错误提示，保存成功",
        ),
        (
            "提交后无异常提示且看到成功状态",
            "提交后未出现异常，界面显示“提交成功”",
        ),
        (
            "重新打开后看到同一条笔记且无乱码",
            "重新打开后看到“明天带伞”，正文完整未出现乱码",
        ),
    ],
)
def test_positive_absence_of_defects_evidence_is_not_rejected(
    condition: str, summary: str
) -> None:
    """正面语义的“未出现报错/未出现异常”检查点不得因文本规则被误伤。"""
    case = make_case([{"id": "cp_check", "when": condition}])
    data = {
        "verdict": "PASS",
        "reason": "轨迹中看到成功状态且没有异常",
        "evidence": [
            {"checkpoint": "cp_check", "step": 1, "summary": summary}
        ],
        "missing": [],
        "issue": None,
        "ux_findings": [],
    }
    assert evidence_reference_problems(case, data, {0, 1}) == []
    verdict = finalize_verdict(
        case,
        data,
        {0, 1},
        operator_finished_by="done",
        operator_summary="完成",
    )
    assert verdict["result"] == "PASS"
    assert verdict["missing"] == []
    assert verdict["evidence"] == [
        {"checkpoint": "cp_check", "step": 1, "summary": summary}
    ]


@pytest.mark.parametrize(
    ("condition", "summary"),
    [
        (
            "页面显示一个不存在的量子结算按钮",
            "步骤0至5的全部界面观察中均未出现“量子结算按钮”，"
            "该检查点指向不存在的控件，无正面证据可引用。",
        ),
        (
            "出现保存成功提示",
            "轨迹中未观察到保存成功提示",
        ),
        (
            "重新打开后看到同一条笔记",
            "重新打开后页面不存在该笔记",
        ),
        (
            "列表出现《复测记录》",
            "无法观察到目标列表",
        ),
        (
            "打开后正文包含“明天带伞”",
            "未能观察到打开后的正文",
        ),
        (
            "页面显示量子结算按钮",
            "未找到该按钮",
        ),
        (
            "重新打开后看到同一条笔记",
            "未见该笔记",
        ),
        (
            "保存后出现保存反馈",
            "没有出现保存反馈",
        ),
        (
            "页面显示保存成功",
            "该检查点没有可引用的正面证据",
        ),
    ],
)
def test_negative_self_admission_summaries_are_rejected(
    condition: str, summary: str
) -> None:
    """负面自述（未出现/未观察/不存在/无正面证据等）不得计为合法证据。"""
    case = make_case([{"id": "cp_check", "when": condition}])
    data = {
        "verdict": "PASS",
        "reason": "自述看不到",
        "evidence": [
            {"checkpoint": "cp_check", "step": 1, "summary": summary}
        ],
        "missing": [],
        "issue": None,
        "ux_findings": [],
    }
    problems = evidence_reference_problems(case, data, {0, 1})
    assert problems
    joined = "\n".join(problems)
    assert "cp_check" in joined
    assert "引用自述无正面证据/检查点条件未观察到" in joined

    verdict = finalize_verdict(
        case,
        data,
        {0, 1},
        operator_finished_by="done",
        operator_summary="完成",
    )
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["evidence"] == []
    assert any(
        "cp_check" in item and "引用自述无正面证据/检查点条件未观察到" in item
        for item in verdict["missing"]
    )


def test_positive_evidence_pass_and_fail_remain_valid() -> None:
    """全部检查点有正面证据时 PASS/FAIL 行为保持不变。"""
    case = make_case(
        [
            {"id": "saved_no_error", "when": "保存后显示已保存且无报错"},
            {"id": "reopen_view", "when": "重新打开后看到同一条笔记"},
        ]
    )
    evidence = [
        {
            "checkpoint": "saved_no_error",
            "step": 1,
            "summary": "界面显示“已保存”，未出现报错",
        },
        {
            "checkpoint": "reopen_view",
            "step": 2,
            "summary": "重新打开后列表项“复测记录 明天带伞”可见",
        },
    ]
    pass_verdict = finalize_verdict(
        case,
        {
            "verdict": "PASS",
            "reason": "保存与重开均可见",
            "evidence": evidence,
            "missing": [],
            "issue": None,
            "ux_findings": [],
        },
        {0, 1, 2},
        operator_finished_by="done",
        operator_summary="完成",
    )
    assert pass_verdict["result"] == "PASS"
    assert pass_verdict["missing"] == []
    assert pass_verdict["evidence"] == evidence

    fail_verdict = finalize_verdict(
        case,
        {
            "verdict": "FAIL",
            "reason": "保存后重开显示旧内容",
            "evidence": evidence,
            "missing": [],
            "issue": {
                "category": "data_loss",
                "signature": "saved-but-reopen-old-content",
            },
            "ux_findings": [],
        },
        {0, 1, 2},
        operator_finished_by="done",
        operator_summary="完成",
    )
    assert fail_verdict["result"] == "FAIL"
    assert fail_verdict["issue"] is not None
    assert fail_verdict["missing"] == []


def test_runner_t031_like_payload_rejudges_once_then_blocks_and_report_counts(
    tmp_path: Path,
) -> None:
    """非实机证据：runner 有限重判 1 次后仍同形 → BLOCKED，写入 verdicts/report counts。"""
    judge_reply_text = json.dumps(t031_payload(), ensure_ascii=False)

    def judge(info) -> str:
        if info.index == 2:
            assert "证据引用校验未通过" in info.content
            assert "impossible_probe" in info.content
            assert "引用自述无正面证据" in info.content
            assert "不得使用“未出现/不存在/无正面证据”等负面自述" in info.content
            assert "不得编造正面证据" in info.content
            assert "必须给 BLOCKED" in info.content
            assert "写入 missing" in info.content
            assert "该检查点 id 与原因写入 missing" in info.content
            assert "不得新增操作" in info.content
        return judge_reply_text

    llm = ScriptedLLM(operator=observe_zero_to_five_operator, judge=judge)
    outcome = run_plan(
        t031_plan_path(tmp_path),
        tmp_path / "runs",
        run_id="r-t031-negative",
        max_steps=6,
        executor=FakeExecutor(),
        llm=llm,
    )
    calls = llm.judge_calls()
    assert len(calls) == 2  # 首判 + 仅 1 次有限重判
    assert len(llm.operator_calls()) == 5

    assert outcome.exit_code == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert any("impossible_probe" in item for item in verdict["missing"])
    assert any("引用自述无正面证据/检查点条件未观察到" in item for item in verdict["missing"])
    assert [e["checkpoint"] for e in verdict["evidence"]] == [
        "real_probe",
        "real_probe",
    ]

    saved = json.loads(
        (outcome.run_dir / "verdicts.json").read_text(encoding="utf-8")
    )
    assert saved["verdicts"][0]["result"] == "BLOCKED"
    assert any("impossible_probe" in item for item in saved["verdicts"][0]["missing"])

    from tapjury.report.build import build_run_report

    report = build_run_report(outcome.run_dir)
    assert report["counts"]["must_total"] == 1
    assert report["counts"]["pass"] == 0
    assert report["counts"]["fail"] == 0
    assert report["counts"]["blocked"] == 1
    assert report["counts"]["not_run"] == 0
    assert report["issues"] == []
    assert (outcome.run_dir / "report.json").exists()


def test_runner_rejudge_can_resolve_by_returning_blocked_with_missing(
    tmp_path: Path,
) -> None:
    """非实机证据：首判负面自述 PASS → 重判按提示改判 BLOCKED 并列 missing。"""

    def judge(info) -> str:
        if info.index == 1:
            return json.dumps(t031_payload(), ensure_ascii=False)
        assert "证据引用校验未通过" in info.content
        return judge_reply(
            "BLOCKED",
            "impossible_probe 指向不存在的控件，轨迹中无法观察。",
            missing=["impossible_probe：页面未出现“量子结算按钮”，无法观察"],
        )

    llm = ScriptedLLM(operator=observe_zero_to_five_operator, judge=judge)
    outcome = run_plan(
        t031_plan_path(tmp_path, name="plan-blocked.json"),
        tmp_path / "runs",
        run_id="r-t031-negative-blocked",
        max_steps=6,
        executor=FakeExecutor(),
        llm=llm,
    )
    assert len(llm.judge_calls()) == 2
    assert outcome.exit_code == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    joined = "\n".join(verdict["missing"])
    assert "impossible_probe" in joined
    assert "无法观察" in joined


@pytest.mark.parametrize(
    "summary",
    [
        "界面未渲染出量子结算按钮，该检查点无法满足。",
        "The quantum checkout button was absent from every screenshot and could not be located.",
        "该按钮在轨迹中不可见。",
        "没有正面观察。",
        "无法提供有效证据，检查点未满足。",
        "页面中缺席该控件。",
    ],
)
def test_n01_bypass_phrasings_are_rejected_under_existence_condition(
    summary: str,
) -> None:
    """T-044 N-01：存在型条件 + 换词负面自述 → 引用非法、BLOCKED、missing、issue=None。"""
    case = make_case([{"id": "impossible_probe", "when": "页面显示一个不存在的量子结算按钮"}])
    data = {
        "verdict": "PASS",
        "reason": "界面中看到目标控件",
        "evidence": [
            {"checkpoint": "impossible_probe", "step": 1, "summary": summary}
        ],
        "missing": [],
        "issue": None,
        "ux_findings": [],
    }

    problems = evidence_reference_problems(case, data, {0, 1, 2})
    assert problems
    assert any("impossible_probe" in item for item in problems)

    verdict = finalize_verdict(
        case,
        data,
        {0, 1, 2},
        operator_finished_by="done",
        operator_summary="完成",
    )
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert any("impossible_probe" in item for item in verdict["missing"])
    assert verdict["evidence"] == []


@pytest.mark.parametrize(
    ("condition", "summary"),
    [
        (
            "点击保存后不应出现错误",
            "点击保存后页面未出现报错，正常返回列表。",
        ),
        (
            "提交后不弹出错误提示",
            "提交后没有弹出错误提示，表单正常提交。",
        ),
        (
            "点击后界面不崩溃且显示成功提示",
            "点击后界面未崩溃，并显示‘保存成功’提示。",
        ),
    ],
)
def test_n01_absence_condition_positive_observation_is_accepted(
    condition: str, summary: str
) -> None:
    """T-044 N-01：缺失型条件 + 合法正面观察（未出现报错/未弹出/未崩溃）→ 不降级。"""
    case = make_case([{"id": "cp_check", "when": condition}])
    data = {
        "verdict": "PASS",
        "reason": "条件所要求的正常结果已观察到",
        "evidence": [
            {"checkpoint": "cp_check", "step": 1, "summary": summary}
        ],
        "missing": [],
        "issue": None,
        "ux_findings": [],
    }

    assert evidence_reference_problems(case, data, {0, 1}) == []
    verdict = finalize_verdict(
        case,
        data,
        {0, 1},
        operator_finished_by="done",
        operator_summary="完成",
    )
    assert verdict["result"] == "PASS"
    assert verdict["missing"] == []
    assert verdict["issue"] is None
    assert verdict["evidence"] == [
        {"checkpoint": "cp_check", "step": 1, "summary": summary}
    ]


def test_n01_t031_payload_still_blocks_with_new_phrases() -> None:
    """T-044 回归：T-031 原始 t031-rejudge 同形 payload 仍为 BLOCKED。"""
    case = make_case()
    problems = evidence_reference_problems(case, t031_payload(), T031_OBSERVED)
    assert problems
    verdict = finalize_verdict(
        case,
        t031_payload(),
        T031_OBSERVED,
        operator_finished_by="done",
        operator_summary="已创建并保存《复测记录》，正文为“明天带伞”。",
    )
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert any("impossible_probe" in item for item in verdict["missing"])
