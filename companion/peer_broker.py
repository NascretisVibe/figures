"""Cross-agent Peer Broker: Project Directory Registry, Task Queue & safe `agy` wake helper."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Sequence
import uuid

from .rooms import DEFAULT_ROOMS_DIR, _atomic_write_text, load_room_goal, sanitize_room_id

REPO_ROOT = Path(__file__).resolve().parents[1]
VALID_TASK_STATUSES = ("open", "claimed", "done", "cancelled")
_MAX_TASKS = 80
_MAX_PROJECTS = 120


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _broker_dir(rooms_dir: Optional[Path | str] = None) -> Path:
    base = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    d = base / "_peer_broker"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _projects_path(rooms_dir: Optional[Path | str] = None) -> Path:
    return _broker_dir(rooms_dir) / "projects.json"


def _tasks_path(rooms_dir: Optional[Path | str] = None) -> Path:
    return _broker_dir(rooms_dir) / "tasks.json"


def _read_json_list(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
    except (OSError, json.JSONDecodeError):
        pass
    return []


def _write_json_list(path: Path, items: List[Dict[str, Any]]) -> None:
    _atomic_write_text(path, json.dumps(items, indent=2, ensure_ascii=False) + "\n")


def _sanitize_project_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(name or "").strip()).strip("-._")
    return cleaned[:64] or "project"


def _sanitize_agent_id(agent_id: str, default: str = "github_copilot") -> str:
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", str(agent_id or "").strip().lower()).strip("_-")
    return cleaned[:48] or default


def _git_branch(repo_path: Path) -> str:
    if not repo_path.is_dir():
        return ""
    head_file = repo_path / ".git" / "HEAD"
    if head_file.is_file():
        try:
            raw = head_file.read_text(encoding="utf-8", errors="ignore").strip()
            if raw.startswith("ref: refs/heads/"):
                return raw[len("ref: refs/heads/") :]
            if raw:
                return raw[:8]
        except OSError:
            pass
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_path), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2.5,
            check=False,
        )
        if proc.returncode == 0:
            return (proc.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


def _default_scan_roots() -> List[Path]:
    roots: List[Path] = []
    parent = REPO_ROOT.parent
    if parent.is_dir():
        roots.append(parent)
    try:
        from ai_lab.config import load_config

        cfg = load_config()
        raw_sr = str((cfg or {}).get("companion_storage_room_dir") or "").strip()
        if raw_sr:
            sr = Path(raw_sr).expanduser()
            if sr.is_dir() and sr.resolve() not in {r.resolve() for r in roots}:
                roots.append(sr)
    except Exception:
        pass
    return roots


def _matching_room_goal(project_name: str, rooms_dir: Optional[Path | str] = None) -> str:
    base = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    candidates = [sanitize_room_id(project_name)]
    low = (project_name or "").lower()
    if "desktop_companion" in low or "figures" in low:
        candidates.append("pepako_puppet")
    if "copilot" in low:
        candidates.append("github_copilot")
    for cid in candidates:
        goal_file = base / cid / "current_goal.txt"
        if goal_file.is_file():
            try:
                g = load_room_goal(cid, rooms_dir=rooms_dir)
                if g:
                    return g
            except Exception:
                pass
    return ""


def register_project(
    name: str,
    path: str | Path,
    tags: Sequence[str] = (),
    notes: str = "",
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Register or update a named project directory bookmark for cross-agent handoffs."""
    raw_name = str(name or "").strip()
    raw_path = str(path or "").strip()
    if not raw_path:
        return {"ok": False, "error": "path is required"}
    proj_path = Path(raw_path).expanduser()
    try:
        resolved = str(proj_path.resolve())
    except OSError:
        resolved = str(proj_path)
    clean_name = _sanitize_project_name(raw_name or proj_path.name)
    tag_list: List[str] = []
    if isinstance(tags, str):
        raw_tags = [t.strip() for t in tags.split(",") if t.strip()]
    else:
        raw_tags = [str(t).strip() for t in (tags or ()) if str(t).strip()]
    for t in raw_tags:
        lt = t.lower()[:32]
        if lt and lt not in tag_list:
            tag_list.append(lt)

    entry: Dict[str, Any] = {
        "name": clean_name,
        "path": resolved,
        "exists": Path(resolved).is_dir(),
        "tags": tag_list[:12],
        "notes": str(notes or "").strip()[:400],
        "source": "registered",
        "updated_at": _now_iso(),
    }
    pfile = _projects_path(rooms_dir)
    items = _read_json_list(pfile)
    replaced = False
    for idx, cur in enumerate(items):
        if str(cur.get("name") or "").lower() == clean_name.lower():
            items[idx] = entry
            replaced = True
            break
    if not replaced:
        items.append(entry)
    items = items[-_MAX_PROJECTS:]
    _write_json_list(pfile, items)
    return {"ok": True, "project": entry, "replaced": replaced}


def unregister_project(name: str, rooms_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    """Remove a registered project directory bookmark by name (never deletes files on disk)."""
    target = str(name or "").strip().lower()
    if not target:
        return {"ok": False, "error": "name is required"}
    pfile = _projects_path(rooms_dir)
    items = _read_json_list(pfile)
    kept = [it for it in items if str(it.get("name") or "").strip().lower() != target]
    if len(kept) == len(items):
        return {"ok": False, "error": f"Project '{name}' is not in the registered list."}
    _write_json_list(pfile, kept)
    return {"ok": True, "removed": name}


def crawl_git_repos(
    scan_roots: Optional[Sequence[Path | str]] = None,
    max_depth: int = 2,
) -> List[Dict[str, Any]]:
    """Read-only scan for git repositories up to ``max_depth`` beneath ``scan_roots``."""
    roots: List[Path] = []
    if scan_roots is not None:
        for r in scan_roots:
            rp = Path(r).expanduser()
            if rp.is_dir():
                roots.append(rp)
    else:
        roots = _default_scan_roots()

    depth_cap = max(0, min(4, int(max_depth)))
    skip_names = {"node_modules", ".git", "__pycache__", "venv", ".venv", "dist", "build", ".cache"}
    seen: set[str] = set()
    found: List[Dict[str, Any]] = []

    def _scan(cur: Path, depth: int) -> None:
        try:
            key = str(cur.resolve())
        except OSError:
            return
        if (cur / ".git").exists():
            if key not in seen:
                seen.add(key)
                found.append(
                    {
                        "name": cur.name,
                        "path": key,
                        "exists": True,
                        "tags": [],
                        "notes": "",
                        "source": "discovered",
                        "branch": _git_branch(cur),
                    }
                )
            return
        if depth >= depth_cap:
            return
        try:
            children = sorted(cur.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return
        for child in children:
            if not child.is_dir():
                continue
            if child.name.startswith(".") or child.name in skip_names:
                continue
            _scan(child, depth + 1)

    for base in roots:
        _scan(base, 0)
    return found[:_MAX_PROJECTS]


def list_projects(
    rooms_dir: Optional[Path | str] = None,
    scan_roots: Optional[Sequence[Path | str]] = None,
    include_discovered: bool = True,
) -> List[Dict[str, Any]]:
    """Merge registered project bookmarks and auto-discovered git repos deduplicated by path."""
    merged: List[Dict[str, Any]] = []
    seen_paths: set[str] = set()
    for reg in _read_json_list(_projects_path(rooms_dir)):
        raw_p = str(reg.get("path") or "").strip()
        if not raw_p:
            continue
        pp = Path(raw_p).expanduser()
        try:
            key = str(pp.resolve())
        except OSError:
            key = raw_p
        seen_paths.add(key)
        exists = pp.is_dir()
        item = dict(reg)
        item["path"] = key
        item["exists"] = exists
        item["source"] = "registered"
        item["branch"] = _git_branch(pp) if exists else ""
        item["room_goal"] = _matching_room_goal(str(item.get("name") or ""), rooms_dir=rooms_dir)
        merged.append(item)

    if include_discovered:
        for disc in crawl_git_repos(scan_roots=scan_roots):
            key = str(disc.get("path") or "")
            if key in seen_paths:
                continue
            seen_paths.add(key)
            item = dict(disc)
            item["room_goal"] = _matching_room_goal(str(item.get("name") or ""), rooms_dir=rooms_dir)
            merged.append(item)
    return merged


def resolve_project(
    query: str,
    rooms_dir: Optional[Path | str] = None,
    scan_roots: Optional[Sequence[Path | str]] = None,
) -> Dict[str, Any]:
    """Resolve a project folder by exact name, tag, substring, or path fragment."""
    q = str(query or "").strip()
    if not q:
        return {"ok": False, "error": "query is required", "query": "", "best": None, "matches": []}
    ql = q.lower()
    scored: List[tuple[int, Dict[str, Any]]] = []
    for proj in list_projects(rooms_dir=rooms_dir, scan_roots=scan_roots, include_discovered=True):
        name = str(proj.get("name") or "").lower()
        path = str(proj.get("path") or "").lower()
        tags = [str(t).lower() for t in (proj.get("tags") or ())]
        notes = str(proj.get("notes") or "").lower()
        score = 0
        if name == ql:
            score = 100
        elif ql in tags:
            score = 85
        elif name.startswith(ql):
            score = 70
        elif ql in name:
            score = 55
        elif ql in path:
            score = 40
        elif ql in notes:
            score = 25
        if score > 0:
            if proj.get("source") == "registered":
                score += 5
            scored.append((score, proj))
    scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("name") or "").lower()))
    matches = [p for _s, p in scored[:10]]
    return {
        "ok": True,
        "query": q,
        "best": matches[0] if matches else None,
        "matches": matches,
    }


def delegate_task(
    title: str,
    prompt: str,
    to_agent: str = "github_copilot",
    from_agent: str = "antigravity",
    project_name: str = "",
    project_path: str = "",
    acceptance: str = "",
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Create a cross-agent handoff task inside the shared Figures Peer Broker queue."""
    clean_title = " ".join(str(title or "").split())[:120]
    clean_prompt = str(prompt or "").strip()[:4000]
    if not clean_title or not clean_prompt:
        return {"ok": False, "error": "title and prompt are required"}

    pname = str(project_name or "").strip()[:80]
    ppath = str(project_path or "").strip()
    if pname and not ppath:
        res = resolve_project(pname, rooms_dir=rooms_dir)
        if res.get("best"):
            ppath = str(res["best"].get("path") or "")
            pname = str(res["best"].get("name") or pname)
    elif ppath:
        ppath = str(Path(ppath).expanduser())
        if not pname:
            pname = Path(ppath).name

    now = _now_iso()
    task: Dict[str, Any] = {
        "id": f"task_{uuid.uuid4().hex[:8]}",
        "title": clean_title,
        "prompt": clean_prompt,
        "to_agent": _sanitize_agent_id(to_agent, default="github_copilot"),
        "from_agent": _sanitize_agent_id(from_agent, default="antigravity"),
        "project_name": pname,
        "project_path": ppath,
        "acceptance": str(acceptance or "").strip()[:800],
        "status": "open",
        "claimed_by": "",
        "summary": "",
        "changed_files": [],
        "created_at": now,
        "updated_at": now,
    }
    tfile = _tasks_path(rooms_dir)
    tasks = _read_json_list(tfile)
    tasks.append(task)
    tasks = tasks[-_MAX_TASKS:]
    _write_json_list(tfile, tasks)
    return {"ok": True, "task": task}


def list_tasks(
    to_agent: Optional[str] = None,
    from_agent: Optional[str] = None,
    status: Optional[str] = None,
    rooms_dir: Optional[Path | str] = None,
) -> List[Dict[str, Any]]:
    """List peer broker tasks filtered optionally by recipient, sender, or status (newest first)."""
    tasks = _read_json_list(_tasks_path(rooms_dir))
    f_to = _sanitize_agent_id(to_agent, default="") if to_agent else ""
    f_from = _sanitize_agent_id(from_agent, default="") if from_agent else ""
    f_st = str(status or "").strip().lower()
    out: List[Dict[str, Any]] = []
    for t in reversed(tasks):
        if f_to and str(t.get("to_agent") or "").lower() != f_to:
            continue
        if f_from and str(t.get("from_agent") or "").lower() != f_from:
            continue
        if f_st and str(t.get("status") or "").lower() != f_st:
            continue
        out.append(t)
    return out


def _get_task_mut(task_id: str, rooms_dir: Optional[Path | str] = None) -> tuple[Path, List[Dict[str, Any]], int]:
    tid = str(task_id or "").strip()
    tfile = _tasks_path(rooms_dir)
    tasks = _read_json_list(tfile)
    for idx, t in enumerate(tasks):
        if str(t.get("id") or "") == tid:
            return tfile, tasks, idx
    return tfile, tasks, -1


def claim_task(
    task_id: str,
    agent_id: str,
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Claim an open peer broker task."""
    tfile, tasks, idx = _get_task_mut(task_id, rooms_dir=rooms_dir)
    if idx < 0:
        return {"ok": False, "error": f"Task not found: {task_id}"}
    task = tasks[idx]
    task["status"] = "claimed"
    task["claimed_by"] = _sanitize_agent_id(agent_id, default="agent")
    task["updated_at"] = _now_iso()
    _write_json_list(tfile, tasks)
    return {"ok": True, "task": task}


def complete_task(
    task_id: str,
    summary: str,
    changed_files: Sequence[str] = (),
    status: str = "done",
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Mark a peer broker task complete (or cancelled) with a concise summary."""
    tfile, tasks, idx = _get_task_mut(task_id, rooms_dir=rooms_dir)
    if idx < 0:
        return {"ok": False, "error": f"Task not found: {task_id}"}
    st = str(status or "done").strip().lower()
    if st not in VALID_TASK_STATUSES:
        st = "done"
    task = tasks[idx]
    task["status"] = st
    task["summary"] = str(summary or "").strip()[:1200]
    if isinstance(changed_files, str):
        cf = [x.strip() for x in changed_files.split(",") if x.strip()]
    else:
        cf = [str(x).strip() for x in (changed_files or ()) if str(x).strip()]
    task["changed_files"] = cf[:40]
    task["updated_at"] = _now_iso()
    _write_json_list(tfile, tasks)
    return {"ok": True, "task": task}


def cancel_task(
    task_id: str,
    reason: str = "",
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Cancel a peer broker task."""
    return complete_task(
        task_id,
        summary=str(reason or "Cancelled by user.").strip(),
        changed_files=(),
        status="cancelled",
        rooms_dir=rooms_dir,
    )


def format_handoff_prompt(task: Dict[str, Any]) -> str:
    """Render a clean copyable handoff prompt for Antigravity or GitHub Copilot."""
    tid = str(task.get("id") or "task")
    title = str(task.get("title") or "Untitled task")
    frm = str(task.get("from_agent") or "peer")
    to = str(task.get("to_agent") or "peer")
    pname = str(task.get("project_name") or "").strip()
    ppath = str(task.get("project_path") or "").strip()
    acc = str(task.get("acceptance") or "").strip()
    prompt = str(task.get("prompt") or "").strip()

    lines = [
        f"[Figures Peer Task {tid}] {title}",
        f"From: {frm} -> To: {to}",
    ]
    if pname or ppath:
        lines.append(f"Project: {pname or Path(ppath).name} ({ppath or 'unresolved path'})")
    lines.append("")
    lines.append(prompt)
    if acc:
        lines.append("")
        lines.append(f"Acceptance Criteria: {acc}")
    lines.append("")
    lines.append(
        f"When done, call the Figures MCP tool `figures_complete_task` with "
        f"`task_id=\"{tid}\"`, a short `summary`, and `changed_files`."
    )
    return "\n".join(lines)


def build_agy_wake_command(task: Dict[str, Any], interactive: bool = False) -> List[str]:
    """Build a safe `agy` CLI command for a peer task (never passes --dangerously-skip-permissions)."""
    agy_bin = shutil.which("agy") or "agy"
    cmd: List[str] = [agy_bin]
    raw_proj = str(task.get("project_path") or "").strip()
    if raw_proj and Path(raw_proj).expanduser().is_dir():
        cmd.extend(["--add-dir", str(Path(raw_proj).expanduser().resolve())])
    prompt_txt = format_handoff_prompt(task)
    cmd.extend(["-i" if interactive else "-p", prompt_txt])
    return cmd


def wake_antigravity_for_task(
    task_id: str,
    rooms_dir: Optional[Path | str] = None,
    interactive: bool = False,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Dispatch a queued task to the `agy` CLI (user-gated, non-blocking, safe flags only)."""
    _tfile, tasks, idx = _get_task_mut(task_id, rooms_dir=rooms_dir)
    if idx < 0:
        return {"ok": False, "error": f"Task not found: {task_id}"}
    task = tasks[idx]
    cmd = build_agy_wake_command(task, interactive=interactive)
    if dry_run:
        return {"ok": True, "dry_run": True, "task_id": task["id"], "command": cmd}
    agy_bin = shutil.which("agy")
    if not agy_bin:
        return {"ok": False, "error": "The `agy` CLI binary was not found on PATH.", "command": cmd}
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {"ok": True, "dry_run": False, "task_id": task["id"], "pid": proc.pid, "command": cmd}
    except OSError as exc:
        return {"ok": False, "error": f"Failed to launch agy: {exc}", "command": cmd}
