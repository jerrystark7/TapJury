"""Unit tests for stop control, NOT_RUN and unconfigured-model behaviour.

非实机证据 / NOT real-device evidence: fake executor and scripted fake LLM only;
no Chrome, real product or real model endpoint is involved.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from fakes import (
    FakeExecutor,
    ScriptedLLM,
    case_dict,
    checkpoints_from_judge_content,
    generic_blocked_judge,
    generic_pass_judge,
    judge_reply,
    operator_reply,
    plan_dict,
    write_control,
    write_plan,
)
from tapjury.core import run_plan
from tapjury.shared.models import Plan

ENV_NAMES = (
    "TAPJURY_LLM_BASE_URL",
    "ANTHROPIC_BASE_URL",
    "TAPJURY_LLM_TOKEN",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_API_KEY",
    "TAPJURY_LLM_MODEL",
    "ANTHROPIC_MODEL",
    "TAPJURY_LLM_TIMEOUT",
)


def multi_plan(case_ids: list[str], *, explore: list[str] | None = None) -> dict:
    users = [
        {"user_id": "U1", "name": "新手", "persona": "谨慎，先读提示", "seed": {"notes": []}},
        {"user_id": "U2", "name": "高频用户", "persona": "熟练、节奏快"},
    ]
    cases = [
        case_dict(
            case_id,
            user_id="U1" if index % 2 == 0 else "U2",
            markers=False,
            checkpoints=[{"id": f"cp_{case_id}", "when": f"检查点 {case_id}"}],
        )
        for index, case_id in enumerate(case_ids)
    ]
    for index, case_id in enumerate(explore or []):
        cases.append(
            case_dict(
                case_id,
                user_id="U1" if index % 2 == 0 else "U2",
                scope="explore",
                priority="P2",
                markers=False,
                checkpoints=[{"id": f"cp_{case_id}", "when": f"检查点 {case_id}"}],
            )
        )
    return plan_dict(cases=cases, users=users, markers=False)


def read_trace(run_dir: Path, case_id: str) -> list[dict]:
    path = run_dir / "sessions" / case_id / "trace.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def clear_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_stop_event_preset_marks_all_cases_not_run_and_touches_no_session(
    tmp_path: Path,
) -> None:
    stop_event = threading.Event()
    stop_event.set()
    executor = FakeExecutor()
    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called"),
        judge=lambda info: pytest.fail("judge must not be called"),
    )
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(["N-01", "N-02"], explore=["E-01"])),
        tmp_path / "runs",
        run_id="r-stop-preset",
        executor=executor,
        llm=llm,
        stop_event=stop_event,
    )
    assert outcome.status == "stopped"
    assert outcome.exit_code == 2
    assert outcome.run_dir == tmp_path / "runs" / "r-stop-preset"
    assert executor.started == []
    assert executor.action_log == []
    assert not llm.calls
    assert [v["result"] for v in outcome.verdicts] == ["NOT_RUN", "NOT_RUN"]
    for verdict in outcome.verdicts:
        assert verdict["reason"] == "停止时尚未开始"
        assert verdict["missing"] == []
        assert verdict["evidence"] == []
        assert verdict["issue"] is None
        assert verdict["operator"]["finished_by"] == "stopped"
    run_meta = read_json(outcome.run_dir / "run.json")
    assert run_meta["status"] == "stopped"
    assert run_meta["stop_reason"] == "signal:SIGINT"
    assert run_meta["cases_planned"] == ["N-01", "N-02"]
    assert run_meta["cases_run"] == []
    assert not (outcome.run_dir / "sessions" / "N-01").exists()
    assert not (outcome.run_dir / "sessions" / "E-01").exists()
    saved = read_json(outcome.run_dir / "verdicts.json")
    assert [v["case_id"] for v in saved["verdicts"]] == ["N-01", "N-02"]


def test_control_stop_all_stops_running_cases_and_marks_queued_case_not_run(
    tmp_path: Path,
) -> None:
    case_ids = [f"N-0{i}" for i in range(1, 5)]
    run_dir = tmp_path / "runs" / "r-stop-all"
    first_three = {"N-01", "N-02", "N-03"}
    barrier = threading.Barrier(3)
    write_lock = threading.Lock()
    written = {"value": False}

    def observe_hook(session, step: int) -> None:
        if step == 0 and session.case_id in first_three:
            barrier.wait(timeout=5)

    def operator(info) -> str:
        with write_lock:
            if not written["value"]:
                write_control(run_dir, "stop_all")
                written["value"] = True
        return operator_reply("等待", {"type": "wait"})

    llm = ScriptedLLM(operator=operator, judge=generic_blocked_judge)
    executor = FakeExecutor(observe_hook=observe_hook)
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(case_ids)),
        tmp_path / "runs",
        run_id="r-stop-all",
        executor=executor,
        llm=llm,
    )
    assert outcome.status == "stopped"
    assert outcome.exit_code == 2
    results = {v["case_id"]: v for v in outcome.verdicts}
    assert list(results) == case_ids
    assert results["N-04"]["result"] == "NOT_RUN"
    assert results["N-04"]["reason"] == "停止时尚未开始"
    assert results["N-04"]["operator"]["finished_by"] == "stopped"
    assert not (run_dir / "sessions" / "N-04").exists()
    for case_id in ("N-01", "N-02", "N-03"):
        verdict = results[case_id]
        assert verdict["result"] == "BLOCKED"
        assert verdict["missing"]
        assert verdict["operator"]["finished_by"] == "stopped"
        events = read_trace(run_dir, case_id)
        stopped_events = [e for e in events if e["kind"] == "event" and e["event"] == "stopped"]
        assert len(stopped_events) == 1
        assert stopped_events[0]["detail"] == "control:stop_all"
        # A case stopped before its decision has no action event; one stopped
        # after the decision records action(ok=false, "stopped before action").
        actions = [e for e in events if e["kind"] == "action"]
        assert all(e["ok"] is False for e in actions)
        assert all(e["error"] == "stopped before action" for e in actions)
        # The proposed action after stop was never executed.
        assert not any(e["step"] == 1 and e["kind"] == "observation" for e in events)
        meta = read_json(run_dir / "sessions" / case_id / "session.json")
        assert meta["status"] == "stopped"
        assert meta["finish_reason"] == "stopped"
    assert executor.action_log == []
    run_meta = read_json(run_dir / "run.json")
    assert run_meta["status"] == "stopped"
    assert run_meta["stop_reason"] == "control:stop_all"
    assert run_meta["cases_run"] == ["N-01", "N-02", "N-03"]


def test_control_stop_case_stops_only_target_case(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs" / "r-stop-case"
    lock = threading.Lock()
    written = {"value": False}

    def operator(info) -> str:
        if "case=N-01" in info.content:
            with lock:
                if not written["value"]:
                    write_control(run_dir, "stop_case", "N-01")
                    written["value"] = True
            return operator_reply("等待", {"type": "wait"})
        if "（还没有动作记录）" in info.content:
            return operator_reply("等待", {"type": "wait"})
        return operator_reply("完成", {"type": "done", "summary": "N-02 完成"})

    def judge(info) -> str:
        if "finish_reason: stopped" in info.content:
            return judge_reply("BLOCKED", "被停止，证据不足", missing=["缺少重开后的观察"])
        return generic_pass_judge(info)

    llm = ScriptedLLM(operator=operator, judge=judge)
    executor = FakeExecutor()
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(["N-01", "N-02"])),
        tmp_path / "runs",
        run_id="r-stop-case",
        executor=executor,
        llm=llm,
    )
    results = {v["case_id"]: v for v in outcome.verdicts}
    assert results["N-01"]["result"] == "BLOCKED"
    assert results["N-01"]["operator"]["finished_by"] == "stopped"
    assert results["N-02"]["result"] == "PASS"
    assert results["N-02"]["operator"]["finished_by"] == "done"
    assert outcome.status == "stopped"
    assert outcome.exit_code == 2
    run_meta = read_json(run_dir / "run.json")
    assert run_meta["status"] == "stopped"
    assert run_meta["stop_reason"] == "control:stop_case:N-01"

    events_n01 = read_trace(run_dir, "N-01")
    stopped_events = [e for e in events_n01 if e["kind"] == "event" and e["event"] == "stopped"]
    assert stopped_events and stopped_events[0]["detail"] == "control:stop_case:N-01"
    assert not any(a["case_id"] == "N-01" for a in executor.action_log)
    assert any(a["case_id"] == "N-02" for a in executor.action_log)
    sessions = {s.case_id: s for s in executor.sessions}
    assert sessions["N-01"].stop_called is True
    assert sessions["N-02"].stop_called is False
    meta_n02 = read_json(run_dir / "sessions" / "N-02" / "session.json")
    assert meta_n02["finish_reason"] == "done"
    assert meta_n02["status"] == "finished"


def test_control_stop_case_on_queued_case_marks_not_run_others_pass(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs" / "r-stop-queued"
    control_written = threading.Event()
    lock = threading.Lock()

    def operator(info) -> str:
        if not control_written.is_set():
            with lock:
                if not control_written.is_set():
                    write_control(run_dir, "stop_case", "N-04")
                    control_written.set()
        control_written.wait(timeout=5)
        if "（还没有动作记录）" in info.content:
            return operator_reply("等待", {"type": "wait"})
        return operator_reply("完成", {"type": "done", "summary": "完成"})

    llm = ScriptedLLM(operator=operator, judge=generic_pass_judge)
    executor = FakeExecutor()
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(["N-01", "N-02", "N-03", "N-04"])),
        tmp_path / "runs",
        run_id="r-stop-queued",
        executor=executor,
        llm=llm,
    )
    results = {v["case_id"]: v for v in outcome.verdicts}
    assert results["N-04"]["result"] == "NOT_RUN"
    assert results["N-04"]["reason"] == "停止时尚未开始"
    assert results["N-04"]["operator"]["finished_by"] == "stopped"
    for case_id in ("N-01", "N-02", "N-03"):
        assert results[case_id]["result"] == "PASS"
    assert "N-04" not in executor.started
    assert not (run_dir / "sessions" / "N-04").exists()
    assert outcome.status == "stopped"
    assert outcome.exit_code == 2
    run_meta = read_json(run_dir / "run.json")
    assert run_meta["stop_reason"] == "control:stop_case:N-04"
    assert run_meta["cases_run"] == ["N-01", "N-02", "N-03"]
    assert len(llm.judge_calls()) == 3


def test_stop_event_set_during_initial_observation_stops_before_any_model_decision(
    tmp_path: Path,
) -> None:
    stop_event = threading.Event()

    def observe_hook(session, step: int) -> None:
        if step == 0:
            stop_event.set()

    def judge(info) -> str:
        return judge_reply("BLOCKED", "停止时证据不足", missing=["未完成重开观察"])

    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called after stop"),
        judge=judge,
    )
    executor = FakeExecutor(observe_hook=observe_hook)
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(["N-01"])),
        tmp_path / "runs",
        run_id="r-stop-early",
        executor=executor,
        llm=llm,
        stop_event=stop_event,
    )
    assert outcome.status == "stopped"
    assert outcome.exit_code == 2
    assert not llm.operator_calls()
    assert len(llm.judge_calls()) == 1
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["operator"]["finished_by"] == "stopped"
    assert verdict["missing"]
    events = read_trace(outcome.run_dir, "N-01")
    assert [e["kind"] for e in events] == ["event", "observation", "event", "event"]
    assert events[0]["event"] == "session_start"
    assert events[2]["event"] == "stopped" and events[2]["detail"] == "signal:SIGINT"
    assert events[3]["event"] == "session_end"
    meta = read_json(outcome.run_dir / "sessions" / "N-01" / "session.json")
    assert meta["status"] == "stopped"
    assert meta["finish_reason"] == "stopped"
    assert meta["steps"] == 0
    assert read_json(outcome.run_dir / "run.json")["stop_reason"] == "signal:SIGINT"
    assert executor.action_log == []


def test_unconfigured_model_blocks_all_cases_without_any_ui_action(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    executor = FakeExecutor()
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(["N-01", "N-02"], explore=["E-01"])),
        tmp_path / "runs",
        run_id="r-nomodel",
        executor=executor,
        llm=None,
    )
    assert outcome.status == "completed"
    assert outcome.exit_code == 2
    assert executor.started == []
    assert executor.action_log == []
    assert [v["case_id"] for v in outcome.verdicts] == ["N-01", "N-02"]
    for verdict in outcome.verdicts:
        assert verdict["result"] == "BLOCKED"
        assert verdict["reason"].startswith("模型不可用：未配置")
        assert verdict["missing"]
        assert verdict["evidence"] == []
        assert verdict["ux_findings"] == []
        assert verdict["issue"] is None
        assert verdict["operator"]["finished_by"] == "llm_error"

    run_dir = outcome.run_dir
    assert read_json(run_dir / "run.json")["status"] == "completed"
    assert read_json(run_dir / "run.json")["cases_run"] == ["N-01", "N-02"]
    assert read_json(run_dir / "run.json")["cases_planned"] == ["N-01", "N-02"]
    for case_id in ("N-01", "N-02"):
        events = read_trace(run_dir, case_id)
        assert [e["kind"] for e in events] == ["event", "event"]
        assert events[0]["event"] == "llm_error" and events[0]["step"] == 0
        assert events[0]["detail"].startswith("模型不可用：未配置")
        assert events[1]["event"] == "session_end"
        assert not any(e["kind"] in ("observation", "action", "decision") for e in events)
        meta = read_json(run_dir / "sessions" / case_id / "session.json")
        assert meta["status"] == "error"
        assert meta["finish_reason"] == "llm_error"
        assert meta["steps"] == 0
    assert not (run_dir / "sessions" / "E-01").exists()


def test_partially_configured_model_is_also_blocked_without_ui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAPJURY_LLM_BASE_URL", "https://api.example.test")
    monkeypatch.setenv("TAPJURY_LLM_TOKEN", "test-token-not-real")
    # Deliberately no model variable: configuration is incomplete.
    executor = FakeExecutor()
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(["N-01"])),
        tmp_path / "runs",
        run_id="r-nomodel2",
        executor=executor,
        llm=None,
    )
    assert outcome.exit_code == 2
    assert executor.started == []
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["reason"].startswith("模型不可用：未配置")
    assert "TAPJURY_LLM_MODEL" in verdict["reason"]
    assert "test-token-not-real" not in json.dumps(outcome.verdicts, ensure_ascii=False)


def test_unconfigured_fake_llm_without_executor_needs_no_ui_implementation(
    tmp_path: Path,
) -> None:
    # With no model configured, run_plan must not touch an executor at all.
    llm = ScriptedLLM(available=False, missing=["TAPJURY_LLM_TOKEN/ANTHROPIC_AUTH_TOKEN/ANTHROPIC_API_KEY"])
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(["N-01"])),
        tmp_path / "runs",
        run_id="r-nomodel-noexec",
        executor=None,
        llm=llm,
    )
    assert outcome.exit_code == 2
    assert outcome.status == "completed"
    assert outcome.verdicts[0]["result"] == "BLOCKED"
    assert outcome.verdicts[0]["reason"].startswith("模型不可用：未配置")
    assert not llm.calls
