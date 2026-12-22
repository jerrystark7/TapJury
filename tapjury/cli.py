"""TapJury unified CLI (T-007).

Implements docs/contracts.md sections 9-12:

- ``run``, ``retest``, ``report``, ``handle``, ``stop``, ``status``,
  ``--version`` and ``--help``;
- default ``--runs-dir .tapjury/runs``;
- exit codes 0 / 1 / 2 / 3 / 4 for ``run`` and ``retest`` (0 for successful
  other subcommands, 3 for usage/target errors);
- SIGINT is equivalent to ``stop_all`` and still produces a report;
- ``tapjury.report.build`` and ``tapjury.web`` are imported lazily so that the
  CLI, its unit tests and the rest of the package work while those modules are
  absent (or replaced by test doubles).
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import signal
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable

from tapjury import __version__
from tapjury.shared.models import Plan, PlanError, Scope
from tapjury.shared.paths import RunPaths, utc_now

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
        metavar="{run,retest,report,handle,stop,status}",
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
        help=f"每个 case 的最大步数（默认 {DEFAULT_MAX_STEPS}）",
    )
    run_p.add_argument("--json", action="store_true", help="输出机器可读 JSON 摘要")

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
        help=f"每个 case 的最大步数（默认 {DEFAULT_MAX_STEPS}）",
    )
    retest_p.add_argument("--json", action="store_true", help="输出机器可读 JSON 摘要")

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
) -> int:
    stop_event = threading.Event()
    restore = _install_sigint_handler(stop_event)
    try:
        try:
            outcome = _call_run_plan(
                plan_path,
                runs_dir,
                run_id=run_id,
                max_steps=max_steps,
                retest_of=retest_of,
                stop_event=stop_event,
            )
        except PlanError:
            raise
        except KeyboardInterrupt:
            stop_event.set()
            print("tapjury: 运行被中断，未能生成报告", file=sys.stderr)
            return 4
        except Exception as exc:
            print(f"tapjury: 运行失败：{type(exc).__name__}: {exc}", file=sys.stderr)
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
            print(report_error, file=sys.stderr)
        exit_code = _resolve_exit_code(outcome, report_failed=report_error is not None)
        summary = _build_summary(outcome, run_dir, report)
        summary["exit_code"] = exit_code
        _emit_summary(summary, as_json)
        return exit_code
    finally:
        restore()


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------

def _cmd_run(args: argparse.Namespace) -> int:
    if args.max_steps < 1:
        raise _CliError("--max-steps 必须为正整数")
    return _execute_plan_command(
        Path(args.plan),
        Path(args.runs_dir),
        run_id=args.run_id,
        max_steps=args.max_steps,
        retest_of=None,
        report_kind="run",
        original_run_dir=None,
        as_json=bool(args.json),
    )


def _cmd_retest(args: argparse.Namespace) -> int:
    if args.max_steps < 1:
        raise _CliError("--max-steps 必须为正整数")

    original_dir = Path(args.run)
    _ensure_dir(original_dir, "原运行目录")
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

    with tempfile.TemporaryDirectory(prefix="tapjury-retest-") as tmp_dir:
        derived_plan_path = Path(tmp_dir) / "plan.json"
        derived.dump(derived_plan_path)
        return _execute_plan_command(
            derived_plan_path,
            Path(args.runs_dir),
            run_id=args.run_id,
            max_steps=args.max_steps,
            retest_of=retest_of,
            report_kind="retest",
            original_run_dir=original_dir,
            as_json=bool(args.json),
        )


def _cmd_report(args: argparse.Namespace) -> int:
    run_dir = Path(args.run)
    meta, verdicts = _load_run_artifacts(run_dir)
    report, report_error = _invoke_report_builder(
        lambda: _call_build_run_report(run_dir), failure_prefix="报告生成失败"
    )
    if report_error is not None:
        print(report_error, file=sys.stderr)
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
        print(report_error, file=sys.stderr)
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


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

_HANDLERS: dict[str, Callable[[argparse.Namespace], int]] = {
    "run": _cmd_run,
    "retest": _cmd_retest,
    "report": _cmd_report,
    "handle": _cmd_handle,
    "stop": _cmd_stop,
    "status": _cmd_status,
}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except _CliError as exc:
        print(f"tapjury: {exc}", file=sys.stderr)
        return 3
    except SystemExit as exc:
        code = exc.code
        if code is None or code == 0:
            return 0
        return 3

    command = getattr(args, "command", None)
    if not command:
        parser.print_help(sys.stderr)
        return 3

    try:
        return _HANDLERS[command](args)
    except _CliError as exc:
        print(f"tapjury: {exc}", file=sys.stderr)
        return 3
    except PlanError as exc:
        print(f"tapjury: {exc}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print("tapjury: 已中断", file=sys.stderr)
        return 4
    except Exception as exc:  # noqa: BLE001 - unexpected errors map to exit code 4
        print(f"tapjury: 未预期错误：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 4
