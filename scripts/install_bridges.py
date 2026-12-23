#!/usr/bin/env python3
"""Unified safe installer for Figures app bridges (krita, inkscape, audacity, firefox, kde, antigravity)."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from typing import Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
BRIDGES_DIR = REPO_ROOT / "bridges"
TARGETS = ("krita", "inkscape", "audacity", "firefox", "kde", "antigravity")


def _parse_targets(raw: str) -> List[str]:
    clean = str(raw or "").strip().lower()
    if clean == "all":
        return list(TARGETS)
    items = [p.strip().lower() for p in clean.split(",") if p.strip()]
    unknown = [p for p in items if p not in TARGETS]
    if unknown:
        raise ValueError(f"Unknown bridge target(s): {', '.join(unknown)}. Valid: {', '.join(TARGETS)}, all")
    return items


def _make_wrapper(bin_path: Path, script_path: Path, dry_run: bool = False) -> str:
    content = (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f'exec "{sys.executable}" "{script_path}" "$@"\n'
    )
    if not dry_run:
        bin_path.parent.mkdir(parents=True, exist_ok=True)
        bin_path.write_text(content, encoding="utf-8")
        mode = bin_path.stat().st_mode
        bin_path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(bin_path)


def _paths_for_target(target: str, home: Path) -> Dict[str, Path]:
    if target == "krita":
        pykrita = home / ".local" / "share" / "krita" / "pykrita"
        return {
            "desktop": pykrita / "figures_krita_bridge.desktop",
            "pkg_dir": pykrita / "figures_krita_bridge",
        }
    if target == "inkscape":
        ext = home / ".config" / "inkscape" / "extensions"
        return {
            "inx": ext / "figures_inkscape_sync.inx",
            "py": ext / "figures_inkscape_sync.py",
        }
    if target in ("audacity", "firefox", "kde"):
        return {
            "bin": home / ".local" / "bin" / f"figures-{target}-bridge",
        }
    if target == "antigravity":
        return {
            "plugin": home / ".gemini" / "config" / "plugins" / "antigravity-companion-bridge",
        }
    raise ValueError(f"Unknown target: {target}")


def get_bridge_status(home: Optional[Path | str] = None) -> Dict[str, bool]:
    base = Path(home).expanduser() if home is not None else Path.home()
    status: Dict[str, bool] = {}
    for target in TARGETS:
        paths = _paths_for_target(target, base)
        status[target] = all(p.exists() for p in paths.values())
    return status


def install_bridge(target: str, home: Optional[Path | str] = None, dry_run: bool = False) -> List[str]:
    base = Path(home).expanduser() if home is not None else Path.home()
    written: List[str] = []

    if target == "krita":
        src_desktop = BRIDGES_DIR / "krita" / "figures_krita_bridge.desktop"
        src_pkg = BRIDGES_DIR / "krita" / "figures_krita_bridge"
        dst = _paths_for_target("krita", base)
        if not dry_run:
            dst["desktop"].parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_desktop, dst["desktop"])
            if dst["pkg_dir"].exists():
                shutil.rmtree(dst["pkg_dir"])
            shutil.copytree(src_pkg, dst["pkg_dir"])
        written.extend([str(dst["desktop"]), str(dst["pkg_dir"])])
        return written

    if target == "inkscape":
        src_inx = BRIDGES_DIR / "inkscape" / "figures_inkscape_sync.inx"
        src_py = BRIDGES_DIR / "inkscape" / "figures_inkscape_sync.py"
        dst = _paths_for_target("inkscape", base)
        if not dry_run:
            dst["inx"].parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_inx, dst["inx"])
            shutil.copy2(src_py, dst["py"])
            dst["py"].chmod(dst["py"].stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        written.extend([str(dst["inx"]), str(dst["py"])])
        return written

    if target in ("audacity", "firefox", "kde"):
        script_map = {
            "audacity": BRIDGES_DIR / "audacity" / "figures_audacity_bridge.py",
            "firefox": BRIDGES_DIR / "firefox" / "figures_firefox_bridge.py",
            "kde": BRIDGES_DIR / "kde" / "figures_kde_bridge.py",
        }
        dst = _paths_for_target(target, base)
        written.append(_make_wrapper(dst["bin"], script_map[target], dry_run=dry_run))
        return written

    if target == "antigravity":
        helper = REPO_ROOT / "scripts" / "install_antigravity_bridge.sh"
        dst = _paths_for_target("antigravity", base)
        if not dry_run:
            if home is None and helper.is_file():
                subprocess.run([str(helper)], check=True)
            else:
                src_plugin = REPO_ROOT / "antigravity_plugin" / "antigravity-companion-bridge"
                dst["plugin"].parent.mkdir(parents=True, exist_ok=True)
                if dst["plugin"].is_symlink() or dst["plugin"].exists():
                    if dst["plugin"].is_symlink() or dst["plugin"].is_file():
                        dst["plugin"].unlink()
                    else:
                        shutil.rmtree(dst["plugin"])
                dst["plugin"].symlink_to(src_plugin)
        written.append(str(dst["plugin"]))
        return written

    raise ValueError(f"Unknown target: {target}")


def uninstall_bridge(target: str, home: Optional[Path | str] = None, dry_run: bool = False) -> List[str]:
    base = Path(home).expanduser() if home is not None else Path.home()
    removed: List[str] = []
    for path in _paths_for_target(target, base).values():
        if path.is_symlink() or path.is_file():
            removed.append(str(path))
            if not dry_run:
                path.unlink(missing_ok=True)
        elif path.is_dir():
            removed.append(str(path))
            if not dry_run:
                shutil.rmtree(path)
    return removed


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Install, inspect, or remove Figures app bridges.")
    parser.add_argument("--list", action="store_true", help="List available bridge targets.")
    parser.add_argument("--status", action="store_true", help="Show install status for each bridge.")
    parser.add_argument("--install", type=str, default="", help="Bridge target(s) (comma-separated or 'all').")
    parser.add_argument("--uninstall", type=str, default="", help="Bridge target(s) to remove (or 'all').")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing files.")
    parser.add_argument("--home", type=str, default="", help="Override HOME directory (useful for testing).")
    args = parser.parse_args(argv)

    home_override = Path(args.home).expanduser() if args.home else None

    if args.list:
        for t in TARGETS:
            print(t)
        return 0

    if args.status:
        st = get_bridge_status(home=home_override)
        for t in TARGETS:
            print(f"{t:12s} {'installed' if st[t] else 'not installed'}")
        return 0

    if args.install:
        for t in _parse_targets(args.install):
            items = install_bridge(t, home=home_override, dry_run=args.dry_run)
            prefix = "[dry-run] " if args.dry_run else ""
            print(f"{prefix}installed {t}: {', '.join(items)}")
        return 0

    if args.uninstall:
        for t in _parse_targets(args.uninstall):
            items = uninstall_bridge(t, home=home_override, dry_run=args.dry_run)
            prefix = "[dry-run] " if args.dry_run else ""
            print(f"{prefix}uninstalled {t}: {', '.join(items) or '(nothing to remove)'}")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
