#!/usr/bin/env python3
"""Build an original exact-cut SVG paper-craft puppet prototype in assets/pepako_puppet/paper_craft/.

Features:
- Thick die-cut white cardstock margins + subtle warm drop-cut shading.
- Brass brad pins, pull-tab slot guide on torso, and wire control rods (via wasu_physics).
- Mechanical sliding eye_shutter (blinks/squints by sliding a strip — zero sprite swap!).
- Mechanical sliding mouth_slider (opens/closes by sliding a paper jaw plate).
- Instant 0-frame snappy hand swaps via snap_files (open / closed / point).
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "assets" / "pepako_puppet" / "paper_craft"
SVG_DIR = OUT_DIR / "rig_parts_svg"
PARTS_DIR = OUT_DIR / "rig_parts"

MASTER = 512
PAPER = "#FFFDF8"
PAPER_EDGE = "#E6DCC9"
INK = "#342721"
FUR = "#FAF6EE"
DRESS = "#73C0E8"
DRESS_TRIM = "#4D97C2"
SKIN = "#FFEBE0"
EYE = "#255B9E"
EYE_HI = "#9CE0FF"
BLUSH = "#F9A6B8"
SHOE = "#503B33"
STATES = ("idle", "blink", "talk", "thinking", "happy", "sleepy", "alert")

JOINTS: Dict[str, Tuple[float, float]] = {
    "feet": (256.0, 476.0),
    "waist": (256.0, 344.0),
    "neck": (256.0, 256.0),
    "shoulder_l": (208.0, 286.0),
    "shoulder_r": (304.0, 286.0),
    "tail": (302.0, 342.0),
    "eyes": (256.0, 190.0),
    "mouth": (256.0, 224.0),
}


def _svg(inner: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {MASTER} {MASTER}" '
        f'width="{MASTER}" height="{MASTER}">\n{inner}\n</svg>\n'
    )


def _cut(d: str, fill: str, outer: float = 20.0, stroke: float = 5.5) -> str:
    return (
        f'<path d="{d}" fill="none" stroke="{PAPER_EDGE}" stroke-width="{outer + 3.0}" stroke-linejoin="round" stroke-linecap="round"/>\n'
        f'<path d="{d}" fill="none" stroke="{PAPER}" stroke-width="{outer}" stroke-linejoin="round" stroke-linecap="round"/>\n'
        f'<path d="{d}" fill="{fill}" stroke="{INK}" stroke-width="{stroke}" stroke-linejoin="round" stroke-linecap="round"/>\n'
    )


def _legs_svg() -> str:
    stand = "M 176 476 L 336 476 L 326 456 L 186 456 Z"
    leg_l = "M 222 338 L 248 338 L 244 456 L 210 456 Z"
    leg_r = "M 264 338 L 290 338 L 302 456 L 268 456 Z"
    return _svg(
        _cut(stand, PAPER_EDGE, outer=14, stroke=4)
        + _cut(leg_l, SKIN, outer=16, stroke=4.5)
        + _cut(leg_r, SKIN, outer=16, stroke=4.5)
        + f'<rect x="206" y="438" width="42" height="24" rx="10" fill="{SHOE}" stroke="{INK}" stroke-width="4.5"/>'
        + f'<rect x="264" y="438" width="42" height="24" rx="10" fill="{SHOE}" stroke="{INK}" stroke-width="4.5"/>'
    )


def _torso_svg() -> str:
    dress = "M 206 266 L 306 266 L 332 362 L 180 362 Z"
    slot = "M 252 292 L 260 292 L 260 352 L 252 352 Z"
    return _svg(
        _cut(dress, DRESS, outer=20, stroke=5.5)
        + f'<path d="M 192 340 L 320 340" stroke="{DRESS_TRIM}" stroke-width="7" stroke-linecap="round"/>'
        + f'<path d="{slot}" fill="{INK}" opacity="0.22"/>'
        + f'<circle cx="256" cy="272" r="6" fill="#D5A64A" stroke="{INK}" stroke-width="2.5"/>'
    )


def _head_svg() -> str:
    head = "M 164 176 C 164 106 348 106 348 176 C 348 242 308 264 256 264 C 204 264 164 242 164 176 Z"
    ear_l = "M 176 138 L 154 76 L 210 112 Z"
    ear_r = "M 336 138 L 358 76 L 302 112 Z"
    inner = (
        _cut(ear_l, FUR, outer=18, stroke=5)
        + _cut(ear_r, FUR, outer=18, stroke=5)
        + _cut(head, SKIN, outer=20, stroke=5.5)
        # Hair crown cutout framing forehead
        + f'<path d="M 166 168 C 176 106 336 106 346 168 C 322 146 286 140 256 156 C 224 140 190 146 166 168 Z" fill="{FUR}" stroke="{INK}" stroke-width="5" stroke-linejoin="round"/>'
        # Open static eyes underneath the sliding eye_shutter strip
        + f'<ellipse cx="216" cy="190" rx="14" ry="18" fill="{EYE}" stroke="{INK}" stroke-width="4"/>'
        + f'<ellipse cx="296" cy="190" rx="14" ry="18" fill="{EYE}" stroke="{INK}" stroke-width="4"/>'
        + f'<circle cx="220" cy="182" r="5" fill="{EYE_HI}"/>'
        + f'<circle cx="300" cy="182" r="5" fill="{EYE_HI}"/>'
        + f'<ellipse cx="192" cy="212" rx="14" ry="8" fill="{BLUSH}" opacity="0.6"/>'
        + f'<ellipse cx="320" cy="212" rx="14" ry="8" fill="{BLUSH}" opacity="0.6"/>'
        # Dark recessed mouth cavity revealed as mouth_slider drops
        + f'<ellipse cx="256" cy="226" rx="16" ry="11" fill="#7D3040" stroke="{INK}" stroke-width="3.5"/>'
    )
    return _svg(inner)


def _eye_shutter_svg() -> str:
    # Paper eyelid strip perched just above the eye sockets; slides down to close eyes with zero sprite swap
    return _svg(
        f'<rect x="194" y="152" width="44" height="32" rx="10" fill="{SKIN}" stroke="{INK}" stroke-width="3" opacity="0.96"/>'
        f'<path d="M 200 176 Q 216 182 232 176" fill="none" stroke="{INK}" stroke-width="4.5" stroke-linecap="round"/>'
        f'<rect x="274" y="152" width="44" height="32" rx="10" fill="{SKIN}" stroke="{INK}" stroke-width="3" opacity="0.96"/>'
        f'<path d="M 280 176 Q 296 182 312 176" fill="none" stroke="{INK}" stroke-width="4.5" stroke-linecap="round"/>'
    )


def _mouth_slider_svg() -> str:
    # Sliding cardstock chin/lip tab resting over the recessed mouth slot
    return _svg(
        f'<rect x="234" y="213" width="44" height="22" rx="10" fill="{SKIN}" stroke="{INK}" stroke-width="2.5"/>'
        f'<path d="M 243 221 Q 256 227 269 221" fill="none" stroke="{INK}" stroke-width="4" stroke-linecap="round"/>'
    )


def _tail_svg() -> str:
    d = "M 294 342 C 330 308 386 290 422 292 C 424 328 382 368 308 362 Z"
    return _svg(_cut(d, FUR, outer=18, stroke=5))


def _arm_svg(side: str, hand_pose: str) -> str:
    sgn = -1.0 if side == "l" else 1.0
    sx = 208.0 if side == "l" else 304.0
    ex = sx + sgn * 48.0
    ey = 338.0
    sleeve = f"M {sx - 12:.1f} 280 L {sx + 12:.1f} 280 L {ex + 12:.1f} {ey:.1f} L {ex - 12:.1f} {ey:.1f} Z"
    if hand_pose == "open":
        hand = f'<circle cx="{ex:.1f}" cy="{ey + 12:.1f}" r="18" fill="{SKIN}" stroke="{INK}" stroke-width="4.5"/>'
        hand += f'<path d="M {ex - 10:.1f} {ey + 2:.1f} L {ex - 18:.1f} {ey - 8:.1f} M {ex + 10:.1f} {ey + 2:.1f} L {ex + 18:.1f} {ey - 8:.1f}" stroke="{INK}" stroke-width="4" stroke-linecap="round"/>'
    elif hand_pose == "point":
        hand = f'<circle cx="{ex:.1f}" cy="{ey + 10:.1f}" r="15" fill="{SKIN}" stroke="{INK}" stroke-width="4.5"/>'
        hand += f'<rect x="{ex - 5:.1f}" y="{ey - 20:.1f}" width="10" height="24" rx="5" fill="{SKIN}" stroke="{INK}" stroke-width="4"/>'
    else:
        hand = f'<circle cx="{ex:.1f}" cy="{ey + 10:.1f}" r="14" fill="{SKIN}" stroke="{INK}" stroke-width="4.5"/>'
    return _svg(_cut(sleeve, DRESS, outer=16, stroke=4.5) + hand)


def _rasterize(svg_path: Path, png_path: Path) -> None:
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        subprocess.run([rsvg, "-w", str(MASTER), "-h", str(MASTER), str(svg_path), "-o", str(png_path)], check=True)
        return
    ink = shutil.which("inkscape")
    if ink:
        subprocess.run([ink, str(svg_path), "--export-type=png", f"--export-filename={png_path}", f"-w", str(MASTER), f"-h", str(MASTER)], check=True)
        return
    raise RuntimeError("Need rsvg-convert or inkscape to rasterize paper_craft SVG parts.")


def _crop(full_png: Path, out_png: Path, pivot_master: Tuple[float, float], fixed_bbox=None) -> Dict:
    im = Image.open(full_png).convert("RGBA")
    arr = np.asarray(im, dtype=np.uint8)
    if fixed_bbox is None:
        ys, xs = np.where(arr[..., 3] > 6)
        pad = 4
        bbox = (
            max(0, int(xs.min()) - pad),
            max(0, int(ys.min()) - pad),
            min(MASTER, int(xs.max()) + 1 + pad),
            min(MASTER, int(ys.max()) + 1 + pad),
        )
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
    }


def _norm_in_parent(pt_master: Tuple[float, float], parent_bbox) -> List[float]:
    px0, py0, px1, py1 = parent_bbox
    return [
        round((pt_master[0] - px0) / float(max(1, px1 - px0)), 4),
        round((pt_master[1] - py0) / float(max(1, py1 - py0)), 4),
    ]


def build_paper_craft_puppet() -> Dict:
    SVG_DIR.mkdir(parents=True, exist_ok=True)
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir = OUT_DIR / "_tmp_full"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        specs = {
            "legs": _legs_svg(),
            "torso": _torso_svg(),
            "head": _head_svg(),
            "eye_shutter": _eye_shutter_svg(),
            "mouth_slider": _mouth_slider_svg(),
            "tail": _tail_svg(),
        }
        for side in ("l", "r"):
            for pose in ("closed", "open", "point"):
                specs[f"arm_{side}_{pose}"] = _arm_svg(side, pose)

        full_pngs: Dict[str, Path] = {}
        for name, svg_txt in specs.items():
            sp = SVG_DIR / f"{name}.svg"
            sp.write_text(svg_txt, encoding="utf-8")
            fp = tmp_dir / f"{name}.png"
            _rasterize(sp, fp)
            full_pngs[name] = fp

        meta = {
            "legs": _crop(full_pngs["legs"], PARTS_DIR / "legs.png", JOINTS["feet"]),
            "torso": _crop(full_pngs["torso"], PARTS_DIR / "torso.png", JOINTS["waist"]),
            "head": _crop(full_pngs["head"], PARTS_DIR / "head.png", JOINTS["neck"]),
            "eye_shutter": _crop(full_pngs["eye_shutter"], PARTS_DIR / "eye_shutter.png", JOINTS["eyes"]),
            "mouth_slider": _crop(full_pngs["mouth_slider"], PARTS_DIR / "mouth_slider.png", JOINTS["mouth"]),
            "tail": _crop(full_pngs["tail"], PARTS_DIR / "tail.png", JOINTS["tail"]),
        }
        for side in ("l", "r"):
            bx0, by0, bx1, by1 = MASTER, MASTER, 0, 0
            for pose in ("closed", "open", "point"):
                arr = np.asarray(Image.open(full_pngs[f"arm_{side}_{pose}"]).convert("RGBA"))
                ys, xs = np.where(arr[..., 3] > 6)
                bx0 = min(bx0, max(0, int(xs.min()) - 4))
                by0 = min(by0, max(0, int(ys.min()) - 4))
                bx1 = max(bx1, min(MASTER, int(xs.max()) + 5))
                by1 = max(by1, min(MASTER, int(ys.max()) + 5))
            union_box = (bx0, by0, bx1, by1)
            for pose in ("closed", "open", "point"):
                m = _crop(
                    full_pngs[f"arm_{side}_{pose}"],
                    PARTS_DIR / f"arm_{side}_{pose}.png",
                    JOINTS[f"shoulder_{side}"],
                    fixed_bbox=union_box,
                )
                if pose == "closed":
                    meta[f"arm_{side}"] = m

        # Flat fallback PNGs for every state so style picker previews cleanly
        base_layers = ("tail", "arm_l_closed", "arm_r_closed", "legs", "torso", "head")
        for st in STATES:
            comp = Image.new("RGBA", (MASTER, MASTER), (0, 0, 0, 0))
            for nm in base_layers:
                comp = Image.alpha_composite(comp, Image.open(full_pngs[nm]).convert("RGBA"))
            if st == "blink" or st == "sleepy":
                lid = Image.open(full_pngs["eye_shutter"]).convert("RGBA")
                shifted = Image.new("RGBA", (MASTER, MASTER), (0, 0, 0, 0))
                shifted.alpha_composite(lid, dest=(0, 22 if st == "blink" else 14))
                comp = Image.alpha_composite(comp, shifted)
            if st != "talk" and st != "happy":
                comp = Image.alpha_composite(comp, Image.open(full_pngs["mouth_slider"]).convert("RGBA"))
            comp.save(OUT_DIR / f"{st}.png", format="PNG")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    rig_doc = {
        "name": "Kami Exact-Cut Paper-Craft Prototype",
        "joint_pin": "brass_brad",
        "canvas_size": [MASTER, MASTER],
        "parts": [
            {
                "id": "tail",
                "file": "rig_parts/tail.png",
                "parent": "torso",
                "pivot": meta["tail"]["pivot"],
                "attach": _norm_in_parent(JOINTS["tail"], meta["torso"]["bbox"]),
                "z": -10,
                "motion": "tail_wag",
                "amp": 0.16,
                "phase": 1.0,
                "joint_pin": "brass_brad",
                "base_w": meta["tail"]["size"][0],
                "base_h": meta["tail"]["size"][1],
            },
            {
                "id": "arm_l",
                "file": "rig_parts/arm_l_closed.png",
                "snap_files": {
                    "closed": "rig_parts/arm_l_closed.png",
                    "open": "rig_parts/arm_l_open.png",
                    "point": "rig_parts/arm_l_point.png",
                },
                "parent": "torso",
                "pivot": meta["arm_l"]["pivot"],
                "attach": _norm_in_parent(JOINTS["shoulder_l"], meta["torso"]["bbox"]),
                "z": -2,
                "motion": "arm_wave",
                "amp": 0.18,
                "phase": -1.0,
                "joint_pin": "brass_brad",
                "base_w": meta["arm_l"]["size"][0],
                "base_h": meta["arm_l"]["size"][1],
            },
            {
                "id": "arm_r",
                "file": "rig_parts/arm_r_closed.png",
                "snap_files": {
                    "closed": "rig_parts/arm_r_closed.png",
                    "open": "rig_parts/arm_r_open.png",
                    "point": "rig_parts/arm_r_point.png",
                },
                "parent": "torso",
                "pivot": meta["arm_r"]["pivot"],
                "attach": _norm_in_parent(JOINTS["shoulder_r"], meta["torso"]["bbox"]),
                "z": 6,
                "motion": "arm_wave",
                "amp": 0.18,
                "phase": 1.0,
                "joint_pin": "brass_brad",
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
                "amp": 0.08,
                "joint_pin": "paper_tab",
                "base_w": meta["torso"]["size"][0],
                "base_h": meta["torso"]["size"][1],
            },
            {
                "id": "head",
                "file": "rig_parts/head.png",
                "parent": "torso",
                "pivot": meta["head"]["pivot"],
                "attach": _norm_in_parent(JOINTS["neck"], meta["torso"]["bbox"]),
                "z": 10,
                "motion": "head_bob",
                "amp": 0.10,
                "joint_pin": "brass_brad",
                "base_w": meta["head"]["size"][0],
                "base_h": meta["head"]["size"][1],
            },
            {
                "id": "eye_shutter",
                "file": "rig_parts/eye_shutter.png",
                "parent": "head",
                "pivot": meta["eye_shutter"]["pivot"],
                "attach": _norm_in_parent(JOINTS["eyes"], meta["head"]["bbox"]),
                "z": 12,
                "motion": "eye_shutter",
                "joint_pin": "none",
                "base_w": meta["eye_shutter"]["size"][0],
                "base_h": meta["eye_shutter"]["size"][1],
            },
            {
                "id": "mouth_slider",
                "file": "rig_parts/mouth_slider.png",
                "parent": "head",
                "pivot": meta["mouth_slider"]["pivot"],
                "attach": _norm_in_parent(JOINTS["mouth"], meta["head"]["bbox"]),
                "z": 12,
                "motion": "mouth_slider",
                "joint_pin": "none",
                "base_w": meta["mouth_slider"]["size"][0],
                "base_h": meta["mouth_slider"]["size"][1],
            },
        ],
    }

    char_doc = {
        "name": "Kami (Paper-Craft Cutout)",
        "sprite_engine": "wasu_physics",
        "display_size": [220, 220],
        "states": {st: f"{st}.png" for st in STATES},
    }
    (OUT_DIR / "rig.json").write_text(json.dumps(rig_doc, indent=2) + "\n", encoding="utf-8")
    (OUT_DIR / "character.json").write_text(json.dumps(char_doc, indent=2) + "\n", encoding="utf-8")
    return {"out_dir": str(OUT_DIR), "parts": len(rig_doc["parts"]), "states": len(STATES)}


if __name__ == "__main__":
    res = build_paper_craft_puppet()
    print(f"Built Paper-Craft SVG Puppet at {res['out_dir']} ({res['parts']} parts, {res['states']} states)")
