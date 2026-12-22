"""Contract unit tests: counts, denominators, scope, feature coverage, needs_retest.

非实机证据 / NOT real-device evidence: synthetic run artifacts under tmp_path only.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from report_fixtures import (
    FEATURE_REOPEN,
    FEATURE_SAVE,
    FEATURE_SWITCH,
    ev,
    make_case,
    make_issue,
    make_run,
    make_verdict,
    read_json,
    three_case_plan,
)
from tapjury.report import build_run_report


def test_counts_identity_report_id_and_retry_deduplication(tmp_path: Path) -> None:
    plan = three_case_plan(version="B")
    verdicts = [
        make_verdict("N-01", user_id="U1", result="PASS"),
        # Duplicate verdict record for the same case_id (a retry) must not double-count.
        make_verdict("N-01", user_id="U1", result="PASS"),
        make_verdict("N-02", user_id="U2", result="PASS"),
        make_verdict("N-03", user_id="U3", result="FAIL", issue=make_issue()),
    ]
    run_dir = make_run(tmp_path, run_id="r-counts", plan=plan, verdicts=verdicts)
    report = build_run_report(str(run_dir))

    counts = report["counts"]
    assert counts == {
        "must_total": 3,
        "attempted": 3,
        "conclusive": 3,
        "pass": 2,
        "fail": 1,
        "blocked": 0,
        "not_run": 0,
    }
    assert (
        counts["pass"] + counts["fail"] + counts["blocked"] + counts["not_run"]
        == counts["must_total"]
    )
    assert counts["attempted"] == counts["pass"] + counts["fail"] + counts["blocked"]
    assert counts["conclusive"] == counts["pass"] + counts["fail"]
    assert report["schema_version"] == 1
    assert report["report_id"] == "rep-r-counts"
    assert report["run_id"] == "r-counts"
    assert report["retest_of"] is None
    assert report["comparison"] is None

    # One case entry per must case, in plan order; retry attempts recorded but not counted twice.
    assert [c["case_id"] for c in report["cases"]] == ["N-01", "N-02", "N-03"]
    assert report["cases"][0]["attempts"] == 2
    assert report["cases"][0]["result"] == "PASS"

    # Only one issue from the single failing case; duplicate PASS never creates an issue.
    assert len(report["issues"]) == 1
    issue = report["issues"][0]
    assert issue["id"] == "I-01"
    assert issue["affected_cases"] == ["N-03"]
    assert issue["observation_count"] == 1


def test_platform_support_only_web_tested_and_others_not_verified(tmp_path: Path) -> None:
    plan = three_case_plan()
    plan["cases"] = [plan["cases"][0]]
    run_dir = make_run(
        tmp_path,
        run_id="r-platform",
        plan=plan,
        verdicts=[make_verdict("N-01")],
        sessions={
            "N-01": {
                "user_id": "U1",
                "steps": [{"step": 0, "offset_s": 0.0, "text": "空列表"}],
            }
        },
    )
    shot = run_dir / "evidence" / "N-01" / "step-0000.png"
    assert shot.is_file() and shot.stat().st_size > 0
    report = build_run_report(run_dir)
    assert report["platform_support"] == {
        "web": "tested_in_this_run",
        "desktop": "not_verified",
        "android": "not_verified",
        "ios": "not_verified",
    }
    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "tested_in_this_run" in md
    assert "not_verified" in md
    assert "桌面 / Android / iOS 本轮范围外，均未验证" in md
    assert "Web 结论不扩展至桌面 / Android / iOS" in md


def test_platform_web_not_verified_without_real_observation_screenshot(tmp_path: Path) -> None:
    plan = three_case_plan()
    plan["cases"] = [plan["cases"][0]]  # N-01 only

    # (a) all BLOCKED / no observation events at all.
    blocked_run = make_run(
        tmp_path,
        run_id="r-web-blocked",
        plan=plan,
        verdicts=[
            make_verdict(
                "N-01",
                result="BLOCKED",
                reason="模型不可用：未配置 LLM",
                missing=["模型不可用：未配置 LLM"],
            )
        ],
    )
    blocked_report = build_run_report(blocked_run)
    assert blocked_report["platform_support"] == {
        "web": "not_verified",
        "desktop": "not_verified",
        "android": "not_verified",
        "ios": "not_verified",
    }
    blocked_md = (blocked_run / "report.md").read_text(encoding="utf-8")
    assert "Web / 真实 Chrome（web）：not_verified（未验证）" in blocked_md
    assert "本轮未记录带非空截图的真实 observation 事件，Web 不得宣称已验证。" in blocked_md
    assert "tested_in_this_run" not in blocked_md

    # (b1) observation event present, but the screenshot file is missing.
    missing_run = make_run(
        tmp_path,
        run_id="r-web-missing-shot",
        plan=plan,
        verdicts=[make_verdict("N-01")],
        sessions={
            "N-01": {
                "user_id": "U1",
                "create_pngs": False,
                "steps": [{"step": 0, "offset_s": 0.0, "text": "空列表"}],
            }
        },
    )
    assert not (missing_run / "evidence" / "N-01" / "step-0000.png").exists()
    assert build_run_report(missing_run)["platform_support"]["web"] == "not_verified"

    # (b2) observation event present, but the screenshot file is 0 bytes.
    zero_run = make_run(
        tmp_path,
        run_id="r-web-zero-shot",
        plan=plan,
        verdicts=[make_verdict("N-01")],
        sessions={
            "N-01": {
                "user_id": "U1",
                "steps": [{"step": 0, "offset_s": 0.0, "text": "空列表"}],
            }
        },
    )
    zero_shot = zero_run / "evidence" / "N-01" / "step-0000.png"
    assert zero_shot.is_file() and zero_shot.stat().st_size > 0
    zero_shot.write_bytes(b"")
    assert build_run_report(zero_run)["platform_support"]["web"] == "not_verified"

    # (b3) observation event present, but screenshot is null.
    no_shot_run = make_run(
        tmp_path,
        run_id="r-web-no-shot",
        plan=plan,
        verdicts=[make_verdict("N-01")],
        sessions={
            "N-01": {
                "user_id": "U1",
                "steps": [
                    {
                        "step": 0,
                        "offset_s": 0.0,
                        "screenshot": None,
                        "text": "空列表",
                    }
                ],
            }
        },
    )
    assert build_run_report(no_shot_run)["platform_support"]["web"] == "not_verified"

    # (c) at least one observation with a non-empty screenshot -> tested_in_this_run.
    good_run = make_run(
        tmp_path,
        run_id="r-web-real-shot",
        plan=plan,
        verdicts=[make_verdict("N-01")],
        sessions={
            "N-01": {
                "user_id": "U1",
                "steps": [{"step": 0, "offset_s": 0.0, "text": "空列表"}],
            }
        },
    )
    good_shot = good_run / "evidence" / "N-01" / "step-0000.png"
    assert good_shot.is_file() and good_shot.stat().st_size > 0
    good_report = build_run_report(good_run)
    assert good_report["platform_support"] == {
        "web": "tested_in_this_run",
        "desktop": "not_verified",
        "android": "not_verified",
        "ios": "not_verified",
    }


def test_non_web_platform_is_never_claimed_tested(tmp_path: Path) -> None:
    plan = three_case_plan(platform="desktop", entry="local-app")
    plan["cases"] = [plan["cases"][0]]
    run_dir = make_run(
        tmp_path,
        run_id="r-desktop",
        plan=plan,
        verdicts=[make_verdict("N-01", result="PASS")],
    )
    report = build_run_report(run_dir)
    assert report["platform_support"] == {
        "web": "not_verified",
        "desktop": "not_verified",
        "android": "not_verified",
        "ios": "not_verified",
    }
    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "本轮没有可宣称已验证的平台；所有平台均未验证。" in md


def test_empty_must_cases_never_shows_pass_rate(tmp_path: Path) -> None:
    plan = three_case_plan()
    explore = next(c for c in plan["cases"] if c["case_id"] == "E-01")
    plan["cases"] = [explore]  # no must cases at all
    run_dir = make_run(tmp_path, run_id="r-empty", plan=plan, verdicts=[])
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
    assert report["scope"]["must_cases"] == 0
    assert report["scope"]["explore_cases"] == 1
    assert report["scope"]["explore"][0]["case_id"] == "E-01"
    assert report["scope"]["explore"][0]["selected"] is False
    assert report["cases"] == []
    assert report["issues"] == []
    assert report["feature_coverage"] == []
    assert report["needs_retest"] == {"blocked": [], "not_run": []}
    assert report["evidence"] == []

    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "尚未选择必测任务。请确认至少一个可观察的目标，才能判断覆盖情况。" in md
    assert "通过率" not in md
    assert "通过 0/0" not in md
    assert "通过 0" not in md
    assert "E-01" in md
    assert "本轮未选，不计入必测。" in md


def test_missing_verdicts_become_not_run_or_blocked_by_trace(tmp_path: Path) -> None:
    plan = three_case_plan()
    # N-01 has a verdict; N-02 started (trace+session) but has no verdict -> BLOCKED.
    # N-03 never started -> NOT_RUN.
    verdicts = [make_verdict("N-01", user_id="U1", result="PASS")]
    sessions = {
        "N-02": {
            "user_id": "U2",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "行程 周五去西湖"},
            ],
        }
    }
    run_dir = make_run(
        tmp_path,
        run_id="r-missing-verdicts",
        plan=plan,
        verdicts=verdicts,
        sessions=sessions,
    )
    report = build_run_report(run_dir)

    assert report["counts"] == {
        "must_total": 3,
        "attempted": 2,
        "conclusive": 1,
        "pass": 1,
        "fail": 0,
        "blocked": 1,
        "not_run": 1,
    }
    by_id = {c["case_id"]: c for c in report["cases"]}
    assert by_id["N-02"]["result"] == "BLOCKED"
    assert by_id["N-02"]["missing"]
    assert by_id["N-03"]["result"] == "NOT_RUN"
    assert report["needs_retest"]["blocked"][0]["case_id"] == "N-02"
    assert report["needs_retest"]["blocked"][0]["missing"]
    assert report["needs_retest"]["not_run"][0]["case_id"] == "N-03"

    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "已验证的 1 项未发现问题。另 2 项未验证" in md
    assert "BLOCKED" in md and "NOT_RUN" in md
    assert "恢复条件：" in md
    assert "确认测试范围后可重新发起。" in md
    # N-03 never started: no fabricated screenshots/evidence/trace link.
    assert by_id["N-03"]["evidence"] == []
    assert "[sessions/N-03/trace.jsonl]" not in md
    assert "未测项不生成虚构截图说明" in md


def test_partial_coverage_blocked_not_run_and_interrupted_run(tmp_path: Path) -> None:
    plan = three_case_plan()
    verdicts = [
        make_verdict("N-01", user_id="U1", result="PASS"),
        make_verdict(
            "N-02",
            user_id="U2",
            result="BLOCKED",
            reason="切换到《采购》前浏览器失去控制",
            missing=["switch_to_purchase：缺少切换后的画面"],
        ),
        make_verdict(
            "N-03",
            user_id="U3",
            result="NOT_RUN",
            reason="停止时尚未开始",
            operator={"finished_by": "stopped", "summary": ""},
        ),
    ]
    run_dir = make_run(
        tmp_path,
        run_id="r-partial",
        plan=plan,
        verdicts=verdicts,
        status="stopped",
        stop_reason="control:stop_all",
    )
    report = build_run_report(run_dir)

    assert report["counts"]["attempted"] == 2
    assert report["counts"]["conclusive"] == 1
    assert report["counts"]["pass"] == 1
    assert report["counts"]["fail"] == 0
    assert report["counts"]["blocked"] == 1
    assert report["counts"]["not_run"] == 1
    assert report["run"]["interrupted"] is True
    assert report["run"]["stop_reason"] == "control:stop_all"
    assert report["issues"] == []
    assert report["needs_retest"] == {
        "blocked": [
            {
                "case_id": "N-02",
                "reason": "切换到《采购》前浏览器失去控制",
                "missing": ["switch_to_purchase：缺少切换后的画面"],
            }
        ],
        "not_run": [{"case_id": "N-03", "reason": "停止时尚未开始"}],
    }

    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "已验证的 1 项未发现问题。另 2 项未验证，暂时不能确认目标是否达成。" in md
    assert "没有受阻或未开始的必测任务。" not in md
    assert "switch_to_purchase：缺少切换后的画面" in md
    assert "满足恢复条件后复测 N-02。" in md
    # 03 order: FAIL (none) -> BLOCKED -> NOT_RUN -> PASS.
    section = md.split("## 03 逐项结果", 1)[1].split("## 04", 1)[0]
    assert section.index("N-02") < section.index("N-03") < section.index("N-01")


def test_blocked_with_empty_missing_gets_fallback_recovery_condition(tmp_path: Path) -> None:
    plan = three_case_plan()
    plan["cases"] = [plan["cases"][2]]  # N-03 only
    verdicts = [
        make_verdict(
            "N-03",
            user_id="U3",
            result="BLOCKED",
            reason="关闭后浏览器失去控制，无法重开",
            missing=[],
        )
    ]
    run_dir = make_run(tmp_path, run_id="r-blocked", plan=plan, verdicts=verdicts)
    report = build_run_report(run_dir)
    blocked = report["needs_retest"]["blocked"]
    assert len(blocked) == 1
    assert blocked[0]["reason"] == "关闭后浏览器失去控制，无法重开"
    assert blocked[0]["missing"] == ["关闭后浏览器失去控制，无法重开"]
    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "恢复条件：关闭后浏览器失去控制，无法重开" in md


def test_feature_coverage_grouped_with_explicit_denominators(tmp_path: Path) -> None:
    plan = three_case_plan()
    # Give N-01 and N-02 the same feature; leave N-03 separate; explore shares feature too.
    plan["cases"][0]["feature"] = "保存与再次阅读"
    plan["cases"][1]["feature"] = "保存与再次阅读"
    plan["cases"][2]["feature"] = FEATURE_REOPEN
    plan["cases"][3]["feature"] = "保存与再次阅读"
    verdicts = [
        make_verdict("N-01", user_id="U1", result="PASS"),
        make_verdict("N-02", user_id="U2", result="PASS"),
        make_verdict("N-03", user_id="U3", result="FAIL", issue=make_issue()),
    ]
    run_dir = make_run(tmp_path, run_id="r-features", plan=plan, verdicts=verdicts)
    report = build_run_report(run_dir)

    coverage = report["feature_coverage"]
    assert [item["feature"] for item in coverage] == ["保存与再次阅读", FEATURE_REOPEN]
    first, second = coverage
    assert first["case_ids"] == ["N-01", "N-02"]
    assert first["must_total"] == 2
    assert first["denominator"] == 2
    assert first["pass"] == 2 and first["fail"] == 0
    assert second["case_ids"] == ["N-03"]
    assert second["must_total"] == 1
    assert second["fail"] == 1 and second["pass"] == 0
    # Explore E-01 shares the feature label but is excluded from the denominator.
    assert sum(item["must_total"] for item in coverage) == report["counts"]["must_total"] == 3
    assert "E-01" not in first["case_ids"]
    assert "denominator_basis" in first
    assert "must_total" in report["denominators"]["feature_coverage"]
    assert "case_id" in report["denominators"]["counts"]

    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "### 功能覆盖" in md
    assert "| 保存与再次阅读 | 2 | 2 | 0 | 0 | 0 |" in md
    assert f"| {FEATURE_REOPEN} | 1 | 0 | 1 | 0 | 0 |" in md
    assert "各功能的分母为该功能下的必测任务数" in md
    assert "分母：本轮必测任务，共 3 项" in md


def test_explore_findings_are_separated_from_confirmed_defects(tmp_path: Path) -> None:
    plan = three_case_plan()
    verdicts = [
        make_verdict("N-01", user_id="U1", result="PASS"),
        make_verdict("N-02", user_id="U2", result="PASS"),
        make_verdict("N-03", user_id="U3", result="PASS"),
        # Nonstandard explore verdict: must never enter confirmed defects or counts.
        make_verdict(
            "E-01",
            user_id="U4",
            result="FAIL",
            reason="查找“蓝伞”没有结果，但资料中存在匹配笔记",
            issue=make_issue(
                category="functional",
                signature="search-misses-existing-note",
                title="搜索蓝伞无结果",
            ),
            ux_findings=[{"title": "搜索入口不明显", "detail": "需要先滚动", "step": 1}],
        ),
    ]
    run_dir = make_run(tmp_path, run_id="r-explore", plan=plan, verdicts=verdicts)
    report = build_run_report(run_dir)

    assert report["counts"]["must_total"] == 3
    assert report["counts"]["pass"] == 3
    assert report["counts"]["fail"] == 0
    assert report["issues"] == []
    assert report["ux_findings"] == []
    assert report["cases"] and all(c["case_id"] != "E-01" for c in report["cases"])
    explore = report["scope"]["explore"]
    assert explore == [
        {"case_id": "E-01", "title": "从多条笔记中找回资料", "selected": False}
    ]
    assert len(report["explore_findings"]) == 1
    finding = report["explore_findings"][0]
    assert finding["case_id"] == "E-01"
    assert finding["result"] == "FAIL"
    assert finding["issue"]["signature"] == "search-misses-existing-note"

    md = (run_dir / "report.md").read_text(encoding="utf-8")
    section04 = md.split("## 04 探索与待确认范围", 1)[1].split("## 05", 1)[0]
    assert "E-01" in section04
    assert "探索发现单列，不计入确认缺陷清单和必测分母" in section04
    assert "搜索蓝伞无结果" not in md.split("## 01 优化清单", 1)[1].split("## 02", 1)[0]


def test_invalid_verdict_result_is_not_treated_as_pass(tmp_path: Path) -> None:
    plan = three_case_plan()
    plan["cases"] = [plan["cases"][0]]
    verdict = make_verdict("N-01", result="PASS")
    verdict["result"] = "MAYBE"
    run_dir = make_run(tmp_path, run_id="r-invalid-result", plan=plan, verdicts=[verdict])
    report = build_run_report(run_dir)
    assert report["counts"]["pass"] == 0
    assert report["counts"]["blocked"] == 1
    assert report["cases"][0]["result"] == "BLOCKED"
    assert report["needs_retest"]["blocked"][0]["case_id"] == "N-01"


def test_json_report_file_equals_returned_dict(tmp_path: Path) -> None:
    run_dir = make_run(tmp_path, run_id="r-json", verdicts=[make_verdict("N-01")])
    report = build_run_report(run_dir)
    on_disk = read_json(run_dir / "report.json")
    assert on_disk == json.loads(json.dumps(report, ensure_ascii=False))
    assert (run_dir / "report.md").read_text(encoding="utf-8").startswith("# TapJury /")
    assert on_disk["generated_at"].endswith("Z")
