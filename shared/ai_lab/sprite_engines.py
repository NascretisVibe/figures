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
    renders_procedural: bool = False
    paper_shadow: bool = False

    def set_audio_monitor(self, monitor: Any) -> None:
        self._audio_monitor = monitor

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

    def modify_pose(self, pose: Dict[str, Any], state_machine: Any) -> Dict[str, Any]:
        return pose

    def draw_overlay(
        self,
        cr: Any,
        state_machine: Any,
        anchor_x: float,
        anchor_y: float,
        width: float,
        height: float,
    ) -> None:
        return None

    def draw_procedural(
        self,
        cr: Any,
        state_machine: Any,
        anchor_x: float,
        anchor_y: float,
        width: float,
        height: float,
    ) -> None:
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


class NoMotionEngine(SpriteEngineBase):
    """Pure frame-swap presentation with zero bounce, squash, tilt, or spring motion."""

    engine_id = "still"
    label = "No Motion (Classic Still Frame)"
    uses_rig = False
    renders_procedural = False
    paper_shadow = False


class FlipbookCelEngine(SpriteEngineBase):
    """Stepped multi-frame flipbook cel loop (supports <state>_0..3.png + smear snap)."""

    engine_id = "flipbook_cel"
    label = "Flipbook Cel Loop (Multi-Frame)"
    uses_rig = False
    renders_procedural = False
    paper_shadow = False

    def __init__(self) -> None:
        self.fps: int = 8
        self.smear_strength: float = 0.65
        self._accum_s: float = 0.0
        self._frame_idx: int = 0
        self._smear_pulse: float = 0.0

    def reset(self) -> None:
        self._accum_s = 0.0
        self._frame_idx = 0
        self._smear_pulse = 0.0

    def configure(self, params: Optional[Dict[str, Any]] = None) -> None:
        if not isinstance(params, dict):
            return
        if "fps" in params and params["fps"] is not None:
            try:
                self.fps = max(2, min(24, int(round(float(params["fps"])))))
            except (TypeError, ValueError):
                pass
        if "smear_strength" in params and params["smear_strength"] is not None:
            try:
                self.smear_strength = _clamp(float(params["smear_strength"]), 0.0, 1.5)
            except (TypeError, ValueError):
                pass

    def get_cel_frame_index(self, cycle_len: int = 4) -> int:
        return self._frame_idx % max(1, int(cycle_len))

    def poke(self, fx: float = 0.0, fy: float = -120.0) -> None:
        self._smear_pulse = 1.0

    def step(self, dt: float, state_machine: Any, rig: Optional[Dict[str, Any]] = None) -> None:
        dt = _clamp(float(dt or 0.0), 0.0, 0.1)
        step_period = 1.0 / float(max(2, self.fps))
        self._accum_s += dt
        if self._accum_s >= step_period:
            ticks = int(self._accum_s / step_period)
            self._accum_s -= ticks * step_period
            self._frame_idx = (self._frame_idx + ticks) % 4
            if getattr(state_machine, "speaking", False):
                self._smear_pulse = max(self._smear_pulse, 0.65)
        self._smear_pulse = max(0.0, self._smear_pulse - dt * 5.5)

    def modify_pose(self, pose: Dict[str, Any], state_machine: Any) -> Dict[str, Any]:
        out = dict(pose)
        # Stepped cel quantization & subtle anime smear stretch on frame snaps
        idx = self._frame_idx % 4
        step_bob = (0.0, -3.0, -1.0, 1.5)[idx] * (0.4 + 0.6 * self.smear_strength)
        step_tilt = (-0.018, 0.016, 0.022, -0.014)[idx] * self.smear_strength
        smear = self._smear_pulse * 0.08 * self.smear_strength
        out["bounce_y"] = round(float(out.get("bounce_y", 0.0)) + step_bob, 1)
        out["tilt_rad"] = float(out.get("tilt_rad", 0.0)) * 0.35 + step_tilt
        out["scale_x"] = float(out.get("scale_x", 1.0)) * (1.0 - smear * 0.6)
        out["scale_y"] = float(out.get("scale_y", 1.0)) * (1.0 + smear)
        out["head_shear"] = float(out.get("head_shear", 0.0)) + (step_tilt * 0.45)
        return out


class ComicSquashEngine(SpriteEngineBase):
    """3-frame cartoon anticipation dip before hops/mood shifts with juicy follow-through."""

    engine_id = "comic_squash"
    label = "Comic Anticipation & Follow-Through"
    uses_rig = False
    renders_procedural = False
    paper_shadow = False

    def __init__(self) -> None:
        self.anticipation_scale: float = 1.0
        self.follow_through: float = 1.0
        self._last_mood: str = "idle"
        self._last_speaking: bool = False
        self._phase_t: float = 9.0  # > 0.55 means settled
        self._energy: float = 0.0

    def reset(self) -> None:
        self._last_mood = "idle"
        self._last_speaking = False
        self._phase_t = 9.0
        self._energy = 0.0

    def configure(self, params: Optional[Dict[str, Any]] = None) -> None:
        if not isinstance(params, dict):
            return
        if "anticipation_scale" in params and params["anticipation_scale"] is not None:
            try:
                self.anticipation_scale = _clamp(float(params["anticipation_scale"]), 0.2, 2.0)
            except (TypeError, ValueError):
                pass
        if "follow_through" in params and params["follow_through"] is not None:
            try:
                self.follow_through = _clamp(float(params["follow_through"]), 0.2, 2.0)
            except (TypeError, ValueError):
                pass

    def poke(self, fx: float = 0.0, fy: float = -120.0) -> None:
        self._phase_t = 0.0
        self._energy = 1.15

    def step(self, dt: float, state_machine: Any, rig: Optional[Dict[str, Any]] = None) -> None:
        dt = _clamp(float(dt or 0.0), 0.0, 0.1)
        mood = str(getattr(state_machine, "mood", "idle") or "idle").lower()
        speaking = bool(getattr(state_machine, "speaking", False))
        if mood != self._last_mood or (speaking and not self._last_speaking):
            self._phase_t = 0.0
            self._energy = 1.0 if mood in ("happy", "alert") else 0.72
        self._last_mood = mood
        self._last_speaking = speaking
        if self._phase_t < 1.2:
            self._phase_t += dt
        self._energy *= math.exp(-3.2 * dt)

    def modify_pose(self, pose: Dict[str, Any], state_machine: Any) -> Dict[str, Any]:
        out = dict(pose)
        t = self._phase_t
        if t >= 0.75:
            return out
        e = max(0.25, self._energy)
        ant = self.anticipation_scale * e
        ft = self.follow_through * e
        if t < 0.11:
            # 3-frame anticipation crouch (wide & compressed downward)
            u = math.sin((t / 0.11) * math.pi)
            out["scale_x"] = float(out.get("scale_x", 1.0)) * (1.0 + 0.15 * u * ant)
            out["scale_y"] = float(out.get("scale_y", 1.0)) * (1.0 - 0.16 * u * ant)
            out["bounce_y"] = float(out.get("bounce_y", 0.0)) + 5.0 * u * ant
        else:
            # Stretch launch + damped comic follow-through oscillation
            tau = t - 0.11
            damp = math.exp(-5.4 * tau)
            osc = math.sin(tau * 22.0) * damp
            out["scale_x"] = float(out.get("scale_x", 1.0)) * (1.0 - 0.13 * osc * ft)
            out["scale_y"] = float(out.get("scale_y", 1.0)) * (1.0 + 0.16 * osc * ft)
            out["bounce_y"] = float(out.get("bounce_y", 0.0)) - max(0.0, osc) * 14.0 * ft
            out["tilt_rad"] = float(out.get("tilt_rad", 0.0)) + 0.06 * osc * ft
        return out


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

    def set_audio_monitor(self, monitor: Any) -> None:
        self._audio_monitor = monitor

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

    def set_audio_monitor(self, monitor: Any) -> None:
        self._audio_monitor = monitor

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

    def set_audio_monitor(self, monitor: Any) -> None:
        self._audio_monitor = monitor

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

    def set_audio_monitor(self, monitor: Any) -> None:
        self._audio_monitor = monitor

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

    def set_audio_monitor(self, monitor: Any) -> None:
        self._audio_monitor = monitor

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

    def set_audio_monitor(self, monitor: Any) -> None:
        self._audio_monitor = monitor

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


_OSCILLOSCOPE_PALETTES: Dict[str, Tuple[float, float, float]] = {
    "emerald": (0.28, 0.98, 0.56),
    "amber": (1.0, 0.72, 0.20),
    "cyan": (0.26, 0.90, 1.0),
    "magenta": (0.98, 0.36, 0.86),
    "sleepy": (0.42, 0.62, 0.98),
    "asleep": (0.36, 0.44, 0.78),
    "alert": (1.0, 0.30, 0.26),
    "thinking": (0.34, 0.86, 1.0),
    "happy": (0.46, 1.0, 0.48),
}


def compute_trace_points(
    t: float,
    mood: str = "idle",
    talking: bool = False,
    mode: str = "waveform",
    count: int = 96,
    amp_scale: float = 1.0,
    phase_shift: float = 0.0,
) -> List[Tuple[float, float]]:
    """Compute normalized ``(x, y)`` oscilloscope trace coordinates in ``[-1.0, 1.0]``."""
    n = max(16, int(count or 96))
    m = str(mood or "idle").strip().lower()
    tr_mode = str(mode or "waveform").strip().lower()
    amp = _clamp(float(amp_scale or 1.0), 0.1, 2.0)

    if tr_mode == "lissajous":
        ax = 3.0 if m != "alert" else 5.0
        ay = 2.0 if m not in ("thinking", "alert") else (4.0 if m == "alert" else 3.0)
        gain = 0.62 if (talking or m in ("happy", "alert")) else (0.32 if m in ("sleepy", "asleep") else 0.48)
        gain = _clamp(gain * amp, 0.15, 0.90)
        pts: List[Tuple[float, float]] = []
        for i in range(n):
            u = (i / float(n - 1)) * math.tau
            x = math.sin(ax * u + t * 1.45 + phase_shift) * gain
            y = math.sin(ay * u + t * 0.95) * gain * (0.95 if not talking else (0.85 + 0.18 * math.sin(t * 14.0 + u * 3.0)))
            pts.append((_clamp(x, -0.96, 0.96), _clamp(y, -0.92, 0.92)))
        return pts

    pts = []
    for i in range(n):
        frac = i / float(n - 1)
        nx = -1.0 + 2.0 * frac
        window = math.sin(frac * math.pi)
        env = 0.35 + 0.65 * window

        if m == "asleep":
            # Gentle flatline with occasional soft heartbeat blip
            beat_pos = (frac * 3.0 - (t * 0.22)) % 1.0
            blip = 0.0
            if 0.42 < beat_pos < 0.46:
                blip = -0.34 * math.sin(((beat_pos - 0.42) / 0.04) * math.pi)
            elif 0.46 <= beat_pos < 0.50:
                blip = 0.22 * math.sin(((beat_pos - 0.46) / 0.04) * math.pi)
            ny = (0.045 * math.sin(frac * math.tau + t * 0.8) + blip) * amp
        elif m == "sleepy":
            ny = (0.20 * math.sin(frac * math.tau * 1.5 + t * 1.2 + phase_shift) * env) * amp
        elif talking:
            mod = 0.55 + 0.45 * math.sin(t * 13.0 + frac * 11.0)
            y = (
                0.56 * math.sin(frac * math.tau * 4.5 + t * 9.5 + phase_shift)
                + 0.26 * math.sin(frac * math.tau * 9.0 - t * 14.2)
                + 0.14 * math.cos(frac * math.tau * 15.0 + t * 6.3)
            )
            ny = y * mod * env * amp
        elif m == "alert":
            raw = (
                0.78 * math.sin(frac * math.tau * 6.0 + t * 15.0 + phase_shift)
                + 0.35 * math.sin(frac * math.tau * 13.0 - t * 19.0)
            )
            # Soft square/clip character for alert peak warning
            ny = _clamp(raw * 1.35, -0.82, 0.82) * env * amp
        elif m == "happy":
            ny = (
                0.46 * math.sin(frac * math.tau * 2.5 - t * 6.0 + phase_shift)
                + 0.24 * math.sin(frac * math.tau * 5.0 + t * 8.2)
            ) * env * amp
        elif m == "thinking":
            ny = (
                0.38 * math.sin(frac * math.tau * 3.0 + t * 3.4 + phase_shift)
                + 0.18 * math.sin(frac * math.tau * 4.0 - t * 4.9)
            ) * env * amp
        else:
            ny = (
                0.30 * math.sin(frac * math.tau * 2.0 + t * 2.4 + phase_shift)
                + 0.09 * math.sin(frac * math.tau * 5.0 - t * 3.6)
            ) * env * amp

        pts.append((nx, _clamp(ny, -0.92, 0.92)))
    return pts


def _rounded_rect_path(cr: Any, x: float, y: float, w: float, h: float, r: float) -> None:
    rad = max(0.0, min(r, w * 0.5, h * 0.5))
    cr.new_sub_path()
    cr.arc(x + w - rad, y + rad, rad, -math.pi / 2.0, 0.0)
    cr.arc(x + w - rad, y + h - rad, rad, 0.0, math.pi / 2.0)
    cr.arc(x + rad, y + h - rad, rad, math.pi / 2.0, math.pi)
    cr.arc(x + rad, y + rad, rad, math.pi, 1.5 * math.pi)
    cr.close_path()


class OscilloscopeCrtEngine(SpriteEngineBase):
    """Lightweight procedural Cairo CRT oscilloscope reacting live to voice amplitude and mood."""

    engine_id = "oscilloscope_crt"
    label = "Oscilloscope CRT (Live Waveform)"
    uses_rig = False
    renders_procedural = True
    paper_shadow = False

    def __init__(self) -> None:
        self.phase: float = 0.0
        self.talk_env: float = 0.0
        self.poke_impulse: float = 0.0
        self.look_x: float = 0.0
        self.look_y: float = 0.0
        self.spin_timer: float = 0.0
        self._audio_monitor: Any = None
        self.params: Dict[str, Any] = {
            "phosphor_theme": "auto_mood",
            "trace_mode": "auto_mood",
            "bezel_style": "crt_chassis",
            "glow_intensity": 1.0,
            "scanlines": True,
            "show_grid": True,
        }

    def set_audio_monitor(self, monitor: Any) -> None:
        self._audio_monitor = monitor

    def reset(self) -> None:
        self.phase = 0.0
        self.talk_env = 0.0
        self.poke_impulse = 0.0
        self.spin_timer = 0.0

    def configure(self, params: Optional[Dict[str, Any]] = None) -> None:
        if not isinstance(params, dict):
            return
        for key in ("phosphor_theme", "trace_mode", "bezel_style"):
            if key in params and str(params[key] or "").strip():
                self.params[key] = str(params[key]).strip().lower()
        if "glow_intensity" in params:
            try:
                self.params["glow_intensity"] = _clamp(float(params["glow_intensity"]), 0.3, 1.8)
            except (TypeError, ValueError):
                pass
        for key in ("scanlines", "show_grid"):
            if key in params:
                self.params[key] = bool(params[key])

    def step(self, dt: float, state_machine: Any, rig: Optional[Dict[str, Any]] = None) -> None:
        step_dt = _clamp(float(dt or 0.033), 0.001, 0.25)
        mood = str(getattr(state_machine, "mood", "idle") or "idle").lower()
        speed = 0.55 if mood == "asleep" else (0.75 if mood == "sleepy" else (1.55 if mood == "alert" else 1.0))
        self.phase += step_dt * speed
        talking = bool(getattr(state_machine, "speaking", False) or getattr(state_machine, "is_talking", False))
        mouth_open = bool(getattr(state_machine, "talk_mouth_open", False))
        target_env = (1.0 if mouth_open else 0.62) if talking else 0.0
        rate = 14.0 if target_env > self.talk_env else 5.5
        self.talk_env += (target_env - self.talk_env) * min(1.0, step_dt * rate)
        self.poke_impulse = max(0.0, self.poke_impulse - step_dt * 2.4)
        self.spin_timer = max(0.0, self.spin_timer - step_dt * 1.4)

    def inject_motion(self, dx: float, dy: float, dt: float = 0.033) -> None:
        mag = math.hypot(float(dx or 0.0), float(dy or 0.0))
        if mag > 2.0:
            self.poke_impulse = _clamp(self.poke_impulse + min(0.8, mag / 180.0), 0.0, 1.2)

    def poke(self, fx: float = 0.0, fy: float = -120.0) -> None:
        self.poke_impulse = _clamp(self.poke_impulse + 0.9, 0.0, 1.4)

    def set_look_target(self, nx: float, ny: float) -> None:
        self.look_x = _clamp(float(nx or 0.0), -1.0, 1.0)
        self.look_y = _clamp(float(ny or 0.0), -1.0, 1.0)

    def trigger_spin(self, turns: float = 1.0) -> None:
        self.spin_timer = _clamp(float(turns or 1.0), 0.2, 3.0)
        self.poke_impulse = _clamp(self.poke_impulse + 0.6, 0.0, 1.4)

    def _resolve_color(self, mood: str, talking: bool) -> Tuple[float, float, float]:
        theme = str(self.params.get("phosphor_theme") or "auto_mood").lower()
        if theme != "auto_mood" and theme in _OSCILLOSCOPE_PALETTES:
            return _OSCILLOSCOPE_PALETTES[theme]
        if mood in _OSCILLOSCOPE_PALETTES:
            return _OSCILLOSCOPE_PALETTES[mood]
        if talking:
            return (0.36, 1.0, 0.66)
        return _OSCILLOSCOPE_PALETTES["emerald"]

    def _resolve_trace_mode(self, mood: str) -> str:
        mode = str(self.params.get("trace_mode") or "auto_mood").lower()
        if mode in ("waveform", "lissajous", "dual", "live_audio"):
            return mode
        if mood == "thinking":
            return "lissajous"
        if mood == "happy":
            return "dual"
        return "waveform"

    def draw_procedural(
        self,
        cr: Any,
        state_machine: Any,
        anchor_x: float,
        anchor_y: float,
        width: float,
        height: float,
    ) -> None:
        mood = str(getattr(state_machine, "mood", "idle") or "idle").lower()
        talking = bool(
            getattr(state_machine, "speaking", False)
            or getattr(state_machine, "is_talking", False)
            or self.talk_env > 0.15
        )
        r_col, g_col, b_col = self._resolve_color(mood, talking)
        glow = float(self.params.get("glow_intensity", 1.0) or 1.0)
        bezel = str(self.params.get("bezel_style") or "crt_chassis").lower()
        show_grid = bool(self.params.get("show_grid", True))
        scanlines = bool(self.params.get("scanlines", True))
        tr_mode = self._resolve_trace_mode(mood)

        size = max(84.0, min(float(width or 200.0), float(height or 200.0)))
        box_w = size * 0.94
        box_h = size * 0.72
        bob = math.sin(self.phase * 1.4) * (1.2 if mood in ("sleepy", "asleep") else 2.2)
        if talking:
            bob += math.sin(self.phase * 12.0) * 1.4 * self.talk_env
        cx = float(anchor_x)
        cy = float(anchor_y) - box_h * 0.56 - 6.0 + bob
        tilt = float(getattr(state_machine, "tilt_rad", 0.0) or 0.0) * 0.45
        if mood == "asleep":
            tilt += -0.05

        cr.save()
        cr.translate(cx, cy)
        cr.rotate(tilt)
        if self.spin_timer > 0.01:
            sx = math.cos(self.spin_timer * math.tau)
            cr.scale(max(0.14, abs(sx)), 1.0)

        x0 = -box_w * 0.5
        y0 = -box_h * 0.5

        if bezel == "crt_chassis":
            # Soft chassis shadow
            cr.save()
            _rounded_rect_path(cr, x0 + 2.0, y0 + 5.0, box_w, box_h, 16.0)
            cr.set_source_rgba(0.0, 0.0, 0.0, 0.34)
            cr.fill()
            cr.restore()

            # Dark brushed CRT housing
            _rounded_rect_path(cr, x0, y0, box_w, box_h, 15.0)
            cr.set_source_rgba(0.13, 0.14, 0.17, 0.97)
            cr.fill_preserve()
            cr.set_line_width(2.0)
            cr.set_source_rgba(0.32, 0.36, 0.42, 0.85)
            cr.stroke()

            # Tiny rubber feet
            for fx in (x0 + box_w * 0.16, x0 + box_w * 0.72):
                _rounded_rect_path(cr, fx, y0 + box_h - 1.5, box_w * 0.12, 6.0, 2.5)
                cr.set_source_rgba(0.08, 0.09, 0.11, 0.95)
                cr.fill()

            # Screen inset leaving small lower control strip
            scr_x = x0 + 10.0
            scr_y = y0 + 10.0
            scr_w = box_w - 20.0
            scr_h = box_h - 32.0
            scr_r = 10.0

            # Power LED (left of control strip)
            led_y = y0 + box_h - 11.0
            led_x = x0 + 18.0
            led_a = 0.35 + 0.30 * math.sin(self.phase * 1.8) if mood == "asleep" else 0.92
            cr.arc(led_x, led_y, 3.3, 0.0, math.tau)
            cr.set_source_rgba(r_col, g_col, b_col, led_a)
            cr.fill()
            cr.arc(led_x, led_y, 6.0, 0.0, math.tau)
            cr.set_source_rgba(r_col, g_col, b_col, led_a * 0.25)
            cr.fill()

            # Micro status label lines + two rotary knobs (right of control strip)
            cr.set_line_width(1.6)
            cr.set_source_rgba(0.45, 0.50, 0.56, 0.55)
            cr.move_to(led_x + 12.0, led_y)
            cr.line_to(led_x + 34.0, led_y)
            cr.stroke()
            for idx, kx in enumerate((x0 + box_w - 38.0, x0 + box_w - 19.0)):
                cr.arc(kx, led_y, 6.2, 0.0, math.tau)
                cr.set_source_rgba(0.22, 0.24, 0.28, 1.0)
                cr.fill_preserve()
                cr.set_line_width(1.2)
                cr.set_source_rgba(0.55, 0.60, 0.66, 0.75)
                cr.stroke()
                ang = (-1.1 + idx * 1.4) + self.look_x * 0.6 + (self.talk_env * 0.5 if idx == 0 else 0.0)
                cr.move_to(kx, led_y)
                cr.line_to(kx + math.cos(ang) * 4.5, led_y + math.sin(ang) * 4.5)
                cr.set_source_rgba(r_col, g_col, b_col, 0.85)
                cr.stroke()
        elif bezel == "floating_glass":
            scr_x, scr_y, scr_w, scr_h, scr_r = x0 + 4.0, y0 + 8.0, box_w - 8.0, box_h - 16.0, 14.0
        else:
            scr_x, scr_y, scr_w, scr_h, scr_r = x0 + 4.0, y0 + 8.0, box_w - 8.0, box_h - 16.0, 8.0

        # Screen glass backdrop
        if bezel != "minimal":
            cr.save()
            _rounded_rect_path(cr, scr_x, scr_y, scr_w, scr_h, scr_r)
            cr.set_source_rgba(0.03, 0.055, 0.048 if mood != "sleepy" else 0.068, 0.94 if bezel == "crt_chassis" else 0.72)
            cr.fill_preserve()
            cr.clip()

            # Graticule reticle grid
            if show_grid:
                cr.set_line_width(0.8)
                cr.set_source_rgba(r_col, g_col, b_col, 0.13)
                for gx in range(1, 6):
                    px = scr_x + scr_w * (gx / 6.0)
                    cr.move_to(px, scr_y)
                    cr.line_to(px, scr_y + scr_h)
                for gy in range(1, 4):
                    py = scr_y + scr_h * (gy / 4.0)
                    cr.move_to(scr_x, py)
                    cr.line_to(scr_x + scr_w, py)
                cr.stroke()
                # Center crosshair
                cr.set_source_rgba(r_col, g_col, b_col, 0.24)
                cr.move_to(scr_x, scr_y + scr_h * 0.5)
                cr.line_to(scr_x + scr_w, scr_y + scr_h * 0.5)
                cr.move_to(scr_x + scr_w * 0.5, scr_y)
                cr.line_to(scr_x + scr_w * 0.5, scr_y + scr_h)
                cr.stroke()

            # Subtle horizontal scanlines
            if scanlines:
                cr.set_line_width(1.0)
                cr.set_source_rgba(0.0, 0.0, 0.0, 0.18)
                sy = scr_y + 2.0
                while sy < scr_y + scr_h:
                    cr.move_to(scr_x, sy)
                    cr.line_to(scr_x + scr_w, sy)
                    sy += 3.5
                cr.stroke()
        else:
            cr.save()

        scx = scr_x + scr_w * 0.5
        scy = scr_y + scr_h * 0.5
        live_frame = None
        if self._audio_monitor is not None and callable(getattr(self._audio_monitor, "sample_window", None)):
            if tr_mode in ("live_audio", "waveform", "lissajous", "dual") or self.params.get("trace_mode") == "auto_mood":
                try:
                    live_frame = self._audio_monitor.sample_window(max_points=180)
                except Exception:
                    live_frame = None
        if isinstance(live_frame, dict) and float(live_frame.get("rms") or 0.0) <= 0.004:
            live_frame = None
        live_rms = float(live_frame.get("rms") or 0.0) if isinstance(live_frame, dict) else 0.0
        amp_scale = 1.0 + self.poke_impulse * 0.45 + self.talk_env * 0.35 + min(0.55, live_rms * 0.9)
        look_shift = self.look_x * 0.55

        def _stroke_trace(pts: List[Tuple[float, float]], col: Tuple[float, float, float], alpha_mul: float = 1.0) -> None:
            if len(pts) < 2:
                return
            cr_r, cr_g, cr_b = col
            for lw, al in (
                (7.5 * glow, 0.13 * glow * alpha_mul),
                (3.6 * glow, 0.34 * glow * alpha_mul),
                (1.7, 0.96 * alpha_mul),
            ):
                cr.new_path()
                px0 = scx + pts[0][0] * scr_w * 0.46
                py0 = scy + pts[0][1] * scr_h * 0.42
                cr.move_to(px0, py0)
                for nx, ny in pts[1:]:
                    cr.line_to(scx + nx * scr_w * 0.46, scy + ny * scr_h * 0.42)
                if lw < 2.0:
                    cr.set_source_rgba(min(1.0, cr_r + 0.42), min(1.0, cr_g + 0.42), min(1.0, cr_b + 0.42), min(1.0, al))
                else:
                    cr.set_source_rgba(cr_r, cr_g, cr_b, min(1.0, al))
                cr.set_line_width(lw)
                cr.stroke()

        if isinstance(live_frame, dict) and live_frame.get("points"):
            live_pts = list(live_frame["points"])
            if live_frame.get("mode") == "xy":
                if len(live_pts) > 40:
                    _stroke_trace(live_pts[: len(live_pts) // 2], (r_col, g_col, b_col), alpha_mul=0.35)
                _stroke_trace(live_pts, (r_col, g_col, b_col), alpha_mul=1.0)
            else:
                if tr_mode == "dual":
                    pts_b = compute_trace_points(self.phase * 1.15, mood=mood, talking=True, mode="lissajous", amp_scale=amp_scale * 0.65, phase_shift=-look_shift)
                    _stroke_trace(pts_b, (0.35, 0.88, 1.0) if (r_col, g_col, b_col) != (0.26, 0.90, 1.0) else (1.0, 0.76, 0.25), alpha_mul=0.45)
                _stroke_trace(live_pts, (r_col, g_col, b_col), alpha_mul=1.0)
        elif tr_mode == "dual":
            pts_a = compute_trace_points(self.phase, mood=mood, talking=talking, mode="waveform", amp_scale=amp_scale, phase_shift=look_shift)
            pts_b = compute_trace_points(self.phase * 1.15, mood=mood, talking=talking, mode="lissajous", amp_scale=amp_scale * 0.72, phase_shift=-look_shift)
            _stroke_trace(pts_b, (0.35, 0.88, 1.0) if (r_col, g_col, b_col) != (0.26, 0.90, 1.0) else (1.0, 0.76, 0.25), alpha_mul=0.55)
            _stroke_trace(pts_a, (r_col, g_col, b_col), alpha_mul=1.0)
        else:
            pts = compute_trace_points(self.phase, mood=mood, talking=talking, mode="waveform" if tr_mode == "live_audio" else tr_mode, amp_scale=amp_scale, phase_shift=look_shift)
            if talking:
                pts_echo = compute_trace_points(self.phase - 0.14, mood=mood, talking=talking, mode="waveform" if tr_mode == "live_audio" else tr_mode, amp_scale=amp_scale * 0.72, phase_shift=look_shift + 0.4)
                _stroke_trace(pts_echo, (r_col, g_col, b_col), alpha_mul=0.35)
            _stroke_trace(pts, (r_col, g_col, b_col), alpha_mul=0.72 if mood == "asleep" else 1.0)

        # Drifting zZz phosphor glyphs when fast asleep
        if mood == "asleep":
            cr.save()
            cr.select_font_face("monospace", 0, 1)
            for idx, ch in enumerate(("z", "Z", "z")):
                drift = (self.phase * 0.55 + idx * 0.34) % 1.0
                zx = scr_x + scr_w * (0.64 + 0.08 * idx + 0.03 * math.sin(drift * math.tau))
                zy = scr_y + scr_h * (0.58 - drift * 0.46)
                cr.set_font_size(9.5 + idx * 2.5)
                cr.set_source_rgba(r_col, g_col, b_col, (1.0 - drift) * 0.75)
                cr.move_to(zx, zy)
                cr.show_text(ch)
            cr.restore()

        # Subtle curved top glass reflection sheen
        if bezel != "minimal":
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.065)
            cr.rectangle(scr_x + 4.0 + self.look_x * 4.0, scr_y + 3.0, scr_w * 0.48, scr_h * 0.14)
            cr.fill()
            cr.restore()

            _rounded_rect_path(cr, scr_x, scr_y, scr_w, scr_h, scr_r)
            cr.set_line_width(1.6)
            cr.set_source_rgba(r_col, g_col, b_col, 0.36 if mood != "asleep" else 0.18)
            cr.stroke()
        else:
            cr.restore()

        cr.restore()


class Mesh3DEngine(SpriteEngineBase):
    """Lightweight real-time 3D mesh renderer (.glb / .obj) with mood-reactive spin & gaze."""

    engine_id = "mesh_3d"
    label = "3D Mesh Renderer (.glb / .obj)"
    uses_rig = False
    renders_procedural = True
    paper_shadow = False

    def __init__(self) -> None:
        self.spin_speed: float = 0.75
        self.pitch_deg: float = 12.0
        self.look_tracking: bool = True
        self.wireframe_edges: bool = False
        self.model_path: str = ""
        self.pack_dir: Optional[str] = None
        self.yaw: float = 0.0
        self.look_x: float = 0.0
        self.look_y: float = 0.0
        self.target_look_x: float = 0.0
        self.target_look_y: float = 0.0
        self._talk_squash: float = 0.0
        self.spin_boost: float = 0.0
        self._mesh_cache_key: Optional[str] = None
        self._mesh_obj: Any = None
        self._audio_monitor: Any = None

    def reset(self) -> None:
        self.yaw = 0.0
        self.look_x = 0.0
        self.look_y = 0.0
        self.target_look_x = 0.0
        self.target_look_y = 0.0
        self._talk_squash = 0.0
        self.spin_boost = 0.0

    def configure(self, params: Optional[Dict[str, Any]] = None) -> None:
        if not isinstance(params, dict):
            return
        if "spin_speed" in params:
            self.spin_speed = _clamp(float(params["spin_speed"]), -3.0, 3.0)
        if "pitch_deg" in params:
            self.pitch_deg = _clamp(float(params["pitch_deg"]), -45.0, 45.0)
        if "look_tracking" in params:
            self.look_tracking = bool(params["look_tracking"])
        if "wireframe_edges" in params:
            self.wireframe_edges = bool(params["wireframe_edges"])
        if "model_path" in params:
            val = str(params["model_path"] or "").strip()
            if val != self.model_path:
                self.model_path = val
                self._mesh_cache_key = None
        if "pack_dir" in params:
            val = str(params["pack_dir"] or "").strip()
            if val != (self.pack_dir or ""):
                self.pack_dir = val or None
                self._mesh_cache_key = None

    def set_look_target(self, nx: float, ny: float) -> None:
        tx = _clamp(float(nx), -1.0, 1.0)
        ty = _clamp(float(ny), -1.0, 1.0)
        if abs(tx - self.target_look_x) >= 0.03:
            self.target_look_x = tx
        if abs(ty - self.target_look_y) >= 0.03:
            self.target_look_y = ty

    def poke(self, fx: float = 0.0, fy: float = -120.0) -> None:
        delta = 4.2 if fx >= 0.0 else -4.2
        self.spin_boost = _clamp(self.spin_boost + delta, -6.0, 6.0)

    def trigger_spin(self, turns: float = 1.0) -> None:
        self.spin_boost = _clamp(self.spin_boost + float(turns or 1.0) * 6.0, -6.0, 6.0)

    def _resolve_mesh_path(self) -> Optional[Path]:
        if self.model_path:
            mp = Path(self.model_path).expanduser()
            if mp.is_file() and mp.suffix.lower() in (".glb", ".obj"):
                return mp
        if self.pack_dir:
            pdir = Path(self.pack_dir)
            if pdir.is_dir():
                for fixed in ("model.glb", "model.obj"):
                    cand = pdir / fixed
                    if cand.is_file():
                        return cand
                for pat in ("*.glb", "*.obj"):
                    matches = sorted(pdir.glob(pat))
                    if matches:
                        return matches[0]
        return None

    def _get_mesh(self) -> Any:
        from .mesh3d import create_demo_prism_mesh, load_mesh_3d

        target = self._resolve_mesh_path()
        cache_key = str(target) if target is not None else "__demo_prism__"
        if self._mesh_obj is not None and self._mesh_cache_key == cache_key:
            return self._mesh_obj
        if target is not None:
            try:
                self._mesh_obj = load_mesh_3d(target)
                self._mesh_cache_key = cache_key
                return self._mesh_obj
            except Exception:
                pass
        self._mesh_obj = create_demo_prism_mesh()
        self._mesh_cache_key = "__demo_prism__"
        return self._mesh_obj

    def step(self, dt: float, state_machine: Any, rig: Optional[Dict[str, Any]] = None) -> None:
        dt = _clamp(float(dt or 0.0), 0.0, 0.1)
        mood = (getattr(state_machine, "mood", "idle") or "idle").lower()
        speaking = bool(getattr(state_machine, "speaking", False))
        mouth_open = bool(getattr(state_machine, "talk_mouth_open", False))
        gaze_alpha = 1.0 - math.exp(-5.0 * dt)
        self.look_x += (self.target_look_x - self.look_x) * gaze_alpha
        self.look_y += (self.target_look_y - self.look_y) * gaze_alpha
        squash_target = 1.0 if (speaking and mouth_open) else 0.0
        self._talk_squash += (squash_target - self._talk_squash) * (1.0 - math.exp(-12.0 * dt))
        speed_mult = 1.0
        if mood == "asleep":
            speed_mult = 0.08
        elif mood == "sleepy":
            speed_mult = 0.28
        elif mood == "happy":
            speed_mult = 1.85
        elif mood == "thinking":
            speed_mult = 0.45
        elif mood == "alert":
            speed_mult = 1.4
        if speaking:
            speed_mult += 0.35
        self.yaw += (self.spin_speed * speed_mult + self.spin_boost) * dt
        self.spin_boost *= math.exp(-3.4 * dt)

    def draw_procedural(
        self,
        cr: Any,
        state_machine: Any,
        anchor_x: float,
        anchor_y: float,
        width: float,
        height: float,
    ) -> None:
        from .mesh3d import render_mesh_cairo

        mesh = self._get_mesh()
        t = float(getattr(state_machine, "elapsed_s", 0.0) or 0.0)
        mood = (getattr(state_machine, "mood", "idle") or "idle").lower()
        speaking = bool(getattr(state_machine, "speaking", False))
        mouth_open = bool(getattr(state_machine, "talk_mouth_open", False))

        sz = max(72.0, min(float(width), float(height)) * 0.94)
        bob = math.sin(t * 2.2) * (3.0 if mood != "asleep" else 1.0)
        hop = -abs(math.sin(t * 5.2)) * 8.0 if mood == "happy" else 0.0
        cx = float(anchor_x)
        cy = float(anchor_y) - sz * 0.50 + bob + hop

        yaw = self.yaw + (math.sin(t * 7.5) * 0.14 if speaking else 0.0)
        pitch = math.radians(self.pitch_deg)
        roll = 0.0
        scale_x = 1.0
        scale_y = 1.0

        if self.look_tracking and mood != "asleep":
            yaw += self.look_x * 0.24
            pitch += self.look_y * 0.14
        if mood == "thinking":
            roll = 0.14 + math.sin(t * 1.4) * 0.04
        elif mood == "sleepy":
            roll = -0.14
            pitch += 0.16
        elif mood == "asleep":
            roll = -0.34
            pitch += 0.24
            cy += sz * 0.10
        if self._talk_squash > 0.01:
            scale_x = 1.0 - 0.03 * self._talk_squash
            scale_y = 1.0 + 0.04 * self._talk_squash

        # Soft ground shadow
        cr.save()
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.24)
        cr.translate(float(anchor_x), float(anchor_y) - 4.0)
        cr.scale(1.0, 0.26)
        cr.arc(0.0, 0.0, sz * 0.36, 0.0, math.tau)
        cr.fill()
        cr.restore()

        render_mesh_cairo(
            cr,
            mesh,
            cx,
            cy,
            sz,
            yaw=yaw,
            pitch=pitch,
            roll=roll,
            scale_x=scale_x,
            scale_y=scale_y,
            wireframe=self.wireframe_edges,
        )


class VerletRibbonEngine(SpriteEngineBase):
    """6-node Verlet point-mass scarf, ribbon, cape, or cord attached to the character collar."""

    engine_id = "verlet_ribbon"
    label = "Verlet Ribbon / Scarf Physics"
    uses_rig = False
    renders_procedural = False
    paper_shadow = False

    _N_NODES = 6
    _COLOR_PRESETS = {
        "crimson": ((0.88, 0.24, 0.30), (0.99, 0.68, 0.56), (0.28, 0.08, 0.12)),
        "cyan": ((0.18, 0.72, 0.88), (0.72, 0.96, 1.0), (0.08, 0.20, 0.32)),
        "gold": ((0.94, 0.68, 0.18), (1.0, 0.93, 0.60), (0.34, 0.20, 0.06)),
        "violet": ((0.62, 0.34, 0.88), (0.88, 0.74, 1.0), (0.20, 0.10, 0.32)),
        "auto": ((0.16, 0.74, 0.86), (0.98, 0.36, 0.64), (0.12, 0.16, 0.26)),
    }

    def __init__(self) -> None:
        self.stiffness: float = 0.78
        self.wind: float = 0.22
        self.length: float = 1.0
        self.ribbon_style: str = "pixel_scarf"
        self.color_preset: str = "auto"
        self._seg_len: float = 14.0
        self._elapsed: float = 0.0
        self._ext_ax: float = 0.0
        self._ext_ay: float = 0.0
        self._lean_vel: float = 0.0
        self._lean: float = 0.0
        self._nodes: List[List[float]] = []
        self._prev_nodes: List[List[float]] = []
        self.reset()

    def reset(self) -> None:
        self._elapsed = 0.0
        self._ext_ax = 0.0
        self._ext_ay = 0.0
        self._lean_vel = 0.0
        self._lean = 0.0
        seg = self._seg_len * self.length
        self._nodes = [[float(i) * seg * 0.82, float(i) * seg * 0.56] for i in range(self._N_NODES)]
        self._prev_nodes = [[p[0], p[1]] for p in self._nodes]

    def configure(self, params: Optional[Dict[str, Any]] = None) -> None:
        if not isinstance(params, dict):
            return
        if "stiffness" in params and params["stiffness"] is not None:
            try:
                self.stiffness = _clamp(float(params["stiffness"]), 0.3, 1.0)
            except (TypeError, ValueError):
                pass
        if "wind" in params and params["wind"] is not None:
            try:
                self.wind = _clamp(float(params["wind"]), -1.0, 1.0)
            except (TypeError, ValueError):
                pass
        if "length" in params and params["length"] is not None:
            try:
                self.length = _clamp(float(params["length"]), 0.6, 1.6)
            except (TypeError, ValueError):
                pass
        if "ribbon_style" in params and params["ribbon_style"]:
            st = str(params["ribbon_style"]).strip().lower()
            if st in ("pixel_scarf", "flowing_ribbon", "cable_cord", "magic_cape"):
                self.ribbon_style = st
        if "color_preset" in params and params["color_preset"]:
            cp = str(params["color_preset"]).strip().lower()
            if cp in self._COLOR_PRESETS:
                self.color_preset = cp

    def inject_motion(self, dx: float, dy: float, dt: float = 0.033) -> None:
        scale = _clamp(0.45 / max(0.016, float(dt or 0.033)) * 0.033, 0.25, 1.6)
        self._ext_ax += _clamp(-float(dx) * 8.0 * scale, -260.0, 260.0)
        self._ext_ay += _clamp(-float(dy) * 5.0 * scale, -180.0, 180.0)
        self._lean_vel += _clamp(float(dx) * 0.025, -0.45, 0.45)

    def poke(self, fx: float = 0.0, fy: float = -120.0) -> None:
        for i in range(1, self._N_NODES):
            w = float(i) / float(self._N_NODES - 1)
            self._prev_nodes[i][0] -= _clamp(float(fx) * 0.04 * w, -14.0, 14.0)
            self._prev_nodes[i][1] -= _clamp(float(fy) * 0.04 * w, -14.0, 14.0)
        self._lean_vel += _clamp(float(fx) * 0.0018, -0.4, 0.4)

    def step(self, dt: float, state_machine: Any, rig: Optional[Dict[str, Any]] = None) -> None:
        dt = _clamp(float(dt or 0.0), 0.001, 0.08)
        self._elapsed += dt
        speaking = bool(getattr(state_machine, "speaking", False))
        mood = str(getattr(state_machine, "mood", "idle") or "idle").lower()

        # Gentle secondary lean spring on companion body
        spring_acc = -32.0 * self._lean - 7.5 * self._lean_vel
        self._lean_vel += spring_acc * dt
        self._lean = _clamp(self._lean + self._lean_vel * dt, -0.14, 0.14)

        breeze = self.wind * 210.0 + math.sin(self._elapsed * 2.4) * (45.0 + 95.0 * abs(self.wind))
        flutter_boost = 1.9 if speaking else (1.45 if mood in ("happy", "alert") else (0.35 if mood in ("sleepy", "asleep") else 1.0))
        gravity = 290.0 if self.ribbon_style != "cable_cord" else 420.0
        damping = 0.90 + 0.06 * self.stiffness

        self._nodes[0][0] = 0.0
        self._nodes[0][1] = 0.0
        self._prev_nodes[0][0] = 0.0
        self._prev_nodes[0][1] = 0.0

        dt2 = dt * dt
        for i in range(1, self._N_NODES):
            nx, ny = self._nodes[i]
            px, py = self._prev_nodes[i]
            vx = (nx - px) * damping
            vy = (ny - py) * damping
            phase = self._elapsed * (6.2 if speaking else 3.1) - i * 0.72
            ax = breeze + self._ext_ax + math.sin(phase) * 145.0 * flutter_boost * (i / float(self._N_NODES))
            ay = gravity + self._ext_ay + math.cos(phase * 1.3) * 48.0 * flutter_boost
            self._prev_nodes[i] = [nx, ny]
            self._nodes[i] = [nx + vx + ax * dt2, ny + vy + ay * dt2]

        self._ext_ax *= math.exp(-10.0 * dt)
        self._ext_ay *= math.exp(-10.0 * dt)

        seg_target = self._seg_len * self.length
        relax = 0.62 + 0.36 * self.stiffness
        for _ in range(4):
            self._nodes[0][0] = 0.0
            self._nodes[0][1] = 0.0
            for i in range(self._N_NODES - 1):
                x0, y0 = self._nodes[i]
                x1, y1 = self._nodes[i + 1]
                dx = x1 - x0
                dy = y1 - y0
                dist = math.hypot(dx, dy)
                if dist < 1e-4:
                    dx, dy, dist = seg_target, 0.0, seg_target
                diff = (dist - seg_target) / dist * relax
                if i == 0:
                    self._nodes[i + 1][0] -= dx * diff
                    self._nodes[i + 1][1] -= dy * diff
                else:
                    self._nodes[i][0] += dx * diff * 0.45
                    self._nodes[i][1] += dy * diff * 0.45
                    self._nodes[i + 1][0] -= dx * diff * 0.55
                    self._nodes[i + 1][1] -= dy * diff * 0.55

    def modify_pose(self, pose: Dict[str, Any], state_machine: Any) -> Dict[str, Any]:
        out = dict(pose)
        out["tilt_rad"] = float(out.get("tilt_rad", 0.0)) + self._lean * 0.55
        return out

    def draw_overlay(
        self,
        cr: Any,
        state_machine: Any,
        anchor_x: float,
        anchor_y: float,
        width: float,
        height: float,
    ) -> None:
        if len(self._nodes) < 2:
            return
        scale_u = _clamp(min(float(width), float(height)) / 220.0, 0.45, 2.2)
        ox = float(anchor_x) + float(width) * (0.09 if self.wind >= 0.0 else -0.09)
        oy = float(anchor_y) - float(height) * 0.34
        pts = [(ox + x * scale_u, oy + y * scale_u) for x, y in self._nodes]
        base_rgb, accent_rgb, outline_rgb = self._COLOR_PRESETS.get(self.color_preset, self._COLOR_PRESETS["auto"])

        cr.save()
        cr.set_line_cap(1)  # CAIRO_LINE_CAP_ROUND
        cr.set_line_join(1)  # CAIRO_LINE_JOIN_ROUND

        def _trace_chain() -> None:
            cr.move_to(pts[0][0], pts[0][1])
            for i in range(1, len(pts) - 1):
                mx = (pts[i][0] + pts[i + 1][0]) * 0.5
                my = (pts[i][1] + pts[i + 1][1]) * 0.5
                cr.curve_to(pts[i][0], pts[i][1], pts[i][0], pts[i][1], mx, my)
            cr.line_to(pts[-1][0], pts[-1][1])

        if self.ribbon_style == "pixel_scarf":
            for i in range(len(pts) - 1):
                x0, y0 = pts[i]
                x1, y1 = pts[i + 1]
                col = base_rgb if (i % 2 == 0) else accent_rgb
                w_seg = (11.5 + i * 0.6) * scale_u
                cr.set_line_width(w_seg + 3.2 * scale_u)
                cr.set_source_rgba(outline_rgb[0], outline_rgb[1], outline_rgb[2], 0.92)
                cr.move_to(x0, y0)
                cr.line_to(x1, y1)
                cr.stroke()
                cr.set_line_width(w_seg)
                cr.set_source_rgba(col[0], col[1], col[2], 0.96)
                cr.move_to(x0, y0)
                cr.line_to(x1, y1)
                cr.stroke()
            # Pixel tassel notches at tail tip
            tx, ty = pts[-1]
            for dtx in (-4.0, 0.0, 4.0):
                cr.set_source_rgba(1.0, 0.86, 0.28, 0.96)
                cr.rectangle(tx + dtx * scale_u - 1.8 * scale_u, ty - 1.0 * scale_u, 3.6 * scale_u, 6.2 * scale_u)
                cr.fill()
        elif self.ribbon_style == "cable_cord":
            _trace_chain()
            cr.set_line_width(6.2 * scale_u)
            cr.set_source_rgba(outline_rgb[0], outline_rgb[1], outline_rgb[2], 0.95)
            cr.stroke_preserve()
            cr.set_line_width(3.4 * scale_u)
            cr.set_source_rgba(0.26, 0.30, 0.38, 0.98)
            cr.stroke()
            tx, ty = pts[-1]
            cr.set_source_rgba(accent_rgb[0], accent_rgb[1], accent_rgb[2], 0.98)
            cr.arc(tx, ty, 3.8 * scale_u, 0, math.tau)
            cr.fill()
        elif self.ribbon_style == "magic_cape":
            left_pts = []
            right_pts = []
            for i, (px, py) in enumerate(pts):
                hw = (7.0 + i * 3.8) * scale_u
                left_pts.append((px - hw * 0.45, py + hw * 0.15))
                right_pts.append((px + hw, py - hw * 0.05))
            cr.move_to(left_pts[0][0], left_pts[0][1])
            for p in left_pts[1:]:
                cr.line_to(p[0], p[1])
            for p in reversed(right_pts):
                cr.line_to(p[0], p[1])
            cr.close_path()
            cr.set_source_rgba(base_rgb[0], base_rgb[1], base_rgb[2], 0.88)
            cr.fill_preserve()
            cr.set_line_width(2.6 * scale_u)
            cr.set_source_rgba(outline_rgb[0], outline_rgb[1], outline_rgb[2], 0.92)
            cr.stroke()
            _trace_chain()
            cr.set_line_width(2.2 * scale_u)
            cr.set_source_rgba(accent_rgb[0], accent_rgb[1], accent_rgb[2], 0.80)
            cr.stroke()
        else:  # flowing_ribbon
            _trace_chain()
            cr.set_line_width(11.0 * scale_u)
            cr.set_source_rgba(outline_rgb[0], outline_rgb[1], outline_rgb[2], 0.92)
            cr.stroke_preserve()
            cr.set_line_width(7.8 * scale_u)
            cr.set_source_rgba(base_rgb[0], base_rgb[1], base_rgb[2], 0.95)
            cr.stroke_preserve()
            cr.set_line_width(2.6 * scale_u)
            cr.set_source_rgba(accent_rgb[0], accent_rgb[1], accent_rgb[2], 0.92)
            cr.stroke()

        # Small pinned collar knot clasp
        cr.arc(ox, oy, 4.6 * scale_u, 0, math.tau)
        cr.set_source_rgba(outline_rgb[0], outline_rgb[1], outline_rgb[2], 0.94)
        cr.fill_preserve()
        cr.set_line_width(1.6 * scale_u)
        cr.set_source_rgba(accent_rgb[0], accent_rgb[1], accent_rgb[2], 0.98)
        cr.stroke()
        cr.restore()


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
    OscilloscopeCrtEngine,
    Mesh3DEngine,
    NoMotionEngine,
    FlipbookCelEngine,
    ComicSquashEngine,
    VerletRibbonEngine,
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
