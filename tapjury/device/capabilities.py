"""Device capability status for the App entry (T-018, extended by T-029 v2).

``capabilities()`` is the data source behind ``GET /api/apps/capabilities``.
It returns one entry for each non-web platform plus a ``local_executor``
connection-semantics section (pure data, no networking):

    "desktop" | "android" | "ios": {
        "status": "blocked|not_verified|ready",
        "via": "...",
        "reason": "...",
        "recovery": "...",
        # T-029 v2 additions:
        "missing": ["..."],     # concrete missing items, clean rendering list
        "next_step": "...",     # next executable action
        "details": "...",       # collapsible technical diagnosis (redacted)
        "verified": False,      # True only with real on-device evidence
    }
    "local_executor": {
        "required": True,
        "note": "...",
        "detect": "...",
    }

The original four fields (``status``, ``via``, ``reason``, ``recovery``) keep
their exact types, values and semantics; the new fields are additive.

Status semantics (honest by construction)
-----------------------------------------
* ``blocked``: a local prerequisite is missing right now (Freefall.app not
  installed, ``readiness.json`` absent/unreadable, Screen Recording /
  Accessibility / Input Monitoring not granted to Freefall.app). ``reason``
  lists the missing items and ``recovery`` says what the owner must install or
  grant. ``missing`` mirrors those prerequisites as a clean list.
* ``not_verified``: no local blocker is known, but the real desktop backend
  is not implemented/verified yet (or a required permission such as Input
  Monitoring is unconfirmed). Desktop never becomes ``ready`` on files alone.
* ``ready``: only when Freefall.app is installed, ``readiness.json`` records
  Screen Recording + Accessibility with no problems, Input Monitoring is
  confirmed, and a real Freefall backend is implemented and verified through a
  real desktop run. ``FREE_FALL_BACKEND_VERIFIED`` stays ``False`` in this
  phase (T-010 delivered a skeleton only), so production ``capabilities()``
  cannot return ``ready``.

``verified`` is independent of the formatted status: it is ``True`` only when
real on-device evidence has passed (in practice only the explicitly injected
unit-test ``ready`` branch). Production calls return ``verified is False`` for
every platform: desktop is environment-blocked / backend-unverified, and
Android/iOS have no real-device evidence at all.

``local_executor`` states the cloud/local boundary as pure data: visitors'
localhost targets, desktop App and real devices run only through a local
TapJury executor the visitor explicitly connected; the cloud service must not
access a visitor's local target (``/api/health`` ``public=false`` means local
executor, ``public=true`` means cloud executor). This module only describes
that boundary; it performs no detection, networking or interconnection.

Read-only and side-effect free: filesystem/process checks only (the existing
``probe_freefall_readiness``). It never launches Freefall.app or the freefall
CLI, never calls Freefall MCP tools (no observe/act/run_task/decide/point),
never captures the screen, never makes network/model calls and never triggers
permission prompts or changes system authorization. Android and iOS are fixed
``not_verified`` with ``verified=False`` (Appium real-device integration does
not exist yet); Web results never masquerade as mobile evidence.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .freefall import FreefallReadiness, probe_freefall_readiness

CAPABILITY_STATUSES = ("blocked", "not_verified", "ready")
CAPABILITY_PLATFORMS = ("desktop", "android", "ios")
DESKTOP_VIA = "freefall"
MOBILE_VIA = "appium"

# The real desktop MCP backend is NOT implemented (T-010 is a skeleton and the
# machine is environment-blocked), so production can never report "ready".
# Only flip this with a real backend AND recorded real-desktop verification
# evidence; unit tests inject ``backend_verified=True`` with a fake probe.
FREE_FALL_BACKEND_VERIFIED = False

_DESKTOP_RECOVERY_BLOCKED = (
    "请由设备 owner 安装并首次启动 Freefall.app（官方 DMG/install.sh 或从锁定提交源码 make app），"
    "在“系统设置 > 隐私与安全性”中向 Freefall（不是终端）授予 Screen Recording、"
    "Accessibility（macOS 27.3+ 名为 System & App Protection Override）与 Input Monitoring"
    "（Esc 两次紧急停止/接管检测需要）；授予 Screen Recording 后退出并重新打开 Freefall.app，"
    "确认 ~/Library/Application Support/Freefall/readiness.json 的 screen_recording 与 accessibility 为 true "
    "且 problems 为空，再实现并验证真实 Freefall MCP 后端（详见 docs/device/freefall.md）。"
)
_DESKTOP_RECOVERY_NOT_VERIFIED = (
    "本机前提已满足；下一步需实现并验证真实 Freefall MCP 后端（仅使用观察/执行/停止操作层，保持目标 app "
    "作用域、敏感动作确认与紧急停止），在自建本地测试窗口完成真实观察/操作/关闭重开验证并留下实机证据后，"
    "才能把桌面标为 ready；详见 docs/device/freefall.md。"
)
_DESKTOP_RECOVERY_INPUT_MONITORING = (
    "请由 owner 在“系统设置 > 隐私与安全性”中向 Freefall 授予 Input Monitoring 并重新打开 Freefall.app，"
    "确认 Esc 两次紧急停止可用后再验证；详见 docs/device/freefall.md。"
)
_DESKTOP_RECOVERY_READY = (
    "无需恢复条件；运行前保持 Freefall.app 已启动、仅连接单一 app 会话并绑定唯一的本地测试窗口，"
    "敏感动作确认与紧急停止保持启用。"
)

_ANDROID_REASON = (
    "Android 真机执行器尚未接入与验证（Appium，未验证）：当前没有已连接并授权的真实 Android 设备、"
    "目标 App/测试构建与签名条件；Web 结果不能代替 Android 真机验证。"
)
_ANDROID_RECOVERY = (
    "准备真实 Android 设备并开启开发者选项/USB 调试，安装并授权 Appium 与目标 App（或可安装的签名测试构建），"
    "在 tapjury/device 接入 Appium 执行器并完成真实设备运行验证与实机证据后，才可标为已验证；"
    "详见后续 Appium 验证报告（docs/device/）。"
)
_ANDROID_MISSING = (
    "真实 Android 设备与调试授权",
    "已签名并可信任的测试构建",
    "Appium 与 Android 驱动环境",
    "Android 真机执行器未接入",
)
_ANDROID_NEXT_STEP = "连接真实 Android 设备并授权调试，准备签名的测试构建与 Appium 环境"
_ANDROID_DETAILS = (
    "平台：Android；执行器：Appium（未接入）；平台状态：not_verified。\n"
    "检查结果：无已连接并授权的真实 Android 设备、无已签名并可信任的测试构建、无 Appium/驱动环境，"
    "Android 真机执行器未接入。\n"
    "提示：本条目为固定只读声明，未执行任何真实设备操作；Web 结果不能证明 Android 可用。"
)

_IOS_REASON = (
    "iOS 真机执行器尚未接入与验证（Appium，未验证）：当前没有已连接并授权的真实 iPhone/iPad、"
    "已签名目标 App/测试构建与信任配置；Web 或 Android 结果不能代替 iOS 真机验证。"
)
_IOS_RECOVERY = (
    "准备真实 iOS 设备、已签名并可信任的测试构建与 Appium/WebDriverAgent 环境，"
    "在 tapjury/device 接入 Appium 执行器并完成真实设备运行验证与实机证据后，才可标为已验证；"
    "详见后续 Appium 验证报告（docs/device/）。"
)
_IOS_MISSING = (
    "真实 iOS 设备与信任授权",
    "已签名并可信任的测试构建",
    "Appium 与 WebDriverAgent/驱动环境",
    "iOS 真机执行器未接入",
)
_IOS_NEXT_STEP = "连接真实 iOS 设备并完成信任授权，准备已签名并可信任的测试构建与 Appium/WebDriverAgent 环境"
_IOS_DETAILS = (
    "平台：iOS；执行器：Appium（未接入）；平台状态：not_verified。\n"
    "检查结果：无已连接并授权的真实 iPhone/iPad、无已签名并可信任的测试构建、无 Appium/WebDriverAgent 环境，"
    "iOS 真机执行器未接入。\n"
    "提示：本条目为固定只读声明，未执行任何真实设备操作；Web 或 Android 结果不能证明 iOS 可用。"
)

_LOCAL_EXECUTOR: dict[str, Any] = {
    "required": True,
    "note": "访客的 localhost、桌面 App 与真机只经访客本人连接的本地 TapJury 执行器运行；云服务不代访客访问本机目标",
    "detect": "local serve /api/health public=false → 本地执行器；public=true → 云端执行器",
}


def _entry(
    status: str,
    via: str,
    reason: str,
    recovery: str,
    *,
    missing: list[str] | tuple[str, ...],
    next_step: str,
    details: str,
    verified: bool,
) -> dict[str, Any]:
    """Build one platform entry; fresh dict and fresh ``missing`` list."""
    return {
        "status": status,
        "via": via,
        "reason": reason,
        "recovery": recovery,
        "missing": list(missing),
        "next_step": next_step,
        "details": details,
        "verified": bool(verified),
    }


def _permission_label(value: bool | None, *, yes: str, no: str, unknown: str) -> str:
    if value is True:
        return yes
    if value is False:
        return no
    return unknown


def _desktop_blockers(readiness: FreefallReadiness, input_monitoring: bool | None) -> list[str]:
    blockers: list[str] = []
    if not readiness.app_installed:
        blockers.append(
            "未安装 Freefall.app（/Applications 或 ~/Applications 不存在；Freefall.app 是 Freefall 唯一的实时输入后端）"
        )
    if readiness.readiness_file is None:
        if readiness.app_installed:
            blockers.append(
                "Freefall.app 尚未记录权限：~/Library/Application Support/Freefall/readiness.json 缺失或不可读"
                "（需打开 Freefall.app 一次并授予权限）"
            )
        else:
            blockers.append(
                "无法确认 Freefall.app 的 Screen Recording、Accessibility（macOS 27.3+ 名为 System & App Protection "
                "Override）与 Input Monitoring 授权：readiness.json 不存在（Freefall.app 未安装，权限无从授予）"
            )
    else:
        if readiness.screen_recording is not True:
            blockers.append("Freefall.app 的 Screen Recording 权限未授予")
        if readiness.accessibility is not True:
            blockers.append(
                "Freefall.app 的 Accessibility（macOS 27.3+ 名为 System & App Protection Override）权限未授予"
            )
        for problem in readiness.problems:
            blockers.append(f"Freefall.app 报告问题：{problem}")
    if input_monitoring is False:
        blockers.append(
            "Freefall.app 的 Input Monitoring 权限未授予（Esc 两次紧急停止/接管检测与 Drive 模式需要）"
        )
    if not blockers and not readiness.ready:
        blockers.extend(readiness.blockers or ("Freefall.app 未就绪（原因未知）",))
    return blockers


def _desktop_missing(readiness: FreefallReadiness, input_monitoring: bool | None) -> list[str]:
    """Concrete missing prerequisites as a clean list (no paths or secrets)."""
    missing: list[str] = []
    if not readiness.app_installed:
        missing.append("未安装 Freefall.app")
    if readiness.readiness_file is None:
        missing.append("缺少 Freefall 权限记录（readiness.json 缺失或不可读）")
        if readiness.app_installed:
            missing.append("Screen Recording、Accessibility 权限尚未确认（需打开 Freefall.app 完成授权）")
            if input_monitoring is False:
                missing.append("Freefall.app 缺少 Input Monitoring 权限")
            elif input_monitoring is None:
                missing.append("Input Monitoring 权限尚未确认（Esc 两次紧急停止需要）")
        else:
            missing.append("Screen Recording、Accessibility、Input Monitoring 权限无从授予（Freefall.app 未安装）")
    else:
        if readiness.screen_recording is not True:
            missing.append("Freefall.app 缺少 Screen Recording 权限")
        if readiness.accessibility is not True:
            missing.append("Freefall.app 缺少 Accessibility 权限")
        for problem in readiness.problems:
            missing.append(f"Freefall.app 报告问题：{problem}")
        if input_monitoring is False:
            missing.append("Freefall.app 缺少 Input Monitoring 权限")
    if not missing and not readiness.ready:
        missing.extend(readiness.blockers or ("Freefall.app 未就绪（原因未知）",))
    return missing


def _desktop_next_step_blocked(readiness: FreefallReadiness, input_monitoring: bool | None) -> str:
    if not readiness.app_installed:
        return "安装并启动 Freefall.app，并由本人授予 Screen Recording、Accessibility（必要时 Input Monitoring）权限后重新检查"
    if readiness.readiness_file is None:
        return (
            "打开 Freefall.app 一次，在“系统设置 > 隐私与安全性”中授予 Screen Recording、"
            "Accessibility（必要时 Input Monitoring）权限后重新检查"
        )
    fixes: list[str] = []
    if readiness.screen_recording is not True or readiness.accessibility is not True:
        fixes.append(
            "在“系统设置 > 隐私与安全性”中为 Freefall.app 授予缺失的 Screen Recording / Accessibility 权限"
            "并重新打开 Freefall.app"
        )
    if readiness.problems:
        fixes.append("按 Freefall.app 报告的 problems 修复")
    if input_monitoring is False:
        fixes.append("在“系统设置 > 隐私与安全性”中为 Freefall.app 授予 Input Monitoring 权限并重新打开 Freefall.app")
    if fixes:
        return "；".join(fixes) + "，然后重新检查"
    return "按展开详情中的阻塞原因处理后重新检查"


def _desktop_details(
    readiness: FreefallReadiness,
    input_monitoring: bool | None,
    *,
    backend_verified: bool,
    verified: bool,
) -> str:
    """Redacted technical diagnosis for the collapsible details area."""
    app_state = (
        "已安装（/Applications 或 ~/Applications）"
        if readiness.app_installed
        else "未安装（已检查 /Applications 与 ~/Applications）"
    )
    cli_state = "已记录路径" if readiness.cli_path else "未检测到"
    readiness_state = (
        "已读取（~/Library/Application Support/Freefall/readiness.json）"
        if readiness.readiness_file is not None
        else "缺失或不可读（~/Library/Application Support/Freefall/readiness.json）"
    )
    problems = "无" if not readiness.problems else "；".join(readiness.problems)
    screen_recording = _permission_label(
        readiness.screen_recording, yes="已授权", no="未授权", unknown="未知"
    )
    accessibility = _permission_label(
        readiness.accessibility, yes="已授权", no="未授权", unknown="未知"
    )
    input_monitoring_label = _permission_label(
        input_monitoring, yes="已确认", no="未授予", unknown="未确认"
    )
    lines = [
        "平台：macOS 桌面；执行器：Freefall（freefall）；本段为只读探测诊断，不是实机运行证据。",
        f"Freefall.app：{app_state}；freefall CLI：{cli_state}。",
        f"readiness.json：{readiness_state}。",
        (
            f"Screen Recording：{screen_recording}；Accessibility：{accessibility}；"
            f"Input Monitoring：{input_monitoring_label}；problems：{problems}。"
        ),
        (
            f"后端验证标记 backend_verified={backend_verified}；verified={verified}；"
            f"生产常量 FREE_FALL_BACKEND_VERIFIED={FREE_FALL_BACKEND_VERIFIED}"
            "（仅真实后端完成并留实机证据后才可为 True）。"
        ),
    ]
    if readiness.blockers:
        lines.append("探测阻塞项：" + "；".join(readiness.blockers))
    lines.append("提示：桌面端只有在真实 Freefall MCP 后端完成并通过实机运行证据验证后才可标记为已验证。")
    return "\n".join(lines)


def desktop_capability(
    readiness: FreefallReadiness,
    *,
    backend_verified: bool = False,
    input_monitoring: bool | None = None,
) -> dict[str, Any]:
    """Build the desktop entry from a readiness snapshot and backend state.

    ``input_monitoring``: True/False when confirmed by a real check, None when
    unknown (``readiness.json`` does not record Input Monitoring).
    ``verified`` is True only in the fully verified ``ready`` branch; the
    default ``backend_verified=False`` keeps production ``verified=False``.
    """
    blockers = _desktop_blockers(readiness, input_monitoring)
    missing = _desktop_missing(readiness, input_monitoring)
    if blockers:
        status = "blocked"
        reason = "桌面执行器被阻塞：" + "；".join(blockers) + "。"
        recovery = _DESKTOP_RECOVERY_BLOCKED
        next_step = _desktop_next_step_blocked(readiness, input_monitoring)
        verified = False
    elif not backend_verified:
        status = "not_verified"
        reason = (
            "本机 Freefall.app 已安装且 readiness.json 记录正常（Screen Recording 与 Accessibility 已授权、"
            "problems 为空），但真实 Freefall MCP 后端尚未实现，也没有真实桌面运行验证证据，桌面保持未验证。"
        )
        if input_monitoring is None:
            reason += "Input Monitoring 尚未确认（readiness.json 不记录该项）。"
            next_step = (
                "由本人确认 Freefall.app 的 Input Monitoring 权限（Esc 两次紧急停止需要），"
                "并实现、验证真实 Freefall MCP 后端并留下实机运行证据后重新检查"
            )
        else:
            next_step = "实现并验证真实 Freefall MCP 后端并留下实机运行证据后重新检查"
        recovery = _DESKTOP_RECOVERY_NOT_VERIFIED
        verified = False
    elif input_monitoring is not True:
        status = "not_verified"
        reason = (
            "真实 Freefall 后端已标记验证，但 Input Monitoring 尚未确认（Esc 两次紧急停止/接管检测需要该权限），"
            "桌面保持未验证。"
        )
        recovery = _DESKTOP_RECOVERY_INPUT_MONITORING
        next_step = (
            "由本人在“系统设置 > 隐私与安全性”中确认 Freefall.app 的 Input Monitoring 权限"
            "并重新打开 Freefall.app 后重新检查"
        )
        verified = False
    else:
        status = "ready"
        reason = (
            "Freefall.app 已安装，readiness.json 显示 Screen Recording 与 Accessibility 正常且无问题，"
            "Input Monitoring 已确认，真实 Freefall MCP 后端已实现并通过真实验证。"
        )
        recovery = _DESKTOP_RECOVERY_READY
        next_step = "无需操作；保持 Freefall.app 已启动，连接本机执行器后在获准的本地测试窗口中运行"
        verified = True
    return _entry(
        status,
        DESKTOP_VIA,
        reason,
        recovery,
        missing=missing,
        next_step=next_step,
        details=_desktop_details(
            readiness, input_monitoring, backend_verified=bool(backend_verified), verified=verified
        ),
        verified=verified,
    )


def _android_capability() -> dict[str, Any]:
    return _entry(
        "not_verified",
        MOBILE_VIA,
        _ANDROID_REASON,
        _ANDROID_RECOVERY,
        missing=_ANDROID_MISSING,
        next_step=_ANDROID_NEXT_STEP,
        details=_ANDROID_DETAILS,
        verified=False,
    )


def _ios_capability() -> dict[str, Any]:
    return _entry(
        "not_verified",
        MOBILE_VIA,
        _IOS_REASON,
        _IOS_RECOVERY,
        missing=_IOS_MISSING,
        next_step=_IOS_NEXT_STEP,
        details=_IOS_DETAILS,
        verified=False,
    )


def capabilities(
    *,
    readiness_probe: Callable[[], FreefallReadiness] | None = None,
    backend_verified: bool | None = None,
    input_monitoring: bool | None = None,
) -> dict[str, dict[str, Any]]:
    """Return device capability status for desktop, Android, iOS and local_executor.

    The keyword-only arguments are injection points for unit tests and for a
    future verified backend; production code calls ``capabilities()``. The
    default ``backend_verified`` is ``FREE_FALL_BACKEND_VERIFIED`` (False), so
    files alone never produce ``ready`` and production ``verified`` is always
    False for (at least) Android/iOS and any unverified desktop. Returns fresh
    dicts/lists on every call; ``local_executor`` is pure data (no networking
    or detection is performed here).
    """
    probe = readiness_probe or probe_freefall_readiness
    readiness = probe()
    verified = FREE_FALL_BACKEND_VERIFIED if backend_verified is None else bool(backend_verified)
    return {
        "desktop": desktop_capability(
            readiness, backend_verified=verified, input_monitoring=input_monitoring
        ),
        "android": _android_capability(),
        "ios": _ios_capability(),
        "local_executor": dict(_LOCAL_EXECUTOR),
    }
