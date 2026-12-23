#!/usr/bin/env python3
"""Read-only Inkscape extension & standalone SVG watcher bridge for Figures.

When invoked by Inkscape, inspects the SVG, pushes lightweight metadata to
http://127.0.0.1:<port>/state, and echoes the original SVG untouched to stdout.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional
import urllib.request
import xml.etree.ElementTree as ET

DEFAULT_PORT = 18421
DEFAULT_CONFIG_PATH = Path.home() / ".config" / "ai_gimp_addons" / "config.json"
INKSCAPE_NS = "http://www.inkscape.org/namespaces/inkscape"
_SHAPE_TAGS = frozenset({"rect", "circle", "ellipse", "line", "polyline", "polygon"})


def _resolve_port() -> int:
    for env_key in ("FIGURES_PORT", "AGY_COMPANION_PORT"):
        raw = (os.environ.get(env_key) or "").strip()
        if raw:
            try:
                p = int(raw)
                if 1 <= p <= 65535:
                    return p
            except ValueError:
                pass
    try:
        if DEFAULT_CONFIG_PATH.is_file():
            doc = json.loads(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(doc, dict) and "companion_port" in doc:
                p = int(doc["companion_port"])
                if 1 <= p <= 65535:
                    return p
    except Exception:
        pass
    return DEFAULT_PORT


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1].lower()
    return str(tag or "").lower()


def inspect_svg_file(svg_path: Path | str) -> Dict[str, Any]:
    """Parse an SVG file with stdlib ElementTree and return metadata + Figures summary."""
    path = Path(svg_path)
    tree = ET.parse(path)
    root = tree.getroot()

    width = str(root.attrib.get("width") or "").strip()
    height = str(root.attrib.get("height") or "").strip()
    view_box = str(root.attrib.get("viewBox") or root.attrib.get("viewbox") or "").strip()

    layers: List[str] = []
    paths = 0
    shapes = 0
    texts = 0
    groups = 0

    groupmode_attr = f"{{{INKSCAPE_NS}}}groupmode"
    label_attr = f"{{{INKSCAPE_NS}}}label"

    for elem in root.iter():
        tag = _local_tag(elem.tag)
        if tag == "g":
            if elem.attrib.get(groupmode_attr) == "layer":
                layers.append(str(elem.attrib.get(label_attr) or elem.attrib.get("id") or "Layer"))
            else:
                groups += 1
        elif tag == "path":
            paths += 1
        elif tag in _SHAPE_TAGS:
            shapes += 1
        elif tag == "text":
            texts += 1

    dims = f"{width}x{height}" if (width and height) else (view_box or "unknown size")
    parts = [f"{path.name}: {dims}"]
    if view_box:
        parts.append(f"viewBox=({view_box})")
    parts.append(f"{len(layers)} layer(s)")
    parts.append(f"{paths} path(s)")
    parts.append(f"{shapes} shape(s)")
    if texts:
        parts.append(f"{texts} text")
    if layers:
        preview = ", ".join(layers[:6])
        if len(layers) > 6:
            preview += f" (+{len(layers) - 6})"
        parts.append(f"layers=[{preview}]")

    return {
        "app": "inkscape",
        "image_name": path.name,
        "width": width,
        "height": height,
        "viewBox": view_box,
        "layers": layers,
        "layer_count": len(layers),
        "paths": paths,
        "shapes": shapes,
        "texts": texts,
        "groups": groups,
        "summary": " · ".join(parts),
    }


def _push_state(payload: Dict[str, Any], port: Optional[int] = None, timeout: float = 0.5) -> bool:
    resolved_port = int(port) if port is not None else _resolve_port()
    url = f"http://127.0.0.1:{resolved_port}/state"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= int(getattr(resp, "status", 200)) < 300
    except Exception:
        return False


def _pick_latest_svg(target: Path) -> Optional[Path]:
    if target.is_file() and target.suffix.lower() == ".svg":
        return target
    if target.is_dir():
        svgs = sorted(target.glob("*.svg"), key=lambda p: p.stat().st_mtime, reverse=True)
        return svgs[0] if svgs else None
    return None


def main(argv: Optional[list[str]] = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)

    # Standalone CLI mode (--once / --watch)
    if "--once" in raw_args or "--watch" in raw_args:
        parser = argparse.ArgumentParser(description="Standalone SVG bridge watcher for Figures (Inkscape).")
        parser.add_argument("--once", type=str, default="", help="Inspect and push one SVG file or folder once.")
        parser.add_argument("--watch", type=str, default="", help="Watch an SVG file or folder for mtime changes.")
        parser.add_argument("--interval", type=float, default=3.0, help="Polling interval in seconds for --watch.")
        parser.add_argument("--port", type=int, default=None, help="Override Figures IPC port.")
        args = parser.parse_args(raw_args)

        if args.once:
            svg_path = _pick_latest_svg(Path(args.once).expanduser())
            if svg_path is None:
                return 1
            info = inspect_svg_file(svg_path)
            _push_state(info, port=args.port)
            print(info["summary"])
            return 0

        target = Path(args.watch).expanduser()
        last_seen: Dict[Path, float] = {}
        while True:
            svg_path = _pick_latest_svg(target)
            if svg_path is not None:
                try:
                    mtime = svg_path.stat().st_mtime
                except OSError:
                    mtime = 0.0
                if last_seen.get(svg_path) != mtime:
                    last_seen[svg_path] = mtime
                    try:
                        info = inspect_svg_file(svg_path)
                        _push_state(info, port=args.port)
                    except ET.ParseError:
                        pass
            time.sleep(max(0.5, float(args.interval)))

    # Inkscape Extension mode: last non-flag argument is the input SVG path.
    # Echo the original SVG untouched to stdout so this bridge is strictly non-destructive.
    svg_arg = ""
    for arg in reversed(raw_args):
        if not arg.startswith("-") and Path(arg).is_file():
            svg_arg = arg
            break
    if not svg_arg:
        return 0
    svg_path = Path(svg_arg)
    raw_bytes = svg_path.read_bytes()
    try:
        info = inspect_svg_file(svg_path)
        _push_state(info)
    except Exception:
        pass
    sys.stdout.buffer.write(raw_bytes)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
