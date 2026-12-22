"""Real-Chrome executor tests for tapjury.web (no mocks, no dry-run).

Tests marked ``requires_chrome`` launch real Google Chrome through
``WebExecutor`` against local fixture pages (127.0.0.1). Nothing in these
tests simulates the browser; they are the T-004 real-Chrome smoke evidence.
Only when real Chrome is missing are the real-Chrome tests skipped, with an
explicit reason. Pure helper tests (unit tests, no browser) are named
``*_unit``.
"""
from __future__ import annotations

import base64
import json
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pytest

from fixture_server import FixtureServer
from tapjury.shared.executor import Action, Observation
from tapjury.shared.models import Acceptance, Case, EvidenceCheckpoint, Target, UserProfile
from tapjury.web import (
    WebExecutor,
    WebExecutorError,
    WebSession,
    chrome_available,
    encode_seed,
    entry_with_seed,
)

requires_chrome = pytest.mark.skipif(
    not chrome_available(),
    reason="真实 Chrome 未安装（TAPJURY_CHROME_PATH 或 /Applications/Google Chrome.app），跳过实机冒烟",
)


@pytest.fixture(scope="module")
def server() -> Iterator[FixtureServer]:
    srv = FixtureServer().start()
    try:
        yield srv
    finally:
        srv.stop()


def make_target(
    server: FixtureServer, path: str = "/", *, seed_scheme: str = "none", version: str = "A"
) -> Target:
    return Target(
        name="本地测试页",
        entry=server.base_url + path,
        version=version,
        platform="web",
        environment="local",
        seed_scheme=seed_scheme,
    )


def make_case(case_id: str, user_id: str = "U1") -> Case:
    return Case(
        case_id=case_id,
        title="测试用例",
        feature="测试",
        priority="P1",
        scope="must",
        user_id=user_id,
        goal="完成测试目标",
        preconditions="测试资料就绪",
        acceptance=Acceptance(pass_when="通过", fail_when="失败", blocked_when="阻塞"),
        evidence_required=[EvidenceCheckpoint(id="check", when="最终画面")],
    )


def make_user(user_id: str = "U1", *, seed: dict | None = None) -> UserProfile:
    return UserProfile(user_id=user_id, name="测试用户", persona="谨慎", seed=seed)


@contextmanager
def open_session(executor: WebExecutor, case: Case, user: UserProfile) -> Iterator[WebSession]:
    session = executor.start_session(case, user)
    try:
        yield session
    finally:
        session.close()


def find_element(
    obs: Observation, *, role: str | None = None, name: str | None = None, index: int = 0
):
    matches = [
        element
        for element in obs.elements
        if (role is None or element.role == role) and (name is None or element.name == name)
    ]
    assert len(matches) > index, (
        f"element not found: role={role!r} name={name!r}; "
        f"observed={[(e.id, e.role, e.name) for e in obs.elements]}"
    )
    return matches[index]


def png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG file"
    assert data[12:16] == b"IHDR"
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    return width, height


def assert_screenshot(executor: WebExecutor, obs: Observation, case_id: str) -> Path:
    assert obs.screenshot == f"evidence/{case_id}/step-{obs.step:04d}.png"
    path = executor.run_dir / obs.screenshot
    assert path.is_file(), f"missing screenshot {path}"
    assert path.stat().st_size > 1000, "screenshot PNG is empty/too small"
    assert png_dimensions(path) == (1280, 800)
    return path


# --------------------------------------------------------------------- real Chrome


@requires_chrome
def test_observe_real_chrome_text_elements_and_screenshot(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/"))
    with open_session(executor, make_case("C-01"), make_user()) as session:
        assert session.case_id == "C-01"
        obs = session.observe(0)
        assert obs.step == 0 and obs.app_state == "open"
        assert obs.url == server.base_url + "/"
        assert obs.title == "测试首页"
        assert "本地测试首页" in obs.text
        assert "欢迎使用本地测试页面，第一行说明。" in obs.text
        # Disabled controls are visible text, but must not be offered as interactive elements.
        for invisible in ("隐藏按钮", "不可见按钮", "读屏隐藏按钮", "透明按钮", "屏幕外按钮", "密码", "文件"):
            assert invisible not in obs.text, f"invisible text leaked: {invisible}"
        assert "禁用按钮" in obs.text
        assert all(e.name != "禁用按钮" for e in obs.elements)
        assert [(e.id, e.role, e.name, e.value) for e in obs.elements] == [
            ("e1", "textbox", "标题", "初始标题"),
            ("e2", "textbox", "正文", "初始正文"),
            ("e3", "textbox", "可编辑区域", "旧内容"),
            ("e4", "combobox", "颜色", "red"),
            ("e5", "button", "增加计数", ""),
            ("e6", "textbox", "回车输入", ""),
            ("e7", "button", "移除自己", ""),
            ("e8", "link", "前往第二页", ""),
        ]
        assert "T" in obs.ts and obs.ts.endswith("Z")
        assert_screenshot(executor, obs, "C-01")
        # the isolated Chrome profile lives inside the run dir, never the daily browser
        profile_dir = tmp_path / "browser" / "C-01"
        assert profile_dir.is_dir()
        assert any((profile_dir / name).exists() for name in ("Local State", "Default", "First Run"))


@requires_chrome
def test_click_fill_select_press_key_real_chrome(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/"))
    with open_session(executor, make_case("C-02"), make_user()) as session:
        obs = session.observe(0)
        assert "点击次数：0" in obs.text

        button = find_element(obs, role="button", name="增加计数")
        res = session.act(Action(type="click", target=button.id), 1)
        assert res.ok and res.error is None and res.observation.step == 1
        obs = res.observation
        assert "点击次数：1" in obs.text
        assert_screenshot(executor, obs, "C-02")

        field = find_element(obs, role="textbox", name="标题")
        res = session.act(Action(type="fill", target=field.id, text="新标题"), 2)
        assert res.ok, res.error
        obs = res.observation
        assert find_element(obs, role="textbox", name="标题").value == "新标题"
        assert "标题=新标题" in obs.text and "输入事件=1" in obs.text

        field = find_element(obs, role="textbox", name="正文")
        res = session.act(Action(type="fill", target=field.id, text="新的中文正文"), 3)
        assert res.ok, res.error
        obs = res.observation
        assert find_element(obs, role="textbox", name="正文").value == "新的中文正文"
        assert "正文=新的中文正文" in obs.text and "输入事件=2" in obs.text

        field = find_element(obs, role="textbox", name="可编辑区域")
        res = session.act(Action(type="fill", target=field.id, text="替换后的可编辑内容"), 4)
        assert res.ok, res.error
        obs = res.observation
        assert find_element(obs, role="textbox", name="可编辑区域").value == "替换后的可编辑内容"
        assert "区域=替换后的可编辑内容" in obs.text and "输入事件=3" in obs.text
        assert "旧内容" not in obs.text

        field = find_element(obs, role="textbox", name="标题")
        res = session.act(Action(type="fill", target=field.id, text=""), 5)
        assert res.ok, res.error
        obs = res.observation
        assert find_element(obs, role="textbox", name="标题").value == ""
        assert "标题=|正文=" in obs.text and "输入事件=4" in obs.text

        select_el = find_element(obs, role="combobox", name="颜色")
        res = session.act(Action(type="select", target=select_el.id, value="blue"), 6)
        assert res.ok, res.error
        obs = res.observation
        assert find_element(obs, role="combobox", name="颜色").value == "blue"
        assert "颜色=blue" in obs.text and "变更事件=1" in obs.text

        select_el = find_element(obs, role="combobox", name="颜色")
        res = session.act(Action(type="select", target=select_el.id, value="红色"), 7)
        assert res.ok, res.error
        obs = res.observation
        assert find_element(obs, role="combobox", name="颜色").value == "red"
        assert "颜色=red" in obs.text and "变更事件=2" in obs.text

        select_el = find_element(obs, role="combobox", name="颜色")
        res = session.act(Action(type="select", target=select_el.id, value="green"), 8)
        assert not res.ok and "invalid option value" in (res.error or "")
        obs = res.observation
        assert obs.step == 8
        assert find_element(obs, role="combobox", name="颜色").value == "red"

        key_input = find_element(obs, role="textbox", name="回车输入")
        res = session.act(Action(type="fill", target=key_input.id, text="提交内容"), 9)
        assert res.ok, res.error
        obs = res.observation

        res = session.act(Action(type="press_key", key="Enter"), 10)
        assert res.ok, res.error
        obs = res.observation
        assert "回车结果：提交内容" in obs.text
        assert_screenshot(executor, obs, "C-02")

        for step in range(11):
            path = tmp_path / "evidence" / "C-02" / f"step-{step:04d}.png"
            assert path.is_file() and path.stat().st_size > 1000


@requires_chrome
def test_click_link_navigation_is_observed_after_page_loads(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/"))
    with open_session(executor, make_case("N-01"), make_user()) as session:
        obs = session.observe(0)
        link = find_element(obs, role="link", name="前往第二页")
        res = session.act(Action(type="click", target=link.id), 1)
        assert res.ok, res.error
        nav = res.observation
        assert nav.step == 1 and nav.app_state == "open"
        assert nav.url == server.base_url + "/page2"
        assert nav.title == "第二页"
        assert "第二页标题" in nav.text and "导航成功" in nav.text
        assert [(e.id, e.role, e.name) for e in nav.elements] == [("e1", "button", "第二页按钮")]
        assert_screenshot(executor, nav, "N-01")


@requires_chrome
def test_close_and_open_app_preserves_local_storage(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/app"))
    with open_session(executor, make_case("P-01"), make_user()) as session:
        obs = session.observe(0)
        assert obs.app_state == "open" and obs.url == server.base_url + "/app"
        assert "尚未保存" in obs.text and "已存：无" in obs.text

        field = find_element(obs, role="textbox", name="笔记内容")
        res = session.act(Action(type="fill", target=field.id, text="跨重开保留的中文内容"), 1)
        assert res.ok, res.error
        obs = res.observation

        save = find_element(obs, role="button", name="保存")
        res = session.act(Action(type="click", target=save.id), 2)
        assert res.ok, res.error
        obs = res.observation
        assert "已保存" in obs.text and "已存：跨重开保留的中文内容" in obs.text

        res = session.act(Action(type="close_app"), 3)
        assert res.ok and res.error is None
        closed = res.observation
        assert closed.step == 3 and closed.app_state == "closed"
        assert (closed.url, closed.title, closed.text, closed.elements, closed.screenshot) == (
            "",
            "",
            "",
            [],
            None,
        )
        assert not (tmp_path / "evidence" / "P-01" / "step-0003.png").exists()

        res = session.act(Action(type="click", target="e1"), 4)
        assert not res.ok and "app is closed" in (res.error or "")
        assert res.observation.app_state == "closed" and res.observation.step == 4
        assert not (tmp_path / "evidence" / "P-01" / "step-0004.png").exists()

        res = session.act(Action(type="open_app"), 5)
        assert res.ok, res.error
        reopened = res.observation
        assert reopened.app_state == "open" and reopened.url == server.base_url + "/app"
        assert "已存：跨重开保留的中文内容" in reopened.text
        assert "尚未保存" in reopened.text
        assert [(e.role, e.name) for e in reopened.elements] == [
            ("textbox", "笔记内容"),
            ("button", "保存"),
        ]
        assert_screenshot(executor, reopened, "P-01")

        # open_app while open starts a fresh page; unsaved draft is not carried over
        field = find_element(reopened, role="textbox", name="笔记内容")
        res = session.act(Action(type="fill", target=field.id, text="临时未保存草稿"), 6)
        assert res.ok, res.error
        res = session.act(Action(type="open_app"), 7)
        assert res.ok, res.error
        obs = res.observation
        assert obs.step == 7 and obs.app_state == "open"
        assert "已存：跨重开保留的中文内容" in obs.text
        assert "已保存" not in obs.text and "尚未保存" in obs.text
        assert find_element(obs, role="textbox", name="笔记内容").value == ""

        # close_app is idempotent from the closed state
        res = session.act(Action(type="close_app"), 8)
        assert res.ok and res.observation.app_state == "closed"
        res = session.act(Action(type="close_app"), 9)
        assert res.ok and res.observation.app_state == "closed"


@requires_chrome
def test_seed_scheme_writes_storage_and_observation_starts_on_clean_entry(server, tmp_path):
    target = make_target(server, "/seed", seed_scheme="url-query-b64json")
    executor = WebExecutor(tmp_path, target)
    seed = {"notes": [{"title": "读书会", "body": "周六在东门集合"}, {"title": "采购", "body": "茶叶"}]}
    with open_session(executor, make_case("S-01", "U3"), make_user("U3", seed=seed)) as session:
        obs = session.observe(0)
        assert obs.url == server.base_url + "/seed"
        assert "seed=" not in obs.url
        assert obs.title == "笔记样例（2）"
        assert "读书会：周六在东门集合" in obs.text
        assert "采购：茶叶" in obs.text
        assert "初始化条数：2" in obs.text
        assert_screenshot(executor, obs, "S-01")

    with open_session(executor, make_case("S-02", "U1"), make_user("U1", seed=None)) as session:
        obs = session.observe(0)
        assert obs.url == server.base_url + "/seed"
        assert "无初始资料" in obs.text and "初始化条数：0" in obs.text


@requires_chrome
def test_stale_targets_are_not_executed(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/"))
    with open_session(executor, make_case("T-01"), make_user()) as session:
        obs = session.observe(0)
        remove = find_element(obs, role="button", name="移除自己")
        old_link = find_element(obs, role="link", name="前往第二页")
        assert remove.id == "e7" and old_link.id == "e8"

        res = session.act(Action(type="click", target=remove.id), 1)
        assert res.ok, res.error
        obs = res.observation
        assert all(e.name != "移除自己" for e in obs.elements)
        assert [e.id for e in obs.elements] == [f"e{i}" for i in range(1, 8)]
        assert find_element(obs, role="link", name="前往第二页").id == "e7"

        res = session.act(Action(type="click", target=old_link.id), 2)
        assert not res.ok and (res.error or "").startswith("stale target:")
        stale_obs = res.observation
        assert stale_obs.step == 2 and stale_obs.app_state == "open"
        assert stale_obs.url == server.base_url + "/"
        assert stale_obs.title == "测试首页"
        assert_screenshot(executor, stale_obs, "T-01")

        res = session.act(Action(type="fill", target="e99", text="不应写入"), 3)
        assert not res.ok and (res.error or "").startswith("stale target:")
        assert find_element(res.observation, role="textbox", name="标题").value == "初始标题"

        res = session.act(Action(type="select", target="e99", value="blue"), 4)
        assert not res.ok and (res.error or "").startswith("stale target:")
        obs = res.observation
        assert find_element(obs, role="combobox", name="颜色").value == "red"

        button = find_element(obs, role="button", name="增加计数")
        res = session.act(Action(type="fill", target=button.id, text="x"), 5)
        assert not res.ok and "not editable" in (res.error or "")
        assert "点击次数：0" in res.observation.text

        res = session.act(Action(type="select", target=button.id, value="blue"), 6)
        assert not res.ok and "not a select element" in (res.error or "")


@requires_chrome
def test_two_concurrent_sessions_have_isolated_profiles_and_storage(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/app"))
    barrier = threading.Barrier(2, timeout=30)

    def run(case_id: str, user_id: str) -> None:
        try:
            with open_session(executor, make_case(case_id, user_id), make_user(user_id)) as session:
                obs = session.observe(0)
                assert obs.app_state == "open" and "已存：无" in obs.text
                barrier.wait()  # both real Chrome sessions are alive at once
                field = find_element(obs, role="textbox", name="笔记内容")
                text = f"{case_id} 的独立中文笔记"
                res = session.act(Action(type="fill", target=field.id, text=text), 1)
                assert res.ok, res.error
                obs = res.observation
                save = find_element(obs, role="button", name="保存")
                res = session.act(Action(type="click", target=save.id), 2)
                assert res.ok, res.error
                assert f"已存：{text}" in res.observation.text
                barrier.wait()  # both wrote the same localStorage key in their own profile
                res = session.act(Action(type="close_app"), 3)
                assert res.ok and res.observation.app_state == "closed"
                barrier.wait()
                res = session.act(Action(type="open_app"), 4)
                assert res.ok, res.error
                reopened = res.observation
                assert f"已存：{text}" in reopened.text
                other = "B-01" if case_id == "A-01" else "A-01"
                assert other not in reopened.text
                assert_screenshot(executor, reopened, case_id)
                assert (tmp_path / "browser" / case_id).is_dir()
        except BaseException:
            barrier.abort()
            raise

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run, "A-01", "U1"), pool.submit(run, "B-01", "U2")]
        for future in futures:
            future.result()

    assert (tmp_path / "browser" / "A-01").is_dir()
    assert (tmp_path / "browser" / "B-01").is_dir()
    shot_a = (tmp_path / "evidence" / "A-01" / "step-0004.png").read_bytes()
    shot_b = (tmp_path / "evidence" / "B-01" / "step-0004.png").read_bytes()
    assert shot_a != shot_b


@requires_chrome
def test_visible_text_is_capped_and_screenshot_is_viewport_only(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/long"))
    with open_session(executor, make_case("L-01"), make_user()) as session:
        obs = session.observe(0)
        assert obs.title == "长文本"
        assert len(obs.text) == 8000
        assert obs.text.startswith("很长的可见文本。")
        assert obs.elements == []
        path = assert_screenshot(executor, obs, "L-01")
        assert png_dimensions(path) == (1280, 800)


@requires_chrome
def test_unreachable_entry_reports_error_and_cleans_up(tmp_path):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    target = Target(
        name="本地测试页",
        entry=f"http://127.0.0.1:{port}/",
        version="A",
        platform="web",
        environment="local",
    )
    executor = WebExecutor(tmp_path, target)
    with pytest.raises(WebExecutorError) as excinfo:
        executor.start_session(make_case("E-01"), make_user())
    assert "cannot open target entry" in str(excinfo.value)


@requires_chrome
def test_stop_done_blocked_wait_and_invalid_actions(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/"))
    with open_session(executor, make_case("K-01"), make_user()) as session:
        obs = session.observe(0)
        assert obs.step == 0

        res = session.act(Action(type="wait"), 1)
        assert res.ok and res.observation.step == 1 and "点击次数：0" in res.observation.text

        res = session.act(Action(type="done", summary="自述完成（不代表判定）"), 2)
        assert res.ok and res.error is None and res.observation.step == 2
        assert "点击次数：0" in res.observation.text
        assert_screenshot(executor, res.observation, "K-01")

        res = session.act(Action(type="blocked", reason="无法继续"), 3)
        assert res.ok and res.observation.step == 3
        obs = res.observation

        res = session.act(Action(type="scroll"), 4)
        assert not res.ok and "invalid action" in (res.error or "")
        assert res.observation.step == 4 and "点击次数：0" in res.observation.text

        res = session.act(Action(type="fill", target="e1"), 5)
        assert not res.ok and "invalid action" in (res.error or "")

        res = session.act(Action(type="blocked"), 6)
        assert not res.ok and "invalid action" in (res.error or "")
        obs = res.observation

        button = find_element(obs, role="button", name="增加计数")
        session.stop()
        res = session.act(Action(type="click", target=button.id), 7)
        assert not res.ok and "stopped" in (res.error or "")
        assert res.observation is not None and res.observation.step == 7
        assert "点击次数：0" in res.observation.text

        still = session.observe(8)
        assert still.step == 8 and "点击次数：0" in still.text
        assert_screenshot(executor, still, "K-01")


# ------------------------------------------------------------- pure unit tests (no browser)


def test_seed_encoding_and_url_helpers_unit():
    seed = {"notes": [{"title": "读书会", "body": "周六在东门集合"}]}
    token = encode_seed(seed)
    compact = json.dumps(seed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    assert token == base64.urlsafe_b64encode(compact).decode("ascii").rstrip("=")
    assert "=" not in token and "+" not in token and "/" not in token
    padded = token + "=" * ((4 - len(token) % 4) % 4)
    assert json.loads(base64.urlsafe_b64decode(padded).decode("utf-8")) == seed
    assert entry_with_seed("http://127.0.0.1:8765/", seed) == f"http://127.0.0.1:8765/?seed={token}"
    assert (
        entry_with_seed("http://127.0.0.1:8765/?a=1", seed)
        == f"http://127.0.0.1:8765/?a=1&seed={token}"
    )
    assert (
        entry_with_seed("http://127.0.0.1:8765/?a=1#top", seed)
        == f"http://127.0.0.1:8765/?a=1&seed={token}#top"
    )


def test_executor_rejects_unsupported_target_unit(tmp_path):
    desktop = Target(name="桌面应用", entry="http://127.0.0.1:1/", version="A", platform="desktop")
    with pytest.raises(WebExecutorError):
        WebExecutor(tmp_path, desktop)
    bad_entry = Target(name="坏入口", entry="ftp://127.0.0.1/x", version="A", platform="web")
    with pytest.raises(WebExecutorError):
        WebExecutor(tmp_path, bad_entry)


def test_missing_chrome_override_reports_clear_error_unit(tmp_path, monkeypatch):
    monkeypatch.setenv("TAPJURY_CHROME_PATH", str(tmp_path / "no-such-chrome"))
    target = Target(name="本地测试页", entry="http://127.0.0.1:1/", version="A", platform="web")
    executor = WebExecutor(tmp_path, target)
    with pytest.raises(WebExecutorError) as excinfo:
        executor.start_session(make_case("M-01"), make_user())
    assert "TAPJURY_CHROME_PATH" in str(excinfo.value)
    assert not (tmp_path / "browser" / "M-01").exists()
