"""Local TapJury web service (T-013, owned by TJLead).

Implements docs/contracts-live.md section 4: static hosting of ``web/``, the
frozen ``/api/*`` endpoints, SSE live event streaming, run subprocesses and
the local-only target/safety boundaries. Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import importlib
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlsplit

from tapjury import __version__
from tapjury.shared.live import (
    DEFAULT_SERVER_HOST,
    DEFAULT_SERVER_PORT,
    live_events_path,
    read_events,
)
from tapjury.shared.models import LOCAL_HOSTS, Plan, PlanError, is_safe_identifier
from tapjury.shared.paths import is_safe_run_id, new_run_id, utc_now

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WEB_DIR = REPO_ROOT / "web"
DEFAULT_REPLAY_DIR = REPO_ROOT / "samples" / "replay-demo"
ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
ANALYSIS_ID_RE = re.compile(r"^an-[0-9a-f]{8}$")
ISSUE_ID_RE = re.compile(r"^[IU]-\d{1,4}$")
MAX_BODY_BYTES = 2 * 1024 * 1024
FINAL_STATUSES = ("completed", "stopped", "error")
RUN_STATIC_TOP = frozenset(
    {"report.json", "report.md", "plan.json", "run.json", "verdicts.json", "handled.json"}
)
RUN_STATIC_DIRS = frozenset({"evidence", "sessions", "live"})

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


PUBLIC_MODEL_ALLOWED_HOSTS: dict[str, frozenset[str]] = {
    "deepseek": frozenset({"api.deepseek.com"}),
    "jev": frozenset({"api.typesafe.ai"}),
}


@dataclass
class ServerConfig:
    host: str = DEFAULT_SERVER_HOST
    port: int = DEFAULT_SERVER_PORT
    runs_dir: Path = Path(".tapjury/runs")
    allow_remote: bool = False
    replay_dir: Path | None = DEFAULT_REPLAY_DIR
    web_dir: Path = DEFAULT_WEB_DIR
    # Public deployment mode (contracts-v3 §4): sessions + owner checks,
    # per-run user credentials only, no developer env credentials for children,
    # public-IP-only targets.
    public_mode: bool = False

    def __post_init__(self) -> None:
        # Absolute paths: child processes use cwd=REPO_ROOT, so relative dirs
        # must be resolved against the server's own cwd once (T-020 U-03).
        self.runs_dir = Path(self.runs_dir).expanduser().resolve()
        self.web_dir = Path(self.web_dir).expanduser().resolve()
        if self.replay_dir is not None:
            self.replay_dir = Path(self.replay_dir).expanduser().resolve()
        raw_origins = os.environ.get("TAPJURY_PUBLIC_ORIGIN", "")
        origins: list[str] = []
        for item in raw_origins.split(","):
            value = item.strip().rstrip("/")
            parsed = urlsplit(value)
            if parsed.scheme in ("http", "https") and parsed.hostname and not parsed.query:
                origins.append(value)
        self.public_origins = tuple(origins)
        self.public_max_runs = max(1, _env_int("TAPJURY_PUBLIC_MAX_RUNS", 1))
        self.public_max_users = max(1, min(5, _env_int("TAPJURY_PUBLIC_MAX_USERS", 5)))
        self.public_max_cases = max(1, _env_int("TAPJURY_PUBLIC_MAX_CASES", 6))
        self.public_max_total_cases = max(self.public_max_cases, _env_int("TAPJURY_PUBLIC_MAX_TOTAL_CASES", 10))
        self.public_max_steps = max(1, _env_int("TAPJURY_PUBLIC_MAX_STEPS", 30))
        self.public_rate_limit = max(1, _env_int("TAPJURY_PUBLIC_RATE_LIMIT", 8))
        self.public_rate_window = max(10, _env_int("TAPJURY_PUBLIC_RATE_WINDOW", 300))
        self.public_run_ttl_hours = max(0.1, _env_float("TAPJURY_PUBLIC_RUN_TTL_HOURS", 12.0))
        self.public_max_analyze = max(1, _env_int("TAPJURY_PUBLIC_MAX_ANALYZE", 1))
        self.public_pending_timeout = max(30, _env_int("TAPJURY_PUBLIC_PENDING_TIMEOUT", 600))

    @property
    def public_hosts(self) -> frozenset[str]:
        return frozenset(
            _normalized_hostname(urlsplit(origin).hostname or "") for origin in self.public_origins
        )

    @property
    def analyses_dir(self) -> Path:
        return self.runs_dir.parent / "analyses"

    @property
    def logs_dir(self) -> Path:
        return self.runs_dir.parent / "logs"

    @property
    def secrets_dir(self) -> Path:
        return self.runs_dir.parent / "secrets"

    @property
    def sessions_dir(self) -> Path:
        return self.runs_dir.parent / "sessions"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _safe_join(base: Path, rel: str) -> Path | None:
    """Resolve rel under base; return None for traversal, absolute paths or non-files."""
    if not rel or rel.startswith("/") or "\\" in rel or "\x00" in rel:
        return None
    parts = [part for part in rel.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return None
    try:
        base_resolved = base.resolve()
        target = (base_resolved / "/".join(parts)).resolve()
    except OSError:
        return None
    if not target.is_relative_to(base_resolved) or not target.is_file():
        return None
    return target


def _derive_status(meta: dict[str, Any] | None) -> str:
    if not meta:
        return "queued"
    if not meta.get("finished_at"):
        return "running"
    status = str(meta.get("status") or "")
    return status if status in FINAL_STATUSES else (status or "error")


def _host_from_header(host_header: str) -> str:
    value = (host_header or "").strip()
    if not value:
        return ""
    if value.startswith("["):
        end = value.find("]")
        return value[1:end].lower() if end != -1 else value.lower()
    return value.split(":")[0].lower()


def _normalized_hostname(value: str) -> str:
    """Canonical hostname for self-target comparisons (N-16).

    Lowercases, maps Unicode dot variants to '.', strips trailing dots and
    applies IDNA so ``tap.example.com.`` / full-width dots cannot slip past
    the public-host equality check.
    """
    host = str(value or "").strip()
    for dot in ("\u3002", "\uff0e", "\uff61"):
        host = host.replace(dot, ".")
    host = host.rstrip(".").lower()
    if not host:
        return ""
    try:
        host = host.encode("idna").decode("ascii").rstrip(".").lower()
    except Exception:
        pass
    return host


def _is_loopback_url(url: str) -> bool:
    parsed = urlsplit(url)
    return parsed.scheme in ("http", "https") and (parsed.hostname or "") in LOCAL_HOSTS


# ---------------------------------------------------------------------------
# v3: sessions, public targets, per-run model credentials
# ---------------------------------------------------------------------------

SESSION_COOKIE = "tj_session"
DEV_CREDENTIAL_ENV_PREFIXES = ("TAPJURY_LLM_", "ANTHROPIC_")
DEV_CREDENTIAL_ENV_KEYS = frozenset(
    {"DEEPSEEK_API_KEY", "JEV_API_KEY", "TYPESAFE_API_KEY", "OPENAI_API_KEY"}
)
MODEL_CONFIG_FIELDS = ("api_key", "model", "base_url", "endpoint")
MAX_SECRET_FIELD_LEN = 8192


def _sign_session(secret: bytes, session_id: str) -> str:
    return hmac.new(secret, session_id.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def _make_session_cookie_value(secret: bytes, session_id: str) -> str:
    return f"{session_id}.{_sign_session(secret, session_id)}"


def _verify_session_cookie(secret: bytes, value: str) -> str | None:
    if not isinstance(value, str) or "." not in value:
        return None
    session_id, signature = value.rsplit(".", 1)
    if not re.fullmatch(r"[0-9a-f]{16,64}", session_id):
        return None
    expected = _sign_session(secret, session_id)
    if hmac.compare_digest(expected, signature):
        return session_id
    return None


def _parse_model_config_payload(
    raw: Any,
) -> tuple[dict[str, dict[str, str]] | None, str | None]:
    """Validate a client model_config payload without echoing any secret."""
    if raw is None:
        return None, None
    if not isinstance(raw, dict):
        return None, "model_config must be an object"
    result: dict[str, dict[str, str]] = {}
    for provider, value in raw.items():
        if provider not in ("deepseek", "jev"):
            return None, f"unsupported model provider: {provider!r}"
        if value is None or value == {}:
            continue
        if not isinstance(value, dict):
            return None, f"model_config.{provider} must be an object"
        cleaned: dict[str, str] = {}
        for field_name in MODEL_CONFIG_FIELDS:
            item = value.get(field_name)
            if item is None:
                continue
            if not isinstance(item, str) or len(item) > MAX_SECRET_FIELD_LEN:
                return None, f"model_config.{provider}.{field_name} is invalid"
            if item:
                cleaned[field_name] = item
        if not cleaned.get("api_key"):
            return None, f"model_config.{provider}.api_key is required"
        result[provider] = cleaned
    return result, None


def _is_public_ip(address: str) -> bool:
    from tapjury.shared.safety import is_public_ip

    return is_public_ip(address)


def _resolve_public_host(hostname: str) -> bool:
    """Resolve hostname and require every address to be public unicast."""
    from tapjury.shared.safety import resolve_public_host

    return resolve_public_host(hostname, getaddrinfo=socket.getaddrinfo)


def _validate_public_model_config(
    model_config: dict[str, dict[str, str]] | None, config: ServerConfig
) -> tuple[int, str, str] | None:
    """Public mode only sends credentials to the trusted provider endpoints (T-032 V-02)."""
    if not config.public_mode or not model_config:
        return None
    for provider, values in model_config.items():
        allowed = PUBLIC_MODEL_ALLOWED_HOSTS.get(provider, frozenset())
        for key in ("base_url", "endpoint"):
            raw = (values or {}).get(key)
            if not raw:
                continue
            parsed = urlsplit(raw)
            if (
                parsed.scheme != "https"
                or (parsed.hostname or "") not in allowed
                or parsed.username
                or parsed.password
                or parsed.query
            ):
                return (
                    400,
                    "model_endpoint_not_allowed",
                    "公网模式只允许向受信任的供应商地址发送凭据（DeepSeek: api.deepseek.com；Jev: api.typesafe.ai）",
                )
    return None


def _validate_public_target(url: str) -> bool:
    if not isinstance(url, str):
        return False
    raw = url.strip()
    if not raw or raw != url or "\\" in raw:
        return False
    if any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in raw):
        return False
    parsed = urlsplit(raw)
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        port = parsed.port
    except ValueError:
        return False
    if port is not None and not 1 <= port <= 65535:
        return False
    return _resolve_public_host(parsed.hostname)


def _origin_allowed(origin: str) -> bool:
    """CSRF guard: only loopback origins may call the state-changing API."""
    if not isinstance(origin, str) or not origin.strip() or origin == "null":
        return False
    parsed = urlsplit(origin.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    if parsed.hostname not in LOCAL_HOSTS:
        return False
    return not (parsed.path not in ("", "/") or parsed.query or parsed.fragment)


def _validate_max_steps(body: dict[str, Any]) -> tuple[int | None, str | None]:
    value = body.get("max_steps")
    if value is None:
        return None, None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 200:
        return None, "max_steps must be an integer between 1 and 200"
    return value, None


def _authorize_plan(plan: Plan, config: ServerConfig) -> tuple[int, str, str] | None:
    """Reject remote targets when the server itself was not started with --allow-remote."""
    if config.allow_remote:
        return None
    if plan.safety.allow_remote:
        return (
            403,
            "remote_not_allowed",
            "计划声明 safety.allow_remote=true，但服务端未启用 --allow-remote 授权",
        )
    target = plan.target
    if target is not None:
        hostname = urlsplit(target.entry).hostname or ""
        if hostname not in LOCAL_HOSTS:
            return (
                403,
                "remote_not_allowed",
                "非回环目标需要在启动服务时显式传入 --allow-remote 授权",
            )
        for origin in plan.safety.allowed_origins:
            if (urlsplit(origin).hostname or "") not in LOCAL_HOSTS:
                return (
                    403,
                    "remote_not_allowed",
                    "计划的 allowed_origins 含非回环来源，但服务端未启用 --allow-remote 授权",
                )
    return None


def _run_rel_allowed(rel: str) -> bool:
    parts = [part for part in rel.split("/") if part]
    if not parts or any(part in ("..", ".") for part in parts):
        return False
    if len(parts) == 1:
        return parts[0] in RUN_STATIC_TOP
    return parts[0] in RUN_STATIC_DIRS


def _run_dir_for(config: ServerConfig, run_id: str) -> tuple[Path, str] | None:
    if not is_safe_run_id(run_id):
        return None
    real = config.runs_dir / run_id
    if (real / "run.json").is_file():
        return real, "run"
    replay = config.replay_dir
    if replay is not None:
        meta = _read_json(replay / "run.json")
        if meta and meta.get("run_id") == run_id:
            return replay, "replay"
    return None


def _run_entry(config: ServerConfig, run_dir: Path, source: str) -> dict[str, Any]:
    meta = _read_json(run_dir / "run.json") or {}
    report = _read_json(run_dir / "report.json")
    events_file = live_events_path(run_dir)
    events = read_events(run_dir, 0) if events_file.is_file() else []
    counts = report.get("counts") if isinstance(report, dict) else None
    must_total = None
    if isinstance(counts, dict):
        must_total = counts.get("must_total")
    if must_total is None:
        planned = meta.get("cases_planned")
        if isinstance(planned, list):
            must_total = len(planned)
    return {
        "run_id": meta.get("run_id") or run_dir.name,
        "status": _derive_status(meta),
        "started_at": meta.get("started_at"),
        "finished_at": meta.get("finished_at"),
        "product": meta.get("product"),
        "must_total": must_total,
        "counts": counts,
        "retest_of": meta.get("retest_of"),
        "has_live": bool(events),
        "has_report": isinstance(report, dict),
        "source": source,
    }


def _detail_for(config: ServerConfig, run_dir: Path, source: str) -> dict[str, Any]:
    meta = _read_json(run_dir / "run.json") or {}
    report = _read_json(run_dir / "report.json")
    events_file = live_events_path(run_dir)
    events = read_events(run_dir, 0) if events_file.is_file() else []
    # Actual runtime facts recorded in run.json (never inferred from the plan).
    runtime: dict[str, Any] = {}
    raw_runtime = meta.get("runtime")
    if (
        isinstance(raw_runtime, dict)
        and isinstance(raw_runtime.get("executor"), str)
        and raw_runtime["executor"].strip()
    ):
        runtime["executor"] = raw_runtime["executor"].strip()[:40]
    if "executor" not in runtime:
        product_meta = meta.get("product")
        environment_value = (
            str(product_meta.get("environment") or "local")
            if isinstance(product_meta, dict)
            else "local"
        )
        runtime["executor"] = "local-chrome" if environment_value in ("local", "") else environment_value
    raw_model_mode = meta.get("model_mode")
    if raw_model_mode is None and isinstance(raw_runtime, dict):
        raw_model_mode = raw_runtime.get("model_mode")
    if isinstance(raw_model_mode, str) and raw_model_mode.strip():
        runtime["model_mode"] = raw_model_mode.strip()[:40]
    return {
        "run_id": meta.get("run_id") or run_dir.name,
        "status": _derive_status(meta),
        "pending": False,
        "finished_at": meta.get("finished_at"),
        "started_at": meta.get("started_at"),
        "live": {"available": bool(events), "last_seq": events[-1]["seq"] if events else 0},
        "report_available": isinstance(report, dict),
        "counts": report.get("counts") if isinstance(report, dict) else None,
        "retest_of": meta.get("retest_of"),
        "product": meta.get("product"),
        "runtime": runtime,
        "source": source,
    }


# ---------------------------------------------------------------------------
# Subprocess spawning (module-level so tests can patch)
# ---------------------------------------------------------------------------

def write_run_secrets(config: ServerConfig, run_id: str, model_config: dict[str, dict[str, str]]) -> Path:
    """Write per-run user model credentials to a 0600 file outside the repo/runs."""
    directory = config.secrets_dir
    directory.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass
    # Best-effort backstop: remove stale per-run secret files older than 24h.
    cutoff = time.time() - 86400
    try:
        for old in directory.glob("r-*.json"):
            try:
                if old.stat().st_mtime < cutoff:
                    old.unlink()
            except OSError:
                pass
    except OSError:
        pass
    payload: dict[str, Any] = {"schema_version": 1, "run_id": run_id}
    payload["deepseek"] = model_config.get("deepseek")
    payload["jev"] = model_config.get("jev")
    payload["model_mode"] = "deepseek+jev" if model_config.get("jev") else "deepseek"
    path = directory / f"{run_id}.json"
    tmp = directory / f".{run_id}.{os.getpid()}.{threading.get_ident()}.tmp"
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False))
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        os.chmod(path, 0o600)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
    return path


def _child_env(config: ServerConfig, env_extra: dict[str, str] | None) -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault("PYTHONUNBUFFERED", "1")
    if config.public_mode:
        for key in list(env.keys()):
            if key in DEV_CREDENTIAL_ENV_KEYS or key.startswith(DEV_CREDENTIAL_ENV_PREFIXES):
                env.pop(key, None)
        env.pop("TAPJURY_MODEL_CONFIG_FILE", None)
        env.pop("TAPJURY_MODEL_CONFIG_EPHEMERAL", None)
    if env_extra:
        env.update(env_extra)
    return env


def spawn_plan_run(
    config: ServerConfig,
    plan_path: Path,
    run_id: str,
    max_steps: int | None = None,
    env_extra: dict[str, str] | None = None,
) -> None:
    cmd = [
        sys.executable,
        "-m",
        "tapjury",
        "run",
        "--plan",
        str(plan_path),
        "--runs-dir",
        str(config.runs_dir),
        "--run-id",
        run_id,
    ]
    if max_steps is not None:
        cmd.extend(["--max-steps", str(max_steps)])
    _spawn(config, run_id, cmd, env_extra=env_extra)


def spawn_retest_run(
    config: ServerConfig,
    original_dir: Path,
    case_id: str,
    target_version: str,
    entry: str | None,
    run_id: str,
    max_steps: int | None = None,
    env_extra: dict[str, str] | None = None,
) -> None:
    cmd = [
        sys.executable,
        "-m",
        "tapjury",
        "retest",
        "--run",
        str(original_dir),
        "--case",
        case_id,
        "--target-version",
        target_version,
        "--runs-dir",
        str(config.runs_dir),
        "--run-id",
        run_id,
    ]
    if entry:
        cmd.extend(["--entry", entry])
    if max_steps is not None:
        cmd.extend(["--max-steps", str(max_steps)])
    _spawn(config, run_id, cmd, env_extra=env_extra)


def _spawn(
    config: ServerConfig,
    run_id: str,
    cmd: list[str],
    env_extra: dict[str, str] | None = None,
) -> None:
    logs = config.logs_dir
    logs.mkdir(parents=True, exist_ok=True)
    env = _child_env(config, env_extra)
    with (logs / f"{run_id}.log").open("ab") as log:
        subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            env=env,
            start_new_session=True,
        )


def rebuild_report(run_dir: Path) -> dict[str, Any]:
    from tapjury.report.build import build_run_report

    return build_run_report(run_dir)


# ---------------------------------------------------------------------------
# HTTP server
# ---------------------------------------------------------------------------

class TapJuryServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, config: ServerConfig) -> None:
        self.config = config
        self._pending: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()
        self._handle_lock = threading.Lock()
        self._analysis_runs: dict[str, str] = {}
        self._pending_stops: dict[str, str | None] = {}
        self._rate: dict[tuple[Any, ...], list[float]] = {}
        self._active_analyzes = 0
        env_secret = os.environ.get("TAPJURY_SESSION_SECRET", "").strip()
        self.session_secret = env_secret.encode("utf-8") if env_secret else secrets.token_bytes(32)
        super().__init__((config.host, config.port), TapJuryHandler)
        if config.public_mode:
            try:
                self.cleanup_expired()
            except Exception:
                pass
            threading.Thread(target=self._ttl_loop, daemon=True).start()

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Avoid noisy tracebacks (with local paths) for dropped connections."""
        exc = sys.exc_info()[1]
        if isinstance(
            exc,
            (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError),
        ):
            return
        name = type(exc).__name__ if exc is not None else "error"
        try:
            sys.stderr.write(f"tapjury server: request handling failed ({name})\n")
        except Exception:
            pass

    # -- v3.1 public-mode resource governance (T-032 V-04) ------------------
    def _rate_events(self, key: tuple[Any, ...], now: float, window: float) -> list[float]:
        return [t for t in self._rate.get(key, []) if now - t < window]

    def _prune_rate_locked(self, now: float, window: float) -> None:
        horizon = max(window, float(self.config.public_rate_window))
        for key in list(self._rate.keys()):
            events = [t for t in self._rate[key] if now - t < horizon]
            if events:
                self._rate[key] = events
            else:
                self._rate.pop(key, None)
        # Defensive cap: never let the rate table grow without bound (N-03).
        if len(self._rate) > 4096:
            ordered = sorted(self._rate.items(), key=lambda kv: max(kv[1]) if kv[1] else 0.0)
            for key, _events in ordered[: len(self._rate) - 4096]:
                self._rate.pop(key, None)

    def allow_rate(self, session_id: str, bucket: str, limit: int, window: float) -> bool:
        now = time.monotonic()
        key = (session_id or "anon", bucket)
        with self._lock:
            events = self._rate_events(key, now, window)
            if len(events) >= limit:
                self._rate[key] = events
                return False
            events.append(now)
            self._rate[key] = events
            return True

    def allow_rate_client(
        self,
        session_id: str,
        client_ip: str,
        bucket: str,
        limit: int,
        window: float,
    ) -> bool:
        """Rate-limit by both session and real client IP (N-03).

        Cookie-less or cookie-rotating clients still share the per-IP bucket,
        so rotating cookies cannot multiply a client's request budget.
        """
        now = time.monotonic()
        keys: list[tuple[Any, ...]] = []
        if session_id:
            keys.append(("sess", session_id, bucket))
        if client_ip:
            keys.append(("ip", client_ip, bucket))
        if not keys:
            keys = [("anon", bucket)]
        with self._lock:
            self._prune_rate_locked(now, window)
            observed: list[tuple[tuple[Any, ...], list[float]]] = []
            for key in keys:
                events = self._rate_events(key, now, window)
                if len(events) >= limit:
                    self._rate[key] = events
                    return False
                observed.append((key, events))
            for key, events in observed:
                events.append(now)
                self._rate[key] = events
            return True

    def acquire_analyze_slot(self) -> bool:
        with self._lock:
            if self._active_analyzes >= self.config.public_max_analyze:
                return False
            self._active_analyzes += 1
            return True

    def release_analyze_slot(self) -> None:
        with self._lock:
            self._active_analyzes = max(0, self._active_analyzes - 1)

    def reconcile_pending(self, now: float | None = None) -> None:
        """Reclaim pending entries whose run dir exists or that went stale (N-02)."""
        current = time.time() if now is None else now
        timeout = float(self.config.public_pending_timeout)
        with self._lock:
            for pending_id, entry in list(self._pending.items()):
                if _run_dir_for(self.config, pending_id) is not None:
                    self._pending.pop(pending_id, None)
                    continue
                queued_ts = entry.get("queued_ts")
                if isinstance(queued_ts, (int, float)) and current - float(queued_ts) > timeout:
                    self._pending.pop(pending_id, None)

    def count_active_runs(self) -> int:
        self.reconcile_pending()
        with self._lock:
            active = len(self._pending)
        try:
            children = list(self.config.runs_dir.iterdir()) if self.config.runs_dir.is_dir() else []
        except OSError:
            children = []
        for child in children:
            if not child.is_dir():
                continue
            meta = _read_json(child / "run.json")
            if meta and _derive_status(meta) == "running":
                active += 1
        return active

    def cleanup_expired(self, now: float | None = None) -> int:
        """Remove public-mode run/analysis artifacts older than the TTL."""
        config = self.config
        if not config.public_mode:
            return 0
        current = time.time() if now is None else now
        self.reconcile_pending(current)
        cutoff = current - config.public_run_ttl_hours * 3600.0
        running_grace = 3600.0
        removed = 0
        try:
            run_dirs = list(config.runs_dir.iterdir()) if config.runs_dir.is_dir() else []
        except OSError:
            run_dirs = []
        for child in run_dirs:
            if not child.is_dir() or not is_safe_run_id(child.name):
                continue
            try:
                mtime = child.stat().st_mtime
                if mtime >= cutoff:
                    continue
                meta = _read_json(child / "run.json")
                if meta and _derive_status(meta) == "running" and mtime >= cutoff - running_grace:
                    continue  # still running within grace; never delete live runs (N-09)
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
                for extra in (
                    config.sessions_dir / f"{child.name}.json",
                    config.secrets_dir / f"{child.name}.json",
                    config.analyses_dir / f"{child.name}.plan.json",
                ):
                    try:
                        if extra.is_file():
                            extra.unlink()
                    except OSError:
                        pass
            except OSError:
                pass
        for directory, patterns in (
            (config.analyses_dir, ("an-*.json", "r-*.plan.json")),
            (config.secrets_dir, ("r-*.json",)),
            (config.sessions_dir, ("r-*.json",)),
            (config.logs_dir, ("*.log",)),
        ):
            try:
                files = list(directory.iterdir()) if directory.is_dir() else []
            except OSError:
                files = []
            for item in files:
                try:
                    if item.is_file() and item.stat().st_mtime < cutoff:
                        item.unlink()
                except OSError:
                    pass
        return removed

    def _ttl_loop(self) -> None:
        while True:
            time.sleep(60.0)
            try:
                self.cleanup_expired()
            except Exception:
                pass

    # -- v3: per-session ownership registry --------------------------------
    def owner_of(self, run_id: str) -> str | None:
        if not is_safe_run_id(run_id):
            return None
        stored = _read_json(self.config.sessions_dir / f"{run_id}.json")
        if stored and isinstance(stored.get("session_id"), str):
            return str(stored["session_id"])
        return None

    def record_owner(self, run_id: str, session_id: str) -> None:
        if not session_id or not is_safe_run_id(run_id):
            return
        try:
            _atomic_write_json(
                self.config.sessions_dir / f"{run_id}.json",
                {"run_id": run_id, "session_id": session_id, "created_at": utc_now()},
            )
        except OSError:
            pass

    def analysis_owner_of(self, analysis_id: str) -> str | None:
        if not ANALYSIS_ID_RE.fullmatch(analysis_id or ""):
            return None
        stored = _read_json(self.config.analyses_dir / f"{analysis_id}.owner.json")
        if stored and isinstance(stored.get("session_id"), str):
            return str(stored["session_id"])
        return None

    def record_analysis_owner(self, analysis_id: str, session_id: str) -> None:
        if not session_id or not ANALYSIS_ID_RE.fullmatch(analysis_id or ""):
            return
        try:
            _atomic_write_json(
                self.config.analyses_dir / f"{analysis_id}.owner.json",
                {"analysis_id": analysis_id, "session_id": session_id, "created_at": utc_now()},
            )
        except OSError:
            pass

    def pending_owner_of(self, run_id: str) -> str | None:
        with self._lock:
            entry = self._pending.get(run_id)
            if entry and entry.get("owner"):
                return str(entry["owner"])
        return None

    # -- idempotent analysis -> run mapping (T-021 F-03) --------------------
    def find_analysis_run(self, analysis_id: str) -> str | None:
        with self._lock:
            run_id = self._analysis_runs.get(analysis_id)
        if run_id:
            return run_id
        stored = _read_json(self.config.analyses_dir / f"{analysis_id}.run.json")
        if stored and is_safe_run_id(stored.get("run_id")):
            run_id = str(stored["run_id"])
            with self._lock:
                self._analysis_runs[analysis_id] = run_id
            return run_id
        return None

    def record_analysis_run(self, analysis_id: str, run_id: str) -> None:
        with self._lock:
            self._analysis_runs[analysis_id] = run_id
        try:
            _atomic_write_json(
                self.config.analyses_dir / f"{analysis_id}.run.json",
                {"analysis_id": analysis_id, "run_id": run_id, "created_at": utc_now()},
            )
        except OSError:
            pass

    # -- queued stop for pending runs (T-021 F-03) --------------------------
    def request_pending_stop(self, run_id: str, case_id: str | None) -> None:
        with self._lock:
            self._pending_stops[run_id] = case_id
        threading.Thread(
            target=self._pending_stop_watcher, args=(run_id,), daemon=True
        ).start()

    def _pending_stop_watcher(self, run_id: str) -> None:
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            found = _run_dir_for(self.config, run_id)
            if found and found[1] == "run":
                with self._lock:
                    if run_id not in self._pending_stops:
                        return
                    case_id = self._pending_stops.pop(run_id)
                meta = _read_json(found[0] / "run.json")
                if _derive_status(meta) in FINAL_STATUSES:
                    return
                control = {
                    "action": "stop_case" if case_id else "stop_all",
                    "case_id": case_id,
                    "requested_at": utc_now(),
                    "source": "web",
                }
                try:
                    _atomic_write_json(found[0] / "control.json", control)
                except OSError:
                    pass
                return
            if not self.is_pending(run_id):
                with self._lock:
                    self._pending_stops.pop(run_id, None)
                return
            time.sleep(0.1)

    def register_pending(self, run_id: str, owner: str | None = None) -> None:
        with self._lock:
            self._pending[run_id] = {
                "run_id": run_id,
                "queued_at": utc_now(),
                "queued_ts": time.time(),
                "owner": owner or "",
            }

    def pending_entry(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            entry = self._pending.get(run_id)
            return dict(entry) if entry else None

    def is_pending(self, run_id: str) -> bool:
        with self._lock:
            return run_id in self._pending

    def clear_pending(self, run_id: str) -> None:
        with self._lock:
            self._pending.pop(run_id, None)


class TapJuryHandler(BaseHTTPRequestHandler):
    server_version = "TapJuryServer/0.1"
    protocol_version = "HTTP/1.1"

    # -- plumbing -----------------------------------------------------------
    @property
    def cfg(self) -> ServerConfig:
        return self.server.config  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _host_ok(self) -> bool:
        host = _host_from_header(self.headers.get("Host", "") or self.headers.get("X-Forwarded-Host", ""))
        if host in ALLOWED_HOSTS:
            return True
        cfg = self.cfg
        return bool(cfg.public_mode and host and host in cfg.public_hosts)

    def _origin_ok(self, origin: str) -> bool:
        if not self.cfg.public_mode:
            return _origin_allowed(origin)
        value = (origin or "").strip().rstrip("/")
        if value in self.cfg.public_origins:
            return True
        return _origin_allowed(value)

    def _session(self) -> str:
        return getattr(self, "_session_id", "") or ""

    def _client_ip(self) -> str:
        """Real client IP for rate limiting (N-03).

        Public mode sits behind the local reverse proxy, so prefer the
        proxy-set X-Real-IP or the right-most X-Forwarded-For hop; otherwise
        fall back to the socket peer address.
        """
        def _valid_ip(value: str) -> bool:
            try:
                ipaddress.ip_address(value)
                return True
            except ValueError:
                return False

        if self.cfg.public_mode:
            real = (self.headers.get("X-Real-IP") or "").strip()
            if real and _valid_ip(real):
                return real
            forwarded = (self.headers.get("X-Forwarded-For") or "").strip()
            if forwarded:
                hops = [part.strip() for part in forwarded.split(",") if part.strip()]
                if hops and _valid_ip(hops[-1]):
                    return hops[-1]
        try:
            return str(self.client_address[0]) if self.client_address else ""
        except Exception:
            return ""

    def _init_session(self) -> None:
        self._session_id = ""
        self._new_session = ""
        cfg = self.cfg
        if not cfg.public_mode:
            return
        secret = self.server.session_secret  # type: ignore[attr-defined]
        cookie_header = self.headers.get("Cookie")
        if cookie_header:
            try:
                jar = SimpleCookie()
                jar.load(cookie_header)
                morsel = jar.get(SESSION_COOKIE)
                if morsel is not None:
                    verified = _verify_session_cookie(secret, morsel.value)
                    if verified:
                        self._session_id = verified
                        return
            except Exception:
                pass
        self._session_id = secrets.token_hex(16)
        self._new_session = self._session_id

    def _require_https_for_credentials(self) -> bool:
        """Public mode only accepts credential-bearing calls behind trusted HTTPS."""
        cfg = self.cfg
        if not cfg.public_mode:
            return True
        proto = (self.headers.get("X-Forwarded-Proto") or "").strip().lower()
        return proto == "https"

    def _can_access_run(self, run_id: str, source: str) -> bool:
        cfg = self.cfg
        if not cfg.public_mode:
            return True
        if source == "replay":
            return True
        owner = self.server.owner_of(run_id)  # type: ignore[attr-defined]
        return bool(owner) and owner == self._session()

    def _run_shell_allowed(self, run_id: str) -> bool:
        """Public mode only serves live/report shells for accessible runs (F-07)."""
        cfg = self.cfg
        if not cfg.public_mode:
            return True
        found = _run_dir_for(cfg, run_id)
        if found is not None:
            return self._can_access_run(run_id, found[1])
        pending = self.server.pending_entry(run_id)  # type: ignore[attr-defined]
        return bool(pending) and pending.get("owner") == self._session()

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        *,
        close: bool = False,
    ) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            new_session = getattr(self, "_new_session", "")
            if self.cfg.public_mode and new_session:
                secret = self.server.session_secret  # type: ignore[attr-defined]
                value = _make_session_cookie_value(secret, new_session)
                self.send_header(
                    "Set-Cookie",
                    f"{SESSION_COOKIE}={value}; Path=/; HttpOnly; SameSite=Lax; Secure",
                )
                self._new_session = ""
            if close:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            self.close_connection = True
            return
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _error(self, status: int, code: str, message: str) -> None:
        self._send_json(status, {"error": message, "code": code})

    def _not_found(self) -> None:
        self._error(404, "not_found", "not found")

    def _read_json_body(self) -> tuple[dict[str, Any] | None, str | None]:
        length_header = self.headers.get("Content-Length")
        if length_header is None:
            return {}, None
        try:
            length = int(length_header)
        except ValueError:
            return None, "invalid Content-Length"
        if length < 0 or length > MAX_BODY_BYTES:
            return None, "request body too large"
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}, None
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, "invalid JSON body"
        if not isinstance(data, dict):
            return None, "JSON body must be an object"
        return data, None

    # -- GET ----------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        try:
            if not self._host_ok():
                return self._error(403, "forbidden_host", "Host header must be a loopback address")
            self._init_session()
            split = urlsplit(self.path)
            path = split.path
            query = parse_qs(split.query)
            if path.startswith("/api/"):
                return self._handle_api_get(path, query)
            return self._handle_static_get(path)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            try:
                self._error(500, "internal_error", "internal server error")
            except Exception:
                self.close_connection = True

    def _handle_api_get(self, path: str, query: dict[str, list[str]]) -> None:
        if path == "/api/health":
            return self._send_json(
                200,
                {
                    "ok": True,
                    "version": __version__,
                    "runs_dir": None if self.cfg.public_mode else str(self.cfg.runs_dir),
                    "allow_remote": self.cfg.allow_remote,
                    "public": self.cfg.public_mode,
                },
            )
        if path == "/api/apps/capabilities":
            return self._send_json(200, _capabilities())
        if path == "/api/runs":
            return self._send_json(200, {"runs": self._list_runs()})
        if not path.startswith("/api/runs/"):
            return self._not_found()
        rest = path[len("/api/runs/") :]
        parts = rest.split("/")
        run_id = parts[0]
        if not is_safe_run_id(run_id):
            return self._not_found()
        if len(parts) == 1:
            return self._get_run(run_id)
        if len(parts) == 2 and parts[1] == "events":
            return self._serve_events(run_id, query)
        if len(parts) == 2 and parts[1] == "report":
            found = _run_dir_for(self.cfg, run_id)
            if not found or not self._can_access_run(run_id, found[1]):
                return self._not_found()
            report_path = found[0] / "report.json"
            if not report_path.is_file():
                return self._error(404, "report_not_ready", "report not available yet")
            return self._send_bytes(200, report_path.read_bytes(), "application/json; charset=utf-8")
        if len(parts) == 2 and parts[1] == "retests":
            found = _run_dir_for(self.cfg, run_id)
            if self.cfg.public_mode and (not found or not self._can_access_run(run_id, found[1])):
                return self._not_found()
            return self._get_retests(run_id)
        return self._not_found()

    def _list_runs(self) -> list[dict[str, Any]]:
        cfg = self.cfg
        entries: list[dict[str, Any]] = []
        seen: set[str] = set()
        try:
            children = sorted(cfg.runs_dir.iterdir()) if cfg.runs_dir.is_dir() else []
        except OSError:
            children = []
        for child in children:
            if not child.is_dir():
                continue
            if not (child / "run.json").is_file():
                continue
            entry = _run_entry(cfg, child, "run")
            if entry["run_id"] in seen:
                continue
            if cfg.public_mode and not self._can_access_run(entry["run_id"], "run"):
                continue
            seen.add(entry["run_id"])
            entries.append(entry)
        with self.server._lock:  # type: ignore[attr-defined]
            pending = list(self.server._pending.values())  # type: ignore[attr-defined]
        for item in pending:
            run_id = item["run_id"]
            if run_id in seen:
                continue
            if cfg.public_mode and item.get("owner") != self._session():
                continue
            seen.add(run_id)
            entries.append(
                {
                    "run_id": run_id,
                    "status": "queued",
                    "started_at": item.get("queued_at"),
                    "finished_at": None,
                    "product": None,
                    "must_total": None,
                    "counts": None,
                    "retest_of": None,
                    "has_live": False,
                    "has_report": False,
                    "source": "run",
                }
            )
        replay = cfg.replay_dir
        if replay is not None:
            meta = _read_json(replay / "run.json")
            if meta and is_safe_run_id(str(meta.get("run_id") or "")):
                rid = str(meta["run_id"])
                if rid not in seen:
                    entries.append(_run_entry(cfg, replay, "replay"))
                    seen.add(rid)
        entries.sort(key=lambda item: str(item.get("started_at") or ""), reverse=True)
        return entries

    def _get_run(self, run_id: str) -> None:
        found = _run_dir_for(self.cfg, run_id)
        if found:
            if not self._can_access_run(run_id, found[1]):
                return self._not_found()
            detail = _detail_for(self.cfg, found[0], found[1])
            self.server.clear_pending(run_id)  # type: ignore[attr-defined]
            return self._send_json(200, detail)
        pending = self.server.pending_entry(run_id)  # type: ignore[attr-defined]
        if pending:
            if self.cfg.public_mode and pending.get("owner") != self._session():
                return self._not_found()
            return self._send_json(
                200,
                {
                    "run_id": run_id,
                    "status": "queued",
                    "pending": True,
                    "started_at": pending.get("queued_at"),
                    "live": {"available": False, "last_seq": 0},
                    "report_available": False,
                    "counts": None,
                    "retest_of": None,
                    "product": None,
                    "source": "run",
                },
            )
        return self._not_found()

    def _get_retests(self, run_id: str) -> None:
        cfg = self.cfg
        retests: list[dict[str, Any]] = []
        try:
            children = sorted(cfg.runs_dir.iterdir()) if cfg.runs_dir.is_dir() else []
        except OSError:
            children = []
        for child in children:
            if not child.is_dir():
                continue
            meta = _read_json(child / "run.json")
            if not meta:
                continue
            retest_of = meta.get("retest_of")
            if not isinstance(retest_of, dict) or retest_of.get("run_id") != run_id:
                continue
            if cfg.public_mode and not self._can_access_run(str(meta.get("run_id") or child.name), "run"):
                continue
            report = _read_json(child / "report.json") or {}
            comparison = report.get("comparison") if isinstance(report, dict) else None
            retests.append(
                {
                    "run_id": meta.get("run_id") or child.name,
                    "status": _derive_status(meta),
                    "started_at": meta.get("started_at"),
                    "comparison": comparison if isinstance(comparison, list) else [],
                }
            )
        retests.sort(key=lambda item: str(item.get("started_at") or ""))
        return self._send_json(200, {"retests": retests})

    def _serve_events(self, run_id: str, query: dict[str, list[str]]) -> None:
        since_raw = (query.get("since") or ["0"])[0]
        try:
            since = max(0, int(since_raw))
        except ValueError:
            return self._error(400, "invalid_since", "since must be an integer")
        cfg = self.cfg
        found = _run_dir_for(cfg, run_id)
        if found is not None and not self._can_access_run(run_id, found[1]):
            return self._not_found()
        pending = self.server.is_pending(run_id)  # type: ignore[attr-defined]
        if found is None and pending and cfg.public_mode:
            if self.server.pending_owner_of(run_id) != self._session():  # type: ignore[attr-defined]
                return self._not_found()
        if found is None and not pending:
            return self._not_found()

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        if cfg.public_mode and getattr(self, "_new_session", ""):
            secret = self.server.session_secret  # type: ignore[attr-defined]
            value = _make_session_cookie_value(secret, self._new_session)
            self.send_header(
                "Set-Cookie",
                f"{SESSION_COOKIE}={value}; Path=/; HttpOnly; SameSite=Lax; Secure",
            )
            self._new_session = ""
        self.end_headers()
        self.close_connection = True

        def write_sse(event_name: str, data: dict[str, Any], event_id: int | None = None) -> None:
            chunks = []
            if event_id is not None:
                chunks.append(f"id: {event_id}\n")
            chunks.append(f"event: {event_name}\n")
            chunks.append(f"data: {json.dumps(data, ensure_ascii=False)}\n\n")
            self.wfile.write("".join(chunks).encode("utf-8"))
            self.wfile.flush()

        last_seq = since
        waited = 0.0
        last_sent = time.monotonic()
        while True:
            found = _run_dir_for(cfg, run_id)
            if found is None:
                if self.server.is_pending(run_id) and waited < 30.0:  # type: ignore[attr-defined]
                    time.sleep(0.1)
                    waited += 0.1
                    continue
                write_sse("unavailable", {"reason": "运行尚未开始或已取消", "run_id": run_id})
                return
            run_dir, _source = found
            events_file = live_events_path(run_dir)
            if not events_file.is_file():
                if self.server.is_pending(run_id) and waited < 30.0:  # type: ignore[attr-defined]
                    time.sleep(0.1)
                    waited += 0.1
                    continue
                write_sse(
                    "unavailable",
                    {"reason": "该运行没有实时事件记录（步骤快照）", "run_id": run_id},
                )
                return
            new_events = read_events(run_dir, since=last_seq)
            for event in new_events:
                write_sse("live", event, event_id=event["seq"])
                last_seq = event["seq"]
                last_sent = time.monotonic()
            meta = _read_json(run_dir / "run.json")
            status = _derive_status(meta)
            now = time.monotonic()
            if status in FINAL_STATUSES:
                if now - last_sent > 0.5:
                    write_sse("closed", {"last_seq": last_seq, "status": status, "run_id": run_id})
                    return
            elif now - last_sent > 10.0:
                self.wfile.write(b": keepalive\n\n")
                self.wfile.flush()
                last_sent = now
            time.sleep(0.1)

    def _handle_static_get(self, path: str) -> None:
        cfg = self.cfg
        web = cfg.web_dir
        decoded = unquote(path)
        if decoded == "/":
            return self._send_file(web / "site" / "index.html")
        if decoded == "/favicon.ico":
            return self._send_file(web / "assets" / "brand" / "favicon.svg")
        if decoded.startswith("/assets/"):
            return self._send_under(web / "assets", decoded[len("/assets/") :])
        if decoded.startswith("/site/"):
            return self._send_under(web / "site", decoded[len("/site/") :])
        if decoded.startswith("/live/assets/"):
            rest = decoded[len("/live/assets/") :]
            direct = _safe_join(web / "live", rest)
            if direct is not None:
                return self._send_file(direct)
            return self._send_under(web / "live" / "assets", rest)
        if decoded.startswith("/live/"):
            rest = decoded[len("/live/") :].strip("/")
            if _serve_static_child(self, web / "live", rest):
                return
            if is_safe_run_id(rest):
                if not self._run_shell_allowed(rest):
                    return self._not_found()
                return self._send_file(web / "live" / "live.html")
            return self._not_found()
        if decoded.startswith("/report/assets/"):
            return self._send_under(web / "report", decoded[len("/report/") :])
        if decoded.startswith("/report/"):
            rest = decoded[len("/report/") :].strip("/")
            if _serve_static_child(self, web / "report", rest):
                return
            if is_safe_run_id(rest):
                if not self._run_shell_allowed(rest):
                    return self._not_found()
                return self._send_file(web / "report" / "report.html")
            return self._not_found()
        if decoded.startswith("/runs/"):
            rest = decoded[len("/runs/") :]
            parts = rest.split("/", 1)
            if len(parts) != 2:
                return self._not_found()
            run_id, rel = parts
            found = _run_dir_for(cfg, run_id)
            if not found or not _run_rel_allowed(rel):
                return self._not_found()
            if not self._can_access_run(run_id, found[1]):
                return self._not_found()
            target = _safe_join(found[0], rel)
            if target is None:
                return self._not_found()
            return self._send_file(target)
        return self._not_found()

    def _send_under(self, base: Path, rel: str) -> None:
        target = _safe_join(base, rel)
        if target is None:
            return self._not_found()
        return self._send_file(target)

    def _send_file(self, target: Path) -> None:
        try:
            if not target.is_file():
                return self._not_found()
            body = target.read_bytes()
        except OSError:
            return self._not_found()
        content_type = CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
        return self._send_bytes(200, body, content_type)

    # -- POST ---------------------------------------------------------------
    def do_POST(self) -> None:  # noqa: N802
        try:
            if not self._host_ok():
                return self._error(403, "forbidden_host", "Host header must be a loopback address")
            self._init_session()
            # CSRF guard (T-020 U-01): JSON-only bodies, same-origin fetches only.
            sec_fetch_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
            if sec_fetch_site and sec_fetch_site not in ("same-origin", "none"):
                return self._error(403, "forbidden_site", "cross-site requests are not allowed")
            origin = self.headers.get("Origin")
            if origin is not None and not self._origin_ok(origin):
                return self._error(403, "forbidden_origin", "Origin must be a loopback TapJury page")
            content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                return self._error(415, "unsupported_media_type", "Content-Type must be application/json")
            split = urlsplit(self.path)
            path = split.path
            if not path.startswith("/api/"):
                return self._not_found()
            body, error = self._read_json_body()
            if body is None:
                return self._error(400, "invalid_body", error or "invalid body")
            if path == "/api/models/test":
                return self._post_models_test(body)
            if path == "/api/analyze":
                return self._post_analyze(body)
            if path == "/api/runs":
                return self._post_runs(body)
            if path.startswith("/api/runs/"):
                rest = path[len("/api/runs/") :]
                parts = rest.split("/")
                run_id = parts[0]
                if not is_safe_run_id(run_id):
                    return self._not_found()
                if len(parts) == 2 and parts[1] == "stop":
                    return self._post_stop(run_id, body)
                if len(parts) == 2 and parts[1] == "handle":
                    return self._post_handle(run_id, body)
                if len(parts) == 2 and parts[1] == "retest":
                    return self._post_retest(run_id, body)
            return self._not_found()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            try:
                self._error(500, "internal_error", "internal server error")
            except Exception:
                self.close_connection = True

    def _post_models_test(self, body: dict[str, Any]) -> None:
        cfg = self.cfg
        kind = body.get("kind")
        if kind not in ("deepseek", "jev"):
            return self._error(400, "invalid_kind", "kind must be deepseek or jev")
        config = body.get("config")
        if not isinstance(config, dict):
            return self._error(400, "invalid_config", "config must be an object")
        if cfg.public_mode and not self._require_https_for_credentials():
            return self._error(403, "https_required", "公网模式需要可信 HTTPS 才能测试模型凭据")
        cleaned = {}
        for field_name in MODEL_CONFIG_FIELDS:
            item = config.get(field_name)
            if item is None:
                continue
            if not isinstance(item, str) or len(item) > MAX_SECRET_FIELD_LEN:
                return self._error(400, "invalid_config", f"config.{field_name} is invalid")
            if item:
                cleaned[field_name] = item
        denied = _validate_public_model_config({kind: cleaned}, cfg)
        if denied is not None:
            return self._error(*denied)
        if cfg.public_mode and not self.server.allow_rate_client(self._session(), self._client_ip(), "models_test", cfg.public_rate_limit, cfg.public_rate_window):  # type: ignore[attr-defined]
            return self._error(429, "rate_limited", "请求过于频繁，请稍后再试")
        cleaned["provider"] = kind
        try:
            models = importlib.import_module("tapjury.core.models")
            result = models.test_connection(kind, cleaned)
        except Exception:
            result = {
                "ok": False,
                "status": "error",
                "message": "无法确认连接",
                "http_status": None,
                "latency_ms": 0,
            }
        # Never echo or log the credential; test_connection already sanitizes.
        return self._send_json(200, result)

    def _post_analyze(self, body: dict[str, Any]) -> None:
        cfg = self.cfg
        app = body.get("app")
        if app not in (None, ""):
            return self._error(
                400,
                "app_not_supported",
                "App 入口尚未支持：当前版本只能测试已授权的本地 Web 目标；桌面/Android/iOS 状态见 /api/apps/capabilities",
            )
        url = body.get("url")
        if not isinstance(url, str) or not url.strip():
            return self._error(400, "invalid_url", "url is required")
        url = url.strip()
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return self._error(400, "invalid_url", "url must be an http(s) URL")
        if cfg.public_mode:
            if not self._require_https_for_credentials():
                return self._error(403, "https_required", "公网模式需要可信 HTTPS 才能提交目标与模型凭据")
            if _normalized_hostname(parsed.hostname or "") in cfg.public_hosts:
                return self._error(400, "target_not_allowed", "不能以 TapJury 公共服务自身为目标（防递归自测）")
            if not _validate_public_target(url):
                return self._error(
                    400,
                    "target_not_allowed",
                    "公网模式仅允许可解析到公网地址的 http(s) 目标；禁止回环、私网、链路本地与云元数据",
                )
        elif parsed.hostname not in LOCAL_HOSTS and not cfg.allow_remote:
            return self._error(
                403,
                "remote_not_allowed",
                "非回环目标需要在启动服务时显式传入 --allow-remote 授权",
            )
        model_config, cfg_error = _parse_model_config_payload(body.get("model_config"))
        if cfg_error:
            return self._error(400, "invalid_model_config", cfg_error)
        if cfg.public_mode and not (model_config and model_config.get("deepseek")):
            return self._error(
                400,
                "missing_model_config",
                "公网模式需要调用方提供自己的测试用户模型配置（DeepSeek）",
            )
        denied_cfg = _validate_public_model_config(model_config, cfg)
        if denied_cfg is not None:
            return self._error(*denied_cfg)
        if cfg.public_mode and not self.server.allow_rate_client(self._session(), self._client_ip(), "analyze", cfg.public_rate_limit, cfg.public_rate_window):  # type: ignore[attr-defined]
            return self._error(429, "rate_limited", "请求过于频繁，请稍后再试")
        user_count = body.get("user_count", 3)
        if isinstance(user_count, bool) or not isinstance(user_count, int) or not 1 <= user_count <= 5:
            return self._error(400, "invalid_user_count", "user_count must be an integer between 1 and 5")
        if cfg.public_mode and user_count > cfg.public_max_users:
            return self._error(400, "invalid_user_count", f"公网模式最多允许 {cfg.public_max_users} 名用户")
        include = body.get("include")
        exclude = body.get("exclude")
        for name, value in (("include", include), ("exclude", exclude)):
            if value is not None and not (
                isinstance(value, list) and all(isinstance(item, str) for item in value)
            ):
                return self._error(400, "invalid_" + name, f"{name} must be a list of strings")

        try:
            planner = importlib.import_module("tapjury.core.planner")
        except Exception:
            return self._error(
                501,
                "planner_unavailable",
                "自动规划模块尚未提供（tapjury.core.planner）",
            )
        try:
            deepseek_cfg = (model_config or {}).get("deepseek")
            plan_kwargs: dict[str, Any] = {}
            if cfg.public_mode:
                plan_kwargs["require_public_ips"] = True
            if cfg.public_mode and not self.server.acquire_analyze_slot():  # type: ignore[attr-defined]
                return self._error(429, "too_many_analyze", "当前已有分析任务在进行，请稍后再试")
            try:
                plan = planner.auto_plan(
                    url,
                    user_count=user_count,
                    include=include,
                    exclude=exclude,
                    allow_remote=(cfg.allow_remote or cfg.public_mode),
                    model_config=deepseek_cfg,
                    **plan_kwargs,
                )
            finally:
                if cfg.public_mode:
                    self.server.release_analyze_slot()  # type: ignore[attr-defined]
        except planner.PlannerBlocked as exc:  # type: ignore[attr-defined]
            return self._error(503, "planner_blocked", str(exc))
        except planner.PlannerError as exc:  # type: ignore[attr-defined]
            return self._error(422, "planner_error", str(exc))
        except PlanError as exc:
            return self._error(422, "planner_error", str(exc))
        if not isinstance(plan, Plan):
            return self._error(500, "planner_error", "planner returned an invalid plan")
        if cfg.public_mode:
            plan.safety.require_public_ips = True
            try:
                plan.validate()
            except PlanError as exc:
                return self._error(422, "planner_error", str(exc))

        plan_dict = plan.to_dict()
        analysis_id = "an-" + secrets.token_hex(4)
        try:
            cfg.analyses_dir.mkdir(parents=True, exist_ok=True)
            _atomic_write_json(cfg.analyses_dir / f"{analysis_id}.json", plan_dict)
        except OSError:
            return self._error(500, "storage_error", "cannot store analysis")
        if cfg.public_mode:
            self.server.record_analysis_owner(analysis_id, self._session())  # type: ignore[attr-defined]

        preview = {
            "target": plan_dict["target"],
            "users": [
                {"user_id": u["user_id"], "name": u["name"], "persona": u["persona"]}
                for u in plan_dict["users"]
            ],
            "cases": [
                {
                    "case_id": c["case_id"],
                    "title": c["title"],
                    "feature": c["feature"],
                    "priority": c["priority"],
                    "scope": c["scope"],
                    "user_id": c["user_id"],
                    "goal": c["goal"],
                    "preconditions": c["preconditions"],
                }
                for c in plan_dict["cases"]
                if c.get("scope") == "must"
            ],
            "explore": [
                {
                    "case_id": c["case_id"],
                    "title": c["title"],
                    "feature": c["feature"],
                    "priority": c["priority"],
                    "scope": c["scope"],
                    "user_id": c["user_id"],
                    "goal": c["goal"],
                    "preconditions": c["preconditions"],
                }
                for c in plan_dict["cases"]
                if c.get("scope") == "explore"
            ],
        }
        return self._send_json(
            200, {"analysis_id": analysis_id, "plan": plan_dict, "preview": preview}
        )

    def _post_runs(self, body: dict[str, Any]) -> None:
        cfg = self.cfg
        plan_dict: dict[str, Any] | None = None
        analysis_id = body.get("analysis_id")
        if analysis_id is not None:
            if not isinstance(analysis_id, str) or not ANALYSIS_ID_RE.fullmatch(analysis_id):
                return self._error(400, "invalid_analysis_id", "invalid analysis_id")
            stored = _read_json(cfg.analyses_dir / f"{analysis_id}.json")
            if stored is None:
                return self._error(404, "analysis_not_found", "analysis not found or expired")
            if cfg.public_mode and self.server.analysis_owner_of(analysis_id) != self._session():  # type: ignore[attr-defined]
                return self._error(404, "analysis_not_found", "analysis not found or expired")
            plan_dict = stored
        elif isinstance(body.get("plan"), dict):
            plan_dict = body["plan"]
        else:
            return self._error(400, "invalid_request", "provide analysis_id or plan")
        try:
            plan = Plan.from_dict(plan_dict)
            plan.validate()
        except PlanError as exc:
            return self._error(400, "invalid_plan", str(exc))
        if plan.target.platform != "web":
            return self._error(
                400,
                "platform_not_supported",
                f"平台 {plan.target.platform!r} 尚未支持/未验证；当前仅支持 web",
            )
        model_config, cfg_error = _parse_model_config_payload(body.get("model_config"))
        if cfg_error:
            return self._error(400, "invalid_model_config", cfg_error)
        if cfg.public_mode:
            if not self._require_https_for_credentials():
                return self._error(403, "https_required", "公网模式需要可信 HTTPS 才能提交模型凭据")
            if not (model_config and model_config.get("deepseek")):
                return self._error(
                    400,
                    "missing_model_config",
                    "公网模式需要调用方提供自己的测试用户模型配置（DeepSeek）",
                )
            denied_cfg = _validate_public_model_config(model_config, cfg)
            if denied_cfg is not None:
                return self._error(*denied_cfg)
            if not plan.safety.allow_remote:
                return self._error(
                    403,
                    "remote_not_allowed",
                    "公网模式要求计划目标为已授权公网地址（safety.allow_remote=true）",
                )
            if _normalized_hostname(urlsplit(plan.target.entry).hostname or "") in cfg.public_hosts:
                return self._error(400, "target_not_allowed", "不能以 TapJury 公共服务自身为目标（防递归自测）")
            if not _validate_public_target(plan.target.entry):
                return self._error(
                    400,
                    "target_not_allowed",
                    "公网模式仅允许可解析到公网地址的 http(s) 目标；禁止回环、私网、链路本地与云元数据",
                )
            for origin in plan.safety.allowed_origins:
                if not _validate_public_target(origin.rstrip("/") + "/"):
                    return self._error(400, "target_not_allowed", "allowed_origins 仅允许公网地址")
            if len(plan.users) > cfg.public_max_users:
                return self._error(400, "plan_too_large", f"公网模式最多允许 {cfg.public_max_users} 名用户")
            if len(plan.must_cases()) > cfg.public_max_cases or len(plan.cases) > cfg.public_max_total_cases:
                return self._error(400, "plan_too_large", "公网模式任务数量超出上限")
            if not self.server.allow_rate_client(self._session(), self._client_ip(), "run", cfg.public_rate_limit, cfg.public_rate_window):  # type: ignore[attr-defined]
                return self._error(429, "rate_limited", "请求过于频繁，请稍后再试")
            if self.server.count_active_runs() >= cfg.public_max_runs:  # type: ignore[attr-defined]
                return self._error(429, "too_many_runs", "当前已有运行在进行，请稍后再试")
            plan.safety.require_public_ips = True
            plan.safety.allowed_origins = []
        else:
            denied = _authorize_plan(plan, cfg)
            if denied is not None:
                return self._error(*denied)
        max_steps, max_steps_error = _validate_max_steps(body)
        if max_steps_error:
            return self._error(400, "invalid_max_steps", max_steps_error)
        if cfg.public_mode and max_steps is not None and max_steps > cfg.public_max_steps:
            return self._error(400, "invalid_max_steps", f"公网模式 max_steps 上限为 {cfg.public_max_steps}")
        if cfg.public_mode and max_steps is None and cfg.public_max_steps < 20:
            # Enforce a smaller public env cap even when the client omits max_steps (N-08).
            max_steps = cfg.public_max_steps
        # Idempotency: resubmitting the same analysis must not start a second run (F-03).
        clean_analysis_id = analysis_id if isinstance(analysis_id, str) else None
        owner = self._session() if cfg.public_mode else None
        with self.server._lock:  # type: ignore[attr-defined]
            if clean_analysis_id:
                existing = self.server.find_analysis_run(clean_analysis_id)  # type: ignore[attr-defined]
                if existing:
                    found = _run_dir_for(cfg, existing)
                    if found:
                        status = _derive_status(_read_json(found[0] / "run.json"))
                    elif self.server.is_pending(existing):  # type: ignore[attr-defined]
                        status = "queued"
                    else:
                        existing = None
                    if existing:
                        return self._send_json(
                            202,
                            {
                                "run_id": existing,
                                "status": status,
                                "live_url": f"/live/{existing}",
                                "report_url": f"/report/{existing}",
                                "idempotent": True,
                            },
                        )
            run_id = new_run_id()
            self.server.register_pending(run_id, owner=owner)  # type: ignore[attr-defined]
            if owner:
                self.server.record_owner(run_id, owner)  # type: ignore[attr-defined]
            if clean_analysis_id:
                self.server.record_analysis_run(clean_analysis_id, run_id)  # type: ignore[attr-defined]
        env_extra: dict[str, str] | None = None
        secrets_path: Path | None = None
        if model_config:
            try:
                secrets_path = write_run_secrets(cfg, run_id, model_config)
            except OSError:
                self.server.clear_pending(run_id)  # type: ignore[attr-defined]
                return self._error(500, "storage_error", "cannot store model credentials")
            env_extra = {
                "TAPJURY_MODEL_CONFIG_FILE": str(secrets_path),
                "TAPJURY_MODEL_CONFIG_EPHEMERAL": "1",
            }
        try:
            cfg.analyses_dir.mkdir(parents=True, exist_ok=True)
            plan_path = cfg.analyses_dir / f"{run_id}.plan.json"
            _atomic_write_json(plan_path, plan.to_dict())
        except OSError:
            self.server.clear_pending(run_id)  # type: ignore[attr-defined]
            if secrets_path is not None:
                try:
                    secrets_path.unlink()
                except OSError:
                    pass
            return self._error(500, "storage_error", "cannot store plan")
        try:
            spawn_plan_run(cfg, plan_path, run_id, max_steps=max_steps, env_extra=env_extra)
        except Exception as exc:
            self.server.clear_pending(run_id)  # type: ignore[attr-defined]
            if secrets_path is not None:
                try:
                    secrets_path.unlink()
                except OSError:
                    pass
            try:
                if plan_path.is_file():
                    plan_path.unlink()
            except OSError:
                pass
            return self._error(500, "spawn_failed", f"cannot start run: {type(exc).__name__}")
        return self._send_json(
            202,
            {
                "run_id": run_id,
                "status": "queued",
                "live_url": f"/live/{run_id}",
                "report_url": f"/report/{run_id}",
            },
        )

    def _post_stop(self, run_id: str, body: dict[str, Any]) -> None:
        cfg = self.cfg
        found = _run_dir_for(cfg, run_id)
        if not found and self.server.is_pending(run_id):  # type: ignore[attr-defined]
            if cfg.public_mode and self.server.pending_owner_of(run_id) != self._session():  # type: ignore[attr-defined]
                return self._error(404, "run_not_found", f"unknown run: {run_id}")
            # Queued run that has not written its run dir yet: queue the stop (F-03).
            case_id = body.get("case_id")
            if case_id is not None:
                if not isinstance(case_id, str) or not is_safe_identifier(case_id):
                    return self._error(400, "invalid_case_id", "case_id is invalid")
            self.server.request_pending_stop(run_id, case_id)  # type: ignore[attr-defined]
            return self._send_json(
                200, {"ok": True, "case_id": case_id, "queued_stop": True}
            )
        if not found or found[1] != "run":
            return self._error(404, "run_not_found", f"unknown run: {run_id}")
        if not self._can_access_run(run_id, found[1]):
            return self._error(404, "run_not_found", f"unknown run: {run_id}")
        case_id = body.get("case_id")
        if case_id is not None:
            if not isinstance(case_id, str) or not is_safe_identifier(case_id):
                return self._error(400, "invalid_case_id", "case_id is invalid")
        meta = _read_json(found[0] / "run.json")
        if _derive_status(meta) in FINAL_STATUSES:
            # Already finished: harmless no-op, do not write control.json (U-10).
            return self._send_json(
                200, {"ok": True, "case_id": case_id, "already_finished": True}
            )
        control = {
            "action": "stop_case" if case_id else "stop_all",
            "case_id": case_id,
            "requested_at": utc_now(),
            "source": "web",
        }
        try:
            _atomic_write_json(found[0] / "control.json", control)
        except OSError:
            return self._error(500, "storage_error", "cannot write control.json")
        return self._send_json(200, {"ok": True, "case_id": case_id})

    def _post_handle(self, run_id: str, body: dict[str, Any]) -> None:
        cfg = self.cfg
        found = _run_dir_for(cfg, run_id)
        if not found:
            return self._error(404, "run_not_found", f"unknown run: {run_id}")
        run_dir, source = found
        if source != "run":
            return self._error(400, "replay_read_only", "回放快照为只读，不能修改处理标记")
        if not self._can_access_run(run_id, source):
            return self._error(404, "run_not_found", f"unknown run: {run_id}")
        issue_id = body.get("issue_id")
        handled = body.get("handled")
        if not isinstance(issue_id, str) or not ISSUE_ID_RE.fullmatch(issue_id):
            return self._error(400, "invalid_issue_id", "issue_id must look like I-01 or U-01")
        if not isinstance(handled, bool):
            return self._error(400, "invalid_handled", "handled must be true or false")
        report = _read_json(run_dir / "report.json")
        if report is None:
            return self._error(404, "report_not_ready", "report not available yet")
        known_ids = {
            str(item.get("id"))
            for item in (report.get("issues") or []) + (report.get("ux_findings") or [])
            if isinstance(item, dict)
        }
        if issue_id not in known_ids:
            return self._error(400, "unknown_issue", f"unknown issue id: {issue_id}")
        handled_path = run_dir / "handled.json"
        with self.server._handle_lock:  # type: ignore[attr-defined]
            previous = handled_path.read_bytes() if handled_path.is_file() else None
            state = _read_json(handled_path) or {}
            state[issue_id] = {"handled": handled, "updated_at": utc_now()}
            try:
                _atomic_write_json(handled_path, state)
            except OSError:
                return self._error(500, "storage_error", "cannot write handled.json")
            try:
                rebuild_report(run_dir)
            except Exception:
                # Roll back handled.json so state and report stay consistent (U-12).
                try:
                    if previous is None:
                        if handled_path.exists():
                            handled_path.unlink()
                    else:
                        handled_path.write_bytes(previous)
                except OSError:
                    pass
                return self._error(500, "report_failed", "报告重建失败，已回滚处理标记")
        return self._send_json(200, {"ok": True, "issue_id": issue_id, "handled": handled})

    def _post_retest(self, run_id: str, body: dict[str, Any]) -> None:
        cfg = self.cfg
        found = _run_dir_for(cfg, run_id)
        if not found:
            return self._error(404, "run_not_found", f"unknown run: {run_id}")
        original_dir, source = found
        if source != "run":
            return self._error(400, "replay_not_retestable", "回放快照不能发起复测")
        if not self._can_access_run(run_id, source):
            return self._error(404, "run_not_found", f"unknown run: {run_id}")
        case_id = body.get("case_id")
        if not isinstance(case_id, str) or not is_safe_identifier(case_id):
            return self._error(400, "invalid_case_id", "case_id is required")
        target_version = body.get("target_version")
        if not isinstance(target_version, str) or not target_version.strip():
            return self._error(400, "invalid_target_version", "target_version is required")
        entry = body.get("entry")
        if entry not in (None, ""):
            if cfg.public_mode:
                if not isinstance(entry, str) or not _validate_public_target(entry):
                    return self._error(400, "target_not_allowed", "复测入口必须为公网 http(s) 地址")
                if _normalized_hostname(urlsplit(entry).hostname or "") in cfg.public_hosts:
                    return self._error(400, "target_not_allowed", "不能以 TapJury 公共服务自身为目标（防递归自测）")
            elif not isinstance(entry, str) or not _is_loopback_url(entry):
                if not (isinstance(entry, str) and cfg.allow_remote and urlsplit(entry).hostname and urlsplit(entry).scheme in ("http", "https")):
                    return self._error(400, "invalid_entry", "entry must be a local http(s) URL")
        else:
            entry = None
        if not (original_dir / "report.json").is_file():
            return self._error(409, "report_not_ready", "原运行缺少 report.json，暂不能复测")
        plan_meta = _read_json(original_dir / "plan.json")
        if not plan_meta:
            return self._error(409, "plan_missing", "原运行缺少 plan.json")
        try:
            plan = Plan.from_dict(plan_meta)
            case = plan.case(case_id)
        except (PlanError, KeyError):
            return self._error(400, "unknown_case", f"case {case_id!r} is not a must case of the original run")
        if case.scope != "must":
            return self._error(400, "unknown_case", f"case {case_id!r} is not a must case of the original run")
        model_config, cfg_error = _parse_model_config_payload(body.get("model_config"))
        if cfg_error:
            return self._error(400, "invalid_model_config", cfg_error)
        if cfg.public_mode:
            if not self._require_https_for_credentials():
                return self._error(403, "https_required", "公网模式需要可信 HTTPS 才能提交模型凭据")
            if not (model_config and model_config.get("deepseek")):
                return self._error(
                    400,
                    "missing_model_config",
                    "公网模式需要调用方提供自己的测试用户模型配置（DeepSeek）",
                )
            denied_cfg = _validate_public_model_config(model_config, cfg)
            if denied_cfg is not None:
                return self._error(*denied_cfg)
            if not _validate_public_target(plan.target.entry):
                return self._error(400, "target_not_allowed", "公网模式仅允许公网 IP 目标")
            if _normalized_hostname(urlsplit(plan.target.entry).hostname or "") in cfg.public_hosts:
                return self._error(400, "target_not_allowed", "不能以 TapJury 公共服务自身为目标（防递归自测）")
            if not plan.safety.require_public_ips:
                return self._error(403, "remote_not_allowed", "公网复测要求原计划启用 require_public_ips")
            for origin in plan.safety.allowed_origins:
                origin_url = str(origin).rstrip("/") + "/"
                if not _validate_public_target(origin_url):
                    return self._error(400, "target_not_allowed", "allowed_origins 仅允许公网地址")
                if _normalized_hostname(urlsplit(origin_url).hostname or "") in cfg.public_hosts:
                    return self._error(400, "target_not_allowed", "不能以 TapJury 公共服务自身为目标（防递归自测）")
            if not self.server.allow_rate_client(self._session(), self._client_ip(), "run", cfg.public_rate_limit, cfg.public_rate_window):  # type: ignore[attr-defined]
                return self._error(429, "rate_limited", "请求过于频繁，请稍后再试")
            if self.server.count_active_runs() >= cfg.public_max_runs:  # type: ignore[attr-defined]
                return self._error(429, "too_many_runs", "当前已有运行在进行，请稍后再试")
        else:
            denied = _authorize_plan(plan, cfg)
            if denied is not None:
                return self._error(*denied)
        max_steps, max_steps_error = _validate_max_steps(body)
        if max_steps_error:
            return self._error(400, "invalid_max_steps", max_steps_error)
        if cfg.public_mode and max_steps is not None and max_steps > cfg.public_max_steps:
            return self._error(400, "invalid_max_steps", f"公网模式 max_steps 上限为 {cfg.public_max_steps}")
        if cfg.public_mode and max_steps is None and cfg.public_max_steps < 20:
            # Enforce a smaller public env cap even when the client omits max_steps (N-08).
            max_steps = cfg.public_max_steps
        new_id = new_run_id()
        owner = self._session() if cfg.public_mode else None
        self.server.register_pending(new_id, owner=owner)  # type: ignore[attr-defined]
        if owner:
            self.server.record_owner(new_id, owner)  # type: ignore[attr-defined]
        env_extra: dict[str, str] | None = None
        secrets_path: Path | None = None
        if model_config:
            try:
                secrets_path = write_run_secrets(cfg, new_id, model_config)
            except OSError:
                self.server.clear_pending(new_id)  # type: ignore[attr-defined]
                return self._error(500, "storage_error", "cannot store model credentials")
            env_extra = {
                "TAPJURY_MODEL_CONFIG_FILE": str(secrets_path),
                "TAPJURY_MODEL_CONFIG_EPHEMERAL": "1",
            }
        try:
            spawn_retest_run(
                cfg,
                original_dir,
                case_id,
                target_version.strip(),
                entry,
                new_id,
                max_steps=max_steps,
                env_extra=env_extra,
            )
        except Exception as exc:
            self.server.clear_pending(new_id)  # type: ignore[attr-defined]
            if secrets_path is not None:
                try:
                    secrets_path.unlink()
                except OSError:
                    pass
            return self._error(500, "spawn_failed", f"cannot start retest: {type(exc).__name__}")
        return self._send_json(
            202,
            {
                "run_id": new_id,
                "original_run_id": run_id,
                "status": "queued",
                "live_url": f"/live/{new_id}",
                "report_url": f"/report/{new_id}",
            },
        )


def _serve_static_child(handler: "TapJuryHandler", base: Path, rel: str) -> bool:
    """Serve web/<dir>/<file> when rel names an existing static asset.

    Needed because pages reference side-by-side files such as /report/report.js
    or /live/live.css, which would otherwise collide with /report/<run_id>.
    """
    if not rel or not is_safe_run_id(rel):
        return False
    suffix = Path(rel).suffix.lower()
    if suffix not in CONTENT_TYPES or suffix == ".html":
        return False
    target = _safe_join(base, rel)
    if target is None:
        return False
    handler._send_file(target)  # noqa: SLF001
    return True


def _capabilities() -> dict[str, Any]:
    try:
        from tapjury.device import capabilities  # type: ignore

        caps = capabilities()
        if isinstance(caps, dict) and all(key in caps for key in ("desktop", "android", "ios")):
            return caps
    except Exception:
        pass
    fallback: dict[str, Any] = {}
    for name, via, reason in (
        ("desktop", "freefall", "桌面执行器能力状态尚未提供"),
        ("android", "appium", "Android 真机执行器尚未接入"),
        ("ios", "appium", "iOS 真机执行器尚未接入"),
    ):
        fallback[name] = {
            "status": "not_verified",
            "via": via,
            "reason": reason,
            "recovery": "等待 tapjury.device.capabilities 就绪",
            "missing": ["设备能力状态不可用"],
            "next_step": "重新检查执行器能力状态",
            "details": reason,
            "verified": False,
        }
    fallback["local_executor"] = {
        "required": True,
        "note": "访客的 localhost、桌面 App 与真机只经访客本人连接的本地 TapJury 执行器运行；云服务不代访客访问本机目标",
        "detect": "local serve /api/health public=false → 本地执行器；public=true → 云端执行器",
    }
    return fallback


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------

def create_server(config: ServerConfig) -> TapJuryServer:
    if config.host not in ALLOWED_HOSTS:
        raise ValueError(f"host must be loopback (127.0.0.1/localhost/::1), got {config.host!r}")
    return TapJuryServer(config)


def run_server(
    *,
    host: str = DEFAULT_SERVER_HOST,
    port: int = DEFAULT_SERVER_PORT,
    runs_dir: Path | str = ".tapjury/runs",
    allow_remote: bool = False,
    replay_dir: Path | str | None = DEFAULT_REPLAY_DIR,
    web_dir: Path | str = DEFAULT_WEB_DIR,
    public_mode: bool = False,
) -> int:
    if host not in ALLOWED_HOSTS:
        print(
            f"tapjury serve: --host must be loopback (127.0.0.1/localhost/::1), got {host!r}",
            file=sys.stderr,
        )
        return 3
    if not isinstance(port, int) or not 0 <= port <= 65535:
        print("tapjury serve: --port must be between 0 and 65535", file=sys.stderr)
        return 3
    config = ServerConfig(
        host=host,
        port=port,
        runs_dir=Path(runs_dir),
        allow_remote=allow_remote,
        replay_dir=Path(replay_dir) if replay_dir is not None else None,
        web_dir=Path(web_dir),
        public_mode=public_mode,
    )
    try:
        httpd = create_server(config)
    except OSError as exc:
        print(f"tapjury serve: cannot bind {host}:{port}: {exc.strerror or exc}", file=sys.stderr)
        return 4
    actual_port = httpd.server_address[1]
    print(f"tapjury server listening on http://{host}:{actual_port}/", flush=True)
    try:
        httpd.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # pragma: no cover - trivial
        raise _UsageError(message)


def serve_main(argv: list[str] | None = None) -> int:
    parser = _Parser(prog="tapjury serve", description="启动 TapJury 本地 Web 服务")
    parser.add_argument("--host", default=DEFAULT_SERVER_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_SERVER_PORT)
    parser.add_argument("--runs-dir", default=".tapjury/runs")
    parser.add_argument("--allow-remote", action="store_true")
    parser.add_argument("--public", dest="public_mode", action="store_true")
    parser.add_argument("--replay-dir", default=str(DEFAULT_REPLAY_DIR))
    parser.add_argument("--web-dir", default=str(DEFAULT_WEB_DIR))
    try:
        args = parser.parse_args(argv)
    except _UsageError as exc:
        print(f"tapjury serve: {exc}", file=sys.stderr)
        return 3
    return run_server(
        host=args.host,
        port=args.port,
        runs_dir=args.runs_dir,
        allow_remote=args.allow_remote,
        replay_dir=args.replay_dir,
        web_dir=args.web_dir,
        public_mode=args.public_mode,
    )


if __name__ == "__main__":
    raise SystemExit(serve_main())
