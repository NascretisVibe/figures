"""Guided per-companion bridge discovery, status inspection, safe install, and coach prompts."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode
import urllib.request

from .pack_manager import DEFAULT_PACKS_DIR
from .rooms import load_room_decor, save_room_decor

REPO_ROOT = Path(__file__).resolve().parents[1]

BRIDGE_ACCESS_LEVELS: Tuple[str, ...] = ("off", "read_only", "assisted", "user_mode")
BRIDGE_ACCESS_LABELS: Dict[str, str] = {
    "off": "Off (No Bridge)",
    "read_only": "Read-Only Telemetry",
    "assisted": "Assisted (Safe Actions)",
    "user_mode": "Full User Mode (Allowed Folders)",
}
_ACCESS_RANK: Dict[str, int] = {
    "off": 0,
    "read_only": 1,
    "assisted": 2,
    "user_mode": 3,
}
DEFAULT_IPC_PORT = 18421
DEFAULT_CONFIG_PATH = Path.home() / ".config" / "ai_gimp_addons" / "config.json"


def normalize_bridge_access_level(level: Any) -> str:
    """Normalize arbitrary input to a valid bridge access level (default: read_only)."""
    clean = str(level or "").strip().lower()
    return clean if clean in _ACCESS_RANK else "read_only"


def get_bridge_access_level(app_id: str, rooms_dir: Optional[Path | str] = None) -> str:
    """Read persisted per-companion bridge access level from room decor (default: read_only)."""
    clean = str(app_id or "").strip().lower()
    if not clean:
        return "read_only"
    try:
        decor = load_room_decor(clean, rooms_dir=rooms_dir)
    except Exception:
        return "read_only"
    return normalize_bridge_access_level(decor.get("bridge_access_level", "read_only"))


def set_bridge_access_level(app_id: str, level: str, rooms_dir: Optional[Path | str] = None) -> str:
    """Normalize and persist per-companion bridge access level inside room decor."""
    clean = str(app_id or "").strip().lower()
    norm = normalize_bridge_access_level(level)
    if not clean:
        return norm
    decor = load_room_decor(clean, rooms_dir=rooms_dir)
    decor["bridge_access_level"] = norm
    save_room_decor(clean, decor, rooms_dir=rooms_dir)
    return norm


def check_bridge_action_allowed(
    app_id: str,
    required_level: str,
    rooms_dir: Optional[Path | str] = None,
) -> Tuple[bool, str]:
    """Check whether ``app_id`` bridge access level permits an action requiring ``required_level``."""
    current = get_bridge_access_level(app_id, rooms_dir=rooms_dir)
    needed = normalize_bridge_access_level(required_level)
    if _ACCESS_RANK[current] >= _ACCESS_RANK[needed]:
        return True, ""
    cur_label = BRIDGE_ACCESS_LABELS.get(current, current)
    need_label = BRIDGE_ACCESS_LABELS.get(needed, needed)
    return (
        False,
        f"Bridge action blocked for '{app_id}': current access level is '{cur_label}', "
        f"but this action requires '{need_label}'. Change it in Settings -> Extensions & Bridges or Bridge Setup.",
    )


def _resolve_ipc_port(port: Optional[int] = None) -> int:
    if port is not None:
        try:
            p = int(port)
            if 1 <= p <= 65535:
                return p
        except (TypeError, ValueError):
            pass
    for env_key in ("FIGURES_PORT", "AGY_COMPANION_PORT"):
        raw = (os.environ.get(env_key) or "").strip()
        if raw:
            try:
                p = int(raw)
                if 1 <= p <= 65535:
                    return p
            except ValueError:
                pass
    try:
        if DEFAULT_CONFIG_PATH.is_file():
            doc = json.loads(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(doc, dict) and "companion_port" in doc:
                p = int(doc["companion_port"])
                if 1 <= p <= 65535:
                    return p
    except Exception:
        pass
    return DEFAULT_IPC_PORT


def dispatch_bridge_action(
    app_id: str,
    action: str,
    params: Optional[Dict[str, Any]] = None,
    wait_for_result: bool = True,
    timeout_s: float = 8.0,
    port: Optional[int] = None,
    instance_id: str = "",
) -> Dict[str, Any]:
    """Queue a bridge action on localhost Figures IPC and optionally wait for its result."""
    clean_app = str(app_id or "").strip().lower()
    clean_action = str(action or "").strip()
    if not clean_app or not clean_action:
        return {"ok": False, "error": "Missing app_id or action."}
    base = f"http://127.0.0.1:{_resolve_ipc_port(port)}"
    body = {
        "app": clean_app,
        "action": clean_action,
        "params": dict(params) if isinstance(params, dict) else {},
        "instance_id": str(instance_id or "").strip(),
    }
    try:
        req = urllib.request.Request(
            f"{base}/queue-action",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            queued_doc = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return {"ok": False, "error": f"Could not reach Figures IPC (/queue-action): {exc}"}

    queued = queued_doc.get("queued") if isinstance(queued_doc, dict) else None
    aid = str((queued or {}).get("action_id") or "")
    if not wait_for_result:
        return {"ok": bool(queued_doc.get("ok")), "action_id": aid, "queued": queued}
    if not aid:
        return {"ok": False, "error": "Figures IPC did not return an action_id."}

    wait_cap = max(0.2, min(12.0, float(timeout_s or 8.0)))
    qs = urlencode({"action_id": aid, "wait_s": f"{wait_cap:.2f}"})
    try:
        with urllib.request.urlopen(f"{base}/action-result?{qs}", timeout=wait_cap + 1.5) as resp:
            res_doc = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return {"ok": False, "error": f"Timed out waiting for bridge action result: {exc}", "action_id": aid}

    if isinstance(res_doc, dict) and res_doc.get("found") and isinstance(res_doc.get("result"), dict):
        result_payload = dict(res_doc["result"])
        result_payload.setdefault("ok", True)
        result_payload.setdefault("action_id", aid)
        return result_payload
    return {
        "ok": False,
        "error": "Bridge action timed out (is the live bridge/watcher running?)",
        "action_id": aid,
    }

BRIDGE_GUIDES: Dict[str, Dict[str, Any]] = {
    "firefox": {
        "target": "firefox_webext",
        "title": "Kit Firefox WebExtension Bridge",
        "kind": "manual_webext",
        "bridge_subdir": "firefox_webext",
        "manifest_rel": "manifest.json",
        "helper_url": "about:debugging#/runtime/this-firefox",
        "auto_installable": False,
        "summary": "Sends privacy-tiered tab digests, optional Visual Mode screenshots/page assets, and allowlisted tab/ext/theme/UI actions via 127.0.0.1:18421. Supports Regular + Developer Edition side by side.",
        "manual_steps": [
            "Fastest Permanent (Firefox Developer Edition / Nightly / ESR / LibreWolf): Set xpinstall.signatures.required=false in about:config, click 'Pack Permanent .xpi', and install dist/figures-kit-bridge.xpi via about:addons -> Install Add-on From File…",
            "Permanent (Firefox Release 162+): Click 'Pack Permanent .xpi', submit once on addons.mozilla.org/developers choosing 'On your own' (unlisted self-signing), download the signed .xpi, and install via about:addons.",
            "Side-by-Side Instances: Install in BOTH Regular and Dev Edition — edit each popup's Instance Label, then pick your target instance below (or leave on Auto).",
            "Visual Mode & UI Actions: Toggle 'Visual Mode' to auto-attach tab screenshots, or click 'Capture Tab Screenshot'. Toggle 'Allow agentic page UI actions' to let Kit click/type/scroll safely.",
            "Temporary single-session test: Open about:debugging#/runtime/this-firefox -> Load Temporary Add-on… -> pick manifest.json.",
        ],
    },
    "gimp": {
        "target": "gimp",
        "title": "Wilber GIMP 3.2 Bridge",
        "kind": "external_repo",
        "bridge_subdir": "",
        "manifest_rel": "",
        "helper_url": "https://github.com/NascretisVibe/ai_gimp_addons",
        "auto_installable": False,
        "summary": "Connects GIMP 3.2 to Figures over 127.0.0.1:18421 via the companion ai_gimp_addons plugin suite.",
        "manual_steps": [
            "Ensure ai_gimp_addons is installed in GIMP 3.2's plug-ins folder.",
            "Launch GIMP and open Filters -> AI Lab -> Sync State to Wilber.",
            "Check that status flips to Live inside Figures.",
        ],
    },
    "krita": {
        "target": "krita",
        "title": "Kiki Krita 5/6 pykrita Bridge",
        "kind": "auto_install",
        "bridge_subdir": "krita",
        "manifest_rel": "figures_krita_bridge.desktop",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Copies the pykrita extension into ~/.local/share/krita/pykrita/ for live canvas/layer sync.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install krita).",
            "Open Krita -> Settings -> Configure Krita -> Python Plugin Manager.",
            "Enable 'Figures Krita Bridge' and restart Krita.",
        ],
    },
    "inkscape": {
        "target": "inkscape",
        "title": "Inkscape Vector Sync Bridge",
        "kind": "auto_install",
        "bridge_subdir": "inkscape",
        "manifest_rel": "figures_inkscape_sync.inx",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs a read-only SVG inspection extension into ~/.config/inkscape/extensions/.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install inkscape).",
            "Restart Inkscape and open Extensions -> Figures -> Sync State to Companion.",
        ],
    },
    "audacity": {
        "target": "audacity",
        "title": "Audacity mod-script-pipe Bridge",
        "kind": "auto_install",
        "bridge_subdir": "audacity",
        "manifest_rel": "figures_audacity_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-audacity-bridge (mod-script-pipe + .aup3 fallback, Audio Finder, Nyquist v4 & Macro starter packs, WAV diagnostics, Shared Asset Finder, and Audacity Labels -> Kdenlive Guides bridge).",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install audacity).",
            "In Audacity: Edit -> Preferences -> Modules -> enable mod-script-pipe, then restart Audacity.",
            "Enable installed Nyquist plugins once via Tools -> Plugin Manager -> Rescan, and inspect Macros in Tools -> Macro Manager.",
        ],
    },
    "kde": {
        "target": "kde",
        "title": "KDE Plasma / Kameleon Bridge",
        "kind": "auto_install",
        "bridge_subdir": "kde",
        "manifest_rel": "figures_kde_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-kde-bridge to sync kdeglobals and Kameleon snapshot status.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install kde).",
            "Run figures-kde-bridge once (or on login) to report Plasma theme state to Figures.",
        ],
    },
    "cachyos": {
        "target": "cachyos",
        "title": "CachyOS Live System Telemetry Bridge",
        "kind": "auto_install",
        "bridge_subdir": "cachyos",
        "manifest_rel": "figures_cachyos_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-cachyos-bridge for read-only RAM/disk/CPU/temp/uptime/update telemetry.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install cachyos).",
            "Click 'Sync Now' or 'Start Live Watcher' to stream live system health to Cachy-tan.",
            "Any proposed OS commands always open a visible terminal confirmation dialog (never silent sudo/root).",
        ],
    },
    "lmms": {
        "target": "lmms",
        "title": "LMMS Project (.mmp / .mmpz) Bridge",
        "kind": "auto_install",
        "bridge_subdir": "lmms",
        "manifest_rel": "figures_lmms_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-lmms-bridge to inspect BPM, tracks, instruments, FX mixer channels, and allowed-folder edits/renders.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install lmms).",
            "Save a project in LMMS (.mmp or .mmpz), then click 'Sync Now' or 'Start Live Watcher'.",
        ],
    },
    "godot": {
        "target": "godot",
        "title": "Godot 4 Project & Scene Bridge",
        "kind": "auto_install",
        "bridge_subdir": "godot",
        "manifest_rel": "figures_godot_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-godot-bridge plus live addons/figures_bridge/ EditorPlugin for real-time scene/selection telemetry and safe assisted Godot actions.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install godot).",
            "Ask Godette to run 'install_editor_plugin' (copies addons/figures_bridge/ into your project and enables it in project.godot).",
            "Open or reload the project in Godot 4, then click 'Sync Now' or 'Start Live Watcher'.",
        ],
    },
    "snap": {
        "target": "snap",
        "title": "Snap! XML Project Bridge",
        "kind": "auto_install",
        "bridge_subdir": "snap",
        "manifest_rel": "figures_snap_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-snap-bridge to inspect exported Snap! XML sprites, variables, scripts, and custom blocks.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install snap).",
            "In Snap!, use File -> Export project... (.xml) into Downloads/Documents, then click 'Sync Now' or 'Start Live Watcher'.",
        ],
    },
    "scratch": {
        "target": "scratch",
        "title": "Scratch 3.0 & TurboWarp Bridge (.sb3 + Electron CDP)",
        "kind": "auto_install",
        "bridge_subdir": "scratch",
        "manifest_rel": "figures_scratch_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": (
            "Installs ~/.local/bin/figures-scratch-bridge and figures-scratch-launch to inspect/build runnable .sb3 "
            "games and drive Flatpak edu.mit.Scratch live via Electron CDP (127.0.0.1:9229) without hijacking your mouse."
        ),
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install scratch).",
            "Launch Scratch via ~/.local/bin/figures-scratch-launch (adds --remote-debugging-port=9229).",
            "Click 'Sync Now' or 'Start Live Watcher' so Scratch Cat can inspect, build, and push .sb3 projects live.",
        ],
    },
    "libtas": {
        "target": "libtas",
        "title": "LibTAS Movie (.ltm) Bridge",
        "kind": "auto_install",
        "bridge_subdir": "libtas",
        "manifest_rel": "figures_libtas_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-libtas-bridge to inspect, slice, create, and non-destructively patch LibTAS .ltm movie archives.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install libtas).",
            "Ask TAS-chan to inspect or slice any .ltm file (patches write *_edited.ltm without overwriting originals).",
        ],
    },
    "blender": {
        "target": "blender",
        "title": "Blender (.blend Header + Live Addon) Bridge",
        "kind": "auto_install",
        "bridge_subdir": "blender",
        "manifest_rel": "figures_blender_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-blender-bridge and copies figures_blender_addon.py into Blender's addons folder for live scene/polycount telemetry.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install blender).",
            "Enable 'Figures Bridge (Suzanne)' in Blender Edit -> Preferences -> Add-ons.",
        ],
    },
    "kdenlive": {
        "target": "kdenlive",
        "title": "Kdenlive Project (.kdenlive MLT XML) Bridge",
        "kind": "auto_install",
        "bridge_subdir": "kdenlive",
        "manifest_rel": "figures_kdenlive_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-kdenlive-bridge for .kdenlive MLT XML inspection (tracks, missing media, guides, active filters), offline Semantic Effect Finder, <effectgroup> preset builder, and .kdenlivetitle crawl generator (plus EAS/YTP Practice tracks).",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install kdenlive).",
            "Open Clap-tan's Effect Finder to search all installed effects or install EAS CRT / Radio / YTP starter presets.",
            "Try the Kdenlive EAS Scenarios and YTP & Experimental Chaos tracks inside Practice!",
        ],
    },
    "ide_git": {
        "target": "ide_git",
        "title": "IDE / GitHub Copilot Peer & MCP Bridge",
        "kind": "auto_install",
        "bridge_subdir": "ide_git",
        "manifest_rel": "figures_ide_git_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-ide_git-bridge & figures-mcp-server so GitHub Copilot / IDEs share live git telemetry and bidirectional MCP peer handoffs.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install ide_git,figures_mcp).",
            "Ask Pearl Mona for the mcpServers JSON snippet to connect GitHub Copilot or Antigravity.",
        ],
    },
    "obsidian": {
        "target": "obsidian",
        "title": "Obsidian Markdown Vault Librarian Bridge",
        "kind": "auto_install",
        "bridge_subdir": "obsidian",
        "manifest_rel": "figures_obsidian_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-obsidian-bridge to audit Obsidian vaults, broken [[wikilinks]], orphan notes, frontmatter, and daily notes.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install obsidian).",
            "Ask Onyx to audit your Obsidian vault or check today's daily note.",
        ],
    },
    "video_player": {
        "target": "video_player",
        "title": "Unified Video Study Bridge (mpv IPC + Haruna / VLC MPRIS2)",
        "kind": "auto_install",
        "bridge_subdir": "video_player",
        "manifest_rel": "figures_video_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-video_player-bridge to control mpv JSON IPC or Haruna/VLC MPRIS2 and log [HH:MM:SS] study bookmarks.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install video_player).",
            "Launch mpv with --input-ipc-server=/tmp/figures-mpv.sock (or open Haruna/VLC) and ask Reel-chan to bookmark timestamps.",
        ],
    },
    "libresprite": {
        "target": "libresprite",
        "title": "LibreSprite / Aseprite Pixel Art Bridge (Pixie)",
        "kind": "auto_install",
        "bridge_subdir": "libresprite",
        "manifest_rel": "figures_libresprite_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-libresprite-bridge to inspect .ase/.aseprite files, check pixel hygiene, and export spritesheets via LibreSprite CLI.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install libresprite).",
            "Open a sprite in LibreSprite/Aseprite and ask Pixie to inspect layers, tags, or export a packed sheet.",
        ],
    },
    "steam": {
        "target": "steam",
        "title": "Steam Library, Proton & Workshop Bridge (Delivery Girl)",
        "kind": "auto_install",
        "bridge_subdir": "steam",
        "manifest_rel": "figures_steam_bridge.py",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Installs ~/.local/bin/figures-steam-bridge for multi-library VDF/ACF inspection, Proton-CachyOS/GE mapping, Workshop mod tracking, backlog roulette, and safe appid launch helpers (zero token reads).",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install steam).",
            "Ask Delivery Girl for a backlog roulette pick, Proton launch flags, or a Workshop check.",
        ],
    },
    "antigravity": {
        "target": "antigravity",
        "title": "Antigravity Hook Bridge Plugin",
        "kind": "auto_install",
        "bridge_subdir": "",
        "manifest_rel": "",
        "helper_url": "",
        "auto_installable": True,
        "summary": "Symlinks the Antigravity live companion bridge plugin under ~/.gemini/config/plugins/.",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_antigravity_bridge.sh).",
            "Reload Antigravity plugins if already running.",
        ],
    },
}


def _guide_key(app_id: str) -> str:
    clean = str(app_id or "").strip().lower()
    if clean.startswith("kde_"):
        return "kde"
    if clean.startswith("antigravity"):
        return "antigravity"
    if clean == "turbowarp":
        return "scratch"
    if clean == "github_copilot":
        return "ide_git"
    return clean


def resolve_bridge_source_dir(
    app_id: str,
    repo_root: Optional[Path | str] = None,
    packs_dir: Optional[Path | str] = None,
) -> Optional[Path]:
    """Locate a companion's bridge folder inside ``repo_root/bridges`` or installed pack ``extras/bridges``."""
    gkey = _guide_key(app_id)
    guide = BRIDGE_GUIDES.get(gkey)
    if not guide:
        return None
    sub = guide.get("bridge_subdir") or ""
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    p_dir = Path(packs_dir) if packs_dir is not None else DEFAULT_PACKS_DIR

    if gkey == "antigravity":
        cand_repo = root / "antigravity_plugin" / "antigravity-companion-bridge"
        if cand_repo.is_dir():
            return cand_repo
        cand_pack = p_dir / "antigravity_tan" / "extras" / "antigravity_plugin" / "antigravity-companion-bridge"
        if cand_pack.is_dir():
            return cand_pack
        return None

    if not sub:
        return None

    candidates = [
        root / "bridges" / sub,
        p_dir / str(app_id or "").strip().lower() / "extras" / "bridges" / sub,
        p_dir / gkey / "extras" / "bridges" / sub,
    ]
    if gkey == "kde":
        for alias in ("kde_konqi", "kde_kori", "kde_katie"):
            candidates.append(p_dir / alias / "extras" / "bridges" / sub)
    for cand in candidates:
        if cand.is_dir():
            return cand
    return None


def _gimp_plugin_installed(home: Path) -> bool:
    markers = ("wilber", "ai_gimp", "ai-lab")
    for ver in ("3.2", "3.0", "2.99"):
        plugins_dir = home / ".config" / "GIMP" / ver / "plug-ins"
        if not plugins_dir.is_dir():
            continue
        try:
            for entry in plugins_dir.iterdir():
                nm = entry.name.lower()
                if any(m in nm for m in markers):
                    return True
        except OSError:
            continue
    return False


def _bridge_diagnostic(gkey: str, home: Path) -> str:
    if gkey == "krita":
        has_qt = False
        qt_name = ""
        for mod in ("PyQt6", "PyQt5"):
            try:
                if importlib.util.find_spec(mod) is not None:
                    has_qt = True
                    qt_name = mod
                    break
            except Exception:
                continue
        if has_qt:
            return f"{qt_name} ready (pykrita active) + .kra watcher available"
        return "PyQt6 not installed — install python-pyqt6 for live pykrita, or use the built-in zero-PyQt6 .kra Live Watcher"
    if gkey == "audacity":
        cfg_candidates = (
            home / ".config" / "audacity" / "audacity.cfg",
            home / ".audacity-data" / "audacity.cfg",
        )
        for cfg_p in cfg_candidates:
            if not cfg_p.is_file():
                continue
            try:
                txt = cfg_p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if "mod-script-pipe=1" in txt.replace(" ", ""):
                return "mod-script-pipe=1 enabled in audacity.cfg"
            return "mod-script-pipe not enabled in audacity.cfg (Edit -> Preferences -> Modules)"
        return "audacity.cfg not found yet (.aup3 fallback watcher ready)"
    if gkey == "gimp":
        if _gimp_plugin_installed(home):
            return "Wilber / ai_gimp_addons plugin detected in GIMP plug-ins folder"
        return "External plugin not detected in ~/.config/GIMP/*/plug-ins"
    if gkey == "cachyos":
        return "Read-only /proc + statvfs telemetry; OS commands always require terminal or PolicyKit confirmation"
    if gkey == "lmms":
        if shutil.which("lmms"):
            return "lmms binary ready (native CLI + .mmp/.mmpz watcher)"
        if shutil.which("flatpak"):
            return "Native lmms not on PATH (checking Flatpak io.lmms.LMMS on render; .mmp/.mmpz inspection works standalone)"
        return "lmms binary not found on PATH (.mmp/.mmpz inspection works standalone)"
    if gkey == "godot":
        gb = shutil.which("godot") or shutil.which("godot4")
        if gb:
            return f"Godot binary ready ({gb}) + projects.cfg/.tscn watcher"
        return "godot binary not on PATH (project.godot/.tscn read-only inspection works standalone)"
    if gkey == "snap":
        return "Watches exported Snap! .xml files in ~/Downloads and ~/Documents"
    if gkey == "scratch":
        has_fp = bool(shutil.which("flatpak"))
        cdp_up = False
        try:
            with urllib.request.urlopen("http://127.0.0.1:9229/json", timeout=0.35) as _r:
                cdp_up = _r.status == 200
        except Exception:
            cdp_up = False
        fp_txt = "Flatpak ready" if has_fp else "flatpak not found"
        cdp_txt = "CDP :9229 LIVE" if cdp_up else "CDP :9229 offline (use figures-scratch-launch)"
        return f"{fp_txt} · {cdp_txt} · .sb3 compiler/inspector"
    if gkey == "libtas":
        lb = shutil.which("libTAS")
        return f"libTAS ready ({lb}) + .ltm movie tools" if lb else "libTAS binary not on PATH (.ltm inspection works standalone)"
    if gkey == "blender":
        bb = shutil.which("blender")
        return f"Blender ready ({bb}) + .blend reader & live addon" if bb else "blender binary not on PATH (.blend header reader works standalone)"
    if gkey == "kdenlive":
        kb = shutil.which("kdenlive")
        return f"Kdenlive ready ({kb}) + .kdenlive MLT XML inspector" if kb else "kdenlive binary not on PATH (.kdenlive XML inspection works standalone)"
    if gkey == "ide_git":
        gb = shutil.which("git")
        return f"git ready ({gb}) + Figures MCP stdio server" if gb else "git not on PATH (MCP server works standalone)"
    if gkey == "obsidian":
        ob = shutil.which("obsidian")
        return f"Obsidian ready ({ob}) + Markdown/YAML vault bridge" if ob else "obsidian binary not on PATH (Markdown vault inspection works standalone)"
    if gkey == "video_player":
        found = [p for p in ("mpv", "haruna", "vlc") if shutil.which(p)]
        return f"Players ready ({', '.join(found)}) + mpv IPC / MPRIS2" if found else "No mpv/haruna/vlc found on PATH (bookmarks still work)"
    if gkey == "libresprite":
        found = [p for p in ("libresprite", "aseprite") if shutil.which(p)]
        return f"Pixel editor ready ({', '.join(found)}) + native .ase parser" if found else "No libresprite/aseprite on PATH (.ase/.png inspection still works)"
    if gkey == "steam":
        sb = shutil.which("steam")
        return f"Steam ready ({sb}) + VDF/Proton/Workshop bridge" if sb else "steam binary not on PATH (local VDF manifest inspection still works)"
    return ""


def _is_installed_on_system(gkey: str, home: Path) -> bool:
    if gkey == "gimp":
        return _gimp_plugin_installed(home)
    if gkey == "krita":
        p = home / ".local" / "share" / "krita" / "pykrita"
        return (p / "figures_krita_bridge.desktop").exists() and (p / "figures_krita_bridge").exists()
    if gkey == "inkscape":
        p = home / ".config" / "inkscape" / "extensions"
        return (p / "figures_inkscape_sync.inx").exists() and (p / "figures_inkscape_sync.py").exists()
    if gkey in ("audacity", "kde", "cachyos", "firefox", "lmms", "godot", "snap", "scratch", "libtas", "blender", "kdenlive", "ide_git", "obsidian", "video_player", "libresprite", "steam"):
        return (home / ".local" / "bin" / f"figures-{gkey}-bridge").exists()
    if gkey == "antigravity":
        return (home / ".gemini" / "config" / "plugins" / "antigravity-companion-bridge").exists()
    return False


def inspect_bridge_setup(
    app_id: str,
    repo_root: Optional[Path | str] = None,
    packs_dir: Optional[Path | str] = None,
    home: Optional[Path | str] = None,
    live_state: Optional[Dict[str, Any]] = None,
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Inspect installation & live readiness of the bridge for ``app_id``."""
    clean = str(app_id or "").strip().lower()
    gkey = _guide_key(clean)
    guide = BRIDGE_GUIDES.get(gkey)
    if not guide:
        return {
            "app_id": clean,
            "title": f"{clean or 'Companion'} (No External Bridge Required)",
            "has_bridge": False,
            "kind": "none",
            "status": "not_required",
            "auto_installable": False,
            "can_watch": False,
            "access_level": get_bridge_access_level(clean, rooms_dir=rooms_dir),
            "diagnostic": "",
            "source_dir": "",
            "manifest_path": "",
            "helper_url": "",
            "summary": "This companion works standalone inside Figures without an external app bridge.",
            "manual_steps": [],
        }

    base_home = Path(home).expanduser() if home is not None else Path.home()
    src_dir = resolve_bridge_source_dir(clean, repo_root=repo_root, packs_dir=packs_dir)
    manifest_rel = guide.get("manifest_rel") or ""
    manifest_path = str((src_dir / manifest_rel)) if (src_dir and manifest_rel and (src_dir / manifest_rel).exists()) else ""
    installed = _is_installed_on_system(gkey, base_home)
    is_live = isinstance(live_state, dict) and bool(live_state)
    can_watch = resolve_bridge_script_cmd(
        clean,
        repo_root=repo_root,
        packs_dir=packs_dir,
        home=base_home,
    ) is not None

    if is_live:
        status = "live"
    elif guide["kind"] == "manual_webext":
        status = "manual_required" if src_dir is not None else "pack_missing"
    elif guide["kind"] == "external_repo":
        status = "installed" if installed else "external_guide"
    elif installed:
        status = "installed"
    elif src_dir is None:
        status = "pack_missing"
    else:
        status = "not_installed"

    return {
        "app_id": clean,
        "bridge_key": gkey,
        "title": guide["title"],
        "has_bridge": True,
        "kind": guide["kind"],
        "status": status,
        "auto_installable": bool(guide["auto_installable"] and src_dir is not None),
        "can_watch": can_watch,
        "access_level": get_bridge_access_level(clean, rooms_dir=rooms_dir),
        "diagnostic": _bridge_diagnostic(gkey, base_home),
        "source_dir": str(src_dir) if src_dir else "",
        "manifest_path": manifest_path,
        "helper_url": str(guide.get("helper_url") or ""),
        "summary": guide["summary"],
        "manual_steps": list(guide["manual_steps"]),
    }


def list_all_bridge_setups(
    app_ids: Optional[List[str]] = None,
    repo_root: Optional[Path | str] = None,
    packs_dir: Optional[Path | str] = None,
    home: Optional[Path | str] = None,
    app_states: Optional[Dict[str, Any]] = None,
    rooms_dir: Optional[Path | str] = None,
) -> List[Dict[str, Any]]:
    """Return structured setup info for every known bridged companion."""
    targets = (
        app_ids
        if app_ids is not None
        else [
            "firefox",
            "gimp",
            "krita",
            "inkscape",
            "audacity",
            "lmms",
            "godot",
            "snap",
            "scratch",
            "libtas",
            "blender",
            "kdenlive",
            "github_copilot",
            "obsidian",
            "video_player",
            "libresprite",
            "kde_konqi",
            "cachyos",
            "antigravity_tan",
        ]
    )
    states = app_states or {}
    return [
        inspect_bridge_setup(
            aid,
            repo_root=repo_root,
            packs_dir=packs_dir,
            home=home,
            live_state=states.get(aid) if isinstance(states.get(aid), dict) else None,
            rooms_dir=rooms_dir,
        )
        for aid in targets
    ]


def _ensure_krita_plugin_enabled(home: Path) -> None:
    """Non-destructively set [python] enable_figures_krita_bridge=true in kritarc."""
    kritarc = home / ".config" / "kritarc"
    key_line = "enable_figures_krita_bridge=true"
    if not kritarc.exists():
        kritarc.parent.mkdir(parents=True, exist_ok=True)
        kritarc.write_text(f"[python]\n{key_line}\n", encoding="utf-8")
        return
    raw = kritarc.read_text(encoding="utf-8")
    lines = raw.splitlines()
    out: List[str] = []
    in_python = False
    saw_python = False
    wrote_key = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_python and not wrote_key:
                out.append(key_line)
                wrote_key = True
            in_python = stripped.lower() == "[python]"
            if in_python:
                saw_python = True
            out.append(line)
            continue
        if in_python and stripped.lower().startswith("enable_figures_krita_bridge="):
            out.append(key_line)
            wrote_key = True
            continue
        out.append(line)
    if in_python and not wrote_key:
        out.append(key_line)
        wrote_key = True
    if not saw_python:
        if out and out[-1].strip():
            out.append("")
        out.append("[python]")
        out.append(key_line)
    new_text = "\n".join(out) + "\n"
    if new_text != raw:
        kritarc.write_text(new_text, encoding="utf-8")


def _write_cli_wrapper(bin_path: Path, script_path: Path) -> None:
    bin_path.parent.mkdir(parents=True, exist_ok=True)
    bin_path.write_text(
        f"#!/usr/bin/env bash\nset -euo pipefail\nexec \"{sys.executable}\" \"{script_path}\" \"$@\"\n",
        encoding="utf-8",
    )
    bin_path.chmod(bin_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def run_auto_bridge_install(
    app_id: str,
    repo_root: Optional[Path | str] = None,
    packs_dir: Optional[Path | str] = None,
    home: Optional[Path | str] = None,
) -> Tuple[bool, str]:
    """Install a bridge automatically when supported; return ``(ok, message)``."""
    info = inspect_bridge_setup(app_id, repo_root=repo_root, packs_dir=packs_dir, home=home)
    gkey = info.get("bridge_key") or _guide_key(app_id)
    if not info.get("has_bridge"):
        return False, "No external bridge is needed for this companion."
    if info["kind"] == "manual_webext":
        return (
            False,
            f"Manual browser step required: open {info['helper_url']} and load {info['manifest_path'] or 'manifest.json'}.",
        )
    if not info["auto_installable"]:
        return False, f"Bridge source not found or external install required ({info['helper_url'] or info['status']})."

    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    base_home = Path(home).expanduser() if home is not None else Path.home()
    installer = root / "scripts" / "install_bridges.py"
    if installer.is_file() and home is None:
        proc = subprocess.run(
            [sys.executable, str(installer), "--install", gkey],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if proc.returncode == 0:
            return True, (proc.stdout or f"Installed {info['title']}.").strip()
        return False, (proc.stderr or proc.stdout or f"Installer exited {proc.returncode}").strip()

    # Fallback direct copy from resolved pack/repo extras directory (works inside clean repo!).
    src = Path(info["source_dir"])
    try:
        if gkey == "krita":
            dst = base_home / ".local" / "share" / "krita" / "pykrita"
            dst.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / "figures_krita_bridge.desktop", dst / "figures_krita_bridge.desktop")
            pkg_dst = dst / "figures_krita_bridge"
            if pkg_dst.exists():
                shutil.rmtree(pkg_dst)
            shutil.copytree(src / "figures_krita_bridge", pkg_dst)
            _ensure_krita_plugin_enabled(base_home)
            return True, f"Installed Krita bridge to {dst} (enabled in kritarc)."
        if gkey == "inkscape":
            dst = base_home / ".config" / "inkscape" / "extensions"
            dst.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / "figures_inkscape_sync.inx", dst / "figures_inkscape_sync.inx")
            py_dst = dst / "figures_inkscape_sync.py"
            shutil.copy2(src / "figures_inkscape_sync.py", py_dst)
            py_dst.chmod(py_dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            return True, f"Installed Inkscape bridge to {dst}."
        if gkey in ("audacity", "kde", "cachyos", "firefox", "lmms", "godot", "snap", "scratch", "libtas", "blender", "kdenlive", "ide_git", "obsidian", "video_player", "libresprite", "steam"):
            script_name = "figures_video_bridge.py" if gkey == "video_player" else f"figures_{gkey}_bridge.py"
            bin_path = base_home / ".local" / "bin" / f"figures-{gkey}-bridge"
            script_src = src / script_name
            if gkey == "firefox":
                ff_src = root / "bridges" / "firefox" / "figures_firefox_bridge.py"
                if ff_src.is_file():
                    script_src = ff_src
            _write_cli_wrapper(bin_path, script_src)
            if gkey == "ide_git":
                mcp_src = root / "bridges" / "figures_mcp" / "figures_mcp_server.py"
                if mcp_src.is_file():
                    _write_cli_wrapper(base_home / ".local" / "bin" / "figures-mcp-server", mcp_src)
            if gkey == "blender":
                try:
                    from bridges.blender.figures_blender_bridge import install_blender_addon

                    install_blender_addon(blender_config_dir=base_home / ".config" / "blender")
                except Exception:
                    pass
            return True, f"Installed {gkey} bridge wrapper at {bin_path}."
        if gkey == "antigravity":
            dst = base_home / ".gemini" / "config" / "plugins" / "antigravity-companion-bridge"
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.is_symlink() or dst.is_file():
                dst.unlink()
            elif dst.exists():
                shutil.rmtree(dst)
            dst.symlink_to(src)
            return True, f"Linked Antigravity bridge plugin at {dst}."
    except Exception as exc:
        return False, f"Auto-install failed: {exc}"
    return False, "Unsupported bridge target."


def resolve_bridge_script_cmd(
    app_id: str,
    repo_root: Optional[Path | str] = None,
    packs_dir: Optional[Path | str] = None,
    home: Optional[Path | str] = None,
    once: bool = False,
    port: Optional[int] = None,
) -> Optional[List[str]]:
    """Build a safe CLI command for scriptable/watcher bridges across all current companions."""
    gkey = _guide_key(app_id)
    if gkey not in ("kde", "audacity", "cachyos", "krita", "inkscape", "firefox", "lmms", "godot", "snap", "scratch", "libtas", "blender", "kdenlive", "ide_git", "obsidian", "video_player", "libresprite", "steam"):
        return None
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    p_dir = Path(packs_dir) if packs_dir is not None else DEFAULT_PACKS_DIR
    base_home = Path(home).expanduser() if home is not None else Path.home()
    wrapper = base_home / ".local" / "bin" / f"figures-{gkey}-bridge"

    script_candidates: List[Path] = []
    if gkey == "krita":
        script_candidates = [
            root / "bridges" / "krita" / "figures_krita_watcher.py",
            p_dir / "krita" / "extras" / "bridges" / "krita" / "figures_krita_watcher.py",
        ]
    elif gkey == "inkscape":
        script_candidates = [
            root / "bridges" / "inkscape" / "figures_inkscape_sync.py",
            p_dir / "inkscape" / "extras" / "bridges" / "inkscape" / "figures_inkscape_sync.py",
        ]
    elif gkey == "firefox":
        script_candidates = [
            root / "bridges" / "firefox" / "figures_firefox_bridge.py",
            p_dir / "firefox" / "extras" / "bridges" / "firefox" / "figures_firefox_bridge.py",
        ]
    else:
        src_dir = resolve_bridge_source_dir(app_id, repo_root=repo_root, packs_dir=packs_dir)
        if src_dir is not None:
            sname = "figures_video_bridge.py" if gkey == "video_player" else f"figures_{gkey}_bridge.py"
            script_candidates = [src_dir / sname]

    script_path = next((p for p in script_candidates if p.is_file()), None)
    if script_path is not None:
        cmd = [sys.executable, str(script_path)]
    elif gkey not in ("krita", "inkscape") and wrapper.is_file():
        cmd = [str(wrapper)]
    else:
        return None

    if gkey == "kde":
        cmd.extend(["--app", "all"])
        if once:
            cmd.append("--once")
    elif gkey == "inkscape":
        cmd.append("--once" if once else "--watch")
    else:
        if once:
            cmd.append("--once")

    if port is not None and int(port) > 0:
        cmd.extend(["--port", str(int(port))])
    return cmd


def run_bridge_sync_once(
    app_id: str,
    port: Optional[int] = None,
    repo_root: Optional[Path | str] = None,
    packs_dir: Optional[Path | str] = None,
    home: Optional[Path | str] = None,
    timeout: float = 8.0,
) -> Tuple[bool, str]:
    """Run a single read-only bridge sync command and return ``(ok, message)``."""
    cmd = resolve_bridge_script_cmd(
        app_id,
        repo_root=repo_root,
        packs_dir=packs_dir,
        home=home,
        once=True,
        port=port,
    )
    if not cmd:
        return False, "Bridge script not found (install bridge or pack first)."
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=max(1.0, float(timeout)),
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"Sync failed: {exc}"
    if proc.returncode == 0:
        return True, "Synced live bridge state to Figures."
    detail = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()
    return False, f"Sync exited {proc.returncode}: {detail[:200]}"


def build_bridge_guidance_prompt(info: Dict[str, Any]) -> str:
    """Create a concise user prompt asking the companion or Kami to guide bridge installation."""
    steps = "\n".join(f"{i}. {s}" for i, s in enumerate(info.get("manual_steps") or (), start=1))
    path_line = info.get("manifest_path") or info.get("source_dir") or info.get("helper_url") or "(not found locally)"
    return (
        f"Help me set up the bridge '{info.get('title')}' (current status: {info.get('status')}).\n"
        f"Bridge path/URL: {path_line}\n"
        f"Known steps:\n{steps}\n"
        "Walk me through it briefly and clearly, highlighting any manual click I need to do."
    )


_LOCAL_STATIC_SERVERS: Dict[str, Tuple[Any, int]] = {}


def _serve_local_dir_once(target_dir: Path) -> int:
    """Serve ``target_dir`` read-only on 127.0.0.1:0 in a daemon thread (cached per folder)."""
    import functools
    import http.server
    import threading

    key = str(target_dir.resolve())
    cached = _LOCAL_STATIC_SERVERS.get(key)
    if cached is not None:
        return cached[1]

    class _QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return None

    handler = functools.partial(_QuietHandler, directory=key)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = int(httpd.server_address[1])
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    _LOCAL_STATIC_SERVERS[key] = (httpd, port)
    return port


def _find_local_snap_html(config: Optional[Dict[str, Any]] = None) -> Optional[Path]:
    from .storage_room import list_all_storage_dirs

    for base in list_all_storage_dirs(config=config):
        if not base.is_dir():
            continue
        direct = base / "snap.html"
        if direct.is_file():
            return direct
        try:
            for child in sorted(base.iterdir()):
                if child.is_dir() and child.name.lower().startswith("snap"):
                    cand = child / "snap.html"
                    if cand.is_file():
                        return cand
        except OSError:
            continue
    return None


def _find_local_lmms_appimage(config: Optional[Dict[str, Any]] = None) -> Optional[Path]:
    from .storage_room import list_all_storage_dirs

    for base in list_all_storage_dirs(config=config):
        if not base.is_dir():
            continue
        try:
            for cand in sorted(base.glob("*LMMS*.AppImage")) + sorted(base.glob("*lmms*.AppImage")):
                if cand.is_file():
                    return cand
        except OSError:
            continue
    return None


def _find_copilot_appimage(
    config: Optional[Dict[str, Any]] = None,
    home: Optional[Path | str] = None,
) -> List[Path]:
    """Locate the GitHub Copilot desktop AppImage across storage room, ~/Applications and .desktop entries."""
    base_home = Path(home).expanduser() if home is not None else Path.home()
    dirs: List[Path] = []
    sdir = str((config or {}).get("companion_storage_room_dir") or "").strip()
    if sdir:
        dirs.append(Path(sdir))
    dirs.extend(
        [
            base_home / "Applications",
            base_home / ".local" / "bin",
            base_home / "Downloads",
            base_home / "Desktop",
        ]
    )
    found: List[Path] = []
    seen = set()
    for d in dirs:
        try:
            if not d.is_dir():
                continue
            for item in sorted(d.glob("*Copilot*.AppImage")):
                key = str(item)
                if item.is_file() and key not in seen:
                    seen.add(key)
                    found.append(item)
        except OSError:
            continue
    if found:
        return found
    for desk in (
        base_home / ".local" / "share" / "applications" / "GitHub_Copilot.desktop",
        base_home / ".local" / "share" / "applications" / "github-copilot.desktop",
    ):
        try:
            if not desk.is_file():
                continue
            text = desk.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line in text.splitlines():
            key, _, val = line.partition("=")
            if key.strip() in ("X-CachyOS-PI-AppImage", "Exec"):
                cand = val.strip().split()[0].strip('"') if val.strip() else ""
                p = Path(cand)
                if cand and p.is_file() and p.suffix.lower() == ".appimage" and str(p) not in seen:
                    seen.add(str(p))
                    found.append(p)
    return found


def resolve_app_launch_spec(
    app_id: str,
    config: Optional[Dict[str, Any]] = None,
    home: Optional[Path | str] = None,
) -> Optional[Dict[str, Any]]:
    """Return a safe launch specification for ``app_id`` (binary, Flatpak, local Snap! HTML, or URL)."""
    clean = str(app_id or "").strip().lower()
    base_home = Path(home).expanduser() if home is not None else Path.home()

    if clean == "scratch":
        launcher = base_home / ".local" / "bin" / "figures-scratch-launch"
        if launcher.is_file():
            return {"kind": "cmd", "label": "Scratch (CDP :9229)", "cmd": [str(launcher)]}
        if shutil.which("flatpak"):
            return {
                "kind": "cmd",
                "label": "Scratch Flatpak (CDP :9229)",
                "cmd": ["flatpak", "run", "edu.mit.Scratch", "--remote-debugging-port=9229"],
            }
        return None

    if clean == "snap":
        snap_html = _find_local_snap_html(config=config)
        if snap_html is not None:
            return {
                "kind": "static_html",
                "label": f"Local Snap! ({snap_html.parent.name})",
                "html_path": str(snap_html),
            }
        return {
            "kind": "url",
            "label": "Snap! Web IDE",
            "url": "https://snap.berkeley.edu/snap/snap.html",
        }

    if clean == "turbowarp":
        for bin_name in ("turbowarp-desktop", "turbowarp"):
            exe = shutil.which(bin_name)
            if exe:
                return {"kind": "cmd", "label": "TurboWarp Desktop", "cmd": [exe]}
        if shutil.which("flatpak"):
            return {"kind": "cmd", "label": "TurboWarp Flatpak", "cmd": ["flatpak", "run", "org.turbowarp.TurboWarp"]}
        return {"kind": "url", "label": "TurboWarp Web IDE", "url": "https://turbowarp.org/"}

    if clean == "godot":
        for bin_name in ("godot", "godot4"):
            exe = shutil.which(bin_name)
            if exe:
                return {"kind": "cmd", "label": "Godot 4", "cmd": [exe]}
        if shutil.which("flatpak"):
            return {"kind": "cmd", "label": "Godot Flatpak", "cmd": ["flatpak", "run", "org.godotengine.Godot"]}
        return None

    if clean == "lmms":
        exe = shutil.which("lmms")
        if exe:
            return {"kind": "cmd", "label": "LMMS", "cmd": [exe]}
        appimg = _find_local_lmms_appimage(config=config)
        if appimg is not None:
            return {"kind": "cmd", "label": f"LMMS ({appimg.name})", "cmd": [str(appimg)]}
        if shutil.which("flatpak"):
            return {"kind": "cmd", "label": "LMMS Flatpak", "cmd": ["flatpak", "run", "io.lmms.LMMS"]}
        return None

    native_map = {
        "gimp": ("gimp", "org.gimp.GIMP"),
        "krita": ("krita", "org.kde.krita"),
        "inkscape": ("inkscape", "org.inkscape.Inkscape"),
        "audacity": ("audacity", "org.audacityteam.Audacity"),
        "firefox": ("firefox", "org.mozilla.firefox"),
        "libtas": ("libTAS", "com.github.c0r73x.libTAS"),
        "blender": ("blender", "org.blender.Blender"),
        "kdenlive": ("kdenlive", "org.kde.kdenlive"),
        "obsidian": ("obsidian", "md.obsidian.Obsidian"),
        "libresprite": ("libresprite", "com.github.libresprite.LibreSprite"),
        "steam": ("steam", "com.valvesoftware.Steam"),
    }
    if clean == "video_player":
        mpv_bin = shutil.which("mpv")
        if mpv_bin:
            return {
                "kind": "cmd",
                "label": "mpv (IPC)",
                "cmd": [mpv_bin, "--input-ipc-server=/tmp/figures-mpv.sock", "--idle=yes", "--force-window=yes"],
            }
        for alt in ("haruna", "vlc"):
            exe = shutil.which(alt)
            if exe:
                return {"kind": "cmd", "label": alt.title(), "cmd": [exe]}
        return None
    if clean == "github_copilot":
        appimages = _find_copilot_appimage(config=config, home=base_home)
        if appimages:
            return {"kind": "cmd", "label": appimages[0].name, "cmd": [str(appimages[0])]}
        for alt in ("github-copilot", "code", "codium"):
            exe = shutil.which(alt)
            if exe:
                return {"kind": "cmd", "label": alt, "cmd": [exe]}
        return None
    if clean in native_map:
        bin_name, fp_id = native_map[clean]
        exe = shutil.which(bin_name)
        if exe:
            return {"kind": "cmd", "label": clean.title(), "cmd": [exe]}
        if shutil.which("flatpak"):
            return {"kind": "cmd", "label": f"{clean.title()} Flatpak", "cmd": ["flatpak", "run", fp_id]}
    return None


def launch_companion_app(
    app_id: str,
    config: Optional[Dict[str, Any]] = None,
    home: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Launch the target desktop application for ``app_id`` (detached, non-blocking)."""
    spec = resolve_app_launch_spec(app_id, config=config, home=home)
    if spec is None:
        return {"ok": False, "error": f"No launcher found for '{app_id}'."}
    try:
        kind = spec["kind"]
        if kind == "static_html":
            hp = Path(spec["html_path"])
            port = _serve_local_dir_once(hp.parent)
            url = f"http://127.0.0.1:{port}/{hp.name}"
            subprocess.Popen(
                ["xdg-open", url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return {"ok": True, "label": spec["label"], "url": url, "message": f"Opened {spec['label']} at {url}"}
        if kind == "url":
            url = spec["url"]
            subprocess.Popen(
                ["xdg-open", url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return {"ok": True, "label": spec["label"], "url": url, "message": f"Opened {spec['label']} ({url})"}
        cmd = list(spec["cmd"])
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {"ok": True, "label": spec["label"], "pid": proc.pid, "message": f"Launched {spec['label']} (PID {proc.pid})"}
    except OSError as exc:
        return {"ok": False, "error": f"Failed to launch {spec.get('label', app_id)}: {exc}"}
