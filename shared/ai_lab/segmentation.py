"""Minimal image encoding helper used by the standalone Desktop Companion."""

import base64
import io

from PIL import Image


def prepare_image_for_api(pil_rgb, max_dim=640):
    """Resize PIL RGB image to max_dim and encode as base64 PNG."""
    img = pil_rgb.convert("RGB")
    w, h = img.size
    if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        nw = max(1, int(round(w * scale)))
        nh = max(1, int(round(h * scale)))
        img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64_str = base64.b64encode(buf.getvalue()).decode("ascii")
    return b64_str, "image/png", img.size
