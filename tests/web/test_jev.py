"""Jev Ultrafast adapter tests (T-023).

No real credential is needed for the HTTP-stub unit tests. The live test
against the real TypeSafe endpoint is skipped unless BOTH
``TAPJURY_LIVE_TESTS=1`` and ``JEV_API_KEY`` (or ``TYPESAFE_API_KEY``) are
present, and reports ``真实调用未实测，缺凭据`` when skipped.
"""
from __future__ import annotations

import json
import os
import socket
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterator

import pytest

from fixture_server import FixtureServer
from tapjury.shared.executor import Action, Element, Observation
from tapjury.shared.models import Acceptance, Case, EvidenceCheckpoint, Target, UserProfile
from tapjury.web import WebExecutor, chrome_available
from tapjury.web import jev
from tapjury.web.jev import (
    DEFAULT_JEV_ENDPOINT,
    DEFAULT_JEV_MODEL,
    JEV_BACKOFF_S,
    JevActionSelector,
    JevConfig,
    JevConfigError,
    JevConnectionError,
    JevHTTPError,
    JevProtocolError,
    JevTextConfig,
    TEXT_VALUE,
    build_jev_request,
    call_text_model,
    field_context,
    probe_connection,
    validate_choice,
)

SECRET = "fake-sentinel-jev-key-9f3a7c2e-never-log"
TEXT_SECRET = "fake-sentinel-text-key-4d81b0-never-log"


def _live_skip_reason() -> str:
    if os.environ.get("TAPJURY_LIVE_TESTS") != "1":
        return "真实调用未实测，缺凭据：需 TAPJURY_LIVE_TESTS=1 且 JEV_API_KEY"
    if not (os.environ.get("JEV_API_KEY") or os.environ.get("TYPESAFE_API_KEY")):
        return "真实调用未实测，缺凭据：TAPJURY_LIVE_TESTS=1 已设置但缺少 JEV_API_KEY"
    return ""


requires_live_jev = pytest.mark.skipif(
    bool(_live_skip_reason()), reason=_live_skip_reason()
)
requires_chrome = pytest.mark.skipif(
    not chrome_available(),
    reason="真实 Chrome 未安装（TAPJURY_CHROME_PATH 或 /Applications/Google Chrome.app），跳过实机冒烟",
)


class _StubHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        server: _StubJevServer = self.server  # type: ignore[assignment]
        record = {
            "path": self.path,
            "headers": {key.lower(): value for key, value in self.headers.items()},
            "raw": raw,
            "body": json.loads(raw.decode("utf-8")) if raw else None,
        }
        with server.lock:
            server.requests.append(record)
            if server.script:
                item = server.script.pop(0)
            else:
                item = server.default
        if callable(item):
            item = item(record)
        delay = item.get("sleep")
        if delay:
            time.sleep(float(delay))
        if item.get("close_without_response"):
            self.close_connection = True
            return
        body = item.get("body", b"")
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(int(item.get("status", 200)))
        for key, value in item.get("headers", {}).items():
            self.send_header(key, value)
        self.send_header("Content-Type", "application/json")
        declared_length = item.get("content_length")
        if declared_length is None:
            declared_length = len(body)
        elif declared_length != len(body):
            self.close_connection = True
        self.send_header("Content-Length", str(declared_length))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, format, *args):  # noqa: A002
        return


class _StubJevServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _StubHandler)
        self.lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []
        self.script: list[Any] = []
        self.default: Any = {"status": 500, "body": {"error": "unset"}}
        self._thread = threading.Thread(target=self.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    def start(self) -> "_StubJevServer":
        self._thread.start()
        return self

    def stop(self) -> None:
        self.shutdown()
        self.server_close()
        self._thread.join(timeout=3)

    def reset(self, script: list[Any] | None = None, default: Any = None) -> None:
        with self.lock:
            self.requests.clear()
            self.script = list(script or [])
            if default is not None:
                self.default = default


@contextmanager
def stub_server() -> Iterator[_StubJevServer]:
    server = _StubJevServer().start()
    try:
        yield server
    finally:
        server.stop()


def choice_answer(choice_id: str, ids: list[str], confidence: float = 0.8) -> dict[str, Any]:
    others = [item for item in ids if item != choice_id]
    if not others:
        probabilities = {choice_id: 1.0}
        confidence = 1.0
    else:
        probabilities = {choice_id: confidence}
        if confidence >= 1.0:
            probabilities = {choice_id: 1.0}
            for item in others:
                probabilities[item] = 0.0
        else:
            remaining = (1.0 - confidence) / len(others)
            for item in others:
                probabilities[item] = remaining
    return {"choice": choice_id, "probabilities": probabilities, "confidence": confidence}


def jev_response(
    operation: str,
    *,
    operation_ids: list[str],
    target_question: str | None = None,
    target_choice: str | None = None,
    target_ids: list[str] | None = None,
    model: str = "jev-latest",
) -> dict[str, Any]:
    answers: dict[str, Any] = {"operation": choice_answer(operation, operation_ids)}
    if target_question is not None and target_ids is not None:
        chosen = target_choice if target_choice is not None else target_ids[0]
        answers[target_question] = choice_answer(chosen, target_ids)
    return {
        "answers": answers,
        "model": model,
        "usage": {"input_tokens": 12, "output_tokens": 3},
    }


def make_observation() -> Observation:
    return Observation(
        step=2,
        url="http://127.0.0.1:8000/notes",
        title="我的笔记",
        app_state="open",
        text="标题 内容 分类 保存 帮助",
        elements=[
            Element(id="e1", role="textbox", name="标题", value=""),
            Element(id="e2", role="button", name="保存"),
            Element(id="e3", role="combobox", name="分类", value="work"),
            Element(id="e4", role="link", name="帮助"),
        ],
    )


OPTIONS = {
    "e3": [
        {"label": "工作", "value": "work"},
        {"label": "生活", "value": "life"},
    ]
}

OP_IDS = ["CLICK", "TYPE_TEXT", "SELECT", "WAIT", "DONE", "BLOCKED"]
CLICK_IDS = ["1", "2", "4"]
TEXT_IDS = ["1"]
SELECT_IDS = ["3:1", "3:2"]

GOAL = "在标题输入会议记录并保存"


def selector_for(
    server: _StubJevServer,
    script: list[Any],
    *,
    text_provider=None,
    sleep=None,
    timeout_s: float = 5.0,
    model: str = "jev-latest",
    text_config: JevTextConfig | None = None,
) -> tuple[JevActionSelector, list[float]]:
    server.reset(script)
    sleeps: list[float] = []
    selector = JevActionSelector(
        JevConfig(
            api_key=SECRET,
            endpoint=server.base_url + "/v1/systemone",
            model=model,
            timeout_s=timeout_s,
        ),
        text_provider=text_provider,
        text_config=text_config,
        sleep=(sleep if sleep is not None else sleeps.append),
    )
    return selector, sleeps


# ---------------------------------------------------------------------------
# Config, redaction and request shape
# ---------------------------------------------------------------------------


def test_jev_config_from_env_and_redaction():
    config = JevConfig.from_env({})
    assert config.endpoint == DEFAULT_JEV_ENDPOINT
    assert config.model == DEFAULT_JEV_MODEL
    assert config.api_key == ""

    config = JevConfig.from_env(
        {
            "JEV_API_KEY": SECRET,
            "JEV_ENDPOINT": "http://127.0.0.1:9999/v1/systemone",
            "JEV_MODEL": "jev-test",
            "JEV_TIMEOUT_S": "7",
        }
    )
    assert config.api_key == SECRET
    assert config.endpoint == "http://127.0.0.1:9999/v1/systemone"
    assert config.model == "jev-test"
    assert config.timeout_s == 7.0
    assert SECRET not in repr(config)
    assert SECRET not in str(config)
    assert "api_key=set" in repr(config)

    legacy = JevConfig.from_env({"TYPESAFE_API_KEY": SECRET, "TYPESAFE_MODEL": "jev-legacy"})
    assert legacy.api_key == SECRET and legacy.model == "jev-legacy"

    text_config = JevTextConfig.from_env(
        {
            "TEXT_MODEL_API_KEY": TEXT_SECRET,
            "TEXT_MODEL_BASE_URL": "https://api.deepseek.com/v1",
            "TEXT_MODEL": "deepseek-chat",
            "TEXT_MODEL_REASONING": "none",
        }
    )
    assert text_config.api_key == TEXT_SECRET
    assert text_config.model == "deepseek-chat"
    assert TEXT_SECRET not in repr(text_config) and TEXT_SECRET not in str(text_config)
    assert "api_key=set" in repr(text_config)

    defaults = JevTextConfig.from_env({})
    assert defaults.base_url == "https://api.deepseek.com/v1"
    assert defaults.model == "deepseek-chat"


def test_jev_request_maps_local_observation_elements_and_operations():
    obs = make_observation()
    body, targets, controls = build_jev_request(obs, GOAL, options=OPTIONS)
    assert body["model"] == "jev-latest"
    state = body["state"]
    assert state["page"]["url"] == obs.url
    assert state["page"]["title"] == obs.title
    assert state["page"]["text"] == obs.text
    assert [el["index"] for el in state["elements"]] == ["1", "2", "3", "4"]
    assert state["elements"][0] == {
        "index": "1",
        "role": "textbox",
        "label": "标题",
        "value": "",
        "operations": ["TYPE_TEXT", "CLICK"],
    }
    assert state["elements"][2]["operations"] == ["SELECT"]
    assert state["elements"][2]["options"] == [
        {"index": "3:1", "label": "分类 → 工作", "value": "work"},
        {"index": "3:2", "label": "分类 → 生活", "value": "life"},
    ]
    assert state["elements"][3]["operations"] == ["CLICK"]
    questions = body["questions"]
    assert set(questions) == {"operation", "click_target", "type_text_target", "select_target"}
    assert set(questions["operation"]["criteria"]) == set(OP_IDS)
    assert questions["operation"]["instructions"]["goal"] == GOAL
    assert set(questions["click_target"]["criteria"]) == set(CLICK_IDS)
    assert questions["click_target"]["criteria"]["1"]["element"] == "[1] Open 标题"
    assert questions["click_target"]["criteria"]["2"]["element"] == "[2] 保存"
    assert set(questions["type_text_target"]["criteria"]) == set(TEXT_IDS)
    assert questions["type_text_target"]["criteria"]["1"]["element"] == "[1] 标题"
    assert set(questions["select_target"]["criteria"]) == set(SELECT_IDS)
    assert questions["select_target"]["criteria"]["3:2"]["element"] == "[3:2] 分类 → 生活"
    assert set(targets) == {"CLICK", "TYPE_TEXT", "SELECT"}
    assert set(controls) == {"WAIT"}
    assert SECRET not in json.dumps(body, ensure_ascii=False)


def test_jev_request_long_page_text_is_capped_and_history_passed():
    obs = make_observation()
    obs.text = "甲" * 9000
    history = [
        *[{"action": f"wait{i}", "page_changed": False} for i in range(15)],
        {"action": "fill", "kind": "fill", "text": "会议", "page_changed": False},
    ]
    body, _, _ = build_jev_request(obs, GOAL, history=history)
    assert len(body["state"]["page"]["text"]) == 6000
    assert len(body["state"]["recent_actions"]) == 10
    assert body["state"]["recent_actions"][-1] == {
        "action": "fill",
        "kind": "fill",
        "text": "会议",
        "page_changed": False,
    }


# ---------------------------------------------------------------------------
# validate_choice (ported from upstream model.py)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "mutate",
    [
        lambda a: a.__setitem__("choice", "Z"),
        lambda a: a["probabilities"].pop("B"),
        lambda a: a["probabilities"].__setitem__("Z", 0.0),
        lambda a: a["probabilities"].__setitem__("A", 0.5),
        lambda a: a["probabilities"].__setitem__("A", -0.1),
        lambda a: a["probabilities"].__setitem__("A", float("nan")),
        lambda a: a.__setitem__("confidence", 1.2),
        lambda a: a.__setitem__("confidence", float("inf")),
        lambda a: a.__setitem__("confidence", "0.8"),
        lambda a: a["probabilities"].__setitem__("B", 0.9),
        lambda a: a.__setitem__("probabilities", {"A": 0.6, "B": 0.31}),
        lambda a: a.__setitem__("probabilities", {"A": True, "B": False}),
        lambda a: a.pop("confidence"),
    ],
)
def test_validate_choice_rejects_invalid_answers(mutate):
    answer = {
        "choice": "A",
        "probabilities": {"A": 0.7, "B": 0.3},
        "confidence": 0.7,
    }
    mutate(answer)
    with pytest.raises(JevProtocolError) as excinfo:
        validate_choice(answer, ["A", "B"])
    assert excinfo.value.status == "incompatible"
    assert "Invalid TypeSafe response" in str(excinfo.value)


@pytest.mark.parametrize("answer", [None, {}, [], "A", {"choice": "A"}])
def test_validate_choice_rejects_malformed_values(answer):
    with pytest.raises(JevProtocolError):
        validate_choice(answer, ["A", "B"])


def test_validate_choice_accepts_official_shape_including_boundaries():
    assert validate_choice(
        {"choice": "A", "probabilities": {"A": 0.6, "B": 0.389}, "confidence": 0.6}, ["A", "B"]
    )["choice"] == "A"
    assert validate_choice(
        {"choice": "A", "probabilities": {"A": 1.0, "B": 0.0}, "confidence": 0.0}, ["A", "B"]
    )["choice"] == "A"
    # Chosen within 1e-5 of the max (tolerance 1e-6? 1e-5 > 1e-6 must fail below)
    with pytest.raises(JevProtocolError):
        validate_choice(
            {"choice": "A", "probabilities": {"A": 0.49, "B": 0.50}, "confidence": 0.49}, ["A", "B"]
        )
    # Tie within 1e-6 is accepted, matching upstream.
    assert validate_choice(
        {"choice": "A", "probabilities": {"A": 0.5, "B": 0.5}, "confidence": 0.5}, ["A", "B"]
    )["choice"] == "A"


# ---------------------------------------------------------------------------
# Action mapping through HTTP stub
# ---------------------------------------------------------------------------


def test_jev_select_click_maps_to_local_element():
    with stub_server() as server:
        response = jev_response("CLICK", operation_ids=OP_IDS, target_question="click_target", target_choice="2", target_ids=CLICK_IDS)
        selector, sleeps = selector_for(server, [{"status": 200, "body": response}])
        decision = selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert sleeps == []
        assert decision.operation == "CLICK"
        assert decision.action == Action(type="click", target="e2")
        assert decision.element_id == "e2"
        assert decision.target == "2"
        assert decision.choice == "e2"
        assert decision.probabilities == {
            "e1": response["answers"]["click_target"]["probabilities"]["1"],
            "e2": response["answers"]["click_target"]["probabilities"]["2"],
            "e4": response["answers"]["click_target"]["probabilities"]["4"],
        }
        assert decision.target_confidence == pytest.approx(0.8)
        assert decision.confidence == pytest.approx(0.8)
        assert decision.model == "jev-latest"
        assert decision.usage == {"input_tokens": 12, "output_tokens": 3}
        assert decision.text is None and decision.text_meta is None
        assert len(server.requests) == 1
        request = server.requests[0]
        assert request["path"] == "/v1/systemone"
        assert request["headers"]["authorization"] == f"Bearer {SECRET}"
        assert SECRET.encode() not in request["raw"]
        assert request["body"]["model"] == "jev-latest"


def test_jev_select_fill_uses_text_provider_not_fabricated_value():
    contexts: list[dict[str, Any]] = []

    def provider(context: dict[str, Any]) -> str:
        contexts.append(context)
        return "会议记录"

    with stub_server() as server:
        response = jev_response("TYPE_TEXT", operation_ids=OP_IDS, target_question="type_text_target", target_choice="1", target_ids=TEXT_IDS)
        selector, _ = selector_for(server, [{"status": 200, "body": response}], text_provider=provider)
        decision = selector.select_action(
            make_observation(),
            GOAL,
            history=[{"action": "click", "text": None}],
            options=OPTIONS,
        )
        assert decision.operation == "TYPE_TEXT"
        assert decision.action == Action(type="fill", target="e1", text="会议记录")
        assert decision.element_id == "e1"
        assert decision.text == "会议记录"
        assert decision.text_meta == {"provider": "injected"}
        assert len(contexts) == 1
        context = contexts[0]
        assert context["goal"] == GOAL
        assert context["field"] == {"label": "标题", "role": "textbox", "value": ""}
        assert context["page"] == {"title": "我的笔记", "text": "标题 内容 分类 保存 帮助"}
        assert context["recent_actions"] == [{"action": "click", "text": None}]


def test_jev_select_fill_without_text_model_blocks_without_fallback():
    with stub_server() as server:
        response = jev_response("TYPE_TEXT", operation_ids=OP_IDS, target_question="type_text_target", target_choice="1", target_ids=TEXT_IDS)
        selector, _ = selector_for(server, [{"status": 200, "body": response}], text_provider=None)
        with pytest.raises(JevConfigError) as excinfo:
            selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert "文字模型未配置" in str(excinfo.value)
        assert excinfo.value.status == "missing_config"
        assert SECRET not in str(excinfo.value)


def test_jev_select_fill_invalid_text_provider_output_blocks():
    for bad in ["", "   ", None, 123, "字" * 2001]:
        with stub_server() as server:
            response = jev_response(
                "TYPE_TEXT", operation_ids=OP_IDS, target_question="type_text_target", target_choice="1", target_ids=TEXT_IDS
            )
            selector, _ = selector_for(
                server,
                [{"status": 200, "body": response}],
                text_provider=lambda _ctx, value=bad: value,  # type: ignore[misc]
            )
            with pytest.raises(JevProtocolError) as excinfo:
                selector.select_action(make_observation(), GOAL, options=OPTIONS)
            assert "no valid field value" in str(excinfo.value)
            assert excinfo.value.status == "incompatible"

    with stub_server() as server:
        response = jev_response("TYPE_TEXT", operation_ids=OP_IDS, target_question="type_text_target", target_choice="1", target_ids=TEXT_IDS)
        selector, _ = selector_for(
            server,
            [{"status": 200, "body": response}],
            text_provider=lambda _ctx: (_ for _ in ()).throw(RuntimeError("provider boom " + SECRET)),
        )
        with pytest.raises(JevProtocolError) as excinfo:
            selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert "Text helper failed" in str(excinfo.value)
        assert SECRET not in str(excinfo.value)
        assert excinfo.value.__cause__ is None


def test_jev_select_select_maps_option_value():
    with stub_server() as server:
        response = jev_response("SELECT", operation_ids=OP_IDS, target_question="select_target", target_choice="3:2", target_ids=SELECT_IDS)
        selector, _ = selector_for(server, [{"status": 200, "body": response}])
        decision = selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert decision.operation == "SELECT"
        assert decision.action == Action(type="select", target="e3", value="life")
        assert decision.element_id == "e3"
        assert decision.target == "3:2"
        assert decision.choice == "e3:2"
        assert set(decision.probabilities) == {"e3:1", "e3:2"}
        assert decision.probabilities["e3:2"] == pytest.approx(0.8)


def test_jev_select_select_target_requires_options_or_falls_back_to_click_space():
    obs = make_observation()
    body, targets, _ = build_jev_request(obs, GOAL, options={})
    assert "SELECT" not in targets
    assert "select_target" not in body["questions"]
    assert set(body["questions"]["click_target"]["criteria"]) == {"1", "2", "3", "4"}
    assert body["questions"]["click_target"]["criteria"]["3"]["element"] == "[3] 分类"


def test_jev_select_controls_wait_done_blocked():
    with stub_server() as server:
        wait_response = jev_response("WAIT", operation_ids=OP_IDS)
        selector, _ = selector_for(server, [{"status": 200, "body": wait_response}])
        decision = selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert decision.action == Action(type="wait")
        assert decision.operation == "WAIT"
        assert decision.choice == "wait"
        assert decision.element_id is None
        assert decision.target is None
        assert decision.probabilities == {"wait": pytest.approx(0.8)}

        done_response = jev_response("DONE", operation_ids=OP_IDS)
        selector, _ = selector_for(server, [{"status": 200, "body": done_response}])
        decision = selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert decision.action.type == "done"
        assert decision.action.summary
        assert decision.choice == "DONE"

        blocked_response = jev_response("BLOCKED", operation_ids=OP_IDS)
        selector, _ = selector_for(server, [{"status": 200, "body": blocked_response}])
        decision = selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert decision.action.type == "blocked"
        assert decision.action.reason
        assert decision.choice == "BLOCKED"


def test_jev_select_rejects_missing_or_invalid_target_and_choice():
    with stub_server() as server:
        # Operation chosen is CLICK but the click_target answer is absent.
        response = jev_response("CLICK", operation_ids=OP_IDS)
        selector, _ = selector_for(server, [{"status": 200, "body": response}])
        with pytest.raises(JevProtocolError) as excinfo:
            selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert "Invalid TypeSafe response" in str(excinfo.value)

        # Target choice references an index not offered for CLICK (e.g. none).
        bad_target = jev_response("CLICK", operation_ids=OP_IDS, target_question="click_target", target_choice="2", target_ids=CLICK_IDS)
        bad_target["answers"]["click_target"] = choice_answer("3", ["1", "2", "3"])
        selector, _ = selector_for(server, [{"status": 200, "body": bad_target}])
        with pytest.raises(JevProtocolError):
            selector.select_action(make_observation(), GOAL, options=OPTIONS)

        # Operation choice unknown.
        bad_op = jev_response("CLICK", operation_ids=OP_IDS, target_question="click_target", target_choice="2", target_ids=CLICK_IDS)
        bad_op["answers"]["operation"] = choice_answer("SCROLL", OP_IDS)
        selector, _ = selector_for(server, [{"status": 200, "body": bad_op}])
        with pytest.raises(JevProtocolError):
            selector.select_action(make_observation(), GOAL, options=OPTIONS)

        # Missing answers object / invalid JSON.
        for body in ({"model": "jev-latest"}, "not-json", ["answers"]):
            selector, _ = selector_for(server, [{"status": 200, "body": body}])
            with pytest.raises(JevProtocolError) as excinfo:
                selector.select_action(make_observation(), GOAL, options=OPTIONS)
            assert excinfo.value.status == "incompatible"


def test_jev_select_custom_model_is_sent():
    with stub_server() as server:
        response = jev_response(
            "DONE", operation_ids=OP_IDS, model="custom-model"
        )
        selector, _ = selector_for(server, [{"status": 200, "body": response}], model="custom-model")
        decision = selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert server.requests[0]["body"]["model"] == "custom-model"
        assert decision.model == "custom-model"


# ---------------------------------------------------------------------------
# Missing config / no fallback
# ---------------------------------------------------------------------------


def test_jev_missing_credentials_fails_without_network_or_fallback():
    with stub_server() as server:
        server.reset(default={"status": 500, "body": {"error": "must not be called"}})
        selector = JevActionSelector(
            JevConfig(api_key="", endpoint=server.base_url + "/v1/systemone"),
            text_provider=lambda _ctx: "x",
        )
        with pytest.raises(JevConfigError) as excinfo:
            selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert excinfo.value.status == "missing_config"
        assert "缺少 API Key" in str(excinfo.value)
        assert "未执行任何动作" in str(excinfo.value)
        assert server.requests == []

        env_selector = JevActionSelector(env={})
        assert env_selector.config.api_key == ""
        with pytest.raises(JevConfigError):
            env_selector.select_action(make_observation(), GOAL, options=OPTIONS)


def test_jev_empty_goal_fails_before_network():
    with stub_server() as server:
        selector, _ = selector_for(server, [{"status": 200, "body": {}}])
        with pytest.raises(JevConfigError):
            selector.select_action(make_observation(), "   ", options=OPTIONS)
        assert server.requests == []


def test_jev_invalid_endpoint_fails_without_leaking_key():
    selector = JevActionSelector(
        JevConfig(api_key=SECRET, endpoint="ftp://127.0.0.1/x"),
        text_provider=lambda _ctx: "x",
    )
    with pytest.raises(JevConfigError) as excinfo:
        selector.select_action(make_observation(), GOAL, options=OPTIONS)
    assert "端点配置无效" in str(excinfo.value)
    assert SECRET not in str(excinfo.value)


# ---------------------------------------------------------------------------
# Retry, timeout and error classification
# ---------------------------------------------------------------------------


def test_jev_retries_only_429_529_503_with_official_backoff():
    with stub_server() as server:
        response = jev_response("CLICK", operation_ids=OP_IDS, target_question="click_target", target_choice="2", target_ids=CLICK_IDS)
        selector, sleeps = selector_for(
            server,
            [
                {"status": 503, "body": {"error": "busy"}},
                {"status": 429, "body": {"error": "slow down"}},
                {"status": 200, "body": response},
            ],
        )
        decision = selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert decision.action == Action(type="click", target="e2")
        assert len(server.requests) == 3
        assert sleeps == [JEV_BACKOFF_S, JEV_BACKOFF_S * 2]


def test_jev_retry_exhaustion_rate_limited():
    with stub_server() as server:
        selector, sleeps = selector_for(
            server,
            [{"status": 429, "body": {}}, {"status": 429, "body": {}}, {"status": 429, "body": {}}],
        )
        with pytest.raises(JevHTTPError) as excinfo:
            selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert excinfo.value.status == "rate_limited"
        assert excinfo.value.http_status == 429
        assert len(server.requests) == 3
        assert sleeps == [0.5, 1.0]


def test_jev_retries_529_and_503_exhaustion_classified():
    for status in (529, 503):
        with stub_server() as server:
            selector, sleeps = selector_for(
                server,
                [{"status": status, "body": {}}] * 3,
            )
            with pytest.raises(JevHTTPError) as excinfo:
                selector.select_action(make_observation(), GOAL, options=OPTIONS)
            assert excinfo.value.http_status == status
            assert excinfo.value.status == "error"
            assert len(server.requests) == 3
            assert sleeps == [0.5, 1.0]


def test_jev_500_is_not_retried():
    with stub_server() as server:
        selector, sleeps = selector_for(server, [{"status": 500, "body": {"error": "boom"}}])
        with pytest.raises(JevHTTPError) as excinfo:
            selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert excinfo.value.status == "error"
        assert excinfo.value.http_status == 500
        assert len(server.requests) == 1
        assert sleeps == []


def test_jev_auth_and_balance_errors_are_not_retried_and_do_not_leak_key():
    for status, expected in ((401, "auth_failed"), (403, "auth_failed"), (402, "insufficient_balance")):
        with stub_server() as server:
            selector, sleeps = selector_for(
                server,
                [{"status": status, "body": {"error": f"bad key {SECRET}"}}],
            )
            with pytest.raises(JevHTTPError) as excinfo:
                selector.select_action(make_observation(), GOAL, options=OPTIONS)
            error = excinfo.value
            assert error.status == expected
            assert error.http_status == status
            assert SECRET not in str(error)
            assert SECRET not in repr(error)
            assert error.__cause__ is None
            assert len(server.requests) == 1
            assert sleeps == []


def test_jev_refuses_redirects_without_forwarding_authorization():
    with stub_server() as server:
        selector, sleeps = selector_for(
            server,
            [{"status": 302, "headers": {"Location": server.base_url + "/elsewhere"}, "body": {}}],
        )
        with pytest.raises(JevHTTPError) as excinfo:
            selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert excinfo.value.status == "incompatible"
        assert excinfo.value.http_status == 302
        assert "重定向" in str(excinfo.value)
        assert SECRET not in str(excinfo.value)
        assert sleeps == []
        assert len(server.requests) == 1
        assert server.requests[0]["path"] == "/v1/systemone"


def test_jev_timeout_classified_without_retry_or_fallback():
    with stub_server() as server:
        selector, sleeps = selector_for(
            server,
            [{"sleep": 0.8, "status": 200, "body": {}}],
            timeout_s=0.15,
        )
        started = time.monotonic()
        with pytest.raises(JevConnectionError) as excinfo:
            selector.select_action(make_observation(), GOAL, options=OPTIONS)
        elapsed = time.monotonic() - started
        assert excinfo.value.status == "timeout"
        assert "超时" in str(excinfo.value)
        assert "未执行任何动作" in str(excinfo.value)
        assert sleeps == []
        assert len(server.requests) == 1
        assert elapsed < 0.65


def test_jev_connection_error_classified():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    selector = JevActionSelector(
        JevConfig(
            api_key=SECRET,
            endpoint=f"http://127.0.0.1:{port}/v1/systemone",
            timeout_s=0.5,
        ),
        text_provider=lambda _ctx: "x",
    )
    with pytest.raises(JevConnectionError) as excinfo:
        selector.select_action(make_observation(), GOAL, options=OPTIONS)
    assert excinfo.value.status in ("connection_error", "timeout")
    assert SECRET not in str(excinfo.value)
    assert excinfo.value.__cause__ is None


# ---------------------------------------------------------------------------
# Text model (OpenAI-compatible, TEXT_VALUE instruction)
# ---------------------------------------------------------------------------


def test_call_text_model_openai_compatible_protocol():
    context = field_context(
        GOAL,
        {"label": "标题", "role": "textbox", "current_value": "", "value": ""},
        make_observation(),
        [{"action": "click", "text": None}],
    )
    with stub_server() as server:
        server.reset(
            script=[
                {
                    "status": 200,
                    "body": {
                        "choices": [{"message": {"content": json.dumps({"text": "会议记录"}, ensure_ascii=False)}}],
                        "usage": {"prompt_tokens": 20, "completion_tokens": 4},
                    },
                }
            ]
        )
        sleeps: list[float] = []
        config = JevTextConfig(
            api_key=TEXT_SECRET,
            base_url=server.base_url + "/v1",
            model="deepseek-chat",
            timeout_s=5.0,
        )
        value, meta = call_text_model(config, context, sleep=sleeps.append)
        assert value == "会议记录"
        assert sleeps == []
        assert meta["model"] == "deepseek-chat"
        assert meta["usage"] == {"prompt_tokens": 20, "completion_tokens": 4}
        request = server.requests[0]
        assert request["path"] == "/v1/chat/completions"
        assert request["headers"]["authorization"] == f"Bearer {TEXT_SECRET}"
        assert TEXT_SECRET.encode() not in request["raw"]
        assert SECRET.encode() not in request["raw"]
        body = request["body"]
        assert body["model"] == "deepseek-chat"
        assert body["max_tokens"] == 1024
        assert body["response_format"] == {"type": "json_object"}
        assert body["reasoning"] == {"effort": "low"}
        assert body["messages"][0] == {"role": "system", "content": TEXT_VALUE}
        user = json.loads(body["messages"][1]["content"])
        assert user["goal"] == GOAL
        assert user["field"] == {"label": "标题", "role": "textbox", "value": ""}
        assert user["page"]["title"] == "我的笔记"
        assert user["recent_actions"] == [{"action": "click", "text": None}]


def test_call_text_model_reasoning_variants_without_network(monkeypatch):
    captured: list[dict[str, Any]] = []

    def fake_post(url, api_key, body, timeout_s, sleep):
        captured.append(
            {
                "url": url,
                "key": api_key,
                "body": body,
                "timeout_s": timeout_s,
            }
        )
        return {
            "choices": [{"message": {"content": json.dumps({"text": "会议记录"}, ensure_ascii=False)}}],
            "usage": {},
        }

    monkeypatch.setattr(jev, "_post_json", fake_post)
    context = {"goal": GOAL, "field": {"label": "标题"}, "page": {"title": "t", "text": "x"}}
    deepseek = JevTextConfig(api_key=TEXT_SECRET, base_url="https://api.deepseek.com/v1")
    assert call_text_model(deepseek, context)[0] == "会议记录"
    assert captured[-1]["url"] == "https://api.deepseek.com/v1/chat/completions"
    assert captured[-1]["body"]["thinking"] == {"type": "disabled"}
    assert "reasoning" not in captured[-1]["body"]
    assert TEXT_SECRET not in json.dumps(captured[-1]["body"])

    disabled = JevTextConfig(
        api_key=TEXT_SECRET,
        base_url="https://openrouter.ai/api/v1",
        model="inception/mercury-2.5",
        reasoning="none",
    )
    assert call_text_model(disabled, context)[0] == "会议记录"
    assert captured[-1]["body"]["reasoning"] == {"enabled": False}
    assert captured[-1]["body"]["model"] == "inception/mercury-2.5"


def test_call_text_model_invalid_outputs_block():
    bad_outputs = [
        json.dumps({"text": None}),
        json.dumps({"text": ""}),
        json.dumps({"text": "   "}),
        json.dumps({"text": "字" * 2001}),
        json.dumps({"text": "x", "extra": 1}),
        json.dumps({"value": "x"}),
        "not json",
    ]
    for content in bad_outputs:
        with stub_server() as server:
            server.reset(
                script=[
                    {
                        "status": 200,
                        "body": {"choices": [{"message": {"content": content}}], "usage": {}},
                    }
                ]
            )
            config = JevTextConfig(
                api_key=TEXT_SECRET,
                base_url=server.base_url + "/v1",
                model="deepseek-chat",
            )
            with pytest.raises(JevProtocolError) as excinfo:
                call_text_model(config, {"goal": GOAL}, sleep=lambda _s: None)
            assert "no valid field value" in str(excinfo.value)
            assert excinfo.value.status == "incompatible"


def test_call_text_model_missing_key_and_errors_do_not_leak():
    with pytest.raises(JevConfigError):
        call_text_model(JevTextConfig(api_key=""), {"goal": GOAL})
    with stub_server() as server:
        server.reset(script=[{"status": 401, "body": {"error": f"bad {TEXT_SECRET}"}}])
        config = JevTextConfig(api_key=TEXT_SECRET, base_url=server.base_url + "/v1")
        with pytest.raises(JevHTTPError) as excinfo:
            call_text_model(config, {"goal": GOAL}, sleep=lambda _s: None)
        assert excinfo.value.status == "auth_failed"
        assert TEXT_SECRET not in str(excinfo.value)
        assert excinfo.value.__cause__ is None


def test_jev_selector_uses_env_text_config_when_provider_absent():
    with stub_server() as server:
        server.reset(
            script=[
                {
                    "status": 200,
                    "body": jev_response(
                        "TYPE_TEXT", operation_ids=OP_IDS, target_question="type_text_target", target_choice="1", target_ids=TEXT_IDS
                    ),
                },
                {
                    "status": 200,
                    "body": {
                        "choices": [{"message": {"content": json.dumps({"text": "会议记录"}, ensure_ascii=False)}}],
                        "usage": {"prompt_tokens": 5},
                    },
                },
            ]
        )
        selector = JevActionSelector(
            JevConfig(api_key=SECRET, endpoint=server.base_url + "/v1/systemone"),
            env={
                "TEXT_MODEL_API_KEY": TEXT_SECRET,
                "TEXT_MODEL_BASE_URL": server.base_url + "/v1",
                "TEXT_MODEL": "deepseek-chat",
            },
            sleep=lambda _s: None,
        )
        decision = selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert decision.action == Action(type="fill", target="e1", text="会议记录")
        assert decision.text_meta["model"] == "deepseek-chat"
        assert decision.text_meta["usage"] == {"prompt_tokens": 5}
        assert len(server.requests) == 2
        assert server.requests[0]["path"] == "/v1/systemone"
        assert server.requests[1]["path"] == "/v1/chat/completions"
        assert SECRET not in str(decision)
        assert TEXT_SECRET not in str(decision)


# ---------------------------------------------------------------------------
# probe_connection (minimal TypeSafe System One probe for TJCore T-034)
# ---------------------------------------------------------------------------


def test_probe_connection_valid_200_connected():
    with stub_server() as server:
        response = {
            "answers": {
                "operation": choice_answer("DONE", ["DONE", "BLOCKED"]),
            },
            "model": "jev-latest",
            "usage": {"input_tokens": 1},
        }
        server.reset(script=[{"status": 200, "body": response}])
        result = probe_connection(
            SECRET,
            model="jev-probe",
            endpoint=server.base_url + "/v1/systemone",
            timeout=5.0,
            sleep=lambda _s: None,
        )
        assert set(result) == {"status", "message", "http_status", "latency_ms"}
        assert result["status"] == "connected", result
        assert result["http_status"] is None
        assert isinstance(result["latency_ms"], int) and result["latency_ms"] >= 0
        assert "jev-probe" in result["message"]
        assert SECRET not in result["message"] and SECRET not in str(result)
        request = server.requests[0]
        assert request["path"] == "/v1/systemone"
        assert request["headers"]["authorization"] == f"Bearer {SECRET}"
        assert SECRET.encode() not in request["raw"]
        body = request["body"]
        assert body["model"] == "jev-probe"
        assert body["state"] == {
            "page": {"url": "about:blank", "title": "", "text": ""},
            "elements": [],
            "recent_actions": [],
        }
        assert set(body["questions"]) == {"operation"}
        assert set(body["questions"]["operation"]["criteria"]) == {"DONE", "BLOCKED"}
        assert body["questions"]["operation"]["type"] == "choice"

        # BLOCKED is also a valid System One choice for the minimal probe.
        server.reset(
            script=[
                {
                    "status": 200,
                    "body": {
                        "answers": {"operation": choice_answer("BLOCKED", ["DONE", "BLOCKED"])},
                        "model": "jev-latest",
                    },
                }
            ]
        )
        result = probe_connection(
            SECRET,
            endpoint=server.base_url + "/v1/systemone",
            sleep=lambda _s: None,
        )
        assert result["status"] == "connected", result


def test_probe_connection_error_classifications_and_no_key_leak():
    with stub_server() as server:
        endpoint = server.base_url + "/v1/systemone"
        for status_code, expected in (
            (401, "auth_failed"),
            (403, "auth_failed"),
            (402, "insufficient_balance"),
        ):
            server.reset(
                script=[{"status": status_code, "body": {"error": f"bad {SECRET}"}}]
            )
            result = probe_connection(SECRET, endpoint=endpoint, sleep=lambda _s: None)
            assert result["status"] == expected, (status_code, result)
            assert result["http_status"] == status_code
            assert SECRET not in result["message"] and SECRET not in str(result)
            assert len(server.requests) == 1

        # 429 is retried with the official 0.5/1.0s backoff, then classified.
        server.reset(script=[{"status": 429, "body": {}}] * 3)
        sleeps: list[float] = []
        result = probe_connection(SECRET, endpoint=endpoint, sleep=sleeps.append)
        assert result["status"] == "rate_limited"
        assert result["http_status"] == 429
        assert sleeps == [0.5, 1.0]
        assert len(server.requests) == 3

        # Redirects are refused (no Authorization forwarding).
        server.reset(
            script=[
                {
                    "status": 302,
                    "headers": {"Location": server.base_url + "/steal"},
                    "body": {},
                }
            ]
        )
        result = probe_connection(SECRET, endpoint=endpoint, sleep=lambda _s: None)
        assert result["status"] == "incompatible"
        assert result["http_status"] == 302
        assert "重定向" in result["message"]
        assert SECRET not in result["message"]
        assert len(server.requests) == 1


def test_probe_connection_timeout_and_incompatible_json():
    with stub_server() as server:
        endpoint = server.base_url + "/v1/systemone"
        server.reset(script=[{"sleep": 0.7, "status": 200, "body": {}}])
        started = time.monotonic()
        result = probe_connection(SECRET, endpoint=endpoint, timeout=0.15)
        elapsed = time.monotonic() - started
        assert result["status"] == "timeout", result
        assert result["http_status"] is None
        assert elapsed < 0.65
        assert len(server.requests) == 1

        bad_bodies: list[Any] = [
            "not-json",
            {"ok": True},
            {"answers": {}},
            {"answers": {"operation": {"choice": "DONE", "probabilities": {"DONE": 1.0}, "confidence": 1.0}}},
            {
                "answers": {
                    "operation": {
                        "choice": "WAIT",
                        "probabilities": {"DONE": 0.0, "BLOCKED": 1.0},
                        "confidence": 1.0,
                    }
                },
                "model": "jev-latest",
            },
            {
                "answers": {"operation": choice_answer("DONE", ["DONE", "BLOCKED"])},
                "model": 123,
            },
        ]
        for body in bad_bodies:
            server.reset(script=[{"status": 200, "body": body}])
            result = probe_connection(SECRET, endpoint=endpoint, sleep=lambda _s: None)
            assert result["status"] == "incompatible", (body, result)
            assert result["http_status"] is None
            assert SECRET not in result["message"] and SECRET not in str(result)


def test_probe_connection_missing_key_timeout_cap_and_generic_leak_guard(monkeypatch):
    with stub_server() as server:
        endpoint = server.base_url + "/v1/systemone"
        server.reset(default={"status": 500, "body": {}})
        result = probe_connection("", endpoint=endpoint)
        assert result["status"] == "error"
        assert result["http_status"] is None
        assert "缺少 API Key" in result["message"]
        assert result["latency_ms"] >= 0
        assert server.requests == []

        result = probe_connection(SECRET, endpoint="ftp://127.0.0.1/x")
        assert result["status"] == "error"
        assert SECRET not in result["message"] and SECRET not in str(result)

        captured: list[dict[str, Any]] = []

        def fake_post(url, api_key, body, timeout_s, sleep):
            captured.append({"url": url, "timeout_s": timeout_s, "body": body})
            return {
                "answers": {"operation": choice_answer("DONE", ["DONE", "BLOCKED"])},
                "model": "jev-latest",
            }

        monkeypatch.setattr(jev, "_post_json", fake_post)
        result = probe_connection(SECRET, endpoint=endpoint, timeout=99)
        assert result["status"] == "connected"
        assert captured[-1]["timeout_s"] == 10.0
        result = probe_connection(SECRET, endpoint=endpoint, timeout=0.25)
        assert result["status"] == "connected"
        assert captured[-1]["timeout_s"] == 0.25

        def bad_post(*_args, **_kwargs):
            raise RuntimeError(f"unexpected transport failure {SECRET}")

        monkeypatch.setattr(jev, "_post_json", bad_post)
        result = probe_connection(SECRET, endpoint=endpoint)
        assert result["status"] == "error"
        assert SECRET not in result["message"] and SECRET not in str(result)


# ---------------------------------------------------------------------------
# N-07: bounded response body reads
# ---------------------------------------------------------------------------


def test_jev_response_body_limit_actual_oversize_is_incompatible_without_retry(monkeypatch):
    with stub_server() as server:
        endpoint = server.base_url + "/v1/systemone"
        valid = {
            "answers": {"operation": choice_answer("DONE", ["DONE", "BLOCKED"])},
            "model": "jev-latest",
        }
        # Normal 200 stays connected with the default limit.
        server.reset(script=[{"status": 200, "body": valid}])
        result = probe_connection(SECRET, endpoint=endpoint, sleep=lambda _s: None)
        assert result["status"] == "connected", result

        monkeypatch.setattr(jev, "MAX_RESPONSE_BYTES", 1024)
        oversized = json.dumps({**valid, "pad": "x" * 4096})
        assert len(oversized.encode("utf-8")) > 1024

        server.reset(script=[{"status": 200, "body": oversized}])
        result = probe_connection(SECRET, endpoint=endpoint, sleep=lambda _s: None)
        assert result["status"] == "incompatible", result
        assert "too large" in result["message"]
        assert result["http_status"] is None
        assert SECRET not in result["message"] and SECRET not in str(result)
        assert len(server.requests) == 1  # protocol error is not retried

        selector, sleeps = selector_for(server, [{"status": 200, "body": oversized}])
        with pytest.raises(JevProtocolError) as excinfo:
            selector.select_action(make_observation(), GOAL, options=OPTIONS)
        assert excinfo.value.status == "incompatible"
        assert "too large" in str(excinfo.value)
        assert SECRET not in str(excinfo.value)
        assert excinfo.value.__cause__ is None
        assert sleeps == []
        assert len(server.requests) == 1

        # Text helper shares _post_json and must fail closed too.
        server.reset(script=[{"status": 200, "body": oversized}])
        config = JevTextConfig(
            api_key=TEXT_SECRET,
            base_url=server.base_url + "/v1",
            model="deepseek-chat",
        )
        with pytest.raises(JevProtocolError) as excinfo:
            call_text_model(config, {"goal": GOAL}, sleep=lambda _s: None)
        assert excinfo.value.status == "incompatible"
        assert "too large" in str(excinfo.value)
        assert TEXT_SECRET not in str(excinfo.value)
        assert SECRET not in str(excinfo.value)
        assert len(server.requests) == 1


def test_jev_response_body_limit_declared_content_length_and_bounded_read(monkeypatch):
    monkeypatch.setattr(jev, "MAX_RESPONSE_BYTES", 1024)
    with stub_server() as server:
        endpoint = server.base_url + "/v1/systemone"
        valid = {
            "answers": {"operation": choice_answer("DONE", ["DONE", "BLOCKED"])},
            "model": "jev-latest",
        }
        # Tiny body but a huge Content-Length header: rejected before reading.
        server.reset(
            script=[{"status": 200, "body": valid, "content_length": 10 * 1024 * 1024}]
        )
        result = probe_connection(SECRET, endpoint=endpoint, sleep=lambda _s: None)
        assert result["status"] == "incompatible", result
        assert "too large" in result["message"]
        assert SECRET not in result["message"] and SECRET not in str(result)
        assert len(server.requests) == 1

    # No Content-Length header: the stream read itself is capped at limit+1.
    class FakeResponse:
        def __init__(self, data: bytes, headers: dict[str, str] | None = None) -> None:
            self._data = data
            self.headers = headers or {}
            self.read_sizes: list[int | None] = []

        def read(self, amt: int | None = None) -> bytes:
            self.read_sizes.append(amt)
            if amt is None:
                return self._data
            return self._data[:amt]

    fake = FakeResponse(b"x" * 5000)
    with pytest.raises(JevProtocolError) as excinfo:
        jev._read_response_limited(fake)
    assert fake.read_sizes == [1025]
    assert excinfo.value.status == "incompatible"
    assert "too large" in str(excinfo.value)

    ok = FakeResponse(b"x" * 1024)
    assert jev._read_response_limited(ok) == b"x" * 1024
    assert ok.read_sizes == [1025]


# ---------------------------------------------------------------------------
# Optional real Chrome + stub Jev integration (decision -> real executor)
# ---------------------------------------------------------------------------


@requires_chrome
def test_jev_decision_executes_in_real_chrome_via_local_executor(tmp_path):
    fixture = FixtureServer().start()
    try:
        with stub_server() as stub:
            target = Target(
                name="本地交互样例",
                entry=fixture.base_url + "/motion",
                version="A",
                platform="web",
                environment="local",
                seed_scheme="none",
            )
            case = Case(
                case_id="JEV-01",
                title="Jev 适配真实执行",
                feature="测试",
                priority="P1",
                scope="must",
                user_id="U1",
                goal=GOAL,
                preconditions="测试资料就绪",
                acceptance=Acceptance(pass_when="通过", fail_when="失败", blocked_when="阻塞"),
                evidence_required=[EvidenceCheckpoint(id="check", when="最终画面")],
            )
            user = UserProfile(user_id="U1", name="测试用户", persona="谨慎", seed=None)
            executor = WebExecutor(tmp_path, target)
            session = executor.start_session(case, user)
            try:
                obs = session.observe(0)
                button = next(el for el in obs.elements if el.role == "button" and el.name == "移动点击")
                stub.reset(
                    script=[
                        {
                            "status": 200,
                            "body": jev_response(
                                "CLICK",
                                operation_ids=["CLICK", "WAIT", "DONE", "BLOCKED"],
                                target_question="click_target",
                                target_choice="1",
                                target_ids=["1"],
                            ),
                        }
                    ]
                )
                selector = JevActionSelector(
                    JevConfig(api_key=SECRET, endpoint=stub.base_url + "/v1/systemone"),
                    text_provider=lambda _ctx: "不应使用",
                )
                single = Observation(
                    step=obs.step,
                    url=obs.url,
                    title=obs.title,
                    app_state=obs.app_state,
                    text=obs.text,
                    elements=[button],
                    screenshot=obs.screenshot,
                    ts=obs.ts,
                    viewport=obs.viewport,
                )
                decision = selector.select_action(single, "点击移动点击按钮")
                assert decision.action == Action(type="click", target=button.id)
                result = session.act(decision.action, 1)
                assert result.ok, result.error
                assert "点击：移动点击" in result.observation.text
                moves = (result.meta or {}).get("moves") or []
                assert len(moves) >= 8
                assert moves[-1][:2] == pytest.approx(
                    [(result.meta or {})["hit"]["x"], (result.meta or {})["hit"]["y"]]
                )
                assert SECRET not in str(decision)
                assert SECRET.encode() not in stub.requests[0]["raw"]
            finally:
                session.close()
    finally:
        fixture.stop()


# ---------------------------------------------------------------------------
# Real TypeSafe/Jev call: gated; never pretends to have called without key
# ---------------------------------------------------------------------------


@requires_live_jev
def test_live_jev_call_when_credentials_configured():
    selector = JevActionSelector(env=os.environ)
    obs = Observation(
        step=0,
        url="http://127.0.0.1/jev-live-probe",
        title="TapJury Jev live probe",
        app_state="open",
        text="TapJury credential probe button",
        elements=[Element(id="e1", role="button", name="TapJury credential probe button")],
    )
    decision = selector.select_action(obs, "Click the probe button once.")
    assert decision.operation in {"CLICK", "WAIT", "BLOCKED"}
    assert decision.action.validate() is None
    assert SECRET not in str(decision)
