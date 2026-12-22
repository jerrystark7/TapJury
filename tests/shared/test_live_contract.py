from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from tapjury.shared.executor import ActionResult, Action, Element, Observation
from tapjury.shared.live import (
    LIVE_EVENT_TYPES,
    LIVE_SCHEMA_VERSION,
    LiveJournal,
    live_events_path,
    read_events,
)
from tapjury.shared.models import Plan, PlanError


def sample_plan_dict() -> dict:
    return {
        "schema_version": 1,
        "plan_id": "live-demo",
        "target": {
            "name": "本地笔记",
            "entry": "http://127.0.0.1:8765/",
            "version": "B",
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


def test_live_journal_append_read_and_resume(tmp_path: Path) -> None:
    journal = LiveJournal(tmp_path, "r-demo")
    first = journal.emit(
        "run_started",
        data={
            "target": {"name": "本地笔记", "entry": "http://127.0.0.1:8765/", "version": "B", "platform": "web"},
            "users": [{"user_id": "U1", "name": "新手", "color_index": 0}],
            "cases": [{"case_id": "N-01", "user_id": "U1", "user_name": "新手", "title": "创建", "priority": "P1", "scope": "must", "goal": "写一条笔记"}],
            "must_total": 1,
            "explore_total": 0,
        },
    )
    second = journal.emit("action", case_id="N-01", data={"step": 1, "type": "click", "ok": True, "hit": {"x": 10, "y": 20}})
    assert first["seq"] == 1 and second["seq"] == 2
    assert first["schema_version"] == LIVE_SCHEMA_VERSION
    assert first["type"] in LIVE_EVENT_TYPES
    # v3: millisecond-precision epoch timestamp on every live event.
    assert isinstance(first["ts_ms"], int) and first["ts_ms"] > 1_600_000_000_000
    assert isinstance(second["ts_ms"], int) and second["ts_ms"] >= first["ts_ms"]
    from tapjury.shared.paths import utc_now_ms

    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z", utc_now_ms())
    assert live_events_path(tmp_path) == tmp_path / "live" / "events.jsonl"
    journal.close()

    events = read_events(tmp_path, since=0)
    assert [event["seq"] for event in events] == [1, 2]
    assert events[1]["case_id"] == "N-01"
    assert read_events(tmp_path, since=1) == [events[1]]
    assert read_events(tmp_path, since=99) == []
    assert read_events(tmp_path / "missing", since=0) == []

    # Resume: a new journal continues the sequence.
    resumed = LiveJournal(tmp_path, "r-demo")
    third = resumed.emit("run_finished", data={"status": "completed"})
    assert third["seq"] == 3
    resumed.close()


def test_live_journal_rejects_unknown_type_and_tolerates_partial_tail(tmp_path: Path) -> None:
    journal = LiveJournal(tmp_path, "r-x")
    with pytest.raises(ValueError):
        journal.emit("thought", case_id="N-01")
    journal.emit("status", case_id="N-01", data={"state": "thinking", "label": "正在判断下一步"})
    journal.close()
    with live_events_path(tmp_path).open("a", encoding="utf-8") as fh:
        fh.write('{"seq": 2, "partial')
    events = read_events(tmp_path)
    assert len(events) == 1 and events[0]["data"]["state"] == "thinking"


def test_observation_viewport_and_action_result_meta_roundtrip() -> None:
    obs = Observation(
        step=3,
        url="http://127.0.0.1:8765/",
        title="本地笔记",
        app_state="open",
        text="已保存",
        elements=[Element(id="e1", role="button", name="保存")],
        screenshot="evidence/N-01/step-0003.png",
        viewport={"width": 1280, "height": 800},
    )
    assert Observation.from_dict(obs.to_dict()) == obs
    # Old observations without viewport still parse and serialize without the key.
    legacy = obs.to_dict()
    legacy.pop("viewport")
    parsed = Observation.from_dict(legacy)
    assert parsed.viewport is None
    assert "viewport" not in parsed.to_dict()

    result = ActionResult(
        ok=True,
        observation=obs,
        meta={
            "hit": {"x": 120.5, "y": 340.0},
            "element_box": {"x": 80, "y": 320, "width": 90, "height": 36},
        },
    )
    assert result.meta["hit"]["x"] == 120.5
    assert Action(type="click", target="e1").validate() is None


def test_allowed_origins_validation() -> None:
    data = sample_plan_dict()
    data["safety"]["allowed_origins"] = ["http://127.0.0.1:9000"]
    plan = Plan.from_json(json.dumps(data, ensure_ascii=False))
    assert plan.safety.allowed_origins == ["http://127.0.0.1:9000"]
    assert plan.to_dict()["safety"]["allowed_origins"] == ["http://127.0.0.1:9000"]
    assert "allowed_origins" not in Plan.from_json(json.dumps(sample_plan_dict())).safety.to_dict()

    for bad in [
        "example.com",
        "http://127.0.0.1:9000/path",
        "ftp://127.0.0.1",
        "http://u:p@127.0.0.1:9000",
        "http://127.0.0.1:abc",
        "http://127.0.0.1:0",
        "http://127.0.0.1:99999",
        5,
        None,
    ]:
        bad_data = sample_plan_dict()
        bad_data["safety"]["allowed_origins"] = [bad]
        with pytest.raises(PlanError):
            Plan.from_json(json.dumps(bad_data, ensure_ascii=False))

    extra_bad = sample_plan_dict()
    extra_bad["safety"]["extra_irreversible_patterns"] = [5]
    with pytest.raises(PlanError):
        Plan.from_json(json.dumps(extra_bad, ensure_ascii=False))

    remote = sample_plan_dict()
    remote["safety"]["allowed_origins"] = ["https://app.example.com"]
    with pytest.raises(PlanError):
        Plan.from_json(json.dumps(remote, ensure_ascii=False))
    remote["safety"]["allow_remote"] = True
    plan = Plan.from_json(json.dumps(remote, ensure_ascii=False))
    assert plan.safety.allowed_origins == ["https://app.example.com"]


def test_live_journal_tail_repair_since_coercion_close_and_redaction(tmp_path: Path) -> None:
    journal = LiveJournal(tmp_path, "r-repair")
    journal.emit("status", case_id="N-01", data={"state": "thinking", "label": "x"})
    journal.close()
    with live_events_path(tmp_path).open("a", encoding="utf-8") as fh:
        fh.write('{"seq": 99, "truncated": ')
    # Resuming repairs the truncated tail so the next event stays parseable.
    resumed = LiveJournal(tmp_path, "r-repair", redact_literals=["秘密"])
    event = resumed.emit(
        "status",
        case_id="N-01",
        data={"state": "thinking", "label": "路径 /Users/alice/x 与 秘密"},
    )
    assert event["seq"] == 2
    resumed.close()
    events = read_events(tmp_path)
    assert [item["seq"] for item in events] == [1, 2]
    assert "秘密" not in json.dumps(events[1], ensure_ascii=False)
    assert "/Users/alice" not in json.dumps(events[1], ensure_ascii=False)
    assert read_events(tmp_path, since="1") == [events[1]]
    assert read_events(tmp_path, since="bad") == events
    with pytest.raises(RuntimeError):
        resumed.emit("run_finished", data={"status": "completed"})
