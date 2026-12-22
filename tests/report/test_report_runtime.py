"""T-037 B6: report build records actual run.json model_mode (never inferred from plan)."""
from __future__ import annotations

import json
from pathlib import Path

from report_fixtures import standard_buggy_run
from tapjury.report import build_run_report


def _with_model_mode(run_dir: Path, mode: str | None) -> None:
    meta_path = run_dir / "run.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if mode is None:
        meta.pop("model_mode", None)
        meta.pop("runtime", None)
    else:
        meta["model_mode"] = mode
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_report_build_outputs_runtime_model_mode_from_run_json(tmp_path: Path) -> None:
    for mode, run_id in (
        ("deepseek", "r-runtime-deepseek"),
        ("deepseek+jev", "r-runtime-jev"),
        (None, "r-runtime-absent"),
    ):
        run_dir = standard_buggy_run(tmp_path / run_id, run_id=run_id)
        _with_model_mode(run_dir, mode)
        report = build_run_report(run_dir)
        stored = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
        assert stored["runtime"] == report["runtime"]
        assert report["runtime"]["executor"] == "local-chrome"
        if mode is None:
            assert "model_mode" not in report["runtime"]
            dumped = json.dumps(report["runtime"], ensure_ascii=False).lower()
            assert "deepseek" not in dumped and "jev" not in dumped
        else:
            assert report["runtime"]["model_mode"] == mode
        md = (run_dir / "report.md").read_text(encoding="utf-8")
        if mode == "deepseek":
            assert "实际模式与执行位置：本地隔离 Chrome · DeepSeek" in md
        elif mode == "deepseek+jev":
            assert "实际模式与执行位置：本地隔离 Chrome · DeepSeek + Jev" in md
        else:
            assert "实际模式与执行位置：本地隔离 Chrome · 模型模式未记录" in md
        # Existing report data remains intact.
        assert report["counts"]["must_total"] == 3
        assert report["counts"]["fail"] == 1


def test_report_build_renders_unknown_but_safe_model_mode_verbatim(tmp_path: Path) -> None:
    run_dir = standard_buggy_run(tmp_path / "r-runtime-custom-mode", run_id="r-runtime-custom-mode")
    _with_model_mode(run_dir, "custom-model-v2")
    report = build_run_report(run_dir)
    assert report["runtime"]["model_mode"] == "custom-model-v2"
    md = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "实际模式与执行位置：本地隔离 Chrome · custom-model-v2" in md


def test_report_build_preserves_explicit_runtime_executor_and_ignores_bad_mode(tmp_path: Path) -> None:
    run_dir = standard_buggy_run(tmp_path / "r-runtime-custom", run_id="r-runtime-custom")
    meta_path = run_dir / "run.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["runtime"] = {"executor": "cloud-isolated-chrome"}
    meta["model_mode"] = "bad value with spaces/secret"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = build_run_report(run_dir)
    assert report["runtime"]["executor"] == "cloud-isolated-chrome"
    assert "model_mode" not in report["runtime"]
