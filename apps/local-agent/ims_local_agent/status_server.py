"""Localhost-only control/status endpoint used by the Tauri desktop app.

    GET  /status    -> {"worker_id", "status", "status_detail", "running": true, ...}
    GET  /models    -> {"models": [...registry summary...]}
    POST /shutdown  -> graceful stop: the running job is abandoned via fail(retryable=true), then the agent exits

Bound to 127.0.0.1 only (port: IMS_AGENT_STATUS_PORT, default 8765). Requests with a non-localhost Host header are
rejected (DNS-rebinding protection), and browser requests are only accepted from the Tauri webview origins."""
from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_PORT = 8765
ALLOWED_ORIGINS = {"tauri://localhost", "http://tauri.localhost", "https://tauri.localhost", "http://localhost:1420"}
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}


def status_port() -> int:
    return int(os.environ.get("IMS_AGENT_STATUS_PORT", DEFAULT_PORT))


def make_handler(get_status: Callable[[], dict], get_models: Callable[[], list], on_shutdown: Callable[[], None] | None):
    class Handler(BaseHTTPRequestHandler):
        server_version = "ims-agent"

        def log_message(self, *_):  # keep agent stdout/stderr clean
            pass

        def _send(self, code: int, body: dict):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            origin = self.headers.get("Origin")
            if origin in ALLOWED_ORIGINS:
                self.send_header("Access-Control-Allow-Origin", origin)
            self.end_headers()
            self.wfile.write(data)

        def _allowed(self) -> bool:
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            origin = self.headers.get("Origin")
            return host in ALLOWED_HOSTS and (not origin or origin in ALLOWED_ORIGINS)

        def do_GET(self):  # noqa: N802
            if not self._allowed():
                return self._send(403, {"error": "forbidden"})
            if self.path == "/status":
                return self._send(200, {"running": True, **get_status()})
            if self.path == "/models":
                return self._send(200, {"models": get_models()})
            return self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            if not self._allowed():
                return self._send(403, {"error": "forbidden"})
            if self.path == "/shutdown" and on_shutdown is not None:
                self._send(202, {"ok": True, "message": "shutting down"})
                threading.Thread(target=on_shutdown, daemon=True).start()
                return None
            return self._send(404, {"error": "not found"})

    return Handler


def start(port: int | None, get_status, get_models, on_shutdown=None) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port if port is not None else status_port()),
                              make_handler(get_status, get_models, on_shutdown))
    threading.Thread(target=srv.serve_forever, daemon=True, name="agent-status").start()
    return srv
