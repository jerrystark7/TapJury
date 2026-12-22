"""T-028 CLI model configuration tests: ``models test`` and ``--model-config-file``.

非实机证据 / NOT real-device evidence: these tests use a local stub HTTP
server bound to 127.0.0.1, synthetic fake API keys (``sk-test-fake-...``),
fake executors/scripted fake LLM and fake report builders. No external network,
real model API, real Chrome or real product is involved. Real ``/api/models/test``
server integration (T-026) is NOT exercised here.
"""
from __future__ import annotations

import http.server
import io
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

import pytest

from cli_fakes import (
    FakeReportRecorder,
    RunnerHarness,
    blocked_judge,
    fail_judge,
    notes_plan_dict,
    pass_judge,
    scripted_llm,
    write_plan,
)
from tapjury import __version__, cli
from tapjury.core.models import ModelConfig

SECRET = "sk-test-fake-deepseek-000000000000000000000001"
SECRET_2 = "sk-test-fake-deepseek-000000000000000000000002"
ENV_SECRET = "sk-test-fake-env-000000000000000000000000003"
STDIN_SECRET = "sk-test-fake-stdin-000000000000000000000004"
JEV_SECRET = "sk-test-fake-jev-000000000000000000000000005"
BROKEN_SECRET = "sk-test-fake-broken-00000000000000000000000006"


def _assert_no_secret(text: str, *secrets: str) -> None:
    for secret in secrets:
        assert secret not in text, f"secret leaked: {secret[:12]}…"


def _write_config(
    directory: Path,
    data: Any,
    *,
    mode: int = 0o600,
    name: str = "model-config.json",
    raw: str | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    text = raw if raw is not None else json.dumps(data, ensure_ascii=False, indent=2)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def _install_fake_reports(
    monkeypatch: pytest.MonkeyPatch,
) -> FakeReportRecorder:
    recorder = FakeReportRecorder()
    monkeypatch.setattr(cli, "_call_build_run_report", recorder.build_run_report)
    monkeypatch.setattr(cli, "_call_build_retest_report", recorder.build_retest_report)
    return recorder


class _FakeJevDecision:
    """Minimal Jev decision for patched-selector tests (非实机证据 / fake)."""

    def __init__(self) -> None:
        self.action = {"type": "done", "summary": "Jev 选择完成"}
        self.operation = "DONE"
        self.choice = "DONE"
        self.confidence = 1.0
        self.model = "jev-latest"
        self.latency_ms = 5


def _install_fake_jev_selector(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Replace tapjury.web.jev.JevActionSelector so no real Jev call is made."""
    created: list[Any] = []

    class PatchedJevSelector:
        def __init__(self, config: Any = None, *, text_provider: Any = None) -> None:
            self.config = config
            self.text_provider = text_provider
            self.calls = 0
            created.append(self)

        def select_action(
            self,
            observation: Any,
            goal: Any,
            history: Any = None,
            options: Any = None,
        ) -> _FakeJevDecision:
            self.calls += 1
            return _FakeJevDecision()

    monkeypatch.setattr(
        "tapjury.web.jev.JevActionSelector", PatchedJevSelector, raising=False
    )
    return created


# ---------------------------------------------------------------------------
# Local provider stub for tapjury.core.models.test_connection
# ---------------------------------------------------------------------------

def _scenario_from_path(path: str) -> str:
    for name in (
        "connected",
        "okjev",
        "auth",
        "balance",
        "rate",
        "timeout",
        "incompatible",
        "error",
        "slow",
    ):
        if f"/{name}" in path:
            return name
    return "connected"


class _ProviderStubState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []


class _ProviderStubHandler(http.server.BaseHTTPRequestHandler):
    server: Any

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _send(self, status: int, body: Any, content_type: str = "application/json") -> None:
        raw = body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        state: _ProviderStubState = self.server.state
        auth = self.headers.get("Authorization") or ""
        with state.lock:
            state.requests.append(
                {
                    "path": self.path,
                    "authorization": auth,
                    "body": body,
                }
            )
        scenario = _scenario_from_path(self.path)
        if scenario == "connected":
            return self._send(200, {"content": [{"type": "text", "text": "pong"}]})
        if scenario == "okjev":
            return self._send(
                200,
                {
                    "model": "jev-latest",
                    "answers": {
                        "operation": {
                            "choice": "DONE",
                            "probabilities": {"DONE": 1.0, "BLOCKED": 0.0},
                            "confidence": 1.0,
                        }
                    },
                },
            )
        if scenario == "auth":
            return self._send(401, {"error": {"message": f"rejected credential {auth}"}})
        if scenario == "balance":
            return self._send(402, {"error": {"message": "insufficient balance"}})
        if scenario == "rate":
            return self._send(429, {"error": {"message": "too many requests"}})
        if scenario == "timeout":
            return self._send(504, {"error": {"message": "gateway timeout"}})
        if scenario == "incompatible":
            return self._send(200, {"unexpected": True})
        if scenario == "error":
            return self._send(500, {"error": {"message": "server exploded"}})
        if scenario == "slow":
            time.sleep(0.4)
            return self._send(200, {"content": [{"type": "text", "text": "late pong"}]})
        return self._send(404, {"error": {"message": "unknown scenario"}})


@pytest.fixture()
def provider_stub():
    state = _ProviderStubState()
    handler = type("BoundProviderStub", (_ProviderStubHandler,), {})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.state = state
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield state, base
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


# ---------------------------------------------------------------------------
# Live server stub (contract v3 shapes)
# ---------------------------------------------------------------------------

class _LiveStubState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.health_calls = 0
        self.runs_dir = ""
        self.plan_requests: list[dict[str, Any]] = []
        self.retest_requests: list[tuple[str, dict[str, Any]]] = []
        self.request_paths: list[str] = []
        self.run_id = "r-live-models"
        self.retest_run_id = "r-retest-models"
        self.create_status = 202
        self.create_body: dict[str, Any] | None = None


class _LiveStubHandler(http.server.BaseHTTPRequestHandler):
    server: Any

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

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        state: _LiveStubState = self.server.state
        path = self.path.split("?", 1)[0]
        with state.lock:
            state.request_paths.append(path)
        if path == "/api/health":
            with state.lock:
                state.health_calls += 1
            return self._send(
                200,
                {"ok": True, "version": __version__, "runs_dir": state.runs_dir},
            )
        if path.startswith("/api/runs/") and path.endswith("/report"):
            run_id = path[len("/api/runs/") : -len("/report")].strip("/")
            return self._send(
                200,
                {
                    "schema_version": 1,
                    "run_id": run_id,
                    "counts": {
                        "must_total": 1,
                        "attempted": 1,
                        "conclusive": 1,
                        "pass": 1,
                        "fail": 0,
                        "blocked": 0,
                        "not_run": 0,
                    },
                },
            )
        if path.startswith("/api/runs/"):
            run_id = path[len("/api/runs/") :]
            return self._send(
                200,
                {
                    "run_id": run_id,
                    "status": "completed",
                    "pending": False,
                    "report_available": True,
                    "live": {"available": False, "last_seq": 0},
                },
            )
        return self._send(404, {"error": "not found", "code": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        state: _LiveStubState = self.server.state
        path = self.path.split("?", 1)[0]
        with state.lock:
            state.request_paths.append(path)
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
                new_id = state.retest_run_id
            return self._send(
                202,
                {
                    "run_id": new_id,
                    "original_run_id": run_id,
                    "status": "queued",
                    "live_url": f"/live/{new_id}",
                    "report_url": f"/report/{new_id}",
                },
            )
        return self._send(404, {"error": "not found", "code": "not_found"})


@pytest.fixture()
def live_stub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    state = _LiveStubState()
    handler = type("BoundLiveStub", (_LiveStubHandler,), {})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.state = state
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    state.runs_dir = str(runs_dir.resolve())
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
        yield state, base, runs_dir
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


# ---------------------------------------------------------------------------
# Help / version
# ---------------------------------------------------------------------------

def test_help_lists_models_and_models_test_help_documents_exit_codes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "models" in out

    assert cli.main(["models", "--help"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "test" in captured.out

    assert cli.main(["models", "test", "--help"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    for needle in (
        "--kind",
        "--model-config-file",
        "--json",
        "TAPJURY_MODEL_CONFIG_FILE",
        "0600",
        "connected",
        "missing_config",
        "退出码",
        "0",
        "3",
        "2",
    ):
        assert needle in captured.out, f"models test --help missing {needle}"

    assert cli.main(["models"]) == 3
    assert "tapjury:" in capsys.readouterr().err
    assert cli.main(["models", "test"]) == 3
    assert "tapjury:" in capsys.readouterr().err
    assert cli.main(["models", "test", "--kind", "nope"]) == 3
    assert "tapjury:" in capsys.readouterr().err

    assert cli.main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"tapjury {__version__}"
    assert __version__ == "0.1.0"


# ---------------------------------------------------------------------------
# models test
# ---------------------------------------------------------------------------

def test_models_test_connected_deepseek_json_and_human_output_no_secret(
    tmp_path: Path,
    provider_stub,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    state, base = provider_stub
    config = _write_config(
        tmp_path,
        {
            "deepseek": {
                "api_key": SECRET,
                "model": "deepseek-chat",
                "base_url": f"{base}/connected",
            }
        },
    )

    code = cli.main(
        [
            "models",
            "test",
            "--kind",
            "deepseek",
            "--model-config-file",
            str(config),
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["kind"] == "deepseek"
    assert payload["ok"] is True
    assert payload["status"] == "connected"
    assert payload["http_status"] == 200
    assert isinstance(payload["latency_ms"], int) and payload["latency_ms"] >= 0
    assert isinstance(payload["message"], str) and payload["message"]
    _assert_no_secret(captured.out + captured.err + caplog.text, SECRET)
    assert len(state.requests) == 1
    req = state.requests[0]
    assert req["path"] == "/connected/v1/messages"
    assert req["authorization"] == f"Bearer {SECRET}"
    assert json.loads(req["body"].decode("utf-8"))["model"] == "deepseek-chat"

    # Non-JSON output is a human-readable summary without any secret.
    code = cli.main(
        [
            "models",
            "test",
            "--kind",
            "deepseek",
            "--model-config-file",
            str(config),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert "kind: deepseek" in captured.out
    assert "status: connected" in captured.out
    assert "ok: true" in captured.out
    _assert_no_secret(captured.out + captured.err + caplog.text, SECRET)


def test_models_test_flat_modelconfig_fields_and_jev_endpoint(
    tmp_path: Path,
    provider_stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, base = provider_stub
    flat = _write_config(
        tmp_path,
        {
            "api_key": SECRET_2,
            "model": "deepseek-reasoner",
            "base_url": f"{base}/connected",
        },
        name="flat.json",
    )
    code = cli.main(
        ["models", "test", "--kind", "deepseek", "--model-config-file", str(flat), "--json"]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["status"] == "connected"
    _assert_no_secret(captured.out + captured.err, SECRET_2)
    assert json.loads(state.requests[-1]["body"].decode("utf-8"))["model"] == "deepseek-reasoner"

    jev = _write_config(
        tmp_path,
        {
            "jev": {
                "api_key": JEV_SECRET,
                "model": "jev-latest",
                "endpoint": f"{base}/okjev",
            }
        },
        name="jev.json",
    )
    code = cli.main(
        ["models", "test", "--kind", "jev", "--model-config-file", str(jev), "--json"]
    )
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["kind"] == "jev" and payload["status"] == "connected"
    _assert_no_secret(captured.out + captured.err, JEV_SECRET)
    req = state.requests[-1]
    assert req["path"] == "/okjev"
    assert req["authorization"] == f"Bearer {JEV_SECRET}"
    assert json.loads(req["body"].decode("utf-8"))["model"] == "jev-latest"


def test_models_test_missing_config_exit_3(
    tmp_path: Path,
    provider_stub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base = provider_stub
    empty = _write_config(tmp_path, {"deepseek": {}}, name="empty.json")
    code = cli.main(
        ["models", "test", "--kind", "deepseek", "--model-config-file", str(empty), "--json"]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["status"] == "missing_config"
    assert payload["ok"] is False
    assert "api_key" in payload["message"] and "model" in payload["message"]
    assert state.requests == []

    # No file/env/stdin input at all also reports missing_config (exit 3).
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    code = cli.main(["models", "test", "--kind", "jev", "--json"])
    captured = capsys.readouterr()
    assert code == 3
    payload = json.loads(captured.out)
    assert payload["status"] == "missing_config"
    assert "endpoint" in payload["message"]
    assert state.requests == []

    # A wrapper with only the other provider is missing config for this kind.
    only_jev = _write_config(
        tmp_path,
        {"jev": {"api_key": JEV_SECRET, "model": "jev-latest", "endpoint": f"{_base}/okjev"}},
        name="only-jev.json",
    )
    code = cli.main(
        ["models", "test", "--kind", "deepseek", "--model-config-file", str(only_jev), "--json"]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert json.loads(captured.out)["status"] == "missing_config"
    _assert_no_secret(captured.out + captured.err, JEV_SECRET)
    assert state.requests == []


@pytest.mark.parametrize(
    ("scenario", "expected_status", "expected_code"),
    [
        ("auth", "auth_failed", 2),
        ("balance", "insufficient_balance", 2),
        ("rate", "rate_limited", 2),
        ("timeout", "timeout", 2),
        ("incompatible", "incompatible", 2),
        ("error", "error", 2),
    ],
)
def test_models_test_status_classification_exit_codes_and_redaction(
    tmp_path: Path,
    provider_stub,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    scenario: str,
    expected_status: str,
    expected_code: int,
) -> None:
    caplog.set_level(logging.DEBUG)
    state, base = provider_stub
    config = _write_config(
        tmp_path,
        {
            "deepseek": {
                "api_key": SECRET,
                "model": "deepseek-chat",
                "base_url": f"{base}/{scenario}",
            }
        },
        name=f"{scenario}.json",
    )
    # Each test case gets its own tmp_path? pytest shares tmp_path per test only;
    # parametrized cases each get a distinct tmp_path directory.
    code = cli.main(
        [
            "models",
            "test",
            "--kind",
            "deepseek",
            "--model-config-file",
            str(config),
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == expected_code
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["status"] == expected_status
    assert payload["ok"] is False
    _assert_no_secret(captured.out + captured.err + caplog.text, SECRET)
    assert len(state.requests) == 1


def test_models_test_real_timeout_is_single_request_and_exit_2(
    tmp_path: Path,
    provider_stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, base = provider_stub
    config = _write_config(
        tmp_path,
        {
            "deepseek": {
                "api_key": SECRET,
                "model": "deepseek-chat",
                "base_url": f"{base}/slow",
                "timeout": 0.05,
            }
        },
    )
    started = time.monotonic()
    code = cli.main(
        ["models", "test", "--kind", "deepseek", "--model-config-file", str(config), "--json"]
    )
    elapsed = time.monotonic() - started
    captured = capsys.readouterr()
    assert code == 2
    assert json.loads(captured.out)["status"] == "timeout"
    assert elapsed < 2.0
    assert len(state.requests) == 1  # no automatic retry
    _assert_no_secret(captured.out + captured.err, SECRET)


def test_models_test_source_precedence_explicit_over_env_over_stdin(
    tmp_path: Path,
    provider_stub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, base = provider_stub
    explicit = _write_config(
        tmp_path,
        {
            "deepseek": {
                "api_key": SECRET,
                "model": "deepseek-chat",
                "base_url": f"{base}/connected",
            }
        },
        name="explicit.json",
    )
    env_file = _write_config(
        tmp_path,
        {
            "deepseek": {
                "api_key": ENV_SECRET,
                "model": "deepseek-chat",
                "base_url": f"{base}/connected",
            }
        },
        name="env.json",
    )
    stdin_payload = json.dumps(
        {
            "deepseek": {
                "api_key": STDIN_SECRET,
                "model": "deepseek-chat",
                "base_url": f"{base}/connected",
            }
        }
    )
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_FILE", str(env_file))
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin_payload))

    # Explicit wins over env and stdin.
    code = cli.main(
        [
            "models",
            "test",
            "--kind",
            "deepseek",
            "--model-config-file",
            str(explicit),
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert state.requests[-1]["authorization"] == f"Bearer {SECRET}"
    _assert_no_secret(captured.out + captured.err, SECRET, ENV_SECRET, STDIN_SECRET)

    # Env wins over stdin.
    code = cli.main(["models", "test", "--kind", "deepseek", "--json"])
    captured = capsys.readouterr()
    assert code == 0
    assert state.requests[-1]["authorization"] == f"Bearer {ENV_SECRET}"
    _assert_no_secret(captured.out + captured.err, SECRET, ENV_SECRET, STDIN_SECRET)

    # Without file/env, stdin is read.
    monkeypatch.delenv("TAPJURY_MODEL_CONFIG_FILE", raising=False)
    code = cli.main(["models", "test", "--kind", "deepseek", "--json"])
    captured = capsys.readouterr()
    assert code == 0
    assert state.requests[-1]["authorization"] == f"Bearer {STDIN_SECRET}"
    _assert_no_secret(captured.out + captured.err, SECRET, ENV_SECRET, STDIN_SECRET)

    # Explicit "-" forces stdin even when env exists.
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_FILE", str(env_file))
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin_payload))
    code = cli.main(
        ["models", "test", "--kind", "deepseek", "--model-config-file", "-", "--json"]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert state.requests[-1]["authorization"] == f"Bearer {STDIN_SECRET}"
    _assert_no_secret(captured.out + captured.err, SECRET, ENV_SECRET, STDIN_SECRET)


def test_models_test_env_missing_or_bad_permissions_rejected_exit_3(
    tmp_path: Path,
    provider_stub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, base = provider_stub
    missing = tmp_path / "missing.json"
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_FILE", str(missing))
    code = cli.main(["models", "test", "--kind", "deepseek", "--json"])
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert "不存在" in captured.err and "TAPJURY_MODEL_CONFIG_FILE" in captured.err
    assert state.requests == []

    wide = _write_config(
        tmp_path,
        {
            "deepseek": {
                "api_key": SECRET,
                "model": "deepseek-chat",
                "base_url": f"{base}/connected",
            }
        },
        mode=0o644,
        name="wide.json",
    )
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_FILE", str(wide))
    code = cli.main(["models", "test", "--kind", "deepseek", "--json"])
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert "权限过宽" in captured.err and "0600" in captured.err
    _assert_no_secret(captured.out + captured.err, SECRET)
    assert state.requests == []


# ---------------------------------------------------------------------------
# File validation shared by models test and run/retest
# ---------------------------------------------------------------------------

def test_model_config_file_rejects_missing_permissions_and_invalid_json(
    tmp_path: Path,
    provider_stub,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    state, _base = provider_stub

    missing = tmp_path / "nope.json"
    code = cli.main(
        ["models", "test", "--kind", "deepseek", "--model-config-file", str(missing), "--json"]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert "不存在" in captured.err

    wide = _write_config(tmp_path, {"api_key": SECRET}, mode=0o644, name="wide.json")
    code = cli.main(
        ["models", "test", "--kind", "deepseek", "--model-config-file", str(wide), "--json"]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert "权限过宽" in captured.err and "0600" in captured.err
    _assert_no_secret(captured.out + captured.err + caplog.text, SECRET)

    group_readable = _write_config(tmp_path, {"api_key": SECRET}, mode=0o640, name="group.json")
    code = cli.main(
        [
            "models",
            "test",
            "--kind",
            "deepseek",
            "--model-config-file",
            str(group_readable),
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 3 and "权限过宽" in captured.err
    _assert_no_secret(captured.out + captured.err + caplog.text, SECRET)

    broken = _write_config(
        tmp_path, None, mode=0o600, name="broken.json", raw=f'{{"api_key": "{BROKEN_SECRET}"'
    )
    code = cli.main(
        ["models", "test", "--kind", "deepseek", "--model-config-file", str(broken), "--json"]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert "不是有效 JSON" in captured.err
    _assert_no_secret(captured.out + captured.err + caplog.text, BROKEN_SECRET)

    list_doc = _write_config(tmp_path, [1, 2], name="list.json")
    code = cli.main(
        ["models", "test", "--kind", "deepseek", "--model-config-file", str(list_doc), "--json"]
    )
    captured = capsys.readouterr()
    assert code == 3 and "必须是 JSON 对象" in captured.err

    mismatch = _write_config(
        tmp_path,
        {"deepseek": {"provider": "jev", "api_key": SECRET, "model": "deepseek-chat"}},
        name="mismatch.json",
    )
    code = cli.main(
        ["models", "test", "--kind", "deepseek", "--model-config-file", str(mismatch), "--json"]
    )
    captured = capsys.readouterr()
    assert code == 3 and "provider 不一致" in captured.err
    _assert_no_secret(captured.out + captured.err + caplog.text, SECRET)

    nested_bad = _write_config(
        tmp_path, {"deepseek": SECRET}, name="nested-bad.json"
    )
    code = cli.main(
        [
            "models",
            "test",
            "--kind",
            "deepseek",
            "--model-config-file",
            str(nested_bad),
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 3 and "必须是 JSON 对象" in captured.err
    _assert_no_secret(captured.out + captured.err + caplog.text, SECRET)

    assert state.requests == []


# ---------------------------------------------------------------------------
# run / retest non-live injection
# ---------------------------------------------------------------------------

def test_run_non_live_injects_model_config_and_keeps_secret_out_of_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    config = _write_config(
        tmp_path,
        {
            "deepseek": {
                "api_key": SECRET,
                "model": "deepseek-reasoner",
                "base_url": "http://127.0.0.1:9/anthropic",
                "timeout": 12,
            },
            "jev": None,
        },
        name="run.json",
    )
    runs_dir = tmp_path / "runs"

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-cfg",
            "--model-config-file",
            str(config),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    model_config = harness.calls[0]["kwargs"]["model_config"]
    assert model_config.provider == "deepseek"
    assert model_config.model == "deepseek-reasoner"
    assert model_config.api_key == SECRET
    assert model_config.base_url == "http://127.0.0.1:9/anthropic"
    assert model_config.timeout == 12
    _assert_no_secret(captured.out + captured.err + caplog.text, SECRET)
    run_dir = runs_dir / "r-cfg"
    for path in run_dir.rglob("*"):
        if path.is_file():
            _assert_no_secret(path.read_text(encoding="utf-8", errors="replace"), SECRET)
    # Caller-provided file is left untouched (CLI does not delete it).
    assert config.is_file() and (config.stat().st_mode & 0o777) == 0o600
    # No model-config staging files were created next to the run directory.
    assert sorted(p.name for p in runs_dir.iterdir() if p.is_dir()) == ["r-cfg"]
    assert not (runs_dir / "secrets").exists()

    # Without a config file the existing behavior is unchanged (no model_config kwarg).
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-no-cfg",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert "model_config" not in harness.calls[-1]["kwargs"]

    # Flat ModelConfig fields are accepted too.
    flat = _write_config(
        tmp_path,
        {"api_key": SECRET_2, "model": "deepseek-chat"},
        name="flat-run.json",
    )
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-flat",
            "--model-config-file",
            str(flat),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    flat_config = harness.calls[-1]["kwargs"]["model_config"]
    assert flat_config.api_key == SECRET_2
    assert flat_config.model == "deepseek-chat"
    _assert_no_secret(captured.out + captured.err, SECRET_2)


def test_retest_non_live_injects_model_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    runs_dir = tmp_path / "runs"
    assert (
        cli.main(
            [
                "run",
                "--plan",
                str(plan),
                "--runs-dir",
                str(runs_dir),
                "--run-id",
                "r-orig",
            ]
        )
        == 0
    )
    capsys.readouterr()
    config = _write_config(
        tmp_path,
        {"deepseek": {"api_key": SECRET, "model": "deepseek-chat"}},
        name="retest.json",
    )
    code = cli.main(
        [
            "retest",
            "--run",
            str(runs_dir / "r-orig"),
            "--case",
            "N-01",
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-retest",
            "--model-config-file",
            str(config),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    model_config = harness.calls[-1]["kwargs"]["model_config"]
    assert model_config.api_key == SECRET
    assert model_config.model == "deepseek-chat"
    _assert_no_secret(captured.out + captured.err, SECRET)


# ---------------------------------------------------------------------------
# T-035-fix: non-live run/retest forward Jev model config to run_plan
# ---------------------------------------------------------------------------

def _both_provider_config() -> dict[str, Any]:
    return {
        "deepseek": {
            "api_key": SECRET,
            "model": "deepseek-reasoner",
            "base_url": "http://127.0.0.1:9/anthropic",
            "timeout": 12,
        },
        "jev": {
            "api_key": JEV_SECRET,
            "model": "jev-latest",
            "endpoint": "http://127.0.0.1:9/v1/systemone",
            "timeout": 9,
        },
    }


def _assert_jev_wrapper(passed: Any) -> None:
    assert isinstance(passed, dict)
    assert set(passed) == {"deepseek", "jev"}
    deepseek_cfg = passed["deepseek"]
    jev_cfg = passed["jev"]
    assert isinstance(deepseek_cfg, ModelConfig)
    assert deepseek_cfg.provider == "deepseek"
    assert deepseek_cfg.model == "deepseek-reasoner"
    assert deepseek_cfg.api_key == SECRET
    assert deepseek_cfg.base_url == "http://127.0.0.1:9/anthropic"
    assert deepseek_cfg.timeout == 12
    assert isinstance(jev_cfg, ModelConfig)
    assert jev_cfg.provider == "jev"
    assert jev_cfg.model == "jev-latest"
    assert jev_cfg.api_key == JEV_SECRET
    assert jev_cfg.endpoint == "http://127.0.0.1:9/v1/systemone"
    assert jev_cfg.timeout == 9


def _assert_no_secret_in_run_dir(run_dir: Path, *secrets: str) -> None:
    for path in run_dir.rglob("*"):
        if path.is_file():
            _assert_no_secret(
                path.read_text(encoding="utf-8", errors="replace"), *secrets
            )


def test_run_non_live_forwards_jev_model_config_to_run_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    selectors = _install_fake_jev_selector(monkeypatch)
    config = _write_config(tmp_path, _both_provider_config(), name="run-both.json")
    runs_dir = tmp_path / "runs"

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-jev",
            "--model-config-file",
            str(config),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    passed = harness.calls[0]["kwargs"]["model_config"]
    _assert_jev_wrapper(passed)
    assert len(selectors) == 1
    assert selectors[0].calls == 1
    assert selectors[0].config.api_key == JEV_SECRET
    assert selectors[0].config.endpoint == "http://127.0.0.1:9/v1/systemone"
    assert selectors[0].config.model == "jev-latest"
    assert callable(selectors[0].text_provider)
    run_dir = runs_dir / "r-jev"
    run_meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert run_meta["model_mode"] == "deepseek+jev"
    _assert_no_secret(captured.out + captured.err + caplog.text, SECRET, JEV_SECRET)
    _assert_no_secret_in_run_dir(run_dir, SECRET, JEV_SECRET)
    assert config.is_file() and (config.stat().st_mode & 0o777) == 0o600


def test_non_live_ephemeral_env_forwards_jev_and_deletes_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    selectors = _install_fake_jev_selector(monkeypatch)
    runs_dir = tmp_path / "runs"

    # Server-spawned child path for `run`.
    env_run = _write_config(
        tmp_path, _both_provider_config(), name="server-run-both.json"
    )
    _set_ephemeral_env(monkeypatch, env_run)
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-server-jev",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    _assert_jev_wrapper(harness.calls[-1]["kwargs"]["model_config"])
    assert len(selectors) == 1
    assert selectors[0].config.api_key == JEV_SECRET
    assert not env_run.exists()
    run_meta = json.loads(
        (runs_dir / "r-server-jev" / "run.json").read_text(encoding="utf-8")
    )
    assert run_meta["model_mode"] == "deepseek+jev"
    _assert_no_secret(captured.out + captured.err, SECRET, JEV_SECRET)
    _assert_no_secret_in_run_dir(runs_dir / "r-server-jev", SECRET, JEV_SECRET)

    # Same server-spawned child path for `retest`.
    env_retest = _write_config(
        tmp_path, _both_provider_config(), name="server-retest-both.json"
    )
    _set_ephemeral_env(monkeypatch, env_retest)
    code = cli.main(
        [
            "retest",
            "--run",
            str(runs_dir / "r-server-jev"),
            "--case",
            "N-01",
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-server-jev-retest",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    _assert_jev_wrapper(harness.calls[-1]["kwargs"]["model_config"])
    assert len(selectors) == 2
    assert selectors[1].config.api_key == JEV_SECRET
    assert not env_retest.exists()
    retest_meta = json.loads(
        (runs_dir / "r-server-jev-retest" / "run.json").read_text(encoding="utf-8")
    )
    assert retest_meta["model_mode"] == "deepseek+jev"
    _assert_no_secret(captured.out + captured.err, SECRET, JEV_SECRET)
    _assert_no_secret_in_run_dir(
        runs_dir / "r-server-jev-retest", SECRET, JEV_SECRET
    )


def test_retest_non_live_forwards_jev_model_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    selectors = _install_fake_jev_selector(monkeypatch)
    runs_dir = tmp_path / "runs"
    assert (
        cli.main(
            [
                "run",
                "--plan",
                str(plan),
                "--runs-dir",
                str(runs_dir),
                "--run-id",
                "r-orig",
            ]
        )
        == 0
    )
    capsys.readouterr()
    config = _write_config(
        tmp_path, _both_provider_config(), name="retest-both.json"
    )

    code = cli.main(
        [
            "retest",
            "--run",
            str(runs_dir / "r-orig"),
            "--case",
            "N-01",
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-retest-jev",
            "--model-config-file",
            str(config),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    passed = harness.calls[-1]["kwargs"]["model_config"]
    _assert_jev_wrapper(passed)
    assert len(selectors) == 1
    assert selectors[0].config.api_key == JEV_SECRET
    run_meta = json.loads(
        (runs_dir / "r-retest-jev" / "run.json").read_text(encoding="utf-8")
    )
    assert run_meta["model_mode"] == "deepseek+jev"
    _assert_no_secret(captured.out + captured.err, SECRET, JEV_SECRET)
    _assert_no_secret_in_run_dir(runs_dir / "r-retest-jev", SECRET, JEV_SECRET)


@pytest.mark.parametrize("shape", ["wrapper", "flat"])
def test_jev_only_model_config_rejected_exit_3(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    shape: str,
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    selectors = _install_fake_jev_selector(monkeypatch)
    runs_dir = tmp_path / "runs"
    jev_entry = {
        "api_key": JEV_SECRET,
        "model": "jev-latest",
        "endpoint": "http://127.0.0.1:9/v1/systemone",
    }
    payload: dict[str, Any]
    if shape == "wrapper":
        payload = {"jev": jev_entry}
    else:
        payload = {"provider": "jev", **jev_entry}
    only_jev = _write_config(
        tmp_path, payload, name=f"only-jev-{shape}.json"
    )

    # Non-live run rejects jev-only before calling run_plan.
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-only-jev",
            "--model-config-file",
            str(only_jev),
        ]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert "缺少 deepseek" in captured.err
    assert "Jev" in captured.err
    assert harness.calls == []
    assert selectors == []
    assert not (runs_dir / "r-only-jev").exists()
    _assert_no_secret(captured.out + captured.err, JEV_SECRET)

    # Non-live retest rejects jev-only before calling run_plan as well.
    assert (
        cli.main(
            [
                "run",
                "--plan",
                str(plan),
                "--runs-dir",
                str(runs_dir),
                "--run-id",
                "r-orig",
            ]
        )
        == 0
    )
    capsys.readouterr()
    calls_before = len(harness.calls)
    code = cli.main(
        [
            "retest",
            "--run",
            str(runs_dir / "r-orig"),
            "--case",
            "N-01",
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-retest-only-jev",
            "--model-config-file",
            str(only_jev),
        ]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert "缺少 deepseek" in captured.err
    assert "Jev" in captured.err
    assert len(harness.calls) == calls_before
    assert not (runs_dir / "r-retest-only-jev").exists()
    _assert_no_secret(captured.out + captured.err, JEV_SECRET)


@pytest.mark.parametrize("jev_marker", ["absent", "null", "empty"], ids=["no-jev-key", "jev-null", "jev-empty"])
def test_non_live_without_jev_keeps_single_deepseek_model_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    jev_marker: str,
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    selectors = _install_fake_jev_selector(monkeypatch)
    runs_dir = tmp_path / "runs"
    deepseek = {"api_key": SECRET, "model": "deepseek-chat"}
    payload: dict[str, Any] = {"deepseek": deepseek}
    if jev_marker == "null":
        payload["jev"] = None
    elif jev_marker == "empty":
        payload["jev"] = {}
    config = _write_config(
        tmp_path, payload, name=f"deepseek-only-{jev_marker}.json"
    )

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            f"r-ds-{jev_marker}",
            "--model-config-file",
            str(config),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    passed = harness.calls[-1]["kwargs"]["model_config"]
    assert isinstance(passed, ModelConfig)
    assert passed.provider == "deepseek"
    assert passed.model == "deepseek-chat"
    assert passed.api_key == SECRET
    assert selectors == []
    run_meta = json.loads(
        (runs_dir / f"r-ds-{jev_marker}" / "run.json").read_text(encoding="utf-8")
    )
    assert run_meta["model_mode"] == "deepseek"
    _assert_no_secret(captured.out + captured.err, SECRET)

    # No config at all still omits the model_config kwarg entirely.
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            f"r-none-{jev_marker}",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert "model_config" not in harness.calls[-1]["kwargs"]
    assert selectors == []


def test_run_error_message_redacts_loaded_secret(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    config = _write_config(
        tmp_path,
        {"deepseek": {"api_key": SECRET, "model": "deepseek-chat"}},
        name="boom.json",
    )

    def exploding(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(f"upstream rejected {SECRET}")

    monkeypatch.setattr(cli, "_call_run_plan", exploding)
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(tmp_path / "runs"),
            "--model-config-file",
            str(config),
        ]
    )
    captured = capsys.readouterr()
    assert code == 4
    _assert_no_secret(captured.out + captured.err, SECRET)
    assert "[redacted-secret]" in captured.err


@pytest.mark.parametrize(
    ("make_config", "needle"),
    [
        ("missing", "不存在"),
        ("wide", "权限过宽"),
        ("invalid", "不是有效 JSON"),
        ("no_deepseek", "缺少 deepseek"),
    ],
)
def test_run_and_live_retest_reject_bad_model_config_before_runner_or_service(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    live_stub,
    make_config: str,
    needle: str,
) -> None:
    state, _base, runs_dir = live_stub
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    _install_fake_reports(monkeypatch)
    if make_config == "missing":
        path = tmp_path / "missing.json"
    elif make_config == "wide":
        path = _write_config(
            tmp_path,
            {"deepseek": {"api_key": SECRET, "model": "deepseek-chat"}},
            mode=0o644,
            name="wide.json",
        )
    elif make_config == "invalid":
        path = _write_config(
            tmp_path, None, raw=f'{{"api_key": "{BROKEN_SECRET}"', name="bad.json"
        )
    else:
        path = _write_config(
            tmp_path,
            {"jev": {"api_key": JEV_SECRET, "model": "jev-latest", "endpoint": "http://127.0.0.1:9/jev"}},
            name="only-jev.json",
        )

    # Non-live run rejects before run_plan.
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--model-config-file",
            str(path),
        ]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert needle in captured.err
    assert harness.calls == []
    _assert_no_secret(captured.out + captured.err, SECRET, BROKEN_SECRET, JEV_SECRET)

    # Live run rejects before contacting the service (no /api/health).
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--model-config-file",
            str(path),
        ]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert needle in captured.err
    assert state.health_calls == 0
    assert state.plan_requests == []
    _assert_no_secret(captured.out + captured.err, SECRET, BROKEN_SECRET, JEV_SECRET)


def test_env_model_config_file_used_and_explicit_flag_takes_priority(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    runs_dir = tmp_path / "runs"
    env_file = _write_config(
        tmp_path,
        {"deepseek": {"api_key": ENV_SECRET, "model": "deepseek-chat"}},
        name="env.json",
    )
    explicit = _write_config(
        tmp_path,
        {"deepseek": {"api_key": SECRET, "model": "deepseek-reasoner"}},
        name="explicit.json",
    )
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_FILE", str(env_file))

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-env",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert harness.calls[-1]["kwargs"]["model_config"].api_key == ENV_SECRET
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-explicit",
            "--model-config-file",
            str(explicit),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    cfg = harness.calls[-1]["kwargs"]["model_config"]
    assert cfg.api_key == SECRET and cfg.model == "deepseek-reasoner"
    _assert_no_secret(captured.out + captured.err, SECRET, ENV_SECRET)

    # A broken env path is ignored when the explicit flag is valid (explicit wins).
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_FILE", str(tmp_path / "missing.json"))
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-explicit-2",
            "--model-config-file",
            str(explicit),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    _assert_no_secret(captured.out + captured.err, SECRET, ENV_SECRET)

    # When the env path itself is too permissive, run rejects with exit 3.
    wide = _write_config(
        tmp_path,
        {"deepseek": {"api_key": ENV_SECRET, "model": "deepseek-chat"}},
        mode=0o644,
        name="wide-env.json",
    )
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_FILE", str(wide))
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-env-wide",
        ]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert "权限过宽" in captured.err
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)


# ---------------------------------------------------------------------------
# run / retest --live forwarding
# ---------------------------------------------------------------------------

def _live_config_payload(base_url: str = "http://127.0.0.1:9/anthropic") -> dict[str, Any]:
    return {
        "deepseek": {
            "api_key": SECRET,
            "model": "deepseek-chat",
            "base_url": base_url,
        }
    }


def test_run_live_forwards_model_config_to_api_runs_and_redacts_everywhere(
    tmp_path: Path,
    live_stub,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    state, base, runs_dir = live_stub
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    config_dir = tmp_path / "cfg"
    config = _write_config(config_dir, _live_config_payload(), name="live.json")

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--model-config-file",
            str(config),
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    plan_doc = json.loads(plan.read_text(encoding="utf-8"))
    assert state.plan_requests == [
        {
            "plan": plan_doc,
            "max_steps": 20,
            "model_config": {
                "deepseek": {
                    "api_key": SECRET,
                    "model": "deepseek-chat",
                    "base_url": "http://127.0.0.1:9/anthropic",
                },
                "jev": None,
            },
        }
    ]
    _assert_no_secret(captured.out + captured.err + caplog.text, SECRET)
    # No secret in any request path/query.
    for entry in state.request_paths:
        _assert_no_secret(entry, SECRET)
    # No secret in run artifacts or output summary.
    for path in runs_dir.rglob("*"):
        if path.is_file():
            _assert_no_secret(path.read_text(encoding="utf-8", errors="replace"), SECRET)
    # The caller-owned config file stays intact; no CLI staging files exist.
    assert config.is_file() and sorted(p.name for p in config_dir.iterdir()) == ["live.json"]
    assert not (runs_dir.parent / "secrets").exists()


def test_run_live_forwards_optional_jev_and_retest_live_forwards_model_config(
    tmp_path: Path,
    live_stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base, runs_dir = live_stub
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    config = _write_config(
        tmp_path,
        {
            "deepseek": {
                "api_key": SECRET,
                "model": "deepseek-reasoner",
                "base_url": "http://127.0.0.1:9/anthropic",
            },
            "jev": {
                "api_key": JEV_SECRET,
                "model": "jev-latest",
                "endpoint": "http://127.0.0.1:9/jev",
            },
        },
        name="both.json",
    )
    expected_mc = {
        "deepseek": {
            "api_key": SECRET,
            "model": "deepseek-reasoner",
            "base_url": "http://127.0.0.1:9/anthropic",
        },
        "jev": {
            "api_key": JEV_SECRET,
            "model": "jev-latest",
            "endpoint": "http://127.0.0.1:9/jev",
        },
    }

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--model-config-file",
            str(config),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert state.plan_requests[-1]["model_config"] == expected_mc
    _assert_no_secret(captured.out + captured.err, SECRET, JEV_SECRET)

    # retest --live sends the same model_config shape to /api/runs/<id>/retest.
    original_dir = runs_dir / "r-orig"
    original_dir.mkdir(parents=True, exist_ok=True)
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
            "--model-config-file",
            str(config),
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
                "max_steps": 20,
                "model_config": expected_mc,
            },
        )
    ]
    _assert_no_secret(captured.out + captured.err, SECRET, JEV_SECRET)


def test_live_model_config_env_and_explicit_priority(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    live_stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base, runs_dir = live_stub
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    env_file = _write_config(
        tmp_path,
        {"deepseek": {"api_key": ENV_SECRET, "model": "deepseek-chat"}},
        name="env-live.json",
    )
    explicit = _write_config(
        tmp_path,
        {"deepseek": {"api_key": SECRET, "model": "deepseek-chat"}},
        name="explicit-live.json",
    )
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_FILE", str(env_file))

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
    assert code == 0, captured.err
    mc = state.plan_requests[-1]["model_config"]
    assert mc == {"deepseek": {"api_key": ENV_SECRET, "model": "deepseek-chat"}, "jev": None}
    _assert_no_secret(captured.out + captured.err, ENV_SECRET, SECRET)

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--model-config-file",
            str(explicit),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    mc = state.plan_requests[-1]["model_config"]
    assert mc == {"deepseek": {"api_key": SECRET, "model": "deepseek-chat"}, "jev": None}
    assert ENV_SECRET not in json.dumps(mc)
    _assert_no_secret(captured.out + captured.err, ENV_SECRET, SECRET)


def test_live_server_error_echoing_secret_is_redacted(
    tmp_path: Path,
    live_stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base, runs_dir = live_stub
    state.create_status = 400
    state.create_body = {"error": f"bad model config {SECRET}", "code": "invalid_model_config"}
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    config = _write_config(tmp_path, _live_config_payload(), name="live-err.json")
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--model-config-file",
            str(config),
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out == ""
    assert "invalid_model_config" in captured.err
    _assert_no_secret(captured.out + captured.err, SECRET)
    assert "[redacted-secret]" in captured.err


def test_live_without_model_config_keeps_existing_request_body(
    tmp_path: Path,
    live_stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base, runs_dir = live_stub
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--live", "--json"]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert set(state.plan_requests[-1]) == {"plan", "max_steps"}
    assert "model_config" not in state.plan_requests[-1]


def test_model_config_staging_cleanup_leaves_no_secret_temp_or_run_artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    live_stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CLI stages no credential files: nothing left in temp or run artifacts."""
    import tempfile

    state, _base, runs_dir = live_stub
    staging_dir = tmp_path / "cli-temp"
    staging_dir.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(staging_dir))
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    config_dir = tmp_path / "configs"
    config = _write_config(
        config_dir,
        {"deepseek": {"api_key": SECRET, "model": "deepseek-chat"}},
        name="cleanup.json",
    )

    # Non-live run (fake runner + fake reports) and live run both use the file.
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(tmp_path / "nonlive-runs"),
            "--run-id",
            "r-clean",
            "--model-config-file",
            str(config),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    _assert_no_secret(captured.out + captured.err, SECRET)

    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--live",
            "--model-config-file",
            str(config),
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    _assert_no_secret(captured.out + captured.err, SECRET)
    assert state.plan_requests[-1]["model_config"]["deepseek"]["api_key"] == SECRET

    # No CLI-created temp files at all, and no run artifact contains the key.
    assert list(staging_dir.rglob("*")) == []
    for roots in (tmp_path / "nonlive-runs", runs_dir):
        for path in roots.rglob("*"):
            if path.is_file():
                _assert_no_secret(
                    path.read_text(encoding="utf-8", errors="replace"), SECRET
                )
    # The caller's 0600 config remains untouched; CLI stages nothing else.
    assert config.is_file() and (config.stat().st_mode & 0o777) == 0o600
    assert sorted(p.name for p in config_dir.iterdir()) == ["cleanup.json"]
    assert not (runs_dir.parent / "secrets").exists()


# ---------------------------------------------------------------------------
# T-028-fix: server-issued ephemeral model config cleanup
# ---------------------------------------------------------------------------

def _set_ephemeral_env(
    monkeypatch: pytest.MonkeyPatch,
    path: Path,
    *,
    ephemeral: str | None = "1",
) -> None:
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_FILE", str(path))
    if ephemeral is None:
        monkeypatch.delenv("TAPJURY_MODEL_CONFIG_EPHEMERAL", raising=False)
    else:
        monkeypatch.setenv("TAPJURY_MODEL_CONFIG_EPHEMERAL", ephemeral)


def _ephemeral_config(tmp_path: Path, *, name: str, base_url: str | None = None) -> Path:
    deepseek: dict[str, Any] = {"api_key": ENV_SECRET, "model": "deepseek-chat"}
    if base_url is not None:
        deepseek["base_url"] = base_url
    return _write_config(tmp_path, {"deepseek": deepseek}, name=name)


def test_ephemeral_env_config_deleted_after_successful_run_and_retest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    runs_dir = tmp_path / "runs"

    env_file = _ephemeral_config(tmp_path, name="ephemeral-run.json")
    _set_ephemeral_env(monkeypatch, env_file)
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-ephemeral",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert harness.calls[-1]["kwargs"]["model_config"].api_key == ENV_SECRET
    assert not env_file.exists()
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)

    env_retest = _ephemeral_config(tmp_path, name="ephemeral-retest.json")
    _set_ephemeral_env(monkeypatch, env_retest)
    code = cli.main(
        [
            "retest",
            "--run",
            str(runs_dir / "r-ephemeral"),
            "--case",
            "N-01",
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-ephemeral-retest",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert harness.calls[-1]["kwargs"]["model_config"].api_key == ENV_SECRET
    assert not env_retest.exists()
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)


def test_ephemeral_env_config_deleted_on_exit_codes_1_2_3(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    _install_fake_reports(monkeypatch)
    runs_dir = tmp_path / "runs"

    failure_cases = [
        ("exit-1", scripted_llm(judge=fail_judge), 1, "r-eph-1"),
        ("exit-2", scripted_llm(judge=blocked_judge), 2, "r-eph-2"),
    ]
    for name, llm, expected_code, run_id in failure_cases:
        harness.use(llm=llm)
        env_file = _ephemeral_config(tmp_path, name=f"{name}.json")
        _set_ephemeral_env(monkeypatch, env_file)
        code = cli.main(
            [
                "run",
                "--plan",
                str(plan),
                "--runs-dir",
                str(runs_dir),
                "--run-id",
                run_id,
            ]
        )
        captured = capsys.readouterr()
        assert code == expected_code, (name, captured.err)
        assert not env_file.exists(), name
        _assert_no_secret(captured.out + captured.err, ENV_SECRET)

    # Exit 3: config file parses but lacks deepseek (CLI error path).
    bad_env = _write_config(
        tmp_path,
        {
            "jev": {
                "api_key": JEV_SECRET,
                "model": "jev-latest",
                "endpoint": "http://127.0.0.1:9/jev",
            }
        },
        name="exit-3.json",
    )
    _set_ephemeral_env(monkeypatch, bad_env)
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-eph-3",
        ]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert "缺少 deepseek" in captured.err
    assert not bad_env.exists()
    _assert_no_secret(captured.out + captured.err, JEV_SECRET)


def test_retest_ephemeral_env_config_deleted_on_failure_exit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    runs_dir = tmp_path / "runs"
    assert (
        cli.main(
            [
                "run",
                "--plan",
                str(plan),
                "--runs-dir",
                str(runs_dir),
                "--run-id",
                "r-orig",
            ]
        )
        == 0
    )
    capsys.readouterr()

    harness.use(llm=scripted_llm(judge=fail_judge))
    env_file = _ephemeral_config(tmp_path, name="retest-fail.json")
    _set_ephemeral_env(monkeypatch, env_file)
    code = cli.main(
        [
            "retest",
            "--run",
            str(runs_dir / "r-orig"),
            "--case",
            "N-01",
            "--target-version",
            "C",
            "--runs-dir",
            str(runs_dir),
            "--run-id",
            "r-retest-fail",
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 1, captured.err
    assert not env_file.exists()
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)
    assert isinstance(json.loads(captured.out), dict)


def test_ephemeral_env_config_deleted_on_exit_4_and_interrupts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    runs_dir = tmp_path / "runs"
    _install_fake_reports(monkeypatch)

    def exploding(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("runner exploded")

    monkeypatch.setattr(cli, "_call_run_plan", exploding)
    env_file = _ephemeral_config(tmp_path, name="exit-4.json")
    _set_ephemeral_env(monkeypatch, env_file)
    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--run-id", "r-e4"]
    )
    captured = capsys.readouterr()
    assert code == 4
    assert not env_file.exists()
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)

    def interrupted(*args: Any, **kwargs: Any) -> Any:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_call_run_plan", interrupted)
    env_kb = _ephemeral_config(tmp_path, name="interrupt-run.json")
    _set_ephemeral_env(monkeypatch, env_kb)
    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--run-id", "r-kb"]
    )
    captured = capsys.readouterr()
    assert code == 4
    assert not env_kb.exists()
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)

    # KeyboardInterrupt escaping a handler reaches main's KeyboardInterrupt path.
    import tapjury.core.models as models_module

    def interrupted_connection(kind: str, config: dict[str, Any]) -> dict[str, Any]:
        raise KeyboardInterrupt

    monkeypatch.setattr(models_module, "test_connection", interrupted_connection)
    env_models_kb = _ephemeral_config(tmp_path, name="interrupt-models.json")
    _set_ephemeral_env(monkeypatch, env_models_kb)
    code = cli.main(["models", "test", "--kind", "deepseek", "--json"])
    captured = capsys.readouterr()
    assert code == 4
    assert not env_models_kb.exists()
    assert captured.out == ""
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)


def test_live_ephemeral_env_config_deleted_after_run_retest_and_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    live_stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, _base, runs_dir = live_stub
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    live_base_url = "http://127.0.0.1:9/anthropic"

    env_run = _ephemeral_config(
        tmp_path, name="ephemeral-live-run.json", base_url=live_base_url
    )
    _set_ephemeral_env(monkeypatch, env_run)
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
    assert code == 0, captured.err
    assert not env_run.exists()
    sent = state.plan_requests[-1]["model_config"]
    assert sent["deepseek"]["api_key"] == ENV_SECRET
    assert sent["deepseek"]["model"] == "deepseek-chat"
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)
    for entry in state.request_paths:
        _assert_no_secret(entry, ENV_SECRET)

    original_dir = runs_dir / "r-orig"
    original_dir.mkdir(parents=True, exist_ok=True)
    env_retest = _ephemeral_config(
        tmp_path, name="ephemeral-live-retest.json", base_url=live_base_url
    )
    _set_ephemeral_env(monkeypatch, env_retest)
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
    assert code == 0, captured.err
    assert not env_retest.exists()
    retest_body = state.retest_requests[-1][1]
    assert retest_body["model_config"]["deepseek"]["api_key"] == ENV_SECRET
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)

    # Live request failure (exit 3) still cleans up the ephemeral file.
    state.create_status = 400
    state.create_body = {"error": "bad model config", "code": "invalid_model_config"}
    env_err = _ephemeral_config(
        tmp_path, name="ephemeral-live-err.json", base_url=live_base_url
    )
    _set_ephemeral_env(monkeypatch, env_err)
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
    assert not env_err.exists()
    assert captured.out == ""
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)


def test_models_test_ephemeral_env_deleted_on_success_and_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider_stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, base = provider_stub

    env_ok = _ephemeral_config(
        tmp_path, name="models-ok.json", base_url=f"{base}/connected"
    )
    _set_ephemeral_env(monkeypatch, env_ok)
    code = cli.main(["models", "test", "--kind", "deepseek", "--json"])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert state.requests[-1]["authorization"] == f"Bearer {ENV_SECRET}"
    assert not env_ok.exists()
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)

    env_auth = _write_config(
        tmp_path,
        {
            "deepseek": {
                "api_key": SECRET_2,
                "model": "deepseek-chat",
                "base_url": f"{base}/auth",
            }
        },
        name="models-auth.json",
    )
    _set_ephemeral_env(monkeypatch, env_auth)
    code = cli.main(["models", "test", "--kind", "deepseek", "--json"])
    captured = capsys.readouterr()
    assert code == 2
    assert not env_auth.exists()
    _assert_no_secret(captured.out + captured.err, SECRET_2)

    env_missing_cfg = _write_config(
        tmp_path,
        {
            "jev": {
                "api_key": JEV_SECRET,
                "model": "jev-latest",
                "endpoint": f"{base}/okjev",
            }
        },
        name="models-missing.json",
    )
    _set_ephemeral_env(monkeypatch, env_missing_cfg)
    code = cli.main(["models", "test", "--kind", "deepseek", "--json"])
    captured = capsys.readouterr()
    assert code == 3
    assert not env_missing_cfg.exists()
    _assert_no_secret(captured.out + captured.err, JEV_SECRET)


def test_explicit_model_config_file_kept_and_env_not_deleted_even_with_ephemeral(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider_stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, base = provider_stub
    env_file = _write_config(
        tmp_path,
        {
            "deepseek": {
                "api_key": ENV_SECRET,
                "model": "deepseek-chat",
                "base_url": f"{base}/connected",
            }
        },
        name="env-ephemeral.json",
    )
    explicit = _write_config(
        tmp_path,
        {
            "deepseek": {
                "api_key": SECRET,
                "model": "deepseek-chat",
                "base_url": f"{base}/connected",
            }
        },
        name="explicit.json",
    )
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_FILE", str(env_file))
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_EPHEMERAL", "1")

    code = cli.main(
        [
            "models",
            "test",
            "--kind",
            "deepseek",
            "--model-config-file",
            str(explicit),
            "--json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert state.requests[-1]["authorization"] == f"Bearer {SECRET}"
    assert explicit.is_file() and env_file.is_file()
    _assert_no_secret(captured.out + captured.err, SECRET, ENV_SECRET)

    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(tmp_path / "runs"),
            "--run-id",
            "r-explicit-ephemeral",
            "--model-config-file",
            str(explicit),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert explicit.is_file() and env_file.is_file()
    assert harness.calls[-1]["kwargs"]["model_config"].api_key == SECRET
    _assert_no_secret(captured.out + captured.err, SECRET, ENV_SECRET)

    # Explicit "-" (stdin) wins over env; the env ephemeral file is not deleted.
    stdin_payload = json.dumps(
        {
            "deepseek": {
                "api_key": STDIN_SECRET,
                "model": "deepseek-chat",
                "base_url": f"{base}/connected",
            }
        }
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin_payload))
    code = cli.main(
        ["models", "test", "--kind", "deepseek", "--model-config-file", "-", "--json"]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert state.requests[-1]["authorization"] == f"Bearer {STDIN_SECRET}"
    assert env_file.is_file()
    _assert_no_secret(captured.out + captured.err, SECRET, ENV_SECRET, STDIN_SECRET)


@pytest.mark.parametrize("ephemeral", [None, "0", "true"])
def test_env_model_config_file_kept_without_ephemeral_marker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider_stub,
    capsys: pytest.CaptureFixture[str],
    ephemeral: str | None,
) -> None:
    state, base = provider_stub
    env_file = _write_config(
        tmp_path,
        {
            "deepseek": {
                "api_key": ENV_SECRET,
                "model": "deepseek-chat",
                "base_url": f"{base}/connected",
            }
        },
        name=f"keep-{ephemeral}.json",
    )
    _set_ephemeral_env(monkeypatch, env_file, ephemeral=ephemeral)
    code = cli.main(["models", "test", "--kind", "deepseek", "--json"])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert state.requests[-1]["authorization"] == f"Bearer {ENV_SECRET}"
    assert env_file.is_file()
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)

    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    harness = RunnerHarness(monkeypatch)
    harness.use(llm=scripted_llm(judge=pass_judge))
    _install_fake_reports(monkeypatch)
    code = cli.main(
        [
            "run",
            "--plan",
            str(plan),
            "--runs-dir",
            str(tmp_path / "runs"),
            "--run-id",
            f"r-keep-{ephemeral}",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert env_file.is_file()
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)


def test_ephemeral_env_missing_bad_json_and_non_regular_cleanup_is_silent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = write_plan(tmp_path, notes_plan_dict(["N-01"]))
    runs_dir = tmp_path / "runs"

    missing = tmp_path / "missing-ephemeral.json"
    _set_ephemeral_env(monkeypatch, missing)
    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--run-id", "r-miss"]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert "不存在" in captured.err
    assert "Traceback" not in captured.err

    bad_json = _write_config(
        tmp_path,
        None,
        raw=f'{{"deepseek": {{"api_key": "{BROKEN_SECRET}"',
        name="bad-ephemeral.json",
    )
    _set_ephemeral_env(monkeypatch, bad_json)
    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--run-id", "r-bad"]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert "不是有效 JSON" in captured.err
    assert not bad_json.exists()
    _assert_no_secret(captured.out + captured.err, BROKEN_SECRET)

    directory = tmp_path / "ephemeral-dir"
    directory.mkdir()
    _set_ephemeral_env(monkeypatch, directory)
    code = cli.main(
        ["run", "--plan", str(plan), "--runs-dir", str(runs_dir), "--run-id", "r-dir"]
    )
    captured = capsys.readouterr()
    assert code == 3
    assert "不是普通文件" in captured.err
    assert directory.is_dir()


def test_ephemeral_cleanup_failure_keeps_exit_code_and_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider_stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _state, base = provider_stub
    env_file = _ephemeral_config(
        tmp_path, name="cleanup-fail.json", base_url=f"{base}/connected"
    )
    _set_ephemeral_env(monkeypatch, env_file)
    real_unlink = os.unlink

    def failing_unlink(path: Any, *args: Any, **kwargs: Any) -> Any:
        if Path(path) == env_file:
            raise PermissionError("simulated cleanup failure")
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", failing_unlink)
    code = cli.main(["models", "test", "--kind", "deepseek", "--json"])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    payload = json.loads(captured.out)
    assert payload["kind"] == "deepseek"
    assert payload["ok"] is True
    assert payload["status"] == "connected"
    assert captured.err == ""
    assert env_file.is_file()
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)


def test_ephemeral_env_symlink_target_not_deleted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider_stub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state, base = provider_stub
    target = _ephemeral_config(
        tmp_path, name="user-target.json", base_url=f"{base}/connected"
    )
    link = tmp_path / "ephemeral-link.json"
    link.symlink_to(target)
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_FILE", str(link))
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_EPHEMERAL", "1")

    code = cli.main(["models", "test", "--kind", "deepseek", "--json"])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert state.requests[-1]["authorization"] == f"Bearer {ENV_SECRET}"
    # Cleanup never follows or removes symlinks; the user target stays intact.
    assert target.is_file()
    assert link.is_symlink()
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)


def test_ephemeral_cleanup_covers_argparse_usage_error_exit_3(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = _ephemeral_config(tmp_path, name="argparse-error.json")
    _set_ephemeral_env(monkeypatch, env_file)
    # Missing required --plan: argparse rejects before Namespace exists.
    code = cli.main(["run"])
    captured = capsys.readouterr()
    assert code == 3
    assert not env_file.exists()
    _assert_no_secret(captured.out + captured.err, ENV_SECRET)
