"""Tiny local HTTP fixture server for real-Chrome executor tests (no external network)."""
from __future__ import annotations

import base64
import hashlib
import struct
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

FIXTURES_DIR = Path(__file__).with_name("fixtures")
_ROUTES = {
    "/": "main.html",
    "/page2": "page2.html",
    "/app": "app.html",
    "/seed": "seed.html",
    "/safety": "safety.html",
    "/geometry": "geometry.html",
    "/origin": "origin.html",
    "/second": "second.html",
    "/ws": "ws.html",
    "/iframe-host": "iframe_host.html",
    "/frame": "frame.html",
    "/motion": "motion.html",
    "/animated": "animated.html",
}
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_LONG_TEXT = "很长的可见文本。" * 1500  # 12000 chars


def _solid_png(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    """Build a minimal valid RGB PNG (1x1 is enough for the image-load probe)."""
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


_PIXEL_PNG = _solid_png(1, 1, (36, 85, 195))


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (stdlib name)
        parsed = urlsplit(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        owner = getattr(self.server, "fixture", None)
        if owner is not None:
            owner.record("GET", self.path)
        if path == "/ws" and self.headers.get("Upgrade", "").lower() == "websocket":
            self._handle_websocket(owner, path)
            return

        if path == "/redirect":
            target = (query.get("to") or [""])[0]
            self.send_response(302)
            if target:
                self.send_header("Location", target)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/pixel.png":
            self._send_bytes(_PIXEL_PNG, "image/png")
            return
        if path == "/long":
            body = (
                '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
                "<title>长文本</title></head><body><p>" + _LONG_TEXT + "</p></body></html>"
            ).encode("utf-8")
            self._send_bytes(body, "text/html; charset=utf-8")
            return
        name = _ROUTES.get(path)
        if name is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._send_bytes((FIXTURES_DIR / name).read_bytes(), "text/html; charset=utf-8")

    def _handle_websocket(self, owner: object, path: str) -> None:
        key = self.headers.get("Sec-WebSocket-Key", "")
        accept = base64.b64encode(
            hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        response = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        )
        try:
            self.connection.sendall(response.encode("ascii"))
        except OSError:
            return
        self.close_connection = True
        if owner is not None:
            owner.record_ws(path)  # type: ignore[attr-defined]
        try:
            self.connection.settimeout(10.0)
            while True:
                data = self.connection.recv(1024)
                if not data:
                    break
        except OSError:
            pass

    def _send_bytes(self, body: bytes, content_type: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:  # keep test output quiet
        return


class FixtureServer:
    """Serves the local fixture pages on an ephemeral 127.0.0.1 port."""

    def __init__(self) -> None:
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._server.fixture = self  # type: ignore[attr-defined]
        self.port = int(self._server.server_address[1])
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.requests: list[tuple[str, str]] = []
        self.ws_connections: list[str] = []
        self._requests_lock = threading.Lock()
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def record(self, method: str, raw_path: str) -> None:
        with self._requests_lock:
            self.requests.append((method, raw_path))

    def record_ws(self, path: str) -> None:
        with self._requests_lock:
            self.ws_connections.append(path)

    def ws_connection_count(self) -> int:
        with self._requests_lock:
            return len(self.ws_connections)

    def requested_paths(self) -> list[str]:
        with self._requests_lock:
            return [urlsplit(raw).path for _method, raw in self.requests]

    def raw_requests(self) -> list[str]:
        with self._requests_lock:
            return [raw for _method, raw in self.requests]

    def start(self) -> "FixtureServer":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)
