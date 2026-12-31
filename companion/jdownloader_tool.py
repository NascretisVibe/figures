"""Clean-core local JDownloader 2 helper (queue ZIP reader, diagnostics & FolderWatch .crawljob writer).

Never touches MyJDownloader credentials, accounts, or captcha solver configs.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional, Sequence
import zipfile

_FORBIDDEN_PREFIXES = ("/etc", "/boot", "/usr", "/bin", "/sbin", "/lib", "/proc", "/sys", "/dev", "/root")
_ALLOWED_URL_SCHEMES = ("http://", "https://", "ftp://", "magnet:?")
_URL_TOKEN_RE = re.compile(r"(?:https?|ftp)://[^\s<>\"'`\]\)]+|magnet:\?[^\s<>\"'`\]\)]+", re.IGNORECASE)
_SHORTENER_HOSTS = ("bit.ly/", "tinyurl.com/", "t.co/", "goo.gl/", "is.gd/", "shorturl.at/")
_FLATPAK_APP_ID = "org.jdownloader.JDownloader"


def extract_supported_urls(raw_text: str) -> Dict[str, Any]:
    """Parse messy pasted text/markdown/HTML and return deduplicated valid JDownloader URLs."""
    text = str(raw_text or "")
    if not text.strip():
        return {
            "ok": True,
            "urls": [],
            "rejected": [],
            "warnings": ["Paste one or more http/https/ftp/magnet links first."],
            "count": 0,
        }

    found: List[str] = []
    seen = set()
    for match in _URL_TOKEN_RE.findall(text):
        cleaned = match.rstrip(".,;:!?)>]}\"'")
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            found.append(cleaned)

    rejected: List[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _URL_TOKEN_RE.search(line):
            continue
        low = line.lower()
        if any(bad in low for bad in ("javascript:", "file://", "data:", "about:", "chrome://")):
            rejected.append(line[:120])
        elif re.match(r"^[a-z][a-z0-9+.-]*:", low):
            rejected.append(line[:120])

    warnings: List[str] = []
    short_hits = [u for u in found if any(h in u.lower() for h in _SHORTENER_HOSTS)]
    if short_hits:
        warnings.append(f"{len(short_hits)} shortened link(s) detected; JDownloader may need to expand redirects.")
    if not found and not rejected:
        warnings.append("No supported http/https/ftp/magnet URLs detected in pasted text.")

    return {
        "ok": True,
        "urls": found,
        "rejected": rejected[:20],
        "warnings": warnings,
        "count": len(found),
    }


def find_jdownloader_dir(override: Optional[Path | str] = None) -> Optional[Path]:
    """Locate the local JDownloader 2 profile directory (native or Flatpak layouts)."""
    candidates: List[Path] = []
    if override:
        candidates.append(Path(override).expanduser())
    home = Path.home()
    candidates.extend(
        [
            home / ".jd",
            home / ".jdownloader",
            home / "jd2",
            home / ".local" / "share" / "jdownloader",
            home / ".var" / "app" / _FLATPAK_APP_ID / "data" / "jd2",
            home / ".var" / "app" / _FLATPAK_APP_ID / "config" / "jd2",
            Path("/opt/JDownloader"),
        ]
    )
    for cand in candidates:
        if cand.is_dir() and ((cand / "cfg").is_dir() or (cand / "JDownloader.jar").is_file()):
            return cand
    return None


def is_jdownloader_running(jd_dir: Optional[Path | str] = None) -> bool:
    """Safely check JDownloader.pid against /proc without signaling anything."""
    base = find_jdownloader_dir(jd_dir)
    if base is None:
        return False
    pid_file = base / "JDownloader.pid"
    if not pid_file.is_file():
        return False
    try:
        pid = int(pid_file.read_text(encoding="utf-8", errors="ignore").strip())
    except (OSError, ValueError):
        return False
    return pid > 0 and Path(f"/proc/{pid}").exists()


def has_flatpak_jdownloader() -> bool:
    """Safely check whether org.jdownloader.JDownloader is installed via Flatpak."""
    flatpak_bin = shutil.which("flatpak")
    if not flatpak_bin:
        return False
    try:
        proc = subprocess.run(
            [flatpak_bin, "info", _FLATPAK_APP_ID],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _is_forbidden_download_path(target: Path) -> bool:
    try:
        resolved = target.expanduser().resolve()
    except OSError:
        return True
    s = str(resolved)
    if s == "/":
        return True
    for pref in _FORBIDDEN_PREFIXES:
        if s == pref or s.startswith(pref + os.sep):
            return True
    return False


def _is_under_any(target: Path, allowed_roots: Optional[Sequence[Path]]) -> bool:
    if not allowed_roots:
        return True
    try:
        t_res = target.expanduser().resolve()
    except OSError:
        return False
    for raw in allowed_roots:
        try:
            r_res = Path(raw).expanduser().resolve()
        except OSError:
            continue
        if t_res == r_res or str(t_res).startswith(str(r_res) + os.sep):
            return True
    return False


def _parse_jd_queue_zip(zip_path: Path, max_packages: int = 25) -> Dict[str, Any]:
    """Read package/link summaries from a downloadList*.zip or linkcollector*.zip archive."""
    if not zip_path.is_file():
        return {"ok": True, "zip_file": zip_path.name, "packages": [], "total_packages": 0, "total_links": 0}
    packages: List[Dict[str, Any]] = []
    pkg_map: Dict[str, Dict[str, Any]] = {}
    link_counts: Dict[str, int] = {}
    total_links = 0
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = sorted(zf.namelist())
            for name in names:
                if name.endswith("/") or name.lower().endswith("extradata") or "extra" in name.lower():
                    continue
                try:
                    raw = zf.read(name).decode("utf-8", errors="ignore").strip()
                except Exception:
                    continue
                if not raw.startswith("{"):
                    continue
                try:
                    doc = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if not isinstance(doc, dict):
                    continue
                parts = name.split("_")
                if len(parts) == 1 and ("name" in doc or "saveTo" in doc or "downloadFolder" in doc):
                    entry = {
                        "id": parts[0],
                        "name": str(doc.get("name") or "(unnamed)"),
                        "download_folder": str(doc.get("downloadFolder") or doc.get("saveTo") or ""),
                        "enabled": bool(doc.get("enabled", True)),
                        "bytes_total": int(doc.get("bytesTotal") or 0),
                        "bytes_loaded": int(doc.get("bytesLoaded") or 0),
                        "link_count": 0,
                        "sample_links": [],
                    }
                    pkg_map[parts[0]] = entry
                    packages.append(entry)
                elif len(parts) >= 2:
                    total_links += 1
                    pid = parts[0]
                    link_counts[pid] = link_counts.get(pid, 0) + 1
                    if pid in pkg_map and len(pkg_map[pid]["sample_links"]) < 4:
                        pkg_map[pid]["sample_links"].append(
                            {
                                "name": str(doc.get("name") or ""),
                                "host": str(doc.get("host") or ""),
                                "status": str(doc.get("status") or ("enabled" if doc.get("enabled", True) else "disabled")),
                                "bytes_total": int(doc.get("size") or doc.get("bytesTotal") or 0),
                            }
                        )
    except (OSError, zipfile.BadZipFile) as exc:
        return {"ok": False, "zip_file": str(zip_path), "error": f"Could not read JD queue archive: {exc}"}

    for pkg in packages:
        pkg["link_count"] = link_counts.get(pkg["id"], 0)
    return {
        "ok": True,
        "zip_file": zip_path.name,
        "total_packages": len(packages),
        "total_links": total_links,
        "packages": packages[: max(1, int(max_packages))],
    }


def _newest_cfg_zip(cfg_dir: Path, prefix: str) -> Optional[Path]:
    if not cfg_dir.is_dir():
        return None
    matches = sorted(
        (p for p in cfg_dir.glob(f"{prefix}*.zip") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return matches[0] if matches else None


def _has_folderwatch_jar(jd_dir: Path) -> bool:
    ext_dir = jd_dir / "extensions"
    if not ext_dir.is_dir():
        return False
    return any("folderwatch" in p.name.lower() for p in ext_dir.iterdir() if p.is_file())


def jdownloader_status(jd_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    """Return local JDownloader 2 install, running PID, FolderWatch, and queue archive summary."""
    base = find_jdownloader_dir(jd_dir)
    jd_bin = shutil.which("jdownloader")
    if base is None:
        return {
            "ok": True,
            "installed": bool(jd_bin),
            "binary": jd_bin or "",
            "jd_dir": "",
            "running": False,
            "folderwatch_jar": False,
            "folderwatch_dir": "",
            "note": "Local ~/.jd profile directory not found. Launch JDownloader once to initialize it.",
        }
    fw_dir = base / "folderwatch"
    fw_jar = _has_folderwatch_jar(base)
    return {
        "ok": True,
        "installed": True,
        "binary": jd_bin or "",
        "jd_dir": str(base),
        "running": is_jdownloader_running(base),
        "folderwatch_jar": fw_jar,
        "folderwatch_dir": str(fw_dir),
        "folderwatch_exists": fw_dir.is_dir(),
        "crawljob_count": len(list(fw_dir.glob("*.crawljob"))) if fw_dir.is_dir() else 0,
        "tip": (
            ""
            if fw_jar
            else "Tip: Enable 'FolderWatch' inside JDownloader 2 Settings -> Extension Modules so .crawljob files auto-import."
        ),
    }


def diagnose_jdownloader_setup(jd_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    """Inspect JDownloader 2 setup and explain why .crawljob links might not auto-import."""
    st = jdownloader_status(jd_dir=jd_dir)
    flatpak_ok = has_flatpak_jdownloader() if not st.get("binary") else False
    base = find_jdownloader_dir(jd_dir)
    jar_ok = bool(base is not None and (base / "JDownloader.jar").is_file() and shutil.which("java"))

    if st.get("binary"):
        launch_method = "native"
    elif flatpak_ok:
        launch_method = "flatpak"
    elif jar_ok:
        launch_method = "jar"
    else:
        launch_method = "none"

    checks: List[Dict[str, Any]] = [
        {
            "id": "profile_dir",
            "label": "JDownloader profile folder",
            "ok": base is not None,
            "detail": str(base) if base is not None else "Not found (~/.jd or Flatpak jd2)",
        },
        {
            "id": "launcher",
            "label": "Launcher available",
            "ok": launch_method != "none",
            "detail": launch_method,
        },
        {
            "id": "running",
            "label": "JDownloader running",
            "ok": bool(st.get("running")),
            "detail": "running" if st.get("running") else "stopped",
        },
        {
            "id": "folderwatch",
            "label": "FolderWatch extension JAR",
            "ok": bool(st.get("folderwatch_jar")),
            "detail": "installed" if st.get("folderwatch_jar") else "missing",
        },
    ]

    fix_tips: List[str] = []
    if base is None:
        fix_tips.append("Install JDownloader 2 (Flatpak: flatpak install flathub org.jdownloader.JDownloader) and launch it once.")
    if not st.get("folderwatch_jar"):
        fix_tips.append(
            "Enable 'FolderWatch' in JDownloader 2 Settings -> Extension Modules so queued .crawljob files auto-import."
        )
        fix_tips.append(
            "No FolderWatch yet? Use 'Copy Clean Links (Clipboard)' with JD2's built-in Clipboard Observer enabled."
        )
    if base is not None and not st.get("running"):
        fix_tips.append("Start JDownloader 2 so it imports pending .crawljob files from folderwatch/.")

    ready = bool(base is not None and st.get("folderwatch_jar"))
    out = dict(st)
    out.update(
        {
            "flatpak_installed": flatpak_ok,
            "launch_method": launch_method,
            "ready_for_folderwatch": ready,
            "checks": checks,
            "fix_tips": fix_tips,
        }
    )
    return out


def inspect_jdownloader_queues(
    jd_dir: Optional[Path | str] = None,
    max_packages: int = 25,
) -> Dict[str, Any]:
    """Read both Download List and LinkGrabber queues locally without touching credentials."""
    base = find_jdownloader_dir(jd_dir)
    if base is None:
        return {"ok": False, "error": "JDownloader directory (~/.jd) not found."}
    cfg_dir = base / "cfg"
    dl_zip = _newest_cfg_zip(cfg_dir, "downloadList")
    lc_zip = _newest_cfg_zip(cfg_dir, "linkcollector")
    downloads = _parse_jd_queue_zip(dl_zip, max_packages=max_packages) if dl_zip else {"ok": True, "packages": [], "total_packages": 0, "total_links": 0}
    linkgrabber = _parse_jd_queue_zip(lc_zip, max_packages=max_packages) if lc_zip else {"ok": True, "packages": [], "total_packages": 0, "total_links": 0}
    return {
        "ok": True,
        "jd_dir": str(base),
        "running": is_jdownloader_running(base),
        "downloads": downloads,
        "linkgrabber": linkgrabber,
    }


def default_jdownloader_download_folder() -> Path:
    try:
        from companion.storage_room import resolve_storage_room_dir

        return resolve_storage_room_dir() / "jdownloader"
    except Exception:
        return Path.home() / "Downloads" / "jdownloader"


def queue_crawljob(
    urls: Sequence[str],
    package_name: str = "",
    download_folder: str = "",
    auto_start: bool = False,
    auto_confirm: bool = False,
    extract_after: bool = False,
    jd_dir: Optional[Path | str] = None,
    allowed_roots: Optional[Sequence[Path]] = None,
) -> Dict[str, Any]:
    """Write a safe atomic .crawljob into JDownloader's folderwatch directory."""
    clean_urls: List[str] = []
    for raw in urls or ():
        u = str(raw or "").strip()
        if not u:
            continue
        low = u.lower()
        if not any(low.startswith(s) for s in _ALLOWED_URL_SCHEMES):
            return {"ok": False, "error": f"Rejected unsupported URL scheme: {u!r}"}
        clean_urls.append(u)
    if not clean_urls:
        return {"ok": False, "error": "Provide at least one http/https/ftp/magnet URL."}

    base = find_jdownloader_dir(jd_dir)
    if base is None:
        return {"ok": False, "error": "JDownloader directory (~/.jd) not found."}

    dest_folder = Path(download_folder).expanduser() if str(download_folder or "").strip() else default_jdownloader_download_folder()
    if _is_forbidden_download_path(dest_folder):
        return {"ok": False, "error": f"Blocked forbidden download destination: {dest_folder}"}
    if allowed_roots and not _is_under_any(dest_folder, allowed_roots):
        return {"ok": False, "error": f"Download destination '{dest_folder}' is outside allowed Storage Room roots."}

    fw_dir = base / "folderwatch"
    fw_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9_-]+", "_", (package_name or "kit_links").strip().lower()).strip("_")[:32] or "kit_links"
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out_path = fw_dir / f"{stamp}_{slug}.crawljob"
    lines = [
        f"text={' '.join(clean_urls)}",
        f"packageName={package_name.strip() or 'Kit Links'}",
        f"downloadFolder={dest_folder}",
        f"autoStart={'TRUE' if auto_start else 'FALSE'}",
        f"autoConfirm={'TRUE' if auto_confirm else 'FALSE'}",
        f"extractAfterDownload={'TRUE' if extract_after else 'FALSE'}",
        "enabled=TRUE",
        "",
    ]
    tmp_path = out_path.with_name(f".{out_path.name}.tmp")
    tmp_path.write_text("\n".join(lines), encoding="utf-8")
    os.replace(tmp_path, out_path)

    fw_jar = _has_folderwatch_jar(base)
    return {
        "ok": True,
        "crawljob_path": str(out_path),
        "url_count": len(clean_urls),
        "download_folder": str(dest_folder),
        "folderwatch_jar": fw_jar,
        "note": (
            "Queued .crawljob in folderwatch/."
            if fw_jar
            else "Queued .crawljob in folderwatch/. Enable FolderWatch in JD2 Settings -> Extension Modules to auto-import it."
        ),
    }


def list_crawljobs(jd_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    base = find_jdownloader_dir(jd_dir)
    if base is None:
        return {"ok": False, "error": "JDownloader directory (~/.jd) not found."}
    fw_dir = base / "folderwatch"
    if not fw_dir.is_dir():
        return {"ok": True, "folderwatch_dir": str(fw_dir), "jobs": []}
    jobs = []
    for p in sorted(fw_dir.glob("*.crawljob*"), key=lambda x: x.stat().st_mtime, reverse=True)[:40]:
        if p.is_file():
            jobs.append({"name": p.name, "size": p.stat().st_size, "path": str(p)})
    return {"ok": True, "folderwatch_dir": str(fw_dir), "jobs": jobs}


def delete_crawljob(job_name: str, jd_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    """Safely delete a single .crawljob* file inside JDownloader's folderwatch/ directory."""
    raw = str(job_name or "").strip()
    if not raw or "/" in raw or "\\" in raw or ".." in raw:
        return {"ok": False, "error": f"Invalid crawljob filename: {raw!r}"}
    if ".crawljob" not in raw.lower():
        return {"ok": False, "error": "Only .crawljob files can be deleted."}
    base = find_jdownloader_dir(jd_dir)
    if base is None:
        return {"ok": False, "error": "JDownloader directory (~/.jd) not found."}
    fw_dir = (base / "folderwatch").resolve()
    target = (fw_dir / raw).resolve()
    if target.parent != fw_dir:
        return {"ok": False, "error": "Blocked path traversal outside folderwatch/."}
    if not target.is_file():
        return {"ok": False, "error": f"Crawljob not found: {raw}"}
    target.unlink()
    return {"ok": True, "deleted": raw}


def launch_jdownloader(jd_bin: Optional[str] = None, jd_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    """Launch JDownloader 2 via native binary, Flatpak, or JDownloader.jar."""
    exe = jd_bin or shutil.which("jdownloader")
    if exe:
        subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return {"ok": True, "launched": exe, "method": "native"}
    if has_flatpak_jdownloader():
        flatpak_bin = shutil.which("flatpak") or "flatpak"
        subprocess.Popen(
            [flatpak_bin, "run", _FLATPAK_APP_ID],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {"ok": True, "launched": f"flatpak run {_FLATPAK_APP_ID}", "method": "flatpak"}
    base = find_jdownloader_dir(jd_dir)
    java_bin = shutil.which("java")
    if base is not None and (base / "JDownloader.jar").is_file() and java_bin:
        jar_path = base / "JDownloader.jar"
        subprocess.Popen(
            [java_bin, "-jar", str(jar_path)],
            cwd=str(base),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {"ok": True, "launched": str(jar_path), "method": "jar"}
    return {"ok": False, "error": "jdownloader binary, Flatpak app, or java + JDownloader.jar not found."}


def execute_jdownloader_action(
    action: str,
    params: Optional[Dict[str, Any]] = None,
    jd_dir: Optional[Path | str] = None,
    allowed_roots: Optional[Sequence[Path]] = None,
) -> Dict[str, Any]:
    """Dispatch a JDownloader 2 action by name (accepts optional ``jdownloader_`` prefix)."""
    p = params if isinstance(params, dict) else {}
    act = str(action or "status").strip().lower()
    if act.startswith("jdownloader_"):
        act = act[len("jdownloader_") :]
    eff_dir = jd_dir or p.get("jd_dir") or None

    if act == "status":
        return jdownloader_status(jd_dir=eff_dir)
    if act == "diagnose":
        return diagnose_jdownloader_setup(jd_dir=eff_dir)
    if act == "extract_urls":
        return extract_supported_urls(str(p.get("text") or p.get("raw_text") or ""))
    if act == "inspect_queues":
        return inspect_jdownloader_queues(jd_dir=eff_dir, max_packages=int(p.get("max_packages") or 25))
    if act in ("queue_links", "create_crawljob"):
        raw_urls = p.get("urls")
        if not raw_urls and p.get("text"):
            raw_urls = extract_supported_urls(str(p.get("text") or ""))["urls"]
        return queue_crawljob(
            urls=list(raw_urls or ()),
            package_name=str(p.get("package_name") or ""),
            download_folder=str(p.get("download_folder") or ""),
            auto_start=bool(p.get("auto_start", False)),
            auto_confirm=bool(p.get("auto_confirm", False)),
            extract_after=bool(p.get("extract_after", False)),
            jd_dir=eff_dir,
            allowed_roots=allowed_roots,
        )
    if act == "list_crawljobs":
        return list_crawljobs(jd_dir=eff_dir)
    if act == "delete_crawljob":
        return delete_crawljob(str(p.get("job_name") or p.get("name") or ""), jd_dir=eff_dir)
    if act == "launch":
        return launch_jdownloader(jd_dir=eff_dir)
    return {"ok": False, "error": f"Unknown JDownloader action: {action!r}"}
