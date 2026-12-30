#!/usr/bin/env python3
"""Shared offline cross-app Asset Finder for Figures (Audacity Guide & Clap-tan).

Indexes EASyKIT, Kdenlive titles/effects, Audacity macros/plugins, and any custom folders
registered by the user. Stdlib-only.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ai_lab.config import resolve_figures_config_dir

_DEFAULT_ROOTS: Tuple[Tuple[str, Path], ...] = (
    ("Kdenlive Titles", Path.home() / ".local" / "share" / "kdenlive" / "titles"),
    ("Kdenlive Effects", Path.home() / ".local" / "share" / "kdenlive" / "effects"),
    ("Audacity Macros", Path.home() / ".local" / "share" / "audacity" / "Macros"),
    ("Audacity Plugins", Path.home() / ".local" / "share" / "audacity" / "Plug-Ins"),
)


def _discover_storage_easykit_roots() -> List[Tuple[str, Path]]:
    """Dynamically locate EASyKIT folders inside configured Storage Room directories."""
    found: List[Tuple[str, Path]] = []
    seen = set()
    try:
        from ai_lab.config import load_config
        from companion.storage_room import list_all_storage_dirs

        cfg = load_config()
        for sdir in list_all_storage_dirs(config=cfg):
            if not sdir.is_dir():
                continue
            for child in sorted(sdir.iterdir()):
                if not child.is_dir():
                    continue
                if "easykit" in child.name.lower():
                    rp = str(child.resolve())
                    if rp not in seen:
                        seen.add(rp)
                        found.append(("EASyKIT", child))
                else:
                    try:
                        for sub in sorted(child.iterdir()):
                            if sub.is_dir() and "easykit" in sub.name.lower():
                                rp = str(sub.resolve())
                                if rp not in seen:
                                    seen.add(rp)
                                    found.append(("EASyKIT", sub))
                    except OSError:
                        continue
    except Exception:
        pass
    return found

_AUDIO_EXTS = frozenset({".wav", ".mp3", ".ogg", ".flac", ".m4a", ".opus"})
_IMAGE_PSD_EXTS = frozenset({".psd", ".png", ".jpg", ".jpeg", ".webp", ".svg", ".xcf"})
_FONT_EXTS = frozenset({".ttf", ".otf"})
_DOC_EXTS = frozenset({".txt", ".md", ".docx", ".pdf"})
_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_MAX_INDEX_FILES = 12000


def _roots_config_path(config_path: Optional[Path | str] = None) -> Path:
    if config_path is not None:
        return Path(config_path).expanduser()
    return resolve_figures_config_dir() / "asset_finder_roots.json"


def _load_custom_roots(config_path: Optional[Path | str] = None) -> List[Dict[str, str]]:
    cp = _roots_config_path(config_path)
    if not cp.is_file():
        return []
    try:
        raw = json.loads(cp.read_text(encoding="utf-8"))
        entries = raw.get("roots") if isinstance(raw, dict) else raw
        if not isinstance(entries, list):
            return []
        out: List[Dict[str, str]] = []
        for ent in entries:
            if isinstance(ent, dict) and ent.get("path"):
                out.append({"label": str(ent.get("label") or Path(ent["path"]).name), "path": str(ent["path"])})
        return out
    except (OSError, json.JSONDecodeError):
        return []


def _save_custom_roots(entries: Sequence[Dict[str, str]], config_path: Optional[Path | str] = None) -> Path:
    cp = _roots_config_path(config_path)
    cp.parent.mkdir(parents=True, exist_ok=True)
    tmp = cp.with_name(f".{cp.name}.tmp")
    tmp.write_text(json.dumps({"roots": list(entries)}, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, cp)
    return cp


def load_asset_roots(
    config_path: Optional[Path | str] = None,
    include_defaults: bool = True,
) -> List[Dict[str, Any]]:
    """Return all active asset roots (existing built-in defaults + persisted custom roots)."""
    roots: List[Dict[str, Any]] = []
    seen = set()

    if include_defaults:
        for label, p in list(_discover_storage_easykit_roots()) + list(_DEFAULT_ROOTS):
            ps = str(p)
            if p.is_dir() and ps not in seen:
                seen.add(ps)
                roots.append({"label": label, "path": ps, "source": "default"})

    for ent in _load_custom_roots(config_path=config_path):
        cand = Path(ent["path"]).expanduser()
        ps = str(cand)
        if ps not in seen:
            seen.add(ps)
            roots.append({"label": ent["label"], "path": ps, "source": "custom", "exists": cand.is_dir()})
    return roots


def add_asset_root(
    path: Path | str,
    label: str = "",
    config_path: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Persist a custom asset folder to asset_finder_roots.json."""
    cand = Path(path).expanduser().resolve()
    if not cand.is_dir():
        return {"ok": False, "error": f"Folder not found: {cand}"}
    entries = _load_custom_roots(config_path=config_path)
    ps = str(cand)
    for ent in entries:
        if str(Path(ent["path"]).expanduser().resolve()) == ps:
            return {"ok": True, "already_present": True, "root": ent}
    new_ent = {"label": str(label or cand.name).strip() or cand.name, "path": ps}
    entries.append(new_ent)
    _save_custom_roots(entries, config_path=config_path)
    return {"ok": True, "root": new_ent}


def remove_asset_root(
    path: Path | str,
    config_path: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Remove a custom asset folder from asset_finder_roots.json."""
    target = str(Path(path).expanduser().resolve())
    entries = _load_custom_roots(config_path=config_path)
    kept = [e for e in entries if str(Path(e["path"]).expanduser().resolve()) != target]
    if len(kept) == len(entries):
        return {"ok": False, "error": f"Custom root not found: {path}"}
    _save_custom_roots(kept, config_path=config_path)
    return {"ok": True, "removed": target}


def _classify_asset(path: Path, root_label: str) -> Optional[str]:
    ext = path.suffix.lower()
    low_parts = {p.lower() for p in path.parts}
    low_root = root_label.lower()
    if ext in _AUDIO_EXTS:
        return "audio"
    if ext == ".kdenlivetitle":
        return "title"
    if ext == ".ny":
        return "plugin"
    if ext == ".xml" and ("kdenlive" in low_root or "effects" in low_parts or "effect-templates" in low_parts):
        return "effect"
    if ext == ".txt" and ("macros" in low_parts or "audacity macro" in low_root):
        return "macro"
    if ext in _IMAGE_PSD_EXTS:
        return "image_psd"
    if ext in _FONT_EXTS:
        return "font"
    if ext in _DOC_EXTS:
        return "doc"
    return None


def index_assets(
    roots: Optional[Sequence[Dict[str, Any]]] = None,
    config_path: Optional[Path | str] = None,
    include_defaults: bool = True,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Walk configured asset roots and return (indexed_items, roots_checked)."""
    active_roots = list(roots) if roots is not None else load_asset_roots(config_path=config_path, include_defaults=include_defaults)
    items: List[Dict[str, Any]] = []
    checked: List[str] = []

    for root in active_roots:
        rpath = Path(str(root.get("path") or "")).expanduser()
        rlabel = str(root.get("label") or rpath.name)
        if not rpath.is_dir():
            continue
        checked.append(f"{rlabel}: {rpath}")
        try:
            for dirpath, dirnames, filenames in os.walk(rpath):
                dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
                dp = Path(dirpath)
                for fname in sorted(filenames):
                    if fname.startswith("."):
                        continue
                    fp = dp / fname
                    cat = _classify_asset(fp, rlabel)
                    if cat is None:
                        continue
                    try:
                        rel = str(fp.relative_to(rpath))
                        sz = fp.stat().st_size
                    except OSError:
                        continue
                    items.append(
                        {
                            "name": fname,
                            "path": str(fp),
                            "rel_path": rel,
                            "root_label": rlabel,
                            "category": cat,
                            "ext": fp.suffix.lower(),
                            "size_bytes": sz,
                        }
                    )
                    if len(items) >= _MAX_INDEX_FILES:
                        return items, checked
        except OSError:
            continue
    return items, checked


def _tokenize(text: str) -> List[str]:
    return [t for t in _TOKEN_RE.findall(str(text or "").lower().replace("-", " ").replace("_", " ")) if len(t) >= 2]


def search_assets(
    query: str = "",
    category: str = "all",
    root_label: str = "",
    limit: int = 40,
    roots: Optional[Sequence[Dict[str, Any]]] = None,
    config_path: Optional[Path | str] = None,
    include_defaults: bool = True,
) -> Dict[str, Any]:
    """Search indexed cross-app assets by filename/folder tokens, category, and root label."""
    items, checked = index_assets(roots=roots, config_path=config_path, include_defaults=include_defaults)
    q_clean = str(query or "").strip()
    q_low = q_clean.lower()
    q_tokens = _tokenize(q_low)
    c_filter = str(category or "all").strip().lower()
    r_filter = str(root_label or "").strip().lower()
    cap = max(1, min(200, int(limit or 40)))

    filtered = [
        it for it in items
        if (c_filter in ("all", "") or it["category"] == c_filter)
        and (r_filter in ("all", "") or it["root_label"].lower() == r_filter)
    ]

    if not q_tokens:
        return {
            "ok": True,
            "query": q_clean,
            "total_indexed": len(items),
            "roots_checked": checked,
            "results": filtered[:cap],
        }

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for it in filtered:
        nlow = it["name"].lower()
        rlow = it["rel_path"].lower()
        score = 0.0
        if q_low in nlow:
            score += 8.0
        elif q_low in rlow:
            score += 4.5
        for tok in dict.fromkeys(q_tokens):
            if tok in nlow:
                score += 3.2
            elif tok in rlow:
                score += 1.5
        if score > 0.0:
            scored.append((score, it))

    scored.sort(key=lambda pair: (-pair[0], pair[1]["name"].lower()))
    return {
        "ok": True,
        "query": q_clean,
        "total_indexed": len(items),
        "roots_checked": checked,
        "results": [it for _sc, it in scored[:cap]],
    }


def build_audio_preview_cmd(path: Path | str) -> Optional[List[str]]:
    """Return a safe argv command to preview an audio file using ffplay, paplay, or aplay."""
    p = str(Path(path).expanduser())
    if shutil.which("ffplay"):
        return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", p]
    if shutil.which("paplay"):
        return ["paplay", p]
    if shutil.which("aplay"):
        return ["aplay", "-q", p]
    return None


def open_asset_in_app(path: Path | str, mode: str = "folder") -> Dict[str, Any]:
    """Open an asset safely (`folder`, `gimp`, or `default`) without shell=True."""
    p = Path(path).expanduser()
    if not p.exists():
        return {"ok": False, "error": f"Asset does not exist: {p}"}
    m = str(mode or "folder").strip().lower()
    if m == "folder":
        exe = shutil.which("xdg-open")
        if not exe:
            return {"ok": False, "error": "xdg-open not found on PATH."}
        cmd = [exe, str(p.parent)]
    elif m == "gimp":
        exe = shutil.which("gimp")
        if not exe:
            return {"ok": False, "error": "gimp not found on PATH."}
        cmd = [exe, str(p)]
    else:
        exe = shutil.which("xdg-open")
        if not exe:
            return {"ok": False, "error": "xdg-open not found on PATH."}
        cmd = [exe, str(p)]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return {"ok": True, "launched": cmd}
