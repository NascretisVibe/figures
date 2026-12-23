"""Inline media attachment helpers (image, audio, video, PDF) for Figures chat."""

import base64
import io
from pathlib import Path
import urllib.parse

from PIL import Image

MAX_INLINE_MEDIA_BYTES = 15 * 1024 * 1024  # 15 MB raw (~20 MB base64)
MAX_TOTAL_MEDIA_BYTES = 18 * 1024 * 1024
MAX_ATTACHMENTS_PER_TURN = 5
MAX_IMAGE_DIM = 1600
PNG_SOFT_CAP_BYTES = 4 * 1024 * 1024

IMAGE_MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}

AUDIO_MIME_MAP = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".weba": "audio/webm",
}

VIDEO_MIME_MAP = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
    ".mpeg": "video/mpeg",
    ".mpg": "video/mpeg",
}

DOC_MIME_MAP = {
    ".pdf": "application/pdf",
}

SUPPORTED_MIME_MAP = {
    **IMAGE_MIME_MAP,
    **AUDIO_MIME_MAP,
    **VIDEO_MIME_MAP,
    **DOC_MIME_MAP,
}


class MediaAttachmentError(ValueError):
    """Raised when a file or clipboard payload cannot be attached."""


def classify_mime_kind(mime_type):
    """Return high-level media kind ('image', 'audio', 'video', 'document', or 'other')."""
    mt = str(mime_type or "").strip().lower()
    if mt.startswith("image/"):
        return "image"
    if mt.startswith("audio/"):
        return "audio"
    if mt.startswith("video/"):
        return "video"
    if mt == "application/pdf":
        return "document"
    return "other"


def infer_mime_type(path):
    """Infer a supported MIME type from file extension, or return empty string."""
    ext = Path(path).suffix.lower()
    return SUPPORTED_MIME_MAP.get(ext, "")


def format_byte_size(num_bytes):
    """Human-readable compact byte size string."""
    n = max(0, int(num_bytes or 0))
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def media_kind_icon(kind):
    """Compact icon glyph for attachment chips."""
    return {
        "image": "🖼",
        "audio": "🎵",
        "video": "🎬",
        "document": "📄",
    }.get(str(kind or ""), "📎")


def _normalize_image_bytes(raw_bytes, mime_type, max_dim=MAX_IMAGE_DIM):
    """Downscale oversized images and convert BMP to PNG while keeping UI screenshots crisp."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            is_anim = bool(getattr(img, "is_animated", False) and getattr(img, "n_frames", 1) > 1)
            if is_anim:
                return raw_bytes, mime_type

            w, h = img.size
            needs_resize = max(w, h) > max_dim
            needs_convert = mime_type == "image/bmp"

            if not needs_resize and not needs_convert and len(raw_bytes) <= PNG_SOFT_CAP_BYTES:
                return raw_bytes, mime_type

            work = img.copy()
            if needs_resize:
                work.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

            has_alpha = work.mode in ("RGBA", "LA") or ("transparency" in work.info)
            if mime_type in ("image/png", "image/bmp") or has_alpha:
                out = io.BytesIO()
                if work.mode not in ("RGB", "RGBA", "L", "LA", "P"):
                    work = work.convert("RGBA" if has_alpha else "RGB")
                work.save(out, format="PNG", optimize=True)
                png_bytes = out.getvalue()
                if len(png_bytes) <= PNG_SOFT_CAP_BYTES:
                    return png_bytes, "image/png"
                # Too large as PNG — fall back to high-quality JPEG.
                rgb = work.convert("RGB")
                jout = io.BytesIO()
                rgb.save(jout, format="JPEG", quality=90, optimize=True)
                return jout.getvalue(), "image/jpeg"

            if mime_type == "image/webp":
                out = io.BytesIO()
                work.save(out, format="WEBP", quality=88)
                return out.getvalue(), "image/webp"

            rgb = work.convert("RGB")
            out = io.BytesIO()
            rgb.save(out, format="JPEG", quality=88, optimize=True)
            return out.getvalue(), "image/jpeg"
    except Exception:
        if mime_type == "image/bmp":
            raise MediaAttachmentError("Could not decode BMP image.")
        return raw_bytes, mime_type


def load_media_bytes(
    raw_bytes,
    name="attachment.png",
    mime_type="image/png",
    path="",
    max_bytes=MAX_INLINE_MEDIA_BYTES,
    max_image_dim=MAX_IMAGE_DIM,
):
    """Validate and base64-encode raw media bytes into an attachment dict."""
    if not raw_bytes:
        raise MediaAttachmentError("Media payload is empty.")
    mt = str(mime_type or "").strip().lower()
    kind = classify_mime_kind(mt)
    if kind == "other":
        raise MediaAttachmentError(f"Unsupported media type: {mt or 'unknown'}")

    payload_bytes = bytes(raw_bytes)
    if kind == "image":
        payload_bytes, mt = _normalize_image_bytes(payload_bytes, mt, max_dim=max_image_dim)

    size_bytes = len(payload_bytes)
    if size_bytes > max_bytes:
        raise MediaAttachmentError(
            f"'{name}' is too large ({format_byte_size(size_bytes)}; limit is {format_byte_size(max_bytes)})."
        )

    b64_data = base64.b64encode(payload_bytes).decode("ascii")
    return {
        "name": str(name or "attachment"),
        "mime_type": mt,
        "data": b64_data,
        "kind": classify_mime_kind(mt),
        "size_bytes": size_bytes,
        "path": str(path or ""),
    }


def load_media_file(file_path, max_bytes=MAX_INLINE_MEDIA_BYTES, max_image_dim=MAX_IMAGE_DIM):
    """Read and prepare a local image/audio/video/PDF file for inline multimodal sending."""
    p = Path(file_path).expanduser()
    if not p.is_file():
        raise MediaAttachmentError(f"File not found: {p}")
    mime_type = infer_mime_type(p)
    if not mime_type:
        raise MediaAttachmentError(
            f"Unsupported file format '{p.suffix or p.name}'. Supported: PNG/JPG/WEBP/GIF/BMP, MP3/WAV/OGG/FLAC/M4A, MP4/WEBM/MOV/MKV, PDF."
        )
    # Reject huge non-image files before reading into memory.
    kind = classify_mime_kind(mime_type)
    try:
        st_size = p.stat().st_size
    except OSError as exc:
        raise MediaAttachmentError(f"Cannot access '{p.name}': {exc}") from exc
    raw_cap = max_bytes * 4 if kind == "image" else max_bytes
    if st_size > raw_cap:
        raise MediaAttachmentError(
            f"'{p.name}' is too large ({format_byte_size(st_size)}; limit is {format_byte_size(max_bytes)})."
        )
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise MediaAttachmentError(f"Could not read '{p.name}': {exc}") from exc
    return load_media_bytes(
        raw,
        name=p.name,
        mime_type=mime_type,
        path=str(p),
        max_bytes=max_bytes,
        max_image_dim=max_image_dim,
    )


def parse_file_uris(uris):
    """Extract existing local file paths from a list of file:// URIs."""
    paths = []
    for uri in uris or []:
        s = str(uri or "").strip()
        if not s:
            continue
        if s.startswith("file://"):
            parsed = urllib.parse.urlparse(s)
            local = urllib.parse.unquote(parsed.path)
            if local:
                paths.append(local)
        elif Path(s).is_file():
            paths.append(s)
    return paths


def format_media_badges(attachments):
    """Format compact, non-base64 summary line for chat transcript & history."""
    items = [a for a in (attachments or []) if isinstance(a, dict) and a.get("data")]
    if not items:
        return ""
    parts = []
    for a in items:
        name = a.get("name") or "media"
        mt = a.get("mime_type") or "application/octet-stream"
        sz = format_byte_size(a.get("size_bytes") or 0)
        parts.append(f"{name} ({mt}, {sz})" if a.get("size_bytes") else f"{name} ({mt})")
    return "[Attached: " + ", ".join(parts) + "]"
