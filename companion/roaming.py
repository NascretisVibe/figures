"""Idle desktop roaming controller for the floating Companion mascot."""

from __future__ import annotations

import math
import random
from typing import Optional, Tuple


class MascotRoamer:
    """Smooth, workarea-clamped idle roaming state machine (GTK-free)."""

    def __init__(
        self,
        enabled: bool = False,
        fairy_mode: bool = False,
        margin: int = 24,
        rng: Optional[random.Random] = None,
    ) -> None:
        self.enabled = bool(enabled)
        self.fairy_mode = bool(fairy_mode)
        self.margin = max(0, int(margin))
        self.rng = rng if rng is not None else random.Random()
        self.x: Optional[float] = None
        self.y: Optional[float] = None
        self.target: Optional[Tuple[float, float]] = None
        self.wait_timer: float = 2.0
        self.hover_phase: float = 0.0
        self.last_dx: float = 0.0
        self.is_moving: bool = False
        self._last_emitted: Optional[Tuple[int, int]] = None

    def set_enabled(self, enabled: bool) -> None:
        """Enable or disable idle roaming."""
        self.enabled = bool(enabled)
        if not self.enabled:
            self.target = None
        else:
            self.wait_timer = 1.5

    def set_fairy_mode(self, fairy_mode: bool) -> None:
        """Toggle vertical hover/free-flight motion vs grounded horizontal strolling."""
        self.fairy_mode = bool(fairy_mode)

    def sync_position(self, x: float, y: float, pause_s: float = 0.0) -> None:
        """Synchronize roamer position to the window coordinates (e.g. after drag)."""
        self.x = float(x)
        self.y = float(y)
        self._last_emitted = (int(round(self.x)), int(round(self.y)))
        if pause_s > 0:
            self.target = None
            self.wait_timer = max(self.wait_timer, float(pause_s))

    def _safe_box(
        self, bounds: Tuple[int, int, int, int], win_size: Tuple[int, int]
    ) -> Tuple[float, float, float, float]:
        bx, by, bw, bh = bounds
        ww, wh = win_size
        min_x = float(bx + self.margin)
        max_x = float(max(min_x, bx + bw - ww - self.margin))
        min_y = float(by + self.margin)
        max_y = float(max(min_y, by + bh - wh - self.margin))
        return min_x, max_x, min_y, max_y

    def _pick_target(
        self, min_x: float, max_x: float, min_y: float, max_y: float
    ) -> Tuple[float, float]:
        assert self.x is not None and self.y is not None
        span_x = max_x - min_x
        if span_x <= 20.0:
            tx = self.rng.uniform(min_x, max_x)
        else:
            direction = self.rng.choice((-1.0, 1.0))
            step = self.rng.uniform(110.0, 360.0)
            cand_x = self.x + direction * step
            if cand_x < min_x or cand_x > max_x:
                alt_x = self.x - direction * step
                if min_x <= alt_x <= max_x:
                    cand_x = alt_x
                else:
                    cand_x = self.rng.uniform(min_x, max_x)
            tx = max(min_x, min(max_x, cand_x))

        if self.fairy_mode:
            dy = self.rng.uniform(-200.0, 200.0)
        else:
            dy = self.rng.uniform(-35.0, 35.0)
        ty = max(min_y, min(max_y, self.y + dy))
        return (tx, ty)

    def tick(
        self,
        dt: float,
        bounds: Tuple[int, int, int, int],
        win_size: Tuple[int, int],
        paused: bool = False,
    ) -> Optional[Tuple[int, int]]:
        """Advance roaming one step and return integer `(x, y)` if position changed."""
        if not self.enabled or paused or dt <= 0:
            return None

        dt = min(float(dt), 0.25)
        min_x, max_x, min_y, max_y = self._safe_box(bounds, win_size)

        if self.x is None or self.y is None:
            self.x = max(min_x, min(max_x, min_x))
            self.y = max(min_y, min(max_y, max_y))

        if self.wait_timer > 0:
            self.wait_timer = max(0.0, self.wait_timer - dt)
            self.is_moving = False
            self.last_dx = 0.0
            return None

        if self.target is None:
            self.target = self._pick_target(min_x, max_x, min_y, max_y)

        tx, ty = self.target
        dx = tx - self.x
        dy = ty - self.y
        dist = math.hypot(dx, dy)

        if dist <= 3.0:
            self.x, self.y = tx, ty
            self.target = None
            self.is_moving = False
            self.last_dx = 0.0
            self.wait_timer = (
                self.rng.uniform(5.5, 13.0)
                if self.fairy_mode
                else self.rng.uniform(8.5, 18.0)
            )
            ox, oy = self.x, self.y
        else:
            speed = 48.0 if self.fairy_mode else 38.0
            factor = max(0.35, dist / 45.0) if dist < 45.0 else 1.0
            step = min(dist, speed * factor * dt)
            move_x = (dx / dist) * step
            self.x += move_x
            self.y += (dy / dist) * step
            self.last_dx = move_x
            self.is_moving = True
            ox, oy = self.x, self.y
            if self.fairy_mode:
                self.hover_phase += dt * 3.2
                oy += math.sin(self.hover_phase) * 3.5

        ox = max(min_x, min(max_x, ox))
        oy = max(min_y, min(max_y, oy))
        pos = (int(round(ox)), int(round(oy)))
        if pos == self._last_emitted:
            return None
        self._last_emitted = pos
        return pos
