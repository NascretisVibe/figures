"""Guided per-companion bridge discovery, status inspection, safe install, and coach prompts."""

from __future__ import annotations

from pathlib import Path
import shutil
import stat
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

from .pack_manager import DEFAULT_PACKS_DIR

REPO_ROOT = Path(__file__).resolve().parents[1]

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
        "summary": "Installs ~/.local/bin/figures-audacity-bridge (uses mod-script-pipe with .aup3 fallback).",
        "manual_steps": [
            "Click 'Auto-Install Bridge' (or run scripts/install_bridges.py --install audacity).",
            "In Audacity: Edit -> Preferences -> Modules -> enable mod-script-pipe, then restart Audacity.",
            "Run figures-audacity-bridge to stream track status to Figures.",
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


def _is_installed_on_system(gkey: str, home: Path) -> bool:
    if gkey == "krita":
        p = home / ".local" / "share" / "krita" / "pykrita"
        return (p / "figures_krita_bridge.desktop").exists() and (p / "figures_krita_bridge").exists()
    if gkey == "inkscape":
        p = home / ".config" / "inkscape" / "extensions"
        return (p / "figures_inkscape_sync.inx").exists() and (p / "figures_inkscape_sync.py").exists()
    if gkey in ("audacity", "kde"):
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

    if is_live:
        status = "live"
    elif guide["kind"] == "manual_webext":
        status = "manual_required" if src_dir is not None else "pack_missing"
    elif guide["kind"] == "external_repo":
        status = "external_guide"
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
) -> List[Dict[str, Any]]:
    """Return structured setup info for every known bridged companion."""
    targets = app_ids if app_ids is not None else ["firefox", "gimp", "krita", "inkscape", "audacity", "kde_konqi", "antigravity_tan"]
    states = app_states or {}
    return [
        inspect_bridge_setup(
            aid,
            repo_root=repo_root,
            packs_dir=packs_dir,
            home=home,
            live_state=states.get(aid) if isinstance(states.get(aid), dict) else None,
        )
        for aid in targets
    ]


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
            return True, f"Installed Krita bridge to {dst}."
        if gkey == "inkscape":
            dst = base_home / ".config" / "inkscape" / "extensions"
            dst.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / "figures_inkscape_sync.inx", dst / "figures_inkscape_sync.inx")
            py_dst = dst / "figures_inkscape_sync.py"
            shutil.copy2(src / "figures_inkscape_sync.py", py_dst)
            py_dst.chmod(py_dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            return True, f"Installed Inkscape bridge to {dst}."
        if gkey in ("audacity", "kde"):
            script_name = f"figures_{gkey}_bridge.py"
            bin_path = base_home / ".local" / "bin" / f"figures-{gkey}-bridge"
            _write_cli_wrapper(bin_path, src / script_name)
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
    """Build a safe CLI command for read-only KDE or Audacity bridges (installed wrapper or source script)."""
    gkey = _guide_key(app_id)
    if gkey not in ("kde", "audacity"):
        return None
    base_home = Path(home).expanduser() if home is not None else Path.home()
    wrapper = base_home / ".local" / "bin" / f"figures-{gkey}-bridge"
    src_dir = resolve_bridge_source_dir(app_id, repo_root=repo_root, packs_dir=packs_dir)
    script_path = (src_dir / f"figures_{gkey}_bridge.py") if src_dir is not None else None
    if script_path is not None and script_path.is_file():
        cmd = [sys.executable, str(script_path)]
    elif wrapper.is_file():
        cmd = [str(wrapper)]
    else:
        return None
    if gkey == "kde":
        cmd.extend(["--app", "all"])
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
