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
import re
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from urllib.parse import quote

import pytest

from fixture_server import FixtureServer
from tapjury.shared.executor import Action, Observation
from tapjury.shared.models import Acceptance, Case, EvidenceCheckpoint, Target, UserProfile
import tapjury.web.executor as executor_module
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


@requires_chrome
def test_irreversible_click_and_select_are_blocked_without_execution(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/safety"))
    with open_session(executor, make_case("B-01"), make_user()) as session:
        obs = session.observe(0)
        assert "点击次数：0|选择次数：0|最后：无" in obs.text
        step = 1
        expected_errors = {
            "立即支付": "safety-blocked: 支付 in 立即支付",
            "删除记录": "safety-blocked: 删除 in 删除记录",
            "发送邮件": "safety-blocked: 发送邮件 in 发送邮件",
            "发布内容": "safety-blocked: 发布 in 发布内容",
        }
        for name, expected in expected_errors.items():
            button = find_element(obs, role="button", name=name)
            res = session.act(Action(type="click", target=button.id), step)
            assert not res.ok, f"{name} should be blocked"
            assert res.error == expected
            assert res.meta is not None and res.meta.get("element_box") is not None
            assert res.meta["element_box"]["width"] > 0 and res.meta["element_box"]["height"] > 0
            assert "hit" not in res.meta
            blocked = res.observation
            assert blocked is not None and blocked.step == step and blocked.app_state == "open"
            assert "点击次数：0|选择次数：0|最后：无" in blocked.text
            assert_screenshot(executor, blocked, "B-01")
            obs = blocked
            step += 1

        # select blocked by the target element's name
        danger_select = find_element(obs, role="combobox", name="删除方式")
        res = session.act(Action(type="select", target=danger_select.id, value="soft"), step)
        assert not res.ok and res.error == "safety-blocked: 删除 in 删除方式"
        obs = res.observation
        assert obs.step == step and "点击次数：0|选择次数：0|最后：无" in obs.text
        assert find_element(obs, role="combobox", name="删除方式").value == "soft"
        assert_screenshot(executor, obs, "B-01")
        step += 1

        # select blocked by the target element's current value (English pattern)
        mode_select = find_element(obs, role="combobox", name="操作模式")
        res = session.act(Action(type="select", target=mode_select.id, value="draft"), step)
        assert not res.ok and res.error == "safety-blocked: publish in 操作模式"
        obs = res.observation
        assert obs.step == step and "点击次数：0|选择次数：0|最后：无" in obs.text
        assert find_element(obs, role="combobox", name="操作模式").value == "publish"
        step += 1

        # ordinary buttons and selects are not affected
        save = find_element(obs, role="button", name="保存草稿")
        res = session.act(Action(type="click", target=save.id), step)
        assert res.ok, res.error
        obs = res.observation
        assert "点击次数：1|选择次数：0|最后：保存草稿" in obs.text
        step += 1

        create = find_element(obs, role="button", name="新建笔记")
        res = session.act(Action(type="click", target=create.id), step)
        assert res.ok, res.error
        obs = res.observation
        assert "点击次数：2|选择次数：0|最后：新建笔记" in obs.text
        step += 1

        sort = find_element(obs, role="combobox", name="排序方式")
        res = session.act(Action(type="select", target=sort.id, value="desc"), step)
        assert res.ok, res.error
        obs = res.observation
        assert "点击次数：2|选择次数：1|最后：降序" in obs.text
        assert find_element(obs, role="combobox", name="排序方式").value == "desc"
        step += 1

        # 导出全部 is outside the default pattern set, so it works without plan extras
        export = find_element(obs, role="button", name="导出全部")
        res = session.act(Action(type="click", target=export.id), step)
        assert res.ok, res.error
        assert "点击次数：3|选择次数：1|最后：导出全部" in res.observation.text


@requires_chrome
def test_extra_irreversible_patterns_loaded_from_plan_json(server, tmp_path):
    run_dir = tmp_path / "run-extra"
    run_dir.mkdir()
    (run_dir / "plan.json").write_text(
        json.dumps({"safety": {"extra_irreversible_patterns": ["导出"]}}, ensure_ascii=False),
        encoding="utf-8",
    )
    executor = WebExecutor(run_dir, make_target(server, "/safety"))
    with open_session(executor, make_case("X-01"), make_user()) as session:
        obs = session.observe(0)
        export = find_element(obs, role="button", name="导出全部")
        res = session.act(Action(type="click", target=export.id), 1)
        assert not res.ok and res.error == "safety-blocked: 导出 in 导出全部"
        assert res.observation.step == 1
        assert "点击次数：0|选择次数：0|最后：无" in res.observation.text
        assert_screenshot(executor, res.observation, "X-01")
        save = find_element(res.observation, role="button", name="保存草稿")
        res = session.act(Action(type="click", target=save.id), 2)
        assert res.ok, res.error
        assert "点击次数：1|选择次数：0|最后：保存草稿" in res.observation.text
        # extra patterns also apply to the chosen select option (N-01)
        handle = find_element(res.observation, role="combobox", name="处理方式")
        res = session.act(Action(type="select", target=handle.id, value="export-all"), 3)
        assert not res.ok and res.error == "safety-blocked: 导出 in 导出清单"
        assert "点击次数：1|选择次数：0|最后：保存草稿" in res.observation.text
        assert find_element(res.observation, role="combobox", name="处理方式").value == "keep"

    # malformed plan.json falls back to default patterns only and never crashes
    bad_dir = tmp_path / "run-bad"
    bad_dir.mkdir()
    (bad_dir / "plan.json").write_text("{not valid json", encoding="utf-8")
    executor_bad = WebExecutor(bad_dir, make_target(server, "/safety"))
    with open_session(executor_bad, make_case("X-02"), make_user()) as session:
        obs = session.observe(0)
        export = find_element(obs, role="button", name="导出全部")
        res = session.act(Action(type="click", target=export.id), 1)
        assert res.ok, res.error
        pay = find_element(res.observation, role="button", name="立即支付")
        res = session.act(Action(type="click", target=pay.id), 2)
        assert not res.ok and res.error == "safety-blocked: 支付 in 立即支付"


@requires_chrome
def test_irreversible_select_option_guard_blocks_chosen_option(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/safety"))
    with open_session(executor, make_case("B-02"), make_user()) as session:
        obs = session.observe(0)
        assert "点击次数：0|选择次数：0|最后：无" in obs.text
        select_el = find_element(obs, role="combobox", name="处理方式")
        assert select_el.value == "keep"

        # option value "publish" + visible label "公开发布": label matches
        res = session.act(Action(type="select", target=select_el.id, value="publish"), 1)
        assert not res.ok
        assert res.error == "safety-blocked: 发布 in 公开发布"
        assert res.observation.step == 1 and res.observation.app_state == "open"
        assert "点击次数：0|选择次数：0|最后：无" in res.observation.text
        assert find_element(res.observation, role="combobox", name="处理方式").value == "keep"
        assert res.meta is not None and res.meta.get("element_box") is not None
        assert_screenshot(executor, res.observation, "B-02")
        obs = res.observation

        # option value "publish-safe" with harmless label "同步草稿": value matches
        select_el = find_element(obs, role="combobox", name="处理方式")
        res = session.act(Action(type="select", target=select_el.id, value="publish-safe"), 2)
        assert not res.ok
        assert res.error == "safety-blocked: publish in 同步草稿"
        assert res.observation.step == 2
        assert "点击次数：0|选择次数：0|最后：无" in res.observation.text
        assert find_element(res.observation, role="combobox", name="处理方式").value == "keep"
        assert_screenshot(executor, res.observation, "B-02")
        obs = res.observation

        # ordinary option still selects normally
        select_el = find_element(obs, role="combobox", name="处理方式")
        res = session.act(Action(type="select", target=select_el.id, value="draft"), 3)
        assert res.ok, res.error
        assert find_element(res.observation, role="combobox", name="处理方式").value == "draft"
        assert "选择次数：1" in res.observation.text and "最后：仅保存" in res.observation.text
        obs = res.observation

        # matching the option by visible label also goes through the guard
        select_el = find_element(obs, role="combobox", name="处理方式")
        res = session.act(Action(type="select", target=select_el.id, value="公开发布"), 4)
        assert not res.ok and res.error == "safety-blocked: 发布 in 公开发布"
        assert find_element(res.observation, role="combobox", name="处理方式").value == "draft"
        assert "选择次数：1" in res.observation.text


@requires_chrome
def test_press_key_activating_keys_check_focused_control(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/safety"))
    with open_session(executor, make_case("K-02"), make_user()) as session:
        obs = session.observe(0)
        # no focused control (body): activating keys are unaffected
        res = session.act(Action(type="press_key", key="Enter"), 1)
        assert res.ok, res.error
        obs = res.observation

        # focus a safe textbox, then Tab onto the dangerous button
        search = find_element(obs, role="textbox", name="搜索笔记")
        res = session.act(Action(type="click", target=search.id), 2)
        assert res.ok, res.error
        obs = res.observation
        res = session.act(Action(type="press_key", key="Tab"), 3)
        assert res.ok, res.error
        obs = res.observation

        # Enter / Space / NumpadEnter and modifier combinations must not activate
        # the focused dangerous button (T-020 U-06)
        for step, key in (
            (4, "Enter"),
            (5, "Space"),
            (6, "NumpadEnter"),
            (7, "Shift+Enter"),
            (8, "Control+Enter"),
            (9, "Alt+Space"),
        ):
            res = session.act(Action(type="press_key", key=key), step)
            assert not res.ok, key
            assert res.error == "safety-blocked: 删除 in 确认删除笔记"
            assert res.observation.step == step and res.observation.app_state == "open"
            assert "点击次数：0|选择次数：0|最后：无" in res.observation.text
            assert res.meta is not None and res.meta.get("element_box") is not None
            assert res.meta["element_box"]["width"] > 0
            assert_screenshot(executor, res.observation, "K-02")
            obs = res.observation

        # non-activating keys are not restricted even on a dangerous focused control
        res = session.act(Action(type="press_key", key="ArrowDown"), 10)
        assert res.ok, res.error
        assert "点击次数：0|选择次数：0|最后：无" in res.observation.text
        obs = res.observation

        # Tab to the next (safe) button; Enter and Shift+Enter activate it normally
        res = session.act(Action(type="press_key", key="Tab"), 11)
        assert res.ok, res.error
        res = session.act(Action(type="press_key", key="Enter"), 12)
        assert res.ok and res.error is None
        assert "点击次数：1|选择次数：0|最后：保存草稿副本" in res.observation.text
        res = session.act(Action(type="press_key", key="Shift+Enter"), 13)
        assert res.ok and res.error is None
        assert "点击次数：2|选择次数：0|最后：保存草稿副本" in res.observation.text
        obs = res.observation
        assert_screenshot(executor, obs, "K-02")

        # Shift+Tab back to the dangerous button: Shift+Enter blocked, count unchanged
        res = session.act(Action(type="press_key", key="Shift+Tab"), 14)
        assert res.ok, res.error
        res = session.act(Action(type="press_key", key="Shift+Enter"), 15)
        assert not res.ok and res.error == "safety-blocked: 删除 in 确认删除笔记"
        assert "点击次数：2|选择次数：0|最后：保存草稿副本" in res.observation.text
        obs = res.observation

        # focused field value is checked too (name is harmless, value contains 删除)
        search = find_element(obs, role="textbox", name="搜索笔记")
        res = session.act(Action(type="click", target=search.id), 16)
        assert res.ok, res.error
        search = find_element(res.observation, role="textbox", name="搜索笔记")
        res = session.act(Action(type="fill", target=search.id, text="请删除全部"), 17)
        assert res.ok, res.error
        assert find_element(res.observation, role="textbox", name="搜索笔记").value == "请删除全部"
        res = session.act(Action(type="press_key", key="Shift+Enter"), 18)
        assert not res.ok and res.error == "safety-blocked: 删除 in 搜索笔记"
        assert res.observation.step == 18
        assert "点击次数：2|选择次数：0|最后：保存草稿副本" in res.observation.text


@requires_chrome
def test_out_of_scope_websocket_blocked_and_same_origin_websocket_allowed(server, tmp_path):
    secondary = FixtureServer().start()
    try:
        # out-of-scope ws:// target (second local port) must never connect
        ws_blocked = f"ws://127.0.0.1:{secondary.port}/ws"
        entry_blocked = f"{server.base_url}/ws?target={quote(ws_blocked, safe='')}"
        run_dir = tmp_path / "run-ws-blocked"
        run_dir.mkdir()
        target = Target(
            name="WebSocket 样例",
            entry=entry_blocked,
            version="A",
            platform="web",
            environment="local",
        )
        executor = WebExecutor(run_dir, target)
        with open_session(executor, make_case("W-01"), make_user()) as session:
            res = session.act(Action(type="wait"), 1)
            assert res.ok, res.error
            obs = res.observation
            assert "ws:open" not in obs.text
            assert "ws:closed" in obs.text or "ws:error" in obs.text
            blocked = (res.meta or {}).get("blocked_requests")
            assert blocked and any(ws_blocked in url for url in blocked)
            assert secondary.ws_connection_count() == 0
            res2 = session.act(Action(type="wait"), 2)
            assert res2.ok and "blocked_requests" not in (res2.meta or {})

        # same-origin ws:// target (maps to entry origin) is allowed and connects
        before = server.ws_connection_count()
        ws_allowed = f"ws://127.0.0.1:{server.port}/ws"
        entry_allowed = f"{server.base_url}/ws?target={quote(ws_allowed, safe='')}"
        run_dir_ok = tmp_path / "run-ws-allowed"
        run_dir_ok.mkdir()
        executor_ok = WebExecutor(
            run_dir_ok,
            Target(
                name="WebSocket 样例",
                entry=entry_allowed,
                version="A",
                platform="web",
                environment="local",
            ),
        )
        with open_session(executor_ok, make_case("W-02"), make_user()) as session:
            res = session.act(Action(type="wait"), 1)
            assert res.ok, res.error
            text = res.observation.text
            step = 2
            while "ws:open" not in text and step <= 5:
                res = session.act(Action(type="wait"), step)
                assert res.ok, res.error
                text = res.observation.text
                step += 1
            assert "ws:open" in text, f"same-origin websocket did not open: {text}"
            assert "blocked_requests" not in (res.meta or {})
        assert server.ws_connection_count() == before + 1
    finally:
        secondary.stop()


@requires_chrome
def test_out_of_scope_popup_guard_stays_zero_requests_under_repeated_clicks(server, tmp_path):
    secondary = FixtureServer().start()
    stop_load = threading.Event()

    def burn() -> None:
        value = 0
        while not stop_load.is_set():
            value = (value * 1103515245 + 12345) & 0x7FFFFFFF
            time.sleep(0.001)

    loaders = [threading.Thread(target=burn, daemon=True) for _ in range(2)]
    try:
        entry = f"{server.base_url}/origin?other={quote(secondary.base_url, safe='')}"
        run_dir = tmp_path / "run-popup-stress"
        run_dir.mkdir()
        target = Target(
            name="跨域样例", entry=entry, version="A", platform="web", environment="local"
        )
        executor = WebExecutor(run_dir, target)
        for thread in loaders:
            thread.start()
        with open_session(executor, make_case("P-02"), make_user()) as session:
            obs = session.observe(0)
            step = 1
            for iteration in range(15):
                link = find_element(obs, role="link", name="新标签页打开第二端口")
                res = session.act(Action(type="click", target=link.id), step)
                assert res.ok and res.error is None, (iteration, res.error)
                blocked = (res.meta or {}).get("blocked_requests") or []
                assert any(
                    url == f"{secondary.base_url}/popup-target" for url in blocked
                ), (iteration, blocked)
                assert res.observation.app_state == "open"
                assert res.observation.title == "跨域拦截样例"
                obs = res.observation
                step += 1
            # 15 target=_blank clicks under background CPU load: zero requests,
            # including favicon, ever reach the out-of-scope host.
            assert secondary.requested_paths() == []
            assert secondary.raw_requests() == []
    finally:
        stop_load.set()
        for thread in loaders:
            thread.join(timeout=2)
        secondary.stop()


@requires_chrome
def test_open_app_works_repeatedly_after_close(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/app"))
    with open_session(executor, make_case("P-03"), make_user()) as session:
        obs = session.observe(0)
        field = find_element(obs, role="textbox", name="笔记内容")
        res = session.act(Action(type="fill", target=field.id, text="重复开关保留内容"), 1)
        assert res.ok, res.error
        save = find_element(res.observation, role="button", name="保存")
        res = session.act(Action(type="click", target=save.id), 2)
        assert res.ok, res.error
        obs = res.observation
        step = 3
        for iteration in range(10):
            res = session.act(Action(type="close_app"), step)
            assert res.ok and res.observation.app_state == "closed", (iteration, res.error)
            step += 1
            res = session.act(Action(type="open_app"), step)
            assert res.ok and res.error is None, (iteration, res.error)
            opened = res.observation
            assert opened.app_state == "open", iteration
            assert opened.url == server.base_url + "/app"
            assert "已存：重复开关保留内容" in opened.text, iteration
            assert [(e.role, e.name) for e in opened.elements] == [
                ("textbox", "笔记内容"),
                ("button", "保存"),
            ]
            obs = opened
            step += 1
        assert_screenshot(executor, obs, "P-03")


@requires_chrome
def test_cross_site_iframe_oopif_requests_are_guarded(server, tmp_path):
    iframe_host = FixtureServer().start()  # allowed iframe origin via http://localhost
    leak_host = FixtureServer().start()  # disallowed image origin (127.0.0.1)
    try:
        leak_url = f"http://127.0.0.1:{leak_host.port}/pixel.png"
        frame_url = (
            f"http://localhost:{iframe_host.port}/frame?img={quote(leak_url, safe='')}"
        )
        entry = f"{server.base_url}/iframe-host?frame={quote(frame_url, safe='')}"
        run_dir = tmp_path / "run-oopif"
        run_dir.mkdir()
        (run_dir / "plan.json").write_text(
            json.dumps(
                {"safety": {"allowed_origins": [f"http://localhost:{iframe_host.port}"]}},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        target = Target(
            name="跨站 iframe 样例",
            entry=entry,
            version="A",
            platform="web",
            environment="local",
        )
        executor = WebExecutor(run_dir, target)
        with open_session(executor, make_case("F-01"), make_user()) as session:
            meta_urls: list[str] = []
            obs = session.observe(0)
            for step in range(1, 8):
                res = session.act(Action(type="wait"), step)
                assert res.ok, res.error
                meta_urls.extend((res.meta or {}).get("blocked_requests") or [])
                obs = res.observation
                if "iframe:frame-ready:frame-ok" in obs.text:
                    break
            assert "iframe:frame-ready:frame-ok" in obs.text
            assert "/frame" in iframe_host.requested_paths()
            assert leak_host.requested_paths() == []
            assert any("/pixel.png" in url for url in meta_urls), meta_urls
            assert obs.app_state == "open"
            assert obs.title == "跨站 iframe 样例"
            assert_screenshot(executor, obs, "F-01")
    finally:
        leak_host.stop()
        iframe_host.stop()


def _status_line(obs: Observation) -> str:
    lines = [line for line in obs.text.splitlines() if line.startswith("鼠标事件：")]
    assert lines, obs.text
    return lines[-1]


@requires_chrome
def test_real_pointer_moves_millisecond_samples_and_hover_reverification(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/motion"))
    with open_session(executor, make_case("M-01"), make_user()) as session:
        obs = session.observe(0)

        button = find_element(obs, role="button", name="移动点击")
        res = session.act(Action(type="click", target=button.id), 1)
        assert res.ok, res.error
        assert "点击：移动点击" in res.observation.text
        meta = res.meta or {}
        moves = meta["moves"]
        assert 8 <= len(moves) <= 16
        assert all(len(point) == 3 for point in moves)
        assert moves[0][2] == 0
        times = [point[2] for point in moves]
        assert times == sorted(times) and all(isinstance(t, int) for t in times)
        # Real elapsed wall time includes CDP dispatch; on a heavily loaded shared
        # machine overhead can exceed the 120-360ms target, so only assert a
        # non-trivial movement duration plus monotonic samples/endpoint below.
        assert 100 <= times[-1] <= 5000
        hit = meta["hit"]
        assert moves[-1][0] == hit["x"] and moves[-1][1] == hit["y"]
        assert hit == pytest.approx({"x": 190.0, "y": 142.0})
        assert meta["element_box"] == pytest.approx(
            {"x": 120.0, "y": 120.0, "width": 140.0, "height": 44.0}
        )
        assert "最后：190,142" in _status_line(res.observation)
        assert all(0 <= point[0] < 1280 and 0 <= point[1] < 800 for point in moves)
        assert len({(point[0], point[1]) for point in moves}) >= 5
        event_count = int(_status_line(res.observation).split("鼠标事件：")[1].split("|")[0])
        assert event_count >= len(moves) - 1
        prev_end = moves[-1][:2]

        field = find_element(res.observation, role="textbox", name="移动输入")
        res = session.act(Action(type="fill", target=field.id, text="移动测试"), 2)
        assert res.ok, res.error
        meta = res.meta or {}
        moves = meta["moves"]
        assert 8 <= len(moves) <= 16
        assert moves[0][:2] == pytest.approx(prev_end)
        assert moves[-1][:2] == pytest.approx([meta["focus"]["x"], meta["focus"]["y"]])
        assert meta["focus"] == pytest.approx({"x": 220.0, "y": 238.0})
        assert "hit" not in meta
        assert "输入：移动测试" in res.observation.text
        prev_end = moves[-1][:2]

        select_el = find_element(res.observation, role="combobox", name="移动选择")
        res = session.act(Action(type="select", target=select_el.id, value="two"), 3)
        assert res.ok, res.error
        meta = res.meta or {}
        moves = meta["moves"]
        assert moves[0][:2] == pytest.approx(prev_end)
        assert moves[-1][:2] == pytest.approx([meta["hit"]["x"], meta["hit"]["y"]])
        assert meta["hit"] == pytest.approx({"x": 200.0, "y": 316.0})
        assert find_element(res.observation, role="combobox", name="移动选择").value == "two"
        assert "选择：two" in res.observation.text
        prev_end = moves[-1][:2]

        # Hover layout shift: re-verify after moving, correct to the fresh center, then click.
        hover_btn = find_element(res.observation, role="button", name="悬停位移按钮")
        res = session.act(Action(type="click", target=hover_btn.id), 4)
        assert res.ok, res.error
        assert "点击：悬停位移按钮:1" in res.observation.text
        meta = res.meta or {}
        moves = meta["moves"]
        assert moves[-1][:2] == pytest.approx([meta["hit"]["x"], meta["hit"]["y"]])
        assert meta["hit"] == pytest.approx({"x": 670.0, "y": 202.0})
        assert moves[0][:2] == pytest.approx(prev_end)

        # Hover overlay: post-move re-verification detects coverage -> stale, no click.
        cover_btn = find_element(res.observation, role="button", name="悬停遮挡按钮")
        res = session.act(Action(type="click", target=cover_btn.id), 5)
        assert not res.ok and (res.error or "").startswith("stale target:")
        assert "covered" in (res.error or "")
        assert "点击：悬停位移按钮:1" in _status_line(res.observation)
        assert res.meta is not None and "hit" not in res.meta
        assert_screenshot(executor, res.observation, "M-01")

        # Hover removal: detached target -> stale, no click.
        vanish_btn = find_element(res.observation, role="button", name="悬停消失按钮")
        res = session.act(Action(type="click", target=vanish_btn.id), 6)
        assert not res.ok and (res.error or "").startswith("stale target:")
        assert "点击：悬停位移按钮:1" in _status_line(res.observation)


@requires_chrome
def test_geometry_meta_viewport_boxes_and_failed_actions(server, tmp_path):
    executor = WebExecutor(tmp_path, make_target(server, "/geometry"))
    with open_session(executor, make_case("G-01"), make_user()) as session:
        obs = session.observe(0)
        assert obs.viewport == {"width": 1280, "height": 800}
        assert [(e.role, e.name) for e in obs.elements] == [
            ("button", "几何按钮"),
            ("textbox", "几何输入"),
            ("combobox", "几何选择"),
        ]

        button = find_element(obs, role="button", name="几何按钮")
        res = session.act(Action(type="click", target=button.id), 1)
        assert res.ok, res.error
        assert res.meta["hit"] == pytest.approx({"x": 180.0, "y": 144.0})
        assert res.meta["element_box"] == pytest.approx(
            {"x": 100.0, "y": 120.0, "width": 160.0, "height": 48.0}
        )
        assert "状态：已点击几何按钮" in res.observation.text
        obs = res.observation

        field = find_element(obs, role="textbox", name="几何输入")
        res = session.act(Action(type="fill", target=field.id, text="几何文本"), 2)
        assert res.ok, res.error
        assert res.meta["focus"] == pytest.approx({"x": 220.0, "y": 240.0})
        assert res.meta["element_box"] == pytest.approx(
            {"x": 100.0, "y": 220.0, "width": 240.0, "height": 40.0}
        )
        assert "hit" not in res.meta
        assert "状态：已输入 几何文本" in res.observation.text
        obs = res.observation

        select_el = find_element(obs, role="combobox", name="几何选择")
        res = session.act(Action(type="select", target=select_el.id, value="two"), 3)
        assert res.ok, res.error
        assert res.meta["hit"] == pytest.approx({"x": 190.0, "y": 338.0})
        assert res.meta["element_box"] == pytest.approx(
            {"x": 100.0, "y": 320.0, "width": 180.0, "height": 36.0}
        )
        assert "focus" not in res.meta
        obs = res.observation

        res = session.act(Action(type="click", target="e99"), 4)
        assert not res.ok and (res.error or "").startswith("stale target:")
        assert res.meta is not None and res.meta.get("element_box") is None
        assert "hit" not in res.meta and "focus" not in res.meta

        res = session.act(Action(type="wait"), 5)
        assert res.ok and res.meta == {}

        res = session.act(Action(type="close_app"), 6)
        assert res.ok and res.observation.app_state == "closed"
        assert res.observation.viewport is None and res.meta == {}


@requires_chrome
def test_out_of_scope_subresources_and_navigation_are_blocked(server, tmp_path):
    secondary = FixtureServer().start()
    try:
        token = "SECRET-XYZ"
        entry = (
            f"{server.base_url}/origin?other={quote(secondary.base_url, safe='')}&token={token}"
        )
        run_dir = tmp_path / "run-blocked"
        run_dir.mkdir()
        (run_dir / "plan.json").write_text(
            json.dumps({"safety": {"redact": [token]}}), encoding="utf-8"
        )
        target = Target(
            name="跨域样例", entry=entry, version="A", platform="web", environment="local"
        )
        executor = WebExecutor(run_dir, target)
        with open_session(executor, make_case("O-01"), make_user()) as session:
            obs = session.observe(0)
            assert obs.app_state == "open"
            assert "图片状态：被拦截" in obs.text
            assert secondary.requested_paths() == []

            res = session.act(Action(type="wait"), 1)
            assert res.ok, res.error
            blocked = (res.meta or {}).get("blocked_requests")
            assert blocked and 1 <= len(blocked) <= 5
            assert any("/pixel.png" in url for url in blocked)
            assert all(token not in url for url in blocked)
            assert any("[redacted]" in url for url in blocked)
            assert res.observation.app_state == "open"
            assert "图片状态：被拦截" in res.observation.text

            res = session.act(Action(type="wait"), 2)
            assert res.ok and res.meta == {}

            obs = res.observation
            safe_btn = find_element(obs, role="button", name="刷新状态")
            res = session.act(Action(type="click", target=safe_btn.id), 3)
            assert res.ok, res.error
            assert "点击次数：1" in res.observation.text
            assert "blocked_requests" not in (res.meta or {})

            obs = res.observation
            out_link = find_element(obs, role="link", name="前往第二端口")
            res = session.act(Action(type="click", target=out_link.id), 4)
            assert not res.ok
            assert res.error == f"blocked out-of-scope navigation: {secondary.base_url}/second"
            assert res.observation is not None and res.observation.step == 4
            assert res.observation.app_state == "open"
            assert "/second" not in secondary.requested_paths()
            assert secondary.requested_paths() == []
            assert_screenshot(executor, res.observation, "O-01")

            res = session.act(Action(type="open_app"), 5)
            assert res.ok, res.error
            obs = res.observation
            assert "图片状态：被拦截" in obs.text

            redirect_link = find_element(obs, role="link", name="经重定向前往第二端口")
            res = session.act(Action(type="click", target=redirect_link.id), 6)
            assert not res.ok
            assert res.error == f"blocked out-of-scope navigation: {secondary.base_url}/second"
            assert res.observation is not None and res.observation.step == 6
            assert res.observation.app_state == "open"
            assert secondary.requested_paths() == []

        # second session: fetch() following a 302 and multi-hop redirect chains
        with open_session(executor, make_case("O-03"), make_user()) as session:
            obs = session.observe(0)
            fetch_btn = find_element(obs, role="button", name="请求越界")
            res = session.act(Action(type="click", target=fetch_btn.id), 1)
            assert res.ok, res.error
            meta_urls: list[str] = list((res.meta or {}).get("blocked_requests") or [])
            step = 2
            while "fetch:blocked" not in res.observation.text and step <= 8:
                res = session.act(Action(type="wait"), step)
                assert res.ok, res.error
                meta_urls.extend((res.meta or {}).get("blocked_requests") or [])
                step += 1
            assert "fetch:blocked" in res.observation.text
            assert any("/img.json" in url for url in meta_urls)
            assert not any("/img.json" in path for path in secondary.requested_paths())

            chain_link = find_element(res.observation, role="link", name="经两段重定向前往第二端口")
            res = session.act(Action(type="click", target=chain_link.id), step)
            assert not res.ok
            assert res.error == f"blocked out-of-scope navigation: {secondary.base_url}/second"
            assert res.observation is not None and res.observation.app_state == "open"
            assert secondary.requested_paths() == []

        # target=_blank popups are closed at target creation before any request (R-01)
        with open_session(executor, make_case("O-04"), make_user()) as session:
            before_primary = len(server.raw_requests())
            obs = session.observe(0)
            blank_link = find_element(obs, role="link", name="新标签页打开第二端口")
            res = session.act(Action(type="click", target=blank_link.id), 1)
            assert res.ok and res.error is None
            assert res.observation.app_state == "open"
            assert res.observation.title == "跨域拦截样例"
            blocked = (res.meta or {}).get("blocked_requests") or []
            assert any(url == f"{secondary.base_url}/popup-target" for url in blocked), blocked
            assert secondary.requested_paths() == []
            assert secondary.ws_connection_count() == 0

            obs = res.observation
            blank_same = find_element(obs, role="link", name="新标签页打开当前站点")
            res = session.act(Action(type="click", target=blank_same.id), 2)
            assert res.ok and res.error is None
            assert res.observation.app_state == "open"
            assert res.observation.url == entry
            assert "blocked_requests" not in (res.meta or {})
            new_requests = server.raw_requests()[before_primary:]
            assert not any(path.startswith("/second") for path in new_requests), new_requests
    finally:
        secondary.stop()


@requires_chrome
def test_allowed_origins_permits_listed_origin_and_redirects(server, tmp_path):
    secondary = FixtureServer().start()
    try:
        entry = f"{server.base_url}/origin?other={quote(secondary.base_url, safe='')}"
        run_dir = tmp_path / "run-allowed"
        run_dir.mkdir()
        (run_dir / "plan.json").write_text(
            json.dumps(
                {"safety": {"allowed_origins": [secondary.base_url + "/"]}},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        target = Target(
            name="跨域样例", entry=entry, version="A", platform="web", environment="local"
        )
        executor = WebExecutor(run_dir, target)
        with open_session(executor, make_case("O-02"), make_user()) as session:
            obs = session.observe(0)
            assert obs.app_state == "open"
            assert "图片状态：已加载" in obs.text
            assert "/pixel.png" in secondary.requested_paths()

            res = session.act(Action(type="wait"), 1)
            assert res.ok and res.meta == {}

            obs = res.observation
            out_link = find_element(obs, role="link", name="前往第二端口")
            res = session.act(Action(type="click", target=out_link.id), 2)
            assert res.ok, res.error
            assert res.observation.url == secondary.base_url + "/second"
            assert res.observation.title == "第二域页面"
            assert "来自第二个本地端口的页面" in res.observation.text
            assert "/second" in secondary.requested_paths()

            res = session.act(Action(type="open_app"), 3)
            assert res.ok, res.error
            obs = res.observation
            assert obs.title == "跨域拦截样例"
            assert "图片状态：已加载" in obs.text

            redirect_link = find_element(obs, role="link", name="经重定向前往第二端口")
            res = session.act(Action(type="click", target=redirect_link.id), 4)
            assert res.ok, res.error
            assert res.observation.url == secondary.base_url + "/second"
            assert res.observation.title == "第二域页面"
    finally:
        secondary.stop()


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


@pytest.mark.parametrize(
    "bad_case_id",
    ["../escape", "a/b", "", ".hidden", "..", "n..1", "a b", "a" * 65, "case;rm", "/abs"],
)
def test_unsafe_case_id_rejected_before_profile_creation_unit(tmp_path, bad_case_id):
    target = Target(name="本地测试页", entry="http://127.0.0.1:1/", version="A", platform="web")
    executor = WebExecutor(tmp_path, target)
    with pytest.raises(WebExecutorError):
        executor.start_session(make_case(bad_case_id), make_user())
    assert not (tmp_path / "browser").exists()
    with pytest.raises(WebExecutorError):
        WebSession(run_dir=tmp_path, target=target, case_id=bad_case_id)
    assert not (tmp_path / "browser").exists()


@pytest.mark.parametrize("good_case_id", ["N-01", "case_1.2", "A", "x" * 64])
def test_safe_case_id_accepted_by_web_session_unit(tmp_path, good_case_id):
    target = Target(name="本地测试页", entry="http://127.0.0.1:1/", version="A", platform="web")
    session = WebSession(run_dir=tmp_path, target=target, case_id=good_case_id)
    try:
        assert session.case_id == good_case_id
        assert not (tmp_path / "browser").exists()  # construction alone creates nothing
    finally:
        session.close()


def test_plan_extra_patterns_loader_is_defensive_unit(tmp_path):
    from tapjury.web.executor import _load_extra_irreversible_patterns

    assert _load_extra_irreversible_patterns(tmp_path) == ()
    (tmp_path / "plan.json").write_text("[]", encoding="utf-8")
    assert _load_extra_irreversible_patterns(tmp_path) == ()
    (tmp_path / "plan.json").write_text(
        json.dumps({"safety": {"extra_irreversible_patterns": [" 导出 ", "", 5, None]}}),
        encoding="utf-8",
    )
    assert _load_extra_irreversible_patterns(tmp_path) == ("导出",)


def test_activating_key_and_websocket_origin_helpers_unit(tmp_path):
    from tapjury.web.executor import _is_activating_key, _web_socket_origin

    for key in (
        "Enter",
        "NumpadEnter",
        "Space",
        "Shift+Enter",
        "Control+Enter",
        "Alt+Space",
        "ControlOrMeta+Enter",
        "Shift+Space",
    ):
        assert _is_activating_key(key), key
    for key in ("Tab", "Shift+Tab", "Escape", "ArrowDown", "a", "F1", "Control+a", "+", ""):
        assert not _is_activating_key(key), key
    assert _web_socket_origin("ws://127.0.0.1:8765/ws") == "http://127.0.0.1:8765"
    assert _web_socket_origin("wss://Example.com:443/ws") == "https://example.com"
    assert _web_socket_origin("wss://example.com:8443/ws") == "https://example.com:8443"
    assert _web_socket_origin("ws://[::1]:9000/ws") == "http://[::1]:9000"
    assert _web_socket_origin("http://127.0.0.1:8765/ws") is None
    assert _web_socket_origin("ws:///no-host") is None


def test_cdp_request_guard_blocks_non_http_and_ws_schemes_unit(tmp_path):
    target = Target(name="本地测试页", entry="http://127.0.0.1:8765/", version="A", platform="web")
    session = WebSession(run_dir=tmp_path, target=target, case_id="C-99")
    sent: list[tuple[str, dict]] = []

    class FakeCDP:
        def send(self, method, params):
            sent.append((method, params))

    session._cdp = FakeCDP()
    session._main_frame_id = "F-main"
    try:
        def pause(url, resource_type="Document", frame_id="F-main"):
            session._on_cdp_request_paused({
                "requestId": f"r{len(sent)}",
                "request": {"url": url},
                "resourceType": resource_type,
                "frameId": frame_id,
            })

        pause("http://127.0.0.1:8765/app")
        assert sent[-1][0] == "Fetch.continueRequest"

        pause("http://127.0.0.1:9999/x")
        assert sent[-1][0] == "Fetch.failRequest"
        assert sent[-1][1]["errorReason"] == "BlockedByClient"
        assert session._blocked_navigations == ["http://127.0.0.1:9999/x"]

        # sub-frame document (iframe) is blocked as a request, not a top-level navigation
        pause("http://127.0.0.1:9998/frame", resource_type="Document", frame_id="F-child")
        assert sent[-1][0] == "Fetch.failRequest"
        assert len(session._blocked_navigations) == 1

        for url in ("ftp://127.0.0.1/file", "file:///etc/passwd", "chrome-extension://abc/x.js"):
            pause(url, resource_type="Other", frame_id=None)
            assert sent[-1][0] == "Fetch.failRequest", url
        for url in ("about:blank", "data:text/plain,hi", "blob:http://127.0.0.1:8765/abc"):
            pause(url, resource_type="Other", frame_id=None)
            assert sent[-1][0] == "Fetch.continueRequest", url

        pause("ws://127.0.0.1:9999/ws", resource_type="WebSocket", frame_id=None)
        assert sent[-1][0] == "Fetch.failRequest"
        pause("ws://127.0.0.1:8765/ws", resource_type="WebSocket", frame_id=None)
        assert sent[-1][0] == "Fetch.continueRequest"
        pause("wss://example.com/ws", resource_type="WebSocket", frame_id=None)
        assert sent[-1][0] == "Fetch.failRequest"
        assert any("ws://127.0.0.1:9999/ws" in url for url in session._blocked_requests)
        assert any("ftp://127.0.0.1/file" in url for url in session._blocked_requests)
    finally:
        session._cdp = None
        session.close()


def test_origin_helpers_plan_allowed_origins_and_blocked_meta_unit(tmp_path):
    from tapjury.web.executor import _is_loopback_origin, _load_allowed_origins, _origin_of

    assert _origin_of("http://127.0.0.1:8765/x?y=1#f") == "http://127.0.0.1:8765"
    assert _origin_of("HTTP://LOCALHOST:80/") == "http://localhost"
    assert _origin_of("https://Example.com:443/") == "https://example.com"
    assert _origin_of("https://example.com:9443/") == "https://example.com:9443"
    assert _origin_of("http://[::1]:9000/") == "http://[::1]:9000"
    assert _origin_of("ftp://127.0.0.1/") is None
    assert _origin_of("http:///no-host") is None
    assert _is_loopback_origin("http://127.0.0.1:9000")
    assert _is_loopback_origin("http://localhost:9000")
    assert _is_loopback_origin("http://[::1]:9000")
    assert not _is_loopback_origin("https://example.com")
    assert _load_allowed_origins(tmp_path) == ()
    (tmp_path / "plan.json").write_text(
        json.dumps(
            {
                "safety": {
                    "allowed_origins": [
                        "http://127.0.0.1:9001/",
                        "  ",
                        "bad",
                        5,
                        "https://example.com",
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    assert _load_allowed_origins(tmp_path) == (
        "http://127.0.0.1:9001",
        "https://example.com",
    )

    target = Target(name="本地测试页", entry="http://127.0.0.1:8765/", version="A", platform="web")
    session = WebSession(run_dir=tmp_path, target=target, case_id="O-99")
    try:
        assert session._allowed_origins == frozenset({"http://127.0.0.1:8765", "http://127.0.0.1:9001", "https://example.com"})
        for index in range(8):
            session._blocked_requests.append(f"http://127.0.0.1:9/x{index}")
        meta = session._blocked_meta({"hit": {"x": 1.0, "y": 2.0}})
        assert meta["hit"] == {"x": 1.0, "y": 2.0}
        assert len(meta["blocked_requests"]) == 5
        assert meta["blocked_requests"][0] == "http://127.0.0.1:9/x0"
        assert session._blocked_meta() == {}  # already reported, not repeated
    finally:
        session.close()


# ------------------------------------------- T-049 R2: real activity frames

@requires_chrome
def test_activity_frames_real_chrome_files_timing_and_static_dedupe(server, tmp_path):
    static_dir = tmp_path / "static"
    static_frames: list[tuple[str, int]] = []

    def static_cb(case_id: str, rel_path: str, captured_ts_ms: int) -> None:
        assert case_id == "F-01"
        assert re.fullmatch(r"live/frames/F-01/f-\d{6}\.jpg", rel_path), rel_path
        path = static_dir / rel_path
        assert path.is_file(), f"callback fired before file was saved: {rel_path}"
        raw = path.read_bytes()
        assert raw[:2] == b"\xff\xd8", "frame is not a JPEG"
        assert len(raw) > 1000, "frame JPEG is suspiciously small"
        static_frames.append((rel_path, captured_ts_ms))

    executor = WebExecutor(static_dir, make_target(server, "/page2"), static_cb)
    with open_session(executor, make_case("F-01"), make_user()) as session:
        session.observe(0)
        session.act(Action(type="wait"), 1)
        session.act(Action(type="wait"), 2)
        baseline = len(static_frames)
        assert baseline >= 1, "no real activity frame captured on static page"
        session.act(Action(type="wait"), 3)
        session.act(Action(type="wait"), 4)
        assert len(static_frames) == baseline, f"static wait produced repeated frames: {static_frames}"
        assert session._frames_skipped == 0, session._frames_skipped_reasons
    assert not list((static_dir / "evidence").rglob("*.jpg"))
    assert not list((static_dir / "browser").rglob("*.jpg"))

    anim_dir = tmp_path / "animated"
    frames: list[tuple[str, str, int, bytes]] = []

    def anim_cb(case_id: str, rel_path: str, captured_ts_ms: int) -> None:
        assert case_id == "F-02"
        path = anim_dir / rel_path
        assert path.is_file(), f"callback fired before file was saved: {rel_path}"
        frames.append((case_id, rel_path, captured_ts_ms, path.read_bytes()[:2]))

    executor2 = WebExecutor(anim_dir, make_target(server, "/animated"), anim_cb)
    with open_session(executor2, make_case("F-02"), make_user()) as session:
        session.observe(0)
        for step in range(1, 6):
            session.act(Action(type="wait"), step)
        assert session._frames_skipped == 0, session._frames_skipped_reasons
    assert len(frames) >= 2, f"expected >=2 activity frames, got {frames}"
    assert all(magic == b"\xff\xd8" for *_rest, magic in frames)
    rels = [rel for _case, rel, _ts, _magic in frames]
    assert len(set(rels)) == len(rels)
    assert all(re.fullmatch(r"live/frames/F-02/f-\d{6}\.jpg", rel) for rel in rels), rels
    seqs = [int(rel.rsplit("-", 1)[1].split(".")[0]) for rel in rels]
    assert seqs == list(range(1, len(seqs) + 1)), seqs
    stamps = [ts for _case, _rel, ts, _magic in frames]
    assert all(isinstance(ts, int) for ts in stamps)
    assert all(later > earlier for earlier, later in zip(stamps, stamps[1:])), stamps
    assert all((anim_dir / rel).is_file() for rel in rels)
    assert not list((anim_dir / "evidence").rglob("*.jpg"))
    assert not list((anim_dir / "browser").rglob("*.jpg"))

    # Without on_frame no screencast and no frame directory is produced.
    plain_dir = tmp_path / "plain"
    plain = WebExecutor(plain_dir, make_target(server, "/animated"))
    with open_session(plain, make_case("F-03"), make_user()) as session:
        session.observe(0)
        session.act(Action(type="wait"), 1)
    assert not (plain_dir / "live" / "frames").exists()


@requires_chrome
def test_activity_frames_throttle_and_session_cap(server, tmp_path, monkeypatch):
    throttle_dir = tmp_path / "throttle"
    throttled: list[tuple[str, int]] = []
    executor = WebExecutor(
        throttle_dir,
        make_target(server, "/animated"),
        lambda c, r, t: throttled.append((r, t)),
    )
    with open_session(executor, make_case("F-10"), make_user()) as session:
        session.observe(0)
        for step in range(1, 5):
            session.act(Action(type="wait"), step)
    assert len(throttled) >= 3, throttled
    diffs = [later[1] - earlier[1] for earlier, later in zip(throttled, throttled[1:])]
    assert all(diff >= 180 for diff in diffs), f"frames were not throttled (~200ms): {diffs}"

    monkeypatch.setattr(executor_module, "SCREENCAST_MAX_FRAMES", 2)
    cap_dir = tmp_path / "cap"
    capped: list[str] = []
    executor2 = WebExecutor(
        cap_dir,
        make_target(server, "/animated"),
        lambda c, r, t: capped.append(r),
    )
    with open_session(executor2, make_case("F-11"), make_user()) as session:
        session.observe(0)
        for step in range(1, 6):
            session.act(Action(type="wait"), step)
    assert len(capped) == 2, capped
    saved = sorted(p.name for p in (cap_dir / "live" / "frames" / "F-11").iterdir())
    assert saved == ["f-000001.jpg", "f-000002.jpg"], saved


@requires_chrome
def test_activity_frames_open_app_restart_and_callback_failure_isolated(server, tmp_path):
    err_dir = tmp_path / "callback-error"
    callback_calls: list[str] = []

    def failing_cb(case_id: str, rel_path: str, captured_ts_ms: int) -> None:
        callback_calls.append(rel_path)
        raise RuntimeError("journal write exploded")

    executor = WebExecutor(err_dir, make_target(server, "/app"), failing_cb)
    with open_session(executor, make_case("F-20"), make_user()) as session:
        obs = session.observe(0)
        field = find_element(obs, role="textbox", name="笔记内容")
        res = session.act(Action(type="fill", target=field.id, text="回调失败不影响执行"), 1)
        assert res.ok, res.error
        save = find_element(res.observation, role="button", name="保存")
        res = session.act(Action(type="click", target=save.id), 2)
        assert res.ok, res.error
        res = session.act(Action(type="close_app"), 3)
        assert res.ok and res.observation.app_state == "closed"
        res = session.act(Action(type="open_app"), 4)
        assert res.ok, res.error
        assert res.observation.app_state == "open"
        assert "回调失败不影响执行" in res.observation.text
        res = session.act(Action(type="wait"), 5)
        assert res.ok
        obs = session.observe(6)
        assert obs.app_state == "open"
    assert callback_calls, "failing callback was never invoked"
    assert all((err_dir / rel).is_file() for rel in callback_calls)
    assert not list((err_dir / "evidence").rglob("*.jpg"))

    restart_dir = tmp_path / "restart"
    frames: list[tuple[str, int]] = []
    executor2 = WebExecutor(
        restart_dir,
        make_target(server, "/animated"),
        lambda c, r, t: frames.append((r, t)),
    )
    with open_session(executor2, make_case("F-21"), make_user()) as session:
        session.observe(0)
        session.act(Action(type="wait"), 1)
        before = len(frames)
        assert before >= 1
        res = session.act(Action(type="close_app"), 2)
        assert res.ok and res.observation.app_state == "closed"
        res = session.act(Action(type="open_app"), 3)
        assert res.ok, res.error
        assert res.observation.app_state == "open"
        session.act(Action(type="wait"), 4)
        session.act(Action(type="wait"), 5)
        after = len(frames)
    assert after > before, (before, after, frames)
    rels = [rel for rel, _ts in frames]
    assert all(re.fullmatch(r"live/frames/F-21/f-\d{6}\.jpg", rel) for rel in rels), rels
    seqs = [int(rel.rsplit("-", 1)[1].split(".")[0]) for rel in rels]
    assert seqs == list(range(1, len(seqs) + 1)), seqs


def test_web_executor_on_frame_must_be_callable_unit(tmp_path):
    target = Target(name="本地测试页", entry="http://127.0.0.1:8765/", version="A", platform="web")
    with pytest.raises(WebExecutorError):
        WebExecutor(tmp_path, target, on_frame="not-callable")  # type: ignore[arg-type]


# ---------------------- T-069 (T-030R3 R11): screencast frame metadata guard

def _fake_screencast_jpeg(width: int, height: int, *, tag: bytes = b"") -> bytes:
    """Synthetic JPEG header with a real SOF0 geometry (parser-level unit)."""
    sof = (
        b"\xff\xc0"
        + (17).to_bytes(2, "big")
        + b"\x08"
        + height.to_bytes(2, "big")
        + width.to_bytes(2, "big")
        + b"\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    )
    return b"\xff\xd8" + sof + tag + b"\xff\xd9"


_NORMAL_FRAME_META = {
    "offsetTop": 0,
    "pageScaleFactor": 1,
    "deviceWidth": 1280,
    "deviceHeight": 800,
    "scrollOffsetX": 0,
    "scrollOffsetY": 0,
}


class _FakeScreencastCDP:
    def __init__(self) -> None:
        self.sent: list[tuple[str, dict]] = []

    def send(self, method, params):
        self.sent.append((method, params))


def _screencast_params(
    raw: bytes,
    *,
    metadata: dict | None = None,
    include_metadata: bool = True,
    session_id: int = 7,
) -> dict:
    params = {
        "data": base64.b64encode(raw).decode("ascii"),
        "sessionId": session_id,
    }
    if include_metadata:
        params["metadata"] = metadata if metadata is not None else dict(_NORMAL_FRAME_META)
    return params


def _make_unit_session(tmp_path: Path, run_name: str, case_id: str, frames: list):
    target = Target(name="本地测试页", entry="http://127.0.0.1:8765/", version="A", platform="web")
    run_dir = tmp_path / run_name
    session = WebSession(
        run_dir=run_dir,
        target=target,
        case_id=case_id,
        on_frame=lambda c, r, t: frames.append((c, r, t)),
    )
    return session, run_dir


def test_screencast_frame_metadata_filter_drops_bad_frames_unit(tmp_path):
    from tapjury.web.executor import (
        _jpeg_sof_dimensions,
        _screencast_metadata_reject_reason,
    )

    assert _jpeg_sof_dimensions(_fake_screencast_jpeg(1280, 800)) == (1280, 800)
    assert _jpeg_sof_dimensions(_fake_screencast_jpeg(640, 400)) == (640, 400)
    # Progressive JPEG (SOF2) carries the same geometry fields.
    prog = bytearray(_fake_screencast_jpeg(1280, 800))
    prog[3] = 0xC2
    assert _jpeg_sof_dimensions(bytes(prog)) == (1280, 800)
    assert _jpeg_sof_dimensions(b"\xff\xd8\xff\xd9") is None
    assert _jpeg_sof_dimensions(b"not-a-jpeg") is None
    assert _screencast_metadata_reject_reason(_NORMAL_FRAME_META, 1280, 800) is None
    assert _screencast_metadata_reject_reason(None, 1280, 800) is None
    assert _screencast_metadata_reject_reason({}, 1280, 800) is None
    assert _screencast_metadata_reject_reason({"pageScaleFactor": 0.5}, 1280, 800) == "page_scale_factor"
    assert _screencast_metadata_reject_reason({"pageScaleFactor": 0.995}, 1280, 800) is None
    assert _screencast_metadata_reject_reason({"pageScaleFactor": 1.005}, 1280, 800) is None
    assert _screencast_metadata_reject_reason({"pageScaleFactor": 1.02}, 1280, 800) == "page_scale_factor"
    assert _screencast_metadata_reject_reason({"deviceWidth": 640}, 1280, 800) == "deviceWidth"
    assert _screencast_metadata_reject_reason({"deviceHeight": 400}, 1280, 800) == "deviceHeight"

    frames: list[tuple[str, str, int]] = []
    session, run_dir = _make_unit_session(tmp_path, "run-filter", "F-69", frames)
    cdp = _FakeScreencastCDP()
    session._cdp = cdp
    try:
        bad_cases: list[tuple[bytes, dict]] = [
            # R11 evidence shape: page content rendered at 0.5 scale.
            (_fake_screencast_jpeg(1280, 800, tag=b"r11"), {**_NORMAL_FRAME_META, "pageScaleFactor": 0.5}),
            (_fake_screencast_jpeg(1280, 800, tag=b"a"), {**_NORMAL_FRAME_META, "pageScaleFactor": 0.75}),
            (_fake_screencast_jpeg(1280, 800, tag=b"b"), {**_NORMAL_FRAME_META, "pageScaleFactor": 1.2}),
            (_fake_screencast_jpeg(1280, 800, tag=b"c"), {"pageScaleFactor": 1, "deviceWidth": 640, "deviceHeight": 400}),
            (_fake_screencast_jpeg(1280, 800, tag=b"d"), {**_NORMAL_FRAME_META, "deviceWidth": 1024}),
            (_fake_screencast_jpeg(1280, 800, tag=b"e"), {**_NORMAL_FRAME_META, "deviceHeight": 600}),
            (_fake_screencast_jpeg(1280, 800, tag=b"f"), {**_NORMAL_FRAME_META, "pageScaleFactor": "zoom"}),
            (_fake_screencast_jpeg(1280, 800, tag=b"g"), {**_NORMAL_FRAME_META, "deviceWidth": 0}),
            # Same-size JPEG but metadata valid; the decoded SOF size is wrong.
            (_fake_screencast_jpeg(640, 400, tag=b"h"), dict(_NORMAL_FRAME_META)),
        ]
        for index, (raw, meta) in enumerate(bad_cases, start=1):
            before = len(cdp.sent)
            session._on_screencast_frame(
                cdp, _screencast_params(raw, metadata=meta, session_id=100 + index)
            )
            # Chrome must still receive the Ack or it stops sending frames.
            assert cdp.sent[before:] == [
                ("Page.screencastFrameAck", {"sessionId": 100 + index})
            ], (index, meta)
        assert frames == [], frames
        assert session._frame_saved == 0
        assert session._frame_last_bytes is None
        assert session._frame_last_saved_mono == 0.0
        assert session._frames_skipped == len(bad_cases)
        assert sum(session._frames_skipped_reasons.values()) == len(bad_cases)
        assert session._frames_skipped_reasons.get("page_scale_factor") == 4
        assert session._frames_skipped_reasons.get("jpeg_dimensions") == 1
        assert not (run_dir / "live" / "frames" / "F-69").exists()

        # A normal frame saves immediately after the skipped frames: skips did
        # not advance the sequence, consume throttle time or pollute dedupe.
        raw1 = _fake_screencast_jpeg(1280, 800, tag=b"normal-1")
        session._on_screencast_frame(cdp, _screencast_params(raw1, session_id=201))
        assert len(frames) == 1, frames
        assert frames[0][0] == "F-69"
        assert frames[0][1] == "live/frames/F-69/f-000001.jpg"
        assert session._frame_saved == 1
        assert session._frame_last_bytes == raw1
        saved_path = run_dir / "live" / "frames" / "F-69" / "f-000001.jpg"
        assert saved_path.is_file() and saved_path.read_bytes() == raw1
        stamp_after_normal = session._frame_last_saved_mono
        assert stamp_after_normal > 0.0

        # A skipped frame in between leaves dedupe/throttle state untouched.
        raw2 = _fake_screencast_jpeg(1280, 800, tag=b"normal-2")
        session._on_screencast_frame(
            cdp,
            _screencast_params(raw2, metadata={**_NORMAL_FRAME_META, "pageScaleFactor": 0.5}, session_id=202),
        )
        assert session._frame_saved == 1
        assert session._frame_last_bytes == raw1
        assert session._frame_last_saved_mono == stamp_after_normal
        assert len(frames) == 1
        assert session._frames_skipped == len(bad_cases) + 1

        # Bypass only the 200ms throttle timer to prove the dedupe state is
        # preserved: the previously saved bytes are still dropped as a repeat.
        session._frame_last_saved_mono = 0.0
        session._on_screencast_frame(cdp, _screencast_params(raw1, session_id=203))
        assert session._frame_saved == 1 and len(frames) == 1

        # The next distinct normal frame saves promptly as sequence 2.
        session._on_screencast_frame(cdp, _screencast_params(raw2, session_id=204))
        assert session._frame_saved == 2 and len(frames) == 2
        assert frames[1][1] == "live/frames/F-69/f-000002.jpg"
        assert (run_dir / "live" / "frames" / "F-69" / "f-000002.jpg").read_bytes() == raw2

        # Direct _save_screencast_frame calls get the same guard.
        before_skips = session._frames_skipped
        session._save_screencast_frame(
            _screencast_params(
                _fake_screencast_jpeg(1280, 800, tag=b"direct"),
                metadata={**_NORMAL_FRAME_META, "pageScaleFactor": 0.5},
            ),
            int(time.time() * 1000),
        )
        assert session._frames_skipped == before_skips + 1
        assert session._frame_saved == 2 and len(frames) == 2
    finally:
        session._cdp = None
        session.close()


def test_screencast_frame_missing_metadata_compatible_and_viewport_follows_session_unit(tmp_path):
    frames: list[tuple[str, str, int]] = []
    session, run_dir = _make_unit_session(tmp_path, "run-compat", "F-70", frames)
    cdp = _FakeScreencastCDP()
    session._cdp = cdp
    try:
        # Metadata missing entirely / empty dict / only scroll fields: accepted.
        raw1 = _fake_screencast_jpeg(1280, 800, tag=b"m1")
        session._on_screencast_frame(
            cdp, _screencast_params(raw1, include_metadata=False, session_id=301)
        )
        raw2 = _fake_screencast_jpeg(1280, 800, tag=b"m2")
        session._frame_last_saved_mono = 0.0
        session._on_screencast_frame(cdp, _screencast_params(raw2, metadata={}, session_id=302))
        raw3 = _fake_screencast_jpeg(1280, 800, tag=b"m3")
        session._frame_last_saved_mono = 0.0
        session._on_screencast_frame(
            cdp,
            _screencast_params(
                raw3,
                metadata={
                    "offsetTop": 24,
                    "scrollOffsetX": 0,
                    "scrollOffsetY": 240,
                },
                session_id=303,
            ),
        )
        assert [rel for _case, rel, _ts in frames] == [
            "live/frames/F-70/f-000001.jpg",
            "live/frames/F-70/f-000002.jpg",
            "live/frames/F-70/f-000003.jpg",
        ]
        assert session._frames_skipped == 0
        assert session._frame_saved == 3
        assert all((run_dir / rel).is_file() for _case, rel, _ts in frames)

        # The expected viewport follows the session's current viewport.
        session._viewport_w, session._viewport_h = 1024, 768
        session._frame_last_saved_mono = 0.0
        session._on_screencast_frame(
            cdp,
            _screencast_params(
                _fake_screencast_jpeg(1280, 800, tag=b"old-vp"),
                metadata=dict(_NORMAL_FRAME_META),
                session_id=304,
            ),
        )
        assert session._frames_skipped == 1
        assert session._frame_saved == 3
        session._frame_last_saved_mono = 0.0
        raw4 = _fake_screencast_jpeg(1024, 768, tag=b"new-vp")
        session._on_screencast_frame(
            cdp,
            _screencast_params(
                raw4,
                metadata={
                    "pageScaleFactor": 1,
                    "deviceWidth": 1024,
                    "deviceHeight": 768,
                    "offsetTop": 0,
                    "scrollOffsetX": 0,
                    "scrollOffsetY": 0,
                },
                session_id=305,
            ),
        )
        assert session._frame_saved == 4
        assert frames[-1][1] == "live/frames/F-70/f-000004.jpg"
        assert (run_dir / "live" / "frames" / "F-70" / "f-000004.jpg").read_bytes() == raw4
    finally:
        session._cdp = None
        session.close()
