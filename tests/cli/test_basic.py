"""CLI basics: --version, --help, usage errors and plan error exit codes.

非实机证据 / NOT real-device evidence: these are CLI unit tests using fake
report builders / fake models only. No Chrome, real product or real model is
involved.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cli_fakes import (
    FakeReportRecorder,
    RunnerHarness,
    notes_plan_dict,
    write_plan,
)
from tapjury import __version__
from tapjury import cli

REPO_ROOT = Path(__file__).resolve().parents[2]
SUBCOMMANDS = ("run", "retest", "models", "report", "handle", "stop", "status", "serve")


def test_version_prints_version_and_returns_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--version"]) == 0
    captured = capsys.readouterr()
    assert captured.out == f"tapjury {__version__}\n"
    assert captured.err == ""

    assert cli.main(["-V"]) == 0
    assert capsys.readouterr().out == f"tapjury {__version__}\n"


def test_help_lists_all_subcommands(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--help"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    for name in SUBCOMMANDS:
        assert name in captured.out
    assert "tapjury" in captured.out


@pytest.mark.parametrize("name", SUBCOMMANDS)
def test_subcommand_help_returns_zero(
    name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main([name, "--help"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert name in captured.out


def test_no_arguments_is_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([]) == 3
    captured = capsys.readouterr()
    assert "usage:" in captured.err


@pytest.mark.parametrize(
    "argv",
    [
        ["unknown-command"],
        ["run"],
        ["run", "--plan", "x.json", "--max-steps", "not-a-number"],
        ["retest", "--run", "r"],
        ["retest", "--run", "r", "--case", "N-01"],
        ["report"],
        ["handle", "--run", "r"],
        ["stop"],
        ["status"],
    ],
)
def test_usage_errors_map_to_exit_code_3(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(argv) == 3
    captured = capsys.readouterr()
    assert "tapjury:" in captured.err


def test_missing_plan_file_is_exit_code_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli.main(["run", "--plan", str(tmp_path / "missing.json")])
    assert code == 3
    assert "tapjury:" in capsys.readouterr().err


def test_invalid_plan_is_exit_code_3_and_creates_no_run_dir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad_plan = tmp_path / "bad.json"
    bad_plan.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
    runs_dir = tmp_path / "runs"
    code = cli.main(
        ["run", "--plan", str(bad_plan), "--runs-dir", str(runs_dir)]
    )
    assert code == 3
    assert "tapjury:" in capsys.readouterr().err
    assert not runs_dir.exists()


def test_existing_run_id_is_exit_code_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    runs_dir = tmp_path / "runs"
    (runs_dir / "r-exists").mkdir(parents=True)
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-exists",
        ]
    )
    assert code == 3
    assert "already exists" in capsys.readouterr().err


def test_max_steps_zero_is_exit_code_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(tmp_path / "runs"),
            "--max-steps",
            "0",
        ]
    )
    assert code == 3
    assert "max-steps" in capsys.readouterr().err


def test_unsupported_platform_is_exit_code_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = notes_plan_dict(["N-01"])
    data["target"]["platform"] = "desktop"
    data["target"]["entry"] = "/Applications/Notes.app"
    plan = write_plan(tmp_path, data)
    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(tmp_path / "runs")]
    )
    assert code == 3
    assert "尚未支持" in capsys.readouterr().err


def test_default_runs_dir_is_dot_tapjury_runs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    RunnerHarness(monkeypatch)
    recorder = FakeReportRecorder()
    monkeypatch.setattr(cli, "_call_build_run_report", recorder.build_run_report)
    monkeypatch.chdir(tmp_path)

    code = cli.main(["run", "--plan", str(plan), "--run-id", "r-default"])
    assert code == 0
    capsys.readouterr()
    run_dir = tmp_path / ".tapjury" / "runs" / "r-default"
    assert (run_dir / "run.json").is_file()
    assert (run_dir / "report.json").is_file()
    assert len(recorder.run_calls) == 1
    assert recorder.run_calls[0].resolve() == run_dir.resolve()
    assert recorder.run_calls[0] == Path(".tapjury") / "runs" / "r-default"


def test_python_module_entrypoint_version_and_help() -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    version = subprocess.run(
        [sys.executable, "-m", "tapjury", "--version"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert version.returncode == 0
    assert version.stdout.strip() == f"tapjury {__version__}"

    help_result = subprocess.run(
        [sys.executable, "-m", "tapjury", "--help"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert help_result.returncode == 0
    for name in SUBCOMMANDS:
        assert name in help_result.stdout
