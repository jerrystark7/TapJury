"""Contract unit tests: report.md structure, copy, escaping and JSON consistency.

非实机证据 / NOT real-device evidence: synthetic run artifacts under tmp_path only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from report_fixtures import (
    ev,
    make_issue,
    make_run,
    make_verdict,
    standard_buggy_run,
    three_case_plan,
)
from tapjury.report import build_run_report


def test_report_md_sections_scope_and_relative_links(tmp_path: Path) -> None:
    run_dir = standard_buggy_run(tmp_path, run_id="r-md")
    report = build_run_report(run_dir)
    md = (run_dir / "report.md").read_text(encoding="utf-8")

    lines = md.splitlines()
    assert lines[0] == (
        "# TapJury / 本地笔记 / 创建、保存、再次阅读中文笔记、"
        "快速连续编辑并切换笔记、修改后关闭并重开应用"
    )
    assert "版本 B · 试用 r-md · Web / 真实 Chrome · 3 名独立用户" in md
    assert "本地测试资料 · 证据已脱敏 · [读取 JSON](report.json)" in md
    assert "先修 1 项 · 已提示保存，重新打开《读书会》仍显示旧地点" in md
    assert "必测 3 · 已尝试 3/3 · 有确定结论 3/3 · 通过 2/3" in md
    assert "PASS 2 · FAIL 1 · BLOCKED 0 · NOT_RUN 0" in md
    assert "探索未选：1 项（不计入必测）" in md
    assert "桌面 / Android / iOS 本轮范围外，均未验证" in md

    headings = [
        "## 01 优化清单",
        "## 02 需要补测",
        "## 03 逐项结果",
        "## 04 探索与待确认范围",
        "## 05 运行与证据索引",
        "## 06 复测历史",
    ]
    positions = [md.index(heading) for heading in headings]
    assert positions == sorted(positions)

    # 01 issue details + evidence cross-reference + repro steps + retest method.
    section01 = md.split("## 01 优化清单", 1)[1].split("## 02", 1)[0]
    assert "- [ ] I-01 · P0 · 数据丢失 · 已提示保存，重新打开《读书会》仍显示旧地点" in section01
    assert "用户影响：用户以为地点已更新，回来可能走错门。" in section01
    assert "预期：重新打开后读到周六在北门集合。" in section01
    assert "实际：重开后同一条记录仍显示周六在东门集合。" in section01
    assert "修复目标：保证已确认保存的修改可在重开后读回。" in section01
    assert "影响范围：1 名用户 / 1 个任务 / 本轮观察到 1 次" in section01
    assert "关联任务：N-03（小岚（回访者，U3），FAIL）" in section01
    assert "[E08](evidence/N-03/step-0000.png)" in section01
    assert "[E09](evidence/N-03/step-0003.png)" in section01
    assert "[E10](evidence/N-03/step-0006.png)" in section01
    assert "+06s" in section01 and "+15s" in section01
    assert "tapjury retest" in section01
    assert "复测方式：" in section01

    # 02 empty-state copy.
    section02 = md.split("## 02 需要补测", 1)[1].split("## 03", 1)[0]
    assert "没有受阻或未开始的必测任务。" in section02

    # 03 FAIL first, then PASS; not-run/pass ordering rules.
    section03 = md.split("## 03 逐项结果", 1)[1].split("## 04", 1)[0]
    assert section03.index("N-03") < section03.index("N-02")
    assert "**FAIL**" not in section03  # no bold-only color/format reliance; raw text used
    assert "N-03 · 小岚（回访者，U3）· FAIL" in section03
    assert "N-01 · 小禾（新手，U1）· PASS" in section03
    assert "N-02 · 阿迅（高频用户，U2）· PASS" in section03

    # 04 explore copy.
    section04 = md.split("## 04 探索与待确认范围", 1)[1].split("## 05", 1)[0]
    assert "E-01 · 从多条笔记中找回资料 · 本轮未选，不计入必测。没有新增候选。" in section04

    # 05 run metadata, platform support, sessions, evidence index.
    section05 = md.split("## 05 运行与证据索引", 1)[1].split("## 06", 1)[0]
    assert "试用标识：r-md · 报告标识：rep-r-md" in section05
    assert "`http://127.0.0.1:8765/`" in section05
    assert "运行状态：completed · 是否中断：否 · 停止记录：无" in section05
    assert "Web / 真实 Chrome（web）：tested_in_this_run（本轮实测范围）" in section05
    assert "桌面原生应用（desktop）：not_verified（未验证）" in section05
    assert "证据路径相对本报告所在目录" in section05
    assert "E01 · 试用 r-md · N-01 · U1 · 第 0 步 · initial_state · "
    assert "[查看证据](evidence/N-03/step-0006.png)" in section05
    assert "证据缺口：无。" in section05

    # 06 first-run copy.
    section06 = md.split("## 06 复测历史", 1)[1]
    assert "本轮为首次发现。复测后可并排查看两轮结果。" in section06

    # All markdown link targets are local relative paths (no external/absolute URLs).
    targets = re.findall(r"\]\(([^)]+)\)", md)
    assert targets
    for target in targets:
        assert not target.startswith(("http://", "https://", "/", "file:"))
        assert "://" not in target
        assert ".." not in target.split("/")
    assert "report.json" in targets
    assert "evidence/N-03/step-0006.png" in targets
    assert "sessions/N-03/trace.jsonl" in targets
    assert report["evidence"]


def test_report_md_matches_report_json_facts(tmp_path: Path) -> None:
    run_dir = standard_buggy_run(tmp_path, run_id="r-consistency")
    report = build_run_report(run_dir)
    md = (run_dir / "report.md").read_text(encoding="utf-8")

    assert report["report_id"] in md
    for key, label in (
        ("must_total", "必测"),
        ("attempted", "已尝试"),
        ("conclusive", "有确定结论"),
        ("pass", "PASS"),
        ("fail", "FAIL"),
        ("blocked", "BLOCKED"),
        ("not_run", "NOT_RUN"),
    ):
        assert str(report["counts"][key]) in md, label
    assert f"必测 {report['counts']['must_total']}" in md
    assert f"PASS {report['counts']['pass']}" in md
    assert f"FAIL {report['counts']['fail']}" in md
    assert f"BLOCKED {report['counts']['blocked']}" in md
    assert f"NOT_RUN {report['counts']['not_run']}" in md

    for issue in report["issues"]:
        assert issue["id"] in md
        assert issue["priority"] in md
        assert issue["title"] in md
        assert issue["impact"] in md
        assert issue["expected"] in md
        assert issue["actual"] in md
        assert issue["fix_goal"] in md
        for evidence_id in issue["evidence"]:
            assert evidence_id in md
        for case_id in issue["affected_cases"]:
            assert case_id in md
    for case in report["cases"]:
        assert case["case_id"] in md
        assert case["result"] in md
        assert case["title"] in md
        assert case["user_name"] in md
        for evidence_id in case["evidence"]:
            assert evidence_id in md
    for item in report["ux_findings"]:
        assert item["id"] in md
        assert item["title"] in md
    for coverage in report["feature_coverage"]:
        assert coverage["feature"] in md
        assert f"| {coverage['feature']} | {coverage['must_total']} |" in md
    for platform, value in report["platform_support"].items():
        assert platform in md
        assert value in md
    for evidence in report["evidence"]:
        assert evidence["id"] in md
        assert evidence["summary"] in md
        assert evidence["checkpoint"] in md
    for explore in report["scope"]["explore"]:
        assert explore["case_id"] in md
        assert explore["title"] in md


def test_all_pass_report_copy_has_no_false_defect(tmp_path: Path) -> None:
    plan = three_case_plan(version="A")
    verdicts = [
        make_verdict(
            "N-01",
            user_id="U1",
            result="PASS",
            evidence=[
                ev("initial_state", 0, "空列表"),
                ev("save_feedback", 1, "已保存"),
                ev("reread_view", 2, "读回全文"),
            ],
        ),
        make_verdict(
            "N-02",
            user_id="U2",
            result="PASS",
            evidence=[
                ev("initial_state", 0, "行程原文"),
                ev("second_edit", 1, "周六灵隐"),
                ev("switch_to_purchase", 2, "采购茶叶"),
                ev("return_to_trip", 3, "切回最新"),
            ],
        ),
        make_verdict(
            "N-03",
            user_id="U3",
            result="PASS",
            evidence=[
                ev("initial_state", 0, "东门"),
                ev("save_feedback", 1, "北门已保存"),
                ev("reopen_view", 2, "重开读到北门"),
            ],
        ),
    ]
    sessions = {}
    for verdict in verdicts:
        steps = []
        for index, item in enumerate(verdict["evidence"]):
            steps.append({"step": item["step"], "offset_s": float(index), "text": item["summary"]})
        sessions[verdict["case_id"]] = {"user_id": verdict["user_id"], "steps": steps}
    run_dir = make_run(
        tmp_path,
        run_id="r-good",
        plan=plan,
        verdicts=verdicts,
        sessions=sessions,
    )
    report = build_run_report(run_dir)

    assert report["counts"] == {
        "must_total": 3,
        "attempted": 3,
        "conclusive": 3,
        "pass": 3,
        "fail": 0,
        "blocked": 0,
        "not_run": 0,
    }
    assert report["issues"] == []
    assert report["ux_findings"] == []
    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "3/3 项必测通过。本轮未发现确认缺陷。查看每项的读回证据。" in md
    assert "先修 " not in md
    assert "没有需要优先修复的确认缺陷。" in md
    assert "数据丢失" not in md
    assert "PASS 3 · FAIL 0 · BLOCKED 0 · NOT_RUN 0" in md


def test_empty_and_partial_success_copy_matches_product_docs(tmp_path: Path) -> None:
    # Partial success: N-01 PASS, N-02 BLOCKED, N-03 NOT_RUN.
    plan = three_case_plan()
    verdicts = [
        make_verdict("N-01", user_id="U1", result="PASS"),
        make_verdict(
            "N-02",
            user_id="U2",
            result="BLOCKED",
            reason="已看到修改，但浏览器失去控制，无法确认切换后的画面",
            missing=["switch_to_purchase：缺少切换到《采购》后的观察画面"],
        ),
        make_verdict(
            "N-03",
            user_id="U3",
            result="NOT_RUN",
            reason="紧急停止时此任务尚未启动",
        ),
    ]
    run_dir = make_run(
        tmp_path,
        run_id="r-partial-md",
        plan=plan,
        verdicts=verdicts,
        status="stopped",
        stop_reason="control:stop_all",
    )
    report = build_run_report(run_dir)
    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "已验证的 1 项未发现问题。另 2 项未验证，暂时不能确认目标是否达成。" in md
    assert "没有确认缺陷。已验证的 1 项未发现问题；另 2 项未验证，见 02 需要补测。" in md
    assert "BLOCKED（已尝试，证据不足或受阻）" in md
    assert "恢复条件：switch_to_purchase：缺少切换到《采购》后的观察画面" in md
    assert "NOT_RUN（计划中尚未开始）" in md
    assert "原因：紧急停止时此任务尚未启动" in md
    assert "启动条件：确认测试范围后可重新发起。" in md
    assert "是否中断：是" in md
    assert "停止记录：control:stop_all" in md
    assert report["run"]["interrupted"] is True

    # Empty must scope.
    empty_plan = three_case_plan()
    empty_plan["cases"] = [c for c in empty_plan["cases"] if c["scope"] == "explore"]
    empty_dir = make_run(tmp_path, run_id="r-empty-md", plan=empty_plan, verdicts=[])
    build_run_report(empty_dir)
    empty_md = (empty_dir / "report.md").read_text(encoding="utf-8")
    assert "尚未选择必测任务。请确认至少一个可观察的目标，才能判断覆盖情况。" in empty_md
    assert "通过" not in empty_md
    assert "通过率" not in empty_md


def test_untrusted_app_and_judge_text_cannot_inject_markdown_or_html(tmp_path: Path) -> None:
    payload_html = "<script>alert('x')</script>"
    payload_link = "[点击](https://evil.example/pwn)"
    payload_heading = "## 注入标题"
    payload_fence = "```js\nalert(1)\n```"
    payload_table = "| 注入列 | evil |"
    payload_img = "![img](https://evil.example/x.png)"
    payload_emphasis = "_evil_ *bold* ~~strike~~ `code`"

    plan = three_case_plan()
    plan["cases"] = [plan["cases"][2]]  # N-03 only
    verdict = make_verdict(
        "N-03",
        user_id="U3",
        result="FAIL",
        reason=f"原因 {payload_html} {payload_link}",
        evidence=[
            ev("initial_state", 0, f"摘要 {payload_html}"),
            ev("reopen_view", 3, f"摘要 {payload_link}"),
        ],
        issue=make_issue(
            title=f"问题 {payload_html} {payload_link}",
            impact=f"影响 {payload_heading} {payload_fence}",
            expected="预期正常",
            actual=f"实际 {payload_table}",
            fix_goal="修复目标",
        ),
        ux_findings=[{"title": payload_img, "detail": payload_emphasis, "step": 1}],
    )
    sessions = {
        "N-03": {
            "user_id": "U3",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": payload_html},
                {"step": 1, "offset_s": 1.0, "text": payload_heading},
                {
                    "step": 3,
                    "offset_s": 5.0,
                    "action": {"type": "fill", "target": "e1", "text": payload_link},
                    "text": payload_fence,
                },
            ],
        }
    }
    run_dir = make_run(
        tmp_path, run_id="r-escape", plan=plan, verdicts=[verdict], sessions=sessions
    )
    report = build_run_report(run_dir)
    md = (run_dir / "report.md").read_text(encoding="utf-8")
    json_text = (run_dir / "report.json").read_text(encoding="utf-8")

    # Raw HTML/script/heading/fence/link/table/image syntax must not survive raw.
    assert "<script>" not in md
    assert "</script>" not in md
    assert "&lt;script&gt;" in md
    assert "](https://evil.example" not in md
    assert "https://evil.example" not in md
    assert "![img](" not in md
    assert "```js" not in md
    assert "&#96;&#96;&#96;js" in md
    assert "| 注入列 |" not in md
    assert "&#124; 注入列 &#124;" in md
    assert not any(line.startswith("## 注入标题") for line in md.splitlines())
    assert md.count("\n## ") == 6
    link_targets = re.findall(r"\]\(([^)]+)\)", md)
    for target in link_targets:
        assert "evil.example" not in target
        assert not target.startswith(("http://", "https://", "/"))

    # JSON keeps the factual strings (for agents) while MD escapes presentation.
    assert payload_html in json_text
    assert payload_link in json_text
    # Escaped text remains readable (the words survive, the structure does not).
    assert "点击" in md
    assert "注入标题" in md


def test_unmeasured_case_never_gets_fabricated_screenshot_links(tmp_path: Path) -> None:
    plan = three_case_plan()
    plan["cases"] = [plan["cases"][2]]  # N-03
    run_dir = make_run(
        tmp_path,
        run_id="r-not-run",
        plan=plan,
        verdicts=[
            make_verdict(
                "N-03",
                user_id="U3",
                result="NOT_RUN",
                reason="停止时尚未开始",
            )
        ],
        status="stopped",
        stop_reason="control:stop_all",
    )
    report = build_run_report(run_dir)
    assert report["cases"][0]["evidence"] == []
    assert report["evidence"] == []
    assert report["sessions"] == []
    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "未测项不生成虚构截图说明" in md
    assert "evidence/N-03" not in md
    assert "[sessions/N-03/trace.jsonl]" not in md
    assert "无轨迹文件" in md
    assert "本轮没有已启动会话。" in md
    assert "本轮没有证据条目。" in md
