#!/usr/bin/env python3
"""Generate an authentic 9-part 2.5D PEPAKO / Wasu-Art SVG paper puppet pack in assets/pepako_puppet/."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "assets" / "pepako_puppet"
SVG_DIR = OUT_DIR / "rig_parts_svg"
PARTS_DIR = OUT_DIR / "rig_parts"

MASTER = 512
INK = "#3D2B24"
PAPER = "#FFFFFF"
FUR = "#FCFBF7"
FUR_SHADE = "#EAE4D8"
EAR_PINK = "#F6B8C8"
DRESS = "#7CC6EC"
DRESS_CHECK = "#A4DBF6"
DRESS_DARK = "#58A6D2"
SHOE = "#4E3A33"
SKIN = "#FFEBE0"
SKIN_SHADE = "#F8D1BE"
BLUSH = "#FFA8BA"
EYE_DARK = "#1E4B85"
EYE_MID = "#3C88E0"
EYE_LIGHT = "#9DE1FF"
HAIR = "#F7F9FC"
HAIR_SHADE = "#DCE6F2"
CLIP_MAIN = "#FF90B3"
CLIP_SHINE = "#FFD4E2"

# Shared master (512x512) joint coordinates for exact mathematical alignment
JOINTS: Dict[str, Tuple[float, float]] = {
    "feet_anchor": (256.0, 476.0),
    "waist": (256.0, 344.0),       # torso attaches to legs slot here
    "neck": (256.0, 258.0),        # head pivots on torso neck here
    "shoulder_l": (212.0, 286.0),  # viewer-left arm pivot
    "shoulder_r": (300.0, 286.0),  # viewer-right arm pivot
    "tail_base": (302.0, 342.0),   # fluffy tail tucked behind right hip
    "ear_l": (176.0, 128.0),       # viewer-left floppy ear pivot
    "ear_r": (336.0, 128.0),       # viewer-right floppy ear pivot
    "face_center": (256.0, 200.0), # floating 2.5D face features pivot over head base
}

STATES = ("idle", "blink", "talk", "thinking", "happy", "sleepy", "alert")


def _svg_wrap(inner: str, defs: str = "") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {MASTER} {MASTER}" '
        f'width="{MASTER}" height="{MASTER}">\n'
        f"{defs}\n"
        f"{inner}\n"
        "</svg>\n"
    )


def _sticker_path(d: str, fill: str, border_w: float = 18.0, ink_w: float = 6.0) -> str:
    return (
        f'<path d="{d}" fill="none" stroke="{PAPER}" stroke-width="{border_w}" '
        'stroke-linejoin="round" stroke-linecap="round"/>\n'
        f'<path d="{d}" fill="{fill}" stroke="{INK}" stroke-width="{ink_w}" '
        'stroke-linejoin="round" stroke-linecap="round"/>\n'
    )


def _legs_svg() -> str:
    # Planted boots + white lace socks + thighs connected as a stationary paper stand
    d_leg_l = "M 218 332 L 248 332 L 244 454 C 244 468 232 474 214 474 C 194 474 188 462 194 446 C 198 434 210 426 212 414 Z"
    d_leg_r = "M 264 332 L 294 332 L 300 414 C 302 426 314 434 318 446 C 324 462 318 474 298 474 C 280 474 268 468 268 454 Z"
    d_hip = "M 214 328 L 298 328 L 296 364 L 216 364 Z"
    body = (
        # Outer white sticker border across whole stand first so boots join seamlessly
        f'<g fill="none" stroke="{PAPER}" stroke-width="18" stroke-linejoin="round" stroke-linecap="round">'
        f'<path d="{d_hip}"/><path d="{d_leg_l}"/><path d="{d_leg_r}"/></g>\n'
        f'<path d="{d_hip}" fill="{SKIN}" stroke="{INK}" stroke-width="5" stroke-linejoin="round"/>\n'
        f'<path d="{d_leg_l}" fill="{SKIN}" stroke="{INK}" stroke-width="5.5" stroke-linejoin="round"/>\n'
        f'<path d="{d_leg_r}" fill="{SKIN}" stroke="{INK}" stroke-width="5.5" stroke-linejoin="round"/>\n'
        # Socks
        f'<path d="M 210 388 Q 228 396 246 388 L 244 452 L 204 452 Z" fill="{FUR}" stroke="{INK}" stroke-width="4.5" stroke-linejoin="round"/>\n'
        f'<path d="M 266 388 Q 284 396 302 388 L 308 452 L 268 452 Z" fill="{FUR}" stroke="{INK}" stroke-width="4.5" stroke-linejoin="round"/>\n'
        # Lace trim stripes on socks
        f'<path d="M 209 398 Q 227 404 245 398" fill="none" stroke="{DRESS}" stroke-width="4" stroke-linecap="round"/>\n'
        f'<path d="M 267 398 Q 285 404 303 398" fill="none" stroke="{DRESS}" stroke-width="4" stroke-linecap="round"/>\n'
        # Mary-Jane shoes
        f'<path d="M 192 448 C 192 436 246 436 246 452 C 246 468 232 474 214 474 C 196 474 190 462 192 448 Z" fill="{SHOE}" stroke="{INK}" stroke-width="5"/>\n'
        f'<path d="M 266 452 C 266 436 320 436 320 448 C 322 462 316 474 298 474 C 280 474 266 468 266 452 Z" fill="{SHOE}" stroke="{INK}" stroke-width="5"/>\n'
        f'<circle cx="216" cy="451" r="4" fill="{PAPER}"/>\n'
        f'<circle cx="296" cy="451" r="4" fill="{PAPER}"/>\n'
        # Soft shoe sheen
        f'<ellipse cx="205" cy="456" rx="5" ry="2.5" fill="#7D6257" opacity="0.7"/>\n'
        f'<ellipse cx="307" cy="456" rx="5" ry="2.5" fill="#7D6257" opacity="0.7"/>\n'
    )
    return _svg_wrap(body)


def _tail_svg() -> str:
    # Fluffy curved tail extending right/up from rounded pivot base (302, 342)
    d = (
        "M 294 342 "
        "C 296 318 328 312 346 316 "
        "C 368 320 392 304 406 284 "
        "C 418 266 430 272 428 292 "
        "C 426 318 408 352 374 366 "
        "C 340 380 292 366 294 342 Z"
    )
    inner = (
        _sticker_path(d, FUR, border_w=18, ink_w=6)
        + f'<path d="M 390 296 C 406 280 422 278 424 292 C 424 306 410 326 392 332 C 398 318 398 308 390 296 Z" fill="{DRESS_CHECK}"/>\n'
        + f'<path d="M 304 344 C 322 356 352 360 380 348" fill="none" stroke="{FUR_SHADE}" stroke-width="5" stroke-linecap="round" opacity="0.9"/>\n'
    )
    return _svg_wrap(inner)


def _arm_svg(side: str) -> str:
    # Rounded shoulder pivot tucked behind dress so rotations stay seamless
    if side == "l":
        d = (
            "M 222 280 C 216 268 198 268 188 282 "
            "C 172 304 152 324 134 334 "
            "C 122 342 124 358 138 360 "
            "C 150 362 158 352 162 344 "
            "C 178 336 202 318 220 298 Z"
        )
        cuff = '<path d="M 150 330 L 166 344" stroke="#7CC6EC" stroke-width="8" stroke-linecap="round"/>\n'
        sleeve = '<path d="M 218 286 C 204 274 188 278 178 294 C 190 302 204 304 216 296 Z" fill="#FFFFFF" stroke="#3D2B24" stroke-width="4.5"/>\n'
    else:
        d = (
            "M 290 280 C 296 268 314 268 324 282 "
            "C 340 304 360 324 378 334 "
            "C 390 342 388 358 374 360 "
            "C 362 362 354 352 350 344 "
            "C 334 336 310 318 292 298 Z"
        )
        cuff = '<path d="M 362 330 L 346 344" stroke="#7CC6EC" stroke-width="8" stroke-linecap="round"/>\n'
        sleeve = '<path d="M 294 286 C 308 274 324 278 334 294 C 322 302 308 304 296 296 Z" fill="#FFFFFF" stroke="#3D2B24" stroke-width="4.5"/>\n'
    return _svg_wrap(_sticker_path(d, SKIN, border_w=17, ink_w=5.5) + sleeve + cuff)


def _torso_svg() -> str:
    # Pastel blue gingham dress with rounded neck stub + white Peter Pan collar
    defs = (
        '<defs>'
        '<pattern id="gingham" width="22" height="22" patternUnits="userSpaceOnUse">'
        f'<rect width="22" height="22" fill="{DRESS}"/>'
        f'<rect width="11" height="22" fill="{DRESS_CHECK}" opacity="0.65"/>'
        f'<rect width="22" height="11" fill="{DRESS_CHECK}" opacity="0.65"/>'
        '</pattern>'
        '<clipPath id="dressClip">'
        '<path d="M 220 264 L 292 264 L 328 386 Q 256 410 184 386 Z"/>'
        '</clipPath>'
        '</defs>'
    )
    d_dress = "M 220 264 Q 256 236 292 264 L 330 388 Q 256 412 182 388 Z"
    inner = (
        f'<path d="{d_dress}" fill="none" stroke="{PAPER}" stroke-width="19" stroke-linejoin="round"/>\n'
        f'<path d="{d_dress}" fill="url(#gingham)" stroke="{INK}" stroke-width="6" stroke-linejoin="round"/>\n'
        # Soft waist shadow & skirt pleat lines
        f'<g clip-path="url(#dressClip)">'
        f'<path d="M 230 318 L 214 398" stroke="{DRESS_DARK}" stroke-width="3.5" opacity="0.45"/>'
        f'<path d="M 256 320 L 256 404" stroke="{DRESS_DARK}" stroke-width="3.5" opacity="0.45"/>'
        f'<path d="M 282 318 L 298 398" stroke="{DRESS_DARK}" stroke-width="3.5" opacity="0.45"/>'
        # White apron bow ribbon at waist
        f'<path d="M 192 312 Q 256 328 320 312" fill="none" stroke="{PAPER}" stroke-width="10" opacity="0.88"/>'
        f'<path d="M 192 312 Q 256 328 320 312" fill="none" stroke="{INK}" stroke-width="3.2" opacity="0.65"/>'
        '</g>\n'
        # White Peter Pan collar
        f'<path d="M 222 266 C 218 286 240 296 256 280 C 272 296 294 286 290 266 Q 256 252 222 266 Z" fill="{PAPER}" stroke="{INK}" stroke-width="4.5" stroke-linejoin="round"/>\n'
        # Tiny pink heart button + lower pearl button
        f'<circle cx="256" cy="296" r="5" fill="{CLIP_MAIN}" stroke="{INK}" stroke-width="2.5"/>\n'
        f'<circle cx="256" cy="316" r="4.5" fill="{PAPER}" stroke="{INK}" stroke-width="2.5"/>\n'
    )
    return _svg_wrap(inner, defs=defs)


def _ear_svg(side: str) -> str:
    # Tall expressive white/cream bunny-cat ear with soft pink inner triangle
    if side == "l":
        d_outer = "M 184 146 C 148 134 114 96 122 50 C 126 28 148 26 168 48 C 190 72 206 112 204 142 Z"
        d_inner = "M 176 130 C 150 118 134 88 138 60 C 140 48 152 48 162 60 C 176 78 188 106 186 126 Z"
    else:
        d_outer = "M 328 146 C 364 134 398 96 390 50 C 386 28 364 26 344 48 C 322 72 306 112 308 142 Z"
        d_inner = "M 336 130 C 362 118 378 88 374 60 C 372 48 360 48 350 60 C 336 78 324 106 326 126 Z"
    inner = (
        _sticker_path(d_outer, FUR, border_w=18, ink_w=6)
        + f'<path d="{d_inner}" fill="{EAR_PINK}" stroke="{INK}" stroke-width="3.5" stroke-linejoin="round"/>\n'
    )
    return _svg_wrap(inner)


def _eyes_svg(expr: str) -> str:
    parts = []
    if expr in ("blink", "happy"):
        for cx in (208, 304):
            if expr == "happy":
                d = f"M {cx - 24} 194 Q {cx} 166 {cx + 24} 194"
            else:
                d = f"M {cx - 24} 192 Q {cx} 206 {cx + 24} 192"
            parts.append(f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="7.5" stroke-linecap="round"/>')
    elif expr == "sleepy":
        for cx in (208, 304):
            parts.append(f'<ellipse cx="{cx}" cy="196" rx="22" ry="13" fill="{EYE_DARK}" stroke="{INK}" stroke-width="4.5"/>')
            parts.append(f'<ellipse cx="{cx}" cy="200" rx="16" ry="7" fill="{EYE_LIGHT}" opacity="0.85"/>')
            parts.append(f'<path d="M {cx - 28} 190 Q {cx} 182 {cx + 28} 190" fill="none" stroke="{INK}" stroke-width="7" stroke-linecap="round"/>')
    else:
        ry = 31 if expr == "alert" else 27
        pup_dx = 6 if expr == "thinking" else 0
        pup_dy = -5 if expr == "thinking" else 0
        for cx in (208, 304):
            parts.append(
                f'<ellipse cx="{cx}" cy="188" rx="24" ry="{ry}" fill="{EYE_DARK}" stroke="{INK}" stroke-width="5"/>'
            )
            parts.append(
                f'<ellipse cx="{cx + pup_dx}" cy="{190 + pup_dy}" rx="17" ry="{ry - 8}" fill="{EYE_MID}"/>'
            )
            parts.append(
                f'<ellipse cx="{cx + pup_dx}" cy="{200 + pup_dy}" rx="12" ry="8" fill="{EYE_LIGHT}" opacity="0.9"/>'
            )
            parts.append(f'<circle cx="{cx - 8 + pup_dx}" cy="{174 + pup_dy}" r="7.5" fill="{PAPER}"/>')
            parts.append(f'<circle cx="{cx + 9 + pup_dx}" cy="{198 + pup_dy}" r="3.5" fill="{PAPER}" opacity="0.9"/>')
            if expr == "alert":
                parts.append(f'<path d="M {cx - 20} 152 Q {cx} 142 {cx + 20} 152" fill="none" stroke="{INK}" stroke-width="5" stroke-linecap="round"/>')
            elif expr == "thinking":
                by = 152 if cx == 208 else 146
                parts.append(f'<path d="M {cx - 18} {by} Q {cx} {by - 4} {cx + 18} {by + 2}" fill="none" stroke="{INK}" stroke-width="4.5" stroke-linecap="round"/>')
    return "\n".join(parts)


def _mouth_svg(expr: str) -> str:
    if expr in ("talk", "happy"):
        return (
            f'<path d="M 241 224 Q 256 218 271 224 Q 268 248 256 248 Q 244 248 241 224 Z" '
            f'fill="#B84B5F" stroke="{INK}" stroke-width="4" stroke-linejoin="round"/>\n'
            f'<ellipse cx="256" cy="240" rx="9" ry="5.5" fill="#FF9EB0"/>'
        )
    if expr == "alert":
        return f'<ellipse cx="256" cy="232" rx="9" ry="11" fill="#B84B5F" stroke="{INK}" stroke-width="4"/>'
    if expr == "thinking":
        return f'<path d="M 246 230 Q 256 226 266 231" fill="none" stroke="{INK}" stroke-width="4.5" stroke-linecap="round"/>'
    if expr == "sleepy":
        return f'<ellipse cx="256" cy="231" rx="6.5" ry="5" fill="#F299AA" stroke="{INK}" stroke-width="3.5"/>'
    return f'<path d="M 242 226 Q 249 235 256 226 Q 263 235 270 226" fill="none" stroke="{INK}" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>'


def _head_base_svg() -> str:
    # Fluffy white bob hair + round chibi cheeks + bangs + heart hairclip (NO eyes/mouth/blush)
    d_hair_back = (
        "M 148 168 C 142 106 190 66 256 66 C 322 66 370 106 364 168 "
        "C 368 208 358 242 342 252 C 330 232 320 228 310 248 "
        "C 292 260 220 260 202 248 C 192 228 182 232 170 252 "
        "C 154 242 144 208 148 168 Z"
    )
    d_face = (
        "M 164 176 C 164 128 204 102 256 102 C 308 102 348 128 348 176 "
        "C 348 228 308 260 256 260 C 204 260 164 228 164 176 Z"
    )
    d_bangs = (
        "M 154 164 C 154 104 200 68 256 68 C 312 68 358 104 358 164 "
        "C 342 142 326 138 314 156 C 298 134 278 134 264 162 "
        "C 250 138 232 136 218 158 C 200 136 174 142 154 164 Z"
    )
    inner = (
        f'<g fill="none" stroke="{PAPER}" stroke-width="20" stroke-linejoin="round" stroke-linecap="round">'
        f'<path d="{d_hair_back}"/><path d="{d_face}"/></g>\n'
        f'<path d="{d_hair_back}" fill="{HAIR}" stroke="{INK}" stroke-width="6" stroke-linejoin="round"/>\n'
        f'<path d="{d_face}" fill="{SKIN}" stroke="{INK}" stroke-width="5.5" stroke-linejoin="round"/>\n'
        f'<path d="{d_bangs}" fill="{HAIR}" stroke="{INK}" stroke-width="5.5" stroke-linejoin="round"/>\n'
        f'<path d="M 192 106 Q 256 82 318 106" fill="none" stroke="{HAIR_SHADE}" stroke-width="10" stroke-linecap="round" opacity="0.6"/>\n'
        f'<g transform="translate(324 134) rotate(14)">'
        f'<path d="M 0 12 C -18 -2 -14 -20 0 -8 C 14 -20 18 -2 0 12 Z" fill="{CLIP_MAIN}" stroke="{INK}" stroke-width="3.5" stroke-linejoin="round"/>'
        f'<circle cx="-5" cy="-6" r="3" fill="{CLIP_SHINE}"/>'
        '</g>\n'
    )
    return _svg_wrap(inner)


def _face_features_svg(expr: str) -> str:
    # Transparent foreground layer: blush, nose, eyes, mouth, and expression accents for 2.5D parallax
    accent = ""
    if expr == "thinking":
        accent = (
            f'<g fill="{CLIP_MAIN}" stroke="{INK}" stroke-width="3">'
            '<circle cx="414" cy="96" r="6"/><circle cx="434" cy="74" r="10"/></g>'
        )
    elif expr == "alert":
        accent = (
            f'<path d="M 418 56 L 422 92" stroke="#FF5E6C" stroke-width="9" stroke-linecap="round"/>'
            f'<circle cx="424" cy="108" r="5" fill="#FF5E6C"/>'
        )
    elif expr == "happy":
        accent = (
            '<path d="M 418 82 L 422 70 L 426 82 L 438 86 L 426 90 L 422 102 L 418 90 L 406 86 Z" '
            f'fill="#FFE169" stroke="{INK}" stroke-width="2.5"/>'
        )
    inner = (
        f'<ellipse cx="182" cy="218" rx="18" ry="10" fill="{BLUSH}" opacity="0.62"/>\n'
        f'<ellipse cx="330" cy="218" rx="18" ry="10" fill="{BLUSH}" opacity="0.62"/>\n'
        f'<circle cx="256" cy="212" r="3.2" fill="{INK}" opacity="0.55"/>\n'
        f'{_eyes_svg(expr)}\n'
        f'{_mouth_svg(expr)}\n'
        f'{accent}\n'
    )
    return _svg_wrap(inner)


def _rasterize_svg(svg_path: Path, png_path: Path) -> None:
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        subprocess.run(
            [rsvg, "-w", str(MASTER), "-h", str(MASTER), str(svg_path), "-o", str(png_path)],
            check=True,
        )
        return
    raise RuntimeError("rsvg-convert is required to rasterize PEPAKO SVG parts.")


def _crop_part(
    full_png: Path,
    out_png: Path,
    pivot_master: Tuple[float, float],
    attach_master: Tuple[float, float] | None,
    fixed_bbox: Tuple[int, int, int, int] | None = None,
) -> Dict:
    im = Image.open(full_png).convert("RGBA")
    arr = np.asarray(im, dtype=np.uint8)
    if fixed_bbox is None:
        ys, xs = np.where(arr[..., 3] > 6)
        pad = 4
        x0 = max(0, int(xs.min()) - pad)
        y0 = max(0, int(ys.min()) - pad)
        x1 = min(MASTER, int(xs.max()) + 1 + pad)
        y1 = min(MASTER, int(ys.max()) + 1 + pad)
        bbox = (x0, y0, x1, y1)
    else:
        bbox = fixed_bbox
    x0, y0, x1, y1 = bbox
    crop = im.crop(bbox)
    crop.save(out_png, format="PNG")
    w, h = crop.size
    return {
        "bbox": bbox,
        "size": (w, h),
        "pivot": [
            round((pivot_master[0] - x0) / float(max(1, w)), 4),
            round((pivot_master[1] - y0) / float(max(1, h)), 4),
        ],
        "attach_master": attach_master,
    }


def _norm_in_parent(pt_master: Tuple[float, float], parent_bbox: Tuple[int, int, int, int]) -> List[float]:
    px0, py0, px1, py1 = parent_bbox
    pw = max(1, px1 - px0)
    ph = max(1, py1 - py0)
    return [
        round((pt_master[0] - px0) / float(pw), 4),
        round((pt_master[1] - py0) / float(ph), 4),
    ]


def build_pepako_puppet() -> Dict:
    SVG_DIR.mkdir(parents=True, exist_ok=True)
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir = OUT_DIR / "_tmp_full"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        svg_specs = {
            "legs": _legs_svg(),
            "tail": _tail_svg(),
            "arm_l": _arm_svg("l"),
            "arm_r": _arm_svg("r"),
            "torso": _torso_svg(),
            "ear_l": _ear_svg("l"),
            "ear_r": _ear_svg("r"),
            "head_base": _head_base_svg(),
        }
        for st in STATES:
            svg_specs[f"face_{st}"] = _face_features_svg(st)

        full_pngs: Dict[str, Path] = {}
        for name, content in svg_specs.items():
            sp = SVG_DIR / f"{name}.svg"
            sp.write_text(content, encoding="utf-8")
            fp = tmp_dir / f"{name}.png"
            _rasterize_svg(sp, fp)
            full_pngs[name] = fp

        # Shared union bbox across all 7 face overlays so expression swaps never shift pivot!
        fx0, fy0, fx1, fy1 = MASTER, MASTER, 0, 0
        for st in STATES:
            arr = np.asarray(Image.open(full_pngs[f"face_{st}"]).convert("RGBA"), dtype=np.uint8)
            ys, xs = np.where(arr[..., 3] > 6)
            fx0 = min(fx0, max(0, int(xs.min()) - 4))
            fy0 = min(fy0, max(0, int(ys.min()) - 4))
            fx1 = max(fx1, min(MASTER, int(xs.max()) + 5))
            fy1 = max(fy1, min(MASTER, int(ys.max()) + 5))
        face_bbox = (fx0, fy0, fx1, fy1)

        meta = {
            "legs": _crop_part(full_pngs["legs"], PARTS_DIR / "legs.png", JOINTS["feet_anchor"], None),
            "tail": _crop_part(full_pngs["tail"], PARTS_DIR / "tail.png", JOINTS["tail_base"], JOINTS["tail_base"]),
            "arm_l": _crop_part(full_pngs["arm_l"], PARTS_DIR / "arm_l.png", JOINTS["shoulder_l"], JOINTS["shoulder_l"]),
            "arm_r": _crop_part(full_pngs["arm_r"], PARTS_DIR / "arm_r.png", JOINTS["shoulder_r"], JOINTS["shoulder_r"]),
            "torso": _crop_part(full_pngs["torso"], PARTS_DIR / "torso.png", JOINTS["waist"], JOINTS["waist"]),
            "ear_l": _crop_part(full_pngs["ear_l"], PARTS_DIR / "ear_l.png", JOINTS["ear_l"], JOINTS["ear_l"]),
            "ear_r": _crop_part(full_pngs["ear_r"], PARTS_DIR / "ear_r.png", JOINTS["ear_r"], JOINTS["ear_r"]),
            "head": _crop_part(full_pngs["head_base"], PARTS_DIR / "head_base.png", JOINTS["neck"], JOINTS["neck"]),
        }
        face_state_files = {}
        for st in STATES:
            out_f = PARTS_DIR / f"face_{st}.png"
            fm = _crop_part(
                full_pngs[f"face_{st}"],
                out_f,
                JOINTS["face_center"],
                JOINTS["face_center"],
                fixed_bbox=face_bbox,
            )
            face_state_files[st] = f"rig_parts/face_{st}.png"
            if st == "idle":
                meta["face_features"] = fm

        # Composite full 512x512 fallback state sprites in exact z-order
        z_order_static = ("tail", "arm_l", "arm_r", "legs", "torso", "ear_l", "ear_r", "head_base")
        for st in STATES:
            comp = Image.new("RGBA", (MASTER, MASTER), (0, 0, 0, 0))
            for pname in z_order_static:
                layer = Image.open(full_pngs[pname]).convert("RGBA")
                comp = Image.alpha_composite(comp, layer)
            f_layer = Image.open(full_pngs[f"face_{st}"]).convert("RGBA")
            comp = Image.alpha_composite(comp, f_layer)
            comp.save(OUT_DIR / f"{st}.png", format="PNG")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    rig_doc = {
        "name": "Kami 2.5D Paper-Doll Rig",
        "joint_pin": "none",
        "canvas_size": [MASTER, MASTER],
        "parts": [
            {
                "id": "tail",
                "file": "rig_parts/tail.png",
                "parent": "torso",
                "pivot": meta["tail"]["pivot"],
                "attach": _norm_in_parent(JOINTS["tail_base"], meta["torso"]["bbox"]),
                "z": -10,
                "motion": "tail_wag",
                "amp": 0.16,
                "freq": 2.4,
                "phase": 1.0,
                "stiffness": 22.0,
                "damping": 3.4,
                "mass": 0.45,
                "gravity": 13.0,
                "depth": -0.90,
                "parallax_px": 14.0,
                "paper_shadow": True,
                "joint_pin": "none",
                "base_w": meta["tail"]["size"][0],
                "base_h": meta["tail"]["size"][1],
            },
            {
                "id": "arm_l",
                "file": "rig_parts/arm_l.png",
                "parent": "torso",
                "pivot": meta["arm_l"]["pivot"],
                "attach": _norm_in_parent(JOINTS["shoulder_l"], meta["torso"]["bbox"]),
                "z": -4,
                "motion": "arm_wave",
                "amp": 0.18,
                "freq": 2.2,
                "phase": 1.0,
                "stiffness": 30.0,
                "damping": 4.4,
                "mass": 0.55,
                "gravity": 11.0,
                "depth": -0.18,
                "parallax_px": 12.0,
                "paper_shadow": True,
                "joint_pin": "none",
                "base_w": meta["arm_l"]["size"][0],
                "base_h": meta["arm_l"]["size"][1],
            },
            {
                "id": "arm_r",
                "file": "rig_parts/arm_r.png",
                "parent": "torso",
                "pivot": meta["arm_r"]["pivot"],
                "attach": _norm_in_parent(JOINTS["shoulder_r"], meta["torso"]["bbox"]),
                "z": -4,
                "motion": "arm_wave",
                "amp": 0.18,
                "freq": 2.2,
                "phase": -1.0,
                "stiffness": 30.0,
                "damping": 4.4,
                "mass": 0.55,
                "gravity": 11.0,
                "depth": -0.18,
                "parallax_px": 12.0,
                "paper_shadow": True,
                "joint_pin": "none",
                "base_w": meta["arm_r"]["size"][0],
                "base_h": meta["arm_r"]["size"][1],
            },
            {
                "id": "legs",
                "file": "rig_parts/legs.png",
                "parent": None,
                "pivot": meta["legs"]["pivot"],
                "attach": [0.5, 1.0],
                "z": 0,
                "motion": "stand",
                "amp": 0.0,
                "freq": 1.0,
                "phase": 0.0,
                "stiffness": 160.0,
                "damping": 20.0,
                "mass": 2.2,
                "gravity": 9.8,
                "max_angle": 0.06,
                "depth": 0.0,
                "parallax_px": 10.0,
                "paper_shadow": True,
                "joint_pin": "none",
                "base_w": meta["legs"]["size"][0],
                "base_h": meta["legs"]["size"][1],
            },
            {
                "id": "torso",
                "file": "rig_parts/torso.png",
                "parent": "legs",
                "pivot": meta["torso"]["pivot"],
                "attach": _norm_in_parent(JOINTS["waist"], meta["legs"]["bbox"]),
                "z": 2,
                "motion": "torso_slide",
                "amp": 0.03,
                "freq": 2.1,
                "phase": 0.0,
                "stiffness": 65.0,
                "damping": 8.5,
                "mass": 1.4,
                "gravity": 9.8,
                "depth": 0.05,
                "parallax_px": 10.0,
                "paper_shadow": True,
                "joint_pin": "none",
                "base_w": meta["torso"]["size"][0],
                "base_h": meta["torso"]["size"][1],
            },
            {
                "id": "ear_l",
                "file": "rig_parts/ear_l.png",
                "parent": "head",
                "pivot": meta["ear_l"]["pivot"],
                "attach": _norm_in_parent(JOINTS["ear_l"], meta["head"]["bbox"]),
                "z": 6,
                "motion": "pendulum",
                "amp": 0.14,
                "freq": 2.5,
                "phase": 1.0,
                "stiffness": 34.0,
                "damping": 4.0,
                "mass": 0.4,
                "gravity": 7.5,
                "depth": -0.30,
                "parallax_px": 14.0,
                "paper_shadow": True,
                "joint_pin": "none",
                "base_w": meta["ear_l"]["size"][0],
                "base_h": meta["ear_l"]["size"][1],
            },
            {
                "id": "ear_r",
                "file": "rig_parts/ear_r.png",
                "parent": "head",
                "pivot": meta["ear_r"]["pivot"],
                "attach": _norm_in_parent(JOINTS["ear_r"], meta["head"]["bbox"]),
                "z": 6,
                "motion": "pendulum",
                "amp": 0.14,
                "freq": 2.5,
                "phase": -1.0,
                "stiffness": 34.0,
                "damping": 4.0,
                "mass": 0.4,
                "gravity": 7.5,
                "depth": -0.30,
                "parallax_px": 14.0,
                "paper_shadow": True,
                "joint_pin": "none",
                "base_w": meta["ear_r"]["size"][0],
                "base_h": meta["ear_r"]["size"][1],
            },
            {
                "id": "head",
                "file": "rig_parts/head_base.png",
                "parent": "torso",
                "pivot": meta["head"]["pivot"],
                "attach": _norm_in_parent(JOINTS["neck"], meta["torso"]["bbox"]),
                "z": 10,
                "motion": "head_bob",
                "amp": 0.08,
                "freq": 2.4,
                "phase": 0.0,
                "stiffness": 44.0,
                "damping": 5.5,
                "mass": 0.85,
                "gravity": 9.8,
                "depth": 0.35,
                "parallax_px": 10.0,
                "paper_shadow": True,
                "joint_pin": "none",
                "base_w": meta["head"]["size"][0],
                "base_h": meta["head"]["size"][1],
            },
            {
                "id": "face_features",
                "file": "rig_parts/face_idle.png",
                "state_files": face_state_files,
                "parent": "head",
                "pivot": meta["face_features"]["pivot"],
                "attach": _norm_in_parent(JOINTS["face_center"], meta["head"]["bbox"]),
                "z": 12,
                "motion": "face_parallax",
                "amp": 0.02,
                "freq": 2.0,
                "phase": 0.0,
                "stiffness": 95.0,
                "damping": 14.0,
                "mass": 0.35,
                "gravity": 1.5,
                "max_angle": 0.12,
                "depth": 1.15,
                "parallax_px": 14.0,
                "paper_shadow": False,
                "joint_pin": "none",
                "base_w": meta["face_features"]["size"][0],
                "base_h": meta["face_features"]["size"][1],
            },
        ],
    }

    char_doc = {
        "name": "Kami",
        "sprite_engine": "puppet_25d",
        "display_size": [220, 220],
        "states": {st: f"{st}.png" for st in STATES},
        "pose_shifted_moods": ["thinking", "happy", "sleepy", "alert"],
    }
    (OUT_DIR / "rig.json").write_text(json.dumps(rig_doc, indent=2) + "\n", encoding="utf-8")
    (OUT_DIR / "character.json").write_text(json.dumps(char_doc, indent=2) + "\n", encoding="utf-8")
    return {"out_dir": str(OUT_DIR), "parts": len(rig_doc["parts"]), "states": len(STATES)}


if __name__ == "__main__":
    res = build_pepako_puppet()
    print(f"Built Pepako SVG Puppet at {res['out_dir']} ({res['parts']} parts, {res['states']} states)")
