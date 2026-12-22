"""Sensitive-data redaction (owned by TJLead). See docs/contracts.md section 13."""
from __future__ import annotations

import re
from typing import Any, Iterable

_HOME_RE = re.compile(r"(?:/Users|/home)/[^/\s\"'\\]+")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SECRET_RES = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{8,}"),
)


def redact_text(text: str, extra_literals: Iterable[str] = ()) -> str:
    if not isinstance(text, str) or not text:
        return text
    for literal in extra_literals:
        if literal:
            text = text.replace(literal, "[redacted]")
    text = _HOME_RE.sub("~", text)
    text = _EMAIL_RE.sub("[redacted-email]", text)
    for pattern in _SECRET_RES:
        text = pattern.sub("[redacted-secret]", text)
    return text


def redact_obj(value: Any, extra_literals: Iterable[str] = ()) -> Any:
    if isinstance(value, str):
        return redact_text(value, extra_literals)
    if isinstance(value, list):
        return [redact_obj(item, extra_literals) for item in value]
    if isinstance(value, dict):
        return {key: redact_obj(item, extra_literals) for key, item in value.items()}
    return value
