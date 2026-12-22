#!/usr/bin/env python3
"""TapJury local todo sample app (synthetic data only, loopback only).

Serves a small Chinese to-do web app from ``static/`` using only the Python
standard library. All data is synthetic and lives in the browser's
localStorage; the server delivers static assets only (no external requests,
no CDN, no fonts, no images).

Usage::

    uv run python samples/todo-app/server.py --port 8766

With ``--port 0`` the OS picks a free port; the first stdout line is
``todo-app listening on http://127.0.0.1:<port>/``.
"""
from __future__ import annotations

import argparse
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

STATIC_DIR = Path(__file__).resolve().parent / "static"
ALLOWED_HOSTS = ("127.0.0.1", "localhost")

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
}

STATIC_ROUTES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/assets/app.js": "app.js",
    "/assets/style.css": "style.css",
}


class TodoHandler(BaseHTTPRequestHandler):
    """Serve the static todo app."""

    server_version = "TodoSample/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _send(self, status: int, body: bytes = b"", content_type: str = "text/plain; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _serve_static(self, name: str) -> None:
        file_path = STATIC_DIR / name
        try:
            body = file_path.read_bytes()
        except OSError:
            self._send(404, b"not found\n")
            return
        content_type = CONTENT_TYPES.get(file_path.suffix, "application/octet-stream")
        self._send(200, body, content_type)

    def do_GET(self) -> None:  # noqa: N802
        path = urlsplit(self.path).path
        static_name = STATIC_ROUTES.get(path)
        if static_name is not None:
            self._serve_static(static_name)
            return
        self._send(404, b"not found\n")

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()


class TodoServer(ThreadingHTTPServer):
    daemon_threads = True


def build_server(host: str, port: int) -> TodoServer:
    return TodoServer((host, port), TodoHandler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="本地待办样例应用（仅合成数据，仅本地回环）")
    parser.add_argument("--port", type=int, default=8766, help="监听端口；0 表示由系统分配空闲端口")
    parser.add_argument("--host", default="127.0.0.1", choices=ALLOWED_HOSTS, help="仅允许回环地址")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    try:
        httpd = build_server(args.host, args.port)
    except OSError as exc:
        print(
            f"todo-app: cannot bind {args.host}:{args.port}: {exc.strerror or exc}",
            file=sys.stderr,
        )
        return 1
    actual_port = httpd.server_address[1]
    url = f"http://{args.host}:{actual_port}/"
    sys.stdout.write(f"todo-app listening on {url}\n")
    sys.stdout.flush()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
