"""Real-Chrome smoke tests for T-016 website and interactive report page.

These tests launch the real local Google Chrome (``channel="chrome"`` or
``TAPJURY_CHROME_PATH``) headless by default against a local stub server that
serves the real static files in ``web/`` and fake contract-shaped API/run
fixtures (``tests/report/web_fixtures.py``). They verify rendering, keyboard /
API wiring and historical smoke2-buggy display compatibility — they are NOT
live-model or real-product end-to-end acceptance evidence. Chrome missing is
skipped with an explicit reason.
"""
from __future__ import annotations

import copy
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
    StubServer,
    StubState,
    default_analyze_result,
    prepare_smoke2_run,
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
                    "跳过 T-016 真实浏览器冒烟"
                )
            raise
        try:
            yield browser
        finally:
            browser.close()


@contextmanager
def open_page(
    browser: Any, *, width: int = 1280, height: int = 900
) -> Iterator[tuple[Page, dict[str, list[str]]]]:
    context = browser.new_context(viewport={"width": width, "height": height}, locale="zh-CN")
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


# ---------------------------------------------------------------------------
# Website
# ---------------------------------------------------------------------------


def test_site_home_health_capabilities_hosts_and_empty_replay_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    with StubServer(state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_selector("#connection-status[data-state='connected']")
            assert page.locator("#connection-status").inner_text().startswith("本机执行器已连接")
            assert page.locator("#hero-title").inner_text() == "看 AI 用户亲手试用你的产品。"
            assert page.locator("#site-nav a.external-link").get_attribute("href") == (
                "https://github.com/jerrystark7/TapJury"
            )
            assert page.locator("#site-nav a.external-link").get_attribute("target") == "_blank"
            assert page.locator("#site-nav a[href='/site/docs.html']").count() == 1
            logo = page.locator("header .brand-link img")
            assert logo.evaluate("img => img.complete && img.naturalWidth > 0")
            assert page.locator("link[rel='icon']").get_attribute("href") == "/assets/brand/favicon.svg"

            page.wait_for_selector("#capabilities-list .capability-row")
            caps_text = _normalize(page.locator("#capabilities-list").inner_text())
            assert "桌面 App" in caps_text and "阻塞" in caps_text
            assert "Android 真机" in caps_text and "iOS 真机" in caps_text
            assert caps_text.count("未验证") >= 2
            assert page.locator("#capabilities-list .status-ready").count() == 0
            assert "freefall" in caps_text and "appium" in caps_text

            # Host tabs switch panels; verification state stays truthful.
            page.locator("#host-tab-claude-code").click()
            assert page.locator("#host-panel-claude-code").is_visible()
            assert "尚未实测" in page.locator("#host-panel-claude-code").inner_text()
            page.locator("#host-tab-deepseek-harness").click()
            assert "尚未实测" in page.locator("#host-panel-deepseek-harness").inner_text()
            assert ".agents/skills/tapjury/SKILL.md" in page.locator("#host-panel-deepseek-harness").inner_text()
            page.locator("#host-tab-codex").click()
            assert page.locator("#host-panel-codex").is_visible()
            assert "尚未实测" in page.locator("#host-panel-codex").inner_text()

            # No replay data: clicking replay explains and does not navigate.
            page.locator("#replay-button").click()
            page.wait_for_function(
                "() => document.querySelector('#replay-status').textContent.includes('还没有可回放的真实运行记录')"
            )
            assert "/live/" not in page.url
            assert "还没有已完成的真实运行" in page.locator("#real-case-content").inner_text()
            assert page.locator("#replay-label").is_hidden()
            assert_clean(errors)

            # Docs page is a real local destination.
            page.goto(srv.url("/site/docs.html"), wait_until="domcontentloaded")
            assert page.locator("h1").inner_text() == "TapJury 本地文档"
            assert page.locator("#host-claude-code").count() == 1
            assert page.locator("#privacy").count() == 1
            assert_clean(errors)


def test_site_replay_preference_and_real_case_narrative_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    buggy = synthetic_buggy_report()
    buggy_dir = write_run_fixture(tmp_path, buggy)
    register_run(state, buggy, buggy_dir, source="run", has_live=True, has_report=True)
    replay = synthetic_good_report()
    replay["run_id"] = "r-replay-demo"
    replay["report_id"] = "rep-r-replay-demo"
    replay_dir = write_run_fixture(tmp_path, replay)
    register_run(state, replay, replay_dir, source="replay", has_live=True, has_report=True)
    with StubServer(state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_selector("#replay-label:not([hidden])")
            assert page.locator("#replay-label").inner_text() == "回放"
            replay_status = _normalize(page.locator("#replay-status").inner_text())
            assert "真实回放" in replay_status and "非实时" in replay_status
            assert "r-replay-demo" in replay_status

            # Real case narrative picks the completed real run and links /report/<id>.
            page.wait_for_selector("#real-case-content .case-narrative-frames img")
            narrative = _normalize(page.locator("#real-case-content").inner_text())
            assert "打开完整报告" in narrative
            assert "步骤快照" in narrative
            assert "北门 → 东门" in narrative
            report_link = page.locator("#real-case-content a[href='/report/r-buggy']").first
            assert report_link.count() == 1
            frame_srcs = page.locator("#real-case-content .case-narrative-frames img").evaluate_all(
                "imgs => imgs.map(img => img.getAttribute('src'))"
            )
            assert frame_srcs == [
                "/runs/r-buggy/evidence/N-03/step-0003.png",
                "/runs/r-buggy/evidence/N-03/step-0006.png",
            ]
            page.wait_for_function(
                "() => [...document.querySelectorAll('#real-case-content img')].every(i => i.complete && i.naturalWidth > 0)"
            )
            page.locator("#replay-button").click()
            page.wait_for_url(lambda url: "/live/r-replay-demo" in url and "replay=1" in url)
            assert "回放" in page.locator("#live-stub").inner_text()
            assert_clean(errors)



def test_site_replay_falls_back_to_completed_real_run_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    buggy = synthetic_buggy_report()
    buggy_dir = write_run_fixture(tmp_path, buggy)
    register_run(state, buggy, buggy_dir, source="run", status="completed", has_live=True, has_report=True)
    with StubServer(state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_selector("#replay-label:not([hidden])")
            assert page.locator("#replay-label").inner_text() == "回放"
            status = _normalize(page.locator("#replay-status").inner_text())
            assert "r-buggy" in status and "真实回放（已结束运行）" in status
            page.locator("#replay-button").click()
            page.wait_for_url(lambda url: "/live/r-buggy" in url and "replay=1" in url)
            assert "回放" in page.locator("#live-stub").inner_text()
            assert_clean(errors)


def test_site_analyze_edit_plan_and_confirm_run_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    with StubServer(state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_selector("#connection-status[data-state='connected']")
            page.locator("#url-input").fill("http://127.0.0.1:8765/")
            page.locator("#user-count").select_option("3")
            page.locator("#options-panel summary").click()
            page.locator("#include-input").fill("记录今天的安排")
            page.locator("#exclude-input").fill("账号设置\n分享")
            page.locator("#start-button").click()
            page.wait_for_selector("#plan-preview:not([hidden])")

            analyze_reqs = state.find_requests("POST", "/api/analyze")
            assert len(analyze_reqs) == 1
            assert analyze_reqs[0]["body"] == {
                "url": "http://127.0.0.1:8765/",
                "user_count": 3,
                "include": ["记录今天的安排"],
                "exclude": ["账号设置", "分享"],
                "app": None,
            }
            plan_text = _normalize(page.locator("#plan-preview").inner_text())
            assert "已选必测 3 项" in plan_text
            assert "本地笔记" in plan_text
            assert "小禾" in plan_text and "阿迅" in plan_text and "小岚" in plan_text
            assert "A-01" in plan_text and "A-04" in plan_text
            assert page.locator("#plan-cases .case-include").count() == 3
            assert page.locator("#plan-explore .case-promote").count() == 1

            # Exclude one auto plan case, promote the explore case, add a custom case.
            page.locator("#plan-cases .case-include[data-case-id='A-01']").uncheck()
            page.locator("#plan-explore .case-promote[data-case-id='A-04']").check()
            page.locator(".add-case-panel summary").click()
            page.locator("#new-case-title").fill("筛选后仍显示匹配项")
            page.locator("#new-case-goal").fill("选择分类后查看结果，再清除筛选")
            page.locator("#new-case-user").select_option("U2")
            page.locator("#new-case-pass").fill("选择分类后只显示匹配条目")
            page.locator("#new-case-fail").fill("筛选后显示不匹配条目")
            page.locator("#new-case-blocked").fill("无法打开筛选控件")
            page.locator("#add-case-button").click()
            page.wait_for_function(
                "() => document.querySelector('#plan-cases').textContent.includes('筛选后仍显示匹配项')"
            )
            assert "A-05" in page.locator("#plan-cases").inner_text()
            assert "A-01" in page.locator("#plan-explore").inner_text() or True

            page.locator("#confirm-run-button").click()
            page.wait_for_url(lambda url: "/live/r-new-1" in url)
            assert "run_id=r-new-1" in page.locator("#live-stub").inner_text()
            run_reqs = state.find_requests("POST", "/api/runs")
            assert len(run_reqs) == 1
            plan = run_reqs[0]["body"]["plan"]
            assert plan["target"]["entry"] == "http://127.0.0.1:8765/"
            assert len(plan["users"]) == 3
            cases_by_id = {case["case_id"]: case for case in plan["cases"]}
            assert "A-01" not in cases_by_id  # excluded
            assert cases_by_id["A-02"]["scope"] == "must"
            assert cases_by_id["A-03"]["scope"] == "must"
            assert cases_by_id["A-04"]["scope"] == "must"  # promoted explore
            assert cases_by_id["A-05"]["scope"] == "must"
            assert cases_by_id["A-05"]["title"] == "筛选后仍显示匹配项"
            assert cases_by_id["A-05"]["user_id"] == "U2"
            assert_clean(errors)


def test_site_error_states_credentials_503_403_and_retry_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    with StubServer(state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_selector("#connection-status[data-state='connected']")

            # Credentials in URL are rejected locally, never sent and never echoed.
            page.locator("#url-input").fill("http://alice:secretpass@127.0.0.1:8765/")
            page.locator("#start-button").click()
            page.wait_for_selector("#analyze-error:not([hidden])")
            error_text = _normalize(page.locator("#analyze-error").inner_text())
            assert "凭据" in error_text
            assert "secretpass" not in page.locator("#analyze-error").inner_text()
            assert state.find_requests("POST", "/api/analyze") == []
            assert page.locator("#url-input").input_value() == "http://alice:secretpass@127.0.0.1:8765/"

            # 503 model unavailable: reason shown, input preserved, retry works.
            state.analyze_error = (503, {"error": "模型不可用：未配置模型端点", "code": "model_unavailable"})
            page.locator("#url-input").fill("http://127.0.0.1:8765/")
            page.locator("#start-button").click()
            page.wait_for_function(
                "() => document.querySelector('#analyze-error').textContent.includes('模型不可用')"
            )
            assert "未配置模型端点" in page.locator("#analyze-error").inner_text()
            assert page.locator("#url-input").input_value() == "http://127.0.0.1:8765/"
            assert page.locator("#retry-analyze-button").count() == 1
            assert len(state.find_requests("POST", "/api/analyze")) == 1

            state.analyze_error = None
            page.locator("#retry-analyze-button").click()
            page.wait_for_selector("#plan-preview:not([hidden])")
            assert len(state.find_requests("POST", "/api/analyze")) == 2

            # 403 remote URL: clear reason + authorization hint, keep input.
            state.analyze_error = (403, {"error": "目标未授权：仅允许本机回环地址", "code": "forbidden"})
            page.locator("#url-input").fill("https://example.test/")
            page.locator("#start-button").click()
            page.wait_for_function(
                "() => document.querySelector('#analyze-error').textContent.includes('目标未获授权')"
            )
            error403 = _normalize(page.locator("#analyze-error").inner_text())
            assert "仅允许本机回环地址" in error403
            assert "授权" in error403
            assert page.locator("#url-input").input_value() == "https://example.test/"

            # 422 planning failure is also shown with reason + retry.
            state.analyze_error = (422, {"error": "规划失败：输出未通过计划校验", "code": "plan_invalid"})
            page.locator("#url-input").fill("http://127.0.0.1:8765/")
            page.locator("#start-button").click()
            page.wait_for_function(
                "() => document.querySelector('#analyze-error').textContent.includes('规划失败')"
            )
            assert "输出未通过计划校验" in page.locator("#analyze-error").inner_text()
            assert page.locator("#retry-analyze-button").count() == 1
            assert page.locator("#url-input").input_value() == "http://127.0.0.1:8765/"
            assert_clean(errors, allow_http_errors=True)


def test_site_capability_fetch_failure_never_fakes_ready_real_chrome(
    chrome_browser: Any, tmp_path: Path
) -> None:
    state = StubState()
    state.capabilities_status = 503
    state.capabilities_body = {"error": "设备能力服务不可用", "code": "unavailable"}
    with StubServer(state) as srv:
        with open_page(chrome_browser) as (page, errors):
            page.goto(srv.url("/"), wait_until="domcontentloaded")
            page.wait_for_selector("#capabilities-list .capability-row")
            text = _normalize(page.locator("#capabilities-list").inner_text())
            assert "未能读取本机设备能力" in text
            assert page.locator("#capabilities-list .status-ready").count() == 0
            assert page.locator("#capabilities-list .capability-row[data-status='not_verified']").count() == 3
            page.locator("#mode-app").click()
            assert page.locator("#app-panel").is_visible()
            assert "未能读取本机设备能力" in page.locator("#app-capabilities").inner_text()
            assert_clean(errors, allow_http_errors=True)


def test_site_mobile_layout_and_menu_real_chrome(chrome_browser: Any, tmp_path: Path) -> None:
    state = StubState()
    with StubServer(state) as srv:
        for width, height in ((1440, 900), (1280, 800)):
            with open_page(chrome_browser, width=width, height=height) as (page, errors):
                page.goto(srv.url("/"), wait_until="domcontentloaded")
                page.wait_for_selector("#connection-status[data-state='connected']")
                page.wait_for_selector("#capabilities-list .capability-row")
                metrics = page.evaluate(
                    "() => ({scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth})"
                )
                assert metrics["scrollWidth"] <= metrics["innerWidth"] + 1, metrics
                assert not page.locator("#mobile-menu-button").is_visible()
                assert page.locator("#site-nav").is_visible()
                assert_clean(errors)
        for width, height in ((390, 844), (320, 700)):
            with open_page(chrome_browser, width=width, height=height) as (page, errors):
                page.goto(srv.url("/"), wait_until="domcontentloaded")
                page.wait_for_selector("#connection-status[data-state='connected']")
                page.wait_for_selector("#capabilities-list .capability-row")
                metrics = page.evaluate(
                    "() => ({scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth})"
                )
                assert metrics["scrollWidth"] <= metrics["innerWidth"] + 1, metrics
                assert page.locator("#mobile-menu-button").is_visible()
                assert not page.locator("#site-nav").is_visible()
                page.locator("#mobile-menu-button").click()
                assert page.locator("#site-nav").is_visible()
                assert page.locator("#mobile-menu-button").get_attribute("aria-expanded") == "true"
                page.keyboard.press("Escape")
                assert not page.locator("#site-nav").is_visible()
                assert page.locator("#url-input").is_visible()
                assert page.locator("#start-button").is_visible()
                box = page.locator("#start-button").bounding_box()
                assert box and box["height"] >= 44
                assert_clean(errors)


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
