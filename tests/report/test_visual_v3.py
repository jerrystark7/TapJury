"""T-080/T-082 visual v3 acceptance tests (real Chrome smoke level).

These tests drive the real local Google Chrome against the local stub server that
serves the real static files in ``web/`` and the read-only ``samples/replay-demo``
snapshot. They verify the v3 design tokens, the three-viewport hero composition,
the 3320 ms collaborative build keyframes, input yield / keyboard skip / reduced
motion, the three scroll relays (E09/E10), and the model settings / plan preview
surfaces. They are NOT live-model or real-product end-to-end acceptance evidence.
"""
from __future__ import annotations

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
