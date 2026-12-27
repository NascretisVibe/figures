"""Read-only discovery, symlink installation, and per-companion resolution of custom Google Fonts."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Dict, Iterable, Optional, Tuple

from .speech import DEFAULT_EXTERNAL_AUDIO_ROOT, resolve_external_audio_root

DEFAULT_FONTS_INSTALL_DIR = Path.home() / ".local" / "share" / "fonts" / "ai_lab_companion"
FONT_EXTENSIONS = (".ttf", ".otf")

DEFAULT_COMPANION_FONTS: Dict[str, Tuple[str, int]] = {
    "gimp": ("Coiny", 11),
    "krita": ("Playpen Sans", 11),
    "antigravity_tan": ("Offside", 11),
    "antigravity": ("Offside", 11),
    "antigravity_neon_agent": ("Offside", 11),
    "antigravity_carbon": ("Major Mono Display", 10),
    "kde_kori": ("Noto Sans", 11),
    "kde_konqi": ("Noto Sans", 11),
    "kde_katie": ("Noto Sans", 11),
}


def _fallback_family_from_filename(path: Path) -> str:
    stem = path.stem.split("-")[0].split("_")[0]
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", stem).strip()
    return spaced or path.stem


def _query_font_family(font_path: Path, fc_query_bin: Optional[str]) -> str:
    if fc_query_bin:
        try:
            proc = subprocess.run(
                [fc_query_bin, "--format=%{family[0]}\n", str(font_path)],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                first = proc.stdout.strip().splitlines()[0].strip()
                if first:
                    return first
        except (OSError, subprocess.SubprocessError):
            pass
    return _fallback_family_from_filename(font_path)


def discover_external_fonts(external_root: Optional[Path] = None) -> Dict[str, Path]:
    """Scan ``external_root`` (e.g. ``~/Desktop/other stuff``) read-only for ``.ttf/.otf`` fonts."""
    root = resolve_external_audio_root(external_root)
    if not root.is_dir():
        return {}

    fc_query_bin = shutil.which("fc-query")
    font_files = sorted(
        (
            p
            for p in root.rglob("*")
            if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in FONT_EXTENSIONS
        ),
        key=lambda p: (1 if "static" in p.parts else 0, len(p.parts), p.name.lower()),
    )

    families: Dict[str, Path] = {}
    for fpath in font_files:
        fam = _query_font_family(fpath, fc_query_bin)
        if fam and fam not in families:
            families[fam] = fpath
    return families


def install_font_symlinks(
    font_map: Dict[str, Path],
    target_dir: Optional[Path] = None,
    run_fc_cache: bool = True,
) -> int:
    """Symlink discovered font files into ``~/.local/share/fonts/ai_lab_companion/`` idempotently."""
    dest_dir = Path(target_dir) if target_dir is not None else DEFAULT_FONTS_INSTALL_DIR
    if not font_map:
        return 0
    dest_dir.mkdir(parents=True, exist_ok=True)

    changed = 0
    for _family, src_path in sorted(font_map.items()):
        src = Path(src_path)
        if not src.is_file():
            continue
        link_path = dest_dir / src.name
        if link_path.is_symlink():
            try:
                if link_path.resolve() == src.resolve():
                    continue
            except OSError:
                pass
            link_path.unlink(missing_ok=True)
        elif link_path.exists():
            continue
        os.symlink(str(src.resolve()), str(link_path))
        changed += 1

    if changed > 0 and run_fc_cache:
        fc_cache = shutil.which("fc-cache")
        if fc_cache:
            try:
                subprocess.run(
                    [fc_cache, "-f", str(dest_dir)],
                    capture_output=True,
                    text=True,
                    timeout=12,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                pass
    return changed


def resolve_bubble_font(
    app_id: str,
    decor: Optional[Dict[str, object]] = None,
    available_families: Optional[Iterable[str]] = None,
) -> Tuple[str, int]:
    """Return ``(font_family, font_size)`` honoring explicit ``room_decor`` overrides."""
    d = decor if isinstance(decor, dict) else {}
    explicit = str(d.get("bubble_font") or "").strip()
    raw_size = d.get("bubble_font_size")
    clean = (app_id or "gimp").strip().lower()

    if explicit:
        size = int(raw_size) if raw_size else 11
        return explicit, max(8, min(22, size))

    default_fam, default_sz = DEFAULT_COMPANION_FONTS.get(clean, ("", 10))
    avail = {str(f) for f in (available_families or ())}
    if default_fam and (not avail or default_fam in avail):
        return default_fam, default_sz

    size = int(raw_size) if raw_size else 10
    return "", max(8, min(22, size))


def prune_broken_font_symlinks(
    target_dir: Optional[Path] = None,
    run_fc_cache: bool = True,
) -> int:
    """Remove dangling symlinks from the companion fonts install dir and optionally refresh fontconfig."""
    dest_dir = Path(target_dir) if target_dir is not None else DEFAULT_FONTS_INSTALL_DIR
    if not dest_dir.is_dir():
        return 0
    removed = 0
    for entry in list(dest_dir.iterdir()):
        if entry.is_symlink() and not entry.exists():
            entry.unlink(missing_ok=True)
            removed += 1
    if removed > 0 and run_fc_cache:
        fc_cache = shutil.which("fc-cache")
        if fc_cache:
            try:
                subprocess.run(
                    [fc_cache, "-f", str(dest_dir)],
                    capture_output=True,
                    text=True,
                    timeout=12,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                pass
    return removed


def sync_companion_fonts(external_root: Optional[Path] = None, target_dir: Optional[Path] = None) -> Dict[str, Path]:
    """Prune broken links, discover external Google Fonts, and symlink them into fontconfig."""
    dest_dir = Path(target_dir) if target_dir is not None else DEFAULT_FONTS_INSTALL_DIR
    pruned = prune_broken_font_symlinks(target_dir=dest_dir, run_fc_cache=False)
    fonts = discover_external_fonts(external_root=external_root)
    installed = install_font_symlinks(fonts, target_dir=dest_dir, run_fc_cache=False) if fonts else 0
    if (pruned > 0 or installed > 0) and dest_dir.is_dir():
        fc_cache = shutil.which("fc-cache")
        if fc_cache:
            try:
                subprocess.run(
                    [fc_cache, "-f", str(dest_dir)],
                    capture_output=True,
                    text=True,
                    timeout=12,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                pass
    return fonts
