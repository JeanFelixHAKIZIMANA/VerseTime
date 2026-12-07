"""Loading screen shown while the app starts.

A tiny web server answers on the app's port at once and serves splash.html
for every page. The splash page keeps asking /api/state; this server answers
503 until it is stopped and the real app takes over the same port, then the
page reloads into the operator or projector screen.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB = Path(__file__).parent / "web"


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path.startswith("/static/icon/"):
            f = WEB / "icon" / Path(path).name
            if f.is_file():
                return self._send(200, f.read_bytes(), "image/svg+xml" if f.suffix == ".svg" else "image/png")
        if path.startswith("/api/") or path == "/ws":
            return self._send(503, b'{"loading": true}', "application/json")
        self._send(200, (WEB / "splash.html").read_bytes(), "text/html; charset=utf-8")

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Splash:
    def __init__(self, host: str, port: int):
        self.server = None
        try:
            self.server = ThreadingHTTPServer((host, port), _Handler)
            self.server.daemon_threads = True
        except OSError:  # port busy (app already open?): no splash
            return
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def running(self) -> bool:
        return self.server is not None

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
