#!/usr/bin/env python3
"""Read-only Audacity bridge using mod-script-pipe with .aup3 / window fallback."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from bridges.common import push_state  # noqa: E402


def parse_audacity_tracks_info(raw_json_or_text: str) -> Dict[str, Any]:
    """Parse Audacity mod-script-pipe `GetInfo: Type=Tracks Format=JSON` output safely."""
    raw = str(raw_json_or_text or "").strip()
    if not raw:
        return {"track_count": 0, "tracks": [], "max_duration_s": 0.0, "summary": "Audacity: no track data"}

    # Strip trailing "BatchCommand finished: OK" status lines returned by mod-script-pipe.
    cleaned_lines = [
        line for line in raw.splitlines() if not line.strip().lower().startswith("batchcommand finished")
    ]
    body = "\n".join(cleaned_lines).strip()

    # Locate JSON array/object if prefixed with status chatter.
    json_start = -1
    for ch in ("[", "{"):
        idx = body.find(ch)
        if idx != -1 and (json_start == -1 or idx < json_start):
            json_start = idx
    candidate = body[json_start:] if json_start != -1 else body

    parsed: Any = None
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        parsed = None

    tracks: List[Dict[str, Any]] = []
    max_end = 0.0
    if isinstance(parsed, list):
        items = parsed
    elif isinstance(parsed, dict) and isinstance(parsed.get("tracks"), list):
        items = parsed["tracks"]
    else:
        return {
            "track_count": 0,
            "tracks": [],
            "max_duration_s": 0.0,
            "summary": f"Audacity: {body[:120]}" if body else "Audacity: idle",
        }

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or f"Track {idx + 1}").strip()
        kind = str(item.get("kind") or "wave").strip()
        rate = item.get("rate")
        channels = item.get("channels")
        end_s = 0.0
        for end_key in ("end", "duration"):
            val = item.get(end_key)
            if isinstance(val, (int, float)):
                end_s = max(end_s, float(val))
        max_end = max(max_end, end_s)
        tracks.append(
            {
                "name": name,
                "kind": kind,
                "rate": rate,
                "channels": channels,
                "end": end_s,
            }
        )

    parts = [f"{len(tracks)} track(s)"]
    if max_end > 0:
        parts.append(f"{max_end:.1f}s")
    if tracks:
        names = ", ".join(t["name"] for t in tracks[:5])
        if len(tracks) > 5:
            names += f" (+{len(tracks) - 5})"
        parts.append(f"[{names}]")
    return {
        "track_count": len(tracks),
        "tracks": tracks,
        "max_duration_s": max_end,
        "summary": "Audacity: " + " · ".join(parts),
    }


def query_mod_script_pipe(timeout_s: float = 0.5) -> Optional[Dict[str, Any]]:
    """Query Audacity mod-script-pipe read-only for track metadata if pipes exist."""
    uid = os.getuid() if hasattr(os, "getuid") else 0
    to_pipe = Path(f"/tmp/audacity_script_pipe.to.{uid}")
    from_pipe = Path(f"/tmp/audacity_script_pipe.from.{uid}")
    if not (to_pipe.exists() and from_pipe.exists()):
        return None
    try:
        with to_pipe.open("w", encoding="utf-8") as wfh:
            wfh.write("GetInfo: Type=Tracks Format=JSON\n")
            wfh.flush()
        deadline = time.monotonic() + max(0.1, float(timeout_s))
        chunks: List[str] = []
        with from_pipe.open("r", encoding="utf-8", errors="ignore") as rfh:
            while time.monotonic() < deadline:
                line = rfh.readline()
                if not line:
                    break
                chunks.append(line)
                if "batchcommand finished" in line.lower():
                    break
        if chunks:
            return parse_audacity_tracks_info("".join(chunks))
    except OSError:
        return None
    return None


def inspect_aup3_file(project_path: Path | str) -> Dict[str, Any]:
    """Build lightweight read-only metadata summary for an .aup3 project file."""
    path = Path(project_path).expanduser()
    size_mb = path.stat().st_size / (1024 * 1024) if path.is_file() else 0.0
    summary = f"Audacity project {path.name} ({size_mb:.1f} MB)"
    return {
        "app": "audacity",
        "image_name": path.name,
        "summary": summary,
        "size_mb": round(size_mb, 2),
    }


def _collect_state(project_path: str = "") -> Dict[str, Any]:
    pipe_info = query_mod_script_pipe()
    if pipe_info is not None:
        image_name = Path(project_path).name if project_path else "Audacity"
        return {
            "app": "audacity",
            "image_name": image_name,
            "summary": pipe_info["summary"],
            "track_count": pipe_info["track_count"],
        }
    if project_path and Path(project_path).expanduser().is_file():
        return inspect_aup3_file(project_path)
    return {
        "app": "audacity",
        "image_name": "",
        "summary": "Audacity bridge active (enable mod-script-pipe or pass --project for track details).",
    }


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Audacity bridge for Figures.")
    parser.add_argument("--project", type=str, default="", help="Optional .aup3 file path for fallback metadata.")
    parser.add_argument("--once", action="store_true", help="Send one state update and exit.")
    parser.add_argument("--interval", type=float, default=5.0, help="Polling interval in seconds.")
    parser.add_argument("--port", type=int, default=None, help="Override Figures IPC port.")
    args = parser.parse_args(argv)

    def _tick() -> bool:
        info = _collect_state(args.project)
        return push_state(
            "audacity",
            info["summary"],
            image_name=info.get("image_name", ""),
            extra={k: v for k, v in info.items() if k not in ("app", "summary", "image_name")},
            port=args.port,
        )

    if args.once:
        ok = _tick()
        return 0 if ok else 1

    while True:
        _tick()
        time.sleep(max(1.0, float(args.interval)))


if __name__ == "__main__":
    raise SystemExit(main())
