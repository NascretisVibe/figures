"""Declarative per-engine settings registry for modular Voice, Sprite FX, and Motion Engine UI."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional

from .music_snippets import MUSIC_GENRE_LABELS

VALID_CATEGORIES = ("voice", "fx", "motion")

_REGISTRY: Dict[str, Dict[str, Dict[str, Any]]] = {
    "voice": {},
    "fx": {},
    "motion": {},
}


def register_engine_settings(
    category: str,
    engine_id: str,
    title: str,
    fields: List[Dict[str, Any]],
    description: str = "",
) -> None:
    """Register or replace a declarative settings schema for an engine or extension."""
    cat = str(category or "").strip().lower()
    if cat not in VALID_CATEGORIES:
        raise ValueError(f"Unknown settings category: {category!r}")
    eid = str(engine_id or "").strip().lower()
    if not eid:
        raise ValueError("engine_id is required")
    _REGISTRY[cat][eid] = {
        "engine_id": eid,
        "title": str(title or eid),
        "description": str(description or ""),
        "fields": deepcopy(list(fields or ())),
    }


def get_engine_settings_schema(category: str, engine_id: str) -> Dict[str, Any]:
    """Return a deep copy of the settings schema for ``(category, engine_id)``."""
    cat = str(category or "").strip().lower()
    eid = str(engine_id or "").strip().lower()
    bucket = _REGISTRY.get(cat) or {}
    found = bucket.get(eid)
    if found is not None:
        return deepcopy(found)
    return {
        "engine_id": eid,
        "title": eid or "Default",
        "description": "No engine-specific options registered.",
        "fields": [],
    }


def list_engine_settings_schemas(category: str) -> Dict[str, Dict[str, Any]]:
    """Return all registered schemas for ``category``."""
    cat = str(category or "").strip().lower()
    return deepcopy(_REGISTRY.get(cat) or {})


def _coerce_field_value(field: Dict[str, Any], raw: Any) -> Any:
    kind = str(field.get("kind") or "text")
    default = field.get("default")
    if kind == "bool":
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str):
            return raw.strip().lower() in ("1", "true", "yes", "on")
        return bool(default if raw is None else raw)
    if kind == "int":
        try:
            val = int(round(float(default if raw is None else raw)))
        except (TypeError, ValueError):
            val = int(default or 0)
        if "min" in field:
            val = max(int(field["min"]), val)
        if "max" in field:
            val = min(int(field["max"]), val)
        return val
    if kind == "float":
        try:
            val = float(default if raw is None else raw)
        except (TypeError, ValueError):
            val = float(default or 0.0)
        if "min" in field:
            val = max(float(field["min"]), val)
        if "max" in field:
            val = min(float(field["max"]), val)
        return val
    if kind == "choice":
        choices = [str(c[0]) for c in (field.get("choices") or ())]
        sval = str(default if raw is None else raw)
        if choices and sval not in choices:
            return str(default if str(default) in choices else choices[0])
        return sval
    return str(default if raw is None else raw)


def resolve_engine_params(
    category: str,
    engine_id: str,
    saved_map: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Merge schema defaults with ``saved_map[engine_id]`` and clamp values safely."""
    schema = get_engine_settings_schema(category, engine_id)
    eid = schema["engine_id"]
    overrides = {}
    if isinstance(saved_map, dict) and isinstance(saved_map.get(eid), dict):
        overrides = saved_map[eid]
    out: Dict[str, Any] = {}
    for field in schema.get("fields") or ():
        key = str(field.get("key") or "")
        if not key:
            continue
        raw = overrides.get(key, field.get("default"))
        out[key] = _coerce_field_value(field, raw)
    return out


def _register_builtins() -> None:
    # --- Voice engines ---
    register_engine_settings(
        "voice",
        "auto",
        "Auto (Best Match)",
        [],
        "Automatically chooses the character's default speech engine.",
    )
    register_engine_settings(
        "voice",
        "animalese",
        "Animalese (a-z Letter Bank)",
        [],
        "Uses letter clips from rooms/<id>/ or built-in banks (configure bank in the Animalese & TTS tab).",
    )
    register_engine_settings(
        "voice",
        "animalese_js",
        "Animalese.js (Classic Pitch Synth)",
        [
            {"key": "animalese_js_shorten", "label": "Shorten Long Words", "kind": "bool", "default": True, "tooltip": "Trim long utterances for crisp Animal Crossing pacing"},
            {"key": "timbre_bright", "label": "Brightness", "kind": "float", "default": 1.0, "min": 0.5, "max": 1.5, "step": 0.05},
        ],
        "Classic pitch-shifted letter chatter synthesis.",
    )
    register_engine_settings(
        "voice",
        "samuel",
        "Samuel (Pink Trombone Tract)",
        [
            {"key": "tract_scale", "label": "Vocal Tract Scale", "kind": "float", "default": 1.0, "min": 0.6, "max": 1.5, "step": 0.05},
            {"key": "vibrato", "label": "Vibrato", "kind": "float", "default": 0.25, "min": 0.0, "max": 1.0, "step": 0.05},
        ],
        "Articulatory vocal-tract babble synthesis.",
    )
    register_engine_settings(
        "voice",
        "purple_beatbox",
        "Purple Trombone Beatbox",
        [
            {"key": "tempo_bpm", "label": "Tempo (BPM)", "kind": "float", "default": 116.0, "min": 70.0, "max": 185.0, "step": 2.0},
            {"key": "bass_depth", "label": "Sub-Bass Depth", "kind": "float", "default": 0.85, "min": 0.2, "max": 1.5, "step": 0.05},
            {"key": "tract_wobble", "label": "Formant Wobble", "kind": "float", "default": 0.65, "min": 0.0, "max": 1.0, "step": 0.05},
            {"key": "groove_swing", "label": "Groove Swing", "kind": "float", "default": 0.15, "min": 0.0, "max": 0.4, "step": 0.02},
        ],
        "Rhythmic vocal-tract beatbox synth (kicks, snares, hi-hats & trombone bass wubs).",
    )
    register_engine_settings(
        "voice",
        "chimera",
        "Chimera Vocal Synth (Beatbox / Speak / Sing / Bestiary)",
        [
            {
                "key": "chimera_mode",
                "label": "Mode",
                "kind": "choice",
                "default": "beatbox",
                "choices": (
                    ("beatbox", "Beatbox (Mouth Drums & Lip Rolls)"),
                    ("speak", "Speak (Articulatory Phonemes)"),
                    ("sing", "Sing (Mood Melody Syllables)"),
                    ("creature", "Bestiary (Animal Voices)"),
                ),
            },
            {
                "key": "body",
                "label": "Vocal Body",
                "kind": "choice",
                "default": "female",
                "choices": (
                    ("female", "Female Tract"),
                    ("male", "Male Tract"),
                    ("child", "Child Tract"),
                ),
            },
            {
                "key": "creature",
                "label": "Bestiary Creature",
                "kind": "choice",
                "default": "auto",
                "choices": (
                    ("auto", "Auto (Match Companion)"),
                    ("songbird", "Songbird (Dual Syrinx)"),
                    ("cat", "Cat (Meow & Purr)"),
                    ("seal", "Seal (Bark)"),
                    ("elephant", "Elephant (Trumpet)"),
                    ("alligator", "Alligator (Sub Bellow)"),
                    ("whale", "Sperm Whale (Click Codas)"),
                ),
            },
            {"key": "tempo_bpm", "label": "Tempo (BPM)", "kind": "float", "default": 112.0, "min": 70.0, "max": 180.0, "step": 2.0},
            {"key": "vibrato", "label": "Vibrato", "kind": "float", "default": 0.35, "min": 0.0, "max": 1.0, "step": 0.05},
            {"key": "tract_scale", "label": "Tract Scale", "kind": "float", "default": 1.0, "min": 0.7, "max": 1.4, "step": 0.05},
            {
                "key": "backend",
                "label": "Engine Backend",
                "kind": "choice",
                "default": "builtin",
                "choices": (
                    ("builtin", "Built-in Lightweight NumPy"),
                    ("auto", "Auto (Native chimera CLI if installed)"),
                    ("chimera_cli", "Native chimera CLI (fallback to built-in)"),
                ),
            },
        ],
        "Chimera-inspired articulatory beatbox, speech, singing & animal voices (optional native chimera CLI).",
    )
    register_engine_settings(
        "voice",
        "utau",
        "OpenUTAU / CV Voicebank",
        [],
        "Configure the active CV voicebank inside the OpenUTAU tab.",
    )
    register_engine_settings(
        "voice",
        "gibberlink",
        "GibberLink (Real FSK)",
        [],
        "Configure protocol & dual-agent handshake inside the GibberLink tab.",
    )
    register_engine_settings(
        "voice",
        "bytebeat",
        "Bytebeat Formula Synth",
        [],
        "Configure presets, custom formulas, and sample rate inside the Bytebeat tab.",
    )
    register_engine_settings(
        "voice",
        "tracker_mod",
        "Tracker MOD / XM / S3M",
        [],
        "Configure module file, sample index, and channels inside the Tracker tab.",
    )
    register_engine_settings(
        "voice",
        "gemini_tts",
        "Gemini TTS (Cloud)",
        [],
        "Configure TTS model and voice inside the Animalese & TTS tab.",
    )
    register_engine_settings(
        "voice",
        "dandy",
        "Dandy Filler-Word Bank",
        [
            {
                "key": "source",
                "label": "Clip Generator Source",
                "kind": "choice",
                "default": "auto",
                "choices": [
                    ("formant", "Offline Formant Synth"),
                    ("gemini_tts", "Gemini TTS (Cache Once -> WAV)"),
                    ("cli_tts", "Local CLI TTS (espeak-ng/espeak)"),
                    ("auto", "Auto (CLI -> Formant)"),
                ],
                "tooltip": "Pick 'Gemini TTS' once to bake crisp spoken filler words into local WAV cache forever",
            },
            {
                "key": "custom_fillers",
                "label": "Custom Fillers (comma)",
                "kind": "text",
                "default": "",
                "tooltip": "Optional comma-separated filler words overriding this character's default bank",
            },
            {
                "key": "custom_endings",
                "label": "Custom Endings (comma)",
                "kind": "text",
                "default": "",
                "tooltip": "Optional comma-separated sentence-ending words",
            },
            {
                "key": "pitch_jitter",
                "label": "Pitch Jitter",
                "kind": "float",
                "default": 0.03,
                "min": 0.0,
                "max": 0.15,
                "step": 0.01,
            },
        ],
        "Generate-once character filler-word bank stitched per sentence (inspired by Dandy Dungeon).",
    )
    register_engine_settings(
        "voice",
        "music_snippets",
        "Music Snippets (Multi-Genre)",
        [
            {
                "key": "music_genre",
                "label": "Genre",
                "kind": "choice",
                "default": "auto",
                "choices": list(MUSIC_GENRE_LABELS.items()),
            },
            {
                "key": "richness",
                "label": "Arrangement Richness",
                "kind": "choice",
                "default": "rich",
                "choices": [
                    ("simple", "Simple (Light)"),
                    ("rich", "Rich (Full Layers)"),
                    ("lush", "Lush (Harmonic Stack)"),
                ],
            },
            {
                "key": "intensity",
                "label": "Intensity",
                "kind": "float",
                "default": 1.0,
                "min": 0.3,
                "max": 1.5,
                "step": 0.05,
            },
            {
                "key": "swing",
                "label": "Swing / Groove",
                "kind": "float",
                "default": 0.14,
                "min": 0.0,
                "max": 0.35,
                "step": 0.01,
            },
        ],
        "Multi-genre musical mini-riffs (user audio files in rooms/<id>/sounds/snippets/<genre>/ always take priority).",
    )
    register_engine_settings(
        "voice",
        "wavetable",
        "AKWF Wavetable Cadence",
        [
            {"key": "bitcrush_steps", "label": "Bitcrush Steps (0=Off)", "kind": "int", "default": 0, "min": 0, "max": 16, "step": 1},
            {"key": "brightness", "label": "Harmonic Brightness", "kind": "float", "default": 1.0, "min": 0.4, "max": 1.6, "step": 0.05},
        ],
        "Single-cycle AKWF wavetable speech cadence.",
    )
    register_engine_settings(
        "voice",
        "microchop",
        "Micro-Chop SFX Clips",
        [
            {"key": "jitter", "label": "Pitch Jitter", "kind": "float", "default": 0.06, "min": 0.0, "max": 0.25, "step": 0.01},
        ],
        "Stitches short slices from local SFX folders or room sounds.",
    )
    register_engine_settings(
        "voice",
        "oscilloscope_synth",
        "Oscilloscope Vocal Synth (XY Lissajous)",
        [
            {
                "key": "shape_preset",
                "label": "XY Shape",
                "kind": "choice",
                "default": "auto_mood",
                "choices": [
                    ("auto_mood", "Auto (Follow Mood)"),
                    ("sphere", "3D Rotating Sphere / Ball"),
                    ("lissajous", "Lissajous Knot"),
                    ("starflower", "Starflower Rose Curve"),
                    ("torus", "Torus Ring"),
                    ("orbit", "Epicycle Orbit"),
                ],
            },
            {"key": "carrier_hz", "label": "Carrier Pitch (Hz)", "kind": "float", "default": 165.0, "min": 80.0, "max": 440.0, "step": 5.0},
            {"key": "modulation_depth", "label": "Speech Modulation", "kind": "float", "default": 0.65, "min": 0.1, "max": 1.0, "step": 0.05},
            {
                "key": "harmonic_ratio",
                "label": "Harmonic Ratio",
                "kind": "choice",
                "default": "auto",
                "choices": [
                    ("auto", "Auto (Vowel Formant)"),
                    ("3:2", "3:2 Fifth"),
                    ("4:3", "4:3 Fourth"),
                    ("5:4", "5:4 Major Third"),
                    ("7:5", "7:5 Complex Knot"),
                ],
            },
        ],
        "Stereo XY oscilloscope-music voice (Left=X, Right=Y) that draws live spheres, knots, and flowers on the CRT scope.",
    )
    register_engine_settings(
        "voice",
        "fm_chiptune",
        "FM 2-Op Chiptune Babble",
        [
            {"key": "mod_ratio", "label": "FM Modulator Ratio", "kind": "float", "default": 2.0, "min": 0.5, "max": 8.0, "step": 0.25},
            {"key": "mod_index", "label": "FM Index (Bite)", "kind": "float", "default": 2.4, "min": 0.2, "max": 8.0, "step": 0.2},
        ],
        "Expressive 2-operator FM chiptune speech babble tuned by companion mood.",
    )
    register_engine_settings(
        "voice",
        "klatt_vocoder",
        "Klatt Formant Vocoder",
        [
            {"key": "robot_mix", "label": "Robotic Buzz Mix", "kind": "float", "default": 0.75, "min": 0.0, "max": 1.0, "step": 0.05},
            {"key": "carrier_hz", "label": "Carrier Pitch (Hz)", "kind": "float", "default": 135.0, "min": 70.0, "max": 320.0, "step": 5.0},
        ],
        "Retro parallel-formant vocoder driven by IPA syllables (zero external weights).",
    )
    register_engine_settings(
        "voice",
        "synth",
        "Procedural Synth Blips",
        [
            {
                "key": "timbre",
                "label": "Timbre",
                "kind": "choice",
                "default": "auto",
                "choices": [
                    ("auto", "Auto (Companion Default)"),
                    ("retro", "Retro Square"),
                    ("bell", "Bell / FM"),
                    ("chime", "Soft Chime"),
                    ("soft", "Warm Sine"),
                ],
            },
        ],
        "Lightweight procedural blips for any companion.",
    )

    # --- Sprite FX ---
    register_engine_settings(
        "fx",
        "none",
        "None (Original)",
        [],
        "Renders sprites untouched without RGBA post-processing.",
    )
    for fx_id, fx_title in (
        ("hue_cycle", "Rainbow Hue Shift"),
        ("pastel_shift", "Pastel Chroma Drift"),
        ("cyber_scanlines", "CRT Scanlines"),
        ("hologram", "Hologram Flicker"),
        ("glitch_rgb", "RGB Chromatic Glitch"),
        ("vapor_duotone", "Vaporwave Duotone"),
        ("bayer_dither", "Ordered Bayer Dither (DMG / 1-Bit)"),
        ("halftone_dots", "Comic Halftone Dots"),
        ("crt_phosphor", "CRT Aperture Grille + Bloom"),
        ("pen_sketch", "Loose Pen & Ink Sketch"),
        ("posterize_dither", "Posterize + Pixel Dither"),
    ):
        register_engine_settings(
            "fx",
            fx_id,
            fx_title,
            [
                {"key": "speed", "label": "Animation Speed", "kind": "float", "default": 1.0, "min": 0.1, "max": 4.0, "step": 0.1},
                {"key": "intensity", "label": "Effect Intensity", "kind": "float", "default": 1.0, "min": 0.15, "max": 1.5, "step": 0.05},
            ],
            f"Live RGBA shader effect: {fx_title}.",
        )
    register_engine_settings(
        "fx",
        "datamosh_glitch",
        "Datamosh / Frame-Gen Smear",
        [
            {"key": "speed", "label": "Animation Speed", "kind": "float", "default": 0.85, "min": 0.1, "max": 4.0, "step": 0.05},
            {"key": "intensity", "label": "Effect Intensity", "kind": "float", "default": 0.55, "min": 0.15, "max": 1.5, "step": 0.05},
        ],
        "Subtle intermittent P-frame macroblock pulses and chroma shimmer.",
    )

    # --- Motion Engines ---
    register_engine_settings(
        "motion",
        "smooth",
        "Smooth Spring",
        [
            {"key": "bounce_scale", "label": "Bounce Scale", "kind": "float", "default": 1.0, "min": 0.3, "max": 1.8, "step": 0.05},
        ],
        "Classic single-sprite spring bounce and squash-stretch.",
    )
    register_engine_settings(
        "motion",
        "paper_doll",
        "Paper-Doll Cutout (Brass Brads)",
        [
            {"key": "step_hz", "label": "Stepped FPS", "kind": "int", "default": 8, "min": 4, "max": 24, "step": 1},
            {"key": "show_brads", "label": "Show Brass Brads", "kind": "bool", "default": True},
        ],
        "Stepped cutout animation rig with brass brad pins.",
    )
    register_engine_settings(
        "motion",
        "mechanical",
        "Mechanical Cutout (Clockwork Gears)",
        [
            {"key": "step_hz", "label": "Tick FPS", "kind": "int", "default": 5, "min": 3, "max": 16, "step": 1},
            {"key": "gear_speed", "label": "Gear Speed", "kind": "float", "default": 1.0, "min": 0.4, "max": 2.0, "step": 0.05},
        ],
        "Stepped clockwork escapement motion with rotating gear pins.",
    )
    register_engine_settings(
        "motion",
        "wasu_puppet",
        "Wasu-Art Paper Puppet (Linkage)",
        [
            {"key": "step_size", "label": "Cardstock Step Size", "kind": "float", "default": 0.04, "min": 0.01, "max": 0.12, "step": 0.01},
            {"key": "paper_shadow", "label": "Cardstock Drop Shadow", "kind": "bool", "default": True},
        ],
        "Rigid pull-tab linkage cutout rig.",
    )
    register_engine_settings(
        "motion",
        "wasu_physics",
        "Wasu-Art Physics Paper Doll (Pull-Tab, Wires & 3D Flip)",
        [
            {"key": "stiffness", "label": "Pull-Tab Stiffness", "kind": "float", "default": 78.0, "min": 30.0, "max": 160.0, "step": 2.0},
            {"key": "stop_bounce", "label": "Stop-Pin Bounce", "kind": "float", "default": 0.32, "min": 0.0, "max": 0.65, "step": 0.02},
            {"key": "hand_drift", "label": "Hand-Operated Drift", "kind": "float", "default": 0.65, "min": 0.0, "max": 1.5, "step": 0.05, "tooltip": "Organic, slightly random easing mimicking a real hand holding the paper puppet"},
            {"key": "wire_rods", "label": "Wire Control Rods", "kind": "bool", "default": True, "tooltip": "Draw thin metallic control rods connected to hinged limbs"},
            {"key": "paper_mario_flip", "label": "Paper Mario 3D Flip", "kind": "bool", "default": True, "tooltip": "Spin flat cardstock around Y-axis with edge thickness & warm back-face tint"},
            {"key": "snap_hands", "label": "Instant Snap Hand Swaps", "kind": "bool", "default": True, "tooltip": "Crisp 0-frame hand cutout swaps (open/closed/point) using snap_files"},
        ],
        "Physical pull-tab slider, crank-rocker linkage, sliding eyelids/mouth, wire rods, organic hand easing, and 3D Paper Mario spin.",
    )
    register_engine_settings(
        "motion",
        "souptoys_physics",
        "Souptoys Spring-Gravity Toy",
        [
            {"key": "gravity_scale", "label": "Gravity Scale", "kind": "float", "default": 1.0, "min": 0.3, "max": 2.0, "step": 0.05},
            {"key": "drag_inertia", "label": "Drag Inertia", "kind": "float", "default": 1.0, "min": 0.3, "max": 2.0, "step": 0.05},
        ],
        "Damped spring-pendulum & gravity physics driven by desktop drags and pokes.",
    )
    register_engine_settings(
        "motion",
        "puppet_25d",
        "2.5D Parallax & Multi-Pose Physics",
        [
            {"key": "parallax_strength", "label": "Parallax Strength", "kind": "float", "default": 1.0, "min": 0.3, "max": 1.8, "step": 0.05},
            {"key": "gaze_smoothing", "label": "Gaze Smoothing", "kind": "float", "default": 1.0, "min": 0.3, "max": 2.0, "step": 0.05},
        ],
        "Depth-parallax rig tracking cursor yaw/pitch.",
    )
    register_engine_settings(
        "motion",
        "pose_puppet",
        "Pose Puppet (Animation-Driven Moods)",
        [
            {"key": "pose_energy", "label": "Pose Energy", "kind": "float", "default": 1.0, "min": 0.3, "max": 1.8, "step": 0.05},
            {"key": "parallax_strength", "label": "Parallax Strength", "kind": "float", "default": 1.0, "min": 0.3, "max": 1.8, "step": 0.05},
        ],
        "Mood choreography layered on top of 2.5D parallax physics.",
    )
    register_engine_settings(
        "motion",
        "oscilloscope_crt",
        "Oscilloscope CRT (Live Waveform)",
        [
            {
                "key": "phosphor_theme",
                "label": "Phosphor Theme",
                "kind": "choice",
                "default": "auto_mood",
                "choices": [
                    ("auto_mood", "Auto (Follow Mood)"),
                    ("emerald", "Classic Emerald CRT"),
                    ("amber", "Warm Amber Scope"),
                    ("cyan", "Studio Cyan"),
                    ("magenta", "Synth Magenta"),
                ],
            },
            {
                "key": "trace_mode",
                "label": "Trace Mode",
                "kind": "choice",
                "default": "auto_mood",
                "choices": [
                    ("auto_mood", "Auto (Follow Mood)"),
                    ("live_audio", "Live Audio (Auto XY / Wave)"),
                    ("waveform", "Waveform Scope"),
                    ("lissajous", "Lissajous Phase Spiral"),
                    ("dual", "Dual Wave + Lissajous"),
                ],
            },
            {
                "key": "bezel_style",
                "label": "Bezel Style",
                "kind": "choice",
                "default": "crt_chassis",
                "choices": [
                    ("crt_chassis", "CRT Chassis + Knobs"),
                    ("floating_glass", "Floating Glass Screen"),
                    ("minimal", "Minimal Trace Only"),
                ],
            },
            {"key": "glow_intensity", "label": "Phosphor Glow", "kind": "float", "default": 1.0, "min": 0.3, "max": 1.8, "step": 0.05},
            {"key": "scanlines", "label": "CRT Scanlines", "kind": "bool", "default": True},
            {"key": "show_grid", "label": "Graticule Grid", "kind": "bool", "default": True},
        ],
        "Zero-PNG procedural Cairo phosphor oscilloscope reacting live to speech amplitude, gaze, pokes, and mood.",
    )
    register_engine_settings(
        "motion",
        "mesh_3d",
        "3D Mesh Renderer (.glb / .obj)",
        [
            {"key": "spin_speed", "label": "Spin Speed (rad/s)", "kind": "float", "default": 0.75, "min": -3.0, "max": 3.0, "step": 0.05},
            {"key": "pitch_deg", "label": "Camera Pitch (°)", "kind": "float", "default": 12.0, "min": -45.0, "max": 45.0, "step": 1.0},
            {"key": "look_tracking", "label": "Follow Cursor Gaze", "kind": "bool", "default": True},
            {"key": "wireframe_edges", "label": "Facet Wireframe Edges", "kind": "bool", "default": False},
            {"key": "model_path", "label": "Override .glb/.obj Path", "kind": "text", "default": ""},
        ],
        "Lightweight real-time 3D software renderer for .glb/.obj companion meshes (zero OpenGL/Blender runtime needed).",
    )
    register_engine_settings(
        "motion",
        "still",
        "No Motion (Classic Still Frame)",
        [
            {"key": "pixel_crisp", "label": "Crisp Pixel Scaling", "kind": "bool", "default": False},
            {"key": "mute_particles", "label": "Hide Accent Particles", "kind": "bool", "default": False},
        ],
        "Pure frame-swap presentation with zero bounce, squash, tilt, or spring motion (classic Scratch / Snap! feel).",
    )
    register_engine_settings(
        "motion",
        "flipbook_cel",
        "Flipbook Cel Loop (Multi-Frame)",
        [
            {"key": "fps", "label": "Cel Loop FPS", "kind": "int", "default": 8, "min": 2, "max": 24, "step": 1},
            {"key": "smear_strength", "label": "Smear & Snap Energy", "kind": "float", "default": 0.65, "min": 0.0, "max": 1.5, "step": 0.05},
        ],
        "Cycles numbered multi-frame sprites (<state>_0..3.png) or stepped cel smear frames.",
    )
    register_engine_settings(
        "motion",
        "comic_squash",
        "Comic Anticipation & Follow-Through",
        [
            {"key": "anticipation_scale", "label": "Anticipation Crouch", "kind": "float", "default": 1.0, "min": 0.2, "max": 2.0, "step": 0.05},
            {"key": "follow_through", "label": "Follow-Through Bounce", "kind": "float", "default": 1.0, "min": 0.2, "max": 2.0, "step": 0.05},
        ],
        "3-frame cartoon anticipation dip before hops/mood changes with bouncy follow-through.",
    )
    register_engine_settings(
        "motion",
        "verlet_ribbon",
        "Verlet Ribbon / Scarf Physics",
        [
            {"key": "stiffness", "label": "Cloth Stiffness", "kind": "float", "default": 0.78, "min": 0.3, "max": 1.0, "step": 0.02},
            {"key": "wind", "label": "Ambient Breeze", "kind": "float", "default": 0.22, "min": -1.0, "max": 1.0, "step": 0.05},
            {"key": "length", "label": "Tail Length", "kind": "float", "default": 1.0, "min": 0.6, "max": 1.6, "step": 0.05},
            {
                "key": "ribbon_style",
                "label": "Ribbon Style",
                "kind": "choice",
                "default": "pixel_scarf",
                "choices": [
                    ("pixel_scarf", "Pixel Scarf"),
                    ("flowing_ribbon", "Flowing Ribbon"),
                    ("cable_cord", "Headphone / Controller Cord"),
                    ("magic_cape", "Mini Cape"),
                ],
            },
            {
                "key": "color_preset",
                "label": "Color Accent",
                "kind": "choice",
                "default": "auto",
                "choices": [
                    ("auto", "Auto (Cyan & Magenta)"),
                    ("crimson", "Crimson"),
                    ("cyan", "Cyan"),
                    ("gold", "Gold"),
                    ("violet", "Violet"),
                ],
            },
        ],
        "6-node Verlet point-mass scarf, ribbon, mini-cape, or cord responding to drag, pokes, and speech.",
    )


_register_builtins()
