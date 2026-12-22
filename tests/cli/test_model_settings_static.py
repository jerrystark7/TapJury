"""Static contract checks for T-028 model-settings panel assets.

非实机证据 / NOT real-device evidence: pure file/static assertions; no browser
is launched here (real-Chrome panel behaviour lives in
``test_model_settings_browser.py``).
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "web" / "site"
JS = SITE / "model-settings.js"
CSS = SITE / "model-settings.css"


def _js() -> str:
    return JS.read_text(encoding="utf-8")


def _css() -> str:
    return CSS.read_text(encoding="utf-8")


def test_model_settings_files_exist_and_have_no_external_resources() -> None:
    assert JS.is_file() and CSS.is_file()
    js = _js()
    css = _css()
    # No external stylesheet/script/font/image/endpoint loading.
    assert "@import" not in css
    assert "url(" not in css
    assert "http://" not in css and "https://" not in css
    assert not re.search(r"@font-face", css, flags=re.IGNORECASE)
    assert not re.search(r"<script[^>]+src=", js, flags=re.IGNORECASE)
    assert not re.search(r"<link[^>]+href=", js, flags=re.IGNORECASE)
    assert not re.search(r"fetch\(\s*[\"']https?://", js, flags=re.IGNORECASE)
    assert "XMLHttpRequest" not in js
    assert "WebSocket" not in js
    assert "document.createElement(\"script\")" not in js
    assert "document.createElement(\"link\")" not in js
    # Only the fixed, verified Jev provider endpoint may appear as a URL
    # literal (sent as data in the JSON probe body, never fetched externally).
    urls = set(re.findall(r"https?://[^\s\"'<>)]+", js))
    assert urls == {"https://api.typesafe.ai/v1/systemone"}
    assert "fetch(ENDPOINTS.modelsTest" in js
    assert "fetch(ENDPOINTS.health" in js


def test_model_settings_js_has_no_persistent_storage_cookie_or_console() -> None:
    js = _js()
    for forbidden in (
        "localStorage",
        "sessionStorage",
        "document.cookie",
        "indexedDB",
        "openDatabase",
        "console.",
        "URLSearchParams",
        "location.search",
        "history.pushState",
        "history.replaceState",
        "innerHTML",
    ):
        assert forbidden not in js, f"model-settings.js must not reference {forbidden}"
    # Never puts credentials into a URL or DOM value attribute.
    assert "setAttribute(\"value\"" not in js
    assert "setAttribute('value'" not in js
    assert "api_key=" not in js
    assert "?api_key" not in js
    assert "autocomplete: \"off\"" in js
    assert "type: \"password\"" in js
    # Cleanup hooks required for session-only in-memory credentials.
    assert "beforeunload" in js
    assert "pagehide" in js


def test_model_settings_js_exposes_contract_api_and_events() -> None:
    js = _js()
    for snippet in (
        "window.TapJuryModelSettings = api",
        "open: open",
        "close: close",
        "isReady:",
        "getModelConfig: getModelConfig",
        "clear: clear",
        "onChange: onChange",
        "tj-model-settings-change",
        "tj-model-settings-ready",
        "tj-model-settings-root",
        "tj-model-settings-open",
        "tj-model-settings-status",
        "/api/health",
        "/api/models/test",
        "kind: kind",
        "api_key: apiKey",
        "api_key: deepseek.api_key",
        "model: deepseek.model",
        "endpoint: endpoint",
        "返回网页测试",
        "人设置",
        "仅浏览样例",
        "本次已配置",
        "替换",
        "断开",
        "立即清除",
        "全局清除",
        "已清除",
        "正在验证…",
        "已连接 · 耗时 ",
        "缺配置",
        "授权失败",
        "余额不足",
        "限流",
        "超时",
        "不兼容",
        "无法确认",
        "隔离 Chrome · 本机",
        "隔离 Chrome · 云端",
        "可用并发",
        "未连接",
        "当前由 DeepSeek 决策，独立 Chrome 执行并复核",
        "已启用 Jev Ultrafast · 选择动作与目标",
        "不会静默降级",
        "本次会话使用",
        "返回并继续规划",
        "请先验证并启用测试用户模型",
        "deepseek-chat",
        "deepseek-reasoner",
        "jev-latest",
    ):
        assert snippet in js, f"model-settings.js missing {snippet!r}"
    assert "jev: jev\n        ?" in js
    assert "if (!isReady()) return null" in js


def test_model_settings_credential_disclosure_copy_is_accurate() -> None:
    js = _js()
    css = _css()
    for phrase in (
        "本页不保存到浏览器存储",
        "交给服务端",
        "临时存放",
        "仅属主可读临时文件",
        "运行结束后清理",
        "可能产生模型费用",
        "当前为公网部署模式",
        "tj-model-settings-credential-notice",
        "tj-model-settings-deepseek-hint",
        "tj-model-settings-jev-hint",
    ):
        assert phrase in js, f"model-settings.js missing credential notice piece {phrase!r}"
    for stale in (
        "凭据仅保留在本次页面内存",
        "仅保留在本次页面内存",
        "仅本次页面会话有效",
        "凭据只驻留于页面 JS 内存",
    ):
        assert stale not in js, f"model-settings.js still contains stale copy {stale!r}"
    assert ".tj-ms-credential-notice" in css
    assert "overflow-y: auto" in css


def test_model_settings_css_is_scoped_tokenized_and_390_fullscreen() -> None:
    css = _css()
    # Token variables with fallbacks (works with or without tokens.css).
    for token in (
        "var(--paper, #ffffff)",
        "var(--text, #191b1e)",
        "var(--canvas, #f8f8f4)",
        "var(--divider, #d8dad5)",
        "var(--input-border, #747a78)",
        "var(--status-pass, #166444)",
        "var(--status-fail, #ac2929)",
        "var(--radius, 8px)",
        "var(--control-height, 48px)",
        "--font-sans,",
    ):
        assert token in css, f"model-settings.css missing token fallback {token}"
    assert "#tj-model-settings-root" in css
    assert "position: fixed" in css
    assert "justify-content: flex-end" in css
    assert "width: min(500px, 100vw)" in css
    assert "@media (max-width: 520px)" in css
    assert "width: 100vw" in css
    assert "padding: var(--space-2, 8px) var(--space-4, 16px) var(--space-4, 16px)" in css
    assert "min-height: var(--control-height, 48px)" in css
    assert "overflow-y: auto" in css
    assert "overflow-wrap: anywhere" in css
    assert ":focus-visible" in css
    assert "prefers-reduced-motion: reduce" in css
    # Scoped styles: no bare element selectors outside the root scope.
    assert not re.search(r"(?m)^\s*(?:body|html|button|input|select)\s*\{", css)
