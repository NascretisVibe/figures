"""UI-agnostic Modular Interactive 2D Room Stage (flat 2.5D layered diorama).

Provides 4 visual layers without importing GTK:
  Layer 0: Backdrop (wallpaper PNG or procedural Cairo palette + circadian window tint)
  Layer 1: Back furniture (cozy grounded decor: lamp, bookshelf, pinboard, plant, rug, etc.)
  Layer 2: Optional visiting guest companion (Tomodachi Life-style side-stage visit)
  Layer 3: Foreground interactive tool props with Souptoys drag/toss physics,
           live tool bindings, and opt-in Pokémon-Amie keep-away reactions.
"""

from __future__ import annotations

import datetime
import math
from pathlib import Path
import random
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .commissions import active_xp_cap_for, load_player_sanctuary

# Bridge-backed props that show a small top-right warning badge until setup/live.
PROP_BRIDGE_MAP: Dict[str, str] = {
    "mini_browser": "firefox",
    "jd_tray": "jdownloader",
    "tas_stopwatch": "libtas",
    "blender_monkey": "blender",
    "godot_gear": "godot",
    "scratch_blocks": "scratch",
    "audio_scope": "audacity",
    "synth_deck": "lmms",
    "cachy_fan": "cachyos",
    "vector_nib": "inkscape",
    "easel": "gimp",
    "palette_tray": "krita",
    "git_terminal_desk": "github_copilot",
    "obsidian_crystal_shelf": "obsidian",
    "film_reel_rack": "video_player",
    "pixel_tablet": "libresprite",
    "kdenlive_clapper": "kdenlive",
    "steam_parcel_box": "steam",
    "steam_deck_dock": "steam",
}


def prop_needs_setup(
    prop_id: str,
    live_states: Optional[Dict[str, Any]] = None,
    cache: Optional[Dict[str, Any]] = None,
    now_s: float = 0.0,
    ttl_s: float = 20.0,
) -> Tuple[bool, str]:
    """Return ``(needs_setup, status)`` for bridge-backed room props (cached cleanly)."""
    target_app = PROP_BRIDGE_MAP.get(str(prop_id or "").strip().lower())
    if not target_app:
        return False, ""
    live = (live_states or {}).get(target_app) if isinstance(live_states, dict) else None
    has_live = isinstance(live, dict) and bool(live)
    if has_live:
        if isinstance(cache, dict):
            cache[target_app] = (float(now_s), False, "live")
        return False, "live"
    if isinstance(cache, dict) and target_app in cache:
        ts_c, need_c, st_c = cache[target_app]
        if (float(now_s) - float(ts_c)) < float(ttl_s):
            return bool(need_c), str(st_c)
    try:
        from .bridge_setup import inspect_bridge_setup

        info = inspect_bridge_setup(target_app, live_state=live)
        has_br = bool(info.get("has_bridge", False))
        st = str(info.get("status") or "")
        need = bool(has_br and st not in ("live", "installed", "not_required"))
    except Exception:
        need, st = False, ""
    if isinstance(cache, dict):
        cache[target_app] = (float(now_s), need, st)
    return need, st


FURNITURE_WEIGHT_PRESETS: Dict[str, Dict[str, Any]] = {
    "plush": {
        "label": "Plush / Bouncy",
        "mass": 0.65,
        "gravity_mult": 0.78,
        "restitution": 0.66,
        "friction": 0.86,
        "throw_mult": 1.10,
        "spin_mult": 1.30,
        "bonk_speed": 220.0,
    },
    "light": {
        "label": "Light / Zippy",
        "mass": 0.70,
        "gravity_mult": 0.90,
        "restitution": 0.48,
        "friction": 0.88,
        "throw_mult": 1.18,
        "spin_mult": 1.25,
        "bonk_speed": 170.0,
    },
    "medium": {
        "label": "Medium (Default)",
        "mass": 1.0,
        "gravity_mult": 1.0,
        "restitution": 0.42,
        "friction": 0.78,
        "throw_mult": 1.0,
        "spin_mult": 1.0,
        "bonk_speed": 180.0,
    },
    "heavy": {
        "label": "Heavy / Solid",
        "mass": 2.60,
        "gravity_mult": 1.38,
        "restitution": 0.14,
        "friction": 0.52,
        "throw_mult": 0.42,
        "spin_mult": 0.30,
        "bonk_speed": 135.0,
    },
}

DEFAULT_PROP_WEIGHTS: Dict[str, str] = {
    "beanbag_chair": "plush",
    "cozy_rug": "plush",
    "godette_plush": "plush",
    "octocat_plush": "plush",
    "coffee_mug": "light",
    "palette_tray": "light",
    "pixel_tablet": "light",
    "architect_blueprint_scroll": "light",
    "kdenlive_clapper": "light",
    "tas_stopwatch": "light",
    "vector_nib": "light",
    "gamepad_cart": "light",
    "photo_camera": "light",
    "arcade_cabinet": "heavy",
    "bookshelf_rag": "heavy",
    "corridor_card_table": "heavy",
    "commission_board": "heavy",
    "git_terminal_desk": "heavy",
    "obsidian_crystal_shelf": "heavy",
    "film_reel_rack": "heavy",
    "steam_parcel_box": "heavy",
    "backlog_shelf": "heavy",
    "cc0_cabin_shelf": "heavy",
    "cc0_cabin_table": "heavy",
    "cc0_pixel_table": "heavy",
    "cc0_scifi_chair": "heavy",
    "cc0_scifi_screen": "heavy",
    "crt_monitor": "heavy",
    "synth_deck": "heavy",
    "easel": "heavy",
}


def resolve_prop_weight(
    prop_id: str,
    overrides: Optional[Dict[str, str]] = None,
) -> Tuple[str, Dict[str, Any]]:
    """Return ``(tier_id, physics_dict)`` for a furniture/prop id."""
    pid = str(prop_id or "").strip().lower()
    tier = ""
    if isinstance(overrides, dict):
        cand = str(overrides.get(pid) or "").strip().lower()
        if cand in FURNITURE_WEIGHT_PRESETS:
            tier = cand
    if not tier:
        tier = DEFAULT_PROP_WEIGHTS.get(pid, "medium")
    return tier, FURNITURE_WEIGHT_PRESETS[tier]
from .decor import (
    DEFAULT_ASSETS_DIR,
    DEFAULT_ROOMS_DIR,
    FURNITURE_CATALOG,
    FURNITURE_STYLE_CATALOG,
    WALLPAPER_CATALOG,
    default_wallpaper_for_app,
    get_unlocked_room_items,
    list_custom_furniture,
    resolve_decor_asset_path,
    resolve_decor_mesh_path,
    resolve_furniture_style,
    resolve_prop_for_tool,
    resolve_wallpaper_path,
    style_hint_for_app,
)
from .profiles import get_companion_siblings, get_profile, resolve_character_style_dir

_FURN_MAP: Dict[str, Dict[str, Any]] = {f["id"]: f for f in FURNITURE_CATALOG}
_WP_MAP: Dict[str, Dict[str, Any]] = {w["id"]: w for w in WALLPAPER_CATALOG}
_FURN_STYLE_IDS = frozenset(s["id"] for s in FURNITURE_STYLE_CATALOG)

_BACK_SLOTS_X: Tuple[float, ...] = (0.14, 0.86, 0.28, 0.72, 0.08, 0.92, 0.38, 0.62)
_GRAVITY_PX_S2 = 920.0
_FLOOR_RESTITUTION = 0.48
_FLOOR_FRICTION = 0.78
_WALL_RESTITUTION = 0.55
_MAX_THROW_SPEED = 620.0
_KEEP_AWAY_INTERRUPT_S = 2.2

_KEEPAWAY_LINES: Dict[str, Tuple[str, ...]] = {
    "firefox": ("Hey! I was literally reading that tab!", "Give my mini browser back!"),
    "cachyos": ("Bro stop stealing the fan, temps are climbing.", "Hands off the terminal!"),
    "godot": ("My scene node! Don't dangle that!", "Hey, careful with the gear!"),
    "scratch": ("Whoa—my blocks! Put 'em back!", "Hey, that's my script stack!"),
    "snap": ("Hey! I was building a lambda with those!", "Put the blocks down!"),
    "libtas": ("NOOO my frame counter! That's a rerecord!", "Hey! Don't drop the stopwatch!"),
    "blender": ("Careful! Don't mess up my topology!", "Give Suzanne back!"),
    "pepako_puppet": ("Ooh, careful with the cutting mat!", "Hey, I need those scissors to wire that up!"),
    "_default": ("Hey! I was using that!", "Give that back, I need it!", "Whoa, careful with my prop!"),
}


def circadian_phase_for_hour(hour: Optional[int] = None) -> Dict[str, Any]:
    """Return subtle time-of-day sky tint and warm lamp glow intensity."""
    h = int(datetime.datetime.now().hour if hour is None else hour) % 24
    if 5 <= h < 8:
        return {"phase": "dawn", "overlay_rgba": (1.0, 0.78, 0.56, 0.09), "lamp_glow": 0.35, "window_rgb": (0.98, 0.74, 0.62)}
    if 8 <= h < 17:
        return {"phase": "day", "overlay_rgba": (1.0, 1.0, 0.96, 0.0), "lamp_glow": 0.0, "window_rgb": (0.58, 0.84, 0.98)}
    if 17 <= h < 20:
        return {"phase": "sunset", "overlay_rgba": (0.98, 0.56, 0.36, 0.12), "lamp_glow": 0.55, "window_rgb": (0.96, 0.58, 0.42)}
    return {"phase": "night", "overlay_rgba": (0.08, 0.12, 0.28, 0.26), "lamp_glow": 0.95, "window_rgb": (0.12, 0.16, 0.36)}


def pick_visit_candidate(
    app_id: str,
    corridor_partners: Sequence[str] = (),
    rng: Optional[random.Random] = None,
) -> str:
    """Pick a friendly companion to drop into ``app_id``'s room (siblings & corridor partners first)."""
    clean = (app_id or "gimp").strip().lower()
    pool: List[str] = []
    for p in corridor_partners or ():
        pc = str(p or "").strip().lower()
        if pc and pc != clean and pc not in pool:
            pool.append(pc)
    for sib in get_companion_siblings(clean, limit=6):
        if sib != clean and sib not in pool:
            pool.append(sib)
    if not pool:
        fallbacks = ["pepako_puppet", "gimp", "krita", "firefox", "cachyos", "godot", "scratch"]
        pool = [f for f in fallbacks if f != clean]
    chooser = rng or random
    return chooser.choice(pool)


def _bond_level(xp: int) -> Tuple[int, int, int]:
    """Return (level, xp_in_level, next_level_xp_span) from cumulative room bond XP."""
    clean = max(0, int(xp or 0))
    span = 25
    lvl = (clean // span) + 1
    return lvl, clean % span, span


_GUEST_BANTER_PAIRS: Dict[Tuple[str, str], Tuple[str, str]] = {
    ("gimp", "krita"): ("Nice brush jitter!", "Hehe, try flipping the canvas too!"),
    ("krita", "gimp"): ("Wilber, still rocking layer masks?", "Always—non-destructive or bust!"),
    ("snap", "scratch"): ("Need a custom lambda block?", "Whoa, calm down Alonzo, we keep it simple!"),
    ("scratch", "snap"): ("Check out this clone loop!", "Ooh, I could wrap that in map/keep!"),
    ("audacity", "lmms"): ("Got a fresh stem to normalize?", "Sending a bass loop right over!"),
    ("firefox", "cachyos"): ("Tabs are totally under control.", "Sure, Kit, your RAM says otherwise."),
    ("blender", "godot"): ("Low-poly .glb exported clean!", "Importing into the scene tree now!"),
}


def guest_banter_lines(host_app_id: str, guest_app_id: str) -> Tuple[str, str]:
    """Return a crisp 2-beat offline banter pair (host_line, guest_line)."""
    h = (host_app_id or "gimp").strip().lower()
    g = (guest_app_id or "pepako_puppet").strip().lower()
    if (h, g) in _GUEST_BANTER_PAIRS:
        return _GUEST_BANTER_PAIRS[(h, g)]
    if (g, h) in _GUEST_BANTER_PAIRS:
        g_line, h_line = _GUEST_BANTER_PAIRS[(g, h)]
        return h_line, g_line
    h_name = get_profile(h).get("mascot_name", h)
    g_name = get_profile(g).get("mascot_name", g)
    return (
        f"Oh hey {g_name}, pull up a cushion!",
        f"Just swinging by {h_name}'s room to check in!",
    )


class InteractiveRoomStage:
    """Stateful 2D layered diorama stage with Souptoys drag physics, keep-away, and guest visits."""

    def __init__(
        self,
        app_id: str = "gimp",
        assets_dir: Optional[Path] = None,
        rooms_dir: Optional[Path] = None,
        rng: Optional[random.Random] = None,
        on_keepaway_complaint: Optional[Callable[[str, str], None]] = None,
        on_playful_interrupt: Optional[Callable[[str, str, str], None]] = None,
        on_prop_activated: Optional[Callable[[str], None]] = None,
        on_prop_bonk: Optional[Callable[[str, str, str], None]] = None,
        on_guest_clicked: Optional[Callable[[str, str], None]] = None,
    ):
        self.app_id = (app_id or "gimp").strip().lower()
        self.assets_dir = Path(assets_dir) if assets_dir is not None else DEFAULT_ASSETS_DIR
        self.rooms_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
        self._rng = rng or random.Random()
        self.on_keepaway_complaint = on_keepaway_complaint
        self.on_playful_interrupt = on_playful_interrupt
        self.on_prop_activated = on_prop_activated
        self.on_prop_bonk = on_prop_bonk
        self.on_guest_clicked = on_guest_clicked

        self.enabled: bool = False
        self.room_25d_enabled: bool = True
        self.empty_room_walkin: bool = False
        self.design_mode: bool = False
        self.mascot_depth_z: float = 0.58
        self.mascot_target_z: float = 0.58
        self.presence_phase: str = "present"  # empty | entering | present | leaving
        self.presence_progress: float = 1.0
        self.presence_side: int = -1
        self.on_presence_left: Optional[Callable[[], None]] = None
        self._bridge_setup_cache: Dict[str, Any] = {}
        self.hovered_prop: Optional[Dict[str, Any]] = None
        self.hovering_empty: bool = False
        self.wallpaper_id: str = "auto"
        self.furniture_style: str = "auto"
        self.playful_interrupt: bool = False
        self.guest_visits_enabled: bool = True
        self.bond_xp: int = 0
        self.back_decor_ids: List[str] = ["desk_plant", "desk_lamp"]
        self.pinned_fore_prop_ids: List[str] = []
        self.back_positions: Dict[str, List[float]] = {}
        self.fore_positions: Dict[str, List[float]] = {}
        self.nailed_props: List[str] = []
        self.prop_weights: Dict[str, str] = {}
        self.system_load: float = 0.0

        self.stage_w: float = 340.0
        self.stage_h: float = 290.0
        self.anchor_x: float = 170.0
        self.anchor_y: float = 278.0
        self.mascot_w: float = 190.0
        self.mascot_h: float = 200.0
        self.elapsed_s: float = 0.0

        # Active foreground physics bodies keyed by prop_id
        self.props: Dict[str, Dict[str, Any]] = {}
        self.dragging_prop_id: Optional[str] = None
        self.dragging_back_id: Optional[str] = None
        self._press_origin: Tuple[float, float] = (0.0, 0.0)
        self._drag_moved_px: float = 0.0
        self._drag_offset: Tuple[float, float] = (0.0, 0.0)
        self._drag_hist: List[Tuple[float, float, float]] = []
        self.gaze_target_norm: Optional[Tuple[float, float]] = None

        # Guest companion visit state
        self.guest: Optional[Dict[str, Any]] = None

    def set_system_load(self, load_norm: float) -> None:
        """Update normalized system load (0.0..1.0) for ambient window/backdrop tint."""
        self.system_load = max(0.0, min(1.0, float(load_norm or 0.0)))

    def _furn_lookup(self) -> Dict[str, Dict[str, Any]]:
        merged = dict(_FURN_MAP)
        for item in list_custom_furniture(self.app_id, rooms_dir=self.rooms_dir):
            merged[item["id"]] = item
        return merged

    def sync_from_decor(self, decor: Optional[Dict[str, Any]], app_id: Optional[str] = None) -> None:
        if app_id is not None:
            new_app = (app_id or "gimp").strip().lower()
            if new_app != self.app_id:
                self.props.clear()
                self.dragging_prop_id = None
                self.gaze_target_norm = None
            self.app_id = new_app
        d = decor if isinstance(decor, dict) else {}
        furn_map = self._furn_lookup()
        self.enabled = bool(d.get("room_mode_enabled", False))
        self.room_25d_enabled = bool(d.get("room_25d_enabled", True))
        self.empty_room_walkin = bool(d.get("empty_room_walkin", False))
        self.design_mode = bool(d.get("room_design_mode", False))
        wp = str(d.get("room_wallpaper") or "auto").strip().lower()
        self.wallpaper_id = wp if wp in _WP_MAP else "auto"
        fs = str(d.get("room_furniture_style") or "auto").strip().lower()
        self.furniture_style = fs if fs in _FURN_STYLE_IDS else "auto"
        self.playful_interrupt = bool(d.get("room_playful_interrupt", False))
        self.guest_visits_enabled = bool(d.get("room_guest_visits_enabled", True))
        self.bond_xp = max(0, int(d.get("room_bond_xp", 0) or 0))
        raw_back = d.get("room_back_decor")
        if isinstance(raw_back, list):
            self.back_decor_ids = [fid for fid in raw_back if fid in furn_map]
        raw_fore = d.get("room_fore_props")
        if isinstance(raw_fore, list):
            self.pinned_fore_prop_ids = [fid for fid in raw_fore if fid in furn_map]
        raw_pos = d.get("room_back_positions")
        if isinstance(raw_pos, dict):
            cleaned_pos: Dict[str, List[float]] = {}
            for k, v in raw_pos.items():
                if k in furn_map and isinstance(v, (list, tuple)) and len(v) == 2:
                    try:
                        cleaned_pos[k] = [max(0.06, min(0.94, float(v[0]))), max(0.12, min(0.96, float(v[1])))]
                    except (TypeError, ValueError):
                        pass
            self.back_positions = cleaned_pos
        raw_fpos = d.get("room_fore_positions")
        if isinstance(raw_fpos, dict):
            cleaned_fp: Dict[str, List[float]] = {}
            for k, v in raw_fpos.items():
                if k in furn_map and isinstance(v, (list, tuple)) and len(v) == 2:
                    try:
                        cleaned_fp[k] = [max(0.06, min(0.94, float(v[0]))), max(0.12, min(0.98, float(v[1])))]
                    except (TypeError, ValueError):
                        pass
            self.fore_positions = cleaned_fp
        raw_nailed = d.get("room_nailed_props")
        if isinstance(raw_nailed, list):
            self.nailed_props = [str(x).strip().lower() for x in raw_nailed if str(x).strip().lower() in furn_map]
        raw_w = d.get("room_prop_weights")
        if isinstance(raw_w, dict):
            self.prop_weights = {
                str(k).strip().lower(): str(v).strip().lower()
                for k, v in raw_w.items()
                if str(k).strip().lower() in furn_map and str(v).strip().lower() in FURNITURE_WEIGHT_PRESETS
            }
        for fid in self.pinned_fore_prop_ids:
            self._ensure_prop_body(fid, temporary=False)
        for fid in list(self.props.keys()):
            if fid not in self.pinned_fore_prop_ids and not self.props[fid].get("temporary"):
                del self.props[fid]

    def export_to_decor(self) -> Dict[str, Any]:
        return {
            "room_mode_enabled": bool(self.enabled),
            "room_25d_enabled": bool(self.room_25d_enabled),
            "empty_room_walkin": bool(self.empty_room_walkin),
            "room_design_mode": bool(self.design_mode),
            "room_wallpaper": self.wallpaper_id,
            "room_furniture_style": self.furniture_style,
            "room_playful_interrupt": bool(self.playful_interrupt),
            "room_bond_xp": int(self.bond_xp),
            "room_guest_visits_enabled": bool(self.guest_visits_enabled),
            "room_back_decor": list(self.back_decor_ids),
            "room_fore_props": list(self.pinned_fore_prop_ids),
            "room_back_positions": {k: [round(v[0], 3), round(v[1], 3)] for k, v in self.back_positions.items()},
            "room_fore_positions": {k: [round(v[0], 3), round(v[1], 3)] for k, v in self.fore_positions.items()},
            "room_nailed_props": list(self.nailed_props),
            "room_prop_weights": dict(self.prop_weights),
        }

    def set_geometry(self, width: float, height: float, anchor_x: float, anchor_y: float, mascot_w: float, mascot_h: float) -> None:
        self.stage_w = max(120.0, float(width))
        self.stage_h = max(120.0, float(height))
        self.anchor_x = float(anchor_x)
        self.anchor_y = float(anchor_y)
        self.mascot_w = max(40.0, float(mascot_w))
        self.mascot_h = max(40.0, float(mascot_h))

    def _floor_y(self) -> float:
        return max(40.0, self.stage_h - 10.0)

    def floor_band(self) -> Tuple[float, float]:
        """Return ``(top_y, bottom_y)`` walkable 2.5D floor strip coordinates."""
        top_y = max(36.0, self.stage_h * 0.69)
        bot_y = max(top_y + 18.0, self.stage_h - 8.0)
        return top_y, bot_y

    def project_floor_depth(self, z_norm: float) -> Tuple[float, float]:
        """Map normalized depth ``z`` (0=back wall, 1=front edge) to ``(foot_y, depth_scale)``."""
        z = max(0.0, min(1.0, float(z_norm)))
        top_y, bot_y = self.floor_band()
        foot_y = top_y + (bot_y - top_y) * z
        depth_scale = 0.78 + 0.28 * z
        return foot_y, depth_scale

    def set_mascot_depth_target(self, z_norm: float) -> None:
        self.mascot_target_z = max(0.12, min(0.94, float(z_norm)))

    def enter_empty_room(self, instant: bool = False) -> None:
        self.on_presence_left = None
        if instant:
            self.presence_phase = "empty"
            self.presence_progress = 0.0
        elif self.presence_phase != "empty":
            self.presence_phase = "leaving"

    def walk_in_companion(self, side: int = -1) -> None:
        self.on_presence_left = None
        self.presence_side = -1 if int(side or -1) < 0 else 1
        self.presence_phase = "entering"
        self.presence_progress = 0.0

    def walk_out_and_then(self, on_left_cb: Optional[Callable[[], None]] = None, side: int = 1) -> None:
        self.presence_side = -1 if int(side or 1) < 0 else 1
        if self.presence_phase == "empty":
            if callable(on_left_cb):
                on_left_cb()
            return
        self.on_presence_left = on_left_cb
        self.presence_phase = "leaving"

    def is_prop_nailed(self, prop_id: str) -> bool:
        return str(prop_id or "").strip().lower() in self.nailed_props

    def toggle_nail_prop(self, prop_id: str) -> bool:
        pid = str(prop_id or "").strip().lower()
        if not pid:
            return False
        if pid in self.nailed_props:
            self.nailed_props = [x for x in self.nailed_props if x != pid]
            return False
        self.nailed_props.append(pid)
        if pid in self.props:
            self.props[pid]["vx"] = 0.0
            self.props[pid]["vy"] = 0.0
            self.props[pid]["ang_vel"] = 0.0
            self.props[pid]["angle"] = 0.0
        return True

    def set_prop_weight(self, prop_id: str, tier: str) -> str:
        pid = str(prop_id or "").strip().lower()
        clean_t = str(tier or "").strip().lower()
        if not pid:
            return "medium"
        if clean_t in ("", "auto"):
            self.prop_weights.pop(pid, None)
        elif clean_t in FURNITURE_WEIGHT_PRESETS:
            self.prop_weights[pid] = clean_t
        return resolve_prop_weight(pid, self.prop_weights)[0]

    def _prop_rest_y_and_scale(self, prop_id: str) -> Tuple[float, float]:
        fp = self.fore_positions.get(prop_id)
        rest_z = float(fp[1]) if (fp and len(fp) == 2) else 0.90
        if self.room_25d_enabled:
            ry, d_scale = self.project_floor_depth(rest_z)
            return ry, d_scale
        return self._floor_y(), 1.0

    def _home_pos_for(self, prop_id: str) -> Tuple[float, float]:
        fp = self.fore_positions.get(prop_id)
        if fp and len(fp) == 2:
            px = max(26.0, min(self.stage_w - 26.0, float(fp[0]) * self.stage_w))
            ry, _ = self._prop_rest_y_and_scale(prop_id)
            return px, ry
        info = self._furn_lookup().get(prop_id) or {}
        slot = info.get("slot", "right")
        offset = self.mascot_w * 0.44
        base_x = self.anchor_x - offset if slot == "left" else self.anchor_x + offset
        # Spread multiple props slightly along the floor strip
        keys = sorted(self.props.keys())
        idx = keys.index(prop_id) if prop_id in keys else 0
        jitter = (idx % 3) * 18.0 * (-1.0 if slot == "left" else 1.0)
        px = max(26.0, min(self.stage_w - 26.0, base_x + jitter))
        return px, self._floor_y()

    def _ensure_prop_body(self, prop_id: str, temporary: bool = False) -> Dict[str, Any]:
        if prop_id not in self.props:
            hx, hy = self._home_pos_for(prop_id)
            self.props[prop_id] = {
                "id": prop_id,
                "x": hx,
                "y": hy,
                "vx": 0.0,
                "vy": 0.0,
                "angle": 0.0,
                "ang_vel": 0.0,
                "size": 48.0,
                "dragging": False,
                "temporary": bool(temporary),
                "temp_expire_s": 0.0,
                "active_tool": False,
                "active_tool_name": "",
                "active_until_s": 0.0,
                "snatch_s": 0.0,
                "snatched": False,
                "complained_this_snatch": False,
                "interrupted_this_call": False,
            }
        elif not temporary:
            self.props[prop_id]["temporary"] = False
        return self.props[prop_id]

    def notify_tool_start(self, tool_name: str, app_id: Optional[str] = None, duration_s: float = 20.0) -> str:
        """Activate and slide the matching interactive tool prop toward the companion."""
        target_app = (app_id or self.app_id).strip().lower()
        prop_id = resolve_prop_for_tool(tool_name, app_id=target_app)
        if prop_id not in _FURN_MAP:
            prop_id = "bridge_toolbox"
        body = self._ensure_prop_body(prop_id, temporary=(prop_id not in self.pinned_fore_prop_ids))
        body["active_tool"] = True
        body["active_tool_name"] = str(tool_name or "tool")
        body["active_until_s"] = self.elapsed_s + max(2.0, float(duration_s))
        body["temp_expire_s"] = max(float(body.get("temp_expire_s", 0.0)), body["active_until_s"] + 12.0)
        body["interrupted_this_call"] = False
        if not body["dragging"] and not body["snatched"]:
            hx, hy = self._home_pos_for(prop_id)
            body["x"] = hx
            body["y"] = hy - 8.0
            body["vy"] = -95.0
        return prop_id

    def notify_tool_end(self, tool_name: Optional[str] = None) -> None:
        """Relax active glow shortly after a tool call completes."""
        clean = str(tool_name or "").strip().lower()
        for body in self.props.values():
            if not body.get("active_tool"):
                continue
            if not clean or str(body.get("active_tool_name") or "").lower() == clean:
                body["active_until_s"] = min(float(body.get("active_until_s", 0.0)), self.elapsed_s + 2.5)

    def _pick_keepaway_line(self) -> str:
        lines = _KEEPAWAY_LINES.get(self.app_id) or _KEEPAWAY_LINES["_default"]
        return self._rng.choice(lines)

    def _back_item_pos(self, fid: str, idx: int) -> Tuple[float, float, float]:
        floor_y = self._floor_y()
        if fid == "cozy_rug":
            default_x, default_y, bsz = self.anchor_x, floor_y + 4.0, min(self.stage_w * 0.72, 220.0)
        elif fid in ("room_window", "pinboard_mem"):
            default_x = self.stage_w * _BACK_SLOTS_X[idx % len(_BACK_SLOTS_X)]
            default_y = self.stage_h * 0.44
            bsz = 62.0
        else:
            default_x = self.stage_w * _BACK_SLOTS_X[idx % len(_BACK_SLOTS_X)]
            default_y = floor_y - 18.0
            bsz = 54.0
        custom = self.back_positions.get(fid)
        if custom and len(custom) == 2:
            return custom[0] * self.stage_w, custom[1] * self.stage_h, bsz
        return default_x, default_y, bsz

    def _unlocked_furniture_set(self) -> set[str]:
        sanc = load_player_sanctuary(rooms_dir=self.rooms_dir)
        return set(
            get_unlocked_room_items(
                self.bond_xp,
                unlocked_gifts=sanc.get("unlocked_gifts"),
                sandbox_unlock_all=bool(sanc.get("sandbox_unlock_all")),
            )["furniture"]
        )

    def on_pointer_press(self, x: float, y: float, shift_held: bool = False) -> bool:
        """Hit-test foreground props, Design/Shift-drag back decor, or visiting guest."""
        if not self.enabled:
            return False
        fx, fy = float(x), float(y)
        self._press_origin = (fx, fy)
        self._drag_moved_px = 0.0
        editing = bool(self.design_mode or shift_held)

        # In Design Mode (or Shift-drag), allow repositioning back decor items
        if editing and self.back_decor_ids:
            furn_map = self._furn_lookup()
            unlocked = self._unlocked_furniture_set()
            for idx, fid in enumerate(self.back_decor_ids):
                info = furn_map.get(fid)
                if not info:
                    continue
                if info.get("category") != "custom" and fid not in unlocked:
                    continue
                bx, by, bsz = self._back_item_pos(fid, idx)
                cy = by - bsz * 0.42
                if (fx - bx) ** 2 + (fy - cy) ** 2 <= (bsz * 0.60) ** 2:
                    self.dragging_back_id = fid
                    return True

        # Foreground interactive tool props (drag/toss or quick click-to-activate)
        if self.props:
            best_id: Optional[str] = None
            best_d2 = 1e18
            for pid, body in self.props.items():
                _, d_sc = self._prop_rest_y_and_scale(pid)
                eff_sz = body["size"] * d_sc
                cy = body["y"] - eff_sz * 0.5
                dx = fx - body["x"]
                dy = fy - cy
                rad = eff_sz * 0.65
                d2 = dx * dx + dy * dy
                if d2 <= rad * rad and d2 < best_d2:
                    best_id = pid
                    best_d2 = d2
            if best_id is not None:
                body = self.props[best_id]
                is_nailed = self.is_prop_nailed(best_id)
                if is_nailed and not editing:
                    body["nailed_tap"] = True
                    body["dragging"] = False
                else:
                    body["nailed_tap"] = False
                    body["dragging"] = True
                    body["vx"] = 0.0
                    body["vy"] = 0.0
                    body["ang_vel"] = 0.0
                self.dragging_prop_id = best_id
                self._drag_offset = (body["x"] - fx, (body["y"] - body["size"] * 0.5) - fy)
                self._drag_hist = [(self.elapsed_s, body["x"], body["y"])]
                return True

        # Visiting guest click triggers friendly 2-beat banter
        if self.guest is not None:
            gx = max(38.0, self.anchor_x - self.mascot_w * 0.56)
            gsz = min(86.0, self.mascot_h * 0.46)
            gy = self._floor_y() - 4.0 - gsz * 0.45
            if (fx - gx) ** 2 + (fy - gy) ** 2 <= (gsz * 0.58) ** 2:
                h_line, g_line = guest_banter_lines(self.app_id, self.guest["guest_app_id"])
                self.guest["bubble_text"] = g_line
                self.guest["remaining_s"] = max(float(self.guest["remaining_s"]), 18.0)
                if callable(self.on_guest_clicked):
                    self.on_guest_clicked(self.guest["guest_app_id"], f"{h_line}\n{self.guest['mascot_name']}: {g_line}")
                return True
        return False

    def on_pointer_double_click(self, x: float, y: float) -> Optional[Tuple[str, bool]]:
        """In Design Mode, double-clicking any prop toggles nail/lock state."""
        if not (self.enabled and self.design_mode):
            return None
        fx, fy = float(x), float(y)
        for pid, body in self.props.items():
            _, d_sc = self._prop_rest_y_and_scale(pid)
            eff_sz = body["size"] * d_sc
            cy = body["y"] - eff_sz * 0.5
            if (fx - body["x"]) ** 2 + (fy - cy) ** 2 <= (eff_sz * 0.68) ** 2:
                return pid, self.toggle_nail_prop(pid)
        furn_map = self._furn_lookup()
        unlocked = self._unlocked_furniture_set()
        for idx, fid in enumerate(self.back_decor_ids):
            info = furn_map.get(fid)
            if not info or (info.get("category") != "custom" and fid not in unlocked):
                continue
            bx, by, bsz = self._back_item_pos(fid, idx)
            cy = by - bsz * 0.42
            if (fx - bx) ** 2 + (fy - cy) ** 2 <= (bsz * 0.60) ** 2:
                return fid, self.toggle_nail_prop(fid)
        return None

    def clear_hover(self) -> bool:
        changed = (self.hovered_prop is not None) or self.hovering_empty
        self.hovered_prop = None
        self.hovering_empty = False
        return changed

    def on_hover(
        self,
        x: float,
        y: float,
        live_states: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Update hover tooltip state for room props (and empty-room hint)."""
        if not self.enabled:
            self.clear_hover()
            return None
        fx, fy = float(x), float(y)
        furn_map = self._furn_lookup()

        hit_rec: Optional[Dict[str, Any]] = None
        for pid, body in self.props.items():
            _, d_sc = self._prop_rest_y_and_scale(pid)
            eff_sz = body["size"] * d_sc
            cy = body["y"] - eff_sz * 0.5
            if (fx - body["x"]) ** 2 + (fy - cy) ** 2 <= (eff_sz * 0.68) ** 2:
                need_s, _st = prop_needs_setup(pid, live_states=live_states, cache=self._bridge_setup_cache, now_s=self.elapsed_s)
                nailed = self.is_prop_nailed(pid)
                wtier, winfo = resolve_prop_weight(pid, self.prop_weights)
                lbl = str((furn_map.get(pid) or {}).get("label") or pid.replace("_", " ").title())
                if self.design_mode:
                    hint = f"{'Nailed' if nailed else 'Loose'} · drag in 2.5D · dbl-click to {'un-nail' if nailed else 'nail'}"
                elif need_s:
                    br = PROP_BRIDGE_MAP.get(pid, "app")
                    hint = f"! Click to set up {br} bridge"
                elif nailed:
                    hint = f"Nailed ({winfo['label']}) · Click to use"
                else:
                    hint = "Click to use · Drag to toss"
                hit_rec = {
                    "id": pid,
                    "label": lbl,
                    "x": body["x"],
                    "y": body["y"] - eff_sz,
                    "nailed": nailed,
                    "weight_tier": wtier,
                    "needs_setup": need_s,
                    "hint": hint,
                }
                break

        if hit_rec is None and self.back_decor_ids:
            unlocked = self._unlocked_furniture_set()
            for idx, fid in enumerate(self.back_decor_ids):
                info = furn_map.get(fid)
                if not info or (info.get("category") != "custom" and fid not in unlocked):
                    continue
                bx, by, bsz = self._back_item_pos(fid, idx)
                cy = by - bsz * 0.42
                if (fx - bx) ** 2 + (fy - cy) ** 2 <= (bsz * 0.60) ** 2:
                    need_s, _st = prop_needs_setup(fid, live_states=live_states, cache=self._bridge_setup_cache, now_s=self.elapsed_s)
                    nailed = self.is_prop_nailed(fid)
                    wtier, _winfo = resolve_prop_weight(fid, self.prop_weights)
                    if self.design_mode:
                        hint = f"{'Nailed' if nailed else 'Back prop'} · drag to place · dbl-click to {'un-nail' if nailed else 'nail'}"
                    elif need_s:
                        br = PROP_BRIDGE_MAP.get(fid, "app")
                        hint = f"! Needs {br} bridge setup"
                    else:
                        hint = "Shift-drag or Design Mode to move"
                    hit_rec = {
                        "id": fid,
                        "label": str(info.get("label") or fid.replace("_", " ").title()),
                        "x": bx,
                        "y": by - bsz,
                        "nailed": nailed,
                        "weight_tier": wtier,
                        "needs_setup": need_s,
                        "hint": hint,
                    }
                    break

        self.hovered_prop = hit_rec
        self.hovering_empty = (hit_rec is None and self.presence_phase == "empty")
        return hit_rec

    def on_pointer_motion(self, x: float, y: float) -> bool:
        """Move the currently grabbed prop (or back decor) and update gaze tracking."""
        fx, fy = float(x), float(y)
        self._drag_moved_px = max(
            self._drag_moved_px,
            math.hypot(fx - self._press_origin[0], fy - self._press_origin[1]),
        )
        if self.dragging_back_id:
            xf = max(0.06, min(0.94, fx / max(1.0, self.stage_w)))
            yf = max(0.14, min(0.96, (fy + 22.0) / max(1.0, self.stage_h)))
            self.back_positions[self.dragging_back_id] = [xf, yf]
            return True
        pid = self.dragging_prop_id
        if not pid or pid not in self.props:
            return False
        body = self.props[pid]
        if body.get("nailed_tap"):
            return True
        half = body["size"] * 0.5
        nx = max(half * 0.5, min(self.stage_w - half * 0.5, fx + self._drag_offset[0]))
        min_y = self.floor_band()[0] if self.design_mode else body["size"]
        ny = max(min_y, min(self._floor_y(), fy + self._drag_offset[1] + half))
        body["x"] = nx
        body["y"] = ny
        if self.design_mode:
            top_y, bot_y = self.floor_band()
            z_norm = max(0.12, min(0.98, (ny - top_y) / max(1.0, bot_y - top_y)))
            self.fore_positions[pid] = [max(0.06, min(0.94, nx / max(1.0, self.stage_w))), z_norm]
        self._drag_hist.append((self.elapsed_s, nx, ny))
        if len(self._drag_hist) > 6:
            self._drag_hist = self._drag_hist[-6:]
        gx = max(-1.0, min(1.0, (nx - self.anchor_x) / max(40.0, self.stage_w * 0.45)))
        gy = max(-1.0, min(1.0, ((ny - half) - (self.anchor_y - self.mascot_h * 0.55)) / max(40.0, self.stage_h * 0.45)))
        self.gaze_target_norm = (gx, gy)
        return True

    def on_pointer_release(self, x: Optional[float] = None, y: Optional[float] = None) -> bool:
        """Release grabbed prop (Design Mode places cleanly, Play Mode tosses by weight)."""
        if self.dragging_back_id:
            self.dragging_back_id = None
            return True
        pid = self.dragging_prop_id
        if not pid or pid not in self.props:
            self.dragging_prop_id = None
            return False
        body = self.props[pid]
        was_nailed_tap = bool(body.get("nailed_tap"))
        if was_nailed_tap:
            body["nailed_tap"] = False
            was_tap = self._drag_moved_px < 8.0
            self.dragging_prop_id = None
            self._drag_hist.clear()
            if was_tap and callable(self.on_prop_activated):
                self.on_prop_activated(pid)
            return True
        if x is not None and y is not None:
            self.on_pointer_motion(x, y)
        body["dragging"] = False
        was_tap = self._drag_moved_px < 6.0
        if self.design_mode:
            body["vx"] = 0.0
            body["vy"] = 0.0
            body["ang_vel"] = 0.0
            body["angle"] = 0.0
            top_y, bot_y = self.floor_band()
            z_norm = max(0.12, min(0.98, (body["y"] - top_y) / max(1.0, bot_y - top_y)))
            self.fore_positions[pid] = [max(0.06, min(0.94, body["x"] / max(1.0, self.stage_w))), z_norm]
        else:
            _wt, winfo = resolve_prop_weight(pid, self.prop_weights)
            vx, vy = 0.0, 0.0
            if not was_tap and len(self._drag_hist) >= 2:
                t0, x0, y0 = self._drag_hist[0]
                t1, x1, y1 = self._drag_hist[-1]
                dt = max(0.016, t1 - t0)
                vx = max(-_MAX_THROW_SPEED, min(_MAX_THROW_SPEED, (x1 - x0) / dt)) * float(winfo["throw_mult"])
                vy = max(-_MAX_THROW_SPEED, min(_MAX_THROW_SPEED, (y1 - y0) / dt)) * float(winfo["throw_mult"])
            body["vx"] = vx
            body["vy"] = vy
            body["ang_vel"] = max(-8.0, min(8.0, vx * 0.012 * float(winfo["spin_mult"])))
        body["bonk_cd_s"] = 0.0
        self.dragging_prop_id = None
        self._drag_hist.clear()
        self.gaze_target_norm = None
        if was_tap and not self.design_mode and callable(self.on_prop_activated):
            self.on_prop_activated(pid)
        return True

    def step(self, dt: float) -> None:
        dt = max(0.0, min(0.1, float(dt)))
        self.elapsed_s += dt
        floor_y = self._floor_y()

        # Smooth 2.5D depth interpolation
        dz = self.mascot_target_z - self.mascot_depth_z
        if abs(dz) > 0.002:
            self.mascot_depth_z += dz * min(1.0, dt * 2.2)

        # Empty-room walk-in / walk-out doorway state machine
        if self.presence_phase == "entering":
            self.presence_progress = min(1.0, self.presence_progress + dt * 1.65)
            if self.presence_progress >= 1.0:
                self.presence_phase = "present"
        elif self.presence_phase == "leaving":
            self.presence_progress = max(0.0, self.presence_progress - dt * 2.0)
            if self.presence_progress <= 0.0:
                self.presence_phase = "empty"
                cb = self.on_presence_left
                self.on_presence_left = None
                if callable(cb):
                    cb()

        # Update visiting guest timer & cheerful idle hop
        if self.guest is not None:
            self.guest["remaining_s"] = max(0.0, float(self.guest["remaining_s"]) - dt)
            self.guest["hop_phase"] = float(self.guest.get("hop_phase", 0.0)) + dt * 3.1
            if self.guest["remaining_s"] <= 0.0:
                self.guest = None

        to_remove: List[str] = []
        keepaway_dist = max(68.0, self.mascot_w * 0.62)

        for pid, body in self.props.items():
            if body.get("active_tool") and self.elapsed_s >= float(body.get("active_until_s", 0.0)):
                body["active_tool"] = False
                body["snatch_s"] = 0.0
                body["snatched"] = False
                body["complained_this_snatch"] = False

            if body.get("dragging"):
                dist = abs(body["x"] - self.anchor_x)
                if body.get("active_tool") and dist >= keepaway_dist:
                    body["snatched"] = True
                    body["snatch_s"] = float(body.get("snatch_s", 0.0)) + dt
                    if not body.get("complained_this_snatch"):
                        body["complained_this_snatch"] = True
                        if callable(self.on_keepaway_complaint):
                            self.on_keepaway_complaint(pid, self._pick_keepaway_line())
                    if (
                        self.playful_interrupt
                        and not body.get("interrupted_this_call")
                        and float(body["snatch_s"]) >= _KEEP_AWAY_INTERRUPT_S
                    ):
                        body["interrupted_this_call"] = True
                        t_name = str(body.get("active_tool_name") or "tool")
                        msg = f"Okay okay, pausing {t_name} since you ran off with my {pid.replace('_', ' ')}!"
                        if callable(self.on_playful_interrupt):
                            self.on_playful_interrupt(pid, t_name, msg)
                elif not body.get("active_tool"):
                    body["snatched"] = False
            else:
                body["snatch_s"] = max(0.0, float(body.get("snatch_s", 0.0)) - dt * 1.5)
                if body["snatch_s"] <= 0.05:
                    body["snatched"] = False
                    body["complained_this_snatch"] = False

                # Rigid-body gravity & bounce (respects nailed lock, Design Mode & weight preset)
                if self.design_mode or self.is_prop_nailed(pid):
                    body["vx"] = 0.0
                    body["vy"] = 0.0
                    body["ang_vel"] = 0.0
                    body["angle"] *= max(0.0, 1.0 - 12.0 * dt)
                    rest_y, _ = self._prop_rest_y_and_scale(pid)
                    body["y"] = rest_y if not self.design_mode else body["y"]
                    continue

                _wt, winfo = resolve_prop_weight(pid, self.prop_weights)
                rest_y, _ = self._prop_rest_y_and_scale(pid)
                half = body["size"] * 0.5
                body["vy"] += (_GRAVITY_PX_S2 * float(winfo["gravity_mult"])) * dt
                body["x"] += body["vx"] * dt
                body["y"] += body["vy"] * dt
                body["angle"] += body["ang_vel"] * dt

                if body["x"] < half * 0.5:
                    body["x"] = half * 0.5
                    body["vx"] = abs(body["vx"]) * _WALL_RESTITUTION
                    body["ang_vel"] *= 0.65
                elif body["x"] > self.stage_w - half * 0.5:
                    body["x"] = self.stage_w - half * 0.5
                    body["vx"] = -abs(body["vx"]) * _WALL_RESTITUTION
                    body["ang_vel"] *= 0.65

                if body["y"] >= rest_y:
                    body["y"] = rest_y
                    if abs(body["vy"]) > 28.0:
                        body["vy"] = -abs(body["vy"]) * float(winfo["restitution"])
                        body["vx"] *= float(winfo["friction"])
                        body["ang_vel"] *= 0.60
                    else:
                        body["vy"] = 0.0
                        body["vx"] *= max(0.0, 1.0 - 8.5 * dt)
                        body["ang_vel"] *= max(0.0, 1.0 - 10.0 * dt)
                        body["angle"] *= max(0.0, 1.0 - 6.0 * dt)

                # Check high-speed toss collisions (bonk!) with host or guest
                body["bonk_cd_s"] = max(0.0, float(body.get("bonk_cd_s", 0.0)) - dt)
                speed = math.hypot(body["vx"], body["vy"])
                if speed >= float(winfo["bonk_speed"]) and body["bonk_cd_s"] <= 0.0:
                    host_cy = self.anchor_y - self.mascot_h * 0.52
                    if math.hypot(body["x"] - self.anchor_x, (body["y"] - half) - host_cy) <= self.mascot_w * 0.34:
                        body["bonk_cd_s"] = 1.2
                        body["vx"] *= -0.45
                        body["vy"] = -abs(body["vy"]) * 0.35 - 60.0
                        if callable(self.on_prop_bonk):
                            self.on_prop_bonk("host", pid, f"Ow! Careful tossing my {pid.replace('_', ' ')}!")
                    elif self.guest is not None:
                        gx = max(38.0, self.anchor_x - self.mascot_w * 0.56)
                        gsz = min(86.0, self.mascot_h * 0.46)
                        gy = floor_y - 4.0 - gsz * 0.45
                        if math.hypot(body["x"] - gx, (body["y"] - half) - gy) <= gsz * 0.52:
                            body["bonk_cd_s"] = 1.2
                            body["vx"] *= -0.45
                            body["vy"] = -abs(body["vy"]) * 0.35 - 60.0
                            gname = self.guest.get("mascot_name", "Friend")
                            self.guest["bubble_text"] = "Hey! Watch it!"
                            if callable(self.on_prop_bonk):
                                self.on_prop_bonk(self.guest["guest_app_id"], pid, f"{gname}: Hey! Watch it with that {pid.replace('_', ' ')}!")

                # Smoothly slide back near companion when active tool prop isn't being dragged
                if body.get("active_tool") and abs(body["vx"]) < 12.0 and body["y"] >= floor_y - 1.5:
                    hx, _hy = self._home_pos_for(pid)
                    body["x"] += (hx - body["x"]) * min(1.0, dt * 3.8)

            if (
                body.get("temporary")
                and not body.get("dragging")
                and not body.get("active_tool")
                and pid not in self.pinned_fore_prop_ids
                and self.elapsed_s >= float(body.get("temp_expire_s", 0.0))
            ):
                to_remove.append(pid)

        for pid in to_remove:
            self.props.pop(pid, None)

    def award_bond_xp(self, delta: int = 5, reason: str = "", enforce_exam_cap: bool = False) -> Dict[str, Any]:
        """Increment room bond XP (with optional soft-cap Exam gate) and report unlocks."""
        prev_xp = int(self.bond_xp)
        prev_u = get_unlocked_room_items(prev_xp)
        raw_delta = int(delta or 0)
        target_xp = max(0, prev_xp + raw_delta)
        capped = False
        exam_gate: Optional[Dict[str, Any]] = None
        if enforce_exam_cap and raw_delta > 0:
            cap_info = active_xp_cap_for(self.app_id, rooms_dir=self.rooms_dir)
            if cap_info is not None:
                thresh = int(cap_info["threshold"])
                if target_xp > thresh:
                    target_xp = max(prev_xp, thresh)
                    capped = True
                    exam_gate = cap_info
        self.bond_xp = target_xp
        new_u = get_unlocked_room_items(self.bond_xp)
        new_furn = [f for f in new_u["furniture"] if f not in prev_u["furniture"]]
        new_wps = [w for w in new_u["wallpapers"] if w not in prev_u["wallpapers"]]
        lvl, cur_in_lvl, span = _bond_level(self.bond_xp)
        return {
            "bond_xp": self.bond_xp,
            "level": lvl,
            "xp_in_level": cur_in_lvl,
            "xp_span": span,
            "reason": str(reason or ""),
            "capped": capped,
            "exam_gate": exam_gate,
            "unlocked_furniture": new_furn,
            "unlocked_wallpapers": new_wps,
        }

    def invite_guest(
        self,
        guest_app_id: str,
        bubble_text: str = "",
        duration_s: float = 45.0,
    ) -> Dict[str, Any]:
        """Invite another companion into the side-stage guest spot (Tomodachi Life style)."""
        clean_guest = (guest_app_id or "pepako_puppet").strip().lower()
        prof = get_profile(clean_guest)
        sprite_path: Optional[Path] = None
        try:
            c_dir = resolve_character_style_dir(clean_guest)
            if c_dir is not None:
                cand = Path(c_dir) / "idle.png"
                if cand.is_file():
                    sprite_path = cand
        except Exception:
            sprite_path = None
        self.guest = {
            "guest_app_id": clean_guest,
            "mascot_name": prof.get("mascot_name", clean_guest),
            "sprite_path": sprite_path,
            "bubble_text": str(bubble_text or f"Hey! Visiting from {prof.get('display_name', clean_guest)}!"),
            "remaining_s": max(5.0, float(duration_s)),
            "hop_phase": 0.0,
        }
        return dict(self.guest)

    def dismiss_guest(self) -> None:
        self.guest = None

    def compute_room_plan(
        self,
        width: float,
        height: float,
        anchor_x: float,
        anchor_y: float,
        mascot_w: float,
        mascot_h: float,
        hour: Optional[int] = None,
        live_states: Optional[Dict[str, Any]] = None,
        mascot_offset_x: float = 0.0,
    ) -> Dict[str, Any]:
        """Compute all 4 diorama layers + 2.5D depth sorting & setup badges without GUI deps."""
        self.set_geometry(width, height, anchor_x, anchor_y, mascot_w, mascot_h)
        resolved_wp = default_wallpaper_for_app(self.app_id) if self.wallpaper_id == "auto" else self.wallpaper_id
        wp_meta = _WP_MAP.get(resolved_wp) or _WP_MAP["studio_loft"]
        wp_path = resolve_wallpaper_path(
            self.wallpaper_id,
            app_id=self.app_id,
            assets_dir=self.assets_dir,
            rooms_dir=self.rooms_dir,
        )
        circ = circadian_phase_for_hour(hour=hour)
        floor_y = self._floor_y()
        top_y, bot_y = self.floor_band()
        style_hint = style_hint_for_app(self.app_id)
        resolved_fstyle = resolve_furniture_style(self.furniture_style, self.app_id)
        furn_map = self._furn_lookup()

        unlocked = self._unlocked_furniture_set()
        back_furniture: List[Dict[str, Any]] = []
        for idx, fid in enumerate(self.back_decor_ids):
            info = furn_map.get(fid)
            if not info:
                continue
            if info.get("category") != "custom" and fid not in unlocked:
                continue
            bx, by, bsz = self._back_item_pos(fid, idx)
            if self.room_25d_enabled and by >= top_y and fid not in ("cozy_rug", "room_window", "pinboard_mem"):
                z_b = max(0.0, min(1.0, (by - top_y) / max(1.0, bot_y - top_y)))
                bsz = bsz * (0.84 + 0.22 * z_b)
            need_s, st_s = prop_needs_setup(
                fid, live_states=live_states, cache=self._bridge_setup_cache, now_s=self.elapsed_s
            )
            wtier, _wi = resolve_prop_weight(fid, self.prop_weights)
            back_furniture.append(
                {
                    "id": fid,
                    "x": bx,
                    "y": by,
                    "sort_y": by,
                    "size": bsz,
                    "nailed": self.is_prop_nailed(fid),
                    "weight_tier": wtier,
                    "hovered": bool(self.hovered_prop and self.hovered_prop.get("id") == fid),
                    "style_hint": style_hint,
                    "furniture_style": resolved_fstyle,
                    "needs_setup": need_s,
                    "setup_status": st_s,
                    "asset_path": resolve_decor_asset_path("furniture", fid, self.app_id, assets_dir=self.assets_dir, rooms_dir=self.rooms_dir),
                    "mesh_path": resolve_decor_mesh_path("furniture", fid, self.app_id, assets_dir=self.assets_dir, rooms_dir=self.rooms_dir),
                    "spin_angle": self.elapsed_s * 1.1,
                }
            )

        guest_plan: Optional[Dict[str, Any]] = None
        if self.guest is not None:
            hop = abs(math.sin(float(self.guest.get("hop_phase", 0.0)))) * 6.0
            guest_plan = {
                "guest_app_id": self.guest["guest_app_id"],
                "mascot_name": self.guest["mascot_name"],
                "sprite_path": self.guest.get("sprite_path"),
                "x": max(38.0, anchor_x - mascot_w * 0.56),
                "y": floor_y - 4.0 - hop,
                "sort_y": floor_y - 4.0,
                "size": min(86.0, mascot_h * 0.46),
                "bubble_text": self.guest.get("bubble_text", ""),
                "remaining_s": self.guest["remaining_s"],
            }

        fore_props: List[Dict[str, Any]] = []
        for pid, body in self.props.items():
            glow = 0.0
            if body.get("active_tool"):
                glow = 0.65 + 0.30 * math.sin(self.elapsed_s * 5.0)
            need_s, st_s = prop_needs_setup(
                pid, live_states=live_states, cache=self._bridge_setup_cache, now_s=self.elapsed_s
            )
            _, p_scale = self._prop_rest_y_and_scale(pid)
            wtier, _wi = resolve_prop_weight(pid, self.prop_weights)
            fore_props.append(
                {
                    "id": pid,
                    "x": body["x"],
                    "y": body["y"],
                    "sort_y": body["y"],
                    "size": body["size"] * p_scale,
                    "angle": body["angle"],
                    "nailed": self.is_prop_nailed(pid),
                    "weight_tier": wtier,
                    "hovered": bool(self.hovered_prop and self.hovered_prop.get("id") == pid),
                    "active_tool": bool(body.get("active_tool")),
                    "active_tool_name": body.get("active_tool_name", ""),
                    "dragging": bool(body.get("dragging")),
                    "snatched": bool(body.get("snatched")),
                    "glow_alpha": glow,
                    "style_hint": style_hint,
                    "furniture_style": resolved_fstyle,
                    "needs_setup": need_s,
                    "setup_status": st_s,
                    "asset_path": resolve_decor_asset_path("furniture", pid, self.app_id, assets_dir=self.assets_dir, rooms_dir=self.rooms_dir),
                    "mesh_path": resolve_decor_mesh_path("furniture", pid, self.app_id, assets_dir=self.assets_dir, rooms_dir=self.rooms_dir),
                    "spin_angle": self.elapsed_s * 1.25,
                }
            )

        # 2.5D companion floor depth & doorway slide-in/out offset
        if self.room_25d_enabled:
            foot_y, d_scale = self.project_floor_depth(self.mascot_depth_z)
        else:
            foot_y, d_scale = float(anchor_y), 1.0
        span_slide = self.stage_w * 0.62 + mascot_w * 0.45
        p_ease = 1.0 - (1.0 - self.presence_progress) ** 2
        if self.presence_phase == "empty":
            slide_dx = self.presence_side * span_slide
            facing_ov = None
        elif self.presence_phase == "entering":
            slide_dx = self.presence_side * (1.0 - p_ease) * span_slide
            facing_ov = 1 if self.presence_side < 0 else -1
        elif self.presence_phase == "leaving":
            slide_dx = self.presence_side * (1.0 - p_ease) * span_slide
            facing_ov = -1 if self.presence_side < 0 else 1
        else:
            slide_dx = 0.0
            facing_ov = None

        mascot_25d = {
            "visible": self.presence_phase != "empty",
            "phase": self.presence_phase,
            "offset_x": slide_dx + float(mascot_offset_x or 0.0),
            "slide_dx": slide_dx,
            "foot_y": foot_y,
            "depth_z": self.mascot_depth_z,
            "depth_scale": d_scale,
            "facing_override": facing_ov,
            "walking_override": self.presence_phase in ("entering", "leaving"),
        }

        lvl, cur_in_lvl, span = _bond_level(self.bond_xp)
        return {
            "enabled": self.enabled,
            "room_25d_enabled": self.room_25d_enabled,
            "design_mode": self.design_mode,
            "hovered_prop": self.hovered_prop,
            "hovering_empty": self.hovering_empty,
            "floor_band": {"top_y": top_y, "bottom_y": bot_y},
            "mascot_25d": mascot_25d,
            "bond": {"xp": self.bond_xp, "level": lvl, "xp_in_level": cur_in_lvl, "xp_span": span},
            "backdrop": {
                "wallpaper_id": resolved_wp,
                "wallpaper_path": wp_path,
                "wall_rgb": wp_meta["wall_rgb"],
                "floor_rgb": wp_meta["floor_rgb"],
                "trim_rgb": wp_meta["trim_rgb"],
                "accent_rgb": wp_meta["accent_rgb"],
                "system_load": self.system_load,
                "circadian": circ,
            },
            "back_furniture": back_furniture,
            "guest": guest_plan,
            "fore_props": fore_props,
        }
