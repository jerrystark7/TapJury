"""Optional live planner smoke test (real Chrome + real model, observe-only).

Gated by ``TAPJURY_LIVE_TESTS=1`` (docs/contracts.md section 14 / n-04
semantics): disabled tests are skipped; when explicitly enabled, any failure
(including missing Chrome or model configuration, or an invalid plan) FAILS the
test rather than being masked as skipped. The local page is only observed; no
click/fill or page mutation is performed. The API token is never printed.
"""
from __future__ import annotations

import http.server
import os
import threading

import pytest

from tapjury.core import auto_plan
from tapjury.shared.models import Plan

PAGE_HTML = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>待办清单</title></head>
<body>
  <h1>待办清单</h1>
  <ul><li>买牛奶</li></ul>
  <form>
    <input aria-label="新待办" placeholder="新待办">
    <button type="button" id="add">添加待办</button>
  </form>
  <button type="button" id="search">搜索待办</button>
  <button type="button" id="complete">标记完成</button>
</body>
</html>
"""


class _PageHandler(http.server.BaseHTTPRequestHandler):
    methods: list[str] = []

    def log_message(self, format, *args):  # noqa: A002 - quiet local server
        return

    def _handle(self) -> None:
        type(self).methods.append(self.command)
        payload = PAGE_HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    do_GET = _handle
    do_HEAD = _handle
    do_POST = _handle
    do_PUT = _handle
    do_DELETE = _handle


def test_live_planner_real_chrome_and_model_observe_only() -> None:
    if os.environ.get("TAPJURY_LIVE_TESTS") != "1":
        pytest.skip("live tests disabled (set TAPJURY_LIVE_TESTS=1 to enable)")

    _PageHandler.methods = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _PageHandler)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    plan = None
    failure: Exception | None = None
    url = ""
    try:
        port = server.server_address[1]
        url = f"http://127.0.0.1:{port}/"
        try:
            plan = auto_plan(url, user_count=2)
        except Exception as exc:
            failure = exc
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    if failure is not None:
        pytest.fail(f"live planner smoke failed: {failure}", pytrace=False)
    assert plan is not None
    assert isinstance(plan, Plan)
    plan.validate()
    assert plan.target.entry == url
    assert plan.target.version == "auto"
    assert [u.user_id for u in plan.users] == ["U1", "U2"]
    assert plan.must_cases(), "planner must produce at least one must case"
    assert all(c.case_id.startswith("A-") for c in plan.cases)
    # The planner must only observe (GET/HEAD); never click/fill/POST.
    assert _PageHandler.methods
    assert all(method in ("GET", "HEAD") for method in _PageHandler.methods)
