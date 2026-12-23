"""Helium AI Companion Forge — blueprint generator + zero-cost starter RGBA sprite builder."""

from __future__ import annotations

import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageFont

from .pack_manager import DEFAULT_PACKS_DIR, export_companion_pack, sanitize_pack_id

BRIDGE_KINDS = ("auto", "krita", "blender", "cli_watcher", "http_webhook")
_SAFE_BIN_RE = re.compile(r"^[A-Za-z0-9._+-]+$")
_ALLOWED_HELP_FLAGS = frozenset({"--help", "-h", "help", "--version", "-V"})
_RAG_TEXT_EXTS = frozenset({".md", ".txt", ".rst", ".json", ".toml", ".yaml", ".yml"})
_MAX_RAG_URL_BYTES = 2 * 1024 * 1024  # 2 MB cap
_HTML_SKIP_RE = re.compile(r"<(script|style|noscript)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SHARED_DIR = _REPO_ROOT / "shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))

from ai_lab.providers import chat_complete, extract_json_block, strip_thinking  # noqa: E402


def _offline_blueprint(name: str, subject: str = "", vibe: str = "", voice_mode: str = "auto") -> Dict[str, Any]:
    clean_name = (name or "Custom Buddy").strip()
    clean_subj = (subject or clean_name).strip()
    app_id = sanitize_pack_id(clean_name)
    vibe_note = (vibe or "friendly, grounded, and concise").strip()
    return {
        "app_id": app_id,
        "display_name": f"{clean_subj} · {clean_name}",
        "mascot_name": clean_name,
        "greeting": f"{clean_name} online! Ask me anything about {clean_subj}.",
        "persona_prompt": (
            f"You are {clean_name}, a helpful companion for {clean_subj}. "
            f"Personality & vibe: {vibe_note}. Keep answers short, practical, and authentic (1-3 sentences)."
        ),
        "builtin_docs": [
            {"title": f"{clean_subj} Basics", "text": f"Start with small reversible experiments in {clean_subj} and check outputs early."},
            {"title": "Workflow Tip", "text": f"Keep notes inside the {clean_name} room folder so tips persist across chats."},
            {"title": "Troubleshooting", "text": "Inspect logs, recent changes, and minimal repro steps before guessing fixes."},
        ],
        "voice_mode": voice_mode if voice_mode else "auto",
        "furniture_style": "cyber_neon",
        "stage_accent_rgb": [0.38, 0.84, 0.98],
        "process_pattern": "",
        "visual_prompt": (
            f"Cute expressive PNGTuber bust of {clean_name}, mascot for {clean_subj}, "
            f"vibe: {vibe_note}, centered on pure solid white background, no text."
        ),
        "group": "custom",
        "version": "1.0.0",
        "author": "Companion Forge",
    }


def generate_companion_blueprint(
    name: str,
    subject: str = "",
    vibe: str = "",
    voice_mode: str = "auto",
    api_key: str = "",
    model: str = "gemini-helium",
    provider: str = "gemini",
    chat_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Generate a structured companion pack.json blueprint via Gemini 4 Helium (or offline fallback)."""
    base = _offline_blueprint(name=name, subject=subject, vibe=vibe, voice_mode=voice_mode)
    if not api_key and chat_fn is None:
        return base

    caller = chat_fn or chat_complete
    sys_prompt = (
        "You design compact desktop companion personas as strict JSON only. "
        "Return a single JSON object with keys: app_id, display_name, mascot_name, greeting, "
        "persona_prompt (1-2 grounded personality rules, never bubbly corporate fluff), "
        "builtin_docs (list of 4-5 objects with title & concise text), voice_mode "
        "(one of auto, animalese, animalese_js, samuel, utau, gibberlink, bytebeat, tracker_mod, wavetable, synth), "
        "furniture_style (sticker_cutout, watercolor, vector, retro_audio, or cyber_neon), "
        "stage_accent_rgb (3 floats in 0..1), visual_prompt (concise Nano Banana sprite description on pure white)."
    )
    user_prompt = (
        f"Create a desktop companion blueprint:\n"
        f"Name: {base['mascot_name']}\n"
        f"App/Subject: {subject or base['mascot_name']}\n"
        f"Desired Vibe: {vibe or 'clever, practical, a little quirky'}\n"
        f"Preferred Voice Mode: {voice_mode or 'auto'}"
    )
    try:
        resp = caller(
            provider=provider,
            api_key=api_key,
            model=model,
            system_prompt=sys_prompt,
            user_prompt=user_prompt,
            temperature=0.65,
            max_tokens=1600,
        )
        raw_text = resp.get("text", "") if isinstance(resp, dict) else str(resp)
        clean, _ = strip_thinking(raw_text)
        parsed = extract_json_block(clean)
        if isinstance(parsed, dict):
            base["app_id"] = sanitize_pack_id(parsed.get("app_id") or base["app_id"])
            for k in ("display_name", "mascot_name", "greeting", "persona_prompt", "visual_prompt", "furniture_style"):
                if str(parsed.get(k) or "").strip():
                    base[k] = str(parsed[k]).strip()
            if voice_mode and voice_mode != "auto":
                base["voice_mode"] = voice_mode
            elif str(parsed.get("voice_mode") or "").strip():
                base["voice_mode"] = str(parsed["voice_mode"]).strip()
            rgb = parsed.get("stage_accent_rgb")
            if isinstance(rgb, list) and len(rgb) == 3:
                try:
                    base["stage_accent_rgb"] = [max(0.0, min(1.0, float(c))) for c in rgb]
                except (TypeError, ValueError):
                    pass
            docs = parsed.get("builtin_docs")
            if isinstance(docs, list) and docs:
                clean_docs = [
                    {"title": str(d.get("title") or "Tip"), "text": str(d.get("text") or "")}
                    for d in docs
                    if isinstance(d, dict) and str(d.get("text") or "").strip()
                ]
                if clean_docs:
                    base["builtin_docs"] = clean_docs[:8]
    except Exception:
        return base
    return base


def _draw_starter_frame(
    state: str,
    monogram: str,
    accent_rgb: Tuple[int, int, int],
    size: int = 256,
) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r, g, b = accent_rgb
    dark = (max(0, int(r * 0.28)), max(0, int(g * 0.28)), max(0, int(b * 0.34)), 255)
    body = (r, g, b, 255)
    belly = (min(255, int(r * 0.35 + 165)), min(255, int(g * 0.35 + 165)), min(255, int(b * 0.35 + 165)), 255)

    # Cute rounded mascot ears + body badge
    d.polygon([(58, 92), (76, 34), (112, 72)], fill=body, outline=dark, width=5)
    d.polygon([(198, 92), (180, 34), (144, 72)], fill=body, outline=dark, width=5)
    d.rounded_rectangle((46, 62, 210, 214), radius=64, fill=body, outline=dark, width=6)
    d.rounded_rectangle((68, 92, 188, 198), radius=48, fill=belly)

    # Eyes
    if state == "blink":
        d.arc((82, 118, 114, 140), start=180, end=360, fill=dark, width=5)
        d.arc((142, 118, 174, 140), start=180, end=360, fill=dark, width=5)
    elif state == "happy":
        d.arc((82, 114, 114, 138), start=180, end=360, fill=dark, width=5)
        d.arc((142, 114, 174, 138), start=180, end=360, fill=dark, width=5)
    elif state == "sleepy":
        d.pieslice((84, 116, 112, 142), start=0, end=180, fill=dark)
        d.pieslice((144, 116, 172, 142), start=0, end=180, fill=dark)
    elif state == "alert":
        d.ellipse((82, 110, 114, 144), fill=dark)
        d.ellipse((142, 110, 174, 144), fill=dark)
        d.ellipse((90, 116, 98, 124), fill=(255, 255, 255, 255))
        d.ellipse((150, 116, 158, 124), fill=(255, 255, 255, 255))
    elif state == "thinking":
        d.ellipse((86, 114, 110, 138), fill=dark)
        d.ellipse((146, 112, 170, 136), fill=dark)
        d.ellipse((96, 118, 102, 124), fill=(255, 255, 255, 255))
        d.ellipse((156, 116, 162, 122), fill=(255, 255, 255, 255))
    else:
        d.ellipse((85, 114, 111, 140), fill=dark)
        d.ellipse((145, 114, 171, 140), fill=dark)
        d.ellipse((91, 118, 99, 126), fill=(255, 255, 255, 255))
        d.ellipse((151, 118, 159, 126), fill=(255, 255, 255, 255))

    # Mouth
    if state == "talk":
        d.ellipse((116, 148, 140, 170), fill=(62, 24, 42, 255))
    elif state == "happy":
        d.pieslice((112, 142, 144, 168), start=0, end=180, fill=(62, 24, 42, 255))
    elif state in ("sleepy", "alert"):
        d.ellipse((120, 150, 136, 166), fill=(62, 24, 42, 255))
    else:
        d.arc((112, 144, 144, 162), start=15, end=165, fill=dark, width=4)

    # Small monogram crest on lower belly
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
    bbox = d.textbbox((0, 0), monogram, font=font)
    tw = bbox[2] - bbox[0]
    d.text((128 - tw // 2, 173), monogram, font=font, fill=dark)
    return img


def generate_starter_pack_sprites(
    out_dir: Path | str,
    mascot_name: str,
    accent_rgb: Sequence[float] = (0.38, 0.84, 0.98),
    size: int = 256,
) -> List[Path]:
    """Render 7 crisp zero-cost transparent RGBA starter sprites + character.json."""
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    rgb255 = tuple(max(0, min(255, int(round(float(c) * 255)))) for c in (list(accent_rgb) + [0.4, 0.8, 1.0])[:3])
    monogram = (mascot_name or "AI").strip()[:2].upper()
    states = ("idle", "blink", "talk", "thinking", "happy", "sleepy", "alert")
    written: List[Path] = []
    for st in states:
        im = _draw_starter_frame(st, monogram=monogram, accent_rgb=rgb255, size=size)
        p = target / f"{st}.png"
        im.save(p, format="PNG")
        written.append(p)
    manifest = {
        "name": str(mascot_name or "Companion"),
        "states": {st: f"{st}.png" for st in states},
        "pose_shifted_moods": [],
    }
    (target / "character.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return written


def _detect_bridge_kind(app_id: str, subject: str, bridge_kind: str = "auto") -> str:
    clean = (bridge_kind or "auto").strip().lower()
    if clean in BRIDGE_KINDS and clean != "auto":
        return clean
    blob = f"{app_id} {subject}".lower()
    if "krita" in blob:
        return "krita"
    if "blender" in blob:
        return "blender"
    if "webhook" in blob or "server" in blob or "http" in blob:
        return "http_webhook"
    return "cli_watcher"


def _bridge_template_spec(app_id: str, subject: str, kind: str, ipc_port: int = 18421) -> Dict[str, str]:
    safe_id = sanitize_pack_id(app_id)
    subj = (subject or safe_id.title()).strip()
    if kind == "krita":
        script = f'''"""Krita state bridge plugin for {subj} companion ({safe_id})."""

import json
import urllib.request
from krita import Extension, Krita

IPC_URL = "http://127.0.0.1:{ipc_port}/state"


def push_state(summary, image_name=""):
    payload = {{"app": "{safe_id}", "image_name": image_name, "summary": summary}}
    req = urllib.request.Request(
        IPC_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={{"Content-Type": "application/json"}},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0):
            return True
    except Exception:
        return False


class CompanionBridgeExtension(Extension):
    def __init__(self, parent):
        super().__init__(parent)

    def setup(self):
        pass

    def createActions(self, window):
        action = window.createAction("{safe_id}_sync", "Sync State to {subj} Companion", "tools/scripts")
        action.triggered.connect(self.sync_now)

    def sync_now(self):
        doc = Krita.instance().activeDocument()
        if not doc:
            push_state("No active document open.")
            return
        summary = f"{{doc.width()}}x{{doc.height()}}px, {{doc.colorModel()}} {{doc.colorDepth()}}"
        push_state(summary, image_name=doc.name() or "untitled")


Krita.instance().addExtension(CompanionBridgeExtension(Krita.instance()))
'''
        return {
            "script_file": f"{safe_id}_bridge.py",
            "script": script,
            "target_install_dir": f"~/.local/share/krita/pykrita/{safe_id}_bridge",
            "instructions": (
                f"# Install {subj} Krita Bridge\n\n"
                f"1. Copy `{safe_id}_bridge.py` into `~/.local/share/krita/pykrita/{safe_id}_bridge/__init__.py` "
                f"(or use the safe installer).\n"
                f"2. Enable it in Krita under Settings -> Configure Krita -> Python Plugin Manager.\n"
                f"3. Run Tools -> Scripts -> Sync State to {subj} Companion.\n"
            ),
        }

    if kind == "blender":
        script = f'''"""Blender add-on state bridge for {subj} companion ({safe_id})."""

bl_info = {{
    "name": "{subj} Companion Bridge",
    "author": "Companion Forge",
    "version": (1, 0, 0),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar > Companion",
    "category": "System",
}}

import json
import urllib.request
import bpy

IPC_URL = "http://127.0.0.1:{ipc_port}/state"


class COMPANION_OT_sync_state(bpy.types.Operator):
    bl_idname = "companion.sync_{safe_id}_state"
    bl_label = "Sync to Companion"

    def execute(self, context):
        scene = context.scene
        summary = f"Scene '{{scene.name}}': {{len(scene.objects)}} objects, frame {{scene.frame_current}}"
        payload = {{"app": "{safe_id}", "image_name": bpy.data.filepath or scene.name, "summary": summary}}
        req = urllib.request.Request(
            IPC_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={{"Content-Type": "application/json"}},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=2.0):
                self.report({{"INFO"}}, "Synced scene state to companion.")
        except Exception as exc:
            self.report({{"WARNING"}}, f"Companion unreachable: {{exc}}")
        return {{"FINISHED"}}


def register():
    bpy.utils.register_class(COMPANION_OT_sync_state)


def unregister():
    bpy.utils.unregister_class(COMPANION_OT_sync_state)
'''
        return {
            "script_file": f"{safe_id}_bridge.py",
            "script": script,
            "target_install_dir": "~/.config/blender/addons",
            "instructions": (
                f"# Install {subj} Blender Bridge\n\n"
                f"1. Install `{safe_id}_bridge.py` via Blender -> Edit -> Preferences -> Add-ons -> Install.\n"
                f"2. Enable `{subj} Companion Bridge` and run `companion.sync_{safe_id}_state`.\n"
            ),
        }

    if kind == "http_webhook":
        script = f'''#!/usr/bin/env python3
"""Minimal HTTP state-relay helper for {subj} companion ({safe_id})."""

import json
import sys
import urllib.request

IPC_URL = "http://127.0.0.1:{ipc_port}/state"


def send_state(summary, image_name=""):
    payload = {{"app": "{safe_id}", "image_name": image_name, "summary": summary}}
    req = urllib.request.Request(
        IPC_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={{"Content-Type": "application/json"}},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=3.0) as resp:
        return resp.status


if __name__ == "__main__":
    msg = " ".join(sys.argv[1:]).strip() or "{subj} event ping"
    status = send_state(msg)
    print(f"Sent state -> HTTP {{status}}")
'''
        return {
            "script_file": f"{safe_id}_bridge.py",
            "script": script,
            "target_install_dir": f"~/.local/share/ai_companion_bridges/{safe_id}",
            "instructions": (
                f"# Use {subj} HTTP Webhook Bridge\n\n"
                f"Run:\n\n```bash\npython3 {safe_id}_bridge.py \"status update here\"\n```\n\n"
                f"This POSTs JSON directly to `http://127.0.0.1:{ipc_port}/state`.\n"
            ),
        }

    # cli_watcher default
    script = f'''#!/usr/bin/env python3
"""Lightweight read-only process/status watcher bridge for {subj} ({safe_id})."""

import json
import subprocess
import sys
import time
import urllib.request

APP_ID = "{safe_id}"
MATCH = {json.dumps(subj.lower().split()[0] if subj.strip() else safe_id)}
IPC_URL = "http://127.0.0.1:{ipc_port}/state"


def push_state(summary, image_name=""):
    payload = {{"app": APP_ID, "image_name": image_name, "summary": summary}}
    req = urllib.request.Request(
        IPC_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={{"Content-Type": "application/json"}},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0):
            return True
    except Exception:
        return False


def poll_once():
    try:
        out = subprocess.check_output(["ps", "-eo", "comm"], text=True, timeout=3)
    except Exception:
        return False
    running = any(MATCH in line.lower() for line in out.splitlines())
    status = f"{subj} running" if running else f"{subj} idle"
    return push_state(status, image_name=MATCH)


if __name__ == "__main__":
    if "--once" in sys.argv:
        ok = poll_once()
        raise SystemExit(0 if ok else 1)
    print(f"Watching {{MATCH}} for companion {{APP_ID}} -> {{IPC_URL}}")
    while True:
        poll_once()
        time.sleep(15.0)
'''
    return {
        "script_file": f"{safe_id}_bridge.py",
        "script": script,
        "target_install_dir": f"~/.local/share/ai_companion_bridges/{safe_id}",
        "instructions": (
            f"# Run {subj} CLI Watcher Bridge\n\n"
            f"- One-shot check: `python3 {safe_id}_bridge.py --once`\n"
            f"- Continuous watch: `python3 {safe_id}_bridge.py`\n\n"
            f"Posts lightweight process status to `http://127.0.0.1:{ipc_port}/state`.\n"
        ),
    }


def generate_bridge_scaffold(
    app_id: str,
    subject: str,
    out_dir: Path | str,
    bridge_kind: str = "auto",
    ipc_port: int = 18421,
    api_key: str = "",
    model: str = "gemini-helium",
    chat_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Scaffold an app state bridge script, manifest, and install guide inside <out_dir>/bridge/."""
    safe_id = sanitize_pack_id(app_id)
    chosen_kind = _detect_bridge_kind(safe_id, subject, bridge_kind=bridge_kind)
    spec = _bridge_template_spec(safe_id, subject, chosen_kind, ipc_port=int(ipc_port))

    # Allow Helium customization when caller explicitly provides a custom/unlisted kind or chat_fn
    if (bridge_kind or "").strip().lower() not in BRIDGE_KINDS and (api_key or chat_fn is not None):
        caller = chat_fn or chat_complete
        try:
            resp = caller(
                provider="gemini",
                api_key=api_key,
                model=model,
                system_prompt=(
                    "Write a safe Python stdlib-only bridge script posting JSON to "
                    f"http://127.0.0.1:{ipc_port}/state. Return JSON keys: script, instructions."
                ),
                user_prompt=f"App: {subject} ({safe_id}), bridge hint: {bridge_kind}",
                temperature=0.35,
                max_tokens=1600,
            )
            raw_text = resp.get("text", "") if isinstance(resp, dict) else str(resp)
            clean, _ = strip_thinking(raw_text)
            parsed = extract_json_block(clean)
            if isinstance(parsed, dict) and str(parsed.get("script") or "").strip():
                spec["script"] = str(parsed["script"]).rstrip() + "\n"
                if str(parsed.get("instructions") or "").strip():
                    spec["instructions"] = str(parsed["instructions"]).rstrip() + "\n"
        except Exception:
            pass

    bridge_dir = Path(out_dir) / "bridge"
    bridge_dir.mkdir(parents=True, exist_ok=True)
    script_path = bridge_dir / spec["script_file"]
    script_path.write_text(spec["script"], encoding="utf-8")
    try:
        script_path.chmod(0o755)
    except OSError:
        pass
    install_doc = bridge_dir / "INSTALL_BRIDGE.md"
    install_doc.write_text(spec["instructions"], encoding="utf-8")
    manifest = {
        "app_id": safe_id,
        "bridge_kind": chosen_kind,
        "script_file": spec["script_file"],
        "target_install_dir": spec["target_install_dir"],
        "instructions": "INSTALL_BRIDGE.md",
    }
    manifest_path = bridge_dir / "bridge_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {
        "bridge_dir": bridge_dir,
        "script_path": script_path,
        "install_doc": install_doc,
        "manifest_path": manifest_path,
        "bridge_kind": chosen_kind,
        "target_install_dir": spec["target_install_dir"],
    }


def install_forged_bridge(
    pack_dir: Path | str,
    target_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Safely copy a forged companion bridge into target_dir (no sudo, traversal-checked)."""
    bridge_dir = (Path(pack_dir) / "bridge").resolve()
    manifest_path = bridge_dir / "bridge_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"No bridge_manifest.json found in {bridge_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("Invalid bridge_manifest.json format.")

    raw_script = str(manifest.get("script_file") or "").strip()
    if not raw_script or ".." in Path(raw_script).parts or Path(raw_script).is_absolute():
        raise ValueError(f"Unsafe bridge script filename: {raw_script!r}")
    src_script = (bridge_dir / raw_script).resolve()
    if not str(src_script).startswith(str(bridge_dir) + os.sep) or not src_script.is_file():
        raise FileNotFoundError(f"Bridge script missing or outside bridge dir: {raw_script!r}")

    raw_dest = target_dir if target_dir is not None else manifest.get("target_install_dir")
    if not raw_dest:
        raise ValueError("No target_dir specified for bridge installation.")
    dest = Path(str(raw_dest)).expanduser().resolve()
    dest.mkdir(parents=True, exist_ok=True)

    installed_files: List[str] = []
    if manifest.get("bridge_kind") == "krita" and target_dir is None:
        dst_script = dest / "__init__.py"
    else:
        dst_script = dest / raw_script
    shutil.copy2(src_script, dst_script)
    installed_files.append(str(dst_script))

    for sibling in sorted(bridge_dir.glob("*.desktop")):
        if sibling.is_file():
            dst_desk = dest.parent / sibling.name if manifest.get("bridge_kind") == "krita" and target_dir is None else dest / sibling.name
            dst_desk.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(sibling, dst_desk)
            installed_files.append(str(dst_desk))

    return {"ok": True, "installed_files": installed_files, "target_dir": str(dest)}


def _strip_html_to_text(raw_bytes: bytes) -> str:
    text = raw_bytes.decode("utf-8", errors="replace")
    text = _HTML_SKIP_RE.sub(" ", text)
    text = re.sub(r"</?(p|div|br|li|h[1-6]|tr|pre)\b[^>]*>", "\n", text, flags=re.IGNORECASE)
    text = _HTML_TAG_RE.sub(" ", text)
    text = html.unescape(text)
    lines = [" ".join(ln.split()) for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _slugify_doc(name: str, fallback: str = "doc") -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "_", (name or "").strip().lower()).strip("_-")
    return (slug[:48] or fallback)


def _extract_builtin_docs_offline(docs: Sequence[Tuple[str, str]], limit: int = 6) -> List[Dict[str, str]]:
    cards: List[Dict[str, str]] = []
    for title, content in docs:
        if len(cards) >= limit:
            break
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\n", content) if len(p.strip()) >= 20]
        if not paragraphs:
            compact = " ".join(content.split())
            if compact:
                cards.append({"title": title[:60], "text": compact[:260]})
            continue
        snippet = " ".join(paragraphs[0].split())[:260]
        cards.append({"title": title[:60], "text": snippet})
    return cards


def gather_rag_resources(
    sources: Sequence[str],
    out_rag_dir: Path | str,
    max_chars_per_doc: int = 8000,
    api_key: str = "",
    model: str = "gemini-helium",
    chat_fn: Optional[Callable[..., Any]] = None,
    url_opener: Optional[Callable[..., Any]] = None,
    cmd_runner: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Gather local files, safe ``cmd:<bin> --help`` output, or http(s) docs into rag_docs/."""
    rag_dir = Path(out_rag_dir)
    rag_dir.mkdir(parents=True, exist_ok=True)
    cap = max(200, int(max_chars_per_doc or 8000))
    files_written: List[Path] = []
    errors: List[str] = []
    collected: List[Tuple[str, str]] = []
    used_slugs = set()

    def _save_doc(title: str, origin: str, body: str) -> None:
        cleaned = (body or "").strip()[:cap]
        if not cleaned:
            return
        base_slug = _slugify_doc(title)
        slug = base_slug
        n = 2
        while slug in used_slugs:
            slug = f"{base_slug}_{n}"
            n += 1
        used_slugs.add(slug)
        out_p = rag_dir / f"{slug}.md"
        out_p.write_text(f"# {title}\n\n_Source: {origin}_\n\n{cleaned}\n", encoding="utf-8")
        files_written.append(out_p)
        collected.append((title, cleaned))

    opener = url_opener or urllib.request.urlopen
    runner = cmd_runner or subprocess.run

    for raw_src in sources or ():
        src = str(raw_src or "").strip()
        if not src:
            continue
        if src.startswith("cmd:"):
            spec = src[4:].strip().split()
            if not spec:
                errors.append(f"Empty cmd: source {src!r}")
                continue
            binary = spec[0]
            cmd_args = spec[1:] if len(spec) > 1 else ["--help"]
            if not _SAFE_BIN_RE.match(binary):
                errors.append(f"Disallowed command name: {binary!r}")
                continue
            if any(flag not in _ALLOWED_HELP_FLAGS for flag in cmd_args):
                errors.append(f"Disallowed cmd: args (only help/version flags allowed): {src!r}")
                continue
            try:
                proc = runner(
                    [binary, *cmd_args],
                    capture_output=True,
                    text=True,
                    timeout=6,
                    check=False,
                )
                out = f"{proc.stdout or ''}\n{proc.stderr or ''}".strip()
                if out:
                    _save_doc(f"{binary} CLI Help", src, out)
                else:
                    errors.append(f"No output from {src!r}")
            except (OSError, subprocess.SubprocessError) as exc:
                errors.append(f"cmd failed ({src!r}): {exc}")
            continue

        if src.startswith(("http://", "https://")):
            parsed = urllib.parse.urlparse(src)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                errors.append(f"Invalid URL: {src!r}")
                continue
            try:
                with opener(src, timeout=10.0) as resp:
                    raw = resp.read(_MAX_RAG_URL_BYTES + 1)
                if len(raw) > _MAX_RAG_URL_BYTES:
                    raw = raw[:_MAX_RAG_URL_BYTES]
                title = Path(parsed.path).name or parsed.netloc
                if b"<html" in raw[:512].lower() or b"<body" in raw[:2048].lower() or b"<p" in raw[:1024].lower():
                    body = _strip_html_to_text(raw)
                else:
                    body = raw.decode("utf-8", errors="replace")
                _save_doc(title, src, body)
            except Exception as exc:
                errors.append(f"URL fetch failed ({src!r}): {exc}")
            continue

        # Reject other URL schemes like file://, ftp://, etc.
        if "://" in src:
            errors.append(f"Unsupported URL scheme (only http/https allowed): {src!r}")
            continue

        p = Path(src).expanduser()
        if p.is_file():
            if p.suffix.lower() not in _RAG_TEXT_EXTS:
                errors.append(f"Unsupported local file extension: {p.name}")
                continue
            try:
                body = p.read_text(encoding="utf-8", errors="replace")
                _save_doc(p.stem.replace("_", " ").replace("-", " ").title(), str(p), body)
            except OSError as exc:
                errors.append(f"Read failed ({p}): {exc}")
        elif p.is_dir():
            count = 0
            for child in sorted(p.iterdir(), key=lambda x: x.name.lower()):
                if count >= 6:
                    break
                if child.is_file() and child.suffix.lower() in (".md", ".txt", ".rst"):
                    try:
                        body = child.read_text(encoding="utf-8", errors="replace")
                        _save_doc(child.stem.replace("_", " ").replace("-", " ").title(), str(child), body)
                        count += 1
                    except OSError as exc:
                        errors.append(f"Read failed ({child}): {exc}")
        else:
            errors.append(f"RAG source not found: {src!r}")

    builtin_docs = _extract_builtin_docs_offline(collected, limit=6)
    if collected and (api_key or chat_fn is not None):
        caller = chat_fn or chat_complete
        joined = "\n\n---\n\n".join(f"### {t}\n{b[:1800]}" for t, b in collected[:4])
        try:
            resp = caller(
                provider="gemini",
                api_key=api_key,
                model=model,
                system_prompt=(
                    "Distill these technical notes into 3-6 compact RAG reference cards. "
                    "Return JSON list of objects with keys: title, text (<= 220 chars each)."
                ),
                user_prompt=joined,
                temperature=0.2,
                max_tokens=1000,
            )
            raw_text = resp.get("text", "") if isinstance(resp, dict) else str(resp)
            clean, _ = strip_thinking(raw_text)
            parsed = extract_json_block(clean)
            if isinstance(parsed, list):
                distilled = [
                    {"title": str(d.get("title") or "Ref")[:60], "text": str(d.get("text") or "").strip()[:260]}
                    for d in parsed
                    if isinstance(d, dict) and str(d.get("text") or "").strip()
                ]
                if distilled:
                    builtin_docs = distilled[:6]
        except Exception:
            pass

    return {
        "rag_dir": rag_dir,
        "files": files_written,
        "builtin_docs": builtin_docs,
        "errors": errors,
    }


def forge_companion_pack(
    name: str,
    subject: str = "",
    vibe: str = "",
    voice_mode: str = "auto",
    packs_dir: Optional[Path | str] = None,
    api_key: str = "",
    model: str = "gemini-helium",
    generate_ai_sprites: bool = False,
    rag_sources: Optional[Sequence[str]] = None,
    include_bridge: bool = False,
    bridge_kind: str = "auto",
    package_zip_path: Optional[Path | str] = None,
    chat_fn: Optional[Callable[..., Any]] = None,
    url_opener: Optional[Callable[..., Any]] = None,
    cmd_runner: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Forge a complete runnable companion pack on disk (sprites, optional RAG, bridge, and zip)."""
    bp = generate_companion_blueprint(
        name=name,
        subject=subject,
        vibe=vibe,
        voice_mode=voice_mode,
        api_key=api_key,
        model=model,
        chat_fn=chat_fn,
    )
    base = Path(packs_dir) if packs_dir is not None else DEFAULT_PACKS_DIR
    pack_dir = base / bp["app_id"]
    pack_dir.mkdir(parents=True, exist_ok=True)

    rag_result = None
    if rag_sources:
        rag_result = gather_rag_resources(
            sources=rag_sources,
            out_rag_dir=pack_dir / "rag_docs",
            api_key=api_key,
            model=model,
            chat_fn=chat_fn,
            url_opener=url_opener,
            cmd_runner=cmd_runner,
        )
        if rag_result["builtin_docs"]:
            existing_titles = {str(d.get("title") or "").lower() for d in bp.get("builtin_docs") or []}
            merged = list(bp.get("builtin_docs") or [])
            for card in rag_result["builtin_docs"]:
                if card["title"].lower() not in existing_titles:
                    merged.append(card)
                    existing_titles.add(card["title"].lower())
            bp["builtin_docs"] = merged[:10]

    bridge_result = None
    if include_bridge:
        bridge_result = generate_bridge_scaffold(
            app_id=bp["app_id"],
            subject=subject or bp["mascot_name"],
            out_dir=pack_dir,
            bridge_kind=bridge_kind,
            api_key=api_key,
            model=model,
            chat_fn=chat_fn,
        )
        bp["bridge_manifest"] = "bridge/bridge_manifest.json"

    tmp_json = pack_dir / ".pack.json.tmp"
    tmp_json.write_text(json.dumps(bp, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_json, pack_dir / "pack.json")

    generate_starter_pack_sprites(
        out_dir=pack_dir,
        mascot_name=bp["mascot_name"],
        accent_rgb=bp.get("stage_accent_rgb") or (0.38, 0.84, 0.98),
    )
    sprites_source = "starter"

    if generate_ai_sprites and api_key:
        gen_script = _REPO_ROOT / "scripts" / "generate_character_pack.py"
        if gen_script.is_file():
            proc = subprocess.run(
                [
                    sys.executable,
                    str(gen_script),
                    "--only-base",
                    "--out",
                    str(pack_dir),
                    "--name",
                    bp["mascot_name"],
                    "--prompt",
                    bp["visual_prompt"],
                ],
                capture_output=True,
                text=True,
                timeout=150,
                check=False,
            )
            if proc.returncode == 0 and (pack_dir / "idle.png").is_file():
                sprites_source = "nano_banana_base"

    package_zip = None
    if package_zip_path:
        package_zip = export_companion_pack(
            app_ids=[bp["app_id"]],
            out_zip_path=package_zip_path,
            bundle_name=bp["display_name"],
            description=f"Forged companion pack for {subject or bp['mascot_name']}",
            packs_dir=base,
        )

    return {
        "app_id": bp["app_id"],
        "pack_dir": pack_dir,
        "blueprint": bp,
        "sprites_source": sprites_source,
        "rag_result": rag_result,
        "bridge_result": bridge_result,
        "package_zip": package_zip,
    }
