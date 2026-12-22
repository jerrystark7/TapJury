"""Stable participant short names and roles (T-039, aligned with T-036 B4).

The live page resolves identities with ``resolveIdentity`` in
``web/live/live.js``:

- a raw name containing ``·`` or ``•`` keeps its explicit split into short name
  and role;
- otherwise user ids ``U1``..``U5`` map to brand short names and the original
  name is kept as the role;
- unknown user ids use the original name as the short name (falling back to
  the id, with no role);
- missing names map known ids to their brand short name, else the id itself.

Reports expose the deterministic result as ``user_short_name`` / ``user_role``
next to the unchanged ``user_name`` so old readers keep working, while the
report page and ``report.md`` can fall back to the same resolution when reading
legacy ``report.json`` files.
"""
from __future__ import annotations

from typing import Any

BRAND_SHORT_NAMES = {
    "U1": "小禾",
    "U2": "阿迅",
    "U3": "小岚",
    "U4": "阿简",
    "U5": "安安",
}


def split_user_name(raw_name: Any) -> tuple[str, str]:
    """Split ``"短名·角色"`` / ``"短名•角色"`` into trimmed ``(short, role)``."""
    text = str(raw_name or "").strip()
    for index, ch in enumerate(text):
        if ch in ("·", "•"):
            if index > 0:
                return text[:index].strip(), text[index + 1 :].strip()
            return text, ""
    return text, ""


def _brand_short_name(user_id: str) -> str:
    if not user_id:
        return ""
    return BRAND_SHORT_NAMES.get(user_id) or BRAND_SHORT_NAMES.get(user_id.upper(), "")


def resolve_user_identity(user_id: Any, raw_name: Any) -> tuple[str, str]:
    """Return deterministic ``(user_short_name, user_role)`` for one participant."""
    uid = str(user_id or "").strip()
    raw = str(raw_name or "").strip()
    if raw:
        short, role = split_user_name(raw)
        if short and role:
            return short, role
        mapped = _brand_short_name(uid)
        if mapped:
            return mapped, raw
        return raw, ""
    mapped = _brand_short_name(uid)
    if mapped:
        return mapped, ""
    return uid, ""


def identity_fields(record: Any) -> tuple[str, str]:
    """Resolve identity from a report record, preferring existing builder fields."""
    if not isinstance(record, dict):
        return "", ""
    short = record.get("user_short_name")
    if isinstance(short, str):
        role = record.get("user_role")
        return short.strip(), role.strip() if isinstance(role, str) else ""
    return resolve_user_identity(record.get("user_id"), record.get("user_name"))
