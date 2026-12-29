"""Mail-Order Furniture Desk: NB3 batch queue, optional single-shot Gemini Express API & prop chroma-keying."""

from __future__ import annotations

import base64
from collections import deque
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any, Callable, Dict, List, Optional, Tuple
import urllib.error
import urllib.request
import uuid

from .decor import FURNITURE_CATALOG
from .rooms import DEFAULT_ROOMS_DIR, _atomic_write_text, load_room_decor, sanitize_room_id, save_room_decor

_BUILTIN_IDS = frozenset(f["id"] for f in FURNITURE_CATALOG)
_MAX_ORDERS = 60
VALID_ORDER_STATUSES = ("ordered", "quota_paused", "delivered", "cancelled")

ORDER_STYLE_PRESETS: Dict[str, Dict[str, str]] = {
    "sticker_cutout": {
        "label": "Die-Cut Sticker Cutout",
        "prompt_hint": (
            "hand-cut paper craft sticker illustration with subtle matte grain, "
            "clean thick dark ink outline, flat cozy shading, crisp warm-white die-cut rim"
        ),
    },
    "pen_ink": {
        "label": "Pen & Ink + Marker Sketch",
        "prompt_hint": (
            "loose fine-liner fountain pen and ink sketch with cross-hatching, "
            "selective muted marker color accents, authentic sketchbook notebook feel"
        ),
    },
    "pixel_dither": {
        "label": "16-Bit Pixel Art (Bayer Dither)",
        "prompt_hint": (
            "crisp 16-bit retro pixel art prop with limited nostalgic palette, "
            "deliberate checkerboard dithering, sharp nearest-neighbor silhouette"
        ),
    },
    "cel_flat": {
        "label": "Crisp Cel-Shaded Cartoon",
        "prompt_hint": (
            "clean indie-game 2D vector cel-shaded illustration, bold readable shapes, "
            "sharp dark outlines, two-tone flat shading with zero glossy 3D sheen"
        ),
    },
    "blueprint": {
        "label": "Technical Blueprint Drafting",
        "prompt_hint": (
            "architectural drafting illustration with crisp cyan-and-white technical linework "
            "over matte deep Prussian navy blueprint shading, clean isometric elevation"
        ),
    },
    "woodcut_cozy": {
        "label": "Cozy Print / Woodcut Grain",
        "prompt_hint": (
            "warm indie risograph and woodcut print aesthetic, muted vintage pigments, "
            "gentle paper fiber grain, charming storybook proportion"
        ),
    },
    "diorama_clay": {
        "label": "Matte Miniature Clay Prop",
        "prompt_hint": (
            "hand-sculpted matte polymer clay tabletop miniature prop, soft studio diffused lighting, "
            "slightly rounded tactile handcrafted edges"
        ),
    },
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _orders_path(rooms_dir: Optional[Path | str] = None) -> Path:
    base = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    d = base / "_peer_broker"
    d.mkdir(parents=True, exist_ok=True)
    return d / "furniture_orders.json"


def _read_orders(rooms_dir: Optional[Path | str] = None) -> List[Dict[str, Any]]:
    p = _orders_path(rooms_dir)
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
    except (OSError, json.JSONDecodeError):
        pass
    return []


def _write_orders(items: List[Dict[str, Any]], rooms_dir: Optional[Path | str] = None) -> None:
    _atomic_write_text(_orders_path(rooms_dir), json.dumps(items[-_MAX_ORDERS:], indent=2, ensure_ascii=False) + "\n")


def sanitize_furniture_id(name: str) -> str:
    """Normalize a custom furniture name into a safe, non-colliding catalog ID (max 36 chars)."""
    slug = re.sub(r"[^a-z0-9]+", "_", str(name or "").strip().lower()).strip("_")
    if not slug:
        slug = f"prop_{uuid.uuid4().hex[:6]}"
    if slug in _BUILTIN_IDS or not slug.startswith("custom_"):
        slug = f"custom_{slug}"
    return slug[:36].rstrip("_")


def build_nb3_furniture_prompt(item_name: str, description: str = "", style_preset: str = "sticker_cutout") -> str:
    """Compose a style-consistent prompt for NB3 / Gemini prop generation."""
    preset = ORDER_STYLE_PRESETS.get(str(style_preset or "").strip().lower()) or ORDER_STYLE_PRESETS["sticker_cutout"]
    desc = str(description or "").strip()
    subject = f"{item_name} ({desc})" if desc else str(item_name)
    return (
        f"A single cozy desktop-companion room prop: {subject}. "
        f"Art style: {preset['prompt_hint']}. "
        "Centered full object with comfortable margin, isolated single prop on solid bright neon green #00FF00 background, "
        "no floor cast shadow onto green, no text, no labels, no watermark."
    )


def place_furniture_order(
    app_id: str,
    item_name: str,
    description: str = "",
    style_preset: str = "sticker_cutout",
    layer: str = "back",
    slot: str = "right",
    requested_by: str = "user",
    action: Optional[Dict[str, Any]] = None,
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Queue a new Mail-Order furniture item awaiting NB3 batch or Express API delivery."""
    clean_app = sanitize_room_id(app_id)
    clean_name = " ".join(str(item_name or "").split())[:64]
    if not clean_name:
        return {"ok": False, "error": "item_name is required"}
    style = str(style_preset or "sticker_cutout").strip().lower()
    if style not in ORDER_STYLE_PRESETS:
        style = "sticker_cutout"
    lyr = "fore" if str(layer or "back").strip().lower() == "fore" else "back"
    slt = "left" if str(slot or "right").strip().lower() == "left" else "right"
    item_id = sanitize_furniture_id(clean_name)
    nb3_prompt = build_nb3_furniture_prompt(clean_name, description=description, style_preset=style)
    now = _now_iso()
    order: Dict[str, Any] = {
        "id": f"ord_{uuid.uuid4().hex[:8]}",
        "app_id": clean_app,
        "item_id": item_id,
        "item_name": clean_name,
        "description": str(description or "").strip()[:300],
        "style_preset": style,
        "layer": lyr,
        "slot": slt,
        "requested_by": str(requested_by or "user").strip()[:40],
        "status": "ordered",
        "nb3_prompt": nb3_prompt,
        "note": "Queued for Antigravity NB3 batch fulfillment or optional Express API delivery.",
        "delivered_path": "",
        "created_at": now,
        "updated_at": now,
    }
    if isinstance(action, dict) and action.get("kind"):
        order["action"] = dict(action)
    orders = _read_orders(rooms_dir)
    orders.append(order)
    _write_orders(orders, rooms_dir=rooms_dir)
    return {"ok": True, "order": order}


def list_furniture_orders(
    app_id: Optional[str] = None,
    status: Optional[str] = None,
    rooms_dir: Optional[Path | str] = None,
) -> List[Dict[str, Any]]:
    """Return Mail-Order requests newest-first, optionally filtered by companion or status."""
    orders = _read_orders(rooms_dir)
    f_app = sanitize_room_id(app_id) if app_id else ""
    f_st = str(status or "").strip().lower()
    out: List[Dict[str, Any]] = []
    for ord_doc in reversed(orders):
        if f_app and str(ord_doc.get("app_id") or "").lower() != f_app:
            continue
        if f_st and str(ord_doc.get("status") or "").lower() != f_st:
            continue
        out.append(ord_doc)
    return out


def update_furniture_order(
    order_id: str,
    *,
    status: Optional[str] = None,
    note: Optional[str] = None,
    delivered_path: Optional[str] = None,
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Update status/note/delivered_path for an existing Mail-Order record."""
    oid = str(order_id or "").strip()
    orders = _read_orders(rooms_dir)
    for ord_doc in orders:
        if str(ord_doc.get("id") or "") == oid:
            if status is not None:
                st = str(status).strip().lower()
                if st in VALID_ORDER_STATUSES:
                    ord_doc["status"] = st
            if note is not None:
                ord_doc["note"] = str(note).strip()[:300]
            if delivered_path is not None:
                ord_doc["delivered_path"] = str(delivered_path).strip()
            ord_doc["updated_at"] = _now_iso()
            _write_orders(orders, rooms_dir=rooms_dir)
            return {"ok": True, "order": ord_doc}
    return {"ok": False, "error": f"Order not found: {order_id}"}


def cancel_furniture_order(order_id: str, rooms_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    return update_furniture_order(
        order_id,
        status="cancelled",
        note="Cancelled by user.",
        rooms_dir=rooms_dir,
    )


def chroma_key_and_fit_prop(
    src_path: Path | str,
    dst_path: Path | str,
    auto_chroma_key: bool = True,
    canvas_size: int = 512,
) -> Path:
    """Edge-flood chroma-key neon-green/solid corners (preserving pre-transparent PNGs) and bottom-center."""
    import numpy as np
    from PIL import Image

    src = Path(src_path)
    dst = Path(dst_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as raw:
        im = raw.convert("RGBA")

    arr = np.array(im, dtype=np.int16)
    h, w, _ = arr.shape
    corners = [
        arr[0, 0],
        arr[0, w - 1],
        arr[h - 1, 0],
        arr[h - 1, w - 1],
    ]
    already_transparent = all(int(c[3]) < 20 for c in corners)

    if auto_chroma_key and not already_transparent and h > 4 and w > 4:
        is_green_bg = all(int(c[1]) > 180 and (int(c[1]) - max(int(c[0]), int(c[2]))) > 55 for c in corners)
        if is_green_bg:
            bg_mask = (arr[:, :, 1] > 140) & ((arr[:, :, 1] - np.maximum(arr[:, :, 0], arr[:, :, 2])) > 38)
        else:
            # Uniform corner background check (within Euclidean distance 24 across >=3 corners)
            ref = np.array([np.median([c[i] for c in corners]) for i in range(3)], dtype=np.float32)
            corner_dists = [float(np.linalg.norm(c[:3].astype(np.float32) - ref)) for c in corners]
            if sum(1 for d in corner_dists if d < 28.0) >= 3:
                dist = np.linalg.norm(arr[:, :, :3].astype(np.float32) - ref[None, None, :], axis=2)
                bg_mask = dist < 34.0
            else:
                bg_mask = None

        if bg_mask is not None:
            visited = np.zeros((h, w), dtype=bool)
            q: deque[Tuple[int, int]] = deque()
            for x in range(w):
                if bg_mask[0, x]:
                    visited[0, x] = True
                    q.append((0, x))
                if bg_mask[h - 1, x] and not visited[h - 1, x]:
                    visited[h - 1, x] = True
                    q.append((h - 1, x))
            for y in range(h):
                if bg_mask[y, 0] and not visited[y, 0]:
                    visited[y, 0] = True
                    q.append((y, 0))
                if bg_mask[y, w - 1] and not visited[y, w - 1]:
                    visited[y, w - 1] = True
                    q.append((y, w - 1))
            while q:
                cy, cx = q.popleft()
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and bg_mask[ny, nx]:
                        visited[ny, nx] = True
                        q.append((ny, nx))
            arr[visited, 3] = 0
            if is_green_bg:
                # Light green despill on remaining opaque edge pixels
                r = arr[:, :, 0]
                g = arr[:, :, 1]
                b = arr[:, :, 2]
                spill = g > np.maximum(r, b)
                arr[:, :, 1] = np.where(spill & (arr[:, :, 3] > 0), np.minimum(g, np.maximum(r, b) + 18), g)

    keyed = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGBA")
    bbox = keyed.getbbox()
    if bbox is None:
        out = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        out.save(dst, format="PNG")
        return dst

    crop = keyed.crop(bbox)
    cw, ch = crop.size
    target_max = int(round(canvas_size * 0.86))
    scale = min(target_max / float(max(cw, 1)), target_max / float(max(ch, 1)))
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))
    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    px = (canvas_size - nw) // 2
    py = max(0, canvas_size - int(round(canvas_size * 0.04)) - nh)
    out.paste(resized, (px, py))
    out.save(dst, format="PNG")
    return dst


def _register_custom_catalog_entry(
    furn_dir: Path,
    item_entry: Dict[str, Any],
) -> Path:
    cat_path = furn_dir / "_custom_catalog.json"
    items: List[Dict[str, Any]] = []
    if cat_path.is_file():
        try:
            loaded = json.loads(cat_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                items = [x for x in loaded if isinstance(x, dict)]
        except (OSError, json.JSONDecodeError):
            items = []
    replaced = False
    for idx, cur in enumerate(items):
        if str(cur.get("id") or "") == item_entry["id"]:
            items[idx] = item_entry
            replaced = True
            break
    if not replaced:
        items.append(item_entry)
    _atomic_write_text(cat_path, json.dumps(items, indent=2, ensure_ascii=False) + "\n")
    return cat_path


def deliver_furniture_image(
    order_id: str,
    source_image_path: str | Path,
    auto_chroma_key: bool = True,
    pin_to_room: bool = True,
    rooms_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Process, save into room decor, register in _custom_catalog.json, optionally pin, and mark delivered."""
    oid = str(order_id or "").strip()
    orders = _read_orders(rooms_dir)
    target_order = next((o for o in orders if str(o.get("id") or "") == oid), None)
    if target_order is None:
        return {"ok": False, "error": f"Order not found: {order_id}"}

    src = Path(source_image_path).expanduser()
    if not src.is_file():
        return {"ok": False, "error": f"Source image not found: {src}"}

    app_id = sanitize_room_id(target_order["app_id"])
    item_id = sanitize_furniture_id(target_order.get("item_id") or target_order["item_name"])
    base = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    furn_dir = base / app_id / "decor" / "furniture"
    furn_dir.mkdir(parents=True, exist_ok=True)
    dst_png = furn_dir / f"{item_id}.png"

    chroma_key_and_fit_prop(src, dst_png, auto_chroma_key=auto_chroma_key)

    layer = "fore" if target_order.get("layer") == "fore" else "back"
    slot = "left" if target_order.get("slot") == "left" else "right"
    cat_entry: Dict[str, Any] = {
        "id": item_id,
        "label": target_order["item_name"],
        "slot": slot,
        "layer": layer,
        "category": "custom",
        "unlock_xp": 0,
        "style_preset": target_order.get("style_preset") or "sticker_cutout",
        "tool_bindings": (),
    }
    if isinstance(target_order.get("action"), dict):
        cat_entry["action"] = dict(target_order["action"])
    _register_custom_catalog_entry(furn_dir, cat_entry)

    if pin_to_room:
        decor = load_room_decor(app_id, rooms_dir=rooms_dir)
        key = "room_fore_props" if layer == "fore" else "room_back_decor"
        cur_list = list(decor.get(key) or [])
        if item_id not in cur_list:
            cur_list.append(item_id)
            decor[key] = cur_list
            save_room_decor(app_id, decor, rooms_dir=rooms_dir)

    upd = update_furniture_order(
        oid,
        status="delivered",
        note=f"Delivered to {dst_png.name}" + (" and pinned to room." if pin_to_room else "."),
        delivered_path=str(dst_png),
        rooms_dir=rooms_dir,
    )
    return {
        "ok": True,
        "order": upd["order"],
        "item": cat_entry,
        "delivered_path": str(dst_png),
    }


def _default_post_json(url: str, payload: Dict[str, Any], timeout_s: float = 45.0) -> Tuple[int, str]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return int(resp.status), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        return int(exc.code), body
    except Exception as exc:
        return 0, str(exc)


def try_express_gemini_delivery(
    order_id: str,
    config: Optional[Dict[str, Any]] = None,
    rooms_dir: Optional[Path | str] = None,
    http_fn: Optional[Callable[[str, Dict[str, Any]], Tuple[int, str]]] = None,
) -> Dict[str, Any]:
    """Single-shot Gemini API image generation for a Mail-Order prop (ZERO auto-retries on 429/503)."""
    oid = str(order_id or "").strip()
    orders = _read_orders(rooms_dir)
    target = next((o for o in orders if str(o.get("id") or "") == oid), None)
    if target is None:
        return {"ok": False, "status": "missing", "error": f"Order not found: {order_id}"}

    cfg = config if isinstance(config, dict) else {}
    api_key = str(cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return {
            "ok": False,
            "status": target.get("status", "ordered"),
            "error": "No Gemini API key configured — order remains queued for Antigravity NB3 delivery.",
        }

    model = str(cfg.get("image_gen_model") or "gemini-2.5-flash-image").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": target["nb3_prompt"]}]}],
        "generationConfig": {"responseModalities": ["IMAGE"]},
    }
    poster = http_fn or (lambda u, p: _default_post_json(u, p, timeout_s=45.0))
    status_code, body_txt = poster(url, payload)

    if status_code in (429, 503) or (status_code >= 400 and ("quota" in body_txt.lower() or "rate" in body_txt.lower())):
        note = "Quota paused (HTTP 429/503) — retry manually later or ask Antigravity to fulfill via NB3 batch."
        update_furniture_order(oid, status="quota_paused", note=note, rooms_dir=rooms_dir)
        return {"ok": False, "status": "quota_paused", "http_status": status_code, "error": note}

    if status_code < 200 or status_code >= 300:
        err_msg = f"Gemini image API error (HTTP {status_code}): {body_txt[:200]}"
        update_furniture_order(oid, note=err_msg, rooms_dir=rooms_dir)
        return {"ok": False, "status": target.get("status", "ordered"), "http_status": status_code, "error": err_msg}

    try:
        doc = json.loads(body_txt)
        parts = doc["candidates"][0]["content"]["parts"]
        inline = next((p.get("inlineData") for p in parts if isinstance(p, dict) and p.get("inlineData")), None)
        if not inline or not inline.get("data"):
            raise ValueError("No inlineData image returned")
        raw_bytes = base64.b64decode(inline["data"])
    except Exception as exc:
        err_msg = f"Could not decode Gemini image response: {exc}"
        update_furniture_order(oid, note=err_msg, rooms_dir=rooms_dir)
        return {"ok": False, "status": target.get("status", "ordered"), "error": err_msg}

    base = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    tmp_dir = base / sanitize_room_id(target["app_id"]) / "decor" / "furniture"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_src = tmp_dir / f".{oid}_express.png"
    try:
        tmp_src.write_bytes(raw_bytes)
        return deliver_furniture_image(oid, tmp_src, auto_chroma_key=True, pin_to_room=True, rooms_dir=rooms_dir)
    finally:
        tmp_src.unlink(missing_ok=True)
