"""TapJury real-Chrome web executor (TJWeb).

Public surface (docs/contracts.md section 4)::

    from tapjury.web import WebExecutor
    executor = WebExecutor(run_dir, target)       # target.platform == "web"
    session = executor.start_session(case, user)  # thread-safe; one Chrome profile per case
    obs = session.observe(step)
    result = session.act(action, step)
    session.stop(); session.close()

Implementation notes, upstream reuse and dependency list live in
``tapjury.web.executor``, ``tapjury.web.jev`` and ``tapjury/web/snapshot.js``.
The Jev Ultrafast action-selection adapter is importable as
``from tapjury.web.jev import JevActionSelector, JevConfig`` (it is not part of
the shared executor contract and has no default credentials).
"""
from __future__ import annotations

from tapjury.web.executor import (
    WebExecutor,
    WebExecutorError,
    WebSession,
    chrome_available,
    encode_seed,
    entry_with_seed,
)

__all__ = [
    "WebExecutor",
    "WebExecutorError",
    "WebSession",
    "chrome_available",
    "encode_seed",
    "entry_with_seed",
]
