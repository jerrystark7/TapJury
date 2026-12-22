"""`tapjury stop` and `tapjury status` unit tests.

非实机证据 / NOT real-device evidence: fake executor/LLM and fake report
builder only; no Chrome, real product or real model endpoint is involved.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import pytest

from cli_fakes import (
    FakeExecutor,
    FakeReportRecorder,
    RunnerHarness,
    blocked_judge,
    done_operator,
    file_manifest,
    notes_plan_dict,
    operator_reply,
    pass_judge,
    scripted_llm,
    write_plan,
)
from tapjury import cli
from tapjury.shared.paths import RunPaths


def _write_run_dir(run_dir: Path, run_meta: dict, verdicts: dict | None = None) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run.json").write_text(
        json.dumps(run_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if verdicts is not None:
        (run_dir / "verdicts.json").write_text(
            json.dumps(verdicts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


def _install_fake_reports(
    monkeypatch: pytest.MonkeyPatch, recorder: FakeReportRecorder | None = None
) -> FakeReportRecorder:
    recorder = recorder or FakeReportRecorder()
    monkeypatch.setattr(cli, "_call_build_run_report", recorder.build_run_report)
    monkeypatch.setattr(cli, "_call_build_retest_report", recorder.build_retest_report)
    return recorder


# ---------------------------------------------------------------------------
# stop
# ---------------------------------------------------------------------------

def test_stop_writes_control_json_atomically_and_is_idempotent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = tmp_path / "runs" / "r-active"
    _write_run_dir(
        run_dir,
        {
            "run_id": "r-active",
            "status": "error",
            "finished_at": None,
            "stop_reason": None,
            "cases_planned": ["N-01"],
        },
    )

    assert cli.main(["stop", "--run", str(run_dir)]) == 0
    captured = capsys.readouterr()
    assert str(run_dir / "control.json") in captured.out
    control_path = run_dir / "control.json"
    control = json.loads(control_path.read_text(encoding="utf-8"))
    assert set(control) == {"action", "case_id", "requested_at", "source"}
    assert control["action"] == "stop_all"
    assert control["case_id"] is None
    assert control["source"] == "cli"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", control["requested_at"])
    # No temporary files left behind by the atomic write.
    leftovers = [p.name for p in run_dir.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []

    # Calling stop again on a still-running dir is harmless and keeps exit 0.
    assert cli.main(["stop", "--run", str(run_dir)]) == 0
    capsys.readouterr()
    again = json.loads(control_path.read_text(encoding="utf-8"))
    assert again["action"] == "stop_all"
    assert again["case_id"] is None


def test_stop_with_case_writes_stop_case_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = tmp_path / "runs" / "r-active"
    _write_run_dir(
        run_dir,
        {"run_id": "r-active", "status": "error", "finished_at": None},
    )
    code = cli.main(["stop", "--run", str(run_dir), "--case", "N-03", "--json"])
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["action"] == "stop_case"
    assert payload["case_id"] == "N-03"
    assert payload["written"] is True
    assert payload["already_finished"] is False
    assert payload["control_json"] == str(run_dir / "control.json")
    control = json.loads((run_dir / "control.json").read_text(encoding="utf-8"))
    assert control["action"] == "stop_case"
    assert control["case_id"] == "N-03"
    assert control["source"] == "cli"


def test_stop_on_finished_run_is_noop_and_returns_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = tmp_path / "runs" / "r-done"
    _write_run_dir(
        run_dir,
        {
            "run_id": "r-done",
            "status": "completed",
            "finished_at": "2026-12-22T10:00:00Z",
        },
    )
    code = cli.main(["stop", "--run", str(run_dir), "--json"])
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["written"] is False
    assert payload["already_finished"] is True
    assert payload["control_json"] is None
    assert not (run_dir / "control.json").exists()

    # Also harmless for a run directory that was stopped earlier.
    stopped_dir = tmp_path / "runs" / "r-stopped"
    _write_run_dir(
        stopped_dir,
        {
            "run_id": "r-stopped",
            "status": "stopped",
            "finished_at": "2026-12-22T10:01:00Z",
        },
    )
    assert cli.main(["stop", "--run", str(stopped_dir)]) == 0
    assert not (stopped_dir / "control.json").exists()


def test_stop_errors_for_missing_dir_or_bad_arguments(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["stop", "--run", str(tmp_path / "missing")]) == 3
    assert "tapjury:" in capsys.readouterr().err

    file_path = tmp_path / "not-a-dir"
    file_path.write_text("x", encoding="utf-8")
    assert cli.main(["stop", "--run", str(file_path)]) == 3
    capsys.readouterr()

    run_dir = tmp_path / "r-bad"
    _write_run_dir(run_dir, {"run_id": "r-bad"})
    assert cli.main(["stop", "--run", str(run_dir), "--case", "   "]) == 3
    assert "tapjury:" in capsys.readouterr().err

    corrupt = tmp_path / "r-corrupt"
    corrupt.mkdir()
    (corrupt / "run.json").write_text("{not json", encoding="utf-8")
    assert cli.main(["stop", "--run", str(corrupt)]) == 3
    assert "tapjury:" in capsys.readouterr().err


def test_stop_written_during_real_cli_run_stops_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01", "N-02"]))
    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / "r-early-stop"
    started = threading.Event()

    def operator(info) -> str:
        deadline = time.time() + 5.0
        while not (run_dir / "control.json").exists() and time.time() < deadline:
            time.sleep(0.01)
        return operator_reply("看到停止控制前等待", {"type": "wait"})

    harness = RunnerHarness(monkeypatch)
    harness.use(
        executor=FakeExecutor(start_hook=lambda case, user: started.set()),
        llm=scripted_llm(operator=operator, judge=blocked_judge),
    )
    _install_fake_reports(monkeypatch)

    results: list[int] = []

    def run_thread() -> None:
        results.append(
            cli.main(
                [
                    "run",
                    "--plan",
                    str(plan),
                    "--runs-dir",
                    str(runs_dir),
                    "--run-id",
                    "r-early-stop",
                ]
            )
        )

    thread = threading.Thread(target=run_thread)
    thread.start()
    assert started.wait(timeout=5.0)
    deadline = time.time() + 5.0
    while not (run_dir / "run.json").exists() and time.time() < deadline:
        time.sleep(0.01)

    assert cli.main(["stop", "--run", str(run_dir)]) == 0
    thread.join(timeout=10.0)
    assert not thread.is_alive()
    assert results == [2]

    meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert meta["status"] == "stopped"
    assert meta["stop_reason"] == "control:stop_all"
    verdicts = json.loads((run_dir / "verdicts.json").read_text(encoding="utf-8"))
    assert all(item["result"] in ("BLOCKED", "NOT_RUN") for item in verdicts["verdicts"])
    assert (run_dir / "report.json").is_file()


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------

def test_status_json_and_text_are_read_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01", "N-02"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    run_dir = tmp_path / "runs" / "r-status"
    assert (
        cli.main(
            [
                "run",
                "--plan",
                str(plan),
                "--runs-dir",
                str(tmp_path / "runs"),
                "--run-id",
                "r-status",
            ]
        )
        == 0
    )
    capsys.readouterr()
    before = file_manifest(run_dir)
    before_listing = sorted(str(p.relative_to(run_dir)) for p in run_dir.rglob("*"))

    assert cli.main(["status", "--run", str(run_dir)]) == 0
    text = capsys.readouterr().out
    assert "r-status" in text
    assert "completed" in text
    assert "must_total=2" in text
    assert "pass=2" in text

    assert cli.main(["status", "--run", str(run_dir), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["run_id"] == "r-status"
    assert payload["run_dir"] == str(run_dir)
    assert payload["status"] == "completed"
    assert payload["stop_reason"] is None
    assert payload["retest_of"] is None
    assert payload["cases_planned"] == ["N-01", "N-02"]
    assert payload["counts"] == {
        "must_total": 2,
        "attempted": 2,
        "conclusive": 2,
        "pass": 2,
        "fail": 0,
        "blocked": 0,
        "not_run": 0,
    }
    assert [item["case_id"] for item in payload["cases"]] == ["N-01", "N-02"]
    assert all(item["result"] == "PASS" for item in payload["cases"])

    after = file_manifest(run_dir)
    after_listing = sorted(str(p.relative_to(run_dir)) for p in run_dir.rglob("*"))
    assert before == after
    assert before_listing == after_listing


def test_status_counts_stopped_run_with_mixed_results(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = tmp_path / "r-mixed"
    _write_run_dir(
        run_dir,
        {
            "run_id": "r-mixed",
            "status": "stopped",
            "stop_reason": "control:stop_all",
            "finished_at": "2026-12-22T10:02:00Z",
            "cases_planned": ["N-01", "N-02", "N-03"],
            "cases_run": ["N-01", "N-02"],
        },
        {
            "schema_version": 1,
            "run_id": "r-mixed",
            "verdicts": [
                {"case_id": "N-01", "result": "BLOCKED", "reason": "被停止"},
                {"case_id": "N-02", "result": "PASS", "reason": "通过"},
                {"case_id": "N-03", "result": "NOT_RUN", "reason": "停止时尚未开始"},
            ],
        },
    )
    assert cli.main(["status", "--run", str(run_dir), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "stopped"
    assert payload["stop_reason"] == "control:stop_all"
    assert payload["counts"] == {
        "must_total": 3,
        "attempted": 2,
        "conclusive": 1,
        "pass": 1,
        "fail": 0,
        "blocked": 1,
        "not_run": 1,
    }
    assert [item["result"] for item in payload["cases"]] == ["BLOCKED", "PASS", "NOT_RUN"]


def test_status_without_verdicts_reads_run_json_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = tmp_path / "r-running"
    _write_run_dir(
        run_dir,
        {
            "run_id": "r-running",
            "status": "error",
            "stop_reason": None,
            "finished_at": None,
            "cases_planned": ["N-01", "N-02"],
            "cases_run": [],
        },
    )
    assert cli.main(["status", "--run", str(run_dir), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "error"
    assert payload["finished_at"] is None
    assert payload["cases"] == []
    assert payload["counts"] == {
        "must_total": 2,
        "attempted": 0,
        "conclusive": 0,
        "pass": 0,
        "fail": 0,
        "blocked": 0,
        "not_run": 0,
    }
    assert sorted(p.name for p in run_dir.iterdir()) == ["run.json"]


def test_status_errors_map_to_exit_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["status", "--run", str(tmp_path / "missing")]) == 3
    assert "tapjury:" in capsys.readouterr().err

    empty = tmp_path / "empty"
    empty.mkdir()
    assert cli.main(["status", "--run", str(empty)]) == 3
    assert "run.json" in capsys.readouterr().err

    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "run.json").write_text("{nope", encoding="utf-8")
    assert cli.main(["status", "--run", str(bad)]) == 3
    capsys.readouterr()

    bad_verdicts = tmp_path / "bad-verdicts"
    _write_run_dir(bad_verdicts, {"run_id": "x", "status": "completed"})
    (bad_verdicts / "verdicts.json").write_text('{"verdicts": "nope"}', encoding="utf-8")
    assert cli.main(["status", "--run", str(bad_verdicts)]) == 3
    assert "verdicts.json" in capsys.readouterr().err
