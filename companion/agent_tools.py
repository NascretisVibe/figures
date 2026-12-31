"""Guarded local file and shell agent tools for Kami and read-only CachyOS-tan."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shlex
import subprocess
from typing import Any, Dict, List, Optional
import urllib.request

from .bridge_setup import (
    _resolve_ipc_port,
    check_bridge_action_allowed,
    dispatch_bridge_action,
    get_bridge_access_level,
    run_bridge_sync_once,
)
from .rooms import DEFAULT_ROOMS_DIR, get_room_dir, load_room_privacy, sanitize_room_id
from .storage_room import (
    discover_mounted_drives,
    ensure_storage_room,
    get_extra_storage_dirs,
    get_storage_root,
    is_full_access_enabled,
    read_system_map_markdown,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

_SKIP_DIR_NAMES = frozenset({".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"})
_FORBIDDEN_NAMES = frozenset(
    {
        "config.json",
        ".env",
        "id_rsa",
        "id_ed25519",
        "logins.json",
        "key4.db",
        "cookies.sqlite",
    }
)
_FORBIDDEN_HOME_PARTS = (".ssh", ".secrets", ".gnupg", ".aws", ".netrc")

_READONLY_CMD_HEADS = frozenset(
    {
        "df",
        "free",
        "uname",
        "lsblk",
        "uptime",
        "ps",
        "sensors",
        "fastfetch",
        "ip",
        "whoami",
        "hostname",
        "lsb_release",
        "lscpu",
    }
)
_SHELL_DANGER_PATTERNS = (
    r"\bsudo\b",
    r"\bsu\s+-",
    r"\brm\s+-[a-z]*r[a-z]*f[a-z]*\s+/",
    r"\brm\s+-[a-z]*f[a-z]*r[a-z]*\s+/",
    r"\bmkfs\b",
    r"\bdd\s+.*\bof=/dev/",
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bpoweroff\b",
    r"config\.json",
    r"\.ssh\b",
    r"\.secrets\b",
    r"\bgit\s+reset\s+--hard\b",
)


def _is_under(path: Path, root: Path) -> bool:
    p_res = path.resolve()
    r_res = root.resolve()
    return p_res == r_res or str(p_res).startswith(str(r_res) + "/")


def _is_forbidden_path(target: Path, privacy: Optional[Dict[str, Any]] = None) -> Optional[str]:
    res = target.resolve()
    if res.name in _FORBIDDEN_NAMES:
        return f"Access blocked for sensitive file: {res.name}"
    parts = res.parts
    if ".git" in parts:
        return "Access blocked inside .git/."
    if "voices" in parts and "assets" in parts:
        idx = parts.index("assets")
        if idx + 1 < len(parts) and parts[idx + 1] == "voices":
            return "Access blocked inside gitignored assets/voices/."
    if "/etc/shadow" == str(res) or str(res).startswith("/etc/shadow"):
        return "Access blocked for /etc/shadow."
    home = Path.home().resolve()
    if _is_under(res, home):
        rel_parts = res.relative_to(home).parts
        if rel_parts and rel_parts[0] in _FORBIDDEN_HOME_PARTS:
            return f"Access blocked inside ~/{rel_parts[0]}/."
    for blk in (privacy or {}).get("blocked_paths") or ():
        blk_s = str(blk or "").strip()
        if not blk_s:
            continue
        try:
            if _is_under(res, Path(blk_s).expanduser()):
                return f"Access blocked by room privacy.json: {blk_s}"
        except Exception:
            continue
    return None


def _safe_load_config() -> Dict[str, Any]:
    try:
        from ai_lab.config import load_config

        return load_config()
    except Exception:
        return {}


def _matches_allowed_path(target: Path, allowed_entry: str) -> bool:
    a_s = str(allowed_entry or "").strip()
    if not a_s:
        return False
    try:
        allowed_res = Path(a_s).expanduser().resolve()
    except Exception:
        return False
    return target == allowed_res or _is_under(target, allowed_res)


def _resolve_safe_path(
    raw_path: str,
    app_id: str,
    repo_root: Optional[Path] = None,
    rooms_dir: Optional[Path] = None,
    write: bool = False,
    config: Optional[Dict[str, Any]] = None,
) -> tuple[Optional[Path], Optional[str]]:
    clean_app = sanitize_room_id(app_id)
    r_root = Path(repo_root).resolve() if repo_root is not None else REPO_ROOT.resolve()
    rm_root = Path(rooms_dir).resolve() if rooms_dir is not None else DEFAULT_ROOMS_DIR.resolve()
    cfg = config if isinstance(config, dict) else _safe_load_config()
    st_root = get_storage_root(config=cfg).resolve()
    if not str(raw_path or "").strip():
        raw_path = "."
    cand = Path(str(raw_path)).expanduser()
    target = cand.resolve() if cand.is_absolute() else (r_root / cand).resolve()

    priv: Dict[str, Any] = {}
    if get_room_dir(clean_app, rooms_dir=rm_root).is_dir():
        try:
            priv = load_room_privacy(clean_app, rooms_dir=rm_root)
        except Exception:
            priv = {}

    forb = _is_forbidden_path(target, priv)
    if forb:
        return None, forb

    full_access = is_full_access_enabled(config=cfg, room_privacy=priv)
    in_allowed_extra = any(_matches_allowed_path(target, entry) for entry in (priv.get("allowed_paths") or ()))
    extra_storage_roots = get_extra_storage_dirs(config=cfg)
    in_extra_storage = any(_is_under(target, er) for er in extra_storage_roots)

    if clean_app == "cachyos":
        if write:
            return None, "cachyos has read-only diagnostic tool access (no file writes)."
        if (
            full_access
            or in_allowed_extra
            or in_extra_storage
            or _is_under(target, r_root)
            or _is_under(target, rm_root)
            or _is_under(target, st_root)
            or str(target).startswith("/proc/")
        ):
            return target, None
        return None, f"Path outside allowed read-only roots: {target}"

    if (
        full_access
        or in_allowed_extra
        or in_extra_storage
        or _is_under(target, r_root)
        or _is_under(target, rm_root)
        or _is_under(target, st_root)
    ):
        return target, None
    return None, f"Path outside allowed roots ({r_root}, {rm_root}, {st_root}): {target}"


def _check_shell_command(command: str, app_id: str) -> Optional[str]:
    cmd = str(command or "").strip()
    if not cmd:
        return "Empty shell command."
    if re.search(r"\bgit\s+push\b", cmd, flags=re.IGNORECASE):
        return "Blocked: git push requires explicit human confirmation outside autonomous tool calls."
    for pat in _SHELL_DANGER_PATTERNS:
        if re.search(pat, cmd, flags=re.IGNORECASE):
            return f"Blocked by shell safety rule: {pat}"

    clean_app = sanitize_room_id(app_id)
    if clean_app == "cachyos":
        # Strictly allowlisted read-only system diagnostics (no pipes/redirects/command chaining)
        if any(tok in cmd for tok in (";", "&&", "||", "|", ">", "<", "`", "$(")):
            return "cachyos read-only shell allows single diagnostic commands without chaining/redirects."
        try:
            parts = shlex.split(cmd)
        except ValueError as exc:
            return f"Invalid shell command syntax: {exc}"
        if not parts:
            return "Empty shell command."
        head = Path(parts[0]).name
        if head in _READONLY_CMD_HEADS:
            return None
        if head in ("pacman", "paru") and len(parts) >= 2 and parts[1].startswith("-Q"):
            return None
        if head == "systemctl" and len(parts) >= 2 and parts[1] in ("status", "is-active", "list-units", "--failed"):
            return None
        if head == "journalctl":
            return None
        if head == "cat" and len(parts) == 2 and parts[1].startswith("/proc/"):
            return None
        return f"Command '{head}' is not in cachyos read-only diagnostic allowlist."
    return None


def _clip(text: str, max_chars: int = 6000) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n... [truncated, {len(text)} total chars]"


_BRIDGE_ACTION_TIERS: Dict[str, Dict[str, str]] = {
    "krita": {
        "get_document_tree": "read_only",
        "inspect_recent_kra": "read_only",
        "capture_canvas_snapshot": "assisted",
        "set_active_layer": "assisted",
        "toggle_layer_visibility": "assisted",
        "set_layer_opacity": "assisted",
        "add_paint_layer": "assisted",
        "rename_layer": "user_mode",
        "set_layer_blending_mode": "user_mode",
        "duplicate_layer": "user_mode",
        "save_copy": "user_mode",
        "run_krita_action": "user_mode",
    },
    "inkscape": {
        "inspect_svg": "read_only",
        "list_layers": "read_only",
        "render_preview_png": "assisted",
        "compose_svg": "assisted",
        "open_in_inkscape": "assisted",
        "export_png": "assisted",
        "toggle_layer_visibility": "user_mode",
        "rename_layer": "user_mode",
        "update_text_node": "user_mode",
        "run_inkscape_actions": "user_mode",
    },
    "audacity": {
        "get_tracks": "read_only",
        "get_labels": "read_only",
        "get_clips": "read_only",
        "get_boxes": "read_only",
        "search_plugins": "read_only",
        "describe_plugin": "read_only",
        "list_nyquist_plugins": "read_only",
        "list_macro_packs": "read_only",
        "analyze_wav": "read_only",
        "search_assets": "read_only",
        "play": "assisted",
        "pause": "assisted",
        "stop": "assisted",
        "select_all": "assisted",
        "select_time": "assisted",
        "zoom_fit": "assisted",
        "add_label": "assisted",
        "mute_track": "assisted",
        "solo_track": "assisted",
        "install_nyquist_plugin": "assisted",
        "install_nyquist_pack": "assisted",
        "create_macro": "assisted",
        "install_macro_pack": "assisted",
        "mark_diagnostic_labels": "assisted",
        "import_audio": "assisted",
        "labels_to_kdenlive_guides": "assisted",
        "record_start": "user_mode",
        "normalize": "user_mode",
        "amplify": "user_mode",
        "fade_in": "user_mode",
        "fade_out": "user_mode",
        "export_audio": "user_mode",
        "raw_command": "user_mode",
    },
    "cachyos": {
        "telemetry": "read_only",
        "propose_os_plan": "assisted",
    },
    "lmms": {
        "inspect_project": "read_only",
        "list_tracks": "read_only",
        "check_audio_backend": "read_only",
        "list_lmms_samples": "read_only",
        "explain_project_structure": "read_only",
        "render_wav": "assisted",
        "launch_lmms": "assisted",
        "create_starter_project": "assisted",
        "set_bpm": "user_mode",
        "toggle_track_mute": "user_mode",
    },
    "godot": {
        "inspect_project": "read_only",
        "inspect_scene": "read_only",
        "list_scripts": "read_only",
        "check_gdscript": "assisted",
        "install_editor_plugin": "assisted",
    },
    "snap": {
        "inspect_project": "read_only",
        "list_sprites_and_blocks": "read_only",
    },
    "scratch": {
        "inspect_project": "read_only",
        "list_sprites_and_blocks": "read_only",
        "cdp_status": "read_only",
        "capture_stage": "read_only",
        "launch_scratch_cdp": "assisted",
        "click_green_flag": "assisted",
        "click_stop": "assisted",
        "select_sprite": "assisted",
        "pick_library_sprite": "assisted",
        "build_sb3": "user_mode",
        "add_sprite_to_sb3": "user_mode",
        "load_sb3_live": "user_mode",
    },
    "kde": {
        "sync_now": "read_only",
    },
    "libtas": {
        "status": "read_only",
        "list_movies": "read_only",
        "inspect_ltm": "read_only",
        "slice_inputs": "read_only",
        "create_starter_ltm": "assisted",
        "patch_ltm": "assisted",
        "launch_libtas": "assisted",
    },
    "blender": {
        "status": "read_only",
        "recent_blends": "read_only",
        "inspect_blend": "read_only",
        "install_addon": "assisted",
        "launch_blender": "assisted",
    },
    "kdenlive": {
        "status": "read_only",
        "recent_projects": "read_only",
        "inspect_project": "read_only",
        "search_effects": "read_only",
        "describe_effect": "read_only",
        "list_effect_categories": "read_only",
        "list_starter_recipes": "read_only",
        "list_recipe_packs": "read_only",
        "list_eas_fonts": "read_only",
        "search_assets": "read_only",
        "create_effect_group": "assisted",
        "install_recipe_pack": "assisted",
        "create_title_clip": "assisted",
        "add_guides_copy": "assisted",
        "import_audacity_labels": "assisted",
        "launch_kdenlive": "assisted",
    },
    "github_copilot": {
        "status": "read_only",
        "git_status": "read_only",
        "recent_commits": "read_only",
        "diff_summary": "read_only",
        "list_workspace_repos": "read_only",
        "mcp_config_snippet": "read_only",
        "gh_repo_info": "read_only",
        "gh_list_repos": "read_only",
        "gh_list_issues": "read_only",
        "gh_list_prs": "read_only",
        "gh_pr_diff": "read_only",
        "gh_workflow_runs": "read_only",
        "gh_notifications": "read_only",
        "list_projects": "read_only",
        "resolve_project": "read_only",
        "list_peer_tasks": "read_only",
        "send_peer_handoff": "assisted",
        "launch_copilot": "assisted",
        "gh_create_issue": "assisted",
        "gh_comment_issue": "assisted",
        "register_project": "assisted",
        "delegate_peer_task": "assisted",
        "claim_peer_task": "assisted",
        "complete_peer_task": "assisted",
        "wake_antigravity": "assisted",
    },
    "obsidian": {
        "status": "read_only",
        "list_vaults": "read_only",
        "vault_stats": "read_only",
        "search_notes": "read_only",
        "read_note": "read_only",
        "daily_note_status": "read_only",
        "append_daily_note": "assisted",
        "launch_obsidian": "assisted",
    },
    "video_player": {
        "status": "read_only",
        "player_status": "read_only",
        "list_bookmarks": "read_only",
        "probe_media": "read_only",
        "suggest_ffmpeg_command": "read_only",
        "add_timestamp_bookmark": "assisted",
        "control_playback": "assisted",
        "launch_player": "assisted",
    },
    "libresprite": {
        "status": "read_only",
        "list_recent_sprites": "read_only",
        "inspect_sprite": "read_only",
        "check_pixel_quality": "read_only",
        "export_spritesheet": "assisted",
        "launch_libresprite": "assisted",
    },
    "steam": {
        "status": "read_only",
        "list_libraries": "read_only",
        "list_installed_games": "read_only",
        "inspect_game": "read_only",
        "list_proton_tools": "read_only",
        "list_workshop_items": "read_only",
        "backlog_roulette": "read_only",
        "suggest_launch_options": "read_only",
        "search_store": "read_only",
        "can_it_run": "read_only",
        "hardware_info": "read_only",
        "watch_activity": "read_only",
        "portproton_status": "read_only",
        "inspect_decky": "read_only",
        "inspect_emulationstation": "read_only",
        "es_custom_system_snippet": "read_only",
        "peggle_status": "read_only",
        "peggle_observe": "read_only",
        "launch_steam": "assisted",
        "portproton_set_option": "assisted",
        "launch_portproton": "assisted",
        "handoff_proton_to_libtas": "assisted",
        "write_es_custom_system": "assisted",
        "peggle_install_mod": "assisted",
        "peggle_aim": "assisted",
        "peggle_fire": "assisted",
        "peggle_flippers": "assisted",
        "peggle_play_turn": "assisted",
        "peggle_auto_coop": "assisted",
    },
}


def _build_app_bridge_tool_declaration(clean_app: str) -> Optional[Dict[str, Any]]:
    tier_map = _bridge_tier_map(clean_app)
    if not tier_map:
        return None
    ro = [k for k, v in tier_map.items() if v == "read_only"]
    asst = [k for k, v in tier_map.items() if v == "assisted"]
    usr = [k for k, v in tier_map.items() if v == "user_mode"]
    desc_parts = [f"Interact with the {clean_app} desktop bridge (gated by per-companion Bridge Access Level)."]
    if ro:
        desc_parts.append(f"read_only: {', '.join(ro)}.")
    if asst:
        desc_parts.append(f"assisted: {', '.join(asst)}.")
    if usr:
        desc_parts.append(f"user_mode: {', '.join(usr)}.")
    if clean_app == "cachyos":
        desc_parts.append(
            "propose_os_plan NEVER runs commands silently; it shows a visible terminal confirmation dialog to the user."
        )
    if clean_app == "kdenlive":
        desc_parts.append(
            "Use search_effects/describe_effect to look up real installed effect IDs, categories, and keyframeable sliders instead of guessing. "
            "Whenever calling create_effect_group or create_title_clip, explain each effect, slider, and keyframe in plain language so the user learns how to tweak it in Kdenlive."
        )
    if clean_app == "audacity":
        desc_parts.append(
            "Use search_plugins/describe_plugin to look up real installed Audacity effects, generators, analyzers, and macros instead of guessing. "
            "Whenever creating Macros or installing Nyquist plugins, explain every step/slider clearly and remind the user to keep a Limiter (-1 to -2 dB) at the end for ear safety."
        )
    if clean_app == "steam":
        desc_parts.append(
            "Stay focused on the user's active mode (Steam/Can-It-Run vs PortProton/TAS-chan handoff vs Decky/ES-DE Desktop Mode vs PegglePort Co-Op). "
            "Because PegglePort's C++ engine pauses whenever unfocused, prefer peggle_play_turn (wait_for_focus_s=12) so the user can click back onto PegglePort, "
            "or peggle_auto_coop (bounded 5-10 shots while PegglePort stays focused, stopping instantly on F8 disarm). "
            "NEVER auto-retry peggle_fire after a timeout."
        )
    return {
        "name": "app_bridge_action",
        "description": " ".join(desc_parts),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "Bridge action name for this companion."},
                "params": {"type": "OBJECT", "description": "Optional action arguments dict."},
                "wait_s": {"type": "NUMBER", "description": "Timeout in seconds for live IPC wait (default 8.0)."},
            },
            "required": ["action"],
        },
    }


def _bridge_tier_map(app_id: str) -> Optional[Dict[str, str]]:
    clean = sanitize_room_id(app_id)
    if clean.startswith("kde_"):
        return _BRIDGE_ACTION_TIERS["kde"]
    if clean == "turbowarp":
        return _BRIDGE_ACTION_TIERS["scratch"]
    return _BRIDGE_ACTION_TIERS.get(clean)


def _bridge_allowed_roots(
    app_id: str,
    rooms_dir: Optional[Path] = None,
    config: Optional[Dict[str, Any]] = None,
) -> List[Path]:
    clean = sanitize_room_id(app_id)
    rm_root = Path(rooms_dir).resolve() if rooms_dir is not None else DEFAULT_ROOMS_DIR.resolve()
    cfg = config if isinstance(config, dict) else _safe_load_config()
    roots: List[Path] = []
    try:
        roots.append(get_storage_root(config=cfg).resolve())
    except Exception:
        pass
    try:
        roots.extend(get_extra_storage_dirs(config=cfg))
    except Exception:
        pass
    try:
        st_info = ensure_storage_room(clean, config=cfg)
        if isinstance(st_info, dict) and st_info.get("room_dir"):
            roots.append(Path(st_info["room_dir"]).resolve())
    except Exception:
        pass
    priv: Dict[str, Any] = {}
    if get_room_dir(clean, rooms_dir=rm_root).is_dir():
        try:
            priv = load_room_privacy(clean, rooms_dir=rm_root)
        except Exception:
            priv = {}
    for raw in priv.get("allowed_paths") or ():
        s = str(raw or "").strip()
        if not s:
            continue
        try:
            cand = Path(s).expanduser().resolve()
        except Exception:
            continue
        if _is_forbidden_path(cand, priv) is None:
            roots.append(cand)
    seen = set()
    unique: List[Path] = []
    for r in roots:
        rs = str(r)
        if rs not in seen:
            seen.add(rs)
            unique.append(r)
    return unique


def _validate_bridge_file_path(
    raw_path: str,
    app_id: str,
    allowed_roots: List[Path],
    rooms_dir: Optional[Path] = None,
) -> tuple[Optional[Path], Optional[str]]:
    if not str(raw_path or "").strip():
        return None, "Missing file path."
    clean = sanitize_room_id(app_id)
    rm_root = Path(rooms_dir).resolve() if rooms_dir is not None else DEFAULT_ROOMS_DIR.resolve()
    priv: Dict[str, Any] = {}
    if get_room_dir(clean, rooms_dir=rm_root).is_dir():
        try:
            priv = load_room_privacy(clean, rooms_dir=rm_root)
        except Exception:
            priv = {}
    try:
        target = Path(str(raw_path)).expanduser().resolve()
    except Exception as exc:
        return None, f"Invalid path: {exc}"
    forb = _is_forbidden_path(target, priv)
    if forb:
        return None, forb
    if not any(target == root or _is_under(target, root) for root in allowed_roots):
        return None, f"Path outside allowed bridge folders (Storage Room / Extra Access): {target}"
    return target, None


def _post_localhost_event(payload: Dict[str, Any], port: Optional[int] = None) -> tuple[bool, str]:
    url = f"http://127.0.0.1:{_resolve_ipc_port(port)}/event"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            ok = 200 <= int(getattr(resp, "status", 200)) < 300
            return ok, "" if ok else f"IPC returned status {getattr(resp, 'status', '?')}"
    except Exception as exc:
        return False, f"Could not reach Figures IPC (/event): {exc}"


def get_gemini_tool_declarations(app_id: str, allow_git_push: bool = False) -> List[Dict[str, Any]]:
    """Return Gemini functionDeclarations allowed for app_id."""
    clean_app = sanitize_room_id(app_id)
    read_tools = [
        {
            "name": "list_files",
            "description": "List files and directories inside the Figures repository or companion rooms directory.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "path": {"type": "STRING", "description": "Relative path from repo root or absolute allowed path (default '.')."},
                    "max_entries": {"type": "INTEGER", "description": "Maximum entries to return (default 80)."},
                },
            },
        },
        {
            "name": "read_file",
            "description": "Read numbered lines from a text/code file (up to 450 lines per call).",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "path": {"type": "STRING", "description": "File path to read."},
                    "start_line": {"type": "INTEGER", "description": "1-based start line (default 1)."},
                    "end_line": {"type": "INTEGER", "description": "1-based inclusive end line (default start_line+249)."},
                },
                "required": ["path"],
            },
        },
        {
            "name": "run_shell",
            "description": (
                "Run a read-only system diagnostic command (pacman -Q*, journalctl, systemctl status, df, free, uname, ps, sensors, cat /proc/...)."
                if clean_app == "cachyos"
                else "Run a non-destructive shell command inside the Figures repository (e.g., py_compile, unittest, git diff, rg)."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "command": {"type": "STRING", "description": "Shell command to execute."},
                    "timeout_s": {"type": "INTEGER", "description": "Timeout in seconds (max 30, default 25)."},
                },
                "required": ["command"],
            },
        },
        {
            "name": "storage_room_tool",
            "description": (
                "Inspect the shared Companion Storage Room (big drive root, companion download folder, "
                "mounted drives, full_access status) and read CachyOS-tan's cached system_map.md."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {
                        "type": "STRING",
                        "description": "'info' (default), 'list_downloads', or 'read_system_map'.",
                    },
                    "query": {"type": "STRING", "description": "Optional filter keyword for read_system_map."},
                },
            },
        },
        {
            "name": "configure_narrator",
            "description": (
                "Inspect or tune this companion's dynamic change-gated narrator sensing profile "
                "(sensors: visual/audio/bridge, visual_focus, audio_focus, min_visual_change_pct, "
                "min_interval_s, afk_pause_s, speak_mode: silent_log|quiet_bubble|spoken)."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {"type": "STRING", "description": "'get' (default) or 'update'."},
                    "sensors": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Subset of ['visual','audio','bridge']."},
                    "visual_focus": {"type": "STRING", "description": "Short prompt telling the visual narrator what to watch."},
                    "audio_focus": {"type": "STRING", "description": "Short prompt telling the audio narrator what to listen for."},
                    "min_visual_change_pct": {"type": "NUMBER", "description": "Minimum pixel diff % (1-50)."},
                    "min_interval_s": {"type": "NUMBER", "description": "Base cooldown in seconds (15-600)."},
                    "afk_pause_s": {"type": "NUMBER", "description": "Pause narration when idle this many seconds (30-1800)."},
                    "speak_mode": {"type": "STRING", "description": "silent_log | quiet_bubble | spoken"},
                },
            },
        },
        {
            "name": "request_kami_feature",
            "description": (
                "Submit a feature, asset, sprite, interaction, setting, or code request to Kami's inbox "
                "and ping Kami on the CompanionMessageBus."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "kind": {
                        "type": "STRING",
                        "description": "One of: missing_sprite, new_interaction, memory_cleanup, asset_needed, model_or_setting, code_change.",
                    },
                    "title": {"type": "STRING", "description": "Short request title."},
                    "details": {"type": "STRING", "description": "Helpful context or specifics for Kami."},
                },
                "required": ["title"],
            },
        },
        {
            "name": "send_companion_signal",
            "description": (
                "Send a lightweight Mach-style async signal note to another companion room (or 'all' rooms) "
                "via the CompanionMessageBus."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "to_app_id": {"type": "STRING", "description": "Target companion ID (e.g. 'pepako_puppet', 'firefox', 'cachyos', or 'all')."},
                    "topic": {"type": "STRING", "description": "Short topic label (default 'note')."},
                    "body": {"type": "STRING", "description": "Concise message body (max 280 chars)."},
                    "priority": {"type": "STRING", "description": "'low', 'normal' (default), or 'high'."},
                },
                "required": ["to_app_id", "body"],
            },
        },
        {
            "name": "write_offline_phrases",
            "description": (
                "Add or refresh your own offline phrases in rooms/<app_id>/phrases.json "
                "(categories: greeting, idle, brb, wait, thanks, return, walkout, sleepy, handoff)."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "phrases": {
                        "type": "OBJECT",
                        "description": "Object mapping category name to list of short in-character phrase strings.",
                    },
                    "replace": {"type": "BOOLEAN", "description": "Replace existing custom phrases for given categories (default false)."},
                },
                "required": ["phrases"],
            },
        },
    ]
    try:
        from .practice import get_practice_mode as _get_pmode

        _pmode = _get_pmode(clean_app)
    except Exception:
        _pmode = "craft"
    if _pmode != "hidden":
        read_tools.append(
            {
                "name": "propose_next_tier_drills",
                "description": (
                    "Append 1 to 5 concrete next-tier mastery drills or workflow quests directly into this "
                    "companion's learning_progress.json roadmap (supports uncapped Tiers 7+)."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "tier": {"type": "INTEGER", "description": "Optional target tier number (e.g. 7, 8, 9)."},
                        "drills": {
                            "type": "ARRAY",
                            "description": "List of 1-5 objects with title, goal, optional hint, and optional tier.",
                            "items": {
                                "type": "OBJECT",
                                "properties": {
                                    "title": {"type": "STRING"},
                                    "goal": {"type": "STRING"},
                                    "hint": {"type": "STRING"},
                                    "tier": {"type": "INTEGER"},
                                },
                                "required": ["title"],
                            },
                        },
                    },
                    "required": ["drills"],
                },
            }
        )
    if clean_app.startswith("antigravity"):
        try:
            from . import agy_tools as _agy_check  # noqa: F401

            read_tools.append(
                {
                    "name": "agy_theme_tool",
                    "description": (
                        "Inspect installed Antigravity UI theme plugins or create a new schema-valid custom "
                        "Antigravity UI theme plugin under ~/.gemini/config/plugins/."
                    ),
                    "parameters": {
                        "type": "OBJECT",
                        "properties": {
                            "action": {"type": "STRING", "description": "'list' (default) or 'create'."},
                            "label": {"type": "STRING", "description": "Theme display name (for 'create')."},
                            "mode": {"type": "STRING", "description": "'dark' (default) or 'light'."},
                            "vibe": {"type": "STRING", "description": "Palette mood/vibe (e.g. 'pastel sakura', 'amber crt', 'matcha', 'midnight')."},
                            "seeds": {"type": "OBJECT", "description": "Optional opaque #rrggbb color seed overrides."},
                        },
                    },
                }
            )
        except ImportError:
            pass
    if clean_app == "cachyos":
        try:
            from . import cachyos_tools as _c_check  # noqa: F401

            read_tools.append(
                {
                    "name": "cachyos_system_map",
                    "description": (
                        "Read-only system & programs crawler for CachyOS-tan: crawl drives, desktop apps, "
                        "CLI tools, flatpaks, and top-level folders (honoring privacy blocklist) and save "
                        "system_map.json / system_map.md into the Storage Room."
                    ),
                    "parameters": {
                        "type": "OBJECT",
                        "properties": {
                            "action": {
                                "type": "STRING",
                                "description": "'crawl', 'read' (default), or 'drives'.",
                            },
                            "query": {"type": "STRING", "description": "Optional filter keyword for 'read'."},
                        },
                    },
                }
            )
        except ImportError:
            pass
        b_decl = _build_app_bridge_tool_declaration(clean_app)
        if b_decl is not None:
            read_tools.append(b_decl)
        return read_tools

    write_tools = [
        {
            "name": "search_code",
            "description": "Search text or regex across source files in the Figures repository (skips .git, __pycache__, assets/voices).",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "query": {"type": "STRING", "description": "Substring or regex pattern to search."},
                    "path": {"type": "STRING", "description": "Optional directory or file path (default '.')."},
                    "max_hits": {"type": "INTEGER", "description": "Maximum matches to return (default 40)."},
                },
                "required": ["query"],
            },
        },
        {
            "name": "edit_file",
            "description": "Apply one exact-match replacement (target/replacement) or an atomic batch of replacements (edits=[...]) to a file inside the Figures repo or rooms directory.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "path": {"type": "STRING", "description": "Target file path."},
                    "target": {"type": "STRING", "description": "Exact existing snippet to replace (for a single edit; must match uniquely unless replace_all=true)."},
                    "replacement": {"type": "STRING", "description": "Replacement snippet (for a single edit)."},
                    "replace_all": {"type": "BOOLEAN", "description": "Replace all occurrences (default false)."},
                    "edits": {
                        "type": "ARRAY",
                        "description": "Optional atomic list of {target, replacement, replace_all?} edits validated against the original file before writing.",
                        "items": {
                            "type": "OBJECT",
                            "properties": {
                                "target": {"type": "STRING"},
                                "replacement": {"type": "STRING"},
                                "replace_all": {"type": "BOOLEAN"},
                            },
                            "required": ["target", "replacement"],
                        },
                    },
                },
                "required": ["path"],
            },
        },
        {
            "name": "write_file",
            "description": "Create or overwrite a file inside the Figures repo or rooms directory.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "path": {"type": "STRING", "description": "Destination file path."},
                    "content": {"type": "STRING", "description": "Full UTF-8 file contents."},
                    "overwrite": {"type": "BOOLEAN", "description": "Allow replacing an existing file (default false)."},
                },
                "required": ["path", "content"],
            },
        },
        {
            "name": "git_checkpoint",
            "description": (
                "Inspect git status, create a safe local pre-edit git commit checkpoint, or push clean committed HEAD to origin (non-force only)."
                if allow_git_push
                else "Inspect git status or create a safe local pre-edit git commit checkpoint (never pushes to remotes)."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {
                        "type": "STRING",
                        "description": "'status' (default), 'commit', or 'push' (authorized non-force push of clean HEAD to origin)."
                        if allow_git_push
                        else "'status' (default) or 'commit'.",
                    },
                    "message": {"type": "STRING", "description": "Commit message when action='commit'."},
                    "paths": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                        "description": "Optional relative paths to stage (defaults to modified tracked files).",
                    },
                },
            },
        },
        {
            "name": "search_threads",
            "description": "Search past non-tool conversation turns and summaries across split threads, nested groups, or all companion rooms (optionally with cached gemini-embedding-2 vectors).",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "query": {"type": "STRING", "description": "Search query."},
                    "app_id": {"type": "STRING", "description": "Room/companion ID (defaults to active companion)."},
                    "group_id": {"type": "STRING", "description": "Optional group subtree filter."},
                    "all_rooms": {"type": "BOOLEAN", "description": "Search across all companion rooms (default false)."},
                    "use_embeddings": {"type": "BOOLEAN", "description": "Blend cached gemini-embedding-2 semantic similarity (default false)."},
                    "top_k": {"type": "INTEGER", "description": "Max snippets to return (default 6)."},
                },
                "required": ["query"],
            },
        },
        {
            "name": "manage_threads",
            "description": "Manage split threads, hierarchical groups, thread reading, and medium-term working memory for a companion room.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {
                        "type": "STRING",
                        "description": "'list', 'create_thread', 'create_group', 'move_thread', 'read_thread', or 'update_medium_term'.",
                    },
                    "app_id": {"type": "STRING", "description": "Target room ID (defaults to active companion)."},
                    "thread_id": {"type": "STRING", "description": "Thread ID (for move_thread, read_thread, or thread-scoped update_medium_term)."},
                    "group_id": {"type": "STRING", "description": "Group ID (for create_thread or move_thread)."},
                    "parent_id": {"type": "STRING", "description": "Parent group ID (for create_group, default 'root')."},
                    "title": {"type": "STRING", "description": "Thread title (for create_thread)."},
                    "name": {"type": "STRING", "description": "Group name (for create_group)."},
                    "lane": {"type": "STRING", "description": "Thread lane: 'chat', 'dev', or 'research'."},
                    "text": {"type": "STRING", "description": "Medium-term memory content or group notes."},
                    "limit": {"type": "INTEGER", "description": "Max turns for read_thread (default 12)."},
                },
                "required": ["action"],
            },
        },
        {
            "name": "companion_studio",
            "description": (
                "Full access to Figures' Companion Studio & Manager: list companions, hand-craft new placeholder/spriteless "
                "companions (with optional custom sprite_engine.py, mini_app.json, interactions.json), read/write editable "
                "companion files, validate JSON & custom engines, and set display_mode/accessory_id."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {
                        "type": "STRING",
                        "description": (
                            "'list', 'create', 'read_file', 'write_file', 'validate', 'set_appearance', "
                            "'inspect_sprites', 'extensions_list', 'extensions_check', 'extensions_approve', "
                            "'core_update_status', 'core_update_snapshot', or 'core_update_apply'."
                        ),
                    },
                    "app_id": {"type": "STRING", "description": "Target companion ID."},
                    "mascot_name": {"type": "STRING", "description": "Mascot name (for 'create')."},
                    "display_name": {"type": "STRING", "description": "Display label (for 'create')."},
                    "filename": {
                        "type": "STRING",
                        "description": "One of pack.json, character.json, rig.json, mini_app.json, interactions.json, sprite_engine.py, room_decor.json.",
                    },
                    "content": {"type": "STRING", "description": "File content (for 'write_file')."},
                    "display_mode": {"type": "STRING", "description": "'auto', 'placeholder', or 'spriteless'."},
                    "accessory_id": {"type": "STRING", "description": "Hat/mask ID (e.g. 'hardhat', 'headphones', 'visor', 'code_glasses', 'fox_mask', or '')."},
                    "motion_style": {"type": "STRING", "description": "Motion style ID (e.g. 'smooth', 'puppet_25d', 'wasu_puppet')."},
                    "include_custom_engine": {"type": "BOOLEAN", "description": "Generate starter sprite_engine.py on 'create'."},
                    "process_patterns": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                        "description": "Executable patterns for auto-linking (for 'create').",
                    },
                },
                "required": ["action"],
            },
        },
        {
            "name": "zoom_vision_region",
            "description": (
                "Stage-2 vision zoom: extract a crisp high-resolution crop from the latest cached screenshot "
                "using normalized [0.0..1.0] box coordinates (x0, y0, x1, y1)."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "x0": {"type": "NUMBER", "description": "Left edge in [0.0, 1.0]."},
                    "y0": {"type": "NUMBER", "description": "Top edge in [0.0, 1.0]."},
                    "x1": {"type": "NUMBER", "description": "Right edge in [0.0, 1.0]."},
                    "y1": {"type": "NUMBER", "description": "Bottom edge in [0.0, 1.0]."},
                    "app_id": {"type": "STRING", "description": "Optional companion ID (defaults to active companion)."},
                },
                "required": ["x0", "y0", "x1", "y1"],
            },
        },
        {
            "name": "call_companion",
            "description": (
                "Call another companion into the room for one bounded guest reply (depth 1). "
                "The target companion may respond visibly or choose silent=true to just listen."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "target_app_id": {"type": "STRING", "description": "Companion ID to call (e.g. 'gimp', 'krita', 'inkscape', 'firefox', 'pepako_puppet')."},
                    "question": {"type": "STRING", "description": "Focused question or handoff note for the guest companion."},
                },
                "required": ["target_app_id", "question"],
            },
        },
    ]
    if clean_app == "firefox":
        try:
            from . import firefox_tools as _ff_check  # noqa: F401

            read_tools.append(
                {
                    "name": "firefox_kit_tool",
                    "description": (
                        "Kit's privacy-gated Firefox & web toolkit: list discovered profiles (Regular & Dev Edition), "
                        "inspect profile/extensions/active theme, search bookmarks & history (honors kit_privacy_mode), "
                        "read public web pages, strip website assets to Kit's Storage Room downloads folder, "
                        "probe/download media via yt-dlp, set up JDownloader .crawljob files, build Firefox theme .xpi "
                        "packages, capture live tab screenshots, extract live page assets, or run allowlisted "
                        "browser/UI actions (optionally targeting Regular vs Dev Edition)."
                    ),
                    "parameters": {
                        "type": "OBJECT",
                        "properties": {
                            "action": {
                                "type": "STRING",
                                "description": (
                                    "One of: list_profiles, profile_info, bookmarks_search, history_search, "
                                    "extensions_list, fetch_page, strip_assets, probe_media, download_media, "
                                    "jdownloader, jdownloader_status, jdownloader_inspect_queues, "
                                    "jdownloader_queue_links, jdownloader_list_crawljobs, jdownloader_launch, "
                                    "create_theme, capture_screenshot, extract_page_assets, "
                                    "browser_ui_action, queue_browser_action."
                                ),
                            },
                            "profile_name": {
                                "type": "STRING",
                                "description": "Optional Firefox profile name or shorthand: 'release', 'dev' / 'dev-edition-default', or exact profile name.",
                            },
                            "query": {"type": "STRING", "description": "Search query for bookmarks_search or history_search."},
                            "url": {"type": "STRING", "description": "Target HTTP/HTTPS URL for fetch_page/strip_assets/probe_media/download_media."},
                            "urls": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "URLs for jdownloader create_crawljob / jdownloader_queue_links."},
                            "package_name": {"type": "STRING", "description": "Optional JDownloader package name."},
                            "download_folder": {"type": "STRING", "description": "Optional JDownloader destination folder (defaults to Storage Room/jdownloader)."},
                            "auto_start": {"type": "BOOLEAN", "description": "Auto-start JDownloader crawljob (default false)."},
                            "auto_confirm": {"type": "BOOLEAN", "description": "Auto-confirm LinkGrabber entries into Downloads (default false)."},
                            "extract_after": {"type": "BOOLEAN", "description": "Extract archives after download (default false)."},
                            "include_types": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Asset kinds for strip_assets: image, icon, media, download."},
                            "max_files": {"type": "INTEGER", "description": "Max assets to download on strip_assets (default 25)."},
                            "jdownloader_action": {"type": "STRING", "description": "status, create_crawljob, or setup_guide."},
                            "audio_only": {"type": "BOOLEAN", "description": "Extract MP3 audio on download_media."},
                            "max_height": {"type": "INTEGER", "description": "Max video height on download_media (default 1080)."},
                            "theme_name": {"type": "STRING", "description": "Theme display name for create_theme."},
                            "colors": {"type": "OBJECT", "description": "Hex colors dict for create_theme (frame, toolbar, tab_line, etc.)."},
                            "browser_action": {
                                "type": "STRING",
                                "description": (
                                    "Allowlisted action name (e.g. mute_audible_tabs, close_duplicate_tabs, open_url_tab, "
                                    "switch_tab, close_tab, navigate_url, go_back, go_forward, reload_tab, "
                                    "inspect_interactive_elements, click_element, type_text, scroll_page, "
                                    "list_extensions, toggle_extension, search_bookmarks, search_history, "
                                    "get_instance_info, apply_theme_colors, reset_theme)."
                                ),
                            },
                            "instance_id": {"type": "STRING", "description": "Optional target Firefox instance_id (Regular vs Dev Edition)."},
                            "params": {"type": "OBJECT", "description": "Optional action params dict for browser_ui_action/queue_browser_action."},
                            "limit": {"type": "INTEGER", "description": "Max entries for bookmarks_search/history_search (default 20)."},
                        },
                        "required": ["action"],
                    },
                }
            )
        except ImportError:
            pass
    b_decl = _build_app_bridge_tool_declaration(clean_app)
    read_tools.append(
        {
            "name": "order_furniture",
            "description": (
                "Queue a custom furniture/prop Mail-Order for this companion's 2D room "
                "(fulfilled in batches via Antigravity NB3 or optional Gemini Express API)."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "item_name": {"type": "STRING", "description": "Short prop name (e.g. 'Starry Desk Mug')."},
                    "description": {"type": "STRING", "description": "Visual details for the prop."},
                    "style_preset": {
                        "type": "STRING",
                        "description": "One of: sticker_cutout, pen_ink, pixel_dither, cel_flat, blueprint, woodcut_cozy, diorama_clay.",
                    },
                    "layer": {"type": "STRING", "description": "'back' (cozy decor) or 'fore' (draggable prop)."},
                    "slot": {"type": "STRING", "description": "'left' or 'right'."},
                },
                "required": ["item_name"],
            },
        }
    )
    read_tools.append(
        {
            "name": "redecorate_room",
            "description": (
                "Inspect or rearrange this companion's 2D room (wallpaper, live furniture style, "
                "place/remove unlocked built-in or custom props, or toggle room mode)."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {
                        "type": "STRING",
                        "description": "One of: inspect, set_wallpaper, set_style, place, remove, toggle_room_mode.",
                    },
                    "value": {
                        "type": "STRING",
                        "description": "Wallpaper ID, style ID, furniture ID, or 'on'/'off' for toggle_room_mode.",
                    },
                    "layer": {
                        "type": "STRING",
                        "description": "Optional 'back' or 'fore' for place/remove (defaults to prop's layer).",
                    },
                },
                "required": ["action"],
            },
        }
    )
    read_tools.append(
        {
            "name": "screen_overlay",
            "description": (
                "Capture the full display with a normalized [0.0..1.0] grid (action='capture_screen') and draw "
                "ephemeral click-through pointers, arrows, circles, highlight boxes, lines, or notes on screen."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {
                        "type": "STRING",
                        "description": (
                            "One of: capture_screen, point, arrow, circle, box, line, label, clear, status. "
                            "Call capture_screen first if you need to see the user's current full screen and read "
                            "exact normalized [0..1] grid coordinates before pointing."
                        ),
                    },
                    "x": {"type": "NUMBER", "description": "Normalized X coordinate [0.0..1.0]."},
                    "y": {"type": "NUMBER", "description": "Normalized Y coordinate [0.0..1.0]."},
                    "x2": {"type": "NUMBER", "description": "Optional end X coordinate [0.0..1.0] for box/arrow/line."},
                    "y2": {"type": "NUMBER", "description": "Optional end Y coordinate [0.0..1.0] for box/arrow/line."},
                    "radius": {"type": "NUMBER", "description": "Circle/reticle radius [0.015..0.35] (default 0.045)."},
                    "label": {"type": "STRING", "description": "Short callout label (up to 90 chars)."},
                    "color": {"type": "STRING", "description": "Named color (cyan, amber, red, green, pink, violet, white) or #rrggbb hex."},
                    "duration_s": {"type": "NUMBER", "description": "Display duration in seconds [1..30] (default 8)."},
                    "draw_grid": {"type": "BOOLEAN", "description": "Overlay 10x10 normalized coordinate grid on capture_screen (default true)."},
                },
                "required": ["action"],
            },
        }
    )
    read_tools.append(
        {
            "name": "grounded_web_search",
            "description": (
                "Run a grounded web search (Gemini Google Search grounding when configured, falling back to "
                "DuckDuckGo HTML and Wikipedia API) and return verifiable sources/URLs. Cite ONLY returned sources."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "query": {"type": "STRING", "description": "Concise search query."},
                    "mode": {"type": "STRING", "description": "One of: auto, gemini, web, wiki (default auto)."},
                    "max_results": {"type": "INTEGER", "description": "Max results/sources [1..10] (default 6)."},
                },
                "required": ["query"],
            },
        }
    )
    if clean_app in ("firefox", "pepako_puppet", "cachyos", "steam", "video_player"):
        read_tools.append(
            {
                "name": "jdownloader_tool",
                "description": (
                    "Local JDownloader 2 queue/diagnostics & FolderWatch .crawljob helper (never reads credentials): "
                    "check status/diagnose setup, extract valid URLs from messy text, inspect queues, list/delete "
                    "pending .crawljob files, queue links safely into Storage Room, or launch JDownloader."
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "action": {
                            "type": "STRING",
                            "description": "One of: status, diagnose, extract_urls, inspect_queues, queue_links, list_crawljobs, delete_crawljob, launch.",
                        },
                        "text": {"type": "STRING", "description": "Raw pasted text to extract URLs from (extract_urls or queue_links fallback)."},
                        "urls": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Explicit URLs for queue_links."},
                        "package_name": {"type": "STRING", "description": "Optional JDownloader package name."},
                        "download_folder": {"type": "STRING", "description": "Optional download folder inside Storage Room."},
                        "auto_start": {"type": "BOOLEAN", "description": "Auto-start download (default false)."},
                        "auto_confirm": {"type": "BOOLEAN", "description": "Auto-confirm LinkGrabber entry (default false)."},
                        "extract_after": {"type": "BOOLEAN", "description": "Extract archives after download (default false)."},
                        "job_name": {"type": "STRING", "description": "Basename of .crawljob file to delete (delete_crawljob)."},
                        "limit": {"type": "INTEGER", "description": "Max queue packages for inspect_queues (default 25)."},
                    },
                    "required": ["action"],
                },
            }
        )
    if b_decl is not None:
        read_tools.append(b_decl)
    return read_tools + write_tools


def rollback_edit_snapshots(journal: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Restore files touched in a recorded edit_journal in reverse order, returning a redo_journal."""
    restored: List[str] = []
    errors: List[str] = []
    redo_entries: List[Dict[str, Any]] = []
    for entry in reversed(list(journal or ())):
        if not isinstance(entry, dict):
            continue
        raw_p = str(entry.get("path") or "").strip()
        if not raw_p:
            continue
        p = Path(raw_p)
        try:
            redo_entries.append(
                {
                    "path": raw_p,
                    "existed": p.is_file(),
                    "previous_content": p.read_text(encoding="utf-8") if p.is_file() else "",
                }
            )
            if entry.get("existed"):
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(str(entry.get("previous_content") or ""), encoding="utf-8")
            elif p.is_file():
                p.unlink()
            restored.append(raw_p)
        except OSError as exc:
            errors.append(f"{raw_p}: {exc}")
    return {
        "ok": not errors,
        "restored_files": restored,
        "errors": errors,
        "redo_journal": list(reversed(redo_entries)),
    }


def execute_agent_tool(
    name: str,
    args: Optional[Dict[str, Any]],
    app_id: str,
    repo_root: Optional[Path] = None,
    rooms_dir: Optional[Path] = None,
    allow_git_push: bool = False,
    edit_journal: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Safely execute a single local tool call for Kami or read-only CachyOS-tan."""
    clean_app = sanitize_room_id(app_id)
    a = args if isinstance(args, dict) else {}
    r_root = Path(repo_root).resolve() if repo_root is not None else REPO_ROOT.resolve()
    tname = str(name or "").strip()

    try:
        if tname == "list_files":
            target, err = _resolve_safe_path(a.get("path", "."), clean_app, repo_root=r_root, rooms_dir=rooms_dir, write=False)
            if err or target is None:
                return {"ok": False, "error": err or "Invalid path"}
            if not target.is_dir():
                return {"ok": False, "error": f"Not a directory: {target}"}
            limit = max(1, min(200, int(a.get("max_entries") or 80)))
            entries = []
            for p in sorted(target.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
                if p.name in _SKIP_DIR_NAMES or p.name in _FORBIDDEN_NAMES:
                    continue
                if target.name == "assets" and p.name == "voices":
                    continue
                entries.append(f"{p.name}/" if p.is_dir() else p.name)
                if len(entries) >= limit:
                    break
            return {"ok": True, "path": str(target), "entries": entries}

        if tname == "read_file":
            target, err = _resolve_safe_path(a.get("path", ""), clean_app, repo_root=r_root, rooms_dir=rooms_dir, write=False)
            if err or target is None:
                return {"ok": False, "error": err or "Invalid path"}
            if not target.is_file():
                return {"ok": False, "error": f"File not found: {target}"}
            start_line = max(1, int(a.get("start_line") or 1))
            end_line = int(a.get("end_line") or (start_line + 249))
            if end_line < start_line:
                end_line = start_line
            if end_line - start_line + 1 > 450:
                end_line = start_line + 449
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
            total = len(lines)
            selected = lines[start_line - 1 : end_line]
            numbered = "\n".join(f"{start_line + i}: {ln}" for i, ln in enumerate(selected))
            return {
                "ok": True,
                "path": str(target),
                "total_lines": total,
                "start_line": start_line,
                "end_line": min(end_line, total),
                "content": _clip(numbered, 20000),
            }

        if tname == "search_code":
            if clean_app == "cachyos":
                return {"ok": False, "error": "search_code is disabled in cachyos read-only mode."}
            query = str(a.get("query") or "")
            if not query:
                return {"ok": False, "error": "query cannot be empty."}
            target, err = _resolve_safe_path(a.get("path", "."), clean_app, repo_root=r_root, rooms_dir=rooms_dir, write=False)
            if err or target is None:
                return {"ok": False, "error": err or "Invalid path"}
            max_hits = max(1, min(100, int(a.get("max_hits") or 40)))
            try:
                pat = re.compile(query, re.IGNORECASE)
            except re.error:
                pat = re.compile(re.escape(query), re.IGNORECASE)

            hits = []
            files_to_scan = [target] if target.is_file() else sorted(target.rglob("*"), key=lambda p: str(p))
            for fp in files_to_scan:
                if len(hits) >= max_hits:
                    break
                if not fp.is_file():
                    continue
                if any(part in _SKIP_DIR_NAMES for part in fp.parts) or fp.name in _FORBIDDEN_NAMES:
                    continue
                if _is_forbidden_path(fp):
                    continue
                if fp.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".wav", ".ogg", ".flac", ".mp3", ".mod", ".xm", ".zip", ".pyc"):
                    continue
                try:
                    raw = fp.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for idx, line in enumerate(raw.splitlines(), start=1):
                    if pat.search(line):
                        rel = str(fp.relative_to(r_root)) if _is_under(fp, r_root) else str(fp)
                        hits.append(f"{rel}:{idx}: {line.strip()[:180]}")
                        if len(hits) >= max_hits:
                            break
            return {"ok": True, "hits": hits, "count": len(hits)}

        if tname == "edit_file":
            if clean_app == "cachyos":
                return {"ok": False, "error": "edit_file is disabled in cachyos read-only mode."}
            target, err = _resolve_safe_path(a.get("path", ""), clean_app, repo_root=r_root, rooms_dir=rooms_dir, write=True)
            if err or target is None:
                return {"ok": False, "error": err or "Invalid path"}
            if not target.is_file():
                return {"ok": False, "error": f"File not found: {target}"}
            text = target.read_text(encoding="utf-8")
            raw_edits = a.get("edits")
            if isinstance(raw_edits, list) and len(raw_edits) > 0:
                edit_specs = []
                errors = []
                spans = []
                for idx, item in enumerate(raw_edits):
                    if not isinstance(item, dict):
                        errors.append(f"edit[{idx}]: must be an object")
                        continue
                    old_s = str(item.get("target") or "")
                    new_s = str(item.get("replacement") if item.get("replacement") is not None else "")
                    rep_all = bool(item.get("replace_all", False))
                    if not old_s:
                        errors.append(f"edit[{idx}]: target cannot be empty")
                        continue
                    cnt = text.count(old_s)
                    if cnt == 0:
                        errors.append(f"edit[{idx}]: target snippet not found")
                        continue
                    if cnt > 1 and not rep_all:
                        errors.append(f"edit[{idx}]: matched {cnt} times; provide more context or set replace_all=true")
                        continue
                    start_pos = 0
                    item_spans = []
                    while True:
                        pos = text.find(old_s, start_pos)
                        if pos == -1:
                            break
                        item_spans.append((pos, pos + len(old_s), new_s))
                        if not rep_all:
                            break
                        start_pos = pos + len(old_s)
                    spans.extend(item_spans)
                    edit_specs.append((old_s, new_s, rep_all, cnt))
                if errors:
                    return {"ok": False, "error": "Atomic edit_file failed (no changes written): " + "; ".join(errors)}
                # Check for overlapping match spans against original text before applying.
                spans.sort(key=lambda x: (x[0], x[1]))
                for i in range(1, len(spans)):
                    if spans[i][0] < spans[i - 1][1]:
                        return {"ok": False, "error": "Atomic edit_file failed (no changes written): overlapping edit targets"}
                updated = text
                for start_idx, end_idx, new_s in reversed(spans):
                    updated = updated[:start_idx] + new_s + updated[end_idx:]
                if edit_journal is not None:
                    edit_journal.append({"path": str(target), "existed": True, "previous_content": text})
                target.write_text(updated, encoding="utf-8")
                return {
                    "ok": True,
                    "path": str(target),
                    "replacements": len(spans),
                    "edits_applied": len(edit_specs),
                }

            old_s = str(a.get("target") or "")
            new_s = str(a.get("replacement") if a.get("replacement") is not None else "")
            replace_all = bool(a.get("replace_all", False))
            if not old_s:
                return {"ok": False, "error": "target cannot be empty."}
            count = text.count(old_s)
            if count == 0:
                return {"ok": False, "error": "target snippet not found in file."}
            if count > 1 and not replace_all:
                return {"ok": False, "error": f"target snippet matched {count} times; provide more context or set replace_all=true."}
            updated = text.replace(old_s, new_s) if replace_all else text.replace(old_s, new_s, 1)
            if edit_journal is not None:
                edit_journal.append({"path": str(target), "existed": True, "previous_content": text})
            target.write_text(updated, encoding="utf-8")
            return {"ok": True, "path": str(target), "replacements": count if replace_all else 1, "edits_applied": 1}

        if tname == "write_file":
            if clean_app == "cachyos":
                return {"ok": False, "error": "write_file is disabled in cachyos read-only mode."}
            target, err = _resolve_safe_path(a.get("path", ""), clean_app, repo_root=r_root, rooms_dir=rooms_dir, write=True)
            if err or target is None:
                return {"ok": False, "error": err or "Invalid path"}
            if target.exists() and not bool(a.get("overwrite", False)):
                return {"ok": False, "error": f"File already exists (set overwrite=true): {target}"}
            target.parent.mkdir(parents=True, exist_ok=True)
            content = str(a.get("content") if a.get("content") is not None else "")
            if edit_journal is not None:
                existed_before = target.is_file()
                prev_txt = target.read_text(encoding="utf-8", errors="replace") if existed_before else ""
                edit_journal.append({"path": str(target), "existed": existed_before, "previous_content": prev_txt})
            target.write_text(content, encoding="utf-8")
            return {"ok": True, "path": str(target), "bytes_written": len(content.encode("utf-8"))}

        if tname == "git_checkpoint":
            if clean_app == "cachyos":
                return {"ok": False, "error": "git_checkpoint is disabled in cachyos read-only mode."}
            top = subprocess.run(
                ["git", "rev-parse", "--show-toplevel"],
                cwd=str(r_root),
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if top.returncode != 0:
                return {"ok": False, "error": "Repository root is not a git repository."}
            action = str(a.get("action") or "status").strip().lower()
            if action == "status":
                br = subprocess.run(["git", "branch", "--show-current"], cwd=str(r_root), capture_output=True, text=True, timeout=10, check=False)
                st = subprocess.run(["git", "status", "--short"], cwd=str(r_root), capture_output=True, text=True, timeout=10, check=False)
                lg = subprocess.run(["git", "log", "-n", "3", "--oneline"], cwd=str(r_root), capture_output=True, text=True, timeout=10, check=False)
                return {
                    "ok": True,
                    "action": "status",
                    "branch": (br.stdout or "").strip(),
                    "status": _clip((st.stdout or "").strip(), 4000),
                    "recent_commits": (lg.stdout or "").strip().splitlines(),
                }
            if action == "push":
                if not allow_git_push:
                    return {
                        "ok": False,
                        "error": "git_checkpoint push is disabled unless explicitly authorized (allow_git_push=True).",
                    }
                if Path((top.stdout or "").strip()).resolve() != r_root:
                    return {"ok": False, "error": "git toplevel does not match configured repo_root."}
                porcelain = subprocess.run(
                    ["git", "status", "--porcelain"],
                    cwd=str(r_root),
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                if (porcelain.stdout or "").strip():
                    return {
                        "ok": False,
                        "error": "Working tree is dirty; commit your changes with git_checkpoint(action='commit') before pushing.",
                    }
                pu = subprocess.run(
                    ["git", "push", "origin", "HEAD"],
                    cwd=str(r_root),
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                return {
                    "ok": pu.returncode == 0,
                    "pushed": pu.returncode == 0,
                    "stdout": _clip((pu.stdout or "").strip(), 2000),
                    "stderr": _clip((pu.stderr or "").strip(), 2000),
                }
            if action != "commit":
                return {"ok": False, "error": f"Unknown git_checkpoint action: {action!r} (expected 'status', 'commit', or 'push')."}
            req_paths = a.get("paths")
            if isinstance(req_paths, list) and req_paths:
                safe_rels: List[str] = []
                for rp in req_paths:
                    rel_s = str(rp or "").strip()
                    if not rel_s:
                        continue
                    target, err = _resolve_safe_path(rel_s, clean_app, repo_root=r_root, rooms_dir=rooms_dir, write=False)
                    if err or target is None:
                        return {"ok": False, "error": err or f"Unsafe path: {rel_s}"}
                    if not _is_under(target, r_root):
                        return {"ok": False, "error": f"Path is outside git repo root: {rel_s}"}
                    safe_rels.append(str(target.relative_to(r_root)))
                add_proc = subprocess.run(["git", "add", "--", *safe_rels], cwd=str(r_root), capture_output=True, text=True, timeout=15, check=False)
            else:
                add_proc = subprocess.run(["git", "add", "-u"], cwd=str(r_root), capture_output=True, text=True, timeout=15, check=False)
            if add_proc.returncode != 0:
                return {"ok": False, "error": _clip(add_proc.stderr or add_proc.stdout or "git add failed", 1000)}
            # Double-check forbidden files are never staged
            staged_list = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=str(r_root), capture_output=True, text=True, timeout=10, check=False)
            for sname in (staged_list.stdout or "").splitlines():
                sp = (r_root / sname).resolve()
                if _is_forbidden_path(sp):
                    subprocess.run(["git", "reset", "HEAD", "--", sname], cwd=str(r_root), capture_output=True, text=True, timeout=10, check=False)
            diff_chk = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=str(r_root), capture_output=True, text=True, timeout=10, check=False)
            if diff_chk.returncode == 0:
                return {"ok": True, "committed": False, "commit_hash": "", "summary": "Working tree has no staged changes to checkpoint."}
            raw_msg = " ".join(str(a.get("message") or "Pre-edit snapshot").split()).strip()
            msg = raw_msg if raw_msg.lower().startswith("kami checkpoint:") else f"Kami checkpoint: {raw_msg}"
            cm = subprocess.run(["git", "commit", "-m", msg], cwd=str(r_root), capture_output=True, text=True, timeout=15, check=False)
            if cm.returncode != 0:
                return {"ok": False, "error": _clip(cm.stderr or cm.stdout or "git commit failed", 1000)}
            rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(r_root), capture_output=True, text=True, timeout=10, check=False)
            return {
                "ok": True,
                "committed": True,
                "commit_hash": (rev.stdout or "").strip(),
                "summary": _clip((cm.stdout or "").strip(), 1000),
            }

        if tname == "search_threads":
            if clean_app == "cachyos":
                return {"ok": False, "error": "search_threads is disabled in cachyos read-only mode."}
            from .threads import search_threads as _search_threads

            query = str(a.get("query") or "").strip()
            if not query:
                return {"ok": False, "error": "query cannot be empty."}
            target_app = sanitize_room_id(a.get("app_id") or clean_app)
            use_emb = bool(a.get("use_embeddings", False))
            cfg_for_emb = None
            if use_emb:
                try:
                    from ai_lab.config import load_config

                    cfg_for_emb = load_config()
                except Exception:
                    cfg_for_emb = {}
            hits = _search_threads(
                query=query,
                app_id=target_app,
                group_id=(str(a.get("group_id")).strip() or None) if a.get("group_id") else None,
                all_rooms=bool(a.get("all_rooms", False)),
                top_k=max(1, min(20, int(a.get("top_k") or 6))),
                use_embeddings=use_emb,
                cfg=cfg_for_emb,
                rooms_dir=rooms_dir,
            )
            return {"ok": True, "hits": hits, "count": len(hits)}

        if tname == "manage_threads":
            if clean_app == "cachyos":
                return {"ok": False, "error": "manage_threads is disabled in cachyos read-only mode."}
            from .history import load_recent_chat as _load_recent_chat
            from .threads import (
                create_group as _create_group,
                create_thread as _create_thread,
                list_groups as _list_groups,
                list_threads as _list_threads,
                move_thread_to_group as _move_thread,
                save_room_medium_term_memory as _save_med,
                update_thread_metadata as _update_thread_meta,
            )

            action = str(a.get("action") or "list").strip().lower()
            target_app = sanitize_room_id(a.get("app_id") or clean_app)
            if action == "list":
                return {
                    "ok": True,
                    "app_id": target_app,
                    "groups": _list_groups(target_app, rooms_dir=rooms_dir),
                    "threads": _list_threads(target_app, rooms_dir=rooms_dir),
                }
            if action == "create_group":
                g = _create_group(
                    target_app,
                    name=str(a.get("name") or a.get("title") or "").strip(),
                    parent_id=str(a.get("parent_id") or "root"),
                    notes=str(a.get("text") or ""),
                    rooms_dir=rooms_dir,
                )
                return {"ok": True, "group": g}
            if action == "create_thread":
                t = _create_thread(
                    target_app,
                    title=str(a.get("title") or a.get("name") or "").strip(),
                    group_id=str(a.get("group_id") or "root"),
                    lane=str(a.get("lane") or "chat"),
                    medium_term=str(a.get("text") or ""),
                    activate=False,
                    rooms_dir=rooms_dir,
                )
                return {"ok": True, "thread": t}
            if action == "move_thread":
                tid = str(a.get("thread_id") or "").strip()
                gid = str(a.get("group_id") or "root").strip()
                t = _move_thread(target_app, tid, gid, rooms_dir=rooms_dir)
                return {"ok": True, "thread": t}
            if action == "read_thread":
                tid = str(a.get("thread_id") or "main").strip()
                limit = max(1, min(40, int(a.get("limit") or 12)))
                turns = _load_recent_chat(
                    target_app,
                    limit=limit,
                    rooms_dir=rooms_dir,
                    thread_id=tid,
                    exclude_roles=("Tools Used", "Kami Action"),
                )
                return {"ok": True, "app_id": target_app, "thread_id": tid, "turns": turns}
            if action == "update_medium_term":
                txt = str(a.get("text") or "")
                tid = str(a.get("thread_id") or "").strip()
                if tid:
                    t = _update_thread_meta(target_app, tid, medium_term=txt, rooms_dir=rooms_dir)
                    return {"ok": True, "scope": "thread", "thread": t}
                p = _save_med(target_app, txt, rooms_dir=rooms_dir)
                return {"ok": True, "scope": "room", "path": str(p)}
            return {"ok": False, "error": f"Unknown manage_threads action: {action!r}"}

        if tname == "companion_studio":
            if clean_app == "cachyos":
                return {"ok": False, "error": "companion_studio is disabled in cachyos read-only mode."}
            from .rooms import load_room_decor, save_room_decor
            from .studio import (
                create_handcrafted_companion,
                list_managed_companions,
                load_companion_file,
                save_companion_file,
                validate_companion,
            )

            action = str(a.get("action") or "").strip().lower()
            target_app = sanitize_room_id(str(a.get("app_id") or clean_app))
            if action == "list":
                return {"ok": True, "companions": list_managed_companions(rooms_dir=rooms_dir)}
            if action == "create":
                return create_handcrafted_companion(
                    app_id=target_app,
                    mascot_name=str(a.get("mascot_name") or target_app.replace("_", " ").title()),
                    display_name=str(a.get("display_name") or ""),
                    process_patterns=list(a.get("process_patterns") or ()),
                    display_mode=str(a.get("display_mode") or "placeholder"),
                    accessory_id=str(a.get("accessory_id") or ""),
                    motion_style=str(a.get("motion_style") or "smooth"),
                    include_custom_engine=bool(a.get("include_custom_engine", False)),
                    rooms_dir=rooms_dir,
                )
            if action == "read_file":
                return load_companion_file(target_app, str(a.get("filename") or ""), rooms_dir=rooms_dir)
            if action == "write_file":
                return save_companion_file(
                    target_app,
                    str(a.get("filename") or ""),
                    str(a.get("content") or ""),
                    rooms_dir=rooms_dir,
                )
            if action == "validate":
                return validate_companion(target_app, rooms_dir=rooms_dir)
            if action == "set_appearance":
                decor = load_room_decor(target_app, rooms_dir=rooms_dir)
                if a.get("display_mode") is not None:
                    dmode = str(a.get("display_mode") or "auto").strip().lower()
                    if dmode in ("auto", "placeholder", "spriteless"):
                        decor["display_mode"] = dmode
                if a.get("accessory_id") is not None:
                    decor["accessory_id"] = str(a.get("accessory_id") or "").strip().lower()
                if a.get("motion_style"):
                    decor["motion_style"] = str(a.get("motion_style") or "smooth").strip().lower()
                save_room_decor(target_app, decor, rooms_dir=rooms_dir)
                return {
                    "ok": True,
                    "app_id": target_app,
                    "display_mode": decor["display_mode"],
                    "accessory_id": decor["accessory_id"],
                    "motion_style": decor["motion_style"],
                }
            if action == "extensions_list":
                from .extensions import discover_extensions

                return {"ok": True, "extensions": discover_extensions()}
            if action == "extensions_check":
                from .extensions import check_extension_compatibility

                ext_id = str(a.get("app_id") or a.get("filename") or "").strip()
                return check_extension_compatibility(ext_id)
            if action == "extensions_approve":
                from .extensions import approve_extension_for_core

                ext_id = str(a.get("app_id") or a.get("filename") or "").strip()
                return approve_extension_for_core(ext_id)
            if action == "inspect_sprites":
                from .studio import inspect_companion_sprites

                return inspect_companion_sprites(target_app)
            if action == "core_update_status":
                from .core_updater import inspect_core_update_status

                return inspect_core_update_status(fetch=False)
            if action == "core_update_snapshot":
                from .core_updater import create_core_rollback_snapshot

                return create_core_rollback_snapshot(label=str(a.get("display_name") or "kami"))
            if action == "core_update_apply":
                from .core_updater import apply_safe_core_update

                return apply_safe_core_update()
            return {"ok": False, "error": f"Unknown companion_studio action: {action!r}"}

        if tname == "call_companion":
            if clean_app == "cachyos":
                return {"ok": False, "error": "call_companion is disabled in cachyos read-only mode."}
            from ai_lab.config import load_config
            from .corridor import call_companion_friend

            return call_companion_friend(
                from_app_id=clean_app,
                target_app_id=str(a.get("target_app_id") or ""),
                question=str(a.get("question") or ""),
                config=load_config(),
                rooms_dir=rooms_dir,
                depth=0,
                max_depth=1,
            )

        if tname == "storage_room_tool":
            cfg_now = _safe_load_config()
            priv_now = (
                load_room_privacy(clean_app, rooms_dir=rooms_dir)
                if get_room_dir(clean_app, rooms_dir=rooms_dir).is_dir()
                else {}
            )
            act = str(a.get("action") or "info").strip().lower()
            if act == "info":
                s_paths = ensure_storage_room(app_id=clean_app, config=cfg_now)
                return {
                    "ok": True,
                    "storage_root": str(s_paths["root"]),
                    "shared_dir": str(s_paths["shared"]),
                    "companion_downloads_dir": str(s_paths["downloads_dir"]),
                    "companion_assets_dir": str(s_paths["assets_dir"]),
                    "allowed_paths": [str(p) for p in (priv_now.get("allowed_paths") or ()) if str(p).strip()],
                    "system_map_exists": s_paths["system_map_md"].is_file(),
                    "full_access_enabled": is_full_access_enabled(cfg_now, priv_now),
                    "drives": discover_mounted_drives(),
                }
            if act == "list_downloads":
                s_paths = ensure_storage_room(app_id=clean_app, config=cfg_now)
                dl_items = sorted(p.name + ("/" if p.is_dir() else "") for p in s_paths["downloads_dir"].iterdir())[:80]
                sh_items = sorted(p.name + ("/" if p.is_dir() else "") for p in s_paths["shared"].iterdir())[:40]
                return {
                    "ok": True,
                    "downloads_dir": str(s_paths["downloads_dir"]),
                    "downloads": dl_items,
                    "shared_dir": str(s_paths["shared"]),
                    "shared": sh_items,
                }
            if act == "read_system_map":
                md = read_system_map_markdown(config=cfg_now, max_chars=8000)
                if not md:
                    return {
                        "ok": False,
                        "error": "No system_map.md crawled yet. Switch to CachyOS-tan and run 'Crawl System Map'.",
                    }
                q = str(a.get("query") or "").strip().lower()
                if q:
                    hits = [ln for ln in md.splitlines() if q in ln.lower()]
                    return {"ok": True, "query": q, "matches": hits[:60], "match_count": len(hits)}
                return {"ok": True, "markdown": md[:4500]}
            return {"ok": False, "error": f"Unknown storage_room_tool action: {act!r}"}

        if tname == "request_kami_feature":
            from .corridor import send_signal
            from .orchestrator import submit_companion_request

            title = str(a.get("title") or "").strip()
            kind = str(a.get("kind") or "asset_needed").strip().lower()
            details = str(a.get("details") or "").strip()
            if not title:
                return {"ok": False, "error": "Request title cannot be empty."}
            rec = submit_companion_request(
                from_app_id=clean_app,
                kind=kind,
                title=title,
                details=details,
                rooms_dir=rooms_dir,
            )
            send_signal(
                from_app_id=clean_app,
                to_app_id="pepako_puppet",
                topic="feature_request",
                body=f"[{kind}] {title}" + (f" — {details[:140]}" if details else ""),
                priority="normal",
                rooms_dir=rooms_dir,
            )
            return {"ok": True, "request": rec}

        if tname == "agy_theme_tool":
            if not clean_app.startswith("antigravity"):
                return {"ok": False, "error": "agy_theme_tool is only available to Antigravity companions."}
            from . import agy_tools as agy_t

            act = str(a.get("action") or "list").strip().lower()
            if act == "create":
                seeds_ov = a.get("seeds") if isinstance(a.get("seeds"), dict) else None
                return agy_t.create_agy_theme_plugin(
                    label=str(a.get("label") or "Custom Theme"),
                    mode=str(a.get("mode") or "dark"),
                    vibe=str(a.get("vibe") or ""),
                    seeds_override=seeds_ov,
                )
            return agy_t.list_agy_themes()

        if tname == "write_offline_phrases":
            from .phrases import append_room_phrases

            raw_ph = a.get("phrases")
            if not isinstance(raw_ph, dict) or not raw_ph:
                return {"ok": False, "error": "phrases must be a non-empty object mapping category -> list of strings."}
            return append_room_phrases(
                clean_app,
                raw_ph,
                replace=bool(a.get("replace", False)),
                rooms_dir=rooms_dir,
            )

        if tname == "propose_next_tier_drills":
            from .practice import append_generated_tier_challenges, get_practice_mode

            if get_practice_mode(clean_app) == "hidden":
                return {"ok": False, "error": "Practice roadmaps are disabled for this pure-chat persona."}
            raw_drills = a.get("drills")
            if not isinstance(raw_drills, list) or not raw_drills:
                return {"ok": False, "error": "drills must be a non-empty list of objects with 'title'."}
            opt_tier = None
            if a.get("tier") is not None:
                try:
                    opt_tier = max(1, min(99, int(a.get("tier"))))
                except (TypeError, ValueError):
                    opt_tier = None
            added = append_generated_tier_challenges(
                clean_app,
                raw_drills[:5],
                tier=opt_tier,
                rooms_dir=rooms_dir,
            )
            return {"ok": True, "added_count": len(added), "added": added}

        if tname == "send_companion_signal":
            from .corridor import send_signal

            return send_signal(
                from_app_id=clean_app,
                to_app_id=str(a.get("to_app_id") or ""),
                topic=str(a.get("topic") or "note"),
                body=str(a.get("body") or ""),
                priority=str(a.get("priority") or "normal"),
                rooms_dir=rooms_dir,
            )

        if tname == "cachyos_system_map":
            if clean_app != "cachyos":
                return {"ok": False, "error": "cachyos_system_map is only available to CachyOS-tan."}
            from . import cachyos_tools as ct

            cfg_now = _safe_load_config()
            priv_now = (
                load_room_privacy("cachyos", rooms_dir=rooms_dir)
                if get_room_dir("cachyos", rooms_dir=rooms_dir).is_dir()
                else {}
            )
            act = str(a.get("action") or "read").strip().lower()
            if act == "crawl":
                return ct.crawl_system_and_programs(
                    blocked_paths=priv_now.get("blocked_paths", []),
                    config=cfg_now,
                    save_to_storage=True,
                )
            if act == "drives":
                drives = [
                    d
                    for d in discover_mounted_drives()
                    if not ct.is_path_blocked(d["mount"], blocked_paths=priv_now.get("blocked_paths", []), include_defaults=True)
                ]
                return {"ok": True, "drives": drives}
            md = read_system_map_markdown(config=cfg_now, max_chars=8000)
            if not md:
                return {"ok": False, "error": "No system_map.md found yet. Call cachyos_system_map(action='crawl')."}
            q = str(a.get("query") or "").strip().lower()
            if q:
                hits = [ln for ln in md.splitlines() if q in ln.lower()]
                return {"ok": True, "query": q, "matches": hits[:60], "match_count": len(hits)}
            return {"ok": True, "markdown": md[:4500]}

        if tname == "app_bridge_action":
            tier_map = _bridge_tier_map(clean_app)
            if not tier_map:
                return {"ok": False, "error": f"No bidirectional bridge actions configured for '{clean_app}'."}
            act = str(a.get("action") or "").strip().lower()
            required_tier = tier_map.get(act)
            if not required_tier:
                return {
                    "ok": False,
                    "error": f"Unknown bridge action '{act}' for '{clean_app}'. Valid: {', '.join(tier_map.keys())}",
                }
            allowed_ok, gate_err = check_bridge_action_allowed(clean_app, required_tier, rooms_dir=rooms_dir)
            if not allowed_ok:
                return {"ok": False, "error": gate_err, "required_level": required_tier}

            cfg_now = _safe_load_config()
            port_now = _resolve_ipc_port(cfg_now.get("companion_port"))
            params = dict(a.get("params")) if isinstance(a.get("params"), dict) else {}
            wait_s = max(0.5, min(12.0, float(a.get("wait_s") or 8.0)))
            allowed_roots = _bridge_allowed_roots(clean_app, rooms_dir=rooms_dir, config=cfg_now)

            if clean_app == "krita":
                for pkey in ("save_path", "output_path"):
                    if params.get(pkey):
                        safe_p, p_err = _validate_bridge_file_path(
                            str(params[pkey]), clean_app, allowed_roots, rooms_dir=rooms_dir
                        )
                        if p_err or safe_p is None:
                            return {"ok": False, "error": p_err or "Blocked path."}
                        params[pkey] = str(safe_p)
                if required_tier == "user_mode":
                    params["_allowed_roots"] = [str(r) for r in allowed_roots]
                if act in ("get_document_tree", "inspect_recent_kra"):
                    if act == "get_document_tree":
                        live_res = dispatch_bridge_action(
                            "krita", act, params=params, wait_for_result=True, timeout_s=min(wait_s, 3.0), port=port_now
                        )
                        if live_res.get("ok"):
                            return live_res
                    try:
                        from bridges.krita.figures_krita_watcher import find_recent_kra_file, inspect_kra_archive
                    except ImportError:
                        return {"ok": False, "error": "Krita .kra watcher bridge not installed in this build."}
                    target_kra = Path(str(params["kra_path"])).expanduser() if params.get("kra_path") else find_recent_kra_file()
                    if target_kra is None:
                        return {"ok": False, "error": "No recent .kra file found."}
                    res = inspect_kra_archive(target_kra, include_preview=bool(params.get("include_preview", False)))
                    res["source"] = "kra_watcher_fallback"
                    return res
                return dispatch_bridge_action(
                    "krita", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                )

            if clean_app == "inkscape":
                if act == "export_png" and params.get("output_path"):
                    safe_out, p_err = _validate_bridge_file_path(
                        str(params["output_path"]), clean_app, allowed_roots, rooms_dir=rooms_dir
                    )
                    if p_err or safe_out is None:
                        return {"ok": False, "error": p_err or "Blocked output_path."}
                    params["output_path"] = str(safe_out)
                if required_tier == "user_mode" and params.get("svg_path"):
                    safe_svg, p_err = _validate_bridge_file_path(
                        str(params["svg_path"]), clean_app, allowed_roots, rooms_dir=rooms_dir
                    )
                    if p_err or safe_svg is None:
                        return {"ok": False, "error": p_err or "Blocked svg_path."}
                    params["svg_path"] = str(safe_svg)
                try:
                    from bridges.inkscape.figures_inkscape_sync import execute_inkscape_action
                except ImportError:
                    return dispatch_bridge_action(
                        "inkscape", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                return execute_inkscape_action(
                    act,
                    params=params,
                    svg_path=params.get("svg_path") or None,
                    allowed_roots=allowed_roots,
                )

            if clean_app == "audacity":
                if act == "export_audio" and params.get("output_path"):
                    safe_out, p_err = _validate_bridge_file_path(
                        str(params["output_path"]), clean_app, allowed_roots, rooms_dir=rooms_dir
                    )
                    if p_err or safe_out is None:
                        return {"ok": False, "error": p_err or "Blocked output_path."}
                    params["output_path"] = str(safe_out)
                try:
                    from bridges.audacity.figures_audacity_bridge import execute_audacity_action
                except ImportError:
                    return dispatch_bridge_action(
                        "audacity", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                return execute_audacity_action(act, params=params, allowed_roots=allowed_roots)

            if clean_app == "cachyos":
                if act == "telemetry":
                    try:
                        from bridges.cachyos.figures_cachyos_bridge import collect_cachyos_telemetry
                    except ImportError:
                        return {"ok": False, "error": "CachyOS telemetry bridge not installed in this build."}
                    info = collect_cachyos_telemetry()
                    info["ok"] = True
                    return info
                if act == "propose_os_plan":
                    raw_cmds = params.get("commands")
                    cmds = [str(c).strip() for c in (raw_cmds if isinstance(raw_cmds, list) else []) if str(c).strip()]
                    if not cmds:
                        return {"ok": False, "error": "propose_os_plan requires a non-empty list of commands."}
                    summary = str(params.get("summary") or "Proposed system command plan").strip()
                    needs_elev = bool(params.get("needs_elevation", False))
                    if any("sudo " in c or c.startswith("sudo") or "pkexec" in c for c in cmds):
                        needs_elev = True
                    ev_payload = {
                        "app": "cachyos",
                        "event": "os_action_request",
                        "summary": summary,
                        "commands": cmds,
                        "needs_elevation": needs_elev,
                    }
                    ok, ev_err = _post_localhost_event(ev_payload, port=port_now)
                    return {
                        "ok": ok,
                        "status": "awaiting_user_confirmation" if ok else "ipc_unreachable",
                        "executed": False,
                        "summary": summary,
                        "command_count": len(cmds),
                        "needs_elevation": needs_elev,
                        "error": ev_err,
                    }

            if clean_app == "lmms":
                if act in ("render_wav", "create_starter_project") and params.get("output_path"):
                    safe_out, p_err = _validate_bridge_file_path(
                        str(params["output_path"]), clean_app, allowed_roots, rooms_dir=rooms_dir
                    )
                    if p_err or safe_out is None:
                        return {"ok": False, "error": p_err or "Blocked output_path."}
                    params["output_path"] = str(safe_out)
                if required_tier == "user_mode" and params.get("project_path"):
                    safe_proj, p_err = _validate_bridge_file_path(
                        str(params["project_path"]), clean_app, allowed_roots, rooms_dir=rooms_dir
                    )
                    if p_err or safe_proj is None:
                        return {"ok": False, "error": p_err or "Blocked project_path."}
                    params["project_path"] = str(safe_proj)
                try:
                    from bridges.lmms.figures_lmms_bridge import execute_lmms_action
                except ImportError:
                    return dispatch_bridge_action(
                        "lmms", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                return execute_lmms_action(
                    act,
                    params=params,
                    project_path=params.get("project_path") or None,
                    allowed_roots=allowed_roots,
                )

            if clean_app == "godot":
                try:
                    from bridges.godot.figures_godot_bridge import execute_godot_action
                except ImportError:
                    return dispatch_bridge_action(
                        "godot", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                return execute_godot_action(
                    act,
                    params=params,
                    project_dir=params.get("project_dir") or None,
                    allowed_roots=allowed_roots if act in ("check_gdscript", "install_editor_plugin") else None,
                )

            if clean_app == "snap":
                try:
                    from bridges.snap.figures_snap_bridge import execute_snap_action
                except ImportError:
                    return dispatch_bridge_action(
                        "snap", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                return execute_snap_action(
                    act,
                    params=params,
                    xml_path=params.get("xml_path") or None,
                )

            if clean_app in ("scratch", "turbowarp"):
                try:
                    from bridges.scratch.figures_scratch_bridge import execute_scratch_action
                except ImportError:
                    return dispatch_bridge_action(
                        "scratch", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                gate_roots = (
                    allowed_roots
                    if act in ("build_sb3", "add_sprite_to_sb3", "load_sb3_live")
                    else None
                )
                return execute_scratch_action(
                    act,
                    params=params,
                    sb3_path=params.get("sb3_path") or None,
                    allowed_roots=gate_roots,
                    cdp_port=int(params.get("cdp_port") or 9229),
                )

            if clean_app == "libtas":
                try:
                    from bridges.libtas.figures_libtas_bridge import execute_libtas_action
                except ImportError:
                    return dispatch_bridge_action(
                        "libtas", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                gate_roots = allowed_roots if act in ("create_starter_ltm", "patch_ltm") else None
                return execute_libtas_action(act, params=params, allowed_roots=gate_roots)

            if clean_app == "blender":
                try:
                    from bridges.blender.figures_blender_bridge import execute_blender_action
                except ImportError:
                    return dispatch_bridge_action(
                        "blender", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                return execute_blender_action(act, params=params, allowed_roots=allowed_roots)

            if clean_app == "kdenlive":
                try:
                    from bridges.kdenlive.figures_kdenlive_bridge import execute_kdenlive_action
                except ImportError:
                    return dispatch_bridge_action(
                        "kdenlive", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                return execute_kdenlive_action(act, params=params, allowed_roots=allowed_roots)

            if clean_app == "github_copilot":
                try:
                    from bridges.ide_git.figures_ide_git_bridge import execute_ide_git_action
                except ImportError:
                    return dispatch_bridge_action(
                        "github_copilot", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                return execute_ide_git_action(act, params=params, allowed_roots=allowed_roots, ipc_port=port_now)

            if clean_app == "obsidian":
                try:
                    from bridges.obsidian.figures_obsidian_bridge import execute_obsidian_action
                except ImportError:
                    return dispatch_bridge_action(
                        "obsidian", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                return execute_obsidian_action(act, params=params, allowed_roots=allowed_roots)

            if clean_app == "video_player":
                try:
                    from bridges.video_player.figures_video_bridge import execute_video_action
                except ImportError:
                    return dispatch_bridge_action(
                        "video_player", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                return execute_video_action(act, params=params, rooms_dir=rooms_dir)

            if clean_app == "libresprite":
                try:
                    from bridges.libresprite.figures_libresprite_bridge import execute_libresprite_action
                except ImportError:
                    return dispatch_bridge_action(
                        "libresprite", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                return execute_libresprite_action(act, params=params, allowed_roots=allowed_roots)

            if clean_app == "steam":
                try:
                    from bridges.steam.figures_steam_bridge import execute_steam_action
                except ImportError:
                    return dispatch_bridge_action(
                        "steam", act, params=params, wait_for_result=True, timeout_s=wait_s, port=port_now
                    )
                return execute_steam_action(act, params=params, rooms_dir=rooms_dir)

            if clean_app.startswith("kde_"):
                ok, msg = run_bridge_sync_once(clean_app, port=port_now)
                return {"ok": ok, "message": msg}

            return {"ok": False, "error": f"Unhandled bridge action '{act}' for '{clean_app}'."}

        if tname == "firefox_kit_tool":
            if clean_app != "firefox":
                return {"ok": False, "error": "firefox_kit_tool is only available to Kit (firefox)."}
            if get_bridge_access_level("firefox", rooms_dir=rooms_dir) == "off":
                return {
                    "ok": False,
                    "error": "Kit's Firefox bridge is turned Off. Change Bridge Access Level in Bridge Setup.",
                }
            from . import firefox_tools as ff
            from .rooms import load_room_decor

            cfg_now = _safe_load_config()
            decor = load_room_decor("firefox", rooms_dir=rooms_dir)
            pm = ff.normalize_kit_privacy_mode(decor.get("kit_privacy_mode", "strict"))
            act = str(a.get("action") or "").strip().lower()
            inst_id = str(a.get("instance_id") or "").strip()
            prof_name = str(a.get("profile_name") or "").strip()
            if act == "list_profiles":
                return ff.list_firefox_profiles_summary()
            if act == "profile_info":
                return ff.inspect_firefox_profile(privacy_mode=pm, profile_name=prof_name)
            if act == "bookmarks_search":
                return ff.search_firefox_bookmarks(
                    query=str(a.get("query") or ""),
                    limit=int(a.get("limit") or 30),
                    privacy_mode=pm,
                    profile_name=prof_name,
                )
            if act == "history_search":
                return ff.search_firefox_history(
                    query=str(a.get("query") or ""),
                    limit=int(a.get("limit") or 20),
                    privacy_mode=pm,
                    profile_name=prof_name,
                )
            if act == "extensions_list":
                port_now = int(cfg_now.get("companion_port") or 18421)
                live_res = ff.dispatch_browser_action(
                    "list_extensions",
                    instance_id=inst_id,
                    wait_for_result=True,
                    timeout_s=4.0,
                    port=port_now,
                )
                if live_res.get("ok"):
                    return live_res
                fallback = ff.inspect_firefox_profile(privacy_mode=pm, profile_name=prof_name)
                if fallback.get("ok"):
                    fallback["source"] = "profile_extensions_json_fallback"
                    fallback["bridge_note"] = live_res.get("error") or "Live bridge unavailable; read extensions.json read-only."
                return fallback
            if act == "fetch_page":
                return ff.fetch_web_page(str(a.get("url") or ""))
            if act == "strip_assets":
                inc_raw = a.get("include_types")
                inc_t = (
                    tuple(str(x) for x in inc_raw)
                    if isinstance(inc_raw, list) and inc_raw
                    else ("image", "icon", "media")
                )
                return ff.strip_website_assets(
                    url=str(a.get("url") or ""),
                    config=cfg_now,
                    max_files=int(a.get("max_files") or 25),
                    include_types=inc_t,
                )
            if act == "probe_media":
                return ff.probe_media_url(str(a.get("url") or ""))
            if act == "download_media":
                return ff.download_media_url(
                    str(a.get("url") or ""),
                    audio_only=bool(a.get("audio_only", False)),
                    max_height=int(a.get("max_height") or 1080),
                    config=cfg_now,
                )
            if act in (
                "jdownloader_status",
                "jdownloader_inspect_queues",
                "jdownloader_queue_links",
                "jdownloader_list_crawljobs",
                "jdownloader_launch",
            ):
                req_lvl = "assisted" if act in ("jdownloader_queue_links", "jdownloader_launch") else "read_only"
                ok_lvl, lvl_err = check_bridge_action_allowed("firefox", req_lvl, rooms_dir=rooms_dir)
                if not ok_lvl:
                    return {"ok": False, "error": lvl_err}
                try:
                    from bridges.jdownloader.figures_jdownloader_bridge import execute_jdownloader_action
                except ImportError:
                    return {"ok": False, "error": "JDownloader bridge module is not installed in this build."}
                jd_params = {
                    "urls": list(a.get("urls") or ()),
                    "package_name": str(a.get("package_name") or ""),
                    "download_folder": str(a.get("download_folder") or ""),
                    "auto_start": bool(a.get("auto_start", False)),
                    "auto_confirm": bool(a.get("auto_confirm", False)),
                    "extract_after": bool(a.get("extract_after", False)),
                    "max_packages": int(a.get("limit") or 25),
                }
                return execute_jdownloader_action(act, params=jd_params, allowed_roots=allowed_roots if act == "jdownloader_queue_links" else None)
            if act == "jdownloader":
                try:
                    from bridges.jdownloader.figures_jdownloader_bridge import execute_jdownloader_action

                    jd_sub = str(a.get("jdownloader_action") or "status").strip().lower()
                    if jd_sub in ("status", "inspect_queues", "list_crawljobs", "launch"):
                        return execute_jdownloader_action(jd_sub, params={"max_packages": int(a.get("limit") or 25)})
                    if jd_sub in ("create_crawljob", "queue_links"):
                        return execute_jdownloader_action(
                            "queue_links",
                            params={
                                "urls": list(a.get("urls") or ()),
                                "package_name": str(a.get("package_name") or ""),
                                "download_folder": str(a.get("download_folder") or ""),
                                "auto_start": bool(a.get("auto_start", False)),
                                "auto_confirm": bool(a.get("auto_confirm", False)),
                                "extract_after": bool(a.get("extract_after", False)),
                            },
                            allowed_roots=allowed_roots,
                        )
                except ImportError:
                    pass
                return ff.jdownloader_helper(
                    action=str(a.get("jdownloader_action") or "status"),
                    urls=list(a.get("urls") or ()),
                    config=cfg_now,
                )
            if act == "create_theme":
                raw_colors = a.get("colors") if isinstance(a.get("colors"), dict) else {}
                return ff.create_firefox_theme_xpi(
                    str(a.get("theme_name") or "Kit Custom Theme"),
                    colors=raw_colors,
                    rooms_dir=rooms_dir,
                )
            if act == "capture_screenshot":
                return ff.dispatch_browser_action(
                    "capture_screenshot",
                    instance_id=inst_id,
                    wait_for_result=True,
                    timeout_s=8.0,
                    port=int(cfg_now.get("companion_port") or 18421),
                )
            if act == "extract_page_assets":
                return ff.dispatch_browser_action(
                    "extract_page_assets",
                    instance_id=inst_id,
                    wait_for_result=True,
                    timeout_s=8.0,
                    port=int(cfg_now.get("companion_port") or 18421),
                )
            if act == "browser_ui_action":
                b_act = str(a.get("browser_action") or "").strip()
                b_params = a.get("params") if isinstance(a.get("params"), dict) else {}
                if not b_act:
                    return {"ok": False, "error": "Missing browser_action."}
                return ff.dispatch_browser_action(
                    b_act,
                    params=b_params,
                    instance_id=inst_id,
                    wait_for_result=True,
                    timeout_s=8.0,
                    port=int(cfg_now.get("companion_port") or 18421),
                )
            if act == "queue_browser_action":
                b_act = str(a.get("browser_action") or "").strip()
                b_params = a.get("params") if isinstance(a.get("params"), dict) else {}
                if not b_act:
                    return {"ok": False, "error": "Missing browser_action."}
                return ff.dispatch_browser_action(
                    b_act,
                    params=b_params,
                    instance_id=inst_id,
                    wait_for_result=False,
                    port=int(cfg_now.get("companion_port") or 18421),
                )
            return {"ok": False, "error": f"Unknown firefox_kit_tool action: {act!r}"}

        if tname == "order_furniture":
            from .furniture_orders import place_furniture_order

            return place_furniture_order(
                app_id=clean_app,
                item_name=str(a.get("item_name") or ""),
                description=str(a.get("description") or ""),
                style_preset=str(a.get("style_preset") or "sticker_cutout"),
                layer=str(a.get("layer") or "back"),
                slot=str(a.get("slot") or "right"),
                requested_by=clean_app,
                rooms_dir=rooms_dir,
            )

        if tname == "redecorate_room":
            from .decor import (
                FURNITURE_STYLE_CATALOG,
                format_room_context_snippet,
                get_effective_furniture_catalog,
                get_unlocked_room_items,
            )
            from .rooms import load_room_decor, save_room_decor

            act = str(a.get("action") or "inspect").strip().lower()
            val = str(a.get("value") or "").strip().lower()
            decor = load_room_decor(clean_app, rooms_dir=rooms_dir)
            bond_xp = int(decor.get("room_bond_xp") or 0)
            unlocked = get_unlocked_room_items(bond_xp)
            eff_cat = {f["id"]: f for f in get_effective_furniture_catalog(app_id=clean_app, rooms_dir=rooms_dir)}
            unlocked_furn = set(unlocked["furniture"]) | {
                fid for fid, info in eff_cat.items() if info.get("category") == "custom"
            }

            if act == "inspect":
                return {
                    "ok": True,
                    "summary": format_room_context_snippet(clean_app, decor, rooms_dir=rooms_dir) or "Room mode off (empty stage).",
                    "wallpaper": decor.get("room_wallpaper", "auto"),
                    "furniture_style": decor.get("room_furniture_style", "auto"),
                    "back_decor": list(decor.get("room_back_decor") or []),
                    "fore_props": list(decor.get("room_fore_props") or []),
                    "unlocked_wallpapers": list(unlocked["wallpapers"]),
                    "unlocked_furniture_count": len(unlocked_furn),
                }
            if act == "set_wallpaper":
                if val not in unlocked["wallpapers"]:
                    return {"ok": False, "error": f"Wallpaper '{val}' is unknown or locked (unlocked: {', '.join(unlocked['wallpapers'])})."}
                decor["room_wallpaper"] = val
            elif act == "set_style":
                valid_styles = {s["id"] for s in FURNITURE_STYLE_CATALOG}
                if val not in valid_styles:
                    return {"ok": False, "error": f"Style '{val}' invalid (choose: {', '.join(sorted(valid_styles))})."}
                decor["room_furniture_style"] = val
            elif act == "toggle_room_mode":
                decor["room_mode_enabled"] = val in ("on", "true", "1", "yes", "enable") if val else (not bool(decor.get("room_mode_enabled", False)))
            elif act in ("place", "remove"):
                if val not in eff_cat:
                    return {"ok": False, "error": f"Unknown furniture ID '{val}'."}
                if act == "place" and val not in unlocked_furn:
                    return {"ok": False, "error": f"Furniture '{val}' is still locked by Bond XP."}
                pref_layer = str(a.get("layer") or eff_cat[val].get("layer") or "back").strip().lower()
                target_key = "room_fore_props" if pref_layer == "fore" else "room_back_decor"
                items = list(decor.get(target_key) or [])
                if act == "place":
                    if val not in items:
                        items.append(val)
                    decor[target_key] = items
                else:
                    decor["room_back_decor"] = [x for x in (decor.get("room_back_decor") or []) if x != val]
                    decor["room_fore_props"] = [x for x in (decor.get("room_fore_props") or []) if x != val]
            else:
                return {"ok": False, "error": f"Unknown redecorate_room action: {act!r}"}

            save_room_decor(clean_app, decor, rooms_dir=rooms_dir)
            return {
                "ok": True,
                "action": act,
                "summary": format_room_context_snippet(clean_app, decor, rooms_dir=rooms_dir) or "Room mode off.",
                "wallpaper": decor.get("room_wallpaper", "auto"),
                "furniture_style": decor.get("room_furniture_style", "auto"),
                "back_decor": list(decor.get("room_back_decor") or []),
                "fore_props": list(decor.get("room_fore_props") or []),
            }

        if tname == "screen_overlay":
            from .profiles import get_profile
            from .screen_overlay import get_default_overlay_state, render_coordinate_grid_jpeg

            ov_state = get_default_overlay_state()
            act_ov = str(a.get("action") or "status").strip().lower()
            if act_ov == "capture_screen":
                from .vision_opt import get_default_vision_session
                from .watcher import capture_desktop_screen_image

                pil_img = capture_desktop_screen_image()
                if pil_img is None:
                    return {
                        "ok": False,
                        "error": "Could not capture display (spectacle/import unavailable or denied).",
                    }
                try:
                    get_default_vision_session()._last_frames[clean_app] = pil_img.convert("RGB")
                except Exception:
                    pass
                draw_grid = bool(a.get("draw_grid", True))
                b64, orig_w, orig_h = render_coordinate_grid_jpeg(pil_img, draw_grid=draw_grid)
                return {
                    "ok": True,
                    "width": orig_w,
                    "height": orig_h,
                    "grid_overlay": draw_grid,
                    "note": (
                        "Full-screen capture attached with normalized 0.0..1.0 grid. "
                        "Use these exact (x, y) coords with screen_overlay(action='point'|'circle'|'box')."
                    ),
                    "_attach_image_b64": b64,
                    "_attach_image_mime": "image/jpeg",
                }
            if act_ov == "clear":
                return ov_state.clear()
            if act_ov == "status":
                return ov_state.status()
            speaker_nm = str(get_profile(clean_app).get("mascot_name") or clean_app)
            return ov_state.add_annotation(
                kind=act_ov,
                x=a.get("x", 0.5),
                y=a.get("y", 0.5),
                x2=a.get("x2"),
                y2=a.get("y2"),
                radius=a.get("radius", 0.045),
                label=str(a.get("label") or ""),
                color=str(a.get("color") or "cyan"),
                duration_s=a.get("duration_s", 8.0),
                speaker=speaker_nm,
            )

        if tname == "grounded_web_search":
            from .grounded_search import grounded_web_search

            return grounded_web_search(
                query=str(a.get("query") or ""),
                mode=str(a.get("mode") or "auto"),
                max_results=int(a.get("max_results") or 6),
                config=_safe_load_config(),
            )

        if tname == "jdownloader_tool":
            from .jdownloader_tool import execute_jdownloader_action

            jd_act = str(a.get("action") or "status").strip().lower()
            if jd_act.startswith("jdownloader_"):
                jd_act = jd_act[len("jdownloader_") :]
            is_write_or_launch = jd_act in ("queue_links", "create_crawljob", "delete_crawljob", "launch")
            if clean_app == "firefox" and is_write_or_launch:
                ok_lvl, lvl_err = check_bridge_action_allowed("firefox", "assisted", rooms_dir=rooms_dir)
                if not ok_lvl:
                    return {"ok": False, "error": lvl_err}
            cfg_now = _safe_load_config()
            allowed_roots = None
            if jd_act in ("queue_links", "create_crawljob"):
                st_root = ensure_storage_room(config=cfg_now).resolve()
                allowed_roots = [st_root, *get_extra_storage_dirs(config=cfg_now)]
            jd_params = {
                "text": str(a.get("text") or ""),
                "urls": list(a.get("urls") or ()),
                "package_name": str(a.get("package_name") or ""),
                "download_folder": str(a.get("download_folder") or ""),
                "auto_start": bool(a.get("auto_start", False)),
                "auto_confirm": bool(a.get("auto_confirm", False)),
                "extract_after": bool(a.get("extract_after", False)),
                "job_name": str(a.get("job_name") or ""),
                "max_packages": int(a.get("limit") or 25),
            }
            return execute_jdownloader_action(jd_act, params=jd_params, allowed_roots=allowed_roots)

        if tname == "zoom_vision_region":
            from .vision_opt import get_default_vision_session

            target_aid = str(a.get("app_id") or clean_app).strip().lower()
            res = get_default_vision_session().zoom_last(
                target_aid,
                float(a.get("x0", 0.0)),
                float(a.get("y0", 0.0)),
                float(a.get("x1", 1.0)),
                float(a.get("y1", 1.0)),
            )
            if not res.get("ok"):
                return res
            # Keep compact metadata in tool output (avoid blowing LLM text context with raw base64)
            return {
                "ok": True,
                "app_id": res["app_id"],
                "width": res["width"],
                "height": res["height"],
                "bbox_norm": res["bbox_norm"],
                "bbox_px": res["bbox_px"],
                "summary": res["summary"],
                "has_crop_b64": bool(res.get("b64")),
            }

        if tname == "configure_narrator":
            from .narrators import load_narrator_config, save_narrator_config

            act_n = str(a.get("action") or "get").strip().lower()
            if act_n == "update":
                updates = {
                    k: a[k]
                    for k in (
                        "sensors",
                        "visual_focus",
                        "audio_focus",
                        "min_visual_change_pct",
                        "min_interval_s",
                        "afk_pause_s",
                        "speak_mode",
                    )
                    if k in a
                }
                saved = save_narrator_config(clean_app, updates, rooms_dir=rooms_dir)
                return {"ok": True, "app_id": clean_app, "narrator_config": saved}
            return {"ok": True, "app_id": clean_app, "narrator_config": load_narrator_config(clean_app, rooms_dir=rooms_dir)}

        if tname == "run_shell":
            cmd = str(a.get("command") or "")
            err = _check_shell_command(cmd, clean_app)
            if err:
                return {"ok": False, "error": err}
            timeout_s = max(1, min(30, int(a.get("timeout_s") or 25)))
            if clean_app == "cachyos":
                proc = subprocess.run(
                    shlex.split(cmd),
                    cwd=str(r_root),
                    capture_output=True,
                    text=True,
                    timeout=timeout_s,
                    check=False,
                )
            else:
                proc = subprocess.run(
                    ["bash", "-lc", cmd],
                    cwd=str(r_root),
                    capture_output=True,
                    text=True,
                    timeout=timeout_s,
                    check=False,
                )
            return {
                "ok": proc.returncode == 0,
                "returncode": proc.returncode,
                "stdout": _clip(proc.stdout or "", 6000),
                "stderr": _clip(proc.stderr or "", 3000),
            }

        return {"ok": False, "error": f"Unknown tool: {tname}"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Command timed out."}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:300]}
