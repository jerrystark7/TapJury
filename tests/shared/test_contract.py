from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from tapjury import __version__
from tapjury.shared.executor import Action, Element, Observation
from tapjury.shared.models import Plan, PlanError, Result, SCHEMA_VERSION
from tapjury.shared.paths import RunPaths, is_safe_run_id, new_run_id, utc_now
from tapjury.shared.redact import redact_obj, redact_text
from tapjury.shared.safety import (
    DEFAULT_IRREVERSIBLE_PATTERNS,
    SAFETY_BLOCKED_PREFIX,
    match_irreversible,
)


def sample_plan_dict() -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "plan_id": "notes-demo",
        "target": {
            "name": "本地笔记",
            "entry": "http://127.0.0.1:8765/",
            "version": "A",
            "platform": "web",
            "environment": "local",
            "seed_scheme": "url-query-b64json",
        },
        "users": [
            {"user_id": "U1", "name": "新手", "persona": "谨慎，先读提示"},
            {"user_id": "U3", "name": "回访者", "persona": "信任保存反馈", "seed": {"notes": []}},
        ],
        "cases": [
            {
                "case_id": "N-01",
                "title": "创建中文笔记",
                "feature": "保存与再次阅读",
                "priority": "P1",
                "scope": "must",
                "user_id": "U1",
                "goal": "留一条中文笔记，再回来读读你写的清单。",
                "preconditions": "个人测试空间可写",
                "acceptance": {
                    "pass_when": "再次进入同一条，标题与正文可读",
                    "fail_when": "正文被截断、乱码或为空",
                    "blocked_when": "没有再次阅读的画面",
                },
                "evidence_required": [{"id": "reread_view", "when": "再次进入同一条笔记的正文画面"}],
            },
            {
                "case_id": "E-01",
                "title": "查找笔记",
                "feature": "查找",
                "priority": "P2",
                "scope": "explore",
                "user_id": "U3",
                "goal": "找出提到蓝伞的那份记录。",
                "preconditions": "三份测试资料中仅一份含蓝伞",
                "acceptance": {
                    "pass_when": "找到并读到地点",
                    "fail_when": "明确无结果而资料可见匹配",
                    "blocked_when": "查找入口未确认",
                },
                "evidence_required": [{"id": "found_view", "when": "找到含蓝伞记录的画面"}],
            },
        ],
        "safety": {"environment": "local", "allow_irreversible": False, "redact": []},
    }


def make_plan(overrides: dict | None = None) -> Plan:
    data = sample_plan_dict()
    data.update(overrides or {})
    return Plan.from_json(json.dumps(data, ensure_ascii=False))


def test_valid_plan_loads_and_roundtrips(tmp_path: Path) -> None:
    plan = make_plan()
    assert len(plan.must_cases()) == 1
    assert len(plan.explore_cases()) == 1
    assert plan.case("N-01").user_id == "U1"
    path = tmp_path / "plan.json"
    plan.dump(path)
    again = Plan.load(path)
    assert again.to_dict() == plan.to_dict()


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (lambda d: d["target"].update(entry="https://example.com/"), "not local"),
        (lambda d: d["safety"].update(allow_irreversible=True), "irreversible"),
        (lambda d: d["cases"].pop(0), "must case"),
        (lambda d: d["cases"].append(dict(d["cases"][0])), "duplicate case_id"),
        (lambda d: d["cases"][0].update(user_id="U9"), "not defined"),
        (lambda d: d["cases"][0]["acceptance"].update(fail_when=""), "acceptance.fail_when"),
        (lambda d: d["cases"][0].update(evidence_required=[]), "evidence_required"),
        (lambda d: (d["target"].update(seed_scheme="none"), d["users"][0].update(seed={"notes": []})), "seed_scheme"),
        (lambda d: d["target"].update(platform="watch"), "target.platform"),
        (lambda d: d.update(schema_version=2), "schema_version"),
    ],
)
def test_invalid_plans_are_rejected(mutate, needle: str) -> None:
    data = sample_plan_dict()
    mutate(data)
    with pytest.raises(PlanError) as excinfo:
        Plan.from_json(json.dumps(data, ensure_ascii=False))
    assert needle in str(excinfo.value)


def test_bad_json_is_plan_error() -> None:
    with pytest.raises(PlanError):
        Plan.from_json("{not json")


def test_observation_and_action_roundtrip() -> None:
    obs = Observation(
        step=2,
        url="http://127.0.0.1:8765/",
        title="笔记",
        app_state="open",
        text="出门清单",
        elements=[Element(id="e1", role="button", name="保存")],
        screenshot="evidence/N-01/step-0002.png",
        ts="2026-12-22T00:00:00Z",
    )
    assert Observation.from_dict(obs.to_dict()) == obs

    action = Action(type="fill", target="e1", text="带钥匙、雨伞和水杯")
    assert action.validate() is None
    assert Action.from_dict(action.to_dict()) == action
    assert Action(type="click").validate() is not None
    assert Action(type="fill", target="e1").validate() is not None
    assert Action(type="blocked").validate() is not None
    assert Action(type="dance").validate() is not None
    assert set(Result.__members__) == {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}


def test_run_paths_layout(tmp_path: Path) -> None:
    paths = RunPaths(tmp_path / "runs" / "r-x")
    assert paths.screenshot_rel("N-03", 4) == "evidence/N-03/step-0004.png"
    assert paths.trace_path("N-03") == paths.run_dir / "sessions" / "N-03" / "trace.jsonl"
    assert paths.browser_profile_dir("N-03") == paths.run_dir / "browser" / "N-03"
    assert re.fullmatch(r"r-\d{8}T\d{6}Z-[0-9a-f]{4}", new_run_id())
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", utc_now())


def test_redaction_defaults_and_literals() -> None:
    text = "路径 /Users/alice/project 邮箱 a.b@example.com 密钥 sk-abcdefghijklmnop1234 Bearer abc.def.ghi 机密"
    out = redact_text(text, extra_literals=["机密"])
    assert "/Users/alice" not in out
    assert "a.b@example.com" not in out
    assert "sk-abcdefghijklmnop1234" not in out
    assert "abc.def.ghi" not in out
    assert "机密" not in out
    assert "带钥匙、雨伞和水杯" == redact_text("带钥匙、雨伞和水杯")
    nested = redact_obj({"text": "a.b@example.com", "items": ["/home/bob/x"]})
    assert nested == {"text": "[redacted-email]", "items": ["~/x"]}


def test_version_is_exposed() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("case_id", "../escape"),
        ("case_id", "a/b"),
        ("case_id", "a..b"),
        ("case_id", "has space"),
        ("case_id", ".hidden"),
        ("case_id", ""),
    ],
)
def test_unsafe_case_ids_are_rejected(field: str, bad: str) -> None:
    data = sample_plan_dict()
    data["cases"][0][field] = bad
    with pytest.raises(PlanError):
        Plan.from_json(json.dumps(data, ensure_ascii=False))


@pytest.mark.parametrize("bad", ["../U1", "U/1", "U 1", "U..1", ""])
def test_unsafe_user_ids_are_rejected(bad: str) -> None:
    data = sample_plan_dict()
    data["users"][0]["user_id"] = bad
    with pytest.raises(PlanError):
        Plan.from_json(json.dumps(data, ensure_ascii=False))


def test_unsafe_checkpoint_ids_are_rejected() -> None:
    data = sample_plan_dict()
    data["cases"][0]["evidence_required"][0]["id"] = "../cp"
    with pytest.raises(PlanError):
        Plan.from_json(json.dumps(data, ensure_ascii=False))


def test_extra_irreversible_patterns_roundtrip_and_validation() -> None:
    data = sample_plan_dict()
    data["safety"]["extra_irreversible_patterns"] = ["清退余额"]
    plan = Plan.from_json(json.dumps(data, ensure_ascii=False))
    assert plan.safety.extra_irreversible_patterns == ["清退余额"]
    assert plan.to_dict()["safety"]["extra_irreversible_patterns"] == ["清退余额"]
    assert "extra_irreversible_patterns" not in make_plan().safety.to_dict()
    data["safety"]["extra_irreversible_patterns"] = ["  "]
    with pytest.raises(PlanError):
        Plan.from_json(json.dumps(data, ensure_ascii=False))


def test_run_id_validation() -> None:
    assert is_safe_run_id(new_run_id())
    assert is_safe_run_id("smoke-3_a.b")
    for bad in ["", "..", "../x", "/abs/path", "a/b", "a\\b", ".hidden", "has space", None, 7]:
        assert not is_safe_run_id(bad)


def test_irreversible_patterns() -> None:
    assert SAFETY_BLOCKED_PREFIX == "safety-blocked:"
    assert match_irreversible("立即支付") == "支付"
    assert match_irreversible("永久删除笔记") == "删除"
    assert match_irreversible("Publish site") == "publish"
    assert match_irreversible("Send Email") == "send email"
    assert match_irreversible("确认订单") == "确认订单"
    assert match_irreversible("发送给好友") == "发送"
    assert match_irreversible("续费会员") == "续费"
    assert match_irreversible("Clear all") == "clear"
    assert match_irreversible("确认删除") == "删除"
    assert match_irreversible("保存", "新建笔记", "搜索笔记", "标题", "正文", "周末去杭州") is None
    assert match_irreversible("确认保存") is None
    assert match_irreversible("清退余额") is None
    assert match_irreversible("清退余额", extra_patterns=["清退余额"]) == "清退余额"
    assert "支付" in DEFAULT_IRREVERSIBLE_PATTERNS
