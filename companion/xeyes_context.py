"""Lightweight local xeyes gaze vector & compact pointer/click/window interaction context."""

from __future__ import annotations

from collections import deque
import math
import shutil
import subprocess
import time
from typing import Callable, Deque, Optional, Tuple


def _clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


def probe_global_pointer(
    runner: Optional[Callable[..., object]] = None,
) -> Optional[Tuple[int, int]]:
    """Return global cursor ``(x, y)`` via ``xdotool`` when available; fail open to ``None``."""
    if runner is None:
        if not shutil.which("xdotool"):
            return None
        try:
            proc = subprocess.run(
                ["xdotool", "getmouselocation", "--shell"],
                capture_output=True,
                text=True,
                timeout=0.15,
                check=False,
            )
            if proc.returncode != 0:
                return None
            out = proc.stdout or ""
        except Exception:
            return None
    else:
        try:
            res = runner(["xdotool", "getmouselocation", "--shell"])
            out = res.stdout if hasattr(res, "stdout") else str(res or "")
        except Exception:
            return None

    x_val: Optional[int] = None
    y_val: Optional[int] = None
    for line in str(out).splitlines():
        line = line.strip()
        if line.startswith("X="):
            try:
                x_val = int(line[2:])
            except ValueError:
                return None
        elif line.startswith("Y="):
            try:
                y_val = int(line[2:])
            except ValueError:
                return None
    if x_val is None or y_val is None:
        return None
    return (x_val, y_val)


def compute_gaze_vector(
    px: float,
    py: float,
    win_x: float,
    win_y: float,
    win_w: float,
    win_h: float,
    radius_px: float = 420.0,
) -> Tuple[float, float]:
    """Map global pointer delta from window center into clamped ``(-1..1, -1..1)`` gaze."""
    cx = float(win_x) + float(win_w) * 0.5
    cy = float(win_y) + float(win_h) * 0.5
    denom = max(60.0, float(radius_px))
    nx = _clamp((float(px) - cx) / denom, -1.0, 1.0)
    ny = _clamp((float(py) - cy) / denom, -1.0, 1.0)
    return (nx, ny)


def classify_screen_zone(px: float, py: float, screen_w: int = 1920, screen_h: int = 1080) -> str:
    """Bucket a pointer coordinate into a 3x3 named screen zone."""
    sw = max(1, int(screen_w))
    sh = max(1, int(screen_h))
    rx = _clamp(float(px) / sw, 0.0, 0.9999)
    ry = _clamp(float(py) / sh, 0.0, 0.9999)
    col = int(rx * 3)
    row = int(ry * 3)
    row_name = ("top", "mid", "bottom")[row]
    col_name = ("left", "center", "right")[col]
    if row == 1 and col == 1:
        return "center"
    return f"{row_name}-{col_name}"


class InteractionContextTracker:
    """Maintains a tiny sliding-window digest of cursor zone, motion pace, clicks, and active window."""

    def __init__(self, max_clicks: int = 128, max_moves: int = 64) -> None:
        self._clicks: Deque[float] = deque(maxlen=max_clicks)
        self._moves: Deque[Tuple[float, float, float]] = deque(maxlen=max_moves)
        self.last_zone: str = ""
        self.last_pace: str = "idle"
        self.last_pos: Optional[Tuple[int, int]] = None
        self.active_window_title: str = ""
        self.active_window_class: str = ""
        self._has_sample: bool = False

    def note_active_window(self, title: str, wm_class: str = "") -> None:
        self.active_window_title = str(title or "").strip()[:80]
        self.active_window_class = str(wm_class or "").strip()[:48]
        if self.active_window_title or self.active_window_class:
            self._has_sample = True

    def note_click(
        self,
        button: int = 1,
        x: Optional[float] = None,
        y: Optional[float] = None,
        now: Optional[float] = None,
    ) -> None:
        _ = button
        ts = time.monotonic() if now is None else float(now)
        self._clicks.append(ts)
        if x is not None and y is not None:
            self.last_pos = (int(x), int(y))
        self._has_sample = True

    def update_pointer(
        self,
        px: float,
        py: float,
        screen_w: int = 1920,
        screen_h: int = 1080,
        now: Optional[float] = None,
    ) -> str:
        ts = time.monotonic() if now is None else float(now)
        ix, iy = int(px), int(py)
        if self._moves:
            prev_ts, prev_x, prev_y = self._moves[-1]
            dt = max(0.0, ts - prev_ts)
            if dt > 0.0:
                self._moves.append((ts, float(ix), float(iy)))
            else:
                self._moves[-1] = (ts, float(prev_x), float(prev_y))
        else:
            self._moves.append((ts, float(ix), float(iy)))

        self.last_pos = (ix, iy)
        self.last_zone = classify_screen_zone(ix, iy, screen_w=screen_w, screen_h=screen_h)
        self._has_sample = True

        # Measure cumulative movement over the last 3 seconds.
        cutoff = ts - 3.0
        pts = [(t, x, y) for (t, x, y) in self._moves if t >= cutoff]
        dist = 0.0
        for i in range(1, len(pts)):
            dist += math.hypot(pts[i][1] - pts[i - 1][1], pts[i][2] - pts[i - 1][2])
        if dist < 25.0:
            self.last_pace = "idle"
        elif dist < 220.0:
            self.last_pace = "steady"
        elif dist < 900.0:
            self.last_pace = "active"
        else:
            self.last_pace = "rapid"
        return self.last_zone

    def clicks_last_window(self, window_s: float = 15.0, now: Optional[float] = None) -> int:
        ts = time.monotonic() if now is None else float(now)
        cutoff = ts - max(0.1, float(window_s))
        return sum(1 for c_ts in self._clicks if c_ts >= cutoff)

    def format_context_digest(self, now: Optional[float] = None) -> str:
        """Return a compact 1-line text cue summarizing recent pointer/click/window activity."""
        if not self._has_sample:
            return ""
        parts = []
        if self.last_zone:
            parts.append(f"Pointer: {self.last_zone} ({self.last_pace})")
        clicks = self.clicks_last_window(15.0, now=now)
        if clicks > 0:
            parts.append(f"{clicks} clicks/15s")
        win_label = self.active_window_class or self.active_window_title
        if win_label:
            parts.append(f"Window: {win_label}")
        return ", ".join(parts)
