"""Fake executor/LLM helpers for TapJury core UNIT tests.

IMPORTANT: 非实机证据 / NOT real-device evidence.

These fakes drive ``tapjury.core.runner.run_plan`` in unit tests only. They do
not launch Chrome, do not touch a real product and do not call a real model.
They must never be reported as real UI or real model evidence.
"""
from __future__ import annotations

import copy
import json
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from tapjury.shared.executor import ActionResult, Action, Element, Observation
from tapjury.shared.paths import utc_now

SECRET_ACCEPTANCE_PASS = "SECRET_ACCEPTANCE_PASS 再次进入同一条笔记标题与正文可读"
SECRET_ACCEPTANCE_FAIL = "SECRET_ACCEPTANCE_FAIL 正文被截断乱码或为空"
SECRET_ACCEPTANCE_BLOCKED = "SECRET_ACCEPTANCE_BLOCKED 没有再次阅读的画面"
SECRET_CHECKPOINT_WHEN = "SECRET_CHECKPOINT_WHEN 再次进入同一条笔记的正文画面"
SECRET_PRODUCT_NAME = "SECRET_PRODUCT_NAME 本地笔记"
SECRET_VERSION = "SECRET_VERSION_MARKER_B"
SECRET_TARGET_NOTES = "SECRET_TARGET_NOTES 缺陷版 保存后丢失"
SECRET_USER_NAME = "SECRET_USER_NAME 新手"
SECRET_PERSONA = "SECRET_PERSONA 谨慎先读提示"
SECRET_GOAL = "SECRET_GOAL 留一条中文笔记再回来读"
SECRET_PRECONDITIONS = "SECRET_PRECONDITIONS 个人测试空间可写"
SECRET_CASE_TITLE = "SECRET_CASE_TITLE 创建中文笔记"
SECRET_FEATURE = "SECRET_FEATURE 保存与再次阅读"


def case_dict(
    case_id: str = "N-01",
    *,
    user_id: str = "U1",
    scope: str = "must",
    priority: str = "P1",
    title: str = SECRET_CASE_TITLE,
    feature: str = SECRET_FEATURE,
    goal: str = SECRET_GOAL,
    preconditions: str = SECRET_PRECONDITIONS,
    checkpoints: list[dict[str, str]] | None = None,
    markers: bool = True,
) -> dict[str, Any]:
    if checkpoints is None:
        checkpoints = [
            {
                "id": "reread_view",
                "when": SECRET_CHECKPOINT_WHEN
                if markers
                else "再次进入同一条笔记的正文画面",
            }
        ]
    if markers:
        acceptance = {
            "pass_when": SECRET_ACCEPTANCE_PASS,
            "fail_when": SECRET_ACCEPTANCE_FAIL,
            "blocked_when": SECRET_ACCEPTANCE_BLOCKED,
        }
    else:
        if title == SECRET_CASE_TITLE:
            title = "创建中文笔记"
        if feature == SECRET_FEATURE:
            feature = "保存与再次阅读"
        if goal == SECRET_GOAL:
            goal = "留一条中文笔记，再回来读读你写的清单。"
        if preconditions == SECRET_PRECONDITIONS:
            preconditions = "个人测试空间可写"
        acceptance = {
            "pass_when": "再次进入同一条笔记，标题与正文可读",
            "fail_when": "正文被截断、乱码或为空",
            "blocked_when": "没有再次阅读的画面",
        }
    return {
        "case_id": case_id,
        "title": title,
        "feature": feature,
        "priority": priority,
        "scope": scope,
        "user_id": user_id,
        "goal": goal,
        "preconditions": preconditions,
        "acceptance": acceptance,
        "evidence_required": checkpoints,
    }


def plan_dict(
    cases: list[dict[str, Any]] | None = None,
    *,
    users: list[dict[str, Any]] | None = None,
    target: dict[str, Any] | None = None,
    safety: dict[str, Any] | None = None,
    markers: bool = True,
) -> dict[str, Any]:
    if users is None:
        users = [
            {
                "user_id": "U1",
                "name": SECRET_USER_NAME if markers else "新手",
                "persona": SECRET_PERSONA if markers else "谨慎，先读提示",
                "seed": {"notes": []},
            },
            {
                "user_id": "U2",
                "name": "高频用户",
                "persona": "熟练、节奏快",
            },
        ]
    if cases is None:
        cases = [case_dict(markers=markers)]
    if target is None:
        target = {
            "name": SECRET_PRODUCT_NAME if markers else "本地笔记",
            "entry": "http://127.0.0.1:8765/",
            "version": SECRET_VERSION if markers else "B",
            "platform": "web",
            "environment": "local",
            "seed_scheme": "url-query-b64json",
            "notes": SECRET_TARGET_NOTES if markers else "",
        }
    if safety is None:
        safety = {
            "environment": "local",
            "allow_irreversible": False,
            "allow_remote": False,
            "redact": [],
        }
    return {
        "schema_version": 1,
        "plan_id": "notes-demo",
        "target": target,
        "users": users,
        "cases": cases,
        "safety": safety,
    }


def write_plan(tmp_path: Path, data: dict[str, Any] | None = None, name: str = "plan.json") -> Path:
    path = tmp_path / name
    path.write_text(
        json.dumps(copy.deepcopy(data if data is not None else plan_dict()), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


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


class FakeSession:
    """One isolated fake session. State is per-instance (never shared)."""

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
            "revision": 0,
        }
        self.thread_name = threading.current_thread().name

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
                Element(
                    id="e1",
                    role="textbox",
                    name="笔记正文",
                    value=str(self.state["value"]),
                ),
                Element(id="e2", role="button", name="保存"),
                Element(id="e3", role="button", name="重新打开"),
            ],
            screenshot=f"evidence/{self.case_id}/step-{step:04d}.png",
            ts=utc_now(),
            viewport=dict(self.executor.viewport)
            if isinstance(self.executor.viewport, dict)
            else None,
        )

    def observe(self, step: int) -> Observation:
        if self.case_id in self.executor.fail_observe_cases:
            raise RuntimeError(f"cannot observe {self.case_id}")
        if self.executor.work_delay:
            time.sleep(self.executor.work_delay)
        hook = self.executor.observe_hook
        if hook is not None:
            hook(self, step)
        return self._observe(step)

    def act(self, action: Action, step: int) -> ActionResult:
        if self.case_id in self.executor.fail_act_cases:
            raise RuntimeError(f"cannot act on {self.case_id}")
        if self.executor.work_delay:
            time.sleep(self.executor.work_delay)
        record = {
            "case_id": self.case_id,
            "step": step,
            "action": action.to_dict(),
            "thread": threading.current_thread().name,
        }
        self.actions_seen.append(record)
        with self.executor.lock:
            self.executor.action_log.append(record)
        hook = self.executor.act_hook
        if hook is not None:
            outcome = hook(self, action, step)
            if outcome is not None:
                return outcome
        if action.type == "close_app":
            self.state["open"] = False
        elif action.type == "open_app":
            self.state["open"] = True
            self.state["text"] = (
                f"重新打开的界面 case={self.case_id} value={self.state['value']}"
            )
        elif action.type == "fill":
            self.state["value"] = action.text or ""
            self.state["revision"] += 1
            self.state["text"] = (
                f"case={self.case_id} value={self.state['value']} 已保存"
                if self.executor.save_feedback
                else f"case={self.case_id} value={self.state['value']}"
            )
        elif action.type == "click":
            self.state["revision"] += 1
            self.state["text"] = (
                f"case={self.case_id} clicked {action.target} value={self.state['value']}"
            )
        elif action.type == "wait":
            self.state["revision"] += 1
        meta = None
        if self.executor.meta_hook is not None:
            meta = self.executor.meta_hook(self, action, step)
        return ActionResult(ok=True, observation=self._observe(step), meta=meta)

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
    """Thread-safe fake executor recording concurrency and actions.

    非实机证据: never opens a browser and never touches a real product.
    """

    def __init__(
        self,
        *,
        entry: str = "http://127.0.0.1:8765/",
        start_hook: Callable[[Any, Any], None] | None = None,
        observe_hook: Callable[[FakeSession, int], None] | None = None,
        act_hook: Callable[[FakeSession, Action, int], ActionResult | None] | None = None,
        fail_start_cases: set[str] | None = None,
        fail_observe_cases: set[str] | None = None,
        fail_act_cases: set[str] | None = None,
        start_delay: float = 0.0,
        work_delay: float = 0.0,
        save_feedback: bool = True,
        viewport: dict[str, int] | None = None,
        meta_hook: Callable[[FakeSession, Action, int], dict[str, Any] | None] | None = None,
    ) -> None:
        self.entry = entry
        self.start_hook = start_hook
        self.observe_hook = observe_hook
        self.act_hook = act_hook
        self.fail_start_cases = fail_start_cases or set()
        self.fail_observe_cases = fail_observe_cases or set()
        self.fail_act_cases = fail_act_cases or set()
        self.start_delay = start_delay
        self.work_delay = work_delay
        self.save_feedback = save_feedback
        self.viewport = dict(viewport) if isinstance(viewport, dict) else None
        self.meta_hook = meta_hook
        self.lock = threading.Lock()
        self.started: list[str] = []
        self.closed: list[str] = []
        self.sessions: list[FakeSession] = []
        self.action_log: list[dict[str, Any]] = []
        self.active_sessions = 0
        self.max_active_sessions = 0
        self.thread_ids: set[int] = set()

    def start_session(self, case: Any, user: Any) -> FakeSession:
        with self.lock:
            self.thread_ids.add(threading.get_ident())
        if self.start_hook is not None:
            self.start_hook(case, user)
        if case.case_id in self.fail_start_cases:
            raise RuntimeError(f"cannot start session for {case.case_id}")
        with self.lock:
            self.active_sessions += 1
            self.max_active_sessions = max(self.max_active_sessions, self.active_sessions)
            self.started.append(case.case_id)
        if self.start_delay:
            time.sleep(self.start_delay)
        session = FakeSession(self, case, user)
        with self.lock:
            self.sessions.append(session)
        return session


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
    """Fake LLM client that dispatches operator/judge calls to callables.

    非实机证据: no network request and no real model call is made.
    """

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


def generic_pass_judge(info: CallInfo) -> str:
    checkpoints = checkpoints_from_judge_content(info.content)
    evidence = [
        {"checkpoint": cp, "step": 0, "summary": f"在初始界面看到“笔记正文”等证据（{cp}）"}
        for cp in checkpoints
    ]
    return judge_reply("PASS", "所有检查点在轨迹中可见", evidence=evidence)


def generic_blocked_judge(info: CallInfo) -> str:
    return judge_reply(
        "BLOCKED",
        "轨迹证据不足",
        missing=["缺少重开后的观察画面"],
    )


def generic_done_operator(info: CallInfo) -> str:
    return operator_reply("看起来完成了", {"type": "done", "summary": "完成"})


def write_control(run_dir: Path, action: str, case_id: str | None = None) -> None:
    payload = {
        "action": action,
        "case_id": case_id,
        "requested_at": utc_now(),
        "source": "cli",
    }
    path = run_dir / "control.json"
    tmp = path.with_name(f".control.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
