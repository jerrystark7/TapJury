"""T-083 (T-080 v3) real-Chrome tests for web/live/**.

Covers the new visual system: identity palette, three pointer tiers with
double-outline arrows, name-tag avoidance + 700ms numeric-sign collapse,
short move-bound trails, single 320ms hit ring, focus frame hold/dim/corners,
the 6-second shared bottom timeline, 1440/1280/390 window geometry + swap,
window-header source/state/verdict controls, trace samples + past trails,
reduced-motion static mode, coordinate mapping across resize/zoom and the
mismatched-image guard.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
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
    reason="真实 Chrome 未安装（TAPJURY_CHROME_PATH 或 /Applications/Google Chrome.app），跳过 T-083 实况视觉测试",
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


def _bbox(locator: Any) -> dict[str, float]:
    box = locator.bounding_box()
    assert box is not None, "element has no bounding box"
    return box


def _box_shadow(locator: Any) -> str:
    return str(locator.evaluate("el => getComputedStyle(el).boxShadow"))


def _mapped(fit: dict[str, float], vp: tuple[int, int], point: tuple[float, float]) -> tuple[float, float]:
    return (
        fit["x"] + fit["width"] * point[0] / vp[0],
        fit["y"] + fit["height"] * point[1] / vp[1],
    )


def _close(actual: float, expected: float, tolerance: float = 2.0) -> None:
    assert abs(actual - expected) <= tolerance, f"expected {expected:.2f}, got {actual:.2f}"


def _overlap(a: dict[str, float], b: dict[str, float]) -> bool:
    return not (
        a["x"] + a["width"] <= b["x"] + 1
        or b["x"] + b["width"] <= a["x"] + 1
        or a["y"] + a["height"] <= b["y"] + 1
        or b["y"] + b["height"] <= a["y"] + 1
    )


def _rgb(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    return f"rgb({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)})"


def _rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    vals = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in vals]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    la, lb = _rel_luminance(a), _rel_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _obs(step: int, case_id: str, *, shot: str | None = None, app_state: str = "open") -> dict[str, Any]:
    if app_state == "closed":
        return {"step": step, "app_state": "closed", "url": "", "title": "", "screenshot": None, "viewport": None, "text": ""}
    return {
        "step": step,
        "app_state": "open",
        "url": "http://127.0.0.1:8765/",
        "title": "本地笔记",
        "screenshot": shot or f"evidence/{case_id}/step-{step:04d}.png",
        "viewport": {"width": 1280, "height": 800},
        "text": "本地笔记 保存 新建",
    }


def _users3() -> dict[str, Any]:
    return {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [
            {"user_id": "U1", "name": "小禾·新手", "color_index": 0},
            {"user_id": "U2", "name": "阿迅·高频用户", "color_index": 1},
            {"user_id": "U3", "name": "小岚·回访者", "color_index": 2},
        ],
        "cases": [
            {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建中文笔记", "priority": "P1", "scope": "must", "goal": "新建一条中文笔记"},
            {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·高频用户", "title": "快速连续编辑并切换", "priority": "P1", "scope": "must", "goal": "连续修改两条笔记"},
            {"case_id": "A-03", "user_id": "U3", "user_name": "小岚·回访者", "title": "修改后关闭重开", "priority": "P1", "scope": "must", "goal": "修改后关闭重开"},
        ],
        "must_total": 3,
        "explore_total": 0,
    }


def _users1() -> dict[str, Any]:
    return {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [
            {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建中文笔记", "priority": "P1", "scope": "must", "goal": "新建一条中文笔记"},
        ],
        "must_total": 1,
        "explore_total": 0,
    }


def _click_data(step: int, *, hit: tuple[float, float], box: tuple[float, float, float, float] | None = None,
                name: str = "保存", moves: list[list[float]] | None = None, radius: float | None = None) -> dict[str, Any]:
    box_dict = None
    if box is not None:
        box_dict = {"x": box[0], "y": box[1], "width": box[2], "height": box[3]}
        if radius is not None:
            box_dict["radius"] = radius
    data: dict[str, Any] = {
        "step": step, "type": "click", "ok": True, "error": None,
        "description": f"点击「{name}」",
        "target": {"id": "e1", "role": "button", "name": name},
        "hit": {"x": hit[0], "y": hit[1]}, "focus": None, "scroll": None,
        "element_box": box_dict,
    }
    if moves is not None:
        data["moves"] = moves
    return data


def _fill_data(step: int, *, focus: tuple[float, float], box: tuple[float, float, float, float] | None = None,
               name: str = "正文", moves: list[list[float]] | None = None, radius: float | None = None) -> dict[str, Any]:
    box_dict = None
    if box is not None:
        box_dict = {"x": box[0], "y": box[1], "width": box[2], "height": box[3]}
        if radius is not None:
            box_dict["radius"] = radius
    data: dict[str, Any] = {
        "step": step, "type": "fill", "ok": True, "error": None,
        "description": f"在「{name}」输入：内容",
        "target": {"id": "e2", "role": "textbox", "name": name},
        "hit": None, "focus": {"x": focus[0], "y": focus[1]}, "scroll": None,
        "element_box": box_dict,
    }
    if moves is not None:
        data["moves"] = moves
    return data


class Ev:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.seq = 0

    def add(self, etype: str, data: dict[str, Any] | None = None, case_id: str | None = None,
            ts: str | None = None, ts_ms: int | None = None,
            include_ts_ms: bool = True) -> dict[str, Any]:
        self.seq += 1
        ev = make_event(self.seq, etype, data, case_id=case_id, ts=ts, ts_ms=ts_ms,
                        include_ts_ms=include_ts_ms, run_id=RUN_ID)
        self.events.append(ev)
        return ev

    def push(self, srv: LiveStubServer, etype: str, data: dict[str, Any] | None = None,
             case_id: str | None = None, ts: str | None = None, ts_ms: int | None = None,
             include_ts_ms: bool = True) -> dict[str, Any]:
        self.seq += 1
        ev = make_event(self.seq, etype, data, case_id=case_id, ts=ts, ts_ms=ts_ms,
                        include_ts_ms=include_ts_ms, run_id=RUN_ID)
        srv.state.push(ev)
        return ev


def _base3(ev: Ev, *, status: str = "thinking") -> None:
    ev.add("run_started", _users3(), ts=iso_at(0))
    for cid, uid, name in (("A-01", "U1", "小禾·新手"), ("A-02", "U2", "阿迅·高频用户"), ("A-03", "U3", "小岚·回访者")):
        ev.add("case_started", {"case_id": cid, "user_id": uid, "user_name": name, "goal": "目标", "priority": "P1", "title": "任务"}, cid, ts=iso_at(0))
        ev.add("status", {"state": status, "label": "操作中" if status == "acting" else "正在判断下一步"}, cid, ts=iso_at(0))
        ev.add("observation", _obs(0, cid), cid, ts=iso_at(0))


def _epoch_ms(iso: str) -> int:
    return int(datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() * 1000)


def _wait_frame(page: Page, case_id: str, step: int | None = None, timeout: int = 4000) -> None:
    page.wait_for_function(
        """([cid, step]) => {
            const img = document.querySelector(`.window[data-case-id="${cid}"] .frame-img`);
            if (!img || !img.complete || !img.naturalWidth) return false;
            if (step === null) return true;
            return img.getAttribute('data-frame-step') === String(step);
        }""",
        arg=[case_id, step],
        polling=25,
        timeout=timeout,
    )


def _timeline_snapshot(page: Page) -> list[dict[str, Any]]:
    return page.evaluate("""() => [...document.querySelectorAll('#user-switch .user-btn')].map(b => {
        const tl = b.querySelector('.user-tl');
        const items = [...tl.querySelectorAll('.tl-seg, .tl-dot, .tl-tick')].map(e => ({
            cls: e.className, step: e.dataset.step || '', type: e.dataset.type || '',
            left: e.dataset.left || '', start: e.dataset.start || '', end: e.dataset.end || '',
            width: e.dataset.width || '', phase: e.dataset.phase || '',
        }));
        return {caseId: b.dataset.switchCase, mode: tl.dataset.mode, anchor: tl.dataset.anchor,
                count: tl.dataset.count, items};
    })""")


# ------------------------------------------------------------------ static / palette


def test_v3_identity_palette_and_contrast_unit():
    css = (LIVE_DIR / "live.css").read_text(encoding="utf-8")
    html = (LIVE_DIR / "live.html").read_text(encoding="utf-8")
    identities = [
        ("#2651FA", "#FFFFFF", "#2045F5"),
        ("#FF6B3D", "#24120A", "#BD3810"),
        ("#08C49B", "#06271F", "#00725A"),
        ("#7A48E5", "#FFFFFF", "#6537BF"),
        ("#F25298", "#22091C", "#9A2662"),
    ]
    for idx, (color, text, line) in enumerate(identities, start=1):
        assert _contrast(color, text) >= 4.5, (idx, "name contrast")
        assert _contrast("#FFFFFF", line) >= 3.0, (idx, "line contrast on white")
        assert f"var(--user-c{idx}, {color})" in css
        assert f"var(--user-c{idx}-text, {text})" in css
        assert f"var(--user-c{idx}-line, {line})" in css
    # the arrow's outer dark ink outline keeps its silhouette ≥ 3:1 on white
    assert _contrast("#FFFFFF", "#121C38") >= 7.0
    assert _contrast("#F7FAFF", "#121C38") >= 7.0
    assert _contrast("#FFFFFF", "#4C5A72") >= 4.5
    assert _contrast("#FFFFFF", "#5A6980") >= 4.5
    # New v3 palette fallbacks (T-080 §2.1)
    for token in ("#F7FAFF", "#121C38", "#4C5A72", "#5A6980", "#DAE2F0", "#697996", "#2045F5", "#087452", "#B42344", "#865000"):
        assert token in css, f"missing v3 palette token {token}"
    # Old identity values must be gone from the live stylesheet
    for old in ("#2455C3", "#A33E08", "#7340AC", "#006B62", "#A42157"):
        assert old not in css, f"old identity color {old} remains in live.css"
    assert 'id="stage-label"' in html
    assert 'id="runtime-detail"' in html
    # N-05: hover/pressed use the shared v3 token names (theme overrides work)
    assert "var(--action-hover, #1837D1)" in css
    assert "var(--action-pressed, #142B9F)" in css
    assert "var(--hover," not in css and "var(--pressed," not in css
    # N-06: ordinary windows carry no floating shadow
    assert "box-shadow: none;" in css
    # Runtime wording rules are present in JS
    js = (LIVE_DIR / "live.js").read_text(encoding="utf-8")
    for token in ("执行位置未记录", "模型模式未记录", "DeepSeek + Jev", "隔离云浏览器", "本地隔离 Chrome"):
        assert token in js


# ------------------------------------------------------------------ layout + swap


@requires_chrome
def test_v3_layout_geometry_1440_1280_and_user_swap(browser):
    ev = Ev()
    _base3(ev)
    ev.add("action", _click_data(1, hit=(500, 300), box=(460, 280, 80, 40)), "A-01", ts=iso_at(2))
    ev.add("action", _click_data(1, hit=(600, 320), box=(560, 300, 80, 40)), "A-02", ts=iso_at(2))
    ev.add("observation", _obs(1, "A-02"), "A-02", ts=iso_at(2))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            _wait_frame(page, "A-01")
            _wait_frame(page, "A-02", 1)
            expect(page.locator('.window[data-case-id="A-02"] .cursor')).to_be_visible()
            top = _bbox(page.locator(".top"))
            grid = _bbox(page.locator("#live-grid"))
            bar = _bbox(page.locator(".bottom-bar"))
            w1 = _bbox(page.locator('.window[data-case-id="A-01"]'))
            w2 = _bbox(page.locator('.window[data-case-id="A-02"]'))
            w3 = _bbox(page.locator('.window[data-case-id="A-03"]'))
            assert top["height"] == 68 and top["y"] == 0
            assert grid["x"] == 24 and grid["y"] == 84
            _close(grid["width"], 1392)
            assert bar["y"] == 836 and bar["height"] == 64
            assert w1["x"] == 24 and w1["y"] == 84
            _close(w1["width"], 862)
            _close(w2["x"], 902)
            _close(w2["width"], 514)
            _close(w2["y"], 84)
            _close(w2["x"] - (w1["x"] + w1["width"]), 16)
            _close(w3["y"] - (w2["y"] + w2["height"]), 12)
            _close(w3["width"], 514)
            # N-06: only the selected/focused window carries the 2px deep-blue
            # outer ring; ordinary live windows have no floating shadow.
            win1_loc = page.locator('.window[data-case-id="A-01"]')
            win2_loc = page.locator('.window[data-case-id="A-02"]')
            win3_loc = page.locator('.window[data-case-id="A-03"]')
            assert "is-selected" in (win1_loc.get_attribute("class") or "")
            assert "is-focused" not in (win1_loc.get_attribute("class") or "")
            ring1 = _box_shadow(win1_loc)
            assert _rgb("#2045F5") in ring1 and "0px 0px 0px 2px" in ring1, ring1
            assert "12px 32px" not in ring1, ring1
            assert _box_shadow(win2_loc) == "none", _box_shadow(win2_loc)
            assert _box_shadow(win3_loc) == "none", _box_shadow(win3_loc)
            head1 = _bbox(page.locator('.window[data-case-id="A-01"] .win-head'))
            _close(head1["height"], 36)
            stage1 = _bbox(page.locator('.window[data-case-id="A-01"] .stage'))
            _close(stage1["height"], 539, 3)
            _close(stage1["width"] / stage1["height"], 1.6, 0.03)
            foot1 = _bbox(page.locator('.window[data-case-id="A-01"] .win-foot'))
            assert foot1["height"] > 120, foot1
            head2 = _bbox(page.locator('.window[data-case-id="A-02"] .win-head'))
            _close(head2["height"], 36)
            fit2 = _bbox(page.locator('.window[data-case-id="A-02"] .frame-fit'))
            _close(fit2["width"], 514, 3)
            _close(fit2["height"], 321, 3)
            _close(fit2["width"] / fit2["height"], 1.6, 0.03)
            # right column windows are compact: header carries step/action, no footer
            assert not page.locator('.window[data-case-id="A-02"] .win-foot').is_visible()
            assert "第 1 步" in page.locator('.window[data-case-id="A-02"] .win-head').inner_text()
            # cursor A-02 maps to the right window's fit
            cur2 = _bbox(page.locator('.window[data-case-id="A-02"] .cursor'))
            ex, ey = _mapped(fit2, (1280, 800), (600, 320))
            _close(cur2["x"], ex, 2.5)
            _close(cur2["y"], ey, 2.5)
            assert errors == [], errors

        with open_page(browser, (1280, 800)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            _wait_frame(page, "A-01")
            _wait_frame(page, "A-02", 1)
            expect(page.locator('.window[data-case-id="A-02"] .cursor')).to_be_visible()
            top = _bbox(page.locator(".top"))
            grid = _bbox(page.locator("#live-grid"))
            bar = _bbox(page.locator(".bottom-bar"))
            w1 = _bbox(page.locator('.window[data-case-id="A-01"]'))
            w2 = _bbox(page.locator('.window[data-case-id="A-02"]'))
            w3 = _bbox(page.locator('.window[data-case-id="A-03"]'))
            assert top["height"] == 64 and top["y"] == 0
            assert grid["x"] == 20 and grid["y"] == 76
            _close(grid["width"], 1240)
            assert bar["y"] == 740 and bar["height"] == 60
            assert w1["x"] == 20 and w1["y"] == 76
            _close(w1["width"], 780)
            _close(w1["height"], 664)
            _close(w2["x"], 812)
            _close(w2["width"], 448)
            _close(w2["x"] - (w1["x"] + w1["width"]), 12)
            _close(w3["y"] - (w2["y"] + w2["height"]), 12)
            stage1 = _bbox(page.locator('.window[data-case-id="A-01"] .stage'))
            _close(stage1["height"], 488, 3)
            fit2 = _bbox(page.locator('.window[data-case-id="A-02"] .frame-fit'))
            _close(fit2["width"], 448, 3)
            _close(fit2["height"], 280, 3)
            # user-initiated swap: clicking the right window makes it the main
            # window once, keeping its frame/pointer and identity (no auto focus)
            before_src = page.locator('.window[data-case-id="A-02"] .frame-img').get_attribute("src")
            assert page.locator('.window[data-case-id="A-02"]').get_attribute("data-main") == "false"
            page.locator('.window[data-case-id="A-02"] .stage').click()
            expect(page.locator('.window[data-case-id="A-02"]')).to_have_attribute("data-main", "true")
            expect(page.locator('.window[data-case-id="A-01"]')).to_have_attribute("data-main", "false")
            assert "is-focused" not in (page.locator("#live-grid").get_attribute("class") or "")
            w2m = _bbox(page.locator('.window[data-case-id="A-02"]'))
            w1s = _bbox(page.locator('.window[data-case-id="A-01"]'))
            assert w2m["x"] == 20 and w2m["y"] == 76
            _close(w2m["width"], 780)
            _close(w1s["x"], 812)
            _close(w1s["width"], 448)
            # N-06: the ring follows the selected window after the swap.
            ring_w2 = _box_shadow(page.locator('.window[data-case-id="A-02"]'))
            assert _rgb("#2045F5") in ring_w2 and "0px 0px 0px 2px" in ring_w2, ring_w2
            assert _box_shadow(page.locator('.window[data-case-id="A-01"]')) == "none"
            assert page.locator('.window[data-case-id="A-02"] .frame-img').get_attribute("src") == before_src
            fit2m = _bbox(page.locator('.window[data-case-id="A-02"] .frame-fit'))
            cur2m = _bbox(page.locator('.window[data-case-id="A-02"] .cursor'))
            ex, ey = _mapped(fit2m, (1280, 800), (600, 320))
            _close(cur2m["x"], ex, 2.5)
            _close(cur2m["y"], ey, 2.5)
            # the former main window is now small and can swap back once
            page.locator('.window[data-case-id="A-01"] .stage').click()
            expect(page.locator('.window[data-case-id="A-01"]')).to_have_attribute("data-main", "true")
            _close(_bbox(page.locator('.window[data-case-id="A-01"]'))["width"], 780)
            assert errors == [], errors


@requires_chrome
def test_v3_single_and_two_window_layout(browser):
    two = Ev()
    two.add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}, {"user_id": "U2", "name": "阿迅·高频用户", "color_index": 1}],
        "cases": [
            {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g1"},
            {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·高频用户", "title": "编辑笔记", "priority": "P1", "scope": "must", "goal": "g2"},
        ],
        "must_total": 2, "explore_total": 0,
    }, ts=iso_at(0))
    for cid, uid, name in (("A-01", "U1", "小禾·新手"), ("A-02", "U2", "阿迅·高频用户")):
        two.add("case_started", {"case_id": cid, "user_id": uid, "user_name": name, "goal": "g", "priority": "P1", "title": "t"}, cid, ts=iso_at(0))
        two.add("observation", _obs(0, cid), cid, ts=iso_at(0))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(two.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(2)
            b1 = _bbox(page.locator('.window[data-case-id="A-01"]'))
            b2 = _bbox(page.locator('.window[data-case-id="A-02"]'))
            _close(b1["width"], b2["width"], 1.0)
            _close(b1["x"], 24)
            _close(b2["x"] + b2["width"], 1416)
            _close(b1["y"], 84)
            _close(b2["y"], 84)
            assert errors == [], errors
    single = Ev()
    single.add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g"}],
        "must_total": 1, "explore_total": 0,
    }, ts=iso_at(0))
    single.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
    single.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(0))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(single.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            b = _bbox(page.locator('.window[data-case-id="A-01"]'))
            _close(b["width"], 862)
            _close(b["x"], (1440 - 862) / 2)
            assert errors == [], errors


@requires_chrome
def test_v3_four_user_2x2_and_mobile_double_column(browser):
    users = [
        {"user_id": f"U{i}", "name": f"{n}·角色{i}", "color_index": i - 1}
        for i, n in enumerate(("小禾", "阿迅", "小岚", "阿简"), start=1)
    ]
    cases = [
        {"case_id": f"A-0{i}", "user_id": f"U{i}", "user_name": users[i - 1]["name"], "title": f"任务 {i}", "priority": "P1", "scope": "must", "goal": f"目标 {i}"}
        for i in range(1, 5)
    ]
    ev = Ev()
    ev.add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": users, "cases": cases, "must_total": 4, "explore_total": 0,
    }, ts=iso_at(0))
    for i in range(1, 5):
        cid = f"A-0{i}"
        ev.add("case_started", {"case_id": cid, "user_id": f"U{i}", "user_name": users[i - 1]["name"], "goal": "g", "priority": "P1", "title": "t"}, cid, ts=iso_at(0))
        ev.add("observation", _obs(0, cid), cid, ts=iso_at(0))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(4)
            _wait_frame(page, "A-01")
            boxes = [_bbox(page.locator(f'.window[data-case-id="A-0{i}"]')) for i in range(1, 5)]
            # 2x2 equal grid
            _close(boxes[0]["y"], boxes[1]["y"], 1.0)
            _close(boxes[2]["y"], boxes[3]["y"], 1.0)
            _close(boxes[0]["x"], boxes[2]["x"], 1.0)
            _close(boxes[1]["x"], boxes[3]["x"], 1.0)
            assert boxes[1]["x"] > boxes[0]["x"] + boxes[0]["width"] - 1
            assert boxes[2]["y"] > boxes[0]["y"] + boxes[0]["height"] - 1
            for b in boxes:
                _close(b["width"], boxes[0]["width"], 1.0)
                _close(b["height"], boxes[0]["height"], 1.0)
            assert errors == [], errors
        with open_page(browser, (390, 844)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(4)
            _wait_frame(page, "A-01")
            main = _bbox(page.locator('.window[data-case-id="A-01"]'))
            b2 = _bbox(page.locator('.window[data-case-id="A-02"]'))
            b3 = _bbox(page.locator('.window[data-case-id="A-03"]'))
            b4 = _bbox(page.locator('.window[data-case-id="A-04"]'))
            _close(main["width"], 358)
            _close(b2["width"], 174)
            _close(b3["width"], 174)
            _close(b2["y"], b3["y"], 1.0)
            assert b4["y"] > b2["y"] + b2["height"] - 1
            _close(b4["x"], b2["x"], 1.0)
            assert errors == [], errors


# ------------------------------------------------------------------ arrows / identity


@requires_chrome
def test_v3_identity_colors_double_outline_arrows_and_three_tiers(browser):
    identities = [
        ("#2651FA", "#FFFFFF", "#2045F5"),
        ("#FF6B3D", "#24120A", "#BD3810"),
        ("#08C49B", "#06271F", "#00725A"),
        ("#7A48E5", "#FFFFFF", "#6537BF"),
        ("#F25298", "#22091C", "#9A2662"),
    ]
    users5 = [
        {"user_id": f"U{i}", "name": f"{n}·角色{i}", "color_index": i - 1}
        for i, n in enumerate(("小禾", "阿迅", "小岚", "阿简", "安安"), start=1)
    ]
    cases5 = [
        {"case_id": f"A-0{i}", "user_id": f"U{i}", "user_name": users5[i - 1]["name"], "title": f"任务 {i}", "priority": "P1", "scope": "must", "goal": f"目标 {i}"}
        for i in range(1, 6)
    ]
    ev = Ev()
    ev.add("run_started", {"target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"}, "users": users5, "cases": cases5, "must_total": 5, "explore_total": 0}, ts=iso_at(0))
    for i in range(1, 6):
        cid = f"A-0{i}"
        ev.add("case_started", {"case_id": cid, "user_id": f"U{i}", "user_name": users5[i - 1]["name"], "goal": "g", "priority": "P1", "title": "t"}, cid, ts=iso_at(0))
        ev.add("status", {"state": "acting", "label": "操作中"}, cid, ts=iso_at(0))
        ev.add("observation", _obs(0, cid), cid, ts=iso_at(0))
        ev.add("action", _click_data(1, hit=(640, 400), box=(560, 376, 160, 48)), cid, ts=iso_at(2))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(5)
            _wait_frame(page, "A-01")
            # The initial click actions fire a 70ms press state; wait until all
            # five arrived and the press state ended so the loop below
            # deterministically reads the resting 110ms transition.
            page.wait_for_function(
                """() => {
                    const wins = [...document.querySelectorAll('.window')];
                    return wins.length === 5 && wins.every(w => {
                        const a = w.querySelector('.win-action');
                        return a && a.textContent === '点击「保存」';
                    }) && !document.querySelector('.window .cursor.is-press');
                }""",
                polling=15,
                timeout=3000,
            )
            for i, (color, text, line) in enumerate(identities, start=1):
                win = page.locator(f'.window[data-case-id="A-0{i}"]')
                vars_ = win.evaluate("el => { const s = getComputedStyle(el); return {c: s.getPropertyValue('--u-color').trim(), t: s.getPropertyValue('--u-text').trim(), l: s.getPropertyValue('--u-line').trim()}; }")
                assert vars_ == {"c": color, "t": text, "l": line}, (i, vars_)
                assert win.get_attribute("data-arrow-size") == "small"
                cursor = win.locator(".cursor")
                expect(cursor).to_be_visible()
                arrow_style = win.locator(".cursor-arrow").evaluate("el => { const s = getComputedStyle(el); return {w: s.width, h: s.height}; }")
                assert arrow_style == {"w": "22px", "h": "22px"}, (i, arrow_style)
                body_style = win.locator(".arrow-body").evaluate("el => { const s = getComputedStyle(el); return {fill: s.fill, sw: s.strokeWidth, stroke: s.stroke}; }")
                dark_style = win.locator(".arrow-dark").evaluate("el => { const s = getComputedStyle(el); return {fill: s.fill, sw: s.strokeWidth}; }")
                assert body_style["fill"] == _rgb(color), (i, body_style)
                assert body_style["stroke"] == "rgb(255, 255, 255)"
                assert body_style["sw"] == "3px"  # 1.5px white each side
                assert dark_style["sw"] == "5px"  # +1px dark ink each side
                assert dark_style["fill"] == "rgb(18, 28, 56)"
                tag_style = win.locator(".cursor-tag").evaluate("el => { const s = getComputedStyle(el); return {bg: s.backgroundColor, c: s.color, fs: s.fontSize, pad: s.padding}; }")
                assert tag_style["bg"] == _rgb(color) and tag_style["c"] == _rgb(text), (i, tag_style)
                assert tag_style["fs"] == "12px"
                assert "3px 7px" in tag_style["pad"]
                head_style = win.locator(".win-head").evaluate("""el => {
                    const name = el.querySelector('.win-name'), arrow = el.querySelector('.win-arrow'), badge = el.querySelector('.win-badge');
                    return {name: getComputedStyle(name).color, arrow: getComputedStyle(arrow).fill, badge: getComputedStyle(badge).color, badgeBg: getComputedStyle(badge).backgroundColor};
                }""")
                assert head_style["name"] == "rgb(18, 28, 56)"
                assert head_style["arrow"] == _rgb(line) and head_style["badge"] == _rgb(line)
                assert head_style["badgeBg"] == "rgba(0, 0, 0, 0)"
                # hotspot = arrow tip: cursor box left/top equals the mapped hit
                fit = _bbox(win.locator(".frame-fit"))
                cbox = _bbox(cursor)
                ex, ey = _mapped(fit, (1280, 800), (640, 400))
                _close(cbox["x"], ex, 2.5)
                _close(cbox["y"], ey, 2.5)
                assert cursor.evaluate("el => getComputedStyle(el).transformOrigin") == "0px 0px"
                assert cursor.evaluate("el => getComputedStyle(el).transitionDuration") == "0.11s"
            assert errors == [], errors

        # 3-user desktop: main 26px, right column 22px
        ev3 = Ev()
        _base3(ev3, status="acting")
        ev3.add("action", _click_data(1, hit=(640, 400), box=(560, 376, 160, 48)), "A-01", ts=iso_at(2))
        ev3.add("action", _click_data(1, hit=(640, 400), box=(560, 376, 160, 48)), "A-03", ts=iso_at(2))
        srv.state.set_events(ev3.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            _wait_frame(page, "A-01")
            main = page.locator('.window[data-case-id="A-01"]')
            small = page.locator('.window[data-case-id="A-03"]')
            assert main.get_attribute("data-arrow-size") == "big"
            assert small.get_attribute("data-arrow-size") == "small"
            assert main.locator(".cursor-arrow").evaluate("el => getComputedStyle(el).width") == "26px"
            assert main.locator(".cursor-arrow").evaluate("el => getComputedStyle(el).height") == "26px"
            assert main.locator(".cursor").evaluate("el => getComputedStyle(el).width") == "26px"
            assert small.locator(".cursor-arrow").evaluate("el => getComputedStyle(el).width") == "22px"
            assert main.locator(".arrow-body").evaluate("el => getComputedStyle(el).strokeWidth") == "4px"
            assert main.locator(".arrow-dark").evaluate("el => getComputedStyle(el).strokeWidth") == "6px"
            assert small.locator(".arrow-body").evaluate("el => getComputedStyle(el).strokeWidth") == "3px"
            assert small.locator(".arrow-dark").evaluate("el => getComputedStyle(el).strokeWidth") == "5px"
            filt = main.locator(".cursor-arrow").evaluate("el => getComputedStyle(el).filter")
            assert "2px 4px" in filt and "18, 28, 56" in filt, filt
            assert errors == [], errors

        # 390 mobile: main 22px, secondary 16px with name kept in the header
        evm = Ev()
        _base3(evm, status="acting")
        for cid, hit in (("A-01", (640, 400)), ("A-02", (640, 400)), ("A-03", (1100, 600))):
            evm.add("action", _click_data(1, hit=hit, box=(hit[0] - 40, hit[1] - 20, 80, 40)), cid, ts=iso_at(2))
        srv.state.set_events(evm.events, hold_open=True)
        with open_page(browser, (390, 844)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            _wait_frame(page, "A-01")
            main = page.locator('.window[data-case-id="A-01"]')
            mini2 = page.locator('.window[data-case-id="A-02"]')
            mini3 = page.locator('.window[data-case-id="A-03"]')
            assert main.get_attribute("data-arrow-size") == "small"
            assert mini2.get_attribute("data-arrow-size") == "mini"
            assert main.locator(".cursor-arrow").evaluate("el => getComputedStyle(el).width") == "22px"
            assert mini2.locator(".cursor-arrow").evaluate("el => getComputedStyle(el).width") == "16px"
            assert mini2.locator(".cursor").evaluate("el => getComputedStyle(el).width") == "16px"
            assert mini2.locator(".arrow-body").evaluate("el => getComputedStyle(el).strokeWidth") == "2px"
            assert mini2.locator(".arrow-dark").evaluate("el => getComputedStyle(el).strokeWidth") == "4px"
            expect(mini2.locator(".cursor")).to_be_visible()
            assert mini2.locator(".cursor-tag").evaluate("el => getComputedStyle(el).display") == "none"
            assert "阿迅" in mini2.locator(".win-name").inner_text()
            assert mini2.locator(".win-state").inner_text() == "操作中"
            # mini hit ring diameter is 20px (let the initial step-1 ring clear first)
            expect(mini2.locator(".ripple")).to_have_count(0, timeout=3000)
            evm.push(srv, "action", _click_data(2, hit=(500, 300), box=(460, 280, 80, 40)), "A-02", ts=iso_at(4))
            ripple = mini2.locator(".ripple")
            expect(ripple).to_have_count(1, timeout=3000)
            assert ripple.evaluate("el => getComputedStyle(el).width") == "20px"
            assert ripple.evaluate("el => getComputedStyle(el).borderTopColor") == _rgb("#BD3810")
            assert errors == [], errors


# ------------------------------------------------------------------ name tag


@requires_chrome
def test_v3_name_tag_avoidance_idle_collapse_and_header_fallback(browser):
    ev = Ev()
    ev.add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g"}],
        "must_total": 1, "explore_total": 0,
    }, ts=iso_at(0))
    ev.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
    ev.add("status", {"state": "acting", "label": "操作中"}, "A-01", ts=iso_at(0))
    ev.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(0))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            _wait_frame(page, "A-01")
            win = page.locator('.window[data-case-id="A-01"]')
            fit = _bbox(win.locator(".frame-fit"))
            scale = fit["width"] / 1280

            def wait_settled(cid: str) -> None:
                page.wait_for_function("""(cid) => {
                    const c = document.querySelector(`.window[data-case-id="${cid}"] .cursor`);
                    return c && !c.classList.contains('is-press') && getComputedStyle(c).transform === 'none';
                }""", arg=cid, polling=20, timeout=2000)

            def push_click(step: int, hit: tuple[float, float], box: tuple[float, float, float, float], name: str) -> None:
                ev.push(srv, "action", _click_data(step, hit=hit, box=box, name=name), "A-01", ts=iso_at(20 + step))
                expect(win.locator(".cursor")).to_be_visible()
                page.wait_for_function("""(name) => {
                    const w = document.querySelector('.window[data-case-id="A-01"]');
                    return w && w.querySelector('.win-action').textContent === `点击「${name}」`;
                }""", arg=name, polling=20, timeout=3000)
                wait_settled("A-01")

            # default bottom-right offset 14 / 16 (big tier), near-tl corner 2px
            push_click(1, (700, 300), (100, 100, 80, 40), "保存")
            cursor = _bbox(win.locator(".cursor"))
            tag = _bbox(win.locator(".cursor-tag"))
            _close(tag["x"] - cursor["x"], 14, 1.0)
            _close(tag["y"] - cursor["y"], 16, 1.0)
            tstyle = win.locator(".cursor-tag").evaluate("el => { const s = getComputedStyle(el); return {fs: s.fontSize, lh: s.lineHeight, pad: s.padding}; }")
            assert tstyle["fs"] == "13px" and tstyle["lh"] == "18px" and tstyle["pad"] == "3px 7px", tstyle
            cls = win.locator(".cursor").get_attribute("class") or ""
            assert "tag-left" not in cls and "tag-above" not in cls
            assert "near-tl" in (win.locator(".cursor-tag").get_attribute("class") or "")
            assert win.locator(".cursor-tag").evaluate("el => getComputedStyle(el).borderTopLeftRadius") == "2px"
            assert win.locator(".cursor-tag").evaluate("el => getComputedStyle(el).borderTopRightRadius") == "7px"

            # avoids the target box near the right/bottom edge; stays inside the
            # frame with a 6px margin (pushed above the box when all quadrants overlap)
            ev.push(srv, "action", _click_data(2, hit=(1240, 760), box=(1160, 730, 160, 60), name="下一步"), "A-01", ts=iso_at(30))
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .win-action').textContent === '点击「下一步」'""", polling=20)
            wait_settled("A-01")
            cls = win.locator(".cursor").get_attribute("class") or ""
            assert "tag-above" in cls, cls
            tag = _bbox(win.locator(".cursor-tag"))
            box2 = {
                "x": fit["x"] + 1160 * scale, "y": fit["y"] + 730 * scale,
                "width": 160 * scale, "height": 60 * scale,
            }
            assert not _overlap(tag, box2), (tag, box2)
            assert tag["x"] >= fit["x"] + 6 - 1
            assert tag["y"] >= fit["y"] + 6 - 1
            assert tag["x"] + tag["width"] <= fit["x"] + fit["width"] - 6 + 1
            assert tag["y"] + tag["height"] <= fit["y"] + fit["height"] - 6 + 1

            # 700ms idle collapse → same-color numeric sign; hover reveals full name
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .cursor').classList.contains('is-idle')""", polling=50, timeout=2500)
            tag_el = win.locator(".cursor-tag")
            sign_el = win.locator(".cursor-sign")
            page.wait_for_function("""() => parseFloat(getComputedStyle(document.querySelector('.window[data-case-id="A-01"] .cursor-tag')).opacity) <= 0.05""", polling=30, timeout=1500)
            px = tag_el.evaluate("el => getComputedStyle(el).opacity")
            assert float(px) <= 0.05
            assert sign_el.inner_text() == "01"
            assert "小禾" in (sign_el.get_attribute("title") or "")
            page.wait_for_function("""() => parseFloat(getComputedStyle(document.querySelector('.window[data-case-id="A-01"] .cursor-sign')).opacity) >= 0.95""", polling=30, timeout=1500)
            assert float(sign_el.evaluate("el => getComputedStyle(el).opacity")) >= 0.95
            assert sign_el.evaluate("el => getComputedStyle(el).backgroundColor") == _rgb("#2651FA")
            sign_el.hover()
            expect(win.locator(".cursor")).to_have_class(re.compile(r"is-peek"))
            page.wait_for_function("""() => parseFloat(getComputedStyle(document.querySelector('.window[data-case-id="A-01"] .cursor-tag')).opacity) > 0.9""", polling=30, timeout=2000)
            assert tag_el.inner_text() == "小禾"
            assert "01 小禾" in (tag_el.get_attribute("title") or "")
            page.mouse.move(5, 5)
            # new action resets idle and keeps the tag expanded with the arrow
            ev.push(srv, "action", _click_data(3, hit=(300, 300), box=(100, 100, 80, 40), name="新建"), "A-01", ts=iso_at(31))
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .win-action').textContent === '点击「新建」'""", polling=20)
            assert "is-idle" not in (win.locator(".cursor").get_attribute("class") or "")
            wait_settled("A-01")
            cur3 = win.locator(".cursor")
            assert "is-idle" not in (cur3.get_attribute("class") or "")
            cur_box = _bbox(cur3)
            tag3 = _bbox(win.locator(".cursor-tag"))
            assert tag3["x"] > cur_box["x"] - 1
            ex, ey = _mapped(fit, (1280, 800), (300, 300))
            _close(cur_box["x"], ex, 2.5)
            _close(cur_box["y"], ey, 2.5)
            assert errors == [], errors

        # narrow right windows use 10 / 12 offsets and flip left+above at the
        # bottom-right corner; an unplaceable tag stays in the header
        ev3 = Ev()
        _base3(ev3, status="acting")
        ev3.add("action", _click_data(1, hit=(700, 300), box=(100, 100, 80, 40), name="保存"), "A-02", ts=iso_at(2))
        srv.state.set_events(ev3.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            _wait_frame(page, "A-02")
            win2 = page.locator('.window[data-case-id="A-02"]')
            page.wait_for_function("""() => {
                const c = document.querySelector('.window[data-case-id="A-02"] .cursor');
                return c && !c.classList.contains('is-press') && getComputedStyle(c).transform === 'none';
            }""", polling=20, timeout=2000)
            cur2 = _bbox(win2.locator(".cursor"))
            tag2 = _bbox(win2.locator(".cursor-tag"))
            _close(tag2["x"] - cur2["x"], 10, 1.0)
            _close(tag2["y"] - cur2["y"], 12, 1.0)
            assert win2.locator(".cursor-tag").evaluate("el => getComputedStyle(el).fontSize") == "12px"
            assert win2.locator(".cursor-tag").evaluate("el => getComputedStyle(el).lineHeight") == "16px"
            ev3.push(srv, "action", _click_data(2, hit=(1240, 760), box=(1160, 730, 160, 60), name="下一步"), "A-02", ts=iso_at(4))
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-02"] .win-action').textContent === '点击「下一步」'""", polling=20)
            page.wait_for_function("""() => {
                const c = document.querySelector('.window[data-case-id="A-02"] .cursor');
                return c && !c.classList.contains('is-press') && getComputedStyle(c).transform === 'none';
            }""", polling=20, timeout=2000)
            cls2 = win2.locator(".cursor").get_attribute("class") or ""
            assert "tag-left" in cls2 and "tag-above" in cls2, cls2
            fit2 = _bbox(win2.locator(".frame-fit"))
            tag_c = _bbox(win2.locator(".cursor-tag"))
            assert tag_c["x"] >= fit2["x"] + 6 - 1 and tag_c["y"] >= fit2["y"] + 6 - 1
            assert tag_c["x"] + tag_c["width"] <= fit2["x"] + fit2["width"] - 6 + 1
            assert tag_c["y"] + tag_c["height"] <= fit2["y"] + fit2["height"] - 6 + 1
            ev3.push(srv, "action", _click_data(3, hit=(640, 400), box=(0, 0, 1280, 800), name="发布"), "A-02", ts=iso_at(5))
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-02"] .win-action').textContent === '点击「发布」'""", polling=20)
            cls3 = win2.locator(".cursor").get_attribute("class") or ""
            assert "tag-in-head" in cls3, cls3
            page.wait_for_function("""() => parseFloat(getComputedStyle(document.querySelector('.window[data-case-id="A-02"] .cursor-tag')).opacity) <= 0.05""", polling=30, timeout=1500)
            assert "阿迅" in win2.locator(".win-name").inner_text()
            assert errors == [], errors


# ------------------------------------------------------------------ short trail


@requires_chrome
def test_v3_short_trail_recent_moves_max_length_fade_and_no_cross_action(browser):
    ev = Ev()
    ev.add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g"}],
        "must_total": 1, "explore_total": 0,
    }, ts=iso_at(0))
    ev.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
    ev.add("status", {"state": "acting", "label": "操作中"}, "A-01", ts=iso_at(0))
    ev.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(0))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            _wait_frame(page, "A-01")
            win = page.locator('.window[data-case-id="A-01"]')
            fit = _bbox(win.locator(".frame-fit"))
            scale = fit["width"] / 1280
            # 19 samples every 50ms over 900ms along a diagonal path
            moves = [[100 + i * 40, 100 + i * 20, i * 50] for i in range(19)]
            ev.push(srv, "action", _click_data(1, hit=(820, 460), box=(780, 440, 80, 40), moves=moves, name="保存"), "A-01", ts=iso_at(5))
            page.wait_for_function("""() => {
                const p = document.querySelector('.window[data-case-id="A-01"] .trail-path');
                return !!(p && p.getAttribute('d') && p.dataset.points && parseFloat(p.dataset.lenPx) > 20);
            }""", polling=20, timeout=3000)
            mid = page.evaluate("""() => {
                const w = document.querySelector('.window[data-case-id="A-01"]');
                const p = w.querySelector('.trail-path');
                const svg = w.querySelector('.trail-svg');
                const cur = w.querySelector('.cursor').getBoundingClientRect();
                const fit = w.querySelector('.frame-fit').getBoundingClientRect();
                const nums = (p.getAttribute('d') || '').match(/-?\\d+\\.\\d+/g) || [];
                const pts = [];
                for (let i = 0; i + 1 < nums.length; i += 2) pts.push([parseFloat(nums[i]), parseFloat(nums[i + 1])]);
                return {
                    len: parseFloat(p.dataset.lenPx), max: p.dataset.maxPx, windowMs: p.dataset.windowMs,
                    points: parseInt(p.dataset.points, 10), opacity: parseFloat(getComputedStyle(svg).opacity),
                    hidden: svg.hasAttribute('hidden'), coords: pts,
                    tipX: cur.left - fit.left, tipY: cur.top - fit.top,
                };
            }""")
            assert mid["hidden"] is False
            assert mid["max"] == "80"
            assert mid["windowMs"] == "160"
            stops = page.evaluate("""() => ['head', 'mid', 'tail'].map(k => getComputedStyle(document.querySelector('.window[data-case-id="A-01"] .trail-stop-' + k)).stopOpacity)""")
            assert abs(float(stops[0]) - 0.46) <= 0.01 and abs(float(stops[1]) - 0.20) <= 0.01 and abs(float(stops[2]) - 0.0) <= 0.01, stops
            assert 20 <= mid["len"] <= 80.5, mid
            # 160ms window at 50ms sampling keeps only the last few samples
            assert 2 <= mid["points"] <= 6, mid
            assert mid["coords"], mid
            tail_x, tail_y = mid["coords"][0]
            # trail ends at the arrow tip and extends <= 80 CSS px behind it
            assert 0 <= mid["tipX"] - tail_x <= 85, (mid["tipX"], tail_x)
            assert 0 <= mid["tipY"] - tail_y <= 45, (mid["tipY"], tail_y)
            # route only follows the action's own samples (100..820 in x)
            head_x = max(p[0] for p in mid["coords"])
            assert head_x <= 900 * scale + 2, head_x
            # after arrival the tail fades linearly and clears within ~160ms
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .win-action').textContent === '点击「保存」'""", polling=20, timeout=3000)
            page.wait_for_function("""() => {
                const svg = document.querySelector('.window[data-case-id="A-01"] .trail-svg');
                const p = svg.querySelector('.trail-path');
                return svg.hasAttribute('hidden') && !p.getAttribute('d');
            }""", polling=30, timeout=1500)
            # a different action starts its own trail from its own moves only
            moves2 = [[120 + i * 12, 620 - i * 8, i * 50] for i in range(15)]
            ev.push(srv, "action", _click_data(2, hit=(288, 508), box=(250, 490, 80, 40), moves=moves2, name="下一步"), "A-01", ts=iso_at(8))
            page.wait_for_function("""() => {
                const p = document.querySelector('.window[data-case-id="A-01"] .trail-path');
                return !!(p && p.getAttribute('d') && p.dataset.points && parseFloat(p.dataset.lenPx) > 8);
            }""", polling=20, timeout=3000)
            coords2 = page.evaluate("""() => {
                const p = document.querySelector('.window[data-case-id="A-01"] .trail-path');
                const nums = (p.getAttribute('d') || '').match(/-?\\d+\\.\\d+/g) || [];
                return nums.map(parseFloat);
            }""")
            xs2 = coords2[0::2]
            ys2 = coords2[1::2]
            assert xs2 and max(xs2) < 360 * scale + 5, max(xs2)
            assert min(ys2) > 470 * scale, min(ys2)
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .trail-svg').hasAttribute('hidden')""", polling=30, timeout=2000)
            # old record without moves: static landing only, never a trail
            ev.push(srv, "action", _click_data(3, hit=(500, 300), box=(460, 280, 80, 40), name="旧样式"), "A-01", ts=iso_at(10))
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .win-action').textContent === '点击「旧样式」'""", polling=20)
            page.wait_for_timeout(120)
            assert page.evaluate("""() => {
                const svg = document.querySelector('.window[data-case-id="A-01"] .trail-svg');
                const p = svg.querySelector('.trail-path');
                return svg.hasAttribute('hidden') || !p.getAttribute('d');
            }""")
            assert errors == [], errors

        # small-tier window trail max is 52 CSS px
        ev3 = Ev()
        _base3(ev3, status="acting")
        srv.state.set_events(ev3.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            _wait_frame(page, "A-02")
            moves3 = [[100 + i * 50, 150 + i * 20, i * 60] for i in range(20)]
            ev3.push(srv, "action", _click_data(1, hit=(1050, 530), box=(1010, 500, 80, 40), moves=moves3), "A-02", ts=iso_at(5))
            page.wait_for_function("""() => {
                const p = document.querySelector('.window[data-case-id="A-02"] .trail-path');
                return !!(p && p.getAttribute('d') && p.dataset.points && parseFloat(p.dataset.lenPx) > 10);
            }""", polling=20, timeout=3000)
            data3 = page.evaluate("""() => {
                const p = document.querySelector('.window[data-case-id="A-02"] .trail-path');
                return {len: parseFloat(p.dataset.lenPx), max: p.dataset.maxPx};
            }""")
            assert data3["max"] == "52", data3
            assert data3["len"] <= 52.5, data3
            # tier custom properties are exposed for 80 / 52 / 28
            assert page.locator('.window[data-case-id="A-01"]').evaluate("el => getComputedStyle(el).getPropertyValue('--trail-max').trim()") == "80px"
            assert page.locator('.window[data-case-id="A-02"]').evaluate("el => getComputedStyle(el).getPropertyValue('--trail-max').trim()") == "52px"
            assert errors == [], errors


# ------------------------------------------------------------------ hit ring


@requires_chrome
def test_v3_hit_ring_once_style_timing_no_replay_and_reduced(browser):
    ev = Ev()
    _base3(ev, status="acting")
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            _wait_frame(page, "A-01")
            page.evaluate("""() => {
                window.__v3ripples = [];
                new MutationObserver((ms) => {
                    for (const m of ms) for (const n of m.addedNodes || []) {
                        if (n && n.nodeType === 1 && n.classList && n.classList.contains('ripple')) {
                            window.__v3ripples.push({step: n.dataset.step || '', case: (n.closest('.window') || {}).dataset ? n.closest('.window').dataset.caseId : ''});
                        }
                    }
                }).observe(document.querySelector('#live-grid'), {childList: true, subtree: true});
            }""")
            win = page.locator('.window[data-case-id="A-01"]')
            fit = _bbox(win.locator(".frame-fit"))
            page.evaluate("""() => {
                const cur = document.querySelector('.window[data-case-id="A-01"] .cursor');
                window.__v3press = [];
                new MutationObserver(() => {
                    const s = getComputedStyle(cur);
                    window.__v3press.push({press: cur.classList.contains('is-press'), dur: s.transitionDuration, origin: s.transformOrigin});
                }).observe(cur, {attributes: true, attributeFilter: ['class']});
            }""")
            ev.push(srv, "action", _click_data(1, hit=(640, 400), box=(560, 376, 160, 48)), "A-01", ts=iso_at(2))
            ripple = win.locator(".ripple")
            expect(ripple).to_have_count(1, timeout=3000)
            # pointer-down feedback: 70ms shrink to 92% around the hotspot, 110ms return
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .cursor').classList.contains('is-press')""", polling=10, timeout=2500)
            press_log = page.evaluate("() => window.__v3press")
            assert any(p["press"] and p["dur"] == "0.07s" and p["origin"] == "0px 0px" for p in press_log), press_log
            page.wait_for_function("""() => !document.querySelector('.window[data-case-id="A-01"] .cursor').classList.contains('is-press')""", polling=20, timeout=2000)
            assert page.locator('.window[data-case-id="A-01"] .cursor').evaluate("el => getComputedStyle(el).transitionDuration") == "0.11s"
            style = ripple.evaluate("""el => {
                const s = getComputedStyle(el);
                return {w: s.width, h: s.height, bw: s.borderTopWidth, bc: s.borderTopColor, bs: s.boxShadow,
                        dur: s.animationDuration, name: s.animationName, ease: s.animationTimingFunction};
            }""")
            assert style["w"] == "38px" and style["h"] == "38px", style
            assert style["bw"] == "2px" and style["bc"] == _rgb("#2045F5"), style
            assert "255, 255, 255" in style["bs"], style
            assert style["dur"] == "0.32s" and style["name"] == "lj-ripple", style
            assert style["ease"] == "cubic-bezier(0.16, 1, 0.3, 1)", style
            rbox = _bbox(ripple)
            ex, ey = _mapped(fit, (1280, 800), (640, 400))
            _close(rbox["x"] + rbox["width"] / 2, ex, 2.5)
            _close(rbox["y"] + rbox["height"] / 2, ey, 2.5)
            # same step duplicate, other users and re-renders never replay the ring
            ev.push(srv, "action", _click_data(1, hit=(640, 400), box=(560, 376, 160, 48)), "A-02", ts=iso_at(3))
            ev.push(srv, "action", _click_data(1, hit=(640, 400), box=(560, 376, 160, 48)), "A-01", ts=iso_at(3))
            ev.push(srv, "observation", _obs(1, "A-01"), "A-01", ts=iso_at(3))
            page.wait_for_timeout(500)
            assert page.evaluate("() => window.__v3ripples.filter(r => r.case === 'A-01' && r.step === '1').length") == 1
            expect(ripple).to_have_count(0, timeout=2500)
            # small-tier ring is 30px on the right column window
            win3 = page.locator('.window[data-case-id="A-03"]')
            ev.push(srv, "action", _click_data(1, hit=(500, 300), box=(460, 280, 80, 40)), "A-03", ts=iso_at(4))
            r3 = win3.locator(".ripple")
            expect(r3).to_have_count(1, timeout=3000)
            assert r3.evaluate("el => getComputedStyle(el).width") == "30px"
            assert r3.evaluate("el => getComputedStyle(el).borderTopColor") == _rgb("#00725A")
            # reduced motion: static hit ring (no expansion animation)
            page.click("#btn-motion")
            ev.push(srv, "action", _click_data(5, hit=(300, 300), box=(260, 280, 80, 40)), "A-01", ts=iso_at(6))
            r5 = win.locator('.ripple[data-step="5"]')
            expect(r5).to_have_count(1, timeout=3000)
            rs = r5.evaluate("el => { const s = getComputedStyle(el); return {name: s.animationName, opacity: s.opacity, w: s.width}; }")
            assert rs["name"] == "none", rs
            assert abs(float(rs["opacity"]) - 0.84) <= 0.03, rs
            assert rs["w"] == "38px", rs
            assert errors == [], errors


# ------------------------------------------------------------------ focus frame


@requires_chrome
def test_v3_focus_frame_expand_hold_dim_corners_and_reduced(browser):
    ev = Ev()
    ev.add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g"}],
        "must_total": 1, "explore_total": 0,
    }, ts=iso_at(0))
    ev.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
    ev.add("status", {"state": "acting", "label": "操作中"}, "A-01", ts=iso_at(0))
    ev.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(0))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            _wait_frame(page, "A-01")
            win = page.locator('.window[data-case-id="A-01"]')
            fit = _bbox(win.locator(".frame-fit"))
            ev.push(srv, "action", _fill_data(1, focus=(320, 240), box=(200, 200, 240, 80), radius=6), "A-01", ts=iso_at(2))
            fbox_el = win.locator(".focus-box")
            expect(fbox_el).to_be_visible()
            fbox = _bbox(fbox_el)
            ex, ey = _mapped(fit, (1280, 800), (197, 197))
            _close(fbox["x"], ex, 2.0)
            _close(fbox["y"], ey, 2.0)
            _close(fbox["width"], fit["width"] * 246 / 1280, 2.0)
            _close(fbox["height"], fit["height"] * 86 / 800, 2.0)
            fstyle = fbox_el.evaluate("""el => { const s = getComputedStyle(el); return {
                bw: s.borderTopWidth, bc: s.borderTopColor, bs: s.boxShadow, radius: s.borderTopLeftRadius,
                name: s.animationName, dur: s.animationDuration, expand: el.dataset.expandPx}; }""")
            assert fstyle["bw"] == "2px" and fstyle["bc"] == _rgb("#2045F5"), fstyle
            assert "255, 255, 255" in fstyle["bs"], fstyle
            assert fstyle["radius"] == "9px" and fstyle["expand"] == "3", fstyle
            assert fstyle["name"] == "lj-focus-in" and fstyle["dur"] == "0.1s", fstyle
            # 100ms enter + 420ms hold, then fades to 45%
            assert "is-dim" not in (fbox_el.get_attribute("class") or "")
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .focus-box').classList.contains('is-dim')""", polling=40, timeout=2500)
            page.wait_for_timeout(260)
            assert abs(float(fbox_el.evaluate("el => getComputedStyle(el).opacity")) - 0.45) <= 0.06
            # a new non-fill action clears the focus frame immediately
            ev.push(srv, "action", _click_data(2, hit=(700, 300), box=(660, 280, 80, 40)), "A-01", ts=iso_at(4))
            expect(fbox_el).to_be_hidden()
            expect(win.locator(".focus-corners")).to_be_hidden()
            # focus point only → short corner marks (no box)
            ev.push(srv, "action", _fill_data(3, focus=(420, 300), box=None), "A-01", ts=iso_at(5))
            expect(fbox_el).to_be_hidden()
            corners = win.locator(".focus-corners")
            expect(corners).to_be_visible()
            assert corners.locator("i").count() == 4
            cbox = _bbox(corners)
            fx, fy = _mapped(fit, (1280, 800), (420, 300))
            _close(cbox["x"] + cbox["width"] / 2, fx, 2.5)
            _close(cbox["y"] + cbox["height"] / 2, fy, 2.5)
            # reduced motion: focal frame stays static (no dim, no animation)
            page.click("#btn-motion")
            ev.push(srv, "action", _fill_data(4, focus=(320, 240), box=(200, 200, 240, 80), radius=12), "A-01", ts=iso_at(6))
            expect(fbox_el).to_be_visible()
            # target radius 12 + 3 caps at 10px
            assert fbox_el.evaluate("el => getComputedStyle(el).borderTopLeftRadius") == "10px"
            page.wait_for_timeout(850)
            rstyle = fbox_el.evaluate("el => { const s = getComputedStyle(el); return {opacity: s.opacity, name: s.animationName, dim: el.classList.contains('is-dim')}; }")
            assert rstyle["name"] == "none" and rstyle["dim"] is False, rstyle
            assert abs(float(rstyle["opacity"]) - 1.0) <= 0.02, rstyle
            assert errors == [], errors


# ------------------------------------------------------------------ 6s timeline


@requires_chrome
def test_v3_bottom_bar_six_second_timeline_shared_scale_and_replay(browser):
    ev = Ev()
    _base3(ev, status="thinking")
    # anchor will be +10s; window = [+4s, +10s]
    ev.add("action", _click_data(1, hit=(300, 200), box=(260, 180, 80, 40)), "A-01", ts=iso_at(2))
    ev.add("observation", _obs(1, "A-01"), "A-01", ts=iso_at(2))
    ev.add("action", _fill_data(2, focus=(320, 240), box=(200, 200, 240, 80), moves=[[300, 220, 0], [320, 240, 400]]), "A-01", ts=iso_at(5))
    ev.add("observation", _obs(2, "A-01"), "A-01", ts=iso_at(5))
    ev.add("action", _click_data(1, hit=(400, 300), box=(360, 280, 80, 40)), "A-03", ts=iso_at(2))
    ev.add("action", _click_data(1, hit=(500, 300), box=(460, 280, 80, 40)), "A-02", ts=iso_at(10))
    ev.add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01", ts=iso_at(10))

    def tl_snapshot(page: Page) -> list[dict[str, Any]]:
        return page.evaluate("""() => [...document.querySelectorAll('#user-switch .user-btn')].map(b => {
            const tl = b.querySelector('.user-tl');
            const items = [...tl.querySelectorAll('.tl-seg, .tl-dot, .tl-tick')].map(e => ({
                cls: e.className, step: e.dataset.step || '', type: e.dataset.type || '',
                left: e.dataset.left || '', width: e.dataset.width || '', phase: e.dataset.phase || '',
            }));
            return {caseId: b.dataset.switchCase, label: b.textContent.trim(), width: tl.getBoundingClientRect().width,
                    mode: tl.dataset.mode, anchor: tl.dataset.anchor, count: tl.dataset.count, items};
        })""")

    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            _wait_frame(page, "A-01")
            _wait_frame(page, "A-02")
            base = _epoch_ms(iso_at(0))
            page.wait_for_function(
                """(expected) => {
                    const tl = document.querySelector('#user-switch .user-btn .user-tl');
                    return !!(tl && tl.dataset.anchor === String(expected));
                }""",
                arg=base + 10000,
                polling=30,
                timeout=3000,
            )
            snap = tl_snapshot(page)
            assert [s["caseId"] for s in snap] == ["A-01", "A-02", "A-03"]
            assert [s["label"] for s in snap] == ["01 小禾", "02 阿迅", "03 小岚"]
            for s in snap:
                _close(s["width"], 96, 0.5)
            assert all(s["mode"] == "time" for s in snap)
            anchors = {s["anchor"] for s in snap}
            assert len(anchors) == 1, anchors  # one shared vertical time scale
            assert int(next(iter(anchors))) == base + 10000
            by_case = {s["caseId"]: s for s in snap}
            # U1: only the fill (5.0s, 400ms moves span) is inside [4s, 10s]:
            # segment 10% → 16.67%, tick at 16.67%; click at 2s excluded
            u1 = by_case["A-01"]["items"]
            assert [i["cls"] for i in u1] == ["tl-seg", "tl-tick"], u1
            assert u1[0]["step"] == "2" and abs(float(u1[0]["left"]) - 10.0) <= 0.05
            assert abs(float(u1[0]["width"]) - (400 / 6000 * 100)) <= 0.05
            assert u1[1]["step"] == "2" and abs(float(u1[1]["left"]) - (1000 / 6000 * 100)) <= 0.05
            assert all(i["step"] != "1" for i in u1)
            # U2: click at +10s = right edge dot
            u2 = by_case["A-02"]["items"]
            assert len(u2) == 1 and u2[0]["cls"] == "tl-dot" and u2[0]["step"] == "1"
            assert abs(float(u2[0]["left"]) - 100.0) <= 0.05
            # U3: only an action at +2s → blank inside the 6s window
            assert by_case["A-03"]["items"] == [] and by_case["A-03"]["count"] == "0"
            # adding many extra events at the same timestamps never changes geometry
            for k in range(10):
                ev.push(srv, "status", {"state": "thinking", "label": f"等待 {k}"}, "A-01", ts=iso_at(10))
                ev.push(srv, "observation", _obs(2, "A-01"), "A-01", ts=iso_at(10))
                ev.push(srv, "status", {"state": "thinking", "label": f"等待 {k}"}, "A-02", ts=iso_at(10))
            page.wait_for_timeout(350)
            snap2 = tl_snapshot(page)
            by2 = {s["caseId"]: s for s in snap2}
            assert [(i["cls"], i["step"], i["left"], i["width"]) for i in by2["A-01"]["items"]] == \
                   [(i["cls"], i["step"], i["left"], i["width"]) for i in by_case["A-01"]["items"]]
            assert [(i["cls"], i["step"], i["left"]) for i in by2["A-02"]["items"]] == \
                   [(i["cls"], i["step"], i["left"]) for i in by_case["A-02"]["items"]]
            # the right edge follows the latest displayed live moment: +16s → window [+10s, +16s]
            ev.push(srv, "status", {"state": "thinking", "label": "正在判断下一步"}, "A-01", ts=iso_at(16))
            page.wait_for_function("""() => document.querySelector('#user-switch .user-btn .user-tl').dataset.anchor === String(Date.parse('2026-12-22T10:00:16Z'))""", polling=30, timeout=3000)
            snap3 = tl_snapshot(page)
            by3 = {s["caseId"]: s for s in snap3}
            # U1's actions are at +2s / +5s, both now older than 6s → blank
            assert by3["A-01"]["items"] == [] and by3["A-01"]["count"] == "0"
            # A-02's +10s click sits exactly on the left edge of the [+10s, +16s] window
            assert abs(float(by3["A-02"]["items"][0]["left"]) - 0.0) <= 0.05
            assert errors == [], errors

        # missing comparable time: only the latest step is listed at the right edge
        evm = Ev()
        evm.add("run_started", {
            "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
            "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}, {"user_id": "U2", "name": "阿迅·高频用户", "color_index": 1}],
            "cases": [
                {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g"},
                {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·高频用户", "title": "编辑笔记", "priority": "P1", "scope": "must", "goal": "g"},
            ],
            "must_total": 2, "explore_total": 0,
        }, ts=iso_at(0))
        for cid, uid, name in (("A-01", "U1", "小禾·新手"), ("A-02", "U2", "阿迅·高频用户")):
            evm.add("case_started", {"case_id": cid, "user_id": uid, "user_name": name, "goal": "g", "priority": "P1", "title": "t"}, cid, ts="not-a-time")
            evm.add("observation", _obs(0, cid), cid, ts="not-a-time")
        evm.add("action", _click_data(1, hit=(300, 200), box=(260, 180, 80, 40)), "A-01", ts="not-a-time")
        evm.add("action", _click_data(2, hit=(400, 200), box=(360, 180, 80, 40)), "A-01", ts="not-a-time")
        evm.add("action", _click_data(1, hit=(500, 300), box=(460, 280, 80, 40)), "A-02", ts=iso_at(2))
        srv.state.set_events(evm.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(2)
            _wait_frame(page, "A-01")
            snap = tl_snapshot(page)
            by = {s["caseId"]: s for s in snap}
            assert by["A-01"]["mode"] == "latest"
            assert len(by["A-01"]["items"]) == 1, by["A-01"]["items"]
            assert by["A-01"]["items"][0]["step"] == "2" and by["A-01"]["items"][0]["phase"] == "latest"
            assert by["A-02"]["mode"] == "time"
            assert abs(float(by["A-02"]["items"][0]["left"]) - 100.0) <= 0.05
            assert errors == [], errors

        # replay: the right edge is the current replay time; old actions slide out
        evr = Ev()
        evr.add("run_started", {
            "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
            "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
            "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g"}],
            "must_total": 1, "explore_total": 0,
        }, ts=iso_at(0))
        evr.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
        evr.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(0))
        evr.add("action", _click_data(1, hit=(300, 200), box=(260, 180, 80, 40)), "A-01", ts=iso_at(2))
        evr.add("observation", _obs(1, "A-01"), "A-01", ts=iso_at(2))
        evr.add("action", _fill_data(2, focus=(320, 240), box=(200, 200, 240, 80), moves=[[300, 220, 0], [320, 240, 400]]), "A-01", ts=iso_at(5))
        evr.add("observation", _obs(2, "A-01"), "A-01", ts=iso_at(6))
        evr.add("verdict", {"case_id": "A-01", "result": "PASS", "reason": "内容一致", "issue": None, "missing": []}, "A-01", ts=iso_at(10))
        evr.add("run_finished", {"status": "completed"}, None, ts=iso_at(10))
        idx_obs6 = 6  # 0-based index of observation step 2 at +6s in evr.events
        assert evr.events[idx_obs6]["type"] == "observation" and evr.events[idx_obs6]["ts"] == iso_at(6)
        srv.state.meta.update({"status": "completed", "source": "replay", "report_available": True})
        srv.state.set_events(evr.events, hold_open=False)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
            expect(page.locator(".window")).to_have_count(1)
            expect(page.locator("#replay-slider")).to_be_enabled()
            if page.locator("#btn-replay-toggle").inner_text() == "暂停":
                page.click("#btn-replay-toggle")

            def seek(index: int) -> None:
                page.eval_on_selector(
                    "#replay-slider",
                    "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', {bubbles: true})); }",
                    index,
                )

            # index 0 = queued: waiting-slot only (task name + 等待空位)
            seek(0)
            win = page.locator('.window[data-case-id="A-01"]')
            expect(win.locator(".win-state")).to_have_text("等待空位")
            assert "is-queued" in (win.get_attribute("class") or "")
            expect(win.locator(".stage-empty-main")).to_have_text("等待空位")
            assert "创建笔记" in win.locator(".win-goal").inner_text()
            assert win.locator(".cursor").count() == 1 and not win.locator(".cursor").is_visible()
            assert not win.locator(".win-source").is_visible()
            assert not win.locator(".win-foot").is_visible()
            assert errors == [], errors
            # seek to +6s: window [0, 6] → click 2s at 33.33%, fill seg 76.67→83.33%
            seek(idx_obs6)
            snap = tl_snapshot(page)
            u1 = snap[0]
            assert u1["anchor"] == str(base + 6000), u1
            items = u1["items"]
            assert [i["cls"] for i in items] == ["tl-dot", "tl-seg", "tl-tick"], items
            assert abs(float(items[0]["left"]) - (2 / 6 * 100)) <= 0.05
            assert abs(float(items[1]["left"]) - ((4.6) / 6 * 100)) <= 0.05
            assert abs(float(items[1]["width"]) - (0.4 / 6 * 100)) <= 0.05
            assert abs(float(items[2]["left"]) - (5 / 6 * 100)) <= 0.05
            # drag-seek stays static: landing marker at the real point, no trail, no replayed rings
            win = page.locator('.window[data-case-id="A-01"]')
            expect(win.locator(".cursor")).to_be_visible()
            expect(win.locator(".ripple")).to_have_count(0)
            assert win.locator(".trail-svg").is_hidden()
            assert (win.locator(".trail-path").get_attribute("d") or "") == ""
            seek_fit = _bbox(win.locator(".frame-fit"))
            seek_cur = _bbox(win.locator(".cursor"))
            exf, eyf = _mapped(seek_fit, (1280, 800), (320, 240))
            _close(seek_cur["x"], exf, 2.5)
            _close(seek_cur["y"], eyf, 2.5)
            page.wait_for_timeout(450)
            expect(win.locator(".ripple")).to_have_count(0)
            assert win.locator(".trail-svg").is_hidden()
            # seek to end (+10s): window [4, 10] → old click slides out, fill remains
            seek(len(evr.events) - 1)
            snap_end = tl_snapshot(page)
            items_end = snap_end[0]["items"]
            assert [i["cls"] for i in items_end] == ["tl-seg", "tl-tick"], items_end
            assert abs(float(items_end[0]["left"]) - 10.0) <= 0.05
            assert abs(float(items_end[1]["left"]) - (1000 / 6000 * 100)) <= 0.05
            assert errors == [], errors


# ------------------------------------------------- T-086 B-01/N-03: millisecond timeline


@requires_chrome
def test_v3_timeline_real_sample_ms_anchor_and_action_segments(browser):
    """T-085 B-01: the real fixed sample carries whole-second `ts` plus
    millisecond `ts_ms`. Seeking to index 51 (seq 52 status, ts_ms
    1797943142332) must anchor the shared 6s window at that exact millisecond
    and place N-03 step1-4, N-01 step1 and N-02 step1 within 0.5pp of the real
    millisecond truth (review values 19.25-22.22%, 36.12-39.45%, 52.63%,
    72.47%, 20.45-23.88%, 74.97-77.80%; old code used 13.70-16.67% etc.)."""
    sample_root = REPO_ROOT / "samples" / "replay-demo"
    raw_events = [
        json.loads(line)
        for line in (sample_root / "live" / "events.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert raw_events[51]["type"] == "status" and raw_events[51]["seq"] == 52
    anchor = int(raw_events[51]["ts_ms"])
    assert anchor == 1797943142332
    window_start = anchor - 6000

    def expected_span(case_id: str, step: int) -> tuple[float, float]:
        ev = next(
            e for e in raw_events
            if e.get("type") == "action" and e.get("case_id") == case_id and (e.get("data") or {}).get("step") == step
        )
        moves = (ev.get("data") or {}).get("moves") or []
        span = (moves[-1][2] - moves[0][2]) if len(moves) >= 2 else 0
        end_ms = int(ev["ts_ms"])
        start_ms = end_ms - span if span > 0 else end_ms
        return (
            (start_ms - window_start) / 6000 * 100,
            (end_ms - window_start) / 6000 * 100,
        )

    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.sample_root = sample_root
        srv.state.meta.update({"status": "completed", "source": "replay", "report_available": True})
        srv.state.set_events(raw_events, hold_open=False)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
            expect(page.locator("#replay-badge")).to_be_visible()
            expect(page.locator(".window")).to_have_count(3)
            expect(page.locator("#replay-slider")).to_be_enabled()
            if page.locator("#btn-replay-toggle").inner_text() == "暂停":
                page.click("#btn-replay-toggle")
            page.eval_on_selector(
                "#replay-slider",
                "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', {bubbles: true})); }",
                51,
            )
            page.wait_for_function(
                """(expected) => document.querySelector('#user-switch .user-btn .user-tl').dataset.anchor === String(expected)""",
                arg=anchor,
                polling=30,
                timeout=3000,
            )
            snap = {s["caseId"]: s for s in _timeline_snapshot(page)}
            assert set(snap) == {"N-01", "N-02", "N-03"}
            for s in snap.values():
                assert s["mode"] == "time", s
                assert s["anchor"] == str(anchor), s

            def item(case_id: str, cls: str, step: int) -> dict[str, Any]:
                matches = [i for i in snap[case_id]["items"] if i["cls"] == cls and i["step"] == str(step)]
                assert len(matches) == 1, (case_id, cls, step, snap[case_id]["items"])
                return matches[0]

            def check_seg(case_id: str, step: int, review_start: float, review_end: float) -> None:
                true_start, true_end = expected_span(case_id, step)
                assert abs(true_start - review_start) <= 0.5, (case_id, step, true_start, review_start)
                assert abs(true_end - review_end) <= 0.5, (case_id, step, true_end, review_end)
                seg = item(case_id, "tl-seg", step)
                assert abs(float(seg["left"]) - true_start) <= 0.05, (case_id, step, seg, true_start)
                assert abs(float(seg["end"]) - true_end) <= 0.05, (case_id, step, seg, true_end)
                assert abs(float(seg["width"]) - (true_end - true_start)) <= 0.05, (case_id, step, seg)
                marker_cls = "tl-tick" if seg["type"] == "fill" else "tl-dot"
                marker = item(case_id, marker_cls, step)
                assert abs(float(marker["left"]) - true_end) <= 0.05, (case_id, step, marker, true_end)

            def check_marker(case_id: str, step: int, review_left: float, expected_type: str) -> None:
                true_start, true_end = expected_span(case_id, step)
                assert abs(true_start - review_left) <= 0.05, (case_id, step, true_start, review_left)
                dot = item(case_id, "tl-dot", step)
                assert dot["type"] == expected_type, (case_id, step, dot)
                assert abs(float(dot["left"]) - true_end) <= 0.05, (case_id, step, dot, true_end)
                assert abs(float(dot["left"]) - review_left) <= 0.5, (case_id, step, dot, review_left)

            # Review-listed truth positions on the shared anchor 1797943142332.
            check_seg("N-03", 1, 19.25, 22.22)   # fill
            check_seg("N-03", 2, 36.12, 39.45)   # click
            check_marker("N-03", 3, 52.63, "close_app")
            check_marker("N-03", 4, 72.47, "open_app")
            check_seg("N-01", 1, 20.45, 23.88)   # click
            check_seg("N-02", 1, 74.97, 77.80)   # fill

            # Same-second actions are no longer collapsed: N-03 open (72.47%)
            # is distinct from N-01's fills (62.77% / 80.55%), and the latest
            # action sits at the right edge (100%).
            n03_open = float(item("N-03", "tl-dot", 4)["left"])
            n01_step2_end = float(item("N-01", "tl-tick", 2)["left"])
            n01_step3_end = float(item("N-01", "tl-tick", 3)["left"])
            n01_step4_end = float(item("N-01", "tl-dot", 4)["left"])
            assert abs(n03_open - n01_step2_end) > 5.0, (n03_open, n01_step2_end)
            assert abs(n03_open - n01_step3_end) > 5.0, (n03_open, n01_step3_end)
            assert abs(n01_step4_end - 100.0) <= 0.05, n01_step4_end
            # Trace frame offsets use the millisecond run_started + frame capture
            # ts_ms (1797943136279 - 1797943132841 = 3438ms → +3.44s), not the
            # truncated whole-second run ts (+4.28s).
            page.locator('.window[data-case-id="N-01"] .win-trace').click()
            drawer = page.locator("#trace-drawer")
            expect(drawer).to_be_visible()
            trace_text = drawer.inner_text()
            assert "活动帧 #1 · 采集 +3.44s · 间隔 0ms" in trace_text, trace_text[:600]
            assert "活动帧 #2 · 采集 +4.74s · 间隔 1300ms" in trace_text, trace_text[:600]
            page.click("#btn-trace-close")
            assert errors == [], errors


@requires_chrome
def test_v3_timeline_live_anchor_monotonic_and_rejects_stale_events(browser):
    """T-085 B-01/N-03: live events advance the anchor using ms `ts_ms`; a
    rejected stale frame/observation/action never moves it (not even forward),
    and an accepted older event never rolls it back."""
    base = _epoch_ms(iso_at(0))
    ev = Ev()
    ev.add("run_started", _users1(), ts=iso_at(0), ts_ms=base)
    ev.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0), ts_ms=base)
    ev.add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01", ts=iso_at(0), ts_ms=base)
    ev.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(0), ts_ms=base)
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            _wait_frame(page, "A-01")

            def anchor() -> str:
                return page.locator("#user-switch .user-btn .user-tl").get_attribute("data-anchor") or ""

            def wait_anchor(expected: int) -> None:
                page.wait_for_function(
                    """(expected) => document.querySelector('#user-switch .user-btn .user-tl').dataset.anchor === String(expected)""",
                    arg=expected,
                    polling=25,
                    timeout=3000,
                )

            # No actions yet → timeline has no comparable time (latest mode).
            assert (page.locator("#user-switch .user-btn .user-tl").get_attribute("data-anchor") or "") == ""
            # Live ms precision: ts is +5s, ts_ms is +5.250s → anchor uses ts_ms.
            ev.push(srv, "action", _click_data(1, hit=(300, 200), box=(260, 180, 80, 40)), "A-01", ts=iso_at(5), ts_ms=base + 5250)
            wait_anchor(base + 5250)
            ev.push(srv, "observation", _obs(1, "A-01"), "A-01", ts=iso_at(6), ts_ms=base + 6400)
            wait_anchor(base + 6400)

            # Late stale observation (older step, later event ts) is rejected:
            # the anchor must stay at +6.4s, not advance to +9.5s.
            ev.push(srv, "observation", _obs(0, "A-01"), "A-01", ts=iso_at(9), ts_ms=base + 9500)
            # Late duplicate/older action is rejected: no rollback to +4s.
            ev.push(srv, "action", _click_data(1, hit=(300, 200), box=(260, 180, 80, 40)), "A-01", ts=iso_at(4), ts_ms=base + 4000)
            page.wait_for_timeout(350)
            assert anchor() == str(base + 6400), anchor()

            # Accepted activity frame at +6.6s advances the anchor.
            ev.push(srv, "frame", {"path": "live/frames/A-01/f-000001.jpg", "ts_ms": base + 6600, "step": 1}, "A-01", ts=iso_at(6), ts_ms=base + 6600)
            wait_anchor(base + 6600)
            # Stale frame for an older step with a later event ts is rejected.
            ev.push(srv, "frame", {"path": "live/frames/A-01/f-000002.jpg", "ts_ms": base + 6800, "step": 0}, "A-01", ts=iso_at(10), ts_ms=base + 9900)
            page.wait_for_timeout(350)
            assert anchor() == str(base + 6600), anchor()

            # Accepted status at +8.25s advances; an accepted older status
            # (+7s) must not pull the anchor backwards.
            ev.push(srv, "status", {"state": "acting", "label": "操作中"}, "A-01", ts=iso_at(8), ts_ms=base + 8250)
            wait_anchor(base + 8250)
            ev.push(srv, "status", {"state": "thinking", "label": "正在判断下一步"}, "A-01", ts=iso_at(7), ts_ms=base + 7000)
            page.wait_for_timeout(350)
            assert anchor() == str(base + 8250), anchor()
            assert errors == [], errors


@requires_chrome
def test_v3_timeline_ms_priority_and_legacy_ts_only_replay(browser):
    """T-085 B-01: timestamp priority is ev.ts_ms → data.ts_ms → parseTs(ts)
    (legacy events without ts_ms still work, including fractional ISO)."""
    base = _epoch_ms(iso_at(0))
    ev = Ev()
    ev.add("run_started", _users1(), ts=iso_at(0), include_ts_ms=False)
    ev.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0), include_ts_ms=False)
    ev.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(1), include_ts_ms=False)
    # Legacy action without ts_ms: fractional ISO ts gives 3250ms, moves span 200ms.
    ev.add("action", _click_data(1, hit=(300, 200), box=(260, 180, 80, 40), moves=[[100, 100, 0], [300, 200, 200]]), "A-01",
           ts="2026-12-22T10:00:03.250Z", include_ts_ms=False)
    # ev.ts_ms (base+5650) beats ev.ts (base+4000).
    ev.add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-01", ts=iso_at(4), ts_ms=base + 5650)
    # No ev.ts_ms: data.ts_ms (base+7200) beats ev.ts (base+5000).
    ev.add("status", {"state": "thinking", "label": "正在判断下一步", "ts_ms": base + 7200}, "A-01", ts=iso_at(5), include_ts_ms=False)
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.meta.update({"status": "completed", "source": "replay", "report_available": True})
        srv.state.set_events(ev.events, hold_open=False)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
            expect(page.locator(".window")).to_have_count(1)
            expect(page.locator("#replay-slider")).to_be_enabled()
            if page.locator("#btn-replay-toggle").inner_text() == "暂停":
                page.click("#btn-replay-toggle")

            def seek(index: int) -> None:
                page.eval_on_selector(
                    "#replay-slider",
                    "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', {bubbles: true})); }",
                    index,
                )

            def anchor_and_items() -> tuple[str, list[dict[str, Any]]]:
                snap = _timeline_snapshot(page)[0]
                return snap["anchor"], snap["items"]

            # Legacy observation only (no ts_ms): no actions yet → latest mode.
            seek(2)
            anchor, items = anchor_and_items()
            assert anchor == "" and items == [], (anchor, items)
            # Legacy action only: parseTs keeps the .250s fraction → +3250ms (no ts_ms);
            # the 200ms move span ends exactly at the right edge (100%).
            seek(3)
            anchor, items = anchor_and_items()
            assert anchor == str(base + 3250), anchor
            seg = next(i for i in items if i["cls"] == "tl-seg")
            dot = next(i for i in items if i["cls"] == "tl-dot")
            assert abs(float(seg["left"]) - ((3050 - (3250 - 6000)) / 6000 * 100)) <= 0.05, seg
            assert abs(float(seg["end"]) - 100.0) <= 0.05, seg
            assert abs(float(dot["left"]) - 100.0) <= 0.05, dot
            # ev.ts_ms wins over ts: anchor +5650ms, step1 seg 56.67% → 60%.
            seek(4)
            anchor, items = anchor_and_items()
            assert anchor == str(base + 5650), anchor
            seg = next(i for i in items if i["cls"] == "tl-seg")
            dot = next(i for i in items if i["cls"] == "tl-dot")
            assert abs(float(seg["left"]) - 56.67) <= 0.05, seg
            assert abs(float(seg["end"]) - 60.0) <= 0.05, seg
            assert abs(float(dot["left"]) - 60.0) <= 0.05, dot
            # data.ts_ms wins over ts: anchor +7200ms, seg 30.83% → 34.17%.
            seek(5)
            anchor, items = anchor_and_items()
            assert anchor == str(base + 7200), anchor
            seg = next(i for i in items if i["cls"] == "tl-seg")
            dot = next(i for i in items if i["cls"] == "tl-dot")
            assert abs(float(seg["left"]) - 30.83) <= 0.05, seg
            assert abs(float(seg["end"]) - 34.17) <= 0.05, seg
            assert abs(float(dot["left"]) - 34.17) <= 0.05, dot
            assert errors == [], errors


# ------------------------------------------------------------------ header source/state/verdict


@requires_chrome
def test_v3_window_head_source_marker_states_and_verdict_controls(browser):
    ev = Ev()
    _base3(ev, status="thinking")
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            _wait_frame(page, "A-01")
            win1 = page.locator('.window[data-case-id="A-01"]')
            win2 = page.locator('.window[data-case-id="A-02"]')
            win3 = page.locator('.window[data-case-id="A-03"]')
            # thinking = 实际等待 → 等待下一步; failed verdict replaces process state
            expect(win1.locator(".win-state")).to_have_text("等待下一步")
            expect(win2.locator(".win-state")).to_have_text("等待下一步")
            assert win1.locator(".win-source").inner_text() == "步骤快照"
            src_w_before = _bbox(win1.locator(".win-source"))["width"]
            name_x_before = _bbox(win1.locator(".win-name"))["x"]
            # acting
            ev.push(srv, "status", {"state": "acting", "label": "执行动作"}, "A-01", ts=iso_at(1))
            expect(win1.locator(".win-state")).to_have_text("操作中")
            # an actually displayed activity frame flips that window's source marker only
            base_ms = _epoch_ms(iso_at(0))
            ev.push(srv, "frame", {"path": "live/frames/A-01/f-000001.jpg", "ts_ms": base_ms + 1000, "step": 0}, "A-01", ts=iso_at(2))
            expect(win1.locator(".frame-img")).to_have_attribute("src", re.compile(r"live/frames/A-01/f-000001\.jpg"))
            expect(win1.locator(".win-source")).to_have_text("活动画面")
            assert win1.locator(".win-source").get_attribute("data-source") == "activity"
            assert win2.locator(".win-source").inner_text() == "步骤快照"
            src_w_after = _bbox(win1.locator(".win-source"))["width"]
            _close(src_w_after, src_w_before, 0.75)
            _close(_bbox(win1.locator(".win-name"))["x"], name_x_before, 0.75)
            # close_app → 浏览器已关闭 + 应用已关闭 placeholder, pointer removed
            ev.push(srv, "action", {"step": 1, "type": "close_app", "ok": True, "error": None, "description": "关闭应用", "target": None, "hit": None, "focus": None, "scroll": None, "element_box": None}, "A-02", ts=iso_at(3))
            ev.push(srv, "observation", _obs(1, "A-02", app_state="closed"), "A-02", ts=iso_at(3.1))
            expect(win2.locator(".win-state")).to_have_text("浏览器已关闭")
            expect(win2.locator(".stage-empty-main")).to_have_text("应用已关闭")
            expect(win2.locator(".cursor")).to_be_hidden()
            assert win2.locator(".win-source").inner_text() == "步骤快照"
            # operator done without verdict → 操作已停，正在核验
            ev.push(srv, "status", {"state": "done", "label": "已完成"}, "A-03", ts=iso_at(4))
            expect(win3.locator(".win-state")).to_have_text("操作已停，正在核验")
            # FAIL verdict: badge replaces process state, 看问题 opens details
            ev.push(srv, "verdict", {"case_id": "A-01", "result": "FAIL", "reason": "保存后重开仍是旧内容", "issue": {"category": "data_loss", "priority": "P0", "title": "保存后重开仍是旧内容"}, "missing": []}, "A-01", ts=iso_at(5))
            expect(win1.locator(".win-state")).to_be_hidden()
            expect(win1.locator(".win-verdict")).to_contain_text("失败 FAIL")
            vlink1 = win1.locator(".win-verdict-link")
            expect(vlink1).to_be_visible()
            expect(vlink1).to_have_text("看问题")
            page.wait_for_timeout(250)
            src_w_verdict = _bbox(win1.locator(".win-source"))["width"]
            _close(src_w_verdict, src_w_before, 0.75)
            vlink1.click()
            drawer = page.locator("#trace-drawer")
            expect(drawer).to_be_visible()
            assert "保存后重开仍是旧内容" in drawer.inner_text()
            page.click("#btn-trace-close")
            expect(drawer).to_be_hidden()
            # BLOCKED verdict: 看缺少的证据 + missing evidence wording stays in the action line
            ev.push(srv, "verdict", {"case_id": "A-02", "result": "BLOCKED", "reason": "无法确认保存结果", "issue": None, "missing": ["保存证据"]}, "A-02", ts=iso_at(6))
            expect(win2.locator(".win-state")).to_be_hidden()
            expect(win2.locator(".win-verdict")).to_contain_text("阻塞 BLOCKED")
            expect(win2.locator(".win-verdict-link")).to_have_text("看缺少的证据")
            expect(win2.locator(".win-action")).to_contain_text("未验证：保存证据")
            assert errors == [], errors


# ------------------------------------------------------------------ trace details + past trails


@requires_chrome
def test_v3_trace_drawer_raw_samples_landings_and_past_trails(browser):
    ev = Ev()
    ev.add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g"}],
        "must_total": 1, "explore_total": 0,
    }, ts=iso_at(0))
    ev.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
    ev.add("status", {"state": "acting", "label": "操作中"}, "A-01", ts=iso_at(0))
    ev.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(0))
    moves1 = [[100, 100, 0], [200, 160, 120], [320, 220, 260]]
    moves2 = [[320, 220, 0], [360, 260, 100], [400, 300, 200]]
    ev.add("action", _click_data(1, hit=(320, 220), box=(280, 200, 80, 40), moves=moves1), "A-01", ts=iso_at(2))
    ev.add("observation", _obs(1, "A-01"), "A-01", ts=iso_at(2.1))
    ev.add("action", _fill_data(2, focus=(400, 300), box=(300, 250, 200, 100), moves=moves2), "A-01", ts=iso_at(3))
    ev.add("observation", _obs(2, "A-01"), "A-01", ts=iso_at(3.1))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            _wait_frame(page, "A-01", 2)
            page.click("#btn-trace")
            drawer = page.locator("#trace-drawer")
            expect(drawer).to_be_visible()
            landings = drawer.locator(".trace-landing")
            expect(landings).to_have_count(2)
            assert "落点 #1 · (320, 220)" in landings.nth(0).inner_text()
            assert "落点 #2 · (400, 300)" in landings.nth(1).inner_text()
            samples = drawer.locator(".trace-samples")
            expect(samples).to_have_count(2)
            assert samples.nth(0).get_attribute("data-sample-count") == "3"
            assert samples.nth(1).get_attribute("data-sample-count") == "3"
            assert drawer.locator(".trace-item.is-current").count() == 1
            # user expands the current step's raw samples
            details = samples.nth(1)
            assert not details.evaluate("el => el.open")
            details.locator("summary").click()
            assert details.evaluate("el => el.open")
            assert "原始采样 3 点" in details.locator("summary").inner_text()
            assert "落点 #2" in details.locator("summary").inner_text()
            items = details.locator(".trace-sample-list li")
            expect(items).to_have_count(3)
            assert items.nth(0).inner_text() == "+0ms (320, 220)"
            assert items.nth(1).inner_text() == "+100ms (360, 260)"
            assert items.nth(2).inner_text() == "+200ms (400, 300)"
            # past trajectories layer under the current pointer only while details are open
            win = page.locator('.window[data-case-id="A-01"]')
            expect(win.locator(".past-trails")).to_be_visible()
            assert win.locator(".past-trails .past-trail").count() == 2
            assert win.locator(".overlay .trail-svg").count() == 1
            page.click("#btn-trace-close")
            expect(drawer).to_be_hidden()
            expect(win.locator(".past-trails")).to_be_hidden()
            assert win.locator(".past-trails .past-trail").count() == 0
            assert errors == [], errors


# ------------------------------------------------------------------ reduced motion


@requires_chrome
def test_v3_reduced_motion_static_points_no_trail_no_animations(browser):
    ev = Ev()
    ev.add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g"}],
        "must_total": 1, "explore_total": 0,
    }, ts=iso_at(0))
    ev.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
    ev.add("status", {"state": "acting", "label": "操作中"}, "A-01", ts=iso_at(0))
    ev.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(0))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            _wait_frame(page, "A-01")
            page.click("#btn-motion")
            win = page.locator('.window[data-case-id="A-01"]')
            fit = _bbox(win.locator(".frame-fit"))
            moves = [[100 + i * 20, 100 + i * 10, i * 80] for i in range(11)]
            ev.push(srv, "action", _click_data(1, hit=(300, 200), box=(260, 180, 80, 40), moves=moves), "A-01", ts=iso_at(2))
            # pointer appears immediately at the real landing point; no in-between motion
            cur = win.locator(".cursor")
            expect(cur).to_be_visible()
            ex, ey = _mapped(fit, (1280, 800), (300, 200))
            cbox = _bbox(cur)
            _close(cbox["x"], ex, 2.5)
            _close(cbox["y"], ey, 2.5)
            assert win.locator(".trail-svg").is_hidden()
            assert (win.locator(".trail-path").get_attribute("d") or "") == ""
            assert "is-press" not in (cur.get_attribute("class") or "")
            assert cur.evaluate("el => getComputedStyle(el).transitionDuration") in ("0s", "0.001s", "1e-06s")
            ripple = win.locator('.ripple[data-step="1"]')
            expect(ripple).to_have_count(1)
            assert ripple.evaluate("el => getComputedStyle(el).animationName") == "none"
            # fixed focus frame (no 100ms enter / no dim after hold)
            ev.push(srv, "action", _fill_data(2, focus=(420, 300), box=(320, 250, 200, 100)), "A-01", ts=iso_at(4))
            fbox = win.locator(".focus-box")
            expect(fbox).to_be_visible()
            page.wait_for_timeout(850)
            fstyle = fbox.evaluate("el => { const s = getComputedStyle(el); return {opacity: s.opacity, name: s.animationName, dim: el.classList.contains('is-dim')}; }")
            assert fstyle["name"] == "none" and fstyle["dim"] is False, fstyle
            assert abs(float(fstyle["opacity"]) - 1.0) <= 0.02, fstyle
            # no idle collapse under reduced motion; tag stays readable
            page.wait_for_timeout(900)
            assert "is-idle" not in (cur.get_attribute("class") or "")
            assert abs(float(win.locator(".cursor-tag").evaluate("el => getComputedStyle(el).opacity")) - 1.0) <= 0.02
            # evidence inspection still works (trace + raw samples)
            page.click("#btn-trace")
            expect(page.locator("#trace-drawer")).to_be_visible()
            assert page.locator("#trace-drawer .trace-samples").count() == 1
            page.click("#btn-trace-close")
            assert errors == [], errors

    # prefers-reduced-motion: reduce is honoured on first load without the toggle
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events[:4], hold_open=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN", reduced_motion="reduce")
        page = context.new_page()
        errs: list[str] = []
        page.on("pageerror", lambda err: errs.append(str(err)))
        try:
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            _wait_frame(page, "A-01")
            assert page.locator("#btn-motion").get_attribute("aria-pressed") == "true"
            assert "开" in page.locator("#btn-motion").inner_text()
            ev.push(srv, "action", _click_data(9, hit=(300, 200), box=(260, 180, 80, 40), moves=[[100, 100, 0], [300, 200, 500]]), "A-01", ts=iso_at(9))
            win = page.locator('.window[data-case-id="A-01"]')
            expect(win.locator(".cursor")).to_be_visible()
            fit = _bbox(win.locator(".frame-fit"))
            ex, ey = _mapped(fit, (1280, 800), (300, 200))
            cbox = _bbox(win.locator(".cursor"))
            _close(cbox["x"], ex, 2.5)
            _close(cbox["y"], ey, 2.5)
            assert win.locator(".trail-svg").is_hidden()
            assert errs == [], errs
        finally:
            context.close()


# ------------------------------------------------------------------ coordinates + mismatch


@requires_chrome
def test_v3_coordinate_mapping_resize_zoom_and_mismatched_image_guard(browser):
    ev = Ev()
    ev.add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g"}],
        "must_total": 1, "explore_total": 0,
    }, ts=iso_at(0))
    ev.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
    ev.add("status", {"state": "acting", "label": "操作中"}, "A-01", ts=iso_at(0))
    ev.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(0))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            _wait_frame(page, "A-01")
            win = page.locator('.window[data-case-id="A-01"]')
            fit = _bbox(win.locator(".frame-fit"))
            ev.push(srv, "action", _click_data(1, hit=(500, 300), box=(460, 280, 80, 40)), "A-01", ts=iso_at(2))
            expect(win.locator(".ripple")).to_have_count(1, timeout=3000)
            expect(win.locator(".cursor")).to_be_visible()
            cur = _bbox(win.locator(".cursor"))
            ex, ey = _mapped(fit, (1280, 800), (500, 300))
            _close(cur["x"], ex, 2.5)
            _close(cur["y"], ey, 2.5)
            rbox = _bbox(win.locator(".ripple"))
            _close(rbox["x"] + rbox["width"] / 2, ex, 2.5)
            _close(rbox["y"] + rbox["height"] / 2, ey, 2.5)
            # layout resize recomputes the shared transform for cursor and ring
            page.set_viewport_size({"width": 1280, "height": 800})
            page.wait_for_function("""() => {
                const fit = document.querySelector('.window[data-case-id="A-01"] .frame-fit');
                return fit && Math.abs(fit.getBoundingClientRect().width - 778) < 4;
            }""", polling=30, timeout=3000)
            fit2 = _bbox(win.locator(".frame-fit"))
            cur2 = _bbox(win.locator(".cursor"))
            ex2, ey2 = _mapped(fit2, (1280, 800), (500, 300))
            _close(cur2["x"], ex2, 2.5)
            _close(cur2["y"], ey2, 2.5)
            ev.push(srv, "action", _click_data(2, hit=(900, 600), box=(860, 580, 80, 40), name="下一步"), "A-01", ts=iso_at(4))
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .win-action').textContent === '点击「下一步」'""", polling=20)
            cur3 = _bbox(win.locator(".cursor"))
            ex3, ey3 = _mapped(fit2, (1280, 800), (900, 600))
            _close(cur3["x"], ex3, 2.5)
            _close(cur3["y"], ey3, 2.5)
            ev.push(srv, "observation", _obs(2, "A-01"), "A-01", ts=iso_at(4.5))
            _wait_frame(page, "A-01", 2)
            # original-size zoom uses the same mapping
            page.click('.window[data-case-id="A-01"] .win-focus')
            page.click('.window[data-case-id="A-01"] .win-zoom')
            expect(win.locator(".stage")).to_have_class(re.compile("zoomed"))
            zfit = _bbox(win.locator(".frame-fit"))
            _close(zfit["width"], 1280, 1)
            _close(zfit["height"], 800, 1)
            ev.push(srv, "action", _click_data(3, hit=(640, 400), box=(600, 380, 80, 40), name="保存"), "A-01", ts=iso_at(5))
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .win-action').textContent === '点击「保存」'""", polling=20)
            zcur = _bbox(win.locator(".cursor"))
            _close(zcur["x"], zfit["x"] + 640, 2.5)
            _close(zcur["y"], zfit["y"] + 400, 2.5)
            page.click('.window[data-case-id="A-01"] .win-zoom')
            expect(win.locator(".stage")).not_to_have_class(re.compile("zoomed"))
            page.click("#btn-overview")
            page.wait_for_timeout(150)
            # mismatched image: keep last trusted picture, hide pointer, never stretch
            trusted_src = win.locator(".frame-img").get_attribute("src")
            assert trusted_src.endswith("step-0002.png"), trusted_src
            assert win.locator(".frame-img").evaluate("el => el.naturalWidth") == 1280
            ev.push(srv, "action", _click_data(4, hit=(800, 200), box=(760, 180, 80, 40), name="发布"), "A-01", ts=iso_at(7))
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .win-action').textContent === '点击「发布」'""", polling=20)
            assert win.locator(".cursor").is_visible()
            ev.push(srv, "observation", _obs(4, "A-01", shot="evidence/A-01/small-bad.png"), "A-01", ts=iso_at(7.1))
            page.wait_for_timeout(500)
            assert win.locator(".frame-img").get_attribute("src") == trusted_src
            assert win.locator(".frame-img").evaluate("el => el.naturalWidth") == 1280
            assert win.locator(".frame-img").evaluate("el => el.naturalHeight") == 800
            expect(win.locator(".cursor")).to_be_hidden()
            assert win.locator(".focus-box").is_hidden()
            assert win.locator(".frame-fit").is_visible()
            ffit = _bbox(win.locator(".frame-fit"))
            _close(ffit["width"] / ffit["height"], 1.6, 0.03)
            # a valid image resumes; the old pointer stays hidden until a new action
            ev.push(srv, "observation", _obs(5, "A-01"), "A-01", ts=iso_at(8))
            _wait_frame(page, "A-01", 5)
            assert win.locator(".frame-img").get_attribute("src").endswith("step-0005.png")
            assert win.locator(".frame-img").evaluate("el => el.naturalWidth") == 1280
            expect(win.locator(".cursor")).to_be_hidden()
            ev.push(srv, "action", _click_data(6, hit=(600, 300), box=(560, 280, 80, 40), name="确定"), "A-01", ts=iso_at(9))
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .win-action').textContent === '点击「确定」'""", polling=20)
            fitn = _bbox(win.locator(".frame-fit"))
            curn = _bbox(win.locator(".cursor"))
            exn, eyn = _mapped(fitn, (1280, 800), (600, 300))
            _close(curn["x"], exn, 2.5)
            _close(curn["y"], eyn, 2.5)
            assert errors == [], errors

        # mismatch before any trusted picture → explicit placeholder, then recover
        ev0 = Ev()
        ev0.add("run_started", {
            "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
            "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
            "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g"}],
            "must_total": 1, "explore_total": 0,
        }, ts=iso_at(0))
        ev0.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
        ev0.add("status", {"state": "acting", "label": "操作中"}, "A-01", ts=iso_at(0))
        ev0.add("observation", _obs(0, "A-01", shot="evidence/A-01/small-initial.png"), "A-01", ts=iso_at(1))
        srv.state.set_events(ev0.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            win = page.locator('.window[data-case-id="A-01"]')
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .stage-empty-main').textContent === '画面比例不一致'""", polling=30, timeout=3000)
            assert not win.locator(".frame-fit").is_visible()
            ev0.push(srv, "observation", _obs(1, "A-01"), "A-01", ts=iso_at(2))
            _wait_frame(page, "A-01", 1)
            expect(win.locator(".frame-fit")).to_be_visible()
            assert win.locator(".frame-img").evaluate("el => el.naturalWidth") == 1280
            ev0.push(srv, "action", _click_data(2, hit=(500, 300), box=(460, 280, 80, 40), name="保存"), "A-01", ts=iso_at(3))
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .win-action').textContent === '点击「保存」'""", polling=20)
            expect(win.locator(".cursor")).to_be_visible()
            assert errors == [], errors


# ------------------------------------------------------------------ runtime + single label


@requires_chrome
def test_v3_runtime_label_location_unrecorded_cloud_and_single_replay_label(browser):
    def single_events() -> list[dict[str, Any]]:
        e = Ev()
        e.add("run_started", {
            "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
            "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
            "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g"}],
            "must_total": 1, "explore_total": 0,
        }, ts=iso_at(0))
        e.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
        e.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(0))
        e.add("verdict", {"case_id": "A-01", "result": "PASS", "reason": "一致", "issue": None, "missing": []}, "A-01", ts=iso_at(1))
        e.add("run_finished", {"status": "completed"}, None, ts=iso_at(1))
        return e.events

    cases = [
        ({"executor": None, "model_mode": "deepseek"}, "实际模式：执行位置未记录 · DeepSeek", "unrecorded-deepseek"),
        ({"executor": "", "model_mode": "deepseek+jev"}, "实际模式：执行位置未记录 · DeepSeek + Jev", "unrecorded-deepseek-jev"),
        ({"executor": "cloud", "location": "华东 · 上海", "model_mode": "deepseek"}, "实际模式：华东 · 上海 · DeepSeek", "cloud-browser-deepseek"),
        ({}, "实际模式：执行位置未记录 · 模型模式未记录", "unrecorded-unrecorded"),
    ]
    for runtime, expected, key in cases:
        with live_stub() as srv:
            srv.state.run_id = RUN_ID
            srv.state.meta.update({"runtime": runtime})
            srv.state.set_events(single_events(), hold_open=False)
            with open_page(browser, (1440, 900)) as (page, errors):
                page.goto(f"{srv.base_url}/live/{RUN_ID}")
                label = page.locator("#runtime-label")
                expect(label).to_have_text(expected)
                expect(label).to_have_attribute("data-runtime", key)
                top_text = page.locator(".top").inner_text()
                assert top_text.count("实况") == 1, top_text
                assert "回放" not in top_text, top_text
                assert page.locator("#replay-badge").is_hidden()
                # click expands the location/model details
                label.click()
                detail = page.locator("#runtime-detail")
                expect(detail).to_be_visible()
                assert "执行位置：" in detail.inner_text()
                assert errors == [], errors
    # replay: 回放 is written once (stage label) and the chip does not repeat it
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.meta.update({"status": "completed", "source": "replay", "report_available": True,
                               "runtime": {"executor": "local-chrome", "model_mode": "deepseek"}})
        srv.state.set_events(single_events(), hold_open=False)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}?replay=1")
            expect(page.locator("#replay-badge")).to_be_visible()
            expect(page.locator("#replay-badge")).to_have_text("回放")
            assert page.locator("#stage-label").is_hidden()
            top_text = page.locator(".top").inner_text()
            assert top_text.count("回放") == 1, top_text
            assert "实况" not in top_text, top_text
            expect(page.locator("#stream-chip")).to_have_text("已就绪")
            expect(page.locator("#runtime-label")).to_have_text("实际模式：本地隔离 Chrome · DeepSeek")
            assert errors == [], errors


# ------------------------------------------------------------------ disconnect


@requires_chrome
def test_v3_disconnect_keeps_last_trusted_picture_and_marks_reconnecting(browser):
    ev = Ev()
    ev.add("run_started", {
        "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "auto", "platform": "web"},
        "users": [{"user_id": "U1", "name": "小禾·新手", "color_index": 0}],
        "cases": [{"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "title": "创建笔记", "priority": "P1", "scope": "must", "goal": "g"}],
        "must_total": 1, "explore_total": 0,
    }, ts=iso_at(0))
    ev.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
    ev.add("status", {"state": "acting", "label": "操作中"}, "A-01", ts=iso_at(0))
    ev.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(0))
    ev.add("action", _click_data(1, hit=(500, 300), box=(460, 280, 80, 40), name="保存"), "A-01", ts=iso_at(2))
    ev.add("observation", _obs(1, "A-01"), "A-01", ts=iso_at(2))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        srv.state.disconnect_after_seq = 6  # abrupt drop after the step-1 snapshot
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            win = page.locator('.window[data-case-id="A-01"]')
            _wait_frame(page, "A-01", 1)
            expect(win.locator(".cursor")).to_be_visible()
            src_before = win.locator(".frame-img").get_attribute("src")
            assert src_before.endswith("step-0001.png")
            # reconnect backoff starts at 1s: the last trusted picture, pointer and
            # step stay visible while the status chip says 正在重连
            expect(page.locator("#stream-chip")).to_contain_text("正在重连", timeout=3000)
            assert win.locator(".frame-img").get_attribute("src") == src_before
            assert win.locator(".frame-img").evaluate("el => el.complete && el.naturalWidth === 1280")
            expect(win.locator(".cursor")).to_be_visible()
            expect(win.locator(".win-action")).to_have_text("点击「保存」")
            # after the automatic since=6 reconnect the stream is live again, no duplicate ring
            page.wait_for_function("""() => {
                const c = document.querySelector('#stream-chip');
                return c && c.textContent === '实时';
            }""", polling=50, timeout=5000)
            assert srv.state.sse_sinces[:2] == [0, 6], srv.state.sse_sinces
            ev.push(srv, "status", {"state": "thinking", "label": "正在判断下一步"}, "A-01", ts=iso_at(4))
            expect(win.locator(".win-state")).to_have_text("等待下一步")
            assert win.locator(".ripple").count() == 0
            assert errors == [], errors


# ------------------------------------------------- T-086 N-01: past trails per page


def _page_obs(step: int, case_id: str, *, url: str = "http://127.0.0.1:8765/",
              title: str = "本地笔记") -> dict[str, Any]:
    return {
        "step": step,
        "app_state": "open",
        "url": url,
        "title": title,
        "screenshot": f"evidence/{case_id}/step-{step:04d}.png",
        "viewport": {"width": 1280, "height": 800},
        "text": title,
    }


@requires_chrome
def test_v3_past_trails_follow_current_page_only(browser):
    """T-085 N-01: the trace drawer past-trails layer only overlays paths from
    the current page (owning observation url/title/viewport); old-page paths
    from earlier steps are skipped while the current step's full path stays."""
    ev = Ev()
    run = _users1()
    run["users"].append({"user_id": "U2", "name": "阿迅·高频用户", "color_index": 1})
    run["cases"].append({"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·高频用户", "title": "编辑笔记", "priority": "P1", "scope": "must", "goal": "g"})
    run["must_total"] = 2
    ev.add("run_started", run, ts=iso_at(0))
    ev.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
    ev.add("status", {"state": "acting", "label": "操作中"}, "A-01", ts=iso_at(0))
    ev.add("observation", _page_obs(0, "A-01"), "A-01", ts=iso_at(0))
    ev.add("case_started", {"case_id": "A-02", "user_id": "U2", "user_name": "阿迅·高频用户", "goal": "g", "priority": "P1", "title": "t"}, "A-02", ts=iso_at(0))
    ev.add("status", {"state": "thinking", "label": "正在判断下一步"}, "A-02", ts=iso_at(0))
    ev.add("observation", _page_obs(0, "A-02"), "A-02", ts=iso_at(0))
    # step1 on page A
    ev.add("action", _click_data(1, hit=(320, 220), box=(280, 200, 80, 40), moves=[[100, 100, 0], [200, 160, 120], [320, 220, 260]]), "A-01", ts=iso_at(1))
    ev.add("observation", _page_obs(1, "A-01"), "A-01", ts=iso_at(1.1))
    # step2 navigates to page B
    ev.add("action", _click_data(2, hit=(600, 300), box=(560, 280, 80, 40), name="打开另一页", moves=[[320, 220, 0], [460, 260, 100], [600, 300, 200]]), "A-01", ts=iso_at(2))
    ev.add("observation", _page_obs(2, "A-01", url="http://127.0.0.1:8765/pages/b", title="另一页"), "A-01", ts=iso_at(2.1))
    # step3 on page B
    ev.add("action", _fill_data(3, focus=(640, 360), box=(400, 300, 300, 100), moves=[[600, 300, 0], [620, 330, 80], [640, 360, 160]]), "A-01", ts=iso_at(3))
    ev.add("observation", _page_obs(3, "A-01", url="http://127.0.0.1:8765/pages/b", title="另一页"), "A-01", ts=iso_at(3.1))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(2)
            _wait_frame(page, "A-01", 3)
            _wait_frame(page, "A-02")
            page.click("#btn-trace")
            drawer = page.locator("#trace-drawer")
            expect(drawer).to_be_visible()
            win = page.locator('.window[data-case-id="A-01"]')
            expect(win.locator(".past-trails")).to_be_visible()
            expect(win.locator(".past-trails .past-trail")).to_have_count(2)
            steps = win.locator(".past-trails .past-trail").evaluate_all("els => els.map(e => e.dataset.step || '')")
            assert steps == ["2", "3"], steps
            assert "past-trails" in (win.locator(".overlay svg").evaluate_all("els => els.map(e => e.getAttribute('class'))") or [])
            # N-12: rendering another case does not rebuild A-01's overlay nodes
            page.evaluate("""() => {
                const win = document.querySelector('.window[data-case-id="A-01"]');
                window.__ptNodes = [...win.querySelectorAll('.past-trails .past-trail')];
                window.__winA01 = win;
            }""")
            ev.push(srv, "status", {"state": "acting", "label": "操作中"}, "A-02", ts=iso_at(5))
            expect(page.locator('.window[data-case-id="A-02"] .win-state')).to_have_text("操作中")
            cached = page.evaluate("""() => {
                const win = document.querySelector('.window[data-case-id="A-01"]');
                const now = [...win.querySelectorAll('.past-trails .past-trail')];
                return {
                    sameWindow: win === window.__winA01,
                    sameNodes: now.length === window.__ptNodes.length && now.every((n, i) => n === window.__ptNodes[i]),
                    connected: window.__ptNodes.every(n => n.isConnected),
                    count: win.querySelector('.past-trails').dataset.count,
                };
            }""")
            assert cached == {"sameWindow": True, "sameNodes": True, "connected": True, "count": "2"}, cached
            # A new same-page step updates the overlay: step1 (page A) stays out.
            ev.push(srv, "action", _click_data(4, hit=(700, 400), box=(660, 380, 80, 40), moves=[[640, 360, 0], [700, 400, 140]]), "A-01", ts=iso_at(6))
            ev.push(srv, "observation", _page_obs(4, "A-01", url="http://127.0.0.1:8765/pages/b", title="另一页"), "A-01", ts=iso_at(6.1))
            _wait_frame(page, "A-01", 4)
            page.wait_for_function("""() => document.querySelectorAll('.window[data-case-id="A-01"] .past-trails .past-trail').length === 3""", polling=30, timeout=3000)
            steps4 = win.locator(".past-trails .past-trail").evaluate_all("els => els.map(e => e.dataset.step || '')")
            assert steps4 == ["2", "3", "4"], steps4
            assert errors == [], errors


# ------------------------------------------------- T-086 N-02: cursor-sign keyboard


@requires_chrome
def test_v3_cursor_sign_keyboard_focus_only_when_idle_visible(browser):
    """T-085 N-02: the numeric sign is tabbable only while idle and visible;
    non-idle, tag-in-head and mini signs stay tabindex=-1/aria-hidden=true."""
    ev = Ev()
    ev.add("run_started", _users1(), ts=iso_at(0))
    ev.add("case_started", {"case_id": "A-01", "user_id": "U1", "user_name": "小禾·新手", "goal": "g", "priority": "P1", "title": "t"}, "A-01", ts=iso_at(0))
    ev.add("status", {"state": "acting", "label": "操作中"}, "A-01", ts=iso_at(0))
    ev.add("observation", _obs(0, "A-01"), "A-01", ts=iso_at(0))
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(1)
            _wait_frame(page, "A-01")
            win = page.locator('.window[data-case-id="A-01"]')
            sign = win.locator(".cursor-sign")
            # hidden cursor: not tabbable
            assert sign.evaluate("el => el.tabIndex") == -1
            assert sign.get_attribute("aria-hidden") == "true"

            def assert_not_tabbable() -> None:
                assert sign.evaluate("el => el.tabIndex") == -1
                assert sign.get_attribute("aria-hidden") == "true"

            # active move/action: not tabbable even though the sign node exists
            ev.push(srv, "action", _click_data(1, hit=(700, 300), box=(100, 100, 80, 40), name="保存"), "A-01", ts=iso_at(2))
            expect(win.locator(".cursor")).to_be_visible()
            assert "is-idle" not in (win.locator(".cursor").get_attribute("class") or "")
            assert_not_tabbable()

            # idle + visible: tabindex=0, aria-hidden removed, focus peeks the tag
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .cursor').classList.contains('is-idle')""", polling=40, timeout=2500)
            assert sign.evaluate("el => el.tabIndex") == 0
            assert sign.get_attribute("aria-hidden") is None
            sign.focus()
            expect(win.locator(".cursor")).to_have_class(re.compile(r"is-peek"))
            page.wait_for_function("""() => parseFloat(getComputedStyle(document.querySelector('.window[data-case-id="A-01"] .cursor-tag')).opacity) >= 0.95""", polling=30, timeout=2000)
            assert win.locator(".cursor-tag").inner_text() == "小禾"
            assert page.evaluate("() => document.activeElement && document.activeElement.classList.contains('cursor-sign')") is True

            # a new action resets idle and blurs the now-hidden sign
            ev.push(srv, "action", _click_data(2, hit=(760, 320), box=(720, 300, 80, 40), name="新建"), "A-01", ts=iso_at(3))
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .win-action').textContent === '点击「新建」'""", polling=20, timeout=3000)
            assert "is-idle" not in (win.locator(".cursor").get_attribute("class") or "")
            assert_not_tabbable()
            assert page.evaluate("() => !!(document.activeElement && document.activeElement.classList.contains('cursor-sign'))") is False

            # tag-in-head (no room in frame): stays not tabbable even when idle
            ev.push(srv, "action", _click_data(3, hit=(640, 400), box=(0, 0, 1280, 800), name="发布"), "A-01", ts=iso_at(4))
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .cursor').classList.contains('tag-in-head')""", polling=20, timeout=3000)
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .cursor').classList.contains('is-idle')""", polling=40, timeout=2500)
            assert "tag-in-head" in (win.locator(".cursor").get_attribute("class") or "")
            assert_not_tabbable()
            page.evaluate("() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); }")
            for _ in range(30):
                page.keyboard.press("Tab")
                active = page.evaluate("""() => {
                    const a = document.activeElement;
                    return a && a.classList ? (a.className || '') : '';
                }""")
                assert "cursor-sign" not in str(active), active
            assert errors == [], errors

        # 390 mobile: mini secondary-window signs are never tabbable; the main
        # (small tier) sign becomes tabbable once idle.
        evm = Ev()
        _base3(evm, status="acting")
        evm.add("action", _click_data(1, hit=(600, 300), box=(560, 280, 80, 40)), "A-02", ts=iso_at(2))
        evm.add("action", _click_data(1, hit=(500, 300), box=(460, 280, 80, 40)), "A-01", ts=iso_at(2))
        srv.state.set_events(evm.events, hold_open=True)
        with open_page(browser, (390, 844)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            main_sign = page.locator('.window[data-case-id="A-01"] .cursor-sign')
            mini_sign = page.locator('.window[data-case-id="A-02"] .cursor-sign')
            expect(page.locator('.window[data-case-id="A-01"] .cursor')).to_be_visible()
            expect(page.locator('.window[data-case-id="A-02"] .cursor')).to_be_visible()
            assert page.locator('.window[data-case-id="A-02"]').get_attribute("data-arrow-size") == "mini"
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-02"] .cursor').classList.contains('is-idle')""", polling=40, timeout=2500)
            page.wait_for_function("""() => document.querySelector('.window[data-case-id="A-01"] .cursor').classList.contains('is-idle')""", polling=40, timeout=2500)
            assert mini_sign.evaluate("el => el.tabIndex") == -1
            assert mini_sign.get_attribute("aria-hidden") == "true"
            assert mini_sign.evaluate("el => getComputedStyle(el).display") == "none"
            assert main_sign.evaluate("el => el.tabIndex") == 0
            assert main_sign.get_attribute("aria-hidden") is None
            assert errors == [], errors


# ------------------------------------------------- T-086 N-13: swap keeps animations


@requires_chrome
def test_v3_swap_does_not_restart_running_ripple_or_focus_animation(browser):
    """T-085 N-13/R1: a user-initiated main-window swap reorders via CSS order
    + data-slot and never moves .window nodes, so running ripple/focus CSS
    animations are not restarted."""
    ev = Ev()
    _base3(ev, status="acting")
    with live_stub() as srv:
        srv.state.run_id = RUN_ID
        srv.state.set_events(ev.events, hold_open=True)
        with open_page(browser, (1440, 900)) as (page, errors):
            page.goto(f"{srv.base_url}/live/{RUN_ID}")
            expect(page.locator(".window")).to_have_count(3)
            _wait_frame(page, "A-01")
            _wait_frame(page, "A-02")
            _wait_frame(page, "A-03")
            page.evaluate("""() => {
                window.__animStarts = [];
                window.__winA01 = document.querySelector('.window[data-case-id="A-01"]');
                document.addEventListener('animationstart', (e) => {
                    const t = e.target;
                    if (!t || !t.classList) return;
                    if (t.classList.contains('ripple')) {
                        window.__animStarts.push({kind: 'ripple', step: t.dataset.step || '', name: e.animationName});
                    } else if (t.classList.contains('focus-box')) {
                        window.__animStarts.push({kind: 'focus-box', name: e.animationName});
                    }
                }, true);
            }""")
            win1 = page.locator('.window[data-case-id="A-01"]')
            # start a 320ms hit ring, then swap A-02 into the main slot mid-animation
            ev.push(srv, "action", _click_data(1, hit=(640, 400), box=(560, 376, 160, 48), name="保存"), "A-01", ts=iso_at(2))
            ripple = win1.locator(".ripple")
            expect(ripple).to_have_count(1, timeout=3000)
            page.wait_for_function("""() => window.__animStarts.some(a => a.kind === 'ripple' && a.step === '1')""", polling=15, timeout=2000)
            page.evaluate("""() => { document.querySelector('.window[data-case-id="A-02"] .stage').click(); }""")
            expect(page.locator('.window[data-case-id="A-02"]')).to_have_attribute("data-main", "true")
            expect(page.locator('.window[data-case-id="A-01"]')).to_have_attribute("data-main", "false")
            page.wait_for_function("""() => !document.querySelector('.window[data-case-id="A-01"] .ripple')""", polling=30, timeout=3000)
            starts = page.evaluate("() => window.__animStarts")
            assert len([a for a in starts if a["kind"] == "ripple" and a["step"] == "1"]) == 1, starts
            same_node = page.evaluate("""() => document.querySelector('.window[data-case-id="A-01"]') === window.__winA01""")
            assert same_node is True

            # start the focus-box enter animation, then swap A-03 to main
            ev.push(srv, "action", _fill_data(2, focus=(320, 240), box=(200, 200, 240, 80)), "A-01", ts=iso_at(3))
            fbox = win1.locator(".focus-box")
            expect(fbox).to_be_visible()
            page.wait_for_function("""() => window.__animStarts.some(a => a.kind === 'focus-box')""", polling=15, timeout=2000)
            focus_before = len([a for a in page.evaluate("() => window.__animStarts") if a["kind"] == "focus-box"])
            page.evaluate("""() => { document.querySelector('.window[data-case-id="A-03"] .stage').click(); }""")
            expect(page.locator('.window[data-case-id="A-03"]')).to_have_attribute("data-main", "true")
            page.wait_for_timeout(300)
            starts2 = page.evaluate("() => window.__animStarts")
            focus_after = len([a for a in starts2 if a["kind"] == "focus-box"])
            assert focus_before == 1 and focus_after == 1, starts2
            expect(fbox).to_be_visible()
            assert page.evaluate("""() => document.querySelector('.window[data-case-id="A-01"]') === window.__winA01""") is True
            assert errors == [], errors


# ------------------------------------------------- T-086 N-11: view.crop contract


def test_v3_view_crop_documented_as_future_contract_unit():
    """T-085 N-11: view.crop stays a reserved geometry contract; no producer
    writes it yet and the docs state it is inactive (not claimed supported)."""
    js = (LIVE_DIR / "live.js").read_text(encoding="utf-8")
    readme = (LIVE_DIR / "README.md").read_text(encoding="utf-8")
    doc = (REPO_ROOT / "docs" / "web" / "live-b1-b4.md").read_text(encoding="utf-8")
    assert "function viewGeometry" in js
    assert "view && view.crop" in js
    for text in (readme, doc):
        assert "view.crop" in text
        assert "未来契约" in text
        assert "暂未启用" in text
