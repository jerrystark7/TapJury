"""Real-Chrome + real-model end-to-end CLI tests for `run --live` / `retest --live`.

默认跳过：仅当设置 ``TAPJURY_LIVE_TESTS=1`` 时运行真实端到端测试
（真实 Chrome + 真实模型，目标为本地 ``samples/notes-app``）。

```sh
TAPJURY_LIVE_TESTS=1 uv run pytest tests/cli/test_e2e_pending.py -q
```

开启后若模型环境变量不可用或真实 Chrome 未安装，测试会 skip 并说明原因，
不会伪造结果；若运行中途真实请求/浏览器出错则测试失败。测试只访问本地
回环 notes-app（合成数据），不访问外网、不做支付/发信/删除/发布。
默认情况下（不设置 ``TAPJURY_LIVE_TESTS=1``）本模块只产生 skipped 记录，
不构成实机证据。
"""
from __future__ import annotations

import json
import os
import queue
import re
import socket
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pytest

from cli_fakes import file_manifest
from conftest import ORIGINAL_LLM_ENV
from tapjury import cli
from tapjury.shared.models import Plan

REPO_ROOT = Path(__file__).resolve().parents[2]
NOTES_APP_DIR = REPO_ROOT / "samples" / "notes-app"
NOTES_SERVER = NOTES_APP_DIR / "server.py"
PLAN_GOOD = NOTES_APP_DIR / "plans" / "plan.good.json"
PLAN_BUGGY = NOTES_APP_DIR / "plans" / "plan.buggy.json"
LIVE_GATE_REASON = (
    "live tests disabled (set TAPJURY_LIVE_TESTS=1 to enable real Chrome + "
    "real model notes-app run --live / retest --live e2e)"
)


def _require_live_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    if os.environ.get("TAPJURY_LIVE_TESTS") != "1":
        pytest.skip(LIVE_GATE_REASON)

    # conftest clears LLM env for unit tests; restore the real snapshot for
    # this explicitly gated end-to-end test only.
    for name, value in ORIGINAL_LLM_ENV.items():
        monkeypatch.setenv(name, value)

    from tapjury.core.llm import LLMClient

    client = LLMClient.from_env()
    if not client.available:
        pytest.skip(f"BLOCKED: {client.unavailable_reason()}")

    from tapjury.web import chrome_available

    if not chrome_available():
        pytest.skip(
            "BLOCKED: 未找到真实 Google Chrome（安装 Chrome 或设置 TAPJURY_CHROME_PATH）"
        )


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def _notes_app(mode: str) -> Iterator[str]:
    proc = subprocess.Popen(
        [sys.executable, str(NOTES_SERVER), "--mode", mode, "--port", "0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        bufsize=1,
    )
    lines: "queue.Queue[str]" = queue.Queue()

    def _reader() -> None:
        try:
            line = proc.stdout.readline() if proc.stdout is not None else ""
        except Exception:  # pragma: no cover - defensive
            line = ""
        lines.put(line)

    threading.Thread(target=_reader, daemon=True).start()
    try:
        try:
            first_line = lines.get(timeout=15)
        except queue.Empty:
            proc.kill()
            _, err = proc.communicate(timeout=5)
            raise AssertionError(f"notes-app ({mode}) did not start; stderr={err!r}")
        match = re.match(r"^notes-app listening on (http://127\.0\.0\.1:\d+/)\s*$", first_line or "")
        if not match:
            proc.kill()
            _, err = proc.communicate(timeout=5)
            raise AssertionError(f"unexpected notes-app first line {first_line!r}; stderr={err!r}")
        yield match.group(1)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()


def _make_live_plan(
    tmp_path: Path,
    source: Path,
    case_ids: list[str],
    entry_url: str,
    filename: str,
) -> Path:
    doc = json.loads(source.read_text(encoding="utf-8"))
    doc["plan_id"] = f"{doc['plan_id']}-live-e2e"
    doc["target"]["entry"] = entry_url
    selected = set(case_ids)
    doc["cases"] = [case for case in doc["cases"] if case["case_id"] in selected]
    path = tmp_path / filename
    path.write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # Reuse the real plan validator so a malformed fixture fails loudly.
    Plan.load(path)
    return path


def _run_id_from_output(output: str) -> str:
    match = re.search(r"^run_id: (\S+)$", output, flags=re.MULTILINE)
    assert match, f"missing immediate run_id line in output:\n{output}"
    return match.group(1)


def _url_from_output(output: str, key: str) -> str:
    match = re.search(rf"^{re.escape(key)}: (\S+)$", output, flags=re.MULTILINE)
    assert match, f"missing {key} line in output:\n{output}"
    return match.group(1)


@contextmanager
def _record_live_servers(monkeypatch: pytest.MonkeyPatch) -> Iterator[list]:
    """Record self-started `tapjury serve` processes and stop them in teardown.

    F-05 keeps self-started servers running after `--live`; these real-process
    tests must stop the recorded processes themselves so nothing leaks.
    """
    procs: list = []
    real_spawn = cli._spawn_live_server

    def recording_spawn(cmd):
        proc = real_spawn(cmd)
        procs.append(proc)
        return proc

    monkeypatch.setattr(cli, "_spawn_live_server", recording_spawn)
    try:
        yield procs
    finally:
        for proc in procs:
            cli._stop_live_server(proc)


def test_e2e_real_chrome_good_plan_run_live_exit_0_and_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _require_live_environment(monkeypatch)
    monkeypatch.setenv("TAPJURY_HEADLESS", os.environ.get("TAPJURY_HEADLESS", "1"))
    port = _free_port()
    monkeypatch.delenv("TAPJURY_SERVER_URL", raising=False)
    monkeypatch.setenv("TAPJURY_SERVER_PORT", str(port))
    runs_dir = tmp_path / "runs"

    with _record_live_servers(monkeypatch) as live_servers:
        with _notes_app("good") as url:
            plan = _make_live_plan(
                tmp_path, PLAN_GOOD, ["N-01"], url, "plan-live-good.json"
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
    assert len(live_servers) == 1
    captured = capsys.readouterr()
    assert code == 0, f"stdout:\n{captured.out}\nstderr:\n{captured.err}"
    run_id = _run_id_from_output(captured.out)
    live_url = _url_from_output(captured.out, "live_url")
    report_url = _url_from_output(captured.out, "report_url")
    assert live_url == f"http://127.0.0.1:{port}/live/{run_id}"
    assert report_url == f"http://127.0.0.1:{port}/report/{run_id}"
    # Immediate lines appear before per-user progress and final report output.
    assert captured.out.index(f"live_url: {live_url}") < captured.out.index("[N-01]")
    assert "结论：PASS" in captured.out

    run_dir = runs_dir / run_id
    report_json = run_dir / "report.json"
    report_md = run_dir / "report.md"
    assert report_json.is_file()
    assert report_md.is_file()
    assert (run_dir / "live" / "events.jsonl").is_file()
    report = json.loads(report_json.read_text(encoding="utf-8"))
    assert report["run_id"] == run_id
    assert report["counts"]["must_total"] == 1
    assert report["counts"]["pass"] == 1
    assert report["counts"]["fail"] == 0
    assert report["counts"]["blocked"] == 0
    assert report["counts"]["not_run"] == 0


def test_e2e_real_chrome_buggy_run_live_then_fixed_retest_live(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _require_live_environment(monkeypatch)
    monkeypatch.setenv("TAPJURY_HEADLESS", os.environ.get("TAPJURY_HEADLESS", "1"))
    port = _free_port()
    monkeypatch.delenv("TAPJURY_SERVER_URL", raising=False)
    monkeypatch.setenv("TAPJURY_SERVER_PORT", str(port))
    runs_dir = tmp_path / "runs"

    with _record_live_servers(monkeypatch) as live_servers:
        with _notes_app("buggy") as buggy_url:
            plan = _make_live_plan(
                tmp_path, PLAN_BUGGY, ["N-03"], buggy_url, "plan-live-buggy.json"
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
        assert code == 1, f"stdout:\n{captured.out}\nstderr:\n{captured.err}"
        original_run_id = _run_id_from_output(captured.out)
        original_live_url = _url_from_output(captured.out, "live_url")
        assert original_live_url == f"http://127.0.0.1:{port}/live/{original_run_id}"
        assert "结论：FAIL" in captured.out
        original_dir = runs_dir / original_run_id
        original_report = json.loads(
            (original_dir / "report.json").read_text(encoding="utf-8")
        )
        assert original_report["counts"]["must_total"] == 1
        assert original_report["counts"]["fail"] == 1
        assert original_report["counts"]["pass"] == 0
        assert original_report["issues"], "buggy N-03 must produce an issue"
        assert any(
            issue.get("category") == "data_loss"
            for issue in original_report["issues"]
            if isinstance(issue, dict)
        )
        original_md = (original_dir / "report.md").read_text(encoding="utf-8")
        assert original_md.strip()

        # Snapshot the original run artifacts (excluding transient browser profiles).
        original_snapshot = {
            key: value
            for key, value in file_manifest(original_dir).items()
            if not key.startswith("browser/")
        }

        with _notes_app("fixed") as fixed_url:
            retest_code = cli.main(
                [
                    "retest",
                    "--run",
                    str(original_dir),
                    "--case",
                    "N-03",
                    "--target-version",
                    "C",
                    "--entry",
                    fixed_url,
                    "--runs-dir",
                    str(runs_dir),
                    "--live",
                ]
            )
    # The server self-started by the first live run stays up (F-05) and the
    # live retest reuses it instead of spawning a second one.
    assert len(live_servers) == 1
    captured = capsys.readouterr()
    assert retest_code == 0, f"stdout:\n{captured.out}\nstderr:\n{captured.err}"
    new_run_id = _run_id_from_output(captured.out)
    assert new_run_id != original_run_id
    assert _url_from_output(captured.out, "live_url") == (
        f"http://127.0.0.1:{port}/live/{new_run_id}"
    )
    assert _url_from_output(captured.out, "report_url") == (
        f"http://127.0.0.1:{port}/report/{new_run_id}"
    )
    assert "结论：PASS" in captured.out

    new_dir = runs_dir / new_run_id
    new_report = json.loads((new_dir / "report.json").read_text(encoding="utf-8"))
    assert new_report["counts"]["must_total"] == 1
    assert new_report["counts"]["pass"] == 1
    assert new_report["counts"]["fail"] == 0
    comparison = new_report.get("comparison")
    assert isinstance(comparison, list) and len(comparison) == 1
    assert comparison[0]["case_id"] == "N-03"
    assert comparison[0]["original_run_id"] == original_run_id
    assert comparison[0]["original_result"] == "FAIL"
    assert comparison[0]["current_result"] == "PASS"
    assert comparison[0]["status"] == "verified_resolved"
    assert (new_dir / "report.md").is_file()

    # The original run directory stays untouched by the retest.
    assert {
        key: value
        for key, value in file_manifest(original_dir).items()
        if not key.startswith("browser/")
    } == original_snapshot
