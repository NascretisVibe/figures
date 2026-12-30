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

AUDACITY_SOUND_DESIGN_TRACK: List[Dict[str, Any]] = [
    {"id": "asd_1_elemental", "tier": 1, "title": "Elemental Noise & Filter Sculpting", "goal": "Generate a filtered noise texture or pitch sweep in Elemental Sound Lab and shape its tone with resonance.", "hint": "Generate -> Elemental Sound Lab; start at -6 dB peak so ears stay comfortable."},
    {"id": "asd_2_radio_dac", "tier": 1, "title": "Broadcast Radio & Faux-DAC Voice Chain", "goal": "Process a spoken or TTS clip through Faux Analog Broadcast DAC and compare before/after with Ctrl+Z.", "hint": "Try Band 300-3400 Hz, Grit 25%, Warmth 30%, Wow 15%, and subtle 60 Hz hum."},
    {"id": "asd_3_texture_layer", "tier": 2, "title": "Radio Texture, Hum & Squelch Layering", "goal": "Layer a quiet squelch tail, VHS hiss bed, and faint mains hum underneath a fictional announcement track.", "hint": "Generate -> Radio & Broadcast SFX Generator on a second stereo track and pull track gain down -18 to -24 dB."},
    {"id": "asd_4_stutter_chop", "tier": 2, "title": "Rhythmic Stutter & Glitch Micro-Slicing", "goal": "Duplicate a short syllable and run Stutter & Glitch Chopper across Straight, Pitch-Step, and Alternating Reverse styles.", "hint": "Keep Slice Length around 80-160 ms so repeats feel snappy instead of muddy."},
    {"id": "asd_5_macros_safety", "tier": 3, "title": "Inspectable Macro Authoring & Headroom Safety", "goal": "Open Tools -> Macro Manager, inspect an EAS or Voice Lab macro step-by-step, and verify a Limiter caps peaks below -1 dB.", "hint": "Run analyze_wav on your export to confirm 0 clipping bursts and healthy RMS."},
    {"id": "asd_6_labels_bridge", "tier": 3, "title": "Audacity Labels -> Kdenlive Guides Handoff", "goal": "Place cue labels (or run Auto Label Sounds), export labels.txt, and convert them into frame-accurate Kdenlive Guides.", "hint": "Use Audacity Guide's labels_to_kdenlive_guides (always writes to a safe *_guided.kdenlive copy)."},
]

LMMS_TRACK: List[Dict[str, Any]] = [
    {"id": "lmms_t1_layout", "tier": 1, "title": "Tour the 3 Main LMMS Windows", "goal": "Open Song Editor, Beat+Bassline Editor, and Piano Roll side by side and play one demo note.", "hint": "Toolbar icons toggle each window cleanly (F5 Song, F6 Beat+Bassline, F7 Piano Roll)."},
    {"id": "lmms_t1_beat", "tier": 1, "title": "Build an 8-Step Kick & Snare Groove", "goal": "Place a kick on beats 1/3 and snare on 2/4 inside Beat+Bassline Editor at 110-128 BPM.", "hint": "Add Kicker or drop a drum WAV into AudioFileProcessor."},
    {"id": "lmms_t2_bass", "tier": 2, "title": "Write a 4-Bar Bassline in TripleOscillator", "goal": "Create a simple punchy bassline on Song Editor using a low-pass filtered saw/square wave.", "hint": "TripleOscillator -> FUNC tab -> turn on low-pass filter and pull down cutoff."},
    {"id": "lmms_t2_chords", "tier": 2, "title": "Layer Chords & Melody with Scale Highlight", "goal": "Right-click a root key in Piano Roll -> Mark current scale, then write 4 chords + a tiny hook.", "hint": "Sticking to highlighted keys keeps melodies harmonious immediately."},
    {"id": "lmms_t3_fx", "tier": 3, "title": "Route Tracks to FX Mixer Channels", "goal": "Create FX channels for Drums, Bass, and Lead, adjust relative levels, and add light Reverb on Lead.", "hint": "Press F9 for FX Mixer; assign each instrument's 'FX' number box."},
    {"id": "lmms_t3_auto", "tier": 3, "title": "Automate a Filter Sweep (Ctrl+Drag)", "goal": "Add an Automation Track in Song Editor and Ctrl+Drag TripleOscillator's cutoff knob into it.", "hint": "Draw a rising curve over 4 bars to build tension."},
    {"id": "lmms_t4_arrange", "tier": 4, "title": "Arrange an 8-Bar Intro -> Drop -> Outro", "goal": "Paint Beat+Bassline blocks and instrument patterns across Song Editor with one clear contrast shift.", "hint": "Hold Ctrl while dragging patterns to duplicate cleanly."},
    {"id": "lmms_t4_export", "tier": 4, "title": "Export a Clean Headroom WAV/OGG Loop", "goal": "Keep Master peaks below -1 dB (add Limiter if needed) and export via File -> Export.", "hint": "Tick 'Export as loop' for seamless game/background audio."},
]

SNAP_TRACK: List[Dict[str, Any]] = [
    {"id": "snap_t1_motion", "tier": 1, "title": "Move, Turn & Bounce a Sprite", "goal": "Combine `forever`, `move`, and `if on edge, bounce` with a crisp key-press turn control.", "hint": "Start simple with `when green flag clicked`."},
    {"id": "snap_t1_events", "tier": 1, "title": "Coordinate Two Sprites with Broadcasts", "goal": "Have Sprite A broadcast a named message that makes Sprite B change costume and reply.", "hint": "Events/Control -> `broadcast [msg]` + `when I receive [msg]`."},
    {"id": "snap_t2_custom", "tier": 2, "title": "Build a Custom Polygon Block", "goal": "Create a custom command block `draw polygon (sides) (size)` using a repeat loop and `turn 360 / sides`.", "hint": "Right-click scripts area -> Make a block -> add input parameters."},
    {"id": "snap_t2_lists", "tier": 2, "title": "Transform Lists with map / keep / combine", "goal": "Build a list of numbers, filter evens with `keep`, double them with `map`, and sum with `combine`.", "hint": "Variables palette -> gray ring blocks pass functions directly."},
    {"id": "snap_t3_clones", "tier": 3, "title": "Clone Spawner Mini-Game", "goal": "Spawn moving clones that delete themselves on click or edge touch while incrementing a score variable.", "hint": "Use `create a clone of myself` and `when I start as a clone`."},
    {"id": "snap_t4_recursion", "tier": 4, "title": "Recursive Fractal Tree -> Python Mental Model", "goal": "Draw a branching tree with a recursive custom block and base case (`levels = 0`), then describe it as Python `def`.", "hint": "Always put the stopping `if` check at the top of the recursive block."},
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
    ("audacity_sound_design", "Audacity Sound Design & Signal Craft (6 drills)"),
    ("lmms", "LMMS Music Production (8 drills)"),
    ("snap", "Snap! Visual Programming (6 drills)"),
    ("libtas", "LibTAS Frame-Exact Basics (6 drills)"),
    ("blender", "Blender Low-Poly & glTF (6 drills)"),
    ("kdenlive", "Kdenlive Timeline & Export (6 drills)"),
    ("kdenlive_eas", "Kdenlive EAS Scenarios & Broadcast (6 drills)"),
    ("kdenlive_ytp", "Kdenlive YTP & Experimental Chaos (6 drills)"),
    ("github_copilot", "Copilot & Git Peer Workflow (6 drills)"),
    ("obsidian", "Obsidian Vault Craft (6 drills)"),
    ("video_player", "Video Study & Bookmarks (5 drills)"),
    ("libresprite", "Pixel Art & Flipbook Lab (5 drills)"),
    ("steam", "Steam, Proton & Workshop Craft (6 drills)"),
)

KDENLIVE_TRACK: List[Dict[str, Any]] = [
    {"id": "kd_1_proxy", "tier": 1, "title": "Enable Proxy Clips & Project Profile", "goal": "Set matching FPS/resolution and turn on Proxy Clips before loading heavy footage.", "hint": "Kdenlive uses MLT <profile> tags; keep frame rate consistent from start to export."},
    {"id": "kd_2_jkl", "tier": 1, "title": "J/K/L Shuttle & Razor Rhythm", "goal": "Assemble a rough 15-second cut using J/K/L and Shift+R playhead cuts instead of clicking.", "hint": "Double-tap L to scrub faster; delete empty gaps with Remove Space."},
    {"id": "kd_3_keyframes", "tier": 2, "title": "Clean Transform Keyframes", "goal": "Animate a smooth zoom/pan with ease-in/ease-out keyframes on one clip.", "hint": "Add a Transform effect and use Smooth interpolation on both endpoints."},
    {"id": "kd_4_audio", "tier": 2, "title": "Dialogue Clarity & Ducking", "goal": "Put voice on A1, music on A2, and normalize final loudness cleanly.", "hint": "Aim around -14 LUFS for web video with gentle limiter ceiling at -1 dBTP."},
    {"id": "kd_5_scopes", "tier": 3, "title": "Balance Exposure with Scopes", "goal": "Open Waveform / Vectorscope and tweak Lift/Gamma/Gain so shadows aren't crushed.", "hint": "Scopes tell the truth even on uncalibrated laptop displays."},
    {"id": "kd_6_export", "tier": 3, "title": "Tidy H.264 / AV1 Render Preset", "goal": "Export a crisp final MP4 (CRF/quality 18-23) and verify playback + disk usage.", "hint": "Inspect your .kdenlive first with Clap-tan to make sure 0 clips are missing!"},
]

KDENLIVE_EAS_TRACK: List[Dict[str, Any]] = [
    {"id": "eas_1_fonts", "tier": 1, "title": "Broadcast Fonts & Alert Title Card", "goal": "Build a clean fictional alert screen using an installed EASyKIT font (like VCR EAS or STV5730A) inside Kdenlive.", "hint": "Use Clap-tan's list_eas_fonts + create_title_clip(mode='card') or drop a .kdenlivetitle into your bin."},
    {"id": "eas_2_crawl", "tier": 1, "title": "Smooth Scrolling Ticker Crawl", "goal": "Create a horizontal EAS crawl banner that moves smoothly across the bottom bar at a readable speed.", "hint": "Adjust clip duration or startviewport/endviewport X values so text isn't too fast to read."},
    {"id": "eas_3_crt", "tier": 2, "title": "CRT Scanline, RGB Split & Glow Stack", "goal": "Apply a subtle CRT look (scanlines + tiny RGB shift + soft highlight glow) without crushing text legibility.", "hint": "Install the 'EAS CRT' starter preset from Clap-tan's Effect Finder and toggle each effect to hear/see its role."},
    {"id": "eas_4_radio_audio", "tier": 2, "title": "EAS Radio Voice EQ & Ear-Safe Limiter", "goal": "Shape spoken TTS or voice clips into a broadcast-band tone (Band-pass + Compressor) capped by a Limiter.", "hint": "Always keep avfilter.alimiter at the end of the chain (~0.85) so alert tones stay ear-safe!"},
    {"id": "eas_5_interrupt", "tier": 3, "title": "Broadcast Interruption Cut on Guides", "goal": "Place Kdenlive guides marking Pre-Roll, Header Burst, Attention Signal, Voice, and Return-to-Program cuts.", "hint": "Ask Clap-tan to draft a timeline guide plan or add_guides_copy into a safe project copy."},
    {"id": "eas_6_scenario", "tier": 3, "title": "30-Second Fictional Mini-Scenario", "goal": "Combine an alert card, crawl, radio-EQ voiceover, and CRT stack into a tidy 30s fictional broadcast test video.", "hint": "Strictly fictional/entertainment scenarios only — label clearly and verify 0 missing clips before rendering."},
]

KDENLIVE_YTP_TRACK: List[Dict[str, Any]] = [
    {"id": "ytp_1_sentencemix", "tier": 1, "title": "Sentence Mixing & Micro-Crossfades", "goal": "Slice syllables from two spoken lines using Shift+R and splice them into one absurd phrase without pops.", "hint": "Add tiny 1-2 frame audio fades at cut edges so word splices sound crisp instead of clicky."},
    {"id": "ytp_2_stutter", "tier": 1, "title": "Stutter Loop & Reverse Timing Gag", "goal": "Take a 4-8 frame beat, repeat it 3-4 times with decreasing pitch or speed, and finish with a reversed clip.", "hint": "Right-click clip -> Change Speed -> Reverse Clip (or check negative speed) for instant rewind energy."},
    {"id": "ytp_3_weegee", "tier": 2, "title": "Keyframed Weegee Chroma-Key Cutout", "goal": "Key out a solid background on a reaction face/sprite and snap-zoom it over a scene with Transform keyframes.", "hint": "Try the 'YTP Weegee Zoom' starter preset in Effect Finder and pair Chroma Key with Discrete or Smooth keyframes."},
    {"id": "ytp_4_audio_chaos", "tier": 2, "title": "Pitch, Echo & Limiter Discipline", "goal": "Play with Rubberband Pitch Scale and Echo for dramatic shifts while keeping master output capped safely.", "hint": "Stack Pitch -> Echo -> Limiter (avfilter.alimiter) so comedic loud peaks stay punchy without blowing out speakers."},
    {"id": "ytp_5_abstract_stack", "tier": 3, "title": "Abstract Visual Meltdown Stack Order", "goal": "Phase Wave, Distort, and Hue Saturation Intensity together so a calm frame melts into surreal abstract art.", "hint": "Install 'YTP Abstract Melt' and notice how keyframe ramp curves control comedic escalation."},
    {"id": "ytp_6_micro_edit", "tier": 3, "title": "15-Second Abstract YTP Micro-Edit", "goal": "Ship a punchy 15s test reel mixing one sentence splice, one cutout gag, one keyframed meltdown, and clean pacing.", "hint": "Keep projects tidy with Proxy Clips so rapid timeline cuts stay responsive even on modest hardware."},
]

COPILOT_TRACK: List[Dict[str, Any]] = [
    {"id": "cp_1_status", "tier": 1, "title": "Inspect Repo Status & Branch", "goal": "Ask Pearl Mona to inspect your current git branch, dirty count, and HEAD commit.", "hint": "Keep feature work on tidy branches and review git status before staging."},
    {"id": "cp_2_mcp", "tier": 1, "title": "Wire Figures Peer MCP Server", "goal": "Generate the mcpServers JSON snippet for bridges/figures_mcp/figures_mcp_server.py and verify figures_get_status.", "hint": "Works across GitHub Copilot, Antigravity, and VS Code over stdio JSON-RPC."},
    {"id": "cp_3_goal", "tier": 2, "title": "Set a 3-Line Continuity Goal", "goal": "Save a crisp 3-line current_goal.txt so your IDE peer and Figures companions stay aligned across sessions.", "hint": "Use Room Hub or figures_set_room_goal via MCP."},
    {"id": "cp_4_diff", "tier": 2, "title": "Review Diff Before Committing", "goal": "Run diff_summary to audit changed files and keep each commit focused on one logical step.", "hint": "Small atomic commits make rollbacks effortless."},
    {"id": "cp_5_handoff", "tier": 3, "title": "Send a Cross-App Peer Handoff", "goal": "Send a structured peer_handoff note from Copilot/IDE to a creative companion (e.g. Suzanne or Godette).", "hint": "Zero screen-scraping — structured JSON over 127.0.0.1:18421!"},
    {"id": "cp_6_kami", "tier": 3, "title": "Queue a Request to Kami via MCP", "goal": "File a feature or bridge idea directly into Kami's inbox using figures_request_kami.", "hint": "Check Kami Hub inside Figures to review and approve queued requests."},
]

OBSIDIAN_TRACK: List[Dict[str, Any]] = [
    {"id": "ob_1_vault", "tier": 1, "title": "Discover & Audit Your Vault", "goal": "Run vault_stats with Onyx to inspect total notes, word count, and top #tags.", "hint": "Onyx reads ~/.config/obsidian/obsidian.json automatically."},
    {"id": "ob_2_daily", "tier": 1, "title": "Start a Quick Daily Note Habit", "goal": "Check daily_note_status and append one timestamped takeaway or link to today's YYYY-MM-DD.md.", "hint": "Keep daily bullets short — capture first, organize later."},
    {"id": "ob_3_links", "tier": 2, "title": "Heal Broken [[Wikilinks]]", "goal": "Review broken_links from vault_stats and fix or create stubs for your top 2 dangling links.", "hint": "Every resolved link strengthens your graph!"},
    {"id": "ob_4_orphans", "tier": 2, "title": "Adopt an Orphan Note", "goal": "Pick one orphan note with 0 incoming links and connect it to an index or project hub note.", "hint": "Maps of Content (MOCs) keep large vaults effortless to browse."},
    {"id": "ob_5_frontmatter", "tier": 3, "title": "Standardize YAML Frontmatter", "goal": "Add clean title/tags/status YAML frontmatter to a core project note and inspect it with read_note.", "hint": "Consistent keys make Obsidian Bases & Dataview queries sing."},
    {"id": "ob_6_goal", "tier": 3, "title": "Sync Vault Note with Room Goal", "goal": "Mirror your top active project note into Onyx's 3-line current_goal.txt.", "hint": "Gives Onyx instant continuity next time you open Figures."},
]

VIDEO_STUDY_TRACK: List[Dict[str, Any]] = [
    {"id": "vid_1_launch", "tier": 1, "title": "Launch mpv IPC or Haruna/VLC", "goal": "Start mpv with --input-ipc-server=/tmp/figures-mpv.sock (or open Haruna/VLC) and verify player_status.", "hint": "Use Reel-chan's Launch Video Player button for automatic mpv IPC wiring."},
    {"id": "vid_2_bookmark", "tier": 1, "title": "Log Your First Study Timestamp", "goal": "Save a [HH:MM:SS] bookmark note using add_timestamp_bookmark while watching a tutorial or lecture.", "hint": "Bookmarks save cleanly into rooms/video_player/video_bookmarks.md."},
    {"id": "vid_3_speed", "tier": 2, "title": "Dial In Study Playback Speed", "goal": "Adjust playback speed (e.g. 0.75x for tricky animation frames or 1.25x for recaps) via control_playback.", "hint": "mpv preserves pitch smoothly across speed shifts."},
    {"id": "vid_4_abloop", "tier": 2, "title": "Practice an A-B Study Loop", "goal": "Toggle an A-B loop in mpv to study a 5-second motion, musical phrase, or code demo on repeat.", "hint": "Press 'l' in mpv or call control_playback(op='ab_loop')."},
    {"id": "vid_5_review", "tier": 3, "title": "Review & Export Study Bookmarks", "goal": "List your saved bookmarks with Reel-chan and pull key timestamps into Obsidian or your project notes.", "hint": "Pair Reel-chan with Onyx in a Corridor for automatic study notes!"},
]

LIBRESPRITE_TRACK: List[Dict[str, Any]] = [
    {"id": "px_1_canvas", "tier": 1, "title": "Start a 32x32 Sprite & Tight Palette", "goal": "Create a 32x32 canvas in LibreSprite using 16 or fewer colors and save a .ase/.aseprite file.", "hint": "Keep outlines tinted dark navy or plum instead of pure #000000."},
    {"id": "px_2_inspect", "tier": 1, "title": "Inspect Sprite & Pixel Hygiene", "goal": "Ask Pixie to run inspect_sprite and check_pixel_quality on your sprite for palette count and border padding.", "hint": "Leave 1px transparent padding so spritesheets never bleed."},
    {"id": "px_3_hueshift", "tier": 2, "title": "Hue-Shift Your Shadow & Highlight Ramps", "goal": "Push shadow hues slightly cooler (violet/blue) and highlights warmer (gold/cream) instead of plain black/white.", "hint": "Avoid pillow shading — pick one clear key light direction!"},
    {"id": "px_4_loop", "tier": 2, "title": "Animate a 4-Frame Idle or Walk Tag", "goal": "Create a 4-frame animation tagged 'idle' in LibreSprite and preview it with Figures' flipbook_cel motion engine.", "hint": "Try adding a 1-frame squash or smear for snappy energy!"},
    {"id": "px_5_sheet", "tier": 3, "title": "Export a Packed Spritesheet", "goal": "Use export_spritesheet to generate a clean PNG sheet + JSON metadata ready for Godot or Scratch.", "hint": "Pixie runs `libresprite -b --sheet` non-destructively."},
]

STEAM_TRACK: List[Dict[str, Any]] = [
    {"id": "stm_1_audit", "tier": 1, "title": "Audit Libraries & Untouched Parcels", "goal": "Run status & list_libraries via Delivery Girl to check disk usage across every Steam library.", "hint": "Try Backlog Roulette to surface zero-playtime games first."},
    {"id": "stm_2_proton", "tier": 1, "title": "Inspect Custom Proton Tools", "goal": "Verify Proton-CachyOS or GE-Proton under compatibilitytools.d and check CompatToolMapping overrides.", "hint": "Assign a custom Proton only for games that need it—leave defaults clean."},
    {"id": "stm_3_flags", "tier": 2, "title": "Tune Wayland, GameMode & MangoHud", "goal": "Pick one game to test PROTON_ENABLE_WAYLAND=1, gamemoderun %command%, or mangohud %command%.", "hint": "Ask Delivery Girl for suggest_launch_options with goal='performance' or 'wayland'."},
    {"id": "stm_4_workshop", "tier": 2, "title": "Review Steam Workshop Mods", "goal": "Run list_workshop_items to check subscribed mod counts, disk size, and update flags.", "hint": "Back up save folders before updating large overhaul mods."},
    {"id": "stm_5_cache", "tier": 3, "title": "Reclaim Shader Cache & Orphan Compatdata", "goal": "Use inspect_game to measure shadercache MB on big titles and plan cleanup on tight root partitions.", "hint": "Never delete compatdata blindly for games without Steam Cloud saves."},
    {"id": "stm_6_deck", "tier": 3, "title": "Test SteamOS / Big Picture Ergonomics", "goal": "Launch Big Picture (-tenfoot) or test gamescope 1280x800 framing for handheld/couch play.", "hint": "Keep launch options documented in your room notes!"},
]

LIBTAS_TRACK: List[Dict[str, Any]] = [
    {"id": "tas_1_launch", "tier": 1, "title": "Configure Determinism & Launch", "goal": "Verify a native Linux target launches cleanly under LibTAS with fixed framerate.", "hint": "Keep Wine/Proton off for your first deterministic run."},
    {"id": "tas_2_advance", "tier": 1, "title": "Record & Frame Advance", "goal": "Record 60 frames using pause + single-frame advance (V) and save a state.", "hint": "Use F1 to save and Shift+F1 (or load key) to revert."},
    {"id": "tas_3_inspect", "tier": 2, "title": "Inspect Your .ltm Archive", "goal": "Use TAS-chan's inspect_ltm tool to view frame count, rerecords, fps, and active inputs.", "hint": "Ask TAS-chan: 'Inspect my starter .ltm movie.'"},
    {"id": "tas_4_slice", "tier": 2, "title": "Slice & Read Frame Inputs", "goal": "Slice a 30-frame window around a jump or turn to spot dead frames.", "hint": "Use slice_inputs with start_frame and count."},
    {"id": "tas_5_patch", "tier": 3, "title": "Non-Destructive Frame Patch", "goal": "Apply a 1-frame shift via patch_ltm into a *_edited.ltm copy and compare timing.", "hint": "Original .ltm stays untouched by default."},
    {"id": "tas_6_notes", "tier": 3, "title": "Annotate & Sync Notes", "goal": "Log key splits and desync notes inside annotations.txt for reproducible runs.", "hint": "Document exact game binary version and LibTAS flags."},
]

BLENDER_TRACK: List[Dict[str, Any]] = [
    {"id": "bl_1_nav", "tier": 1, "title": "Viewport & Object Transforms", "goal": "Orbit, pan, zoom, and practice G/R/S with X/Y/Z axis locking and Ctrl+A apply scale.", "hint": "Numpad 1/3/7 jump cleanly to Front/Right/Top views."},
    {"id": "bl_2_edit", "tier": 1, "title": "Edit Mode Low-Poly Blocking", "goal": "Press Tab, add a loop cut (Ctrl+R), and extrude (E) a simple prop silhouette.", "hint": "Keep quads clean and under 2,000 tris for desktop companions."},
    {"id": "bl_3_mod", "tier": 2, "title": "Non-Destructive Mirror Modifier", "goal": "Use a Mirror modifier on X axis with Clipping enabled so both halves stay symmetrical.", "hint": "Only apply modifiers when ready to export."},
    {"id": "bl_4_mat", "tier": 2, "title": "Principled BSDF Flat/Stylized Material", "goal": "Assign a warm matte color material in Solid/Material Preview without heavy shader graphs.", "hint": "Simple base color + roughness exports super cleanly to glTF."},
    {"id": "bl_5_glb", "tier": 3, "title": "Export Compact .glb for Figures", "goal": "Export a low-poly prop as .glb (<250 KB) and drop it into assets/decor/furniture/.", "hint": "Test live Cairo 3D spinning directly in Room Decor!"},
    {"id": "bl_6_addon", "tier": 3, "title": "Connect Live Figures Addon", "goal": "Install figures_blender_addon.py so Suzanne sees live object count, mode, and active mesh.", "hint": "Use Bridge Setup -> Auto-Install Bridge or ask Suzanne."},
]

CURRICULA: Dict[str, List[Dict[str, Any]]] = {
    "pepako_puppet": FIGURES_MAKER_TRACK,
    "gimp": GIMP_MASTERY_TRACK,
    "godot": GODOT_30_DAY_TRACK,
    "krita": KRITA_TRACK,
    "inkscape": INKSCAPE_TRACK,
    "audacity": AUDACITY_TRACK,
    "audacity_sound_design": AUDACITY_SOUND_DESIGN_TRACK,
    "lmms": LMMS_TRACK,
    "snap": SNAP_TRACK,
    "scratch": SNAP_TRACK,
    "turbowarp": SNAP_TRACK,
    "libtas": LIBTAS_TRACK,
    "blender": BLENDER_TRACK,
    "kdenlive": KDENLIVE_TRACK,
    "kdenlive_eas": KDENLIVE_EAS_TRACK,
    "kdenlive_ytp": KDENLIVE_YTP_TRACK,
    "github_copilot": COPILOT_TRACK,
    "obsidian": OBSIDIAN_TRACK,
    "video_player": VIDEO_STUDY_TRACK,
    "libresprite": LIBRESPRITE_TRACK,
    "steam": STEAM_TRACK,
}

# Practical workflow checklists for tool/system companions (instead of artificial skill drills)
ANTIGRAVITY_TAN_QUESTS: List[Dict[str, Any]] = [
    {"id": "agy_q1_themes", "tier": 1, "title": "Inspect Installed Antigravity Themes", "goal": "List your current Antigravity UI theme plugins via agy_theme_tool or the plugin manager.", "hint": "Ask Agy-chan: 'List my Antigravity themes.'"},
    {"id": "agy_q2_custom_theme", "tier": 1, "title": "Craft a Custom UI Theme Plugin", "goal": "Generate and preview a schema-valid custom Antigravity dark/light theme matching your mood.", "hint": "Try asking for a palette vibe like 'amber crt' or 'pastel sakura'."},
    {"id": "agy_q3_bridge", "tier": 2, "title": "Verify the Live Antigravity Hook Bridge", "goal": "Confirm turn/mode/model events arrive in Figures via Bridge Setup.", "hint": "Open Bridge Setup -> Auto-Install Bridge or Test Status."},
    {"id": "agy_q4_soul", "tier": 2, "title": "Organize Room Memory & Export Soul", "goal": "Trim stale notes in Room Memory and export a portable .soul.zip backup.", "hint": "Settings -> Active Companion -> Export Soul..."},
    {"id": "agy_q5_skill", "tier": 3, "title": "Test a Custom Skill or MCP Workflow", "goal": "Try invoking or sketching one reusable skill, rule, or MCP helper for a repetitive project step.", "hint": "Keep it focused on one narrow workflow before expanding."},
]

KDE_QUEST_TRACK: List[Dict[str, Any]] = [
    {"id": "kde_q1_snapshot", "tier": 1, "title": "Capture a Baseline Kameleon Snapshot", "goal": "Save your current working Plasma setup as a named Kameleon profile before tweaking anything.", "hint": "kameleon save <name> (or use Konqi/Kori's quick bar)."},
    {"id": "kde_q2_doctor", "tier": 1, "title": "Run Kameleon Doctor & Review Warnings", "goal": "Check kameleon --json doctor-report for broken themes, missing assets, or KWin conflicts.", "hint": "Bridge Setup -> Sync Now to pull doctor status into Figures."},
    {"id": "kde_q3_bridge", "tier": 2, "title": "Verify Live Plasma / Kameleon Bridge Sync", "goal": "Run the KDE bridge watcher and confirm kdeglobals + active Kameleon profile appear live.", "hint": "Bridge Setup -> Start Live Watcher."},
    {"id": "kde_q4_pairing", "tier": 2, "title": "Test a New Color Scheme + Icon Pairing", "goal": "Apply a distinct ColorScheme + Icons theme combo while keeping readability crisp across GTK and Qt.", "hint": "Check contrast inside Figures' chat window too!"},
    {"id": "kde_q5_rollback", "tier": 3, "title": "Practice a Clean Snapshot Switch / Rollback", "goal": "Switch between two Kameleon profiles (or roll back safely) and confirm panels/widgets restore cleanly.", "hint": "Keep one known-good 'safe' snapshot untouched."},
]

CACHYOS_QUEST_TRACK: List[Dict[str, Any]] = [
    {"id": "cachy_q1_crawl", "tier": 1, "title": "Crawl Your System & Program Map", "goal": "Run CachyOS-tan's read-only system crawler so companions know your drives and installed apps.", "hint": "Click 'Crawl System Map' in CachyOS-tan's quick bar."},
    {"id": "cachy_q2_disk", "tier": 1, "title": "Audit Root (/) Disk Usage", "goal": "Identify the biggest caches or forgotten builds pushing root disk usage high and reclaim space safely.", "hint": "Target keeping root / below 90% when possible."},
    {"id": "cachy_q3_storage", "tier": 2, "title": "Configure a Secondary-Drive Storage Room", "goal": "Point Figures' Storage Room to a spacious mounted drive for downloads and companion assets.", "hint": "Settings -> Global Core -> Storage Room & File Access."},
    {"id": "cachy_q4_services", "tier": 2, "title": "Check Failed Services & User Timers", "goal": "Inspect systemd --failed and enabled user services so nothing silently burns CPU/RAM.", "hint": "Ask CachyOS-tan for a read-only service check."},
    {"id": "cachy_q5_cleanup", "tier": 3, "title": "Set Up a Safe Cache Cleanup Routine", "goal": "Document your safe pacman/flatpak/temp cleanup commands inside CachyOS-tan's Room Memory.", "hint": "Avoid blind deletion — review sizes before clearing."},
]

FIREFOX_QUEST_TRACK: List[Dict[str, Any]] = [
    {"id": "ff_q1_privacy", "tier": 1, "title": "Pick Your Kit Privacy Mode", "goal": "Choose strict, domain_only, full, or naked mode in Bridge Setup based on your browsing comfort.", "hint": "Bridge Setup -> Kit Privacy Mode (never exposes passwords/cookies)."},
    {"id": "ff_q2_xpi", "tier": 1, "title": "Pack & Install Permanent Kit Bridge", "goal": "Build dist/figures-kit-bridge.xpi and load it permanently in Firefox Dev Edition or signed Release.", "hint": "Bridge Setup -> Pack Permanent .xpi."},
    {"id": "ff_q3_visual", "tier": 2, "title": "Test Visual Mode Tab Capture", "goal": "Capture a live tab screenshot so Kit can inspect layout, icons, or visual bugs directly.", "hint": "Bridge Setup -> Capture Tab Screenshot."},
    {"id": "ff_q4_tabs", "tier": 2, "title": "Tame Tab Sprawl with Kit Actions", "goal": "Try muting audible tabs or closing duplicate tabs using Kit's workspace actions menu.", "hint": "Right-click mascot -> Workspace -> Kit actions."},
    {"id": "ff_q5_stash", "tier": 3, "title": "Stash a Page Asset to Your Storage Room", "goal": "Save a reference image or download link into your Storage Room instead of cluttering Downloads.", "hint": "Keep large media off your root partition."},
]

WORKFLOW_QUEST_TRACKS: Dict[str, List[Dict[str, Any]]] = {
    "antigravity_tan": ANTIGRAVITY_TAN_QUESTS,
    "kde_konqi": KDE_QUEST_TRACK,
    "kde_kori": KDE_QUEST_TRACK,
    "kde_katie": KDE_QUEST_TRACK,
    "cachyos": CACHYOS_QUEST_TRACK,
    "firefox": FIREFOX_QUEST_TRACK,
}

# Post-graduation Studio Tiers (unlocked automatically once the core track is complete, or toggled manually)
POST_GRAD_CURRICULA: Dict[str, List[Dict[str, Any]]] = {
    "gimp": [
        {"id": "gimp_pg_t7_comp", "tier": 7, "title": "Studio: Multi-Plate Composite & Contact Shadows", "goal": "Blend 3+ plates with matched perspective, color temperature, ambient occlusion, and ground shadow falloff.", "hint": "Use luminosity masks + soft Multiply contact shadows."},
        {"id": "gimp_pg_t7_cmyk", "tier": 7, "title": "Studio: Print Soft-Proofing & Bleed Prep", "goal": "Configure an ICC soft-proof view, add 3mm bleed guides, and verify out-of-gamut accents stay readable.", "hint": "View -> Color Management -> Soft-Proof."},
        {"id": "gimp_pg_t7_gegl", "tier": 7, "title": "Studio: Reusable Custom GEGL Filter Chain", "goal": "Build a non-destructive GEGL layer stack combining tone, subtle bloom, and grain into one repeatable preset.", "hint": "Test toggling each live fx node without flattening."},
        {"id": "gimp_pg_t8_plugin", "tier": 8, "title": "Studio: Micro Batch Plug-In / Script-Fu", "goal": "Automate a real multi-layer export or cleanup step via a tiny Python-Fu or Script-Fu helper.", "hint": "Start with one parameter: input folder or scale factor."},
        {"id": "gimp_pg_t8_atlas", "tier": 8, "title": "Studio: Sprite Sheet + Normal Map Pipeline", "goal": "Export an aligned sprite atlas alongside matching shading/normal maps with zero halo bleeding.", "hint": "Pad tile gutters >= 2px to stop mipmap seams."},
        {"id": "gimp_pg_t8_hero", "tier": 8, "title": "Studio: 60-Minute Portfolio Hero Piece", "goal": "Take a single concept from thumbnail to finished, value-checked, graded illustration in one timed session.", "hint": "Snapshot at 15, 30, and 45 minutes for critique."},
    ],
    "krita": [
        {"id": "kr_pg_t7_brush", "tier": 7, "title": "Studio: Custom Procedural Brush Engine", "goal": "Author and save one expressive textured brush preset tuned for pressure tilt, flow, and scatter.", "hint": "Brush Editor (F5) -> export into your custom tag."},
        {"id": "kr_pg_t7_atmo", "tier": 7, "title": "Studio: Atmospheric Multi-Plane Environment", "goal": "Paint 4 distinct depth planes (foreground/mid/far/sky) separated strictly by value and atmospheric haze.", "hint": "Push distant darks lighter and cooler than foreground."},
        {"id": "kr_pg_t7_sss", "tier": 7, "title": "Studio: Bounce-Light & SSS Portrait Study", "goal": "Render warm subsurface light along shadow terminators with cool sky bounce on shadow planes.", "hint": "Keep saturation highest right at the terminator band."},
        {"id": "kr_pg_t8_comic", "tier": 8, "title": "Studio: Inked Comic Page + Screentone", "goal": "Complete one readable multi-panel page with vector gutters, varied line weight, tones, and hand lettering.", "hint": "Test legibility zoomed out to 25%."},
        {"id": "kr_pg_t8_turn", "tier": 8, "title": "Studio: 24-Frame Secondary-Motion Loop", "goal": "Animate a character action with delayed hair/cloak/tail follow-through across 24 crisp frames.", "hint": "Offset secondary arcs by 2-3 frames behind the torso."},
        {"id": "kr_pg_t8_keyframe", "tier": 8, "title": "Studio: Full Keyframe Pipeline", "goal": "Execute thumbnail -> color key -> paintover -> final grade with intentional focal point framing.", "hint": "Squint test before adding any highlights."},
    ],
    "inkscape": [
        {"id": "ink_pg_t7_iso", "tier": 7, "title": "Studio: Isometric Technical Illustration", "goal": "Construct a clean mechanical/room cutaway on an axonometric grid with consistent top/left/right shading.", "hint": "Document Properties -> Grids -> Axonometric Grid."},
        {"id": "ink_pg_t7_filter", "tier": 7, "title": "Studio: Custom SVG Filter Stack", "goal": "Build a reusable SVG paper-grain, halftone, or phosphor glow filter using Filter Editor primitives.", "hint": "Combine feTurbulence + feDisplacementMap sparingly."},
        {"id": "ink_pg_t7_iconset", "tier": 7, "title": "Studio: Responsive Icon Family (16/24/48px)", "goal": "Ship one coherent symbol adapted across 3 optical sizes without muddy sub-pixel strokes.", "hint": "Simplify interior details at 16px rather than scaling blindly."},
        {"id": "ink_pg_t8_lpe", "tier": 8, "title": "Studio: Live Path Effect & Pattern Chaining", "goal": "Drive a decorative frame or cable rig procedurally using Pattern Along Path + Bend LPEs.", "hint": "Keep the base skeleton editable for fast iteration."},
        {"id": "ink_pg_t8_poster", "tier": 8, "title": "Studio: Print Poster with Bleed & Linked Clones", "goal": "Lay out a full typography + vector art poster with 3mm bleed and live-updating linked accent clones.", "hint": "Convert final font copies only on export archive."},
        {"id": "ink_pg_t8_web_svg", "tier": 8, "title": "Studio: Hand-Audited Animatable Web SVG", "goal": "Deliver a minimal SVG with semantic IDs, clean viewBox, and pruned decimals ready for CSS/JS animation.", "hint": "Open in a text editor and verify zero junk metadata."},
    ],
    "audacity": [
        {"id": "aud_pg_t7_duck", "tier": 7, "title": "Studio: Multi-Track Dialogue + Ducking Mix", "goal": "Balance 2 speakers, ambience bed, and music cue with smooth ducking and consistent perceived volume.", "hint": "High-pass each mic separately before bus compression."},
        {"id": "aud_pg_t7_spec", "tier": 7, "title": "Studio: Spectral Repair of Hum & Mouth Noise", "goal": "Use Spectrogram view to surgically remove mains hum harmonics, clicks, and sharp plosives.", "hint": "Switch track view -> Spectrogram; use Spectral Delete/Repair."},
        {"id": "aud_pg_t7_foley", "tier": 7, "title": "Studio: Layered Foley & Stereo Soundscape", "goal": "Build a 20-second scene atmosphere using 5+ panned layers with gentle EQ depth cues.", "hint": "Darken and widen distant sounds; keep center crisp."},
        {"id": "aud_pg_t8_macro", "tier": 8, "title": "Studio: Custom Batch Macro Processor", "goal": "Write and save a reusable Audacity Macro that cleans, trims, normalizes, and exports a folder of clips.", "hint": "Tools -> Macro Manager -> New -> Apply to Files."},
        {"id": "aud_pg_t8_nyquist", "tier": 8, "title": "Studio: Nyquist Prompt Micro-Effect", "goal": "Prototype a tiny custom DSP transform (tremolo, bitcrush, or chirp) directly in Nyquist Prompt.", "hint": "Tools -> Nyquist Prompt; test on a duplicated mono clip."},
        {"id": "aud_pg_t8_master", "tier": 8, "title": "Studio: Dual-Target Master (-14 & -16 LUFS)", "goal": "Produce clean web and podcast masters with safe true-peak ceiling (-1.0 dBTP) and verified metadata.", "hint": "Check waveform peaks and silence tails on both exports."},
    ],
    "audacity_sound_design": [
        {"id": "asd_pg_t4_elemental_stack", "tier": 4, "title": "Studio: Elemental Signal Layering Composition", "goal": "Combine noise textures, FM/ring-mod tones, fictional FSK telemetry bursts, and sub-thumps into one 20s sound design piece.", "hint": "Pan secondary layers lightly and keep master peaks under -1.5 dBFS."},
        {"id": "asd_pg_t5_custom_nyquist", "tier": 5, "title": "Studio: Custom Nyquist Micro-Effect", "goal": "Modify a copy of faux-analog-dac.ny or elemental-sound-lab.ny with one new control slider and verify clean rescan in Audacity.", "hint": "Check balanced parentheses and keep clipping guards intact."},
    ],
    "pepako_puppet": [
        {"id": "fig_pg_t5_cairo", "tier": 5, "title": "Studio: Author a Procedural Cairo Sprite Engine", "goal": "Build a zero-image SpriteEngineBase subclass with renders_procedural=True reacting to voice & mood.", "hint": "Inspect OscilloscopeCrtEngine in shared/ai_lab/sprite_engines.py."},
        {"id": "fig_pg_t5_bridge", "tier": 5, "title": "Studio: Build a Live Bridge with Action Loop", "goal": "Wire an external app bridge that pushes /state and responds cleanly to queued /action requests.", "hint": "Test roundtrip latency with /action-result."},
        {"id": "fig_pg_t6_clean", "tier": 6, "title": "Studio: Verify Clean Public-Safe Pack Export", "goal": "Export a clean Figures build + separate .companionpack.zip bundle and pass all isolation checks.", "hint": "Run scripts/package_for_release.py + scripts/figures_base.py --check."},
        {"id": "fig_pg_t6_corridor", "tier": 6, "title": "Studio: Multi-Companion Corridor Choreography", "goal": "Design a 3-4 companion Corridor workflow using passing handoffs and Mach signals.", "hint": "Verify zero noisy loops when companions are snoozed."},
    ],
    "godot": [
        {"id": "gd_pg_t7_plugin", "tier": 7, "title": "Studio: Custom EditorPlugin Inspector Tool", "goal": "Build a @tool EditorPlugin dock that speeds up your real level-building or resource authoring loop.", "hint": "Start with one validated button modifying selected nodes."},
        {"id": "gd_pg_t7_replay", "tier": 7, "title": "Studio: Deterministic Input Replay System", "goal": "Record fixed-tick inputs + RNG seed and replay a full 30-second run with zero state drift.", "hint": "Decouple all gameplay stepping inside _physics_process."},
        {"id": "gd_pg_t8_compute", "tier": 8, "title": "Studio: Compute Shader / RenderingServer FX", "goal": "Accelerate a particle field, texture generator, or post-process pass via RenderingDevice.", "hint": "Keep a graceful fallback path for compatibility GPUs."},
        {"id": "gd_pg_t8_ship", "tier": 8, "title": "Studio: Public Release Build & Postmortem", "goal": "Ship a tested release build with versioned settings save, clean logs, and a short dev postmortem.", "hint": "Smoke test inside a brand-new user home folder."},
    ],
    "lmms": [
        {"id": "lmms_pg_t5_sounddesign", "tier": 5, "title": "Studio: Custom Patch Bank (Bass/Lead/Pad)", "goal": "Design and save 3 reusable synth presets inside TripleOscillator or ZynAddSubFX without factory presets.", "hint": "Click the save icon on the instrument window to keep .xpf presets."},
        {"id": "lmms_pg_t5_sidechain", "tier": 5, "title": "Studio: Pumping Sidechain via Peak Controller", "goal": "Link Kick Peak Controller to Bass volume/EQ gain so bass ducks rhythmically on every kick hit.", "hint": "Right-click bass volume -> Connect to controller -> User controller."},
        {"id": "lmms_pg_t6_fulltrack", "tier": 6, "title": "Studio: 90-Second Arranged & Mastered Track", "goal": "Ship a cohesive 90s piece with transitions, automation, FX send reverb, and clean -1 dB ceiling.", "hint": "Export stems or WAV loop ready to load in Godot or Audacity."},
    ],
    "snap": [
        {"id": "snap_pg_t5_hof", "tier": 5, "title": "Studio: Custom Higher-Order Block Library", "goal": "Build and export a reusable XML block library containing 3 utility reporter/predicate blocks.", "hint": "File -> Export blocks... creates shareable XML libraries."},
        {"id": "snap_pg_t6_bridge_py", "tier": 6, "title": "Studio: Port a Snap! Prototype to Python/Godot", "goal": "Take one working Snap! mini-game or generator and rewrite its core loop cleanly in GDScript or Python.", "hint": "Map sprites to classes/scenes and broadcasts to signals."},
    ],
    "scratch": [
        {"id": "scr_pg_t5_sb3", "tier": 5, "title": "Studio: Optimize & Profile a 300-Clone `.sb3`", "goal": "Keep frame times smooth with 'Run without screen refresh' and clean clone lifecycles.", "hint": "Test inside TurboWarp to compare compiler speedup."},
    ],
    "turbowarp": [
        {"id": "tw_pg_t5_pack", "tier": 5, "title": "Studio: Package a Standalone Desktop/Web Build", "goal": "Export an `.sb3` game via TurboWarp Packager with custom icon, widescreen stage, and clean controls.", "hint": "Enable High Quality Pen only when needed for vector crispness."},
    ],
    "kdenlive": [
        {"id": "kd_pg_t4_nested", "tier": 4, "title": "Studio: Nested Sequences & Master Audio Bus", "goal": "Organize reusable intro/outro segments as nested sequences and balance a master audio effect stack.", "hint": "Sequences keep long timelines readable and proxy-friendly."},
        {"id": "kd_pg_t5_effectgroup", "tier": 5, "title": "Studio: Custom Reusable <effectgroup> Library", "goal": "Build and document 3 custom effect-group XML presets saved under ~/.local/share/kdenlive/effects/.", "hint": "Use Clap-tan's Effect Finder or create_effect_group to keep IDs valid."},
    ],
    "kdenlive_eas": [
        {"id": "eas_pg_t4_multistate", "tier": 4, "title": "Studio: Multi-Stage Broadcast Switchover", "goal": "Choreograph a seamless program-to-alert-to-recovery switchover using matched crawls, ambient hum, and transition keyframes.", "hint": "Keep alert beds gently ducked below voice frequency bands."},
        {"id": "eas_pg_t5_template_pack", "tier": 5, "title": "Studio: Reusable Fictional Alert Template Pack", "goal": "Save matched card, crawl, CRT stack, and radio voice presets so a new fictional scenario takes minutes to assemble.", "hint": "Archive template XMLs separately from raw footage."},
    ],
    "kdenlive_ytp": [
        {"id": "ytp_pg_t4_rhythm", "tier": 4, "title": "Studio: Beat-Synced Abstract Montage", "goal": "Mark every beat with guides and drive Wave, RGB Split, and Hue keyframe peaks exactly on rhythmic transients.", "hint": "Use audio waveform zoom + G/markers for tight timing."},
        {"id": "ytp_pg_t5_sound_collage", "tier": 5, "title": "Studio: Surreal Multi-Layer Sound Collage", "goal": "Layer sentence-mixed voice, pitched echoes, and stereo pans into a cohesive 30s collage capped safely below -1 dBTP.", "hint": "Clean micro-fades beat muddy noise every time."},
    ],
}

_CRAFT_APP_IDS = frozenset(CURRICULA.keys())
_QUEST_APP_IDS = frozenset(WORKFLOW_QUEST_TRACKS.keys())
_HIDDEN_PRACTICE_IDS = frozenset(
    {
        "antigravity",
        "antigravity_neon_agent",
        "antigravity_helium",
        "antigravity_helium_solo",
        "antigravity_hydrogen",
        "antigravity_hydrogen_solo",
        "antigravity_carbon",
        "antigravity_opus",
        "antigravity_sonnet",
        "antigravity_sonnet_solo",
        "antigravity_nanobanana",
    }
)


def get_practice_mode(app_id: str) -> str:
    """Return 'craft', 'quests', or 'hidden' depending on what roadmap style fits the companion."""
    clean_id = sanitize_room_id(app_id)
    if clean_id in _HIDDEN_PRACTICE_IDS or clean_id.startswith("neon") or clean_id.endswith("_model"):
        return "hidden"
    if clean_id in _QUEST_APP_IDS:
        return "quests"
    if clean_id.startswith("kde_") and clean_id not in _CRAFT_APP_IDS:
        return "quests"
    return "craft"


def get_practice_mode_label(mode: str) -> str:
    """Return menu/button label for a practice mode."""
    clean = str(mode or "").strip().lower()
    if clean == "hidden":
        return ""
    if clean == "quests":
        return "Workflow Quests..."
    return "Practice & Roadmap..."


def _roman(num: int) -> str:
    vals = (
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    )
    n = max(1, int(num))
    out: List[str] = []
    for v, sym in vals:
        while n >= v:
            out.append(sym)
            n -= v
    return "".join(out)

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
    """Map cumulative XP to a rank label, tier (1..6, then uncapped Prestige 7+), and next-rank threshold."""
    clean_xp = max(0, int(xp or 0))
    if clean_xp >= 1400:
        prestige = 1 + (clean_xp - 1400) // 500
        floor_xp = 1400 + (prestige - 1) * 500
        return {
            "xp": clean_xp,
            "tier": 6 + prestige,
            "rank": f"Grandmaster {_roman(prestige)}",
            "floor_xp": floor_xp,
            "next_xp": floor_xp + 500,
            "next_rank": f"Grandmaster {_roman(prestige + 1)}",
        }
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
                next_floor = 1400
                next_name = "Grandmaster I"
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
        "unlock_post_grad": False,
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
        doc["unlock_post_grad"] = bool(raw.get("unlock_post_grad", False))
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


def _resolve_base_track(key: str) -> List[Dict[str, Any]]:
    if key in CURRICULA:
        return CURRICULA[key]
    if key in WORKFLOW_QUEST_TRACKS:
        return WORKFLOW_QUEST_TRACKS[key]
    if key.startswith("kde_"):
        return KDE_QUEST_TRACK
    return GENERIC_STARTER_TRACK


def get_track_challenges(
    app_id: str,
    progress: Optional[Dict[str, Any]] = None,
    track_override: Optional[str] = None,
    include_post_grad: Optional[bool] = None,
) -> List[Dict[str, Any]]:
    key = sanitize_room_id(track_override or app_id)
    raw_base = _resolve_base_track(key)
    base = [dict(c, custom=False, post_grad=False) for c in raw_base]

    comp = (progress or {}).get("completed") if isinstance(progress, dict) else None
    comp = comp if isinstance(comp, dict) else {}
    pg_pool = POST_GRAD_CURRICULA.get(key) or []
    base_done = bool(base) and all(c["id"] in comp for c in base)
    explicit_unlock = bool(progress.get("unlock_post_grad", False)) if isinstance(progress, dict) else False
    if include_post_grad is True:
        show_pg = bool(pg_pool)
    elif include_post_grad is False:
        show_pg = False
    else:
        show_pg = bool(pg_pool) and (base_done or explicit_unlock)

    post_grad = [dict(c, custom=False, post_grad=True) for c in pg_pool] if show_pg else []

    custom = []
    if isinstance(progress, dict):
        for item in progress.get("custom_challenges") or []:
            if isinstance(item, dict) and item.get("id") and item.get("title"):
                custom.append(
                    {
                        "id": str(item["id"]),
                        "tier": max(1, min(99, int(item.get("tier", 1) or 1))),
                        "title": str(item["title"]),
                        "goal": str(item.get("goal") or ""),
                        "hint": str(item.get("hint") or ""),
                        "custom": True,
                        "post_grad": False,
                    }
                )
    return base + post_grad + custom


def set_post_grad_unlocked(
    app_id: str,
    unlocked: bool = True,
    rooms_dir: str | Path | None = None,
    gimp_progress_path: str | Path | None = None,
) -> Dict[str, Any]:
    """Persist whether post-graduation Studio tiers are unlocked for ``app_id``."""
    doc = load_companion_progress(app_id, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path)
    doc["unlock_post_grad"] = bool(unlocked)
    save_companion_progress(app_id, doc, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path)
    return doc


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
        "tier": max(1, min(99, int(tier or 1))),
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
            "tier": max(1, min(99, int(next_task.get("tier", rk["tier"]) or rk["tier"]))),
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
    key = sanitize_room_id(track_override or app_id)
    doc = progress if progress is not None else load_companion_progress(
        app_id, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path
    )
    raw_base = _resolve_base_track(key)
    comp = doc.get("completed") or {}
    base_completed = bool(raw_base) and all(c["id"] in comp for c in raw_base)
    pg_pool = POST_GRAD_CURRICULA.get(key) or []
    pg_unlocked = bool(pg_pool) and (base_completed or bool(doc.get("unlock_post_grad", False)))
    challenges = get_track_challenges(app_id, progress=doc, track_override=track_override)
    done_count = sum(1 for c in challenges if c["id"] in comp)
    total = len(challenges)
    nxt = next((c for c in challenges if c["id"] not in comp), None)
    highest_tier = max([int(c.get("tier", 1) or 1) for c in challenges], default=1)
    skill = doc.get("skill") or {}
    rk = compute_skill_rank(int(skill.get("xp", 0) or 0))
    return {
        "app_id": key,
        "mode": get_practice_mode(key),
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
        "post_grad_available": bool(pg_pool),
        "post_grad_unlocked": pg_unlocked,
        "base_completed": base_completed,
        "highest_tier": highest_tier,
    }


def format_practice_context_snippet(
    app_id: str,
    rooms_dir: str | Path | None = None,
    gimp_progress_path: str | Path | None = None,
) -> str:
    """Return compact 1-2 line context snippet ONLY if a progress file exists (keeps fresh prompts clean)."""
    clean_id = sanitize_room_id(app_id)
    if get_practice_mode(clean_id) == "hidden":
        return ""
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
    label = "Quests" if summary.get("mode") == "quests" else "Roadmap"
    parts = [
        f"Rank: {summary['rank']} ({summary['xp']} XP, Tier {summary['tier']}) | "
        f"{label}: {summary['completed_count']}/{summary['total_count']} ({summary['pct']:.0f}%)"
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
            "tier": max(1, min(99, int(nt.get("tier", 1) or 1))),
            "hint": str(nt.get("hint") or "").strip(),
        }
    return {
        "grade": g,
        "score": score,
        "feedback": str(parsed.get("feedback") or "").strip() or f"Graded {g} ({score}/100).",
        "next_task": next_task,
    }


# ---------------------------------------------------------------------------
# Infinite Next-Tier Expansion (AI Prompt + 0-Token Offline Fallback)
# ---------------------------------------------------------------------------


def build_next_tier_prompt(
    app_id: str,
    progress_summary: Dict[str, Any],
    completed_titles: Sequence[str],
    next_tier: int,
    room_memory: str = "",
    app_state_summary: str = "",
) -> str:
    """Build a concise prompt asking the companion to author 3 concrete Tier N+1 project briefs."""
    tier_n = max(1, min(99, int(next_tier or 1)))
    done_list = ", ".join(t.strip() for t in completed_titles if str(t or "").strip())[-600:] or "(none yet)"
    mem_snip = " ".join(str(room_memory or "").split())[:350]
    state_snip = " ".join(str(app_state_summary or "").split())[:240]
    noun = "workflow quests" if progress_summary.get("mode") == "quests" else "mastery project drills"
    return (
        f"Design exactly 3 progressively harder Tier {tier_n} {noun} for '{app_id}'.\n"
        f"Current rank: {progress_summary.get('rank', 'Novice')} ({progress_summary.get('xp', 0)} XP).\n"
        f"Already done (do NOT repeat): {done_list}.\n"
        + (f"Room notes: {mem_snip}\n" if mem_snip else "")
        + (f"Live app context: {state_snip}\n" if state_snip else "")
        + "Return valid JSON ONLY (no markdown fences):\n"
        f'{{"drills":[{{"title":"short title","goal":"concrete deliverable","hint":"practical shortcut/tip","tier":{tier_n}}}]}}'
    )


def parse_next_tier_response(raw_text: str, default_tier: int = 7) -> List[Dict[str, Any]]:
    """Safely parse 1..5 Tier N+1 drills from an LLM JSON reply."""
    tier_def = max(1, min(99, int(default_tier or 1)))
    txt = str(raw_text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.IGNORECASE | re.DOTALL).strip()
    parsed: Any = None
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        m = re.search(r"(\{.*\}|\[.*\])", cleaned, flags=re.DOTALL)
        if m:
            try:
                parsed = json.loads(m.group(1))
            except json.JSONDecodeError:
                parsed = None

    items: List[Any] = []
    if isinstance(parsed, dict) and isinstance(parsed.get("drills"), list):
        items = parsed["drills"]
    elif isinstance(parsed, dict) and isinstance(parsed.get("quests"), list):
        items = parsed["quests"]
    elif isinstance(parsed, list):
        items = parsed

    out: List[Dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        title = " ".join(str(it.get("title") or "").split())[:100]
        if not title:
            continue
        goal = " ".join(str(it.get("goal") or "").split())[:240]
        hint = " ".join(str(it.get("hint") or "").split())[:160]
        try:
            tr = int(it.get("tier", tier_def) or tier_def)
        except (TypeError, ValueError):
            tr = tier_def
        out.append({"title": title, "goal": goal, "hint": hint, "tier": max(1, min(99, tr))})
        if len(out) >= 5:
            break
    return out


_OFFLINE_TIER_TEMPLATES: Dict[str, Tuple[Tuple[str, str, str], ...]] = {
    "gimp": (
        ("Blind Value-Only Speed Paint", "Paint one full object strictly in grayscale layers before applying a Gradient Map color pass.", "Check histogram spread before adding color."),
        ("Strict 5-Layer Poster Remix", "Redesign a favorite screenshot or photo as a sharp geometric poster capped at 5 non-destructive layers.", "Masks + Curves + one texture overlay go a long way."),
        ("Light-Match Photo Integration", "Insert an unrelated prop into a night or neon scene so shadows, bloom, and grain feel native.", "Match black point first, then hue temperature."),
    ),
    "krita": (
        ("Single-Brush Character Study", "Finish a dynamic bust painting using only one textured brush (zero airbrush, zero blur).", "Vary opacity and edge hardness manually."),
        ("Two-Source Colored Lighting", "Paint a simple sphere/prop lit by warm candle key + cool monitor rim bounce.", "Separate key/rim light onto independent Add/Screen layers."),
        ("30-Minute Composition Thumbnails", "Knock out 6 tiny monochrome composition variations exploring extreme camera angles.", "Prioritize silhouette readability over detail."),
    ),
    "inkscape": (
        ("Monoline Badge System", "Create 3 matching emblems using one uniform stroke width and strictly integer coordinates.", "Lock stroke caps/joins across the entire set."),
        ("Modular Pattern Tile", "Build a seamless geometric tile using Clones that updates everywhere when you edit the source node.", "Use Edit -> Clone -> Create Tiled Clones."),
        ("Zero-Gradient Silhouette Story", "Illustrate a moody scene using only flat shapes, negative space, and crisp overlap.", "Toggle Outline mode (Ctrl+5) to verify clean paths."),
    ),
    "audacity": (
        ("One-Mic Dramatic Scene", "Record one 15s dry voice clip and process it into 3 distinct spaces (radio, cavern, underwater).", "Compare EQ band-pass, short delay, and reverb wet/dry."),
        ("Percussive Glitch Kit", "Chop one everyday household sound into kick, snare, hat, and riser WAV assets.", "Use pitch shift + steep envelope fades."),
        ("Zero-Clip Loudness Challenge", "Layer voice + synth/music bed hitting target LUFS without triggering any peak clipping.", "Leave -1.0 dBTP headroom and trust your ears."),
    ),
    "godot": (
        ("Zero-Asset Game Feel Prototype", "Build a satisfying 30-second arcade toy using only colored rects, squash/stretch, particles, and hitstop.", "Polish input feel before drawing a single sprite."),
        ("Strict Budget Scene Audit", "Duplicate a heavy room 5x, profile the worst bottleneck, and optimize frame time back under 16ms.", "Watch draw calls, overdraw, and physics ticks."),
        ("Save-Migration Stress Test", "Add a v2 field to your save schema and verify old v1 save files load cleanly with safe defaults.", "Test corrupted/missing JSON files too."),
    ),
    "pepako_puppet": (
        ("Custom Expression Condition Pack", "Design 3 room-specific mood triggers or reactions grounded in real app state diffs.", "Log transitions cleanly without spamming LLM calls."),
        ("Micro-Tool Mini-App Bar", "Extend a companion's mini_app.json with 2 high-leverage one-click workflow actions.", "Validate JSON inside Companion Studio first."),
        ("Two-Companion Handoff Script", "Prototype a calm passing handoff phrase set when switching between two favorite workspaces.", "Test offline phrases inside rooms/<id>/phrases.json."),
    ),
}


def generate_offline_next_tier(
    app_id: str,
    next_tier: int,
    existing_titles: Sequence[str] = (),
) -> List[Dict[str, Any]]:
    """Return 3 zero-token offline Mastery Tier N+1 project briefs, avoiding duplicate titles."""
    key = sanitize_room_id(app_id)
    tier_n = max(1, min(99, int(next_tier or 1)))
    seen = {str(t or "").strip().lower() for t in existing_titles if str(t or "").strip()}
    if key.startswith("kde_"):
        pool = (
            ("Audit Kameleon Profile Diff", "Compare two saved Plasma profiles and prune unused widgets or conflicting KWin effects.", "Use kameleon --json list to inspect enabled modules."),
            ("Night/Day Color Harmony Pair", "Tune matching light and dark KDE color schemes with crisp readable contrast in GTK and Qt apps.", "Verify Figures bubbles stay legible in both."),
            ("Clean Recovery Runbook", "Document exact rollback steps in Room Memory after testing an experimental splash or icon pack.", "Keep one untouched fallback snapshot."),
        )
    elif key == "firefox":
        pool = (
            ("Privacy Mode Audit", "Review which tabs/workflows need strict vs domain_only vs visual capture and update defaults.", "Never store secrets inside tab digests."),
            ("Profile & Extension Spring Clean", "Disable unused add-ons, verify both Regular/Dev Edition labels, and snapshot clean bookmark folders.", "Use Bridge Setup instance selector."),
            ("Asset Capture Pipeline", "Save a curated reference gallery cleanly into your Storage Room with organized subfolders.", "Keep large dumps off root /."),
        )
    elif key == "cachyos":
        pool = (
            ("Storage Room Capacity Check", "Compare mounted drive free space and rotate old build caches or archives onto your big drive.", "Refresh CachyOS-tan's System Map afterward."),
            ("Boot & Idle Memory Snapshot", "Check top RAM/CPU consumers at idle and trim unnecessary autostart apps cleanly.", "Pair with CachyOS-tan's fatigue thresholds."),
            ("Snapshot & Backup Drill", "Verify you can restore one important config or companion room backup cleanly.", "Test before trusting it."),
        )
    elif key == "antigravity_tan":
        pool = (
            ("Theme Variant Pair", "Build a light companion twin for your favorite custom dark Antigravity UI theme.", "Use agy_theme_tool to verify schema validity."),
            ("Agent Handoff Note Polish", "Tighten one workspace's room memory so context stays crisp with fewer wasted tokens.", "Prune obsolete task bullets."),
            ("Bridge Health Check", "Verify live Antigravity events trigger moods cleanly without slowing down editor workflows.", "Check Bridge Setup -> Test Status."),
        )
    else:
        pool = _OFFLINE_TIER_TEMPLATES.get(
            key,
            (
                ("Timed Synthesis Project", "Combine two core workflows into one finished deliverable under a 25-minute timer.", "Save Version A before polishing Version B."),
                ("Constraint Remix Challenge", "Redo a recent project using half the usual steps or layers to sharpen decision-making.", "Write down what got faster."),
                ("Critique & Document Playbook", "Capture your best repeatable checklist or shortcut combo inside this room's memory.", "Turn friction points into custom quests."),
            ),
        )

    out: List[Dict[str, Any]] = []
    for title, goal, hint in pool:
        cand_title = f"Tier {tier_n}: {title}"
        if cand_title.lower() in seen or title.lower() in seen:
            cand_title = f"Tier {tier_n} Remix: {title}"
        if cand_title.lower() in seen:
            cand_title = f"Tier {tier_n} #{len(out) + 1}: {title}"
        out.append({"title": cand_title, "goal": goal, "hint": hint, "tier": tier_n})
    return out


def append_generated_tier_challenges(
    app_id: str,
    drills: Sequence[Dict[str, Any]],
    tier: Optional[int] = None,
    rooms_dir: str | Path | None = None,
    gimp_progress_path: str | Path | None = None,
) -> List[Dict[str, Any]]:
    """Persist new Tier N+1 drills deduplicated by title and unlock post-grad view."""
    doc = load_companion_progress(app_id, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path)
    existing = get_track_challenges(app_id, progress=doc, include_post_grad=True)
    seen = {str(c.get("title") or "").strip().lower() for c in existing}
    added: List[Dict[str, Any]] = []
    for raw in drills or ():
        if not isinstance(raw, dict):
            continue
        title = " ".join(str(raw.get("title") or "").split())[:100]
        if not title or title.lower() in seen:
            continue
        seen.add(title.lower())
        tr = tier if tier is not None else int(raw.get("tier", 1) or 1)
        entry = add_custom_challenge(
            app_id,
            title=title,
            goal=str(raw.get("goal") or "").strip(),
            tier=max(1, min(99, int(tr or 1))),
            hint=str(raw.get("hint") or "").strip(),
            rooms_dir=rooms_dir,
            gimp_progress_path=gimp_progress_path,
        )
        added.append(entry)
    if added:
        set_post_grad_unlocked(app_id, unlocked=True, rooms_dir=rooms_dir, gimp_progress_path=gimp_progress_path)
    return added
