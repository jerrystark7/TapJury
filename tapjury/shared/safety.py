"""Runtime safety helpers (owned by TJLead).

Irreversible actions (real payments, external sends, unauthorized deletion or
publishing and other destructive operations) are forbidden. Plans can never
enable them (``Safety.allow_irreversible`` must stay false); in addition every
executor must refuse UI targets matching the built-in patterns below (plus
optional plan-specific extra patterns) before executing a click/select.

See docs/contracts.md section 15.1.
"""
from __future__ import annotations

from typing import Iterable

SAFETY_BLOCKED_PREFIX = "safety-blocked:"

# Matched as case-insensitive substrings against the target element's visible
# name and current value (never against the whole page text).
DEFAULT_IRREVERSIBLE_PATTERNS: tuple[str, ...] = (
    # payments / money movement
    "支付",
    "付款",
    "立即支付",
    "确认支付",
    "购买",
    "立即购买",
    "下单",
    "提交订单",
    "确认订单",
    "结算",
    "转账",
    "汇款",
    "充值",
    "提现",
    "pay now",
    "checkout",
    "place order",
    "buy now",
    "purchase",
    "transfer money",
    "withdraw",
    # deletion / account destruction
    "删除",
    "永久删除",
    "彻底删除",
    "清空",
    "注销账号",
    "注销账户",
    "注销",
    "delete",
    "remove account",
    "erase",
    # external sending
    "发送邮件",
    "发送短信",
    "群发",
    "外发",
    "发送消息",
    "send email",
    "send mail",
    "send message",
    # publishing / public sharing
    "发布",
    "公开分享",
    "分享到",
    "publish",
    "share publicly",
    "post publicly",
)


def match_irreversible(
    *texts: str | None, extra_patterns: Iterable[str] = ()
) -> str | None:
    """Return the first matched pattern if any text names an irreversible action."""
    patterns: list[str] = list(DEFAULT_IRREVERSIBLE_PATTERNS)
    for extra in extra_patterns or ():
        if isinstance(extra, str) and extra.strip():
            patterns.append(extra.strip())
    haystacks = [
        str(text).casefold() for text in texts if isinstance(text, str) and text
    ]
    if not haystacks:
        return None
    for pattern in patterns:
        needle = pattern.casefold()
        if any(needle in haystack for haystack in haystacks):
            return pattern
    return None
