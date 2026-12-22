"""Optional live LLM smoke test (real model client request, no browser).

Skipped unless ``TAPJURY_LIVE_TESTS=1`` (docs/contracts.md section 14). When
enabled but the endpoint/token/model configuration is missing, the test is
reported as skipped (BLOCKED) rather than faked as success. The API token is
never printed or asserted as text.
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
    try:
        text = client.complete(
            "You are a minimal connectivity smoke test. Reply with valid text.",
            [{"role": "user", "content": "Reply with the single word: OK"}],
            max_tokens=16,
        )
    except LLMError as exc:
        pytest.skip(f"BLOCKED: live model request failed: {exc}")
    assert isinstance(text, str)
    assert text.strip()
