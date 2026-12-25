"""T-080/T-082 visual v3 acceptance tests (real Chrome smoke level).

These tests drive the real local Google Chrome against the local stub server that
serves the real static files in ``web/`` and the read-only ``samples/replay-demo``
snapshot. They verify the v3 design tokens, the three-viewport hero composition,
the 3320 ms collaborative build keyframes, input yield / keyboard skip / reduced
motion, the three scroll relays (E09/E10), and the model settings / plan preview
surfaces. They are NOT live-model or real-product end-to-end acceptance evidence.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

from web_fixtures import (
    MODEL_SETTINGS_STUB_JS,
    StubServer,
    StubState,
    default_analyze_result,
    moves_replay_events_jsonl,
    register_replay_sample,
)

FAKE_CLOCK = """
(() => {
  window.__clock = 0;
  window.__rafQueue = [];
  let nextId = 1;
  performance.now = () => window.__clock;
  window.requestAnimationFrame = (cb) => {
    const id = nextId++;
    window.__rafQueue.push({ id, cb });
    return id;
  };
  window.cancelAnimationFrame = (id) => {
    window.__rafQueue = window.__rafQueue.filter((item) => item.id !== id);
  };
  window.__step = (ms) => {
    const q = window.__rafQueue.splice(0);
    q.forEach((item) => item.cb(window.__clock + ms));
    window.__clock += ms;
  };
})();
"""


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
                pytest.skip("未找到本机真实 Google Chrome，跳过 T-082 视觉 v3 真实浏览器冒烟")
            raise
        try:
            yield browser
        finally:
            browser.close()


@contextmanager
def open_page(
    browser: Any,
    *,
    width: int = 1440,
    height: int = 900,
    reduced_motion: str | None = None,
    fake_clock: bool = False,
    has_touch: bool = False,
) -> Iterator[tuple[Page, dict[str, list[str]]]]:
    context_options: dict[str, Any] = {"viewport": {"width": width, "height": height}, "locale": "zh-CN"}
    if reduced_motion:
        context_options["reduced_motion"] = reduced_motion
    if has_touch:
        context_options["has_touch"] = True
    context = browser.new_context(**context_options)
    page = context.new_page()
    page.set_default_timeout(9000)
    errors: dict[str, list[str]] = {"page": [], "console": []}
    page.on("pageerror", lambda exc: errors["page"].append(str(exc)))

    def on_console(message: Any) -> None:
        if message.type == "error":
            errors["console"].append(message.text)

    page.on("console", on_console)
    if fake_clock:
        page.add_init_script(FAKE_CLOCK)
    try:
        yield page, errors
    finally:
        context.close()


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _site_state(*, real_model_files: bool = False) -> StubState:
    state = StubState()
    if not real_model_files:
        state.model_settings_js = MODEL_SETTINGS_STUB_JS
        state.model_settings_css = ""
    register_replay_sample(state)
    return state


def _wait_sample_ready(page: Page, *, polling: float | int | None = None) -> None:
    page.wait_for_function(
        "() => { const img = document.querySelector('.sample-window[data-case-id=\"N-03\"] [data-sample-img]');"
        " return img && img.getAttribute('src') && img.complete && img.naturalWidth > 0; }",
        timeout=8000,
        polling=polling,
    )


def _assert_clean(errors: dict[str, list[str]]) -> None:
    assert errors["page"] == [], f"page JS errors: {errors['page']}"
    assert errors["console"] == [], f"console errors: {errors['console']}"


def _scroll_to_section(page: Page, selector: str) -> None:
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


def _rect(page: Page, selector: str) -> list[float]:
    return page.evaluate(
        """(sel) => {
          const el = document.querySelector(sel);
          if (!el) return null;
          const r = el.getBoundingClientRect();
          return [r.left, r.top, r.width, r.height];
        }""",
        selector,
    )


def _build_snapshot(page: Page) -> dict[str, Any]:
    return page.evaluate(
        """() => {
          const rect = (el) => {
            if (!el) return null;
            const r = el.getBoundingClientRect();
            return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height };
          };
          const hero = document.querySelector('#hero-demo');
          const wins = {};
          document.querySelectorAll('.sample-window').forEach((w) => {
            wins[w.dataset.caseId] = {
              rect: rect(w),
              started: w.dataset.buildStarted,
              built: w.dataset.built,
              edge: w.dataset.buildEdge,
              headReady: w.classList.contains('head-ready'),
              dragging: w.classList.contains('is-dragging'),
              task: w.querySelector('.window-task').textContent,
              caret: Boolean(w.querySelector('.task-caret') && !w.querySelector('.task-caret').hidden),
            };
          });
          const ptrs = {};
          document.querySelectorAll('#tj-demo-layer .demo-pointer').forEach((el) => {
            ptrs[el.dataset.key] = {
              hidden: el.hidden,
              tool: el.dataset.tool || 'arrow',
              opacity: Number(el.style.opacity || '1'),
              rect: rect(el),
              tag: rect(el.querySelector('.ptr-tag')),
              tagText: (el.querySelector('.ptr-tag') || {}).textContent || '',
              flipX: el.classList.contains('flip-x'),
              flipY: el.classList.contains('flip-y'),
            };
          });
          const visible = (sel) => {
            const el = document.querySelector(sel);
            if (!el || el.hidden) return null;
            return { rect: rect(el), opacity: Number(getComputedStyle(el).opacity) };
          };
          const hints = [...document.querySelectorAll('.demo-hint')].filter((h) => !h.hidden).map((h) => h.textContent);
          const accent = document.querySelector('.title-accent');
          return {
            state: hero.dataset.demoState,
            demoTime: Number(hero.dataset.demoTime || 0),
            modeBadgeVisible: !document.querySelector('#demo-mode-badge').hidden,
            sampleTitleHidden: document.querySelector('#sample-title').hidden,
            sampleTitle: document.querySelector('#sample-title').textContent,
            layerHidden: document.querySelector('#tj-demo-layer').hidden,
            wins,
            ptrs,
            selection: visible('#tj-demo-layer .demo-selection:not(.is-dim)'),
            dimBox: visible('#tj-demo-layer .demo-selection.is-dim'),
            originRing: visible('#tj-demo-layer .demo-origin-ring'),
            rulerH: visible('#tj-demo-layer .demo-ruler:not(.is-vertical)'),
            alignV: visible('#tj-demo-layer .demo-align-line.is-vertical'),
            spacingX: visible('#tj-demo-layer .demo-spacing-line.is-horizontal'),
            spacingY: visible('#tj-demo-layer .demo-spacing-line:not(.is-horizontal)'),
            hints: hints,
            ink: accent ? getComputedStyle(accent).getPropertyValue('--ink').trim() : '',
            sampleImgs: [...document.querySelectorAll('[data-sample-img]')].map((i) => i.getAttribute('src')),
            samplePointers: [...document.querySelectorAll('.sample-pointer')].filter((p) => !p.hidden).length,
            form: rect(document.querySelector('.hero-form-wrap')),
            nav: rect(document.querySelector('.site-header')),
          };
        }"""
    )


def _advance(page: Page, delta_ms: int, *, settle_ms: int = 0) -> None:
    page.evaluate("(ms) => window.__step(ms)", delta_ms)
    if settle_ms:
        page.wait_for_timeout(settle_ms)


# ---------------------------------------------------------------------------
# 1. Tokens and report compatibility
# ---------------------------------------------------------------------------


def test_v3_tokens_and_report_compatibility_real_chrome(chrome_browser: Any) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900, reduced_motion="reduce") as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            tokens = page.evaluate(
                """() => {
                  const root = getComputedStyle(document.documentElement);
                  const body = getComputedStyle(document.body);
                  const read = (style, name) => style.getPropertyValue(name).trim();
                  const names = ['--canvas','--surface','--recess','--ink','--secondary','--muted','--hairline','--boundary',
                    '--action','--action-hover','--action-pressed','--focus','--selection','--align',
                    '--pass','--fail','--blocked','--not-run','--pass-bg','--fail-bg','--blocked-bg','--not-run-bg',
                    '--night','--night-text','--night-dim','--user-c1','--user-c1-text','--user-c2','--user-c2-text',
                    '--user-c3','--user-c3-text','--user-c4','--user-c4-text','--user-c5','--user-c5-text',
                    '--radius-16','--radius-11','--radius-9','--radius-7','--radius-2','--shadow-window','--shadow-form',
                    '--ease-travel','--ease-draw','--ease-snap','--ease-exit','--font-size-hero','--line-height-hero'];
                  const out = {};
                  names.forEach((n) => { out[n] = read(body, n) || read(root, n); });
                  const accent = document.querySelector('.title-accent');
                  out['accent-color'] = accent ? getComputedStyle(accent).color : '';
                  out['accent-after'] = accent ? getComputedStyle(accent, '::after').backgroundColor : '';
                  return out;
                }"""
            )
            assert tokens["--canvas"] == "#F7FAFF"
            assert tokens["--surface"] == "#FFFFFF"
            assert tokens["--recess"] == "#EDF3FF"
            assert tokens["--ink"] == "#121C38"
            assert tokens["--secondary"] == "#4C5A72"
            assert tokens["--muted"] == "#5A6980"
            assert tokens["--hairline"] == "#DAE2F0"
            assert tokens["--boundary"] == "#697996"
            assert tokens["--action"] == "#2045F5"
            assert tokens["--action-hover"] == "#1837D1"
            assert tokens["--action-pressed"] == "#142B9F"
            assert tokens["--selection"] == "#DBE6FF"
            assert tokens["--align"] == "#DA466C"
            assert (tokens["--pass"], tokens["--pass-bg"]) == ("#087452", "#E1F8EF")
            assert (tokens["--fail"], tokens["--fail-bg"]) == ("#B42344", "#FFEBF0")
            assert (tokens["--blocked"], tokens["--blocked-bg"]) == ("#865000", "#FFF2D6")
            assert (tokens["--not-run"], tokens["--not-run-bg"]) == ("#52627B", "#EDF1F7")
            assert tokens["--night"] == "#101A32"
            assert tokens["--night-text"] == "#F7FAFF"
            assert tokens["--night-dim"] == "#B9C8E2"
            assert tokens["--user-c1"] == "#2651FA" and tokens["--user-c1-text"] == "#FFFFFF"
            assert tokens["--user-c2"] == "#FF6B3D" and tokens["--user-c2-text"] == "#24120A"
            assert tokens["--user-c3"] == "#08C49B" and tokens["--user-c3-text"] == "#06271F"
            assert tokens["--user-c4"] == "#7A48E5" and tokens["--user-c4-text"] == "#FFFFFF"
            assert tokens["--user-c5"] == "#F25298" and tokens["--user-c5-text"] == "#22091C"
            assert tokens["--radius-16"] == "16px"
            assert tokens["--radius-11"] == "11px"
            assert tokens["--radius-9"] == "9px"
            assert tokens["--radius-7"] == "7px"
            assert tokens["--radius-2"] == "2px"
            assert "#132B5508" in tokens["--shadow-window"] and "#16345C26" in tokens["--shadow-window"]
            assert "#2045F529" in tokens["--shadow-form"]
            assert tokens["--ease-travel"] == "cubic-bezier(.36, 0, .16, 1)"
            assert tokens["--ease-draw"] == "cubic-bezier(.28, .06, .26, 1)"
            assert tokens["--ease-snap"] == "cubic-bezier(.16, 1, .3, 1)"
            assert tokens["--ease-exit"] == "cubic-bezier(.4, 0, 1, 1)"
            assert tokens["--font-size-hero"] == "76px"
            assert tokens["--line-height-hero"] == "84px"
            assert tokens["accent-color"] == "rgb(32, 69, 245)"
            assert tokens["accent-after"] == "rgb(32, 69, 245)"
            _assert_clean(errors)

        # The report page keeps the T-011 palette/metrics through body.report-page.
        with open_page(chrome_browser, width=1280, height=900, reduced_motion="reduce") as (page, errors):
            page.goto(srv.url("/report/r-v3-token-check"), wait_until="domcontentloaded")
            page.wait_for_selector("body.report-page")
            report_tokens = page.evaluate(
                """() => {
                  const body = getComputedStyle(document.body);
                  const read = (n) => body.getPropertyValue(n).trim();
                  return {
                    canvas: read('--canvas'), ink: read('--ink'), text: read('--text'),
                    secondary: read('--secondary'), divider: read('--divider'), pass: read('--pass'),
                    fail: read('--fail'), hero: read('--font-size-hero'), radius: read('--radius'),
                    statusPass: read('--status-pass'), userC1: read('--user-c1'), userC2: read('--user-c2'),
                  };
                }"""
            )
            assert report_tokens["canvas"] == "#F8F8F4"
            assert report_tokens["ink"] == "#191B1E" and report_tokens["text"] == "#191B1E"
            assert report_tokens["secondary"] == "#565C63"
            assert report_tokens["divider"] == "#D8DAD5"
            assert report_tokens["pass"] == "#166444"
            assert report_tokens["fail"] == "#AC2929"
            assert report_tokens["hero"] == "52px"
            assert report_tokens["radius"] == "8px"
            assert report_tokens["statusPass"] == "#166444"
            # Identity colors stay shared across site, live and report.
            assert report_tokens["userC1"] == "#2651FA"
            assert report_tokens["userC2"] == "#FF6B3D"
            # Unknown report id returns 404s from the stub; no JS errors may occur.
            assert errors["page"] == [], errors["page"]
            http_only = [msg for msg in errors["console"] if "Failed to load resource" not in msg]
            assert http_only == [], http_only


# ---------------------------------------------------------------------------
# 2. Three-viewport hero composition (§3.1)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "width,height,expected",
    [
        (
            1440,
            900,
            {
                "header": 72,
                "title_top": 196,
                "lede_top": 388,
                "label_top": 484,
                "urlbar": [72, 512, 496, 64],
                "stage_top": 112,
                "col_x": 632,
                "col_w": 736,
                "upper": [164, 360, 260, 16],
                "lower": [440, 736, 324],
                "play_top": 776,
            },
        ),
        (
            1280,
            800,
            {
                "header": 64,
                "title_top": 166,
                "lede_top": 342,
                "label_top": 430,
                "urlbar": [56, 458, 448, 60],
                "stage_top": 88,
                "col_x": 552,
                "col_w": 672,
                "upper": [140, 328, 240, 16],
                "lower": [396, 672, 288],
                "play_top": 692,
            },
        ),
        (
            390,
            844,
            {
                "header": 56,
                "title_top": 76,
                "lede_top": 184,
                "label_top": None,
                "urlbar": [16, 248, 358, 108],
                "stage_top": 412,
                "col_x": 16,
                "col_w": 358,
                "upper": [464, 174, 120, 10],
                "lower": [594, 358, 188],
                "play_top": 790,
            },
        ),
    ],
)
def test_v3_hero_composition_three_viewports_real_chrome(
    chrome_browser: Any, width: int, height: int, expected: dict[str, Any]
) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=width, height=height, reduced_motion="reduce") as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            _wait_sample_ready(page)
            page.wait_for_timeout(200)
            geo = page.evaluate(
                """() => {
                  const rect = (sel) => {
                    const el = document.querySelector(sel);
                    if (!el) return null;
                    const r = el.getBoundingClientRect();
                    return [r.left, r.top, r.width, r.height];
                  };
                  const wins = [...document.querySelectorAll('.sample-window')].map((w) => {
                    const r = w.getBoundingClientRect();
                    const head = w.querySelector('.window-head').getBoundingClientRect();
                    return { cid: w.dataset.caseId, l: r.left, t: r.top, w: r.width, h: r.height, head: head.height };
                  });
                  return {
                    scrollW: document.documentElement.scrollWidth,
                    innerW: window.innerWidth,
                    header: rect('.site-header'),
                    title: rect('#hero-title'),
                    lede: rect('.hero-lede'),
                    label: rect('.url-label'),
                    urlbar: rect('.url-bar'),
                    urlField: rect('.url-field'),
                    start: rect('#start-button'),
                    count: rect('.count-control'),
                    stage: rect('.stage-bar'),
                    windows: wins,
                    play: rect('.play-bar'),
                    footer: rect('footer'),
                    titleText: document.querySelector('#hero-title').innerText,
                    titleAccent: getComputedStyle(document.querySelector('.title-accent')).color,
                    titleStroke: getComputedStyle(document.querySelector('.title-accent'), '::after').backgroundColor,
                    navTexts: [...document.querySelectorAll('#site-nav a')].map((a) => a.textContent.trim()),
                    navVisible: Boolean(document.querySelector('#site-nav').offsetParent),
                    modelBtnVisible: Boolean(document.querySelector('#tj-model-settings-open').offsetParent),
                    menuVisible: Boolean(document.querySelector('#mobile-menu-button').offsetParent),
                    githubInHeader: Boolean(document.querySelector('.site-header a[href*="github"]')),
                    githubInFooter: Boolean(document.querySelector('footer a[href*="github"]')),
                    names: [...document.querySelectorAll('.window-name')].map((el) => ({
                      text: el.textContent.trim(), color: getComputedStyle(el).color, bg: getComputedStyle(el).backgroundColor,
                    })),
                    arrows: [...document.querySelectorAll('.window-arrow')].map((el) => getComputedStyle(el).color),
                    winSteps: [...document.querySelectorAll('.window-step')].map((el) => el.textContent),
                    sampleTitle: document.querySelector('#sample-title').textContent,
                    titleCount: document.querySelectorAll('#hero-title').length,
                    titleAccentCount: [...document.querySelectorAll('#hero-title')].filter((h) => h.textContent.includes('哪一步')).length,
                  };
                }"""
            )
            assert geo["scrollW"] <= geo["innerW"] + 1, geo["scrollW"]
            assert geo["titleCount"] == 1 and geo["titleAccentCount"] == 1
            assert _normalize(geo["titleText"]) == "AI 用户会 卡在哪一步？"
            assert geo["titleAccent"] == "rgb(32, 69, 245)"
            assert geo["titleStroke"] == "rgb(32, 69, 245)"
            # Navigation: sections + model settings; GitHub only in footer.
            assert geo["navTexts"] == ["网页测试", "App", "Skill", "文档"]
            assert geo["githubInHeader"] is False and geo["githubInFooter"] is True
            assert geo["modelBtnVisible"] is True
            assert geo["menuVisible"] == (width <= 767)
            assert geo["navVisible"] == (width > 767)

            assert abs(geo["header"][3] - expected["header"]) <= 1, geo["header"]
            assert abs(geo["title"][1] - expected["title_top"]) <= 2, geo["title"]
            assert abs(geo["lede"][1] - expected["lede_top"]) <= 2, geo["lede"]
            if expected["label_top"] is None:
                # 390: label is built into the URL bar and stays visible.
                assert geo["label"] is not None and geo["label"][2] > 0 and geo["label"][3] > 0
                field = geo["urlField"]
                assert abs(field[1] - 248) <= 2 and abs(field[3] - 52) <= 2, field
                assert abs(geo["start"][1] - 308) <= 2 and abs(geo["start"][3] - 48) <= 2, geo["start"]
            else:
                assert abs(geo["label"][1] - expected["label_top"]) <= 2, geo["label"]
            for got, want in zip(geo["urlbar"], expected["urlbar"]):
                assert abs(got - want) <= 2, (geo["urlbar"], expected["urlbar"])
            assert geo["urlbar"][3] >= 52
            assert abs(geo["stage"][1] - expected["stage_top"]) <= 2, geo["stage"]
            assert abs(geo["windows"][0]["l"] - expected["col_x"]) <= 2, geo["windows"]
            assert abs(geo["windows"][0]["w"] - expected["upper"][1]) <= 2, geo["windows"]
            assert abs(geo["windows"][0]["h"] - expected["upper"][2]) <= 2, geo["windows"]
            assert abs(geo["windows"][1]["l"] - (expected["col_x"] + expected["upper"][1] + expected["upper"][3])) <= 2
            assert abs(geo["windows"][2]["t"] - expected["lower"][0]) <= 2, geo["windows"]
            assert abs(geo["windows"][2]["w"] - expected["lower"][1]) <= 2 and abs(geo["windows"][2]["h"] - expected["lower"][2]) <= 2
            assert abs(geo["play"][1] - expected["play_top"]) <= 2, geo["play"]
            assert all(w["head"] == (28 if width <= 767 else 36) for w in geo["windows"]), geo["windows"]
            # All three windows visible with real initial frames; title/name ink + identity arrows.
            assert page.locator(".sample-window:visible").count() == 3
            assert page.locator("#url-input").is_visible()
            assert page.locator("#start-button").is_visible() and page.locator("#user-count").is_visible()
            assert all(src and src.endswith("/step-0000.png") for src in page.locator("[data-sample-img]").evaluate_all("imgs => imgs.map(i => i.getAttribute('src'))"))
            assert [n["text"] for n in geo["names"]] == ["小禾", "阿迅", "小岚"]
            assert all(n["color"] == "rgb(18, 28, 56)" and n["bg"] == "rgba(0, 0, 0, 0)" for n in geo["names"])
            assert geo["arrows"] == ["rgb(38, 81, 250)", "rgb(189, 56, 16)", "rgb(0, 114, 90)"]
            assert all("步骤快照" in s and "第 0 步" in s for s in geo["winSteps"])
            assert "样例回放 · 3 人" in geo["sampleTitle"] and "本地笔记" in geo["sampleTitle"]
            assert page.locator("#mobile-thumbs").is_hidden()
            _assert_clean(errors)


# ---------------------------------------------------------------------------
# 3. 3320 ms collaborative build keyframes (§3.2)
# ---------------------------------------------------------------------------


def test_v3_build_3320ms_keyframes_real_chrome(chrome_browser: Any) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900, fake_clock=True) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_timeout(160)
            s0 = _build_snapshot(page)
            assert s0["state"] == "running" and s0["demoTime"] == 0
            assert s0["modeBadgeVisible"] is True and s0["sampleTitleHidden"] is True
            assert all(not w["started"] or w["started"] == "false" for w in s0["wins"].values())

            # 0.30 s: three arrows gather around O (32 px empty circle), one persona each.
            _advance(page, 300, settle_ms=20)
            s300 = _build_snapshot(page)
            assert s300["originRing"] is not None and abs(s300["originRing"]["rect"]["width"] - 32) <= 1
            ptrs300 = [p for p in s300["ptrs"].values() if not p["hidden"] and p["opacity"] > 0.2]
            assert len(ptrs300) == 3, s300["ptrs"]
            assert {p["tagText"] for p in ptrs300} == {"小禾", "阿迅", "小岚"}
            assert s300["samplePointers"] == 0 and all(src is None for src in s300["sampleImgs"])
            assert all(s300["ptrs"][k]["rect"] is not None for k in ("c1", "c2", "c3"))

            # 0.65 s: N-02 and N-03 are being dragged by two different people; pointer
            # tip tracks the held edge/corner within 2 CSS px.
            _advance(page, 350, settle_ms=20)
            s650 = _build_snapshot(page)
            n2, n3 = s650["wins"]["N-02"]["rect"], s650["wins"]["N-03"]["rect"]
            c2, c3 = s650["ptrs"]["c2"]["rect"], s650["ptrs"]["c3"]["rect"]
            assert s650["wins"]["N-02"]["dragging"] and s650["wins"]["N-03"]["dragging"]
            assert abs(c2["left"] - n2["right"]) <= 2 and abs(c2["top"] - n2["top"]) <= 2, (c2, n2)
            assert abs(c3["left"] - n3["left"]) <= 2 and abs(c3["top"] - n3["bottom"]) <= 2, (c3, n3)
            assert s650["ptrs"]["c2"]["tool"] == "cross"
            assert n3["right"] - n3["left"] < 736 - 10 and n2["height"] > 20

            # 0.85 s: 小禾 draws the "哪一步" selection box + pen underline while 阿迅
            # types in the right header and 小岚 extends the lower window edge.
            _advance(page, 200, settle_ms=130)
            s850 = _build_snapshot(page)
            assert s850["selection"] is not None and s850["selection"]["rect"]["width"] > 20
            assert s850["ptrs"]["c1"]["tool"] == "pen"
            assert s850["ptrs"]["c2"]["tool"] in ("ibeam", "cross")
            assert s850["wins"]["N-02"]["task"].startswith("连"), s850["wins"]["N-02"]
            assert s850["wins"]["N-03"]["started"] == "true"
            n3_850 = s850["wins"]["N-03"]["rect"]
            assert abs(n3_850["left"] - 632) <= 1 and abs(n3_850["right"] - 1000) <= 1 and abs(n3_850["top"] - 456) <= 1
            # 小禾 (title ink + selection) and 阿迅 (header typing) change different objects together.
            assert s850["wins"]["N-01"]["started"] == "false"
            assert s850["samplePointers"] == 0 and all(src is None for src in s850["sampleImgs"])
            # Names never intrude into the form / nav columns on desktop.
            form = s850["form"]
            nav = s850["nav"]
            for key, p in s850["ptrs"].items():
                if p["hidden"] or not p["tag"]:
                    continue
                tag = p["tag"]
                assert not (tag["left"] < form["right"] + 24 and tag["right"] > form["left"] - 24 and tag["top"] < form["bottom"] + 24 and tag["bottom"] > form["top"] - 24), (key, tag, form)
                assert tag["top"] >= nav["bottom"] + 0, (key, tag, nav)

            # 1.35 s: 阿迅 finished typing "连续编辑"; 小禾 drags N-01; 小岚 drags N-03 right edge.
            _advance(page, 500, settle_ms=20)
            s1350 = _build_snapshot(page)
            assert s1350["wins"]["N-02"]["task"] == "连续编辑"
            assert s1350["wins"]["N-01"]["started"] == "true" and s1350["wins"]["N-01"]["dragging"]
            assert 0 < s1350["wins"]["N-01"]["rect"]["width"] < 392
            assert 1000 < s1350["wins"]["N-03"]["rect"]["right"] < 1368
            c1, n1 = s1350["ptrs"]["c1"]["rect"], s1350["wins"]["N-01"]["rect"]
            c3b, n3b = s1350["ptrs"]["c3"]["rect"], s1350["wins"]["N-03"]["rect"]
            assert abs(c1["left"] - n1["right"]) <= 2 and abs(c1["top"] - n1["bottom"]) <= 2, (c1, n1)
            assert abs(c3b["left"] - n3b["right"]) <= 2 and abs(c3b["top"] - n3b["bottom"]) <= 2, (c3b, n3b)
            assert s1350["wins"]["N-01"]["dragging"] and s1350["wins"]["N-03"]["dragging"]

            # 1.55 s: only on landing, the green right edge flashes the alignment guide at D.
            _advance(page, 200, settle_ms=20)
            s1550 = _build_snapshot(page)
            assert s1550["alignV"] is not None and abs(s1550["alignV"]["rect"]["left"] - 1368) <= 1
            assert s1550["alignV"]["rect"]["height"] > 280

            # 1.90 s: equal widths, 16 px column + row gaps, real spacing labels,
            # size box, shared O cross ruler, typed left task; 小岚 header revealed.
            _advance(page, 350, settle_ms=130)
            s1900 = _build_snapshot(page)
            n1r, n2r, n3r = (s1900["wins"][k]["rect"] for k in ("N-01", "N-02", "N-03"))
            assert abs(n1r["width"] - 360) <= 1 and abs(n2r["width"] - 360) <= 1
            assert abs((n2r["left"] - n1r["right"]) - 16) <= 1
            assert abs((n3r["top"] - n1r["bottom"]) - 16) <= 1
            assert s1900["hints"].count("间距 16") == 2 and "360 × 260" in s1900["hints"]
            assert s1900["dimBox"] is not None and s1900["rulerH"] is not None
            assert s1900["spacingX"] is not None and s1900["spacingY"] is not None
            assert s1900["wins"]["N-01"]["task"] == "新建笔记"
            assert s1900["wins"]["N-03"]["headReady"] is True
            assert s1900["ptrs"]["c1"]["tool"] == "ibeam"
            assert s1900["ptrs"]["c3"]["tool"] == "ibeam" or s1900["ptrs"]["c3"]["tool"] == "arrow"

            # 2.55 s: all three task names complete; size box removed; final 1 px edges;
            # still build-only (no sample frame or sample pointer on stage).
            _advance(page, 650, settle_ms=140)
            s2550 = _build_snapshot(page)
            assert s2550["wins"]["N-01"]["task"] == "新建笔记"
            assert s2550["wins"]["N-02"]["task"] == "连续编辑"
            assert s2550["wins"]["N-03"]["task"] == "保存后重开"
            assert all(w["edge"] == "final" for w in s2550["wins"].values())
            assert s2550["dimBox"] is None and s2550["spacingX"] is None and s2550["rulerH"] is None
            assert s2550["ink"] in ("100%", "100.00%", "100.0%"), s2550["ink"]
            assert all(src is None for src in s2550["sampleImgs"]) and s2550["samplePointers"] == 0

            # 3.10 s: second gathering / exit flight back to each window-head marker.
            _advance(page, 550, settle_ms=20)
            s3100 = _build_snapshot(page)
            assert s3100["state"] == "running"
            flying = [p for p in s3100["ptrs"].values() if not p["hidden"] and p["opacity"] > 0.02]
            assert len(flying) >= 2, s3100["ptrs"]
            assert s3100["selection"] is None and s3100["dimBox"] is None
            assert s3100["spacingX"] is None and s3100["rulerH"] is None and s3100["originRing"] is None
            assert all(w["edge"] == "final" for w in s3100["wins"].values())

            # 3.20–3.32 s: last 120 ms only windows + title ink remain.
            _advance(page, 100, settle_ms=20)
            s3200 = _build_snapshot(page)
            assert s3200["state"] == "running"
            assert all(p["hidden"] or p["opacity"] <= 0.001 for p in s3200["ptrs"].values()), s3200["ptrs"]
            assert s3200["wins"]["N-01"]["task"] == "新建笔记"

            # 3.40 s: handoff to the fixed sample; real initial frames loaded, no demo
            # cursor and no sample cursor until a recorded event exists.
            _advance(page, 200, settle_ms=20)
            _wait_sample_ready(page, polling=50)
            page.wait_for_timeout(250)
            s3400 = _build_snapshot(page)
            assert s3400["state"] == "sample"
            assert s3400["layerHidden"] is True
            assert s3400["modeBadgeVisible"] is False and s3400["sampleTitleHidden"] is False
            assert "样例回放 · 3 人" in s3400["sampleTitle"] and "本地笔记" in s3400["sampleTitle"]
            assert all(w["built"] == "true" for w in s3400["wins"].values())
            assert all(src and src.endswith("/step-0000.png") for src in s3400["sampleImgs"]), s3400["sampleImgs"]
            assert all(p["hidden"] for p in s3400["ptrs"].values())
            assert s3400["samplePointers"] == 0
            _assert_clean(errors)


def test_v3_build_mobile_canvas_constraints_real_chrome(chrome_browser: Any) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=390, height=844, fake_clock=True) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_timeout(140)
            s0 = _build_snapshot(page)
            # Title ink is final at frame 0 on mobile; no desktop title selection.
            assert s0["ink"] in ("100%", "100.00%", "100.0%"), s0["ink"]
            canvas_top = s0["wins"]["N-01"]["rect"]["top"]
            canvas_bottom = s0["wins"]["N-03"]["rect"]["bottom"]
            for target, delta in ((300, 300), (850, 550), (1900, 1050), (3100, 1200)):
                _advance(page, delta, settle_ms=80 if target == 850 else 20)
                snap = _build_snapshot(page)
                for key, p in snap["ptrs"].items():
                    if p["hidden"] or p["opacity"] <= 0.02:
                        continue
                    # Hotspot (arrow tip) stays inside the three-window canvas below y464.
                    assert p["rect"]["left"] >= 12 and p["rect"]["left"] <= 378, (target, key, p["rect"])
                    assert p["rect"]["top"] >= canvas_top - 4, (target, key, p["rect"], canvas_top)
                    assert p["rect"]["top"] <= canvas_bottom + 4, (target, key, p["rect"], canvas_bottom)
                    assert p["rect"]["bottom"] <= canvas_bottom + 24, (target, key, p["rect"], canvas_bottom)
                    if p["tag"]:
                        assert p["tag"]["left"] >= 15 and p["tag"]["right"] <= 375, (target, key, p["tag"])
                        assert p["tag"]["top"] >= canvas_top - 16 and p["tag"]["bottom"] <= canvas_bottom + 16, (target, key, p["tag"])
                if target == 850:
                    # 小禾 selects the left window head inside the canvas; 阿迅/小岚 drag windows.
                    assert snap["selection"] is not None
                    assert snap["selection"]["rect"]["top"] >= canvas_top - 1
                    assert snap["wins"]["N-01"]["task"] == ""
                    assert snap["wins"]["N-02"]["rect"]["width"] < 174 + 12
                if target == 1900:
                    # Mobile gaps are 10 px; spacing lines stay, numeric labels hidden.
                    n1 = snap["wins"]["N-01"]["rect"]
                    n2 = snap["wins"]["N-02"]["rect"]
                    n3 = snap["wins"]["N-03"]["rect"]
                    assert abs((n2["left"] - n1["right"]) - 10) <= 1.5
                    assert abs((n3["top"] - n1["bottom"]) - 10) <= 1.5
                    assert snap["spacingX"] is not None and snap["spacingY"] is not None
                    assert snap["hints"] == [], snap["hints"]
                    assert snap["dimBox"] is not None
            _advance(page, 300, settle_ms=20)
            _wait_sample_ready(page, polling=50)
            page.wait_for_timeout(200)
            snap = _build_snapshot(page)
            assert snap["state"] == "sample" and snap["layerHidden"] is True
            assert all(p["hidden"] for p in snap["ptrs"].values())
            assert page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1")
            _assert_clean(errors)


# ---------------------------------------------------------------------------
# 4. Input yield, keyboard skip, reduced motion, explicit replay
# ---------------------------------------------------------------------------


def test_v3_input_yield_keyboard_skip_and_reduced_motion_real_chrome(chrome_browser: Any) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        # Focus on the URL input collapses decoration synchronously (<80 ms), keeps focus/value/scroll.
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "running"
            result = page.evaluate(
                """() => {
                  const input = document.querySelector('#url-input');
                  const before = window.scrollY;
                  input.focus();
                  return {
                    hidden: document.querySelector('#tj-demo-layer').hidden,
                    state: document.querySelector('#hero-demo').dataset.demoState,
                    active: document.activeElement === input,
                    scrollSame: window.scrollY === before,
                  };
                }"""
            )
            assert result == {"hidden": True, "state": "sample", "active": True, "scrollSame": True}, result
            page.locator("#url-input").type("http://127.0.0.1:8765/")
            assert page.locator("#url-input").input_value() == "http://127.0.0.1:8765/"
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "sample"
            _assert_clean(errors)

        # Changing the user count or opening the scope panel yields immediately.
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.locator("#user-count").select_option("4")
            page.wait_for_function("() => document.querySelector('#hero-demo').dataset.demoState === 'sample'")
            assert page.locator("#tj-demo-layer").is_hidden()
            assert _normalize(page.locator("#plan-count-line").inner_text()) == "计划让 4 名 AI 用户试用"
            _assert_clean(errors)

        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.locator("#options-panel summary").click()
            page.wait_for_function("() => document.querySelector('#hero-demo').dataset.demoState === 'sample'")
            assert page.locator("#tj-demo-layer").is_hidden()
            _assert_clean(errors)

        # Opening model settings yields too and never loses input.
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_function("() => Boolean(window.TapJuryModelSettings)")
            page.locator("#url-input").fill("http://127.0.0.1:8765/")
            page.locator("#tj-model-settings-open").click()
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "sample"
            assert page.locator("#tj-demo-layer").is_hidden()
            assert page.evaluate("() => window.__modelStub.opens.length") == 1
            assert page.locator("#url-input").input_value() == "http://127.0.0.1:8765/"
            _assert_clean(errors)

        # Keyboard: Esc skips; focus + Enter on the skip button skips; tapping windows skips.
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.keyboard.press("Escape")
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "sample"
            assert page.locator("#tj-demo-layer").is_hidden()
            _assert_clean(errors)

        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.locator("#demo-skip").focus()
            page.keyboard.press("Enter")
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "sample"
            _assert_clean(errors)

        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            box = page.locator(".sample-window[data-case-id='N-03']").bounding_box()
            page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "sample"
            _assert_clean(errors)

        # Reduced motion: straight to final composition + paused real sample; manual play allowed.
        with open_page(chrome_browser, width=1440, height=900, reduced_motion="reduce") as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_function("() => document.querySelector('#hero-demo').dataset.demoState === 'sample'")
            assert page.locator("#tj-demo-layer").is_hidden()
            assert page.locator("#demo-mode-badge").is_hidden()
            _wait_sample_ready(page)
            assert _normalize(page.locator("#sample-toggle").inner_text()) == "继续"
            assert page.locator("#sample-scrub").is_visible()
            for sel in ("#evidence-north", "#fix-first", "#skill"):
                assert page.locator(sel).get_attribute("data-state") == "done"
            assert page.locator("#evidence-north .diff-annotation").first.is_visible()
            src0 = page.locator(".sample-window[data-case-id='N-03'] [data-sample-img]").get_attribute("src")
            page.wait_for_timeout(350)
            assert page.locator(".sample-window[data-case-id='N-03'] [data-sample-img]").get_attribute("src") == src0
            # Explicit play remains available under reduced motion.
            page.locator("#sample-toggle").click()
            page.wait_for_function("() => Number(document.querySelector('#hero-demo').dataset.sampleTime || 0) > 120", timeout=4000)
            assert _normalize(page.locator("#sample-toggle").inner_text()) == "暂停"
            _assert_clean(errors)

        # Replay only from the explicit 重播搭建 button; top/scroll never restarts it.
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.locator("#demo-skip").click()
            _wait_sample_ready(page)
            page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(200)
            page.evaluate("() => window.scrollTo(0, 0)")
            page.wait_for_timeout(300)
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "sample"
            assert page.locator("#tj-demo-layer").is_hidden()
            page.evaluate("() => { const d = document.querySelector('#demo-more'); d.open = true; }")
            page.locator("#demo-replay").click()
            assert page.locator("#hero-demo").get_attribute("data-demo-state") == "running"
            assert page.locator("#tj-demo-layer").is_visible()
            assert page.evaluate("() => window.scrollY") == 0
            _assert_clean(errors)


# ---------------------------------------------------------------------------
# 5. Scroll relays (§3.3): save/reopen, issue, Skill, footer
# ---------------------------------------------------------------------------


def test_v3_scroll_relays_evidence_issue_skill_and_footer_real_chrome(chrome_browser: Any) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.locator("#demo-skip").click()
            _wait_sample_ready(page)

            _scroll_to_section(page, "#evidence-north")
            page.wait_for_function("() => document.querySelector('#evidence-north').dataset.state === 'done'", timeout=7000)
            page.wait_for_timeout(150)
            ev = page.evaluate(
                """() => {
                  const s = document.querySelector('#evidence-north');
                  const rect = (el) => { const r = el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; };
                  return {
                    plays: s.dataset.playCount,
                    signs: [...s.querySelectorAll('[data-evidence-sign]')].map((e) => ({ text: e.textContent, transform: e.style.transform, opacity: e.style.opacity, rect: rect(e) })),
                    close: { text: document.querySelector('[data-close-mark]').textContent, line: document.querySelector('[data-close-mark] .close-line').style.transform },
                    figs: [...s.querySelectorAll('.evidence-figure')].map((f) => ({ annot: f.classList.contains('is-annotated'), rect: rect(f) })),
                    crops: [...s.querySelectorAll('.evidence-crop')].map(rect),
                    tags: [...s.querySelectorAll('.diff-tag')].map((e) => e.textContent),
                    captions: [...s.querySelectorAll('figcaption > strong')].map((e) => e.textContent),
                    timeline: document.querySelector('.evidence-timeline').innerText.replace(/\\s+/g, ' '),
                    pointers: [...s.querySelectorAll('.demo-pointer')].filter((p) => !p.hidden).length,
                    layerHidden: document.querySelector('#evidence-north [data-scroll-layer]').hidden,
                    origHrefs: [...s.querySelectorAll('a[data-evidence-original]')].map((a) => a.getAttribute('href')),
                    toggle: document.querySelector('#evidence-annotations-toggle').textContent,
                  };
                }"""
            )
            assert ev["plays"] == "1"
            assert ev["signs"][0]["text"].startswith("E09") and "第 7 步" in ev["signs"][0]["text"]
            assert ev["signs"][1]["text"].startswith("E10") and "第 9 步" in ev["signs"][1]["text"]
            assert all(s["transform"] == "" and s["opacity"] == "" for s in ev["signs"])
            assert "第 8 步" in ev["close"]["text"] and "关闭" in ev["close"]["text"]
            assert ev["close"]["line"] in ("", "scaleY(1)", "scaleX(1)")
            assert ev["tags"] == ["北门", "东门"]
            assert ev["captions"] == ["保存后 · E09 · 第 7 步 · +15 秒", "重开后 · E10 · 第 9 步 · +17 秒"]
            assert "+15s" in ev["timeline"] and "第 7 步" in ev["timeline"] and "+16s" in ev["timeline"]
            assert "+17s" in ev["timeline"] and "第 9 步" in ev["timeline"]
            assert all(f["annot"] for f in ev["figs"]) and ev["pointers"] == 0 and ev["layerHidden"] is True
            assert ev["origHrefs"] == [
                "/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0007.png",
                "/runs/r-20261222T123852Z-b13f/evidence/N-03/step-0009.png",
            ]
            # Equal-width pair with 24 px gap.
            assert abs(ev["crops"][0][2] - ev["crops"][1][2]) <= 1
            # 24 px figure gap plus the two 1 px window borders around the crops.
            assert abs((ev["crops"][1][0] - (ev["crops"][0][0] + ev["crops"][0][2])) - 26) <= 1
            # Annotations toggle still hides/shows overlays only.
            page.locator("#evidence-annotations-toggle").click()
            assert page.locator("#evidence-compare").evaluate("el => el.classList.contains('annotations-hidden')")
            page.locator("#evidence-annotations-toggle").click()

            _scroll_to_section(page, "#fix-first")
            page.wait_for_function("() => document.querySelector('#fix-first').dataset.state === 'done'", timeout=7000)
            page.wait_for_timeout(100)
            fix = page.evaluate(
                """() => {
                  const s = document.querySelector('#fix-first');
                  return {
                    plays: s.dataset.playCount,
                    bg: getComputedStyle(s).backgroundColor,
                    detailVisible: !document.querySelector('#issue-detail').hidden,
                    toggle: document.querySelector('#issue-toggle').textContent,
                    expanded: document.querySelector('#issue-toggle').getAttribute('aria-expanded'),
                    checked: document.querySelector('#example-handle-checkbox').checked,
                    disabled: document.querySelector('#example-handle-checkbox').disabled,
                    marked: document.querySelector('[data-retest-cue]').classList.contains('is-marked'),
                    tags: [...s.querySelectorAll('.fix-tag')].map((e) => e.textContent),
                    steps: [...s.querySelectorAll('.repro-steps li')].map((e) => e.style.opacity + '|' + e.style.transform),
                    flow: document.querySelector('.repro-flow').innerText.replace(/\\s+/g, ' '),
                    pointers: [...s.querySelectorAll('.demo-pointer')].filter((p) => !p.hidden).length,
                    rowHighlight: document.querySelector('#p0-row').classList.contains('is-highlighted'),
                  };
                }"""
            )
            assert fix["plays"] == "1"
            assert fix["bg"] == "rgb(237, 243, 255)"  # recess #EDF3FF
            assert fix["detailVisible"] is True and fix["toggle"] == "收起" and fix["expanded"] == "true"
            assert fix["checked"] is False and fix["disabled"] is True
            assert fix["marked"] is True and fix["tags"] == ["E09", "E10"]
            assert all(s == "|" for s in fix["steps"]), fix["steps"]
            assert "保存" in fix["flow"] and "关闭" in fix["flow"] and "重开" in fix["flow"]
            assert fix["pointers"] == 0 and fix["rowHighlight"] is False

            _scroll_to_section(page, "#skill")
            page.wait_for_function("() => document.querySelector('#skill').dataset.state === 'done'", timeout=7000)
            page.wait_for_timeout(100)
            skill = page.evaluate(
                """() => {
                  const s = document.querySelector('#skill');
                  const h2 = s.querySelector('h2');
                  return {
                    plays: s.dataset.playCount,
                    bg: getComputedStyle(s).backgroundColor,
                    titleColor: getComputedStyle(h2).color,
                    message: document.querySelector('#schematic-message-text').textContent,
                    hostOpen: document.querySelector('#host-notes').open,
                    rows: [...s.querySelectorAll('#agent-live-step h3, #agent-report-step h3, #agent-retest-step h3')].map((e) => e.textContent),
                    links: ['#sample-live-link', '#sample-report-link', '#sample-retest-link'].map((sel) => document.querySelector(sel).getAttribute('href')),
                    pointers: [...s.querySelectorAll('.demo-pointer')].filter((p) => !p.hidden).length,
                    layerHidden: document.querySelector('#skill [data-scroll-layer]').hidden,
                  };
                }"""
            )
            assert skill["plays"] == "1"
            assert skill["bg"] == "rgb(16, 26, 50)" and skill["titleColor"] == "rgb(247, 250, 255)"
            assert skill["message"] == "试用笔记的保存与重开"
            assert skill["hostOpen"] is False
            assert skill["rows"] == ["观看", "问题", "复测"]
            assert skill["links"] == [
                "/live/r-20261222T123852Z-b13f?replay=1",
                "/report/r-20261222T123852Z-b13f",
                "/report/r-20261222T123852Z-b13f#issues-section",
            ]
            assert skill["pointers"] == 0 and skill["layerHidden"] is True

            # Footer returns to the input and preserves typed text.
            page.locator("#url-input").fill("http://127.0.0.1:8765/keep-me")
            page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(120)
            assert "公开样例为固定只读记录" in _normalize(page.locator("footer").inner_text())
            assert "本地运行" not in _normalize(page.locator("footer").inner_text())
            page.locator("footer a.footer-cta").click()
            page.wait_for_timeout(120)
            assert page.locator("#url-input").input_value() == "http://127.0.0.1:8765/keep-me"
            assert page.evaluate("() => document.activeElement && document.activeElement.id") == "url-input"
            pos = page.evaluate(
                "() => ({ inputTop: document.querySelector('#url-input').getBoundingClientRect().top,"
                " headerBottom: document.querySelector('.site-header').getBoundingClientRect().bottom,"
                " scrollY: window.scrollY })"
            )
            assert pos["inputTop"] >= pos["headerBottom"] + 4, pos
            assert pos["scrollY"] < 512, pos

            # No replay on returning; scroll positions/hosts never auto-toggle.
            _scroll_to_section(page, "#evidence-north")
            page.wait_for_timeout(200)
            assert page.locator("#evidence-north").get_attribute("data-play-count") == "1"
            assert page.locator("#fix-first").get_attribute("data-play-count") == "1"
            assert page.locator("#skill").get_attribute("data-play-count") == "1"
            _assert_clean(errors)


def test_v3_mobile_evidence_order_close_mark_and_annotation_gating_real_chrome(chrome_browser: Any) -> None:
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=390, height=844) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.locator("#demo-skip").click()
            _wait_sample_ready(page)
            _scroll_to_section(page, "#evidence-north")
            page.wait_for_function("() => document.querySelector('#evidence-north').dataset.state !== 'idle'", timeout=6000)
            page.wait_for_timeout(200)
            state_now = page.evaluate(
                """() => {
                  const figs = [...document.querySelectorAll('#evidence-compare .evidence-figure')];
                  const rect = (el) => { const r = el.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
                  return {
                    first: { annot: figs[0].classList.contains('is-annotated'), rect: rect(figs[0]) },
                    second: { annot: figs[1].classList.contains('is-annotated'), rect: rect(figs[1]) },
                    proof: rect(figs[0].querySelector('.save-proof')),
                    proofVisible: figs[0].querySelector('.save-proof').offsetHeight > 0,
                    close: rect(document.querySelector('[data-close-mark]')),
                    closeText: document.querySelector('[data-close-mark]').innerText,
                    scrollW: document.documentElement.scrollWidth,
                    innerW: window.innerWidth,
                  };
                }"""
            )
            assert state_now["scrollW"] <= state_now["innerW"] + 1
            assert state_now["proofVisible"] is True
            # Save evidence completes before the reopen figure; the close tick sits between them.
            assert state_now["proof"][3] <= state_now["second"]["rect"][1] + 1
            assert state_now["first"]["rect"][3] <= state_now["close"][1] + 1
            assert state_now["close"][3] <= state_now["second"]["rect"][1] + 1
            assert "关闭" in state_now["closeText"] and "第 8 步" in state_now["closeText"]
            assert state_now["first"]["annot"] is True
            # The second figure is below the viewport and only draws its annotation when it enters view.
            assert state_now["second"]["rect"][1] > 844 - 60
            assert state_now["second"]["annot"] is False
            page.locator("#evidence-compare .evidence-figure").nth(1).scroll_into_view_if_needed()
            page.wait_for_function(
                "() => document.querySelectorAll('#evidence-compare .evidence-figure')[1].classList.contains('is-annotated')",
                timeout=4000,
            )
            page.wait_for_timeout(150)
            assert page.locator("#evidence-compare .evidence-figure").nth(1).locator(".diff-annotation").is_visible()
            _assert_clean(errors)


# ---------------------------------------------------------------------------
# 6. Model settings / plan preview material
# ---------------------------------------------------------------------------


def test_v3_model_settings_panel_and_plan_preview_material_real_chrome(chrome_browser: Any) -> None:
    from web_fixtures import WEB_DIR

    state = _site_state(real_model_files=True)
    state.model_settings_js = (WEB_DIR / "site" / "model-settings.js").read_text(encoding="utf-8")
    state.model_settings_css = (WEB_DIR / "site" / "model-settings.css").read_text(encoding="utf-8")
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_function("() => Boolean(window.TapJuryModelSettings)")
            page.locator("#tj-model-settings-open").click()
            page.wait_for_selector("#tj-model-settings-root .tj-ms-panel")
            panel = page.evaluate(
                """() => {
                  const root = document.querySelector('#tj-model-settings-root');
                  const panelEl = root.querySelector('.tj-ms-panel');
                  const title = root.querySelector('.tj-ms-title');
                  const close = root.querySelector('#tj-model-settings-close');
                  const primary = root.querySelector('#tj-model-settings-primary') || root.querySelector('.tj-ms-btn-primary');
                  const cs = getComputedStyle(panelEl);
                  const csTitle = getComputedStyle(title);
                  const csClose = close ? getComputedStyle(close) : null;
                  const csPrimary = primary ? getComputedStyle(primary) : null;
                  return {
                    bg: cs.backgroundColor,
                    borderLeft: cs.borderLeftColor,
                    titleColor: csTitle.color,
                    closeRadius: csClose ? csClose.borderRadius : '',
                    primaryBg: csPrimary ? csPrimary.backgroundColor : '',
                    primaryRadius: csPrimary ? csPrimary.borderRadius : '',
                    hasClear: root.innerText.includes('清除'),
                    hasBack: root.innerText.includes('返回'),
                    selection: window.getSelection().toString(),
                  };
                }"""
            )
            assert panel["bg"] == "rgb(255, 255, 255)"
            assert panel["borderLeft"] in ("rgb(218, 226, 240)", "rgba(218, 226, 240, 1)")
            assert panel["titleColor"] == "rgb(18, 28, 56)"
            assert panel["closeRadius"] in ("9px", "11px"), panel["closeRadius"]
            if panel["primaryBg"]:
                assert panel["primaryBg"] == "rgb(32, 69, 245)", panel["primaryBg"]
                assert panel["primaryRadius"] == "11px", panel["primaryRadius"]
            page.locator("#tj-model-settings-close").click()
            page.wait_for_function(
                "() => { const r = document.querySelector('#tj-model-settings-root');"
                " const p = r && r.querySelector('.tj-ms-panel');"
                " return !p || r.hidden || p.offsetParent === null; }"
            )
            assert page.locator("#url-input").is_visible()
            _assert_clean(errors)

        # Plan preview uses the same surface / radius / cobalt action tokens.
        state2 = _site_state()
        with StubServer(state2) as srv:
            with open_page(chrome_browser, width=1280, height=800) as (page, errors):
                page.goto(srv.url("/"), wait_until="domcontentloaded")
                page.wait_for_function("() => Boolean(window.TapJuryModelSettings)")
                page.locator("#url-input").fill("http://127.0.0.1:8765/")
                page.locator("#start-button").click()
                page.wait_for_selector("#plan-preview:not([hidden])")
                preview = page.evaluate(
                    """() => {
                      const p = document.querySelector('#plan-preview');
                      const cs = getComputedStyle(p);
                      const btn = document.querySelector('#confirm-run-button');
                      const bs = getComputedStyle(btn);
                      const header = document.querySelector('.site-header').getBoundingClientRect();
                      const title = document.querySelector('#plan-title').getBoundingClientRect();
                      return {
                        bg: cs.backgroundColor, radius: cs.borderRadius,
                        btnBg: bs.backgroundColor, btnRadius: bs.borderRadius, btnColor: bs.color,
                        titleBelowHeader: title.top >= header.bottom,
                      };
                    }"""
                )
                assert preview["bg"] == "rgb(255, 255, 255)"
                assert preview["radius"] == "16px"
                assert preview["btnBg"] == "rgb(32, 69, 245)"
                assert preview["btnRadius"] == "11px" and preview["btnColor"] == "rgb(255, 255, 255)"
                assert preview["titleBelowHeader"] is True
                _assert_clean(errors)


# ---------------------------------------------------------------------------
# 7. T-085 regression fixes (B-02 / B-03 / N-04 / N-07 / N-08 / N-14)
# ---------------------------------------------------------------------------


def _mobile_window_state(page: Page) -> dict[str, Any]:
    return page.evaluate(
        """() => {
          const wins = {};
          document.querySelectorAll('.sample-window').forEach((w) => {
            const r = w.getBoundingClientRect();
            const img = w.querySelector('[data-sample-img]');
            const expand = w.querySelector('.window-expand');
            wins[w.dataset.caseId] = {
              active: w.dataset.mobileActive,
              l: Math.round(r.left * 10) / 10,
              t: Math.round(r.top * 10) / 10,
              w: Math.round(r.width * 10) / 10,
              h: Math.round(r.height * 10) / 10,
              step: w.dataset.step || '',
              src: (img && img.getAttribute('src')) || '',
              expand: Boolean(expand && expand.getClientRects().length && getComputedStyle(expand).display !== 'none'),
              name: (w.querySelector('.window-name') || {}).textContent || '',
              slot: w.dataset.slot,
              user: w.dataset.user,
              task: (w.querySelector('.window-task') || {}).textContent || '',
            };
          });
          const active = document.querySelector('.sample-window[data-mobile-active="true"]');
          const ae = document.activeElement;
          const aeWin = ae && ae.closest ? ae.closest('.sample-window') : null;
          return {
            wins,
            active: active ? active.dataset.caseId : '',
            focusCase: aeWin ? aeWin.dataset.caseId : '',
            focusIsWindow: Boolean(ae && ae.classList && ae.classList.contains('sample-window')),
            time: document.querySelector('#hero-demo').dataset.sampleTime || '',
            scrub: document.querySelector('#sample-scrub').value,
            thumbsHidden: document.querySelector('#mobile-thumbs').hidden,
          };
        }"""
    )


def test_v3_mobile_window_reexpand_all_three_real_chrome(chrome_browser: Any) -> None:
    """B-02: at 390 px every small window (including N-03) can be expanded again."""
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=390, height=844, reduced_motion="reduce", has_touch=True) as (
            page,
            errors,
        ):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            _wait_sample_ready(page)
            page.locator("#sample-scrub").evaluate(
                "(el) => { el.value = '650'; el.dispatchEvent(new Event('input', {bubbles: true})); }"
            )
            page.wait_for_function(
                "() => { const w = document.querySelector('.sample-window[data-case-id=\"N-03\"]');"
                " return w && w.dataset.step === '6'; }",
                timeout=4000,
            )
            page.wait_for_timeout(120)
            base = _mobile_window_state(page)
            assert base["active"] == "N-03" and base["thumbsHidden"] is True
            assert base["wins"]["N-03"]["expand"] is False
            assert base["wins"]["N-01"]["expand"] is True and base["wins"]["N-02"]["expand"] is True
            assert abs(base["wins"]["N-03"]["w"] - 358) <= 1 and abs(base["wins"]["N-03"]["h"] - 188) <= 1
            assert abs(base["wins"]["N-03"]["t"] - 594) <= 1
            for cid in ("N-01", "N-02"):
                assert abs(base["wins"][cid]["w"] - 174) <= 1 and abs(base["wins"][cid]["h"] - 120) <= 1
            assert base["wins"]["N-03"]["src"].endswith("/N-03/step-0006.png")
            assert base["scrub"] == "650"

            def wait_active(cid: str) -> dict[str, Any]:
                page.wait_for_function(
                    """(cid) => {
                      const active = document.querySelector('.sample-window[data-mobile-active="true"]');
                      const win = document.querySelector('.sample-window[data-case-id="' + cid + '"]');
                      return Boolean(active && win && active === win && document.activeElement === win);
                    }""",
                    arg=cid,
                    timeout=4000,
                )
                page.wait_for_timeout(130)
                return _mobile_window_state(page)

            def assert_expanded(snap: dict[str, Any], cid: str) -> None:
                assert snap["active"] == cid and snap["focusCase"] == cid and snap["focusIsWindow"] is True
                assert snap["time"] == base["time"] and snap["scrub"] == base["scrub"]
                assert snap["thumbsHidden"] is True
                assert list(snap["wins"].keys()) == ["N-01", "N-02", "N-03"]
                for key in ("N-01", "N-02", "N-03"):
                    assert snap["wins"][key]["name"] == base["wins"][key]["name"]
                    assert snap["wins"][key]["slot"] == base["wins"][key]["slot"]
                    assert snap["wins"][key]["user"] == base["wins"][key]["user"]
                    assert snap["wins"][key]["step"] == base["wins"][key]["step"]
                    assert snap["wins"][key]["src"] == base["wins"][key]["src"]
                    assert snap["wins"][key]["task"] == base["wins"][key]["task"]
                for other in ("N-01", "N-02", "N-03"):
                    win = snap["wins"][other]
                    if other == cid:
                        assert win["active"] == "true" and win["expand"] is False
                        assert abs(win["l"] - 16) <= 1 and abs(win["t"] - 594) <= 1
                        assert abs(win["w"] - 358) <= 1 and abs(win["h"] - 188) <= 1
                    else:
                        assert win["active"] == "false" and win["expand"] is True
                        assert abs(win["t"] - 464) <= 1
                        assert abs(win["w"] - 174) <= 1 and abs(win["h"] - 120) <= 1

            # Button path: initial N-03 active -> expand N-01 -> expand N-03 again.
            page.locator('[data-expand="N-01"]').click()
            assert_expanded(wait_active("N-01"), "N-01")
            page.wait_for_timeout(300)
            settled = _mobile_window_state(page)
            assert settled["active"] == "N-01" and settled["focusCase"] == "N-01"
            page.locator('[data-expand="N-03"]').click()
            assert_expanded(wait_active("N-03"), "N-03")
            page.wait_for_timeout(300)
            settled = _mobile_window_state(page)
            assert settled["active"] == "N-03" and settled["focusCase"] == "N-03"

            # Window head click re-expands N-03 and restores N-01/N-02 as small windows.
            page.locator('[data-expand="N-01"]').click()
            wait_active("N-01")
            page.locator('.sample-window[data-case-id="N-03"] .window-head').click()
            assert_expanded(wait_active("N-03"), "N-03")

            # Window body center click (expand overlay over the frame).
            page.locator('[data-expand="N-01"]').click()
            wait_active("N-01")
            box = page.locator('.sample-window[data-case-id="N-03"]').bounding_box()
            assert box is not None
            page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            assert_expanded(wait_active("N-03"), "N-03")

            # Keyboard paths: Enter and Space on the visible N-03 expand button.
            page.locator('[data-expand="N-01"]').click()
            wait_active("N-01")
            page.locator('[data-expand="N-03"]').focus()
            page.keyboard.press("Enter")
            assert_expanded(wait_active("N-03"), "N-03")

            page.locator('[data-expand="N-01"]').click()
            wait_active("N-01")
            page.locator('[data-expand="N-03"]').focus()
            page.keyboard.press("Space")
            assert_expanded(wait_active("N-03"), "N-03")

            # Touch path: tap N-01 expand, then tap N-03 expand.
            tap_box = page.locator('[data-expand="N-01"]').bounding_box()
            assert tap_box is not None
            page.touchscreen.tap(tap_box["x"] + tap_box["width"] / 2, tap_box["y"] + tap_box["height"] / 2)
            assert_expanded(wait_active("N-01"), "N-01")
            tap_box = page.locator('[data-expand="N-03"]').bounding_box()
            assert tap_box is not None
            page.touchscreen.tap(tap_box["x"] + tap_box["width"] / 2, tap_box["y"] + tap_box["height"] / 2)
            assert_expanded(wait_active("N-03"), "N-03")
            _assert_clean(errors)


def _build_extra(page: Page) -> dict[str, Any]:
    return page.evaluate(
        """() => {
          const hero = document.querySelector('#hero-demo');
          const winsEl = document.querySelector('#sample-windows');
          const n1 = document.querySelector('.sample-window[data-case-id="N-01"]');
          const task = n1 ? n1.querySelector('.window-task') : null;
          return {
            building: hero.classList.contains('demo-building'),
            gridH: winsEl ? winsEl.style.height : '',
            taskTransform: task ? task.style.transform : '',
            inlineGeometry: [...document.querySelectorAll('.sample-window')].map((w) => [
              w.style.left, w.style.top, w.style.width, w.style.height,
            ]),
            demoPointerCount: document.querySelectorAll('#tj-demo-layer .demo-pointer').length,
            sampleWindowCount: document.querySelectorAll('.sample-window').length,
          };
        }"""
    )


def _assert_window_anchors(
    snap: dict[str, Any], expected: dict[str, tuple[float, float, float, float]], vw: float, vh: float
) -> None:
    for cid, (left, top, width, height) in expected.items():
        rect = snap["wins"][cid]["rect"]
        assert abs(rect["left"] - left) <= 1.5 and abs(rect["top"] - top) <= 1.5, (cid, rect, expected[cid])
        assert abs(rect["width"] - width) <= 1.5 and abs(rect["height"] - height) <= 1.5, (
            cid,
            rect,
            expected[cid],
        )
        assert rect["left"] >= -0.5 and rect["right"] <= vw + 0.5, (cid, rect, vw)
        assert rect["top"] >= -0.5 and rect["bottom"] <= vh + 0.5, (cid, rect, vh)


@pytest.mark.parametrize(
    "width,height,expected,grid_h,head_h,mobile",
    [
        (
            1280,
            800,
            {
                "N-01": (552, 140, 328, 240),
                "N-02": (896, 140, 328, 240),
                "N-03": (552, 396, 672, 288),
            },
            544,
            18,
            False,
        ),
        (
            390,
            844,
            {
                "N-01": (16, 464, 174, 120),
                "N-02": (200, 464, 174, 120),
                "N-03": (16, 594, 358, 188),
            },
            318,
            14,
            True,
        ),
        (
            1440,
            800,
            {
                "N-01": (632, 164, 360, 260),
                "N-02": (1008, 164, 360, 260),
                "N-03": (632, 440, 736, 324),
            },
            600,
            18,
            False,
        ),
    ],
)
def test_v3_build_resize_midbuild_relayouts_anchors_and_handoff_real_chrome(
    chrome_browser: Any,
    width: int,
    height: int,
    expected: dict[str, tuple[float, float, float, float]],
    grid_h: int,
    head_h: int,
    mobile: bool,
) -> None:
    """B-03: resizing mid-build relayouts from the grid, keeps progress and hands off cleanly."""
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900, fake_clock=True) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_timeout(160)
            _advance(page, 1900, settle_ms=30)
            before = _build_snapshot(page)
            assert before["state"] == "running" and before["demoTime"] == 1900
            assert before["wins"]["N-01"]["task"] == "新建笔记"
            assert before["wins"]["N-02"]["task"] == "连续编辑"
            assert all(w["started"] == "true" and w["built"] == "false" for w in before["wins"].values())
            before_extra = _build_extra(page)
            assert before_extra["building"] is True
            assert float(before_extra["gridH"].replace("px", "")) == 600

            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_function(
                "([w, h]) => window.innerWidth === w && window.innerHeight === h", arg=[width, height]
            )
            page.wait_for_function(
                "() => document.querySelector('#hero-demo').classList.contains('demo-building')"
                " && document.querySelector('#sample-windows').style.height !== ''",
                timeout=3000,
            )
            page.wait_for_timeout(100)
            resized = _build_snapshot(page)
            extra = _build_extra(page)
            assert resized["state"] == "running" and resized["demoTime"] == 1900
            assert resized["layerHidden"] is False
            assert all(src is None for src in resized["sampleImgs"]) and resized["samplePointers"] == 0
            assert extra["building"] is True
            assert abs(float(extra["gridH"].replace("px", "")) - grid_h) <= 0.5
            _assert_window_anchors(resized, expected, width, height)
            assert all(
                w["started"] == "true" and w["built"] == "false" and w["edge"] == "draft"
                for w in resized["wins"].values()
            )
            assert resized["wins"]["N-01"]["task"] == "新建笔记"
            assert resized["wins"]["N-02"]["task"] == "连续编辑"
            assert extra["taskTransform"] == "translateY(6px)"
            assert extra["demoPointerCount"] == 3 and extra["sampleWindowCount"] == 3

            # Pointer/tool geometry follows the resized anchors (c1 i-beam sits on
            # N-01's header text baseline; all pointers keep the tiered size).
            n1 = resized["wins"]["N-01"]["rect"]
            c1 = resized["ptrs"]["c1"]
            assert c1["hidden"] is False and c1["opacity"] > 0.9 and c1["tool"] == "ibeam"
            assert abs(c1["rect"]["top"] - (n1["top"] + head_h)) <= 1.0, (c1, n1)
            assert n1["left"] <= c1["rect"]["left"] <= n1["right"], (c1, n1)
            assert resized["ptrs"]["c3"]["tool"] == "ibeam" and resized["ptrs"]["c2"]["tool"] == "arrow"
            pointer_w, pointer_h = (18, 20.8) if mobile else (26, 30)
            for key in ("c1", "c2", "c3"):
                assert resized["ptrs"][key]["hidden"] is False
                assert abs(resized["ptrs"][key]["rect"]["width"] - pointer_w) <= 0.1
                assert abs(resized["ptrs"][key]["rect"]["height"] - pointer_h) <= 0.1

            # Progress continues from 1900 ms (no reset/restart), then hands off at 3320 ms.
            _advance(page, 200, settle_ms=30)
            s2100 = _build_snapshot(page)
            assert s2100["state"] == "running" and s2100["demoTime"] == 2100
            _assert_window_anchors(s2100, expected, width, height)
            assert _build_extra(page)["demoPointerCount"] == 3
            _advance(page, 1220, settle_ms=20)
            _wait_sample_ready(page, polling=50)
            page.wait_for_timeout(250)
            final = _build_snapshot(page)
            final_extra = _build_extra(page)
            assert final["state"] == "sample" and final["layerHidden"] is True
            assert final["demoTime"] == 3320
            assert final_extra["building"] is False and final_extra["gridH"] == ""
            assert final_extra["demoPointerCount"] == 3 and final_extra["sampleWindowCount"] == 3
            assert final["modeBadgeVisible"] is False and final["sampleTitleHidden"] is False
            assert all(w["built"] == "true" and w["edge"] == "final" for w in final["wins"].values())
            assert final["wins"]["N-01"]["task"] == "新建笔记"
            assert final["wins"]["N-02"]["task"] == "连续编辑"
            assert final["wins"]["N-03"]["task"] == "保存后重开"
            _assert_window_anchors(final, expected, width, height)
            assert all(src and src.endswith("/step-0000.png") for src in final["sampleImgs"]), final["sampleImgs"]
            assert all(p["hidden"] for p in final["ptrs"].values())
            assert final["samplePointers"] == 0
            _assert_clean(errors)


def test_v3_build_resize_during_drag_keeps_pointer_edge_alignment_real_chrome(chrome_browser: Any) -> None:
    """B-03: resizing while two windows are being dragged keeps pointer/edge contact."""
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900, fake_clock=True) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_timeout(160)
            _advance(page, 1350, settle_ms=30)
            before = _build_snapshot(page)
            assert before["state"] == "running" and before["wins"]["N-01"]["dragging"]
            assert before["wins"]["N-03"]["dragging"]
            c1, n1 = before["ptrs"]["c1"]["rect"], before["wins"]["N-01"]["rect"]
            c3, n3 = before["ptrs"]["c3"]["rect"], before["wins"]["N-03"]["rect"]
            assert abs(c1["left"] - n1["right"]) <= 2 and abs(c1["top"] - n1["bottom"]) <= 2
            assert abs(c3["left"] - n3["right"]) <= 2 and abs(c3["top"] - n3["bottom"]) <= 2

            page.set_viewport_size({"width": 1280, "height": 800})
            page.wait_for_function("() => window.innerWidth === 1280 && window.innerHeight === 800")
            page.wait_for_function(
                "() => document.querySelector('#hero-demo').classList.contains('demo-building')"
                " && document.querySelector('#sample-windows').style.height !== ''",
                timeout=3000,
            )
            page.wait_for_timeout(100)
            snap = _build_snapshot(page)
            assert snap["state"] == "running" and snap["demoTime"] == 1350
            n1r, n3r = snap["wins"]["N-01"]["rect"], snap["wins"]["N-03"]["rect"]
            assert abs(n1r["left"] - 552) <= 1.5 and abs(n1r["top"] - 140) <= 1.5
            assert abs(n3r["left"] - 552) <= 1.5 and abs(n3r["bottom"] - 684) <= 1.5
            assert snap["wins"]["N-01"]["dragging"] and snap["wins"]["N-03"]["dragging"]
            c1b, c3b = snap["ptrs"]["c1"]["rect"], snap["ptrs"]["c3"]["rect"]
            assert abs(c1b["left"] - n1r["right"]) <= 2 and abs(c1b["top"] - n1r["bottom"]) <= 2, (c1b, n1r)
            assert abs(c3b["left"] - n3r["right"]) <= 2 and abs(c3b["top"] - n3r["bottom"]) <= 2, (c3b, n3r)
            assert snap["ptrs"]["c1"]["tool"] == "arrow" and snap["ptrs"]["c3"]["tool"] == "arrow"
            for rect in (n1r, n3r):
                assert rect["left"] >= -0.5 and rect["right"] <= 1280.5
                assert rect["top"] >= -0.5 and rect["bottom"] <= 800.5

            # The landing alignment guide uses the new right edge D (1224).
            _advance(page, 200, settle_ms=30)
            s1550 = _build_snapshot(page)
            assert s1550["state"] == "running" and s1550["demoTime"] == 1550
            assert s1550["alignV"] is not None and abs(s1550["alignV"]["rect"]["left"] - 1224) <= 1.5
            n1m, n2m, n3m = (s1550["wins"][k]["rect"] for k in ("N-01", "N-02", "N-03"))
            assert abs(n3m["right"] - 1224) <= 1.5 and abs(n3m["bottom"] - 684) <= 1.5
            assert s1550["wins"]["N-03"]["dragging"] is False
            # 阿迅 keeps dragging the shared divider: the cross cursor stays on the
            # boundary between N-01's right edge and N-02's left edge.
            c2 = s1550["ptrs"]["c2"]
            assert c2["hidden"] is False and c2["tool"] == "cross", c2
            assert abs(c2["rect"]["left"] - n1m["right"]) <= 2, (c2, n1m)
            assert abs(n2m["left"] - n1m["right"]) <= 1.5, (n1m, n2m)
            assert abs(c2["rect"]["top"] - (n1m["top"] + n1m["height"] / 2)) <= 2, (c2, n1m)

            # Continue to the handoff on the new viewport; windows settle to grid anchors.
            _advance(page, 1770, settle_ms=20)
            _wait_sample_ready(page, polling=50)
            page.wait_for_timeout(250)
            final = _build_snapshot(page)
            assert final["state"] == "sample" and final["layerHidden"] is True
            assert final["demoTime"] == 3320
            assert all(w["built"] == "true" for w in final["wins"].values())
            _assert_window_anchors(
                final,
                {
                    "N-01": (552, 140, 328, 240),
                    "N-02": (896, 140, 328, 240),
                    "N-03": (552, 396, 672, 288),
                },
                1280,
                800,
            )
            assert all(p["hidden"] for p in final["ptrs"].values())
            assert all(src and src.endswith("/step-0000.png") for src in final["sampleImgs"])
            _assert_clean(errors)


@pytest.mark.parametrize("width,height", [(195, 844), (320, 700), (640, 844), (720, 844)])
def test_v3_narrow_reflow_no_overflow_real_chrome(chrome_browser: Any, width: int, height: int) -> None:
    """N-04: 200% reflow (195 CSS px) and 320/640/720 widths never overflow horizontally."""
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=width, height=height, reduced_motion="reduce") as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            _wait_sample_ready(page)
            page.wait_for_timeout(200)
            m = page.evaluate(
                """() => {
                  const box = (sel) => {
                    const el = document.querySelector(sel);
                    if (!el) return null;
                    const r = el.getBoundingClientRect();
                    const cs = getComputedStyle(el);
                    return {
                      left: r.left, right: r.right, top: r.top, bottom: r.bottom,
                      width: r.width, height: r.height, display: cs.display,
                    };
                  };
                  return {
                    vw: window.innerWidth,
                    scrollW: document.documentElement.scrollWidth,
                    bodyScrollW: document.body.scrollWidth,
                    header: box('.site-header'),
                    headerInner: box('.header-inner'),
                    brand: box('.brand-link'),
                    tools: box('.header-tools'),
                    modelBtn: box('#tj-model-settings-open'),
                    status: box('#tj-model-settings-status'),
                    menu: box('#mobile-menu-button'),
                    nav: box('#site-nav'),
                    title: box('#hero-title'),
                    titleLine: box('.title-line'),
                    urlBar: box('.url-bar'),
                    urlInput: box('#url-input'),
                    start: box('#start-button'),
                    windows: [...document.querySelectorAll('.sample-window')].map((w) => {
                      const r = w.getBoundingClientRect();
                      return { cid: w.dataset.caseId, left: r.left, right: r.right, width: r.width, height: r.height };
                    }),
                  };
                }"""
            )
            assert m["scrollW"] <= m["vw"] + 1, m
            assert m["bodyScrollW"] <= m["vw"] + 1, m
            for key in ("brand", "tools", "modelBtn", "menu", "title", "urlBar", "urlInput", "start"):
                box = m[key]
                assert box is not None, key
                assert box["left"] >= -0.5 and box["right"] <= m["vw"] + 0.5, (width, key, box)
            assert m["headerInner"]["left"] >= -0.5 and m["headerInner"]["right"] <= m["vw"] + 0.5, m["headerInner"]
            assert m["tools"]["bottom"] <= m["header"]["bottom"] + 0.5, (m["header"], m["tools"])
            assert m["titleLine"]["right"] <= m["vw"] + 0.5, m["titleLine"]
            assert m["menu"]["display"] != "none" and m["nav"]["display"] == "none"
            assert m["modelBtn"]["display"] != "none"
            assert m["start"]["height"] >= 44
            for win in m["windows"]:
                assert win["left"] >= -0.5 and win["right"] <= m["vw"] + 0.5, (width, win)
            if width == 195:
                # Header wraps to a second row instead of clipping tools; secondary
                # status pill is dropped and the two-line title stays inside the column.
                assert m["status"]["display"] == "none"
                assert m["tools"]["top"] >= m["brand"]["bottom"] - 0.5, m
                assert m["header"]["height"] >= 70, m["header"]
                assert m["title"]["height"] <= 100, m["title"]
            else:
                assert m["status"]["display"] != "none"
                assert m["header"]["height"] <= 58, (width, m["header"])
                assert m["title"]["height"] <= 100, m["title"]
            _assert_clean(errors)


def _pointer_metrics(page: Page, selector: str) -> dict[str, Any] | None:
    return page.evaluate(
        """(sel) => {
          const el = document.querySelector(sel);
          if (!el) return null;
          const svg = el.querySelector('.ptr-arrow svg') || el.querySelector('svg');
          if (!svg) return null;
          const pr = el.getBoundingClientRect();
          const sr = svg.getBoundingClientRect();
          return {
            w: pr.width,
            h: pr.height,
            svgW: sr.width,
            svgH: sr.height,
            leftOff: sr.left - pr.left,
            topOff: sr.top - pr.top,
            viewBox: svg.getAttribute('viewBox'),
            paths: [...svg.querySelectorAll('path')].map((p) => ({
              strokeWidth: p.getAttribute('stroke-width'),
              stroke: p.getAttribute('stroke'),
              fill: p.getAttribute('fill'),
            })),
          };
        }""",
        selector,
    )


def _assert_pointer_spec(metrics: dict[str, Any], *, mobile: bool) -> None:
    expected_w, expected_h = (18.0, 20.8) if mobile else (26.0, 30.0)
    assert abs(metrics["w"] - expected_w) <= 0.1, metrics
    assert abs(metrics["h"] - expected_h) <= 0.1, metrics
    assert abs(metrics["svgW"] - expected_w) <= 0.1 and abs(metrics["svgH"] - expected_h) <= 0.1, metrics
    assert metrics["viewBox"] == "0 0 26 30", metrics
    outer, inner = metrics["paths"]
    # §4.2: outer stroke 6 (1 px deep ink) over inner stroke 4 (2 px white).
    assert outer == {"strokeWidth": "6", "stroke": "#121C38", "fill": "#121C38"}, outer
    assert inner["strokeWidth"] == "4" and inner["stroke"] == "#FFFFFF", inner
    assert abs(metrics["h"] / metrics["w"] - 30 / 26) <= 0.01, metrics


def test_v3_pointer_outline_spec_and_mobile_ratio_real_chrome(chrome_browser: Any) -> None:
    """N-07: pointers use stroke 6/4 at 26×30 and scale uniformly to 18×20.8 on mobile."""
    state = StubState()
    state.model_settings_js = MODEL_SETTINGS_STUB_JS
    state.model_settings_css = ""
    run_id = register_replay_sample(state)
    state.run_file_overrides[(run_id, "live/events.jsonl")] = moves_replay_events_jsonl()
    with StubServer(state) as srv:
        for width, height, mobile in ((1440, 900, False), (390, 844, True)):
            with open_page(chrome_browser, width=width, height=height, fake_clock=True) as (page, errors):
                page.goto(srv.url("/"), wait_until="domcontentloaded")
                page.wait_for_timeout(140)
                _advance(page, 300, settle_ms=20)
                metrics = _pointer_metrics(page, '#tj-demo-layer .demo-pointer[data-key="c1"]')
                assert metrics is not None
                _assert_pointer_spec(metrics, mobile=mobile)
                # Hotspot stays at the arrow tip (svg origin aligned to the pointer box).
                assert abs(metrics["leftOff"]) <= 0.5 and abs(metrics["topOff"]) <= 0.5, metrics
                _assert_clean(errors)

        for width, height, mobile in ((1440, 900, False), (390, 844, True)):
            with open_page(chrome_browser, width=width, height=height, reduced_motion="reduce") as (page, errors):
                page.goto(srv.url("/"), wait_until="domcontentloaded")
                _wait_sample_ready(page)
                duration = float(page.locator("#hero-demo").get_attribute("data-sample-duration") or "0")
                assert duration > 0
                value = max(0, min(1000, round(1000 / duration * 1000)))
                page.locator("#sample-scrub").evaluate(
                    "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', {bubbles: true})); }",
                    value,
                )
                page.wait_for_function(
                    "() => { const p = document.querySelector('.sample-window[data-case-id=\"N-03\"] .sample-pointer');"
                    " return p && !p.hidden && p.querySelector('svg'); }",
                    timeout=4000,
                )
                page.wait_for_timeout(120)
                metrics = _pointer_metrics(page, '.sample-window[data-case-id="N-03"] .sample-pointer')
                assert metrics is not None
                _assert_pointer_spec(metrics, mobile=mobile)
                assert abs(metrics["leftOff"]) <= 0.5 and abs(metrics["topOff"]) <= 0.5, metrics
                _assert_clean(errors)


def test_v3_baseline_drag_pointer_matches_task_curve_real_chrome(chrome_browser: Any) -> None:
    """N-08: 2080–2330 ms baseline drag moves pointer and task on the same eased curve."""
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900, fake_clock=True) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_timeout(160)
            _advance(page, 2080, settle_ms=20)
            samples: list[dict[str, Any]] = []
            for delta in (0, 40, 40, 40, 40, 40, 30, 20):
                if delta:
                    _advance(page, delta, settle_ms=10)
                samples.append(
                    page.evaluate(
                        """() => {
                          const n1 = document.querySelector('.sample-window[data-case-id="N-01"]');
                          const task = n1.querySelector('.window-task');
                          const cs = getComputedStyle(task);
                          const m = cs.transform === 'none' ? null : new DOMMatrixReadOnly(cs.transform);
                          const taskShift = m ? m.m42 : 0;
                          const head = n1.querySelector('.window-head').getBoundingClientRect();
                          const nr = n1.getBoundingClientRect();
                          const ptr = document.querySelector('#tj-demo-layer .demo-pointer[data-key="c1"]');
                          const pr = ptr.getBoundingClientRect();
                          return {
                            demoTime: Number(document.querySelector('#hero-demo').dataset.demoTime || 0),
                            taskShift,
                            baseY: nr.top + head.height / 2,
                            ptrTop: pr.top,
                            tool: ptr.dataset.tool,
                            hidden: ptr.hidden,
                            opacity: Number(ptr.style.opacity || '1'),
                          };
                        }"""
                    )
                )
            assert [s["demoTime"] for s in samples] == [2080, 2120, 2160, 2200, 2240, 2280, 2310, 2330]
            for s in samples:
                assert s["hidden"] is False and s["opacity"] > 0.9 and s["tool"] == "arrow", s
                ptr_shift = s["ptrTop"] - s["baseY"]
                # The pointer's vertical offset and task translateY share one eased curve
                # (double easing used to drift up to ~1.8 px apart).
                assert abs(ptr_shift - s["taskShift"]) <= 0.12, s
            shifts = [s["taskShift"] for s in samples]
            assert abs(shifts[0] - 6) <= 0.05 and abs(shifts[-1]) <= 0.01
            assert shifts[0] > shifts[2] > shifts[4] > shifts[-1]
            assert shifts[2] > 1.5 and shifts[4] > 0.5
            _assert_clean(errors)


def test_v3_focus_ring_spec_and_report_preserved_real_chrome(chrome_browser: Any) -> None:
    """N-14: global focus ring is white 2 px + outer 3 px; report keeps its dark ring."""
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1280, height=800, reduced_motion="reduce") as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            _wait_sample_ready(page)
            page.keyboard.press("Tab")
            page.wait_for_timeout(60)
            skip = page.evaluate(
                """() => {
                  const el = document.activeElement;
                  const cs = getComputedStyle(el);
                  return {
                    cls: el.className, matches: el.matches(':focus-visible'),
                    outlineStyle: cs.outlineStyle, outlineWidth: cs.outlineWidth,
                    outlineColor: cs.outlineColor, outlineOffset: cs.outlineOffset,
                    shadow: cs.boxShadow,
                  };
                }"""
            )
            assert "skip-link" in skip["cls"] and skip["matches"] is True, skip
            assert skip["outlineStyle"] == "solid" and skip["outlineWidth"] == "2px", skip
            assert skip["outlineColor"] in ("rgba(0, 0, 0, 0)", "transparent"), skip
            assert skip["outlineOffset"] == "2px", skip
            expected_site = "rgb(255, 255, 255) 0px 0px 0px 2px, rgb(32, 69, 245) 0px 0px 0px 5px"
            assert skip["shadow"] == expected_site, skip
            page.keyboard.press("Tab")
            page.wait_for_timeout(60)
            brand = page.evaluate(
                """() => {
                  const el = document.activeElement;
                  const cs = getComputedStyle(el);
                  return {cls: el.className, matches: el.matches(':focus-visible'), shadow: cs.boxShadow};
                }"""
            )
            assert "brand-link" in brand["cls"] and brand["matches"] is True, brand
            assert brand["shadow"] == expected_site, brand
            _assert_clean(errors)

        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/report/r-v3-token-check"), wait_until="domcontentloaded")
            page.wait_for_selector("body.report-page")
            page.wait_for_timeout(250)
            page.keyboard.press("Tab")
            page.wait_for_timeout(60)
            report = page.evaluate(
                """() => {
                  const el = document.activeElement;
                  const cs = getComputedStyle(el);
                  return {
                    cls: el.className, matches: el.matches(':focus-visible'),
                    outlineStyle: cs.outlineStyle, outlineWidth: cs.outlineWidth,
                    outlineColor: cs.outlineColor, outlineOffset: cs.outlineOffset,
                    shadow: cs.boxShadow,
                  };
                }"""
            )
            assert "skip-link" in report["cls"] and report["matches"] is True, report
            # Report page keeps its original T-011 dark ring + 4 px white halo.
            assert report["outlineStyle"] == "solid" and report["outlineWidth"] == "2px", report
            assert report["outlineColor"] == "rgb(25, 27, 30)", report
            assert report["outlineOffset"] == "2px", report
            assert report["shadow"] == "rgb(255, 255, 255) 0px 0px 0px 4px", report
            assert errors["page"] == [], errors["page"]


# ---------------------------------------------------------------------------
# T-090: V3-01 action-segment framing + V3-02 plan model copy
# ---------------------------------------------------------------------------

_T090_SNAP_JS = r"""() => {
  const hero = document.querySelector('#hero-demo');
  if (!hero || hero.dataset.demoState !== 'sample') return null;
  const t = Number(hero.dataset.sampleTime || 0);
  return {
    t,
    cases: [...document.querySelectorAll('.sample-window')].map((w) => {
      const ptr = w.querySelector('.sample-pointer');
      const img = w.querySelector('[data-sample-img]');
      const focus = w.querySelector('.sample-focus');
      const frame = w.querySelector('.sample-frame');
      const canvas = w.querySelector('.frame-canvas');
      const fr = frame.getBoundingClientRect();
      const cr = canvas.getBoundingClientRect();
      const pr = ptr ? ptr.getBoundingClientRect() : null;
      const tag = ptr ? ptr.querySelector('.ptr-tag') : null;
      const tr = tag ? tag.getBoundingClientRect() : null;
      return {
        cid: w.dataset.caseId,
        step: w.dataset.step || '',
        src: img ? (img.getAttribute('src') || '') : '',
        pHidden: ptr ? Boolean(ptr.hidden) : true,
        pMoving: ptr ? (ptr.dataset.moving || '') : '',
        pKind: ptr ? (ptr.dataset.kind || '') : '',
        pSnap: ptr ? (ptr.dataset.snapshot || '') : '',
        px: ptr ? Number(ptr.dataset.x || -1) : -1,
        py: ptr ? Number(ptr.dataset.y || -1) : -1,
        pr: pr ? [pr.left - fr.left, pr.top - fr.top, pr.width, pr.height] : null,
        tag: tr ? [tr.left - fr.left, tr.top - fr.top, tr.width, tr.height] : null,
        canvas: [cr.left - fr.left, cr.top - fr.top, cr.width, cr.height],
        fw: fr.width,
        fh: fr.height,
        cropMode: w.dataset.cropMode || '',
        cropRegion: w.dataset.cropRegion || '',
        cropStage: w.dataset.cropStage || '',
        cropLocked: w.dataset.cropLocked || '',
        cropTransition: w.dataset.cropTransition || '',
        cropTransitionMs: w.dataset.cropTransitionMs || '',
        cropTransitionSpan: w.dataset.cropTransitionSpan || '',
        cropZoom: w.dataset.cropZoom || '',
        ripples: w.querySelectorAll('.sample-ripple').length,
        focus: Boolean(focus && !focus.hidden && focus.getBoundingClientRect().width > 0),
      };
    }),
  };
}"""

_T090_FLAGGED = [
    ("N-01", 2),
    ("N-01", 5),
    ("N-02", 3),
    ("N-02", 4),
    ("N-03", 2),
    ("N-03", 6),
    ("N-03", 7),
]

_T090_SEVEN_NAMES = {
    ("N-01", 2): "小禾第2步",
    ("N-01", 5): "小禾第5步",
    ("N-02", 3): "阿迅第3步",
    ("N-02", 4): "阿迅第4步",
    ("N-03", 2): "小岚第2步",
    ("N-03", 6): "小岚第6步",
    ("N-03", 7): "小岚第7步",
}


def _t090_events() -> list[dict[str, Any]]:
    path = Path(__file__).resolve().parents[2] / "samples" / "replay-demo" / "live" / "events.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _t090_timeline() -> dict[str, Any]:
    events = _t090_events()
    obs_times = [
        float(ev["ts_ms"])
        for ev in events
        if ev.get("type") == "observation"
        and (ev.get("data") or {}).get("app_state") == "open"
        and (ev.get("data") or {}).get("screenshot")
    ]
    base = min(obs_times)
    cases: dict[str, dict[str, Any]] = {"N-01": {"actions": {}, "observations": []}, "N-02": {"actions": {}, "observations": []}, "N-03": {"actions": {}, "observations": []}}
    for ev in events:
        cid = ev.get("case_id")
        if cid not in cases:
            continue
        data = ev.get("data") or {}
        if ev.get("type") == "action":
            moves = data.get("moves") or []
            if len(moves) < 2:
                continue
            duration = float(moves[-1][2])
            rel_t = float(ev["ts_ms"]) - base
            landing = data.get("hit") or data.get("focus") or {"x": moves[-1][0], "y": moves[-1][1]}
            cases[cid]["actions"][int(data.get("step"))] = {
                "step": int(data.get("step")),
                "type": data.get("type"),
                "relT": rel_t,
                "arrive": rel_t + duration,
                "duration": duration,
                "moves": moves,
                "landing": {"x": float(landing["x"]), "y": float(landing["y"])},
                "box": data.get("element_box"),
                "hit": data.get("hit"),
            }
        elif ev.get("type") == "observation":
            if data.get("app_state") == "open" and data.get("screenshot"):
                cases[cid]["observations"].append({"step": data.get("step"), "relT": float(ev["ts_ms"]) - base})
    return {"base": base, "cases": cases}


def _t090_scrub_value(page: Page, value: int, *, settle_ms: float = 30.0) -> dict[str, Any]:
    page.locator("#sample-scrub").evaluate(
        "(el, v) => { el.value = String(v); el.dispatchEvent(new Event('input', {bubbles: true})); }",
        int(value),
    )
    page.wait_for_timeout(settle_ms)
    snap = page.evaluate(f"({_T090_SNAP_JS})()")
    assert snap is not None
    return {
        "value": int(value),
        "snap": snap,
        "t": snap["t"],
        "byCid": {item["cid"]: item for item in snap["cases"]},
    }


def _t090_margins(case_snap: dict[str, Any], landing: dict[str, float], box: dict[str, Any]) -> dict[str, float]:
    canvas = case_snap["canvas"]
    fw = case_snap["fw"]
    fh = case_snap["fh"]

    def sx(x: float) -> float:
        return canvas[0] + (x / 1280.0) * canvas[2]

    def sy(y: float) -> float:
        return canvas[1] + (y / 800.0) * canvas[3]

    pr = case_snap["pr"]
    tag = case_snap["tag"]
    assert pr is not None and tag is not None, case_snap
    box_screen = [sx(box["x"]), sy(box["y"]), sx(box["x"] + box["width"]), sy(box["y"] + box["height"])]
    return {
        "tip": min(pr[0], pr[1], fw - pr[0], fh - pr[1]),
        "tag": min(tag[0], tag[1], fw - (tag[0] + tag[2]), fh - (tag[1] + tag[3])),
        "box": min(box_screen[0], box_screen[1], fw - box_screen[2], fh - box_screen[3]),
        "mapX": abs(pr[0] - sx(case_snap["px"])),
        "mapY": abs(pr[1] - sy(case_snap["py"])),
        "targetX": abs(pr[0] - sx(landing["x"])),
        "targetY": abs(pr[1] - sy(landing["y"])),
    }


def test_v3_sample_action_framing_locked_across_handoffs_and_stationary_reframes_real_chrome(
    chrome_browser: Any,
) -> None:
    """V3-01: one action segment keeps one crop/zoom/pan from start to result; reframes only in stationary gaps."""
    timeline = _t090_timeline()
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1440, height=900) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_function(
                "() => { const b = document.querySelector('#demo-skip'); return b && b.offsetParent !== null; }"
            )
            page.locator("#demo-skip").click()
            page.wait_for_function("() => document.querySelector('#hero-demo').dataset.demoState === 'sample'")
            _wait_sample_ready(page)
            page.wait_for_function("() => document.querySelector('#sample-toggle').textContent.trim() === '继续'")
            page.evaluate(
                f"""() => {{
                  const snap = {_T090_SNAP_JS};
                  window.__t090 = {{ t0: performance.now(), samples: [], done: false }};
                  const tick = () => {{
                    if (window.__t090.done) return;
                    const hero = document.querySelector('#hero-demo');
                    const s = snap();
                    if (s) {{ s.wall = performance.now() - window.__t090.t0; window.__t090.samples.push(s); }}
                    if (hero && Number(hero.dataset.sampleTime || 0) >= Number(hero.dataset.sampleDuration || 99999) - 5) {{
                      window.__t090.done = true;
                      return;
                    }}
                    requestAnimationFrame(tick);
                  }};
                  requestAnimationFrame(tick);
                }}"""
            )
            page.locator("#sample-toggle").click()
            page.wait_for_function("() => window.__t090 && window.__t090.done === true", timeout=32000)
            samples = page.evaluate("() => window.__t090.samples")
            _assert_clean(errors)

    assert len(samples) > 500, len(samples)
    by_case: dict[str, list[dict[str, Any]]] = {"N-01": [], "N-02": [], "N-03": []}
    for sample in samples:
        for case in sample["cases"]:
            by_case[case["cid"]].append({"wall": sample["wall"], "t": sample["t"], **case})

    handoffs: dict[tuple[str, int], dict[str, Any]] = {}
    for cid, rows in by_case.items():
        for index in range(1, len(rows)):
            before = rows[index - 1]
            after = rows[index]
            if before["pMoving"] == "1" and after["pMoving"] != "1" and not after["pHidden"]:
                try:
                    step = int(after["step"])
                except ValueError:
                    continue
                handoffs[(cid, step)] = {
                    "before": before,
                    "after": after,
                    "source_delta": math.hypot(after["px"] - before["px"], after["py"] - before["py"]),
                    "window_delta": math.hypot(after["pr"][0] - before["pr"][0], after["pr"][1] - before["pr"][1]),
                    "zoom": after["canvas"][2] / 1280.0,
                }
    assert len(handoffs) == 15, sorted(handoffs.keys())
    assert all(key in handoffs for key in _T090_FLAGGED), sorted(handoffs.keys())

    for (cid, step), item in sorted(handoffs.items()):
        before = item["before"]
        after = item["after"]
        label = _T090_SEVEN_NAMES.get((cid, step), f"{cid} step{step}")
        # Same action segment: identical crop/zoom/pan through the arrival (no reframe at hit/result).
        assert before["cropLocked"] == "1" and after["cropLocked"] == "1", (label, before, after)
        assert before["cropTransition"] == "0" and after["cropTransition"] == "0", (label, before, after)
        assert before["cropStage"] == after["cropStage"], (label, before["cropStage"], after["cropStage"])
        assert before["cropRegion"] == after["cropRegion"], (label, before["cropRegion"], after["cropRegion"])
        assert before["cropMode"] == "target" and after["cropMode"] == "target", (label, before["cropMode"], after["cropMode"])
        expected = item["source_delta"] * item["zoom"]
        residual = abs(item["window_delta"] - expected)
        # The only in-window movement at handoff is the projected real source movement.
        assert residual <= 0.75, (label, item, expected)
        assert item["window_delta"] <= max(5.0, expected + 0.75), (label, item, expected)
        assert item["window_delta"] < 50.0, (label, item)
        action = timeline["cases"][cid]["actions"][step]
        margins = _t090_margins(after, action["landing"], action["box"])
        assert margins["tip"] >= 15.0, (label, margins)
        assert margins["tag"] >= 15.0, (label, margins)
        assert margins["box"] >= 15.0, (label, margins)
        assert margins["mapX"] <= 1.5 and margins["mapY"] <= 1.5, (label, margins)
        assert margins["targetX"] <= 2.0 and margins["targetY"] <= 2.0, (label, margins)
        assert math.hypot(after["px"] - action["landing"]["x"], after["py"] - action["landing"]["y"]) <= 2.0, (label, after, action)

    for cid, rows in by_case.items():
        # Locked stages keep one region; moving/feedback/result frames never change it.
        locked_regions: dict[str, set[str]] = {}
        for row in rows:
            if row["cropLocked"] == "1":
                locked_regions.setdefault(row["cropStage"], set()).add(row["cropRegion"])
            if row["pMoving"] == "1":
                assert row["cropLocked"] == "1" and row["cropTransition"] == "0", (cid, row)
                assert row["cropMode"] == "target", (cid, row)
            if row["ripples"] > 0:
                assert row["cropLocked"] == "1" and row["cropTransition"] == "0", (cid, row)
        assert len(locked_regions) == 5, (cid, sorted(locked_regions.keys()))
        assert all(len(regions) == 1 for regions in locked_regions.values()), (cid, locked_regions)
        for index in range(1, len(rows)):
            prev = rows[index - 1]
            cur = rows[index]
            if prev["cropStage"] == cur["cropStage"] and cur["cropLocked"] == "1" and prev["cropLocked"] == "1":
                assert prev["cropRegion"] == cur["cropRegion"], (cid, prev, cur)
            # R9: never switch to a new step while the pointer is still moving.
            if cur["pMoving"] == "1":
                assert cur["step"] == prev["step"], (cid, prev, cur)

    # Stationary reframing: only after the previous result is stable and before the
    # next action starts, proportional, with declared/observed duration <= 140 ms.
    transition_spans: set[tuple[str, str]] = set()
    for cid, rows in by_case.items():
        for index, row in enumerate(rows):
            if row["cropTransition"] != "1":
                continue
            assert row["pMoving"] != "1", (cid, row)
            assert row["ripples"] == 0, (cid, row)
            assert row["cropLocked"] == "0", (cid, row)
            declared = int(row["cropTransitionMs"])
            assert 1 <= declared <= 140, (cid, row)
            span = row["cropTransitionSpan"]
            start_s, end_s = [float(part) for part in span.split("-")]
            duration = end_s - start_s
            assert 0 < duration <= 140.0 + 0.01, (cid, span)
            assert abs(duration - declared) <= 1.0, (cid, span, declared)
            assert start_s - 0.01 <= row["t"] <= end_s + 0.01, (cid, row, span)
            transition_spans.add((cid, span))
        # Group consecutive transition samples onto spans and check the observed
        # wall-clock duration and the stationary gap around each span.
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            if row["cropTransition"] == "1":
                grouped.setdefault(row["cropTransitionSpan"], []).append(row)
        for span, group in grouped.items():
            start_s, end_s = [float(part) for part in span.split("-")]
            wall_span = max(item["wall"] for item in group) - min(item["wall"] for item in group)
            assert wall_span <= 140.0 + 70.0, (cid, span, wall_span)
            assert max(item["t"] for item in group) - min(item["t"] for item in group) < 140.0, (cid, span)
            stationary = [item for item in rows if start_s - 2.0 <= item["t"] < end_s - 0.01]
            assert stationary, (cid, span)
            assert all(item["pMoving"] != "1" and item["ripples"] == 0 for item in stationary), (cid, span, stationary[:3])
            steps_in_span = {item["step"] for item in stationary}
            assert len(steps_in_span) == 1, (cid, span, steps_in_span)
            prev_stage = group[0]["cropStage"]
            after_span = [item for item in rows if item["t"] > end_s + 0.001]
            if not after_span:
                assert end_s >= 16530.0, (cid, span)
                continue
            first_after = after_span[0]
            assert first_after["cropTransition"] in ("0", "1"), first_after
            if first_after["cropTransition"] == "0":
                assert first_after["cropStage"] != prev_stage, (cid, span, first_after["cropStage"])
                next_stage_rows = [item for item in rows if item["cropStage"] == first_after["cropStage"]]
                moving_rows = [item for item in next_stage_rows if item["pMoving"] == "1"]
                if moving_rows:
                    assert min(item["t"] for item in moving_rows) >= end_s - 1.0, (cid, span, moving_rows[0])
    assert len(transition_spans) >= 12, len(transition_spans)
    assert any(cid == "N-03" and abs(float(span.split("-")[1]) - 11071.0) <= 1.0 for cid, span in transition_spans)


@pytest.mark.parametrize("width,height", [(1440, 900), (1280, 800), (390, 844)])
def test_v3_sample_action_framing_handoffs_and_transitions_three_viewports_real_chrome(
    chrome_browser: Any, width: int, height: int
) -> None:
    """V3-01 at 1440/1280/390: fixed framing through the 7 reviewed handoffs, reframe only in stationary gaps."""
    timeline = _t090_timeline()
    state = _site_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=width, height=height, reduced_motion="reduce") as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            _wait_sample_ready(page)
            duration = float(page.locator("#hero-demo").get_attribute("data-sample-duration") or "0")
            assert duration > 16000
            for cid, step in _T090_FLAGGED:
                label = _T090_SEVEN_NAMES[(cid, step)]
                action = timeline["cases"][cid]["actions"][step]
                before_v = max(0, math.floor((action["arrive"] - 1.0) / duration * 1000))
                before = _t090_scrub_value(page, before_v)
                for _ in range(3):
                    if before["byCid"][cid]["pMoving"] == "1":
                        break
                    before_v -= 1
                    before = _t090_scrub_value(page, before_v)
                after_v = min(1000, math.ceil(action["arrive"] / duration * 1000))
                after = _t090_scrub_value(page, after_v)
                for _ in range(3):
                    if after["byCid"][cid]["pMoving"] != "1":
                        break
                    after_v += 1
                    after = _t090_scrub_value(page, after_v)
                b = before["byCid"][cid]
                a = after["byCid"][cid]
                assert b["pHidden"] is False and a["pHidden"] is False, (width, label, b, a)
                assert b["pMoving"] == "1" and a["pMoving"] != "1", (width, label, b, a)
                assert b["cropLocked"] == "1" and a["cropLocked"] == "1", (width, label, b, a)
                assert b["cropTransition"] == "0" and a["cropTransition"] == "0", (width, label, b, a)
                assert b["cropStage"] == a["cropStage"], (width, label, b, a)
                assert b["cropRegion"] == a["cropRegion"], (width, label, b["cropRegion"], a["cropRegion"])
                assert b["cropMode"] == "target" and a["cropMode"] == "target", (width, label, b, a)
                ds = math.hypot(a["px"] - b["px"], a["py"] - b["py"])
                dw = math.hypot(a["pr"][0] - b["pr"][0], a["pr"][1] - b["pr"][1])
                zoom = a["canvas"][2] / 1280.0
                expected = ds * zoom
                assert abs(dw - expected) <= 0.75, (width, label, ds, dw, expected)
                assert dw <= max(5.0, expected + 0.75), (width, label, ds, dw, expected)
                for snap_case, tag in ((b, "before"), (a, "after")):
                    margins = _t090_margins(snap_case, action["landing"], action["box"])
                    assert margins["tip"] >= 15.0, (width, label, tag, margins)
                    assert margins["tag"] >= 15.0, (width, label, tag, margins)
                    assert margins["box"] >= 15.0, (width, label, tag, margins)
                    assert margins["mapX"] <= 1.5 and margins["mapY"] <= 1.5, (width, label, tag, margins)
                margins = _t090_margins(a, action["landing"], action["box"])
                assert margins["targetX"] <= 2.0 and margins["targetY"] <= 2.0, (width, label, margins)
                assert math.hypot(a["px"] - action["landing"]["x"], a["py"] - action["landing"]["y"]) <= 2.0, (width, label, a)

            # Reframing occurs only in the stationary gap and lasts <= 140 ms:
            # initial -> action 1, action 6 -> action 7, action 7 -> static open_app obs.
            transitions = [
                ("initial", timeline["cases"]["N-03"]["actions"][1]["relT"], "action"),
                ("action6->7", timeline["cases"]["N-03"]["actions"][7]["relT"], "action"),
                ("action7->open", 13088.5, "static"),
            ]
            for name, end_ms, next_kind in transitions:
                start_ms = end_ms - 140.0
                mid_v = round(((start_ms + end_ms) / 2.0) / duration * 1000)
                mid = _t090_scrub_value(page, mid_v)
                row = mid["byCid"]["N-03"]
                assert row["cropTransition"] == "1", (width, name, mid["t"], row)
                assert int(row["cropTransitionMs"]) <= 140, (width, name, row)
                span_start, span_end = [float(part) for part in row["cropTransitionSpan"].split("-")]
                assert span_end - span_start <= 140.0 + 0.01, (width, name, row["cropTransitionSpan"])
                assert abs(span_end - end_ms) <= 1.5, (width, name, row["cropTransitionSpan"], end_ms)
                assert row["cropLocked"] == "0" and row["pMoving"] != "1" and row["ripples"] == 0, (width, name, row)
                assert span_start - 0.01 <= mid["t"] <= span_end + 0.01, (width, name, mid["t"], row)

                before_v = max(0, math.floor((start_ms - 25.0) / duration * 1000))
                before = _t090_scrub_value(page, before_v)
                row_before = before["byCid"]["N-03"]
                assert row_before["cropTransition"] == "0", (width, name, before["t"], row_before)
                assert row_before["pMoving"] != "1", (width, name, row_before)

                after_v = min(1000, math.ceil((end_ms + 25.0) / duration * 1000))
                after = _t090_scrub_value(page, after_v)
                row_after = after["byCid"]["N-03"]
                assert row_after["cropTransition"] == "0", (width, name, after["t"], row_after)
                assert row_after["cropStage"] != row_before["cropStage"], (width, name, row_before, row_after)
                if next_kind == "action":
                    assert row_after["pMoving"] == "1", (width, name, row_after)
                    assert row_after["cropLocked"] == "1" and row_after["cropMode"] == "target", (width, name, row_after)
                else:
                    assert row_after["cropMode"] == "full" and row_after["pHidden"] is True, (width, name, row_after)
            _assert_clean(errors)


def _t090_real_model_state() -> StubState:
    from web_fixtures import WEB_DIR

    state = _site_state(real_model_files=True)
    state.model_settings_js = (WEB_DIR / "site" / "model-settings.js").read_text(encoding="utf-8")
    state.model_settings_css = (WEB_DIR / "site" / "model-settings.css").read_text(encoding="utf-8")
    return state


def test_v3_plan_preview_model_copy_matches_session_real_chrome(chrome_browser: Any) -> None:
    """V3-02: plan preview shows the real planned model name, '计划未注明模型' when the plan omits it,
    and only prompts configuration when the session genuinely has no ready model."""
    # 1. Real model-settings.js session with a selected model: actual model name.
    state = _t090_real_model_state()
    with StubServer(state) as srv:
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.route(
                "**/api/models/test",
                lambda route: route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"ok": True, "status": "connected", "latency_ms": 173}),
                ),
            )
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_function("() => Boolean(window.TapJuryModelSettings)")
            page.locator("#tj-model-settings-open").click()
            page.wait_for_selector("#tj-model-settings-root .tj-ms-panel")
            page.locator("#tj-model-settings-deepseek-key").fill("sk-t090-placeholder-not-a-real-key")
            page.locator("#tj-model-settings-deepseek-test").click()
            page.wait_for_function(
                "() => { const u = document.querySelector('#tj-model-settings-deepseek-use'); return u && !u.disabled; }",
                timeout=6000,
            )
            page.locator("#tj-model-settings-deepseek-use").click()
            page.wait_for_function("() => window.TapJuryModelSettings.isReady()")
            page.locator("#tj-model-settings-close").click()
            page.wait_for_timeout(80)
            assert _normalize(page.locator("#tj-model-settings-status").inner_text()) == "本次已就绪"
            page.locator("#url-input").fill("http://127.0.0.1:8765/")
            page.locator("#start-button").click()
            page.wait_for_selector("#plan-preview:not([hidden])")
            mode_text = _normalize(page.locator("#plan-mode").inner_text())
            assert "DeepSeek" in mode_text and "deepseek-chat" in mode_text, mode_text
            assert "未配置" not in mode_text and "计划未注明模型" not in mode_text, mode_text
            assert _normalize(page.locator("#tj-model-settings-status").inner_text()) == "本次已就绪"
            analyze = state.find_requests("POST", "/api/analyze")[-1]["body"]
            assert analyze["model_config"]["deepseek"]["model"] == "deepseek-chat"
            assert "sk-t090-placeholder" not in page.locator("body").inner_text()

            # Disconnecting in the same session is a genuine missing config -> prompt.
            page.locator("#tj-model-settings-open").click()
            page.wait_for_selector("#tj-model-settings-root .tj-ms-panel")
            page.locator("#tj-model-settings-deepseek-disconnect").click()
            page.wait_for_function("() => !window.TapJuryModelSettings.isReady()")
            page.locator("#tj-model-settings-close").click()
            page.wait_for_timeout(100)
            missing_text = _normalize(page.locator("#plan-mode").inner_text())
            assert "未配置" in missing_text and "请先在“模型设置”中配置测试用户模型" in missing_text, missing_text
            _assert_clean(errors)

    # 2. Env-provided planning model (session ready, empty session config, plan has no model field):
    #    must say "计划未注明模型", never "未配置".
    state_env = _t090_real_model_state()
    with StubServer(state_env) as srv:
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_function("() => Boolean(window.TapJuryModelSettings)")
            page.evaluate(
                """() => {
                  const orig = window.TapJuryModelSettings || {};
                  window.TapJuryModelSettings = Object.assign({}, orig, {
                    isReady: () => true,
                    getModelConfig: () => ({ deepseek: {} }),
                  });
                }"""
            )
            page.locator("#url-input").fill("http://127.0.0.1:8765/")
            page.locator("#start-button").click()
            page.wait_for_selector("#plan-preview:not([hidden])")
            mode_text = _normalize(page.locator("#plan-mode").inner_text())
            assert "拟使用模型：计划未注明模型" in mode_text, mode_text
            assert "未配置" not in mode_text, mode_text
            assert _normalize(page.locator("#tj-model-settings-status").inner_text()) == "本次已就绪"
            _assert_clean(errors)

    # 3. Plan provides its own model field -> show that field verbatim.
    state_plan = _t090_real_model_state()

    def _plan_with_model(body: dict[str, Any]) -> dict[str, Any]:
        payload = default_analyze_result(body)
        payload["plan"]["model"] = "deepseek-reasoner"
        return payload

    state_plan.analyze_result = _plan_with_model
    with StubServer(state_plan) as srv:
        with open_page(chrome_browser, width=1280, height=800) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_function("() => Boolean(window.TapJuryModelSettings)")
            page.evaluate(
                """() => {
                  const orig = window.TapJuryModelSettings || {};
                  window.TapJuryModelSettings = Object.assign({}, orig, {
                    isReady: () => true,
                    getModelConfig: () => ({ deepseek: {} }),
                  });
                }"""
            )
            page.locator("#url-input").fill("http://127.0.0.1:8765/")
            page.locator("#start-button").click()
            page.wait_for_selector("#plan-preview:not([hidden])")
            mode_text = _normalize(page.locator("#plan-mode").inner_text())
            assert "拟使用模型：deepseek-reasoner" in mode_text, mode_text
            assert "计划未注明模型" not in mode_text and "未配置" not in mode_text, mode_text
            _assert_clean(errors)
