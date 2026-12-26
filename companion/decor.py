"""Room 'Furnitures & Charms' (2.5D orbiting props) and DDLC-style bouncy mini-agent helpers."""

from __future__ import annotations

import math
from pathlib import Path
import random
from typing import Any, Dict, List, Optional, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ASSETS_DIR = _REPO_ROOT / "assets"
DEFAULT_ROOMS_DIR = Path.home() / ".config" / "ai_gimp_addons" / "rooms"

CHARM_CATALOG: List[Dict[str, Any]] = [
    {"id": "nano_banana", "label": "Orbiting Nano Banana Charm", "rgb": (1.0, 0.86, 0.25)},
    {"id": "qbist_prism", "label": "Qbist Prism Crystal", "rgb": (0.38, 0.88, 1.0)},
    {"id": "magic_wand", "label": "Black Magic Select Sparkle", "rgb": (0.76, 0.48, 1.0)},
    {"id": "depot_gear", "label": "GIMP Depot Wrench/Gear", "rgb": (0.62, 0.82, 0.96)},
    {"id": "audio_note", "label": "Chiptune Wave Note", "rgb": (1.0, 0.62, 0.28)},
]

FURNITURE_CATALOG: List[Dict[str, Any]] = [
    {"id": "easel", "label": "Mini Painting Easel", "slot": "left"},
    {"id": "coffee_mug", "label": "Steaming Studio Mug", "slot": "right"},
    {"id": "crt_monitor", "label": "Mini Cyber Terminal", "slot": "left"},
    {"id": "palette_tray", "label": "Paint Palette & Brushes", "slot": "right"},
    {"id": "photo_camera", "label": "Photo Camera (Cutout/Studio)", "slot": "right"},
    {"id": "synth_deck", "label": "Mini Cassette / Synth Deck", "slot": "left"},
    {"id": "godette_plush", "label": "Godette 3D Plushie (Spinning)", "slot": "right"},
]


def style_hint_for_app(app_id: Optional[str]) -> str:
    """Return decorative rendering theme matching the active app/room aesthetic."""
    key = (app_id or "gimp").strip().lower()
    if key == "gimp":
        return "sticker_cutout"
    if key == "krita":
        return "watercolor"
    if key == "inkscape":
        return "vector"
    if key in ("audacity", "lmms"):
        return "retro_audio"
    if key in ("firefox", "snap", "scratch", "turbowarp"):
        return "vector"
    return "cyber_neon"

MINI_AGENT_CATALOG: List[Dict[str, Any]] = [
    {"id": "helium_agent", "label": "Helium-tan", "pack": "helium_agent", "badge_rgb": (1.0, 0.82, 0.35)},
    {"id": "neon_agent", "label": "Neon-tan", "pack": "neon_agent", "badge_rgb": (0.30, 0.80, 0.98)},
    {"id": "sonnet_agent", "label": "Sonnet-chibi", "pack": "sonnet_agent", "badge_rgb": (0.95, 0.55, 0.45)},
    {"id": "nano_banana_helper", "label": "Nano Banana", "pack": "nano_banana_helper", "badge_rgb": (1.0, 0.90, 0.32)},
    {"id": "hydrogen_agent", "label": "Hydrogen (Legacy)", "pack": "hydrogen_agent", "badge_rgb": (0.62, 0.88, 1.0)},
]

_CHARM_MAP = {c["id"]: c for c in CHARM_CATALOG}
_FURNITURE_MAP = {f["id"]: f for f in FURNITURE_CATALOG}
_AGENT_MAP = {a["id"]: a for a in MINI_AGENT_CATALOG}


def resolve_decor_asset_path(
    kind: str,
    item_id: str,
    app_id: Optional[str] = None,
    state: str = "idle",
    assets_dir: Optional[Path] = None,
    rooms_dir: Optional[Path] = None,
) -> Optional[Path]:
    """Locate drop-in custom PNG for charms, furniture, or mini-agent chibi sprites."""
    a_dir = Path(assets_dir) if assets_dir is not None else DEFAULT_ASSETS_DIR
    r_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    clean_kind = (kind or "").strip().lower()
    clean_id = (item_id or "").strip().lower()
    clean_app = (app_id or "").strip().lower()

    if clean_kind in ("charms", "furniture"):
        candidates: List[Path] = []
        if clean_app:
            candidates.append(r_dir / clean_app / "decor" / clean_kind / f"{clean_id}.png")
            candidates.append(r_dir / clean_app / "decor" / f"{clean_id}.png")
        candidates.append(a_dir / "decor" / clean_kind / f"{clean_id}.png")
        candidates.append(a_dir / "decor" / f"{clean_id}.png")
        if clean_kind == "charms" and clean_id == "nano_banana":
            candidates.append(a_dir / "nano_banana_helper" / "idle.png")
        for cand in candidates:
            if cand.is_file():
                return cand
        return None

    if clean_kind == "mini_agents":
        agent_info = _AGENT_MAP.get(clean_id)
        pack_name = agent_info["pack"] if agent_info else clean_id
        clean_state = (state or "idle").strip().lower() or "idle"
        candidates = []
        if clean_app:
            candidates.append(r_dir / clean_app / "decor" / "mini_agents" / f"{clean_id}_{clean_state}.png")
            candidates.append(r_dir / clean_app / "decor" / "mini_agents" / f"{clean_id}.png")
        candidates.append(a_dir / pack_name / f"{clean_state}.png")
        if clean_state != "idle":
            candidates.append(a_dir / pack_name / "idle.png")
        for cand in candidates:
            if cand.is_file():
                return cand
        return None

    return None


def resolve_decor_mesh_path(
    kind: str,
    item_id: str,
    app_id: Optional[str] = None,
    assets_dir: Optional[Path] = None,
    rooms_dir: Optional[Path] = None,
) -> Optional[Path]:
    """Locate optional drop-in 3D mesh (.glb / .obj) for live spinning decor props."""
    a_dir = Path(assets_dir) if assets_dir is not None else DEFAULT_ASSETS_DIR
    r_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    clean_kind = (kind or "").strip().lower()
    clean_id = (item_id or "").strip().lower()
    clean_app = (app_id or "").strip().lower()
    if clean_kind not in ("charms", "furniture"):
        return None
    for ext in (".glb", ".obj"):
        candidates: List[Path] = []
        if clean_app:
            candidates.append(r_dir / clean_app / "decor" / clean_kind / f"{clean_id}{ext}")
            candidates.append(r_dir / clean_app / "decor" / f"{clean_id}{ext}")
        candidates.append(a_dir / "decor" / clean_kind / f"{clean_id}{ext}")
        candidates.append(a_dir / "decor" / f"{clean_id}{ext}")
        for cand in candidates:
            if cand.is_file():
                return cand
    return None


def _pick_agent_for_model(model_name: str) -> str:
    low = (model_name or "").lower()
    if "helium" in low:
        return "helium_agent"
    if "neon" in low:
        return "neon_agent"
    if "sonnet" in low or "claude" in low:
        return "sonnet_agent"
    if "hydrogen" in low:
        return "hydrogen_agent"
    if "banana" in low or "image" in low:
        return "nano_banana_helper"
    return "helium_agent"


class RoomDecorStage:
    """UI-agnostic controller for 2.5D orbiting charms, grounded furniture, and DDLC mini-agents."""

    def __init__(
        self,
        app_id: str = "gimp",
        assets_dir: Optional[Path] = None,
        rooms_dir: Optional[Path] = None,
        rng: Optional[random.Random] = None,
    ):
        self.app_id = (app_id or "gimp").strip().lower()
        self.assets_dir = Path(assets_dir) if assets_dir is not None else DEFAULT_ASSETS_DIR
        self.rooms_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
        self._rng = rng or random.Random()

        self.pinned_charms: List[str] = []
        self.pinned_furniture: List[str] = []
        self.pinned_agents: List[str] = []
        self.auto_hook_agents: bool = True

        self.temp_charms: Dict[str, float] = {}
        self.temp_agents: Dict[str, Dict[str, Any]] = {}
        self.agent_phys: Dict[str, Dict[str, float]] = {}
        self.nano_banana_target_agent: Optional[str] = None
        self.elapsed_s: float = 0.0

    def sync_from_decor(self, decor: Optional[Dict[str, Any]], app_id: Optional[str] = None) -> None:
        if app_id is not None:
            self.app_id = (app_id or "gimp").strip().lower()
        d = decor if isinstance(decor, dict) else {}
        self.pinned_charms = [cid for cid in (d.get("charms") or []) if cid in _CHARM_MAP]
        self.pinned_furniture = [fid for fid in (d.get("furniture") or []) if fid in _FURNITURE_MAP]
        self.pinned_agents = [aid for aid in (d.get("orbiting_helpers") or []) if aid in _AGENT_MAP]
        self.auto_hook_agents = bool(d.get("auto_hook_agents", True))
        for aid in self.pinned_agents:
            self._ensure_agent_phys(aid)

    def _ensure_agent_phys(self, agent_id: str) -> Dict[str, float]:
        if agent_id not in self.agent_phys:
            self.agent_phys[agent_id] = {
                "hop_y": 0.0,
                "hop_vel": -130.0,
                "hop_timer": self._rng.uniform(2.5, 6.0),
                "phase": self._rng.uniform(0.0, math.tau),
                "tilt": 0.0,
                "squash": 1.0,
            }
        return self.agent_phys[agent_id]

    def _active_charms(self) -> List[str]:
        seen = set()
        out: List[str] = []
        for cid in list(self.pinned_charms) + list(self.temp_charms.keys()):
            if cid in _CHARM_MAP and cid not in seen:
                seen.add(cid)
                out.append(cid)
        return out

    def _active_agents(self) -> List[str]:
        seen = set()
        out: List[str] = []
        for aid in list(self.pinned_agents) + list(self.temp_agents.keys()):
            if aid in _AGENT_MAP and aid not in seen:
                seen.add(aid)
                out.append(aid)
        return out

    def has_active_decor(self) -> bool:
        return bool(self._active_charms() or self.pinned_furniture or self._active_agents())

    def trigger_activity(
        self,
        agent_id: Optional[str] = None,
        charm_id: Optional[str] = None,
        badge: str = "",
        state: str = "thinking",
        duration_s: float = 18.0,
    ) -> None:
        exp = self.elapsed_s + max(1.0, float(duration_s))
        if charm_id and charm_id in _CHARM_MAP:
            self.temp_charms[charm_id] = max(self.temp_charms.get(charm_id, 0.0), exp)
            if charm_id == "nano_banana" and agent_id and agent_id != "nano_banana_helper" and agent_id in _AGENT_MAP:
                self.nano_banana_target_agent = agent_id
        if agent_id and agent_id in _AGENT_MAP:
            self.temp_agents[agent_id] = {
                "badge": str(badge or "")[:14],
                "state": str(state or "idle").strip().lower(),
                "expire_s": exp,
            }
            phys = self._ensure_agent_phys(agent_id)
            phys["hop_vel"] = -155.0

    def trigger_hook_event(self, payload: Dict[str, Any]) -> None:
        if not self.auto_hook_agents or not isinstance(payload, dict):
            return
        event = str(payload.get("hookEventName") or payload.get("event") or "").strip()
        model_name = str(payload.get("modelName") or "")
        agent_id = _pick_agent_for_model(model_name)

        if event == "PreInvocation":
            badge = "Plan" if payload.get("planMode") else "Work"
            self.trigger_activity(agent_id=agent_id, badge=badge, state="thinking", duration_s=24.0)
        elif event == "PostToolUse":
            tool_name = str(payload.get("toolName") or payload.get("tool") or "").lower()
            if any(k in tool_name for k in ("image", "banana", "generate", "sprite")):
                target_agent = agent_id if (model_name and agent_id in _AGENT_MAP) else "nano_banana_helper"
                self.trigger_activity(
                    agent_id=target_agent,
                    charm_id="nano_banana",
                    badge="Art",
                    state="happy",
                    duration_s=16.0,
                )
            elif any(k in tool_name for k in ("edit", "write")):
                self.trigger_activity(agent_id=agent_id, badge="Edit", state="thinking", duration_s=16.0)
            elif any(k in tool_name for k in ("run", "command", "bash")):
                self.trigger_activity(agent_id=agent_id, badge="Run", state="thinking", duration_s=16.0)
            else:
                self.trigger_activity(agent_id=agent_id, badge="Tool", state="thinking", duration_s=14.0)
        elif event == "Stop":
            self.trigger_activity(agent_id=agent_id, badge="Done!", state="happy", duration_s=10.0)

    def trigger_demo_hop(self) -> None:
        active = self._active_agents()
        if not active:
            self.trigger_activity(
                agent_id="helium_agent",
                charm_id="nano_banana",
                badge="Hi!",
                state="happy",
                duration_s=8.0,
            )
            return
        if not self._active_charms():
            self.trigger_activity(charm_id="nano_banana", duration_s=8.0)
        for aid in active:
            phys = self._ensure_agent_phys(aid)
            phys["hop_vel"] = -165.0

    def step(self, dt: float) -> None:
        dt = max(0.0, min(0.1, float(dt)))
        self.elapsed_s += dt

        self.temp_charms = {k: v for k, v in self.temp_charms.items() if v > self.elapsed_s}
        self.temp_agents = {k: v for k, v in self.temp_agents.items() if v["expire_s"] > self.elapsed_s}
        if "nano_banana" not in self.temp_charms and self.nano_banana_target_agent not in self.pinned_agents:
            self.nano_banana_target_agent = None

        for aid in self._active_agents():
            phys = self._ensure_agent_phys(aid)
            phys["hop_timer"] -= dt
            if phys["hop_timer"] <= 0.0:
                phys["hop_vel"] = -130.0 - self._rng.uniform(0.0, 25.0)
                phys["hop_timer"] = self._rng.uniform(3.5, 7.5)

            if phys["hop_y"] < 0.0 or phys["hop_vel"] < 0.0:
                phys["hop_vel"] += 680.0 * dt
                phys["hop_y"] += phys["hop_vel"] * dt
                if phys["hop_y"] >= 0.0:
                    phys["hop_y"] = 0.0
                    phys["hop_vel"] = 0.0

            phys["tilt"] = math.sin(self.elapsed_s * 2.4 + phys["phase"]) * 0.05
            phys["squash"] = max(0.88, min(1.12, 1.0 - phys["hop_y"] * 0.005))

    def compute_render_plan(
        self,
        anchor_x: float,
        anchor_y: float,
        mascot_w: float,
        mascot_h: float,
    ) -> Dict[str, List[Dict[str, Any]]]:
        behind: List[Dict[str, Any]] = []
        front: List[Dict[str, Any]] = []

        mini_agents: List[Dict[str, Any]] = []
        agent_pos_map: Dict[str, Dict[str, Any]] = {}
        active_agents = self._active_agents()
        side_offsets = (-1.0, 1.0, -1.42, 1.42, -1.8)
        for idx, aid in enumerate(active_agents):
            info = _AGENT_MAP[aid]
            phys = self._ensure_agent_phys(aid)
            temp_info = self.temp_agents.get(aid) or {}
            st = temp_info.get("state") or "idle"
            badge = temp_info.get("badge") or ""
            mult = side_offsets[idx % len(side_offsets)]
            ax = anchor_x + mult * (mascot_w * 0.44)
            ay = anchor_y - 2.0 + phys["hop_y"]
            sprite_path = resolve_decor_asset_path(
                "mini_agents",
                aid,
                self.app_id,
                state=st,
                assets_dir=self.assets_dir,
                rooms_dir=self.rooms_dir,
            )
            ag_entry = {
                "agent_id": aid,
                "x": ax,
                "y": ay,
                "size": 62,
                "tilt": phys["tilt"],
                "scale_x": 1.0 / phys["squash"],
                "scale_y": phys["squash"],
                "sprite_path": sprite_path,
                "badge_text": badge,
                "badge_rgb": info["badge_rgb"],
            }
            mini_agents.append(ag_entry)
            agent_pos_map[aid] = ag_entry

        charms = self._active_charms()
        if charms:
            rx = max(64.0, mascot_w * 0.48)
            ry = max(16.0, mascot_h * 0.14)
            center_y = anchor_y - mascot_h * 0.52
            n = len(charms)
            for idx, cid in enumerate(charms):
                info = _CHARM_MAP[cid]
                angle = self.elapsed_s * 1.45 + idx * (math.tau / n)
                z = math.sin(angle)
                scale = 0.78 + 0.30 * ((z + 1.0) * 0.5)
                is_chibi = cid == "nano_banana"
                orbit_target = "mascot"
                t_ag = (
                    agent_pos_map.get(self.nano_banana_target_agent)
                    if is_chibi and self.nano_banana_target_agent and self.nano_banana_target_agent != "nano_banana_helper"
                    else None
                )
                if t_ag is not None:
                    orbit_target = t_ag["agent_id"]
                    cx = t_ag["x"] + math.cos(angle * 1.25) * 36.0
                    cy = (t_ag["y"] - t_ag["size"] * 0.55) + z * 11.0 + math.sin(self.elapsed_s * 2.8 + idx) * 2.5
                    base_sz = 30.0
                else:
                    cx = anchor_x + math.cos(angle) * rx
                    cy = center_y + z * ry + math.sin(self.elapsed_s * 2.6 + idx) * 3.5
                    base_sz = 36.0 if is_chibi else 28.0
                entry = {
                    "id": cid,
                    "x": cx,
                    "y": cy,
                    "size": base_sz * scale,
                    "scale": scale,
                    "z": z,
                    "rgb": info["rgb"],
                    "is_chibi": is_chibi,
                    "orbit_target": orbit_target,
                    "asset_path": resolve_decor_asset_path(
                        "charms", cid, self.app_id, assets_dir=self.assets_dir, rooms_dir=self.rooms_dir
                    ),
                }
                if z < 0.0:
                    behind.append(entry)
                else:
                    front.append(entry)
            behind.sort(key=lambda e: e["z"])
            front.sort(key=lambda e: e["z"])

        furn_style = style_hint_for_app(self.app_id)
        furniture: List[Dict[str, Any]] = []
        left_idx = 0
        right_idx = 0
        for fid in self.pinned_furniture:
            info = _FURNITURE_MAP[fid]
            if info["slot"] == "left":
                fx = anchor_x - mascot_w * 0.47 - left_idx * 26.0
                left_idx += 1
            else:
                fx = anchor_x + mascot_w * 0.47 + right_idx * 26.0
                right_idx += 1
            furniture.append(
                {
                    "id": fid,
                    "x": fx,
                    "y": anchor_y - 4.0,
                    "size": 40.0,
                    "style_hint": furn_style,
                    "asset_path": resolve_decor_asset_path(
                        "furniture", fid, self.app_id, assets_dir=self.assets_dir, rooms_dir=self.rooms_dir
                    ),
                    "mesh_path": resolve_decor_mesh_path(
                        "furniture", fid, self.app_id, assets_dir=self.assets_dir, rooms_dir=self.rooms_dir
                    ),
                    "spin_angle": self.elapsed_s * 1.15,
                }
            )

        return {
            "behind": behind,
            "front": front,
            "furniture": furniture,
            "mini_agents": mini_agents,
        }
