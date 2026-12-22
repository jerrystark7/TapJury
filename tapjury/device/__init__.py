"""Desktop/mobile device executors (TJDevice).

T-010 delivers the Freefall desktop adapter **skeleton** only: on this machine
Freefall.app is not installed and the required macOS permissions are not
granted to it, so no real desktop operation was run or verified. The desktop
platform stays ``not_verified``; see ``docs/device/freefall.md`` for the pinned
upstream commit, block evidence and recovery conditions.
"""
from .freefall import (
    DESKTOP_PLATFORM_STATUS,
    FREEFALL_MCP_TOOLS,
    FREEFALL_MODES,
    FREEFALL_PINNED_COMMIT,
    FREEFALL_UPSTREAM_REPO,
    FREEFALL_UPSTREAM_VERSION,
    FreefallActionError,
    FreefallBackend,
    FreefallExecutor,
    FreefallExecutorError,
    FreefallFrame,
    FreefallReadiness,
    FreefallSession,
    FreefallUnavailableError,
    action_to_freefall_lines,
    normalize_freefall_key,
    platform_support_declaration,
    probe_freefall_readiness,
)

__all__ = [
    "DESKTOP_PLATFORM_STATUS",
    "FREEFALL_MCP_TOOLS",
    "FREEFALL_MODES",
    "FREEFALL_PINNED_COMMIT",
    "FREEFALL_UPSTREAM_REPO",
    "FREEFALL_UPSTREAM_VERSION",
    "FreefallActionError",
    "FreefallBackend",
    "FreefallExecutor",
    "FreefallExecutorError",
    "FreefallFrame",
    "FreefallReadiness",
    "FreefallSession",
    "FreefallUnavailableError",
    "action_to_freefall_lines",
    "normalize_freefall_key",
    "platform_support_declaration",
    "probe_freefall_readiness",
]
