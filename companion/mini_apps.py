"""Loader for modular companion mini-app manifests (rooms/<id>/mini_app.json or pack mini_app.json)."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from typing import Any, Dict, Optional

from .rooms import get_room_dir, sanitize_room_id

VALID_ACTION_KINDS = ("interaction", "prompt", "say", "mood", "open_dialog")

BUILTIN_MINI_APPS: Dict[str, Dict[str, Any]] = {
    "gimp": {
        "title": "Wilber · GIMP Lab",
        "description": "Quick non-destructive editing checks, practice drills, and sandbox spark.",
        "default_engine": "",
        "quick_actions": [
            {"id": "wilber_spark", "label": "Qbist Spark", "kind": "interaction", "payload": {"interaction_id": "wilber_qbist_spark"}},
            {"id": "gimp_mask_tip", "label": "Mask Checklist", "kind": "prompt", "payload": {"text": "Give me a quick 3-step non-destructive layer mask checklist for my current GIMP image."}},
            {"id": "gimp_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "gimp_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "gimp_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "krita": {
        "title": "Kiki · Painting Studio",
        "description": "Flip-canvas value checks, layer discipline, and painting practice.",
        "default_engine": "",
        "quick_actions": [
            {"id": "kiki_flip", "label": "Flip Check", "kind": "interaction", "payload": {"interaction_id": "kiki_canvas_flip"}},
            {"id": "kiki_value_crit", "label": "Value Critique", "kind": "prompt", "payload": {"text": "Remind me how to check grayscale values, tangents, and silhouette clarity in Krita right now."}},
            {"id": "kiki_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "kiki_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "kiki_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "inkscape": {
        "title": "Inkscape · Vector Bench",
        "description": "Clean Bezier paths, node hygiene, and SVG export checks.",
        "default_engine": "",
        "quick_actions": [
            {"id": "ink_nodes", "label": "Path Check", "kind": "interaction", "payload": {"interaction_id": "inkscape_node_check"}},
            {"id": "ink_export", "label": "SVG Hygiene", "kind": "prompt", "payload": {"text": "Give me a concise Inkscape checklist for cleaning redundant nodes, strokes, and viewBox before SVG export."}},
            {"id": "ink_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "ink_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "ink_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "audacity": {
        "title": "Audacity · Audio Desk",
        "description": "Noise reduction, EQ, headroom, and LUFS loudness checks.",
        "default_engine": "",
        "quick_actions": [
            {"id": "aud_lufs", "label": "LUFS Check", "kind": "interaction", "payload": {"interaction_id": "audacity_lufs_check"}},
            {"id": "aud_chain", "label": "FX Chain", "kind": "prompt", "payload": {"text": "Suggest a clean non-destructive voice mastering order in Audacity (HPF, noise reduction, compression, limiter, LUFS)."}},
            {"id": "aud_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "aud_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "aud_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "firefox": {
        "title": "Kit · Browser Perch",
        "description": "Tab hygiene, container tips, and incognito-aware browsing companion.",
        "default_engine": "",
        "quick_actions": [
            {"id": "kit_tabs", "label": "Tab Check", "kind": "interaction", "payload": {"interaction_id": "kit_tab_check"}},
            {"id": "kit_containers", "label": "Container Tip", "kind": "prompt", "payload": {"text": "Share one quick Firefox Multi-Account Containers or keyboard shortcut tip for staying organized."}},
            {"id": "kit_decor", "label": "Decor", "kind": "open_dialog", "payload": {"dialog": "decor"}},
            {"id": "kit_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "kit_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "cachyos": {
        "title": "CachyOS-tan · System Watch",
        "description": "Read-only Arch/CachyOS maintenance checks and safe diagnostics.",
        "default_engine": "",
        "quick_actions": [
            {"id": "cachy_pacman", "label": "Pacman Tip", "kind": "interaction", "payload": {"interaction_id": "cachy_chill_check"}},
            {"id": "cachy_health", "label": "Health Check", "kind": "prompt", "payload": {"text": "Check my system summary, failed services, and pending updates (read-only) and summarize briefly."}},
            {"id": "cachy_settings", "label": "Settings", "kind": "open_dialog", "payload": {"dialog": "settings"}},
            {"id": "cachy_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "kde_konqi": {
        "title": "Konqi · Plasma Studio",
        "description": "KDE Plasma theming, Kameleon snapshots, and color palette inspiration.",
        "default_engine": "",
        "quick_actions": [
            {"id": "konqi_spark", "label": "Theme Spark", "kind": "interaction", "payload": {"interaction_id": "kde_theme_spark"}},
            {"id": "konqi_status", "label": "Plasma Check", "kind": "prompt", "payload": {"text": "Summarize my current KDE Plasma theme state and suggest one tasteful tweak to try with Kameleon."}},
            {"id": "konqi_decor", "label": "Decor", "kind": "open_dialog", "payload": {"dialog": "decor"}},
            {"id": "konqi_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "kde_kori": {
        "title": "Kori · Palette Lab",
        "description": "Color harmony ideas and Kameleon snapshot hygiene.",
        "default_engine": "",
        "quick_actions": [
            {"id": "kori_spark", "label": "Theme Spark", "kind": "interaction", "payload": {"interaction_id": "kde_theme_spark"}},
            {"id": "kori_palette", "label": "Palette Idea", "kind": "prompt", "payload": {"text": "Pitch a crisp accent + surface palette idea for KDE Plasma that keeps contrast readable."}},
            {"id": "kori_decor", "label": "Decor", "kind": "open_dialog", "payload": {"dialog": "decor"}},
            {"id": "kori_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "kde_katie": {
        "title": "Katie · Shell Workshop",
        "description": "Desktop ergonomics, window rules, and Plasma theme balance.",
        "default_engine": "",
        "quick_actions": [
            {"id": "katie_spark", "label": "Theme Spark", "kind": "interaction", "payload": {"interaction_id": "kde_theme_spark"}},
            {"id": "katie_ergo", "label": "Desktop Tip", "kind": "prompt", "payload": {"text": "Share one practical KDE Plasma 6 tiling, shortcut, or window-rule tip to keep creative apps tidy."}},
            {"id": "katie_decor", "label": "Decor", "kind": "open_dialog", "payload": {"dialog": "decor"}},
            {"id": "katie_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "antigravity_tan": {
        "title": "Antigravity · Agent Deck",
        "description": "Context hygiene, plugin/model routing awareness, and quick hub access.",
        "default_engine": "",
        "quick_actions": [
            {"id": "agy_hygiene", "label": "Hygiene Nudge", "kind": "interaction", "payload": {"interaction_id": "agy_hygiene_nudge"}},
            {"id": "agy_routing", "label": "Model Advice", "kind": "prompt", "payload": {"text": "Briefly suggest which model tier to pick right now for fast edits vs heavy architecture vs quick Q&A."}},
            {"id": "agy_forge", "label": "Forge & Packs", "kind": "open_dialog", "payload": {"dialog": "forge"}},
            {"id": "agy_settings", "label": "Settings", "kind": "open_dialog", "payload": {"dialog": "settings"}},
        ],
    },
}


def _normalize_manifest(clean_id: str, raw: Dict[str, Any], source_path: str) -> Dict[str, Any]:
    actions = []
    for idx, act in enumerate(raw.get("quick_actions") or ()):
        if not isinstance(act, dict):
            continue
        kind = str(act.get("kind") or "").strip().lower()
        label = str(act.get("label") or "").strip()
        if kind not in VALID_ACTION_KINDS or not label:
            continue
        payload = deepcopy(act.get("payload")) if isinstance(act.get("payload"), dict) else {}
        actions.append(
            {
                "id": str(act.get("id") or f"action_{idx}").strip(),
                "label": label,
                "kind": kind,
                "payload": payload,
            }
        )

    return {
        "app_id": clean_id,
        "source_path": source_path,
        "title": str(raw.get("title") or clean_id.replace("_", " ").title()),
        "description": str(raw.get("description") or ""),
        "default_engine": str(raw.get("default_engine") or "").strip().lower(),
        "quick_actions": actions,
    }


def load_mini_app_manifest(app_id: str, pack_dir=None, rooms_dir=None) -> Optional[Dict[str, Any]]:
    """Load mini_app.json preferring room override -> pack manifest -> built-in default."""
    clean_id = sanitize_room_id(app_id)
    candidates = [get_room_dir(clean_id, rooms_dir=rooms_dir) / "mini_app.json"]
    if pack_dir:
        candidates.append(Path(pack_dir) / "mini_app.json")

    for path in candidates:
        if not path.is_file():
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(raw, dict):
            continue
        return _normalize_manifest(clean_id, raw, str(path))

    builtin = BUILTIN_MINI_APPS.get(clean_id)
    if builtin is not None:
        return _normalize_manifest(clean_id, builtin, f"builtin:{clean_id}")
    return None
