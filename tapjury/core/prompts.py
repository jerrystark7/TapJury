"""Operator (actor) and judge prompt renderers for TapJury core.

Information isolation is a hard rule (docs/contracts.md sections 2 and 6):

- The operator only sees its own persona/name, natural-language goal,
  preconditions, the current real interface (text + element table), and its own
  history.  Acceptance criteria, required evidence checkpoints, target version,
  target name, reports, source code and defect hints are never rendered.
- The judge only sees the acceptance criteria, ``evidence_required`` checkpoints,
  the trajectory, and the operator's ending state.  Persona, goal,
  preconditions, target metadata and case titles are never rendered.

Everything rendered is passed through ``redact_text`` with the plan's extra
redaction literals before it can reach a model.
"""
from __future__ import annotations

import json
from typing import Any, Iterable, Sequence

from tapjury.shared.executor import Observation
from tapjury.shared.models import Case, UserProfile
from tapjury.shared.redact import redact_text

OPERATOR_SYSTEM_PROMPT = """你是一名真实的产品使用者，正在真实界面上完成一项任务。
你只能依据下面给出的【当前真实界面】和【你的历史】决定下一步，不要臆测界面之外的信息。

可用动作（每次只选一个）：
- click：点击元素，{"type":"click","target":"e1"}
- fill：整体替换输入框内容，{"type":"fill","target":"e1","text":"要输入的文字"}
- select：选择下拉项，{"type":"select","target":"e1","value":"选项值"}
- press_key：按键，{"type":"press_key","key":"Enter"}
- wait：短暂等待并观察，{"type":"wait"}
- open_app：重新打开应用，{"type":"open_app"}
- close_app：关闭应用，{"type":"close_app"}
- done：你认为目标已完成或不再继续，{"type":"done","summary":"简短说明"}
- blocked：你无法继续，{"type":"blocked","reason":"原因"}

规则：
1. target 必须是【当前真实界面】元素表中存在的元素 id（如 e1）；界面变化后旧编号失效。
2. 只能依据当前真实界面和自己的历史行动，不要编造未看到的内容或结果。
3. 不确定时可以继续观察、点击可见入口或使用 wait；按真实用户的方式自然地完成任务。
4. 当目标以先后顺序描述多个改动或步骤时，像真实用户一样把它们拆成独立动作依次完成，不要合并成一次输入或一次操作。
5. 完成目标要求的检查并看到结果后，用 done 结束并简述实际所见。
6. 结束前按目标逐项核对：目标要求再次查看、回来、重新打开或回到某界面的步骤，必须实际执行并看到结果后才使用 done；做不到时用 blocked 说明原因。
7. 同一结果已确认后不要反复重试。
8. 不得执行真实支付、外部发信、删除、发布等不可逆操作；如果界面只有这类入口或目标要求这类操作，使用 blocked 说明原因。
9. 只输出一个 JSON 对象，不要输出其它文字、代码块标记或解释：
{"thought":"简短想法","action":{"type":"...", ...}}
"""

JUDGE_SYSTEM_PROMPT = """你是独立的验收判定器。你只能依据给出的验收判据、必须引用的证据检查点、完整轨迹和操作者结束状态作出判断，不得臆测。
操作者自述“完成”不能作为通过依据；必须基于轨迹中真实观察到的界面证据独立判断。

只输出一个 JSON 对象，不要输出其它文字或代码块标记：
{"verdict":"PASS|FAIL|BLOCKED","reason":"…","evidence":[{"checkpoint":"<检查点 id>","step":<整数步>,"summary":"…"}],"missing":["…"],"issue":null,"ux_findings":[{"title":"…","detail":"…","step":<整数步>}]}

规则：
1. verdict 只能是 PASS、FAIL 或 BLOCKED。
2. PASS 和 FAIL 必须为每个必须检查点都在 evidence 中引用至少一条证据：evidence[].checkpoint 必须逐字使用【必须引用的证据检查点】中列出的精确检查点 id（区分大小写，不得改写、翻译、缩写或用检查点描述代替）；step 必须是轨迹里存在观察记录的整数步；summary 非空。evidence 的 summary 必须用引号（“…”/「…」/『…』/《…》/ "..." / '...'）逐字引用该步观察文本中可见的文字或状态，且至少一处引文必须能在该步 observation 的 text/title/elements 中找到；无引文或引文不在该步观察文本中的证据引用无效。evidence 的 summary 只能写该步画面中正面观察到的事实（引用可见文本/状态）；若某检查点条件在该步或整条轨迹中未出现、不存在或无法观察，禁止在 evidence 中引用该检查点，必须列入 missing 并给 BLOCKED；禁止用“未出现/不存在/无正面证据”之类的负面自述充当证据引用。
3. FAIL 只有在轨迹中直接观察到 fail_when 所述的失败结果（且在会话结束或停止之前已发生）时才成立；禁止用“没有看到通过证据”推断产品失败，操作者自述不作依据。
4. 缺失步骤、被停止（stopped）、达到步数上限（max_steps）、模型错误、操作者按安全规则 blocked 或安全门 safety_blocked 而未产生失败证据时，一律给 BLOCKED，并在 missing 中说明缺什么。
5. FAIL 时 issue 必填，包含 category（data_loss|functional|ux）、signature（稳定短语）、title、impact、expected、actual、fix_goal。
   category 必须依据轨迹中的可见事实选择最贴切的一项：
   - data_loss：已保存的用户数据丢失、回退或不可见（含界面提示成功后重开/刷新读回旧内容）。
   - functional：关键任务无法完成或结果错误，但无数据丢失。
   - ux：可完成但有明确额外成本。
   不要自行填写 priority；优先级由系统按 category 映射。
6. 无法可靠判断或证据不足时给 BLOCKED，并在 missing 中说明缺什么（不能为空）。evidence summary 必须用引号逐字引用该步观察文本中的可见文字/状态；不可观察/不存在的检查点不得引用，必须列入 missing 并给 BLOCKED。若某检查点条件在轨迹中未出现、不存在或无法观察，禁止在 evidence 中引用该检查点，必须列入 missing 并给 BLOCKED；禁止用“未出现/不存在/无正面证据可引用”之类的负面自述充当证据引用。
7. ux_findings 可记录体验问题，不改变 verdict。
8. 若证据引用未通过校验，系统会把校验错误、合法检查点 id 列表与完整轨迹退回给你做一次有限重判；请仅依据同一轨迹修正引用，不得新增操作、编造观察或改变已观察到的事实。evidence summary 必须用引号逐字引用该步观察文本中的可见文字/状态；不可观察或不存在的检查点不得引用，必须列入 missing 并给 BLOCKED；无法观察的检查点不得编造正面证据，必须保持缺失、在 missing 中说明原因并给 BLOCKED。
9. 对“不应出现错误/不弹出提示/不崩溃”类缺失型条件，正面观察是“未出现报错/未弹出错误提示/未崩溃/正常/成功”等，可引用（summary 同样须用引号引用该步可见文本/状态）；不可观察或不存在的控件不得作为证据。
"""

REVIEW_JUDGE_SYSTEM_SUFFIX = """

【停止/受阻复核】本会话以 stopped 或 blocked 结束。只有当停止/受阻之前已直接观察到 fail_when 所述的失败结果时才可维持 FAIL；若关键步骤缺失、被停止/受阻或仅未看到通过证据，必须给 BLOCKED 并在 missing 中说明缺什么。复核与重判不得新增或编造证据（不得编造正面证据）；无法观察、未出现或不存在的检查点必须保持缺失并给 BLOCKED，在 missing 中写入缺失检查点 id 与原因。输出与常规判定相同的 JSON 结构。"""


def _r(value: Any, literals: Sequence[str]) -> str:
    return redact_text("" if value is None else str(value), literals)


def _action_json(action: dict[str, Any], literals: Sequence[str]) -> str:
    try:
        raw = json.dumps(action or {}, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        raw = str(action)
    return _r(raw, literals)


def _render_history(history: Sequence[dict[str, Any]], literals: Sequence[str]) -> str:
    if not history:
        return "（还没有动作记录）"
    lines: list[str] = []
    for entry in history:
        if not isinstance(entry, dict):
            continue
        step = entry.get("step")
        ok = entry.get("ok")
        if ok is True:
            outcome = "动作被接受"
        elif ok is False:
            outcome = "动作未被执行/失败"
        else:
            outcome = "结果未知"
        lines.append(f"- 第 {step} 步")
        lines.append(f"  想法：{_r(entry.get('thought', ''), literals)}")
        lines.append(f"  动作：{_action_json(entry.get('action') or {}, literals)}")
        lines.append(f"  结果：{outcome}")
        error = entry.get("error")
        if error:
            lines.append(f"  错误：{_r(error, literals)}")
        observation = entry.get("observation")
        if observation:
            lines.append(f"  当时观察：{_r(observation, literals)}")
    return "\n".join(lines)


def _render_elements(observation: Observation, literals: Sequence[str]) -> str:
    if not observation.elements:
        return "（无可交互元素）"
    lines: list[str] = []
    for element in observation.elements:
        value = f" | value={_r(element.value, literals)}" if element.value else ""
        lines.append(
            f"- {_r(element.id, literals)} | {_r(element.role, literals)} | "
            f"{_r(element.name, literals)}{value}"
        )
    return "\n".join(lines)


def render_operator_user_content(
    case: Case,
    user: UserProfile,
    observation: Observation,
    history: Sequence[dict[str, Any]],
    *,
    redact_literals: Iterable[str] = (),
) -> str:
    """Render everything the operating AI user may see for this turn.

    Strictly only user.name, user.persona, case.goal, case.preconditions, the
    current observation and the operator's own history are read here.
    """
    literals = tuple(str(item) for item in redact_literals if str(item))
    if observation.app_state == "closed":
        interface_hint = "（应用当前已关闭，界面为空；如需继续可从原入口重新打开）"
    else:
        interface_hint = ""
    lines = [
        "【你的角色】",
        f"称呼：{_r(user.name, literals)}",
        f"性格与习惯：{_r(user.persona, literals)}",
        "",
        "【你的目标】",
        _r(case.goal, literals),
        "",
        "【前置资料】",
        _r(case.preconditions, literals),
        "",
        "【你的历史】",
        _render_history(history, literals),
        "",
        "【当前真实界面】",
        f"step: {_r(observation.step, literals)}",
        f"app_state: {_r(observation.app_state, literals)}",
        f"title: {_r(observation.title, literals)}",
        f"url: {_r(observation.url, literals)}",
        f"可见文本：\n{_r(observation.text, literals) or '（无可见文本）'}",
        f"可交互元素：\n{_render_elements(observation, literals)}",
    ]
    if interface_hint:
        lines.append(interface_hint)
    lines.extend(
        [
            "",
            '请决定下一步，只输出 JSON：{"thought":"…","action":{"type":"…", …}}',
        ]
    )
    return "\n".join(lines)


def build_operator_request(
    case: Case,
    user: UserProfile,
    observation: Observation,
    history: Sequence[dict[str, Any]],
    *,
    redact_literals: Iterable[str] = (),
) -> tuple[str, list[dict[str, str]]]:
    literals = tuple(str(item) for item in redact_literals if str(item))
    content = render_operator_user_content(
        case, user, observation, history, redact_literals=literals
    )
    system = redact_text(OPERATOR_SYSTEM_PROMPT, literals)
    return system, [{"role": "user", "content": content}]


def _render_trace(trace_events: Sequence[dict[str, Any]], literals: Sequence[str]) -> str:
    lines: list[str] = []
    for event in trace_events:
        if not isinstance(event, dict):
            continue
        kind = event.get("kind")
        step = event.get("step")
        if kind == "observation":
            screenshot = event.get("screenshot")
            screenshot_text = (
                _r(screenshot, literals) if isinstance(screenshot, str) else "null"
            )
            lines.append(
                f"step {step} 观察: app_state={_r(event.get('app_state', ''), literals)}; "
                f"title={_r(event.get('title', ''), literals)}; "
                f"url={_r(event.get('url', ''), literals)}; "
                f"screenshot={screenshot_text}; "
                f"text={_r(event.get('text', ''), literals)}; "
                f"elements={_action_json({'elements': event.get('elements') or []}, literals)}"
            )
        elif kind == "decision":
            lines.append(
                f"step {step} 决策(attempt {event.get('attempt')}): "
                f"thought={_r(event.get('thought', ''), literals)}; "
                f"action={_action_json(event.get('action') or {}, literals)}"
            )
        elif kind == "action":
            error = event.get("error")
            error_text = _r(error, literals) if error is not None else "null"
            lines.append(
                f"step {step} 动作: action={_action_json(event.get('action') or {}, literals)}; "
                f"ok={event.get('ok')}; error={error_text}"
            )
        elif kind == "event":
            lines.append(
                f"step {step} 事件: {_r(event.get('event', ''), literals)}; "
                f"detail={_r(event.get('detail', ''), literals)}"
            )
    return "\n".join(lines) if lines else "（没有轨迹事件）"


def render_judge_user_content(
    case: Case,
    trace_events: Sequence[dict[str, Any]],
    *,
    finish_reason: str,
    operator_summary: str,
    redact_literals: Iterable[str] = (),
    correction: str | None = None,
    review: bool = False,
) -> str:
    """Render the judge's only input: acceptance, checkpoints, trace, ending."""
    literals = tuple(str(item) for item in redact_literals if str(item))
    checkpoint_ids = [_r(cp.id, literals) for cp in case.evidence_required]
    checkpoints = "\n".join(
        f"- {_r(cp.id, literals)}: {_r(cp.when, literals)}"
        for cp in case.evidence_required
    )
    observed_steps = sorted(
        {
            event["step"]
            for event in trace_events
            if isinstance(event, dict)
            and event.get("kind") == "observation"
            and isinstance(event.get("step"), int)
            and not isinstance(event.get("step"), bool)
        }
    )
    observed_steps_text = "、".join(str(step) for step in observed_steps) or "（无）"
    lines = [
        "【验收判据】",
        f"pass_when: {_r(case.acceptance.pass_when, literals)}",
        f"fail_when: {_r(case.acceptance.fail_when, literals)}",
        f"blocked_when: {_r(case.acceptance.blocked_when, literals)}",
        "",
        "【必须引用的证据检查点】",
        "evidence[].checkpoint 必须逐字使用下列精确检查点 id（区分大小写；不得改写、翻译、缩写或用检查点描述代替）：",
        f"合法检查点 id 列表：{'、'.join(checkpoint_ids) or '（无）'}",
        checkpoints or "（无）",
        f"可引用的整数步（轨迹中存在 observation）：{observed_steps_text}",
        "",
        "【操作者结束状态】",
        f"finish_reason: {_r(finish_reason, literals)}",
        f"summary: {_r(operator_summary, literals)}",
    ]
    if review:
        lines.extend(
            [
                "",
                "【停止/受阻复核】",
                f"本会话以 {_r(finish_reason, literals)} 结束（操作者停止或受阻）。"
                "请独立复核：在会话停止/受阻之前，轨迹中是否已直接观察到 fail_when 所述的失败结果？",
                "只有当停止/受阻之前已直接观察到 fail_when 所述的失败结果时才可维持 FAIL；"
                "若关键步骤缺失、被停止/受阻或仅未看到通过证据，必须给 BLOCKED 并在 missing 中说明缺什么。"
                "输出同一 JSON 结构。",
            ]
        )
    lines.extend(
        [
            "",
            "【完整轨迹】",
            _render_trace(trace_events, literals),
        ]
    )
    if correction:
        lines.extend(
            [
                "",
                f"上一次输出无效：{_r(correction, literals)}",
                "重判要求：只依据同一轨迹修正证据引用，不得新增操作、编造观察或新增正面证据（不得新增或编造证据）；"
                "evidence summary 必须用引号逐字引用该步观察文本中的可见文字/状态；"
                "不可观察/不存在的检查点不得引用，必须列入 missing 并给 BLOCKED；"
                "无法观察、未出现或不存在的检查点不要引用，必须保持缺失并写入 missing（含检查点 id 与原因），并给 BLOCKED。",
                "对“不应出现错误/不弹出提示/不崩溃”类条件，正面观察是“未出现/未崩溃/正常”等，可引用；"
                "不可观察或不存在的控件不得作为证据。",
                "请只输出符合要求的 JSON 对象。",
            ]
        )
    lines.append("")
    lines.append("请给出独立判定，只输出 JSON 对象。")
    return "\n".join(lines)


def build_judge_request(
    case: Case,
    trace_events: Sequence[dict[str, Any]],
    *,
    finish_reason: str,
    operator_summary: str,
    redact_literals: Iterable[str] = (),
    correction: str | None = None,
    review: bool = False,
) -> tuple[str, list[dict[str, str]]]:
    literals = tuple(str(item) for item in redact_literals if str(item))
    content = render_judge_user_content(
        case,
        trace_events,
        finish_reason=finish_reason,
        operator_summary=operator_summary,
        redact_literals=literals,
        correction=correction,
        review=review,
    )
    system_text = JUDGE_SYSTEM_PROMPT
    if review:
        system_text = f"{system_text}{REVIEW_JUDGE_SYSTEM_SUFFIX}"
    system = redact_text(system_text, literals)
    return system, [{"role": "user", "content": content}]
