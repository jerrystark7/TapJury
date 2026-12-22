"""`tapjury run/retest --live` tests against a local stub HTTP service.

非实机证据 / NOT real-device evidence: these tests use an in-process stub of
the local TapJury server (no Chrome, no real product, no model endpoint). One
separate integration test exercises the real `tapjury serve` process with no
model configured (cases end BLOCKED); it is still not a real-model run.
"""
from __future__ import annotations

import http.server
import json
import os
import signal
import socket
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from cli_fakes import notes_plan_dict, write_plan
from tapjury import cli
from tapjury.shared.live import LiveJournal

FULL_PASS_COUNTS = {
    "must_total": 2,
    "attempted": 2,
    "conclusive": 2,
    "pass": 2,
    "fail": 0,
    "blocked": 0,
    "not_run": 0,
}


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


class _StubState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.health_ok = True
        self.health_calls = 0
        # Value sent as /api/health "runs_dir"; None omits the field entirely.
        self.runs_dir: Any = ""
        self.plan_requests: list[dict[str, Any]] = []
        self.retest_requests: list[tuple[str, dict[str, Any]]] = []
        self.stop_requests: list[tuple[str, dict[str, Any]]] = []
        self.detail_requests: list[str] = []
        self.report_requests: list[str] = []
        self.run_id = "r-live-stub"
        self.original_run_id = "r-orig-stub"
        self.retest_run_id = "r-retest-stub"
        self.create_status = 202
        self.create_body: dict[str, Any] | None = None
        self.retest_status = 202
        self.retest_body: dict[str, Any] | None = None
        self.detail_sequence: list[dict[str, Any]] = [
            {"status": "queued", "pending": True, "report_available": False},
            {"status": "running", "pending": False, "report_available": False},
            {"status": "completed", "pending": False, "report_available": True},
        ]
        self.report: dict[str, Any] | None = {
            "schema_version": 1,
            "run_id": self.run_id,
            "counts": dict(FULL_PASS_COUNTS),
        }


class _StubHandler(http.server.BaseHTTPRequestHandler):
    state: _StubState

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _send(self, status: int, payload: dict[str, Any] | None = None) -> None:
        body = _json_bytes(payload or {})
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        state = self.state
        path = self.path.split("?", 1)[0]
        if path == "/api/health":
            with state.lock:
                state.health_calls += 1
                ok = state.health_ok
            if ok:
                payload: dict[str, Any] = {
                    "ok": True,
                    "version": "0.1.0",
                    "allow_remote": False,
                }
                if state.runs_dir is not None:
                    payload["runs_dir"] = state.runs_dir
                return self._send(200, payload)
            return self._send(503, {"error": "starting", "code": "unavailable"})
        if path.startswith("/api/runs/") and path.endswith("/report"):
            run_id = path[len("/api/runs/") : -len("/report")].strip("/")
            with state.lock:
                state.report_requests.append(run_id)
                report = state.report
            if report is None:
                return self._send(404, {"error": "report not ready", "code": "report_not_ready"})
            return self._send(200, report)
        if path.startswith("/api/runs/"):
            run_id = path[len("/api/runs/") :]
            with state.lock:
                state.detail_requests.append(run_id)
                index = min(len(state.detail_requests) - 1, len(state.detail_sequence) - 1)
                detail = dict(state.detail_sequence[index])
            detail.setdefault("run_id", run_id)
            detail.setdefault("pending", False)
            detail.setdefault("live", {"available": False, "last_seq": 0})
            detail.setdefault("retest_of", None)
            detail.setdefault("product", None)
            detail.setdefault("source", "run")
            return self._send(200, detail)
        return self._send(404, {"error": "not found", "code": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        state = self.state
        path = self.path.split("?", 1)[0]
        body = self._read_json()
        if path == "/api/runs":
            with state.lock:
                state.plan_requests.append(body)
                status = state.create_status
                custom = state.create_body
                run_id = state.run_id
            payload = custom or {
                "run_id": run_id,
                "status": "queued",
                "live_url": f"/live/{run_id}",
                "report_url": f"/report/{run_id}",
            }
            return self._send(status, payload)
        if path.startswith("/api/runs/") and path.endswith("/retest"):
            run_id = path[len("/api/runs/") : -len("/retest")].strip("/")
            with state.lock:
                state.retest_requests.append((run_id, body))
                status = state.retest_status
                custom = state.retest_body
                new_id = state.retest_run_id
            payload = custom or {
                "run_id": new_id,
                "original_run_id": run_id,
                "status": "queued",
                "live_url": f"/live/{new_id}",
                "report_url": f"/report/{new_id}",
            }
            return self._send(status, payload)
        if path.startswith("/api/runs/") and path.endswith("/stop"):
            run_id = path[len("/api/runs/") : -len("/stop")].strip("/")
            with state.lock:
                state.stop_requests.append((run_id, body))
            return self._send(200, {"ok": True, "case_id": body.get("case_id")})
        return self._send(404, {"error": "not found", "code": "not_found"})


def _start_inprocess_stub(
    state: _StubState,
) -> tuple[http.server.ThreadingHTTPServer, threading.Thread, int]:
    handler = type("BoundStubHandler", (_StubHandler,), {"state": state})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    return server, thread, server.server_address[1]


def _stop_inprocess_stub(
    server: http.server.ThreadingHTTPServer, thread: threading.Thread
) -> None:
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


@pytest.fixture()
def stub(monkeypatch: pytest.MonkeyPatch):
    state = _StubState()
    handler = type("BoundStubHandler", (_StubHandler,), {"state": state})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("TAPJURY_SERVER_URL", base)
    monkeypatch.delenv("TAPJURY_SERVER_PORT", raising=False)
    monkeypatch.setattr(cli, "LIVE_POLL_INTERVAL", 0.01)
    monkeypatch.setattr(cli, "REPORT_POLL_INTERVAL", 0.01)
    monkeypatch.setattr(cli, "REPORT_WAIT_TIMEOUT", 0.3)
    monkeypatch.setattr(cli, "SERVER_START_TIMEOUT", 0.5)

    def forbidden_spawn(cmd):  # pragma: no cover - asserted by never being called
        raise AssertionError(f"existing healthy stub server must be reused: {cmd}")

    monkeypatch.setattr(cli, "_spawn_live_server", forbidden_spawn)
    try:
        yield state, base
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _write_live_events(runs_dir: Path, run_id: str, events: list[tuple[str, str | None, dict]]) -> None:
    run_dir = runs_dir / run_id
    journal = LiveJournal(run_dir, run_id)
    try:
        for event_type, case_id, data in events:
            journal.emit(event_type, case_id=case_id, data=data)
    finally:
        journal.close()


def _line_value(output: str, key: str) -> str:
    for line in output.splitlines():
        if line.startswith(f"{key}: "):
            return line[len(key) + 2 :]
    raise AssertionError(f"missing {key!r} line in output:\n{output}")


def test_run_live_posts_plan_prints_urls_immediately_progress_and_exit_0(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, base = stub
    plan = write_plan(tmp_path, notes_plan_dict(["N-01", "N-02"]))
    plan_doc = json.loads(plan.read_text(encoding="utf-8"))
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())
    _write_live_events(
        runs_dir,
        state.run_id,
        [
            (
                "case_started",
                "N-01",
                {"case_id": "N-01", "user_id": "U1", "user_name": "新手", "title": "任务 N-01"},
            ),
            (
                "observation",
                "N-01",
                {"step": 0, "text": "SECRET_OBSERVATION_TEXT", "app_state": "open"},
            ),
            (
                "status",
                "N-01",
                {"state": "thinking", "label": "正在判断下一步", "thought": "SECRET_THOUGHT"},
            ),
            (
                "verdict",
                "N-02",
                {
                    "case_id": "N-02",
                    "result": "PASS",
                    "reason": "证据齐全",
                    "issue": None,
                    "missing": [],
                },
            ),
            ("run_finished", None, {"status": "completed"}),
        ],
    )

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--live",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert state.plan_requests == [{"plan": plan_doc, "max_steps": 20}]
    assert state.run_id in state.detail_requests
    assert state.report_requests == [state.run_id]
    assert len(state.detail_requests) >= 3

    live_url = _line_value(captured.out, "live_url")
    assert live_url == f"{base}/live/{state.run_id}"
    assert _line_value(captured.out, "report_url") == f"{base}/report/{state.run_id}"
    # Immediate lines are printed before any progress or final report lines.
    first_live = captured.out.index(f"live_url: {live_url}")
    first_progress = captured.out.index("[N-01]")
    assert first_live < first_progress
    assert first_progress < captured.out.rindex("report_md:")
    assert "新手" in captured.out
    assert "正在判断下一步" in captured.out
    assert "结论：PASS" in captured.out and "证据齐全" in captured.out
    assert "SECRET_OBSERVATION_TEXT" not in captured.out
    assert "SECRET_THOUGHT" not in captured.out
    # Final report paths point at <runs_dir>/<run_id>/report.{json,md}.
    assert _line_value(captured.out, "report_md") == str(
        runs_dir / state.run_id / "report.md"
    )
    assert _line_value(captured.out, "report_json") == str(
        runs_dir / state.run_id / "report.json"
    )
    assert "must_total=2" in captured.out and "pass=2" in captured.out


def test_run_live_json_summary_has_urls_and_pure_stdout(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, base = stub
    state.detail_sequence = [
        {"status": "completed", "pending": False, "report_available": True}
    ]
    state.report = {
        "schema_version": 1,
        "run_id": state.run_id,
        "counts": {
            "must_total": 1,
            "attempted": 1,
            "conclusive": 1,
            "pass": 1,
            "fail": 0,
            "blocked": 0,
            "not_run": 0,
        },
    }
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())
    _write_live_events(
        runs_dir,
        state.run_id,
        [
            (
                "case_started",
                "N-01",
                {"case_id": "N-01", "user_name": "新手", "title": "任务 N-01"},
            ),
            (
                "verdict",
                "N-01",
                {"case_id": "N-01", "result": "PASS", "reason": "通过", "issue": None},
            ),
        ],
    )

    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--live", "--json"]
    )
    captured = capsys.readouterr()
    assert code == 0
    summary = json.loads(captured.out)
    assert set(summary) == {
        "run_id",
        "run_dir",
        "report_json",
        "report_md",
        "counts",
        "exit_code",
        "live_url",
        "report_url",
    }
    assert summary["run_id"] == state.run_id
    assert summary["live_url"] == f"{base}/live/{state.run_id}"
    assert summary["report_url"] == f"{base}/report/{state.run_id}"
    assert summary["exit_code"] == 0
    assert summary["counts"]["pass"] == 1
    # Immediate live details still reach stderr in --json mode without breaking stdout JSON.
    assert f"live_url: {base}/live/{state.run_id}" in captured.err
    assert "[N-01]" in captured.err


@pytest.mark.parametrize(
    ("counts", "expected_code"),
    [
        (
            {
                "must_total": 2,
                "attempted": 2,
                "conclusive": 2,
                "pass": 1,
                "fail": 1,
                "blocked": 0,
                "not_run": 0,
            },
            1,
        ),
        (
            {
                "must_total": 2,
                "attempted": 2,
                "conclusive": 1,
                "pass": 1,
                "fail": 0,
                "blocked": 1,
                "not_run": 0,
            },
            2,
        ),
        (
            {
                "must_total": 2,
                "attempted": 1,
                "conclusive": 0,
                "pass": 0,
                "fail": 0,
                "blocked": 0,
                "not_run": 2,
            },
            2,
        ),
        (
            {
                "must_total": 1,
                "attempted": 0,
                "conclusive": 0,
                "pass": 0,
                "fail": 0,
                "blocked": 0,
                "not_run": 0,
            },
            4,
        ),
    ],
)
def test_run_live_exit_code_from_report_counts(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
    counts: dict[str, int],
    expected_code: int,
) -> None:
    state, _base = stub
    state.detail_sequence = [
        {"status": "completed", "pending": False, "report_available": True}
    ]
    state.report = {"schema_version": 1, "run_id": state.run_id, "counts": counts}
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == expected_code
    summary = json.loads(captured.out)
    assert summary["exit_code"] == expected_code


def test_run_live_error_status_and_missing_report_exit_4(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base = stub
    state.detail_sequence = [
        {"status": "error", "pending": False, "report_available": False}
    ]
    state.report = None
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())
    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--live", "--json"]
    )
    captured = capsys.readouterr()
    assert code == 4
    summary = json.loads(captured.out)
    assert summary["exit_code"] == 4
    assert "未能获取 report" in captured.err

    # Completed run whose report never becomes available is also exit 4.
    state.detail_sequence = [
        {"status": "completed", "pending": False, "report_available": False}
    ]
    state.detail_requests.clear()
    state.report_requests.clear()
    state.runs_dir = str((runs_dir / "b").resolve())
    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(runs_dir / "b"), "--live"]
    )
    capsys.readouterr()
    assert code == 4


def test_run_live_service_and_local_plan_errors_exit_3(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base = stub
    state.create_status = 400
    state.create_body = {"error": "invalid plan: bad", "code": "invalid_plan"}
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())
    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--live"]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert "invalid_plan" in captured.err and "invalid plan: bad" in captured.err
    assert len(state.plan_requests) == 1

    # Invalid / missing plan is rejected locally before contacting the service.
    state.plan_requests.clear()
    bad_plan = tmp_path / "bad.json"
    bad_plan.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
    assert (
        cli.main(["run", "--plan", str(bad_plan), "--runs-dir", str(runs_dir), "--live"])
        == 3
    )
    capsys.readouterr()
    assert (
        cli.main(
            ["run", "--plan", str(tmp_path / "missing.json"), "--live"]
        )
        == 3
    )
    capsys.readouterr()
    assert state.plan_requests == []

    # Non-loopback unresolved server URL cannot be auto-started -> exit 3.
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(cli, "_live_health", lambda *a, **k: False)
        monkeypatch.setenv("TAPJURY_SERVER_URL", "http://192.0.2.10:8790")
        monkeypatch.setattr(
            cli,
            "_spawn_live_server",
            lambda cmd: pytest.fail("non-loopback URL must not spawn a server"),
        )
        assert cli.main(["run", "--plan", str(plan), "--live"]) == 3
        assert "不是可自动启动" in capsys.readouterr().err
    finally:
        monkeypatch.undo()


def test_run_live_rejects_run_id_option(tmp_path: Path, stub, capsys) -> None:
    state, _base = stub
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--run-id",
            "r-fixed",
            "--live",
        ]
    )
    assert code == 3
    assert "--run-id" in capsys.readouterr().err
    assert state.plan_requests == []


def test_retest_live_uses_run_dir_basename_and_posts_retest_body(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, base = stub
    state.detail_sequence = [
        {"status": "completed", "pending": False, "report_available": True}
    ]
    state.report = {
        "schema_version": 1,
        "run_id": state.retest_run_id,
        "counts": {
            "must_total": 1,
            "attempted": 1,
            "conclusive": 1,
            "pass": 1,
            "fail": 0,
            "blocked": 0,
            "not_run": 0,
        },
    }
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())
    original_dir = runs_dir / "r-orig-basename"
    original_dir.mkdir(parents=True)
    # Deliberately no plan.json/run.json: --live takes the original run_id from
    # the --run directory basename and leaves validation to the service.
    (original_dir / "run.json").write_text(
        json.dumps({"run_id": "r-different-json-id"}), encoding="utf-8"
    )
    _write_live_events(
        runs_dir,
        state.retest_run_id,
        [
            (
                "case_started",
                "N-03",
                {"case_id": "N-03", "user_name": "回访者", "title": "任务 N-03"},
            ),
            (
                "verdict",
                "N-03",
                {"case_id": "N-03", "result": "PASS", "reason": "已修复", "issue": None},
            ),
        ],
    )

    code = cli.main(
        [
            "retest",
            "--run",
            str(original_dir),
            "--case",
            "N-03",
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--live",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert state.retest_requests == [
        (
            "r-orig-basename",
            {
                "case_id": "N-03",
                "target_version": "C",
                "entry": None,
                "max_steps": 20,
            },
        )
    ]
    assert _line_value(captured.out, "run_id") == state.retest_run_id
    first_live = captured.out.index(
        f"live_url: {base}/live/{state.retest_run_id}"
    )
    assert first_live < captured.out.index("[N-03]")
    assert "结论：PASS" in captured.out
    assert "must_total=1" in captured.out and "pass=1" in captured.out

    # Entry override is forwarded verbatim.
    state.retest_requests.clear()
    state.detail_requests.clear()
    code = cli.main(
        [
            "retest",
            "--run",
            str(original_dir),
            "--case",
            "N-03",
            "--target-version",
            "D",
            "--entry",
            "http://127.0.0.1:9999/",
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert state.retest_requests == [
        (
            "r-orig-basename",
            {
                "case_id": "N-03",
                "target_version": "D",
                "entry": "http://127.0.0.1:9999/",
                "max_steps": 20,
            },
        )
    ]
    summary = json.loads(captured.out)
    assert summary["report_url"] == f"{base}/report/{state.retest_run_id}"


def test_retest_live_validation_errors_and_m02_exit_3(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base = stub
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())
    original_dir = runs_dir / "r-orig"
    original_dir.mkdir(parents=True)

    base_args = [
        "retest",
        "--run",
        str(original_dir),
        "--case",
        "N-03",
        "--target-version",
        "C",
        "--live",
    ]
    # m-02 applies before any service call.
    code = cli.main(base_args + ["--runs-dir", str(original_dir)])
    captured = capsys.readouterr()
    assert code == 3
    assert "--runs-dir" in captured.err and "原运行目录" in captured.err
    assert state.retest_requests == []

    # Multiple distinct --case is rejected for the single-case live API.
    code = cli.main(
        [
            "retest",
            "--run",
            str(original_dir),
            "--case",
            "N-03",
            "--case",
            "N-01",
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--live",
        ]
    )
    assert code == 3
    assert "仅支持一个 --case" in capsys.readouterr().err
    assert state.retest_requests == []

    # With a local plan, invalid case/entry are rejected as plan errors.
    plan_doc = notes_plan_dict(["N-01", "N-03"], explore_ids=[])
    (original_dir / "plan.json").write_text(
        json.dumps(plan_doc, ensure_ascii=False), encoding="utf-8"
    )
    for extra, needle in [
        (["--case", "N-99"], "不在原计划"),
        (["--entry", "https://example.com/"], "回环"),
        (["--entry", ""], "不能为空"),
    ]:
        args = [
            "retest",
            "--run",
            str(original_dir),
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--live",
        ]
        if extra[0] == "--case":
            args += ["--case", extra[1]]
        else:
            args += ["--case", "N-03", *extra]
        assert cli.main(args) == 3
        assert needle in capsys.readouterr().err
    assert state.retest_requests == []

    # Missing original directory is exit 3 without touching the service.
    assert (
        cli.main(
            [
                "retest",
                "--run",
                str(runs_dir / "missing"),
                "--case",
                "N-03",
                "--target-version",
                "C",
                "--runs-dir",
                str(runs_dir),
                "--live",
            ]
        )
        == 3
    )
    capsys.readouterr()
    assert state.retest_requests == []


class _FakeProc:
    def __init__(self) -> None:
        self.returncode: int | None = None
        self.terminated = False
        self.killed = False
        self.wait_calls: list[float | None] = []

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = -15

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls.append(timeout)
        return self.returncode if self.returncode is not None else 0

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9


def test_spawn_live_server_detaches_from_cli_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[list[str], dict[str, Any]]] = []

    class FakePopen:
        def __init__(self, cmd: list[str], **kwargs: Any) -> None:
            calls.append((list(cmd), kwargs))

    monkeypatch.setattr(cli.subprocess, "Popen", FakePopen)
    proc = cli._spawn_live_server(["tapjury", "serve"])
    assert isinstance(proc, FakePopen)
    assert len(calls) == 1
    cmd, kwargs = calls[0]
    assert cmd == ["tapjury", "serve"]
    assert kwargs["cwd"] == str(cli.REPO_ROOT)
    assert kwargs["stdin"] is cli.subprocess.DEVNULL
    assert kwargs["stdout"] is cli.subprocess.DEVNULL
    assert kwargs["stderr"] is cli.subprocess.DEVNULL
    assert kwargs["start_new_session"] is True
    assert kwargs["close_fds"] is True
    assert kwargs["env"]["PYTHONUNBUFFERED"]


def test_live_autostart_stops_server_when_interrupted_during_startup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proc = _FakeProc()
    monkeypatch.setattr(cli, "_spawn_live_server", lambda cmd: proc)
    health_calls = {"count": 0}

    def health(*args, **kwargs):
        health_calls["count"] += 1
        if health_calls["count"] == 1:
            return None  # initial health check: no existing service
        raise KeyboardInterrupt()

    monkeypatch.setattr(cli, "_live_health", health)
    with pytest.raises(KeyboardInterrupt):
        cli._ensure_live_server(
            "http://127.0.0.1:8790", tmp_path.resolve(), allow_remote=False
        )
    assert health_calls["count"] == 2
    assert proc.terminated is True
    assert proc.returncode == -15


@pytest.mark.parametrize("as_json", [False, True])
def test_run_live_autostarts_server_on_env_port_and_keeps_it_running(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    as_json: bool,
) -> None:
    state = _StubState()
    state.health_ok = False
    state.detail_sequence = [
        {"status": "completed", "pending": False, "report_available": True}
    ]
    state.report = {"schema_version": 1, "run_id": state.run_id, "counts": FULL_PASS_COUNTS}
    server, thread, port = _start_inprocess_stub(state)
    spawned: list[dict[str, Any]] = []
    procs: list[_FakeProc] = []
    monkeypatch.delenv("TAPJURY_SERVER_URL", raising=False)
    monkeypatch.setenv("TAPJURY_SERVER_PORT", str(port))
    monkeypatch.setattr(cli, "LIVE_POLL_INTERVAL", 0.01)
    monkeypatch.setattr(cli, "SERVER_START_TIMEOUT", 2.0)
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))

    def fake_spawn(cmd):
        spawned.append({"cmd": list(cmd)})
        proc = _FakeProc()
        procs.append(proc)
        state.health_ok = True
        return proc

    monkeypatch.setattr(cli, "_spawn_live_server", fake_spawn)
    try:
        argv = ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--live"]
        if as_json:
            argv.append("--json")
        code = cli.main(argv)
        captured = capsys.readouterr()
        assert code == 0, captured.err
        assert len(spawned) == 1
        cmd = spawned[0]["cmd"]
        assert cmd[:4] == [cmd[0], "-m", "tapjury", "serve"]
        assert "--host" in cmd and cmd[cmd.index("--host") + 1] == "127.0.0.1"
        assert "--port" in cmd and cmd[cmd.index("--port") + 1] == str(port)
        assert "--runs-dir" in cmd
        assert cmd[cmd.index("--runs-dir") + 1] == str(runs_dir.resolve())
        assert "--allow-remote" not in cmd
        assert state.health_calls >= 2  # failed check, then ready poll
        # F-05: the self-started server is left running after the CLI exits.
        assert len(procs) == 1
        assert procs[0].returncode is None
        assert procs[0].terminated is False
        assert procs[0].killed is False
        assert procs[0].wait_calls == []
        epilogue_url = f"服务地址: http://127.0.0.1:{port}/"
        notice = "本地服务保持运行以便查看实况/报告；如需停止请结束该 tapjury serve 进程"
        if as_json:
            # --json: stdout stays pure final JSON; epilogue goes to stderr.
            summary = json.loads(captured.out)
            assert summary["live_url"] == f"http://127.0.0.1:{port}/live/{state.run_id}"
            assert epilogue_url in captured.err
            assert notice in captured.err
            assert "服务地址:" not in captured.out
        else:
            assert _line_value(captured.out, "run_id") == state.run_id
            assert captured.err == ""
            assert epilogue_url in captured.out
            assert notice in captured.out
            assert captured.out.index("counts:") < captured.out.index(epilogue_url)
    finally:
        _stop_inprocess_stub(server, thread)


def test_run_live_autostart_stops_server_when_request_rejected_before_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state = _StubState()
    state.health_ok = False
    state.create_status = 400
    state.create_body = {"error": "invalid plan: bad", "code": "invalid_plan"}
    server, thread, port = _start_inprocess_stub(state)
    procs: list[_FakeProc] = []
    monkeypatch.delenv("TAPJURY_SERVER_URL", raising=False)
    monkeypatch.setenv("TAPJURY_SERVER_PORT", str(port))
    monkeypatch.setattr(cli, "SERVER_START_TIMEOUT", 2.0)
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))

    def fake_spawn(cmd):
        proc = _FakeProc()
        procs.append(proc)
        state.health_ok = True
        return proc

    monkeypatch.setattr(cli, "_spawn_live_server", fake_spawn)
    try:
        code = cli.main(
            [
                "run",
                "--plan",
                str(plan),
                "--runs-dir",
                str(runs_dir),
                "--live",
                "--json",
            ]
        )
        captured = capsys.readouterr()
        assert code == 3
        assert captured.out == ""
        assert "HTTP 400" in captured.err and "invalid_plan" in captured.err
        assert "本地服务保持运行" not in captured.err
        assert "服务地址:" not in captured.err
        assert state.plan_requests
        assert state.detail_requests == []
        # No run was created: the freshly spawned server must be cleaned up.
        assert len(procs) == 1
        assert procs[0].terminated is True
        assert procs[0].returncode == -15
        assert procs[0].wait_calls
    finally:
        _stop_inprocess_stub(server, thread)


def test_retest_live_autostart_stops_server_when_request_rejected_before_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state = _StubState()
    state.health_ok = False
    state.retest_status = 400
    state.retest_body = {
        "error": "max_steps must be an integer between 1 and 200",
        "code": "invalid_max_steps",
    }
    server, thread, port = _start_inprocess_stub(state)
    procs: list[_FakeProc] = []
    monkeypatch.delenv("TAPJURY_SERVER_URL", raising=False)
    monkeypatch.setenv("TAPJURY_SERVER_PORT", str(port))
    monkeypatch.setattr(cli, "SERVER_START_TIMEOUT", 2.0)
    runs_dir = tmp_path / "runs"
    original_dir = runs_dir / "r-orig"
    original_dir.mkdir(parents=True)
    state.runs_dir = str(runs_dir.resolve())

    def fake_spawn(cmd):
        proc = _FakeProc()
        procs.append(proc)
        state.health_ok = True
        return proc

    monkeypatch.setattr(cli, "_spawn_live_server", fake_spawn)
    try:
        code = cli.main(
            [
                "retest",
                "--run",
                str(original_dir),
                "--case",
                "N-03",
                "--target-version",
                "C",
                "--runs-dir",
                str(runs_dir),
                "--live",
                "--json",
            ]
        )
        captured = capsys.readouterr()
        assert code == 3
        assert captured.out == ""
        assert "HTTP 400" in captured.err and "invalid_max_steps" in captured.err
        assert "本地服务保持运行" not in captured.err
        assert state.retest_requests
        assert state.detail_requests == []
        assert len(procs) == 1
        assert procs[0].terminated is True
    finally:
        _stop_inprocess_stub(server, thread)


def test_run_live_autostart_keeps_server_running_after_sigint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state = _StubState()
    state.health_ok = False
    state.detail_sequence = [
        {"status": "running", "pending": False, "report_available": False},
        {"status": "stopped", "pending": False, "report_available": True},
    ]
    state.report = {
        "schema_version": 1,
        "run_id": state.run_id,
        "counts": {
            "must_total": 1,
            "attempted": 0,
            "conclusive": 0,
            "pass": 0,
            "fail": 0,
            "blocked": 0,
            "not_run": 1,
        },
    }
    server, thread, port = _start_inprocess_stub(state)
    procs: list[_FakeProc] = []
    monkeypatch.delenv("TAPJURY_SERVER_URL", raising=False)
    monkeypatch.setenv("TAPJURY_SERVER_PORT", str(port))
    monkeypatch.setattr(cli, "LIVE_POLL_INTERVAL", 0.01)
    monkeypatch.setattr(cli, "SERVER_START_TIMEOUT", 2.0)
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))

    def fake_spawn(cmd):
        proc = _FakeProc()
        procs.append(proc)
        state.health_ok = True
        return proc

    monkeypatch.setattr(cli, "_spawn_live_server", fake_spawn)
    real_poll = cli._poll_live_run

    def sigint_poll(*args, **kwargs):
        os.kill(os.getpid(), signal.SIGINT)
        stop_event = kwargs["stop_event"]
        deadline = time.time() + 2.0
        while not stop_event.is_set() and time.time() < deadline:
            time.sleep(0.01)
        assert stop_event.is_set()
        return real_poll(*args, **kwargs)

    monkeypatch.setattr(cli, "_poll_live_run", sigint_poll)
    previous_handler = signal.getsignal(signal.SIGINT)
    try:
        code = cli.main(
            [
                "run",
                "--plan",
                str(plan),
                "--runs-dir",
                str(runs_dir),
                "--live",
                "--json",
            ]
        )
        captured = capsys.readouterr()
        assert code == 2, captured.err
        assert signal.getsignal(signal.SIGINT) == previous_handler
        assert state.stop_requests == [(state.run_id, {"case_id": None})]
        assert json.loads(captured.out)["exit_code"] == 2
        # A run was created before SIGINT: the server stays alive.
        assert len(procs) == 1
        assert procs[0].returncode is None
        assert procs[0].terminated is False
        assert procs[0].wait_calls == []
        assert f"服务地址: http://127.0.0.1:{port}/" in captured.err
        assert "本地服务保持运行以便查看实况/报告" in captured.err
    finally:
        _stop_inprocess_stub(server, thread)


def test_run_live_autostart_keeps_server_after_polling_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state = _StubState()
    state.health_ok = False
    server, thread, port = _start_inprocess_stub(state)
    procs: list[_FakeProc] = []
    monkeypatch.delenv("TAPJURY_SERVER_URL", raising=False)
    monkeypatch.setenv("TAPJURY_SERVER_PORT", str(port))
    monkeypatch.setattr(cli, "SERVER_START_TIMEOUT", 2.0)
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))

    def fake_spawn(cmd):
        proc = _FakeProc()
        procs.append(proc)
        state.health_ok = True
        return proc

    def exploding_poll(*args, **kwargs):
        raise RuntimeError("poll boom")

    monkeypatch.setattr(cli, "_spawn_live_server", fake_spawn)
    monkeypatch.setattr(cli, "_poll_live_run", exploding_poll)
    try:
        code = cli.main(
            [
                "run",
                "--plan",
                str(plan),
                "--runs-dir",
                str(runs_dir),
                "--live",
                "--json",
            ]
        )
        captured = capsys.readouterr()
        assert code == 4
        assert captured.out == ""
        assert "poll boom" in captured.err
        assert len(procs) == 1
        assert procs[0].returncode is None
        assert procs[0].terminated is False
        assert procs[0].wait_calls == []
        assert f"服务地址: http://127.0.0.1:{port}/" in captured.err
        assert "本地服务保持运行以便查看实况/报告" in captured.err
    finally:
        _stop_inprocess_stub(server, thread)


def test_run_live_reuses_existing_service_without_epilogue_or_termination(
    tmp_path: Path,
    stub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base = stub
    _completed_stub(state)
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    stopped: list[Any] = []
    monkeypatch.setattr(cli, "_stop_live_server", lambda proc: stopped.append(proc))

    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--live"]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert stopped == []
    assert captured.err == ""
    assert "服务地址:" not in captured.out
    assert "本地服务保持运行" not in captured.out
    assert state.plan_requests and state.plan_requests[0]["plan"]["plan_id"]


def test_run_live_autostart_passes_allow_remote_when_plan_authorizes_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state = _StubState()
    state.health_ok = False
    state.detail_sequence = [
        {"status": "completed", "pending": False, "report_available": True}
    ]
    state.report = {"schema_version": 1, "run_id": state.run_id, "counts": FULL_PASS_COUNTS}
    handler = type("BoundStubHandler", (_StubHandler,), {"state": state})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    port = server.server_address[1]
    spawned: list[list[str]] = []
    monkeypatch.delenv("TAPJURY_SERVER_URL", raising=False)
    monkeypatch.setenv("TAPJURY_SERVER_PORT", str(port))
    monkeypatch.setattr(cli, "LIVE_POLL_INTERVAL", 0.01)
    monkeypatch.setattr(cli, "SERVER_START_TIMEOUT", 2.0)
    plan_doc = notes_plan_dict(["N-01"])
    plan_doc["target"]["entry"] = "https://example.com/"
    plan_doc["safety"]["allow_remote"] = True
    plan = write_plan(tmp_path, plan_doc)
    state.runs_dir = str((tmp_path / "runs").resolve())

    def fake_spawn(cmd):
        spawned.append(list(cmd))
        state.health_ok = True
        return _FakeProc()

    monkeypatch.setattr(cli, "_spawn_live_server", fake_spawn)
    try:
        code = cli.main(
            [
                "run",
                "--plan",
                str(plan),
                "--runs-dir",
                str(tmp_path / "runs"),
                "--live",
                "--json",
            ]
        )
        captured = capsys.readouterr()
        assert code == 0
        assert len(spawned) == 1 and "--allow-remote" in spawned[0]
        assert state.plan_requests[0]["plan"]["safety"]["allow_remote"] is True
        assert json.loads(captured.out)["exit_code"] == 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_run_live_real_serve_autostart_blocked_without_model_and_keeps_running(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Integration test with the real `tapjury serve` process (no model configured).

    The CLI auto-starts the real local server on a free port; the spawned
    `tapjury run` sees no model configuration (conftest clears LLM env), writes
    BLOCKED verdicts + report without launching Chrome, and exit code 2 is
    returned from report counts. F-05: the auto-started server keeps running
    after the CLI exits, still answers /api/health and serves the live/report
    pages; this test stops it explicitly so no real process is left behind.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    monkeypatch.delenv("TAPJURY_SERVER_URL", raising=False)
    monkeypatch.setenv("TAPJURY_SERVER_PORT", str(port))
    monkeypatch.setattr(cli, "LIVE_POLL_INTERVAL", 0.05)
    monkeypatch.setattr(cli, "REPORT_WAIT_TIMEOUT", 10.0)
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    runs_dir = tmp_path / "runs"
    real_spawn = cli._spawn_live_server
    spawned: list[Any] = []

    def recording_spawn(cmd):
        proc = real_spawn(cmd)
        spawned.append(proc)
        return proc

    monkeypatch.setattr(cli, "_spawn_live_server", recording_spawn)
    try:
        code = cli.main(
            [
                "run",
                "--plan",
                str(plan),
                "--runs-dir",
                str(runs_dir),
                "--live",
                "--json",
            ]
        )
        captured = capsys.readouterr()
        assert code == 2, captured.err
        summary = json.loads(captured.out)
        assert summary["run_id"].startswith("r-")
        assert summary["live_url"] == f"http://127.0.0.1:{port}/live/{summary['run_id']}"
        assert summary["report_url"] == f"http://127.0.0.1:{port}/report/{summary['run_id']}"
        assert summary["counts"]["blocked"] == 1
        run_dir = runs_dir / summary["run_id"]
        assert (run_dir / "report.json").is_file()
        assert (run_dir / "report.md").is_file()
        assert (run_dir / "live" / "events.jsonl").is_file()

        base = f"http://127.0.0.1:{port}"
        assert len(spawned) == 1
        proc = spawned[0]
        assert proc.poll() is None, "auto-started tapjury serve exited with the CLI"
        assert f"服务地址: {base}/" in captured.err
        assert (
            "本地服务保持运行以便查看实况/报告；如需停止请结束该 tapjury serve 进程"
            in captured.err
        )
        health = cli._live_health(base)
        assert health is not None and health.get("ok") is True
        assert Path(health["runs_dir"]).resolve() == runs_dir.resolve()
        status, detail = cli._http_json(
            "GET", f"{base}/api/runs/{summary['run_id']}"
        )
        assert status == 200 and detail.get("status") == "completed"
        status, report = cli._http_json(
            "GET", f"{base}/api/runs/{summary['run_id']}/report"
        )
        assert status == 200 and report.get("run_id") == summary["run_id"]
        status, _body = cli._http_json("GET", summary["live_url"])
        assert status == 200
        status, _body = cli._http_json("GET", summary["report_url"])
        assert status == 200
    finally:
        for proc in spawned:
            cli._stop_live_server(proc)


ONE_PASS_COUNTS = {
    "must_total": 1,
    "attempted": 1,
    "conclusive": 1,
    "pass": 1,
    "fail": 0,
    "blocked": 0,
    "not_run": 0,
}


def _completed_stub(state: _StubState, run_id: str | None = None) -> None:
    state.detail_sequence = [
        {"status": "completed", "pending": False, "report_available": True}
    ]
    state.report = {
        "schema_version": 1,
        "run_id": run_id or state.run_id,
        "counts": dict(ONE_PASS_COUNTS),
    }


@pytest.mark.parametrize("as_json", [False, True])
def test_run_live_refuses_existing_service_with_mismatched_runs_dir(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
    as_json: bool,
) -> None:
    state, _base = stub
    runs_dir = tmp_path / "runs"
    other_dir = tmp_path / "other-runs"
    state.runs_dir = str(other_dir.resolve())
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))

    argv = ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--live"]
    if as_json:
        argv.append("--json")
    code = cli.main(argv)
    captured = capsys.readouterr()
    assert code == 3
    # Error only on stderr; stdout stays empty/pure for --json consumers.
    assert captured.out == ""
    assert "--runs-dir" in captured.err
    assert "TAPJURY_SERVER_URL" in captured.err
    assert str(runs_dir.resolve()) in captured.err
    assert str(other_dir.resolve()) in captured.err
    assert state.health_calls >= 1
    # No run request, no polling, and no auto-started second server.
    assert state.plan_requests == []
    assert state.detail_requests == []
    assert state.report_requests == []


def test_retest_live_refuses_existing_service_with_mismatched_runs_dir(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base = stub
    runs_dir = tmp_path / "runs"
    original_dir = runs_dir / "r-orig"
    original_dir.mkdir(parents=True)
    state.runs_dir = str((tmp_path / "elsewhere").resolve())

    code = cli.main(
        [
            "retest",
            "--run",
            str(original_dir),
            "--case",
            "N-03",
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert "--runs-dir" in captured.err and "TAPJURY_SERVER_URL" in captured.err
    assert state.plan_requests == []
    assert state.retest_requests == []
    assert state.detail_requests == []


@pytest.mark.parametrize("bad_runs_dir", [None, "", 123])
def test_run_live_refuses_health_without_comparable_runs_dir(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
    bad_runs_dir: Any,
) -> None:
    state, _base = stub
    state.runs_dir = bad_runs_dir
    runs_dir = tmp_path / "runs"
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))

    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--live", "--json"]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert "/api/health" in captured.err and "runs_dir" in captured.err
    assert "--runs-dir" in captured.err and "TAPJURY_SERVER_URL" in captured.err
    assert state.plan_requests == []
    assert state.detail_requests == []
    assert state.report_requests == []


def test_run_live_reuses_matching_runs_dir_with_tilde_and_relative_paths(
    tmp_path: Path,
    stub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base = stub
    runs_dir = tmp_path / "runs"
    runs_dir_abs = runs_dir.resolve()
    state.runs_dir = str(runs_dir_abs)
    _completed_stub(state)
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    _write_live_events(
        runs_dir_abs,
        state.run_id,
        [
            (
                "case_started",
                "N-01",
                {"case_id": "N-01", "user_name": "新手", "title": "任务 N-01"},
            ),
            (
                "verdict",
                "N-01",
                {"case_id": "N-01", "result": "PASS", "reason": "通过", "issue": None},
            ),
        ],
    )
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.chdir(tmp_path)

    for runs_dir_arg in ("~/runs", "runs"):
        state.plan_requests.clear()
        state.detail_requests.clear()
        state.report_requests.clear()
        state.health_calls = 0
        code = cli.main(
            [
                "run",
                "--plan",
                str(plan),
                "--runs-dir",
                runs_dir_arg,
                "--live",
                "--json",
            ]
        )
        captured = capsys.readouterr()
        assert code == 0, captured.err
        summary = json.loads(captured.out)
        assert summary["run_id"] == state.run_id
        assert summary["run_dir"] == str(runs_dir_abs / state.run_id)
        assert summary["report_md"] == str(runs_dir_abs / state.run_id / "report.md")
        assert summary["report_json"] == str(runs_dir_abs / state.run_id / "report.json")
        assert summary["exit_code"] == 0
        assert "[N-01]" in captured.err
        assert state.health_calls == 1
        assert state.plan_requests and state.plan_requests[0]["max_steps"] == 20
        assert len(state.detail_requests) == 1
        assert state.report_requests == [state.run_id]


def test_run_live_forwards_max_steps_in_request_body(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base = stub
    _completed_stub(state)
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    plan_doc = json.loads(plan.read_text(encoding="utf-8"))
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--max-steps",
            "5",
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert state.plan_requests == [{"plan": plan_doc, "max_steps": 5}]
    assert json.loads(captured.out)["exit_code"] == 0


def test_retest_live_forwards_max_steps_in_request_body(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base = stub
    _completed_stub(state, state.retest_run_id)
    runs_dir = tmp_path / "runs"
    original_dir = runs_dir / "r-orig"
    original_dir.mkdir(parents=True)
    state.runs_dir = str(runs_dir.resolve())

    code = cli.main(
        [
            "retest",
            "--run",
            str(original_dir),
            "--case",
            "N-03",
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--max-steps",
            "7",
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert state.retest_requests == [
        (
            "r-orig",
            {
                "case_id": "N-03",
                "target_version": "C",
                "entry": None,
                "max_steps": 7,
            },
        )
    ]
    assert json.loads(captured.out)["exit_code"] == 0


def test_live_rejects_non_positive_max_steps_locally_before_service(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base = stub
    _completed_stub(state)
    runs_dir = tmp_path / "runs"
    original_dir = runs_dir / "r-orig"
    original_dir.mkdir(parents=True)
    state.runs_dir = str(runs_dir.resolve())
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--max-steps",
            "0",
        ]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert "max-steps" in captured.err
    assert state.plan_requests == []

    code = cli.main(
        [
            "retest",
            "--run",
            str(original_dir),
            "--case",
            "N-03",
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--max-steps",
            "-1",
        ]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert "max-steps" in captured.err
    assert state.retest_requests == []
    assert state.health_calls == 0


def test_run_live_server_max_steps_400_maps_to_exit_3_without_retry(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base = stub
    state.create_status = 400
    state.create_body = {
        "error": "max_steps must be an integer between 1 and 200",
        "code": "invalid_max_steps",
    }
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    runs_dir = tmp_path / "runs"
    state.runs_dir = str(runs_dir.resolve())

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--max-steps",
            "201",
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert "HTTP 400" in captured.err
    assert "invalid_max_steps" in captured.err
    assert "max_steps must be an integer between 1 and 200" in captured.err
    assert len(state.plan_requests) == 1
    assert state.plan_requests[0]["max_steps"] == 201
    assert state.detail_requests == []
    assert state.report_requests == []


def test_retest_live_server_max_steps_400_maps_to_exit_3_without_retry(
    tmp_path: Path,
    stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base = stub
    state.retest_status = 400
    state.retest_body = {
        "error": "max_steps must be an integer between 1 and 200",
        "code": "invalid_max_steps",
    }
    runs_dir = tmp_path / "runs"
    original_dir = runs_dir / "r-orig"
    original_dir.mkdir(parents=True)
    state.runs_dir = str(runs_dir.resolve())

    code = cli.main(
        [
            "retest",
            "--run",
            str(original_dir),
            "--case",
            "N-03",
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--max-steps",
            "201",
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert "HTTP 400" in captured.err
    assert "invalid_max_steps" in captured.err
    assert len(state.retest_requests) == 1
    assert state.retest_requests[0][1]["max_steps"] == 201
    assert state.detail_requests == []
    assert state.report_requests == []
