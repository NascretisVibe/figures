"""Persistent per-app JSONL chat history for cross-session continuity."""

from datetime import datetime, timezone
import json
from pathlib import Path

from .rooms import ensure_room, sanitize_room_id
from .threads import get_thread_history_path, touch_thread_updated

DEFAULT_HISTORY_DIR = Path.home() / ".config" / "ai_gimp_addons" / "history"


def _history_file(app_id, history_dir=None, rooms_dir=None, thread_id=None):
    if history_dir is not None:
        base = Path(history_dir)
        clean_id = sanitize_room_id(app_id)
        if thread_id and str(thread_id).strip().lower() not in ("", "main"):
            from .threads import sanitize_thread_id

            return base / clean_id / f"{sanitize_thread_id(thread_id)}.jsonl"
        return base / f"{clean_id}.jsonl"
    if thread_id and str(thread_id).strip().lower() not in ("", "main"):
        return get_thread_history_path(app_id, thread_id=thread_id, rooms_dir=rooms_dir)
    return ensure_room(app_id, rooms_dir=rooms_dir)["history_path"]


def append_chat_turn(app_id, role, text, history_dir=None, rooms_dir=None, thread_id=None):
    """Append a single chat turn to room/thread JSONL (or legacy history_dir/<app_id>.jsonl)."""
    clean = (text or "").strip()
    if not clean:
        return None
    path = _history_file(app_id, history_dir=history_dir, rooms_dir=rooms_dir, thread_id=thread_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "role": str(role or "user"),
        "text": clean,
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    if history_dir is None:
        touch_thread_updated(app_id, thread_id, rooms_dir=rooms_dir)
    return path


def load_recent_chat(app_id, limit=10, history_dir=None, rooms_dir=None, thread_id=None, exclude_roles=None):
    """Load the most recent chat turns for app_id (and optional thread_id / role filter)."""
    path = _history_file(app_id, history_dir=history_dir, rooms_dir=rooms_dir, thread_id=thread_id)
    if not path.exists():
        return []
    excl = {str(r).strip().lower() for r in (exclude_roles or ()) if str(r).strip()}
    turns = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict) and obj.get("text"):
                    role_s = str(obj.get("role") or "user")
                    if excl and role_s.strip().lower() in excl:
                        continue
                    turns.append(
                        {
                            "role": role_s,
                            "text": str(obj.get("text")),
                            "ts": str(obj.get("ts") or ""),
                        }
                    )
            except json.JSONDecodeError:
                continue
    except OSError:
        return []
    if limit and len(turns) > limit:
        return turns[-limit:]
    return turns


def clear_chat_history(app_id, history_dir=None, rooms_dir=None, thread_id=None):
    """Delete persisted chat history for app_id (or specific thread_id)."""
    path = _history_file(app_id, history_dir=history_dir, rooms_dir=rooms_dir, thread_id=thread_id)
    if path.exists():
        path.unlink()
        return True
    return False


def compact_chat_history_local(app_id, keep_recent=4, history_dir=None, rooms_dir=None, thread_id=None):
    """Deterministically summarize older chat turns into one Compact Summary record with .bak backup."""
    import os
    import shutil

    path = _history_file(app_id, history_dir=history_dir, rooms_dir=rooms_dir, thread_id=thread_id)
    turns = load_recent_chat(app_id, limit=0, history_dir=history_dir, rooms_dir=rooms_dir, thread_id=thread_id)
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

    bak_path = path.with_name(f"{path.name}.bak")
    if path.is_file():
        shutil.copy2(path, bak_path)

    older = turns[:-keep]
    recent = turns[-keep:]
    parts = []
    for t in older:
        snippet = " ".join(str(t.get("text") or "").split())[:90]
        if snippet:
            parts.append(f"{t.get('role', 'user')}: {snippet}")
    summary = " | ".join(parts)
    if len(summary) > 650:
        summary = summary[:647].rstrip() + "..."

    compact_rec = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "role": "Compact Summary",
        "text": summary,
    }
    records = [compact_rec] + [
        {
            "ts": t.get("ts") or datetime.now(timezone.utc).isoformat(),
            "role": str(t.get("role") or "user"),
            "text": str(t.get("text") or ""),
        }
        for t in recent
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)
    return {
        "compacted": True,
        "before_turns": len(turns),
        "after_turns": len(records),
        "summary": summary,
        "backup_path": str(bak_path),
        "mode": "local",
    }


def rewind_chat_history(app_id, drop_turns=2, history_dir=None, rooms_dir=None, thread_id=None):
    """Remove the last N chat records from history JSONL after saving a .rewind.bak backup."""
    import os
    import shutil

    path = _history_file(app_id, history_dir=history_dir, rooms_dir=rooms_dir, thread_id=thread_id)
    if not path.is_file():
        return {"rewound": False, "before_turns": 0, "after_turns": 0, "removed_turns": 0, "backup_path": ""}
    raw_lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not raw_lines:
        return {"rewound": False, "before_turns": 0, "after_turns": 0, "removed_turns": 0, "backup_path": ""}
    bak_path = path.with_name(f"{path.name}.rewind.bak")
    shutil.copy2(path, bak_path)
    drop_n = max(1, int(drop_turns))
    kept = raw_lines[:-drop_n] if drop_n < len(raw_lines) else []
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(("\n".join(kept) + "\n") if kept else "", encoding="utf-8")
    os.replace(tmp, path)
    return {
        "rewound": True,
        "before_turns": len(raw_lines),
        "after_turns": len(kept),
        "removed_turns": len(raw_lines) - len(kept),
        "backup_path": str(bak_path),
    }


def restore_chat_rewind_backup(app_id, history_dir=None, rooms_dir=None, thread_id=None):
    """Restore history JSONL from <name>.rewind.bak if present."""
    import os
    import shutil

    path = _history_file(app_id, history_dir=history_dir, rooms_dir=rooms_dir, thread_id=thread_id)
    bak_path = path.with_name(f"{path.name}.rewind.bak")
    if not bak_path.is_file():
        return {"restored": False, "path": str(path), "backup_path": str(bak_path)}
    tmp = path.with_name(f".{path.name}.tmp")
    shutil.copy2(bak_path, tmp)
    os.replace(tmp, path)
    return {"restored": True, "path": str(path), "backup_path": str(bak_path)}
