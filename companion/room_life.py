"""Zero-token lazy off-screen room simulation & procedural vector SVG doodles."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import random
import time
from typing import Any, Dict, List, Optional

from .rooms import DEFAULT_ROOMS_DIR, _atomic_write_text, get_room_dir, sanitize_room_id

_MAX_DOODLES = 20
_MAX_AWAY_LOG = 30

_COMPANION_AWAY_EVENTS: Dict[str, List[str]] = {
    "steam": [
        "Sorted a stack of game parcels by install size.",
        "Gave the calico cat a tiny cap lint-roll while you were out.",
        "Dusted off the handheld PC dock and checked backlog ribbons.",
        "Queued a fresh parcel reminder on the corkboard.",
    ],
    "gimp": [
        "Organized spare brushes and wiped stray cyan paint smudges.",
        "Taped a fresh Qbist swatch card onto the wall.",
        "Double-checked that every layer mask had clean edges.",
    ],
    "krita": [
        "Flipped a scrap sketch upside down to check its silhouette.",
        "Refilled the virtual watercolor jar and tidied the desk.",
    ],
    "inkscape": [
        "Nudged three stray Bezier handles back onto the pixel grid.",
        "Polished a tiny geometric corner ornament.",
    ],
    "cachyos": [
        "Swept invisible lint off the cooling fan grille.",
        "Stared judgmentally at your RAM gauge while keeping watch.",
    ],
    "firefox": [
        "Stacked idle tab reminders neatly into a coaster pile.",
        "Watered the desk succulent and guarded your open tabs.",
    ],
    "obsidian": [
        "Straightened index cards and checked orphan bookmark ribbons.",
        "Perched quietly above the crystal shelf watching the stars.",
    ],
    "godot": [
        "Stacked loose node cards into a tiny signal tree.",
        "Tidied the desk and turned the plushie toward the window.",
    ],
    "libresprite": [
        "Alphabetized a 16-color swatch tray by hue.",
        "Cleared stray stray-pixels off the scratchpad.",
    ],
    "github_copilot": [
        "Tidied branch sticky notes and dusted the terminal bezel.",
        "Checked that the hallway MCP mailbox stayed neat.",
    ],
}

_DEFAULT_AWAY_EVENTS = [
    "Tidied the desk props and straightened the studio lamp.",
    "Watered the succulent plant while keeping the room warm.",
    "Flipped through room notes and waited patiently for your return.",
]


def _life_path(app_id: str, rooms_dir: Optional[Path | str] = None) -> Path:
    return get_room_dir(sanitize_room_id(app_id), rooms_dir=rooms_dir) / "room_life.json"


def _doodles_dir(app_id: str, rooms_dir: Optional[Path | str] = None) -> Path:
    return get_room_dir(sanitize_room_id(app_id), rooms_dir=rooms_dir) / "doodles"


def load_room_life(app_id: str, rooms_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    """Load persisted off-screen diary state for ``app_id``."""
    p = _life_path(app_id, rooms_dir=rooms_dir)
    base = {"last_seen_epoch": 0.0, "away_log": [], "doodle_count": 0}
    if not p.is_file():
        return base
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            base["last_seen_epoch"] = float(data.get("last_seen_epoch") or 0.0)
            log = data.get("away_log")
            base["away_log"] = [x for x in log if isinstance(x, dict)][-_MAX_AWAY_LOG:] if isinstance(log, list) else []
            base["doodle_count"] = int(data.get("doodle_count") or 0)
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    return base


def _save_room_life(app_id: str, doc: Dict[str, Any], rooms_dir: Optional[Path | str] = None) -> None:
    p = _life_path(app_id, rooms_dir=rooms_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    doc["away_log"] = list(doc.get("away_log") or ())[-_MAX_AWAY_LOG:]
    _atomic_write_text(p, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def list_room_doodles(app_id: str, rooms_dir: Optional[Path | str] = None) -> List[Path]:
    """Return saved SVG doodle paths newest-first."""
    ddir = _doodles_dir(app_id, rooms_dir=rooms_dir)
    if not ddir.is_dir():
        return []
    return sorted(ddir.glob("*.svg"), key=lambda p: p.stat().st_mtime, reverse=True)


def _prune_old_doodles(ddir: Path, keep: int = _MAX_DOODLES) -> None:
    files = sorted(ddir.glob("*.svg"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep:]:
        try:
            old.unlink()
        except OSError:
            pass


def _render_motif_svg(motif: str, rng: random.Random) -> tuple[str, str]:
    palettes = {
        "steam": ("#1e2948", "#f7c948", "#f48fb1", "#fff4e6"),
        "gimp": ("#2b2d42", "#4cc9f0", "#f7b267", "#fdf8f0"),
        "obsidian": ("#1a1b33", "#9b72cf", "#ffd166", "#f2ecff"),
        "godot": ("#1d2c44", "#478cbf", "#ffd166", "#f0f7ff"),
        "libresprite": ("#241d36", "#ff6b9d", "#72efdd", "#fff5fb"),
        "cachyos": ("#10252b", "#20d6b2", "#ffd166", "#ecfffb"),
        "default": ("#2d2a32", "#ff9f68", "#6ec6ca", "#faf4ea"),
    }
    ink, acc1, acc2, paper = palettes.get(motif, palettes["default"])
    shapes: List[str] = []

    if motif == "steam":
        title = "Cat-Cap Parcel Sketch"
        shapes.append(f'<rect x="52" y="110" width="136" height="84" rx="10" fill="{acc1}" stroke="{ink}" stroke-width="5"/>')
        shapes.append(f'<rect x="108" y="110" width="24" height="36" fill="{paper}" stroke="{ink}" stroke-width="3"/>')
        shapes.append(f'<circle cx="120" cy="84" r="30" fill="{acc2}" stroke="{ink}" stroke-width="5"/>')
        shapes.append(f'<path d="M92,72 Q120,42 148,72 Z" fill="{ink}"/>')
        shapes.append(f'<polygon points="98,64 103,44 114,58" fill="{ink}"/>')
        shapes.append(f'<polygon points="142,64 137,44 126,58" fill="{ink}"/>')
        shapes.append(f'<circle cx="110" cy="86" r="4" fill="{ink}"/><circle cx="130" cy="86" r="4" fill="{ink}"/>')
        shapes.append(f'<path d="M114,96 Q120,102 126,96" fill="none" stroke="{ink}" stroke-width="3" stroke-linecap="round"/>')
    elif motif == "gimp":
        title = "Qbist Prism Study"
        for i in range(6):
            ang = i * 60 + rng.randint(-8, 8)
            cx = 120 + int(34 * rng.uniform(-0.8, 0.8))
            cy = 120 + int(34 * rng.uniform(-0.8, 0.8))
            sz = rng.randint(26, 46)
            col = acc1 if i % 2 == 0 else acc2
            shapes.append(
                f'<polygon points="{cx},{cy-sz} {cx+sz},{cy+sz//2} {cx-sz},{cy+sz//2}" '
                f'fill="{col}" fill-opacity="0.72" stroke="{ink}" stroke-width="4" '
                f'transform="rotate({ang} {cx} {cy})"/>'
            )
    elif motif == "obsidian":
        title = "Night Constellation Card"
        pts = [(rng.randint(36, 204), rng.randint(36, 204)) for _ in range(7)]
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            shapes.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{acc1}" stroke-width="2.5" stroke-dasharray="4 4"/>')
        for x, y in pts:
            r = rng.randint(5, 9)
            shapes.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{acc2}" stroke="{ink}" stroke-width="2.5"/>')
    elif motif == "godot":
        title = "Node & Signal Tree"
        root = (120, 56)
        kids = [(64, 128), (120, 128), (176, 128)]
        leafs = [(48, 186), (92, 186), (156, 186), (192, 186)]
        for kx, ky in kids:
            shapes.append(f'<line x1="{root[0]}" y1="{root[1]}" x2="{kx}" y2="{ky}" stroke="{ink}" stroke-width="4"/>')
        for idx, (lx, ly) in enumerate(leafs):
            px, py = kids[0 if idx < 2 else 2]
            shapes.append(f'<line x1="{px}" y1="{py}" x2="{lx}" y2="{ly}" stroke="{acc1}" stroke-width="3.5"/>')
        for x, y, c in [(*root, acc2), *((x, y, acc1) for x, y in kids), *((x, y, "#ffffff") for x, y in leafs)]:
            shapes.append(f'<circle cx="{x}" cy="{y}" r="14" fill="{c}" stroke="{ink}" stroke-width="4"/>')
    elif motif == "libresprite":
        title = "Pixel Sparkle Grid"
        grid = [
            "0001000",
            "0012100",
            "0123210",
            "1233321",
            "0123210",
            "0012100",
            "0001000",
        ]
        cmap = {"1": ink, "2": acc1, "3": acc2}
        step = 24
        ox, oy = 36, 36
        for ry, row in enumerate(grid):
            for rx, ch in enumerate(row):
                if ch in cmap:
                    shapes.append(
                        f'<rect x="{ox + rx * step}" y="{oy + ry * step}" width="{step}" height="{step}" fill="{cmap[ch]}"/>'
                    )
    elif motif == "cachyos":
        title = "Cooling Wave Telemetry"
        for row_idx in range(3):
            y0 = 76 + row_idx * 42
            amp = 14 + row_idx * 4
            col = acc1 if row_idx % 2 == 0 else acc2
            d = f"M28,{y0} Q74,{y0 - amp} 120,{y0} T212,{y0}"
            shapes.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="6" stroke-linecap="round"/>')
        shapes.append(f'<circle cx="192" cy="52" r="14" fill="{acc2}" stroke="{ink}" stroke-width="4"/>')
    else:
        title = "Desk Notebook Doodle"
        cx, cy = 120, 118
        for i in range(5):
            r = 18 + i * 16
            col = acc1 if i % 2 == 0 else acc2
            shapes.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{col}" stroke-width="4" stroke-dasharray="12 8"/>')
        shapes.append(f'<polygon points="120,86 128,110 154,110 133,125 141,150 120,135 99,150 107,125 86,110 112,110" fill="{acc1}" stroke="{ink}" stroke-width="4"/>')

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240" width="240" height="240">\n'
        f'  <rect x="6" y="6" width="228" height="228" rx="22" fill="{paper}" stroke="{ink}" stroke-width="5"/>\n'
        + "".join(f"  {s}\n" for s in shapes)
        + f'  <text x="120" y="218" text-anchor="middle" font-family="sans-serif" font-size="11" fill="{ink}" opacity="0.72">{title}</text>\n'
        + "</svg>\n"
    )
    return title, svg


def generate_companion_doodle_svg(
    app_id: str,
    seed: Optional[int] = None,
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Generate and save a minimalist 240x240 procedural vector doodle into ``rooms/<app_id>/doodles/``."""
    clean_app = sanitize_room_id(app_id)
    motif = clean_app if clean_app in ("steam", "gimp", "obsidian", "godot", "libresprite", "cachyos") else "default"
    rng = random.Random(seed) if seed is not None else random.SystemRandom()
    title, svg = _render_motif_svg(motif, rng)
    ddir = _doodles_dir(clean_app, rooms_dir=rooms_dir)
    ddir.mkdir(parents=True, exist_ok=True)
    ts = int(time.time() * 1000)
    out = ddir / f"{ts}_{motif}.svg"
    _atomic_write_text(out, svg)
    _prune_old_doodles(ddir, keep=_MAX_DOODLES)

    life = load_room_life(clean_app, rooms_dir=rooms_dir)
    life["doodle_count"] = int(life.get("doodle_count") or 0) + 1
    _save_room_life(clean_app, life, rooms_dir=rooms_dir)
    return {"ok": True, "path": str(out), "motif": motif, "title": title}


def simulate_offscreen_activity(
    app_id: str,
    rooms_dir: Optional[Path | str] = None,
    now: Optional[float] = None,
    min_away_s: float = 1200.0,
) -> Dict[str, Any]:
    """Lazy zero-token elapsed-time room simulation run when returning to a companion's room."""
    clean_app = sanitize_room_id(app_id)
    cur_ts = float(time.time() if now is None else now)
    life = load_room_life(clean_app, rooms_dir=rooms_dir)
    prev_ts = float(life.get("last_seen_epoch") or 0.0)

    if prev_ts <= 0.0:
        life["last_seen_epoch"] = cur_ts
        _save_room_life(clean_app, life, rooms_dir=rooms_dir)
        return {"events": [], "whisper": "", "doodle": None, "elapsed_s": 0.0}

    elapsed = max(0.0, cur_ts - prev_ts)
    if elapsed < float(min_away_s):
        life["last_seen_epoch"] = cur_ts
        _save_room_life(clean_app, life, rooms_dir=rooms_dir)
        return {"events": [], "whisper": "", "doodle": None, "elapsed_s": elapsed}

    rng = random.Random(int(cur_ts) ^ hash(clean_app))
    pool = _COMPANION_AWAY_EVENTS.get(clean_app) or _DEFAULT_AWAY_EVENTS
    chosen_count = 2 if elapsed >= 3600.0 and len(pool) >= 2 else 1
    chosen = rng.sample(pool, k=min(chosen_count, len(pool)))
    hour = datetime.fromtimestamp(cur_ts).hour
    if hour >= 20 or hour < 6:
        chosen = chosen[:1] + ["Flipped the cozy desk lamp on after dark."]

    iso = datetime.fromtimestamp(cur_ts, tz=timezone.utc).isoformat(timespec="minutes").replace("+00:00", "Z")
    doodle_res = None
    if elapsed >= 3600.0:
        doodle_res = generate_companion_doodle_svg(clean_app, seed=int(cur_ts), rooms_dir=rooms_dir)
        life = load_room_life(clean_app, rooms_dir=rooms_dir)
        chosen.append(f"Sketched '{doodle_res['title']}' in the doodles folder!")

    events: List[Dict[str, Any]] = []
    for note in chosen:
        rec = {"ts": iso, "away_min": int(elapsed // 60), "note": note}
        events.append(rec)
        life["away_log"].append(rec)

    life["last_seen_epoch"] = cur_ts
    _save_room_life(clean_app, life, rooms_dir=rooms_dir)

    mins = max(1, int(elapsed // 60))
    span = f"{mins // 60}h {mins % 60}m" if mins >= 60 else f"{mins}m"
    whisper = f"Welcome back ({span})! {chosen[0]}"
    return {"events": events, "whisper": whisper, "doodle": doodle_res, "elapsed_s": elapsed}
