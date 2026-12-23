#!/usr/bin/env python3
"""Zero-dependency localhost HTTP IPC client shared by all Figures app bridges."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, Optional
import urllib.error
import urllib.request

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18421
DEFAULT_CONFIG_PATH = Path.home() / ".config" / "ai_gimp_addons" / "config.json"


def resolve_ipc_port(config_path: Optional[Path | str] = None) -> int:
    """Resolve Figures IPC port from env (FIGURES_PORT / AGY_COMPANION_PORT), config.json, or default."""
    for env_key in ("FIGURES_PORT", "AGY_COMPANION_PORT"):
        raw = (os.environ.get(env_key) or "").strip()
        if raw:
            try:
                port = int(raw)
                if 1 <= port <= 65535:
                    return port
            except ValueError:
                pass
    cfg_file = Path(config_path).expanduser() if config_path is not None else DEFAULT_CONFIG_PATH
    try:
        if cfg_file.is_file():
            doc = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(doc, dict) and "companion_port" in doc:
                port = int(doc["companion_port"])
                if 1 <= port <= 65535:
                    return port
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass
    return DEFAULT_PORT


def _base_url(port: Optional[int] = None, host: str = DEFAULT_HOST) -> str:
    resolved = int(port) if port is not None else resolve_ipc_port()
    return f"http://{host}:{resolved}"


def _post_json(path: str, payload: Dict[str, Any], port: Optional[int] = None, timeout: float = 0.5) -> bool:
    url = f"{_base_url(port)}{path}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=float(timeout)) as resp:
            return 200 <= int(getattr(resp, "status", 200)) < 300
    except Exception:
        return False


def check_health(port: Optional[int] = None, timeout: float = 0.5) -> bool:
    """Return True if Figures IPC /health responds OK; always fails open."""
    url = f"{_base_url(port)}/health"
    try:
        with urllib.request.urlopen(url, timeout=float(timeout)) as resp:
            if not (200 <= int(getattr(resp, "status", 200)) < 300):
                return False
            body = json.loads(resp.read().decode("utf-8"))
            return bool(isinstance(body, dict) and body.get("ok"))
    except Exception:
        return False


def push_state(
    app_id: str,
    summary: str,
    image_name: str = "",
    extra: Optional[Dict[str, Any]] = None,
    port: Optional[int] = None,
    timeout: float = 0.5,
) -> bool:
    """POST lightweight app state to Figures /state (fails open returning False)."""
    payload: Dict[str, Any] = {
        "app": str(app_id or "").strip().lower(),
        "image_name": str(image_name or ""),
        "summary": str(summary or ""),
    }
    if isinstance(extra, dict):
        for key, val in extra.items():
            if key not in payload:
                payload[key] = val
    return _post_json("/state", payload, port=port, timeout=timeout)


def push_event(
    app_id: str,
    event: str,
    detail: str = "",
    extra: Optional[Dict[str, Any]] = None,
    port: Optional[int] = None,
    timeout: float = 0.5,
) -> bool:
    """POST discrete event notification to Figures /event (fails open returning False)."""
    payload: Dict[str, Any] = {
        "app": str(app_id or "").strip().lower(),
        "event": str(event or "").strip(),
        "detail": str(detail or ""),
    }
    if isinstance(extra, dict):
        for key, val in extra.items():
            if key not in payload:
                payload[key] = val
    return _post_json("/event", payload, port=port, timeout=timeout)


def push_override(
    app_id: str,
    overrides: Optional[Dict[str, Any]] = None,
    clear: bool = False,
    extra: Optional[Dict[str, Any]] = None,
    port: Optional[int] = None,
    timeout: float = 0.5,
) -> bool:
    """POST temporary non-destructive runtime override to Figures /override."""
    payload: Dict[str, Any] = {
        "app": str(app_id or "").strip().lower(),
        "event": "bridge_override",
    }
    if clear:
        payload["clear_overrides"] = True
    if isinstance(overrides, dict):
        payload["bridge_overrides"] = dict(overrides)
    if isinstance(extra, dict):
        for key, val in extra.items():
            if key not in payload:
                payload[key] = val
    return _post_json("/override", payload, port=port, timeout=timeout)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="CLI helper for Figures localhost IPC bridges.")
    parser.add_argument("--health", action="store_true", help="Check Figures /health endpoint.")
    parser.add_argument("--state", action="store_true", help="POST a /state update.")
    parser.add_argument("--event", type=str, default="", help="POST an /event name.")
    parser.add_argument("--app", type=str, default="pepako_puppet", help="Target companion app_id.")
    parser.add_argument("--summary", type=str, default="", help="State summary or event detail.")
    parser.add_argument("--image-name", type=str, default="", help="Optional active document/file name.")
    parser.add_argument("--port", type=int, default=None, help="Override IPC port (default from config/18421).")
    args = parser.parse_args(argv)

    if args.health:
        ok = check_health(port=args.port)
        print("ok" if ok else "unreachable")
        return 0 if ok else 1

    if args.state:
        ok = push_state(args.app, args.summary, image_name=args.image_name, port=args.port)
        return 0 if ok else 1

    if args.event:
        ok = push_event(args.app, args.event, detail=args.summary, port=args.port)
        return 0 if ok else 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
