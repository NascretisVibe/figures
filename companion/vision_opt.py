"""LLM Vision Optimizer: perceptual diff-gated tile cropper & 2-stage skim-then-zoom helper."""

from __future__ import annotations

import base64
import io
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image


def decode_b64_image(raw_b64: str) -> Image.Image:
    """Decode a base64-encoded PNG/JPEG/WebP string (with optional data URI prefix) to RGB Image."""
    s = str(raw_b64 or "").strip()
    if "," in s and s[:40].lower().startswith("data:image/"):
        s = s.split(",", 1)[1]
    raw = base64.b64decode(s)
    with Image.open(io.BytesIO(raw)) as im:
        return im.convert("RGB")


def encode_image_b64(img: Image.Image, fmt: str = "JPEG", quality: int = 80) -> str:
    """Encode a PIL Image to compact base64 string."""
    buf = io.BytesIO()
    fmt_u = str(fmt or "JPEG").upper()
    if fmt_u in ("JPG", "JPEG"):
        img.convert("RGB").save(buf, format="JPEG", quality=max(40, min(95, int(quality))), optimize=True)
    else:
        img.save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def compute_tile_diff_boxes(
    prev_img: Image.Image,
    curr_img: Image.Image,
    grid: Tuple[int, int] = (4, 4),
    diff_threshold: float = 10.0,
) -> Dict[str, Any]:
    """Compare two images across a coarse (cols, rows) tile grid and merge changed tiles into one tight bbox."""
    cols = max(1, min(16, int(grid[0])))
    rows = max(1, min(16, int(grid[1])))
    w, h = curr_img.size
    if prev_img.size != curr_img.size:
        prev_cmp = prev_img.convert("RGB").resize((w, h), Image.BILINEAR)
    else:
        prev_cmp = prev_img.convert("RGB")
    curr_cmp = curr_img.convert("RGB")

    # Fast downscaled comparison canvas so 4K captures diff in <3 ms
    cmp_w = min(w, max(cols * 32, 320))
    cmp_h = min(h, max(rows * 32, 180))
    a = np.asarray(prev_cmp.resize((cmp_w, cmp_h), Image.BILINEAR), dtype=np.float32)
    b = np.asarray(curr_cmp.resize((cmp_w, cmp_h), Image.BILINEAR), dtype=np.float32)
    diff = np.mean(np.abs(a - b), axis=-1)

    changed_tiles: List[Tuple[int, int]] = []
    min_c, min_r = cols, rows
    max_c, max_r = -1, -1
    thresh = max(1.0, float(diff_threshold))

    for r in range(rows):
        y0 = (r * cmp_h) // rows
        y1 = ((r + 1) * cmp_h) // rows
        for c in range(cols):
            x0 = (c * cmp_w) // cols
            x1 = ((c + 1) * cmp_w) // cols
            tile = diff[y0:max(y0 + 1, y1), x0:max(x0 + 1, x1)]
            mean_d = float(np.mean(tile)) if tile.size else 0.0
            if mean_d >= thresh:
                changed_tiles.append((c, r))
                min_c = min(min_c, c)
                min_r = min(min_r, r)
                max_c = max(max_c, c)
                max_r = max(max_r, r)

    total_tiles = cols * rows
    changed_ratio = len(changed_tiles) / float(total_tiles)
    if not changed_tiles:
        return {
            "changed_tiles": [],
            "total_tiles": total_tiles,
            "changed_ratio": 0.0,
            "merged_bbox_px": None,
            "merged_bbox_norm": None,
            "unchanged": True,
        }

    nx0 = min_c / float(cols)
    ny0 = min_r / float(rows)
    nx1 = (max_c + 1) / float(cols)
    ny1 = (max_r + 1) / float(rows)
    px0 = int(round(nx0 * w))
    py0 = int(round(ny0 * h))
    px1 = min(w, max(px0 + 1, int(round(nx1 * w))))
    py1 = min(h, max(py0 + 1, int(round(ny1 * h))))
    return {
        "changed_tiles": changed_tiles,
        "total_tiles": total_tiles,
        "changed_ratio": round(changed_ratio, 4),
        "merged_bbox_px": (px0, py0, px1, py1),
        "merged_bbox_norm": (round(nx0, 3), round(ny0, 3), round(nx1, 3), round(ny1, 3)),
        "unchanged": False,
    }


def build_skim_overview(
    img: Image.Image,
    max_dim: int = 640,
    quality: int = 78,
) -> Dict[str, Any]:
    """Build a compact Stage-1 skim overview keeping aspect ratio within max_dim."""
    rgb = img.convert("RGB")
    ow, oh = rgb.size
    cap = max(160, min(2048, int(max_dim or 640)))
    if max(ow, oh) > cap:
        scale = cap / float(max(ow, oh))
        nw = max(1, int(round(ow * scale)))
        nh = max(1, int(round(oh * scale)))
        skim = rgb.resize((nw, nh), Image.LANCZOS)
    else:
        skim = rgb
        nw, nh = ow, oh
    b64 = encode_image_b64(skim, fmt="JPEG", quality=quality)
    return {
        "b64": b64,
        "width": nw,
        "height": nh,
        "orig_width": ow,
        "orig_height": oh,
        "mime_type": "image/jpeg",
    }


def crop_zoom_region(
    img: Image.Image,
    norm_box: Tuple[float, float, float, float],
    max_dim: int = 1024,
    pad_pct: float = 0.04,
    quality: int = 88,
) -> Dict[str, Any]:
    """Extract a crisp Stage-2 high-res zoom crop from normalized (x0, y0, x1, y1) coordinates."""
    rgb = img.convert("RGB")
    ow, oh = rgb.size
    x0, y0, x1, y1 = [float(v) for v in norm_box]
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    pad = max(0.0, min(0.25, float(pad_pct or 0.0)))
    nx0 = max(0.0, min(0.98, x0 - pad))
    ny0 = max(0.0, min(0.98, y0 - pad))
    nx1 = max(nx0 + 0.02, min(1.0, x1 + pad))
    ny1 = max(ny0 + 0.02, min(1.0, y1 + pad))

    px0 = int(round(nx0 * ow))
    py0 = int(round(ny0 * oh))
    px1 = min(ow, max(px0 + 16, int(round(nx1 * ow))))
    py1 = min(oh, max(py0 + 16, int(round(ny1 * oh))))
    crop = rgb.crop((px0, py0, px1, py1))
    cw, ch = crop.size
    cap = max(256, min(2048, int(max_dim or 1024)))
    if max(cw, ch) > cap:
        scale = cap / float(max(cw, ch))
        crop = crop.resize((max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))), Image.LANCZOS)
        cw, ch = crop.size
    b64 = encode_image_b64(crop, fmt="JPEG", quality=quality)
    return {
        "b64": b64,
        "width": cw,
        "height": ch,
        "orig_width": ow,
        "orig_height": oh,
        "bbox_px": (px0, py0, px1, py1),
        "bbox_norm": (round(nx0, 3), round(ny0, 3), round(nx1, 3), round(ny1, 3)),
        "mime_type": "image/jpeg",
    }


class VisionOptimizerSession:
    """Stateful per-app vision optimizer supporting diff-gated crops and 2-stage skim->zoom."""

    def __init__(self) -> None:
        self._last_frames: Dict[str, Image.Image] = {}
        self._last_zooms: Dict[str, Dict[str, Any]] = {}

    def has_frame(self, app_id: str) -> bool:
        return str(app_id or "gimp").strip().lower() in self._last_frames

    def clear(self, app_id: Optional[str] = None) -> None:
        if app_id is None:
            self._last_frames.clear()
            self._last_zooms.clear()
        else:
            key = str(app_id or "gimp").strip().lower()
            self._last_frames.pop(key, None)
            self._last_zooms.pop(key, None)

    def optimize_snapshot(
        self,
        app_id: str,
        raw_b64: str,
        *,
        force_full: bool = False,
        grid: Tuple[int, int] = (4, 4),
        diff_threshold: float = 10.0,
        skim_max_dim: int = 640,
    ) -> Dict[str, Any]:
        """Optimize a raw base64 capture into a diff-crop or compact skim overview (or pass raw if force_full)."""
        key = str(app_id or "gimp").strip().lower()
        curr_img = decode_b64_image(raw_b64)
        ow, oh = curr_img.size
        prev_img = self._last_frames.get(key)
        self._last_frames[key] = curr_img

        if force_full:
            return {
                "ok": True,
                "mode_used": "raw",
                "snapshot_b64": raw_b64,
                "orig_size": (ow, oh),
                "sent_size": (ow, oh),
                "summary_note": (
                    f"[VisionOpt: raw full-res {ow}x{oh}; call zoom_vision_region(x0,y0,x1,y1) for a crisp close-up]"
                ),
            }

        if prev_img is not None and prev_img.size == curr_img.size:
            diff = compute_tile_diff_boxes(prev_img, curr_img, grid=grid, diff_threshold=diff_threshold)
            ratio = float(diff["changed_ratio"])
            if 0.005 <= ratio <= 0.45 and diff["merged_bbox_norm"] is not None:
                crop = crop_zoom_region(curr_img, diff["merged_bbox_norm"], max_dim=1024, pad_pct=0.04, quality=86)
                cnt = len(diff["changed_tiles"])
                tot = int(diff["total_tiles"])
                bn = diff["merged_bbox_norm"]
                return {
                    "ok": True,
                    "mode_used": "diff_crop",
                    "snapshot_b64": crop["b64"],
                    "orig_size": (ow, oh),
                    "sent_size": (crop["width"], crop["height"]),
                    "changed_ratio": ratio,
                    "bbox_norm": bn,
                    "summary_note": (
                        f"[VisionOpt: diff-crop {cnt}/{tot} tiles ({round(ratio * 100, 1)}% changed) "
                        f"at norm box {bn} from {ow}x{oh}; call zoom_vision_region(x0,y0,x1,y1) for another region]"
                    ),
                }
            if ratio < 0.005:
                skim = build_skim_overview(curr_img, max_dim=skim_max_dim, quality=72)
                return {
                    "ok": True,
                    "mode_used": "unchanged_skim",
                    "snapshot_b64": skim["b64"],
                    "orig_size": (ow, oh),
                    "sent_size": (skim["width"], skim["height"]),
                    "changed_ratio": ratio,
                    "summary_note": (
                        f"[VisionOpt: screen nearly unchanged (<0.5% diff), sent {skim['width']}x{skim['height']} skim "
                        f"of {ow}x{oh}; call zoom_vision_region(x0,y0,x1,y1) to inspect fine text/UI]"
                    ),
                }

        skim = build_skim_overview(curr_img, max_dim=skim_max_dim, quality=78)
        return {
            "ok": True,
            "mode_used": "skim_overview",
            "snapshot_b64": skim["b64"],
            "orig_size": (ow, oh),
            "sent_size": (skim["width"], skim["height"]),
            "summary_note": (
                f"[VisionOpt: Stage-1 {skim['width']}x{skim['height']} skim of {ow}x{oh}; "
                f"call zoom_vision_region(x0,y0,x1,y1) for a crisp high-res crop]"
            ),
        }

    def zoom_last(
        self,
        app_id: str,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        max_dim: int = 1024,
    ) -> Dict[str, Any]:
        """Return a Stage-2 crisp crop from the cached full-resolution frame for ``app_id``."""
        key = str(app_id or "gimp").strip().lower()
        img = self._last_frames.get(key)
        if img is None:
            return {
                "ok": False,
                "error": f"No cached screenshot frame for '{key}'. Take a peek or attach a screenshot first.",
            }
        crop = crop_zoom_region(img, (x0, y0, x1, y1), max_dim=max_dim, pad_pct=0.02, quality=90)
        self._last_zooms[key] = crop
        return {
            "ok": True,
            "app_id": key,
            "width": crop["width"],
            "height": crop["height"],
            "orig_width": crop["orig_width"],
            "orig_height": crop["orig_height"],
            "bbox_px": crop["bbox_px"],
            "bbox_norm": crop["bbox_norm"],
            "b64": crop["b64"],
            "summary": (
                f"Zoomed {key} frame ({crop['orig_width']}x{crop['orig_height']}) -> "
                f"region {crop['bbox_norm']} ({crop['width']}x{crop['height']} px)."
            ),
        }

    def get_last_zoom(self, app_id: str) -> Optional[Dict[str, Any]]:
        return self._last_zooms.get(str(app_id or "gimp").strip().lower())


_DEFAULT_VISION_SESSION = VisionOptimizerSession()


def get_default_vision_session() -> VisionOptimizerSession:
    """Return the process-wide default VisionOptimizerSession."""
    return _DEFAULT_VISION_SESSION
