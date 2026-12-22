"""Contract unit tests: retest comparison (contracts §10) and original-run immutability.

非实机证据 / NOT real-device evidence: synthetic run artifacts under tmp_path only.
"""
from __future__ import annotations

import json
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


def retest_plan(version: str = "C", case_ids: tuple[str, ...] = ("N-03",)) -> dict:
    plan = three_case_plan(version=version, plan_id=f"notes-local-{version}-retest")
    plan["cases"] = [c for c in plan["cases"] if c["case_id"] in case_ids]
    return plan


def pass_n03_sessions() -> dict:
    return {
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
    }


def pass_n03_verdict() -> dict:
    return make_verdict(
        "N-03",
        user_id="U3",
        result="PASS",
        reason="重开后读到周六在北门集合",
        evidence=[
            ev("initial_state", 0, "《读书会》原文“周六在东门集合”"),
            ev("save_feedback", 3, "界面显示“周六在北门集合”与“已保存”"),
            ev("reopen_view", 6, "关闭重开后读到“周六在北门集合”"),
        ],
    )


def test_retest_sample_verified_resolved_and_original_untouched(tmp_path: Path) -> None:
    orig = standard_buggy_run(tmp_path, run_id="r-b")
    orig_report = build_run_report(orig)
    before = snapshot_dir(orig)
    orig_md_before = (orig / "report.md").read_bytes()

    new = make_run(
        tmp_path,
        run_id="r-c",
        plan=retest_plan("C", ("N-03",)),
        verdicts=[pass_n03_verdict()],
        sessions=pass_n03_sessions(),
        retest_of={
            "run_id": "r-b",
            "case_ids": ["N-03"],
            "target_version_from": "B",
        },
    )
    report = build_retest_report(str(new), str(orig))

    # Original run is byte-for-byte unchanged (report.json/report.md included).
    assert snapshot_dir(orig) == before
    assert (orig / "report.md").read_bytes() == orig_md_before
    assert not list(orig.glob(".*.tmp"))

    assert report["retest_of"] == {
        "run_id": "r-b",
        "case_ids": ["N-03"],
        "target_version_from": "B",
    }
    assert report["product"]["version"] == "C"
    assert report["counts"]["must_total"] == 1
    assert report["counts"]["pass"] == 1
    assert report["counts"]["fail"] == 0
    assert report["issues"] == []
    assert report["needs_retest"] == {"blocked": [], "not_run": []}

    comparison = report["comparison"]
    assert len(comparison) == 1
    item = comparison[0]
    orig_case = next(c for c in orig_report["cases"] if c["case_id"] == "N-03")
    assert item == {
        "case_id": "N-03",
        "original_run_id": "r-b",
        "original_result": "FAIL",
        "original_issue_ids": ["I-01"],
        "current_result": "PASS",
        "status": "verified_resolved",
        "evidence_before": orig_case["evidence"],
        "evidence_after": report["cases"][0]["evidence"],
        "note": "本任务本次通过；本问题已验证解决。",
    }
    assert item["evidence_before"] == ["E08", "E09", "E10"]  # original report ids
    assert item["evidence_after"] == ["E01", "E02", "E03"]  # new report ids

    context = report["comparison_context"]
    assert context["original_run_id"] == "r-b"
    assert context["original_report_id"] == "rep-r-b"
    assert context["target_version_from"] == "B"
    assert context["target_version_to"] == "C"
    assert context["resolved_issue_ids"] == ["I-01"]
    assert context["still_failing_issue_ids"] == []
    assert context["unverified_issue_ids"] == []
    assert context["new_issue_ids"] == []
    assert [c["case_id"] for c in context["not_retested_cases"]] == ["N-01", "N-02"]
    assert [c["result"] for c in context["not_retested_cases"]] == ["PASS", "PASS"]

    md = (new / "report.md").read_text(encoding="utf-8")
    section06 = md.split("## 06 复测历史", 1)[1]
    assert "### 复测对比" in section06
    assert "原运行：r-b · 原版本：B · 本轮版本：C · 复测任务：N-03" in section06
    assert "| N-03 | FAIL | PASS | 已验证解决（verified_resolved） |" in section06
    assert "r-b：E08、E09、E10" in section06
    assert "r-c：E01、E02、E03" in section06
    assert "已验证解决（issues fixed）：N-03" in section06
    assert "仍失败（still failing）：无" in section06
    assert "新增问题（new）：无" in section06
    assert "修复效果未确认（unverified，保留前次失败）：无" in section06
    assert "未复测项（保留原报告 r-b 结果，本轮未重跑，不宣称新版本已通过）：" in section06
    assert "N-01 · 小禾（新手，U1）· 原结果 PASS" in section06
    assert "N-02 · 阿迅（高频用户，U2）· 原结果 PASS" in section06
    assert "本轮仅复测 1 项：N-03。" in section06
    assert "3/3" not in md  # never claims the full B plan passed on C


def test_retest_partial_related_cases_note_verified_1_of_2(tmp_path: Path) -> None:
    plan = three_case_plan(version="B")
    n04 = make_case(
        "N-04",
        user_id="U4",
        priority="P0",
        title="另一用户重开后也读回旧地点",
        feature="修改后关闭并重开应用",
        checkpoints=[{"id": "initial_state", "when": "初始"}, {"id": "reopen_view", "when": "重开"}],
    )
    n03_case = next(c for c in plan["cases"] if c["case_id"] == "N-03")
    plan["cases"] = [n03_case, n04]
    issue = make_issue()
    verdicts = [
        make_verdict(
            "N-03",
            user_id="U3",
            result="FAIL",
            evidence=[ev("initial_state", 0, "东门"), ev("reopen_view", 6, "重开仍旧")],
            issue=dict(issue),
        ),
        make_verdict(
            "N-04",
            user_id="U4",
            result="FAIL",
            evidence=[ev("initial_state", 0, "东门4"), ev("reopen_view", 4, "重开仍旧4")],
            issue=dict(issue),
        ),
    ]
    sessions = {
        "N-03": {
            "user_id": "U3",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "读书会 东门"},
                {"step": 6, "offset_s": 10.0, "text": "读书会 东门"},
            ],
        },
        "N-04": {
            "user_id": "U4",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "其他笔记 东门"},
                {"step": 4, "offset_s": 8.0, "text": "其他笔记 东门"},
            ],
        },
    }
    orig = make_run(tmp_path, run_id="r-orig-multi", plan=plan, verdicts=verdicts, sessions=sessions)
    orig_report = build_run_report(orig)
    assert orig_report["issues"][0]["affected_cases"] == ["N-03", "N-04"]
    before = snapshot_dir(orig)

    new = make_run(
        tmp_path,
        run_id="r-retest-partial",
        plan=retest_plan("C", ("N-03",)),
        verdicts=[pass_n03_verdict()],
        sessions=pass_n03_sessions(),
        retest_of={"run_id": "r-orig-multi", "case_ids": ["N-03"], "target_version_from": "B"},
    )
    report = build_retest_report(new, orig)
    assert snapshot_dir(orig) == before

    item = report["comparison"][0]
    assert item["case_id"] == "N-03"
    assert item["status"] == "verified_resolved"
    assert item["original_issue_ids"] == ["I-01"]
    assert "已验证 1/2，另 1 项仍待复测" in item["note"]
    assert "本问题已验证解决" not in item["note"]
    # evidence_before only this case's ids from the original issue (E01/E02 on N-03).
    assert item["evidence_before"] == ["E01", "E02"]
    assert item["evidence_after"] == ["E01", "E02", "E03"]

    context = report["comparison_context"]
    assert context["resolved_issue_ids"] == []  # issue not fully resolved: N-04 not retested
    assert context["not_retested_cases"] == [
        {
            "case_id": "N-04",
            "title": "另一用户重开后也读回旧地点",
            "user_id": "U4",
            "user_name": "谨慎的回访者",
            "user_short_name": "阿简",
            "user_role": "谨慎的回访者",
            "result": "FAIL",
            "issue_ids": ["I-01"],
        }
    ]
    md = (new / "report.md").read_text(encoding="utf-8")
    section06 = md.split("## 06 复测历史", 1)[1]
    assert "已验证 1/2，另 1 项仍待复测" in section06
    assert "已验证解决（issues fixed）：无" in section06
    assert "已验证改善（本任务通过，关联问题仍待其余任务复测）：N-03" in section06
    assert "N-04 · 阿简（谨慎的回访者，U4）· 原结果 FAIL · 原问题 I-01" in section06


def test_retest_still_failing_creates_new_issue_with_retest_record(tmp_path: Path) -> None:
    orig = standard_buggy_run(tmp_path, run_id="r-b-still")
    before = snapshot_dir(orig)  # note: no report.json/report.md yet
    verdict = make_verdict(
        "N-03",
        user_id="U3",
        result="FAIL",
        reason="重开后仍为周六在东门集合",
        evidence=[
            ev("initial_state", 0, "原文东门"),
            ev("save_feedback", 3, "界面显示北门与已保存"),
            ev("reopen_view", 6, "重开后仍为东门"),
        ],
        issue=make_issue(title="重开后仍显示旧地点（复测）"),
    )
    new = make_run(
        tmp_path,
        run_id="r-c-still",
        plan=retest_plan("C", ("N-03",)),
        verdicts=[verdict],
        sessions=pass_n03_sessions(),
        retest_of={"run_id": "r-b-still", "case_ids": ["N-03"], "target_version_from": "B"},
    )
    report = build_retest_report(new, orig)
    assert snapshot_dir(orig) == before
    assert not (orig / "report.json").exists()
    assert not (orig / "report.md").exists()

    item = report["comparison"][0]
    assert item["original_result"] == "FAIL"
    assert item["current_result"] == "FAIL"
    assert item["status"] == "still_failing"
    assert item["original_issue_ids"] == ["I-01"]
    assert item["evidence_before"] == ["E08", "E09", "E10"]  # computed from original artifacts
    assert item["evidence_after"] == ["E01", "E02", "E03"]
    assert "仍失败，保留前后证据" in item["note"]
    assert "本轮问题：I-01" in item["note"]

    assert len(report["issues"]) == 1
    issue = report["issues"][0]
    assert issue["id"] == "I-01"
    assert issue["status"] == "still_failing"
    assert issue["new_in_retest"] is False
    assert issue["retest"] == {
        "of_run_id": "r-b-still",
        "original_result": "FAIL",
        "status": "still_failing",
    }
    assert issue["affected_cases"] == ["N-03"]
    assert issue["handled"] is False
    assert report["cases"][0]["issue_ids"] == ["I-01"]
    assert report["comparison_context"]["still_failing_issue_ids"] == ["I-01"]
    assert report["comparison_context"]["resolved_issue_ids"] == []

    md = (new / "report.md").read_text(encoding="utf-8")
    assert "- [ ] I-01" in md
    assert "复测记录：原运行 r-b-still · 原结果 FAIL · 仍失败（still_failing）" in md
    section06 = md.split("## 06 复测历史", 1)[1]
    assert "仍失败（still failing）：N-03" in section06
    assert "新增问题（new）：无" in section06
    assert "修复效果未确认（unverified，保留前次失败）：无" in section06
    assert "仍失败，保留前后证据" in section06
    assert "r-b-still：E08、E09、E10" in section06
    assert "r-c-still：E01、E02、E03" in section06


@pytest.mark.parametrize(
    ("result", "reason", "missing", "expect_blocked", "expected_note_bits", "expected_md_bit"),
    [
        (
            "BLOCKED",
            "关闭重开受阻，浏览器失去控制",
            ["reopen_view：缺少重开后的观察画面"],
            True,
            ["修复效果未确认，保留前次失败", "恢复条件：reopen_view：缺少重开后的观察画面"],
            "恢复条件：reopen_view：缺少重开后的观察画面",
        ),
        (
            "NOT_RUN",
            "停止时尚未开始",
            [],
            False,
            [
                "修复效果未确认，保留前次失败",
                "原因：停止时尚未开始",
                "确认测试范围后可重新发起",
            ],
            "原因：停止时尚未开始",
        ),
    ],
)
def test_retest_unverified_blocked_or_not_run_preserves_previous_failure(
    tmp_path: Path,
    result: str,
    reason: str,
    missing: list[str],
    expect_blocked: bool,
    expected_note_bits: list[str],
    expected_md_bit: str,
) -> None:
    orig = standard_buggy_run(tmp_path, run_id="r-b-unverified")
    orig_report = build_run_report(orig)
    before = snapshot_dir(orig)

    verdict = make_verdict(
        "N-03",
        user_id="U3",
        result=result,
        reason=reason,
        missing=missing,
        operator={
            "finished_by": "stopped" if result == "NOT_RUN" else "blocked",
            "summary": reason,
        },
    )
    new = make_run(
        tmp_path,
        run_id=f"r-c-{result.lower()}",
        plan=retest_plan("C", ("N-03",)),
        verdicts=[verdict],
        status="stopped" if result == "NOT_RUN" else "completed",
        stop_reason="control:stop_all" if result == "NOT_RUN" else None,
        retest_of={
            "run_id": "r-b-unverified",
            "case_ids": ["N-03"],
            "target_version_from": "B",
        },
    )
    report = build_retest_report(new, orig)
    assert snapshot_dir(orig) == before

    item = report["comparison"][0]
    assert item["original_result"] == "FAIL"
    assert item["original_issue_ids"] == ["I-01"]
    assert item["current_result"] == result
    assert item["status"] == "unverified"
    assert item["evidence_before"] == ["E08", "E09", "E10"]
    assert item["evidence_after"] == []
    for bit in expected_note_bits:
        assert bit in item["note"]

    assert report["issues"] == []  # BLOCKED/NOT_RUN never invent a new defect
    assert report["counts"]["pass"] == 0
    assert report["counts"]["fail"] == 0
    if expect_blocked:
        assert report["needs_retest"]["blocked"][0]["case_id"] == "N-03"
        assert report["needs_retest"]["not_run"] == []
    else:
        assert report["needs_retest"]["blocked"] == []
        assert report["needs_retest"]["not_run"][0]["case_id"] == "N-03"

    context = report["comparison_context"]
    assert context["unverified_issue_ids"] == ["I-01"]
    assert context["resolved_issue_ids"] == []
    assert context["still_failing_issue_ids"] == []

    md = (new / "report.md").read_text(encoding="utf-8")
    assert expected_md_bit in md
    section06 = md.split("## 06 复测历史", 1)[1]
    assert "修复效果未确认（unverified，保留前次失败）：N-03" in section06
    assert "修复效果未确认，保留前次失败" in section06
    assert "已验证解决（issues fixed）：无" in section06
    assert "原问题：I-01" in section06
    assert orig_report["issues"][0]["id"] == "I-01"


def test_retest_new_issue_on_previously_passing_case(tmp_path: Path) -> None:
    orig = standard_buggy_run(tmp_path, run_id="r-b-new")
    build_run_report(orig)
    before = snapshot_dir(orig)
    new_plan = retest_plan("C", ("N-01", "N-03"))
    new_verdicts = [
        make_verdict(
            "N-01",
            user_id="U1",
            result="FAIL",
            reason="新建笔记后列表看不到刚保存的正文",
            evidence=[
                ev("initial_state", 0, "空列表"),
                ev("reread_view", 2, "列表中没有《出门清单》"),
            ],
            issue=make_issue(
                category="functional",
                signature="new-regression-create-note",
                title="新建笔记保存后列表中消失",
            ),
        ),
        pass_n03_verdict(),
    ]
    sessions = {
        "N-01": {
            "user_id": "U1",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "还没有笔记"},
                {
                    "step": 2,
                    "offset_s": 5.0,
                    "action": {"type": "click", "target": "e2"},
                    "text": "列表中仍未出现《出门清单》",
                },
            ],
        },
        **pass_n03_sessions(),
    }
    new = make_run(
        tmp_path,
        run_id="r-c-new",
        plan=new_plan,
        verdicts=new_verdicts,
        sessions=sessions,
        retest_of={
            "run_id": "r-b-new",
            "case_ids": ["N-01", "N-03"],
            "target_version_from": "B",
        },
    )
    report = build_retest_report(new, orig)
    assert snapshot_dir(orig) == before

    by_case = {item["case_id"]: item for item in report["comparison"]}
    assert by_case["N-01"]["original_result"] == "PASS"
    assert by_case["N-01"]["original_issue_ids"] == []
    assert by_case["N-01"]["current_result"] == "FAIL"
    assert by_case["N-01"]["status"] == "still_failing"
    assert "原结果为 PASS，本次出现新失败（新增问题）" in by_case["N-01"]["note"]
    assert by_case["N-03"]["status"] == "verified_resolved"
    assert "本问题已验证解决" in by_case["N-03"]["note"]

    new_issues = report["issues"]
    assert len(new_issues) == 1
    issue = new_issues[0]
    assert issue["id"] == "I-01"
    assert issue["status"] == "open"
    assert issue["retest"] is None
    assert issue["new_in_retest"] is True
    assert issue["signature"] == "new-regression-create-note"
    assert issue["priority"] == "P1"
    assert issue["affected_cases"] == ["N-01"]

    context = report["comparison_context"]
    assert context["new_issue_ids"] == ["I-01"]
    assert context["resolved_issue_ids"] == ["I-01"]  # original issue I-01 (N-03) resolved
    assert context["still_failing_issue_ids"] == []
    assert [c["case_id"] for c in context["not_retested_cases"]] == ["N-02"]

    md = (new / "report.md").read_text(encoding="utf-8")
    assert "新增问题（原运行未记录）" in md
    section06 = md.split("## 06 复测历史", 1)[1]
    assert "已验证解决（issues fixed）：N-03" in section06
    assert "仍失败（still failing）：无" in section06
    assert "新增问题（new）：I-01" in section06
    assert "原结果为 PASS，本次出现新失败（新增问题）" in section06
    assert "N-02 · 阿迅（高频用户，U2）· 原结果 PASS" in section06


def test_retest_evidence_before_uses_original_report_ids(tmp_path: Path) -> None:
    orig = standard_buggy_run(tmp_path, run_id="r-b-ids")
    orig_report = build_run_report(orig)
    report_path = orig / "report.json"
    mutated = read_json(report_path)
    mapping = {"E08": "E98", "E09": "E99", "E10": "E91"}
    for evidence_item in mutated["evidence"]:
        evidence_item["id"] = mapping.get(evidence_item["id"], evidence_item["id"])
    for case in mutated["cases"]:
        case["evidence"] = [mapping.get(eid, eid) for eid in case["evidence"]]
    for issue in mutated["issues"]:
        issue["evidence"] = [mapping.get(eid, eid) for eid in issue["evidence"]]
        for step in issue["repro_steps"]:
            step["evidence_id"] = mapping.get(step["evidence_id"], step["evidence_id"])
    for ux in mutated["ux_findings"]:
        if ux["evidence_id"] in mapping:
            ux["evidence_id"] = mapping[ux["evidence_id"]]
    report_path.write_text(
        json.dumps(mutated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    assert orig_report["cases"][2]["evidence"] == ["E08", "E09", "E10"]
    before = snapshot_dir(orig)

    new = make_run(
        tmp_path,
        run_id="r-c-ids",
        plan=retest_plan("C", ("N-03",)),
        verdicts=[pass_n03_verdict()],
        sessions=pass_n03_sessions(),
        retest_of={"run_id": "r-b-ids", "case_ids": ["N-03"], "target_version_from": "B"},
    )
    report = build_retest_report(new, orig)
    assert snapshot_dir(orig) == before
    # Recomputing from artifacts would yield E08/E09/E10; the original report's ids win.
    assert report["comparison"][0]["evidence_before"] == ["E98", "E99", "E91"]



def test_retest_markdown_before_evidence_never_links_to_new_run_screenshots(
    tmp_path: Path,
) -> None:
    """Regression for T-009 M-01: overlapping evidence ids must not cross-link."""
    plan = three_case_plan(version="B")
    plan["cases"] = [c for c in plan["cases"] if c["case_id"] == "N-03"]
    orig_verdict = make_verdict(
        "N-03",
        user_id="U3",
        result="FAIL",
        evidence=[
            ev("initial_state", 0, "原文东门"),
            ev("save_feedback", 3, "北门已保存"),
            ev("reopen_view", 6, "重开仍旧"),
        ],
        issue=make_issue(),
    )
    orig_sessions = {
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
                {"step": 6, "offset_s": 15.0, "text": "读书会 周六在东门集合"},
            ],
        }
    }
    orig = make_run(
        tmp_path,
        run_id="r-orig-overlap",
        plan=plan,
        verdicts=[orig_verdict],
        sessions=orig_sessions,
    )
    orig_report = build_run_report(orig)
    orig_evidence = {item["id"]: item for item in orig_report["evidence"]}
    assert orig_evidence["E01"]["path"] == "evidence/N-03/step-0000.png"
    assert orig_evidence["E02"]["path"] == "evidence/N-03/step-0003.png"
    assert orig_evidence["E03"]["path"] == "evidence/N-03/step-0006.png"

    new_verdict = make_verdict(
        "N-03",
        user_id="U3",
        result="PASS",
        evidence=[
            ev("initial_state", 0, "原文东门"),
            ev("save_feedback", 5, "北门与已保存"),
            ev("reopen_view", 9, "重开读到北门"),
        ],
    )
    new_sessions = {
        "N-03": {
            "user_id": "U3",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "读书会 周六在东门集合"},
                {
                    "step": 5,
                    "offset_s": 6.0,
                    "action": {"type": "fill", "target": "e1", "text": "周六在北门集合"},
                    "text": "读书会 周六在北门集合 已保存",
                },
                {"step": 9, "offset_s": 15.0, "text": "读书会 周六在北门集合"},
            ],
        }
    }
    new = make_run(
        tmp_path,
        run_id="r-new-overlap",
        plan=retest_plan("C", ("N-03",)),
        verdicts=[new_verdict],
        sessions=new_sessions,
        retest_of={
            "run_id": "r-orig-overlap",
            "case_ids": ["N-03"],
            "target_version_from": "B",
        },
    )
    report = build_retest_report(new, orig)

    comparison = report["comparison"][0]
    # JSON keeps the original report's evidence ids (not remapped to new paths).
    assert comparison["evidence_before"] == ["E01", "E02", "E03"]
    assert comparison["evidence_before"] == orig_report["cases"][0]["evidence"]
    assert comparison["evidence_after"] == ["E01", "E02", "E03"]
    new_evidence = {item["id"]: item for item in report["evidence"]}
    assert new_evidence["E02"]["path"] == "evidence/N-03/step-0005.png"
    assert new_evidence["E03"]["path"] == "evidence/N-03/step-0009.png"

    md = (new / "report.md").read_text(encoding="utf-8")
    section06 = md.split("## 06 复测历史", 1)[1]
    lines = section06.splitlines()
    before_lines = [line for line in lines if "原报告证据：" in line]
    assert len(before_lines) == 1
    before_line = before_lines[0]
    assert "原报告 r-orig-overlap：E01、E02、E03" in before_line
    for forbidden in (
        "evidence/N-03/step-0005.png",
        "evidence/N-03/step-0009.png",
        "step-0005.png",
        "step-0009.png",
        "](evidence/",
        "](",
    ):
        assert forbidden not in before_line
    after_lines = [line for line in lines if "本轮证据：" in line]
    assert len(after_lines) == 1
    assert "[E02](evidence/N-03/step-0005.png)" in after_lines[0]
    assert "[E03](evidence/N-03/step-0009.png)" in after_lines[0]
    # The before-evidence table cell is plain too (no link/path).
    before_row = next(line for line in lines if line.startswith("| N-03 |"))
    before_cell = before_row.split("|")[5]
    assert "r-orig-overlap：E01、E02、E03" in before_cell
    assert "evidence/" not in before_cell and "](" not in before_cell


def test_retest_ux_finding_same_case_and_title_is_retained(tmp_path: Path) -> None:
    plan = three_case_plan(version="B")
    plan["cases"] = [c for c in plan["cases"] if c["case_id"] == "N-03"]
    verdict = make_verdict(
        "N-03",
        user_id="U3",
        result="FAIL",
        evidence=[
            ev("initial_state", 0, "原文东门"),
            ev("save_feedback", 3, "北门已保存"),
            ev("reopen_view", 6, "重开仍旧"),
        ],
        issue=make_issue(),
        ux_findings=[{"title": "保存反馈消失太快", "detail": "没看清提示", "step": 2}],
    )
    sessions = {
        "N-03": {
            "user_id": "U3",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "读书会 周六在东门集合"},
                {"step": 2, "offset_s": 3.0, "text": "保存提示一闪而过"},
                {
                    "step": 3,
                    "offset_s": 6.0,
                    "action": {"type": "fill", "target": "e1", "text": "周六在北门集合"},
                    "text": "读书会 周六在北门集合 已保存",
                },
                {"step": 6, "offset_s": 15.0, "action": {"type": "open_app"}, "text": "读书会 周六在东门集合"},
            ],
        }
    }
    orig = make_run(tmp_path, run_id="r-b-ux", plan=plan, verdicts=[verdict], sessions=sessions)
    orig_report = build_run_report(orig)
    assert orig_report["ux_findings"][0]["id"] == "U-01"
    before = snapshot_dir(orig)

    new_verdict = pass_n03_verdict()
    new_verdict["ux_findings"] = [
        {"title": "保存反馈消失太快", "detail": "这次仍然没看清", "step": 2}
    ]
    new = make_run(
        tmp_path,
        run_id="r-c-ux",
        plan=retest_plan("C", ("N-03",)),
        verdicts=[new_verdict],
        sessions=pass_n03_sessions(),
        retest_of={"run_id": "r-b-ux", "case_ids": ["N-03"], "target_version_from": "B"},
    )
    report = build_retest_report(new, orig)
    assert snapshot_dir(orig) == before

    item = report["comparison"][0]
    assert item["status"] == "verified_resolved"
    assert "体验观察仍出现：保存反馈消失太快（保留，不计入缺陷）" in item["note"]
    assert report["ux_findings"][0]["id"] == "U-01"
    assert report["ux_findings"][0]["title"] == "保存反馈消失太快"
    assert report["counts"]["pass"] == 1
    assert report["comparison_context"]["ux_findings_retained"] == [
        {
            "case_id": "N-03",
            "original_id": "U-01",
            "current_id": "U-01",
            "title": "保存反馈消失太快",
        }
    ]
    md = (new / "report.md").read_text(encoding="utf-8")
    section06 = md.split("## 06 复测历史", 1)[1]
    assert "保留的体验观察（同一任务、同一标题仍出现）：" in section06
    assert "保存反馈消失太快" in section06
    assert "原 U-01 / 本轮 U-01" in section06


def test_retest_original_without_report_is_not_written(tmp_path: Path) -> None:
    plan = three_case_plan(version="B")
    plan["cases"] = [c for c in plan["cases"] if c["case_id"] == "N-03"]
    verdict = make_verdict(
        "N-03",
        user_id="U3",
        result="FAIL",
        evidence=[ev("initial_state", 0, "东门"), ev("reopen_view", 6, "重开仍旧")],
        issue=make_issue(),
    )
    sessions = {
        "N-03": {
            "user_id": "U3",
            "create_pngs": False,
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "读书会 东门"},
                {"step": 6, "offset_s": 9.0, "text": "读书会 东门"},
            ],
        }
    }
    orig = make_run(tmp_path, run_id="r-b-noreport", plan=plan, verdicts=[verdict], sessions=sessions)
    assert not (orig / "report.json").exists()
    before = snapshot_dir(orig)

    new = make_run(
        tmp_path,
        run_id="r-c-noreport",
        plan=retest_plan("C", ("N-03",)),
        verdicts=[pass_n03_verdict()],
        sessions=pass_n03_sessions(),
        retest_of={
            "run_id": "r-b-noreport",
            "case_ids": ["N-03"],
            "target_version_from": "B",
        },
    )
    report = build_retest_report(new, orig)
    assert snapshot_dir(orig) == before
    assert not (orig / "report.json").exists()
    assert not (orig / "report.md").exists()
    assert sorted(p.name for p in orig.iterdir()) == [
        "plan.json",
        "run.json",
        "sessions",
        "verdicts.json",
    ]
    item = report["comparison"][0]
    assert item["original_run_id"] == "r-b-noreport"
    assert item["evidence_before"] == ["E01", "E02"]
    assert item["evidence_after"] == ["E01", "E02", "E03"]
    assert (new / "report.json").is_file()
    assert (new / "report.md").is_file()


def test_retest_report_rejects_writing_into_original_directory(tmp_path: Path) -> None:
    orig = standard_buggy_run(tmp_path, run_id="r-b-guard")
    with pytest.raises(ReportError):
        build_retest_report(orig, orig)
    with pytest.raises(ReportError):
        build_retest_report(orig / "nested", orig)
    with pytest.raises(ReportError):
        build_retest_report(tmp_path / "runs" / "r-missing", tmp_path / "runs" / "does-not-exist")
