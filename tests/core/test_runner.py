"""Unit tests for tapjury.core.runner using fake executor and fake LLM.

非实机证据 / NOT real-device evidence: every test in this module runs against
in-memory fake sessions and scripted fake model replies. No Chrome, no real
product and no real model endpoint is involved, and nothing here may be cited
as real UI or live-model evidence.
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
    write_plan,
)
from tapjury import __version__
from tapjury.core import LLMClient, LLMError, RunOutcome, run_plan
from tapjury.shared.executor import ActionResult
from tapjury.shared.models import Plan, PlanError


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
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def two_step_operator(info) -> str:
    if "（还没有动作记录）" in info.content:
        return operator_reply(
            "先填写笔记正文", {"type": "fill", "target": "e1", "text": "带钥匙、雨伞和水杯"}
        )
    return operator_reply("看到保存反馈，结束", {"type": "done", "summary": "看到了正文和保存反馈"})


def pass_judge_at_step(step: int):
    def handler(info) -> str:
        checkpoints = checkpoints_from_judge_content(info.content)
        return judge_reply(
            "PASS",
            "轨迹中看到了全部检查点证据",
            evidence=[
                {"checkpoint": cp, "step": step, "summary": f"第 {step} 步看到“笔记正文”证据 {cp}"}
                for cp in checkpoints
            ],
        )

    return handler


def test_full_pass_run_writes_contract_artifacts_and_trace_sequence(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01", "N-02"], explore=["E-01"])
    plan_path = write_plan(tmp_path, plan_data)
    runs_dir = tmp_path / "runs"
    executor = FakeExecutor()
    llm = ScriptedLLM(operator=two_step_operator, judge=pass_judge_at_step(1))

    outcome = run_plan(
        plan_path,
        runs_dir,
        run_id="r-pass",
        executor=executor,
        llm=llm,
    )

    assert isinstance(outcome, RunOutcome)
    assert outcome.run_id == "r-pass"
    assert outcome.status == "completed"
    assert outcome.exit_code == 0
    run_dir = runs_dir / "r-pass"
    assert outcome.run_dir == run_dir

    # Plan snapshot matches the validated input plan.
    assert Plan.load(run_dir / "plan.json").to_dict() == Plan.load(plan_path).to_dict()

    # run.json
    run_meta = read_json(run_dir / "run.json")
    assert run_meta["schema_version"] == 1
    assert run_meta["run_id"] == "r-pass"
    assert run_meta["plan_id"] == "notes-demo"
    assert run_meta["tapjury_version"] == __version__
    assert run_meta["product"] == {
        "name": "本地笔记",
        "version": "B",
        "platform": "web",
        "entry": "http://127.0.0.1:8765/",
        "environment": "local",
    }
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", run_meta["started_at"])
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", run_meta["finished_at"])
    assert run_meta["status"] == "completed"
    assert run_meta["stop_reason"] is None
    assert run_meta["retest_of"] is None
    assert run_meta["cases_planned"] == ["N-01", "N-02"]
    assert run_meta["cases_run"] == ["N-01", "N-02"]

    # verdicts.json
    verdicts_doc = read_json(run_dir / "verdicts.json")
    assert verdicts_doc["schema_version"] == 1
    assert verdicts_doc["run_id"] == "r-pass"
    verdicts = verdicts_doc["verdicts"]
    assert [v["case_id"] for v in verdicts] == ["N-01", "N-02"]
    assert all(v["result"] == "PASS" for v in verdicts)
    assert all(v["issue"] is None for v in verdicts)
    assert all(v["missing"] == [] for v in verdicts)
    assert all(v["operator"] == {"finished_by": "done", "summary": "看到了正文和保存反馈"} for v in verdicts)
    assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", v["judged_at"]) for v in verdicts)
    assert all(v["evidence"] for v in verdicts)
    assert all(e["step"] == 1 for v in verdicts for e in v["evidence"])
    assert [v["user_id"] for v in verdicts] == ["U1", "U2"]

    # Only must cases were started; explore was never run.
    assert sorted(executor.started) == ["N-01", "N-02"]
    assert "E-01" not in [s.case_id for s in executor.sessions]
    assert not (run_dir / "sessions" / "E-01").exists()

    for case_id in ("N-01", "N-02"):
        session_dir = run_dir / "sessions" / case_id
        assert (session_dir / "trace.jsonl").exists()
        session_meta = read_json(session_dir / "session.json")
        assert session_meta["case_id"] == case_id
        assert session_meta["user_id"] == ("U1" if case_id == "N-01" else "U2")
        assert session_meta["status"] == "finished"
        assert session_meta["finish_reason"] == "done"
        assert session_meta["steps"] == 2
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", session_meta["started_at"])
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", session_meta["finished_at"])
        assert session_meta["operator_summary"] == "看到了正文和保存反馈"

        events = read_trace(run_dir, case_id)
        assert all(event["case_id"] == case_id for event in events)
        assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", event["ts"]) for event in events)
        assert [e["kind"] for e in events] == [
            "event",
            "observation",
            "decision",
            "action",
            "observation",
            "decision",
            "action",
            "observation",
            "event",
            "event",
        ]
        assert events[0]["event"] == "session_start" and events[0]["step"] == 0
        obs0 = events[1]
        assert obs0["step"] == 0
        assert obs0["app_state"] == "open"
        assert obs0["screenshot"] == f"evidence/{case_id}/step-0000.png"
        assert obs0["url"] == "http://127.0.0.1:8765/"
        assert isinstance(obs0["elements"], list) and obs0["elements"][0]["id"] == "e1"
        # round 1
        assert events[2] == {**events[2], "kind": "decision", "step": 1, "attempt": 1}
        assert events[2]["action"] == {"type": "fill", "target": "e1", "text": "带钥匙、雨伞和水杯"}
        assert events[3]["kind"] == "action" and events[3]["step"] == 1
        assert events[3]["ok"] is True and events[3]["error"] is None
        assert events[4]["kind"] == "observation" and events[4]["step"] == 1
        assert "带钥匙、雨伞和水杯" in events[4]["text"]
        assert events[4]["screenshot"] == f"evidence/{case_id}/step-0001.png"
        # round 2
        assert events[5]["kind"] == "decision" and events[5]["step"] == 2
        assert events[5]["action"]["type"] == "done"
        assert events[6]["kind"] == "action" and events[6]["step"] == 2 and events[6]["ok"] is True
        assert events[7]["kind"] == "observation" and events[7]["step"] == 2
        assert events[8]["kind"] == "event" and events[8]["event"] == "operator_done"
        assert events[8]["step"] == 2
        assert events[9]["kind"] == "event" and events[9]["event"] == "session_end"
        assert events[9]["step"] == 2
        # Every action/decision step with an observation is consistent.
        observation_steps = {e["step"] for e in events if e["kind"] == "observation"}
        assert observation_steps == {0, 1, 2}

    assert len(llm.operator_calls()) == 4
    assert len(llm.judge_calls()) == 2
    # Prompt isolation holds through the real runner too.
    for call in llm.operator_calls():
        assert "再次进入同一条笔记" not in call.full_text
        assert "检查点 N-01" not in call.full_text
        assert "【验收判据】" not in call.full_text
    for call in llm.judge_calls():
        assert "【验收判据】" in call.content
        assert "【完整轨迹】" in call.content
        assert "留一条中文笔记" not in call.content


def test_done_self_report_never_becomes_pass_without_judge_evidence(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01"])

    def done_only(info) -> str:
        return operator_reply("我觉得已经完成", {"type": "done", "summary": "我完成了"})

    # Judge says PASS but cites no evidence: must downgrade to BLOCKED.
    llm = ScriptedLLM(operator=done_only, judge=lambda info: judge_reply("PASS", "用户说完成了"))
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-done-noev",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["operator"]["finished_by"] == "done"
    assert verdict["operator"]["summary"] == "我完成了"
    assert any("cp_N-01" in item for item in verdict["missing"])
    # Initial judgment + one limited evidence-reference re-judgment (T-024);
    # operator done still never bypasses the judge.
    calls = llm.judge_calls()
    assert len(calls) == 2
    assert "证据引用校验未通过" in calls[1].content
    assert "cp_N-01" in calls[1].content

    # Judge says BLOCKED: result stays BLOCKED even with a done self-report.
    llm2 = ScriptedLLM(operator=done_only, judge=generic_blocked_judge)
    outcome2 = run_plan(
        write_plan(tmp_path, plan_data, name="plan2.json"),
        tmp_path / "runs",
        run_id="r-done-blocked",
        executor=FakeExecutor(),
        llm=llm2,
    )
    assert outcome2.verdicts[0]["result"] == "BLOCKED"
    assert outcome2.exit_code == 2


def test_fail_verdict_exit_code_and_issue_fields(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01"])

    def done_operator(info) -> str:
        return operator_reply("完成", {"type": "done", "summary": "重开看到旧内容"})

    def fail_judge(info) -> str:
        checkpoints = checkpoints_from_judge_content(info.content)
        return judge_reply(
            "FAIL",
            "已提示保存，重开后仍显示旧地点",
            evidence=[
                {"checkpoint": cp, "step": 0, "summary": "看到“笔记正文”，重开后看到旧地点"}
                for cp in checkpoints
            ],
            issue={
                "category": "data_loss",
                "signature": "saved-feedback-but-reopen-shows-previous-content",
            },
        )

    llm = ScriptedLLM(operator=done_operator, judge=fail_judge)
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-fail",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 1
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "FAIL"
    issue = verdict["issue"]
    assert issue["category"] == "data_loss" and issue["priority"] == "P0"
    assert issue["signature"] == "saved-feedback-but-reopen-shows-previous-content"
    assert issue["title"]  # filled from case.title
    assert issue["impact"] == "已提示保存，重开后仍显示旧地点"
    assert "再次进入同一条笔记" in issue["expected"]
    assert issue["actual"]
    assert issue["fix_goal"]
    saved = read_json(tmp_path / "runs" / "r-fail" / "verdicts.json")
    assert saved["verdicts"][0] == verdict


def test_fail_missing_issue_category_or_signature_downgrades_in_runner(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01"])

    def done_operator(info) -> str:
        return operator_reply("完成", {"type": "done", "summary": "完成"})

    def incomplete_issue_judge(info) -> str:
        checkpoints = checkpoints_from_judge_content(info.content)
        return judge_reply(
            "FAIL",
            "看起来失败了",
            evidence=[
                {"checkpoint": cp, "step": 0, "summary": "看到“笔记正文”证据"}
                for cp in checkpoints
            ],
            issue={"category": "data_loss"},  # missing signature
        )

    llm = ScriptedLLM(operator=done_operator, judge=incomplete_issue_judge)
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-fail-incomplete",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert "判定输出不完整：issue" in verdict["missing"]


def test_invalid_operator_outputs_consume_steps_and_are_not_executed(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01"])
    replies = [
        "这不是 JSON",
        operator_reply("未知动作", {"type": "dance"}),
        operator_reply("坏目标", {"type": "click", "target": "e999"}),
        operator_reply("等待一下", {"type": "wait"}),
        operator_reply("完成", {"type": "done", "summary": "好了"}),
    ]

    def operator(info) -> str:
        return replies[info.index - 1]

    def judge(info) -> str:
        checkpoints = checkpoints_from_judge_content(info.content)
        # step 3 was consumed by invalid output: it has no observation event.
        return judge_reply(
            "PASS",
            "ok",
            evidence=[{"checkpoint": cp, "step": 3, "summary": "不存在的观察"} for cp in checkpoints],
        )

    llm = ScriptedLLM(operator=operator, judge=judge)
    executor = FakeExecutor()
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-invalid",
        max_steps=5,
        executor=executor,
        llm=llm,
    )
    assert outcome.exit_code == 2
    assert len(llm.operator_calls()) == 5
    # Only the valid wait and done actions reached the executor.
    assert [(a["step"], a["action"]["type"]) for a in executor.action_log] == [
        (4, "wait"),
        (5, "done"),
    ]
    events = read_trace(tmp_path / "runs" / "r-invalid", "N-01")
    decisions = [e for e in events if e["kind"] == "decision"]
    actions = [e for e in events if e["kind"] == "action"]
    observations = [e for e in events if e["kind"] == "observation"]
    assert [e["step"] for e in decisions] == [1, 2, 3, 4, 5]
    assert [e["attempt"] for e in decisions] == [1, 2, 3, 4, 1]
    assert decisions[0]["action"] == {}
    assert decisions[0]["thought"] == "这不是 JSON"
    assert decisions[1]["action"] == {"type": "dance"}
    assert decisions[2]["action"] == {"type": "click", "target": "e999"}
    assert [e["step"] for e in actions] == [1, 2, 3, 4, 5]
    assert [e["ok"] for e in actions] == [False, False, False, True, True]
    assert actions[0]["error"].startswith("JSON 解析失败")
    assert "unknown action type" in actions[1]["error"]
    assert actions[2]["error"].startswith("invalid target: ")
    assert actions[3]["error"] is None and actions[4]["error"] is None
    assert [e["step"] for e in observations] == [0, 4, 5]
    assert 3 not in {e["step"] for e in observations}
    # Retry feedback is visible to the operator's next call.
    calls = llm.operator_calls()
    assert "unknown action type" in calls[2].content
    assert "invalid target: " in calls[3].content

    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["operator"]["finished_by"] == "done"
    assert any("step 3" in item for item in verdict["missing"])
    session_meta = read_json(tmp_path / "runs" / "r-invalid" / "sessions" / "N-01" / "session.json")
    assert session_meta["steps"] == 5
    assert session_meta["finish_reason"] == "done"
    assert session_meta["status"] == "finished"


def test_default_max_steps_is_20(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01"])

    def always_wait(info) -> str:
        return operator_reply("再等等", {"type": "wait"})

    llm = ScriptedLLM(operator=always_wait, judge=generic_blocked_judge)
    executor = FakeExecutor()
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-maxsteps",
        executor=executor,
        llm=llm,
    )
    assert len(llm.operator_calls()) == 20
    assert len(llm.judge_calls()) == 1
    events = read_trace(tmp_path / "runs" / "r-maxsteps", "N-01")
    observations = [e for e in events if e["kind"] == "observation"]
    assert [e["step"] for e in observations] == list(range(0, 21))
    max_events = [e for e in events if e["kind"] == "event" and e["event"] == "max_steps"]
    assert len(max_events) == 1 and max_events[0]["step"] == 20
    assert events[-1]["kind"] == "event" and events[-1]["event"] == "session_end"
    session_meta = read_json(tmp_path / "runs" / "r-maxsteps" / "sessions" / "N-01" / "session.json")
    assert session_meta["steps"] == 20
    assert session_meta["finish_reason"] == "max_steps"
    assert session_meta["status"] == "finished"
    assert outcome.verdicts[0]["operator"]["finished_by"] == "max_steps"
    assert outcome.verdicts[0]["result"] == "BLOCKED"
    assert outcome.exit_code == 2
    assert "finish_reason: max_steps" in llm.judge_calls()[0].content


def test_concurrency_at_most_three_with_independent_sessions(tmp_path: Path) -> None:
    case_ids = [f"N-0{i}" for i in range(1, 7)]
    plan_data = multi_plan(case_ids)

    def operator(info) -> str:
        match = re.search(r"case=(N-0\d)", info.content)
        case_id = match.group(1) if match else "UNKNOWN"
        if "（还没有动作记录）" in info.content:
            return operator_reply(
                "写下内容", {"type": "fill", "target": "e1", "text": f"content-{case_id}"}
            )
        return operator_reply("完成", {"type": "done", "summary": f"done-{case_id}"})

    llm = ScriptedLLM(operator=operator, judge=generic_pass_judge)
    executor = FakeExecutor(start_delay=0.05, work_delay=0.005)
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-concurrent",
        executor=executor,
        llm=llm,
    )
    assert outcome.exit_code == 0
    assert outcome.status == "completed"
    assert sorted(executor.started) == sorted(case_ids)
    assert executor.max_active_sessions <= 3
    assert executor.max_active_sessions == 3
    assert len(executor.thread_ids) <= 3
    assert len({id(session) for session in executor.sessions}) == 6
    assert sorted(session.case_id for session in executor.sessions) == sorted(case_ids)
    assert [v["case_id"] for v in outcome.verdicts] == case_ids
    assert all(v["result"] == "PASS" for v in outcome.verdicts)

    run_dir = tmp_path / "runs" / "r-concurrent"
    for case_id in case_ids:
        events = read_trace(run_dir, case_id)
        assert all(event["case_id"] == case_id for event in events)
        text = json.dumps(events, ensure_ascii=False)
        assert f"content-{case_id}" in text
        assert f"done-{case_id}" in text
        for other in case_ids:
            if other != case_id:
                assert other not in text, f"{case_id} trace leaked {other}"
        session_meta = read_json(run_dir / "sessions" / case_id / "session.json")
        assert session_meta["steps"] == 2
        assert session_meta["operator_summary"] == f"done-{case_id}"


def test_case_ids_filtering_and_plan_errors(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01", "N-02"], explore=["E-01"])
    plan_path = write_plan(tmp_path, plan_data)
    executor = FakeExecutor()
    llm = ScriptedLLM(operator=two_step_operator, judge=pass_judge_at_step(1))
    outcome = run_plan(
        plan_path,
        tmp_path / "runs",
        run_id="r-filter",
        executor=executor,
        llm=llm,
        case_ids=["N-02"],
    )
    assert outcome.exit_code == 0
    assert executor.started == ["N-02"]
    assert [v["case_id"] for v in outcome.verdicts] == ["N-02"]
    run_dir = tmp_path / "runs" / "r-filter"
    snapshot = Plan.load(run_dir / "plan.json")
    assert [case.case_id for case in snapshot.cases] == ["N-02"]
    assert read_json(run_dir / "run.json")["cases_planned"] == ["N-02"]

    for bad_case_ids in (["N-99"], ["E-01"], [], [""]):
        with pytest.raises(PlanError):
            run_plan(
                plan_path,
                tmp_path / "runs",
                run_id="r-bad-filter",
                executor=FakeExecutor(),
                llm=ScriptedLLM(operator=two_step_operator, judge=generic_pass_judge),
                case_ids=bad_case_ids,
            )
    assert not (tmp_path / "runs" / "r-bad-filter").exists()

    with pytest.raises(PlanError):
        run_plan(
            plan_path,
            tmp_path / "runs",
            run_id="r-bad-steps",
            max_steps=0,
            executor=FakeExecutor(),
            llm=ScriptedLLM(operator=two_step_operator, judge=generic_pass_judge),
        )
    assert not (tmp_path / "runs" / "r-bad-steps").exists()

    existing = tmp_path / "runs" / "r-exists"
    existing.mkdir(parents=True)
    with pytest.raises(PlanError):
        run_plan(
            plan_path,
            tmp_path / "runs",
            run_id="r-exists",
            executor=FakeExecutor(),
            llm=ScriptedLLM(operator=two_step_operator, judge=generic_pass_judge),
        )

    desktop_plan = plan_dict(
        cases=[case_dict("D-01", markers=False)],
        target={
            "name": "本地笔记",
            "entry": "/Applications/Notes.app",
            "version": "B",
            "platform": "desktop",
            "environment": "local",
            "seed_scheme": "none",
        },
        users=[{"user_id": "U1", "name": "新手", "persona": "谨慎"}],
        markers=False,
    )
    desktop_path = write_plan(tmp_path, desktop_plan, name="desktop-plan.json")
    with pytest.raises(PlanError, match="尚未支持"):
        run_plan(desktop_path, tmp_path / "runs", run_id="r-desktop", llm=ScriptedLLM())
    assert not (tmp_path / "runs" / "r-desktop").exists()

    bad_plan = write_plan(tmp_path, {"schema_version": 1}, name="bad-plan.json")
    with pytest.raises(PlanError):
        run_plan(bad_plan, tmp_path / "runs", executor=FakeExecutor(), llm=ScriptedLLM())


def test_judge_parse_retry_and_judge_llm_error(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01"])

    def done_operator(info) -> str:
        return operator_reply("完成", {"type": "done", "summary": "完成"})

    def judge_invalid_then_pass(info) -> str:
        if info.index == 1:
            return "这不是 JSON"
        checkpoints = checkpoints_from_judge_content(info.content)
        assert "上一次输出无效" in info.content
        return judge_reply(
            "PASS",
            "第二次有效",
            evidence=[
                {"checkpoint": cp, "step": 0, "summary": "看到“笔记正文”证据"}
                for cp in checkpoints
            ],
        )

    llm = ScriptedLLM(operator=done_operator, judge=judge_invalid_then_pass)
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-judge-retry",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 0
    assert outcome.verdicts[0]["result"] == "PASS"
    assert len(llm.judge_calls()) == 2

    llm_bad = ScriptedLLM(operator=done_operator, judge=lambda info: "still not json")
    outcome_bad = run_plan(
        write_plan(tmp_path, plan_data, name="plan2.json"),
        tmp_path / "runs",
        run_id="r-judge-bad",
        executor=FakeExecutor(),
        llm=llm_bad,
    )
    assert outcome_bad.exit_code == 2
    verdict = outcome_bad.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert "判定模型输出无法解析" in verdict["reason"]
    assert verdict["missing"]
    assert verdict["operator"]["finished_by"] == "done"
    assert len(llm_bad.judge_calls()) == 2

    def judge_raises(info) -> str:
        raise LLMError("model endpoint down")

    llm_err = ScriptedLLM(operator=done_operator, judge=judge_raises)
    outcome_err = run_plan(
        write_plan(tmp_path, plan_data, name="plan3.json"),
        tmp_path / "runs",
        run_id="r-judge-err",
        executor=FakeExecutor(),
        llm=llm_err,
    )
    assert outcome_err.exit_code == 2
    verdict_err = outcome_err.verdicts[0]
    assert verdict_err["result"] == "BLOCKED"
    assert "判定模型不可用" in verdict_err["reason"]
    assert verdict_err["missing"]
    assert verdict_err["operator"]["finished_by"] == "done"
    assert len(llm_err.judge_calls()) == 1


def test_operator_llm_error_skips_judge_and_blocks(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01"])
    plan_data["safety"]["redact"] = ["BOOM_SECRET"]

    def operator_raises(info) -> str:
        raise LLMError("upstream exploded BOOM_SECRET")

    def judge_never(info) -> str:
        raise AssertionError("judge must not be called when operator LLM errored")

    llm = ScriptedLLM(operator=operator_raises, judge=judge_never)
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-op-err",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 2
    assert llm.operator_calls() and not llm.judge_calls()
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["operator"]["finished_by"] == "llm_error"
    assert "操作者模型不可用或出错" in verdict["reason"]
    assert "BOOM_SECRET" not in verdict["reason"]
    assert verdict["missing"]
    run_dir = tmp_path / "runs" / "r-op-err"
    events = read_trace(run_dir, "N-01")
    assert [e["kind"] for e in events] == ["event", "observation", "event", "event"]
    assert events[2]["kind"] == "event" and events[2]["event"] == "llm_error"
    assert "BOOM_SECRET" not in json.dumps(events, ensure_ascii=False)
    assert "[redacted]" in events[2]["detail"]
    assert events[3]["event"] == "session_end" and events[3]["detail"] == "llm_error"
    session_meta = read_json(run_dir / "sessions" / "N-01" / "session.json")
    assert session_meta["status"] == "error"
    assert session_meta["finish_reason"] == "llm_error"


def test_operator_blocked_action_path(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01"])

    def operator(info) -> str:
        return operator_reply("找不到入口", {"type": "blocked", "reason": "界面上没有可用的新建按钮"})

    llm = ScriptedLLM(operator=operator, judge=generic_blocked_judge)
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-op-blocked",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.exit_code == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["operator"] == {
        "finished_by": "blocked",
        "summary": "界面上没有可用的新建按钮",
    }
    events = read_trace(tmp_path / "runs" / "r-op-blocked", "N-01")
    blocked_events = [e for e in events if e["kind"] == "event" and e["event"] == "operator_blocked"]
    assert len(blocked_events) == 1
    assert blocked_events[0]["step"] == 1
    session_meta = read_json(tmp_path / "runs" / "r-op-blocked" / "sessions" / "N-01" / "session.json")
    assert session_meta["finish_reason"] == "blocked"
    assert session_meta["status"] == "finished"


def test_executor_errors_are_blocked_not_crashes(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01"])

    # start_session raises
    llm1 = ScriptedLLM(operator=lambda info: AssertionError("must not run"), judge=generic_pass_judge)
    outcome1 = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-exec-start",
        executor=FakeExecutor(fail_start_cases={"N-01"}),
        llm=llm1,
    )
    assert outcome1.exit_code == 2
    assert outcome1.status == "completed"
    verdict1 = outcome1.verdicts[0]
    assert verdict1["result"] == "BLOCKED"
    assert verdict1["operator"]["finished_by"] == "executor_error"
    assert "执行器无法启动会话" in verdict1["reason"]
    assert not llm1.operator_calls() and not llm1.judge_calls()
    events1 = read_trace(tmp_path / "runs" / "r-exec-start", "N-01")
    assert [e["kind"] for e in events1] == ["event", "event"]
    assert events1[0]["event"] == "executor_error" and events1[1]["event"] == "session_end"
    meta1 = read_json(tmp_path / "runs" / "r-exec-start" / "sessions" / "N-01" / "session.json")
    assert meta1["status"] == "error" and meta1["finish_reason"] == "executor_error"
    assert meta1["steps"] == 0

    # observe(0) raises
    llm2 = ScriptedLLM(operator=lambda info: AssertionError("must not run"), judge=generic_pass_judge)
    outcome2 = run_plan(
        write_plan(tmp_path, plan_data, name="plan2.json"),
        tmp_path / "runs",
        run_id="r-exec-observe",
        executor=FakeExecutor(fail_observe_cases={"N-01"}),
        llm=llm2,
    )
    assert outcome2.exit_code == 2
    verdict2 = outcome2.verdicts[0]
    assert verdict2["result"] == "BLOCKED"
    assert verdict2["operator"]["finished_by"] == "executor_error"
    assert "执行器未产生任何观察" in verdict2["reason"]
    assert not llm2.operator_calls() and not llm2.judge_calls()
    events2 = read_trace(tmp_path / "runs" / "r-exec-observe", "N-01")
    assert [e["kind"] for e in events2] == ["event", "event", "event"]
    assert events2[0]["event"] == "session_start"
    assert events2[1]["event"] == "executor_error"
    assert events2[2]["event"] == "session_end"
    assert not any(e["kind"] == "observation" for e in events2)

    # act raises after initial observation
    def wait_operator(info) -> str:
        return operator_reply("等待", {"type": "wait"})

    llm3 = ScriptedLLM(operator=wait_operator, judge=generic_blocked_judge)
    outcome3 = run_plan(
        write_plan(tmp_path, plan_data, name="plan3.json"),
        tmp_path / "runs",
        run_id="r-exec-act",
        executor=FakeExecutor(fail_act_cases={"N-01"}),
        llm=llm3,
    )
    assert outcome3.exit_code == 2
    verdict3 = outcome3.verdicts[0]
    assert verdict3["result"] == "BLOCKED"
    assert verdict3["operator"]["finished_by"] == "executor_error"
    assert len(llm3.judge_calls()) == 1  # initial observation exists, so judge runs
    events3 = read_trace(tmp_path / "runs" / "r-exec-act", "N-01")
    action_events = [e for e in events3 if e["kind"] == "action"]
    assert len(action_events) == 1 and action_events[0]["ok"] is False
    assert "executor error" in action_events[0]["error"]
    assert any(e["kind"] == "event" and e["event"] == "executor_error" for e in events3)
    meta3 = read_json(tmp_path / "runs" / "r-exec-act" / "sessions" / "N-01" / "session.json")
    assert meta3["status"] == "error"
    assert meta3["finish_reason"] == "executor_error"
    assert meta3["steps"] == 1


def test_redaction_reaches_prompts_trace_session_and_verdicts(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-01"])
    plan_data["safety"]["redact"] = ["SECRET_LITERAL"]
    dirty = (
        "联系 alice@example.com 路径 /Users/alice/secret "
        "密钥 sk-abcdefghijklmnop1234 SECRET_LITERAL 正文"
    )

    def observe_hook(session, step) -> None:
        session.state["text"] = dirty

    def operator(info) -> str:
        return operator_reply(
            "完成", {"type": "done", "summary": "完成 alice@example.com SECRET_LITERAL"}
        )

    def judge(info) -> str:
        checkpoints = checkpoints_from_judge_content(info.content)
        return judge_reply(
            "PASS",
            "路径 /Users/alice 原因 alice@example.com",
            evidence=[
                {
                    "checkpoint": cp,
                    "step": 0,
                    "summary": "证据 “联系 [redacted-email]” bob@example.com SECRET_LITERAL",
                }
                for cp in checkpoints
            ],
        )

    llm = ScriptedLLM(operator=operator, judge=judge)
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-redact",
        executor=FakeExecutor(observe_hook=observe_hook),
        llm=llm,
    )
    assert outcome.exit_code == 0
    secrets = (
        "alice@example.com",
        "bob@example.com",
        "/Users/alice",
        "sk-abcdefghijklmnop1234",
        "SECRET_LITERAL",
    )
    for call in llm.calls:
        for secret in secrets:
            assert secret not in call.full_text, f"{call.kind} prompt leaked {secret}"
    assert "[redacted-email]" in llm.operator_calls()[0].content
    assert "[redacted-secret]" in llm.operator_calls()[0].content
    assert "[redacted]" in llm.operator_calls()[0].content

    run_dir = tmp_path / "runs" / "r-redact"
    artifacts = [
        run_dir / "sessions" / "N-01" / "trace.jsonl",
        run_dir / "sessions" / "N-01" / "session.json",
        run_dir / "verdicts.json",
    ]
    for path in artifacts:
        text = path.read_text(encoding="utf-8")
        for secret in secrets:
            assert secret not in text, f"{path.name} leaked {secret}"
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "PASS"
    assert "[redacted-email]" in verdict["reason"]
    assert verdict["evidence"][0]["summary"].startswith("证据 ")
    assert "[redacted-email]" in verdict["evidence"][0]["summary"]
    assert "[redacted]" in verdict["operator"]["summary"]
    assert "[redacted-email]" in verdict["operator"]["summary"]
    trace_text = artifacts[0].read_text(encoding="utf-8")
    assert "[redacted-email]" in trace_text
    assert "[redacted-secret]" in trace_text
    assert "[redacted]" in trace_text


def test_retest_of_is_recorded_in_run_json(tmp_path: Path) -> None:
    plan_data = multi_plan(["N-03"])
    retest_of = {
        "run_id": "r-original",
        "case_ids": ["N-03"],
        "target_version_from": "A",
    }
    llm = ScriptedLLM(operator=two_step_operator, judge=pass_judge_at_step(1))
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-retest",
        executor=FakeExecutor(),
        llm=llm,
        retest_of=retest_of,
    )
    assert outcome.exit_code == 0
    run_meta = read_json(outcome.run_dir / "run.json")
    assert run_meta["retest_of"] == retest_of


def test_safety_blocked_error_appends_trace_event_and_keeps_verdict_chain(
    tmp_path: Path,
) -> None:
    """非实机证据：假执行器返回 safety-blocked 错误，不使用真实浏览器。"""
    plan_data = multi_plan(["N-01"])
    plan_data["safety"]["redact"] = ["SECRET_LITERAL"]
    replies = [
        operator_reply("点击入口", {"type": "click", "target": "e2"}),
        operator_reply("看到被阻止，结束", {"type": "done", "summary": "完成"}),
    ]
    blocked_error = (
        "safety-blocked: 支付 in 立即支付 SECRET_LITERAL "
        "alice@example.com /Users/alice"
    )

    def operator(info) -> str:
        return replies[info.index - 1]

    def act_hook(session, action, step):
        if action.type == "click":
            return ActionResult(
                ok=False,
                error=blocked_error,
                observation=session._observe(step),
            )
        return None

    executor = FakeExecutor(act_hook=act_hook)
    llm = ScriptedLLM(operator=operator, judge=pass_judge_at_step(0))
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-safety-blocked",
        executor=executor,
        llm=llm,
    )
    assert outcome.status == "completed"
    assert outcome.exit_code == 0
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "PASS"
    assert verdict["operator"]["finished_by"] == "done"

    run_dir = outcome.run_dir
    events = read_trace(run_dir, "N-01")
    action_index = next(
        i
        for i, event in enumerate(events)
        if event["kind"] == "action" and event["step"] == 1
    )
    action_event = events[action_index]
    assert action_event["ok"] is False
    assert action_event["error"].startswith("safety-blocked:")
    safety_event = events[action_index + 1]
    assert list(safety_event.keys()) == ["ts", "case_id", "kind", "step", "event", "detail"]
    assert safety_event["case_id"] == "N-01"
    assert safety_event["kind"] == "event"
    assert safety_event["step"] == 1
    assert safety_event["event"] == "safety_blocked"
    assert safety_event["detail"] == action_event["error"]
    assert "[redacted]" in safety_event["detail"]
    assert "[redacted-email]" in safety_event["detail"]
    trace_text = json.dumps(events, ensure_ascii=False)
    for secret in ("SECRET_LITERAL", "alice@example.com", "/Users/alice"):
        assert secret not in trace_text
    # The observation and subsequent step follow immediately, preserving the chain.
    assert events[action_index + 2]["kind"] == "observation"
    assert events[action_index + 2]["step"] == 1
    assert [e["step"] for e in events if e["kind"] == "observation"] == [0, 1, 2]
    session_meta = read_json(run_dir / "sessions" / "N-01" / "session.json")
    assert session_meta["steps"] == 2
    assert session_meta["finish_reason"] == "done"
    judge_content = llm.judge_calls()[0].content
    assert "safety_blocked" in judge_content
    assert "SECRET_LITERAL" not in judge_content


@pytest.mark.parametrize(
    "bad_run_id",
    [
        "../escape",
        "/abs",
        "a/b",
        "",
        "   ",
        ".",
        "..",
        "a..b",
        "a\\b",
        "bad id",
        "-leading-dot",
        "x" * 129,
        123,
    ],
    ids=[
        "parent_escape",
        "absolute",
        "slash",
        "empty",
        "whitespace",
        "dot",
        "dotdot",
        "embedded_dotdot",
        "backslash",
        "space",
        "leading_punct",
        "too_long",
        "non_string",
    ],
)
def test_run_plan_rejects_unsafe_run_ids_without_creating_files(
    tmp_path: Path, bad_run_id
) -> None:
    """非实机证据：假执行器等，不变更任何文件系统产物之外的状态。"""
    plan_path = write_plan(tmp_path, multi_plan(["N-01"]))
    before = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    runs_dir = tmp_path / "runs"
    with pytest.raises(PlanError, match="run_id"):
        run_plan(
            plan_path,
            runs_dir,
            run_id=bad_run_id,
            executor=FakeExecutor(),
            llm=ScriptedLLM(operator=two_step_operator, judge=pass_judge_at_step(0)),
        )
    after = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    assert after == before
    assert not runs_dir.exists()


def test_run_plan_rejects_run_dir_resolving_outside_runs_dir(tmp_path: Path) -> None:
    """非实机证据：用 symlink 模拟 run_dir 越界，断言不创建/写入文件。"""
    plan_path = write_plan(tmp_path, multi_plan(["N-01"]))
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    link = runs_dir / "r-escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError as exc:  # pragma: no cover - environment without symlinks
        pytest.skip(f"symlink not supported: {exc}")
    before = sorted(
        p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")
    )
    with pytest.raises(PlanError, match="escapes"):
        run_plan(
            plan_path,
            runs_dir,
            run_id="r-escape",
            executor=FakeExecutor(),
            llm=ScriptedLLM(operator=two_step_operator, judge=pass_judge_at_step(0)),
        )
    after = sorted(
        p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")
    )
    assert after == before
    assert list(outside.iterdir()) == []
    assert link.is_symlink()


def test_valid_safe_run_id_still_works(tmp_path: Path) -> None:
    """非实机证据：合法 run_id 仍正常创建运行目录与工件。"""
    llm = ScriptedLLM(operator=two_step_operator, judge=pass_judge_at_step(1))
    outcome = run_plan(
        write_plan(tmp_path, multi_plan(["N-01"])),
        tmp_path / "runs",
        run_id="r-ok_1.2",
        executor=FakeExecutor(),
        llm=llm,
    )
    assert outcome.run_id == "r-ok_1.2"
    assert outcome.exit_code == 0
    assert outcome.run_dir == tmp_path / "runs" / "r-ok_1.2"
    assert (outcome.run_dir / "run.json").exists()


def test_core_exports_and_llm_client_constructor() -> None:
    from tapjury import core

    assert core.run_plan is run_plan
    assert core.RunOutcome is RunOutcome
    assert core.LLMClient is LLMClient
    assert core.LLMError is LLMError
    assert set(core.__all__) == {
        "run_plan",
        "RunOutcome",
        "LLMClient",
        "LLMError",
        "auto_plan",
        "PlannerError",
        "PlannerBlocked",
    }
