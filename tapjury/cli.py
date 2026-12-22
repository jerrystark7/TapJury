"""TapJury CLI entry point.

Placeholder written by TJLead (T-002). TJBridge replaces this module with the
real CLI (`run`, `retest`, `report`, `handle`, `stop`, `status`). The entry
point `tapjury.cli:main` and the exit codes in docs/contracts.md are frozen.
"""
from __future__ import annotations

import sys

from tapjury import __version__


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv in (["--version"], ["-V"]):
        print(f"tapjury {__version__}")
        return 0
    if not argv or argv[0] in ("-h", "--help"):
        print(f"tapjury {__version__} — CLI commands are implemented by TJBridge (T-007).")
        return 0
    print(f"tapjury: command not implemented yet: {argv[0]}", file=sys.stderr)
    return 3
