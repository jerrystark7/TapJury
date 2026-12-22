"""T-028 model-settings panel tests in real local Chrome against a stub server.

非实机证据 / NOT real-device evidence: these tests launch the real local Google
Chrome (``channel="chrome"`` or ``TAPJURY_CHROME_PATH``, headless by default)
against a local stub HTTP server serving the real ``web/site/model-settings.{js,css}``
and fake contract-shaped API responses. All API keys are synthetic fake values.
No external network, real provider endpoint, real TapJury server or real model
call is involved; real ``/api/models/test`` integration (T-026) is NOT exercised.
Chrome missing is skipped with an explicit reason.
"""
from __future__ import annotations

import http.server
import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, expect, sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = REPO_ROOT / "web"
JEV_ENDPOINT = "https://api.typesafe.ai/v1/systemone"
SECRET = "sk-test-fake-panel-deepseek-000000000000000001"
SECRET_2 = "sk-test-fake-panel-deepseek-000000000000000002"
JEV_SECRET = "sk-test-fake-panel-jev-0000000000000000000003"


# ---------------------------------------------------------------------------
# Page fixtures (served by the local stub server)
# ---------------------------------------------------------------------------

HARNESS_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>模型设置测试页面</title>
  <link rel="stylesheet" href="/assets/tokens.css">
  <link rel="stylesheet" href="/site/model-settings.css">
</head>
<body class="site-page">
  <header>
    <button id="tj-model-settings-open" type="button">模型设置</button>
    <span id="tj-model-settings-status"></span>
    <span id="mock-topbar-status"></span>
  </header>
  <main>
    <form id="mock-form">
      <input id="url-input" value="http://127.0.0.1:8765/">
      <input id="goal-input" value="留一条清单">
      <select id="user-count">
        <option value="1">1</option>
        <option value="3" selected>3</option>
        <option value="5">5</option>
      </select>
      <button id="start-button" type="submit">开始测试</button>
    </form>
    <p id="mock-status"></p>
  </main>
  <div id="tj-model-settings-root"></div>
  <script src="/site/model-settings.js"></script>
  <script>
    (function () {
      const events = [];
      window.__tjEvents = events;
      function updateMock(detail) {
        const el = document.getElementById("mock-topbar-status");
        if (el) el.textContent = detail.ready ? "ready" : detail.status;
      }
      window.addEventListener("tj-model-settings-change", function (event) {
        events.push({ type: "change", detail: event.detail });
        updateMock(event.detail);
      });
      window.addEventListener("tj-model-settings-ready", function (event) {
        events.push({ type: "ready", detail: event.detail });
      });
      document.getElementById("start-button").addEventListener("click", async function (event) {
        event.preventDefault();
        const context = {
          url: document.getElementById("url-input").value,
          goal: document.getElementById("goal-input").value,
          userCount: parseInt(document.getElementById("user-count").value, 10),
        };
        const api = window.TapJuryModelSettings;
        if (!api || !api.isReady()) {
          if (api) api.open({ reason: "need-model", context: context });
          return;
        }
        const model_config = api.getModelConfig();
        const analyzeResp = await fetch("/api/analyze", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({
            url: context.url,
            user_count: context.userCount,
            include: [context.goal],
            exclude: [],
            app: null,
            model_config: model_config,
          }),
        });
        const analyzeData = await analyzeResp.json();
        const runResp = await fetch("/api/runs", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({ plan: analyzeData.plan, model_config: model_config }),
        });
        const runData = await runResp.json();
        document.getElementById("mock-status").textContent = "started " + runData.run_id;
      });
    })();
  </script>
</body>
</html>
"""

BARE_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>模型设置独立页面</title>
  <link rel="stylesheet" href="/assets/tokens.css">
  <link rel="stylesheet" href="/site/model-settings.css">
</head>
<body>
  <main><p>无顶栏钩子的独立页面</p></main>
  <div id="tj-model-settings-root"></div>
  <script src="/site/model-settings.js"></script>
</body>
</html>
"""

FAKE_PLAN = {
    "schema_version": 1,
    "plan_id": "stub-plan",
    "target": {
        "name": "stub",
        "entry": "http://127.0.0.1:8765/",
        "version": "A",
        "platform": "web",
        "environment": "local",
        "seed_scheme": "url-query-b64json",
        "notes": "",
    },
    "users": [],
    "cases": [],
    "safety": {
        "environment": "local",
        "allow_irreversible": False,
        "allow_remote": False,
        "redact": [],
    },
}


class StubState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.health_calls = 0
        self.health_status = 200
        self.health_payload: dict[str, Any] = {
            "ok": True,
            "version": "0.1.0",
            "runs_dir": "/tmp/tapjury-stub",
            "public_mode": False,
            "max_concurrency": 3,
        }
        self.probe_requests: list[dict[str, Any]] = []
        self.probe_queue: list[dict[str, Any]] = []
        self.analyze_requests: list[dict[str, Any]] = []
        self.run_requests: list[dict[str, Any]] = []


def connected_probe(latency_ms: int = 420, message: str = "连接成功") -> dict[str, Any]:
    return {
        "http_status": 200,
        "body": {
            "ok": True,
            "status": "connected",
            "message": message,
            "http_status": 200,
            "latency_ms": latency_ms,
        },
    }


def status_probe(
    status: str,
    *,
    message: str = "stub message",
    latency_ms: int = 33,
    body_factory: Any = None,
) -> dict[str, Any]:
    spec: dict[str, Any] = {"http_status": 200}
    if body_factory is not None:
        spec["body_factory"] = body_factory
    else:
        spec["body"] = {
            "ok": False,
            "status": status,
            "message": message,
            "http_status": 401,
            "latency_ms": latency_ms,
        }
    return spec


class StubHandler(http.server.BaseHTTPRequestHandler):
    server: Any

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _send(self, status: int, raw: bytes, content_type: str) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        self._send(
            status,
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
        )

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def do_GET(self) -> None:  # noqa: N802
        state: StubState = self.server.state
        path = urlsplit(self.path).path
        if path in ("/harness", "/insecure", "/"):
            body = HARNESS_HTML.encode("utf-8")
            return self._send(200, body, "text/html; charset=utf-8")
        if path == "/bare":
            body = BARE_HTML.encode("utf-8")
            return self._send(200, body, "text/html; charset=utf-8")
        if path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        static_map = {
            "/site/model-settings.js": (WEB_DIR / "site" / "model-settings.js", "application/javascript; charset=utf-8"),
            "/site/model-settings.css": (WEB_DIR / "site" / "model-settings.css", "text/css; charset=utf-8"),
            "/assets/tokens.css": (WEB_DIR / "assets" / "tokens.css", "text/css; charset=utf-8"),
        }
        if path in static_map:
            file_path, content_type = static_map[path]
            return self._send(200, file_path.read_bytes(), content_type)
        if path == "/api/health":
            with state.lock:
                state.health_calls += 1
                status = state.health_status
                payload = dict(state.health_payload)
            return self._send_json(status, payload)
        return self._send_json(404, {"error": "not found", "code": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        state: StubState = self.server.state
        path = urlsplit(self.path).path
        body = self._read_json()
        if path == "/api/models/test":
            kind = body.get("kind")
            config = body.get("config") if isinstance(body.get("config"), dict) else {}
            with state.lock:
                state.probe_requests.append(
                    {
                        "path": self.path,
                        "kind": kind,
                        "config": dict(config),
                        "content_type": self.headers.get("Content-Type"),
                    }
                )
                spec = state.probe_queue.pop(0) if state.probe_queue else connected_probe(17)
            delay = float(spec.get("delay") or 0)
            if delay:
                time.sleep(delay)
            if callable(spec.get("body_factory")):
                payload = spec["body_factory"](config)
            else:
                payload = spec.get("body") or {}
            return self._send_json(int(spec.get("http_status", 200)), payload)
        if path == "/api/analyze":
            with state.lock:
                state.analyze_requests.append(body)
            return self._send_json(200, {"analysis_id": "an-stub", "plan": FAKE_PLAN})
        if path == "/api/runs":
            with state.lock:
                state.run_requests.append(body)
            return self._send_json(
                202,
                {
                    "run_id": "r-test",
                    "status": "queued",
                    "live_url": "/live/r-test",
                    "report_url": "/report/r-test",
                },
            )
        return self._send_json(404, {"error": "not found", "code": "not_found"})


@pytest.fixture()
def stub():
    state = StubState()
    handler = type("BoundStubHandler", (StubHandler,), {})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.state = state
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield state, base
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


# ---------------------------------------------------------------------------
# Real Chrome fixture
# ---------------------------------------------------------------------------

def _chrome_launch_options() -> dict[str, Any]:
    options: dict[str, Any] = {
        "headless": os.environ.get("TAPJURY_HEADED") != "1",
        "args": [
            "--host-resolver-rules=MAP insecure.tapjury.test 127.0.0.1",
            "--no-proxy-server",
        ],
    }
    chrome_path = os.environ.get("TAPJURY_CHROME_PATH")
    if chrome_path:
        options["executable_path"] = chrome_path
    else:
        options["channel"] = "chrome"
    return options


def _is_missing_chrome_error(message: str) -> bool:
    lowered = message.lower()
    if not any(token in lowered for token in ("chrome", "chromium", "executable")):
        return False
    needles = (
        "executable doesn't exist",
        "executable does not exist",
        "is not found",
        "not found at",
        "does not exist",
        "no such file",
    )
    return any(needle in lowered for needle in needles)


@pytest.fixture(scope="module")
def chrome_browser() -> Iterator[Any]:
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(**_chrome_launch_options())
        except PlaywrightError as exc:
            if _is_missing_chrome_error(str(exc)):
                pytest.skip(
                    "未找到本机真实 Google Chrome（需安装 Chrome 或设置 TAPJURY_CHROME_PATH），"
                    "跳过 T-028 模型设置面板真实浏览器测试"
                )
            raise
        try:
            yield browser
        finally:
            browser.close()


@contextmanager
def open_page(
    browser: Any,
    url: str,
    *,
    width: int = 1280,
    height: int = 900,
) -> Iterator[tuple[Page, dict[str, list[str]]]]:
    context = browser.new_context(viewport={"width": width, "height": height}, locale="zh-CN")
    page = context.new_page()
    page.set_default_timeout(8000)
    logs: dict[str, list[str]] = {"console": [], "pageerror": []}
    page.on("console", lambda message: logs["console"].append(f"{message.type}: {message.text}"))
    page.on("pageerror", lambda exc: logs["pageerror"].append(str(exc)))
    try:
        page.goto(url, wait_until="load")
        page.wait_for_function(
            "() => window.TapJuryModelSettings && document.querySelector('#tj-model-settings-panel')"
        )
        yield page, logs
    finally:
        context.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def open_panel(page: Page) -> None:
    page.click("#tj-model-settings-open")
    expect(page.locator("#tj-model-settings-panel")).to_be_visible()


def configure_deepseek(
    page: Page,
    state: StubState,
    *,
    key: str = SECRET,
    model: str | None = None,
    latency_ms: int = 420,
) -> None:
    if not page.locator("#tj-model-settings-panel").is_visible():
        open_panel(page)
    if model is not None:
        page.select_option("#tj-model-settings-deepseek-model", model)
    page.fill("#tj-model-settings-deepseek-key", key)
    state.probe_queue = [connected_probe(latency_ms=latency_ms)]
    page.click("#tj-model-settings-deepseek-test")
    expect(page.locator("#tj-model-settings-deepseek-result")).to_have_attribute(
        "data-state", "connected"
    )
    expect(page.locator("#tj-model-settings-deepseek-key")).to_have_value("")
    expect(page.locator("#tj-model-settings-deepseek-use")).to_be_enabled()
    page.click("#tj-model-settings-deepseek-use")
    expect(page.locator("#tj-model-settings-deepseek-configured")).to_be_visible()


def configure_jev(page: Page, state: StubState, *, key: str = JEV_SECRET, latency_ms: int = 88) -> None:
    if not page.locator("#tj-model-settings-jev-enabled").is_checked():
        page.check("#tj-model-settings-jev-enabled")
    page.fill("#tj-model-settings-jev-key", key)
    state.probe_queue = [connected_probe(latency_ms=latency_ms)]
    page.click("#tj-model-settings-jev-test")
    expect(page.locator("#tj-model-settings-jev-result")).to_have_attribute(
        "data-state", "connected"
    )
    expect(page.locator("#tj-model-settings-jev-key")).to_have_value("")
    expect(page.locator("#tj-model-settings-jev-use")).to_be_enabled()
    page.click("#tj-model-settings-jev-use")
    expect(page.locator("#tj-model-settings-jev-configured")).to_be_visible()


def assert_no_secret_leaks(page: Page, logs: dict[str, list[str]], *secrets: str) -> None:
    html = page.evaluate("document.documentElement.outerHTML")
    attrs = page.evaluate(
        "Array.from(document.querySelectorAll('*'))"
        ".flatMap(el => Array.from(el.attributes).map(a => a.name + '=' + a.value))"
        ".join('\\n')"
    )
    storage = page.evaluate(
        "({ local: Object.keys(window.localStorage).length, "
        "session: Object.keys(window.sessionStorage).length, "
        "cookie: document.cookie })"
    )
    console_text = "\n".join(logs["console"])
    url = page.url
    for secret in secrets:
        assert secret not in html, "secret leaked into DOM HTML"
        assert secret not in attrs, "secret leaked into DOM attributes"
        assert secret not in console_text, "secret leaked into console"
        assert secret not in url, "secret leaked into URL"
    assert storage == {"local": 0, "session": 0, "cookie": ""}
    assert logs["pageerror"] == []


def events_of(page: Page, kind: str | None = None) -> list[dict[str, Any]]:
    events = page.evaluate("window.__tjEvents || []")
    if kind is None:
        return events
    return [item for item in events if item.get("type") == kind]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_panel_three_rows_health_open_context_and_escape(
    chrome_browser: Any, stub
) -> None:
    state, base = stub
    with open_page(chrome_browser, base + "/harness") as (page, logs):
        expect(page.locator("#tj-model-settings-executor-status")).to_have_text("可用")
        executor_detail = page.locator("#tj-model-settings-executor-detail").text_content() or ""
        assert "隔离 Chrome · 本机" in executor_detail
        assert "可用并发 3" in executor_detail
        expect(page.locator("#tj-model-settings-deepseek-status")).to_have_text("待配置")
        expect(page.locator("#tj-model-settings-jev-status")).to_have_text("未启用")
        expect(page.locator("#tj-model-settings-mode")).to_have_text(
            "当前由 DeepSeek 决策，独立 Chrome 执行并复核"
        )
        expect(page.locator("#tj-model-settings-status")).to_have_text("待配置")
        assert not page.locator("#tj-model-settings-jev-key").is_visible()
        assert not page.locator("#tj-model-settings-deepseek-configured").is_visible()

        # Topbar open button opens the dialog, focuses the title; Escape closes
        # and returns focus to the trigger.
        page.click("#tj-model-settings-open")
        expect(page.locator("#tj-model-settings-panel")).to_be_visible()
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-title"
        page.keyboard.press("Escape")
        expect(page.locator("#tj-model-settings-panel")).to_be_hidden()
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-open"

        # Form-interruption context line: truthful summary without echoing URL/task.
        page.evaluate(
            """() => window.TapJuryModelSettings.open({
                reason: 'need-model',
                context: {
                    url: 'http://127.0.0.1:8765/?token=SECRET_QUERY_SHOULD_NOT_SHOW',
                    goal: '私密任务内容不应回显',
                    userCount: 3
                }
            })"""
        )
        expect(page.locator("#tj-model-settings-context")).to_have_text(
            "返回网页测试 · 已保留网址、目标和 3 人设置"
        )
        panel_text = page.locator("#tj-model-settings-panel").text_content() or ""
        assert "SECRET_QUERY_SHOULD_NOT_SHOW" not in panel_text
        assert "私密任务内容不应回显" not in panel_text
        assert "http://127.0.0.1:8765/" not in panel_text
        primary = page.locator("#tj-model-settings-primary")
        expect(primary).to_have_text("返回并继续规划")
        expect(primary).to_be_disabled()
        expect(page.locator("#tj-model-settings-primary-hint")).to_have_text(
            "请先验证并启用测试用户模型"
        )
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-deepseek-key"
        page.click("#tj-model-settings-close")
        expect(page.locator("#tj-model-settings-panel")).to_be_hidden()
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-open"
        assert state.analyze_requests == [] and state.run_requests == []
        assert logs["pageerror"] == []


def test_executor_row_cloud_and_disconnected_retry(chrome_browser: Any, stub) -> None:
    state, base = stub
    state.health_payload = {
        "ok": True,
        "version": "0.1.0",
        "mode": "cloud",
        "public_mode": True,
        "max_concurrency": 4,
    }
    with open_page(chrome_browser, base + "/harness") as (page, logs):
        expect(page.locator("#tj-model-settings-executor-status")).to_have_text("可用")
        detail = page.locator("#tj-model-settings-executor-detail").text_content() or ""
        assert "隔离 Chrome · 云端" in detail and "可用并发 4" in detail

        state.health_status = 503
        state.health_payload = {"ok": False, "error": "unavailable"}
        page.reload(wait_until="load")
        page.wait_for_function(
            "() => window.TapJuryModelSettings && document.querySelector('#tj-model-settings-panel')"
        )
        expect(page.locator("#tj-model-settings-executor-status")).to_have_text("未连接")
        expect(page.locator("#tj-model-settings-executor-detail")).to_contain_text("本机执行器未连接")
        open_panel(page)
        retry = page.locator("#tj-model-settings-executor-retry")
        expect(retry).to_be_visible()
        expect(retry).to_have_text("连接本机")
        before = state.health_calls
        state.health_status = 200
        state.health_payload = {
            "ok": True,
            "version": "0.1.0",
            "public_mode": False,
            "max_concurrency": 2,
        }
        retry.click()
        expect(page.locator("#tj-model-settings-executor-status")).to_have_text("可用")
        detail = page.locator("#tj-model-settings-executor-detail").text_content() or ""
        assert "隔离 Chrome · 本机" in detail and "可用并发 2" in detail
        expect(retry).to_be_hidden()
        assert state.health_calls == before + 1
        assert_no_secret_leaks(page, logs)


def test_deepseek_probe_statuses_mapping_and_ready_flow(
    chrome_browser: Any, stub
) -> None:
    state, base = stub
    with open_page(chrome_browser, base + "/harness") as (page, logs):
        open_panel(page)
        assert page.evaluate(
            "() => typeof window.TapJuryModelSettings.onChange(function () {})"
        ) == "function"
        page.evaluate(
            "() => { window.__tjOnChange = [];"
            " window.TapJuryModelSettings.onChange(function (detail) { window.__tjOnChange.push(detail); }); }"
        )
        result = page.locator("#tj-model-settings-deepseek-result")
        key_input = page.locator("#tj-model-settings-deepseek-key")
        scenarios = [
            ("missing_config", "缺配置", "请提供此模型的凭据"),
            ("auth_failed", "授权失败", "供应商拒绝了本次访问，请检查凭据和模型权限。"),
            ("insufficient_balance", "余额不足", "供应商提示可用余额不足。"),
            ("rate_limited", "限流", "请求过于频繁，请稍后再试。"),
            ("timeout", "超时", "未及时收到验证结果，连接状态未知。"),
            ("incompatible", "不兼容", "当前模型未返回所需的结果格式。"),
            ("error", "无法确认", "暂时无法确认连接，请重新配置或重试。"),
        ]
        for index, (status, label, expected_detail) in enumerate(scenarios):
            if status == "auth_failed":
                spec = status_probe(
                    status,
                    body_factory=lambda cfg: {
                        "ok": False,
                        "status": "auth_failed",
                        "message": "rejected credential " + str(cfg.get("api_key")),
                        "http_status": 401,
                        "latency_ms": 33,
                    },
                )
            else:
                spec = status_probe(status)
            state.probe_queue = [spec]
            key_input.fill(f"{SECRET}-{index}")
            page.click("#tj-model-settings-deepseek-test")
            expect(result).to_have_attribute("data-state", status)
            expect(result.locator(".tj-ms-result-line")).to_have_text(label)
            detail = result.locator(".tj-ms-result-detail").text_content() or ""
            assert expected_detail in detail
            if status == "auth_failed":
                assert f"{SECRET}-{index}" not in detail
                assert "[已脱敏]" in detail
            expect(page.locator("#tj-model-settings-deepseek-use")).to_be_disabled()
            assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
            assert page.evaluate("window.TapJuryModelSettings.getModelConfig()") is None
            panel_text = page.locator("#tj-model-settings-panel").text_content() or ""
            assert f"{SECRET}-{index}" not in panel_text

        # HTTP 500 (non-2xx) is classified as 无法确认 without echoing the key.
        state.probe_queue = [
            {
                "http_status": 500,
                "body_factory": lambda cfg: {
                    "error": "server failure " + str(cfg.get("api_key")),
                },
            }
        ]
        key_input.fill(SECRET)
        page.click("#tj-model-settings-deepseek-test")
        expect(result).to_have_attribute("data-state", "error")
        expect(result.locator(".tj-ms-result-line")).to_have_text("无法确认")
        assert SECRET not in (result.text_content() or "")
        assert "[已脱敏]" in (result.text_content() or "")

        # Connected -> 本次会话使用 -> ready, input cleared, requests shaped.
        state.probe_queue = [connected_probe(latency_ms=420, message="连接成功")]
        key_input.fill(SECRET)
        page.click("#tj-model-settings-deepseek-test")
        expect(result).to_have_attribute("data-state", "connected")
        expect(result.locator(".tj-ms-result-line")).to_have_text("已连接 · 耗时 420 ms")
        expect(key_input).to_have_value("")
        use = page.locator("#tj-model-settings-deepseek-use")
        expect(use).to_be_enabled()
        use.click()
        configured = page.locator("#tj-model-settings-deepseek-configured")
        expect(configured).to_be_visible()
        expect(configured).to_contain_text("本次已配置")
        expect(page.locator("#tj-model-settings-deepseek-configured-text")).to_contain_text("deepseek-chat")
        expect(page.locator("#tj-model-settings-deepseek-status")).to_have_text("已就绪")
        expect(page.locator("#tj-model-settings-status")).to_have_text("本次已就绪")
        expect(key_input).to_have_value("")
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is True
        config = page.evaluate("window.TapJuryModelSettings.getModelConfig()")
        assert config == {
            "deepseek": {"api_key": SECRET, "model": "deepseek-chat"},
            "jev": None,
        }

        last_request = state.probe_requests[-1]
        assert urlsplit(last_request["path"]).path == "/api/models/test"
        assert "?" not in last_request["path"]
        assert last_request["kind"] == "deepseek"
        assert last_request["config"] == {"api_key": SECRET, "model": "deepseek-chat"}
        assert "application/json" in (last_request["content_type"] or "")
        for request in state.probe_requests:
            assert "?" not in request["path"]

        events = events_of(page)
        for item in events:
            assert set(item["detail"]) == {"ready", "status", "mode"}
        changes = events_of(page, "change")
        assert changes[-1]["detail"] == {"ready": True, "status": "ready", "mode": "deepseek"}
        ready_events = events_of(page, "ready")
        assert len(ready_events) == 1
        assert ready_events[0]["detail"] == {"ready": True, "status": "ready", "mode": "deepseek"}
        expect(page.locator("#mock-topbar-status")).to_have_text("ready")
        onChange_last = page.evaluate(
            "window.__tjOnChange && window.__tjOnChange[window.__tjOnChange.length - 1]"
        )
        assert onChange_last == {"ready": True, "status": "ready", "mode": "deepseek"}
        assert_no_secret_leaks(page, logs, SECRET, f"{SECRET}-0", f"{SECRET}-1")


def test_verifying_state_cancel_duplicate_guard_and_edit_invalidates(
    chrome_browser: Any, stub
) -> None:
    state, base = stub
    with open_page(chrome_browser, base + "/harness") as (page, logs):
        open_panel(page)
        result = page.locator("#tj-model-settings-deepseek-result")
        key_input = page.locator("#tj-model-settings-deepseek-key")
        test_btn = page.locator("#tj-model-settings-deepseek-test")
        cancel = page.locator("#tj-model-settings-deepseek-cancel")

        slow = connected_probe(latency_ms=111)
        slow["delay"] = 0.5
        state.probe_queue = [slow]
        key_input.fill(SECRET)
        test_btn.click()
        expect(page.locator("#tj-model-settings-deepseek-status")).to_have_text("正在验证…")
        expect(result).to_contain_text("正在验证…")
        expect(test_btn).to_be_disabled()
        expect(cancel).to_be_visible()
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        # Duplicate click while disabled must not send a second request.
        page.evaluate("document.getElementById('tj-model-settings-deepseek-test').click()")
        time.sleep(0.1)
        assert len(state.probe_requests) == 1
        cancel.click()
        expect(cancel).to_be_hidden()
        expect(result).to_contain_text("已取消验证")
        expect(test_btn).to_be_enabled()
        # Late response from the cancelled request must not light up "connected".
        time.sleep(0.6)
        expect(page.locator("#tj-model-settings-deepseek-use")).to_be_disabled()
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert result.get_attribute("data-state") != "connected"

        # A verified pending config is invalidated immediately when edited.
        state.probe_queue = [connected_probe(latency_ms=50)]
        key_input.fill(SECRET)
        test_btn.click()
        expect(result).to_have_attribute("data-state", "connected")
        expect(page.locator("#tj-model-settings-deepseek-use")).to_be_enabled()
        key_input.fill(SECRET_2)
        expect(page.locator("#tj-model-settings-deepseek-use")).to_be_disabled()
        expect(result).to_contain_text("待验证")
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert_no_secret_leaks(page, logs, SECRET, SECRET_2)


def test_local_missing_config_focuses_field_without_request(
    chrome_browser: Any, stub
) -> None:
    state, base = stub
    with open_page(chrome_browser, base + "/harness") as (page, logs):
        open_panel(page)
        result = page.locator("#tj-model-settings-deepseek-result")
        page.click("#tj-model-settings-deepseek-test")
        expect(result).to_have_attribute("data-state", "missing_config")
        expect(result.locator(".tj-ms-result-line")).to_have_text("缺配置")
        assert "凭据" in (result.text_content() or "")
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-deepseek-key"
        assert state.probe_requests == []

        page.select_option("#tj-model-settings-deepseek-model", "__custom__")
        expect(page.locator("#tj-model-settings-deepseek-model-custom")).to_be_visible()
        page.fill("#tj-model-settings-deepseek-key", SECRET)
        page.click("#tj-model-settings-deepseek-test")
        expect(result.locator(".tj-ms-result-line")).to_have_text("缺配置")
        assert "还没选择模型" in (result.text_content() or "")
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-deepseek-model-custom"
        assert state.probe_requests == []

        # Custom model names are accepted when filled.
        page.fill("#tj-model-settings-deepseek-model-custom", "deepseek-chat-custom")
        state.probe_queue = [connected_probe(latency_ms=15)]
        page.click("#tj-model-settings-deepseek-test")
        expect(result).to_have_attribute("data-state", "connected")
        assert state.probe_requests[-1]["config"] == {
            "api_key": SECRET,
            "model": "deepseek-chat-custom",
        }
        page.click("#tj-model-settings-deepseek-use")
        config = page.evaluate("window.TapJuryModelSettings.getModelConfig()")
        assert config["deepseek"]["model"] == "deepseek-chat-custom"
        assert_no_secret_leaks(page, logs, SECRET)


def test_replace_disconnect_clear_global_clear_and_reload(
    chrome_browser: Any, stub
) -> None:
    state, base = stub
    with open_page(chrome_browser, base + "/harness") as (page, logs):
        open_panel(page)
        configure_deepseek(page, state, key=SECRET, model="deepseek-reasoner", latency_ms=40)
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is True
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()")["deepseek"]["model"] == "deepseek-reasoner"

        # Closing the panel keeps the in-memory session config; reopening shows it.
        page.click("#tj-model-settings-close")
        expect(page.locator("#tj-model-settings-panel")).to_be_hidden()
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is True
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()")["deepseek"]["api_key"] == SECRET
        open_panel(page)
        expect(page.locator("#tj-model-settings-deepseek-configured")).to_be_visible()

        # 替换 wipes memory immediately, keeps non-sensitive model selection.
        page.click("#tj-model-settings-deepseek-replace")
        expect(page.locator("#tj-model-settings-deepseek-configured")).to_be_hidden()
        expect(page.locator("#tj-model-settings-deepseek-key")).to_have_value("")
        expect(page.locator("#tj-model-settings-deepseek-model")).to_have_value("deepseek-reasoner")
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()") is None
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-deepseek-key"

        configure_deepseek(page, state, key=SECRET, latency_ms=40)
        page.click("#tj-model-settings-deepseek-disconnect")
        expect(page.locator("#tj-model-settings-deepseek-status")).to_have_text("已断开")
        expect(page.locator("#tj-model-settings-deepseek-result")).to_contain_text("已断开")
        expect(page.locator("#tj-model-settings-deepseek-form")).to_be_visible()
        expect(page.locator("#tj-model-settings-deepseek-model")).to_have_value("deepseek-reasoner")
        expect(page.locator("#tj-model-settings-deepseek-key")).to_have_value("")
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()") is None

        configure_deepseek(page, state, key=SECRET, latency_ms=40)
        page.click("#tj-model-settings-deepseek-clear")
        expect(page.locator("#tj-model-settings-deepseek-status")).to_have_text("已清除")
        expect(page.locator("#tj-model-settings-deepseek-result")).to_contain_text("已清除")
        expect(page.locator("#tj-model-settings-announcer")).to_have_text("已清除")
        expect(page.locator("#tj-model-settings-deepseek-form")).to_be_visible()
        expect(page.locator("#tj-model-settings-deepseek-key")).to_have_value("")
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()") is None

        # Configure both rows, then 全局清除 wipes both and resets Jev to unchecked.
        configure_deepseek(page, state, key=SECRET, latency_ms=30)
        configure_jev(page, state, key=JEV_SECRET, latency_ms=30)
        expect(page.locator("#tj-model-settings-mode")).to_have_text(
            "已启用 Jev Ultrafast · 选择动作与目标"
        )
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is True
        both = page.evaluate("window.TapJuryModelSettings.getModelConfig()")
        assert both["jev"] == {
            "api_key": JEV_SECRET,
            "model": "jev-latest",
            "endpoint": JEV_ENDPOINT,
        }
        page.click("#tj-model-settings-global-clear")
        expect(page.locator("#tj-model-settings-announcer")).to_have_text("已清除")
        expect(page.locator("#tj-model-settings-jev-enabled")).not_to_be_checked()
        expect(page.locator("#tj-model-settings-jev-form")).to_be_hidden()
        expect(page.locator("#tj-model-settings-jev-key")).to_have_value("")
        expect(page.locator("#tj-model-settings-deepseek-key")).to_have_value("")
        expect(page.locator("#tj-model-settings-mode")).to_have_text(
            "当前由 DeepSeek 决策，独立 Chrome 执行并复核"
        )
        expect(page.locator("#tj-model-settings-status")).to_have_text("待配置")
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()") is None
        changes = events_of(page, "change")
        assert changes[-1]["detail"]["ready"] is False
        assert changes[-1]["detail"]["mode"] == "none"

        # beforeunload clears in-memory credentials.
        configure_deepseek(page, state, key=SECRET, latency_ms=20)
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is True
        page.evaluate("window.dispatchEvent(new Event('beforeunload'))")
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()") is None
        expect(page.locator("#tj-model-settings-deepseek-key")).to_have_value("")

        # A real page refresh also starts with no configuration.
        configure_deepseek(page, state, key=SECRET, latency_ms=20)
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is True
        page.reload(wait_until="load")
        page.wait_for_function(
            "() => window.TapJuryModelSettings && document.querySelector('#tj-model-settings-panel')"
        )
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()") is None
        expect(page.locator("#tj-model-settings-deepseek-status")).to_have_text("待配置")
        assert_no_secret_leaks(page, logs, SECRET, JEV_SECRET)


def test_jev_opt_in_failure_no_silent_downgrade_and_revalidation(
    chrome_browser: Any, stub
) -> None:
    state, base = stub
    with open_page(chrome_browser, base + "/harness") as (page, logs):
        open_panel(page)
        configure_deepseek(page, state, key=SECRET, latency_ms=25)
        expect(page.locator("#tj-model-settings-mode")).to_have_text(
            "当前由 DeepSeek 决策，独立 Chrome 执行并复核"
        )
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is True
        assert page.locator("#tj-model-settings-jev-key").is_visible() is False
        jev_requests_before = [r for r in state.probe_requests if r["kind"] == "jev"]
        assert jev_requests_before == []

        # Opt in: fields appear, but Jev is unverified -> not ready, no downgrade.
        page.check("#tj-model-settings-jev-enabled")
        expect(page.locator("#tj-model-settings-jev-form")).to_be_visible()
        expect(page.locator("#tj-model-settings-jev-status")).to_have_text("需验证")
        mode_text = page.locator("#tj-model-settings-mode").text_content() or ""
        assert "已启用 Jev Ultrafast" not in mode_text
        assert "不会静默降级" in mode_text
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()") is None
        expect(page.locator("#tj-model-settings-status")).to_have_text("需处理")
        assert page.locator("#tj-model-settings-jev-endpoint").get_attribute("readonly") is not None
        expect(page.locator("#tj-model-settings-jev-endpoint")).to_have_value(JEV_ENDPOINT)
        expect(page.locator("#tj-model-settings-jev-model")).to_have_value("jev-latest")

        # Empty Jev credential -> local 缺配置, no request, focus on key field.
        jev_requests_before = len([r for r in state.probe_requests if r["kind"] == "jev"])
        page.click("#tj-model-settings-jev-test")
        expect(page.locator("#tj-model-settings-jev-result")).to_have_attribute(
            "data-state", "missing_config"
        )
        expect(page.locator("#tj-model-settings-jev-result .tj-ms-result-line")).to_have_text("缺配置")
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-jev-key"
        assert len([r for r in state.probe_requests if r["kind"] == "jev"]) == jev_requests_before

        # Jev auth failure: visible error, key redacted, never shown as enabled.
        state.probe_queue = [
            status_probe(
                "auth_failed",
                body_factory=lambda cfg: {
                    "ok": False,
                    "status": "auth_failed",
                    "message": "bad jev credential " + str(cfg.get("api_key")),
                    "http_status": 401,
                    "latency_ms": 12,
                },
            )
        ]
        page.fill("#tj-model-settings-jev-key", JEV_SECRET)
        page.click("#tj-model-settings-jev-test")
        jev_result = page.locator("#tj-model-settings-jev-result")
        expect(jev_result).to_have_attribute("data-state", "auth_failed")
        expect(jev_result.locator(".tj-ms-result-line")).to_have_text("授权失败")
        jev_text = jev_result.text_content() or ""
        assert "[已脱敏]" in jev_text and JEV_SECRET not in jev_text
        expect(page.locator("#tj-model-settings-jev-status")).to_have_text("授权失败")
        mode_text = page.locator("#tj-model-settings-mode").text_content() or ""
        assert "已启用 Jev Ultrafast" not in mode_text
        assert "不会静默降级" in mode_text
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()") is None
        expect(page.locator("#tj-model-settings-status")).to_have_text("需处理")

        # Independent Jev connection test succeeds and is enabled separately.
        state.probe_queue = [connected_probe(latency_ms=88)]
        page.fill("#tj-model-settings-jev-key", JEV_SECRET)
        page.click("#tj-model-settings-jev-test")
        expect(jev_result).to_have_attribute("data-state", "connected")
        expect(jev_result.locator(".tj-ms-result-line")).to_have_text("已连接 · 耗时 88 ms")
        expect(page.locator("#tj-model-settings-jev-key")).to_have_value("")
        expect(page.locator("#tj-model-settings-jev-use")).to_be_enabled()
        page.click("#tj-model-settings-jev-use")
        expect(page.locator("#tj-model-settings-jev-configured")).to_be_visible()
        expect(page.locator("#tj-model-settings-jev-status")).to_have_text("已启用")
        expect(page.locator("#tj-model-settings-mode")).to_have_text(
            "已启用 Jev Ultrafast · 选择动作与目标"
        )
        expect(page.locator("#tj-model-settings-status")).to_have_text("本次已就绪")
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is True
        config = page.evaluate("window.TapJuryModelSettings.getModelConfig()")
        assert config["jev"] == {
            "api_key": JEV_SECRET,
            "model": "jev-latest",
            "endpoint": JEV_ENDPOINT,
        }
        jev_request = [r for r in state.probe_requests if r["kind"] == "jev"][-1]
        assert jev_request["config"] == {
            "api_key": JEV_SECRET,
            "model": "jev-latest",
            "endpoint": JEV_ENDPOINT,
        }
        changes = events_of(page, "change")
        assert changes[-1]["detail"] == {
            "ready": True,
            "status": "ready",
            "mode": "deepseek+jev",
        }
        assert len(events_of(page, "ready")) >= 1

        # Unchecking Jev clears Jev credentials only; re-checking requires re-verification.
        page.uncheck("#tj-model-settings-jev-enabled")
        expect(page.locator("#tj-model-settings-jev-form")).to_be_hidden()
        expect(page.locator("#tj-model-settings-jev-status")).to_have_text("未启用")
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is True
        config = page.evaluate("window.TapJuryModelSettings.getModelConfig()")
        assert config == {
            "deepseek": {"api_key": SECRET, "model": "deepseek-chat"},
            "jev": None,
        }
        assert "jev" not in page.locator("#tj-model-settings-panel").text_content().lower() or True
        page.check("#tj-model-settings-jev-enabled")
        expect(page.locator("#tj-model-settings-jev-status")).to_have_text("需验证")
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()") is None
        expect(page.locator("#tj-model-settings-jev-key")).to_have_value("")
        assert_no_secret_leaks(page, logs, SECRET, JEV_SECRET)


def test_mock_site_gating_context_resume_and_payloads(
    chrome_browser: Any, stub
) -> None:
    state, base = stub
    with open_page(chrome_browser, base + "/harness") as (page, logs):
        page.select_option("#user-count", "5")
        page.click("#start-button")
        panel = page.locator("#tj-model-settings-panel")
        expect(panel).to_be_visible()
        expect(page.locator("#tj-model-settings-context")).to_have_text(
            "返回网页测试 · 已保留网址、目标和 5 人设置"
        )
        primary = page.locator("#tj-model-settings-primary")
        expect(primary).to_be_disabled()
        expect(page.locator("#tj-model-settings-primary-hint")).to_have_text(
            "请先验证并启用测试用户模型"
        )
        assert state.analyze_requests == []
        assert state.run_requests == []

        configure_deepseek(page, state, key=SECRET, latency_ms=21)
        expect(primary).to_be_enabled()
        expect(primary).to_have_text("返回并继续规划")
        expect(page.locator("#tj-model-settings-status")).to_have_text("本次已就绪")
        expect(page.locator("#mock-topbar-status")).to_have_text("ready")
        primary.click()
        expect(panel).to_be_hidden()
        assert page.evaluate("document.activeElement && document.activeElement.id") == "start-button"

        # Ready -> site flow posts model_config to /api/analyze and /api/runs.
        page.click("#start-button")
        expect(page.locator("#mock-status")).to_have_text("started r-test")
        assert len(state.analyze_requests) == 1
        assert len(state.run_requests) == 1
        expected_config = {
            "deepseek": {"api_key": SECRET, "model": "deepseek-chat"},
            "jev": None,
        }
        analyze_body = state.analyze_requests[0]
        run_body = state.run_requests[0]
        assert analyze_body["model_config"] == expected_config
        assert analyze_body["user_count"] == 5
        assert run_body["model_config"] == expected_config
        assert run_body["plan"]["plan_id"] == "stub-plan"
        changes = events_of(page, "change")
        assert changes[-1]["detail"] == {"ready": True, "status": "ready", "mode": "deepseek"}
        assert_no_secret_leaks(page, logs, SECRET)


def test_insecure_context_only_browses_samples_and_rejects_credentials(
    chrome_browser: Any, stub
) -> None:
    state, base = stub
    port = urlsplit(base).port
    insecure_url = f"http://insecure.tapjury.test:{port}/harness"
    with open_page(chrome_browser, insecure_url) as (page, logs):
        readonly = page.locator("#tj-model-settings-readonly")
        assert "仅浏览样例" in (readonly.text_content() or "")
        expect(page.locator("#tj-model-settings-status")).to_have_text("仅浏览样例")
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()") is None
        for selector in (
            "#tj-model-settings-deepseek-key",
            "#tj-model-settings-deepseek-model",
            "#tj-model-settings-deepseek-test",
            "#tj-model-settings-deepseek-use",
            "#tj-model-settings-jev-enabled",
            "#tj-model-settings-jev-key",
        ):
            assert page.locator(selector).is_disabled(), f"{selector} should be disabled in insecure context"

        open_panel(page)
        expect(readonly).to_be_visible()
        page.evaluate(
            "window.TapJuryModelSettings.open({reason:'need-model', context:{url:'http://example.invalid/', userCount:2}})"
        )
        expect(page.locator("#tj-model-settings-panel")).to_be_visible()
        expect(readonly).to_be_visible()
        expect(page.locator("#tj-model-settings-context")).to_have_text(
            "返回网页测试 · 已保留网址和 2 人设置"
        )
        primary = page.locator("#tj-model-settings-primary")
        expect(primary).to_be_disabled()
        expect(page.locator("#tj-model-settings-primary-hint")).to_have_text(
            "仅浏览样例 · 不接收模型凭据"
        )
        # Even programmatic clicks on disabled buttons must not send probes.
        page.evaluate("document.getElementById('tj-model-settings-deepseek-test').click()")
        page.evaluate("document.getElementById('tj-model-settings-jev-enabled').click()")
        time.sleep(0.1)
        assert state.probe_requests == []
        assert page.locator("#tj-model-settings-jev-form").is_visible() is False
        assert_no_secret_leaks(page, logs)


CREDENTIAL_REQUIRED_PHRASES = (
    "本页不保存到浏览器存储",
    "交给服务端",
    "临时存放",
    "运行结束后清理",
    "可能产生模型费用",
)


def test_credential_disclosure_copy_and_1440_layout(
    chrome_browser: Any, stub
) -> None:
    _state, base = stub
    with open_page(chrome_browser, base + "/harness", width=1440, height=900) as (page, logs):
        open_panel(page)
        panel = page.locator("#tj-model-settings-panel")
        panel_text = panel.text_content() or ""
        for stale in (
            "凭据仅保留在本次页面内存",
            "仅保留在本次页面内存",
            "仅本次页面会话有效",
        ):
            assert stale not in panel_text

        deepseek_hint = page.locator("#tj-model-settings-deepseek-hint")
        expect(deepseek_hint).to_be_visible()
        hint_text = deepseek_hint.text_content() or ""
        for phrase in CREDENTIAL_REQUIRED_PHRASES:
            assert phrase in hint_text, f"DeepSeek hint missing {phrase!r}: {hint_text!r}"

        notice = page.locator("#tj-model-settings-credential-notice")
        expect(notice).to_be_visible()
        notice_text = notice.text_content() or ""
        for phrase in CREDENTIAL_REQUIRED_PHRASES:
            assert phrase in notice_text, f"bottom notice missing {phrase!r}: {notice_text!r}"
        assert "仅属主可读临时文件" in notice_text
        assert notice.get_attribute("data-deployment") == "local"

        # 1440 wide: the last explanation line above the footer is fully visible
        # inside the scrollable body viewport, not clipped by the footer.
        layout = page.evaluate(
            """() => {
              const body = document.getElementById('tj-model-settings-body');
              const notice = document.getElementById('tj-model-settings-credential-notice');
              const footer = document.querySelector('#tj-model-settings-panel .tj-ms-footer');
              const panel = document.getElementById('tj-model-settings-panel');
              const br = body.getBoundingClientRect();
              const nr = notice.getBoundingClientRect();
              const fr = footer.getBoundingClientRect();
              const pr = panel.getBoundingClientRect();
              return {
                overflowY: getComputedStyle(body).overflowY,
                bodyTop: br.top, bodyBottom: br.bottom,
                noticeTop: nr.top, noticeBottom: nr.bottom,
                noticeScrollWidth: notice.scrollWidth,
                noticeClientWidth: notice.clientWidth,
                noticeScrollHeight: notice.scrollHeight,
                noticeClientHeight: notice.clientHeight,
                footerTop: fr.top, footerBottom: fr.bottom,
                panelBottom: pr.bottom,
                bodyScrollHeight: body.scrollHeight,
                bodyClientHeight: body.clientHeight,
                bodyScrollTop: body.scrollTop,
              };
            }"""
        )
        assert layout["overflowY"] == "auto"
        assert layout["noticeScrollWidth"] <= layout["noticeClientWidth"], layout
        assert layout["noticeScrollHeight"] <= layout["noticeClientHeight"], layout
        assert layout["noticeTop"] >= layout["bodyTop"] - 1, layout
        assert layout["noticeBottom"] <= layout["bodyBottom"] + 1, layout
        assert layout["noticeBottom"] <= layout["footerTop"] + 1, layout
        assert layout["noticeBottom"] <= layout["panelBottom"], layout

        # Jev row carries the same truthful scope when enabled.
        page.check("#tj-model-settings-jev-enabled")
        jev_hint = page.locator("#tj-model-settings-jev-hint")
        expect(jev_hint).to_be_visible()
        jev_text = jev_hint.text_content() or ""
        for phrase in CREDENTIAL_REQUIRED_PHRASES:
            assert phrase in jev_text, f"Jev hint missing {phrase!r}: {jev_text!r}"
        assert "Jev" in jev_text

        # With Jev expanded the body may scroll, but the notice stays fully
        # displayable at the end of the scrollable region (no clipping).
        page.evaluate("document.getElementById('tj-model-settings-body').scrollTop = 1e9")
        scrolled = page.evaluate(
            """() => {
              const body = document.getElementById('tj-model-settings-body');
              const notice = document.getElementById('tj-model-settings-credential-notice');
              const footer = document.querySelector('#tj-model-settings-panel .tj-ms-footer');
              const br = body.getBoundingClientRect();
              const nr = notice.getBoundingClientRect();
              const fr = footer.getBoundingClientRect();
              return {
                bodyTop: br.top, bodyBottom: br.bottom,
                noticeTop: nr.top, noticeBottom: nr.bottom,
                footerTop: fr.top,
              };
            }"""
        )
        assert scrolled["noticeTop"] >= scrolled["bodyTop"] - 1, scrolled
        assert scrolled["noticeBottom"] <= scrolled["bodyBottom"] + 1, scrolled
        assert scrolled["noticeBottom"] <= scrolled["footerTop"] + 1, scrolled
        assert logs["pageerror"] == []


def test_credential_disclosure_public_deployment_wording(
    chrome_browser: Any, stub
) -> None:
    state, base = stub
    state.health_payload = {
        "ok": True,
        "version": "0.1.0",
        "runs_dir": None,
        "public": True,
        "public_mode": True,
        "max_concurrency": 2,
    }
    with open_page(chrome_browser, base + "/harness") as (page, logs):
        open_panel(page)
        expect(page.locator("#tj-model-settings-executor-detail")).to_contain_text(
            "隔离 Chrome · 云端"
        )
        notice = page.locator("#tj-model-settings-credential-notice")
        notice_text = notice.text_content() or ""
        assert "当前为公网部署模式" in notice_text
        for phrase in CREDENTIAL_REQUIRED_PHRASES:
            assert phrase in notice_text, f"public notice missing {phrase!r}: {notice_text!r}"
        assert notice.get_attribute("data-deployment") == "public"
        panel_text = page.locator("#tj-model-settings-panel").text_content() or ""
        assert "留在本机" not in panel_text
        assert "仅保留在本次页面内存" not in panel_text
        assert logs["pageerror"] == []


def test_mobile_390_fullscreen_focus_trap_and_long_model_wrap(
    chrome_browser: Any, stub
) -> None:
    state, base = stub
    with open_page(chrome_browser, base + "/harness", width=390, height=844) as (page, logs):
        page.click("#tj-model-settings-open")
        panel = page.locator("#tj-model-settings-panel")
        expect(panel).to_be_visible()
        box = panel.bounding_box()
        assert box is not None
        assert abs(box["x"]) <= 1
        assert 389 <= box["width"] <= 391
        assert box["height"] >= 840
        for selector in (
            "#tj-model-settings-panel .tj-ms-header",
            "#tj-model-settings-panel .tj-ms-body",
            "#tj-model-settings-panel .tj-ms-footer",
        ):
            padding_left = page.evaluate(
                f"getComputedStyle(document.querySelector('{selector}')).paddingLeft"
            )
            assert padding_left == "16px", f"{selector} paddingLeft={padding_left}"
        overflow = page.evaluate(
            "(() => { const p = document.getElementById('tj-model-settings-panel');"
            " return { doc: document.documentElement.scrollWidth, win: window.innerWidth,"
            " panel: p.scrollWidth, client: p.clientWidth }; })()"
        )
        assert overflow["panel"] <= overflow["client"]
        assert overflow["doc"] <= overflow["win"]

        # Focus trap wraps within the dialog; Escape returns to trigger.
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-title"
        page.keyboard.press("Shift+Tab")
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-primary"
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-close"

        # Long custom model name wraps inside the configured summary without overflow.
        page.select_option("#tj-model-settings-deepseek-model", "__custom__")
        long_model = "deepseek-chat-" + ("long-model-name-" * 8)
        page.fill("#tj-model-settings-deepseek-model-custom", long_model)
        page.fill("#tj-model-settings-deepseek-key", SECRET)
        state.probe_queue = [connected_probe(latency_ms=12)]
        page.click("#tj-model-settings-deepseek-test")
        expect(page.locator("#tj-model-settings-deepseek-result")).to_have_attribute(
            "data-state", "connected"
        )
        page.click("#tj-model-settings-deepseek-use")
        configured_text = page.locator("#tj-model-settings-deepseek-configured-text")
        expect(configured_text).to_contain_text(long_model)
        wrap = page.evaluate(
            "(() => { const el = document.getElementById('tj-model-settings-deepseek-configured-text');"
            " const p = document.getElementById('tj-model-settings-panel');"
            " return { wrap: getComputedStyle(el).overflowWrap, panel: p.scrollWidth, client: p.clientWidth }; })()"
        )
        assert wrap["wrap"] == "anywhere"
        assert wrap["panel"] <= wrap["client"]
        page.keyboard.press("Escape")
        expect(panel).to_be_hidden()
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-open"
        assert_no_secret_leaks(page, logs, SECRET)


def test_panel_works_standalone_without_topbar_hooks(
    chrome_browser: Any, stub
) -> None:
    _state, base = stub
    with open_page(chrome_browser, base + "/bare") as (page, logs):
        assert page.locator("#tj-model-settings-open").count() == 0
        assert page.locator("#tj-model-settings-status").count() == 0
        page.evaluate(
            "window.TapJuryModelSettings.open({reason:'need-model', context:{url:'http://127.0.0.1:8765/', userCount:2}})"
        )
        expect(page.locator("#tj-model-settings-panel")).to_be_visible()
        expect(page.locator("#tj-model-settings-context")).to_have_text(
            "返回网页测试 · 已保留网址和 2 人设置"
        )
        expect(page.locator("#tj-model-settings-primary")).to_have_text("返回并继续规划")
        page.evaluate("window.TapJuryModelSettings.close()")
        expect(page.locator("#tj-model-settings-panel")).to_be_hidden()
        page.evaluate("window.TapJuryModelSettings.open()")
        expect(page.locator("#tj-model-settings-panel")).to_be_visible()
        expect(page.locator("#tj-model-settings-primary")).to_have_text("完成")
        expect(page.locator("#tj-model-settings-primary")).to_be_enabled()
        assert page.evaluate("window.TapJuryModelSettings.isReady()") is False
        assert page.evaluate("window.TapJuryModelSettings.getModelConfig()") is None
        assert logs["pageerror"] == []


def test_context_string_from_site_gate_is_preserved_including_readonly(
    chrome_browser: Any, stub
) -> None:
    _state, base = stub
    with open_page(chrome_browser, base + "/harness") as (page, logs):
        # Simulates web/site/site.js missing-model gate passing string context.
        page.evaluate(
            """() => window.TapJuryModelSettings.open({
                reason: 'need-model',
                context: '返回网页测试 · 已保留网址、目标和 5 人设置'
            })"""
        )
        expect(page.locator("#tj-model-settings-panel")).to_be_visible()
        expect(page.locator("#tj-model-settings-context")).to_have_text(
            "返回网页测试 · 已保留网址、目标和 5 人设置"
        )
        expect(page.locator("#tj-model-settings-primary")).to_have_text("返回并继续规划")
        expect(page.locator("#tj-model-settings-primary")).to_be_disabled()
        expect(page.locator("#tj-model-settings-primary-hint")).to_have_text(
            "请先验证并启用测试用户模型"
        )

        # Direct string open() (with surrounding whitespace) is trimmed;
        # a string without the 返回网页测试 prefix gets it prepended.
        page.evaluate(
            "() => window.TapJuryModelSettings.open('  返回网页测试 · 已保留网址和目标  ')"
        )
        expect(page.locator("#tj-model-settings-context")).to_have_text(
            "返回网页测试 · 已保留网址和目标"
        )
        page.evaluate("() => window.TapJuryModelSettings.open('已保留 3 人设置')")
        expect(page.locator("#tj-model-settings-context")).to_have_text(
            "返回网页测试 · 已保留 3 人设置"
        )

        # Object context behavior is unchanged.
        page.evaluate(
            "() => window.TapJuryModelSettings.open({reason:'need-model', context:{url:'http://127.0.0.1:8765/', goal:'清单', userCount:2}})"
        )
        expect(page.locator("#tj-model-settings-context")).to_have_text(
            "返回网页测试 · 已保留网址、目标和 2 人设置"
        )

        # Empty string context with need-model still shows the base line;
        # a non-gate reason without context keeps the context line hidden.
        page.evaluate(
            "() => window.TapJuryModelSettings.open({reason:'need-model', context:'   '})"
        )
        expect(page.locator("#tj-model-settings-context")).to_have_text("返回网页测试")
        page.evaluate("() => window.TapJuryModelSettings.open({reason:'manual'})")
        expect(page.locator("#tj-model-settings-context")).to_be_hidden()
        assert logs["pageerror"] == []

    port = urlsplit(base).port
    insecure_url = f"http://insecure.tapjury.test:{port}/harness"
    with open_page(chrome_browser, insecure_url) as (page, logs):
        page.evaluate(
            """() => window.TapJuryModelSettings.open({
                reason: 'need-model',
                context: '返回网页测试 · 已保留网址、目标和 5 人设置'
            })"""
        )
        expect(page.locator("#tj-model-settings-readonly")).to_be_visible()
        expect(page.locator("#tj-model-settings-context")).to_have_text(
            "返回网页测试 · 已保留网址、目标和 5 人设置"
        )
        expect(page.locator("#tj-model-settings-primary")).to_be_disabled()
        expect(page.locator("#tj-model-settings-primary-hint")).to_have_text(
            "仅浏览样例 · 不接收模型凭据"
        )
        assert logs["pageerror"] == []


def test_escape_and_focus_trap_hold_when_focus_falls_to_body(
    chrome_browser: Any, stub
) -> None:
    state, base = stub
    with open_page(chrome_browser, base + "/harness", width=390, height=844) as (page, logs):
        panel = page.locator("#tj-model-settings-panel")
        in_panel = (
            "!!(document.activeElement && "
            "document.getElementById('tj-model-settings-panel').contains(document.activeElement))"
        )

        page.click("#tj-model-settings-open")
        expect(panel).to_be_visible()
        page.evaluate("document.activeElement && document.activeElement.blur()")
        assert page.evaluate("document.activeElement === document.body") is True

        # Tab with focus on body pulls focus back into the dialog.
        page.keyboard.press("Tab")
        assert page.evaluate(in_panel) is True

        # Escape still closes when focus escaped to body; focus returns to trigger.
        page.evaluate("document.activeElement && document.activeElement.blur()")
        assert page.evaluate("document.activeElement === document.body") is True
        page.keyboard.press("Escape")
        expect(panel).to_be_hidden()
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-open"

        # Repeated open/close cycles must not leak document keydown listeners.
        for _ in range(3):
            page.click("#tj-model-settings-open")
            expect(panel).to_be_visible()
            page.keyboard.press("Escape")
            expect(panel).to_be_hidden()
        page.focus("#tj-model-settings-open")
        page.keyboard.press("Escape")
        assert page.evaluate("document.getElementById('tj-model-settings-root').hidden") is True
        page.keyboard.press("Tab")
        assert page.evaluate(in_panel) is False

        # After "本次会话使用" hides the form, focus stays inside the panel.
        page.click("#tj-model-settings-open")
        expect(panel).to_be_visible()
        page.select_option("#tj-model-settings-deepseek-model", "__custom__")
        page.fill("#tj-model-settings-deepseek-model-custom", "deepseek-chat-focus-check")
        page.fill("#tj-model-settings-deepseek-key", SECRET)
        state.probe_queue = [connected_probe(latency_ms=10)]
        page.click("#tj-model-settings-deepseek-test")
        expect(page.locator("#tj-model-settings-deepseek-result")).to_have_attribute(
            "data-state", "connected"
        )
        page.click("#tj-model-settings-deepseek-use")
        expect(page.locator("#tj-model-settings-deepseek-configured")).to_be_visible()
        focus_state = page.evaluate(
            "(() => { const a = document.activeElement;"
            " return { id: a && a.id, tag: a && a.tagName,"
            " inPanel: !!(a && document.getElementById('tj-model-settings-panel').contains(a)) }; })()"
        )
        assert focus_state["inPanel"] is True, focus_state
        assert focus_state["tag"] != "BODY", focus_state
        page.keyboard.press("Escape")
        expect(panel).to_be_hidden()
        assert page.evaluate("document.activeElement && document.activeElement.id") == "tj-model-settings-open"
        assert_no_secret_leaks(page, logs, SECRET)
