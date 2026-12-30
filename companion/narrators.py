"""Dual lightweight narrators: Visual Narrator (screen/image -> compact text) and Audio Narrator (desktop audio -> DSP + optional multimodal summary)."""

from __future__ import annotations

import base64
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any, Dict, Optional, Tuple
import wave

import numpy as np

from ai_lab.config import get_api_key
from ai_lab.providers import chat_complete, extract_json_block
from ai_lab.segmentation import prepare_image_for_api

_MAX_AUDIO_UPLOAD_BYTES = 512 * 1024  # 512 KiB safety cap for inline WAV payloads

_VALID_NARRATOR_SENSORS = frozenset({"visual", "audio", "bridge"})
_VALID_NARRATOR_SPEAK_MODES = frozenset({"silent_log", "quiet_bubble", "spoken"})

DEFAULT_NARRATOR_PROFILES: Dict[str, Dict[str, Any]] = {
    "antigravity_tan": {
        "sensors": ["bridge"],
        "visual_focus": "Summarize active code/plan view only if explicitly asked.",
        "audio_focus": "",
        "min_visual_change_pct": 12.0,
        "min_interval_s": 60.0,
        "afk_pause_s": 180.0,
        "speak_mode": "silent_log",
    },
    "antigravity": {
        "sensors": ["bridge"],
        "visual_focus": "Summarize active code/plan view only if explicitly asked.",
        "audio_focus": "",
        "min_visual_change_pct": 12.0,
        "min_interval_s": 60.0,
        "afk_pause_s": 180.0,
        "speak_mode": "silent_log",
    },
    "lmms": {
        "sensors": ["audio", "bridge"],
        "visual_focus": "Focus on Beat+Bassline, Piano Roll, Song Editor, or FX Mixer.",
        "audio_focus": "Focus on groove, BPM feel, low-end mud, balance, and clipping.",
        "min_visual_change_pct": 6.0,
        "min_interval_s": 45.0,
        "afk_pause_s": 180.0,
        "speak_mode": "silent_log",
    },
    "audacity": {
        "sensors": ["audio", "bridge"],
        "visual_focus": "Focus on waveform clips, track labels, and selection highlights.",
        "audio_focus": "Focus on clipping, hum, sibilance, loudness, and background noise.",
        "min_visual_change_pct": 6.0,
        "min_interval_s": 45.0,
        "afk_pause_s": 180.0,
        "speak_mode": "silent_log",
    },
    "gimp": {
        "sensors": ["visual", "bridge"],
        "visual_focus": "Focus on the active canvas artwork, values, layers, and color balance.",
        "audio_focus": "",
        "min_visual_change_pct": 5.0,
        "min_interval_s": 45.0,
        "afk_pause_s": 180.0,
        "speak_mode": "silent_log",
    },
    "krita": {
        "sensors": ["visual", "bridge"],
        "visual_focus": "Focus on drawing silhouette, grayscale values, lighting, and brush work.",
        "audio_focus": "",
        "min_visual_change_pct": 5.0,
        "min_interval_s": 45.0,
        "afk_pause_s": 180.0,
        "speak_mode": "silent_log",
    },
    "inkscape": {
        "sensors": ["visual", "bridge"],
        "visual_focus": "Focus on clean vector curves, layout alignment, and contrast.",
        "audio_focus": "",
        "min_visual_change_pct": 5.0,
        "min_interval_s": 45.0,
        "afk_pause_s": 180.0,
        "speak_mode": "silent_log",
    },
    "kdenlive": {
        "sensors": ["visual", "audio", "bridge"],
        "visual_focus": "Focus on the video preview monitor, pacing, text framing, and effects.",
        "audio_focus": "Focus on dialogue clarity, clipping, and broadcast/music balance.",
        "min_visual_change_pct": 6.0,
        "min_interval_s": 45.0,
        "afk_pause_s": 180.0,
        "speak_mode": "silent_log",
    },
    "blender": {
        "sensors": ["visual", "bridge"],
        "visual_focus": "Focus on 3D silhouette, viewport shading, lighting, and topology cues.",
        "audio_focus": "",
        "min_visual_change_pct": 5.0,
        "min_interval_s": 45.0,
        "afk_pause_s": 180.0,
        "speak_mode": "silent_log",
    },
    "libresprite": {
        "sensors": ["visual", "bridge"],
        "visual_focus": "Focus on pixel sprite readability, palette contrast, and clusters.",
        "audio_focus": "",
        "min_visual_change_pct": 4.0,
        "min_interval_s": 45.0,
        "afk_pause_s": 180.0,
        "speak_mode": "silent_log",
    },
}

_FALLBACK_NARRATOR_PROFILE: Dict[str, Any] = {
    "sensors": ["bridge"],
    "visual_focus": "Describe what is actually visible on the user's active display.",
    "audio_focus": "Describe what is playing and note any clipping or balance cues.",
    "min_visual_change_pct": 6.0,
    "min_interval_s": 60.0,
    "afk_pause_s": 180.0,
    "speak_mode": "silent_log",
}


def _normalize_narrator_config(raw: Dict[str, Any], base: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    if isinstance(raw.get("sensors"), list):
        clean_s = [str(x).strip().lower() for x in raw["sensors"] if str(x).strip().lower() in _VALID_NARRATOR_SENSORS]
        out["sensors"] = sorted(set(clean_s), key=lambda k: ("visual", "audio", "bridge").index(k))
    for fk in ("visual_focus", "audio_focus"):
        if fk in raw and raw[fk] is not None:
            out[fk] = str(raw[fk]).strip()[:260]
    for nk, lo, hi in (
        ("min_visual_change_pct", 1.0, 50.0),
        ("min_interval_s", 15.0, 600.0),
        ("afk_pause_s", 30.0, 1800.0),
    ):
        if nk in raw and raw[nk] is not None:
            try:
                out[nk] = max(lo, min(hi, float(raw[nk])))
            except (TypeError, ValueError):
                pass
    if "speak_mode" in raw and str(raw["speak_mode"]).strip().lower() in _VALID_NARRATOR_SPEAK_MODES:
        out["speak_mode"] = str(raw["speak_mode"]).strip().lower()
    return out


def load_narrator_config(app_id: str, rooms_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Load per-companion dynamic narrator sensing profile merged over defaults."""
    from .rooms import get_room_dir, sanitize_room_id

    clean_app = sanitize_room_id(app_id)
    base = dict(DEFAULT_NARRATOR_PROFILES.get(clean_app, _FALLBACK_NARRATOR_PROFILE))
    base["sensors"] = list(base.get("sensors") or ["bridge"])
    cfg_file = get_room_dir(clean_app, rooms_dir=rooms_dir) / "narrator_config.json"
    if cfg_file.is_file():
        try:
            loaded = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                return _normalize_narrator_config(loaded, base)
        except (OSError, json.JSONDecodeError):
            pass
    return base


def save_narrator_config(
    app_id: str,
    updates: Dict[str, Any],
    rooms_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Persist validated companion-tunable narrator sensing config atomically."""
    from .rooms import _atomic_write_text, get_room_dir, sanitize_room_id

    clean_app = sanitize_room_id(app_id)
    current = load_narrator_config(clean_app, rooms_dir=rooms_dir)
    merged = _normalize_narrator_config(updates if isinstance(updates, dict) else {}, current)
    rdir = get_room_dir(clean_app, rooms_dir=rooms_dir)
    rdir.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(rdir / "narrator_config.json", json.dumps(merged, indent=2, ensure_ascii=False) + "\n")
    return merged


class DynamicNarratorController:
    """Change-gated, AFK-aware narrator scheduler with exponential quiet-tick backoff."""

    def __init__(self) -> None:
        self.last_narrated_ts: float = 0.0
        self.last_eval_ts: float = 0.0
        self.quiet_streak: int = 0
        self._last_bridge_sig: str = ""
        self._last_audio_sig: str = ""
        self._last_thumb = None

    def reset(self) -> None:
        self.last_narrated_ts = 0.0
        self.last_eval_ts = 0.0
        self.quiet_streak = 0
        self._last_bridge_sig = ""
        self._last_audio_sig = ""
        self._last_thumb = None

    def note_activity(self, now_s: float) -> None:
        """Reset quiet backoff when user becomes active again."""
        self.quiet_streak = 0
        self.last_eval_ts = min(self.last_eval_ts, float(now_s)) if self.last_eval_ts > 0.0 else 0.0

    def evaluate_tick(
        self,
        now_s: float,
        *,
        cfg: Dict[str, Any],
        user_idle_s: float = 0.0,
        bridge_state: Optional[Dict[str, Any]] = None,
        pil_rgb=None,
        audio_dsp: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Return whether dynamic narration should fire right now based on real changes & AFK state."""
        now = float(now_s)
        sensors = set(cfg.get("sensors") or ())
        min_iv = max(15.0, float(cfg.get("min_interval_s", 45.0) or 45.0))
        afk_cap = max(30.0, float(cfg.get("afk_pause_s", 180.0) or 180.0))
        min_vis_pct = max(1.0, float(cfg.get("min_visual_change_pct", 5.0) or 5.0))
        backoff_iv = min(600.0, min_iv * (1.8 ** min(self.quiet_streak, 4)))

        bridge_changed = False
        bridge_sig = ""
        if "bridge" in sensors and isinstance(bridge_state, dict):
            bridge_sig = json.dumps(
                {
                    "summary": str(bridge_state.get("summary") or "")[:160],
                    "image_name": str(bridge_state.get("image_name") or "")[:80],
                    "active_title": str(bridge_state.get("active_title") or "")[:80],
                    "hook_event": str(bridge_state.get("hook_event") or ""),
                    "turn_state": str(bridge_state.get("turn_state") or ""),
                },
                sort_keys=True,
            )
            if bridge_sig and bridge_sig != self._last_bridge_sig:
                bridge_changed = bool(self._last_bridge_sig)
                self._last_bridge_sig = bridge_sig

        if float(user_idle_s) >= afk_cap and not bridge_changed:
            return {
                "should_narrate": False,
                "reason": "afk_paused",
                "triggers": [],
                "visual_change_pct": 0.0,
                "next_min_wait_s": round(backoff_iv, 1),
            }

        if self.last_narrated_ts > 0.0 and (now - self.last_narrated_ts) < backoff_iv:
            return {
                "should_narrate": False,
                "reason": "cooldown",
                "triggers": [],
                "visual_change_pct": 0.0,
                "next_min_wait_s": round(backoff_iv - (now - self.last_narrated_ts), 1),
            }

        triggers: List[str] = []
        vis_pct = 0.0
        if bridge_changed:
            triggers.append("bridge")

        if "visual" in sensors and pil_rgb is not None:
            thumb = pil_rgb.convert("L").resize((64, 64))
            if self._last_thumb is not None:
                a = np.asarray(self._last_thumb, dtype=np.float32)
                b = np.asarray(thumb, dtype=np.float32)
                vis_pct = round(float(np.mean(np.abs(a - b)) / 255.0 * 100.0), 2)
                if vis_pct >= min_vis_pct:
                    triggers.append("visual")
            self._last_thumb = thumb

        if "audio" in sensors and isinstance(audio_dsp, dict) and audio_dsp.get("ok"):
            act = str(audio_dsp.get("activity") or "silent")
            if act != "silent":
                a_sig = f"{act}:{int(audio_dsp.get('estimated_bpm') or 0) // 10}:{audio_dsp.get('tone_label', '')}:{audio_dsp.get('clipping_pct', 0) > 0.05}"
                if a_sig != self._last_audio_sig:
                    self._last_audio_sig = a_sig
                    triggers.append("audio")

        self.last_eval_ts = now
        if not triggers:
            self.quiet_streak = min(4, self.quiet_streak + 1)
            next_wait = min(600.0, min_iv * (1.8 ** self.quiet_streak))
            return {
                "should_narrate": False,
                "reason": "no_meaningful_change",
                "triggers": [],
                "visual_change_pct": vis_pct,
                "next_min_wait_s": round(next_wait, 1),
            }

        self.quiet_streak = 0
        self.last_narrated_ts = now
        return {
            "should_narrate": True,
            "reason": "changed",
            "triggers": triggers,
            "visual_change_pct": vis_pct,
            "next_min_wait_s": round(min_iv, 1),
        }


def _local_visual_summary(pil_rgb) -> Dict[str, Any]:
    """Zero-token offline visual summary used when local_only or no Gemini key is set."""
    w, h = pil_rgb.size
    small = pil_rgb.convert("RGB").resize((64, 64))
    arr = np.asarray(small, dtype=np.float32) / 255.0
    luma = float(np.mean(0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2]))
    cmax = arr.max(axis=2)
    cmin = arr.min(axis=2)
    sat = float(np.mean(np.where(cmax > 1e-4, (cmax - cmin) / np.maximum(cmax, 1e-4), 0.0)))
    tone = "dark" if luma < 0.32 else ("bright" if luma > 0.68 else "balanced")
    color_lbl = "vivid" if sat > 0.38 else ("muted" if sat < 0.16 else "neutral")
    scene = f"Captured a {w}x{h} {tone}, {color_lbl} desktop frame (offline visual summary; no API call)."
    return {
        "scene": scene,
        "app_hint": "",
        "notable": f"luma={luma:.2f}, sat={sat:.2f}",
    }


def run_visual_narrator(
    pil_rgb,
    app_id: str = "gimp",
    config: Optional[Dict[str, Any]] = None,
    chat_fn=None,
    focus_prompt: str = "",
) -> Dict[str, Any]:
    """Turn a screen/window capture into a concise factual scene description for any companion model."""
    if pil_rgb is None:
        return {"ok": False, "error": "No image captured.", "scene": "", "used_llm": False}
    cfg = config or {}
    b64, mime_type, _sz = prepare_image_for_api(pil_rgb, max_dim=768)
    model = str(
        cfg.get("companion_visual_narrator_model")
        or cfg.get("companion_general_model")
        or "gemma-4-31b-it"
    ).strip() or "gemma-4-31b-it"

    api_key = get_api_key(cfg, "gemini") if chat_fn is None else "test-key"
    if model.lower() == "local_only" or (not api_key and chat_fn is None):
        loc = _local_visual_summary(pil_rgb)
        return {
            "ok": True,
            **loc,
            "model": "local_only",
            "used_llm": False,
            "b64": b64,
            "mime_type": mime_type,
        }

    eff_focus = str(focus_prompt or "").strip() or str(load_narrator_config(app_id).get("visual_focus") or "")
    focus_line = f"Sensing focus: {eff_focus}\n" if eff_focus else ""
    prompt = (
        f"Active companion room: {app_id}.\n"
        f"{focus_line}"
        "Describe factually what is actually on the user's screen right now in 1-2 crisp sentences. "
        "Ignore any small floating desktop mascot or chat window overlay if visible. "
        'Reply JSON ONLY: {"scene":"1-2 sentences","app_hint":"short app/page name","notable":"short detail or empty"}'
    )
    call_fn = chat_fn or chat_complete
    try:
        resp = call_fn(
            provider="gemini",
            api_key=api_key,
            model=model,
            system_prompt="You are a concise, factual visual narrator for desktop companions. Output JSON only.",
            user_prompt=prompt,
            images=[{"mime_type": mime_type, "data": b64}],
            temperature=0.15,
            max_tokens=160,
            timeout=20,
            thinking_level="none",
        )
    except Exception as exc:
        loc = _local_visual_summary(pil_rgb)
        return {
            "ok": True,
            **loc,
            "model": "local_only",
            "used_llm": False,
            "warning": str(exc)[:180],
            "b64": b64,
            "mime_type": mime_type,
        }

    raw = str((resp or {}).get("text") or "").strip()
    try:
        parsed = extract_json_block(raw)
    except ValueError:
        parsed = None
    if not isinstance(parsed, dict):
        return {
            "ok": True,
            "scene": raw[:240] or _local_visual_summary(pil_rgb)["scene"],
            "app_hint": "",
            "notable": "",
            "model": model,
            "used_llm": True,
            "b64": b64,
            "mime_type": mime_type,
        }
    return {
        "ok": True,
        "scene": str(parsed.get("scene") or "").strip()[:280] or _local_visual_summary(pil_rgb)["scene"],
        "app_hint": str(parsed.get("app_hint") or "").strip()[:80],
        "notable": str(parsed.get("notable") or "").strip()[:140],
        "model": model,
        "used_llm": True,
        "b64": b64,
        "mime_type": mime_type,
    }


def _default_monitor_source() -> str:
    pactl = shutil.which("pactl")
    if pactl:
        try:
            proc = subprocess.run(
                [pactl, "get-default-sink"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            sink = (proc.stdout or "").strip()
            if proc.returncode == 0 and sink:
                return f"{sink}.monitor"
        except (OSError, subprocess.SubprocessError):
            pass
    return "default"


def capture_desktop_audio_wav(
    out_path: Optional[Path | str] = None,
    duration_s: float = 3.0,
    sample_rate: int = 16000,
) -> Tuple[Optional[Path], str]:
    """Capture a short mono PCM WAV snippet from desktop output monitor (never shell=True)."""
    dur = max(1.0, min(6.0, float(duration_s or 3.0)))
    sr = max(8000, min(44100, int(sample_rate or 16000)))
    if out_path is None:
        fd, tmp_name = tempfile.mkstemp(prefix="figures_listen_", suffix=".wav")
        os.close(fd)
        target = Path(tmp_name)
    else:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)

    source = _default_monitor_source()
    timeout_s = dur + 5.0

    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        cmd = [
            ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "pulse",
            "-i",
            source,
            "-t",
            f"{dur:.2f}",
            "-ac",
            "1",
            "-ar",
            str(sr),
            "-acodec",
            "pcm_s16le",
            str(target),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
            if proc.returncode == 0 and target.is_file() and target.stat().st_size > 44:
                return target, f"Captured {dur:.1f}s via ffmpeg ({source})."
        except (OSError, subprocess.SubprocessError):
            pass

    parec_bin = shutil.which("parec")
    if parec_bin:
        cmd = [
            parec_bin,
            "-d",
            source,
            "--format=s16le",
            f"--rate={sr}",
            "--channels=1",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=dur + 1.5, check=False)
            raw_pcm = proc.stdout or b""
        except subprocess.TimeoutExpired as exc:
            raw_pcm = exc.stdout if isinstance(exc.stdout, (bytes, bytearray)) else b""
        except OSError:
            raw_pcm = b""
        want_bytes = int(sr * dur) * 2
        if len(raw_pcm) > 400:
            raw_pcm = bytes(raw_pcm[:want_bytes])
            raw_pcm = raw_pcm[: len(raw_pcm) - (len(raw_pcm) % 2)]
            with wave.open(str(target), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(raw_pcm)
            return target, f"Captured {len(raw_pcm) / (2.0 * sr):.1f}s via parec ({source})."

    pw_bin = shutil.which("pw-record")
    if pw_bin:
        cmd = [pw_bin, "--rate", str(sr), "--channels", "1", "--format", "s16", str(target)]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                proc.wait(timeout=dur)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
            if target.is_file() and target.stat().st_size > 44:
                return target, f"Captured {dur:.1f}s via pw-record."
        except OSError:
            pass

    target.unlink(missing_ok=True)
    return None, "Could not capture desktop audio (ffmpeg/parec/pw-record unavailable or monitor busy)."


def analyze_audio_dsp(wav_path: Path | str) -> Dict[str, Any]:
    """Pure stdlib+numpy DSP summary of a WAV clip (<30ms, zero external binaries)."""
    p = Path(wav_path)
    if not p.is_file():
        return {"ok": False, "error": f"Audio file not found: {p}"}
    try:
        with wave.open(str(p), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            n_frames = wf.getnframes()
            raw = wf.readframes(n_frames)
    except Exception as exc:
        return {"ok": False, "error": f"Invalid WAV: {exc}"}

    if n_frames <= 0 or sr <= 0:
        return {"ok": False, "error": "Empty audio clip."}

    if sw == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sw == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sw == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        return {"ok": False, "error": f"Unsupported sample width: {sw * 8}-bit"}

    if ch > 1 and data.size >= ch:
        data = data[: (data.size // ch) * ch].reshape(-1, ch).mean(axis=1)

    dur_s = float(data.size) / float(sr)
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    rms = float(np.sqrt(np.mean(data * data))) if data.size else 0.0
    peak_dbfs = round(20.0 * math.log10(max(peak, 1e-6)), 1)
    rms_dbfs = round(20.0 * math.log10(max(rms, 1e-6)), 1)
    clipping_pct = round(float(np.mean(np.abs(data) >= 0.985) * 100.0), 3)

    # Frame energy envelope (~20ms hop) for silence ratio & onset BPM estimation
    hop = max(64, int(sr * 0.02))
    n_hops = data.size // hop
    if n_hops >= 4:
        frames = data[: n_hops * hop].reshape(n_hops, hop)
        env = np.sqrt(np.mean(frames * frames, axis=1))
        silence_ratio = round(float(np.mean(env < 0.008)), 3)
    else:
        env = np.asarray([rms], dtype=np.float32)
        silence_ratio = 1.0 if rms < 0.008 else 0.0

    # Spectral centroid (whole clip Hann-windowed FFT, capped to 65536 samples)
    spec_n = min(int(data.size), 65536)
    seg = data[:spec_n] * np.hanning(spec_n).astype(np.float32)
    mag = np.abs(np.fft.rfft(seg))
    freqs = np.fft.rfftfreq(spec_n, d=1.0 / float(sr))
    mag_sum = float(np.sum(mag))
    centroid_hz = round(float(np.sum(freqs * mag) / mag_sum), 0) if mag_sum > 1e-6 else 0.0
    if centroid_hz <= 0.0:
        tone_label = "silent"
    elif centroid_hz < 650.0:
        tone_label = "sub-heavy/warm"
    elif centroid_hz < 2200.0:
        tone_label = "mid-focused/vocal"
    else:
        tone_label = "bright/crisp"

    # Estimate BPM from positive onset envelope autocorrelation (60..180 BPM)
    est_bpm = 0
    is_rhythmic = False
    if n_hops >= 40 and rms >= 0.015:
        onset = np.maximum(0.0, np.diff(env))
        onset = onset - float(np.mean(onset))
        norm = float(np.sum(onset * onset))
        if norm > 1e-6:
            ac = np.correlate(onset, onset, mode="full")[onset.size - 1 :] / norm
            hop_s = float(hop) / float(sr)
            min_lag = max(2, int(round((60.0 / 180.0) / hop_s)))
            max_lag = min(ac.size - 1, int(round((60.0 / 60.0) / hop_s)))
            if max_lag > min_lag:
                win = ac[min_lag : max_lag + 1]
                best_idx = int(np.argmax(win))
                best_corr = float(win[best_idx])
                if best_corr >= 0.28:
                    best_lag = min_lag + best_idx
                    est_bpm = int(round(60.0 / (best_lag * hop_s)))
                    is_rhythmic = True

    if rms < 0.008 or silence_ratio > 0.92:
        activity = "silent"
    elif rms < 0.025:
        activity = "quiet_ambient"
    elif is_rhythmic:
        activity = "rhythmic_music"
    else:
        activity = "speech_or_sparse"

    parts = [f"{dur_s:.1f}s {activity.replace('_', ' ')}", f"RMS {rms_dbfs:.1f} dBFS", f"peak {peak_dbfs:.1f} dBFS"]
    if est_bpm > 0:
        parts.append(f"~{est_bpm} BPM")
    if tone_label != "silent":
        parts.append(f"{tone_label} ({int(centroid_hz)} Hz)")
    if clipping_pct > 0.05:
        parts.append(f"CLIPPING {clipping_pct:.2f}%")
    dsp_summary = " · ".join(parts)

    return {
        "ok": True,
        "duration_s": round(dur_s, 2),
        "sample_rate": sr,
        "channels": ch,
        "rms_dbfs": rms_dbfs,
        "peak_dbfs": peak_dbfs,
        "clipping_pct": clipping_pct,
        "silence_ratio": silence_ratio,
        "spectral_centroid_hz": centroid_hz,
        "tone_label": tone_label,
        "estimated_bpm": est_bpm,
        "activity": activity,
        "dsp_summary": dsp_summary,
    }


def run_audio_narrator(
    wav_path: Optional[Path | str] = None,
    app_id: str = "lmms",
    config: Optional[Dict[str, Any]] = None,
    duration_s: float = 3.0,
    chat_fn=None,
    focus_prompt: str = "",
) -> Dict[str, Any]:
    """Listen to a short desktop audio clip via local DSP + optional Gemini multimodal audio narrator."""
    cfg = config or {}
    created_tmp = False
    target_path: Optional[Path]
    cap_msg = ""
    if wav_path is None:
        target_path, cap_msg = capture_desktop_audio_wav(duration_s=duration_s)
        if target_path is None:
            return {"ok": False, "error": cap_msg, "used_llm": False}
        created_tmp = True
    else:
        target_path = Path(wav_path)

    try:
        dsp = analyze_audio_dsp(target_path)
        if not dsp.get("ok"):
            return {"ok": False, "error": dsp.get("error") or "DSP analysis failed.", "used_llm": False}

        model = str(cfg.get("companion_audio_narrator_model") or "gemini-2.5-flash").strip() or "gemini-2.5-flash"
        api_key = get_api_key(cfg, "gemini") if chat_fn is None else "test-key"

        default_tip = ""
        if dsp["clipping_pct"] > 0.05:
            default_tip = "Peaks are clipping near 0 dBFS — add a Limiter or pull master gain down."
        elif dsp["activity"] == "silent":
            default_tip = "Desktop monitor sounds quiet right now — hit Play on your track or audio first!"

        default_mood = "alert" if dsp["clipping_pct"] > 0.05 else ("happy" if dsp["activity"] == "rhythmic_music" else "idle")

        if (
            dsp["activity"] == "silent"
            or model.lower() == "local_dsp"
            or (not api_key and chat_fn is None)
        ):
            return {
                "ok": True,
                "wav_path": "" if created_tmp else str(target_path),
                "dsp": dsp,
                "description": dsp["dsp_summary"],
                "mix_tip": default_tip,
                "mood": default_mood,
                "model": "local_dsp",
                "used_llm": False,
                "capture_note": cap_msg,
            }

        raw_bytes = target_path.read_bytes()
        if len(raw_bytes) > _MAX_AUDIO_UPLOAD_BYTES:
            return {
                "ok": True,
                "wav_path": "" if created_tmp else str(target_path),
                "dsp": dsp,
                "description": dsp["dsp_summary"],
                "mix_tip": default_tip,
                "mood": default_mood,
                "model": "local_dsp",
                "used_llm": False,
                "warning": f"Audio clip exceeded {_MAX_AUDIO_UPLOAD_BYTES // 1024} KiB; returned local DSP only.",
            }

        b64_wav = base64.b64encode(raw_bytes).decode("ascii")
        eff_afocus = str(focus_prompt or "").strip() or str(load_narrator_config(app_id).get("audio_focus") or "")
        afocus_line = f"Sensing focus: {eff_afocus}\n" if eff_afocus else ""
        prompt = (
            f"Active companion room: {app_id}.\n"
            f"{afocus_line}"
            f"Local DSP stats: {dsp['dsp_summary']}.\n"
            "Listen briefly and describe what you hear in 1-2 short factual sentences, plus an optional tiny mix/sound tip. "
            'Reply JSON ONLY: {"description":"1-2 sentences","mix_tip":"short tip or empty","mood":"idle|happy|thinking|alert"}'
        )
        call_fn = chat_fn or chat_complete
        try:
            resp = call_fn(
                provider="gemini",
                api_key=api_key,
                model=model,
                system_prompt="You are a concise, ear-trained audio narrator for desktop companions. Output JSON only.",
                user_prompt=prompt,
                images=[{"mime_type": "audio/wav", "data": b64_wav}],
                temperature=0.2,
                max_tokens=180,
                timeout=24,
                thinking_level="none",
            )
        except Exception as exc:
            return {
                "ok": True,
                "wav_path": "" if created_tmp else str(target_path),
                "dsp": dsp,
                "description": dsp["dsp_summary"],
                "mix_tip": default_tip,
                "mood": default_mood,
                "model": "local_dsp",
                "used_llm": False,
                "warning": str(exc)[:180],
            }

        raw = str((resp or {}).get("text") or "").strip()
        try:
            parsed = extract_json_block(raw)
        except ValueError:
            parsed = None
        if not isinstance(parsed, dict):
            return {
                "ok": True,
                "wav_path": "" if created_tmp else str(target_path),
                "dsp": dsp,
                "description": raw[:240] or dsp["dsp_summary"],
                "mix_tip": default_tip,
                "mood": default_mood,
                "model": model,
                "used_llm": True,
            }
        mood = str(parsed.get("mood") or default_mood).strip().lower()
        if mood not in ("idle", "happy", "thinking", "alert"):
            mood = default_mood
        return {
            "ok": True,
            "wav_path": "" if created_tmp else str(target_path),
            "dsp": dsp,
            "description": str(parsed.get("description") or "").strip()[:260] or dsp["dsp_summary"],
            "mix_tip": str(parsed.get("mix_tip") or default_tip).strip()[:160],
            "mood": mood,
            "model": model,
            "used_llm": True,
        }
    finally:
        if created_tmp and target_path is not None:
            try:
                target_path.unlink(missing_ok=True)
            except OSError:
                pass
