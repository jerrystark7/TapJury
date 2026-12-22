from __future__ import annotations

import socket

from tapjury.shared.safety import is_public_ip, resolve_public_host


def test_is_public_ip_rejects_cgnat_and_non_public_ranges() -> None:
    # 100.64.0.0/10 (CGNAT / shared address space) and cloud metadata addresses
    # must never be treated as public unicast, including IPv4-mapped IPv6.
    for bad in (
        "100.64.0.1",
        "100.100.100.200",
        "100.127.255.254",
        "::ffff:100.64.0.1",
        "[::ffff:100.64.0.1]",
        "127.0.0.1",
        "::1",
        "0.0.0.0",
        "10.0.0.1",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "::ffff:127.0.0.1",
        "198.18.0.1",
        "192.0.2.1",
        "fe80::1",
        "fc00::1",
        "ff02::1",
        "",
        "not-an-ip",
    ):
        assert is_public_ip(bad) is False, bad
    for good in (
        "8.8.8.8",
        "93.184.216.34",
        "2606:4700:4700::1111",
        "::ffff:8.8.8.8",
        "2001:4860:4860::8888",
    ):
        assert is_public_ip(good) is True, good


def test_resolve_public_host_rejects_resolution_to_cgnat() -> None:
    def fake_getaddrinfo(host: str, *_args, **_kwargs):
        table = {
            "public.example": ["93.184.216.34"],
            "cgnat.example": ["100.64.0.1"],
            "mapped-cgnat.example": ["::ffff:100.64.0.1"],
            "mixed.example": ["93.184.216.34", "100.100.100.200"],
        }
        if host not in table:
            raise OSError("unknown host")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in table[host]]

    assert resolve_public_host("public.example", getaddrinfo=fake_getaddrinfo) is True
    assert resolve_public_host("cgnat.example", getaddrinfo=fake_getaddrinfo) is False
    assert resolve_public_host("mapped-cgnat.example", getaddrinfo=fake_getaddrinfo) is False
    assert resolve_public_host("mixed.example", getaddrinfo=fake_getaddrinfo) is False
    assert resolve_public_host("unknown.example", getaddrinfo=fake_getaddrinfo) is False
