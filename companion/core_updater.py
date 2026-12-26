"""Safe Core Updates & kami-local guard for Figures (non-destructive git inspection, snapshots & rollback)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess
from typing import Any, Dict, List, Optional, Sequence

from .extensions import discover_extensions

_REPO_ROOT = Path(__file__).resolve().parents[1]

CORE_EXTENSION_CONTRACT_FILES = frozenset(
    {
        "shared/ai_lab/pngtuber.py",
        "shared/ai_lab/sprite_engines.py",
        "companion/extensions.py",
        "companion/engine_settings.py",
        "companion/app.py",
    }
)


def _root_path(repo_root: Optional[Path | str] = None) -> Path:
    return Path(repo_root).expanduser().resolve() if repo_root is not None else _REPO_ROOT


def _run_git(root: Path, args: Sequence[str], timeout: float = 20.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
        check=False,
    )


def _is_git_repo(root: Path) -> bool:
    if not root.is_dir():
        return False
    res = _run_git(root, ["rev-parse", "--is-inside-work-tree"])
    return res.returncode == 0 and res.stdout.strip() == "true"


def _sanitize_label(label: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(label or "pre-update").strip()).strip("-")
    return (cleaned or "pre-update")[:32]


def _branch_exists(root: Path, branch_name: str) -> bool:
    res = _run_git(root, ["show-ref", "--verify", "--quiet", f"refs/heads/{branch_name}"])
    return res.returncode == 0


def _remote_ref_exists(root: Path, remote: str, branch: str) -> bool:
    res = _run_git(root, ["show-ref", "--verify", "--quiet", f"refs/remotes/{remote}/{branch}"])
    return res.returncode == 0


def inspect_core_update_status(
    repo_root: Optional[Path | str] = None,
    remote: str = "origin",
    branch: str = "main",
    fetch: bool = False,
    extensions_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Read-only git update & overlap inspector protecting kami-local edits and extensions."""
    root = _root_path(repo_root)
    exts = discover_extensions(extensions_dir=extensions_dir)
    ext_total = len(exts)
    ext_active = sum(1 for e in exts if e.get("status") == "active")
    ext_quarantined = [str(e.get("id")) for e in exts if e.get("status") == "quarantined"]

    base_ext_info = {
        "extensions_total": ext_total,
        "extensions_active": ext_active,
        "extensions_quarantined": ext_quarantined,
    }

    if not _is_git_repo(root):
        return {
            "ok": False,
            "is_git_repo": False,
            "repo_root": str(root),
            "branch": "",
            "head": "",
            "remote": remote,
            "remote_branch": branch,
            "has_kami_local": False,
            "dirty_files": [],
            "behind_commits": 0,
            "ahead_commits": 0,
            "incoming_files": [],
            "local_modified_files": [],
            "overlapping_files": [],
            "contract_touched": False,
            "recommendation": "not_a_git_repo",
            "summary": f"Not a git checkout: {root}",
            **base_ext_info,
        }

    fetch_error = ""
    if fetch:
        f_res = _run_git(root, ["fetch", remote, branch], timeout=35.0)
        if f_res.returncode != 0:
            fetch_error = (f_res.stderr or f_res.stdout or "git fetch failed").strip().splitlines()[0]

    cur_branch = (_run_git(root, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout or "").strip()
    head_short = (_run_git(root, ["rev-parse", "--short", "HEAD"]).stdout or "").strip()
    has_kami_local = _branch_exists(root, "kami-local")

    st_res = _run_git(root, ["status", "--porcelain", "--untracked-files=no"])
    dirty_files = [
        line[3:].strip().split(" -> ")[-1]
        for line in (st_res.stdout or "").splitlines()
        if len(line) >= 4
    ]

    remote_ref = f"{remote}/{branch}"
    behind = 0
    ahead = 0
    incoming_files: List[str] = []
    local_mod_set = set(dirty_files)

    if _remote_ref_exists(root, remote, branch):
        lr_res = _run_git(root, ["rev-list", "--left-right", "--count", f"HEAD...{remote_ref}"])
        if lr_res.returncode == 0:
            parts = lr_res.stdout.strip().split()
            if len(parts) == 2:
                ahead = int(parts[0])
                behind = int(parts[1])

        if behind > 0:
            in_res = _run_git(root, ["diff", "--name-only", f"HEAD..{remote_ref}"])
            if in_res.returncode == 0:
                incoming_files = sorted({ln.strip() for ln in in_res.stdout.splitlines() if ln.strip()})

        if ahead > 0:
            mb_res = _run_git(root, ["merge-base", "HEAD", remote_ref])
            if mb_res.returncode == 0 and mb_res.stdout.strip():
                mb = mb_res.stdout.strip()
                loc_res = _run_git(root, ["diff", "--name-only", f"{mb}..HEAD"])
                if loc_res.returncode == 0:
                    for ln in loc_res.stdout.splitlines():
                        if ln.strip():
                            local_mod_set.add(ln.strip())

    local_modified_files = sorted(local_mod_set)
    overlapping_files = sorted(set(incoming_files) & local_mod_set)
    contract_touched = bool(set(incoming_files) & CORE_EXTENSION_CONTRACT_FILES)

    if behind > 0 and overlapping_files:
        rec = "needs_kami_merge"
    elif behind > 0 and dirty_files:
        rec = "dirty_working_tree"
    elif behind > 0:
        rec = "safe_fast_forward"
    else:
        rec = "up_to_date"

    if rec == "safe_fast_forward":
        summary = f"Update ready: {behind} commit(s) behind {remote_ref}, 0 overlapping files (safe fast-forward)."
    elif rec == "needs_kami_merge":
        summary = (
            f"Manual/Kami merge needed: {behind} incoming commit(s) overlap "
            f"{len(overlapping_files)} local file(s): {', '.join(overlapping_files[:4])}."
        )
    elif rec == "dirty_working_tree":
        summary = f"{behind} commit(s) behind {remote_ref}; commit or snapshot {len(dirty_files)} dirty file(s) first."
    else:
        summary = f"Core up to date on '{cur_branch}' @ {head_short}."
        if ahead > 0:
            summary += f" ({ahead} local commit(s) ahead)"
    if contract_touched and behind > 0:
        summary += " [Contract files touched — check extensions after update.]"
    if fetch_error:
        summary += f" [Fetch warning: {fetch_error}]"

    return {
        "ok": True,
        "is_git_repo": True,
        "repo_root": str(root),
        "branch": cur_branch,
        "head": head_short,
        "remote": remote,
        "remote_branch": branch,
        "has_kami_local": has_kami_local,
        "dirty_files": dirty_files,
        "behind_commits": behind,
        "ahead_commits": ahead,
        "incoming_files": incoming_files,
        "local_modified_files": local_modified_files,
        "overlapping_files": overlapping_files,
        "contract_touched": contract_touched,
        "fetch_error": fetch_error,
        "recommendation": rec,
        "summary": summary,
        **base_ext_info,
    }


def list_core_rollback_snapshots(repo_root: Optional[Path | str] = None) -> List[str]:
    """List ``figures-backup-*`` rollback tags sorted newest-first."""
    root = _root_path(repo_root)
    if not _is_git_repo(root):
        return []
    res = _run_git(root, ["tag", "--list", "figures-backup-*", "--sort=-creatordate"])
    if res.returncode != 0:
        return []
    return [ln.strip() for ln in (res.stdout or "").splitlines() if ln.strip()]


def create_core_rollback_snapshot(
    repo_root: Optional[Path | str] = None,
    label: str = "pre-update",
) -> Dict[str, Any]:
    """Tag HEAD with a rollback snapshot and maintain the ``kami-local`` safety ref."""
    root = _root_path(repo_root)
    if not _is_git_repo(root):
        return {"ok": False, "error": f"Not a git checkout: {root}", "summary": "Not a git checkout."}

    head = (_run_git(root, ["rev-parse", "--short", "HEAD"]).stdout or "").strip()
    cur_branch = (_run_git(root, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout or "").strip()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    clean_lbl = _sanitize_label(label)
    tag = f"figures-backup-{clean_lbl}-{stamp}"
    # Avoid tag collision if invoked twice inside the same second
    suffix = 1
    existing = set(list_core_rollback_snapshots(root))
    while tag in existing:
        suffix += 1
        tag = f"figures-backup-{clean_lbl}-{stamp}-{suffix}"

    t_res = _run_git(root, ["tag", tag, "HEAD"])
    if t_res.returncode != 0:
        err = (t_res.stderr or t_res.stdout or "git tag failed").strip()
        return {"ok": False, "error": err, "summary": f"Snapshot failed: {err}"}

    kami_local_ref = ""
    if cur_branch != "kami-local":
        b_res = _run_git(root, ["branch", "-f", "kami-local", "HEAD"])
        if b_res.returncode == 0:
            kami_local_ref = "refs/heads/kami-local"
    else:
        kami_local_ref = "refs/heads/kami-local"

    return {
        "ok": True,
        "tag": tag,
        "head": head,
        "kami_local_ref": kami_local_ref,
        "summary": f"Snapshot created: {tag} @ {head}" + (" (updated kami-local ref)." if kami_local_ref else "."),
    }


def apply_safe_core_update(
    repo_root: Optional[Path | str] = None,
    remote: str = "origin",
    branch: str = "main",
    extensions_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Safely fast-forward from upstream only when tree is clean and zero local files overlap."""
    root = _root_path(repo_root)
    if not _is_git_repo(root):
        return {"ok": False, "blocked_reason": "not_a_git_repo", "summary": f"Not a git checkout: {root}"}

    f_res = _run_git(root, ["fetch", remote, branch], timeout=35.0)
    if f_res.returncode != 0:
        err = (f_res.stderr or f_res.stdout or "git fetch failed").strip()
        return {"ok": False, "blocked_reason": "fetch_failed", "error": err, "summary": f"Fetch failed: {err}"}

    status = inspect_core_update_status(
        repo_root=root,
        remote=remote,
        branch=branch,
        fetch=False,
        extensions_dir=extensions_dir,
    )
    rec = status["recommendation"]
    if rec != "safe_fast_forward":
        return {
            "ok": False,
            "blocked_reason": rec,
            "overlapping_files": status.get("overlapping_files") or [],
            "dirty_files": status.get("dirty_files") or [],
            "status": status,
            "summary": status["summary"],
        }

    snap = create_core_rollback_snapshot(root, label="pre-update")
    if not snap.get("ok"):
        return {
            "ok": False,
            "blocked_reason": "snapshot_failed",
            "error": snap.get("error", ""),
            "summary": snap.get("summary", "Rollback snapshot failed."),
        }

    m_res = _run_git(root, ["merge", "--ff-only", f"{remote}/{branch}"])
    if m_res.returncode != 0:
        err = (m_res.stderr or m_res.stdout or "git merge --ff-only failed").strip()
        return {
            "ok": False,
            "blocked_reason": "ff_merge_failed",
            "snapshot_tag": snap["tag"],
            "error": err,
            "summary": f"Fast-forward blocked (snapshot {snap['tag']} preserved): {err}",
        }

    new_head = (_run_git(root, ["rev-parse", "--short", "HEAD"]).stdout or "").strip()
    exts = discover_extensions(extensions_dir=extensions_dir)
    quarantined = [str(e.get("id")) for e in exts if e.get("status") == "quarantined"]
    summary = f"Updated cleanly to {new_head} (rollback tag: {snap['tag']})."
    if quarantined:
        summary += f" Quarantined extensions to review: {', '.join(quarantined)}."
    return {
        "ok": True,
        "snapshot_tag": snap["tag"],
        "new_head": new_head,
        "quarantined_extensions": quarantined,
        "summary": summary,
    }


def rollback_core_update(
    repo_root: Optional[Path | str] = None,
    tag_name: str = "",
) -> Dict[str, Any]:
    """Non-destructively switch to a recovery branch at a ``figures-backup-*`` tag."""
    root = _root_path(repo_root)
    if not _is_git_repo(root):
        return {"ok": False, "error": f"Not a git checkout: {root}", "summary": "Not a git checkout."}

    tag = str(tag_name or "").strip()
    if not tag.startswith("figures-backup-"):
        return {
            "ok": False,
            "error": f"Invalid rollback tag: {tag!r} (must start with 'figures-backup-').",
            "summary": "Refused: invalid rollback tag name.",
        }
    known = set(list_core_rollback_snapshots(root))
    if tag not in known:
        return {"ok": False, "error": f"Rollback tag not found: {tag}", "summary": f"Tag not found: {tag}"}

    st_res = _run_git(root, ["status", "--porcelain", "--untracked-files=no"])
    dirty = [ln[3:].strip() for ln in (st_res.stdout or "").splitlines() if len(ln) >= 4]
    if dirty:
        return {
            "ok": False,
            "error": "Working tree has uncommitted tracked changes.",
            "dirty_files": dirty,
            "summary": f"Rollback refused: commit or stash {len(dirty)} dirty file(s) first.",
        }

    short_id = (_run_git(root, ["rev-parse", "--short", tag]).stdout or "").strip() or "snap"
    rec_branch = f"figures-rollback-{short_id}"
    idx = 1
    while _branch_exists(root, rec_branch):
        idx += 1
        rec_branch = f"figures-rollback-{short_id}-{idx}"

    co_res = _run_git(root, ["checkout", "-b", rec_branch, tag])
    if co_res.returncode != 0:
        err = (co_res.stderr or co_res.stdout or "git checkout failed").strip()
        return {"ok": False, "error": err, "summary": f"Rollback failed: {err}"}

    return {
        "ok": True,
        "tag": tag,
        "branch": rec_branch,
        "head": short_id,
        "summary": f"Checked out recovery branch '{rec_branch}' at {tag} ({short_id}).",
    }
