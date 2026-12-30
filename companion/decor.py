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
    # Functional Tool Props (Sheet 1)
    {"id": "mini_browser", "label": "Kit's Mini Browser", "slot": "left", "layer": "fore", "category": "tool", "unlock_xp": 0, "tool_bindings": ("firefox_kit_tool", "browser", "web")},
    {"id": "easel", "label": "Mini Painting Easel", "slot": "left", "layer": "fore", "category": "tool", "unlock_xp": 0, "tool_bindings": ("gimp", "krita", "canvas", "draw")},
    {"id": "coffee_mug", "label": "Steaming Studio Mug", "slot": "right", "layer": "fore", "category": "tool", "unlock_xp": 0, "tool_bindings": ("idle", "break")},
    {"id": "synth_deck", "label": "Mini Cassette / Synth Deck", "slot": "left", "layer": "fore", "category": "tool", "unlock_xp": 0, "tool_bindings": ("audacity", "lmms", "audio", "music", "voice")},
    {"id": "crt_monitor", "label": "Mini Cyber Terminal", "slot": "left", "layer": "fore", "category": "tool", "unlock_xp": 0, "tool_bindings": ("run_shell", "run_command", "cachyos", "terminal", "shell", "read_file", "search_code")},
    {"id": "palette_tray", "label": "Paint Palette & Brushes", "slot": "right", "layer": "fore", "category": "tool", "unlock_xp": 0, "tool_bindings": ("palette", "brush", "color", "theme")},
    {"id": "gamepad_cart", "label": "Gamepad & Dev Cart", "slot": "right", "layer": "fore", "category": "tool", "unlock_xp": 0, "tool_bindings": ("gamepad", "play", "test_game", "run_main_scene")},
    {"id": "cutting_mat", "label": "Kami's Cutting Mat", "slot": "left", "layer": "fore", "category": "tool", "unlock_xp": 0, "tool_bindings": ("companion_studio", "edit_file", "write_file", "forge", "studio")},
    {"id": "bridge_toolbox", "label": "Bridge Toolbox", "slot": "right", "layer": "fore", "category": "tool", "unlock_xp": 0, "tool_bindings": ("app_bridge_action", "bridge", "install")},
    {"id": "corridor_card_table", "label": "Corridor Card Table (Game Night)", "slot": "left", "layer": "fore", "category": "tool", "unlock_xp": 15, "tool_bindings": ("game_night", "uno", "poker"), "default_action": {"kind": "open_dialog", "target": "game_night"}},
    {"id": "commission_board", "label": "Commission Corkboard (Requests)", "slot": "right", "layer": "fore", "category": "tool", "unlock_xp": 0, "tool_bindings": ("commissions", "requests", "gifts"), "default_action": {"kind": "open_dialog", "target": "commissions"}},
    {"id": "architect_blueprint_scroll", "label": "Architect Blueprint (N, H & Agy)", "slot": "right", "layer": "fore", "category": "cozy", "unlock_xp": 0, "gift_only": True, "tool_bindings": ("architect", "blueprint"), "default_action": {"kind": "open_dialog", "target": "commissions"}},
    # Cozy XP-Unlock Room Decor (Sheet 2)
    {"id": "beanbag_chair", "label": "Pastel Beanbag Cushion", "slot": "left", "layer": "back", "category": "cozy", "unlock_xp": 20, "tool_bindings": ()},
    {"id": "desk_plant", "label": "Potted Succulent Plant", "slot": "right", "layer": "back", "category": "cozy", "unlock_xp": 0, "tool_bindings": ()},
    {"id": "bookshelf_rag", "label": "Mini Bookshelf (RAG)", "slot": "left", "layer": "back", "category": "cozy", "unlock_xp": 35, "tool_bindings": ("search_threads", "rag", "memory")},
    {"id": "desk_lamp", "label": "Studio Desk Lamp", "slot": "right", "layer": "back", "category": "cozy", "unlock_xp": 0, "tool_bindings": ()},
    {"id": "pinboard_mem", "label": "Memory Pinboard", "slot": "left", "layer": "back", "category": "cozy", "unlock_xp": 15, "tool_bindings": ("manage_threads", "write_offline_phrases")},
    {"id": "rank_trophy", "label": "Practice Rank Trophy", "slot": "right", "layer": "back", "category": "cozy", "unlock_xp": 50, "tool_bindings": ("propose_next_tier_drills", "practice")},
    {"id": "mini_boombox", "label": "Retro Mini Boombox", "slot": "left", "layer": "back", "category": "cozy", "unlock_xp": 30, "tool_bindings": ()},
    {"id": "room_window", "label": "Starry Bedroom Window", "slot": "right", "layer": "back", "category": "cozy", "unlock_xp": 10, "tool_bindings": ()},
    {"id": "cozy_rug", "label": "Woven Floor Rug", "slot": "left", "layer": "back", "category": "cozy", "unlock_xp": 0, "tool_bindings": ()},
    # Bridge Gadgets & Companion Props (Sheet 3 + 3D Plushie)
    {"id": "jd_tray", "label": "JDownloader Inbox Tray", "slot": "right", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("jdownloader", "crawljob", "download")},
    {"id": "tas_stopwatch", "label": "TAS Frame Stopwatch", "slot": "right", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("libtas", "ltm", "tas")},
    {"id": "blender_monkey", "label": "Suzanne Sculpt Bust", "slot": "left", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("blender", "blend")},
    {"id": "godot_gear", "label": "Godot Engine Gear Node", "slot": "left", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("godot", "tscn", "gdscript")},
    {"id": "scratch_blocks", "label": "Scratch/Snap! Blocks", "slot": "right", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("scratch", "snap", "turbowarp", "sb3")},
    {"id": "audio_scope", "label": "CRT Oscilloscope Monitor", "slot": "right", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("oscilloscope", "waveform")},
    {"id": "cachy_fan", "label": "CachyOS Cooling Fan", "slot": "left", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("cachyos_system_map", "system", "temp")},
    {"id": "vector_nib", "label": "Vector Pen Nib Stand", "slot": "right", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("inkscape", "svg", "vector")},
    {"id": "photo_camera", "label": "Photo Camera (Cutout/Studio)", "slot": "right", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("screenshot", "peek", "photo")},
    {"id": "godette_plush", "label": "Godette 3D Plushie (Spinning)", "slot": "right", "layer": "back", "category": "bridge", "unlock_xp": 0, "tool_bindings": ()},
    # Companion Signature Props (Sheet 7)
    {"id": "git_terminal_desk", "label": "Git Terminal Desk", "slot": "left", "layer": "back", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("github_copilot", "ide_git", "git")},
    {"id": "obsidian_crystal_shelf", "label": "Obsidian Crystal Shelf", "slot": "left", "layer": "back", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("obsidian", "vault", "wikilink")},
    {"id": "film_reel_rack", "label": "Cinema Film Reel Rack", "slot": "right", "layer": "back", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("video_player", "mpv", "haruna", "vlc")},
    {"id": "pixel_tablet", "label": "Pixel-Art Drawing Tablet", "slot": "left", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("libresprite", "aseprite", "pixel", "spritesheet")},
    {"id": "octocat_plush", "label": "Aviator Octopus Plush", "slot": "right", "layer": "back", "category": "cozy", "unlock_xp": 15, "tool_bindings": ()},
    {"id": "kdenlive_clapper", "label": "Director's Clapperboard", "slot": "right", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("kdenlive", "mlt", "timeline")},
    {"id": "arcade_cabinet", "label": "Mini Retro Arcade Cabinet", "slot": "left", "layer": "back", "category": "cozy", "unlock_xp": 25, "tool_bindings": ()},
    {"id": "bonsai_tree", "label": "Potted Studio Bonsai Tree", "slot": "right", "layer": "back", "category": "cozy", "unlock_xp": 10, "tool_bindings": ()},
    {"id": "vinyl_turntable", "label": "Lo-Fi Vinyl Turntable", "slot": "right", "layer": "back", "category": "cozy", "unlock_xp": 20, "tool_bindings": ("lofi_tape", "vinyl")},
    # Steam Delivery Girl Props
    {"id": "steam_parcel_box", "label": "Delivery Parcel Stack", "slot": "left", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("steam", "backlog")},
    {"id": "steam_deck_dock", "label": "Docked Handheld PC", "slot": "right", "layer": "fore", "category": "bridge", "unlock_xp": 0, "tool_bindings": ("proton", "deck", "workshop")},
    {"id": "scooter_helmet_cat", "label": "Scooter Helmet & Calico Cat", "slot": "right", "layer": "back", "category": "cozy", "unlock_xp": 0, "tool_bindings": ()},
    {"id": "backlog_shelf", "label": "Game Backlog Shelf", "slot": "left", "layer": "back", "category": "cozy", "unlock_xp": 0, "tool_bindings": ("backlog", "library")},
    # Curated CC0 Furniture Props (see assets/decor/cc0/SOURCES.md)
    {"id": "cc0_cabin_lamp", "label": "CC0 Cabin Lamp", "slot": "right", "layer": "back", "category": "cozy", "unlock_xp": 0, "tool_bindings": (), "cc0": True},
    {"id": "cc0_cabin_shelf", "label": "CC0 Cabin Shelf", "slot": "left", "layer": "back", "category": "cozy", "unlock_xp": 0, "tool_bindings": (), "cc0": True},
    {"id": "cc0_cabin_table", "label": "CC0 Cabin Table", "slot": "left", "layer": "back", "category": "cozy", "unlock_xp": 0, "tool_bindings": (), "cc0": True},
    {"id": "cc0_scifi_chair", "label": "CC0 Sci-Fi Chair", "slot": "right", "layer": "back", "category": "cozy", "unlock_xp": 0, "tool_bindings": (), "cc0": True},
    {"id": "cc0_scifi_screen", "label": "CC0 Sci-Fi Monitor", "slot": "left", "layer": "back", "category": "cozy", "unlock_xp": 0, "tool_bindings": (), "cc0": True},
    {"id": "cc0_pixel_nightstand", "label": "CC0 Pixel Nightstand", "slot": "right", "layer": "back", "category": "cozy", "unlock_xp": 0, "tool_bindings": (), "cc0": True},
    {"id": "cc0_pixel_table", "label": "CC0 Pixel Table", "slot": "left", "layer": "back", "category": "cozy", "unlock_xp": 0, "tool_bindings": (), "cc0": True},
]

WALLPAPER_CATALOG: List[Dict[str, Any]] = [
    {"id": "auto", "label": "Auto (Match Companion)", "unlock_xp": 0, "wall_rgb": (0.20, 0.22, 0.28), "floor_rgb": (0.14, 0.14, 0.18), "trim_rgb": (0.40, 0.44, 0.54), "accent_rgb": (0.45, 0.85, 1.0)},
    {"id": "none", "label": "Minimal Transparent Stage", "unlock_xp": 0, "wall_rgb": (0.0, 0.0, 0.0), "floor_rgb": (0.0, 0.0, 0.0), "trim_rgb": (0.0, 0.0, 0.0), "accent_rgb": (0.0, 0.0, 0.0)},
    {"id": "studio_loft", "label": "Sunlit Studio Loft", "unlock_xp": 0, "wall_rgb": (0.95, 0.90, 0.82), "floor_rgb": (0.64, 0.46, 0.30), "trim_rgb": (0.82, 0.72, 0.58), "accent_rgb": (1.0, 0.78, 0.42)},
    {"id": "cyber_terminal", "label": "Cyber Terminal Den", "unlock_xp": 0, "wall_rgb": (0.12, 0.16, 0.24), "floor_rgb": (0.08, 0.10, 0.16), "trim_rgb": (0.22, 0.30, 0.42), "accent_rgb": (0.24, 0.88, 1.0)},
    {"id": "cozy_cafe", "label": "Study Cafe Corner", "unlock_xp": 20, "wall_rgb": (0.93, 0.88, 0.80), "floor_rgb": (0.58, 0.42, 0.28), "trim_rgb": (0.76, 0.62, 0.46), "accent_rgb": (0.98, 0.62, 0.36)},
    {"id": "pixel_arcade", "label": "Retro 16-Bit Arcade", "unlock_xp": 35, "wall_rgb": (0.20, 0.17, 0.32), "floor_rgb": (0.14, 0.12, 0.24), "trim_rgb": (0.36, 0.30, 0.54), "accent_rgb": (1.0, 0.48, 0.78)},
    {"id": "sakura_attic", "label": "Sakura Studio Attic", "unlock_xp": 15, "wall_rgb": (0.98, 0.91, 0.92), "floor_rgb": (0.78, 0.62, 0.48), "trim_rgb": (0.88, 0.74, 0.72), "accent_rgb": (0.95, 0.55, 0.68)},
    {"id": "forest_cabin", "label": "Cedar Cabin Study", "unlock_xp": 25, "wall_rgb": (0.64, 0.46, 0.31), "floor_rgb": (0.45, 0.31, 0.20), "trim_rgb": (0.36, 0.24, 0.15), "accent_rgb": (0.52, 0.78, 0.46)},
    {"id": "retro_lab", "label": "Amber Retro Lab", "unlock_xp": 40, "wall_rgb": (0.91, 0.87, 0.78), "floor_rgb": (0.22, 0.22, 0.24), "trim_rgb": (0.78, 0.54, 0.22), "accent_rgb": (1.0, 0.72, 0.18)},
    {"id": "starlight_loft", "label": "Starlight Astronomy Loft", "unlock_xp": 60, "wall_rgb": (0.11, 0.13, 0.26), "floor_rgb": (0.22, 0.16, 0.13), "trim_rgb": (0.30, 0.26, 0.46), "accent_rgb": (0.98, 0.86, 0.44)},
]

_WALLPAPER_MAP = {w["id"]: w for w in WALLPAPER_CATALOG}


def default_wallpaper_for_app(app_id: Optional[str]) -> str:
    """Return the themed wallpaper id matching a companion's aesthetic."""
    key = (app_id or "gimp").strip().lower()
    if key in ("gimp", "krita", "inkscape"):
        return "studio_loft"
    if key in ("cachyos", "blender", "github_copilot", "antigravity_tan", "kde_konqi", "kde_kori", "kde_katie") or key.startswith("antigravity_"):
        return "cyber_terminal"
    if key == "obsidian":
        return "starlight_loft"
    if key == "video_player":
        return "retro_lab"
    if key in ("firefox", "pepako_puppet", "audacity", "lmms", "steam"):
        return "cozy_cafe"
    if key in ("libtas", "godot", "scratch", "snap", "turbowarp", "libresprite"):
        return "pixel_arcade"
    return "studio_loft"


def resolve_wallpaper_path(
    wallpaper_id: str,
    app_id: Optional[str] = None,
    assets_dir: Optional[Path] = None,
    rooms_dir: Optional[Path] = None,
) -> Optional[Path]:
    """Locate optional wallpaper PNG for Room Mode (falls back to procedural Cairo backdrop when None)."""
    clean_wp = (wallpaper_id or "auto").strip().lower()
    if clean_wp == "none":
        return None
    if clean_wp == "auto":
        clean_wp = default_wallpaper_for_app(app_id)
    a_dir = Path(assets_dir) if assets_dir is not None else DEFAULT_ASSETS_DIR
    r_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    clean_app = (app_id or "").strip().lower()
    candidates: List[Path] = []
    if clean_app:
        candidates.append(r_dir / clean_app / "decor" / "wallpapers" / f"{clean_wp}.png")
    candidates.append(a_dir / "decor" / "wallpapers" / f"{clean_wp}.png")
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def resolve_prop_for_tool(tool_name: str, app_id: Optional[str] = None) -> str:
    """Map an active tool name (and companion app_id) to the matching interactive furniture prop id."""
    low_t = (tool_name or "").strip().lower()
    low_a = (app_id or "").strip().lower()
    if "jdownloader" in low_t or "crawljob" in low_t or "download" in low_t:
        return "jd_tray"
    if "firefox" in low_t or "browser" in low_t:
        return "mini_browser"
    if "libtas" in low_t or "ltm" in low_t or ("tas" in low_t and low_a == "libtas"):
        return "tas_stopwatch"
    if "blender" in low_t or ".blend" in low_t:
        return "blender_monkey"
    if "libresprite" in low_t or "aseprite" in low_t or "pixel" in low_t or "spritesheet" in low_t or low_a == "libresprite":
        return "pixel_tablet"
    if "proton" in low_t or "workshop" in low_t or "deck" in low_t:
        return "steam_deck_dock"
    if "steam" in low_t or "backlog" in low_t or low_a == "steam":
        return "steam_parcel_box"
    if "kdenlive" in low_t or "mlt" in low_t or low_a == "kdenlive":
        return "kdenlive_clapper"
    if "video_player" in low_t or "mpv" in low_t or "haruna" in low_t or "vlc" in low_t or "bookmark" in low_t or low_a == "video_player":
        return "film_reel_rack"
    if "obsidian" in low_t or "vault" in low_t or "wikilink" in low_t or low_a == "obsidian":
        return "obsidian_crystal_shelf"
    if "github_copilot" in low_t or "ide_git" in low_t or "mcp" in low_t or "git" in low_t or low_a == "github_copilot":
        return "git_terminal_desk"
    if "lofi_tape" in low_t or "vinyl" in low_t:
        return "vinyl_turntable"
    if "godot" in low_t or "tscn" in low_t or "gdscript" in low_t:
        return "godot_gear"
    if "scratch" in low_t or "snap" in low_t or "turbowarp" in low_t or "sb3" in low_t:
        return "scratch_blocks"
    if "cachyos" in low_t or "system_map" in low_t:
        return "cachy_fan"
    if "inkscape" in low_t or "svg" in low_t:
        return "vector_nib"
    if "oscilloscope" in low_t or "waveform" in low_t:
        return "audio_scope"
    if "audacity" in low_t or "lmms" in low_t or "audio" in low_t or "music" in low_t:
        return "synth_deck"
    if "companion_studio" in low_t or "edit_file" in low_t or "write_file" in low_t or "studio" in low_t:
        return "cutting_mat"
    if "run_shell" in low_t or "run_command" in low_t or "read_file" in low_t or "search_code" in low_t:
        return "crt_monitor"
    if "search_threads" in low_t or "rag" in low_t:
        return "bookshelf_rag"
    if "manage_threads" in low_t or "offline_phrases" in low_t:
        return "pinboard_mem"
    if "propose_next_tier_drills" in low_t or "practice" in low_t:
        return "rank_trophy"
    if "agy_theme" in low_t or "theme" in low_t or "palette" in low_t:
        return "palette_tray"
    if "gimp" in low_t or "krita" in low_t or "canvas" in low_t:
        return "easel"
    if "screenshot" in low_t or "peek" in low_t or "camera" in low_t:
        return "photo_camera"
    if "bridge" in low_t:
        return {
            "firefox": "mini_browser",
            "godot": "godot_gear",
            "scratch": "scratch_blocks",
            "snap": "scratch_blocks",
            "turbowarp": "scratch_blocks",
            "libtas": "tas_stopwatch",
            "blender": "blender_monkey",
            "cachyos": "cachy_fan",
            "inkscape": "vector_nib",
            "audacity": "audio_scope",
            "lmms": "synth_deck",
            "gimp": "easel",
            "krita": "palette_tray",
            "pepako_puppet": "cutting_mat",
        }.get(low_a, "bridge_toolbox")
    # Companion-specific fallback for generic tools
    return {
        "firefox": "mini_browser",
        "godot": "godot_gear",
        "scratch": "scratch_blocks",
        "snap": "scratch_blocks",
        "turbowarp": "scratch_blocks",
        "libtas": "tas_stopwatch",
        "blender": "blender_monkey",
        "cachyos": "cachy_fan",
        "inkscape": "vector_nib",
        "audacity": "synth_deck",
        "lmms": "synth_deck",
        "gimp": "easel",
        "krita": "easel",
        "pepako_puppet": "cutting_mat",
    }.get(low_a, "bridge_toolbox")


def get_unlocked_room_items(
    bond_xp: int,
    unlocked_gifts: Optional[Any] = None,
    sandbox_unlock_all: bool = False,
) -> Dict[str, List[str]]:
    """Return lists of unlocked furniture and wallpaper ids at ``bond_xp`` (+ gifts / sandbox)."""
    if sandbox_unlock_all:
        return {
            "furniture": [f["id"] for f in FURNITURE_CATALOG],
            "wallpapers": [w["id"] for w in WALLPAPER_CATALOG],
        }
    xp = max(0, int(bond_xp or 0))
    gift_set = {str(g).strip().lower() for g in (unlocked_gifts or ()) if str(g).strip()}
    furniture = [
        f["id"]
        for f in FURNITURE_CATALOG
        if (f["id"] in gift_set) or (not f.get("gift_only") and int(f.get("unlock_xp", 0)) <= xp)
    ]
    wallpapers = [w["id"] for w in WALLPAPER_CATALOG if int(w.get("unlock_xp", 0)) <= xp]
    return {"furniture": furniture, "wallpapers": wallpapers}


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
    if key in ("firefox", "snap", "scratch", "turbowarp", "libtas"):
        return "vector"
    return "cyber_neon"


FURNITURE_STYLE_CATALOG: List[Dict[str, str]] = [
    {"id": "auto", "label": "Auto (Match Companion)"},
    {"id": "clean", "label": "Clean Original PNG"},
    {"id": "sticker_cutout", "label": "Die-Cut Sticker Border"},
    {"id": "pen_ink", "label": "Pen & Ink Sketch"},
    {"id": "pixel_dither", "label": "Pixel Art (Bayer Dither)"},
    {"id": "cel_flat", "label": "Cel-Shaded Cartoon"},
    {"id": "blueprint", "label": "Technical Blueprint"},
    {"id": "woodcut_cozy", "label": "Cozy Print / Woodcut"},
]
_FURN_STYLE_IDS = frozenset(s["id"] for s in FURNITURE_STYLE_CATALOG)


def resolve_furniture_style(style_id: Optional[str], app_id: Optional[str] = None) -> str:
    """Resolve ``'auto'`` or unknown furniture style ID to a concrete live filter name."""
    clean = str(style_id or "auto").strip().lower()
    if clean != "auto" and clean in _FURN_STYLE_IDS:
        return clean
    key = (app_id or "gimp").strip().lower()
    if key == "obsidian":
        return "pen_ink"
    if key in ("libresprite", "libtas"):
        return "pixel_dither"
    if key in ("gimp", "pepako_puppet"):
        return "sticker_cutout"
    if key in ("krita", "godot", "scratch", "snap", "turbowarp", "steam"):
        return "cel_flat"
    if key in ("blender", "cachyos", "github_copilot", "inkscape") or key.startswith("antigravity_"):
        return "blueprint"
    if key in ("firefox", "audacity", "lmms", "video_player", "kdenlive"):
        return "woodcut_cozy"
    return "sticker_cutout"


def list_custom_furniture(
    app_id: Optional[str] = None,
    rooms_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Discover custom/delivered furniture from ``rooms/<app_id>/decor/furniture/``."""
    import json

    clean_app = (app_id or "").strip().lower()
    if not clean_app:
        return []
    r_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    furn_dir = r_dir / clean_app / "decor" / "furniture"
    if not furn_dir.is_dir():
        return []

    by_id: Dict[str, Dict[str, Any]] = {}
    cat_file = furn_dir / "_custom_catalog.json"
    if cat_file.is_file():
        try:
            loaded = json.loads(cat_file.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                for entry in loaded:
                    if not isinstance(entry, dict):
                        continue
                    fid = str(entry.get("id") or "").strip().lower()
                    if not fid:
                        continue
                    by_id[fid] = {
                        "id": fid,
                        "label": str(entry.get("label") or fid.replace("_", " ").title()),
                        "slot": "left" if str(entry.get("slot") or "right") == "left" else "right",
                        "layer": "fore" if str(entry.get("layer") or "back") == "fore" else "back",
                        "category": "custom",
                        "unlock_xp": 0,
                        "style_preset": str(entry.get("style_preset") or "sticker_cutout"),
                        "tool_bindings": tuple(entry.get("tool_bindings") or ()),
                        "action": dict(entry["action"]) if isinstance(entry.get("action"), dict) else None,
                    }
        except (OSError, json.JSONDecodeError):
            pass

    for png in sorted(furn_dir.glob("*.png")):
        fid = png.stem.strip().lower()
        if not fid or fid.startswith("_") or fid.startswith("."):
            continue
        if fid not in by_id and fid not in _FURNITURE_MAP:
            by_id[fid] = {
                "id": fid,
                "label": fid.removeprefix("custom_").replace("_", " ").title(),
                "slot": "right",
                "layer": "back",
                "category": "custom",
                "unlock_xp": 0,
                "style_preset": "sticker_cutout",
                "tool_bindings": (),
            }
    return list(by_id.values())


def get_effective_furniture_catalog(
    app_id: Optional[str] = None,
    rooms_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Return built-in FURNITURE_CATALOG merged with room-specific custom furniture."""
    out = list(FURNITURE_CATALOG)
    seen = {f["id"] for f in out}
    for item in list_custom_furniture(app_id=app_id, rooms_dir=rooms_dir):
        if item["id"] not in seen:
            seen.add(item["id"])
            out.append(item)
    return out


_ALLOWED_PROP_ACTION_KINDS = frozenset(
    {"prompt", "open_dialog", "open_url", "play_audio", "bridge_action", "peer_task"}
)


def bind_custom_furniture_action(
    app_id: str,
    item_id: str,
    action_spec: Optional[Dict[str, Any]],
    rooms_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Attach (or clear with None) a safe clickable action dict on a custom furniture item."""
    import json
    from .rooms import _atomic_write_text, sanitize_room_id

    clean_app = sanitize_room_id(app_id)
    clean_id = str(item_id or "").strip().lower()
    if not clean_id:
        return {"ok": False, "error": "item_id is required"}

    cleaned_action: Optional[Dict[str, Any]] = None
    if action_spec is not None:
        if not isinstance(action_spec, dict):
            return {"ok": False, "error": "action_spec must be a dict or None"}
        kind = str(action_spec.get("kind") or "").strip().lower()
        target = str(action_spec.get("target") or "").strip()
        if kind not in _ALLOWED_PROP_ACTION_KINDS:
            return {"ok": False, "error": f"Unsupported action kind: {kind!r}"}
        if kind == "open_url" and not target.lower().startswith(("http://", "https://")):
            return {"ok": False, "error": "open_url target must start with http:// or https://"}
        cleaned_action = {
            "kind": kind,
            "target": target[:400],
            "label": str(action_spec.get("label") or "").strip()[:64],
            "params": dict(action_spec["params"]) if isinstance(action_spec.get("params"), dict) else {},
        }

    r_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    furn_dir = r_dir / clean_app / "decor" / "furniture"
    furn_dir.mkdir(parents=True, exist_ok=True)
    cat_file = furn_dir / "_custom_catalog.json"
    entries: List[Dict[str, Any]] = []
    if cat_file.is_file():
        try:
            loaded = json.loads(cat_file.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                entries = [e for e in loaded if isinstance(e, dict)]
        except (OSError, json.JSONDecodeError):
            entries = []

    updated = None
    for entry in entries:
        if str(entry.get("id") or "").strip().lower() == clean_id:
            if cleaned_action is None:
                entry.pop("action", None)
            else:
                entry["action"] = cleaned_action
            updated = entry
            break
    if updated is None:
        updated = {
            "id": clean_id,
            "label": clean_id.removeprefix("custom_").replace("_", " ").title(),
            "slot": "right",
            "layer": "back",
            "category": "custom",
            "unlock_xp": 0,
            "style_preset": "sticker_cutout",
            "tool_bindings": [],
        }
        if cleaned_action is not None:
            updated["action"] = cleaned_action
        entries.append(updated)

    _atomic_write_text(cat_file, json.dumps(entries, indent=2, ensure_ascii=False) + "\n")
    return {"ok": True, "item": updated}


def format_room_context_snippet(
    app_id: str,
    decor_cfg: Optional[Dict[str, Any]],
    rooms_dir: Optional[Path] = None,
) -> str:
    """Compact ~30-token room inventory snippet for LLM room awareness ('' when empty/disabled)."""
    cfg = decor_cfg if isinstance(decor_cfg, dict) else {}
    room_on = bool(cfg.get("room_mode_enabled", False))
    back_ids = [str(x) for x in (cfg.get("room_back_decor") or ()) if str(x).strip()]
    fore_ids = [str(x) for x in (cfg.get("room_fore_props") or ()) if str(x).strip()]
    pin_ids = [str(x) for x in (cfg.get("furniture") or ()) if str(x).strip()]
    custom_items = list_custom_furniture(app_id=app_id, rooms_dir=rooms_dir)
    custom_map = {c["id"]: c for c in custom_items}

    if not room_on and not pin_ids and not fore_ids and not custom_items:
        return ""

    wp = str(cfg.get("room_wallpaper") or "auto")
    if wp == "auto":
        wp = default_wallpaper_for_app(app_id)
    style = resolve_furniture_style(cfg.get("room_furniture_style", "auto"), app_id=app_id)
    all_placed = []
    seen = set()
    for fid in back_ids + fore_ids + pin_ids:
        if fid in seen:
            continue
        seen.add(fid)
        cinfo = custom_map.get(fid)
        if cinfo is not None:
            mark = "★⚡" if cinfo.get("action") else "★"
            all_placed.append(f"{cinfo['label']}{mark}")
        else:
            all_placed.append(fid)
    props_txt = ", ".join(all_placed[:12]) if all_placed else "empty"
    if len(all_placed) > 12:
        props_txt += f" (+{len(all_placed) - 12} more)"
    mode_lbl = "ON" if room_on else "off"
    return f"Room={mode_lbl} | wallpaper={wp} | furn_style={style} | props=[{props_txt}]"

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
        self.furniture_style: str = "auto"

        self.temp_charms: Dict[str, float] = {}
        self.temp_agents: Dict[str, Dict[str, Any]] = {}
        self.agent_phys: Dict[str, Dict[str, float]] = {}
        self.nano_banana_target_agent: Optional[str] = None
        self.elapsed_s: float = 0.0

    def _effective_furn_map(self) -> Dict[str, Dict[str, Any]]:
        m = dict(_FURNITURE_MAP)
        for item in list_custom_furniture(self.app_id, rooms_dir=self.rooms_dir):
            m[item["id"]] = item
        return m

    def sync_from_decor(self, decor: Optional[Dict[str, Any]], app_id: Optional[str] = None) -> None:
        if app_id is not None:
            self.app_id = (app_id or "gimp").strip().lower()
        d = decor if isinstance(decor, dict) else {}
        furn_map = self._effective_furn_map()
        self.pinned_charms = [cid for cid in (d.get("charms") or []) if cid in _CHARM_MAP]
        self.pinned_furniture = [fid for fid in (d.get("furniture") or []) if fid in furn_map]
        self.pinned_agents = [aid for aid in (d.get("orbiting_helpers") or []) if aid in _AGENT_MAP]
        self.auto_hook_agents = bool(d.get("auto_hook_agents", True))
        raw_style = str(d.get("room_furniture_style") or "auto").strip().lower()
        self.furniture_style = raw_style if raw_style in _FURN_STYLE_IDS else "auto"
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
        stage_anchor: Optional[Tuple[float, float]] = None,
    ) -> Dict[str, List[Dict[str, Any]]]:
        fx_base, fy_base = stage_anchor if stage_anchor is not None else (anchor_x, anchor_y)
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
            ax = fx_base + mult * (mascot_w * 0.44)
            ay = fy_base - 2.0 + phys["hop_y"]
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
        resolved_fstyle = resolve_furniture_style(self.furniture_style, self.app_id)
        furn_map = self._effective_furn_map()
        furniture: List[Dict[str, Any]] = []
        left_idx = 0
        right_idx = 0
        for fid in self.pinned_furniture:
            info = furn_map.get(fid)
            if not info:
                continue
            if info["slot"] == "left":
                fx = fx_base - mascot_w * 0.47 - left_idx * 26.0
                left_idx += 1
            else:
                fx = fx_base + mascot_w * 0.47 + right_idx * 26.0
                right_idx += 1
            furniture.append(
                {
                    "id": fid,
                    "x": fx,
                    "y": fy_base - 4.0,
                    "size": 40.0,
                    "style_hint": furn_style,
                    "furniture_style": resolved_fstyle,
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
