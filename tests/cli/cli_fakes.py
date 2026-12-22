"""Test doubles for TapJury CLI UNIT tests only.

非实机证据 / NOT real-device evidence: everything in this module is an
in-memory fake or a minimal fake report writer. No Chrome is launched, no real
product is touched and no real model endpoint is called. Nothing here may be
cited as real UI, real model or real report evidence.
"""
from __future__ import annotations

import copy
import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

from tapjury.shared.executor import ActionResult, Action, Element, Observation
from tapjury.shared.paths import RunPaths, utc_now


# ---------------------------------------------------------------------------
# Plan fixtures
# ---------------------------------------------------------------------------

DEFAULT_USERS: list[dict[str, Any]] = [
    {
        "user_id": "U1",
        "name": "新手",
        "persona": "谨慎，先读提示",
        "seed": {"notes": []},
    },
    {
        "user_id": "U2",
        "name": "高频用户",
        "persona": "熟练、节奏快",
        "seed": {
            "notes": [
                {"title": "行程", "body": "周五去西湖"},
                {"title": "采购", "body": "茶叶"},
            ]
        },
    },
    {
        "user_id": "U3",
        "name": "回访者",
        "persona": "信任保存反馈，办完事就离开",
        "seed": {"notes": [{"title": "读书会", "body": "周六在东门集合"}]},
    },
    {
        "user_id": "U4",
        "name": "谨慎的回访者",
        "persona": "谨慎，先查找再逐条核对",
        "seed": {"notes": [{"title": "雨天备忘", "body": "蓝伞放在玄关鞋柜上层"}]},
    },
]

DEFAULT_TARGET: dict[str, Any] = {
    "name": "本地笔记",
    "entry": "http://127.0.0.1:8765/",
    "version": "B",
    "platform": "web",
    "environment": "local",
    "seed_scheme": "url-query-b64json",
    "notes": "",
}

DEFAULT_SAFETY: dict[str, Any] = {
    "environment": "local",
    "allow_irreversible": False,
    "allow_remote": False,
    "redact": [],
}


def case_dict(
    case_id: str,
    *,
    user_id: str = "U1",
    scope: str = "must",
    priority: str = "P1",
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "title": f"任务 {case_id}",
        "feature": f"功能 {case_id}",
        "priority": priority,
        "scope": scope,
        "user_id": user_id,
        "goal": f"完成目标 {case_id}",
        "preconditions": f"前置条件 {case_id}",
        "acceptance": {
            "pass_when": f"看到 {case_id} 完成画面",
            "fail_when": f"看到 {case_id} 失败画面",
            "blocked_when": f"缺少 {case_id} 画面",
        },
        "evidence_required": [
            {"id": f"cp_{case_id}", "when": f"检查点 {case_id} 的可见画面"}
        ],
    }


def notes_plan_dict(
    case_ids: list[str] | None = None,
    *,
    explore_ids: list[str] | None = None,
    plan_id: str = "notes-cli-demo",
    version: str = "B",
) -> dict[str, Any]:
    """A small but fully valid web/local plan for CLI unit tests."""
    if case_ids is None:
        case_ids = ["N-01", "N-02", "N-03"]
    user_cycle = ["U1", "U2", "U3"]
    cases = [
        case_dict(
            case_id,
            user_id=user_cycle[index % len(user_cycle)],
            priority="P0" if index == 2 else "P1",
        )
        for index, case_id in enumerate(case_ids)
    ]
    for index, case_id in enumerate(explore_ids or []):
        cases.append(
            case_dict(case_id, user_id="U4", scope="explore", priority="P2")
        )
    return {
        "schema_version": 1,
        "plan_id": plan_id,
        "target": copy.deepcopy(DEFAULT_TARGET) | {"version": version},
        "users": copy.deepcopy(DEFAULT_USERS),
        "cases": cases,
        "safety": copy.deepcopy(DEFAULT_SAFETY),
    }


def write_plan(tmp_path: Path, data: dict[str, Any], name: str = "plan.json") -> Path:
    path = tmp_path / name
    path.write_text(
        json.dumps(copy.deepcopy(data), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Fake executor / session
# ---------------------------------------------------------------------------

class FakeSession:
    """In-memory fake session; never touches a browser or real product."""

    def __init__(self, executor: "FakeExecutor", case: Any, user: Any) -> None:
        self.executor = executor
        self.case = case
        self.case_id = case.case_id
        self.user = user
        self.closed = False
        self.stop_called = False
        self.actions_seen: list[dict[str, Any]] = []
        self.state: dict[str, Any] = {
            "open": True,
            "value": "",
            "text": f"初始界面 case={case.case_id} user={user.name}",
        }

    def _observe(self, step: int) -> Observation:
        if not self.state["open"]:
            return Observation(
                step=step,
                url="",
                title="",
                app_state="closed",
                text="",
                elements=[],
                screenshot=None,
                ts=utc_now(),
            )
        return Observation(
            step=step,
            url=self.executor.entry,
            title=f"笔记 {self.case_id}",
            app_state="open",
            text=str(self.state["text"]),
            elements=[
                Element(id="e1", role="textbox", name="笔记正文", value=str(self.state["value"])),
                Element(id="e2", role="button", name="保存"),
                Element(id="e3", role="button", name="重新打开"),
            ],
            screenshot=f"evidence/{self.case_id}/step-{step:04d}.png",
            ts=utc_now(),
        )

    def observe(self, step: int) -> Observation:
        if self.executor.work_delay:
            time.sleep(self.executor.work_delay)
        return self._observe(step)

    def act(self, action: Action, step: int) -> ActionResult:
        if self.executor.work_delay:
            time.sleep(self.executor.work_delay)
        self.actions_seen.append({"step": step, "action": action.to_dict()})
        with self.executor.lock:
            self.executor.action_log.append(
                {"case_id": self.case_id, "step": step, "action": action.to_dict()}
            )
        if action.type == "fill":
            self.state["value"] = action.text or ""
            self.state["text"] = f"case={self.case_id} value={self.state['value']}"
        elif action.type == "click":
            self.state["text"] = f"case={self.case_id} clicked {action.target}"
        elif action.type == "close_app":
            self.state["open"] = False
        elif action.type == "open_app":
            self.state["open"] = True
            self.state["text"] = f"case={self.case_id} reopened value={self.state['value']}"
        return ActionResult(ok=True, observation=self._observe(step))

    def stop(self) -> None:
        self.stop_called = True

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        with self.executor.lock:
            self.executor.active_sessions -= 1
            self.executor.closed.append(self.case_id)


class FakeExecutor:
    """Thread-safe fake executor recording sessions. 非实机证据."""

    def __init__(
        self,
        *,
        entry: str = "http://127.0.0.1:8765/",
        start_hook: Callable[[Any, Any], None] | None = None,
        work_delay: float = 0.0,
    ) -> None:
        self.entry = entry
        self.start_hook = start_hook
        self.work_delay = work_delay
        self.lock = threading.Lock()
        self.started: list[str] = []
        self.closed: list[str] = []
        self.sessions: list[FakeSession] = []
        self.action_log: list[dict[str, Any]] = []
        self.active_sessions = 0

    def start_session(self, case: Any, user: Any) -> FakeSession:
        if self.start_hook is not None:
            self.start_hook(case, user)
        with self.lock:
            self.active_sessions += 1
            self.started.append(case.case_id)
        session = FakeSession(self, case, user)
        with self.lock:
            self.sessions.append(session)
        return session


# ---------------------------------------------------------------------------
# Fake model client
# ---------------------------------------------------------------------------

class CallInfo:
    def __init__(
        self,
        kind: str,
        index: int,
        system: str,
        messages: list[dict[str, Any]],
        max_tokens: int,
    ) -> None:
        self.kind = kind
        self.index = index
        self.system = system
        self.messages = messages
        self.max_tokens = max_tokens
        self.content = messages[0]["content"] if messages else ""
        self.full_text = system + "\n" + self.content


class ScriptedLLM:
    """Fake LLM client dispatching operator/judge calls. 非实机证据."""

    def __init__(
        self,
        operator: Callable[[CallInfo], str] | None = None,
        judge: Callable[[CallInfo], str] | None = None,
        *,
        available: bool = True,
        missing: list[str] | None = None,
    ) -> None:
        self.operator_handler = operator
        self.judge_handler = judge
        self.available = available
        self._missing = missing
        self.calls: list[CallInfo] = []
        self.lock = threading.Lock()
        self._operator_count = 0
        self._judge_count = 0

    def missing_config(self) -> list[str]:
        if self._missing is not None:
            return list(self._missing)
        return [] if self.available else ["TAPJURY_LLM_BASE_URL/ANTHROPIC_BASE_URL"]

    def unavailable_reason(self) -> str:
        missing = self.missing_config()
        return "模型不可用：未配置 " + "、".join(missing) if missing else ""

    def complete(
        self,
        system: str,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 1024,
    ) -> str:
        kind = "judge" if "判定器" in system else "operator"
        with self.lock:
            if kind == "judge":
                self._judge_count += 1
                index = self._judge_count
            else:
                self._operator_count += 1
                index = self._operator_count
            info = CallInfo(kind, index, system, messages, max_tokens)
            self.calls.append(info)
        handler = self.judge_handler if kind == "judge" else self.operator_handler
        if handler is None:
            raise AssertionError(f"no fake handler for {kind} call")
        return handler(info)

    def operator_calls(self) -> list[CallInfo]:
        with self.lock:
            return [call for call in self.calls if call.kind == "operator"]

    def judge_calls(self) -> list[CallInfo]:
        with self.lock:
            return [call for call in self.calls if call.kind == "judge"]


def operator_reply(thought: str, action: dict[str, Any]) -> str:
    return json.dumps({"thought": thought, "action": action}, ensure_ascii=False)


def judge_reply(
    verdict: str,
    reason: str = "依据轨迹",
    *,
    evidence: Any = None,
    missing: Any = None,
    issue: Any = None,
    ux_findings: Any = None,
) -> str:
    return json.dumps(
        {
            "verdict": verdict,
            "reason": reason,
            "evidence": evidence if evidence is not None else [],
            "missing": missing if missing is not None else [],
            "issue": issue,
            "ux_findings": ux_findings if ux_findings is not None else [],
        },
        ensure_ascii=False,
    )


def checkpoints_from_judge_content(content: str) -> list[str]:
    section = content.split("【必须引用的证据检查点】", 1)[-1]
    section = section.split("【", 1)[0]
    return re.findall(r"^- ([^:\s]+):", section, flags=re.MULTILINE)


def done_operator(info: CallInfo) -> str:
    return operator_reply("看起来完成了", {"type": "done", "summary": "完成"})


def wait_operator(info: CallInfo) -> str:
    return operator_reply("再等等", {"type": "wait"})


def pass_judge(info: CallInfo) -> str:
    checkpoints = checkpoints_from_judge_content(info.content)
    return judge_reply(
        "PASS",
        "所有检查点在轨迹中可见",
        evidence=[
            {"checkpoint": cp, "step": 0, "summary": f"初始界面显示 “初始界面”，满足 {cp}"}
            for cp in checkpoints
        ],
    )


def fail_judge(
    info: CallInfo,
    *,
    signature: str = "saved-feedback-but-reopen-shows-previous-content",
) -> str:
    checkpoints = checkpoints_from_judge_content(info.content)
    return judge_reply(
        "FAIL",
        "已提示保存，重开后仍显示旧内容",
        evidence=[
            {"checkpoint": cp, "step": 0, "summary": f"初始界面显示 “初始界面”，看到 {cp} 的失败证据"}
            for cp in checkpoints
        ],
        issue={
            "category": "data_loss",
            "title": "保存后重开丢失最新内容",
            "signature": signature,
            "impact": "用户按旧内容行动",
            "expected": "重开读到最新内容",
            "actual": "重开读到旧内容",
            "fix_goal": "让重开内容与最后一次保存一致",
        },
    )


def blocked_judge(info: CallInfo) -> str:
    return judge_reply("BLOCKED", "轨迹证据不足", missing=["缺少关键观察画面"])


def failing_judge(info: CallInfo) -> str:
    return fail_judge(info)


def scripted_llm(operator: Callable[[CallInfo], str] | None = None, judge: Callable[[CallInfo], str] | None = None) -> ScriptedLLM:
    return ScriptedLLM(operator=operator or done_operator, judge=judge or pass_judge)


# ---------------------------------------------------------------------------
# Fake report builders (stand-ins for the not-yet-merged tapjury.report.build)
# ---------------------------------------------------------------------------

def counts_from_verdicts(verdicts: list[dict[str, Any]]) -> dict[str, int]:
    results = [str(item.get("result", "")) for item in verdicts]
    return {
        "must_total": len(results),
        "attempted": results.count("PASS") + results.count("FAIL") + results.count("BLOCKED"),
        "conclusive": results.count("PASS") + results.count("FAIL"),
        "pass": results.count("PASS"),
        "fail": results.count("FAIL"),
        "blocked": results.count("BLOCKED"),
        "not_run": results.count("NOT_RUN"),
    }


def _fake_report_payload(run_dir: Path) -> dict[str, Any]:
    meta = read_json(run_dir / "run.json")
    verdicts = read_json(run_dir / "verdicts.json").get("verdicts", [])
    counts = counts_from_verdicts(verdicts)
    issues: list[dict[str, Any]] = []
    case_entries: list[dict[str, Any]] = []
    for verdict in verdicts:
        case_id = verdict.get("case_id")
        issue_ids: list[str] = []
        if verdict.get("result") == "FAIL" and isinstance(verdict.get("issue"), dict):
            issue_id = f"I-{len(issues) + 1:02d}"
            issues.append(
                {
                    "id": issue_id,
                    "category": verdict["issue"].get("category"),
                    "priority": verdict["issue"].get("priority"),
                    "title": verdict["issue"].get("title", ""),
                    "signature": verdict["issue"].get("signature"),
                    "affected_cases": [case_id],
                    "evidence": [],
                    "handled": False,
                    "status": "open",
                    "retest": None,
                }
            )
            issue_ids.append(issue_id)
        case_entries.append(
            {
                "case_id": case_id,
                "title": case_id,
                "scope": "must",
                "result": verdict.get("result"),
                "reason": verdict.get("reason", ""),
                "evidence": [],
                "issue_ids": issue_ids,
            }
        )
    return {
        "schema_version": 1,
        "report_id": f"rep-{meta.get('run_id', run_dir.name)}",
        "run_id": meta.get("run_id", run_dir.name),
        "generated_at": utc_now(),
        "retest_of": meta.get("retest_of"),
        "product": meta.get("product", {}),
        "counts": counts,
        "cases": case_entries,
        "issues": issues,
        "ux_findings": [],
        "comparison": None,
    }


def _write_fake_report_files(run_dir: Path, report: dict[str, Any]) -> dict[str, Any]:
    paths = RunPaths(run_dir)
    paths.report_json.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    paths.report_md.write_text(
        "# TapJury 报告（单元测试假构建器，非真实报告）\n", encoding="utf-8"
    )
    return report


def fake_build_run_report(run_dir: Path) -> dict[str, Any]:
    """Minimal stand-in for tapjury.report.build.build_run_report (unit tests only)."""
    return _write_fake_report_files(run_dir, _fake_report_payload(run_dir))


def fake_build_retest_report(
    new_run_dir: Path, original_run_dir: Path
) -> dict[str, Any]:
    """Minimal stand-in for tapjury.report.build.build_retest_report (unit tests only)."""
    report = _fake_report_payload(new_run_dir)
    original = read_json(original_run_dir / "report.json")
    original_cases = {
        item.get("case_id"): item
        for item in original.get("cases", [])
        if isinstance(item, dict)
    }
    comparison: list[dict[str, Any]] = []
    for case_entry in report["cases"]:
        case_id = case_entry["case_id"]
        original_case = original_cases.get(case_id, {})
        current_result = case_entry.get("result")
        if current_result == "PASS":
            status = "verified_resolved"
        elif current_result == "FAIL":
            status = "still_failing"
        else:
            status = "unverified"
        comparison.append(
            {
                "case_id": case_id,
                "original_run_id": original.get("run_id"),
                "original_result": original_case.get("result"),
                "original_issue_ids": original_case.get("issue_ids", []),
                "current_result": current_result,
                "status": status,
                "evidence_before": original_case.get("evidence", []),
                "evidence_after": [],
                "note": "单元测试假报告构建器生成，非 T-006 真实实现",
            }
        )
    report["comparison"] = comparison
    return _write_fake_report_files(new_run_dir, report)


class FakeReportRecorder:
    """Records fake report builder calls for CLI assertions (unit tests only)."""

    def __init__(self) -> None:
        self.run_calls: list[Path] = []
        self.retest_calls: list[tuple[Path, Path]] = []
        self.run_error: BaseException | None = None
        self.retest_error: BaseException | None = None

    def build_run_report(self, run_dir: Path) -> dict[str, Any]:
        self.run_calls.append(Path(run_dir))
        if self.run_error is not None:
            raise self.run_error
        return fake_build_run_report(Path(run_dir))

    def build_retest_report(
        self, new_run_dir: Path, original_run_dir: Path
    ) -> dict[str, Any]:
        self.retest_calls.append((Path(new_run_dir), Path(original_run_dir)))
        if self.retest_error is not None:
            raise self.retest_error
        return fake_build_retest_report(Path(new_run_dir), Path(original_run_dir))


# ---------------------------------------------------------------------------
# Runner harness: inject fake executor/LLM into the real run_plan
# ---------------------------------------------------------------------------

class RunnerHarness:
    """Patch tapjury.core.runner.run_plan to inject fakes while keeping the
    real runner logic (unit tests only; 非实机证据)."""

    def __init__(self, monkeypatch: Any) -> None:
        self.monkeypatch = monkeypatch
        self.executor: Any = FakeExecutor()
        self.llm: Any = scripted_llm()
        self.calls: list[dict[str, Any]] = []
        self._install()

    def _install(self) -> None:
        import tapjury.core.runner as runner_module

        real_run_plan = runner_module.run_plan
        harness = self

        def wrapper(plan_path: Any, runs_dir: Any, **kwargs: Any) -> Any:
            record = {
                "plan_path": Path(plan_path),
                "runs_dir": Path(runs_dir),
                "kwargs": dict(kwargs),
            }
            try:
                record["plan_text"] = Path(plan_path).read_text(encoding="utf-8")
            except OSError:
                record["plan_text"] = None
            harness.calls.append(record)
            call_kwargs = dict(kwargs)
            call_kwargs.setdefault("executor", harness.executor)
            call_kwargs.setdefault("llm", harness.llm)
            return real_run_plan(plan_path, runs_dir, **call_kwargs)

        self.monkeypatch.setattr(runner_module, "run_plan", wrapper)

    def use(self, *, executor: Any = None, llm: Any = None) -> None:
        if executor is not None:
            self.executor = executor
        if llm is not None:
            self.llm = llm


def file_manifest(root: Path) -> dict[str, bytes]:
    """Map relative file path -> raw bytes for byte-level immutability checks."""
    manifest: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            manifest[str(path.relative_to(root))] = path.read_bytes()
    return manifest
