"""Localhost HTTP IPC server receiving app state & snapshot events."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from urllib.parse import parse_qs, urlparse


class CompanionIPCServer:
    """Thread-safe localhost HTTP server for sensor plugins (/health, /state, /event, /pending-demo, /queue-demo)."""

    def __init__(self, host="127.0.0.1", port=18421, on_state=None, on_event=None, get_link_status=None):
        self.host = host
        self.port = int(port)
        self.on_state = on_state
        self.on_event = on_event
        self.get_link_status = get_link_status
        self._httpd = None
        self._thread = None
        self._demo_lock = threading.Lock()
        self._pending_demo = None
        self._actions_lock = threading.Lock()
        self._pending_actions = {}

    def queue_bridge_action(self, app_id, action, params=None):
        """Queue a generic bidirectional bridge action for ``app_id`` to poll."""
        clean_app = str(app_id or "").strip().lower()
        clean_action = str(action or "").strip()
        if not clean_app or not clean_action:
            return None
        entry = {
            "app": clean_app,
            "action": clean_action,
            "params": dict(params) if isinstance(params, dict) else {},
            "queued_at": time.time(),
        }
        with self._actions_lock:
            bucket = self._pending_actions.setdefault(clean_app, [])
            bucket.append(entry)
            if len(bucket) > 25:
                del bucket[:-25]
        return dict(entry)

    def pop_bridge_actions(self, app_id, consume=True):
        """Return (and optionally clear) queued bridge actions for ``app_id``."""
        clean_app = str(app_id or "").strip().lower()
        if not clean_app:
            return []
        with self._actions_lock:
            bucket = self._pending_actions.get(clean_app) or []
            items = [dict(x) for x in bucket]
            if consume:
                self._pending_actions.pop(clean_app, None)
        return items

    def queue_demo(self, demo_id, note=""):
        """Queue a local GIMP Wilber sandbox demo recipe for GIMP to pull."""
        clean_id = str(demo_id or "").strip().lower()
        if not clean_id:
            return None
        entry = {
            "demo_id": clean_id,
            "note": str(note or "").strip(),
            "queued_at": time.time(),
        }
        with self._demo_lock:
            self._pending_demo = entry
        return dict(entry)

    def pop_pending_demo(self, consume=True):
        """Return (and optionally clear) the currently queued GIMP sandbox demo."""
        with self._demo_lock:
            entry = dict(self._pending_demo) if self._pending_demo is not None else None
            if consume:
                self._pending_demo = None
        return entry

    @property
    def bound_port(self):
        if self._httpd is not None:
            return int(self._httpd.server_address[1])
        return self.port

    def start(self):
        """Start listening on 127.0.0.1 in a daemon thread."""
        parent = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                return

            def _send_cors_headers(self):
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")

            def _send_json(self, code, payload):
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self._send_cors_headers()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_OPTIONS(self):  # noqa: N802
                self.send_response(204)
                self._send_cors_headers()
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):  # noqa: N802
                parsed = urlparse(self.path)
                if parsed.path == "/health":
                    self._send_json(200, {"ok": True, "service": "ai-lab-companion"})
                elif parsed.path == "/linked-app":
                    info = parent.get_link_status() if parent.get_link_status is not None else {}
                    payload = {"ok": True}
                    if isinstance(info, dict):
                        payload.update(info)
                    self._send_json(200, payload)
                elif parsed.path == "/pending-demo":
                    qs = parse_qs(parsed.query)
                    consume_flag = (qs.get("consume", ["1"])[0] or "1").strip().lower() not in (
                        "0",
                        "false",
                        "no",
                    )
                    self._send_json(
                        200,
                        {"ok": True, "pending": parent.pop_pending_demo(consume=consume_flag)},
                    )
                elif parsed.path == "/pending-actions":
                    qs = parse_qs(parsed.query)
                    clean_app = (qs.get("app", [""])[0] or "").strip().lower()
                    if not clean_app:
                        self._send_json(400, {"ok": False, "error": "missing app"})
                        return
                    consume_flag = (qs.get("consume", ["1"])[0] or "1").strip().lower() not in (
                        "0",
                        "false",
                        "no",
                    )
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "app": clean_app,
                            "actions": parent.pop_bridge_actions(clean_app, consume=consume_flag),
                        },
                    )
                else:
                    self._send_json(404, {"ok": False, "error": "not found"})

            def do_POST(self):  # noqa: N802
                parsed = urlparse(self.path)
                if parsed.path not in ("/state", "/event", "/queue-demo", "/queue-action", "/override"):
                    self._send_json(404, {"ok": False, "error": "not found"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = 0
                raw = self.rfile.read(max(0, min(length, 20 * 1024 * 1024)))
                try:
                    payload = json.loads(raw.decode("utf-8")) if raw else {}
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    self._send_json(400, {"ok": False, "error": f"invalid json: {exc}"})
                    return

                if parsed.path == "/queue-demo":
                    queued = parent.queue_demo(
                        payload.get("demo_id", ""),
                        note=payload.get("note", ""),
                    )
                    if queued is None:
                        self._send_json(400, {"ok": False, "error": "missing demo_id"})
                        return
                    self._send_json(200, {"ok": True, "pending": queued})
                    return

                if parsed.path == "/queue-action":
                    target_app = payload.get("app") or payload.get("app_id") or ""
                    action_name = payload.get("action") or ""
                    params = payload.get("params")
                    queued = parent.queue_bridge_action(
                        target_app,
                        action_name,
                        params=params if isinstance(params, dict) else {},
                    )
                    if queued is None:
                        self._send_json(400, {"ok": False, "error": "missing app or action"})
                        return
                    self._send_json(200, {"ok": True, "queued": queued})
                    return

                if parsed.path == "/override" and "event" not in payload:
                    payload = dict(payload)
                    payload["event"] = "bridge_override"
                cb = parent.on_state if parsed.path == "/state" else parent.on_event
                if cb is not None:
                    cb(payload)
                self._send_json(200, {"ok": True})

        self._httpd = ThreadingHTTPServer((self.host, self.port), _Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.bound_port

    def stop(self):
        """Shut down the HTTP server cleanly."""
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        self._thread = None
