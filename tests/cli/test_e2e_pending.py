"""Placeholder for real-Chrome + real-model end-to-end CLI acceptance.

These tests are intentionally skipped until T-004 (``tapjury.web.WebExecutor``)
and T-006 (``tapjury.report.build``) are merged into this branch. When they are
available, replace the skips with real runs against ``samples/notes-app``:
A (good) 3/3 PASS with no false positives, B (buggy) N-03 FAIL as one P0
data_loss issue, and C (fixed) retest of N-03 ``verified_resolved`` while the
original run directory stays byte-identical.

非实机证据 / NOT real-device evidence: nothing in this module currently runs;
skipped tests do not count as real UI or real model evidence.
"""
from __future__ import annotations

import pytest

PENDING_REASON = (
    "真实 Chrome + 真实模型端到端 CLI 验收待 T-004（tapjury.web.WebExecutor）与 "
    "T-006（tapjury.report.build）合入后补跑；当前仅为 skip 占位，不构成实机证据"
)


@pytest.mark.skip(reason=PENDING_REASON)
def test_e2e_real_chrome_good_plan_all_pass(tmp_path) -> None:  # pragma: no cover - skipped
    raise AssertionError("pending T-004/T-006 merge")


@pytest.mark.skip(reason=PENDING_REASON)
def test_e2e_real_chrome_buggy_plan_fail_n03_and_fixed_retest(tmp_path) -> None:  # pragma: no cover - skipped
    raise AssertionError("pending T-004/T-006 merge")
