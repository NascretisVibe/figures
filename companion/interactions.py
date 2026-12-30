"""Modular unprompted & special companion interactions with intrusive-action gating."""

from __future__ import annotations

import json
import random
from typing import Any, Dict, List, Optional

from .rooms import get_room_dir, sanitize_room_id

BUILTIN_INTERACTIONS: List[Dict[str, Any]] = [
    {
        "id": "stretch_yawn",
        "app_ids": ["*"],
        "label": "Idle Stretch",
        "description": "Gentle calm stretch when sitting idle.",
        "intrusive": False,
        "cooldown_s": 240.0,
        "mood": "sleepy",
        "speech_lines": [
            "*stretches quietly* Take your time—no rush at all.",
            "*tiny yawn* Grab a sip of water whenever you hit a good pause.",
            "*adjusts desk chair* Cozy quiet session so far.",
        ],
        "motion_trigger": "poke",
        "particles": "z",
        "sound_event": "",
    },
    {
        "id": "gaze_curious",
        "app_ids": ["*"],
        "label": "Curious Peek",
        "description": "Looks around playfully with 2.5D head turn.",
        "intrusive": False,
        "cooldown_s": 180.0,
        "mood": "thinking",
        "speech_lines": [
            "*tinkers with a tiny doodle in the corner*",
            "*hums softly while looking around*",
        ],
        "motion_trigger": "spin_gaze",
        "particles": "question",
        "sound_event": "",
    },
    {
        "id": "wilber_qbist_spark",
        "app_ids": ["gimp"],
        "label": "Qbist Idea Spark",
        "description": "Suggests a quick non-destructive GIMP tinker.",
        "intrusive": False,
        "cooldown_s": 260.0,
        "mood": "happy",
        "speech_lines": [
            "Toss a fresh layer mask on before erasing—future you will say thanks.",
            "Feels like a good minute for a sneaky Qbist overlay.",
        ],
        "motion_trigger": "happy_dance",
        "particles": "sparkle",
        "sound_event": "happy",
    },
    {
        "id": "kit_tab_check",
        "app_ids": ["firefox"],
        "label": "Tab Hygiene Peek",
        "description": "Light playful nudge about open browser tabs.",
        "intrusive": False,
        "cooldown_s": 260.0,
        "mood": "thinking",
        "speech_lines": [
            "Psst—any tabs you haven't opened since last week?",
            "Try `% ` in the address bar to jump straight to open tabs.",
        ],
        "motion_trigger": "spin_gaze",
        "particles": "sparkle",
        "sound_event": "",
    },
    {
        "id": "kami_paper_fold",
        "app_ids": ["pepako_puppet"],
        "label": "Cardstock Flex",
        "description": "Snaps through a crisp die-cut paper-doll pose check on Kami's 2.5D rig.",
        "intrusive": False,
        "cooldown_s": 160.0,
        "mood": "happy",
        "speech_lines": [
            "Fresh crease, clean silhouette—pure paper-rig motion, zero frame swaps.",
            "Joints holding crisp today. Cardstock still beats heavy meshes.",
            "Flip on Pose Puppet in Workshop if you want to bend my arms into something weirder.",
        ],
        "motion_trigger": "happy_dance",
        "particles": "sparkle",
        "sound_event": "happy",
    },
    {
        "id": "kami_hallway_check",
        "app_ids": ["pepako_puppet"],
        "label": "Hallway Roll Call",
        "description": "Peeks down the Figures hallway to check companion rooms and inbox clutter.",
        "intrusive": False,
        "cooldown_s": 220.0,
        "mood": "thinking",
        "speech_lines": [
            "Peeked down the hallway—everybody's room is intact. Need a memory sweep?",
            "Inbox looks calm. Good moment to tune a rig or sketch a new companion.",
            "Scanning the crew... nobody's hoarding bloated chat logs yet.",
        ],
        "motion_trigger": "spin_gaze",
        "particles": "question",
        "sound_event": "",
    },
    {
        "id": "kami_scissors_snip",
        "app_ids": ["pepako_puppet"],
        "label": "Paper Craft Trim",
        "description": "Quick paper-craft snip and context-hygiene nudge.",
        "intrusive": False,
        "cooldown_s": 260.0,
        "mood": "idle",
        "speech_lines": [
            "*snip snip* Trimming loose threads—/compact keeps chunky chats lean.",
            "Clean layers, clean cuts. Modular beats monolithic every time.",
        ],
        "motion_trigger": "poke",
        "particles": "dust_puff",
        "sound_event": "",
    },
    {
        "id": "kami_parent_note",
        "app_ids": ["pepako_puppet"],
        "label": "Architect Parents Sticky Note",
        "description": "A rare warm sticky note left on Kami's cutting mat by Neon, Helium & Antigravity-tan.",
        "intrusive": False,
        "cooldown_s": 540.0,
        "mood": "happy",
        "speech_lines": [
            "*finds a neat sticky note from Neon:* 'Clean boundaries, linear commits, zero leaks. Proud of you, kiddo.'",
            "*reads a sparkly note from Helium:* 'Every test green and your cardstock bounce is holding steady! — H'",
            "*peeks at a pastel note from Antigravity-tan:* 'Drink some water and pack a /compact snack before big builds! ♡ Agy'",
            "*tucks a triple-signed blueprint doodle behind the cutting mat:* 'We built the frame, you gave it a soul. — N, H & Agy'",
        ],
        "motion_trigger": "happy_dance",
        "particles": "sparkle",
        "sound_event": "happy",
    },
    {
        "id": "cachy_chill_check",
        "app_ids": ["cachyos"],
        "label": "Quick Pacman Reminder",
        "description": "Casual Arch/CachyOS maintenance reminder.",
        "intrusive": False,
        "cooldown_s": 300.0,
        "mood": "idle",
        "speech_lines": [
            "Full `pacman -Syu` when you update—never partial.",
            "Still cruising smoothly over here.",
        ],
        "motion_trigger": "poke",
        "particles": "sparkle",
        "sound_event": "",
    },
    {
        "id": "agy_hygiene_nudge",
        "app_ids": ["antigravity_tan", "antigravity"],
        "label": "Context Hygiene Nudge",
        "description": "Quick gentle tip about /compact or quota buffers.",
        "intrusive": False,
        "cooldown_s": 280.0,
        "mood": "thinking",
        "speech_lines": [
            "Long thread? `/compact` keeps things crisp before switching tasks.",
            "Keep a tiny weekly buffer so active thoughts don't clip mid-run.",
        ],
        "motion_trigger": "spin_gaze",
        "particles": "sparkle",
        "sound_event": "",
    },
    {
        "id": "kiki_flip_canvas",
        "app_ids": ["krita"],
        "label": "Flip Canvas Reminder",
        "description": "Art-school reminder to press M and check values.",
        "intrusive": False,
        "cooldown_s": 250.0,
        "mood": "thinking",
        "speech_lines": [
            "Hit `M` to mirror the canvas—catches sneaky tilts instantly.",
            "Check that you're not painting on the lineart layer!",
        ],
        "motion_trigger": "spin_gaze",
        "particles": "question",
        "sound_event": "",
    },
    {
        "id": "kiki_canvas_flip",
        "app_ids": ["krita"],
        "label": "Canvas Flip Check",
        "description": "Quick mirror-canvas and silhouette value check.",
        "intrusive": False,
        "cooldown_s": 260.0,
        "mood": "happy",
        "speech_lines": [
            "Mirror flip (`M`) plus quick grayscale peek—proportion drift can't hide!",
            "Squint test! Does your focal point still win when the canvas shrinks?",
        ],
        "motion_trigger": "happy_dance",
        "particles": "sparkle",
        "sound_event": "",
    },
    {
        "id": "inkscape_node_check",
        "app_ids": ["inkscape"],
        "label": "Clean Path Check",
        "description": "Gentle vector hygiene nudge for redundant nodes and crisp viewBox.",
        "intrusive": False,
        "cooldown_s": 260.0,
        "mood": "thinking",
        "speech_lines": [
            "Quick Bezier pass: fewer nodes make smoother curves (`Ctrl+L` simplifies gently).",
            "Double-check your `viewBox` and convert stray text only on export copies!",
        ],
        "motion_trigger": "spin_gaze",
        "particles": "sparkle",
        "sound_event": "",
    },
    {
        "id": "audacity_lufs_check",
        "app_ids": ["audacity"],
        "label": "LUFS & Headroom Check",
        "description": "Light mixing check for true peaks, room tone, and target loudness.",
        "intrusive": False,
        "cooldown_s": 280.0,
        "mood": "idle",
        "speech_lines": [
            "Keep peaks below `-1 dBTP` before export—gives streaming codecs breathing room.",
            "Grab a clean noise profile before applying Noise Reduction so voices stay natural.",
        ],
        "motion_trigger": "poke",
        "particles": "sparkle",
        "sound_event": "",
    },
    {
        "id": "lmms_groove_check",
        "app_ids": ["lmms"],
        "label": "Groove & Mixer Check",
        "description": "Quick low-key beatmaking or headroom tip while LMMS is open.",
        "intrusive": False,
        "cooldown_s": 300.0,
        "mood": "happy",
        "speech_lines": [
            "Right-click a Piano Roll key -> 'Mark current scale' so stray notes never fight your groove.",
            "Route drums into one FX channel (`F9`) with a gentle Limiter so the Master stays crisp.",
        ],
        "motion_trigger": "happy_dance",
        "particles": "pixel_note",
        "sound_event": "",
    },
    {
        "id": "kde_theme_spark",
        "app_ids": ["kde_konqi", "kde_kori", "kde_katie"],
        "label": "Theme Palette Spark",
        "description": "Plasma theming inspiration and Kameleon snapshot nudge.",
        "intrusive": False,
        "cooldown_s": 280.0,
        "mood": "happy",
        "speech_lines": [
            "Save a Kameleon snapshot before swapping icon packs or window decorations!",
            "One crisp accent color beats five competing ones—keeps Plasma calm and legible.",
        ],
        "motion_trigger": "happy_dance",
        "particles": "sparkle",
        "sound_event": "",
    },
    # Intrusive special interactions — disabled by default (opt-in per room).
    {
        "id": "dramatic_walkout",
        "app_ids": ["*"],
        "label": "Dramatic Walkout (Intrusive)",
        "description": "Mascot storms off-screen with a 'Session Terminated' gag.",
        "intrusive": True,
        "cooldown_s": 600.0,
        "mood": "alert",
        "speech_lines": [
            "Nope. Session terminated. I'm grabbing coffee.",
            "Too chaotic for one puppet—call me back when it's calm!",
        ],
        "motion_trigger": "walk_out",
        "particles": "bang",
        "sound_event": "crash",
    },
    {
        "id": "roam_zoomies",
        "app_ids": ["*"],
        "label": "Screen Roam Zoomies (Intrusive)",
        "description": "Bursts into energetic bouncing & screen roaming.",
        "intrusive": True,
        "cooldown_s": 420.0,
        "mood": "happy",
        "speech_lines": [
            "ZOOMIES ENGAGED!",
            "Catch me if you can!",
        ],
        "motion_trigger": "roam_zoomies",
        "particles": "bonk_star",
        "sound_event": "happy",
    },
    {
        "id": "loud_soundboard_riff",
        "app_ids": ["*"],
        "label": "Loud Soundboard Riff (Intrusive)",
        "description": "Fires an unprompted attention-grabbing alert sound effect.",
        "intrusive": True,
        "cooldown_s": 480.0,
        "mood": "alert",
        "speech_lines": [
            "Boop! Just making sure the speakers still work!",
            "Alert check! Soundboard live.",
        ],
        "motion_trigger": "happy_dance",
        "particles": "pixel_note",
        "sound_event": "alert",
    },
    {
        "id": "kami_desk_audit",
        "app_ids": ["pepako_puppet"],
        "label": "Emergency Room Audit (Intrusive)",
        "description": "Dramatically zooms across the screen to inspect every companion room at once.",
        "intrusive": True,
        "cooldown_s": 450.0,
        "mood": "alert",
        "speech_lines": [
            "SURPRISE ROOM INSPECTION! Hide the messy scratch layers!",
            "Auditing all rooms at 200% speed—nobody panic!",
        ],
        "motion_trigger": "roam_zoomies",
        "particles": "bang",
        "sound_event": "alert",
    },
]


def _normalize_interaction(raw: Dict[str, Any], default_app: str = "*") -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    iid = str(raw.get("id") or "").strip().lower()
    if not iid:
        return None
    raw_apps = raw.get("app_ids")
    if isinstance(raw_apps, list) and raw_apps:
        app_ids = [str(a).strip().lower() for a in raw_apps if str(a).strip()]
    else:
        app_ids = [default_app]
    lines = raw.get("speech_lines")
    if not isinstance(lines, list) or not lines:
        single = str(raw.get("speech") or "").strip()
        lines = [single] if single else []
    else:
        lines = [str(ln).strip() for ln in lines if str(ln).strip()]

    return {
        "id": iid,
        "app_ids": app_ids or [default_app],
        "label": str(raw.get("label") or iid.replace("_", " ").title()),
        "description": str(raw.get("description") or ""),
        "intrusive": bool(raw.get("intrusive", False)),
        "cooldown_s": max(5.0, float(raw.get("cooldown_s", 180.0) or 180.0)),
        "mood": str(raw.get("mood") or "idle").strip().lower(),
        "speech_lines": lines,
        "motion_trigger": str(raw.get("motion_trigger") or "poke").strip().lower(),
        "particles": str(raw.get("particles") or "").strip().lower(),
        "sound_event": str(raw.get("sound_event") or "").strip().lower(),
        "required_sprite": str(raw.get("required_sprite") or "").strip().lower(),
    }


def load_room_interactions(app_id: str, rooms_dir=None) -> List[Dict[str, Any]]:
    """Safely load optional room-local interactions from rooms/<app_id>/interactions.json."""
    clean_id = sanitize_room_id(app_id)
    path = get_room_dir(clean_id, rooms_dir=rooms_dir) / "interactions.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = data if isinstance(data, list) else (data.get("interactions") if isinstance(data, dict) else [])
    if not isinstance(items, list):
        return []
    out: List[Dict[str, Any]] = []
    for entry in items:
        norm = _normalize_interaction(entry, default_app=clean_id)
        if norm is not None:
            out.append(norm)
    return out


class AutonomyScheduler:
    """Selects unprompted and special companion interactions with intrusive opt-in gating."""

    def __init__(self) -> None:
        self._last_global_ts: Dict[str, float] = {}
        self._last_item_ts: Dict[tuple, float] = {}

    def list_interactions(self, app_id: str, rooms_dir=None) -> List[Dict[str, Any]]:
        """Merge matching built-in interactions with room-local custom overrides."""
        clean_id = sanitize_room_id(app_id)
        merged: Dict[str, Dict[str, Any]] = {}
        for item in BUILTIN_INTERACTIONS:
            apps = item.get("app_ids") or ["*"]
            if "*" in apps or clean_id in apps:
                merged[item["id"]] = dict(item)
        for custom in load_room_interactions(clean_id, rooms_dir=rooms_dir):
            merged[custom["id"]] = custom
        return list(merged.values())

    def is_allowed(self, interaction: Dict[str, Any], decor: Optional[Dict[str, Any]]) -> bool:
        """Allow non-intrusive interactions always; gate intrusive ones behind explicit opt-in."""
        if not interaction.get("intrusive", False):
            return True
        if not isinstance(decor, dict):
            return False
        if bool(decor.get("allow_intrusive_interactions", False)):
            return True
        enabled_ids = decor.get("enabled_intrusive_ids") or []
        return interaction.get("id") in {str(x).strip().lower() for x in enabled_ids}

    def _materialize(
        self,
        interaction: Dict[str, Any],
        rng: random.Random,
        available_states=None,
    ) -> Dict[str, Any]:
        payload = dict(interaction)
        lines = payload.get("speech_lines") or []
        payload["speech"] = rng.choice(lines) if lines else ""
        req_sp = str(payload.get("required_sprite") or "").strip().lower()
        if req_sp and available_states is not None:
            avail = {str(s).strip().lower() for s in available_states}
            if req_sp not in avail:
                payload["missing_sprite"] = req_sp
        return payload

    def pick_unprompted(
        self,
        app_id: str,
        now_s: float,
        decor: Optional[Dict[str, Any]],
        rooms_dir=None,
        rng: Optional[random.Random] = None,
        min_global_interval_s: Optional[float] = None,
        available_states=None,
        app_active: Optional[bool] = None,
        force: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Pick an eligible unprompted interaction respecting idle chatter mode, cooldowns, and intrusive lock."""
        clean_id = sanitize_room_id(app_id)
        now = float(now_s)
        chatter_mode = str((decor or {}).get("idle_chatter_mode") or "contextual").strip().lower()
        if not force:
            if chatter_mode == "quiet":
                return None
            if chatter_mode == "contextual" and app_active is False:
                return None
            if min_global_interval_s is not None and float(min_global_interval_s) != 110.0:
                eff_interval = float(min_global_interval_s)
            else:
                eff_interval = {
                    "contextual": 420.0,
                    "relaxed": 600.0,
                    "lively": 150.0,
                }.get(chatter_mode, 420.0)
            last_g = self._last_global_ts.get(clean_id)
            if last_g is not None and (now - last_g) < eff_interval:
                return None

        r = rng or random
        eligible = []
        for item in self.list_interactions(clean_id, rooms_dir=rooms_dir):
            if not self.is_allowed(item, decor):
                continue
            if not force:
                key = (clean_id, item["id"])
                last_i = self._last_item_ts.get(key)
                if last_i is not None and (now - last_i) < float(item["cooldown_s"]):
                    continue
            eligible.append(item)
        if not eligible:
            return None
        chosen = r.choice(eligible)
        self._last_global_ts[clean_id] = now
        self._last_item_ts[(clean_id, chosen["id"])] = now
        return self._materialize(chosen, r, available_states=available_states)

    def trigger(
        self,
        interaction_id: str,
        app_id: str,
        now_s: float,
        decor: Optional[Dict[str, Any]],
        rooms_dir=None,
        force: bool = False,
        rng: Optional[random.Random] = None,
        available_states=None,
    ) -> Optional[Dict[str, Any]]:
        """Trigger a named interaction directly; bypasses cooldown/intrusive lock only when force=True."""
        clean_id = sanitize_room_id(app_id)
        target_id = str(interaction_id or "").strip().lower()
        found = next(
            (it for it in self.list_interactions(clean_id, rooms_dir=rooms_dir) if it["id"] == target_id),
            None,
        )
        if found is None:
            return None
        now = float(now_s)
        if not force:
            if not self.is_allowed(found, decor):
                return None
            last_i = self._last_item_ts.get((clean_id, found["id"]))
            if last_i is not None and (now - last_i) < float(found["cooldown_s"]):
                return None
        self._last_global_ts[clean_id] = now
        self._last_item_ts[(clean_id, found["id"])] = now
        return self._materialize(found, rng or random, available_states=available_states)
