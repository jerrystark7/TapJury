"""Runtime DNS/public-IP re-validation when plan.safety.require_public_ips is true (T-033 / V-03).

Covers:
* unit: per-request DNS re-resolution (rebinding: public then loopback -> blocked),
  private/metadata/loopback/IPv4-mapped/non-resolving hosts blocked, child/OOPIF
  requests, WebSocket close code 1008, and no behaviour change when disabled;
* real Chrome: localhost entry blocked when enabled and working when disabled,
  redirect/subresource/OOPIF/WS blocked without touching the target, and
  open_app entry guarded.
"""
from __future__ import annotations

import json
import socket
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from fixture_server import FixtureServer
from tapjury.shared import safety as shared_safety
from tapjury.shared.executor import Action
from tapjury.shared.models import Acceptance, Case, EvidenceCheckpoint, Target, UserProfile
from tapjury.web import WebExecutor, WebExecutorError, WebSession, chrome_available
from tapjury.web import executor as executor_module

requires_chrome = pytest.mark.skipif(
    not chrome_available(),
    reason="真实 Chrome 未安装（TAPJURY_CHROME_PATH 或 /Applications/Google Chrome.app），跳过实机冒烟",
)


def make_target(entry: str) -> Target:
    return Target(
        name="本地测试页",
        entry=entry,
        version="A",
        platform="web",
        environment="local",
    )


def make_case(case_id: str) -> Case:
    return Case(
        case_id=case_id,
        title="公网复验样例",
        feature="运行时 DNS 复验",
        priority="P1",
        scope="must",
        user_id="U1",
        goal="验证公网 IP 校验",
        preconditions="本地测试页",
        acceptance=Acceptance(pass_when="通过", fail_when="失败", blocked_when="阻塞"),
        evidence_required=[EvidenceCheckpoint(id="check", when="最终画面")],
    )


def make_user() -> UserProfile:
    return UserProfile(user_id="U1", name="测试用户", persona="谨慎", seed=None)


def find_element(obs, role: str, name: str):
    for element in obs.elements:
        if element.role == role and element.name == name:
            return element
    raise AssertionError(f"element not found: {role} {name!r} in {obs.elements!r}")


class FakeCDP:
    def __init__(self) -> None:
        self.sent: list[tuple[str, dict[str, Any]]] = []

    def send(self, method: str, params: dict[str, Any] | None = None) -> None:
        self.sent.append((method, params or {}))


class FakeWSRoute:
    def __init__(self, url: str) -> None:
        self.url = url
        self.connected = False
        self.closed: list[tuple[Any, Any]] = []

    def connect_to_server(self):
        self.connected = True
        return object()

    def close(self, code: int | None = None, reason: str | None = None) -> None:
        self.closed.append((code, reason))


def _plan(run_dir: Path, safety: dict[str, Any]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "plan.json").write_text(
        json.dumps({"safety": safety}, ensure_ascii=False), encoding="utf-8"
    )


# --------------------------------------------------------------- unit tests


def test_require_public_ips_flag_loader_is_defensive_unit(tmp_path):
    assert executor_module._load_require_public_ips(tmp_path) is False
    (tmp_path / "plan.json").write_text("{broken", encoding="utf-8")
    assert executor_module._load_require_public_ips(tmp_path) is False
    for value in (None, "true", 1, [], {}):
        (tmp_path / "plan.json").write_text(
            json.dumps({"safety": {"require_public_ips": value}}), encoding="utf-8"
        )
        assert executor_module._load_require_public_ips(tmp_path) is False, value
    (tmp_path / "plan.json").write_text(
        json.dumps({"safety": {"require_public_ips": True}}), encoding="utf-8"
    )
    assert executor_module._load_require_public_ips(tmp_path) is True


def test_require_public_ips_reblocks_dns_rebinding_unit(tmp_path, monkeypatch):
    run_dir = tmp_path / "rebind"
    _plan(run_dir, {"allow_remote": True, "require_public_ips": True})
    target = make_target("http://rebind.test:8765/")
    calls: list[tuple[str, Any]] = []

    def fake_resolve(host: str, getaddrinfo=None) -> bool:
        calls.append((host, getaddrinfo))
        # First answer is public; second answer (rebound) is loopback.
        return len(calls) == 1

    monkeypatch.setattr(executor_module, "resolve_public_host", fake_resolve)
    session = WebSession(run_dir=run_dir, target=target, case_id="DNS-UNIT")
    cdp = FakeCDP()
    session._cdp = cdp
    session._main_frame_id = "F-main"
    try:
        assert session._require_public_ips is True

        def pause(url: str, resource_type: str = "Document", frame_id: str = "F-main") -> None:
            session._on_cdp_request_paused({
                "requestId": f"r{len(cdp.sent)}",
                "request": {"url": url},
                "resourceType": resource_type,
                "frameId": frame_id,
            })

        pause("http://rebind.test:8765/app")
        assert cdp.sent[-1][0] == "Fetch.continueRequest"
        assert len(calls) == 1
        assert calls[0][0] == "rebind.test"
        assert calls[0][1] is socket.getaddrinfo

        pause("http://rebind.test:8765/next")
        assert cdp.sent[-1][0] == "Fetch.failRequest"
        assert cdp.sent[-1][1]["errorReason"] == "BlockedByClient"
        assert len(calls) == 2  # re-resolved; no positive cache
        assert "http://rebind.test:8765/next" in session._blocked_requests
        assert "http://rebind.test:8765/next" in session._blocked_navigations

        # Every subsequent request also re-resolves and stays blocked.
        pause("http://rebind.test:8765/third", resource_type="Script", frame_id=None)
        assert cdp.sent[-1][0] == "Fetch.failRequest"
        assert len(calls) == 3

        # Default mode (no require_public_ips) never calls the DNS guard.
        (run_dir / "plan.json").write_text(
            json.dumps({"safety": {"allow_remote": True}}), encoding="utf-8"
        )
        monkeypatch.setattr(
            executor_module,
            "resolve_public_host",
            lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("DNS guard must not run")),
        )
        default_session = WebSession(run_dir=run_dir, target=target, case_id="DNS-OFF")
        default_cdp = FakeCDP()
        default_session._cdp = default_cdp
        default_session._main_frame_id = "F-main"
        try:
            assert default_session._require_public_ips is False
            default_session._on_cdp_request_paused({
                "requestId": "x1",
                "request": {"url": "http://rebind.test:8765/app"},
                "resourceType": "Document",
                "frameId": "F-main",
            })
            assert default_cdp.sent[-1][0] == "Fetch.continueRequest"
        finally:
            default_session.close()
    finally:
        session.close()


def test_require_public_ips_blocks_private_metadata_loopback_mapped_nodns_and_child_ws_unit(
    tmp_path, monkeypatch
):
    run_dir = tmp_path / "literal"
    blocked_hosts = [
        ("http://127.0.0.1:8765/app", "127.0.0.1"),
        ("http://10.0.0.5:8765/app", "10.0.0.5"),
        ("http://169.254.169.254/latest/meta-data", "169.254.169.254"),
        ("http://[::1]:8765/app", "::1"),
        ("http://[::ffff:127.0.0.1]:8765/app", "::ffff:127.0.0.1"),
    ]
    allowed = [
        "http://127.0.0.1:8765",
        "http://10.0.0.5:8765",
        "http://169.254.169.254",
        "http://[::1]:8765",
        "http://[::ffff:127.0.0.1]:8765",
        "http://no-dns.test:8765",
    ]
    _plan(
        run_dir,
        {
            "allow_remote": True,
            "require_public_ips": True,
            "allowed_origins": allowed,
        },
    )
    target = make_target("http://public.test:8765/")
    lookups: list[str] = []

    import ipaddress

    def resolver(host, port, *args, **kwargs):
        lookups.append(str(host))
        if host == "public.test":
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 0))]
        if host == "no-dns.test":
            raise socket.gaierror(socket.EAI_NONAME, "no such host")
        try:
            ip = ipaddress.ip_address(str(host))
        except ValueError:
            raise AssertionError(f"unexpected DNS lookup: {host}") from None
        if ip.version == 6:
            return [(socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (str(host), 0, 0, 0))]
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (str(host), 0))]

    monkeypatch.setattr(executor_module.socket, "getaddrinfo", resolver)
    session = WebSession(run_dir=run_dir, target=target, case_id="DNS-LIT")
    cdp = FakeCDP()
    session._cdp = cdp
    session._main_frame_id = "F-main"
    try:
        def pause(url: str, resource_type: str = "Document", frame_id: str = "F-main") -> None:
            session._on_cdp_request_paused({
                "requestId": f"r{len(cdp.sent)}",
                "request": {"url": url},
                "resourceType": resource_type,
                "frameId": frame_id,
            })

        pause("http://public.test:8765/app")
        assert cdp.sent[-1][0] == "Fetch.continueRequest"

        for url, _host in blocked_hosts:
            pause(url)
            assert cdp.sent[-1][0] == "Fetch.failRequest", url
            assert cdp.sent[-1][1]["errorReason"] == "BlockedByClient"
            assert url in session._blocked_requests

        pause("http://no-dns.test:8765/app", resource_type="Script", frame_id=None)
        assert cdp.sent[-1][0] == "Fetch.failRequest"
        assert "http://no-dns.test:8765/app" in session._blocked_requests

        # Non-http(s) schemes keep their existing pass/block rules (no DNS).
        before = len(lookups)
        pause("about:blank", resource_type="Other", frame_id=None)
        assert cdp.sent[-1][0] == "Fetch.continueRequest"
        assert len(lookups) == before

        # Child target (OOPIF/worker) path performs the same public-IP check.
        child_calls: list[tuple[str, str, dict[str, Any] | None]] = []
        session._child_sessions = {"S-child": {"cdp": None, "next_id": 0}}

        def fake_child_send(session_id: str, method: str, params: dict[str, Any] | None = None) -> None:
            child_calls.append((session_id, method, params))

        session._child_send = fake_child_send  # type: ignore[method-assign]

        def child_pause(url: str) -> None:
            session._handle_child_request_paused(
                "S-child", {"requestId": f"c{len(child_calls)}", "request": {"url": url}}
            )

        child_pause("http://public.test:8765/frame")
        assert child_calls[-1][1] == "Fetch.continueRequest"
        child_pause("http://10.0.0.5:8765/frame")
        assert child_calls[-1][1] == "Fetch.failRequest"
        assert child_calls[-1][2]["errorReason"] == "BlockedByClient"
        assert "http://10.0.0.5:8765/frame" in session._blocked_requests
        child_pause("http://no-dns.test:8765/frame")
        assert child_calls[-1][1] == "Fetch.failRequest"
        child_pause("ws://10.0.0.5:8765/ws")
        assert child_calls[-1][1] == "Fetch.failRequest"
        assert child_calls[-1][2]["errorReason"] == "BlockedByClient"

        # route_web_socket path: blocked non-public WS closes with 1008 and never connects.
        blocked_ws = FakeWSRoute("ws://10.0.0.5:8765/ws")
        session._on_web_socket(blocked_ws)
        assert blocked_ws.connected is False
        assert blocked_ws.closed and blocked_ws.closed[-1][0] == 1008
        assert "ws://10.0.0.5:8765/ws" in session._blocked_requests

        allowed_ws = FakeWSRoute("ws://public.test:8765/ws")
        session._on_web_socket(allowed_ws)
        assert allowed_ws.connected is True
        assert allowed_ws.closed == []
    finally:
        session._cdp = None
        session.close()


# ------------------------------------------------------- real Chrome tests


@requires_chrome
def test_require_public_ips_blocks_localhost_entry_and_disabled_mode_works_real_chrome(tmp_path):
    server = FixtureServer().start()
    try:
        entry = f"http://localhost:{server.port}/motion"
        blocked_run = tmp_path / "blocked"
        _plan(blocked_run, {"allow_remote": True, "require_public_ips": True})
        executor = WebExecutor(blocked_run, make_target(entry))
        with pytest.raises(WebExecutorError) as excinfo:
            executor.start_session(make_case("PUB-01"), make_user())
        message = str(excinfo.value)
        assert message.startswith("blocked out-of-scope navigation: "), message
        assert entry in message
        assert server.raw_requests() == []
        # Failed start cleaned up its profile/browser resources; a second attempt fails the same way.
        with pytest.raises(WebExecutorError):
            executor.start_session(make_case("PUB-02"), make_user())

        # Same localhost entry succeeds when require_public_ips is absent/false.
        normal_run = tmp_path / "normal"
        normal_executor = WebExecutor(normal_run, make_target(entry))
        session = normal_executor.start_session(make_case("PUB-03"), make_user())
        try:
            obs = session.observe(0)
            assert obs.app_state == "open"
            assert obs.title == "指针移动样例"
            assert obs.url == entry
            assert "/motion" in server.requested_paths()
        finally:
            session.close()
    finally:
        server.stop()


@requires_chrome
def test_require_public_ips_guards_subresources_redirect_oopif_and_websocket_real_chrome(
    tmp_path, monkeypatch
):
    primary = FixtureServer().start()
    secondary = FixtureServer().start()
    iframe_host = FixtureServer().start()
    state = {"allow_primary": True}

    real_resolve = shared_safety.resolve_public_host
    lookups: list[str] = []

    def fake_getaddrinfo(host, port, *args, **kwargs):
        if host == "127.0.0.1" and state["allow_primary"]:
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 0))]
        if host == "127.0.0.1":
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 0))]
        if host == "localhost":
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 0))]
        raise AssertionError(f"unexpected DNS lookup: {host}")

    def fake_resolve(host: str, getaddrinfo=None) -> bool:
        lookups.append(host)
        return real_resolve(host, getaddrinfo=fake_getaddrinfo)

    monkeypatch.setattr(executor_module, "resolve_public_host", fake_resolve)
    try:
        blocked_secondary_origin = f"http://localhost:{secondary.port}"
        blocked_iframe_origin = f"http://localhost:{iframe_host.port}"
        safety = {
            "allow_remote": True,
            "require_public_ips": True,
            "allowed_origins": [blocked_secondary_origin, blocked_iframe_origin],
        }

        # A. Subresource + server-side 302 redirect hop to an allowed-origin
        # hostname that resolves non-public: both blocked before any network contact.
        run_a = tmp_path / "subresource_redirect"
        _plan(run_a, safety)
        entry_a = (
            f"http://127.0.0.1:{primary.port}/origin"
            f"?other={quote(blocked_secondary_origin, safe='')}"
        )
        executor_a = WebExecutor(run_a, make_target(entry_a))
        session_a = executor_a.start_session(make_case("PUB-A"), make_user())
        try:
            res = session_a.act(Action(type="wait"), 1)
            assert res.ok, res.error
            meta_urls = list((res.meta or {}).get("blocked_requests") or [])
            assert any(
                url == f"{blocked_secondary_origin}/pixel.png" for url in meta_urls
            ), meta_urls
            assert "图片状态：被拦截" in res.observation.text
            assert secondary.requested_paths() == []

            link = find_element(res.observation, role="link", name="经重定向前往第二端口")
            res = session_a.act(Action(type="click", target=link.id), 2)
            assert not res.ok
            assert res.error == (
                f"blocked out-of-scope navigation: {blocked_secondary_origin}/second"
            )
            assert res.observation.app_state == "open"
            assert res.observation.step == 2
            assert secondary.requested_paths() == []
            assert "localhost" in lookups
        finally:
            session_a.close()

        # B. Cross-site OOPIF iframe on localhost (allowed origin, non-public DNS).
        run_b = tmp_path / "oopif"
        _plan(run_b, safety)
        frame_url = f"{blocked_iframe_origin}/frame"
        entry_b = (
            f"http://127.0.0.1:{primary.port}/iframe-host"
            f"?frame={quote(frame_url, safe='')}"
        )
        executor_b = WebExecutor(run_b, make_target(entry_b))
        session_b = executor_b.start_session(make_case("PUB-B"), make_user())
        try:
            meta_urls_b: list[str] = []
            obs_b = session_b.observe(0)
            for step in range(1, 8):
                res = session_b.act(Action(type="wait"), step)
                assert res.ok, res.error
                meta_urls_b.extend((res.meta or {}).get("blocked_requests") or [])
                obs_b = res.observation
                if any(frame_url in url for url in meta_urls_b):
                    break
            assert iframe_host.requested_paths() == []
            assert any(frame_url in url for url in meta_urls_b), meta_urls_b
            assert "iframe:frame-ready" not in obs_b.text
            assert obs_b.app_state == "open"
        finally:
            session_b.close()

        # C. WebSocket to allowed-origin localhost host is closed (1008), never connects.
        run_c = tmp_path / "websocket"
        _plan(run_c, safety)
        ws_target = f"ws://localhost:{secondary.port}/ws"
        entry_c = (
            f"http://127.0.0.1:{primary.port}/ws"
            f"?target={quote(ws_target, safe='')}"
        )
        executor_c = WebExecutor(run_c, make_target(entry_c))
        session_c = executor_c.start_session(make_case("PUB-C"), make_user())
        try:
            meta_urls_c: list[str] = []
            obs_c = session_c.observe(0)
            for step in range(1, 7):
                res = session_c.act(Action(type="wait"), step)
                assert res.ok, res.error
                meta_urls_c.extend((res.meta or {}).get("blocked_requests") or [])
                obs_c = res.observation
                if any(ws_target in url for url in meta_urls_c):
                    break
            assert secondary.ws_connection_count() == 0
            assert any(ws_target in url for url in meta_urls_c), meta_urls_c
            assert "ws:open" not in obs_c.text
        finally:
            session_c.close()

        # D. open_app entry navigation passes the same guard: flip DNS to non-public.
        run_d = tmp_path / "open_app"
        _plan(run_d, safety)
        executor_d = WebExecutor(run_d, make_target(f"http://127.0.0.1:{primary.port}/motion"))
        session_d = executor_d.start_session(make_case("PUB-D"), make_user())
        try:
            obs_d = session_d.observe(0)
            assert obs_d.app_state == "open"
            before = len(primary.raw_requests())
            state["allow_primary"] = False
            res = session_d.act(Action(type="open_app"), 1)
            assert not res.ok
            assert res.error is not None and res.error.startswith(
                "blocked out-of-scope navigation: "
            ), res.error
            assert res.observation.app_state == "closed"
            assert len(primary.raw_requests()) == before
        finally:
            session_d.close()
    finally:
        primary.stop()
        secondary.stop()
        iframe_host.stop()
