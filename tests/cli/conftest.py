"""Shared fixtures for TapJury CLI unit tests (非实机证据 / NOT real-device evidence)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

CLI_TESTS_DIR = Path(__file__).resolve().parent
if str(CLI_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(CLI_TESTS_DIR))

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
def clear_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
