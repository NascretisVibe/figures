"""UI-agnostic on-screen pointer and annotation state for Figures (zero GTK imports)."""

from __future__ import annotations

import base64
import io
import math
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

OVERLAY_KINDS: Tuple[str, ...] = ("point", "arrow", "circle", "box", "line", "label")

_KIND_ALIASES: Dict[str, str] = {
    "highlight": "circle",
    "ring": "circle",
    "rect": "box",
    "rectangle": "box",
    "stroke": "line",
    "polyline": "line",
    "pointer": "point",
    "ping": "point",
    "text": "label",
    "note": "label",
}

NAMED_OVERLAY_COLORS: Dict[str, str] = {
    "cyan": "#4cc9f0",
    "amber": "#ffb000",
    "red": "#ef4444",
    "green": "#4ade80",
    "pink": "#f472b6",
    "violet": "#a78bfa",
    "white": "#f8fafc",
}

MAX_OVERLAY_ANNOTATIONS = 12
MIN_OVERLAY_DURATION_S = 1.0
MAX_OVERLAY_DURATION_S = 30.0
DEFAULT_OVERLAY_DURATION_S = 8.0
_MAX_POLYLINE_POINTS = 40
_FADE_IN_S = 0.18
_FADE_OUT_S = 1.2


def clamp_norm(v: Any, default: float = 0.5) -> float:
    """Clamp an arbitrary numeric input into normalized screen coordinates ``[0.0, 1.0]``."""
    try:
        fv = float(v)
    except (TypeError, ValueError):
        return float(default)
    if math.isnan(fv) or math.isinf(fv):
        return float(default)
    return max(0.0, min(1.0, fv))


def resolve_overlay_color(color: str, default: str = "#4cc9f0") -> Tuple[float, float, float]:
    """Resolve a named color or ``#rgb``/``#rrggbb`` hex string to normalized ``(r, g, b)`` floats."""
    raw = str(color or "").strip().lower()
    hex_str = NAMED_OVERLAY_COLORS.get(raw, raw)
    if not re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", hex_str):
        fallback = NAMED_OVERLAY_COLORS.get(default.strip().lower(), default.strip().lower())
        hex_str = fallback if re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", fallback) else "#4cc9f0"
    hx = hex_str[1:]
    if len(hx) == 3:
        hx = "".join(ch * 2 for ch in hx)
    r = int(hx[0:2], 16) / 255.0
    g = int(hx[2:4], 16) / 255.0
    b = int(hx[4:6], 16) / 255.0
    return (r, g, b)


def _normalize_kind(kind: Any) -> str:
    clean = str(kind or "point").strip().lower()
    clean = _KIND_ALIASES.get(clean, clean)
    return clean if clean in OVERLAY_KINDS else "point"


class ScreenOverlayState:
    """Thread-safe store of ephemeral on-screen pointer & draw annotations."""

    def __init__(self, clock: Optional[Callable[[], float]] = None) -> None:
        self._lock = threading.RLock()
        self._clock: Callable[[], float] = clock or time.monotonic
        self._enabled: bool = True
        self._items: List[Dict[str, Any]] = []
        self._seq: int = 0
        self._listeners: List[Callable[[], None]] = []

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    def subscribe(self, cb: Callable[[], None]) -> None:
        if not callable(cb):
            return
        with self._lock:
            if cb not in self._listeners:
                self._listeners.append(cb)

    def unsubscribe(self, cb: Callable[[], None]) -> None:
        with self._lock:
            self._listeners = [x for x in self._listeners if x != cb]

    def _notify(self) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb()
            except Exception:
                pass

    def _prune_locked(self, now_s: float) -> int:
        before = len(self._items)
        self._items = [it for it in self._items if float(it["expires_at"]) > now_s]
        return before - len(self._items)

    def set_enabled(self, flag: bool) -> bool:
        with self._lock:
            self._enabled = bool(flag)
            if not self._enabled:
                self._items.clear()
            cur = self._enabled
        self._notify()
        return cur

    def add_annotation(
        self,
        kind: str,
        x: float,
        y: float,
        x2: Optional[float] = None,
        y2: Optional[float] = None,
        radius: float = 0.045,
        label: str = "",
        color: str = "#4cc9f0",
        duration_s: float = DEFAULT_OVERLAY_DURATION_S,
        speaker: str = "",
        points: Optional[Sequence[Sequence[float]]] = None,
    ) -> Dict[str, Any]:
        """Add an ephemeral normalized annotation; returns ``{ok, annotation, active_count}``."""
        with self._lock:
            if not self._enabled:
                return {
                    "ok": False,
                    "error": "On-screen overlay is currently disabled in Window & Behavior.",
                }
            now_s = float(self._clock())
            self._prune_locked(now_s)
            self._seq += 1
            norm_kind = _normalize_kind(kind)
            nx = clamp_norm(x, 0.5)
            ny = clamp_norm(y, 0.5)
            nx2 = clamp_norm(x2, nx) if x2 is not None else None
            ny2 = clamp_norm(y2, ny) if y2 is not None else None
            try:
                r_raw = float(radius)
            except (TypeError, ValueError):
                r_raw = 0.045
            norm_rad = max(0.015, min(0.35, r_raw if not (math.isnan(r_raw) or math.isinf(r_raw)) else 0.045))
            try:
                d_raw = float(duration_s)
            except (TypeError, ValueError):
                d_raw = DEFAULT_OVERLAY_DURATION_S
            norm_dur = max(
                MIN_OVERLAY_DURATION_S,
                min(MAX_OVERLAY_DURATION_S, d_raw if not (math.isnan(d_raw) or math.isinf(d_raw)) else DEFAULT_OVERLAY_DURATION_S),
            )
            norm_pts: List[List[float]] = []
            if points:
                for pair in points:
                    if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                        norm_pts.append([clamp_norm(pair[0], nx), clamp_norm(pair[1], ny)])
                        if len(norm_pts) >= _MAX_POLYLINE_POINTS:
                            break
            raw_color = str(color or "#4cc9f0").strip().lower()
            resolved_hex = NAMED_OVERLAY_COLORS.get(raw_color, raw_color if re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", raw_color) else "#4cc9f0")
            rgb = resolve_overlay_color(resolved_hex)
            rec: Dict[str, Any] = {
                "id": f"ov_{self._seq}",
                "kind": norm_kind,
                "x": nx,
                "y": ny,
                "x2": nx2,
                "y2": ny2,
                "radius": norm_rad,
                "points": norm_pts,
                "label": str(label or "").strip()[:90],
                "color": resolved_hex,
                "rgb": rgb,
                "speaker": str(speaker or "").strip()[:32],
                "created_at": now_s,
                "expires_at": now_s + norm_dur,
                "duration_s": norm_dur,
            }
            self._items.append(rec)
            if len(self._items) > MAX_OVERLAY_ANNOTATIONS:
                del self._items[:-MAX_OVERLAY_ANNOTATIONS]
            count = len(self._items)
        self._notify()
        return {"ok": True, "annotation": dict(rec), "active_count": count}

    def clear(self, annotation_id: Optional[str] = None) -> Dict[str, Any]:
        """Remove a specific annotation by ID or clear all active annotations."""
        with self._lock:
            before = len(self._items)
            if annotation_id:
                aid = str(annotation_id).strip()
                self._items = [it for it in self._items if it.get("id") != aid]
            else:
                self._items.clear()
            cleared = before - len(self._items)
            count = len(self._items)
        self._notify()
        return {"ok": True, "cleared": cleared, "active_count": count}

    def active_annotations(self, now_s: Optional[float] = None) -> List[Dict[str, Any]]:
        """Prune expired entries and return copies enriched with ``remaining_s``, ``alpha``, and ``pulse``."""
        with self._lock:
            cur_t = float(self._clock() if now_s is None else now_s)
            self._prune_locked(cur_t)
            out: List[Dict[str, Any]] = []
            for it in self._items:
                age = max(0.0, cur_t - float(it["created_at"]))
                rem = max(0.0, float(it["expires_at"]) - cur_t)
                fade_in = min(1.0, age / _FADE_IN_S) if _FADE_IN_S > 0 else 1.0
                fade_out = min(1.0, rem / _FADE_OUT_S) if _FADE_OUT_S > 0 else 1.0
                alpha = max(0.0, min(1.0, min(fade_in, fade_out)))
                pulse = 0.5 + 0.5 * math.sin(age * 5.2)
                enriched = dict(it)
                enriched["remaining_s"] = round(rem, 3)
                enriched["alpha"] = alpha
                enriched["pulse"] = pulse
                out.append(enriched)
            return out

    def has_active(self, now_s: Optional[float] = None) -> bool:
        with self._lock:
            cur_t = float(self._clock() if now_s is None else now_s)
            self._prune_locked(cur_t)
            return bool(self._items)

    def status(self, now_s: Optional[float] = None) -> Dict[str, Any]:
        active = self.active_annotations(now_s=now_s)
        return {
            "ok": True,
            "enabled": self.enabled,
            "active_count": len(active),
            "annotations": [
                {
                    "id": a["id"],
                    "kind": a["kind"],
                    "x": a["x"],
                    "y": a["y"],
                    "label": a["label"],
                    "remaining_s": a["remaining_s"],
                }
                for a in active
            ],
        }


def render_coordinate_grid_jpeg(
    pil_img: Any,
    max_edge: int = 1280,
    draw_grid: bool = True,
) -> Tuple[str, int, int]:
    """Encode ``pil_img`` to JPEG with an optional 10x10 normalized coordinate grid for vision grounding."""
    from PIL import Image, ImageDraw

    rgb = pil_img.convert("RGB")
    orig_w, orig_h = rgb.size
    cap = max(320, min(2048, int(max_edge or 1280)))
    if max(orig_w, orig_h) > cap:
        scale = cap / float(max(orig_w, orig_h))
        nw = max(1, int(round(orig_w * scale)))
        nh = max(1, int(round(orig_h * scale)))
        work = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
    else:
        work = rgb.copy()
        nw, nh = orig_w, orig_h

    if draw_grid:
        overlay = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        for i in range(1, 10):
            frac = i / 10.0
            gx = int(round(nw * frac))
            gy = int(round(nh * frac))
            line_col = (76, 201, 240, 120 if i == 5 else 72)
            odraw.line([(gx, 0), (gx, nh)], fill=line_col, width=2 if i == 5 else 1)
            odraw.line([(0, gy), (nw, gy)], fill=line_col, width=2 if i == 5 else 1)
            lbl = f"{frac:.1f}"
            # Top axis pill
            odraw.rectangle([gx + 2, 2, gx + 28, 17], fill=(10, 14, 22, 185))
            odraw.text((gx + 5, 4), lbl, fill=(230, 248, 255, 240))
            # Left axis pill
            odraw.rectangle([2, gy + 2, 28, gy + 17], fill=(10, 14, 22, 185))
            odraw.text((5, gy + 4), lbl, fill=(230, 248, 255, 240))
        work = Image.alpha_composite(work.convert("RGBA"), overlay).convert("RGB")

    buf = io.BytesIO()
    work.save(buf, format="JPEG", quality=82, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii"), orig_w, orig_h


_DEFAULT_OVERLAY_STATE: Optional[ScreenOverlayState] = None
_SINGLETON_LOCK = threading.Lock()


def get_default_overlay_state() -> ScreenOverlayState:
    """Return the process-wide default ``ScreenOverlayState`` singleton."""
    global _DEFAULT_OVERLAY_STATE
    if _DEFAULT_OVERLAY_STATE is None:
        with _SINGLETON_LOCK:
            if _DEFAULT_OVERLAY_STATE is None:
                _DEFAULT_OVERLAY_STATE = ScreenOverlayState()
    return _DEFAULT_OVERLAY_STATE
