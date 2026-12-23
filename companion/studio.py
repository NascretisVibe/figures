"""UI-agnostic Companion Studio & Manager backend (shared by GTK UI and Kami tools)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .pack_manager import DEFAULT_PACKS_DIR, discover_external_packs, sanitize_pack_id
from .profiles import CHARACTER_DIR_CANDIDATES, get_profile, list_profile_ids
from .rooms import DEFAULT_ROOMS_DIR, ensure_room, get_room_dir, load_room_decor, save_room_decor

EDITABLE_FILES = (
    "pack.json",
    "character.json",
    "rig.json",
    "mini_app.json",
    "interactions.json",
    "sprite_engine.py",
    "room_decor.json",
)

STARTER_CUSTOM_ENGINE_TEMPLATE = '''"""Custom Figures sprite engine for {mascot_name} ({app_id})."""

import math
from shared.ai_lab.sprite_engines import SpriteEngineBase


class {class_name}(SpriteEngineBase):
    engine_id = "{engine_id}"
    label = "{label}"
    uses_rig = True

    def __init__(self):
        super().__init__()
        self._phase = 0.0
        self._poke_energy = 0.0
        self._vel_x = 0.0

    def reset(self):
        self._phase = 0.0
        self._poke_energy = 0.0
        self._vel_x = 0.0

    def step(self, dt, state_machine, rig=None):
        dt = max(0.0, min(0.1, float(dt)))
        self._phase += dt * 3.2
        self._poke_energy *= math.exp(-dt * 4.5)
        self._vel_x *= math.exp(-dt * 6.0)

    def inject_motion(self, dx, dy, dt=0.033):
        self._vel_x = max(-1.0, min(1.0, float(dx) * 0.02))

    def poke(self, fx=0.0, fy=-120.0):
        self._poke_energy = min(1.5, self._poke_energy + 0.85)
        self._vel_x += 0.25 if float(fx) >= 0.0 else -0.25

    def solve_rig(self, rig, state_machine, target_w=None, target_h=None, anchor_x=0.0, anchor_y=0.0):
        parts = list((rig or {{}}).get("parts") or ())
        if not parts:
            return []
        cw, ch = (rig or {{}}).get("canvas_size") or [512, 512]
        tw = float(target_w or cw)
        th = float(target_h or ch)
        sx = tw / max(1.0, float(cw))
        sy = th / max(1.0, float(ch))
        mood = str(getattr(state_machine, "mood", "idle") or "idle")
        bob = math.sin(self._phase) * (5.0 + self._poke_energy * 8.0)
        sway = math.sin(self._phase * 0.5) * 0.04 + self._vel_x * 0.14
        out = []
        for idx, part in enumerate(sorted(parts, key=lambda p: p.get("z", 0))):
            pid = str(part.get("id") or f"part_{{idx}}")
            piv = part.get("pivot") or [0.5, 0.5]
            att = part.get("attach") or [0.5, 0.5]
            sfiles = part.get("state_files") if isinstance(part.get("state_files"), dict) else {{}}
            active_file = sfiles.get(mood) or sfiles.get("idle") or part.get("file") or ""
            px = float(anchor_x) + (float(att[0]) - 0.5) * tw
            py = float(anchor_y) + (float(att[1]) - 1.0) * th + bob * (0.4 if pid == "torso" else 1.0)
            out.append(
                {{
                    "id": pid,
                    "active_file": active_file,
                    "state_key": mood if mood in sfiles else "idle",
                    "x": px,
                    "y": py,
                    "angle_rad": sway if pid != "torso" else sway * 0.25,
                    "scale_x": sx,
                    "scale_y": sy,
                    "pivot_x": float(piv[0]) * float(cw),
                    "pivot_y": float(piv[1]) * float(ch),
                    "pin_x": px,
                    "pin_y": py,
                    "joint_pin": str(part.get("joint_pin") or "none"),
                    "paper_shadow": False,
                    "linkage_bar": None,
                }}
            )
        return out


def create_engine():
    return {class_name}()
'''


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def _packs_root(packs_dir: Optional[Path | str] = None) -> Path:
    return Path(packs_dir).expanduser().resolve() if packs_dir is not None else Path(DEFAULT_PACKS_DIR).expanduser().resolve()


def _rooms_root(rooms_dir: Optional[Path | str] = None) -> Path:
    return Path(rooms_dir).expanduser().resolve() if rooms_dir is not None else Path(DEFAULT_ROOMS_DIR).expanduser().resolve()


def _clean_editable_filename(filename: str) -> str:
    raw = str(filename or "").strip()
    if "/" in raw or "\\" in raw or ".." in raw or raw not in EDITABLE_FILES:
        raise ValueError(f"Unsupported or unsafe editable file: {filename!r}. Allowed: {', '.join(EDITABLE_FILES)}")
    return raw


def _class_name_for_id(app_id: str) -> str:
    parts = [p.capitalize() for p in sanitize_pack_id(app_id).replace("-", "_").split("_") if p]
    return "".join(parts) + "Engine" if parts else "CustomEngine"


def _find_existing_engine_file(app_id: str, packs_dir: Path, rooms_dir: Path) -> Optional[Path]:
    cid = sanitize_pack_id(app_id)
    room_eng = rooms_dir / cid / "engines" / "sprite_engine.py"
    if room_eng.is_file():
        return room_eng
    ext_eng = packs_dir / cid / "sprite_engine.py"
    if ext_eng.is_file():
        return ext_eng
    prof = get_profile(cid, packs_dir=packs_dir)
    cdir = prof.get("character_dir")
    if cdir is not None:
        cand = Path(cdir) / "sprite_engine.py"
        if cand.is_file():
            return cand
    return None


def list_managed_companions(
    packs_dir: Optional[Path | str] = None,
    rooms_dir: Optional[Path | str] = None,
    base_only: bool = False,
    disabled_ids: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Return structured metadata for all companions visible in Companion Studio."""
    p_root = _packs_root(packs_dir)
    r_root = _rooms_root(rooms_dir)
    ext_map = discover_external_packs(packs_dir=p_root)
    disabled_set = {sanitize_pack_id(x) for x in (disabled_ids or ()) if str(x).strip()}
    ids = list_profile_ids(include_external=True, packs_dir=p_root, base_only=base_only)

    items: List[Dict[str, Any]] = []
    for pid in ids:
        prof = get_profile(pid, packs_dir=p_root)
        decor = load_room_decor(pid, rooms_dir=r_root)
        cdir = prof.get("character_dir")
        room_dir = r_root / sanitize_pack_id(pid)
        if pid == "pepako_puppet":
            source = "core"
        elif pid in ext_map:
            source = "external"
        else:
            source = "builtin"
        has_rig = bool(
            (cdir is not None and (Path(cdir) / "rig.json").is_file())
            or (room_dir / "assets" / "rig.json").is_file()
        )
        has_engine = _find_existing_engine_file(pid, p_root, r_root) is not None
        items.append(
            {
                "app_id": pid,
                "display_name": str(prof.get("display_name") or pid),
                "mascot_name": str(prof.get("mascot_name") or pid),
                "source": source,
                "has_sprites": cdir is not None,
                "has_rig": has_rig,
                "has_custom_engine": has_engine,
                "display_mode": str(decor.get("display_mode") or "auto"),
                "accessory_id": str(decor.get("accessory_id") or ""),
                "motion_style": str(decor.get("motion_style") or "smooth"),
                "enabled": True if pid == "pepako_puppet" else (pid not in disabled_set),
                "pack_dir": str(ext_map[pid]["pack_dir"]) if pid in ext_map else (str(cdir) if cdir is not None else ""),
                "room_dir": str(room_dir),
            }
        )
    return items


def create_handcrafted_companion(
    app_id: str,
    mascot_name: str,
    display_name: str = "",
    greeting: str = "",
    persona_prompt: str = "",
    process_patterns: Sequence[str] = (),
    display_mode: str = "placeholder",
    accessory_id: str = "",
    motion_style: str = "smooth",
    stage_frame: str = "desk",
    include_custom_engine: bool = False,
    include_mini_app: bool = True,
    include_interactions: bool = True,
    packs_dir: Optional[Path | str] = None,
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Scaffold a handcrafted external companion pack and isolated room (zero AI calls)."""
    cid = sanitize_pack_id(app_id)
    if cid == "pepako_puppet":
        return {"ok": False, "error": "Refusing to overwrite core companion 'pepako_puppet'."}
    if cid in CHARACTER_DIR_CANDIDATES and not (mascot_name or "").strip():
        return {"ok": False, "error": "Provide a mascot_name for the new companion."}

    m_name = str(mascot_name or cid.replace("_", " ").title()).strip()
    d_name = str(display_name or f"{m_name} ({cid})").strip()
    pats = [str(p).strip().lower() for p in (process_patterns or ()) if str(p).strip()]
    dmode = str(display_mode or "placeholder").strip().lower()
    if dmode not in ("auto", "placeholder", "spriteless"):
        dmode = "placeholder"
    acc = str(accessory_id or "").strip().lower()
    m_style = str(motion_style or "smooth").strip().lower() or "smooth"
    s_frame = str(stage_frame or "desk").strip().lower() or "desk"

    p_root = _packs_root(packs_dir)
    r_root = _rooms_root(rooms_dir)
    pack_dir = p_root / cid
    pack_dir.mkdir(parents=True, exist_ok=True)
    written: List[str] = []

    pack_doc = {
        "app_id": cid,
        "display_name": d_name,
        "mascot_name": m_name,
        "greeting": str(greeting or f"{m_name} ready! Hand-crafted in Companion Studio.").strip(),
        "persona_prompt": str(
            persona_prompt or f"You are {m_name}, a helpful, concise desktop companion for {d_name}."
        ).strip(),
        "builtin_docs": [],
        "process_patterns": pats,
        "process_pattern": pats[0] if pats else "",
        "display_mode": dmode,
        "accessory_id": acc,
        "voice_mode": "auto",
        "group": "custom",
        "version": "1.0.0",
        "author": "Companion Studio",
    }
    pack_path = pack_dir / "pack.json"
    _atomic_write_text(pack_path, json.dumps(pack_doc, indent=2) + "\n")
    written.append(str(pack_path))

    if include_mini_app:
        mini_doc = {
            "title": f"{m_name} · Quick Bar",
            "description": f"Hand-crafted toolbar for {d_name}.",
            "default_engine": f"{cid}_custom" if include_custom_engine else m_style,
            "quick_actions": [
                {
                    "id": f"{cid}_check",
                    "label": "Quick Check",
                    "kind": "prompt",
                    "payload": {"text": f"Give me a quick, practical checklist for my current task in {d_name}."},
                },
                {
                    "id": f"{cid}_studio",
                    "label": "Studio",
                    "kind": "open_dialog",
                    "payload": {"dialog": "companion_studio"},
                },
                {
                    "id": f"{cid}_room",
                    "label": "Room Hub",
                    "kind": "open_dialog",
                    "payload": {"dialog": "room_hub"},
                },
            ],
        }
        mini_path = pack_dir / "mini_app.json"
        _atomic_write_text(mini_path, json.dumps(mini_doc, indent=2) + "\n")
        written.append(str(mini_path))

    if include_interactions:
        inter_doc = [
            {
                "id": f"{cid}_idle_check",
                "app_ids": [cid],
                "label": f"{m_name} Check-In",
                "description": f"Gentle non-intrusive idle check-in for {m_name}.",
                "intrusive": False,
                "cooldown_s": 300.0,
                "mood": "happy",
                "speech_lines": [
                    f"{m_name} checking in — ready whenever you need a hand!",
                    "Good moment to save your progress.",
                ],
                "motion_trigger": "poke",
                "particles": "sparkle",
                "sound_event": "",
            }
        ]
        inter_path = pack_dir / "interactions.json"
        _atomic_write_text(inter_path, json.dumps(inter_doc, indent=2) + "\n")
        written.append(str(inter_path))

    if include_custom_engine:
        eng_code = STARTER_CUSTOM_ENGINE_TEMPLATE.format(
            mascot_name=m_name,
            app_id=cid,
            class_name=_class_name_for_id(cid),
            engine_id=f"{cid}_custom",
            label=f"{m_name} Custom Engine",
        )
        eng_path = pack_dir / "sprite_engine.py"
        _atomic_write_text(eng_path, eng_code)
        written.append(str(eng_path))

    room_info = ensure_room(cid, rooms_dir=r_root)
    decor = load_room_decor(cid, rooms_dir=r_root)
    decor["display_mode"] = dmode
    decor["accessory_id"] = acc
    decor["motion_style"] = m_style
    decor["stage_frame"] = s_frame
    save_room_decor(cid, decor, rooms_dir=r_root)
    written.append(str(room_info["room_dir"] / "room_decor.json"))

    return {
        "ok": True,
        "app_id": cid,
        "pack_dir": str(pack_dir),
        "room_dir": str(room_info["room_dir"]),
        "files": written,
    }


def resolve_companion_file_path(
    app_id: str,
    filename: str,
    packs_dir: Optional[Path | str] = None,
    rooms_dir: Optional[Path | str] = None,
) -> Path:
    """Resolve an allowlisted editable companion file safely inside pack or room dir."""
    cid = sanitize_pack_id(app_id)
    fname = _clean_editable_filename(filename)
    p_root = _packs_root(packs_dir)
    r_root = _rooms_root(rooms_dir)
    room_dir = r_root / cid

    if fname == "room_decor.json":
        return room_dir / "room_decor.json"

    ext_pack = p_root / cid
    if ext_pack.is_dir():
        return ext_pack / fname

    if fname == "sprite_engine.py":
        return room_dir / "engines" / "sprite_engine.py"
    if fname in ("mini_app.json", "interactions.json"):
        return room_dir / fname
    if fname in ("character.json", "rig.json"):
        return room_dir / "assets" / fname
    return ext_pack / fname


def load_companion_file(
    app_id: str,
    filename: str,
    packs_dir: Optional[Path | str] = None,
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Read an editable companion file (returning empty content if it does not exist yet)."""
    cid = sanitize_pack_id(app_id)
    fname = _clean_editable_filename(filename)
    target = resolve_companion_file_path(cid, fname, packs_dir=packs_dir, rooms_dir=rooms_dir)
    exists = target.is_file()
    content = ""
    if exists:
        content = target.read_text(encoding="utf-8")
    return {
        "ok": True,
        "app_id": cid,
        "filename": fname,
        "path": str(target),
        "exists": exists,
        "content": content,
    }


def save_companion_file(
    app_id: str,
    filename: str,
    content: str,
    packs_dir: Optional[Path | str] = None,
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Validate syntax (JSON or Python) and atomically save an editable companion file."""
    cid = sanitize_pack_id(app_id)
    fname = _clean_editable_filename(filename)
    text = str(content or "")

    if fname.endswith(".json"):
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            return {"ok": False, "error": f"Invalid JSON in {fname}: {exc}"}
    elif fname.endswith(".py"):
        try:
            compile(text, fname, "exec")
        except SyntaxError as exc:
            return {"ok": False, "error": f"Python syntax error in {fname} line {exc.lineno}: {exc.msg}"}

    target = resolve_companion_file_path(cid, fname, packs_dir=packs_dir, rooms_dir=rooms_dir)
    _atomic_write_text(target, text)
    return {
        "ok": True,
        "app_id": cid,
        "filename": fname,
        "path": str(target),
        "bytes": len(text.encode("utf-8")),
    }


def validate_companion(
    app_id: str,
    packs_dir: Optional[Path | str] = None,
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Validate companion JSON manifests and test-load any custom sprite_engine.py."""
    cid = sanitize_pack_id(app_id)
    p_root = _packs_root(packs_dir)
    r_root = _rooms_root(rooms_dir)
    errors: List[str] = []
    warnings: List[str] = []
    checks: Dict[str, str] = {}

    for fname in ("pack.json", "character.json", "rig.json", "mini_app.json", "interactions.json", "room_decor.json"):
        fpath = resolve_companion_file_path(cid, fname, packs_dir=p_root, rooms_dir=r_root)
        if not fpath.is_file():
            # Also check built-in pack dir for read-only inspection
            prof = get_profile(cid, packs_dir=p_root)
            cdir = prof.get("character_dir")
            if cdir is not None and (Path(cdir) / fname).is_file():
                fpath = Path(cdir) / fname
            else:
                checks[fname] = "absent"
                continue
        try:
            json.loads(fpath.read_text(encoding="utf-8"))
            checks[fname] = "ok"
        except (OSError, json.JSONDecodeError) as exc:
            checks[fname] = "error"
            errors.append(f"{fname}: {exc}")

    eng_path = _find_existing_engine_file(cid, p_root, r_root)
    if eng_path is not None:
        try:
            src = eng_path.read_text(encoding="utf-8")
            compile(src, str(eng_path), "exec")
            from shared.ai_lab.sprite_engines import load_custom_pack_engine

            _decl_id, eng_obj = load_custom_pack_engine(eng_path.parent, allow_custom_code=True)
            if eng_obj is None:
                checks["sprite_engine.py"] = "error"
                errors.append("sprite_engine.py: create_engine() returned None or failed to load.")
            else:
                checks["sprite_engine.py"] = f"ok ({getattr(eng_obj, 'engine_id', _decl_id or 'custom')})"
        except Exception as exc:
            checks["sprite_engine.py"] = "error"
            errors.append(f"sprite_engine.py: {exc}")
    else:
        checks["sprite_engine.py"] = "absent"

    prof = get_profile(cid, packs_dir=p_root)
    if prof.get("character_dir") is None:
        warnings.append("No sprite pack installed (will use placeholder + hat/mask or spriteless mode).")

    ok = not errors
    summary = (
        f"{cid}: OK ({sum(1 for v in checks.values() if v.startswith('ok'))} check(s) passed)"
        if ok
        else f"{cid}: {len(errors)} error(s) — {'; '.join(errors[:2])}"
    )
    return {
        "ok": ok,
        "app_id": cid,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "summary": summary,
    }


def set_companion_enabled(
    app_id: str,
    enabled: bool,
    cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Enable or disable a companion in cfg['disabled_companions'] (core Kami cannot be disabled)."""
    cid = sanitize_pack_id(app_id)
    if cid == "pepako_puppet" and not enabled:
        return {"ok": False, "error": "Core companion 'pepako_puppet' (Kami) cannot be disabled."}
    if cfg is None:
        return {"ok": True, "app_id": cid, "enabled": bool(enabled), "disabled_companions": [] if enabled else [cid]}
    cur = [sanitize_pack_id(x) for x in (cfg.get("disabled_companions") or []) if str(x).strip()]
    cur_set = set(cur)
    if enabled:
        cur_set.discard(cid)
    else:
        cur_set.add(cid)
    updated = sorted(cur_set)
    cfg["disabled_companions"] = updated
    return {"ok": True, "app_id": cid, "enabled": bool(enabled), "disabled_companions": updated}
