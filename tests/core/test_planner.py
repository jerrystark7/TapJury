"""Unit tests for tapjury.core.planner using fake executor and fake LLM.

非实机证据 / NOT real-device evidence: all tests in this module use an
in-memory fake browser session and scripted fake model replies. No real Chrome,
real product or real model endpoint is involved.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from fakes import ScriptedLLM
from tapjury.core import PlannerBlocked, PlannerError, auto_plan
from tapjury.core.planner import AUTO_USERS
from tapjury.core.llm import LLMError
from tapjury.shared.executor import Action, Element, Observation
from tapjury.shared.models import Plan


def feature(
    title: str = "创建待办并再次查看",
    *,
    priority: str = "P1",
    scope: str = "must",
    goal: str = "添加一条待办，再回来看一眼是否还在。",
    preconditions: str = "个人测试列表可写，无同名条目",
    acceptance: dict[str, str] | None = None,
    evidence: list[dict[str, str]] | None = None,
    user_index: int = 0,
) -> dict:
    return {
        "title": title,
        "priority": priority,
        "scope": scope,
        "goal": goal,
        "preconditions": preconditions,
        "acceptance": acceptance
        if acceptance is not None
        else {
            "pass_when": "再次查看时看到刚创建的条目完整内容",
            "fail_when": "重进后条目为空、截断或缺失",
            "blocked_when": "没有再次查看的画面",
        },
        "evidence": evidence
        if evidence is not None
        else [{"id": "reopen_view", "when": "再次进入同一条目看到正文"}],
        "user_index": user_index,
    }


def payload(features: list[dict] | None = None, *, target_name: str = "待办演示") -> dict:
    return {
        "target_name": target_name,
        "features": features if features is not None else [feature()],
    }


def response(features: list[dict] | None = None, *, target_name: str = "待办演示") -> str:
    return json.dumps(payload(features, target_name=target_name), ensure_ascii=False)


class FakePlannerSession:
    def __init__(self, harness: "PlannerHarness", case: Any, user: Any) -> None:
        self.harness = harness
        self.case = case
        self.user = user
        self.case_id = case.case_id
        self.observe_steps: list[int] = []
        self.act_calls: list[Action] = []
        self.closed = False

    def observe(self, step: int) -> Observation:
        self.harness.observe_calls.append(step)
        self.observe_steps.append(step)
        if self.harness.observe_error is not None:
            raise self.harness.observe_error
        return self.harness.observation

    def act(self, action: Action, step: int):
        self.act_calls.append(action)
        raise AssertionError("planner must not execute UI actions")

    def stop(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True
        self.harness.closed_sessions.append(self)


class PlannerHarness:
    """Fake executor_factory for planner unit tests."""

    def __init__(
        self,
        *,
        observation: Observation | None = None,
        factory_error: Exception | None = None,
        start_error: Exception | None = None,
        observe_error: Exception | None = None,
    ) -> None:
        self.observation = observation or Observation(
            step=0,
            url="http://127.0.0.1:8765/",
            title="待办清单",
            app_state="open",
            text=(
                "待办清单\n添加待办\n搜索\n删除\n"
                "联系 alice@example.com 路径 /Users/alice/secret "
                "密钥 sk-abcdefghijklmnop1234 Bearer abcdef123456"
            ),
            elements=[
                Element(id="e1", role="textbox", name="新待办", value=""),
                Element(id="e2", role="button", name="添加"),
                Element(id="e3", role="button", name="删除"),
            ],
            screenshot="evidence/P-01/step-0000.png",
            ts="2026-12-22T00:00:00Z",
            viewport={"width": 1280, "height": 800},
        )
        self.factory_error = factory_error
        self.start_error = start_error
        self.observe_error = observe_error
        self.factory_calls: list[tuple[Path, Any]] = []
        self.run_dirs: list[Path] = []
        self.started: list[tuple[Any, Any]] = []
        self.sessions: list[FakePlannerSession] = []
        self.closed_sessions: list[FakePlannerSession] = []
        self.observe_calls: list[int] = []
        self.plan_path_existed: list[bool] = []
        self.plan_at_start: list[dict | None] = []
        self.target = None

    def factory(self, run_dir: Path, target: Any):
        path = Path(run_dir)
        self.factory_calls.append((path, target))
        self.run_dirs.append(path)
        self.target = target
        if self.factory_error is not None:
            raise self.factory_error
        return self

    def start_session(self, case: Any, user: Any) -> FakePlannerSession:
        self.started.append((case, user))
        plan_path = self.run_dirs[-1] / "plan.json"
        exists = plan_path.is_file()
        self.plan_path_existed.append(exists)
        self.plan_at_start.append(
            json.loads(plan_path.read_text(encoding="utf-8")) if exists else None
        )
        path = self.run_dirs[-1] / "browser" / case.case_id
        path.mkdir(parents=True, exist_ok=True)
        (path / "profile-marker").write_text("fake profile", encoding="utf-8")
        if self.start_error is not None:
            raise self.start_error
        session = FakePlannerSession(self, case, user)
        self.sessions.append(session)
        return session


def assert_no_sensitive(text: str) -> None:
    for needle in (
        "alice@example.com",
        "/Users/alice",
        "sk-abcdefghijklmnop1234",
        "Bearer abcdef123456",
    ):
        assert needle not in text


def test_auto_plan_happy_path_builds_valid_plan_observe_only(tmp_path: Path) -> None:
    harness = PlannerHarness()
    llm = ScriptedLLM(
        operator=lambda info: response(
            [
                feature(user_index=0),
                feature(
                    "查看推荐排序",
                    priority="P2",
                    scope="explore",
                    goal="看看首页推荐列表。",
                    user_index=1,
                ),
                feature(
                    "编辑已有待办",
                    priority="P1",
                    scope="must",
                    goal="修改已有待办内容并再次确认。",
                    user_index=2,
                ),
            ],
            target_name="待办演示",
        )
    )
    plan = auto_plan(
        "http://127.0.0.1:8765/",
        user_count=3,
        executor_factory=harness.factory,
        llm=llm,
    )
    assert isinstance(plan, Plan)
    plan.validate()
    assert plan.target.name == "待办演示"
    assert plan.target.entry == "http://127.0.0.1:8765/"
    assert plan.target.version == "auto"
    assert plan.target.platform == "web"
    assert plan.target.seed_scheme == "none"
    assert plan.target.environment == "local"
    assert re.fullmatch(r"auto-[0-9a-f]{8}", plan.plan_id)
    assert plan.safety.environment == "local"
    assert plan.safety.allow_remote is False
    assert plan.safety.allow_irreversible is False

    assert [u.user_id for u in plan.users] == ["U1", "U2", "U3"]
    assert [u.name for u in plan.users] == [
        "小禾·新手",
        "阿迅·急性子",
        "小岚·回访者",
    ]
    assert all(u.persona for u in plan.users)

    assert [c.case_id for c in plan.cases] == ["A-01", "A-02", "A-03"]
    assert [c.scope for c in plan.cases] == ["must", "explore", "must"]
    assert [c.user_id for c in plan.cases] == ["U1", "U2", "U3"]
    assert [c.priority for c in plan.cases] == ["P1", "P2", "P1"]
    assert all(c.feature for c in plan.cases)
    assert all(c.goal and c.preconditions for c in plan.cases)
    assert all(
        c.acceptance.pass_when and c.acceptance.fail_when and c.acceptance.blocked_when
        for c in plan.cases
    )
    assert all(c.evidence_required for c in plan.cases)
    assert plan.must_cases()[0].title == "创建待办并再次查看"
    assert plan.explore_cases()[0].title == "查看推荐排序"

    # Observe-only: exactly one observe(0), no act() calls, session closed and temp cleaned.
    assert harness.observe_calls == [0]
    assert harness.sessions[0].observe_steps == [0]
    assert harness.sessions[0].act_calls == []
    assert harness.sessions[0].closed is True
    assert harness.target.platform == "web"
    assert isinstance(harness.target.name, str) and harness.target.name
    assert len(harness.run_dirs) == 1
    assert harness.run_dirs[0].name.startswith("tapjury-plan-")
    assert not harness.run_dirs[0].exists()

    # Prompt contains redacted visible page, schema rules, users and no raw secrets.
    calls = llm.operator_calls()
    assert len(calls) == 1
    prompt = calls[0].full_text
    assert_no_sensitive(prompt)
    assert "[redacted-email]" in prompt
    assert "[redacted-secret]" in prompt
    assert "待办清单" in prompt
    assert "- e2 | button | 添加" in prompt
    assert "scope \"must\"" in prompt and "scope \"explore\"" in prompt
    assert "include 关键词" in prompt and "exclude 关键词" in prompt
    assert "user_index" in prompt
    assert "- 0: U1 小禾·新手" in prompt
    assert "不得规划真实支付" in prompt


def test_auto_plan_writes_observe_plan_json_with_allow_remote_true(
    tmp_path: Path,
) -> None:
    """非实机证据：假 executor_factory/假模型验证观察目录 plan.json 写入。"""
    harness = PlannerHarness()
    llm = ScriptedLLM(operator=lambda info: response([feature()]))
    plan = auto_plan(
        "https://example.com/app",
        allow_remote=True,
        executor_factory=harness.factory,
        llm=llm,
    )
    assert harness.plan_path_existed == [True]
    assert harness.plan_at_start == [
        {
            "schema_version": 1,
            "safety": {"allow_remote": True, "allowed_origins": []},
        }
    ]
    assert plan.safety.allow_remote is True
    assert not harness.run_dirs[0].exists()


def test_auto_plan_writes_observe_plan_json_with_allow_remote_false(
    tmp_path: Path,
) -> None:
    """非实机证据：假 executor_factory/假模型验证 allow_remote=false。"""
    harness = PlannerHarness()
    llm = ScriptedLLM(operator=lambda info: response([feature()]))
    plan = auto_plan(
        "http://127.0.0.1:8765/",
        executor_factory=harness.factory,
        llm=llm,
    )
    assert harness.plan_path_existed == [True]
    assert harness.plan_at_start == [
        {
            "schema_version": 1,
            "safety": {"allow_remote": False, "allowed_origins": []},
        }
    ]
    assert plan.safety.allow_remote is False
    assert not harness.run_dirs[0].exists()


@pytest.mark.parametrize("user_count", [1, 2, 3, 4, 5])
def test_auto_plan_user_count_identity_prefix(tmp_path: Path, user_count: int) -> None:
    harness = PlannerHarness()
    llm = ScriptedLLM(operator=lambda info: response([feature(user_index=0)]))
    plan = auto_plan(
        "http://127.0.0.1:8765/",
        user_count=user_count,
        executor_factory=harness.factory,
        llm=llm,
    )
    assert len(plan.users) == user_count
    assert [u.user_id for u in plan.users] == [u.user_id for u in AUTO_USERS[:user_count]]
    assert [u.name for u in plan.users] == [u.name for u in AUTO_USERS[:user_count]]
    plan.validate()


@pytest.mark.parametrize("bad_count", [-1, 0, 6, True, "3", 2.5, None])
def test_auto_plan_rejects_user_count_outside_1_to_5(bad_count) -> None:
    harness = PlannerHarness()
    llm = ScriptedLLM(operator=lambda info: response([feature()]))
    with pytest.raises(PlannerError):
        auto_plan(
            "http://127.0.0.1:8765/",
            user_count=bad_count,
            executor_factory=harness.factory,
            llm=llm,
        )
    assert harness.factory_calls == []
    assert not llm.calls


@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        "ftp://127.0.0.1:8765/",
        "javascript:alert(1)",
        "http://",
        "not a url",
        None,
    ],
)
def test_auto_plan_rejects_invalid_url(url) -> None:
    harness = PlannerHarness()
    llm = ScriptedLLM(operator=lambda info: response([feature()]))
    with pytest.raises(PlannerError):
        auto_plan(url, executor_factory=harness.factory, llm=llm)
    assert harness.factory_calls == []
    assert not llm.calls


def test_auto_plan_rejects_remote_url_unless_allow_remote() -> None:
    harness = PlannerHarness()
    llm = ScriptedLLM(operator=lambda info: response([feature()]))
    with pytest.raises(PlannerError, match="allow_remote"):
        auto_plan(
            "https://example.com/app",
            executor_factory=harness.factory,
            llm=llm,
        )
    assert harness.factory_calls == []
    assert not llm.calls

    plan = auto_plan(
        "https://example.com/app",
        allow_remote=True,
        executor_factory=harness.factory,
        llm=llm,
    )
    assert plan.target.entry == "https://example.com/app"
    assert plan.safety.allow_remote is True
    plan.validate()


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8765/",
        "http://127.0.0.1:8765/",
        "http://[::1]:8765/",
    ],
)
def test_auto_plan_accepts_loopback_hosts(url: str) -> None:
    harness = PlannerHarness(
        observation=Observation(
            step=0,
            url=url,
            title="本地页面",
            app_state="open",
            text="示例页面",
            elements=[Element(id="e1", role="button", name="保存")],
            screenshot="evidence/P-01/step-0000.png",
            ts="2026-12-22T00:00:00Z",
        )
    )
    llm = ScriptedLLM(operator=lambda info: response([feature()], target_name=""))
    plan = auto_plan(url, executor_factory=harness.factory, llm=llm)
    assert plan.target.entry == url
    assert plan.target.name == "本地页面"  # falls back to observed page title
    plan.validate()


def test_auto_plan_include_exclude_filters_features_and_prompt() -> None:
    harness = PlannerHarness()
    features = [
        feature("导出报表", priority="P1", scope="must", user_index=0),
        feature("删除账户", priority="P0", scope="must", user_index=1),
        feature("查看列表", priority="P2", scope="explore", user_index=0),
        feature("导入数据", priority="P1", scope="must", user_index=1),
    ]
    llm = ScriptedLLM(operator=lambda info: response(features))
    plan = auto_plan(
        "http://127.0.0.1:8765/",
        include=["导出"],
        exclude=["删除"],
        executor_factory=harness.factory,
        llm=llm,
    )
    titles = [c.title for c in plan.cases]
    assert "删除账户" not in titles
    assert "导出报表" in titles
    assert titles == ["导出报表", "查看列表", "导入数据"]
    assert [c.case_id for c in plan.cases] == ["A-01", "A-02", "A-03"]
    prompt = llm.operator_calls()[0].full_text
    assert "导出" in prompt and "删除" in prompt


def test_auto_plan_include_missing_retries_once_with_feedback() -> None:
    harness = PlannerHarness()
    replies = [
        response([feature("查看列表", priority="P2", scope="explore")]),
        response([feature("导出报表", priority="P1", scope="must")]),
    ]
    llm = ScriptedLLM(operator=lambda info: replies[info.index - 1])
    plan = auto_plan(
        "http://127.0.0.1:8765/",
        include=["导出"],
        executor_factory=harness.factory,
        llm=llm,
    )
    assert len(llm.operator_calls()) == 2
    assert "未纳入 include 关键词" in llm.operator_calls()[1].content
    assert [c.title for c in plan.cases] == ["导出报表"]


def test_auto_plan_validation_failure_retries_once_then_succeeds() -> None:
    harness = PlannerHarness()
    invalid_feature = feature()
    invalid_feature["acceptance"] = {"pass_when": "", "fail_when": "", "blocked_when": ""}
    invalid_feature["evidence"] = []
    replies = [
        response([invalid_feature]),
        response([feature()]),
    ]
    llm = ScriptedLLM(operator=lambda info: replies[info.index - 1])
    plan = auto_plan(
        "http://127.0.0.1:8765/",
        executor_factory=harness.factory,
        llm=llm,
    )
    assert len(llm.operator_calls()) == 2
    assert "上一次输出未通过校验" in llm.operator_calls()[1].content
    assert "acceptance.pass_when" in llm.operator_calls()[1].content
    assert plan.cases[0].acceptance.pass_when
    plan.validate()


def test_auto_plan_malformed_json_retries_once_then_succeeds() -> None:
    harness = PlannerHarness()
    replies = ["not json {", response([feature()])]
    llm = ScriptedLLM(operator=lambda info: replies[info.index - 1])
    plan = auto_plan(
        "http://127.0.0.1:8765/",
        executor_factory=harness.factory,
        llm=llm,
    )
    assert len(llm.operator_calls()) == 2
    assert "JSON" in llm.operator_calls()[1].content
    plan.validate()


def test_auto_plan_validation_failure_twice_raises_planner_error() -> None:
    harness = PlannerHarness()
    all_explore = response(
        [feature("只能探索", priority="P2", scope="explore")]
    )
    llm = ScriptedLLM(operator=lambda info: all_explore)
    with pytest.raises(PlannerError, match="自动规划失败") as excinfo:
        auto_plan(
            "http://127.0.0.1:8765/",
            executor_factory=harness.factory,
            llm=llm,
        )
    assert len(llm.operator_calls()) == 2
    assert "must case" in str(excinfo.value)
    assert harness.sessions[0].closed is True
    assert not harness.run_dirs[0].exists()


def test_auto_plan_model_unavailable_raises_blocked_without_browser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = PlannerHarness()
    llm = ScriptedLLM(
        available=False,
        missing=["TAPJURY_LLM_BASE_URL/ANTHROPIC_BASE_URL"],
    )
    with pytest.raises(PlannerBlocked) as excinfo:
        auto_plan(
            "http://127.0.0.1:8765/",
            executor_factory=harness.factory,
            llm=llm,
        )
    assert "模型不可用" in str(excinfo.value)
    assert harness.factory_calls == []


def test_auto_plan_llm_request_error_is_blocked_and_redacted() -> None:
    harness = PlannerHarness()

    class FailingLLM:
        available = True

        def complete(self, system, messages, *, max_tokens=1024):
            raise LLMError(
                "upstream down alice@example.com /Users/alice "
                "sk-abcdefghijklmnop1234"
            )

    with pytest.raises(PlannerBlocked) as excinfo:
        auto_plan(
            "http://127.0.0.1:8765/",
            executor_factory=harness.factory,
            llm=FailingLLM(),
        )
    message = str(excinfo.value)
    assert "模型不可用" in message
    assert_no_sensitive(message)
    assert "[redacted-email]" in message
    assert "[redacted-secret]" in message
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__context__ is None
    assert harness.sessions[0].closed is True
    assert not harness.run_dirs[0].exists()


def test_auto_plan_browser_unavailable_and_temp_cleanup() -> None:
    # Factory fails before a session exists.
    factory_error = RuntimeError(
        "chrome missing alice@example.com /Users/alice/secret"
    )
    harness = PlannerHarness(factory_error=factory_error)
    llm = ScriptedLLM(operator=lambda info: response([feature()]))
    with pytest.raises(PlannerBlocked) as excinfo:
        auto_plan(
            "http://127.0.0.1:8765/",
            executor_factory=harness.factory,
            llm=llm,
        )
    message = str(excinfo.value)
    assert "浏览器不可用" in message
    assert_no_sensitive(message)
    assert "[redacted-email]" in message
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__context__ is None
    assert len(harness.run_dirs) == 1
    assert not harness.run_dirs[0].exists()
    assert not llm.calls

    # start_session fails after creating profile files.
    harness2 = PlannerHarness(start_error=RuntimeError("cannot launch browser"))
    with pytest.raises(PlannerBlocked) as excinfo2:
        auto_plan(
            "http://127.0.0.1:8765/",
            executor_factory=harness2.factory,
            llm=ScriptedLLM(operator=lambda info: response([feature()])),
        )
    assert "浏览器不可用" in str(excinfo2.value)
    assert not harness2.run_dirs[0].exists()

    # observe(0) fails: session is still closed and temp profile removed.
    harness3 = PlannerHarness(observe_error=RuntimeError("page crashed"))
    with pytest.raises(PlannerBlocked) as excinfo3:
        auto_plan(
            "http://127.0.0.1:8765/",
            executor_factory=harness3.factory,
            llm=ScriptedLLM(operator=lambda info: response([feature()])),
        )
    assert "浏览器不可用" in str(excinfo3.value)
    assert harness3.observe_calls == [0]
    assert harness3.sessions[0].closed is True
    assert not harness3.run_dirs[0].exists()


@pytest.mark.parametrize(
    ("include", "exclude"),
    [
        ("导出", None),
        (None, "删除"),
        ([1], None),
        ([], ""),
    ],
)
def test_auto_plan_rejects_invalid_include_exclude(include, exclude) -> None:
    harness = PlannerHarness()
    llm = ScriptedLLM(operator=lambda info: response([feature()]))
    with pytest.raises(PlannerError):
        auto_plan(
            "http://127.0.0.1:8765/",
            include=include,
            exclude=exclude,
            executor_factory=harness.factory,
            llm=llm,
        )
    assert harness.factory_calls == []
    assert not llm.calls


def test_auto_plan_require_public_ips_propagates_to_observe_plan_and_safety(
    tmp_path: Path,
) -> None:
    """V-03/V-05：require_public_ips 写入观察临时 plan.json 与产出的 Plan.safety。"""
    harness = PlannerHarness()
    llm = ScriptedLLM(operator=lambda info: response([feature()]))
    plan = auto_plan(
        "https://example.com/app",
        allow_remote=True,
        require_public_ips=True,
        executor_factory=harness.factory,
        llm=llm,
    )
    assert harness.plan_path_existed == [True]
    assert harness.plan_at_start == [
        {
            "schema_version": 1,
            "safety": {
                "allow_remote": True,
                "allowed_origins": [],
                "require_public_ips": True,
            },
        }
    ]
    assert plan.safety.allow_remote is True
    assert plan.safety.require_public_ips is True
    assert plan.to_dict()["safety"]["require_public_ips"] is True
    plan.validate()


def test_auto_plan_require_public_ips_requires_allow_remote(tmp_path: Path) -> None:
    """V-03：require_public_ips=true 但 allow_remote=false 由 Plan.validate 拒绝。"""
    harness = PlannerHarness()
    llm = ScriptedLLM(operator=lambda info: response([feature()]))
    with pytest.raises(PlannerError, match="require_public_ips"):
        auto_plan(
            "http://127.0.0.1:8765/",
            allow_remote=False,
            require_public_ips=True,
            executor_factory=harness.factory,
            llm=llm,
        )
    assert harness.plan_at_start[0]["safety"]["require_public_ips"] is True


def test_auto_plan_accepts_deepseek_wrapper_model_config(tmp_path: Path) -> None:
    """兼容服务端/CLI 传入 {deepseek, jev} 包装映射的规划调用。"""
    harness = PlannerHarness()
    llm = ScriptedLLM(operator=lambda info: response([feature()]))
    plan = auto_plan(
        "http://127.0.0.1:8765/",
        executor_factory=harness.factory,
        llm=llm,
        model_config={
            "deepseek": {
                "provider": "deepseek",
                "model": "deepseek-chat",
                "api_key": "sk-test-planner-wrapper-000000000001",
            },
            "jev": {"provider": "jev", "api_key": "sk-test-jevent-placeholder"},
        },
    )
    assert isinstance(plan, Plan)
    assert plan.safety.require_public_ips is False
