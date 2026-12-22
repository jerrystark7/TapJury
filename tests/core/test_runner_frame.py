"""Runner `frame` live-event tests (docs/contracts-v3 §7, T-030R R2).

非实机证据 / NOT real-device evidence: fake WebExecutor and scripted fake LLM
only. No Chrome, real product or real model endpoint is involved.
"""
from __future__ import annotations

from pathlib import Path

from fakes import (
    FakeExecutor,
    FakeSession,
    ScriptedLLM,
    case_dict,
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
