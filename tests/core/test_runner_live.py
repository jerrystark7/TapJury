"""Unit tests for TapJury runner live event emission (docs/contracts-live §3/§6).

非实机证据 / NOT real-device evidence: fake in-memory executor and scripted
fake LLM only. No Chrome, real product or real model endpoint is involved.
"""
from __future__ import annotations

import json
import re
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
from tapjury.shared.executor import ActionResult
from tapjury.shared.live import LIVE_EVENT_TYPES, read_events
from tapjury.shared.redact import redact_text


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


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def live_text(run_dir: Path) -> str:
    return (run_dir / "live" / "events.jsonl").read_text(encoding="utf-8")


def case_events(events: list[dict], case_id: str) -> list[dict]:
    return [event for event in events if event.get("case_id") == case_id]


def event_types(events: list[dict]) -> list[str]:
    return [event["type"] for event in events]


def check_envelope(events: list[dict], run_id: str) -> None:
    assert events, "live journal must not be empty"
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert len({event["seq"] for event in events}) == len(events)
    for event in events:
        assert event["schema_version"] == 1
        assert event["run_id"] == run_id
        assert event["type"] in LIVE_EVENT_TYPES
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", event["ts"])
        assert isinstance(event["data"], dict)


def pass_judge_at(step: int = 0, *, reason: str = "依据轨迹"):
    def handler(info) -> str:
        checkpoints = checkpoints_from_judge_content(info.content)
        return judge_reply(
            "PASS",
            reason,
            evidence=[
                {"checkpoint": cp, "step": step, "summary": f"第 {step} 步证据 “笔记正文” {cp}"}
                for cp in checkpoints
            ],
        )

    return handler


def test_live_events_normal_run_sequence_redaction_and_no_thought(
    tmp_path: Path,
) -> None:
    plan_data = multi_plan(["N-01", "N-02"], explore=["E-01"])
    plan_data["safety"]["redact"] = ["SECRET_LITERAL"]
    plan_data["cases"][0]["goal"] += " SECRET_LITERAL"
    long_text = "SECRET_LITERAL alice@example.com /Users/alice " + "长" * 500

    def observe_hook(session, step: int) -> None:
        session.state["text"] = long_text

    def operator(info) -> str:
        if "（还没有动作记录）" in info.content:
            return operator_reply(
                "SECRET_THOUGHT_MARKER 先写内容",
                {
                    "type": "fill",
                    "target": "e1",
                    "text": "写入 SECRET_LITERAL alice@example.com",
                },
            )
        return operator_reply(
            "SECRET_THOUGHT_MARKER 完成", {"type": "done", "summary": "完成"}
        )

    def judge(info) -> str:
        checkpoints = checkpoints_from_judge_content(info.content)
        return judge_reply(
            "PASS",
            "判定理由 SECRET_LITERAL alice@example.com",
            evidence=[
                {
                    "checkpoint": cp,
                    "step": 1,
                    "summary": "证据 “[redacted]” SECRET_LITERAL",
                }
                for cp in checkpoints
            ],
        )

    llm = ScriptedLLM(operator=operator, judge=judge)
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-live",
        executor=FakeExecutor(observe_hook=observe_hook),
        llm=llm,
    )
    assert outcome.exit_code == 0
    run_dir = outcome.run_dir
    events = read_events(run_dir)
    check_envelope(events, "r-live")
    assert event_types(events)[0] == "run_started"
    assert events[0]["case_id"] is None
    assert event_types(events)[-1] == "run_finished"
    assert events[-1]["case_id"] is None
    assert events[-1]["data"] == {"status": "completed"}

    started = events[0]["data"]
    assert started["target"] == {
        "name": "本地笔记",
        "entry": "http://127.0.0.1:8765/",
        "version": "B",
        "platform": "web",
    }
    assert started["users"] == [
        {"user_id": "U1", "name": "新手", "color_index": 0},
        {"user_id": "U2", "name": "高频用户", "color_index": 1},
    ]
    assert started["must_total"] == 2
    assert started["explore_total"] == 1
    assert [case["case_id"] for case in started["cases"]] == ["N-01", "N-02", "E-01"]
    assert started["cases"][0]["scope"] == "must"
    assert started["cases"][2]["scope"] == "explore"
    assert started["cases"][0]["user_name"] == "新手"
    assert "SECRET_LITERAL" not in started["cases"][0]["goal"]
    assert "[redacted]" in started["cases"][0]["goal"]

    for case_id in ("N-01", "N-02"):
        cevents = case_events(events, case_id)
        assert event_types(cevents) == [
            "case_started",
            "observation",
            "status",
            "action",
            "observation",
            "status",
            "action",
            "observation",
            "status",
            "verdict",
        ]
        assert cevents[0]["data"]["case_id"] == case_id
        assert cevents[0]["data"]["user_name"] in {"新手", "高频用户"}
        assert cevents[0]["data"]["goal"]
        statuses = [e for e in cevents if e["type"] == "status"]
        assert statuses[0]["data"] == {
            "state": "thinking",
            "label": "正在判断下一步",
        }
        assert statuses[1]["data"] == {
            "state": "thinking",
            "label": "正在判断下一步",
        }
        assert statuses[2]["data"]["state"] == "done"
        assert statuses[2]["data"]["label"]

        actions = [e for e in cevents if e["type"] == "action"]
        assert len(actions) == 2
        fill_action = actions[0]
        assert fill_action["data"]["step"] == 1
        assert fill_action["data"]["type"] == "fill"
        assert fill_action["data"]["ok"] is True
        assert fill_action["data"]["error"] is None
        assert fill_action["data"]["description"].startswith("在「笔记正文」输入：")
        assert "SECRET_LITERAL" not in fill_action["data"]["description"]
        assert "[redacted]" in fill_action["data"]["description"]
        assert fill_action["data"]["target"] == {
            "id": "e1",
            "role": "textbox",
            "name": "笔记正文",
        }
        for key in ("hit", "focus", "scroll", "element_box"):
            assert key in fill_action["data"]
            assert fill_action["data"][key] is None
        done_action = actions[1]
        assert done_action["data"]["type"] == "done"
        assert done_action["data"]["description"] == "完成"
        assert done_action["data"]["target"] is None

        observations = [e for e in cevents if e["type"] == "observation"]
        assert [o["data"]["step"] for o in observations] == [0, 1, 2]
        for obs in observations:
            data = obs["data"]
            assert data["app_state"] == "open"
            assert data["screenshot"] == f"evidence/{case_id}/step-{data['step']:04d}.png"
            assert len(data["text"]) <= 400
            assert "viewport" in data
        assert observations[0]["data"]["text"].endswith("…")

        verdict = cevents[-1]["data"]
        assert verdict["case_id"] == case_id
        assert verdict["result"] == "PASS"
        assert verdict["issue"] is None
        assert verdict["missing"] == []
        assert "SECRET_LITERAL" not in verdict["reason"]

    # Explore is listed in run_started but never run / no verdict.
    assert case_events(events, "E-01") == []

    raw_live = live_text(run_dir)
    for forbidden in (
        "SECRET_THOUGHT_MARKER",
        "SECRET_LITERAL",
        "alice@example.com",
        "/Users/alice",
    ):
        assert forbidden not in raw_live
    assert "[redacted]" in raw_live


def test_live_action_descriptions_geometry_and_observations(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01"])
    replies = [
        operator_reply("click", {"type": "click", "target": "e2"}),
        operator_reply("fill", {"type": "fill", "target": "e1", "text": "长" * 80}),
        operator_reply("select", {"type": "select", "target": "e1", "value": "工作"}),
        operator_reply("key", {"type": "press_key", "key": "Enter"}),
        operator_reply("wait", {"type": "wait"}),
        operator_reply("close", {"type": "close_app"}),
        operator_reply("open", {"type": "open_app"}),
        operator_reply("done", {"type": "done", "summary": "好了"}),
    ]

    def operator(info) -> str:
        return replies[info.index - 1]

    def meta_hook(session, action, step):
        if action.type == "click":
            return {
                "hit": {"x": 12.5, "y": 34},
                "element_box": {"x": 10, "y": 20, "width": 80, "height": 30},
            }
        if action.type == "fill":
            return {
                "focus": {"x": 30, "y": 40},
                "element_box": {"x": 20, "y": 30, "width": 100, "height": 24},
            }
        if action.type == "wait":
            return {"scroll": {"x": 0, "y": 120}}
        return {}

    executor = FakeExecutor(
        viewport={"width": 1280, "height": 800},
        meta_hook=meta_hook,
    )
    llm = ScriptedLLM(operator=operator, judge=pass_judge_at(0))
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-geometry",
        max_steps=8,
        executor=executor,
        llm=llm,
    )
    assert outcome.exit_code == 0
    events = read_events(outcome.run_dir)
    check_envelope(events, "r-geometry")
    case_id = "N-01"
    actions = [e for e in case_events(events, case_id) if e["type"] == "action"]
    assert [a["data"]["type"] for a in actions] == [
        "click",
        "fill",
        "select",
        "press_key",
        "wait",
        "close_app",
        "open_app",
        "done",
    ]
    by_type = {a["data"]["type"]: a["data"] for a in actions}
    assert by_type["click"]["description"] == "点击「保存」"
    assert by_type["click"]["target"] == {"id": "e2", "role": "button", "name": "保存"}
    assert by_type["click"]["hit"] == {"x": 12.5, "y": 34}
    assert by_type["click"]["element_box"] == {
        "x": 10,
        "y": 20,
        "width": 80,
        "height": 30,
    }
    assert by_type["click"]["focus"] is None
    assert by_type["click"]["scroll"] is None

    fill_desc = by_type["fill"]["description"]
    assert fill_desc.startswith("在「笔记正文」输入：")
    summary = fill_desc.split("：", 1)[1]
    assert len(summary) <= 60 and summary.endswith("…")
    assert by_type["fill"]["focus"] == {"x": 30, "y": 40}
    assert by_type["fill"]["element_box"] == {
        "x": 20,
        "y": 30,
        "width": 100,
        "height": 24,
    }
    assert by_type["fill"]["hit"] is None

    assert by_type["select"]["description"] == "选择「笔记正文」"
    assert by_type["select"]["target"]["id"] == "e1"
    assert by_type["press_key"]["description"] == "按键 Enter"
    assert by_type["press_key"]["target"] is None
    assert by_type["wait"]["description"] == "等待"
    assert by_type["wait"]["scroll"] == {"x": 0, "y": 120}
    assert by_type["close_app"]["description"] == "关闭应用"
    assert by_type["open_app"]["description"] == "重新打开应用"
    assert by_type["done"]["description"] == "完成"

    observations = [
        e["data"] for e in case_events(events, case_id) if e["type"] == "observation"
    ]
    assert len(observations) == 9  # initial + 8 actions
    assert observations[0]["viewport"] == {"width": 1280, "height": 800}
    closed = observations[6]
    assert closed["step"] == 6
    assert closed["app_state"] == "closed"
    assert closed["screenshot"] is None
    assert closed["viewport"] is None
    assert closed["url"] == "" and closed["title"] == "" and closed["text"] == ""
    assert observations[7]["app_state"] == "open"
    assert observations[7]["viewport"] == {"width": 1280, "height": 800}

    # trace.jsonl observation carries the optional viewport field when present.
    trace_lines = [
        json.loads(line)
        for line in (outcome.run_dir / "sessions" / case_id / "trace.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    trace_obs = [e for e in trace_lines if e["kind"] == "observation"]
    assert trace_obs[0]["viewport"] == {"width": 1280, "height": 800}
    assert "viewport" not in trace_obs[6]


def test_observation_viewport_optional_transport(tmp_path: Path) -> None:
    """非实机证据：viewport 缺省时 trace 不写字段，live observation 为 null。"""
    plan_data = multi_plan(["N-01"])
    llm = ScriptedLLM(operator=generic_done_operator, judge=generic_pass_judge)
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-viewport-default",
        executor=FakeExecutor(),  # viewport defaults to None
        llm=llm,
    )
    run_dir = outcome.run_dir
    trace_lines = [
        json.loads(line)
        for line in (run_dir / "sessions" / "N-01" / "trace.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    trace_obs = [e for e in trace_lines if e["kind"] == "observation"]
    assert trace_obs
    assert all("viewport" not in event for event in trace_obs)
    events = read_events(run_dir)
    live_obs = [
        e["data"]
        for e in case_events(events, "N-01")
        if e["type"] == "observation"
    ]
    assert live_obs
    assert all(data["viewport"] is None for data in live_obs)


def test_live_failed_action_is_emitted_with_redacted_error(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01"])
    plan_data["safety"]["redact"] = ["SECRET_LITERAL"]
    replies = [
        operator_reply("点击", {"type": "click", "target": "e2"}),
        operator_reply("结束", {"type": "done", "summary": "完成"}),
    ]

    def operator(info) -> str:
        return replies[info.index - 1]

    def act_hook(session, action, step):
        if action.type == "click":
            return ActionResult(
                ok=False,
                error=(
                    "safety-blocked: 支付 in 立即支付 SECRET_LITERAL "
                    "alice@example.com /Users/alice"
                ),
                observation=session._observe(step),
                meta={"hit": {"x": 1, "y": 2}},
            )
        return None

    llm = ScriptedLLM(operator=operator, judge=pass_judge_at(0))
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-failed-action",
        executor=FakeExecutor(act_hook=act_hook),
        llm=llm,
    )
    assert outcome.exit_code == 0
    events = read_events(outcome.run_dir)
    check_envelope(events, "r-failed-action")
    cevents = case_events(events, "N-01")
    action_events = [e for e in cevents if e["type"] == "action"]
    failed = action_events[0]["data"]
    assert failed["step"] == 1
    assert failed["type"] == "click"
    assert failed["ok"] is False
    assert failed["error"].startswith("safety-blocked:")
    assert "[redacted]" in failed["error"]
    assert "[redacted-email]" in failed["error"]
    assert "SECRET_LITERAL" not in failed["error"]
    assert "alice@example.com" not in failed["error"]
    assert failed["hit"] == {"x": 1, "y": 2}
    assert failed["description"] == "点击「保存」"
    # Ordering: action before the following observation.
    idx = cevents.index(action_events[0])
    assert cevents[idx + 1]["type"] == "observation"
    assert cevents[idx + 1]["data"]["step"] == 1
    raw = live_text(outcome.run_dir)
    for secret in ("SECRET_LITERAL", "alice@example.com", "/Users/alice"):
        assert secret not in raw


def test_live_stop_preset_emits_not_run_sequence(tmp_path: Path) -> None:
    stop_event = threading.Event()
    stop_event.set()
    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called"),
        judge=lambda info: pytest.fail("judge must not be called"),
    )
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(["N-01", "N-02"])),
        tmp_path / "runs",
        run_id="r-live-stop-pre",
        executor=FakeExecutor(),
        llm=llm,
        stop_event=stop_event,
    )
    events = read_events(outcome.run_dir)
    check_envelope(events, "r-live-stop-pre")
    assert events[0]["type"] == "run_started"
    assert event_types(events)[-1] == "run_finished"
    middle = event_types(events)[1:-1]
    assert sorted(middle) == sorted(
        ["case_started", "status", "verdict", "case_started", "status", "verdict"]
    )
    # Per-case order is preserved (cases may interleave under concurrency).
    for case_id in ("N-01", "N-02"):
        cevents = case_events(events, case_id)
        assert event_types(cevents) == ["case_started", "status", "verdict"]
        assert cevents[1]["data"]["state"] == "stopped"
        verdict = cevents[2]["data"]
        assert verdict["result"] == "NOT_RUN"
        assert verdict["issue"] is None
    assert events[-1]["data"] == {"status": "stopped"}


def test_live_stop_after_initial_observation_completes_sequence(tmp_path: Path) -> None:
    stop_event = threading.Event()

    def observe_hook(session, step: int) -> None:
        if step == 0:
            stop_event.set()

    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called"),
        judge=generic_blocked_judge,
    )
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(["N-01"])),
        tmp_path / "runs",
        run_id="r-live-stop-early",
        executor=FakeExecutor(observe_hook=observe_hook),
        llm=llm,
        stop_event=stop_event,
    )
    events = read_events(outcome.run_dir)
    check_envelope(events, "r-live-stop-early")
    assert event_types(events) == [
        "run_started",
        "case_started",
        "observation",
        "status",
        "verdict",
        "run_finished",
    ]
    assert events[2]["data"]["step"] == 0
    assert events[3]["data"]["state"] == "stopped"
    assert events[4]["data"]["result"] == "BLOCKED"
    assert events[-1]["data"] == {"status": "stopped"}
    assert outcome.exit_code == 2


def test_live_stop_case_only_stops_target_case(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs" / "r-live-stop-case"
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
        return operator_reply("完成", {"type": "done", "summary": "完成"})

    def judge(info) -> str:
        if "finish_reason: stopped" in info.content:
            return judge_reply("BLOCKED", "已停止", missing=["缺少重开画面"])
        return pass_judge_at(0)(info)

    llm = ScriptedLLM(operator=operator, judge=judge)
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(["N-01", "N-02"])),
        tmp_path / "runs",
        run_id="r-live-stop-case",
        executor=FakeExecutor(),
        llm=llm,
    )
    events = read_events(outcome.run_dir)
    check_envelope(events, "r-live-stop-case")
    assert events[0]["type"] == "run_started"
    assert events[-1]["data"] == {"status": "stopped"}

    n01 = case_events(events, "N-01")
    assert n01[0]["type"] == "case_started"
    assert n01[-1]["type"] == "verdict"
    assert n01[-1]["data"]["result"] == "BLOCKED"
    assert any(e["type"] == "status" and e["data"]["state"] == "stopped" for e in n01)
    # Stopped before action: no live action/observation for step 1 should appear.
    assert not any(
        e["type"] == "observation" and e["data"]["step"] == 1 for e in n01
    )

    n02 = case_events(events, "N-02")
    assert n02[0]["type"] == "case_started"
    assert n02[-1]["type"] == "verdict"
    assert n02[-1]["data"]["result"] == "PASS"
    assert any(e["type"] == "status" and e["data"]["state"] == "done" for e in n02)


def test_live_model_unavailable_sequence(tmp_path: Path) -> None:
    llm = ScriptedLLM(
        available=False,
        missing=["TAPJURY_LLM_BASE_URL/ANTHROPIC_BASE_URL"],
    )
    executor = FakeExecutor()
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(["N-01", "N-02"], explore=["E-01"])),
        tmp_path / "runs",
        run_id="r-live-nomodel",
        executor=executor,
        llm=llm,
    )
    assert executor.started == []
    events = read_events(outcome.run_dir)
    check_envelope(events, "r-live-nomodel")
    assert event_types(events) == [
        "run_started",
        "case_started",
        "status",
        "verdict",
        "case_started",
        "status",
        "verdict",
        "run_finished",
    ]
    assert events[0]["data"]["must_total"] == 2
    assert events[0]["data"]["explore_total"] == 1
    for case_id in ("N-01", "N-02"):
        cevents = case_events(events, case_id)
        assert cevents[0]["type"] == "case_started"
        assert cevents[1]["data"]["state"] == "blocked"
        verdict = cevents[2]["data"]
        assert verdict["result"] == "BLOCKED"
        assert verdict["missing"]
        assert verdict["issue"] is None
    assert events[-1]["data"] == {"status": "completed"}
    assert case_events(events, "E-01") == []


def test_live_executor_error_paths_complete_sequences(tmp_path: Path) -> None:
    # start_session error
    llm1 = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called"),
        judge=generic_pass_judge,
    )
    outcome1 = run_plan(
        write_plan(tmp_path, multi_plan(["N-01"])),
        tmp_path / "runs",
        run_id="r-live-exec-start",
        executor=FakeExecutor(fail_start_cases={"N-01"}),
        llm=llm1,
    )
    events1 = read_events(outcome1.run_dir)
    check_envelope(events1, "r-live-exec-start")
    assert event_types(events1) == [
        "run_started",
        "case_started",
        "status",
        "verdict",
        "run_finished",
    ]
    assert events1[2]["data"]["state"] == "error"
    assert events1[3]["data"]["result"] == "BLOCKED"
    assert events1[-1]["data"] == {"status": "completed"}

    # act() raises after the initial observation
    llm2 = ScriptedLLM(
        operator=lambda info: operator_reply("等待", {"type": "wait"}),
        judge=generic_blocked_judge,
    )
    outcome2 = run_plan(
        write_plan(tmp_path, multi_plan(["N-01"]), name="plan2.json"),
        tmp_path / "runs",
        run_id="r-live-exec-act",
        executor=FakeExecutor(fail_act_cases={"N-01"}),
        llm=llm2,
    )
    events2 = read_events(outcome2.run_dir)
    check_envelope(events2, "r-live-exec-act")
    types2 = event_types(events2)
    assert types2 == [
        "run_started",
        "case_started",
        "observation",
        "status",
        "action",
        "status",
        "verdict",
        "run_finished",
    ]
    assert events2[3]["data"]["state"] == "thinking"
    action2 = events2[4]["data"]
    assert action2["ok"] is False
    assert "executor error" in action2["error"]
    assert events2[5]["data"]["state"] == "error"
    assert events2[6]["data"]["result"] == "BLOCKED"


def test_live_events_thread_safe_seq_and_per_case_order(tmp_path: Path) -> None:
    case_ids = [f"N-0{i}" for i in range(1, 6)]
    plan_data = multi_plan(case_ids)

    def operator(info) -> str:
        if "（还没有动作记录）" in info.content:
            return operator_reply("等待", {"type": "wait"})
        return operator_reply("完成", {"type": "done", "summary": "完成"})

    llm = ScriptedLLM(operator=operator, judge=generic_pass_judge)
    executor = FakeExecutor(start_delay=0.03, work_delay=0.003)
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-live-concurrent",
        executor=executor,
        llm=llm,
    )
    assert outcome.exit_code == 0
    events = read_events(outcome.run_dir)
    check_envelope(events, "r-live-concurrent")
    assert events[0]["type"] == "run_started"
    assert events[-1]["type"] == "run_finished"
    assert events[-1]["data"] == {"status": "completed"}
    assert len({event["seq"] for event in events}) == len(events)
    for case_id in case_ids:
        cevents = case_events(events, case_id)
        assert cevents, f"missing live events for {case_id}"
        assert cevents[0]["type"] == "case_started"
        assert cevents[-1]["type"] == "verdict"
        assert cevents[-1]["data"]["result"] == "PASS"
        # Per-case event ordering: thinking status precedes each action.
        seen_thinking = False
        for event in cevents:
            if event["type"] == "status" and event["data"]["state"] == "thinking":
                seen_thinking = True
            if event["type"] == "action":
                assert seen_thinking, f"{case_id} action before thinking"
                seen_thinking = False
        assert event_types(cevents).count("case_started") == 1
        assert event_types(cevents).count("verdict") == 1


def test_run_started_color_index_wraps_mod_5(tmp_path: Path) -> None:
    users = [
        {"user_id": f"U{index}", "name": f"用户{index}", "persona": "测试用户"}
        for index in range(1, 7)
    ]
    plan_data = plan_dict(
        cases=[
            case_dict(
                "N-01",
                user_id="U6",
                markers=False,
                checkpoints=[{"id": "cp_N-01", "when": "检查点"}],
            )
        ],
        users=users,
        markers=False,
    )
    llm = ScriptedLLM(operator=generic_done_operator, judge=generic_pass_judge)
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-live-colors",
        executor=FakeExecutor(),
        llm=llm,
    )
    events = read_events(outcome.run_dir)
    started_users = events[0]["data"]["users"]
    assert [u["color_index"] for u in started_users] == [0, 1, 2, 3, 4, 0]
    assert started_users[5] == {"user_id": "U6", "name": "用户6", "color_index": 0}


def generic_done_operator(info) -> str:
    return operator_reply("完成", {"type": "done", "summary": "完成"})


def live_click_with_meta(
    tmp_path: Path,
    run_id: str,
    meta: Any,
    plan_data: dict | None = None,
):
    """非实机证据：假执行器在 click 时返回指定 meta，读取 live action.data。"""
    if plan_data is None:
        plan_data = multi_plan(["N-01"])
    replies = [
        operator_reply("点击保存", {"type": "click", "target": "e2"}),
        operator_reply("完成", {"type": "done", "summary": "完成"}),
    ]

    def operator(info) -> str:
        return replies[info.index - 1]

    def meta_hook(session, action, step):
        if action.type == "click":
            return meta
        return None

    executor = FakeExecutor(meta_hook=meta_hook)
    llm = ScriptedLLM(operator=operator, judge=pass_judge_at(0))
    outcome = run_plan(
        write_plan(tmp_path, plan_data, name=f"{run_id}-plan.json"),
        tmp_path / "runs",
        run_id=run_id,
        executor=executor,
        llm=llm,
    )
    assert outcome.exit_code == 0
    events = read_events(outcome.run_dir)
    actions = [e for e in case_events(events, "N-01") if e["type"] == "action"]
    assert actions and actions[0]["data"]["type"] == "click"
    return outcome, actions[0]["data"]


def test_live_action_passes_moves_blocked_requests_and_timing_meta(
    tmp_path: Path,
) -> None:
    """非实机证据：meta 的 moves/blocked_requests/t_ms/duration_ms 精确透传并脱敏。"""
    plan_data = multi_plan(["N-01"])
    plan_data["safety"]["redact"] = ["SECRET_LITERAL"]
    moves = [
        [640.0, 400.0, 0],
        [512.5, 303.25, 40],
        [100, 50, 120],
    ]
    raw_blocked = [
        "http://127.0.0.1:9/SECRET_LITERAL?x=1",
        "/Users/alice/private",
        "联系 bob@example.com",
    ]
    meta = {
        "hit": {"x": 100, "y": 50},
        "element_box": {"x": 80, "y": 30, "width": 40, "height": 40},
        "moves": moves,
        "blocked_requests": raw_blocked,
        "t_ms": 1234,
        "duration_ms": 120,
    }
    outcome, click = live_click_with_meta(
        tmp_path, "r-live-motion-meta", meta, plan_data
    )
    assert click["moves"] == moves
    assert click["hit"] == {"x": 100, "y": 50}
    assert click["element_box"] == meta["element_box"]
    assert click["t_ms"] == 1234
    assert click["duration_ms"] == 120
    expected_blocked = [redact_text(item, ("SECRET_LITERAL",)) for item in raw_blocked]
    assert click["blocked_requests"] == expected_blocked
    assert click["blocked_requests"] == [
        "http://127.0.0.1:9/[redacted]?x=1",
        "~/private",
        "联系 [redacted-email]",
    ]
    assert click["description"] == "点击「保存」"
    assert click["target"] == {"id": "e2", "role": "button", "name": "保存"}
    assert click["ok"] is True
    rendered = json.dumps(click, ensure_ascii=False)
    for secret in ("SECRET_LITERAL", "/Users/alice", "bob@example.com"):
        assert secret not in rendered
    raw_live = live_text(outcome.run_dir)
    for secret in ("SECRET_LITERAL", "/Users/alice", "bob@example.com"):
        assert secret not in raw_live
    # trace.jsonl action events keep the old shape (contract v3 §2 only
    # requires live action.data passthrough).
    trace_actions = [
        e
        for e in (
            json.loads(line)
            for line in (
                outcome.run_dir / "sessions" / "N-01" / "trace.jsonl"
            ).read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        if e.get("kind") == "action"
    ]
    assert trace_actions and all("moves" not in e for e in trace_actions)


def test_live_action_accepts_two_value_moves_without_blocked_requests(
    tmp_path: Path,
) -> None:
    """非实机证据：2 项移动采样可透传；无 blocked_requests 时不写该字段。"""
    moves = [[10, 20], [30, 40]]
    meta = {"hit": {"x": 30, "y": 40}, "moves": moves}
    _outcome, click = live_click_with_meta(tmp_path, "r-live-motion-2tuple", meta)
    assert click["moves"] == moves
    assert "blocked_requests" not in click
    assert "t_ms" not in click and "duration_ms" not in click


def test_live_action_accepts_max_moves_and_caps_blocked_requests(
    tmp_path: Path,
) -> None:
    """非实机证据：moves 上限 64 合法；blocked_requests 截取前 5 项保序。"""
    moves = [[float(index), float(index + 1), index * 10] for index in range(64)]
    raw_blocked = [f"http://127.0.0.1:9/x{index}" for index in range(7)]
    meta = {"hit": {"x": 63, "y": 64}, "moves": moves, "blocked_requests": raw_blocked}
    _outcome, click = live_click_with_meta(tmp_path, "r-live-motion-cap", meta)
    assert click["moves"] == moves
    assert click["blocked_requests"] == raw_blocked[:5]


@pytest.mark.parametrize(
    "bad_moves",
    [
        None,
        "not-a-list",
        {"0": [1, 2, 0]},
        [["1", 2, 0]],
        [[1, "two", 0]],
        [[1, 2, float("nan")]],
        [[1, float("inf"), 3]],
        [[1, 2, float("-inf")]],
        [[True, 2, 0]],
        [[1]],
        [[1, 2, 3, 4]],
        [[1, 2, 0], [3, "bad", 1]],
        [[1, 2, 0], [3, 4, 2], [5, 6, 1]],
        [[index, index, index] for index in range(65)],
    ],
)
def test_invalid_moves_drop_only_the_field_and_keep_action_event(
    tmp_path: Path, bad_moves
) -> None:
    """非实机证据：非法 moves 整体丢弃，其他 meta 字段与事件照常发出。"""
    meta = {
        "hit": {"x": 1, "y": 2},
        "moves": bad_moves,
        "blocked_requests": ["http://127.0.0.1:9/x"],
        "t_ms": 10,
        "duration_ms": 20,
    }
    _outcome, click = live_click_with_meta(tmp_path, "r-live-motion-bad", meta)
    assert "moves" not in click
    assert click["hit"] == {"x": 1, "y": 2}
    assert click["blocked_requests"] == ["http://127.0.0.1:9/x"]
    assert click["t_ms"] == 10
    assert click["duration_ms"] == 20
    assert click["description"] == "点击「保存」"
    assert click["ok"] is True


@pytest.mark.parametrize(
    ("timing", "expected"),
    [
        ({"t_ms": "123", "duration_ms": None}, {}),
        ({"t_ms": True, "duration_ms": float("nan")}, {}),
        ({"t_ms": float("inf"), "duration_ms": -5}, {}),
        ({"t_ms": -1, "duration_ms": "bad"}, {}),
        ({"t_ms": 0, "duration_ms": 0}, {"t_ms": 0, "duration_ms": 0}),
        ({"t_ms": 10, "duration_ms": "bad"}, {"t_ms": 10}),
        ({"t_ms": 12.5, "duration_ms": 30.5}, {"t_ms": 12.5, "duration_ms": 30.5}),
    ],
)
def test_invalid_timing_meta_is_dropped_per_field(
    tmp_path: Path, timing: dict, expected: dict
) -> None:
    """非实机证据：t_ms/duration_ms 数值校验，非法逐字段丢弃。"""
    meta = {"hit": {"x": 1, "y": 2}, **timing}
    _outcome, click = live_click_with_meta(tmp_path, "r-live-motion-ms", meta)
    for key in ("t_ms", "duration_ms"):
        if key in expected:
            assert click[key] == expected[key]
        else:
            assert key not in click


@pytest.mark.parametrize(
    "bad_blocked",
    [
        "http://127.0.0.1:9/x",
        {"url": "http://127.0.0.1:9/x"},
        ["http://127.0.0.1:9/x", 123],
        ["ok", None],
    ],
)
def test_invalid_blocked_requests_are_dropped(
    tmp_path: Path, bad_blocked
) -> None:
    """非实机证据：非字符串列表的 blocked_requests 被丢弃，不报错。"""
    meta = {"hit": {"x": 1, "y": 2}, "blocked_requests": bad_blocked}
    _outcome, click = live_click_with_meta(tmp_path, "r-live-motion-blocked", meta)
    assert "blocked_requests" not in click
    assert click["hit"] == {"x": 1, "y": 2}
    assert click["ok"] is True


def test_live_action_without_motion_meta_keeps_old_shape(tmp_path: Path) -> None:
    """非实机证据：无移动 meta 时保持旧 action.data 字段，不伪造新字段。"""
    meta = {"hit": {"x": 5, "y": 6}}
    _outcome, click = live_click_with_meta(tmp_path, "r-live-motion-old", meta)
    for key in ("moves", "blocked_requests", "t_ms", "duration_ms"):
        assert key not in click
    assert click["hit"] == {"x": 5, "y": 6}
    assert click["focus"] is None and click["scroll"] is None
