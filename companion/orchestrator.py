"""Kami Orchestrator: cross-room memory cleanup, companion request inbox, and triage."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import uuid
from typing import Any, Callable, Dict, List, Optional

from ai_lab.config import get_api_key, save_config
from ai_lab.providers import chat_complete, extract_json_block

from .history import compact_chat_history_local, load_recent_chat
from .rooms import (
    _atomic_write_text,
    append_room_memory_note,
    ensure_room,
    get_room_dir,
    list_rooms,
    load_room_memory,
    sanitize_room_id,
    save_room_memory,
)

KAMI_ROOM_ID = "pepako_puppet"
REQUEST_KINDS = (
    "missing_sprite",
    "new_interaction",
    "memory_cleanup",
    "asset_needed",
    "model_or_setting",
    "code_change",
)


def _inbox_path(rooms_dir=None) -> Path:
    info = ensure_room(KAMI_ROOM_ID, rooms_dir=rooms_dir)
    return info["room_dir"] / "requests_inbox.json"


def _load_inbox(rooms_dir=None) -> List[Dict[str, Any]]:
    path = _inbox_path(rooms_dir=rooms_dir)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _save_inbox(items: List[Dict[str, Any]], rooms_dir=None) -> Path:
    path = _inbox_path(rooms_dir=rooms_dir)
    return _atomic_write_text(path, json.dumps(items, indent=2, ensure_ascii=False) + "\n")


def submit_companion_request(
    from_app_id: str,
    kind: str,
    title: str,
    details: str = "",
    payload: Optional[Dict[str, Any]] = None,
    rooms_dir=None,
) -> Dict[str, Any]:
    """Append a deduplicated pending request for Kami to triage."""
    clean_app = sanitize_room_id(from_app_id)
    clean_kind = str(kind or "asset_needed").strip().lower()
    if clean_kind not in REQUEST_KINDS:
        clean_kind = "asset_needed"
    clean_title = " ".join(str(title or "").split()).strip()
    if not clean_title:
        raise ValueError("Request title cannot be empty.")

    items = _load_inbox(rooms_dir=rooms_dir)
    for existing in items:
        if (
            existing.get("status") == "pending"
            and existing.get("from_app_id") == clean_app
            and existing.get("kind") == clean_kind
            and str(existing.get("title") or "").lower() == clean_title.lower()
        ):
            return existing

    rec = {
        "id": uuid.uuid4().hex[:10],
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "status": "pending",
        "from_app_id": clean_app,
        "kind": clean_kind,
        "title": clean_title,
        "details": str(details or "").strip(),
        "payload": dict(payload) if isinstance(payload, dict) else {},
        "resolution_note": "",
    }
    items.append(rec)
    _save_inbox(items, rooms_dir=rooms_dir)
    return rec


def list_companion_requests(status: Optional[str] = None, rooms_dir=None) -> List[Dict[str, Any]]:
    """List requests in Kami's inbox, optionally filtered by status."""
    items = _load_inbox(rooms_dir=rooms_dir)
    if not status:
        return items
    wanted = str(status).strip().lower()
    return [r for r in items if str(r.get("status") or "").lower() == wanted]


def resolve_companion_request(
    req_id: str,
    status: str = "approved",
    note: str = "",
    rooms_dir=None,
) -> bool:
    """Update status/note of a companion request by ID."""
    items = _load_inbox(rooms_dir=rooms_dir)
    for rec in items:
        if rec.get("id") == req_id:
            rec["status"] = str(status or "approved").strip().lower()
            rec["resolution_note"] = str(note or "").strip()
            _save_inbox(items, rooms_dir=rooms_dir)
            return True
    return False


def _split_memory(text: str):
    headers: List[str] = []
    bullets: List[str] = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith("#"):
            headers.append(s)
        else:
            b = s.lstrip("-* ").strip()
            if b:
                bullets.append(b)
    return headers, bullets


def audit_all_rooms_memory(rooms_dir=None) -> List[Dict[str, Any]]:
    """Inspect every room's memory.md and history.jsonl for bloat or duplicates."""
    out: List[Dict[str, Any]] = []
    for entry in list_rooms(rooms_dir=rooms_dir):
        rid = entry["app_id"]
        rdir = entry["room_dir"]
        mem_path = rdir / "memory.md"
        raw = ""
        mem_bytes = 0
        if mem_path.is_file():
            try:
                raw_b = mem_path.read_bytes()
                mem_bytes = len(raw_b)
                raw = raw_b.decode("utf-8", errors="replace")
            except OSError:
                pass
        _headers, bullets = _split_memory(raw)
        seen = set()
        dupes = 0
        for b in bullets:
            k = " ".join(b.lower().split())
            if k in seen:
                dupes += 1
            else:
                seen.add(k)
        out.append(
            {
                "app_id": rid,
                "room_dir": rdir,
                "bullet_count": len(bullets),
                "duplicate_count": dupes,
                "memory_bytes": mem_bytes,
                "history_count": int(entry.get("history_count", 0)),
                "needs_cleanup": (len(bullets) > 18 or dupes > 0 or mem_bytes > 3000),
            }
        )
    return out


def cleanup_room_memory_local(app_id: str, rooms_dir=None, max_bullets: int = 15) -> Dict[str, Any]:
    """Deterministically dedupe and trim a room's memory.md after creating memory.md.bak."""
    info = ensure_room(app_id, rooms_dir=rooms_dir)
    mem_path = info["memory_path"]
    bak_path = mem_path.with_name("memory.md.bak")
    if mem_path.is_file():
        shutil.copy2(mem_path, bak_path)

    raw = load_room_memory(app_id, rooms_dir=rooms_dir)
    headers, bullets = _split_memory(raw)
    before = len(bullets)

    deduped_rev: List[str] = []
    seen = set()
    for b in reversed(bullets):
        norm = " ".join(b.lower().split())
        if len(norm) < 3 or norm in seen:
            continue
        seen.add(norm)
        deduped_rev.append(b)
    cleaned = list(reversed(deduped_rev))
    if max_bullets and len(cleaned) > int(max_bullets):
        cleaned = cleaned[-int(max_bullets) :]

    header_block = "\n".join(headers) if headers else f"# {sanitize_room_id(app_id)} Room Memory"
    body = "\n".join(f"- {b}" for b in cleaned)
    updated = header_block.rstrip() + ("\n\n" + body if body else "") + "\n"
    save_room_memory(app_id, updated, rooms_dir=rooms_dir)
    return {
        "app_id": sanitize_room_id(app_id),
        "before_bullets": before,
        "after_bullets": len(cleaned),
        "backup_path": str(bak_path),
        "mode": "local",
    }


def _call_orchestrator(cfg: Dict[str, Any], system_prompt: str, user_prompt: str, chat_fn=None) -> str:
    provider = (cfg or {}).get("companion_orchestrator_provider") or "gemini"
    model = (cfg or {}).get("companion_orchestrator_model") or "gemini-4-neon"
    api_key = get_api_key(cfg or {}, provider)
    if not api_key and provider != "openai_compat" and chat_fn is None:
        raise RuntimeError(f"No API key configured for orchestrator provider '{provider}'.")
    fn = chat_fn or chat_complete
    kwargs = {
        "provider": provider,
        "api_key": api_key,
        "model": model,
        "system_prompt": system_prompt,
        "user_prompt": user_prompt,
        "temperature": 0.2,
        "max_tokens": 2048,
        "timeout": 45,
    }
    if provider == "openai_compat" and chat_fn is None:
        kwargs["base_url"] = (cfg or {}).get("openai_compat_base_url") or "http://127.0.0.1:11434/v1"
    resp = fn(**kwargs)
    return str(resp.get("text") or "").strip()


def orchestrate_room_memory_cleanup(
    app_id: str,
    cfg: Optional[Dict[str, Any]],
    rooms_dir=None,
    chat_fn: Optional[Callable] = None,
) -> Dict[str, Any]:
    """Use Kami's orchestrator model to distill bloated room memory (falls back locally if offline)."""
    info = ensure_room(app_id, rooms_dir=rooms_dir)
    raw = load_room_memory(app_id, rooms_dir=rooms_dir)
    headers, bullets = _split_memory(raw)
    hist_path = info["history_path"]
    recent_hist = ""
    if hist_path.is_file():
        try:
            lines = hist_path.read_text(encoding="utf-8", errors="replace").splitlines()[-16:]
            recent_hist = "\n".join(lines)[:2400]
        except OSError:
            pass

    sys_prompt = (
        "You are Kami, the Figures Orchestrator. Distill noisy companion room memory into 3-12 crisp, "
        "durable, non-redundant bullet points. Drop jokes, filenames, temporary canvas comments, and spam. "
        'Output valid JSON ONLY: {"bullets":["..."],"summary":"one concise sentence"}.'
    )
    user_prompt = (
        f"Room: {info['app_id']}\n\nCurrent memory.md:\n{raw[:4000]}\n\n"
        f"Recent history snippet:\n{recent_hist or '(none)'}"
    )
    try:
        out_txt = _call_orchestrator(cfg or {}, sys_prompt, user_prompt, chat_fn=chat_fn)
        parsed = extract_json_block(out_txt)
        new_bullets = [
            " ".join(str(b).lstrip("-* ").split()).strip()
            for b in (parsed.get("bullets") or [])
            if str(b).strip()
        ]
        if not new_bullets:
            return cleanup_room_memory_local(app_id, rooms_dir=rooms_dir)
        bak_path = info["memory_path"].with_name("memory.md.bak")
        if info["memory_path"].is_file():
            shutil.copy2(info["memory_path"], bak_path)
        header_block = "\n".join(headers) if headers else f"# {info['app_id']} Room Memory"
        updated = header_block.rstrip() + "\n\n" + "\n".join(f"- {b}" for b in new_bullets[:15]) + "\n"
        save_room_memory(app_id, updated, rooms_dir=rooms_dir)
        return {
            "app_id": info["app_id"],
            "before_bullets": len(bullets),
            "after_bullets": min(15, len(new_bullets)),
            "backup_path": str(bak_path),
            "summary": str(parsed.get("summary") or "").strip(),
            "mode": "orchestrator",
        }
    except Exception:
        return cleanup_room_memory_local(app_id, rooms_dir=rooms_dir)


def apply_approved_request(
    req_id: str,
    rooms_dir=None,
    cfg: Optional[Dict[str, Any]] = None,
    chat_fn: Optional[Callable] = None,
) -> Dict[str, Any]:
    """Approve and apply declarative requests (new_interaction / memory_cleanup) safely."""
    items = _load_inbox(rooms_dir=rooms_dir)
    rec = next((r for r in items if r.get("id") == req_id), None)
    if rec is None:
        return {"ok": False, "message": f"Request '{req_id}' not found."}

    kind = rec.get("kind")
    target_app = sanitize_room_id(rec.get("from_app_id") or "gimp")
    payload = rec.get("payload") if isinstance(rec.get("payload"), dict) else {}

    if kind == "new_interaction":
        info = ensure_room(target_app, rooms_dir=rooms_dir)
        inter_path = info["room_dir"] / "interactions.json"
        existing = []
        if inter_path.is_file():
            try:
                loaded = json.loads(inter_path.read_text(encoding="utf-8"))
                existing = loaded if isinstance(loaded, list) else list(loaded.get("interactions") or [])
            except (OSError, json.JSONDecodeError):
                existing = []
        new_entry = payload.get("interaction") if isinstance(payload.get("interaction"), dict) else {
            "id": str(payload.get("id") or f"kami_{req_id[:6]}"),
            "label": rec.get("title") or "Kami Interaction",
            "description": rec.get("details") or "",
            "intrusive": bool(payload.get("intrusive", False)),
            "cooldown_s": float(payload.get("cooldown_s", 180.0)),
            "mood": str(payload.get("mood") or "happy"),
            "speech_lines": [rec.get("details") or rec.get("title") or "Hey!"],
            "motion_trigger": str(payload.get("motion_trigger") or "poke"),
        }
        existing = [e for e in existing if not (isinstance(e, dict) and e.get("id") == new_entry.get("id"))]
        existing.append(new_entry)
        _atomic_write_text(inter_path, json.dumps(existing, indent=2, ensure_ascii=False) + "\n")
        note = f"Added interaction '{new_entry.get('id')}' to {target_app}/interactions.json."
        resolve_companion_request(req_id, status="approved", note=note, rooms_dir=rooms_dir)
        return {"ok": True, "message": note}

    if kind == "memory_cleanup":
        if cfg is not None or chat_fn is not None:
            res = orchestrate_room_memory_cleanup(target_app, cfg, rooms_dir=rooms_dir, chat_fn=chat_fn)
        else:
            res = cleanup_room_memory_local(target_app, rooms_dir=rooms_dir)
        note = f"Cleaned {target_app} memory: {res['before_bullets']} -> {res['after_bullets']} bullets ({res['mode']})."
        resolve_companion_request(req_id, status="approved", note=note, rooms_dir=rooms_dir)
        return {"ok": True, "message": note}

    note = f"Marked '{rec.get('title')}' reviewed for {target_app} ({kind})."
    resolve_companion_request(req_id, status="approved", note=note, rooms_dir=rooms_dir)
    return {"ok": True, "message": note}


def triage_requests_with_kami(
    cfg: Optional[Dict[str, Any]],
    rooms_dir=None,
    chat_fn: Optional[Callable] = None,
) -> str:
    """Ask Kami's orchestrator model to triage pending requests & bloated rooms (offline digest fallback)."""
    pending = list_companion_requests(status="pending", rooms_dir=rooms_dir)
    audits = audit_all_rooms_memory(rooms_dir=rooms_dir)
    bloated = [a for a in audits if a["needs_cleanup"]]

    lines = ["=== Figures · Kami Orchestrator Digest ==="]
    lines.append(f"Pending requests ({len(pending)}):")
    for r in pending:
        lines.append(f"  - [{r['kind']}] {r['from_app_id']}: {r['title']} ({r.get('details', '')[:80]})")
    if not pending:
        lines.append("  - (none)")
    lines.append(f"Rooms needing memory cleanup ({len(bloated)}):")
    for a in bloated:
        lines.append(
            f"  - {a['app_id']}: {a['bullet_count']} bullets, {a['duplicate_count']} dupes, {a['memory_bytes']} B"
        )
    if not bloated:
        lines.append("  - (all clean)")
    digest = "\n".join(lines)

    sys_prompt = (
        "You are Kami, the Orchestrator of Figures. Give a short prioritized action plan (3-5 crisp bullets) "
        "covering pending companion requests (missing sprites, new interactions, assets, settings) and bloated room memories."
    )
    try:
        return _call_orchestrator(cfg or {}, sys_prompt, digest, chat_fn=chat_fn)
    except Exception:
        return digest


ALLOWED_KAMI_ACTIONS = (
    "set_ui_mode",
    "switch_app",
    "set_motion_style",
    "set_sprite_style",
    "set_sprite_fx",
    "update_config",
    "cleanup_memory",
    "compact_chat",
    "add_interaction",
    "open_dialog",
    "submit_request",
)
_ALLOWED_CONFIG_KEYS = frozenset(
    {
        "companion_provider",
        "companion_general_model",
        "companion_escalate_model",
        "companion_orchestrator_provider",
        "companion_orchestrator_model",
        "companion_thinking_level",
        "companion_use_decision_router",
        "companion_decision_controls_mood",
        "companion_autostart_kami",
        "companion_autolink_follow_focus",
        "companion_max_tool_steps",
        "companion_auto_continue_turns",
        "companion_use_thread_embeddings",
        "companion_pack_server_url",
        "openai_compat_base_url",
        "figures_theme",
    }
)
_ALLOWED_DIALOGS = frozenset({"settings", "kami_hub", "room_hub", "decor", "practice", "forge", "companion_studio"})
_ALLOWED_PROVIDERS = frozenset({"gemini", "openrouter", "groq", "anthropic", "deepseek", "openai_compat"})
_ALLOWED_THINKING_LEVELS = frozenset({"auto", "none", "minimal", "low", "medium", "high", "xhigh"})


def _parse_bool_flag(raw_val: Any) -> Optional[bool]:
    if isinstance(raw_val, bool):
        return raw_val
    s = str(raw_val or "").strip().lower()
    if s in ("true", "1", "yes", "on"):
        return True
    if s in ("false", "0", "no", "off"):
        return False
    return None


def validate_kami_actions(raw_actions: Any) -> List[Dict[str, Any]]:
    """Filter and sanitize allowlisted Kami live control actions (never accepts secret api_keys)."""
    if not isinstance(raw_actions, list):
        return []
    out: List[Dict[str, Any]] = []
    for raw in raw_actions[:8]:
        if not isinstance(raw, dict):
            continue
        atype = str(raw.get("type") or "").strip().lower()
        if atype not in ALLOWED_KAMI_ACTIONS:
            continue
        clean: Dict[str, Any] = {"type": atype}
        if atype == "set_ui_mode":
            mode = str(raw.get("mode") or "").strip().lower()
            if mode not in ("clean", "workshop"):
                continue
            clean["mode"] = mode
        elif atype in ("switch_app", "cleanup_memory", "compact_chat"):
            aid = sanitize_room_id(raw.get("app_id") or "")
            if not aid:
                continue
            clean["app_id"] = aid
        elif atype == "set_motion_style":
            ms = str(raw.get("motion_style") or "").strip().lower()
            if not ms:
                continue
            clean["motion_style"] = ms
        elif atype == "set_sprite_style":
            clean["style_id"] = str(raw.get("style_id") or "").strip()
        elif atype == "set_sprite_fx":
            clean["fx_id"] = str(raw.get("fx_id") or "none").strip().lower()
        elif atype == "open_dialog":
            dlg = str(raw.get("dialog") or "").strip().lower()
            if dlg not in _ALLOWED_DIALOGS:
                continue
            clean["dialog"] = dlg
        elif atype == "update_config":
            updates: Dict[str, Any] = {}
            src_dict = raw.get("updates") if isinstance(raw.get("updates"), dict) else raw
            for k, v in src_dict.items():
                if k == "api_keys" or k not in _ALLOWED_CONFIG_KEYS:
                    continue
                if k in (
                    "companion_use_decision_router",
                    "companion_decision_controls_mood",
                    "companion_autostart_kami",
                    "companion_autolink_follow_focus",
                    "companion_use_thread_embeddings",
                ):
                    bval = _parse_bool_flag(v)
                    if bval is not None:
                        updates[k] = bval
                    continue
                if k == "companion_max_tool_steps":
                    try:
                        updates[k] = max(4, min(120, int(v)))
                    except (TypeError, ValueError):
                        pass
                    continue
                if k == "companion_auto_continue_turns":
                    try:
                        updates[k] = max(0, min(3, int(v)))
                    except (TypeError, ValueError):
                        pass
                    continue
                val_s = str(v if v is not None else "").strip()
                if k == "companion_thinking_level":
                    if val_s.lower() in _ALLOWED_THINKING_LEVELS:
                        updates[k] = val_s.lower()
                    continue
                if k == "companion_pack_server_url":
                    if val_s == "" or val_s.startswith(("http://", "https://")):
                        updates[k] = val_s
                    continue
                if k in ("companion_provider", "companion_orchestrator_provider") and val_s.lower() not in _ALLOWED_PROVIDERS:
                    continue
                if val_s:
                    updates[k] = val_s.lower() if k.endswith("_provider") else val_s
            preset = src_dict.get("add_model_preset")
            if isinstance(preset, dict):
                pv = str(preset.get("provider") or "").strip().lower()
                md = str(preset.get("model") or "").strip()
                if pv in _ALLOWED_PROVIDERS and md:
                    updates["add_model_preset"] = {"provider": pv, "model": md}
            if not updates:
                continue
            clean["updates"] = updates
        elif atype == "add_interaction":
            inter = raw.get("interaction")
            if not isinstance(inter, dict) or not str(inter.get("id") or "").strip():
                continue
            clean["app_id"] = sanitize_room_id(raw.get("app_id") or "pepako_puppet")
            clean["interaction"] = dict(inter)
        elif atype == "submit_request":
            title = " ".join(str(raw.get("title") or "").split()).strip()
            if not title:
                continue
            clean["from_app_id"] = sanitize_room_id(raw.get("from_app_id") or "pepako_puppet")
            clean["kind"] = str(raw.get("kind") or "asset_needed").strip().lower()
            clean["title"] = title
            clean["details"] = str(raw.get("details") or "").strip()
            clean["payload"] = dict(raw.get("payload")) if isinstance(raw.get("payload"), dict) else {}
        out.append(clean)
    return out


def apply_config_update_action(cfg: Dict[str, Any], action: Dict[str, Any], config_path=None):
    """Safely apply non-secret update_config changes (including model presets) without clobbering keys."""
    updated = dict(cfg or {})
    updates = action.get("updates") if isinstance(action.get("updates"), dict) else {}
    changes = []
    for k, v in updates.items():
        if k == "api_keys":
            continue
        if k == "add_model_preset" and isinstance(v, dict):
            pv = str(v.get("provider") or "").strip().lower()
            md = str(v.get("model") or "").strip()
            if pv in _ALLOWED_PROVIDERS and md:
                presets = dict(updated.get("model_presets") or {})
                cur_list = list(presets.get(pv) or [])
                if md not in cur_list:
                    cur_list.insert(0, md)
                    presets[pv] = cur_list
                    updated["model_presets"] = presets
                    changes.append(f"added preset {pv}:{md}")
        elif k in _ALLOWED_CONFIG_KEYS:
            updated[k] = v
            changes.append(f"{k}={v}")
    if changes:
        save_config(updated, config_path=config_path)
    return updated, ", ".join(changes) if changes else "no config changes"


def compact_chat_history_with_kami(
    app_id: str,
    cfg: Optional[Dict[str, Any]] = None,
    keep_recent: int = 4,
    rooms_dir=None,
    chat_fn: Optional[Callable] = None,
    thread_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Summarize older chat turns with Kami's orchestrator (falling back locally if offline)."""
    import os
    from .threads import get_thread_history_path, update_thread_metadata

    clean_id = sanitize_room_id(app_id)
    turns = load_recent_chat(clean_id, limit=0, rooms_dir=rooms_dir, thread_id=thread_id)
    keep = max(1, int(keep_recent))
    if len(turns) <= keep:
        return {
            "compacted": False,
            "before_turns": len(turns),
            "after_turns": len(turns),
            "summary": "",
            "backup_path": "",
            "mode": "none",
        }

    older = turns[:-keep]
    recent = turns[-keep:]
    transcript = "\n".join(
        f"{t.get('role', 'user')}: {' '.join(str(t.get('text') or '').split())[:220]}"
        for t in older
    )[:4000]
    sys_prompt = (
        "You are Kami, the Figures Orchestrator. Compact these older chat turns into a tight "
        "1-3 sentence continuity summary, plus an optional durable long-term preference bullet. "
        'Output valid JSON ONLY: {"summary":"...","durable_memory":""}.'
    )
    user_prompt = f"Room: {clean_id}\n\nOlder turns to compact:\n{transcript}"
    try:
        raw_out = _call_orchestrator(cfg or {}, sys_prompt, user_prompt, chat_fn=chat_fn)
        parsed = extract_json_block(raw_out)
        summary = " ".join(str(parsed.get("summary") or "").split()).strip()
        if not summary:
            return compact_chat_history_local(
                clean_id, keep_recent=keep, rooms_dir=rooms_dir, thread_id=thread_id
            )
        durable = str(parsed.get("durable_memory") or "").strip()
        if durable:
            append_room_memory_note(clean_id, durable, rooms_dir=rooms_dir)

        hist_path = get_thread_history_path(clean_id, thread_id=thread_id, rooms_dir=rooms_dir)
        hist_path.parent.mkdir(parents=True, exist_ok=True)
        bak_path = hist_path.with_name(f"{hist_path.name}.bak")
        if hist_path.is_file():
            shutil.copy2(hist_path, bak_path)
        now_iso = datetime.now(timezone.utc).isoformat()
        records = [{"ts": now_iso, "role": "Compact Summary", "text": summary}] + [
            {
                "ts": t.get("ts") or now_iso,
                "role": str(t.get("role") or "user"),
                "text": str(t.get("text") or ""),
            }
            for t in recent
        ]
        tmp = hist_path.with_name(f".{hist_path.name}.tmp")
        tmp.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, hist_path)
        try:
            reg_file = ensure_room(clean_id, rooms_dir=rooms_dir)["room_dir"] / "threads.json"
            if reg_file.is_file():
                update_thread_metadata(clean_id, thread_id or "main", summary=summary, rooms_dir=rooms_dir)
        except Exception:
            pass
        return {
            "compacted": True,
            "before_turns": len(turns),
            "after_turns": len(records),
            "summary": summary,
            "durable_memory": durable,
            "backup_path": str(bak_path),
            "mode": "orchestrator",
        }
    except Exception:
        return compact_chat_history_local(
            clean_id, keep_recent=keep, rooms_dir=rooms_dir, thread_id=thread_id
        )
