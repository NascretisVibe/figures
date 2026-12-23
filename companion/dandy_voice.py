"""Dandy-Dungeon-style per-character filler-word WAV bank & utterance stitcher.

Generates short filler-word and ending clips once per character into
``rooms/<app_id>/sounds/dandy_bank/`` using (in priority order):
  1. An optional caller-supplied ``tts_fn(token, dest_path)`` (e.g. Gemini TTS).
  2. Optional local CLI TTS (``espeak-ng`` / ``espeak``) if installed.
  3. Zero-dependency NumPy formant/vowel syllable synthesis (offline fallback).
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Callable, Dict, List, Optional, Tuple
import wave

import numpy as np

from .rooms import DEFAULT_ROOMS_DIR, sanitize_room_id
from .voice_pipeline import register_synth_layer

SAMPLE_RATE = 22050

DANDY_CHARACTER_BANKS: Dict[str, Dict[str, Any]] = {
    "default": {
        "fillers": ("hmm", "uh-huh", "yep", "ooh", "ah", "heh"),
        "endings": {
            "statement": ("okay", "done", "right"),
            "question": ("huh", "hmm?", "right?"),
            "exclaim": ("yay", "aha", "nice"),
        },
        "base_hz": 185.0,
        "formant_scale": 1.0,
    },
    "pepako_puppet": {
        "fillers": ("tap", "hup", "ooh", "hm-hm", "snip", "yep"),
        "endings": {
            "statement": ("set", "neat", "done"),
            "question": ("hm?", "okay?", "see?"),
            "exclaim": ("ta-da", "snap", "yay"),
        },
        "base_hz": 225.0,
        "formant_scale": 1.12,
    },
    "gimp": {
        "fillers": ("mmh", "oh-oh", "wait", "hmm", "brush", "yep"),
        "endings": {
            "statement": ("layer", "clean", "neat"),
            "question": ("why?", "huh?", "sure?"),
            "exclaim": ("whoa", "aha", "boom"),
        },
        "base_hz": 170.0,
        "formant_scale": 0.96,
    },
    "krita": {
        "fillers": ("nya", "hmph", "ooh", "wait", "hey", "sketch"),
        "endings": {
            "statement": ("fine", "okay", "done"),
            "question": ("really?", "hm?", "now?"),
            "exclaim": ("hey!", "stop!", "nice!"),
        },
        "base_hz": 245.0,
        "formant_scale": 1.16,
    },
    "firefox": {
        "fillers": ("yip", "ooh", "tab", "hmm", "cool", "oh"),
        "endings": {
            "statement": ("gotcha", "saved", "fine"),
            "question": ("more?", "this?", "huh?"),
            "exclaim": ("wow", "neat", "yip"),
        },
        "base_hz": 215.0,
        "formant_scale": 1.08,
    },
    "cachyos": {
        "fillers": ("tsk", "heh", "bruh", "nope", "fast", "hm"),
        "endings": {
            "statement": ("shipped", "clean", "done"),
            "question": ("seriously?", "why?", "now?"),
            "exclaim": ("skill", "boom", "fast"),
        },
        "base_hz": 152.0,
        "formant_scale": 0.90,
    },
    "inkscape": {
        "fillers": ("snap", "curve", "hmm", "ooh", "node", "yup"),
        "endings": {
            "statement": ("aligned", "crisp", "set"),
            "question": ("snap?", "smooth?", "ok?"),
            "exclaim": ("sharp", "clean", "aha"),
        },
        "base_hz": 195.0,
        "formant_scale": 1.02,
    },
    "audacity": {
        "fillers": ("bop", "clip", "hmm", "check", "uh-huh", "amp"),
        "endings": {
            "statement": ("mixed", "level", "good"),
            "question": ("loud?", "clip?", "hear?"),
            "exclaim": ("crisp", "drop", "yeah"),
        },
        "base_hz": 162.0,
        "formant_scale": 0.94,
    },
    "kde_konqi": {
        "fillers": ("rawr", "hmm", "ooh", "neat", "yep", "gear"),
        "endings": {
            "statement": ("ready", "solid", "set"),
            "question": ("theme?", "glow?", "ok?"),
            "exclaim": ("plasma", "bright", "yeah"),
        },
        "base_hz": 178.0,
        "formant_scale": 0.98,
    },
    "kde_kori": {
        "fillers": ("mhm", "ooh", "soft", "hmm", "yep", "breeze"),
        "endings": {
            "statement": ("calm", "neat", "done"),
            "question": ("cozy?", "hm?", "ok?"),
            "exclaim": ("lovely", "yay", "shine"),
        },
        "base_hz": 236.0,
        "formant_scale": 1.14,
    },
    "kde_katie": {
        "fillers": ("nya", "ooh", "hm-hm", "cute", "yep", "spark"),
        "endings": {
            "statement": ("done", "tidy", "set"),
            "question": ("like?", "hm?", "next?"),
            "exclaim": ("ta-da", "yay", "spark"),
        },
        "base_hz": 258.0,
        "formant_scale": 1.20,
    },
}

_VOWEL_FORMANTS: Dict[str, Tuple[float, float]] = {
    "a": (720.0, 1220.0),
    "e": (500.0, 1850.0),
    "i": (320.0, 2250.0),
    "o": (460.0, 920.0),
    "u": (340.0, 820.0),
    "y": (350.0, 2050.0),
}
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _token_slug(token: str) -> str:
    return _SLUG_RE.sub("_", str(token or "").strip().lower()).strip("_") or "filler"


def get_dandy_bank_spec(app_id: str) -> Dict[str, Any]:
    """Return the filler/ending bank definition for ``app_id`` (fallback: ``default``)."""
    clean = sanitize_room_id(app_id)
    return DANDY_CHARACTER_BANKS.get(clean, DANDY_CHARACTER_BANKS["default"])


def dandy_bank_dir(app_id: str, rooms_dir: Optional[Path | str] = None) -> Path:
    """Return ``rooms/<app_id>/sounds/dandy_bank``."""
    root = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    return root / sanitize_room_id(app_id) / "sounds" / "dandy_bank"


def _write_wav_mono16(path: Path, samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(samples, dtype=np.float32)
    if arr.size == 0:
        arr = np.zeros(256, dtype=np.float32)
    peak = float(np.max(np.abs(arr)))
    if peak > 1e-5:
        arr = arr * (0.82 / peak)
    pcm = np.clip(arr * 32767.0, -32768.0, 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm.tobytes())
    return path


def _read_wav_mono_float(path: Path) -> Tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    if sw == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sw == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        data = np.zeros(256, dtype=np.float32)
    if ch > 1 and data.size >= ch:
        data = data.reshape(-1, ch).mean(axis=1)
    return data, int(sr)


def make_gemini_dandy_tts_fn(
    api_key: str,
    voice_name: str = "Kore",
    model: str = "gemini-3.8-flash-lite-tts",
) -> Callable[[str, Path], Any]:
    """Return a ``tts_fn(token, dest_path)`` that bakes crisp spoken filler clips via Gemini TTS once."""
    from .voice_engines import render_gemini_tts_sentence_wav

    def _gen(token: str, dest: Path) -> Any:
        render_gemini_tts_sentence_wav(
            str(token),
            Path(dest),
            api_key=str(api_key or ""),
            voice_name=str(voice_name or "Kore"),
            model=str(model or "gemini-3.8-flash-lite-tts"),
        )
        return dest

    return _gen


def _synth_formant_word_wav(
    word: str,
    out_path: Path,
    base_hz: float = 185.0,
    formant_scale: float = 1.0,
    sample_rate: int = SAMPLE_RATE,
) -> Path:
    """Zero-dependency NumPy formant/vowel syllable synthesizer with clear consonant bursts & syllable gaps."""
    raw_word = str(word or "").strip().lower()
    is_q = "?" in raw_word
    is_ex = "!" in raw_word
    syllables = [re.sub(r"[^a-z]", "", p) for p in re.split(r"[\s-]+", raw_word)]
    syllables = [s for s in syllables if s] or ["hm"]
    rng = np.random.default_rng(
        int(hashlib.blake2b("".join(syllables).encode("utf-8"), digest_size=4).hexdigest(), 16)
    )
    sr = max(8000, int(sample_rate))
    parts: List[np.ndarray] = []

    flat_len = max(1, sum(len(s) for s in syllables))
    pos_idx = 0
    for s_idx, syl in enumerate(syllables):
        for ch in syl:
            frac = pos_idx / max(1, flat_len - 1) if flat_len > 1 else 0.5
            pos_idx += 1
            if ch in _VOWEL_FORMANTS:
                dur_s = 0.095 if flat_len <= 3 else 0.074
                n = max(64, int(sr * dur_s))
                t = np.arange(n, dtype=np.float32) / sr
                f1, f2 = _VOWEL_FORMANTS[ch]
                f1 *= float(formant_scale)
                f2 *= float(formant_scale)
                contour = 1.0 + (
                    0.32 * frac
                    if is_q
                    else (0.16 * (1.0 - frac) if is_ex else 0.06 * math.sin(frac * math.pi))
                )
                f0 = max(75.0, float(base_hz) * contour)
                phase = 2.0 * math.pi * f0 * t
                sig = np.zeros(n, dtype=np.float32)
                for h in range(1, 14):
                    fh = f0 * h
                    if fh > sr * 0.45:
                        break
                    w1 = math.exp(-((fh - f1) / 170.0) ** 2)
                    w2 = 0.85 * math.exp(-((fh - f2) / 280.0) ** 2)
                    amp = (w1 + w2) / (0.60 + 0.11 * h)
                    sig += float(amp) * np.sin(h * phase)
                env = np.minimum(1.0, t * 85.0) * np.minimum(1.0, (dur_s - t) * 55.0)
                env = np.clip(env, 0.0, 1.0).astype(np.float32)
                parts.append(sig * env)
            elif ch in ("m", "n", "l", "r", "w"):
                dur_s = 0.056
                n = max(48, int(sr * dur_s))
                t = np.arange(n, dtype=np.float32) / sr
                f0 = max(75.0, float(base_hz) * (0.94 + 0.12 * frac))
                hum = 0.6 * np.sin(2.0 * math.pi * f0 * t) + 0.25 * np.sin(4.0 * math.pi * f0 * t)
                env = np.hanning(n).astype(np.float32)
                parts.append(hum * env)
            else:
                dur_s = 0.036 if ch in ("p", "t", "k", "b", "d", "g") else 0.040
                n = max(32, int(sr * dur_s))
                noise = rng.normal(0.0, 0.34, size=n).astype(np.float32)
                if ch in ("s", "f", "h", "z", "t", "k"):
                    noise = np.diff(noise, prepend=0.0)
                if ch in ("p", "t", "k", "b", "d", "g"):
                    # Crisp plosive burst followed by tiny closure gap.
                    env = np.exp(-np.linspace(0.0, 5.5, n, dtype=np.float32))
                    parts.append(noise * env * 0.72)
                    parts.append(np.zeros(max(16, int(sr * 0.012)), dtype=np.float32))
                else:
                    env = np.linspace(1.0, 0.0, n, dtype=np.float32) ** 1.25
                    parts.append(noise * env * 0.58)
        if s_idx < len(syllables) - 1:
            parts.append(np.zeros(max(32, int(sr * 0.038)), dtype=np.float32))

    out = np.concatenate(parts) if parts else np.zeros(512, dtype=np.float32)
    return _write_wav_mono16(Path(out_path), out, sample_rate=sr)


def _try_cli_tts(token: str, dest: Path, base_hz: float) -> bool:
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe:
        return False
    pitch = int(max(10, min(95, round(50 + (float(base_hz) - 185.0) * 0.28))))
    try:
        proc = subprocess.run(
            [exe, "-s", "165", "-p", str(pitch), "-w", str(dest), str(token)],
            capture_output=True,
            timeout=3.0,
            check=False,
        )
        return proc.returncode == 0 and dest.is_file() and dest.stat().st_size > 44
    except Exception:
        return False


def build_dandy_wav_bank(
    app_id: str,
    rooms_dir: Optional[Path | str] = None,
    tts_fn: Optional[Callable[[str, Path], Any]] = None,
    overwrite: bool = False,
    prefer_cli_tts: bool = True,
    source: str = "auto",
    custom_fillers: Optional[List[str]] = None,
    custom_endings: Optional[List[str]] = None,
    api_key: str = "",
    tts_voice: str = "Kore",
    tts_model: str = "gemini-3.8-flash-lite-tts",
) -> Dict[str, Path]:
    """Build or reuse cached filler/ending WAV clips for ``app_id``."""
    spec = get_dandy_bank_spec(app_id)
    folder = dandy_bank_dir(app_id, rooms_dir=rooms_dir)
    folder.mkdir(parents=True, exist_ok=True)
    src_mode = str(source or "auto").strip().lower()
    eff_tts_fn = tts_fn
    if eff_tts_fn is None and src_mode == "gemini_tts" and str(api_key or "").strip():
        eff_tts_fn = make_gemini_dandy_tts_fn(api_key, voice_name=tts_voice, model=tts_model)
    eff_cli = False if src_mode == "formant" else bool(prefer_cli_tts)

    clean_cf = [str(w).strip() for w in (custom_fillers or ()) if str(w).strip()]
    clean_ce = [str(w).strip() for w in (custom_endings or ()) if str(w).strip()]
    tokens: List[str] = clean_cf if clean_cf else list(spec.get("fillers") or ())
    if clean_ce:
        tokens.extend(clean_ce)
    else:
        endings = spec.get("endings") or {}
        for key in ("statement", "question", "exclaim"):
            tokens.extend(list(endings.get(key) or ()))

    unique_tokens: List[str] = []
    seen = set()
    for tok in tokens:
        t_clean = str(tok or "").strip()
        if t_clean and t_clean not in seen:
            seen.add(t_clean)
            unique_tokens.append(t_clean)

    out_map: Dict[str, Path] = {}
    base_hz = float(spec.get("base_hz", 185.0))
    f_scale = float(spec.get("formant_scale", 1.0))

    for tok in unique_tokens:
        dest = folder / f"{_token_slug(tok)}.wav"
        if dest.is_file() and dest.stat().st_size > 44 and not overwrite:
            out_map[tok] = dest
            continue
        made = False
        if eff_tts_fn is not None:
            try:
                eff_tts_fn(tok, dest)
                made = dest.is_file() and dest.stat().st_size > 44
            except Exception:
                made = False
        if not made and eff_cli:
            made = _try_cli_tts(tok, dest, base_hz=base_hz)
        if not made:
            _synth_formant_word_wav(tok, dest, base_hz=base_hz, formant_scale=f_scale)
        out_map[tok] = dest
    return out_map


def select_dandy_clips_for_text(
    app_id: str,
    text: str,
    custom_fillers: Optional[List[str]] = None,
    custom_endings: Optional[List[str]] = None,
) -> Tuple[List[str], str]:
    """Deterministically pick 1-4 fillers plus a punctuation-matched ending token."""
    spec = get_dandy_bank_spec(app_id)
    clean = str(text or "").strip()
    if "?" in clean[-3:]:
        inflection = "question"
    elif "!" in clean[-3:]:
        inflection = "exclaim"
    else:
        inflection = "statement"

    words = [w for w in clean.split() if any(ch.isalnum() for ch in w)]
    filler_count = max(1, min(4, 1 + len(words) // 4))
    seed = int(hashlib.blake2b(clean.lower().encode("utf-8"), digest_size=4).hexdigest(), 16)
    clean_cf = [str(w).strip() for w in (custom_fillers or ()) if str(w).strip()]
    clean_ce = [str(w).strip() for w in (custom_endings or ()) if str(w).strip()]
    fillers = clean_cf if clean_cf else list(spec.get("fillers") or DANDY_CHARACTER_BANKS["default"]["fillers"])
    endings = clean_ce if clean_ce else list((spec.get("endings") or {}).get(inflection) or ("okay",))

    chosen: List[str] = []
    for i in range(filler_count):
        chosen.append(fillers[(seed + i * 7) % len(fillers)])
    chosen.append(endings[(seed >> 3) % len(endings)])
    return chosen, inflection


def _resample_clip(samples: np.ndarray, ratio: float) -> np.ndarray:
    r = max(0.5, min(2.2, float(ratio)))
    if abs(r - 1.0) < 1e-3 or samples.size < 8:
        return samples
    out_len = max(24, int(round(samples.size / r)))
    x_old = np.linspace(0.0, 1.0, samples.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, out_len, endpoint=False)
    return np.interp(x_new, x_old, samples).astype(np.float32)


def synthesize_dandy_utterance(
    app_id: str,
    text: str,
    out_wav: Path | str,
    rooms_dir: Optional[Path | str] = None,
    pitch_mult: float = 1.0,
    speed_mult: float = 1.0,
    tts_fn: Optional[Callable[[str, Path], Any]] = None,
    source: str = "auto",
    custom_fillers: Optional[List[str]] = None,
    custom_endings: Optional[List[str]] = None,
    pitch_jitter: float = 0.03,
    api_key: str = "",
    tts_voice: str = "Kore",
    tts_model: str = "gemini-3.8-flash-lite-tts",
) -> Optional[Tuple[Path, float, str]]:
    """Stitch cached Dandy-style filler & ending WAV clips into one utterance WAV."""
    clean = str(text or "").strip()
    if not clean:
        return None
    bank = build_dandy_wav_bank(
        app_id,
        rooms_dir=rooms_dir,
        tts_fn=tts_fn,
        overwrite=False,
        source=source,
        custom_fillers=custom_fillers,
        custom_endings=custom_endings,
        api_key=api_key,
        tts_voice=tts_voice,
        tts_model=tts_model,
    )
    tokens, inflection = select_dandy_clips_for_text(
        app_id,
        clean,
        custom_fillers=custom_fillers,
        custom_endings=custom_endings,
    )
    if not tokens:
        return None

    sr_target = SAMPLE_RATE
    p_mult = max(0.5, min(2.0, float(pitch_mult or 1.0)))
    s_mult = max(0.5, min(2.2, float(speed_mult or 1.0)))
    j_scale = max(0.0, min(0.15, float(pitch_jitter if pitch_jitter is not None else 0.03)))
    gap_n = max(64, int(sr_target * (0.048 / s_mult)))
    pieces: List[np.ndarray] = []

    for idx, tok in enumerate(tokens):
        clip_path = bank.get(tok)
        if clip_path is None or not clip_path.is_file():
            continue
        data, sr = _read_wav_mono_float(clip_path)
        if sr != sr_target and sr > 0:
            data = _resample_clip(data, float(sr) / float(sr_target))
        jitter = ((idx * 5 + len(tok)) % 5 - 2) * j_scale
        ratio = p_mult * (1.0 + jitter)
        if idx == len(tokens) - 1:
            if inflection == "question":
                ratio *= 1.12
            elif inflection == "exclaim":
                ratio *= 1.07
        seg = _resample_clip(data, ratio * s_mult)
        fade = min(96, seg.size // 4)
        if fade > 2:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            seg[:fade] *= ramp
            seg[-fade:] *= ramp[::-1]
        pieces.append(seg)
        if idx < len(tokens) - 1:
            pieces.append(np.zeros(gap_n, dtype=np.float32))

    if not pieces:
        return None
    merged = np.concatenate(pieces)
    dest = _write_wav_mono16(Path(out_wav), merged, sample_rate=sr_target)
    dur_s = float(merged.size) / float(sr_target)
    return dest, dur_s, "dandy_filler"


def _dandy_pipeline_synth(payload: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    app_id = str(ctx.get("app_id") or "default")
    text = str(payload.get("text") or "")
    tokens, inflection = select_dandy_clips_for_text(app_id, text)
    out_wav = ctx.get("out_wav")
    rendered = None
    if out_wav:
        res = synthesize_dandy_utterance(
            app_id,
            text,
            out_wav,
            rooms_dir=ctx.get("rooms_dir"),
            pitch_mult=float(ctx.get("pitch_mult", 1.0) or 1.0),
            speed_mult=float(ctx.get("speed_mult", 1.0) or 1.0),
        )
        if res is not None:
            rendered = str(res[0])
    return {
        "engine": "dandy_filler",
        "app_id": app_id,
        "selected_tokens": tokens,
        "inflection": inflection,
        "wav_path": rendered,
    }


register_synth_layer("dandy_filler", _dandy_pipeline_synth)
