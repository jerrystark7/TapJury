"""`tapjury serve` CLI tests.

非实机证据 / NOT real-device evidence: forwarding tests use a stubbed
run_server seam; the exit-code tests exercise real argument validation and
bind failure locally without serving any product or calling a model. The
`--public --port 0` startup test spins a local loopback-only subprocess and
checks `/api/health` before terminating it.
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
import urllib.request
from pathlib import Path

import pytest

from tapjury import cli
from tapjury.shared.live import DEFAULT_SERVER_HOST, DEFAULT_SERVER_PORT

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVE_OPTIONS = (
    "--host",
    "--port",
    "--runs-dir",
    "--allow-remote",
    "--replay-dir",
    "--public",
)


def test_serve_help_lists_all_contract_options(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["serve", "--help"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    for option in SERVE_OPTIONS:
        assert option in captured.out
    assert "HTTPS" in captured.out

    # `--public --help` (or `--help --public`) must also parse cleanly.
    assert cli.main(["serve", "--public", "--help"]) == 0
    public_help = capsys.readouterr()
    assert public_help.err == ""
    assert "--public" in public_help.out


def test_serve_forwards_contract_defaults_to_run_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict] = []

    def fake_run_server(**kwargs):
        calls.append(kwargs)
        return 0

    monkeypatch.setattr(cli, "_call_run_server", fake_run_server)
    assert cli.main(["serve"]) == 0
    assert len(calls) == 1
    kwargs = calls[0]
    assert kwargs["host"] == DEFAULT_SERVER_HOST == "127.0.0.1"
    assert kwargs["port"] == DEFAULT_SERVER_PORT == 8790
    assert kwargs["runs_dir"] == ".tapjury/runs"
    assert kwargs["allow_remote"] is False
    assert Path(kwargs["replay_dir"]) == REPO_ROOT / "samples" / "replay-demo"
    assert kwargs["public_mode"] is False


def test_serve_forwards_all_options_and_preserves_exit_code(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls: list[dict] = []
    def fake_run_server(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return 0
        if len(calls) == 2:
            return 3
        if len(calls) == 3:
            return 4
        return 0

    monkeypatch.setattr(cli, "_call_run_server", fake_run_server)
    runs_dir = tmp_path / "runs"
    replay_dir = tmp_path / "replay"
    argv = [
        "serve",
        "--host",
        "localhost",
        "--port",
        "9001",
        "--runs-dir",
        str(runs_dir),
        "--allow-remote",
        "--replay-dir",
        str(replay_dir),
        "--public",
    ]
    assert cli.main(argv) == 0
    assert calls[0] == {
        "host": "localhost",
        "port": 9001,
        "runs_dir": str(runs_dir),
        "allow_remote": True,
        "replay_dir": str(replay_dir),
        "public_mode": True,
    }
    assert cli.main(argv) == 3
    assert cli.main(argv) == 4

    # Empty --replay-dir disables replay snapshots (None).
    assert cli.main(["serve", "--replay-dir", ""]) == 0
    assert calls[-1]["replay_dir"] is None


def test_serve_forwards_to_tapjury_server_app_run_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict] = []

    def fake_run_server(**kwargs):
        captured.append(kwargs)
        return 0

    import tapjury.server.app as server_app

    monkeypatch.setattr(server_app, "run_server", fake_run_server)
    assert cli.main(["serve", "--port", "8799"]) == 0
    assert captured and captured[0]["port"] == 8799
    assert captured[0]["public_mode"] is False


def test_serve_public_port_zero_parses_and_forwards(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: list[dict] = []

    def fake_run_server(**kwargs):
        calls.append(kwargs)
        return 0

    monkeypatch.setattr(cli, "_call_run_server", fake_run_server)
    assert cli.main(["serve", "--public", "--port", "0"]) == 0
    assert capsys.readouterr().err == ""
    assert len(calls) == 1
    assert calls[0]["public_mode"] is True
    assert calls[0]["port"] == 0


def test_serve_public_port_zero_real_loopback_health_check(
    tmp_path: Path,
) -> None:
    """Real CLI subprocess on 127.0.0.1:0; health reports public mode."""
    runs_dir = tmp_path / "runs"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "tapjury",
            "serve",
            "--public",
            "--host",
            "127.0.0.1",
            "--port",
            "0",
            "--runs-dir",
            str(runs_dir),
            "--replay-dir",
            "",
        ],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        lines: queue.Queue[str] = queue.Queue(maxsize=1)

        def _read_line() -> None:
            try:
                lines.put(proc.stdout.readline() if proc.stdout else "")
            except Exception:
                lines.put("")

        threading.Thread(target=_read_line, daemon=True).start()
        try:
            banner = lines.get(timeout=15)
        except queue.Empty:  # pragma: no cover - failure diagnostics below
            banner = ""
        match = re.search(r"listening on http://127\.0\.0\.1:(\d+)/", banner)
        assert match, f"unexpected serve banner: {banner!r}"
        port = int(match.group(1))
        assert port > 0
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/health", timeout=5
        ) as resp:
            health = json.loads(resp.read().decode("utf-8"))
        assert health["ok"] is True
        assert health["public"] is True
        assert health["runs_dir"] is None
        assert not runs_dir.exists() or not any(runs_dir.iterdir())
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:  # pragma: no cover
            proc.kill()
            proc.wait(timeout=5)
        if proc.stdout is not None:
            proc.stdout.close()


@pytest.mark.parametrize("port", ["not-a-number", "70000", "-1"])
def test_serve_invalid_port_is_exit_3(
    port: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["serve", "--port", port]) == 3
    assert "tapjury" in capsys.readouterr().err


def test_serve_non_loopback_host_is_exit_3(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["serve", "--host", "0.0.0.0"]) == 3
    assert "loopback" in capsys.readouterr().err


def test_serve_bind_failure_is_exit_4(capsys: pytest.CaptureFixture[str]) -> None:
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    try:
        port = blocker.getsockname()[1]
        assert cli.main(["serve", "--host", "127.0.0.1", "--port", str(port)]) == 4
        assert "cannot bind" in capsys.readouterr().err
    finally:
        blocker.close()
