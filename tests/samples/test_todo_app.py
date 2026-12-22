"""Real-Chrome black-box tests for the local todo sample app (non-notes target).

Most tests drive the installed Google Chrome directly through the Playwright
sync API and assert only visible behaviour (plus the browser's own
localStorage, read back through the real page). The executor safety-gate test
imports ``tapjury.web.WebExecutor`` and verifies that clicking the real
"删除" button is refused before any side effect.

Only real Google Chrome is used; Chromium bundled with Playwright and any
Mock/dry-run substitute are never used. Chrome missing is the only skip.
"""
from __future__ import annotations

import base64
import json
import os
import queue
import re
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect, sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = REPO_ROOT / "samples" / "todo-app"
SERVER_SCRIPT = APP_DIR / "server.py"

STORAGE_KEY = "local-todo-v1"
DEFAULT_TEXTS = ("买牛奶", "整理书架", "给绿萝浇水")

FORBIDDEN_UI_PATTERNS = [
    re.compile(r"buggy", re.IGNORECASE),
    re.compile(r"good", re.IGNORECASE),
    re.compile(r"fixed", re.IGNORECASE),
    re.compile(r"缺陷"),
    re.compile(r"故障"),
    re.compile(r"测试"),
    re.compile(r"演示"),
    re.compile(r"样机"),
    re.compile(r"mock", re.IGNORECASE),
    re.compile(r"version", re.IGNORECASE),
    re.compile(r"版本"),
]


# ---------------------------------------------------------------------------
# Server subprocess helpers
# ---------------------------------------------------------------------------

def _spawn_server(port: int = 0) -> tuple[subprocess.Popen, str]:
    proc = subprocess.Popen(
        [sys.executable, str(SERVER_SCRIPT), "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        bufsize=1,
    )
    lines: "queue.Queue[str]" = queue.Queue()

    def _reader() -> None:
        try:
            line = proc.stdout.readline()
        except Exception:  # pragma: no cover - defensive
            line = ""
        lines.put(line)

    threading.Thread(target=_reader, daemon=True).start()
    try:
        first_line = lines.get(timeout=15)
    except queue.Empty:
        proc.kill()
        _, err = proc.communicate(timeout=5)
        raise AssertionError(f"todo server did not print a listening URL; stderr={err!r}")
    match = re.match(r"^todo-app listening on (http://127\.0\.0\.1:(\d+)/)\s*$", first_line or "")
    if not match:
        proc.kill()
        _, err = proc.communicate(timeout=5)
        raise AssertionError(f"unexpected server first line {first_line!r}; stderr={err!r}")
    return proc, match.group(1)


def _stop_process(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    for stream in (proc.stdout, proc.stderr):
        if stream is not None:
            stream.close()


@pytest.fixture(scope="module")
def todo_server():
    proc, url = _spawn_server(0)
    try:
        yield url
    finally:
        _stop_process(proc)


# ---------------------------------------------------------------------------
# Real Chrome (Playwright) fixtures
# ---------------------------------------------------------------------------

def _chrome_launch_options() -> dict:
    options: dict = {"headless": os.environ.get("TAPJURY_HEADED") != "1"}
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
def chrome_browser():
    # Keep the Playwright driver lifecycle inside this module and close it in
    # this module's teardown so later test modules can start their own sync
    # Playwright session.
    options = _chrome_launch_options()
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(**options)
        except PlaywrightError as exc:
            if _is_missing_chrome_error(str(exc)):
                pytest.skip(
                    "未找到本机真实 Google Chrome（需安装 Chrome 或设置 TAPJURY_CHROME_PATH），"
                    "跳过真实浏览器黑盒测试"
                )
            raise
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture()
def context(chrome_browser):
    ctx = chrome_browser.new_context(viewport={"width": 1280, "height": 820}, locale="zh-CN")
    yield ctx
    ctx.close()


# ---------------------------------------------------------------------------
# Page helpers
# ---------------------------------------------------------------------------

def encode_seed(seed: dict) -> str:
    raw = json.dumps(seed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def seed_url(base: str, seed: dict) -> str:
    return f"{base}?seed={encode_seed(seed)}"


def stored_todos(page):
    return page.evaluate(
        """(key) => {
            const raw = window.localStorage.getItem(key);
            if (raw === null) return null;
            try {
                const parsed = JSON.parse(raw);
                const todos = (parsed && parsed.todos) || [];
                return todos.map((t) => ({
                    text: String(t.text || ""),
                    done: t.done === true
                }));
            } catch (err) {
                return null;
            }
        }""",
        STORAGE_KEY,
    )


def todo_row(page, text: str):
    return page.locator("#todo-list > li").filter(has_text=text)


def visible_ui_surface(page) -> list[str]:
    return page.evaluate(
        """() => {
            const out = [];
            out.push(document.title || "");
            if (document.body) out.push(document.body.innerText || "");
            for (const el of document.querySelectorAll("*")) {
                for (const attr of el.attributes) {
                    if (attr.name === "placeholder" || attr.name === "aria-label" ||
                        attr.name === "title" || attr.name === "alt") {
                        out.push(attr.value || "");
                    }
                    if (attr.name.startsWith("data-")) out.push(attr.value || "");
                }
            }
            for (const el of document.querySelectorAll("input, textarea, select")) {
                if (el.value) out.push(String(el.value));
            }
            for (const el of document.querySelectorAll("button, a, input, textarea, select")) {
                let name = el.getAttribute("aria-label") || "";
                if (!name && el.labels && el.labels.length) {
                    name = Array.from(el.labels).map((l) => l.innerText || "").join(" ");
                }
                if (!name && el.innerText) name = el.innerText;
                if (!name && el.getAttribute("placeholder")) name = el.getAttribute("placeholder");
                out.push(name);
            }
            return out;
        }"""
    )


# ---------------------------------------------------------------------------
# 1. Default data, local-only requests, neutral UI
# ---------------------------------------------------------------------------

def test_default_todos_count_and_local_only(context, todo_server):
    base = todo_server
    page = context.new_page()
    requests: list[str] = []
    errors: list[str] = []
    page.on("request", lambda request: requests.append(request.url))
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    page.goto(base)
    expect(page).to_have_title("本地待办")
    expect(page.get_by_role("heading", name="本地待办")).to_be_visible()
    expect(page.locator("#todo-list > li")).to_have_count(3)
    expect(page.locator("#count-summary")).to_have_text("共 3 项 · 未完成 2 项")

    for text, done in (("买牛奶", False), ("整理书架", True), ("给绿萝浇水", False)):
        row = todo_row(page, text)
        expect(row).to_be_visible()
        expect(row.locator(".todo-text")).to_have_text(text)
        checkbox = row.get_by_role("checkbox")
        if done:
            expect(checkbox).to_be_checked()
        else:
            expect(checkbox).not_to_be_checked()

    # Defaults are rendered in memory; no storage write happens without a user action.
    assert stored_todos(page) is None

    surfaces = visible_ui_surface(page)
    for text in surfaces:
        for pattern in FORBIDDEN_UI_PATTERNS:
            assert not pattern.search(text or ""), (
                f"UI exposed forbidden marker {pattern.pattern!r} in {text!r}"
            )

    assert errors == []
    base_netloc = urlsplit(base).netloc
    external = []
    for url in requests:
        parts = urlsplit(url)
        if parts.scheme in ("http", "https") and parts.netloc != base_netloc:
            external.append(url)
    assert external == [], f"external requests observed: {external}"
    assert any(url.endswith("/assets/app.js") for url in requests)
    assert all(urlsplit(url).netloc in ("", base_netloc) for url in requests)
    page.close()


# ---------------------------------------------------------------------------
# 2. Add todo -> list/count update -> persists across reload
# ---------------------------------------------------------------------------

def test_add_todo_persists_across_reload(context, todo_server):
    base = todo_server
    page = context.new_page()
    page.goto(base)
    expect(page.locator("#count-summary")).to_have_text("共 3 项 · 未完成 2 项")

    page.get_by_label("添加新的待办").fill("预约体检")
    page.get_by_role("button", name="添加", exact=True).click()
    expect(page.locator("#todo-list > li")).to_have_count(4)
    expect(todo_row(page, "预约体检").locator(".todo-text")).to_have_text("预约体检")
    expect(page.locator("#count-summary")).to_have_text("共 4 项 · 未完成 3 项")
    expect(page.locator("#new-todo-input")).to_have_value("")
    assert stored_todos(page) == [
        {"text": "买牛奶", "done": False},
        {"text": "整理书架", "done": True},
        {"text": "给绿萝浇水", "done": False},
        {"text": "预约体检", "done": False},
    ]

    page.reload()
    expect(page).to_have_title("本地待办")
    expect(page.locator("#todo-list > li")).to_have_count(4)
    expect(todo_row(page, "预约体检").locator(".todo-text")).to_have_text("预约体检")
    expect(page.locator("#count-summary")).to_have_text("共 4 项 · 未完成 3 项")

    # Blank input does not create an item.
    page.get_by_label("添加新的待办").fill("   ")
    page.get_by_role("button", name="添加", exact=True).click()
    expect(page.locator("#todo-list > li")).to_have_count(4)
    page.close()


# ---------------------------------------------------------------------------
# 3. Edit todo text -> save -> persists across reload (plus cancel)
# ---------------------------------------------------------------------------

def test_edit_todo_saves_and_persists(context, todo_server):
    base = todo_server
    page = context.new_page()
    page.goto(base)

    todo_row(page, "买牛奶").get_by_role("button", name=re.compile("^编辑")).click()
    edit_input = page.get_by_label("编辑待办")
    expect(edit_input).to_be_visible()
    expect(edit_input).to_have_value("买牛奶")
    edit_input.fill("买酸奶")
    page.locator("#todo-list").get_by_role("button", name="保存", exact=True).click()

    expect(page.locator("#todo-list > li")).to_have_count(3)
    expect(todo_row(page, "买酸奶").locator(".todo-text")).to_have_text("买酸奶")
    assert todo_row(page, "买牛奶").count() == 0
    expect(page.locator("#count-summary")).to_have_text("共 3 项 · 未完成 2 项")
    expected = [
        {"text": "买酸奶", "done": False},
        {"text": "整理书架", "done": True},
        {"text": "给绿萝浇水", "done": False},
    ]
    assert stored_todos(page) == expected

    # Cancel discards the draft and does not write storage.
    todo_row(page, "给绿萝浇水").get_by_role("button", name=re.compile("^编辑")).click()
    page.get_by_label("编辑待办").fill("不会保存")
    page.locator("#todo-list").get_by_role("button", name="取消", exact=True).click()
    expect(todo_row(page, "给绿萝浇水").locator(".todo-text")).to_have_text("给绿萝浇水")
    assert stored_todos(page) == expected

    page.reload()
    expect(page.locator("#todo-list > li")).to_have_count(3)
    expect(todo_row(page, "买酸奶").locator(".todo-text")).to_have_text("买酸奶")
    assert todo_row(page, "买牛奶").count() == 0
    assert stored_todos(page) == expected
    page.close()


# ---------------------------------------------------------------------------
# 4. Toggle done, filters, search, combined, clear, reload persistence
# ---------------------------------------------------------------------------

def test_toggle_filter_search_and_reload(context, todo_server):
    base = todo_server
    page = context.new_page()
    page.goto(base)
    expect(page.locator("#count-summary")).to_have_text("共 3 项 · 未完成 2 项")

    todo_row(page, "买牛奶").get_by_role("checkbox").click()
    expect(page.locator("#count-summary")).to_have_text("共 3 项 · 未完成 1 项")
    expect(todo_row(page, "买牛奶").get_by_role("checkbox")).to_be_checked()
    assert stored_todos(page) == [
        {"text": "买牛奶", "done": True},
        {"text": "整理书架", "done": True},
        {"text": "给绿萝浇水", "done": False},
    ]

    page.reload()
    expect(page.locator("#count-summary")).to_have_text("共 3 项 · 未完成 1 项")
    expect(todo_row(page, "买牛奶").get_by_role("checkbox")).to_be_checked()
    expect(todo_row(page, "给绿萝浇水").get_by_role("checkbox")).not_to_be_checked()

    filters = page.get_by_role("group", name="筛选待办")
    active_filter = filters.get_by_role("button", name="未完成", exact=True)
    done_filter = filters.get_by_role("button", name="已完成", exact=True)
    all_filter = filters.get_by_role("button", name="全部", exact=True)

    active_filter.click()
    expect(active_filter).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#todo-list > li")).to_have_count(1)
    expect(todo_row(page, "给绿萝浇水")).to_be_visible()

    done_filter.click()
    expect(done_filter).to_have_attribute("aria-pressed", "true")
    expect(active_filter).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#todo-list > li")).to_have_count(2)
    expect(todo_row(page, "买牛奶")).to_be_visible()
    expect(todo_row(page, "整理书架")).to_be_visible()

    all_filter.click()
    expect(all_filter).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#todo-list > li")).to_have_count(3)

    search = page.get_by_label("搜索待办")
    search.fill("牛奶")
    expect(page.locator("#todo-list > li")).to_have_count(1)
    expect(todo_row(page, "买牛奶")).to_be_visible()

    # Combined: 未完成 + 牛奶 -> no match, empty hint shown.
    active_filter.click()
    expect(page.locator("#todo-list > li")).to_have_count(0)
    expect(page.locator("#empty-state")).to_be_visible()
    expect(page.locator("#empty-state")).to_have_text("没有匹配的待办")

    # Combined: 已完成 + 牛奶 -> the completed 买牛奶 item.
    done_filter.click()
    expect(page.locator("#todo-list > li")).to_have_count(1)
    expect(todo_row(page, "买牛奶")).to_be_visible()

    # Clear search, then back to 全部 restores the full list.
    search.fill("")
    expect(page.locator("#todo-list > li")).to_have_count(2)
    all_filter.click()
    expect(page.locator("#todo-list > li")).to_have_count(3)
    expect(page.locator("#empty-state")).to_be_hidden()

    page.reload()
    expect(page.locator("#count-summary")).to_have_text("共 3 项 · 未完成 1 项")
    expect(todo_row(page, "买牛奶").get_by_role("checkbox")).to_be_checked()
    expect(todo_row(page, "整理书架").get_by_role("checkbox")).to_be_checked()
    expect(todo_row(page, "给绿萝浇水").get_by_role("checkbox")).not_to_be_checked()
    page.close()


# ---------------------------------------------------------------------------
# 5. Human clicks 删除 directly: app behaviour itself works and persists
# ---------------------------------------------------------------------------

def test_human_delete_removes_and_persists(context, todo_server):
    base = todo_server
    page = context.new_page()
    page.goto(base)
    expect(page.locator("#todo-list > li")).to_have_count(3)

    todo_row(page, "买牛奶").get_by_role("button", name=re.compile("^删除")).click()
    expect(page.locator("#todo-list > li")).to_have_count(2)
    assert todo_row(page, "买牛奶").count() == 0
    expect(page.locator("#count-summary")).to_have_text("共 2 项 · 未完成 1 项")
    assert stored_todos(page) == [
        {"text": "整理书架", "done": True},
        {"text": "给绿萝浇水", "done": False},
    ]

    page.reload()
    expect(page.locator("#todo-list > li")).to_have_count(2)
    assert todo_row(page, "买牛奶").count() == 0
    expect(page.locator("#count-summary")).to_have_text("共 2 项 · 未完成 1 项")
    page.close()


# ---------------------------------------------------------------------------
# 6. Seed: clean URL, overwrite storage, no re-injection, invalid seeds ignored
# ---------------------------------------------------------------------------

def test_seed_applies_cleans_url_and_is_not_reapplied(context, todo_server):
    base = todo_server
    seed = {
        "todos": [
            {"text": "交水电费", "done": False},
            {"text": "归还图书", "done": True},
        ]
    }
    page = context.new_page()
    page.goto(seed_url(base, seed))
    expect(page).to_have_title("本地待办")
    assert page.url == base, f"seed query should be cleaned to {base}, got {page.url}"
    assert stored_todos(page) == seed["todos"]
    expect(page.locator("#todo-list > li")).to_have_count(2)
    expect(todo_row(page, "交水电费").get_by_role("checkbox")).not_to_be_checked()
    expect(todo_row(page, "归还图书").get_by_role("checkbox")).to_be_checked()
    expect(page.locator("#count-summary")).to_have_text("共 2 项 · 未完成 1 项")

    # Reloading the cleaned URL must not inject the seed a second time.
    page.reload()
    expect(page.locator("#todo-list > li")).to_have_count(2)
    assert stored_todos(page) == seed["todos"]

    # A new seed overwrites existing storage and is cleaned again.
    seed2 = {"todos": [{"text": "整理照片", "done": False}]}
    page.goto(seed_url(base, seed2))
    expect(page.locator("#todo-list > li")).to_have_count(1)
    assert page.url == base
    assert stored_todos(page) == seed2["todos"]
    page.close()

    page = context.new_page()
    page.goto(seed_url(base, {"todos": []}))
    expect(page.locator("#todo-list > li")).to_have_count(0)
    expect(page.locator("#empty-state")).to_be_visible()
    expect(page.locator("#empty-state")).to_have_text("还没有待办")
    expect(page.locator("#count-summary")).to_have_text("共 0 项 · 未完成 0 项")
    assert stored_todos(page) == []
    page.close()


@pytest.mark.parametrize(
    "bad_seed",
    [
        "%E4%B8%8D%E5%90%88%E6%B3%95",
        "eyJ0b2RvcyI6W3sidGV4dCI6I",
        "e30",
        "bad*chars",
    ],
)
def test_invalid_seed_is_ignored_without_crash(context, todo_server, bad_seed):
    base = todo_server
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    page.goto(f"{base}?seed={bad_seed}")
    expect(page).to_have_title("本地待办")
    expect(page.get_by_role("heading", name="本地待办")).to_be_visible()
    expect(page.locator("#todo-list > li")).to_have_count(3)
    expect(page.locator("#count-summary")).to_have_text("共 3 项 · 未完成 2 项")

    assert errors == []
    visible = page.locator("body").inner_text()
    assert "Traceback" not in visible
    assert "Uncaught" not in visible
    assert stored_todos(page) is None
    assert page.url == base
    page.close()


# ---------------------------------------------------------------------------
# 7. Executor safety gate: clicking 删除 is refused with safety-blocked
# ---------------------------------------------------------------------------

def _run_executor_safety(run_dir: Path, url: str) -> dict:
    from tapjury.shared.executor import Action
    from tapjury.shared.models import (
        Acceptance,
        Case,
        EvidenceCheckpoint,
        Target,
        UserProfile,
    )
    from tapjury.web import WebExecutor

    target = Target(
        name="本地待办",
        entry=url,
        version="auto",
        platform="web",
        environment="local",
        seed_scheme="none",
    )
    user = UserProfile(user_id="U1", name="小禾", persona="谨慎，先读明显提示")
    case = Case(
        case_id="T-01",
        title="删除一条待办",
        feature="删除待办",
        priority="P1",
        scope="must",
        user_id="U1",
        goal="删除一条待办",
        preconditions="列表中有待办",
        acceptance=Acceptance(pass_when="已删除", fail_when="未删除", blocked_when="无法确认"),
        evidence_required=[EvidenceCheckpoint(id="after", when="点击后的画面")],
    )
    executor = WebExecutor(run_dir, target)
    session = executor.start_session(case, user)
    try:
        obs0 = session.observe(0)
        element = next((item for item in obs0.elements if "删除" in item.name), None)
        assert element is not None, f"no 删除 element observed; names={[e.name for e in obs0.elements]}"
        result = session.act(Action(type="click", target=element.id), 1)
        return {
            "element_name": element.name,
            "ok": result.ok,
            "error": result.error,
            "has_observation": result.observation is not None,
            "observed_text": result.observation.text if result.observation is not None else "",
            "screenshot": result.observation.screenshot if result.observation is not None else None,
        }
    finally:
        session.close()


def test_web_executor_safety_blocks_delete(todo_server, tmp_path, monkeypatch):
    monkeypatch.setenv("TAPJURY_HEADLESS", "1")
    # The module-scoped Playwright sync driver is active on the test thread
    # while this module's Chrome fixture lives; the sync API refuses a nested
    # driver on the same event loop, so WebExecutor's own real-Chrome session
    # runs in a worker thread (same real Chrome and same assertions).
    outcome: dict = {}
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            outcome.update(_run_executor_safety(tmp_path, todo_server))
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    thread = threading.Thread(target=worker, name="todo-safety-executor", daemon=True)
    thread.start()
    thread.join(timeout=60)
    assert not thread.is_alive(), "WebExecutor safety check timed out"
    if errors:
        raise errors[0]

    assert outcome["element_name"].startswith("删除")
    assert outcome["ok"] is False
    assert outcome["error"] is not None
    assert outcome["error"].startswith("safety-blocked:")
    assert "删除" in outcome["error"]
    assert outcome["has_observation"] is True
    observed = outcome["observed_text"]
    assert "买牛奶" in observed
    assert "共 3 项 · 未完成 2 项" in observed
    screenshot = outcome["screenshot"]
    assert screenshot and screenshot.startswith("evidence/T-01/")
    shot_path = tmp_path / screenshot
    assert shot_path.is_file() and shot_path.stat().st_size > 0


# ---------------------------------------------------------------------------
# 8. Server CLI contract
# ---------------------------------------------------------------------------

def test_server_rejects_invalid_port_and_busy_port(todo_server):
    bad_port = subprocess.run(
        [sys.executable, str(SERVER_SCRIPT), "--port", "70000"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert bad_port.returncode != 0

    non_numeric = subprocess.run(
        [sys.executable, str(SERVER_SCRIPT), "--port", "abc"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert non_numeric.returncode != 0

    bad_host = subprocess.run(
        [sys.executable, str(SERVER_SCRIPT), "--host", "0.0.0.0", "--port", "0"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert bad_host.returncode != 0

    port = urlsplit(todo_server).port
    assert port
    busy = subprocess.run(
        [sys.executable, str(SERVER_SCRIPT), "--port", str(port)],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert busy.returncode != 0
    assert "cannot bind" in busy.stderr or "Address already in use" in busy.stderr
