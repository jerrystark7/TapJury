"""Real-Chrome black-box tests for the local notes sample app.

These tests are independent of ``tapjury.web`` / ``tapjury.core``: they drive
the installed Google Chrome directly through the Playwright sync API and
assert only visible behaviour (plus the browser's own localStorage, read back
through the real page). Only ``tapjury.shared.models.Plan`` is imported to
validate the plan files.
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

from tapjury.shared.models import Plan

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = REPO_ROOT / "samples" / "notes-app"
SERVER_SCRIPT = APP_DIR / "server.py"
PLAN_GOOD = APP_DIR / "plans" / "plan.good.json"
PLAN_BUGGY = APP_DIR / "plans" / "plan.buggy.json"
JOURNEYS_MD = REPO_ROOT / "docs" / "product" / "journeys.md"

STORAGE_KEY = "local-notes-v1"

FORBIDDEN_UI_PATTERNS = [
    re.compile(r"buggy", re.IGNORECASE),
    re.compile(r"good", re.IGNORECASE),
    re.compile(r"fixed", re.IGNORECASE),
    re.compile(r"缺陷"),
    re.compile(r"故障"),
    re.compile(r"测试版"),
    re.compile(r"演示"),
    re.compile(r"样机"),
    re.compile(r"version", re.IGNORECASE),
    re.compile(r"版本\s*[ABC]", re.IGNORECASE),
]


# ---------------------------------------------------------------------------
# Server subprocess helpers
# ---------------------------------------------------------------------------

def _spawn_server(mode: str, port: int = 0) -> tuple[subprocess.Popen, str]:
    proc = subprocess.Popen(
        [sys.executable, str(SERVER_SCRIPT), "--mode", mode, "--port", str(port)],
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
        raise AssertionError(f"server ({mode}) did not print a listening URL; stderr={err!r}")
    match = re.match(r"^notes-app listening on (http://127\.0\.0\.1:(\d+)/)\s*$", first_line or "")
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
def servers():
    started: dict[str, subprocess.Popen] = {}
    urls: dict[str, str] = {}
    try:
        for mode in ("good", "buggy", "fixed"):
            proc, url = _spawn_server(mode)
            started[mode] = proc
            urls[mode] = url
        yield urls
    finally:
        for proc in started.values():
            _stop_process(proc)


@pytest.fixture(scope="module")
def plan_users() -> dict[str, dict]:
    plan = Plan.load(PLAN_GOOD)
    return {user.user_id: user.seed for user in plan.users}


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
    # Keep the Playwright driver lifecycle inside this module: when the module's
    # tests finish, browser.close() and sync_playwright()'s exit run, so later
    # modules (e.g. tests/web) can start their own sync Playwright session.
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


def notes_from_seed(seed: dict) -> list[dict]:
    return [
        {"title": str(item.get("title", "")), "body": str(item.get("body", ""))}
        for item in seed.get("notes", [])
    ]


def open_seeded(context, base: str, seed: dict):
    page = context.new_page()
    page.goto(seed_url(base, seed))
    expect(page).to_have_title("本地笔记")
    return page


def stored_notes(page) -> list[dict]:
    return page.evaluate(
        """(key) => {
            const raw = window.localStorage.getItem(key);
            if (!raw) return [];
            const parsed = JSON.parse(raw);
            const notes = (parsed && parsed.notes) || [];
            return notes.map((n) => ({ title: String(n.title || ""), body: String(n.body || "") }));
        }""",
        STORAGE_KEY,
    )


def note_item(page, title: str):
    return page.locator("#note-list").get_by_role("button", name=re.compile(re.escape(title)))


def click_save(page) -> None:
    page.get_by_role("button", name="保存", exact=True).click()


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
                if (el.labels && el.labels.length) {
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
# 1. Seed behaviour
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("user_id", ["U1", "U2", "U3", "U4"])
def test_seed_sets_storage_cleans_url_and_is_not_reapplied(context, servers, plan_users, user_id):
    base = servers["good"]
    seed = plan_users[user_id]
    expected = notes_from_seed(seed)

    page = open_seeded(context, base, seed)
    assert page.url == base, f"seed query string should be cleaned to {base}, got {page.url}"
    assert stored_notes(page) == expected
    expect(page.locator("#note-list li")).to_have_count(len(expected))
    for item in expected:
        expect(note_item(page, item["title"])).to_be_visible()
    if expected:
        assert page.locator("#note-body").input_value() == expected[0]["body"]
    else:
        expect(page.locator("#list-empty")).to_be_visible()

    # Reloading the cleaned URL must not inject the seed a second time.
    page.reload()
    expect(page).to_have_title("本地笔记")
    assert page.url == base
    assert stored_notes(page) == expected
    expect(page.locator("#note-list li")).to_have_count(len(expected))
    page.close()


def test_seed_overwrites_existing_storage(context, servers, plan_users):
    base = servers["good"]
    page = open_seeded(context, base, plan_users["U2"])
    assert len(stored_notes(page)) == 2

    page.goto(seed_url(base, plan_users["U3"]))
    expect(page.locator("#note-list li")).to_have_count(1)
    assert page.url == base
    assert stored_notes(page) == [{"title": "读书会", "body": "周六在东门集合"}]

    page.reload()
    expect(page.locator("#note-list li")).to_have_count(1)
    assert stored_notes(page) == [{"title": "读书会", "body": "周六在东门集合"}]
    page.close()


@pytest.mark.parametrize(
    "bad_seed",
    [
        "%E4%B8%8D%E5%90%88%E6%B3%95",
        "eyJub3RlcyI6W3sidGl0bGUiOiL",
        "e30",
        "bad*chars",
    ],
)
def test_invalid_seed_does_not_crash(context, servers, bad_seed):
    base = servers["good"]
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(f"{base}?seed={bad_seed}")
    expect(page).to_have_title("本地笔记")
    expect(page.get_by_role("heading", name="本地笔记")).to_be_visible()
    expect(page.get_by_role("button", name="新建笔记", exact=True)).to_be_visible()
    expect(page.locator("#save-button")).to_be_visible()
    assert errors == []
    visible = page.locator("body").inner_text()
    assert "Traceback" not in visible
    assert "Uncaught" not in visible
    assert stored_notes(page) == []
    expect(page.locator("#note-list li")).to_have_count(0)
    assert page.url == base
    page.close()


# ---------------------------------------------------------------------------
# 2. good (A) / fixed (C) persistence: N-01 / N-02 / N-03
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", ["good", "fixed"])
def test_n01_create_save_reread_and_reopen(context, servers, plan_users, mode):
    base = servers[mode]
    body_text = "带钥匙、雨伞和水杯。"
    page = open_seeded(context, base, plan_users["U1"])
    expect(page.locator("#list-empty")).to_be_visible()
    expect(note_item(page, "出门清单")).to_have_count(0)

    page.get_by_role("button", name="新建笔记", exact=True).click()
    expect(page.locator("#note-title")).to_have_value("")
    expect(page.locator("#note-body")).to_have_value("")
    page.get_by_label("标题").fill("出门清单")
    page.get_by_label("正文").fill(body_text)
    expect(page.locator("#save-status")).to_have_text("未保存")

    click_save(page)
    expect(page.locator("#save-status")).to_have_text("已保存")
    expect(page.locator("#note-title")).to_have_value("出门清单")
    expect(page.locator("#note-body")).to_have_value(body_text)
    expect(note_item(page, "出门清单")).to_be_visible()
    expect(note_item(page, "出门清单")).to_contain_text("带钥匙、雨伞和水杯")
    expect(page.locator("#save-status")).to_have_text("已保存")

    # Re-enter the same note from the list and re-read title, body and punctuation.
    page.get_by_role("button", name="新建笔记", exact=True).click()
    expect(page.locator("#note-body")).to_have_value("")
    note_item(page, "出门清单").click()
    expect(page.locator("#note-title")).to_have_value("出门清单")
    expect(page.locator("#note-body")).to_have_value(body_text)
    expect(page.locator("#save-status")).to_have_text("")

    # Close the page and reopen the entry in the same browser context.
    page.close()
    page2 = context.new_page()
    page2.goto(base)
    expect(page2).to_have_title("本地笔记")
    expect(note_item(page2, "出门清单")).to_be_visible()
    note_item(page2, "出门清单").click()
    expect(page2.locator("#note-title")).to_have_value("出门清单")
    expect(page2.locator("#note-body")).to_have_value(body_text)
    assert stored_notes(page2) == [{"title": "出门清单", "body": body_text}]
    page2.close()


@pytest.mark.parametrize("mode", ["good", "fixed"])
def test_n02_rapid_edits_switch_and_reopen(context, servers, plan_users, mode):
    base = servers[mode]
    page = open_seeded(context, base, plan_users["U2"])
    expect(page.locator("#note-title")).to_have_value("行程")
    expect(page.locator("#note-body")).to_have_value("周五去西湖")

    body = page.get_by_label("正文")
    body.fill("周六去西湖")
    click_save(page)
    expect(page.locator("#save-status")).to_have_text("已保存")
    body.fill("周六去灵隐")
    click_save(page)
    expect(page.locator("#save-status")).to_have_text("已保存")
    expect(page.locator("#note-body")).to_have_value("周六去灵隐")
    expect(note_item(page, "行程")).to_contain_text("周六去灵隐")

    note_item(page, "采购").click()
    expect(page.locator("#note-title")).to_have_value("采购")
    expect(page.locator("#note-body")).to_have_value("茶叶")
    expect(page.locator("#save-status")).to_have_text("")

    note_item(page, "行程").click()
    expect(page.locator("#note-title")).to_have_value("行程")
    value = page.locator("#note-body").input_value()
    assert "周六" in value and "灵隐" in value
    assert "周五" not in value and "西湖" not in value

    page.close()
    page2 = context.new_page()
    page2.goto(base)
    expect(page2.locator("#note-title")).to_have_value("行程")
    expect(page2.locator("#note-body")).to_have_value("周六去灵隐")
    note_item(page2, "采购").click()
    expect(page2.locator("#note-body")).to_have_value("茶叶")
    assert stored_notes(page2) == [
        {"title": "行程", "body": "周六去灵隐"},
        {"title": "采购", "body": "茶叶"},
    ]
    page2.close()


@pytest.mark.parametrize("mode", ["good", "fixed"])
def test_reopen_keeps_latest_n03(context, servers, plan_users, mode):
    base = servers[mode]
    page = open_seeded(context, base, plan_users["U3"])
    expect(page.locator("#note-title")).to_have_value("读书会")
    expect(page.locator("#note-body")).to_have_value("周六在东门集合")

    page.get_by_label("正文").fill("周六在北门集合")
    click_save(page)
    expect(page.locator("#save-status")).to_have_text("已保存")
    expect(page.locator("#note-body")).to_have_value("周六在北门集合")
    expect(note_item(page, "读书会")).to_contain_text("北门")
    assert page.url == base

    # Reload on the cleaned URL keeps the saved edit (seed is not re-applied).
    page.reload()
    expect(page.locator("#note-body")).to_have_value("周六在北门集合")

    # Close the page and reopen the entry in the same context.
    page.close()
    page2 = context.new_page()
    page2.goto(base)
    expect(page2).to_have_title("本地笔记")
    expect(page2.locator("#note-title")).to_have_value("读书会")
    expect(page2.locator("#note-body")).to_have_value("周六在北门集合")
    assert stored_notes(page2) == [{"title": "读书会", "body": "周六在北门集合"}]
    page2.close()


def test_only_save_button_persists_no_autosave(context, servers, plan_users):
    base = servers["good"]
    page = open_seeded(context, base, plan_users["U3"])
    expect(page.locator("#note-body")).to_have_value("周六在东门集合")

    page.get_by_label("正文").fill("周六在北门集合")
    expect(page.locator("#save-status")).to_have_text("未保存")
    page.get_by_label("搜索笔记").click()
    page.get_by_label("搜索笔记").fill("读书会")
    page.get_by_label("搜索笔记").fill("")
    assert stored_notes(page) == [{"title": "读书会", "body": "周六在东门集合"}]

    page.reload()
    expect(page.locator("#note-body")).to_have_value("周六在东门集合")
    expect(page.locator("#save-status")).to_have_text("")

    page.get_by_label("正文").fill("周六在北门集合")
    click_save(page)
    expect(page.locator("#save-status")).to_have_text("已保存")
    assert stored_notes(page) == [{"title": "读书会", "body": "周六在北门集合"}]
    page.close()


def test_save_status_persists_until_edit_or_switch(context, servers, plan_users):
    base = servers["good"]
    page = open_seeded(context, base, plan_users["U2"])
    page.get_by_label("正文").fill("周六去西湖")
    click_save(page)
    expect(page.locator("#save-status")).to_have_text("已保存")

    search = page.get_by_label("搜索笔记")
    search.fill("茶叶")
    expect(page.locator("#save-status")).to_have_text("已保存")
    search.fill("")
    expect(page.locator("#save-status")).to_have_text("已保存")

    page.get_by_label("正文").fill("周六去灵隐")
    expect(page.locator("#save-status")).to_have_text("未保存")

    note_item(page, "采购").click()
    expect(page.locator("#note-title")).to_have_value("采购")
    expect(page.locator("#save-status")).to_have_text("")
    page.close()


# ---------------------------------------------------------------------------
# 3. buggy (B) behaviour
# ---------------------------------------------------------------------------

def test_buggy_n03_shows_saved_but_reopen_reads_old_content(context, servers, plan_users):
    base = servers["buggy"]
    seed = plan_users["U3"]
    page = open_seeded(context, base, seed)
    expect(page.locator("#note-title")).to_have_value("读书会")
    expect(page.locator("#note-body")).to_have_value("周六在东门集合")

    page.get_by_label("正文").fill("周六在北门集合")
    click_save(page)
    expect(page.locator("#save-status")).to_have_text("已保存")
    expect(page.locator("#note-body")).to_have_value("周六在北门集合")
    expect(note_item(page, "读书会")).to_contain_text("北门")
    # Repeated save clicks must not persist the new content either.
    click_save(page)
    expect(page.locator("#save-status")).to_have_text("已保存")

    page.close()
    page2 = context.new_page()
    page2.goto(base)
    expect(page2.locator("#note-title")).to_have_value("读书会")
    expect(page2.locator("#note-body")).to_have_value("周六在东门集合")
    assert "北门" not in page2.locator("#note-body").input_value()
    assert stored_notes(page2) == notes_from_seed(seed)

    # A second edit-save-reopen cycle in the same identity behaves the same.
    page2.get_by_label("正文").fill("周六在北门集合")
    click_save(page2)
    expect(page2.locator("#save-status")).to_have_text("已保存")
    click_save(page2)
    page2.close()

    page3 = context.new_page()
    page3.goto(base)
    expect(page3.locator("#note-body")).to_have_value("周六在东门集合")
    assert stored_notes(page3) == notes_from_seed(seed)
    page3.close()


def test_buggy_in_page_edits_and_switch_show_latest(context, servers, plan_users):
    base = servers["buggy"]
    page = open_seeded(context, base, plan_users["U2"])
    expect(page.locator("#note-body")).to_have_value("周五去西湖")

    body = page.get_by_label("正文")
    body.fill("周六去西湖")
    click_save(page)
    expect(page.locator("#save-status")).to_have_text("已保存")
    body.fill("周六去灵隐")
    click_save(page)
    expect(page.locator("#save-status")).to_have_text("已保存")

    note_item(page, "采购").click()
    expect(page.locator("#note-body")).to_have_value("茶叶")
    note_item(page, "行程").click()
    expect(page.locator("#note-body")).to_have_value("周六去灵隐")
    expect(note_item(page, "行程")).to_contain_text("周六去灵隐")
    # In-page state is current; storage for the existing note was never updated.
    assert stored_notes(page)[0] == {"title": "行程", "body": "周五去西湖"}
    page.close()


def test_buggy_new_note_persists_across_reopen(context, servers, plan_users):
    base = servers["buggy"]
    page = open_seeded(context, base, plan_users["U1"])
    page.get_by_role("button", name="新建笔记", exact=True).click()
    page.get_by_label("标题").fill("出门清单")
    page.get_by_label("正文").fill("带钥匙、雨伞和水杯。")
    click_save(page)
    expect(page.locator("#save-status")).to_have_text("已保存")
    page.close()

    page2 = context.new_page()
    page2.goto(base)
    expect(note_item(page2, "出门清单")).to_be_visible()
    note_item(page2, "出门清单").click()
    expect(page2.locator("#note-title")).to_have_value("出门清单")
    expect(page2.locator("#note-body")).to_have_value("带钥匙、雨伞和水杯。")
    assert stored_notes(page2) == [{"title": "出门清单", "body": "带钥匙、雨伞和水杯。"}]
    page2.close()


def test_buggy_preset_seed_survives_reopen(context, servers, plan_users):
    base = servers["buggy"]
    seed = plan_users["U2"]
    page = open_seeded(context, base, seed)
    page.close()

    page2 = context.new_page()
    page2.goto(base)
    expect(page2.locator("#note-title")).to_have_value("行程")
    expect(page2.locator("#note-body")).to_have_value("周五去西湖")
    note_item(page2, "采购").click()
    expect(page2.locator("#note-body")).to_have_value("茶叶")
    assert stored_notes(page2) == notes_from_seed(seed)
    page2.close()


# ---------------------------------------------------------------------------
# 4. Hidden mode / UI parity / local-only requests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", ["good", "buggy", "fixed"])
def test_ui_does_not_expose_mode_and_requests_stay_local(context, servers, plan_users, mode):
    base = servers[mode]
    page = context.new_page()
    requests: list[str] = []
    errors: list[str] = []
    page.on("request", lambda request: requests.append(request.url))
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    page.goto(seed_url(base, plan_users["U3"]))
    expect(page).to_have_title("本地笔记")
    expect(page.locator("#note-body")).to_have_value("周六在东门集合")

    surfaces = visible_ui_surface(page)
    page.get_by_label("正文").fill("周六在北门集合")
    click_save(page)
    expect(page.locator("#save-status")).to_have_text("已保存")
    surfaces.extend(visible_ui_surface(page))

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
    assert all(
        urlsplit(url).netloc in ("", base_netloc) for url in requests
    ), f"unexpected request origins: {requests}"
    page.close()


def test_three_modes_share_same_visible_ui(context, servers, plan_users):
    surfaces: dict[str, str] = {}
    for mode in ("good", "buggy", "fixed"):
        page = context.new_page()
        page.goto(seed_url(servers[mode], plan_users["U3"]))
        expect(page.locator("#note-body")).to_have_value("周六在东门集合")
        surfaces[mode] = page.locator("body").inner_text()
        page.close()
    assert surfaces["good"] == surfaces["buggy"] == surfaces["fixed"]


# ---------------------------------------------------------------------------
# 5. E-01 search on preset data
# ---------------------------------------------------------------------------

def test_e01_search_filters_to_blue_umbrella_record(context, servers, plan_users):
    base = servers["good"]
    seed = plan_users["U4"]
    notes = notes_from_seed(seed)
    assert len(notes) == 3
    matches = [note for note in notes if "蓝伞" in note["title"] or "蓝伞" in note["body"]]
    assert len(matches) == 1, "exactly one preset record must mention 蓝伞"
    assert "玄关鞋柜上层" in matches[0]["body"]

    page = open_seeded(context, base, seed)
    expect(page.locator("#note-list li")).to_have_count(3)

    search = page.get_by_label("搜索笔记")
    search.fill("蓝伞")
    expect(page.locator("#note-list li")).to_have_count(1)
    expect(note_item(page, matches[0]["title"])).to_be_visible()
    for note in notes:
        if note is not matches[0]:
            expect(note_item(page, note["title"])).to_have_count(0)

    note_item(page, matches[0]["title"]).click()
    expect(page.locator("#note-title")).to_have_value(matches[0]["title"])
    expect(page.locator("#note-body")).to_have_value(matches[0]["body"])
    body_value = page.locator("#note-body").input_value()
    assert "蓝伞" in body_value
    assert "玄关鞋柜上层" in body_value

    search.fill("")
    expect(page.locator("#note-list li")).to_have_count(3)
    page.close()


# ---------------------------------------------------------------------------
# 6. Plan files
# ---------------------------------------------------------------------------

def _parse_journeys_tables() -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    text = JOURNEYS_MD.read_text(encoding="utf-8")
    goals: dict[str, str] = {}
    acceptance: dict[str, dict[str, str]] = {}
    section: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("### "):
            if "自然语言目标" in line:
                section = "goals"
            elif "独立验收判据" in line:
                section = "acceptance"
            else:
                section = None
            continue
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if not cells or cells[0] == "编号" or set(cells[0]) <= {"-", " "}:
            continue
        if section == "goals" and len(cells) == 2:
            goals[cells[0]] = cells[1]
        elif section == "acceptance" and len(cells) == 4:
            acceptance[cells[0]] = {
                "pass_when": cells[1],
                "fail_when": cells[2],
                "blocked_when": cells[3],
            }
    return goals, acceptance


def test_plan_files_are_valid_consistent_and_neutral():
    good = Plan.load(PLAN_GOOD)
    buggy = Plan.load(PLAN_BUGGY)
    goals, acceptance = _parse_journeys_tables()
    assert set(goals) == {"N-01", "N-02", "N-03", "E-01"}
    assert set(acceptance) == {"N-01", "N-02", "N-03", "E-01"}

    expected_titles = {
        "N-01": "创建、保存、再次阅读中文笔记",
        "N-02": "快速连续编辑并切换笔记",
        "N-03": "修改后关闭并重开应用",
        "E-01": "从多条笔记中找回资料",
    }
    expected_meta = {
        "N-01": ("U1", "P1", "must"),
        "N-02": ("U2", "P0", "must"),
        "N-03": ("U3", "P0", "must"),
        "E-01": ("U4", "P2", "explore"),
    }
    required_checkpoints = {
        "N-01": {"initial_state", "save_feedback", "reread_view"},
        "N-02": {"initial_state", "second_edit", "switch_to_purchase", "return_to_trip"},
        "N-03": {"initial_state", "save_feedback", "reopen_view"},
        "E-01": {"initial_state", "found_record"},
    }

    for plan, version in ((good, "A"), (buggy, "B")):
        assert plan.schema_version == 1
        target = plan.target
        assert target is not None
        assert target.name == "本地笔记"
        assert target.entry == "http://127.0.0.1:8765/"
        assert target.version == version
        assert target.platform == "web"
        assert target.environment == "local"
        assert target.seed_scheme == "url-query-b64json"
        assert plan.safety.to_dict() == {
            "environment": "local",
            "allow_irreversible": False,
            "allow_remote": False,
            "redact": [],
        }

        assert [user.user_id for user in plan.users] == ["U1", "U2", "U3", "U4"]
        u1, u2, u3, u4 = plan.users
        assert u1.name == "新手"
        assert u1.persona == "谨慎，先读提示，偏好明显入口，完成后会回看"
        assert u1.seed == {"notes": []}
        assert u2.name == "高频用户"
        assert u2.persona == "熟练、节奏快，连改几处，不等每次提示消失就换任务"
        assert u2.seed == {
            "notes": [
                {"title": "行程", "body": "周五去西湖"},
                {"title": "采购", "body": "茶叶"},
            ]
        }
        assert u3.name == "回访者"
        assert u3.persona == "信任保存反馈，办完事就离开，下次从应用入口回来"
        assert u3.seed == {"notes": [{"title": "读书会", "body": "周六在东门集合"}]}
        assert u4.name == "谨慎的回访者"
        assert "谨慎" in u4.persona and "查找" in u4.persona and "核对" in u4.persona
        assert u4.seed is not None
        u4_notes = u4.seed["notes"]
        assert len(u4_notes) == 3
        blue_matches = [
            note for note in u4_notes if "蓝伞" in note["title"] or "蓝伞" in note["body"]
        ]
        assert len(blue_matches) == 1
        assert "玄关鞋柜上层" in blue_matches[0]["body"]

        assert [case.case_id for case in plan.cases] == ["N-01", "N-02", "N-03", "E-01"]
        for case in plan.cases:
            assert (case.user_id, case.priority, case.scope) == expected_meta[case.case_id]
            assert case.title == expected_titles[case.case_id]
            assert case.feature == expected_titles[case.case_id]
            assert case.goal == goals[case.case_id], f"{case.case_id} goal must match journeys.md verbatim"
            assert case.acceptance.to_dict() == acceptance[case.case_id]
            for field in ("pass_when", "fail_when", "blocked_when"):
                value = getattr(case.acceptance, field)
                assert value
                assert value not in case.goal
                assert value not in case.preconditions
            checkpoints = case.evidence_required
            assert checkpoints
            ids = [checkpoint.id for checkpoint in checkpoints]
            assert len(ids) == len(set(ids))
            assert all(checkpoint.id and checkpoint.when for checkpoint in checkpoints)
            assert required_checkpoints[case.case_id] <= set(ids)

    assert good.case("N-01").preconditions == "个人测试空间可写，无同名笔记"
    assert good.case("N-02").preconditions == "自己的《行程》写着“周五去西湖”，《采购》写着“茶叶”"
    assert (
        good.case("N-03").preconditions
        == "自己的《读书会》只有一条，正文为“周六在东门集合”，允许关闭并重新进入"
    )
    assert good.case("E-01").preconditions == "已确认存在查找功能，三份测试资料中仅一份含“蓝伞”"

    # The two plans differ only in plan_id and target.version.
    good_dict = good.to_dict()
    buggy_dict = buggy.to_dict()
    assert good_dict["plan_id"] and buggy_dict["plan_id"]
    assert good_dict["plan_id"] != buggy_dict["plan_id"]
    good_cmp = json.loads(json.dumps(good_dict, ensure_ascii=False))
    buggy_cmp = json.loads(json.dumps(buggy_dict, ensure_ascii=False))
    good_cmp.pop("plan_id")
    buggy_cmp.pop("plan_id")
    good_cmp["target"].pop("version")
    buggy_cmp["target"].pop("version")
    assert good_cmp == buggy_cmp

    # Target and operator-visible fields carry no defect labels or real personal data.
    forbidden_markers = ["buggy", "good", "fixed", "缺陷", "故障", "测试版", "演示", "样机", "版本"]
    visible_strings: list[str] = []
    for plan in (good, buggy):
        assert plan.target is not None
        visible_strings.extend([plan.target.name, plan.target.notes])
        for user in plan.users:
            visible_strings.extend([user.name, user.persona])
            if user.seed is not None:
                visible_strings.append(json.dumps(user.seed, ensure_ascii=False))
        for case in plan.cases:
            visible_strings.extend([case.title, case.feature, case.goal, case.preconditions])
            for checkpoint in case.evidence_required:
                visible_strings.extend([checkpoint.id, checkpoint.when])
            visible_strings.extend(case.acceptance.to_dict().values())
    for value in visible_strings:
        for marker in forbidden_markers:
            assert marker not in value, f"forbidden marker {marker!r} in plan text {value!r}"
        assert "/Users/" not in value
        assert "@" not in value

    # Plan files are UTF-8 JSON with non-escaped Chinese and two-space indentation.
    for path in (PLAN_GOOD, PLAN_BUGGY):
        text = path.read_text(encoding="utf-8")
        assert "\\u" not in text
        assert text.endswith("\n")
        assert '\n  "schema_version": 1,' in text
        assert '"本地笔记"' in text


# ---------------------------------------------------------------------------
# 7. Server CLI contract
# ---------------------------------------------------------------------------

def test_server_rejects_invalid_mode_and_busy_port(servers):
    bad_mode = subprocess.run(
        [sys.executable, str(SERVER_SCRIPT), "--mode", "nope", "--port", "0"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert bad_mode.returncode != 0

    port = urlsplit(servers["good"]).port
    assert port
    busy = subprocess.run(
        [sys.executable, str(SERVER_SCRIPT), "--mode", "good", "--port", str(port)],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert busy.returncode != 0
    assert "cannot bind" in busy.stderr or "Address already in use" in busy.stderr
