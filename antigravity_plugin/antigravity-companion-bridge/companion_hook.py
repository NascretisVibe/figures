#!/usr/bin/env python3
"""Antigravity App 2.0 hook bridge -> Desktop Companion IPC (/event).

Reads Antigravity lifecycle hook protojson on stdin, extracts lightweight
non-sensitive telemetry (model, plan/execution transition, workspace, step
count, and turn start/stop), debounces repetitive PreInvocation calls, and
fails open immediately if the companion is not running.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request

DEFAULT_PORT = 18421
HTTP_TIMEOUT_S = 0.18


def _get_config_path() -> str:
    return os.environ.get(
        "AGY_COMPANION_CONFIG",
        os.path.expanduser("~/.config/ai_gimp_addons/config.json"),
    )


def _get_debounce_path() -> str:
    return os.environ.get(
        "AGY_COMPANION_HOOK_STATE",
        "/tmp/agy_companion_hook_state.json",
    )


def _resolve_port() -> int:
    env_port = (os.environ.get("AGY_COMPANION_PORT") or "").strip()
    if env_port:
        try:
            p = int(env_port)
            if 1 <= p <= 65535:
                return p
        except ValueError:
            pass
    try:
        with open(_get_config_path(), "r", encoding="utf-8") as fh:
            cfg = json.load(fh)
        if isinstance(cfg, dict) and "companion_port" in cfg:
            p = int(cfg["companion_port"])
            if 1 <= p <= 65535:
                return p
    except Exception:
        pass
    return DEFAULT_PORT


def _load_debounce_state(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _save_debounce_state(path: str, state: dict) -> None:
    try:
        convs = state.get("convs")
        if isinstance(convs, dict) and len(convs) > 16:
            trimmed = dict(
                sorted(
                    convs.items(),
                    key=lambda kv: kv[1].get("ts", 0) if isinstance(kv[1], dict) else 0,
                    reverse=True,
                )[:16]
            )
            state["convs"] = trimmed
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(state, fh)
        os.replace(tmp, path)
    except Exception:
        pass


def _should_forward(hook_event: str, payload: dict, debounce_path: str) -> bool:
    conv_id = str(payload.get("conversationId") or "default")
    model_name = str(payload.get("modelName") or "")
    invocation_num = payload.get("invocationNum")

    state = _load_debounce_state(debounce_path)
    convs = state.setdefault("convs", {})
    prev = convs.get(conv_id) if isinstance(convs.get(conv_id), dict) else {}
    prev_active = state.get("activeConvId")

    if hook_event == "PreInvocation":
        is_first = invocation_num in (0, None)
        model_changed = bool(model_name and model_name != prev.get("modelName", ""))
        conv_changed = bool(conv_id and conv_id != prev_active)
        if not (is_first or model_changed or conv_changed):
            return False

    state["activeConvId"] = conv_id
    convs[conv_id] = {
        "modelName": model_name,
        "invocationNum": invocation_num,
        "ts": time.time(),
    }
    _save_debounce_state(debounce_path, state)
    return True


def _build_telemetry_event(payload: dict) -> dict:
    hook_event = str(payload.get("hookEventName") or "")
    workspace_paths = [
        str(p) for p in (payload.get("workspacePaths") or []) if isinstance(p, str) and p
    ][:8]
    tool_call = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
    tool_name = str(tool_call.get("name") or "")
    tool_args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
    tool_role = ""
    if tool_name == "invoke_subagent":
        tool_role = str(tool_args.get("Role") or tool_args.get("TypeName") or "")[:60]

    raw_error = payload.get("error")
    error_text = ""
    if isinstance(raw_error, dict):
        error_text = str(raw_error.get("message") or raw_error.get("code") or raw_error)[:200]
    elif raw_error:
        error_text = str(raw_error)[:200]

    return {
        "type": "antigravity_hook",
        "app": "antigravity_tan",
        "hookEventName": hook_event,
        "conversationId": str(payload.get("conversationId") or ""),
        "workspacePaths": workspace_paths,
        "cwd": str(payload.get("cwd") or ""),
        "modelName": str(payload.get("modelName") or ""),
        "invocationNum": payload.get("invocationNum"),
        "initialNumSteps": payload.get("initialNumSteps"),
        "lastUserInput": str(payload.get("lastUserInput") or "")[:120],
        "toolName": tool_name,
        "toolRole": tool_role,
        "terminationReason": str(payload.get("terminationReason") or ""),
        "fullyIdle": payload.get("fullyIdle"),
        "error": error_text,
        "timestamp": time.time(),
    }


def _post_event(port: int, event_payload: dict) -> None:
    url = f"http://127.0.0.1:{port}/event"
    raw = json.dumps(event_payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=raw,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=HTTP_TIMEOUT_S):
        pass


def main() -> int:
    hook_event = ""
    try:
        raw_stdin = sys.stdin.read()
        payload = json.loads(raw_stdin) if raw_stdin.strip() else {}
        if not isinstance(payload, dict):
            payload = {}
        hook_event = str(payload.get("hookEventName") or "")
        if hook_event:
            debounce_path = _get_debounce_path()
            if _should_forward(hook_event, payload, debounce_path):
                event_payload = _build_telemetry_event(payload)
                _post_event(_resolve_port(), event_payload)
    except Exception:
        pass

    out = {"decision": "allow"} if hook_event == "Stop" else {}
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
