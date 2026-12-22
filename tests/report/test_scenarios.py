"""Contract unit tests: SOUL scenarios (假成功 / 重复报告 / 部分覆盖 / 空报告 / 复测样例).

非实机证据 / NOT real-device evidence: synthetic run artifacts under tmp_path only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from report_fixtures import (
    ev,
    make_case,
    make_issue,
    make_run,
    make_verdict,
    read_json,
    snapshot_dir,
    standard_buggy_run,
    three_case_plan,
)
from tapjury.report import ReportError, build_retest_report, build_run_report


def _n03_only_plan(version: str = "B") -> dict:
    plan = three_case_plan(version=version)
    plan["cases"] = [c for c in plan["cases"] if c["case_id"] == "N-03"]
    return plan


def test_scenario_fake_success_self_report_never_becomes_pass_or_defect(
    tmp_path: Path,
) -> None:
    """Product says "已保存" and operator claims success, but reopen evidence is missing."""
    plan = _n03_only_plan()
    verdict = make_verdict(
        "N-03",
        user_id="U3",
        result="BLOCKED",
        reason="已看到保存反馈，尚未读回内容，无法确认重开结果",
        missing=["reopen_view：缺少真实关闭并重开后的观察画面"],
        operator={"finished_by": "done", "summary": "我已经保存成功并且完成了任务"},
    )
    sessions = {
        "N-03": {
            "user_id": "U3",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "读书会 周六在东门集合"},
                {
                    "step": 3,
                    "offset_s": 6.0,
                    "action": {"type": "fill", "target": "e1", "text": "周六在北门集合"},
                    "text": "读书会 周六在北门集合 已保存",
                },
            ],
        }
    }
    run_dir = make_run(
        tmp_path,
        run_id="r-fake-success",
        plan=plan,
        verdicts=[verdict],
        sessions=sessions,
    )
    report = build_run_report(run_dir)

    assert report["counts"] == {
        "must_total": 1,
        "attempted": 1,
        "conclusive": 0,
        "pass": 0,
        "fail": 0,
        "blocked": 1,
        "not_run": 0,
    }
    assert report["issues"] == []
    assert report["cases"][0]["result"] == "BLOCKED"
    assert report["needs_retest"]["blocked"][0]["case_id"] == "N-03"
    assert "reopen_view" in report["needs_retest"]["blocked"][0]["missing"][0]

    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "先修" not in md
    assert "通过 1/1" not in md
    assert "PASS 1" not in md
    assert "已验证的 0 项未发现问题。另 1 项未验证，暂时不能确认目标是否达成。" in md
    assert "判定原因：已看到保存反馈，尚未读回内容，无法确认重开结果" in md
    assert "自述：我已经保存成功并且完成了任务" in md
    assert "数据丢失" not in md


def test_scenario_fake_success_missing_verdict_with_trace_is_blocked_not_pass(
    tmp_path: Path,
) -> None:
    plan = _n03_only_plan()
    sessions = {
        "N-03": {
            "user_id": "U3",
            "finish_reason": "done",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "读书会 周六在东门集合"},
                {
                    "step": 1,
                    "offset_s": 2.0,
                    "action": {"type": "done", "summary": "已经保存成功"},
                    "text": "已保存",
                },
            ],
        }
    }
    run_dir = make_run(
        tmp_path,
        run_id="r-fake-no-verdict",
        plan=plan,
        verdicts=[],
        sessions=sessions,
    )
    report = build_run_report(run_dir)
    assert report["counts"]["pass"] == 0
    assert report["counts"]["fail"] == 0
    assert report["counts"]["blocked"] == 1
    assert report["issues"] == []
    assert report["cases"][0]["result"] == "BLOCKED"
    assert report["evidence"] == []
    assert report["needs_retest"]["blocked"][0]["case_id"] == "N-03"
    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "PASS 1" not in md
    assert "先修" not in md
    assert "已验证的 0 项未发现问题。另 1 项未验证" in md
    assert "证据：无" in md


def test_scenario_duplicate_report_generation_is_stable_and_not_double_counted(
    tmp_path: Path,
) -> None:
    run_dir = standard_buggy_run(tmp_path, run_id="r-dup", handled={"I-01": True})
    first = build_run_report(run_dir)
    files_after_first = sorted(str(p.relative_to(run_dir)) for p in run_dir.rglob("*") if p.is_file())
    md_first = (run_dir / "report.md").read_text(encoding="utf-8")
    second = build_run_report(run_dir)
    files_after_second = sorted(str(p.relative_to(run_dir)) for p in run_dir.rglob("*") if p.is_file())

    assert files_after_first == files_after_second
    assert not [p for p in run_dir.rglob("*.tmp")]
    for key in ("counts", "scope", "cases", "issues", "ux_findings", "needs_retest", "evidence", "sessions"):
        assert first[key] == second[key], key
    assert first["issues"][0]["handled"] is True is second["issues"][0]["handled"]
    assert len(second["issues"]) == 1
    assert len(second["evidence"]) == len({e["id"] for e in second["evidence"]})
    md_second = (run_dir / "report.md").read_text(encoding="utf-8")
    assert md_second == md_first
    assert md_second.count("- [x] I-01") == 1

    # Duplicate verdict records for the same case_id must not double count or duplicate evidence.
    plan = three_case_plan()
    dup_verdicts = [
        make_verdict("N-01", user_id="U1", result="PASS"),
        make_verdict("N-02", user_id="U2", result="PASS"),
        make_verdict(
            "N-03",
            user_id="U3",
            result="FAIL",
            evidence=[ev("initial_state", 0, "东门"), ev("reopen_view", 6, "仍旧")],
            issue=make_issue(),
        ),
        make_verdict(
            "N-03",
            user_id="U3",
            result="FAIL",
            evidence=[ev("initial_state", 0, "东门2"), ev("reopen_view", 6, "仍旧2")],
            issue=make_issue(),
        ),
    ]
    sessions = {
        "N-03": {
            "user_id": "U3",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "东门"},
                {"step": 6, "offset_s": 8.0, "text": "东门"},
            ],
        }
    }
    dup_run = make_run(
        tmp_path,
        run_id="r-dup-verdicts",
        plan=plan,
        verdicts=dup_verdicts,
        sessions=sessions,
    )
    dup_report = build_run_report(dup_run)
    assert dup_report["counts"]["must_total"] == 3
    assert dup_report["counts"]["pass"] == 2
    assert dup_report["counts"]["fail"] == 1
    assert len(dup_report["issues"]) == 1
    assert dup_report["issues"][0]["observation_count"] == 1
    n03_evidence = [e for e in dup_report["evidence"] if e["case_id"] == "N-03"]
    assert [e["id"] for e in n03_evidence] == ["E01", "E02"]
    assert [e["summary"] for e in n03_evidence] == ["东门2", "仍旧2"]  # latest verdict
    assert len(dup_report["cases"]) == 3


def test_scenario_partial_coverage_keeps_four_state_identity_and_copy(
    tmp_path: Path,
) -> None:
    plan = three_case_plan()
    verdicts = [
        make_verdict("N-01", user_id="U1", result="PASS"),
        make_verdict(
            "N-02",
            user_id="U2",
            result="BLOCKED",
            reason="缺少切换后的画面",
            missing=["switch_to_purchase：缺少切换后的画面"],
        ),
        make_verdict("N-03", user_id="U3", result="NOT_RUN", reason="停止时尚未开始"),
    ]
    run_dir = make_run(
        tmp_path,
        run_id="r-soul-partial",
        plan=plan,
        verdicts=verdicts,
        status="stopped",
        stop_reason="control:stop_all",
    )
    report = build_run_report(run_dir)
    counts = report["counts"]
    assert counts["pass"] + counts["fail"] + counts["blocked"] + counts["not_run"] == counts["must_total"] == 3
    assert {c["result"] for c in report["cases"]} == {"PASS", "BLOCKED", "NOT_RUN"}
    assert "PARTIAL" not in {c["result"] for c in report["cases"]}
    assert report["issues"] == []
    assert report["needs_retest"]["blocked"][0]["case_id"] == "N-02"
    assert report["needs_retest"]["not_run"][0]["case_id"] == "N-03"
    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "部分通过" not in md
    assert "已验证的 1 项未发现问题。另 2 项未验证" in md
    assert "没有确认缺陷" in md
    assert "通过 1/3" in md


def test_scenario_empty_report_and_missing_artifacts(tmp_path: Path) -> None:
    empty_dir = tmp_path / "runs" / "r-empty-dir"
    empty_dir.mkdir(parents=True)
    with pytest.raises(ReportError):
        build_run_report(empty_dir)
    assert not (empty_dir / "report.json").exists()
    assert not (empty_dir / "report.md").exists()

    # Plan with no cases at all: report still builds with explicit empty-state copy.
    plan = three_case_plan()
    plan["cases"] = []
    run_dir = make_run(tmp_path, run_id="r-empty-no-cases", plan=plan, verdicts=[])
    report = build_run_report(run_dir)
    assert report["counts"] == {
        "must_total": 0,
        "attempted": 0,
        "conclusive": 0,
        "pass": 0,
        "fail": 0,
        "blocked": 0,
        "not_run": 0,
    }
    assert report["scope"] == {"must_cases": 0, "explore_cases": 0, "explore": []}
    assert report["issues"] == [] and report["cases"] == []
    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "尚未选择必测任务。请确认至少一个可观察的目标，才能判断覆盖情况。" in md
    assert "本轮没有探索任务；没有新增候选。" in md
    assert "通过" not in md
    assert not re.search(r"通过\s*\d+\s*/\s*\d+", md)

    # Only explore cases: same no-pass-rate rule, explore listed and excluded.
    plan2 = three_case_plan()
    plan2["cases"] = [c for c in plan2["cases"] if c["scope"] == "explore"]
    run2 = make_run(tmp_path, run_id="r-empty-explore", plan=plan2, verdicts=[])
    report2 = build_run_report(run2)
    assert report2["counts"]["must_total"] == 0
    assert report2["scope"]["explore_cases"] == 1
    assert report2["scope"]["explore"][0]["selected"] is False
    md2 = (run2 / "report.md").read_text(encoding="utf-8")
    assert "通过" not in md2
    assert "E-01 · 从多条笔记中找回资料 · 本轮未选，不计入必测。没有新增候选。" in md2


def test_scenario_retest_sample_b_to_c_acceptance_shape(tmp_path: Path) -> None:
    """Acceptance sample: B has one P0 data_loss issue; C retest of N-03 only."""
    orig = standard_buggy_run(tmp_path, run_id="r-b-sample")
    orig_report = build_run_report(orig)
    assert orig_report["counts"] == {
        "must_total": 3,
        "attempted": 3,
        "conclusive": 3,
        "pass": 2,
        "fail": 1,
        "blocked": 0,
        "not_run": 0,
    }
    assert orig_report["scope"]["explore"] == [
        {"case_id": "E-01", "title": "从多条笔记中找回资料", "selected": False}
    ]
    assert len(orig_report["issues"]) == 1
    issue = orig_report["issues"][0]
    assert issue["id"] == "I-01"
    assert issue["category"] == "data_loss"
    assert issue["priority"] == "P0"
    assert issue["affected_cases"] == ["N-03"]
    assert issue["affected_users"] == ["U3"]
    assert issue["observation_count"] == 1
    assert issue["status"] == "open" and issue["retest"] is None
    n03 = next(c for c in orig_report["cases"] if c["case_id"] == "N-03")
    checkpoints = {
        e["checkpoint"] for e in orig_report["evidence"] if e["id"] in n03["evidence"]
    }
    assert {"initial_state", "save_feedback", "reopen_view"} <= checkpoints
    assert [c["case_id"] for c in orig_report["cases"] if c["result"] == "PASS"] == ["N-01", "N-02"]

    orig_snapshot = snapshot_dir(orig)

    plan_c = _n03_only_plan(version="C")
    plan_c["plan_id"] = "notes-local-B-retest"
    new = make_run(
        tmp_path,
        run_id="r-c-sample",
        plan=plan_c,
        verdicts=[
            make_verdict(
                "N-03",
                user_id="U3",
                result="PASS",
                reason="重开后读到周六在北门集合",
                evidence=[
                    ev("initial_state", 0, "原文东门"),
                    ev("save_feedback", 3, "北门与已保存"),
                    ev("reopen_view", 6, "重开后读到北门"),
                ],
            )
        ],
        sessions={
            "N-03": {
                "user_id": "U3",
                "steps": [
                    {"step": 0, "offset_s": 0.0, "text": "读书会 周六在东门集合"},
                    {
                        "step": 3,
                        "offset_s": 6.0,
                        "action": {"type": "fill", "target": "e1", "text": "周六在北门集合"},
                        "text": "读书会 周六在北门集合 已保存",
                    },
                    {
                        "step": 6,
                        "offset_s": 15.0,
                        "action": {"type": "open_app"},
                        "text": "读书会 周六在北门集合",
                    },
                ],
            }
        },
        retest_of={"run_id": "r-b-sample", "case_ids": ["N-03"], "target_version_from": "B"},
    )
    report = build_retest_report(new, orig)
    assert snapshot_dir(orig) == orig_snapshot
    assert orig_report == read_json(orig / "report.json")
    comparison = report["comparison"][0]
    assert comparison["case_id"] == "N-03"
    assert comparison["original_result"] == "FAIL"
    assert comparison["original_issue_ids"] == ["I-01"]
    assert comparison["current_result"] == "PASS"
    assert comparison["status"] == "verified_resolved"
    assert report["issues"] == []
    assert report["counts"] == {
        "must_total": 1,
        "attempted": 1,
        "conclusive": 1,
        "pass": 1,
        "fail": 0,
        "blocked": 0,
        "not_run": 0,
    }
    md = (new / "report.md").read_text(encoding="utf-8")
    assert "3/3" not in md
    assert "N-01" in md and "N-02" in md  # listed as not re-run, kept from original report
    assert "未复测项（保留原报告 r-b-sample 结果" in md
    assert "已验证解决（verified_resolved）" in md
