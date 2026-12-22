"""UNIT TESTS ONLY for the Freefall desktop adapter skeleton (T-010).

These tests use a fake in-memory backend (``FakeFreefallBackend``) to exercise
the adapter's contract shape and pure mapping helpers. They are NOT real
desktop runs and NOT evidence that desktop works: Freefall.app is not
installed and its permissions are not granted on this machine, so desktop
remains ``not_verified``. No test here may be cited as real-device evidence.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from tapjury.device import (
    DESKTOP_PLATFORM_STATUS,
    FREEFALL_MCP_TOOLS,
    FREEFALL_MODES,
    FREEFALL_PINNED_COMMIT,
    FREEFALL_UPSTREAM_REPO,
    FreefallActionError,
    FreefallExecutor,
    FreefallExecutorError,
    FreefallFrame,
    FreefallReadiness,
    FreefallSession,
    FreefallUnavailableError,
    action_to_freefall_lines,
    normalize_freefall_key,
    platform_support_declaration,
    probe_freefall_readiness,
)
from tapjury.device.freefall import PERMITTED_FREEFALL_VERBS, element_ref
from tapjury.shared.executor import Action, Element
from tapjury.shared.models import Acceptance, Case, EvidenceCheckpoint, Target, UserProfile

# A valid 1x1 transparent PNG, used only as placeholder evidence bytes in unit tests.
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class FakeFreefallBackend:
    """Unit-test double ONLY - not a real Freefall client and not desktop evidence.

    Simulates the three MCP tools the skeleton calls (observe/act/stop) in
    memory. It never touches a screen, input device or network.
    """

    def __init__(
        self,
        *,
        mode: str = "background",
        elements: list[Element] | None = None,
        text: str = "",
        closed: bool = False,
        close_works: bool = True,
    ) -> None:
        self.mode = mode
        self.elements = list(elements or [])
        self.text = text
        self.closed = closed
        self.close_works = close_works
        self.title = "Fake Test Window"
        self.act_lines: list[list[str]] = []
        self.observe_calls = 0
        self.stop_calls = 0
        self.raise_on_act: Exception | None = None

    def observe(self) -> FreefallFrame:
        self.observe_calls += 1
        if self.closed:
            return FreefallFrame(app_state="closed", mode=self.mode, label="Listening")
        return FreefallFrame(
            app_state="open",
            mode=self.mode,
            label="Listening",
            seq=1,
            title=self.title,
            text=self.text,
            elements=list(self.elements),
            screenshot_png=TINY_PNG,
        )

    def act(self, lines: list[str]):
        self.act_lines.append(list(lines))
        if self.raise_on_act is not None:
            raise self.raise_on_act
        if self.close_works:
            for line in lines:
                if line == "press cmd+q":
                    self.closed = True
                if line.startswith("open "):
                    self.closed = False
        return []

    def stop(self):
        self.stop_calls += 1
        return {"stopped": True}


def make_target(**overrides) -> Target:
    data = {
        "name": "本地桌面测试窗",
        "entry": "FixtureApp",
        "version": "A",
        "platform": "desktop",
        "environment": "local",
        "seed_scheme": "none",
    }
    data.update(overrides)
    return Target(**data)


def make_case(case_id: str = "D-01") -> Case:
    return Case(
        case_id=case_id,
        title="桌面测试用例",
        feature="测试",
        priority="P1",
        scope="must",
        user_id="U1",
        goal="完成桌面测试目标",
        preconditions="测试窗口就绪",
        acceptance=Acceptance(pass_when="通过", fail_when="失败", blocked_when="阻塞"),
        evidence_required=[EvidenceCheckpoint(id="check", when="最终画面")],
    )


def make_user(**overrides) -> UserProfile:
    data = {"user_id": "U1", "name": "测试用户", "persona": "谨慎"}
    data.update(overrides)
    return UserProfile(**data)


def make_session(tmp_path: Path, backend: FakeFreefallBackend, case_id: str = "D-01") -> FreefallSession:
    return FreefallSession(
        run_dir=tmp_path,
        target=make_target(),
        case_id=case_id,
        backend=backend,
    )


def ready_snapshot(**overrides) -> FreefallReadiness:
    data = {
        "app_path": "/Applications/Freefall.app",
        "app_installed": True,
        "cli_path": "/usr/local/bin/freefall",
        "readiness_file": "/tmp/readiness.json",
        "screen_recording": True,
        "accessibility": True,
        "microphone": "allowed",
        "problems": (),
        "blockers": (),
    }
    data.update(overrides)
    return FreefallReadiness(**data)


# --------------------------------------------------------------- constants
def test_pinned_upstream_constants_unit() -> None:
    assert FREEFALL_UPSTREAM_REPO == "walidboulanouar/freefall"
    assert FREEFALL_PINNED_COMMIT == "67d375713405aab12cea4bc5eadab121d822af71"
    assert len(FREEFALL_PINNED_COMMIT) == 40
    assert set(FREEFALL_PINNED_COMMIT) <= set("0123456789abcdef")
    assert FREEFALL_MCP_TOOLS == (
        "freefall_observe",
        "freefall_run_task",
        "freefall_task_status",
        "freefall_tasks",
        "freefall_act",
        "freefall_point",
        "freefall_decide",
        "freefall_stop",
        "freefall_set_mode",
    )
    assert FREEFALL_MODES == ("dry-run", "background", "drive", "guide")


def test_platform_declaration_stays_not_verified_unit() -> None:
    assert DESKTOP_PLATFORM_STATUS == "not_verified"
    declaration = platform_support_declaration()
    assert declaration == {
        "desktop": "not_verified",
        "android": "not_verified",
        "ios": "not_verified",
    }
    assert "tested_in_this_run" not in declaration.values()


# --------------------------------------------------------------- readiness
def test_probe_reports_missing_app_and_readiness_file_unit(tmp_path: Path) -> None:
    readiness = probe_freefall_readiness(
        home=tmp_path, app_path=tmp_path / "missing.app", cli=""
    )
    assert readiness.app_installed is False
    assert readiness.app_path is None
    assert readiness.cli_path == ""
    assert readiness.ready is False
    assert readiness.screen_recording is None
    joined = " | ".join(readiness.blockers)
    assert "Freefall.app is not installed" in joined
    assert "readiness.json" in joined
    assert readiness.to_dict()["platform_status"] == "not_verified"


def test_probe_reads_readiness_file_and_lists_permission_blockers_unit(tmp_path: Path) -> None:
    home = tmp_path / "home"
    app = tmp_path / "Freefall.app"
    app.mkdir(parents=True)
    status_dir = home / "Library" / "Application Support" / "Freefall"
    status_dir.mkdir(parents=True)
    (status_dir / "readiness.json").write_text(
        json.dumps(
            {
                "version": 1,
                "checked_at": "2026-12-22T00:00:00Z",
                "screen_recording": False,
                "accessibility": False,
                "microphone": "allowed",
                "problems": ["screen-recording", "accessibility"],
            }
        ),
        encoding="utf-8",
    )
    readiness = probe_freefall_readiness(home=home, app_path=app, cli="freefall")
    assert readiness.app_installed is True
    assert readiness.readiness_file is not None
    assert readiness.screen_recording is False
    assert readiness.accessibility is False
    assert readiness.microphone == "allowed"
    assert readiness.ready is False
    joined = " | ".join(readiness.blockers)
    assert "Screen Recording is not granted to Freefall.app" in joined
    assert "Accessibility" in joined
    assert "Freefall.app reports a problem: screen-recording" in joined


def test_probe_ready_when_app_and_permissions_recorded_unit(tmp_path: Path) -> None:
    home = tmp_path / "home"
    app = tmp_path / "Freefall.app"
    app.mkdir(parents=True)
    status_dir = home / "Library" / "Application Support" / "Freefall"
    status_dir.mkdir(parents=True)
    (status_dir / "readiness.json").write_text(
        json.dumps(
            {
                "version": 1,
                "checked_at": "2026-12-22T00:00:00Z",
                "screen_recording": True,
                "accessibility": True,
                "microphone": "not-asked",
                "problems": [],
            }
        ),
        encoding="utf-8",
    )
    readiness = probe_freefall_readiness(home=home, app_path=app, cli="freefall")
    assert readiness.ready is True
    assert readiness.blockers == ()
    # Readiness is local prerequisites only; desktop is still not verified.
    assert readiness.to_dict()["platform_status"] == "not_verified"


def test_probe_ignores_malformed_readiness_file_unit(tmp_path: Path) -> None:
    home = tmp_path / "home"
    status_dir = home / "Library" / "Application Support" / "Freefall"
    status_dir.mkdir(parents=True)
    (status_dir / "readiness.json").write_text("{not json", encoding="utf-8")
    readiness = probe_freefall_readiness(home=home, app_path=tmp_path / "x.app", cli="")
    assert readiness.readiness_file is None
    assert readiness.ready is False
    assert any("readiness.json" in blocker for blocker in readiness.blockers)


# ---------------------------------------------------------------- executor
def test_executor_rejects_non_desktop_target_unit(tmp_path: Path) -> None:
    web = Target(name="web", entry="http://127.0.0.1:1/", version="A", platform="web")
    with pytest.raises(FreefallExecutorError):
        FreefallExecutor(tmp_path, web)


def test_executor_rejects_blank_entry_unit(tmp_path: Path) -> None:
    with pytest.raises(FreefallExecutorError):
        FreefallExecutor(tmp_path, make_target(entry="   "))


def test_executor_start_session_raises_with_readiness_blockers_unit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "tapjury.device.freefall.probe_freefall_readiness",
        lambda: ready_snapshot(blockers=("Freefall.app is not installed",), app_installed=False),
    )
    executor = FreefallExecutor(tmp_path, make_target())
    with pytest.raises(FreefallUnavailableError) as excinfo:
        executor.start_session(make_case(), make_user())
    message = str(excinfo.value)
    assert "blocked" in message
    assert "Freefall.app is not installed" in message


def test_executor_never_returns_fake_session_even_when_ready_unit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tapjury.device.freefall.probe_freefall_readiness", lambda: ready_snapshot())
    executor = FreefallExecutor(tmp_path, make_target())
    with pytest.raises(FreefallUnavailableError) as excinfo:
        executor.start_session(make_case(), make_user())
    message = str(excinfo.value)
    assert "skeleton" in message
    assert "not_verified" in message


def test_executor_refuses_desktop_seeds_unit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tapjury.device.freefall.probe_freefall_readiness", lambda: ready_snapshot())
    executor = FreefallExecutor(tmp_path, make_target(seed_scheme="url-query-b64json"))
    with pytest.raises(FreefallUnavailableError) as excinfo:
        executor.start_session(make_case(), make_user())
    assert "seed" in str(excinfo.value)

    executor_none = FreefallExecutor(tmp_path, make_target())
    with pytest.raises(FreefallUnavailableError) as excinfo:
        executor_none.start_session(make_case(), make_user(seed={"title": "x"}))
    assert "seed" in str(excinfo.value)


# ----------------------------------------------------------- mapping helpers
def test_element_ref_maps_observation_ids_unit() -> None:
    assert element_ref("e1") == "#1"
    assert element_ref("e12") == "#12"
    for bad in ("", "1", "e0", "e01", "e1; rm -rf /", "#1", "e999999"):
        with pytest.raises(FreefallActionError):
            element_ref(bad)


def test_normalize_freefall_key_unit() -> None:
    assert normalize_freefall_key("Enter") == "return"
    assert normalize_freefall_key("Escape") == "escape"
    assert normalize_freefall_key("Backspace") == "delete"
    assert normalize_freefall_key("Cmd+A") == "cmd+a"
    assert normalize_freefall_key("Ctrl+Shift+Tab") == "control+shift+tab"
    assert normalize_freefall_key("ArrowDown") == "down"
    assert normalize_freefall_key("+") == "plus"
    assert normalize_freefall_key("Ctrl++") == "control+plus"
    for bad in ("", "Ctrl", "HyperKey", "Cmd+", "Enter\n", "Cmd+ A", "Cmd+Bogus"):
        with pytest.raises(FreefallActionError):
            normalize_freefall_key(bad)


def test_action_mapping_emits_only_permitted_single_step_lines_unit() -> None:
    assert action_to_freefall_lines(Action(type="click", target="e2")) == ["click #2"]
    assert action_to_freefall_lines(Action(type="fill", target="e1", text='say "hi" \\ ok')) == [
        'type #1 "say \\"hi\\" \\\\ ok"'
    ]
    assert action_to_freefall_lines(Action(type="press_key", key="Enter")) == ["press return"]
    assert action_to_freefall_lines(Action(type="wait")) == ["wait 250"]
    assert action_to_freefall_lines(Action(type="open_app"), app_entry="FixtureApp") == ['open "FixtureApp"']
    assert action_to_freefall_lines(Action(type="close_app")) == ["press cmd+q"]
    assert action_to_freefall_lines(Action(type="done", summary="完成了")) == []
    assert action_to_freefall_lines(Action(type="blocked", reason="看不到窗口")) == []

    for action, entry in (
        (Action(type="click", target="e1"), ""),
        (Action(type="fill", target="e1", text="abc"), ""),
        (Action(type="press_key", key="Tab"), ""),
        (Action(type="wait"), ""),
        (Action(type="open_app"), "FixtureApp"),
        (Action(type="close_app"), ""),
    ):
        for line in action_to_freefall_lines(action, app_entry=entry):
            assert "\n" not in line and "\r" not in line
            assert line.split(" ", 1)[0] in PERMITTED_FREEFALL_VERBS
    assert PERMITTED_FREEFALL_VERBS == frozenset({"click", "type", "press", "wait", "open"})
    assert not ({"shell", "exec", "sh", "bash", "run"} & PERMITTED_FREEFALL_VERBS)


def test_action_mapping_rejects_unsupported_and_unsafe_inputs_unit() -> None:
    with pytest.raises(FreefallActionError):
        action_to_freefall_lines(Action(type="select", target="e1", value="x"))
    with pytest.raises(FreefallActionError):
        action_to_freefall_lines(Action(type="fill", target="e1", text="line1\nline2"))
    with pytest.raises(FreefallActionError):
        action_to_freefall_lines(Action(type="fill", target="e1", text="tab\there"))
    with pytest.raises(FreefallActionError):
        action_to_freefall_lines(Action(type="fill", target="e1", text="x" * 2001))
    with pytest.raises(FreefallActionError):
        action_to_freefall_lines(Action(type="open_app"), app_entry="")
    with pytest.raises(FreefallActionError):
        action_to_freefall_lines(Action(type="open_app"), app_entry="App\nEvil")
    with pytest.raises(FreefallActionError):
        action_to_freefall_lines(Action(type="click", target="e1; rm -rf /"))
    with pytest.raises(FreefallActionError):
        action_to_freefall_lines(Action(type="click"))  # invalid: missing target


# ---------------------------------------------------------------- session
def test_session_implements_protocol_shape_unit(tmp_path: Path) -> None:
    session = make_session(tmp_path, FakeFreefallBackend())
    assert session.case_id == "D-01"
    for name in ("observe", "act", "stop", "close"):
        assert callable(getattr(session, name))


def test_session_observe_writes_png_evidence_and_truncates_text_unit(tmp_path: Path) -> None:
    backend = FakeFreefallBackend(
        elements=[Element(id="e1", role="button", name="保存"), Element(id="e2", role="textbox", name="标题", value="旧标题")],
        text="界" * 9000,
    )
    session = make_session(tmp_path, backend)
    obs = session.observe(0)
    assert obs.step == 0
    assert obs.app_state == "open"
    assert obs.url == ""
    assert obs.title == "Fake Test Window"
    assert obs.screenshot == "evidence/D-01/step-0000.png"
    shot = tmp_path / "evidence" / "D-01" / "step-0000.png"
    assert shot.is_file() and shot.read_bytes() == TINY_PNG
    assert len(obs.text) == 8000
    assert [element.id for element in obs.elements] == ["e1", "e2"]
    assert obs.elements[1].value == "旧标题"


def test_session_observe_closed_frame_unit(tmp_path: Path) -> None:
    session = make_session(tmp_path, FakeFreefallBackend(closed=True))
    obs = session.observe(3)
    assert obs.app_state == "closed"
    assert obs.url == "" and obs.title == "" and obs.text == ""
    assert obs.elements == []
    assert obs.screenshot is None
    assert not (tmp_path / "evidence" / "D-01" / "step-0003.png").exists()


def test_session_observe_rejects_non_png_screenshot_unit(tmp_path: Path) -> None:
    class JpegBackend(FakeFreefallBackend):
        def observe(self) -> FreefallFrame:
            return FreefallFrame(app_state="open", mode="background", screenshot_png=b"\xff\xd8\xff\xe0jpeg")

    session = make_session(tmp_path, JpegBackend())
    with pytest.raises(FreefallExecutorError) as excinfo:
        session.observe(0)
    assert "PNG" in str(excinfo.value)


def test_session_dry_run_and_guide_never_report_real_actions_unit(tmp_path: Path) -> None:
    for mode in ("dry-run", "guide"):
        backend = FakeFreefallBackend(mode=mode, elements=[Element(id="e1", role="button", name="保存")])
        session = make_session(tmp_path, backend)
        session.observe(0)
        result = session.act(Action(type="click", target="e1"), 1)
        assert result.ok is False
        assert "no real UI action was performed" in (result.error or "")
        assert backend.act_lines == []
        assert result.observation is not None


def test_session_click_uses_latest_observation_and_rejects_stale_unit(tmp_path: Path) -> None:
    backend = FakeFreefallBackend(elements=[Element(id="e1", role="button", name="保存")])
    session = make_session(tmp_path, backend)
    session.observe(0)

    stale = session.act(Action(type="click", target="e99"), 1)
    assert stale.ok is False
    assert (stale.error or "").startswith("stale target:")
    assert backend.act_lines == []
    assert stale.observation is not None and stale.observation.step == 1

    ok = session.act(Action(type="click", target="e1"), 2)
    assert ok.ok is True
    assert backend.act_lines == [["click #1"]]
    assert ok.observation is not None
    assert (tmp_path / "evidence" / "D-01" / "step-0002.png").is_file()


def test_session_fill_and_press_key_and_wait_unit(tmp_path: Path) -> None:
    backend = FakeFreefallBackend(elements=[Element(id="e1", role="textbox", name="标题")])
    session = make_session(tmp_path, backend)
    session.observe(0)

    filled = session.act(Action(type="fill", target="e1", text='新 "标题"'), 1)
    assert filled.ok is True
    assert backend.act_lines[-1] == ['type #1 "新 \\"标题\\""']

    bad = session.act(Action(type="fill", target="e1", text="两行\n文字"), 2)
    assert bad.ok is False
    assert "line break" in (bad.error or "")
    assert len(backend.act_lines) == 1

    pressed = session.act(Action(type="press_key", key="Cmd+A"), 3)
    assert pressed.ok is True
    assert backend.act_lines[-1] == ["press cmd+a"]

    waited = session.act(Action(type="wait"), 4)
    assert waited.ok is True
    assert backend.act_lines[-1] == ["wait 250"]

    selected = session.act(Action(type="select", target="e1", value="x"), 5)
    assert selected.ok is False
    assert "select" in (selected.error or "")


def test_session_close_and_reopen_app_unit(tmp_path: Path) -> None:
    backend = FakeFreefallBackend(close_works=True)
    session = make_session(tmp_path, backend)
    session.observe(0)

    closed = session.act(Action(type="close_app"), 1)
    assert closed.ok is True
    assert closed.observation is not None and closed.observation.app_state == "closed"
    assert backend.act_lines[-1] == ["press cmd+q"]

    while_closed = session.act(Action(type="click", target="e1"), 2)
    assert while_closed.ok is False
    assert "app is closed" in (while_closed.error or "")

    reopened = session.act(Action(type="open_app"), 3)
    assert reopened.ok is True
    assert reopened.observation is not None and reopened.observation.app_state == "open"
    assert backend.act_lines[-1] == ['open "FixtureApp"']


def test_session_close_app_reports_unconfirmed_quit_unit(tmp_path: Path) -> None:
    backend = FakeFreefallBackend(close_works=False)
    session = make_session(tmp_path, backend)
    session.observe(0)
    result = session.act(Action(type="close_app"), 1)
    assert result.ok is False
    assert "did not close" in (result.error or "")
    assert result.observation is not None and result.observation.app_state == "open"


def test_session_done_and_blocked_do_not_call_act_unit(tmp_path: Path) -> None:
    backend = FakeFreefallBackend()
    session = make_session(tmp_path, backend)
    done = session.act(Action(type="done", summary="完成"), 1)
    blocked = session.act(Action(type="blocked", reason="无法继续"), 2)
    assert done.ok is True and blocked.ok is True
    assert backend.act_lines == []
    assert done.observation is not None and blocked.observation is not None


def test_session_backend_error_and_invalid_action_return_ok_false_unit(tmp_path: Path) -> None:
    backend = FakeFreefallBackend(elements=[Element(id="e1", role="button", name="保存")])
    backend.raise_on_act = RuntimeError("freefall backend failed")
    session = make_session(tmp_path, backend)
    session.observe(0)
    result = session.act(Action(type="click", target="e1"), 1)
    assert result.ok is False
    assert "freefall backend failed" in (result.error or "")
    assert result.observation is not None

    invalid = session.act(Action(type="click"), 2)
    assert invalid.ok is False
    assert "invalid action" in (invalid.error or "")


def test_session_stop_blocks_further_actions_and_calls_backend_stop_unit(tmp_path: Path) -> None:
    backend = FakeFreefallBackend(elements=[Element(id="e1", role="button", name="保存")])
    session = make_session(tmp_path, backend)
    session.observe(0)
    session.stop()
    assert backend.stop_calls == 1
    result = session.act(Action(type="click", target="e1"), 1)
    assert result.ok is False
    assert result.error == "session stopped"
    assert backend.act_lines == []


def test_session_close_is_idempotent_unit(tmp_path: Path) -> None:
    session = make_session(tmp_path, FakeFreefallBackend())
    session.close()
    session.close()
    obs = session.observe(0)
    assert obs.app_state == "closed"
    result = session.act(Action(type="wait"), 1)
    assert result.ok is False
    assert result.error == "session is closed"
