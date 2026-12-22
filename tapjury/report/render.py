"""Markdown rendering for TapJury reports.

The document structure follows ``docs/product/report.md``:

- title and scope line, front-screen summary and counts
- ``01 优化清单`` (checkboxes ``- [ ]`` / ``- [x]`` + issue details + UX observations)
- ``02 需要补测``
- ``03 逐项结果`` (FAIL -> BLOCKED -> NOT_RUN -> PASS)
- ``04 探索与待确认范围``
- ``05 运行与证据索引``
- ``06 复测历史`` (plus side-by-side retest comparison when present)

Every dynamic, app/model-sourced string is escaped before being embedded so
untrusted content cannot inject HTML tags, links, headings, lists, tables or
code fences. Relative local links are used for evidence, traces and
``report.json``. No screenshot is ever fabricated for unmeasured cases.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from tapjury.report.identity import identity_fields

CATEGORY_LABELS = {
    "data_loss": "数据丢失",
    "functional": "功能失败",
    "ux": "体验问题",
}
PLATFORM_LABELS = {
    "web": "Web / 真实 Chrome",
    "desktop": "桌面原生应用",
    "android": "Android",
    "ios": "iOS",
}
PLATFORM_SCOPE_LABELS = {
    "web": "Web",
    "desktop": "桌面",
    "android": "Android",
    "ios": "iOS",
}
PLATFORM_SUPPORT_LABELS = {
    "web": "Web / 真实 Chrome",
    "desktop": "桌面原生应用",
    "android": "Android 真机",
    "ios": "iOS 真机",
}
PLATFORM_SUPPORT_KEYS = ("web", "desktop", "android", "ios")
ISSUE_STATUS_LABELS = {
    "open": "待复测",
    "still_failing": "仍失败",
    "verified_resolved": "已验证解决",
    "unverified": "修复效果未确认",
}
COMPARISON_STATUS_LABELS = {
    "verified_resolved": "已验证解决",
    "still_failing": "仍失败",
    "unverified": "修复效果未确认（保留前次失败）",
}
RESULT_ORDER = {"FAIL": 0, "BLOCKED": 1, "NOT_RUN": 2, "PASS": 3}
PRIORITY_ORDER = {"P0": 0, "P1": 1, "P2": 2}

_PLACEHOLDER_RE = re.compile(r"\[redacted(?:-[a-z]+)?\]")
_LONE_UNDERSCORE_RE = re.compile(r"(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])")


def _escape_common(text: str, *, escape_emphasis: bool = True) -> str:
    text = "" if text is None else str(text)
    text = " ".join(text.split())
    if not text:
        return ""

    saved: list[str] = []

    def _protect(match: re.Match[str]) -> str:
        saved.append(match.group(0))
        return f"\ue000{len(saved) - 1}\ue001"

    text = _PLACEHOLDER_RE.sub(_protect, text)
    starts_unordered = bool(re.match(r"^[-+](?:\s|$)", text))
    starts_rule = bool(re.match(r"^(?:-{3,}|\+{3,}|_{3,})(?:\s|$)", text))
    starts_ordered = bool(re.match(r"^\d+\.(?:\s|$)", text))
    starts_setext = bool(re.match(r"^=+(?:\s|$)", text))

    mapping = {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        "\\": "&#92;",
        "`": "&#96;",
        "[": "&#91;",
        "]": "&#93;",
        "(": "&#40;",
        ")": "&#41;",
        "|": "&#124;",
        "~": "&#126;",
        "$": "&#36;",
        "#": "&#35;",
        "!": "&#33;",
    }
    if escape_emphasis:
        mapping["*"] = "&#42;"
    text = text.translate(str.maketrans(mapping))
    text = _LONE_UNDERSCORE_RE.sub("&#95;", text)
    # Neutralize scheme markers last; entities introduced above are not re-scanned.
    text = text.replace("://", "&#58;//")
    # Text fields can appear on their own line (e.g. the front-screen impact):
    # defuse Markdown block/list/setext markers at the very start of the text.
    if (starts_unordered or starts_rule) and text[:1] in ("-", "+"):
        text = ("&#45;" if text[0] == "-" else "&#43;") + text[1:]
    elif starts_rule and text[:1] == "_":
        text = "&#95;" + text[1:]
    elif starts_ordered:
        match = re.match(r"^(\d+)\.", text)
        if match:
            text = f"{match.group(1)}&#46;{text[match.end():]}"
    elif starts_setext and text[:1] == "=":
        text = "&#61;" + text[1:]

    for index, original in enumerate(saved):
        text = text.replace(f"\ue000{index}\ue001", original)
    return text


def md_text(value: Any) -> str:
    """Escape untrusted app/model/plan text for inline Markdown."""
    return _escape_common(value, escape_emphasis=True)


def md_id(value: Any) -> str:
    """Escape identifiers/labels while keeping intraword underscores readable."""
    return _escape_common(value, escape_emphasis=False)


def md_code(value: Any) -> str:
    """Render a value as an inline code span (for URLs/entries)."""
    text = " ".join(str(value or "").split())
    if not text:
        return "`（未记录）`"
    # Keep raw HTML tags out of the Markdown source even inside a code span.
    text = text.replace("<", "&lt;").replace(">", "&gt;")
    max_run = max((len(m.group(0)) for m in re.finditer(r"`+", text)), default=0)
    fence = "`" * (max_run + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _safe_link_target(rel: Any) -> str | None:
    if not isinstance(rel, str):
        return None
    raw = rel.strip()
    if not raw or raw.startswith("/") or "://" in raw or "\\" in raw:
        return None
    if any(part in ("", ".", "..") for part in raw.split("/")):
        return None
    if any(ch in raw for ch in ("\x00", "\n", "\r")):
        return None
    return quote(raw, safe="/._-~")


def md_link(label: str, rel: str) -> str:
    target = _safe_link_target(rel)
    if target is None:
        return md_id(label)
    return f"[{md_id(label)}]({target})"


def _offset_label(offset_s: Any, step: Any) -> str:
    if isinstance(offset_s, (int, float)) and not isinstance(offset_s, bool):
        seconds = float(offset_s)
        sign = "+" if seconds >= 0 else "-"
        absolute = abs(seconds)
        if abs(absolute - round(absolute)) < 1e-9:
            return f"{sign}{int(round(absolute)):02d}s"
        return f"{sign}{absolute:04.1f}s"
    return "时间未知"


def _evidence_ref(evidence_id: Any, evidence_by_id: dict[str, dict[str, Any]]) -> str:
    eid = str(evidence_id)
    evidence = evidence_by_id.get(eid)
    label = md_id(eid)
    if evidence and isinstance(evidence.get("path"), str) and evidence.get("path"):
        target = _safe_link_target(evidence["path"])
        if target is not None:
            return f"[{label}]({target})"
    if evidence is not None:
        return f"{label}（证据不可用）"
    return label


def _trace_ref(
    case_id: Any, trace_rel: Any, sessions_by_case: dict[str, dict[str, Any]]
) -> str:
    cid = str(case_id)
    available = (
        isinstance(trace_rel, str)
        and bool(trace_rel)
        and cid in sessions_by_case
        and sessions_by_case[cid].get("trace") == trace_rel
    )
    if available:
        return md_link(trace_rel, trace_rel)
    return "无轨迹文件"


def _user_label(record: Any) -> str:
    """Render *短名（角色，编号）* with the numbered identity kept explicit."""
    if not isinstance(record, dict):
        return ""
    uid = str(record.get("user_id") or "").strip()
    short, role = identity_fields(record)
    if not short:
        short = str(record.get("user_name") or "").strip()
    if not short and not uid:
        return ""
    short_text = md_text(short) if short else ""
    role_text = md_text(role) if role else ""
    id_text = md_id(uid) if uid else ""
    if short_text and role_text and id_text:
        return f"{short_text}（{role_text}，{id_text}）"
    if short_text and id_text:
        return f"{short_text}（{id_text}）"
    if short_text and role_text:
        return f"{short_text}（{role_text}）"
    return short_text or role_text or id_text


def _user_label_for_id(user_id: Any, cases_by_id: dict[str, dict[str, Any]]) -> str:
    uid = str(user_id or "").strip()
    if not uid:
        return ""
    for case in cases_by_id.values():
        if str(case.get("user_id") or "").strip() == uid:
            return _user_label(case)
    return _user_label({"user_id": uid})


def _session_user_label(
    session: dict[str, Any], cases_by_id: dict[str, dict[str, Any]]
) -> str:
    raw_name = session.get("user_name")
    short_name = session.get("user_short_name")
    if (isinstance(raw_name, str) and raw_name.strip()) or (
        isinstance(short_name, str) and short_name.strip()
    ):
        return _user_label(session)
    case = cases_by_id.get(str(session.get("case_id") or ""))
    if isinstance(case, dict):
        return _user_label(case)
    return _user_label(session)


def _case_label(case_id: Any, cases_by_id: dict[str, dict[str, Any]]) -> str:
    cid = str(case_id)
    case = cases_by_id.get(cid)
    if not case:
        return md_id(cid)
    user_label = _user_label(case)
    result_label = md_id(case.get("result") or "")
    if user_label:
        return f"{md_id(cid)}（{user_label}，{result_label}）"
    return f"{md_id(cid)}（{result_label}）"


def render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    add = lines.append

    product = report.get("product") if isinstance(report.get("product"), dict) else {}
    run_info = report.get("run") if isinstance(report.get("run"), dict) else {}
    scope = report.get("scope") if isinstance(report.get("scope"), dict) else {}
    counts = report.get("counts") if isinstance(report.get("counts"), dict) else {}
    cases = [c for c in report.get("cases") or [] if isinstance(c, dict)]
    issues = [i for i in report.get("issues") or [] if isinstance(i, dict)]
    ux_findings = [u for u in report.get("ux_findings") or [] if isinstance(u, dict)]
    evidence = [e for e in report.get("evidence") or [] if isinstance(e, dict)]
    evidence_by_id = {
        str(e.get("id")): e for e in evidence if e.get("id") is not None
    }
    sessions = [s for s in report.get("sessions") or [] if isinstance(s, dict)]
    sessions_by_case = {
        str(s.get("case_id")): s for s in sessions if s.get("case_id") is not None
    }
    cases_by_id = {
        str(c.get("case_id")): c for c in cases if c.get("case_id") is not None
    }
    needs_retest = report.get("needs_retest") if isinstance(report.get("needs_retest"), dict) else {}
    blocked = [b for b in needs_retest.get("blocked") or [] if isinstance(b, dict)]
    not_run = [n for n in needs_retest.get("not_run") or [] if isinstance(n, dict)]
    platform_support = report.get("platform_support") if isinstance(report.get("platform_support"), dict) else {}
    feature_coverage = [f for f in report.get("feature_coverage") or [] if isinstance(f, dict)]
    explore = [e for e in scope.get("explore") or [] if isinstance(e, dict)]
    explore_findings = [f for f in report.get("explore_findings") or [] if isinstance(f, dict)]
    explore_findings_by_case = {
        str(f.get("case_id")): f for f in explore_findings if f.get("case_id") is not None
    }
    safety = report.get("safety") if isinstance(report.get("safety"), dict) else {}
    comparison = report.get("comparison")
    comparison_context = (
        report.get("comparison_context")
        if isinstance(report.get("comparison_context"), dict)
        else {}
    )
    retest_of = report.get("retest_of")

    run_id = report.get("run_id") or ""
    report_id = report.get("report_id") or ""
    product_name = product.get("name") or ""
    product_version = product.get("version") or ""
    platform = str(product.get("platform") or "web")
    environment = product.get("environment") or "local"
    entry = product.get("entry") or ""

    must_total = int(counts.get("must_total") or 0)
    attempted = int(counts.get("attempted") or 0)
    conclusive = int(counts.get("conclusive") or 0)
    pass_count = int(counts.get("pass") or 0)
    fail_count = int(counts.get("fail") or 0)
    blocked_count = int(counts.get("blocked") or 0)
    not_run_count = int(counts.get("not_run") or 0)
    gaps = blocked_count + not_run_count

    # --- Title and scope line -------------------------------------------------
    features: list[str] = []
    for case in cases:
        feature = str(case.get("feature") or "")
        if feature and feature not in features:
            features.append(feature)
    for coverage in feature_coverage:
        feature = str(coverage.get("feature") or "")
        if feature and feature not in features:
            features.append(feature)
    feature_label = "、".join(md_text(item) for item in features) if features else "未选择必测任务"
    add(f"# TapJury / {md_text(product_name)} / {feature_label}")
    add("")
    user_ids = _dedupe_preserve([str(c.get("user_id") or "") for c in cases if c.get("user_id")])
    platform_label = PLATFORM_LABELS.get(platform, platform)
    add(
        f"版本 {md_text(product_version)} · 试用 {md_id(run_id)} · "
        f"{md_text(platform_label)} · {len(user_ids)} 名独立用户"
    )
    env_label = "本地测试资料" if environment == "local" else f"环境：{md_text(environment)}"
    add(f"{env_label} · 证据已脱敏 · [读取 JSON](report.json)")
    runtime = report.get("runtime") if isinstance(report.get("runtime"), dict) else {}
    executor = str(runtime.get("executor") or "local-chrome").strip()
    if "cloud" in executor.lower() or "云" in executor:
        location_label = "隔离云浏览器"
    else:
        location_label = "本地隔离 Chrome"
    raw_model_mode = runtime.get("model_mode")
    if raw_model_mode == "deepseek":
        mode_label = "DeepSeek"
    elif raw_model_mode == "deepseek+jev":
        mode_label = "DeepSeek + Jev"
    elif isinstance(raw_model_mode, str) and raw_model_mode.strip():
        mode_label = md_text(raw_model_mode.strip())
    else:
        mode_label = "模型模式未记录"
    add(f"实际模式与执行位置：{location_label} · {mode_label}")
    add("")

    # --- Front-screen summary -------------------------------------------------
    if must_total == 0:
        add("尚未选择必测任务。请确认至少一个可观察的目标，才能判断覆盖情况。")
    elif issues:
        top = issues[0]
        add(f"先修 {len(issues)} 项 · {md_text(top.get('title') or '')}")
        if top.get("impact"):
            add(md_text(top.get("impact")))
        if gaps:
            add(f"另有 {gaps} 项未验证或未开始，见 02 需要补测。")
    elif fail_count == 0 and gaps > 0:
        add(
            f"已验证的 {conclusive} 项未发现问题。另 {gaps} 项未验证，"
            "暂时不能确认目标是否达成。"
        )
    elif fail_count == 0:
        add(
            f"{pass_count}/{must_total} 项必测通过。本轮未发现确认缺陷。查看每项的读回证据。"
        )
    else:
        add(
            f"本轮有 {fail_count} 项 FAIL，但缺少可聚合的问题记录，请检查 verdicts.json。"
        )
    add("")

    if must_total > 0:
        add(
            f"必测 {must_total} · 已尝试 {attempted}/{must_total} · "
            f"有确定结论 {conclusive}/{must_total} · 通过 {pass_count}/{must_total}"
        )
    else:
        add("必测 0 · 已尝试 0/0 · 有确定结论 0/0 · 尚未选择必测任务")
    add(
        f"PASS {pass_count} · FAIL {fail_count} · BLOCKED {blocked_count} · NOT_RUN {not_run_count}"
    )
    untested_scope = [
        PLATFORM_SCOPE_LABELS.get(key, key)
        for key in PLATFORM_SUPPORT_KEYS
        if platform_support.get(key) != "tested_in_this_run"
    ]
    scope_bits = [f"探索未选：{len(explore)} 项（不计入必测）"]
    if untested_scope:
        scope_bits.append(" / ".join(untested_scope) + " 本轮范围外，均未验证")
    add(" · ".join(scope_bits))
    add("")

    # --- Feature coverage (explicit denominator) -----------------------------
    add("### 功能覆盖")
    if feature_coverage:
        add(
            f"分母：本轮必测任务，共 {must_total} 项；各功能的分母为该功能下的必测任务数"
            "（feature_coverage[].must_total）；每个 case_id 只计一次，重试不重复计数；"
            "探索任务不计入。"
        )
        add("")
        add("| 功能 | 必测（分母） | PASS | FAIL | BLOCKED | NOT_RUN |")
        add("| --- | --- | --- | --- | --- | --- |")
        for coverage in feature_coverage:
            add(
                f"| {md_text(coverage.get('feature') or '')} | {coverage.get('must_total', 0)} | "
                f"{coverage.get('pass', 0)} | {coverage.get('fail', 0)} | "
                f"{coverage.get('blocked', 0)} | {coverage.get('not_run', 0)} |"
            )
    else:
        add("尚未选择必测任务，无功能覆盖数据。")
    add("")

    # --- 01 优化清单 ----------------------------------------------------------
    add("## 01 优化清单")
    add("")
    if issues:
        add(
            "按优先级（P0→P2）、受影响独立用户数降序、最早受影响任务顺序排序；"
            "勾选只表示已处理，不改变 FAIL 结论与复测状态。"
        )
        add("")
        for issue in issues:
            issue_id = str(issue.get("id") or "")
            checked = "x" if issue.get("handled") else " "
            category = str(issue.get("category") or "")
            category_label = CATEGORY_LABELS.get(category, category or "未分类")
            priority = str(issue.get("priority") or "")
            add(
                f"- [{checked}] {md_id(issue_id)} · {md_id(priority)} · "
                f"{md_text(category_label)} · {md_text(issue.get('title') or '')}"
            )
            status = str(issue.get("status") or "open")
            status_label = ISSUE_STATUS_LABELS.get(status, status)
            status_line = f"    - 状态：{md_text(status_label)}（{md_id(status)}）"
            if issue.get("handled") and status == "open":
                status_line += " · 已勾选处理（仍待复测，不改变 FAIL 结论）"
            add(status_line)
            if issue.get("signature"):
                add(f"    - 签名：{md_id(issue.get('signature'))}")
            add(f"    - 用户影响：{md_text(issue.get('impact') or '')}")
            add(f"    - 预期：{md_text(issue.get('expected') or '')}")
            add(f"    - 实际：{md_text(issue.get('actual') or '')}")
            add(f"    - 修复目标：{md_text(issue.get('fix_goal') or '')}")
            add(f"    - 建议：{md_text(issue.get('recommendation') or '')}")
            add(f"    - 触发条件：{md_text(issue.get('trigger_condition') or '')}")
            affected_cases = [str(c) for c in issue.get("affected_cases") or []]
            affected_users = [str(u) for u in issue.get("affected_users") or []]
            add(
                f"    - 影响范围：{len(affected_users)} 名用户 / {len(affected_cases)} 个任务 / "
                f"本轮观察到 {issue.get('observation_count', 0)} 次"
            )
            case_refs = "、".join(
                _case_label(cid, cases_by_id) for cid in affected_cases
            ) or "无"
            add(f"    - 关联任务：{case_refs}")
            add(
                "    - 关联用户："
                + (
                    "、".join(
                        _user_label_for_id(uid, cases_by_id) for uid in affected_users
                    )
                    if affected_users
                    else "无"
                )
            )
            issue_features = issue.get("features") if isinstance(issue.get("features"), list) else []
            if not issue_features and issue.get("feature"):
                issue_features = [issue.get("feature")]
            add(
                "    - 功能："
                + (
                    "、".join(md_text(str(f)) for f in issue_features)
                    if issue_features
                    else "未记录"
                )
            )
            issue_evidence = [str(e) for e in issue.get("evidence") or []]
            add(
                "    - 证据："
                + (
                    "、".join(_evidence_ref(eid, evidence_by_id) for eid in issue_evidence)
                    if issue_evidence
                    else "无"
                )
            )
            add("    - 复现步骤：")
            repro_steps = [r for r in issue.get("repro_steps") or [] if isinstance(r, dict)]
            if repro_steps:
                for step in repro_steps:
                    step_no = step.get("step")
                    step_label = f"第 {step_no} 步" if isinstance(step_no, int) else "步骤未知"
                    add(
                        f"      - {_offset_label(step.get('offset_s'), step_no)} · "
                        f"{_evidence_ref(step.get('evidence_id'), evidence_by_id)} · "
                        f"{step_label} · {md_text(step.get('text') or '')}"
                    )
            else:
                add("      - 无可用证据步骤。")
            add(f"    - 复测方式：{md_text(issue.get('retest_method') or '')}")
            retest = issue.get("retest")
            if isinstance(retest, dict):
                retest_status = str(retest.get("status") or "")
                add(
                    f"    - 复测记录：原运行 {md_id(retest.get('of_run_id') or '')} · "
                    f"原结果 {md_id(retest.get('original_result') or '')} · "
                    f"{md_text(COMPARISON_STATUS_LABELS.get(retest_status, retest_status))}"
                    f"（{md_id(retest_status)}）"
                )
            elif issue.get("new_in_retest"):
                add("    - 复测记录：新增问题（原运行未记录）。")
            add("")
    else:
        if must_total == 0:
            add("尚未选择必测任务。请确认至少一个可观察的目标，才能判断覆盖情况。")
        elif fail_count == 0 and gaps > 0:
            add(
                f"没有确认缺陷。已验证的 {conclusive} 项未发现问题；"
                f"另 {gaps} 项未验证，见 02 需要补测。"
            )
        elif fail_count == 0:
            add("没有需要优先修复的确认缺陷。")
        else:
            add("本轮存在 FAIL 记录但缺少可聚合的问题字段，请检查 verdicts.json。")
        add("")

    # --- UX observations (separate, never change results) --------------------
    add("### 体验观察（单列，不计入确认缺陷，不改变逐项结果）")
    add("")
    if ux_findings:
        for finding in ux_findings:
            ux_id = str(finding.get("id") or "")
            checked = "x" if finding.get("handled") else " "
            case_id = str(finding.get("case_id") or "")
            step_no = finding.get("step")
            step_label = f" · 第 {step_no} 步" if isinstance(step_no, int) else ""
            ev_id = finding.get("evidence_id")
            ev_label = (
                f" · 证据 {_evidence_ref(ev_id, evidence_by_id)}"
                if ev_id
                else " · 无可用证据步骤"
            )
            add(
                f"- [{checked}] {md_id(ux_id)} · {md_text(finding.get('title') or '')}"
                f"（{md_id(case_id)}{step_label}{ev_label}）"
            )
            if finding.get("detail"):
                add(f"    - 详情：{md_text(finding.get('detail'))}")
        add("")
    else:
        add("本轮未记录体验观察。")
        add("")

    # --- 02 需要补测 ----------------------------------------------------------
    add("## 02 需要补测")
    add("")
    if not blocked and not not_run:
        add("没有受阻或未开始的必测任务。")
        add("")
    else:
        if blocked:
            add("### BLOCKED（已尝试，证据不足或受阻）")
            add("")
            for item in blocked:
                case_id = str(item.get("case_id") or "")
                case_title = cases_by_id.get(case_id, {}).get("title") or ""
                add(
                    f"- {_case_label(case_id, cases_by_id)} · BLOCKED · "
                    f"{md_text(case_title)}"
                )
                add(f"    - 原因：{md_text(item.get('reason') or '')}")
                missing = [str(m) for m in item.get("missing") or [] if str(m).strip()]
                recovery = "；".join(md_text(m) for m in missing) if missing else "缺少判定所需的证据或条件"
                add(f"    - 恢复条件：{recovery}")
                add(f"    - 下一步：{md_text('满足恢复条件后复测 ' + case_id)}。")
            add("")
        if not_run:
            add("### NOT_RUN（计划中尚未开始）")
            add("")
            for item in not_run:
                case_id = str(item.get("case_id") or "")
                case_title = cases_by_id.get(case_id, {}).get("title") or ""
                add(
                    f"- {_case_label(case_id, cases_by_id)} · NOT_RUN · "
                    f"{md_text(case_title)}"
                )
                add(f"    - 原因：{md_text(item.get('reason') or '停止时尚未开始')}")
                add("    - 启动条件：确认测试范围后可重新发起。")
            add("")

    # --- 03 逐项结果 ----------------------------------------------------------
    add("## 03 逐项结果")
    add("")
    add(
        f"分母：本轮必测任务 {must_total} 项；每个 case_id 只计一次，重试不重复计数。"
        "按 FAIL → BLOCKED → NOT_RUN → PASS 排列，同组按任务优先级和编号排列。"
    )
    add("")
    ordered_cases = sorted(
        cases,
        key=lambda c: (
            RESULT_ORDER.get(str(c.get("result") or ""), 9),
            PRIORITY_ORDER.get(str(c.get("priority") or ""), 9),
            str(c.get("case_id") or ""),
        ),
    )
    if not ordered_cases:
        add("尚未选择必测任务。请确认至少一个可观察的目标，才能判断覆盖情况。")
        add("")
    for case in ordered_cases:
        case_id = str(case.get("case_id") or "")
        result = str(case.get("result") or "")
        user_label = _user_label(case)
        if user_label:
            line = f"- {md_id(case_id)} · {user_label}· {md_id(result)}"
        else:
            line = f"- {md_id(case_id)} · {md_id(result)}"
        title_text = md_text(case.get("title") or "")
        if title_text:
            line += f" · {title_text}"
        add(line)
        add(
            f"    - 功能：{md_text(case.get('feature') or '')} · "
            f"任务优先级：{md_id(case.get('priority') or '')} · "
            f"范围：{md_id(case.get('scope') or 'must')} · "
            f"尝试：{case.get('attempts', 1)}"
        )
        add(f"    - 目标：{md_text(case.get('goal') or '')}")
        add(f"    - 前置条件：{md_text(case.get('preconditions') or '')}")
        acceptance = case.get("acceptance") if isinstance(case.get("acceptance"), dict) else {}
        add(f"    - 可见预期：{md_text(acceptance.get('pass_when') or '')}")
        add(f"    - 判定原因：{md_text(case.get('reason') or '')}")
        missing = [str(m) for m in case.get("missing") or [] if str(m).strip()]
        if missing:
            add("    - 缺失条件：" + "；".join(md_text(m) for m in missing))
        case_evidence = [str(e) for e in case.get("evidence") or []]
        if case_evidence:
            add(
                "    - 证据："
                + "、".join(_evidence_ref(eid, evidence_by_id) for eid in case_evidence)
            )
        elif result == "NOT_RUN":
            add("    - 证据：无（未测项不生成虚构截图说明）")
        else:
            add("    - 证据：无")
        issue_ids = [str(i) for i in case.get("issue_ids") or []]
        add(
            "    - 关联问题："
            + ("、".join(md_id(iid) for iid in issue_ids) if issue_ids else "无")
        )
        ux_ids = [str(u) for u in case.get("ux_finding_ids") or []]
        add(
            "    - 体验观察："
            + ("、".join(md_id(uid) for uid in ux_ids) if ux_ids else "无")
        )
        operator = case.get("operator") if isinstance(case.get("operator"), dict) else {}
        add(
            f"    - 操作者结束：{md_id(operator.get('finished_by') or '未记录')} · "
            f"自述：{md_text(operator.get('summary') or '')}"
        )
        trace_ref = _trace_ref(case_id, case.get("trace"), sessions_by_case)
        add(f"    - 轨迹：{trace_ref}")
        add("")

    # --- 04 探索与待确认范围 --------------------------------------------------
    add("## 04 探索与待确认范围")
    add("")
    if explore:
        for item in explore:
            case_id = str(item.get("case_id") or "")
            title = item.get("title") or ""
            selected = bool(item.get("selected"))
            finding = explore_findings_by_case.get(case_id)
            if selected:
                line = f"- {md_id(case_id)} · {md_text(title)} · 本轮已选为探索任务，不计入必测。"
            else:
                line = f"- {md_id(case_id)} · {md_text(title)} · 本轮未选，不计入必测。"
            if finding is not None:
                line += (
                    f" 探索结果：{md_id(finding.get('result') or '')} · "
                    f"{md_text(finding.get('reason') or '')}"
                    "（探索发现单列，不计入确认缺陷清单和必测分母）"
                )
            elif not selected:
                line += "没有新增候选。"
            add(line)
    else:
        add("本轮没有探索任务；没有新增候选。")
    add("")
    add(
        "确认缺陷见 01 优化清单；体验观察单列于 01，不改变逐项结果；"
        "环境受阻与未测任务见 02 需要补测；探索发现不计入必测分母与确认缺陷清单。"
    )
    add("")

    # --- 05 运行与证据索引 ----------------------------------------------------
    add("## 05 运行与证据索引")
    add("")
    add(
        f"- 试用标识：{md_id(run_id)} · 报告标识：{md_id(report_id)}"
    )
    add(
        f"- 产品与版本：{md_text(product_name)} {md_text(product_version)} · "
        f"平台：{md_text(platform_label)} · 环境：{md_text(environment)}"
    )
    add(f"- 入口：{md_code(entry)}")
    started_at = run_info.get("started_at")
    finished_at = run_info.get("finished_at")
    add(
        f"- 起止时间：{md_text(started_at or '未知')} → {md_text(finished_at or '未知')}"
    )
    stop_reason = run_info.get("stop_reason")
    add(
        f"- 运行状态：{md_id(run_info.get('status') or 'unknown')} · "
        f"是否中断：{'是' if run_info.get('interrupted') else '否'} · "
        f"停止记录：{md_text(stop_reason) if stop_reason else '无'}"
    )
    safety_bits = [
        f"环境 {md_text(safety.get('environment') or environment)}",
        "仅本地测试资料",
        "仅本轮计划范围",
        "禁止不可逆操作" if not safety.get("allow_irreversible") else "允许不可逆操作",
        "证据已脱敏",
    ]
    if safety.get("redact_literal_count"):
        safety_bits.append(f"额外脱敏字面量 {safety.get('redact_literal_count')} 项")
    add("- 许可范围：" + " · ".join(safety_bits))
    add("")
    add("### 平台支持")
    add("")
    for key in PLATFORM_SUPPORT_KEYS:
        value = str(platform_support.get(key) or "not_verified")
        suffix = "（本轮实测范围）" if value == "tested_in_this_run" else "（未验证）"
        add(f"- {md_text(PLATFORM_SUPPORT_LABELS[key])}（{md_id(key)}）：{md_id(value)}{suffix}")
    add("")
    tested_platforms = [
        PLATFORM_LABELS.get(key, key)
        for key in PLATFORM_SUPPORT_KEYS
        if platform_support.get(key) == "tested_in_this_run"
    ]
    if tested_platforms:
        add(
            "仅本轮实测范围："
            + "、".join(md_text(item) for item in tested_platforms)
            + "；其他平台本轮范围外，均未验证，Web 结论不扩展至桌面 / Android / iOS。"
        )
    else:
        add("本轮没有可宣称已验证的平台；所有平台均未验证。")
        if platform == "web":
            add("本轮未记录带非空截图的真实 observation 事件，Web 不得宣称已验证。")
    add("")
    add("### 会话与轨迹")
    add("")
    if sessions:
        for session in sessions:
            case_id = str(session.get("case_id") or "")
            trace_value = session.get("trace")
            if isinstance(trace_value, str) and trace_value:
                trace_part = md_link(trace_value, trace_value)
            else:
                trace_part = "无轨迹文件"
            user_label = _session_user_label(session, cases_by_id)
            add(
                "- "
                + " · ".join(
                    part
                    for part in (
                        md_id(case_id),
                        user_label,
                        md_id(session.get("status") or ""),
                        f"{session.get('steps', 0)} 步",
                        f"截图 {session.get('screenshot_count', 0)} 张",
                        f"轨迹：{trace_part}",
                    )
                    if part
                )
            )
    else:
        add("本轮没有已启动会话。")
    add("")
    add("### 证据索引")
    add("")
    add("证据路径相对本报告所在目录；未测项与缺失截图不生成虚构截图说明。")
    add("")
    if evidence:
        for item in evidence:
            eid = str(item.get("id") or "")
            step_no = item.get("step")
            step_label = f"第 {step_no} 步" if isinstance(step_no, int) else "步骤未知"
            path = item.get("path")
            if isinstance(path, str) and path and _safe_link_target(path) is not None:
                location = md_link("查看证据", path)
            else:
                location = "证据不可用（截图缺失，不提供原件）"
            add(
                f"- {md_id(eid)} · 试用 {md_id(run_id)} · {md_id(item.get('case_id') or '')} · "
                f"{md_id(item.get('user_id') or '')} · {step_label} · "
                f"{md_id(item.get('checkpoint') or '')} · {location} · "
                f"{md_text(item.get('summary') or '')}"
            )
        gap_ids = [str(item.get("id")) for item in evidence if not item.get("path")]
        if gap_ids:
            add("")
            add(
                "证据缺口：" + "、".join(md_id(eid) for eid in gap_ids)
                + "（截图缺失或不可用，不提供未脱敏原件）"
            )
        else:
            add("")
            add("证据缺口：无。")
    else:
        add("本轮没有证据条目。")
    add("")

    # --- 06 复测历史 ----------------------------------------------------------
    add("## 06 复测历史")
    add("")
    if isinstance(comparison, list) and comparison:
        _render_comparison(
            add,
            report=report,
            comparison=comparison,
            context=comparison_context,
            run_id=str(run_id),
            retest_of=retest_of,
            evidence_by_id=evidence_by_id,
            cases_by_id=cases_by_id,
            issues=issues,
        )
    elif retest_of:
        retest_run = retest_of.get("run_id") if isinstance(retest_of, dict) else ""
        add(
            f"本运行标记为复测（原运行 {md_id(retest_run)}），未加载原运行对比数据。"
        )
    else:
        add("本轮为首次发现。复测后可并排查看两轮结果。")
    add("")

    return "\n".join(lines).rstrip() + "\n"


def _dedupe_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _render_comparison(
    add: Any,
    *,
    report: dict[str, Any],
    comparison: list[Any],
    context: dict[str, Any],
    run_id: str,
    retest_of: Any,
    evidence_by_id: dict[str, dict[str, Any]],
    cases_by_id: dict[str, dict[str, Any]],
    issues: list[dict[str, Any]],
) -> None:
    items = [item for item in comparison if isinstance(item, dict)]
    if not items:
        add("本轮没有复测对比记录。")
        return

    orig_run_id = str(
        context.get("original_run_id")
        or items[0].get("original_run_id")
        or (retest_of.get("run_id") if isinstance(retest_of, dict) else "")
        or ""
    )
    target_from = context.get("target_version_from") or "未知"
    target_to = context.get("target_version_to") or "未知"
    retested_ids = [
        str(item.get("case_id") or "") for item in items
    ]
    add("### 复测对比")
    add("")
    add(
        f"原运行：{md_id(orig_run_id)} · 原版本：{md_text(target_from)} · "
        f"本轮版本：{md_text(target_to)} · 复测任务：{'、'.join(md_id(i) for i in retested_ids)}"
    )
    add("")
    add("| 任务 | 修复前（原报告） | 修复后（本轮） | 对比状态 | 原报告证据 | 本轮证据 |")
    add("| --- | --- | --- | --- | --- | --- |")
    for item in items:
        case_id = str(item.get("case_id") or "")
        status = str(item.get("status") or "")
        before_ids = [str(e) for e in item.get("evidence_before") or []]
        after_ids = [str(e) for e in item.get("evidence_after") or []]
        before_cell = (
            f"{md_id(orig_run_id)}：{'、'.join(md_id(e) for e in before_ids)}"
            if before_ids
            else "无"
        )
        after_cell = (
            f"{md_id(run_id)}：{'、'.join(md_id(e) for e in after_ids)}"
            if after_ids
            else "无"
        )
        add(
            f"| {md_id(case_id)} | {md_id(item.get('original_result') or '无记录')} | "
            f"{md_id(item.get('current_result') or '')} | "
            f"{md_text(COMPARISON_STATUS_LABELS.get(status, status))}（{md_id(status)}） | "
            f"{before_cell} | {after_cell} |"
        )
    add("")
    add("复测对照说明（PASS → 已验证解决；FAIL → 仍失败；BLOCKED / NOT_RUN → 修复效果未确认，保留前次失败）：")
    add("")
    for item in items:
        case_id = str(item.get("case_id") or "")
        status = str(item.get("status") or "")
        original_issue_ids = [str(i) for i in item.get("original_issue_ids") or []]
        case_issue_ids = [
            str(i)
            for i in (cases_by_id.get(case_id, {}).get("issue_ids") or [])
        ]
        add(
            f"- {md_id(case_id)} · {md_text(COMPARISON_STATUS_LABELS.get(status, status))}"
            f"（{md_id(status)}）"
        )
        add(f"    - 原结果：{md_id(item.get('original_result') or '无记录')} · "
            f"本轮结果：{md_id(item.get('current_result') or '')}")
        add(
            "    - 原问题："
            + ("、".join(md_id(i) for i in original_issue_ids) if original_issue_ids else "无")
            + " · 本轮问题："
            + ("、".join(md_id(i) for i in case_issue_ids) if case_issue_ids else "无")
        )
        before_ids = [str(e) for e in item.get("evidence_before") or []]
        if before_ids:
            before_text = (
                f"原报告 {md_id(orig_run_id)}："
                + "、".join(md_id(e) for e in before_ids)
            )
        else:
            before_text = "无"
        add(f"    - 原报告证据：{before_text}")
        after_ids = [str(e) for e in item.get("evidence_after") or []]
        add(
            "    - 本轮证据："
            + (
                "、".join(_evidence_ref(e, evidence_by_id) for e in after_ids)
                if after_ids
                else "无"
            )
        )
        if item.get("note"):
            add(f"    - 说明：{md_text(item.get('note'))}")
        add("")

    add("### 分类汇总")
    add("")
    all_fixed_cases = [
        str(item.get("case_id"))
        for item in items
        if item.get("status") == "verified_resolved"
    ]
    resolved_issue_ids = set(
        str(i) for i in context.get("resolved_issue_ids") or []
    )
    fixed_cases: list[str] = []
    partial_fixed_cases: list[str] = []
    for item in items:
        if item.get("status") != "verified_resolved":
            continue
        case_id = str(item.get("case_id"))
        linked_issue_ids = [str(i) for i in item.get("original_issue_ids") or []]
        if linked_issue_ids and not all(
            issue_id in resolved_issue_ids for issue_id in linked_issue_ids
        ):
            partial_fixed_cases.append(case_id)
        else:
            fixed_cases.append(case_id)
    still_cases = [
        str(item.get("case_id"))
        for item in items
        if item.get("status") == "still_failing"
        and item.get("original_result") == "FAIL"
    ]
    new_cases = [
        str(item.get("case_id"))
        for item in items
        if item.get("status") == "still_failing"
        and item.get("original_result") != "FAIL"
    ]
    unverified_cases = [
        str(item.get("case_id"))
        for item in items
        if item.get("status") == "unverified"
    ]
    new_issue_ids = [
        str(issue.get("id"))
        for issue in issues
        if issue.get("new_in_retest")
    ]
    add(
        "- 已验证解决（issues fixed）："
        + ("、".join(md_id(c) for c in fixed_cases) if fixed_cases else "无")
    )
    if partial_fixed_cases:
        add(
            "- 已验证改善（本任务通过，关联问题仍待其余任务复测）："
            + "、".join(md_id(c) for c in partial_fixed_cases)
        )
    add(
        "- 仍失败（still failing）："
        + ("、".join(md_id(c) for c in still_cases) if still_cases else "无")
    )
    add(
        "- 新增问题（new）："
        + (
            "、".join(md_id(i) for i in new_issue_ids)
            if new_issue_ids
            else ("、".join(md_id(c) for c in new_cases) if new_cases else "无")
        )
    )
    add(
        "- 修复效果未确认（unverified，保留前次失败）："
        + ("、".join(md_id(c) for c in unverified_cases) if unverified_cases else "无")
    )
    add("")

    not_retested = [
        c for c in context.get("not_retested_cases") or [] if isinstance(c, dict)
    ]
    if not_retested:
        add(
            f"未复测项（保留原报告 {md_id(orig_run_id)} 结果，本轮未重跑，"
            "不宣称新版本已通过）："
        )
        add("")
        for orig_case in not_retested:
            case_id = str(orig_case.get("case_id") or "")
            issue_ids = [str(i) for i in orig_case.get("issue_ids") or []]
            user_label = _user_label(orig_case)
            if user_label:
                line = f"- {md_id(case_id)} · {user_label}·"
            else:
                line = f"- {md_id(case_id)} ·"
            add(
                line
                + f" 原结果 {md_id(orig_case.get('result') or '')} · "
                "原问题 "
                + ("、".join(md_id(i) for i in issue_ids) if issue_ids else "无")
            )
        add("")
    else:
        add("未重跑的关联任务：无（原运行必测任务均已纳入本轮复测）。")
        add("")
    add(
        f"本轮仅复测 {len(retested_ids)} 项：{'、'.join(md_id(i) for i in retested_ids)}。"
        if retested_ids
        else "本轮未复测任何任务。"
    )
    retained_ux = [
        u for u in context.get("ux_findings_retained") or [] if isinstance(u, dict)
    ]
    if retained_ux:
        add("")
        add("保留的体验观察（同一任务、同一标题仍出现）：")
        add("")
        for item in retained_ux:
            add(
                f"- {md_id(item.get('case_id') or '')} · {md_text(item.get('title') or '')} · "
                f"原 {md_id(item.get('original_id') or '')} / 本轮 {md_id(item.get('current_id') or '')}"
            )
    else:
        add("")
        add("保留的体验观察：无。")
