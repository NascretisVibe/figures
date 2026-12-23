"""Unified extension loader, permission manifest, quarantine-on-update gate, and scaffolding."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence

from shared.ai_lab.config import resolve_figures_config_dir

CORE_API_VERSION = "1.0.0"
EXTENSION_SLOTS = ("voice", "fx", "motion", "cosmetic", "app_tools")
VALID_PERMISSIONS = ("cosmetic", "voice", "fx", "motion", "bridge", "ui_patch", "tools")
DEFAULT_EXTENSIONS_DIR = resolve_figures_config_dir() / "extensions"

_STARTER_EXT_PY = '''"""Figures extension entry point for {name} ({ext_id})."""


def register_extension(host):
    """Register hooks or handlers with the Figures host (slot={slot})."""
    return {{"id": "{ext_id}", "slot": "{slot}", "ok": True}}
'''


def sanitize_extension_id(raw_id: str) -> str:
    """Normalize an extension identifier to lowercase [a-z0-9_-]."""
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", str(raw_id or "").strip().lower()).strip("_-")
    return cleaned or "custom_extension"


def _atomic_write_json(path: Path, doc: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _ext_root(extensions_dir: Optional[Path | str] = None) -> Path:
    return (
        Path(extensions_dir).expanduser().resolve()
        if extensions_dir is not None
        else Path(DEFAULT_EXTENSIONS_DIR).expanduser().resolve()
    )


def _find_manifest_paths(root: Path) -> List[Path]:
    if not root.is_dir():
        return []
    found: List[Path] = []
    seen = set()
    try:
        children = sorted(root.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return []
    for child in children:
        if not child.is_dir() or child.name.startswith("."):
            continue
        direct = child / "extension.json"
        if direct.is_file():
            rp = str(direct.resolve())
            if rp not in seen:
                seen.add(rp)
                found.append(direct)
            continue
        if child.name in EXTENSION_SLOTS:
            try:
                sub_children = sorted(child.iterdir(), key=lambda p: p.name.lower())
            except OSError:
                continue
            for sub in sub_children:
                if not sub.is_dir() or sub.name.startswith("."):
                    continue
                mf = sub / "extension.json"
                if mf.is_file():
                    rp = str(mf.resolve())
                    if rp not in seen:
                        seen.add(rp)
                        found.append(mf)
    return found


def _locate_extension_manifest(ext_id: str, root: Path) -> Optional[Path]:
    target = sanitize_extension_id(ext_id)
    for mp in _find_manifest_paths(root):
        try:
            doc = json.loads(mp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            doc = {}
        doc_id = sanitize_extension_id(doc.get("id") or mp.parent.name) if isinstance(doc, dict) else sanitize_extension_id(mp.parent.name)
        if doc_id == target:
            return mp
    return None


def discover_extensions(
    extensions_dir: Optional[Path | str] = None,
    core_version: str = CORE_API_VERSION,
    safe_mode: bool = False,
    force_enabled_ids: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Scan extensions directory and apply Safe Mode + Quarantine-on-Update gating."""
    root = _ext_root(extensions_dir)
    force_set = {sanitize_extension_id(x) for x in (force_enabled_ids or ()) if str(x).strip()}
    results: List[Dict[str, Any]] = []
    for mp in _find_manifest_paths(root):
        try:
            doc = json.loads(mp.read_text(encoding="utf-8"))
            if not isinstance(doc, dict):
                continue
        except (OSError, json.JSONDecodeError):
            continue
        ext_id = sanitize_extension_id(doc.get("id") or mp.parent.name)
        name = str(doc.get("name") or ext_id).strip()
        slot = str(doc.get("slot") or "").strip().lower()
        raw_perms = doc.get("permissions") if isinstance(doc.get("permissions"), list) else []
        perms = [str(p).strip().lower() for p in raw_perms if str(p).strip().lower() in VALID_PERMISSIONS]
        tested_ver = str(doc.get("tested_core_version") or "").strip()
        entry_rel = str(doc.get("entry") or "extension.py").strip()
        entry_path = (mp.parent / entry_rel).resolve()

        if safe_mode:
            status = "disabled_safe_mode"
            loadable = False
            reason = "Safe Mode active (all extensions paused)."
        elif slot not in EXTENSION_SLOTS:
            status = "invalid"
            loadable = False
            reason = f"Unsupported slot {slot!r}; expected one of {', '.join(EXTENSION_SLOTS)}."
        elif tested_ver != str(core_version).strip() and ext_id not in force_set:
            status = "quarantined"
            loadable = False
            reason = f"Quarantined after core update (tested on {tested_ver or 'unknown'}, core is {core_version})."
        else:
            status = "active"
            loadable = True
            reason = "" if tested_ver == str(core_version).strip() else "Force-enabled despite version mismatch."

        results.append(
            {
                "id": ext_id,
                "name": name,
                "slot": slot,
                "permissions": perms,
                "version": str(doc.get("version") or "0.1.0"),
                "description": str(doc.get("description") or ""),
                "tested_core_version": tested_ver,
                "core_version": str(core_version),
                "entry": entry_rel,
                "entry_path": str(entry_path),
                "manifest_path": str(mp),
                "ext_dir": str(mp.parent),
                "status": status,
                "loadable": loadable,
                "reason": reason,
            }
        )
    return results


def check_extension_compatibility(
    ext_id: str,
    extensions_dir: Optional[Path | str] = None,
    core_version: str = CORE_API_VERSION,
) -> Dict[str, Any]:
    """Validate extension manifest JSON, slot, permissions, and Python entry syntax."""
    root = _ext_root(extensions_dir)
    cid = sanitize_extension_id(ext_id)
    mp = _locate_extension_manifest(cid, root)
    if mp is None:
        return {
            "ok": False,
            "id": cid,
            "slot": "",
            "permissions": [],
            "tested_core_version": "",
            "core_version": str(core_version),
            "needs_approval": False,
            "errors": [f"Extension '{cid}' not found in {root}."],
            "summary": f"{cid}: not found",
        }

    errors: List[str] = []
    try:
        doc = json.loads(mp.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            errors.append("extension.json must be a JSON object.")
            doc = {}
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "id": cid,
            "slot": "",
            "permissions": [],
            "tested_core_version": "",
            "core_version": str(core_version),
            "needs_approval": False,
            "errors": [f"Invalid extension.json: {exc}"],
            "summary": f"{cid}: invalid extension.json",
        }

    slot = str(doc.get("slot") or "").strip().lower()
    if slot not in EXTENSION_SLOTS:
        errors.append(f"Invalid slot {slot!r}. Allowed: {', '.join(EXTENSION_SLOTS)}.")
    raw_perms = doc.get("permissions") if isinstance(doc.get("permissions"), list) else []
    bad_perms = [p for p in raw_perms if str(p).strip().lower() not in VALID_PERMISSIONS]
    if bad_perms:
        errors.append(f"Unknown permission(s): {', '.join(map(str, bad_perms))}.")
    perms = [str(p).strip().lower() for p in raw_perms if str(p).strip().lower() in VALID_PERMISSIONS]
    tested_ver = str(doc.get("tested_core_version") or "").strip()

    entry_rel = str(doc.get("entry") or "extension.py").strip()
    if "/" in entry_rel or "\\" in entry_rel or ".." in entry_rel:
        errors.append(f"Unsafe entry filename: {entry_rel!r}.")
    else:
        entry_path = (mp.parent / entry_rel).resolve()
        if not entry_path.is_file():
            errors.append(f"Missing entry file: {entry_rel}.")
        else:
            try:
                src = entry_path.read_text(encoding="utf-8")
                compile(src, str(entry_path), "exec")
            except SyntaxError as exc:
                errors.append(f"Syntax error in {entry_rel} line {exc.lineno}: {exc.msg}")
            except OSError as exc:
                errors.append(f"Cannot read {entry_rel}: {exc}")

    needs_approval = tested_ver != str(core_version).strip()
    ok = not errors
    summary = (
        f"{cid}: compatible ({'needs approval' if needs_approval else 'active'})"
        if ok
        else f"{cid}: {len(errors)} error(s) — {errors[0]}"
    )
    return {
        "ok": ok,
        "id": cid,
        "slot": slot,
        "permissions": perms,
        "tested_core_version": tested_ver,
        "core_version": str(core_version),
        "needs_approval": needs_approval,
        "errors": errors,
        "summary": summary,
    }


def approve_extension_for_core(
    ext_id: str,
    core_version: str = CORE_API_VERSION,
    extensions_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Check compatibility and stamp tested_core_version to release an extension from quarantine."""
    chk = check_extension_compatibility(ext_id, extensions_dir=extensions_dir, core_version=core_version)
    if not chk["ok"]:
        return chk
    root = _ext_root(extensions_dir)
    mp = _locate_extension_manifest(chk["id"], root)
    if mp is None:
        return {"ok": False, "id": chk["id"], "errors": ["Manifest disappeared during approval."], "summary": "failed"}
    doc = json.loads(mp.read_text(encoding="utf-8"))
    doc["tested_core_version"] = str(core_version).strip()
    _atomic_write_json(mp, doc)
    chk["tested_core_version"] = str(core_version).strip()
    chk["needs_approval"] = False
    chk["summary"] = f"{chk['id']}: approved for core {core_version}"
    return chk


def scaffold_extension(
    ext_id: str,
    name: str,
    slot: str,
    permissions: Optional[Sequence[str]] = None,
    extensions_dir: Optional[Path | str] = None,
    core_version: str = CORE_API_VERSION,
    description: str = "",
) -> Dict[str, Any]:
    """Create a starter extension folder under <extensions_dir>/<slot>/<ext_id>/."""
    cid = sanitize_extension_id(ext_id)
    clean_slot = str(slot or "").strip().lower()
    if clean_slot not in EXTENSION_SLOTS:
        raise ValueError(f"Unsupported extension slot: {slot!r}. Allowed: {', '.join(EXTENSION_SLOTS)}")
    if permissions is None:
        default_perm = "tools" if clean_slot == "app_tools" else clean_slot
        perms = [default_perm]
    else:
        perms = [str(p).strip().lower() for p in permissions if str(p).strip().lower() in VALID_PERMISSIONS]
    root = _ext_root(extensions_dir)
    ext_dir = root / clean_slot / cid
    ext_dir.mkdir(parents=True, exist_ok=True)

    manifest = {
        "id": cid,
        "name": str(name or cid.replace("_", " ").title()).strip(),
        "slot": clean_slot,
        "permissions": perms,
        "version": "0.1.0",
        "description": str(description or f"Custom {clean_slot} extension for Figures.").strip(),
        "tested_core_version": str(core_version).strip(),
        "entry": "extension.py",
    }
    mp = ext_dir / "extension.json"
    _atomic_write_json(mp, manifest)
    ep = ext_dir / "extension.py"
    ep.write_text(
        _STARTER_EXT_PY.format(name=manifest["name"], ext_id=cid, slot=clean_slot),
        encoding="utf-8",
    )
    return {
        "ok": True,
        "id": cid,
        "slot": clean_slot,
        "ext_dir": str(ext_dir),
        "manifest_path": str(mp),
        "entry_path": str(ep),
    }
