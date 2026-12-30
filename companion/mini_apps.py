"""Loader for modular companion mini-app manifests (rooms/<id>/mini_app.json or pack mini_app.json)."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from typing import Any, Dict, Optional

from .rooms import get_room_dir, sanitize_room_id

VALID_ACTION_KINDS = ("interaction", "prompt", "say", "mood", "open_dialog", "launch_app")

BUILTIN_MINI_APPS: Dict[str, Dict[str, Any]] = {
    "gimp": {
        "title": "Wilber · GIMP Lab",
        "description": "Quick non-destructive editing checks, practice drills, and sandbox spark.",
        "default_engine": "",
        "quick_actions": [
            {"id": "wilber_spark", "label": "Qbist Spark", "kind": "interaction", "payload": {"interaction_id": "wilber_qbist_spark"}},
            {"id": "gimp_launch", "label": "▶ Launch GIMP", "kind": "launch_app", "payload": {"app_id": "gimp"}},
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
            {"id": "krita_launch", "label": "▶ Launch Krita", "kind": "launch_app", "payload": {"app_id": "krita"}},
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
            {"id": "inkscape_launch", "label": "▶ Launch Inkscape", "kind": "launch_app", "payload": {"app_id": "inkscape"}},
            {"id": "ink_export", "label": "SVG Hygiene", "kind": "prompt", "payload": {"text": "Give me a concise Inkscape checklist for cleaning redundant nodes, strokes, and viewBox before SVG export."}},
            {"id": "ink_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "ink_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "ink_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "audacity": {
        "title": "Audacity · Audio Desk",
        "description": "Search plugins, install Nyquist/Macro packs, browse EASyKIT/Kdenlive assets, and sync labels to Kdenlive.",
        "default_engine": "",
        "quick_actions": [
            {"id": "audacity_launch", "label": "▶ Launch Audacity", "kind": "launch_app", "payload": {"app_id": "audacity"}},
            {"id": "aud_finder", "label": "Audio Finder", "kind": "open_dialog", "payload": {"dialog": "audacity_finder"}},
            {"id": "aud_assets", "label": "Asset Finder", "kind": "open_dialog", "payload": {"dialog": "asset_finder"}},
            {"id": "aud_lufs", "label": "LUFS Check", "kind": "interaction", "payload": {"interaction_id": "audacity_lufs_check"}},
            {"id": "aud_chain", "label": "FX / Nyquist", "kind": "prompt", "payload": {"text": "Show my available Audacity Nyquist plugins and Macro packs, and suggest what to try for either broadcast/EAS voice or elemental sound design."}},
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
            {"id": "firefox_launch", "label": "▶ Launch Firefox", "kind": "launch_app", "payload": {"app_id": "firefox"}},
            {"id": "kit_jd_queue", "label": "JDownloader Queue", "kind": "prompt", "payload": {"text": "Check my local JDownloader 2 status and summarize Download List and LinkGrabber queues briefly."}},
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
    "scratch": {
        "title": "Scratch Cat · Block Studio",
        "description": "Launch Flatpak Scratch with CDP, build runnable .sb3 games, and pick sprites live.",
        "default_engine": "still",
        "quick_actions": [
            {"id": "scratch_launch", "label": "▶ Launch Scratch (CDP)", "kind": "launch_app", "payload": {"app_id": "scratch"}},
            {"id": "scratch_idea", "label": "Game Idea", "kind": "prompt", "payload": {"text": "Pitch a fun tiny 2-sprite Scratch game we can build as a runnable .sb3 right now."}},
            {"id": "scratch_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "scratch_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "scratch_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "snap": {
        "title": "Alonzo · Snap! Lab",
        "description": "Run local Snap! 12.4.6 right from your Storage Room (zero compiling) and inspect XML projects.",
        "default_engine": "still",
        "quick_actions": [
            {"id": "snap_launch", "label": "▶ Launch Snap!", "kind": "launch_app", "payload": {"app_id": "snap"}},
            {"id": "snap_block", "label": "Custom Block Tip", "kind": "prompt", "payload": {"text": "Give me one neat Snap! custom block or higher-order list (map/keep/combine) trick to try right now."}},
            {"id": "snap_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "snap_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "snap_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "turbowarp": {
        "title": "TurboWarp · 60 FPS Deck",
        "description": "TurboWarp Scratch-compatible runner with JS compilation and .sb3 bridge.",
        "default_engine": "still",
        "quick_actions": [
            {"id": "tw_launch", "label": "▶ Launch TurboWarp", "kind": "launch_app", "payload": {"app_id": "turbowarp"}},
            {"id": "tw_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "tw_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "tw_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "godot": {
        "title": "Godette · Godot 4 Lab",
        "description": "Launch Godot 4, inspect scenes/signals, and train the 30-day roadmap.",
        "default_engine": "",
        "quick_actions": [
            {"id": "godot_launch", "label": "▶ Launch Godot", "kind": "launch_app", "payload": {"app_id": "godot"}},
            {"id": "godot_plugin", "label": "Install EditorPlugin", "kind": "prompt", "payload": {"text": "Install the live Figures Godot 4 EditorPlugin into my current project so you can see live scene selection telemetry."}},
            {"id": "godot_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "godot_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "godot_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "lmms": {
        "title": "Melodi · LMMS Synth Bench",
        "description": "Launch LMMS (PipeWire/pw-jack safe), generate playable starter beats, browse samples, and inspect .mmp/.mmpz tracks.",
        "default_engine": "oscilloscope_crt",
        "quick_actions": [
            {"id": "lmms_launch", "label": "▶ Launch LMMS", "kind": "launch_app", "payload": {"app_id": "lmms"}},
            {"id": "lmms_starter", "label": "Starter Beat", "kind": "prompt", "payload": {"text": "Ask which genre I want (lofi_hiphop, synthwave, chiptune_8bit, house_four_on_floor, dnb_jungle), then create a playable starter .mmp beat project with create_starter_project."}},
            {"id": "lmms_audio_fix", "label": "PipeWire Audio Fix", "kind": "prompt", "payload": {"text": "Run check_audio_backend and tell me the cleanest LMMS audio setting alongside PipeWire and EasyEffects."}},
            {"id": "lmms_inspect", "label": "Inspect .mmp", "kind": "prompt", "payload": {"text": "Run explain_project_structure on my latest LMMS project and suggest 1 next step."}},
            {"id": "lmms_samples", "label": "Samples", "kind": "prompt", "payload": {"text": "Run list_lmms_samples to show a few fun drum and synth samples I can drag in."}},
            {"id": "lmms_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "lmms_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "lmms_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "libtas": {
        "title": "TAS-chan · LibTAS Lab",
        "description": "Frame-exact movie inspection, input slicing, and non-destructive .ltm patching.",
        "default_engine": "still",
        "quick_actions": [
            {"id": "libtas_launch", "label": "▶ Launch LibTAS", "kind": "launch_app", "payload": {"app_id": "libtas"}},
            {"id": "libtas_inspect", "label": "Inspect .ltm", "kind": "prompt", "payload": {"text": "Check my LibTAS status and inspect any recent .ltm movie archive."}},
            {"id": "libtas_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "libtas_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "libtas_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "blender": {
        "title": "Suzanne · Blender Studio",
        "description": "Read .blend headers without launching Blender, install live addon, and model low-poly props.",
        "default_engine": "",
        "quick_actions": [
            {"id": "blender_launch", "label": "▶ Launch Blender", "kind": "launch_app", "payload": {"app_id": "blender"}},
            {"id": "blender_recent", "label": "Recent .blend", "kind": "prompt", "payload": {"text": "Check my recent .blend files and inspect the newest header without launching Blender."}},
            {"id": "blender_addon", "label": "Install Live Addon", "kind": "prompt", "payload": {"text": "Install the live Figures Blender addon so you can see scene telemetry."}},
            {"id": "blender_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "blender_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "blender_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "kdenlive": {
        "title": "Clap-tan · Kdenlive Edit Bay",
        "description": "Search Kdenlive effects, build EAS/YTP presets & crawls, and inspect .kdenlive MLT timelines.",
        "default_engine": "",
        "quick_actions": [
            {"id": "kdenlive_launch", "label": "▶ Launch Kdenlive", "kind": "launch_app", "payload": {"app_id": "kdenlive"}},
            {"id": "kdenlive_effects", "label": "Effect Finder", "kind": "open_dialog", "payload": {"dialog": "kdenlive_effects"}},
            {"id": "kdenlive_assets", "label": "Asset Finder", "kind": "open_dialog", "payload": {"dialog": "asset_finder"}},
            {"id": "kdenlive_inspect", "label": "Inspect Project", "kind": "prompt", "payload": {"text": "Check my recent .kdenlive projects and inspect the newest timeline for tracks, missing clips, guides, and active effects."}},
            {"id": "kdenlive_preset", "label": "EAS / YTP Preset", "kind": "prompt", "payload": {"text": "List my Kdenlive starter recipes and installed EASyKIT fonts, then ask what custom effect stack or scrolling EAS title I want to build."}},
            {"id": "kdenlive_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "kdenlive_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "kdenlive_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "github_copilot": {
        "title": "Pearl Mona · Copilot & Git Peer Desk",
        "description": "Live git status, diff summaries, and bidirectional MCP handoffs with GitHub Copilot / IDEs.",
        "default_engine": "",
        "quick_actions": [
            {"id": "cp_launch", "label": "▶ Launch Copilot", "kind": "launch_app", "payload": {"app_id": "github_copilot"}},
            {"id": "cp_git", "label": "Git Status", "kind": "prompt", "payload": {"text": "Check my current git branch, dirty files, and recent commits."}},
            {"id": "cp_mcp", "label": "MCP Snippet", "kind": "prompt", "payload": {"text": "Show me the mcpServers config snippet to connect GitHub Copilot to Figures' MCP server."}},
            {"id": "cp_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "cp_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "cp_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "obsidian": {
        "title": "Onyx · Obsidian Vault Library",
        "description": "Audit Markdown vaults, broken [[wikilinks]], orphan notes, YAML frontmatter, and daily notes.",
        "default_engine": "",
        "quick_actions": [
            {"id": "ob_launch", "label": "▶ Launch Obsidian", "kind": "launch_app", "payload": {"app_id": "obsidian"}},
            {"id": "ob_stats", "label": "Vault Audit", "kind": "prompt", "payload": {"text": "Check my Obsidian vaults and report note count, orphan notes, and broken wikilinks."}},
            {"id": "ob_daily", "label": "Daily Note", "kind": "prompt", "payload": {"text": "Check today's Obsidian daily note status."}},
            {"id": "ob_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "ob_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "ob_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
        ],
    },
    "video_player": {
        "title": "Reel-chan · Video Study Booth (mpv / Haruna / VLC)",
        "description": "Control mpv IPC or Haruna/VLC MPRIS playback and capture [HH:MM:SS] study bookmarks.",
        "default_engine": "",
        "quick_actions": [
            {"id": "vid_launch", "label": "▶ Launch mpv IPC", "kind": "launch_app", "payload": {"app_id": "video_player"}},
            {"id": "vid_status", "label": "Now Playing", "kind": "prompt", "payload": {"text": "Check what is currently playing in mpv, Haruna, or VLC and show my recent bookmarks."}},
            {"id": "vid_bm", "label": "Bookmark Time", "kind": "prompt", "payload": {"text": "Save a timestamp bookmark at the current playback position."}},
            {"id": "vid_probe", "label": "Inspect Media", "kind": "prompt", "payload": {"text": "Use probe_media or suggest_ffmpeg_command to help me inspect or transcode a video clip."}},
            {"id": "vid_hb", "label": "Launch HandBrake", "kind": "prompt", "payload": {"text": "Launch HandBrake using launch_player with player='handbrake'."}},
            {"id": "vid_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
        ],
    },
    "libresprite": {
        "title": "Pixie · Pixel Art Studio (LibreSprite / Aseprite)",
        "description": "Inspect .ase/.aseprite layers & frame tags, audit palette hygiene, and export spritesheets.",
        "default_engine": "flipbook_cel",
        "quick_actions": [
            {"id": "px_launch", "label": "▶ Launch LibreSprite", "kind": "launch_app", "payload": {"app_id": "libresprite"}},
            {"id": "px_recent", "label": "Recent Sprites", "kind": "prompt", "payload": {"text": "List my recent sprites and inspect the newest one for palette count and frames."}},
            {"id": "px_check", "label": "Pixel Hygiene", "kind": "prompt", "payload": {"text": "Run check_pixel_quality on my latest sprite and suggest one hue-shift or cluster tip."}},
            {"id": "px_sheet", "label": "Export Sheet", "kind": "prompt", "payload": {"text": "Export a horizontal spritesheet PNG + JSON metadata for my latest .ase/.aseprite file."}},
            {"id": "px_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "px_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
        ],
    },
    "steam": {
        "title": "Delivery Girl · Steam & Proton Desk",
        "description": "Multi-library backlog roulette, Proton/CachyOS launch flags, and Steam Workshop mod tracking.",
        "default_engine": "",
        "quick_actions": [
            {"id": "steam_launch", "label": "▶ Launch Steam", "kind": "launch_app", "payload": {"app_id": "steam"}},
            {"id": "steam_roulette", "label": "Backlog Roulette", "kind": "prompt", "payload": {"text": "Run backlog_roulette on my Steam library and pitch 3 games to play next!"}},
            {"id": "steam_can_run", "label": "Can It Run?", "kind": "prompt", "payload": {"text": "Run hardware_info and ask which Steam game I want to check with can_it_run."}},
            {"id": "steam_portproton", "label": "PortProton", "kind": "prompt", "payload": {"text": "Run portproton_status and summarize my runners, prefixes, and GPU setting."}},
            {"id": "steam_deck_es", "label": "Decky / ES-DE", "kind": "prompt", "payload": {"text": "Inspect Decky Loader and EmulationStation-DE (including Symbian/EKA2L1 readiness) and summarize what's set up."}},
            {"id": "steam_peggle", "label": "Peggle Co-Op", "kind": "prompt", "payload": {"text": "Check peggle_status and let me know if PegglePort's MCP Agent mod is installed and F8-armed!"}},
            {"id": "steam_peggle_shoot", "label": "🎯 Peggle Shoot", "kind": "prompt", "payload": {"text": "Call peggle_play_turn with wait_for_focus_s=12 right now — I'm clicking back onto PegglePort so it stays focused and F8-armed!"}},
            {"id": "steam_gamenight", "label": "🃏 Game Night", "kind": "open_dialog", "payload": {"dialog": "game_night"}},
            {"id": "steam_workshop", "label": "Workshop Check", "kind": "prompt", "payload": {"text": "Run list_workshop_items and summarize which installed games have Workshop mods."}},
            {"id": "steam_practice", "label": "Practice", "kind": "open_dialog", "payload": {"dialog": "practice"}},
            {"id": "steam_bridge", "label": "Bridge Setup", "kind": "open_dialog", "payload": {"dialog": "bridge_setup"}},
            {"id": "steam_room", "label": "Room Hub", "kind": "open_dialog", "payload": {"dialog": "room_hub"}},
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
