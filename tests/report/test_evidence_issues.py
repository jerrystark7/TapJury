"""Contract unit tests: evidence numbering, issue merge/order, handled, UX, redaction.

非实机证据 / NOT real-device evidence: synthetic run artifacts under tmp_path only.
"""
from __future__ import annotations

import json
from pathlib import Path

from report_fixtures import (
    ev,
    make_case,
    make_issue,
    make_run,
    make_verdict,
    standard_buggy_run,
    three_case_plan,
)
from tapjury.report import build_run_report


def test_evidence_numbering_plan_order_then_step_and_ux_findings(tmp_path: Path) -> None:
    plan = three_case_plan()
    plan["cases"] = [plan["cases"][0], plan["cases"][1]]  # N-01 then N-02
    verdicts = [
        make_verdict(
            "N-01",
            user_id="U1",
            result="PASS",
            evidence=[
                ev("reread_view", 4, "第 4 步从列表重读完整正文"),
                ev("initial_state", 0, "第 0 步为空列表"),
            ],
            ux_findings=[{"title": "新建入口难找", "detail": "来回找入口耗时", "step": 1}],
        ),
        make_verdict(
            "N-02",
            user_id="U2",
            result="PASS",
            evidence=[ev("second_edit", 2, "第 2 步看到已保存")],
        ),
    ]
    sessions = {
        "N-01": {
            "user_id": "U1",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "空列表"},
                {"step": 1, "offset_s": 2.0, "text": "寻找新建入口"},
                {"step": 4, "offset_s": 8.0, "text": "出门清单 完整正文"},
            ],
        },
        "N-02": {
            "user_id": "U2",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "行程 周五去西湖"},
                {"step": 2, "offset_s": 9.0, "text": "行程 周六去灵隐 已保存"},
            ],
        },
    }
    run_dir = make_run(tmp_path, run_id="r-evidence", plan=plan, verdicts=verdicts, sessions=sessions)
    report = build_run_report(run_dir)

    evidence = report["evidence"]
    assert [(e["id"], e["case_id"], e["step"], e["checkpoint"]) for e in evidence] == [
        ("E01", "N-01", 0, "initial_state"),
        ("E02", "N-01", 1, "ux_finding"),
        ("E03", "N-01", 4, "reread_view"),
        ("E04", "N-02", 2, "second_edit"),
    ]
    assert all(e["kind"] == "observation" and e["redacted"] is True for e in evidence)
    assert evidence[0]["path"] == "evidence/N-01/step-0000.png"
    assert evidence[1]["path"] == "evidence/N-01/step-0001.png"
    assert evidence[2]["path"] == "evidence/N-01/step-0004.png"
    assert evidence[3]["path"] == "evidence/N-02/step-0002.png"
    assert evidence[0]["summary"] == "第 0 步为空列表"
    assert evidence[1]["summary"] == "来回找入口耗时"
    assert evidence[2]["summary"] == "第 4 步从列表重读完整正文"
    assert [e["user_id"] for e in evidence] == ["U1", "U1", "U1", "U2"]

    cases = {c["case_id"]: c for c in report["cases"]}
    assert cases["N-01"]["evidence"] == ["E01", "E02", "E03"]
    assert cases["N-02"]["evidence"] == ["E04"]

    ux = report["ux_findings"]
    assert len(ux) == 1
    assert ux[0]["id"] == "U-01"
    assert ux[0]["evidence_id"] == "E02"
    assert ux[0]["step"] == 1
    assert ux[0]["handled"] is False
    assert cases["N-01"]["result"] == "PASS"  # UX never changes a verdict


def test_missing_screenshot_and_unsafe_path_mark_unavailable(tmp_path: Path) -> None:
    plan = three_case_plan()
    plan["cases"] = [plan["cases"][2]]  # N-03 only
    verdict = make_verdict(
        "N-03",
        user_id="U3",
        result="PASS",
        evidence=[
            ev("initial_state", 0, "初始画面"),
            ev("closed_view", 1, "应用关闭后无画面"),
            ev("missing_observation", 2, "该步没有观察事件"),
            ev("unsafe_path", 3, "路径不安全"),
        ],
    )
    sessions = {
        "N-03": {
            "user_id": "U3",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "读书会 周六在东门集合"},
                {
                    "step": 1,
                    "offset_s": 2.0,
                    "action": {"type": "close_app"},
                    "app_state": "closed",
                    "screenshot": None,
                    "text": "",
                },
                {
                    "step": 3,
                    "offset_s": 5.0,
                    "screenshot": "/Users/alice/secret.png",
                    "text": "隐私路径",
                },
            ],
        }
    }
    run_dir = make_run(
        tmp_path,
        run_id="r-missing-shot",
        plan=plan,
        verdicts=[verdict],
        sessions=sessions,
    )
    report = build_run_report(run_dir)

    evidence = report["evidence"]
    assert [e["id"] for e in evidence] == ["E01", "E02", "E03", "E04"]
    assert evidence[0]["path"] == "evidence/N-03/step-0000.png"
    assert "证据不可用" not in evidence[0]["summary"]
    for item in evidence[1:]:
        assert item["path"] is None
        assert "证据不可用" in item["summary"]
        assert item["redacted"] is True
    assert report["cases"][0]["evidence"] == ["E01", "E02", "E03", "E04"]

    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "证据不可用" in md
    assert "secret.png" not in md
    assert "/Users/alice" not in md
    assert "[E02](" not in md
    assert "[E03](" not in md
    assert "[E04](" not in md
    assert "证据缺口：" in md
    assert "E02" in md.split("证据缺口：", 1)[1]



def test_missing_or_zero_byte_screenshot_file_is_unavailable_and_unlinked(
    tmp_path: Path,
) -> None:
    plan = three_case_plan()
    plan["cases"] = [plan["cases"][2]]  # N-03 only
    verdict = make_verdict(
        "N-03",
        user_id="U3",
        result="PASS",
        evidence=[
            ev("initial_state", 0, "第 0 步有截图路径但文件缺失"),
            ev("save_feedback", 3, "第 3 步截图文件为 0 字节"),
            ev("reopen_view", 6, "第 6 步截图存在且非空"),
        ],
    )
    sessions = {
        "N-03": {
            "user_id": "U3",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "读书会 周六在东门集合"},
                {"step": 3, "offset_s": 6.0, "text": "读书会 周六在北门集合 已保存"},
                {"step": 6, "offset_s": 15.0, "text": "读书会 周六在北门集合"},
            ],
        }
    }
    run_dir = make_run(
        tmp_path,
        run_id="r-shot-files",
        plan=plan,
        verdicts=[verdict],
        sessions=sessions,
    )
    shot0 = run_dir / "evidence" / "N-03" / "step-0000.png"
    shot3 = run_dir / "evidence" / "N-03" / "step-0003.png"
    shot6 = run_dir / "evidence" / "N-03" / "step-0006.png"
    assert all(path.is_file() and path.stat().st_size > 0 for path in (shot0, shot3, shot6))
    shot0.unlink()  # trace keeps screenshot path, file missing on disk
    shot3.write_bytes(b"")  # trace keeps screenshot path, file 0 bytes

    report = build_run_report(run_dir)
    evidence = report["evidence"]
    assert [e["id"] for e in evidence] == ["E01", "E02", "E03"]
    assert [e["path"] for e in evidence] == [
        None,
        None,
        "evidence/N-03/step-0006.png",
    ]
    assert "证据不可用" in evidence[0]["summary"]
    assert "证据不可用" in evidence[1]["summary"]
    assert "证据不可用" not in evidence[2]["summary"]
    assert all(e["redacted"] is True for e in evidence)
    assert report["cases"][0]["evidence"] == ["E01", "E02", "E03"]
    # Only the valid non-empty screenshot counts; invalid ones are not counted.
    assert report["sessions"][0]["screenshot_count"] == 1
    # At least one real non-empty screenshot observation exists -> web tested.
    assert report["platform_support"]["web"] == "tested_in_this_run"

    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "[E01](" not in md
    assert "[E02](" not in md
    assert "[E03](evidence/N-03/step-0006.png)" in md
    assert "evidence/N-03/step-0000.png" not in md
    assert "evidence/N-03/step-0003.png" not in md
    gap_line = md.split("证据缺口：", 1)[1].splitlines()[0]
    assert "E01" in gap_line and "E02" in gap_line
    assert "E03" not in gap_line


def test_issue_merge_ordering_priority_and_repro_steps(tmp_path: Path) -> None:
    def ccase(
        case_id: str,
        user_id: str,
        title: str,
        feature: str,
        priority: str = "P1",
        preconditions: str = "自己的测试资料",
    ) -> dict:
        return make_case(
            case_id,
            user_id=user_id,
            priority=priority,
            title=title,
            feature=feature,
            preconditions=preconditions,
            checkpoints=[
                {"id": "cp1", "when": "第一步"},
                {"id": "cp2", "when": "第二步"},
            ],
        )

    plan = three_case_plan()
    plan["cases"] = [
        ccase("C-01", "U1", "切换后写入另一条笔记", "功能 A", preconditions="《行程》与《采购》"),
        ccase("C-02", "U2", "切换后写入另一条笔记（另一用户）", "功能 A", preconditions="《行程》与《采购》"),
        ccase("C-03", "U2", "另一个功能问题", "功能 B", preconditions="自己的资料"),
        ccase("C-04", "U1", "重开后仍显示旧地点", "功能 C", preconditions="唯一《读书会》"),
        ccase("C-05", "U2", "重开后仍显示旧地点（另一用户）", "功能 C", preconditions="唯一《读书会》"),
        ccase("C-06", "U3", "提示消失太快", "功能 D", preconditions="自己的资料"),
    ]
    verdicts = [
        make_verdict(
            "C-01",
            user_id="U1",
            result="FAIL",
            evidence=[ev("cp1", 0, "初始"), ev("cp2", 1, "错位")],
            issue=make_issue(
                category="functional",
                signature="sig-a",
                title="切换后写入另一条笔记",
                priority="P2",  # must be recomputed from category -> P1
            ),
        ),
        make_verdict(
            "C-02",
            user_id="U2",
            result="FAIL",
            evidence=[ev("cp1", 0, "初始2"), ev("cp2", 1, "错位2")],
            issue=make_issue(category="functional", signature="sig-a", title="后续不同标题"),
        ),
        make_verdict(
            "C-03",
            user_id="U2",
            result="FAIL",
            evidence=[ev("cp1", 0, "初始3"), ev("cp2", 1, "结果3")],
            issue=make_issue(category="functional", signature="sig-d", title="另一功能问题"),
        ),
        make_verdict(
            "C-04",
            user_id="U1",
            result="FAIL",
            evidence=[ev("cp1", 0, "原文东门"), ev("cp2", 1, "重开仍旧")],
            issue=make_issue(
                category="data_loss",
                signature="sig-b",
                title="重开后仍显示旧地点",
                impact="地点未保存，用户走错门",
            ),
        ),
        make_verdict(
            "C-05",
            user_id="U2",
            result="FAIL",
            evidence=[ev("cp1", 0, "原文东门2"), ev("cp2", 1, "重开仍旧2")],
            issue=make_issue(
                category="data_loss",
                signature="sig-b",
                title="重开后仍显示旧地点（另一用户）",
            ),
        ),
        make_verdict(
            "C-06",
            user_id="U3",
            result="FAIL",
            evidence=[ev("cp1", 0, "提示出现"), ev("cp2", 1, "提示消失")],
            issue=make_issue(category="ux", signature="sig-c", title="提示消失太快"),
        ),
    ]
    sessions = {}
    for item in verdicts:
        case_id = item["case_id"]
        step1_offset = 5.0 if case_id == "C-04" else 4.0
        sessions[case_id] = {
            "user_id": item["user_id"],
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": f"{case_id} 初始界面"},
                {
                    "step": 1,
                    "offset_s": step1_offset,
                    "action": {"type": "fill", "target": "e1", "text": "周六在北门集合"},
                    "text": f"{case_id} 操作后的界面",
                },
            ],
        }
    run_dir = make_run(tmp_path, run_id="r-issues", plan=plan, verdicts=verdicts, sessions=sessions)
    report = build_run_report(run_dir)

    issues = report["issues"]
    assert [i["id"] for i in issues] == ["I-01", "I-02", "I-03", "I-04"]
    by_sig = {i["signature"]: i for i in issues}
    assert by_sig["sig-b"]["id"] == "I-01"
    assert by_sig["sig-b"]["priority"] == "P0"
    assert by_sig["sig-b"]["category"] == "data_loss"
    assert by_sig["sig-a"]["id"] == "I-02"
    assert by_sig["sig-a"]["priority"] == "P1"  # from PRIORITY_BY_CATEGORY, not raw P2
    assert by_sig["sig-d"]["id"] == "I-03"
    assert by_sig["sig-c"]["id"] == "I-04"
    assert by_sig["sig-c"]["priority"] == "P2"

    loss = by_sig["sig-b"]
    assert loss["issue_id"] == "I-01"
    assert loss["severity"] == "P0"
    assert loss["title"] == "重开后仍显示旧地点"  # first title wins
    assert loss["affected_cases"] == ["C-04", "C-05"]  # plan order
    assert loss["affected_users"] == ["U1", "U2"]  # deduped, stable
    assert loss["observation_count"] == 2
    assert loss["evidence"] == ["E07", "E08", "E09", "E10"]
    assert loss["feature"] == "功能 C"
    assert loss["features"] == ["功能 C"]
    assert loss["trigger_condition"] == "唯一《读书会》"
    assert loss["recommendation"]
    assert loss["retest_method"]
    assert "tapjury retest" in loss["retest_method"]
    assert "--case C-04 --case C-05" in loss["retest_method"]
    assert loss["handled"] is False
    assert loss["status"] == "open"
    assert loss["retest"] is None
    assert [(s["step"], s["evidence_id"], s["offset_s"]) for s in loss["repro_steps"]] == [
        (0, "E07", 0.0),
        (1, "E08", 5.0),
        (0, "E09", 0.0),
        (1, "E10", 4.0),
    ]
    assert "在「笔记正文」填写“周六在北门集合”" in loss["repro_steps"][1]["text"]
    assert "重开仍旧" in loss["repro_steps"][1]["text"]

    switch_issue = by_sig["sig-a"]
    assert switch_issue["affected_cases"] == ["C-01", "C-02"]
    assert switch_issue["observation_count"] == 2
    assert switch_issue["title"] == "切换后写入另一条笔记"
    assert switch_issue["trigger_condition"] == "《行程》与《采购》"
    assert switch_issue["repro_steps"][1]["offset_s"] == 4.0

    # Same priority P1: two affected users (I-02) sorts before one user (I-03).
    assert issues.index(switch_issue) < issues.index(by_sig["sig-d"])
    # All cases point at the right issue ids.
    cases = {c["case_id"]: c for c in report["cases"]}
    assert cases["C-04"]["issue_ids"] == ["I-01"]
    assert cases["C-05"]["issue_ids"] == ["I-01"]
    assert cases["C-01"]["issue_ids"] == ["I-02"]
    assert cases["C-02"]["issue_ids"] == ["I-02"]
    assert cases["C-03"]["issue_ids"] == ["I-03"]
    assert cases["C-06"]["issue_ids"] == ["I-04"]

    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert md.index("I-01") < md.index("I-02") < md.index("I-03") < md.index("I-04")
    assert "+05s" in md and "+04s" in md


def test_issue_evidence_excludes_ux_evidence_but_case_keeps_it(tmp_path: Path) -> None:
    plan = three_case_plan()
    plan["cases"] = [plan["cases"][2]]
    verdict = make_verdict(
        "N-03",
        user_id="U3",
        result="FAIL",
        evidence=[ev("initial_state", 0, "原文东门"), ev("reopen_view", 4, "重开仍旧")],
        issue=make_issue(),
        ux_findings=[{"title": "保存提示不醒目", "detail": "没看到已保存", "step": 2}],
    )
    sessions = {
        "N-03": {
            "user_id": "U3",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "读书会 周六在东门集合"},
                {"step": 2, "offset_s": 2.0, "text": "保存提示很小"},
                {"step": 4, "offset_s": 5.0, "text": "读书会 周六在东门集合"},
            ],
        }
    }
    run_dir = make_run(
        tmp_path, run_id="r-ux-evidence", plan=plan, verdicts=[verdict], sessions=sessions
    )
    report = build_run_report(run_dir)

    assert [(e["id"], e["checkpoint"]) for e in report["evidence"]] == [
        ("E01", "initial_state"),
        ("E02", "ux_finding"),
        ("E03", "reopen_view"),
    ]
    issue = report["issues"][0]
    assert issue["evidence"] == ["E01", "E03"]
    assert [s["evidence_id"] for s in issue["repro_steps"]] == ["E01", "E03"]
    case = report["cases"][0]
    assert case["evidence"] == ["E01", "E02", "E03"]
    assert case["issue_ids"] == ["I-01"]
    assert case["ux_finding_ids"] == ["U-01"]
    assert report["ux_findings"][0]["evidence_id"] == "E02"


def test_handled_toggle_never_changes_result_status_or_counts(tmp_path: Path) -> None:
    run_dir = standard_buggy_run(tmp_path, run_id="r-handled")
    baseline = build_run_report(run_dir)
    baseline_counts = dict(baseline["counts"])

    (run_dir / "handled.json").write_text(
        json.dumps(
            {"I-01": {"handled": True, "updated_at": "2026-12-22T00:00:05Z"}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    report = build_run_report(run_dir)
    assert report["counts"] == baseline_counts
    assert report["counts"]["fail"] == 1
    assert report["counts"]["pass"] == 2
    issue = report["issues"][0]
    assert issue["handled"] is True
    assert issue["status"] == "open"
    assert issue["retest"] is None
    n03 = next(c for c in report["cases"] if c["case_id"] == "N-03")
    assert n03["result"] == "FAIL"
    assert n03["issue_ids"] == ["I-01"]

    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "- [x] I-01" in md
    assert "待复测" in md
    assert "不改变 FAIL 结论" in md

    # Unticking restores checkbox and still never changes result/status semantics.
    (run_dir / "handled.json").write_text(
        json.dumps({"I-01": {"handled": False, "updated_at": "2026-12-22T00:00:06Z"}}),
        encoding="utf-8",
    )
    report_off = build_run_report(run_dir)
    assert report_off["issues"][0]["handled"] is False
    assert report_off["issues"][0]["status"] == "open"
    assert report_off["counts"] == baseline_counts
    md_off = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "- [ ] I-01" in md_off

    # Malformed handled.json must be treated as unchecked, never crash or flip a verdict.
    (run_dir / "handled.json").write_text("{bad json", encoding="utf-8")
    report_bad = build_run_report(run_dir)
    assert report_bad["issues"][0]["handled"] is False
    assert report_bad["counts"] == baseline_counts
    assert report_bad["cases"][0]["result"] == "PASS"


def test_ux_findings_are_numbered_separately_and_do_not_affect_results(tmp_path: Path) -> None:
    plan = three_case_plan()
    plan["cases"] = [plan["cases"][0]]
    verdict = make_verdict(
        "N-01",
        user_id="U1",
        result="PASS",
        evidence=[ev("reread_view", 0, "再次进入读到正文")],
        ux_findings=[
            {"title": "找不到新建入口", "detail": "来回滚动两次才找到", "step": 1},
            {"title": "提示消失太快", "detail": "看不清保存反馈", "step": None},
        ],
    )
    sessions = {
        "N-01": {
            "user_id": "U1",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "出门清单 正文"},
                {"step": 1, "offset_s": 3.0, "text": "寻找按钮"},
            ],
        }
    }
    run_dir = make_run(
        tmp_path,
        run_id="r-ux",
        plan=plan,
        verdicts=[verdict],
        sessions=sessions,
        handled={"U-01": True},
    )
    report = build_run_report(run_dir)

    assert report["counts"] == {
        "must_total": 1,
        "attempted": 1,
        "conclusive": 1,
        "pass": 1,
        "fail": 0,
        "blocked": 0,
        "not_run": 0,
    }
    assert report["issues"] == []
    assert report["cases"][0]["result"] == "PASS"
    ux = report["ux_findings"]
    assert [(u["id"], u["case_id"], u["step"], u["evidence_id"], u["handled"]) for u in ux] == [
        ("U-01", "N-01", 1, "E02", True),
        ("U-02", "N-01", None, None, False),
    ]
    assert ux[0]["title"] == "找不到新建入口"
    assert ux[0]["detail"] == "来回滚动两次才找到"
    assert [e["id"] for e in report["evidence"]] == ["E01", "E02"]
    assert report["cases"][0]["ux_finding_ids"] == ["U-01", "U-02"]

    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "### 体验观察" in md
    assert "- [x] U-01" in md
    assert "- [ ] U-02" in md
    assert "无可用证据步骤" in md
    assert "U-01 不再" not in md


def test_all_report_text_is_redacted_with_safety_literals(tmp_path: Path) -> None:
    secrets = [
        "SECRET_LITERAL",
        "机密短语",
        "alice@example.com",
        "bob@example.com",
        "/Users/alice/private",
        "sk-abcdefghijklmnop1234",
        "abc.def.ghi",
    ]
    plan = three_case_plan(redact=["SECRET_LITERAL", "机密短语"])
    plan["cases"] = [plan["cases"][2]]
    plan["cases"][0]["title"] = "重开 SECRET_LITERAL 后丢失 alice@example.com"
    verdict = make_verdict(
        "N-03",
        user_id="U3",
        result="FAIL",
        reason="路径 /Users/alice/private 邮箱 bob@example.com SECRET_LITERAL",
        evidence=[
            ev("initial_state", 0, "初始"),
            ev("save_feedback", 3, "看到 sk-abcdefghijklmnop1234 Bearer abc.def.ghi"),
            ev("reopen_view", 6, "重开后仍是旧内容 /Users/alice/private"),
        ],
        issue=make_issue(
            title="保存 SECRET_LITERAL 后重开旧内容 alice@example.com",
            impact="影响 /Users/alice/private 和 bob@example.com",
            expected="读到 SECRET_LITERAL 最新地点",
            actual="显示旧地点 sk-abcdefghijklmnop1234",
            fix_goal="修复机密短语后保证保密",
        ),
        ux_findings=[
            {"title": "提示含 alice@example.com", "detail": "detail bob@example.com", "step": 4}
        ],
    )
    sessions = {
        "N-03": {
            "user_id": "U3",
            "steps": [
                {"step": 0, "offset_s": 0.0, "text": "读书会 周六在东门集合"},
                {
                    "step": 3,
                    "offset_s": 6.0,
                    "action": {"type": "fill", "target": "e1", "text": "机密短语 alice@example.com"},
                    "text": "读书会 /Users/alice/private 已保存",
                },
                {"step": 4, "offset_s": 7.0, "text": "提示出现"},
                {"step": 6, "offset_s": 15.0, "text": "读书会 周六在东门集合"},
            ],
        }
    }
    run_dir = make_run(
        tmp_path,
        run_id="r-redact",
        plan=plan,
        verdicts=[verdict],
        sessions=sessions,
    )
    report = build_run_report(run_dir)

    json_text = (run_dir / "report.json").read_text(encoding="utf-8")
    md_text = (run_dir / "report.md").read_text(encoding="utf-8")
    for secret in secrets:
        assert secret not in json_text, f"report.json leaked {secret}"
        assert secret not in md_text, f"report.md leaked {secret}"
    assert "[redacted]" in json_text
    assert "[redacted-email]" in json_text
    assert "[redacted-secret]" in json_text
    assert "~" in json_text
    assert "[redacted-email]" in md_text  # placeholder preserved through MD escaping
    assert report["safety"]["redact_literal_count"] == 2
    # Repro steps also use redacted trace action text.
    repro_text = " ".join(step["text"] for step in report["issues"][0]["repro_steps"])
    for secret in secrets:
        assert secret not in repro_text
    assert "[redacted]" in repro_text
    assert "机密短语" not in repro_text


def test_sessions_summary_counts_screenshots_and_steps(tmp_path: Path) -> None:
    run_dir = standard_buggy_run(tmp_path, run_id="r-sessions")
    report = build_run_report(run_dir)

    sessions = {s["case_id"]: s for s in report["sessions"]}
    assert list(sessions) == ["N-01", "N-02", "N-03"]
    assert sessions["N-01"]["status"] == "finished"
    assert sessions["N-01"]["steps"] == 4
    assert sessions["N-01"]["screenshot_count"] == 5
    assert sessions["N-01"]["trace"] == "sessions/N-01/trace.jsonl"
    assert sessions["N-03"]["steps"] == 6
    assert sessions["N-03"]["screenshot_count"] == 3  # closed step has no screenshot
    assert sessions["N-03"]["user_id"] == "U3"
    for case in report["cases"]:
        assert case["trace"] == f"sessions/{case['case_id']}/trace.jsonl"

    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "### 会话与轨迹" in md
    assert "截图 3 张" in md
    assert "[sessions/N-03/trace.jsonl](sessions/N-03/trace.jsonl)" in md
