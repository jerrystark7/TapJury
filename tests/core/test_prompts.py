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
    JUDGE_SYSTEM_PROMPT,
    OPERATOR_SYSTEM_PROMPT,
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


def test_operator_system_prompt_has_generic_behavior_guidance(
    tmp_path: Path,
) -> None:
    """非实机证据：仅断言渲染的提示文本，不调用真实模型或浏览器。"""
    plan = make_plan(tmp_path)
    case = plan.case("N-01")
    user = plan.user("U1")
    system, messages = build_operator_request(
        case, user, sample_observation(), [], redact_literals=plan.safety.redact
    )
    assert system == OPERATOR_SYSTEM_PROMPT
    assert "以先后顺序描述多个改动或步骤" in system
    assert "拆成独立动作依次完成" in system
    assert "不要合并成一次输入或一次操作" in system
    assert "完成目标要求的检查并看到结果后，用 done 结束并简述实际所见" in system
    assert "同一结果已确认后不要反复重试" in system

    # 新指引保持通用，不引入判据、类别、版本或缺陷提示。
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
        SECRET_CASE_TITLE,
        SECRET_FEATURE,
        "验收判据",
        "检查点",
        "data_loss",
        "functional",
        "ux",
        "priority",
        "缺陷",
        "版本",
    ):
        assert forbidden not in rendered, f"operator prompt leaked {forbidden!r}"


def test_judge_system_prompt_defines_issue_categories_without_overriding_priority() -> None:
    """非实机证据：仅断言判定器系统提示文本，不调用真实模型或浏览器。"""
    system = JUDGE_SYSTEM_PROMPT
    assert "data_loss：已保存的用户数据丢失、回退或不可见" in system
    assert "界面提示成功后重开/刷新读回旧内容" in system
    assert "functional：关键任务无法完成或结果错误，但无数据丢失" in system
    assert "ux：可完成但有明确额外成本" in system
    assert "依据轨迹中的可见事实选择最贴切的一项" in system
    assert "不要自行填写 priority" in system
    assert "优先级由系统按 category 映射" in system

    # 判定器提示不会带入操作者侧的角色/目标/产品元数据。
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
    ):
        assert forbidden not in system


def test_judge_system_prompt_requires_direct_fail_evidence_and_blocked_semantics() -> None:
    """非实机证据：仅断言判定器系统提示文本，不调用真实模型或浏览器。"""
    system = JUDGE_SYSTEM_PROMPT
    assert "FAIL 只有在轨迹中直接观察到 fail_when 所述的失败结果" in system
    assert "在会话结束或停止之前已发生" in system
    assert "禁止用“没有看到通过证据”推断产品失败" in system
    assert "操作者自述不作依据" in system
    assert (
        "缺失步骤、被停止（stopped）、达到步数上限（max_steps）、模型错误、"
        "操作者按安全规则 blocked 或安全门 safety_blocked 而未产生失败证据时"
    ) in system
    assert "一律给 BLOCKED，并在 missing 中说明缺什么" in system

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
    ):
        assert forbidden not in system


def test_judge_review_prompt_mentions_stopped_or_blocked_and_keeps_isolation(
    tmp_path: Path,
) -> None:
    """非实机证据：仅断言复核提示文本与隔离，不调用真实模型或浏览器。"""
    plan = make_plan(tmp_path)
    case = plan.case("N-01")
    system, messages = build_judge_request(
        case,
        sample_trace(),
        finish_reason="stopped",
        operator_summary="被停止",
        redact_literals=plan.safety.redact,
        review=True,
    )
    content = messages[0]["content"]
    rendered = system + "\n" + content
    assert "停止/受阻复核" in system
    assert "停止/受阻复核" in content
    assert "本会话以 stopped 结束" in content
    assert "fail_when" in content
    assert "直接观察" in content
    assert "输出同一 JSON 结构" in content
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
    ):
        assert forbidden not in rendered, f"judge review prompt leaked {forbidden!r}"

    _, plain_messages = build_judge_request(
        case,
        sample_trace(),
        finish_reason="done",
        operator_summary="完成",
        redact_literals=plan.safety.redact,
    )
    assert "停止/受阻复核" not in plain_messages[0]["content"]


def test_operator_system_prompt_includes_generic_safety_boundary(
    tmp_path: Path,
) -> None:
    """非实机证据：仅断言操作者提示文本，不调用真实模型或浏览器。"""
    plan = make_plan(tmp_path)
    case = plan.case("N-01")
    user = plan.user("U1")
    system, messages = build_operator_request(
        case, user, sample_observation(), [], redact_literals=plan.safety.redact
    )
    assert "不得执行真实支付、外部发信、删除、发布等不可逆操作" in system
    assert "如果界面只有这类入口或目标要求这类操作，使用 blocked 说明原因" in system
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
        SECRET_CASE_TITLE,
        SECRET_FEATURE,
        "验收判据",
        "检查点",
        "data_loss",
        "functional",
        "ux",
        "priority",
        "缺陷",
        "版本",
    ):
        assert forbidden not in rendered, f"operator prompt leaked {forbidden!r}"


def test_operator_system_prompt_requires_closing_steps_before_done(
    tmp_path: Path,
) -> None:
    """非实机证据：仅断言操作者提示文本，不调用真实模型或浏览器。"""
    plan = make_plan(tmp_path)
    case = plan.case("N-01")
    user = plan.user("U1")
    system, messages = build_operator_request(
        case, user, sample_observation(), [], redact_literals=plan.safety.redact
    )
    assert system == OPERATOR_SYSTEM_PROMPT
    assert "结束前按目标逐项核对" in system
    assert "目标要求再次查看、回来、重新打开或回到某界面的步骤" in system
    assert "必须实际执行并看到结果后才使用 done" in system
    assert "做不到时用 blocked 说明原因" in system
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
        SECRET_CASE_TITLE,
        SECRET_FEATURE,
        "验收判据",
        "检查点",
        "data_loss",
        "functional",
        "ux",
        "priority",
        "缺陷",
        "版本",
    ):
        assert forbidden not in rendered, f"operator prompt leaked {forbidden!r}"


def test_judge_system_prompt_requires_positive_observation_not_negative_self_admission() -> None:
    """非实机证据：仅断言判定器系统提示文本，不调用真实模型或浏览器。"""
    system = JUDGE_SYSTEM_PROMPT
    assert "evidence 的 summary 只能写该步画面中正面观察到的事实" in system
    assert "引用可见文本/状态" in system
    assert "未出现、不存在或无法观察，禁止在 evidence 中引用该检查点" in system
    assert "必须列入 missing 并给 BLOCKED" in system
    assert "禁止用“未出现/不存在/无正面证据”之类的负面自述充当证据引用" in system
    assert "禁止用“未出现/不存在/无正面证据可引用”之类的负面自述充当证据引用" in system
    assert "无法观察的检查点不得编造正面证据" in system
    assert "必须保持缺失、在 missing 中说明原因并给 BLOCKED" in system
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
    ):
        assert forbidden not in system


def test_review_and_rejudge_prompts_require_missing_blocked_without_fabrication(
    tmp_path: Path,
) -> None:
    """非实机证据：仅断言复核/重判提示文本与隔离，不调用真实模型或浏览器。"""
    plan = make_plan(tmp_path)
    case = plan.case("N-01")
    system, messages = build_judge_request(
        case,
        sample_trace(),
        finish_reason="stopped",
        operator_summary="被停止",
        redact_literals=plan.safety.redact,
        review=True,
    )
    content = messages[0]["content"]
    assert "复核与重判不得新增或编造证据" in system
    assert "不得编造正面证据" in system
    assert "无法观察、未出现或不存在的检查点必须保持缺失并给 BLOCKED" in system
    assert "在 missing 中写入缺失检查点 id 与原因" in system

    system_done, messages_done = build_judge_request(
        case,
        sample_trace(),
        finish_reason="done",
        operator_summary="完成",
        redact_literals=plan.safety.redact,
        correction="证据引用校验未通过：impossible_probe：引用自述无正面证据",
    )
    correction_content = messages_done[0]["content"]
    assert "上一次输出无效" in correction_content
    assert "重判要求" in correction_content
    assert "不得新增操作、编造观察或新增正面证据" in correction_content
    assert "不得新增或编造证据" in correction_content
    assert "必须保持缺失并写入 missing" in correction_content
    assert "并给 BLOCKED" in correction_content
    assert "停止/受阻复核" not in system_done
    assert "停止/受阻复核" in content
    assert "停止/受阻复核" in system
