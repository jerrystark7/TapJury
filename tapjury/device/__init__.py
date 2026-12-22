"""Desktop/mobile device executors (TJDevice).

T-010 delivers the Freefall desktop adapter **skeleton** only: on this machine
Freefall.app is not installed and the required macOS permissions are not
granted to it, so no real desktop operation was run or verified. The desktop
platform stays ``blocked``/``not_verified`` (never ``ready`` until a real
backend and real run evidence exist); see ``docs/device/freefall.md`` for the
pinned upstream commit, block evidence and recovery conditions.

T-018 adds ``capabilities()``: the data source for ``GET /api/apps/capabilities``
(contracts-live.md §8), read-only and side-effect free. T-029 v2 extends each
platform entry with ``missing`` / ``next_step`` / ``details`` / ``verified``
and adds the top-level ``local_executor`` connection-semantics data (see
``docs/device/capabilities.md``); production never reports ``verified=True``.
"""
from .capabilities import (
    CAPABILITY_PLATFORMS,
    CAPABILITY_STATUSES,
    DESKTOP_VIA,
    FREE_FALL_BACKEND_VERIFIED,
    MOBILE_VIA,
    capabilities,
    desktop_capability,
)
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
    "CAPABILITY_PLATFORMS",
    "CAPABILITY_STATUSES",
    "DESKTOP_PLATFORM_STATUS",
    "DESKTOP_VIA",
    "FREEFALL_MCP_TOOLS",
    "FREEFALL_MODES",
    "FREEFALL_PINNED_COMMIT",
    "FREEFALL_UPSTREAM_REPO",
    "FREEFALL_UPSTREAM_VERSION",
    "FREE_FALL_BACKEND_VERIFIED",
    "FreefallActionError",
    "FreefallBackend",
    "FreefallExecutor",
    "FreefallExecutorError",
    "FreefallFrame",
    "FreefallReadiness",
    "FreefallSession",
    "FreefallUnavailableError",
    "MOBILE_VIA",
    "action_to_freefall_lines",
    "capabilities",
    "desktop_capability",
    "normalize_freefall_key",
    "platform_support_declaration",
    "probe_freefall_readiness",
]
