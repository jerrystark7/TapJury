"""Run directory layout (owned by TJLead). See docs/contracts.md section 4."""
from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_RUNS_DIRNAME = ".tapjury/runs"
# A run id is used as a single directory name under --runs-dir.
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def is_safe_run_id(value: Any) -> bool:
    return (
        isinstance(value, str)
        and bool(RUN_ID_RE.fullmatch(value))
        and ".." not in value
    )


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_now_ms() -> str:
    """UTC ISO-8601 timestamp with millisecond precision (v3)."""
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def epoch_ms() -> int:
    """Current UTC time as integer Unix epoch milliseconds (v3)."""
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def new_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"r-{stamp}-{secrets.token_hex(2)}"


@dataclass(frozen=True)
class RunPaths:
    run_dir: Path

    def __init__(self, run_dir: Path | str) -> None:
        object.__setattr__(self, "run_dir", Path(run_dir))

    @property
    def plan(self) -> Path:
        return self.run_dir / "plan.json"

    @property
    def run_meta(self) -> Path:
        return self.run_dir / "run.json"

    @property
    def verdicts(self) -> Path:
        return self.run_dir / "verdicts.json"

    @property
    def report_json(self) -> Path:
        return self.run_dir / "report.json"

    @property
    def report_md(self) -> Path:
        return self.run_dir / "report.md"

    @property
    def control(self) -> Path:
        return self.run_dir / "control.json"

    @property
    def handled(self) -> Path:
        return self.run_dir / "handled.json"

    @property
    def sessions_dir(self) -> Path:
        return self.run_dir / "sessions"

    @property
    def evidence_dir(self) -> Path:
        return self.run_dir / "evidence"

    @property
    def browser_dir(self) -> Path:
        return self.run_dir / "browser"

    def session_dir(self, case_id: str) -> Path:
        return self.sessions_dir / case_id

    def trace_path(self, case_id: str) -> Path:
        return self.session_dir(case_id) / "trace.jsonl"

    def session_meta(self, case_id: str) -> Path:
        return self.session_dir(case_id) / "session.json"

    def case_evidence_dir(self, case_id: str) -> Path:
        return self.evidence_dir / case_id

    def screenshot_rel(self, case_id: str, step: int) -> str:
        return f"evidence/{case_id}/step-{step:04d}.png"

    def screenshot_path(self, case_id: str, step: int) -> Path:
        return self.run_dir / self.screenshot_rel(case_id, step)

    def browser_profile_dir(self, case_id: str) -> Path:
        return self.browser_dir / case_id
