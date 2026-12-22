"""Tiny local HTTP fixture server for real-Chrome executor tests (no external network)."""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

FIXTURES_DIR = Path(__file__).with_name("fixtures")
_ROUTES = {
    "/": "main.html",
    "/page2": "page2.html",
    "/app": "app.html",
    "/seed": "seed.html",
    "/safety": "safety.html",
}
_LONG_TEXT = "很长的可见文本。" * 1500  # 12000 chars


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (stdlib name)
        path = urlsplit(self.path).path
        if path == "/long":
            body = (
                '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
                "<title>长文本</title></head><body><p>" + _LONG_TEXT + "</p></body></html>"
            ).encode("utf-8")
            content_type = "text/html; charset=utf-8"
        else:
            name = _ROUTES.get(path)
            if name is None:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = (FIXTURES_DIR / name).read_bytes()
            content_type = "text/html; charset=utf-8"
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
        self.port = int(self._server.server_address[1])
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def start(self) -> "FixtureServer":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)
