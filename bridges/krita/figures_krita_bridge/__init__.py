"""Krita 5/6 Python plugin bridge for Figures (Kiki companion).

Pure helper `summarize_krita_document` can be imported and tested outside Krita.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import time
from typing import Any, Dict, Optional
import urllib.request

DEFAULT_PORT = 18421
DEFAULT_CONFIG_PATH = Path.home() / ".config" / "ai_gimp_addons" / "config.json"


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


def _post_ipc(path: str, payload: Dict[str, Any], timeout: float = 0.4) -> bool:
    url = f"http://127.0.0.1:{_resolve_port()}{path}"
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


def summarize_krita_document(
    name: str,
    width: int,
    height: int,
    color_model: str,
    color_depth: str,
    layer_count: int,
    active_layer_name: str = "",
    active_layer_type: str = "",
    active_layer_opacity: Optional[int] = None,
) -> Dict[str, Any]:
    """Build a compact JSON-serializable Figures state payload for a Krita document."""
    clean_name = str(name or "").strip() or "untitled"
    w = max(0, int(width or 0))
    h = max(0, int(height or 0))
    cmodel = str(color_model or "RGBA").strip()
    cdepth = str(color_depth or "U8").strip()
    lcount = max(0, int(layer_count or 0))
    layer_label = str(active_layer_name or "").strip()
    layer_type = str(active_layer_type or "").strip()

    parts = [f"{w}x{h}px", f"{cmodel} {cdepth}".strip(), f"{lcount} layer(s)"]
    if layer_label:
        layer_info = f"active='{layer_label}'"
        details = []
        if layer_type:
            details.append(layer_type)
        if active_layer_opacity is not None:
            pct = int(round(max(0, min(255, int(active_layer_opacity))) / 255.0 * 100))
            details.append(f"{pct}%")
        if details:
            layer_info += f" ({', '.join(details)})"
        parts.append(layer_info)

    summary = ", ".join(parts)
    return {
        "app": "krita",
        "image_name": clean_name,
        "summary": summary,
        "width": w,
        "height": h,
        "color_model": cmodel,
        "color_depth": cdepth,
        "layer_count": lcount,
        "active_layer": {
            "name": layer_label,
            "type": layer_type,
            "opacity": active_layer_opacity,
        },
    }


def _count_nodes(node) -> int:
    if node is None:
        return 0
    total = 0
    try:
        for child in node.childNodes() or ():
            total += 1 + _count_nodes(child)
    except Exception:
        return 0
    return total


def _snapshot_doc(doc) -> Optional[Dict[str, Any]]:
    if doc is None:
        return None
    root = doc.rootNode()
    active = doc.activeNode()
    return summarize_krita_document(
        name=doc.name() or doc.fileName() or "untitled",
        width=doc.width(),
        height=doc.height(),
        color_model=doc.colorModel(),
        color_depth=doc.colorDepth(),
        layer_count=_count_nodes(root),
        active_layer_name=active.name() if active is not None else "",
        active_layer_type=active.type() if active is not None else "",
        active_layer_opacity=active.opacity() if active is not None else None,
    )


try:
    from krita import Extension, Krita  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - outside Krita runtime
    Extension = None
    Krita = None


if Extension is not None and Krita is not None:  # pragma: no cover - Krita runtime only

    class FiguresKritaBridgeExtension(Extension):
        def __init__(self, parent):
            super().__init__(parent)
            self._last_push_ts = 0.0
            self._notifier_connected = False

        def setup(self):
            self._connect_notifier()

        def _connect_notifier(self):
            if self._notifier_connected:
                return
            try:
                notifier = Krita.instance().notifier()
                notifier.setActive(True)
                notifier.imageCreated.connect(self._on_image_created)
                notifier.imageSaved.connect(self._on_image_saved)
                notifier.windowCreated.connect(self._on_window_created)
                self._notifier_connected = True
            except Exception:
                pass

        def _should_send(self, min_interval_s: float = 0.8) -> bool:
            now = time.monotonic()
            if (now - self._last_push_ts) < min_interval_s:
                return False
            self._last_push_ts = now
            return True

        def _on_window_created(self):
            self.sync_now(force=False)

        def _on_image_created(self, _image):
            self.sync_now(force=False)

        def _on_image_saved(self, filename):
            payload = _snapshot_doc(Krita.instance().activeDocument())
            if payload is not None:
                _post_ipc("/state", payload)
            _post_ipc(
                "/event",
                {
                    "app": "krita",
                    "event": "document_saved",
                    "detail": str(filename or ""),
                },
            )

        def createActions(self, window):
            action = window.createAction(
                "figures_krita_sync",
                "Sync State to Kiki (Figures)",
                "tools/scripts",
            )
            action.triggered.connect(lambda: self.sync_now(force=True))

        def sync_now(self, force: bool = True):
            if not force and not self._should_send():
                return
            doc = Krita.instance().activeDocument()
            payload = _snapshot_doc(doc)
            if payload is None:
                _post_ipc(
                    "/state",
                    {
                        "app": "krita",
                        "image_name": "",
                        "summary": "Krita open (no active document).",
                    },
                )
                return
            _post_ipc("/state", payload)

    Krita.instance().addExtension(FiguresKritaBridgeExtension(Krita.instance()))
