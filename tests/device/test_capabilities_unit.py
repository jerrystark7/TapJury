"""UNIT TESTS ONLY for tapjury.device.capabilities() (T-018; T-029 v2).

These tests use fake readiness snapshots / fake backend flags to exercise the
capability-status logic. They are NOT real-device or desktop run evidence.
On this machine Freefall.app is not installed and its permissions are not
granted, so desktop is ``blocked`` (never ``ready``); Android/iOS stay
``not_verified``. Production calls always return ``verified=False``.
No test here calls Freefall MCP tools, captures the screen, makes network
calls or changes system authorization.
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

OLD_ENTRY_KEYS = {"status", "via", "reason", "recovery"}
ENTRY_KEYS = OLD_ENTRY_KEYS | {"missing", "next_step", "details", "verified"}
PLATFORMS = ("desktop", "android", "ios")
TOP_LEVEL_KEYS = {"desktop", "android", "ios", "local_executor"}
LOCAL_EXECUTOR_KEYS = {"required", "note", "detect"}
LOCAL_EXECUTOR_EXPECTED = {
    "required": True,
    "note": "访客的 localhost、桌面 App 与真机只经访客本人连接的本地 TapJury 执行器运行；云服务不代访客访问本机目标",
    "detect": "local serve /api/health public=false → 本地执行器；public=true → 云端执行器",
}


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


def assert_entry_shape(entry: dict, *, expect_verified: bool = False) -> None:
    """Check old + new entry fields and their exact types."""
    assert set(entry) == ENTRY_KEYS
    assert OLD_ENTRY_KEYS <= set(entry)
    assert isinstance(entry["status"], str) and entry["status"] in CAPABILITY_STATUSES
    assert isinstance(entry["via"], str) and entry["via"]
    assert isinstance(entry["reason"], str) and entry["reason"].strip()
    assert isinstance(entry["recovery"], str) and entry["recovery"].strip()
    assert isinstance(entry["missing"], list)
    assert all(isinstance(item, str) and item.strip() for item in entry["missing"])
    assert isinstance(entry["next_step"], str) and entry["next_step"].strip()
    assert isinstance(entry["details"], str) and entry["details"].strip()
    assert type(entry["verified"]) is bool
    assert entry["verified"] is expect_verified


def test_constants_and_exports_unit() -> None:
    assert CAPABILITY_PLATFORMS == ("desktop", "android", "ios")
    assert CAPABILITY_STATUSES == ("blocked", "not_verified", "ready")
    assert DESKTOP_VIA == "freefall"
    assert MOBILE_VIA == "appium"
    assert FREE_FALL_BACKEND_VERIFIED is False
    assert device.capabilities is capabilities


def test_capabilities_exact_structure_and_keys_unit() -> None:
    caps = capabilities(readiness_probe=missing_machine_readiness)
    assert list(caps) == ["desktop", "android", "ios", "local_executor"]
    assert set(caps) == TOP_LEVEL_KEYS
    for platform in PLATFORMS:
        entry = caps[platform]
        assert_entry_shape(entry, expect_verified=False)
    assert caps["desktop"]["via"] == "freefall"
    assert caps["android"]["via"] == "appium"
    assert caps["ios"]["via"] == "appium"

    local_executor = caps["local_executor"]
    assert isinstance(local_executor, dict)
    assert set(local_executor) == LOCAL_EXECUTOR_KEYS
    assert local_executor == LOCAL_EXECUTOR_EXPECTED
    assert local_executor["required"] is True
    assert isinstance(local_executor["note"], str) and local_executor["note"].strip()
    assert isinstance(local_executor["detect"], str) and local_executor["detect"].strip()
    assert "public=false" in local_executor["detect"]
    assert "public=true" in local_executor["detect"]
    assert "本地执行器" in local_executor["detect"]
    assert "云端执行器" in local_executor["detect"]


def test_capabilities_local_executor_is_pure_data_and_fresh_unit() -> None:
    caps = capabilities(readiness_probe=missing_machine_readiness)
    local_executor = caps["local_executor"]
    for key in ("required", "note", "detect"):
        value = local_executor[key]
        assert isinstance(value, (bool, str))
        assert not callable(value)
    assert "不代访客访问本机目标" in local_executor["note"]

    first = capabilities(readiness_probe=missing_machine_readiness)
    second = capabilities(readiness_probe=missing_machine_readiness)
    assert first["local_executor"] is not second["local_executor"]
    assert first["local_executor"] == second["local_executor"]
    first["local_executor"]["note"] = "mutated"
    first["local_executor"]["required"] = False
    third = capabilities(readiness_probe=missing_machine_readiness)
    assert third["local_executor"] == LOCAL_EXECUTOR_EXPECTED


def test_capabilities_production_never_verified_unit() -> None:
    assert FREE_FALL_BACKEND_VERIFIED is False
    for probe in (missing_machine_readiness, make_readiness):
        for kwargs in ({}, {"input_monitoring": True}, {"input_monitoring": False}):
            caps = capabilities(readiness_probe=probe, **kwargs)
            for platform in PLATFORMS:
                assert caps[platform]["verified"] is False
                assert caps[platform]["status"] != "ready"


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
    assert desktop["verified"] is False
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
    missing = desktop["missing"]
    assert "未安装 Freefall.app" in missing
    assert any("readiness.json" in item for item in missing)
    assert any(
        "Screen Recording" in item and "Accessibility" in item and "Input Monitoring" in item
        for item in missing
    )
    assert "安装并启动 Freefall.app" in desktop["next_step"]
    details = desktop["details"]
    assert "Freefall.app" in details and "未安装" in details
    assert "~/Library/Application Support/Freefall/readiness.json" in details
    assert "backend_verified=False" in details
    assert "verified=False" in details
    assert "/Users/" not in details


def test_capabilities_desktop_blocked_when_readiness_missing_unit() -> None:
    readiness = make_readiness(readiness_file=None, screen_recording=None, accessibility=None)
    caps = capabilities(readiness_probe=lambda: readiness)
    desktop = caps["desktop"]
    assert desktop["status"] == "blocked"
    assert desktop["verified"] is False
    assert "readiness.json" in desktop["reason"]
    assert desktop["recovery"].strip()
    assert any("readiness.json" in item for item in desktop["missing"])
    assert any("Screen Recording" in item for item in desktop["missing"])
    assert any("Accessibility" in item for item in desktop["missing"])
    assert "打开 Freefall.app" in desktop["next_step"]
    assert "readiness.json" in desktop["details"]
    assert "缺失或不可读" in desktop["details"]


def test_capabilities_desktop_blocked_when_permissions_missing_unit() -> None:
    both = make_readiness(screen_recording=False, accessibility=False)
    caps_both = capabilities(readiness_probe=lambda: both)
    both_entry = caps_both["desktop"]
    assert both_entry["status"] == "blocked"
    assert both_entry["verified"] is False
    assert "Screen Recording 权限未授予" in both_entry["reason"]
    assert "Accessibility" in both_entry["reason"]
    assert any("Screen Recording" in item for item in both_entry["missing"])
    assert any("Accessibility" in item for item in both_entry["missing"])
    assert "Screen Recording" in both_entry["next_step"]
    assert "Accessibility" in both_entry["next_step"]

    sr_only = make_readiness(screen_recording=False, accessibility=True)
    caps_sr = capabilities(readiness_probe=lambda: sr_only)
    reason = caps_sr["desktop"]["reason"]
    assert "Screen Recording 权限未授予" in reason
    assert "Accessibility" not in reason
    assert caps_sr["desktop"]["verified"] is False
    assert any("Screen Recording" in item for item in caps_sr["desktop"]["missing"])
    assert not any("Accessibility" in item for item in caps_sr["desktop"]["missing"])

    ax_only = make_readiness(screen_recording=True, accessibility=False)
    caps_ax = capabilities(readiness_probe=lambda: ax_only)
    reason = caps_ax["desktop"]["reason"]
    assert "Accessibility" in reason
    assert "Screen Recording" not in reason
    assert caps_ax["desktop"]["verified"] is False
    assert any("Accessibility" in item for item in caps_ax["desktop"]["missing"])
    assert not any("Screen Recording" in item for item in caps_ax["desktop"]["missing"])


def test_capabilities_desktop_blocked_when_problem_reported_unit() -> None:
    readiness = make_readiness(problems=("screen-recording",))
    caps = capabilities(readiness_probe=lambda: readiness)
    desktop = caps["desktop"]
    assert desktop["status"] == "blocked"
    assert desktop["verified"] is False
    assert "screen-recording" in desktop["reason"]
    assert any("screen-recording" in item and "问题" in item for item in desktop["missing"])
    assert "problems" in desktop["next_step"]
    assert "screen-recording" in desktop["details"]


def test_capabilities_desktop_blocked_when_input_monitoring_missing_unit() -> None:
    caps = capabilities(
        readiness_probe=lambda: make_readiness(),
        backend_verified=True,
        input_monitoring=False,
    )
    desktop = caps["desktop"]
    assert desktop["status"] == "blocked"
    assert desktop["verified"] is False
    assert "Input Monitoring" in desktop["reason"]
    assert "Input Monitoring" in desktop["recovery"]
    assert any("Input Monitoring" in item for item in desktop["missing"])
    assert "Input Monitoring" in desktop["next_step"]
    assert "未授予" in desktop["details"]


def test_capabilities_desktop_respects_readiness_blockers_unit() -> None:
    readiness = make_readiness(blockers=("probe-reported blocker",))
    caps = capabilities(readiness_probe=lambda: readiness)
    desktop = caps["desktop"]
    assert desktop["status"] == "blocked"
    assert desktop["verified"] is False
    assert "probe-reported blocker" in desktop["reason"]
    assert "probe-reported blocker" in desktop["missing"]
    assert desktop["next_step"].strip()
    assert "probe-reported blocker" in desktop["details"]


def test_capabilities_desktop_not_verified_when_files_ok_but_no_real_backend_unit() -> None:
    # Fake readiness snapshot only: desktop is NOT verified on this machine.
    caps = capabilities(readiness_probe=lambda: make_readiness())
    desktop = caps["desktop"]
    assert desktop["status"] == "not_verified"
    assert desktop["status"] != "ready"
    assert desktop["verified"] is False
    assert desktop["missing"] == []
    assert "真实 Freefall MCP 后端尚未实现" in desktop["reason"]
    assert "未验证" in desktop["reason"]
    assert "Input Monitoring 尚未确认" in desktop["reason"]
    assert desktop["recovery"].strip()
    assert "后端" in desktop["next_step"]
    assert "Input Monitoring" in desktop["next_step"]
    assert "backend_verified=False" in desktop["details"]
    assert "未确认" in desktop["details"]

    confirmed = capabilities(
        readiness_probe=lambda: make_readiness(), input_monitoring=True
    )
    assert confirmed["desktop"]["status"] == "not_verified"
    assert confirmed["desktop"]["verified"] is False
    assert confirmed["desktop"]["missing"] == []
    assert "Input Monitoring" not in confirmed["desktop"]["next_step"]
    # Production default never returns ready even with perfect-looking files.
    assert capabilities(readiness_probe=lambda: make_readiness())["desktop"]["status"] != "ready"


def test_capabilities_desktop_fake_ready_path_unit() -> None:
    """Fake probe + fake backend flag: exercises the ready branch ONLY.

    UNIT-TEST INJECTION: this is NOT real-device evidence. On this machine the
    real Freefall backend is unimplemented and desktop is blocked/not_verified.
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
    assert desktop["missing"] == []
    assert desktop["next_step"].startswith("无需操作")
    assert desktop["details"].strip()
    assert "backend_verified=True" in desktop["details"]
    # Unit-test injected branch only: never production defaults.
    assert desktop["verified"] is True
    for platform in ("android", "ios"):
        assert caps[platform]["status"] == "not_verified"
        assert caps[platform]["verified"] is False


def test_capabilities_desktop_not_verified_when_input_monitoring_unconfirmed_unit() -> None:
    caps = capabilities(
        readiness_probe=lambda: make_readiness(),
        backend_verified=True,
        input_monitoring=None,
    )
    desktop = caps["desktop"]
    assert desktop["status"] == "not_verified"
    assert desktop["verified"] is False
    assert desktop["missing"] == []
    assert "Input Monitoring" in desktop["reason"]
    assert "Input Monitoring" in desktop["recovery"]
    assert "Input Monitoring" in desktop["next_step"]
    assert "未确认" in desktop["details"]


def test_desktop_capability_direct_fake_probe_unit() -> None:
    entry = desktop_capability(make_readiness(), backend_verified=False, input_monitoring=None)
    assert set(entry) == ENTRY_KEYS
    assert entry["status"] == "not_verified"
    assert entry["verified"] is False
    assert entry["missing"] == []
    assert entry["next_step"].strip()
    assert entry["details"].strip()
    blocked = desktop_capability(missing_machine_readiness())
    assert blocked["status"] == "blocked"
    assert blocked["verified"] is False
    assert blocked["missing"]


def test_desktop_details_redacts_injected_probe_paths_unit() -> None:
    readiness = make_readiness(
        app_path="/Users/someone/Applications/Freefall.app",
        cli_path="/Users/someone/bin/freefall",
        readiness_file="/Users/someone/Library/Application Support/Freefall/readiness.json",
    )
    entry = desktop_capability(readiness)
    details = entry["details"]
    assert "/Users/someone" not in details
    assert "/home/tester" not in details
    assert "~/Library/Application Support/Freefall/readiness.json" in details
    assert "/Applications" in details
    assert all("/Users/someone" not in item for item in entry["missing"])
    assert "/Users/someone" not in entry["reason"]
    assert "/Users/someone" not in entry["recovery"]


def test_capabilities_android_ios_fixed_not_verified_unit() -> None:
    caps = capabilities(readiness_probe=lambda: make_readiness(), backend_verified=True, input_monitoring=True)
    for platform in ("android", "ios"):
        entry = caps[platform]
        assert_entry_shape(entry, expect_verified=False)
        assert entry["status"] == "not_verified"
        assert entry["via"] == "appium"
        assert "未验证" in entry["reason"]
        assert entry["recovery"].strip()
        assert "tested_in_this_run" not in entry["status"]
        assert entry["missing"]
        assert any("真实" in item and "设备" in item for item in entry["missing"])
        assert any("已签名并可信任的测试构建" in item for item in entry["missing"])
        assert any("Appium" in item for item in entry["missing"])
        assert any("真机执行器未接入" in item for item in entry["missing"])
        assert "Appium" in entry["next_step"]
        assert "未执行任何真实设备操作" in entry["details"]
    assert caps["android"]["reason"] != caps["ios"]["reason"]
    assert "Web" in caps["android"]["reason"]
    assert "Web" in caps["ios"]["reason"]
    assert caps["android"]["next_step"] == "连接真实 Android 设备并授权调试，准备签名的测试构建与 Appium 环境"
    assert "iOS" in caps["ios"]["next_step"]
    assert caps["android"]["missing"] != caps["ios"]["missing"]
    assert caps["android"]["next_step"] != caps["ios"]["next_step"]
    assert caps["android"]["details"] != caps["ios"]["details"]


def test_capabilities_current_machine_read_only_unit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Real probe on this machine (read-only filesystem checks only)."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("TAPJURY_FREEFALL_APP", str(tmp_path / "missing.app"))
    monkeypatch.setenv("TAPJURY_FREEFALL_BIN", str(tmp_path / "missing-freefall"))
    caps = capabilities()
    assert set(caps) == TOP_LEVEL_KEYS
    assert list(caps) == ["desktop", "android", "ios", "local_executor"]
    for platform in PLATFORMS:
        assert caps[platform]["verified"] is False  # production default never verified
        assert caps[platform]["status"] != "ready"
    desktop = caps["desktop"]
    assert desktop["status"] in CAPABILITY_STATUSES
    assert desktop["status"] != "ready"  # FREE_FALL_BACKEND_VERIFIED is False
    assert desktop["reason"].strip()
    assert desktop["recovery"].strip()
    assert desktop["next_step"].strip()
    assert desktop["details"].strip()
    assert caps["local_executor"] == LOCAL_EXECUTOR_EXPECTED
    readiness = probe_freefall_readiness()
    if not readiness.app_installed:
        assert desktop["status"] == "blocked"
        assert "未安装 Freefall.app" in desktop["missing"]
        for token in ("Freefall.app", "未安装", "Screen Recording", "Accessibility", "Input Monitoring"):
            assert token in desktop["reason"]
    elif not readiness.ready:
        assert desktop["status"] == "blocked"
        assert desktop["missing"]
    assert list(home.iterdir()) == []  # probe creates nothing


def test_capabilities_details_are_redacted_unit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "private-home-name"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("TAPJURY_FREEFALL_APP", str(tmp_path / "missing.app"))
    monkeypatch.setenv("TAPJURY_FREEFALL_BIN", str(tmp_path / "missing-freefall"))
    caps = capabilities()
    for platform in PLATFORMS:
        details = caps[platform]["details"]
        assert str(tmp_path) not in details
        assert str(home) not in details
        assert "/Users/" not in details
        assert all(str(tmp_path) not in item for item in caps[platform]["missing"])
    assert "~/Library/Application Support/Freefall/readiness.json" in caps["desktop"]["details"]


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
    for key in ("desktop", "android", "ios", "local_executor"):
        assert first[key] is not second[key]
    for platform in PLATFORMS:
        assert first[platform]["missing"] is not second[platform]["missing"]
    first["desktop"]["reason"] = "mutated"
    first["desktop"]["missing"].append("mutated missing")
    first["android"]["status"] = "ready"
    first["android"]["missing"].clear()
    first["local_executor"]["note"] = "mutated"
    third = capabilities()
    assert third["desktop"]["reason"] != "mutated"
    assert "mutated missing" not in third["desktop"]["missing"]
    assert third["android"]["status"] == "not_verified"
    assert third["android"]["missing"]
    assert third["local_executor"] == LOCAL_EXECUTOR_EXPECTED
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
    assert caps["desktop"]["verified"] is False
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
