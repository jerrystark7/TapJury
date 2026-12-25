"""Real-Chrome smoke tests for the T-027 v2 website and interactive report page.

These tests launch the real local Google Chrome (``channel="chrome"`` or
``TAPJURY_CHROME_PATH``) headless by default against a local stub server that
serves the real static files in ``web/``, the real read-only
``samples/replay-demo`` snapshot (registered as ``source="replay"``) and fake
contract-shaped API/run fixtures (``tests/report/web_fixtures.py``). They verify
rendering, keyboard / API wiring, real sample frames and historical
smoke2-buggy display compatibility — they are NOT live-model or real-product
end-to-end acceptance evidence. Chrome missing is skipped with an explicit
reason.
"""
from __future__ import annotations

import copy
import json
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

from report_fixtures import (
    ev,
    make_issue,
    make_run,
    make_verdict,
    standard_buggy_run,
    three_case_plan,
)
from tapjury.report import build_run_report
from web_fixtures import (
    MODEL_SETTINGS_STUB_JS,
    SAMPLE_REPLAY_DIR,
    StubServer,
    StubState,
    default_analyze_result,
    minimal_png,
    moves_replay_events_jsonl,
    ordered_replay_events_jsonl,
    prepare_smoke2_run,
    register_replay_sample,
    report_list_entry,
    report_run_info,
    synthetic_buggy_report,
    synthetic_empty_report,
    synthetic_good_report,
    synthetic_retest_report,
    write_run_fixture,
)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _chrome_launch_options() -> dict[str, Any]:
    options: dict[str, Any] = {"headless": os.environ.get("TAPJURY_HEADED") != "1"}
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
                    "跳过 T-027 真实浏览器冒烟"
                )
            raise
        try:
            yield browser
        finally:
            browser.close()


@contextmanager
def open_page(
    browser: Any,
    *,
    width: int = 1280,
    height: int = 900,
    reduced_motion: str | None = None,
) -> Iterator[tuple[Page, dict[str, list[str]]]]:
    context_options: dict[str, Any] = {"viewport": {"width": width, "height": height}, "locale": "zh-CN"}
    if reduced_motion:
        context_options["reduced_motion"] = reduced_motion
    context = browser.new_context(**context_options)
    page = context.new_page()
    page.set_default_timeout(9000)
    errors: dict[str, list[str]] = {"page": [], "console": []}
    page.on("pageerror", lambda exc: errors["page"].append(str(exc)))

    def on_console(message: Any) -> None:
        if message.type == "error":
            errors["console"].append(message.text)

    page.on("console", on_console)
    try:
        yield page, errors
    finally:
        context.close()


def wait_until(predicate: Callable[[], bool], timeout: float = 5.0, message: str = "") -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError(message or "condition not met before timeout")


def register_run(
    state: StubState,
    report: dict[str, Any],
    run_dir: Path,
    *,
    source: str = "run",
    status: str = "completed",
    has_live: bool = True,
    has_report: bool = True,
    retests: list[dict[str, Any]] | None = None,
    add_to_list: bool = True,
) -> None:
    run_id = str(report["run_id"])
    state.reports[run_id] = report
    state.run_infos[run_id] = report_run_info(
        report,
        status=status,
        source=source,
        has_live=has_live,
        has_report=has_report,
    )
    state.run_dirs[run_id] = run_dir
    if retests is not None:
        state.retests[run_id] = retests
    if add_to_list:
        state.runs.append(
            report_list_entry(
                report,
                status=status,
                source=source,
                has_live=has_live,
                has_report=has_report,
            )
        )


def assert_clean(errors: dict[str, list[str]], *, allow_http_errors: bool = False) -> None:
    assert errors["page"] == [], f"page JS errors: {errors['page']}"
    if allow_http_errors:
        unexpected = [msg for msg in errors["console"] if "Failed to load resource" not in msg]
        assert unexpected == [], f"non-HTTP console errors: {unexpected}"
    else:
        assert errors["console"] == [], f"console errors: {errors['console']}"


def _site_state(*, with_replay: bool = True, with_model_files: bool = True) -> StubState:
    state = StubState()
    if with_model_files:
        state.model_settings_js = MODEL_SETTINGS_STUB_JS
        state.model_settings_css = ""
    if with_replay:
        register_replay_sample(state)
    return state


def _wait_sample_ready(page: Page) -> None:
    page.wait_for_function(
        "() => { const img = document.querySelector('.sample-window[data-case-id=\"N-03\"] [data-sample-img]');"
        " return img && img.getAttribute('src') && img.complete && img.naturalWidth > 0; }",
        timeout=8000,
    )


def _open_more(page: Page) -> None:
    """Open the compact "更多" popover that holds 重看样例 / 重播搭建 / 倍速 / 看全图."""
    page.evaluate("() => { const d = document.querySelector('#demo-more'); if (d) d.open = true; }")
    page.wait_for_function(
        "() => { const b = document.querySelector('#sample-replay'); return b && b.offsetParent !== null; }"
    )


def _close_more(page: Page) -> None:
    page.evaluate("() => { const d = document.querySelector('#demo-more'); if (d) d.open = false; }")


def _click_more(page: Page, selector: str) -> None:
    _open_more(page)
    page.locator(selector).click()
    _close_more(page)


def _scroll_to_section(page: Page, selector: str) -> None:
    """Scroll in small steps so the 35% visibility trigger starts the relay animation."""
    page.evaluate(
        """async (sel) => {
          const el = document.querySelector(sel);
          if (!el) return;
          const target = Math.max(0, el.getBoundingClientRect().top + window.scrollY - 80);
          const step = Math.max(100, Math.floor(window.innerHeight * 0.3));
          let y = window.scrollY;
          while (Math.abs(y - target) > 2) {
            y += Math.sign(target - y) * Math.min(step, Math.abs(target - y));
            window.scrollTo(0, y);
            await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
          }
        }""",
        selector,
    )


def _expand_mobile_window(page: Page, case_id: str) -> None:
    button = page.locator(f'[data-expand="{case_id}"]')
    if button.count() and button.first.is_visible():
        button.first.click()
    else:
        page.locator(f'.sample-window[data-case-id="{case_id}"]').click()
    page.wait_for_function(
        """(cid) => {
          const w = document.querySelector('.sample-window[data-case-id="' + cid + '"]');
          return w && w.dataset.mobileActive === 'true' && w.querySelector('.sample-frame').clientWidth > 0;
        }""",
        arg=case_id,
    )
    page.wait_for_timeout(80)


def _set_sample_time(page: Page, ms: float) -> None:
    duration = float(page.locator("#hero-demo").get_attribute("data-sample-duration") or "0")
    assert duration > 0
    value = max(0, min(1000, round(ms / duration * 1000)))
    page.locator("#sample-scrub").evaluate(
        "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', {bubbles: true})); }",
        value,
    )
    page.wait_for_timeout(60)


def _use_moves_sample(state: StubState) -> None:
    run_id = register_replay_sample(state)
    state.run_file_overrides[(run_id, "live/events.jsonl")] = moves_replay_events_jsonl()


def _set_sample_step(page: Page, case_id: str, step: int, *, settle_ms: float = 0) -> None:
    value = page.evaluate(
        """([cid, step]) => {
          const scrub = document.querySelector('#sample-scrub');
          const win = document.querySelector('.sample-window[data-case-id="' + cid + '"]');
          if (!scrub || !win) return null;
          for (let v = 0; v <= 1000; v += 1) {
            scrub.value = String(v);
            scrub.dispatchEvent(new Event('input', {bubbles: true}));
            if (win.dataset.step === String(step)) return v;
          }
          return null;
        }""",
        [case_id, step],
    )
    assert value is not None, f"sample step {step} not found for {case_id}"
    if settle_ms:
        duration = float(page.locator("#hero-demo").get_attribute("data-sample-duration") or "0")
        assert duration > 0
        boundary_ms = (value / 1000.0) * duration
        target_ms = min(duration, boundary_ms + settle_ms)
        target_value = max(0, min(1000, round(target_ms / duration * 1000)))
        page.locator("#sample-scrub").evaluate(
            "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', {bubbles: true})); }",
            target_value,
        )
    page.wait_for_timeout(80)


def _sample_geometry(page: Page, case_id: str) -> dict[str, Any]:
    return page.evaluate(
        """(cid) => {
          const win = document.querySelector('.sample-window[data-case-id="' + cid + '"]');
          const frame = win.querySelector('.sample-frame');
          const canvas = win.querySelector('.frame-canvas');
          const ptr = win.querySelector('.sample-pointer');
          const tag = win.querySelector('.ptr-tag');
          const img = win.querySelector('[data-sample-img]');
          const fr = frame.getBoundingClientRect();
          const cr = canvas.getBoundingClientRect();
          const pr = ptr.getBoundingClientRect();
          const tr = tag.getBoundingClientRect();
          const frameLeft = fr.left + frame.clientLeft;
          const frameTop = fr.top + frame.clientTop;
          return {
            step: win.dataset.step || '',
            cropMode: win.dataset.cropMode || '',
            cropRegion: win.dataset.cropRegion || '',
            cropViewport: win.dataset.cropViewport || '',
            stepText: (win.querySelector('.window-step') || {}).textContent || '',
            src: img ? (img.getAttribute('src') || '') : '',
            frame: {left: frameLeft, top: frameTop, width: frame.clientWidth, height: frame.clientHeight},
            canvas: {left: cr.left, top: cr.top, width: cr.width, height: cr.height},
            pointer: {
              hidden: Boolean(ptr.hidden),
              visible: !ptr.hidden && pr.width > 0 && pr.height > 0,
              left: pr.left,
              top: pr.top,
              width: pr.width,
              height: pr.height,
              dataX: Number(ptr.dataset.x),
              dataY: Number(ptr.dataset.y),
              kind: ptr.dataset.kind || '',
              flipX: ptr.classList.contains('flip-x'),
              flipY: ptr.classList.contains('flip-y'),
            },
            tag: {
              left: tr.left,
              top: tr.top,
              width: tr.width,
              height: tr.height,
              text: tag ? tag.textContent || '' : '',
            },
          };
        }""",
        case_id,
    )


def _assert_target_visible(
    geo: dict[str, Any],
    *,
    viewport: tuple[float, float],
    box: tuple[float, float, float, float],
    point: tuple[float, float],
    tag_text: str,
) -> dict[str, tuple[float, float, float, float]]:
    width, height = viewport
    frame = geo["frame"]
    canvas = geo["canvas"]
    ptr = geo["pointer"]
    tag = geo["tag"]
    assert geo["cropMode"] == "target", geo
    assert geo["cropViewport"] == f"{int(width)}x{int(height)}", geo
    assert ptr["visible"] is True and ptr["hidden"] is False, geo

    def sx(vx: float) -> float:
        return canvas["left"] + (vx / width) * canvas["width"]

    def sy(vy: float) -> float:
        return canvas["top"] + (vy / height) * canvas["height"]

    # Real landing/pointer coordinates are never rewritten by cropping.
    assert abs(ptr["dataX"] - point[0]) <= 0.25, (ptr, point)
    assert abs(ptr["dataY"] - point[1]) <= 0.25, (ptr, point)
    tip_x, tip_y = sx(point[0]), sy(point[1])
    assert abs(ptr["left"] - tip_x) <= 1.5 and abs(ptr["top"] - tip_y) <= 1.5, (geo, tip_x, tip_y)

    tol = 1.0
    fx0, fy0 = frame["left"], frame["top"]
    fx1, fy1 = fx0 + frame["width"], fy0 + frame["height"]
    bx0, by0, bx1, by1 = sx(box[0]), sy(box[1]), sx(box[2]), sy(box[3])
    assert bx0 >= fx0 - tol and bx1 <= fx1 + tol, (box, bx0, bx1, fx0, fx1)
    assert by0 >= fy0 - tol and by1 <= fy1 + tol, (box, by0, by1, fy0, fy1)
    assert fx0 - tol <= tip_x <= fx1 + tol and fy0 - tol <= tip_y <= fy1 + tol, (tip_x, tip_y, frame)
    assert tag["text"] == tag_text, (tag, tag_text)
    assert tag["width"] > 0 and tag["height"] > 0
    assert tag["left"] >= fx0 - tol and tag["left"] + tag["width"] <= fx1 + tol, (tag, frame)
    assert tag["top"] >= fy0 - tol and tag["top"] + tag["height"] <= fy1 + tol, (tag, frame)
    vx0 = (fx0 - canvas["left"]) / canvas["width"] * width
    vx1 = (fx1 - canvas["left"]) / canvas["width"] * width
    vy0 = (fy0 - canvas["top"]) / canvas["height"] * height
    vy1 = (fy1 - canvas["top"]) / canvas["height"] * height
    assert vx0 <= box[0] + tol and vx1 >= box[2] - tol, (box, vx0, vx1)
    assert vy0 <= box[1] + tol and vy1 >= box[3] - tol, (box, vy0, vy1)
    return {"visibleViewport": (vx0, vy0, vx1, vy1)}


# ---------------------------------------------------------------------------
# Website v2
# ---------------------------------------------------------------------------


def test_site_v2_hero_interactive_immediately_and_decoration_non_interactive_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            assert _normalize(page.locator("#hero-title").inner_text()) == "AI 用户会 卡在哪一步？"
            assert page.locator("#hero-title br").count() == 1
            lede = _normalize(page.locator(".hero-lede").inner_text())
            assert lede == "输入网址，看他们一起试用。 点开问题，就能看到出错前后。"
            assert page.locator("#url-input").get_attribute("placeholder") == "粘贴你有权测试的网址"
            assert _normalize(page.locator(".url-label").inner_text()) == "测试网址"
            assert page.locator("#user-count").input_value() == "3"
            assert _normalize(page.locator("#plan-count-line").inner_text()) == "计划让 3 名 AI 用户试用"
            assert _normalize(page.locator("#start-button").inner_text()) == "开始测试"
            assert "看真实回放" in page.locator("#replay-button").inner_text()
            assert _normalize(page.locator("#options-panel summary").inner_text()) == "测试范围"
            model_button = _normalize(page.locator("#tj-model-settings-open").inner_text())
            assert "模型设置" in model_button
            assert "待配置" in model_button or "本次已就绪" in model_button or "需处理" in model_button
            # Decoration layer never intercepts pointers or screen readers.
            layer_info = page.evaluate(
                "() => { const el = document.querySelector('#tj-demo-layer');"
                " const cs = getComputedStyle(el); return {pe: cs.pointerEvents, aria: el.getAttribute('aria-hidden')}; }"
            )
            assert layer_info == {"pe": "none", "aria": "true"}
            # The input is directly hittable and accepts text while the demo is still running.
            hit = page.evaluate(
                "() => { const input = document.querySelector('#url-input');"
                " const r = input.getBoundingClientRect(); const el = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);"
                " return el === input || (el && el.closest && el.closest('.url-field') !== null); }"
            )
            assert hit is True
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "running"
            page.locator("#url-input").fill("http://127.0.0.1:8765/")
            assert page.locator("#url-input").input_value() == "http://127.0.0.1:8765/"
            # Focusing/typing immediately collapses decoration and pauses the sample.
            page.wait_for_function("() => document.querySelector('#tj-demo-layer').hidden === true")
            page.wait_for_function("() => document.querySelector('#hero-demo').dataset.demoState === 'sample'")
            assert _normalize(page.locator("#hero-title").inner_text()) == "AI 用户会 卡在哪一步？"
            # Count select updates subcopy immediately, including 5.
            page.locator("#user-count").select_option("5")
            assert _normalize(page.locator("#plan-count-line").inner_text()) == "计划让 5 名 AI 用户试用"
            page.locator("#user-count").select_option("1")
            assert _normalize(page.locator("#plan-count-line").inner_text()) == "计划让 1 名 AI 用户试用"
            assert state.find_requests("POST", "/api/analyze") == []
            assert state.find_requests("POST", "/api/runs") == []
            assert_clean(errors)


def test_site_v2_demo_controls_sample_frames_and_error_state_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            assert page.locator("#demo-mode-badge").is_visible()
            assert _normalize(page.locator("#demo-mode-badge").inner_text()) == "设计演示"
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "running"
            page.wait_for_selector("#demo-skip")
            page.locator("#demo-skip").click()
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "sample"
            assert page.locator("#demo-mode-badge").is_hidden()
            assert page.locator("#sample-title").is_visible()
            title_text = page.locator("#sample-title").inner_text()
            assert "样例回放 · 3 人" in title_text and "本地笔记" in title_text
            assert _normalize(page.locator("#sample-quality-badge").inner_text()) == "活动画面"
            _wait_sample_ready(page)
            srcs = page.locator("[data-sample-img]").evaluate_all("imgs => imgs.map(i => i.getAttribute('src'))")
            # 跳过 goes straight to the sample start state (step 0), not a later saved frame.
            assert srcs == [
                "/runs/r-20261222T123852Z-b13f/evidence/N-01/step-0000.png",
                "/runs/r-20261222T123852Z-b13f/evidence/N-02/step-0000.png",
                "/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0000.png",
            ]
            assert page.locator("#sample-scrub").input_value() == "0"
            assert _normalize(page.locator("#sample-toggle").inner_text()) == "继续"
            dims = page.locator("[data-sample-img]").evaluate_all(
                "imgs => imgs.map(i => [i.complete, i.naturalWidth, i.naturalHeight])"
            )
            assert all(d == [True, 1280, 800] for d in dims), dims
            assert all("步骤快照" in t and "第 0 步" in t for t in page.locator(".window-step").all_inner_texts())
            assert page.locator(".sample-pointer:visible").count() == 0
            assert page.locator(".sample-window[data-built='true']").count() == 3
            # New sample events include real `moves`: the pointer follows the
            # sampled path and the step is labelled 活动画面 instead of a static landing.
            _set_sample_step(page, "N-03", 7)
            n03_geo = _sample_geometry(page, "N-03")
            assert "活动画面" in n03_geo["stepText"] and "第 7 步" in n03_geo["stepText"]
            assert "N-03/step-0007.png" in n03_geo["src"]
            assert n03_geo["pointer"]["visible"] is True
            assert n03_geo["pointer"]["kind"] == "hit"
            step_texts = page.locator(".window-step").all_inner_texts()
            assert any("活动画面" in t for t in step_texts), step_texts
            # Back to start: no landing pointer at step 0.
            _set_sample_time(page, 0)
            assert page.locator('.sample-window[data-case-id="N-03"] [data-landing="N-03"]').is_hidden()
            # Replaying the build clears sample pointers/steps/frames first.
            _click_more(page, "#sample-replay")
            page.wait_for_timeout(150)
            _click_more(page, "#demo-replay")
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "running"
            assert page.locator("#tj-demo-layer").is_visible()
            assert page.locator("#sample-title").is_hidden()
            assert page.locator("#sample-quality-badge").is_hidden()
            assert page.locator(".sample-pointer:visible").count() == 0
            assert page.locator(".window-step").all_inner_texts() == ["", "", ""]
            assert page.locator("[data-sample-img]").evaluate_all("imgs => imgs.map(i => i.getAttribute('src'))") == [None, None, None]
            page.locator("#demo-skip").click()
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "sample"
            assert page.locator("#sample-scrub").input_value() == "0"
            # Rapid switching never overlaps replays or throws.
            _click_more(page, "#sample-replay")
            page.wait_for_timeout(120)
            page.locator("#sample-toggle").click()
            _click_more(page, "#sample-replay")
            _click_more(page, "#demo-replay")
            page.locator("#demo-skip").click()
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "sample"
            assert state.find_requests("POST", "/api/analyze") == []
            assert state.find_requests("POST", "/api/runs") == []
            assert_clean(errors)


def test_site_v2_sample_unavailable_never_uses_visitor_run_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = _site_state(with_replay=False)
    buggy = synthetic_buggy_report()
    run_dir = write_run_fixture(tmp_path, buggy)
    register_run(state, buggy, run_dir, source="run", has_report=True, has_live=True)
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_selector("#sample-error:not([hidden])")
            error_text = _normalize(page.locator("#sample-error").inner_text())
            assert "样例暂不可用" in error_text and "重试" in error_text
            # No visitor-run evidence was fetched for the homepage sample.
            requested = [item["path"] for item in state.requests]
            assert not any("r-buggy" in path for path in requested), requested
            # Form remains usable and no analyze/run was triggered.
            page.locator("#url-input").fill("http://127.0.0.1:8765/")
            page.locator("#user-count").select_option("4")
            assert _normalize(page.locator("#plan-count-line").inner_text()) == "计划让 4 名 AI 用户试用"
            assert state.find_requests("POST", "/api/analyze") == []
            # Retry recovers once the fixed sample is available.
            register_replay_sample(state)
            page.locator("#sample-retry").click()
            _wait_sample_ready(page)
            assert page.locator("#sample-error").is_hidden()
            assert "样例回放 · 3 人" in page.locator("#sample-title").inner_text()
            assert "本地笔记" in page.locator("#sample-title").inner_text()
            assert_clean(errors)


def test_site_v2_focus_pauses_sample_and_reduced_motion_shows_final_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.locator("#demo-skip").click()
            _wait_sample_ready(page)
            _click_more(page, "#sample-replay")
            page.wait_for_timeout(150)
            assert _normalize(page.locator("#sample-toggle").inner_text()) == "暂停"
            page.locator("#url-input").focus()
            page.locator("#url-input").type("http://127.0.0.1:8765/")
            assert _normalize(page.locator("#sample-toggle").inner_text()) in ("继续", "重看")
            frame_before = page.locator('.sample-window[data-case-id="N-03"] [data-sample-img]').get_attribute("src")
            scrub_before = page.locator("#sample-scrub").input_value()
            page.wait_for_timeout(350)
            assert page.locator('.sample-window[data-case-id="N-03"] [data-sample-img]').get_attribute("src") == frame_before
            assert page.locator("#sample-scrub").input_value() == scrub_before
            assert page.locator("#url-input").input_value() == "http://127.0.0.1:8765/"
            assert page.locator("#tj-demo-layer").is_hidden()
            assert_clean(errors)

        with open_page(chrome_browser, width=1440, height=900, reduced_motion="reduce") as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_function("() => document.querySelector('#hero-demo').dataset.demoState === 'sample'")
            assert page.locator("#tj-demo-layer").is_hidden()
            assert page.locator("#demo-mode-badge").is_hidden()
            _wait_sample_ready(page)
            assert _normalize(page.locator("#sample-title").inner_text()) == "样例回放 · 3 人 · 本地笔记"
            # No autoplay under reduced motion; manual step/scrub controls remain.
            assert _normalize(page.locator("#sample-toggle").inner_text()) == "继续"
            src_before = page.locator('.sample-window[data-case-id="N-03"] [data-sample-img]').get_attribute("src")
            page.wait_for_timeout(300)
            assert page.locator('.sample-window[data-case-id="N-03"] [data-sample-img]').get_attribute("src") == src_before
            assert page.locator("#sample-scrub").is_visible()
            for section_id in ("evidence-north", "fix-first", "skill"):
                assert page.locator("#" + section_id).get_attribute("data-state") == "done"
            assert page.locator("#evidence-north .diff-annotation").first.is_visible()
            # Manual scrubbing still works without motion.
            page.locator("#sample-scrub").evaluate(
                "el => { el.value = '0'; el.dispatchEvent(new Event('input', {bubbles: true})); }"
            )
            page.wait_for_function(
                "() => document.querySelector('.sample-window[data-case-id=\"N-03\"] [data-sample-img]').getAttribute('src').endsWith('/evidence/N-03/step-0000.png')"
            )
            assert_clean(errors)


def test_site_v2_model_settings_gating_analyze_plan_and_confirm_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_function("() => Boolean(window.TapJuryModelSettings)")
            page.locator("#url-input").fill("http://127.0.0.1:8765/")
            page.locator("#options-panel summary").click()
            page.locator("#include-input").fill("记录今天的安排")
            page.locator("#feature-input").fill("筛选与回看")
            page.locator("#exclude-input").fill("账号设置\n分享")
            page.locator("#user-count").select_option("5")
            assert _normalize(page.locator("#plan-count-line").inner_text()) == "计划让 5 名 AI 用户试用"

            # Status copy reacts to the model-settings change event.
            page.evaluate(
                "() => window.dispatchEvent(new CustomEvent('tj-model-settings-change', {detail: {status: 'needs_attention'}}))"
            )
            assert _normalize(page.locator("#tj-model-settings-status").inner_text()) == "需处理"
            page.evaluate(
                "() => window.dispatchEvent(new CustomEvent('tj-model-settings-change', {detail: {ready: false}}))"
            )
            assert _normalize(page.locator("#tj-model-settings-status").inner_text()) == "待配置"
            page.evaluate(
                "() => window.dispatchEvent(new CustomEvent('tj-model-settings-change', {detail: {status: 'ready'}}))"
            )
            assert _normalize(page.locator("#tj-model-settings-status").inner_text()) == "本次已就绪"

            # Model not ready: open settings with preserved-form context; no analyze/run.
            page.evaluate("() => { window.__modelStub.ready = false; }")
            page.locator("#start-button").click()
            page.wait_for_function("() => window.__modelStub.opens.length === 1")
            opened = page.evaluate("() => window.__modelStub.opens[0]")
            assert opened == {
                "reason": "need-model",
                "context": "返回网页测试 · 已保留网址、目标和 5 人设置",
            }
            assert state.find_requests("POST", "/api/analyze") == []
            assert state.find_requests("POST", "/api/runs") == []
            assert page.locator("#url-input").input_value() == "http://127.0.0.1:8765/"
            assert page.locator("#user-count").input_value() == "5"
            assert page.locator("#include-input").input_value() == "记录今天的安排"
            assert _normalize(page.locator("#tj-model-settings-status").inner_text()) == "待配置"
            assert "尚未开始" in page.locator("#analyze-status").inner_text()

            # Ready: analyze includes model_config; preview shows must/users/estimated usage.
            page.evaluate("() => { window.__modelStub.ready = true; }")
            page.locator("#start-button").click()
            page.wait_for_selector("#plan-preview:not([hidden])")
            analyze_reqs = state.find_requests("POST", "/api/analyze")
            assert len(analyze_reqs) == 1
            body = analyze_reqs[0]["body"]
            assert body["url"] == "http://127.0.0.1:8765/"
            assert body["user_count"] == 5
            assert body["include"] == ["记录今天的安排", "筛选与回看"]
            assert body["exclude"] == ["账号设置", "分享"]
            assert body["app"] is None
            assert body["model_config"] == {"deepseek": {"model": "deepseek-chat", "api_key": "test-key"}}
            assert _normalize(page.locator("#tj-model-settings-status").inner_text()) == "本次已就绪"
            plan_text = _normalize(page.locator("#plan-preview").inner_text())
            assert "计划让 5 名 AI 用户试用" in plan_text
            assert "已选必测 3 项" in plan_text
            assert "小禾" in plan_text and "安安" in plan_text
            assert "A-01" in plan_text and "A-04" in plan_text
            assert "预计用量" in plan_text
            assert "金额暂无法估算" in plan_text
            assert "本地隔离 Chrome" in page.locator("#plan-mode").inner_text()
            assert "DeepSeek" in page.locator("#plan-mode").inner_text()
            assert "拟使用" in page.locator("#plan-mode").inner_text()
            # Secret never rendered into the page.
            assert "test-key" not in page.locator("body").inner_text()

            page.locator("#confirm-run-button").click()
            page.wait_for_url(lambda url: "/live/r-new-1" in url)
            assert "run_id=r-new-1" in page.locator("#live-stub").inner_text()
            run_reqs = state.find_requests("POST", "/api/runs")
            assert len(run_reqs) == 1
            assert run_reqs[0]["body"]["model_config"] == {
                "deepseek": {"model": "deepseek-chat", "api_key": "test-key"}
            }
            plan = run_reqs[0]["body"]["plan"]
            assert plan["target"]["entry"] == "http://127.0.0.1:8765/"
            assert len(plan["users"]) == 5
            assert_clean(errors)


def test_site_v2_graceful_degradation_without_model_settings_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state(with_model_files=False)
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.locator("#demo-skip").click()
            _wait_sample_ready(page)
            # Model settings module is absent: page still works; note explains the gap.
            page.locator("#tj-model-settings-open").click()
            page.wait_for_selector("#model-settings-note:not([hidden])")
            note = _normalize(page.locator("#model-settings-note").inner_text())
            assert "model-settings.js" in note
            page.locator("#url-input").fill("http://127.0.0.1:8765/")
            page.locator("#user-count").select_option("2")
            assert _normalize(page.locator("#plan-count-line").inner_text()) == "计划让 2 名 AI 用户试用"
            page.locator("#start-button").click()
            page.wait_for_function(
                "() => document.querySelector('#analyze-status').textContent.includes('尚未开始')"
            )
            assert state.find_requests("POST", "/api/analyze") == []
            assert state.find_requests("POST", "/api/runs") == []
            assert page.locator("#url-input").input_value() == "http://127.0.0.1:8765/"
            assert page.locator("#user-count").input_value() == "2"
            assert "样例回放 · 3 人" in page.locator("#sample-title").inner_text()
            assert_clean(errors, allow_http_errors=True)


def test_site_v2_viewports_no_overflow_and_mobile_thumb_selection_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        for width, height in ((1440, 900), (1280, 800)):
            with open_page(chrome_browser, width=width, height=height, reduced_motion="reduce") as (page, errors):
                page.goto(srv.url("/"), wait_until="domcontentloaded")
                _wait_sample_ready(page)
                metrics = page.evaluate(
                    "() => ({scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth})"
                )
                assert metrics["scrollWidth"] <= metrics["innerWidth"] + 1, metrics
                assert page.locator(".sample-window:visible").count() == 3
                assert page.locator("#mobile-thumbs").is_hidden()
                assert page.locator("#mobile-menu-button").is_hidden()
                assert page.locator("#site-nav").is_visible()
                # §3.1 desktop composition: two upper windows aligned, full-width lower window.
                geom = page.locator(".sample-window").evaluate_all(
                    "els => els.map(el => { const r = el.getBoundingClientRect(); return { id: el.dataset.caseId, l: Math.round(r.left), t: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height) }; })"
                )
                by_id = {item["id"]: item for item in geom}
                assert by_id["N-01"]["t"] == by_id["N-02"]["t"], geom
                assert by_id["N-01"]["w"] == by_id["N-02"]["w"], geom
                assert by_id["N-01"]["h"] == by_id["N-02"]["h"], geom
                assert by_id["N-03"]["w"] == by_id["N-01"]["w"] + by_id["N-02"]["w"] + 16, geom
                assert by_id["N-03"]["t"] == by_id["N-01"]["t"] + by_id["N-01"]["h"] + 16, geom
                assert (by_id["N-01"]["w"], by_id["N-01"]["h"], by_id["N-03"]["h"]) == ((360, 260, 324) if width == 1440 else (328, 240, 288)), geom
                assert_clean(errors)

        for width, height in ((390, 844), (320, 700)):
            with open_page(chrome_browser, width=width, height=height, reduced_motion="reduce") as (page, errors):
                page.goto(srv.url("/"), wait_until="domcontentloaded")
                _wait_sample_ready(page)
                metrics = page.evaluate(
                    "() => ({scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth})"
                )
                assert metrics["scrollWidth"] <= metrics["innerWidth"] + 1, metrics
                assert page.locator("#mobile-menu-button").is_visible()
                assert page.locator("#site-nav").is_hidden()
                page.locator("#mobile-menu-button").click()
                assert page.locator("#site-nav").is_visible()
                page.keyboard.press("Escape")
                assert page.locator("#site-nav").is_hidden()
                # §3.1 mobile: all three windows on screen (174×120 top, 358-ish×188 lower).
                assert page.locator(".sample-window:visible").count() == 3
                assert page.locator('.sample-window[data-mobile-active="true"]').get_attribute("data-case-id") == "N-03"
                assert page.locator("#mobile-thumbs").is_hidden()
                page.locator('.sample-window[data-case-id="N-01"] .window-name').is_visible()
                before = page.locator('.sample-window[data-case-id="N-01"]').bounding_box()
                assert before and before["height"] < 160, before
                _expand_mobile_window(page, "N-01")
                assert page.locator('.sample-window[data-mobile-active="true"]').get_attribute("data-case-id") == "N-01"
                after = page.locator('.sample-window[data-case-id="N-01"]').bounding_box()
                assert after and after["height"] > before["height"] + 40, (before, after)
                assert page.locator('.sample-window[data-case-id="N-03"]').bounding_box()["height"] < 160
                assert page.locator('.sample-window[data-case-id="N-01"] .window-name').is_visible()
                metrics = page.evaluate(
                    "() => ({scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth})"
                )
                assert metrics["scrollWidth"] <= metrics["innerWidth"] + 1, metrics
                start_box = page.locator("#start-button").bounding_box()
                assert start_box and start_box["height"] >= 44
                assert page.locator("#url-input").is_visible()
                assert_clean(errors)


def test_site_v2_scroll_sections_final_states_evidence_and_issue_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.locator("#demo-skip").click()
            _wait_sample_ready(page)

            # Section 1: real evidence frames side by side, annotations toggle, original links.
            assert _normalize(page.locator("#evidence-title").inner_text()) == "保存时是北门，重开后成了东门。"
            _scroll_to_section(page, "#evidence-north")
            page.wait_for_function("() => document.querySelector('#evidence-north').dataset.state === 'done'", timeout=6000)
            assert page.locator("#evidence-north").get_attribute("data-play-count") == "1"
            ev_text = _normalize(page.locator("#evidence-north").inner_text())
            assert "第 7 步" in ev_text and "+15s" in ev_text and "第 8 步" in ev_text and "+16s" in ev_text
            assert "第 9 步" in ev_text and "+17s" in ev_text
            signs = page.locator("#evidence-north [data-evidence-sign]")
            assert signs.count() == 2
            assert "E09" in signs.nth(0).inner_text() and "第 7 步" in signs.nth(0).inner_text()
            assert "E10" in signs.nth(1).inner_text() and "第 9 步" in signs.nth(1).inner_text()
            assert "关闭" in page.locator("[data-close-mark]").inner_text()
            ev_srcs = page.locator("#evidence-compare .evidence-canvas > img[data-evidence-img]").evaluate_all(
                "imgs => imgs.map(i => i.getAttribute('src'))"
            )
            assert "samples/replay-demo/evidence/N-03/step-0007.png" in [
                img.get_attribute("data-sample-path") for img in page.locator("#evidence-north [data-evidence-img]").all()
            ]
            assert ev_srcs == [
                "/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0007.png",
                "/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0009.png",
            ]
            save_proof_srcs = page.locator("#evidence-north .save-proof img").evaluate_all(
                "imgs => imgs.map(i => i.getAttribute('src'))"
            )
            assert save_proof_srcs == ["/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0007.png"]
            page.wait_for_function(
                "() => [...document.querySelectorAll('#evidence-north [data-evidence-img]')].every(i => i.complete && i.naturalWidth === 1280 && i.naturalHeight === 800)"
            )
            orig_hrefs = page.locator("#evidence-north a[data-evidence-original]").evaluate_all(
                "links => links.map(a => a.getAttribute('href'))"
            )
            assert orig_hrefs == [
                "/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0007.png",
                "/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0009.png",
            ]
            cap_text = _normalize(page.locator("#evidence-compare").inner_text())
            assert "保存后 · E09 · 第 7 步 · +15 秒" in cap_text, cap_text
            assert "重开后 · E10 · 第 9 步 · +17 秒" in cap_text, cap_text
            assert "E11" not in cap_text and "+11 秒" not in cap_text and "+13 秒" not in cap_text, cap_text
            assert "北门" in page.locator(".diff-tag").first.inner_text()
            assert "东门" in page.locator(".diff-tag").nth(1).inner_text()
            assert page.locator("#evidence-compare .diff-annotation").first.is_visible()
            page.locator("#evidence-annotations-toggle").click()
            assert page.locator("#evidence-annotations-toggle").get_attribute("aria-pressed") == "true"
            assert _normalize(page.locator("#evidence-annotations-toggle").inner_text()) == "显示标注"
            assert page.locator("#evidence-compare .diff-annotation").first.is_hidden()
            page.locator("#evidence-annotations-toggle").click()
            assert page.locator("#evidence-compare .diff-annotation").first.is_visible()
            # Returning to the section keeps the state and never replays.
            page.evaluate("() => window.scrollTo(0, 0)")
            page.wait_for_timeout(150)
            _scroll_to_section(page, "#evidence-north")
            page.wait_for_timeout(200)
            assert page.locator("#evidence-north").get_attribute("data-play-count") == "1"
            assert page.locator("#evidence-north").get_attribute("data-state") == "done"

            # Section 2: P0 row is expanded by default; toggle still works; no auto-check.
            assert _normalize(page.locator("#fix-title").inner_text()) == "先修这一次内容回退。"
            _scroll_to_section(page, "#fix-first")
            page.wait_for_function("() => document.querySelector('#fix-first').dataset.state === 'done'", timeout=6000)
            assert page.locator("#fix-first").get_attribute("data-play-count") == "1"
            row_text = _normalize(page.locator("#p0-row").inner_text())
            assert "P0" in row_text
            assert "保存成功后重开，修改丢失" in row_text
            assert "影响 1 人" in row_text
            assert "收起" in row_text
            assert page.locator("#issue-detail").is_visible()
            assert page.locator("#issue-toggle").get_attribute("aria-expanded") == "true"
            assert page.locator("#example-handle-checkbox").is_disabled()
            assert page.locator("#example-handle-checkbox").is_checked() is False
            page.wait_for_function(
                "() => [...document.querySelectorAll('#evidence-tag img')].every(i => i.complete && i.naturalWidth === 1280)"
            )
            detail_text = _normalize(page.locator("#issue-detail").inner_text())
            for word in ("预期", "实际", "复现", "建议", "原证据", "查看复测方法", "示例只读，不代勾选", "再试这一项"):
                assert word in detail_text, word
            assert "周六在北门集合" in detail_text and "周六在东门集合" in detail_text
            assert "E08" in detail_text and "第 0 步" in detail_text and "+04 秒" in detail_text
            assert "E09 · 第 7 步" in detail_text and "+15 秒" in detail_text and "step-0007.png" in detail_text
            assert "E10 · 第 9 步" in detail_text and "+17 秒" in detail_text and "step-0009.png" in detail_text
            assert "第 8 步（+16 秒）关闭应用" in detail_text
            assert "E11" not in detail_text
            assert page.locator("#issue-detail a[data-evidence-original]").count() == 2
            assert page.locator("#example-handle-checkbox").is_checked() is False
            assert page.locator("[data-retest-cue]").evaluate("el => el.classList.contains('is-marked')") is True
            # Collapse / expand toggle still works and never checks the example box.
            page.locator("#issue-toggle").click()
            assert page.locator("#issue-detail").is_hidden()
            assert page.locator("#issue-toggle").get_attribute("aria-expanded") == "false"
            assert _normalize(page.locator("#issue-toggle").inner_text()) == "展开"
            page.locator("#issue-toggle").click()
            assert page.locator("#issue-detail").is_visible()
            assert page.locator("#issue-toggle").get_attribute("aria-expanded") == "true"
            assert page.locator("#example-handle-checkbox").is_checked() is False
            page.locator("#retest-method summary").click()
            assert "相同 case_id" in page.locator("#retest-method").inner_text()

            # Section 3: schematic message, live/report/retest entries, truthful hosts, footer.
            assert _normalize(page.locator("#agent-title").inner_text()) == "让 Agent 把实况发给你。"
            _scroll_to_section(page, "#skill")
            page.wait_for_function("() => document.querySelector('#skill').dataset.state === 'done'", timeout=6000)
            assert page.locator("#skill").get_attribute("data-play-count") == "1"
            agent_text = _normalize(page.locator("#skill").inner_text())
            assert "调用示意" in agent_text
            assert _normalize(page.locator("#schematic-message-text").inner_text()) == "试用笔记的保存与重开"
            assert "不会执行真实命令" in agent_text
            assert "示意无真实宿主成功标志" in agent_text
            assert page.locator("#sample-live-link").get_attribute("href") == "/live/r-20261222T123852Z-b13f?replay=1"
            assert page.locator("#sample-report-link").get_attribute("href") == "/report/r-20261222T123852Z-b13f"
            assert page.locator("#sample-retest-link").get_attribute("href") == "/report/r-20261222T123852Z-b13f#issues-section"
            assert page.locator("#host-notes").get_attribute("open") is None
            page.locator("#host-notes summary").click()
            hosts_text = _normalize(page.locator("#host-notes").inner_text())
            assert "Codex" in hosts_text and "Claude Code" in hosts_text and "DeepSeek Harness" in hosts_text
            assert "尚未实测/未验收" in hosts_text
            assert page.locator("footer a[href='/site/docs.html']").count() >= 1
            assert page.locator("footer a[href='/site/docs.html#privacy']").count() == 1
            assert page.locator("footer a[href='https://github.com/jerrystark7/TapJury']").count() == 1
            assert "试试我的网址" in _normalize(page.locator("footer").inner_text())
            assert_clean(errors)


def test_site_v2_fast_scroll_and_background_pause_real_chrome(chrome_browser: Any) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.locator("#demo-skip").click()
            _wait_sample_ready(page)
            # Fast-scroll past every narrative section: no scroll hijack, sections end readable.
            page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(300)
            for section_id in ("evidence-north", "fix-first", "skill"):
                assert page.locator("#" + section_id).get_attribute("data-state") == "done"
            page.evaluate("() => window.scrollTo(0, 0)")
            page.wait_for_timeout(200)
            # Returning to top does not replay the hero build demo.
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "sample"
            assert page.locator("#tj-demo-layer").is_hidden()
            # Backgrounding the tab pauses sample playback instead of letting it run on.
            _click_more(page, "#sample-replay")
            page.wait_for_timeout(120)
            assert _normalize(page.locator("#sample-toggle").inner_text()) == "暂停"
            page.evaluate(
                "() => { Object.defineProperty(document, 'hidden', {value: true, configurable: true});"
                " Object.defineProperty(document, 'visibilityState', {value: 'hidden', configurable: true});"
                " document.dispatchEvent(new Event('visibilitychange')); }"
            )
            page.wait_for_timeout(120)
            assert _normalize(page.locator("#sample-toggle").inner_text()) in ("继续", "重看")
            assert_clean(errors)


def test_site_v2_demo_handoff_single_label_placeholders_and_ordered_start_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.evaluate(
                """() => {
                  window.__tjHistory = { demoStates: [], steps: {}, pointerNames: {} };
                  const hero = document.querySelector('#hero-demo');
                  const record = () => {
                    const state = hero.dataset.demoState;
                    if (state && window.__tjHistory.demoStates[window.__tjHistory.demoStates.length - 1] !== state) {
                      window.__tjHistory.demoStates.push(state);
                    }
                    document.querySelectorAll('.sample-window').forEach((w) => {
                      const cid = w.dataset.caseId;
                      const step = w.dataset.step;
                      const stateNow = hero.dataset.demoState;
                      if (step !== undefined && step !== '') {
                        const arr = window.__tjHistory.steps[cid] || (window.__tjHistory.steps[cid] = []);
                        const last = arr[arr.length - 1];
                        if (!last || last.step !== Number(step)) {
                          arr.push({ step: Number(step), state: stateNow });
                        }
                      }
                    });
                    const counts = {};
                    document.querySelectorAll('.ptr-tag').forEach((tag) => {
                      const el = tag.closest('.demo-pointer, .sample-pointer');
                      if (!el) return;
                      const rect = el.getBoundingClientRect();
                      const cs = getComputedStyle(el);
                      if (rect.width <= 0 || cs.visibility === 'hidden' || cs.display === 'none') return;
                      const name = tag.textContent.trim();
                      counts[name] = (counts[name] || 0) + 1;
                    });
                    Object.keys(counts).forEach((name) => {
                      const arr = window.__tjHistory.pointerNames[name] || (window.__tjHistory.pointerNames[name] = []);
                      arr.push(counts[name]);
                    });
                  };
                  const observer = new MutationObserver(record);
                  observer.observe(document.querySelector('#hero-demo'), {
                    subtree: true,
                    attributes: true,
                    attributeFilter: ['data-step', 'data-demo-state', 'src'],
                  });
                  observer.observe(document.querySelector('#tj-demo-layer'), {
                    subtree: true,
                    attributes: true,
                    attributeFilter: ['style', 'hidden', 'class'],
                  });
                  window.__tjRecord = record;
                  record();
                }"""
            )
            # During the 0–3320 ms build: sketches only, one stage label, one pointer per persona,
            # no sample frame/pointer/step text on stage together with the demo cursors.
            assert page.locator("#demo-mode-badge").is_visible()
            assert _normalize(page.locator("#demo-mode-badge").inner_text()) == "设计演示"
            assert "跳过搭建" in _normalize(page.locator("#demo-stage-status").inner_text())
            assert page.locator("#sample-title").is_hidden()
            assert "样例回放" not in page.locator("#hero-demo").inner_text()
            assert page.locator("#sample-quality-badge").is_hidden()
            assert page.locator(".sample-pointer:visible").count() == 0
            assert page.locator(".sample-window .frame-placeholder").count() == 0
            for _ in range(3):
                page.wait_for_timeout(360)
                # The first window starts at 410 ms with a 0×0 box and grows over the
                # next frames; wait for a non-empty started sketch so a slow tick that
                # lands just before/at the start does not race the assertions below.
                page.wait_for_function(
                    "() => [...document.querySelectorAll('.sample-window[data-build-started=\"true\"] .sketch')].some((s) => {"
                    " const r = s.getBoundingClientRect(); const cs = getComputedStyle(s);"
                    " return r.width > 1 && r.height > 1 && cs.display !== 'none' && cs.visibility !== 'hidden'; })",
                    timeout=2000,
                )
                if page.locator("#hero-demo").get_attribute("data-demo-state") == "sample":
                    break
                assert _normalize(page.locator("#demo-mode-badge").inner_text()) == "设计演示"
                assert page.locator("#sample-title").is_hidden()
                assert "样例回放" not in page.locator("#hero-demo").inner_text()
                assert page.locator("#sample-quality-badge").is_hidden()
                assert page.locator(".sample-pointer:visible").count() == 0
                assert page.locator(".sample-window .frame-canvas").evaluate_all(
                    "els => els.every(el => getComputedStyle(el).visibility === 'hidden')"
                )
                assert page.locator("[data-sample-img]").evaluate_all(
                    "imgs => imgs.every(img => !img.getAttribute('src'))"
                )
                assert page.locator(".window-step").all_inner_texts() == ["", "", ""]
                assert page.locator(".sample-window[data-build-started='true']").count() >= 1
                assert page.locator(".sample-window .sketch:visible").count() >= 1
                visible_tags = page.locator(".ptr-tag:visible").all_inner_texts()
                for name in ("小禾", "阿迅", "小岚"):
                    assert visible_tags.count(name) <= 1, visible_tags
                history_during = page.evaluate("() => window.__tjHistory")
                assert all(
                    entry["state"] != "demo"
                    for arr in history_during["steps"].values()
                    for entry in arr
                )

            page.wait_for_function("() => document.querySelector('#hero-demo').dataset.demoState === 'sample'", timeout=6000)
            assert page.locator("#demo-mode-badge").is_hidden()
            assert page.locator("#tj-demo-layer").is_hidden()
            assert page.locator("#sample-title").is_visible()
            title_text = page.locator("#sample-title").inner_text()
            assert "样例回放 · 3 人" in title_text and "本地笔记" in title_text
            assert "设计演示" not in page.locator("#hero-demo").inner_text()
            assert page.locator(".demo-pointer:visible").count() == 0
            # Sample timeline starts from step 0 and later events advance in order (never backwards).
            page.wait_for_function(
                "() => Object.values(window.__tjHistory.steps).some(arr => arr.some(e => e.step >= 1))",
                timeout=5000,
            )
            history = page.evaluate("() => window.__tjHistory")
            assert "sample" in history["demoStates"] and "running" in history["demoStates"]
            for cid in ("N-01", "N-02", "N-03"):
                entries = history["steps"].get(cid) or []
                assert entries, cid
                assert all(e["state"] == "sample" for e in entries), (cid, entries)
                steps = [e["step"] for e in entries]
                assert steps[0] == 0, (cid, steps)
                assert steps == sorted(steps), (cid, steps)
            for name, counts in history["pointerNames"].items():
                assert max(counts) <= 1, (name, counts)

            # 重播搭建 hides sample pointers/steps again before replaying the build; 跳过 returns to step 0.
            _click_more(page, "#demo-replay")
            page.wait_for_timeout(120)
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "running"
            assert page.locator("#demo-mode-badge").is_visible()
            assert page.locator("#sample-title").is_hidden()
            assert page.locator(".sample-pointer:visible").count() == 0
            assert page.locator(".window-step").all_inner_texts() == ["", "", ""]
            assert page.locator("[data-sample-img]").evaluate_all(
                "imgs => imgs.every(img => !img.getAttribute('src'))"
            )
            page.locator("#demo-skip").click()
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "sample"
            assert page.locator("#sample-scrub").input_value() == "0"
            assert _normalize(page.locator("#sample-toggle").inner_text()) == "继续"
            _wait_sample_ready(page)
            srcs = page.locator("[data-sample-img]").evaluate_all("imgs => imgs.map(i => i.getAttribute('src'))")
            assert all(src.endswith("/step-0000.png") for src in srcs), srcs
            assert page.locator(".sample-pointer:visible").count() == 0
            page.wait_for_timeout(350)
            assert page.locator("[data-sample-img]").evaluate_all(
                "imgs => imgs.map(i => i.getAttribute('src'))"
            ) == srcs, "skip must land on the paused sample start state"
            assert_clean(errors)


def test_site_v2_frame_crop_pointer_label_bounds_and_mobile_evidence_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state(with_replay=False)
    _use_moves_sample(state)
    with StubServer(state) as srv:
        for width, height in ((1440, 900), (1280, 800)):
            with open_page(chrome_browser, width=width, height=height, reduced_motion="reduce") as (page, errors):
                page.goto(srv.url("/"), wait_until="domcontentloaded")
                _wait_sample_ready(page)
                _set_sample_time(page, 1000)
                ratio = page.evaluate(
                    "() => { const f = document.querySelector('.sample-window[data-case-id=\"N-03\"] .sample-frame').getBoundingClientRect();"
                    " const c = document.querySelector('.sample-window[data-case-id=\"N-03\"] .frame-canvas').getBoundingClientRect();"
                    " return c.width / f.width; }"
                )
                assert ratio > 1.4, f"expected zoomed local crop at {width}px, got {ratio}"
                srcs = page.locator("[data-sample-img]").evaluate_all("imgs => imgs.map(i => i.getAttribute('src'))")
                assert srcs == [
                    "/runs/r-20261222T123852Z-b13f/evidence/N-01/step-0004.png",
                    "/runs/r-20261222T123852Z-b13f/evidence/N-02/step-0003.png",
                    "/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0007.png",
                ]
                full_link = page.locator('.sample-window[data-case-id="N-03"] [data-full-link]')
                assert "局部 · 查看全图" in _normalize(full_link.inner_text())
                assert full_link.get_attribute("href") == "/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0007.png"
                assert full_link.get_attribute("target") == "_blank"
                for cid in ("N-01", "N-02", "N-03"):
                    win = page.locator(f'.sample-window[data-case-id="{cid}"]')
                    assert win.get_attribute("data-crop-mode") == "target"
                    frame_box = win.locator(".sample-frame").bounding_box()
                    tag_box = win.locator(".ptr-tag").bounding_box()
                    ptr = win.locator(".sample-pointer")
                    assert ptr.is_visible()
                    assert frame_box and tag_box
                    assert tag_box["x"] >= frame_box["x"] - 0.5
                    assert tag_box["x"] + tag_box["width"] <= frame_box["x"] + frame_box["width"] + 0.5
                    assert tag_box["y"] >= frame_box["y"] - 0.5
                    assert tag_box["y"] + tag_box["height"] <= frame_box["y"] + frame_box["height"] + 0.5
                assert_clean(errors)

        with open_page(chrome_browser, width=390, height=844, reduced_motion="reduce") as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            _wait_sample_ready(page)
            _set_sample_time(page, 1000)
            ratio = page.evaluate(
                "() => { const f = document.querySelector('.sample-window[data-case-id=\"N-03\"] .sample-frame').getBoundingClientRect();"
                " const c = document.querySelector('.sample-window[data-case-id=\"N-03\"] .frame-canvas').getBoundingClientRect();"
                " return c.width / f.width; }"
            )
            assert ratio > 1.3

            def assert_tag_inside(cid: str) -> None:
                win = page.locator(f'.sample-window[data-case-id="{cid}"]')
                assert win.get_attribute("data-crop-mode") == "target"
                frame_box = win.locator(".sample-frame").bounding_box()
                tag_box = win.locator(".ptr-tag").bounding_box()
                assert frame_box and tag_box
                assert tag_box["x"] >= frame_box["x"] - 0.5
                assert tag_box["x"] + tag_box["width"] <= frame_box["x"] + frame_box["width"] + 0.5
                assert tag_box["y"] >= frame_box["y"] - 0.5
                assert tag_box["y"] + tag_box["height"] <= frame_box["y"] + frame_box["height"] + 0.5

            assert_tag_inside("N-03")
            _expand_mobile_window(page, "N-01")
            assert_tag_inside("N-01")
            # 390 evidence: save evidence complete first (with 已保存 crop), then reopen; annotations not clipped.
            _scroll_to_section(page, "#evidence-north")
            page.wait_for_function("() => document.querySelector('#evidence-north').dataset.state === 'done'", timeout=6000)
            page.wait_for_timeout(120)
            first_fig = page.locator("#evidence-compare .evidence-figure").nth(0)
            second_fig = page.locator("#evidence-compare .evidence-figure").nth(1)
            save_proof = first_fig.locator(".save-proof")
            assert save_proof.is_visible()
            assert "已保存" in save_proof.inner_text()
            proof_bottom = save_proof.bounding_box()["y"] + save_proof.bounding_box()["height"]
            reopen_top = second_fig.bounding_box()["y"]
            assert proof_bottom <= reopen_top + 1
            for i in (0, 1):
                fig = page.locator("#evidence-compare .evidence-figure").nth(i)
                crop_box = fig.locator(".evidence-crop").bounding_box()
                tag_box = fig.locator(".diff-tag").bounding_box()
                ring_box = fig.locator(".diff-ring").bounding_box()
                assert crop_box and tag_box and ring_box
                for box in (tag_box, ring_box):
                    assert box["x"] >= crop_box["x"] - 0.5
                    assert box["x"] + box["width"] <= crop_box["x"] + crop_box["width"] + 0.5
                    assert box["y"] >= crop_box["y"] - 0.5
                    assert box["y"] + box["height"] <= crop_box["y"] + crop_box["height"] + 0.5
            page.wait_for_function(
                "() => [...document.querySelectorAll('#evidence-north [data-evidence-img]')].every(i => i.complete && i.naturalWidth === 1280)"
            )
            # P0 row: collapse/expand toggle sits beside the title, not on its own row.
            _scroll_to_section(page, "#fix-first")
            page.wait_for_function("() => document.querySelector('#fix-first').dataset.state === 'done'", timeout=6000)
            page.wait_for_timeout(120)
            title_box = page.locator(".issue-title").bounding_box()
            toggle_box = page.locator("#issue-toggle").bounding_box()
            assert title_box and toggle_box
            assert abs(
                (title_box["y"] + title_box["height"] / 2) - (toggle_box["y"] + toggle_box["height"] / 2)
            ) <= 14
            assert toggle_box["x"] >= title_box["x"] + title_box["width"] - 2
            metrics = page.evaluate(
                "() => ({scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth})"
            )
            assert metrics["scrollWidth"] <= metrics["innerWidth"] + 1, metrics
            assert_clean(errors)


def test_site_v2_sample_moves_dynamic_pointer_path_and_snapshot_fallback_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state(with_replay=False)
    _use_moves_sample(state)
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900, reduced_motion="reduce") as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            _wait_sample_ready(page)
            assert "活动画面" in page.locator("#sample-quality-badge").inner_text()
            assert page.locator(".sample-pointer:visible").count() == 0
            assert all(
                src.endswith("/step-0000.png")
                for src in page.locator("[data-sample-img]").evaluate_all("imgs => imgs.map(i => i.getAttribute('src'))")
            )
            _set_sample_time(page, 300)
            assert page.locator(".sample-pointer:visible").count() == 0

            def pointer(cid: str) -> dict[str, Any]:
                return page.locator(f'[data-landing="{cid}"]').evaluate(
                    "el => ({hidden: el.hidden, x: Number(el.dataset.x), y: Number(el.dataset.y),"
                    " snapshot: el.dataset.snapshot, moving: el.dataset.moving, kind: el.dataset.kind})"
                )

            # Mid-move: pointer follows real sampled positions while the pre-action frame is still shown.
            _set_sample_time(page, 550)
            assert all(
                src.endswith("/step-0000.png")
                for src in page.locator("[data-sample-img]").evaluate_all("imgs => imgs.map(i => i.getAttribute('src'))")
            )
            n01 = pointer("N-01")
            n02 = pointer("N-02")
            n03 = pointer("N-03")
            for data in (n01, n02, n03):
                assert data["hidden"] is False
                assert data["snapshot"] == "0" and data["moving"] == "1"
            now_ms = float(page.locator("#hero-demo").get_attribute("data-sample-time"))

            def expected_point(action_rel: float, moves: list[list[float]]) -> tuple[float, float]:
                elapsed = max(0.0, now_ms - action_rel)
                if elapsed <= moves[0][2]:
                    return moves[0][0], moves[0][1]
                for i in range(1, len(moves)):
                    a, b = moves[i - 1], moves[i]
                    if elapsed <= b[2]:
                        frac = (elapsed - a[2]) / (b[2] - a[2]) if b[2] > a[2] else 1.0
                        return a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac
                return moves[-1][0], moves[-1][1]

            ex = expected_point(400, [[100, 150, 0], [500, 150, 100], [886, 300, 200]])
            ey = expected_point(402, [[200, 200, 0], [486, 567, 200]])
            ez = expected_point(404, [[150, 300, 0], [300, 400, 100], [486, 567, 200]])
            assert abs(n01["x"] - ex[0]) <= 2 and abs(n01["y"] - ex[1]) <= 2, (n01, ex)
            assert abs(n02["x"] - ey[0]) <= 2 and abs(n02["y"] - ey[1]) <= 2, (n02, ey)
            assert abs(n03["x"] - ez[0]) <= 2 and abs(n03["y"] - ez[1]) <= 2, (n03, ez)
            assert ex[0] != 886.0 and ey[0] != 486.0 and ez[0] != 486.0, "expected mid-move positions"

            # After the sampled move: final real landing points, still on the pre-observation frame.
            _set_sample_time(page, 750)
            assert pointer("N-01")["moving"] == "0"
            assert abs(pointer("N-01")["x"] - 886.0) <= 1 and abs(pointer("N-01")["y"] - 300.0) <= 1
            assert abs(pointer("N-02")["x"] - 486.0) <= 1 and abs(pointer("N-02")["y"] - 567.0) <= 1
            assert all(
                src.endswith("/step-0000.png")
                for src in page.locator("[data-sample-img]").evaluate_all("imgs => imgs.map(i => i.getAttribute('src'))")
            )

            # Observation arrives at ~0.9 s: frame switches and the action is labelled 活动画面.
            _set_sample_time(page, 1000)
            assert page.locator("[data-sample-img]").evaluate_all("imgs => imgs.map(i => i.getAttribute('src'))") == [
                "/runs/r-20261222T123852Z-b13f/evidence/N-01/step-0004.png",
                "/runs/r-20261222T123852Z-b13f/evidence/N-02/step-0003.png",
                "/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0007.png",
            ]
            for text in page.locator(".window-step").all_inner_texts():
                assert "活动画面" in text and "第 1 步" in text and "点击「保存」" in text
            for cid in ("N-01", "N-02", "N-03"):
                data = pointer(cid)
                assert data["hidden"] is False and data["snapshot"] == "0" and data["moving"] == "0"
            # Seeking backwards removes later pointers/frames; nothing is fabricated.
            _set_sample_time(page, 300)
            assert page.locator(".sample-pointer:visible").count() == 0
            assert all(
                src.endswith("/step-0000.png")
                for src in page.locator("[data-sample-img]").evaluate_all("imgs => imgs.map(i => i.getAttribute('src'))")
            )
            assert_clean(errors)

    # Fixed samples/replay-demo now carries real `moves`: playback is 活动画面,
    # pointers animate along the recorded path, and actions without moves
    # (close_app/open_app) never fabricate a pointer.
    real_state = _site_state()
    with StubServer(real_state) as srv:
        for width, height in ((1440, 900), (1280, 800), (390, 844)):
            with open_page(chrome_browser, width=width, height=height, reduced_motion="reduce") as (page, errors):
                page.goto(srv.url("/"), wait_until="domcontentloaded")
                _wait_sample_ready(page)
                assert _normalize(page.locator("#sample-quality-badge").inner_text()) == "活动画面"
                assert page.locator(".sample-pointer:visible").count() == 0
                start_v = page.evaluate(
                    """() => {
                      const scrub = document.querySelector('#sample-scrub');
                      const win = document.querySelector('.sample-window[data-case-id="N-03"]');
                      const ptr = document.querySelector('[data-landing="N-03"]');
                      if (!scrub || !win || !ptr) return null;
                      for (let v = 0; v <= 1000; v += 1) {
                        scrub.value = String(v);
                        scrub.dispatchEvent(new Event('input', {bubbles: true}));
                        if (win.dataset.step === '6' && !ptr.hidden && ptr.dataset.moving === '1'
                            && ptr.dataset.kind === 'hit') return v;
                      }
                      return null;
                    }"""
                )
                assert start_v is not None, "step 7 move start not found"
                page.wait_for_timeout(80)
                start_geo = _sample_geometry(page, "N-03")
                # R9: while the pointer is still moving to 保存, the window keeps
                # the pre-action step-6 frame and pre-action step text.
                assert "活动画面" in start_geo["stepText"] and "第 6 步" in start_geo["stepText"], (width, start_geo)
                assert "N-03/step-0006.png" in start_geo["src"], (width, start_geo)
                start = start_geo["pointer"]
                assert start["visible"] is True and start["kind"] == "hit", (width, start_geo)
                assert start["dataX"] >= 780 and start["dataY"] <= 390, (width, start)
                start_ms = float(page.locator("#hero-demo").get_attribute("data-sample-time"))
                _set_sample_time(page, start_ms + 90)
                mid_geo = _sample_geometry(page, "N-03")
                mid = mid_geo["pointer"]
                assert mid["visible"] is True, (width, mid)
                assert mid["dataX"] < start["dataX"] - 20 and mid["dataY"] > start["dataY"] + 10, (width, start, mid)
                assert "N-03/step-0006.png" in mid_geo["src"] and "第 6 步" in mid_geo["stepText"], (width, mid_geo)
                _set_sample_time(page, start_ms + 400)
                end_geo = _sample_geometry(page, "N-03")
                assert "N-03/step-0007.png" in end_geo["src"], (width, end_geo)
                assert "活动画面" in end_geo["stepText"] and "第 7 步" in end_geo["stepText"] and "点击「保存」" in end_geo["stepText"], (width, end_geo)
                end = end_geo["pointer"]
                assert end["visible"] is True and end["kind"] == "hit", (width, end)
                assert abs(end["dataX"] - 486.0) <= 1 and abs(end["dataY"] - 569.375) <= 1, (width, end)
                ripples = page.locator('.sample-window[data-case-id="N-03"] .sample-ripple[data-step="7"]')
                assert ripples.count() == 1, (width, ripples.count())
                # Step 9 reopens the app (no moves/landing): no fabricated pointer.
                _set_sample_step(page, "N-03", 9)
                reopen_geo = _sample_geometry(page, "N-03")
                assert "N-03/step-0009.png" in reopen_geo["src"]
                assert "重新打开应用" in reopen_geo["stepText"]
                assert reopen_geo["pointer"]["hidden"] is True, (width, reopen_geo)
                assert_clean(errors)


def test_site_v2_sample_replay_order_action_frames_observation_real_chrome(
    chrome_browser: Any,
) -> None:
    """R9: hold the pre-action frame/text during moves; hit/ripple first, then new frame/text.

    The fixture uses the T-058 event order action(moves) → frames → observation
    with fill and click-save actions, a delayed stale pending observation, and a
    late no-moves step. Seeking back/forward must drop stale pending frames and
    re-arm feedback without ever showing a future result during a move.
    """
    state = _site_state(with_replay=False)
    run_id = register_replay_sample(state)
    state.run_file_overrides[(run_id, "live/events.jsonl")] = ordered_replay_events_jsonl()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.locator("#demo-skip").click()
            _wait_sample_ready(page)
            page.wait_for_function(
                "() => [...document.querySelectorAll('[data-sample-img]')].every(i => i.complete && i.naturalWidth > 0)"
            )
            assert page.locator("#hero-demo").get_attribute("data-sample-duration") == "1900"

            def window_state(cid: str) -> dict[str, Any]:
                return page.evaluate(
                    """(cid) => {
                      const win = document.querySelector('.sample-window[data-case-id="' + cid + '"]');
                      const img = win.querySelector('[data-sample-img]');
                      const ptr = win.querySelector('[data-landing="' + cid + '"]');
                      const focus = win.querySelector('.sample-focus');
                      const focusRect = focus ? focus.getBoundingClientRect() : null;
                      return {
                        step: win.dataset.step || '',
                        stepText: (win.querySelector('.window-step') || {}).textContent || '',
                        src: img ? (img.getAttribute('src') || '') : '',
                        imgReady: Boolean(img && img.complete && img.naturalWidth > 0),
                        pointer: {
                          hidden: ptr ? ptr.hidden : true,
                          moving: ptr ? ptr.dataset.moving || '' : '',
                          kind: ptr ? ptr.dataset.kind || '' : '',
                          x: ptr ? Number(ptr.dataset.x) : NaN,
                          y: ptr ? Number(ptr.dataset.y) : NaN,
                        },
                        focusVisible: Boolean(
                          focus && !focus.hidden && focusRect && focusRect.width > 0 && focusRect.height > 0
                        ),
                        focusStep: focus ? focus.dataset.step || '' : '',
                        ripples: [...win.querySelectorAll('.sample-ripple')].map((node) => ({
                          step: node.dataset.step || '',
                          key: node.dataset.rippleKey || '',
                        })),
                      };
                    }""",
                    cid,
                )

            # t=0: initial step snapshots, no pointer and no feedback.
            for cid, tail in (("N-01", "step-0000.png"), ("N-02", "step-0000.png"), ("N-03", "step-0000.png")):
                data = window_state(cid)
                assert data["step"] == "0" and data["src"].endswith("/" + tail), data
                assert "步骤快照" in data["stepText"] and "第 0 步" in data["stepText"], data
                assert data["pointer"]["hidden"] is True, data
                assert data["focusVisible"] is False and data["ripples"] == [], data
                assert data["imgReady"] is True, data

            # t=420: all three windows are mid-move (step 1 moves 300..540 ms).
            # Window picture and step text stay on the pre-action step-0 state;
            # no focus/ripple before the pointer lands.
            _set_sample_time(page, 420)
            for cid in ("N-01", "N-02", "N-03"):
                data = window_state(cid)
                assert data["step"] == "0", (cid, data)
                assert data["src"].endswith("/step-0000.png"), (cid, data)
                assert "第 0 步" in data["stepText"] and "第 1 步" not in data["stepText"], (cid, data)
                assert data["pointer"]["hidden"] is False and data["pointer"]["moving"] == "1", (cid, data)
                assert data["focusVisible"] is False and data["ripples"] == [], (cid, data)

            # t=600: after hit (540 ms), before the fill observations (650/700 ms).
            # Fill shows one focus frame on the pre-action picture/text; click
            # shows exactly one ripple on the pre-action picture/text.
            _set_sample_time(page, 600)
            n01 = window_state("N-01")
            assert n01["focusVisible"] is True and n01["focusStep"] == "1", n01
            assert n01["src"].endswith("/step-0000.png") and "第 0 步" in n01["stepText"], n01
            assert n01["ripples"] == [], n01
            assert n01["pointer"]["moving"] == "0" and n01["pointer"]["kind"] == "focus", n01
            assert abs(n01["pointer"]["x"] - 800.0) <= 1 and abs(n01["pointer"]["y"] - 146.0) <= 1, n01
            n02 = window_state("N-02")
            assert n02["focusVisible"] is True and n02["focusStep"] == "1", n02
            assert n02["src"].endswith("/step-0000.png") and "第 0 步" in n02["stepText"], n02
            assert n02["ripples"] == [], n02
            n03 = window_state("N-03")
            assert n03["step"] == "0" and n03["src"].endswith("/step-0000.png"), n03
            assert "第 0 步" in n03["stepText"], n03
            assert len(n03["ripples"]) == 1 and n03["ripples"][0]["step"] == "1", n03
            assert n03["pointer"]["moving"] == "0" and n03["pointer"]["kind"] == "hit", n03
            assert abs(n03["pointer"]["x"] - 264.0) <= 1 and abs(n03["pointer"]["y"] - 258.75) <= 1, n03

            # t=780: new frames/text appear only after their observation time
            # (650 ms for N-03, 700 ms for N-01). N-02's step-1 observation is
            # delayed to 1500 ms, so it still shows step 0; its ripple/focus
            # does not leak a result.
            _set_sample_time(page, 780)
            n01 = window_state("N-01")
            assert n01["step"] == "1" and n01["src"].endswith("/N-01/step-0002.png"), n01
            assert "活动画面" in n01["stepText"] and "第 1 步" in n01["stepText"] and "出门清单" in n01["stepText"], n01
            assert n01["focusVisible"] is True and n01["focusStep"] == "1", n01
            assert n01["ripples"] == [], n01
            n03 = window_state("N-03")
            assert n03["step"] == "1" and n03["src"].endswith("/N-03/step-0005.png"), n03
            assert "第 1 步" in n03["stepText"] and "读书会" in n03["stepText"], n03
            assert len(n03["ripples"]) == 1 and n03["ripples"][0]["step"] == "1", n03
            n02 = window_state("N-02")
            assert n02["step"] == "0" and n02["src"].endswith("/N-02/step-0000.png"), n02
            assert "第 0 步" in n02["stepText"] and "迟到" not in n02["stepText"], n02
            assert n02["focusVisible"] is True and n02["ripples"] == [], n02

            # t=960: N-01 save move (900..1100 ms) and N-02 step-2 move
            # (800..1000 ms) are in flight. N-01 still shows the pre-save
            # title frame/text; N-02 keeps step 0 (stale step-1 result dropped).
            _set_sample_time(page, 960)
            n01 = window_state("N-01")
            assert n01["step"] == "1" and n01["src"].endswith("/N-01/step-0002.png"), n01
            assert "第 1 步" in n01["stepText"], n01
            assert n01["pointer"]["moving"] == "1" and n01["focusVisible"] is False, n01
            assert n01["ripples"] == [], n01
            n02 = window_state("N-02")
            assert n02["step"] == "0" and n02["src"].endswith("/N-02/step-0000.png"), n02
            assert "第 0 步" in n02["stepText"] and "第 2 步" not in n02["stepText"], n02
            assert n02["pointer"]["moving"] == "1" and n02["focusVisible"] is False, n02
            assert n02["ripples"] == [], n02

            # t=1030: N-02 hit at 1000 ms, observation at 1150 ms. Ripple is
            # visible while the picture/text are still the pre-action state.
            _set_sample_time(page, 1030)
            n02 = window_state("N-02")
            assert n02["step"] == "0" and n02["src"].endswith("/N-02/step-0000.png"), n02
            assert "第 0 步" in n02["stepText"], n02
            assert len(n02["ripples"]) == 1 and n02["ripples"][0]["step"] == "2", n02
            assert n02["pointer"]["moving"] == "0" and n02["pointer"]["kind"] == "hit", n02
            n01 = window_state("N-01")
            assert n01["step"] == "1" and n01["pointer"]["moving"] == "1", n01

            # t=1200: N-02 new saved frame/text arrived (1150 ms); N-01's save
            # hit was 1100 ms but its observation is at 1250 ms, so N-01 still
            # shows the pre-save frame/text with one ripple at 保存.
            _set_sample_time(page, 1200)
            n01 = window_state("N-01")
            assert n01["step"] == "1" and n01["src"].endswith("/N-01/step-0002.png"), n01
            assert "第 1 步" in n01["stepText"] and "第 2 步" not in n01["stepText"], n01
            assert len(n01["ripples"]) == 1 and n01["ripples"][0]["step"] == "2", n01
            assert n01["pointer"]["moving"] == "0" and n01["pointer"]["kind"] == "hit", n01
            assert abs(n01["pointer"]["x"] - 486.0) <= 1 and abs(n01["pointer"]["y"] - 569.375) <= 1, n01
            n02 = window_state("N-02")
            assert n02["step"] == "2" and n02["src"].endswith("/N-02/step-0006.png"), n02
            assert "第 2 步" in n02["stepText"] and "保存" in n02["stepText"], n02
            assert len(n02["ripples"]) == 1 and n02["ripples"][0]["step"] == "2", n02

            # t=1320: N-01 saved frame/text arrives (1250 ms), ripple still once.
            _set_sample_time(page, 1320)
            n01 = window_state("N-01")
            assert n01["step"] == "2" and n01["src"].endswith("/N-01/step-0004.png"), n01
            assert "活动画面" in n01["stepText"] and "第 2 步" in n01["stepText"] and "保存" in n01["stepText"], n01
            assert len(n01["ripples"]) == 1 and n01["ripples"][0]["step"] == "2", n01
            assert n01["focusVisible"] is False, n01

            # t=1500: N-02's delayed step-1 observation timestamp passes; it was
            # superseded by step 2 and must never overwrite the step-2 state.
            _set_sample_time(page, 1500)
            n02 = window_state("N-02")
            assert n02["step"] == "2" and n02["src"].endswith("/N-02/step-0006.png"), n02
            assert "第 2 步" in n02["stepText"] and "迟到" not in n02["stepText"], n02
            assert "step-0003.png" not in n02["src"], n02

            # t=1850: feedback older than its lifetime is gone (no stale ripple).
            _set_sample_time(page, 1850)
            for cid in ("N-01", "N-02", "N-03"):
                assert window_state(cid)["ripples"] == [], cid

            # t=1900: final no-moves done step for N-03; pointer hidden.
            _set_sample_time(page, 1900)
            n03 = window_state("N-03")
            assert n03["step"] == "2" and n03["src"].endswith("/N-03/step-0010.png"), n03
            assert "步骤快照" in n03["stepText"] and "第 2 步" in n03["stepText"] and "完成" in n03["stepText"], n03
            assert n03["pointer"]["hidden"] is True, n03
            assert n03["ripples"] == [], n03

            # Seeking backwards drops future frames/steps, pointers and
            # feedback; seeking forwards again re-arms the single ripple.
            _set_sample_time(page, 420)
            for cid in ("N-01", "N-02", "N-03"):
                data = window_state(cid)
                assert data["step"] == "0" and data["src"].endswith("/step-0000.png"), (cid, data)
                assert "第 0 步" in data["stepText"], (cid, data)
                assert data["pointer"]["moving"] == "1", (cid, data)
                assert data["focusVisible"] is False and data["ripples"] == [], (cid, data)
            _set_sample_time(page, 1320)
            n01 = window_state("N-01")
            assert n01["step"] == "2" and n01["src"].endswith("/N-01/step-0004.png"), n01
            assert len(n01["ripples"]) == 1 and n01["ripples"][0]["step"] == "2", n01
            n02 = window_state("N-02")
            assert n02["step"] == "2" and n02["src"].endswith("/N-02/step-0006.png"), n02
            assert len(n02["ripples"]) == 1 and n02["ripples"][0]["step"] == "2", n02
            assert window_state("N-03")["step"] == "1", window_state("N-03")
            assert_clean(errors)


def test_site_v2_sample_replay_preload_no_white_and_single_ripple_real_chrome(
    chrome_browser: Any,
) -> None:
    """Continuous playback of the ordered fixture: no blank frame, one ripple per click."""
    state = _site_state(with_replay=False)
    run_id = register_replay_sample(state)
    state.run_file_overrides[(run_id, "live/events.jsonl")] = ordered_replay_events_jsonl()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.locator("#demo-skip").click()
            _wait_sample_ready(page)
            page.wait_for_function(
                "() => [...document.querySelectorAll('[data-sample-img]')].every(i => i.complete && i.naturalWidth > 0)"
            )
            assert page.locator(".sample-window[data-built='true']").count() == 3
            page.wait_for_timeout(200)
            page.evaluate(
                """() => {
                  const audit = { violations: [], samples: [], rippleAdds: {}, maxRipples: {} };
                  window.__sampleAudit = audit;
                  const hero = document.querySelector('#hero-demo');
                  const windows = [...document.querySelectorAll('.sample-window')];
                  windows.forEach((win) => {
                    const canvas = win.querySelector('.frame-canvas');
                    audit.maxRipples[win.dataset.caseId] = 0;
                    if (!canvas) return;
                    const observer = new MutationObserver((mutations) => {
                      mutations.forEach((mutation) => {
                        mutation.addedNodes.forEach((node) => {
                          if (!node || node.nodeType !== 1 || !node.classList.contains('sample-ripple')) return;
                          const key = win.dataset.caseId + ':' + (node.dataset.step || '');
                          audit.rippleAdds[key] = (audit.rippleAdds[key] || 0) + 1;
                        });
                      });
                    });
                    observer.observe(canvas, { childList: true });
                  });
                  const sampleFrame = () => {
                    if (hero.dataset.demoState === 'sample') {
                      const t = Number(hero.dataset.sampleTime || 0);
                      const snap = { t };
                      windows.forEach((win) => {
                        const cid = win.dataset.caseId;
                        const img = win.querySelector('[data-sample-img]');
                        const canvas = win.querySelector('.frame-canvas');
                        const ptr = win.querySelector('[data-landing="' + cid + '"]');
                        const focus = win.querySelector('.sample-focus');
                        const cs = canvas ? getComputedStyle(canvas) : null;
                        const ripples = [...win.querySelectorAll('.sample-ripple')].map(
                          (node) => node.dataset.step || ''
                        );
                        audit.maxRipples[cid] = Math.max(audit.maxRipples[cid] || 0, ripples.length);
                        const visible = Boolean(
                          img && img.getAttribute('src') && img.complete && img.naturalWidth > 0 &&
                          cs && cs.visibility !== 'hidden' && Number(cs.opacity) > 0.9
                        );
                        if (!visible) {
                          audit.violations.push({
                            cid,
                            t,
                            src: img ? img.getAttribute('src') : null,
                            complete: img ? img.complete : null,
                            nw: img ? img.naturalWidth : null,
                            visibility: cs ? cs.visibility : null,
                            opacity: cs ? cs.opacity : null,
                          });
                        }
                        snap[cid] = {
                          step: win.dataset.step || '',
                          stepText: (win.querySelector('.window-step') || {}).textContent || '',
                          src: img ? img.getAttribute('src') || '' : '',
                          moving: ptr ? ptr.dataset.moving || '' : '',
                          hidden: ptr ? ptr.hidden : true,
                          kind: ptr ? ptr.dataset.kind || '' : '',
                          focus: Boolean(
                            focus && !focus.hidden && focus.getBoundingClientRect().width > 0
                          ),
                          ripples,
                        };
                      });
                      audit.samples.push(snap);
                      if (t >= 1900) {
                        audit.done = true;
                        return;
                      }
                    }
                    audit.raf = requestAnimationFrame(sampleFrame);
                  };
                  audit.raf = requestAnimationFrame(sampleFrame);
                }"""
            )
            _click_more(page, "#sample-replay")
            page.wait_for_function(
                "() => window.__sampleAudit && window.__sampleAudit.done === true",
                timeout=7000,
            )
            page.wait_for_timeout(120)
            audit = page.evaluate(
                "() => ({ violations: window.__sampleAudit.violations,"
                " samples: window.__sampleAudit.samples,"
                " rippleAdds: window.__sampleAudit.rippleAdds,"
                " maxRipples: window.__sampleAudit.maxRipples })"
            )
            assert audit["violations"] == [], audit["violations"][:5]
            assert set(audit["rippleAdds"].keys()) == {"N-01:2", "N-02:2", "N-03:1"}, audit["rippleAdds"]
            for key, count in audit["rippleAdds"].items():
                assert count == 1, (key, count)
            for cid, max_count in audit["maxRipples"].items():
                assert max_count <= 1, (cid, max_count)

            samples = audit["samples"]
            assert len(samples) > 30, len(samples)
            fill_move = [s for s in samples if 300 <= s["t"] < 540]
            assert fill_move, "missing fill-move samples"
            for sample in fill_move:
                n01 = sample["N-01"]
                assert n01["step"] == "0" and n01["src"].endswith("/step-0000.png"), sample
                assert "第 0 步" in n01["stepText"], sample

            fill_hit = [s for s in samples if 545 <= s["t"] < 695]
            assert any(
                s["N-01"]["focus"]
                and s["N-01"]["src"].endswith("/step-0000.png")
                and s["N-01"]["step"] == "0"
                for s in fill_hit
            ), fill_hit[:4]
            assert any(
                s["N-01"]["src"].endswith("/step-0002.png") and "第 1 步" in s["N-01"]["stepText"]
                for s in samples
                if 705 <= s["t"] < 895
            ), "expected new fill frame/text after its observation"

            save_move = [s for s in samples if 900 <= s["t"] < 1100]
            assert save_move, "missing save-move samples"
            for sample in save_move:
                n01 = sample["N-01"]
                assert n01["src"].endswith("/step-0002.png"), sample
                assert "第 1 步" in n01["stepText"] and "2" not in n01["ripples"], sample

            save_hit = [s for s in samples if 1105 <= s["t"] < 1245]
            assert any(
                s["N-01"]["src"].endswith("/step-0002.png")
                and "第 1 步" in s["N-01"]["stepText"]
                and "2" in s["N-01"]["ripples"]
                and s["N-01"]["moving"] == "0"
                for s in save_hit
            ), save_hit[:4]
            assert any(
                s["N-01"]["src"].endswith("/step-0004.png") and "第 2 步" in s["N-01"]["stepText"]
                for s in samples
                if s["t"] >= 1255
            ), "expected saved frame/text after its observation"

            # Delayed N-02 step-1 observation is superseded and never painted.
            n02_srcs = {s["N-02"]["src"] for s in samples}
            assert not any("step-0003.png" in src for src in n02_srcs), n02_srcs
            assert any(
                s["N-02"]["src"].endswith("/step-0000.png")
                and "第 0 步" in s["N-02"]["stepText"]
                and "2" in s["N-02"]["ripples"]
                for s in samples
                if 1005 <= s["t"] < 1145
            ), "expected N-02 hit ripple before its observation"
            assert any(
                s["N-02"]["src"].endswith("/step-0006.png") and "第 2 步" in s["N-02"]["stepText"]
                for s in samples
                if s["t"] >= 1155
            ), "expected N-02 step-2 frame/text after 1150 ms"
            assert_clean(errors)


def test_site_v2_sample_crop_follows_target_title_tag_and_steps_three_viewports_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state()
    steps = [
        (1, "点击「新建笔记」", "N-01/step-0001.png", (131.0, 173.5, 397.0, 214.0), (264.0, 193.75)),
        (2, "在「标题」输入：出门清单", "N-01/step-0002.png", (455.0, 126.5, 1145.0, 165.5), (800.0, 146.0)),
        (
            3,
            "在「正文」输入：带钥匙、雨伞和水杯",
            "N-01/step-0003.png",
            (455.0, 206.0, 1145.0, 533.125),
            (800.0, 369.5625),
        ),
        (4, "点击「保存」", "N-01/step-0004.png", (455.0, 549.125, 517.0, 589.625), (486.0, 569.375)),
    ]
    with StubServer(state) as srv:
        for width, height in ((1440, 900), (1280, 800), (390, 844)):
            with open_page(chrome_browser, width=width, height=height, reduced_motion="reduce") as (page, errors):
                page.goto(srv.url("/"), wait_until="domcontentloaded")
                _wait_sample_ready(page)
                if width <= 767:
                    _expand_mobile_window(page, "N-01")
                    page.wait_for_function(
                        "() => { const w = document.querySelector('.sample-window[data-case-id=\"N-01\"]');"
                        " return w && w.dataset.cropMode && w.querySelector('.sample-frame').clientWidth > 0; }"
                    )
                for step, description, src_tail, box, point in steps:
                    _set_sample_step(page, "N-01", step, settle_ms=320)
                    geo = _sample_geometry(page, "N-01")
                    assert geo["step"] == str(step)
                    assert src_tail in geo["src"], (geo["src"], src_tail)
                    assert description in geo["stepText"], geo["stepText"]
                    assert "活动画面" in geo["stepText"]
                    coverage = _assert_target_visible(
                        geo,
                        viewport=(1280, 800),
                        box=box,
                        point=point,
                        tag_text="小禾",
                    )
                    vx0, vy0, vx1, vy1 = coverage["visibleViewport"]
                    assert vx1 - vx0 < 1280, "expected a local crop, not the whole frame"
                    if step == 2:
                        # Title input (with the typed text) and the full 小禾 tag stay in view.
                        assert vx0 <= box[0] + 1 and vx1 >= box[2] - 1
                        assert vy0 <= box[1] + 1 and vy1 >= box[3] - 1
                    if step == 4:
                        # Save button plus the inline “已保存” feedback to its right stay in view.
                        assert vx1 >= box[2] + 56, (width, box, vx0, vx1)
                        assert vy1 >= box[3] and vy0 <= box[1]
                assert_clean(errors)


def test_site_v2_hero_sample_autoplay_title_step_crop_follows_target_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_function(
                "() => document.querySelector('#hero-demo').dataset.demoState === 'sample'",
                timeout=7000,
            )
            page.wait_for_function(
                "() => { const w = document.querySelector('.sample-window[data-case-id=\"N-01\"]');"
                " const p = document.querySelector('[data-landing=\"N-01\"]');"
                " return w && w.dataset.step === '2' && w.dataset.cropMode === 'target'"
                " && p && !p.hidden && p.dataset.moving === '0'"
                " && Math.abs(Number(p.dataset.x) - 800) < 0.5; }",
                timeout=9000,
            )
            geo = _sample_geometry(page, "N-01")
            assert geo["step"] == "2"
            assert "在「标题」输入：出门清单" in geo["stepText"]
            assert "活动画面" in geo["stepText"]
            assert "N-01/step-0002.png" in geo["src"]
            _assert_target_visible(
                geo,
                viewport=(1280, 800),
                box=(455.0, 126.5, 1145.0, 165.5),
                point=(800.0, 146.0),
                tag_text="小禾",
            )
            assert_clean(errors)


def test_site_v2_sample_crop_falls_back_to_full_frame_without_moving_pointer_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state(with_replay=False)
    run_id = register_replay_sample(state)
    events = [
        json.loads(line)
        for line in moves_replay_events_jsonl().decode("utf-8").splitlines()
        if line.strip()
    ]
    for event in events:
        if event.get("type") == "action" and isinstance(event.get("data"), dict):
            # A target larger than the viewport cannot fit a local crop.
            event["data"]["element_box"] = {"x": 0.0, "y": 0.0, "width": 1280.0, "height": 800.0}
    state.run_file_overrides[(run_id, "live/events.jsonl")] = (
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n"
    ).encode("utf-8")
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900, reduced_motion="reduce") as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            _wait_sample_ready(page)
            _set_sample_time(page, 1000)
            for cid, point in (("N-01", (886.0, 300.0)), ("N-02", (486.0, 567.0)), ("N-03", (486.0, 567.0))):
                geo = _sample_geometry(page, cid)
                assert geo["cropMode"] == "full", geo
                frame = geo["frame"]
                canvas = geo["canvas"]
                ptr = geo["pointer"]
                tag = geo["tag"]
                tol = 1.0
                assert canvas["width"] <= frame["width"] + 0.5, (canvas, frame)
                assert canvas["left"] >= frame["left"] - tol
                assert canvas["left"] + canvas["width"] <= frame["left"] + frame["width"] + tol
                assert canvas["top"] >= frame["top"] - tol
                assert canvas["top"] + canvas["height"] <= frame["top"] + frame["height"] + tol
                # Real landing coordinates are unchanged and mapped onto the full frame.
                assert abs(ptr["dataX"] - point[0]) <= 0.25
                assert abs(ptr["dataY"] - point[1]) <= 0.25
                exp_x = canvas["left"] + point[0] / 1280 * canvas["width"]
                exp_y = canvas["top"] + point[1] / 800 * canvas["height"]
                assert abs(ptr["left"] - exp_x) <= 1.5 and abs(ptr["top"] - exp_y) <= 1.5, (geo, exp_x, exp_y)
                assert tag["left"] >= frame["left"] - tol
                assert tag["left"] + tag["width"] <= frame["left"] + frame["width"] + tol
                assert tag["top"] >= frame["top"] - tol
                assert tag["top"] + tag["height"] <= frame["top"] + frame["height"] + tol
            # Step 0 has no target geometry: it also shows the complete frame.
            _set_sample_time(page, 0)
            for cid in ("N-03",):
                geo = _sample_geometry(page, cid)
                assert geo["cropMode"] == "full"
                assert geo["pointer"]["hidden"] is True
            assert_clean(errors)


def test_site_v2_model_gate_notice_clears_when_ready_and_restores_on_disconnect_real_chrome(
    chrome_browser: Any,
) -> None:
    gate_text = "尚未开始：请先在“模型设置”中完成并验证测试用户模型；已保留网址、目标和 3 人设置。"
    ready_text = "模型已就绪。网址和 3 人设置已保留，可开始规划。"
    for width, height in ((390, 844), (1280, 800)):
        state = _site_state()
        with StubServer(state) as srv:
            with open_page(chrome_browser, width=width, height=height, reduced_motion="reduce") as (page, errors):
                page.goto(srv.url("/"), wait_until="domcontentloaded")
                page.wait_for_function("() => Boolean(window.TapJuryModelSettings)")
                page.locator("#url-input").fill("http://127.0.0.1:8765/")
                page.locator("#user-count").select_option("3")
                page.evaluate("() => { window.__modelStub.ready = false; }")
                page.locator("#start-button").click()
                page.wait_for_function("() => window.__modelStub.opens.length >= 1")
                assert _normalize(page.locator("#analyze-status").inner_text()) == gate_text
                assert _normalize(page.locator("#tj-model-settings-status").inner_text()) == "待配置"
                assert state.find_requests("POST", "/api/analyze") == []
                assert state.find_requests("POST", "/api/runs") == []

                # Model becomes ready while the settings dialog is open; returning clears the
                # stale blocking hint and never auto-submits.
                page.evaluate(
                    "() => { window.__modelStub.ready = true;"
                    " window.dispatchEvent(new CustomEvent('tj-model-settings-change',"
                    " {detail: {ready: true, status: 'ready', mode: 'deepseek'}})); }"
                )
                page.wait_for_function(
                    "() => document.querySelector('#tj-model-settings-status').dataset.state === 'ready'"
                )
                assert _normalize(page.locator("#tj-model-settings-status").inner_text()) == "本次已就绪"
                status_text = _normalize(page.locator("#analyze-status").inner_text())
                assert status_text == ready_text
                assert "请先在“模型设置”" not in status_text
                assert page.locator("#url-input").input_value() == "http://127.0.0.1:8765/"
                assert page.locator("#user-count").input_value() == "3"
                assert state.find_requests("POST", "/api/analyze") == []
                assert state.find_requests("POST", "/api/runs") == []

                # Disconnecting/clearing the model restores the original gate prompt.
                page.evaluate(
                    "() => { window.__modelStub.ready = false;"
                    " window.dispatchEvent(new CustomEvent('tj-model-settings-change',"
                    " {detail: {ready: false, status: 'needs-config', mode: 'none'}})); }"
                )
                page.wait_for_function(
                    "() => document.querySelector('#tj-model-settings-status').dataset.state === 'unconfigured'"
                )
                assert _normalize(page.locator("#analyze-status").inner_text()) == gate_text
                assert _normalize(page.locator("#tj-model-settings-status").inner_text()) == "待配置"

                # Ready again -> notice; disconnected with attention state -> gate prompt again.
                page.evaluate(
                    "() => { window.__modelStub.ready = true;"
                    " window.dispatchEvent(new CustomEvent('tj-model-settings-change',"
                    " {detail: {ready: true, status: 'ready', mode: 'deepseek'}})); }"
                )
                assert _normalize(page.locator("#analyze-status").inner_text()) == ready_text
                page.evaluate(
                    "() => { window.__modelStub.ready = false;"
                    " window.dispatchEvent(new CustomEvent('tj-model-settings-change',"
                    " {detail: {ready: false, status: 'needs-attention', mode: 'none'}})); }"
                )
                assert _normalize(page.locator("#analyze-status").inner_text()) == gate_text
                assert _normalize(page.locator("#tj-model-settings-status").inner_text()) == "需处理"

                # Ready and confirmed manually: planning proceeds only on explicit submit.
                page.evaluate(
                    "() => { window.__modelStub.ready = true;"
                    " window.dispatchEvent(new CustomEvent('tj-model-settings-change',"
                    " {detail: {ready: true, status: 'ready', mode: 'deepseek'}})); }"
                )
                assert _normalize(page.locator("#analyze-status").inner_text()) == ready_text
                page.locator("#start-button").click()
                page.wait_for_selector("#plan-preview:not([hidden])")
                analyze_reqs = state.find_requests("POST", "/api/analyze")
                assert len(analyze_reqs) == 1
                assert analyze_reqs[0]["body"]["url"] == "http://127.0.0.1:8765/"
                assert analyze_reqs[0]["body"]["user_count"] == 3
                assert analyze_reqs[0]["body"]["model_config"] == {
                    "deepseek": {"model": "deepseek-chat", "api_key": "test-key"}
                }
                assert_clean(errors)


def test_site_v2_plan_preview_title_below_sticky_header_three_viewports_real_chrome(
    chrome_browser: Any,
) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        for width, height in ((1440, 900), (1280, 800), (390, 844)):
            with open_page(chrome_browser, width=width, height=height, reduced_motion="reduce") as (page, errors):
                page.goto(srv.url("/"), wait_until="domcontentloaded")
                page.wait_for_function("() => Boolean(window.TapJuryModelSettings)")
                page.locator("#url-input").fill("http://127.0.0.1:8765/")
                page.locator("#start-button").click()
                page.wait_for_selector("#plan-preview:not([hidden])")
                page.wait_for_timeout(80)

                def plan_metrics() -> dict[str, Any]:
                    return page.evaluate(
                        """() => {
                          const header = document.querySelector('.site-header').getBoundingClientRect();
                          const preview = document.querySelector('#plan-preview').getBoundingClientRect();
                          const titleEl = document.querySelector('#plan-title');
                          const title = titleEl.getBoundingClientRect();
                          const eyebrow = document.querySelector('#plan-preview .eyebrow').getBoundingClientRect();
                          const modeEl = document.querySelector('#plan-mode');
                          const mode = modeEl.getBoundingClientRect();
                          const summaryEl = document.querySelector('#plan-summary');
                          const summary = summaryEl.getBoundingClientRect();
                          return {
                            innerHeight: window.innerHeight,
                            headerBottom: header.bottom,
                            previewTop: preview.top,
                            titleTop: title.top,
                            titleBottom: title.bottom,
                            eyebrowTop: eyebrow.top,
                            modeTop: mode.top,
                            modeHeight: mode.height,
                            summaryTop: summary.top,
                            summaryHeight: summary.height,
                            titleText: titleEl.textContent || '',
                            modeText: modeEl.textContent || '',
                            summaryText: summaryEl.textContent || '',
                          };
                        }"""
                    )

                for label in ("start", "preview-scroll", "title-scroll"):
                    if label == "preview-scroll":
                        page.evaluate("() => window.scrollTo(0, 0)")
                        page.wait_for_timeout(50)
                        page.evaluate("() => document.querySelector('#plan-preview').scrollIntoView({block: 'start'})")
                        page.wait_for_timeout(80)
                    elif label == "title-scroll":
                        page.evaluate("() => window.scrollTo(0, 0)")
                        page.wait_for_timeout(50)
                        page.evaluate("() => document.querySelector('#plan-title').scrollIntoView({block: 'start'})")
                        page.wait_for_timeout(80)
                    metrics = plan_metrics()
                    assert metrics["headerBottom"] > 0, (width, label, metrics)
                    assert metrics["titleTop"] >= metrics["headerBottom"] + 4, (width, label, metrics)
                    assert metrics["titleTop"] >= 0 and metrics["titleBottom"] <= metrics["innerHeight"], (
                        width,
                        label,
                        metrics,
                    )
                    assert metrics["modeTop"] >= metrics["headerBottom"] - 0.5, (width, label, metrics)
                    assert metrics["modeHeight"] > 0 and metrics["summaryHeight"] > 0, (width, label, metrics)
                    assert metrics["summaryTop"] >= metrics["headerBottom"] - 0.5, (width, label, metrics)
                    if label != "title-scroll":
                        assert metrics["previewTop"] >= metrics["headerBottom"] - 0.5, (width, label, metrics)
                        assert metrics["eyebrowTop"] >= metrics["headerBottom"] - 0.5, (width, label, metrics)
                    assert metrics["titleText"] == "确认测试范围"
                    assert "拟使用模型" in metrics["modeText"]
                    assert "本地隔离 Chrome" in metrics["modeText"]
                    assert "DeepSeek" in metrics["modeText"]
                    assert "计划让 3 名 AI 用户试用" in metrics["summaryText"]
                    assert "目标" in metrics["summaryText"]
                assert_clean(errors)


def _make_wb_like_run(tmp_path: Path, run_id: str = "r-wb-like") -> tuple[dict[str, Any], Path]:
    plan = three_case_plan(version="B")
    verdicts = [
        make_verdict(
            "N-01",
            user_id="U1",
            result="PASS",
            reason="重进后《出门清单》正文可读",
            evidence=[ev("reread_view", 4, "《出门清单》正文可读")],
        ),
        make_verdict(
            "N-02",
            user_id="U2",
            result="PASS",
            reason="两次修改保留",
            evidence=[ev("return_to_trip", 5, "《行程》显示周六去灵隐")],
        ),
        make_verdict(
            "N-03",
            user_id="U3",
            result="FAIL",
            reason="已提示保存，重开后《读书会》仍显示周六在东门集合",
            evidence=[
                ev("initial_state", 0, "初始《读书会》正文为“周六在东门集合”。"),
                ev(
                    "save_feedback",
                    13,
                    "正文由“周六在东门集合”改为“周六在北门集合”后点击保存，界面正文显示“周六在北门集合”、状态显示“已保存”，列表条目同步为“读书会 周六在北门集合”。",
                ),
                ev(
                    "reopen_view",
                    15,
                    "第14步 close_app 后第15步 open_app 重开，正文与列表再次为“周六在东门集合”，第三次“已保存”后的北门仍丢失。",
                ),
            ],
            issue=make_issue(
                priority="P0",
                title="笔记修改显示已保存，关闭重开后正文回退为旧地点",
                expected="重新打开后读到周六在北门集合。",
                actual="重开后同一条记录仍显示周六在东门集合。",
            ),
        ),
    ]
    sessions = {
        "N-03": {
            "user_id": "U3",
            "steps": [
                {
                    "step": 0,
                    "offset_s": 5.0,
                    "text": "本地笔记\n搜索笔记\n新建笔记\n读书会\n周六在东门集合\n标题\n正文\n保存",
                },
                {
                    "step": 13,
                    "offset_s": 42.0,
                    "action": {"type": "click", "target": "e2"},
                    "text": "本地笔记\n搜索笔记\n新建笔记\n读书会\n周六在北门集合\n标题\n正文\n保存\n已保存",
                },
                {
                    "step": 14,
                    "offset_s": 44.0,
                    "action": {"type": "close_app"},
                    "app_state": "closed",
                    "screenshot": None,
                    "text": "",
                },
                {
                    "step": 15,
                    "offset_s": 46.0,
                    "action": {"type": "open_app"},
                    "text": "本地笔记\n搜索笔记\n新建笔记\n读书会\n周六在东门集合\n标题\n正文\n保存",
                },
            ],
        }
    }
    run_dir = make_run(
        tmp_path,
        run_id=run_id,
        plan=plan,
        verdicts=verdicts,
        sessions=sessions,
    )
    report = build_run_report(run_dir)
    for rel in ("evidence/N-03/step-0013.png", "evidence/N-03/step-0015.png"):
        (run_dir / rel).write_bytes(minimal_png(1280, 800))
    return report, run_dir


def test_report_key_frames_wb_shape_diff_and_close_step_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    report, run_dir = _make_wb_like_run(tmp_path / "wb")
    register_run(state, report, run_dir)
    n03_ev = [(e["id"], e["step"], e["checkpoint"]) for e in report["evidence"] if e["case_id"] == "N-03"]
    save_ev = next(e for e in report["evidence"] if e["case_id"] == "N-03" and e["checkpoint"] == "save_feedback")
    reopen_ev = next(e for e in report["evidence"] if e["case_id"] == "N-03" and e["checkpoint"] == "reopen_view")
    assert save_ev["step"] == 13 and reopen_ev["step"] == 15
    assert n03_ev  # evidence present

    with StubServer(state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-wb-like"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            page.wait_for_selector("#key-frames:not([hidden])")
            block = page.locator("#key-frames .frame-block").first
            timeline = _normalize(block.locator(".frame-timeline").inner_text())
            assert "第 13 步 +42s 保存" in timeline, timeline
            assert "第 14 步 +44s 关闭" in timeline, timeline
            assert "第 15 步 +46s 重开" in timeline, timeline
            assert "第 13 步" in timeline and "第 15 步" in timeline
            diff = _normalize(block.locator(".frame-diff").inner_text())
            assert diff == "变化 北门 → 东门", diff
            block_text = _normalize(block.inner_text())
            assert "缺少完整关闭步骤事件" not in block_text
            srcs = block.locator(".frame-compare img").evaluate_all(
                "imgs => imgs.map(img => img.getAttribute('src'))"
            )
            assert srcs == [
                "/runs/r-wb-like/evidence/N-03/step-0013.png",
                "/runs/r-wb-like/evidence/N-03/step-0015.png",
            ]
            assert_clean(errors)

    # Summary-only fallback (no trace available): the quoted-fragment pairing
    # still reports the real content difference, and the missing-close hint is
    # retained only because no close_app exists in available data.
    state2 = StubState()
    report2, run_dir2 = _make_wb_like_run(tmp_path / "wb-summary", run_id="r-wb-summary")
    (run_dir2 / "sessions" / "N-03" / "trace.jsonl").unlink()
    register_run(state2, report2, run_dir2)
    with StubServer(state2) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-wb-summary"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            page.wait_for_selector("#key-frames:not([hidden])")
            block = page.locator("#key-frames .frame-block").first
            diff = _normalize(block.locator(".frame-diff").inner_text())
            assert diff == "变化 北门 → 东门", diff
            timeline = _normalize(block.locator(".frame-timeline").inner_text())
            assert "第 13 步 +42s 保存" in timeline and "第 15 步 +46s 重开" in timeline
            assert_clean(errors, allow_http_errors=True)


# ---------------------------------------------------------------------------
# Interactive report page
# ---------------------------------------------------------------------------


def test_report_overview_issues_frames_ux_handled_and_retests_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    report = synthetic_buggy_report()
    run_dir = write_run_fixture(tmp_path, report)
    retest_report = synthetic_retest_report()
    register_run(
        state,
        report,
        run_dir,
        retests=[
            {
                "run_id": "r-retest-c",
                "status": "completed",
                "comparison": retest_report["comparison"],
            }
        ],
    )
    with StubServer(state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-buggy"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            assert page.locator("#report-conclusion").inner_text() == (
                "先修 1 项 · 已提示保存，重新打开《读书会》仍显示旧地点"
            )
            header_text = _normalize(page.locator("header").inner_text())
            assert "本地笔记" in header_text and "B" in header_text and "Web" in header_text
            assert "r-buggy" in header_text
            assert page.locator("#download-md").get_attribute("href") == "/runs/r-buggy/report.md"
            assert page.locator("#download-json").get_attribute("href") == "/runs/r-buggy/report.json"
            assert page.locator("#live-link").get_attribute("href") == "/live/r-buggy?replay=1"

            summary = _normalize(page.locator("#coverage-summary").inner_text())
            assert "参与用户 3/3" in summary
            assert "功能已验证 3/3" in summary
            assert "案例已验证 3/3" in summary
            assert "已尝试 3/3" in summary
            assert "通过 2/3" in summary
            count_texts = [_normalize(t) for t in page.locator(".count-item").all_inner_texts()]
            assert count_texts == ["PASS 2", "FAIL 1", "BLOCKED 0", "NOT_RUN 0"]
            assert page.locator(".segment-pass").count() == 1
            assert page.locator(".segment-fail").count() == 1
            assert page.locator(".segment-zero").count() == 2
            platform_note = _normalize(page.locator("#platform-note").inner_text())
            assert "本轮实测：Web" in platform_note
            assert "桌面、Android、iOS 未验证" in platform_note

            # Segmented/result filter changes task list only, never counts.
            page.locator(".result-filter[data-result='FAIL']").click()
            page.wait_for_function("() => document.querySelectorAll('.case-card').length === 1")
            assert "筛选：FAIL（1 项）" in page.locator("#task-filter-status").inner_text()
            assert page.locator(".case-card").first.get_attribute("data-case-id") == "N-03"
            count_texts_after_filter = [_normalize(t) for t in page.locator(".count-item").all_inner_texts()]
            assert count_texts_after_filter == ["PASS 2", "FAIL 1", "BLOCKED 0", "NOT_RUN 0"]
            page.locator("#clear-result-filter").click()
            page.wait_for_function("() => document.querySelectorAll('.case-card').length === 3")

            # Issue list expands with details, repro timeline and evidence ids.
            assert page.locator(".issue-card").count() == 1
            issue_card = page.locator(".issue-card").first
            assert issue_card.get_attribute("data-issue-id") == "I-01"
            assert issue_card.get_attribute("data-priority") == "P0"
            issue_card.locator(".issue-toggle").click()
            detail = page.locator("#issue-detail-I-01")
            assert detail.is_visible()
            detail_text = _normalize(detail.inner_text())
            assert "用户影响" in detail_text and "预期" in detail_text and "实际" in detail_text
            assert "修复目标" in detail_text and "复现步骤与时间线" in detail_text
            timeline_text = _normalize(detail.locator(".timeline").inner_text())
            assert "+00s" in timeline_text and "+06s" in timeline_text and "+15s" in timeline_text
            assert "E06" in timeline_text and "E07" in timeline_text and "E09" in timeline_text

            # Key evidence frames: two real screenshots side by side + diff text.
            page.wait_for_selector("#key-frames:not([hidden])")
            frame_section = page.locator("#key-frames")
            frame_srcs = frame_section.locator(".frame-compare img").evaluate_all(
                "imgs => imgs.map(img => img.getAttribute('src'))"
            )
            assert frame_srcs == [
                "/runs/r-buggy/evidence/N-03/step-0003.png",
                "/runs/r-buggy/evidence/N-03/step-0006.png",
            ]
            page.wait_for_function(
                "() => [...document.querySelectorAll('#key-frames .frame-compare img')].every(i => i.complete && i.naturalWidth > 0)"
            )
            assert _normalize(frame_section.locator(".frame-diff").inner_text()) == "变化 北门 → 东门"
            frame_cards = frame_section.locator(".frame-card")
            assert frame_cards.count() == 2
            assert "保存时" in frame_cards.nth(0).inner_text()
            assert "重开后" in frame_cards.nth(1).inner_text()
            assert "证据 E07" in frame_cards.nth(0).inner_text()
            assert "证据 E09" in frame_cards.nth(1).inner_text()
            timeline = frame_section.locator(".frame-timeline").inner_text()
            assert "第 3 步 +06s 保存" in timeline and "第 6 步 +15s 重开" in timeline

            # UX observation is separate and not counted as an issue.
            ux_text = _normalize(page.locator("#ux-list").inner_text())
            assert "U-01" in ux_text and "保存反馈消失太快" in ux_text
            assert "不计入确认缺陷" in ux_text

            # Handled toggle posts to /handle and never changes verdict/status/counts.
            ux_checkbox = page.locator('input.handle-toggle[data-key="U-01"]')
            ux_checkbox.check()
            wait_until(
                lambda: any(
                    r["body"] == {"issue_id": "U-01", "handled": True}
                    for r in state.find_requests("POST", "/api/runs/r-buggy/handle")
                ),
                message="UX handle request not recorded",
            )
            assert ux_checkbox.is_checked()
            issue_checkbox = page.locator('input.handle-toggle[data-key="I-01"]')
            issue_checkbox.check()
            wait_until(
                lambda: any(
                    r["body"] == {"issue_id": "I-01", "handled": True}
                    for r in state.find_requests("POST", "/api/runs/r-buggy/handle")
                ),
                message="Issue handle request not recorded",
            )
            assert issue_checkbox.is_checked()
            assert page.locator("[data-issue-status]").first.inner_text() == "待复测"
            assert page.locator("#report-conclusion").inner_text() == (
                "先修 1 项 · 已提示保存，重新打开《读书会》仍显示旧地点"
            )
            assert [_normalize(t) for t in page.locator(".count-item").all_inner_texts()] == [
                "PASS 2",
                "FAIL 1",
                "BLOCKED 0",
                "NOT_RUN 0",
            ]

            # Failed handle update reverts checkbox and reports the failure.
            state.handle_error = (500, {"error": "模拟写入失败", "code": "write_failed"})
            issue_checkbox.click()
            page.wait_for_function(
                "() => document.body.textContent.includes('更新失败')"
            )
            assert issue_checkbox.is_checked(), "failed request must revert checkbox"
            assert "模拟写入失败" in page.locator("body").inner_text()
            state.handle_error = None

            # Retests history section lists the retest run and comparison summary.
            retests_text = _normalize(page.locator("#retests-body").inner_text())
            assert "r-retest-c" in retests_text
            assert page.locator("#retests-body a[href='/report/r-retest-c']").count() == 1
            assert "FAIL → PASS" in retests_text
            assert "已修复" in retests_text
            assert_clean(errors, allow_http_errors=True)


def test_report_retest_dialog_validation_error_and_navigation_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    report = synthetic_buggy_report()
    run_dir = write_run_fixture(tmp_path, report)
    register_run(state, report, run_dir)
    with StubServer(state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-buggy"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            page.locator(".retest-button").first.click()
            page.wait_for_selector("#retest-dialog[open]")
            context = _normalize(page.locator("#retest-context").inner_text())
            assert "r-buggy" in context and "B" in context and "I-01" in context
            assert page.locator("#retest-case").input_value() == "N-03"
            assert "小岚" in page.locator("#retest-selected-summary").inner_text()

            # Missing version is rejected client-side; no POST is sent.
            page.locator("#retest-submit").click()
            page.wait_for_selector("#retest-error:not([hidden])")
            assert "新版本标签" in page.locator("#retest-error").inner_text()
            assert state.find_requests("POST", "/api/runs/r-buggy/retest") == []

            page.locator("#retest-version").fill("C")
            page.locator("#retest-entry").fill("http://127.0.0.1:8765/")
            state.retest_error = (400, {"error": "模拟复测请求失败", "code": "bad_request"})
            page.locator("#retest-submit").click()
            page.wait_for_function(
                "() => document.querySelector('#retest-error').textContent.includes('模拟复测请求失败')"
            )
            assert page.locator("#retest-dialog").is_visible()
            assert "/live/" not in page.url

            state.retest_error = None
            page.locator("#retest-submit").click()
            page.wait_for_url(lambda url: "/live/r-retest-1" in url)
            requests = state.find_requests("POST", "/api/runs/r-buggy/retest")
            assert len(requests) == 2
            assert requests[-1]["body"] == {
                "case_id": "N-03",
                "target_version": "C",
                "entry": "http://127.0.0.1:8765/",
            }
            assert "r-retest-1" in page.locator("#live-stub").inner_text()
            assert_clean(errors, allow_http_errors=True)


def test_report_comparison_section_never_links_before_evidence_to_new_run_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    retest = synthetic_retest_report()
    # Simulate overlapping ids: before ids equal the new run's evidence ids.
    comparison = retest["comparison"][0]
    comparison["evidence_before"] = ["E01", "E02", "E03"]
    comparison["original_issue_ids"] = ["I-01"]
    retest_dir = write_run_fixture(tmp_path, retest)
    register_run(state, retest, retest_dir, retests=[])
    with StubServer(state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-retest-c"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            assert page.locator("#report-conclusion").inner_text() == (
                "1/1 项必测通过。本轮未发现确认缺陷。"
            )
            badges_text = _normalize(page.locator("#report-badges").inner_text())
            assert "复测报告" in badges_text and "r-buggy" in badges_text
            assert page.locator("#report-badges a[href='/report/r-buggy']").count() == 1
            assert page.locator("#comparison-section").is_visible()
            assert page.locator(".comparison-card").count() == 1
            card = page.locator(".comparison-card").first
            card_text = _normalize(card.inner_text())
            assert "已修复（已验证解决）" in card_text
            assert "原结果 FAIL → 本轮结果 PASS" in card_text
            before = card.locator(".before-evidence")
            before_text = _normalize(before.inner_text())
            assert "原报告证据（原运行 r-buggy）：E01、E02、E03" in before_text
            assert before.locator("a").count() == 0
            assert before.locator("img").count() == 0
            before_html = before.evaluate("el => el.outerHTML")
            assert "/runs/" not in before_html and "href=" not in before_html
            after = card.locator(".after-evidence")
            after_ids = [t.strip() for t in after.locator(".evidence-chip").all_inner_texts()]
            assert after_ids == ["E01", "E02", "E03"]
            assert after.locator("a").count() == 0  # jump buttons, not image links
            after.locator(".evidence-chip[data-evidence-id='E02']").click()
            assert "highlight" in (page.locator("#evidence-E02").get_attribute("class") or "")

            comparison_text = _normalize(page.locator("#comparison-body").inner_text())
            assert "未复测任务" in comparison_text
            assert "N-01" in comparison_text and "N-02" in comparison_text
            assert "不宣称新版本已通过" in comparison_text
            assert page.locator("#issue-empty").is_visible()
            assert "本轮没有确认缺陷" in page.locator("#issue-empty").inner_text()
            assert "尚无复测记录" in page.locator("#retests-body").inner_text()
            assert "本轮未记录体验观察" in page.locator("#ux-empty").inner_text()
            assert_clean(errors)


def test_report_historical_smoke2_buggy_compatibility_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    report, run_dir = prepare_smoke2_run(tmp_path)
    register_run(state, report, run_dir, has_live=False, has_report=True)
    with StubServer(state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/smoke2-buggy"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            coverage = _normalize(page.locator("#coverage-summary").inner_text())
            assert "参与用户 3/3" in coverage
            assert "功能已验证 2/3" in coverage
            assert "案例已验证 2/3" in coverage
            assert "已尝试 3/3" in coverage
            assert "通过 1/3" in coverage
            assert [_normalize(t) for t in page.locator(".count-item").all_inner_texts()] == [
                "PASS 1",
                "FAIL 1",
                "BLOCKED 1",
                "NOT_RUN 0",
            ]
            assert page.locator(".segment-zero").count() == 1

            # Old P1 issue is shown as P1, never silently upgraded to P0.
            assert page.locator(".issue-card").count() == 1
            issue_card = page.locator(".issue-card").first
            assert issue_card.get_attribute("data-priority") == "P1"
            assert "P1" in issue_card.locator(".badge-priority").inner_text()
            assert "功能失败" in issue_card.inner_text()
            assert page.locator(".badge-p0").count() == 0

            # N-03 frames come from trace steps 2 / 3(close) / 4, not E10 at step 14.
            page.wait_for_selector("#key-frames:not([hidden])")
            frame_section = page.locator("#key-frames")
            frame_srcs = frame_section.locator(".frame-compare img").evaluate_all(
                "imgs => imgs.map(img => img.getAttribute('src'))"
            )
            assert frame_srcs == [
                "/runs/smoke2-buggy/evidence/N-03/step-0002.png",
                "/runs/smoke2-buggy/evidence/N-03/step-0004.png",
            ]
            page.wait_for_function(
                "() => [...document.querySelectorAll('#key-frames .frame-compare img')].every(i => i.complete && i.naturalWidth > 0)"
            )
            diff_text = _normalize(frame_section.locator(".frame-diff").inner_text())
            assert diff_text == "变化 北门 → 东门"
            frame_timeline = _normalize(frame_section.locator(".frame-timeline").inner_text())
            assert "第 2 步 +05s 保存" in frame_timeline
            assert "第 3 步 +06s 关闭" in frame_timeline
            assert "第 4 步 +07s 重开" in frame_timeline
            frame_cards = frame_section.locator(".frame-card")
            assert frame_cards.count() == 2
            reopen_card_text = frame_cards.nth(1).inner_text()
            assert "第 4 步" in reopen_card_text
            assert "步骤快照" in reopen_card_text
            assert "E10" not in reopen_card_text
            assert "step-0014" not in frame_section.inner_text()
            assert "步骤快照" in page.locator("#tasks-section").inner_text()

            # Blocked N-02 is in needs-retest and has a 补测建议, not a defect.
            needs_text = _normalize(page.locator("#needs-retest-body").inner_text())
            assert "N-02" in needs_text and "BLOCKED" in needs_text
            assert "补测建议" in needs_text
            assert "第二次" in needs_text
            assert "N-03" not in needs_text
            assert page.locator("#issue-list .issue-card").count() == 1

            # UX observations U-01 and U-02 are listed separately.
            ux_text = _normalize(page.locator("#ux-list").inner_text())
            assert "U-01" in ux_text and "U-02" in ux_text

            # N-02 case is visibly BLOCKED and not turned into PASS/FAIL.
            case_text = _normalize(page.locator("#case-list").inner_text())
            assert "N-01" in case_text and "N-02" in case_text and "N-03" in case_text
            n02_card = page.locator(".case-card[data-case-id='N-02']")
            assert n02_card.get_attribute("data-result") == "BLOCKED"
            assert_clean(errors)


def test_report_missing_empty_good_and_unavailable_evidence_states_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    # Missing report run with run info present.
    state.run_infos["r-missing"] = {
        "run_id": "r-missing",
        "status": "completed",
        "pending": False,
        "live": {"available": False, "last_seq": 0},
        "report_available": False,
        "counts": None,
        "retest_of": None,
        "product": None,
        "source": "run",
    }
    # Empty must-scope report.
    empty = synthetic_empty_report()
    empty_dir = write_run_fixture(tmp_path, empty)
    register_run(state, empty, empty_dir)
    # Good report.
    good = synthetic_good_report()
    good_dir = write_run_fixture(tmp_path, good)
    register_run(state, good, good_dir)
    # Report with path=null and a broken image path.
    null_report = synthetic_buggy_report()
    null_report["run_id"] = "r-unavailable"
    null_report["report_id"] = "rep-r-unavailable"
    null_report["evidence"][0]["path"] = None  # E01 -> null
    null_report["evidence"][3]["path"] = "evidence/N-02/step-0000.png"  # E04 -> broken image
    null_dir = write_run_fixture(tmp_path, null_report)
    (null_dir / "evidence" / "N-02" / "step-0000.png").unlink()
    register_run(state, null_report, null_dir)

    with StubServer(state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-missing"), wait_until="domcontentloaded")
            page.wait_for_selector("#error-state:not([hidden])")
            error_text = _normalize(page.locator("#error-state").inner_text())
            assert "无法读取报告" in error_text and "r-missing" in error_text
            assert "不会显示零缺陷" in error_text
            assert page.locator("#report-content").is_hidden()
            body_text = page.locator("body").inner_text()
            assert "0 项必测通过" not in body_text
            assert "未发现确认缺陷" not in body_text
            assert errors["page"] == []
            assert_clean(errors, allow_http_errors=True)

        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-empty"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            assert page.locator("#report-conclusion").inner_text() == "未选择必测任务"
            content_text = _normalize(page.locator("#report-content").inner_text())
            assert "未选择必测任务" in content_text
            assert "100%" not in content_text
            assert "项必测通过" not in content_text
            assert "尚未选择必测任务" in page.locator("#case-list").inner_text()
            assert "本轮没有确认缺陷" in page.locator("#issue-empty").inner_text()
            assert "本轮没有证据条目" in page.locator("#evidence-list").inner_text()
            assert_clean(errors)

        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-good"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            assert page.locator("#report-conclusion").inner_text() == (
                "3/3 项必测通过。本轮未发现确认缺陷。"
            )
            assert page.locator("#key-frames").is_hidden()
            assert "本轮没有确认缺陷" in page.locator("#issue-empty").inner_text()
            assert "尚未选择必测任务" not in page.locator("body").inner_text()
            assert_clean(errors)

        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-unavailable"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            e01 = page.locator("#evidence-E01")
            assert e01.get_attribute("class") and "unavailable" in e01.get_attribute("class")
            assert "证据不可用" in e01.inner_text()
            assert e01.locator("img").count() == 0
            page.wait_for_function(
                "() => document.querySelector('#evidence-E04') && document.querySelector('#evidence-E04').textContent.includes('证据不可用')"
            )
            assert "证据不可用" in page.locator("#evidence-E04").inner_text()
            gap_text = _normalize(page.locator("#evidence-gap").inner_text())
            assert "E01" in gap_text and "E04" in gap_text
            assert_clean(errors, allow_http_errors=True)


def test_report_mobile_layout_stacks_frames_and_no_overflow_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    report = synthetic_buggy_report()
    run_dir = write_run_fixture(tmp_path, report)
    register_run(state, report, run_dir)
    with StubServer(state) as srv:
        for width, height in ((1440, 900), (1280, 800)):
            with open_page(chrome_browser, width=width, height=height) as (desktop_page, desktop_errors):
                desktop_page.goto(srv.url("/report/r-buggy"), wait_until="domcontentloaded")
                desktop_page.wait_for_selector("#report-content:not([hidden])")
                desktop_metrics = desktop_page.evaluate(
                    "() => ({scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth})"
                )
                assert desktop_metrics["scrollWidth"] <= desktop_metrics["innerWidth"] + 1, desktop_metrics
                desktop_columns = desktop_page.locator(".frame-compare").first.evaluate(
                    "el => getComputedStyle(el).gridTemplateColumns.trim().split(/\\s+/).length"
                )
                assert desktop_columns == 2
                assert_clean(desktop_errors)

        for width, height in ((390, 844), (320, 700)):
            with open_page(chrome_browser, width=width, height=height) as (page, errors):
                page.goto(srv.url("/report/r-buggy"), wait_until="domcontentloaded")
                page.wait_for_selector("#report-content:not([hidden])")
                metrics = page.evaluate(
                    "() => ({scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth})"
                )
                assert metrics["scrollWidth"] <= metrics["innerWidth"] + 1, metrics
                columns = page.locator(".frame-compare").first.evaluate(
                    "el => getComputedStyle(el).gridTemplateColumns.trim().split(/\\s+/).length"
                )
                assert columns == 1, "mobile must stack save/reopen frames vertically"
                image_boxes = page.locator(".frame-compare img").evaluate_all(
                    "imgs => imgs.map(img => img.getBoundingClientRect().width)"
                )
                assert len(image_boxes) == 2 and all(w > 100 for w in image_boxes)
                toggle_box = page.locator(".issue-toggle").first.bounding_box()
                assert toggle_box and toggle_box["height"] >= 44
                retest_box = page.locator(".retest-button").first.bounding_box()
                assert retest_box and retest_box["height"] >= 44
                assert page.locator("#report-conclusion").inner_text().startswith("先修 1 项")
                assert_clean(errors)


def test_report_runtime_mode_and_execution_location_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    cases = (
        ("deepseek", "r-runtime-deepseek", "本地隔离 Chrome · DeepSeek"),
        ("deepseek+jev", "r-runtime-jev", "本地隔离 Chrome · DeepSeek + Jev"),
        (None, "r-runtime-absent", "本地隔离 Chrome · 模型模式未记录"),
    )
    for mode, run_id, _expected in cases:
        run_dir = standard_buggy_run(tmp_path / f"case-{run_id}", run_id=run_id)
        if mode is not None:
            meta_path = run_dir / "run.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta["model_mode"] = mode
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report = build_run_report(run_dir)
        assert report["runtime"]["executor"] == "local-chrome"
        if mode is None:
            assert "model_mode" not in report["runtime"]
            assert "deepseek" not in json.dumps(report["runtime"], ensure_ascii=False).lower()
        else:
            assert report["runtime"]["model_mode"] == mode
        register_run(state, report, run_dir)

    with StubServer(state) as srv:
        for mode, run_id, expected in cases:
            with open_page(chrome_browser) as (page, errors):
                page.goto(srv.url("/report/" + run_id), wait_until="domcontentloaded")
                page.wait_for_selector("#report-content:not([hidden])")
                runtime_text = _normalize(page.locator("#report-runtime").inner_text())
                assert runtime_text == expected, (mode, runtime_text)
                assert page.locator("#report-runtime").is_visible()
                assert "先修 1 项" in page.locator("#report-conclusion").inner_text()
                if mode is None:
                    assert "DeepSeek" not in runtime_text and "Jev" not in runtime_text
                if mode == "deepseek+jev":
                    assert "DeepSeek + Jev" in runtime_text
                assert_clean(errors)

    # An older report.json without runtime still consults run.json model_mode (if present)
    # and otherwise shows 模型模式未记录 rather than inferring from the plan.
    legacy = synthetic_buggy_report()
    legacy["run_id"] = "r-runtime-legacy"
    legacy["report_id"] = "rep-r-runtime-legacy"
    legacy_dir = write_run_fixture(tmp_path / "legacy", legacy)
    state2 = StubState()
    register_run(state2, legacy, legacy_dir)
    with StubServer(state2) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-runtime-legacy"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            assert _normalize(page.locator("#report-runtime").inner_text()) == "本地隔离 Chrome · 模型模式未记录"
            assert "Jev" not in page.locator("#report-content").inner_text()
            assert_clean(errors)


def test_report_runtime_unknown_model_mode_and_unsafe_values_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    cases = (
        ("custom-model-v2", "r-runtime-unknown", "本地隔离 Chrome · custom-model-v2"),
        (None, "r-runtime-missing", "本地隔离 Chrome · 模型模式未记录"),
        ("sk-secret-abc", "r-runtime-secret-short", "本地隔离 Chrome · 模型模式未记录"),
        ("sk-secret-1234567890abcdef", "r-runtime-secret-long", "本地隔离 Chrome · 模型模式未记录"),
    )
    for mode, run_id, _expected in cases:
        run_dir = standard_buggy_run(tmp_path / f"case-{run_id}", run_id=run_id)
        if mode is not None:
            meta_path = run_dir / "run.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta["model_mode"] = mode
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report = build_run_report(run_dir)
        if mode == "custom-model-v2":
            assert report["runtime"]["model_mode"] == "custom-model-v2"
        elif mode is None:
            assert "model_mode" not in report["runtime"]
        elif mode == "sk-secret-abc":
            # Identifier-shaped, short enough to survive build redaction; the
            # page itself must refuse to render credential-like text.
            assert report["runtime"]["model_mode"] == mode
        else:
            # Longer secret-like text is redacted by build; the bracketed
            # placeholder still must not be treated as a displayable mode.
            assert report["runtime"]["model_mode"] == "[redacted-secret]"
            assert mode not in json.dumps(report, ensure_ascii=False)
        register_run(state, report, run_dir)

    # Cloud executor keeps its own location label with an unknown safe mode.
    cloud_dir = standard_buggy_run(tmp_path / "case-cloud", run_id="r-runtime-cloud-custom")
    cloud_meta_path = cloud_dir / "run.json"
    cloud_meta = json.loads(cloud_meta_path.read_text(encoding="utf-8"))
    cloud_meta["runtime"] = {"executor": "cloud-isolated-chrome"}
    cloud_meta["model_mode"] = "custom-model-v2"
    cloud_meta_path.write_text(json.dumps(cloud_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    cloud_report = build_run_report(cloud_dir)
    assert cloud_report["runtime"]["executor"] == "cloud-isolated-chrome"
    assert cloud_report["runtime"]["model_mode"] == "custom-model-v2"
    register_run(state, cloud_report, cloud_dir)

    # Unsafe values injected past build (overlong / spaces) are never rendered.
    unsafe = (
        ("custom-model-" + "x" * 40, "r-runtime-overlong"),
        ("bad value with spaces", "r-runtime-spaces"),
    )
    for mode, run_id in unsafe:
        run_dir = standard_buggy_run(tmp_path / run_id, run_id=run_id)
        report = build_run_report(run_dir)
        report["runtime"]["model_mode"] = mode
        register_run(state, report, run_dir)

    with StubServer(state) as srv:
        for mode, run_id, expected in cases:
            with open_page(chrome_browser) as (page, errors):
                page.goto(srv.url("/report/" + run_id), wait_until="domcontentloaded")
                page.wait_for_selector("#report-content:not([hidden])")
                runtime_text = _normalize(page.locator("#report-runtime").inner_text())
                assert runtime_text == expected, (mode, runtime_text)
                if mode is not None and mode.startswith("sk-"):
                    content_text = page.locator("#report-content").inner_text()
                    assert mode not in content_text
                    assert "sk-secret" not in content_text
                    assert "[redacted-secret]" not in runtime_text
                assert_clean(errors)

        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-runtime-cloud-custom"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            assert _normalize(page.locator("#report-runtime").inner_text()) == "隔离云浏览器 · custom-model-v2"
            assert_clean(errors)

        for mode, run_id in unsafe:
            with open_page(chrome_browser) as (page, errors):
                page.goto(srv.url("/report/" + run_id), wait_until="domcontentloaded")
                page.wait_for_selector("#report-content:not([hidden])")
                assert _normalize(page.locator("#report-runtime").inner_text()) == "本地隔离 Chrome · 模型模式未记录"
                content_text = page.locator("#report-content").inner_text()
                assert mode not in content_text
                assert "xxxx" not in content_text
                assert_clean(errors)


def test_report_identity_short_names_roles_and_legacy_fallback_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    # --- Built report: user_short_name / user_role drive the page.
    built_state = StubState()
    run_dir = standard_buggy_run(tmp_path / "built", run_id="r-ident-built")
    report = build_run_report(run_dir)
    assert report["cases"][0]["user_short_name"] == "小禾"
    assert report["cases"][0]["user_role"] == "新手"
    register_run(built_state, report, run_dir)
    with StubServer(built_state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-ident-built"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")

            chip1 = page.locator(".case-card[data-case-id='N-01'] .user-chip")
            assert _normalize(chip1.inner_text()) == "U1 · 小禾 · 新手"
            assert chip1.get_attribute("data-user-color") == "c1"
            assert chip1.locator(".user-chip-id").inner_text() == "U1"
            assert chip1.locator(".user-chip-short").inner_text() == "小禾"
            assert chip1.locator(".user-chip-role").inner_text() == "新手"
            assert chip1.locator(".user-chip-sep").count() == 2

            chip2 = page.locator(".case-card[data-case-id='N-02'] .user-chip")
            assert _normalize(chip2.inner_text()) == "U2 · 阿迅 · 高频用户"
            assert chip2.get_attribute("data-user-color") == "c2"
            chip3 = page.locator(".case-card[data-case-id='N-03'] .user-chip")
            assert _normalize(chip3.inner_text()) == "U3 · 小岚 · 回访者"
            assert chip3.get_attribute("data-user-color") == "c3"

            participants = _normalize(page.locator("#coverage-details-body").text_content() or "")
            assert "U1 · 小禾 · 新手" in participants
            assert "U2 · 阿迅 · 高频用户" in participants
            assert "U3 · 小岚 · 回访者" in participants

            page.locator(".issue-toggle").first.click()
            detail = page.locator("#issue-detail-I-01")
            assert detail.is_visible()
            detail_text = _normalize(detail.inner_text())
            assert "U3 · 小岚 · 回访者" in detail_text
            assert "N-03（U3 · 小岚 · 回访者，FAIL）" in detail_text

            page.wait_for_selector("#key-frames:not([hidden])")
            frame_chip = page.locator("#key-frames .frame-block .user-chip").first
            assert _normalize(frame_chip.inner_text()) == "U3 · 小岚 · 回访者"

            evidence_head = _normalize(page.locator("#evidence-E08 .case-summary").inner_text())
            assert "N-03 · U3 · 小岚 · 回访者 · 第 0 步" in evidence_head

            details_text = _normalize(page.locator("#details-body").text_content() or "")
            assert "N-01 · U1 · 小禾 · 新手 · finished" in details_text
            assert "N-03 · U3 · 小岚 · 回访者 · finished" in details_text

            page.locator(".retest-button").first.click()
            page.wait_for_selector("#retest-dialog[open]")
            summary = _normalize(page.locator("#retest-selected-summary").inner_text())
            assert "用户 U3 · 小岚 · 回访者" in summary
            option_text = _normalize(page.locator("#retest-case option").first.inner_text())
            assert option_text.startswith("N-03 · U3 · 小岚 · 回访者")
            page.locator("#retest-cancel").click()
            assert_clean(errors, allow_http_errors=True)

    # --- Regenerated fixed sample carries short names/roles; older reports
    # without those fields still fall back to shared resolution for the same chips.
    legacy_state = StubState()
    legacy_report = json.loads((SAMPLE_REPLAY_DIR / "report.json").read_text(encoding="utf-8"))
    assert legacy_report["run_id"] == "r-20261222T123852Z-b13f"
    expected_legacy_chips = {
        "N-01": ("小禾", "新手"),
        "N-02": ("阿迅", "高频用户"),
        "N-03": ("小岚", "回访者"),
    }
    for case in legacy_report["cases"]:
        short_name, role = expected_legacy_chips[case["case_id"]]
        assert case["user_short_name"] == short_name
        assert case["user_role"] == role
        case.pop("user_short_name", None)
        case.pop("user_role", None)
    legacy_dir = write_run_fixture(tmp_path / "legacy-sample", legacy_report)
    register_run(legacy_state, legacy_report, legacy_dir)
    with StubServer(legacy_state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/" + legacy_report["run_id"]), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            expected_chips = {
                "N-01": "U1 · 小禾 · 新手",
                "N-02": "U2 · 阿迅 · 高频用户",
                "N-03": "U3 · 小岚 · 回访者",
            }
            for case_id, expected in expected_chips.items():
                chip = page.locator(f".case-card[data-case-id='{case_id}'] .user-chip")
                assert _normalize(chip.inner_text()) == expected
                assert chip.locator(".user-chip-id").count() == 1
                assert chip.locator(".user-chip-short").count() == 1
                assert chip.locator(".user-chip-role").count() == 1
            ev_head = _normalize(page.locator("#evidence-E01 .case-summary").inner_text())
            assert "N-01 · U1 · 小禾 · 新手" in ev_head
            details_text = _normalize(page.locator("#details-body").text_content() or "")
            assert "N-03 · U3 · 小岚 · 回访者" in details_text
            assert_clean(errors, allow_http_errors=True)

    # --- Old report with explicit "·"/"•" names and an unknown user id.
    split_state = StubState()
    split_report = synthetic_buggy_report()
    split_report["run_id"] = "r-ident-split"
    split_report["report_id"] = "rep-r-ident-split"
    split_cases = {c["case_id"]: c for c in split_report["cases"]}
    split_cases["N-01"]["user_id"] = "U1"
    split_cases["N-01"]["user_name"] = "小禾·新手"
    split_cases["N-02"]["user_id"] = "U2"
    split_cases["N-02"]["user_name"] = "阿迅•急性子"
    split_cases["N-03"]["user_id"] = "X9"
    split_cases["N-03"]["user_name"] = "外部访客"
    for case in split_report["cases"]:
        assert "user_short_name" not in case
        assert "user_role" not in case
    split_report["issues"][0]["affected_users"] = ["X9"]
    for item in split_report["evidence"]:
        if item["case_id"] == "N-03":
            item["user_id"] = "X9"
    for session in split_report["sessions"]:
        if session["case_id"] == "N-03":
            session["user_id"] = "X9"
    split_dir = write_run_fixture(tmp_path / "split", split_report)
    register_run(split_state, split_report, split_dir)
    with StubServer(split_state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/report/r-ident-split"), wait_until="domcontentloaded")
            page.wait_for_selector("#report-content:not([hidden])")
            chip1 = page.locator(".case-card[data-case-id='N-01'] .user-chip")
            assert _normalize(chip1.inner_text()) == "U1 · 小禾 · 新手"
            chip2 = page.locator(".case-card[data-case-id='N-02'] .user-chip")
            assert _normalize(chip2.inner_text()) == "U2 · 阿迅 · 急性子"
            chip3 = page.locator(".case-card[data-case-id='N-03'] .user-chip")
            assert _normalize(chip3.inner_text()) == "X9 · 外部访客"
            assert chip3.locator(".user-chip-id").inner_text() == "X9"
            assert chip3.locator(".user-chip-short").inner_text() == "外部访客"
            assert chip3.locator(".user-chip-role").count() == 0
            assert chip3.locator(".user-chip-sep").count() == 1

            page.locator(".issue-toggle").first.click()
            detail_text = _normalize(page.locator("#issue-detail-I-01").inner_text())
            assert "X9 · 外部访客" in detail_text
            assert "N-03（X9 · 外部访客，FAIL）" in detail_text
            evidence_head = _normalize(page.locator("#evidence-E06 .case-summary").inner_text())
            assert "X9 · 外部访客" in evidence_head
            details_text = _normalize(page.locator("#details-body").text_content() or "")
            assert "N-03 · X9 · 外部访客" in details_text
            page.wait_for_selector("#key-frames:not([hidden])")
            frame_chip = page.locator("#key-frames .frame-block .user-chip").first
            assert _normalize(frame_chip.inner_text()) == "X9 · 外部访客"
            assert_clean(errors, allow_http_errors=True)
