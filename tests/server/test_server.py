from __future__ import annotations

import http.client
import json
import os
import socket
import sys
import threading
import time
import types
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from tapjury.server import app as server_app
from tapjury.server import ServerConfig, create_server, serve_main
from tapjury.shared.live import LiveJournal
from tapjury.shared.models import Plan


def sample_plan_dict() -> dict:
    return {
        "schema_version": 1,
        "plan_id": "server-demo",
        "target": {
            "name": "本地笔记",
            "entry": "http://127.0.0.1:8765/",
            "version": "B",
            "platform": "web",
            "environment": "local",
            "seed_scheme": "url-query-b64json",
        },
        "users": [
            {"user_id": "U1", "name": "新手", "persona": "谨慎，先读提示", "seed": {"notes": []}},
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
            }
        ],
        "safety": {"environment": "local", "allow_irreversible": False, "redact": []},
    }


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _make_run(
    runs_dir: Path,
    run_id: str,
    *,
    status: str = "completed",
    finished: bool = True,
    events: int = 3,
    with_live: bool = True,
    report: dict | None = None,
    retest_of: dict | None = None,
    started_at: str = "2026-12-22T03:00:00Z",
    with_report: bool = True,
) -> Path:
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "schema_version": 1,
        "run_id": run_id,
        "plan_id": "server-demo",
        "tapjury_version": "0.1.0",
        "product": {"name": "本地笔记", "version": "B", "platform": "web", "entry": "http://127.0.0.1:8765/", "environment": "local"},
        "started_at": started_at,
        "finished_at": "2026-12-22T03:01:00Z" if finished else None,
        "status": status,
        "stop_reason": None,
        "retest_of": retest_of,
        "cases_planned": ["N-01"],
        "cases_run": ["N-01"],
    }
    _write_json(run_dir / "run.json", meta)
    _write_json(run_dir / "plan.json", sample_plan_dict())
    (run_dir / "evidence" / "N-01").mkdir(parents=True, exist_ok=True)
    (run_dir / "evidence" / "N-01" / "step-0000.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
    if with_live:
        journal = LiveJournal(run_dir, run_id)
        for index in range(events):
            journal.emit("status" if index else "run_started", case_id=None if index == 0 else "N-01", data={"n": index})
        journal.close()
    if with_report:
        report_data = report or {
            "schema_version": 1,
            "run_id": run_id,
            "counts": {"must_total": 1, "attempted": 1, "conclusive": 1, "pass": 1, "fail": 0, "blocked": 0, "not_run": 0},
            "issues": [{"id": "I-01", "title": "示例问题"}],
            "ux_findings": [{"id": "U-01", "title": "示例体验观察"}],
            "comparison": [],
        }
        _write_json(run_dir / "report.json", report_data)
    return run_dir


@pytest.fixture()
def env(tmp_path: Path):
    web_dir = tmp_path / "web"
    (web_dir / "site").mkdir(parents=True)
    (web_dir / "live" / "assets").mkdir(parents=True)
    (web_dir / "report" / "assets").mkdir(parents=True)
    (web_dir / "assets" / "brand").mkdir(parents=True)
    (web_dir / "site" / "index.html").write_text("<!doctype html><title>TapJury</title>site", encoding="utf-8")
    (web_dir / "live" / "live.html").write_text("<!doctype html><title>live</title>", encoding="utf-8")
    (web_dir / "report" / "report.html").write_text("<!doctype html><title>report</title>", encoding="utf-8")
    (web_dir / "assets" / "tokens.css").write_text(":root{--bg:#F8F8F4}", encoding="utf-8")
    (web_dir / "assets" / "brand" / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (web_dir / "live" / "assets" / "live.js").write_text("// live", encoding="utf-8")
    (web_dir / "report" / "assets" / "report.js").write_text("// report", encoding="utf-8")
    (web_dir / "report" / "report.js").write_text("// side-by-side report js", encoding="utf-8")
    (web_dir / "report" / "report.css").write_text("/* report css */", encoding="utf-8")
    (web_dir / "live" / "live.js").write_text("// side-by-side live js", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("top-secret", encoding="utf-8")

    runs_dir = tmp_path / "runs"
    completed = _make_run(runs_dir, "r-20261222T030000Z-aaaa", started_at="2026-12-22T03:00:00Z")
    running = _make_run(
        runs_dir, "r-20261222T040000Z-bbbb", status="error", finished=False, events=1, with_report=False, started_at="2026-12-22T04:00:00Z"
    )
    old = _make_run(
        runs_dir, "r-20261222T010000Z-cccc", with_live=False, started_at="2026-12-22T01:00:00Z", report={"schema_version": 1, "run_id": "r-20261222T010000Z-cccc", "counts": {"must_total": 1}, "issues": [], "ux_findings": [], "comparison": []}
    )
    (completed / "browser" / "N-01").mkdir(parents=True)
    (completed / "browser" / "N-01" / "secret.txt").write_text("profile", encoding="utf-8")
    replay_dir = tmp_path / "replay"
    _make_run(replay_dir.parent, "replay-demo", started_at="2026-12-22T02:00:00Z")
    # move into replay_dir layout: replay dir itself is the run dir
    replay_dir.mkdir(parents=True, exist_ok=True)
    src = tmp_path / "replay-demo"
    for item in src.iterdir():
        item.rename(replay_dir / item.name)
    src.rmdir()
    _write_json(replay_dir / "run.json", {**json.loads((replay_dir / "run.json").read_text()), "run_id": "replay-demo"})

    config = ServerConfig(
        host="127.0.0.1",
        port=0,
        runs_dir=runs_dir,
        allow_remote=False,
        replay_dir=replay_dir,
        web_dir=web_dir,
    )
    srv = create_server(config)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        yield types.SimpleNamespace(
            base=base,
            config=config,
            server=srv,
            completed=completed,
            running=running,
            old=old,
            replay=replay_dir,
            runs_dir=runs_dir,
            web_dir=web_dir,
            tmp=tmp_path,
        )
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=2)


def _request(env, method: str, path: str, body: dict | None = None, headers: dict[str, str] | None = None):
    split = urlsplit(env.base)
    conn = http.client.HTTPConnection(split.hostname, split.port, timeout=15)
    try:
        payload = None
        request_headers = dict(headers or {})
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=payload, headers=request_headers)
        response = conn.getresponse()
        raw = response.read()
        return response.status, dict(response.getheaders()), raw
    finally:
        conn.close()


def _json(env, method: str, path: str, body: dict | None = None):
    status, _headers, raw = _request(env, method, path, body)
    return status, json.loads(raw.decode("utf-8"))


def test_health_and_host_guard(env) -> None:
    status, data = _json(env, "GET", "/api/health")
    assert status == 200 and data["ok"] is True
    assert data["allow_remote"] is False
    status, _headers, _raw = _request(env, "GET", "/api/health", headers={"Host": "evil.example"})
    assert status == 403
    status, _headers, _raw = _request(env, "POST", "/api/runs", {"plan": sample_plan_dict()}, headers={"Host": "evil.example"})
    assert status == 403


def test_static_pages_assets_and_traversal(env) -> None:
    status, headers, raw = _request(env, "GET", "/")
    assert status == 200 and b"site" in raw and "text/html" in headers["Content-Type"]
    status, _headers, raw = _request(env, "GET", "/live/r-20261222T030000Z-aaaa")
    assert status == 200 and b"live" in raw
    status, _headers, raw = _request(env, "GET", "/report/r-20261222T030000Z-aaaa")
    assert status == 200 and b"report" in raw
    # Side-by-side page assets must not be shadowed by the /report/<run_id> route.
    status, headers, raw = _request(env, "GET", "/report/report.js")
    assert status == 200 and "javascript" in headers["Content-Type"] and b"side-by-side report js" in raw
    status, headers, _raw = _request(env, "GET", "/report/report.css")
    assert status == 200 and "text/css" in headers["Content-Type"]
    status, headers, raw = _request(env, "GET", "/live/live.js")
    assert status == 200 and "javascript" in headers["Content-Type"] and b"side-by-side live js" in raw
    # LIVE page references /live/assets/live.js -> web/live/live.js
    status, headers, raw = _request(env, "GET", "/live/assets/live.js")
    assert status == 200 and "javascript" in headers["Content-Type"] and b"side-by-side live js" in raw
    status, headers, _raw = _request(env, "GET", "/live/assets/live.css")
    assert status == 404
    status, headers, _raw = _request(env, "GET", "/assets/tokens.css")
    assert status == 200 and "text/css" in headers["Content-Type"]
    status, headers, _raw = _request(env, "GET", "/favicon.ico")
    assert status == 200 and headers["Content-Type"] == "image/svg+xml"
    status, _headers, raw = _request(env, "GET", "/live/assets/live.js")
    assert status == 200 and b"live" in raw
    for bad in [
        "/assets/..%2f..%2fsecret.txt",
        "/assets/%2e%2e/secret.txt",
        "/live/..%2fsecret",
        "/report/bad..id",
        "/assets/missing.css",
    ]:
        status, _headers, _raw = _request(env, "GET", bad)
        assert status == 404, bad


def test_runs_listing_and_detail(env) -> None:
    status, data = _json(env, "GET", "/api/runs")
    assert status == 200
    runs = {item["run_id"]: item for item in data["runs"]}
    assert runs["r-20261222T030000Z-aaaa"]["status"] == "completed"
    assert runs["r-20261222T030000Z-aaaa"]["source"] == "run"
    assert runs["r-20261222T030000Z-aaaa"]["has_live"] is True
    assert runs["r-20261222T030000Z-aaaa"]["must_total"] == 1
    assert runs["r-20261222T040000Z-bbbb"]["status"] == "running"
    assert runs["r-20261222T040000Z-bbbb"]["has_report"] is False
    assert runs["replay-demo"]["source"] == "replay"
    assert data["runs"][0]["started_at"] >= data["runs"][-1]["started_at"]

    status, detail = _json(env, "GET", "/api/runs/r-20261222T030000Z-aaaa")
    assert status == 200 and detail["status"] == "completed" and detail["pending"] is False
    assert detail["live"] == {"available": True, "last_seq": 3}
    assert detail["report_available"] is True
    assert detail["counts"]["must_total"] == 1
    status, detail = _json(env, "GET", "/api/runs/r-20261222T040000Z-bbbb")
    assert status == 200 and detail["status"] == "running"
    status, detail = _json(env, "GET", "/api/runs/replay-demo")
    assert status == 200 and detail["source"] == "replay"
    status, _data = _json(env, "GET", "/api/runs/unknown-run")
    assert status == 404


def test_run_files_allowlist(env) -> None:
    status, _headers, raw = _request(env, "GET", "/runs/r-20261222T030000Z-aaaa/report.json")
    assert status == 200 and json.loads(raw)["run_id"]
    status, headers, raw = _request(env, "GET", "/runs/r-20261222T030000Z-aaaa/evidence/N-01/step-0000.png")
    assert status == 200 and headers["Content-Type"] == "image/png" and raw.startswith(b"\x89PNG")
    status, _headers, _raw = _request(env, "GET", "/runs/r-20261222T030000Z-aaaa/run.json")
    assert status == 200
    for bad in [
        "/runs/r-20261222T030000Z-aaaa/browser/N-01/secret.txt",
        "/runs/r-20261222T030000Z-aaaa/evidence/..%2f..%2frun.json",
        "/runs/r-20261222T030000Z-aaaa/missing.txt",
        "/runs/unknown/run.json",
    ]:
        status, _headers, _raw = _request(env, "GET", bad)
        assert status == 404, bad


def test_sse_replays_and_closes(env) -> None:
    status, headers, raw = _request(env, "GET", "/api/runs/r-20261222T030000Z-aaaa/events?since=0")
    assert status == 200 and "text/event-stream" in headers["Content-Type"]
    text = raw.decode("utf-8")
    assert "id: 1\n" in text and "id: 2\n" in text and "id: 3\n" in text
    assert "event: live\n" in text
    assert "event: closed\n" in text and '"last_seq": 3' in text
    status, _headers, raw = _request(env, "GET", "/api/runs/r-20261222T030000Z-aaaa/events?since=2")
    text = raw.decode("utf-8")
    assert "id: 2\n" not in text and "id: 3\n" in text
    status, _headers, raw = _request(env, "GET", "/api/runs/r-20261222T030000Z-aaaa/events?since=x")
    assert status == 400


def test_sse_unavailable_for_old_run_and_404(env) -> None:
    status, _headers, raw = _request(env, "GET", "/api/runs/r-20261222T010000Z-cccc/events?since=0")
    assert status == 200
    text = raw.decode("utf-8")
    assert "event: unavailable\n" in text
    status, _data = _json(env, "GET", "/api/runs/nope/events")
    assert status == 404


def test_post_runs_starts_pending_and_spawns(env, monkeypatch) -> None:
    spawned: list[tuple[Path, str]] = []

    def fake_spawn(config, plan_path, run_id, max_steps=None, env_extra=None):
        spawned.append((Path(plan_path), run_id))

    monkeypatch.setattr(server_app, "spawn_plan_run", fake_spawn)
    status, data = _json(env, "POST", "/api/runs", {"plan": sample_plan_dict()})
    assert status == 202
    run_id = data["run_id"]
    assert data["status"] == "queued"
    assert data["live_url"] == f"/live/{run_id}"
    assert data["report_url"] == f"/report/{run_id}"
    assert spawned and spawned[0][1] == run_id and spawned[0][0].is_file()
    status, detail = _json(env, "GET", f"/api/runs/{run_id}")
    assert status == 200 and detail["status"] == "queued" and detail["pending"] is True
    status, listing = _json(env, "GET", "/api/runs")
    assert any(item["run_id"] == run_id and item["status"] == "queued" for item in listing["runs"])

    # Runner starts writing artifacts: detail switches to running, then completed.
    run_dir = env.runs_dir / run_id
    _write_json(
        run_dir / "run.json",
        {"schema_version": 1, "run_id": run_id, "started_at": "2026-12-22T05:00:00Z", "finished_at": None, "status": "error", "product": {"name": "本地笔记"}, "cases_planned": ["N-01"]},
    )
    journal = LiveJournal(run_dir, run_id)
    journal.emit("run_started", data={"must_total": 1})
    journal.close()
    status, detail = _json(env, "GET", f"/api/runs/{run_id}")
    assert detail["status"] == "running" and detail["pending"] is False
    assert detail["live"] == {"available": True, "last_seq": 1}
    _write_json(
        run_dir / "run.json",
        {"schema_version": 1, "run_id": run_id, "started_at": "2026-12-22T05:00:00Z", "finished_at": "2026-12-22T05:00:10Z", "status": "completed", "product": {"name": "本地笔记"}, "cases_planned": ["N-01"]},
    )
    status, detail = _json(env, "GET", f"/api/runs/{run_id}")
    assert detail["status"] == "completed"


def test_post_runs_rejects_invalid_plans(env, monkeypatch) -> None:
    monkeypatch.setattr(server_app, "spawn_plan_run", lambda *a, **k: None)
    bad = sample_plan_dict()
    bad["cases"] = []
    status, data = _json(env, "POST", "/api/runs", {"plan": bad})
    assert status == 400 and data["code"] == "invalid_plan"
    remote = sample_plan_dict()
    remote["target"]["entry"] = "https://example.com/"
    status, data = _json(env, "POST", "/api/runs", {"plan": remote})
    assert status == 400 and data["code"] == "invalid_plan"
    desktop = sample_plan_dict()
    desktop["target"]["platform"] = "desktop"
    status, data = _json(env, "POST", "/api/runs", {"plan": desktop})
    assert status == 400 and data["code"] == "platform_not_supported"
    status, data = _json(env, "POST", "/api/runs", {})
    assert status == 400 and data["code"] == "invalid_request"


def _fake_planner(plan: Plan | None = None, *, blocked: str | None = None, error: str | None = None):
    module = types.ModuleType("tapjury.core.planner")

    class PlannerError(Exception):
        pass

    class PlannerBlocked(Exception):
        pass

    calls: list[dict] = []

    def auto_plan(url, *, user_count=3, include=None, exclude=None, allow_remote=False, model_config=None, require_public_ips=False):
        calls.append({"url": url, "user_count": user_count, "include": include, "exclude": exclude, "allow_remote": allow_remote, "model_config": model_config, "require_public_ips": require_public_ips})
        if blocked:
            raise PlannerBlocked(blocked)
        if error:
            raise PlannerError(error)
        return plan

    module.PlannerError = PlannerError  # type: ignore[attr-defined]
    module.PlannerBlocked = PlannerBlocked  # type: ignore[attr-defined]
    module.auto_plan = auto_plan  # type: ignore[attr-defined]
    module._calls = calls  # type: ignore[attr-defined]
    return module


def test_post_analyze_validation_and_success(env, monkeypatch) -> None:
    status, data = _json(env, "POST", "/api/analyze", {})
    assert status == 400 and data["code"] == "invalid_url"
    status, data = _json(env, "POST", "/api/analyze", {"url": "http://127.0.0.1:8765/", "app": "textedit"})
    assert status == 400 and data["code"] == "app_not_supported"
    status, data = _json(env, "POST", "/api/analyze", {"url": "https://example.com/"})
    assert status == 403 and data["code"] == "remote_not_allowed"
    status, data = _json(env, "POST", "/api/analyze", {"url": "http://127.0.0.1:8765/", "user_count": 6})
    assert status == 400 and data["code"] == "invalid_user_count"
    status, data = _json(env, "POST", "/api/analyze", {"url": "http://127.0.0.1:8765/", "include": "oops"})
    assert status == 400 and data["code"] == "invalid_include"

    plan = Plan.from_dict(sample_plan_dict())
    fake = _fake_planner(plan)
    monkeypatch.setitem(sys.modules, "tapjury.core.planner", fake)
    status, data = _json(env, "POST", "/api/analyze", {"url": "http://127.0.0.1:8765/", "user_count": 2, "exclude": ["搜索"]})
    assert status == 200
    assert fake._calls[-1] == {"url": "http://127.0.0.1:8765/", "user_count": 2, "include": None, "exclude": ["搜索"], "allow_remote": False, "model_config": None, "require_public_ips": False}
    assert data["analysis_id"].startswith("an-")
    assert data["preview"]["cases"][0]["case_id"] == "N-01"
    assert data["preview"]["users"][0]["user_id"] == "U1"
    assert (env.config.analyses_dir / f"{data['analysis_id']}.json").is_file()
    monkeypatch.setattr(server_app, "spawn_plan_run", lambda *a, **k: None)
    status, run = _json(env, "POST", "/api/runs", {"analysis_id": data["analysis_id"]})
    assert status == 202 and run["run_id"].startswith("r-")

    monkeypatch.setitem(sys.modules, "tapjury.core.planner", _fake_planner(blocked="模型不可用：未配置"))
    status, data = _json(env, "POST", "/api/analyze", {"url": "http://127.0.0.1:8765/"})
    assert status == 503 and data["code"] == "planner_blocked"
    monkeypatch.setitem(sys.modules, "tapjury.core.planner", _fake_planner(error="无法生成合法计划"))
    status, data = _json(env, "POST", "/api/analyze", {"url": "http://127.0.0.1:8765/"})
    assert status == 422 and data["code"] == "planner_error"

    monkeypatch.setitem(sys.modules, "tapjury.core.planner", None)
    status, data = _json(env, "POST", "/api/analyze", {"url": "http://127.0.0.1:8765/"})
    assert status == 501 and data["code"] == "planner_unavailable"


def test_stop_handle_retest_and_retests(env, monkeypatch) -> None:
    rid = "r-20261222T030000Z-aaaa"
    running_id = "r-20261222T040000Z-bbbb"
    # Running run: stop writes control.json.
    status, data = _json(env, "POST", f"/api/runs/{running_id}/stop", {"case_id": None})
    assert status == 200 and data == {"ok": True, "case_id": None}
    control = json.loads((env.running / "control.json").read_text(encoding="utf-8"))
    assert control["action"] == "stop_all" and control["case_id"] is None and control["source"] == "web"
    status, data = _json(env, "POST", f"/api/runs/{running_id}/stop", {"case_id": "N-01"})
    assert status == 200
    control = json.loads((env.running / "control.json").read_text(encoding="utf-8"))
    assert control["action"] == "stop_case" and control["case_id"] == "N-01"
    status, data = _json(env, "POST", f"/api/runs/{running_id}/stop", {"case_id": "../x"})
    assert status == 400
    # Finished run: harmless no-op, no control.json written (U-10).
    status, data = _json(env, "POST", f"/api/runs/{rid}/stop", {"case_id": None})
    assert status == 200 and data.get("already_finished") is True
    assert not (env.completed / "control.json").exists()
    status, data = _json(env, "POST", "/api/runs/replay-demo/stop", {"case_id": None})
    assert status == 404

    rebuilt: list[Path] = []
    monkeypatch.setattr(server_app, "rebuild_report", lambda run_dir: rebuilt.append(Path(run_dir)) or {})
    status, data = _json(env, "POST", f"/api/runs/{rid}/handle", {"issue_id": "I-01", "handled": True})
    assert status == 200 and data == {"ok": True, "issue_id": "I-01", "handled": True}
    handled = json.loads((env.completed / "handled.json").read_text(encoding="utf-8"))
    assert handled["I-01"]["handled"] is True and handled["I-01"]["updated_at"]
    assert rebuilt and rebuilt[-1] == env.completed
    status, data = _json(env, "POST", f"/api/runs/{rid}/handle", {"issue_id": "U-01", "handled": False})
    assert status == 200
    status, data = _json(env, "POST", f"/api/runs/{rid}/handle", {"issue_id": "I-99", "handled": True})
    assert status == 400 and data["code"] == "unknown_issue"
    status, data = _json(env, "POST", f"/api/runs/{rid}/handle", {"issue_id": "bad", "handled": True})
    assert status == 400

    spawned: list[dict] = []

    def fake_retest(config, original_dir, case_id, target_version, entry, run_id, max_steps=None, env_extra=None):
        spawned.append({"original_dir": Path(original_dir), "case_id": case_id, "target_version": target_version, "entry": entry, "run_id": run_id})

    monkeypatch.setattr(server_app, "spawn_retest_run", fake_retest)
    status, data = _json(env, "POST", f"/api/runs/{rid}/retest", {"case_id": "N-01", "target_version": "C"})
    assert status == 202
    assert data["original_run_id"] == rid and data["run_id"].startswith("r-")
    assert spawned and spawned[0]["case_id"] == "N-01" and spawned[0]["target_version"] == "C" and spawned[0]["entry"] is None
    assert spawned[0]["original_dir"] == env.completed
    status, detail = _json(env, "GET", f"/api/runs/{data['run_id']}")
    assert status == 200 and detail["status"] == "queued"
    status, data = _json(env, "POST", f"/api/runs/{rid}/retest", {"case_id": "N-99", "target_version": "C"})
    assert status == 400 and data["code"] == "unknown_case"
    status, data = _json(env, "POST", "/api/runs/replay-demo/retest", {"case_id": "N-01", "target_version": "C"})
    assert status == 400 and data["code"] == "replay_not_retestable"
    _make_run(env.runs_dir, "r-20261222T060000Z-dddd", with_report=False, with_live=False)
    status, data = _json(env, "POST", "/api/runs/r-20261222T060000Z-dddd/retest", {"case_id": "N-01", "target_version": "C"})
    assert status == 409 and data["code"] == "report_not_ready"

    _make_run(
        env.runs_dir,
        "r-20261222T070000Z-eeee",
        with_live=False,
        retest_of={"run_id": rid, "case_ids": ["N-01"], "target_version_from": "B"},
        started_at="2026-12-22T07:00:00Z",
    )
    status, data = _json(env, "GET", f"/api/runs/{rid}/retests")
    assert status == 200 and len(data["retests"]) == 1
    assert data["retests"][0]["run_id"] == "r-20261222T070000Z-eeee"


def test_report_endpoint_and_capabilities(env) -> None:
    rid = "r-20261222T030000Z-aaaa"
    status, _headers, raw = _request(env, "GET", f"/api/runs/{rid}/report")
    assert status == 200 and json.loads(raw)["run_id"] == rid
    status, data = _json(env, "GET", "/api/runs/r-20261222T040000Z-bbbb/report")
    assert status == 404 and data["code"] == "report_not_ready"
    status, data = _json(env, "GET", "/api/apps/capabilities")
    assert status == 200
    for key in ("desktop", "android", "ios"):
        assert {"status", "via", "reason", "recovery", "missing", "next_step", "details", "verified"} <= set(data[key])
        assert data[key]["verified"] is False
    assert data["local_executor"]["required"] is True


def test_serve_main_rejects_non_loopback_host() -> None:
    assert serve_main(["--host", "0.0.0.0"]) == 3
    with pytest.raises(ValueError):
        create_server(ServerConfig(host="0.0.0.0"))
    assert serve_main(["--port", "not-a-port"]) == 3


def test_csrf_guards_on_post(env, monkeypatch) -> None:
    monkeypatch.setattr(server_app, "spawn_plan_run", lambda *a, **k: None)
    split = urlsplit(env.base)
    conn = http.client.HTTPConnection(split.hostname, split.port, timeout=10)
    payload = json.dumps({"plan": sample_plan_dict()}).encode()
    try:
        # text/plain body must be rejected before parsing (U-01).
        conn.request("POST", "/api/runs", body=payload, headers={"Content-Type": "text/plain", "Origin": "https://evil.example"})
        resp = conn.getresponse(); body = json.loads(resp.read()); assert resp.status == 403 and body["code"] == "forbidden_origin"
    finally:
        conn.close()
    status, data = _request_json_raw(env, "/api/runs", payload, {"Content-Type": "text/plain"})
    assert status == 415 and data["code"] == "unsupported_media_type"
    status, data = _request_json_raw(env, "/api/runs", payload, {"Content-Type": "application/json", "Origin": "https://evil.example"})
    assert status == 403 and data["code"] == "forbidden_origin"
    status, data = _request_json_raw(env, "/api/runs", payload, {"Content-Type": "application/json", "Sec-Fetch-Site": "cross-site"})
    assert status == 403 and data["code"] == "forbidden_site"
    status, data = _request_json_raw(env, "/api/runs", payload, {"Content-Type": "application/json", "Origin": "http://127.0.0.1:8799", "Sec-Fetch-Site": "same-origin"})
    assert status == 202
    status, data = _request_json_raw(env, "/api/runs", payload, {"Content-Type": "application/json; charset=utf-8", "Origin": env.base, "Sec-Fetch-Site": "none"})
    assert status == 202


def _request_json_raw(env, path: str, payload: bytes, headers: dict[str, str]):
    split = urlsplit(env.base)
    conn = http.client.HTTPConnection(split.hostname, split.port, timeout=10)
    try:
        conn.request("POST", path, body=payload, headers=headers)
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read())
    finally:
        conn.close()


def test_plan_allow_remote_bypass_is_rejected(env, monkeypatch) -> None:
    monkeypatch.setattr(server_app, "spawn_plan_run", lambda *a, **k: None)
    remote = sample_plan_dict()
    remote["target"]["entry"] = "https://example.com/"
    remote["safety"]["allow_remote"] = True
    status, data = _json(env, "POST", "/api/runs", {"plan": remote})
    assert status == 403 and data["code"] == "remote_not_allowed"
    # Remote retest of a run whose plan declared allow_remote is also rejected.
    run_dir = env.runs_dir / "r-20261222T080000Z-ffff"
    _write_json(
        run_dir / "run.json",
        {"schema_version": 1, "run_id": run_dir.name, "finished_at": "2026-12-22T08:01:00Z", "status": "completed", "cases_planned": ["N-01"]},
    )
    _write_json(run_dir / "plan.json", remote)
    _write_json(run_dir / "report.json", {"schema_version": 1, "run_id": run_dir.name, "counts": {"must_total": 1}, "issues": [], "ux_findings": [], "comparison": []})
    monkeypatch.setattr(server_app, "spawn_retest_run", lambda *a, **k: None)
    status, data = _json(env, "POST", f"/api/runs/{run_dir.name}/retest", {"case_id": "N-01", "target_version": "C"})
    assert status == 403 and data["code"] == "remote_not_allowed"


def test_server_config_resolves_relative_runs_dir(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    cfg = ServerConfig(runs_dir=Path("rel/runs"), replay_dir=Path("rel/replay"), web_dir=Path("web"))
    assert cfg.runs_dir.is_absolute()
    assert cfg.runs_dir == (tmp_path / "rel" / "runs").resolve()
    assert cfg.analyses_dir == (tmp_path / "rel" / "analyses").resolve()
    assert cfg.logs_dir == (tmp_path / "rel" / "logs").resolve()


def test_replay_handle_read_only_and_handle_rollback(env, monkeypatch) -> None:
    status, data = _json(env, "POST", "/api/runs/replay-demo/handle", {"issue_id": "I-01", "handled": True})
    assert status == 400 and data["code"] == "replay_read_only"
    assert not (env.replay / "handled.json").exists()
    rid = "r-20261222T030000Z-aaaa"

    def broken_rebuild(run_dir):
        raise RuntimeError("boom")

    monkeypatch.setattr(server_app, "rebuild_report", broken_rebuild)
    status, data = _json(env, "POST", f"/api/runs/{rid}/handle", {"issue_id": "I-01", "handled": True})
    assert status == 500 and data["code"] == "report_failed"
    assert not (env.completed / "handled.json").exists()


def test_max_steps_passed_to_spawn(env, monkeypatch) -> None:
    seen: list[int | None] = []

    def fake_spawn(config, plan_path, run_id, max_steps=None, env_extra=None):
        seen.append(max_steps)

    monkeypatch.setattr(server_app, "spawn_plan_run", fake_spawn)
    status, data = _json(env, "POST", "/api/runs", {"plan": sample_plan_dict(), "max_steps": 7})
    assert status == 202 and seen == [7]
    for bad in (0, 201, "5", True):
        status, data = _json(env, "POST", "/api/runs", {"plan": sample_plan_dict(), "max_steps": bad})
        assert status == 400 and data["code"] == "invalid_max_steps"


def test_post_runs_idempotent_for_same_analysis_id(env, monkeypatch) -> None:
    spawned: list[str] = []

    def fake_spawn(config, plan_path, run_id, max_steps=None, env_extra=None):
        spawned.append(run_id)

    monkeypatch.setattr(server_app, "spawn_plan_run", fake_spawn)
    fake = _fake_planner(Plan.from_dict(sample_plan_dict()))
    monkeypatch.setitem(sys.modules, "tapjury.core.planner", fake)
    status, analysis = _json(env, "POST", "/api/analyze", {"url": "http://127.0.0.1:8765/"})
    assert status == 200
    aid = analysis["analysis_id"]
    status, first = _json(env, "POST", "/api/runs", {"analysis_id": aid})
    assert status == 202 and first["run_id"]
    status, second = _json(env, "POST", "/api/runs", {"analysis_id": aid})
    assert status == 202
    assert second["run_id"] == first["run_id"]
    assert second.get("idempotent") is True
    assert spawned == [first["run_id"]]
    # After the run finishes, resubmitting still returns the same run.
    run_dir = env.runs_dir / first["run_id"]
    _write_json(
        run_dir / "run.json",
        {"schema_version": 1, "run_id": first["run_id"], "started_at": "2026-12-22T09:00:00Z", "finished_at": "2026-12-22T09:00:10Z", "status": "completed", "cases_planned": ["N-01"]},
    )
    status, third = _json(env, "POST", "/api/runs", {"analysis_id": aid})
    assert status == 202 and third["run_id"] == first["run_id"] and third["status"] == "completed"
    assert spawned == [first["run_id"]]


def test_pending_run_stop_is_queued_until_run_dir_appears(env, monkeypatch) -> None:
    monkeypatch.setattr(server_app, "spawn_plan_run", lambda *a, **k: None)
    status, data = _json(env, "POST", "/api/runs", {"plan": sample_plan_dict()})
    assert status == 202
    run_id = data["run_id"]
    status, stop = _json(env, "POST", f"/api/runs/{run_id}/stop", {"case_id": None})
    assert status == 200 and stop.get("queued_stop") is True
    # The spawned CLI creates its run dir shortly afterwards.
    run_dir = env.runs_dir / run_id
    _write_json(
        run_dir / "run.json",
        {"schema_version": 1, "run_id": run_id, "started_at": "2026-12-22T09:10:00Z", "finished_at": None, "status": "error", "cases_planned": ["N-01"]},
    )
    deadline = time.time() + 4
    while time.time() < deadline and not (run_dir / "control.json").exists():
        time.sleep(0.05)
    control = json.loads((run_dir / "control.json").read_text(encoding="utf-8"))
    assert control["action"] == "stop_all" and control["source"] == "web"
    status, stop2 = _json(env, "POST", f"/api/runs/{run_id}/stop", {"case_id": "../x"})
    assert status == 400


# ---------------------------------------------------------------------------
# v3 (T-026): models test API, per-run secrets, public sessions & targets
# ---------------------------------------------------------------------------

def _public_plan_dict() -> dict:
    data = sample_plan_dict()
    data["target"]["entry"] = "https://example.com/"
    data["safety"]["allow_remote"] = True
    return data


def _raw_request(env, method: str, path: str, body: dict | None = None, headers: dict[str, str] | None = None):
    split = urlsplit(env.base)
    conn = http.client.HTTPConnection(split.hostname, split.port, timeout=15)
    try:
        payload = None
        request_headers = dict(headers or {})
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=payload, headers=request_headers)
        response = conn.getresponse()
        raw = response.read()
        return response.status, response.getheaders(), raw
    finally:
        conn.close()


class _Browser:
    """Minimal public-mode client that keeps the tj_session cookie."""

    def __init__(self, env, origin: str = "https://tap.example.com") -> None:
        self.env = env
        self.origin = origin
        self.cookie = ""

    def get(self, path: str):
        headers = {"Cookie": self.cookie} if self.cookie else {}
        status, hdrs, raw = _raw_request(self.env, "GET", path, headers=headers)
        self._absorb(hdrs)
        return status, raw

    def post(self, path: str, body: dict, *, proto: str | None = "https"):
        headers = {"Origin": self.origin, "Sec-Fetch-Site": "same-origin"}
        if proto:
            headers["X-Forwarded-Proto"] = proto
        if self.cookie:
            headers["Cookie"] = self.cookie
        status, hdrs, raw = _raw_request(self.env, "POST", path, body, headers=headers)
        self._absorb(hdrs)
        return status, json.loads(raw.decode("utf-8"))

    def _absorb(self, hdrs) -> None:
        for key, value in hdrs:
            if key.lower() == "set-cookie" and value.startswith("tj_session="):
                self.cookie = value.split(";", 1)[0]


@pytest.fixture()
def public_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TAPJURY_PUBLIC_ORIGIN", "https://tap.example.com")
    runs_dir = tmp_path / "runs"
    replay = tmp_path / "replay"
    _make_run(replay.parent, "replay-demo", started_at="2026-12-22T02:00:00Z")
    replay.mkdir(parents=True, exist_ok=True)
    src = tmp_path / "replay-demo"
    for item in src.iterdir():
        item.rename(replay / item.name)
    src.rmdir()
    _write_json(replay / "run.json", {**json.loads((replay / "run.json").read_text()), "run_id": "replay-demo"})
    web_dir = tmp_path / "web"
    (web_dir / "site").mkdir(parents=True)
    (web_dir / "site" / "index.html").write_text("<title>site</title>", encoding="utf-8")
    config = ServerConfig(
        host="127.0.0.1", port=0, runs_dir=runs_dir, replay_dir=replay, web_dir=web_dir, public_mode=True
    )
    srv = create_server(config)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        yield types.SimpleNamespace(base=base, config=config, server=srv, runs_dir=runs_dir, replay=replay, tmp=tmp_path)
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=2)


def test_models_test_endpoint_classifies_without_echo(env, monkeypatch) -> None:
    from tapjury.core import models as core_models

    seen: list[tuple[str, dict]] = []

    def fake_test_connection(kind, config, **kwargs):
        seen.append((kind, dict(config)))
        if config.get("api_key") == "sk-TESTSECRET1234567890abcdef":
            return {"ok": True, "status": "connected", "message": "验证通过", "http_status": 200, "latency_ms": 42}
        return {"ok": False, "status": "missing_config", "message": "请提供此模型的凭据", "http_status": None, "latency_ms": 0}

    monkeypatch.setattr(core_models, "test_connection", fake_test_connection)
    status, data = _json(
        env,
        "POST",
        "/api/models/test",
        {"kind": "deepseek", "config": {"api_key": "sk-TESTSECRET1234567890abcdef", "model": "deepseek-chat"}},
    )
    assert status == 200 and data["status"] == "connected" and data["latency_ms"] == 42
    assert "sk-TESTSECRET" not in json.dumps(data)
    assert seen and seen[0][0] == "deepseek" and seen[0][1]["api_key"] == "sk-TESTSECRET1234567890abcdef"
    status, data = _json(env, "POST", "/api/models/test", {"kind": "deepseek", "config": {"model": "deepseek-chat"}})
    assert status == 200 and data["status"] == "missing_config"
    status, data = _json(env, "POST", "/api/models/test", {"kind": "other", "config": {}})
    assert status == 400 and data["code"] == "invalid_kind"
    status, data = _json(env, "POST", "/api/models/test", {"kind": "jev", "config": "x"})
    assert status == 400 and data["code"] == "invalid_config"


def test_run_model_config_writes_0600_secrets_file(env, monkeypatch) -> None:
    captured: dict = {}

    def fake_spawn(config, plan_path, run_id, max_steps=None, env_extra=None):
        captured["env_extra"] = dict(env_extra or {})

    monkeypatch.setattr(server_app, "spawn_plan_run", fake_spawn)
    secret = "sk-TESTSECRET-abcdef0123456789"
    status, data = _json(
        env,
        "POST",
        "/api/runs",
        {
            "plan": sample_plan_dict(),
            "model_config": {"deepseek": {"api_key": secret, "model": "deepseek-chat"}, "jev": None},
        },
    )
    assert status == 202
    assert secret not in json.dumps(data)
    secret_file = Path(captured["env_extra"]["TAPJURY_MODEL_CONFIG_FILE"])
    assert captured["env_extra"].get("TAPJURY_MODEL_CONFIG_EPHEMERAL") == "1"
    assert secret_file.is_file()
    assert str(secret_file.parent) == str(env.config.secrets_dir)
    assert not secret_file.is_relative_to(env.runs_dir)
    assert (secret_file.stat().st_mode & 0o777) == 0o600
    assert (secret_file.parent.stat().st_mode & 0o777) == 0o700
    stored = json.loads(secret_file.read_text(encoding="utf-8"))
    assert stored["deepseek"]["api_key"] == secret and stored["model_mode"] == "deepseek"
    assert stored["jev"] is None
    # Jev enabled changes the recorded mode.
    status, data = _json(
        env,
        "POST",
        "/api/runs",
        {
            "plan": sample_plan_dict(),
            "model_config": {
                "deepseek": {"api_key": secret},
                "jev": {"api_key": "jev-SYNTHETIC-KEY-0001"},
            },
        },
    )
    assert status == 202
    stored2 = json.loads(Path(captured["env_extra"]["TAPJURY_MODEL_CONFIG_FILE"]).read_text(encoding="utf-8"))
    assert stored2["model_mode"] == "deepseek+jev"
    for bad in (
        {"deepseek": {"model": "deepseek-chat"}},
        {"unknown": {"api_key": "x"}},
        "not-an-object",
    ):
        status, data = _json(env, "POST", "/api/runs", {"plan": sample_plan_dict(), "model_config": bad})
        assert status == 400 and data["code"] == "invalid_model_config"


def test_public_target_validation_and_child_env(monkeypatch) -> None:
    assert not server_app._validate_public_target("http://127.0.0.1:8765/")
    assert not server_app._validate_public_target("http://169.254.169.254/latest/meta-data/")
    assert not server_app._validate_public_target("http://10.0.0.5/")
    assert not server_app._validate_public_target("http://[::1]/")
    assert not server_app._validate_public_target("http://localhost/")

    def fake_getaddrinfo(host, *_args, **_kwargs):
        table = {
            "public.test": ["93.184.216.34"],
            "priv.test": ["10.1.2.3"],
            "mixed.test": ["93.184.216.34", "192.168.1.9"],
        }
        if host not in table:
            raise OSError("unknown host")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in table[host]]

    monkeypatch.setattr(server_app.socket, "getaddrinfo", fake_getaddrinfo)
    assert server_app._validate_public_target("https://public.test/")
    assert not server_app._validate_public_target("https://priv.test/")
    assert not server_app._validate_public_target("https://mixed.test/")
    assert not server_app._validate_public_target("https://unknown.test/")

    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "dev-token")
    monkeypatch.setenv("TAPJURY_LLM_TOKEN", "dev-token-2")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "dev-deepseek")
    monkeypatch.setenv("JEV_API_KEY", "dev-jev")
    monkeypatch.setenv("TAPJURY_MODEL_CONFIG_FILE", "/tmp/inherited.json")
    public_cfg = ServerConfig(runs_dir="/tmp/tj-x/runs", public_mode=True)
    env_pub = server_app._child_env(public_cfg, {"TAPJURY_MODEL_CONFIG_FILE": "/tmp/run-secret.json", "KEEP": "1"})
    for key in ("ANTHROPIC_AUTH_TOKEN", "TAPJURY_LLM_TOKEN", "DEEPSEEK_API_KEY", "JEV_API_KEY"):
        assert key not in env_pub
    assert env_pub["TAPJURY_MODEL_CONFIG_FILE"] == "/tmp/run-secret.json"
    local_cfg = ServerConfig(runs_dir="/tmp/tj-x/runs")
    env_local = server_app._child_env(local_cfg, None)
    assert env_local["ANTHROPIC_AUTH_TOKEN"] == "dev-token"


def test_public_mode_sessions_isolation_and_https(public_env, monkeypatch) -> None:
    monkeypatch.setattr(server_app, "_validate_public_target", lambda url: urlsplit(url).hostname == "example.com")
    from tapjury.core import models as core_models

    monkeypatch.setattr(
        core_models,
        "test_connection",
        lambda kind, config, **kw: {"ok": True, "status": "connected", "message": "ok", "http_status": 200, "latency_ms": 5},
    )
    spawned: list[dict] = []

    def fake_spawn(config, plan_path, run_id, max_steps=None, env_extra=None):
        spawned.append({"run_id": run_id, "env_extra": dict(env_extra or {})})

    monkeypatch.setattr(server_app, "spawn_plan_run", fake_spawn)
    fake = _fake_planner(Plan.from_dict(_public_plan_dict()))
    monkeypatch.setitem(sys.modules, "tapjury.core.planner", fake)
    a = _Browser(public_env)
    b = _Browser(public_env)
    status, raw = a.get("/")
    assert status == 200 and a.cookie.startswith("tj_session=")
    status, raw = b.get("/")
    assert status == 200 and b.cookie.startswith("tj_session=") and b.cookie != a.cookie
    health = json.loads(a.get("/api/health")[1])
    assert health["public"] is True and health["runs_dir"] is None

    # Credential endpoints require trusted HTTPS (proxy header).
    status, data = a.post("/api/models/test", {"kind": "deepseek", "config": {"api_key": "sk-x"}}, proto=None)
    assert status == 403 and data["code"] == "https_required"
    status, data = a.post("/api/models/test", {"kind": "deepseek", "config": {"api_key": "sk-x"}})
    assert status == 200 and data["status"] == "connected"

    mc = {"deepseek": {"api_key": "sk-USER-A-KEY-000000000000"}}
    # Local targets are rejected in public mode.
    status, data = a.post("/api/analyze", {"url": "http://127.0.0.1:8765/", "model_config": mc})
    assert status == 400 and data["code"] == "target_not_allowed"
    # Model config is mandatory in public mode.
    status, data = a.post("/api/analyze", {"url": "https://example.com/"})
    assert status == 400 and data["code"] == "missing_model_config"
    status, data = a.post("/api/analyze", {"url": "https://example.com/", "model_config": mc})
    assert status == 200
    assert fake._calls[-1]["allow_remote"] is True and fake._calls[-1]["model_config"]["api_key"] == "sk-USER-A-KEY-000000000000"
    assert fake._calls[-1]["require_public_ips"] is True
    stored_plan = json.loads((public_env.config.analyses_dir / f"{data['analysis_id']}.json").read_text(encoding="utf-8"))
    assert stored_plan["safety"].get("require_public_ips") is True
    analysis_id = data["analysis_id"]
    # Session B cannot use session A's analysis or run.
    status, data = b.post("/api/runs", {"analysis_id": analysis_id, "model_config": mc})
    assert status == 404 and data["code"] == "analysis_not_found"
    status, data = a.post("/api/runs", {"analysis_id": analysis_id, "model_config": mc})
    assert status == 202
    run_id = data["run_id"]
    assert spawned and spawned[-1]["run_id"] == run_id
    secret_file = Path(spawned[-1]["env_extra"]["TAPJURY_MODEL_CONFIG_FILE"])
    assert secret_file.is_file() and (secret_file.stat().st_mode & 0o777) == 0o600
    status, _ = a.get(f"/api/runs/{run_id}")
    assert status == 200
    status, _ = b.get(f"/api/runs/{run_id}")
    assert status == 404
    status, raw = b.get("/api/runs")
    assert run_id not in raw.decode()
    status, raw = a.get("/api/runs")
    assert run_id in raw.decode()
    status, data = b.post(f"/api/runs/{run_id}/stop", {"case_id": None})
    assert status == 404
    status, data = a.post(f"/api/runs/{run_id}/stop", {"case_id": None})
    assert status == 200 and data.get("queued_stop") is True

    # Simulate the runner creating the run dir with a report; B still cannot read it.
    run_dir = public_env.runs_dir / run_id
    _write_json(
        run_dir / "run.json",
        {"schema_version": 1, "run_id": run_id, "started_at": "2026-12-22T10:00:00Z", "finished_at": "2026-12-22T10:00:05Z", "status": "completed", "cases_planned": ["N-01"]},
    )
    _write_json(
        run_dir / "report.json",
        {"schema_version": 1, "run_id": run_id, "counts": {"must_total": 1}, "issues": [{"id": "I-01"}], "ux_findings": [], "comparison": []},
    )
    (run_dir / "evidence" / "N-01").mkdir(parents=True, exist_ok=True)
    (run_dir / "evidence" / "N-01" / "step-0000.png").write_bytes(b"\x89PNG\r\n\x1a\nx")
    assert a.get(f"/api/runs/{run_id}")[0] == 200
    assert b.get(f"/api/runs/{run_id}")[0] == 404
    assert b.get(f"/api/runs/{run_id}/report")[0] == 404
    assert b.get(f"/api/runs/{run_id}/retests")[0] == 404
    assert a.get(f"/api/runs/{run_id}/retests")[0] == 200
    assert b.get(f"/runs/{run_id}/report.json")[0] == 404
    assert b.get(f"/runs/{run_id}/evidence/N-01/step-0000.png")[0] == 404
    assert a.get(f"/runs/{run_id}/report.json")[0] == 200
    monkeypatch.setattr(server_app, "rebuild_report", lambda run_dir: {})
    status, data = b.post(f"/api/runs/{run_id}/handle", {"issue_id": "I-01", "handled": True})
    assert status == 404
    status, data = a.post(f"/api/runs/{run_id}/handle", {"issue_id": "I-01", "handled": True})
    assert status == 200
    # Replay demo stays public read-only for every session.
    assert b.get("/api/runs/replay-demo")[0] == 200
    assert b.get("/api/runs/replay-demo/report")[0] == 200
    status, data = b.post("/api/runs/replay-demo/handle", {"issue_id": "I-01", "handled": True})
    assert status == 400 and data["code"] == "replay_read_only"


def test_public_model_endpoint_allowlist(public_env, monkeypatch) -> None:
    from tapjury.core import models as core_models

    seen: list[dict] = []

    def fake_test_connection(kind, config, **kwargs):
        seen.append(dict(config))
        return {"ok": True, "status": "connected", "message": "ok", "http_status": 200, "latency_ms": 3}

    monkeypatch.setattr(core_models, "test_connection", fake_test_connection)
    monkeypatch.setattr(server_app, "spawn_plan_run", lambda *a, **k: None)
    a = _Browser(public_env)
    a.get("/")
    key = "sk-USER-KEY-1234567890abcdef"

    # Untrusted/non-https endpoints are rejected before any probe (V-02).
    for bad in (
        {"api_key": key, "model": "deepseek-chat", "base_url": "http://127.0.0.1:9"},
        {"api_key": key, "model": "deepseek-chat", "base_url": "https://evil.example/v1"},
        {"api_key": key, "model": "deepseek-chat", "endpoint": "http://169.254.169.254/latest"},
        {"api_key": key, "model": "deepseek-chat", "base_url": "https://api.deepseek.com/anthropic?x=1"},
    ):
        status, data = a.post("/api/models/test", {"kind": "deepseek", "config": bad})
        assert status == 400 and data["code"] == "model_endpoint_not_allowed"
    assert seen == []
    status, data = a.post("/api/models/test", {"kind": "deepseek", "config": {"api_key": key, "model": "deepseek-chat"}})
    assert status == 200 and data["status"] == "connected"
    status, data = a.post(
        "/api/models/test",
        {"kind": "jev", "config": {"api_key": "jev-key", "model": "jev-latest", "endpoint": "https://api.typesafe.ai/v1/systemone"}},
    )
    assert status == 200
    # Plans carrying a custom base_url are rejected in public mode as well.
    plan = _public_plan_dict()
    status, data = a.post(
        "/api/runs",
        {"plan": plan, "model_config": {"deepseek": {"api_key": key, "model": "deepseek-chat", "base_url": "http://127.0.0.1:9"}}},
    )
    assert status == 400 and data["code"] == "model_endpoint_not_allowed"


def test_public_limits_self_target_rate_and_cleanup(public_env, monkeypatch) -> None:
    monkeypatch.setattr(server_app, "_validate_public_target", lambda url: urlsplit(url).hostname == "example.com")
    monkeypatch.setattr(server_app, "spawn_plan_run", lambda *a, **k: None)
    monkeypatch.setattr(server_app, "spawn_retest_run", lambda *a, **k: None)
    monkeypatch.setitem(sys.modules, "tapjury.core.planner", _fake_planner(Plan.from_dict(_public_plan_dict())))
    a = _Browser(public_env)
    a.get("/")
    mc = {"deepseek": {"api_key": "sk-USER-KEY-1234567890abcdef"}}

    # Self target (the public TapJury host) is rejected to prevent recursive self-tests.
    monkeypatch.setattr(server_app, "_validate_public_target", lambda url: True)
    status, data = a.post("/api/analyze", {"url": "https://tap.example.com/", "model_config": mc})
    assert status == 400 and data["code"] == "target_not_allowed"
    monkeypatch.setattr(server_app, "_validate_public_target", lambda url: urlsplit(url).hostname == "example.com")

    # Analyze rate limit (bucket "analyze").
    public_env.config.public_rate_limit = 1
    status, data = a.post("/api/analyze", {"url": "https://example.com/", "model_config": mc})
    assert status == 200
    status, data = a.post("/api/analyze", {"url": "https://example.com/", "model_config": mc})
    assert status == 429 and data["code"] == "rate_limited"
    public_env.config.public_rate_limit = 20

    # Plan caps: too many users / cases.
    big_users = _public_plan_dict()
    big_users["users"] = [
        {"user_id": f"U{i}", "name": f"用户{i}", "persona": "谨慎"} for i in range(1, 7)
    ]
    big_users["cases"] = [dict(big_users["cases"][0], case_id="N-01", user_id="U1")]
    status, data = a.post("/api/runs", {"plan": big_users, "model_config": mc})
    assert status == 400 and data["code"] == "plan_too_large"
    big_cases = _public_plan_dict()
    big_cases["cases"] = [
        dict(big_cases["cases"][0], case_id=f"N-{i:02d}") for i in range(1, 8)
    ]
    status, data = a.post("/api/runs", {"plan": big_cases, "model_config": mc})
    assert status == 400 and data["code"] == "plan_too_large"

    # Concurrency cap: only one active public run at a time.
    status, data = a.post("/api/runs", {"plan": _public_plan_dict(), "model_config": mc})
    assert status == 202
    run_id = data["run_id"]
    status, data = a.post("/api/runs", {"plan": _public_plan_dict(), "model_config": mc})
    assert status == 429 and data["code"] == "too_many_runs"
    public_env.server.clear_pending(run_id)

    # TTL cleanup removes expired run/analysis artifacts and keeps fresh ones.
    old_run = public_env.runs_dir / "r-20200101T000000Z-dead"
    _write_json(
        old_run / "run.json",
        {"schema_version": 1, "run_id": old_run.name, "started_at": "2020-01-01T00:00:00Z", "finished_at": "2020-01-01T00:01:00Z", "status": "completed", "cases_planned": ["N-01"]},
    )
    old_time = time.time() - 48 * 3600
    os.utime(old_run, (old_time, old_time))
    fresh_run = public_env.runs_dir / "r-20990101T000000Z-live"
    _write_json(fresh_run / "run.json", {"schema_version": 1, "run_id": fresh_run.name, "status": "running", "cases_planned": ["N-01"]})
    removed = public_env.server.cleanup_expired()
    assert removed == 1 and not old_run.exists() and fresh_run.exists()
    _write_json(fresh_run / "run.json", {"schema_version": 1, "run_id": fresh_run.name, "finished_at": "2026-12-22T11:00:00Z", "status": "completed", "cases_planned": ["N-01"]})

    # Retest requires the original plan to carry require_public_ips.
    orig = public_env.runs_dir / "r-20261222T110000Z-aaaa"
    _write_json(orig / "run.json", {"schema_version": 1, "run_id": orig.name, "finished_at": "2026-12-22T11:01:00Z", "status": "completed", "cases_planned": ["N-01"]})
    _write_json(orig / "report.json", {"schema_version": 1, "run_id": orig.name, "counts": {"must_total": 1}, "issues": [], "ux_findings": [], "comparison": []})
    legacy_plan = _public_plan_dict()
    _write_json(orig / "plan.json", legacy_plan)
    public_env.server.record_owner(orig.name, a.cookie.split("=", 1)[1].split(".", 1)[0])
    status, data = a.post(f"/api/runs/{orig.name}/retest", {"case_id": "N-01", "target_version": "C", "model_config": mc})
    assert status == 403 and data["code"] == "remote_not_allowed"
    hardened = _public_plan_dict()
    hardened["safety"]["require_public_ips"] = True
    _write_json(orig / "plan.json", hardened)
    status, data = a.post(f"/api/runs/{orig.name}/retest", {"case_id": "N-01", "target_version": "C", "model_config": mc})
    assert status == 202 and data["run_id"]


def test_public_ip_rejects_cgnat_and_public_shells_require_ownership(public_env, monkeypatch) -> None:
    from tapjury.core import models as core_models

    web_dir = public_env.config.web_dir
    (web_dir / "live").mkdir(parents=True, exist_ok=True)
    (web_dir / "live" / "live.html").write_text("<!doctype html><title>live</title>", encoding="utf-8")
    (web_dir / "report").mkdir(parents=True, exist_ok=True)
    (web_dir / "report" / "report.html").write_text("<!doctype html><title>report</title>", encoding="utf-8")

    for bad in (
        "100.64.0.1",
        "100.100.100.200",
        "100.127.255.254",
        "::ffff:100.64.0.1",
        "[::ffff:100.64.0.1]",
        "127.0.0.1",
        "::ffff:127.0.0.1",
        "169.254.169.254",
        "10.0.0.1",
        "0.0.0.0",
        "::1",
        "198.18.0.1",
    ):
        assert server_app._is_public_ip(bad) is False, bad
    for good in ("8.8.8.8", "93.184.216.34", "2606:4700:4700::1111", "::ffff:8.8.8.8"):
        assert server_app._is_public_ip(good) is True, good
    assert server_app._validate_public_target("http://100.64.0.1/") is False
    assert server_app._validate_public_target("http://[::ffff:100.64.0.1]/") is False
    assert server_app._validate_public_target("https://100.100.100.200/") is False
    assert server_app._validate_public_target("https://93.184.216.34/") is True

    monkeypatch.setattr(
        core_models,
        "test_connection",
        lambda kind, config, **kw: {"ok": True, "status": "connected", "message": "ok", "http_status": 200, "latency_ms": 1},
    )
    spawned: list[str] = []

    def fake_spawn(config, plan_path, run_id, max_steps=None, env_extra=None):
        spawned.append(run_id)

    monkeypatch.setattr(server_app, "spawn_plan_run", fake_spawn)
    a = _Browser(public_env)
    b = _Browser(public_env)
    assert a.get("/")[0] == 200 and b.get("/")[0] == 200
    mc = {"deepseek": {"api_key": "sk-USER-A-KEY-000000000000"}}
    status, data = a.post("/api/analyze", {"url": "http://100.64.0.1/", "model_config": mc})
    assert status == 400 and data["code"] == "target_not_allowed"
    status, data = a.post("/api/analyze", {"url": "http://[::ffff:100.64.0.1]/", "model_config": mc})
    assert status == 400 and data["code"] == "target_not_allowed"
    # Unknown safe run ids return 404 shells in public mode; replay stays public.
    assert a.get("/live/r-20261222T000000Z-0000")[0] == 404
    assert a.get("/report/r-20261222T000000Z-0000")[0] == 404
    assert b.get("/live/replay-demo")[0] == 200
    assert b.get("/report/replay-demo")[0] == 200
    # Owned pending run: owner gets the shell, another session gets 404.
    status, data = a.post("/api/runs", {"plan": _public_plan_dict(), "model_config": mc})
    assert status == 202 and data["run_id"]
    run_id = data["run_id"]
    assert a.get(f"/live/{run_id}")[0] == 200
    assert b.get(f"/live/{run_id}")[0] == 404
    assert b.get(f"/report/{run_id}")[0] == 404
    # Completed on-disk run: owner allowed, foreign session 404.
    run_dir = public_env.runs_dir / run_id
    _write_json(run_dir / "run.json", {"schema_version": 1, "run_id": run_id, "status": "completed", "cases_planned": ["N-01"]})
    assert a.get(f"/live/{run_id}")[0] == 200
    assert a.get(f"/report/{run_id}")[0] == 200
    assert b.get(f"/live/{run_id}")[0] == 404
    assert b.get(f"/report/{run_id}")[0] == 404


def test_run_detail_reports_actual_runtime_model_mode(env) -> None:
    # Legacy run without model_mode: executor is local-chrome, no model_mode key.
    status, detail = _json(env, "GET", "/api/runs/replay-demo")
    assert status == 200
    assert detail["runtime"]["executor"] == "local-chrome"
    assert "model_mode" not in detail["runtime"]

    for run_id, meta in (
        ("r-20261222T120000Z-aaaa", {"model_mode": "deepseek"}),
        ("r-20261222T120001Z-bbbb", {"model_mode": "deepseek+jev"}),
        (
            "r-20261222T120002Z-cccc",
            {"runtime": {"executor": "local-chrome", "model_mode": "deepseek"}, "model_mode": None},
        ),
    ):
        run_dir = env.runs_dir / run_id
        _write_json(
            run_dir / "run.json",
            {
                "schema_version": 1,
                "run_id": run_id,
                "status": "completed",
                "finished_at": "2026-12-22T12:01:00Z",
                "cases_planned": ["N-01"],
                "product": {"name": "本地笔记", "platform": "web", "environment": "local"},
                **meta,
            },
        )
        status, detail = _json(env, "GET", f"/api/runs/{run_id}")
        assert status == 200
        expected = "deepseek+jev" if run_id.endswith("bbbb") else "deepseek"
        assert detail["runtime"] == {"executor": "local-chrome", "model_mode": expected}


def test_public_governance_pending_rate_retest_self_target_steps_and_cleanup(public_env, monkeypatch) -> None:
    from tapjury.core import models as core_models

    monkeypatch.setattr(server_app, "_validate_public_target", lambda url: True)
    monkeypatch.setattr(
        core_models,
        "test_connection",
        lambda kind, config, **kw: {"ok": True, "status": "connected", "message": "ok", "http_status": 200, "latency_ms": 1},
    )
    monkeypatch.setitem(sys.modules, "tapjury.core.planner", _fake_planner(Plan.from_dict(_public_plan_dict())))
    server = public_env.server
    runs_dir = public_env.runs_dir
    mc = {"deepseek": {"api_key": "sk-USER-A-KEY-000000000000"}}

    # N-02: pending entries are reclaimed once the run dir exists or after timeout.
    rid = "r-20261222T130000Z-aaaa"
    server.register_pending(rid, owner="sess-a")
    assert server.count_active_runs() == 1
    _write_json(runs_dir / rid / "run.json", {"schema_version": 1, "run_id": rid, "status": "completed", "finished_at": "2026-12-22T13:01:00Z", "cases_planned": ["N-01"]})
    assert server.count_active_runs() == 0
    assert server.pending_entry(rid) is None
    server.register_pending("r-20261222T130001Z-bbbb", owner="sess-a")
    server._pending["r-20261222T130001Z-bbbb"]["queued_ts"] = time.time() - 10_000
    assert server.count_active_runs() == 0
    # A running on-disk run plus its own pending entry must count once.
    running = "r-20261222T130003Z-dddd"
    _write_json(runs_dir / running / "run.json", {"schema_version": 1, "run_id": running, "status": "running", "cases_planned": ["N-01"]})
    server.register_pending(running, owner="sess-a")
    assert server.count_active_runs() == 1
    _write_json(runs_dir / running / "run.json", {"schema_version": 1, "run_id": running, "status": "completed", "finished_at": "2026-12-22T13:03:00Z", "cases_planned": ["N-01"]})
    assert server.count_active_runs() == 0

    # N-03: per-IP + per-session rate limiting; cookie-less rotation cannot bypass.
    public_env.config.public_rate_limit = 1
    headers_ip = {
        "Content-Type": "application/json",
        "Origin": "https://tap.example.com",
        "Sec-Fetch-Site": "same-origin",
        "X-Forwarded-Proto": "https",
        "X-Real-IP": "203.0.113.10",
    }
    status, _h, raw = _raw_request(public_env, "POST", "/api/analyze", {"url": "https://example.com/", "model_config": mc}, headers=headers_ip)
    assert status == 200, raw
    status, _h, raw = _raw_request(public_env, "POST", "/api/analyze", {"url": "https://example.com/", "model_config": mc}, headers=headers_ip)
    assert status == 429 and json.loads(raw)["code"] == "rate_limited"
    status, _h, _raw = _raw_request(public_env, "POST", "/api/analyze", {"url": "https://example.com/", "model_config": mc}, headers={**headers_ip, "X-Real-IP": "203.0.113.11"})
    assert status == 200
    models_headers = {**headers_ip, "X-Real-IP": "203.0.113.20"}
    models_body = {"kind": "deepseek", "config": {"api_key": "sk-USER-A-KEY-000000000000", "model": "deepseek-chat"}}
    status, _h, _raw = _raw_request(public_env, "POST", "/api/models/test", models_body, headers=models_headers)
    assert status == 200
    status, _h, raw = _raw_request(public_env, "POST", "/api/models/test", models_body, headers=models_headers)
    assert status == 429 and json.loads(raw)["code"] == "rate_limited"
    public_env.config.public_rate_limit = 50

    # N-04: /retest entry override must not target the TapJury public service itself.
    a = _Browser(public_env)
    a.get("/")
    orig = runs_dir / "r-20261222T131000Z-aaaa"
    _write_json(orig / "run.json", {"schema_version": 1, "run_id": orig.name, "status": "completed", "finished_at": "2026-12-22T13:11:00Z", "cases_planned": ["N-01"]})
    _write_json(orig / "report.json", {"schema_version": 1, "run_id": orig.name, "counts": {"must_total": 1}, "issues": [], "ux_findings": [], "comparison": []})
    plan_meta = _public_plan_dict()
    plan_meta["safety"]["require_public_ips"] = True
    _write_json(orig / "plan.json", plan_meta)
    server.record_owner(orig.name, a.cookie.split("=", 1)[1].split(".", 1)[0])
    spawned_retest: list = []
    monkeypatch.setattr(server_app, "spawn_retest_run", lambda *args, **kwargs: spawned_retest.append(args))
    status, data = a.post(f"/api/runs/{orig.name}/retest", {"case_id": "N-01", "target_version": "C", "entry": "https://tap.example.com/", "model_config": mc})
    assert status == 400 and data["code"] == "target_not_allowed"
    assert spawned_retest == []

    # N-08: omitted max_steps still respects a smaller public cap.
    seen_steps: list = []
    monkeypatch.setattr(server_app, "spawn_plan_run", lambda config, plan_path, run_id, max_steps=None, env_extra=None: seen_steps.append(max_steps))
    public_env.config.public_max_steps = 5
    status, data = a.post("/api/runs", {"plan": _public_plan_dict(), "model_config": mc})
    assert status == 202 and seen_steps == [5]
    server.clear_pending(data["run_id"])
    # N-09: spawn failure leaves no orphan analyses/<run_id>.plan.json.
    analyses_dir = public_env.config.analyses_dir
    before = set(analyses_dir.glob("r-*.plan.json")) if analyses_dir.is_dir() else set()

    def broken_spawn(config, plan_path, run_id, max_steps=None, env_extra=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(server_app, "spawn_plan_run", broken_spawn)
    status, data = a.post("/api/runs", {"plan": _public_plan_dict(), "model_config": mc})
    assert status == 500 and data["code"] == "spawn_failed"
    after = set(analyses_dir.glob("r-*.plan.json")) if analyses_dir.is_dir() else set()
    assert after == before
    # Expired logs are removed by TTL cleanup.
    log_file = public_env.config.logs_dir / "old-run.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    log_file.write_text("old", encoding="utf-8")
    old_time = time.time() - 48 * 3600
    os.utime(log_file, (old_time, old_time))
    server.cleanup_expired()
    assert not log_file.exists()


def test_public_target_rejects_backslash_and_userinfo(monkeypatch) -> None:
    def fake_getaddrinfo(host, *_args, **_kwargs):
        if host == "public.test":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
        raise OSError("unknown host")

    monkeypatch.setattr(server_app.socket, "getaddrinfo", fake_getaddrinfo)
    assert server_app._validate_public_target("https://public.test/") is True
    assert server_app._validate_public_target("https://public.test\\@evil.com/") is False
    assert server_app._validate_public_target("http://127.0.0.1\\@evil.com/") is False
    assert server_app._validate_public_target("https://user@public.test/") is False
    assert server_app._validate_public_target("https://public.test/\x00") is False
    assert server_app._validate_public_target(" https://public.test/") is False


def test_public_self_target_comparison_normalizes_trailing_dot(public_env, monkeypatch) -> None:
    monkeypatch.setattr(server_app, "_validate_public_target", lambda url: True)
    a = _Browser(public_env)
    a.get("/")
    mc = {"deepseek": {"api_key": "sk-USER-A-KEY-000000000000"}}
    for target in ("https://tap.example.com./", "https://TAP.EXAMPLE.COM./", "https://tap.example.com\u3002/"):
        status, data = a.post("/api/analyze", {"url": target, "model_config": mc})
        assert status == 400 and data["code"] == "target_not_allowed", target
