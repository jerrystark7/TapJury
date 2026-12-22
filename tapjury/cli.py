"""TapJury unified CLI (T-007 + T-017 live web additions).

Implements docs/contracts.md sections 9-12 and docs/contracts-live.md section 8:

- ``run``, ``retest``, ``models test``, ``report``, ``handle``, ``stop``,
  ``status``, ``serve``, ``--version`` and ``--help``;
- ``models test`` probes a user-supplied DeepSeek/Jev configuration with
  ``tapjury.core.models.test_connection`` (redacted output, no credential
  echo); ``run``/``retest`` accept ``--model-config-file`` (0600 JSON) or the
  ``TAPJURY_MODEL_CONFIG_FILE`` environment variable and inject the config
  into the non-live runner or the ``--live`` API request body without ever
  placing credentials in command-line arguments, logs or output; a
  server-issued ephemeral config file (env source plus
  ``TAPJURY_MODEL_CONFIG_EPHEMERAL=1``) is best-effort deleted in ``finally``
  (explicit user files and stdin are never deleted);
- ``tapjury serve`` forwards to ``tapjury.server.app.run_server`` with the
  contract defaults/exit codes;
- ``run --live`` / ``retest --live`` ensure a healthy local service (starting
  ``tapjury serve`` in the background when needed), print ``run_id``,
  ``live_url`` and ``report_url`` immediately, stream one-line per-user
  progress from ``live/events.jsonl`` while polling the run API, and derive the
  exit code from the final report counts; a self-started ``tapjury serve``
  process is detached and left running after the run so the live page and
  report stay reachable (it is stopped only when the request fails before a
  run is created);
- default ``--runs-dir .tapjury/runs``;
- exit codes 0 / 1 / 2 / 3 / 4 for ``run`` and ``retest`` (0 for successful
  other subcommands, 3 for usage/target errors, 3/4 for serve parameter/bind errors);
- SIGINT is equivalent to ``stop_all`` and still produces a report;
- ``tapjury.report.build``, ``tapjury.web`` and ``tapjury.server.app`` are
  imported lazily so that the CLI, its unit tests and the rest of the package
  work while those modules are absent (or replaced by test doubles).
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import secrets
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from tapjury import __version__
from tapjury.shared.live import (
    DEFAULT_SERVER_HOST,
    DEFAULT_SERVER_PORT,
    read_events,
)
from tapjury.shared.models import Plan, PlanError, Scope
from tapjury.shared.paths import RunPaths, is_safe_run_id, utc_now

DEFAULT_RUNS_DIR = ".tapjury/runs"
DEFAULT_MAX_STEPS = 20
COUNT_KEYS = (
    "must_total",
    "attempted",
    "conclusive",
    "pass",
    "fail",
    "blocked",
    "not_run",
)
REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LIVE_REPLAY_DIR = REPO_ROOT / "samples" / "replay-demo"
LIVE_POLL_INTERVAL = 0.25
REPORT_POLL_INTERVAL = 0.1
SERVER_START_TIMEOUT = 5.0
REPORT_WAIT_TIMEOUT = 5.0
HEALTH_TIMEOUT = 1.0
HTTP_TIMEOUT = 10.0
FINAL_RUN_STATUSES = ("completed", "stopped", "error")
LIVE_SERVER_KEEP_RUNNING_NOTICE = (
    "本地服务保持运行以便查看实况/报告；如需停止请结束该 tapjury serve 进程"
)
MODEL_CONFIG_ENV = "TAPJURY_MODEL_CONFIG_FILE"
MODEL_CONFIG_EPHEMERAL_ENV = "TAPJURY_MODEL_CONFIG_EPHEMERAL"
MODEL_CONFIG_MAX_BYTES = 64 * 1024
MODEL_PROVIDERS = ("deepseek", "jev")
MODELS_TEST_EXIT_CONNECTED = 0
MODELS_TEST_EXIT_ERROR = 2
MODELS_TEST_EXIT_MISSING = 3
MODELS_TEST_EPILOG = (
    "配置来源优先级：--model-config-file PATH > 环境变量 "
    "TAPJURY_MODEL_CONFIG_FILE > stdin JSON。\n"
    "文件必须仅属主可读写（0600）；缺失、权限过宽、非法 JSON 或格式无效时\n"
    "退出码 3，且不回显文件内容。\n"
    "退出码：0 connected；3 missing_config 或配置/用法错误；2 其他未连接状态\n"
    "（auth_failed / insufficient_balance / rate_limited / timeout / "
    "incompatible / error）。\n"
    "--json 仅输出脱敏状态 JSON（kind/ok/status/message/http_status/latency_ms），"
    "绝不含密钥。\n"
)

# Per-invocation secret literals used to redact error output. ``main`` resets
# and restores this around each command; credentials are taken from the
# loaded model config only and never written to args/logs/summaries.
_ACTIVE_SECRET_LITERALS: tuple[str, ...] = ()


class _CliError(Exception):
    """Usage or target error (maps to exit code 3)."""


class _ArgumentParser(argparse.ArgumentParser):
    """ArgumentParser whose usage errors map to exit code 3."""

    def error(self, message: str) -> None:  # pragma: no cover - trivial
        raise _CliError(message)


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="tapjury",
        description="TapJury：独立 AI 用户测试本地产品、生成报告与单项复测。",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"tapjury {__version__}",
    )
    subparsers = parser.add_subparsers(
        dest="command",
        parser_class=_ArgumentParser,
        title="子命令",
        metavar="{run,retest,models,report,handle,stop,status,serve}",
    )

    def add_model_config_file_argument(target: argparse.ArgumentParser) -> None:
        target.add_argument(
            "--model-config-file",
            default=None,
            metavar="PATH",
            help=(
                "用户自带模型配置 JSON（文件必须仅属主可读写 0600；内容为 "
                '{"deepseek":{...},"jev":{...}} 或 ModelConfig 字段）。'
                "显式参数优先于环境 TAPJURY_MODEL_CONFIG_FILE；"
                "密钥不进入命令行参数、日志或输出"
            ),
        )

    run_p = subparsers.add_parser(
        "run",
        help="运行计划：执行真实界面试用并生成报告",
        description="运行计划：执行真实界面试用并生成 report.json / report.md。",
    )
    run_p.add_argument("--plan", required=True, metavar="PATH", help="计划 JSON 文件")
    run_p.add_argument(
        "--runs-dir",
        default=DEFAULT_RUNS_DIR,
        metavar="DIR",
        help=f"运行目录根（默认 {DEFAULT_RUNS_DIR}）",
    )
    run_p.add_argument(
        "--run-id",
        default=None,
        metavar="ID",
        help="指定 run_id；目录已存在时退出码 3",
    )
    run_p.add_argument(
        "--max-steps",
        type=int,
        default=DEFAULT_MAX_STEPS,
        metavar="N",
        help=(
            f"每个 case 的最大步数（默认 {DEFAULT_MAX_STEPS}；"
            "--live 经服务端限制为 1–200）"
        ),
    )
    run_p.add_argument(
        "--live",
        action="store_true",
        help=(
            "通过本地 tapjury serve 实况运行：立即输出 run_id、live_url 与 report_url，"
            "随后打印逐人进度并按报告计数返回退出码（未指定服务时自动在后台启动，"
            "结束后保持运行以便查看实况/报告）"
        ),
    )
    run_p.add_argument("--json", action="store_true", help="输出机器可读 JSON 摘要")
    add_model_config_file_argument(run_p)

    retest_p = subparsers.add_parser(
        "retest",
        help="复测原运行中的必测 case 并生成对比报告",
        description=(
            "复测：从原运行派生仅含选中 must case 的计划，在新运行目录执行并生成对比报告；"
            "原运行目录不被修改。"
        ),
    )
    retest_p.add_argument(
        "--run", required=True, metavar="DIR", help="原运行目录（只读）"
    )
    retest_p.add_argument(
        "--case",
        action="append",
        required=True,
        metavar="ID",
        help="要复测的原计划必测 case_id（可重复指定多个）",
    )
    retest_p.add_argument(
        "--target-version",
        required=True,
        metavar="VER",
        help="本次复测的目标版本标签",
    )
    retest_p.add_argument(
        "--entry",
        default=None,
        metavar="URL",
        help="覆盖目标入口 URL（缺省沿用原入口）",
    )
    retest_p.add_argument(
        "--runs-dir",
        default=DEFAULT_RUNS_DIR,
        metavar="DIR",
        help=f"新运行目录根（默认 {DEFAULT_RUNS_DIR}）",
    )
    retest_p.add_argument(
        "--run-id",
        default=None,
        metavar="ID",
        help="指定新 run_id；目录已存在时退出码 3",
    )
    retest_p.add_argument(
        "--max-steps",
        type=int,
        default=DEFAULT_MAX_STEPS,
        metavar="N",
        help=(
            f"每个 case 的最大步数（默认 {DEFAULT_MAX_STEPS}；"
            "--live 经服务端限制为 1–200）"
        ),
    )
    retest_p.add_argument(
        "--live",
        action="store_true",
        help=(
            "通过本地 tapjury serve 发起实况复测：由 --run 目录 basename 取原 run_id，"
            "立即输出新 run_id、live_url 与 report_url，随后打印逐人进度并按报告计数返回退出码"
            "（未指定服务时自动在后台启动，结束后保持运行以便查看实况/报告）"
        ),
    )
    retest_p.add_argument("--json", action="store_true", help="输出机器可读 JSON 摘要")
    add_model_config_file_argument(retest_p)

    models_p = subparsers.add_parser(
        "models",
        help="验证用户自带的模型配置（DeepSeek / Jev，不落盘密钥）",
        description=(
            "用户自带模型配置工具：验证 DeepSeek 或 Jev 连接。"
            "凭据仅从 0600 配置文件、TAPJURY_MODEL_CONFIG_FILE 或 stdin 读取，"
            "不进入命令行参数与输出。"
        ),
    )
    models_sub = models_p.add_subparsers(
        dest="models_command",
        parser_class=_ArgumentParser,
        title="模型子命令",
        metavar="{test}",
    )
    models_test_p = models_sub.add_parser(
        "test",
        help="测试 DeepSeek 或 Jev 连接（不含密钥的输出与脱敏错误）",
        description=(
            "调用 tapjury.core.models.test_connection 对选定提供方做一次最小真实请求，"
            "并输出脱敏状态（不含密钥）。"
        ),
        epilog=MODELS_TEST_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    models_test_p.add_argument(
        "--kind",
        required=True,
        choices=MODEL_PROVIDERS,
        help="要验证的模型提供方：deepseek 或 jev",
    )
    models_test_p.add_argument(
        "--model-config-file",
        default=None,
        metavar="PATH",
        help=(
            "模型配置 JSON 文件（仅属主可读写 0600；可为 {\"deepseek\":{...},\"jev\":{...}} "
            "或 ModelConfig 字段；PATH 为 - 时读 stdin）。"
            "显式参数优先于环境 TAPJURY_MODEL_CONFIG_FILE；未提供文件/环境时从 stdin 读取"
        ),
    )
    models_test_p.add_argument(
        "--json",
        action="store_true",
        help="仅输出机器可读 JSON 状态（脱敏，不含密钥）",
    )

    report_p = subparsers.add_parser(
        "report",
        help="重建指定运行的 report.json 与 report.md",
        description="仅重新生成指定运行目录的报告文件。",
    )
    report_p.add_argument("--run", required=True, metavar="DIR", help="运行目录")
    report_p.add_argument("--json", action="store_true", help="输出机器可读 JSON 摘要")

    handle_p = subparsers.add_parser(
        "handle",
        help="更新问题的已处理勾选状态并重建报告",
        description="更新 handled.json（--undo 取消勾选）并重新生成报告。",
    )
    handle_p.add_argument("--run", required=True, metavar="DIR", help="运行目录")
    handle_p.add_argument(
        "--issue", required=True, metavar="ID", help="问题编号（I-…）或体验观察编号（U-…）"
    )
    handle_p.add_argument("--undo", action="store_true", help="取消勾选（handled=false）")
    handle_p.add_argument("--json", action="store_true", help="输出机器可读 JSON 摘要")

    stop_p = subparsers.add_parser(
        "stop",
        help="写入停止控制：停止全部或单个 case",
        description="原子写入 control.json；运行已结束时为无害空操作并返回 0。",
    )
    stop_p.add_argument("--run", required=True, metavar="DIR", help="运行目录")
    stop_p.add_argument(
        "--case", default=None, metavar="ID", help="只停止指定 case（缺省停止全部）"
    )
    stop_p.add_argument("--json", action="store_true", help="输出机器可读 JSON 摘要")

    status_p = subparsers.add_parser(
        "status",
        help="只读查看运行状态与计数",
        description="读取 run.json（及 verdicts.json 若有）输出状态与计数，不修改任何文件。",
    )
    status_p.add_argument("--run", required=True, metavar="DIR", help="运行目录")
    status_p.add_argument("--json", action="store_true", help="输出机器可读 JSON 摘要")

    serve_p = subparsers.add_parser(
        "serve",
        help="启动本地 Web 服务（实况页、报告页与 /api/*）",
        description=(
            "启动 TapJury Web 服务：默认仅绑定 127.0.0.1 并以本地模式运行（单用户、仅回环目标），"
            "提供官网、实况页、报告页与本地 API；--public 为公网部署模式，必须置于可信 HTTPS 反代之后。"
        ),
    )
    serve_p.add_argument(
        "--host",
        default=DEFAULT_SERVER_HOST,
        metavar="HOST",
        help=f"监听地址，仅允许回环地址（默认 {DEFAULT_SERVER_HOST}）",
    )
    serve_p.add_argument(
        "--port",
        type=int,
        default=DEFAULT_SERVER_PORT,
        metavar="PORT",
        help=f"监听端口（默认 {DEFAULT_SERVER_PORT}）",
    )
    serve_p.add_argument(
        "--runs-dir",
        default=DEFAULT_RUNS_DIR,
        metavar="DIR",
        help=f"运行目录根（默认 {DEFAULT_RUNS_DIR}）",
    )
    serve_p.add_argument(
        "--allow-remote",
        action="store_true",
        help="显式允许非回环目标 URL（默认仅允许本地回环目标）",
    )
    serve_p.add_argument(
        "--replay-dir",
        default=str(DEFAULT_LIVE_REPLAY_DIR),
        metavar="DIR",
        help="回放快照目录（默认仓库内 samples/replay-demo；传空字符串禁用）",
    )
    serve_p.add_argument(
        "--public",
        action="store_true",
        help=(
            "公网部署模式：会话隔离/仅用户自带凭据/公网目标校验；"
            "必须置于可信 HTTPS 反代之后"
        ),
    )

    return parser


# ---------------------------------------------------------------------------
# Lazy integration seams (patched by unit tests; never imported at module load)
# ---------------------------------------------------------------------------

def _call_run_plan(plan_path: Path, runs_dir: Path, **kwargs: Any) -> Any:
    from tapjury.core.runner import run_plan

    return run_plan(plan_path, runs_dir, **kwargs)


def _call_build_run_report(run_dir: Path) -> dict[str, Any]:
    from tapjury.report.build import build_run_report

    return build_run_report(run_dir)


def _call_build_retest_report(
    new_run_dir: Path, original_run_dir: Path
) -> dict[str, Any]:
    from tapjury.report.build import build_retest_report

    return build_retest_report(new_run_dir, original_run_dir)


def _call_run_server(**kwargs: Any) -> int:
    from tapjury.server.app import run_server

    return run_server(**kwargs)


# ---------------------------------------------------------------------------
# Small file / JSON helpers
# ---------------------------------------------------------------------------

def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.{secrets.token_hex(4)}.tmp"
    )
    try:
        with tmp.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _atomic_write_text(path: Path, text: str) -> None:
    _atomic_write_bytes(path, text.encode("utf-8"))


def _ensure_dir(path: Path, label: str) -> None:
    if not path.exists():
        raise _CliError(f"{label}不存在：{path}")
    if not path.is_dir():
        raise _CliError(f"{label}不是目录：{path}")


def _read_json_file(path: Path, label: str) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise _CliError(f"{label}不存在：{path}") from None
    except OSError as exc:
        raise _CliError(f"无法读取 {label}：{exc.strerror or exc}") from None
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise _CliError(f"{label} 不是有效 JSON：{exc}") from None


def _read_run_meta(run_dir: Path) -> dict[str, Any]:
    path = RunPaths(run_dir).run_meta
    if not path.is_file():
        raise _CliError(f"运行目录缺少 run.json：{path}")
    data = _read_json_file(path, "run.json")
    if not isinstance(data, dict):
        raise _CliError("run.json 格式无效（应为 JSON 对象）")
    return data


def _load_run_artifacts(
    run_dir: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Validate a run directory for report/handle and return (run.json, verdicts)."""
    _ensure_dir(run_dir, "运行目录")
    paths = RunPaths(run_dir)
    meta = _read_run_meta(run_dir)

    if not paths.plan.is_file():
        raise _CliError(f"运行目录缺少 plan.json：{paths.plan}")
    plan_doc = _read_json_file(paths.plan, "plan.json")
    if not isinstance(plan_doc, dict):
        raise _CliError("plan.json 格式无效（应为 JSON 对象）")

    if not paths.verdicts.is_file():
        raise _CliError(f"运行目录缺少 verdicts.json：{paths.verdicts}")
    verdicts_doc = _read_json_file(paths.verdicts, "verdicts.json")
    if not isinstance(verdicts_doc, dict):
        raise _CliError("verdicts.json 格式无效（应为 JSON 对象）")
    raw = verdicts_doc.get("verdicts")
    if not isinstance(raw, list):
        raise _CliError("verdicts.json 格式无效（缺少 verdicts 列表）")
    verdicts = [item for item in raw if isinstance(item, dict)]
    return meta, verdicts


# ---------------------------------------------------------------------------
# User-supplied model configuration (T-028)
# ---------------------------------------------------------------------------

def _register_secret_literals(values: Iterable[str]) -> None:
    global _ACTIVE_SECRET_LITERALS
    merged = [item for item in (*_ACTIVE_SECRET_LITERALS, *values) if isinstance(item, str) and item]
    _ACTIVE_SECRET_LITERALS = tuple(dict.fromkeys(merged))


def _redact_secret_text(text: Any, literals: Iterable[str] = ()) -> str:
    out = "" if text is None else str(text)
    for literal in (*_ACTIVE_SECRET_LITERALS, *tuple(literals)):
        if isinstance(literal, str) and literal:
            out = out.replace(literal, "[redacted-secret]")
    return out


def _redact_active(text: Any) -> str:
    return _redact_secret_text(text)


def _collect_secret_literals(value: Any, out: list[str]) -> None:
    """Collect credential values from a config mapping without printing them."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            if isinstance(key, str) and key.strip().lower() in ("api_key", "key", "token"):
                if isinstance(item, str) and item:
                    out.append(item)
                    stripped = item.strip()
                    if stripped and stripped != item:
                        out.append(stripped)
            _collect_secret_literals(item, out)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _collect_secret_literals(item, out)


def _read_secure_model_config_file(path: Path, label: str = "模型配置文件") -> dict[str, Any]:
    """Read a JSON model config file that must be owner-only (0600, no group/other bits)."""
    try:
        info = path.stat()
    except FileNotFoundError:
        raise _CliError(f"{label}不存在：{path}") from None
    except OSError as exc:
        raise _CliError(
            f"无法访问{label}：{path}（{exc.strerror or type(exc).__name__}）"
        ) from None
    if not stat.S_ISREG(info.st_mode):
        raise _CliError(f"{label}不是普通文件：{path}")
    if hasattr(os, "geteuid") and info.st_uid != os.geteuid():
        raise _CliError(f"{label}必须属于当前用户：{path}")
    mode = stat.S_IMODE(info.st_mode)
    if mode & 0o077:
        raise _CliError(
            f"{label}权限过宽（要求仅属主可读写 0600，当前 {mode:04o}）：{path}"
        )
    try:
        with path.open("rb") as handle:
            raw = handle.read(MODEL_CONFIG_MAX_BYTES + 1)
    except OSError as exc:
        raise _CliError(
            f"无法读取{label}：{path}（{exc.strerror or type(exc).__name__}）"
        ) from None
    if len(raw) > MODEL_CONFIG_MAX_BYTES:
        raise _CliError(f"{label}过大（上限 {MODEL_CONFIG_MAX_BYTES // 1024} KiB）：{path}")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise _CliError(f"{label}不是有效 UTF-8 JSON：{path}") from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise _CliError(
            f"{label}不是有效 JSON：第 {exc.lineno} 行第 {exc.colno} 列（{exc.msg}）"
        ) from None
    if not isinstance(data, dict):
        raise _CliError(f"{label}必须是 JSON 对象：{path}")
    return data


def _stdin_is_readable() -> bool:
    try:
        stream = sys.stdin
        if stream is None:
            return False
        isatty = getattr(stream, "isatty", None)
        if callable(isatty):
            try:
                if isatty():
                    return False
            except Exception:
                return False
        return True
    except Exception:
        return False


def _read_stdin_model_config(label: str = "stdin 模型配置") -> dict[str, Any]:
    try:
        raw_text = sys.stdin.read(MODEL_CONFIG_MAX_BYTES + 1)
    except Exception:
        return {}
    if isinstance(raw_text, (bytes, bytearray)):
        try:
            text = bytes(raw_text).decode("utf-8")
        except UnicodeDecodeError:
            raise _CliError(f"{label}不是有效 UTF-8 JSON") from None
    else:
        text = str(raw_text or "")
    if not text.strip():
        return {}
    if len(text) + 1 > MODEL_CONFIG_MAX_BYTES:
        raise _CliError(f"{label}过大（上限 {MODEL_CONFIG_MAX_BYTES // 1024} KiB）")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise _CliError(
            f"{label}不是有效 JSON：第 {exc.lineno} 行第 {exc.colno} 列（{exc.msg}）"
        ) from None
    if not isinstance(data, dict):
        raise _CliError(f"{label}必须是 JSON 对象")
    return data


def _load_raw_model_config_source(
    explicit_path: str | None,
    *,
    allow_stdin: bool,
    label: str = "模型配置文件",
) -> tuple[dict[str, Any], str]:
    """Load raw JSON config from explicit file > env > stdin; never returns content in errors."""
    if explicit_path is not None:
        path_text = str(explicit_path).strip()
        if not path_text:
            raise _CliError(f"{label}路径不能为空")
        if path_text == "-":
            if not allow_stdin:
                raise _CliError(f"{label}不支持从 stdin 读取")
            return _read_stdin_model_config(), "stdin"
        return _read_secure_model_config_file(Path(path_text).expanduser(), label), "file"
    env_path = os.environ.get(MODEL_CONFIG_ENV, "").strip()
    if env_path:
        return (
            _read_secure_model_config_file(
                Path(env_path).expanduser(), f"{label}（{MODEL_CONFIG_ENV}）"
            ),
            "env",
        )
    if allow_stdin and _stdin_is_readable():
        return _read_stdin_model_config(), "stdin"
    return {}, "none"


def _declared_provider(data: Mapping[str, Any], default: str | None = None) -> str | None:
    raw = data.get("provider")
    if raw in (None, ""):
        raw = data.get("kind")
    if raw in (None, ""):
        return default
    if not isinstance(raw, str):
        raise _CliError("模型配置字段 provider/kind 必须是字符串")
    return raw.strip().lower()


def _canonical_provider_entry(
    provider: str,
    data: Mapping[str, Any],
    *,
    include_provider: bool = False,
) -> dict[str, Any]:
    """Extract only known config fields into a canonical, secret-safe mapping."""
    entry: dict[str, Any] = {}
    for alias in ("api_key", "key", "token"):
        value = data.get(alias)
        if value is None:
            continue
        if not isinstance(value, str):
            raise _CliError(f"模型配置字段 {alias} 必须是字符串（{provider}）")
        if value.strip():
            entry["api_key"] = value.strip()
            break
    for name in ("model", "base_url", "endpoint"):
        value = data.get(name)
        if value is None:
            continue
        if not isinstance(value, str):
            raise _CliError(f"模型配置字段 {name} 必须是字符串（{provider}）")
        cleaned = value.strip()
        if cleaned:
            entry[name] = cleaned
    if "timeout" in data and data.get("timeout") is not None:
        raw_timeout = data.get("timeout")
        if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, (int, float)):
            raise _CliError(f"模型配置字段 timeout 必须是正数（{provider}）")
        if not raw_timeout > 0:
            raise _CliError(f"模型配置字段 timeout 必须是正数（{provider}）")
        entry["timeout"] = raw_timeout
    if include_provider:
        declared = _declared_provider(data)
        if declared is not None:
            entry["provider"] = declared
    return entry


def _normalize_model_config(data: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize wrapper ({deepseek, jev}) or flat ModelConfig fields to a wire shape."""
    if not isinstance(data, Mapping):
        raise _CliError("模型配置必须是 JSON 对象")
    has_wrapper = any(name in data for name in MODEL_PROVIDERS)
    if has_wrapper:
        result: dict[str, Any] = {"deepseek": None, "jev": None}
        for provider in MODEL_PROVIDERS:
            if provider not in data:
                continue
            value = data.get(provider)
            if value is None:
                continue
            if not isinstance(value, Mapping):
                raise _CliError(f"模型配置中的 {provider} 必须是 JSON 对象")
            declared = _declared_provider(value, provider)
            if declared != provider:
                raise _CliError(f"模型配置中的 {provider} 的 provider 不一致")
            result[provider] = _canonical_provider_entry(provider, value)
        return result
    declared = _declared_provider(data, "deepseek") or "deepseek"
    if declared not in MODEL_PROVIDERS:
        raise _CliError(f"不支持的模型提供方：{declared}")
    result = {"deepseek": None, "jev": None}
    result[declared] = _canonical_provider_entry(declared, data)
    return result


def _load_command_model_config(args: argparse.Namespace) -> dict[str, Any] | None:
    """Resolve run/retest model config from --model-config-file or the env var.

    Returns None when neither source is configured (keeps existing behavior and
    lets the core fall back to environment credentials).
    """
    explicit = getattr(args, "model_config_file", None)
    env_present = bool(os.environ.get(MODEL_CONFIG_ENV, "").strip())
    if explicit is None and not env_present:
        return None
    raw, _source = _load_raw_model_config_source(
        explicit, allow_stdin=False, label="模型配置文件"
    )
    literals: list[str] = []
    _collect_secret_literals(raw, literals)
    _register_secret_literals(literals)
    normalized = _normalize_model_config(raw)
    _collect_secret_literals(normalized, literals)
    _register_secret_literals(literals)
    if normalized.get("deepseek") is None:
        raise _CliError(
            "模型配置缺少 deepseek 配置（仅配置 jev 无法运行：Jev 动作选择仍需 DeepSeek 文本模型）"
        )
    return normalized


def _ephemeral_env_model_config_path() -> Path | None:
    """Return the env-provided credential path only when marked ephemeral.

    The server sets ``TAPJURY_MODEL_CONFIG_EPHEMERAL=1`` when it created the
    secrets file for this child process; anything else is caller-owned.
    """
    if os.environ.get(MODEL_CONFIG_EPHEMERAL_ENV) != "1":
        return None
    env_path = os.environ.get(MODEL_CONFIG_ENV, "").strip()
    if not env_path:
        return None
    return Path(env_path).expanduser()


def _ephemeral_model_config_path(args: argparse.Namespace) -> Path | None:
    """Path of the server-issued ephemeral model config this CLI must delete.

    Only when the config source is the environment variable (no explicit
    ``--model-config-file``, including stdin ``-``) and the spawning server
    marked the file ephemeral. Explicit user files always win and are kept;
    the env file is then left untouched as well.
    """
    if getattr(args, "model_config_file", None) is not None:
        return None
    return _ephemeral_env_model_config_path()


def _ephemeral_model_config_path_from_argv(argv: list[str]) -> Path | None:
    """Conservative fallback when argparse fails before building Namespace.

    Only ``run``/``retest`` and ``models test`` read model config, and any
    explicit ``--model-config-file`` option (including abbreviations) disables
    cleanup so a user file/env value is never deleted by mistake.
    """
    if not argv:
        return None
    command: str | None = None
    if argv[0] in ("run", "retest"):
        command = argv[0]
    elif argv[0] == "models":
        for token in argv[1:]:
            if token == "--":
                break
            if token.startswith("-"):
                continue
            if token == "test":
                command = "models test"
            break
    if command is None:
        return None
    for token in argv:
        if token == "--":
            break
        if token.startswith("--"):
            name = token.split("=", 1)[0]
            if len(name) >= 3 and "--model-config-file".startswith(name):
                return None
    return _ephemeral_env_model_config_path()


def _remove_ephemeral_model_config_file(path: Path | None) -> None:
    """Best-effort unlink of a server-issued ephemeral credential file.

    ``lstat`` is used so only regular files are removed: symlinks and other
    non-regular paths are left untouched (symlink targets are never followed).
    Missing files and any deletion error are ignored; cleanup must not change
    exit codes or output.
    """
    if path is None:
        return
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode):
            return
        os.unlink(path)
    except OSError:
        pass


def _build_provider_model_config(provider: str, entry: Mapping[str, Any]) -> Any:
    from tapjury.core.models import ModelConfig

    kwargs: dict[str, Any] = {
        "provider": provider,
        "model": entry.get("model", ""),
        "api_key": entry.get("api_key", ""),
        "base_url": entry.get("base_url", ""),
        "endpoint": entry.get("endpoint", ""),
    }
    if "timeout" in entry:
        kwargs["timeout"] = entry["timeout"]
    return ModelConfig(**kwargs)


def _build_run_plan_model_config(model_config: Mapping[str, Any] | None) -> Any:
    """Build the non-live ``run_plan(model_config=...)`` value from normalized config.

    When the normalized wrapper carries a non-empty ``jev`` entry, return a
    ``{"deepseek": ModelConfig, "jev": ModelConfig}`` mapping so core enables
    ``JevActionSelector`` (``model_mode=deepseek+jev``). Without ``jev`` the
    legacy single DeepSeek ``ModelConfig`` is returned unchanged.
    """
    if model_config is None:
        return None
    deepseek_entry = model_config.get("deepseek")
    if not isinstance(deepseek_entry, Mapping):
        raise _CliError(
            "模型配置缺少 deepseek 配置（仅配置 jev 无法运行：Jev 动作选择仍需 DeepSeek 文本模型）"
        )
    deepseek_config = _build_provider_model_config("deepseek", deepseek_entry)
    jev_entry = model_config.get("jev")
    if isinstance(jev_entry, Mapping) and jev_entry:
        return {
            "deepseek": deepseek_config,
            "jev": _build_provider_model_config("jev", jev_entry),
        }
    return deepseek_config


def _extract_models_test_config(kind: str, raw: Mapping[str, Any]) -> dict[str, Any]:
    """Pick the provider-specific mapping for ``models test --kind``."""
    if not raw:
        return {}
    has_wrapper = any(name in raw for name in MODEL_PROVIDERS)
    if has_wrapper:
        value = raw.get(kind)
        if value is None:
            return {}
        if not isinstance(value, Mapping):
            raise _CliError(f"模型配置中的 {kind} 必须是 JSON 对象")
        declared = _declared_provider(value, kind)
        if declared != kind:
            raise _CliError(f"模型配置中的 {kind} 的 provider 不一致")
        return _canonical_provider_entry(kind, value)
    return _canonical_provider_entry(kind, raw, include_provider=True)


# ---------------------------------------------------------------------------
# Counts / summaries
# ---------------------------------------------------------------------------

def _counts_from_verdicts(
    verdicts: list[dict[str, Any]], *, must_total: int | None = None
) -> dict[str, int]:
    results = [str(item.get("result", "")) for item in verdicts if isinstance(item, dict)]
    pass_count = results.count("PASS")
    fail_count = results.count("FAIL")
    blocked_count = results.count("BLOCKED")
    not_run_count = results.count("NOT_RUN")
    planned = len(results) if must_total is None else int(must_total)
    return {
        "must_total": planned,
        "attempted": pass_count + fail_count + blocked_count,
        "conclusive": pass_count + fail_count,
        "pass": pass_count,
        "fail": fail_count,
        "blocked": blocked_count,
        "not_run": not_run_count,
    }


def _planned_must_total(run_dir: Path, fallback: int) -> int:
    try:
        plan = Plan.load(RunPaths(run_dir).plan)
        return len(plan.must_cases())
    except Exception:
        return fallback


def _summary_counts(
    report: Any,
    verdicts: list[dict[str, Any]],
    run_dir: Path,
) -> dict[str, int]:
    fallback_planned = len(verdicts)
    planned = _planned_must_total(run_dir, fallback_planned)
    counts = _counts_from_verdicts(verdicts, must_total=planned)
    if isinstance(report, dict) and isinstance(report.get("counts"), dict):
        report_counts = report["counts"]
        for key in COUNT_KEYS:
            if key in report_counts:
                try:
                    counts[key] = int(report_counts[key])
                except (TypeError, ValueError):
                    pass
    return counts


def _report_run_id(report: Any, meta: dict[str, Any], run_dir: Path) -> str:
    if isinstance(report, dict):
        value = report.get("run_id")
        if isinstance(value, str) and value.strip():
            return value.strip()
    value = meta.get("run_id")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return run_dir.name


def _build_summary(
    outcome: Any, run_dir: Path, report: dict[str, Any] | None
) -> dict[str, Any]:
    paths = RunPaths(run_dir)
    run_id = getattr(outcome, "run_id", None)
    if not isinstance(run_id, str) or not run_id:
        run_id = run_dir.name
    raw_verdicts = getattr(outcome, "verdicts", None)
    verdicts = raw_verdicts if isinstance(raw_verdicts, list) else []
    counts = _summary_counts(report, verdicts, run_dir)
    return {
        "run_id": run_id,
        "run_dir": str(run_dir),
        "report_json": str(paths.report_json),
        "report_md": str(paths.report_md),
        "counts": counts,
        "exit_code": 0,
        "live_url": None,
        "report_url": None,
    }


def _emit_summary(summary: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return
    print(f"run_id: {summary['run_id']}")
    print(f"run_dir: {summary['run_dir']}")
    print(f"report_md: {summary['report_md']}")
    print(f"report_json: {summary['report_json']}")
    counts = summary["counts"]
    print("counts: " + " ".join(f"{key}={counts[key]}" for key in COUNT_KEYS))


# ---------------------------------------------------------------------------
# Signal handling and run/report execution
# ---------------------------------------------------------------------------

def _install_sigint_handler(stop_event: threading.Event) -> Callable[[], None]:
    """Make SIGINT set ``stop_event`` (equivalent to stop_all) in the main thread."""
    if threading.current_thread() is not threading.main_thread():
        return lambda: None
    try:
        previous = signal.getsignal(signal.SIGINT)
    except (ValueError, OSError):
        return lambda: None

    def _handler(signum: int, frame: Any) -> None:
        stop_event.set()

    try:
        signal.signal(signal.SIGINT, _handler)
    except (ValueError, OSError):
        return lambda: None

    def _restore() -> None:
        try:
            signal.signal(signal.SIGINT, previous)
        except (ValueError, OSError, TypeError):
            pass

    return _restore


def _invoke_report_builder(
    builder: Callable[[], Any], *, failure_prefix: str
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        report = builder()
    except ImportError as exc:
        return None, f"tapjury: 无法加载报告模块 tapjury.report.build：{exc}"
    except Exception as exc:
        return None, f"tapjury: {failure_prefix}：{type(exc).__name__}: {exc}"
    if not isinstance(report, dict):
        return None, f"tapjury: {failure_prefix}：报告构建器返回值不是 JSON 对象"
    return report, None


def _resolve_exit_code(outcome: Any, *, report_failed: bool) -> int:
    if report_failed:
        return 4
    code = getattr(outcome, "exit_code", None)
    if isinstance(code, bool) or not isinstance(code, int):
        return 4
    if code in (0, 1, 2, 3, 4):
        return code
    return 4


def _execute_plan_command(
    plan_path: Path,
    runs_dir: Path,
    *,
    run_id: str | None,
    max_steps: int,
    retest_of: dict[str, Any] | None,
    report_kind: str,
    original_run_dir: Path | None,
    as_json: bool,
    model_config: Any = None,
) -> int:
    stop_event = threading.Event()
    restore = _install_sigint_handler(stop_event)
    try:
        try:
            call_kwargs: dict[str, Any] = {
                "run_id": run_id,
                "max_steps": max_steps,
                "retest_of": retest_of,
                "stop_event": stop_event,
            }
            if model_config is not None:
                call_kwargs["model_config"] = model_config
            outcome = _call_run_plan(plan_path, runs_dir, **call_kwargs)
        except PlanError:
            raise
        except KeyboardInterrupt:
            stop_event.set()
            print("tapjury: 运行被中断，未能生成报告", file=sys.stderr)
            return 4
        except Exception as exc:
            print(
                f"tapjury: 运行失败：{type(exc).__name__}: {_redact_active(exc)}",
                file=sys.stderr,
            )
            return 4

        run_dir = Path(outcome.run_dir)
        if report_kind == "retest":
            assert original_run_dir is not None
            builder: Callable[[], Any] = lambda: _call_build_retest_report(
                run_dir, original_run_dir
            )
        else:
            builder = lambda: _call_build_run_report(run_dir)
        report, report_error = _invoke_report_builder(
            builder, failure_prefix="报告生成失败"
        )
        if report_error is not None:
            print(_redact_active(report_error), file=sys.stderr)
        exit_code = _resolve_exit_code(outcome, report_failed=report_error is not None)
        summary = _build_summary(outcome, run_dir, report)
        summary["exit_code"] = exit_code
        _emit_summary(summary, as_json)
        return exit_code
    finally:
        restore()


# ---------------------------------------------------------------------------
# Live web service helpers (tapjury serve + --live)
# ---------------------------------------------------------------------------

class _TransportError(RuntimeError):
    """A local TapJury service request could not be completed."""


def _http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    *,
    timeout: float = HTTP_TIMEOUT,
) -> tuple[int, dict[str, Any]]:
    """Send one local JSON request (proxy env bypassed); return status/body."""
    data: bytes | None = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    status = 0
    raw = b""
    try:
        with opener.open(request, timeout=timeout) as response:
            status = getattr(response, "status", None)
            if status is None:
                status = response.getcode()
            status = int(status)
            raw = response.read()
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        try:
            raw = exc.read()
        except Exception:
            raw = b""
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as exc:
        reason = getattr(exc, "reason", None) or str(exc) or type(exc).__name__
        raise _TransportError(f"{method} {url} 失败：{reason}") from None
    body: dict[str, Any] = {}
    if raw:
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            parsed = None
        if isinstance(parsed, dict):
            body = parsed
        else:
            text = raw.decode("utf-8", errors="replace").strip()
            if text:
                body = {"error": text[:500]}
    return status, body


def _api_failure_detail(status: int, body: dict[str, Any]) -> str:
    parts = [f"HTTP {status}"]
    code = body.get("code")
    if isinstance(code, str) and code.strip():
        parts.append(code.strip())
    detail = "；".join(parts)
    error = body.get("error")
    if isinstance(error, str) and error.strip():
        detail += f"：{error.strip()}"
    return detail


def _live_health(
    base_url: str, *, timeout: float = HEALTH_TIMEOUT
) -> dict[str, Any] | None:
    """Return the ``/api/health`` body when the service is healthy, else None."""
    try:
        status, body = _http_json("GET", base_url + "/api/health", timeout=timeout)
    except _TransportError:
        return None
    if status == 200 and body.get("ok") is True:
        return body
    return None


def _check_live_runs_dir(
    base_url: str,
    health: Any,
    runs_dir_abs: Path,
) -> None:
    """Refuse to reuse a service whose ``runs_dir`` cannot be proven to match.

    U-07: a healthy server on the same port may serve a different runs_dir;
    reusing it would make the CLI read live events/report paths from the wrong
    local directory. Missing/unparseable ``runs_dir`` is treated conservatively
    as a mismatch.
    """
    hint = (
        "请统一 --runs-dir，或设置 TAPJURY_SERVER_URL 指向使用相同 runs_dir 的服务"
    )
    raw = health.get("runs_dir") if isinstance(health, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        raise _CliError(
            f"TapJury 服务（{base_url}）的 /api/health 未返回可比较的 runs_dir，"
            f"无法确认与本次 --runs-dir（{runs_dir_abs}）一致；"
            f"已拒绝复用该服务（不会另起第二个服务）。{hint}"
        )
    try:
        server_runs_dir = Path(raw.strip()).expanduser().resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise _CliError(
            f"TapJury 服务（{base_url}）的 /api/health 返回的 runs_dir 无法解析"
            f"（{raw!r}：{exc}），无法确认与本次 --runs-dir（{runs_dir_abs}）一致；"
            f"已拒绝复用该服务（不会另起第二个服务）。{hint}"
        ) from None
    if server_runs_dir != runs_dir_abs:
        raise _CliError(
            f"TapJury 服务（{base_url}）使用的 runs_dir 与本次 --runs-dir 不一致："
            f"服务端 {server_runs_dir}，本次 {runs_dir_abs}；"
            f"已拒绝复用该服务（不会另起第二个服务）。{hint}"
        )


def _spawn_live_server(cmd: list[str]) -> subprocess.Popen[Any]:
    """Start a detached ``tapjury serve`` process (T-021 F-05).

    The child gets its own session/process group (``start_new_session``) so
    terminal signals (Ctrl-C/SIGHUP) or the CLI exiting do not kill it, and no
    inherited stdio so it neither keeps the caller's pipes open nor blocks the
    waiting caller. It is intentionally left running after a successful run.
    """
    env = dict(os.environ)
    env.setdefault("PYTHONUNBUFFERED", "1")
    return subprocess.Popen(
        cmd,
        cwd=str(REPO_ROOT),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        start_new_session=True,
        close_fds=True,
    )


def _stop_live_server(proc: Any) -> None:
    if proc is None:
        return
    try:
        poll = getattr(proc, "poll", None)
        alive = True if not callable(poll) else poll() is None
        if not alive:
            return
        terminate = getattr(proc, "terminate", None)
        if callable(terminate):
            terminate()
        wait = getattr(proc, "wait", None)
        if callable(wait):
            try:
                wait(timeout=3.0)
            except TypeError:
                wait()
            except subprocess.TimeoutExpired:
                kill = getattr(proc, "kill", None)
                if callable(kill):
                    kill()
                try:
                    wait(timeout=3.0)
                except Exception:
                    pass
    except Exception:
        pass


def _live_base_url() -> str:
    env_url = os.environ.get("TAPJURY_SERVER_URL", "").strip()
    if env_url:
        parsed = urllib.parse.urlsplit(env_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise _CliError(f"TAPJURY_SERVER_URL 不是有效的 http(s) 地址：{env_url}")
        try:
            parsed.port
        except ValueError:
            raise _CliError(f"TAPJURY_SERVER_URL 端口无效：{env_url}") from None
        return env_url.rstrip("/")
    port_raw = os.environ.get("TAPJURY_SERVER_PORT", "").strip()
    if port_raw:
        try:
            port = int(port_raw)
        except ValueError:
            raise _CliError(f"TAPJURY_SERVER_PORT 不是有效整数：{port_raw}") from None
        if not 1 <= port <= 65535:
            raise _CliError(f"TAPJURY_SERVER_PORT 必须在 1-65535 之间：{port_raw}")
    else:
        port = DEFAULT_SERVER_PORT
    return f"http://{DEFAULT_SERVER_HOST}:{port}"


def _ensure_live_server(
    base_url: str,
    runs_dir_abs: Path,
    *,
    allow_remote: bool,
) -> Any:
    """Return a spawned server process, or None when an existing server is healthy."""
    health = _live_health(base_url)
    if health:
        _check_live_runs_dir(base_url, health, runs_dir_abs)
        return None
    parsed = urllib.parse.urlsplit(base_url)
    host = parsed.hostname or ""
    if parsed.scheme != "http" or host not in {"127.0.0.1", "localhost", "::1"}:
        raise _CliError(
            f"TapJury 本地服务不可用（{base_url}），且该地址不是可自动启动的本机回环 "
            "http 地址；请先手动运行 tapjury serve 或设置可用的 TAPJURY_SERVER_URL"
        )
    try:
        port = parsed.port
    except ValueError:
        raise _CliError(f"服务地址端口无效：{base_url}") from None
    if port is None:
        port = 80
    if not 1 <= port <= 65535:
        raise _CliError(f"服务端口无效：{port}")
    cmd = [
        sys.executable,
        "-m",
        "tapjury",
        "serve",
        "--host",
        host,
        "--port",
        str(port),
        "--runs-dir",
        str(runs_dir_abs),
    ]
    if allow_remote:
        cmd.append("--allow-remote")
    try:
        proc = _spawn_live_server(cmd)
    except Exception as exc:
        raise _CliError(
            f"无法启动本地 tapjury serve：{type(exc).__name__}: {exc}"
        ) from None
    try:
        deadline = time.monotonic() + SERVER_START_TIMEOUT
        while True:
            poll = getattr(proc, "poll", None)
            if callable(poll):
                try:
                    code = poll()
                except Exception:
                    code = None
                if code is not None:
                    raise _CliError(
                        f"本地 tapjury serve 启动失败（退出码 {code}）：{base_url}"
                    )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            health = _live_health(
                base_url, timeout=min(HEALTH_TIMEOUT, max(0.05, remaining))
            )
            if health:
                _check_live_runs_dir(base_url, health, runs_dir_abs)
                return proc
            time.sleep(min(0.1, max(0.0, deadline - time.monotonic())))
        raise _CliError(
            f"本地 tapjury serve 在 {SERVER_START_TIMEOUT:g} 秒内未就绪：{base_url}"
        )
    except BaseException:
        # Any startup failure or interruption (including KeyboardInterrupt)
        # must not leave the freshly spawned server behind.
        _stop_live_server(proc)
        raise


def _emit_live_server_epilogue(base_url: str, stream: Any) -> None:
    """Tell the user the self-started service is intentionally left running."""
    print(f"服务地址: {base_url.rstrip('/')}/", file=stream, flush=True)
    print(LIVE_SERVER_KEEP_RUNNING_NOTICE, file=stream, flush=True)


def _full_live_url(base_url: str, value: Any, fallback_path: str) -> str:
    if isinstance(value, str) and value.strip():
        candidate = value.strip()
        if candidate.startswith("http://") or candidate.startswith("https://"):
            return candidate
        return base_url.rstrip("/") + "/" + candidate.lstrip("/")
    return base_url.rstrip("/") + fallback_path


def _load_plan_for_live(path: Path) -> tuple[dict[str, Any], Plan]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PlanError(f"cannot read plan {path}: {exc.strerror or exc}") from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PlanError(f"plan is not valid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise PlanError("plan must be a JSON object")
    plan = Plan.from_dict(data)
    plan.validate()
    if plan.target is None:  # pragma: no cover - validate rejects
        raise PlanError("target is required")
    if plan.target.platform != "web":
        raise PlanError(f"平台 {plan.target.platform!r} 尚未支持/未验证；当前仅支持 web")
    return data, plan


def _reject_runs_dir_inside_original(original_dir: Path, runs_dir: Path) -> None:
    try:
        original_resolved = original_dir.expanduser().resolve()
        runs_resolved = runs_dir.expanduser().resolve()
    except OSError as exc:
        raise _CliError(f"无法解析路径：{exc}") from None
    if runs_resolved == original_resolved or runs_resolved.is_relative_to(original_resolved):
        raise _CliError(
            f"--runs-dir 不能等于或位于原运行目录内：{runs_dir}（原运行目录 {original_dir}）"
        )


def _live_counts_from_report(report: dict[str, Any] | None) -> dict[str, int] | None:
    if not isinstance(report, dict):
        return None
    raw = report.get("counts")
    if not isinstance(raw, dict):
        return None
    counts: dict[str, int] = {}
    for key in COUNT_KEYS:
        if key in raw:
            value = raw.get(key)
            if isinstance(value, bool):
                return None
            try:
                counts[key] = int(value)
            except (TypeError, ValueError):
                return None
        else:
            counts[key] = 0
    total_results = counts["pass"] + counts["fail"] + counts["blocked"] + counts["not_run"]
    if counts["must_total"] <= 0 and total_results > 0:
        counts["must_total"] = total_results
    if counts["must_total"] < total_results:
        counts["must_total"] = total_results
    return counts


def _live_exit_code(counts: dict[str, int] | None, run_status: str) -> int:
    if run_status == "error":
        return 4
    if counts is None or counts["must_total"] <= 0:
        return 4
    if counts["fail"] > 0:
        return 1
    if counts["blocked"] > 0 or counts["not_run"] > 0:
        return 2
    if counts["pass"] == counts["must_total"]:
        return 0
    return 4


def _emit_live_progress_events(
    run_dir: Path,
    last_seq: int,
    stream: Any,
    last_status: dict[str, tuple[str, str]],
) -> int:
    events = read_events(run_dir, since=last_seq)
    for event in events:
        seq = event.get("seq")
        if isinstance(seq, int) and not isinstance(seq, bool) and seq > last_seq:
            last_seq = seq
        event_type = event.get("type")
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        case_id = event.get("case_id") or data.get("case_id") or "?"
        line = ""
        if event_type == "case_started":
            user_name = data.get("user_name") or data.get("user_id") or ""
            title = data.get("title") or ""
            line = f"[{case_id}] {user_name} 开始：{title}".rstrip("：")
        elif event_type == "status":
            state = str(data.get("state") or "")
            label = str(data.get("label") or state)
            key = (state, label)
            if last_status.get(str(case_id)) == key:
                continue
            last_status[str(case_id)] = key
            line = f"[{case_id}] {state or 'status'}：{label}"
        elif event_type == "verdict":
            result = str(data.get("result") or "")
            reason = str(data.get("reason") or "")
            issue = data.get("issue") if isinstance(data.get("issue"), dict) else None
            suffix = ""
            if issue:
                pri = str(issue.get("priority") or "")
                title = str(issue.get("title") or "")
                if pri or title:
                    suffix = " [" + " ".join(part for part in (pri, title) if part) + "]"
            line = f"[{case_id}] 结论：{result}{suffix}"
            if reason:
                line += f"（{reason}）"
        if line:
            print(line, file=stream, flush=True)
    return last_seq


def _fetch_live_report(
    base_url: str,
    run_id: str,
    *,
    run_status: str,
) -> dict[str, Any] | None:
    url = f"{base_url}/api/runs/{urllib.parse.quote(run_id, safe='')}/report"
    if run_status == "error":
        try:
            status, body = _http_json("GET", url, timeout=HTTP_TIMEOUT)
        except _TransportError as exc:
            raise _CliError(f"TapJury 服务请求失败：{exc}") from None
        return body if status == 200 and body else None
    deadline = time.monotonic() + REPORT_WAIT_TIMEOUT
    while True:
        try:
            status, body = _http_json("GET", url, timeout=HTTP_TIMEOUT)
        except _TransportError as exc:
            raise _CliError(f"TapJury 服务请求失败：{exc}") from None
        if status == 200:
            return body
        if status == 404:
            if time.monotonic() >= deadline:
                return None
            time.sleep(REPORT_POLL_INTERVAL)
            continue
        raise _CliError(f"获取运行报告失败（{_api_failure_detail(status, body)}）")


def _poll_live_run(
    base_url: str,
    run_id: str,
    run_dir: Path,
    *,
    stream: Any,
    stop_event: threading.Event,
) -> tuple[str, dict[str, Any]]:
    quoted = urllib.parse.quote(run_id, safe="")
    detail_url = f"{base_url}/api/runs/{quoted}"
    stop_url = f"{base_url}/api/runs/{quoted}/stop"
    last_seq = 0
    last_status: dict[str, tuple[str, str]] = {}
    stop_sent = False
    while True:
        if stop_event.is_set() and not stop_sent:
            try:
                status, body = _http_json(
                    "POST", stop_url, {"case_id": None}, timeout=HTTP_TIMEOUT
                )
                if status == 200:
                    stop_sent = True
                elif status != 404:
                    stop_sent = True
                    print(
                        f"tapjury: 停止请求失败（{_redact_active(_api_failure_detail(status, body))}）",
                        file=sys.stderr,
                        flush=True,
                    )
            except _TransportError as exc:
                stop_sent = True
                print(f"tapjury: 停止请求失败：{_redact_active(exc)}", file=sys.stderr, flush=True)
        try:
            status, detail = _http_json("GET", detail_url, timeout=HTTP_TIMEOUT)
        except _TransportError as exc:
            raise _CliError(f"查询运行状态失败：{exc}") from None
        if status == 404:
            raise _CliError(f"TapJury 服务找不到运行：{run_id}")
        if status != 200:
            raise _CliError(f"查询运行状态失败（{_api_failure_detail(status, detail)}）")
        last_seq = _emit_live_progress_events(run_dir, last_seq, stream, last_status)
        run_status = detail.get("status")
        if not isinstance(run_status, str) or not run_status:
            raise _CliError("TapJury 服务返回的运行状态缺少 status 字段")
        if run_status in FINAL_RUN_STATUSES:
            _emit_live_progress_events(run_dir, last_seq, stream, last_status)
            return run_status, detail
        time.sleep(LIVE_POLL_INTERVAL)


def _execute_live_request(
    *,
    base_url: str,
    runs_dir: Path,
    allow_remote: bool,
    request_path: str,
    payload: dict[str, Any],
    as_json: bool,
) -> int:
    runs_dir_abs = runs_dir.expanduser().resolve()
    proc = _ensure_live_server(base_url, runs_dir_abs, allow_remote=allow_remote)
    stop_event = threading.Event()
    restore = _install_sigint_handler(stop_event)
    stream = sys.stderr if as_json else sys.stdout
    run_created = False
    try:
        try:
            status, data = _http_json(
                "POST", base_url + request_path, payload, timeout=HTTP_TIMEOUT
            )
        except _TransportError as exc:
            raise _CliError(f"TapJury 服务请求失败：{exc}") from None
        if status not in (200, 201, 202):
            raise _CliError(
                f"TapJury 服务拒绝了请求（{_api_failure_detail(status, data)}）"
            )
        run_id = data.get("run_id")
        if not isinstance(run_id, str) or not run_id.strip():
            raise _CliError("TapJury 服务响应缺少 run_id")
        run_id = run_id.strip()
        if not is_safe_run_id(run_id):
            raise _CliError(f"TapJury 服务返回了无效的 run_id：{run_id!r}")
        run_created = True
        live_url = _full_live_url(base_url, data.get("live_url"), f"/live/{run_id}")
        report_url = _full_live_url(base_url, data.get("report_url"), f"/report/{run_id}")
        print(f"run_id: {run_id}", file=stream, flush=True)
        print(f"live_url: {live_url}", file=stream, flush=True)
        print(f"report_url: {report_url}", file=stream, flush=True)

        run_dir = runs_dir_abs / run_id
        run_status, _detail = _poll_live_run(
            base_url, run_id, run_dir, stream=stream, stop_event=stop_event
        )
        report = _fetch_live_report(base_url, run_id, run_status=run_status)
        counts = _live_counts_from_report(report)
        exit_code = _live_exit_code(counts, run_status)
        if counts is None:
            counts = {key: 0 for key in COUNT_KEYS}
        if report is None:
            print(
                "tapjury: 运行结束但未能获取 report（报告可能尚未生成或生成失败）",
                file=sys.stderr,
                flush=True,
            )
        paths = RunPaths(run_dir)
        summary = {
            "run_id": run_id,
            "run_dir": str(run_dir),
            "report_json": str(paths.report_json),
            "report_md": str(paths.report_md),
            "counts": counts,
            "exit_code": exit_code,
            "live_url": live_url,
            "report_url": report_url,
        }
        if as_json:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            print(f"run_id: {summary['run_id']}")
            print(f"run_dir: {summary['run_dir']}")
            print(f"report_md: {summary['report_md']}")
            print(f"report_json: {summary['report_json']}")
            print(f"report_url: {summary['report_url']}")
            print(f"live_url: {summary['live_url']}")
            print("counts: " + " ".join(f"{key}={counts[key]}" for key in COUNT_KEYS))
        return exit_code
    finally:
        restore()
        if proc is not None:
            if run_created:
                # F-05: keep the self-started service alive after the CLI
                # exits (success, failure exit code or SIGINT) so an already
                # opened live page can see the end state and open the report.
                _emit_live_server_epilogue(base_url, stream)
            else:
                # The request failed before any run was created: stop the
                # self-started server so it does not linger unused.
                _stop_live_server(proc)


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------

def _cmd_run(args: argparse.Namespace) -> int:
    if args.max_steps < 1:
        raise _CliError("--max-steps 必须为正整数")
    live = bool(getattr(args, "live", False))
    if live and args.run_id is not None:
        raise _CliError("--live 模式下 run_id 由本地服务生成，不能使用 --run-id")
    model_config = _load_command_model_config(args)
    if live:
        plan_doc, plan = _load_plan_for_live(Path(args.plan))
        payload: dict[str, Any] = {"plan": plan_doc, "max_steps": args.max_steps}
        if model_config is not None:
            payload["model_config"] = model_config
        return _execute_live_request(
            base_url=_live_base_url(),
            runs_dir=Path(args.runs_dir),
            allow_remote=bool(plan.safety.allow_remote),
            request_path="/api/runs",
            payload=payload,
            as_json=bool(args.json),
        )
    run_model_config = _build_run_plan_model_config(model_config)
    return _execute_plan_command(
        Path(args.plan),
        Path(args.runs_dir),
        run_id=args.run_id,
        max_steps=args.max_steps,
        retest_of=None,
        report_kind="run",
        original_run_dir=None,
        as_json=bool(args.json),
        model_config=run_model_config,
    )


def _cmd_retest_live(
    args: argparse.Namespace,
    original_dir: Path,
    runs_dir: Path,
    *,
    model_config: dict[str, Any] | None = None,
) -> int:
    raw_cases = args.case if isinstance(args.case, list) else [args.case]
    requested: list[str] = []
    for raw in raw_cases:
        case_id = str(raw).strip()
        if not case_id:
            raise _CliError("--case 不能为空")
        if case_id not in requested:
            requested.append(case_id)
    if not requested:  # pragma: no cover - argparse requires --case
        raise _CliError("至少需要选择一个原计划必测 case")
    if len(requested) > 1:
        raise _CliError("--live 每次仅支持一个 --case（服务端每次复测单项）")
    case_id = requested[0]
    target_version = str(args.target_version).strip()
    if not target_version:
        raise _CliError("--target-version 不能为空")
    entry: str | None = None
    if args.entry is not None:
        entry = str(args.entry).strip()
        if not entry:
            raise _CliError("--entry 不能为空")
    original_run_id = original_dir.resolve().name
    if not is_safe_run_id(original_run_id):
        raise _CliError(f"无法从 --run 目录名得到合法 run_id：{original_dir}")

    allow_remote = False
    plan_path = original_dir / "plan.json"
    if plan_path.is_file():
        original_plan = Plan.load(plan_path)
        try:
            case = original_plan.case(case_id)
        except KeyError:
            raise _CliError(f"--case {case_id} 不在原计划中") from None
        if case.scope != Scope.MUST.value:
            raise _CliError(f"--case {case_id} 不是原计划必测（must）case")
        allow_remote = bool(original_plan.safety.allow_remote)
        if entry is not None:
            parsed_entry = urllib.parse.urlsplit(entry)
            if parsed_entry.scheme not in ("http", "https") or not parsed_entry.hostname:
                raise _CliError("--entry 必须是 http(s) URL")
            if parsed_entry.hostname not in {"localhost", "127.0.0.1", "::1"} and not allow_remote:
                raise _CliError(
                    "复测入口主机不是本地回环地址；需要原计划显式 allow_remote=true 或使用本地入口"
                )
    request_path = f"/api/runs/{urllib.parse.quote(original_run_id, safe='')}/retest"
    payload: dict[str, Any] = {
        "case_id": case_id,
        "target_version": target_version,
        "entry": entry,
        "max_steps": args.max_steps,
    }
    if model_config is not None:
        payload["model_config"] = model_config
    return _execute_live_request(
        base_url=_live_base_url(),
        runs_dir=runs_dir,
        allow_remote=allow_remote,
        request_path=request_path,
        payload=payload,
        as_json=bool(args.json),
    )


def _cmd_retest(args: argparse.Namespace) -> int:
    if args.max_steps < 1:
        raise _CliError("--max-steps 必须为正整数")

    original_dir = Path(args.run)
    _ensure_dir(original_dir, "原运行目录")
    runs_dir = Path(args.runs_dir)
    _reject_runs_dir_inside_original(original_dir, runs_dir)
    live = bool(getattr(args, "live", False))
    if live and args.run_id is not None:
        raise _CliError("--live 模式下新 run_id 由本地服务生成，不能使用 --run-id")
    model_config = _load_command_model_config(args)
    if live:
        return _cmd_retest_live(
            args, original_dir, runs_dir, model_config=model_config
        )

    required = (
        ("plan.json", original_dir / "plan.json"),
        ("run.json", original_dir / "run.json"),
        ("report.json", original_dir / "report.json"),
        ("verdicts.json", original_dir / "verdicts.json"),
    )
    for label, file_path in required:
        if not file_path.is_file():
            raise _CliError(f"原运行缺少 {label}：{file_path}")

    try:
        original_plan = Plan.load(original_dir / "plan.json")
    except PlanError as exc:
        raise _CliError(f"原运行 plan.json 无效：{exc}") from None
    if original_plan.target is None:  # pragma: no cover - Plan.load validates this
        raise _CliError("原运行 plan.json 缺少 target")

    original_meta = _read_json_file(original_dir / "run.json", "原运行 run.json")
    if not isinstance(original_meta, dict):
        raise _CliError("原运行 run.json 格式无效（应为 JSON 对象）")
    original_run_id = original_meta.get("run_id")
    if not isinstance(original_run_id, str) or not original_run_id.strip():
        raise _CliError("原运行 run.json 缺少 run_id")
    original_run_id = original_run_id.strip()

    verdicts_doc = _read_json_file(original_dir / "verdicts.json", "原运行 verdicts.json")
    if not isinstance(verdicts_doc, dict):
        raise _CliError("原运行 verdicts.json 格式无效（应为 JSON 对象）")
    report_doc = _read_json_file(original_dir / "report.json", "原运行 report.json")
    if not isinstance(report_doc, dict):
        raise _CliError("原运行 report.json 格式无效（应为 JSON 对象）")

    cases_by_id = {case.case_id: case for case in original_plan.cases}
    requested: list[str] = []
    raw_cases = args.case if isinstance(args.case, list) else [args.case]
    for raw in raw_cases:
        case_id = str(raw).strip()
        if not case_id:
            raise _CliError("--case 不能为空")
        case = cases_by_id.get(case_id)
        if case is None:
            raise _CliError(f"--case {case_id} 不在原计划中")
        if case.scope != Scope.MUST.value:
            raise _CliError(f"--case {case_id} 不是原计划必测（must）case")
        if case_id not in requested:
            requested.append(case_id)
    requested_set = set(requested)
    selected_ids = [
        case.case_id for case in original_plan.cases if case.case_id in requested_set
    ]
    if not selected_ids:  # pragma: no cover - guarded by loop above
        raise _CliError("至少需要选择一个原计划必测 case")

    original_version = original_plan.target.version

    derived_data = original_plan.to_dict()
    derived_data["plan_id"] = f"{original_plan.plan_id}-retest"
    target_data = dict(derived_data.get("target") or {})
    target_data["version"] = args.target_version
    if args.entry is not None:
        target_data["entry"] = args.entry
    derived_data["target"] = target_data
    derived_data["cases"] = [
        case.to_dict()
        for case in original_plan.cases
        if case.case_id in requested_set and case.scope == Scope.MUST.value
    ]
    derived = Plan.from_dict(derived_data)
    try:
        derived.validate()
    except PlanError as exc:
        raise _CliError(f"派生复测计划无效：{exc}") from None

    retest_of = {
        "run_id": original_run_id,
        "case_ids": selected_ids,
        "target_version_from": original_version,
    }

    run_model_config = _build_run_plan_model_config(model_config)

    with tempfile.TemporaryDirectory(prefix="tapjury-retest-") as tmp_dir:
        derived_plan_path = Path(tmp_dir) / "plan.json"
        derived.dump(derived_plan_path)
        return _execute_plan_command(
            derived_plan_path,
            runs_dir,
            run_id=args.run_id,
            max_steps=args.max_steps,
            retest_of=retest_of,
            report_kind="retest",
            original_run_dir=original_dir,
            as_json=bool(args.json),
            model_config=run_model_config,
        )


def _cmd_report(args: argparse.Namespace) -> int:
    run_dir = Path(args.run)
    meta, verdicts = _load_run_artifacts(run_dir)
    report, report_error = _invoke_report_builder(
        lambda: _call_build_run_report(run_dir), failure_prefix="报告生成失败"
    )
    if report_error is not None:
        print(_redact_active(report_error), file=sys.stderr)
        return 4
    assert report is not None
    paths = RunPaths(run_dir)
    payload = {
        "run_id": _report_run_id(report, meta, run_dir),
        "run_dir": str(run_dir),
        "report_json": str(paths.report_json),
        "report_md": str(paths.report_md),
        "counts": _summary_counts(report, verdicts, run_dir),
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"report_md: {paths.report_md}")
        print(f"report_json: {paths.report_json}")
    return 0


def _restore_handled(path: Path, previous_bytes: bytes | None) -> None:
    try:
        if previous_bytes is None:
            if path.exists():
                path.unlink()
        else:
            _atomic_write_bytes(path, previous_bytes)
    except OSError:
        pass


def _cmd_handle(args: argparse.Namespace) -> int:
    run_dir = Path(args.run)
    meta, verdicts = _load_run_artifacts(run_dir)
    issue_id = args.issue.strip() if isinstance(args.issue, str) else ""
    if not issue_id:
        raise _CliError("--issue 不能为空")

    paths = RunPaths(run_dir)
    handled_path = paths.handled
    previous_bytes: bytes | None = None
    handled: dict[str, Any] = {}
    if handled_path.exists():
        try:
            previous_bytes = handled_path.read_bytes()
        except OSError as exc:
            raise _CliError(f"无法读取 handled.json：{exc}") from None
        doc = _read_json_file(handled_path, "handled.json")
        if not isinstance(doc, dict):
            raise _CliError("handled.json 格式无效（应为 JSON 对象）")
        handled = dict(doc)

    new_handled = not bool(args.undo)
    handled[issue_id] = {"handled": new_handled, "updated_at": utc_now()}
    _atomic_write_text(
        handled_path, json.dumps(handled, ensure_ascii=False, indent=2) + "\n"
    )

    report, report_error = _invoke_report_builder(
        lambda: _call_build_run_report(run_dir), failure_prefix="报告生成失败"
    )
    if report_error is not None:
        _restore_handled(handled_path, previous_bytes)
        print(_redact_active(report_error), file=sys.stderr)
        return 4
    assert report is not None
    payload = {
        "run_id": _report_run_id(report, meta, run_dir),
        "run_dir": str(run_dir),
        "issue_id": issue_id,
        "handled": new_handled,
        "handled_json": str(handled_path),
        "report_json": str(paths.report_json),
        "report_md": str(paths.report_md),
        "counts": _summary_counts(report, verdicts, run_dir),
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        state = "已处理" if new_handled else "取消已处理"
        print(f"{issue_id}: {state}（{handled_path}）")
        print(f"report_md: {paths.report_md}")
        print(f"report_json: {paths.report_json}")
    return 0


def _cmd_stop(args: argparse.Namespace) -> int:
    run_dir = Path(args.run)
    _ensure_dir(run_dir, "运行目录")

    case_id: str | None = None
    if args.case is not None:
        case_id = str(args.case).strip()
        if not case_id:
            raise _CliError("--case 不能为空")
        action = "stop_case"
    else:
        action = "stop_all"

    meta: dict[str, Any] | None = None
    meta_path = RunPaths(run_dir).run_meta
    if meta_path.exists():
        raw_meta = _read_json_file(meta_path, "run.json")
        if not isinstance(raw_meta, dict):
            raise _CliError("run.json 格式无效（应为 JSON 对象）")
        meta = raw_meta

    finished = False
    if meta is not None:
        finished = bool(meta.get("finished_at")) or meta.get("status") in (
            "completed",
            "stopped",
        )

    paths = RunPaths(run_dir)
    payload_json: dict[str, Any] = {
        "run_dir": str(run_dir),
        "action": action,
        "case_id": case_id if action == "stop_case" else None,
    }
    if finished:
        payload_json.update(
            {
                "written": False,
                "already_finished": True,
                "control_json": None,
            }
        )
        if args.json:
            print(json.dumps(payload_json, ensure_ascii=False, indent=2))
        else:
            print("运行已结束，无需写入停止控制。")
        return 0

    control_payload = {
        "action": action,
        "case_id": case_id if action == "stop_case" else None,
        "requested_at": utc_now(),
        "source": "cli",
    }
    _atomic_write_text(
        paths.control, json.dumps(control_payload, ensure_ascii=False, indent=2) + "\n"
    )
    payload_json.update(
        {
            "written": True,
            "already_finished": False,
            "control_json": str(paths.control),
        }
    )
    if args.json:
        print(json.dumps(payload_json, ensure_ascii=False, indent=2))
    else:
        scope = f"stop_case:{case_id}" if action == "stop_case" else "stop_all"
        print(f"已写入停止控制（{scope}）：{paths.control}")
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    run_dir = Path(args.run)
    _ensure_dir(run_dir, "运行目录")
    meta = _read_run_meta(run_dir)

    paths = RunPaths(run_dir)
    verdicts: list[dict[str, Any]] = []
    if paths.verdicts.exists():
        verdicts_doc = _read_json_file(paths.verdicts, "verdicts.json")
        if not isinstance(verdicts_doc, dict):
            raise _CliError("verdicts.json 格式无效（应为 JSON 对象）")
        raw = verdicts_doc.get("verdicts")
        if not isinstance(raw, list):
            raise _CliError("verdicts.json 格式无效（缺少 verdicts 列表）")
        verdicts = [item for item in raw if isinstance(item, dict)]

    planned_raw = meta.get("cases_planned")
    planned = planned_raw if isinstance(planned_raw, list) else []
    must_total = len(planned) if len(planned) >= len(verdicts) else len(verdicts)
    counts = _counts_from_verdicts(verdicts, must_total=must_total)
    cases = [
        {
            "case_id": item.get("case_id"),
            "result": item.get("result"),
            "reason": item.get("reason", ""),
        }
        for item in verdicts
    ]
    payload = {
        "run_dir": str(run_dir),
        "run_id": meta.get("run_id") if isinstance(meta.get("run_id"), str) else run_dir.name,
        "status": meta.get("status"),
        "stop_reason": meta.get("stop_reason"),
        "retest_of": meta.get("retest_of"),
        "started_at": meta.get("started_at"),
        "finished_at": meta.get("finished_at"),
        "cases_planned": planned,
        "cases_run": meta.get("cases_run") if isinstance(meta.get("cases_run"), list) else [],
        "counts": counts,
        "cases": cases,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print(f"run_id: {payload['run_id']}")
    print(f"run_dir: {payload['run_dir']}")
    print(f"status: {payload['status']}")
    print(f"stop_reason: {payload['stop_reason']}")
    print("counts: " + " ".join(f"{key}={counts[key]}" for key in COUNT_KEYS))
    for item in cases:
        print(f"{item['case_id']}  {item['result']}  {item['reason']}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    replay = args.replay_dir
    replay_arg = None if replay in (None, "") else replay
    return _call_run_server(
        host=args.host,
        port=args.port,
        runs_dir=args.runs_dir,
        allow_remote=bool(args.allow_remote),
        replay_dir=replay_arg,
        public_mode=bool(args.public),
    )


def _cmd_models_test(args: argparse.Namespace) -> int:
    kind = str(args.kind).strip().lower()
    if kind not in MODEL_PROVIDERS:
        raise _CliError("--kind 必须是 deepseek 或 jev")
    raw, source = _load_raw_model_config_source(
        args.model_config_file, allow_stdin=True, label="模型配置文件"
    )
    literals: list[str] = []
    _collect_secret_literals(raw, literals)
    _register_secret_literals(literals)
    if source == "none" or not raw:
        config: dict[str, Any] = {}
    else:
        config = _extract_models_test_config(kind, raw)
    _collect_secret_literals(config, literals)
    _register_secret_literals(literals)
    try:
        from tapjury.core.models import test_connection

        result = test_connection(kind, config)
    except Exception as exc:
        raise _CliError(
            f"无法执行连接测试：{type(exc).__name__}"
        ) from None
    if not isinstance(result, dict):
        result = {}
    status = str(result.get("status") or "error")
    output = {
        "kind": kind,
        "ok": bool(result.get("ok", status == "connected")),
        "status": status,
        "message": _redact_secret_text(result.get("message", ""), literals),
        "http_status": result.get("http_status"),
        "latency_ms": int(result.get("latency_ms") or 0),
    }
    if args.json:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(f"kind: {output['kind']}")
        print(f"status: {output['status']}")
        print(f"ok: {'true' if output['ok'] else 'false'}")
        print(f"message: {output['message']}")
        print(f"http_status: {output['http_status']}")
        print(f"latency_ms: {output['latency_ms']}")
    if status == "connected":
        return MODELS_TEST_EXIT_CONNECTED
    if status == "missing_config":
        return MODELS_TEST_EXIT_MISSING
    return MODELS_TEST_EXIT_ERROR


def _cmd_models(args: argparse.Namespace) -> int:
    sub = getattr(args, "models_command", None)
    if sub == "test":
        return _cmd_models_test(args)
    raise _CliError("缺少 models 子命令（可用：test）")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

_HANDLERS: dict[str, Callable[[argparse.Namespace], int]] = {
    "run": _cmd_run,
    "retest": _cmd_retest,
    "models": _cmd_models,
    "report": _cmd_report,
    "handle": _cmd_handle,
    "stop": _cmd_stop,
    "status": _cmd_status,
    "serve": _cmd_serve,
}


def main(argv: list[str] | None = None) -> int:
    global _ACTIVE_SECRET_LITERALS
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = _build_parser()
    cleanup_path: Path | None = None
    try:
        try:
            args = parser.parse_args(argv)
        except _CliError as exc:
            cleanup_path = _ephemeral_model_config_path_from_argv(argv)
            print(f"tapjury: {exc}", file=sys.stderr)
            return 3
        except SystemExit as exc:
            code = exc.code
            if code is None or code == 0:
                return 0
            cleanup_path = _ephemeral_model_config_path_from_argv(argv)
            return 3

        command = getattr(args, "command", None)
        if not command:
            parser.print_help(sys.stderr)
            return 3
        if command in ("run", "retest") or (
            command == "models" and getattr(args, "models_command", None) == "test"
        ):
            cleanup_path = _ephemeral_model_config_path(args)

        previous_secrets = _ACTIVE_SECRET_LITERALS
        _ACTIVE_SECRET_LITERALS = ()
        try:
            return _HANDLERS[command](args)
        except _CliError as exc:
            print(f"tapjury: {_redact_active(exc)}", file=sys.stderr)
            return 3
        except PlanError as exc:
            print(f"tapjury: {_redact_active(exc)}", file=sys.stderr)
            return 3
        except KeyboardInterrupt:
            print("tapjury: 已中断", file=sys.stderr)
            return 4
        except Exception as exc:  # noqa: BLE001 - unexpected errors map to exit code 4
            print(
                f"tapjury: 未预期错误：{type(exc).__name__}: {_redact_active(exc)}",
                file=sys.stderr,
            )
            return 4
        finally:
            _ACTIVE_SECRET_LITERALS = previous_secrets
    finally:
        _remove_ephemeral_model_config_file(cleanup_path)
