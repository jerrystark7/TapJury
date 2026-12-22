"""Unit tests for tapjury.core.llm using fake transports and loopback servers.

非实机证据 / NOT evidence from a real browser or real product. Most tests use
in-process fake responses; the redirect tests use temporary local HTTP servers
bound to 127.0.0.1 only with a synthetic token. No test here calls a real model
endpoint or external network.
"""
from __future__ import annotations

import http.client
import http.server
import io
import json
import threading
import urllib.error
from contextlib import contextmanager

import pytest

from tapjury.core.llm import LLMClient, LLMError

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


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


class FakeResponse:
    def __init__(self, body: dict) -> None:
        self._raw = json.dumps(body).encode("utf-8")
        self.closed = False

    def read(self) -> bytes:
        return self._raw

    def close(self) -> None:
        self.closed = True


def http_error(url: str, status: int, body: bytes = b"") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, status, "error", {}, io.BytesIO(body))


def test_env_fallback_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://fallback.test")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "fallback-token")
    monkeypatch.setenv("ANTHROPIC_MODEL", "fallback-model")
    client = LLMClient.from_env()
    assert client.base_url == "https://fallback.test"
    assert client.token == "fallback-token"
    assert client.model == "fallback-model"
    assert client.timeout == 60.0
    assert client.available is True

    monkeypatch.setenv("TAPJURY_LLM_BASE_URL", "https://primary.test/")
    monkeypatch.setenv("TAPJURY_LLM_TOKEN", "primary-token")
    monkeypatch.setenv("TAPJURY_LLM_MODEL", "primary-model")
    monkeypatch.setenv("TAPJURY_LLM_TIMEOUT", "12.5")
    client = LLMClient.from_env()
    assert client.base_url == "https://primary.test"
    assert client.token == "primary-token"
    assert client.model == "primary-model"
    assert client.timeout == 12.5

    monkeypatch.delenv("TAPJURY_LLM_TOKEN")
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "api-key-fallback")
    assert LLMClient.from_env().token == "api-key-fallback"


def test_unconfigured_client_is_unavailable_and_never_sends() -> None:
    client = LLMClient.from_env()
    assert client.available is False
    assert client.unavailable_reason().startswith("模型不可用：未配置")
    assert "TAPJURY_LLM_BASE_URL" in client.unavailable_reason()
    assert "TAPJURY_LLM_TOKEN" in client.unavailable_reason()
    with pytest.raises(LLMError) as excinfo:
        client.complete("system", [{"role": "user", "content": "hi"}])
    assert "模型不可用：未配置" in str(excinfo.value)

    missing_token = LLMClient(base_url="https://x.test", model="m")
    assert missing_token.available is False
    missing_base = LLMClient(token="t", model="m")
    assert missing_base.available is False
    missing_model = LLMClient(base_url="https://x.test", token="t")
    assert missing_model.available is False


def test_repr_and_error_never_expose_token(monkeypatch: pytest.MonkeyPatch) -> None:
    token = "super-secret-token-value-123456"
    client = LLMClient(
        base_url="https://api.example.test",
        token=token,
        model="model-x",
        backoff_seconds=0,
    )
    assert token not in repr(client)
    assert token not in str(client)

    def failing_urlopen(request, timeout=None):
        raise http_error(request.full_url, 500, f"upstream echo {token}".encode())

    monkeypatch.setattr("tapjury.core.llm._open_url", failing_urlopen)
    with pytest.raises(LLMError) as excinfo:
        client.complete("sys", [{"role": "user", "content": "hello"}])
    message = str(excinfo.value)
    assert token not in message
    assert "[redacted-secret]" in message


def test_request_protocol_and_text_only_extraction(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[dict] = []

    def fake_urlopen(request, timeout=None):
        captured.append(
            {
                "url": request.full_url,
                "headers": {k.lower(): v for k, v in request.header_items()},
                "body": json.loads(request.data.decode("utf-8")),
                "timeout": timeout,
            }
        )
        return FakeResponse(
            {
                "content": [
                    {"type": "thinking", "thinking": "hidden reasoning"},
                    {"type": "text", "text": "hello "},
                    {"type": "text", "text": "world"},
                ]
            }
        )

    monkeypatch.setattr("tapjury.core.llm._open_url", fake_urlopen)
    client = LLMClient(
        base_url="https://api.example.test/",
        token="tok-123",
        model="claude-test",
        timeout=42,
    )
    messages = [{"role": "user", "content": "ping"}]
    out = client.complete("system prompt", messages, max_tokens=123)
    assert out == "hello world"
    assert len(captured) == 1
    item = captured[0]
    assert item["url"] == "https://api.example.test/v1/messages"
    assert item["headers"]["content-type"] == "application/json"
    assert item["headers"]["anthropic-version"] == "2023-06-01"
    assert item["headers"]["authorization"] == "Bearer tok-123"
    assert item["body"]["model"] == "claude-test"
    assert item["body"]["max_tokens"] == 123
    assert item["body"]["system"] == "system prompt"
    assert item["body"]["messages"] == messages
    assert item["timeout"] == 42


def test_retry_429_and_5xx_then_success(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise http_error(request.full_url, 500, b"server error")
        if calls["n"] == 2:
            raise http_error(request.full_url, 429, b"rate limited")
        return FakeResponse({"content": [{"type": "text", "text": "ok"}]})

    monkeypatch.setattr("tapjury.core.llm._open_url", fake_urlopen)
    client = LLMClient(
        base_url="https://api.example.test", token="t", model="m", backoff_seconds=0
    )
    assert client.complete("s", [{"role": "user", "content": "x"}]) == "ok"
    assert calls["n"] == 3


def test_retry_stops_after_two_retries_and_4xx_is_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"n": 0}

    def always_500(request, timeout=None):
        calls["n"] += 1
        raise http_error(request.full_url, 503, b"down")

    monkeypatch.setattr("tapjury.core.llm._open_url", always_500)
    client = LLMClient(
        base_url="https://api.example.test",
        token="tok-secret",
        model="m",
        backoff_seconds=0,
    )
    with pytest.raises(LLMError) as excinfo:
        client.complete("s", [{"role": "user", "content": "x"}])
    assert calls["n"] == 3  # initial request + at most 2 retries
    assert "tok-secret" not in str(excinfo.value)

    calls["n"] = 0

    def bad_request(request, timeout=None):
        calls["n"] += 1
        raise http_error(request.full_url, 400, b"bad")

    monkeypatch.setattr("tapjury.core.llm._open_url", bad_request)
    with pytest.raises(LLMError):
        client.complete("s", [{"role": "user", "content": "x"}])
    assert calls["n"] == 1


def test_connection_errors_retry_then_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def conn_error(request, timeout=None):
        calls["n"] += 1
        raise urllib.error.URLError("connection refused tok-secret")

    monkeypatch.setattr("tapjury.core.llm._open_url", conn_error)
    client = LLMClient(
        base_url="https://api.example.test",
        token="tok-secret",
        model="m",
        backoff_seconds=0,
    )
    with pytest.raises(LLMError) as excinfo:
        client.complete("s", [{"role": "user", "content": "x"}])
    assert calls["n"] == 3
    assert "tok-secret" not in str(excinfo.value)


def test_invalid_json_response_raises_llm_error_without_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"n": 0}

    class RawFake:
        def __init__(self, raw: bytes) -> None:
            self._raw = raw

        def read(self) -> bytes:
            return self._raw

        def close(self) -> None:
            pass

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        return RawFake(b"not-json")

    monkeypatch.setattr("tapjury.core.llm._open_url", fake_urlopen)
    client = LLMClient(
        base_url="https://api.example.test", token="t", model="m", backoff_seconds=0
    )
    with pytest.raises(LLMError):
        client.complete("s", [{"role": "user", "content": "x"}])
    assert calls["n"] == 1


def test_incomplete_read_while_reading_response_retries_and_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reproduces the T-003 smoke failure: IncompleteRead during response.read()."""
    calls = {"n": 0}

    class BrokenReadResponse:
        def __init__(self) -> None:
            self.closed = False

        def read(self) -> bytes:
            raise http.client.IncompleteRead(b"")

        def close(self) -> None:
            self.closed = True

    broken = BrokenReadResponse()

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return broken
        return FakeResponse({"content": [{"type": "text", "text": "recovered"}]})

    monkeypatch.setattr("tapjury.core.llm._open_url", fake_urlopen)
    client = LLMClient(
        base_url="https://api.example.test",
        token="tok-secret",
        model="m",
        backoff_seconds=0,
    )
    assert client.complete("s", [{"role": "user", "content": "x"}]) == "recovered"
    assert calls["n"] == 2
    assert broken.closed is True


@pytest.mark.parametrize(
    "make_error",
    [
        lambda: http.client.RemoteDisconnected("remote closed"),
        lambda: http.client.BadStatusLine("bad status"),
        lambda: http.client.HTTPException("protocol error"),
    ],
    ids=["remote_disconnected", "bad_status_line", "http_exception"],
)
def test_http_exception_from_urlopen_retries_then_succeeds(
    monkeypatch: pytest.MonkeyPatch, make_error
) -> None:
    calls = {"n": 0}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise make_error()
        return FakeResponse({"content": [{"type": "text", "text": "ok"}]})

    monkeypatch.setattr("tapjury.core.llm._open_url", fake_urlopen)
    client = LLMClient(
        base_url="https://api.example.test", token="t", model="m", backoff_seconds=0
    )
    assert client.complete("s", [{"role": "user", "content": "x"}]) == "ok"
    assert calls["n"] == 2


@pytest.mark.parametrize(
    "make_error",
    [
        lambda token: http.client.IncompleteRead(f"partial {token}".encode("utf-8")),
        lambda token: http.client.HTTPException(f"protocol boom {token}"),
    ],
    ids=["incomplete_read", "http_exception"],
)
def test_http_exception_exhaustion_caps_attempts_and_never_leaks_token(
    monkeypatch: pytest.MonkeyPatch, make_error
) -> None:
    calls = {"n": 0}
    token = "tok-http-exception-secret-987654"

    def always_fail(request, timeout=None):
        calls["n"] += 1
        raise make_error(token)

    monkeypatch.setattr("tapjury.core.llm._open_url", always_fail)
    client = LLMClient(
        base_url="https://api.example.test",
        token=token,
        model="m",
        backoff_seconds=0,
    )
    with pytest.raises(LLMError) as excinfo:
        client.complete("s", [{"role": "user", "content": "x"}])
    error = excinfo.value
    assert calls["n"] == 3  # initial request + at most 2 retries
    assert "connection error" in str(error)
    assert token not in str(error)
    assert token not in repr(error)
    assert error.__cause__ is None
    assert error.__context__ is None


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
def test_4xx_except_429_is_still_not_retried(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    calls = {"n": 0}

    def client_error(request, timeout=None):
        calls["n"] += 1
        raise http_error(request.full_url, status, b"client error")

    monkeypatch.setattr("tapjury.core.llm._open_url", client_error)
    client = LLMClient(
        base_url="https://api.example.test", token="t", model="m", backoff_seconds=0
    )
    with pytest.raises(LLMError):
        client.complete("s", [{"role": "user", "content": "x"}])
    assert calls["n"] == 1


def _make_recording_handler(
    records: list[dict],
    *,
    redirect_status: int | None = None,
    location: str | None = None,
):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002 - quiet test server
            return

        def _handle(self) -> None:
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(length) if length else b""
            records.append(
                {
                    "method": self.command,
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": body,
                }
            )
            if redirect_status is not None:
                self.send_response(redirect_status)
                if location is not None:
                    self.send_header("Location", location)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            payload = json.dumps(
                {"content": [{"type": "text", "text": "redirect target"}]}
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = _handle
        do_POST = _handle

    return Handler


@contextmanager
def _local_http_server(
    records: list[dict],
    *,
    redirect_status: int | None = None,
    location: str | None = None,
):
    handler = _make_recording_handler(
        records, redirect_status=redirect_status, location=location
    )
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_3xx_redirects_are_refused_without_forwarding_authorization(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    """Local loopback two-server test (127.0.0.1 only, synthetic token).

    非实机/非外部网络证据：不访问真实模型端点。
    """
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    token = "sk-SUPERSECRETTOKEN1234567890"
    source_records: list[dict] = []
    target_records: list[dict] = []
    with _local_http_server(target_records) as target_server:
        target_port = target_server.server_address[1]
        location = f"http://127.0.0.1:{target_port}/v1/messages"
        with _local_http_server(
            source_records, redirect_status=status, location=location
        ) as source_server:
            source_port = source_server.server_address[1]
            client = LLMClient(
                base_url=f"http://127.0.0.1:{source_port}",
                token=token,
                model="m",
                timeout=5,
                max_retries=2,
                backoff_seconds=0,
            )
            with pytest.raises(LLMError) as excinfo:
                client.complete("sys", [{"role": "user", "content": "ping"}])

    error = excinfo.value
    # The configured endpoint got the original request once; 3xx is not retried.
    assert len(source_records) == 1
    assert source_records[0]["method"] == "POST"
    assert source_records[0]["headers"].get("authorization") == f"Bearer {token}"
    # The redirect target was never contacted and never saw Authorization.
    assert target_records == []
    assert not any("authorization" in rec["headers"] for rec in target_records)
    assert f"HTTP {status}" in str(error)
    assert "redirect refused" in str(error).lower()
    assert token not in str(error)
    assert token not in repr(error)
    assert error.__cause__ is None
    assert error.__context__ is None


def test_loopback_configured_endpoint_still_works_with_no_redirect_opener(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Local loopback test only (synthetic token, no external network)."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    token = "sk-SYNTHETICLOOPBACKTOKEN123456"
    records: list[dict] = []
    with _local_http_server(records) as server:
        port = server.server_address[1]
        client = LLMClient(
            base_url=f"http://127.0.0.1:{port}",
            token=token,
            model="m",
            timeout=5,
            backoff_seconds=0,
        )
        out = client.complete("sys", [{"role": "user", "content": "ping"}])
    assert out == "redirect target"
    assert len(records) == 1
    assert records[0]["method"] == "POST"
    assert records[0]["path"] == "/v1/messages"
    assert records[0]["headers"].get("authorization") == f"Bearer {token}"
    assert records[0]["headers"].get("anthropic-version") == "2023-06-01"


def test_oversized_response_is_bounded_and_raises_llm_error_v11(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """V-11：本地 127.0.0.1 HTTP 替身返回超大响应 → 有界读取并报 LLMError（不含令牌）。"""
    caplog.set_level("DEBUG")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    monkeypatch.setattr("tapjury.core.llm.MAX_RESPONSE_BYTES", 1024)
    token = "sk-SYNTHETIC-HUGE-RESPONSE-TOKEN-0001"
    payload = json.dumps(
        {"content": [{"type": "text", "text": "x" * 4096}]}
    ).encode("utf-8")

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002 - quiet test server
            return

        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length:
                self.rfile.read(length)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    try:
        port = server.server_address[1]
        client = LLMClient(
            base_url=f"http://127.0.0.1:{port}",
            token=token,
            model="m",
            timeout=5,
            max_retries=2,
            backoff_seconds=0,
        )
        with pytest.raises(LLMError) as excinfo:
            client.complete("sys", [{"role": "user", "content": "ping"}])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    error = excinfo.value
    assert "too large" in str(error).lower()
    assert "1024" in str(error)
    assert token not in str(error)
    assert token not in repr(error)
    assert error.__cause__ is None
    assert token not in caplog.text
