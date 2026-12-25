"""Real-Chrome tests for the multi-user live page (web/live/**).

Static tests are pure unit checks. Layout/behavior tests launch real Google
Chrome via Playwright against a local stub API/SSE server that delivers
scripted *real event* payloads and real PNG screenshots; no external network.
Chrome missing -> skipped with an explicit reason (never mocked).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import pytest
from playwright.sync_api import Browser, Page, expect, sync_playwright

from live_stub_server import LiveStubServer, iso_at, make_event
from tapjury.web import chrome_available

REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_DIR = REPO_ROOT / "web" / "live"
RUN_ID = "r-20261222T100000Z-abcd"

requires_chrome = pytest.mark.skipif(
    not chrome_available(),
    reason="真实 Chrome 未安装（TAPJURY_CHROME_PATH 或 /Applications/Google Chrome.app），跳过实况页实机测试",
)


def _launch_kwargs() -> dict[str, str]:
    override = os.environ.get("TAPJURY_CHROME_PATH", "").strip()
    if override:
        return {"executable_path": str(Path(override).expanduser())}
    if sys.platform == "darwin":
        default = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        if default.is_file():
            return {"executable_path": str(default)}
    return {"channel": "chrome"}


def _headless() -> bool:
    return os.environ.get("TAPJURY_HEADLESS", "").strip().lower() in {"1", "true", "yes", "on"}


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser | None]:
    if not chrome_available():
        yield None
        return
    with sync_playwright() as p:
        b = p.chromium.launch(
            headless=_headless(),
            args=["--no-first-run", "--no-default-browser-check", "--use-mock-keychain"],
            **_launch_kwargs(),
        )
        try:
            yield b
        finally:
            b.close()


@contextmanager
def open_page(browser: Browser, viewport: tuple[int, int] = (1440, 900)) -> Iterator[tuple[Page, list[str]]]:
    context = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]}, locale="zh-CN")
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    try:
        yield page, errors
    finally:
        try:
            context.close()
        except Exception:
            pass


@contextmanager
def live_stub() -> Iterator[LiveStubServer]:
    srv = LiveStubServer().start()
    try:
        yield srv
    finally:
        srv.state.release()
        srv.stop()


def _users_three() -> dict[str, Any]:
    users = [
        {"user_id": "U1", "name": "小禾·新手", "color_index": 0},
        {"user_id": "U2", "name": "阿迅·急性子", "color_index": 1},
        {"user_id": "U3", "name": "小岚·回访者", "color_index": 2},
    ]
    cases = [
        {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建中文笔记", "priority": "P1", "scope": "must", "goal": "新建一条中文笔记并再次读到它"},
        {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·急性子", "title": "快速连续编辑并切换", "priority": "P1", "scope": "must", "goal": "连续修改两条笔记并切换查看"},
        {"case_id": "A-03", "user_id": "U3", "user_name": "小岚·回访者", "title": "修改后关闭重开", "priority": "P1", "scope": "must", "goal": "修改一条笔记，关闭应用后重新打开核对"},
    ]
    return {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": users,
        "cases": cases,
        "must_total": 3,
        "explore_total": 0,
    }


def _obs_data(step: int, case_id: str, *, screenshot_step: int | None = None, app_state: str = "open") -> dict[str, Any]:
    sstep = step if screenshot_step is None else screenshot_step
    if app_state == "closed":
        return {"step": step, "app_state": "closed", "url": "", "title": "", "screenshot": None, "viewport": None, "text": ""}
    return {
        "step": step,
        "app_state": "open",
        "url": "http://127.0.0.1:8765/",
        "title": "本地笔记",
        "screenshot": f"evidence/{case_id}/step-{sstep:04d}.png",
        "viewport": {"width": 1280, "height": 800},
        "text": "本地笔记 保存 新建",
    }


def _events_three_users() -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", _users_three())
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "新建一条中文笔记并再次读到它", "priority": "P1", "title": "创建中文笔记"}, "A-01")
    add("case_started", {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·急性子", "goal": "连续修改两条笔记并切换查看", "priority": "P1", "title": "快速连续编辑并切换"}, "A-02")
    add("case_started", {"case_id": "A-03", "user_id": "U3", "user_name": "小岚·回访者", "goal": "修改一条笔记，关闭应用后重新打开核对", "priority": "P1", "title": "修改后关闭重开"}, "A-03")
    for case_id in ("A-01", "A-02", "A-03"):
        add("status", {"state": "thinking", "label": "正在判断下一步"}, case_id)
    for case_id in ("A-01", "A-02", "A-03"):
        add("observation", _obs_data(0, case_id), case_id)
    add("action", {"step": 1, "type": "click", "ok": True, "error": None, "description": "点击「新建笔记」", "target": {"id": "e1", "role": "button", "name": "新建笔记"}, "hit": {"x": 640, "y": 400}, "focus": None, "scroll": None, "element_box": {"x": 560, "y": 376, "width": 160, "height": 48}}, "A-01")
    add("observation", _obs_data(1, "A-01"), "A-01")
    add("action", {"step": 1, "type": "fill", "ok": True, "error": None, "description": "在「正文」输入：周六去西湖", "target": {"id": "e2", "role": "textbox", "name": "正文"}, "hit": None, "focus": {"x": 320, "y": 240}, "scroll": None, "element_box": {"x": 200, "y": 200, "width": 240, "height": 80}}, "A-02")
    add("observation", _obs_data(1, "A-02"), "A-02")
    add("action", {"step": 1, "type": "click", "ok": True, "error": None, "description": "点击「保存」", "target": {"id": "e1", "role": "button", "name": "保存"}, "hit": {"x": 1240, "y": 760}, "focus": None, "scroll": None, "element_box": {"x": 1160, "y": 730, "width": 160, "height": 60}}, "A-03")
    add("observation", _obs_data(1, "A-03"), "A-03")
    return events


def _bbox(locator: Any) -> dict[str, float]:
    box = locator.bounding_box()
    assert box is not None, "element has no bounding box"
    return box


def _mapped(fit: dict[str, float], vp: tuple[int, int], point: tuple[float, float]) -> tuple[float, float]:
    return (
        fit["x"] + fit["width"] * point[0] / vp[0],
        fit["y"] + fit["height"] * point[1] / vp[1],
    )


def _assert_close(actual: float, expected: float, tolerance: float = 2.0) -> None:
    assert abs(actual - expected) <= tolerance, f"expected {expected:.2f}, got {actual:.2f}"


# ------------------------------------------------------------------- static


def test_live_page_static_assets_are_self_contained_unit():
    html = (LIVE_DIR / "live.html").read_text(encoding="utf-8")
    css = (LIVE_DIR / "live.css").read_text(encoding="utf-8")
    js = (LIVE_DIR / "live.js").read_text(encoding="utf-8")
    for name, text in (("live.html", html), ("live.css", css), ("live.js", js)):
        assert "http://" not in text and "https://" not in text, f"{name} contains an external URL"
    assert "/assets/tokens.css" in html
    assert "/live/assets/live.css" in html and "/live/assets/live.js" in html
    for hook in ('id="live-grid"', 'id="mobile-strip"', 'id="plan-dialog"', 'id="trace-drawer"',
                 'id="btn-stop-all"', 'id="btn-stop-user"', 'id="replay-badge"', 'id="replay-slider"',
                 'id="replay-speed"', 'id="btn-motion"', 'id="snapshot-badge"'):
        assert hook in html, f"missing hook {hook}"
    # identity colors (T-080 v3) with same-name tokens + fallback values
    for idx, color in enumerate(("#2651FA", "#FF6B3D", "#08C49B", "#7A48E5", "#F25298"), start=1):
        assert f"var(--user-c{idx}, {color})" in css
    for idx, text_color in enumerate(("#FFFFFF", "#24120A", "#06271F", "#FFFFFF", "#22091C"), start=1):
        assert f"var(--user-c{idx}-text, {text_color})" in css
    for idx, line_color in enumerate(("#2045F5", "#BD3810", "#00725A", "#6537BF", "#9A2662"), start=1):
        assert f"var(--user-c{idx}-line, {line_color})" in css
    assert "prefers-reduced-motion" in css
    assert "data-reduced-motion" in css
    assert "animation: lj-ripple 320ms" in css
    assert "grid-template-columns: repeat(6, minmax(0, 1fr))" in css
    # T-083 v3 visual hooks
    for hook in ("trail-svg", "trail-path", "past-trails", "cursor-sign", "window.is-compact", "win-source"):
        assert hook in css, f"missing css hook {hook}"
    for token in ("trail-svg", "cursor-sign", "win-source", "past-trails", "focus-corners", "user-tl"):
        assert token in js, f"missing js hook {token}"
    assert 'id="stage-label"' in html and 'id="runtime-detail"' in html
    assert "EventSource" in js
    assert "/events?since=${S.lastSeq}" in js
    assert "/events?since=${replayCollectedSeq}" in js
    assert "/stop" in js and "case_id: id" in js
    assert "/runs/${encodeURIComponent(S.runId)}/" in js
    assert "replay=1" in js or "get('replay')" in js
    assert "source === 'replay'" in js
    assert "Math.random" not in js
    # v2 real moves playback replaces the old <=120ms / <=32px heuristic
    assert "dist <= 32" not in js and "dt <= 120" not in js
    assert "normalizeMoves" in js and "data.moves" in js and "startMoveAnimation" in js
    # T-036 B1/B4: frame-step sequencing, preloaded frame switch, step snapshot badge, short names
    assert "data-frame-step" not in js or "frameStep" in js  # attribute is set via dataset.frameStep
    assert "inflightDescription" in js and "正在点击" in js
    assert "操作已停，正在核验" in js and "已结束" in js
    assert "BRAND_SHORT_NAMES" in js and "小禾" in js and "阿迅" in js and "小岚" in js and "阿简" in js and "安安" in js
    assert "new Image()" in js
    assert "步骤快照" in html and "badge-snapshot" in css
    assert "回放" in js and "该运行没有实时事件记录（步骤快照）" in js
    assert "返回实时" in js
    assert "已请求停止" in js and "停止请求未送达，请重试" in js
    # T-066 B-01: perceptible activity-frame dwell constant replaces the old
    # permanent "observation never replaces activity frame" rule.
    assert "MIN_ACTIVITY_DWELL_MS = 500" in js
    assert "__tjLiveTiming" in js
    assert "observationKeepsActivityFrame" not in js


# ----------------------------------------------------------- desktop 3 users


@requires_chrome
def test_live_page_three_user_layout_real_geometry_and_controls(browser):
    events = _events_three_users()
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)

            # window headers use real identities (short tag name + role, numbered badge)
            wins = page.locator(".window")
            assert [page.locator(f'.window[data-user-id="{uid}"] .win-badge').inner_text() for uid in ("U1", "U2", "U3")] == ["01", "02", "03"]
            assert "小禾" in page.locator('.window[data-user-id="U1"] .win-name').inner_text()
            assert "新手" in page.locator('.window[data-user-id="U1"] .win-name').inner_text()
            assert "阿迅" in page.locator('.window[data-user-id="U2"] .win-name').inner_text()
            assert "小岚" in page.locator('.window[data-user-id="U3"] .win-name').inner_text()

            # top stats
            assert page.locator("#stat-active").inner_text() == "活跃 3"
            assert page.locator("#stat-queued").inner_text() == "排队 0"
            assert page.locator("#stat-verified").inner_text() == "已验证 0/3"
            assert page.locator("#stat-issues").inner_text() == "已发现问题 0"
            assert page.locator("#stat-blocked").inner_text() == "阻塞 0"
            assert page.locator("#product-label").inner_text() == "本地笔记 · Web"
            assert page.locator("#run-id").inner_text() == f"运行编号 {RUN_ID}"
            expect(page.locator("#stream-chip")).to_have_text("实时")
            expect(page.locator("#replay-badge")).to_be_hidden()
            expect(page.locator(".bar-replay")).to_be_hidden()

            # 3-user desktop layout: left large (~2/3) + right two equal stacked
            b1 = _bbox(page.locator('.window[data-user-id="U1"]'))
            b2 = _bbox(page.locator('.window[data-user-id="U2"]'))
            b3 = _bbox(page.locator('.window[data-user-id="U3"]'))
            assert b1["x"] < b2["x"]
            _assert_close(b2["x"], b3["x"])
            assert b3["y"] > b2["y"] + 20
            _assert_close(b1["y"], b2["y"])
            assert b1["width"] > b2["width"] * 1.5
            assert b1["height"] > b2["height"] * 1.5
            assert _bbox(wins.nth(0))["x"] == b1["x"]

            # cursor U1 = real hit point (640,400) of 1280x800 viewport
            cursor1 = page.locator('.window[data-user-id="U1"] .cursor')
            expect(cursor1).to_be_visible()
            fit1 = _bbox(page.locator('.window[data-user-id="U1"] .frame-fit'))
            c1 = _bbox(cursor1)
            ex, ey = _mapped(fit1, (1280, 800), (640, 400))
            _assert_close(c1["x"], ex)
            _assert_close(c1["y"], ey)
            assert cursor1.locator(".cursor-tag").inner_text() == "小禾"
            assert "点击「新建笔记」" in page.locator('.window[data-user-id="U1"] .win-action').inner_text()
            assert page.locator('.window[data-user-id="U1"] .win-step').inner_text() == "第 1 步"

            # focus box U2 = real element_box (200,200,240,80)
            focus2 = page.locator('.window[data-user-id="U2"] .focus-box')
            expect(focus2).to_be_visible()
            fit2 = _bbox(page.locator('.window[data-user-id="U2"] .frame-fit'))
            fbox = _bbox(focus2)
            # T-080 §4.2: focus frame expands 3 viewport px around the real box.
            fx, fy = _mapped(fit2, (1280, 800), (197, 197))
            _assert_close(fbox["x"], fx)
            _assert_close(fbox["y"], fy)
            _assert_close(fbox["width"], fit2["width"] * 246 / 1280)
            _assert_close(fbox["height"], fit2["height"] * 86 / 800)
            assert "在「正文」输入" in page.locator('.window[data-user-id="U2"] .win-action').inner_text()
            expect(page.locator('.window[data-user-id="U2"] .cursor')).to_be_hidden()

            # cursor U3 near right/bottom edge: tag flips, tip stays at hit point
            cursor3 = page.locator('.window[data-user-id="U3"] .cursor')
            expect(cursor3).to_be_visible()
            fit3 = _bbox(page.locator('.window[data-user-id="U3"] .frame-fit'))
            c3 = _bbox(cursor3)
            ex3, ey3 = _mapped(fit3, (1280, 800), (1240, 760))
            _assert_close(c3["x"], ex3)
            _assert_close(c3["y"], ey3)
            cls3 = cursor3.get_attribute("class") or ""
            assert "tag-left" in cls3 and "tag-above" in cls3

            # pushed real click event -> ripple at hit point + cursor moves without restart
            ripple = page.locator('.window[data-user-id="U1"] .ripple')
            expect(ripple).to_have_count(0, timeout=3000)  # let the initial real click ring fade
            srv.state.push(make_event(101, "action", {
                "step": 2, "type": "click", "ok": True, "error": None, "description": "点击「保存」",
                "target": {"id": "e2", "role": "button", "name": "保存"},
                "hit": {"x": 800, "y": 200}, "focus": None, "scroll": None,
                "element_box": {"x": 760, "y": 180, "width": 80, "height": 40},
            }, case_id="A-01", ts=iso_at(60), run_id=RUN_ID))
            ripple = page.locator('.window[data-user-id="U1"] .ripple')
            expect(ripple).to_have_count(1)
            rbox = _bbox(ripple)
            rx, ry = _mapped(fit1, (1280, 800), (800, 200))
            _assert_close(rbox["x"] + rbox["width"] / 2, rx, 2.5)
            _assert_close(rbox["y"] + rbox["height"] / 2, ry, 2.5)
            expect(cursor1).to_be_visible()
            page.wait_for_function(
                """([x, y]) => {
                    const el = document.querySelector('.window[data-user-id="U1"] .cursor');
                    const fit = document.querySelector('.window[data-user-id="U1"] .frame-fit');
                    if (!el || !fit) return false;
                    const r = el.getBoundingClientRect(), f = fit.getBoundingClientRect();
                    return Math.abs(r.left - (f.left + f.width * 800 / 1280)) < 2.5 &&
                           Math.abs(r.top - (f.top + f.height * 200 / 800)) < 2.5;
                }""",
                arg=[ex, ey],
                timeout=3000,
            )
            assert "点击「保存」" in page.locator('.window[data-user-id="U1"] .win-action').inner_text()

            # real page switch (URL change) clears old pointer/focus from the old page
            srv.state.push(make_event(110, "observation", {
                "step": 2, "app_state": "open", "url": "http://127.0.0.1:8765/page2", "title": "第二页",
                "screenshot": "evidence/A-03/step-0002.png", "viewport": {"width": 1280, "height": 800}, "text": "第二页",
            }, case_id="A-03", ts=iso_at(61), run_id=RUN_ID))
            expect(page.locator('.window[data-user-id="U3"] .cursor')).to_be_hidden()
            srv.state.push(make_event(111, "action", {
                "step": 3, "type": "click", "ok": True, "error": None, "description": "点击「返回」",
                "target": {"id": "e1", "role": "button", "name": "返回"},
                "hit": {"x": 100, "y": 100}, "focus": None, "scroll": None,
                "element_box": {"x": 60, "y": 80, "width": 80, "height": 40},
            }, case_id="A-03", ts=iso_at(62), run_id=RUN_ID))
            cursor3 = page.locator('.window[data-user-id="U3"] .cursor')
            expect(cursor3).to_be_visible()
            fit3 = _bbox(page.locator('.window[data-user-id="U3"] .frame-fit'))
            c3 = _bbox(cursor3)
            ex3, ey3 = _mapped(fit3, (1280, 800), (100, 100))
            _assert_close(c3["x"], ex3)
            _assert_close(c3["y"], ey3)
            assert "tag-left" not in (cursor3.get_attribute("class") or "")

            # trace drawer opens with real timed events and snapshot link, returns to live
            page.click("#btn-trace")
            drawer = page.locator("#trace-drawer")
            expect(drawer).to_be_visible()
            assert page.locator("#btn-trace-close").inner_text() == "返回实时"
            trace_text = drawer.inner_text()
            assert "点击「新建笔记」" in trace_text and "点击「保存」" in trace_text
            links = page.locator('#trace-drawer .trace-link')
            assert links.count() >= 2
            hrefs = links.evaluate_all("els => els.map(e => e.getAttribute('href'))")
            assert f"/runs/{RUN_ID}/evidence/A-01/step-0000.png" in hrefs
            assert f"/runs/{RUN_ID}/evidence/A-01/step-0001.png" in hrefs
            page.click("#btn-trace-close")
            expect(drawer).to_be_hidden()

            # plan dialog lists target, users, cases and closes with Escape
            page.click("#btn-plan")
            dialog = page.locator("#plan-dialog")
            expect(dialog).to_be_visible()
            plan_text = dialog.inner_text()
            assert "目标产品" in plan_text and "本地笔记" in plan_text
            assert "AI 用户（3）" in plan_text and "小禾·新手" in plan_text
            assert "创建中文笔记" in plan_text and "必测 3" in plan_text
            page.keyboard.press("Escape")
            expect(dialog).to_be_hidden()

            # push real verdicts + finish -> stats, result pills, report link, closed chip
            srv.state.push(make_event(112, "status", {"state": "done", "label": "已完成"}, case_id="A-01", ts=iso_at(61), run_id=RUN_ID))
            srv.state.push(make_event(113, "verdict", {"case_id": "A-01", "result": "PASS", "reason": "重新打开后内容一致", "issue": None, "missing": []}, case_id="A-01", ts=iso_at(62), run_id=RUN_ID))
            srv.state.push(make_event(114, "status", {"state": "done", "label": "已完成"}, case_id="A-02", ts=iso_at(63), run_id=RUN_ID))
            srv.state.push(make_event(115, "verdict", {"case_id": "A-02", "result": "PASS", "reason": "两次修改均保留", "issue": None, "missing": []}, case_id="A-02", ts=iso_at(64), run_id=RUN_ID))
            srv.state.push(make_event(116, "status", {"state": "blocked", "label": "无法确认重开画面"}, case_id="A-03", ts=iso_at(65), run_id=RUN_ID))
            srv.state.push(make_event(117, "verdict", {"case_id": "A-03", "result": "FAIL", "reason": "已提示保存，重开后仍显示旧内容", "issue": {"category": "data_loss", "priority": "P0", "title": "保存后重开仍是旧内容"}, "missing": []}, case_id="A-03", ts=iso_at(66), run_id=RUN_ID))
            srv.state.push(make_event(118, "run_finished", {"status": "completed"}, case_id=None, ts=iso_at(67), run_id=RUN_ID))
            expect(page.locator("#stat-verified")).to_have_text("已验证 3/3")
            expect(page.locator("#stat-issues")).to_have_text("已发现问题 1")
            expect(page.locator("#stat-blocked")).to_have_text("阻塞 0")
            expect(page.locator("#stat-active")).to_have_text("活跃 0")
            expect(page.locator('.window[data-user-id="U1"] .win-verdict')).to_contain_text("通过 PASS")
            expect(page.locator('.window[data-user-id="U3"] .win-verdict')).to_contain_text("失败 FAIL")
            expect(page.locator("#report-link")).to_be_visible()
            assert page.locator("#report-link").get_attribute("href") == f"/report/{RUN_ID}"
            expect(page.locator("#elapsed")).to_have_text("01:07")
            srv.state.release()
            expect(page.locator("#stream-chip")).to_have_text("已结束")
            assert errors == [], f"page errors: {errors}"


# ------------------------------------------------------ stop controls & failure


@requires_chrome
def test_live_page_stop_controls_post_real_requests_and_report_failure(browser):
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}, {"user_id": "U2", "name": "阿迅·急性子", "color_index": 1}],
        "cases": [
            {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"},
            {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·急性子", "title": "连续编辑", "priority": "P1", "scope": "must", "goal": "连续编辑笔记"},
        ],
        "must_total": 2, "explore_total": 0,
    })
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, "A-01")
    add("case_started", {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·急性子", "goal": "连续编辑笔记", "priority": "P1", "title": "连续编辑"}, "A-02")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-02")
    add("observation", _obs_data(0, "A-01"), "A-01")
    add("observation", _obs_data(0, "A-02"), "A-02")

    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(2)
            expect(page.locator("#btn-stop-all")).to_be_enabled()
            expect(page.locator("#btn-stop-user")).to_have_text("停止小禾")

            page.click("#btn-stop-user")
            expect(page.locator("#notice")).to_be_visible()
            expect(page.locator("#notice")).to_contain_text("已请求停止 小禾")
            assert srv.state.stop_bodies == [{"case_id": "A-01"}]

            page.click('[data-switch-user="U2"]')
            expect(page.locator("#btn-stop-user")).to_have_text("停止阿迅")

            srv.state.fail_stop_count = 1
            page.click("#btn-stop-user")
            expect(page.locator("#notice")).to_contain_text("停止请求未送达，请重试")
            expect(page.locator("#notice")).to_contain_text("HTTP 500")
            assert srv.state.stop_bodies == [{"case_id": "A-01"}]

            page.click("#btn-stop-user")
            expect(page.locator("#notice")).to_contain_text("已请求停止 阿迅")
            assert srv.state.stop_bodies == [{"case_id": "A-01"}, {"case_id": "A-02"}]

            # emergency stop all needs no confirmation and sends case_id null
            assert page.locator("#plan-dialog").is_hidden()
            page.click("#btn-stop-all")
            expect(page.locator("#notice")).to_contain_text("已请求停止全部")
            assert srv.state.stop_bodies[-1] == {"case_id": None}
            assert len(srv.state.stop_bodies) == 3
            assert errors == [], f"page errors: {errors}"


# --------------------------------------------------------- reconnect with since


@requires_chrome
def test_live_page_reconnects_with_since_without_duplicates(browser):
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建中文笔记", "priority": "P1", "scope": "must", "goal": "新建并再次读到"}],
        "must_total": 1, "explore_total": 0,
    })
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "新建并再次读到", "priority": "P1", "title": "创建中文笔记"}, "A-01")
    add("observation", _obs_data(0, "A-01"), "A-01")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01")
    add("action", {"step": 1, "type": "click", "ok": True, "error": None, "description": "点击「保存」", "target": {"id": "e1", "role": "button", "name": "保存"}, "hit": {"x": 300, "y": 300}, "focus": None, "scroll": None, "element_box": {"x": 250, "y": 270, "width": 100, "height": 60}}, "A-01")
    add("observation", _obs_data(1, "A-01"), "A-01")
    add("verdict", {"case_id": "A-01", "result": "PASS", "reason": "内容一致", "issue": None, "missing": []}, "A-01")
    add("run_finished", {"status": "completed"}, None)

    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=False)
        srv.state.disconnect_after_seq = 3  # first SSE drops abruptly after seq 3
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            # reconnect with since=3 happens automatically; no restart, run completes
            deadline = time.time() + 8
            while time.time() < deadline and len(srv.state.sse_sinces) < 2:
                page.wait_for_timeout(100)
            assert srv.state.sse_sinces[:2] == [0, 3]
            expect(page.locator("#stat-verified")).to_have_text("已验证 1/1")
            expect(page.locator("#stream-chip")).to_have_text("已结束")
            expect(page.locator("#report-link")).to_be_visible()

            page.click("#btn-trace")
            drawer = page.locator("#trace-drawer")
            expect(drawer).to_be_visible()
            # events for A-01: case_started, status, observation, action, observation, verdict = 6
            expect(drawer.locator(".trace-item")).to_have_count(6)
            text = drawer.inner_text()
            assert text.count("开始任务：创建中文笔记") == 1
            assert text.count("点击「保存」") == 1
            assert text.count("通过 PASS") == 1
            assert errors == [], f"page errors: {errors}"


# ------------------------------------------------------------------ replay mode


@requires_chrome
def test_live_page_replay_badge_slider_speed_and_no_stop_controls(browser):
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}, {"user_id": "U2", "name": "阿迅·急性子", "color_index": 1}],
        "cases": [
            {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"},
            {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·急性子", "title": "连续编辑", "priority": "P1", "scope": "must", "goal": "连续编辑笔记"},
        ],
        "must_total": 2, "explore_total": 0,
    })
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, "A-01")
    add("observation", _obs_data(0, "A-01"), "A-01")
    add("action", {"step": 1, "type": "click", "ok": True, "error": None, "description": "点击「保存」", "target": {"id": "e1", "role": "button", "name": "保存"}, "hit": {"x": 640, "y": 400}, "focus": None, "scroll": None, "element_box": {"x": 560, "y": 376, "width": 160, "height": 48}}, "A-01")
    add("observation", _obs_data(1, "A-01"), "A-01")
    add("verdict", {"case_id": "A-01", "result": "PASS", "reason": "内容一致", "issue": None, "missing": []}, "A-01")
    add("case_started", {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·急性子", "goal": "连续编辑笔记", "priority": "P1", "title": "连续编辑"}, "A-02")
    add("verdict", {"case_id": "A-02", "result": "FAIL", "reason": "重开后丢失修改", "issue": {"category": "data_loss", "priority": "P0", "title": "保存后重开仍显示旧内容"}, "missing": []}, "A-02")
    add("run_finished", {"status": "completed"}, None)

    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.meta.update({"status": "completed", "source": "replay", "report_available": True})
        srv.state.set_events(events, hold_open=False)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
            expect(page.locator("#replay-badge")).to_be_visible()
            expect(page.locator("#replay-badge")).to_have_text("回放")
            expect(page.locator(".window")).to_have_count(2)
            expect(page.locator("#replay-slider")).to_be_enabled()
            # replay viewer never exposes live stop controls
            expect(page.locator(".bar-live")).to_be_hidden()
            expect(page.locator("#btn-stop-all")).to_be_hidden()
            expect(page.locator(".bar-replay")).to_be_visible()
            expect(page.locator("#btn-replay-toggle")).to_be_visible()
            options = page.locator("#replay-speed option").evaluate_all("els => els.map(e => e.value)")
            assert options == ["0.5", "1", "2", "4"]

            # pause if playing
            if page.locator("#btn-replay-toggle").inner_text() == "暂停":
                page.click("#btn-replay-toggle")
            expect(page.locator("#btn-replay-toggle")).to_have_text(re.compile("播放|重播"))

            # seek to start (only run_started applied)
            page.eval_on_selector("#replay-slider", "el => { el.value = '0'; el.dispatchEvent(new Event('input', {bubbles: true})); }")
            expect(page.locator("#stat-verified")).to_have_text("已验证 0/2")
            expect(page.locator('.window[data-user-id="U1"] .win-state')).to_have_text("等待空位")
            expect(page.locator('.window[data-user-id="U2"] .win-state')).to_have_text("等待空位")

            # seek to the end -> final verdicts/stats from real events
            page.eval_on_selector("#replay-slider", "el => { el.value = el.max; el.dispatchEvent(new Event('input', {bubbles: true})); }")
            expect(page.locator("#stat-verified")).to_have_text("已验证 2/2")
            expect(page.locator("#stat-issues")).to_have_text("已发现问题 1")
            expect(page.locator('.window[data-user-id="U1"] .win-verdict')).to_contain_text("通过 PASS")
            expect(page.locator('.window[data-user-id="U2"] .win-verdict')).to_contain_text("失败 FAIL")
            expect(page.locator("#report-link")).to_be_visible()
            assert srv.state.stop_bodies == []

            # speed change + resume from end restarts playback
            page.select_option("#replay-speed", "4")
            expect(page.locator("#btn-replay-toggle")).to_have_text("重播")
            page.click("#btn-replay-toggle")
            expect(page.locator("#btn-replay-toggle")).to_have_text("暂停")
            page.click("#btn-replay-toggle")  # pause again before close
            assert srv.state.stop_bodies == []
            assert errors == [], f"page errors: {errors}"

        # source == "replay" (without ?replay=1) also enters replay mode
        with open_page(browser, (1280, 800)) as (page2, errors2):
            page2.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page2.locator("#replay-badge")).to_be_visible()
            expect(page2.locator("#replay-badge")).to_have_text("回放")
            expect(page2.locator(".bar-live")).to_be_hidden()
            expect(page2.locator(".bar-replay")).to_be_visible()
            assert errors2 == [], f"page errors: {errors2}"


# --------------------------------------------------------------- mobile layout


@requires_chrome
def test_live_page_mobile_single_main_window_and_thumbnail_strip(browser):
    # T-080 §4.1: 390x844 keeps all three windows on one screen — main window
    # on top (head 36 / frame 224 / action row 44) and two 174px secondary
    # windows below; tapping a secondary window or thumbnail swaps main.
    events = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", _users_three())
    for case_id in ("A-01", "A-02", "A-03"):
        add("case_started", {"case_id": case_id, "title": "任务", "priority": "P1", "goal": "完成目标"}, case_id)
        add("observation", _obs_data(0, case_id), case_id)

    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (390, 844)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            # three windows on screen; main on top, two secondary below side by side
            for uid in ("U1", "U2", "U3"):
                expect(page.locator(f'.window[data-user-id="{uid}"]')).to_be_visible()
            top_box = _bbox(page.locator(".top"))
            assert top_box["height"] <= 96 + 1, top_box
            assert top_box["y"] >= -1
            main = page.locator('.window[data-user-id="U1"]')
            small2 = page.locator('.window[data-user-id="U2"]')
            small3 = page.locator('.window[data-user-id="U3"]')
            assert main.get_attribute("data-main") == "true"
            assert small2.get_attribute("data-arrow-size") == "mini"
            assert small3.get_attribute("data-arrow-size") == "mini"
            bm = _bbox(main)
            b2 = _bbox(small2)
            b3 = _bbox(small3)
            _assert_close(bm["x"], 16)
            _assert_close(bm["width"], 358)
            _assert_close(b2["width"], 174)
            _assert_close(b3["width"], 174)
            _assert_close(b2["y"], b3["y"])
            assert b3["x"] > b2["x"] + b2["width"]
            _assert_close(b3["x"] - (b2["x"] + b2["width"]), 10)
            assert b2["y"] > bm["y"] + bm["height"]
            _assert_close(_bbox(main.locator(".win-head"))["height"], 36)
            _assert_close(_bbox(main.locator(".stage"))["height"], 224)
            _assert_close(_bbox(main.locator(".win-foot"))["height"], 44)
            _assert_close(_bbox(small2.locator(".win-head"))["height"], 32)
            _assert_close(_bbox(small2.locator(".stage"))["height"], 109)
            # bottom bar carries the per-user identity switch (6s timeline 54px wide)
            assert page.locator("#user-switch .user-btn").count() == 3
            assert page.locator("#user-switch .user-btn").first.evaluate("el => el.querySelector('.user-tl').getBoundingClientRect().width") == 54
            # thumbnail strip visible with three real users; selected marked with text
            strip = page.locator("#mobile-strip")
            expect(strip).to_be_visible()
            expect(strip.locator(".thumb")).to_have_count(3)
            expect(strip.locator('[data-thumb-user="U1"]')).to_have_attribute("aria-pressed", "true")
            assert "已选" in strip.locator('[data-thumb-user="U1"]').inner_text()
            assert "排队中" not in strip.inner_text()
            # emergency stop all is reachable at the bottom
            expect(page.locator("#btn-stop-all")).to_be_visible()
            expect(page.locator("#btn-overview")).to_be_hidden()
            # tapping a secondary window swaps it into the main slot once
            small2.locator(".stage").click()
            expect(page.locator('.window[data-user-id="U2"]')).to_have_attribute("data-main", "true")
            expect(page.locator('.window[data-user-id="U1"]')).to_have_attribute("data-main", "false")
            _assert_close(_bbox(page.locator('.window[data-user-id="U2"]'))["width"], 358)
            _assert_close(_bbox(page.locator('.window[data-user-id="U1"]'))["width"], 174)
            expect(strip.locator('[data-thumb-user="U2"]')).to_have_attribute("aria-pressed", "true")
            assert "已选" in strip.locator('[data-thumb-user="U2"]').inner_text()
            expect(page.locator("#btn-stop-user")).to_have_text("停止阿迅")
            # thumbnail strip still switches main/secondary
            strip.locator('[data-thumb-user="U3"]').click()
            expect(page.locator('.window[data-user-id="U3"]')).to_have_attribute("data-main", "true")
            expect(page.locator('.window[data-user-id="U2"]')).to_have_attribute("data-main", "false")
            expect(strip.locator('[data-thumb-user="U3"]')).to_have_attribute("aria-pressed", "true")
            assert "已选" in strip.locator('[data-thumb-user="U3"]').inner_text()
            expect(page.locator("#btn-stop-user")).to_have_text("停止小岚")
            # no horizontal page overflow at 390px and no vertical clipping of stop-all
            metrics = page.evaluate("() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth})")
            assert metrics["sw"] <= metrics["iw"] + 1
            btn_box = _bbox(page.locator("#btn-stop-all"))
            assert btn_box["y"] + btn_box["height"] <= 844 + 1
            assert errors == [], f"page errors: {errors}"


# ------------------------------------------------------- 5 users grid + focus


@requires_chrome
def test_live_page_five_user_grid_focus_and_overview(browser):
    users = [
        {"user_id": "U1", "name": "小禾·新手", "color_index": 0},
        {"user_id": "U2", "name": "阿迅·急性子", "color_index": 1},
        {"user_id": "U3", "name": "小岚·回访者", "color_index": 2},
        {"user_id": "U4", "name": "阿简·熟练用户", "color_index": 3},
        {"user_id": "U5", "name": "安安·容易出错", "color_index": 4},
    ]
    cases = [
        {"case_id": f"A-0{i}", "user_id": f"U{i}", "user_name": users[i - 1]["name"], "title": f"任务 {i}", "priority": "P1", "scope": "must", "goal": f"目标 {i}"}
        for i in range(1, 6)
    ]
    events = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {"target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"}, "users": users, "cases": cases, "must_total": 5, "explore_total": 0})
    for i in range(1, 6):
        add("case_started", {"case_id": f"A-0{i}", "title": f"任务 {i}", "priority": "P1", "goal": f"目标 {i}"}, f"A-0{i}")
        add("status", {"state": "thinking", "label": "正在判断下一步"}, f"A-0{i}")
        add("observation", _obs_data(0, f"A-0{i}"), f"A-0{i}")

    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(5)
            expect(page.locator("#stat-active")).to_have_text("活跃 5")

            boxes = [_bbox(page.locator(f'.window[data-user-id="U{i}"]')) for i in range(1, 6)]
            widths = [b["width"] for b in boxes]
            assert max(widths) - min(widths) <= 2.0  # equal-sized tiles
            # row 1: 3 tiles; row 2: 2 tiles centered
            _assert_close(boxes[0]["y"], boxes[1]["y"])
            _assert_close(boxes[1]["y"], boxes[2]["y"])
            _assert_close(boxes[3]["y"], boxes[4]["y"])
            assert boxes[3]["y"] > boxes[0]["y"] + 50
            assert boxes[0]["x"] < boxes[1]["x"] < boxes[2]["x"]
            assert boxes[0]["x"] < boxes[3]["x"] < boxes[1]["x"] < boxes[4]["x"] < boxes[2]["x"]
            _assert_close(boxes[3]["x"] - boxes[0]["x"], boxes[2]["x"] - boxes[4]["x"])
            assert "安安" in page.locator('.window[data-user-id="U5"] .win-name').inner_text()
            assert "容易出错" in page.locator('.window[data-user-id="U5"] .win-name').inner_text()

            # focus user 4 -> main window on left, four switchable thumbnails on the right
            page.locator('.window[data-user-id="U4"] .win-focus').click()
            expect(page.locator("#live-grid")).to_have_class(re.compile("is-focused"))
            expect(page.locator('.window[data-user-id="U4"]')).to_have_class(re.compile("is-focused"))
            expect(page.locator("#stat-active")).to_have_text("活跃 5")  # viewing never changes execution state
            fb = _bbox(page.locator('.window[data-user-id="U4"]'))
            others = {uid: _bbox(page.locator(f'.window[data-user-id="{uid}"]')) for uid in ("U1", "U2", "U3", "U5")}
            for b in others.values():
                assert b["x"] > fb["x"] + fb["width"] - 1
                assert b["width"] < fb["width"] / 2
                assert b["height"] < fb["height"] / 2
            ys = [others[uid]["y"] for uid in ("U1", "U2", "U3", "U5")]
            assert ys == sorted(ys) and len(set(round(y, 1) for y in ys)) == 4
            assert "原尺寸" in page.locator('.window[data-user-id="U4"] .win-zoom').inner_text()
            # original-size zoom inside the focused window, then back to fit
            zoom_btn = page.locator('.window[data-user-id="U4"] .win-zoom')
            zoom_btn.click()
            expect(page.locator('.window[data-user-id="U4"] .stage')).to_have_class(re.compile("zoomed"))
            expect(zoom_btn).to_have_text("适配画面")
            zbox = _bbox(page.locator('.window[data-user-id="U4"] .frame-fit'))
            _assert_close(zbox["width"], 1280, 1)
            _assert_close(zbox["height"], 800, 1)
            zoom_btn.click()
            expect(page.locator('.window[data-user-id="U4"] .stage')).not_to_have_class(re.compile("zoomed"))
            expect(zoom_btn).to_have_text("原尺寸")
            # switching focused user via bottom user button keeps focus mode and moves main window
            page.click('[data-switch-user="U2"]')
            expect(page.locator('.window[data-user-id="U2"]')).to_have_class(re.compile("is-focused"))
            expect(page.locator('.window[data-user-id="U4"]')).not_to_have_class(re.compile("is-focused"))

            # overview restores the original 3 + 2 layout; Escape from focus also restores
            page.click("#btn-overview")
            expect(page.locator("#live-grid")).not_to_have_class(re.compile("is-focused"))
            restored = _bbox(page.locator('.window[data-user-id="U1"]'))
            _assert_close(restored["x"], boxes[0]["x"])
            _assert_close(restored["width"], boxes[0]["width"])
            page.click('[data-switch-user="U5"]')
            page.click("#btn-focus")
            expect(page.locator('.window[data-user-id="U5"]')).to_have_class(re.compile("is-focused"))
            page.keyboard.press("Escape")
            expect(page.locator("#live-grid")).not_to_have_class(re.compile("is-focused"))
            expect(page.locator('.window[data-user-id="U5"]')).not_to_have_class(re.compile("is-focused"))
            assert errors == [], f"page errors: {errors}"


# --------------------------------------------------- reduced motion & old runs


@requires_chrome
def test_live_page_reduced_motion_keeps_static_pointer_and_hit_ring(browser):
    events = _events_three_users()[:10]
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            page.click("#btn-motion")
            assert page.evaluate("() => document.documentElement.dataset.reducedMotion") == "true"
            assert page.locator("#btn-motion").get_attribute("aria-pressed") == "true"
            assert "开" in page.locator("#btn-motion").inner_text()
            srv.state.push(make_event(201, "action", {
                "step": 2, "type": "click", "ok": True, "error": None, "description": "点击「保存」",
                "target": {"id": "e2", "role": "button", "name": "保存"},
                "hit": {"x": 500, "y": 300}, "focus": None, "scroll": None,
                "element_box": {"x": 460, "y": 280, "width": 80, "height": 40},
            }, case_id="A-01", ts=iso_at(80), run_id=RUN_ID))
            ripple = page.locator('.window[data-user-id="U1"] .ripple')
            expect(ripple).to_have_count(1)
            anim = ripple.evaluate("el => getComputedStyle(el).animationName")
            assert anim == "none"  # static hit ring instead of expansion
            cursor = page.locator('.window[data-user-id="U1"] .cursor')
            expect(cursor).to_be_visible()
            assert cursor.evaluate("el => getComputedStyle(el).transitionDuration") in ("0s", "0.001s", "1e-06s")
            # a newer real status event puts the status label back on the window
            srv.state.push(make_event(202, "status", {"state": "thinking", "label": "正在判断下一步"}, case_id="A-01", ts=iso_at(81), run_id=RUN_ID))
            expect(page.locator('.window[data-user-id="U1"] .win-action')).to_have_text("正在判断下一步")
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_page_old_run_without_live_events_shows_snapshot_notice(browser):
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.meta.update({
            "status": "completed",
            "pending": False,
            "live": {"available": False, "last_seq": 0},
            "report_available": True,
        })
        srv.state.set_events([], hold_open=False)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            panel = page.locator("#state-panel")
            expect(panel).to_be_visible()
            expect(page.locator("#state-title")).to_have_text("该运行没有实时事件记录（步骤快照）")
            expect(page.locator("#state-actions a")).to_have_attribute("href", f"/report/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(0)
            expect(page.locator("#stream-chip")).to_have_text("步骤快照")
            # no synthetic cursors or windows are fabricated for old runs
            assert page.locator(".cursor").count() == 0
            assert srv.state.sse_sinces == []
            assert errors == [], f"page errors: {errors}"


# ------------------------------------------------------- v2 real moves playback


@requires_chrome
def test_live_page_plays_real_millisecond_moves_and_old_events_static(browser):
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        events: list[dict[str, Any]] = []
        seq = 0

        def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
            nonlocal seq
            seq += 1
            events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

        add("run_started", {
            "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
            "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
            "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"}],
            "must_total": 1, "explore_total": 0,
        })
        add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, "A-01")
        add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01")
        add("observation", _obs_data(0, "A-01"), "A-01")
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            cursor = page.locator('.window[data-case-id="A-01"] .cursor')
            fit = _bbox(page.locator('.window[data-case-id="A-01"] .frame-fit'))

            # Old event without `moves`: only the static real landing marker (no fabricated path).
            srv.state.push(make_event(101, "action", {
                "step": 1, "type": "click", "ok": True, "error": None, "description": "点击「旧样式」",
                "target": {"id": "e1", "role": "button", "name": "旧样式"},
                "hit": {"x": 500, "y": 300}, "focus": None, "scroll": None,
                "element_box": {"x": 460, "y": 280, "width": 80, "height": 40},
            }, case_id="A-01", ts=iso_at(60), run_id=RUN_ID))
            expect(cursor).to_be_visible()
            cbox = _bbox(cursor)
            ex, ey = _mapped(fit, (1280, 800), (500, 300))
            _assert_close(cbox["x"], ex)
            _assert_close(cbox["y"], ey)
            ripple = page.locator('.window[data-case-id="A-01"] .ripple')
            expect(ripple).to_have_count(1)
            expect(ripple).to_have_count(0, timeout=3000)

            # Install a rAF sampler to observe the cursor during a moves-driven action.
            page.evaluate("""() => {
                window.__cursorSamples = [];
                const t0 = performance.now();
                const loop = () => {
                    const win = document.querySelector('.window[data-case-id="A-01"]');
                    const cur = win && win.querySelector('.cursor');
                    const frame = win && win.querySelector('.frame-fit');
                    if (cur && frame && !cur.hidden) {
                        const c = cur.getBoundingClientRect(), f = frame.getBoundingClientRect();
                        if (f.width > 0 && f.height > 0) {
                            window.__cursorSamples.push([
                                (c.left - f.left) / f.width,
                                (c.top - f.top) / f.height,
                                performance.now() - t0,
                            ]);
                        }
                    }
                    if (performance.now() - t0 < 1200) requestAnimationFrame(loop);
                };
                requestAnimationFrame(loop);
            }""")
            moves = [[500, 300, 0], [560, 340, 60], [640, 380, 120], [700, 450, 180]]
            srv.state.push(make_event(102, "action", {
                "step": 2, "type": "click", "ok": True, "error": None, "description": "点击「移动」",
                "target": {"id": "e1", "role": "button", "name": "移动"},
                "hit": {"x": 700, "y": 450}, "focus": None, "scroll": None,
                "element_box": {"x": 650, "y": 420, "width": 100, "height": 60},
                "moves": moves,
            }, case_id="A-01", ts=iso_at(61), run_id=RUN_ID))
            expect(cursor).to_be_visible()
            expect(ripple).to_have_count(1)  # ripple appears at real hit after the move finishes
            page.wait_for_timeout(350)
            samples = page.evaluate("() => window.__cursorSamples || []")
            xs = [s[0] for s in samples if isinstance(s, list) and len(s) >= 3]
            between = [x for x in xs if (500 / 1280 + 0.01) < x < (700 / 1280 - 0.01)]
            assert len({round(x, 3) for x in between}) >= 2, f"no interpolated path samples: {xs}"
            cbox = _bbox(cursor)
            ex, ey = _mapped(fit, (1280, 800), (700, 450))
            _assert_close(cbox["x"], ex, 2.5)
            _assert_close(cbox["y"], ey, 2.5)

            # Fill with moves: pointer travels to the field center; focus frame appears.
            srv.state.push(make_event(103, "action", {
                "step": 3, "type": "fill", "ok": True, "error": None, "description": "在「正文」输入：x",
                "target": {"id": "e2", "role": "textbox", "name": "正文"},
                "hit": None, "focus": {"x": 320, "y": 240}, "scroll": None,
                "element_box": {"x": 200, "y": 200, "width": 240, "height": 80},
                "moves": [[700, 450, 0], [600, 400, 50], [320, 240, 130]],
            }, case_id="A-01", ts=iso_at(62), run_id=RUN_ID))
            expect(page.locator('.window[data-case-id="A-01"] .focus-box')).to_be_visible()
            page.wait_for_timeout(260)
            cbox = _bbox(cursor)
            ex, ey = _mapped(fit, (1280, 800), (320, 240))
            _assert_close(cbox["x"], ex, 2.5)
            _assert_close(cbox["y"], ey, 2.5)
            assert errors == [], f"page errors: {errors}"


# ------------------------------------------------- T-021 F-02 / F-04 regressions


@requires_chrome
def test_live_windows_follow_must_cases_only_explore_user_has_no_window(browser):
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        users = [
            {"user_id": "U1", "name": "小禾·新手", "color_index": 0},
            {"user_id": "U2", "name": "阿迅·急性子", "color_index": 1},
            {"user_id": "U3", "name": "小岚·回访者", "color_index": 2},
            {"user_id": "U4", "name": "阿简·熟练用户", "color_index": 3},
        ]
        cases = [
            {"case_id": "N-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建中文笔记", "priority": "P1", "scope": "must", "goal": "新建并再次读到"},
            {"case_id": "N-02", "user_id": "U2", "user_name": "阿迅·急性子", "title": "快速连续编辑", "priority": "P0", "scope": "must", "goal": "连续修改并切换"},
            {"case_id": "N-03", "user_id": "U3", "user_name": "小岚·回访者", "title": "关闭重开", "priority": "P0", "scope": "must", "goal": "关闭后重新打开核对"},
            {"case_id": "E-01", "user_id": "U4", "user_name": "阿简·熟练用户", "title": "探索查找资料", "priority": "P2", "scope": "explore", "goal": "找出蓝伞记录"},
        ]
        start = make_event(1, "run_started", {
            "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "B", "platform": "web"},
            "users": users, "cases": cases, "must_total": 3, "explore_total": 1,
        }, run_id=RUN_ID)
        srv.state.set_events([start], hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            assert page.locator(".window").evaluate_all("els => els.map(e => e.dataset.caseId)") == ["N-01", "N-02", "N-03"]
            assert page.locator('.window[data-user-id="U4"]').count() == 0
            assert page.locator('[data-case-id="E-01"]').count() == 0
            expect(page.locator("#stat-active")).to_have_text("活跃 0")
            expect(page.locator("#stat-queued")).to_have_text("排队 3")
            expect(page.locator("#stat-verified")).to_have_text("已验证 0/3")
            expect(page.locator('.window[data-case-id="N-01"]')).to_have_class(re.compile(r"\bu-c1\b"))
            expect(page.locator('.window[data-case-id="N-02"]')).to_have_class(re.compile(r"\bu-c2\b"))
            expect(page.locator('.window[data-case-id="N-03"]')).to_have_class(re.compile(r"\bu-c3\b"))
            assert page.locator('.window[data-case-id="N-01"] .win-case').inner_text() == "N-01"
            assert page.locator('.window[data-case-id="N-01"] .win-goal').inner_text() == "创建中文笔记"
            b1 = _bbox(page.locator('.window[data-case-id="N-01"]'))
            b2 = _bbox(page.locator('.window[data-case-id="N-02"]'))
            b3 = _bbox(page.locator('.window[data-case-id="N-03"]'))
            assert b1["width"] > b2["width"] * 1.5
            assert b1["height"] > b2["height"] * 1.5
            assert b3["y"] > b2["y"] + 20

            srv.state.push(make_event(2, "case_started", {
                "case_id": "N-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "新建并再次读到",
                "priority": "P1", "title": "创建中文笔记",
            }, case_id="N-01", ts=iso_at(1), run_id=RUN_ID))
            expect(page.locator("#stat-active")).to_have_text("活跃 1")
            expect(page.locator("#stat-queued")).to_have_text("排队 2")
            expect(page.locator(".window")).to_have_count(3)
            assert page.locator('.window[data-user-id="U4"]').count() == 0
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_same_user_two_must_cases_get_separate_windows(browser):
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        users = [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}]
        cases = [
            {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"},
            {"case_id": "A-02", "user_id": "U1", "user_name": "小禾·新手", "title": "完成切换", "priority": "P1", "scope": "must", "goal": "完成状态切换"},
        ]
        events: list[dict[str, Any]] = []
        seq = 0

        def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
            nonlocal seq
            seq += 1
            events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

        add("run_started", {"target": {"name": "本地待办", "entry": "http://127.0.0.1:8766/", "version": "auto", "platform": "web"}, "users": users, "cases": cases, "must_total": 2, "explore_total": 0})
        add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, "A-01")
        add("case_started", {"case_id": "A-02", "user_id": "U1", "user_name": "小禾·新手", "goal": "完成状态切换", "priority": "P1", "title": "完成切换"}, "A-02")
        add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01")
        add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-02")
        add("observation", _obs_data(0, "A-01"), "A-01")
        add("observation", _obs_data(0, "A-02"), "A-02")
        add("action", {"step": 1, "type": "click", "ok": True, "error": None, "description": "点击「新建笔记」", "target": {"id": "e1", "role": "button", "name": "新建笔记"}, "hit": {"x": 640, "y": 400}, "focus": None, "scroll": None, "element_box": {"x": 560, "y": 376, "width": 160, "height": 48}}, "A-01")
        add("observation", _obs_data(1, "A-01"), "A-01")
        add("action", {"step": 1, "type": "fill", "ok": True, "error": None, "description": "在「正文」输入：买牛奶", "target": {"id": "e2", "role": "textbox", "name": "正文"}, "hit": None, "focus": {"x": 320, "y": 240}, "scroll": None, "element_box": {"x": 200, "y": 200, "width": 240, "height": 80}}, "A-02")
        add("observation", _obs_data(1, "A-02"), "A-02")
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(2)
            assert page.locator(".window").evaluate_all("els => els.map(e => e.dataset.caseId)") == ["A-01", "A-02"]
            assert page.locator(".window").evaluate_all("els => els.map(e => e.dataset.userId)") == ["U1", "U1"]
            expect(page.locator('.window[data-case-id="A-01"]')).to_have_class(re.compile(r"\bu-c1\b"))
            expect(page.locator('.window[data-case-id="A-02"]')).to_have_class(re.compile(r"\bu-c1\b"))
            assert page.locator('.window[data-case-id="A-01"] .win-case').inner_text() == "A-01"
            assert page.locator('.window[data-case-id="A-02"] .win-case').inner_text() == "A-02"
            assert page.locator('.window[data-case-id="A-01"] .win-goal').inner_text() == "创建笔记"
            assert page.locator('.window[data-case-id="A-02"] .win-goal').inner_text() == "完成切换"
            # actions, cursor and focus stay inside their own session window
            expect(page.locator('.window[data-case-id="A-01"] .win-action')).to_contain_text("点击「新建笔记」")
            expect(page.locator('.window[data-case-id="A-02"] .win-action')).to_contain_text("在「正文」输入")
            expect(page.locator('.window[data-case-id="A-01"] .cursor')).to_be_visible()
            expect(page.locator('.window[data-case-id="A-01"] .focus-box')).to_be_hidden()
            expect(page.locator('.window[data-case-id="A-02"] .focus-box')).to_be_visible()
            expect(page.locator('.window[data-case-id="A-02"] .cursor')).to_be_hidden()
            assert page.locator("#user-switch .user-btn").evaluate_all("els => els.map(e => e.dataset.switchCase)") == ["A-01", "A-02"]
            assert "A-01" in page.locator('[data-switch-case="A-01"]').inner_text()
            assert "A-02" in page.locator('[data-switch-case="A-02"]').inner_text()

            # stopping "this user" stops the selected must session only
            page.click('[data-switch-case="A-01"]')
            page.click("#btn-stop-user")
            expect(page.locator("#notice")).to_contain_text("已请求停止 小禾")
            deadline = time.time() + 3
            while time.time() < deadline and len(srv.state.stop_bodies) < 1:
                page.wait_for_timeout(50)
            assert srv.state.stop_bodies[0] == {"case_id": "A-01"}
            page.click('[data-switch-case="A-02"]')
            page.click("#btn-stop-user")
            expect(page.locator("#notice")).to_contain_text("已请求停止 小禾")
            deadline = time.time() + 3
            while time.time() < deadline and len(srv.state.stop_bodies) < 2:
                page.wait_for_timeout(50)
            assert srv.state.stop_bodies[1] == {"case_id": "A-02"}

            page.click('.window[data-case-id="A-02"] .win-trace')
            drawer = page.locator("#trace-drawer")
            expect(drawer).to_be_visible()
            trace_text = drawer.inner_text()
            assert "在「正文」输入" in trace_text
            assert "点击「新建笔记」" not in trace_text
            page.click("#btn-trace-close")
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_focus_box_only_shown_for_latest_fill_action(browser):
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        events: list[dict[str, Any]] = []
        seq = 0

        def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
            nonlocal seq
            seq += 1
            events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

        add("run_started", {
            "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "B", "platform": "web"},
            "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
            "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"}],
            "must_total": 1, "explore_total": 0,
        })
        add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, "A-01")
        add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01")
        add("observation", _obs_data(0, "A-01"), "A-01")

        def push_event(etype: str, data: dict[str, Any]) -> None:
            nonlocal seq
            seq += 1
            srv.state.push(make_event(seq, etype, data, case_id="A-01", ts=iso_at(seq * 0.3), run_id=RUN_ID))

        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            focus_box = page.locator('.window[data-case-id="A-01"] .focus-box')
            expect(focus_box).to_be_hidden()

            # fill action -> focus frame appears; its paired observation (same step) keeps it
            push_event("action", {"step": 1, "type": "fill", "ok": True, "error": None, "description": "在「正文」输入：第一段", "target": {"id": "e2", "role": "textbox", "name": "正文"}, "hit": None, "focus": {"x": 320, "y": 240}, "scroll": None, "element_box": {"x": 200, "y": 200, "width": 240, "height": 80}})
            expect(focus_box).to_be_visible()
            push_event("observation", _obs_data(1, "A-01"))
            expect(focus_box).to_be_visible()

            # a new click action clears the old focus frame immediately
            push_event("action", {"step": 2, "type": "click", "ok": True, "error": None, "description": "点击「保存」", "target": {"id": "e1", "role": "button", "name": "保存"}, "hit": {"x": 500, "y": 300}, "focus": None, "scroll": None, "element_box": {"x": 460, "y": 280, "width": 80, "height": 40}})
            expect(focus_box).to_be_hidden()
            push_event("observation", _obs_data(2, "A-01"))

            # a new fill shows a new focus frame at the new field box
            push_event("action", {"step": 3, "type": "fill", "ok": True, "error": None, "description": "在「标题」输入：新标题", "target": {"id": "e1", "role": "textbox", "name": "标题"}, "hit": None, "focus": {"x": 200, "y": 100}, "scroll": None, "element_box": {"x": 100, "y": 80, "width": 200, "height": 40}})
            expect(focus_box).to_be_visible()
            fit = _bbox(page.locator('.window[data-case-id="A-01"] .frame-fit'))
            fbox = _bbox(focus_box)
            fx, fy = _mapped(fit, (1280, 800), (97, 77))
            _assert_close(fbox["x"], fx)
            _assert_close(fbox["y"], fy)
            _assert_close(fbox["width"], fit["width"] * 206 / 1280)
            _assert_close(fbox["height"], fit["height"] * 46 / 800)

            # wait action clears focus; paired observation does not bring it back
            push_event("action", {"step": 4, "type": "wait", "ok": True, "error": None, "description": "等待", "target": None, "hit": None, "focus": None, "scroll": None, "element_box": None})
            expect(focus_box).to_be_hidden()
            push_event("observation", _obs_data(4, "A-01"))
            expect(focus_box).to_be_hidden()

            # fill at step 5 stays visible for observation step 5, but a newer observation clears it
            push_event("action", {"step": 5, "type": "fill", "ok": True, "error": None, "description": "在「正文」输入：第二段", "target": {"id": "e2", "role": "textbox", "name": "正文"}, "hit": None, "focus": {"x": 320, "y": 240}, "scroll": None, "element_box": {"x": 200, "y": 200, "width": 240, "height": 80}})
            expect(focus_box).to_be_visible()
            push_event("observation", _obs_data(5, "A-01"))
            expect(focus_box).to_be_visible()
            push_event("observation", _obs_data(6, "A-01"))
            expect(focus_box).to_be_hidden()
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_replay_demo_keeps_three_must_windows_and_replay_badge(browser):
    events_path = REPO_ROOT / "samples" / "replay-demo" / "live" / "events.jsonl"
    assert events_path.is_file(), "samples/replay-demo snapshot missing"
    raw_events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    verdicts = [ev for ev in raw_events if ev.get("type") == "verdict"]
    verified_expected = sum(
        1 for ev in verdicts if (ev.get("data") or {}).get("result") in ("PASS", "FAIL")
    )
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.meta.update({"status": "completed", "source": "replay", "report_available": True})
        srv.state.set_events(raw_events, hold_open=False)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
            expect(page.locator("#replay-badge")).to_be_visible()
            expect(page.locator("#replay-badge")).to_have_text("回放")
            expect(page.locator(".window")).to_have_count(3)
            assert page.locator(".window").evaluate_all("els => els.map(e => e.dataset.caseId)") == ["N-01", "N-02", "N-03"]
            assert page.locator('.window[data-user-id="U4"]').count() == 0
            expect(page.locator("#replay-slider")).to_be_enabled()
            if page.locator("#btn-replay-toggle").inner_text() == "暂停":
                page.click("#btn-replay-toggle")
            page.eval_on_selector("#replay-slider", "el => { el.value = el.max; el.dispatchEvent(new Event('input', {bubbles: true})); }")
            expect(page.locator(".window")).to_have_count(3)
            assert page.locator(".window").evaluate_all("els => els.map(e => e.dataset.caseId)") == ["N-01", "N-02", "N-03"]
            assert page.locator('.window[data-user-id="U4"]').count() == 0
            expect(page.locator("#stat-verified")).to_have_text(f"已验证 {verified_expected}/3")
            expect(page.locator("#report-link")).to_be_visible()
            assert errors == [], f"page errors: {errors}"


# ------------------------------------------- T-036 B1: frame/pointer timeline


_FRAME_OBSERVER_JS = """() => {
  const win = document.querySelector('.window[data-case-id="A-01"]');
  const img = win.querySelector('.frame-img');
  const fit = win.querySelector('.frame-fit');
  const rip = win.querySelector('.ripples');
  window.__frameEvents = [];
  window.__rippleAdds = [];
  const snap = () => window.__frameEvents.push({
    t: performance.now(),
    src: img.getAttribute('src') || '',
    step: img.getAttribute('data-frame-step') || '',
    hidden: !!fit.hidden,
    main: (win.querySelector('.stage-empty-main') || {}).textContent || '',
    mainHidden: !!(win.querySelector('.stage-empty') || {}).hidden,
  });
  snap();
  const mo = new MutationObserver(snap);
  mo.observe(img, {attributes: true, attributeFilter: ['src', 'data-frame-step']});
  mo.observe(fit, {attributes: true, attributeFilter: ['hidden']});
  const stageEmpty = win.querySelector('.stage-empty');
  if (stageEmpty) mo.observe(stageEmpty, {attributes: true, attributeFilter: ['hidden']});
  new MutationObserver(() => {
    for (const ring of rip.querySelectorAll('.ripple')) {
      if (!ring.dataset.seen) {
        ring.dataset.seen = '1';
        window.__rippleAdds.push({step: ring.dataset.step || '', t: performance.now()});
      }
    }
  }).observe(rip, {childList: true});
  window.__frameSampling = true;
  const sample = () => {
    if (!window.__frameSampling) return;
    snap();
    requestAnimationFrame(sample);
  };
  requestAnimationFrame(sample);
}"""


def _b1_action_event(seq: int, step: int, *, name: str, hit: dict[str, float], moves: list[list[float]]) -> dict[str, Any]:
    return make_event(seq, "action", {
        "step": step,
        "type": "click",
        "ok": True,
        "error": None,
        "description": f"点击「{name}」",
        "target": {"id": "e1", "role": "button", "name": name},
        "hit": hit,
        "focus": None,
        "scroll": None,
        "element_box": {"x": hit["x"] - 40, "y": hit["y"] - 20, "width": 80, "height": 40},
        "moves": moves,
    }, case_id="A-01", ts=iso_at(20 + seq * 0.01), run_id=RUN_ID)


def _open_b1_single_case(browser: Browser, srv: LiveStubServer, page: Page, errors: list[str]) -> None:
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建中文笔记", "priority": "P1", "scope": "must", "goal": "新建一条中文笔记"}],
        "must_total": 1, "explore_total": 0,
    })
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "新建一条中文笔记", "priority": "P1", "title": "创建中文笔记"}, "A-01")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01")
    add("observation", _obs_data(0, "A-01"), "A-01")
    srv.state.run_id = RUN_ID
    srv.state.set_events(events, hold_open=True)
    page.goto(f"{srv.base_url}/live/{RUN_ID}")
    expect(page.locator(".window")).to_have_count(1)
    frame_img = page.locator('.window[data-case-id="A-01"] .frame-img')
    expect(frame_img).to_have_attribute("data-frame-step", "0")
    page.wait_for_function("""() => {
        const img = document.querySelector('.window[data-case-id="A-01"] .frame-img');
        return !!(img && img.complete && img.naturalWidth > 0);
    }""")


@requires_chrome
def test_live_b1_moves_play_on_old_frame_then_preloaded_new_frame_no_blank(browser):
    with live_stub() as srv:
        with open_page(browser, (1440, 900)) as (page, errors):
            _open_b1_single_case(browser, srv, page, errors)
            frame_img = page.locator('.window[data-case-id="A-01"] .frame-img')
            fit = page.locator('.window[data-case-id="A-01"] .frame-fit')
            action = page.locator('.window[data-case-id="A-01"] .win-action')
            step_el = page.locator('.window[data-case-id="A-01"] .win-step')
            ripple = page.locator('.window[data-case-id="A-01"] .ripple')
            page.evaluate(_FRAME_OBSERVER_JS)
            assert page.locator("#snapshot-badge").is_visible()
            assert page.locator("#snapshot-badge").inner_text() == "步骤快照"

            # Real-style action(moves, hit) followed by its same-step observation.
            moves = [[100, 100, 0], [180, 140, 170], [280, 200, 330], [400, 250, 500]]
            srv.state.push(_b1_action_event(101, 1, name="保存", hit={"x": 400, "y": 250}, moves=moves))
            srv.state.push(make_event(102, "observation", _obs_data(1, "A-01"), case_id="A-01", ts=iso_at(25), run_id=RUN_ID))

            # While the pointer moves: old frame, old step, in-flight action wording, no ripple yet.
            expect(action).to_have_text("正在点击「保存」")
            assert frame_img.get_attribute("data-frame-step") == "0"
            assert "step-0000.png" in (frame_img.get_attribute("src") or "")
            assert step_el.inner_text() == "第 0 步"
            expect(ripple).to_have_count(0)
            assert not fit.is_hidden()

            # At arrival: one ripple at the real hit, then the preloaded new frame switches in.
            expect(ripple).to_have_count(1, timeout=3000)
            rbox = _bbox(ripple)
            fit_box = _bbox(fit)
            rx, ry = _mapped(fit_box, (1280, 800), (400, 250))
            _assert_close(rbox["x"] + rbox["width"] / 2, rx, 3.0)
            _assert_close(rbox["y"] + rbox["height"] / 2, ry, 3.0)
            expect(frame_img).to_have_attribute("data-frame-step", "1", timeout=3000)
            assert "step-0001.png" in (frame_img.get_attribute("src") or "")
            expect(action).to_have_text("点击「保存」")
            assert step_el.inner_text() == "第 1 步"

            # A replayed/duplicate action for the same step must not add a second ripple.
            srv.state.push(_b1_action_event(103, 1, name="保存", hit={"x": 400, "y": 250}, moves=moves))
            page.wait_for_timeout(200)
            data = page.evaluate("() => { window.__frameSampling = false; return { events: window.__frameEvents, ripples: window.__rippleAdds }; }")
            events = data["events"]
            ripples = data["ripples"]
            assert [r["step"] for r in ripples] == ["1"], ripples
            ripple_t = ripples[0]["t"]
            assert all(e["src"] for e in events), events
            assert all(not e["hidden"] for e in events), events
            step1 = [e for e in events if e["step"] == "1"]
            assert step1 and step1[0]["t"] >= ripple_t - 5, (step1, ripple_t)
            assert all(e["step"] == "0" for e in events if e["t"] < ripple_t - 5), events
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_b1_newer_step_cancels_inflight_animation_and_stale_overlay(browser):
    with live_stub() as srv:
        with open_page(browser, (1440, 900)) as (page, errors):
            _open_b1_single_case(browser, srv, page, errors)
            frame_img = page.locator('.window[data-case-id="A-01"] .frame-img')
            action = page.locator('.window[data-case-id="A-01"] .win-action')
            cursor = page.locator('.window[data-case-id="A-01"] .cursor')
            page.evaluate(_FRAME_OBSERVER_JS)

            # Slow in-flight move (step 2) plus its queued observation.
            slow_moves = [[100, 100, 0], [180, 140, 300], [280, 200, 600], [400, 250, 900]]
            srv.state.push(_b1_action_event(201, 2, name="保存", hit={"x": 400, "y": 250}, moves=slow_moves))
            srv.state.push(make_event(202, "observation", _obs_data(2, "A-01"), case_id="A-01", ts=iso_at(70), run_id=RUN_ID))
            expect(action).to_have_text("正在点击「保存」")
            assert frame_img.get_attribute("data-frame-step") == "0"
            expect(page.locator('.window[data-case-id="A-01"] .ripple')).to_have_count(0)

            # A newer step arrives before the slow move finishes: cancel old animation/ripple,
            # jump to the newest real landing and newest frame (never show stale step 2 frame).
            fast_moves = [[400, 250, 0], [550, 380, 100], [700, 500, 200]]
            srv.state.push(_b1_action_event(203, 3, name="下一步", hit={"x": 700, "y": 500}, moves=fast_moves))
            srv.state.push(make_event(204, "observation", _obs_data(3, "A-01"), case_id="A-01", ts=iso_at(71), run_id=RUN_ID))
            expect(frame_img).to_have_attribute("data-frame-step", "3", timeout=3000)
            assert "step-0003.png" in (frame_img.get_attribute("src") or "")
            assert page.locator('.window[data-case-id="A-01"] .win-step').inner_text() == "第 3 步"
            expect(action).to_have_text("点击「下一步」")
            fit_box = _bbox(page.locator('.window[data-case-id="A-01"] .frame-fit'))
            cbox = _bbox(cursor)
            ex, ey = _mapped(fit_box, (1280, 800), (700, 500))
            _assert_close(cbox["x"], ex, 2.5)
            _assert_close(cbox["y"], ey, 2.5)

            # Wait past the original slow animation duration: it must not later spawn
            # a stale ripple or overwrite the newest frame.
            page.wait_for_timeout(850)
            assert frame_img.get_attribute("data-frame-step") == "3"
            expect(page.locator('.window[data-case-id="A-01"] .ripple')).to_have_count(0)
            data = page.evaluate("() => { window.__frameSampling = false; return { events: window.__frameEvents, ripples: window.__rippleAdds }; }")
            assert [r["step"] for r in data["ripples"]] == [], data["ripples"]
            assert all(e["step"] != "2" for e in data["events"]), data["events"]
            assert all(e["src"] for e in data["events"]), data["events"]
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_b1_close_open_placeholder_and_preloaded_return_no_blank(browser):
    with live_stub() as srv:
        with open_page(browser, (1440, 900)) as (page, errors):
            _open_b1_single_case(browser, srv, page, errors)
            frame_img = page.locator('.window[data-case-id="A-01"] .frame-img')
            fit = page.locator('.window[data-case-id="A-01"] .frame-fit')
            empty = page.locator('.window[data-case-id="A-01"] .stage-empty')
            page.evaluate(_FRAME_OBSERVER_JS)

            # close_app action + closed observation: explicit placeholder, no blank frame.
            srv.state.push(make_event(301, "action", {
                "step": 1, "type": "close_app", "ok": True, "error": None,
                "description": "关闭应用", "target": None, "hit": None, "focus": None,
                "scroll": None, "element_box": None,
            }, case_id="A-01", ts=iso_at(80), run_id=RUN_ID))
            srv.state.push(make_event(302, "observation", _obs_data(1, "A-01", app_state="closed"), case_id="A-01", ts=iso_at(80.1), run_id=RUN_ID))
            expect(empty).to_be_visible()
            expect(page.locator('.window[data-case-id="A-01"] .stage-empty-main')).to_have_text("应用已关闭")
            assert fit.is_hidden()

            # open_app action + open observation: placeholder stays until new PNG preloaded.
            srv.state.push(make_event(303, "action", {
                "step": 2, "type": "open_app", "ok": True, "error": None,
                "description": "重新打开应用", "target": None, "hit": None, "focus": None,
                "scroll": None, "element_box": None,
            }, case_id="A-01", ts=iso_at(81), run_id=RUN_ID))
            srv.state.push(make_event(304, "observation", _obs_data(2, "A-01"), case_id="A-01", ts=iso_at(81.1), run_id=RUN_ID))
            expect(frame_img).to_have_attribute("data-frame-step", "2", timeout=3000)
            assert "step-0002.png" in (frame_img.get_attribute("src") or "")
            expect(fit).to_be_visible()
            page.wait_for_timeout(150)
            data = page.evaluate("() => { window.__frameSampling = false; return window.__frameEvents; }")
            assert all(e["src"] for e in data), data
            closed_samples = [e for e in data if e["hidden"]]
            assert closed_samples and all(e["main"] == "应用已关闭" for e in closed_samples), closed_samples
            assert errors == [], f"page errors: {errors}"


# ---------------------------------------- T-036 B4: names, roles, verdicts


@requires_chrome
def test_live_b4_short_names_roles_terminal_status_and_verdict_states(browser):
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [
            {"user_id": "U1", "name": "新手", "color_index": 0},
            {"user_id": "U2", "name": "阿迅·急性子", "color_index": 1},
        ],
        "cases": [
            {"case_id": "A-01", "user_id": "U1", "user_name": "新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"},
            {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·急性子", "title": "连续编辑", "priority": "P1", "scope": "must", "goal": "连续编辑笔记"},
        ],
        "must_total": 2, "explore_total": 0,
    })
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, "A-01")
    add("case_started", {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·急性子", "goal": "连续编辑笔记", "priority": "P1", "title": "连续编辑"}, "A-02")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-02")
    add("observation", _obs_data(0, "A-01"), "A-01")
    add("observation", _obs_data(0, "A-02"), "A-02")
    add("action", {"step": 1, "type": "click", "ok": True, "error": None, "description": "点击「新建笔记」", "target": {"id": "e1", "role": "button", "name": "新建笔记"}, "hit": {"x": 640, "y": 400}, "focus": None, "scroll": None, "element_box": {"x": 560, "y": 376, "width": 160, "height": 48}}, "A-01")
    add("observation", _obs_data(1, "A-01"), "A-01")
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(2)
            win1 = page.locator('.window[data-user-id="U1"]')
            win2 = page.locator('.window[data-user-id="U2"]')
            expect(win1.locator(".win-badge")).to_have_text("01")
            expect(win1.locator(".win-name")).to_have_text("小禾 · 新手")
            expect(page.locator('.window[data-user-id="U1"] .cursor-tag')).to_have_text("小禾")
            expect(win2.locator(".win-badge")).to_have_text("02")
            expect(win2.locator(".win-name")).to_have_text("阿迅 · 急性子")
            expect(page.locator("#snapshot-badge")).to_be_visible()
            expect(page.locator("#snapshot-badge")).to_have_text("步骤快照")

            # Operator blocked (raw runner label "受阻") before verdict: neutral pending state,
            # no "受阻", and the top blocked count stays 0 until a BLOCKED verdict exists.
            srv.state.push(make_event(501, "status", {"state": "blocked", "label": "受阻"}, case_id="A-01", ts=iso_at(60), run_id=RUN_ID))
            expect(win1.locator(".win-state")).to_have_text("操作已停，正在核验")
            expect(win1.locator(".win-verdict")).to_be_hidden()
            assert "受阻" not in win1.inner_text()
            expect(page.locator("#stat-blocked")).to_have_text("阻塞 0")
            srv.state.push(make_event(502, "verdict", {"case_id": "A-01", "result": "FAIL", "reason": "保存后重开仍是旧内容", "issue": {"category": "data_loss", "priority": "P0", "title": "保存后重开仍是旧内容"}, "missing": []}, case_id="A-01", ts=iso_at(61), run_id=RUN_ID))
            # T-080 §4.1: the final verdict badge replaces the process state.
            expect(win1.locator(".win-state")).to_be_hidden()
            expect(win1.locator(".win-verdict")).to_contain_text("失败 FAIL")
            expect(win1.locator(".win-verdict")).to_contain_text("✗")
            expect(win1.locator(".win-verdict-link")).to_have_text("看问题")
            assert "受阻" not in win1.inner_text()
            expect(page.locator("#stat-blocked")).to_have_text("阻塞 0")
            expect(page.locator("#stat-issues")).to_have_text("已发现问题 1")

            # done without verdict also reads "操作已停，正在核验"; blocked status keeps
            # the count at 0; a BLOCKED verdict becomes the single primary result.
            srv.state.push(make_event(503, "status", {"state": "done", "label": "已完成"}, case_id="A-02", ts=iso_at(62), run_id=RUN_ID))
            expect(win2.locator(".win-state")).to_have_text("操作已停，正在核验")
            expect(win2.locator(".win-verdict")).to_be_hidden()
            srv.state.push(make_event(504, "status", {"state": "blocked", "label": "受阻"}, case_id="A-02", ts=iso_at(63), run_id=RUN_ID))
            expect(win2.locator(".win-state")).to_have_text("操作已停，正在核验")
            assert "受阻" not in win2.inner_text()
            expect(page.locator("#stat-blocked")).to_have_text("阻塞 0")
            srv.state.push(make_event(505, "verdict", {"case_id": "A-02", "result": "BLOCKED", "reason": "无法确认保存结果", "issue": None, "missing": ["保存证据"]}, case_id="A-02", ts=iso_at(64), run_id=RUN_ID))
            expect(win2.locator(".win-state")).to_be_hidden()
            expect(win2.locator(".win-verdict")).to_contain_text("阻塞 BLOCKED")
            expect(win2.locator(".win-verdict")).to_contain_text("⏸")
            expect(win2.locator(".win-verdict-link")).to_have_text("看缺少的证据")
            assert "受阻" not in win2.inner_text()
            expect(page.locator("#stat-blocked")).to_have_text("阻塞 1")
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_unknown_user_identity_has_no_duplicate_role_and_brand_mapping(browser):
    """N-05: unknown ids without a brand short name use the raw name as the
    short name with an empty role (matching report/identity.py), while
    U1..U5 keep brand short + raw role and explicit "·" splits stay intact."""
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [
            {"user_id": "U1", "name": "新手", "color_index": 0},
            {"user_id": "X9", "name": "外部访客", "color_index": 1},
            {"user_id": "U3", "name": "小岚·回访者", "color_index": 2},
        ],
        "cases": [
            {"case_id": "N-01", "user_id": "U1", "user_name": "新手", "title": "新建", "priority": "P1", "scope": "must", "goal": "新建一条笔记"},
            {"case_id": "N-02", "user_id": "X9", "user_name": "外部访客", "title": "查看", "priority": "P1", "scope": "must", "goal": "查看一条笔记"},
            {"case_id": "N-03", "user_id": "U3", "user_name": "小岚·回访者", "title": "编辑", "priority": "P1", "scope": "must", "goal": "编辑一条笔记"},
        ],
        "must_total": 3, "explore_total": 0,
    })
    add("case_started", {"case_id": "N-01", "user_id": "U1", "user_name": "新手", "goal": "新建一条笔记", "priority": "P1", "title": "新建"}, "N-01")
    add("case_started", {"case_id": "N-02", "user_id": "X9", "user_name": "外部访客", "goal": "查看一条笔记", "priority": "P1", "title": "查看"}, "N-02")
    add("case_started", {"case_id": "N-03", "user_id": "U3", "user_name": "小岚·回访者", "goal": "编辑一条笔记", "priority": "P1", "title": "编辑"}, "N-03")
    for case_id in ("N-01", "N-02", "N-03"):
        add("status", {"state": "thinking", "label": "正在判断下一步"}, case_id)
        add("observation", _obs_data(0, case_id), case_id)
    add("action", {"step": 1, "type": "click", "ok": True, "error": None, "description": "点击「新建笔记」", "target": {"id": "e1", "role": "button", "name": "新建笔记"}, "hit": {"x": 640, "y": 400}, "focus": None, "scroll": None, "element_box": {"x": 560, "y": 376, "width": 160, "height": 48}}, "N-01")
    add("action", {"step": 1, "type": "click", "ok": True, "error": None, "description": "点击「查看」", "target": {"id": "e1", "role": "button", "name": "查看"}, "hit": {"x": 600, "y": 380}, "focus": None, "scroll": None, "element_box": {"x": 520, "y": 356, "width": 160, "height": 48}}, "N-02")
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            win_u1 = page.locator('.window[data-user-id="U1"]')
            win_x9 = page.locator('.window[data-user-id="X9"]')
            win_u3 = page.locator('.window[data-user-id="U3"]')
            expect(win_u1.locator(".win-name")).to_have_text("小禾 · 新手")
            expect(win_x9.locator(".win-name")).to_have_text("外部访客")
            expect(win_u3.locator(".win-name")).to_have_text("小岚 · 回访者")
            assert "外部访客 · 外部访客" not in page.inner_text("body")
            assert "外部访客 · 外部访客" not in win_x9.inner_text()
            expect(win_u1.locator(".cursor-tag")).to_have_text("小禾")
            expect(win_x9.locator(".cursor-tag")).to_have_text("外部访客")
            assert errors == [], f"page errors: {errors}"


# ------------------------------------------- T-036 B1: replay once per step


_REPLAY_RIPPLE_OBSERVER_JS = """(() => {
  window.__replayRipples = [];
  const start = () => {
    if (!document.body) {
      requestAnimationFrame(start);
      return;
    }
    new MutationObserver((mutations) => {
      for (const m of mutations) {
        for (const node of m.addedNodes || []) {
          if (node && node.nodeType === 1 && node.classList && node.classList.contains('ripple')) {
            window.__replayRipples.push(node.dataset.step || '');
          }
        }
      }
    }).observe(document.body, {childList: true, subtree: true});
  };
  start();
})();"""


@requires_chrome
def test_live_b1_replay_with_moves_ripples_once_per_step(browser):
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None, ts: float | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.8 if ts is None else ts), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"}],
        "must_total": 1, "explore_total": 0,
    }, ts=0.0)
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, "A-01", ts=0.1)
    add("observation", _obs_data(0, "A-01"), "A-01", ts=0.2)
    add("action", {"step": 1, "type": "click", "ok": True, "error": None, "description": "点击「保存」", "target": {"id": "e1", "role": "button", "name": "保存"}, "hit": {"x": 300, "y": 200}, "focus": None, "scroll": None, "element_box": {"x": 260, "y": 180, "width": 80, "height": 40}, "moves": [[100, 100, 0], [200, 150, 120], [300, 200, 240]]}, "A-01", ts=0.5)
    add("observation", _obs_data(1, "A-01"), "A-01", ts=0.6)
    add("action", {"step": 2, "type": "click", "ok": True, "error": None, "description": "点击「下一步」", "target": {"id": "e2", "role": "button", "name": "下一步"}, "hit": {"x": 500, "y": 300}, "focus": None, "scroll": None, "element_box": {"x": 460, "y": 280, "width": 80, "height": 40}, "moves": [[300, 200, 0], [400, 250, 120], [500, 300, 240]]}, "A-01", ts=0.9)
    add("observation", _obs_data(2, "A-01"), "A-01", ts=1.0)
    add("verdict", {"case_id": "A-01", "result": "PASS", "reason": "内容一致", "issue": None, "missing": []}, "A-01", ts=1.1)
    add("run_finished", {"status": "completed"}, None, ts=1.2)
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.meta.update({"status": "completed", "source": "replay", "report_available": True})
        srv.state.set_events(events, hold_open=False)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.add_init_script(_REPLAY_RIPPLE_OBSERVER_JS)
            page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
            expect(page.locator("#replay-badge")).to_be_visible()
            expect(page.locator("#snapshot-badge")).to_be_visible()
            expect(page.locator("#snapshot-badge")).to_have_text("步骤快照")
            page.select_option("#replay-speed", "4")
            expect(page.locator("#btn-replay-toggle")).to_have_text("重播", timeout=12000)
            expect(page.locator('.window[data-case-id="A-01"] .frame-img')).to_have_attribute("data-frame-step", "2", timeout=3000)
            page.wait_for_timeout(250)
            steps = page.evaluate("() => window.__replayRipples || []")
            assert sorted(steps) == ["1", "2"], steps
            assert all(s != "" for s in steps)
            assert errors == [], f"page errors: {errors}"


# ------------------------------------------- T-041 F-02 runtime label (live/replay)


def _single_case_events() -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        seq = len(events) + 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"}],
        "must_total": 1, "explore_total": 0,
    })
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, "A-01")
    add("observation", _obs_data(0, "A-01"), "A-01")
    add("verdict", {"case_id": "A-01", "result": "PASS", "reason": "内容一致", "issue": None, "missing": []}, "A-01")
    add("run_finished", {"status": "completed"})
    return events


@contextmanager
def open_page_with_console(browser: Browser, viewport: tuple[int, int] = (1440, 900)) -> Iterator[tuple[Page, list[str], list[str]]]:
    context = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]}, locale="zh-CN")
    page = context.new_page()
    errors: list[str] = []
    console_errors: list[str] = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    try:
        yield page, errors, console_errors
    finally:
        try:
            context.close()
        except Exception:
            pass


def _rects_overlap(a: dict[str, float], b: dict[str, float]) -> bool:
    return not (
        a["x"] + a["width"] <= b["x"] + 1
        or b["x"] + b["width"] <= a["x"] + 1
        or a["y"] + a["height"] <= b["y"] + 1
        or b["y"] + b["height"] <= a["y"] + 1
    )


def _assert_runtime_label_visible(page: Page, viewport: tuple[int, int]) -> None:
    vw, vh = viewport
    label = page.locator("#runtime-label")
    expect(label).to_be_visible()
    box = _bbox(label)
    assert box["width"] > 0 and box["height"] > 0, box
    assert box["x"] >= -1, f"runtime label clipped left: {box}"
    assert box["x"] + box["width"] <= vw + 1, f"runtime label overflows {vw}px: {box}"
    assert box["y"] >= -1, f"runtime label above viewport: {box}"
    assert box["y"] + box["height"] <= vh + 1, f"runtime label below viewport {vh}px: {box}"
    metrics = page.evaluate("() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth})")
    assert metrics["sw"] <= metrics["iw"] + 1, f"horizontal overflow: {metrics}"
    for sel in ("#product-label", "#stream-chip", "#snapshot-badge", "#replay-badge", "#elapsed", "#btn-plan", "#run-id"):
        other = page.locator(sel)
        if other.count() and other.is_visible():
            ob = other.bounding_box()
            if ob:
                assert not _rects_overlap(box, ob), f"runtime label overlaps {sel}: {box} vs {ob}"
    on_top = page.evaluate("""() => {
      const node = document.querySelector('#runtime-label');
      if (!node) return false;
      const r = node.getBoundingClientRect();
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return !!(hit && (hit === node || node.contains(hit)));
    }""")
    assert on_top, "runtime label is occluded or off-screen"


def test_live_runtime_label_static_contract_unit():
    html = (LIVE_DIR / "live.html").read_text(encoding="utf-8")
    js = (LIVE_DIR / "live.js").read_text(encoding="utf-8")
    css = (LIVE_DIR / "live.css").read_text(encoding="utf-8")
    assert 'id="runtime-label"' in html
    assert 'data-runtime=' in html
    assert "模型模式未记录" in html
    for token in ("本地隔离 Chrome", "隔离云浏览器", "DeepSeek + Jev", "DeepSeek", "模型模式未记录", "实际模式："):
        assert token in js, f"live.js missing runtime wording: {token}"
    assert "runtime-label" in css and ".runtime-label" in css
    assert "overflow-wrap: anywhere" in css
    fn = js[js.index("function deriveRuntimeDisplay"):js.index("function renderRuntimeLabel")]
    assert "meta" in fn and ".runtime" in fn
    assert "plan" not in fn.lower()
    assert "api_key" not in js.lower() and "Authorization" not in js


@requires_chrome
@pytest.mark.parametrize(
    ("executor", "model_mode", "expected", "expected_key"),
    [
        ("local-chrome", "deepseek", "本地隔离 Chrome · DeepSeek", "local-chrome-deepseek"),
        ("local-chrome", "deepseek+jev", "本地隔离 Chrome · DeepSeek + Jev", "local-chrome-deepseek-jev"),
        ("local-chrome", None, "本地隔离 Chrome · 模型模式未记录", "local-chrome-unrecorded"),
        ("cloud", "deepseek", "隔离云浏览器 · DeepSeek", "cloud-browser-deepseek"),
        ("local-chrome", "custom-model-v2", "本地隔离 Chrome · custom-model-v2", "local-chrome-other"),
        ("local-chrome", "sk-live-secret-1234567890", "本地隔离 Chrome · 模型模式未记录", "local-chrome-unrecorded"),
    ],
)
def test_live_runtime_label_reflects_actual_runtime_live(browser, executor, model_mode, expected, expected_key):
    events = _single_case_events()
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        runtime: dict[str, Any] = {"executor": executor}
        if model_mode is not None:
            runtime["model_mode"] = model_mode
        # plan preview model mention is a decoy: only runtime.model_mode is authoritative
        srv.state.meta.update({"runtime": runtime, "plan": {"model_mode": "deepseek+jev"}})
        srv.state.set_events(events, hold_open=True)
        for viewport in ((1440, 900), (390, 844)):
            with open_page_with_console(browser, viewport) as (page, errors, console_errors):
                page.goto(f"{srv.base_url}/live/{RUN_ID}")
                label = page.locator("#runtime-label")
                expect(label).to_contain_text(expected)
                expect(label).to_have_attribute("data-runtime", expected_key)
                if "模型模式未记录" in expected:
                    expect(label).not_to_contain_text("DeepSeek")
                    expect(label).not_to_contain_text("Jev")
                if "sk-" in (model_mode or ""):
                    assert "sk-live-secret" not in page.content()
                _assert_runtime_label_visible(page, viewport)
                assert errors == [], f"page errors: {errors}"
                assert console_errors == [], f"console errors: {console_errors}"


@requires_chrome
def test_live_runtime_label_replay_mode_shows_actual_runtime(browser):
    events = _single_case_events()
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.meta.update({
            "status": "completed",
            "source": "replay",
            "report_available": True,
            "runtime": {"executor": "local-chrome", "model_mode": "deepseek+jev"},
        })
        srv.state.set_events(events, hold_open=False)
        for viewport in ((1440, 900), (390, 844)):
            with open_page_with_console(browser, viewport) as (page, errors, console_errors):
                page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
                expect(page.locator("#replay-badge")).to_be_visible()
                label = page.locator("#runtime-label")
                expect(label).to_contain_text("本地隔离 Chrome · DeepSeek + Jev")
                expect(label).to_have_attribute("data-runtime", "local-chrome-deepseek-jev")
                _assert_runtime_label_visible(page, viewport)
                assert errors == [], f"page errors: {errors}"
                assert console_errors == [], f"console errors: {console_errors}"


@requires_chrome
def test_live_runtime_label_old_replay_demo_shows_unrecorded_not_plan(browser):
    events_path = REPO_ROOT / "samples" / "replay-demo" / "live" / "events.jsonl"
    assert events_path.is_file(), "samples/replay-demo snapshot missing"
    raw_events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.meta.pop("runtime", None)
        srv.state.meta.update({
            "status": "completed",
            "source": "replay",
            "report_available": True,
            # decoy: plan/preview mentions must never be inferred as actual runtime
            "plan": {"model_mode": "deepseek+jev"},
        })
        srv.state.set_events(raw_events, hold_open=False)
        for viewport in ((1440, 900), (390, 844)):
            with open_page_with_console(browser, viewport) as (page, errors, console_errors):
                page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
                expect(page.locator("#replay-badge")).to_be_visible()
                expect(page.locator(".window")).to_have_count(3)
                label = page.locator("#runtime-label")
                expect(label).to_have_text("实际模式：本地隔离 Chrome · 模型模式未记录")
                expect(label).to_have_attribute("data-runtime", "local-chrome-unrecorded")
                expect(label).not_to_contain_text("DeepSeek")
                expect(label).not_to_contain_text("Jev")
                _assert_runtime_label_visible(page, viewport)
                assert errors == [], f"page errors: {errors}"
                assert console_errors == [], f"console errors: {console_errors}"


# ----------------------------------------------------------- replay requests order


def test_live_stub_sse_helper_unit():
    """Pure unit check that make_event/iso_at produce contract-shaped events."""
    ev = make_event(5, "action", {"step": 1}, case_id="A-01", run_id=RUN_ID)
    assert ev["schema_version"] == 1 and ev["seq"] == 5 and ev["type"] == "action"
    assert ev["case_id"] == "A-01" and ev["run_id"] == RUN_ID
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", ev["ts"])
    # T-086 (B-01): ts_ms is filled from ts and can be set explicitly or omitted
    assert ev["ts_ms"] == _epoch_ms(ev["ts"])
    ev_ms = make_event(6, "action", {"step": 2}, case_id="A-01", ts=iso_at(2), ts_ms=1797943200123, run_id=RUN_ID)
    assert ev_ms["ts"] == iso_at(2) and ev_ms["ts_ms"] == 1797943200123
    legacy = make_event(7, "status", {}, case_id="A-01", ts=iso_at(2), include_ts_ms=False, run_id=RUN_ID)
    assert "ts_ms" not in legacy and legacy["ts"] == iso_at(2)
    bad = make_event(8, "status", {}, case_id="A-01", ts="not-a-time", run_id=RUN_ID)
    assert "ts_ms" not in bad


# ------------------------------------- T-049 R1: one ripple per hit across renders

_RIPPLE_ANIM_OBSERVER_JS = """() => {
  const win = document.querySelector('.window[data-case-id="A-01"]');
  const layer = win.querySelector('.ripples');
  window.__rippleAnimStarts = [];
  window.__rippleNodesAdded = [];
  document.addEventListener('animationstart', (e) => {
    const t = e.target;
    if (t && t.classList && t.classList.contains('ripple')) {
      window.__rippleAnimStarts.push({step: t.dataset.step || '', name: e.animationName, t: performance.now()});
    }
  }, true);
  new MutationObserver((mutations) => {
    for (const m of mutations) {
      for (const node of m.addedNodes || []) {
        if (node && node.nodeType === 1 && node.classList && node.classList.contains('ripple')) {
          window.__rippleNodesAdded.push({step: node.dataset.step || '', t: performance.now()});
        }
      }
    }
  }).observe(layer, {childList: true});
}"""


@requires_chrome
def test_live_r1_ripple_animates_once_across_frames_rerenders_and_other_updates(browser):
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [
            {"user_id": "U1", "name": "小禾·新手", "color_index": 0},
            {"user_id": "U2", "name": "阿迅·高频用户", "color_index": 1},
        ],
        "cases": [
            {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建笔记"},
            {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·高频用户", "title": "编辑笔记", "priority": "P1", "scope": "must", "goal": "编辑笔记"},
        ],
        "must_total": 2, "explore_total": 0,
    })
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建笔记", "priority": "P1", "title": "创建笔记"}, "A-01")
    add("case_started", {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·高频用户", "goal": "编辑笔记", "priority": "P1", "title": "编辑笔记"}, "A-02")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-02")
    add("observation", _obs_data(0, "A-01"), "A-01")
    add("observation", _obs_data(0, "A-02"), "A-02")
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(2)
            page.wait_for_function("""() => {
                const img = document.querySelector('.window[data-case-id="A-01"] .frame-img');
                return !!(img && img.complete && img.naturalWidth > 0);
            }""")
            page.evaluate(_RIPPLE_ANIM_OBSERVER_JS)

            moves = [[100, 100, 0], [200, 150, 150], [320, 220, 300]]
            srv.state.push(make_event(101, "action", {
                "step": 1, "type": "click", "ok": True, "error": None,
                "description": "点击「保存」",
                "target": {"id": "e1", "role": "button", "name": "保存"},
                "hit": {"x": 320, "y": 220}, "focus": None, "scroll": None,
                "element_box": {"x": 280, "y": 200, "width": 80, "height": 40},
                "moves": moves,
            }, case_id="A-01", ts=iso_at(30), run_id=RUN_ID))
            srv.state.push(make_event(102, "observation", _obs_data(1, "A-01"), case_id="A-01", ts=iso_at(30.1), run_id=RUN_ID))
            expect(page.locator('.window[data-case-id="A-01"] .ripple')).to_have_count(1, timeout=3000)

            # While the ripple node is alive: focus/zoom/overview rerenders, another
            # case's events, a same-step observation preload switch and a duplicate
            # action must never restart the CSS animation (T-030R R1).
            page.evaluate("""() => {
                const win = document.querySelector('.window[data-case-id="A-01"]');
                win.querySelector('.win-focus').click();
                const zoom = win.querySelector('.win-zoom');
                if (zoom && !zoom.hidden) zoom.click();
                document.querySelector('#btn-overview').click();
            }""")
            srv.state.push(make_event(103, "status", {"state": "thinking", "label": "正在判断下一步"}, case_id="A-02", ts=iso_at(30.2), run_id=RUN_ID))
            srv.state.push(make_event(104, "observation", _obs_data(1, "A-02"), case_id="A-02", ts=iso_at(30.3), run_id=RUN_ID))
            srv.state.push(make_event(105, "observation", _obs_data(1, "A-01"), case_id="A-01", ts=iso_at(30.4), run_id=RUN_ID))
            srv.state.push(make_event(106, "action", {
                "step": 1, "type": "click", "ok": True, "error": None,
                "description": "点击「保存」",
                "target": {"id": "e1", "role": "button", "name": "保存"},
                "hit": {"x": 320, "y": 220}, "focus": None, "scroll": None,
                "element_box": {"x": 280, "y": 200, "width": 80, "height": 40},
                "moves": moves,
            }, case_id="A-01", ts=iso_at(30.5), run_id=RUN_ID))
            page.wait_for_timeout(250)
            data = page.evaluate("() => ({anim: window.__rippleAnimStarts, nodes: window.__rippleNodesAdded})")
            step1_nodes = [n for n in data["nodes"] if n["step"] == "1"]
            step1_anim = [a for a in data["anim"] if a["step"] == "1"]
            assert len(step1_nodes) == 1, data["nodes"]
            assert len(step1_anim) == 1, data["anim"]
            assert all(a["name"] == "lj-ripple" for a in step1_anim)
            expect(page.locator('.window[data-case-id="A-01"] .ripple')).to_have_count(0, timeout=3000)
            assert errors == [], f"page errors: {errors}"


# --------------------------------------------- T-049 R2: activity frames

def _epoch_ms(iso: str) -> int:
    from datetime import datetime, timezone
    return int(datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() * 1000)


def _frame_data(case_id: str, index: int | str, ts_ms: int, *, step: int | None = None) -> dict[str, Any]:
    name = f"f-{index:06d}.jpg" if isinstance(index, int) else index
    data: dict[str, Any] = {"path": f"live/frames/{case_id}/{name}", "ts_ms": ts_ms}
    if step is not None:
        data["step"] = step
    return data


_VIEW_OBSERVER_JS = """() => {
  const win = document.querySelector('.window[data-case-id="A-01"]');
  const img = win.querySelector('.frame-img');
  const fit = win.querySelector('.frame-fit');
  window.__viewLog = [];
  const snap = () => window.__viewLog.push({
    src: img.getAttribute('src') || '',
    hidden: !!fit.hidden,
    imgFrameTs: img.dataset.frameTs || '',
    imgInterval: img.dataset.frameIntervalMs || '',
    imgLatency: img.dataset.frameDisplayLatencyMs || '',
    winFrameTs: win.dataset.frameTs || '',
    winLatency: win.dataset.frameDisplayLatencyMs || '',
    winCount: win.dataset.frameCount || '',
  });
  snap();
  new MutationObserver(snap).observe(img, {attributes: true, attributeFilter: ['src', 'data-frame-step', 'data-frame-ts']});
  new MutationObserver(snap).observe(fit, {attributes: true, attributeFilter: ['hidden']});
}"""


@requires_chrome
def test_live_r2_frame_events_badge_preload_timing_order_and_trace(browser):
    base_ms = _epoch_ms(iso_at(0))
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"}],
        "must_total": 1, "explore_total": 0,
    })
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, "A-01")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01")
    add("observation", _obs_data(0, "A-01"), "A-01")
    events[0]["ts"] = iso_at(0)  # run start = base_ms; frame offsets are readable
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            expect(page.locator("#snapshot-badge")).to_have_text("步骤快照")
            page.wait_for_function("""() => {
                const img = document.querySelector('.window[data-case-id="A-01"] .frame-img');
                return !!(img && img.complete && img.naturalWidth > 0);
            }""")
            page.evaluate(_VIEW_OBSERVER_JS)

            # First real activity frame -> badge switches to 活动画面.
            srv.state.push(make_event(120, "frame", _frame_data("A-01", 1, base_ms + 1000, step=0), case_id="A-01", ts=iso_at(10), run_id=RUN_ID))
            img = page.locator('.window[data-case-id="A-01"] .frame-img')
            win = page.locator('.window[data-case-id="A-01"]')
            expect(img).to_have_attribute("src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000001\.jpg"))
            expect(page.locator("#snapshot-badge")).to_have_text("活动画面")
            expect(img).to_have_attribute("data-frame-ts", str(base_ms + 1000))
            expect(img).to_have_attribute("data-frame-interval-ms", "0")
            expect(win).to_have_attribute("data-frame-ts", str(base_ms + 1000))
            expect(win).to_have_attribute("data-frame-interval-ms", "0")
            latency1 = int(img.get_attribute("data-frame-display-latency-ms") or "-1")
            assert latency1 >= 0
            assert int(win.get_attribute("data-frame-display-latency-ms") or "-1") >= 0
            page.wait_for_function("""() => {
                const i = document.querySelector('.window[data-case-id="A-01"] .frame-img');
                return !!(i && i.complete && i.naturalWidth > 0);
            }""")

            # Second frame: interval from the previous displayed frame, preloaded swap.
            srv.state.push(make_event(121, "frame", _frame_data("A-01", 2, base_ms + 1400, step=0), case_id="A-01", ts=iso_at(10.4), run_id=RUN_ID))
            expect(img).to_have_attribute("src", re.compile(r"live/frames/A-01/f-000002\.jpg"))
            expect(img).to_have_attribute("data-frame-ts", str(base_ms + 1400))
            expect(img).to_have_attribute("data-frame-interval-ms", "400")
            expect(win).to_have_attribute("data-frame-ts", str(base_ms + 1400))
            expect(win).to_have_attribute("data-frame-interval-ms", "400")
            assert int(img.get_attribute("data-frame-display-latency-ms") or "-1") >= 0

            # Out-of-order stale frame (older capture ts) is ignored, never rolls back.
            srv.state.push(make_event(122, "frame", _frame_data("A-01", "stale-000099.jpg", base_ms + 1100, step=0), case_id="A-01", ts=iso_at(10.5), run_id=RUN_ID))
            page.wait_for_timeout(250)
            assert img.get_attribute("src") == f"/runs/{RUN_ID}/live/frames/A-01/f-000002.jpg"
            expect(win).to_have_attribute("data-frame-ts", str(base_ms + 1400))
            expect(win).to_have_attribute("data-frame-count", "2")

            # Trace drawer records activity frame timing evidence.
            page.click("#btn-trace")
            drawer = page.locator("#trace-drawer")
            expect(drawer).to_be_visible()
            trace_text = drawer.inner_text()
            assert "活动帧 #1 · 采集 +1.00s · 间隔 0ms" in trace_text, trace_text
            assert "活动帧 #2 · 采集 +1.40s · 间隔 400ms" in trace_text, trace_text
            assert "stale-000099" not in trace_text
            links = drawer.locator('.trace-link')
            hrefs = links.evaluate_all("els => els.map(e => e.getAttribute('href'))")
            assert any(h and h.endswith("/live/frames/A-01/f-000002.jpg") for h in hrefs), hrefs
            page.click("#btn-trace-close")

            # T-066 (B-01): the newer observation folds its step metadata in,
            # then replaces the activity frame with the authoritative snapshot
            # after the dwell; a newer activity frame then takes over again.
            srv.state.push(make_event(130, "observation", _obs_data(1, "A-01"), case_id="A-01", ts=iso_at(11), run_id=RUN_ID))
            expect(img).to_have_attribute("data-frame-step", "1")
            expect(win).to_have_attribute("data-frame-ts", str(base_ms + 1400))  # last frame stats kept on window
            expect(img).to_have_attribute("src", re.compile(r"/runs/.*/evidence/A-01/step-0001\.png"), timeout=3000)
            expect(img).to_have_attribute("data-frame-step", "1")
            expect(win).to_have_attribute("data-frame-ts", str(base_ms + 1400))
            page.wait_for_timeout(150)
            assert "step-0001.png" in (img.get_attribute("src") or "")
            srv.state.push(make_event(131, "frame", _frame_data("A-01", 3, base_ms + 2000, step=1), case_id="A-01", ts=iso_at(11.5), run_id=RUN_ID))
            expect(img).to_have_attribute("src", re.compile(r"live/frames/A-01/f-000003\.jpg"))
            expect(img).to_have_attribute("data-frame-ts", str(base_ms + 2000))
            expect(img).to_have_attribute("data-frame-interval-ms", "600")
            expect(win).to_have_attribute("data-frame-count", "3")

            log = page.evaluate("() => window.__viewLog")
            assert log and all(entry["src"] for entry in log), log
            assert all(not entry["hidden"] for entry in log), log
            srcs = [entry["src"] for entry in log]
            assert not any("stale-000099" in s for s in srcs), srcs
            f1 = next(i for i, s in enumerate(srcs) if "f-000001.jpg" in s)
            f2 = next(i for i, s in enumerate(srcs) if "f-000002.jpg" in s)
            s1 = next(i for i, s in enumerate(srcs) if "step-0001.png" in s)
            f3 = next(i for i, s in enumerate(srcs) if "f-000003.jpg" in s)
            assert f1 < f2 < s1 < f3, srcs
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_r2_replay_advances_frames_and_seek_shows_latest_no_fabrication(browser):
    base_ms = _epoch_ms(iso_at(0))
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None, ts: float | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.1 if ts is None else ts), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"}],
        "must_total": 1, "explore_total": 0,
    }, ts=0.0)
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, "A-01", ts=0.1)
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01", ts=0.2)
    add("observation", _obs_data(0, "A-01"), "A-01", ts=0.3)
    add("frame", _frame_data("A-01", 1, base_ms + 400, step=0), "A-01", ts=0.4)
    add("frame", _frame_data("A-01", 2, base_ms + 900, step=0), "A-01", ts=0.5)
    add("frame", _frame_data("A-01", "stale-000009.jpg", base_ms + 300, step=0), "A-01", ts=0.55)
    add("observation", _obs_data(1, "A-01"), "A-01", ts=0.6)
    add("frame", _frame_data("A-01", 3, base_ms + 1500, step=1), "A-01", ts=0.7)
    add("verdict", {"case_id": "A-01", "result": "PASS", "reason": "内容一致", "issue": None, "missing": []}, "A-01", ts=0.8)
    add("run_finished", {"status": "completed"}, None, ts=0.9)
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.meta.update({"status": "completed", "source": "replay", "report_available": True})
        srv.state.set_events(events, hold_open=False)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
            expect(page.locator("#replay-badge")).to_be_visible()
            expect(page.locator(".window")).to_have_count(1)
            expect(page.locator("#replay-slider")).to_be_enabled()
            if page.locator("#btn-replay-toggle").inner_text() == "暂停":
                page.click("#btn-replay-toggle")
            expect(page.locator("#snapshot-badge")).to_have_text("活动画面")
            img = page.locator('.window[data-case-id="A-01"] .frame-img')
            win = page.locator('.window[data-case-id="A-01"]')

            def seek(index: int) -> None:
                page.eval_on_selector(
                    "#replay-slider",
                    "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', {bubbles: true})); }",
                    index,
                )

            # index 3 = step-0 observation: before any frame, shows the step snapshot only.
            seek(3)
            expect(img).to_have_attribute("src", re.compile(r"evidence/A-01/step-0000\.png"))
            seek(4)  # f-000001
            expect(img).to_have_attribute("src", re.compile(r"live/frames/A-01/f-000001\.jpg"))
            expect(win).to_have_attribute("data-frame-ts", str(base_ms + 400))
            expect(img).to_have_attribute("data-frame-interval-ms", "0")
            seek(5)  # f-000002
            expect(img).to_have_attribute("src", re.compile(r"live/frames/A-01/f-000002\.jpg"))
            expect(win).to_have_attribute("data-frame-ts", str(base_ms + 900))
            expect(img).to_have_attribute("data-frame-interval-ms", "500")
            seek(6)  # out-of-order stale frame (older ts_ms): ignored
            expect(img).to_have_attribute("src", re.compile(r"live/frames/A-01/f-000002\.jpg"))
            expect(win).to_have_attribute("data-frame-ts", str(base_ms + 900))
            expect(win).to_have_attribute("data-frame-count", "2")
            seek(7)  # T-066: static seek shows the authoritative observation snapshot
            expect(img).to_have_attribute("src", re.compile(r"evidence/A-01/step-0001\.png"))
            expect(img).to_have_attribute("data-frame-step", "1")
            expect(win).to_have_attribute("data-frame-ts", str(base_ms + 900))
            expect(win).to_have_attribute("data-frame-count", "2")
            seek(8)  # f-000003
            expect(img).to_have_attribute("src", re.compile(r"live/frames/A-01/f-000003\.jpg"))
            expect(win).to_have_attribute("data-frame-ts", str(base_ms + 1500))
            expect(img).to_have_attribute("data-frame-interval-ms", "600")
            seek(len(events) - 1)
            expect(img).to_have_attribute("src", re.compile(r"live/frames/A-01/f-000003\.jpg"))
            expect(win).to_have_attribute("data-frame-count", "3")
            # No fabricated intermediate frames: only the three real frame files were loaded.
            jpg_requests = [p for _m, p in srv.state.requests if p.endswith(".jpg")]
            assert jpg_requests, srv.state.requests
            assert all("stale-000009" not in p for p in jpg_requests), jpg_requests
            assert all(re.search(r"f-00000[123]\.jpg$", p) for p in jpg_requests), jpg_requests
            assert errors == [], f"page errors: {errors}"


# ------------------------------------------- T-030R R6: full short names in rail

@requires_chrome
def test_live_r6_focus_and_zoom_rail_keeps_full_short_name_and_role_below(browser):
    events = _events_three_users()
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            page.click('.window[data-user-id="U1"] .win-focus')
            expect(page.locator("#live-grid")).to_have_class(re.compile("is-focused"))

            def check_rail() -> None:
                for uid, short, role in (("U2", "阿迅", "急性子"), ("U3", "小岚", "回访者")):
                    win = page.locator(f'.window[data-user-id="{uid}"]')
                    short_el = win.locator(".win-name-short")
                    role_el = win.locator(".win-name-role")
                    expect(short_el).to_have_text(short)
                    expect(role_el).to_have_text(role)
                    expect(win.locator(".win-badge")).to_have_text("02" if uid == "U2" else "03")
                    sbox = _bbox(short_el)
                    rbox = _bbox(role_el)
                    wbox = _bbox(win)
                    assert sbox["x"] >= wbox["x"] - 1 and sbox["x"] + sbox["width"] <= wbox["x"] + wbox["width"] + 1, (sbox, wbox)
                    assert rbox["y"] >= sbox["y"] + sbox["height"] - 1, (sbox, rbox)
                    assert short_el.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                    head_text = win.locator(".win-head").inner_text()
                    assert "…" not in head_text, head_text
                    assert short in head_text and role in head_text

            check_rail()
            # Zoomed focused window still leaves the rail headers intact.
            page.click('.window[data-user-id="U1"] .win-zoom')
            expect(page.locator('.window[data-user-id="U1"] .stage')).to_have_class(re.compile("zoomed"))
            check_rail()
            assert errors == [], f"page errors: {errors}"


# -------------------------------------- T-030R R7: stopped/done wording + missing

@requires_chrome
def test_live_r7_done_action_wording_and_blocked_missing_verification(browser):
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [
            {"user_id": "U1", "name": "小禾·新手", "color_index": 0},
            {"user_id": "U2", "name": "阿迅·高频用户", "color_index": 1},
        ],
        "cases": [
            {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建并保存", "priority": "P1", "scope": "must", "goal": "创建并保存"},
            {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·高频用户", "title": "连续修改", "priority": "P1", "scope": "must", "goal": "连续修改"},
        ],
        "must_total": 2, "explore_total": 0,
    })
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建并保存", "priority": "P1", "title": "创建并保存"}, "A-01")
    add("case_started", {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·高频用户", "goal": "连续修改", "priority": "P1", "title": "连续修改"}, "A-02")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-02")
    add("observation", _obs_data(0, "A-01"), "A-01")
    add("observation", _obs_data(0, "A-02"), "A-02")
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            win1 = page.locator('.window[data-case-id="A-01"]')
            win2 = page.locator('.window[data-case-id="A-02"]')
            expect(page.locator(".window")).to_have_count(2)

            # S-01-like trail: operator "done" ("完成") then a BLOCKED verdict with missing checks.
            srv.state.push(make_event(401, "action", {
                "step": 5, "type": "done", "ok": True, "error": None, "description": "完成",
                "target": None, "hit": None, "focus": None, "scroll": None, "element_box": None,
            }, case_id="A-01", ts=iso_at(30), run_id=RUN_ID))
            srv.state.push(make_event(402, "status", {"state": "done", "label": "已完成"}, case_id="A-01", ts=iso_at(30.1), run_id=RUN_ID))
            expect(win1.locator(".win-action")).to_have_text("操作结束")
            srv.state.push(make_event(403, "observation", _obs_data(5, "A-01"), case_id="A-01", ts=iso_at(30.15), run_id=RUN_ID))
            expect(win1.locator(".win-step")).to_have_text("第 5 步")
            srv.state.push(make_event(404, "verdict", {
                "case_id": "A-01", "result": "BLOCKED", "reason": "操作者保存后直接结束会话，无法验证重进后正文",
                "issue": None, "missing": ["重新打开后的内容"],
            }, case_id="A-01", ts=iso_at(30.2), run_id=RUN_ID))
            expect(win1.locator(".win-action")).to_contain_text("操作结束")
            expect(win1.locator(".win-action")).to_contain_text("未验证：重新打开后的内容")
            expect(win1.locator(".win-verdict")).to_contain_text("阻塞 BLOCKED")
            assert "完成" not in win1.locator(".win-action").inner_text()
            assert "第 5 步\n操作结束" in win1.inner_text()

            # S-02-like stop while pending: action wording + stop reason, no fabricated missing.
            srv.state.push(make_event(405, "action", {
                "step": 3, "type": "click", "ok": True, "error": None, "description": "点击「保存」",
                "target": {"id": "e1", "role": "button", "name": "保存"},
                "hit": {"x": 200, "y": 200}, "focus": None, "scroll": None,
                "element_box": {"x": 160, "y": 180, "width": 80, "height": 40},
            }, case_id="A-02", ts=iso_at(31), run_id=RUN_ID))
            srv.state.push(make_event(406, "status", {"state": "stopped", "label": "已停止"}, case_id="A-02", ts=iso_at(31.1), run_id=RUN_ID))
            expect(win2.locator(".win-action")).to_contain_text("点击「保存」")
            expect(win2.locator(".win-action")).to_contain_text("已停止")
            expect(win2.locator(".win-state")).to_have_text("操作已停，正在核验")
            srv.state.push(make_event(407, "verdict", {
                "case_id": "A-02", "result": "BLOCKED", "reason": "无法确认保存结果", "issue": None, "missing": [],
            }, case_id="A-02", ts=iso_at(31.2), run_id=RUN_ID))
            expect(win2.locator(".win-action")).to_contain_text("点击「保存」")
            expect(win2.locator(".win-action")).to_contain_text("阻塞原因：无法确认保存结果")
            assert "未验证：" not in win2.locator(".win-action").inner_text()
            assert errors == [], f"page errors: {errors}"


# ------------------------------------ T-048/T-032R2 N-17: brand lookup own props

@requires_chrome
def test_live_n17_brand_short_name_lookup_ignores_prototype_properties(browser):
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    users = [
        {"user_id": "constructor", "name": "访客甲", "color_index": 0},
        {"user_id": "toString", "name": "访客乙", "color_index": 1},
        {"user_id": "hasOwnProperty", "name": "访客丙", "color_index": 2},
        {"user_id": "__proto__", "name": "访客丁", "color_index": 3},
        {"user_id": "CONSTRUCTOR", "color_index": 4},
    ]
    cases = []
    for i, u in enumerate(users, start=1):
        cases.append({
            "case_id": f"A-0{i}", "user_id": u["user_id"], "user_name": u.get("name", ""),
            "title": f"任务 {i}", "priority": "P1", "scope": "must", "goal": f"目标 {i}",
        })
    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": users, "cases": cases, "must_total": 5, "explore_total": 0,
    })
    for i, u in enumerate(users, start=1):
        case_id = f"A-0{i}"
        add("case_started", {
            "case_id": case_id, "user_id": u["user_id"], "user_name": u.get("name", ""),
            "goal": f"目标 {i}", "priority": "P1", "title": f"任务 {i}",
        }, case_id)
        add("status", {"state": "thinking", "label": "正在判断下一步"}, case_id)
        add("observation", _obs_data(0, case_id), case_id)
    for i, u in enumerate(users, start=1):
        add("action", {
            "step": 1, "type": "click", "ok": True, "error": None, "description": "点击「查看」",
            "target": {"id": "e1", "role": "button", "name": "查看"},
            "hit": {"x": 400 + i * 20, "y": 300}, "focus": None, "scroll": None,
            "element_box": {"x": 380, "y": 280, "width": 80, "height": 40},
        }, f"A-0{i}")
    expected = [
        ("A-01", "constructor", "访客甲"),
        ("A-02", "toString", "访客乙"),
        ("A-03", "hasOwnProperty", "访客丙"),
        ("A-04", "__proto__", "访客丁"),
        ("A-05", "CONSTRUCTOR", "CONSTRUCTOR"),
    ]
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(5)
            for case_id, uid, name in expected:
                win = page.locator(f'.window[data-case-id="{case_id}"]')
                expect(win).to_have_attribute("data-user-id", uid)
                expect(win.locator(".win-name")).to_have_text(name)
                expect(win.locator(".win-name-short")).to_have_text(name)
                expect(win.locator(".win-name-role")).to_have_text("")
                expect(win.locator(".cursor-tag")).to_have_text(name)
            body_text = page.inner_text("body")
            for leaked in ("function", "[object", "native code", "prototype"):
                assert leaked not in body_text, f"prototype lookup leaked {leaked!r}"
            assert errors == [], f"page errors: {errors}"


# ------------------------- T-030R2 R9: hold result frames until hit/ripple

@requires_chrome
def test_live_r9_moves_hold_result_frames_until_hit_then_latest_frame_no_blank(browser):
    with live_stub() as srv:
        with open_page(browser, (1440, 900)) as (page, errors):
            _open_b1_single_case(browser, srv, page, errors)
            base_ms = _epoch_ms(iso_at(0))
            frame_img = page.locator('.window[data-case-id="A-01"] .frame-img')
            fit = page.locator('.window[data-case-id="A-01"] .frame-fit')
            action = page.locator('.window[data-case-id="A-01"] .win-action')
            step_el = page.locator('.window[data-case-id="A-01"] .win-step')
            ripple = page.locator('.window[data-case-id="A-01"] .ripple')
            page.evaluate(_FRAME_OBSERVER_JS)

            moves = [[100, 100, 0], [180, 140, 200], [280, 200, 500], [400, 250, 900]]
            srv.state.push(_b1_action_event(101, 1, name="保存", hit={"x": 400, "y": 250}, moves=moves))
            expect(action).to_have_text("正在点击「保存」")

            # T-058 order: action(moves) first, then frames captured during the
            # action. Both result frames arrive while the pointer is moving.
            srv.state.push(make_event(102, "frame", _frame_data("A-01", 1, base_ms + 1000, step=1),
                                      case_id="A-01", ts=iso_at(25.1), run_id=RUN_ID))
            srv.state.push(make_event(103, "frame", _frame_data("A-01", 2, base_ms + 1200, step=1),
                                      case_id="A-01", ts=iso_at(25.2), run_id=RUN_ID))
            page.wait_for_timeout(120)

            # Before hit/ripple: still the pre-action frame and step, no ripple,
            # even though result frames have already arrived.
            assert "step-0000.png" in (frame_img.get_attribute("src") or "")
            assert frame_img.get_attribute("data-frame-step") == "0"
            assert step_el.inner_text() == "第 0 步"
            expect(ripple).to_have_count(0)
            assert not fit.is_hidden()

            # At arrival: one ripple, then the newest result activity frame.
            expect(ripple).to_have_count(1, timeout=3000)
            expect(frame_img).to_have_attribute(
                "src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000002\.jpg"), timeout=3000
            )
            expect(frame_img).to_have_attribute("data-frame-step", "1")
            assert step_el.inner_text() == "第 1 步"
            assert action.inner_text() == "点击「保存」"

            # Timing attributes are stamped when the frame actually displays.
            expect(frame_img).to_have_attribute("data-frame-ts", str(base_ms + 1200))
            expect(frame_img).to_have_attribute("data-frame-interval-ms", "0")
            assert int(frame_img.get_attribute("data-frame-display-latency-ms") or "-1") >= 0
            assert page.locator('.window[data-case-id="A-01"]').get_attribute("data-frame-ts") == str(base_ms + 1200)

            dwell_ms = page.evaluate("() => window.__tjLiveTiming.MIN_ACTIVITY_DWELL_MS")
            assert 300 <= dwell_ms <= 700, dwell_ms

            # T-066 (B-01): the observation arriving right after the hit folds
            # its metadata in while the activity frame dwells, then replaces it
            # with the authoritative snapshot (preloaded, no white flash).
            srv.state.push(make_event(105, "observation", _obs_data(1, "A-01"),
                                      case_id="A-01", ts=iso_at(26), run_id=RUN_ID))
            expect(frame_img).to_have_attribute("src", re.compile(r"evidence/A-01/step-0001\.png"), timeout=3000)
            expect(frame_img).to_have_attribute("data-frame-step", "1")
            assert page.locator('.window[data-case-id="A-01"]').get_attribute("data-frame-ts") == str(base_ms + 1200)
            page.wait_for_timeout(200)
            assert "step-0001.png" in (frame_img.get_attribute("src") or "")
            expect(frame_img).to_have_attribute("data-frame-step", "1")

            data = page.evaluate(
                "() => { window.__frameSampling = false; return { events: window.__frameEvents, ripples: window.__rippleAdds }; }"
            )
            events = data["events"]
            ripples = data["ripples"]
            assert [r["step"] for r in ripples] == ["1"], ripples
            ripple_t = ripples[0]["t"]
            assert all(e["src"] for e in events), events
            assert all(not e["hidden"] for e in events), events
            assert all(e["step"] == "0" for e in events if e["t"] < ripple_t - 5), events
            assert all("step-0000.png" in e["src"] for e in events if e["t"] < ripple_t - 5), events
            f2_times = [e["t"] for e in events if "f-000002.jpg" in e["src"]]
            s1_times = [e["t"] for e in events if "step-0001.png" in e["src"]]
            assert f2_times and min(f2_times) >= ripple_t - 5, (f2_times, ripple_t)
            assert s1_times and min(s1_times) >= min(f2_times) + dwell_ms - 100, (f2_times, s1_times, dwell_ms)
            assert not any("f-000001.jpg" in e["src"] for e in events), events
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_r9_observation_during_action_does_not_displace_activity_frame(browser):
    with live_stub() as srv:
        with open_page(browser, (1440, 900)) as (page, errors):
            _open_b1_single_case(browser, srv, page, errors)
            base_ms = _epoch_ms(iso_at(0))
            frame_img = page.locator('.window[data-case-id="A-01"] .frame-img')
            fit = page.locator('.window[data-case-id="A-01"] .frame-fit')
            action = page.locator('.window[data-case-id="A-01"] .win-action')
            step_el = page.locator('.window[data-case-id="A-01"] .win-step')
            ripple = page.locator('.window[data-case-id="A-01"] .ripple')
            page.evaluate(_FRAME_OBSERVER_JS)

            moves = [[100, 100, 0], [180, 140, 200], [280, 200, 500], [400, 250, 900]]
            srv.state.push(_b1_action_event(101, 1, name="保存", hit={"x": 400, "y": 250}, moves=moves))
            expect(action).to_have_text("正在点击「保存」")

            # Full T-058 burst during the animation: action -> frames -> observation.
            # Observation seq is newest, but T-062 (F-01) keeps the newest real
            # activity frame as the result picture after hit/ripple.
            srv.state.push(make_event(102, "frame", _frame_data("A-01", 1, base_ms + 1000, step=1),
                                      case_id="A-01", ts=iso_at(25.1), run_id=RUN_ID))
            srv.state.push(make_event(103, "frame", _frame_data("A-01", 2, base_ms + 1200, step=1),
                                      case_id="A-01", ts=iso_at(25.2), run_id=RUN_ID))
            srv.state.push(make_event(104, "observation", _obs_data(1, "A-01"),
                                      case_id="A-01", ts=iso_at(25.3), run_id=RUN_ID))
            page.wait_for_timeout(120)

            assert "step-0000.png" in (frame_img.get_attribute("src") or "")
            assert frame_img.get_attribute("data-frame-step") == "0"
            assert step_el.inner_text() == "第 0 步"
            expect(ripple).to_have_count(0)
            assert not fit.is_hidden()

            expect(ripple).to_have_count(1, timeout=3000)
            expect(frame_img).to_have_attribute(
                "src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000002\.jpg"), timeout=3000
            )
            expect(frame_img).to_have_attribute("data-frame-step", "1")
            expect(frame_img).to_have_attribute("data-frame-ts", str(base_ms + 1200))
            expect(frame_img).to_have_attribute("data-frame-interval-ms", "0")
            assert int(frame_img.get_attribute("data-frame-display-latency-ms") or "-1") >= 0
            assert step_el.inner_text() == "第 1 步"
            assert action.inner_text() == "点击「保存」"

            dwell_ms = page.evaluate("() => window.__tjLiveTiming.MIN_ACTIVITY_DWELL_MS")
            assert 300 <= dwell_ms <= 700, dwell_ms
            # T-066 (B-01): the observation's step metadata was folded in; the
            # activity frame stays visible for the minimum dwell, then the
            # authoritative observation snapshot takes over (not a 1ms flash).
            expect(frame_img).to_have_attribute("src", re.compile(r"evidence/A-01/step-0001\.png"), timeout=3000)
            expect(frame_img).to_have_attribute("data-frame-step", "1")
            page.wait_for_timeout(150)
            assert "step-0001.png" in (frame_img.get_attribute("src") or "")

            data = page.evaluate(
                "() => { window.__frameSampling = false; return { events: window.__frameEvents, ripples: window.__rippleAdds }; }"
            )
            events = data["events"]
            ripples = data["ripples"]
            assert [r["step"] for r in ripples] == ["1"], ripples
            ripple_t = ripples[0]["t"]
            assert all(e["src"] for e in events), events
            assert all(not e["hidden"] for e in events), events
            assert all(e["step"] == "0" for e in events if e["t"] < ripple_t - 5), events
            f2_times = [e["t"] for e in events if "f-000002.jpg" in e["src"]]
            s1_times = [e["t"] for e in events if "step-0001.png" in e["src"]]
            assert f2_times and min(f2_times) >= ripple_t - 5, (f2_times, ripple_t)
            assert s1_times and min(s1_times) >= min(f2_times) + dwell_ms - 100, (f2_times, s1_times, dwell_ms)
            assert not any("f-000001.jpg" in e["src"] for e in events), events
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_r9_frame_newer_than_observation_during_action_wins(browser):
    with live_stub() as srv:
        with open_page(browser, (1440, 900)) as (page, errors):
            _open_b1_single_case(browser, srv, page, errors)
            base_ms = _epoch_ms(iso_at(0))
            frame_img = page.locator('.window[data-case-id="A-01"] .frame-img')
            action = page.locator('.window[data-case-id="A-01"] .win-action')
            ripple = page.locator('.window[data-case-id="A-01"] .ripple')
            page.evaluate(_FRAME_OBSERVER_JS)

            moves = [[100, 100, 0], [180, 140, 200], [280, 200, 500], [400, 250, 900]]
            srv.state.push(_b1_action_event(101, 1, name="保存", hit={"x": 400, "y": 250}, moves=moves))
            expect(action).to_have_text("正在点击「保存」")

            # Observation arrives during the move, then a newer frame arrives
            # while the move is still playing: the newer activity frame wins
            # (the observation event is older than the frame, so no dwell swap).
            srv.state.push(make_event(102, "observation", _obs_data(1, "A-01"),
                                      case_id="A-01", ts=iso_at(25.1), run_id=RUN_ID))
            srv.state.push(make_event(103, "frame", _frame_data("A-01", 1, base_ms + 1000),
                                      case_id="A-01", ts=iso_at(25.2), run_id=RUN_ID))
            srv.state.push(make_event(104, "frame", _frame_data("A-01", 2, base_ms + 1200),
                                      case_id="A-01", ts=iso_at(25.3), run_id=RUN_ID))
            page.wait_for_timeout(120)

            assert "step-0000.png" in (frame_img.get_attribute("src") or "")
            assert frame_img.get_attribute("data-frame-step") == "0"
            expect(ripple).to_have_count(0)

            expect(ripple).to_have_count(1, timeout=3000)
            expect(frame_img).to_have_attribute(
                "src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000002\.jpg"), timeout=3000
            )
            expect(frame_img).to_have_attribute("data-frame-step", "1")
            expect(frame_img).to_have_attribute("data-frame-ts", str(base_ms + 1200))
            assert int(frame_img.get_attribute("data-frame-display-latency-ms") or "-1") >= 0

            page.wait_for_timeout(650)
            assert "f-000002.jpg" in (frame_img.get_attribute("src") or "")
            data = page.evaluate(
                "() => { window.__frameSampling = false; return { events: window.__frameEvents, ripples: window.__rippleAdds }; }"
            )
            events = data["events"]
            ripples = data["ripples"]
            assert [r["step"] for r in ripples] == ["1"], ripples
            ripple_t = ripples[0]["t"]
            assert all(e["src"] for e in events), events
            assert all(not e["hidden"] for e in events), events
            f2_times = [e["t"] for e in events if "f-000002.jpg" in e["src"]]
            assert f2_times and min(f2_times) >= ripple_t - 5, (f2_times, ripple_t)
            assert not any("step-0001.png" in e["src"] for e in events), events
            assert not any("f-000001.jpg" in e["src"] for e in events), events
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_r9_newer_step_discards_stale_held_frames_and_shows_latest(browser):
    with live_stub() as srv:
        with open_page(browser, (1440, 900)) as (page, errors):
            _open_b1_single_case(browser, srv, page, errors)
            base_ms = _epoch_ms(iso_at(0))
            frame_img = page.locator('.window[data-case-id="A-01"] .frame-img')
            fit = page.locator('.window[data-case-id="A-01"] .frame-fit')
            action = page.locator('.window[data-case-id="A-01"] .win-action')
            ripple = page.locator('.window[data-case-id="A-01"] .ripple')
            page.evaluate(_FRAME_OBSERVER_JS)

            # Slow step-2 move holds result frames for stale step 2.
            slow_moves = [[100, 100, 0], [180, 140, 300], [280, 200, 600], [400, 250, 900]]
            srv.state.push(_b1_action_event(201, 2, name="保存", hit={"x": 400, "y": 250}, moves=slow_moves))
            expect(action).to_have_text("正在点击「保存」")
            srv.state.push(make_event(202, "frame", _frame_data("A-01", 1, base_ms + 1000, step=2),
                                      case_id="A-01", ts=iso_at(70.1), run_id=RUN_ID))
            srv.state.push(make_event(203, "frame", _frame_data("A-01", 2, base_ms + 1200, step=2),
                                      case_id="A-01", ts=iso_at(70.2), run_id=RUN_ID))
            page.wait_for_timeout(100)
            assert frame_img.get_attribute("data-frame-step") == "0"
            expect(ripple).to_have_count(0)

            # A newer step arrives before step 2 finishes: cancel its animation,
            # discard its held result frames and show the latest trusted state.
            fast_moves = [[400, 250, 0], [550, 380, 100], [700, 500, 200]]
            srv.state.push(_b1_action_event(204, 3, name="下一步", hit={"x": 700, "y": 500}, moves=fast_moves))
            srv.state.push(make_event(205, "frame", _frame_data("A-01", 3, base_ms + 2000, step=3),
                                      case_id="A-01", ts=iso_at(71), run_id=RUN_ID))
            expect(frame_img).to_have_attribute(
                "src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000003\.jpg"), timeout=3000
            )
            expect(frame_img).to_have_attribute("data-frame-step", "3")
            expect(frame_img).to_have_attribute("data-frame-ts", str(base_ms + 2000))
            assert not fit.is_hidden()

            # Wait past the original slow animation: stale step-2 frames/ripple
            # must never appear or overwrite the step-3 frame.
            page.wait_for_timeout(1000)
            assert "f-000003.jpg" in (frame_img.get_attribute("src") or "")
            assert frame_img.get_attribute("data-frame-step") == "3"
            expect(ripple).to_have_count(0)

            srv.state.push(make_event(206, "observation", _obs_data(3, "A-01"),
                                      case_id="A-01", ts=iso_at(71.2), run_id=RUN_ID))
            # The frame has already been visible longer than the dwell, so the
            # authoritative step-3 observation snapshot takes over right away.
            expect(frame_img).to_have_attribute("src", re.compile(r"evidence/A-01/step-0003\.png"), timeout=3000)
            expect(frame_img).to_have_attribute("data-frame-step", "3")
            page.wait_for_timeout(150)
            assert "step-0003.png" in (frame_img.get_attribute("src") or "")
            expect(frame_img).to_have_attribute("data-frame-step", "3")

            data = page.evaluate(
                "() => { window.__frameSampling = false; return { events: window.__frameEvents, ripples: window.__rippleAdds }; }"
            )
            events = data["events"]
            assert data["ripples"] == [], data["ripples"]
            assert all(e["src"] for e in events), events
            assert not any("f-000001.jpg" in e["src"] or "f-000002.jpg" in e["src"] for e in events), events
            assert not any(e["step"] == "2" for e in events), events
            assert not any("step-0002.png" in e["src"] for e in events), events
            f3_idx = next(i for i, e in enumerate(events) if "f-000003.jpg" in e["src"])
            s3_idx = next(i for i, e in enumerate(events) if "step-0003.png" in e["src"])
            assert f3_idx < s3_idx, events
            assert errors == [], f"page errors: {errors}"


# ------------------------------ T-030R2 R10: replay bottom bar user buttons

@requires_chrome
def test_live_r10_replay_seek_keeps_single_user_button_per_window(browser):
    events_path = REPO_ROOT / "samples" / "replay-demo" / "live" / "events.jsonl"
    assert events_path.is_file(), "samples/replay-demo snapshot missing"
    raw_events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    expected_cases = ["N-01", "N-02", "N-03"]
    expected_users = ["U1", "U2", "U3"]

    def assert_bottom_bar_clean(page: Page) -> None:
        buttons = page.locator("#user-switch .user-btn")
        expect(buttons).to_have_count(3)
        assert buttons.evaluate_all("els => els.map(e => e.dataset.switchCase)") == expected_cases
        assert buttons.evaluate_all("els => els.map(e => e.dataset.switchUser)") == expected_users
        assert page.locator("#user-switch > *").count() == 3
        assert page.locator("#user-switch .user-btn[data-switch-case='N-01']").count() == 1
        assert page.locator("#user-switch .user-btn[data-switch-case='N-02']").count() == 1
        assert page.locator("#user-switch .user-btn[data-switch-case='N-03']").count() == 1
        labels = buttons.evaluate_all("els => els.map(e => e.textContent.trim())")
        assert len(set(labels)) == 3, labels
        pressed = page.locator('#user-switch .user-btn[aria-pressed="true"]')
        assert pressed.count() <= 1
        assert page.locator("#mobile-strip .thumb").count() == 3

    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.meta.update({"status": "completed", "source": "replay", "report_available": True})
        srv.state.set_events(raw_events, hold_open=False)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
            expect(page.locator("#replay-badge")).to_be_visible()
            expect(page.locator(".window")).to_have_count(3)
            expect(page.locator("#replay-slider")).to_be_enabled()
            if page.locator("#btn-replay-toggle").inner_text() == "暂停":
                page.click("#btn-replay-toggle")
            assert_bottom_bar_clean(page)

            def seek(index: int) -> None:
                page.eval_on_selector(
                    "#replay-slider",
                    "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', {bubbles: true})); }",
                    index,
                )

            # Repeated seek/back/end: 7 -> 79 -> 116(end) -> 7 -> end.
            for index in (6, 78, 115, 6, 115):
                seek(index)
                assert_bottom_bar_clean(page)
            expect(page.locator("#btn-replay-toggle")).to_have_text("重播")

            # Restart from the end (same reset path) and seek to the end again.
            page.click("#btn-replay-toggle")
            assert_bottom_bar_clean(page)
            if page.locator("#btn-replay-toggle").inner_text() == "暂停":
                page.click("#btn-replay-toggle")
            seek(115)
            assert_bottom_bar_clean(page)
            assert errors == [], f"page errors: {errors}"


# ---------------- T-062/T-066 F-01 + B-01: activity frame dwell -> authority snapshot

_T062_SAMPLER_JS = """() => {
  const win = document.querySelector('.window[data-case-id="A-01"]');
  const img = win.querySelector('.frame-img');
  window.__t062Samples = [];
  window.__t062Sampling = true;
  const snap = () => {
    if (!window.__t062Sampling) return;
    window.__t062Samples.push({
      t: performance.now(),
      src: img.getAttribute('src') || '',
      step: img.getAttribute('data-frame-step') || '',
      frameTs: img.dataset.frameTs || '',
      interval: img.dataset.frameIntervalMs || '',
      latency: img.dataset.frameDisplayLatencyMs || '',
      index: img.dataset.frameIndex || '',
      path: img.dataset.framePath || '',
      hit: img.dataset.lastHitTs || '',
      fitHidden: !!win.querySelector('.frame-fit').hidden,
      main: (win.querySelector('.stage-empty-main') || {}).textContent || '',
      complete: !!img.complete,
      naturalWidth: img.naturalWidth || 0,
      focusVisible: !win.querySelector('.focus-box').hidden,
      rippleCount: win.querySelectorAll('.ripples .ripple').length,
    });
  };
  snap();
  window.__t062Timer = setInterval(snap, 40);
}"""


@requires_chrome
def test_live_t062_real_runner_order_activity_frames_dwell_then_snapshot(browser):
    """T-062 F-01 + T-066 B-01: under the real runner order
    (action(moves) -> frames -> observation) the newest activity frame is
    shown first at hit/focus, stays for at least MIN_ACTIVITY_DWELL_MS, then
    the same action's authoritative observation snapshot takes over (no white
    flash); a new step started during the dwell discards the stale snapshot;
    closed still shows the immediate placeholder."""
    base_ms = _epoch_ms(iso_at(0))
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"}],
        "must_total": 1, "explore_total": 0,
    })
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, "A-01")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01")

    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            img = page.locator('.window[data-case-id="A-01"] .frame-img')
            win = page.locator('.window[data-case-id="A-01"]')
            action_el = page.locator('.window[data-case-id="A-01"] .win-action')
            step_el = page.locator('.window[data-case-id="A-01"] .win-step')
            ripple = page.locator('.window[data-case-id="A-01"] .ripple')
            fit = page.locator('.window[data-case-id="A-01"] .frame-fit')
            focus_box = page.locator('.window[data-case-id="A-01"] .focus-box')
            empty_main = page.locator('.window[data-case-id="A-01"] .stage-empty-main')
            dwell_ms = page.evaluate("() => window.__tjLiveTiming.MIN_ACTIVITY_DWELL_MS")
            assert 450 <= dwell_ms <= 600, dwell_ms

            def push_action(seq_no: int, step: int, typ: str, *, name: str | None = None,
                            hit: dict[str, float] | None = None, focus: dict[str, float] | None = None,
                            moves: list[list[float]] | None = None,
                            description: str | None = None,
                            ts_ms: int | None = None) -> None:
                desc = description or {
                    "click": f"点击「{name or ''}」",
                    "fill": f"在「{name or ''}」输入",
                    "close_app": "关闭应用",
                    "open_app": "重新打开应用",
                    "done": "操作结束",
                }.get(typ, typ)
                anchor = hit or focus
                data: dict[str, Any] = {
                    "step": step, "type": typ, "ok": True, "error": None,
                    "description": desc,
                    "target": {"id": "e1", "role": "button" if typ in ("click", "select") else "textbox", "name": name} if name else None,
                    "hit": hit, "focus": focus, "scroll": None,
                    "element_box": {"x": anchor["x"] - 40, "y": anchor["y"] - 20, "width": 80, "height": 40} if anchor else None,
                }
                if moves:
                    data["moves"] = moves
                ev = make_event(seq_no, "action", data, case_id="A-01", ts=iso_at(20 + seq_no * 0.01), run_id=RUN_ID)
                if ts_ms is not None:
                    ev["ts_ms"] = ts_ms
                srv.state.push(ev)

            page.evaluate(_T062_SAMPLER_JS)
            page.evaluate(_FRAME_OBSERVER_JS)

            # --- initial frame: real runner frames carry no step and precede their observation;
            # the initial activity frame dwells, then step-0000.png takes over.
            srv.state.push(make_event(4, "frame", _frame_data("A-01", 1, base_ms + 300), case_id="A-01", ts=iso_at(20.05), run_id=RUN_ID))
            expect(img).to_have_attribute("src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000001\.jpg"), timeout=3000)
            expect(img).to_have_attribute("data-frame-ts", str(base_ms + 300))
            expect(img).to_have_attribute("data-frame-interval-ms", "0")
            expect(img).to_have_attribute("data-frame-step", "0")
            expect(page.locator("#snapshot-badge")).to_have_text("活动画面")
            srv.state.push(make_event(5, "observation", _obs_data(0, "A-01"), case_id="A-01", ts=iso_at(20.06), run_id=RUN_ID))
            expect(img).to_have_attribute("src", re.compile(r"evidence/A-01/step-0000\.png"), timeout=3000)

            # --- action 1: action(moves 800ms) -> frames f2/f3 -> observation step1 (burst)
            moves1 = [[100, 100, 0], [200, 150, 260], [300, 200, 520], [400, 250, 800]]
            action1_ts = base_ms + 1600
            push_action(6, 1, "click", name="保存", hit={"x": 400, "y": 250}, moves=moves1, ts_ms=action1_ts)
            expect(action_el).to_have_text("正在点击「保存」")
            srv.state.push(make_event(7, "frame", _frame_data("A-01", 2, base_ms + 1000), case_id="A-01", ts=iso_at(20.08), run_id=RUN_ID))
            srv.state.push(make_event(8, "frame", _frame_data("A-01", 3, base_ms + 1200), case_id="A-01", ts=iso_at(20.09), run_id=RUN_ID))
            srv.state.push(make_event(9, "observation", _obs_data(1, "A-01"), case_id="A-01", ts=iso_at(20.10), run_id=RUN_ID))
            page.wait_for_timeout(80)
            assert "step-0000.png" in (img.get_attribute("src") or "")
            assert img.get_attribute("data-frame-step") == "0"
            assert step_el.inner_text() == "第 0 步"
            expect(ripple).to_have_count(0)

            expect(ripple).to_have_count(1, timeout=3000)
            expect(img).to_have_attribute("src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000003\.jpg"), timeout=3000)
            expect(img).to_have_attribute("data-frame-step", "1")
            expect(img).to_have_attribute("data-frame-ts", str(base_ms + 1200))
            expect(img).to_have_attribute("data-frame-interval-ms", str(1200 - 300))
            expect(img).to_have_attribute("data-last-hit-ts", str(action1_ts))
            assert int(img.get_attribute("data-frame-display-latency-ms") or "-1") >= 0
            expect(win).to_have_attribute("data-frame-ts", str(base_ms + 1200))
            assert step_el.inner_text() == "第 1 步"
            assert action_el.inner_text() == "点击「保存」"
            # The observation arrived but the activity frame stays for the dwell,
            # then the authoritative snapshot replaces it.
            expect(img).to_have_attribute("src", re.compile(r"evidence/A-01/step-0001\.png"), timeout=3000)
            expect(img).to_have_attribute("data-frame-step", "1")
            expect(win).to_have_attribute("data-frame-ts", str(base_ms + 1200))

            # --- action 2 (fill, moves 600ms): focus feedback, frames f4/f5, observation step2
            moves2 = [[400, 250, 0], [500, 320, 200], [560, 360, 400], [640, 400, 600]]
            push_action(10, 2, "fill", name="正文", focus={"x": 640, "y": 400}, moves=moves2,
                        description="在「正文」输入：第二段")
            expect(action_el).to_have_text("正在输入「正文」")
            srv.state.push(make_event(11, "frame", _frame_data("A-01", 4, base_ms + 2200), case_id="A-01", ts=iso_at(20.12), run_id=RUN_ID))
            srv.state.push(make_event(12, "frame", _frame_data("A-01", 5, base_ms + 2500), case_id="A-01", ts=iso_at(20.13), run_id=RUN_ID))
            srv.state.push(make_event(13, "observation", _obs_data(2, "A-01"), case_id="A-01", ts=iso_at(20.14), run_id=RUN_ID))
            page.wait_for_timeout(80)
            assert "step-0001.png" in (img.get_attribute("src") or "")
            assert img.get_attribute("data-frame-step") == "1"
            expect(focus_box).to_be_visible(timeout=3000)
            expect(img).to_have_attribute("src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000005\.jpg"), timeout=3000)
            expect(img).to_have_attribute("data-frame-step", "2")
            expect(img).to_have_attribute("data-frame-ts", str(base_ms + 2500))
            expect(img).to_have_attribute("data-frame-interval-ms", str(2500 - 1200))
            expect(img).to_have_attribute("data-last-hit-ts", str(action1_ts))
            expect(img).to_have_attribute("src", re.compile(r"evidence/A-01/step-0002\.png"), timeout=3000)
            expect(img).to_have_attribute("data-frame-step", "2")

            # --- action 3 + 4: new step starts during step-3 dwell; stale step-0003.png never shows
            moves3 = [[640, 400, 0], [700, 430, 100], [760, 460, 200]]
            action3_ts = base_ms + 3000
            push_action(14, 3, "click", name="下一步", hit={"x": 760, "y": 460}, moves=moves3, ts_ms=action3_ts)
            srv.state.push(make_event(15, "frame", _frame_data("A-01", 6, base_ms + 3100), case_id="A-01", ts=iso_at(20.16), run_id=RUN_ID))
            srv.state.push(make_event(16, "observation", _obs_data(3, "A-01"), case_id="A-01", ts=iso_at(20.17), run_id=RUN_ID))
            page.wait_for_function("""() => {
                const i = document.querySelector('.window[data-case-id="A-01"] .frame-img');
                return !!(i && (i.getAttribute('src') || '').includes('f-000006.jpg'));
            }""", polling=20, timeout=3000)
            assert "f-000006.jpg" in (img.get_attribute("src") or "")
            expect(img).to_have_attribute("data-frame-step", "3")

            moves4 = [[760, 460, 0], [600, 420, 120], [500, 380, 250]]
            action4_ts = base_ms + 3700
            push_action(17, 4, "click", name="保存", hit={"x": 500, "y": 380}, moves=moves4, ts_ms=action4_ts)
            srv.state.push(make_event(18, "frame", _frame_data("A-01", 7, base_ms + 3800), case_id="A-01", ts=iso_at(20.19), run_id=RUN_ID))
            srv.state.push(make_event(19, "observation", _obs_data(4, "A-01"), case_id="A-01", ts=iso_at(20.20), run_id=RUN_ID))
            page.wait_for_timeout(60)
            assert "f-000006.jpg" in (img.get_attribute("src") or "")
            expect(img).to_have_attribute("src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000007\.jpg"), timeout=3000)
            expect(img).to_have_attribute("data-frame-step", "4")
            expect(img).to_have_attribute("data-frame-ts", str(base_ms + 3800))
            expect(img).to_have_attribute("data-frame-interval-ms", str(3800 - 3100))
            expect(img).to_have_attribute("data-last-hit-ts", str(action4_ts))
            expect(img).to_have_attribute("src", re.compile(r"evidence/A-01/step-0004\.png"), timeout=3000)
            expect(img).to_have_attribute("data-frame-step", "4")

            # --- close_app placeholder still wins immediately over the activity frame
            push_action(20, 5, "close_app")
            srv.state.push(make_event(21, "observation", _obs_data(5, "A-01", app_state="closed"), case_id="A-01", ts=iso_at(20.22), run_id=RUN_ID))
            expect(page.locator('.window[data-case-id="A-01"] .stage-empty')).to_be_visible()
            expect(empty_main).to_have_text("应用已关闭")
            assert fit.is_hidden()
            assert win.get_attribute("data-frame-ts") == str(base_ms + 3800)
            page.wait_for_timeout(120)

            # --- open_app (no moves): activity frame f8 is visible for the dwell, then snapshot
            push_action(22, 6, "open_app")
            srv.state.push(make_event(23, "frame", _frame_data("A-01", 8, base_ms + 4400), case_id="A-01", ts=iso_at(20.24), run_id=RUN_ID))
            srv.state.push(make_event(24, "observation", _obs_data(6, "A-01"), case_id="A-01", ts=iso_at(20.25), run_id=RUN_ID))
            expect(img).to_have_attribute("src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000008\.jpg"), timeout=3000)
            expect(img).to_have_attribute("data-frame-step", "6")
            expect(img).to_have_attribute("data-frame-ts", str(base_ms + 4400))
            expect(img).to_have_attribute("data-frame-interval-ms", str(4400 - 3800))
            expect(fit).to_be_visible()
            expect(img).to_have_attribute("src", re.compile(r"evidence/A-01/step-0006\.png"), timeout=3000)
            expect(img).to_have_attribute("data-frame-step", "6")

            # --- done (no moves): activity frame f9 dwells, then step-0007.png
            push_action(25, 7, "done")
            srv.state.push(make_event(26, "frame", _frame_data("A-01", 9, base_ms + 5000), case_id="A-01", ts=iso_at(20.27), run_id=RUN_ID))
            srv.state.push(make_event(27, "observation", _obs_data(7, "A-01"), case_id="A-01", ts=iso_at(20.28), run_id=RUN_ID))
            expect(img).to_have_attribute("src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000009\.jpg"), timeout=3000)
            expect(img).to_have_attribute("data-frame-step", "7")
            expect(img).to_have_attribute("data-frame-ts", str(base_ms + 5000))
            expect(img).to_have_attribute("data-frame-interval-ms", str(5000 - 4400))
            expect(action_el).to_have_text("操作结束")
            expect(img).to_have_attribute("src", re.compile(r"evidence/A-01/step-0007\.png"), timeout=3000)
            expect(img).to_have_attribute("data-frame-step", "7")
            assert win.get_attribute("data-frame-ts") == str(base_ms + 5000)
            assert img.get_attribute("data-frame-ts") is None

            page.evaluate("() => { window.__t062Sampling = false; clearInterval(window.__t062Timer); }")
            data = page.evaluate(
                "() => { window.__frameSampling = false; return { samples: window.__t062Samples, events: window.__frameEvents, ripples: window.__rippleAdds }; }"
            )
            samples = data["samples"]
            evs = data["events"]
            ripples = data["ripples"]
            assert samples, "no 40ms DOM samples recorded"
            assert evs, "no DOM mutation/rAF events recorded"
            for s in samples:
                if s["fitHidden"]:
                    assert s["main"] in ("正在打开页面", "应用已关闭"), s
                else:
                    assert s["src"], s

            visible_activity = [s for s in samples if "/live/frames/" in s["src"] and not s["fitHidden"]]
            visible_snapshot = [s for s in samples if "/evidence/" in s["src"] and not s["fitHidden"]]
            closed_samples = [s for s in samples if s["fitHidden"] and s["main"] == "应用已关闭"]
            assert visible_activity and visible_snapshot and closed_samples
            snap_names = {s["src"].rsplit("/", 1)[-1] for s in visible_snapshot}
            assert snap_names == {
                "step-0000.png", "step-0001.png", "step-0002.png", "step-0004.png", "step-0006.png", "step-0007.png",
            }, snap_names
            assert not any("step-0003.png" in s["src"] for s in samples), "stale step-0003 snapshot shown"
            assert not any("step-0003.png" in e["src"] for e in evs), "stale step-0003 snapshot shown"

            order: list[str] = []
            for s in visible_activity:
                name = s["src"].rsplit("/", 1)[-1]
                if not order or order[-1] != name:
                    order.append(name)
            assert order == [
                "f-000001.jpg", "f-000003.jpg", "f-000005.jpg", "f-000006.jpg",
                "f-000007.jpg", "f-000008.jpg", "f-000009.jpg",
            ], order
            idx_by_frame: dict[str, str] = {}
            for s in visible_activity:
                name = s["src"].rsplit("/", 1)[-1]
                idx_by_frame.setdefault(name, s["index"])
            assert [idx_by_frame[n] for n in order] == ["1", "2", "3", "4", "5", "6", "7"], idx_by_frame

            expected_timing = {
                "f-000001.jpg": (base_ms + 300, "0"),
                "f-000003.jpg": (base_ms + 1200, str(1200 - 300)),
                "f-000005.jpg": (base_ms + 2500, str(2500 - 1200)),
                "f-000006.jpg": (base_ms + 3100, str(3100 - 2500)),
                "f-000007.jpg": (base_ms + 3800, str(3800 - 3100)),
                "f-000008.jpg": (base_ms + 4400, str(4400 - 3800)),
                "f-000009.jpg": (base_ms + 5000, str(5000 - 4400)),
            }
            for name, (ts, interval) in expected_timing.items():
                rows = [s for s in visible_activity if s["src"].endswith("/" + name)]
                assert rows, name
                stamped = [s for s in rows if s["frameTs"]]
                assert stamped, name
                assert all(s["frameTs"] == str(ts) for s in stamped), (name, stamped[:2])
                assert all(s["interval"] == interval for s in stamped), (name, interval, stamped[:2])
                assert all(s["path"].endswith(name) for s in stamped), name
                assert any(s["latency"] and int(s["latency"]) >= 0 for s in stamped), name

            def first_t(marker: str) -> float:
                hits = [e["t"] for e in evs if marker in e["src"]]
                assert hits, f"marker never displayed: {marker}"
                return min(hits)

            dwell_pairs = [
                ("f-000001.jpg", "step-0000.png"),
                ("f-000003.jpg", "step-0001.png"),
                ("f-000005.jpg", "step-0002.png"),
                ("f-000007.jpg", "step-0004.png"),
                ("f-000008.jpg", "step-0006.png"),
                ("f-000009.jpg", "step-0007.png"),
            ]
            for frame_name, snap_name in dwell_pairs:
                ft = first_t(frame_name)
                st = first_t(snap_name)
                assert st - ft >= dwell_ms - 100, (frame_name, snap_name, st - ft, dwell_ms)
                assert st - ft <= 3000, (frame_name, snap_name, st - ft)
                frame_rows = [s for s in visible_activity if s["src"].endswith("/" + frame_name)]
                assert frame_rows
                span = frame_rows[-1]["t"] - frame_rows[0]["t"]
                assert span >= dwell_ms - 200, (frame_name, span)

            # Frame f-000006 was interrupted by the new step (action 4) before
            # its dwell finished; it stayed on screen during the next move and
            # the stale step-0003 snapshot was discarded.
            f6_first = first_t("f-000006.jpg")
            f7_first = first_t("f-000007.jpg")
            assert f6_first < f7_first
            during_a4 = [e for e in evs if f6_first <= e["t"] < first_t("f-000007.jpg") and not e["hidden"]]
            assert during_a4 and all("f-000006.jpg" in e["src"] for e in during_a4), during_a4[:5]

            # Arrival feedback fires once per click step at hit; result frames
            # never precede the ripple; fills keep a focus frame and no ripple.
            assert [r["step"] for r in ripples] == ["1", "3", "4"], ripples
            r1_t, r3_t, r4_t = (r["t"] for r in ripples)
            assert first_t("f-000003.jpg") >= r1_t - 5
            assert first_t("f-000006.jpg") >= r3_t - 5
            assert first_t("f-000007.jpg") >= r4_t - 5
            before_r1 = [e for e in evs if first_t("step-0000.png") <= e["t"] < r1_t - 5 and not e["hidden"]]
            assert before_r1 and all("step-0000.png" in e["src"] for e in before_r1), before_r1[:5]
            focus_rows = [s for s in visible_activity if s["src"].endswith("/f-000005.jpg") and s["focusVisible"]]
            assert focus_rows, "fill focus frame missing while the activity frame dwells"

            rows_f3 = [s for s in visible_activity if s["src"].endswith("/f-000003.jpg") and s["hit"]]
            rows_f6 = [s for s in visible_activity if s["src"].endswith("/f-000006.jpg") and s["hit"]]
            rows_f7 = [s for s in visible_activity if s["src"].endswith("/f-000007.jpg") and s["hit"]]
            assert rows_f3 and all(s["hit"] == str(action1_ts) for s in rows_f3)
            assert rows_f6 and any(s["hit"] == str(action3_ts) for s in rows_f6)
            assert rows_f7 and all(s["hit"] == str(action4_ts) for s in rows_f7)

            # Trace still lists every real frame event (9 pushed, all recorded).
            page.click("#btn-trace")
            drawer = page.locator("#trace-drawer")
            expect(drawer).to_be_visible()
            trace_text = drawer.inner_text()
            assert trace_text.count("活动帧 #") == 9, trace_text
            assert "活动帧 #9" in trace_text
            page.click("#btn-trace-close")
            assert errors == [], f"page errors: {errors}"


# ---------------- T-066 B-01: real sample replay content-level fill/save evidence

_REPLAY_SAMPLE_DIR = REPO_ROOT / "samples" / "replay-demo"
_T066_FILL_TARGETS = [
    ("N-01", 2, ["f-000003.jpg", "f-000004.jpg"], "f-000004.jpg", "evidence/N-01/step-0002.png", "在「标题」输入：出门清单"),
    ("N-02", 2, ["f-000003.jpg"], "f-000003.jpg", "evidence/N-02/step-0002.png", "在「正文」输入：周六去灵隐"),
    ("N-03", 1, ["f-000002.jpg"], "f-000002.jpg", "evidence/N-03/step-0001.png", "在「正文」输入：周六在北门集合"),
]
_T066_SAVE_TARGET = (
    "N-01", 4, ["f-000007.jpg", "f-000008.jpg"], "f-000008.jpg", "evidence/N-01/step-0004.png", "点击「保存」",
)

_T066_REPLAY_SAMPLER_JS = """(caseId) => {
  const win = document.querySelector(`.window[data-case-id="${caseId}"]`);
  const img = win.querySelector('.frame-img');
  const fit = win.querySelector('.frame-fit');
  const rip = win.querySelector('.ripples');
  const focusBox = win.querySelector('.focus-box');
  window.__t066 = { samples: [], ripples: [], focusEvents: [], sampling: true };
  const snap = () => {
    if (!window.__t066.sampling) return;
    window.__t066.samples.push({
      t: performance.now(),
      src: img.getAttribute('src') || '',
      step: img.getAttribute('data-frame-step') || '',
      fitHidden: !!fit.hidden,
      complete: !!img.complete,
      naturalWidth: img.naturalWidth || 0,
      naturalHeight: img.naturalHeight || 0,
      rippleCount: rip.querySelectorAll('.ripple').length,
      focusVisible: !focusBox.hidden,
      action: (win.querySelector('.win-action') || {}).textContent || '',
      stepText: (win.querySelector('.win-step') || {}).textContent || '',
    });
  };
  snap();
  const mo = new MutationObserver(snap);
  mo.observe(img, {attributes: true, attributeFilter: ['src', 'data-frame-step']});
  mo.observe(fit, {attributes: true, attributeFilter: ['hidden']});
  mo.observe(focusBox, {attributes: true, attributeFilter: ['hidden']});
  new MutationObserver(() => {
    for (const ring of rip.querySelectorAll('.ripple')) {
      if (!ring.dataset.t066seen) {
        ring.dataset.t066seen = '1';
        window.__t066.ripples.push({step: ring.dataset.step || '', t: performance.now()});
      }
    }
  }).observe(rip, {childList: true});
  new MutationObserver(() => {
    window.__t066.focusEvents.push({t: performance.now(), visible: !focusBox.hidden});
  }).observe(focusBox, {attributes: true, attributeFilter: ['hidden']});
  const timer = setInterval(snap, 40);
  window.__t066.stop = () => {
    window.__t066.sampling = false;
    clearInterval(timer);
    return window.__t066;
  };
}"""

_SIG_INIT_JS = """() => {
  window.__tjSig = (img) => {
    const c = document.createElement('canvas');
    c.width = 64; c.height = 40;
    const ctx = c.getContext('2d');
    ctx.drawImage(img, 0, 0, 64, 40);
    const d = ctx.getImageData(0, 0, 64, 40).data;
    let sum = 0, sum2 = 0, hash = 2166136261;
    const colors = new Set();
    for (let i = 0; i < d.length; i += 4) {
      const lum = (d[i] * 3 + d[i + 1] * 6 + d[i + 2]) / 10;
      sum += lum; sum2 += lum * lum;
      hash ^= (d[i] << 16) ^ (d[i + 1] << 8) ^ d[i + 2];
      hash = Math.imul(hash, 16777619) >>> 0;
      colors.add(((d[i] >> 4) << 8) | ((d[i + 1] >> 4) << 4) | (d[i + 2] >> 4));
    }
    const n = d.length / 4;
    const mean = sum / n;
    return { hash: hash >>> 0, mean, variance: sum2 / n - mean * mean, colors: colors.size };
  };
}"""


def _t066_events() -> list[dict[str, Any]]:
    path = _REPLAY_SAMPLE_DIR / "live" / "events.jsonl"
    assert path.is_file(), "samples/replay-demo snapshot missing"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _t066_action_index(raw_events: list[dict[str, Any]], case_id: str, step: int) -> int:
    for i, ev in enumerate(raw_events):
        d = ev.get("data") or {}
        if ev.get("type") == "action" and ev.get("case_id") == case_id and d.get("step") == step:
            return i
    raise AssertionError(f"action {case_id} step {step} not found")


def _t066_element_sig(page: Page, case_id: str) -> dict[str, Any] | None:
    return page.evaluate("""(caseId) => {
        const img = document.querySelector(`.window[data-case-id="${caseId}"] .frame-img`);
        if (!img || !img.complete || !img.naturalWidth) return null;
        return window.__tjSig(img);
    }""", case_id)


def _t066_url_sig(page: Page, url: str) -> dict[str, Any]:
    return page.evaluate("""async (url) => {
        const img = new Image();
        img.src = url;
        await img.decode();
        return window.__tjSig(img);
    }""", url)


@requires_chrome
def test_live_t066_real_sample_replay_fill_dwell_then_snapshot_content(browser):
    """B-01 content-level regression on the real fixed sample replay:
    N-01 step2 (title 出门清单), N-02 step2 (body 周六去灵隐), N-03 step1
    (body 周六在北门集合) and N-01 step4 save show the real activity frame at
    hit/focus for at least the dwell, then the matching real observation
    snapshot for that action (new text) replaces it with no white flash and
    no duplicate ripple. Real sample files are served and their pixels are
    verified to differ between the pre-action frame and result snapshot."""
    raw_events = _t066_events()
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.sample_root = _REPLAY_SAMPLE_DIR
        srv.state.meta.update({"status": "completed", "source": "replay", "report_available": True})
        srv.state.set_events(raw_events, hold_open=False)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
            expect(page.locator("#replay-badge")).to_be_visible()
            expect(page.locator(".window")).to_have_count(3)
            expect(page.locator("#replay-slider")).to_be_enabled()
            if page.locator("#btn-replay-toggle").inner_text() == "暂停":
                page.click("#btn-replay-toggle")
            page.evaluate(_SIG_INIT_JS)
            dwell_ms = int(page.evaluate("() => window.__tjLiveTiming.MIN_ACTIVITY_DWELL_MS"))
            assert 300 <= dwell_ms <= 700, dwell_ms

            def seek(index: int) -> None:
                page.eval_on_selector(
                    "#replay-slider",
                    "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', {bubbles: true})); }",
                    index,
                )

            def pause_if_playing() -> None:
                if page.locator("#btn-replay-toggle").inner_text() == "暂停":
                    page.click("#btn-replay-toggle")

            def run_target(target: tuple[str, int, list[str], str, str, str]) -> None:
                case_id, step, allowed_frames, final_frame, snapshot_rel, action_text = target
                ai = _t066_action_index(raw_events, case_id, step)
                seek(ai - 1)
                page.wait_for_function("""(caseId) => {
                    const img = document.querySelector(`.window[data-case-id="${caseId}"] .frame-img`);
                    return !!(img && img.complete && img.naturalWidth > 0);
                }""", arg=case_id, polling=20, timeout=4000)
                page.evaluate(_T066_REPLAY_SAMPLER_JS, case_id)
                expect(page.locator("#btn-replay-toggle")).to_have_text("播放")
                page.click("#btn-replay-toggle")
                page.wait_for_function("""([caseId, suffix]) => {
                    const img = document.querySelector(`.window[data-case-id="${caseId}"] .frame-img`);
                    return !!(img && (img.getAttribute('src') || '').endsWith(suffix));
                }""", arg=[case_id, f"/{snapshot_rel}"], polling=25, timeout=6000)
                page.wait_for_timeout(250)
                pause_if_playing()
                data = page.evaluate("() => window.__t066.stop()")
                samples = data["samples"]
                assert samples, f"{case_id} step {step}: no samples"

                # No white flash / blank frame at any point.
                assert all(s["src"] and not s["fitHidden"] for s in samples), [
                    s for s in samples if not s["src"] or s["fitHidden"]
                ][:3]

                frame_samples = [s for s in samples if "/live/frames/" in s["src"]]
                snap_samples = [s for s in samples if s["src"].endswith(snapshot_rel)]
                assert frame_samples, f"{case_id} step {step}: activity frame never displayed"
                assert snap_samples, f"{case_id} step {step}: observation snapshot never displayed"
                frame_names = {s["src"].rsplit("/", 1)[-1] for s in frame_samples}
                assert frame_names <= set(allowed_frames), (case_id, step, frame_names)
                assert final_frame in frame_names, (case_id, step, frame_names)
                final_rows = [s for s in frame_samples if s["src"].endswith("/" + final_frame)]
                assert final_rows
                snap_first = snap_samples[0]["t"]
                first_snap_idx = min(i for i, s in enumerate(samples) if s["src"].endswith(snapshot_rel))
                assert all(s["src"].endswith(snapshot_rel) for s in samples[first_snap_idx:]), (
                    case_id, step, [s["src"].rsplit("/", 1)[-1] for s in samples[first_snap_idx:]]
                )
                dwell = snap_first - final_rows[0]["t"]
                assert dwell >= dwell_ms - 100, (case_id, step, dwell, dwell_ms)
                assert dwell <= 3000, (case_id, step, dwell)
                loaded_snaps = [s for s in snap_samples if s["complete"] and s["naturalWidth"] == 1280 and s["naturalHeight"] == 800]
                assert loaded_snaps, (case_id, step, snap_samples[:3])

                # Step/action label matches the shown picture: while the
                # activity frame dwells the footer shows this action's
                # description (until the next status/thinking event); the
                # snapshot keeps the step and its loaded pixels.
                last = samples[-1]
                assert last["step"] == str(step), (last["step"], step)
                assert last["stepText"] == f"第 {step} 步", last["stepText"]
                frame_with_action = [s for s in frame_samples if action_text in s["action"]]
                assert frame_with_action, (case_id, step, action_text, [s["action"] for s in samples[:8]])
                assert all(s["stepText"] == f"第 {step} 步" for s in frame_with_action), frame_with_action[:2]
                assert all(s["stepText"] == f"第 {step} 步" for s in snap_samples), snap_samples[:2]
                assert all(s["step"] == str(step) for s in snap_samples), snap_samples[:2]

                # Real sample files (1280x800) were served for both the frame
                # and the observation snapshot; pixels are non-blank.
                served = srv.state.served_sample_files
                snap_url_path = f"/runs/{RUN_ID}/{snapshot_rel}"
                frame_url_path = f"/runs/{RUN_ID}/live/frames/{case_id}/{final_frame}"
                assert snap_url_path in served, sorted(served)
                assert frame_url_path in served, sorted(served)
                disk_snap = hashlib.sha256((_REPLAY_SAMPLE_DIR / snapshot_rel).read_bytes()).hexdigest()
                disk_frame = hashlib.sha256(
                    (_REPLAY_SAMPLE_DIR / "live" / "frames" / case_id / final_frame).read_bytes()
                ).hexdigest()
                assert served[snap_url_path] == disk_snap
                assert served[frame_url_path] == disk_frame
                assert disk_snap != disk_frame

                sig = _t066_element_sig(page, case_id)
                assert sig is not None, (case_id, step)
                assert sig["variance"] > 10 and sig["colors"] >= 8, (case_id, step, sig)
                snap_url_sig = _t066_url_sig(page, f"{srv.base_url}{snap_url_path}")
                frame_url_sig = _t066_url_sig(page, f"{srv.base_url}{frame_url_path}")
                assert sig["hash"] == snap_url_sig["hash"], (case_id, step, sig, snap_url_sig)
                assert frame_url_sig["hash"] != snap_url_sig["hash"], (
                    f"{case_id} step {step}: frame and result snapshot content not distinguishable"
                )

                if action_text.startswith("在「"):
                    # Fill: focus frame feedback, no ripple at all, frame only
                    # appears after focus.
                    assert data["ripples"] == [], data["ripples"]
                    assert all(s["rippleCount"] == 0 for s in samples)
                    focus_visible = [e for e in data["focusEvents"] if e["visible"]]
                    assert focus_visible, f"{case_id} step {step}: focus feedback missing"
                    assert final_rows[0]["t"] >= min(e["t"] for e in focus_visible) - 20
                    assert snap_first >= final_rows[0]["t"]
                else:
                    # Click/save: result frames never precede the single ripple.
                    assert [r["step"] for r in data["ripples"]] == [str(step)], data["ripples"]
                    ripple_t = data["ripples"][0]["t"]
                    frame_first = min(s["t"] for s in frame_samples)
                    assert frame_first >= ripple_t - 5, (frame_first, ripple_t)
                    assert snap_first >= ripple_t

            try:
                for target in _T066_FILL_TARGETS:
                    run_target(target)
                run_target(_T066_SAVE_TARGET)
            finally:
                pause_if_playing()
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_t066_replay_seek_static_authority_snapshot_and_no_retrigger(browser):
    """T-066: static replay seek shows the authoritative observation snapshot
    at that moment (or the latest frame when the seeked time has no newer
    observation) and never starts a dwell timer or re-triggers feedback."""
    raw_events = _t066_events()
    obs_step2 = next(
        i for i, ev in enumerate(raw_events)
        if ev.get("type") == "observation" and ev.get("case_id") == "N-01" and (ev.get("data") or {}).get("step") == 2
    )
    frame_step2 = next(
        i for i, ev in enumerate(raw_events)
        if ev.get("type") == "frame" and (ev.get("data") or {}).get("path") == "live/frames/N-01/f-000004.jpg"
    )
    obs_step4 = next(
        i for i, ev in enumerate(raw_events)
        if ev.get("type") == "observation" and ev.get("case_id") == "N-01" and (ev.get("data") or {}).get("step") == 4
    )
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.sample_root = _REPLAY_SAMPLE_DIR
        srv.state.meta.update({"status": "completed", "source": "replay", "report_available": True})
        srv.state.set_events(raw_events, hold_open=False)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.add_init_script(_REPLAY_RIPPLE_OBSERVER_JS)
            page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
            expect(page.locator("#replay-badge")).to_be_visible()
            expect(page.locator(".window")).to_have_count(3)
            expect(page.locator("#replay-slider")).to_be_enabled()
            if page.locator("#btn-replay-toggle").inner_text() == "暂停":
                page.click("#btn-replay-toggle")
            page.evaluate("() => { window.__replayRipples = []; }")

            def seek(index: int) -> None:
                page.eval_on_selector(
                    "#replay-slider",
                    "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', {bubbles: true})); }",
                    index,
                )

            def n01_src() -> str:
                return page.locator('.window[data-case-id="N-01"] .frame-img').get_attribute("src") or ""

            # Seek right at the step-2 observation: authoritative snapshot immediately.
            seek(obs_step2)
            expect(page.locator('.window[data-case-id="N-01"] .frame-img')).to_have_attribute(
                "src", re.compile(r"evidence/N-01/step-0002\.png$")
            )
            page.wait_for_function("""() => {
                const img = document.querySelector('.window[data-case-id="N-01"] .frame-img');
                return !!(img && img.complete && img.naturalWidth === 1280);
            }""", polling=20, timeout=3000)

            # Seek to the step-2 frame before its observation: latest frame at
            # that time; no dwell timer may later swap it to the snapshot.
            seek(frame_step2)
            expect(page.locator('.window[data-case-id="N-01"] .frame-img')).to_have_attribute(
                "src", re.compile(r"live/frames/N-01/f-000004\.jpg$")
            )
            page.wait_for_function("""() => {
                const img = document.querySelector('.window[data-case-id="N-01"] .frame-img');
                return !!(img && img.complete && img.naturalWidth === 1280);
            }""", polling=20, timeout=3000)
            page.wait_for_timeout(800)
            assert n01_src().endswith("live/frames/N-01/f-000004.jpg"), n01_src()

            # Seek to N-01 step-4 observation: authoritative snapshot, stable, no timer.
            seek(obs_step4)
            expect(page.locator('.window[data-case-id="N-01"] .frame-img')).to_have_attribute(
                "src", re.compile(r"evidence/N-01/step-0004\.png$")
            )
            page.wait_for_timeout(800)
            assert n01_src().endswith("evidence/N-01/step-0004.png"), n01_src()

            # Static seek never synthesises ripples; bottom bar stays deduplicated (R10).
            assert page.evaluate("() => window.__replayRipples || []") == []
            assert page.locator("#user-switch .user-btn").count() == 3
            assert page.locator('#user-switch .user-btn[aria-pressed="true"]').count() <= 1
            assert page.locator("#mobile-strip .thumb").count() == 3
            assert errors == [], f"page errors: {errors}"


@requires_chrome
def test_live_t066_page_key_change_reveals_authority_snapshot_early(browser):
    """T-066 N-04: an open->open page-key change (url/viewport) must not keep
    the old activity frame for the full dwell; the authoritative snapshot
    replaces it as soon as it is preloaded."""
    base_ms = _epoch_ms(iso_at(0))
    events = [
        make_event(1, "run_started", {
            "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
            "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
            "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"}],
            "must_total": 1, "explore_total": 0,
        }, run_id=RUN_ID),
        make_event(2, "case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, case_id="A-01", run_id=RUN_ID),
        make_event(3, "status", {"state": "thinking", "label": "正在判断下一步"}, case_id="A-01", run_id=RUN_ID),
        make_event(4, "observation", _obs_data(0, "A-01"), case_id="A-01", run_id=RUN_ID),
    ]
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            img = page.locator('.window[data-case-id="A-01"] .frame-img')
            page.wait_for_function("""() => {
                const i = document.querySelector('.window[data-case-id="A-01"] .frame-img');
                return !!(i && i.complete && i.naturalWidth > 0);
            }""")
            dwell_ms = page.evaluate("() => window.__tjLiveTiming.MIN_ACTIVITY_DWELL_MS")
            assert 300 <= dwell_ms <= 700
            srv.state.push(make_event(5, "frame", _frame_data("A-01", 1, base_ms + 300, step=0),
                                      case_id="A-01", ts=iso_at(20), run_id=RUN_ID))
            expect(img).to_have_attribute("src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000001\.jpg"))
            page.wait_for_function("""() => {
                const i = document.querySelector('.window[data-case-id="A-01"] .frame-img');
                return !!(i && i.complete && i.naturalWidth > 0);
            }""")
            obs_changed = _obs_data(1, "A-01")
            obs_changed["url"] = "http://127.0.0.1:8765/other"
            obs_changed["title"] = "其他页面"
            page.evaluate("() => { window.__pkStart = performance.now(); }")
            srv.state.push(make_event(6, "observation", obs_changed, case_id="A-01", ts=iso_at(20.1), run_id=RUN_ID))
            page.wait_for_function("""() => {
                const i = document.querySelector('.window[data-case-id="A-01"] .frame-img');
                return !!(i && (i.getAttribute('src') || '').includes('evidence/A-01/step-0001.png'));
            }""", polling=10, timeout=3000)
            delta = page.evaluate("() => performance.now() - window.__pkStart")
            assert delta < dwell_ms, f"page-key change should reveal early, took {delta:.1f}ms"
            expect(img).to_have_attribute("data-frame-step", "1")
            assert errors == [], f"page errors: {errors}"


# ---------------- T-069 (T-030R3 R11): live mismatched-frame dimension guard

@requires_chrome
def test_live_t069_mismatched_frame_dimensions_rejected_keep_previous_picture(browser):
    """T-069: an activity frame whose intrinsic image dimensions clearly
    disagree with the expected viewport is rejected by the live page (previous
    picture and frame counters stay unchanged, badge stays 步骤快照 until a
    valid frame is displayed); valid 1280x800 frames still display before and
    after the rejected ones."""
    base_ms = _epoch_ms(iso_at(0))
    events: list[dict[str, Any]] = []
    seq = 0

    def add(etype: str, data: dict[str, Any] | None = None, case_id: str | None = None) -> None:
        nonlocal seq
        seq += 1
        events.append(make_event(seq, etype, data, case_id=case_id, ts=iso_at(seq * 0.3), run_id=RUN_ID))

    add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "创建一条笔记"}],
        "must_total": 1, "explore_total": 0,
    })
    add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "创建一条笔记", "priority": "P1", "title": "创建笔记"}, "A-01")
    add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01")
    add("observation", _obs_data(0, "A-01"), "A-01")
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            img = page.locator('.window[data-case-id="A-01"] .frame-img')
            win = page.locator('.window[data-case-id="A-01"]')
            page.wait_for_function("""() => {
                const i = document.querySelector('.window[data-case-id="A-01"] .frame-img');
                return !!(i && i.complete && i.naturalWidth === 1280);
            }""")
            expect(page.locator("#snapshot-badge")).to_have_text("步骤快照")
            snapshot_src = img.get_attribute("src")
            assert snapshot_src.endswith("evidence/A-01/step-0000.png")

            # 640x400 frame before any accepted frame: rejected, snapshot stays.
            srv.state.push(make_event(
                120, "frame", _frame_data("A-01", "small-000001.jpg", base_ms + 500, step=0),
                case_id="A-01", ts=iso_at(10), run_id=RUN_ID,
            ))
            page.wait_for_timeout(350)
            assert img.get_attribute("src") == snapshot_src
            assert (win.get_attribute("data-frame-count") or "") in ("", "0")
            expect(page.locator("#snapshot-badge")).to_have_text("步骤快照")

            # A valid 1280x800 frame still displays normally.
            srv.state.push(make_event(
                121, "frame", _frame_data("A-01", 1, base_ms + 1000, step=0),
                case_id="A-01", ts=iso_at(10.2), run_id=RUN_ID,
            ))
            expect(img).to_have_attribute("src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000001\.jpg"))
            expect(win).to_have_attribute("data-frame-count", "1")
            expect(page.locator("#snapshot-badge")).to_have_text("活动画面")
            page.wait_for_function("""() => {
                const i = document.querySelector('.window[data-case-id="A-01"] .frame-img');
                return !!(i && i.complete && i.naturalWidth === 1280 && i.naturalHeight === 800);
            }""")

            # Bad 640x400 frame after a displayed frame: rejected, current
            # valid picture and frame stats stay untouched (no blank flash).
            srv.state.push(make_event(
                122, "frame", _frame_data("A-01", "small-000002.jpg", base_ms + 1500, step=0),
                case_id="A-01", ts=iso_at(10.5), run_id=RUN_ID,
            ))
            page.wait_for_timeout(350)
            assert img.get_attribute("src") == f"/runs/{RUN_ID}/live/frames/A-01/f-000001.jpg"
            expect(win).to_have_attribute("data-frame-count", "1")
            expect(img).to_have_attribute("data-frame-ts", str(base_ms + 1000))
            expect(page.locator("#snapshot-badge")).to_have_text("活动画面")

            # A later valid frame still displays (rejected frame did not
            # advance the frame seq/capture watermark to block it).
            srv.state.push(make_event(
                123, "frame", _frame_data("A-01", 2, base_ms + 2000, step=0),
                case_id="A-01", ts=iso_at(10.8), run_id=RUN_ID,
            ))
            expect(img).to_have_attribute("src", re.compile(rf"/runs/{RUN_ID}/live/frames/A-01/f-000002\.jpg"))
            expect(win).to_have_attribute("data-frame-count", "2")
            expect(img).to_have_attribute("data-frame-ts", str(base_ms + 2000))
            assert errors == [], f"page errors: {errors}"
