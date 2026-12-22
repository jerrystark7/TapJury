"""TapJury report package (TJReport, T-006).

Public API (docs/contracts.md sections 8-10):

- ``build_run_report(run_dir)``: build ``report.json`` / ``report.md`` for a run.
- ``build_retest_report(new_run_dir, original_run_dir)``: build the new run's
  report with ``comparison`` against the original run, without modifying any
  file in ``original_run_dir``.
- ``ReportError``: invalid/missing run artifacts.
- ``render_markdown(report)``: deterministic Markdown rendering from a report dict.
"""
from __future__ import annotations

from tapjury.report.build import (
    ReportError,
    build_retest_report,
    build_run_report,
)
from tapjury.report.render import render_markdown

__all__ = [
    "ReportError",
    "build_retest_report",
    "build_run_report",
    "render_markdown",
]
