"""T-039: stable short names + roles across report.json / report.md / report.js.

非实机证据 / NOT real-device evidence: synthetic run artifacts under tmp_path
and static file checks only.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from report_fixtures import (
    ev,
    make_issue,
    make_run,
    make_verdict,
    standard_buggy_run,
    three_case_plan,
)
from tapjury.report import build_retest_report, build_run_report
from tapjury.report.identity import resolve_user_identity
from tapjury.report.render import render_markdown

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("user_id", "name", "expected"),
    [
        ("U1", "新手", ("小禾", "新手")),
        ("U2", "高频用户", ("阿迅", "高频用户")),
        ("U3", "回访者", ("小岚", "回访者")),
        ("U4", "谨慎的回访者", ("阿简", "谨慎的回访者")),
        ("U5", "容易出错", ("安安", "容易出错")),
        ("u1", "新手", ("小禾", "新手")),
        ("U2", "", ("阿迅", "")),
        ("U5", None, ("安安", "")),
        ("U1", "小禾·新手", ("小禾", "新手")),
        ("U2", "阿迅•急性子", ("阿迅", "急性子")),
        ("U3", " 阿简 · 熟练用户 ", ("阿简", "熟练用户")),
        ("U2", "小禾·新手", ("小禾", "新手")),
        ("X9", "外部访客", ("外部访客", "")),
        ("X9", "", ("X9", "")),
        ("visitor-1", "访客·试用", ("访客", "试用")),
    ],
)
def test_resolve_user_identity_brand_mapping_split_and_unknown(
    user_id: str, name: str | None, expected: tuple[str, str]
) -> None:
    assert resolve_user_identity(user_id, name) == expected


def _identity_run(tmp_path: Path, run_id: str = "r-ident") -> Path:
    """U1 split name, U2 mapped role, X9 unknown id (no role)."""
    plan = three_case_plan(version="B")
    plan["users"] = [
        {"user_id": "U1", "name": "小禾·新手", "persona": "谨慎", "seed": {"notes": []}},
        {"user_id": "U2", "name": "高频用户", "persona": "熟练", "seed": {"notes": []}},
        {"user_id": "X9", "name": "外部访客", "persona": "访客", "seed": {"notes": []}},
    ]
    cases = {c["case_id"]: c for c in plan["cases"]}
    n01 = cases["N-01"]
    n01["user_id"] = "U1"
    n02 = cases["N-02"]
    n02["user_id"] = "U2"
    n03 = cases["N-03"]
    n03["user_id"] = "X9"
    plan["cases"] = [n01, n02, n03]
    verdicts = [
        make_verdict(
            "N-01",
            user_id="U1",
            result="PASS",
            evidence=[ev("initial_state", 0, "空列表")],
        ),
        make_verdict(
            "N-02",
            user_id="U2",
            result="PASS",
            evidence=[ev("initial_state", 0, "行程 周五去西湖")],
        ),
        make_verdict(
            "N-03",
            user_id="X9",
            result="FAIL",
            evidence=[ev("initial_state", 0, "读书会 东门")],
            issue=make_issue(),
        ),
    ]
    sessions = {
        "N-01": {
            "user_id": "U1",
            "steps": [{"step": 0, "offset_s": 0.0, "text": "还没有笔记"}],
        },
        "N-02": {
            "user_id": "U2",
            "steps": [{"step": 0, "offset_s": 0.0, "text": "行程 周五去西湖"}],
        },
        "N-03": {
            "user_id": "X9",
            "steps": [{"step": 0, "offset_s": 0.0, "text": "读书会 东门"}],
        },
    }
    return make_run(
        tmp_path,
        run_id=run_id,
        plan=plan,
        verdicts=verdicts,
        sessions=sessions,
    )


def test_builder_outputs_short_name_and_role_and_keeps_user_name(tmp_path: Path) -> None:
    run_dir = _identity_run(tmp_path)
    report = build_run_report(run_dir)

    cases = {item["case_id"]: item for item in report["cases"]}
    assert cases["N-01"]["user_name"] == "小禾·新手"
    assert cases["N-01"]["user_short_name"] == "小禾"
    assert cases["N-01"]["user_role"] == "新手"
    assert cases["N-02"]["user_name"] == "高频用户"
    assert cases["N-02"]["user_short_name"] == "阿迅"
    assert cases["N-02"]["user_role"] == "高频用户"
    assert cases["N-03"]["user_name"] == "外部访客"
    assert cases["N-03"]["user_short_name"] == "外部访客"
    assert cases["N-03"]["user_role"] == ""

    sessions = {item["case_id"]: item for item in report["sessions"]}
    assert sessions["N-01"]["user_name"] == "小禾·新手"
    assert sessions["N-01"]["user_short_name"] == "小禾"
    assert sessions["N-01"]["user_role"] == "新手"
    assert sessions["N-02"]["user_short_name"] == "阿迅"
    assert sessions["N-02"]["user_role"] == "高频用户"
    assert sessions["N-03"]["user_short_name"] == "外部访客"
    assert sessions["N-03"]["user_role"] == ""

    stored = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    stored_cases = {item["case_id"]: item for item in stored["cases"]}
    assert stored_cases["N-01"]["user_short_name"] == "小禾"
    assert stored_cases["N-01"]["user_role"] == "新手"
    assert "小禾（新手，U1）" in (run_dir / "report.md").read_text(encoding="utf-8")


def test_report_markdown_identity_labels_for_cases_sessions_issues(tmp_path: Path) -> None:
    run_dir = _identity_run(tmp_path, run_id="r-ident-md")
    build_run_report(run_dir)
    md = (run_dir / "report.md").read_text(encoding="utf-8")

    section01 = md.split("## 01 优化清单", 1)[1].split("## 02", 1)[0]
    assert "关联用户：外部访客（X9）" in section01
    assert "关联任务：N-03（外部访客（X9），FAIL）" in section01

    section03 = md.split("## 03 逐项结果", 1)[1].split("## 04", 1)[0]
    assert "N-01 · 小禾（新手，U1）· PASS" in section03
    assert "N-02 · 阿迅（高频用户，U2）· PASS" in section03
    assert "N-03 · 外部访客（X9）· FAIL" in section03

    section05 = md.split("## 05 运行与证据索引", 1)[1].split("## 06", 1)[0]
    assert "- N-01 · 小禾（新手，U1） · finished" in section05
    assert "- N-02 · 阿迅（高频用户，U2） · finished" in section05
    assert "- N-03 · 外部访客（X9） · finished" in section05


def test_old_report_markdown_falls_back_to_shared_resolution() -> None:
    sample = REPO_ROOT / "samples" / "replay-demo" / "report.json"
    report = json.loads(sample.read_text(encoding="utf-8"))
    # The regenerated fixed sample records stable short names/roles, while
    # older reports without those fields still fall back to shared resolution
    # and render the same labels in markdown.
    assert report["run_id"] == "r-20261222T112158Z-97db"
    expected = {
        "N-01": ("小禾", "新手"),
        "N-02": ("阿迅", "高频用户"),
        "N-03": ("小岚", "回访者"),
    }
    cases = {case["case_id"]: case for case in report["cases"]}
    for case_id, (short_name, role) in expected.items():
        assert cases[case_id]["user_short_name"] == short_name
        assert cases[case_id]["user_role"] == role
    legacy = json.loads(json.dumps(report))
    for case in legacy["cases"]:
        case.pop("user_short_name", None)
        case.pop("user_role", None)
    md = render_markdown(legacy)
    assert "N-01 · 小禾（新手，U1）· PASS" in md
    assert "N-02 · 阿迅（高频用户，U2）· PASS" in md
    assert "N-03 · 小岚（回访者，U3）· FAIL" in md
    assert "小岚（回访者，U3）" in md


def test_retest_not_retested_cases_resolve_old_original_report_fields(tmp_path: Path) -> None:
    orig = _identity_run(tmp_path / "orig", run_id="r-ident-orig")
    build_run_report(orig)
    report_path = orig / "report.json"
    old_report = json.loads(report_path.read_text(encoding="utf-8"))
    for case in old_report["cases"]:
        case.pop("user_short_name", None)
        case.pop("user_role", None)
    for session in old_report["sessions"]:
        session.pop("user_name", None)
        session.pop("user_short_name", None)
        session.pop("user_role", None)
    report_path.write_text(
        json.dumps(old_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    new_plan = three_case_plan(version="C", plan_id="notes-local-C-ident")
    new_plan["users"] = [
        {"user_id": "X9", "name": "外部访客", "persona": "访客", "seed": {"notes": []}},
    ]
    new_plan["cases"] = [c for c in new_plan["cases"] if c["case_id"] == "N-03"]
    new_plan["cases"][0]["user_id"] = "X9"
    new = make_run(
        tmp_path / "new",
        run_id="r-ident-new",
        plan=new_plan,
        verdicts=[
            make_verdict(
                "N-03",
                user_id="X9",
                result="PASS",
                evidence=[ev("initial_state", 0, "读书会 东门")],
            )
        ],
        sessions={
            "N-03": {
                "user_id": "X9",
                "steps": [{"step": 0, "offset_s": 0.0, "text": "读书会 东门"}],
            }
        },
        retest_of={
            "run_id": "r-ident-orig",
            "case_ids": ["N-03"],
            "target_version_from": "B",
        },
    )
    report = build_retest_report(new, orig)
    not_retested = report["comparison_context"]["not_retested_cases"]
    assert [(c["case_id"], c["user_short_name"], c["user_role"]) for c in not_retested] == [
        ("N-01", "小禾", "新手"),
        ("N-02", "阿迅", "高频用户"),
    ]
    md = (new / "report.md").read_text(encoding="utf-8")
    section06 = md.split("## 06 复测历史", 1)[1]
    assert "N-01 · 小禾（新手，U1）· 原结果 PASS" in section06
    assert "N-02 · 阿迅（高频用户，U2）· 原结果 PASS" in section06


def test_report_js_embeds_identity_mapping_and_legacy_fallback() -> None:
    js = (REPO_ROOT / "web" / "report" / "report.js").read_text(encoding="utf-8")
    for token in (
        "BRAND_SHORT_NAMES",
        "小禾",
        "阿迅",
        "小岚",
        "阿简",
        "安安",
        "resolveUserIdentity",
        "user_short_name",
        "user_role",
        "user-chip-id",
        "user-chip-short",
        "user-chip-role",
    ):
        assert token in js, f"report.js missing {token}"


def test_built_report_keeps_runtime_contract_unchanged(tmp_path: Path) -> None:
    run_dir = standard_buggy_run(tmp_path, run_id="r-ident-runtime")
    report = build_run_report(run_dir)
    assert report["runtime"] == {"executor": "local-chrome"}
    assert report["cases"][0]["user_short_name"] == "小禾"
    assert report["cases"][0]["user_role"] == "新手"
