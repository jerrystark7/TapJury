"""Three independent real-Chrome users acting concurrently (T-023).

Collects real measured timing data for the release document:
action wall durations, active-frame intervals and pointer sample counts, plus
confirmation that step-level screenshots are written only on real steps and no
capture happens while the users are idle.

Run with ``-s`` to print the JSON measurement block used in
``docs/web/cursor-and-jev.md``.
"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from fixture_server import FixtureServer
from tapjury.shared.executor import Action, Observation
from tapjury.shared.models import Acceptance, Case, EvidenceCheckpoint, Target, UserProfile
from tapjury.web import WebExecutor, chrome_available

requires_chrome = pytest.mark.skipif(
    not chrome_available(),
    reason="真实 Chrome 未安装（TAPJURY_CHROME_PATH 或 /Applications/Google Chrome.app），跳过实机冒烟",
)


def _find(obs: Observation, role: str, name: str):
    for element in obs.elements:
        if element.role == role and element.name == name:
            return element
    raise AssertionError(f"element not found: {role} {name!r} in {obs.elements!r}")


def _status(obs: Observation) -> str:
    for line in obs.text.splitlines():
        if line.startswith("鼠标事件："):
            return line
    raise AssertionError(obs.text)


def _run_user(
    run_dir: Path,
    target: Target,
    index: int,
    barrier: threading.Barrier,
    global_t0: float,
) -> dict[str, Any]:
    case_id = f"CONC-{index + 1:02d}"
    text_value = f"三用户并发-{index + 1}"
    case = Case(
        case_id=case_id,
        title=f"三用户并发-{index + 1}",
        feature="多光标并发",
        priority="P1",
        scope="must",
        user_id=f"U{index + 1}",
        goal="点击、输入、选择并点击悬停位移按钮",
        preconditions="本地测试页",
        acceptance=Acceptance(pass_when="通过", fail_when="失败", blocked_when="阻塞"),
        evidence_required=[EvidenceCheckpoint(id="check", when="每步画面")],
    )
    user = UserProfile(user_id=f"U{index + 1}", name=f"用户{index + 1}", persona="谨慎", seed=None)
    executor = WebExecutor(run_dir, target)
    session = executor.start_session(case, user)
    frames: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    profile_dir = run_dir / "browser" / case_id
    try:
        barrier.wait(timeout=30)
        obs = session.observe(0)
        frame_time = time.monotonic()
        frames.append(
            {
                "step": 0,
                "frame_ms": round((frame_time - global_t0) * 1000),
                "screenshot": obs.screenshot,
            }
        )
        button = _find(obs, "button", "移动点击")
        textbox = _find(obs, "textbox", "移动输入")
        combo = _find(obs, "combobox", "移动选择")
        hover = _find(obs, "button", "悬停位移按钮")
        plan = [
            (1, Action(type="click", target=button.id), "点击：移动点击", "hit"),
            (2, Action(type="fill", target=textbox.id, text=text_value), f"输入：{text_value}", "focus"),
            (3, Action(type="select", target=combo.id, value="two"), "选择：two", "hit"),
            (4, Action(type="click", target=hover.id), "点击：悬停位移按钮:1", "hit"),
        ]
        prev_end: tuple[float, float] | None = None
        for step, action, expected_text, point_key in plan:
            started = time.monotonic_ns()
            result = session.act(action, step)
            ended = time.monotonic_ns()
            frame_time = time.monotonic()
            assert result.ok, f"{case_id} step {step}: {result.error}"
            assert expected_text in result.observation.text, result.observation.text
            meta = result.meta or {}
            moves = meta.get("moves") or []
            assert 8 <= len(moves) <= 16, moves
            assert moves[0][2] == 0
            times = [point[2] for point in moves]
            assert times == sorted(times)
            point = meta[point_key]
            assert moves[-1][:2] == pytest.approx([point["x"], point["y"]])
            if prev_end is not None:
                assert moves[0][:2] == pytest.approx(list(prev_end))
            prev_end = (moves[-1][0], moves[-1][1])
            shot = run_dir / str(result.observation.screenshot)
            assert shot.is_file(), shot
            assert shot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
            actions.append(
                {
                    "case_id": case_id,
                    "step": step,
                    "type": action.type,
                    "ok": result.ok,
                    "wall_ms": round((ended - started) / 1e6, 1),
                    "start_ms": round((started / 1e9 - global_t0) * 1000, 1),
                    "end_ms": round((ended / 1e9 - global_t0) * 1000, 1),
                    "move_count": len(moves),
                    "move_span_ms": times[-1],
                    "move_step_ms": times,
                    "moves": moves,
                    "hit": meta.get("hit"),
                    "focus": meta.get("focus"),
                    "screenshot": result.observation.screenshot,
                }
            )
            frames.append(
                {
                    "step": step,
                    "frame_ms": round((frame_time - global_t0) * 1000),
                    "screenshot": result.observation.screenshot,
                }
            )
            if step == 1:
                assert "点击" in _status(result.observation)
        assert prev_end is not None
        assert _find(result.observation, "combobox", "移动选择").value == "two"
        # Real idle window: no observations/actions, so no new frames may appear.
        evidence_dir = run_dir / "evidence" / case_id
        before_idle = {
            path.name: (path.stat().st_size, path.stat().st_mtime_ns)
            for path in sorted(evidence_dir.glob("step-*.png"))
        }
        assert len(before_idle) == 5, before_idle
        idle_t0 = time.monotonic()
        time.sleep(1.2)
        after_idle = {
            path.name: (path.stat().st_size, path.stat().st_mtime_ns)
            for path in sorted(evidence_dir.glob("step-*.png"))
        }
        idle_s = round(time.monotonic() - idle_t0, 3)
        assert after_idle == before_idle
        intervals = [
            frames[i]["frame_ms"] - frames[i - 1]["frame_ms"] for i in range(1, len(frames))
        ]
        return {
            "case_id": case_id,
            "user_id": user.user_id,
            "profile_dir": profile_dir.name,
            "profile_exists": profile_dir.is_dir(),
            "actions": actions,
            "frames": frames,
            "frame_intervals_ms": intervals,
            "idle_s": idle_s,
            "idle_new_frames": len(after_idle) - len(before_idle),
            "final_text_present": text_value in result.observation.text,
            "isolation_marker": text_value,
        }
    finally:
        session.close()


@requires_chrome
def test_three_users_concurrent_real_moves_active_frames_and_idle(tmp_path):
    fixture = FixtureServer().start()
    try:
        target = Target(
            name="三用户并发样例",
            entry=fixture.base_url + "/motion",
            version="A",
            platform="web",
            environment="local",
            seed_scheme="none",
        )
        barrier = threading.Barrier(3)
        global_t0 = time.monotonic()
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [
                pool.submit(_run_user, tmp_path, target, index, barrier, global_t0)
                for index in range(3)
            ]
            results = [future.result(timeout=120) for future in futures]

        assert {item["case_id"] for item in results} == {"CONC-01", "CONC-02", "CONC-03"}
        assert {item["isolation_marker"] for item in results} == {
            "三用户并发-1",
            "三用户并发-2",
            "三用户并发-3",
        }
        profile_dirs = [tmp_path / "browser" / item["case_id"] for item in results]
        assert len({str(path) for path in profile_dirs}) == 3
        assert all(path.is_dir() and any(path.iterdir()) for path in profile_dirs)
        evidence_dirs = [tmp_path / "evidence" / item["case_id"] for item in results]
        assert len({str(path) for path in evidence_dirs}) == 3
        for item, evidence_dir in zip(results, evidence_dirs):
            assert [frame["step"] for frame in item["frames"]] == [0, 1, 2, 3, 4]
            assert [action["type"] for action in item["actions"]] == [
                "click",
                "fill",
                "select",
                "click",
            ]
            assert all(action["ok"] for action in item["actions"])
            assert item["idle_new_frames"] == 0
            assert item["idle_s"] >= 1.1
            assert sorted(path.name for path in evidence_dir.glob("step-*.png")) == [
                f"step-{step:04d}.png" for step in range(5)
            ]
            assert all(action["move_count"] >= 9 for action in item["actions"])
            assert all(action["move_span_ms"] >= 110 for action in item["actions"]), [
                (item["case_id"], action["move_span_ms"]) for action in item["actions"]
            ]

        # Real concurrency: at least two users' action windows overlap in wall time.
        windows = [
            (action["start_ms"], action["end_ms"], item["case_id"])
            for item in results
            for action in item["actions"]
        ]
        overlap_pairs = 0
        max_concurrent = 0
        events = []
        for start, end, case_id in windows:
            events.append((start, 1, case_id))
            events.append((end, -1, case_id))
        events.sort(key=lambda event: (event[0], event[1]))
        active: set[str] = set()
        for _time_ms, delta, case_id in events:
            if delta > 0:
                active.add(case_id)
                max_concurrent = max(max_concurrent, len(active))
            else:
                active.discard(case_id)
        for i, (start_a, end_a, case_a) in enumerate(windows):
            for start_b, end_b, case_b in windows[i + 1 :]:
                if case_a != case_b and max(start_a, start_b) < min(end_a, end_b):
                    overlap_pairs += 1
        assert overlap_pairs > 0, "three Chrome sessions did not act in parallel"
        assert max_concurrent >= 2, max_concurrent

        summary = {
            "users": results,
            "overlap_pairs": overlap_pairs,
            "max_concurrent_users": max_concurrent,
            "all_frame_intervals_ms": [
                value for item in results for value in item["frame_intervals_ms"]
            ],
            "all_action_wall_ms": [
                action["wall_ms"] for item in results for action in item["actions"]
            ],
            "all_move_counts": [
                action["move_count"] for item in results for action in item["actions"]
            ],
            "all_move_spans_ms": [
                action["move_span_ms"] for item in results for action in item["actions"]
            ],
        }
        print("THREE_USER_BENCH " + json.dumps(summary, ensure_ascii=False))
    finally:
        fixture.stop()
