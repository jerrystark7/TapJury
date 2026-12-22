"""Device capability status for the App entry (T-018, contracts-live.md §8).

``capabilities()`` is the data source behind ``GET /api/apps/capabilities``.
It returns, for each non-web platform, exactly:

    {"status": "blocked|not_verified|ready", "via": "...", "reason": "...", "recovery": "..."}

Status semantics (honest by construction)
-----------------------------------------
* ``blocked``: a local prerequisite is missing right now (Freefall.app not
  installed, ``readiness.json`` absent/unreadable, Screen Recording /
  Accessibility / Input Monitoring not granted to Freefall.app). ``reason``
  lists the missing items and ``recovery`` says what the owner must install or
  grant.
* ``not_verified``: no local blocker is known, but the real desktop backend
  is not implemented/verified yet (or a required permission such as Input
  Monitoring is unconfirmed). Desktop never becomes ``ready`` on files alone.
* ``ready``: only when Freefall.app is installed, ``readiness.json`` records
  Screen Recording + Accessibility with no problems, Input Monitoring is
  confirmed, and a real Freefall backend is implemented and verified through a
  real desktop run. ``FREE_FALL_BACKEND_VERIFIED`` stays ``False`` in this
  phase (T-010 delivered a skeleton only), so production ``capabilities()``
  cannot return ``ready``.

Read-only and side-effect free: filesystem/process checks only (the existing
``probe_freefall_readiness``). It never launches Freefall.app or the freefall
CLI, never calls Freefall MCP tools (no observe/act/run_task/decide/point),
never captures the screen, never makes network/model calls and never triggers
permission prompts or changes system authorization. Android and iOS are fixed
``not_verified`` (Appium real-device integration does not exist yet); Web
results never masquerade as mobile evidence.
"""
from __future__ import annotations

from collections.abc import Callable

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

_ANDROID_CAPABILITY = {
    "status": "not_verified",
    "via": MOBILE_VIA,
    "reason": (
        "Android 真机执行器尚未接入与验证（Appium，未验证）：当前没有已连接并授权的真实 Android 设备、"
        "目标 App/测试构建与签名条件；Web 结果不能代替 Android 真机验证。"
    ),
    "recovery": (
        "准备真实 Android 设备并开启开发者选项/USB 调试，安装并授权 Appium 与目标 App（或可安装的签名测试构建），"
        "在 tapjury/device 接入 Appium 执行器并完成真实设备运行验证与实机证据后，才可标为已验证；"
        "详见后续 Appium 验证报告（docs/device/）。"
    ),
}
_IOS_CAPABILITY = {
    "status": "not_verified",
    "via": MOBILE_VIA,
    "reason": (
        "iOS 真机执行器尚未接入与验证（Appium，未验证）：当前没有已连接并授权的真实 iPhone/iPad、"
        "已签名目标 App/测试构建与信任配置；Web 或 Android 结果不能代替 iOS 真机验证。"
    ),
    "recovery": (
        "准备真实 iOS 设备、已签名并可信任的测试构建与 Appium/WebDriverAgent 环境，"
        "在 tapjury/device 接入 Appium 执行器并完成真实设备运行验证与实机证据后，才可标为已验证；"
        "详见后续 Appium 验证报告（docs/device/）。"
    ),
}


def _entry(status: str, via: str, reason: str, recovery: str) -> dict[str, str]:
    return {"status": status, "via": via, "reason": reason, "recovery": recovery}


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


def desktop_capability(
    readiness: FreefallReadiness,
    *,
    backend_verified: bool = False,
    input_monitoring: bool | None = None,
) -> dict[str, str]:
    """Build the desktop entry from a readiness snapshot and backend state.

    ``input_monitoring``: True/False when confirmed by a real check, None when
    unknown (``readiness.json`` does not record Input Monitoring).
    """
    blockers = _desktop_blockers(readiness, input_monitoring)
    if blockers:
        return _entry(
            "blocked",
            DESKTOP_VIA,
            "桌面执行器被阻塞：" + "；".join(blockers) + "。",
            _DESKTOP_RECOVERY_BLOCKED,
        )
    if not backend_verified:
        reason = (
            "本机 Freefall.app 已安装且 readiness.json 记录正常（Screen Recording 与 Accessibility 已授权、"
            "problems 为空），但真实 Freefall MCP 后端尚未实现，也没有真实桌面运行验证证据，桌面保持未验证。"
        )
        if input_monitoring is None:
            reason += "Input Monitoring 尚未确认（readiness.json 不记录该项）。"
        return _entry("not_verified", DESKTOP_VIA, reason, _DESKTOP_RECOVERY_NOT_VERIFIED)
    if input_monitoring is not True:
        return _entry(
            "not_verified",
            DESKTOP_VIA,
            "真实 Freefall 后端已标记验证，但 Input Monitoring 尚未确认（Esc 两次紧急停止/接管检测需要该权限），"
            "桌面保持未验证。",
            _DESKTOP_RECOVERY_INPUT_MONITORING,
        )
    return _entry(
        "ready",
        DESKTOP_VIA,
        "Freefall.app 已安装，readiness.json 显示 Screen Recording 与 Accessibility 正常且无问题，"
        "Input Monitoring 已确认，真实 Freefall MCP 后端已实现并通过真实验证。",
        _DESKTOP_RECOVERY_READY,
    )


def capabilities(
    *,
    readiness_probe: Callable[[], FreefallReadiness] | None = None,
    backend_verified: bool | None = None,
    input_monitoring: bool | None = None,
) -> dict[str, dict[str, str]]:
    """Return device capability status for desktop, Android and iOS.

    The keyword-only arguments are injection points for unit tests and for a
    future verified backend; production code calls ``capabilities()``. The
    default ``backend_verified`` is ``FREE_FALL_BACKEND_VERIFIED`` (False), so
    files alone never produce ``ready``. Returns fresh dicts on every call.
    """
    probe = readiness_probe or probe_freefall_readiness
    readiness = probe()
    verified = FREE_FALL_BACKEND_VERIFIED if backend_verified is None else bool(backend_verified)
    return {
        "desktop": desktop_capability(
            readiness, backend_verified=verified, input_monitoring=input_monitoring
        ),
        "android": dict(_ANDROID_CAPABILITY),
        "ios": dict(_IOS_CAPABILITY),
    }
