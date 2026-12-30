"""Foldered per-companion "Rooms" for scoped memory, history, notes RAG, sounds, privacy, and decor."""

import json
import os
from pathlib import Path
import re
import shutil
import zipfile

from .profiles import get_profile

DEFAULT_CONFIG_DIR = Path.home() / ".config" / "ai_gimp_addons"
DEFAULT_ROOMS_DIR = DEFAULT_CONFIG_DIR / "rooms"
DEFAULT_SHARED_MEMORY_PATH = DEFAULT_CONFIG_DIR / "shared_memory.md"
LEGACY_MEMORY_PATH = DEFAULT_CONFIG_DIR / "companion_memory.md"
LEGACY_HISTORY_DIR = DEFAULT_CONFIG_DIR / "history"
DEFAULT_ASSETS_SOUNDS_DIR = Path(__file__).resolve().parents[1] / "assets" / "sounds"

AUDIO_EXTENSIONS = (".wav", ".ogg", ".oga", ".flac", ".mp3")
EVENT_SOUND_STEMS = ("crash", "alert", "happy", "sleepy", "thinking")

DEFAULT_PRIVACY = {
    "allowed_paths": [],
    "blocked_paths": [],
    "allow_auto_watch": True,
    "require_paid_model": False,
    "notes": "",
}

ROOM_PRIVACY_OVERRIDES = {
    "cachyos": {
        "require_paid_model": True,
    },
}


def default_privacy_for(app_id):
    """Return baseline privacy defaults for ``app_id`` (with room-specific overrides)."""
    base = dict(DEFAULT_PRIVACY)
    base.update(ROOM_PRIVACY_OVERRIDES.get(sanitize_room_id(app_id), {}))
    return base

DEFAULT_DECOR = {
    "charms": [],
    "furniture": [],
    "orbiting_helpers": [],
    "bubble_font": "",
    "bubble_font_size": 10,
    "voice_mode": "auto",
    "animalese_bank": "default",
    "animalese_js_shorten": True,
    "voice_stride": 2,
    "roam_enabled": False,
    "sprite_style": "",
    "auto_hook_agents": True,
    "utau_bank": "",
    "bytebeat_preset": "42_melody",
    "bytebeat_formula": "",
    "tracker_mod_file": "",
    "tracker_sample_idx": -1,
    "tts_model": "gemini-3.8-flash-lite-tts",
    "tts_voice": "Kore",
    "sprite_fx": "none",
    "sprite_fx_speed": 1.0,
    "stage_frame": "none",
    "motion_style": "smooth",
    "voice_pitch": 1.0,
    "voice_speed": 1.0,
    "voice_volume": 0.85,
    "voice_cadence": "syllable",
    "passive_report_mode": "quiet_bubble",
    "gibberlink_handshake": True,
    "gibberlink_protocol": 1,
    "bytebeat_rate": 8000,
    "bytebeat_chopped": False,
    "chopped_speech": False,
    "tracker_play_mode": "blips",
    "tracker_channels": "1,2",
    "mood_voice_map": {},
    "allow_intrusive_interactions": False,
    "enabled_intrusive_ids": [],
    "use_orchestrator": False,
    "allow_agent_tools": False,
    "model_override": "",
    "escalate_model_override": "",
    "display_mode": "auto",
    "accessory_id": "",
    "auto_tone_lean": "balanced",
    "fresh_maturity_mode": False,
    "proactive_enabled": False,
    "proactive_idle_s": 180,
    "narrator_interval_s": 0,
    "idle_chatter_mode": "contextual",
    "corridor_partner": "",
    "voice_ipa_enabled": False,
    "voice_fx_layer": "none",
    "xeyes_gaze_enabled": False,
    "xeyes_context_digest": False,
    "music_genre": "auto",
    "jukebox_source": "synth",
    "jukebox_station": "auto",
    "voice_params": {},
    "fx_params": {},
    "motion_params": {},
    "kit_privacy_mode": "strict",
    "random_checks_enabled": True,
    "micro_reactions_enabled": True,
    "circadian_arc_enabled": True,
    "texting_debounce_enabled": False,
    "two_beat_bubbles_enabled": True,
    "gemma_passive_reporter": False,
    "corridor_partners": [],
    "auto_title_threads": True,
    "auto_title_use_llm": False,
    "ambient_hallway_banter": False,
    "edge_peek_on_hold": True,
    "room_mode_enabled": False,
    "room_25d_enabled": True,
    "empty_room_walkin": False,
    "room_wallpaper": "auto",
    "room_playful_interrupt": False,
    "room_bond_xp": 0,
    "room_guest_visits_enabled": True,
    "room_back_decor": ["desk_plant", "desk_lamp"],
    "room_fore_props": [],
    "room_back_positions": {},
    "room_fore_positions": {},
    "room_nailed_props": [],
    "room_prop_weights": {},
    "room_design_mode": False,
    "room_furniture_style": "auto",
}

ROOM_DECOR_OVERRIDES = {
    "antigravity_tan": {
        "voice_mode": "animalese",
        "animalese_bank": "squeaky",
    },
    "krita": {
        "voice_mode": "animalese",
        "animalese_bank": "default",
    },
    "inkscape": {
        "sprite_fx": "hue_cycle",
    },
    "kde_kori": {
        "voice_mode": "microchop",
    },
    "kde_konqi": {
        "voice_mode": "microchop",
    },
    "kde_katie": {
        "voice_mode": "microchop",
    },
    "pepako_puppet": {
        "motion_style": "puppet_25d",
        "use_orchestrator": True,
        "allow_agent_tools": True,
    },
    "cachyos": {
        "allow_agent_tools": True,
    },
    "firefox": {
        "auto_tone_lean": "lean_casual",
        "allow_agent_tools": True,
    },
    "libtas": {
        "voice_mode": "bytebeat",
        "room_wallpaper": "pixel_arcade",
    },
    "blender": {
        "room_wallpaper": "cyber_terminal",
    },
    "kdenlive": {
        "room_wallpaper": "studio_loft",
    },
    "github_copilot": {
        "voice_mode": "fm_chiptune",
        "room_wallpaper": "cyber_terminal",
        "allow_agent_tools": True,
    },
    "obsidian": {
        "voice_mode": "wavetable",
        "voice_fx_layer": "lofi_tape",
        "room_wallpaper": "starlight_loft",
        "allow_agent_tools": True,
    },
    "video_player": {
        "voice_mode": "music_snippets",
        "room_wallpaper": "retro_lab",
        "allow_agent_tools": True,
    },
    "libresprite": {
        "voice_mode": "fm_chiptune",
        "motion_style": "flipbook_cel",
        "room_wallpaper": "pixel_arcade",
        "furniture": ["pixel_tablet", "palette_tray", "arcade_cabinet", "desk_lamp"],
        "allow_agent_tools": True,
    },
    "steam": {
        "voice_mode": "animalese",
        "room_wallpaper": "cozy_cafe",
        "furniture": ["steam_parcel_box", "steam_deck_dock", "gamepad_cart", "desk_lamp"],
        "allow_agent_tools": True,
    },
}


def default_decor_for(app_id):
    """Return baseline room_decor defaults for ``app_id`` (with companion-specific voice defaults)."""
    base = dict(DEFAULT_DECOR)
    base.update(ROOM_DECOR_OVERRIDES.get(sanitize_room_id(app_id), {}))
    return base

STARTER_SHARED_MEMORY = (
    "# Shared Hallway Memory\n\n"
    "- Global preferences shared across all Companion rooms.\n"
)


def sanitize_room_id(app_id):
    """Normalize a companion/style ID to safe filesystem characters."""
    cleaned = re.sub(r"[^a-z0-9_-]+", "", (app_id or "gimp").strip().lower())
    return cleaned or "gimp"


def get_room_dir(app_id, rooms_dir=None):
    """Return the room directory Path for app_id without mutating the filesystem."""
    base = Path(rooms_dir) if rooms_dir else DEFAULT_ROOMS_DIR
    return base / sanitize_room_id(app_id)


def _atomic_write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return path


def _starter_room_memory(clean_id):
    prof = get_profile(clean_id)
    return (
        f"# {prof['display_name']} — {prof['mascot_name']} Room Memory\n\n"
        "- App-specific workflows, habits, and project notes live here.\n"
    )


def ensure_room(app_id, rooms_dir=None, legacy_history_dir=None):
    """Ensure room directory structure exists and non-destructively migrate legacy history."""
    clean_id = sanitize_room_id(app_id)
    room_dir = get_room_dir(clean_id, rooms_dir=rooms_dir)
    notes_dir = room_dir / "notes"
    sounds_dir = room_dir / "sounds"
    assets_dir = room_dir / "assets"
    engines_dir = room_dir / "engines"
    memory_path = room_dir / "memory.md"
    history_path = room_dir / "history.jsonl"
    privacy_path = room_dir / "privacy.json"
    decor_path = room_dir / "room_decor.json"
    interactions_path = room_dir / "interactions.json"

    room_dir.mkdir(parents=True, exist_ok=True)
    notes_dir.mkdir(parents=True, exist_ok=True)
    sounds_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)
    engines_dir.mkdir(parents=True, exist_ok=True)

    if not memory_path.exists():
        _atomic_write_text(memory_path, _starter_room_memory(clean_id))

    if not privacy_path.exists():
        _atomic_write_text(
            privacy_path,
            json.dumps(default_privacy_for(clean_id), indent=2, ensure_ascii=False) + "\n",
        )

    if not decor_path.exists():
        _atomic_write_text(
            decor_path,
            json.dumps(default_decor_for(clean_id), indent=2, ensure_ascii=False) + "\n",
        )

    if not history_path.exists():
        leg_dir = (
            Path(legacy_history_dir)
            if legacy_history_dir
            else (LEGACY_HISTORY_DIR if rooms_dir is None else None)
        )
        if leg_dir is not None:
            legacy_hist = leg_dir / f"{clean_id}.jsonl"
            if legacy_hist.is_file():
                try:
                    shutil.copy2(legacy_hist, history_path)
                except OSError:
                    pass

    return {
        "app_id": clean_id,
        "room_dir": room_dir,
        "memory_path": memory_path,
        "history_path": history_path,
        "notes_dir": notes_dir,
        "sounds_dir": sounds_dir,
        "assets_dir": assets_dir,
        "engines_dir": engines_dir,
        "interactions_path": interactions_path,
        "privacy_path": privacy_path,
        "decor_path": decor_path,
    }


def summarize_room(app_id, rooms_dir=None):
    """Return compact counts of assets, sounds, notes, engines, interactions, and history in a room."""
    clean_id = sanitize_room_id(app_id)
    room_dir = get_room_dir(clean_id, rooms_dir=rooms_dir)
    assets_dir = room_dir / "assets"
    sounds_dir = room_dir / "sounds"
    notes_dir = room_dir / "notes"
    engines_dir = room_dir / "engines"
    hist_file = room_dir / "history.jsonl"
    inter_file = room_dir / "interactions.json"
    mini_file = room_dir / "mini_app.json"

    asset_count = (
        sum(
            1
            for p in assets_dir.iterdir()
            if not p.name.startswith(".") and p.is_file() and p.suffix.lower() == ".png"
        )
        if assets_dir.is_dir()
        else 0
    )
    sound_count = (
        sum(
            1
            for p in sounds_dir.iterdir()
            if not p.name.startswith(".") and p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS
        )
        if sounds_dir.is_dir()
        else 0
    )
    note_count = (
        sum(
            1
            for p in notes_dir.iterdir()
            if not p.name.startswith(".") and p.is_file() and p.suffix.lower() in (".md", ".txt")
        )
        if notes_dir.is_dir()
        else 0
    )
    engine_count = (
        sum(
            1
            for p in engines_dir.iterdir()
            if not p.name.startswith(".") and p.is_file() and p.suffix.lower() == ".py"
        )
        if engines_dir.is_dir()
        else 0
    )
    custom_interactions = 0
    if inter_file.is_file():
        try:
            loaded = json.loads(inter_file.read_text(encoding="utf-8"))
            items = loaded if isinstance(loaded, list) else (loaded.get("interactions") if isinstance(loaded, dict) else [])
            if isinstance(items, list):
                custom_interactions = len(items)
        except (OSError, json.JSONDecodeError):
            custom_interactions = 0

    history_count = 0
    if hist_file.is_file():
        try:
            history_count = sum(1 for ln in hist_file.read_text(encoding="utf-8").splitlines() if ln.strip())
        except OSError:
            history_count = 0

    return {
        "app_id": clean_id,
        "room_dir": room_dir,
        "exists": room_dir.is_dir(),
        "assets": asset_count,
        "sounds": sound_count,
        "notes": note_count,
        "engines": engine_count,
        "custom_interactions": custom_interactions,
        "history": history_count,
        "has_rig": (assets_dir / "rig.json").is_file(),
        "has_mini_app": mini_file.is_file(),
    }


def export_room_bundle(app_id, out_zip, rooms_dir=None):
    """Export rooms/<app_id>/ as a portable zip bundle with bundle_meta.json."""
    clean_id = sanitize_room_id(app_id)
    room_dir = get_room_dir(clean_id, rooms_dir=rooms_dir)
    if not room_dir.is_dir():
        raise FileNotFoundError(f"Room directory not found: {room_dir}")
    out_path = Path(out_zip)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bundle_meta.json", json.dumps({"app_id": clean_id, "format": "ai_companion_room_v1"}, indent=2) + "\n")
        for item in sorted(room_dir.rglob("*"), key=lambda p: str(p).lower()):
            rel = item.relative_to(room_dir)
            if any(part.startswith(".") or part == "__pycache__" or part.endswith(".tmp") for part in rel.parts):
                continue
            if item.is_file():
                zf.write(item, arcname=str(rel))
    return out_path


def import_room_bundle(zip_path, rooms_dir=None, target_app_id=None, overwrite=False):
    """Safely validate and import a room zip bundle into rooms/<app_id>/ (blocking zip-slip)."""
    zp = Path(zip_path)
    if not zp.is_file():
        raise FileNotFoundError(f"Room bundle zip not found: {zp}")

    with zipfile.ZipFile(zp, "r") as zf:
        members = zf.namelist()
        meta_app = None
        if "bundle_meta.json" in members:
            try:
                meta = json.loads(zf.read("bundle_meta.json").decode("utf-8"))
                if isinstance(meta, dict) and meta.get("app_id"):
                    meta_app = sanitize_room_id(str(meta["app_id"]))
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                meta_app = None
        app_id = sanitize_room_id(target_app_id or meta_app or zp.stem)
        info = ensure_room(app_id, rooms_dir=rooms_dir)
        dst_root = info["room_dir"].resolve()

        # Validate every archive member BEFORE extracting anything
        safe_entries = []
        for name in members:
            if name == "bundle_meta.json" or name.endswith("/"):
                continue
            rel_p = Path(name)
            if rel_p.is_absolute() or ".." in rel_p.parts or "\x00" in name:
                raise ValueError(f"Unsafe path in room bundle zip: {name!r}")
            if any(part.startswith(".") or part == "__pycache__" for part in rel_p.parts):
                continue
            target = (dst_root / rel_p).resolve()
            if not str(target).startswith(str(dst_root) + "/"):
                raise ValueError(f"Room bundle zip member escapes room root: {name!r}")
            safe_entries.append((name, target))

        extracted = 0
        for name, target in safe_entries:
            if target.exists() and not overwrite:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(name, "r") as src_fh, target.open("wb") as dst_fh:
                shutil.copyfileobj(src_fh, dst_fh)
            extracted += 1

    return {"app_id": app_id, "room_dir": info["room_dir"], "files_extracted": extracted}


def copy_pack_assets_to_room(app_id, source_dir, rooms_dir=None, overwrite=False):
    """Copy a companion sprite pack (PNGs, manifests, rig parts) into rooms/<app_id>/assets/."""
    src = Path(source_dir)
    if not src.is_dir():
        raise FileNotFoundError(f"Source sprite pack directory not found: {src}")
    info = ensure_room(app_id, rooms_dir=rooms_dir)
    dst = info["assets_dir"]
    dst.mkdir(parents=True, exist_ok=True)

    def _copy_file(src_file, dst_file):
        if dst_file.exists() and not overwrite:
            return
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst_file)

    for entry in sorted(src.iterdir(), key=lambda p: p.name.lower()):
        if entry.name.startswith(".") or entry.name == "__pycache__":
            continue
        if entry.is_file() and (
            entry.suffix.lower() == ".png" or entry.name in ("character.json", "rig.json")
        ):
            _copy_file(entry, dst / entry.name)
        elif entry.is_dir() and entry.name in ("rig_parts", "rig_parts_svg"):
            for child in sorted(entry.rglob("*"), key=lambda p: str(p).lower()):
                if any(part.startswith(".") or part == "__pycache__" for part in child.relative_to(entry).parts):
                    continue
                if child.is_file():
                    _copy_file(child, dst / entry.name / child.relative_to(entry))
    return dst


def load_shared_memory(path=None, legacy_path=None):
    """Load global shared hallway memory, seeding non-destructively from legacy companion_memory.md."""
    target = Path(path) if path else DEFAULT_SHARED_MEMORY_PATH
    if not target.exists():
        legacy = (
            Path(legacy_path)
            if legacy_path
            else (LEGACY_MEMORY_PATH if path is None else None)
        )
        seeded = None
        if legacy is not None and legacy.is_file():
            try:
                raw_legacy = legacy.read_text(encoding="utf-8")
                if raw_legacy.strip():
                    seeded = raw_legacy.rstrip() + "\n"
            except OSError:
                seeded = None
        if seeded is None:
            seeded = STARTER_SHARED_MEMORY
        _atomic_write_text(target, seeded)
        return seeded

    try:
        text = target.read_text(encoding="utf-8")
        return text if text.strip() else STARTER_SHARED_MEMORY
    except OSError:
        return STARTER_SHARED_MEMORY


def save_shared_memory(text, path=None):
    """Save global shared hallway memory atomically."""
    target = Path(path) if path else DEFAULT_SHARED_MEMORY_PATH
    content = (text or "").rstrip() + "\n"
    return _atomic_write_text(target, content)


def load_room_memory(app_id, rooms_dir=None):
    """Load per-room markdown memory, creating the room scaffold if needed."""
    info = ensure_room(app_id, rooms_dir=rooms_dir)
    clean_id = info["app_id"]
    try:
        text = info["memory_path"].read_text(encoding="utf-8")
        return text if text.strip() else _starter_room_memory(clean_id)
    except OSError:
        return _starter_room_memory(clean_id)


def save_room_memory(app_id, text, rooms_dir=None):
    """Atomically save per-room markdown memory."""
    info = ensure_room(app_id, rooms_dir=rooms_dir)
    content = (text or "").rstrip() + "\n"
    return _atomic_write_text(info["memory_path"], content)


def append_room_memory_note(app_id, note, rooms_dir=None, max_notes=25):
    """Append a concise bullet note to the room's memory.md, capping bullet history cleanly."""
    clean = " ".join((note or "").split()).lstrip("-* ").strip()
    if not clean:
        return False
    current = load_room_memory(app_id, rooms_dir=rooms_dir)
    existing_lines = {
        line.lstrip("-* ").strip().lower()
        for line in current.splitlines()
        if line.strip()
    }
    if clean.lower() in existing_lines:
        return False

    lines = current.splitlines()
    headers = []
    bullets = []
    for ln in lines:
        stripped = ln.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            headers.append(stripped)
        else:
            item = stripped.lstrip("-* ").strip()
            if item:
                bullets.append(f"- {item}")

    bullets.append(f"- {clean}")
    cap = max(1, int(max_notes)) if max_notes else None
    if cap is not None and len(bullets) > cap:
        bullets = bullets[-cap:]

    header_block = "\n".join(headers) if headers else f"# {sanitize_room_id(app_id)} Room Memory"
    updated = header_block.rstrip() + "\n\n" + "\n".join(bullets) + "\n"
    save_room_memory(app_id, updated, rooms_dir=rooms_dir)
    return True


def load_combined_memory(app_id, rooms_dir=None, shared_path=None, legacy_shared_path=None):
    """Combine Shared Hallway Memory and per-room Memory for prompt injection."""
    clean_id = sanitize_room_id(app_id)
    shared_txt = load_shared_memory(path=shared_path, legacy_path=legacy_shared_path).strip()
    room_txt = load_room_memory(clean_id, rooms_dir=rooms_dir).strip()
    return (
        f"## Shared Hallway Memory\n{shared_txt}\n\n"
        f"## Room Memory ({clean_id})\n{room_txt}\n"
    )


def _load_json_with_defaults(path, defaults):
    merged = dict(defaults)
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                merged.update(loaded)
        except (OSError, json.JSONDecodeError):
            pass
    return merged


def load_room_privacy(app_id, rooms_dir=None):
    """Load privacy.json for app_id, merging room-specific defaults cleanly."""
    info = ensure_room(app_id, rooms_dir=rooms_dir)
    return _load_json_with_defaults(info["privacy_path"], default_privacy_for(app_id))


def save_room_privacy(app_id, data, rooms_dir=None):
    """Atomically save privacy.json for app_id."""
    info = ensure_room(app_id, rooms_dir=rooms_dir)
    payload = default_privacy_for(app_id)
    if isinstance(data, dict):
        payload.update(data)
    return _atomic_write_text(
        info["privacy_path"],
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
    )


def load_room_decor(app_id, rooms_dir=None):
    """Load room_decor.json for app_id, merging room-specific defaults."""
    info = ensure_room(app_id, rooms_dir=rooms_dir)
    return _load_json_with_defaults(info["decor_path"], default_decor_for(app_id))


def save_room_decor(app_id, data, rooms_dir=None):
    """Atomically save room_decor.json for app_id."""
    info = ensure_room(app_id, rooms_dir=rooms_dir)
    payload = default_decor_for(app_id)
    if isinstance(data, dict):
        payload.update(data)
    return _atomic_write_text(
        info["decor_path"],
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
    )


def list_room_notes(app_id, rooms_dir=None, max_file_bytes=65536):
    """Return sorted non-hidden .md/.txt drop-in notes inside rooms/<id>/notes/ without creating rooms."""
    notes_dir = get_room_dir(app_id, rooms_dir=rooms_dir) / "notes"
    if not notes_dir.is_dir():
        return []
    out = []
    for entry in sorted(notes_dir.iterdir(), key=lambda p: p.name.lower()):
        if entry.name.startswith(".") or not entry.is_file():
            continue
        if entry.suffix.lower() not in (".md", ".txt"):
            continue
        try:
            raw = entry.read_bytes()[: int(max_file_bytes)]
            txt = raw.decode("utf-8", errors="replace").strip()
        except OSError:
            continue
        if not txt:
            continue
        out.append({"title": entry.stem, "text": txt, "path": str(entry)})
    return out


def list_custom_sounds(style, rooms_dir=None, assets_sounds_dir=None):
    """Discover custom drop-in audio files in rooms/<style>/sounds/ first, then assets/sounds/<style>/."""
    clean = sanitize_room_id(style)
    search_dirs = [
        get_room_dir(clean, rooms_dir=rooms_dir) / "sounds",
        (Path(assets_sounds_dir) if assets_sounds_dir else DEFAULT_ASSETS_SOUNDS_DIR) / clean,
    ]
    results = []
    seen = set()
    for folder in search_dirs:
        if not folder.is_dir():
            continue
        for entry in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if entry.name.startswith(".") or not entry.is_file():
                continue
            if entry.suffix.lower() not in AUDIO_EXTENSIONS:
                continue
            try:
                key = str(entry.resolve())
            except OSError:
                key = str(entry)
            if key in seen:
                continue
            seen.add(key)
            results.append(entry)
    return results


def _is_event_stem(stem, event_name):
    s = stem.lower()
    ev = event_name.lower()
    return s == ev or s.startswith(f"{ev}_") or s.startswith(f"{ev}-")


def pick_custom_sound(style, event=None, variant=0, rooms_dir=None, assets_sounds_dir=None):
    """Select a custom drop-in sound file matching style and optional event, or None if none match."""
    files = list_custom_sounds(
        style, rooms_dir=rooms_dir, assets_sounds_dir=assets_sounds_dir
    )
    if not files:
        return None

    ev = (event or "").strip().lower()
    if ev and ev not in ("blip", "voice"):
        matched = [p for p in files if _is_event_stem(p.stem, ev)]
        if not matched:
            return None
        return matched[int(variant) % len(matched)]

    candidates = [
        p
        for p in files
        if not any(_is_event_stem(p.stem, es) for es in EVENT_SOUND_STEMS)
    ]
    if not candidates:
        return None
    return candidates[int(variant) % len(candidates)]


def list_rooms(rooms_dir=None):
    """List existing room subdirectories with note, sound, and history counts."""
    base = Path(rooms_dir) if rooms_dir else DEFAULT_ROOMS_DIR
    if not base.is_dir():
        return []
    out = []
    for entry in sorted(base.iterdir(), key=lambda p: p.name.lower()):
        if entry.name.startswith(".") or not entry.is_dir():
            continue
        notes_dir = entry / "notes"
        sounds_dir = entry / "sounds"
        assets_dir = entry / "assets"
        hist_file = entry / "history.jsonl"

        note_count = (
            sum(
                1
                for p in notes_dir.iterdir()
                if not p.name.startswith(".")
                and p.is_file()
                and p.suffix.lower() in (".md", ".txt")
            )
            if notes_dir.is_dir()
            else 0
        )
        sound_count = (
            sum(
                1
                for p in sounds_dir.iterdir()
                if not p.name.startswith(".")
                and p.is_file()
                and p.suffix.lower() in AUDIO_EXTENSIONS
            )
            if sounds_dir.is_dir()
            else 0
        )
        asset_count = (
            sum(
                1
                for p in assets_dir.iterdir()
                if not p.name.startswith(".")
                and p.is_file()
                and p.suffix.lower() == ".png"
            )
            if assets_dir.is_dir()
            else 0
        )
        history_count = 0
        if hist_file.is_file():
            try:
                history_count = sum(
                    1
                    for ln in hist_file.read_text(encoding="utf-8").splitlines()
                    if ln.strip()
                )
            except OSError:
                history_count = 0

        out.append(
            {
                "app_id": entry.name,
                "room_dir": entry,
                "note_count": note_count,
                "sound_count": sound_count,
                "asset_count": asset_count,
                "history_count": history_count,
            }
        )
    return out


STARTER_EMERGENT_PERSONA = (
    "# Emergent Self-Notes\n\n"
    "- Quirks, inside jokes, and personality notes developed over time.\n"
)

_SOUL_FILES = (
    "memory.md",
    "medium_term.md",
    "emergent_persona.md",
    "room_decor.json",
    "interactions.json",
    "mini_app.json",
    "learning_progress.json",
)
_SOUL_FORBIDDEN_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".svg", ".wav", ".ogg", ".oga", ".flac", ".mp3"})


def _emergent_persona_path(app_id, rooms_dir=None):
    return get_room_dir(app_id, rooms_dir=rooms_dir) / "emergent_persona.md"


def load_emergent_persona(app_id, rooms_dir=None):
    """Read rooms/<app_id>/emergent_persona.md (returning empty string if absent)."""
    path = _emergent_persona_path(app_id, rooms_dir=rooms_dir)
    if not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def save_emergent_persona(app_id, text, rooms_dir=None):
    """Atomically write rooms/<app_id>/emergent_persona.md."""
    path = _emergent_persona_path(app_id, rooms_dir=rooms_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(str(text or ""), encoding="utf-8")
    os.replace(tmp, path)
    return path


def append_emergent_persona_note(app_id, note, max_notes=24, rooms_dir=None):
    """Deduplicate and append a short emergent self-note bullet, capped at max_notes newest entries."""
    clean = " ".join(str(note or "").strip().split())
    if not clean:
        return False
    if clean.startswith("- "):
        clean = clean[2:].strip()
    if not clean:
        return False
    current = load_emergent_persona(app_id, rooms_dir=rooms_dir) or STARTER_EMERGENT_PERSONA
    header_lines = []
    bullets = []
    for ln in current.splitlines():
        s = ln.strip()
        if s.startswith("- "):
            bullets.append(s[2:].strip())
        elif not bullets:
            header_lines.append(ln)
    norm_new = clean.lower()
    if any(b.lower() == norm_new for b in bullets):
        return False
    bullets.append(clean[:180])
    cap = max(1, int(max_notes))
    if len(bullets) > cap:
        bullets = bullets[-cap:]
    header = "\n".join(header_lines).strip() or "# Emergent Self-Notes"
    body = header + "\n\n" + "\n".join(f"- {b}" for b in bullets) + "\n"
    save_emergent_persona(app_id, body, rooms_dir=rooms_dir)
    return True


def reset_emergent_persona(app_id, rooms_dir=None):
    """Reset rooms/<app_id>/emergent_persona.md to the clean starter template."""
    return save_emergent_persona(app_id, STARTER_EMERGENT_PERSONA, rooms_dir=rooms_dir)


def export_companion_soul(app_id, out_zip_path, rooms_dir=None):
    """Export portable companion soul (memories, emergent notes, decor, mini-app, notes) — zero sprites."""
    cid = sanitize_room_id(app_id)
    room_dir = get_room_dir(cid, rooms_dir=rooms_dir)
    target = Path(out_zip_path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    included = []
    tmp_zip = target.with_name(f".{target.name}.tmp")
    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fname in _SOUL_FILES:
                fpath = room_dir / fname
                if fpath.is_file():
                    zf.write(fpath, arcname=fname)
                    included.append(fname)
            notes_dir = room_dir / "notes"
            if notes_dir.is_dir():
                for nfile in sorted(notes_dir.rglob("*")):
                    if not nfile.is_file():
                        continue
                    if nfile.suffix.lower() in _SOUL_FORBIDDEN_EXTS:
                        continue
                    rel = nfile.relative_to(room_dir).as_posix()
                    zf.write(nfile, arcname=rel)
                    included.append(rel)
            manifest = {
                "schema": "figures-companion-soul/v1",
                "app_id": cid,
                "files": included,
            }
            zf.writestr("soul_manifest.json", json.dumps(manifest, indent=2) + "\n")
        os.replace(tmp_zip, target)
    except Exception:
        tmp_zip.unlink(missing_ok=True)
        raise
    return {"zip_path": target, "app_id": cid, "files": included, "size_bytes": int(target.stat().st_size)}


def import_companion_soul(zip_path, rooms_dir=None, target_app_id=None):
    """Safely import a .soul.zip bundle (zip-slip protected, rejects binary sprite/audio assets)."""
    from pathlib import PurePosixPath

    src = Path(zip_path).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Soul archive not found: {src}")
    with zipfile.ZipFile(src, "r") as zf:
        infos = zf.infolist()
        manifest = {}
        if "soul_manifest.json" in zf.namelist():
            try:
                manifest = json.loads(zf.read("soul_manifest.json").decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                manifest = {}
        app_id = sanitize_room_id(target_app_id or manifest.get("app_id") or src.stem.replace(".soul", ""))
        dest_room = get_room_dir(app_id, rooms_dir=rooms_dir).resolve()
        dest_room.mkdir(parents=True, exist_ok=True)

        extracted = 0
        for info in infos:
            if info.is_dir():
                continue
            raw_name = info.filename
            if not raw_name or "\x00" in raw_name or raw_name.startswith(("/", "\\")):
                raise ValueError(f"Unsafe soul archive path: {raw_name!r}")
            rel = PurePosixPath(raw_name.replace("\\", "/"))
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError(f"Unsafe soul traversal path: {raw_name!r}")
            if raw_name == "soul_manifest.json":
                continue
            if rel.parts[0] in ("assets", "styles", "sounds", "engines"):
                raise ValueError(f"Soul archive must not contain asset/code folder: {raw_name!r}")
            if rel.suffix.lower() in _SOUL_FORBIDDEN_EXTS:
                raise ValueError(f"Soul archive must not contain binary media asset: {raw_name!r}")
            allowed = (len(rel.parts) == 1 and rel.parts[0] in _SOUL_FILES) or (
                len(rel.parts) >= 2 and rel.parts[0] == "notes"
            )
            if not allowed:
                continue
            out_path = (dest_room / Path(*rel.parts)).resolve()
            if not str(out_path).startswith(str(dest_room) + os.sep):
                raise ValueError(f"Soul archive escapes room dir: {raw_name!r}")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as rfh, out_path.open("wb") as wfh:
                shutil.copyfileobj(rfh, wfh)
            extracted += 1
    return {"app_id": app_id, "files_extracted": extracted, "room_dir": dest_room}


def room_goal_path(app_id, rooms_dir=None):
    """Return path to the tiny 3-line per-room project continuity note (current_goal.txt)."""
    return get_room_dir(app_id, rooms_dir=rooms_dir) / "current_goal.txt"


def load_room_goal(app_id, rooms_dir=None):
    """Read the per-room current_goal.txt continuity arc (empty string if unset)."""
    p = room_goal_path(app_id, rooms_dir=rooms_dir)
    if not p.is_file():
        return ""
    try:
        raw = p.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()][:3]
    return "\n".join(lines)[:360]


def save_room_goal(app_id, goal_text, rooms_dir=None):
    """Save a normalized 3-line (<=360 char) current_goal.txt continuity note for ``app_id``."""
    p = room_goal_path(app_id, rooms_dir=rooms_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [ln.strip() for ln in str(goal_text or "").splitlines() if ln.strip()][:3]
    cleaned = "\n".join(lines)[:360]
    p.write_text((cleaned + "\n") if cleaned else "", encoding="utf-8")
    return p
