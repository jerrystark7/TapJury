"""Runner `frame` live-event tests (docs/contracts-v3 §7, T-030R R2).

非实机证据 / NOT real-device evidence: fake WebExecutor and scripted fake LLM
only. No Chrome, real product or real model endpoint is involved.
"""
from __future__ import annotations

import time
from pathlib import Path

from fakes import (
    FakeExecutor,
    FakeSession,
    ScriptedLLM,
    case_dict,
    generic_blocked_judge,
    generic_done_operator,
    generic_pass_judge,
    plan_dict,
    write_plan,
)
from tapjury.core import run_plan
from tapjury.shared.live import LIVE_EVENT_TYPES, read_events

FRAME_PATH = "live/frames/N-01/f-000001.jpg"
FRAME_TS_MS = 1797920000123


class FrameFakeSession(FakeSession):
    """Fake session that fires the executor's on_frame callback during observe."""

    def observe(self, step: int):
        observation = super().observe(step)
        if self.case_id != "N-01":
            return observation
        executor = self.executor
        with executor.lock:
            if executor.frame_fired:
                return observation
            executor.frame_fired = True
        if executor.on_frame is not None:
            executor.on_frame("N-01", FRAME_PATH, FRAME_TS_MS)
            with executor.lock:
                executor.frame_callbacks += 1
        return observation


class FrameFakeWebExecutor(FakeExecutor):
    """Stand-in for tapjury.web.WebExecutor accepting the on_frame kwarg."""

    def __init__(self, run_dir, target, on_frame=None) -> None:
        super().__init__(entry=target.entry)
        self.run_dir = run_dir
        self.target = target
        self.on_frame = on_frame
        self.frame_fired = False
        self.frame_callbacks = 0

    def start_session(self, case, user):
        session = super().start_session(case, user)
        return FrameFakeSession(self, case, user)


def _plan(case_ids: list[str]) -> dict:
    return plan_dict(
        cases=[case_dict(case_id, markers=False) for case_id in case_ids],
        markers=False,
    )


def _single_run(tmp_path: Path, run_id: str):
    return run_plan(
        write_plan(tmp_path, _plan(["N-01"])),
        tmp_path / "runs",
        run_id=run_id,
        max_steps=2,
        llm=ScriptedLLM(
            operator=generic_done_operator,
            judge=generic_pass_judge,
        ),
    )


def test_runner_emits_frame_events_from_executor_callback(
    tmp_path: Path, monkeypatch
) -> None:
    import tapjury.web

    monkeypatch.setattr(tapjury.web, "WebExecutor", FrameFakeWebExecutor)

    outcome = _single_run(tmp_path, "r-frame")
    assert outcome.exit_code == 0
    assert outcome.status == "completed"

    events = read_events(outcome.run_dir)
    assert events
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert all(event["type"] in LIVE_EVENT_TYPES for event in events)
    assert all(event["run_id"] == "r-frame" for event in events)

    frame_events = [event for event in events if event["type"] == "frame"]
    assert len(frame_events) == 1
    frame = frame_events[0]
    assert frame["case_id"] == "N-01"
    assert frame["data"] == {"path": FRAME_PATH, "ts_ms": FRAME_TS_MS}
    # Fired during observe (outside act): emitted immediately, before action.
    action_event = next(event for event in events if event["type"] == "action")
    assert frame["seq"] < action_event["seq"]


def test_frame_callback_swallows_journal_emit_errors(
    tmp_path: Path, monkeypatch
) -> None:
    import tapjury.web
    import tapjury.core.runner as runner_module

    monkeypatch.setattr(tapjury.web, "WebExecutor", FrameFakeWebExecutor)

    original_emit = runner_module.LiveJournal.emit

    def failing_frame_emit(self, event_type, *args, **kwargs):
        if event_type == "frame":
            raise RuntimeError("journal closed or broken")
        return original_emit(self, event_type, *args, **kwargs)

    monkeypatch.setattr(
        runner_module.LiveJournal, "emit", failing_frame_emit
    )

    outcome = _single_run(tmp_path, "r-frame-error")
    assert outcome.exit_code == 0
    assert outcome.status == "completed"

    events = read_events(outcome.run_dir)
    assert events
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert [event for event in events if event["type"] == "frame"] == []
    assert events[0]["type"] == "run_started"
    assert events[-1]["type"] == "run_finished"
    assert events[-1]["data"]["status"] == "completed"


class ScriptedFramesSession(FakeSession):
    """Fake session that fires executor.on_frame during act/observe."""

    def observe(self, step: int):
        observation = super().observe(step)
        self.executor.fire_frames(self.case_id, self.executor.observe_frames)
        return observation

    def act(self, action, step: int):
        executor = self.executor
        if executor.act_delay:
            time.sleep(executor.act_delay)
        executor.fire_frames(self.case_id, executor.act_frames_for(self.case_id))
        if executor.act_error is not None:
            raise executor.act_error
        if executor.act_returns_none:
            return None
        return super().act(action, step)


class ScriptedFramesWebExecutor(FakeExecutor):
    """Stand-in WebExecutor accepting on_frame and scripted frame timings."""

    def __init__(
        self,
        run_dir,
        target,
        on_frame=None,
        *,
        act_frames=(),
        observe_frames=(),
        frames_by_case=None,
        act_error=None,
        act_returns_none=False,
        act_delay=0.0,
    ) -> None:
        super().__init__(entry=target.entry)
        self.run_dir = run_dir
        self.target = target
        self.on_frame = on_frame
        self.act_frames = tuple(act_frames)
        self.observe_frames = tuple(observe_frames)
        self.frames_by_case = {
            key: tuple(value) for key, value in (frames_by_case or {}).items()
        }
        self.act_error = act_error
        self.act_returns_none = act_returns_none
        self.act_delay = act_delay
        self.fired: list[tuple[str, str, int]] = []

    def act_frames_for(self, case_id: str) -> tuple[tuple[str, int], ...]:
        if case_id in self.frames_by_case:
            return self.frames_by_case[case_id]
        return self.act_frames

    def fire_frames(self, case_id: str, frames) -> None:
        if self.on_frame is None:
            return
        for rel_path, ts_ms in frames:
            self.fired.append((case_id, rel_path, ts_ms))
            self.on_frame(case_id, rel_path, ts_ms)

    def start_session(self, case, user):
        return ScriptedFramesSession(self, case, user)


def _install_web_executor(monkeypatch, **kwargs) -> None:
    import tapjury.web

    def factory(run_dir, target, on_frame=None):
        return ScriptedFramesWebExecutor(
            run_dir, target, on_frame=on_frame, **kwargs
        )

    monkeypatch.setattr(tapjury.web, "WebExecutor", factory)


def _run_with_frames(
    tmp_path: Path,
    run_id: str,
    monkeypatch,
    *,
    case_ids: list[str] | None = None,
    operator=generic_done_operator,
    judge=generic_pass_judge,
    **executor_kwargs,
):
    _install_web_executor(monkeypatch, **executor_kwargs)
    case_ids = case_ids or ["N-01"]
    cases = [
        case_dict(
            case_id,
            user_id=f"U{index + 1}",
            markers=False,
        )
        for index, case_id in enumerate(case_ids)
    ]
    return run_plan(
        write_plan(tmp_path, plan_dict(cases=cases, markers=False)),
        tmp_path / "runs",
        run_id=run_id,
        max_steps=2,
        llm=ScriptedLLM(operator=operator, judge=judge),
    )


def _case_events(events: list[dict], case_id: str) -> list[dict]:
    return [event for event in events if event["case_id"] == case_id]


def _by_type(events: list[dict], event_type: str) -> list[dict]:
    return [event for event in events if event["type"] == event_type]


ACT_FRAMES = [
    ("live/frames/N-01/f-000010.jpg", 1797920001001),
    ("live/frames/N-01/f-000011.jpg", 1797920001102),
    ("live/frames/N-01/f-000012.jpg", 1797920001203),
]


def test_act_frames_are_buffered_between_action_and_observation(
    tmp_path: Path, monkeypatch
) -> None:
    outcome = _run_with_frames(
        tmp_path, "r-frame-act-order", monkeypatch, act_frames=ACT_FRAMES
    )
    assert outcome.exit_code == 0
    assert outcome.status == "completed"

    events = read_events(outcome.run_dir)
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    cevents = _case_events(events, "N-01")
    actions = _by_type(cevents, "action")
    assert len(actions) == 1
    action = actions[0]
    assert action["data"]["step"] == 1
    assert action["data"]["ok"] is True

    frames = _by_type(cevents, "frame")
    assert len(frames) == len(ACT_FRAMES)
    assert [frame["data"] for frame in frames] == [
        {"path": rel_path, "ts_ms": ts_ms} for rel_path, ts_ms in ACT_FRAMES
    ]
    assert all(frame["case_id"] == "N-01" for frame in frames)

    observations = _by_type(cevents, "observation")
    obs_after_action = [obs for obs in observations if obs["seq"] > action["seq"]]
    assert len(obs_after_action) == 1
    observation = obs_after_action[0]
    assert observation["data"]["step"] == 1

    frame_seqs = [frame["seq"] for frame in frames]
    assert frame_seqs == sorted(frame_seqs)
    assert all(action["seq"] < seq < observation["seq"] for seq in frame_seqs)


def test_act_frames_flushed_after_action_when_act_raises(
    tmp_path: Path, monkeypatch
) -> None:
    frames = ACT_FRAMES[:2]
    outcome = _run_with_frames(
        tmp_path,
        "r-frame-act-error",
        monkeypatch,
        act_frames=frames,
        act_error=RuntimeError("boom during act"),
        judge=generic_blocked_judge,
    )
    assert outcome.status == "completed"

    events = read_events(outcome.run_dir)
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    cevents = _case_events(events, "N-01")
    actions = _by_type(cevents, "action")
    assert len(actions) == 1
    action = actions[0]
    assert action["data"]["ok"] is False
    assert "executor error" in action["data"]["error"]

    emitted = _by_type(cevents, "frame")
    assert [frame["data"] for frame in emitted] == [
        {"path": rel_path, "ts_ms": ts_ms} for rel_path, ts_ms in frames
    ]
    assert all(frame["seq"] > action["seq"] for frame in emitted)
    assert [frame["seq"] for frame in emitted] == sorted(
        frame["seq"] for frame in emitted
    )
    assert events[-1]["type"] == "run_finished"


def test_act_frames_flushed_after_action_when_act_returns_none(
    tmp_path: Path, monkeypatch
) -> None:
    frames = ACT_FRAMES[:1]
    outcome = _run_with_frames(
        tmp_path,
        "r-frame-act-none",
        monkeypatch,
        act_frames=frames,
        act_returns_none=True,
        judge=generic_blocked_judge,
    )
    assert outcome.status == "completed"

    events = read_events(outcome.run_dir)
    cevents = _case_events(events, "N-01")
    action = next(event for event in cevents if event["type"] == "action")
    assert action["data"]["ok"] is False
    assert "执行器未返回结果" in action["data"]["error"]
    emitted = _by_type(cevents, "frame")
    assert [frame["data"] for frame in emitted] == [
        {"path": rel_path, "ts_ms": ts_ms} for rel_path, ts_ms in frames
    ]
    assert emitted[0]["seq"] > action["seq"]


def test_observe_frames_still_emit_immediately(
    tmp_path: Path, monkeypatch
) -> None:
    observe_frames = [
        ("live/frames/N-01/f-000001.jpg", 1797920000123),
        ("live/frames/N-01/f-000002.jpg", 1797920000224),
    ]
    outcome = _run_with_frames(
        tmp_path,
        "r-frame-observe",
        monkeypatch,
        observe_frames=observe_frames,
        act_frames=ACT_FRAMES[:1],
    )
    assert outcome.exit_code == 0

    events = read_events(outcome.run_dir)
    cevents = _case_events(events, "N-01")
    action = next(event for event in cevents if event["type"] == "action")
    frames = _by_type(cevents, "frame")
    observe_emitted = [
        frame for frame in frames if frame["seq"] < action["seq"]
    ]
    act_emitted = [frame for frame in frames if frame["seq"] > action["seq"]]
    assert [frame["data"] for frame in observe_emitted] == [
        {"path": rel_path, "ts_ms": ts_ms} for rel_path, ts_ms in observe_frames
    ]
    assert [frame["data"] for frame in act_emitted] == [
        {"path": ACT_FRAMES[0][0], "ts_ms": ACT_FRAMES[0][1]}
    ]


def test_act_frames_are_case_isolated_across_concurrent_cases(
    tmp_path: Path, monkeypatch
) -> None:
    frames_by_case = {
        "N-01": ACT_FRAMES[:3],
        "N-02": [
            ("live/frames/N-02/f-000020.jpg", 1797920002001),
            ("live/frames/N-02/f-000021.jpg", 1797920002102),
        ],
    }
    outcome = _run_with_frames(
        tmp_path,
        "r-frame-concurrent",
        monkeypatch,
        case_ids=["N-01", "N-02"],
        frames_by_case=frames_by_case,
        act_delay=0.02,
    )
    assert outcome.exit_code == 0

    events = read_events(outcome.run_dir)
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    for case_id, expected in frames_by_case.items():
        cevents = _case_events(events, case_id)
        action = next(event for event in cevents if event["type"] == "action")
        frames = _by_type(cevents, "frame")
        assert [frame["data"] for frame in frames] == [
            {"path": rel_path, "ts_ms": ts_ms} for rel_path, ts_ms in expected
        ]
        observation = next(
            event
            for event in cevents
            if event["type"] == "observation" and event["seq"] > action["seq"]
        )
        assert all(
            action["seq"] < frame["seq"] < observation["seq"]
            for frame in frames
        )
        assert [frame["seq"] for frame in frames] == sorted(
            frame["seq"] for frame in frames
        )


def test_act_frame_flush_swallows_journal_emit_errors(
    tmp_path: Path, monkeypatch
) -> None:
    import tapjury.core.runner as runner_module

    original_emit = runner_module.LiveJournal.emit

    def failing_frame_emit(self, event_type, *args, **kwargs):
        if event_type == "frame":
            raise RuntimeError("journal broken during flush")
        return original_emit(self, event_type, *args, **kwargs)

    monkeypatch.setattr(runner_module.LiveJournal, "emit", failing_frame_emit)
    outcome = _run_with_frames(
        tmp_path, "r-frame-flush-error", monkeypatch, act_frames=ACT_FRAMES
    )
    assert outcome.exit_code == 0
    assert outcome.status == "completed"

    events = read_events(outcome.run_dir)
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert _by_type(events, "frame") == []
    assert events[-1]["type"] == "run_finished"
    assert events[-1]["data"]["status"] == "completed"


def test_action_frame_buffer_unit_isolation() -> None:
    from tapjury.core.runner import _ActionFrameBuffer

    buffer = _ActionFrameBuffer()
    assert buffer.append("N-01", "a.jpg", 1) is False
    assert buffer.end("N-01") == []

    buffer.begin("N-01")
    buffer.begin("N-02")
    assert buffer.append("N-01", "a.jpg", 10) is True
    assert buffer.append("N-02", "b.jpg", 20) is True
    assert buffer.append("N-03", "c.jpg", 30) is False
    assert buffer.end("N-02") == [("b.jpg", 20)]
    # N-02 is no longer acting; callbacks emit immediately again.
    assert buffer.append("N-02", "d.jpg", 40) is False
    assert buffer.end("N-01") == [("a.jpg", 10)]
    assert buffer.end("N-01") == []
    assert buffer.append("N-01", "e.jpg", 50) is False
