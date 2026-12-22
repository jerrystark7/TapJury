"""Optional live LLM smoke test (real model client request, no browser).

Skipped unless ``TAPJURY_LIVE_TESTS=1`` (docs/contracts.md section 14). When
explicitly enabled but the endpoint/token/model configuration is missing, the
test is reported as skipped (BLOCKED) rather than faked as success. When
explicitly enabled and the real request fails, the test FAILS (it is never
masked as skipped). The API token is never printed or asserted as text.
"""
from __future__ import annotations

import os

import pytest

from tapjury.core.llm import LLMClient, LLMError


def test_live_llm_minimal_text_smoke() -> None:
    if os.environ.get("TAPJURY_LIVE_TESTS") != "1":
        pytest.skip("live tests disabled (set TAPJURY_LIVE_TESTS=1 to enable)")
    client = LLMClient.from_env()
    if not client.available:
        pytest.skip(f"BLOCKED: {client.unavailable_reason()}")
    failure: LLMError | None = None
    text = ""
    try:
        text = client.complete(
            "You are a minimal connectivity smoke test. Reply with valid text.",
            [{"role": "user", "content": "Reply with the single word: OK"}],
            max_tokens=16,
        )
    except LLMError as exc:
        failure = exc
    if failure is not None:
        pytest.fail(f"live model request failed: {failure}", pytrace=False)
    assert isinstance(text, str)
    assert text.strip()


def test_live_smoke_failure_semantics_with_fake_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """非实机证据：假客户端验证 n-04 语义（未开启/未配置 skip，请求失败 fail）。"""
    monkeypatch.delenv("TAPJURY_LIVE_TESTS", raising=False)
    with pytest.raises(pytest.skip.Exception):
        test_live_llm_minimal_text_smoke()

    monkeypatch.setenv("TAPJURY_LIVE_TESTS", "1")

    class MissingClient:
        available = False

        def unavailable_reason(self) -> str:
            return "模型不可用：未配置 X"

    monkeypatch.setattr(
        LLMClient, "from_env", classmethod(lambda cls: MissingClient())
    )
    with pytest.raises(pytest.skip.Exception):
        test_live_llm_minimal_text_smoke()

    class FailingClient:
        available = True

        def complete(self, system, messages, *, max_tokens=1024):
            raise LLMError("upstream down")

    monkeypatch.setattr(
        LLMClient, "from_env", classmethod(lambda cls: FailingClient())
    )
    with pytest.raises(pytest.fail.Exception) as excinfo:
        test_live_llm_minimal_text_smoke()
    assert "live model request failed" in str(excinfo.value)
