"""UNIT TESTS ONLY for tapjury.device.capabilities() (T-018).

These tests use fake readiness snapshots / fake backend flags to exercise the
capability-status logic. They are NOT real-device or desktop run evidence.
On this machine Freefall.app is not installed and its permissions are not
granted, so desktop is ``blocked`` (never ``ready``); Android/iOS stay
``not_verified``. No test here calls Freefall MCP tools, captures the screen,
makes network calls or changes system authorization.
"""
from __future__ import annotations

import inspect
import socket
import subprocess
import urllib.request
from pathlib import Path

import pytest

import tapjury.device as device
import tapjury.device.capabilities as caps_module
from tapjury.device import (
    CAPABILITY_PLATFORMS,
    CAPABILITY_STATUSES,
    DESKTOP_VIA,
    FREE_FALL_BACKEND_VERIFIED,
    MOBILE_VIA,
    FreefallReadiness,
    capabilities,
    desktop_capability,
    probe_freefall_readiness,
)

ENTRY_KEYS = {"status", "via", "reason", "recovery"}


def make_readiness(**overrides) -> FreefallReadiness:
    """Fake readiness snapshot for unit tests - not a real probe result."""
    data = {
        "app_path": "/Applications/Freefall.app",
        "app_installed": True,
        "cli_path": "/usr/local/bin/freefall",
        "readiness_file": "/home/tester/Library/Application Support/Freefall/readiness.json",
        "screen_recording": True,
        "accessibility": True,
        "microphone": "allowed",
        "problems": (),
        "blockers": (),
    }
    data.update(overrides)
    return FreefallReadiness(**data)


def missing_machine_readiness() -> FreefallReadiness:
    """Fake snapshot mirroring the current blocked machine (Freefall.app absent)."""
    return FreefallReadiness(
        app_path=None,
        app_installed=False,
        cli_path=None,
        readiness_file=None,
        screen_recording=None,
        accessibility=None,
        microphone=None,
        problems=(),
        blockers=(
            "Freefall.app is not installed in /Applications or ~/Applications; "
            "the macOS app is Freefall's only live input backend (without it the MCP layer is dry-run only)",
            "Freefall.app has not recorded its permissions "
            "(~/Library/Application Support/Freefall/readiness.json missing or unreadable); "
            "open Freefall.app once and grant its permissions",
        ),
    )


def test_constants_and_exports_unit() -> None:
    assert CAPABILITY_PLATFORMS == ("desktop", "android", "ios")
    assert CAPABILITY_STATUSES == ("blocked", "not_verified", "ready")
    assert DESKTOP_VIA == "freefall"
    assert MOBILE_VIA == "appium"
    assert FREE_FALL_BACKEND_VERIFIED is False
    assert device.capabilities is capabilities


def test_capabilities_exact_structure_and_keys_unit() -> None:
    caps = capabilities(readiness_probe=missing_machine_readiness)
    assert list(caps) == ["desktop", "android", "ios"]
    assert set(caps) == {"desktop", "android", "ios"}
    for platform in ("desktop", "android", "ios"):
        entry = caps[platform]
        assert set(entry) == ENTRY_KEYS
        assert entry["status"] in CAPABILITY_STATUSES
        assert isinstance(entry["via"], str) and entry["via"]
        assert isinstance(entry["reason"], str) and entry["reason"].strip()
        assert isinstance(entry["recovery"], str) and entry["recovery"].strip()
    assert caps["desktop"]["via"] == "freefall"
    assert caps["android"]["via"] == "appium"
    assert caps["ios"]["via"] == "appium"


def test_capabilities_desktop_blocked_when_app_missing_unit() -> None:
    calls = {"n": 0}

    def probe() -> FreefallReadiness:
        calls["n"] += 1
        return missing_machine_readiness()

    caps = capabilities(readiness_probe=probe)
    assert calls["n"] == 1
    desktop = caps["desktop"]
    assert desktop["status"] == "blocked"
    assert desktop["via"] == "freefall"
    reason = desktop["reason"]
    assert "Freefall.app" in reason and "未安装" in reason
    assert "Screen Recording" in reason
    assert "Accessibility" in reason
    assert "Input Monitoring" in reason
    assert "readiness.json" in reason
    recovery = desktop["recovery"]
    assert "Freefall.app" in recovery
    assert "Screen Recording" in recovery
    assert "Accessibility" in recovery
    assert "Input Monitoring" in recovery
    assert "readiness.json" in recovery


def test_capabilities_desktop_blocked_when_readiness_missing_unit() -> None:
    readiness = make_readiness(readiness_file=None, screen_recording=None, accessibility=None)
    caps = capabilities(readiness_probe=lambda: readiness)
    desktop = caps["desktop"]
    assert desktop["status"] == "blocked"
    assert "readiness.json" in desktop["reason"]
    assert desktop["recovery"].strip()


def test_capabilities_desktop_blocked_when_permissions_missing_unit() -> None:
    both = make_readiness(screen_recording=False, accessibility=False)
    caps = capabilities(readiness_probe=lambda: both)
    assert caps["desktop"]["status"] == "blocked"
    assert "Screen Recording 权限未授予" in caps["desktop"]["reason"]
    assert "Accessibility" in caps["desktop"]["reason"]

    sr_only = make_readiness(screen_recording=False, accessibility=True)
    reason = capabilities(readiness_probe=lambda: sr_only)["desktop"]["reason"]
    assert "Screen Recording 权限未授予" in reason
    assert "Accessibility" not in reason

    ax_only = make_readiness(screen_recording=True, accessibility=False)
    reason = capabilities(readiness_probe=lambda: ax_only)["desktop"]["reason"]
    assert "Accessibility" in reason
    assert "Screen Recording" not in reason


def test_capabilities_desktop_blocked_when_problem_reported_unit() -> None:
    readiness = make_readiness(problems=("screen-recording",))
    caps = capabilities(readiness_probe=lambda: readiness)
    assert caps["desktop"]["status"] == "blocked"
    assert "screen-recording" in caps["desktop"]["reason"]


def test_capabilities_desktop_blocked_when_input_monitoring_missing_unit() -> None:
    caps = capabilities(
        readiness_probe=lambda: make_readiness(),
        backend_verified=True,
        input_monitoring=False,
    )
    desktop = caps["desktop"]
    assert desktop["status"] == "blocked"
    assert "Input Monitoring" in desktop["reason"]
    assert "Input Monitoring" in desktop["recovery"]


def test_capabilities_desktop_respects_readiness_blockers_unit() -> None:
    readiness = make_readiness(blockers=("probe-reported blocker",))
    caps = capabilities(readiness_probe=lambda: readiness)
    assert caps["desktop"]["status"] == "blocked"
    assert "probe-reported blocker" in caps["desktop"]["reason"]


def test_capabilities_desktop_not_verified_when_files_ok_but_no_real_backend_unit() -> None:
    # Fake readiness snapshot only: desktop is NOT verified on this machine.
    caps = capabilities(readiness_probe=lambda: make_readiness())
    desktop = caps["desktop"]
    assert desktop["status"] == "not_verified"
    assert desktop["status"] != "ready"
    assert "真实 Freefall MCP 后端尚未实现" in desktop["reason"]
    assert "未验证" in desktop["reason"]
    assert "Input Monitoring 尚未确认" in desktop["reason"]
    assert desktop["recovery"].strip()

    confirmed = capabilities(
        readiness_probe=lambda: make_readiness(), input_monitoring=True
    )
    assert confirmed["desktop"]["status"] == "not_verified"
    # Production default never returns ready even with perfect-looking files.
    assert capabilities(readiness_probe=lambda: make_readiness())["desktop"]["status"] != "ready"


def test_capabilities_desktop_fake_ready_path_unit() -> None:
    """Fake probe + fake backend flag: exercises the ready branch ONLY.

    This is a unit test of the status logic. It is NOT real-device evidence;
    on this machine the real Freefall backend is unimplemented and desktop is
    blocked/not_verified.
    """
    caps = capabilities(
        readiness_probe=lambda: make_readiness(),
        backend_verified=True,
        input_monitoring=True,
    )
    desktop = caps["desktop"]
    assert desktop["status"] == "ready"
    assert set(desktop) == ENTRY_KEYS
    assert desktop["via"] == "freefall"
    assert desktop["reason"].strip()
    assert desktop["recovery"].strip()
    assert "真实 Freefall MCP 后端已实现并通过真实验证" in desktop["reason"]


def test_capabilities_desktop_not_verified_when_input_monitoring_unconfirmed_unit() -> None:
    caps = capabilities(
        readiness_probe=lambda: make_readiness(),
        backend_verified=True,
        input_monitoring=None,
    )
    desktop = caps["desktop"]
    assert desktop["status"] == "not_verified"
    assert "Input Monitoring" in desktop["reason"]
    assert "Input Monitoring" in desktop["recovery"]


def test_desktop_capability_direct_fake_probe_unit() -> None:
    entry = desktop_capability(make_readiness(), backend_verified=False, input_monitoring=None)
    assert set(entry) == ENTRY_KEYS
    assert entry["status"] == "not_verified"
    blocked = desktop_capability(missing_machine_readiness())
    assert blocked["status"] == "blocked"


def test_capabilities_android_ios_fixed_not_verified_unit() -> None:
    caps = capabilities(readiness_probe=lambda: make_readiness(), backend_verified=True, input_monitoring=True)
    for platform in ("android", "ios"):
        entry = caps[platform]
        assert entry["status"] == "not_verified"
        assert entry["via"] == "appium"
        assert set(entry) == ENTRY_KEYS
        assert "未验证" in entry["reason"]
        assert entry["recovery"].strip()
        assert "tested_in_this_run" not in entry["status"]
    assert caps["android"]["reason"] != caps["ios"]["reason"]
    assert "Web" in caps["android"]["reason"]
    assert "Web" in caps["ios"]["reason"]


def test_capabilities_current_machine_read_only_unit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Real probe on this machine (read-only filesystem checks only)."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("TAPJURY_FREEFALL_APP", str(tmp_path / "missing.app"))
    monkeypatch.setenv("TAPJURY_FREEFALL_BIN", str(tmp_path / "missing-freefall"))
    caps = capabilities()
    assert set(caps) == {"desktop", "android", "ios"}
    desktop = caps["desktop"]
    assert desktop["status"] in CAPABILITY_STATUSES
    assert desktop["status"] != "ready"  # FREE_FALL_BACKEND_VERIFIED is False
    assert desktop["reason"].strip()
    assert desktop["recovery"].strip()
    readiness = probe_freefall_readiness()
    if not readiness.app_installed:
        assert desktop["status"] == "blocked"
        for token in ("Freefall.app", "未安装", "Screen Recording", "Accessibility", "Input Monitoring"):
            assert token in desktop["reason"]
    elif not readiness.ready:
        assert desktop["status"] == "blocked"
    assert list(home.iterdir()) == []  # probe creates nothing


def test_capabilities_idempotent_and_fresh_dicts_unit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("TAPJURY_FREEFALL_APP", str(tmp_path / "missing.app"))
    monkeypatch.setenv("TAPJURY_FREEFALL_BIN", str(tmp_path / "missing-freefall"))
    first = capabilities()
    second = capabilities()
    assert first == second
    assert first is not second
    assert first["desktop"] is not second["desktop"]
    assert first["android"] is not second["android"]
    assert first["ios"] is not second["ios"]
    first["desktop"]["reason"] = "mutated"
    first["android"]["status"] = "ready"
    third = capabilities()
    assert third["desktop"]["reason"] != "mutated"
    assert third["android"]["status"] == "not_verified"
    assert list(home.iterdir()) == []


def test_capabilities_no_subprocess_network_or_capture_unit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("TAPJURY_FREEFALL_APP", str(tmp_path / "missing.app"))
    monkeypatch.setenv("TAPJURY_FREEFALL_BIN", str(tmp_path / "missing-freefall"))

    def boom(*args, **kwargs):
        raise AssertionError("capabilities() must not spawn processes or touch the network")

    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket.socket, "connect", boom)
    monkeypatch.setattr(urllib.request, "urlopen", boom)

    caps = capabilities()
    assert caps["desktop"]["status"] == "blocked"
    assert list(home.iterdir()) == []


def test_capabilities_module_has_no_forbidden_mcp_or_capture_paths_unit() -> None:
    source = inspect.getsource(caps_module)
    for token in (
        "freefall_observe",
        "freefall_act",
        "freefall_run_task",
        "freefall_decide",
        "freefall_point",
        "freefall_set_mode",
        "subprocess",
        "urllib",
        "socket",
        "Capturer",
        "ScreenCaptureKit",
    ):
        assert token not in source, f"capabilities module must not reference {token!r}"
    assert "probe_freefall_readiness" in source
