"""Basic semantic GTK theming presets + custom JSON theme loader for Figures."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from shared.ai_lab.config import resolve_figures_config_dir

DEFAULT_THEMES_DIR = resolve_figures_config_dir() / "themes"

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
        t.update({k: v for k, v in theme.items() if v})
    bg = t["bg"]
    surface = t["surface"]
    accent = t["accent"]
    accent_soft = t["accent_soft"]
    accent_border = t["accent_border"]
    text = t["text"]
    return f"""
        .companion-bubble,
        .companion-bubble:backdrop {{
            background-color: {bg};
            color: {text};
            border: 2px solid {accent};
            border-radius: 14px;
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
            border-radius: 14px;
            padding: 3px 6px;
        }}
        .companion-quick-entry {{
            background: transparent;
            background-color: {surface};
            color: {text};
            border: 1px solid {accent_border};
            border-radius: 10px;
            padding: 3px 8px;
            font-size: 11px;
        }}
        .companion-quick-btn {{
            background-color: {accent_soft};
            color: {text};
            border: 1px solid {accent_border};
            border-radius: 9px;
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
    """
