#!/usr/bin/env python3
"""Read-only Firefox bridge pushing active title state and Kit incognito overrides."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Sequence

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from bridges.common import push_override, push_state  # noqa: E402

_PRIVATE_MARKERS = ("private browsing", "inprivate", "incognito")


def build_firefox_payload(window_titles: Sequence[str], is_private: bool = False) -> Dict[str, Any]:
    """Build Figures /state and /override payloads from Firefox window titles + privacy flag."""
    titles = [str(t).strip() for t in (window_titles or ()) if str(t).strip()]
    ff_titles = [t for t in titles if "firefox" in t.lower() or "private browsing" in t.lower()]
    detected_private = bool(is_private) or any(
        any(marker in t.lower() for marker in _PRIVATE_MARKERS) for t in ff_titles
    )
    active_title = ff_titles[0] if ff_titles else ""
    if detected_private:
        summary = "Firefox (Private Browsing active)"
    elif active_title:
        summary = f"Firefox: {active_title[:120]}"
    else:
        summary = "Firefox idle"

    return {
        "app": "firefox",
        "image_name": "private" if detected_private else (active_title[:80] if active_title else ""),
        "summary": summary,
        "incognito": detected_private,
        "state_payload": {
            "app": "firefox",
            "image_name": "private" if detected_private else (active_title[:80] if active_title else ""),
            "summary": summary,
            "incognito": detected_private,
        },
        "override_payload": {
            "app": "firefox",
            "incognito": detected_private,
            "clear_overrides": not detected_private,
        },
    }


def _standalone_probe_titles() -> List[str]:
    for cmd in (
        ["kdotool", "getactivewindow", "getwindowname"],
        ["xdotool", "getactivewindow", "getwindowname"],
    ):
        if shutil.which(cmd[0]):
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1.2, check=False)
                if proc.returncode == 0 and proc.stdout.strip():
                    return [proc.stdout.strip()]
            except (OSError, subprocess.SubprocessError):
                pass
    if shutil.which("wmctrl"):
        try:
            proc = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True, timeout=1.5, check=False)
            if proc.returncode == 0:
                return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        except (OSError, subprocess.SubprocessError):
            pass
    return []


def _probe_firefox() -> Dict[str, Any]:
    titles: List[str] = []
    is_private = False
    try:
        from companion.watcher import _probe_window_titles, detect_firefox_private_window

        titles = list(_probe_window_titles() or [])
        is_private = bool(detect_firefox_private_window(window_titles=titles))
    except Exception:
        titles = _standalone_probe_titles()
        is_private = any(any(m in t.lower() for m in _PRIVATE_MARKERS) for t in titles)
    return build_firefox_payload(titles, is_private=is_private)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Firefox bridge for Figures (Kit).")
    parser.add_argument("--once", action="store_true", help="Probe and send state/override once.")
    parser.add_argument("--interval", type=float, default=3.0, help="Polling interval in seconds.")
    parser.add_argument("--port", type=int, default=None, help="Override Figures IPC port.")
    args = parser.parse_args(argv)

    def _tick() -> bool:
        data = _probe_firefox()
        s_ok = push_state(
            "firefox",
            data["summary"],
            image_name=data["image_name"],
            extra={"incognito": data["incognito"]},
            port=args.port,
        )
        o_ok = push_override(
            "firefox",
            clear=not data["incognito"],
            extra={"incognito": data["incognito"]},
            port=args.port,
        )
        return s_ok and o_ok

    if args.once:
        return 0 if _tick() else 1

    last_sig = None
    while True:
        data = _probe_firefox()
        sig = (data["summary"], data["incognito"])
        if sig != last_sig:
            last_sig = sig
            push_state(
                "firefox",
                data["summary"],
                image_name=data["image_name"],
                extra={"incognito": data["incognito"]},
                port=args.port,
            )
            push_override(
                "firefox",
                clear=not data["incognito"],
                extra={"incognito": data["incognito"]},
                port=args.port,
            )
        time.sleep(max(1.0, float(args.interval)))


if __name__ == "__main__":
    raise SystemExit(main())
