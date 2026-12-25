"""Split conversation threads, hierarchical group trees, medium-term memory, and cross-thread search."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
from typing import Any, Callable, Dict, List, Optional, Set

from .rooms import _atomic_write_text, ensure_room, get_room_dir, list_rooms, sanitize_room_id

THREADS_SCHEMA = "figures-threads/v1"
VALID_LANES = ("chat", "dev", "research")
_SKIP_INDEX_ROLES = frozenset({"tools used", "kami action", "system"})
_TOKEN_RE = re.compile(r"[a-z0-9_]{2,}", re.IGNORECASE)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sanitize_thread_id(raw: Optional[str]) -> str:
    """Normalize a thread identifier to safe lowercase [a-z0-9_-]."""
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", str(raw or "").strip().lower()).strip("_-")
    return cleaned[:48] or "main"


def sanitize_group_id(raw: Optional[str]) -> str:
    """Normalize a group identifier to safe lowercase [a-z0-9_-]."""
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", str(raw or "").strip().lower()).strip("_-")
    return cleaned[:48] or "root"


def _slug_unique(base_label: str, existing: Set[str], fallback: str) -> str:
    base = re.sub(r"[^a-z0-9_-]+", "_", str(base_label or "").strip().lower()).strip("_-")[:36] or fallback
    cand = base
    n = 2
    while cand in existing:
        cand = f"{base}_{n}"
        n += 1
    return cand


def _registry_path(app_id: str, rooms_dir=None) -> Path:
    return ensure_room(app_id, rooms_dir=rooms_dir)["room_dir"] / "threads.json"


def _medium_term_path(app_id: str, rooms_dir=None) -> Path:
    return ensure_room(app_id, rooms_dir=rooms_dir)["room_dir"] / "medium_term.md"


def _embeddings_cache_path(app_id: str, rooms_dir=None) -> Path:
    return ensure_room(app_id, rooms_dir=rooms_dir)["room_dir"] / "thread_embeddings.json"


def _default_registry() -> Dict[str, Any]:
    now = _utc_now()
    return {
        "schema": THREADS_SCHEMA,
        "active_thread_id": "main",
        "groups": {
            "root": {
                "id": "root",
                "name": "General",
                "parent_id": None,
                "notes": "",
            }
        },
        "threads": {
            "main": {
                "id": "main",
                "title": "Main Chat",
                "group_id": "root",
                "lane": "chat",
                "summary": "",
                "medium_term": "",
                "created_at": now,
                "updated_at": now,
                "archived": False,
            }
        },
    }


def _save_registry(app_id: str, reg: Dict[str, Any], rooms_dir=None) -> Path:
    return _atomic_write_text(
        _registry_path(app_id, rooms_dir=rooms_dir),
        json.dumps(reg, indent=2, ensure_ascii=False) + "\n",
    )


def ensure_thread_registry(app_id: str, rooms_dir=None) -> Dict[str, Any]:
    """Load or initialize threads.json cleanly (always keeping 'root' group and 'main' thread)."""
    path = _registry_path(app_id, rooms_dir=rooms_dir)
    reg = _default_registry()
    dirty = not path.is_file()
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                groups = loaded.get("groups")
                threads = loaded.get("threads")
                if isinstance(groups, dict):
                    reg["groups"] = groups
                else:
                    dirty = True
                if isinstance(threads, dict):
                    reg["threads"] = threads
                else:
                    dirty = True
                if isinstance(loaded.get("active_thread_id"), str):
                    reg["active_thread_id"] = sanitize_thread_id(loaded["active_thread_id"])
                else:
                    dirty = True
        except (OSError, json.JSONDecodeError):
            dirty = True

    if "root" not in reg["groups"] or not isinstance(reg["groups"]["root"], dict):
        reg["groups"]["root"] = {"id": "root", "name": "General", "parent_id": None, "notes": ""}
        dirty = True
    if "main" not in reg["threads"] or not isinstance(reg["threads"]["main"], dict):
        now = _utc_now()
        reg["threads"]["main"] = {
            "id": "main",
            "title": "Main Chat",
            "group_id": "root",
            "lane": "chat",
            "summary": "",
            "medium_term": "",
            "created_at": now,
            "updated_at": now,
            "archived": False,
        }
        dirty = True
    if reg["active_thread_id"] not in reg["threads"]:
        reg["active_thread_id"] = "main"
        dirty = True

    if dirty:
        _save_registry(app_id, reg, rooms_dir=rooms_dir)
    return reg


def get_thread_history_path(app_id: str, thread_id: Optional[str] = None, rooms_dir=None) -> Path:
    """Resolve JSONL path for thread_id ('main'/None maps to legacy rooms/<app_id>/history.jsonl)."""
    info = ensure_room(app_id, rooms_dir=rooms_dir)
    clean_tid = sanitize_thread_id(thread_id) if thread_id else "main"
    if clean_tid == "main":
        return info["history_path"]
    return info["room_dir"] / "threads" / f"{clean_tid}.jsonl"


def format_group_tree_path(registry: Dict[str, Any], group_id: Optional[str]) -> str:
    """Format full hierarchical path like 'General / Dev / Memory' (cycle-safe)."""
    groups = (registry or {}).get("groups") or {}
    cur = sanitize_group_id(group_id) if group_id else "root"
    parts: List[str] = []
    seen: Set[str] = set()
    while cur and cur in groups and cur not in seen:
        seen.add(cur)
        g = groups[cur]
        parts.append(str(g.get("name") or cur))
        parent = g.get("parent_id")
        cur = sanitize_group_id(parent) if parent else ""
        if not parent:
            break
    if not parts:
        return "General"
    return " / ".join(reversed(parts))


def _is_descendant_of(groups: Dict[str, Any], candidate_id: str, ancestor_id: str) -> bool:
    cur = candidate_id
    seen: Set[str] = set()
    while cur and cur in groups and cur not in seen:
        if cur == ancestor_id:
            return True
        seen.add(cur)
        parent = groups[cur].get("parent_id")
        cur = sanitize_group_id(parent) if parent else ""
        if not parent:
            break
    return False


def get_group_descendants(app_id: str, group_id: str, rooms_dir=None) -> Set[str]:
    """Return group_id plus all nested descendant group IDs (cycle-safe)."""
    reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
    groups = reg["groups"]
    target = sanitize_group_id(group_id)
    if target not in groups:
        return set()
    found: Set[str] = {target}
    changed = True
    while changed:
        changed = False
        for gid, gdata in groups.items():
            if gid in found:
                continue
            parent = gdata.get("parent_id")
            if parent and sanitize_group_id(parent) in found:
                found.add(gid)
                changed = True
    return found


def create_group(
    app_id: str,
    name: str,
    parent_id: str = "root",
    notes: str = "",
    rooms_dir=None,
) -> Dict[str, Any]:
    """Create a nested thread group inside app_id's group tree."""
    clean_name = " ".join(str(name or "").split()).strip()
    if not clean_name:
        raise ValueError("Group name cannot be empty.")
    reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
    groups = reg["groups"]
    pid = sanitize_group_id(parent_id) if parent_id else "root"
    if pid not in groups:
        pid = "root"
    gid = _slug_unique(clean_name, set(groups.keys()), "group")
    rec = {
        "id": gid,
        "name": clean_name,
        "parent_id": pid,
        "notes": str(notes or "").strip(),
    }
    groups[gid] = rec
    _save_registry(app_id, reg, rooms_dir=rooms_dir)
    out = dict(rec)
    out["group_path"] = format_group_tree_path(reg, gid)
    return out


def update_group(
    app_id: str,
    group_id: str,
    name: Optional[str] = None,
    parent_id: Optional[str] = None,
    notes: Optional[str] = None,
    rooms_dir=None,
) -> Dict[str, Any]:
    """Update a group's name, parent (cycle-checked), or medium-term notes."""
    reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
    groups = reg["groups"]
    gid = sanitize_group_id(group_id)
    if gid not in groups:
        raise KeyError(f"Group not found: {gid}")
    rec = groups[gid]
    if name is not None:
        clean_name = " ".join(str(name).split()).strip()
        if clean_name:
            rec["name"] = clean_name
    if notes is not None:
        rec["notes"] = str(notes).strip()
    if parent_id is not None and gid != "root":
        new_pid = sanitize_group_id(parent_id)
        if new_pid not in groups:
            raise KeyError(f"Parent group not found: {new_pid}")
        if new_pid == gid or _is_descendant_of(groups, new_pid, gid):
            raise ValueError("Cannot reparent a group into itself or one of its descendants.")
        rec["parent_id"] = new_pid
    _save_registry(app_id, reg, rooms_dir=rooms_dir)
    out = dict(rec)
    out["group_path"] = format_group_tree_path(reg, gid)
    return out


def delete_group(app_id: str, group_id: str, rooms_dir=None) -> Dict[str, Any]:
    """Delete a non-root group, reparenting child groups and threads to its parent."""
    reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
    groups = reg["groups"]
    gid = sanitize_group_id(group_id)
    if gid == "root":
        raise ValueError("Cannot delete the 'root' group.")
    if gid not in groups:
        return {"deleted": False, "group_id": gid}
    fallback_parent = sanitize_group_id(groups[gid].get("parent_id") or "root")
    if fallback_parent not in groups or fallback_parent == gid:
        fallback_parent = "root"
    for other_id, other in groups.items():
        if other_id != gid and other.get("parent_id") == gid:
            other["parent_id"] = fallback_parent
    for tdata in reg["threads"].values():
        if sanitize_group_id(tdata.get("group_id") or "root") == gid:
            tdata["group_id"] = fallback_parent
    del groups[gid]
    _save_registry(app_id, reg, rooms_dir=rooms_dir)
    return {"deleted": True, "group_id": gid, "reparented_to": fallback_parent}


def list_groups(app_id: str, rooms_dir=None) -> List[Dict[str, Any]]:
    """List all groups in app_id enriched with full tree paths."""
    reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
    out: List[Dict[str, Any]] = []
    for gid, gdata in reg["groups"].items():
        rec = dict(gdata)
        rec["id"] = gid
        rec["group_path"] = format_group_tree_path(reg, gid)
        out.append(rec)
    out.sort(key=lambda g: (0 if g["id"] == "root" else 1, g["group_path"].lower()))
    return out


def _count_jsonl_turns(path: Path) -> int:
    if not path.is_file():
        return 0
    try:
        return sum(1 for ln in path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip())
    except OSError:
        return 0


def list_threads(
    app_id: str,
    group_id: Optional[str] = None,
    include_descendants: bool = True,
    include_archived: bool = False,
    rooms_dir=None,
) -> List[Dict[str, Any]]:
    """List threads for app_id, optionally filtered to a group or subtree."""
    reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
    allowed_groups: Optional[Set[str]] = None
    if group_id:
        clean_gid = sanitize_group_id(group_id)
        if include_descendants:
            allowed_groups = get_group_descendants(app_id, clean_gid, rooms_dir=rooms_dir)
        else:
            allowed_groups = {clean_gid}

    out: List[Dict[str, Any]] = []
    for tid, tdata in reg["threads"].items():
        if not include_archived and bool(tdata.get("archived", False)):
            continue
        gid = sanitize_group_id(tdata.get("group_id") or "root")
        if allowed_groups is not None and gid not in allowed_groups:
            continue
        rec = dict(tdata)
        rec["id"] = tid
        rec["group_id"] = gid if gid in reg["groups"] else "root"
        rec["group_path"] = format_group_tree_path(reg, rec["group_id"])
        rec["turn_count"] = _count_jsonl_turns(get_thread_history_path(app_id, tid, rooms_dir=rooms_dir))
        rec["is_active"] = (tid == reg.get("active_thread_id"))
        out.append(rec)
    out.sort(key=lambda t: (0 if t["id"] == "main" else 1, str(t.get("group_path") or "").lower(), str(t.get("updated_at") or "")), reverse=False)
    return out


def create_thread(
    app_id: str,
    title: str,
    group_id: str = "root",
    lane: str = "chat",
    medium_term: str = "",
    activate: bool = True,
    rooms_dir=None,
) -> Dict[str, Any]:
    """Create a new split thread inside app_id's room."""
    clean_title = " ".join(str(title or "").split()).strip()
    if not clean_title:
        raise ValueError("Thread title cannot be empty.")
    clean_lane = str(lane or "chat").strip().lower()
    if clean_lane not in VALID_LANES:
        clean_lane = "chat"
    reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
    gid = sanitize_group_id(group_id) if group_id else "root"
    if gid not in reg["groups"]:
        gid = "root"
    tid = _slug_unique(clean_title, set(reg["threads"].keys()), "thread")
    now = _utc_now()
    rec = {
        "id": tid,
        "title": clean_title,
        "group_id": gid,
        "lane": clean_lane,
        "summary": "",
        "medium_term": str(medium_term or "").strip(),
        "created_at": now,
        "updated_at": now,
        "archived": False,
    }
    reg["threads"][tid] = rec
    if activate:
        reg["active_thread_id"] = tid
    _save_registry(app_id, reg, rooms_dir=rooms_dir)
    out = dict(rec)
    out["group_path"] = format_group_tree_path(reg, gid)
    out["turn_count"] = 0
    out["is_active"] = bool(activate)
    return out


def get_active_thread_id(app_id: str, rooms_dir=None) -> str:
    """Return the active thread ID for app_id (defaults to 'main')."""
    reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
    tid = sanitize_thread_id(reg.get("active_thread_id") or "main")
    return tid if tid in reg["threads"] else "main"


def set_active_thread(app_id: str, thread_id: str, rooms_dir=None) -> Dict[str, Any]:
    """Activate an existing thread in app_id."""
    reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
    tid = sanitize_thread_id(thread_id)
    if tid not in reg["threads"]:
        raise KeyError(f"Thread not found: {tid}")
    reg["active_thread_id"] = tid
    _save_registry(app_id, reg, rooms_dir=rooms_dir)
    out = dict(reg["threads"][tid])
    out["id"] = tid
    out["group_path"] = format_group_tree_path(reg, out.get("group_id"))
    return out


def move_thread_to_group(app_id: str, thread_id: str, group_id: str, rooms_dir=None) -> Dict[str, Any]:
    """Move a thread into another group inside the room's group tree."""
    reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
    tid = sanitize_thread_id(thread_id)
    gid = sanitize_group_id(group_id)
    if tid not in reg["threads"]:
        raise KeyError(f"Thread not found: {tid}")
    if gid not in reg["groups"]:
        raise KeyError(f"Group not found: {gid}")
    reg["threads"][tid]["group_id"] = gid
    reg["threads"][tid]["updated_at"] = _utc_now()
    _save_registry(app_id, reg, rooms_dir=rooms_dir)
    out = dict(reg["threads"][tid])
    out["id"] = tid
    out["group_path"] = format_group_tree_path(reg, gid)
    return out


def update_thread_metadata(
    app_id: str,
    thread_id: str,
    title: Optional[str] = None,
    summary: Optional[str] = None,
    medium_term: Optional[str] = None,
    lane: Optional[str] = None,
    archived: Optional[bool] = None,
    rooms_dir=None,
) -> Dict[str, Any]:
    """Update mutable metadata fields on an existing thread."""
    reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
    tid = sanitize_thread_id(thread_id)
    if tid not in reg["threads"]:
        raise KeyError(f"Thread not found: {tid}")
    rec = reg["threads"][tid]
    if title is not None:
        clean_title = " ".join(str(title).split()).strip()
        if clean_title:
            rec["title"] = clean_title
    if summary is not None:
        rec["summary"] = str(summary).strip()
    if medium_term is not None:
        rec["medium_term"] = str(medium_term).strip()
    if lane is not None:
        clean_lane = str(lane).strip().lower()
        if clean_lane in VALID_LANES:
            rec["lane"] = clean_lane
    if archived is not None:
        rec["archived"] = bool(archived)
    rec["updated_at"] = _utc_now()
    _save_registry(app_id, reg, rooms_dir=rooms_dir)
    out = dict(rec)
    out["id"] = tid
    out["group_path"] = format_group_tree_path(reg, rec.get("group_id"))
    return out


def touch_thread_updated(app_id: str, thread_id: Optional[str], rooms_dir=None) -> None:
    """Best-effort bump of updated_at when a registry already exists (never slows chat writes)."""
    reg_path = get_room_dir(app_id, rooms_dir=rooms_dir) / "threads.json"
    if not reg_path.is_file():
        return
    clean_tid = sanitize_thread_id(thread_id) if thread_id else "main"
    try:
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        if isinstance(reg, dict) and isinstance(reg.get("threads"), dict) and clean_tid in reg["threads"]:
            reg["threads"][clean_tid]["updated_at"] = _utc_now()
            _save_registry(app_id, reg, rooms_dir=rooms_dir)
    except (OSError, json.JSONDecodeError):
        return


def load_room_medium_term_memory(app_id: str, rooms_dir=None) -> str:
    """Read rooms/<app_id>/medium_term.md (returns '' when absent)."""
    path = get_room_dir(app_id, rooms_dir=rooms_dir) / "medium_term.md"
    if not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def save_room_medium_term_memory(app_id: str, text: str, rooms_dir=None) -> Path:
    """Atomically save rooms/<app_id>/medium_term.md."""
    cleaned = (text or "").strip()
    body = (cleaned + "\n") if cleaned else ""
    return _atomic_write_text(_medium_term_path(app_id, rooms_dir=rooms_dir), body)


def load_effective_medium_term_memory(app_id: str, thread_id: Optional[str] = None, rooms_dir=None) -> str:
    """Combine non-empty room medium_term.md, active group notes, and active thread medium_term."""
    sections: List[str] = []
    room_med = load_room_medium_term_memory(app_id, rooms_dir=rooms_dir)
    if room_med:
        sections.append(f"### Room Working Context\n{room_med}")

    reg_path = get_room_dir(app_id, rooms_dir=rooms_dir) / "threads.json"
    if reg_path.is_file():
        reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
        tid = sanitize_thread_id(thread_id) if thread_id else get_active_thread_id(app_id, rooms_dir=rooms_dir)
        tdata = reg["threads"].get(tid) or {}
        gid = sanitize_group_id(tdata.get("group_id") or "root")
        gdata = reg["groups"].get(gid) or {}
        gnotes = str(gdata.get("notes") or "").strip()
        if gnotes:
            gpath = format_group_tree_path(reg, gid)
            sections.append(f"### Group Context ({gpath})\n{gnotes}")
        tmed = str(tdata.get("medium_term") or "").strip()
        if tmed:
            sections.append(f"### Thread Context ({tdata.get('title') or tid})\n{tmed}")
    return "\n\n".join(sections).strip()


def _tokenize(text: str) -> List[str]:
    return [m.group(0).lower() for m in _TOKEN_RE.finditer(text or "")]


def _cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    na = math.sqrt(sum(a * a for a in vec_a))
    nb = math.sqrt(sum(b * b for b in vec_b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def _collect_room_chunks(
    app_id: str,
    group_id: Optional[str] = None,
    include_descendants: bool = True,
    exclude_thread_id: Optional[str] = None,
    rooms_dir=None,
) -> List[Dict[str, Any]]:
    clean_app = sanitize_room_id(app_id)
    room_dir = get_room_dir(clean_app, rooms_dir=rooms_dir)
    if not room_dir.is_dir():
        return []
    reg = ensure_thread_registry(clean_app, rooms_dir=rooms_dir)
    allowed_groups: Optional[Set[str]] = None
    if group_id:
        clean_gid = sanitize_group_id(group_id)
        if include_descendants:
            allowed_groups = get_group_descendants(clean_app, clean_gid, rooms_dir=rooms_dir)
        else:
            allowed_groups = {clean_gid}
    excl = sanitize_thread_id(exclude_thread_id) if exclude_thread_id else None

    chunks: List[Dict[str, Any]] = []
    for tid, tdata in reg["threads"].items():
        if excl and tid == excl:
            continue
        gid = sanitize_group_id(tdata.get("group_id") or "root")
        if allowed_groups is not None and gid not in allowed_groups:
            continue
        gpath = format_group_tree_path(reg, gid)
        ttitle = str(tdata.get("title") or tid)

        for field_name, role_label in (("summary", "Thread Summary"), ("medium_term", "Medium-Term Note")):
            val = str(tdata.get(field_name) or "").strip()
            if val:
                chunks.append(
                    {
                        "chunk_id": f"{clean_app}:{tid}:{field_name}",
                        "app_id": clean_app,
                        "thread_id": tid,
                        "thread_title": ttitle,
                        "group_id": gid,
                        "group_path": gpath,
                        "role": role_label,
                        "ts": str(tdata.get("updated_at") or ""),
                        "text": val,
                    }
                )

        hist_path = get_thread_history_path(clean_app, tid, rooms_dir=rooms_dir)
        if not hist_path.is_file():
            continue
        try:
            lines = hist_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for idx, line in enumerate(lines):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            role = str(obj.get("role") or "user").strip()
            if role.lower() in _SKIP_INDEX_ROLES:
                continue
            txt = " ".join(str(obj.get("text") or "").split()).strip()
            if not txt:
                continue
            chunks.append(
                {
                    "chunk_id": f"{clean_app}:{tid}:t{idx}",
                    "app_id": clean_app,
                    "thread_id": tid,
                    "thread_title": ttitle,
                    "group_id": gid,
                    "group_path": gpath,
                    "role": role,
                    "ts": str(obj.get("ts") or ""),
                    "text": txt,
                }
            )
    return chunks


def _load_embeddings_cache(app_id: str, rooms_dir=None) -> Dict[str, Dict[str, Any]]:
    path = get_room_dir(app_id, rooms_dir=rooms_dir) / "thread_embeddings.json"
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries = raw.get("vectors") if isinstance(raw, dict) else None
        return entries if isinstance(entries, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_embeddings_cache(app_id: str, vectors: Dict[str, Dict[str, Any]], model: str, rooms_dir=None) -> None:
    payload = {
        "schema": "figures-thread-embeddings/v1",
        "model": model,
        "updated_at": _utc_now(),
        "vectors": vectors,
    }
    _atomic_write_text(
        _embeddings_cache_path(app_id, rooms_dir=rooms_dir),
        json.dumps(payload, ensure_ascii=False),
    )


def index_thread_embeddings(
    app_id: str,
    api_key: str,
    model: str = "gemini-embedding-2",
    rooms_dir=None,
    embed_fn: Optional[Callable[..., List[List[float]]]] = None,
) -> Dict[str, Any]:
    """Incrementally embed non-tool thread chunks and persist vectors per room."""
    clean_app = sanitize_room_id(app_id)
    chunks = _collect_room_chunks(clean_app, rooms_dir=rooms_dir)
    cache = _load_embeddings_cache(clean_app, rooms_dir=rooms_dir)
    to_embed: List[Dict[str, Any]] = []
    cached_count = 0
    for ch in chunks:
        h = hashlib.sha256(ch["text"].encode("utf-8")).hexdigest()
        existing = cache.get(ch["chunk_id"])
        if isinstance(existing, dict) and existing.get("sha256") == h and isinstance(existing.get("vector"), list):
            cached_count += 1
        else:
            ch_copy = dict(ch)
            ch_copy["sha256"] = h
            to_embed.append(ch_copy)

    if to_embed:
        if embed_fn is None:
            from ai_lab.providers import embed_texts

            fn = embed_texts
        else:
            fn = embed_fn
        texts = [f"[{c['group_path']} / {c['thread_title']}] {c['role']}: {c['text'][:1500]}" for c in to_embed]
        vecs = fn(api_key=api_key, model=model, texts=texts)
        for ch, vec in zip(to_embed, vecs):
            cache[ch["chunk_id"]] = {"sha256": ch["sha256"], "vector": [float(v) for v in vec]}
        live_ids = {c["chunk_id"] for c in chunks}
        cache = {k: v for k, v in cache.items() if k in live_ids}
        _save_embeddings_cache(clean_app, cache, model=model, rooms_dir=rooms_dir)

    return {"indexed": len(to_embed), "cached": cached_count, "total": len(chunks)}


def _lexical_scores(query: str, chunks: List[Dict[str, Any]]) -> List[float]:
    q_tokens = _tokenize(query)
    if not chunks:
        return []
    q_low = " ".join((query or "").lower().split())
    if not q_tokens and not q_low:
        return [0.0] * len(chunks)

    doc_tokens = [_tokenize(f"{c['thread_title']} {c['group_path']} {c['text']}") for c in chunks]
    n_docs = len(doc_tokens)
    avg_dl = (sum(len(t) for t in doc_tokens) / n_docs) if n_docs else 1.0
    df: Counter[str] = Counter()
    for toks in doc_tokens:
        for tok in set(toks):
            df[tok] += 1

    scores: List[float] = []
    k1, b = 1.5, 0.75
    for idx, toks in enumerate(doc_tokens):
        tf = Counter(toks)
        dl = len(toks) or 1
        sc = 0.0
        for qt in set(q_tokens):
            freq = tf.get(qt, 0)
            if not freq:
                continue
            idf = math.log((n_docs - df[qt] + 0.5) / (df[qt] + 0.5) + 1.0)
            sc += idf * (freq * (k1 + 1.0)) / (freq + k1 * (1.0 - b + b * dl / max(avg_dl, 1.0)))
        hay = f"{chunks[idx]['thread_title']} {chunks[idx]['text']}".lower()
        if q_low and q_low in hay:
            sc += 1.5
        scores.append(sc)
    return scores


def search_threads(
    query: str,
    app_id: Optional[str] = None,
    group_id: Optional[str] = None,
    include_descendants: bool = True,
    all_rooms: bool = False,
    exclude_thread_id: Optional[str] = None,
    top_k: int = 6,
    use_embeddings: bool = False,
    use_decision_rerank: bool = False,
    cfg: Optional[Dict[str, Any]] = None,
    rooms_dir=None,
    embed_texts_fn: Optional[Callable[..., List[List[float]]]] = None,
    embed_query_fn: Optional[Callable[..., List[float]]] = None,
    decide_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Search non-tool thread history/summaries lexically, with optional embedding hybrid & Decision 2 rerank."""
    q = str(query or "").strip()
    if not q:
        return []
    if all_rooms or not app_id:
        room_ids = [r["app_id"] for r in list_rooms(rooms_dir=rooms_dir)]
    else:
        room_ids = [sanitize_room_id(app_id)]

    chunks: List[Dict[str, Any]] = []
    for rid in room_ids:
        chunks.extend(
            _collect_room_chunks(
                rid,
                group_id=group_id,
                include_descendants=include_descendants,
                exclude_thread_id=(exclude_thread_id if (app_id and rid == sanitize_room_id(app_id)) else None),
                rooms_dir=rooms_dir,
            )
        )
    if not chunks:
        return []

    lex_raw = _lexical_scores(q, chunks)
    max_lex = max(lex_raw) if lex_raw else 0.0
    lex_norm = [(s / max_lex) if max_lex > 1e-9 else 0.0 for s in lex_raw]

    method = "lexical"
    final_scores = list(lex_raw)

    if use_embeddings:
        from ai_lab.config import get_api_key

        api_key = get_api_key(cfg or {}, "gemini")
        emb_model = (cfg or {}).get("embedding_model") or "gemini-embedding-2"
        if api_key or (embed_texts_fn is not None and embed_query_fn is not None):
            try:
                for rid in room_ids:
                    index_thread_embeddings(
                        rid,
                        api_key=api_key,
                        model=emb_model,
                        rooms_dir=rooms_dir,
                        embed_fn=embed_texts_fn,
                    )
                q_fn = embed_query_fn
                if q_fn is None:
                    from ai_lab.providers import embed_query

                    q_fn = embed_query
                q_vec = q_fn(api_key=api_key, model=emb_model, query=q)
                room_caches = {rid: _load_embeddings_cache(rid, rooms_dir=rooms_dir) for rid in room_ids}
                blended: List[float] = []
                for idx, ch in enumerate(chunks):
                    entry = room_caches.get(ch["app_id"], {}).get(ch["chunk_id"]) or {}
                    vec = entry.get("vector")
                    cos = _cosine_similarity(q_vec, vec) if isinstance(vec, list) else 0.0
                    blended.append(0.65 * cos + 0.35 * lex_norm[idx])
                final_scores = blended
                method = "hybrid_embedding"
            except Exception:
                final_scores = list(lex_raw)
                method = "lexical"

    order = sorted(range(len(chunks)), key=lambda i: final_scores[i], reverse=True)
    limit = max(1, min(30, int(top_k or 6)))
    cand_indices = [i for i in order if final_scores[i] > 0.0][: max(limit, 8)]
    if not cand_indices and method == "hybrid_embedding":
        cand_indices = order[: max(limit, 8)]

    if use_decision_rerank and cand_indices:
        from ai_lab.config import get_api_key

        api_key = get_api_key(cfg or {}, "gemini")
        dec_model = (cfg or {}).get("decision_model") or "gemini-decision-2"
        if api_key or decide_fn is not None:
            try:
                rerank_slice = cand_indices[:8]
                lines = [f"Query: {q}\n"]
                questions: Dict[str, Any] = {}
                for pos, idx in enumerate(rerank_slice):
                    c = chunks[idx]
                    lines.append(f"[{pos}] ({c['thread_title']}) {c['role']}: {c['text'][:240]}")
                    questions[f"rel_{pos}"] = {
                        "type": "noul",
                        "instructions": f"Is snippet [{pos}] directly relevant to answering the Query?",
                    }
                d_fn = decide_fn
                if d_fn is None:
                    from ai_lab.providers import gemini_decide

                    d_fn = gemini_decide
                d_res = d_fn(
                    api_key=api_key,
                    input_data="\n".join(lines),
                    questions=questions,
                    model=dec_model,
                    timeout=10,
                )
                answers = (d_res or {}).get("answers") or {}
                scored_pairs = []
                for pos, idx in enumerate(rerank_slice):
                    prob = float(((answers.get(f"rel_{pos}") or {}).get("noul")) or 0.0)
                    scored_pairs.append((prob, final_scores[idx], idx))
                scored_pairs.sort(key=lambda t: (t[0], t[1]), reverse=True)
                cand_indices = [t[2] for t in scored_pairs] + cand_indices[8:]
                for prob, _orig, idx in scored_pairs:
                    final_scores[idx] = round(prob, 4)
                method = f"{method}+decision2"
            except Exception:
                pass

    results: List[Dict[str, Any]] = []
    for idx in cand_indices[:limit]:
        c = chunks[idx]
        snip = c["text"]
        if len(snip) > 260:
            snip = snip[:257].rstrip() + "..."
        results.append(
            {
                "app_id": c["app_id"],
                "thread_id": c["thread_id"],
                "thread_title": c["thread_title"],
                "group_id": c["group_id"],
                "group_path": c["group_path"],
                "role": c["role"],
                "ts": c["ts"],
                "snippet": snip,
                "score": round(float(final_scores[idx]), 4),
                "method": method,
            }
        )
    return results


_GENERIC_THREAD_TITLES = frozenset(
    {"", "new thread", "new chat", "untitled", "untitled thread", "chat", "dev", "research", "thread"}
)
_GENERIC_THREAD_TITLE_RE = re.compile(r"^(?:new\s+thread|new\s+chat|thread\s+\d+|untitled(?:\s+\d+)?)$", re.IGNORECASE)
_TITLE_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "into", "about", "just",
        "please", "can", "could", "would", "should", "will", "hey", "hello", "hi",
        "okay", "ok", "well", "lets", "let", "me", "my", "you", "your", "are", "is",
        "was", "were", "have", "has", "had", "not", "but", "what", "when", "where",
        "how", "why", "some", "more", "very", "also", "then", "now", "here", "there",
    }
)


def is_generic_thread_title(title: str) -> bool:
    """Return True only for empty/placeholder titles (never for 'Main Chat' or custom titles)."""
    clean = " ".join(str(title or "").split()).strip()
    low = clean.lower()
    if low == "main chat":
        return False
    return (low in _GENERIC_THREAD_TITLES) or bool(_GENERIC_THREAD_TITLE_RE.match(clean))


def generate_local_thread_title(first_message: str, max_words: int = 5) -> str:
    """Instant zero-token heuristic thread title from the first user turn."""
    raw = re.sub(r"```.*?```", " ", str(first_message or ""), flags=re.DOTALL)
    raw = re.sub(r"https?://\S+", " ", raw)
    raw = re.sub(r"[^\w\s'-]", " ", raw)
    words = [w.strip("'-") for w in raw.split() if len(w.strip("'-")) >= 2]
    picked = [w for w in words if w.lower() not in _TITLE_STOPWORDS]
    if not picked:
        picked = words
    if not picked:
        return ""
    chosen = picked[: max(2, int(max_words))]
    title = " ".join(w if (w.isupper() and len(w) <= 5) else w.capitalize() for w in chosen)
    return title[:42].strip()


def maybe_autotitle_thread(
    app_id: str,
    thread_id: str,
    user_message: str,
    config: Optional[Dict[str, Any]] = None,
    use_llm: bool = False,
    require_paid_model: bool = False,
    rooms_dir=None,
    chat_fn=None,
) -> Optional[str]:
    """Auto-title a newly created generic thread (never modifies 'main' or custom titles)."""
    tid = sanitize_thread_id(thread_id)
    if tid == "main":
        return None
    reg = ensure_thread_registry(app_id, rooms_dir=rooms_dir)
    rec = reg["threads"].get(tid)
    if not isinstance(rec, dict) or rec.get("auto_titled"):
        return None
    if not is_generic_thread_title(rec.get("title") or ""):
        return None

    new_title = generate_local_thread_title(user_message)
    if use_llm and (not require_paid_model) and str(user_message or "").strip():
        try:
            from ai_lab.config import get_api_key
            from ai_lab.providers import chat_complete

            cfg = config or {}
            model = str(cfg.get("companion_general_model") or "gemma-4-31b-it").strip()
            api_key = get_api_key(cfg, "gemini") if chat_fn is None else "test-key"
            if api_key or chat_fn is not None:
                call_fn = chat_fn or chat_complete
                resp = call_fn(
                    provider="gemini",
                    api_key=api_key,
                    model=model,
                    system_prompt="Return ONLY a crisp 3 to 5 word title with no quotes or punctuation.",
                    user_prompt=str(user_message or "")[:400],
                    temperature=0.2,
                    max_tokens=24,
                    timeout=12,
                    thinking_level="none",
                )
                cand = " ".join(str((resp or {}).get("text") or "").replace('"', "").replace("'", "").split()).strip()
                if 3 <= len(cand) <= 44:
                    new_title = cand
        except Exception:
            pass

    if not new_title:
        return None
    rec["title"] = new_title
    rec["auto_titled"] = True
    rec["updated_at"] = _utc_now()
    _save_registry(app_id, reg, rooms_dir=rooms_dir)
    return new_title
