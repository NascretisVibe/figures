"""Modular pluggable sprite & puppet animation engines (Paper-Doll, Mechanical, Wasu Linkage, Souptoys Physics)."""

from __future__ import annotations

import importlib.util
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Type


def _clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


def _fit_scale(rig: Dict[str, Any], target_w: Optional[float], target_h: Optional[float]) -> float:
    cw, ch = rig.get("canvas_size") or (256.0, 256.0)
    if target_w and target_h and cw > 1.0 and ch > 1.0:
        return min(float(target_w) / float(cw), float(target_h) / float(ch))
    return 1.0


def _resolve_active_file(part: Dict[str, Any], state_key: str, mood: str) -> str:
    sf = part.get("state_files") or {}
    return sf.get(state_key) or sf.get(mood) or sf.get("idle") or part.get("file", "")


class SpriteEngineBase:
    """Base interface for pluggable companion sprite / puppet engines."""

    engine_id: str = "base"
    label: str = "Base Engine"
    uses_rig: bool = False
    paper_shadow: bool = False

    def reset(self) -> None:
        return None

    def step(self, dt: float, state_machine: Any, rig: Optional[Dict[str, Any]] = None) -> None:
        return None

    def inject_motion(self, dx: float, dy: float, dt: float = 0.033) -> None:
        return None

    def poke(self, fx: float = 0.0, fy: float = -120.0) -> None:
        return None

    def set_look_target(self, nx: float, ny: float) -> None:
        return None

    def configure(self, params: Optional[Dict[str, Any]] = None) -> None:
        return None

    def trigger_spin(self, turns: float = 1.0) -> None:
        return None

    def solve_rig(
        self,
        rig: Dict[str, Any],
        state_machine: Any,
        target_w: Optional[float] = None,
        target_h: Optional[float] = None,
        anchor_x: float = 0.0,
        anchor_y: float = 0.0,
    ) -> List[Dict[str, Any]]:
        return []


class SmoothSpringEngine(SpriteEngineBase):
    """Single-sprite classic PNGTuber bounce/squash-stretch spring motion."""

    engine_id = "smooth"
    label = "Smooth Spring"
    uses_rig = False
    paper_shadow = False


class PaperDollCutoutEngine(SpriteEngineBase):
    """Stepped 8 Hz cutout paper-doll rig with brass brad joint pins."""

    engine_id = "paper_doll"
    label = "Paper-Doll Cutout (Brass Brads)"
    uses_rig = True
    paper_shadow = False

    def solve_rig(
        self,
        rig: Dict[str, Any],
        state_machine: Any,
        target_w: Optional[float] = None,
        target_h: Optional[float] = None,
        anchor_x: float = 0.0,
        anchor_y: float = 0.0,
    ) -> List[Dict[str, Any]]:
        from .pngtuber import compute_rig_transforms

        return compute_rig_transforms(
            rig,
            state_machine,
            mechanical=False,
            target_w=target_w,
            target_h=target_h,
            anchor_x=anchor_x,
            anchor_y=anchor_y,
        )


class ClockworkMechanicalEngine(SpriteEngineBase):
    """Stepped 5 Hz escapement cutout rig with ticking clockwork gear pins."""

    engine_id = "mechanical"
    label = "Mechanical Cutout (Clockwork Gears)"
    uses_rig = True
    paper_shadow = False

    def solve_rig(
        self,
        rig: Dict[str, Any],
        state_machine: Any,
        target_w: Optional[float] = None,
        target_h: Optional[float] = None,
        anchor_x: float = 0.0,
        anchor_y: float = 0.0,
    ) -> List[Dict[str, Any]]:
        from .pngtuber import compute_rig_transforms

        return compute_rig_transforms(
            rig,
            state_machine,
            mechanical=True,
            target_w=target_w,
            target_h=target_h,
            anchor_x=anchor_x,
            anchor_y=anchor_y,
        )


class WasuLinkagePuppetEngine(SpriteEngineBase):
    """Coupled cardstock pull-tab / four-bar linkage puppet inspired by Wasu Art (@Cermrnl)."""

    engine_id = "wasu_puppet"
    label = "Wasu-Art Paper Puppet (Linkage)"
    uses_rig = True
    paper_shadow = True

    def __init__(self) -> None:
        self.pull_pos: float = 0.0
        self.pull_vel: float = 0.0
        self._last_mood: str = "idle"
        self._poke_kick: float = 0.0

    def reset(self) -> None:
        self.pull_pos = 0.0
        self.pull_vel = 0.0
        self._last_mood = "idle"
        self._poke_kick = 0.0

    def poke(self, fx: float = 0.0, fy: float = -120.0) -> None:
        impulse = _clamp(abs(fy) / 140.0 + abs(fx) / 280.0, 0.35, 1.4)
        self.pull_vel += 4.2 * impulse
        self._poke_kick = _clamp(impulse, 0.0, 1.2)

    def inject_motion(self, dx: float, dy: float, dt: float = 0.033) -> None:
        speed = math.hypot(dx, dy) / max(0.008, float(dt))
        if speed > 40.0:
            self.pull_vel += _clamp(speed * 0.004, 0.0, 3.5)

    def step(self, dt: float, state_machine: Any, rig: Optional[Dict[str, Any]] = None) -> None:
        dt = _clamp(float(dt or 0.0), 0.0, 0.1)
        if dt <= 0.0:
            return
        mood = str(getattr(state_machine, "mood", "idle") or "idle")
        speaking = bool(getattr(state_machine, "speaking", False))
        mouth_open = bool(getattr(state_machine, "talk_mouth_open", False))
        elapsed = float(getattr(state_machine, "elapsed_s", 0.0))

        if mood != self._last_mood:
            if mood in ("happy", "alert"):
                self.pull_vel += 4.8
            elif mood == "thinking":
                self.pull_vel += 2.0
            self._last_mood = mood

        # Target pull-tab displacement [0..1]
        idle_tab = 0.12 + 0.08 * math.sin(elapsed * 1.9)
        if speaking:
            target = 0.88 if mouth_open else 0.30
        elif mood == "happy":
            target = 0.62 + 0.20 * math.sin(elapsed * 5.2)
        elif mood == "alert":
            target = 0.92
        elif mood == "thinking":
            target = 0.48
        elif mood == "sleepy":
            target = 0.05
        else:
            target = idle_tab

        # Crisp cardstock damped linkage response
        acc = 68.0 * (target - self.pull_pos) - 12.5 * self.pull_vel
        self.pull_vel += acc * dt
        self.pull_pos = _clamp(self.pull_pos + self.pull_vel * dt, -0.15, 1.25)
        self._poke_kick = max(0.0, self._poke_kick - dt * 2.5)

    def solve_rig(
        self,
        rig: Dict[str, Any],
        state_machine: Any,
        target_w: Optional[float] = None,
        target_h: Optional[float] = None,
        anchor_x: float = 0.0,
        anchor_y: float = 0.0,
    ) -> List[Dict[str, Any]]:
        if not isinstance(rig, dict) or not rig.get("parts"):
            return []
        fit_scale = _fit_scale(rig, target_w, target_h)
        mood = str(getattr(state_machine, "mood", "idle") or "idle")
        state_key = (
            state_machine.current_frame_key()
            if hasattr(state_machine, "current_frame_key")
            else mood
        )
        tab = _clamp(self.pull_pos, -0.15, 1.25)
        # Subtle discrete stepping gives handcrafted cardstock linkage charm
        tab_step = round(tab / 0.04) * 0.04

        parts_by_id = {p["id"]: p for p in rig["parts"]}
        solved: Dict[str, Dict[str, Any]] = {}
        visiting = set()

        def _solve(pid: str) -> Optional[Dict[str, Any]]:
            if pid in solved:
                return solved[pid]
            if pid in visiting or pid not in parts_by_id:
                return None
            visiting.add(pid)
            part = parts_by_id[pid]
            w_px = float(part["base_w"]) * fit_scale * float(part.get("scale", 1.0) or 1.0)
            h_px = float(part["base_h"]) * fit_scale * float(part.get("scale", 1.0) or 1.0)
            piv_x = float(part["pivot"][0]) * w_px
            piv_y = float(part["pivot"][1]) * h_px

            mot = str(part.get("motion", "breathe"))
            amp = float(part.get("amp", 0.08))
            phase = float(part.get("phase", 0.0))
            sign = -1.0 if phase < 0.0 else 1.0

            dy = 0.0
            l_ang = 0.0
            if mot == "stand":
                # Stationary boots/stand base planted solidly like a real PEPAKO puppet
                dy = 0.0
                l_ang = 0.0
            elif mot == "torso_slide":
                # Vertical cardstock slide along legs guide slot driving arms/tail/head
                dy = -tab_step * 10.0 * fit_scale
                l_ang = (tab_step - 0.25) * 0.03 * sign
            elif mot == "breathe":
                # Slight vertical lift along slotted guide channel
                dy = -tab_step * 5.0 * fit_scale
                l_ang = (tab_step - 0.25) * 0.035 * sign
            elif mot == "head_bob":
                # Rigid cardstock tilt coupled straight to pull-tab + vertical slot travel
                l_ang = (tab_step - 0.28) * max(0.18, amp * 2.2) * sign
                if mood == "thinking":
                    l_ang += 0.10
                elif mood == "sleepy":
                    l_ang -= 0.13
                dy = -tab_step * 6.0 * fit_scale
            elif mot == "jaw_flap":
                dy = tab_step * 9.0 * fit_scale
                l_ang = tab_step * amp * 1.4 * sign
            elif mot in ("arm_wave", "pendulum"):
                # Counter-pivot lever arm ratio
                l_ang = -tab_step * max(0.24, amp * 2.6) * sign
            elif mot == "tail_wag":
                l_ang = (tab_step - 0.2) * max(0.26, amp * 2.8) * sign
            elif mot == "gear_spin":
                l_ang = tab_step * math.pi * 0.75 * sign

            parent_id = part.get("parent")
            parent_tr = _solve(parent_id) if parent_id else None
            if parent_tr is None:
                wx = float(anchor_x) + float(getattr(state_machine, "shake_x", 0.0))
                wy = float(anchor_y) + (0.0 if mot == "stand" else float(getattr(state_machine, "bounce_y", 0.0)) * 0.45) + dy
                w_ang = l_ang
                linkage_bar = None
            else:
                ax_local = float(part["attach"][0]) * parent_tr["w"] - parent_tr["pivot_x"]
                ay_local = float(part["attach"][1]) * parent_tr["h"] - parent_tr["pivot_y"]
                ca = math.cos(parent_tr["angle_rad"])
                sa = math.sin(parent_tr["angle_rad"])
                wx = parent_tr["x"] + ax_local * ca - ay_local * sa
                wy = parent_tr["y"] + ax_local * sa + ay_local * ca + dy
                w_ang = parent_tr["angle_rad"] + l_ang
                linkage_bar = None

            # Seamless front joints like authentic PEPAKO puppets (show paper_tab only when explicitly requested)
            raw_pin = str(part.get("joint_pin", "none"))
            eff_pin = "paper_tab" if (raw_pin == "paper_tab" and parent_id is not None) else "none"
            res = {
                "id": pid,
                "x": wx,
                "y": wy,
                "angle_rad": w_ang,
                # Strict rigid cardstock — zero rubbery squash/stretch!
                "scale_x": 1.0,
                "scale_y": 1.0,
                "w": w_px,
                "h": h_px,
                "pivot_x": piv_x,
                "pivot_y": piv_y,
                "pin_x": wx,
                "pin_y": wy,
                "joint_pin": eff_pin,
                "z": int(part.get("z", 0)),
                "active_file": _resolve_active_file(part, state_key, mood),
                "state_key": state_key,
                "paper_shadow": True,
                "linkage_bar": linkage_bar,
            }
            visiting.discard(pid)
            solved[pid] = res
            return res

        for p in rig["parts"]:
            _solve(p["id"])
        return sorted(solved.values(), key=lambda d: (d["z"], d["id"]))


def _hand_noise(t: float, salt: float = 0.0) -> float:
    """Smooth deterministic pseudo-random drift mimicking a human hand operating a paper puppet."""
    scaled = float(t) / 0.35 + float(salt)
    i0 = math.floor(scaled)
    frac = scaled - i0
    u = frac * frac * (3.0 - 2.0 * frac)
    v0 = math.sin(i0 * 127.1 + salt * 311.7) * 43758.5453
    v1 = math.sin((i0 + 1) * 127.1 + salt * 311.7) * 43758.5453
    r0 = (v0 - math.floor(v0)) * 2.0 - 1.0
    r1 = (v1 - math.floor(v1)) * 2.0 - 1.0
    return r0 + (r1 - r0) * u


class WasuPhysicsPaperDollEngine(SpriteEngineBase):
    """Hand-operated physics paper doll with pull-tab slider, crank-rocker linkage, stop-pins, sliding eyes/mouth, wire rods, instant snap hands, and Paper Mario 3D flip."""

    engine_id = "wasu_physics"
    label = "Wasu-Art Physics Paper Doll (Pull-Tab, Wires & 3D Flip)"
    uses_rig = True
    paper_shadow = True
    stop_min = -0.18
    stop_max = 1.08

    def __init__(self) -> None:
        self.pull_y: float = 0.0
        self.pull_vel: float = 0.0
        self.stop_hits: int = 0
        self._dangles: Dict[str, Dict[str, float]] = {}
        self._look_x: float = 0.0
        self._look_y: float = 0.0
        self._smooth_look_x: float = 0.0
        self._smooth_look_y: float = 0.0
        self._last_mood: str = "idle"
        self._prev_pull_vel: float = 0.0
        self.spin_rad: float = 0.0
        self.spin_vel: float = 0.0
        self.spin_target: float = 0.0
        self.stiffness_cfg: float = 78.0
        self.stop_bounce_cfg: float = 0.32
        self.hand_drift_cfg: float = 0.65
        self.wire_rods_cfg: bool = True
        self.paper_mario_flip_cfg: bool = True
        self.snap_hands_cfg: bool = True
        self._elapsed_s: float = 0.0

    def reset(self) -> None:
        self.pull_y = 0.0
        self.pull_vel = 0.0
        self.stop_hits = 0
        self._dangles.clear()
        self._look_x = 0.0
        self._look_y = 0.0
        self._smooth_look_x = 0.0
        self._smooth_look_y = 0.0
        self._last_mood = "idle"
        self._prev_pull_vel = 0.0
        self.spin_rad = 0.0
        self.spin_vel = 0.0
        self.spin_target = 0.0
        self._elapsed_s = 0.0

    def configure(self, params: Optional[Dict[str, Any]] = None) -> None:
        if not isinstance(params, dict):
            return
        if "stiffness" in params:
            self.stiffness_cfg = _clamp(float(params["stiffness"] or 78.0), 30.0, 160.0)
        if "stop_bounce" in params:
            self.stop_bounce_cfg = _clamp(float(params["stop_bounce"]), 0.0, 0.65)
        if "hand_drift" in params:
            self.hand_drift_cfg = _clamp(float(params["hand_drift"]), 0.0, 1.5)
        if "wire_rods" in params:
            self.wire_rods_cfg = bool(params["wire_rods"])
        if "paper_mario_flip" in params:
            self.paper_mario_flip_cfg = bool(params["paper_mario_flip"])
        if "snap_hands" in params:
            self.snap_hands_cfg = bool(params["snap_hands"])

    def trigger_spin(self, turns: float = 1.0) -> None:
        self.spin_target += float(turns or 1.0) * math.tau
        self.spin_vel += (1.0 if turns >= 0.0 else -1.0) * 6.5

    def set_look_target(self, nx: float, ny: float) -> None:
        self._look_x = _clamp(float(nx or 0.0), -1.0, 1.0)
        self._look_y = _clamp(float(ny or 0.0), -1.0, 1.0)

    def _dangle_for(self, pid: str) -> Dict[str, float]:
        st = self._dangles.get(pid)
        if st is None:
            st = {"theta": 0.0, "omega": 0.0}
            self._dangles[pid] = st
        return st

    def poke(self, fx: float = 0.0, fy: float = -120.0) -> None:
        impulse = _clamp(abs(fy) / 110.0 + abs(fx) / 220.0, 0.45, 2.2)
        direction = 1.0 if fy <= 0.0 else -1.0
        self.pull_vel += direction * 7.8 * impulse
        spin = 1.0 if fx >= 0.0 else -1.0
        if self.paper_mario_flip_cfg and abs(fx) >= 120.0:
            self.trigger_spin(1.0 if fx >= 0.0 else -1.0)
        for pid in ("__default__", *list(self._dangles.keys())):
            st = self._dangle_for(pid)
            st["omega"] += spin * 4.5 * impulse

    def inject_motion(self, dx: float, dy: float, dt: float = 0.033) -> None:
        eff_dt = max(0.008, float(dt))
        vx = float(dx) / eff_dt
        vy = float(dy) / eff_dt
        speed = math.hypot(vx, vy)
        if speed > 30.0:
            self.pull_vel += _clamp(-vy * 0.006, -4.5, 4.5)
            kick = _clamp(-vx * 0.008, -5.5, 5.5)
            for pid in ("__default__", *list(self._dangles.keys())):
                st = self._dangle_for(pid)
                st["omega"] += kick

    def step(self, dt: float, state_machine: Any, rig: Optional[Dict[str, Any]] = None) -> None:
        total_dt = _clamp(float(dt or 0.0), 0.0, 0.1)
        if total_dt <= 0.0:
            return
        mood = str(getattr(state_machine, "mood", "idle") or "idle")
        speaking = bool(getattr(state_machine, "speaking", False))
        mouth_open = bool(getattr(state_machine, "talk_mouth_open", False))
        elapsed = float(getattr(state_machine, "elapsed_s", self._elapsed_s))
        self._elapsed_s = elapsed if elapsed > 0.0 else (self._elapsed_s + total_dt)

        if mood != self._last_mood:
            if mood in ("happy", "alert"):
                self.pull_vel += 5.2
                if self.paper_mario_flip_cfg and mood == "happy":
                    self.trigger_spin(1.0)
            elif mood == "thinking":
                self.pull_vel += 2.2
            elif mood == "sleepy":
                self.pull_vel -= 2.4
            self._last_mood = mood

        hand_jit = _hand_noise(self._elapsed_s, salt=1.3) * 0.09 * self.hand_drift_cfg
        k_ratio = self.stiffness_cfg / 78.0
        if speaking:
            target = (0.96 if mouth_open else 0.24) + hand_jit * 0.45
            stiffness = 120.0 * k_ratio
            damping = 11.0
        elif mood == "happy":
            target = 0.56 + 0.24 * math.sin(elapsed * 5.8) + hand_jit * 0.65
            stiffness = 78.0 * k_ratio
            damping = 9.5
        elif mood == "alert":
            target = 0.95 + hand_jit * 0.35
            stiffness = 135.0 * k_ratio
            damping = 10.5
        elif mood == "thinking":
            target = 0.44 + 0.06 * math.sin(elapsed * 2.1) + hand_jit
            stiffness = 62.0 * k_ratio
            damping = 12.0
        elif mood == "sleepy":
            target = 0.02 + hand_jit * 0.25
            stiffness = 42.0 * k_ratio
            damping = 13.0
        else:
            target = 0.12 + 0.09 * math.sin(elapsed * 2.0) + hand_jit
            stiffness = 58.0 * k_ratio
            damping = 10.5

        dangle_ids = ["__default__"]
        if isinstance(rig, dict):
            for p in rig.get("parts") or ():
                pid = str(p.get("id") or "")
                mot = str(p.get("motion") or "")
                if pid and (
                    mot in ("tail_wag", "pendulum", "arm_wave")
                    or pid.startswith(("ear", "hair", "tail"))
                ):
                    self._dangle_for(pid)
                    dangle_ids.append(pid)
        for pid in list(self._dangles.keys()):
            if pid not in dangle_ids:
                dangle_ids.append(pid)

        n_steps = max(1, int(math.ceil(total_dt / 0.016)))
        sub_dt = total_dt / n_steps
        for _ in range(n_steps):
            acc = stiffness * (target - self.pull_y) - damping * self.pull_vel
            self.pull_vel += acc * sub_dt
            self.pull_y += self.pull_vel * sub_dt

            if self.pull_y > self.stop_max:
                self.pull_y = self.stop_max
                if self.pull_vel > 0.25:
                    self.stop_hits += 1
                    self.pull_vel = -abs(self.pull_vel) * self.stop_bounce_cfg
                else:
                    self.pull_vel = 0.0
            elif self.pull_y < self.stop_min:
                self.pull_y = self.stop_min
                if self.pull_vel < -0.25:
                    self.stop_hits += 1
                    self.pull_vel = abs(self.pull_vel) * self.stop_bounce_cfg
                else:
                    self.pull_vel = 0.0

            # Paper Mario Y-axis cardstock spin spring
            spin_acc = 42.0 * (self.spin_target - self.spin_rad) - 7.8 * self.spin_vel
            self.spin_vel += spin_acc * sub_dt
            self.spin_rad += self.spin_vel * sub_dt
            if abs(self.spin_target - self.spin_rad) < 0.004 and abs(self.spin_vel) < 0.02:
                self.spin_rad = self.spin_target
                self.spin_vel = 0.0

            tab_accel = (self.pull_vel - self._prev_pull_vel) / max(0.004, sub_dt)
            self._prev_pull_vel = self.pull_vel

            torque_drive = _clamp(tab_accel * 0.045, -18.0, 18.0)
            for pid in dangle_ids:
                st = self._dangle_for(pid)
                max_stop = 0.58
                ang_acc = -46.0 * st["theta"] - 6.8 * st["omega"] + torque_drive
                st["omega"] += ang_acc * sub_dt
                st["theta"] += st["omega"] * sub_dt
                if st["theta"] > max_stop:
                    st["theta"] = max_stop
                    st["omega"] = -abs(st["omega"]) * 0.28
                elif st["theta"] < -max_stop:
                    st["theta"] = -max_stop
                    st["omega"] = abs(st["omega"]) * 0.28

            blend = min(1.0, sub_dt * 9.0)
            self._smooth_look_x += (self._look_x - self._smooth_look_x) * blend
            self._smooth_look_y += (self._look_y - self._smooth_look_y) * blend

    def solve_rig(
        self,
        rig: Dict[str, Any],
        state_machine: Any,
        target_w: Optional[float] = None,
        target_h: Optional[float] = None,
        anchor_x: float = 0.0,
        anchor_y: float = 0.0,
    ) -> List[Dict[str, Any]]:
        if not isinstance(rig, dict) or not rig.get("parts"):
            return []
        fit_scale = _fit_scale(rig, target_w, target_h)
        mood = str(getattr(state_machine, "mood", "idle") or "idle")
        speaking = bool(getattr(state_machine, "speaking", False))
        mouth_open = bool(getattr(state_machine, "talk_mouth_open", False))
        state_key = (
            state_machine.current_frame_key()
            if hasattr(state_machine, "current_frame_key")
            else mood
        )
        tab = _clamp(self.pull_y, self.stop_min, self.stop_max)
        crank_ang = math.asin(_clamp(tab * 0.72, -0.92, 0.92))
        wrist_drift = _hand_noise(self._elapsed_s, salt=4.7) * 0.055 * self.hand_drift_cfg

        flip_cos = math.cos(self.spin_rad) if self.paper_mario_flip_cfg else 1.0
        is_backface = flip_cos < 0.0
        is_edge = abs(flip_cos) < 0.22
        flip_sx = max(0.06, abs(flip_cos)) * (-1.0 if is_backface else 1.0)

        parts_by_id = {p["id"]: p for p in rig["parts"]}
        solved: Dict[str, Dict[str, Any]] = {}
        visiting = set()

        def _pick_snap_or_state_file(part: Dict[str, Any]) -> Any:
            snap_files = part.get("snap_files")
            if self.snap_hands_cfg and isinstance(snap_files, dict) and snap_files:
                if mood in ("thinking", "alert") and snap_files.get("point"):
                    return snap_files["point"]
                if (speaking or mood == "happy") and snap_files.get("open"):
                    return snap_files["open"]
                if snap_files.get("closed"):
                    return snap_files["closed"]
            return _resolve_active_file(part, state_key, mood)

        def _solve(pid: str) -> Optional[Dict[str, Any]]:
            if pid in solved:
                return solved[pid]
            if pid in visiting or pid not in parts_by_id:
                return None
            visiting.add(pid)
            part = parts_by_id[pid]
            w_px = float(part["base_w"]) * fit_scale * float(part.get("scale", 1.0) or 1.0)
            h_px = float(part["base_h"]) * fit_scale * float(part.get("scale", 1.0) or 1.0)
            piv_x = float(part["pivot"][0]) * w_px
            piv_y = float(part["pivot"][1]) * h_px

            mot = str(part.get("motion", "breathe"))
            amp = float(part.get("amp", 0.08))
            phase = float(part.get("phase", 0.0))
            sign = -1.0 if phase < 0.0 else 1.0
            dangle_st = self._dangles.get(pid) or self._dangles.get("__default__") or {"theta": 0.0}
            dangle_ang = float(dangle_st["theta"])

            dy = 0.0
            l_ang = 0.0
            if mot == "stand":
                dy = 0.0
                l_ang = 0.0
            elif mot == "torso_slide":
                dy = -tab * 11.5 * fit_scale
                l_ang = crank_ang * 0.06 * sign + wrist_drift * 0.35
            elif mot == "breathe":
                dy = -tab * 5.5 * fit_scale
                l_ang = crank_ang * 0.05 * sign
            elif mot == "head_bob":
                l_ang = (crank_ang - 0.14) * max(0.22, amp * 2.1) * sign + self._smooth_look_x * 0.14 + wrist_drift
                if mood == "thinking":
                    l_ang += 0.09
                elif mood == "sleepy":
                    l_ang -= 0.14
                dy = (-tab * 6.5 + self._smooth_look_y * 2.5) * fit_scale
            elif mot == "eye_shutter":
                # Pure mechanical eyelid slide (no sprite swap!)
                if state_key == "blink":
                    close_f = 1.0
                elif mood == "sleepy":
                    close_f = 0.72
                elif mood == "happy":
                    close_f = 0.35
                else:
                    close_f = 0.0
                dy = close_f * h_px * 0.92
                l_ang = 0.0
            elif mot == "mouth_slider":
                # Pure mechanical jaw/mouth plate slide
                if speaking:
                    open_f = 1.0 if mouth_open else 0.15
                elif mood in ("happy", "alert"):
                    open_f = 0.65
                elif mood == "sleepy":
                    open_f = 0.10
                else:
                    open_f = 0.05 + max(0.0, tab * 0.25)
                dy = open_f * h_px * 0.62
                l_ang = 0.0
            elif mot == "jaw_flap":
                dy = tab * 9.5 * fit_scale
                l_ang = crank_ang * max(0.18, amp * 1.5) * sign
            elif mot in ("arm_wave", "pendulum"):
                l_ang = -crank_ang * max(0.28, amp * 2.3) * sign + dangle_ang * 0.55 + wrist_drift * 1.2 * sign
            elif mot == "tail_wag":
                l_ang = (crank_ang - 0.12) * max(0.30, amp * 2.6) * sign + dangle_ang * 0.85
            elif mot == "gear_spin":
                l_ang = tab * math.pi * 0.9 * sign
            elif pid.startswith(("ear", "hair")):
                l_ang = dangle_ang * 0.65 * sign

            parent_id = part.get("parent")
            parent_tr = _solve(parent_id) if parent_id else None
            if parent_tr is None:
                wx = float(anchor_x) + float(getattr(state_machine, "shake_x", 0.0))
                wy = (
                    float(anchor_y)
                    + (0.0 if mot == "stand" else float(getattr(state_machine, "bounce_y", 0.0)) * 0.4)
                    + dy
                )
                w_ang = l_ang
                linkage_bar = None
            else:
                ax_local = (float(part["attach"][0]) * parent_tr["w"] - parent_tr["pivot_x"]) * flip_sx
                ay_local = float(part["attach"][1]) * parent_tr["h"] - parent_tr["pivot_y"]
                ca = math.cos(parent_tr["angle_rad"])
                sa = math.sin(parent_tr["angle_rad"])
                wx = parent_tr["x"] + ax_local * ca - ay_local * sa
                wy = parent_tr["y"] + ax_local * sa + ay_local * ca + dy
                w_ang = parent_tr["angle_rad"] + l_ang
                linkage_bar = (
                    (parent_tr["pin_x"], parent_tr["pin_y"], wx, wy)
                    if mot in ("arm_wave", "tail_wag", "pendulum")
                    else None
                )

            wire_rod = None
            if self.wire_rods_cfg and mot in ("arm_wave", "head_bob", "torso_slide"):
                rod_dx = (28.0 * sign if mot == "arm_wave" else 0.0) * fit_scale * flip_sx
                rod_dy = (62.0 if mot == "arm_wave" else 48.0) * fit_scale
                wire_rod = (wx, wy, wx + rod_dx, wy + rod_dy)

            raw_pin = str(part.get("joint_pin", "paper_tab"))
            if parent_id is None or raw_pin == "none":
                eff_pin = "none"
            elif raw_pin in ("brass_brad", "paper_tab"):
                eff_pin = raw_pin
            else:
                eff_pin = "paper_tab"

            res = {
                "id": pid,
                "x": wx,
                "y": wy,
                "angle_rad": w_ang,
                "scale_x": flip_sx if self.paper_mario_flip_cfg else 1.0,
                "scale_y": 1.0,
                "w": w_px,
                "h": h_px,
                "pivot_x": piv_x,
                "pivot_y": piv_y,
                "pin_x": wx,
                "pin_y": wy,
                "joint_pin": eff_pin,
                "z": int(part.get("z", 0)),
                "active_file": _pick_snap_or_state_file(part),
                "state_key": state_key,
                "paper_shadow": True,
                "paper_backface": bool(is_backface),
                "paper_edge": bool(is_edge),
                "linkage_bar": linkage_bar,
                "wire_rod": wire_rod,
            }
            visiting.discard(pid)
            solved[pid] = res
            return res

        for p in rig["parts"]:
            _solve(p["id"])
        return sorted(solved.values(), key=lambda d: (d["z"], d["id"]))


class SouptoysPhysicsPuppetEngine(SpriteEngineBase):
    """Stateful 2D damped spring-pendulum & gravity physics toy inspired by Souptoys."""

    engine_id = "souptoys_physics"
    label = "Souptoys Spring-Gravity Toy"
    uses_rig = True
    paper_shadow = False

    def __init__(self) -> None:
        self._parts: Dict[str, Dict[str, float]] = {}
        self._last_vx: float = 0.0
        self._last_vy: float = 0.0
        self._last_mood: str = "idle"
        self._last_mouth_open: bool = False

    def reset(self) -> None:
        self._parts.clear()
        self._last_vx = 0.0
        self._last_vy = 0.0
        self._last_mood = "idle"
        self._last_mouth_open = False

    def _state_for(self, pid: str) -> Dict[str, float]:
        st = self._parts.get(pid)
        if st is None:
            st = {"theta": 0.0, "omega": 0.0, "off_x": 0.0, "off_y": 0.0, "vx": 0.0, "vy": 0.0}
            self._parts[pid] = st
        return st

    def poke(self, fx: float = 0.0, fy: float = -120.0) -> None:
        spin_dir = 1.0 if fx >= 0.0 else -1.0
        mag = max(0.5, min(2.0, math.hypot(fx, fy) / 120.0))
        if not self._parts:
            self._state_for("head")
            self._state_for("torso")
        for pid, st in self._parts.items():
            mult = 1.35 if pid != "torso" else 0.55
            st["omega"] += spin_dir * 4.2 * mag * mult
            st["vy"] += _clamp(fy * 0.9 * mult, -220.0, 220.0)
            st["vx"] += _clamp(fx * 0.6 * mult, -160.0, 160.0)

    def inject_motion(self, dx: float, dy: float, dt: float = 0.033) -> None:
        safe_dt = max(0.008, float(dt or 0.033))
        vx = float(dx) / safe_dt
        vy = float(dy) / safe_dt
        accel_x = (vx - self._last_vx) / safe_dt
        accel_y = (vy - self._last_vy) / safe_dt
        self._last_vx = vx
        self._last_vy = vy
        if not self._parts:
            self._state_for("head")
            self._state_for("torso")
        torque_kick = _clamp(-accel_x * 0.00045 - vx * 0.0035, -7.5, 7.5)
        y_kick = _clamp(-accel_y * 0.008 - vy * 0.08, -170.0, 170.0)
        x_kick = _clamp(-vx * 0.06, -120.0, 120.0)
        for pid, st in self._parts.items():
            mult = 1.25 if pid != "torso" else 0.45
            st["omega"] += torque_kick * mult
            st["vx"] += x_kick * mult
            st["vy"] += y_kick * mult

    def step(self, dt: float, state_machine: Any, rig: Optional[Dict[str, Any]] = None) -> None:
        total_dt = _clamp(float(dt or 0.0), 0.0, 0.12)
        if total_dt <= 0.0:
            return
        mood = str(getattr(state_machine, "mood", "idle") or "idle")
        speaking = bool(getattr(state_machine, "speaking", False))
        mouth_open = bool(getattr(state_machine, "talk_mouth_open", False))

        parts = list((rig or {}).get("parts") or [])
        if not parts:
            parts = [
                {"id": "torso", "motion": "breathe", "stiffness": 70.0, "damping": 9.0, "gravity": 9.8, "mass": 1.4},
                {"id": "head", "motion": "head_bob", "stiffness": 46.0, "damping": 6.2, "gravity": 9.8, "mass": 0.9},
            ]

        # Mood/talk impulses
        mood_changed = mood != self._last_mood
        mouth_edge = speaking and mouth_open and not self._last_mouth_open
        self._last_mood = mood
        self._last_mouth_open = speaking and mouth_open

        for part in parts:
            pid = str(part.get("id", "part"))
            st = self._state_for(pid)
            if mood_changed:
                if mood == "happy":
                    st["vy"] -= 95.0 if pid != "torso" else 40.0
                    st["omega"] += 2.6 if pid != "torso" else 0.9
                elif mood == "alert":
                    st["omega"] -= 3.8 if pid != "torso" else 1.4
                    st["vy"] -= 110.0
            if mouth_edge:
                st["vy"] -= 62.0 if pid != "torso" else 22.0
                st["omega"] += 1.6 if pid != "torso" else 0.45

        # Semi-implicit Euler sub-stepping for rock-solid spring stability
        max_sub = 0.016
        steps = max(1, int(math.ceil(total_dt / max_sub)))
        h_dt = total_dt / float(steps)

        # Decay last window velocity smoothly so resting window yields zero phantom drag
        self._last_vx *= 0.85
        self._last_vy *= 0.85

        for _ in range(steps):
            for part in parts:
                pid = str(part.get("id", "part"))
                st = self._state_for(pid)
                mot = str(part.get("motion", "head_bob"))
                k = max(5.0, float(part.get("stiffness", 55.0) or 55.0))
                d = max(0.5, float(part.get("damping", 7.5) or 7.5))
                mass = max(0.25, float(part.get("mass", 1.0) or 1.0))
                grav = float(part.get("gravity", 9.8) if part.get("gravity") is not None else 9.8)
                max_ang = max(0.15, min(1.25, float(part.get("max_angle", 0.55) or 0.55)))

                rest_theta = 0.0
                if mot == "head_bob":
                    if mood == "thinking":
                        rest_theta = 0.11
                    elif mood == "sleepy":
                        rest_theta = -0.14
                elif mot in ("pendulum", "tail_wag", "arm_wave"):
                    rest_theta = 0.04 if mood == "happy" else -0.02

                # Angular spring + gravity pendulum torque
                grav_term = grav * 0.65 * math.sin(st["theta"])
                ang_acc = (-k * (st["theta"] - rest_theta) - d * st["omega"] - grav_term) / mass
                st["omega"] = _clamp(st["omega"] + ang_acc * h_dt, -18.0, 18.0)
                st["theta"] += st["omega"] * h_dt
                if st["theta"] > max_ang:
                    st["theta"] = max_ang
                    st["omega"] = -abs(st["omega"]) * 0.45
                elif st["theta"] < -max_ang:
                    st["theta"] = -max_ang
                    st["omega"] = abs(st["omega"]) * 0.45

                # Linear bounce lag spring
                lin_k = k * 1.4
                lin_d = d * 1.35
                ax = (-lin_k * st["off_x"] - lin_d * st["vx"]) / mass
                ay = (-lin_k * st["off_y"] - lin_d * st["vy"] + grav * 1.2) / mass
                st["vx"] = _clamp(st["vx"] + ax * h_dt, -260.0, 260.0)
                st["vy"] = _clamp(st["vy"] + ay * h_dt, -260.0, 260.0)
                if mot == "stand":
                    # Planted boots resist vertical/horizontal drift so upper puppet bounces above them
                    st["off_x"] = _clamp(st["off_x"] + st["vx"] * h_dt * 0.25, -2.5, 2.5)
                    st["off_y"] = _clamp(st["off_y"] + st["vy"] * h_dt * 0.2, -2.0, 2.0)
                else:
                    st["off_x"] = _clamp(st["off_x"] + st["vx"] * h_dt, -18.0, 18.0)
                    st["off_y"] = _clamp(st["off_y"] + st["vy"] * h_dt, -18.0, 18.0)

    def solve_rig(
        self,
        rig: Dict[str, Any],
        state_machine: Any,
        target_w: Optional[float] = None,
        target_h: Optional[float] = None,
        anchor_x: float = 0.0,
        anchor_y: float = 0.0,
    ) -> List[Dict[str, Any]]:
        if not isinstance(rig, dict) or not rig.get("parts"):
            return []
        fit_scale = _fit_scale(rig, target_w, target_h)
        mood = str(getattr(state_machine, "mood", "idle") or "idle")
        state_key = (
            state_machine.current_frame_key()
            if hasattr(state_machine, "current_frame_key")
            else mood
        )
        parts_by_id = {p["id"]: p for p in rig["parts"]}
        solved: Dict[str, Dict[str, Any]] = {}
        visiting = set()

        def _solve(pid: str) -> Optional[Dict[str, Any]]:
            if pid in solved:
                return solved[pid]
            if pid in visiting or pid not in parts_by_id:
                return None
            visiting.add(pid)
            part = parts_by_id[pid]
            st = self._state_for(pid)
            w_px = float(part["base_w"]) * fit_scale * float(part.get("scale", 1.0) or 1.0)
            h_px = float(part["base_h"]) * fit_scale * float(part.get("scale", 1.0) or 1.0)
            piv_x = float(part["pivot"][0]) * w_px
            piv_y = float(part["pivot"][1]) * h_px

            parent_id = part.get("parent")
            parent_tr = _solve(parent_id) if parent_id else None
            if parent_tr is None:
                wx = float(anchor_x) + float(getattr(state_machine, "shake_x", 0.0)) + st["off_x"] * fit_scale
                wy = float(anchor_y) + float(getattr(state_machine, "bounce_y", 0.0)) * 0.35 + st["off_y"] * fit_scale
                w_ang = st["theta"]
            else:
                ax_local = float(part["attach"][0]) * parent_tr["w"] - parent_tr["pivot_x"]
                ay_local = float(part["attach"][1]) * parent_tr["h"] - parent_tr["pivot_y"]
                ca = math.cos(parent_tr["angle_rad"])
                sa = math.sin(parent_tr["angle_rad"])
                wx = parent_tr["x"] + ax_local * ca - ay_local * sa + st["off_x"] * fit_scale
                wy = parent_tr["y"] + ax_local * sa + ay_local * ca + st["off_y"] * fit_scale
                w_ang = parent_tr["angle_rad"] + st["theta"]

            res = {
                "id": pid,
                "x": wx,
                "y": wy,
                "angle_rad": w_ang,
                "scale_x": 1.0 - _clamp(st["off_y"] * 0.004, -0.05, 0.05),
                "scale_y": 1.0 + _clamp(st["off_y"] * 0.004, -0.05, 0.05),
                "w": w_px,
                "h": h_px,
                "pivot_x": piv_x,
                "pivot_y": piv_y,
                "pin_x": wx,
                "pin_y": wy,
                "joint_pin": str(part.get("joint_pin", "brass_brad")) if parent_id else "none",
                "z": int(part.get("z", 0)),
                "active_file": _resolve_active_file(part, state_key, mood),
                "state_key": state_key,
                "paper_shadow": False,
                "linkage_bar": None,
            }
            visiting.discard(pid)
            solved[pid] = res
            return res

        for p in rig["parts"]:
            _solve(p["id"])
        return sorted(solved.values(), key=lambda d: (d["z"], d["id"]))


def _hand_noise(t: float, salt: float = 0.0) -> float:
    """Smooth deterministic pseudo-random drift mimicking a human hand operating a paper puppet."""
    scaled = float(t) / 0.35 + float(salt)
    i0 = math.floor(scaled)
    frac = scaled - i0
    u = frac * frac * (3.0 - 2.0 * frac)
    v0 = math.sin(i0 * 127.1 + salt * 311.7) * 43758.5453
    v1 = math.sin((i0 + 1) * 127.1 + salt * 311.7) * 43758.5453
    r0 = (v0 - math.floor(v0)) * 2.0 - 1.0
    r1 = (v1 - math.floor(v1)) * 2.0 - 1.0
    return r0 + (r1 - r0) * u


class WasuPhysicsPaperDollEngine(SpriteEngineBase):
    """Hand-operated physics paper doll with pull-tab slider, crank-rocker linkage, stop-pins, sliding eyes/mouth, wire rods, instant snap hands, and Paper Mario 3D flip."""

    engine_id = "wasu_physics"
    label = "Wasu-Art Physics Paper Doll (Pull-Tab, Wires & 3D Flip)"
    uses_rig = True
    paper_shadow = True
    stop_min = -0.18
    stop_max = 1.08

    def __init__(self) -> None:
        self.pull_y: float = 0.0
        self.pull_vel: float = 0.0
        self.stop_hits: int = 0
        self._dangles: Dict[str, Dict[str, float]] = {}
        self._look_x: float = 0.0
        self._look_y: float = 0.0
        self._smooth_look_x: float = 0.0
        self._smooth_look_y: float = 0.0
        self._last_mood: str = "idle"
        self._prev_pull_vel: float = 0.0
        self.spin_rad: float = 0.0
        self.spin_vel: float = 0.0
        self.spin_target: float = 0.0
        self.stiffness_cfg: float = 78.0
        self.stop_bounce_cfg: float = 0.32
        self.hand_drift_cfg: float = 0.65
        self.wire_rods_cfg: bool = True
        self.paper_mario_flip_cfg: bool = True
        self.snap_hands_cfg: bool = True
        self._elapsed_s: float = 0.0

    def reset(self) -> None:
        self.pull_y = 0.0
        self.pull_vel = 0.0
        self.stop_hits = 0
        self._dangles.clear()
        self._look_x = 0.0
        self._look_y = 0.0
        self._smooth_look_x = 0.0
        self._smooth_look_y = 0.0
        self._last_mood = "idle"
        self._prev_pull_vel = 0.0
        self.spin_rad = 0.0
        self.spin_vel = 0.0
        self.spin_target = 0.0
        self._elapsed_s = 0.0

    def configure(self, params: Optional[Dict[str, Any]] = None) -> None:
        if not isinstance(params, dict):
            return
        if "stiffness" in params:
            self.stiffness_cfg = _clamp(float(params["stiffness"] or 78.0), 30.0, 160.0)
        if "stop_bounce" in params:
            self.stop_bounce_cfg = _clamp(float(params["stop_bounce"]), 0.0, 0.65)
        if "hand_drift" in params:
            self.hand_drift_cfg = _clamp(float(params["hand_drift"]), 0.0, 1.5)
        if "wire_rods" in params:
            self.wire_rods_cfg = bool(params["wire_rods"])
        if "paper_mario_flip" in params:
            self.paper_mario_flip_cfg = bool(params["paper_mario_flip"])
        if "snap_hands" in params:
            self.snap_hands_cfg = bool(params["snap_hands"])

    def trigger_spin(self, turns: float = 1.0) -> None:
        self.spin_target += float(turns or 1.0) * math.tau
        self.spin_vel += (1.0 if turns >= 0.0 else -1.0) * 6.5

    def set_look_target(self, nx: float, ny: float) -> None:
        self._look_x = _clamp(float(nx or 0.0), -1.0, 1.0)
        self._look_y = _clamp(float(ny or 0.0), -1.0, 1.0)

    def _dangle_for(self, pid: str) -> Dict[str, float]:
        st = self._dangles.get(pid)
        if st is None:
            st = {"theta": 0.0, "omega": 0.0}
            self._dangles[pid] = st
        return st

    def poke(self, fx: float = 0.0, fy: float = -120.0) -> None:
        impulse = _clamp(abs(fy) / 110.0 + abs(fx) / 220.0, 0.45, 2.2)
        direction = 1.0 if fy <= 0.0 else -1.0
        self.pull_vel += direction * 7.8 * impulse
        spin = 1.0 if fx >= 0.0 else -1.0
        if self.paper_mario_flip_cfg and abs(fx) >= 120.0:
            self.trigger_spin(1.0 if fx >= 0.0 else -1.0)
        for pid in ("__default__", *list(self._dangles.keys())):
            st = self._dangle_for(pid)
            st["omega"] += spin * 4.5 * impulse

    def inject_motion(self, dx: float, dy: float, dt: float = 0.033) -> None:
        eff_dt = max(0.008, float(dt))
        vx = float(dx) / eff_dt
        vy = float(dy) / eff_dt
        speed = math.hypot(vx, vy)
        if speed > 30.0:
            self.pull_vel += _clamp(-vy * 0.006, -4.5, 4.5)
            kick = _clamp(-vx * 0.008, -5.5, 5.5)
            for pid in ("__default__", *list(self._dangles.keys())):
                st = self._dangle_for(pid)
                st["omega"] += kick

    def step(self, dt: float, state_machine: Any, rig: Optional[Dict[str, Any]] = None) -> None:
        total_dt = _clamp(float(dt or 0.0), 0.0, 0.1)
        if total_dt <= 0.0:
            return
        mood = str(getattr(state_machine, "mood", "idle") or "idle")
        speaking = bool(getattr(state_machine, "speaking", False))
        mouth_open = bool(getattr(state_machine, "talk_mouth_open", False))
        elapsed = float(getattr(state_machine, "elapsed_s", self._elapsed_s))
        self._elapsed_s = elapsed if elapsed > 0.0 else (self._elapsed_s + total_dt)

        if mood != self._last_mood:
            if mood in ("happy", "alert"):
                self.pull_vel += 5.2
                if self.paper_mario_flip_cfg and mood == "happy":
                    self.trigger_spin(1.0)
            elif mood == "thinking":
                self.pull_vel += 2.2
            elif mood == "sleepy":
                self.pull_vel -= 2.4
            self._last_mood = mood

        hand_jit = _hand_noise(self._elapsed_s, salt=1.3) * 0.09 * self.hand_drift_cfg
        k_ratio = self.stiffness_cfg / 78.0
        if speaking:
            target = (0.96 if mouth_open else 0.24) + hand_jit * 0.45
            stiffness = 120.0 * k_ratio
            damping = 11.0
        elif mood == "happy":
            target = 0.56 + 0.24 * math.sin(elapsed * 5.8) + hand_jit * 0.65
            stiffness = 78.0 * k_ratio
            damping = 9.5
        elif mood == "alert":
            target = 0.95 + hand_jit * 0.35
            stiffness = 135.0 * k_ratio
            damping = 10.5
        elif mood == "thinking":
            target = 0.44 + 0.06 * math.sin(elapsed * 2.1) + hand_jit
            stiffness = 62.0 * k_ratio
            damping = 12.0
        elif mood == "sleepy":
            target = 0.02 + hand_jit * 0.25
            stiffness = 42.0 * k_ratio
            damping = 13.0
        else:
            target = 0.12 + 0.09 * math.sin(elapsed * 2.0) + hand_jit
            stiffness = 58.0 * k_ratio
            damping = 10.5

        dangle_ids = ["__default__"]
        if isinstance(rig, dict):
            for p in rig.get("parts") or ():
                pid = str(p.get("id") or "")
                mot = str(p.get("motion") or "")
                if pid and (
                    mot in ("tail_wag", "pendulum", "arm_wave")
                    or pid.startswith(("ear", "hair", "tail"))
                ):
                    self._dangle_for(pid)
                    dangle_ids.append(pid)
        for pid in list(self._dangles.keys()):
            if pid not in dangle_ids:
                dangle_ids.append(pid)

        n_steps = max(1, int(math.ceil(total_dt / 0.016)))
        sub_dt = total_dt / n_steps
        for _ in range(n_steps):
            acc = stiffness * (target - self.pull_y) - damping * self.pull_vel
            self.pull_vel += acc * sub_dt
            self.pull_y += self.pull_vel * sub_dt

            if self.pull_y > self.stop_max:
                self.pull_y = self.stop_max
                if self.pull_vel > 0.25:
                    self.stop_hits += 1
                    self.pull_vel = -abs(self.pull_vel) * self.stop_bounce_cfg
                else:
                    self.pull_vel = 0.0
            elif self.pull_y < self.stop_min:
                self.pull_y = self.stop_min
                if self.pull_vel < -0.25:
                    self.stop_hits += 1
                    self.pull_vel = abs(self.pull_vel) * self.stop_bounce_cfg
                else:
                    self.pull_vel = 0.0

            # Paper Mario Y-axis cardstock spin spring
            spin_acc = 42.0 * (self.spin_target - self.spin_rad) - 7.8 * self.spin_vel
            self.spin_vel += spin_acc * sub_dt
            self.spin_rad += self.spin_vel * sub_dt
            if abs(self.spin_target - self.spin_rad) < 0.004 and abs(self.spin_vel) < 0.02:
                self.spin_rad = self.spin_target
                self.spin_vel = 0.0

            tab_accel = (self.pull_vel - self._prev_pull_vel) / max(0.004, sub_dt)
            self._prev_pull_vel = self.pull_vel

            torque_drive = _clamp(tab_accel * 0.045, -18.0, 18.0)
            for pid in dangle_ids:
                st = self._dangle_for(pid)
                max_stop = 0.58
                ang_acc = -46.0 * st["theta"] - 6.8 * st["omega"] + torque_drive
                st["omega"] += ang_acc * sub_dt
                st["theta"] += st["omega"] * sub_dt
                if st["theta"] > max_stop:
                    st["theta"] = max_stop
                    st["omega"] = -abs(st["omega"]) * 0.28
                elif st["theta"] < -max_stop:
                    st["theta"] = -max_stop
                    st["omega"] = abs(st["omega"]) * 0.28

            blend = min(1.0, sub_dt * 9.0)
            self._smooth_look_x += (self._look_x - self._smooth_look_x) * blend
            self._smooth_look_y += (self._look_y - self._smooth_look_y) * blend

    def solve_rig(
        self,
        rig: Dict[str, Any],
        state_machine: Any,
        target_w: Optional[float] = None,
        target_h: Optional[float] = None,
        anchor_x: float = 0.0,
        anchor_y: float = 0.0,
    ) -> List[Dict[str, Any]]:
        if not isinstance(rig, dict) or not rig.get("parts"):
            return []
        fit_scale = _fit_scale(rig, target_w, target_h)
        mood = str(getattr(state_machine, "mood", "idle") or "idle")
        speaking = bool(getattr(state_machine, "speaking", False))
        mouth_open = bool(getattr(state_machine, "talk_mouth_open", False))
        state_key = (
            state_machine.current_frame_key()
            if hasattr(state_machine, "current_frame_key")
            else mood
        )
        tab = _clamp(self.pull_y, self.stop_min, self.stop_max)
        crank_ang = math.asin(_clamp(tab * 0.72, -0.92, 0.92))
        wrist_drift = _hand_noise(self._elapsed_s, salt=4.7) * 0.055 * self.hand_drift_cfg

        flip_cos = math.cos(self.spin_rad) if self.paper_mario_flip_cfg else 1.0
        is_backface = flip_cos < 0.0
        is_edge = abs(flip_cos) < 0.22
        flip_sx = max(0.06, abs(flip_cos)) * (-1.0 if is_backface else 1.0)

        parts_by_id = {p["id"]: p for p in rig["parts"]}
        solved: Dict[str, Dict[str, Any]] = {}
        visiting = set()

        def _pick_snap_or_state_file(part: Dict[str, Any]) -> Any:
            snap_files = part.get("snap_files")
            if self.snap_hands_cfg and isinstance(snap_files, dict) and snap_files:
                if mood in ("thinking", "alert") and snap_files.get("point"):
                    return snap_files["point"]
                if (speaking or mood == "happy") and snap_files.get("open"):
                    return snap_files["open"]
                if snap_files.get("closed"):
                    return snap_files["closed"]
            return _resolve_active_file(part, state_key, mood)

        def _solve(pid: str) -> Optional[Dict[str, Any]]:
            if pid in solved:
                return solved[pid]
            if pid in visiting or pid not in parts_by_id:
                return None
            visiting.add(pid)
            part = parts_by_id[pid]
            w_px = float(part["base_w"]) * fit_scale * float(part.get("scale", 1.0) or 1.0)
            h_px = float(part["base_h"]) * fit_scale * float(part.get("scale", 1.0) or 1.0)
            piv_x = float(part["pivot"][0]) * w_px
            piv_y = float(part["pivot"][1]) * h_px

            mot = str(part.get("motion", "breathe"))
            amp = float(part.get("amp", 0.08))
            phase = float(part.get("phase", 0.0))
            sign = -1.0 if phase < 0.0 else 1.0
            dangle_st = self._dangles.get(pid) or self._dangles.get("__default__") or {"theta": 0.0}
            dangle_ang = float(dangle_st["theta"])

            dy = 0.0
            l_ang = 0.0
            if mot == "stand":
                dy = 0.0
                l_ang = 0.0
            elif mot == "torso_slide":
                dy = -tab * 11.5 * fit_scale
                l_ang = crank_ang * 0.06 * sign + wrist_drift * 0.35
            elif mot == "breathe":
                dy = -tab * 5.5 * fit_scale
                l_ang = crank_ang * 0.05 * sign
            elif mot == "head_bob":
                l_ang = (crank_ang - 0.14) * max(0.22, amp * 2.1) * sign + self._smooth_look_x * 0.14 + wrist_drift
                if mood == "thinking":
                    l_ang += 0.09
                elif mood == "sleepy":
                    l_ang -= 0.14
                dy = (-tab * 6.5 + self._smooth_look_y * 2.5) * fit_scale
            elif mot == "eye_shutter":
                # Pure mechanical eyelid slide (no sprite swap!)
                if state_key == "blink":
                    close_f = 1.0
                elif mood == "sleepy":
                    close_f = 0.72
                elif mood == "happy":
                    close_f = 0.35
                else:
                    close_f = 0.0
                dy = close_f * h_px * 0.92
                l_ang = 0.0
            elif mot == "mouth_slider":
                # Pure mechanical jaw/mouth plate slide
                if speaking:
                    open_f = 1.0 if mouth_open else 0.15
                elif mood in ("happy", "alert"):
                    open_f = 0.65
                elif mood == "sleepy":
                    open_f = 0.10
                else:
                    open_f = 0.05 + max(0.0, tab * 0.25)
                dy = open_f * h_px * 0.62
                l_ang = 0.0
            elif mot == "jaw_flap":
                dy = tab * 9.5 * fit_scale
                l_ang = crank_ang * max(0.18, amp * 1.5) * sign
            elif mot in ("arm_wave", "pendulum"):
                l_ang = -crank_ang * max(0.28, amp * 2.3) * sign + dangle_ang * 0.55 + wrist_drift * 1.2 * sign
            elif mot == "tail_wag":
                l_ang = (crank_ang - 0.12) * max(0.30, amp * 2.6) * sign + dangle_ang * 0.85
            elif mot == "gear_spin":
                l_ang = tab * math.pi * 0.9 * sign
            elif pid.startswith(("ear", "hair")):
                l_ang = dangle_ang * 0.65 * sign

            parent_id = part.get("parent")
            parent_tr = _solve(parent_id) if parent_id else None
            if parent_tr is None:
                wx = float(anchor_x) + float(getattr(state_machine, "shake_x", 0.0))
                wy = (
                    float(anchor_y)
                    + (0.0 if mot == "stand" else float(getattr(state_machine, "bounce_y", 0.0)) * 0.4)
                    + dy
                )
                w_ang = l_ang
                linkage_bar = None
            else:
                ax_local = (float(part["attach"][0]) * parent_tr["w"] - parent_tr["pivot_x"]) * flip_sx
                ay_local = float(part["attach"][1]) * parent_tr["h"] - parent_tr["pivot_y"]
                ca = math.cos(parent_tr["angle_rad"])
                sa = math.sin(parent_tr["angle_rad"])
                wx = parent_tr["x"] + ax_local * ca - ay_local * sa
                wy = parent_tr["y"] + ax_local * sa + ay_local * ca + dy
                w_ang = parent_tr["angle_rad"] + l_ang
                linkage_bar = (
                    (parent_tr["pin_x"], parent_tr["pin_y"], wx, wy)
                    if mot in ("arm_wave", "tail_wag", "pendulum")
                    else None
                )

            wire_rod = None
            if self.wire_rods_cfg and mot in ("arm_wave", "head_bob", "torso_slide"):
                rod_dx = (28.0 * sign if mot == "arm_wave" else 0.0) * fit_scale * flip_sx
                rod_dy = (62.0 if mot == "arm_wave" else 48.0) * fit_scale
                wire_rod = (wx, wy, wx + rod_dx, wy + rod_dy)

            raw_pin = str(part.get("joint_pin", "paper_tab"))
            if parent_id is None or raw_pin == "none":
                eff_pin = "none"
            elif raw_pin in ("brass_brad", "paper_tab"):
                eff_pin = raw_pin
            else:
                eff_pin = "paper_tab"

            res = {
                "id": pid,
                "x": wx,
                "y": wy,
                "angle_rad": w_ang,
                "scale_x": flip_sx if self.paper_mario_flip_cfg else 1.0,
                "scale_y": 1.0,
                "w": w_px,
                "h": h_px,
                "pivot_x": piv_x,
                "pivot_y": piv_y,
                "pin_x": wx,
                "pin_y": wy,
                "joint_pin": eff_pin,
                "z": int(part.get("z", 0)),
                "active_file": _pick_snap_or_state_file(part),
                "state_key": state_key,
                "paper_shadow": True,
                "paper_backface": bool(is_backface),
                "paper_edge": bool(is_edge),
                "linkage_bar": linkage_bar,
                "wire_rod": wire_rod,
            }
            visiting.discard(pid)
            solved[pid] = res
            return res

        for p in rig["parts"]:
            _solve(p["id"])
        return sorted(solved.values(), key=lambda d: (d["z"], d["id"]))


class Puppet25DParallaxEngine(SouptoysPhysicsPuppetEngine):
    """2.5D depth-parallax & eased multi-pose physics engine layered over Souptoys springs."""

    engine_id = "puppet_25d"
    label = "2.5D Parallax & Multi-Pose Physics"
    uses_rig = True
    paper_shadow = True

    def __init__(self) -> None:
        super().__init__()
        self.yaw: float = 0.0
        self.yaw_vel: float = 0.0
        self.pitch: float = 0.0
        self.pitch_vel: float = 0.0
        self._look_x: float = 0.0
        self._look_y: float = 0.0
        self._look_ttl: float = 0.0
        self._lie_down: float = 0.0

    def reset(self) -> None:
        super().reset()
        self.yaw = 0.0
        self.yaw_vel = 0.0
        self.pitch = 0.0
        self.pitch_vel = 0.0
        self._look_x = 0.0
        self._look_y = 0.0
        self._look_ttl = 0.0
        self._lie_down = 0.0

    def set_look_target(self, nx: float, ny: float) -> None:
        self._look_x = _clamp(float(nx), -1.0, 1.0)
        self._look_y = _clamp(float(ny), -1.0, 1.0)
        self._look_ttl = 1.6

    def poke(self, fx: float = 0.0, fy: float = -120.0) -> None:
        super().poke(fx=fx, fy=fy)
        self.yaw_vel = _clamp(self.yaw_vel + _clamp(float(fx) * 0.03, -4.0, 4.0), -6.0, 6.0)
        self.pitch_vel = _clamp(self.pitch_vel + _clamp(float(fy) * 0.015, -3.0, 3.0), -5.0, 5.0)

    def inject_motion(self, dx: float, dy: float, dt: float = 0.033) -> None:
        super().inject_motion(dx, dy, dt=dt)
        safe_dt = max(0.008, float(dt or 0.033))
        vx = float(dx) / safe_dt
        vy = float(dy) / safe_dt
        self.yaw_vel = _clamp(self.yaw_vel + _clamp(vx * 0.006, -3.5, 3.5), -6.0, 6.0)
        self.pitch_vel = _clamp(self.pitch_vel + _clamp(vy * 0.004, -2.5, 2.5), -5.0, 5.0)

    def step(self, dt: float, state_machine: Any, rig: Optional[Dict[str, Any]] = None) -> None:
        super().step(dt, state_machine, rig=rig)
        step_dt = _clamp(float(dt or 0.0), 0.0, 0.12)
        if step_dt <= 0.0:
            return
        mood = str(getattr(state_machine, "mood", "idle") or "idle")
        speaking = bool(getattr(state_machine, "speaking", False))
        mouth_open = bool(getattr(state_machine, "talk_mouth_open", False))
        elapsed = float(getattr(state_machine, "elapsed_s", 0.0))

        if self._look_ttl > 0.0:
            self._look_ttl = max(0.0, self._look_ttl - step_dt)
            t_yaw = self._look_x
            t_pitch = self._look_y
        elif mood == "thinking":
            t_yaw = 0.48 + 0.08 * math.sin(elapsed * 0.9)
            t_pitch = -0.32 + 0.05 * math.cos(elapsed * 0.7)
        elif mood == "sleepy":
            t_yaw = 0.10 * math.sin(elapsed * 0.45)
            t_pitch = 0.42
        elif mood == "asleep":
            t_yaw = 0.0
            t_pitch = 0.35
        elif mood == "happy":
            t_yaw = 0.36 * math.sin(elapsed * 2.1)
            t_pitch = -0.10 + 0.14 * math.sin(elapsed * 3.1)
        elif mood == "alert":
            t_yaw = 0.22 * math.sin(elapsed * 4.2)
            t_pitch = -0.22
        else:
            # Gentle organic figure-8 idle gaze wander
            t_yaw = 0.22 * math.sin(elapsed * 0.75)
            t_pitch = 0.12 * math.sin(elapsed * 1.50)

        if speaking and self._look_ttl <= 0.0:
            t_yaw += 0.14 * math.sin(elapsed * 3.8)
            t_pitch += -0.16 if mouth_open else 0.08
        t_yaw = _clamp(t_yaw, -1.0, 1.0)
        t_pitch = _clamp(t_pitch, -1.0, 1.0)

        k_gaze = 28.0
        d_gaze = 8.2
        ay = k_gaze * (t_yaw - self.yaw) - d_gaze * self.yaw_vel
        ap = k_gaze * (t_pitch - self.pitch) - d_gaze * self.pitch_vel
        self.yaw_vel = _clamp(self.yaw_vel + ay * step_dt, -8.0, 8.0)
        self.pitch_vel = _clamp(self.pitch_vel + ap * step_dt, -8.0, 8.0)
        self.yaw = _clamp(self.yaw + self.yaw_vel * step_dt, -1.0, 1.0)
        self.pitch = _clamp(self.pitch + self.pitch_vel * step_dt, -1.0, 1.0)
        target_lie = 1.0 if mood == "asleep" else 0.0
        self._lie_down += (target_lie - self._lie_down) * min(1.0, step_dt * 4.5)

    def solve_rig(
        self,
        rig: Dict[str, Any],
        state_machine: Any,
        target_w: Optional[float] = None,
        target_h: Optional[float] = None,
        anchor_x: float = 0.0,
        anchor_y: float = 0.0,
    ) -> List[Dict[str, Any]]:
        base_transforms = super().solve_rig(
            rig,
            state_machine,
            target_w=target_w,
            target_h=target_h,
            anchor_x=anchor_x,
            anchor_y=anchor_y,
        )
        if not base_transforms:
            return []
        fit_scale = _fit_scale(rig, target_w, target_h)
        parts_by_id = {p["id"]: p for p in rig["parts"]}
        pose_key = "left" if self.yaw < -0.35 else ("right" if self.yaw > 0.35 else "center")

        for tr in base_transforms:
            part = parts_by_id.get(tr["id"], {})
            depth = float(part.get("depth", 0.0) or 0.0)
            p_px = float(part.get("parallax_px", 14.0) or 14.0)
            tr["x"] += self.yaw * depth * p_px * fit_scale
            tr["y"] += self.pitch * depth * p_px * 0.7 * fit_scale

            foreshorten = 1.0 - abs(self.yaw) * 0.14 * max(0.0, depth)
            tr["scale_x"] *= _clamp(foreshorten, 0.80, 1.05)
            tr["angle_rad"] += self.yaw * 0.05 * depth

            yf = part.get("yaw_files")
            if isinstance(yf, dict) and yf:
                state_key = tr.get("state_key", "idle")
                cand = yf.get(f"{state_key}_{pose_key}") or yf.get(pose_key)
                if cand:
                    tr["active_file"] = cand

            tr["paper_shadow"] = bool(part.get("paper_shadow", True))
            tr["joint_pin"] = str(part.get("joint_pin", "none")) if part.get("parent") else "none"
            if self._lie_down > 0.5:
                sf = part.get("state_files")
                if isinstance(sf, dict):
                    closed_f = sf.get("asleep") or sf.get("sleepy") or sf.get("blink")
                    if closed_f:
                        tr["active_file"] = closed_f

        if self._lie_down > 0.005:
            elapsed = float(getattr(state_machine, "elapsed_s", 0.0))
            lie_angle = -1.36 * self._lie_down
            cos_a = math.cos(lie_angle)
            sin_a = math.sin(lie_angle)
            pivot_x = anchor_x
            pivot_y = anchor_y - 26.0 * fit_scale
            drop_y = (28.0 + 1.8 * math.sin(elapsed * 1.1)) * self._lie_down * fit_scale
            for tr in base_transforms:
                dx = tr["x"] - pivot_x
                dy = tr["y"] - pivot_y
                tr["x"] = pivot_x + dx * cos_a - dy * sin_a
                tr["y"] = pivot_y + dx * sin_a + dy * cos_a + drop_y
                tr["angle_rad"] += lie_angle
        return base_transforms


class PosePuppetAnimationEngine(Puppet25DParallaxEngine):
    """Animation-driven pose puppet: static limbs + expressive mood choreography over 2.5D springs."""

    engine_id = "pose_puppet"
    label = "Pose Puppet (Animation-Driven Moods)"
    uses_rig = True
    paper_shadow = True

    def __init__(self) -> None:
        super().__init__()
        self._pose_state: Dict[str, Dict[str, float]] = {}

    def reset(self) -> None:
        super().reset()
        self._pose_state.clear()

    def _pose_for(self, pid: str) -> Dict[str, float]:
        st = self._pose_state.get(pid)
        if st is None:
            st = {"ang": 0.0, "ang_v": 0.0, "dx": 0.0, "dx_v": 0.0, "dy": 0.0, "dy_v": 0.0}
            self._pose_state[pid] = st
        return st

    def _default_mood_pose(
        self,
        part: Dict[str, Any],
        mood: str,
        speaking: bool,
        mouth_open: bool,
        elapsed: float,
    ) -> Tuple[float, float, float]:
        pid = str(part.get("id") or "")
        mot = str(part.get("motion") or "")
        ang = 0.0
        dx = 0.0
        dy = 0.0

        if mood == "happy":
            if pid == "torso" or mot == "torso_slide":
                dy = -6.0 + 3.0 * math.sin(elapsed * 5.2)
            elif pid == "arm_l":
                ang = -0.52 + 0.18 * math.sin(elapsed * 6.0)
            elif pid == "arm_r":
                ang = 0.52 - 0.18 * math.sin(elapsed * 6.0)
            elif mot == "head_bob" or pid == "head":
                ang = 0.08 * math.sin(elapsed * 4.5)
            elif mot == "tail_wag" or pid == "tail":
                ang = 0.28 * math.sin(elapsed * 8.5)
            elif pid == "ear_l":
                ang = -0.14
            elif pid == "ear_r":
                ang = 0.14
        elif mood == "thinking":
            if mot == "head_bob" or pid == "head":
                ang = 0.17 + 0.03 * math.sin(elapsed * 1.4)
            elif pid == "arm_r":
                ang = -0.68 + 0.04 * math.sin(elapsed * 1.8)
            elif pid == "arm_l":
                ang = 0.12
            elif pid == "torso" or mot == "torso_slide":
                dy = -2.0
            elif mot == "tail_wag" or pid == "tail":
                ang = 0.08 * math.sin(elapsed * 1.2)
        elif mood == "sleepy":
            if mot == "head_bob" or pid == "head":
                ang = -0.16 + 0.03 * math.sin(elapsed * 0.9)
            elif pid == "arm_l":
                ang = 0.24
            elif pid == "arm_r":
                ang = -0.24
            elif pid == "torso" or mot == "torso_slide":
                dy = 4.0 + 2.0 * math.sin(elapsed * 1.1)
            elif pid == "ear_l":
                ang = 0.26
            elif pid == "ear_r":
                ang = -0.26
        elif mood == "asleep":
            if mot == "head_bob" or pid == "head":
                ang = -0.22
            elif pid == "arm_l":
                ang = 0.35
            elif pid == "arm_r":
                ang = -0.35
            elif pid == "torso" or mot == "torso_slide":
                dy = 6.0 + 1.5 * math.sin(elapsed * 0.9)
            elif pid == "ear_l":
                ang = 0.38
            elif pid == "ear_r":
                ang = -0.38
        elif mood == "alert":
            if pid == "torso" or mot == "torso_slide":
                dy = -9.0
            elif pid == "arm_l":
                ang = -0.75
            elif pid == "arm_r":
                ang = 0.75
            elif mot == "head_bob" or pid == "head":
                ang = -0.06
            elif pid == "ear_l":
                ang = -0.22
            elif pid == "ear_r":
                ang = 0.22
            elif mot == "tail_wag" or pid == "tail":
                ang = 0.34 * math.sin(elapsed * 12.0)

        if speaking:
            talk_s = 1.0 if mouth_open else -0.5
            if mot == "head_bob" or pid == "head":
                ang += 0.07 * talk_s
            elif pid == "arm_l":
                ang += -0.16 * math.sin(elapsed * 6.4)
            elif pid == "arm_r":
                ang += 0.16 * math.sin(elapsed * 6.4 + 0.8)
            elif pid == "torso" or mot == "torso_slide":
                dy += -2.5 if mouth_open else 0.5
        return ang, dx, dy

    def step(self, dt: float, state_machine: Any, rig: Optional[Dict[str, Any]] = None) -> None:
        super().step(dt, state_machine, rig=rig)
        step_dt = _clamp(float(dt or 0.0), 0.0, 0.12)
        if step_dt <= 0.0 or not isinstance(rig, dict):
            return
        mood = str(getattr(state_machine, "mood", "idle") or "idle")
        speaking = bool(getattr(state_machine, "speaking", False))
        mouth_open = bool(getattr(state_machine, "talk_mouth_open", False))
        elapsed = float(getattr(state_machine, "elapsed_s", 0.0))

        mood_poses = rig.get("mood_poses") if isinstance(rig.get("mood_poses"), dict) else {}
        custom_mood = mood_poses.get(mood) if isinstance(mood_poses.get(mood), dict) else {}

        k_pose = 42.0
        d_pose = 9.5
        for part in rig.get("parts") or ():
            pid = str(part.get("id") or "")
            if not pid:
                continue
            t_ang, t_dx, t_dy = self._default_mood_pose(part, mood, speaking, mouth_open, elapsed)
            ovr = custom_mood.get(pid)
            if isinstance(ovr, dict):
                if "angle" in ovr:
                    t_ang = float(ovr["angle"])
                if "dx" in ovr:
                    t_dx = float(ovr["dx"])
                if "dy" in ovr:
                    t_dy = float(ovr["dy"])
                wave_amp = float(ovr.get("wave_amp", 0.0) or 0.0)
                if wave_amp:
                    wave_freq = float(ovr.get("wave_freq", 3.5) or 3.5)
                    t_ang += wave_amp * math.sin(elapsed * wave_freq)

            st = self._pose_for(pid)
            st["ang_v"] = _clamp(st["ang_v"] + (k_pose * (t_ang - st["ang"]) - d_pose * st["ang_v"]) * step_dt, -12.0, 12.0)
            st["dx_v"] = _clamp(st["dx_v"] + (k_pose * (t_dx - st["dx"]) - d_pose * st["dx_v"]) * step_dt, -240.0, 240.0)
            st["dy_v"] = _clamp(st["dy_v"] + (k_pose * (t_dy - st["dy"]) - d_pose * st["dy_v"]) * step_dt, -240.0, 240.0)
            st["ang"] = _clamp(st["ang"] + st["ang_v"] * step_dt, -1.4, 1.4)
            st["dx"] = _clamp(st["dx"] + st["dx_v"] * step_dt, -48.0, 48.0)
            st["dy"] = _clamp(st["dy"] + st["dy_v"] * step_dt, -48.0, 48.0)

    def solve_rig(
        self,
        rig: Dict[str, Any],
        state_machine: Any,
        target_w: Optional[float] = None,
        target_h: Optional[float] = None,
        anchor_x: float = 0.0,
        anchor_y: float = 0.0,
    ) -> List[Dict[str, Any]]:
        transforms = super().solve_rig(
            rig,
            state_machine,
            target_w=target_w,
            target_h=target_h,
            anchor_x=anchor_x,
            anchor_y=anchor_y,
        )
        if not transforms:
            return []
        fit_scale = _fit_scale(rig, target_w, target_h)
        for tr in transforms:
            st = self._pose_state.get(tr["id"])
            if st is None:
                continue
            tr["angle_rad"] += st["ang"]
            tr["x"] += st["dx"] * fit_scale
            tr["y"] += st["dy"] * fit_scale
        return transforms


SPRITE_ENGINE_REGISTRY: Dict[str, Type[SpriteEngineBase]] = {}


def register_sprite_engine(engine_cls: Type[SpriteEngineBase]) -> Type[SpriteEngineBase]:
    """Register a SpriteEngineBase subclass by its engine_id."""
    eid = str(getattr(engine_cls, "engine_id", "") or "").strip().lower()
    if not eid:
        raise ValueError("Sprite engine class must declare a non-empty engine_id.")
    SPRITE_ENGINE_REGISTRY[eid] = engine_cls
    return engine_cls


for _cls in (
    SmoothSpringEngine,
    PaperDollCutoutEngine,
    ClockworkMechanicalEngine,
    WasuLinkagePuppetEngine,
    WasuPhysicsPaperDollEngine,
    SouptoysPhysicsPuppetEngine,
    Puppet25DParallaxEngine,
    PosePuppetAnimationEngine,
):
    register_sprite_engine(_cls)


def list_sprite_engines() -> Dict[str, str]:
    """Return ordered {engine_id: display_label} map of all registered engines."""
    return {eid: cls.label for eid, cls in SPRITE_ENGINE_REGISTRY.items()}


def create_sprite_engine(engine_id: str) -> SpriteEngineBase:
    """Instantiate a registered sprite engine (falling back cleanly to smooth spring)."""
    clean = str(engine_id or "smooth").strip().lower()
    cls = SPRITE_ENGINE_REGISTRY.get(clean, SmoothSpringEngine)
    return cls()


def load_custom_pack_engine(
    pack_dir: str | Path,
    allow_custom_code: bool = False,
) -> Tuple[Optional[str], Optional[SpriteEngineBase]]:
    """Inspect a pack folder for declared built-in sprite_engine or opt-in sprite_engine.py."""
    pdir = Path(pack_dir)
    declared_id: Optional[str] = None
    for meta_name in ("character.json", "pack.json"):
        mp = pdir / meta_name
        if mp.is_file():
            try:
                doc = json.loads(mp.read_text(encoding="utf-8"))
                raw_id = str(doc.get("sprite_engine") or "").strip().lower()
                if raw_id and raw_id in SPRITE_ENGINE_REGISTRY:
                    declared_id = raw_id
                    break
            except (OSError, json.JSONDecodeError):
                continue

    if allow_custom_code:
        py_path = pdir / "sprite_engine.py"
        if py_path.is_file():
            try:
                spec = importlib.util.spec_from_file_location(f"custom_engine_{pdir.name}", py_path)
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    factory = getattr(mod, "create_engine", None)
                    if callable(factory):
                        inst = factory()
                        if callable(getattr(inst, "solve_rig", None)) and callable(getattr(inst, "step", None)):
                            eid = str(getattr(inst, "engine_id", declared_id or "custom"))
                            return eid, inst
            except Exception:
                pass

    if declared_id:
        return declared_id, create_sprite_engine(declared_id)
    return None, None
