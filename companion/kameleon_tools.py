"""Safe `kameleon` CLI helpers for KDEvalley Kompanions (Kori, Konqi, Katie)."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Callable, Dict, List, Optional

_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9 ._@:-]{1,80}$")
_SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


def _find_kameleon_bin(runner: Optional[Callable[..., Any]]) -> Optional[str]:
    if runner is not None:
        return "kameleon"
    found = shutil.which("kameleon")
    if found:
        return found
    local_bin = Path.home() / ".local" / "bin" / "kameleon"
    if local_bin.is_file():
        return str(local_bin)
    return None


def _run_kameleon_json(
    args: List[str],
    *,
    runner: Optional[Callable[..., Any]] = None,
    timeout: int = 25,
) -> Dict[str, Any]:
    exe = _find_kameleon_bin(runner)
    if not exe:
        return {
            "ok": False,
            "data": None,
            "error": "kameleon CLI not found on PATH or ~/.local/bin/kameleon.",
        }
    exec_fn = runner or subprocess.run
    cmd = [exe, "--json", *args]
    try:
        proc = exec_fn(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "data": None, "error": f"kameleon command failed: {exc}"}

    raw_out = (getattr(proc, "stdout", "") or "").strip()
    raw_err = (getattr(proc, "stderr", "") or "").strip()
    rc = int(getattr(proc, "returncode", 1))
    if rc != 0:
        detail = raw_err or raw_out or f"exit code {rc}"
        return {"ok": False, "data": None, "error": detail[:320]}

    if not raw_out:
        return {"ok": True, "data": None, "error": ""}
    try:
        return {"ok": True, "data": json.loads(raw_out), "error": ""}
    except json.JSONDecodeError:
        return {"ok": True, "data": {"raw": raw_out}, "error": ""}


def fetch_kameleon_profiles(
    runner: Optional[Callable[..., Any]] = None,
    timeout: int = 15,
) -> Dict[str, Any]:
    """List saved Kameleon Plasma 6 theme profiles via ``kameleon --json list``."""
    res = _run_kameleon_json(["list"], runner=runner, timeout=timeout)
    if not res["ok"]:
        return {
            "ok": False,
            "profiles": [],
            "count": 0,
            "summary": f"Could not list Kameleon profiles: {res['error']}",
        }

    raw = res["data"]
    profiles = raw if isinstance(raw, list) else []
    cleaned: List[Dict[str, Any]] = []
    for p in profiles:
        if not isinstance(p, dict):
            continue
        cleaned.append(
            {
                "slug": str(p.get("slug") or ""),
                "name": str(p.get("name") or p.get("slug") or ""),
                "description": str(p.get("description") or ""),
                "enabled_modules": list(p.get("enabled_modules") or []),
                "tags": list(p.get("tags") or []),
            }
        )
    if not cleaned:
        summary = "No saved Kameleon profiles yet."
    else:
        preview = ", ".join(p["slug"] for p in cleaned[:8])
        more = f" (+{len(cleaned) - 8} more)" if len(cleaned) > 8 else ""
        summary = f"{len(cleaned)} Kameleon profile(s): {preview}{more}"
    return {
        "ok": True,
        "profiles": cleaned,
        "count": len(cleaned),
        "summary": summary,
    }


def _count_doctor_issues(node: Any) -> int:
    if isinstance(node, dict):
        count = 0
        sev = str(node.get("severity") or node.get("status") or "").lower()
        if sev in ("warning", "warn", "error", "critical", "action_required", "broken"):
            count += 1
        for k, v in node.items():
            if k in ("warnings", "issues", "errors", "findings", "hazards") and isinstance(v, list):
                count += len(v)
            elif isinstance(v, (dict, list)):
                if k not in ("markdown", "raw"):
                    count += _count_doctor_issues(v)
        return count
    if isinstance(node, list):
        return sum(_count_doctor_issues(it) for it in node)
    return 0


def fetch_kameleon_doctor(
    runner: Optional[Callable[..., Any]] = None,
    timeout: int = 25,
) -> Dict[str, Any]:
    """Run ``kameleon --json doctor-report`` and summarize active profile & health warnings."""
    res = _run_kameleon_json(["doctor-report"], runner=runner, timeout=timeout)
    if not res["ok"]:
        return {
            "ok": False,
            "version": "",
            "active_profile": "",
            "warning_count": 0,
            "summary": f"Kameleon doctor failed: {res['error']}",
            "raw": None,
        }

    data = res["data"] if isinstance(res["data"], dict) else {}
    version = str(data.get("version") or "")
    active = str(data.get("active_profile_slug") or "(none)")
    health = data.get("theme_health")
    kwin = data.get("kwin_effects")

    health_warns = _count_doctor_issues(health) if health is not None else 0
    kwin_warns = _count_doctor_issues(kwin) if kwin is not None else 0
    total_warns = health_warns + kwin_warns

    ver_lbl = f" v{version}" if version else ""
    if total_warns == 0:
        summary = f"Kameleon{ver_lbl} doctor OK (active: {active}, no theme/KWin warnings)."
    else:
        parts = []
        if health_warns:
            parts.append(f"{health_warns} theme health")
        if kwin_warns:
            parts.append(f"{kwin_warns} KWin effect")
        summary = (
            f"Kameleon{ver_lbl} (active: {active}) — "
            f"{total_warns} warning(s): {', '.join(parts)}."
        )
    return {
        "ok": True,
        "version": version,
        "active_profile": active,
        "warning_count": total_warns,
        "summary": summary,
        "raw": data,
    }


def save_kameleon_profile(
    name: str,
    *,
    description: str = "",
    runner: Optional[Callable[..., Any]] = None,
    timeout: int = 30,
) -> Dict[str, Any]:
    """Snapshot the live KDE Plasma 6 desktop into a Kameleon profile."""
    clean_name = (name or "").strip()
    if not clean_name or not _SAFE_NAME_RE.match(clean_name):
        return {
            "ok": False,
            "profile": None,
            "summary": "Invalid profile name (use letters, numbers, spaces, ., _, -, :, @).",
        }
    args = ["save", clean_name]
    clean_desc = (description or "").strip()
    if clean_desc:
        args.extend(["--description", clean_desc[:240]])
    res = _run_kameleon_json(args, runner=runner, timeout=timeout)
    if not res["ok"]:
        return {
            "ok": False,
            "profile": None,
            "summary": f"Failed to save profile '{clean_name}': {res['error']}",
        }
    return {
        "ok": True,
        "profile": res["data"],
        "summary": f"Saved live KDE desktop as Kameleon profile '{clean_name}'.",
    }


def load_kameleon_profile(
    slug: str,
    *,
    dry_run: bool = False,
    runner: Optional[Callable[..., Any]] = None,
    timeout: int = 60,
) -> Dict[str, Any]:
    """Apply (or dry-run preview) a saved Kameleon profile by slug."""
    clean_slug = (slug or "").strip()
    if not clean_slug or not _SAFE_SLUG_RE.match(clean_slug):
        return {
            "ok": False,
            "dry_run": bool(dry_run),
            "result": None,
            "summary": "Invalid profile slug.",
        }
    args = ["load", clean_slug]
    if dry_run:
        args.append("--dry-run")
    res = _run_kameleon_json(args, runner=runner, timeout=timeout)
    if not res["ok"]:
        return {
            "ok": False,
            "dry_run": bool(dry_run),
            "result": None,
            "summary": f"Failed to load profile '{clean_slug}': {res['error']}",
        }
    if dry_run:
        summary = f"Dry-run preview OK for Kameleon profile '{clean_slug}'."
    else:
        summary = f"Applied Kameleon profile '{clean_slug}' (backup created automatically)."
    return {
        "ok": True,
        "dry_run": bool(dry_run),
        "result": res["data"],
        "summary": summary,
    }


def rollback_kameleon_latest(
    *,
    runner: Optional[Callable[..., Any]] = None,
    timeout: int = 45,
) -> Dict[str, Any]:
    """Roll back the desktop to the most recent Kameleon pre-apply backup snapshot."""
    res = _run_kameleon_json(["rollback"], runner=runner, timeout=timeout)
    if not res["ok"]:
        return {
            "ok": False,
            "result": None,
            "summary": f"Kameleon rollback failed: {res['error']}",
        }
    return {
        "ok": True,
        "result": res["data"],
        "summary": "Rolled back desktop to the latest Kameleon backup snapshot.",
    }


def launch_kameleon_gui(popen_fn: Optional[Callable[..., Any]] = None) -> Dict[str, Any]:
    """Launch the Kameleon Qt6 GUI detached from the Companion window."""
    exe = _find_kameleon_bin(None)
    if not exe:
        return {"ok": False, "summary": "kameleon CLI not found on PATH or ~/.local/bin/kameleon."}
    spawn = popen_fn or subprocess.Popen
    try:
        spawn(
            [exe, "gui"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {"ok": True, "summary": "Launched Kameleon GUI."}
    except OSError as exc:
        return {"ok": False, "summary": f"Failed to launch Kameleon GUI: {exc}"}


def search_kameleon_store(
    category: str,
    query: str = "",
    *,
    page_size: int = 6,
    runner: Optional[Callable[..., Any]] = None,
    timeout: int = 25,
) -> Dict[str, Any]:
    """Search KDE Store via ``kameleon --json store search`` and normalize items."""
    clean_cat = (category or "").strip().lower()
    if not clean_cat or not _SAFE_SLUG_RE.match(clean_cat):
        return {"ok": False, "items": [], "summary": f"Invalid KDE Store category: {category!r}"}
    ps = max(1, min(24, int(page_size or 6)))
    args = ["store", "search", clean_cat, "--page-size", str(ps)]
    clean_q = (query or "").strip()
    if clean_q:
        args.extend(["--query", clean_q[:80]])
    res = _run_kameleon_json(args, runner=runner, timeout=timeout)
    if not res["ok"]:
        return {
            "ok": False,
            "items": [],
            "summary": f"KDE Store search failed for {clean_cat}: {res['error']}",
        }
    data = res["data"]
    raw_items: List[Any] = []
    if isinstance(data, dict):
        raw_items = data.get("items") or data.get("results") or []
    elif isinstance(data, list):
        raw_items = data
    normalized: List[Dict[str, Any]] = []
    for it in raw_items:
        if not isinstance(it, dict):
            continue
        cid = str(it.get("content_id") or it.get("id") or "").strip()
        if not cid:
            continue
        normalized.append(
            {
                "content_id": cid,
                "name": str(it.get("name") or cid),
                "author": str(it.get("author") or it.get("personid") or ""),
                "category": str(it.get("category") or it.get("category_key") or clean_cat),
                "score": it.get("score") or 0,
                "preview_url": str(it.get("preview_url") or it.get("previewpic1") or ""),
                "summary": str(it.get("summary") or it.get("description") or "")[:180],
            }
        )
    return {
        "ok": True,
        "items": normalized,
        "summary": f"Found {len(normalized)} KDE Store item(s) in {clean_cat}.",
    }


def install_kameleon_store_addon(
    content_id: str,
    *,
    category: str = "",
    runner: Optional[Callable[..., Any]] = None,
    timeout: int = 60,
) -> Dict[str, Any]:
    """Install a numeric KDE Store addon via ``kameleon --json store install``."""
    cid = str(content_id or "").strip()
    if not re.fullmatch(r"\d{1,16}", cid):
        return {
            "ok": False,
            "result": None,
            "summary": f"Invalid numeric KDE Store content ID: {content_id!r}",
        }
    args = ["store", "install", cid]
    clean_cat = (category or "").strip().lower()
    if clean_cat and _SAFE_SLUG_RE.match(clean_cat):
        args.extend(["--category", clean_cat])
    res = _run_kameleon_json(args, runner=runner, timeout=timeout)
    if not res["ok"]:
        return {
            "ok": False,
            "result": None,
            "summary": f"Failed to install Store item {cid}: {res['error']}",
        }
    return {
        "ok": True,
        "result": res["data"],
        "summary": f"Installed KDE Store item {cid}.",
    }


def format_kameleon_live_state(
    profiles: Optional[Dict[str, Any]] = None,
    doctor: Optional[Dict[str, Any]] = None,
) -> str:
    """Format Kameleon CLI state into a compact summary for Companion LLM context."""
    parts: List[str] = []
    if isinstance(doctor, dict) and doctor.get("ok"):
        parts.append(doctor.get("summary") or "")
    if isinstance(profiles, dict) and profiles.get("ok"):
        plist = profiles.get("profiles") or []
        if plist:
            slugs = ", ".join(str(p.get("slug") or "") for p in plist[:12] if p.get("slug"))
            more = f" (+{len(plist) - 12} more)" if len(plist) > 12 else ""
            parts.append(f"Available profiles ({len(plist)}): {slugs}{more}")
        else:
            parts.append("No saved Kameleon profiles yet.")
    return " | ".join(p for p in parts if p)
