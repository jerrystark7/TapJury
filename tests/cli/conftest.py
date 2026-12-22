"""Shared fixtures for TapJury CLI unit tests (非实机证据 / NOT real-device evidence)."""
from __future__ import annotations

import os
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
    "TAPJURY_MODEL_CONFIG_FILE",
    "TAPJURY_MODEL_CONFIG_EPHEMERAL",
)

# Snapshot taken before the autouse fixture clears the LLM environment. Only
# the explicitly gated real-model e2e test (TAPJURY_LIVE_TESTS=1) restores
# these values; every other CLI test keeps the isolated empty environment.
ORIGINAL_LLM_ENV: dict[str, str] = {
    name: os.environ[name] for name in ENV_NAMES if name in os.environ
}


@pytest.fixture(autouse=True)
def clear_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
