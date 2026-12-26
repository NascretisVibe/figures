"""Shared companion Storage Room, per-companion download dirs, drive discovery, and system map reader."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Callable, Dict, List, Optional

_PSEUDO_FS_TYPES = frozenset(
    {
        "tmpfs",
        "devtmpfs",
        "efivarfs",
        "squashfs",
        "overlay",
        "proc",
        "sysfs",
        "cgroup",
        "cgroup2",
        "autofs",
        "nsfs",
        "fusectl",
        "debugfs",
        "tracefs",
        "securityfs",
        "pstore",
        "ramfs",
        "configfs",
    }
)
_SAFE_ID_RE = re.compile(r"[^a-z0-9_-]+")


def _clean_app_id(app_id: str) -> str:
    return _SAFE_ID_RE.sub("_", str(app_id or "shared").strip().lower()).strip("_-") or "shared"


def get_storage_root(config: Optional[Dict[str, Any]] = None) -> Path:
    """Resolve the active Storage Room root directory (configured big drive or default Downloads dir)."""
    raw = str((config or {}).get("companion_storage_room_dir") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / "Downloads" / "Figures_Storage"


def get_extra_storage_dirs(config: Optional[Dict[str, Any]] = None) -> List[Path]:
    """Return deduplicated existing extra storage directories from ``companion_extra_storage_dirs``."""
    raw = (config or {}).get("companion_extra_storage_dirs")
    if not isinstance(raw, (list, tuple)):
        return []
    out: List[Path] = []
    seen: set[str] = set()
    for entry in raw:
        s = str(entry or "").strip()
        if not s:
            continue
        p = Path(s).expanduser()
        try:
            rp = p.resolve()
        except OSError:
            continue
        key = str(rp)
        if key not in seen and rp.is_dir():
            seen.add(key)
            out.append(rp)
    return out


def list_all_storage_dirs(config: Optional[Dict[str, Any]] = None) -> List[Path]:
    """Return ``[primary_storage_root, *extra_storage_dirs]`` deduplicated."""
    out: List[Path] = []
    seen: set[str] = set()
    for cand in [get_storage_root(config=config), *get_extra_storage_dirs(config=config)]:
        try:
            rp = cand.resolve()
        except OSError:
            rp = cand
        key = str(rp)
        if key not in seen:
            seen.add(key)
            out.append(rp)
    return out


def ensure_storage_room(
    app_id: Optional[str] = None,
    config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Path]:
    """Ensure the Storage Room (and optional per-companion subdirs) exist and return their Paths."""
    root = get_storage_root(config=config)
    shared = root / "shared"
    root.mkdir(parents=True, exist_ok=True)
    shared.mkdir(parents=True, exist_ok=True)
    out: Dict[str, Path] = {
        "root": root,
        "shared": shared,
        "system_map_json": root / "system_map.json",
        "system_map_md": root / "system_map.md",
    }
    if app_id:
        cid = _clean_app_id(app_id)
        comp_dir = root / "companions" / cid
        dl_dir = comp_dir / "downloads"
        assets_dir = comp_dir / "assets"
        dl_dir.mkdir(parents=True, exist_ok=True)
        assets_dir.mkdir(parents=True, exist_ok=True)
        out["companion_dir"] = comp_dir
        out["downloads_dir"] = dl_dir
        out["assets_dir"] = assets_dir
    return out


def get_companion_download_dir(
    app_id: str,
    config: Optional[Dict[str, Any]] = None,
) -> Path:
    """Return (creating if needed) the dedicated download directory for ``app_id``."""
    return ensure_storage_room(app_id=app_id, config=config)["downloads_dir"]


def discover_mounted_drives(
    runner: Optional[Callable[..., Any]] = None,
) -> List[Dict[str, Any]]:
    """List writable non-pseudo mounted drives sorted with largest non-root drives first."""
    exec_fn = runner or subprocess.run
    try:
        res = exec_fn(
            ["df", "-B1", "-PT"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if res is None or res.returncode != 0 or not res.stdout:
        return []

    seen_fs: set[tuple[str, str]] = set()
    drives: List[Dict[str, Any]] = []
    # For shared btrfs subvolumes on the same device, keep the shortest/root-most mount (e.g. '/').
    by_dev: Dict[str, Dict[str, Any]] = {}
    for line in res.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 7:
            continue
        fs, fstype, total_s, used_s, avail_s, pct, mount = (
            parts[0],
            parts[1].lower(),
            parts[2],
            parts[3],
            parts[4],
            parts[5],
            " ".join(parts[6:]),
        )
        if fstype in _PSEUDO_FS_TYPES or fs in ("none", "udev"):
            continue
        if mount.startswith("/boot") or mount.startswith("/sys") or mount.startswith("/proc"):
            continue
        try:
            total_b = int(total_s)
            used_b = int(used_s)
            avail_b = int(avail_s)
        except ValueError:
            continue
        if total_b <= 0:
            continue
        key = (fs, mount)
        if key in seen_fs:
            continue
        seen_fs.add(key)

        writable = os.access(mount, os.W_OK) if os.path.isdir(mount) else False
        entry: Dict[str, Any] = {
            "fs": fs,
            "fstype": fstype,
            "mount": mount,
            "total_gb": round(total_b / (1024**3), 1),
            "used_gb": round(used_b / (1024**3), 1),
            "avail_gb": round(avail_b / (1024**3), 1),
            "use_pct": pct,
            "writable": bool(writable),
            "suggested_storage_dir": str(Path(mount) / "Figures_Storage"),
        }
        prev = by_dev.get(fs)
        if prev is None:
            by_dev[fs] = entry
        elif mount == "/" or (prev["mount"] != "/" and len(mount) < len(prev["mount"])):
            by_dev[fs] = entry

    drives = list(by_dev.values())
    drives.sort(
        key=lambda d: (
            0 if (d["writable"] and d["mount"] != "/") else (1 if d["writable"] else 2),
            -float(d["avail_gb"]),
            -float(d["total_gb"]),
            d["mount"],
        )
    )
    return drives


def read_system_map_markdown(
    config: Optional[Dict[str, Any]] = None,
    max_chars: int = 4500,
) -> str:
    """Read the cached CachyOS-tan system map Markdown if present."""
    candidates = [
        get_storage_root(config=config) / "system_map.md",
        Path.home() / ".config" / "ai_gimp_addons" / "system_map.md",
    ]
    for cand in candidates:
        if cand.is_file():
            try:
                txt = cand.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            if txt:
                if max_chars > 0 and len(txt) > max_chars:
                    return txt[:max_chars] + "\n... [truncated]"
                return txt
    return ""


def is_full_access_enabled(
    config: Optional[Dict[str, Any]] = None,
    room_privacy: Optional[Dict[str, Any]] = None,
) -> bool:
    """Return True if opt-in full filesystem access mode is enabled globally or for the room."""
    return bool((config or {}).get("companion_full_access_mode", False)) or bool(
        (room_privacy or {}).get("full_access", False)
    )


def stash_file_to_storage(
    src_path: str | Path,
    app_id: str,
    config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Safely copy a dropped file into ``<storage_root>/companions/<app_id>/downloads/`` without overwriting."""
    src = Path(src_path).expanduser()
    if not src.is_file():
        return {"ok": False, "error": f"Source file not found: {src}"}
    dest_dir = get_companion_download_dir(app_id, config=config)
    dest = dest_dir / src.name
    if dest.exists():
        stem = src.stem
        suf = src.suffix
        n = 2
        while (dest_dir / f"{stem}_{n}{suf}").exists():
            n += 1
        dest = dest_dir / f"{stem}_{n}{suf}"
    try:
        shutil.copy2(src, dest)
    except OSError as exc:
        return {"ok": False, "error": str(exc)[:220]}
    return {
        "ok": True,
        "source": str(src),
        "dest": str(dest),
        "downloads_dir": str(dest_dir),
        "bytes": dest.stat().st_size,
    }
