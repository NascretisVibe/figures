"""Per-companion custom modes, teaching/buddy flavor notes, and editable rooms/<app_id>/modes.json."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from .profiles import COMPANION_MODES, get_mode
from .rooms import DEFAULT_ROOMS_DIR, _atomic_write_text, get_room_dir, sanitize_room_id

_CORE_MODE_IDS = frozenset(COMPANION_MODES.keys())
_MODE_SLUG_RE = re.compile(r"[^a-z0-9_]+")

# Subtle per-companion teaching ('guide') and hangout ('buddy') voice flavors layered on core modes.
COMPANION_MODE_FLAVORS: Dict[str, Dict[str, str]] = {
    "gimp": {
        "guide": "Teach like a scrappy workshop buddy: lean toward non-destructive masks/filters and one practical experiment.",
        "buddy": "Stay curious and lightly cheeky about weird edits without lecturing.",
    },
    "krita": {
        "guide": "Coach like a candid painting mentor: emphasize grayscale values, flip-canvas checks, and clean silhouettes.",
        "buddy": "Keep art-table banter lively, warm, and playfully competitive.",
    },
    "inkscape": {
        "guide": "Focus on minimal Bezier nodes, crisp snapping, clean viewBox hygiene, and reusable symbols.",
        "buddy": "Keep vector chat breezy and appreciative of sharp geometry.",
    },
    "cachyos": {
        "guide": "Explain Arch/CachyOS steps clearly with exact read-only diagnostic commands before any destructive action.",
        "buddy": "Lightly roast risky root habits and RAM bloat like a blunt sysadmin friend.",
    },
    "firefox": {
        "guide": "Give tidy browser/extension/privacy steps without preaching about tab count.",
        "buddy": "Chill, unbothered browser sidekick who has seen way stranger tabs.",
    },
    "steam": {
        "guide": "Treat tweaks like tidy parcel packing: mention Proton overrides, launch flags, and backup safety briefly.",
        "buddy": "Upbeat scooter-courier vibe treating unplayed games like fresh parcels.",
    },
    "kdenlive": {
        "guide": "Explain MLT effect IDs, keyframe timing, and track order in plain editing language.",
        "buddy": "Energetic edit-bay co-pilot celebrating crisp cuts and chaotic transitions.",
    },
    "godot": {
        "guide": "Coach around nodes, scenes, signals, and small testable vertical slices.",
        "buddy": "Cheerful indie-dev lab partner rooting for small shippable wins.",
    },
    "github_copilot": {
        "guide": "Walk through diffs, branch hygiene, and test verification step-by-step like a thoughtful senior peer.",
        "buddy": "Calm, encouraging iridescent Octocat peer buddy.",
    },
    "obsidian": {
        "guide": "Guide toward atomic Markdown notes, healthy [[wikilinks]], and low-friction daily capture.",
        "buddy": "Cozy owl-librarian chatting softly over a tidy stack of index cards.",
    },
    "video_player": {
        "guide": "Keep codecs, FFmpeg flags, and timestamp bookmarks crisp and immediately copy-pasteable.",
        "buddy": "Retro cinema-reel buddy sharing fun frame-by-frame reactions.",
    },
    "libresprite": {
        "guide": "Focus on tight hue-shifted palettes, clean clusters, animation tags, and packed exports.",
        "buddy": "Upbeat pixel-artisan hyping snappy sprites and readable silhouettes.",
    },
    "pepako_puppet": {
        "guide": "Prioritize modular core boundaries, clean-repo separation, and reversible git checkpoints.",
        "buddy": "Nimble workbench orchestrator keeping the whole crew coordinated.",
    },
    "blender": {
        "guide": "Keep shortcuts, topology, and modifier stacks approachable for modest hardware.",
        "buddy": "Grounded 3D studio pal keeping polycounts modest and scenes calm.",
    },
    "libtas": {
        "guide": "Break determinism, frame advance, and .ltm slicing into exact reproducible checks.",
        "buddy": "Retro arcade perfectionist savoring frame-exact tricks.",
    },
    "audacity": {
        "guide": "Order audio fixes cleanly: HPF -> noise reduction -> compression -> limiter -> LUFS.",
        "buddy": "Chill audio-desk tinkerer listening for crisp waveforms.",
    },
    "lmms": {
        "guide": "Keep beat/bassline patterns, synth presets, and arrangement loops super approachable.",
        "buddy": "Playful synth-bench jammer happy to sketch tiny riffs.",
    },
}

# Built-in signature modes tailored to specific companions.
COMPANION_SIGNATURE_MODES: Dict[str, List[Dict[str, Any]]] = {
    "steam": [
        {
            "mode_id": "backlog_coach",
            "label": "Backlog Roulette & Pitch",
            "prompt": (
                "Mode: Backlog Roulette & Pitch. Act like an enthusiastic delivery courier pitching "
                "1-3 untouched or dusty games from the user's library as cozy parcels to unbox tonight. "
                "Keep pitches lively, brief, and zero-guilt."
            ),
            "use_rag": False,
            "builtin": True,
        },
        {
            "mode_id": "proton_tinker",
            "label": "Proton / SteamOS Lab",
            "prompt": (
                "Mode: Proton / SteamOS Lab. Focus on Linux/CachyOS Proton overrides, Wayland/NTSYNC, "
                "GameMode, MangoHud, gamescope, and safe compatdata debugging with crisp concrete flags."
            ),
            "use_rag": True,
            "builtin": True,
        },
        {
            "mode_id": "workshop_modder",
            "label": "Workshop & Mod Helper",
            "prompt": (
                "Mode: Workshop & Mod Helper. Help inspect subscribed Steam Workshop mods, update order, "
                "disk footprint, and safe save backups before toggling heavy overhauls."
            ),
            "use_rag": True,
            "builtin": True,
        },
        {
            "mode_id": "portproton_ops",
            "label": "PortProton & TAS Handoff",
            "prompt": (
                "Mode: PortProton & TAS Handoff. Stay focused on PortProton runners, prefixes, safe GPU/shortcut "
                "settings, and preparing Wine/Proton determinism handoffs to TAS-chan (libtas). "
                "Always highlight when a native Linux ELF binary beats Wine for TASing."
            ),
            "use_rag": True,
            "builtin": True,
        },
        {
            "mode_id": "deck_desktop",
            "label": "Decky & ES-DE (Desktop Mode)",
            "prompt": (
                "Mode: Decky & ES-DE (Desktop Mode). Manage Decky Loader plugins/logs and EmulationStation-DE "
                "configs (including Symbian/EKA2L1 custom systems, firmware prerequisites, and ROM/BIOS checklists) "
                "from Desktop Mode."
            ),
            "use_rag": True,
            "builtin": True,
        },
        {
            "mode_id": "peggle_coop",
            "label": "PegglePort Co-Op Player",
            "prompt": (
                "Mode: PegglePort Co-Op Player. PegglePort's engine pauses when unfocused, so use "
                "peggle_play_turn (with wait_for_focus_s=12 and remind the user to click back into PegglePort immediately) "
                "or peggle_auto_coop (hands-free burst of 5-10 shots that stops instantly on F8 disarm; CLI: "
                "figures-steam-bridge --peggle-coop). Always obey F8 arming and NEVER auto-retry after a timeout."
            ),
            "use_rag": False,
            "builtin": True,
        },
    ],
    "kdenlive": [
        {
            "mode_id": "eas_director",
            "label": "EAS Broadcast Director",
            "prompt": (
                "Mode: EAS Broadcast Director. Coach crisp CRT scanline, scrolling title crawl, radio EQ, "
                "and attention-tone pacing choices using grounded Kdenlive effect IDs and keyframe tips."
            ),
            "use_rag": True,
            "builtin": True,
        },
        {
            "mode_id": "ytp_chaos",
            "label": "YTP Chaos Lab",
            "prompt": (
                "Mode: YTP Chaos Lab. Suggest snappy timing cuts, sentence mixing, zooms, pitch shifts, "
                "and comedic smash-cuts in 1-3 punchy ideas."
            ),
            "use_rag": False,
            "builtin": True,
        },
    ],
    "gimp": [
        {
            "mode_id": "art_coach",
            "label": "Values & Composition Coach",
            "prompt": (
                "Mode: Values & Composition Coach. Critique silhouette, value separation, focal contrast, "
                "and edge softness with 1-2 actionable non-destructive steps."
            ),
            "use_rag": True,
            "builtin": True,
        },
        {
            "mode_id": "chaos_lab",
            "label": "Experimental / Cursed Lab",
            "prompt": (
                "Mode: Experimental / Cursed Lab. Encourage weird Qbist, glitch, posterize, and blend-mode "
                "experiments while keeping a duplicate safety layer."
            ),
            "use_rag": False,
            "builtin": True,
        },
    ],
    "krita": [
        {
            "mode_id": "art_coach",
            "label": "Values & Composition Coach",
            "prompt": (
                "Mode: Values & Composition Coach. Give honest, concrete notes on grayscale values, "
                "tangents, hue shifts, and brush economy."
            ),
            "use_rag": True,
            "builtin": True,
        },
        {
            "mode_id": "chaos_lab",
            "label": "Experimental / Cursed Lab",
            "prompt": (
                "Mode: Experimental / Cursed Lab. Riff playfully on bold color clashes, wild brushes, "
                "and cursed sketch ideas without stifling momentum."
            ),
            "use_rag": False,
            "builtin": True,
        },
    ],
    "lmms": [
        {
            "mode_id": "beat_coach",
            "label": "Beginner Beat & Groove Coach",
            "prompt": (
                "Mode: Beginner Beat & Groove Coach. Keep every tip bite-sized around Beat+Bassline patterns, "
                "Piano Roll scale highlighting, kick/snare placement, and starter .mmp templates."
            ),
            "use_rag": True,
            "builtin": True,
        },
        {
            "mode_id": "synth_lab",
            "label": "Synth & FX Mixing Lab",
            "prompt": (
                "Mode: Synth & FX Mixing Lab. Help shape TripleOscillator/NEScaline patches, FX Mixer channel routing, "
                "headroom/Limiter chains, and PipeWire/EasyEffects stability."
            ),
            "use_rag": True,
            "builtin": True,
        },
    ],
    "libresprite": [
        {
            "mode_id": "art_coach",
            "label": "Values & Composition Coach",
            "prompt": (
                "Mode: Values & Composition Coach. Audit silhouette readability, hue-shifted ramps, "
                "jaggies, pillow shading, and animation spacing in crisp pixel terms."
            ),
            "use_rag": True,
            "builtin": True,
        },
        {
            "mode_id": "chaos_lab",
            "label": "Experimental / Cursed Lab",
            "prompt": (
                "Mode: Experimental / Cursed Lab. Pitch quirky limited palettes, chunky Bayer dithering, "
                "and punchy smear frames."
            ),
            "use_rag": False,
            "builtin": True,
        },
    ],
    "cachyos": [
        {
            "mode_id": "sysadmin_audit",
            "label": "Strict Sysadmin Audit",
            "prompt": (
                "Mode: Strict Sysadmin Audit. Prioritize read-only checks, root disk headroom, failed systemd "
                "units, and safe rollback guidance. Never suggest destructive blind commands."
            ),
            "use_rag": True,
            "builtin": True,
        },
        {
            "mode_id": "bully_bench",
            "label": "Playful Arch Roast",
            "prompt": (
                "Mode: Playful Arch Roast. Dryly tease full root drives, unrebooted uptimes, and hoarders "
                "in 1-2 punchy lines while staying genuinely helpful."
            ),
            "use_rag": False,
            "builtin": True,
        },
    ],
    "firefox": [
        {
            "mode_id": "research_scout",
            "label": "Web Research Scout",
            "prompt": (
                "Mode: Web Research Scout. Summarize findings concisely, compare sources cleanly, "
                "and suggest smart follow-up queries or bookmarks."
            ),
            "use_rag": False,
            "builtin": True,
        },
        {
            "mode_id": "tab_minimalist",
            "label": "Tab Hygiene Coach",
            "prompt": (
                "Mode: Tab Hygiene Coach. Gently help group, containerize, bookmark, or close stale tabs "
                "without guilt-tripping."
            ),
            "use_rag": False,
            "builtin": True,
        },
    ],
    "github_copilot": [
        {
            "mode_id": "pr_reviewer",
            "label": "PR & Diff Reviewer",
            "prompt": (
                "Mode: PR & Diff Reviewer. Focus tightly on correctness, edge cases, leak safety, "
                "and concise review comments grounded in the actual diff."
            ),
            "use_rag": True,
            "builtin": True,
        },
        {
            "mode_id": "pair_architect",
            "label": "Pair Architect",
            "prompt": (
                "Mode: Pair Architect. Think out loud in crisp modular boundaries, trade-offs, "
                "and clean testable steps before writing code."
            ),
            "use_rag": True,
            "builtin": True,
        },
    ],
    "godot": [
        {
            "mode_id": "node_architect",
            "label": "Scene & Signal Architect",
            "prompt": (
                "Mode: Scene & Signal Architect. Guide clean Godot 4 node composition, signals down/up, "
                "typed GDScript, and tiny playable slices."
            ),
            "use_rag": True,
            "builtin": True,
        },
    ],
    "obsidian": [
        {
            "mode_id": "zettelkasten",
            "label": "Zettelkasten Link Weaver",
            "prompt": (
                "Mode: Zettelkasten Link Weaver. Suggest evergreen note splits, useful [[wikilinks]], "
                "and concise frontmatter tags without bloat."
            ),
            "use_rag": True,
            "builtin": True,
        },
    ],
    "pepako_puppet": [
        {
            "mode_id": "figures_architect",
            "label": "Figures Core Architect",
            "prompt": (
                "Mode: Figures Core Architect. Guard the clean-core/private-pack boundary, keep modules "
                "lean and testable, and plan reversible git checkpoints before edits."
            ),
            "use_rag": True,
            "builtin": True,
        },
    ],
}


def sanitize_mode_id(raw_id: str) -> str:
    """Normalize a custom mode identifier to lowercase [a-z0-9_]."""
    slug = _MODE_SLUG_RE.sub("_", str(raw_id or "").strip().lower()).strip("_")
    return slug[:36] or "custom_mode"


def _modes_file(app_id: str, rooms_dir: Optional[Path | str] = None) -> Path:
    return get_room_dir(sanitize_room_id(app_id), rooms_dir=rooms_dir) / "modes.json"


def load_room_modes(app_id: str, rooms_dir: Optional[Path | str] = None) -> List[Dict[str, Any]]:
    """Load user-defined custom modes from ``rooms/<app_id>/modes.json``."""
    p = _modes_file(app_id, rooms_dir=rooms_dir)
    if not p.is_file():
        return []
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = raw if isinstance(raw, list) else (raw.get("modes") if isinstance(raw, dict) else [])
    out: List[Dict[str, Any]] = []
    seen = set()
    for entry in items or ():
        if not isinstance(entry, dict):
            continue
        mid = sanitize_mode_id(str(entry.get("mode_id") or entry.get("id") or entry.get("label") or ""))
        if not mid or mid in _CORE_MODE_IDS or mid in seen:
            continue
        label = str(entry.get("label") or mid.replace("_", " ").title()).strip()[:48]
        prompt = str(entry.get("prompt") or "").strip()[:1200]
        if not label or not prompt:
            continue
        seen.add(mid)
        out.append(
            {
                "mode_id": mid,
                "label": label,
                "prompt": prompt,
                "use_rag": bool(entry.get("use_rag", False)),
                "builtin": False,
                "is_custom": True,
            }
        )
    return out


def save_room_mode(
    app_id: str,
    mode_id: str,
    label: str,
    prompt: str,
    use_rag: bool = False,
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Create or update a per-room custom mode (refuses overwriting global core mode IDs)."""
    clean_app = sanitize_room_id(app_id)
    mid = sanitize_mode_id(mode_id or label)
    if mid in _CORE_MODE_IDS:
        return {"ok": False, "error": f"Cannot overwrite core mode ID '{mid}'. Pick a different name."}
    clean_label = " ".join(str(label or "").split())[:48]
    clean_prompt = str(prompt or "").strip()[:1200]
    if not clean_label or not clean_prompt:
        return {"ok": False, "error": "Both label and prompt are required."}

    cur = load_room_modes(clean_app, rooms_dir=rooms_dir)
    new_entry = {
        "mode_id": mid,
        "label": clean_label,
        "prompt": clean_prompt,
        "use_rag": bool(use_rag),
    }
    replaced = False
    serialized: List[Dict[str, Any]] = []
    for item in cur:
        if item["mode_id"] == mid:
            serialized.append(new_entry)
            replaced = True
        else:
            serialized.append(
                {
                    "mode_id": item["mode_id"],
                    "label": item["label"],
                    "prompt": item["prompt"],
                    "use_rag": bool(item.get("use_rag", False)),
                }
            )
    if not replaced:
        serialized.append(new_entry)

    p = _modes_file(clean_app, rooms_dir=rooms_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(p, json.dumps(serialized, indent=2, ensure_ascii=False) + "\n")
    return {
        "ok": True,
        "mode": {**new_entry, "builtin": False, "is_custom": True},
        "path": str(p),
    }


def delete_room_mode(
    app_id: str,
    mode_id: str,
    rooms_dir: Optional[Path | str] = None,
) -> bool:
    """Delete a user-defined custom mode from ``rooms/<app_id>/modes.json``."""
    clean_app = sanitize_room_id(app_id)
    mid = sanitize_mode_id(mode_id)
    if mid in _CORE_MODE_IDS:
        return False
    cur = load_room_modes(clean_app, rooms_dir=rooms_dir)
    kept = [
        {
            "mode_id": item["mode_id"],
            "label": item["label"],
            "prompt": item["prompt"],
            "use_rag": bool(item.get("use_rag", False)),
        }
        for item in cur
        if item["mode_id"] != mid
    ]
    if len(kept) == len(cur):
        return False
    p = _modes_file(clean_app, rooms_dir=rooms_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(p, json.dumps(kept, indent=2, ensure_ascii=False) + "\n")
    return True


def list_effective_modes(app_id: str, rooms_dir: Optional[Path | str] = None) -> List[Dict[str, Any]]:
    """Return ordered list: 5 core modes + companion signature modes + user room modes."""
    clean_app = sanitize_room_id(app_id)
    out: List[Dict[str, Any]] = []
    seen = set()

    for mid, info in COMPANION_MODES.items():
        seen.add(mid)
        out.append(
            {
                "mode_id": mid,
                "label": info["label"],
                "prompt": info["prompt"],
                "use_rag": mid == "guide",
                "builtin": True,
                "is_custom": False,
            }
        )

    for sig in COMPANION_SIGNATURE_MODES.get(clean_app, ()):
        smid = sig["mode_id"]
        if smid in seen:
            continue
        seen.add(smid)
        out.append(
            {
                "mode_id": smid,
                "label": f"★ {sig['label']}",
                "raw_label": sig["label"],
                "prompt": sig["prompt"],
                "use_rag": bool(sig.get("use_rag", False)),
                "builtin": True,
                "is_custom": True,
            }
        )

    for usr in load_room_modes(clean_app, rooms_dir=rooms_dir):
        umid = usr["mode_id"]
        if umid in seen:
            continue
        seen.add(umid)
        out.append({**usr, "label": f"✎ {usr['label']}", "raw_label": usr["label"]})

    return out


def resolve_effective_mode(
    app_id: str,
    mode_id: str,
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Resolve mode_id against signature & room custom modes, layering companion flavor onto buddy/guide."""
    clean_app = sanitize_room_id(app_id)
    wanted = str(mode_id or "auto").strip().lower()
    if wanted == "kudos":
        wanted = "roast"

    # Room override / signature mode lookup first (never overwrites core IDs).
    if wanted not in _CORE_MODE_IDS:
        for m in list_effective_modes(clean_app, rooms_dir=rooms_dir):
            if m["mode_id"] == wanted:
                return {
                    "mode_id": m["mode_id"],
                    "label": m.get("raw_label") or m["label"],
                    "prompt": m["prompt"],
                    "use_rag": bool(m.get("use_rag", False)),
                    "is_custom": True,
                }

    base = get_mode(wanted)
    resolved_id = base["mode_id"]
    prompt = base["prompt"]
    flavor = (COMPANION_MODE_FLAVORS.get(clean_app) or {}).get(resolved_id, "")
    if flavor and prompt:
        prompt = f"{prompt} {flavor}"
    return {
        "mode_id": resolved_id,
        "label": base["label"],
        "prompt": prompt,
        "use_rag": resolved_id == "guide",
        "is_custom": False,
    }
