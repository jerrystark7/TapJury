"""`tapjury run` unit tests: exit codes, JSON summary, SIGINT and failures.

非实机证据 / NOT real-device evidence: fake executor and scripted fake LLM
through the real runner, plus a fake report builder. No Chrome, real product or
real model endpoint is involved.
"""
from __future__ import annotations

import json
import os
import signal
import time
from pathlib import Path

import pytest

from cli_fakes import (
    FakeExecutor,
    FakeReportRecorder,
    RunnerHarness,
    ScriptedLLM,
    blocked_judge,
    done_operator,
    fail_judge,
    notes_plan_dict,
    pass_judge,
    scripted_llm,
    write_plan,
)
from tapjury import cli
from tapjury.shared.paths import RunPaths

SUMMARY_KEYS = {
    "run_id",
    "run_dir",
    "report_json",
    "report_md",
    "counts",
    "exit_code",
    "live_url",
    "report_url",
}
COUNT_KEYS = {
    "must_total",
    "attempted",
    "conclusive",
    "pass",
    "fail",
    "blocked",
    "not_run",
}


def _install_fake_reports(
    monkeypatch: pytest.MonkeyPatch, recorder: FakeReportRecorder | None = None
) -> FakeReportRecorder:
    recorder = recorder or FakeReportRecorder()
    monkeypatch.setattr(cli, "_call_build_run_report", recorder.build_run_report)
    monkeypatch.setattr(cli, "_call_build_retest_report", recorder.build_retest_report)
    return recorder


def _run_args(tmp_path: Path, plan: Path, *, json_flag: bool = False, run_id: str = "r-cli") -> list[str]:
    args = [
        "run",
        "--plan",
        str(plan),
        "--runs-dir",
        str(tmp_path / "runs"),
        "--run-id",
        run_id,
    ]
    if json_flag:
        args.append("--json")
    return args


def test_run_pass_exit_0_prints_report_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01", "N-02"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    recorder = _install_fake_reports(monkeypatch)

    code = cli.main(_run_args(tmp_path, plan))
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    run_dir = tmp_path / "runs" / "r-cli"
    assert str(run_dir / "report.md") in captured.out
    assert str(run_dir / "report.json") in captured.out
    assert recorder.run_calls == [run_dir]
    assert (run_dir / "report.json").is_file()
    assert (run_dir / "report.md").is_file()
    verdicts = json.loads((run_dir / "verdicts.json").read_text(encoding="utf-8"))
    assert [item["result"] for item in verdicts["verdicts"]] == ["PASS", "PASS"]
    # The fake runner harness still went through the real run_plan signature.
    assert harness.calls[0]["kwargs"]["retest_of"] is None
    assert harness.calls[0]["kwargs"]["max_steps"] == 20


def test_run_json_fields_and_counts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01", "N-02"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)

    code = cli.main(_run_args(tmp_path, plan, json_flag=True))
    captured = capsys.readouterr()
    assert code == 0
    summary = json.loads(captured.out)
    assert set(summary) == SUMMARY_KEYS
    assert set(summary["counts"]) == COUNT_KEYS
    run_dir = tmp_path / "runs" / "r-cli"
    assert summary["run_id"] == "r-cli"
    assert summary["run_dir"] == str(run_dir)
    assert summary["report_json"] == str(run_dir / "report.json")
    assert summary["report_md"] == str(run_dir / "report.md")
    assert summary["exit_code"] == 0
    assert summary["live_url"] is None
    assert summary["report_url"] is None
    assert summary["counts"] == {
        "must_total": 2,
        "attempted": 2,
        "conclusive": 2,
        "pass": 2,
        "fail": 0,
        "blocked": 0,
        "not_run": 0,
    }


def test_run_fail_verdict_exit_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=fail_judge))
    _install_fake_reports(monkeypatch)

    code = cli.main(_run_args(tmp_path, plan, json_flag=True))
    captured = capsys.readouterr()
    assert code == 1
    summary = json.loads(captured.out)
    assert summary["exit_code"] == 1
    assert summary["counts"]["fail"] == 1
    assert summary["counts"]["pass"] == 0
    assert summary["counts"]["conclusive"] == 1


def test_run_blocked_verdict_exit_2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=blocked_judge))
    _install_fake_reports(monkeypatch)

    code = cli.main(_run_args(tmp_path, plan, json_flag=True))
    captured = capsys.readouterr()
    assert code == 2
    summary = json.loads(captured.out)
    assert summary["exit_code"] == 2
    assert summary["counts"]["blocked"] == 1
    assert summary["counts"]["fail"] == 0


def test_run_without_model_config_blocks_cases_exit_2_without_web_executor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # No env model config (cleared by autouse fixture); run_plan must not need
    # tapjury.web when the model is unavailable.
    plan = write_plan(tmp_path, notes_plan_dict(["N-01", "N-02"]))
    recorder = _install_fake_reports(monkeypatch)

    code = cli.main(_run_args(tmp_path, plan, json_flag=True))
    captured = capsys.readouterr()
    assert code == 2
    summary = json.loads(captured.out)
    assert summary["exit_code"] == 2
    assert summary["counts"] == {
        "must_total": 2,
        "attempted": 2,
        "conclusive": 0,
        "pass": 0,
        "fail": 0,
        "blocked": 2,
        "not_run": 0,
    }
    run_dir = tmp_path / "runs" / "r-cli"
    assert recorder.run_calls == [run_dir]
    verdicts = json.loads((run_dir / "verdicts.json").read_text(encoding="utf-8"))
    assert [item["result"] for item in verdicts["verdicts"]] == ["BLOCKED", "BLOCKED"]
    for item in verdicts["verdicts"]:
        assert item["reason"].startswith("模型不可用：未配置")
    assert not (run_dir / "browser").exists()


def test_missing_report_module_gives_clear_error_and_exit_4(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))

    def missing_report(run_dir: Path) -> dict:
        raise ModuleNotFoundError("No module named 'tapjury.report'")

    monkeypatch.setattr(cli, "_call_build_run_report", missing_report)

    code = cli.main(_run_args(tmp_path, plan, json_flag=True))
    captured = capsys.readouterr()
    assert code == 4
    assert "tapjury.report.build" in captured.err
    summary = json.loads(captured.out)
    assert set(summary) == SUMMARY_KEYS
    assert summary["exit_code"] == 4
    # Run artifacts were still written before report generation failed.
    assert (tmp_path / "runs" / "r-cli" / "verdicts.json").is_file()


def test_report_builder_exception_exit_4(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    recorder = FakeReportRecorder()
    recorder.run_error = RuntimeError("disk full")
    _install_fake_reports(monkeypatch, recorder)

    code = cli.main(_run_args(tmp_path, plan))
    captured = capsys.readouterr()
    assert code == 4
    assert "报告生成失败" in captured.err
    assert "disk full" in captured.err
    assert recorder.run_calls == [tmp_path / "runs" / "r-cli"]


def test_unexpected_runner_exception_exit_4(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    import tapjury.core.runner as runner_module

    def exploding_run_plan(*args, **kwargs):
        raise RuntimeError("unexpected crash")

    monkeypatch.setattr(runner_module, "run_plan", exploding_run_plan)
    recorder = _install_fake_reports(monkeypatch)

    code = cli.main(_run_args(tmp_path, plan))
    captured = capsys.readouterr()
    assert code == 4
    assert "unexpected crash" in captured.err
    assert recorder.run_calls == []


def test_sigint_sets_stop_all_still_writes_report_and_restores_handler(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01", "N-02"]))
    _install_fake_reports(monkeypatch)
    import tapjury.core.runner as runner_module

    real_run_plan = runner_module.run_plan
    operator_calls = {"count": 0}

    def wrapper(plan_path, runs_dir, **kwargs):
        os.kill(os.getpid(), signal.SIGINT)
        stop_event = kwargs.get("stop_event")
        deadline = time.time() + 2.0
        while stop_event is not None and not stop_event.is_set() and time.time() < deadline:
            time.sleep(0.01)
        assert stop_event is not None and stop_event.is_set()
        return real_run_plan(
            plan_path,
            runs_dir,
            executor=FakeExecutor(),
            llm=ScriptedLLM(
                operator=lambda info: operator_calls.__setitem__(
                    "count", operator_calls["count"] + 1
                )
                or done_operator(info),
                judge=blocked_judge,
            ),
            **kwargs,
        )

    monkeypatch.setattr(runner_module, "run_plan", wrapper)
    previous_handler = signal.getsignal(signal.SIGINT)

    code = cli.main(_run_args(tmp_path, plan, json_flag=True))
    captured = capsys.readouterr()
    assert code == 2
    assert operator_calls["count"] == 0
    assert signal.getsignal(signal.SIGINT) == previous_handler

    run_dir = tmp_path / "runs" / "r-cli"
    assert (run_dir / "report.json").is_file()
    meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert meta["status"] == "stopped"
    assert meta["stop_reason"] == "signal:SIGINT"
    verdicts = json.loads((run_dir / "verdicts.json").read_text(encoding="utf-8"))
    assert [item["result"] for item in verdicts["verdicts"]] == ["NOT_RUN", "NOT_RUN"]
    summary = json.loads(captured.out)
    assert summary["exit_code"] == 2
    assert summary["counts"]["not_run"] == 2
    assert summary["counts"]["must_total"] == 2
    assert RunPaths(run_dir).report_md.is_file()
