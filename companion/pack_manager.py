"""Modular companion pack import/export, grouped bundles, and static HTTP/GitHub registry client."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
from typing import Any, Dict, Iterable, List, Optional, Sequence
import urllib.error
import urllib.parse
import urllib.request
import zipfile

DEFAULT_PACKS_DIR = Path.home() / ".config" / "ai_gimp_addons" / "companion_packs"
_MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024  # 50 MB safety cap
_MAX_ARCHIVE_UNCOMPRESSED_BYTES = 120 * 1024 * 1024
_REPO_ROOT = Path(__file__).resolve().parents[1]

CORE_ORIGINAL_ASSET_DIRS = frozenset({"pepako_puppet", "icons"})
CORE_ORIGINAL_APP_IDS = frozenset({"pepako_puppet"})
PRIVATE_PACK_BUNDLES: Dict[str, tuple[str, ...]] = {
    "creative_suite": ("gimp", "krita", "inkscape", "audacity"),
    "kde_dragons": ("kde_kori", "kde_konqi", "kde_katie"),
    "os_and_web": ("cachyos", "firefox"),
    "antigravity_crew": (
        "antigravity_tan",
        "antigravity",
        "antigravity_helium",
        "antigravity_helium_solo",
        "antigravity_carbon",
        "antigravity_neon_agent",
        "antigravity_opus",
        "antigravity_sonnet_solo",
        "antigravity_sonnet",
        "antigravity_nanobanana",
    ),
}
_CLEAN_SKIP_DIRS = frozenset(
    {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "dist", "build", "node_modules", ".mypy_cache"}
)
_CLEAN_SKIP_FILES = frozenset({"config.json", ".env", "HANDOFF.md"})
_CLEAN_SKIP_TOP_DIRS = frozenset({"antigravity_plugin", "bridges"})
_CLEAN_SKIP_REL_PATHS = frozenset(
    {
        "companion/cachyos_tools.py",
        "companion/kameleon_tools.py",
        "companion/theme_generator.py",
        "companion/agy_tools.py",
        "companion/firefox_tools.py",
        "scripts/wilber_companion.py",
        "scripts/install_antigravity_bridge.sh",
        "scripts/install_bridges.py",
        "scripts/package_firefox_webext.py",
        "tests/test_cachyos_tools.py",
        "tests/test_kameleon_kompanion.py",
        "tests/test_kompanion_theme_generator.py",
        "tests/test_agy_tools.py",
        "tests/test_firefox_tools.py",
        "tests/test_bridges_and_polish.py",
        "tests/test_jdownloader_and_godot_plugin.py",
        "tests/test_libtas_and_blender_bridges.py",
        "tests/test_svg_canvas_and_kdenlive.py",
        "tests/test_peer_mcp_obsidian_video_bridges.py",
        "tests/test_libresprite_and_mcp_wiring.py",
        "tests/test_github_and_peer_mcp_v2.py",
        "tests/test_steam_bridge.py",
        "tests/test_scratch_bridge.py",
        "tests/test_audacity_tools_and_assets.py",
        "tests/test_lmms_bridge.py",
        "tests/test_wilber_demo_ipc.py",
    }
)
_COMPANION_EXTRA_PATHS: Dict[str, tuple[str, ...]] = {
    "cachyos": ("companion/cachyos_tools.py", "bridges/cachyos"),
    "kde_konqi": ("companion/kameleon_tools.py", "companion/theme_generator.py", "bridges/kde"),
    "kde_kori": ("companion/kameleon_tools.py", "companion/theme_generator.py", "bridges/kde"),
    "kde_katie": ("companion/kameleon_tools.py", "companion/theme_generator.py", "bridges/kde"),
    "antigravity_tan": ("companion/agy_tools.py", "antigravity_plugin/antigravity-companion-bridge"),
    "krita": ("bridges/krita",),
    "inkscape": ("bridges/inkscape",),
    "audacity": ("bridges/audacity",),
    "lmms": ("bridges/lmms",),
    "godot": ("bridges/godot", "assets/decor/furniture/godette_plush.png", "assets/decor/furniture/godette_plush.glb"),
    "snap": ("bridges/snap",),
    "scratch": ("bridges/scratch",),
    "turbowarp": ("bridges/scratch",),
    "libtas": ("bridges/libtas",),
    "blender": (
        "bridges/blender",
        "assets/decor/furniture/blender_monkey.png",
        "assets/decor/furniture/blender_monkey.glb",
        "assets/decor/furniture/suzanne_bust.glb",
    ),
    "kdenlive": ("bridges/kdenlive",),
    "github_copilot": ("bridges/ide_git", "bridges/figures_mcp"),
    "obsidian": ("bridges/obsidian",),
    "video_player": ("bridges/video_player",),
    "libresprite": ("bridges/libresprite",),
    "steam": (
        "bridges/steam",
        "assets/decor/furniture/steam_parcel_box.png",
        "assets/decor/furniture/steam_deck_dock.png",
        "assets/decor/furniture/scooter_helmet_cat.png",
        "assets/decor/furniture/backlog_shelf.png",
    ),
    "firefox": (
        "bridges/firefox",
        "bridges/firefox_webext",
        "bridges/jdownloader",
        "companion/firefox_tools.py",
        "scripts/package_firefox_webext.py",
    ),
}


def sanitize_pack_id(raw_id: str) -> str:
    """Normalize a companion/bundle identifier to lowercase [a-z0-9_-]."""
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", str(raw_id or "").strip().lower()).strip("_-")
    return cleaned or "custom_companion"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _should_skip_asset(rel_path: Path) -> bool:
    parts_low = {p.lower() for p in rel_path.parts}
    if "voices" in parts_low or ".git" in parts_low or "__pycache__" in parts_low:
        return True
    name = rel_path.name.lower()
    if name.endswith("_prev.png") or name.endswith(".tmp") or name.startswith("."):
        return True
    return False


def discover_external_packs(packs_dir: Optional[Path | str] = None) -> Dict[str, Dict[str, Any]]:
    """Scan ``<packs_dir>/*/pack.json`` and return profile dicts keyed by sanitized app_id."""
    base = Path(packs_dir) if packs_dir is not None else DEFAULT_PACKS_DIR
    if not base.is_dir():
        return {}
    found: Dict[str, Dict[str, Any]] = {}
    try:
        children = sorted(base.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return {}

    for child in children:
        if not child.is_dir() or child.name.startswith("."):
            continue
        meta_file = child / "pack.json"
        if not meta_file.is_file():
            continue
        try:
            doc = json.loads(meta_file.read_text(encoding="utf-8"))
            if not isinstance(doc, dict):
                continue
        except (OSError, json.JSONDecodeError):
            continue
        app_id = sanitize_pack_id(doc.get("app_id") or child.name)
        docs = doc.get("builtin_docs")
        if not isinstance(docs, list):
            docs = []
        clean_docs = [
            {"title": str(d.get("title") or "Tip"), "text": str(d.get("text") or "")}
            for d in docs
            if isinstance(d, dict) and str(d.get("text") or "").strip()
        ]
        mascot_name = str(doc.get("mascot_name") or app_id.title()).strip()
        display_name = str(doc.get("display_name") or f"{mascot_name} (Pack)").strip()
        found[app_id] = {
            "app_id": app_id,
            "display_name": display_name,
            "mascot_name": mascot_name,
            "character_dir": child,
            "pack_dir": child,
            "is_external": True,
            "greeting": str(doc.get("greeting") or f"{mascot_name} online!").strip(),
            "persona_prompt": str(doc.get("persona_prompt") or f"You are {mascot_name}.").strip(),
            "builtin_docs": clean_docs,
            "voice_mode": str(doc.get("voice_mode") or "auto"),
            "furniture_style": str(doc.get("furniture_style") or "cyber_neon"),
            "stage_accent_rgb": list(doc.get("stage_accent_rgb") or [0.35, 0.85, 1.0]),
            "process_pattern": str(doc.get("process_pattern") or ""),
            "visual_prompt": str(doc.get("visual_prompt") or ""),
            "group": str(doc.get("group") or "custom"),
            "version": str(doc.get("version") or "1.0.0"),
            "author": str(doc.get("author") or ""),
        }
    return found


def _build_pack_meta_from_profile(prof: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "app_id": prof["app_id"],
        "display_name": prof.get("display_name") or prof["app_id"],
        "mascot_name": prof.get("mascot_name") or prof["app_id"],
        "greeting": prof.get("greeting") or "",
        "persona_prompt": prof.get("persona_prompt") or "",
        "builtin_docs": list(prof.get("builtin_docs") or []),
        "voice_mode": prof.get("voice_mode") or "auto",
        "furniture_style": prof.get("furniture_style") or "cyber_neon",
        "stage_accent_rgb": list(prof.get("stage_accent_rgb") or [0.35, 0.85, 1.0]),
        "process_pattern": prof.get("process_pattern") or "",
        "visual_prompt": prof.get("visual_prompt") or "",
        "group": prof.get("group") or "builtin",
        "version": prof.get("version") or "1.0.0",
        "author": prof.get("author") or "",
    }


def export_companion_pack(
    app_ids: Sequence[str],
    out_zip_path: Path | str,
    bundle_name: str = "",
    description: str = "",
    author: str = "",
    version: str = "1.0.0",
    packs_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Export one or more built-in/external companions into a portable .companionpack.zip."""
    from .profiles import get_profile

    clean_ids = []
    seen = set()
    for raw in app_ids or ():
        cid = sanitize_pack_id(raw)
        if cid not in seen:
            seen.add(cid)
            clean_ids.append(cid)
    if not clean_ids:
        raise ValueError("Provide at least one companion ID to export.")

    target = Path(out_zip_path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    bundle_label = (bundle_name or (clean_ids[0] if len(clean_ids) == 1 else f"bundle_{len(clean_ids)}")).strip()
    manifest = {
        "schema": "ai-companion-pack/v1",
        "id": sanitize_pack_id(bundle_label),
        "name": bundle_label,
        "description": str(description or "").strip(),
        "author": str(author or "").strip(),
        "version": str(version or "1.0.0").strip(),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "companions": clean_ids,
    }

    tmp_zip = target.with_name(f".{target.name}.tmp")
    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
            for cid in clean_ids:
                prof = get_profile(cid, packs_dir=packs_dir)
                pack_meta = _build_pack_meta_from_profile(prof)
                zf.writestr(f"{cid}/pack.json", json.dumps(pack_meta, indent=2) + "\n")
                cdir = prof.get("character_dir")
                if cdir is not None and Path(cdir).is_dir():
                    croot = Path(cdir)
                    for item in sorted(croot.rglob("*")):
                        if not item.is_file():
                            continue
                        rel = item.relative_to(croot)
                        if _should_skip_asset(rel) or rel.as_posix() == "pack.json":
                            continue
                        zf.write(item, arcname=f"{cid}/{rel.as_posix()}")
                for extra_rel in _COMPANION_EXTRA_PATHS.get(cid, ()):
                    extra_src = _REPO_ROOT / extra_rel
                    if extra_src.is_file():
                        zf.write(extra_src, arcname=f"{cid}/extras/{extra_rel}")
                    elif extra_src.is_dir():
                        for e_item in sorted(extra_src.rglob("*")):
                            if not e_item.is_file():
                                continue
                            e_rel = e_item.relative_to(_REPO_ROOT)
                            if any(p in _CLEAN_SKIP_DIRS for p in e_rel.parts):
                                continue
                            zf.write(e_item, arcname=f"{cid}/extras/{e_rel.as_posix()}")
        os.replace(tmp_zip, target)
    except Exception:
        tmp_zip.unlink(missing_ok=True)
        raise

    return {
        "zip_path": target,
        "sha256": _sha256_file(target),
        "size_bytes": int(target.stat().st_size),
        "companions": clean_ids,
        "bundle_name": bundle_label,
    }


def _validate_zip_member(name: str) -> PurePosixPath:
    if not name or "\x00" in name or name.startswith(("/", "\\")):
        raise ValueError(f"Unsafe archive entry path: {name!r}")
    norm = PurePosixPath(name.replace("\\", "/"))
    if norm.is_absolute() or any(part in ("..", "") for part in norm.parts if part != "."):
        raise ValueError(f"Unsafe archive traversal path: {name!r}")
    if ".." in norm.parts:
        raise ValueError(f"Unsafe archive traversal path: {name!r}")
    return norm


def install_companion_pack_zip(
    zip_path: Path | str,
    packs_dir: Optional[Path | str] = None,
    overwrite: bool = True,
) -> Dict[str, Any]:
    """Safely validate and install a .companionpack.zip into packs_dir (zip-slip protected)."""
    src = Path(zip_path).expanduser()
    if not src.is_file():
        raise FileNotFoundError(f"Companion pack zip not found: {src}")
    dest_root = Path(packs_dir) if packs_dir is not None else DEFAULT_PACKS_DIR
    dest_root.mkdir(parents=True, exist_ok=True)

    installed: List[str] = []
    skipped: List[str] = []
    with zipfile.ZipFile(src, "r") as zf:
        infos = zf.infolist()
        total_uncompressed = sum(max(0, int(i.file_size)) for i in infos)
        if total_uncompressed > _MAX_ARCHIVE_UNCOMPRESSED_BYTES:
            raise ValueError("Companion pack exceeds maximum safe uncompressed size.")

        pack_roots = set()
        validated = []
        for info in infos:
            rel = _validate_zip_member(info.filename)
            if info.is_dir():
                continue
            parts = rel.parts
            if len(parts) >= 2 and parts[1] == "pack.json":
                pack_roots.add(parts[0])
            validated.append((info, rel))

        if not pack_roots:
            raise ValueError("Invalid companion pack: no <companion_id>/pack.json found.")

        temp_dir = Path(tempfile.mkdtemp(prefix="companion_pack_"))
        try:
            for info, rel in validated:
                if rel.parts[0] not in pack_roots:
                    continue
                if _should_skip_asset(Path(*rel.parts[1:])):
                    continue
                out_file = (temp_dir / Path(*rel.parts)).resolve()
                if not str(out_file).startswith(str(temp_dir.resolve()) + os.sep):
                    raise ValueError(f"Archive path escapes extraction dir: {info.filename!r}")
                out_file.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src_fh, out_file.open("wb") as dst_fh:
                    shutil.copyfileobj(src_fh, dst_fh)

            for raw_root in sorted(pack_roots):
                cid = sanitize_pack_id(raw_root)
                staged_dir = temp_dir / raw_root
                if not staged_dir.is_dir():
                    continue
                final_dir = dest_root / cid
                if final_dir.exists() and not overwrite:
                    skipped.append(cid)
                    continue
                if final_dir.exists():
                    shutil.rmtree(final_dir)
                shutil.move(str(staged_dir), str(final_dir))
                installed.append(cid)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    return {"installed": installed, "skipped": skipped, "packs_dir": dest_root}


def uninstall_external_pack(app_id: str, packs_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    """Remove an installed external companion pack cleanly (never touches built-in assets)."""
    cid = sanitize_pack_id(app_id)
    base = Path(packs_dir) if packs_dir is not None else DEFAULT_PACKS_DIR
    target = (base / cid).resolve()
    if not str(target).startswith(str(base.resolve()) + os.sep):
        raise ValueError("Refusing to remove path outside companion packs dir.")
    if not target.is_dir():
        return {"removed": False, "app_id": cid}
    shutil.rmtree(target)
    return {"removed": True, "app_id": cid}


def build_pack_server_index(
    pack_zip_paths: Iterable[Path | str],
    base_url: str = "",
    out_path: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Generate a static HTTP/GitHub registry index.json for .companionpack.zip files."""
    clean_base = str(base_url or "").strip().rstrip("/")
    entries: List[Dict[str, Any]] = []
    for raw_zp in pack_zip_paths or ():
        zp = Path(raw_zp).expanduser()
        if not zp.is_file():
            continue
        manifest: Dict[str, Any] = {}
        try:
            with zipfile.ZipFile(zp, "r") as zf:
                if "manifest.json" in zf.namelist():
                    manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        except (OSError, zipfile.BadZipFile, json.JSONDecodeError):
            continue
        url = f"{clean_base}/{urllib.parse.quote(zp.name)}" if clean_base else zp.name
        entries.append(
            {
                "id": sanitize_pack_id(manifest.get("id") or zp.stem),
                "name": str(manifest.get("name") or zp.stem),
                "description": str(manifest.get("description") or ""),
                "version": str(manifest.get("version") or "1.0.0"),
                "author": str(manifest.get("author") or ""),
                "companions": list(manifest.get("companions") or []),
                "filename": zp.name,
                "url": url,
                "sha256": _sha256_file(zp),
                "size_bytes": int(zp.stat().st_size),
            }
        )

    index_doc = {
        "schema": "ai-companion-registry/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "packs": entries,
    }
    if out_path is not None:
        target = Path(out_path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.tmp")
        tmp.write_text(json.dumps(index_doc, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, target)
    return index_doc


def _build_auth_headers(auth_token: str = "") -> Dict[str, str]:
    tok = str(auth_token or os.environ.get("FIGURES_PACK_SERVER_TOKEN") or "").strip()
    if tok:
        return {"Authorization": f"Bearer {tok}"}
    return {}


def load_clean_release_defaults(repo_root: Optional[Path | str] = None) -> Dict[str, Any]:
    """Read CLEAN_RELEASE.json defaults if present in the repo checkout."""
    root = Path(repo_root).expanduser().resolve() if repo_root is not None else _REPO_ROOT.resolve()
    path = root / "CLEAN_RELEASE.json"
    if not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _validate_http_url(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Only http:// or https:// URLs are allowed: {url!r}")
    return parsed.geturl()


def fetch_remote_pack_index(
    index_url: str,
    timeout: float = 8.0,
    auth_token: str = "",
) -> Dict[str, Any]:
    """Download and validate a remote companion registry index.json."""
    url = _validate_http_url(index_url)
    req = urllib.request.Request(url, headers=_build_auth_headers(auth_token))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(_MAX_DOWNLOAD_BYTES + 1)
    if len(data) > _MAX_DOWNLOAD_BYTES:
        raise ValueError("Remote registry index exceeds maximum size limit.")
    doc = json.loads(data.decode("utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("packs"), list):
        raise ValueError("Invalid remote companion registry format (expected 'packs' list).")
    return doc


def install_remote_pack(
    pack_url: str,
    expected_sha256: str = "",
    packs_dir: Optional[Path | str] = None,
    timeout: float = 20.0,
    auth_token: str = "",
    base_index_url: str = "",
) -> Dict[str, Any]:
    """Download a remote .companionpack.zip, optionally verify SHA-256, and install safely."""
    raw_url = str(pack_url or "").strip()
    if base_index_url and not urllib.parse.urlparse(raw_url).scheme:
        raw_url = urllib.parse.urljoin(str(base_index_url).strip(), raw_url)
    url = _validate_http_url(raw_url)
    tmp_dir = Path(tempfile.mkdtemp(prefix="companion_dl_"))
    try:
        tmp_zip = tmp_dir / "pack.companionpack.zip"
        req = urllib.request.Request(url, headers=_build_auth_headers(auth_token))
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            total = 0
            with tmp_zip.open("wb") as fh:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > _MAX_DOWNLOAD_BYTES:
                        raise ValueError("Remote companion pack exceeds 50 MB size limit.")
                    fh.write(chunk)
        actual_sha = _sha256_file(tmp_zip)
        want_sha = str(expected_sha256 or "").strip().lower()
        if want_sha and actual_sha != want_sha:
            raise ValueError(f"SHA-256 mismatch: expected {want_sha[:12]}..., got {actual_sha[:12]}...")
        res = install_companion_pack_zip(tmp_zip, packs_dir=packs_dir, overwrite=True)
        res["sha256"] = actual_sha
        return res
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def export_private_pack_server(
    out_dir: Path | str,
    base_url: str = "",
    include_individuals: bool = True,
    include_groups: bool = True,
    app_ids: Optional[Sequence[str]] = None,
    author: str = "Figures Pack Server",
    version: str = "1.0.0",
    packs_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Bundle excluded companion packs into .companionpack.zip archives + static index.json."""
    from .profiles import get_profile, list_profile_ids

    dest = Path(out_dir).expanduser().resolve()
    dest.mkdir(parents=True, exist_ok=True)

    if app_ids is not None:
        candidates = [sanitize_pack_id(a) for a in app_ids]
    else:
        candidates = [
            pid
            for pid in list_profile_ids(include_external=True, packs_dir=packs_dir)
            if pid not in CORE_ORIGINAL_APP_IDS
        ]

    available: List[str] = []
    seen = set()
    for pid in candidates:
        if pid in seen:
            continue
        prof = get_profile(pid, packs_dir=packs_dir)
        cdir = prof.get("character_dir")
        if cdir is not None and Path(cdir).is_dir():
            seen.add(pid)
            available.append(pid)

    created_zips: List[Path] = []
    if include_individuals:
        for pid in available:
            prof = get_profile(pid, packs_dir=packs_dir)
            zpath = dest / f"{pid}.companionpack.zip"
            export_companion_pack(
                [pid],
                zpath,
                bundle_name=prof.get("display_name") or pid,
                description=f"Standalone pack for {prof.get('mascot_name') or pid}",
                author=author,
                version=version,
                packs_dir=packs_dir,
            )
            created_zips.append(zpath)

    if include_groups:
        avail_set = set(available)
        for group_name, members in PRIVATE_PACK_BUNDLES.items():
            chosen = [m for m in members if m in avail_set]
            if not chosen:
                continue
            zpath = dest / f"bundle_{group_name}.companionpack.zip"
            export_companion_pack(
                chosen,
                zpath,
                bundle_name=f"Bundle: {group_name.replace('_', ' ').title()}",
                description=f"Grouped companion pack ({', '.join(chosen)})",
                author=author,
                version=version,
                packs_dir=packs_dir,
            )
            created_zips.append(zpath)

    # Bundle shared Room Mode furniture props, charms & wallpapers if present
    decor_root = _REPO_ROOT / "assets" / "decor"
    furn_dir = decor_root / "furniture"
    charms_dir = decor_root / "charms"
    wp_dir = decor_root / "wallpapers"
    decor_files: List[tuple[Path, str]] = []
    for sub_dir, sub_name in ((furn_dir, "furniture"), (charms_dir, "charms"), (wp_dir, "wallpapers")):
        if sub_dir.is_dir():
            for fp in sorted(sub_dir.iterdir()):
                if fp.is_file() and not fp.name.startswith(".") and fp.suffix.lower() in (".png", ".glb", ".obj", ".svg"):
                    decor_files.append((fp, f"assets/decor/{sub_name}/{fp.name}"))
    # Bundle curated CC0 source assets, audio SFX & provenance manifests together
    cc0_dir = decor_root / "cc0"
    if cc0_dir.is_dir():
        _cc0_exts = {".svg", ".png", ".mp3", ".wav", ".ogg", ".glb", ".obj"}
        _cc0_names = {"SOURCES.md", "sources.json"}
        for fp in sorted(cc0_dir.rglob("*")):
            if not fp.is_file() or fp.name.startswith("."):
                continue
            if fp.suffix.lower() in _cc0_exts or fp.name in _cc0_names:
                rel = fp.relative_to(decor_root).as_posix()
                decor_files.append((fp, f"assets/decor/{rel}"))
    if app_ids is None and decor_files:
        decor_zip = dest / "room_decor_bundle.companionpack.zip"
        d_manifest = {
            "schema_version": 1,
            "pack_id": "room_decor_bundle",
            "name": "Bundle: Room Decor & Wallpapers",
            "description": f"Shared furniture props and wallpapers for Interactive 2D Room Mode ({len(decor_files)} files).",
            "author": author,
            "version": version,
            "kind": "decor_bundle",
            "companions": [],
            "file_count": len(decor_files),
        }
        with zipfile.ZipFile(decor_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("pack_manifest.json", json.dumps(d_manifest, indent=2) + "\n")
            for src_f, arc_name in decor_files:
                zf.write(src_f, arc_name)
        created_zips.append(decor_zip)

    clean_base = str(base_url or "").strip().rstrip("/")
    index_path = dest / "index.json"
    index_doc = build_pack_server_index(created_zips, base_url=clean_base, out_path=index_path)

    host_hint = clean_base or "https://nnc.eeppy.me/figures-packs"
    readme_txt = (
        "Figures Private Companion Pack Server\n"
        "=====================================\n\n"
        f"Generated {len(created_zips)} archive(s) and index.json in: {dest}\n\n"
        "Quick Hosting:\n"
        "  - Python test server:  python3 -m http.server 8000 --directory .\n"
        "  - Caddy / nginx:       serve this folder over HTTPS as static files\n"
        "  - Detailed sync guide: see SERVER_SYNC.md\n\n"
        "Connect from Figures:\n"
        "  1. Open Companion Forge & Packs -> Install / Server\n"
        f"  2. Paste: {host_hint}/index.json\n"
        "  3. Click Fetch Catalog and install any pack (SHA-256 verified).\n"
    )
    (dest / "README_SERVER.txt").write_text(readme_txt, encoding="utf-8")

    server_sync_md = (
        "# Figures Private Pack Server Sync Guide\n\n"
        f"Generated bundle directory: `{dest}`\n"
        f"Archives included: `{len(created_zips)}` (`index.json` + `*.companionpack.zip`)\n"
        f"Configured base URL: `{host_hint}`\n\n"
        "## 1. Local-Machine Sync (Laptop = Server)\n\n"
        "If `nnc.eeppy.me` is served from this same machine, sync or symlink this directory directly "
        "into your web server's static root:\n\n"
        "```bash\n"
        "# Option A: Copy atomically with rsync\n"
        f'rsync -av --delete "{dest}/" /srv/www/nnc.eeppy.me/figures-packs/\n\n'
        "# Option B: Symlink (zero duplicate disk space)\n"
        f'ln -sfn "{dest}" /srv/www/nnc.eeppy.me/figures-packs\n'
        "```\n\n"
        "### Caddy static route snippet\n\n"
        "```caddyfile\n"
        "handle_path /figures-packs/* {\n"
        "    root * /srv/www/nnc.eeppy.me/figures-packs\n"
        "    file_server\n"
        "}\n"
        "```\n\n"
        "### nginx static route snippet\n\n"
        "```nginx\n"
        "location /figures-packs/ {\n"
        "    alias /srv/www/nnc.eeppy.me/figures-packs/;\n"
        "    autoindex off;\n"
        "}\n"
        "```\n\n"
        "## 2. Optional Private GitHub Sync Workflow\n\n"
        "If your server session prefers pulling artifacts from GitHub instead of local disk, "
        "attach the generated `*.companionpack.zip` files and `index.json` to a **private** GitHub Release "
        "or mirror repo:\n\n"
        "```bash\n"
        "# Upload to a private GitHub Release (example tag: packs-v1)\n"
        f'gh release create packs-v1 "{dest}"/*.companionpack.zip "{dest}/index.json" \\\n'
        "  --repo NascretisVibe/ai_desktop_companion --title \"Figures Private Packs v1\"\n\n"
        "# On the server, download the latest release bundle into the static root\n"
        "gh release download packs-v1 --repo NascretisVibe/ai_desktop_companion \\\n"
        "  --dir /srv/www/nnc.eeppy.me/figures-packs --clobber\n"
        "```\n\n"
        "## 3. Optional Bearer Token Protection\n\n"
        "Figures supports Bearer authentication on both `index.json` and `.companionpack.zip` downloads:\n\n"
        "- Set `FIGURES_PACK_SERVER_TOKEN` in the environment, **or**\n"
        "- Set `\"companion_pack_server_token\": \"<your-token>\"` locally in `~/.config/ai_gimp_addons/config.json`.\n\n"
        "Figures sends `Authorization: Bearer <token>` on fetch/install requests. "
        "Keep tokens out of git, `index.json`, and this file.\n\n"
        "### Connecting from Figures\n\n"
        "1. Open **Companion Forge & Packs → Install / Server**.\n"
        f"2. Enter `{host_hint}/index.json` (auto-filled on clean public releases).\n"
        "3. Click **Fetch Catalog** and install individual companions or grouped bundles (SHA-256 verified).\n"
    )
    (dest / "SERVER_SYNC.md").write_text(server_sync_md, encoding="utf-8")

    return {
        "out_dir": dest,
        "index_path": index_path,
        "server_sync_path": dest / "SERVER_SYNC.md",
        "zips": created_zips,
        "pack_count": len(index_doc.get("packs") or []),
        "index": index_doc,
    }


def export_clean_figures_repo(
    out_dir: Path | str,
    repo_root: Optional[Path | str] = None,
    init_git: bool = False,
    pack_server_url: str = "",
    overwrite: bool = False,
) -> Dict[str, Any]:
    """Export a clean public-safe Figures repo keeping only original core assets (pepako_puppet, icons)."""
    src_root = Path(repo_root).expanduser().resolve() if repo_root is not None else _REPO_ROOT.resolve()
    dest = Path(out_dir).expanduser().resolve()

    if dest == src_root:
        raise ValueError("out_dir cannot equal repo_root.")
    if str(src_root).startswith(str(dest) + os.sep):
        raise ValueError("out_dir cannot be an ancestor directory of repo_root.")
    git_dir = (src_root / ".git").resolve()
    if dest == git_dir or str(dest).startswith(str(git_dir) + os.sep):
        raise ValueError("out_dir cannot be inside .git/.")

    if dest.exists() and any(dest.iterdir()):
        if not overwrite:
            raise FileExistsError(f"Destination directory is not empty (pass overwrite=True): {dest}")
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)

    included_assets: List[str] = []
    excluded_assets: List[str] = []
    assets_src = src_root / "assets"
    if assets_src.is_dir():
        for child in sorted(assets_src.iterdir(), key=lambda p: p.name.lower()):
            if child.name in CORE_ORIGINAL_ASSET_DIRS:
                included_assets.append(child.name)
            else:
                excluded_assets.append(child.name)

    files_copied = 0
    for item in sorted(src_root.rglob("*")):
        if not item.is_file():
            continue
        rel = item.relative_to(src_root)
        parts = rel.parts
        if any(p in _CLEAN_SKIP_DIRS for p in parts):
            continue
        if parts and parts[0] in _CLEAN_SKIP_TOP_DIRS:
            continue
        if rel.as_posix() in _CLEAN_SKIP_REL_PATHS:
            continue
        if item.name in _CLEAN_SKIP_FILES or item.name.startswith(".env."):
            continue
        low_name = item.name.lower()
        if low_name.endswith(".tmp") or low_name.endswith("_prev.png") or low_name.endswith(".pyc"):
            continue
        if len(parts) >= 2 and parts[0] == "assets":
            if parts[1] not in CORE_ORIGINAL_ASSET_DIRS:
                continue
        dst_file = dest / rel
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, dst_file)
        files_copied += 1

    clean_pack_url = str(pack_server_url or "").strip().rstrip("/")
    if clean_pack_url:
        pack_index_url = clean_pack_url if clean_pack_url.lower().endswith(".json") else f"{clean_pack_url}/index.json"
    else:
        pack_index_url = ""
    release_meta = {
        "schema": "figures-clean-release/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "core_app_ids": sorted(CORE_ORIGINAL_APP_IDS),
        "included_assets": sorted(included_assets),
        "excluded_assets": sorted(excluded_assets),
        "pack_server_url": str(pack_server_url or "").strip(),
        "pack_index_url": pack_index_url,
    }
    (dest / "CLEAN_RELEASE.json").write_text(json.dumps(release_meta, indent=2) + "\n", encoding="utf-8")

    git_initialized = False
    if init_git:
        subprocess.run(["git", "init", "-b", "main"], cwd=str(dest), check=True, capture_output=True, text=True)
        subprocess.run(["git", "add", "-A"], cwd=str(dest), check=True, capture_output=True, text=True)
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Figures",
                "-c",
                "user.email=figures@local",
                "commit",
                "-m",
                "Initial clean public release of Figures",
            ],
            cwd=str(dest),
            check=True,
            capture_output=True,
            text=True,
        )
        git_initialized = True

    return {
        "out_dir": dest,
        "files_copied": files_copied,
        "included_assets": sorted(included_assets),
        "excluded_assets": sorted(excluded_assets),
        "git_initialized": git_initialized,
    }
