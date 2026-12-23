"""Per-companion editable practice roadmaps, skill-rank XP tracker, and procedural GIMP drill canvases."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
import uuid

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .rooms import DEFAULT_ROOMS_DIR, sanitize_room_id

GIMP_SHARED_PROGRESS_PATH = Path.home() / ".config" / "ai_gimp_addons" / "learning_progress.json"
DEFAULT_PRACTICE_CACHE_DIR = Path.home() / ".cache" / "ai_gimp_addons" / "practice"

SKILL_RANKS: Tuple[Tuple[int, int, str], ...] = (
    (0, 1, "Novice"),
    (100, 2, "Apprentice"),
    (250, 3, "Journeyman"),
    (450, 4, "Specialist"),
    (700, 5, "Master"),
    (1000, 6, "Grandmaster"),
)

GRADE_XP = {
    "S": 90,
    "A": 75,
    "B": 55,
    "C": 35,
    "D": 20,
}

# Exact 18 GIMP Mastery IDs matching ai_gimp_addons/shared/ai_lab/learning_roadmap.py
GIMP_MASTERY_TRACK: List[Dict[str, Any]] = [
    {"id": "t1_layers", "tier": 1, "title": "Build on Separate Layers", "goal": "Keep base art and edits separated across at least 2 layers.", "hint": "Shift+Ctrl+N or Duplicate Layer."},
    {"id": "t1_masks", "tier": 1, "title": "Hide Pixels with a Layer Mask", "goal": "Use a Layer Mask instead of the Eraser so mistakes remain reversible.", "hint": "Right-click layer -> Add Layer Mask."},
    {"id": "t1_snapshots", "tier": 1, "title": "Branch a Snapshot Before Risky Edits", "goal": "Save at least 2 snapshots in the Undo Snapshot Tree before experimenting.", "hint": "Filters -> AI Lab -> Beginner Guardrails & Undo Tree."},
    {"id": "t2_quickmask", "tier": 2, "title": "Refine Edges in Quick Mask", "goal": "Draw a rough selection, press Shift+Q, and paint edges cleanly with a soft brush.", "hint": "Use Free Select or Black Magic Select, then Shift+Q."},
    {"id": "t2_cutout_blend", "tier": 2, "title": "Clean Cutout Integration", "goal": "Place a cutout on its own layer above a background with matched lighting.", "hint": "Select -> Shrink 1px + Feather 1px, or Photo Studio color-match."},
    {"id": "t2_saved_channel", "tier": 2, "title": "Save & Reuse Selections", "goal": "Store complex selections for reuse instead of re-selecting from scratch.", "hint": "Select -> Save to Channel."},
    {"id": "t3_value_spread", "tier": 3, "title": "Clear Light-to-Dark Separation", "goal": "Achieve a readable value spread (>= 0.45) checked in grayscale.", "hint": "Toggle [Check] Grayscale Values -> Colors -> Curves."},
    {"id": "t3_anti_mud", "tier": 3, "title": "Break Up Muddy Midtones", "goal": "Keep muddy low-chroma midtone buildup at or below 30% of the canvas.", "hint": "Inspect Mud Heat Map; shift shadow hue/chroma cleanly."},
    {"id": "t3_dodge_burn", "tier": 3, "title": "Non-Destructive 50% Gray Dodge & Burn", "goal": "Sculpt highlights & shadows on a neutral gray Soft Light/Overlay layer.", "hint": "Photo Studio -> 50% Gray Dodge & Burn."},
    {"id": "t4_freq_sep", "tier": 4, "title": "Separate Color from Texture", "goal": "Use Frequency Separation to clean blotches without smearing grain detail.", "hint": "Photo Studio -> Frequency Separation."},
    {"id": "t4_sat_control", "tier": 4, "title": "Tame Retina-Burn Saturation", "goal": "Keep oversaturated neon pixels under 12% so accents stand out intentionally.", "hint": "Colors -> Saturation / Hue-Chroma."},
    {"id": "t4_luma_grade", "tier": 4, "title": "Split-Tone Shadows & Highlights", "goal": "Grade lights and darks separately using luminosity masks.", "hint": "Photo Studio -> Luminosity Masks -> Curves."},
    {"id": "t5_qbist_paintover", "tier": 5, "title": "3D Paint-Over on Procedural Forms", "goal": "Layer a Qbist / shader texture with normal/clay shading and paint highlights over it.", "hint": "Qbist Lab -> export Color + 3D Clay."},
    {"id": "t5_sprite_tile", "tier": 5, "title": "Seamless Pixel-Art Tile", "goal": "Quantize colors cleanly and verify edges wrap seamlessly in a 3x3 grid.", "hint": "Sprite Lab -> Half-Offset Wrap + seam score."},
    {"id": "t5_gif_opt", "tier": 5, "title": "Flicker-Free Optimized GIF/WebP", "goal": "Build a multi-frame stack with shared palette harmonization and frame-diff tags.", "hint": "GIF & Animation Studio -> Harmonize Palette."},
    {"id": "t6_gegl_fx", "tier": 6, "title": "Non-Destructive GEGL Filter Stack", "goal": "Keep blurs, glows, and color tweaks editable as live layer effects.", "hint": "Toggle Non-Destructive fx badge in Layers dock."},
    {"id": "t6_batch_auto", "tier": 6, "title": "Automate Repetitive Edits", "goal": "Save a reusable preset recipe for batch resizing, watermarking, or effect ramps.", "hint": "File -> Batch Studio -> Save Preset JSON."},
    {"id": "t6_graduate", "tier": 6, "title": "Graduate: Recreate an AI Edit Manually", "goal": "Pick a favorite AI Lab result and recreate its look using only native GIMP tools.", "hint": "Curves, Layer Masks, Dodge/Burn, Quick Mask, GEGL effects."},
]

# Steep "30 Days of Godot (Accelerated)" challenge across 6 escalating sprints
GODOT_30_DAY_TRACK: List[Dict[str, Any]] = [
    # Sprint 1 (Tier 1): Nodes, Signals & Physics
    {"id": "gd_d01", "tier": 1, "title": "Day 1: Scene Composition & Custom Signals", "goal": "Build a decoupled Player + HUD where zero nodes call get_parent() — pure typed signals only.", "hint": "Use signal health_changed(current: int, maximum: int)."},
    {"id": "gd_d02", "tier": 1, "title": "Day 2: Tight 2D Character Controller", "goal": "CharacterBody2D with acceleration, friction, coyote time (0.12s), and jump buffering.", "hint": "Track timers with float countdowns in _physics_process(delta)."},
    {"id": "gd_d03", "tier": 1, "title": "Day 3: Collision Layers & Hurtbox/Hitbox", "goal": "Separate solid physics bodies from Area2D hitbox/hurtbox damage layers with knockback.", "hint": "Name physics layers explicitly in Project Settings."},
    {"id": "gd_d04", "tier": 1, "title": "Day 4: Reusable Projectile & Object Pool", "goal": "Pre-allocate 32 projectiles in a pool manager; fire and recycle with zero runtime instantiate spikes.", "hint": "Toggle visible, process_mode, and collision disabled."},
    {"id": "gd_d05", "tier": 1, "title": "Day 5: Pause Menu, Input Map & Rebinding", "goal": "Build a pausable UI overlay that captures a live key press and saves bindings to user://.", "hint": "Set process_mode = PROCESS_MODE_WHEN_PAUSED on the menu."},
    # Sprint 2 (Tier 2): State Machines & Camera Juice
    {"id": "gd_d06", "tier": 2, "title": "Day 6: Node-Based Finite State Machine", "goal": "Refactor player into Idle/Run/Jump/Fall/Dash State nodes with strict enter/exit/update contracts.", "hint": "Parent StateMachine routes input & physics_update(delta)."},
    {"id": "gd_d07", "tier": 2, "title": "Day 7: AnimationTree & BlendSpace2D", "goal": "Wire directional idle/walk/attack blends driven automatically by velocity vector.", "hint": "Set parameters/BlendSpace2D/blend_position each tick."},
    {"id": "gd_d08", "tier": 2, "title": "Day 8: Camera Juice, Lookahead & Shake", "goal": "Camera2D with velocity lookahead, trauma-squared screen shake, and pixel-snapped smoothing.", "hint": "Decay trauma linearly, apply shake amplitude = trauma * trauma."},
    {"id": "gd_d09", "tier": 2, "title": "Day 9: Hitstop, Flash & Particle Feedback", "goal": "Add 50ms impact hitstop, white hit-flash shader param, and GPUParticles2D burst on hit.", "hint": "Use Engine.time_scale briefly or per-entity pause timers."},
    {"id": "gd_d10", "tier": 2, "title": "Day 10: Mini Boss Arena Checkpoint", "goal": "Combine FSM, hitstop, shake, and 2 attack phases into one playable 60-second fight.", "hint": "Keep attack telegraphs readable >= 0.45s before strike."},
    # Sprint 3 (Tier 3): Shaders, TileMaps & Resources
    {"id": "gd_d11", "tier": 3, "title": "Day 11: Custom Resource Data Pipeline", "goal": "Define @export class_name WeaponData extends Resource and hot-swap 3 distinct weapons.", "hint": "Save .tres instances and load cleanly via typed exports."},
    {"id": "gd_d12", "tier": 3, "title": "Day 12: TileMapLayer Autotiling & Y-Sort", "goal": "Paint a multi-layer arena using terrain bitmasks, physics polygons, and occlusion shapes.", "hint": "Use TileMapLayer nodes (Godot 4.3+) with y_sort_enabled."},
    {"id": "gd_d13", "tier": 3, "title": "Day 13: 2D CanvasItem Shader (Dissolve/Glow)", "goal": "Write a GLSL dissolve shader driven by noise texture and uniform progress 0..1.", "hint": "Use discard or alpha edge glow ramp along threshold."},
    {"id": "gd_d14", "tier": 3, "title": "Day 14: Post-Process Screen Shader & CRT", "goal": "Full-screen ColorRect shader with chromatic aberration pulse triggered on player damage.", "hint": "Sample hint_screen_texture with filter_linear_mipmap."},
    {"id": "gd_d15", "tier": 3, "title": "Day 15: Inventory Grid + Drag & Drop UI", "goal": "Implement get_drag_data / can_drop_data / drop_data over Resource-backed inventory slots.", "hint": "Keep UI purely a view over an InventoryModel Resource."},
    # Sprint 4 (Tier 4): Procedural Gen & Save Systems
    {"id": "gd_d16", "tier": 4, "title": "Day 16: Deterministic Seeded Dungeon Gen", "goal": "Generate connected rooms & corridors from a single int seed using RandomNumberGenerator.", "hint": "Guarantee reachability with flood-fill or MST edges."},
    {"id": "gd_d17", "tier": 4, "title": "Day 17: AStarGrid2D Pathfinding & Chase AI", "goal": "Build enemies that dynamically path around solid TileMapLayer walls with corner safety.", "hint": "Update AStarGrid2D solidity whenever obstacles change."},
    {"id": "gd_d18", "tier": 4, "title": "Day 18: Branching Dialogue JSON Runner", "goal": "Parse a JSON dialogue tree with flags, choices, portrait mood tags, and typewriter pacing.", "hint": "Emit events directly from dialogue nodes to trigger quests."},
    {"id": "gd_d19", "tier": 4, "title": "Day 19: Versioned Save/Load with Checksums", "goal": "Serialize world state atomically to user://save.json with schema_version migration stub.", "hint": "Write temp file then DirAccess.rename_absolute."},
    {"id": "gd_d20", "tier": 4, "title": "Day 20: Background Threaded Scene Loader", "goal": "Async load heavy levels via ResourceLoader.load_threaded_request with live progress bar.", "hint": "Poll load_threaded_get_status inside _process."},
    # Sprint 5 (Tier 5): 3D Lighting, NavMesh AI & Audio
    {"id": "gd_d21", "tier": 5, "title": "Day 21: 3D Third-Person SpringArm Rig", "goal": "CharacterBody3D with mouse-look SpringArm3D, slope snap, and forward-basis movement.", "hint": "Flatten camera basis X/Z onto the ground plane."},
    {"id": "gd_d22", "tier": 5, "title": "Day 22: PBR Lighting, Fog & Volumetric Mood", "goal": "Craft a moody 3D corridor with WorldEnvironment, SDFGI/LightmapGI, and volumetric fog.", "hint": "Use key + cool rim + subtle practical omni lights."},
    {"id": "gd_d23", "tier": 5, "title": "Day 23: NavigationRegion3D Patrol/Alert AI", "goal": "Bake a 3D NavMesh and build sight-cone detection transitioning Patrol -> Chase -> Search.", "hint": "Verify line-of-sight with PhysicsDirectSpaceState3D raycast."},
    {"id": "gd_d24", "tier": 5, "title": "Day 24: Spatial Audio Buses & Ducking", "goal": "Route SFX/Music/UI through AudioBusLayout with dynamic low-pass muffling during pause.", "hint": "Use AudioServer.set_bus_effect_enabled / Tween db."},
    {"id": "gd_d25", "tier": 5, "title": "Day 25: Spatial 3D Shader (Water/Hologram)", "goal": "Write a 3D spatial shader with vertex wave displacement, fresnel rim, and depth fade.", "hint": "Sample hint_depth_texture for soft shoreline foam."},
    # Sprint 6 (Tier 6): Profiling, Exports & Vertical Slice
    {"id": "gd_d26", "tier": 6, "title": "Day 26: Profiler & Draw-Call Optimization", "goal": "Identify your heaviest frame spike in Monitor/Profiler and cut draw calls >= 30%.", "hint": "Batch props with MultiMeshInstance3D / TextureAtlas."},
    {"id": "gd_d27", "tier": 6, "title": "Day 27: Headless Automated Gameplay Tests", "goal": "Write a CLI-runnable SceneTree test script verifying damage, inventory, and save roundtrip.", "hint": "Run godot --headless --script res://tests/run.gd."},
    {"id": "gd_d28", "tier": 6, "title": "Day 28: Accessibility, Scaling & Localization", "goal": "Add CSV translation keys, colorblind-safe silhouettes, and crisp Stretch Mode across 16:9/4:3.", "hint": "Wrap UI labels with tr('KEY') and test pseudo-locale."},
    {"id": "gd_d29", "tier": 6, "title": "Day 29: Clean Release Export Pipeline", "goal": "Configure Linux/Windows export presets, strip debug prints, and verify standalone binary boot.", "hint": "Check missing resource paths in a fresh directory."},
    {"id": "gd_d30", "tier": 6, "title": "Day 30: Shippable 3-Minute Vertical Slice", "goal": "Connect Title -> Core Loop -> Boss/Goal -> Ending -> Instant Restart with zero soft-locks.", "hint": "Record a 30s GIF/clip and write a postmortem note!"},
]

KRITA_TRACK: List[Dict[str, Any]] = [
    {"id": "kr_t1_thumb", "tier": 1, "title": "3-Value Thumbnail Sketch", "goal": "Block a scene using only black, mid-gray, and white before picking any color.", "hint": "Set document soft-proofing or gray layer on top (Color mode)."},
    {"id": "kr_t2_alpha", "tier": 2, "title": "Alpha-Lock Clean Cel Shading", "goal": "Paint shadows inside a silhouette layer using Alpha Lock or Inherit Alpha group.", "hint": "Press 'a' or toggle the checkerboard lock icon."},
    {"id": "kr_t3_lasso", "tier": 3, "title": "Hard-Edge Lasso Color Blocking", "goal": "Sculpt a stylized prop using only Polygonal Selection + crisp fill/brush.", "hint": "Avoid soft airbrush until planes read clearly."},
    {"id": "kr_t4_ao", "tier": 4, "title": "Ambient Occlusion Crease Pass", "goal": "Add tight Multiply crease shadows where overlapping forms meet.", "hint": "Use cool desaturated shadow hues instead of pure black."},
    {"id": "kr_t5_harmony", "tier": 5, "title": "Limited 4-Hue Color Key", "goal": "Repaint a thumbnail with 1 dominant, 1 shadow complement, and 1 focal accent.", "hint": "Gamut Mask in Krita's Artistic Color Selector."},
    {"id": "kr_t6_anim", "tier": 6, "title": "8-Frame Looping Idle Cycle", "goal": "Animate a clean squash-and-stretch idle loop on Krita's Animation Timeline.", "hint": "Enable Onion Skins (red prev / green next)."},
]

INKSCAPE_TRACK: List[Dict[str, Any]] = [
    {"id": "ink_t1_bezier", "tier": 1, "title": "Minimal-Node Bezier Trace", "goal": "Trace a curved silhouette using fewer than 10 smooth cusp/auto-smooth nodes.", "hint": "Prefer extreme horizontal/vertical anchor points."},
    {"id": "ink_t2_bool", "tier": 2, "title": "Boolean Path Construction", "goal": "Build a clean badge/emblem using Union, Difference, and Intersection.", "hint": "Ctrl++ / Ctrl+- / Ctrl+*."},
    {"id": "ink_t3_clones", "tier": 3, "title": "Live Symmetry & Tiled Clones", "goal": "Create a mirrored mascot or radial emblem using Live Path Effects (Mirror).", "hint": "Path -> Path Effects -> Mirror Symmetry."},
    {"id": "ink_t4_grad", "tier": 4, "title": "Crisp Vector Gradient Shading", "goal": "Shade a glossy icon with layered linear + radial gradients and clipped rim highlights.", "hint": "Use subtle opacity stops instead of harsh pure white."},
    {"id": "ink_t5_grid", "tier": 5, "title": "Pixel-Aligned 24x24 SVG Icon", "goal": "Snap strokes cleanly to a 1px grid so the icon stays sharp at toolbar sizes.", "hint": "Enable Snap to Grids + Preview in Icon Preview window."},
    {"id": "ink_t6_clean", "tier": 6, "title": "Optimized Plain SVG Export", "goal": "Convert strokes cleanly, group by layer, and export compact Plain SVG.", "hint": "File -> Save As -> Optimized/Plain SVG."},
]

AUDACITY_TRACK: List[Dict[str, Any]] = [
    {"id": "aud_t1_noise", "tier": 1, "title": "Clean Noise Reduction", "goal": "Sample room tone and remove hiss cleanly without robotic watery artifacts.", "hint": "Effect -> Noise Reduction -> Get Profile (6-9 dB)."},
    {"id": "aud_t2_chain", "tier": 2, "title": "Vocal EQ + Compression Chain", "goal": "Roll off rumble (<80Hz), boost clarity gently, and tame peaks with Compressor.", "hint": "Apply as a Macro or non-destructive Realtime Effects."},
    {"id": "aud_t3_env", "tier": 3, "title": "Envelope Ducking Automation", "goal": "Smoothly duck background music under voice peaks using Envelope Tool (F2).", "hint": "Aim for -12 to -18 dB bed under speech."},
    {"id": "aud_t4_mix", "tier": 4, "title": "Balanced 3-Track Mix", "goal": "Pan and level drums, bass, and lead cleanly with headroom below -1 dB.", "hint": "Check stereo clipping indicator before export."},
    {"id": "aud_t5_glitch", "tier": 5, "title": "Sound Design / Meme SFX Layer", "goal": "Stack pitch-shift, Paulstretch, and reversed reverb into one punchy sting.", "hint": "Duplicate track first so dry signal stays intact."},
    {"id": "aud_t6_lufs", "tier": 6, "title": "Target Loudness Master Export", "goal": "Normalize integrated loudness cleanly and export tagged WAV/OGG.", "hint": "Effect -> Loudness Normalization (-14 LUFS web / -16 pod)."},
]

GENERIC_STARTER_TRACK: List[Dict[str, Any]] = [
    {"id": "gen_t1_setup", "tier": 1, "title": "Configure Your Baseline Workflow", "goal": "Organize shortcuts, templates, or bookmarks for one repeatable task.", "hint": "Add custom drills below tailored to this companion!"},
    {"id": "gen_t2_drill", "tier": 2, "title": "First Focused 15-Minute Drill", "goal": "Complete one self-contained exercise without jumping between distractions.", "hint": "Ask your companion to grade your output and assign the next drill."},
    {"id": "gen_t3_review", "tier": 3, "title": "Critique & Iterate Twice", "goal": "Save Version A, note one specific flaw, and ship an improved Version B.", "hint": "Record lessons learned in this room's memory."},
]

FIGURES_MAKER_TRACK: List[Dict[str, Any]] = [
    {"id": "fig_t1_desk_motion", "tier": 1, "title": "Set Up Kami's Desk & Motion", "goal": "Turn on the Workdesk Ledge stage and compare Smooth Spring vs 2.5D Puppet motion.", "hint": "Right-click mascot -> Appearance & Rig -> Stage Frame / Motion Style."},
    {"id": "fig_t1_placeholder", "tier": 1, "title": "Hand-Craft a Placeholder Companion", "goal": "Create a new companion in Companion Studio using Placeholder + Hat/Mask or Spriteless mode.", "hint": "Open Companion Studio -> Create by Hand, pick an accessory (e.g. hardhat or visor)."},
    {"id": "fig_t2_miniapp", "tier": 2, "title": "Author a Custom mini_app.json", "goal": "Add or customize a quick-action button on your companion's mini_app_bar.", "hint": "Companion Studio -> Hand Editor -> mini_app.json, then Validate."},
    {"id": "fig_t2_interactions", "tier": 2, "title": "Create Gated Interactions", "goal": "Add one non-intrusive idle check and one intrusive: true gag in interactions.json.", "hint": "Intrusive gags stay disabled until opted in per room."},
    {"id": "fig_t3_rig", "tier": 3, "title": "Hand-Edit a Multi-Part rig.json", "goal": "Inspect or adjust pivots, z-order, and 2.5D parallax depth on a cutout rig.", "hint": "See docs/COMPANION_MAKER_GUIDE.md section 3 for the rig.json schema."},
    {"id": "fig_t3_engine", "tier": 3, "title": "Write & Validate a Custom sprite_engine.py", "goal": "Create a custom SpriteEngineBase subclass exposing create_engine() and pass Studio validation.", "hint": "Check 'Include starter sprite_engine.py' in Companion Studio -> Create by Hand."},
    {"id": "fig_t4_bridge", "tier": 4, "title": "Connect an App or Script Bridge", "goal": "Send a live /state or /event payload to http://127.0.0.1:18421 and see it reflected in Figures.", "hint": "Try: python3 -m bridges.common --state --app pepako_puppet --summary 'Hello!'"},
    {"id": "fig_t4_pack", "tier": 4, "title": "Export & Install a .companionpack.zip", "goal": "Package your handcrafted companion and install it cleanly inside a Kami-only sandbox.", "hint": "Use Companion Forge & Packs -> Export & Server, then test with scripts/figures_base.py."},
]

TRACK_LABELS: Tuple[Tuple[str, str], ...] = (
    ("pepako_puppet", "Figures Maker: Build Your Own Companion (8 drills)"),
    ("gimp", "GIMP 3.2 Mastery (18 drills)"),
    ("godot", "Godot: 30-Day Steep Challenge"),
    ("krita", "Krita Digital Painting (6 drills)"),
    ("inkscape", "Inkscape Vector Craft (6 drills)"),
    ("audacity", "Audacity Audio Lab (6 drills)"),
)

CURRICULA: Dict[str, List[Dict[str, Any]]] = {
    "pepako_puppet": FIGURES_MAKER_TRACK,
    "gimp": GIMP_MASTERY_TRACK,
    "godot": GODOT_30_DAY_TRACK,
    "krita": KRITA_TRACK,
    "inkscape": INKSCAPE_TRACK,
    "audacity": AUDACITY_TRACK,
}

GIMP_PRACTICE_CANVASES: Tuple[Tuple[str, str, str], ...] = (
    ("muddy_landscape", "Muddy Landscape (Value / Curves)", "Deliberately flat low-contrast hills — push darks/lights apart and clear mud."),
    ("cutout_halo_subject", "Cutout Halo Subject (Masks / Blend)", "Bright foreground badge with faint white edge fringe — mask cleanly and match lighting."),
    ("blemish_retouch_plate", "Blemish Retouch Plate (Freq Sep / D&B)", "Smooth lit sphere with dust specks & hot-spot — separate texture from color."),
    ("noisy_horizon_photo", "Noisy Tilted Horizon (Straighten / Levels)", "Tilted horizon + grain + slight highlight clip — level, denoise, and balance."),
    ("raw_sprite_canvas", "Raw Sprite Blob (Palette / Outline)", "Rough multi-tone pixel creature — quantize palette, add clean outline, check 3x3."),
)


def list_available_tracks() -> List[Tuple[str, str]]:
    return list(TRACK_LABELS)


def compute_skill_rank(xp: int) -> Dict[str, Any]:
    """Map cumulative XP to a rank label, tier (1..6), and next-rank threshold."""
    clean_xp = max(0, int(xp or 0))
    cur_floor, cur_tier, cur_name = SKILL_RANKS[0]
    next_floor = None
    next_name = None
    for idx, (floor, tier, name) in enumerate(SKILL_RANKS):
        if clean_xp >= floor:
            cur_floor, cur_tier, cur_name = floor, tier, name
            if idx + 1 < len(SKILL_RANKS):
                next_floor = SKILL_RANKS[idx + 1][0]
                next_name = SKILL_RANKS[idx + 1][2]
            else:
                next_floor = None
                next_name = None
    return {
        "xp": clean_xp,
        "tier": cur_tier,
        "rank": cur_name,
        "floor_xp": cur_floor,
        "next_xp": next_floor,
        "next_rank": next_name,
    }


def get_room_progress_path(app_id: str, rooms_dir: str | Path | None = None) -> Path:
    base = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    return base / sanitize_room_id(app_id) / "learning_progress.json"


def _empty_progress(app_id: str) -> Dict[str, Any]:
    return {
        "version": 2,
        "app_id": sanitize_room_id(app_id),
        "completed": {},
        "custom_challenges": [],
        "skill": {"xp": 0, "rank": "Novice", "tier": 1, "grades": []},
        "active_drill": None,
        "updated_at": "",
    }


def _read_json_dict(path: Path) -> Optional[Dict[str, Any]]:
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def load_companion_progress(
    app_id: str,
    rooms_dir: str | Path | None = None,
    gimp_progress_path: str | Path | None = None,
) -> Dict[str, Any]:
    """Load per-companion learning_progress.json (merging shared GIMP progress for 'gimp')."""
    clean_id = sanitize_room_id(app_id)
    path = get_room_progress_path(clean_id, rooms_dir=rooms_dir)
    raw = _read_json_dict(path)
    doc = _empty_progress(clean_id)
    if raw:
        if isinstance(raw.get("completed"), dict):
            doc["completed"] = dict(raw["completed"])
        if isinstance(raw.get("custom_challenges"), list):
            doc["custom_challenges"] = [dict(c) for c in raw["custom_challenges"] if isinstance(c, dict)]
        if isinstance(raw.get("skill"), dict):
            xp = int(raw["skill"].get("xp", 0) or 0)
            rk = compute_skill_rank(xp)
            doc["skill"] = {
                "xp": rk["xp"],
                "rank": rk["rank"],
                "tier": rk["tier"],
                "grades": list(raw["skill"].get("grades") or []),
            }
        if isinstance(raw.get("active_drill"), dict):
            doc["active_drill"] = dict(raw["active_drill"])
        doc["updated_at"] = str(raw.get("updated_at") or "")

    # Bidirectionally merge completed GIMP mastery entries from Step 3 Guardrails
    if clean_id == "gimp":
        shared_p = Path(gimp_progress_path) if gimp_progress_path is not None else GIMP_SHARED_PROGRESS_PATH
        shared_doc = _read_json_dict(shared_p)
        if shared_doc and isinstance(shared_doc.get("completed"), dict):
            for cid, entry in shared_doc["completed"].items():
                if cid not in doc["completed"]:
                    doc["completed"][cid] = dict(entry) if isinstance(entry, dict) else {"completed_at": "", "note": ""}
    return doc


def save_companion_progress(
    app_id: str,
    data: Dict[str, Any],
    rooms_dir: str | Path | None = None,
    gimp_progress_path: str | Path | None = None,
    sync_gimp_shared: bool = True,
) -> Path:
    """Save per-companion learning_progress.json atomically and sync 'gimp' completions back."""
    clean_id = sanitize_room_id(app_id)
    path = get_room_progress_path(clean_id, rooms_dir=rooms_dir)
    payload = _empty_progress(clean_id)
    payload.update({k: v for k, v in (data or {}).items() if k != "app_id"})
    payload["version"] = 2
    payload["app_id"] = clean_id
    rk = compute_skill_rank(int((payload.get("skill") or {}).get("xp", 0) or 0))
    payload.setdefault("skill", {})
    payload["skill"]["xp"] = rk["xp"]
    payload["skill"]["rank"] = rk["rank"]
    payload["skill"]["tier"] = rk["tier"]
    payload["skill"].setdefault("grades", [])
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    _atomic_write_json(path, payload)

    if clean_id == "gimp" and sync_gimp_shared:
        shared_p = Path(gimp_progress_path) if gimp_progress_path is not None else GIMP_SHARED_PROGRESS_PATH
        gimp_ids = {c["id"] for c in GIMP_MASTERY_TRACK}
        existing_shared = _read_json_dict(shared_p) or {"version": 1, "completed": {}, "updated_at": ""}
        merged_comp = {
            cid: entry for cid, entry in (payload.get("completed") or {}).items() if cid in gimp_ids
        }
        existing_shared["version"] = 1
        existing_shared["completed"] = merged_comp
        existing_shared["updated_at"] = payload["updated_at"]
        try:
            _atomic_write_json(shared_p, existing_shared)
        except OSError:
            pass
    return path


def get_track_challenges(
    app_id: str,
    progress: Optional[Dict[str, Any]] = None,
    track_override: Optional[str] = None,
) -> List[Dict[str, Any]]:
    key = sanitize_room_id(track_override or app_id)
    base = [dict(c, custom=False) for c in CURRICULA.get(key, GENERIC_STARTER_TRACK)]
    custom = []
    if isinstance(progress, dict):
        for item in progress.get("custom_challenges") or []:
            if isinstance(item, dict) and item.get("id") and item.get("title"):
                custom.append(
                    {
                        "id": str(item["id"]),
                        "tier": max(1, min(6, int(item.get("tier", 1) or 1))),
                        "title": str(item["title"]),
                        "goal": str(item.get("goal") or ""),
                        "hint": str(item.get("hint") or ""),
                        "custom": True,
                    }
                )
    return base + custom


def toggle_challenge_done(
    app_id: str,
    challenge_id: str,
    done: bool = True,
    note: str = "",
    rooms_dir: str | Path | None = None,
    gimp_progress_path: str | Path | None = None,
) -> Dict[str, Any]:
    doc = load_companion_progress(app_id, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path)
    comp = doc.setdefault("completed", {})
    if done:
        existing = comp.get(challenge_id) if isinstance(comp.get(challenge_id), dict) else {}
        comp[challenge_id] = {
            **existing,
            "completed_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "note": str(note or existing.get("note") or "").strip(),
        }
    else:
        comp.pop(challenge_id, None)
    save_companion_progress(app_id, doc, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path)
    return doc


def add_custom_challenge(
    app_id: str,
    title: str,
    goal: str,
    tier: int = 1,
    hint: str = "",
    rooms_dir: str | Path | None = None,
    gimp_progress_path: str | Path | None = None,
) -> Dict[str, Any]:
    clean_title = " ".join(str(title or "").split())
    if not clean_title:
        raise ValueError("Challenge title cannot be empty.")
    doc = load_companion_progress(app_id, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path)
    slug = re.sub(r"[^a-z0-9]+", "_", clean_title.lower()).strip("_")[:20] or "drill"
    cid = f"custom_{slug}_{uuid.uuid4().hex[:6]}"
    entry = {
        "id": cid,
        "tier": max(1, min(6, int(tier or 1))),
        "title": clean_title,
        "goal": str(goal or "").strip(),
        "hint": str(hint or "").strip(),
        "custom": True,
    }
    doc.setdefault("custom_challenges", []).append(entry)
    save_companion_progress(app_id, doc, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path)
    return entry


def delete_custom_challenge(
    app_id: str,
    challenge_id: str,
    rooms_dir: str | Path | None = None,
    gimp_progress_path: str | Path | None = None,
) -> bool:
    doc = load_companion_progress(app_id, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path)
    before = len(doc.get("custom_challenges") or [])
    doc["custom_challenges"] = [
        c for c in (doc.get("custom_challenges") or []) if c.get("id") != challenge_id
    ]
    changed = len(doc["custom_challenges"]) != before
    if changed:
        doc.get("completed", {}).pop(challenge_id, None)
        save_companion_progress(app_id, doc, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path)
    return changed


def record_practice_grade(
    app_id: str,
    task_id: str,
    grade: str,
    score: int,
    feedback: str = "",
    next_task: Optional[Dict[str, Any]] = None,
    rooms_dir: str | Path | None = None,
    gimp_progress_path: str | Path | None = None,
) -> Dict[str, Any]:
    """Award XP, append grade history, auto-complete on score >= 70, and store optional next_task."""
    doc = load_companion_progress(app_id, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path)
    g = str(grade or "C").strip().upper()[:1]
    if g not in GRADE_XP:
        g = "B" if int(score) >= 75 else ("C" if int(score) >= 55 else "D")
    clean_score = max(0, min(100, int(round(float(score or 0)))))
    xp_gain = GRADE_XP[g]
    skill = doc.setdefault("skill", {"xp": 0, "rank": "Novice", "tier": 1, "grades": []})
    new_xp = int(skill.get("xp", 0) or 0) + xp_gain
    rk = compute_skill_rank(new_xp)
    skill["xp"] = rk["xp"]
    skill["rank"] = rk["rank"]
    skill["tier"] = rk["tier"]
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    grade_entry = {
        "task_id": str(task_id or "drill"),
        "grade": g,
        "score": clean_score,
        "xp_gain": xp_gain,
        "feedback": str(feedback or "").strip(),
        "graded_at": stamp,
    }
    grades = list(skill.get("grades") or [])
    grades.append(grade_entry)
    skill["grades"] = grades[-40:]

    if task_id and clean_score >= 70:
        doc.setdefault("completed", {})[task_id] = {
            "completed_at": stamp,
            "score": clean_score,
            "grade": g,
            "note": str(feedback or "").strip()[:200],
        }
    if isinstance(next_task, dict) and str(next_task.get("title") or "").strip():
        doc["active_drill"] = {
            "title": str(next_task["title"]).strip(),
            "goal": str(next_task.get("goal") or "").strip(),
            "tier": max(1, min(6, int(next_task.get("tier", rk["tier"]) or rk["tier"]))),
            "hint": str(next_task.get("hint") or "").strip(),
            "assigned_at": stamp,
        }

    save_companion_progress(app_id, doc, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path)
    return {"progress": doc, "grade_entry": grade_entry, "rank": rk}


def summarize_companion_progress(
    app_id: str,
    progress: Optional[Dict[str, Any]] = None,
    rooms_dir: str | Path | None = None,
    gimp_progress_path: str | Path | None = None,
    track_override: Optional[str] = None,
) -> Dict[str, Any]:
    doc = progress if progress is not None else load_companion_progress(
        app_id, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path
    )
    challenges = get_track_challenges(app_id, progress=doc, track_override=track_override)
    comp = doc.get("completed") or {}
    done_count = sum(1 for c in challenges if c["id"] in comp)
    total = len(challenges)
    nxt = next((c for c in challenges if c["id"] not in comp), None)
    skill = doc.get("skill") or {}
    rk = compute_skill_rank(int(skill.get("xp", 0) or 0))
    return {
        "app_id": sanitize_room_id(track_override or app_id),
        "completed_count": done_count,
        "total_count": total,
        "pct": round((done_count / float(max(1, total))) * 100.0, 1),
        "rank": rk["rank"],
        "xp": rk["xp"],
        "tier": rk["tier"],
        "next_xp": rk["next_xp"],
        "next_rank": rk["next_rank"],
        "next_challenge": nxt,
        "active_drill": doc.get("active_drill"),
    }


def format_practice_context_snippet(
    app_id: str,
    rooms_dir: str | Path | None = None,
    gimp_progress_path: str | Path | None = None,
) -> str:
    """Return compact 1-2 line context snippet ONLY if a progress file exists (keeps fresh prompts clean)."""
    clean_id = sanitize_room_id(app_id)
    room_p = get_room_progress_path(clean_id, rooms_dir=rooms_dir)
    shared_exists = False
    if clean_id == "gimp":
        sp = Path(gimp_progress_path) if gimp_progress_path is not None else GIMP_SHARED_PROGRESS_PATH
        shared_exists = sp.is_file()
    if not room_p.is_file() and not shared_exists:
        return ""
    summary = summarize_companion_progress(
        clean_id, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path
    )
    parts = [
        f"Rank: {summary['rank']} ({summary['xp']} XP, Tier {summary['tier']}) | "
        f"Roadmap: {summary['completed_count']}/{summary['total_count']} ({summary['pct']:.0f}%)"
    ]
    active = summary.get("active_drill")
    nxt = summary.get("next_challenge")
    if isinstance(active, dict) and active.get("title"):
        parts.append(f"Assigned drill: {active['title']}")
    elif isinstance(nxt, dict) and nxt.get("title"):
        parts.append(f"Next milestone: {nxt['title']}")
    return " | ".join(parts)


# ---------------------------------------------------------------------------
# Offline Procedural GIMP Practice Canvases
# ---------------------------------------------------------------------------


def generate_gimp_practice_image(
    preset_id: str = "muddy_landscape",
    out_path: str | Path | None = None,
    size: Tuple[int, int] = (768, 512),
) -> Path:
    """Generate a zero-API-cost procedural PNG drill canvas tailored to GIMP mastery exercises."""
    w, h = max(64, int(size[0])), max(64, int(size[1]))
    key = str(preset_id or "muddy_landscape").strip().lower()
    rng = np.random.default_rng(1337)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = xx / max(1.0, float(w - 1))
    ny = yy / max(1.0, float(h - 1))

    if key == "muddy_landscape":
        # Low-contrast murky brownish-olive hills + dull sky
        sky = np.stack([128 - 18 * ny, 126 - 16 * ny, 120 - 10 * ny], axis=-1)
        arr = sky.copy()
        for amp, freq, phase, base_y, col in (
            (0.08, 4.5, 0.2, 0.44, (112, 110, 102)),
            (0.07, 6.2, 1.1, 0.58, (104, 100, 90)),
            (0.05, 8.0, 2.3, 0.72, (94, 88, 78)),
        ):
            ridge = base_y + amp * np.sin(nx * freq + phase) + 0.02 * np.cos(nx * freq * 2.1)
            mask = ny >= ridge
            arr[mask] = np.array(col, dtype=np.float32)
        arr += rng.normal(0.0, 3.0, size=arr.shape)
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB").filter(
            ImageFilter.GaussianBlur(radius=1.2)
        )
    elif key == "cutout_halo_subject":
        # Rich dusk gradient backdrop + bright geometric emblem with intentional white halo fringe
        bg = np.stack(
            [
                28 + 110 * (1.0 - ny) + 40 * nx,
                32 + 65 * (1.0 - ny),
                74 + 120 * ny * (1.0 - 0.5 * nx),
            ],
            axis=-1,
        )
        img = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8), mode="RGB")
        draw = ImageDraw.Draw(img)
        cx, cy, rad = w * 0.5, h * 0.5, min(w, h) * 0.28
        # Faint bright halo fringe around subject
        draw.ellipse((cx - rad - 5, cy - rad - 5, cx + rad + 5, cy + rad + 5), fill=(238, 240, 244))
        draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(235, 130, 52))
        pts = [
            (cx, cy - rad * 0.75),
            (cx + rad * 0.55, cy + rad * 0.52),
            (cx - rad * 0.55, cy + rad * 0.52),
        ]
        draw.polygon(pts, fill=(250, 224, 148))
    elif key == "blemish_retouch_plate":
        # Smooth lit sphere on studio backdrop with dust specks & harsh specular hot-spot
        arr = np.full((h, w, 3), (46.0, 50.0, 58.0), dtype=np.float32)
        cx, cy, r = w * 0.5, h * 0.52, min(w, h) * 0.34
        dx, dy = (xx - cx) / r, (yy - cy) / r
        d2 = dx * dx + dy * dy
        inside = d2 <= 1.0
        nz = np.sqrt(np.clip(1.0 - d2, 0.0, 1.0))
        ndotl = np.clip(-0.45 * dx - 0.55 * dy + 0.70 * nz, 0.0, 1.0)
        spec = np.power(np.clip(-0.35 * dx - 0.45 * dy + 0.82 * nz, 0.0, 1.0), 28.0)
        skin = np.stack([185 * ndotl + 38, 132 * ndotl + 28, 108 * ndotl + 25], axis=-1) + 120.0 * spec[..., None]
        arr[inside] = skin[inside]
        # Subtle texture grain + blotches
        arr += rng.normal(0.0, 2.5, size=arr.shape)
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
        draw = ImageDraw.Draw(img)
        for _ in range(18):
            ang = float(rng.uniform(0.0, 2.0 * np.pi))
            dist = float(rng.uniform(0.1, 0.82)) * r
            px, py = cx + np.cos(ang) * dist, cy + np.sin(ang) * dist
            rad = float(rng.uniform(3.0, 7.0))
            draw.ellipse((px - rad, py - rad, px + rad, py + rad), fill=(115, 72, 62))
    elif key == "noisy_horizon_photo":
        # Tilted horizon + grain + mildly clipped sun patch
        tilt = (nx - 0.5) * 0.16
        sky_mask = (ny + tilt) < 0.54
        arr = np.empty((h, w, 3), dtype=np.float32)
        arr[sky_mask] = np.stack([120 + 135 * np.clip(1.0 - ny * 1.4, 0, 1), 150 + 85 * (1.0 - ny), 210 + 35 * (1.0 - ny)], axis=-1)[sky_mask]
        arr[~sky_mask] = np.stack([55 + 40 * ny, 78 + 30 * ny, 96 + 20 * ny], axis=-1)[~sky_mask]
        # Clipped bright sun disc
        sun_d = np.sqrt((xx - w * 0.72) ** 2 + (yy - h * 0.28) ** 2)
        arr[sun_d < min(w, h) * 0.08] = 255.0
        arr += rng.normal(0.0, 14.0, size=arr.shape)
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
    elif key == "raw_sprite_canvas":
        # Rough low-res multi-tone creature blob scaled up with nearest-neighbor
        sw, sh = 32, 32
        small = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        sd = ImageDraw.Draw(small)
        sd.ellipse((6, 7, 26, 25), fill=(72, 165, 110, 255))
        sd.ellipse((9, 9, 23, 21), fill=(108, 212, 142, 255))
        sd.rectangle((11, 13, 14, 16), fill=(25, 30, 38, 255))
        sd.rectangle((18, 13, 21, 16), fill=(25, 30, 38, 255))
        sd.rectangle((12, 13, 13, 14), fill=(245, 250, 255, 255))
        sd.rectangle((19, 13, 20, 14), fill=(245, 250, 255, 255))
        # Stray noisy pixels to encourage cleanup/quantization
        arr_s = np.asarray(small, dtype=np.uint8).copy()
        for rx, ry, col in ((4, 6, (90, 180, 120, 255)), (27, 20, (60, 140, 100, 255)), (15, 27, (80, 160, 110, 255))):
            arr_s[ry, rx] = col
        # Add mild soft color noise inside opaque pixels
        opaque = arr_s[..., 3] > 0
        noise = rng.integers(-16, 17, size=(sh, sw, 3))
        arr_s[..., :3] = np.clip(arr_s[..., :3].astype(np.int16) + noise * opaque[..., None], 0, 255).astype(np.uint8)
        img = Image.fromarray(arr_s, mode="RGBA").resize((w, h), Image.Resampling.NEAREST)
    else:
        raise ValueError(f"Unknown GIMP practice canvas preset: {preset_id!r}")

    target = Path(out_path) if out_path is not None else (DEFAULT_PRACTICE_CACHE_DIR / f"{key}.png")
    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(target, format="PNG")
    return target


# ---------------------------------------------------------------------------
# LLM Grading & Adaptive Next-Task Prompts
# ---------------------------------------------------------------------------


def build_practice_grade_prompt(
    app_id: str,
    progress_summary: Dict[str, Any],
    active_challenge: Optional[Dict[str, Any]] = None,
    user_notes: str = "",
) -> str:
    """Build a concise prompt asking the companion to grade work honestly and assign the next drill."""
    rank = progress_summary.get("rank", "Novice")
    xp = progress_summary.get("xp", 0)
    tier = progress_summary.get("tier", 1)
    ch_line = (
        f"Active drill: '{active_challenge.get('title')}' — Goal: {active_challenge.get('goal')}"
        if isinstance(active_challenge, dict) and active_challenge.get("title")
        else "Active drill: free practice"
    )
    notes_line = f"User notes: {user_notes.strip()}" if (user_notes or "").strip() else "User notes: (none)"
    return (
        f"Evaluate my {app_id} practice attempt honestly (don't sugarcoat flaws!).\n"
        f"Current rank: {rank} ({xp} XP, Tier {tier}).\n"
        f"{ch_line}\n"
        f"{notes_line}\n"
        "Respond with valid JSON ONLY inside the reply text (no markdown fences):\n"
        '{"grade":"S|A|B|C|D","score":0,"feedback":"1-2 honest sentences",'
        '"next_task":{"title":"short drill title","goal":"concrete 1-line goal","tier":1,"hint":"tool/shortcut tip"}}'
    )


def parse_practice_grade_response(raw_text: str) -> Dict[str, Any]:
    """Parse grade/score/feedback/next_task safely from JSON or fallback prose."""
    txt = str(raw_text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.IGNORECASE | re.DOTALL).strip()
    parsed = None
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            parsed = obj
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if m:
            try:
                obj = json.loads(m.group(0))
                if isinstance(obj, dict):
                    parsed = obj
            except json.JSONDecodeError:
                parsed = None

    if parsed is None:
        m_grade = re.search(r"\bgrade[:\s]+([SABCD])\b", txt, flags=re.IGNORECASE)
        g = m_grade.group(1).upper() if m_grade else "B"
        default_scores = {"S": 95, "A": 85, "B": 72, "C": 58, "D": 40}
        return {
            "grade": g,
            "score": default_scores.get(g, 70),
            "feedback": txt[:260] or "Keep practicing — save a snapshot and try refining contrast and structure.",
            "next_task": None,
        }

    score = max(0, min(100, int(round(float(parsed.get("score", 70) or 70)))))
    g = str(parsed.get("grade") or "").strip().upper()[:1]
    if g not in GRADE_XP:
        g = "S" if score >= 92 else ("A" if score >= 82 else ("B" if score >= 70 else ("C" if score >= 55 else "D")))
    nt = parsed.get("next_task")
    next_task = None
    if isinstance(nt, dict) and str(nt.get("title") or "").strip():
        next_task = {
            "title": str(nt["title"]).strip(),
            "goal": str(nt.get("goal") or "").strip(),
            "tier": max(1, min(6, int(nt.get("tier", 1) or 1))),
            "hint": str(nt.get("hint") or "").strip(),
        }
    return {
        "grade": g,
        "score": score,
        "feedback": str(parsed.get("feedback") or "").strip() or f"Graded {g} ({score}/100).",
        "next_task": next_task,
    }
