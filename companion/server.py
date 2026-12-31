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
        self._action_seq = 0
        self._results_cond = threading.Condition()
        self._action_results = {}

    def queue_bridge_action(self, app_id, action, params=None, instance_id="", action_id=""):
        """Queue a generic bidirectional bridge action for ``app_id`` (optionally targeting ``instance_id``)."""
        clean_app = str(app_id or "").strip().lower()
        clean_action = str(action or "").strip()
        if not clean_app or not clean_action:
            return None
        with self._actions_lock:
            self._action_seq += 1
            aid = str(action_id or "").strip() or f"act_{int(time.time() * 1000)}_{self._action_seq}"
            entry = {
                "action_id": aid,
                "target_instance": str(instance_id or "").strip(),
                "app": clean_app,
                "action": clean_action,
                "params": dict(params) if isinstance(params, dict) else {},
                "queued_at": time.time(),
            }
            bucket = self._pending_actions.setdefault(clean_app, [])
            bucket.append(entry)
            if len(bucket) > 40:
                del bucket[:-40]
        return dict(entry)

    def pop_bridge_actions(self, app_id, consume=True, instance_id=""):
        """Return (and optionally clear) queued bridge actions for ``app_id`` matching ``instance_id``."""
        clean_app = str(app_id or "").strip().lower()
        if not clean_app:
            return []
        req_inst = str(instance_id or "").strip()
        with self._actions_lock:
            bucket = self._pending_actions.get(clean_app) or []
            matched = []
            remaining = []
            for item in bucket:
                target = str(item.get("target_instance") or "").strip()
                if (not req_inst) or (not target) or (target == req_inst):
                    matched.append(dict(item))
                else:
                    remaining.append(item)
            if consume:
                if remaining:
                    self._pending_actions[clean_app] = remaining
                else:
                    self._pending_actions.pop(clean_app, None)
        return matched

    def record_action_result(self, action_id, payload):
        """Record the completion payload for a queued bridge action and wake any waiter."""
        aid = str(action_id or "").strip()
        if not aid:
            return None
        entry = dict(payload) if isinstance(payload, dict) else {"result": payload}
        entry["action_id"] = aid
        entry.setdefault("completed_at", time.time())
        with self._results_cond:
            self._action_results[aid] = entry
            if len(self._action_results) > 60:
                oldest = list(self._action_results.keys())[:-60]
                for old_k in oldest:
                    self._action_results.pop(old_k, None)
            self._results_cond.notify_all()
        return dict(entry)

    def wait_for_action_result(self, action_id, timeout_s=8.0):
        """Wait up to ``timeout_s`` seconds for ``action_id`` result and return it (or None)."""
        aid = str(action_id or "").strip()
        if not aid:
            return None
        wait_cap = max(0.0, min(12.0, float(timeout_s or 0.0)))
        deadline = time.monotonic() + wait_cap
        with self._results_cond:
            while aid not in self._action_results:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    return None
                self._results_cond.wait(timeout=rem)
            return dict(self._action_results[aid])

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
                    inst_id = (qs.get("instance_id", [""])[0] or "").strip()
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
                            "instance_id": inst_id,
                            "actions": parent.pop_bridge_actions(
                                clean_app, consume=consume_flag, instance_id=inst_id
                            ),
                        },
                    )
                elif parsed.path == "/action-result":
                    qs = parse_qs(parsed.query)
                    aid = (qs.get("action_id", [""])[0] or "").strip()
                    if not aid:
                        self._send_json(400, {"ok": False, "error": "missing action_id"})
                        return
                    try:
                        wait_s = float(qs.get("wait_s", ["0"])[0] or 0.0)
                    except ValueError:
                        wait_s = 0.0
                    res = parent.wait_for_action_result(aid, timeout_s=wait_s)
                    self._send_json(200, {"ok": True, "found": res is not None, "result": res})
                else:
                    self._send_json(404, {"ok": False, "error": "not found"})

            def do_POST(self):  # noqa: N802
                parsed = urlparse(self.path)
                if parsed.path not in (
                    "/state",
                    "/event",
                    "/queue-demo",
                    "/queue-action",
                    "/action-result",
                    "/override",
                    "/overlay",
                ):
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
                    target_inst = payload.get("instance_id") or payload.get("target_instance") or ""
                    act_id = payload.get("action_id") or ""
                    queued = parent.queue_bridge_action(
                        target_app,
                        action_name,
                        params=params if isinstance(params, dict) else {},
                        instance_id=target_inst,
                        action_id=act_id,
                    )
                    if queued is None:
                        self._send_json(400, {"ok": False, "error": "missing app or action"})
                        return
                    self._send_json(200, {"ok": True, "queued": queued})
                    return

                if parsed.path == "/action-result":
                    aid = payload.get("action_id") or ""
                    recorded = parent.record_action_result(aid, payload)
                    if recorded is None:
                        self._send_json(400, {"ok": False, "error": "missing action_id"})
                        return
                    if payload.get("snapshot_b64") and parent.on_event is not None:
                        ev_payload = dict(payload)
                        ev_payload.setdefault("event", "action_snapshot")
                        parent.on_event(ev_payload)
                    self._send_json(200, {"ok": True, "recorded": recorded})
                    return

                if parsed.path == "/overlay":
                    from .screen_overlay import get_default_overlay_state

                    ov_state = get_default_overlay_state()
                    ov_act = str(payload.get("action") or "").strip().lower()
                    if ov_act == "clear":
                        res = ov_state.clear(payload.get("id"))
                    elif ov_act == "status":
                        res = ov_state.status()
                    else:
                        res = ov_state.add_annotation(
                            kind=str(payload.get("kind") or ov_act or "point"),
                            x=payload.get("x", 0.5),
                            y=payload.get("y", 0.5),
                            x2=payload.get("x2"),
                            y2=payload.get("y2"),
                            radius=payload.get("radius", 0.045),
                            label=str(payload.get("label") or ""),
                            color=str(payload.get("color") or "#4cc9f0"),
                            duration_s=payload.get("duration_s", 8.0),
                            speaker=str(payload.get("speaker") or ""),
                            points=payload.get("points") if isinstance(payload.get("points"), list) else None,
                        )
                    self._send_json(200 if res.get("ok") else 400, res)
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
