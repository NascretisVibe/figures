"""Conversational KDE Plasma 6 Theme Set Generator for Kompanion (Gemini + Google Search Grounding + Nano Banana 3 + KDE Store)."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import re
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SHARED_DIR = _REPO_ROOT / "shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))

from ai_lab.providers import (  # noqa: E402
    ProviderError,
    _gemini_generate_content,
    chat_complete,
    extract_json_block,
)

from .kameleon_tools import search_kameleon_store  # noqa: E402

DEFAULT_BLUEPRINT_MODEL = "gemini-helium"
DEFAULT_WALLPAPER_MODEL = "gemini-nano-banana-3"

SAFE_STORE_CATEGORIES: Tuple[str, ...] = (
    "plasma_style",
    "icons",
    "cursors",
    "color_schemes",
    "kvantum",
    "window_decorations",
    "sddm",
    "splash",
    "wallpapers",
    "global_themes",
)

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")
_SLUG_RE = re.compile(r"[^a-z0-9-]+")

_DEFAULT_DARK_PALETTE: Dict[str, str] = {
    "window_bg": "#1e2228",
    "window_fg": "#eff1f5",
    "view_bg": "#181b20",
    "view_fg": "#f5f7fa",
    "button_bg": "#2b313a",
    "button_fg": "#eff1f5",
    "accent": "#2d7d9a",
    "selection_fg": "#ffffff",
    "header_bg": "#252a32",
    "header_fg": "#eff1f5",
    "tooltip_bg": "#2b313a",
    "tooltip_fg": "#eff1f5",
    "complementary_bg": "#1a1d22",
    "complementary_fg": "#eff1f5",
}

_DEFAULT_LIGHT_PALETTE: Dict[str, str] = {
    "window_bg": "#eff1f4",
    "window_fg": "#1f2329",
    "view_bg": "#ffffff",
    "view_fg": "#1f2329",
    "button_bg": "#e4e7ec",
    "button_fg": "#1f2329",
    "accent": "#1d5a82",
    "selection_fg": "#ffffff",
    "header_bg": "#e6e9ee",
    "header_fg": "#1f2329",
    "tooltip_bg": "#f7f8fa",
    "tooltip_fg": "#1f2329",
    "complementary_bg": "#232830",
    "complementary_fg": "#eff1f5",
}


def _slugify(raw: str, fallback: str = "kompanion-theme") -> str:
    clean = _SLUG_RE.sub("-", (raw or "").strip().lower()).strip("-")
    return clean[:48] or fallback


def _normalize_hex(raw: Any, fallback: str) -> str:
    m = _HEX_RE.match(str(raw or "").strip())
    return f"#{m.group(1).lower()}" if m else fallback.lower()


def _hex_to_rgb(hx: str) -> Tuple[int, int, int]:
    s = hx.lstrip("#")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _relative_luminance(rgb: Tuple[int, int, int]) -> float:
    lin = []
    for ch in rgb:
        c = ch / 255.0
        lin.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = _relative_luminance(_hex_to_rgb(fg_hex))
    l2 = _relative_luminance(_hex_to_rgb(bg_hex))
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


def _blend_hex(c1: str, c2: str, t: float) -> str:
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    return _rgb_to_hex(
        (
            int(round(r1 + (r2 - r1) * t)),
            int(round(g1 + (g2 - g1) * t)),
            int(round(b1 + (b2 - b1) * t)),
        )
    )


def _ensure_readable_pair(fg_hex: str, bg_hex: str, min_ratio: float = 4.5) -> str:
    if _contrast_ratio(fg_hex, bg_hex) >= min_ratio:
        return fg_hex
    for cand in ("#f5f7fa", "#1a1d22", "#ffffff", "#000000"):
        if _contrast_ratio(cand, bg_hex) >= min_ratio:
            return cand
    return max(("#ffffff", "#000000"), key=lambda c: _contrast_ratio(c, bg_hex))


def _sanitize_palette(raw_palette: Any, is_dark: bool) -> Dict[str, str]:
    defaults = _DEFAULT_DARK_PALETTE if is_dark else _DEFAULT_LIGHT_PALETTE
    src = raw_palette if isinstance(raw_palette, dict) else {}
    pal = {k: _normalize_hex(src.get(k), v) for k, v in defaults.items()}
    pal["window_fg"] = _ensure_readable_pair(pal["window_fg"], pal["window_bg"])
    pal["view_fg"] = _ensure_readable_pair(pal["view_fg"], pal["view_bg"])
    pal["button_fg"] = _ensure_readable_pair(pal["button_fg"], pal["button_bg"])
    pal["selection_fg"] = _ensure_readable_pair(pal["selection_fg"], pal["accent"])
    pal["header_fg"] = _ensure_readable_pair(pal["header_fg"], pal["header_bg"])
    pal["tooltip_fg"] = _ensure_readable_pair(pal["tooltip_fg"], pal["tooltip_bg"])
    pal["complementary_fg"] = _ensure_readable_pair(
        pal["complementary_fg"], pal["complementary_bg"]
    )
    return pal


def _rgb_str(hx: str) -> str:
    r, g, b = _hex_to_rgb(hx)
    return f"{r},{g},{b}"


def build_plasma6_colors_text(blueprint: Dict[str, Any]) -> str:
    """Render a complete 7-group KDE Plasma 6 `.colors` scheme from a theme blueprint."""
    name = str(blueprint.get("theme_name") or "Kompanion Theme").strip()
    scheme_id = _slugify(blueprint.get("slug") or name).replace("-", "_")
    is_dark = bool(blueprint.get("is_dark", True))
    pal = _sanitize_palette(blueprint.get("palette"), is_dark)

    alt_shift = "#ffffff" if is_dark else "#000000"
    win_alt = _blend_hex(pal["window_bg"], alt_shift, 0.06)
    view_alt = _blend_hex(pal["view_bg"], alt_shift, 0.05)
    btn_alt = _blend_hex(pal["button_bg"], alt_shift, 0.07)
    sel_alt = _blend_hex(pal["accent"], "#000000", 0.14)
    tip_alt = _blend_hex(pal["tooltip_bg"], alt_shift, 0.06)
    cmp_alt = _blend_hex(pal["complementary_bg"], "#ffffff", 0.06)
    hdr_alt = _blend_hex(pal["header_bg"], alt_shift, 0.06)

    def _group_block(title: str, fg: str, bg: str, alt: str) -> List[str]:
        inactive = _blend_hex(fg, bg, 0.30)
        inactive = _ensure_readable_pair(inactive, bg, min_ratio=3.5)
        return [
            f"[Colors:{title}]",
            f"BackgroundAlternate={_rgb_str(alt)}",
            f"BackgroundNormal={_rgb_str(bg)}",
            f"ForegroundInactive={_rgb_str(inactive)}",
            f"ForegroundNormal={_rgb_str(fg)}",
            f"DecorationFocus={_rgb_str(pal['accent'])}",
            f"DecorationHover={_rgb_str(pal['accent'])}",
            "",
        ]

    lines: List[str] = [
        "[General]",
        f"ColorScheme={scheme_id}",
        f"Name={name}",
        "shadeSortColumn=true",
        "",
    ]
    lines.extend(_group_block("Window", pal["window_fg"], pal["window_bg"], win_alt))
    lines.extend(_group_block("View", pal["view_fg"], pal["view_bg"], view_alt))
    lines.extend(_group_block("Button", pal["button_fg"], pal["button_bg"], btn_alt))
    lines.extend(_group_block("Selection", pal["selection_fg"], pal["accent"], sel_alt))
    lines.extend(_group_block("Tooltip", pal["tooltip_fg"], pal["tooltip_bg"], tip_alt))
    lines.extend(
        _group_block("Complementary", pal["complementary_fg"], pal["complementary_bg"], cmp_alt)
    )
    lines.extend(_group_block("Header", pal["header_fg"], pal["header_bg"], hdr_alt))
    return "\n".join(lines).rstrip() + "\n"


def generate_theme_set_blueprint(
    prompt: str,
    api_key: str,
    *,
    model: str = DEFAULT_BLUEPRINT_MODEL,
    use_google_search: bool = True,
    live_state: str = "",
    chat_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Ask Gemini (with optional Google Search grounding) for a structured Plasma 6 theme set blueprint."""
    user_req = (prompt or "").strip()
    if not user_req:
        raise ValueError("Describe the theme aesthetic you want Kompanion to create.")

    system_prompt = (
        "You are a KDE Plasma 6 theme designer for Kameleon & Kompanion. "
        "When web search is available, look up real, modern KDE Plasma 6 themes/icons/styles that match the user's aesthetic. "
        "Return valid JSON ONLY (no markdown fences) with this exact schema:\n"
        "{\n"
        '  "theme_name": "Short Title",\n'
        '  "slug": "short-slug",\n'
        '  "vibe_summary": "1-2 sentence aesthetic summary",\n'
        '  "is_dark": true,\n'
        '  "palette": {\n'
        '    "window_bg": "#1e2228", "window_fg": "#eff1f5",\n'
        '    "view_bg": "#181b20", "view_fg": "#f5f7fa",\n'
        '    "button_bg": "#2b313a", "button_fg": "#eff1f5",\n'
        '    "accent": "#2d7d9a", "selection_fg": "#ffffff",\n'
        '    "header_bg": "#252a32", "header_fg": "#eff1f5",\n'
        '    "tooltip_bg": "#2b313a", "tooltip_fg": "#eff1f5",\n'
        '    "complementary_bg": "#1a1d22", "complementary_fg": "#eff1f5"\n'
        "  },\n"
        '  "wallpaper_prompt": "Rich 16:9 desktop wallpaper art direction for Nano Banana 3 (no text/watermarks)",\n'
        '  "icon_style_prompt": "Concise 2-3 sentence icon style recipe matching the palette",\n'
        '  "store_queries": [{"category": "plasma_style|icons|cursors|kvantum|window_decorations|sddm|splash|global_themes", "query": "short search keyword"}],\n'
        '  "kconfig_notes": ["Short Plasma 6 setup tip"]\n'
        "}\n"
        "Ensure high WCAG readability on every fg/bg pair."
    )
    user_prompt = f"Theme Request: {user_req}"
    if live_state.strip():
        user_prompt += f"\n\nCurrent Kameleon State:\n{live_state.strip()[:600]}"

    caller = chat_fn or chat_complete
    resp = caller(
        provider="gemini",
        api_key=api_key,
        model=model,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        temperature=0.4,
        max_tokens=4096,
        timeout=60,
        enable_google_search=use_google_search,
    )
    parsed = extract_json_block(resp.get("text") or "")
    if not isinstance(parsed, dict):
        raise ProviderError("Model did not return a JSON object for the theme blueprint.")

    theme_name = str(parsed.get("theme_name") or user_req[:40]).strip() or "Kompanion Theme"
    slug = _slugify(str(parsed.get("slug") or theme_name))
    is_dark = bool(parsed.get("is_dark", True))
    palette = _sanitize_palette(parsed.get("palette"), is_dark)

    raw_queries = parsed.get("store_queries") or []
    store_queries: List[Dict[str, str]] = []
    if isinstance(raw_queries, list):
        for q_item in raw_queries[:6]:
            if not isinstance(q_item, dict):
                continue
            cat = str(q_item.get("category") or "").strip().lower()
            query = str(q_item.get("query") or "").strip()
            if cat in SAFE_STORE_CATEGORIES and query:
                store_queries.append({"category": cat, "query": query[:60]})

    raw_notes = parsed.get("kconfig_notes") or []
    kconfig_notes = (
        [str(n).strip() for n in raw_notes if str(n).strip()][:6]
        if isinstance(raw_notes, list)
        else []
    )
    return {
        "theme_name": theme_name,
        "slug": slug,
        "vibe_summary": str(parsed.get("vibe_summary") or "").strip(),
        "is_dark": is_dark,
        "palette": palette,
        "wallpaper_prompt": str(parsed.get("wallpaper_prompt") or "").strip(),
        "icon_style_prompt": str(parsed.get("icon_style_prompt") or "").strip(),
        "store_queries": store_queries,
        "kconfig_notes": kconfig_notes,
        "grounding_sources": list(resp.get("grounding_sources") or []),
        "search_queries": list(resp.get("search_queries") or []),
        "model_used": str(resp.get("model") or model),
    }


def search_store_for_blueprint(
    blueprint: Dict[str, Any],
    *,
    limit_per_query: int = 4,
    runner: Optional[Callable[..., Any]] = None,
) -> List[Dict[str, Any]]:
    """Run safe `kameleon store search` queries suggested by a blueprint and deduplicate results."""
    queries = blueprint.get("store_queries") or []
    seen_ids: set[str] = set()
    items: List[Dict[str, Any]] = []
    for entry in queries[:4]:
        if not isinstance(entry, dict):
            continue
        cat = str(entry.get("category") or "").strip().lower()
        q = str(entry.get("query") or "").strip()
        if cat not in SAFE_STORE_CATEGORIES or not q:
            continue
        res = search_kameleon_store(cat, q, page_size=limit_per_query, runner=runner)
        if not res.get("ok"):
            continue
        for it in res.get("items") or []:
            cid = str(it.get("content_id") or "").strip()
            if not cid or cid in seen_ids:
                continue
            seen_ids.add(cid)
            items.append(it)
    return items


def generate_wallpaper_with_nano_banana(
    wallpaper_prompt: str,
    api_key: str,
    output_path: Path,
    *,
    model: str = DEFAULT_WALLPAPER_MODEL,
    aspect_ratio: str = "16:9",
    image_size: str = "2K",
    generate_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Generate a desktop wallpaper PNG using Nano Banana 3 and save it to `output_path`."""
    prompt_txt = (wallpaper_prompt or "").strip()
    if not prompt_txt:
        return {"ok": False, "path": "", "bytes": 0, "error": "Empty wallpaper prompt."}
    if not api_key and generate_fn is None:
        return {"ok": False, "path": "", "bytes": 0, "error": "Missing Gemini API key."}

    gen_call = generate_fn or _gemini_generate_content
    full_prompt = (
        f"{prompt_txt}\n\n"
        "High-detail desktop wallpaper art, crisp composition, balanced calm region for desktop icons, "
        "no text, no logos, no watermarks."
    )
    img_cfg: Dict[str, Any] = {"aspectRatio": aspect_ratio, "imageSize": image_size}
    extra_cfg: Dict[str, Any] = {"responseModalities": ["IMAGE"], "imageConfig": img_cfg}

    try:
        try:
            resp = gen_call(
                api_key=api_key,
                model=model,
                system_prompt="",
                parts=[{"text": full_prompt}],
                temperature=None,
                max_tokens=None,
                timeout=90,
                extra_generation_config=extra_cfg,
            )
        except ProviderError as exc:
            low = str(exc).lower()
            if "imageconfig" in low or "imagesize" in low or "aspectratio" in low:
                resp = gen_call(
                    api_key=api_key,
                    model=model,
                    system_prompt="",
                    parts=[{"text": full_prompt}],
                    temperature=None,
                    max_tokens=None,
                    timeout=90,
                    extra_generation_config={"responseModalities": ["IMAGE"]},
                )
            else:
                raise
    except Exception as exc:
        return {"ok": False, "path": "", "bytes": 0, "error": str(exc)}

    images = resp.get("images") or []
    if not images:
        return {
            "ok": False,
            "path": "",
            "bytes": 0,
            "error": "Nano Banana response did not contain image bytes.",
        }
    b64 = str(images[0].get("data") or "")
    try:
        raw = base64.b64decode(b64)
    except Exception as exc:
        return {"ok": False, "path": "", "bytes": 0, "error": f"Invalid base64 image: {exc}"}

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(raw)
    return {"ok": True, "path": str(out), "bytes": len(raw), "error": ""}


def materialize_theme_set_in_kameleon(
    blueprint: Dict[str, Any],
    *,
    wallpaper_path: Optional[Path] = None,
    store_items: Optional[List[Dict[str, Any]]] = None,
    data_home: Optional[Path] = None,
) -> Dict[str, Any]:
    """Write Plasma 6 `.colors` scheme and `blueprint.json` under Kameleon's local data directory."""
    base_data = Path(data_home) if data_home is not None else (Path.home() / ".local" / "share")
    slug = _slugify(str(blueprint.get("slug") or blueprint.get("theme_name") or "theme"))
    scheme_id = slug.replace("-", "_")

    colors_dir = base_data / "color-schemes"
    colors_dir.mkdir(parents=True, exist_ok=True)
    colors_path = colors_dir / f"{scheme_id}.colors"
    colors_path.write_text(build_plasma6_colors_text(blueprint), encoding="utf-8")

    bundle_dir = base_data / "kameleon" / "kompanion-themes" / slug
    bundle_dir.mkdir(parents=True, exist_ok=True)
    record = {
        **blueprint,
        "slug": slug,
        "scheme_id": scheme_id,
        "colors_path": str(colors_path),
        "wallpaper_path": str(wallpaper_path) if wallpaper_path else "",
        "store_items": list(store_items or []),
    }
    bp_path = bundle_dir / "blueprint.json"
    bp_path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "scheme_id": scheme_id,
        "colors_path": str(colors_path),
        "blueprint_path": str(bp_path),
        "wallpaper_path": str(wallpaper_path) if wallpaper_path else "",
    }
