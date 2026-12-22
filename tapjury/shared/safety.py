"""Runtime safety helpers (owned by TJLead).

Irreversible actions (real payments, external sends, unauthorized deletion or
publishing and other destructive operations) are forbidden. Plans can never
enable them (``Safety.allow_irreversible`` must stay false); in addition every
executor must refuse UI targets matching the built-in patterns below (plus
optional plan-specific extra patterns) before executing a click/select.

See docs/contracts.md section 15.1.
"""
from __future__ import annotations

import ipaddress
import socket
from typing import Callable, Iterable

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
    "pay",
    "payment",
    "订阅",
    "续费",
    "subscribe",
    "renew",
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
    "remove",
    "clear",
    "erase",
    "确认删除",
    "confirm delete",
    # external sending (specific phrases before the bare verb)
    "发送邮件",
    "发送短信",
    "发送消息",
    "群发",
    "外发",
    "确认发送",
    "send email",
    "send mail",
    "send message",
    "confirm send",
    "发送",
    "send",
    # publishing / public sharing
    "发布",
    "公开分享",
    "分享到",
    "publish",
    "share publicly",
    "post publicly",
    "确认发布",
    "确认支付",
    "确认付款",
    "confirm payment",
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


def is_public_ip(address: str) -> bool:
    """True only for public unicast IPs.

    Rejects loopback, private, CGNAT/shared (100.64.0.0/10), link-local,
    metadata, reserved, multicast and unspecified addresses, including
    IPv4-mapped IPv6 forms (``::ffff:a.b.c.d``). ``is_global`` is required so
    shared/reserved ranges that lack ``is_private`` (e.g. CGNAT) still fail.
    """
    text = str(address or "").strip()
    if not text:
        return False
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if not ip.is_global:
        return False
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
        or str(ip) == "169.254.169.254"
    )


def resolve_public_host(
    hostname: str, getaddrinfo: Callable[..., list] | None = None
) -> bool:
    """Resolve hostname and require every address to be public unicast."""
    host = (hostname or "").strip().lower()
    if not host or host == "localhost" or host.endswith(".localhost"):
        return False
    resolver = getaddrinfo or socket.getaddrinfo
    try:
        infos = resolver(host, None, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    if not infos:
        return False
    return all(is_public_ip(str(info[4][0])) for info in infos)
