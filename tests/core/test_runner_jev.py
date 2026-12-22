"""Unit tests for T-034 V-05: Jev action selector wired into the runner loop.

非实机证据 / NOT real-device evidence: fake executor, fake selector and
scripted fake LLM only. No Chrome, real product or real TypeSafe/Jev endpoint
is involved.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from fakes import (
    FakeExecutor,
    ScriptedLLM,
    case_dict,
    generic_blocked_judge,
    generic_pass_judge,
    operator_reply,
    plan_dict,
    write_plan,
)
from tapjury.core import run_plan
from tapjury.core.models import ModelConfig
from tapjury.shared.executor import Action
from tapjury.shared.live import read_events
from tapjury.web.jev import JevError

JEV_TOKEN = "sk-tjcore-synthetic-jev-0000000000000009"
DEEPSEEK_TOKEN = "sk-tjcore-synthetic-deepseek-0000000000008"
JEV_ENDPOINT = "http://127.0.0.1:9/jev/systemone"


@dataclass
class FakeDecision:
    action: Action
    operation: str = "CLICK"
    choice: str = "e2"
    element_id: str | None = None
    target: str | None = None
    confidence: float = 0.9
    model: str | None = "jev-latest"
    latency_ms: int = 50
    probabilities: dict[str, float] = field(default_factory=dict)


class FakeSelector:
    def __init__(self, decisions: list[Any]) -> None:
        self.decisions = list(decisions)
        self.calls: list[dict[str, Any]] = []

    def select_action(
        self,
        observation,
        goal,
        history=None,
        options=None,
    ):
        self.calls.append(
            {
                "observation": observation,
                "goal": goal,
                "history": list(history or []),
            }
        )
        if not self.decisions:
            raise AssertionError("fake selector has no more decisions")
        return self.decisions.pop(0)


def make_plan(tmp_path: Path, name: str = "plan.json") -> Path:
    data = plan_dict(
        cases=[
            case_dict(
                "N-01",
                user_id="U1",
                markers=False,
                checkpoints=[{"id": "cp_N-01", "when": "检查点"}],
            )
        ],
        users=[{"user_id": "U1", "name": "新手", "persona": "谨慎的用户"}],
        markers=False,
    )
    return write_plan(tmp_path, data, name=name)


def jev_model_config() -> dict[str, Any]:
    return {
        "deepseek": {
            "provider": "deepseek",
            "model": "deepseek-chat",
            "api_key": DEEPSEEK_TOKEN,
            "base_url": "http://127.0.0.1:9/anthropic",
        },
        "jev": {
            "provider": "jev",
            "model": "jev-latest",
            "api_key": JEV_TOKEN,
            "endpoint": JEV_ENDPOINT,
        },
    }


def test_fake_jev_selector_drives_runner_action_trace_live_and_verdict(
    tmp_path: Path,
) -> None:
    """非实机证据：fake selector 选动作 → 执行器执行 → trace/live/判定全链路。"""
    selector = FakeSelector(
        [
            FakeDecision(
                action=Action(type="click", target="e2"),
                operation="CLICK",
                choice="e2",
                element_id="e2",
                confidence=0.93,
                latency_ms=123,
                probabilities={"SECRET_PROBABILITY_MARKER": 0.93},
            ),
            FakeDecision(
                action=Action(type="done", summary="Jev 判断任务完成"),
                operation="DONE",
                choice="DONE",
                confidence=1.0,
                latency_ms=7,
                probabilities={},
            ),
        ]
    )
    executor = FakeExecutor()
    llm = ScriptedLLM(
        operator=lambda info: pytest.fail(
            "DeepSeek operator must not select actions when Jev is active"
        ),
        judge=generic_pass_judge,
    )
    outcome = run_plan(
        make_plan(tmp_path),
        tmp_path / "runs",
        run_id="r-jev-fake",
        executor=executor,
        llm=llm,
        model_config=jev_model_config(),
        jev_selector_factory=lambda: selector,
    )
    assert outcome.exit_code == 0
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "PASS"
    assert verdict["issue"] is None
    assert llm.operator_calls() == []
    assert len(llm.judge_calls()) == 1
    assert [(item["step"], item["action"]["type"]) for item in executor.action_log] == [
        (1, "click"),
        (2, "done"),
    ]
    assert executor.action_log[0]["action"] == {"type": "click", "target": "e2"}

    assert len(selector.calls) == 2
    first = selector.calls[0]
    assert first["observation"].step == 0
    assert first["goal"] == "留一条中文笔记，再回来读读你写的清单。"
    assert first["history"] == []
    second = selector.calls[1]
    assert second["observation"].step == 1
    assert second["history"][-1]["action"] == {"type": "click", "target": "e2"}

    trace_events = [
        json.loads(line)
        for line in (outcome.run_dir / "sessions" / "N-01" / "trace.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    decisions = [event for event in trace_events if event["kind"] == "decision"]
    assert len(decisions) == 2
    first_thought = decisions[0]["thought"]
    assert "Jev 选择" in first_thought
    assert "provider=jev" in first_thought
    assert "operation=CLICK" in first_thought
    assert "element=e2" in first_thought
    assert "model=jev-latest" in first_thought
    assert "latency_ms=123" in first_thought
    assert "SECRET_PROBABILITY_MARKER" not in json.dumps(
        trace_events, ensure_ascii=False
    )
    actions = [event for event in trace_events if event["kind"] == "action"]
    assert [event["action"]["type"] for event in actions] == ["click", "done"]
    assert decisions[0]["step"] == 1 and actions[0]["step"] == 1
    assert decisions[1]["step"] == 2 and actions[1]["step"] == 2

    live_events = read_events(outcome.run_dir)
    live_actions = [event for event in live_events if event["type"] == "action"]
    assert [event["data"]["type"] for event in live_actions] == ["click", "done"]
    assert live_actions[0]["data"]["target"]["id"] == "e2"

    run_meta = json.loads((outcome.run_dir / "run.json").read_text(encoding="utf-8"))
    assert run_meta["model_mode"] == "deepseek+jev"
    all_artifacts = "\n".join(
        [
            (outcome.run_dir / "sessions" / "N-01" / "trace.jsonl").read_text(
                encoding="utf-8"
            ),
            (outcome.run_dir / "verdicts.json").read_text(encoding="utf-8"),
            (outcome.run_dir / "live" / "events.jsonl").read_text(encoding="utf-8"),
        ]
    )
    assert JEV_TOKEN not in all_artifacts
    assert DEEPSEEK_TOKEN not in all_artifacts


def test_default_jev_selector_factory_uses_patched_web_action_selector(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """非实机证据：未注入 factory 时延迟导入并构造 tapjury.web.jev.JevActionSelector。"""
    created: list[Any] = []

    class PatchedSelector:
        def __init__(self, config=None, *, text_provider=None) -> None:
            self.config = config
            self.text_provider = text_provider
            self.calls = 0
            created.append(self)

        def select_action(self, observation, goal, history=None, options=None):
            self.calls += 1
            return FakeDecision(
                action=Action(type="done", summary="Jev via patched selector")
            )

    monkeypatch.setattr(
        "tapjury.web.jev.JevActionSelector", PatchedSelector, raising=False
    )
    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called"),
        judge=generic_pass_judge,
    )
    outcome = run_plan(
        make_plan(tmp_path, name="plan-patched.json"),
        tmp_path / "runs",
        run_id="r-jev-patched-class",
        executor=FakeExecutor(),
        llm=llm,
        model_config=jev_model_config(),
    )
    assert outcome.exit_code == 0
    assert len(created) == 1
    selector = created[0]
    assert selector.calls == 1
    assert selector.config.api_key == JEV_TOKEN
    assert selector.config.endpoint == JEV_ENDPOINT
    assert selector.config.model == "jev-latest"
    assert callable(selector.text_provider)


def test_jev_type_text_uses_configured_deepseek_text_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """非实机证据：TYPE_TEXT 的文字值由配置的 DeepSeek 文字模型 text_provider 提供。"""
    class TextSelector:
        def __init__(self, config=None, *, text_provider=None) -> None:
            self.text_provider = text_provider
            self.calls = 0

        def select_action(self, observation, goal, history=None, options=None):
            self.calls += 1
            if self.calls == 1:
                assert callable(self.text_provider)
                value = self.text_provider(
                    {
                        "goal": goal,
                        "field": {
                            "label": "笔记正文",
                            "role": "textbox",
                            "value": "",
                        },
                    }
                )
                return FakeDecision(
                    action=Action(type="fill", target="e1", text=value),
                    operation="TYPE_TEXT",
                    choice="e1",
                    element_id="e1",
                    confidence=0.88,
                    latency_ms=64,
                )
            return FakeDecision(
                action=Action(type="done", summary="完成"),
                operation="DONE",
                choice="DONE",
            )

    monkeypatch.setattr(
        "tapjury.web.jev.JevActionSelector", TextSelector, raising=False
    )
    executor = FakeExecutor()
    llm = ScriptedLLM(
        operator=lambda info: json.dumps(
            {"text": "来自 DeepSeek 的文字"}, ensure_ascii=False
        ),
        judge=generic_pass_judge,
    )
    outcome = run_plan(
        make_plan(tmp_path, name="plan-text.json"),
        tmp_path / "runs",
        run_id="r-jev-text-provider",
        executor=executor,
        llm=llm,
        model_config=jev_model_config(),
    )
    assert outcome.exit_code == 0
    assert outcome.verdicts[0]["result"] == "PASS"
    assert executor.action_log[0]["action"] == {
        "type": "fill",
        "target": "e1",
        "text": "来自 DeepSeek 的文字",
    }
    # Only the text-value call uses llm.complete; action selection is Jev.
    assert len(llm.operator_calls()) == 1
    assert len(llm.judge_calls()) == 1


def test_jev_error_blocks_case_without_deepseek_operator_fallback(
    tmp_path: Path,
) -> None:
    """非实机证据：fake selector 抛 JevError → BLOCKED 无 issue，绝不回退 DeepSeek 操作者。"""
    class FailingSelector:
        def select_action(self, observation, goal, history=None, options=None):
            raise JevError(f"Jev 协议故障 {JEV_TOKEN}")

    executor = FakeExecutor()
    llm = ScriptedLLM(
        operator=lambda info: pytest.fail(
            "DeepSeek operator must not be used as fallback when Jev fails"
        ),
        judge=generic_blocked_judge,
    )
    outcome = run_plan(
        make_plan(tmp_path, name="plan-error.json"),
        tmp_path / "runs",
        run_id="r-jev-error",
        executor=executor,
        llm=llm,
        model_config=jev_model_config(),
        jev_selector_factory=FailingSelector,
    )
    assert outcome.exit_code == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert verdict["missing"]
    assert verdict["operator"]["finished_by"] == "blocked"
    assert "Jev" in verdict["operator"]["summary"]
    assert llm.operator_calls() == []
    assert len(llm.judge_calls()) == 1
    assert executor.action_log == []

    trace_text = (outcome.run_dir / "sessions" / "N-01" / "trace.jsonl").read_text(
        encoding="utf-8"
    )
    trace_events = [json.loads(line) for line in trace_text.splitlines() if line.strip()]
    jev_errors = [
        event
        for event in trace_events
        if event["kind"] == "event" and event["event"] == "jev_error"
    ]
    assert len(jev_errors) == 1
    assert JEV_TOKEN not in trace_text
    assert "[redacted]" in jev_errors[0]["detail"]
    session_meta = json.loads(
        (outcome.run_dir / "sessions" / "N-01" / "session.json").read_text(
            encoding="utf-8"
        )
    )
    assert session_meta["finish_reason"] == "blocked"
    live_text = (outcome.run_dir / "live" / "events.jsonl").read_text(encoding="utf-8")
    verdicts_text = (outcome.run_dir / "verdicts.json").read_text(encoding="utf-8")
    for text in (trace_text, live_text, verdicts_text):
        assert JEV_TOKEN not in text
        assert DEEPSEEK_TOKEN not in text
    run_meta = json.loads((outcome.run_dir / "run.json").read_text(encoding="utf-8"))
    assert run_meta["model_mode"] == "deepseek+jev"


def test_jev_selector_setup_failure_blocks_case(tmp_path: Path) -> None:
    """非实机证据：selector 构造失败同样记 jev_error 并 BLOCKED。"""

    def broken_factory():
        raise JevError("Jev 初始化失败")

    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called"),
        judge=generic_blocked_judge,
    )
    outcome = run_plan(
        make_plan(tmp_path, name="plan-setup-error.json"),
        tmp_path / "runs",
        run_id="r-jev-setup-error",
        executor=FakeExecutor(),
        llm=llm,
        model_config=jev_model_config(),
        jev_selector_factory=broken_factory,
    )
    assert outcome.exit_code == 2
    verdict = outcome.verdicts[0]
    assert verdict["result"] == "BLOCKED"
    assert verdict["issue"] is None
    assert llm.operator_calls() == []
    trace_text = (outcome.run_dir / "sessions" / "N-01" / "trace.jsonl").read_text(
        encoding="utf-8"
    )
    assert '"event": "jev_error"' in trace_text or '"event":"jev_error"' in trace_text
    assert "Jev 初始化失败" in trace_text


@pytest.mark.parametrize(
    "model_config",
    [
        None,
        ModelConfig(
            provider="deepseek",
            model="deepseek-chat",
            api_key=DEEPSEEK_TOKEN,
            base_url="http://127.0.0.1:9/anthropic",
        ),
        {
            "deepseek": {
                "provider": "deepseek",
                "model": "deepseek-chat",
                "api_key": DEEPSEEK_TOKEN,
                "base_url": "http://127.0.0.1:9/anthropic",
            },
            "jev": None,
        },
    ],
)
def test_without_jev_existing_deepseek_operator_path_is_unchanged(
    tmp_path: Path, model_config: Any
) -> None:
    """非实机证据：未配置 Jev 时仍由 DeepSeek 操作者决策，model_mode=deepseek。"""
    run_id = f"r-deepseek-only-{abs(hash(str(model_config))) % 100000}"
    llm = ScriptedLLM(
        operator=lambda info: operator_reply(
            "完成", {"type": "done", "summary": "完成"}
        ),
        judge=generic_pass_judge,
    )
    executor = FakeExecutor()
    outcome = run_plan(
        make_plan(tmp_path, name=f"{run_id}-plan.json"),
        tmp_path / "runs",
        run_id=run_id,
        executor=executor,
        llm=llm,
        model_config=model_config,
    )
    assert outcome.exit_code == 0
    assert outcome.verdicts[0]["result"] == "PASS"
    assert len(llm.operator_calls()) == 1
    assert len(llm.judge_calls()) == 1
    assert [item["action"]["type"] for item in executor.action_log] == ["done"]
    run_meta = json.loads((outcome.run_dir / "run.json").read_text(encoding="utf-8"))
    assert run_meta["model_mode"] == "deepseek"


def test_flat_jev_model_config_object_enables_jev_for_tests(
    tmp_path: Path,
) -> None:
    """非实机证据：显式传入 provider=jev 的单个 ModelConfig 也会启用 Jev 路径。"""
    selector = FakeSelector(
        [
            FakeDecision(
                action=Action(type="done", summary="完成"),
                operation="DONE",
                choice="DONE",
            )
        ]
    )
    llm = ScriptedLLM(
        operator=lambda info: pytest.fail("operator must not be called"),
        judge=generic_pass_judge,
    )
    outcome = run_plan(
        make_plan(tmp_path, name="plan-flat-jev.json"),
        tmp_path / "runs",
        run_id="r-jev-flat-config",
        executor=FakeExecutor(),
        llm=llm,
        model_config=ModelConfig(
            provider="jev",
            model="jev-latest",
            api_key=JEV_TOKEN,
            endpoint=JEV_ENDPOINT,
        ),
        jev_selector_factory=selector,
    )
    assert outcome.exit_code == 0
    assert outcome.verdicts[0]["result"] == "PASS"
    assert len(selector.calls) == 1
    assert llm.operator_calls() == []
    run_meta = json.loads((outcome.run_dir / "run.json").read_text(encoding="utf-8"))
    assert run_meta["model_mode"] == "deepseek+jev"


def test_real_jev_action_selector_with_local_http_stub_drives_runner(
    tmp_path: Path,
) -> None:
    """非实机证据：真实 JevActionSelector + 本地 127.0.0.1 HTTP 替身（非真实 Jev 服务）。"""
    import http.server
    import threading

    received: list[dict[str, Any]] = []
    operation_probs = {
        "CLICK": 0.0,
        "TYPE_TEXT": 0.0,
        "WAIT": 0.0,
        "DONE": 1.0,
        "BLOCKED": 0.0,
    }

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002 - quiet test server
            return

        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(length) if length else b""
            received.append(
                {
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": json.loads(body.decode("utf-8")),
                }
            )
            response = json.dumps(
                {
                    "model": "jev-latest",
                    "usage": {"total_tokens": 1},
                    "answers": {
                        "operation": {
                            "choice": "DONE",
                            "probabilities": operation_probs,
                            "confidence": 0.99,
                        }
                    },
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    try:
        port = server.server_address[1]
        llm = ScriptedLLM(
            operator=lambda info: pytest.fail("operator must not be called"),
            judge=generic_pass_judge,
        )
        outcome = run_plan(
            make_plan(tmp_path, name="plan-real-selector.json"),
            tmp_path / "runs",
            run_id="r-jev-real-selector",
            executor=FakeExecutor(),
            llm=llm,
            model_config={
                "deepseek": {
                    "model": "deepseek-chat",
                    "api_key": DEEPSEEK_TOKEN,
                    "base_url": "http://127.0.0.1:9/anthropic",
                },
                "jev": {
                    "model": "jev-latest",
                    "api_key": JEV_TOKEN,
                    "endpoint": f"http://127.0.0.1:{port}/v1/systemone",
                },
            },
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert outcome.exit_code == 0
    assert outcome.verdicts[0]["result"] == "PASS"
    assert len(received) == 1
    request = received[0]
    assert request["path"] == "/v1/systemone"
    assert request["headers"]["authorization"] == f"Bearer {JEV_TOKEN}"
    assert request["body"]["model"] == "jev-latest"
    assert "questions" in request["body"] and "operation" in request["body"]["questions"]
    trace_text = (outcome.run_dir / "sessions" / "N-01" / "trace.jsonl").read_text(
        encoding="utf-8"
    )
    assert "Jev 选择" in trace_text
    assert "operation=DONE" in trace_text
    assert JEV_TOKEN not in trace_text
