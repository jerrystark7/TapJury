"""Unit tests for tapjury.core.llm using fake HTTP transports.

非实机证据 / NOT evidence from a real browser or real product. These tests
exercise the Anthropic Messages-compatible client against in-process fake
``urlopen`` responses; they do not call a real model endpoint.
"""
from __future__ import annotations

import http.client
import io
import json
import urllib.error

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

    monkeypatch.setattr("urllib.request.urlopen", failing_urlopen)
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

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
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

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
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

    monkeypatch.setattr("urllib.request.urlopen", always_500)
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

    monkeypatch.setattr("urllib.request.urlopen", bad_request)
    with pytest.raises(LLMError):
        client.complete("s", [{"role": "user", "content": "x"}])
    assert calls["n"] == 1


def test_connection_errors_retry_then_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def conn_error(request, timeout=None):
        calls["n"] += 1
        raise urllib.error.URLError("connection refused tok-secret")

    monkeypatch.setattr("urllib.request.urlopen", conn_error)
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

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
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

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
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

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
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

    monkeypatch.setattr("urllib.request.urlopen", always_fail)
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

    monkeypatch.setattr("urllib.request.urlopen", client_error)
    client = LLMClient(
        base_url="https://api.example.test", token="t", model="m", backoff_seconds=0
    )
    with pytest.raises(LLMError):
        client.complete("s", [{"role": "user", "content": "x"}])
    assert calls["n"] == 1
