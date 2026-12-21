"""Local HTTP API exposed to the Electron renderer.

Endpoints
---------
GET  /api/health                    -> {"ok": true, ...}
GET  /api/state                     -> full UI state snapshot
POST /api/call  {"op": "...", "args": {...}}  -> RPC
GET  /api/frame?pane=vr|axial|...   -> JPEG frame
GET  /api/thumb?id=<case-id>        -> JPEG thumbnail
GET  /api/events                    -> Server-Sent-Events (progress/state/log)

Every request must carry the session token (``?t=`` or ``X-FA-Token``).
Frames are served as plain image responses so the renderer can just point an
``<img>`` element at them.
"""

from __future__ import annotations

import json
import os
import queue
import secrets
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse


def _json_bytes(payload: Dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


class _QuietServer(ThreadingHTTPServer):
    """HTTPServer that ignores client disconnects (renderer reload / window close)."""

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


class ApiServer:
    def __init__(self, session, host: str = "127.0.0.1", port: int = 0,
                 token: Optional[str] = None) -> None:
        self.session = session
        self.token = token or secrets.token_urlsafe(16)
        self.httpd = _QuietServer((host, port), self._make_handler())
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, name="http", daemon=True)
        self._write_discovery()

    def _write_discovery(self) -> None:
        """Publish endpoint info so an MCP client (or stdio bridge) can connect."""
        try:
            from . import mcp as mcp_mod
            info = {
                "transport": "http",
                "endpoint": f"http://127.0.0.1:{self.port}/mcp?t={self.token}",
                "url": f"http://127.0.0.1:{self.port}",
                "port": self.port,
                "token": self.token,
                "tools": len(mcp_mod.TOOL_DEFS),
                "resources": [r[0] for r in mcp_mod.RESOURCES],
                "stdio": "python -m faceatlas.mcp_stdio",
                "updated": time.time(),
            }
            self.session.mcp_endpoint = info["endpoint"]
            self.session.mcp_stdio = info["stdio"]
            path = os.path.join(self.session.logs_dir, "mcp.json")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(info, fh, ensure_ascii=False, indent=2)
        except Exception:                                   # noqa: BLE001
            pass

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        try:
            self.httpd.shutdown()
        except Exception:                                       # noqa: BLE001
            pass

    # ------------------------------------------------------------------ handlers
    def _make_handler(self):
        session = self.session
        token = self.token

        class Handler(BaseHTTPRequestHandler):
            server_version = "FaceAtlasEngine/0.1"
            protocol_version = "HTTP/1.1"

            # ---- helpers -------------------------------------------------
            def log_message(self, fmt, *args):                  # silence default logging
                return

            def _cors(self) -> None:
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-FA-Token")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

            def _authorized(self, query: Dict[str, list]) -> bool:
                supplied = self.headers.get("X-FA-Token") or (query.get("t", [""])[0])
                return supplied == token

            def _send(self, code: int, body: bytes, ctype: str,
                      extra: Optional[Dict[str, str]] = None) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store, max-age=0")
                self._cors()
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def _json(self, payload: Dict, code: int = 200) -> None:
                self._send(code, _json_bytes(payload), "application/json; charset=utf-8")

            def _error(self, code: int, message: str) -> None:
                self._json({"ok": False, "error": message}, code)

            # ---- verbs ---------------------------------------------------
            def do_OPTIONS(self):                               # noqa: N802
                self.send_response(204)
                self._cors()
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_POST(self):                                  # noqa: N802
                url = urlparse(self.path)
                query = parse_qs(url.query)
                if not self._authorized(query):
                    self._error(403, "bad token")
                    return
                if url.path == "/mcp":
                    length = int(self.headers.get("Content-Length") or 0)
                    raw = self.rfile.read(length) if length else b"{}"
                    try:
                        payload = json.loads(raw.decode("utf-8"))
                    except Exception:                       # noqa: BLE001
                        self._json({"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32700, "message": "parse error"}})
                        return
                    if isinstance(payload, list):
                        replies = [session.mcp.handle(item) for item in payload]
                        replies = [r for r in replies if r is not None]
                        self._json(replies)
                        return
                    reply = session.mcp.handle(payload)
                    self._json(reply or {})
                    return
                if url.path != "/api/call":
                    self._error(404, "not found")
                    return
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except Exception:                               # noqa: BLE001
                    self._error(400, "bad json")
                    return
                op = payload.get("op", "")
                args = payload.get("args") or {}
                t0 = time.time()
                try:
                    result = session.call(op, args)
                    result = {"ok": True, "result": result, "ms": round((time.time() - t0) * 1000, 1)}
                except Exception as exc:                        # noqa: BLE001
                    traceback.print_exc()
                    result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
                self._json(result)

            def do_GET(self):                                   # noqa: N802
                url = urlparse(self.path)
                query = parse_qs(url.query)
                path = url.path
                if path == "/api/health":
                    self._json({"ok": True, "app": "face-atlas", "time": time.time()})
                    return
                if not self._authorized(query):
                    self._error(403, "bad token")
                    return
                try:
                    if path == "/api/state":
                        self._json({"ok": True, "state": session.state()})
                        return
                    if path == "/api/samples":
                        self._json({"ok": True, "root": session.root,
                                    "cases": [c.as_dict() for c in session.cases]})
                        return
                    if path == "/api/frame":
                        pane = (query.get("pane") or ["vr"])[0]
                        w = int((query.get("w") or ["800"])[0])
                        h = int((query.get("h") or ["600"])[0])
                        q = int((query.get("q") or ["90"])[0])
                        data, ctype = session.frame(pane, w, h, q)
                        self._send(200, data, ctype)
                        return
                    if path == "/api/skill/file":
                        name = (query.get("name") or [""])[0]
                        rec = (query.get("rec") or [""])[0]
                        data, ctype = session.skill_file(name, rec)
                        if data is None:
                            self._error(404, "file not found")
                            return
                        self._send(200, data, ctype or "application/octet-stream")
                        return
                    if path == "/api/mcp/log":
                        limit = int((query.get("limit") or ["120"])[0])
                        self._json({"ok": True, "log": session.mcp_log_snapshot(limit),
                                    "mcp": session.mcp_state()})
                        return
                    if path == "/api/thumb":
                        ident = (query.get("id") or [""])[0]
                        info = next((c for c in session.cases if c.id == ident), None)
                        if info is None:
                            self._error(404, "unknown case")
                            return
                        from . import dcm as dcm_mod
                        _, _, thumb = dcm_mod.cache_paths(session.cache_root, ident)
                        if not os.path.isfile(thumb):
                            dcm_mod.make_thumbnail(info, thumb)
                        if not os.path.isfile(thumb):
                            self._error(500, "thumbnail failed")
                            return
                        with open(thumb, "rb") as fh:
                            self._send(200, fh.read(), "image/jpeg")
                        return
                    if path == "/api/events":
                        self._stream_events()
                        return
                    if path == "/api/shutdown":
                        self._json({"ok": True})
                        threading.Thread(target=session.shutdown, daemon=True).start()
                        return
                    self._error(404, "not found")
                except Exception as exc:                        # noqa: BLE001
                    traceback.print_exc()
                    self._error(500, f"{type(exc).__name__}: {exc}")

            # ---- SSE -----------------------------------------------------
            def _stream_events(self) -> None:
                q = session.subscribe()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "keep-alive")
                self._cors()
                self.end_headers()
                try:
                    self.wfile.write(b"retry: 1500\n\n")
                    self.wfile.flush()
                    last = time.time()
                    while True:
                        try:
                            payload = q.get(timeout=1.0)
                            data = json.dumps(payload, ensure_ascii=False)
                            self.wfile.write(f"data: {data}\n\n".encode("utf-8"))
                            self.wfile.flush()
                            last = time.time()
                        except queue.Empty:
                            if time.time() - last > 10:
                                self.wfile.write(b": ping\n\n")
                                self.wfile.flush()
                                last = time.time()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    session.unsubscribe(q)

        return Handler
