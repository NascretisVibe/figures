"""Basic semantic GTK theming presets, custom theme CRUD & IRC chat formatting for Figures."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any, Dict, Optional
import zlib

from shared.ai_lab.config import resolve_figures_config_dir

DEFAULT_THEMES_DIR = resolve_figures_config_dir() / "themes"


def pick_contrasting_text_color(css_color: str) -> str:
    """Pick dark (#11141a) or white (#ffffff) text for strong WCAG-friendly contrast."""
    s = str(css_color or "").strip().lower()
    r = g = b = 128.0
    m_hex = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", s)
    if m_hex:
        hx = m_hex.group(1)
        if len(hx) == 3:
            hx = "".join(c * 2 for c in hx)
        r = float(int(hx[0:2], 16))
        g = float(int(hx[2:4], 16))
        b = float(int(hx[4:6], 16))
    else:
        m_rgb = re.search(r"rgba?\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)", s)
        if m_rgb:
            r = max(0.0, min(255.0, float(m_rgb.group(1))))
            g = max(0.0, min(255.0, float(m_rgb.group(2))))
            b = max(0.0, min(255.0, float(m_rgb.group(3))))
    lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
    return "#11141a" if lum > 0.45 else "#ffffff"

IRC_NICK_PALETTE = (
    "#60a5fa",  # blue
    "#34d399",  # emerald
    "#fbbf24",  # amber
    "#f472b6",  # pink
    "#a78bfa",  # violet
    "#2dd4bf",  # teal
    "#fb923c",  # orange
    "#4ade80",  # lime
    "#38bdf8",  # sky
    "#e879f9",  # fuchsia
    "#facc15",  # yellow
    "#fb7185",  # rose
)

_IRC_META_SPEAKERS = frozenset({
    "system",
    "tools used",
    "kami action",
    "kami inbox",
    "paper-doll rig",
    "theme studio",
})

THEME_PRESETS: Dict[str, Dict[str, Any]] = {
    "default": {
        "id": "default",
        "label": "Default (Figures Slate)",
        "bg": "rgba(20, 24, 34, 0.94)",
        "surface": "rgba(12, 15, 22, 0.70)",
        "accent": "#4cc9f0",
        "accent_soft": "rgba(76, 201, 240, 0.20)",
        "accent_border": "rgba(76, 201, 240, 0.65)",
        "text": "#f4f6fa",
    },
    "midnight_ink": {
        "id": "midnight_ink",
        "label": "Midnight Ink",
        "bg": "rgba(18, 20, 38, 0.95)",
        "surface": "rgba(10, 12, 26, 0.78)",
        "accent": "#7c8cff",
        "accent_soft": "rgba(124, 140, 255, 0.22)",
        "accent_border": "rgba(124, 140, 255, 0.68)",
        "text": "#eef1ff",
    },
    "warm_paper": {
        "id": "warm_paper",
        "label": "Warm Paper (Kami Cardstock)",
        "bg": "rgba(247, 241, 227, 0.97)",
        "surface": "rgba(235, 226, 206, 0.85)",
        "accent": "#d97742",
        "accent_soft": "rgba(217, 119, 66, 0.16)",
        "accent_border": "rgba(217, 119, 66, 0.72)",
        "text": "#26211c",
    },
    "retro_crt": {
        "id": "retro_crt",
        "label": "Retro CRT (Phosphor)",
        "bg": "rgba(10, 18, 12, 0.95)",
        "surface": "rgba(6, 12, 8, 0.82)",
        "accent": "#4af626",
        "accent_soft": "rgba(74, 246, 38, 0.16)",
        "accent_border": "rgba(74, 246, 38, 0.68)",
        "text": "#d7ffcf",
    },
    "cachy_cyan": {
        "id": "cachy_cyan",
        "label": "Cachy Cyan",
        "bg": "rgba(16, 25, 32, 0.95)",
        "surface": "rgba(10, 16, 22, 0.78)",
        "accent": "#00d4aa",
        "accent_soft": "rgba(0, 212, 170, 0.18)",
        "accent_border": "rgba(0, 212, 170, 0.68)",
        "text": "#e6fbf7",
    },
    "sakura_latte": {
        "id": "sakura_latte",
        "label": "Sakura Latte (Warm Pastel)",
        "bg": "rgba(250, 238, 239, 0.96)",
        "surface": "rgba(241, 222, 225, 0.86)",
        "accent": "#d96b88",
        "accent_soft": "rgba(217, 107, 136, 0.18)",
        "accent_border": "rgba(217, 107, 136, 0.72)",
        "text": "#352428",
    },
    "solarized_studio": {
        "id": "solarized_studio",
        "label": "Solarized Studio",
        "bg": "rgba(0, 43, 54, 0.95)",
        "surface": "rgba(7, 54, 66, 0.86)",
        "accent": "#2aa198",
        "accent_soft": "rgba(42, 161, 152, 0.22)",
        "accent_border": "rgba(42, 161, 152, 0.72)",
        "text": "#eee8d5",
    },
    "nord_frost": {
        "id": "nord_frost",
        "label": "Nordic Frost",
        "bg": "rgba(46, 52, 64, 0.95)",
        "surface": "rgba(59, 66, 82, 0.84)",
        "accent": "#88c0d0",
        "accent_soft": "rgba(136, 192, 208, 0.20)",
        "accent_border": "rgba(136, 192, 208, 0.72)",
        "text": "#eceff4",
    },
    "amber_terminal": {
        "id": "amber_terminal",
        "label": "Amber VT100 Phosphor",
        "bg": "rgba(22, 15, 8, 0.96)",
        "surface": "rgba(14, 10, 5, 0.86)",
        "accent": "#ffb000",
        "accent_soft": "rgba(255, 176, 0, 0.18)",
        "accent_border": "rgba(255, 176, 0, 0.72)",
        "text": "#ffe5a3",
    },
    "gameboy_pocket": {
        "id": "gameboy_pocket",
        "label": "DMG Pocket Olive",
        "bg": "rgba(155, 188, 15, 0.95)",
        "surface": "rgba(139, 172, 15, 0.90)",
        "accent": "#306230",
        "accent_soft": "rgba(48, 98, 48, 0.20)",
        "accent_border": "rgba(15, 56, 15, 0.76)",
        "text": "#0f380f",
    },
    "lavender_dusk": {
        "id": "lavender_dusk",
        "label": "Lavender Dusk",
        "bg": "rgba(33, 28, 48, 0.95)",
        "surface": "rgba(24, 20, 36, 0.84)",
        "accent": "#c084fc",
        "accent_soft": "rgba(192, 132, 252, 0.20)",
        "accent_border": "rgba(192, 132, 252, 0.70)",
        "text": "#f3ebff",
    },
}


def _load_custom_themes(themes_dir: Optional[Path | str] = None) -> Dict[str, Dict[str, Any]]:
    root = Path(themes_dir).expanduser() if themes_dir is not None else Path(DEFAULT_THEMES_DIR).expanduser()
    if not root.is_dir():
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for fp in sorted(root.glob("*.json"), key=lambda p: p.name.lower()):
        try:
            doc = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(doc, dict):
            continue
        tid = str(doc.get("id") or fp.stem).strip().lower()
        if not tid:
            continue
        merged = dict(THEME_PRESETS["default"])
        merged.update(doc)
        merged["id"] = tid
        merged.setdefault("label", tid.replace("_", " ").title())
        out[tid] = merged
    return out


def list_themes(themes_dir: Optional[Path | str] = None) -> Dict[str, str]:
    """Return {theme_id: display_label} including built-in presets and optional custom JSON files."""
    labels = {tid: t["label"] for tid, t in THEME_PRESETS.items()}
    for tid, t in _load_custom_themes(themes_dir=themes_dir).items():
        labels[tid] = str(t.get("label") or tid)
    return labels


def resolve_theme(theme_id: str = "default", themes_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    """Return normalized semantic theme dict, falling back to 'default'."""
    clean = str(theme_id or "default").strip().lower()
    if clean in THEME_PRESETS:
        return dict(THEME_PRESETS[clean])
    custom = _load_custom_themes(themes_dir=themes_dir)
    if clean in custom:
        return dict(custom[clean])
    return dict(THEME_PRESETS["default"])


def build_gtk_theme_css(theme: Dict[str, Any]) -> str:
    """Render GTK3 CSS stylesheet from a semantic theme dictionary."""
    t = dict(THEME_PRESETS["default"])
    if isinstance(theme, dict):
        t.update({k: v for k, v in theme.items() if v not in (None, "")})
    bg = t["bg"]
    surface = t["surface"]
    accent = t["accent"]
    accent_soft = t["accent_soft"]
    accent_border = t["accent_border"]
    text = t["text"]
    accent_fg = pick_contrasting_text_color(accent)
    try:
        radius = max(4, min(24, int(t.get("radius", 14) or 14)))
    except (TypeError, ValueError):
        radius = 14
    btn_radius = max(3, radius - 5)
    entry_radius = max(3, radius - 4)
    custom_css = str(t.get("custom_css") or "").strip()[:2000]
    extra_block = f"\n        {custom_css}\n" if custom_css else ""
    return f"""
        .companion-bubble,
        .companion-bubble:backdrop {{
            background-color: {bg};
            color: {text};
            border: 2px solid {accent};
            border-radius: {radius}px;
            padding: 9px 13px;
        }}
        .companion-bubble label,
        .companion-bubble label:backdrop {{
            color: {text};
        }}
        .companion-bubble scrolledwindow,
        .companion-bubble viewport {{
            background-color: transparent;
            border: none;
        }}
        .companion-quickbar {{
            background-color: {bg};
            border: 1.5px solid {accent_border};
            border-radius: {radius}px;
            padding: 3px 6px;
        }}
        .companion-quick-entry {{
            background: transparent;
            background-color: {surface};
            color: {text};
            border: 1px solid {accent_border};
            border-radius: {entry_radius}px;
            padding: 3px 8px;
            font-size: 11px;
        }}
        .companion-quick-btn {{
            background-color: {accent_soft};
            color: {text};
            border: 1px solid {accent_border};
            border-radius: {btn_radius}px;
            padding: 2px 7px;
            min-height: 0;
            min-width: 0;
            font-size: 11px;
        }}
        .companion-quick-btn:hover {{
            background-color: {accent_border};
        }}
        .figures-themed {{
            border-color: {accent_border};
        }}
        window.figures-chat-window,
        window.figures-themed-dialog,
        dialog.figures-themed-dialog {{
            background-color: {bg};
            color: {text};
        }}
        .figures-chat-window label,
        .figures-chat-window checkbutton,
        .figures-chat-window frame > label,
        .figures-themed-dialog label,
        .figures-themed-dialog checkbutton,
        .figures-themed-dialog frame > label {{
            color: {text};
        }}
        .figures-chat-window textview,
        .figures-chat-window textview text,
        .figures-themed-dialog textview,
        .figures-themed-dialog textview text {{
            background-color: {surface};
            color: {text};
        }}
        .figures-chat-window entry,
        .figures-chat-window spinbutton,
        .figures-chat-window combobox button,
        .figures-themed-dialog entry,
        .figures-themed-dialog spinbutton,
        .figures-themed-dialog combobox button {{
            background-color: {surface};
            color: {text};
            border: 1px solid {accent_border};
            border-radius: {entry_radius}px;
        }}
        .figures-chat-window button,
        .figures-themed-dialog button {{
            background-color: {accent_soft};
            color: {text};
            border: 1px solid {accent_border};
            border-radius: {btn_radius}px;
        }}
        .figures-chat-window button:hover,
        .figures-chat-window button:checked,
        .figures-themed-dialog button:hover,
        .figures-themed-dialog button:checked {{
            background-color: {accent_border};
        }}
        .figures-chat-window button.suggested-action,
        .figures-themed-dialog button.suggested-action {{
            background-color: {accent};
            color: {accent_fg};
            border-color: {accent};
        }}
        .figures-chat-window button.suggested-action label,
        .figures-themed-dialog button.suggested-action label {{
            color: {accent_fg};
        }}
        .figures-chat-window frame > border,
        .figures-themed-dialog frame > border {{
            border-color: {accent_border};
            border-radius: {btn_radius}px;
        }}
        .figures-chat-window notebook > header,
        .figures-themed-dialog notebook > header {{
            background-color: {surface};
        }}
        .figures-chat-window notebook tab,
        .figures-chat-window notebook tab label,
        .figures-themed-dialog notebook tab,
        .figures-themed-dialog notebook tab label {{
            color: {text};
        }}
        .figures-chat-window notebook tab:checked,
        .figures-themed-dialog notebook tab:checked {{
            border-bottom: 2px solid {accent};
        }}
        .figures-chat-window scrollbar slider,
        .figures-themed-dialog scrollbar slider {{
            background-color: {accent_border};
            border-radius: 6px;
        }}{extra_block}
    """


def sanitize_theme_id(raw_id: str) -> str:
    """Normalize a theme slug to lowercase ``[a-z0-9_]`` (max 40 chars)."""
    slug = re.sub(r"[^a-z0-9]+", "_", str(raw_id or "").strip().lower()).strip("_")
    return slug[:40]


def is_custom_theme(theme_id: str, themes_dir: Optional[Path | str] = None) -> bool:
    """Return True if ``theme_id`` corresponds to a saved custom theme JSON."""
    clean = sanitize_theme_id(theme_id)
    if not clean or clean in THEME_PRESETS:
        return False
    return clean in _load_custom_themes(themes_dir=themes_dir)


def save_custom_theme(
    theme_doc: Dict[str, Any],
    themes_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Validate and atomically save a custom Figures theme JSON under ``themes_dir``."""
    if not isinstance(theme_doc, dict):
        return {"ok": False, "error": "Theme document must be a dict."}
    raw_label = str(theme_doc.get("label") or "").strip()[:64]
    raw_id = str(theme_doc.get("id") or raw_label).strip()
    tid = sanitize_theme_id(raw_id)
    if not tid:
        return {"ok": False, "error": "Please enter a theme name or ID."}
    if tid in THEME_PRESETS:
        tid = sanitize_theme_id(f"{tid}_custom")

    merged = dict(THEME_PRESETS["default"])
    for key in ("bg", "surface", "accent", "accent_soft", "accent_border", "text"):
        val = str(theme_doc.get(key) or "").strip()
        if val:
            merged[key] = val[:80]
    try:
        merged["radius"] = max(4, min(24, int(theme_doc.get("radius", 14) or 14)))
    except (TypeError, ValueError):
        merged["radius"] = 14
    merged["custom_css"] = str(theme_doc.get("custom_css") or "").strip()[:2000]
    merged["id"] = tid
    merged["label"] = raw_label or tid.replace("_", " ").title()

    root = Path(themes_dir).expanduser() if themes_dir is not None else Path(DEFAULT_THEMES_DIR).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    out_path = root / f"{tid}.json"
    tmp_path = out_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(out_path)
    return {"ok": True, "theme": merged, "path": str(out_path)}


def delete_custom_theme(
    theme_id: str,
    themes_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Delete a custom theme JSON file (refuses to delete built-in presets)."""
    clean = sanitize_theme_id(theme_id)
    if not clean:
        return {"ok": False, "error": "Theme ID is required."}
    if clean in THEME_PRESETS:
        return {"ok": False, "error": "Built-in theme presets cannot be deleted."}
    root = Path(themes_dir).expanduser() if themes_dir is not None else Path(DEFAULT_THEMES_DIR).expanduser()
    target = root / f"{clean}.json"
    if not target.is_file():
        return {"ok": False, "error": f"Custom theme '{clean}' not found."}
    target.unlink()
    return {"ok": True, "deleted": clean}


def irc_nick_color(speaker: str) -> str:
    """Return a deterministic high-contrast IRC nick color for ``speaker``."""
    low = str(speaker or "").strip().lower()
    if low == "you":
        return "#ffffff"
    if low in _IRC_META_SPEAKERS:
        return "#94a3b8"
    idx = zlib.crc32(low.encode("utf-8")) % len(IRC_NICK_PALETTE)
    return IRC_NICK_PALETTE[idx]


def format_irc_line_parts(
    speaker: str,
    text: str,
    timestamp_hhmm: Optional[str] = None,
) -> Dict[str, Any]:
    """Format a chat turn into authentic IRC message/action/notice parts."""
    ts = str(timestamp_hhmm or datetime.now().strftime("%H:%M")).strip()
    spk_clean = str(speaker or "anon").strip()
    body_raw = str(text or "")
    spk_low = spk_clean.lower()
    short_nick = re.sub(r"\s+", "_", spk_clean)[:22] or "anon"

    if spk_low in _IRC_META_SPEAKERS:
        body = body_raw if spk_low == "system" else f"[{spk_clean}] {body_raw}"
        return {
            "ts": ts,
            "kind": "notice",
            "nick": "-!-",
            "color": "#94a3b8",
            "body": body,
            "plain": f"[{ts}] -!- {body}",
        }

    stripped = body_raw.strip()
    if stripped.lower().startswith("/me "):
        act = stripped[4:].strip()
        return {
            "ts": ts,
            "kind": "action",
            "nick": short_nick,
            "color": irc_nick_color(spk_clean),
            "body": act,
            "plain": f"[{ts}] * {short_nick} {act}",
        }
    if (
        len(stripped) >= 3
        and stripped.startswith("*")
        and stripped.endswith("*")
        and "\n" not in stripped
        and stripped.count("*") == 2
    ):
        act = stripped[1:-1].strip()
        return {
            "ts": ts,
            "kind": "action",
            "nick": short_nick,
            "color": irc_nick_color(spk_clean),
            "body": act,
            "plain": f"[{ts}] * {short_nick} {act}",
        }

    return {
        "ts": ts,
        "kind": "msg",
        "nick": short_nick,
        "color": irc_nick_color(spk_clean),
        "body": body_raw,
        "plain": f"[{ts}] <{short_nick}> {body_raw}",
    }


def build_irc_chat_css() -> str:
    """Return compact monospace IRC terminal CSS scoped to `.figures-chat-irc`."""
    return """
        .figures-chat-irc,
        .figures-chat-irc text {
            background-color: #11141a;
            color: #e2e8f0;
            font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace;
            font-size: 9.5pt;
        }
        .figures-irc-topic {
            background-color: #1e2430;
            border: 1px solid #334155;
            border-radius: 4px;
            padding: 3px 8px;
        }
        .figures-irc-topic label {
            color: #4cc9f0;
            font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace;
            font-size: 8.5pt;
        }
    """
