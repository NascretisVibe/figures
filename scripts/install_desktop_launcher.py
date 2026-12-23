#!/usr/bin/env python3
"""Lightweight XDG desktop launcher, icon, and CLI wrapper installer for Figures."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import stat
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
APP_ENTRY = REPO_ROOT / "scripts" / "figures.py"
ICON_CANDIDATES = (
    REPO_ROOT / "assets" / "icons" / "ai-desktop-companion.svg",
    REPO_ROOT / "assets" / "wilber_custom" / "idle.png",
    REPO_ROOT / "assets" / "wilber_pngtuber" / "idle.png",
    REPO_ROOT / "assets" / "antigravity_tan" / "idle.png",
)
LEGACY_DESKTOP_FILES = (
    "ai-lab-companion.desktop",
    "ai-desktop-companion.desktop",
)
LEGACY_ICON_FILES = (
    "256x256/apps/ai-lab-companion.png",
)


def _pick_icon() -> str:
    for cand in ICON_CANDIDATES:
        if cand.is_file():
            return str(cand)
    return "applications-graphics"


def _build_wrapper_script(repo_root: Path, python_bin: str) -> str:
    target = repo_root / "scripts" / "figures.py"
    if not target.is_file():
        target = repo_root / "scripts" / "wilber_companion.py"
    if not target.is_file():
        target = repo_root / "companion" / "app.py"
    return (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f'exec "{python_bin}" "{target}" "$@"\n'
    )


def _build_desktop_entry(bin_path: Path, icon_name: str, repo_root: Path) -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        "Name=Figures\n"
        "GenericName=Modular Desktop Companion\n"
        "Comment=Figures — Modular multi-app desktop companions & Kami orchestrator\n"
        f'Exec="{bin_path}"\n'
        f"Path={repo_root}\n"
        f"Icon={icon_name}\n"
        "StartupWMClass=figures\n"
        "Terminal=false\n"
        "Categories=Graphics;Utility;\n"
        "Keywords=Figures;Companion;Kami;Wilber;Kiki;Kit;CachyOS;AI;\n"
        "StartupNotify=false\n"
        "Actions=Chat;Kami;Wilber;Kit;CachyOS;\n"
        "\n"
        "[Desktop Action Chat]\n"
        "Name=Open Figures (with Chat)\n"
        f'Exec="{bin_path}"\n'
        "\n"
        "[Desktop Action Kami]\n"
        "Name=Launch Kami (Orchestrator)\n"
        f'Exec="{bin_path}" --app pepako_puppet\n'
        "\n"
        "[Desktop Action Wilber]\n"
        "Name=Launch Wilber (GIMP)\n"
        f'Exec="{bin_path}" --app gimp --mascot-only\n'
        "\n"
        "[Desktop Action Kit]\n"
        "Name=Launch Kit (Firefox)\n"
        f'Exec="{bin_path}" --app firefox --mascot-only\n'
        "\n"
        "[Desktop Action CachyOS]\n"
        "Name=Launch CachyOS-tan\n"
        f'Exec="{bin_path}" --app cachyos --mascot-only\n'
    )


def _install_icons(base: Path, dry_run: bool = False) -> tuple[str, list[str]]:
    src = Path(_pick_icon())
    installed: list[str] = []
    if not src.is_file():
        return "applications-graphics", installed

    svg_dst = base / "share" / "icons" / "hicolor" / "scalable" / "apps" / "figures.svg"
    png_dst = base / "share" / "icons" / "hicolor" / "256x256" / "apps" / "figures.png"

    if src.suffix.lower() == ".svg":
        installed.append(str(svg_dst))
        if not dry_run:
            svg_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, svg_dst)
            rsvg = shutil.which("rsvg-convert")
            if rsvg:
                png_dst.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(
                    [rsvg, "-w", "256", "-h", "256", str(src), "-o", str(png_dst)],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        if not dry_run and png_dst.is_file():
            installed.append(str(png_dst))
        elif dry_run:
            installed.append(str(png_dst))
    else:
        installed.append(str(png_dst))
        if not dry_run:
            png_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, png_dst)

    return "figures", installed


def _refresh_desktop_caches(base: Path) -> None:
    app_dir = base / "share" / "applications"
    icon_dir = base / "share" / "icons" / "hicolor"
    for cmd in (
        ["update-desktop-database", str(app_dir)],
        ["gtk-update-icon-cache", "-f", "-t", str(icon_dir)],
        ["kbuildsycoca6", "--noincremental"],
    ):
        exe = shutil.which(cmd[0])
        if not exe:
            continue
        try:
            subprocess.run(
                [exe, *cmd[1:]],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
        except Exception:
            pass


def install_launcher(prefix: Path | None = None, dry_run: bool = False) -> dict:
    is_user_home = prefix is None
    base = Path(prefix) if prefix is not None else (Path.home() / ".local")
    bin_path = base / "bin" / "ai-companion"
    figures_bin = base / "bin" / "figures"
    desktop_path = base / "share" / "applications" / "figures.desktop"
    wrapper = _build_wrapper_script(REPO_ROOT, sys.executable or "python3")
    icon_name, icons_installed = _install_icons(base, dry_run=dry_run)
    desktop = _build_desktop_entry(figures_bin, icon_name, REPO_ROOT)
    removed_legacy: list[str] = []

    if not dry_run:
        bin_path.parent.mkdir(parents=True, exist_ok=True)
        for target_bin in (bin_path, figures_bin):
            target_bin.write_text(wrapper, encoding="utf-8")
            target_bin.chmod(target_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

        desktop_path.parent.mkdir(parents=True, exist_ok=True)
        desktop_path.write_text(desktop, encoding="utf-8")
        desktop_path.chmod(desktop_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

        # Clean up stale legacy entries only when installing to the user's real ~/.local prefix
        if is_user_home:
            app_dir = base / "share" / "applications"
            icon_base = base / "share" / "icons" / "hicolor"
            for old_name in LEGACY_DESKTOP_FILES:
                old_p = app_dir / old_name
                if old_p.exists():
                    old_p.unlink()
                    removed_legacy.append(str(old_p))
            for old_rel in LEGACY_ICON_FILES:
                old_ic = icon_base / old_rel
                if old_ic.exists():
                    old_ic.unlink()
                    removed_legacy.append(str(old_ic))
            _refresh_desktop_caches(base)

    return {
        "ok": True,
        "bin": str(figures_bin),
        "legacy_bin": str(bin_path),
        "desktop": str(desktop_path),
        "icons": icons_installed,
        "removed_legacy": removed_legacy,
        "dry_run": dry_run,
    }


def uninstall_launcher(prefix: Path | None = None, dry_run: bool = False) -> dict:
    base = Path(prefix) if prefix is not None else (Path.home() / ".local")
    targets = (
        base / "bin" / "ai-companion",
        base / "bin" / "figures",
        base / "share" / "applications" / "figures.desktop",
        base / "share" / "applications" / "ai-desktop-companion.desktop",
        base / "share" / "icons" / "hicolor" / "scalable" / "apps" / "figures.svg",
        base / "share" / "icons" / "hicolor" / "256x256" / "apps" / "figures.png",
    )
    removed = []
    for p in targets:
        if p.exists():
            if not dry_run:
                p.unlink()
            removed.append(str(p))
    if not dry_run and prefix is None:
        _refresh_desktop_caches(base)
    return {"ok": True, "removed": removed, "dry_run": dry_run}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install/uninstall portable XDG desktop launcher for Figures.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--install", action="store_true", help="Install launcher, icon & CLI wrappers (default)")
    group.add_argument("--uninstall", action="store_true", help="Remove installed launcher, icon & CLI wrappers")
    parser.add_argument("--prefix", type=Path, default=None, help="Install prefix (default: ~/.local)")
    parser.add_argument("--dry-run", action="store_true", help="Print actions without writing files")
    args = parser.parse_args(argv)

    if args.uninstall:
        res = uninstall_launcher(prefix=args.prefix, dry_run=args.dry_run)
        print(f"Removed: {res['removed']}" if res["removed"] else "Nothing to remove.")
        return 0

    res = install_launcher(prefix=args.prefix, dry_run=args.dry_run)
    action = "Would install" if args.dry_run else "Installed"
    print(f"{action} CLI wrapper: {res['bin']}")
    print(f"{action} desktop entry: {res['desktop']}")
    if res.get("icons"):
        print(f"{action} icons: {', '.join(res['icons'])}")
    if res.get("removed_legacy"):
        print(f"Removed legacy: {', '.join(res['removed_legacy'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
