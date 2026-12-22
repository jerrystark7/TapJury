"""Verdict validation and construction for TapJury core.

Implements the TJCore validation rules in docs/contracts.md section 6:

1. verdict is PASS, FAIL or BLOCKED (NOT_RUN is only produced by the runner for
   cases that never started).
2. PASS/FAIL require every ``evidence_required`` checkpoint to appear in
   ``evidence`` with an integer step that has an observation event in the trace
   and a non-empty summary that states a positively observed fact; a summary
   that admits the checkpoint condition was not observed / does not exist /
   has no positive evidence is not legal evidence. A summary must quote at
   least one visible text/state with quotation marks; when per-step
   observation texts (``step_texts``) are supplied, at least one quoted span
   must appear verbatim (after whitespace/quote/punctuation normalisation) in
   that step's observation text; otherwise downgrade to BLOCKED and list what
   is missing.
3. FAIL requires ``issue.category`` in {data_loss, functional, ux} and a
   non-empty ``issue.signature``; otherwise downgrade to BLOCKED with missing
   containing "判定输出不完整：issue".
4. Missing issue title/impact/expected/actual/fix_goal fields are filled from
   the case title, reason and acceptance criteria.
5. BLOCKED always carries a non-empty ``missing`` list.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, Mapping

from tapjury.shared.models import PRIORITY_BY_CATEGORY, Case
from tapjury.shared.paths import utc_now
from tapjury.shared.redact import redact_text

ALLOWED_VERDICTS = ("PASS", "FAIL", "BLOCKED")
ISSUE_CATEGORIES = ("data_loss", "functional", "ux")


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _dedupe(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        text = str(item).strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def _redact_verdict(verdict: dict[str, Any], literals: tuple[str, ...]) -> dict[str, Any]:
    def r(value: Any) -> str:
        return redact_text("" if value is None else str(value), literals)

    out = dict(verdict)
    out["reason"] = r(out.get("reason", ""))
    out["missing"] = [r(item) for item in out.get("missing") or []]
    out["evidence"] = [
        {
            "checkpoint": item.get("checkpoint"),
            "step": item.get("step"),
            "summary": r(item.get("summary", "")),
        }
        for item in out.get("evidence") or []
        if isinstance(item, dict)
    ]
    issue = out.get("issue")
    if isinstance(issue, dict):
        clean_issue = dict(issue)
        for key in ("title", "signature", "impact", "expected", "actual", "fix_goal"):
            if isinstance(clean_issue.get(key), str):
                clean_issue[key] = r(clean_issue[key])
        out["issue"] = clean_issue
    out["ux_findings"] = [
        {
            "title": r(item.get("title", "")),
            "detail": r(item.get("detail", "")),
            "step": item.get("step"),
        }
        for item in out.get("ux_findings") or []
        if isinstance(item, dict)
    ]
    operator = dict(out.get("operator") or {})
    if isinstance(operator.get("summary"), str):
        operator["summary"] = r(operator["summary"])
    out["operator"] = operator
    return out


# Explicit self-admissions that the reference is not positive evidence. These
# are rejected regardless of the checkpoint wording.
_NEGATIVE_SUMMARY_META_PHRASES = (
    "无正面证据",
    "没有正面证据",
    "缺少正面证据",
    "缺乏正面证据",
    "无任何正面证据",
    "无正面观察",
    "没有正面观察",
    "缺少正面观察",
    "无证据可引用",
    "无可引用证据",
    "没有可引用的证据",
    "无有效证据",
    "没有有效证据",
    "证据不足",
    "无合法证据",
    "无法作为证据",
    "不能作为证据",
    "不能作为有效证据",
    "不构成证据",
    "无法提供证据",
    "无法提供有效证据",
    "无法提供任何证据",
    "未提供证据",
    "无证据支持",
    "没有证据支持",
    "指向不存在的",
    "no positive evidence",
    "no positive observation",
    "no evidence available",
    "insufficient evidence",
    "cannot be used as evidence",
    "cannot be observed",
    "not valid evidence",
)

# Negated observation statements ("未出现", "未观察到", "不存在", "未见"...).
# A matched phrase is only rejected when it is not a safe absence-of-defect
# observation such as "页面未出现报错，保存成功" for a no-error checkpoint.
_UI_NOUNS = (
    "按钮|控件|入口|选项|字段|文本|文字|标签|链接|标题|正文|列表|页面|界面|"
    "提示|元素|图标|菜单|弹窗|内容|结果|截图"
)
_NEGATED_OBSERVATION_ZH_RE = re.compile(
    r"(?:"
    r"(?:均|都|始终|一直|全程|全部|从未|从没|并|也|却|仍|仍未|尚未|还未|还)?"
    r"(?:未|不|没有|没)(?:曾|能|可|再|会)?"
    r"(?:观察到|观察|出现|看到|看见|见到|发现|找到|显示|展示|呈现|渲染(?:出)?|加载(?:出)?|弹出|出现过|露出)"
    r"|(?:没有|没)(?:观察到|观察|出现|看到|看见|见到|发现|找到|显示|展示|呈现|渲染(?:出)?|加载(?:出)?|弹出)"
    r"|不存在"
    r"|未见(?:到)?"
    r"|不可见|看不见|看不到|缺席"
    r"|不可(?:观察到|观察|看到|看见|确认)"
    r"|无法(?:观察到|观察|看到|看见|查看|确认到|确认|显示|展示|呈现|渲染|加载|弹出|出现|找到|发现)"
    r"|未能(?:观察到|观察|看到|看见|确认到|确认|显示|展示|呈现|渲染|加载|弹出)"
    r"|(?:看|找)不到"
    r"|(?:均|都|始终|一直|全程|全部|从未|从没|并|也|却|仍|尚未|还未|还)?"
    r"(?:未|没(?:有)?)[^，。；;,\n]{0,4}?"
    r"(?:报错|出错|错误|异常|失败|崩溃|闪退|乱码|截断|丢失|卡死|白屏|黑屏|弹窗|警告|告警)"
    r"|(?:(?:没有|没|并无)(?:任何|该|此|这个|那个)?"
    r"|无(?!需|须|论|疑|比|限|关|误|穷|缘|视|线|声|形|色|数|尽|止|瑕|缝))"
    r"[^，。；;,\n]{0,12}"
    r"(?:" + _UI_NOUNS + r")"
    r"|(?:" + _UI_NOUNS + r")"
    r"[^，。；;,\n]{0,10}?(?:完全|均|都)?(?:缺失|缺席|不在(?:页面|界面|截图|画面|屏幕|轨迹)(?:中|里|上)?)"
    r"|(?:" + _UI_NOUNS + r")"
    r"[^，。；;,\n]{0,10}?(?:渲染|加载|显示|呈现|展示)(?:失败|不出来|不出|不了)(?=[，。；;！!？?\s]|$)"
    r"|(?:渲染|加载)(?:失败|出错|异常)"
    r")"
)
_NEGATED_OBSERVATION_EN_RE = re.compile(
    r"(?:"
    r"\bnot\s+(?:observed|seen|visible|found|shown|displayed|present|rendered|there|available|located)\b"
    r"|\bnever\s+(?:appeared|shown|displayed|observed|rendered|loaded|present)\b"
    r"|\b(?:did\s+not|didn't)\s+(?:appear|show|display|render|load|see|find|locate|observe|notice|confirm)\b"
    r"|\b(?:does\s+not|doesn't|do\s+not|don't)\s+(?:exist|appear|show|display|render|load|contain|include)\b"
    r"|\b(?:is|are|was|were)\s+(?:not\s+there|not\s+visible|not\s+present|not\s+shown|not\s+displayed|not\s+rendered|not\s+found|missing|absent)\b"
    r"|\b(?:isn't|aren't|wasn't|weren't)\s+(?:there|visible|present|shown|displayed|rendered|found|missing|absent)\b"
    r"|\bnon-?existent\b|\babsent\b|\bmissing\s+from\b"
    r"|\b(?:could\s+not|couldn't|cannot|can't|can\s+not|unable\s+to)\s+(?:be\s+)?(?:observe[ds]?|see|seen|find|found|locate[ds]?|confirm(?:ed)?|render(?:ed)?|display(?:ed)?)\b"
    r"|\bno\s+such\b[^.!?\n]{0,60}?\b(?:exists?|present|visible|found|shown|displayed|rendered)\b"
    r"|\bno\s+such\s+(?:button|control|element|field|option|label|text|link|menu|dialog|modal|icon|item|entry|page)\b"
    r"|\bthere\s+(?:is|are)\s+no\b|\bthere's\s+no\b"
    r"|\bfailed\s+to\s+(?:render|load|show|display|appear|find|locate|observe)\b"
    r")",
    re.IGNORECASE,
)

# Defect/error words whose absence ("未出现报错", "无异常") is a positive
# observation, not a self-admission of missing evidence.
_ABSENCE_SAFE_DEFECT_TERMS = (
    "报错",
    "错误",
    "出错",
    "异常",
    "失败",
    "崩溃",
    "闪退",
    "乱码",
    "截断",
    "丢失",
    "警告",
    "告警",
    "缺陷",
    "故障",
    "卡顿",
    "卡死",
    "白屏",
    "黑屏",
    "遮挡",
    "残留",
    "重复",
    "空值",
    "空白",
    "问题",
    "弹窗",
    "error",
    "exception",
    "crash",
    "failure",
    "failed",
    "truncat",
    "garbled",
    "data loss",
)

# Checkpoint obligations that are about the absence of something, including
# "should not error / no crash / normal / succeeds" style conditions whose
# positive observation is itself a statement of absence ("未出现报错").
_NEGATIVE_CONDITION_RE = re.compile(
    r"(?:"
    r"未出现|没有出现|不出现|"
    r"不应(?:该)?(?:出现|发生|弹出|显示|报错|崩溃)|"
    r"不会(?:出现|发生|弹出|显示|报错|崩溃|丢失)|"
    r"不能(?:出现|发生|弹出|显示|报错|崩溃|丢失)|"
    r"不得(?:出现|发生|弹出|显示|报错|崩溃|丢失)|"
    r"不要(?:出现|发生|弹出|显示|报错|崩溃)|"
    r"不弹出|不崩溃|不闪退|不报错|不出错|不丢失|不截断|不乱码|不卡死|不白屏|"
    r"未显示|不显示|未发现|未找到|未见|"
    r"不包含|不含|不再(?:出现|显示)|消失|不可见|"
    r"未报错|没有报错|没有错误|没有异常|"
    r"无(?:报错|错误|异常|失败|乱码|截断|警告|告警|问题|缺陷|故障|白屏|空白|弹窗|残留|丢失|重复)|"
    r"无误|不存在(?!的)|"
    r"未(?:发生|触发)|没有(?:发生|触发)|无任何|"
    r"正常|成功|"
    r"\bno\s+(?:errors?|exceptions?|failures?|warnings?|issues?|crashes?)\b|"
    r"\bwithout\s+(?:errors?|exceptions?|failures?|warnings?|crashing?)\b|"
    r"\bnot\s+(?:shown|displayed|visible|present)\b|"
    r"\bshould\s+not\s+(?:appear|show|display|crash|error|fail)\b|"
    r"\b(?:does|must)\s+not\s+(?:appear|show|display|crash|error|fail)\b"
    r")",
    re.IGNORECASE,
)

_NEGATIVE_SUMMARY_META_RE = re.compile(
    r"(?:无|没有|缺少|缺乏|未提供|无法提供|未能提供)[^，。；;,\n]{0,12}正面(?:证据|观察)"
    r"|(?:无|没有)[^，。；;,\n]{0,10}可引用[^，。；;,\n]{0,10}证据"
    r"|指向不存在的"
)

_SCOPE_BOUNDARY_RE = re.compile(r"[，。；;！!？?\n,/.]|并且|同时|但是|不过|然而|且|但|而")

# Bounded window so negation-scope classification stays linear even for very
# long summaries (N-18).
_SCOPE_SCAN_WINDOW = 120

# Validation only inspects the leading window of a summary; anything past it
# would otherwise make classification unbounded (N-18).
MAX_EVIDENCE_SUMMARY_CHARS = 4000

_QUOTE_PAIRS = ("“”", "「」", "『』", "《》", "‘’")
_ASCII_SINGLE_QUOTE_RE = re.compile(r"(?<![A-Za-z0-9])'([^'\n]+?)'(?![A-Za-z0-9])")
_PUNCT_TRANSLATION = str.maketrans(
    {
        "“": '"',
        "”": '"',
        "„": '"',
        "‟": '"',
        "″": '"',
        "＂": '"',
        "‘": "'",
        "’": "'",
        "‚": "'",
        "‛": "'",
        "′": "'",
        "＇": "'",
        "「": '"',
        "」": '"',
        "『": '"',
        "』": '"',
        "《": '"',
        "》": '"',
        "，": ",",
        "。": ".",
        "；": ";",
        "：": ":",
        "！": "!",
        "？": "?",
        "（": "(",
        "）": ")",
        "【": "[",
        "】": "]",
        "、": ",",
        "　": " ",
        "—": "-",
        "–": "-",
        "－": "-",
        "…": "...",
    }
)
_CITATION_BINDING_REASON = (
    "未引用该步观察文本中可见的正面内容"
    "（evidence summary 必须含至少一处引号引文，且引文须能在该 step 的 "
    "observation 文本中找到）"
)


def _negation_scope(text: str, start: int, end: int) -> str:
    """Return the local phrase governed by a negated-observation match.

    Scans are bounded to a short window so classifying many matches on a long
    summary is O(n) instead of quadratic.
    """
    limit = len(text)
    after_limit = min(limit, end + _SCOPE_SCAN_WINDOW)
    next_boundary = _SCOPE_BOUNDARY_RE.search(text, end, after_limit)
    after_end = next_boundary.start() if next_boundary else after_limit
    after = text[end:after_end].strip()
    if after:
        return after
    before_start = max(0, start - _SCOPE_SCAN_WINDOW)
    last_boundary = None
    for boundary in _SCOPE_BOUNDARY_RE.finditer(text, before_start, start):
        last_boundary = boundary
    if last_boundary is not None:
        before_start = last_boundary.end()
    return text[before_start:start].strip()


def _normalize_visible(text: Any) -> str:
    """Normalise visible text for quote binding comparisons."""
    if not isinstance(text, str) or not text:
        return ""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.translate(_PUNCT_TRANSLATION)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized.casefold()


def _extract_quotes(text: str) -> list[str]:
    """Return non-empty quoted spans from a summary (all supported styles)."""
    if not isinstance(text, str) or not text:
        return []
    quotes: list[str] = []
    for pair in _QUOTE_PAIRS:
        opening, closing = pair[0], pair[1]
        cursor = 0
        while True:
            start = text.find(opening, cursor)
            if start < 0:
                break
            end = text.find(closing, start + len(opening))
            if end < 0:
                break
            content = text[start + len(opening) : end].strip()
            if _normalize_visible(content):
                quotes.append(content)
            cursor = end + len(closing)
    cursor = 0
    while True:
        start = text.find('"', cursor)
        if start < 0:
            break
        end = text.find('"', start + 1)
        if end < 0:
            break
        content = text[start + 1 : end].strip()
        if _normalize_visible(content):
            quotes.append(content)
        cursor = end + 1
    for match in _ASCII_SINGLE_QUOTE_RE.finditer(text):
        content = match.group(1).strip()
        if _normalize_visible(content):
            quotes.append(content)
    return quotes


def _condition_is_absence(condition: str | None) -> bool:
    if not isinstance(condition, str):
        return False
    condition_text = condition.strip()
    return bool(condition_text) and bool(_NEGATIVE_CONDITION_RE.search(condition_text))


def _negative_evidence_reason(summary: str, condition: str | None) -> str | None:
    """Return a failure reason when a summary admits no positive observation.

    Positive observations of absence-of-defect conditions (e.g. "页面未出现
    报错，保存成功") are kept legal, while negative self-statements used to
    satisfy an unobservable checkpoint (e.g. "均未出现…，无正面证据可引用")
    are rejected.
    """
    text = summary.strip()[:MAX_EVIDENCE_SUMMARY_CHARS]
    if not text:
        return None
    lowered = text.lower()
    for phrase in _NEGATIVE_SUMMARY_META_PHRASES:
        haystack = lowered if phrase.isascii() else text
        if phrase in haystack:
            return (
                "引用自述无正面证据/检查点条件未观察到"
                f"（命中“{phrase}”）"
            )
    meta_match = _NEGATIVE_SUMMARY_META_RE.search(text)
    if meta_match:
        return (
            "引用自述无正面证据/检查点条件未观察到"
            f"（命中“{meta_match.group(0)}”）"
        )

    condition_is_absence = _condition_is_absence(condition)

    for regex in (_NEGATED_OBSERVATION_ZH_RE, _NEGATED_OBSERVATION_EN_RE):
        for match in regex.finditer(text):
            scope = _negation_scope(text, match.start(), match.end()).lower()
            scope_or_match = f"{match.group(0).lower()} {scope}"
            has_defect_term = any(
                term in scope_or_match for term in _ABSENCE_SAFE_DEFECT_TERMS
            )
            if has_defect_term and condition_is_absence:
                # Absence of a defect is a positive observation only for an
                # absence-style checkpoint (e.g. "未出现报错" when the
                # condition is about no error). It is never positive evidence
                # for an existence-style checkpoint.
                continue
            matched = match.group(0).strip()
            return (
                "引用自述无正面证据/检查点条件未观察到"
                f"（命中“{matched}”）"
            )
    return None


def _evidence_summary_problem(
    summary: str,
    condition: str | None,
    *,
    binding_text: str | None,
) -> str | None:
    """Validate one evidence summary.

    ``binding_text`` is ``None`` for direct unit/probe calls without
    observation texts (quote presence is still required for existence-style
    conditions but absence-style conditions may omit it). When it is a string
    (possibly empty), quote binding is enforced against that step's visible
    observation text for both existence-style and absence-style conditions.
    """
    text = summary.strip()[:MAX_EVIDENCE_SUMMARY_CHARS]
    negative_reason = _negative_evidence_reason(text, condition)
    if negative_reason is not None:
        return negative_reason
    quotes = _extract_quotes(text)
    if binding_text is not None:
        if not quotes:
            return _CITATION_BINDING_REASON
        if not any(_normalize_visible(quote) in binding_text for quote in quotes):
            return _CITATION_BINDING_REASON
        return None
    if not _condition_is_absence(condition) and not quotes:
        return _CITATION_BINDING_REASON
    return None


def _normalize_evidence(
    raw_evidence: Any,
    required_ids: list[str],
    observed_steps: set[int],
    conditions: Mapping[str, str] | None = None,
    *,
    step_texts: Mapping[int, str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Return (legal evidence references, failure reason per required id)."""
    entries = raw_evidence if isinstance(raw_evidence, list) else []
    required_set = set(required_ids)
    condition_map = conditions or {}
    binding_mode = step_texts is not None
    normalized_step_texts: dict[int, str] = {}
    if isinstance(step_texts, Mapping):
        for step_key, step_value in step_texts.items():
            if isinstance(step_key, int) and not isinstance(step_key, bool):
                normalized_step_texts[step_key] = _normalize_visible(step_value)
    legal: list[dict[str, Any]] = []
    seen: set[tuple[str, int, str]] = set()
    failures: dict[str, list[str]] = {cp_id: [] for cp_id in required_ids}

    for item in entries:
        if not isinstance(item, dict):
            continue
        checkpoint = item.get("checkpoint")
        if not isinstance(checkpoint, str) or checkpoint not in required_set:
            continue  # unknown checkpoints are not legal references
        checkpoint = checkpoint.strip()
        step = item.get("step")
        summary = item.get("summary")
        step_ok = isinstance(step, int) and not isinstance(step, bool) and step in observed_steps
        summary_ok = isinstance(summary, str) and bool(summary.strip())
        summary_problem: str | None = None
        if summary_ok:
            binding_text: str | None = None
            if binding_mode:
                binding_text = (
                    normalized_step_texts.get(step, "")
                    if isinstance(step, int) and not isinstance(step, bool)
                    else ""
                )
            summary_problem = _evidence_summary_problem(
                summary,
                condition_map.get(checkpoint),
                binding_text=binding_text,
            )
        if step_ok and summary_ok and summary_problem is None:
            key = (checkpoint, step, summary)
            if key not in seen:
                seen.add(key)
                legal.append(
                    {"checkpoint": checkpoint, "step": step, "summary": summary}
                )
            continue
        if not step_ok:
            failures[checkpoint].append(
                f"step {step!r} 不是轨迹中存在 observation 的整数步"
            )
        if not summary_ok:
            failures[checkpoint].append("summary 为空")
        elif summary_problem is not None:
            failures[checkpoint].append(summary_problem)

    missing_reasons: dict[str, str] = {}
    for cp_id in required_ids:
        if any(entry["checkpoint"] == cp_id for entry in legal):
            continue
        reasons = _dedupe(failures.get(cp_id, []))
        if not reasons:
            reasons = ["缺少该检查点的证据引用"]
        missing_reasons[cp_id] = f"{cp_id}：{'；'.join(reasons)}"
    return legal, missing_reasons


def evidence_reference_problems(
    case: Case,
    data: dict[str, Any],
    observed_steps: set[int],
    *,
    step_texts: Mapping[int, str] | None = None,
) -> list[str]:
    """Describe unfinished evidence references for a PASS/FAIL payload.

    Returns an empty list when every ``evidence_required`` checkpoint has at
    least one legal reference (verbatim id, observed integer step, non-empty
    positively observed summary whose quoted visible text matches the step's
    observation text when ``step_texts`` is provided). This is used to drive
    the runner's single limited re-judgment; final validation still goes
    through :func:`finalize_verdict`.
    """
    if not isinstance(data, dict):
        return []
    raw_verdict = data.get("verdict")
    verdict = raw_verdict.strip().upper() if isinstance(raw_verdict, str) else ""
    if verdict not in ("PASS", "FAIL"):
        return []

    required_ids = [cp.id for cp in case.evidence_required]
    conditions = {cp.id: cp.when for cp in case.evidence_required}
    _legal, missing_by_checkpoint = _normalize_evidence(
        data.get("evidence"),
        required_ids,
        observed_steps,
        conditions,
        step_texts=step_texts,
    )
    if not missing_by_checkpoint:
        return []

    problems = [
        missing_by_checkpoint[cp_id]
        for cp_id in required_ids
        if cp_id in missing_by_checkpoint
    ]
    required_set = set(required_ids)
    entries = data.get("evidence")
    if not isinstance(entries, list):
        entries = []

    mismatched: list[str] = []
    non_string = False
    for item in entries:
        if not isinstance(item, dict):
            continue
        checkpoint = item.get("checkpoint")
        if isinstance(checkpoint, str):
            text = checkpoint.strip()
            if text and checkpoint not in required_set:
                if checkpoint not in mismatched:
                    mismatched.append(checkpoint)
        elif checkpoint is not None:
            non_string = True
    if mismatched:
        shown = "、".join(repr(item[:80]) for item in mismatched[:5])
        suffix = " 等" if len(mismatched) > 5 else ""
        problems.append(
            f"evidence 中存在未匹配的检查点引用：{shown}{suffix}；"
            f"合法检查点 id：{'、'.join(required_ids)}"
        )
    if non_string:
        problems.append("evidence 中存在非字符串的 checkpoint")
    return problems


def _normalize_ux_findings(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        title = _text(item.get("title"))
        detail = _text(item.get("detail"))
        if not title and not detail:
            continue
        step = item.get("step")
        if not (isinstance(step, int) and not isinstance(step, bool)):
            step = None
        out.append({"title": title, "detail": detail, "step": step})
    return out


def finalize_verdict(
    case: Case,
    data: dict[str, Any],
    observed_steps: set[int],
    *,
    operator_finished_by: str,
    operator_summary: str,
    redact_literals: Iterable[str] = (),
    step_texts: Mapping[int, str] | None = None,
) -> dict[str, Any]:
    """Validate a parsed judge payload and build the verdicts.json entry."""
    literals = tuple(str(item) for item in redact_literals if str(item))
    if not isinstance(data, dict):
        data = {}

    raw_verdict = data.get("verdict")
    verdict = raw_verdict.strip().upper() if isinstance(raw_verdict, str) else ""
    reason = _text(data.get("reason"))
    judge_missing = _dedupe(data.get("missing") if isinstance(data.get("missing"), list) else [])
    required_ids = [cp.id for cp in case.evidence_required]
    conditions = {cp.id: cp.when for cp in case.evidence_required}
    legal_evidence, missing_by_checkpoint = _normalize_evidence(
        data.get("evidence"),
        required_ids,
        observed_steps,
        conditions,
        step_texts=step_texts,
    )
    ux_findings = _normalize_ux_findings(data.get("ux_findings"))

    issue: dict[str, Any] | None = None
    issue_incomplete = False
    if verdict == "FAIL":
        raw_issue = data.get("issue")
        category = raw_issue.get("category") if isinstance(raw_issue, dict) else None
        signature = raw_issue.get("signature") if isinstance(raw_issue, dict) else None
        if (
            isinstance(raw_issue, dict)
            and category in ISSUE_CATEGORIES
            and isinstance(signature, str)
            and signature.strip()
        ):
            issue = {
                "category": category,
                "priority": PRIORITY_BY_CATEGORY[category],
                "title": _text(raw_issue.get("title")) or case.title,
                "signature": signature.strip(),
                "impact": _text(raw_issue.get("impact"))
                or reason
                or case.acceptance.fail_when,
                "expected": _text(raw_issue.get("expected")) or case.acceptance.pass_when,
                "actual": _text(raw_issue.get("actual"))
                or reason
                or case.acceptance.fail_when,
                "fix_goal": _text(raw_issue.get("fix_goal"))
                or f"使结果满足通过条件：{case.acceptance.pass_when}",
            }
        else:
            issue_incomplete = True

    downgrade_missing: list[str] = []
    if verdict not in ALLOWED_VERDICTS:
        downgrade_missing.append(f"判定输出不完整：verdict={raw_verdict!r}")
        result = "BLOCKED"
        reason_out = (
            f"判定未通过核心校验，降级为 BLOCKED：{reason}"
            if reason
            else "判定未通过核心校验，降级为 BLOCKED"
        )
        issue = None
        missing_out = _dedupe(downgrade_missing + judge_missing)
    elif verdict in ("PASS", "FAIL"):
        evidence_missing = [
            missing_by_checkpoint[cp_id]
            for cp_id in required_ids
            if cp_id in missing_by_checkpoint
        ]
        downgrade_missing.extend(evidence_missing)
        if verdict == "FAIL" and issue_incomplete:
            downgrade_missing.append("判定输出不完整：issue")
        if downgrade_missing:
            result = "BLOCKED"
            reason_out = (
                f"判定未通过核心校验，降级为 BLOCKED：{reason}"
                if reason
                else "判定未通过核心校验，降级为 BLOCKED"
            )
            issue = None
            missing_out = _dedupe(downgrade_missing + judge_missing)
        else:
            result = verdict
            reason_out = reason
            missing_out = []
            if result == "PASS":
                issue = None
    else:  # BLOCKED
        result = "BLOCKED"
        reason_out = reason
        issue = None
        missing_out = judge_missing
        if not missing_out:
            missing_out = [reason or "缺少判定所需的证据或条件"]

    if result == "BLOCKED" and not missing_out:
        missing_out = [reason_out or "缺少判定所需的证据或条件"]

    verdict_dict: dict[str, Any] = {
        "case_id": case.case_id,
        "user_id": case.user_id,
        "result": result,
        "reason": reason_out,
        "missing": missing_out,
        "evidence": legal_evidence,
        "ux_findings": ux_findings,
        "issue": issue if result == "FAIL" else None,
        "operator": {
            "finished_by": operator_finished_by,
            "summary": operator_summary or "",
        },
        "judged_at": utc_now(),
    }
    return _redact_verdict(verdict_dict, literals)


def blocked_verdict(
    case: Case,
    *,
    reason: str,
    missing: Iterable[str],
    operator_finished_by: str,
    operator_summary: str,
    redact_literals: Iterable[str] = (),
) -> dict[str, Any]:
    literals = tuple(str(item) for item in redact_literals if str(item))
    reason_text = _text(reason) or "无法验证"
    missing_list = _dedupe(missing)
    if not missing_list:
        missing_list = [reason_text]
    verdict_dict = {
        "case_id": case.case_id,
        "user_id": case.user_id,
        "result": "BLOCKED",
        "reason": reason_text,
        "missing": missing_list,
        "evidence": [],
        "ux_findings": [],
        "issue": None,
        "operator": {
            "finished_by": operator_finished_by,
            "summary": operator_summary or "",
        },
        "judged_at": utc_now(),
    }
    return _redact_verdict(verdict_dict, literals)


def not_run_verdict(
    case: Case,
    *,
    reason: str = "停止时尚未开始",
    operator_finished_by: str = "stopped",
    redact_literals: Iterable[str] = (),
) -> dict[str, Any]:
    literals = tuple(str(item) for item in redact_literals if str(item))
    verdict_dict = {
        "case_id": case.case_id,
        "user_id": case.user_id,
        "result": "NOT_RUN",
        "reason": _text(reason) or "停止时尚未开始",
        "missing": [],
        "evidence": [],
        "ux_findings": [],
        "issue": None,
        "operator": {
            "finished_by": operator_finished_by,
            "summary": "",
        },
        "judged_at": utc_now(),
    }
    return _redact_verdict(verdict_dict, literals)
