"""Read-only CachyOS-tan live system inspection tools with strict privacy path guards."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Callable, Dict, Iterable, List, Optional

BUILTIN_SENSITIVE_PATHS = (
    "~/.ssh",
    "~/.gnupg",
    "~/.aws",
    "~/.netrc",
    "~/.config/ai_gimp_addons/config.json",
)

_PSEUDO_FS_TYPES = {
    "tmpfs",
    "devtmpfs",
    "efivarfs",
    "squashfs",
    "overlay",
    "proc",
    "sysfs",
    "cgroup",
    "cgroup2",
}


def normalize_blocked_paths(blocked_paths: Optional[Iterable[str]] = None) -> List[str]:
    """Expand, resolve symlinks, and deduplicate blocked path strings."""
    out: List[str] = []
    seen = set()
    for raw in blocked_paths or ():
        s = str(raw or "").strip()
        if not s:
            continue
        resolved = os.path.realpath(os.path.expanduser(s))
        if resolved not in seen:
            seen.add(resolved)
            out.append(resolved)
    return out


def is_path_blocked(
    target_path: str | Path,
    blocked_paths: Optional[Iterable[str]] = None,
    include_defaults: bool = True,
) -> bool:
    """Return True if target_path equals or lies inside any blocked/sensitive directory."""
    if not target_path:
        return True
    try:
        resolved_target = os.path.realpath(os.path.expanduser(str(target_path)))
    except OSError:
        return True

    combined: List[str] = list(blocked_paths or ())
    if include_defaults:
        combined.extend(BUILTIN_SENSITIVE_PATHS)
    for blocked in normalize_blocked_paths(combined):
        if resolved_target == blocked:
            return True
        prefix = blocked if blocked.endswith(os.sep) else blocked + os.sep
        if resolved_target.startswith(prefix):
            return True
    return False


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _parse_os_pretty_name(raw_os_release: str) -> str:
    for line in (raw_os_release or "").splitlines():
        if line.startswith("PRETTY_NAME="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return "Linux"


def _parse_meminfo(raw_meminfo: str) -> Dict[str, float]:
    vals: Dict[str, int] = {}
    for line in (raw_meminfo or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].endswith(":"):
            try:
                vals[parts[0][:-1]] = int(parts[1])
            except ValueError:
                continue
    mem_total_kb = vals.get("MemTotal", 0)
    mem_avail_kb = vals.get("MemAvailable", vals.get("MemFree", 0))
    mem_used_kb = max(0, mem_total_kb - mem_avail_kb)
    swap_total_kb = vals.get("SwapTotal", 0)
    swap_free_kb = vals.get("SwapFree", 0)
    swap_used_kb = max(0, swap_total_kb - swap_free_kb)
    to_gb = 1024.0 * 1024.0
    return {
        "ram_total_gb": round(mem_total_kb / to_gb, 2),
        "ram_used_gb": round(mem_used_kb / to_gb, 2),
        "ram_avail_gb": round(mem_avail_kb / to_gb, 2),
        "swap_total_gb": round(swap_total_kb / to_gb, 2),
        "swap_used_gb": round(swap_used_kb / to_gb, 2),
    }


def _run_cmd(cmd: List[str], runner: Optional[Callable[..., Any]] = None, timeout: int = 5):
    exec_fn = runner or subprocess.run
    try:
        return exec_fn(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None


def collect_system_summary(runner: Optional[Callable[..., Any]] = None) -> Dict[str, Any]:
    """Collect read-only OS, kernel, uptime, CPU, load, and RAM summary."""
    os_name = _parse_os_pretty_name(_read_text(Path("/etc/os-release")))

    uname_res = _run_cmd(["uname", "-r"], runner=runner, timeout=3)
    kernel = (uname_res.stdout.strip() if uname_res and uname_res.returncode == 0 else "") or os.uname().release

    uptime_raw = _read_text(Path("/proc/uptime")).split()
    uptime_s = float(uptime_raw[0]) if uptime_raw else 0.0
    hrs = int(uptime_s // 3600)
    mins = int((uptime_s % 3600) // 60)
    uptime_str = f"{hrs}h {mins}m" if hrs else f"{mins}m"

    cpu_model = ""
    for line in _read_text(Path("/proc/cpuinfo")).splitlines():
        if "model name" in line and ":" in line:
            cpu_model = line.split(":", 1)[1].strip()
            break
    cpu_cores = os.cpu_count() or 1
    try:
        load1, load5, load15 = os.getloadavg()
        load_str = f"{load1:.2f} / {load5:.2f} / {load15:.2f}"
    except OSError:
        load_str = "n/a"

    mem = _parse_meminfo(_read_text(Path("/proc/meminfo")))
    cpu_disp = f"{cpu_model} ({cpu_cores} cores)" if cpu_model else f"{cpu_cores} cores"
    summary = (
        f"OS: {os_name}\n"
        f"Kernel: {kernel} · Uptime: {uptime_str}\n"
        f"CPU: {cpu_disp} · Load: {load_str}\n"
        f"RAM: {mem['ram_used_gb']:.2f} / {mem['ram_total_gb']:.2f} GiB "
        f"(free {mem['ram_avail_gb']:.2f} GiB) · "
        f"Swap: {mem['swap_used_gb']:.2f} / {mem['swap_total_gb']:.2f} GiB"
    )
    return {
        "os_name": os_name,
        "kernel": kernel,
        "uptime_str": uptime_str,
        "cpu": cpu_disp,
        "load": load_str,
        "memory": mem,
        "summary": summary,
    }


def collect_disk_usage(
    blocked_paths: Optional[Iterable[str]] = None,
    runner: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Collect read-only df mount usage, redacting any mountpoint inside blocked_paths."""
    mounts: List[Dict[str, str]] = []
    hidden_count = 0
    res = _run_cmd(["df", "-hPT"], runner=runner, timeout=4)
    if res is not None and res.returncode == 0 and res.stdout:
        for line in res.stdout.splitlines()[1:]:
            parts = line.split()
            if len(parts) < 7:
                continue
            fs, fstype, size, used, avail, pct, mount = (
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
            if is_path_blocked(mount, blocked_paths=blocked_paths, include_defaults=True):
                hidden_count += 1
                continue
            mounts.append(
                {
                    "fs": fs,
                    "fstype": fstype,
                    "size": size,
                    "used": used,
                    "avail": avail,
                    "use_pct": pct,
                    "mount": mount,
                }
            )
    else:
        try:
            du = shutil.disk_usage("/")
            mounts.append(
                {
                    "fs": "/",
                    "fstype": "root",
                    "size": f"{du.total / (1024**3):.1f}G",
                    "used": f"{du.used / (1024**3):.1f}G",
                    "avail": f"{du.free / (1024**3):.1f}G",
                    "use_pct": f"{int(round((du.used / max(1, du.total)) * 100))}%",
                    "mount": "/",
                }
            )
        except OSError:
            pass

    lines = [
        f"{m['mount']}: {m['used']} / {m['size']} ({m['use_pct']} used, {m['avail']} free)"
        for m in mounts
    ]
    if hidden_count:
        lines.append(f"({hidden_count} mount(s) hidden by privacy blocklist)")
    return {
        "mounts": mounts,
        "hidden_count": hidden_count,
        "summary": "\n".join(lines) if lines else "No visible disk mounts reported.",
    }


def collect_pending_updates(runner: Optional[Callable[..., Any]] = None) -> Dict[str, Any]:
    """Read-only Arch/CachyOS package count & pending updates check (no sudo)."""
    inst_res = _run_cmd(["pacman", "-Q"], runner=runner, timeout=6)
    installed_count = (
        len([ln for ln in inst_res.stdout.splitlines() if ln.strip()])
        if inst_res is not None and inst_res.returncode == 0
        else 0
    )

    pending_lines: List[str] = []
    source = "none"
    if shutil.which("checkupdates") or runner is not None:
        upd_res = _run_cmd(["checkupdates"], runner=runner, timeout=8)
        if upd_res is not None and upd_res.returncode in (0, 2):
            source = "checkupdates"
            pending_lines = [ln.strip() for ln in (upd_res.stdout or "").splitlines() if ln.strip()]
    if source == "none":
        qu_res = _run_cmd(["pacman", "-Qu"], runner=runner, timeout=6)
        if qu_res is not None and qu_res.returncode in (0, 1):
            source = "pacman -Qu"
            pending_lines = [ln.strip() for ln in (qu_res.stdout or "").splitlines() if ln.strip()]

    sample = pending_lines[:8]
    if not pending_lines:
        summary = f"Installed: {installed_count} pkgs · Pending updates: 0 ({source})."
    else:
        more = f" (+{len(pending_lines) - len(sample)} more)" if len(pending_lines) > len(sample) else ""
        summary = (
            f"Installed: {installed_count} pkgs · Pending updates: {len(pending_lines)} ({source})\n"
            + ", ".join(p.split()[0] for p in sample)
            + more
        )
    return {
        "installed_count": installed_count,
        "pending_count": len(pending_lines),
        "sample_packages": sample,
        "source": source,
        "summary": summary,
    }


def collect_failed_services(runner: Optional[Callable[..., Any]] = None) -> Dict[str, Any]:
    """Read-only check of failed systemd system and user units."""
    sys_res = _run_cmd(
        ["systemctl", "--failed", "--no-pager", "--plain", "--no-legend"],
        runner=runner,
        timeout=4,
    )
    usr_res = _run_cmd(
        ["systemctl", "--user", "--failed", "--no-pager", "--plain", "--no-legend"],
        runner=runner,
        timeout=4,
    )
    system_failed = (
        [ln.split()[0] for ln in sys_res.stdout.splitlines() if ln.strip()]
        if sys_res is not None and sys_res.returncode == 0
        else []
    )
    user_failed = (
        [ln.split()[0] for ln in usr_res.stdout.splitlines() if ln.strip()]
        if usr_res is not None and usr_res.returncode == 0
        else []
    )
    total = len(system_failed) + len(user_failed)
    if total == 0:
        summary = "All systemd system and user services look healthy (0 failed)."
    else:
        parts = []
        if system_failed:
            parts.append("System: " + ", ".join(system_failed[:6]))
        if user_failed:
            parts.append("User: " + ", ".join(user_failed[:6]))
        summary = f"{total} failed service(s): " + " | ".join(parts)
    return {
        "system_failed": system_failed,
        "user_failed": user_failed,
        "summary": summary,
    }


def safe_list_directory(
    path: str | Path,
    blocked_paths: Optional[Iterable[str]] = None,
    limit: int = 40,
) -> Dict[str, Any]:
    """List directory entries ONLY if allowed by privacy blocklist (no inspection if blocked)."""
    if is_path_blocked(path, blocked_paths=blocked_paths, include_defaults=True):
        return {
            "blocked": True,
            "entries": [],
            "error": "Blocked by CachyOS-tan privacy rules.",
        }
    p = Path(os.path.expanduser(str(path)))
    if not p.is_dir():
        return {"blocked": False, "entries": [], "error": "Not a directory."}
    entries: List[str] = []
    try:
        for child in sorted(p.iterdir(), key=lambda c: c.name.lower()):
            if is_path_blocked(child, blocked_paths=blocked_paths, include_defaults=True):
                continue
            entries.append(child.name + ("/" if child.is_dir() else ""))
            if len(entries) >= max(1, int(limit)):
                break
    except OSError as exc:
        return {"blocked": False, "entries": [], "error": str(exc)}
    return {"blocked": False, "entries": entries, "error": ""}
