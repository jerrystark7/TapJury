"""Unit tests for T-024 model configuration, connection probe and client factory.

非实机证据 / NOT real-device evidence: connection tests use a temporary local
HTTP stand-in bound to 127.0.0.1 with synthetic tokens; planner/runner tests
use fake transports, fake executors and scripted fake model replies. No real
provider endpoint, external network, Chrome or product is involved.
"""
from __future__ import annotations

import http.server
import json
import logging
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import pytest

from fakes import (
    FakeExecutor,
    case_dict,
    checkpoints_from_judge_content,
    judge_reply,
    operator_reply,
    plan_dict,
    write_plan,
)
from tapjury.core import PlannerError, auto_plan, run_plan
from tapjury.core.llm import LLMError, LLMClient
from tapjury.core.models import (
    DEFAULT_DEEPSEEK_BASE_URL,
    ModelConfig,
    make_llm_client,
    test_connection as probe_connection,
)
from tapjury.shared.executor import Observation
from tapjury.shared.models import Plan, PlanError

TOKEN = "sk-tjcore-synthetic-token-0000000000000001"
OTHER_TOKEN = "tjcore-synthetic-env-token-should-not-leak"
ENV_NAMES = (
    "TAPJURY_LLM_BASE_URL",
    "ANTHROPIC_BASE_URL",
    "TAPJURY_LLM_TOKEN",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_API_KEY",
    "TAPJURY_LLM_MODEL",
    "ANTHROPIC_MODEL",
    "TAPJURY_LLM_TIMEOUT",
)
ANTHROPIC_OK = {"content": [{"type": "text", "text": "pong"}]}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


class _LocalServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, responder):
        super().__init__(("127.0.0.1", 0), _LocalHandler)
        self.responder = responder
        self.requests: list[dict] = []


class _LocalHandler(http.server.BaseHTTPRequestHandler):
    server: _LocalServer

    def log_message(self, format, *args):  # noqa: A002 - silence test server
        return

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        self.server.requests.append(
            {
                "path": self.path,
                "headers": {k.lower(): v for k, v in self.headers.items()},
                "body": body,
            }
        )
        status, payload, content_type, delay = self.server.responder(
            self.path, self.headers, body
        )
        if delay:
            time.sleep(delay)
        if isinstance(payload, (dict, list)):
            raw = json.dumps(payload).encode("utf-8")
        elif isinstance(payload, bytes):
            raw = payload
        else:
            raw = str(payload).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass


@contextmanager
def local_server(responder):
    server = _LocalServer(responder)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
    )
    thread.start()
    try:
        host, port = server.server_address
        yield server, f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


class FakeResponse:
    def __init__(self, body: dict | str, status: int = 200) -> None:
        if isinstance(body, str):
            self._raw = body.encode("utf-8")
        else:
            self._raw = json.dumps(body).encode("utf-8")
        self.status = status
        self.closed = False

    def read(self, *_args, **_kwargs) -> bytes:
        return self._raw

    def close(self) -> None:
        self.closed = True


def deepseek_config(base_url: str, *, key: str = TOKEN, model: str = "deepseek-chat") -> ModelConfig:
    return ModelConfig(
        provider="deepseek",
        model=model,
        api_key=key,
        base_url=base_url,
    )


def assert_result_shape(result: dict) -> None:
    assert set(result) == {"ok", "status", "message", "http_status", "latency_ms"}
    assert isinstance(result["ok"], bool)
    assert isinstance(result["message"], str)
    assert result["http_status"] is None or isinstance(result["http_status"], int)
    assert isinstance(result["latency_ms"], int) and result["latency_ms"] >= 0


def test_model_config_repr_and_str_never_expose_secret() -> None:
    config = ModelConfig(
        provider="deepseek",
        model="deepseek-chat",
        api_key=TOKEN,
        base_url=f"https://user:{TOKEN}@api.example.invalid/anthropic",
        endpoint=f"https://jev.example.invalid/run?key={TOKEN}",
    )
    for text in (repr(config), str(config), f"{config}"):
        assert TOKEN not in text
        assert "api_key_configured=True" in text
    assert config.api_key == TOKEN
    assert ModelConfig.from_dict(
        {
            "provider": "jev",
            "model": "jev-model",
            "key": TOKEN,
            "endpoint": "http://127.0.0.1:9/jev",
        }
    ) == ModelConfig(
        provider="jev",
        model="jev-model",
        api_key=TOKEN,
        endpoint="http://127.0.0.1:9/jev",
    )
    assert ModelConfig().provider == "deepseek"
    assert ModelConfig().base_url == DEFAULT_DEEPSEEK_BASE_URL
    assert ModelConfig(provider="jev", endpoint="http://127.0.0.1:9/x").base_url == ""
    assert ModelConfig(provider="deepseek", key=TOKEN).api_key == TOKEN


def test_test_connection_connected_deepseek_and_jev(caplog: pytest.LogCaptureFixture) -> None:
    """本地 HTTP 替身（127.0.0.1）覆盖 connected 分类。"""
    caplog.set_level(logging.DEBUG)
    with local_server(lambda path, headers, body: (200, ANTHROPIC_OK, "application/json", 0)) as (
        server,
        base_url,
    ):
        result = probe_connection("deepseek", deepseek_config(base_url))
    assert_result_shape(result)
    assert result["ok"] is True
    assert result["status"] == "connected"
    assert result["http_status"] == 200
    assert TOKEN not in result["message"]
    assert len(server.requests) == 1
    request = server.requests[0]
    assert request["path"] == "/v1/messages"
    assert request["headers"]["authorization"] == f"Bearer {TOKEN}"
    assert request["headers"]["anthropic-version"] == "2023-06-01"
    payload = json.loads(request["body"].decode("utf-8"))
    assert payload["model"] == "deepseek-chat"
    assert payload["messages"]
    assert TOKEN not in caplog.text

    jev_choice_response = {
        "answers": {
            "operation": {
                "choice": "DONE",
                "probabilities": {"DONE": 0.99, "BLOCKED": 0.01},
                "confidence": 0.99,
            }
        },
        "model": "jev-latest",
    }
    with local_server(
        lambda path, headers, body: (
            200,
            jev_choice_response,
            "application/json",
            0,
        )
    ) as (server2, base_url2):
        jev_config = ModelConfig(
            provider="jev",
            model="jev-action-model",
            api_key=TOKEN,
            endpoint=f"{base_url2}/jev/act",
        )
        result2 = probe_connection("jev", jev_config)
    assert_result_shape(result2)
    assert result2["ok"] is True
    assert result2["status"] == "connected"
    # T-033/T-034: the web probe validates System One answers and reports no HTTP status on success.
    assert result2["http_status"] is None
    assert "jev-action-model" in result2["message"]
    assert TOKEN not in result2["message"]
    assert len(server2.requests) == 1
    request2 = server2.requests[0]
    assert request2["path"] == "/jev/act"
    assert request2["headers"]["authorization"] == f"Bearer {TOKEN}"
    body2 = json.loads(request2["body"].decode("utf-8"))
    assert body2["model"] == "jev-action-model"
    operation_question = body2["questions"]["operation"]
    assert operation_question["type"] == "choice"
    assert {"DONE", "BLOCKED"} <= set(operation_question["criteria"])


@pytest.mark.parametrize(
    ("code", "expected_status"),
    [
        (401, "auth_failed"),
        (403, "auth_failed"),
        (402, "insufficient_balance"),
        (429, "rate_limited"),
        (500, "error"),
        (400, "error"),
    ],
)
def test_test_connection_http_status_classification_and_sanitization(
    code: int, expected_status: str, caplog: pytest.LogCaptureFixture
) -> None:
    """本地 HTTP 替身（127.0.0.1）覆盖 401/403/402/429/其余错误与脱敏。"""
    caplog.set_level(logging.DEBUG)
    body = {"error": {"message": f"upstream said {TOKEN} invalid"}}
    with local_server(lambda path, headers, raw: (code, body, "application/json", 0)) as (
        server,
        base_url,
    ):
        result = probe_connection("deepseek", deepseek_config(base_url))
    assert_result_shape(result)
    assert result["ok"] is False
    assert result["status"] == expected_status
    assert result["http_status"] == code
    assert TOKEN not in result["message"]
    assert "[redacted-secret]" in result["message"]
    assert TOKEN not in caplog.text
    assert len(server.requests) == 1  # no retries in a connection probe


def test_test_connection_timeout() -> None:
    """本地 HTTP 替身（127.0.0.1）延迟响应覆盖 timeout 分类。"""
    with local_server(
        lambda path, headers, raw: (200, ANTHROPIC_OK, "application/json", 0.5)
    ) as (_server, base_url):
        config = ModelConfig(
            provider="deepseek",
            model="deepseek-chat",
            api_key=TOKEN,
            base_url=base_url,
            timeout=0.1,
        )
        result = probe_connection("deepseek", config)
    assert_result_shape(result)
    assert result["ok"] is False
    assert result["status"] == "timeout"
    assert result["http_status"] is None
    assert TOKEN not in result["message"]


@pytest.mark.parametrize(
    ("payload", "content_type"),
    [
        ("<html>not json</html>", "text/html"),
        ({}, "application/json"),
        ({"unexpected": True}, "application/json"),
        ({"content": "not-a-list"}, "application/json"),
        (b"", "application/json"),
    ],
)
def test_test_connection_incompatible_responses(
    payload, content_type: str
) -> None:
    """本地 HTTP 替身（127.0.0.1）覆盖 incompatible 分类。"""
    with local_server(lambda path, headers, raw: (200, payload, content_type, 0)) as (
        _server,
        base_url,
    ):
        result = probe_connection("deepseek", deepseek_config(base_url))
    assert_result_shape(result)
    assert result["ok"] is False
    assert result["status"] == "incompatible"
    assert result["http_status"] == 200


def test_test_connection_jev_rejects_unexpected_shape() -> None:
    """本地 HTTP 替身（127.0.0.1）覆盖 jev incompatible 分类。"""
    with local_server(
        lambda path, headers, raw: (200, {"unexpected": True}, "application/json", 0)
    ) as (_server, base_url):
        config = ModelConfig(
            provider="jev",
            model="jev-model",
            api_key=TOKEN,
            endpoint=f"{base_url}/action",
        )
        result = probe_connection("jev", config)
    assert result["status"] == "incompatible"
    assert result["ok"] is False


def test_test_connection_missing_config_and_invalid_kind() -> None:
    cases = [
        (probe_connection("deepseek", None), {"api_key", "model"}),
        (
            probe_connection(
                "deepseek", ModelConfig(provider="deepseek", model="m", api_key="")
            ),
            {"api_key"},
        ),
        (
            probe_connection(
                "deepseek", ModelConfig(provider="deepseek", model="", api_key=TOKEN)
            ),
            {"model"},
        ),
        (
            probe_connection(
                "jev",
                ModelConfig(provider="jev", model="m", api_key=TOKEN, endpoint=""),
            ),
            {"endpoint"},
        ),
        (
            probe_connection(
                "jev",
                ModelConfig(
                    provider="jev",
                    model="m",
                    api_key="",
                    endpoint="http://127.0.0.1:9/jev",
                ),
            ),
            {"api_key"},
        ),
    ]
    for result, missing_names in cases:
        assert_result_shape(result)
        assert result["ok"] is False
        assert result["status"] == "missing_config"
        assert result["http_status"] is None
        assert result["latency_ms"] == 0
        for name in missing_names:
            assert name in result["message"]
        assert TOKEN not in result["message"]

    unsupported = probe_connection("other", {"api_key": TOKEN, "model": "m"})
    assert unsupported["status"] == "error"
    assert unsupported["ok"] is False
    mismatch = probe_connection(
        "deepseek",
        ModelConfig(provider="jev", model="m", api_key=TOKEN, endpoint="http://127.0.0.1:9"),
    )
    assert mismatch["status"] == "error"
    assert TOKEN not in mismatch["message"]
    bad_url = probe_connection(
        "deepseek",
        ModelConfig(
            provider="deepseek", model="m", api_key=TOKEN, base_url="ftp://127.0.0.1/x"
        ),
    )
    assert bad_url["status"] == "error"
    assert TOKEN not in bad_url["message"]


def test_test_connection_exceptions_are_sanitized_and_chained_safely(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """可注入 transport 抛出的异常文本不回传、不携带密钥、不泄漏到日志。"""
    caplog.set_level(logging.DEBUG)

    def failing_open(request, timeout=None):
        raise RuntimeError(f"upstream exploded with {TOKEN}")

    monkeypatch.setattr("tapjury.core.llm._open_url", failing_open)
    result = probe_connection(
        "deepseek",
        ModelConfig(
            provider="deepseek",
            model="m",
            api_key=TOKEN,
            base_url="http://127.0.0.1:9",
        ),
    )
    assert_result_shape(result)
    assert result["ok"] is False
    assert result["status"] == "error"
    assert result["http_status"] is None
    assert TOKEN not in result["message"]
    assert "[redacted-secret]" in result["message"]
    assert TOKEN not in caplog.text

    def timeout_open(request, timeout=None):
        raise TimeoutError(f"timed out {TOKEN}")

    monkeypatch.setattr("tapjury.core.llm._open_url", timeout_open)
    timed_out = probe_connection(
        "deepseek",
        ModelConfig(
            provider="deepseek",
            model="m",
            api_key=TOKEN,
            base_url="http://127.0.0.1:9",
        ),
    )
    assert timed_out["status"] == "timeout"
    assert TOKEN not in timed_out["message"]

    def url_error_with_secret(request, timeout=None):
        raise urllib.error.URLError(f"name resolution failed for {TOKEN}")

    monkeypatch.setattr("tapjury.core.llm._open_url", url_error_with_secret)
    failed = probe_connection(
        "deepseek",
        ModelConfig(
            provider="deepseek",
            model="m",
            api_key=TOKEN,
            base_url="http://127.0.0.1:9",
        ),
    )
    assert failed["status"] == "error"
    assert TOKEN not in failed["message"]


def test_make_llm_client_explicit_config_never_reads_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TAPJURY_LLM_BASE_URL", "https://env.example.invalid/api")
    monkeypatch.setenv("TAPJURY_LLM_TOKEN", OTHER_TOKEN)
    monkeypatch.setenv("TAPJURY_LLM_MODEL", "env-model")
    monkeypatch.setenv("TAPJURY_LLM_TIMEOUT", "12")

    config = ModelConfig(
        provider="deepseek",
        model="cfg-model",
        api_key=TOKEN,
        base_url="http://cfg.example.invalid/anthropic/",
        timeout=33,
    )
    client = make_llm_client(config)
    assert isinstance(client, LLMClient)
    assert client.base_url == "http://cfg.example.invalid/anthropic"
    assert client.token == TOKEN
    assert client.model == "cfg-model"
    assert client.timeout == 33.0
    assert client.available is True
    assert client.secret_literals() == (TOKEN,)

    # A caller-supplied config with missing fields stays missing: no env fallback.
    incomplete = make_llm_client(
        ModelConfig(provider="deepseek", model="cfg-model", api_key="")
    )
    assert incomplete.token == ""
    assert incomplete.available is False
    assert "未配置" in incomplete.unavailable_reason()

    # Mapping input with ``key`` alias and explicit default base URL.
    mapped = make_llm_client(
        {
            "provider": "deepseek",
            "model": "map-model",
            "key": TOKEN,
        }
    )
    assert mapped.base_url == DEFAULT_DEEPSEEK_BASE_URL
    assert mapped.token == TOKEN
    assert mapped.model == "map-model"

    jev = make_llm_client(
        ModelConfig(
            provider="jev",
            model="jev-model",
            api_key=TOKEN,
            endpoint="http://jev.example.invalid/action",
        )
    )
    assert jev.base_url == "http://jev.example.invalid/action"
    assert jev.token == TOKEN


def test_make_llm_client_none_keeps_from_env_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TAPJURY_LLM_BASE_URL", "https://env.example.invalid/api")
    monkeypatch.setenv("TAPJURY_LLM_TOKEN", OTHER_TOKEN)
    monkeypatch.setenv("TAPJURY_LLM_MODEL", "env-model")
    client = make_llm_client(None)
    assert client.base_url == "https://env.example.invalid/api"
    assert client.token == OTHER_TOKEN
    assert client.model == "env-model"


def test_make_llm_client_errors_never_expose_secret() -> None:
    config = ModelConfig(provider="unknown-provider", model="m", api_key=TOKEN)
    with pytest.raises(ValueError) as excinfo:
        make_llm_client(config)
    assert TOKEN not in str(excinfo.value)
    assert excinfo.value.__cause__ is None

    client = make_llm_client(
        ModelConfig(
            provider="deepseek",
            model="m",
            api_key=TOKEN,
            base_url="http://127.0.0.1:9",
        )
    )
    assert TOKEN not in repr(client) and TOKEN not in str(client)


def test_llm_error_and_exception_chain_never_expose_secret(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    client = make_llm_client(
        ModelConfig(
            provider="deepseek",
            model="m",
            api_key=TOKEN,
            base_url="http://cfg.example.invalid/anthropic",
        )
    )

    def failing_open(request, timeout=None):
        raise RuntimeError(f"boom with {TOKEN}")

    monkeypatch.setattr("tapjury.core.llm._open_url", failing_open)
    with pytest.raises(LLMError) as excinfo:
        client.complete("sys", [{"role": "user", "content": "hi"}])
    error = excinfo.value
    assert TOKEN not in str(error)
    assert TOKEN not in repr(error)
    assert "[redacted-secret]" in str(error)
    assert error.__cause__ is None
    if error.__context__ is not None:
        assert TOKEN not in str(error.__context__)
    assert TOKEN not in caplog.text


def _run_plan_scripted_transport(
    monkeypatch: pytest.MonkeyPatch,
) -> list[dict]:
    captured: list[dict] = []

    def fake_open_url(request, timeout=None):
        payload = json.loads(request.data.decode("utf-8"))
        captured.append(
            {
                "url": request.full_url,
                "headers": {k.lower(): v for k, v in request.header_items()},
                "body": payload,
            }
        )
        system = payload.get("system", "")
        content = payload["messages"][0]["content"]
        if "判定器" in system:
            checkpoints = checkpoints_from_judge_content(content)
            reply = judge_reply(
                "PASS",
                f"看到了轨迹证据 {TOKEN}",
                evidence=[
                    {
                        "checkpoint": cp,
                        "step": 0,
                        "summary": f"看到“笔记正文”证据 {cp} {TOKEN}",
                    }
                    for cp in checkpoints
                ],
            )
        else:
            reply = operator_reply(
                f"看到界面 {TOKEN}",
                {"type": "done", "summary": f"完成 {TOKEN}"},
            )
        return FakeResponse({"content": [{"type": "text", "text": reply}]})

    monkeypatch.setattr("tapjury.core.llm._open_url", fake_open_url)
    return captured


def test_run_plan_model_config_injects_user_config_and_redacts_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """run_plan 注入 model_config：显式凭据、不读 env、密钥不进提示/轨迹/verdicts。"""
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("TAPJURY_LLM_BASE_URL", "https://env.example.invalid/api")
    monkeypatch.setenv("TAPJURY_LLM_TOKEN", OTHER_TOKEN)
    monkeypatch.setenv("TAPJURY_LLM_MODEL", "env-model")
    captured = _run_plan_scripted_transport(monkeypatch)

    plan_data = plan_dict(
        cases=[
            case_dict(
                "N-01",
                user_id="U1",
                markers=False,
                checkpoints=[{"id": "reopen_view", "when": "重开查看"}],
            )
        ],
        users=[{"user_id": "U1", "name": "新手", "persona": "谨慎的用户"}],
        markers=False,
    )
    plan_path = write_plan(tmp_path, plan_data)

    def observe_hook(session, step: int) -> None:
        session.state["text"] = f"界面文本包含用户密钥 {TOKEN}"

    config = ModelConfig(
        provider="deepseek",
        model="cfg-model",
        api_key=TOKEN,
        base_url="http://cfg.example.invalid/anthropic",
    )
    outcome = run_plan(
        plan_path,
        tmp_path / "runs",
        run_id="r-model-config",
        executor=FakeExecutor(observe_hook=observe_hook),
        model_config=config,
    )
    assert outcome.exit_code == 0
    assert outcome.verdicts[0]["result"] == "PASS"
    assert captured, "fake transport must receive operator and judge calls"
    for request in captured:
        assert request["url"] == "http://cfg.example.invalid/anthropic/v1/messages"
        assert request["headers"]["authorization"] == f"Bearer {TOKEN}"
        assert request["headers"]["authorization"] != f"Bearer {OTHER_TOKEN}"
        assert request["body"]["model"] == "cfg-model"
        rendered_request = json.dumps(request["body"], ensure_ascii=False)
        assert TOKEN not in rendered_request
        assert OTHER_TOKEN not in rendered_request

    run_dir = outcome.run_dir
    artifact_texts = [
        (run_dir / "sessions" / "N-01" / "trace.jsonl").read_text(encoding="utf-8"),
        (run_dir / "sessions" / "N-01" / "session.json").read_text(encoding="utf-8"),
        (run_dir / "verdicts.json").read_text(encoding="utf-8"),
        (run_dir / "run.json").read_text(encoding="utf-8"),
        (run_dir / "live" / "events.jsonl").read_text(encoding="utf-8"),
    ]
    from tapjury.report.build import build_run_report

    report = build_run_report(run_dir)
    artifact_texts.append(json.dumps(report, ensure_ascii=False))
    artifact_texts.append((run_dir / "report.md").read_text(encoding="utf-8"))
    for text in artifact_texts:
        assert TOKEN not in text
        assert OTHER_TOKEN not in text
    assert "[redacted]" in artifact_texts[0]
    assert "[redacted]" in artifact_texts[2]
    assert TOKEN not in caplog.text
    assert TOKEN not in repr(config)


def test_run_plan_explicit_incomplete_config_never_falls_back_to_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """显式传入缺密钥配置时不回退 env，也不执行任何 UI 动作。"""
    monkeypatch.setenv("TAPJURY_LLM_BASE_URL", "https://env.example.invalid/api")
    monkeypatch.setenv("TAPJURY_LLM_TOKEN", OTHER_TOKEN)
    monkeypatch.setenv("TAPJURY_LLM_MODEL", "env-model")

    plan_data = plan_dict(
        cases=[case_dict("N-01", user_id="U1", markers=False)],
        users=[{"user_id": "U1", "name": "新手", "persona": "谨慎的用户"}],
        markers=False,
    )
    executor = FakeExecutor()
    outcome = run_plan(
        write_plan(tmp_path, plan_data),
        tmp_path / "runs",
        run_id="r-model-config-missing",
        executor=executor,
        model_config=ModelConfig(provider="deepseek", model="cfg-model", api_key=""),
    )
    assert outcome.exit_code == 2
    assert outcome.verdicts[0]["result"] == "BLOCKED"
    assert executor.started == []
    assert executor.action_log == []
    dumped = json.dumps(outcome.verdicts, ensure_ascii=False)
    assert OTHER_TOKEN not in dumped
    assert "模型不可用" in dumped


class _ObserveOnlySession:
    def __init__(self) -> None:
        self.closed = False

    def observe(self, step: int) -> Observation:
        return Observation(
            step=step,
            url="http://127.0.0.1:8765/",
            title="待办清单",
            app_state="open",
            text=f"待办清单 添加 密钥 {TOKEN}",
            elements=[],
            screenshot="evidence/P-01/step-0000.png",
            ts="2026-12-22T00:00:00Z",
        )

    def act(self, action, step):
        raise AssertionError("planner must not act")

    def stop(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class _ObserveOnlyFactory:
    def __call__(self, run_dir: Path, target):
        return self

    def start_session(self, case, user):
        return _ObserveOnlySession()


def _planner_reply() -> str:
    return json.dumps(
        {
            "target_name": "待办演示",
            "features": [
                {
                    "title": "查看待办列表",
                    "priority": "P1",
                    "scope": "must",
                    "goal": "打开页面查看待办列表。",
                    "preconditions": "页面可访问",
                    "acceptance": {
                        "pass_when": "看到待办列表",
                        "fail_when": "列表不可见",
                        "blocked_when": "页面打不开",
                    },
                    "evidence": [{"id": "list_visible", "when": "待办列表可见"}],
                    "user_index": 0,
                }
            ],
        },
        ensure_ascii=False,
    )


def test_auto_plan_model_config_injects_user_config_and_redacts_secret(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """auto_plan 注入 model_config：显式凭据、不读 env、提示脱敏。"""
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("TAPJURY_LLM_BASE_URL", "https://env.example.invalid/api")
    monkeypatch.setenv("TAPJURY_LLM_TOKEN", OTHER_TOKEN)
    monkeypatch.setenv("TAPJURY_LLM_MODEL", "env-model")
    captured: list[dict] = []

    def fake_open_url(request, timeout=None):
        payload = json.loads(request.data.decode("utf-8"))
        captured.append(
            {
                "url": request.full_url,
                "headers": {k.lower(): v for k, v in request.header_items()},
                "body": payload,
            }
        )
        return FakeResponse({"content": [{"type": "text", "text": _planner_reply()}]})

    monkeypatch.setattr("tapjury.core.llm._open_url", fake_open_url)
    config = ModelConfig(
        provider="deepseek",
        model="cfg-model",
        api_key=TOKEN,
        base_url="http://cfg.example.invalid/anthropic",
    )
    plan = auto_plan(
        "http://127.0.0.1:8765/",
        user_count=1,
        executor_factory=_ObserveOnlyFactory(),
        model_config=config,
    )
    assert isinstance(plan, Plan)
    plan.validate()
    assert len(captured) == 1
    request = captured[0]
    assert request["url"] == "http://cfg.example.invalid/anthropic/v1/messages"
    assert request["headers"]["authorization"] == f"Bearer {TOKEN}"
    assert request["body"]["model"] == "cfg-model"
    prompt_text = json.dumps(request["body"], ensure_ascii=False)
    assert TOKEN not in prompt_text
    assert OTHER_TOKEN not in prompt_text
    assert "[redacted]" in prompt_text
    assert TOKEN not in caplog.text


def test_auto_plan_without_model_config_keeps_from_env_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """默认签名兼容：未传 model_config/llm 时仍按 env 本地默认配置。"""
    monkeypatch.setenv("TAPJURY_LLM_BASE_URL", "http://env.example.invalid/anthropic")
    monkeypatch.setenv("TAPJURY_LLM_TOKEN", OTHER_TOKEN)
    monkeypatch.setenv("TAPJURY_LLM_MODEL", "env-model")
    captured: list[dict] = []

    def fake_open_url(request, timeout=None):
        payload = json.loads(request.data.decode("utf-8"))
        captured.append(
            {
                "url": request.full_url,
                "headers": {k.lower(): v for k, v in request.header_items()},
                "body": payload,
            }
        )
        return FakeResponse({"content": [{"type": "text", "text": _planner_reply()}]})

    monkeypatch.setattr("tapjury.core.llm._open_url", fake_open_url)
    plan = auto_plan(
        "http://127.0.0.1:8765/",
        user_count=1,
        executor_factory=_ObserveOnlyFactory(),
    )
    assert isinstance(plan, Plan)
    assert len(captured) == 1
    assert captured[0]["url"] == "http://env.example.invalid/anthropic/v1/messages"
    assert captured[0]["headers"]["authorization"] == f"Bearer {OTHER_TOKEN}"
    assert captured[0]["body"]["model"] == "env-model"


def test_run_plan_invalid_model_config_is_plan_error_without_secret(
    tmp_path: Path,
) -> None:
    plan_data = plan_dict(
        cases=[case_dict("N-01", user_id="U1", markers=False)],
        users=[{"user_id": "U1", "name": "新手", "persona": "谨慎的用户"}],
        markers=False,
    )
    with pytest.raises(PlannerError, match="模型配置无效"):
        auto_plan(
            "http://127.0.0.1:8765/",
            user_count=1,
            executor_factory=_ObserveOnlyFactory(),
            model_config=ModelConfig(provider="nope", model="m", api_key=TOKEN),
        )
    with pytest.raises(PlanError) as excinfo:
        run_plan(
            write_plan(tmp_path, plan_data),
            tmp_path / "runs",
            run_id="r-bad-config",
            executor=FakeExecutor(),
            model_config=ModelConfig(provider="nope", model="m", api_key=TOKEN),
        )
    assert "模型配置无效" in str(excinfo.value)
    assert TOKEN not in str(excinfo.value)
    assert not (tmp_path / "runs" / "r-bad-config").exists()


def test_test_connection_jev_delegates_to_web_probe_connection(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """V-05：jev 探测优先延迟调用 tapjury.web.jev.probe_connection 并统一结果形状。"""
    caplog.set_level(logging.DEBUG)
    import tapjury.web.jev as jev_module

    calls: list[dict] = []

    def fake_probe(api_key, model="jev-latest", endpoint="", timeout=None):
        calls.append(
            {
                "api_key": api_key,
                "model": model,
                "endpoint": endpoint,
                "timeout": timeout,
            }
        )
        status = "connected" if len(calls) == 1 else "auth_failed"
        return {
            "status": status,
            "message": f"probe ok {TOKEN}" if status == "connected" else f"bad key {TOKEN}",
            "http_status": 200 if status == "connected" else 401,
            "latency_ms": 42,
        }

    monkeypatch.setattr(jev_module, "probe_connection", fake_probe, raising=False)

    def failing_open(request, timeout=None):
        raise AssertionError("generic probe must not run when web probe is available")

    monkeypatch.setattr("tapjury.core.llm._open_url", failing_open)
    config = ModelConfig(
        provider="jev",
        model="jev-latest",
        api_key=TOKEN,
        endpoint="https://api.typesafe.ai/v1/systemone",
    )
    connected = probe_connection("jev", config)
    assert connected == {
        "ok": True,
        "status": "connected",
        "message": "probe ok [redacted-secret]",
        "http_status": 200,
        "latency_ms": 42,
    }
    auth_failed = probe_connection("jev", config)
    assert auth_failed["ok"] is False
    assert auth_failed["status"] == "auth_failed"
    assert auth_failed["http_status"] == 401
    assert auth_failed["latency_ms"] == 42
    assert TOKEN not in auth_failed["message"]
    assert len(calls) == 2
    for call in calls:
        assert call["api_key"] == TOKEN
        assert call["model"] == "jev-latest"
        assert call["endpoint"] == "https://api.typesafe.ai/v1/systemone"
        assert 0 < call["timeout"] <= 10
    assert TOKEN not in caplog.text


def test_test_connection_jev_web_probe_exception_is_normalized_and_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """V-05：web 探测异常转换为统一状态且脱敏。"""
    import tapjury.web.jev as jev_module

    class FakeJevError(Exception):
        status = "insufficient_balance"
        http_status = 402

    def failing_probe(api_key, model="jev-latest", endpoint="", timeout=None):
        raise FakeJevError(f"余额不足 {TOKEN}")

    monkeypatch.setattr(jev_module, "probe_connection", failing_probe, raising=False)
    config = ModelConfig(
        provider="jev",
        model="jev-latest",
        api_key=TOKEN,
        endpoint="http://127.0.0.1:9/jev",
    )
    result = probe_connection("jev", config)
    assert result["ok"] is False
    assert result["status"] == "insufficient_balance"
    assert result["http_status"] == 402
    assert TOKEN not in result["message"]
    assert "[redacted-secret]" in result["message"]


def test_test_connection_jev_falls_back_to_generic_probe_when_web_probe_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """V-05：tapjury.web.jev 无 probe_connection/ImportError 时回退现有通用探测。"""
    import sys

    monkeypatch.setitem(sys.modules, "tapjury.web.jev", None)
    with local_server(
        lambda path, headers, body: (
            200,
            {"content": [{"type": "text", "text": "pong"}]},
            "application/json",
            0,
        )
    ) as (server, base_url):
        config = ModelConfig(
            provider="jev",
            model="jev-latest",
            api_key=TOKEN,
            endpoint=f"{base_url}/jev/act",
        )
        result = probe_connection("jev", config)
    assert result["ok"] is True
    assert result["status"] == "connected"
    assert result["http_status"] == 200
    assert len(server.requests) == 1
    assert server.requests[0]["path"] == "/jev/act"
    assert server.requests[0]["headers"]["authorization"] == f"Bearer {TOKEN}"


def test_test_connection_rejects_oversized_response_v11(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """V-11：本地 HTTP 替身返回超过 MAX_RESPONSE_BYTES 的响应 → incompatible 且有界读取。"""
    caplog.set_level(logging.DEBUG)
    from tapjury.core.models import MAX_RESPONSE_BYTES

    huge = (
        b'{"content":[{"type":"text","text":"'
        + (b"x" * (MAX_RESPONSE_BYTES + 128))
        + b'"}]}'
    )
    with local_server(
        lambda path, headers, body: (200, huge, "application/json", 0)
    ) as (server, base_url):
        result = probe_connection("deepseek", deepseek_config(base_url))
    assert_result_shape(result)
    assert result["ok"] is False
    assert result["status"] == "incompatible"
    assert result["http_status"] == 200
    assert "过大" in result["message"] or "上限" in result["message"]
    assert TOKEN not in result["message"]
    assert TOKEN not in caplog.text
    assert len(server.requests) == 1
