"""`tapjury report` and `tapjury handle` unit tests.

非实机证据 / NOT real-device evidence: fake executor/LLM and fake report
builder only; no Chrome, real product or real model endpoint is involved.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from cli_fakes import (
    FakeReportRecorder,
    RunnerHarness,
    file_manifest,
    notes_plan_dict,
    pass_judge,
    scripted_llm,
    write_plan,
)
from tapjury import cli
from tapjury.shared.paths import RunPaths


def _install_fake_reports(
    monkeypatch: pytest.MonkeyPatch, recorder: FakeReportRecorder | None = None
) -> FakeReportRecorder:
    recorder = recorder or FakeReportRecorder()
    monkeypatch.setattr(cli, "_call_build_run_report", recorder.build_run_report)
    monkeypatch.setattr(cli, "_call_build_retest_report", recorder.build_retest_report)
    return recorder


def _make_completed_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    case_ids: list[str] | None = None,
    run_id: str = "r-report",
    judge=pass_judge,
) -> tuple[Path, FakeReportRecorder]:
    plan = write_plan(tmp_path, notes_plan_dict(case_ids or ["N-01", "N-02"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=judge))
    recorder = _install_fake_reports(monkeypatch)
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(tmp_path / "runs"),
            "--run-id",
            run_id,
        ]
    )
    assert code in (0, 1)
    return tmp_path / "runs" / run_id, recorder


def test_report_rebuilds_only_report_files_and_json_fields(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_dir, recorder = _make_completed_run(tmp_path, monkeypatch)
    capsys.readouterr()

    # Corrupt the report files to prove `report` regenerates them.
    (run_dir / "report.json").write_text("{stale", encoding="utf-8")
    (run_dir / "report.md").write_text("stale", encoding="utf-8")
    before = file_manifest(run_dir)
    before = {k: v for k, v in before.items() if k not in ("report.json", "report.md")}
    recorder.run_calls.clear()

    code = cli.main(["report", "--run", str(run_dir)])
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert str(run_dir / "report.md") in captured.out
    assert str(run_dir / "report.json") in captured.out
    assert recorder.run_calls == [run_dir]

    after = file_manifest(run_dir)
    after = {k: v for k, v in after.items() if k not in ("report.json", "report.md")}
    assert before == after
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert report["run_id"] == "r-report"
    assert report["counts"]["pass"] == 2
    assert (run_dir / "report.md").read_text(encoding="utf-8").startswith("# TapJury")

    recorder.run_calls.clear()
    assert cli.main(["report", "--run", str(run_dir), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["run_id"] == "r-report"
    assert payload["run_dir"] == str(run_dir)
    assert payload["report_json"] == str(run_dir / "report.json")
    assert payload["report_md"] == str(run_dir / "report.md")
    assert payload["counts"]["must_total"] == 2
    assert payload["counts"]["pass"] == 2


def test_report_errors_map_to_exit_3_and_failures_to_exit_4(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["report", "--run", str(tmp_path / "missing")]) == 3
    assert "tapjury:" in capsys.readouterr().err

    run_dir, _ = _make_completed_run(tmp_path, monkeypatch)
    capsys.readouterr()
    for filename in ("run.json", "plan.json", "verdicts.json"):
        broken = tmp_path / f"missing-{filename}"
        broken.mkdir()
        for other in ("run.json", "plan.json", "verdicts.json", "report.json"):
            if other != filename:
                (broken / other).write_text(
                    (run_dir / other).read_text(encoding="utf-8"), encoding="utf-8"
                )
        assert cli.main(["report", "--run", str(broken)]) == 3
        assert filename in capsys.readouterr().err

    corrupt = tmp_path / "corrupt-run"
    corrupt.mkdir()
    (corrupt / "run.json").write_text("{bad", encoding="utf-8")
    (corrupt / "plan.json").write_text("{}", encoding="utf-8")
    (corrupt / "verdicts.json").write_text('{"verdicts": []}', encoding="utf-8")
    assert cli.main(["report", "--run", str(corrupt)]) == 3
    capsys.readouterr()

    recorder = FakeReportRecorder()
    recorder.run_error = RuntimeError("report blew up")
    _install_fake_reports(monkeypatch, recorder)
    assert cli.main(["report", "--run", str(run_dir)]) == 4
    captured = capsys.readouterr()
    assert "报告生成失败" in captured.err
    assert "report blew up" in captured.err

    def import_error(run_dir_arg: Path) -> dict:
        raise ImportError("No module named 'tapjury.report'")

    monkeypatch.setattr(cli, "_call_build_run_report", import_error)
    assert cli.main(["report", "--run", str(run_dir)]) == 4
    captured = capsys.readouterr()
    assert "tapjury.report.build" in captured.err


def test_handle_marks_and_undoes_issue_and_preserves_other_entries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_dir, recorder = _make_completed_run(tmp_path, monkeypatch, judge=pass_judge)
    capsys.readouterr()
    handled_path = run_dir / "handled.json"
    handled_path.write_text(
        json.dumps({"I-09": {"handled": True, "updated_at": "2026-01-01T00:00:00Z"}})
        + "\n",
        encoding="utf-8",
    )
    recorder.run_calls.clear()

    assert cli.main(["handle", "--run", str(run_dir), "--issue", "I-01", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["run_id"] == "r-report"
    assert payload["run_dir"] == str(run_dir)
    assert payload["issue_id"] == "I-01"
    assert payload["handled"] is True
    assert payload["handled_json"] == str(handled_path)
    assert payload["report_json"] == str(run_dir / "report.json")
    assert payload["report_md"] == str(run_dir / "report.md")
    assert payload["counts"]["must_total"] == 2
    assert recorder.run_calls == [run_dir]

    handled = json.loads(handled_path.read_text(encoding="utf-8"))
    assert handled["I-09"]["handled"] is True
    assert handled["I-01"]["handled"] is True
    assert re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", handled["I-01"]["updated_at"]
    )

    recorder.run_calls.clear()
    assert cli.main(["handle", "--run", str(run_dir), "--issue", "I-01", "--undo"]) == 0
    captured = capsys.readouterr()
    assert "I-01" in captured.out
    assert "取消已处理" in captured.out
    assert recorder.run_calls == [run_dir]
    handled = json.loads(handled_path.read_text(encoding="utf-8"))
    assert handled["I-01"]["handled"] is False
    assert handled["I-09"]["handled"] is True

    recorder.run_calls.clear()
    assert cli.main(["handle", "--run", str(run_dir), "--issue", "U-01", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["issue_id"] == "U-01"
    assert payload["handled"] is True
    handled = json.loads(handled_path.read_text(encoding="utf-8"))
    assert handled["U-01"]["handled"] is True


def test_handle_rolls_back_handled_json_when_report_rebuild_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_dir, recorder = _make_completed_run(tmp_path, monkeypatch)
    capsys.readouterr()
    handled_path = run_dir / "handled.json"

    # No pre-existing handled.json: a failed rebuild must remove it again.
    recorder.run_calls.clear()
    recorder.run_error = RuntimeError("report builder unavailable")
    assert cli.main(["handle", "--run", str(run_dir), "--issue", "I-01"]) == 4
    captured = capsys.readouterr()
    assert "报告生成失败" in captured.err
    assert not handled_path.exists()

    # With a pre-existing handled.json: a failed rebuild restores exact bytes.
    original = (
        json.dumps({"I-01": {"handled": True, "updated_at": "2026-01-01T00:00:00Z"}})
        + "\n"
    ).encode("utf-8")
    handled_path.write_bytes(original)
    recorder.run_error = RuntimeError("still unavailable")
    assert cli.main(["handle", "--run", str(run_dir), "--issue", "I-02", "--undo"]) == 4
    capsys.readouterr()
    assert handled_path.read_bytes() == original


def test_handle_argument_and_target_errors_map_to_exit_3(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["handle", "--run", str(tmp_path / "missing"), "--issue", "I-01"]) == 3
    assert "tapjury:" in capsys.readouterr().err

    run_dir, _ = _make_completed_run(tmp_path, monkeypatch)
    capsys.readouterr()

    assert cli.main(["handle", "--run", str(run_dir), "--issue", "  "]) == 3
    assert "issue" in capsys.readouterr().err.lower()

    wrong = tmp_path / "wrong-dir"
    wrong.mkdir()
    assert cli.main(["handle", "--run", str(wrong), "--issue", "I-01"]) == 3
    assert "run.json" in capsys.readouterr().err

    (run_dir / "handled.json").write_text("[1, 2]", encoding="utf-8")
    assert cli.main(["handle", "--run", str(run_dir), "--issue", "I-01"]) == 3
    assert "handled.json" in capsys.readouterr().err

    (run_dir / "handled.json").write_text("{bad", encoding="utf-8")
    assert cli.main(["handle", "--run", str(run_dir), "--issue", "I-01"]) == 3
    assert "handled.json" in capsys.readouterr().err
