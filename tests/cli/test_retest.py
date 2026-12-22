"""`tapjury retest` unit tests: derived plan, retest_of, comparison, immutability.

非实机证据 / NOT real-device evidence: fake executor and scripted fake LLM
through the real runner, plus a fake report builder. No Chrome, real product or
real model endpoint is involved.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from cli_fakes import (
    FakeReportRecorder,
    RunnerHarness,
    blocked_judge,
    fail_judge,
    file_manifest,
    notes_plan_dict,
    pass_judge,
    scripted_llm,
    write_plan,
)
from tapjury import cli
from tapjury.shared.models import Plan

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


def _install_fake_reports(
    monkeypatch: pytest.MonkeyPatch, recorder: FakeReportRecorder | None = None
) -> FakeReportRecorder:
    recorder = recorder or FakeReportRecorder()
    monkeypatch.setattr(cli, "_call_build_run_report", recorder.build_run_report)
    monkeypatch.setattr(cli, "_call_build_retest_report", recorder.build_retest_report)
    return recorder


def _setup_original_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    case_ids: list[str] | None = None,
    explore_ids: list[str] | None = None,
    judge=fail_judge,
) -> tuple[Path, RunnerHarness, FakeReportRecorder, Plan]:
    plan_data = notes_plan_dict(
        case_ids or ["N-01", "N-02", "N-03"],
        explore_ids=explore_ids if explore_ids is not None else ["E-01"],
    )
    plan_path = write_plan(tmp_path, plan_data)
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=judge))
    recorder = _install_fake_reports(monkeypatch)
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan_path),
            "--runs-dir",
            str(tmp_path / "runs"),
            "--run-id",
            "r-orig",
        ]
    )
    assert code in (0, 1, 2)
    original_dir = tmp_path / "runs" / "r-orig"
    return original_dir, harness, recorder, Plan.load(plan_path)


def _retest_args(
    original_dir: Path,
    *,
    cases: list[str],
    target_version: str = "C",
    runs_dir: Path,
    run_id: str | None = "r-retest",
    entry: str | None = None,
    json_flag: bool = False,
) -> list[str]:
    args = [
        "retest",
        "--run",
        str(original_dir),
        "--target-version",
        target_version,
        "--runs-dir",
        str(runs_dir),
    ]
    for case_id in cases:
        args.extend(["--case", case_id])
    if run_id is not None:
        args.extend(["--run-id", run_id])
    if entry is not None:
        args.extend(["--entry", entry])
    if json_flag:
        args.append("--json")
    return args


def test_retest_derives_plan_calls_report_and_leaves_original_bytes_untouched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    original_dir, harness, recorder, original_plan = _setup_original_run(
        tmp_path, monkeypatch
    )
    capsys.readouterr()
    original_manifest = file_manifest(original_dir)
    original_report_before = json.loads(
        (original_dir / "report.json").read_text(encoding="utf-8")
    )

    harness.use(llm=scripted_llm(judge=pass_judge))
    recorder.run_calls.clear()
    recorder.retest_calls.clear()
    code = cli.main(_retest_args(original_dir, cases=["N-03"], runs_dir=tmp_path / "runs"))
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    new_dir = tmp_path / "runs" / "r-retest"
    assert str(new_dir / "report.md") in captured.out
    assert str(new_dir / "report.json") in captured.out

    # The original run directory has not a single changed/added/removed byte.
    assert file_manifest(original_dir) == original_manifest

    # The run_plan call received the derived plan and retest_of metadata.
    call = harness.calls[-1]
    assert call["kwargs"]["retest_of"] == {
        "run_id": "r-orig",
        "case_ids": ["N-03"],
        "target_version_from": "B",
    }
    assert call["kwargs"]["max_steps"] == 20
    assert call["plan_text"] is not None
    derived_from_call = Plan.from_json(call["plan_text"])

    derived = Plan.load(new_dir / "plan.json")
    assert derived.to_dict() == derived_from_call.to_dict()
    assert derived.plan_id == f"{original_plan.plan_id}-retest"
    assert derived.target is not None
    assert derived.target.version == "C"
    assert derived.target.entry == original_plan.target.entry
    assert derived.target.name == original_plan.target.name
    assert derived.target.platform == original_plan.target.platform
    assert derived.target.seed_scheme == original_plan.target.seed_scheme
    assert derived.safety.to_dict() == original_plan.safety.to_dict()
    assert [case.case_id for case in derived.cases] == ["N-03"]
    assert derived.cases[0].to_dict() == original_plan.case("N-03").to_dict()
    # Users and seeds are reused unchanged from the original plan.
    assert [user.to_dict() for user in derived.users] == [
        user.to_dict() for user in original_plan.users
    ]
    assert derived.user(original_plan.case("N-03").user_id).seed == original_plan.user(
        original_plan.case("N-03").user_id
    ).seed

    # New run metadata records retest_of and the new target version.
    meta = json.loads((new_dir / "run.json").read_text(encoding="utf-8"))
    assert meta["run_id"] == "r-retest"
    assert meta["retest_of"] == {
        "run_id": "r-orig",
        "case_ids": ["N-03"],
        "target_version_from": "B",
    }
    assert meta["product"]["version"] == "C"
    assert meta["product"]["entry"] == original_plan.target.entry
    assert meta["cases_planned"] == ["N-03"]
    assert meta["cases_run"] == ["N-03"]
    verdicts = json.loads((new_dir / "verdicts.json").read_text(encoding="utf-8"))
    assert [item["case_id"] for item in verdicts["verdicts"]] == ["N-03"]
    assert verdicts["verdicts"][0]["result"] == "PASS"

    # Report builder got (new_run_dir, original_run_dir); original report intact.
    assert recorder.retest_calls == [(new_dir, original_dir)]
    assert recorder.run_calls == []
    assert json.loads((original_dir / "report.json").read_text(encoding="utf-8")) == (
        original_report_before
    )
    report = json.loads((new_dir / "report.json").read_text(encoding="utf-8"))
    assert report["comparison"][0]["case_id"] == "N-03"
    assert report["comparison"][0]["original_run_id"] == "r-orig"
    assert report["comparison"][0]["original_result"] == "FAIL"
    assert report["comparison"][0]["current_result"] == "PASS"
    assert report["comparison"][0]["status"] == "verified_resolved"

    # No stray temporary derived-plan files remain in runs-dir.
    assert sorted(p.name for p in (tmp_path / "runs").iterdir()) == ["r-orig", "r-retest"]


def test_retest_rejects_runs_dir_equal_to_or_inside_original_run_m02(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    original_dir, harness, recorder, _ = _setup_original_run(tmp_path, monkeypatch)
    capsys.readouterr()
    original_manifest = file_manifest(original_dir)
    original_tree = sorted(
        str(path.relative_to(original_dir)) for path in original_dir.rglob("*")
    )
    calls_before = len(harness.calls)
    retest_calls_before = list(recorder.retest_calls)
    nested_runs_dir = original_dir / "nested" / "runs"
    textual_self = original_dir / ".." / original_dir.name

    for runs_dir in (original_dir, nested_runs_dir, textual_self):
        code = cli.main(
            _retest_args(
                original_dir,
                cases=["N-03"],
                runs_dir=runs_dir,
                run_id="r-should-not-exist",
            )
        )
        captured = capsys.readouterr()
        assert code == 3
        assert "--runs-dir" in captured.err and "原运行目录" in captured.err
        assert not (original_dir / "r-should-not-exist").exists()
        assert not nested_runs_dir.exists()

    # Rejected before run_plan / report builder and without touching the original run.
    assert len(harness.calls) == calls_before
    assert recorder.retest_calls == retest_calls_before
    assert file_manifest(original_dir) == original_manifest
    assert sorted(
        str(path.relative_to(original_dir)) for path in original_dir.rglob("*")
    ) == original_tree


def test_retest_json_summary_fields_and_entry_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    original_dir, harness, recorder, _ = _setup_original_run(
        tmp_path, monkeypatch, case_ids=["N-01", "N-02", "N-03"]
    )
    capsys.readouterr()
    original_manifest = file_manifest(original_dir)
    harness.use(llm=scripted_llm(judge=pass_judge))
    recorder.retest_calls.clear()

    entry = "http://localhost:9999/"
    code = cli.main(
        _retest_args(
            original_dir,
            cases=["N-03"],
            runs_dir=tmp_path / "runs",
            entry=entry,
            json_flag=True,
        )
    )
    captured = capsys.readouterr()
    assert code == 0
    summary = json.loads(captured.out)
    assert set(summary) == SUMMARY_KEYS
    new_dir = tmp_path / "runs" / "r-retest"
    assert summary["run_id"] == "r-retest"
    assert summary["run_dir"] == str(new_dir)
    assert summary["report_json"] == str(new_dir / "report.json")
    assert summary["report_md"] == str(new_dir / "report.md")
    assert summary["exit_code"] == 0
    assert summary["live_url"] is None
    assert summary["report_url"] is None
    assert summary["counts"] == {
        "must_total": 1,
        "attempted": 1,
        "conclusive": 1,
        "pass": 1,
        "fail": 0,
        "blocked": 0,
        "not_run": 0,
    }

    derived = Plan.load(new_dir / "plan.json")
    assert derived.target is not None and derived.target.entry == entry
    meta = json.loads((new_dir / "run.json").read_text(encoding="utf-8"))
    assert meta["product"]["entry"] == entry
    assert meta["product"]["version"] == "C"
    assert file_manifest(original_dir) == original_manifest


@pytest.mark.parametrize(
    ("new_judge", "expected_code", "expected_result"),
    [
        (pass_judge, 0, "PASS"),
        (fail_judge, 1, "FAIL"),
        (blocked_judge, 2, "BLOCKED"),
    ],
)
def test_retest_exit_code_follows_new_run_verdict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    new_judge,
    expected_code: int,
    expected_result: str,
) -> None:
    original_dir, harness, _, _ = _setup_original_run(tmp_path, monkeypatch, judge=fail_judge)
    capsys.readouterr()
    original_manifest = file_manifest(original_dir)
    harness.use(llm=scripted_llm(judge=new_judge))

    code = cli.main(
        _retest_args(
            original_dir,
            cases=["N-03"],
            runs_dir=tmp_path / "runs",
            json_flag=True,
        )
    )
    captured = capsys.readouterr()
    assert code == expected_code
    summary = json.loads(captured.out)
    assert summary["exit_code"] == expected_code
    new_dir = tmp_path / "runs" / "r-retest"
    verdicts = json.loads((new_dir / "verdicts.json").read_text(encoding="utf-8"))
    assert verdicts["verdicts"][0]["result"] == expected_result
    assert file_manifest(original_dir) == original_manifest


def test_retest_multiple_cases_keep_plan_order_and_dedupe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    original_dir, harness, _, _ = _setup_original_run(tmp_path, monkeypatch)
    capsys.readouterr()
    original_manifest = file_manifest(original_dir)
    harness.use(llm=scripted_llm(judge=pass_judge))

    code = cli.main(
        _retest_args(
            original_dir,
            cases=["N-03", "N-01", "N-03"],
            runs_dir=tmp_path / "runs",
            json_flag=True,
        )
    )
    captured = capsys.readouterr()
    assert code == 0
    summary = json.loads(captured.out)
    assert summary["counts"]["must_total"] == 2
    assert summary["counts"]["pass"] == 2
    new_dir = tmp_path / "runs" / "r-retest"
    derived = Plan.load(new_dir / "plan.json")
    assert [case.case_id for case in derived.cases] == ["N-01", "N-03"]
    meta = json.loads((new_dir / "run.json").read_text(encoding="utf-8"))
    assert meta["retest_of"] == {
        "run_id": "r-orig",
        "case_ids": ["N-01", "N-03"],
        "target_version_from": "B",
    }
    verdicts = json.loads((new_dir / "verdicts.json").read_text(encoding="utf-8"))
    assert [item["case_id"] for item in verdicts["verdicts"]] == ["N-01", "N-03"]
    assert file_manifest(original_dir) == original_manifest


def test_retest_generates_default_run_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    original_dir, harness, _, _ = _setup_original_run(tmp_path, monkeypatch)
    capsys.readouterr()
    original_manifest = file_manifest(original_dir)
    harness.use(llm=scripted_llm(judge=pass_judge))

    code = cli.main(
        _retest_args(
            original_dir,
            cases=["N-03"],
            runs_dir=tmp_path / "runs",
            run_id=None,
        )
    )
    captured = capsys.readouterr()
    assert code == 0
    new_dirs = [
        p for p in (tmp_path / "runs").iterdir() if p.name not in ("r-orig",)
    ]
    assert len(new_dirs) == 1
    run_id = new_dirs[0].name
    assert run_id.startswith("r-")
    meta = json.loads((new_dirs[0] / "run.json").read_text(encoding="utf-8"))
    assert meta["run_id"] == run_id
    assert meta["retest_of"]["run_id"] == "r-orig"
    assert file_manifest(original_dir) == original_manifest


def test_retest_case_validation_errors_map_to_exit_3(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    original_dir, harness, recorder, _ = _setup_original_run(
        tmp_path, monkeypatch, explore_ids=["E-01"]
    )
    capsys.readouterr()
    original_manifest = file_manifest(original_dir)
    harness.use(llm=scripted_llm(judge=pass_judge))
    runs_dir = tmp_path / "runs"

    for cases, needle in [
        (["N-99"], "不在原计划"),
        (["E-01"], "must"),
        (["   "], "不能为空"),
    ]:
        code = cli.main(
            _retest_args(original_dir, cases=cases, runs_dir=runs_dir, run_id="r-bad")
        )
        captured = capsys.readouterr()
        assert code == 3
        assert needle in captured.err
        assert not (runs_dir / "r-bad").exists()

    # Invalid target version / non-local entry fail derived plan validation.
    assert (
        cli.main(
            _retest_args(
                original_dir,
                cases=["N-03"],
                target_version="",
                runs_dir=runs_dir,
                run_id="r-bad",
            )
        )
        == 3
    )
    assert "tapjury:" in capsys.readouterr().err
    assert (
        cli.main(
            _retest_args(
                original_dir,
                cases=["N-03"],
                runs_dir=runs_dir,
                run_id="r-bad",
                entry="https://example.com/",
            )
        )
        == 3
    )
    assert "tapjury:" in capsys.readouterr().err
    assert not (runs_dir / "r-bad").exists()

    # Existing new run dir is exit code 3.
    (runs_dir / "r-exists").mkdir()
    assert (
        cli.main(
            _retest_args(
                original_dir,
                cases=["N-03"],
                runs_dir=runs_dir,
                run_id="r-exists",
            )
        )
        == 3
    )
    assert "already exists" in capsys.readouterr().err

    # --max-steps 0 is a usage error.
    args = _retest_args(
        original_dir, cases=["N-03"], runs_dir=runs_dir, run_id="r-bad"
    )
    args.extend(["--max-steps", "0"])
    assert cli.main(args) == 3
    assert "max-steps" in capsys.readouterr().err

    assert file_manifest(original_dir) == original_manifest
    assert recorder.retest_calls == []


def test_retest_requires_complete_original_run_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    original_dir, harness, recorder, _ = _setup_original_run(tmp_path, monkeypatch)
    capsys.readouterr()
    harness.use(llm=scripted_llm(judge=pass_judge))
    runs_dir = tmp_path / "runs"

    assert (
        cli.main(
            _retest_args(tmp_path / "missing-run", cases=["N-03"], runs_dir=runs_dir)
        )
        == 3
    )
    assert "不存在" in capsys.readouterr().err

    for filename in ("plan.json", "run.json", "report.json", "verdicts.json"):
        copy_dir = tmp_path / f"copy-missing-{filename}"
        shutil.copytree(original_dir, copy_dir)
        (copy_dir / filename).unlink()
        code = cli.main(
            _retest_args(copy_dir, cases=["N-03"], runs_dir=runs_dir, run_id="r-bad")
        )
        captured = capsys.readouterr()
        assert code == 3
        assert filename in captured.err
        assert not (runs_dir / "r-bad").exists()

    corrupt = tmp_path / "corrupt-orig"
    shutil.copytree(original_dir, corrupt)
    (corrupt / "report.json").write_text("{bad json", encoding="utf-8")
    assert (
        cli.main(
            _retest_args(corrupt, cases=["N-03"], runs_dir=runs_dir, run_id="r-bad")
        )
        == 3
    )
    assert "report.json" in capsys.readouterr().err

    bad_meta = tmp_path / "bad-meta-orig"
    shutil.copytree(original_dir, bad_meta)
    meta = json.loads((bad_meta / "run.json").read_text(encoding="utf-8"))
    meta.pop("run_id", None)
    (bad_meta / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    assert (
        cli.main(
            _retest_args(bad_meta, cases=["N-03"], runs_dir=runs_dir, run_id="r-bad")
        )
        == 3
    )
    assert "run_id" in capsys.readouterr().err

    bad_plan = tmp_path / "bad-plan-orig"
    shutil.copytree(original_dir, bad_plan)
    plan_doc = json.loads((bad_plan / "plan.json").read_text(encoding="utf-8"))
    plan_doc["target"]["environment"] = "production"
    (bad_plan / "plan.json").write_text(
        json.dumps(plan_doc, ensure_ascii=False), encoding="utf-8"
    )
    assert (
        cli.main(
            _retest_args(bad_plan, cases=["N-03"], runs_dir=runs_dir, run_id="r-bad")
        )
        == 3
    )
    assert "plan.json" in capsys.readouterr().err
    assert recorder.retest_calls == []


def test_retest_report_failure_exits_4_and_keeps_original_untouched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    original_dir, harness, recorder, _ = _setup_original_run(tmp_path, monkeypatch)
    capsys.readouterr()
    original_manifest = file_manifest(original_dir)
    harness.use(llm=scripted_llm(judge=pass_judge))
    recorder.retest_error = RuntimeError("retest report blew up")

    code = cli.main(
        _retest_args(
            original_dir,
            cases=["N-03"],
            runs_dir=tmp_path / "runs",
            json_flag=True,
        )
    )
    captured = capsys.readouterr()
    assert code == 4
    assert "报告生成失败" in captured.err
    assert "retest report blew up" in captured.err
    summary = json.loads(captured.out)
    assert summary["exit_code"] == 4
    assert file_manifest(original_dir) == original_manifest
    assert recorder.retest_calls == [(tmp_path / "runs" / "r-retest", original_dir)]

    recorder.retest_error = None

    def missing_report(new_run_dir: Path, original_run_dir: Path) -> dict:
        raise ModuleNotFoundError("No module named 'tapjury.report'")

    monkeypatch.setattr(cli, "_call_build_retest_report", missing_report)
    code = cli.main(
        _retest_args(
            original_dir,
            cases=["N-03"],
            runs_dir=tmp_path / "runs",
            run_id="r-retest-2",
        )
    )
    captured = capsys.readouterr()
    assert code == 4
    assert "tapjury.report.build" in captured.err
    assert file_manifest(original_dir) == original_manifest
