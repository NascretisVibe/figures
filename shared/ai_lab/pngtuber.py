"""Reusable character-folder PNGTuber state machine, sprite generator, and GTK3 canvas."""

import json
import math
from pathlib import Path
import random

from PIL import Image, ImageDraw

VALID_MOODS = ("idle", "thinking", "happy", "sleepy", "asleep", "alert")
ALL_SPRITE_STATES = ("idle", "blink", "talk", "thinking", "happy", "sleepy", "asleep", "alert")

SPRITE_FX_CATALOG = {
    "none": "None (Original)",
    "hue_cycle": "Rainbow Hue Shift",
    "pastel_shift": "Pastel Chroma Drift",
    "cyber_scanlines": "CRT Scanlines",
    "hologram": "Hologram Flicker",
    "glitch_rgb": "RGB Chromatic Glitch",
    "vapor_duotone": "Vaporwave Duotone",
    "bayer_dither": "Ordered Bayer Dither (DMG / 1-Bit)",
    "halftone_dots": "Comic Halftone Dots",
    "crt_phosphor": "CRT Aperture Grille + Bloom",
    "pen_sketch": "Loose Pen & Ink Sketch",
    "posterize_dither": "Posterize + Pixel Dither",
    "datamosh_glitch": "Datamosh / Frame-Gen Smear",
}

STAGE_FRAMES = {
    "none": "None (Floating)",
    "desk": "Workdesk Ledge",
    "line": "Minimal Horizon Line",
    "portal": "Portal Window",
}

DISPLAY_MODES = {
    "auto": "Auto (Sprites / Placeholder)",
    "placeholder": "Placeholder + Hat/Mask",
    "spriteless": "Spriteless (Chat + Mini-App)",
}

ACCESSORY_CATALOG = {
    "": "None",
    "headphones": "Studio Headphones",
    "hardhat": "Builder Hardhat",
    "wizard_hat": "Dev Wizard Hat",
    "visor": "Cyber Visor",
    "palette_beret": "Artist Beret",
    "stopwatch": "TAS Stopwatch Band",
    "clapperboard": "Editor Clapper Pin",
    "code_glasses": "IDE Code Glasses",
    "fox_mask": "Kitsune Paper Mask",
}

MOTION_STYLES = {
    "smooth": "Smooth Spring",
    "paper_doll": "Paper-Doll Cutout (Brass Brads)",
    "mechanical": "Mechanical Cutout (Clockwork Gears)",
    "wasu_puppet": "Wasu-Art Paper Puppet (Linkage)",
    "wasu_physics": "Wasu-Art Physics Paper Doll (Pull-Tab & Stops)",
    "souptoys_physics": "Souptoys Spring-Gravity Toy",
    "puppet_25d": "2.5D Parallax & Multi-Pose Physics",
    "pose_puppet": "Pose Puppet (Animation-Driven Moods)",
    "oscilloscope_crt": "Oscilloscope CRT (Live Waveform)",
    "mesh_3d": "3D Mesh Renderer (.glb / .obj)",
    "still": "No Motion (Classic Still Frame)",
    "flipbook_cel": "Flipbook Cel Loop (Multi-Frame)",
    "comic_squash": "Comic Anticipation & Follow-Through",
    "verlet_ribbon": "Verlet Ribbon / Scarf Physics",
}

VALID_JOINT_PINS = ("none", "brass_brad", "clockwork_gear", "paper_tab")
VALID_RIG_MOTIONS = (
    "stand",
    "torso_slide",
    "breathe",
    "head_bob",
    "arm_wave",
    "tail_wag",
    "jaw_flap",
    "pendulum",
    "gear_spin",
    "face_parallax",
    "eye_shutter",
    "mouth_slider",
)


def apply_furniture_style_pil(rgba_im: Image.Image, style_id: str) -> Image.Image:
    """Apply a live art-direction filter to a room furniture RGBA image (pure Pillow/NumPy)."""
    import numpy as np

    im = rgba_im.convert("RGBA")
    st = str(style_id or "clean").strip().lower()
    if st in ("", "clean", "none", "auto"):
        return im

    arr = np.array(im, dtype=np.float32)
    h, w, _ = arr.shape
    rgb = arr[:, :, :3]
    alpha = arr[:, :, 3]
    opaque = alpha > 24.0

    def _sobel_edge(gray: "np.ndarray") -> "np.ndarray":
        gx = np.zeros_like(gray)
        gy = np.zeros_like(gray)
        gx[:, 1:-1] = gray[:, 2:] - gray[:, :-2]
        gy[1:-1, :] = gray[2:, :] - gray[:-2, :]
        return np.hypot(gx, gy)

    if st == "sticker_cutout":
        pad = 4
        pw, ph = w + pad * 2, h + pad * 2
        padded = np.zeros((ph, pw, 4), dtype=np.uint8)
        padded[pad : pad + h, pad : pad + w] = np.clip(arr, 0, 255).astype(np.uint8)
        base_mask = padded[:, :, 3] > 24
        dil = base_mask.copy()
        for dy in range(-3, 4):
            for dx in range(-3, 4):
                if dx * dx + dy * dy <= 10:
                    shifted = np.zeros_like(base_mask)
                    sy0 = max(0, dy)
                    sy1 = ph + min(0, dy)
                    sx0 = max(0, dx)
                    sx1 = pw + min(0, dx)
                    ty0 = max(0, -dy)
                    ty1 = ph + min(0, -dy)
                    tx0 = max(0, -dx)
                    tx1 = pw + min(0, -dx)
                    shifted[sy0:sy1, sx0:sx1] = base_mask[ty0:ty1, tx0:tx1]
                    dil |= shifted
        out = np.zeros((ph, pw, 4), dtype=np.uint8)
        # Subtle warm drop shadow offset down-right
        shadow = np.zeros_like(dil)
        shadow[2:, 2:] = dil[:-2, :-2]
        out[shadow] = (20, 20, 28, 72)
        # Warm-white die-cut sticker rim
        out[dil] = (250, 249, 244, 246)
        # Composite original prop on top
        src_a = padded[:, :, 3:4].astype(np.float32) / 255.0
        dst_a = out[:, :, 3:4].astype(np.float32) / 255.0
        out_a = src_a + dst_a * (1.0 - src_a)
        safe_a = np.where(out_a > 1e-4, out_a, 1.0)
        out_rgb = (padded[:, :, :3].astype(np.float32) * src_a + out[:, :, :3].astype(np.float32) * dst_a * (1.0 - src_a)) / safe_a
        out[:, :, :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
        out[:, :, 3] = np.clip(out_a[:, :, 0] * 255.0, 0, 255).astype(np.uint8)
        return Image.fromarray(out, mode="RGBA")

    if st == "pen_ink":
        gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
        edge = np.clip(_sobel_edge(gray) / 55.0, 0.0, 1.0)
        # Warm cream wash with muted marker accents
        muted = 0.42 * rgb + 0.58 * gray[:, :, None]
        paper = np.array([248.0, 242.0, 226.0], dtype=np.float32)
        washed = 0.58 * muted + 0.42 * paper[None, None, :]
        ink = np.array([34.0, 30.0, 36.0], dtype=np.float32)
        out_rgb = washed * (1.0 - edge[:, :, None] * 0.85) + ink[None, None, :] * (edge[:, :, None] * 0.85)
        res = np.dstack([np.clip(out_rgb, 0, 255), np.clip(alpha, 0, 255)]).astype(np.uint8)
        return Image.fromarray(res, mode="RGBA")

    if st == "pixel_dither":
        target_h = max(16, min(44, h))
        target_w = max(16, int(round(w * (target_h / float(max(h, 1))))))
        small = im.resize((target_w, target_h), Image.Resampling.BILINEAR)
        sarr = np.array(small, dtype=np.float32)
        bayer = (
            np.array(
                [
                    [0, 8, 2, 10],
                    [12, 4, 14, 6],
                    [3, 11, 1, 9],
                    [15, 7, 13, 5],
                ],
                dtype=np.float32,
            )
            / 16.0
            - 0.5
        )
        tile_y = (target_h + 3) // 4
        tile_x = (target_w + 3) // 4
        bmat = np.tile(bayer, (tile_y, tile_x))[:target_h, :target_w, None]
        levels = 5.0
        q_rgb = np.clip(np.round((sarr[:, :, :3] / 255.0 + bmat * 0.14) * levels) / levels, 0.0, 1.0) * 255.0
        q_a = np.where(sarr[:, :, 3] > 96.0, 255.0, 0.0)
        pix_im = Image.fromarray(np.dstack([q_rgb, q_a]).astype(np.uint8), mode="RGBA")
        return pix_im.resize((w, h), Image.Resampling.NEAREST)

    if st == "cel_flat":
        gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
        edge = np.clip(_sobel_edge(gray) / 62.0, 0.0, 1.0)
        flat = np.round(rgb / 64.0) * 64.0
        ink_rgb = np.array([28.0, 24.0, 34.0], dtype=np.float32)
        out_rgb = np.where((edge > 0.42)[:, :, None], ink_rgb[None, None, :], flat)
        # Crisp dark silhouette rim inside alpha edge
        inner_edge = np.zeros_like(opaque)
        inner_edge[1:-1, 1:-1] = opaque[1:-1, 1:-1] & (
            ~opaque[:-2, 1:-1] | ~opaque[2:, 1:-1] | ~opaque[1:-1, :-2] | ~opaque[1:-1, 2:]
        )
        out_rgb = np.where(inner_edge[:, :, None], ink_rgb[None, None, :], out_rgb)
        res = np.dstack([np.clip(out_rgb, 0, 255), np.clip(alpha, 0, 255)]).astype(np.uint8)
        return Image.fromarray(res, mode="RGBA")

    if st == "blueprint":
        gray = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]) / 255.0
        edge = np.clip(_sobel_edge(gray * 255.0) / 48.0, 0.0, 1.0)
        navy = np.array([18.0, 52.0, 108.0], dtype=np.float32)
        cyan = np.array([118.0, 214.0, 255.0], dtype=np.float32)
        white = np.array([238.0, 250.0, 255.0], dtype=np.float32)
        base = navy[None, None, :] * (1.0 - gray[:, :, None] * 0.45) + cyan[None, None, :] * (gray[:, :, None] * 0.45)
        out_rgb = base * (1.0 - edge[:, :, None] * 0.9) + white[None, None, :] * (edge[:, :, None] * 0.9)
        res = np.dstack([np.clip(out_rgb, 0, 255), np.clip(alpha, 0, 255)]).astype(np.uint8)
        return Image.fromarray(res, mode="RGBA")

    if st == "woodcut_cozy":
        gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
        warm = np.stack(
            [
                rgb[:, :, 0] * 0.88 + gray * 0.12 + 16.0,
                rgb[:, :, 1] * 0.82 + gray * 0.18 + 6.0,
                rgb[:, :, 2] * 0.72 + gray * 0.22 - 8.0,
            ],
            axis=2,
        )
        # Soft deterministic linen/paper grain
        yy, xx = np.indices((h, w))
        grain = (((xx * 13 + yy * 29) % 17) - 8.0) * 1.15
        out_rgb = (warm - 128.0) * 0.90 + 128.0 + grain[:, :, None]
        res = np.dstack([np.clip(out_rgb, 0, 255), np.clip(alpha, 0, 255)]).astype(np.uint8)
        return Image.fromarray(res, mode="RGBA")

    return im


def _synthesize_drowsy_pil(base_img):
    """Create a gentle twilight-tinted, drooping-eyelid drowsy RGBA fallback for packs lacking sleepy.png."""
    im = base_img.convert("RGBA")
    w, h = im.size
    alpha = im.getchannel("A")
    # Soft cool-lavender twilight tint & slight brightness dip while preserving transparency.
    r, g, b, _a = im.split()
    r = r.point(lambda p: int(p * 0.72 + 12))
    g = g.point(lambda p: int(p * 0.74 + 14))
    b = b.point(lambda p: int(min(255, p * 0.84 + 28)))
    drowsy = Image.merge("RGBA", (r, g, b, alpha))
    # Subtle closed-eye 'u u' hint near upper-middle only on large enough sprites.
    if w >= 64 and h >= 64:
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        dr = ImageDraw.Draw(ov)
        # Tiny floating pastel 'z' badge in upper-right corner (non-destructive over sprite silhouette).
        zx, zy = int(w * 0.74), int(h * 0.14)
        col = (210, 222, 255, 220)
        sz = max(6, int(min(w, h) * 0.08))
        dr.line([(zx, zy), (zx + sz, zy), (zx, zy + sz), (zx + sz, zy + sz)], fill=col, width=max(1, sz // 5))
        zx2, zy2 = zx + int(sz * 0.9), max(2, zy - int(sz * 0.75))
        sz2 = max(4, int(sz * 0.7))
        dr.line([(zx2, zy2), (zx2 + sz2, zy2), (zx2, zy2 + sz2), (zx2 + sz2, zy2 + sz2)], fill=(210, 222, 255, 175), width=max(1, sz2 // 5))
        drowsy = Image.alpha_composite(drowsy, ov)
    return drowsy


def _rgb_to_hsv_np(rgb):
    import numpy as np

    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    v = maxc
    deltac = maxc - minc
    s = np.where(maxc > 1e-6, deltac / np.maximum(maxc, 1e-6), 0.0)
    h = np.zeros_like(maxc)
    nz = deltac > 1e-6
    mask_r = nz & (maxc == r)
    mask_g = nz & (maxc == g) & (~mask_r)
    mask_b = nz & (~mask_r) & (~mask_g)
    h[mask_r] = ((g[mask_r] - b[mask_r]) / deltac[mask_r]) % 6.0
    h[mask_g] = ((b[mask_g] - r[mask_g]) / deltac[mask_g]) + 2.0
    h[mask_b] = ((r[mask_b] - g[mask_b]) / deltac[mask_b]) + 4.0
    h = (h / 6.0) % 1.0
    return h, s, v


def _hsv_to_rgb_np(h, s, v):
    import numpy as np

    h6 = (h % 1.0) * 6.0
    i = np.floor(h6).astype(np.int32) % 6
    f = h6 - np.floor(h6)
    p = v * (1.0 - s)
    q = v * (1.0 - s * f)
    t = v * (1.0 - s * (1.0 - f))
    r = np.choose(i, [v, q, p, p, t, v])
    g = np.choose(i, [t, v, v, q, p, p])
    b = np.choose(i, [p, p, t, v, v, q])
    return np.stack([r, g, b], axis=-1)


def apply_sprite_fx_rgba(pil_rgba, fx_id="none", phase=0.0, intensity=1.0):
    """Apply lightweight vectorized RGBA post-process effect while preserving alpha."""
    import numpy as np

    fx = (fx_id or "none").strip().lower()
    if fx not in SPRITE_FX_CATALOG or fx == "none":
        return pil_rgba.convert("RGBA")

    rgba = np.array(pil_rgba.convert("RGBA"), dtype=np.uint8)
    alpha = rgba[..., 3]
    opaque = alpha > 0
    if not np.any(opaque):
        return Image.fromarray(rgba, mode="RGBA")

    orig_rgb = rgba[..., :3].astype(np.float32) / 255.0
    rgb = orig_rgb.copy()
    ph = float(phase) % 1.0
    intens = max(0.0, min(1.5, float(intensity if intensity is not None else 1.0)))

    if fx == "hue_cycle":
        h, s, v = _rgb_to_hsv_np(rgb)
        h = (h + ph) % 1.0
        out_rgb = _hsv_to_rgb_np(h, s, v)
        rgb[opaque] = out_rgb[opaque]

    elif fx == "pastel_shift":
        h, s, v = _rgb_to_hsv_np(rgb)
        h = (h + ph) % 1.0
        s = np.clip(s * 0.65, 0.0, 1.0)
        v = np.clip(v * 0.88 + 0.12, 0.0, 1.0)
        out_rgb = _hsv_to_rgb_np(h, s, v)
        rgb[opaque] = out_rgb[opaque]

    elif fx == "cyber_scanlines":
        h_px = rgba.shape[0]
        rows = np.arange(h_px, dtype=np.float32)[:, None]
        scan = np.where((rows.astype(np.int32) % 2) == 0, 1.0, 0.72).astype(np.float32)
        pulse = 0.94 + 0.06 * np.sin((rows * 0.09) - ph * math.tau)
        mult = (scan * pulse)[..., None]
        out_rgb = np.clip(rgb * mult + np.array([0.0, 0.04, 0.08], dtype=np.float32), 0.0, 1.0)
        rgb[opaque] = out_rgb[opaque]

    elif fx == "hologram":
        lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
        mix_t = 0.5 + 0.5 * math.sin(ph * math.tau)
        tint = np.array(
            [0.25 + 0.35 * mix_t, 0.85 - 0.25 * mix_t, 1.0],
            dtype=np.float32,
        )
        h_px = rgba.shape[0]
        rows = np.arange(h_px, dtype=np.int32)[:, None]
        scan = np.where((rows % 3) == 0, 0.74, 1.0).astype(np.float32)[..., None]
        holo_rgb = np.clip(lum[..., None] * tint * 1.15 * scan, 0.0, 1.0)
        rgb[opaque] = holo_rgb[opaque]
        flicker = 0.82 + 0.12 * math.sin(ph * math.tau * 2.0)
        new_alpha = np.clip(alpha.astype(np.float32) * flicker, 0.0, 255.0).astype(np.uint8)
        alpha = np.where(opaque, new_alpha, 0).astype(np.uint8)

    elif fx == "glitch_rgb":
        out_rgb = rgb.copy()
        if 0.0 <= ph < 0.25 or 0.55 <= ph < 0.72:
            shift = 3 if ph < 0.5 else -3
            out_rgb[..., 0] = np.roll(rgb[..., 0], shift, axis=1)
            out_rgb[..., 2] = np.roll(rgb[..., 2], -shift, axis=1)
            rgb[opaque] = out_rgb[opaque]

    elif fx == "vapor_duotone":
        lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
        c0 = np.array([0.14 + 0.18 * math.sin(ph * math.tau), 0.78, 0.96], dtype=np.float32)
        c1 = np.array([0.98, 0.32 + 0.30 * math.cos(ph * math.tau), 0.76], dtype=np.float32)
        duo = c0 * (1.0 - lum[..., None]) + c1 * lum[..., None]
        rgb[opaque] = np.clip(duo[opaque], 0.0, 1.0)

    elif fx == "bayer_dither":
        lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
        h_px, w_px = rgba.shape[0], rgba.shape[1]
        bayer4 = (
            np.array(
                [
                    [0, 8, 2, 10],
                    [12, 4, 14, 6],
                    [3, 11, 1, 9],
                    [15, 7, 13, 5],
                ],
                dtype=np.float32,
            )
            / 16.0
        )
        yy = np.arange(h_px, dtype=np.int32)[:, None] % 4
        xx = np.arange(w_px, dtype=np.int32)[None, :] % 4
        thresh = bayer4[yy, xx]
        shimmer = 0.03 * math.sin(ph * math.tau)
        # Map to 4-shade DMG olive/emerald palette
        q = np.clip(np.floor((lum + shimmer + (thresh - 0.5) * 0.28) * 3.999), 0, 3).astype(np.int32)
        dmg_palette = np.array(
            [
                [0.06, 0.22, 0.06],
                [0.19, 0.38, 0.19],
                [0.55, 0.67, 0.06],
                [0.61, 0.74, 0.06],
            ],
            dtype=np.float32,
        )
        dithered = dmg_palette[q]
        rgb[opaque] = dithered[opaque]

    elif fx == "halftone_dots":
        lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
        h_px, w_px = rgba.shape[0], rgba.shape[1]
        period = 6.0
        yy = (np.arange(h_px, dtype=np.float32)[:, None] + ph * period * 0.5) % period - (period * 0.5)
        xx = (np.arange(w_px, dtype=np.float32)[None, :] + ((np.arange(h_px, dtype=np.int32)[:, None] // 6) % 2) * (period * 0.5)) % period - (period * 0.5)
        dist = np.sqrt(xx * xx + yy * yy) / (period * 0.62)
        darkness = np.clip(1.0 - lum, 0.0, 1.0)
        dot_mask = (dist < (darkness * 0.92)).astype(np.float32)[..., None]
        paper = np.clip(rgb * 0.35 + np.array([0.96, 0.92, 0.84], dtype=np.float32) * 0.65, 0.0, 1.0)
        ink = np.clip(rgb * 0.28 + np.array([0.07, 0.07, 0.11], dtype=np.float32) * 0.72, 0.0, 1.0)
        halftoned = paper * (1.0 - dot_mask) + ink * dot_mask
        rgb[opaque] = halftoned[opaque]

    elif fx == "crt_phosphor":
        h_px, w_px = rgba.shape[0], rgba.shape[1]
        xx = np.arange(w_px, dtype=np.int32)[None, :] % 3
        grille = np.ones((1, w_px, 3), dtype=np.float32) * 0.66
        grille[0, xx[0] == 0, 0] = 1.24
        grille[0, xx[0] == 1, 1] = 1.24
        grille[0, xx[0] == 2, 2] = 1.24
        rows = np.arange(h_px, dtype=np.int32)[:, None]
        scan = np.where((rows % 2) == 0, 1.0, 0.76).astype(np.float32)[..., None]
        # Fast soft bloom from horizontal/vertical neighbors
        bright = np.maximum(rgb - 0.35, 0.0)
        bloom = (
            np.roll(bright, 1, axis=1)
            + np.roll(bright, -1, axis=1)
            + np.roll(bright, 1, axis=0)
            + np.roll(bright, -1, axis=0)
        ) * 0.25
        pulse = 0.95 + 0.05 * math.sin(ph * math.tau)
        out_rgb = np.clip((rgb * grille * scan + bloom * 0.42) * pulse, 0.0, 1.0)
        rgb[opaque] = out_rgb[opaque]

    elif fx == "pen_sketch":
        lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
        h_px, w_px = rgba.shape[0], rgba.shape[1]
        # Crisp luminance edge magnitude for organic fineliner contours
        gx = np.abs(np.roll(lum, -1, axis=1) - np.roll(lum, 1, axis=1))
        gy = np.abs(np.roll(lum, -1, axis=0) - np.roll(lum, 1, axis=0))
        edge = np.clip((gx + gy) * 3.8, 0.0, 1.0)
        # Diagonal pen cross-hatching in mid-dark shadow tones
        yy = np.arange(h_px, dtype=np.int32)[:, None]
        xx = np.arange(w_px, dtype=np.int32)[None, :]
        hatch1 = (((xx + yy) % 6) == 0).astype(np.float32) * (lum < 0.58).astype(np.float32) * 0.52
        hatch2 = (((xx - yy) % 8) == 0).astype(np.float32) * (lum < 0.32).astype(np.float32) * 0.48
        ink_mask = np.clip(edge * 1.15 + hatch1 + hatch2, 0.0, 1.0)[..., None]
        # Retain selective high-saturation hues as translucent alcohol-marker washes
        maxc = np.max(rgb, axis=-1)
        minc = np.min(rgb, axis=-1)
        sat = np.where(maxc > 1e-4, (maxc - minc) / np.maximum(maxc, 1e-4), 0.0)
        marker_w = np.clip((sat - 0.18) * 1.35, 0.0, 0.65)[..., None]
        paper = np.array([0.97, 0.95, 0.90], dtype=np.float32)
        ink = np.array([0.11, 0.09, 0.12], dtype=np.float32)
        washed = paper * (1.0 - marker_w) + np.clip(rgb * 1.08 + 0.05, 0.0, 1.0) * marker_w
        sketched = washed * (1.0 - ink_mask) + ink * ink_mask
        rgb[opaque] = np.clip(sketched[opaque], 0.0, 1.0)

    elif fx == "posterize_dither":
        h_px, w_px = rgba.shape[0], rgba.shape[1]
        # Subtle 2x nearest-neighbor pixelation block snap when intensity is high
        work = rgb
        if intens >= 0.75 and h_px >= 4 and w_px >= 4:
            small = rgb[0::2, 0::2]
            work = np.repeat(np.repeat(small, 2, axis=0), 2, axis=1)[:h_px, :w_px]
        bayer4 = (
            np.array(
                [
                    [0, 8, 2, 10],
                    [12, 4, 14, 6],
                    [3, 11, 1, 9],
                    [15, 7, 13, 5],
                ],
                dtype=np.float32,
            )
            / 16.0
        )
        yy = np.arange(h_px, dtype=np.int32)[:, None] % 4
        xx = np.arange(w_px, dtype=np.int32)[None, :] % 4
        bias = (bayer4[yy, xx] - 0.5)[..., None] * 0.16
        levels = 4.0  # 5 values per channel (0, 0.25, 0.5, 0.75, 1.0)
        quant = np.clip(np.round((work + bias) * levels) / levels, 0.0, 1.0)
        rgb[opaque] = quant[opaque]

    elif fx == "datamosh_glitch":
        h_px, w_px = rgba.shape[0], rgba.shape[1]
        step = int(ph * 16.0) % 16
        out_rgb = rgb.copy()
        out_alpha = alpha.copy()
        c_shift = max(1, int(round(2.0 * intens)))
        if step % 3 == 0 and intens <= 1.0:
            # Calm hold frame with gentle chroma-edge shimmer only
            out_rgb[..., 0] = np.roll(rgb[..., 0], 1, axis=1)
            out_rgb[..., 2] = np.roll(rgb[..., 2], -1, axis=1)
        else:
            rng = np.random.default_rng(4217 + step * 131)
            strip_h = 10
            max_shift = max(2, int(round(2.0 + 5.0 * intens)))
            face_y0, face_y1 = int(h_px * 0.25), int(h_px * 0.62)
            for y0 in range(0, h_px, strip_h):
                y1 = min(h_px, y0 + strip_h)
                in_face = (y1 > face_y0 and y0 < face_y1) and intens <= 1.1
                roll_pick = float(rng.random())
                p_shift = 0.07 if in_face else 0.16
                p_smear = p_shift + (0.02 if in_face else 0.06)
                if roll_pick < p_shift:
                    s_lim = max(1, max_shift // 2) if in_face else max_shift
                    shift = int(rng.integers(-s_lim, s_lim + 1))
                    if shift != 0:
                        out_rgb[y0:y1] = np.roll(rgb[y0:y1], shift, axis=1)
                        out_alpha[y0:y1] = np.roll(alpha[y0:y1], shift, axis=1)
                elif roll_pick < p_smear:
                    src_row = y0 + int(rng.integers(0, max(1, y1 - y0)))
                    out_rgb[y0:y1] = rgb[src_row : src_row + 1]
            # Softer directional RGB chroma offset
            out_rgb[..., 0] = np.roll(out_rgb[..., 0], c_shift if (step % 2 == 0) else -c_shift, axis=1)
            out_rgb[..., 2] = np.roll(out_rgb[..., 2], -c_shift if (step % 2 == 0) else c_shift, axis=1)
        alpha = out_alpha
        opaque = alpha > 0
        rgb[opaque] = np.clip(out_rgb[opaque], 0.0, 1.0)

    if abs(intens - 1.0) > 1e-3:
        mix_w = max(0.0, min(1.0, intens))
        blended = orig_rgb * (1.0 - mix_w) + rgb * mix_w
        if intens > 1.0:
            blended = np.clip(orig_rgb + (rgb - orig_rgb) * intens, 0.0, 1.0)
        rgb[opaque] = blended[opaque]

    rgba[..., :3] = np.clip(rgb * 255.0, 0.0, 255.0).astype(np.uint8)
    rgba[..., 3] = alpha
    return Image.fromarray(rgba, mode="RGBA")


class PngTuberStateMachine:
    """UI-agnostic animation & expression state machine for a PNGTuber mascot."""

    def __init__(
        self,
        talk_cycle_ms=140,
        blink_min_s=2.4,
        blink_max_s=5.4,
        blink_duration_s=0.13,
        sleepy_after_s=240.0,
        asleep_after_s=300.0,
        pose_shifted_moods=None,
        available_states=None,
        float_amplitude=0.0,
        float_speed=2.0,
        rng=None,
    ):
        self.mood = "idle"
        self.speaking = False
        self.speech_text = ""
        self.speak_remaining_s = 0.0
        self.talk_cycle_s = max(0.05, float(talk_cycle_ms) / 1000.0)
        self.talk_phase_s = 0.0
        self.talk_mouth_open = False

        self.blink_min_s = float(blink_min_s)
        self.blink_max_s = float(blink_max_s)
        self.blink_duration_s = float(blink_duration_s)
        self.pose_shifted_moods = {
            str(s).strip().lower() for s in (pose_shifted_moods or ()) if str(s).strip()
        }
        self.available_states = (
            {str(s).strip().lower() for s in available_states if str(s).strip()}
            if available_states is not None
            else set(ALL_SPRITE_STATES)
        )
        self._rng = rng or random.Random()
        self.blink_timer_s = self._next_blink_interval()
        self.is_blinking = False
        self.blink_elapsed_s = 0.0

        self.elapsed_s = 0.0
        self.bounce_y = 0.0
        self.bounce_vel = 0.0
        self.shake_x = 0.0
        self.shake_vel = 0.0
        self.tilt_rad = 0.0
        self.scale_x = 1.0
        self.scale_y = 1.0

        self.sleepy_after_s = float(sleepy_after_s)
        self.asleep_after_s = float(asleep_after_s)
        self.idle_seconds = 0.0
        self.auto_sleepy = False
        self.post_speak_mood = None
        self.fidget_timer_s = self._rng.uniform(14.0, 24.0)
        self.sleep_z_timer_s = 0.8
        self.thinking_elapsed_s = 0.0
        self.thinking_effort = 0.0
        self.thinking_glow_active = False
        self.float_amplitude = float(float_amplitude or 0.0)
        self.float_speed = float(float_speed or 2.0)
        self.motion_style = "smooth"
        self.mood_decay_s = 0.0
        self.particles = []

    def set_motion_style(self, style):
        """Select animation feel from MOTION_STYLES ('smooth', 'paper_doll', 'mechanical', 'wasu_puppet', 'souptoys_physics')."""
        clean = (style or "smooth").strip().lower()
        self.motion_style = clean if clean in MOTION_STYLES else "smooth"
        return self.motion_style

    def poke_impulse(self, fx=0.0, fy=-110.0):
        """Apply a playful poke bounce + shake + tiny particle burst."""
        self.touch()
        self.bounce_vel = min(self.bounce_vel, float(fy))
        self.shake_vel += float(fx) * 1.4
        self.emit_particles("dust_puff", count=2)
        if self.mood == "happy":
            self.emit_particles("sparkle", count=2)

    def get_render_pose(self):
        """Return render transform dict honoring smooth vs still vs stepped paper_doll / mechanical motion."""
        if self.motion_style == "still":
            return {
                "tilt_rad": 0.0,
                "scale_x": 1.0,
                "scale_y": 1.0,
                "bounce_y": 0.0,
                "shake_x": 0.0,
                "head_shear": 0.0,
                "step_tick": 0,
            }
        if self.motion_style not in ("paper_doll", "mechanical"):
            return {
                "tilt_rad": self.tilt_rad,
                "scale_x": self.scale_x,
                "scale_y": self.scale_y,
                "bounce_y": self.bounce_y,
                "shake_x": self.shake_x,
                "head_shear": 0.0,
                "step_tick": 0,
            }
        step_hz = 5.0 if self.motion_style == "mechanical" else 9.0
        raw_step = self.elapsed_s * step_hz
        step_tick = int(math.floor(raw_step))
        sub = raw_step - step_tick
        qt = step_tick / step_hz
        if self.motion_style == "mechanical":
            recoil = math.exp(-sub * 7.5) * math.sin(sub * 18.0) * 0.025
            jank_tilt = math.sin(qt * 4.2) * 0.036 + recoil
        else:
            jank_tilt = math.sin(qt * 5.2) * 0.048 + math.cos(qt * 2.7) * 0.022
        raw_tilt = self.tilt_rad + jank_tilt
        snapped_tilt = round(raw_tilt / 0.03) * 0.03
        snapped_bounce = round(self.bounce_y / 3.0) * 3.0
        snapped_shake = round(self.shake_x / 2.0) * 2.0
        shear_amp = 0.085 if self.speaking else 0.042
        if self.mood == "alert":
            shear_amp = 0.11
        head_shear = round((math.sin(qt * 4.4) * shear_amp) / 0.015) * 0.015
        sq_step = round((self.scale_y - 1.0) / 0.025) * 0.025
        return {
            "tilt_rad": snapped_tilt,
            "scale_x": 1.0 - sq_step * 0.7,
            "scale_y": 1.0 + sq_step,
            "bounce_y": snapped_bounce,
            "shake_x": snapped_shake,
            "head_shear": head_shear,
            "step_tick": step_tick,
        }

    def set_thinking_effort(self, effort):
        """Set explicit thinking effort level (float 0..1 or 'none'/'low'/'medium'/'high'/'xhigh')."""
        level_map = {
            "": 0.0,
            "none": 0.0,
            "off": 0.0,
            "low": 0.25,
            "medium": 0.55,
            "med": 0.55,
            "high": 0.85,
            "xhigh": 1.0,
            "extra_high": 1.0,
            "extra-high": 1.0,
        }
        if isinstance(effort, str):
            key = effort.strip().lower()
            if key in level_map:
                self.thinking_effort = level_map[key]
                return self.thinking_effort
            try:
                val = float(key)
            except ValueError:
                val = 0.0
        else:
            val = float(effort or 0.0)
        self.thinking_effort = max(0.0, min(1.0, val))
        return self.thinking_effort

    def thinking_intensity(self):
        """Return active thinking glow intensity in [0.0, 1.0] (0 when not thinking or glow suppressed)."""
        if (self.mood or "idle") != "thinking" or not getattr(self, "thinking_glow_active", False):
            return 0.0
        return max(self.thinking_effort, min(1.0, self.thinking_elapsed_s / 12.0))

    def hover_offset_y(self):
        """Return sinusoidal fairy-hover vertical offset (0.0 when float_amplitude == 0 or still mode)."""
        if self.motion_style == "still":
            return 0.0
        if self.float_amplitude > 0.0:
            return math.sin(self.elapsed_s * self.float_speed) * self.float_amplitude
        return 0.0

    def apply_pack(self, pack):
        """Sync pose-shifted mood config and timing from a loaded character pack."""
        if not isinstance(pack, dict):
            return
        self.pose_shifted_moods = {
            str(s).strip().lower()
            for s in (pack.get("pose_shifted_moods") or ())
            if str(s).strip()
        }
        raw_avail = pack.get("available_states")
        if raw_avail is None and isinstance(pack.get("states"), dict):
            raw_avail = pack["states"].keys()
        if raw_avail is not None:
            self.available_states = {
                str(s).strip().lower() for s in raw_avail if str(s).strip()
            }
        if "talk_cycle_ms" in pack:
            self.talk_cycle_s = max(0.05, float(pack["talk_cycle_ms"]) / 1000.0)
        if "blink_min_s" in pack:
            self.blink_min_s = float(pack["blink_min_s"])
        if "blink_max_s" in pack:
            self.blink_max_s = float(pack["blink_max_s"])
        if "blink_duration_s" in pack:
            self.blink_duration_s = float(pack["blink_duration_s"])
        self.float_amplitude = float(pack.get("float_amplitude", 0.0) or 0.0)
        self.float_speed = float(pack.get("float_speed", 2.0) or 2.0)

    def _next_blink_interval(self):
        return self._rng.uniform(self.blink_min_s, self.blink_max_s)

    def touch(self):
        """Reset idle timer and wake up if mascot drifted into auto-sleepy/asleep mode."""
        self.idle_seconds = 0.0
        if self.auto_sleepy and self.mood in ("sleepy", "asleep"):
            self.auto_sleepy = False
            self.mood = "idle"
            self.bounce_vel = -65.0

    def trigger_shake(self, strength=12.0):
        """Apply a damped horizontal shake impulse (e.g. alert/roast)."""
        self.shake_vel = float(strength) * 18.0

    def emit_particles(self, kind, count=4):
        """Spawn lightweight Cairo particles ('sparkle', 'z', 'bang', 'question', 'drop', 'bonk_star', 'heart', 'pixel_note', 'dust_puff')."""
        palette = {
            "sparkle": (0.35, 0.90, 1.0),
            "z": (0.65, 0.82, 1.0),
            "bang": (1.0, 0.35, 0.30),
            "question": (1.0, 0.86, 0.35),
            "drop": (0.30, 0.82, 0.92),
            "bonk_star": (1.0, 0.84, 0.22),
            "heart": (1.0, 0.48, 0.68),
            "pixel_note": (0.38, 0.96, 0.78),
            "dust_puff": (0.86, 0.88, 0.94),
        }
        rgb = palette.get(kind, (0.9, 0.9, 0.9))
        for _ in range(max(1, int(count))):
            if len(self.particles) >= 28:
                self.particles.pop(0)
            if kind == "dust_puff":
                px = self._rng.uniform(-58.0, 58.0)
                py = self._rng.uniform(-14.0, -2.0)
                vx = (-1.0 if px < 0 else 1.0) * self._rng.uniform(18.0, 42.0)
                vy = self._rng.uniform(-14.0, -4.0)
                life = self._rng.uniform(0.45, 0.85)
                size = self._rng.uniform(4.5, 8.0)
            elif kind == "bonk_star":
                px = self._rng.uniform(-65.0, 65.0)
                py = self._rng.uniform(-200.0, -135.0)
                vx = self._rng.uniform(-65.0, 65.0)
                vy = self._rng.uniform(-75.0, -35.0)
                life = self._rng.uniform(0.75, 1.25)
                size = self._rng.uniform(6.0, 10.0)
            else:
                px = self._rng.uniform(-75.0, 75.0)
                py = self._rng.uniform(-195.0, -110.0)
                vx = self._rng.uniform(-16.0, 16.0)
                vy = self._rng.uniform(-42.0, -20.0)
                life = self._rng.uniform(0.9, 1.6)
                size = self._rng.uniform(5.0, 9.0)
            self.particles.append(
                {
                    "kind": kind,
                    "x": px,
                    "y": py,
                    "vx": vx,
                    "vy": vy,
                    "age": 0.0,
                    "life": life,
                    "size": size,
                    "angle": self._rng.uniform(0.0, math.tau),
                    "spin": self._rng.uniform(-4.5, 4.5) if kind == "bonk_star" else 0.0,
                    "rgb": rgb,
                }
            )

    def set_mood(self, mood, *, thinking_glow=None, duration_s=None):
        """Set resting mood, hop, and emit matching accent particles (optional auto-decay)."""
        self.touch()
        self.auto_sleepy = False
        clean = (mood or "idle").strip().lower()
        target = clean if clean in VALID_MOODS else "idle"
        if duration_s is not None and float(duration_s) > 0.0 and target not in ("idle", "sleepy", "asleep"):
            self.mood_decay_s = float(duration_s)
        else:
            self.mood_decay_s = 0.0
        if target == "thinking":
            if self.mood != "thinking":
                self.thinking_elapsed_s = 0.0
            self.thinking_glow_active = True if thinking_glow is None else bool(thinking_glow)
        else:
            self.thinking_elapsed_s = 0.0
            self.thinking_glow_active = False
        self.mood = target
        if clean == "happy":
            self.bounce_vel = -100.0
            self.emit_particles("sparkle", count=4)
            self.emit_particles("heart", count=2)
            self.emit_particles("dust_puff", count=2)
        elif clean == "alert":
            self.bounce_vel = -95.0
            self.trigger_shake(12.0)
            self.emit_particles("bang", count=2)
            self.emit_particles("bonk_star", count=4)
            self.emit_particles("dust_puff", count=2)
        elif clean == "thinking":
            self.bounce_vel = -45.0
            self.emit_particles("question", count=2)
        elif clean == "sleepy":
            self.bounce_vel = -25.0
            self.emit_particles("z", count=2)
        elif clean == "asleep":
            self.is_blinking = False
            self.bounce_vel = -10.0
            self.emit_particles("z", count=3)
        else:
            self.bounce_vel = -45.0

    def say(self, text, duration_s=None):
        """Start speaking text with mouth-flap animation, bounce, and subtle particles."""
        self.touch()
        self.speech_text = (text or "").strip()
        if duration_s is None:
            duration_s = max(1.4, min(12.0, len(self.speech_text) * 0.055))
        self.speak_remaining_s = max(0.2, float(duration_s))
        self.speaking = True
        self.talk_phase_s = 0.0
        self.talk_mouth_open = True
        self.is_blinking = False
        self.bounce_vel = -125.0
        self.emit_particles("pixel_note", count=2)
        self.emit_particles("dust_puff", count=2)

    def stop_speaking(self):
        """Stop speaking immediately."""
        self.speaking = False
        self.talk_mouth_open = False
        self.speak_remaining_s = 0.0
        if self.post_speak_mood in VALID_MOODS:
            self.mood = self.post_speak_mood
            if self.mood == "asleep":
                self.is_blinking = False
        self.post_speak_mood = None

    def tick(self, dt):
        """Advance timers, mouth flap, blink, fidget, sleepy drift, particles, and spring physics."""
        dt = max(0.0, min(0.25, float(dt)))
        self.elapsed_s += dt
        if (self.mood or "idle") == "thinking":
            self.thinking_elapsed_s += dt
        else:
            self.thinking_elapsed_s = 0.0

        # Blink state machine (paused while fast asleep)
        if (self.mood or "idle") == "asleep":
            self.is_blinking = False
            self.blink_elapsed_s = 0.0
        elif self.is_blinking:
            self.blink_elapsed_s += dt
            if self.blink_elapsed_s >= self.blink_duration_s:
                self.is_blinking = False
                self.blink_elapsed_s = 0.0
                self.blink_timer_s = self._next_blink_interval()
        else:
            self.blink_timer_s -= dt
            if self.blink_timer_s <= 0.0:
                self.is_blinking = True
                self.blink_elapsed_s = 0.0

        # Speaking mouth-flap timer
        if self.speaking:
            self.idle_seconds = 0.0
            self.speak_remaining_s -= dt
            self.talk_phase_s += dt
            prev_open = self.talk_mouth_open
            while self.talk_phase_s >= self.talk_cycle_s:
                self.talk_phase_s -= self.talk_cycle_s
                self.talk_mouth_open = not self.talk_mouth_open
            if self.talk_mouth_open and not prev_open:
                mood = self.mood or "idle"
                if (
                    mood != "idle"
                    and mood in self.pose_shifted_moods
                    and f"{mood}_talk" not in self.available_states
                ):
                    self.bounce_vel = min(self.bounce_vel, -48.0)
            if self.speak_remaining_s <= 0.0:
                self.stop_speaking()
        else:
            self.idle_seconds += dt
            if self.mood_decay_s > 0.0:
                self.mood_decay_s -= dt
                if self.mood_decay_s <= 0.0:
                    self.mood_decay_s = 0.0
                    if self.mood not in ("idle", "sleepy", "asleep"):
                        self.mood = "idle"
                        self.bounce_vel = -28.0
            if self.mood == "idle":
                self.fidget_timer_s -= dt
                if self.fidget_timer_s <= 0.0:
                    self.bounce_vel = -40.0
                    self.fidget_timer_s = self._rng.uniform(14.0, 24.0)
                if self.sleepy_after_s > 0 and self.idle_seconds >= self.sleepy_after_s:
                    self.mood = "sleepy"
                    self.auto_sleepy = True
                    self.emit_particles("z", count=2)
            elif self.mood == "sleepy" and self.auto_sleepy:
                if self.asleep_after_s > 0 and self.idle_seconds >= self.asleep_after_s:
                    self.mood = "asleep"
                    self.is_blinking = False
                    self.emit_particles("z", count=3)
            if self.mood in ("sleepy", "asleep"):
                self.sleep_z_timer_s -= dt
                if self.sleep_z_timer_s <= 0.0:
                    self.emit_particles("z", count=1)
                    self.sleep_z_timer_s = 2.0 if self.mood == "asleep" else 1.6

        # Vertical damped spring bounce
        acc_y = -180.0 * self.bounce_y - 14.0 * self.bounce_vel
        self.bounce_vel += acc_y * dt
        self.bounce_y += self.bounce_vel * dt

        # Horizontal damped spring shake
        acc_x = -320.0 * self.shake_x - 18.0 * self.shake_vel
        self.shake_vel += acc_x * dt
        self.shake_x += self.shake_vel * dt

        # Gentle tilt & idle breathing squash-stretch
        if self.mood == "thinking":
            self.tilt_rad = 0.05 + math.sin(self.elapsed_s * 1.6) * 0.015
        elif self.mood == "sleepy":
            self.tilt_rad = -0.04 + math.sin(self.elapsed_s * 1.1) * 0.02
        elif self.mood == "asleep":
            self.tilt_rad = math.sin(self.elapsed_s * 0.7) * 0.012
        else:
            self.tilt_rad = math.sin(self.elapsed_s * 1.4) * 0.018

        breath = math.sin(self.elapsed_s * 2.2) * 0.015
        stretch = max(-0.08, min(0.08, -self.bounce_y * 0.004))
        self.scale_y = 1.0 + stretch + breath
        self.scale_x = 1.0 - stretch * 0.7 - breath * 0.5

        # Advance and prune particles
        alive = []
        for p in self.particles:
            p["age"] += dt
            if p["age"] < p["life"]:
                if p.get("kind") == "bonk_star":
                    p["vy"] += 120.0 * dt
                    p["angle"] = p.get("angle", 0.0) + p.get("spin", 0.0) * dt
                p["x"] += p["vx"] * dt
                p["y"] += p["vy"] * dt
                alive.append(p)
        self.particles = alive

    def current_frame_key(self):
        """Return the sprite state key to render for the current frame."""
        mood = self.mood or "idle"
        if self.speaking and self.talk_mouth_open:
            if mood != "idle" and f"{mood}_talk" in self.available_states:
                return f"{mood}_talk"
            if mood != "idle" and mood in self.pose_shifted_moods:
                return mood
            return "talk"
        if not self.speaking and self.is_blinking:
            if mood == "idle" or (
                mood == "thinking" and "thinking" not in self.pose_shifted_moods
            ):
                return "blink"
        return mood


def _draw_wilber_frame(state_name, size=256):
    """Draw a 2x-supersampled cute painterly Wilber mascot PNG for a given state."""
    s = size * 2  # 512x512 supersampled canvas
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    outline = (38, 30, 26, 255)
    fur = (114, 96, 82, 255)
    fur_dark = (76, 62, 52, 255)
    fur_light = (164, 143, 126, 255)
    inner_ear = (196, 150, 134, 255)
    snout_tip = (36, 32, 34, 255)
    eye_white = (248, 246, 242, 255)
    pupil = (32, 30, 38, 255)
    mouth_inside = (120, 48, 56, 255)
    tongue = (224, 120, 130, 255)
    wood = (168, 114, 68, 255)
    ferrule = (195, 202, 210, 255)
    bristle = (56, 48, 44, 255)
    paint_tip = (52, 205, 224, 255)

    # Tail peeking behind right side
    d.polygon(
        [(330, 390), (452, 315), (464, 380), (412, 434), (325, 430)],
        fill=fur_dark,
        outline=outline,
    )
    d.polygon(
        [(418, 338), (452, 315), (464, 380), (428, 396)],
        fill=fur_light,
        outline=outline,
    )

    # Ears
    d.polygon([(112, 184), (82, 62), (192, 122)], fill=fur_dark, outline=outline)
    d.polygon([(116, 162), (98, 86), (170, 126)], fill=inner_ear)
    d.polygon([(388, 184), (422, 66), (312, 122)], fill=fur_dark, outline=outline)
    d.polygon([(384, 162), (406, 90), (332, 126)], fill=inner_ear)

    # Torso / shoulders
    d.ellipse((142, 318, 366, 470), fill=fur, outline=outline, width=6)
    d.ellipse((194, 344, 314, 464), fill=fur_light)

    # Head base
    d.ellipse((98, 108, 404, 372), fill=fur, outline=outline, width=6)

    # Cheek tufts
    d.polygon([(98, 240), (66, 266), (108, 294)], fill=fur, outline=outline)
    d.polygon([(404, 240), (436, 266), (394, 294)], fill=fur, outline=outline)

    # Muzzle
    d.ellipse((150, 232, 340, 362), fill=fur_light, outline=outline, width=4)

    # Eyes
    lx, ly = 198, 212
    rx, ry = 304, 212
    if state_name == "blink":
        for cx, cy in ((lx, ly), (rx, ry)):
            d.arc((cx - 32, cy - 12, cx + 32, cy + 20), start=15, end=165, fill=outline, width=8)
    elif state_name == "happy":
        for cx, cy in ((lx, ly), (rx, ry)):
            d.arc((cx - 30, cy - 18, cx + 30, cy + 22), start=195, end=345, fill=outline, width=8)
        # Soft rosy blush
        d.ellipse((136, 246, 178, 272), fill=(235, 130, 140, 150))
        d.ellipse((326, 246, 368, 272), fill=(235, 130, 140, 150))
    elif state_name == "sleepy":
        for cx, cy in ((lx, ly), (rx, ry)):
            d.ellipse((cx - 30, cy - 18, cx + 30, cy + 24), fill=eye_white, outline=outline, width=5)
            d.ellipse((cx - 12, cy - 2, cx + 12, cy + 20), fill=pupil)
            # Droopy eyelid
            d.chord((cx - 32, cy - 22, cx + 32, cy + 22), start=180, end=360, fill=fur, outline=outline, width=5)
            d.line((cx - 30, cy, cx + 30, cy), fill=outline, width=6)
    else:
        eye_r = 35 if state_name == "alert" else 31
        pup_dx = 10 if state_name == "thinking" else 0
        pup_dy = -8 if state_name == "thinking" else 0
        for cx, cy in ((lx, ly), (rx, ry)):
            d.ellipse(
                (cx - eye_r, cy - eye_r, cx + eye_r, cy + eye_r),
                fill=eye_white,
                outline=outline,
                width=5,
            )
            pr = 12 if state_name == "alert" else 16
            px = cx + pup_dx
            py = cy + pup_dy
            d.ellipse((px - pr, py - pr, px + pr, py + pr), fill=pupil)
            d.ellipse((px - pr + 4, py - pr + 3, px - pr + 13, py - pr + 12), fill=(255, 255, 255, 240))

    # Eyebrows for thinking / alert
    if state_name == "thinking":
        d.line((lx - 26, ly - 44, lx + 24, ly - 38), fill=outline, width=7)
        d.line((rx - 22, ry - 48, rx + 28, ry - 58), fill=outline, width=7)
    elif state_name == "alert":
        d.arc((lx - 28, ly - 60, lx + 28, ly - 34), start=190, end=350, fill=outline, width=7)
        d.arc((rx - 28, ry - 60, rx + 28, ry - 34), start=190, end=350, fill=outline, width=7)

    # Snout / nose
    d.ellipse((212, 248, 274, 294), fill=snout_tip, outline=outline, width=4)
    d.ellipse((226, 256, 246, 268), fill=(115, 110, 120, 180))

    # Mouth
    if state_name == "talk":
        d.chord((210, 296, 278, 348), start=0, end=180, fill=mouth_inside, outline=outline, width=5)
        d.ellipse((226, 322, 262, 344), fill=tongue)
    elif state_name == "happy":
        d.chord((204, 294, 284, 346), start=0, end=180, fill=mouth_inside, outline=outline, width=5)
        d.ellipse((224, 320, 264, 342), fill=tongue)
    elif state_name == "thinking":
        d.line((218, 314, 264, 308), fill=outline, width=6)
    elif state_name == "sleepy":
        d.ellipse((232, 308, 256, 326), fill=mouth_inside, outline=outline, width=5)
    elif state_name == "alert":
        d.ellipse((226, 302, 262, 336), fill=mouth_inside, outline=outline, width=5)
    else:
        d.arc((206, 292, 246, 324), start=15, end=165, fill=outline, width=6)
        d.arc((244, 292, 284, 324), start=15, end=165, fill=outline, width=6)

    # Paintbrush held across bottom-left
    d.line((76, 444, 198, 336), fill=outline, width=22)
    d.line((76, 444, 198, 336), fill=wood, width=14)
    d.line((182, 350, 214, 322), fill=ferrule, width=18)
    d.polygon([(204, 314), (242, 294), (222, 332)], fill=bristle, outline=outline)
    d.polygon([(226, 302), (244, 292), (234, 314)], fill=paint_tip)

    # Paws
    d.ellipse((142, 362, 194, 410), fill=fur_dark, outline=outline, width=5)
    d.ellipse((302, 386, 356, 434), fill=fur_dark, outline=outline, width=5)

    # State accents (badges)
    if state_name == "thinking":
        # Stylized '?' bubble top-right
        d.ellipse((392, 54, 466, 128), fill=(255, 244, 190, 235), outline=outline, width=5)
        d.arc((414, 70, 444, 96), start=190, end=40, fill=outline, width=6)
        d.line((442, 84, 429, 98), fill=outline, width=6)
        d.ellipse((425, 108, 434, 117), fill=outline)
    elif state_name == "sleepy":
        # 'zZ' marks
        d.line((396, 98, 426, 98), fill=(180, 215, 255, 245), width=6)
        d.line((426, 98, 396, 124), fill=(180, 215, 255, 245), width=6)
        d.line((396, 124, 426, 124), fill=(180, 215, 255, 245), width=6)
        d.line((436, 56, 476, 56), fill=(180, 215, 255, 245), width=7)
        d.line((476, 56, 436, 92), fill=(180, 215, 255, 245), width=7)
        d.line((436, 92, 476, 92), fill=(180, 215, 255, 245), width=7)
    elif state_name == "alert":
        d.ellipse((396, 54, 464, 122), fill=(255, 105, 95, 245), outline=outline, width=5)
        d.line((430, 68, 430, 96), fill=(255, 255, 255, 255), width=8)
        d.ellipse((425, 103, 435, 113), fill=(255, 255, 255, 255))

    return img.resize((size, size), Image.Resampling.LANCZOS)


def generate_starter_wilber_pack(out_dir, size=256):
    """Generate starter Wilber RGBA PNGs and character.json in out_dir."""
    pack_dir = Path(out_dir)
    pack_dir.mkdir(parents=True, exist_ok=True)

    states_map = {}
    for state_name in ALL_SPRITE_STATES:
        filename = f"{state_name}.png"
        frame = _draw_wilber_frame(state_name, size=size)
        frame.save(pack_dir / filename, format="PNG")
        states_map[state_name] = filename

    manifest = {
        "name": "Wilber",
        "display_size": [220, 220],
        "talk_cycle_ms": 140,
        "blink_min_s": 2.4,
        "blink_max_s": 5.4,
        "blink_duration_s": 0.13,
        "states": states_map,
    }
    manifest_path = pack_dir / "character.json"
    with manifest_path.open("w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
        fh.write("\n")
    return manifest_path


def load_character_pack(pack_dir, auto_create_starter=True):
    """Load character.json and resolve PNG paths (falling back missing states to idle)."""
    pdir = Path(pack_dir)
    manifest_path = pdir / "character.json"
    if not manifest_path.exists():
        found_states = {
            s: f"{s}.png" for s in ALL_SPRITE_STATES if (pdir / f"{s}.png").is_file()
        }
        if found_states:
            parent_manifest = {}
            parent_mp = pdir.parent / "character.json"
            if parent_mp.is_file():
                try:
                    loaded_parent = json.loads(parent_mp.read_text(encoding="utf-8"))
                    if isinstance(loaded_parent, dict):
                        parent_manifest = loaded_parent
                except (OSError, json.JSONDecodeError):
                    parent_manifest = {}
            manifest = {
                k: v for k, v in parent_manifest.items() if k != "states"
            }
            manifest["states"] = found_states
            if "pose_shifted_moods" not in manifest:
                moods = [
                    m
                    for m in ("thinking", "happy", "sleepy", "alert")
                    if m in found_states
                ]
                if moods:
                    manifest["pose_shifted_moods"] = moods
        elif auto_create_starter:
            generate_starter_wilber_pack(pdir)
            with manifest_path.open("r", encoding="utf-8") as fh:
                manifest = json.load(fh)
        else:
            raise FileNotFoundError(f"Missing character.json in {pdir}")
    else:
        with manifest_path.open("r", encoding="utf-8") as fh:
            manifest = json.load(fh)

    raw_states = manifest.get("states") or {}
    resolved = {}
    for key, rel in raw_states.items():
        candidate = (pdir / str(rel)).resolve()
        if candidate.exists():
            resolved[key] = candidate

    if "idle" not in resolved:
        # Pick any existing PNG or raise
        if resolved:
            first_key = next(iter(resolved))
            resolved["idle"] = resolved[first_key]
        else:
            raise FileNotFoundError(f"No valid state PNGs found in {pdir}")

    for state_name in ALL_SPRITE_STATES:
        if state_name not in resolved:
            if state_name == "asleep":
                resolved[state_name] = resolved.get("sleepy") or resolved["idle"]
            else:
                resolved[state_name] = resolved["idle"]

    disp = manifest.get("display_size") or [220, 220]
    available_states = sorted(k for k in resolved.keys() if k in raw_states)
    pose_shifted = [
        str(m).strip().lower()
        for m in (manifest.get("pose_shifted_moods") or [])
        if str(m).strip()
    ]
    return {
        "name": manifest.get("name") or pdir.name,
        "pack_dir": pdir,
        "display_size": (int(disp[0]), int(disp[1])),
        "talk_cycle_ms": int(manifest.get("talk_cycle_ms", 140)),
        "blink_min_s": float(manifest.get("blink_min_s", 2.4)),
        "blink_max_s": float(manifest.get("blink_max_s", 5.4)),
        "blink_duration_s": float(manifest.get("blink_duration_s", 0.13)),
        "float_amplitude": float(manifest.get("float_amplitude", 0.0) or 0.0),
        "float_speed": float(manifest.get("float_speed", 2.0) or 2.0),
        "pose_shifted_moods": pose_shifted,
        "available_states": available_states,
        "states": resolved,
        "rig": load_paper_doll_rig(pdir),
    }


# ---------------------------------------------------------------------------
# Multi-Part Cutout Paper-Doll & Mechanical Articulated Rig Engine
# ---------------------------------------------------------------------------


def _safe_rig_file(base_dir: Path, rel_path: str) -> Path:
    raw = str(rel_path or "").strip()
    if not raw or "\x00" in raw:
        raise ValueError(f"Empty or invalid rig asset path: {rel_path!r}")
    p = Path(raw)
    if p.is_absolute() or ".." in p.parts:
        raise ValueError(f"Rig asset path escapes pack dir: {rel_path!r}")
    resolved = (base_dir / p).resolve()
    base_res = base_dir.resolve()
    if not str(resolved).startswith(str(base_res) + "/"):
        raise ValueError(f"Rig asset path escapes pack dir: {rel_path!r}")
    return resolved


def load_paper_doll_rig(pack_dir):
    """Load optional multi-part ``rig.json`` cutout definition from ``pack_dir``."""
    pdir = Path(pack_dir)
    rig_path = pdir / "rig.json"
    if not rig_path.is_file():
        return None
    try:
        doc = json.loads(rig_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("parts"), list):
        return None

    parts = []
    for raw in doc["parts"]:
        if not isinstance(raw, dict):
            continue
        pid = str(raw.get("id") or "").strip()
        rfile = str(raw.get("file") or "").strip()
        if not pid or not rfile:
            continue
        try:
            abs_file = _safe_rig_file(pdir, rfile)
        except ValueError:
            continue
        if not abs_file.is_file():
            continue

        state_files = {}
        raw_sf = raw.get("state_files")
        if isinstance(raw_sf, dict):
            for sk, sv in raw_sf.items():
                try:
                    sf_abs = _safe_rig_file(pdir, str(sv))
                except ValueError:
                    continue
                if sf_abs.is_file():
                    state_files[str(sk).strip().lower()] = sf_abs

        yaw_files = {}
        raw_yf = raw.get("yaw_files")
        if isinstance(raw_yf, dict):
            for yk, yv in raw_yf.items():
                try:
                    yf_abs = _safe_rig_file(pdir, str(yv))
                except ValueError:
                    continue
                if yf_abs.is_file():
                    yaw_files[str(yk).strip().lower()] = yf_abs

        snap_files = {}
        raw_snap = raw.get("snap_files")
        if isinstance(raw_snap, dict):
            for nk, nv in raw_snap.items():
                try:
                    nf_abs = _safe_rig_file(pdir, str(nv))
                except ValueError:
                    continue
                if nf_abs.is_file():
                    snap_files[str(nk).strip().lower()] = nf_abs

        try:
            with Image.open(abs_file) as im:
                iw, ih = im.size
        except Exception:
            iw, ih = 128, 128

        pivot = raw.get("pivot") if isinstance(raw.get("pivot"), list) and len(raw.get("pivot")) == 2 else [0.5, 0.9]
        attach = raw.get("attach") if isinstance(raw.get("attach"), list) and len(raw.get("attach")) == 2 else [0.5, 0.5]
        motion = str(raw.get("motion") or "breathe").strip().lower()
        if motion not in VALID_RIG_MOTIONS:
            motion = "breathe"
        pin = str(raw.get("joint_pin") or "none").strip().lower()
        if pin not in VALID_JOINT_PINS:
            pin = "none"

        part_entry = {
            "id": pid,
            "file": abs_file,
            "state_files": state_files,
            "yaw_files": yaw_files,
            "snap_files": snap_files,
            "parent": str(raw.get("parent")).strip() if raw.get("parent") else None,
            "pivot": [max(0.0, min(1.0, float(pivot[0]))), max(0.0, min(1.0, float(pivot[1])))],
            "attach": [max(0.0, min(1.0, float(attach[0]))), max(0.0, min(1.0, float(attach[1])))],
            "z": int(raw.get("z", 0)),
            "motion": motion,
            "amp": float(raw.get("amp", 0.06)),
            "freq": float(raw.get("freq", 2.0)),
            "phase": float(raw.get("phase", 0.0)),
            "step_hz": float(raw.get("step_hz", 8.0) or 8.0),
            "joint_pin": pin,
            "base_w": float(raw.get("base_w", iw)),
            "base_h": float(raw.get("base_h", ih)),
            "scale": float(raw.get("scale", 1.0) or 1.0),
            "depth": float(raw.get("depth", 0.0) or 0.0),
            "parallax_px": float(raw.get("parallax_px", 14.0) or 14.0),
            "paper_shadow": bool(raw.get("paper_shadow", True)),
        }
        for opt_key in ("stiffness", "damping", "mass", "gravity", "max_angle"):
            if opt_key in raw and raw.get(opt_key) is not None:
                part_entry[opt_key] = float(raw[opt_key])
        parts.append(part_entry)

    if not parts:
        return None
    canvas_size = doc.get("canvas_size")
    if isinstance(canvas_size, list) and len(canvas_size) == 2:
        cw, ch = float(canvas_size[0]), float(canvas_size[1])
    else:
        cw = max(p["base_w"] for p in parts)
        ch = sum(p["base_h"] for p in parts) * 0.65
    return {
        "name": str(doc.get("name") or pdir.name),
        "pack_dir": pdir,
        "joint_pin": str(doc.get("joint_pin") or "brass_brad"),
        "canvas_size": (max(64.0, cw), max(64.0, ch)),
        "mood_poses": doc.get("mood_poses") if isinstance(doc.get("mood_poses"), dict) else {},
        "parts": parts,
    }


def _detect_neck_cut(rgba_arr, neck_ratio=None):
    """Find bounding box, neck cut row, and horizontal neck centroid of an RGBA sprite."""
    import numpy as np

    alpha = rgba_arr[..., 3]
    ys, xs = np.where(alpha > 20)
    h, w = alpha.shape
    if len(ys) == 0:
        return (0, 0, w, h), int(h * 0.54), float(w * 0.5)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    bh = max(1, y1 - y0)

    if neck_ratio is not None:
        r = max(0.32, min(0.75, float(neck_ratio)))
        neck_y = int(round(y0 + bh * r))
    else:
        lo = max(y0 + 1, int(round(y0 + bh * 0.40)))
        hi = min(y1 - 1, int(round(y0 + bh * 0.68)))
        best_y = int(round(y0 + bh * 0.54))
        best_score = float("inf")
        for ry in range(lo, max(lo + 1, hi)):
            row_xs = np.where(alpha[ry] > 20)[0]
            if len(row_xs) < 6:
                continue
            span = float(row_xs[-1] - row_xs[0] + 1)
            # Mild prior toward 0.54 height so silhouettes stay balanced
            dist_pen = abs((ry - y0) / float(bh) - 0.54) * (x1 - x0) * 0.35
            score = span + dist_pen
            if score < best_score:
                best_score = score
                best_y = ry
        neck_y = best_y

    band_y0 = max(y0, neck_y - 4)
    band_y1 = min(y1, neck_y + 4)
    row_bool = alpha[neck_y] > 20
    runs = []
    cx_start = None
    for rx in range(w):
        if row_bool[rx] and cx_start is None:
            cx_start = rx
        elif not row_bool[rx] and cx_start is not None:
            runs.append((cx_start, rx - 1))
            cx_start = None
    if cx_start is not None:
        runs.append((cx_start, w - 1))
    if runs:
        from collections import deque as _deque

        # Choose the neck run connected to the largest opaque component above neck_y (always the head, never a side tail!)
        best_run = runs[0]
        best_area = -1
        mid_x = (x0 + x1) * 0.5
        seen_above = np.zeros((neck_y + 1, w), dtype=bool)
        for rl, rr in runs:
            q_r = _deque()
            area = 0
            for sx in range(rl, rr + 1):
                if alpha[neck_y, sx] > 20 and not seen_above[neck_y, sx]:
                    seen_above[neck_y, sx] = True
                    q_r.append((neck_y, sx))
            while q_r:
                cy_r, cx_r = q_r.popleft()
                area += 1
                for dy_r, dx_r in ((-1, 0), (0, -1), (0, 1)):
                    ny_r, nx_r = cy_r + dy_r, cx_r + dx_r
                    if 0 <= ny_r <= neck_y and 0 <= nx_r < w and not seen_above[ny_r, nx_r] and alpha[ny_r, nx_r] > 20:
                        seen_above[ny_r, nx_r] = True
                        q_r.append((ny_r, nx_r))
            if area > best_area or (
                area == best_area and abs(((rl + rr) * 0.5) - mid_x) < abs(((best_run[0] + best_run[1]) * 0.5) - mid_x)
            ):
                best_area = area
                best_run = (rl, rr)
        neck_x = float((best_run[0] + best_run[1]) * 0.5)
    else:
        band_xs = np.where(alpha[band_y0:band_y1] > 20)[1]
        neck_x = float(band_xs.mean()) if len(band_xs) > 0 else float((x0 + x1) * 0.5)
    return (x0, y0, x1, y1), neck_y, neck_x


def _slice_two_piece_rgba(pil_img, bbox, neck_y, neck_x, overlap_px=12, feather_px=10):
    """Split an RGBA bust image into torso & head crops without capturing detached side appendages (e.g. tails)."""
    from collections import deque
    import numpy as np

    arr = np.array(pil_img.convert("RGBA"), dtype=np.float32)
    h, w = arr.shape[:2]
    alpha_mask = arr[..., 3] > 20
    x0, y0, x1, y1 = bbox
    pad = 8
    tx0, tx1 = max(0, x0 - pad), min(w, x1 + pad)
    ty0, ty1 = max(0, neck_y - overlap_px), min(h, y1 + pad)
    hx0, hx1 = max(0, x0 - pad), min(w, x1 + pad)
    hy0, hy1 = max(0, y0 - pad), min(h, neck_y + overlap_px)

    # Find contiguous opaque horizontal neck band containing neck_x at neck_y
    ny_c = max(0, min(h - 1, int(neck_y)))
    nx_c = max(0, min(w - 1, int(round(neck_x))))
    row = alpha_mask[ny_c]
    if not row[nx_c]:
        nz = np.where(row)[0]
        if len(nz) > 0:
            nx_c = int(nz[np.argmin(np.abs(nz - nx_c))])
    left = nx_c
    while left > 0 and row[left - 1]:
        left -= 1
    right = nx_c
    while right < w - 1 and row[right + 1]:
        right += 1

    # Flood-fill connected pixels above (and slightly into) the neck cut from the neck band
    head_keep = np.zeros((h, w), dtype=bool)
    cut_bottom = min(h - 1, ny_c + max(0, int(overlap_px)))
    q = deque()
    for sx in range(left, right + 1):
        if alpha_mask[ny_c, sx] and not head_keep[ny_c, sx]:
            head_keep[ny_c, sx] = True
            q.append((ny_c, sx))
    while q:
        cy, cx = q.popleft()
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny <= cut_bottom and 0 <= nx < w and not head_keep[ny, nx] and alpha_mask[ny, nx]:
                if ny > ny_c and not (left - overlap_px <= nx <= right + overlap_px):
                    continue
                head_keep[ny, nx] = True
                q.append((ny, nx))

    torso_arr = arr.copy()
    head_arr = arr.copy()
    # Keep detached appendages rising above neck_y (like Kit's tail!) 100% on torso
    if head_keep.any():
        head_arr[~head_keep, 3] = 0.0
        # Crop torso cleanly below neck_y except pixels NOT belonging to head component
        torso_cut = np.zeros((h, w), dtype=bool)
        torso_cut[: max(0, ny_c - overlap_px), :] = head_keep[: max(0, ny_c - overlap_px), :]
        torso_arr[torso_cut, 3] = 0.0

    # Expand torso top edge to include any tall appendage (tail) above ty0
    detached_above = alpha_mask & (~head_keep)
    if detached_above.any():
        det_ys = np.where(detached_above)[0]
        ty0 = max(0, min(ty0, int(det_ys.min()) - pad))

    torso = torso_arr[ty0:ty1, tx0:tx1].copy()
    head = head_arr[hy0:hy1, hx0:hx1].copy()

    # Soft feather along top edge of torso overlap ONLY inside neck span so tails stay sharp!
    f = max(2, int(feather_px))
    ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, f, dtype=np.float32))
    neck_band_start_y = max(0, ny_c - overlap_px - ty0)
    neck_band_end_y = min(torso.shape[0], neck_band_start_y + f)
    nb_x0 = max(0, left - tx0)
    nb_x1 = min(torso.shape[1], right + 1 - tx0)
    if neck_band_end_y > neck_band_start_y and nb_x1 > nb_x0:
        span_h = neck_band_end_y - neck_band_start_y
        torso[neck_band_start_y:neck_band_end_y, nb_x0:nb_x1, 3] *= ramp[:span_h, None]

    # Soft feather along bottom edge of head overlap for hinged paper seam
    if head.shape[0] > f:
        head[-f:, :, 3] *= ramp[::-1, None]

    torso_im = Image.fromarray(np.clip(torso, 0, 255).astype(np.uint8), mode="RGBA")
    head_im = Image.fromarray(np.clip(head, 0, 255).astype(np.uint8), mode="RGBA")
    tw, th = max(1, torso_im.width), max(1, torso_im.height)
    hw, hh = max(1, head_im.width), max(1, head_im.height)
    meta = {
        "neck_in_torso": [max(0.0, min(1.0, (neck_x - tx0) / float(tw))), max(0.0, min(1.0, (neck_y - ty0) / float(th)))],
        "neck_in_head": [max(0.0, min(1.0, (neck_x - hx0) / float(hw))), max(0.0, min(1.0, (neck_y - hy0) / float(hh)))],
        "torso_size": (tw, th),
        "head_size": (hw, hh),
    }
    return torso_im, head_im, meta


def slice_sprite_into_paper_doll(
    pack_dir,
    out_dir=None,
    joint_pin="brass_brad",
    neck_ratio=None,
    overlap_px=12,
):
    """Auto-slice a single-image bust sprite pack into editable cutout PNGs + rig.json."""
    import numpy as np

    src_dir = Path(pack_dir)
    dst_dir = Path(out_dir) if out_dir is not None else src_dir
    parts_dir = dst_dir / "rig_parts"
    parts_dir.mkdir(parents=True, exist_ok=True)

    idle_path = src_dir / "idle.png"
    if not idle_path.is_file():
        raise FileNotFoundError(f"Cannot slice paper-doll rig: missing {idle_path}")

    with Image.open(idle_path) as im:
        idle_rgba = im.convert("RGBA")
        arr = np.array(idle_rgba, dtype=np.uint8)
        canvas_w, canvas_h = idle_rgba.size

    bbox, neck_y, neck_x = _detect_neck_cut(arr, neck_ratio=neck_ratio)
    torso_im, head_idle_im, meta = _slice_two_piece_rgba(
        idle_rgba, bbox, neck_y, neck_x, overlap_px=overlap_px
    )
    torso_path = parts_dir / "torso.png"
    head_idle_path = parts_dir / "head_idle.png"
    torso_im.save(torso_path, format="PNG")
    head_idle_im.save(head_idle_path, format="PNG")

    state_files = {"idle": "rig_parts/head_idle.png"}
    states_sliced = ["idle"]
    for st in ALL_SPRITE_STATES:
        if st == "idle":
            continue
        cand = src_dir / f"{st}.png"
        if cand.is_file():
            with Image.open(cand) as sim:
                s_rgba = sim.convert("RGBA")
                if s_rgba.size != (canvas_w, canvas_h):
                    s_rgba = s_rgba.resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)
                _t, h_im, _m = _slice_two_piece_rgba(
                    s_rgba, bbox, neck_y, neck_x, overlap_px=overlap_px
                )
            out_h = parts_dir / f"head_{st}.png"
            h_im.save(out_h, format="PNG")
            state_files[st] = f"rig_parts/head_{st}.png"
            states_sliced.append(st)

    pin = joint_pin if joint_pin in VALID_JOINT_PINS else "brass_brad"
    rig_doc = {
        "name": f"{dst_dir.name} Cutout Rig",
        "joint_pin": pin,
        "canvas_size": [canvas_w, canvas_h],
        "parts": [
            {
                "id": "torso",
                "file": "rig_parts/torso.png",
                "parent": None,
                "pivot": [0.5, 1.0],
                "attach": [0.5, 1.0],
                "z": 0,
                "motion": "breathe",
                "amp": 0.02,
                "freq": 2.0,
                "phase": 0.0,
                "step_hz": 8.0,
                "joint_pin": "none",
                "base_w": meta["torso_size"][0],
                "base_h": meta["torso_size"][1],
            },
            {
                "id": "head",
                "file": "rig_parts/head_idle.png",
                "state_files": state_files,
                "parent": "torso",
                "pivot": [round(meta["neck_in_head"][0], 4), round(meta["neck_in_head"][1], 4)],
                "attach": [round(meta["neck_in_torso"][0], 4), round(meta["neck_in_torso"][1], 4)],
                "z": 10,
                "motion": "head_bob",
                "amp": 0.085,
                "freq": 2.4,
                "phase": 0.0,
                "step_hz": 8.0,
                "joint_pin": pin,
                "base_w": meta["head_size"][0],
                "base_h": meta["head_size"][1],
            },
        ],
    }
    rig_path = dst_dir / "rig.json"
    rig_path.write_text(json.dumps(rig_doc, indent=2) + "\n", encoding="utf-8")
    return {
        "rig_path": rig_path,
        "parts_dir": parts_dir,
        "neck_y": int(neck_y),
        "parts": rig_doc["parts"],
        "states_sliced": states_sliced,
    }


def compute_rig_transforms(
    rig,
    state_machine,
    elapsed_s=None,
    mechanical=False,
    target_w=None,
    target_h=None,
    anchor_x=0.0,
    anchor_y=0.0,
):
    """Solve hierarchical parent->child world transforms for a cutout paper-doll / mechanical rig."""
    if not isinstance(rig, dict) or not rig.get("parts"):
        return []

    t_now = float(state_machine.elapsed_s if elapsed_s is None else elapsed_s)
    mood = getattr(state_machine, "mood", "idle") or "idle"
    speaking = bool(getattr(state_machine, "speaking", False))
    mouth_open = bool(getattr(state_machine, "talk_mouth_open", False))
    state_key = state_machine.current_frame_key() if hasattr(state_machine, "current_frame_key") else mood

    cw, ch = rig.get("canvas_size") or (256.0, 256.0)
    fit_scale = 1.0
    if target_w and target_h and cw > 1.0 and ch > 1.0:
        fit_scale = min(float(target_w) / float(cw), float(target_h) / float(ch))

    parts_by_id = {p["id"]: p for p in rig["parts"]}
    solved = {}
    visiting = set()

    def _quantized_time(part):
        hz = 5.0 if mechanical else max(2.0, float(part.get("step_hz", 8.0) or 8.0))
        raw = t_now * hz
        tick = math.floor(raw)
        sub = raw - tick
        qt = tick / hz
        recoil = math.exp(-sub * 8.0) * math.sin(sub * 18.0) * 0.028 if mechanical else 0.0
        return qt, tick, recoil

    def _local_motion(part):
        mot = part.get("motion", "breathe")
        amp = float(part.get("amp", 0.06))
        freq = float(part.get("freq", 2.0))
        phase = float(part.get("phase", 0.0))
        qt, tick, recoil = _quantized_time(part)
        mood_mul = 1.35 if mood in ("happy", "alert") else (0.55 if mood == "sleepy" else 1.0)
        dy = 0.0
        ang = 0.0
        sx = 1.0
        sy = 1.0
        if mot == "stand":
            dy = 0.0
            ang = 0.0
        elif mot == "torso_slide":
            dy = math.sin(qt * freq + phase) * 3.8 * mood_mul
            ang = math.sin(qt * freq * 0.5 + phase) * amp * 0.35
        elif mot == "breathe":
            dy = math.sin(qt * freq + phase) * 2.4 * mood_mul
            ang = math.sin(qt * freq * 0.65 + phase) * amp * 0.4 + recoil * 0.35
            sy = 1.0 + math.sin(qt * freq + phase) * 0.018
            sx = 1.0 - math.sin(qt * freq + phase) * 0.010
        elif mot == "head_bob":
            ang = math.sin(qt * freq + phase) * amp * mood_mul + recoil
            if speaking:
                ang += (0.09 if mouth_open else -0.04)
                dy = (-3.5 if mouth_open else 1.0) * fit_scale
            elif mood == "thinking":
                ang += 0.09
            elif mood == "sleepy":
                ang -= 0.11
        elif mot in ("arm_wave", "pendulum"):
            ang = math.sin(qt * freq * 1.3 + phase) * amp * mood_mul + recoil * 1.2
        elif mot == "tail_wag":
            ang = math.sin(qt * freq * (2.1 if mood == "happy" else 1.2) + phase) * amp * mood_mul + recoil
        elif mot == "jaw_flap":
            if speaking and mouth_open:
                dy = 5.0 * fit_scale
                ang = amp * 0.8
        elif mot == "gear_spin":
            # Crisp ratchet rotation
            step_ang = (math.pi / 12.0) * (1.0 if phase >= 0.0 else -1.0)
            ang = tick * step_ang * (0.6 + freq * 0.25) + recoil * 1.6
        return dy, ang, sx, sy

    def _solve(pid):
        if pid in solved:
            return solved[pid]
        if pid in visiting or pid not in parts_by_id:
            return None
        visiting.add(pid)
        part = parts_by_id[pid]
        w_px = float(part["base_w"]) * fit_scale * float(part.get("scale", 1.0) or 1.0)
        h_px = float(part["base_h"]) * fit_scale * float(part.get("scale", 1.0) or 1.0)
        piv_x = float(part["pivot"][0]) * w_px
        piv_y = float(part["pivot"][1]) * h_px
        dy, l_ang, sx, sy = _local_motion(part)

        parent_id = part.get("parent")
        parent_tr = _solve(parent_id) if parent_id else None
        if parent_tr is None:
            wx = float(anchor_x) + float(getattr(state_machine, "shake_x", 0.0))
            wy = float(anchor_y) + float(getattr(state_machine, "bounce_y", 0.0)) + dy
            w_ang = l_ang
        else:
            p_part = parts_by_id[parent_id]
            ax_local = float(part["attach"][0]) * parent_tr["w"] - parent_tr["pivot_x"]
            ay_local = float(part["attach"][1]) * parent_tr["h"] - parent_tr["pivot_y"]
            ca = math.cos(parent_tr["angle_rad"])
            sa = math.sin(parent_tr["angle_rad"])
            wx = parent_tr["x"] + ax_local * ca - ay_local * sa
            wy = parent_tr["y"] + ax_local * sa + ay_local * ca + dy
            w_ang = parent_tr["angle_rad"] + l_ang

        sf = part.get("state_files") or {}
        active_file = sf.get(state_key) or sf.get(mood) or sf.get("idle") or part["file"]
        raw_pin = part.get("joint_pin", "none")
        if mechanical and parent_id is not None and raw_pin in ("none", "brass_brad"):
            eff_pin = "clockwork_gear"
        else:
            eff_pin = raw_pin

        res = {
            "id": pid,
            "x": wx,
            "y": wy,
            "angle_rad": w_ang,
            "scale_x": sx,
            "scale_y": sy,
            "w": w_px,
            "h": h_px,
            "pivot_x": piv_x,
            "pivot_y": piv_y,
            "pin_x": wx,
            "pin_y": wy,
            "joint_pin": eff_pin,
            "z": int(part.get("z", 0)),
            "active_file": active_file,
            "state_key": state_key,
        }
        visiting.discard(pid)
        solved[pid] = res
        return res

    for p in rig["parts"]:
        _solve(p["id"])
    return sorted(solved.values(), key=lambda d: (d["z"], d["id"]))


def create_pngtuber_canvas(pack, state_machine, decor_stage=None, room_stage=None):
    """Build a GTK3 DrawingArea rendering the PNGTuber with Cairo bounce/squash-stretch, decor, & optional Room Stage."""
    import cairo
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, Gtk

    class _PngTuberCanvas(Gtk.DrawingArea):
        def __init__(self, initial_pack, sm, stage=None, r_stage=None):
            super().__init__()
            self.sm = sm
            self.pack = initial_pack
            self.decor_stage = stage
            self.room_stage = r_stage
            self.pixbufs = {}
            self._base_pil_frames = {}
            self._fx_pb_cache = {}
            self.sprite_fx = "none"
            self.sprite_fx_speed = 1.0
            self.stage_frame = "none"
            self._roam_stage_active = False
            self._roam_stage_span_x = 280.0
            self._roam_offset_x = 0.0
            self._roam_offset_y = 0.0
            self._roam_facing = 1
            self._roam_walk_phase = 0.0
            self._decor_pb_cache = {}
            self._styled_furn_cache = {}
            self._mesh3d_cache = {}
            self._rig_pb_cache = {}
            self._auto_rig = None
            self._auto_rig_pils = {}
            self._last_has_decor = False
            self._current_pack_dir = None
            self.accessory_id = ""
            self.placeholder_badge = ""
            self.context_variant = ""
            from .sprite_engines import create_sprite_engine

            self._sprite_engine = create_sprite_engine(getattr(sm, "motion_style", "smooth"))
            self._audio_monitor = None
            self._bridge_live_states = None
            self._last_mascot_head_rect = None
            self._load_pixbufs(initial_pack)
            self.add_events(
                Gdk.EventMask.POINTER_MOTION_MASK
                | Gdk.EventMask.BUTTON_PRESS_MASK
                | Gdk.EventMask.BUTTON_RELEASE_MASK
            )
            self.connect("motion-notify-event", self._on_pointer_motion)
            self.connect("button-release-event", self._on_pointer_release)
            self.connect("draw", self._on_draw)

        def set_bridge_live_states(self, states_dict):
            self._bridge_live_states = states_dict if isinstance(states_dict, dict) else None

        def get_mascot_head_rect(self):
            return self._last_mascot_head_rect

        def handle_room_press(self, x, y, shift_held=False):
            if self.room_stage is not None and self.room_stage.enabled:
                if self.room_stage.on_pointer_press(x, y, shift_held=shift_held):
                    self.queue_draw()
                    return True
            return False

        def handle_room_double_click(self, x, y):
            if self.room_stage is not None and self.room_stage.enabled and self.room_stage.design_mode:
                res = self.room_stage.on_pointer_double_click(x, y)
                if res is not None:
                    self.queue_draw()
                return res
            return None

        def clear_room_hover(self):
            if self.room_stage is not None and hasattr(self.room_stage, "clear_hover"):
                if self.room_stage.clear_hover():
                    self.queue_draw()

        def handle_room_motion(self, x, y):
            if self.room_stage is not None and self.room_stage.enabled:
                if self.room_stage.on_pointer_motion(x, y):
                    if self.room_stage.gaze_target_norm is not None:
                        self.set_look_target(*self.room_stage.gaze_target_norm)
                    self.queue_draw()
                    return True
            return False

        def handle_room_release(self, x=None, y=None):
            if self.room_stage is not None and self.room_stage.enabled:
                if self.room_stage.on_pointer_release(x, y):
                    self.queue_draw()
                    return True
            return False

        def _on_pointer_release(self, _widget, event):
            return self.handle_room_release(event.x, event.y)

        def _on_pointer_motion(self, _widget, event):
            if self.handle_room_motion(event.x, event.y):
                return True
            if self.room_stage is not None and self.room_stage.enabled and hasattr(self.room_stage, "on_hover"):
                prev_h = self.room_stage.hovered_prop
                prev_e = self.room_stage.hovering_empty
                new_h = self.room_stage.on_hover(
                    event.x, event.y, live_states=getattr(self, "_bridge_live_states", None)
                )
                if (new_h != prev_h) or (self.room_stage.hovering_empty != prev_e):
                    self.queue_draw()
            alloc = self.get_allocation()
            if alloc.width > 2 and alloc.height > 2:
                nx = (event.x - alloc.width * 0.5) / max(1.0, alloc.width * 0.5)
                ny = (event.y - alloc.height * 0.5) / max(1.0, alloc.height * 0.5)
                self.set_look_target(nx, ny)
            return False

        def set_look_target(self, nx, ny):
            self._look_target = (float(nx or 0.0), float(ny or 0.0))
            if getattr(self, "_sprite_engine", None) is not None and hasattr(self._sprite_engine, "set_look_target"):
                self._sprite_engine.set_look_target(nx, ny)

        def set_accessory(self, accessory_id="", badge_label=""):
            clean_acc = str(accessory_id or "").strip().lower()
            if clean_acc not in ACCESSORY_CATALOG:
                clean_acc = ""
            self.accessory_id = clean_acc
            self.placeholder_badge = str(badge_label or "").strip().upper()[:12]
            self.queue_draw()

        def set_stage_frame(self, frame_id="none"):
            clean = (frame_id or "none").strip().lower()
            if clean not in STAGE_FRAMES:
                clean = "none"
            if clean != self.stage_frame:
                self.stage_frame = clean
                self.refresh_canvas_size()
                self.queue_draw()

        def set_audio_monitor(self, monitor):
            self._audio_monitor = monitor
            eng = getattr(self, "_sprite_engine", None)
            if eng is not None and callable(getattr(eng, "set_audio_monitor", None)):
                eng.set_audio_monitor(monitor)

        def set_motion_style(self, style_id="smooth"):
            from .sprite_engines import create_sprite_engine

            clean = (style_id or "smooth").strip().lower()
            if hasattr(self.sm, "set_motion_style"):
                clean = self.sm.set_motion_style(clean)
            self._sprite_engine = create_sprite_engine(clean)
            if getattr(self, "_current_pack_dir", None) is not None and hasattr(self._sprite_engine, "configure"):
                self._sprite_engine.configure({"pack_dir": str(self._current_pack_dir)})
            if getattr(self, "_audio_monitor", None) is not None and callable(
                getattr(self._sprite_engine, "set_audio_monitor", None)
            ):
                self._sprite_engine.set_audio_monitor(self._audio_monitor)
            self.queue_draw()

        def step_engine(self, dt):
            if getattr(self, "_sprite_engine", None) is not None:
                rig = self.pack.get("rig") or self._auto_rig
                self._sprite_engine.step(dt, self.sm, rig=rig)

        def inject_window_motion(self, dx, dy, dt=0.033):
            if getattr(self, "_sprite_engine", None) is not None:
                self._sprite_engine.inject_motion(dx, dy, dt=dt)

        def poke_puppet(self, fx=0.0, fy=-110.0):
            if hasattr(self.sm, "poke_impulse"):
                self.sm.poke_impulse(fx=fx, fy=fy)
            if getattr(self, "_sprite_engine", None) is not None:
                self._sprite_engine.poke(fx=fx, fy=fy)
            self.queue_draw()

        def set_sprite_fx(self, fx_id="none", speed=1.0, intensity=1.0):
            fx = (fx_id or "none").strip().lower()
            if fx not in SPRITE_FX_CATALOG:
                fx = "none"
            spd = max(0.1, min(4.0, float(speed or 1.0)))
            intens = max(0.15, min(1.5, float(intensity if intensity is not None else 1.0)))
            cur_i = float(getattr(self, "sprite_fx_intensity", 1.0))
            if fx != self.sprite_fx or abs(spd - self.sprite_fx_speed) > 1e-3 or abs(intens - cur_i) > 1e-3:
                self.sprite_fx = fx
                self.sprite_fx_speed = spd
                self.sprite_fx_intensity = intens
                self._fx_pb_cache.clear()
                self.queue_draw()

        def set_context_variant(self, variant_id=""):
            clean = str(variant_id or "").strip().lower()
            if clean != getattr(self, "context_variant", ""):
                self.context_variant = clean
                self._fx_pb_cache.clear()
                self.queue_draw()

        def configure_motion_engine(self, params=None):
            eng = getattr(self, "_sprite_engine", None)
            if eng is not None and hasattr(eng, "configure"):
                eng.configure(params or {})
                self.queue_draw()

        def trigger_paper_flip(self, turns=1.0):
            eng = getattr(self, "_sprite_engine", None)
            if eng is not None and hasattr(eng, "trigger_spin"):
                eng.trigger_spin(turns=turns)
                self.queue_draw()

        def _pixbuf_to_pil_rgba(self, pb):
            w = pb.get_width()
            h = pb.get_height()
            stride = pb.get_rowstride()
            n_ch = pb.get_n_channels()
            raw = pb.get_pixels()
            arr = __import__("numpy").frombuffer(raw, dtype="uint8")
            rows = arr[: h * stride].reshape(h, stride)[:, : w * n_ch].reshape(h, w, n_ch)
            if n_ch == 4:
                return Image.fromarray(rows.copy(), mode="RGBA")
            return Image.fromarray(rows.copy(), mode="RGB").convert("RGBA")

        def _pil_rgba_to_pixbuf(self, pil_img):
            from gi.repository import GLib

            rgba = pil_img.convert("RGBA")
            w, h = rgba.size
            data = rgba.tobytes()
            gbytes = GLib.Bytes.new(data)
            return GdkPixbuf.Pixbuf.new_from_bytes(
                gbytes,
                GdkPixbuf.Colorspace.RGB,
                True,
                8,
                w,
                h,
                w * 4,
            )

        def _get_fx_pixbuf(self, key, pb):
            if self.sprite_fx == "none":
                return pb
            buckets = 24
            phase = (self.sm.elapsed_s * 0.16 * self.sprite_fx_speed) % 1.0
            b_idx = int(phase * buckets) % buckets
            intens = float(getattr(self, "sprite_fx_intensity", 1.0))
            ckey = (key, self.sprite_fx, b_idx, round(intens, 2))
            cached = self._fx_pb_cache.get(ckey)
            if cached is not None:
                return cached
            pil_base = self._base_pil_frames.get(key)
            if pil_base is None:
                pil_base = self._pixbuf_to_pil_rgba(pb)
                self._base_pil_frames[key] = pil_base
            fx_pil = apply_sprite_fx_rgba(pil_base, self.sprite_fx, phase=b_idx / float(buckets), intensity=intens)
            fx_pb = self._pil_rgba_to_pixbuf(fx_pil)
            if len(self._fx_pb_cache) > 180:
                self._fx_pb_cache.clear()
            self._fx_pb_cache[ckey] = fx_pb
            return fx_pb

        def set_roam_stage(self, active=False, span_x=280.0):
            en = bool(active)
            span = max(80.0, float(span_x or 280.0))
            changed = (en != self._roam_stage_active) or (abs(span - self._roam_stage_span_x) > 1.0)
            self._roam_stage_active = en
            self._roam_stage_span_x = span
            if not en:
                self._roam_offset_x = 0.0
                self._roam_offset_y = 0.0
                self._roam_facing = 1
                self._roam_walk_phase = 0.0
            if changed:
                self.refresh_canvas_size()
                self.queue_draw()
            return changed

        def set_roam_offset(self, dx=0.0, dy=0.0, facing=1, walking=False, dt=0.033):
            self._roam_offset_x = float(dx or 0.0)
            self._roam_offset_y = float(dy or 0.0)
            self._roam_facing = -1 if int(facing or 1) < 0 else 1
            if walking:
                self._roam_walk_phase = (self._roam_walk_phase + float(dt or 0.033) * 8.5) % math.tau
            else:
                self._roam_walk_phase = 0.0

        def refresh_canvas_size(self):
            dw, dh = self.pack["display_size"]
            has_room = bool(self.room_stage is not None and self.room_stage.enabled)
            has_decor = bool(self.decor_stage and self.decor_stage.has_active_decor())
            has_stage = self.stage_frame in ("desk", "portal", "line")
            extra_roam = int(self._roam_stage_span_x) if (self._roam_stage_active and not has_room) else 0
            if has_room:
                target_w, target_h = max(360, dw + 168), max(296, dh + 96)
            elif has_decor:
                target_w, target_h = dw + 116 + extra_roam, dh + 42
            elif has_stage:
                target_w, target_h = dw + 40 + extra_roam, dh + 36
            else:
                target_w, target_h = dw + extra_roam, dh + 28
            self.set_size_request(target_w, target_h)
            cur_mode = (has_room, has_decor or has_stage, bool(self._roam_stage_active))
            changed = cur_mode != self._last_has_decor
            self._last_has_decor = cur_mode
            return changed

        def clear_furniture_style_cache(self):
            self._decor_pb_cache.clear()
            self._styled_furn_cache.clear()

        def _get_cached_styled_pixbuf(self, path, size_px, style_id="clean"):
            if not path:
                return None
            st = str(style_id or "clean").strip().lower()
            if st in ("", "clean", "none", "auto"):
                return self._get_cached_pixbuf(path, size_px)
            sz = max(12, int(round(size_px)))
            try:
                mtime_ns = Path(path).stat().st_mtime_ns
            except OSError:
                mtime_ns = 0
            key = (str(path), sz, st, mtime_ns)
            if key in self._styled_furn_cache:
                return self._styled_furn_cache[key]
            try:
                with Image.open(str(path)) as raw:
                    im = raw.convert("RGBA")
                    im.thumbnail((sz, sz), Image.Resampling.LANCZOS)
                    styled = apply_furniture_style_pil(im, st)
                raw_bytes = styled.tobytes()
                pb = GdkPixbuf.Pixbuf.new_from_bytes(
                    GLib.Bytes.new(raw_bytes),
                    GdkPixbuf.Colorspace.RGB,
                    True,
                    8,
                    styled.width,
                    styled.height,
                    styled.width * 4,
                )
            except Exception:
                pb = self._get_cached_pixbuf(path, size_px)
            if len(self._styled_furn_cache) > 96:
                self._styled_furn_cache.clear()
            self._styled_furn_cache[key] = pb
            return pb

        def _get_cached_pixbuf(self, path, size_px):
            if not path:
                return None
            sz = max(12, int(round(size_px)))
            key = (str(path), sz)
            if key in self._decor_pb_cache:
                return self._decor_pb_cache[key]
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), sz, sz, True)
            except Exception:
                pb = None
            if len(self._decor_pb_cache) > 96:
                self._decor_pb_cache.clear()
            self._decor_pb_cache[key] = pb
            return pb

        def _load_pixbufs(self, new_pack):
            self.pack = new_pack
            if hasattr(self.sm, "apply_pack"):
                self.sm.apply_pack(new_pack)
            dw, dh = new_pack["display_size"]
            loaded = {}
            for key, path in new_pack["states"].items():
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    str(path), dw, dh, True
                )
                loaded[key] = pb
            avail_st = set(new_pack.get("available_states") or ())
            if "sleepy" not in avail_st and new_pack["states"].get("idle"):
                try:
                    with Image.open(new_pack["states"]["idle"]) as _base_im:
                        _drowsy = _synthesize_drowsy_pil(_base_im.resize((dw, dh), Image.LANCZOS))
                        _raw_bytes = _drowsy.tobytes()
                        loaded["sleepy"] = GdkPixbuf.Pixbuf.new_from_bytes(
                            GLib.Bytes.new(_raw_bytes),
                            GdkPixbuf.Colorspace.RGB,
                            True,
                            8,
                            _drowsy.width,
                            _drowsy.height,
                            _drowsy.width * 4,
                        )
                except Exception:
                    pass
            if "asleep" not in avail_st and "sleepy" in loaded:
                loaded["asleep"] = loaded["sleepy"]
            self.pixbufs = loaded
            self._base_pil_frames.clear()
            self._fx_pb_cache.clear()
            self._rig_pb_cache.clear()
            self._auto_rig = None
            self._auto_rig_pils.clear()
            if getattr(self, "_sprite_engine", None) is not None:
                self._sprite_engine.reset()
            pdir = new_pack.get("pack_dir")
            self._current_pack_dir = Path(pdir) if pdir else None
            if (
                self._current_pack_dir is not None
                and getattr(self, "_sprite_engine", None) is not None
                and hasattr(self._sprite_engine, "configure")
            ):
                self._sprite_engine.configure({"pack_dir": str(self._current_pack_dir)})
            self.refresh_canvas_size()

        def _ensure_in_memory_rig(self):
            if self.pack.get("rig"):
                return self.pack["rig"], False
            if self._auto_rig is not None:
                return self._auto_rig, True
            idle_pb = self.pixbufs.get("idle")
            if idle_pb is None:
                return None, True
            import numpy as np

            idle_pil = self._pixbuf_to_pil_rgba(idle_pb)
            arr = np.array(idle_pil, dtype=np.uint8)
            bbox, neck_y, neck_x = _detect_neck_cut(arr)
            torso_im, head_im, meta = _slice_two_piece_rgba(idle_pil, bbox, neck_y, neck_x, overlap_px=10)
            self._auto_rig_pils[("torso", "idle")] = torso_im
            self._auto_rig_pils[("head", "idle")] = head_im
            for st_k, spb in self.pixbufs.items():
                if st_k == "idle":
                    continue
                s_pil = self._pixbuf_to_pil_rgba(spb)
                if s_pil.size != idle_pil.size:
                    s_pil = s_pil.resize(idle_pil.size, Image.Resampling.LANCZOS)
                _t, sh_im, _m = _slice_two_piece_rgba(s_pil, bbox, neck_y, neck_x, overlap_px=10)
                self._auto_rig_pils[("head", st_k)] = sh_im
            cw, ch = idle_pil.size
            self._auto_rig = {
                "name": "Auto Cutout Rig",
                "joint_pin": "brass_brad",
                "canvas_size": (float(cw), float(ch)),
                "parts": [
                    {
                        "id": "torso",
                        "file": "__mem_torso__",
                        "state_files": {},
                        "parent": None,
                        "pivot": [0.5, 1.0],
                        "attach": [0.5, 1.0],
                        "z": 0,
                        "motion": "breathe",
                        "amp": 0.02,
                        "freq": 2.0,
                        "phase": 0.0,
                        "step_hz": 8.0,
                        "joint_pin": "none",
                        "base_w": float(meta["torso_size"][0]),
                        "base_h": float(meta["torso_size"][1]),
                    },
                    {
                        "id": "head",
                        "file": "__mem_head__",
                        "state_files": {},
                        "parent": "torso",
                        "pivot": [meta["neck_in_head"][0], meta["neck_in_head"][1]],
                        "attach": [meta["neck_in_torso"][0], meta["neck_in_torso"][1]],
                        "z": 10,
                        "motion": "head_bob",
                        "amp": 0.085,
                        "freq": 2.4,
                        "phase": 0.0,
                        "step_hz": 8.0,
                        "joint_pin": "brass_brad",
                        "base_w": float(meta["head_size"][0]),
                        "base_h": float(meta["head_size"][1]),
                    },
                ],
            }
            return self._auto_rig, True

        def _get_rig_part_pixbuf(self, part_tr, is_mem):
            pw = max(2, int(round(part_tr["w"])))
            ph = max(2, int(round(part_tr["h"])))
            if is_mem:
                st_k = part_tr["state_key"]
                pil = self._auto_rig_pils.get((part_tr["id"], st_k)) or self._auto_rig_pils.get((part_tr["id"], "idle"))
                if pil is None:
                    return None
                key = ("mem", part_tr["id"], st_k, pw, ph, self.sprite_fx)
                cached = self._rig_pb_cache.get(key)
                if cached is not None:
                    return cached
                scaled = pil.resize((pw, ph), Image.Resampling.LANCZOS) if pil.size != (pw, ph) else pil
                pb = self._pil_rgba_to_pixbuf(scaled)
                if len(self._rig_pb_cache) > 96:
                    self._rig_pb_cache.clear()
                self._rig_pb_cache[key] = pb
                return pb
            af = part_tr["active_file"]
            key = ("disk", str(af), pw, ph)
            if key in self._rig_pb_cache:
                return self._rig_pb_cache[key]
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(af), pw, ph, False)
            except Exception:
                pb = None
            if len(self._rig_pb_cache) > 96:
                self._rig_pb_cache.clear()
            self._rig_pb_cache[key] = pb
            return pb

        def _draw_joint_pin(self, cr, px, py, kind, angle_rad):
            if kind not in ("brass_brad", "clockwork_gear", "paper_tab"):
                return
            cr.save()
            cr.translate(px, py)
            if kind == "paper_tab":
                # Handcrafted cardstock pull-tab eyelet + slotted strip hint
                cr.rotate(angle_rad)
                cr.set_source_rgba(0.95, 0.91, 0.80, 0.96)
                cr.rectangle(-7.5, -3.2, 15.0, 6.4)
                cr.fill_preserve()
                cr.set_line_width(1.0)
                cr.set_source_rgba(0.36, 0.28, 0.20, 0.80)
                cr.stroke()
                cr.arc(0, 0, 2.3, 0, math.tau)
                cr.set_source_rgba(0.28, 0.20, 0.14, 0.85)
                cr.fill()
            elif kind == "brass_brad":
                # Metallic brass split-pin paper fastener
                grad = cairo.RadialGradient(-1.5, -1.5, 0.5, 0, 0, 6.2)
                grad.add_color_stop_rgba(0.0, 1.0, 0.94, 0.68, 0.98)
                grad.add_color_stop_rgba(0.65, 0.80, 0.60, 0.22, 0.98)
                grad.add_color_stop_rgba(1.0, 0.42, 0.28, 0.08, 0.98)
                cr.set_source(grad)
                cr.arc(0, 0, 6.0, 0, math.tau)
                cr.fill_preserve()
                cr.set_line_width(1.1)
                cr.set_source_rgba(0.28, 0.18, 0.05, 0.95)
                cr.stroke()
                # Subtle brad split line
                cr.rotate(angle_rad)
                cr.set_line_width(0.9)
                cr.set_source_rgba(0.32, 0.22, 0.08, 0.65)
                cr.move_to(-3.5, 0.0)
                cr.line_to(3.5, 0.0)
                cr.stroke()
            else:
                # Ticking brass 8-tooth clockwork cogwheel joint
                cr.rotate(math.floor(self.sm.elapsed_s * 5.0) * (math.pi / 12.0))
                cr.set_source_rgba(0.78, 0.60, 0.26, 0.96)
                for i in range(8):
                    cr.save()
                    cr.rotate(i * (math.tau / 8.0))
                    cr.rectangle(-1.8, -9.2, 3.6, 3.2)
                    cr.fill()
                    cr.restore()
                cr.arc(0, 0, 6.8, 0, math.tau)
                cr.fill_preserve()
                cr.set_line_width(1.1)
                cr.set_source_rgba(0.30, 0.20, 0.07, 0.95)
                cr.stroke()
                cr.arc(0, 0, 2.5, 0, math.tau)
                cr.set_source_rgba(0.22, 0.16, 0.10, 0.95)
                cr.fill()
            cr.restore()

        def reload_pack(self, new_pack):
            self.context_variant = ""
            self._load_pixbufs(new_pack)
            self.queue_draw()

        def _draw_rounded_rect(self, cr, x, y, w, h, r):
            r = min(r, w / 2.0, h / 2.0)
            cr.new_sub_path()
            cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
            cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
            cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
            cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()

        def _draw_charm(self, cr, item):
            cx, cy = item["x"], item["y"]
            sz = item["size"]
            pb = self._get_cached_pixbuf(item.get("asset_path"), sz)
            if pb is not None:
                cr.save()
                cr.translate(cx - pb.get_width() / 2.0, cy - pb.get_height() / 2.0)
                Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
                cr.paint()
                cr.restore()
                return

            cid = item["id"]
            r, g, b = item.get("rgb", (0.8, 0.85, 1.0))
            cr.save()
            cr.translate(cx, cy)
            # Soft glow halo behind charm
            grad = cairo.RadialGradient(0, 0, 1, 0, 0, sz * 0.72)
            grad.add_color_stop_rgba(0.0, r, g, b, 0.42)
            grad.add_color_stop_rgba(1.0, r, g, b, 0.0)
            cr.set_source(grad)
            cr.arc(0, 0, sz * 0.72, 0, math.tau)
            cr.fill()

            cr.set_line_width(1.6)
            cr.set_source_rgba(0.12, 0.14, 0.20, 0.92)
            if cid == "nano_banana":
                cr.rotate(-0.35)
                cr.move_to(-sz * 0.34, sz * 0.18)
                cr.curve_to(-sz * 0.10, sz * 0.42, sz * 0.28, sz * 0.28, sz * 0.36, -sz * 0.24)
                cr.curve_to(sz * 0.16, sz * 0.06, -sz * 0.10, sz * 0.10, -sz * 0.34, sz * 0.18)
                cr.close_path()
                cr.set_source_rgba(1.0, 0.88, 0.24, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.45, 0.30, 0.05, 0.95)
                cr.stroke()
            elif cid == "qbist_prism":
                cr.move_to(0, -sz * 0.42)
                cr.line_to(sz * 0.34, 0)
                cr.line_to(0, sz * 0.42)
                cr.line_to(-sz * 0.34, 0)
                cr.close_path()
                cr.set_source_rgba(r, g, b, 0.94)
                cr.fill_preserve()
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.9)
                cr.stroke()
            elif cid == "magic_wand":
                for pts in ((0, -sz * 0.44), (sz * 0.12, -sz * 0.12), (sz * 0.44, 0),
                            (sz * 0.12, sz * 0.12), (0, sz * 0.44), (-sz * 0.12, sz * 0.12),
                            (-sz * 0.44, 0), (-sz * 0.12, -sz * 0.12)):
                    if pts == (0, -sz * 0.44):
                        cr.move_to(*pts)
                    else:
                        cr.line_to(*pts)
                cr.close_path()
                cr.set_source_rgba(r, g, b, 0.96)
                cr.fill_preserve()
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.92)
                cr.stroke()
            elif cid == "depot_gear":
                cr.set_source_rgba(r, g, b, 0.95)
                for i in range(6):
                    ang = i * (math.tau / 6.0)
                    cr.save()
                    cr.rotate(ang)
                    cr.rectangle(-sz * 0.10, -sz * 0.40, sz * 0.20, sz * 0.18)
                    cr.fill()
                    cr.restore()
                cr.arc(0, 0, sz * 0.28, 0, math.tau)
                cr.fill_preserve()
                cr.set_source_rgba(0.16, 0.22, 0.30, 0.9)
                cr.stroke()
                cr.arc(0, 0, sz * 0.11, 0, math.tau)
                cr.set_source_rgba(0.16, 0.22, 0.30, 0.95)
                cr.fill()
            else:  # audio_note
                cr.set_source_rgba(r, g, b, 0.96)
                cr.arc(-sz * 0.14, sz * 0.20, sz * 0.16, 0, math.tau)
                cr.fill()
                cr.set_line_width(2.4)
                cr.move_to(0, sz * 0.18)
                cr.line_to(0, -sz * 0.32)
                cr.curve_to(sz * 0.24, -sz * 0.28, sz * 0.30, -sz * 0.10, sz * 0.22, sz * 0.04)
                cr.stroke()
            cr.restore()

        def _get_cached_mesh3d(self, path):
            if not path:
                return None
            key = str(path)
            if key in self._mesh3d_cache:
                return self._mesh3d_cache[key]
            try:
                from .mesh3d import load_mesh_3d

                mesh = load_mesh_3d(key)
            except Exception:
                mesh = None
            if len(self._mesh3d_cache) > 16:
                self._mesh3d_cache.clear()
            self._mesh3d_cache[key] = mesh
            return mesh

        def _draw_setup_warning_badge(self, cr, bx, by, radius=8.5):
            cr.save()
            cr.arc(bx, by, radius, 0, math.tau)
            cr.set_source_rgba(0.88, 0.19, 0.19, 0.96)
            cr.fill_preserve()
            cr.set_line_width(1.8)
            cr.set_source_rgba(1.0, 0.98, 0.96, 0.98)
            cr.stroke()
            cr.set_line_width(2.0)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.move_to(bx, by - radius * 0.48)
            cr.line_to(bx, by + radius * 0.12)
            cr.stroke()
            cr.arc(bx, by + radius * 0.46, 1.35, 0, math.tau)
            cr.fill()
            cr.restore()

        def _draw_nail_pin_badge(self, cr, bx, by):
            cr.save()
            cr.arc(bx, by, 5.2, 0, math.tau)
            cr.set_source_rgba(0.96, 0.78, 0.24, 0.96)
            cr.fill_preserve()
            cr.set_line_width(1.4)
            cr.set_source_rgba(0.18, 0.14, 0.10, 0.95)
            cr.stroke()
            cr.arc(bx - 1.4, by - 1.4, 1.5, 0, math.tau)
            cr.set_source_rgba(1.0, 0.98, 0.85, 0.85)
            cr.fill()
            cr.restore()

        def _draw_room_hover_tooltip(self, cr, room_plan, alloc):
            hp = room_plan.get("hovered_prop")
            if hp:
                txt = f"{hp['label']} · {hp['hint']}"
                tx_anchor = float(hp.get("x", alloc.width * 0.5))
                ty_anchor = max(18.0, float(hp.get("y", 40.0)) - 10.0)
            elif room_plan.get("hovering_empty"):
                txt = "Room is quiet — click or type below to invite a companion in"
                tx_anchor = alloc.width * 0.5
                ty_anchor = alloc.height * 0.52
            else:
                return
            cr.save()
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(9.5)
            ext = cr.text_extents(txt)
            pw_t, ph_t = ext.width + 14.0, 19.0
            bx = max(8.0, min(alloc.width - pw_t - 8.0, tx_anchor - pw_t * 0.5))
            by = max(8.0, min(alloc.height - ph_t - 8.0, ty_anchor - ph_t))
            self._draw_rounded_rect(cr, bx, by, pw_t, ph_t, 7.0)
            cr.set_source_rgba(0.08, 0.10, 0.15, 0.90)
            cr.fill_preserve()
            cr.set_line_width(1.2)
            cr.set_source_rgba(0.95, 0.42, 0.36, 0.92) if (hp and hp.get("needs_setup")) else cr.set_source_rgba(0.45, 0.85, 1.0, 0.78)
            cr.stroke()
            cr.set_source_rgba(0.96, 0.98, 1.0, 0.98)
            cr.move_to(bx + 7.0 - ext.x_bearing, by + (ph_t - ext.height) / 2.0 - ext.y_bearing)
            cr.show_text(txt)
            cr.restore()

        def _draw_furniture(self, cr, item):
            fx, fy = item["x"], item["y"]
            sz = item["size"]
            style_hint = item.get("style_hint") or "cyber_neon"
            mesh = self._get_cached_mesh3d(item.get("mesh_path"))
            if mesh is not None:
                from .mesh3d import render_mesh_cairo

                bob = math.sin(float(item.get("spin_angle", 0.0)) * 2.0) * 1.8
                cr.save()
                cr.set_source_rgba(0.0, 0.0, 0.0, 0.24)
                cr.translate(fx, fy - 2.0)
                cr.scale(1.0, 0.34)
                cr.arc(0.0, 0.0, sz * 0.38, 0.0, math.tau)
                cr.fill()
                cr.restore()
                render_mesh_cairo(
                    cr,
                    mesh,
                    fx,
                    fy - sz * 0.52 + bob,
                    sz * 1.15,
                    yaw=float(item.get("spin_angle", 0.0)),
                    pitch=0.22,
                )
                if item.get("needs_setup"):
                    self._draw_setup_warning_badge(cr, fx + sz * 0.38, fy - sz * 0.88)
                if item.get("nailed") and (item.get("hovered") or getattr(self.room_stage, "design_mode", False)):
                    self._draw_nail_pin_badge(cr, fx - sz * 0.36, fy - sz * 0.86)
                return
            fstyle = str(item.get("furniture_style") or "clean").strip().lower()
            pb = self._get_cached_styled_pixbuf(item.get("asset_path"), sz, fstyle)
            if pb is not None:
                cr.save()
                if style_hint == "sticker_cutout" and fstyle in ("", "clean", "none"):
                    self._draw_rounded_rect(
                        cr, fx - pb.get_width() / 2.0 - 3, fy - pb.get_height() - 3,
                        pb.get_width() + 6, pb.get_height() + 6, 7,
                    )
                    cr.set_source_rgba(0.98, 0.98, 0.96, 0.94)
                    cr.fill()
                cr.translate(fx - pb.get_width() / 2.0, fy - pb.get_height())
                Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
                cr.paint()
                cr.restore()
                if item.get("needs_setup"):
                    self._draw_setup_warning_badge(cr, fx + pb.get_width() * 0.42, fy - pb.get_height() + 6.0)
                if item.get("nailed") and (item.get("hovered") or getattr(self.room_stage, "design_mode", False)):
                    self._draw_nail_pin_badge(cr, fx - pb.get_width() * 0.40, fy - pb.get_height() + 6.0)
                return

            fid = item["id"]
            cr.save()
            cr.translate(fx, fy)

            # Per-app styled backing so props match each companion's medium
            if style_hint == "sticker_cutout":
                self._draw_rounded_rect(cr, -sz * 0.48, -sz * 0.92, sz * 0.96, sz * 0.96, 8)
                cr.set_source_rgba(0.98, 0.97, 0.94, 0.92)
                cr.fill_preserve()
                cr.set_line_width(1.2)
                cr.set_source_rgba(0.28, 0.28, 0.30, 0.45)
                cr.stroke()
                # Subtle masking-tape strip at top
                cr.save()
                cr.rotate(-0.08)
                cr.set_source_rgba(0.94, 0.89, 0.72, 0.76)
                cr.rectangle(-sz * 0.20, -sz * 0.98, sz * 0.40, sz * 0.14)
                cr.fill()
                cr.restore()
            elif style_hint == "watercolor":
                for wx, wy, wr, col in (
                    (-sz * 0.14, -sz * 0.36, sz * 0.42, (0.98, 0.72, 0.82)),
                    (sz * 0.16, -sz * 0.44, sz * 0.38, (0.58, 0.82, 0.98)),
                    (0.0, -sz * 0.28, sz * 0.36, (0.98, 0.88, 0.56)),
                ):
                    grad = cairo.RadialGradient(wx, wy, 1, wx, wy, wr)
                    grad.add_color_stop_rgba(0.0, col[0], col[1], col[2], 0.36)
                    grad.add_color_stop_rgba(1.0, col[0], col[1], col[2], 0.0)
                    cr.set_source(grad)
                    cr.arc(wx, wy, wr, 0, math.tau)
                    cr.fill()
            elif style_hint == "vector":
                self._draw_rounded_rect(cr, -sz * 0.45, -sz * 0.88, sz * 0.90, sz * 0.88, 6)
                cr.set_source_rgba(0.12, 0.14, 0.22, 0.42)
                cr.fill_preserve()
                cr.set_line_width(1.1)
                cr.set_source_rgba(0.45, 0.92, 1.0, 0.82)
                cr.stroke()
                for nx, ny in ((-sz * 0.45, -sz * 0.88), (sz * 0.45, -sz * 0.88), (-sz * 0.45, 0), (sz * 0.45, 0)):
                    cr.rectangle(nx - 2.0, ny - 2.0, 4.0, 4.0)
                    cr.set_source_rgba(1.0, 1.0, 1.0, 0.92)
                    cr.fill()
            elif style_hint == "retro_audio":
                grad = cairo.RadialGradient(0, -sz * 0.38, 2, 0, -sz * 0.38, sz * 0.56)
                grad.add_color_stop_rgba(0.0, 1.0, 0.65, 0.22, 0.32)
                grad.add_color_stop_rgba(1.0, 0.20, 0.45, 1.0, 0.0)
                cr.set_source(grad)
                cr.arc(0, -sz * 0.38, sz * 0.56, 0, math.tau)
                cr.fill()
            else:  # cyber_neon
                grad = cairo.RadialGradient(0, -sz * 0.38, 2, 0, -sz * 0.38, sz * 0.56)
                grad.add_color_stop_rgba(0.0, 0.28, 0.88, 1.0, 0.24)
                grad.add_color_stop_rgba(1.0, 0.55, 0.32, 1.0, 0.0)
                cr.set_source(grad)
                cr.arc(0, -sz * 0.38, sz * 0.56, 0, math.tau)
                cr.fill()

            cr.set_line_width(1.6)
            if fid == "easel":
                cr.set_source_rgba(0.62, 0.43, 0.24, 0.96)
                cr.move_to(-sz * 0.24, 0)
                cr.line_to(-sz * 0.06, -sz * 0.72)
                cr.move_to(sz * 0.24, 0)
                cr.line_to(sz * 0.06, -sz * 0.72)
                cr.stroke()
                self._draw_rounded_rect(cr, -sz * 0.30, -sz * 0.84, sz * 0.60, sz * 0.46, 3)
                cr.set_source_rgba(0.95, 0.95, 0.92, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.32, 0.22, 0.14, 0.95)
                cr.stroke()
                cr.set_source_rgba(0.30, 0.76, 0.94, 0.85)
                cr.rectangle(-sz * 0.22, -sz * 0.74, sz * 0.44, sz * 0.26)
                cr.fill()
            elif fid == "coffee_mug":
                self._draw_rounded_rect(cr, -sz * 0.22, -sz * 0.42, sz * 0.44, sz * 0.42, 4)
                cr.set_source_rgba(0.94, 0.92, 0.88, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.24, 0.24, 0.30, 0.95)
                cr.stroke()
                cr.arc(sz * 0.22, -sz * 0.22, sz * 0.11, -math.pi / 2, math.pi / 2)
                cr.stroke()
                cr.set_source_rgba(0.95, 0.97, 1.0, 0.6)
                for dx in (-sz * 0.08, sz * 0.08):
                    cr.move_to(dx, -sz * 0.50)
                    cr.line_to(dx + 2, -sz * 0.68)
                    cr.stroke()
            elif fid == "crt_monitor":
                self._draw_rounded_rect(cr, -sz * 0.36, -sz * 0.68, sz * 0.72, sz * 0.52, 5)
                cr.set_source_rgba(0.18, 0.22, 0.30, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.45, 0.62, 0.85, 0.95)
                cr.stroke()
                cr.set_source_rgba(0.12, 0.38, 0.52, 0.95)
                cr.rectangle(-sz * 0.28, -sz * 0.60, sz * 0.56, sz * 0.36)
                cr.fill()
                cr.set_source_rgba(0.35, 0.95, 0.78, 0.9)
                cr.move_to(-sz * 0.20, -sz * 0.42)
                cr.line_to(sz * 0.16, -sz * 0.42)
                cr.stroke()
                cr.set_source_rgba(0.22, 0.26, 0.34, 0.98)
                cr.rectangle(-sz * 0.18, -sz * 0.16, sz * 0.36, sz * 0.14)
                cr.fill()
            elif fid == "palette_tray":
                cr.set_source_rgba(0.84, 0.67, 0.45, 0.98)
                cr.save()
                cr.translate(0, -sz * 0.22)
                cr.scale(1.0, 0.58)
                cr.arc(0, 0, sz * 0.38, 0, math.tau)
                cr.fill_preserve()
                cr.set_source_rgba(0.38, 0.26, 0.14, 0.95)
                cr.stroke()
                cr.restore()
                for dx, col in ((-10, (0.95, 0.32, 0.38)), (-2, (0.98, 0.82, 0.25)), (6, (0.28, 0.78, 0.98)), (11, (0.35, 0.88, 0.48))):
                    cr.set_source_rgba(*col, 0.98)
                    cr.arc(dx, -sz * 0.24, 3.2, 0, math.tau)
                    cr.fill()
            elif fid == "photo_camera":
                # Retro camera body + viewfinder + lens + flash dot + shutter button
                self._draw_rounded_rect(cr, -sz * 0.38, -sz * 0.52, sz * 0.76, sz * 0.48, 5)
                cr.set_source_rgba(0.22, 0.24, 0.29, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.75, 0.78, 0.84, 0.95)
                cr.stroke()
                cr.set_source_rgba(0.86, 0.88, 0.92, 0.96)
                cr.rectangle(-sz * 0.34, -sz * 0.52, sz * 0.68, sz * 0.13)
                cr.fill()
                cr.set_source_rgba(0.95, 0.35, 0.30, 0.98)
                cr.rectangle(-sz * 0.28, -sz * 0.60, sz * 0.14, sz * 0.08)
                cr.fill()
                cr.arc(0, -sz * 0.26, sz * 0.16, 0, math.tau)
                cr.set_source_rgba(0.10, 0.22, 0.34, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.55, 0.88, 1.0, 0.95)
                cr.stroke()
                cr.arc(-sz * 0.05, -sz * 0.30, sz * 0.04, 0, math.tau)
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.85)
                cr.fill()
                cr.arc(sz * 0.26, -sz * 0.45, 2.4, 0, math.tau)
                cr.set_source_rgba(1.0, 0.92, 0.55, 0.95)
                cr.fill()
            elif fid == "beanbag_chair":
                cr.set_source_rgba(0.76, 0.68, 0.94, 0.96)
                cr.save()
                cr.translate(0, -sz * 0.24)
                cr.scale(1.0, 0.68)
                cr.arc(0, 0, sz * 0.42, 0, math.tau)
                cr.fill_preserve()
                cr.set_source_rgba(0.32, 0.24, 0.48, 0.88)
                cr.stroke()
                cr.restore()
            elif fid == "desk_plant":
                cr.set_source_rgba(0.80, 0.44, 0.30, 0.96)
                cr.move_to(-sz * 0.22, 0)
                cr.line_to(sz * 0.22, 0)
                cr.line_to(sz * 0.28, -sz * 0.34)
                cr.line_to(-sz * 0.28, -sz * 0.34)
                cr.close_path()
                cr.fill_preserve()
                cr.set_source_rgba(0.32, 0.16, 0.10, 0.9)
                cr.stroke()
                for lx, ly, rx_l in ((-sz * 0.12, -sz * 0.44, 0.14), (0, -sz * 0.56, 0.16), (sz * 0.14, -sz * 0.44, 0.14)):
                    cr.set_source_rgba(0.26, 0.62, 0.48, 0.96)
                    cr.arc(lx, ly, sz * rx_l, 0, math.tau)
                    cr.fill()
            elif fid == "bookshelf_rag":
                self._draw_rounded_rect(cr, -sz * 0.40, -sz * 0.88, sz * 0.80, sz * 0.88, 3)
                cr.set_source_rgba(0.54, 0.38, 0.24, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.26, 0.16, 0.10, 0.92)
                cr.stroke()
                for shelf_y in (-sz * 0.46, -sz * 0.08):
                    for bi, col in enumerate(((0.90, 0.36, 0.34), (0.34, 0.66, 0.92), (0.94, 0.78, 0.30), (0.64, 0.50, 0.88))):
                        bx = -sz * 0.32 + bi * sz * 0.16
                        cr.set_source_rgba(*col, 0.96)
                        cr.rectangle(bx, shelf_y - sz * 0.30, sz * 0.13, sz * 0.30)
                        cr.fill()
            elif fid == "desk_lamp":
                cr.set_source_rgba(0.38, 0.34, 0.28, 0.98)
                cr.rectangle(-sz * 0.20, -sz * 0.08, sz * 0.40, sz * 0.08)
                cr.fill()
                cr.set_line_width(2.4)
                cr.set_source_rgba(0.76, 0.62, 0.36, 0.96)
                cr.move_to(0, -sz * 0.08)
                cr.line_to(-sz * 0.16, -sz * 0.46)
                cr.line_to(sz * 0.06, -sz * 0.72)
                cr.stroke()
                cr.move_to(-sz * 0.08, -sz * 0.78)
                cr.line_to(sz * 0.28, -sz * 0.62)
                cr.line_to(sz * 0.10, -sz * 0.46)
                cr.close_path()
                cr.set_source_rgba(0.98, 0.92, 0.70, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.45, 0.32, 0.16, 0.92)
                cr.stroke()
            elif fid == "pinboard_mem":
                self._draw_rounded_rect(cr, -sz * 0.46, -sz * 0.72, sz * 0.92, sz * 0.68, 4)
                cr.set_source_rgba(0.74, 0.56, 0.36, 0.96)
                cr.fill_preserve()
                cr.set_source_rgba(0.34, 0.22, 0.12, 0.92)
                cr.stroke()
                for sx, sy, col in ((-sz * 0.30, -sz * 0.56, (1.0, 0.92, 0.56)), (sz * 0.04, -sz * 0.50, (0.68, 0.92, 1.0)), (-sz * 0.10, -sz * 0.28, (1.0, 0.74, 0.80))):
                    cr.set_source_rgba(*col, 0.96)
                    cr.rectangle(sx, sy, sz * 0.24, sz * 0.20)
                    cr.fill()
            elif fid == "rank_trophy":
                cr.set_source_rgba(0.32, 0.20, 0.12, 0.98)
                cr.rectangle(-sz * 0.22, -sz * 0.14, sz * 0.44, sz * 0.14)
                cr.fill()
                cr.set_source_rgba(0.98, 0.80, 0.22, 0.98)
                cr.move_to(-sz * 0.26, -sz * 0.68)
                cr.line_to(sz * 0.26, -sz * 0.68)
                cr.line_to(sz * 0.14, -sz * 0.28)
                cr.line_to(-sz * 0.14, -sz * 0.28)
                cr.close_path()
                cr.fill_preserve()
                cr.set_source_rgba(0.56, 0.38, 0.08, 0.92)
                cr.stroke()
                cr.rectangle(-sz * 0.06, -sz * 0.28, sz * 0.12, sz * 0.14)
                cr.fill()
            elif fid == "mini_boombox":
                self._draw_rounded_rect(cr, -sz * 0.44, -sz * 0.48, sz * 0.88, sz * 0.46, 5)
                cr.set_source_rgba(0.84, 0.86, 0.90, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.28, 0.30, 0.36, 0.95)
                cr.stroke()
                for cx_s in (-sz * 0.24, sz * 0.24):
                    cr.arc(cx_s, -sz * 0.24, sz * 0.14, 0, math.tau)
                    cr.set_source_rgba(0.20, 0.22, 0.28, 0.96)
                    cr.fill()
            elif fid == "room_window":
                self._draw_rounded_rect(cr, -sz * 0.42, -sz * 0.84, sz * 0.84, sz * 0.78, 4)
                cr.set_source_rgba(0.52, 0.78, 0.96, 0.92)
                cr.fill_preserve()
                cr.set_source_rgba(0.46, 0.32, 0.20, 0.96)
                cr.set_line_width(3.0)
                cr.stroke()
                cr.move_to(0, -sz * 0.84)
                cr.line_to(0, -sz * 0.06)
                cr.move_to(-sz * 0.42, -sz * 0.45)
                cr.line_to(sz * 0.42, -sz * 0.45)
                cr.stroke()
            elif fid == "cozy_rug":
                cr.save()
                cr.translate(0, -sz * 0.06)
                cr.scale(1.0, 0.22)
                cr.arc(0, 0, sz * 0.48, 0, math.tau)
                cr.set_source_rgba(0.92, 0.62, 0.56, 0.72)
                cr.fill_preserve()
                cr.set_source_rgba(0.98, 0.88, 0.80, 0.85)
                cr.set_line_width(3.0)
                cr.stroke()
                cr.restore()
            elif fid == "jd_tray":
                self._draw_rounded_rect(cr, -sz * 0.40, -sz * 0.36, sz * 0.80, sz * 0.36, 4)
                cr.set_source_rgba(0.24, 0.62, 0.72, 0.96)
                cr.fill_preserve()
                cr.set_source_rgba(0.12, 0.28, 0.34, 0.92)
                cr.stroke()
                cr.set_source_rgba(0.98, 0.84, 0.48, 0.96)
                cr.rectangle(-sz * 0.28, -sz * 0.56, sz * 0.56, sz * 0.24)
                cr.fill()
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.95)
                cr.move_to(0, -sz * 0.08)
                cr.line_to(-sz * 0.14, -sz * 0.24)
                cr.line_to(sz * 0.14, -sz * 0.24)
                cr.close_path()
                cr.fill()
            elif fid == "tas_stopwatch":
                cr.arc(0, -sz * 0.34, sz * 0.30, 0, math.tau)
                cr.set_source_rgba(0.96, 0.76, 0.22, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.32, 0.22, 0.08, 0.95)
                cr.stroke()
                cr.arc(0, -sz * 0.34, sz * 0.22, 0, math.tau)
                cr.set_source_rgba(0.14, 0.24, 0.38, 0.98)
                cr.fill()
                cr.set_source_rgba(0.45, 0.95, 1.0, 0.96)
                cr.move_to(0, -sz * 0.34)
                cr.line_to(sz * 0.12, -sz * 0.44)
                cr.stroke()
            elif fid == "blender_monkey":
                cr.set_source_rgba(0.94, 0.54, 0.22, 0.98)
                cr.arc(-sz * 0.26, -sz * 0.40, sz * 0.14, 0, math.tau)
                cr.arc(sz * 0.26, -sz * 0.40, sz * 0.14, 0, math.tau)
                cr.fill()
                cr.arc(0, -sz * 0.38, sz * 0.26, 0, math.tau)
                cr.fill_preserve()
                cr.set_source_rgba(0.34, 0.16, 0.08, 0.9)
                cr.stroke()
                cr.set_source_rgba(0.98, 0.88, 0.78, 0.94)
                cr.arc(-sz * 0.09, -sz * 0.40, sz * 0.06, 0, math.tau)
                cr.arc(sz * 0.09, -sz * 0.40, sz * 0.06, 0, math.tau)
                cr.fill()
            elif fid == "godot_gear":
                cr.arc(0, -sz * 0.38, sz * 0.28, 0, math.tau)
                cr.set_source_rgba(0.28, 0.56, 0.88, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.75, 0.92, 1.0, 0.95)
                cr.stroke()
                cr.arc(-sz * 0.10, -sz * 0.38, sz * 0.06, 0, math.tau)
                cr.arc(sz * 0.10, -sz * 0.38, sz * 0.06, 0, math.tau)
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
                cr.fill()
            elif fid == "scratch_blocks":
                for bi, col in enumerate(((0.98, 0.62, 0.18), (0.30, 0.62, 0.98), (0.62, 0.42, 0.96))):
                    by = -sz * 0.20 - bi * sz * 0.18
                    self._draw_rounded_rect(cr, -sz * 0.34, by, sz * 0.68, sz * 0.17, 3)
                    cr.set_source_rgba(*col, 0.98)
                    cr.fill_preserve()
                    cr.set_source_rgba(0.18, 0.18, 0.24, 0.72)
                    cr.stroke()
            elif fid == "audio_scope":
                self._draw_rounded_rect(cr, -sz * 0.38, -sz * 0.60, sz * 0.76, sz * 0.54, 5)
                cr.set_source_rgba(0.24, 0.26, 0.28, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.70, 0.72, 0.68, 0.95)
                cr.stroke()
                cr.set_source_rgba(0.08, 0.22, 0.18, 0.98)
                cr.rectangle(-sz * 0.30, -sz * 0.52, sz * 0.60, sz * 0.34)
                cr.fill()
                cr.set_source_rgba(0.32, 0.94, 0.72, 0.96)
                cr.move_to(-sz * 0.26, -sz * 0.35)
                for k in range(1, 13):
                    t = k / 12.0
                    cr.line_to(-sz * 0.26 + t * sz * 0.52, -sz * 0.35 + math.sin(t * math.tau * 2.0) * sz * 0.10)
                cr.stroke()
            elif fid == "cachy_fan":
                cr.arc(0, -sz * 0.36, sz * 0.30, 0, math.tau)
                cr.set_source_rgba(0.14, 0.18, 0.24, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.18, 0.92, 0.86, 0.95)
                cr.set_line_width(2.2)
                cr.stroke()
                for k in range(4):
                    ang = k * (math.pi / 2.0) + 0.3
                    cr.move_to(0, -sz * 0.36)
                    cr.line_to(math.cos(ang) * sz * 0.22, -sz * 0.36 + math.sin(ang) * sz * 0.22)
                    cr.stroke()
            elif fid == "vector_nib":
                cr.set_source_rgba(0.46, 0.24, 0.72, 0.96)
                cr.rectangle(-sz * 0.20, -sz * 0.24, sz * 0.40, sz * 0.24)
                cr.fill()
                cr.set_source_rgba(0.86, 0.88, 0.94, 0.98)
                cr.move_to(0, -sz * 0.78)
                cr.line_to(sz * 0.16, -sz * 0.38)
                cr.line_to(0, -sz * 0.22)
                cr.line_to(-sz * 0.16, -sz * 0.38)
                cr.close_path()
                cr.fill_preserve()
                cr.set_source_rgba(0.24, 0.26, 0.34, 0.92)
                cr.stroke()
            elif fid == "mini_browser":
                self._draw_rounded_rect(cr, -sz * 0.40, -sz * 0.60, sz * 0.80, sz * 0.56, 5)
                cr.set_source_rgba(0.98, 0.94, 0.88, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.96, 0.50, 0.22, 0.95)
                cr.stroke()
                cr.rectangle(-sz * 0.40, -sz * 0.60, sz * 0.80, sz * 0.14)
                cr.fill()
            elif fid == "gamepad_cart":
                self._draw_rounded_rect(cr, -sz * 0.38, -sz * 0.36, sz * 0.76, sz * 0.32, 10)
                cr.set_source_rgba(0.76, 0.78, 0.84, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.32, 0.34, 0.42, 0.92)
                cr.stroke()
                cr.set_source_rgba(0.56, 0.42, 0.84, 0.98)
                cr.arc(sz * 0.18, -sz * 0.20, 3.2, 0, math.tau)
                cr.arc(sz * 0.26, -sz * 0.24, 3.2, 0, math.tau)
                cr.fill()
            elif fid == "cutting_mat":
                self._draw_rounded_rect(cr, -sz * 0.44, -sz * 0.36, sz * 0.88, sz * 0.34, 3)
                cr.set_source_rgba(0.42, 0.78, 0.74, 0.96)
                cr.fill_preserve()
                cr.set_source_rgba(0.92, 0.98, 0.96, 0.75)
                cr.stroke()
            elif fid == "bridge_toolbox":
                self._draw_rounded_rect(cr, -sz * 0.38, -sz * 0.48, sz * 0.76, sz * 0.46, 4)
                cr.set_source_rgba(0.86, 0.30, 0.28, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.32, 0.12, 0.12, 0.92)
                cr.stroke()
                cr.set_source_rgba(0.82, 0.84, 0.88, 0.95)
                cr.rectangle(-sz * 0.38, -sz * 0.28, sz * 0.76, sz * 0.06)
                cr.fill()
            else:  # synth_deck
                self._draw_rounded_rect(cr, -sz * 0.38, -sz * 0.42, sz * 0.76, sz * 0.40, 4)
                cr.set_source_rgba(0.18, 0.26, 0.48, 0.98)
                cr.fill_preserve()
                cr.set_source_rgba(0.45, 0.78, 1.0, 0.95)
                cr.stroke()
                cr.set_source_rgba(0.98, 0.68, 0.26, 0.96)
                cr.arc(-sz * 0.15, -sz * 0.22, 4.5, 0, math.tau)
                cr.arc(sz * 0.15, -sz * 0.22, 4.5, 0, math.tau)
                cr.fill()
            cr.restore()

        def _stage_accent_rgb(self):
            app_key = (getattr(self.decor_stage, "app_id", "") or "gimp").lower()
            if app_key == "cachyos":
                return (0.18, 0.92, 0.72)
            if app_key == "krita":
                return (0.98, 0.52, 0.76)
            if app_key == "inkscape":
                return (0.55, 0.78, 1.0)
            if app_key == "audacity":
                return (1.0, 0.66, 0.22)
            if app_key == "firefox":
                return (1.0, 0.48, 0.22)
            if app_key.startswith("antigravity"):
                return (0.45, 0.72, 1.0)
            return (0.45, 0.86, 0.98)

        def _draw_stage_back(self, cr, anchor_x, anchor_y, pw, ph):
            if self.stage_frame != "portal":
                return
            ar, ag, ab = self._stage_accent_rgb()
            rx = pw * 0.56
            ry = ph * 0.52
            cy = anchor_y - ph * 0.49
            cr.save()
            cr.translate(anchor_x, cy)
            cr.scale(rx, ry)
            grad = cairo.RadialGradient(0, -0.1, 0.08, 0, 0, 1.02)
            grad.add_color_stop_rgba(0.0, ar * 0.35 + 0.08, ag * 0.35 + 0.09, ab * 0.35 + 0.14, 0.94)
            grad.add_color_stop_rgba(0.78, 0.08, 0.10, 0.16, 0.92)
            grad.add_color_stop_rgba(1.0, ar, ag, ab, 0.78)
            cr.set_source(grad)
            cr.arc(0, 0, 1.0, 0, math.tau)
            cr.fill()
            cr.restore()

        def _draw_stage_front(self, cr, anchor_x, anchor_y, pw, ph):
            ar, ag, ab = self._stage_accent_rgb()
            if self.stage_frame == "line":
                half = pw * 0.58
                cr.save()
                grad = cairo.LinearGradient(anchor_x - half, 0, anchor_x + half, 0)
                grad.add_color_stop_rgba(0.0, ar, ag, ab, 0.0)
                grad.add_color_stop_rgba(0.22, ar, ag, ab, 0.92)
                grad.add_color_stop_rgba(0.78, ar, ag, ab, 0.92)
                grad.add_color_stop_rgba(1.0, ar, ag, ab, 0.0)
                cr.set_source(grad)
                cr.set_line_width(3.2)
                cr.move_to(anchor_x - half, anchor_y - 3.0)
                cr.line_to(anchor_x + half, anchor_y - 3.0)
                cr.stroke()
                cr.restore()
            elif self.stage_frame == "desk":
                dw_bar = pw * 1.12 + (self._roam_stage_span_x if self._roam_stage_active else 0.0)
                dx = anchor_x - dw_bar / 2.0
                dy = anchor_y - 14.0
                cr.save()
                self._draw_rounded_rect(cr, dx, dy, dw_bar, 18.0, 5.0)
                grad = cairo.LinearGradient(dx, dy, dx, dy + 18.0)
                grad.add_color_stop_rgba(0.0, 0.24, 0.26, 0.34, 0.98)
                grad.add_color_stop_rgba(1.0, 0.12, 0.14, 0.20, 0.98)
                cr.set_source(grad)
                cr.fill_preserve()
                cr.set_line_width(1.6)
                cr.set_source_rgba(ar, ag, ab, 0.78)
                cr.stroke()
                # Bright top desk bevel highlight
                cr.set_line_width(1.4)
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.28)
                cr.move_to(dx + 6.0, dy + 2.5)
                cr.line_to(dx + dw_bar - 6.0, dy + 2.5)
                cr.stroke()
                cr.restore()
            elif self.stage_frame == "portal":
                rx = pw * 0.56
                ry = ph * 0.52
                cy = anchor_y - ph * 0.49
                cr.save()
                cr.translate(anchor_x, cy)
                cr.scale(rx, ry)
                cr.set_line_width(0.035)
                cr.set_source_rgba(ar, ag, ab, 0.95)
                cr.arc(0, 0, 1.0, 0, math.tau)
                cr.stroke()
                cr.restore()
                # Subtle front glow lip across bottom rim hiding bust cut
                cr.save()
                lip_w = pw * 0.62
                cr.set_line_width(4.5)
                cr.set_source_rgba(ar, ag, ab, 0.92)
                cr.move_to(anchor_x - lip_w * 0.5, anchor_y - 3.0)
                cr.curve_to(
                    anchor_x - lip_w * 0.2, anchor_y + 3.0,
                    anchor_x + lip_w * 0.2, anchor_y + 3.0,
                    anchor_x + lip_w * 0.5, anchor_y - 3.0,
                )
                cr.stroke()
                cr.restore()

        def _draw_accessory_overlay(self, cr, anchor_x, anchor_y, pw, ph):
            acc = getattr(self, "accessory_id", "") or ""
            badge = getattr(self, "placeholder_badge", "") or ""
            if not acc and not badge:
                return
            head_x = anchor_x
            head_top_y = anchor_y - ph * 0.88
            eye_y = anchor_y - ph * 0.68
            hw = pw * 0.34

            if acc == "headphones":
                cr.save()
                cr.set_line_width(max(3.0, pw * 0.032))
                cr.set_source_rgba(0.18, 0.22, 0.30, 0.96)
                cr.arc(head_x, head_top_y + ph * 0.14, hw * 0.82, math.pi, 0.0)
                cr.stroke()
                for sx in (-1.0, 1.0):
                    cx = head_x + sx * hw * 0.80
                    cy = eye_y + ph * 0.02
                    cr.set_source_rgba(0.95, 0.50, 0.18, 0.96)
                    cr.arc(cx, cy, pw * 0.068, 0, math.tau)
                    cr.fill()
                    cr.set_source_rgba(0.14, 0.16, 0.22, 0.95)
                    cr.set_line_width(2.0)
                    cr.arc(cx, cy, pw * 0.068, 0, math.tau)
                    cr.stroke()
                cr.restore()
            elif acc == "hardhat":
                cr.save()
                cr.set_source_rgba(0.98, 0.78, 0.16, 0.97)
                cr.arc(head_x, head_top_y + ph * 0.07, hw * 0.72, math.pi, 0.0)
                cr.close_path()
                cr.fill()
                cr.rectangle(head_x - hw * 0.90, head_top_y + ph * 0.05, hw * 1.80, ph * 0.048)
                cr.fill()
                cr.set_source_rgba(0.38, 0.26, 0.05, 0.85)
                cr.set_line_width(1.6)
                cr.move_to(head_x, head_top_y - ph * 0.13)
                cr.line_to(head_x, head_top_y + ph * 0.05)
                cr.stroke()
                cr.restore()
            elif acc == "wizard_hat":
                cr.save()
                cr.set_source_rgba(0.24, 0.20, 0.56, 0.96)
                cr.move_to(head_x - hw * 0.82, head_top_y + ph * 0.08)
                cr.line_to(head_x + hw * 0.14, head_top_y - ph * 0.26)
                cr.line_to(head_x + hw * 0.82, head_top_y + ph * 0.08)
                cr.close_path()
                cr.fill()
                cr.set_source_rgba(0.98, 0.84, 0.30, 0.95)
                cr.set_line_width(max(3.0, ph * 0.022))
                cr.move_to(head_x - hw * 1.05, head_top_y + ph * 0.08)
                cr.line_to(head_x + hw * 1.05, head_top_y + ph * 0.08)
                cr.stroke()
                cr.arc(head_x + hw * 0.06, head_top_y - ph * 0.04, pw * 0.022, 0, math.tau)
                cr.fill()
                cr.restore()
            elif acc == "visor":
                cr.save()
                vw = hw * 1.24
                vh = ph * 0.085
                cr.set_source_rgba(0.10, 0.92, 0.98, 0.62)
                cr.rectangle(head_x - vw * 0.5, eye_y - vh * 0.5, vw, vh)
                cr.fill()
                cr.set_source_rgba(0.05, 0.36, 0.48, 0.94)
                cr.set_line_width(2.0)
                cr.rectangle(head_x - vw * 0.5, eye_y - vh * 0.5, vw, vh)
                cr.stroke()
                cr.restore()
            elif acc == "palette_beret":
                cr.save()
                cr.translate(head_x - hw * 0.12, head_top_y + ph * 0.03)
                cr.rotate(-0.18)
                cr.scale(1.25, 0.46)
                cr.set_source_rgba(0.76, 0.24, 0.34, 0.96)
                cr.arc(0, 0, hw * 0.70, 0, math.tau)
                cr.fill()
                cr.restore()
                cr.save()
                cr.set_source_rgba(0.95, 0.78, 0.34, 0.95)
                cr.arc(head_x - hw * 0.16, head_top_y - ph * 0.06, pw * 0.022, 0, math.tau)
                cr.fill()
                cr.restore()
            elif acc == "stopwatch":
                cr.save()
                cr.set_source_rgba(0.90, 0.26, 0.24, 0.90)
                cr.set_line_width(max(3.5, ph * 0.028))
                cr.move_to(head_x - hw * 0.74, head_top_y + ph * 0.11)
                cr.line_to(head_x + hw * 0.74, head_top_y + ph * 0.11)
                cr.stroke()
                cx, cy = head_x + hw * 0.46, head_top_y + ph * 0.10
                r = pw * 0.058
                cr.set_source_rgba(0.96, 0.97, 0.99, 0.98)
                cr.arc(cx, cy, r, 0, math.tau)
                cr.fill()
                cr.set_source_rgba(0.18, 0.20, 0.26, 0.96)
                cr.set_line_width(1.8)
                cr.arc(cx, cy, r, 0, math.tau)
                cr.stroke()
                cr.move_to(cx, cy)
                cr.line_to(cx, cy - r * 0.65)
                cr.move_to(cx, cy)
                cr.line_to(cx + r * 0.45, cy + r * 0.18)
                cr.stroke()
                cr.restore()
            elif acc == "clapperboard":
                cr.save()
                bw, bh = pw * 0.19, ph * 0.11
                bx, by = head_x + hw * 0.30, head_top_y + ph * 0.02
                cr.set_source_rgba(0.14, 0.16, 0.20, 0.96)
                cr.rectangle(bx, by, bw, bh)
                cr.fill()
                cr.set_source_rgba(0.95, 0.96, 0.98, 0.95)
                for sx in (0.12, 0.46, 0.78):
                    cr.move_to(bx + bw * sx, by)
                    cr.line_to(bx + bw * (sx + 0.14), by + bh * 0.32)
                    cr.set_line_width(2.2)
                    cr.stroke()
                cr.restore()
            elif acc == "code_glasses":
                cr.save()
                r = pw * 0.068
                gap = pw * 0.036
                cr.set_source_rgba(0.14, 0.18, 0.26, 0.96)
                cr.set_line_width(2.6)
                for sx in (-1.0, 1.0):
                    cx = head_x + sx * (r + gap * 0.5)
                    cr.set_source_rgba(0.32, 0.78, 1.0, 0.28)
                    cr.arc(cx, eye_y, r, 0, math.tau)
                    cr.fill()
                    cr.set_source_rgba(0.16, 0.20, 0.28, 0.96)
                    cr.arc(cx, eye_y, r, 0, math.tau)
                    cr.stroke()
                cr.move_to(head_x - gap * 0.5, eye_y)
                cr.line_to(head_x + gap * 0.5, eye_y)
                cr.stroke()
                cr.restore()
            elif acc == "fox_mask":
                cr.save()
                mx, my = head_x + hw * 0.52, head_top_y + ph * 0.06
                ms = pw * 0.085
                cr.set_source_rgba(0.98, 0.96, 0.92, 0.97)
                cr.move_to(mx, my + ms * 0.85)
                cr.line_to(mx - ms * 0.75, my - ms * 0.15)
                cr.line_to(mx - ms * 0.52, my - ms * 0.95)
                cr.line_to(mx - ms * 0.12, my - ms * 0.36)
                cr.line_to(mx + ms * 0.12, my - ms * 0.36)
                cr.line_to(mx + ms * 0.52, my - ms * 0.95)
                cr.line_to(mx + ms * 0.75, my - ms * 0.15)
                cr.close_path()
                cr.fill()
                cr.set_source_rgba(0.86, 0.26, 0.18, 0.94)
                cr.set_line_width(1.6)
                cr.stroke()
                cr.restore()

            if badge:
                cr.save()
                cr.select_font_face("Sans", 0, 1)
                cr.set_font_size(max(9.0, min(12.5, pw * 0.055)))
                ext = cr.text_extents(badge)
                pad_x = 8.0
                pill_w = ext.width + pad_x * 2.0
                pill_h = max(16.0, ext.height + 7.0)
                px = anchor_x - pill_w * 0.5
                py = anchor_y - pill_h - 6.0
                r = pill_h * 0.45
                cr.new_sub_path()
                cr.arc(px + pill_w - r, py + r, r, -math.pi * 0.5, 0.0)
                cr.arc(px + pill_w - r, py + pill_h - r, r, 0.0, math.pi * 0.5)
                cr.arc(px + r, py + pill_h - r, r, math.pi * 0.5, math.pi)
                cr.arc(px + r, py + r, r, math.pi, math.pi * 1.5)
                cr.close_path()
                cr.set_source_rgba(0.11, 0.13, 0.18, 0.90)
                cr.fill_preserve()
                cr.set_source_rgba(0.95, 0.78, 0.36, 0.92)
                cr.set_line_width(1.4)
                cr.stroke()
                cr.set_source_rgba(0.98, 0.98, 0.99, 0.98)
                cr.move_to(px + pad_x - ext.x_bearing, py + (pill_h - ext.height) * 0.5 - ext.y_bearing)
                cr.show_text(badge)
                cr.restore()

        def _draw_mini_agents(self, cr, agents):
            for ag in agents:
                ax, ay = ag["x"], ag["y"]
                sz = ag["size"]
                pb = self._get_cached_pixbuf(ag.get("sprite_path"), sz)
                if pb is not None:
                    pw_a, ph_a = pb.get_width(), pb.get_height()
                    cr.save()
                    cr.translate(ax, ay)
                    cr.rotate(ag["tilt"])
                    cr.scale(ag["scale_x"], ag["scale_y"])
                    cr.translate(-pw_a / 2.0, -ph_a)
                    Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
                    cr.paint()
                    cr.restore()
                    top_y = ay - ph_a * ag["scale_y"]
                else:
                    top_y = ay - sz * 0.75

                badge = (ag.get("badge_text") or "").strip()
                if badge:
                    br, bg, bb = ag.get("badge_rgb", (0.35, 0.85, 1.0))
                    cr.save()
                    cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                    cr.set_font_size(9.5)
                    ext = cr.text_extents(badge)
                    pw_b = ext.width + 10.0
                    ph_b = 15.0
                    bx = ax - pw_b / 2.0
                    by = max(2.0, top_y - ph_b - 2.0)
                    self._draw_rounded_rect(cr, bx, by, pw_b, ph_b, 6.0)
                    cr.set_source_rgba(0.08, 0.10, 0.16, 0.92)
                    cr.fill_preserve()
                    cr.set_line_width(1.4)
                    cr.set_source_rgba(br, bg, bb, 0.95)
                    cr.stroke()
                    cr.set_source_rgba(0.95, 0.97, 1.0, 0.98)
                    cr.move_to(bx + 5.0 - ext.x_bearing, by + (ph_b - ext.height) / 2.0 - ext.y_bearing)
                    cr.show_text(badge)
                    cr.restore()

        def _draw_particles(self, cr, anchor_x, anchor_y):
            for p in self.sm.particles:
                alpha = max(0.0, 1.0 - (p["age"] / max(0.05, p["life"])))
                px = anchor_x + p["x"]
                py = anchor_y + p["y"]
                sz = p["size"]
                r, g, b = p["rgb"]
                cr.save()
                cr.set_source_rgba(r, g, b, alpha * 0.9)
                kind = p["kind"]
                if kind == "sparkle":
                    cr.move_to(px, py - sz)
                    cr.line_to(px + sz * 0.3, py - sz * 0.3)
                    cr.line_to(px + sz, py)
                    cr.line_to(px + sz * 0.3, py + sz * 0.3)
                    cr.line_to(px, py + sz)
                    cr.line_to(px - sz * 0.3, py + sz * 0.3)
                    cr.line_to(px - sz, py)
                    cr.line_to(px - sz * 0.3, py - sz * 0.3)
                    cr.close_path()
                    cr.fill()
                elif kind == "z":
                    cr.set_line_width(2.0)
                    cr.move_to(px - sz * 0.5, py - sz * 0.5)
                    cr.line_to(px + sz * 0.5, py - sz * 0.5)
                    cr.line_to(px - sz * 0.5, py + sz * 0.5)
                    cr.line_to(px + sz * 0.5, py + sz * 0.5)
                    cr.stroke()
                elif kind == "bang":
                    cr.set_line_width(2.4)
                    cr.move_to(px, py - sz)
                    cr.line_to(px, py + sz * 0.25)
                    cr.stroke()
                    cr.arc(px, py + sz * 0.7, 1.6, 0, math.tau)
                    cr.fill()
                elif kind == "question":
                    cr.set_line_width(2.0)
                    cr.arc(px, py - sz * 0.3, sz * 0.42, math.pi, 0.2)
                    cr.line_to(px, py + sz * 0.25)
                    cr.stroke()
                    cr.arc(px, py + sz * 0.65, 1.5, 0, math.tau)
                    cr.fill()
                elif kind == "bonk_star":
                    cr.translate(px, py)
                    cr.rotate(p.get("angle", 0.0))
                    for i in range(10):
                        ang = i * (math.pi / 5.0) - math.pi / 2.0
                        rad = sz if (i % 2 == 0) else sz * 0.44
                        sx = math.cos(ang) * rad
                        sy = math.sin(ang) * rad
                        if i == 0:
                            cr.move_to(sx, sy)
                        else:
                            cr.line_to(sx, sy)
                    cr.close_path()
                    cr.fill()
                elif kind == "heart":
                    s = sz * 0.65
                    cr.move_to(px, py + s * 0.85)
                    cr.curve_to(px - s * 1.4, py + s * 0.05, px - s * 0.9, py - s * 1.1, px, py - s * 0.3)
                    cr.curve_to(px + s * 0.9, py - s * 1.1, px + s * 1.4, py + s * 0.05, px, py + s * 0.85)
                    cr.close_path()
                    cr.fill()
                elif kind == "pixel_note":
                    cr.arc(px - sz * 0.22, py + sz * 0.30, sz * 0.28, 0, math.tau)
                    cr.fill()
                    cr.set_line_width(2.0)
                    cr.move_to(px + sz * 0.04, py + sz * 0.28)
                    cr.line_to(px + sz * 0.04, py - sz * 0.62)
                    cr.line_to(px + sz * 0.56, py - sz * 0.36)
                    cr.stroke()
                elif kind == "dust_puff":
                    grow = sz * (0.75 + 0.65 * (p["age"] / max(0.05, p["life"])))
                    cr.set_source_rgba(r, g, b, alpha * 0.48)
                    cr.arc(px, py, grow, 0, math.tau)
                    cr.fill()
                else:
                    cr.arc(px, py, sz * 0.45, 0, math.tau)
                    cr.fill()
                cr.restore()

        def _get_wallpaper_pixbuf(self, path, w, h):
            if not path:
                return None
            key = ("wp", str(path), int(w), int(h))
            if key in self._decor_pb_cache:
                return self._decor_pb_cache[key]
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), max(16, int(w)), max(16, int(h)), False)
            except Exception:
                pb = None
            if len(self._decor_pb_cache) > 96:
                self._decor_pb_cache.clear()
            self._decor_pb_cache[key] = pb
            return pb

        def _draw_room_backdrop(self, cr, room_plan, alloc):
            bd = room_plan["backdrop"]
            wp_id = bd["wallpaper_id"]
            if wp_id == "none":
                return
            w, h = float(alloc.width), float(alloc.height)
            pad = 4.0
            rx, ry, rw, rh = pad, pad, max(20.0, w - pad * 2.0), max(20.0, h - pad * 2.0)
            cr.save()
            self._draw_rounded_rect(cr, rx, ry, rw, rh, 14.0)
            cr.clip()
            wp_pb = self._get_wallpaper_pixbuf(bd.get("wallpaper_path"), rw, rh)
            if wp_pb is not None:
                Gdk.cairo_set_source_pixbuf(cr, wp_pb, rx, ry)
                cr.paint()
            else:
                # Procedural Cairo fallback (used when PNG wallpapers are absent, e.g. clean repo)
                wr, wg, wb = bd["wall_rgb"]
                fr, fg, fb = bd["floor_rgb"]
                tr, tg, tb = bd["trim_rgb"]
                split_y = ry + rh * 0.76
                cr.set_source_rgba(wr, wg, wb, 0.96)
                cr.rectangle(rx, ry, rw, split_y - ry)
                cr.fill()
                cr.set_source_rgba(tr, tg, tb, 0.98)
                cr.rectangle(rx, split_y - 6.0, rw, 8.0)
                cr.fill()
                cr.set_source_rgba(fr, fg, fb, 0.98)
                cr.rectangle(rx, split_y + 2.0, rw, rh - (split_y - ry))
                cr.fill()
            # Subtle 2.5D perspective floor planks when enabled
            fb = room_plan.get("floor_band") or {}
            if room_plan.get("room_25d_enabled") and fb:
                ft = float(fb.get("top_y", ry + rh * 0.69))
                fbot = float(fb.get("bottom_y", ry + rh - 4.0))
                cr.save()
                cr.set_source_rgba(0.0, 0.0, 0.0, 0.09)
                cr.set_line_width(1.0)
                for frac in (0.28, 0.58, 0.85):
                    ly = ft + (fbot - ft) * frac
                    cr.move_to(rx, ly)
                    cr.line_to(rx + rw, ly)
                    cr.stroke()
                cx_vp = rx + rw * 0.5
                for dx_f in (-0.42, -0.22, 0.0, 0.22, 0.42):
                    cr.move_to(cx_vp + rw * dx_f * 0.55, ft)
                    cr.line_to(cx_vp + rw * dx_f * 1.15, fbot)
                    cr.stroke()
                cr.restore()
            # Subtle Design Mode dashed floor grid + helper banner
            if room_plan.get("design_mode"):
                ft_d = float((room_plan.get("floor_band") or {}).get("top_y", ry + rh * 0.69))
                fb_d = float((room_plan.get("floor_band") or {}).get("bottom_y", ry + rh - 4.0))
                cr.save()
                cr.set_dash([5.0, 4.0])
                cr.set_line_width(1.2)
                cr.set_source_rgba(0.30, 0.85, 1.0, 0.52)
                cr.rectangle(rx + 6.0, ft_d, rw - 12.0, max(12.0, fb_d - ft_d))
                cr.stroke()
                cr.set_dash([])
                tag_d = "DESIGN MODE · drag in 2.5D · dbl-click to nail"
                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                cr.set_font_size(8.5)
                ext_d = cr.text_extents(tag_d)
                self._draw_rounded_rect(cr, rx + 8.0, ry + 8.0, ext_d.width + 12.0, 16.0, 5.0)
                cr.set_source_rgba(0.08, 0.12, 0.18, 0.84)
                cr.fill()
                cr.set_source_rgba(0.45, 0.90, 1.0, 0.96)
                cr.move_to(rx + 14.0, ry + 19.0)
                cr.show_text(tag_d)
                cr.restore()
            # Circadian time-of-day glaze + subtle high-system-load amber tint
            ov = (bd.get("circadian") or {}).get("overlay_rgba") or (0.0, 0.0, 0.0, 0.0)
            if ov[3] > 0.005:
                cr.set_source_rgba(ov[0], ov[1], ov[2], ov[3])
                cr.rectangle(rx, ry, rw, rh)
                cr.fill()
            sys_load = float(bd.get("system_load", 0.0) or 0.0)
            if sys_load > 0.65:
                intensity = min(0.18, (sys_load - 0.65) * 0.45)
                grad_l = cairo.RadialGradient(rx + rw * 0.85, ry + 18.0, 4, rx + rw * 0.85, ry + 18.0, rw * 0.65)
                grad_l.add_color_stop_rgba(0.0, 1.0, 0.56, 0.24, intensity)
                grad_l.add_color_stop_rgba(1.0, 1.0, 0.42, 0.16, 0.0)
                cr.set_source(grad_l)
                cr.rectangle(rx, ry, rw, rh)
                cr.fill()
            # Subtle warm lamp glow at dusk/night
            lamp_glow = float((bd.get("circadian") or {}).get("lamp_glow", 0.0))
            if lamp_glow > 0.05:
                for b_it in room_plan.get("back_furniture") or ():
                    if b_it.get("id") == "desk_lamp":
                        lx, ly = b_it["x"], b_it["y"] - b_it["size"] * 0.56
                        grad = cairo.RadialGradient(lx, ly, 4, lx, ly, 110)
                        grad.add_color_stop_rgba(0.0, 1.0, 0.88, 0.54, 0.34 * lamp_glow)
                        grad.add_color_stop_rgba(1.0, 1.0, 0.76, 0.32, 0.0)
                        cr.set_source(grad)
                        cr.arc(lx, ly, 110, 0, math.tau)
                        cr.fill()
            cr.restore()
            # Crisp diorama frame stroke
            cr.save()
            ar, ag, ab = bd["accent_rgb"]
            self._draw_rounded_rect(cr, rx, ry, rw, rh, 14.0)
            cr.set_line_width(2.0)
            cr.set_source_rgba(ar, ag, ab, 0.55)
            cr.stroke()
            cr.restore()

        def _draw_room_guest(self, cr, guest):
            if not guest:
                return
            gx, gy, gsz = guest["x"], guest["y"], guest["size"]
            pb_g = self._get_cached_pixbuf(guest.get("sprite_path"), gsz)
            cr.save()
            cr.set_source_rgba(0.0, 0.0, 0.0, 0.22)
            cr.translate(gx, gy + 2.0)
            cr.scale(1.0, 0.28)
            cr.arc(0, 0, gsz * 0.34, 0, math.tau)
            cr.fill()
            cr.restore()
            if pb_g is not None:
                cr.save()
                cr.translate(gx - pb_g.get_width() / 2.0, gy - pb_g.get_height())
                Gdk.cairo_set_source_pixbuf(cr, pb_g, 0, 0)
                cr.paint_with_alpha(0.95)
                cr.restore()
                top_y = gy - pb_g.get_height()
            else:
                cr.save()
                cr.arc(gx, gy - gsz * 0.42, gsz * 0.26, 0, math.tau)
                cr.set_source_rgba(0.45, 0.78, 0.96, 0.92)
                cr.fill_preserve()
                cr.set_source_rgba(0.14, 0.20, 0.32, 0.9)
                cr.stroke()
                cr.restore()
                top_y = gy - gsz * 0.72
            tag = str(guest.get("mascot_name") or "Friend")[:12]
            cr.save()
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(9.0)
            ext = cr.text_extents(tag)
            bw, bh = ext.width + 10.0, 14.0
            bx, by = gx - bw / 2.0, max(4.0, top_y - bh - 2.0)
            self._draw_rounded_rect(cr, bx, by, bw, bh, 6.0)
            cr.set_source_rgba(0.08, 0.10, 0.16, 0.88)
            cr.fill_preserve()
            cr.set_line_width(1.1)
            cr.set_source_rgba(0.55, 0.86, 1.0, 0.85)
            cr.stroke()
            cr.set_source_rgba(0.95, 0.98, 1.0, 0.98)
            cr.move_to(bx + 5.0 - ext.x_bearing, by + (bh - ext.height) / 2.0 - ext.y_bearing)
            cr.show_text(tag)
            cr.restore()
            gbub = str(guest.get("bubble_text") or "").strip()
            if gbub and float(guest.get("remaining_s", 0.0)) > 12.0:
                short = gbub if len(gbub) <= 28 else (gbub[:26] + "…")
                cr.save()
                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
                cr.set_font_size(8.5)
                ext2 = cr.text_extents(short)
                sw2, sh2 = ext2.width + 10.0, 14.0
                sx2 = max(6.0, gx - sw2 / 2.0)
                sy2 = max(2.0, by - sh2 - 2.0)
                self._draw_rounded_rect(cr, sx2, sy2, sw2, sh2, 6.0)
                cr.set_source_rgba(0.98, 0.98, 1.0, 0.92)
                cr.fill_preserve()
                cr.set_line_width(1.0)
                cr.set_source_rgba(0.32, 0.56, 0.78, 0.72)
                cr.stroke()
                cr.set_source_rgba(0.10, 0.14, 0.22, 0.96)
                cr.move_to(sx2 + 5.0 - ext2.x_bearing, sy2 + (sh2 - ext2.height) / 2.0 - ext2.y_bearing)
                cr.show_text(short)
                cr.restore()

        def _draw_room_fore_prop(self, cr, prop):
            px, py, sz = prop["x"], prop["y"], prop["size"]
            ang = float(prop.get("angle", 0.0))
            glow = float(prop.get("glow_alpha", 0.0))
            dragging = bool(prop.get("dragging"))
            snatched = bool(prop.get("snatched"))
            # Grounded shadow directly below prop
            cr.save()
            cr.set_source_rgba(0.0, 0.0, 0.0, 0.25 if not dragging else 0.14)
            cr.translate(px, py)
            cr.scale(1.0, 0.26)
            cr.arc(0, 0, sz * 0.42, 0, math.tau)
            cr.fill()
            cr.restore()
            if glow > 0.04 or dragging:
                cr.save()
                r, g, b = (1.0, 0.42, 0.36) if snatched else ((0.98, 0.86, 0.32) if dragging else (0.32, 0.88, 1.0))
                rad = sz * 0.72
                grad = cairo.RadialGradient(px, py - sz * 0.46, 4, px, py - sz * 0.46, rad)
                grad.add_color_stop_rgba(0.0, r, g, b, max(0.32, glow * 0.55))
                grad.add_color_stop_rgba(1.0, r, g, b, 0.0)
                cr.set_source(grad)
                cr.arc(px, py - sz * 0.46, rad, 0, math.tau)
                cr.fill()
                cr.restore()
            cr.save()
            cr.translate(px, py - sz * 0.45)
            cr.rotate(ang)
            cr.translate(-px, -(py - sz * 0.45))
            self._draw_furniture(cr, prop)
            cr.restore()

        def _on_draw(self, _widget, cr):
            alloc = self.get_allocation()
            key = self.sm.current_frame_key()
            pb = self.pixbufs.get(key) or self.pixbufs.get("idle")
            if pb is None:
                return False
            eng_pre = getattr(self, "_sprite_engine", None)
            if eng_pre is not None and getattr(eng_pre, "engine_id", "") == "flipbook_cel":
                cel_idx = int(eng_pre.get_cel_frame_index()) if callable(getattr(eng_pre, "get_cel_frame_index", None)) else 0
                pdir = getattr(self, "_current_pack_dir", None)
                if pdir is not None:
                    cel_cand = Path(pdir) / f"{key}_{cel_idx}.png"
                    if cel_cand.is_file():
                        cel_pb = self._get_cached_pixbuf(cel_cand, max(pb.get_width(), pb.get_height()))
                        if cel_pb is not None:
                            pb = cel_pb
                            key = f"{key}_{cel_idx}"
            ctx_var = str(getattr(self, "context_variant", "") or "").strip().lower()
            if ctx_var and key in ("idle", "talk", "happy", "thinking"):
                pdir_v = getattr(self, "_current_pack_dir", None)
                if pdir_v is not None:
                    var_cand = Path(pdir_v) / f"variant_{ctx_var}.png"
                    if var_cand.is_file():
                        var_pb = self._get_cached_pixbuf(var_cand, max(pb.get_width(), pb.get_height()))
                        if var_pb is not None:
                            pb = var_pb
                            key = f"variant_{ctx_var}"
            pb = self._get_fx_pixbuf(key if key in self.pixbufs else key, pb)

            pose = (
                self.sm.get_render_pose()
                if hasattr(self.sm, "get_render_pose")
                else {
                    "tilt_rad": self.sm.tilt_rad,
                    "scale_x": self.sm.scale_x,
                    "scale_y": self.sm.scale_y,
                    "bounce_y": self.sm.bounce_y,
                    "shake_x": self.sm.shake_x,
                    "head_shear": 0.0,
                }
            )
            if eng_pre is not None and callable(getattr(eng_pre, "modify_pose", None)):
                pose = eng_pre.modify_pose(dict(pose), self.sm)
            pw = pb.get_width()
            ph = pb.get_height()
            hover_y = self.sm.hover_offset_y() if hasattr(self.sm, "hover_offset_y") else 0.0
            amp = abs(float(getattr(self.sm, "float_amplitude", 0.0) or 0.0))
            stage_x = alloc.width / 2.0
            stage_y = alloc.height - 8.0 - amp
            walk_bob = (-abs(math.sin(self._roam_walk_phase)) * 4.0) if (self._roam_walk_phase > 0.0) else 0.0
            room_plan = None
            m25 = None
            if self.room_stage is not None and self.room_stage.enabled:
                room_plan = self.room_stage.compute_room_plan(
                    alloc.width,
                    alloc.height,
                    stage_x,
                    stage_y,
                    pw,
                    ph,
                    live_states=getattr(self, "_bridge_live_states", None),
                    mascot_offset_x=self._roam_offset_x,
                )
                m25 = room_plan.get("mascot_25d") or {}
                self._draw_room_backdrop(cr, room_plan, alloc)

            if m25 is not None:
                slide_dx = float(m25.get("slide_dx", 0.0) or 0.0)
                d_scale = float(m25.get("depth_scale", 1.0) or 1.0)
                eff_stage_y = float(m25.get("foot_y", stage_y))
                mascot_visible = bool(m25.get("visible", True))
                eff_facing = m25.get("facing_override")
                if eff_facing is None:
                    eff_facing = self._roam_facing
                if m25.get("walking_override"):
                    walk_bob = -abs(math.sin(self.sm.elapsed_s * 9.5)) * 5.0
                anchor_x = stage_x + pose["shake_x"] + self._roam_offset_x + slide_dx
                anchor_y = eff_stage_y + pose["bounce_y"] + hover_y + self._roam_offset_y + walk_bob
            else:
                d_scale = 1.0
                eff_stage_y = stage_y
                mascot_visible = True
                eff_facing = self._roam_facing
                anchor_x = stage_x + pose["shake_x"] + self._roam_offset_x
                anchor_y = stage_y + pose["bounce_y"] + hover_y + self._roam_offset_y + walk_bob

            # Record live head hitbox for tactile petting gestures
            eff_pw = pw * d_scale
            eff_ph = ph * d_scale
            self._last_mascot_head_rect = (
                anchor_x - eff_pw * 0.44,
                anchor_y - eff_ph * 0.96,
                anchor_x + eff_pw * 0.44,
                anchor_y - eff_ph * 0.36,
            )

            # True Y-sorted painter's depth ordering in 2.5D Room Mode
            behind_items = []
            front_items = []
            if room_plan is not None:
                for b_furn in room_plan["back_furniture"]:
                    (behind_items if float(b_furn.get("sort_y", 0.0)) <= eff_stage_y else front_items).append(("furn", b_furn))
                if room_plan.get("guest"):
                    g = room_plan["guest"]
                    (behind_items if float(g.get("sort_y", 0.0)) <= eff_stage_y else front_items).append(("guest", g))
                for f_prop in room_plan["fore_props"]:
                    (behind_items if float(f_prop.get("sort_y", eff_stage_y + 1.0)) <= eff_stage_y else front_items).append(("fore", f_prop))
                behind_items.sort(key=lambda t: float(t[1].get("sort_y", 0.0)))
                front_items.sort(key=lambda t: float(t[1].get("sort_y", 0.0)))
                for kind_i, it_i in behind_items:
                    if kind_i == "furn":
                        self._draw_furniture(cr, it_i)
                    elif kind_i == "guest":
                        self._draw_room_guest(cr, it_i)
                    else:
                        self._draw_room_fore_prop(cr, it_i)

            self._draw_stage_back(cr, stage_x, stage_y, pw, ph)

            decor_plan = None
            if self.decor_stage is not None and self.decor_stage.has_active_decor():
                decor_plan = self.decor_stage.compute_render_plan(
                    anchor_x, anchor_y, eff_pw, eff_ph, stage_anchor=(stage_x, eff_stage_y)
                )
                for charm in decor_plan["behind"]:
                    self._draw_charm(cr, charm)
                for furn in decor_plan["furniture"]:
                    self._draw_furniture(cr, furn)

            if not mascot_visible:
                # Empty Room ambiance: gentle floating sunbeam motes
                cr.save()
                for mi in range(6):
                    mx = alloc.width * (0.20 + 0.12 * mi) + math.sin(self.sm.elapsed_s * 0.4 + mi * 1.3) * 14.0
                    my = alloc.height * (0.28 + 0.07 * (mi % 3)) + math.cos(self.sm.elapsed_s * 0.35 + mi) * 10.0
                    cr.set_source_rgba(1.0, 0.96, 0.82, 0.25 + 0.12 * math.sin(self.sm.elapsed_s * 1.2 + mi))
                    cr.arc(mx, my, 2.2, 0, math.tau)
                    cr.fill()
                cr.restore()
            else:
                if room_plan is not None and room_plan.get("room_25d_enabled"):
                    cr.save()
                    cr.set_source_rgba(0.0, 0.0, 0.0, 0.22)
                    cr.translate(anchor_x, eff_stage_y + 2.0)
                    cr.scale(1.0, 0.24)
                    cr.arc(0, 0, eff_pw * 0.34, 0, math.tau)
                    cr.fill()
                    cr.restore()

                if (self.sm.mood or "idle") == "thinking":
                    lvl = self.sm.thinking_intensity()
                    if lvl > 0.02:
                        if lvl <= 0.5:
                            t = lvl * 2.0
                            r = 0.25 + (0.55 - 0.25) * t
                            g = 0.85 + (0.45 - 0.85) * t
                            b = 1.0
                        else:
                            t = (lvl - 0.5) * 2.0
                            r = 0.55 + (0.95 - 0.55) * t
                            g = 0.45 + (0.30 - 0.45) * t
                            b = 1.0 + (0.90 - 1.0) * t
                        pulse = 0.92 + 0.08 * math.sin(self.sm.elapsed_s * (2.5 + 3.0 * lvl))
                        radius = max(eff_pw, eff_ph) * (0.36 + 0.24 * lvl) * pulse
                        alpha = min(0.38, (0.14 + 0.24 * lvl) * pulse)
                        cx = anchor_x
                        cy = anchor_y - eff_ph * 0.52
                        grad = cairo.RadialGradient(cx, cy, radius * 0.08, cx, cy, radius)
                        grad.add_color_stop_rgba(0.0, r, g, b, alpha)
                        grad.add_color_stop_rgba(0.55, r, g, b, alpha * 0.45)
                        grad.add_color_stop_rgba(1.0, r, g, b, 0.0)
                        cr.save()
                        cr.set_source(grad)
                        cr.arc(cx, cy, radius, 0, math.tau)
                        cr.fill()
                        cr.restore()

                cr.save()
                if self.stage_frame == "portal":
                    cr.rectangle(0.0, 0.0, alloc.width, stage_y - 2.0)
                    cr.clip()
                elif self.stage_frame == "desk":
                    cr.rectangle(0.0, 0.0, alloc.width, stage_y - 4.0)
                    cr.clip()
                eng = getattr(self, "_sprite_engine", None)
                use_rig = bool(eng is not None and getattr(eng, "uses_rig", False))
                rig_drawn = False
                if eng is not None and getattr(eng, "renders_procedural", False) and callable(getattr(eng, "draw_procedural", None)):
                    eng.draw_procedural(cr, self.sm, anchor_x, anchor_y, eff_pw, eff_ph)
                    rig_drawn = True
                if not rig_drawn and use_rig:
                    rig, is_mem = self._ensure_in_memory_rig()
                    if rig is not None:
                        transforms = eng.solve_rig(
                            rig,
                            self.sm,
                            target_w=eff_pw,
                            target_h=eff_ph,
                            anchor_x=anchor_x,
                            anchor_y=anchor_y,
                        )
                        pins_to_draw = []
                        for tr in transforms:
                            part_pb = self._get_rig_part_pixbuf(tr, is_mem)
                            if part_pb is None:
                                continue
                            part_pb = self._get_fx_pixbuf(f"rig_{tr['id']}_{tr['state_key']}_{part_pb.get_width()}x{part_pb.get_height()}", part_pb) if self.sprite_fx != "none" else part_pb
                            if tr.get("wire_rod"):
                                rx0, ry0, rx1, ry1 = tr["wire_rod"]
                                cr.save()
                                cr.set_line_width(1.4)
                                cr.set_source_rgba(0.68, 0.72, 0.78, 0.65)
                                cr.move_to(rx0, ry0)
                                cr.line_to(rx1, ry1)
                                cr.stroke()
                                cr.arc(rx1, ry1, 2.2, 0, math.tau)
                                cr.stroke()
                                cr.restore()
                            if tr.get("linkage_bar"):
                                lx0, ly0, lx1, ly1 = tr["linkage_bar"]
                                cr.save()
                                cr.set_line_width(2.2)
                                cr.set_source_rgba(0.88, 0.82, 0.68, 0.72)
                                cr.move_to(lx0, ly0)
                                cr.line_to(lx1, ly1)
                                cr.stroke()
                                cr.restore()
                            if tr.get("paper_shadow"):
                                cr.save()
                                cr.translate(tr["x"] + 3.0, tr["y"] + 4.0)
                                cr.rotate(tr["angle_rad"])
                                cr.scale(tr["scale_x"], tr["scale_y"])
                                cr.translate(-tr["pivot_x"], -tr["pivot_y"])
                                Gdk.cairo_set_source_pixbuf(cr, part_pb, 0, 0)
                                cr.paint_with_alpha(0.22)
                                cr.restore()
                            cr.save()
                            cr.translate(tr["x"], tr["y"])
                            cr.rotate(tr["angle_rad"])
                            cr.scale(tr["scale_x"], tr["scale_y"])
                            cr.translate(-tr["pivot_x"], -tr["pivot_y"])
                            Gdk.cairo_set_source_pixbuf(cr, part_pb, 0, 0)
                            cr.paint()
                            if tr.get("paper_backface"):
                                cr.set_source_rgba(0.95, 0.91, 0.82, 0.55)
                                cr.paint_with_alpha(0.55)
                            elif tr.get("paper_edge"):
                                cr.set_source_rgba(0.98, 0.96, 0.92, 0.88)
                                cr.set_line_width(3.0)
                                cr.rectangle(0, 0, tr["w"], tr["h"])
                                cr.stroke()
                            cr.restore()
                            if tr["joint_pin"] != "none":
                                pins_to_draw.append((tr["pin_x"], tr["pin_y"], tr["joint_pin"], tr["angle_rad"]))
                            rig_drawn = True
                        for px_j, py_j, kind_j, ang_j in pins_to_draw:
                            self._draw_joint_pin(cr, px_j, py_j, kind_j, ang_j)
                if not rig_drawn:
                    cr.translate(anchor_x, anchor_y)
                    cr.rotate(pose["tilt_rad"])
                    if abs(pose.get("head_shear", 0.0)) > 1e-4:
                        cr.transform(cairo.Matrix(1.0, 0.0, pose["head_shear"], 1.0, 0.0, 0.0))
                    flip_x = -1.0 if eff_facing < 0 else 1.0
                    cr.scale(pose["scale_x"] * flip_x * d_scale, pose["scale_y"] * d_scale)
                    cr.translate(-pw / 2.0, -ph)
                    Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
                    cr.paint()
                cr.restore()

                if eng is not None and callable(getattr(eng, "draw_overlay", None)):
                    eng.draw_overlay(cr, self.sm, anchor_x, anchor_y, eff_pw, eff_ph)

                self._draw_accessory_overlay(cr, anchor_x, anchor_y, eff_pw, eff_ph)

            self._draw_stage_front(cr, stage_x, stage_y, pw, ph)

            if decor_plan is not None:
                for charm in decor_plan["front"]:
                    self._draw_charm(cr, charm)
                self._draw_mini_agents(cr, decor_plan["mini_agents"])

            if room_plan is not None:
                for kind_i, it_i in front_items:
                    if kind_i == "furn":
                        self._draw_furniture(cr, it_i)
                    elif kind_i == "guest":
                        self._draw_room_guest(cr, it_i)
                    else:
                        self._draw_room_fore_prop(cr, it_i)

            if mascot_visible:
                self._draw_particles(cr, anchor_x, anchor_y)
            if room_plan is not None:
                self._draw_room_hover_tooltip(cr, room_plan, alloc)
            return False

    return _PngTuberCanvas(pack, state_machine, stage=decor_stage, r_stage=room_stage)
