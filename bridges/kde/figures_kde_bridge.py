#!/usr/bin/env python3
"""Read-only KDE Plasma / Kameleon bridge pushing theme summaries to Figures."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from bridges.common import push_state  # noqa: E402

DEFAULT_KDEGLOBALS = Path.home() / ".config" / "kdeglobals"


def parse_kdeglobals(text: str) -> Dict[str, Any]:
    """Extract ColorScheme, LookAndFeelPackage, Icons Theme, and Widget Style from kdeglobals."""
    section = ""
    values: Dict[str, str] = {
        "color_scheme": "",
        "look_and_feel": "",
        "icon_theme": "",
        "widget_style": "",
    }
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        k = key.strip()
        v = val.strip()
        if section == "general" and k == "ColorScheme":
            values["color_scheme"] = v
        elif section == "kde" and k == "LookAndFeelPackage":
            values["look_and_feel"] = v
        elif section == "icons" and k == "Theme":
            values["icon_theme"] = v
        elif section == "kde" and k == "widgetStyle":
            values["widget_style"] = v
        elif section in ("general", "kde") and k == "Name" and not values["widget_style"]:
            values["widget_style"] = v

    parts: List[str] = []
    if values["look_and_feel"]:
        parts.append(f"L&F={values['look_and_feel']}")
    if values["color_scheme"]:
        parts.append(f"Colors={values['color_scheme']}")
    if values["icon_theme"]:
        parts.append(f"Icons={values['icon_theme']}")
    if values["widget_style"]:
        parts.append(f"Style={values['widget_style']}")
    summary = "KDE Plasma: " + (" · ".join(parts) if parts else "default theme")
    values["summary"] = summary
    return values


def _query_kameleon_profiles() -> List[str]:
    if not shutil.which("kameleon"):
        return []
    try:
        proc = subprocess.run(["kameleon", "list"], capture_output=True, text=True, timeout=2.5, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()][:12]
    except (OSError, subprocess.SubprocessError):
        pass
    return []


def collect_kde_state(kdeglobals_path: Optional[Path | str] = None) -> Dict[str, Any]:
    path = Path(kdeglobals_path).expanduser() if kdeglobals_path is not None else DEFAULT_KDEGLOBALS
    raw = ""
    if path.is_file():
        try:
            raw = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            raw = ""
    info = parse_kdeglobals(raw)
    profiles = _query_kameleon_profiles()
    if profiles:
        info["kameleon_profiles"] = profiles
        info["summary"] = f"{info['summary']} · {len(profiles)} Kameleon snapshot(s)"
    return info


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only KDE Plasma / Kameleon bridge for Figures.")
    parser.add_argument(
        "--app",
        type=str,
        default="kde_konqi",
        choices=("kde_konqi", "kde_kori", "kde_katie"),
        help="Target KDE companion app_id.",
    )
    parser.add_argument("--once", action="store_true", help="Send one Plasma theme snapshot and exit.")
    parser.add_argument("--interval", type=float, default=10.0, help="Polling interval in seconds.")
    parser.add_argument("--port", type=int, default=None, help="Override Figures IPC port.")
    args = parser.parse_args(argv)

    def _tick() -> bool:
        info = collect_kde_state()
        return push_state(
            args.app,
            info["summary"],
            image_name=info.get("color_scheme") or info.get("look_and_feel") or "plasma",
            extra={k: v for k, v in info.items() if k != "summary"},
            port=args.port,
        )

    if args.once:
        return 0 if _tick() else 1

    last_summary = None
    while True:
        info = collect_kde_state()
        if info["summary"] != last_summary:
            last_summary = info["summary"]
            push_state(
                args.app,
                info["summary"],
                image_name=info.get("color_scheme") or info.get("look_and_feel") or "plasma",
                extra={k: v for k, v in info.items() if k != "summary"},
                port=args.port,
            )
        time.sleep(max(2.0, float(args.interval)))


if __name__ == "__main__":
    raise SystemExit(main())
