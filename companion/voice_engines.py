"""Extra Companion voice engines: OpenUTAU, GibberLink (ggwave), Bytebeat (AST + Node), Tracker MOD/XM/S3M, Gemini TTS."""

from __future__ import annotations

import ast
import base64
import ctypes
import ctypes.util
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Tuple
import wave

import numpy as np

from .rooms import DEFAULT_ROOMS_DIR, sanitize_room_id
from .speech import resolve_external_audio_root

SAMPLE_RATE = 22050
DEFAULT_EXTERNAL_AUDIO_ROOT = Path.home() / "Desktop" / "other stuff"
DEFAULT_ASSETS_VOICES_DIR = Path(__file__).resolve().parents[1] / "assets" / "voices"
DEFAULT_TTS_CACHE_DIR = Path.home() / ".cache" / "ai_gimp_addons" / "tts_cache"
TRACKER_EXTENSIONS = (".mod", ".xm", ".s3m", ".it", ".stm", ".mo3")

UTAU_FORMANT_PRESET_ID = "__formant__"
TRACKER_FALLBACK_PRESET_ID = "__amiga_fallback__"

GIBBERLINK_PROTOCOLS: Dict[int, str] = {
    0: "Normal",
    1: "Fast (Default)",
    2: "Fastest",
    6: "[DT] Normal",
    7: "[DT] Fast",
    8: "[DT] Fastest",
    9: "[MT] Normal",
    10: "[MT] Fast",
    11: "[MT] Fastest",
}

# ---------------------------------------------------------------------------
# Shared WAV / DSP helpers
# ---------------------------------------------------------------------------


def _write_wav_mono_16bit(samples_f32: np.ndarray, out_path: Path, sample_rate: int = SAMPLE_RATE) -> Path:
    arr = np.asarray(samples_f32, dtype=np.float32)
    if arr.size == 0:
        arr = np.zeros(1, dtype=np.float32)
    arr = np.nan_to_num(arr, nan=0.0, posinf=1.0, neginf=-1.0)
    arr = np.clip(arr, -1.0, 1.0)
    pcm = (arr * 32767.0).astype("<i2")
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.tmp")
    with wave.open(str(tmp), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm.tobytes())
    os.replace(tmp, out)
    return out


def _read_wav_duration_s(wav_path: Path) -> float:
    try:
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.getnframes()
            rate = max(1, wf.getframerate())
            return round(frames / float(rate), 3)
    except Exception:
        return 0.0


def _read_wav_mono_f32(path: Path, target_sr: int = SAMPLE_RATE) -> Optional[np.ndarray]:
    """Read 8/16/24/32-bit mono or stereo PCM WAV into float32 mono resampled to ``target_sr``."""
    p = Path(path)
    if not p.is_file():
        return None
    try:
        with wave.open(str(p), "rb") as wf:
            n_ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = max(1, wf.getframerate())
            n_frames = wf.getnframes()
            raw = wf.readframes(n_frames)
    except Exception:
        return None

    if not raw or n_ch <= 0:
        return None

    if sw == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sw == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sw == 3:
        b = np.frombuffer(raw, dtype=np.uint8)
        n_samp = b.size // 3
        b = b[: n_samp * 3].reshape(n_samp, 3)
        signed = (
            b[:, 0].astype(np.int32)
            | (b[:, 1].astype(np.int32) << 8)
            | (b[:, 2].astype(np.int32) << 16)
        )
        signed = np.where(signed & 0x800000, signed - 0x1000000, signed)
        data = signed.astype(np.float32) / 8388608.0
    elif sw == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        return None

    if n_ch > 1:
        usable = (data.size // n_ch) * n_ch
        data = data[:usable].reshape(-1, n_ch).mean(axis=1)

    if sr != target_sr and data.size > 1:
        new_len = max(1, int(round(data.size * (float(target_sr) / float(sr)))))
        old_idx = np.linspace(0.0, data.size - 1, num=data.size, dtype=np.float64)
        new_idx = np.linspace(0.0, data.size - 1, num=new_len, dtype=np.float64)
        data = np.interp(new_idx, old_idx, data).astype(np.float32)
    return data.astype(np.float32)


def _fade_edges(samples: np.ndarray, fade_ms: float = 4.0, sr: int = SAMPLE_RATE) -> np.ndarray:
    out = np.asarray(samples, dtype=np.float32).copy()
    if out.size < 4:
        return out
    n_fade = min(out.size // 2, max(1, int(round(sr * (fade_ms / 1000.0)))))
    ramp = np.linspace(0.0, 1.0, n_fade, dtype=np.float32)
    out[:n_fade] *= ramp
    out[-n_fade:] *= ramp[::-1]
    return out


def _pitch_shift_resample(samples: np.ndarray, ratio: float) -> np.ndarray:
    arr = np.asarray(samples, dtype=np.float32)
    if arr.size < 2:
        return arr
    r = max(0.35, min(3.0, float(ratio)))
    if abs(r - 1.0) < 1e-3:
        return arr
    new_len = max(4, int(round(arr.size / r)))
    old_x = np.linspace(0.0, 1.0, num=arr.size, dtype=np.float64)
    new_x = np.linspace(0.0, 1.0, num=new_len, dtype=np.float64)
    return np.interp(new_x, old_x, arr).astype(np.float32)


def _normalize_peak(samples: np.ndarray, target: float = 0.62) -> np.ndarray:
    arr = np.asarray(samples, dtype=np.float32)
    peak = float(np.max(np.abs(arr))) if arr.size else 0.0
    if peak > 1e-6:
        arr = arr * (target / peak)
    return arr


def _clamp_mult(val: float, lo: float = 0.4, hi: float = 2.5) -> float:
    try:
        return max(lo, min(hi, float(val)))
    except (TypeError, ValueError):
        return 1.0


# ---------------------------------------------------------------------------
# Engine 1: OpenUTAU / UTAU CV & English Delta Voicebank
# ---------------------------------------------------------------------------

_HIRAGANA_TO_ROMAJI: Dict[str, str] = {
    "あ": "a", "い": "i", "う": "u", "え": "e", "お": "o",
    "か": "ka", "き": "ki", "く": "ku", "け": "ke", "こ": "ko",
    "が": "ga", "ぎ": "gi", "ぐ": "gu", "げ": "ge", "ご": "go",
    "さ": "sa", "し": "shi", "す": "su", "せ": "se", "そ": "so",
    "ざ": "za", "じ": "ji", "ず": "zu", "ぜ": "ze", "ぞ": "zo",
    "た": "ta", "ち": "chi", "つ": "tsu", "て": "te", "と": "to",
    "だ": "da", "ぢ": "di", "づ": "du", "で": "de", "ど": "do",
    "な": "na", "に": "ni", "ぬ": "nu", "ね": "ne", "の": "no",
    "は": "ha", "ひ": "hi", "ふ": "fu", "へ": "he", "ほ": "ho",
    "ば": "ba", "び": "bi", "ぶ": "bu", "べ": "be", "ぼ": "bo",
    "ぱ": "pa", "ぴ": "pi", "ぷ": "pu", "ぺ": "pe", "ぽ": "po",
    "ま": "ma", "み": "mi", "む": "mu", "め": "me", "も": "mo",
    "や": "ya", "ゆ": "yu", "よ": "yo",
    "ら": "ra", "り": "ri", "る": "ru", "れ": "re", "ろ": "ro",
    "わ": "wa", "を": "wo", "ん": "n",
}

_VOWELS = set("aeiou")
_VOWEL_FORMANTS: Dict[str, Tuple[float, float]] = {
    "a": (730.0, 1090.0),
    "i": (270.0, 2290.0),
    "u": (300.0, 870.0),
    "e": (530.0, 1840.0),
    "o": (570.0, 840.0),
}
_ROMAJI_MAP_CHAR = {
    "c": "k", "j": "y", "l": "r", "q": "k", "v": "b", "x": "k", "y": "y",
}
_DELTA_VOWEL_CANDIDATES: Dict[str, Tuple[str, ...]] = {
    "a": ("a", "A", "{", "@", "Q"),
    "e": ("e", "E", "3", "@"),
    "i": ("i", "I", "i:"),
    "o": ("o", "O", "Q", "@"),
    "u": ("u", "U", "3", "@"),
}


def _looks_like_utau_dir(path: Path) -> bool:
    if not path.is_dir():
        return False
    if (path / "oto.ini").is_file():
        return True
    wavs = [p for p in path.iterdir() if p.is_file() and p.suffix.lower() == ".wav"]
    return len(wavs) >= 5


def _find_utau_dirs_recursive(root: Path, max_depth: int = 4) -> List[Tuple[str, Path]]:
    """Walk ``root`` up to ``max_depth`` preferring directories that contain ``oto.ini``."""
    if not root.is_dir():
        return []
    found_oto: List[Tuple[str, Path]] = []
    found_wav: List[Tuple[str, Path]] = []

    def _walk(cur: Path, depth: int, top_label: str) -> None:
        if depth > max_depth or not cur.is_dir():
            return
        if (cur / "oto.ini").is_file():
            label = top_label or cur.name
            found_oto.append((label, cur))
            return
        sub_dirs = [
            p for p in sorted(cur.iterdir(), key=lambda x: x.name.lower())
            if p.is_dir() and not p.name.startswith(".")
        ]
        prev_count = len(found_oto)
        for sub in sub_dirs:
            next_label = top_label if top_label else sub.name
            _walk(sub, depth + 1, next_label)
        if len(found_oto) == prev_count and _looks_like_utau_dir(cur):
            label = top_label or cur.name
            found_wav.append((label, cur))

    _walk(root, 0, "")
    return found_oto + found_wav


def discover_utau_banks(
    app_id: Optional[str] = None,
    rooms_dir: Optional[Path] = None,
    external_root: Optional[Path] = None,
    assets_voices_dir: Optional[Path] = None,
) -> Dict[str, Path]:
    """Recursively discover UTAU / OpenUTAU voicebank folders up to depth 4."""
    banks: Dict[str, Path] = {}
    seen_paths = set()
    r_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    ext_root = resolve_external_audio_root(external_root)
    av_dir = Path(assets_voices_dir) if assets_voices_dir is not None else DEFAULT_ASSETS_VOICES_DIR

    def _add(label: str, path: Path) -> None:
        res = str(path.resolve())
        if res in seen_paths:
            return
        seen_paths.add(res)
        key = label
        n = 2
        while key in banks:
            if banks[key].name == path.name and (banks[key] / "oto.ini").is_file() == (path / "oto.ini").is_file():
                # Avoid duplicate copies of the exact same bank across assets/ and other stuff/
                return
            key = f"{label} ({n})"
            n += 1
        banks[key] = path

    if app_id:
        clean = sanitize_room_id(app_id)
        room_sounds = r_dir / clean / "sounds"
        for lbl, p in _find_utau_dirs_recursive(room_sounds / "utau", max_depth=4):
            _add(f"room:{clean}/{lbl}", p)
        if room_sounds.is_dir():
            for sub in sorted(room_sounds.iterdir(), key=lambda x: x.name.lower()):
                if sub.is_dir() and sub.name.lower() not in ("utau", "mods", "bytebeat") and not sub.name.startswith("."):
                    for lbl, p in _find_utau_dirs_recursive(sub, max_depth=3):
                        _add(f"room:{clean}/{lbl}", p)

    for lbl, p in _find_utau_dirs_recursive(av_dir / "utau", max_depth=4):
        _add(lbl, p)

    for folder_name in ("utau", "openutau", "vocaloids"):
        for lbl, p in _find_utau_dirs_recursive(ext_root / folder_name, max_depth=4):
            _add(lbl, p)

    return banks


def _parse_float(raw: str, default: float = 0.0) -> float:
    try:
        return float(raw.strip())
    except (TypeError, ValueError):
        return default


def parse_oto_ini(folder: Path) -> Dict[str, Dict[str, Any]]:
    """Parse UTAU ``oto.ini`` preserving exact-case X-SAMPA aliases plus Hiragana/romaji."""
    target = Path(folder)
    oto_path = target / "oto.ini"
    entries: Dict[str, Dict[str, Any]] = {}

    if oto_path.is_file():
        text = ""
        for enc in ("utf-8-sig", "utf-8", "cp932", "shift_jis", "latin-1"):
            try:
                text = oto_path.read_text(encoding=enc)
                break
            except (UnicodeDecodeError, OSError):
                continue
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            wav_name, rest = line.split("=", 1)
            wav_path = target / wav_name.strip()
            parts = rest.split(",")
            alias_raw = parts[0].strip() if parts else Path(wav_name.strip()).stem
            if not alias_raw:
                alias_raw = Path(wav_name.strip()).stem
            offset_ms = _parse_float(parts[1]) if len(parts) > 1 else 0.0
            consonant_ms = _parse_float(parts[2]) if len(parts) > 2 else 0.0
            cutoff_ms = _parse_float(parts[3]) if len(parts) > 3 else 0.0
            preutt_ms = _parse_float(parts[4]) if len(parts) > 4 else 0.0
            overlap_ms = _parse_float(parts[5]) if len(parts) > 5 else 0.0
            rec = {
                "path": wav_path,
                "alias": alias_raw,
                "offset_ms": offset_ms,
                "consonant_ms": consonant_ms,
                "cutoff_ms": cutoff_ms,
                "preutterance_ms": preutt_ms,
                "overlap_ms": overlap_ms,
            }
            # Preserve exact case for English Delta X-SAMPA (e.g. A, E, I, O, U, @, {, hA, - A)
            entries.setdefault(alias_raw, rec)
            stripped_lead = alias_raw.lstrip("- ").strip()
            if stripped_lead:
                entries.setdefault(stripped_lead, rec)
            norm_alias = stripped_lead.lower()
            romaji = _HIRAGANA_TO_ROMAJI.get(norm_alias, _HIRAGANA_TO_ROMAJI.get(alias_raw, norm_alias))
            entries.setdefault(romaji, rec)

    if target.is_dir():
        for wav in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            if not wav.is_file() or wav.suffix.lower() != ".wav":
                continue
            stem = wav.stem.strip()
            romaji = _HIRAGANA_TO_ROMAJI.get(stem, stem.lower())
            entries.setdefault(
                romaji,
                {
                    "path": wav,
                    "alias": stem,
                    "offset_ms": 0.0,
                    "consonant_ms": 0.0,
                    "cutoff_ms": 0.0,
                    "preutterance_ms": 0.0,
                    "overlap_ms": 0.0,
                },
            )
    return entries


def _lookup_oto_entry(oto_entries: Dict[str, Dict[str, Any]], syl: str) -> Optional[Dict[str, Any]]:
    if not oto_entries:
        return None
    if syl in oto_entries:
        return oto_entries[syl]

    # Try English Delta X-SAMPA candidate mappings (both CV and V)
    low = syl.lower()
    vowel = ""
    cons = ""
    for i, ch in enumerate(low):
        if ch in _VOWELS:
            cons = low[:i]
            vowel = ch
            break

    if vowel:
        v_cands = _DELTA_VOWEL_CANDIDATES.get(vowel, (vowel,))
        candidates: List[str] = []
        if cons:
            c_try = [cons]
            if cons == "sh":
                c_try.append("S")
            elif cons == "ch":
                c_try.append("tS")
            elif cons == "ts":
                c_try.append("ts")
            for cc in c_try:
                for vv in v_cands:
                    candidates.append(f"{cc}{vv}")
                    candidates.append(f"- {cc}{vv}")
        for vv in v_cands:
            candidates.append(vv)
            candidates.append(f"- {vv}")
        for cand in candidates:
            if cand in oto_entries:
                return oto_entries[cand]

    for ch in reversed(low):
        if ch in _VOWELS and ch in oto_entries:
            return oto_entries[ch]
    return None


def _clause_inflection(text: str, pos: int) -> str:
    for ch in text[pos:]:
        if ch == "?":
            return "question"
        if ch == "!":
            return "exclaim"
        if ch in (".", "\n"):
            return "statement"
    return "statement"


def text_to_cv_syllables(text: str) -> List[Tuple[str, str]]:
    """Convert plain text into Japanese-style CV syllable tokens + pause markers."""
    raw = (text or "").strip()
    if not raw:
        return []
    out: List[Tuple[str, str]] = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch.isspace():
            if out and out[-1][0] not in (" ", ",", "."):
                out.append((" ", "statement"))
            i += 1
            continue
        if ch in (",", ";", ":"):
            out.append((",", "statement"))
            i += 1
            continue
        if ch in (".", "!", "?", "\n"):
            out.append((".", "statement"))
            i += 1
            continue

        low = ch.lower()
        inf = _clause_inflection(raw, i)
        if low in _VOWELS:
            out.append((low, inf))
            i += 1
            continue
        if low.isalpha():
            tri = raw[i : i + 3].lower()
            di = raw[i : i + 2].lower()
            if tri in ("shi", "chi", "tsu"):
                out.append((tri, inf))
                i += 3
                continue
            if di in (
                "ka", "ki", "ku", "ke", "ko", "sa", "su", "se", "so",
                "ta", "te", "to", "na", "ni", "nu", "ne", "no",
                "ha", "hi", "fu", "he", "ho", "ma", "mi", "mu", "me", "mo",
                "ya", "yu", "yo", "ra", "ri", "ru", "re", "ro", "wa", "wo",
                "ga", "gi", "gu", "ge", "go", "za", "ji", "zu", "ze", "zo",
                "da", "di", "du", "de", "do", "ba", "bi", "bu", "be", "bo",
                "pa", "pi", "pu", "pe", "po",
            ):
                out.append((di, inf))
                i += 2
                continue
            mapped_c = _ROMAJI_MAP_CHAR.get(low, low)
            if i + 1 < n and raw[i + 1].lower() in _VOWELS:
                out.append((mapped_c + raw[i + 1].lower(), inf))
                i += 2
                continue
            if low == "n":
                out.append(("n", inf))
            else:
                out.append((mapped_c + ("u" if low in ("t", "d", "k", "g", "b", "p") else "a"), inf))
            i += 1
            continue
        i += 1
    return out


def _synth_formant_cv(
    syllable: str,
    sr: int = SAMPLE_RATE,
    pitch_hz: float = 240.0,
    dur_s: float = 0.11,
) -> np.ndarray:
    """Built-in 2-formant retro vowel/consonant synth (also kept as an explicit preset)."""
    n = max(64, int(round(sr * dur_s)))
    t = np.arange(n, dtype=np.float32) / float(sr)
    vowel = "a"
    for ch in reversed(syllable.lower()):
        if ch in _VOWELS:
            vowel = ch
            break
    if syllable.lower() == "n":
        f1, f2 = 250.0, 900.0
    else:
        f1, f2 = _VOWEL_FORMANTS.get(vowel, (600.0, 1300.0))

    vib = 1.0 + 0.014 * np.sin(2.0 * math.pi * 5.8 * t)
    phase = 2.0 * math.pi * np.cumsum((pitch_hz * vib) / float(sr))
    carrier = np.sin(phase) + 0.45 * np.sin(2.0 * phase) + 0.22 * np.sin(3.0 * phase)
    formants = (
        0.65 * np.sin(2.0 * math.pi * f1 * t)
        + 0.35 * np.sin(2.0 * math.pi * f2 * t)
    )
    sig = 0.55 * carrier + 0.45 * formants * (0.65 + 0.35 * np.sin(phase))

    if len(syllable) > 1 and syllable[0] not in _VOWELS:
        c_len = min(n // 3, int(round(sr * 0.022)))
        if c_len > 2:
            rng = np.random.default_rng(abs(hash(syllable)) & 0xFFFFFFFF)
            burst = rng.normal(0.0, 0.28, c_len).astype(np.float32)
            env_c = np.linspace(1.0, 0.0, c_len, dtype=np.float32)
            sig[:c_len] = 0.35 * sig[:c_len] + burst * env_c

    env = np.ones(n, dtype=np.float32)
    atk = min(n // 3, int(round(sr * 0.012)))
    rel = min(n // 2, int(round(sr * 0.032)))
    if atk > 0:
        env[:atk] = np.linspace(0.0, 1.0, atk, dtype=np.float32)
    if rel > 0:
        env[-rel:] = np.linspace(1.0, 0.0, rel, dtype=np.float32)
    return _fade_edges((sig * env).astype(np.float32), fade_ms=3.0, sr=sr)


def _slice_oto_wav(
    entry: Dict[str, Any],
    target_sr: int = SAMPLE_RATE,
    max_dur_s: float = 0.19,
) -> Optional[np.ndarray]:
    samples = _read_wav_mono_f32(Path(entry["path"]), target_sr=target_sr)
    if samples is None or samples.size < 16:
        return None
    offset_s = max(0.0, float(entry.get("offset_ms", 0.0)) / 1000.0)
    start_idx = min(samples.size - 1, int(round(offset_s * target_sr)))
    cutoff_ms = float(entry.get("cutoff_ms", 0.0))
    if cutoff_ms < 0.0:
        dur_s = max(0.04, abs(cutoff_ms) / 1000.0)
        end_idx = min(samples.size, start_idx + int(round(dur_s * target_sr)))
    elif cutoff_ms > 0.0:
        end_idx = max(start_idx + 16, samples.size - int(round((cutoff_ms / 1000.0) * target_sr)))
    else:
        end_idx = samples.size
    seg = samples[start_idx:end_idx]
    if seg.size < 16:
        return None
    max_len = max(64, int(round(target_sr * max_dur_s)))
    if seg.size > max_len:
        seg = seg[:max_len]
    return _fade_edges(seg, fade_ms=5.0, sr=target_sr)


def render_utau_sentence_wav(
    text: str,
    out_path: Path,
    bank_dir: Optional[Path] = None,
    pitch_mult: float = 1.0,
    speed_mult: float = 1.0,
    sample_rate: int = SAMPLE_RATE,
    use_ipa: bool = False,
) -> Optional[Tuple[Path, float, str]]:
    """Render text via UTAU CV/English Delta voicebank WAVs (or explicit built-in formant preset)."""
    if use_ipa:
        from .voice_pipeline import ipa_to_utau_syllables

        syllables = ipa_to_utau_syllables(text)[:48]
    else:
        syllables = text_to_cv_syllables(text)[:48]
    if not syllables:
        return None

    p_mult = _clamp_mult(pitch_mult, 0.45, 2.2)
    s_mult = _clamp_mult(speed_mult, 0.4, 2.5)
    inv_spd = 1.0 / s_mult

    use_formant_only = bank_dir is None or str(bank_dir) == UTAU_FORMANT_PRESET_ID
    oto_entries: Dict[str, Dict[str, Any]] = {}
    if not use_formant_only and Path(bank_dir).is_dir():
        oto_entries = parse_oto_ini(Path(bank_dir))

    chunks: List[np.ndarray] = []
    used_bank = False
    base_scale = (1.0, 1.06, 1.12, 1.19, 1.06)

    for idx, (syl, inf) in enumerate(syllables):
        if syl == " ":
            chunks.append(np.zeros(max(16, int(sample_rate * 0.055 * inv_spd)), dtype=np.float32))
            continue
        if syl == ",":
            chunks.append(np.zeros(max(16, int(sample_rate * 0.11 * inv_spd)), dtype=np.float32))
            continue
        if syl == ".":
            chunks.append(np.zeros(max(16, int(sample_rate * 0.18 * inv_spd)), dtype=np.float32))
            continue

        inf_mult = 1.16 if inf == "question" else (1.08 if inf == "exclaim" else 1.0)
        melody = base_scale[idx % len(base_scale)] * inf_mult * p_mult

        seg: Optional[np.ndarray] = None
        if oto_entries:
            rec = _lookup_oto_entry(oto_entries, syl)
            if rec is not None:
                raw_seg = _slice_oto_wav(rec, target_sr=sample_rate, max_dur_s=0.19 * inv_spd)
                if raw_seg is not None:
                    seg = _pitch_shift_resample(raw_seg, melody)
                    used_bank = True

        if seg is None:
            seg = _synth_formant_cv(
                syl,
                sr=sample_rate,
                pitch_hz=235.0 * melody,
                dur_s=max(0.045, 0.105 * inv_spd),
            )

        chunks.append(_fade_edges(seg, fade_ms=4.0, sr=sample_rate))
        chunks.append(np.zeros(max(8, int(sample_rate * 0.012 * inv_spd)), dtype=np.float32))

    if not chunks:
        return None
    buf = _normalize_peak(np.concatenate(chunks), target=0.60)
    written = _write_wav_mono_16bit(buf, Path(out_path), sample_rate=sample_rate)
    base_lbl = "utau_bank" if used_bank else "utau_formant"
    return written, round(buf.size / float(sample_rate), 3), (f"{base_lbl}_ipa" if use_ipa else base_lbl)


# ---------------------------------------------------------------------------
# Engine 2: Real GibberLink FSK Protocol (ggwave CLI / pkg / MFSK-16) + Handshake
# ---------------------------------------------------------------------------


def find_ggwave_binary(external_root: Optional[Path] = None) -> Optional[Path]:
    """Locate ``ggwave-to-file`` on PATH or inside local build directories."""
    on_path = shutil.which("ggwave-to-file")
    if on_path:
        return Path(on_path)
    ext_root = resolve_external_audio_root(external_root)
    candidates = (
        ext_root / "agy" / "ggwave" / "build" / "bin" / "ggwave-to-file",
        ext_root / "ggwave" / "build" / "bin" / "ggwave-to-file",
        DEFAULT_ASSETS_VOICES_DIR / "ggwave" / "ggwave-to-file",
    )
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    return None


def _crc8(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


def _tone_segment(freq_hz: float, dur_s: float, sr: int) -> np.ndarray:
    n = max(16, int(round(sr * dur_s)))
    t = np.arange(n, dtype=np.float32) / float(sr)
    sig = 0.85 * np.sin(2.0 * math.pi * freq_hz * t) + 0.15 * np.sin(4.0 * math.pi * freq_hz * t)
    win = np.hanning(n).astype(np.float32)
    return (sig * win).astype(np.float32)


def _synth_gibberlink_handshake(sr: int = SAMPLE_RATE, pitch_mult: float = 1.0) -> np.ndarray:
    """Sci-fi dual-agent modem handshake chirp sequence (~0.42s)."""
    pm = _clamp_mult(pitch_mult, 0.5, 2.0)
    parts = [
        # Agent A call
        _tone_segment(1480.0 * pm, 0.055, sr),
        _tone_segment(2220.0 * pm, 0.065, sr),
        np.zeros(int(sr * 0.045), dtype=np.float32),
        # Agent B ack
        _tone_segment(2640.0 * pm, 0.050, sr),
        _tone_segment(3520.0 * pm, 0.060, sr),
        np.zeros(int(sr * 0.035), dtype=np.float32),
        # Carrier lock trill
        _tone_segment(2100.0 * pm, 0.024, sr),
        _tone_segment(3150.0 * pm, 0.024, sr),
        _tone_segment(2625.0 * pm, 0.024, sr),
        _tone_segment(3675.0 * pm, 0.028, sr),
        np.zeros(int(sr * 0.032), dtype=np.float32),
    ]
    return np.concatenate(parts).astype(np.float32)


def encode_gibberlink_samples(
    text: str,
    sample_rate: int = SAMPLE_RATE,
    protocol_id: int = 1,
    handshake: bool = True,
    pitch_mult: float = 1.0,
    speed_mult: float = 1.0,
    external_root: Optional[Path] = None,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Encode ``text`` into audible GibberLink FSK samples (ggwave pkg, ggwave-to-file CLI, or MFSK-16)."""
    clean = (text or "").strip()
    if not clean:
        return np.zeros(0, dtype=np.float32), {
            "protocol": "mfsk16",
            "protocol_id": int(protocol_id),
            "handshake": bool(handshake),
            "byte_count": 0,
            "sample_rate": sample_rate,
        }
    raw = clean.encode("utf-8")[:96]
    proto_id = max(0, min(11, int(protocol_id)))
    pm = _clamp_mult(pitch_mult, 0.5, 2.0)
    sm = _clamp_mult(speed_mult, 0.5, 2.0)
    out_sr = int(sample_rate)

    body_samples: Optional[np.ndarray] = None
    backend_name = "mfsk16"

    # 1. Try Python ggwave binding if installed
    try:
        import ggwave  # type: ignore

        waveform = ggwave.encode(raw.decode("utf-8", errors="ignore"), protocolId=proto_id, volume=50)
        arr = np.frombuffer(waveform, dtype=np.float32).copy()
        if arr.size > 0:
            if out_sr != 48000:
                new_len = max(16, int(round(arr.size * (float(out_sr) / 48000.0))))
                arr = np.interp(
                    np.linspace(0.0, 1.0, num=new_len, dtype=np.float64),
                    np.linspace(0.0, 1.0, num=arr.size, dtype=np.float64),
                    arr,
                ).astype(np.float32)
            body_samples = _normalize_peak(arr, target=0.58)
            backend_name = "ggwave"
    except Exception:
        pass

    # 2. Try compiled ggwave-to-file CLI (NOTE: flags must be attached with no space!)
    if body_samples is None:
        gg_bin = find_ggwave_binary(external_root=external_root)
        if gg_bin is not None:
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    tmp_wav = Path(tmp) / "gg.wav"
                    subprocess.run(
                        [
                            str(gg_bin),
                            f"-f{tmp_wav}",
                            f"-p{proto_id}",
                            "-v50",
                            f"-s{out_sr}",
                        ],
                        input=raw,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=6,
                        check=False,
                    )
                    arr = _read_wav_mono_f32(tmp_wav, target_sr=out_sr)
                    if arr is not None and arr.size > 200:
                        body_samples = _normalize_peak(arr, target=0.58)
                        backend_name = "ggwave_cli"
            except Exception:
                body_samples = None

    # 3. Pure-NumPy MFSK-16 fallback
    if body_samples is None:
        sym_s = 0.022 / sm
        segments: List[np.ndarray] = [
            _tone_segment(1875.0 * pm, 0.038 / sm, out_sr),
            _tone_segment(2625.0 * pm, 0.038 / sm, out_sr),
            _tone_segment(3750.0 * pm, 0.044 / sm, out_sr),
        ]
        payload = raw + bytes([_crc8(raw)])
        for byte_val in payload:
            hi = (byte_val >> 4) & 0x0F
            lo = byte_val & 0x0F
            segments.append(_tone_segment((1875.0 + hi * 281.25) * pm, sym_s, out_sr))
            segments.append(_tone_segment((1875.0 + lo * 281.25) * pm, sym_s, out_sr))
        segments.append(_tone_segment(3000.0 * pm, 0.036 / sm, out_sr))
        segments.append(_tone_segment(1950.0 * pm, 0.042 / sm, out_sr))
        body_samples = _normalize_peak(np.concatenate(segments), target=0.56)
    else:
        combined_ratio = pm * sm
        if abs(combined_ratio - 1.0) > 1e-3:
            body_samples = _pitch_shift_resample(body_samples, combined_ratio)

    if handshake:
        hs = _synth_gibberlink_handshake(sr=out_sr, pitch_mult=pm)
        if abs(sm - 1.0) > 1e-3:
            hs = _pitch_shift_resample(hs, sm)
        buf = np.concatenate([hs, body_samples])
    else:
        buf = body_samples

    buf = _normalize_peak(buf, target=0.58)
    return buf, {
        "protocol": backend_name,
        "protocol_id": proto_id,
        "handshake": bool(handshake),
        "byte_count": len(raw),
        "sample_rate": out_sr,
    }


def render_gibberlink_sentence_wav(
    text: str,
    out_path: Path,
    sample_rate: int = SAMPLE_RATE,
    protocol_id: int = 1,
    handshake: bool = True,
    pitch_mult: float = 1.0,
    speed_mult: float = 1.0,
    external_root: Optional[Path] = None,
) -> Optional[Tuple[Path, float, Dict[str, Any]]]:
    """Encode text as an audible GibberLink FSK WAV frame."""
    samples, meta = encode_gibberlink_samples(
        text,
        sample_rate=sample_rate,
        protocol_id=protocol_id,
        handshake=handshake,
        pitch_mult=pitch_mult,
        speed_mult=speed_mult,
        external_root=external_root,
    )
    if samples.size == 0:
        return None
    sr = int(meta.get("sample_rate") or sample_rate)
    written = _write_wav_mono_16bit(samples, Path(out_path), sample_rate=sr)
    return written, round(samples.size / float(sr), 3), meta


# ---------------------------------------------------------------------------
# Engine 3: Bytebeat Synth (Safe Python AST + Dollchan JS via sandboxed Node)
# ---------------------------------------------------------------------------

BYTEBEAT_PRESETS: Dict[str, Dict[str, Any]] = {
    "42_melody": {
        "label": "42 Melody (Classic)",
        "formula": "t * ((t >> 12 | t >> 8) & 63 & t >> 4)",
        "rate": 8000,
    },
    "sierpinski": {
        "label": "Sierpinski Harmony",
        "formula": "t & (t >> 8)",
        "rate": 8000,
    },
    "viznut_arp": {
        "label": "Viznut Bit Arpeggio",
        "formula": "(t * (42 & (t >> 10))) | (t >> 4)",
        "rate": 8000,
    },
    "glitch_radio": {
        "label": "Glitch Radio Pulse",
        "formula": "((t * ((t >> 9 | t >> 13) & 25 & t >> 6)) ^ (c * 3))",
        "rate": 8000,
    },
    "soft_chime": {
        "label": "Soft Binary Chime",
        "formula": "((t >> 6) | (t >> 8)) * ((c & 7) + 1) & 127",
        "rate": 8000,
    },
    "breakbeat": {
        "label": "Bitshift Breakbeat",
        "formula": "((t * (t >> 8 | t >> 9) & 46 & t >> 8)) ^ ((t & t >> 13) | (t >> 6))",
        "rate": 8000,
    },
}

_ALLOWED_AST_NODES = (
    ast.Expression,
    ast.Constant,
    ast.Name,
    ast.Load,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.IfExp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.FloorDiv,
    ast.Div,
    ast.Mod,
    ast.LShift,
    ast.RShift,
    ast.BitAnd,
    ast.BitOr,
    ast.BitXor,
    ast.Invert,
    ast.UAdd,
    ast.USub,
    ast.And,
    ast.Or,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
)


def discover_bytebeat_files(
    app_id: Optional[str] = None,
    rooms_dir: Optional[Path] = None,
    external_root: Optional[Path] = None,
    assets_voices_dir: Optional[Path] = None,
) -> Dict[str, Path]:
    """Recursively discover ``.txt`` / ``.js`` bytebeat formula files."""
    r_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    ext_root = resolve_external_audio_root(external_root)
    av_dir = Path(assets_voices_dir) if assets_voices_dir is not None else DEFAULT_ASSETS_VOICES_DIR

    files: Dict[str, Path] = {}
    seen_rel = set()

    def _scan(root: Path, prefix: str = "") -> None:
        if not root.is_dir():
            return
        for entry in sorted(root.rglob("*"), key=lambda p: str(p).lower()):
            if not entry.is_file() or entry.suffix.lower() not in (".txt", ".js"):
                continue
            rel = entry.relative_to(root)
            rel_key = f"{prefix}{rel.with_suffix('').as_posix()}"
            if rel_key in seen_rel:
                continue
            seen_rel.add(rel_key)
            files[f"file:{rel_key}"] = entry

    if app_id:
        clean = sanitize_room_id(app_id)
        _scan(r_dir / clean / "sounds" / "bytebeat", prefix=f"room:{clean}/")
    _scan(av_dir / "bytebeat")
    _scan(ext_root / "bytebeat")
    return files


def validate_bytebeat_formula(expr: str) -> ast.Expression:
    """Validate a bytebeat expression against a strict math/bitwise AST allowlist."""
    src = (expr or "").strip()
    if not src:
        raise ValueError("Bytebeat formula cannot be empty.")
    if len(src) > 240:
        raise ValueError("Bytebeat formula is too long (max 240 chars).")
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid syntax in bytebeat formula: {exc}") from exc

    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_AST_NODES):
            raise ValueError(f"Disallowed expression node in bytebeat formula: {type(node).__name__}")
        if isinstance(node, ast.Constant):
            if not isinstance(node.value, (int, float)) or isinstance(node.value, bool):
                raise ValueError("Only numeric constants are allowed in bytebeat formulas.")
        if isinstance(node, ast.Name) and node.id not in ("t", "c"):
            raise ValueError(f"Unknown variable '{node.id}' (only 't' and 'c' are allowed).")
    return tree


def _eval_bb_node(node: ast.AST, t_arr: np.ndarray, c_arr: np.ndarray) -> np.ndarray:
    if isinstance(node, ast.Expression):
        return _eval_bb_node(node.body, t_arr, c_arr)
    if isinstance(node, ast.Constant):
        return np.full(t_arr.shape, int(node.value), dtype=np.int64)
    if isinstance(node, ast.Name):
        return t_arr if node.id == "t" else c_arr
    if isinstance(node, ast.UnaryOp):
        val = _eval_bb_node(node.operand, t_arr, c_arr)
        if isinstance(node.op, ast.Invert):
            return ~val
        if isinstance(node.op, ast.USub):
            return -val
        if isinstance(node.op, ast.UAdd):
            return val
    if isinstance(node, ast.BinOp):
        lhs = _eval_bb_node(node.left, t_arr, c_arr)
        rhs = _eval_bb_node(node.right, t_arr, c_arr)
        with np.errstate(all="ignore"):
            if isinstance(node.op, ast.Add):
                return lhs + rhs
            if isinstance(node.op, ast.Sub):
                return lhs - rhs
            if isinstance(node.op, ast.Mult):
                return lhs * rhs
            if isinstance(node.op, (ast.FloorDiv, ast.Div)):
                safe_r = np.where(rhs == 0, 1, rhs)
                return np.where(rhs == 0, 0, lhs // safe_r)
            if isinstance(node.op, ast.Mod):
                safe_r = np.where(rhs == 0, 1, rhs)
                return np.where(rhs == 0, 0, lhs % safe_r)
            if isinstance(node.op, ast.LShift):
                return lhs << np.clip(rhs, 0, 31)
            if isinstance(node.op, ast.RShift):
                return lhs >> np.clip(rhs, 0, 31)
            if isinstance(node.op, ast.BitAnd):
                return lhs & rhs
            if isinstance(node.op, ast.BitOr):
                return lhs | rhs
            if isinstance(node.op, ast.BitXor):
                return lhs ^ rhs
    if isinstance(node, ast.Compare):
        lhs = _eval_bb_node(node.left, t_arr, c_arr)
        res = np.ones(t_arr.shape, dtype=bool)
        for op, comp in zip(node.ops, node.comparators):
            rhs = _eval_bb_node(comp, t_arr, c_arr)
            if isinstance(op, ast.Eq):
                res &= lhs == rhs
            elif isinstance(op, ast.NotEq):
                res &= lhs != rhs
            elif isinstance(op, ast.Lt):
                res &= lhs < rhs
            elif isinstance(op, ast.LtE):
                res &= lhs <= rhs
            elif isinstance(op, ast.Gt):
                res &= lhs > rhs
            elif isinstance(op, ast.GtE):
                res &= lhs >= rhs
            lhs = rhs
        return res.astype(np.int64)
    if isinstance(node, ast.BoolOp):
        vals = [_eval_bb_node(v, t_arr, c_arr) != 0 for v in node.values]
        acc = vals[0]
        for v in vals[1:]:
            acc = (acc & v) if isinstance(node.op, ast.And) else (acc | v)
        return acc.astype(np.int64)
    if isinstance(node, ast.IfExp):
        cond = _eval_bb_node(node.test, t_arr, c_arr) != 0
        body = _eval_bb_node(node.body, t_arr, c_arr)
        orelse = _eval_bb_node(node.orelse, t_arr, c_arr)
        return np.where(cond, body, orelse)
    raise ValueError(f"Unsupported AST node: {type(node).__name__}")


def eval_bytebeat_array(expr: str, t_arr: np.ndarray, char_seed: int = 0) -> np.ndarray:
    """Evaluate a validated bytebeat expression safely over integer ``t_arr``."""
    tree = validate_bytebeat_formula(expr)
    t_i64 = np.asarray(t_arr, dtype=np.int64)
    c_i64 = np.full(t_i64.shape, int(char_seed), dtype=np.int64)
    raw = _eval_bb_node(tree, t_i64, c_i64)
    byte_vals = np.bitwise_and(raw, 0xFF).astype(np.float32)
    return (byte_vals - 128.0) / 128.0


_NODE_BYTEBEAT_RUNNER = r"""
const fs = require('fs');
const vm = require('vm');
const req = JSON.parse(fs.readFileSync(0, 'utf8'));
const code = String(req.code || '').trim();
const bursts = Array.isArray(req.bursts) ? req.bursts : [];
const rate = Math.max(1000, Number(req.rate) || 8000);

const sandbox = Object.create(null);
const mathNames = [
  'sin','cos','tan','asin','acos','atan','atan2','sqrt','cbrt',
  'pow','exp','log','abs','min','max','round','floor','ceil','sign','random',
  'PI','E','LN2','SQRT2','SQRT1_2','LN10','LOG2E','LOG10E','hypot','trunc','imul'
];
for (const k of mathNames) sandbox[k] = Math[k];
sandbox.Math = Math;
sandbox.int = Math.floor;
sandbox.parseInt = parseInt;
sandbox.parseFloat = parseFloat;
sandbox.isNaN = isNaN;
sandbox.isFinite = isFinite;
sandbox.Array = Array;
sandbox.String = String;
sandbox.Number = Number;
sandbox.Float32Array = Float32Array;
sandbox.Int32Array = Int32Array;
sandbox.Uint8Array = Uint8Array;
sandbox.Object = Object;
sandbox.Date = undefined;
sandbox.process = undefined;
sandbox.require = undefined;
sandbox.module = undefined;
sandbox.global = undefined;
sandbox.globalThis = sandbox;
sandbox.this = sandbox;

const ctx = vm.createContext(sandbox);
const isFuncbeat = /^\s*return\b/.test(code);
const exprCode = code.replace(/;\s*$/, '');
const wrapped = isFuncbeat
  ? `(function(){ ${code} })()`
  : `function(t, c){ return (${exprCode}); }`;
const fn = vm.runInContext(`(${wrapped})`, ctx, { timeout: 2500 });
if (typeof fn !== 'function') {
  throw new Error('Bytebeat code did not evaluate to a function');
}

const outChunks = [];
const allRaw = [];
for (const [tStart, len, seed] of bursts) {
  const n = Math.max(1, Math.min(160000, Number(len) || 0));
  const vals = new Float32Array(n);
  const errs = new Uint8Array(n);
  let hasFrac = false;
  let maxAbs = 0;
  for (let i = 0; i < n; i++) {
    const tVal = isFuncbeat ? (tStart + i) / rate : (tStart + i);
    let r = 0;
    try {
      r = fn.call(sandbox, tVal, seed || 0);
    } catch (_e) {
      r = 0;
      errs[i] = 1;
    }
    if (Array.isArray(r) || ArrayBuffer.isView(r)) {
      const l = Number(r[0]) || 0;
      const rr = Number(r[1] !== undefined ? r[1] : l) || 0;
      r = (l + rr) * 0.5;
    } else {
      r = Number(r) || 0;
    }
    if (!Number.isFinite(r)) r = 0;
    vals[i] = r;
    const ar = Math.abs(r);
    if (ar > maxAbs) maxAbs = ar;
    if (ar > 0 && ar < 2.5 && Math.abs(r - Math.round(r)) > 1e-4) hasFrac = true;
  }
  allRaw.push({ vals, errs, hasFrac, maxAbs });
}
for (const item of allRaw) {
  const buf = new Float32Array(item.vals.length);
  const floatMode = isFuncbeat || (item.hasFrac && item.maxAbs <= 2.5);
  for (let i = 0; i < item.vals.length; i++) {
    if (item.errs[i]) {
      buf[i] = 0;
      continue;
    }
    const v = item.vals[i];
    if (floatMode) {
      buf[i] = Math.max(-1, Math.min(1, v));
    } else {
      buf[i] = (((v | 0) & 255) - 128) / 128.0;
    }
  }
  outChunks.push(Buffer.from(buf.buffer).toString('base64'));
}
process.stdout.write(JSON.stringify({ ok: true, chunks: outChunks }));
"""


def eval_js_bytebeat_chunks(
    code: str,
    burst_specs: List[Tuple[int, int, int]],
    bb_rate: int = 8000,
    timeout: float = 4.0,
) -> Optional[List[np.ndarray]]:
    """Run Dollchan JS bytebeat/floatbeat/funcbeat inside an isolated Node ``vm`` context."""
    node = shutil.which("node")
    if not node or not (code or "").strip() or not burst_specs:
        return None
    payload = json.dumps({"code": code, "bursts": burst_specs, "rate": int(bb_rate)})
    try:
        res = subprocess.run(
            [node, "-e", _NODE_BYTEBEAT_RUNNER],
            input=payload,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return None
        data = json.loads(res.stdout)
        if not data.get("ok"):
            return None
        chunks: List[np.ndarray] = []
        for b64 in data.get("chunks") or []:
            raw = base64.b64decode(b64)
            chunks.append(np.frombuffer(raw, dtype="<f4").copy())
        return chunks if len(chunks) == len(burst_specs) else None
    except Exception:
        return None


def render_bytebeat_sentence_wav(
    text: str,
    out_path: Path,
    preset: str = "42_melody",
    custom_formula: str = "",
    bb_rate: int = 0,
    pitch_mult: float = 1.0,
    speed_mult: float = 1.0,
    bytebeat_file: Optional[Path] = None,
    chopped: bool = False,
    sample_rate: int = SAMPLE_RATE,
) -> Optional[Tuple[Path, float]]:
    """Render bytebeat audio as either smooth continuous flow or chopped syllable bursts."""
    clean = (text or "").strip()
    if not clean:
        return None

    p_mult = _clamp_mult(pitch_mult, 0.45, 2.2)
    s_mult = _clamp_mult(speed_mult, 0.4, 2.5)
    inv_spd = 1.0 / s_mult

    use_js_file: Optional[Path] = Path(bytebeat_file) if bytebeat_file is not None else None
    if use_js_file is None and str(preset or "").startswith("file:"):
        discovered = discover_bytebeat_files()
        use_js_file = discovered.get(str(preset))

    preset_info = BYTEBEAT_PRESETS.get(preset) or BYTEBEAT_PRESETS["42_melody"]
    eff_rate = int(bb_rate) if int(bb_rate or 0) > 0 else int(preset_info.get("rate", 8000))
    eff_rate = max(1000, min(48000, eff_rate))

    custom = (custom_formula or "").strip()
    if not chopped:
        dur_s = max(0.75, min(2.8, (len(clean) * 0.055) / s_mult))
        t_start = (sum(ord(ch) * (i + 1) for i, ch in enumerate(clean[:32])) % 32) * 2048
        burst_len = max(128, min(160000, int(round(eff_rate * dur_s))))
        seed = ord(clean[0].lower())
        events: List[Tuple[str, int, int, int]] = [("burst", t_start, burst_len, seed)]
    else:
        events = []
        cursor_t = 0
        for idx, ch in enumerate(clean[:80]):
            if ch.isalnum():
                if idx % 2 != 0:
                    continue
                seed = ord(ch.lower())
                burst_len = max(64, int(round(eff_rate * 0.068 * inv_spd)))
                t_offset = cursor_t + (seed % 16) * 256
                events.append(("burst", t_offset, burst_len, seed))
                cursor_t += burst_len
            elif ch == " ":
                events.append(("gap", int(sample_rate * 0.048 * inv_spd), 0, 0))
            elif ch in (",", ";", ":"):
                events.append(("gap", int(sample_rate * 0.095 * inv_spd), 0, 0))
            elif ch in (".", "!", "?", "\n"):
                events.append(("gap", int(sample_rate * 0.16 * inv_spd), 0, 0))

    burst_specs = [(t_off, b_len, seed) for kind, t_off, b_len, seed in events if kind == "burst"]
    if not burst_specs:
        return None

    raw_bursts: Optional[List[np.ndarray]] = None
    if not custom and use_js_file is not None and use_js_file.is_file():
        code = use_js_file.read_text(encoding="utf-8", errors="ignore")
        raw_bursts = eval_js_bytebeat_chunks(code, burst_specs, bb_rate=eff_rate)
        if raw_bursts is None:
            try:
                validate_bytebeat_formula(code)
                raw_bursts = [
                    eval_bytebeat_array(code, np.arange(t_off, t_off + b_len, dtype=np.int64), char_seed=seed)
                    for t_off, b_len, seed in burst_specs
                ]
            except ValueError:
                return None
    else:
        expr = custom or preset_info["formula"]
        validate_bytebeat_formula(expr)
        raw_bursts = [
            eval_bytebeat_array(expr, np.arange(t_off, t_off + b_len, dtype=np.int64), char_seed=seed)
            for t_off, b_len, seed in burst_specs
        ]

    if not chopped:
        seg_bb = raw_bursts[0]
        eff_src_rate = max(1000.0, eff_rate * p_mult)
        up_len = max(64, int(round(seg_bb.size * (float(sample_rate) / eff_src_rate))))
        buf = np.interp(
            np.linspace(0.0, 1.0, num=up_len, dtype=np.float64),
            np.linspace(0.0, 1.0, num=max(1, seg_bb.size), dtype=np.float64),
            seg_bb if seg_bb.size else np.zeros(1, dtype=np.float32),
        ).astype(np.float32)
        fade_in_n = min(buf.size // 4, max(8, int(round(sample_rate * 0.025))))
        fade_out_n = min(buf.size // 3, max(16, int(round(sample_rate * 0.080))))
        if fade_in_n > 0:
            buf[:fade_in_n] *= np.linspace(0.0, 1.0, fade_in_n, dtype=np.float32)
        if fade_out_n > 0:
            buf[-fade_out_n:] *= np.linspace(1.0, 0.0, fade_out_n, dtype=np.float32)
        buf = _normalize_peak(buf, target=0.48)
        written = _write_wav_mono_16bit(buf, Path(out_path), sample_rate=sample_rate)
        return written, round(buf.size / float(sample_rate), 3)

    chunks: List[np.ndarray] = []
    b_idx = 0
    for kind, val, b_len, _seed in events:
        if kind == "gap":
            chunks.append(np.zeros(max(8, val), dtype=np.float32))
            continue
        seg_bb = raw_bursts[b_idx]
        b_idx += 1
        eff_src_rate = max(1000.0, eff_rate * p_mult)
        up_len = max(16, int(round(seg_bb.size * (float(sample_rate) / eff_src_rate))))
        seg = np.interp(
            np.linspace(0.0, 1.0, num=up_len, dtype=np.float64),
            np.linspace(0.0, 1.0, num=max(1, seg_bb.size), dtype=np.float64),
            seg_bb if seg_bb.size else np.zeros(1, dtype=np.float32),
        ).astype(np.float32)
        chunks.append(_fade_edges(seg, fade_ms=5.0, sr=sample_rate))
        chunks.append(np.zeros(max(8, int(sample_rate * 0.014 * inv_spd)), dtype=np.float32))

    if not chunks:
        return None
    buf = _normalize_peak(np.concatenate(chunks), target=0.48)
    written = _write_wav_mono_16bit(buf, Path(out_path), sample_rate=sample_rate)
    return written, round(buf.size / float(sample_rate), 3)


# ---------------------------------------------------------------------------
# Engine 4: Tracker Module (.mod/.xm/.s3m/.it/.stm/.mo3) Sample Extractor & Blip Engine
# ---------------------------------------------------------------------------

_MOD_CHANNEL_MAP: Dict[bytes, int] = {
    b"M.K.": 4,
    b"M!K!": 4,
    b"FLT4": 4,
    b"4CHN": 4,
    b"2CHN": 2,
    b"6CHN": 6,
    b"8CHN": 8,
    b"CD81": 8,
    b"OCTA": 8,
    b"FLT8": 8,
}


def discover_tracker_modules(
    app_id: Optional[str] = None,
    rooms_dir: Optional[Path] = None,
    external_root: Optional[Path] = None,
    assets_voices_dir: Optional[Path] = None,
) -> List[Path]:
    """Recursively scan room, assets/voices/amiga, and external folders for tracker modules."""
    r_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    ext_root = resolve_external_audio_root(external_root)
    av_dir = Path(assets_voices_dir) if assets_voices_dir is not None else DEFAULT_ASSETS_VOICES_DIR

    search_roots: List[Path] = []
    if app_id:
        clean = sanitize_room_id(app_id)
        search_roots.append(r_dir / clean / "sounds" / "mods")
        search_roots.append(r_dir / clean / "sounds")
    search_roots.extend([av_dir / "amiga", ext_root / "mods", ext_root / "tracker"])

    found: List[Path] = []
    seen_real = set()
    seen_rel = set()
    for root in search_roots:
        if not root.is_dir():
            continue
        for entry in sorted(root.rglob("*"), key=lambda p: (p.parent.name.lower(), p.name.lower())):
            if not entry.is_file() or entry.suffix.lower() not in TRACKER_EXTENSIONS:
                continue
            real = str(entry.resolve())
            rel_key = entry.relative_to(root).as_posix().lower()
            if real in seen_real or rel_key in seen_rel:
                continue
            seen_real.add(real)
            seen_rel.add(rel_key)
            found.append(entry)
    found.sort(key=lambda p: (p.parent.name.lower(), p.name.lower()))
    return found


def extract_mod_samples(path: Path) -> List[Dict[str, Any]]:
    """Extract signed 8-bit PCM instrument samples from a ProTracker 31-sample ``.mod``."""
    data = Path(path).read_bytes()
    if len(data) < 1084:
        return []
    sig = data[1080:1084]
    channels = _MOD_CHANNEL_MAP.get(sig)
    if channels is None:
        if sig.endswith(b"CHN") and sig[:1].isdigit():
            channels = max(1, int(chr(sig[0])))
        elif sig.startswith(b"TDZ") and sig[3:4].isdigit():
            channels = max(1, int(chr(sig[3])))
        else:
            return []

    headers: List[Tuple[int, str, int]] = []
    for i in range(31):
        off = 20 + i * 30
        name = data[off : off + 22].split(b"\x00", 1)[0].decode("latin-1", errors="ignore").strip()
        length_words = struct.unpack(">H", data[off + 22 : off + 24])[0]
        length_bytes = length_words * 2
        headers.append((i, name or f"Sample {i + 1}", length_bytes))

    song_len = min(128, max(1, data[950]))
    orders = data[952 : 952 + song_len]
    num_patterns = (max(orders) + 1) if orders else 1
    pcm_offset = 1084 + num_patterns * channels * 256
    if pcm_offset >= len(data):
        return []

    out: List[Dict[str, Any]] = []
    pos = pcm_offset
    for idx, name, length_bytes in headers:
        if length_bytes <= 0:
            continue
        end = min(len(data), pos + length_bytes)
        chunk = data[pos:end]
        pos += length_bytes
        if len(chunk) < 32:
            continue
        arr = np.frombuffer(chunk, dtype=np.int8).astype(np.float32) / 128.0
        out.append({"index": idx, "name": name, "samples_f32": arr, "sample_rate": 8363})
    return out


def extract_s3m_samples(path: Path) -> List[Dict[str, Any]]:
    """Extract PCM instrument samples from a ScreamTracker 3 ``.s3m`` module."""
    data = Path(path).read_bytes()
    if len(data) < 96 or data[44:48] != b"SCRM":
        return []
    ord_num, ins_num = struct.unpack("<HH", data[32:36])
    ptr_table_off = 96 + ord_num
    out: List[Dict[str, Any]] = []

    for idx in range(ins_num):
        p_off = ptr_table_off + idx * 2
        if p_off + 2 > len(data):
            break
        ins_off = struct.unpack("<H", data[p_off : p_off + 2])[0] * 16
        if ins_off + 80 > len(data):
            continue
        if data[ins_off] != 1:
            continue
        memseg_hi = data[ins_off + 13]
        memseg_lo = struct.unpack("<H", data[ins_off + 14 : ins_off + 16])[0]
        data_off = ((memseg_hi << 16) | memseg_lo) * 16
        length = struct.unpack("<I", data[ins_off + 16 : ins_off + 20])[0]
        flags = data[ins_off + 31]
        c2spd = struct.unpack("<I", data[ins_off + 32 : ins_off + 36])[0] or 8363
        name = data[ins_off + 48 : ins_off + 76].split(b"\x00", 1)[0].decode("latin-1", errors="ignore").strip()
        is_stereo = bool(flags & 2)
        is_16bit = bool(flags & 4)
        byte_len = length * (2 if is_16bit else 1) * (2 if is_stereo else 1)
        if length < 16 or data_off + byte_len > len(data):
            continue
        raw = data[data_off : data_off + byte_len]
        if is_16bit:
            arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        else:
            arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        if is_stereo and arr.size >= 2:
            arr = arr[: (arr.size // 2) * 2].reshape(-1, 2).mean(axis=1)
        out.append({"index": idx, "name": name or f"S3M Sample {idx + 1}", "samples_f32": arr, "sample_rate": int(c2spd)})
    return out


def extract_xm_samples(path: Path) -> List[Dict[str, Any]]:
    """Extract delta-decoded PCM instrument samples from a FastTracker II ``.xm`` module."""
    data = Path(path).read_bytes()
    if len(data) < 80 or not data.startswith(b"Extended Module:"):
        return []
    header_size = struct.unpack("<I", data[60:64])[0]
    num_patterns = struct.unpack("<H", data[70:72])[0]
    num_instruments = struct.unpack("<H", data[72:74])[0]
    pos = 60 + header_size

    for _ in range(num_patterns):
        if pos + 9 > len(data):
            return []
        pat_hdr_len = struct.unpack("<I", data[pos : pos + 4])[0]
        packed_size = struct.unpack("<H", data[pos + 7 : pos + 9])[0]
        pos += pat_hdr_len + packed_size

    out: List[Dict[str, Any]] = []
    for ins_idx in range(num_instruments):
        if pos + 29 > len(data):
            break
        ins_hdr_size = struct.unpack("<I", data[pos : pos + 4])[0]
        ins_name = data[pos + 4 : pos + 26].split(b"\x00", 1)[0].decode("latin-1", errors="ignore").strip()
        num_samples = struct.unpack("<H", data[pos + 27 : pos + 29])[0]
        if num_samples == 0 or ins_hdr_size < 33:
            pos += max(4, ins_hdr_size)
            continue
        sample_hdr_size = struct.unpack("<I", data[pos + 29 : pos + 33])[0]
        pos += ins_hdr_size

        sample_meta: List[Tuple[int, int, str]] = []
        for _s_idx in range(num_samples):
            if pos + 40 > len(data):
                break
            length = struct.unpack("<I", data[pos : pos + 4])[0]
            flags = data[pos + 14]
            s_name = data[pos + 18 : pos + 40].split(b"\x00", 1)[0].decode("latin-1", errors="ignore").strip()
            sample_meta.append((length, flags, s_name or ins_name or f"XM Sample {ins_idx + 1}"))
            pos += max(40, sample_hdr_size)

        for s_length, flags, s_name in sample_meta:
            if pos + s_length > len(data) or s_length <= 0:
                pos += max(0, s_length)
                continue
            raw = data[pos : pos + s_length]
            pos += s_length
            if s_length < 32:
                continue
            is_16bit = bool(flags & 0x10)
            if is_16bit:
                deltas = np.frombuffer(raw[: (len(raw) // 2) * 2], dtype="<i2").astype(np.int32)
                pcm = np.cumsum(deltas) & 0xFFFF
                pcm = np.where(pcm & 0x8000, pcm - 0x10000, pcm)
                arr = pcm.astype(np.float32) / 32768.0
            else:
                deltas = np.frombuffer(raw, dtype=np.int8).astype(np.int32)
                pcm = np.cumsum(deltas) & 0xFF
                pcm = np.where(pcm & 0x80, pcm - 0x100, pcm)
                arr = pcm.astype(np.float32) / 128.0
            out.append({"index": len(out), "name": s_name, "samples_f32": arr, "sample_rate": 8363})
    return out


def extract_tracker_samples(path: Path) -> List[Dict[str, Any]]:
    """Extract instrument samples from ``.mod/.s3m/.xm`` (or ``.it/.stm/.mo3`` via ``openmpt123``)."""
    p = Path(path)
    if not p.is_file():
        return []
    ext = p.suffix.lower()
    samples: List[Dict[str, Any]] = []
    try:
        if ext == ".mod":
            samples = extract_mod_samples(p)
        elif ext == ".s3m":
            samples = extract_s3m_samples(p)
        elif ext == ".xm":
            samples = extract_xm_samples(p)
    except Exception:
        samples = []

    if samples:
        return samples

    omp = shutil.which("openmpt123")
    if not omp:
        return []
    try:
        with tempfile.TemporaryDirectory() as tmp:
            wav_out = Path(tmp) / "render.wav"
            subprocess.run(
                [omp, "--render", "--end-time", "3", "--output", str(wav_out), str(p)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
                check=False,
            )
            arr = _read_wav_mono_f32(wav_out, target_sr=SAMPLE_RATE)
            if arr is not None and arr.size > 2000:
                slice_len = min(arr.size, int(SAMPLE_RATE * 0.25))
                return [
                    {
                        "index": 0,
                        "name": f"{p.stem} (rendered)",
                        "samples_f32": arr[:slice_len],
                        "sample_rate": SAMPLE_RATE,
                    }
                ]
    except Exception:
        return []
    return []


def list_tracker_sample_names(mod_path: Path) -> List[Tuple[int, str]]:
    """Return ``[(sample_index, instrument_name), ...]`` for UI pickers."""
    if not mod_path or str(mod_path) == TRACKER_FALLBACK_PRESET_ID:
        return []
    return [(int(s["index"]), str(s["name"])) for s in extract_tracker_samples(Path(mod_path))]


def _choose_melodic_sample(samples: List[Dict[str, Any]], sample_index: int = -1) -> Optional[Dict[str, Any]]:
    if not samples:
        return None
    if sample_index >= 0:
        for s in samples:
            if int(s["index"]) == int(sample_index):
                return s
        return samples[int(sample_index) % len(samples)]
    best = None
    best_score = -1.0
    for s in samples:
        arr = s["samples_f32"]
        if arr.size < 64:
            continue
        rms = float(np.sqrt(np.mean(arr * arr)))
        if rms < 0.02:
            continue
        score = rms * min(arr.size, 16000)
        if score > best_score:
            best_score = score
            best = s
    return best or samples[0]


def _synth_amiga_fallback(ratio: float, sr: int = SAMPLE_RATE, dur_s: float = 0.095) -> np.ndarray:
    """Authentic 8-bit Amiga Paula-style pulse/triangle fallback when no MOD is selected."""
    n = max(64, int(round(sr * dur_s)))
    t = np.arange(n, dtype=np.float32) / float(sr)
    freq = 261.63 * ratio
    saw = 2.0 * ((t * freq) % 1.0) - 1.0
    tri = 2.0 * np.abs(2.0 * ((t * freq * 0.5) % 1.0) - 1.0) - 1.0
    sig = 0.55 * saw + 0.45 * tri
    sig = np.round(sig * 32.0) / 32.0
    env = np.exp(-t * 14.0).astype(np.float32)
    return _fade_edges((sig * env).astype(np.float32), fade_ms=3.0, sr=sr)


def render_tracker_sentence_wav(
    text: str,
    out_path: Path,
    mod_path: Optional[Path] = None,
    sample_index: int = -1,
    pitch_mult: float = 1.0,
    speed_mult: float = 1.0,
    sample_rate: int = SAMPLE_RATE,
) -> Optional[Tuple[Path, float, str]]:
    """Render melodic syllable blips from a tracker module sample (or explicit Amiga Paula fallback)."""
    clean = (text or "").strip()
    if not clean:
        return None

    p_mult = _clamp_mult(pitch_mult, 0.45, 2.2)
    s_mult = _clamp_mult(speed_mult, 0.4, 2.5)
    inv_spd = 1.0 / s_mult

    use_fallback = mod_path is None or str(mod_path) == TRACKER_FALLBACK_PRESET_ID
    chosen: Optional[Dict[str, Any]] = None
    source_label = "amiga_fallback"
    if not use_fallback and Path(mod_path).is_file():
        samples = extract_tracker_samples(Path(mod_path))
        chosen = _choose_melodic_sample(samples, sample_index=sample_index)
        if chosen is not None:
            source_label = f"{Path(mod_path).name}:{chosen['name']}"

    base_seg: Optional[np.ndarray] = None
    if chosen is not None:
        raw = np.asarray(chosen["samples_f32"], dtype=np.float32)
        src_sr = max(4000, int(chosen.get("sample_rate") or 8363))
        if src_sr != sample_rate and raw.size > 1:
            new_len = max(16, int(round(raw.size * (float(sample_rate) / float(src_sr)))))
            raw = np.interp(
                np.linspace(0.0, 1.0, num=new_len, dtype=np.float64),
                np.linspace(0.0, 1.0, num=raw.size, dtype=np.float64),
                raw,
            ).astype(np.float32)
        max_len = max(64, int(round(sample_rate * 0.12 * inv_spd)))
        if raw.size > max_len:
            raw = raw[:max_len]
        base_seg = _fade_edges(raw, fade_ms=5.0, sr=sample_rate)

    pentatonic = (1.0, 1.122, 1.260, 1.498, 1.682)
    chunks: List[np.ndarray] = []
    for idx, ch in enumerate(clean[:80]):
        if ch.isalnum():
            if idx % 2 != 0:
                continue
            inf = _clause_inflection(clean, idx)
            ratio = pentatonic[ord(ch.lower()) % len(pentatonic)] * p_mult
            if inf == "question":
                ratio *= 1.18
            elif inf == "exclaim":
                ratio *= 1.09
            if base_seg is not None:
                seg = _pitch_shift_resample(base_seg, ratio)
            else:
                seg = _synth_amiga_fallback(ratio, sr=sample_rate, dur_s=max(0.04, 0.095 * inv_spd))
            chunks.append(_fade_edges(seg, fade_ms=4.0, sr=sample_rate))
            chunks.append(np.zeros(max(8, int(sample_rate * 0.014 * inv_spd)), dtype=np.float32))
        elif ch == " ":
            chunks.append(np.zeros(max(8, int(sample_rate * 0.048 * inv_spd)), dtype=np.float32))
        elif ch in (",", ";", ":"):
            chunks.append(np.zeros(max(8, int(sample_rate * 0.095 * inv_spd)), dtype=np.float32))
        elif ch in (".", "!", "?", "\n"):
            chunks.append(np.zeros(max(8, int(sample_rate * 0.16 * inv_spd)), dtype=np.float32))

    if not chunks:
        return None
    buf = _normalize_peak(np.concatenate(chunks), target=0.58)
    written = _write_wav_mono_16bit(buf, Path(out_path), sample_rate=sample_rate)
    return written, round(buf.size / float(sample_rate), 3), source_label


# ---------------------------------------------------------------------------
# Engine 4b: Selective-Channel Tracker Snippets via libopenmpt.so.0 (ctypes)
# ---------------------------------------------------------------------------

VOICE_OVERRIDE_MOODS = ("happy", "thinking", "alert", "sleepy")

_MOOD_OVERRIDE_KEYS = (
    "voice_mode",
    "bytebeat_preset",
    "bytebeat_chopped",
    "tracker_mod_file",
    "tracker_play_mode",
    "tracker_channels",
    "utau_bank",
    "gibberlink_handshake",
    "voice_pitch",
    "voice_speed",
)


def resolve_voice_for_mood(
    voice_mode: str,
    voice_opts: Optional[Dict[str, Any]],
    mood: str = "idle",
) -> Tuple[str, Dict[str, Any]]:
    """Apply optional per-mood overrides from ``voice_opts['mood_voice_map']`` cleanly."""
    mode = (voice_mode or "auto").strip().lower()
    opts = dict(voice_opts) if isinstance(voice_opts, dict) else {}
    m_key = (mood or "idle").strip().lower()
    mood_map = opts.get("mood_voice_map")
    if not isinstance(mood_map, dict) or m_key not in mood_map:
        return mode, opts
    ov = mood_map.get(m_key)
    if not isinstance(ov, dict):
        return mode, opts

    if ov.get("voice_mode"):
        mode = str(ov["voice_mode"]).strip().lower()
    for k in _MOOD_OVERRIDE_KEYS:
        if k == "voice_mode":
            continue
        val = ov.get(k)
        if val is None or val == "":
            continue
        if k in ("voice_pitch", "voice_speed"):
            try:
                fval = float(val)
                if fval <= 0.0:
                    continue
                opts[k] = fval
            except (TypeError, ValueError):
                continue
        else:
            opts[k] = val
    return mode, opts


def parse_channel_spec(spec: str, num_channels: int) -> List[int]:
    """Parse 1-based channel specs (``"1,2"``, ``"1-3"``, ``"all"``) to 0-based indices."""
    n_ch = max(0, int(num_channels))
    if n_ch == 0:
        return []
    raw = (spec or "").strip().lower()
    if raw in ("all", "*"):
        return list(range(n_ch))
    default_chs = [0, 1] if n_ch >= 2 else [0]
    if not raw or raw == "auto":
        return default_chs

    selected = set()
    for part in raw.split(","):
        tok = part.strip()
        if not tok:
            continue
        if "-" in tok:
            pieces = tok.split("-", 1)
            try:
                lo = int(pieces[0].strip())
                hi = int(pieces[1].strip())
            except ValueError:
                continue
            if lo > hi:
                lo, hi = hi, lo
            for ch1 in range(lo, hi + 1):
                if 1 <= ch1 <= n_ch:
                    selected.add(ch1 - 1)
        else:
            try:
                ch1 = int(tok)
                if 1 <= ch1 <= n_ch:
                    selected.add(ch1 - 1)
            except ValueError:
                continue
    return sorted(selected) if selected else default_chs


class _OpenMPTInteractive(ctypes.Structure):
    _fields_ = [
        ("set_current_speed", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int32)),
        ("set_current_tempo", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int32)),
        ("set_tempo_factor", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_double)),
        ("get_tempo_factor", ctypes.CFUNCTYPE(ctypes.c_double, ctypes.c_void_p)),
        ("set_pitch_factor", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_double)),
        ("get_pitch_factor", ctypes.CFUNCTYPE(ctypes.c_double, ctypes.c_void_p)),
        ("set_global_volume", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_double)),
        ("get_global_volume", ctypes.CFUNCTYPE(ctypes.c_double, ctypes.c_void_p)),
        ("set_channel_volume", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int32, ctypes.c_double)),
        ("get_channel_volume", ctypes.CFUNCTYPE(ctypes.c_double, ctypes.c_void_p, ctypes.c_int32)),
        ("set_channel_mute_status", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int32, ctypes.c_int)),
        ("get_channel_mute_status", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int32)),
        ("set_instrument_mute_status", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int32, ctypes.c_int)),
        ("get_instrument_mute_status", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int32)),
        ("play_note", ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32, ctypes.c_double, ctypes.c_double)),
        ("stop_note", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int32)),
    ]


_OPENMPT_LIB_CACHE: Optional[Any] = None
_OPENMPT_LOAD_TRIED = False


def _load_libopenmpt() -> Optional[Any]:
    global _OPENMPT_LIB_CACHE, _OPENMPT_LOAD_TRIED
    if _OPENMPT_LOAD_TRIED:
        return _OPENMPT_LIB_CACHE
    _OPENMPT_LOAD_TRIED = True
    lib_name = ctypes.util.find_library("openmpt")
    if not lib_name:
        return None
    try:
        lib = ctypes.CDLL(lib_name)
        lib.openmpt_module_ext_create_from_memory.argtypes = [
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_char_p),
            ctypes.c_void_p,
        ]
        lib.openmpt_module_ext_create_from_memory.restype = ctypes.c_void_p
        lib.openmpt_module_ext_destroy.argtypes = [ctypes.c_void_p]
        lib.openmpt_module_ext_destroy.restype = None
        lib.openmpt_module_ext_get_module.argtypes = [ctypes.c_void_p]
        lib.openmpt_module_ext_get_module.restype = ctypes.c_void_p
        lib.openmpt_module_ext_get_interface.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_void_p,
            ctypes.c_size_t,
        ]
        lib.openmpt_module_ext_get_interface.restype = ctypes.c_int
        lib.openmpt_module_get_num_channels.argtypes = [ctypes.c_void_p]
        lib.openmpt_module_get_num_channels.restype = ctypes.c_int32
        lib.openmpt_module_get_duration_seconds.argtypes = [ctypes.c_void_p]
        lib.openmpt_module_get_duration_seconds.restype = ctypes.c_double
        lib.openmpt_module_set_position_seconds.argtypes = [ctypes.c_void_p, ctypes.c_double]
        lib.openmpt_module_set_position_seconds.restype = ctypes.c_double
        lib.openmpt_module_read_float_mono.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int32,
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_float),
        ]
        lib.openmpt_module_read_float_mono.restype = ctypes.c_size_t
        _OPENMPT_LIB_CACHE = lib
    except Exception:
        _OPENMPT_LIB_CACHE = None
    return _OPENMPT_LIB_CACHE


def get_tracker_channel_count(mod_path: Path) -> int:
    """Return total channel count of a tracker module using ``libopenmpt`` (0 if unavailable)."""
    if not mod_path or str(mod_path) == TRACKER_FALLBACK_PRESET_ID:
        return 0
    p = Path(mod_path)
    if not p.is_file():
        return 0
    lib = _load_libopenmpt()
    if lib is None:
        return 0
    try:
        raw = p.read_bytes()
    except OSError:
        return 0
    err = ctypes.c_int(0)
    err_msg = ctypes.c_char_p(None)
    buf = ctypes.create_string_buffer(raw, len(raw))
    ext = lib.openmpt_module_ext_create_from_memory(
        buf, len(raw), None, None, None, None, ctypes.byref(err), ctypes.byref(err_msg), None
    )
    if not ext:
        return 0
    try:
        mod = lib.openmpt_module_ext_get_module(ext)
        if not mod:
            return 0
        return int(lib.openmpt_module_get_num_channels(mod))
    finally:
        lib.openmpt_module_ext_destroy(ext)


def render_tracker_snippet_wav(
    text: str,
    out_path: Path,
    mod_path: Optional[Path] = None,
    channels: str = "1,2",
    seek_s: float = -1.0,
    pitch_mult: float = 1.0,
    speed_mult: float = 1.0,
    sample_rate: int = SAMPLE_RATE,
) -> Optional[Tuple[Path, float, str]]:
    """Render a live tracker snippet with selective channel muting via ``libopenmpt``."""
    clean = (text or "").strip()
    if not clean:
        return None
    if mod_path is None or str(mod_path) == TRACKER_FALLBACK_PRESET_ID or not Path(mod_path).is_file():
        return render_tracker_sentence_wav(
            clean, out_path, mod_path=mod_path, pitch_mult=pitch_mult, speed_mult=speed_mult, sample_rate=sample_rate
        )
    lib = _load_libopenmpt()
    if lib is None:
        return render_tracker_sentence_wav(
            clean, out_path, mod_path=mod_path, pitch_mult=pitch_mult, speed_mult=speed_mult, sample_rate=sample_rate
        )

    p = Path(mod_path)
    p_mult = _clamp_mult(pitch_mult, 0.5, 2.0)
    s_mult = _clamp_mult(speed_mult, 0.5, 2.0)
    dur_s = max(1.0, min(3.2, (len(clean) * 0.06) / s_mult))
    n_frames = max(256, int(round(sample_rate * dur_s)))

    try:
        raw = p.read_bytes()
    except OSError:
        return None
    err = ctypes.c_int(0)
    err_msg = ctypes.c_char_p(None)
    raw_buf = ctypes.create_string_buffer(raw, len(raw))
    ext = lib.openmpt_module_ext_create_from_memory(
        raw_buf, len(raw), None, None, None, None, ctypes.byref(err), ctypes.byref(err_msg), None
    )
    if not ext:
        return render_tracker_sentence_wav(
            clean, out_path, mod_path=mod_path, pitch_mult=pitch_mult, speed_mult=speed_mult, sample_rate=sample_rate
        )

    try:
        mod = lib.openmpt_module_ext_get_module(ext)
        num_ch = int(lib.openmpt_module_get_num_channels(mod))
        total_dur = float(lib.openmpt_module_get_duration_seconds(mod))
        active = parse_channel_spec(channels, num_ch)
        active_set = set(active)

        iface = _OpenMPTInteractive()
        has_iface = bool(
            lib.openmpt_module_ext_get_interface(
                ext, b"interactive", ctypes.byref(iface), ctypes.sizeof(iface)
            )
        )
        if has_iface:
            for ch in range(num_ch):
                iface.set_channel_mute_status(ext, ch, 0 if ch in active_set else 1)
            iface.set_pitch_factor(ext, p_mult)
            iface.set_tempo_factor(ext, s_mult)

        if seek_s >= 0.0:
            candidates = [float(seek_s)]
        elif total_dur > 4.0:
            frac = 0.12 + ((sum(ord(ch) * (i + 1) for i, ch in enumerate(clean[:24])) % 60) / 100.0)
            candidates = [total_dur * frac, total_dur * 0.25, 0.0]
        else:
            candidates = [0.0]

        pcm_c = (ctypes.c_float * n_frames)()
        best_arr = np.zeros(0, dtype=np.float32)
        best_rms = -1.0
        for pos_s in candidates:
            lib.openmpt_module_set_position_seconds(mod, max(0.0, pos_s))
            got = int(lib.openmpt_module_read_float_mono(mod, int(sample_rate), n_frames, pcm_c))
            if got <= 0:
                continue
            arr = np.ctypeslib.as_array(pcm_c)[:got].copy()
            rms = float(np.sqrt(np.mean(arr * arr))) if arr.size else 0.0
            if rms > best_rms:
                best_rms = rms
                best_arr = arr
            if rms >= 0.015:
                break

        if best_arr.size < 64:
            return None
        fade_in_n = min(best_arr.size // 4, max(8, int(round(sample_rate * 0.020))))
        fade_out_n = min(best_arr.size // 3, max(16, int(round(sample_rate * 0.080))))
        best_arr[:fade_in_n] *= np.linspace(0.0, 1.0, fade_in_n, dtype=np.float32)
        best_arr[-fade_out_n:] *= np.linspace(1.0, 0.0, fade_out_n, dtype=np.float32)
        best_arr = _normalize_peak(best_arr, target=0.58)
        written = _write_wav_mono_16bit(best_arr, Path(out_path), sample_rate=sample_rate)
        ch_label = ",".join(str(c + 1) for c in active) if active else "all"
        return written, round(best_arr.size / float(sample_rate), 3), f"{p.name}[ch:{ch_label}]"
    finally:
        lib.openmpt_module_ext_destroy(ext)


# ---------------------------------------------------------------------------
# Engine 5: Gemini TTS Cached Sentence Renderer
# ---------------------------------------------------------------------------


def gemini_tts_cache_path(
    text: str,
    voice_name: str = "Kore",
    model: str = "gemini-3.8-flash-lite-tts",
    cache_dir: Optional[Path] = None,
) -> Path:
    c_dir = Path(cache_dir) if cache_dir is not None else DEFAULT_TTS_CACHE_DIR
    digest = hashlib.sha256(
        f"{(model or '').strip()}|{(voice_name or '').strip()}|{(text or '').strip()}".encode("utf-8")
    ).hexdigest()[:24]
    return c_dir / f"tts_{digest}.wav"


def render_gemini_tts_sentence_wav(
    text: str,
    out_path: Path,
    api_key: str,
    voice_name: str = "Kore",
    model: str = "gemini-3.8-flash-lite-tts",
    cache_dir: Optional[Path] = None,
    timeout: int = 25,
) -> Tuple[Path, float, bool]:
    """Synthesize (or serve from disk cache) a Gemini TTS WAV file.

    Returns ``(wav_path, duration_s, from_cache)``.
    """
    from ai_lab.providers import synthesize_gemini_tts

    clean = (text or "").strip()
    cache_file = gemini_tts_cache_path(clean, voice_name=voice_name, model=model, cache_dir=cache_dir)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    if cache_file.is_file() and cache_file.stat().st_size > 44:
        if cache_file.resolve() != out.resolve():
            shutil.copy2(cache_file, out)
        return out, _read_wav_duration_s(out), True

    wav_bytes, _mime = synthesize_gemini_tts(
        api_key=api_key,
        text=clean,
        voice_name=voice_name,
        model=model,
        timeout=timeout,
    )
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_file.with_name(f".{cache_file.name}.tmp")
    tmp.write_bytes(wav_bytes)
    os.replace(tmp, cache_file)
    if cache_file.resolve() != out.resolve():
        shutil.copy2(cache_file, out)
    return out, _read_wav_duration_s(out), False


# ---------------------------------------------------------------------------
# Animalese.js (classic pitch-shifted letter chatter)
# ---------------------------------------------------------------------------

_ANIMALESESE_VOWELS = {"a": 730.0, "e": 530.0, "i": 290.0, "o": 570.0, "u": 310.0}


def _shorten_animalese_words(text: str) -> str:
    tokens = []
    for word in (text or "").split():
        letters = [c for c in word.lower() if "a" <= c <= "z"]
        if not letters:
            continue
        if len(letters) > 1:
            tokens.append(letters[0] + letters[-1])
        else:
            tokens.append(letters[0])
    return "".join(tokens)


def _synth_animalese_letter_slice(ch: str, base_hz: float, dur_s: float, sample_rate: int) -> np.ndarray:
    n = max(120, int(round(dur_s * sample_rate)))
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    idx = max(0, min(25, ord(ch) - ord("a")))
    is_vowel = ch in _ANIMALESESE_VOWELS
    f0 = base_hz * (0.90 + 0.015 * idx)
    sig = 0.52 * np.sin(2.0 * np.pi * f0 * t) + 0.28 * np.sin(2.0 * np.pi * f0 * 2.0 * t)
    f1 = _ANIMALESESE_VOWELS.get(ch, 380.0 + (idx % 7) * 95.0)
    f2 = 1150.0 + (idx % 9) * 140.0
    sig += 0.24 * np.sin(2.0 * np.pi * f1 * t) + 0.14 * np.sin(2.0 * np.pi * f2 * t)
    if not is_vowel:
        rng = np.random.default_rng(1000 + idx)
        noise = rng.uniform(-1.0, 1.0, size=n).astype(np.float32)
        env_n = np.exp(-t * 48.0)
        sig = sig * 0.65 + noise * 0.28 * env_n
    fade = max(8, int(n * 0.14))
    env = np.ones(n, dtype=np.float32)
    env[:fade] = np.linspace(0.0, 1.0, fade, dtype=np.float32)
    env[-fade:] = np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return sig * env * 0.45


def _resample_linear(arr: np.ndarray, rate_mult: float) -> np.ndarray:
    if arr.size < 4:
        return arr
    mult = max(0.35, min(3.0, float(rate_mult)))
    out_len = max(16, int(round(arr.size / mult)))
    src_idx = np.linspace(0.0, float(arr.size - 1), out_len, dtype=np.float32)
    return np.interp(src_idx, np.arange(arr.size, dtype=np.float32), arr).astype(np.float32)


def render_animalese_js_sentence_wav(
    text: str,
    out_path: Path,
    pitch: float = 1.0,
    shorten: bool = True,
    speed: float = 1.0,
    letter_wav_path: Optional[Path] = None,
    sample_rate: int = SAMPLE_RATE,
    use_ipa: bool = False,
) -> Dict[str, Any]:
    """Port of Acedio's animalese.js: word shortening + pitch-shifted 26-letter strip."""
    raw = str(text or "").strip()
    if not raw:
        raw = "a"
    is_question = "?" in raw
    is_exclaim = "!" in raw
    if use_ipa:
        from .voice_pipeline import ipa_to_animalese_letters

        raw_for_letters = ipa_to_animalese_letters(raw)
        letters = "".join(c for c in raw_for_letters.lower() if "a" <= c <= "z")
    else:
        letters = (
            _shorten_animalese_words(raw)
            if shorten
            else "".join(c for c in raw.lower() if "a" <= c <= "z")
        )
    if not letters:
        letters = "a"
    letters = letters[:96]

    strip_arr = None
    engine = "animalese_js_ipa" if use_ipa else "animalese_js_synth"
    candidate_strip = Path(letter_wav_path) if letter_wav_path else (DEFAULT_ASSETS_VOICES_DIR / "animalese.wav")
    if candidate_strip.is_file():
        strip_arr = _read_wav_mono_f32(candidate_strip, target_sr=sample_rate)
        if strip_arr is not None and strip_arr.size >= 26 * 200:
            engine = "animalese_js_wav"
        else:
            strip_arr = None

    slice_len = (strip_arr.size // 26) if strip_arr is not None else 0
    pitch_f = max(0.5, min(2.2, float(pitch or 1.0)))
    speed_f = max(0.5, min(2.5, float(speed or 1.0)))
    base_dur = max(0.032, min(0.11, 0.068 / speed_f))

    chunks: List[np.ndarray] = []
    gap = np.zeros(max(12, int(sample_rate * 0.008 / speed_f)), dtype=np.float32)
    n_tot = len(letters)
    for i, ch in enumerate(letters):
        frac = i / float(max(1, n_tot - 1)) if n_tot > 1 else 0.0
        inflect = (0.18 * frac if is_question else 0.0) + (0.10 * math.sin(frac * math.pi) if is_exclaim else 0.0)
        rate = pitch_f * (1.0 + inflect)
        if strip_arr is not None:
            idx = ord(ch) - ord("a")
            seg = strip_arr[idx * slice_len : (idx + 1) * slice_len]
            out_seg = _resample_linear(seg, rate * speed_f)
        else:
            out_seg = _synth_animalese_letter_slice(ch, base_hz=310.0 * rate, dur_s=base_dur, sample_rate=sample_rate)
        chunks.append(out_seg)
        chunks.append(gap)

    full = np.concatenate(chunks) if chunks else np.zeros(1, dtype=np.float32)
    peak = float(np.max(np.abs(full))) if full.size else 0.0
    if peak > 0.0:
        full = full * (0.78 / peak)
    out = _write_wav_mono_16bit(full, out_path, sample_rate=sample_rate)
    return {
        "wav_path": out,
        "duration_s": _read_wav_duration_s(out),
        "engine": engine,
        "letters": n_tot,
    }


# ---------------------------------------------------------------------------
# Samuel (Pink Trombone physical vocal-tract formant trajectory synth)
# ---------------------------------------------------------------------------

# Approximate articulatory targets: (F1 Hz, F2 Hz, F3 Hz, voiced_mix, noise_mix, nasal_mix)
_SAMUEL_TARGETS: Dict[str, Tuple[float, float, float, float, float, float]] = {
    "a": (730.0, 1090.0, 2440.0, 1.0, 0.02, 0.08),
    "e": (530.0, 1840.0, 2480.0, 1.0, 0.02, 0.06),
    "i": (280.0, 2250.0, 2900.0, 1.0, 0.03, 0.05),
    "o": (570.0, 840.0, 2410.0, 1.0, 0.02, 0.08),
    "u": (310.0, 870.0, 2240.0, 1.0, 0.03, 0.06),
    "y": (310.0, 2000.0, 2700.0, 0.95, 0.04, 0.06),
    "m": (260.0, 1050.0, 2200.0, 0.85, 0.02, 0.72),
    "n": (280.0, 1650.0, 2500.0, 0.85, 0.03, 0.68),
    "l": (360.0, 1200.0, 2450.0, 0.9, 0.04, 0.14),
    "r": (420.0, 1300.0, 1680.0, 0.9, 0.06, 0.10),
    "w": (300.0, 700.0, 2200.0, 0.95, 0.04, 0.05),
    "s": (320.0, 2600.0, 3800.0, 0.05, 0.90, 0.0),
    "z": (320.0, 2450.0, 3550.0, 0.45, 0.65, 0.0),
    "f": (380.0, 1500.0, 2800.0, 0.05, 0.75, 0.0),
    "v": (360.0, 1450.0, 2650.0, 0.55, 0.48, 0.05),
    "h": (550.0, 1500.0, 2500.0, 0.10, 0.72, 0.0),
    "t": (300.0, 1800.0, 2900.0, 0.15, 0.65, 0.0),
    "d": (300.0, 1750.0, 2750.0, 0.55, 0.35, 0.08),
    "k": (320.0, 1400.0, 2400.0, 0.15, 0.65, 0.0),
    "g": (310.0, 1380.0, 2350.0, 0.58, 0.30, 0.08),
    "p": (290.0, 980.0, 2200.0, 0.12, 0.55, 0.0),
    "b": (290.0, 980.0, 2200.0, 0.58, 0.28, 0.08),
}


def find_samuel_binary() -> Optional[str]:
    """Locate optional external vvolhejn/samuel CLI binary on PATH."""
    return shutil.which("samuel")


def render_samuel_sentence_wav(
    text: str,
    out_path: Path,
    pitch: float = 1.0,
    speed: float = 1.0,
    nasal: float = 0.18,
    tract_scale: float = 1.0,
    vibrato: float = 0.25,
    sample_rate: int = SAMPLE_RATE,
    use_ipa: bool = False,
) -> Dict[str, Any]:
    """Render articulatory Pink Trombone-style FOF formant-wave-function speech (Samuel style)."""
    clean = " ".join((text or "").split())
    if not clean:
        clean = "hello"

    sam_bin = find_samuel_binary() if not use_ipa else None
    if sam_bin:
        try:
            proc = subprocess.run(
                [sam_bin, clean, "-o", str(out_path)],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            if proc.returncode == 0 and Path(out_path).is_file() and Path(out_path).stat().st_size > 44:
                return {
                    "wav_path": Path(out_path),
                    "duration_s": _read_wav_duration_s(Path(out_path)),
                    "engine": "samuel_cli",
                    "phonemes": len([c for c in clean.lower() if "a" <= c <= "z"]),
                }
        except (OSError, subprocess.SubprocessError):
            pass

    chars = [c for c in clean.lower() if ("a" <= c <= "z") or c in " ,.?!"]
    if not chars:
        chars = list("hello")
    chars = chars[:80]
    is_q = clean.endswith("?")
    pitch_f = max(0.5, min(2.2, float(pitch or 1.0)))
    speed_f = max(0.5, min(2.5, float(speed or 1.0)))
    t_scale = max(0.6, min(1.5, float(tract_scale if tract_scale is not None else 1.0)))
    vib_amt = max(0.0, min(1.0, float(vibrato if vibrato is not None else 0.25)))
    hop = max(64, int(round(sample_rate * 0.012)))
    seg_dur = max(0.036, min(0.095, 0.064 / speed_f))

    # Build smooth articulatory trajectory frames
    pts: List[Tuple[float, float, float, float, float, float]] = []
    dur_weights: List[float] = []
    if use_ipa:
        from .voice_pipeline import ipa_to_samuel_frames

        for f1v, f2v, f3v, vv, nv, nsv, dw in ipa_to_samuel_frames(clean, nasal=nasal, use_espeak=None)[:120]:
            pts.append((f1v, f2v, f3v, vv, nv, nsv))
            dur_weights.append(max(0.28, float(dw)))
    if not pts:
        for ch in chars:
            if ch in " ,.?!":
                pts.append((420.0, 1200.0, 2400.0, 0.0, 0.0, 0.0))
                dur_weights.append(1.1)
            else:
                pts.append(_SAMUEL_TARGETS.get(ch, (480.0, 1450.0, 2500.0, 0.72, 0.22, float(nasal))))
                dur_weights.append(1.0)

    total_dur = max(0.18, sum(dur_weights) * seg_dur)
    total_samples = max(hop * 4, int(round(total_dur * sample_rate)))
    t_all = np.arange(total_samples, dtype=np.float32) / float(sample_rate)
    t_norm = t_all / max(1e-4, t_all[-1])
    cum_w = np.cumsum(np.asarray(dur_weights, dtype=np.float32))
    kn = (cum_w - dur_weights[0] * 0.5) / max(1e-4, float(cum_w[-1]))
    arr_pts = np.asarray(pts, dtype=np.float32)

    f1 = np.clip(np.interp(t_norm, kn, arr_pts[:, 0]) * t_scale, 180.0, 1100.0)
    f2 = np.clip(np.interp(t_norm, kn, arr_pts[:, 1]) * t_scale, 550.0, 3400.0)
    f3 = np.clip(np.interp(t_norm, kn, arr_pts[:, 2]) * t_scale, 1300.0, 4400.0)
    voiced = np.interp(t_norm, kn, arr_pts[:, 3])
    noisy = np.interp(t_norm, kn, arr_pts[:, 4])
    nas_m = np.clip(np.interp(t_norm, kn, arr_pts[:, 5]) + float(nasal) * 0.14, 0.0, 0.85)

    # Smooth cosine-ish envelope damping so transitions glide cleanly
    env_win = max(5, int(round(sample_rate * 0.008)))
    env_k = np.hanning(env_win).astype(np.float32)
    env_k /= max(1e-6, float(env_k.sum()))
    voiced = np.convolve(voiced, env_k, mode="same").astype(np.float32)
    noisy = np.convolve(noisy, env_k, mode="same").astype(np.float32)

    # Pitch contour with natural declination + vibrato + question rise
    base_f0 = 152.0 * pitch_f * (1.0 - 0.15 * t_norm + (0.28 * np.maximum(0.0, t_norm - 0.65) / 0.35 if is_q else 0.0))
    base_f0 *= 1.0 + (0.045 * vib_amt) * np.sin(2.0 * np.pi * 5.4 * t_all)
    base_f0 = np.clip(base_f0, 65.0, 520.0)

    # Glottal-synchronous pitch-period age (seconds since last glottal pulse reset)
    f0_cum = np.cumsum(base_f0 / float(sample_rate))
    glottal_phase = f0_cum % 1.0
    glottal_age_s = glottal_phase / np.maximum(40.0, base_f0)

    # FOF (Formant-Wave-Function) damped resonant wavelets at F1/F2/F3 + nasal pole
    attack = 1.0 - np.exp(-glottal_age_s / 0.0012)
    w1 = np.exp(-np.pi * 80.0 * glottal_age_s) * np.sin(2.0 * np.pi * f1 * glottal_age_s) * attack
    w2 = np.exp(-np.pi * 110.0 * glottal_age_s) * np.sin(2.0 * np.pi * f2 * glottal_age_s) * attack
    w3 = np.exp(-np.pi * 170.0 * glottal_age_s) * np.sin(2.0 * np.pi * f3 * glottal_age_s) * attack
    wn = np.exp(-np.pi * 90.0 * glottal_age_s) * np.sin(2.0 * np.pi * (260.0 * t_scale) * glottal_age_s) * attack

    fof_voiced = voiced * (0.56 * w1 + 0.30 * w2 + 0.14 * w3 + 0.24 * nas_m * wn)

    # Bandpass-shaped fricative & plosive burst turbulence centered near F2/F3
    rng = np.random.default_rng(42)
    raw_noise = rng.normal(0.0, 0.48, size=total_samples).astype(np.float32)
    f2_ph = np.cumsum(f2 / float(sample_rate))
    f3_ph = np.cumsum(f3 / float(sample_rate))
    # Simple one-pole smoothing followed by resonant modulation around F2/F3
    lp_noise = np.convolve(raw_noise, np.array([0.25, 0.5, 0.25], dtype=np.float32), mode="same")
    hp_noise = raw_noise - lp_noise
    fric_band = lp_noise * (0.65 * np.sin(2.0 * np.pi * f2_ph)) + hp_noise * (0.55 * np.cos(2.0 * np.pi * f3_ph))
    out = fof_voiced + noisy * fric_band * 0.92

    fade = min(total_samples // 6, int(sample_rate * 0.015))
    if fade > 4:
        out[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        out[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 0.0:
        out = out * (0.76 / peak)

    wav_file = _write_wav_mono_16bit(out.astype(np.float32), out_path, sample_rate=sample_rate)
    return {
        "wav_path": wav_file,
        "duration_s": _read_wav_duration_s(wav_file),
        "engine": "samuel_ipa" if use_ipa else "samuel_pink_trombone",
        "phonemes": len(pts),
    }


# ---------------------------------------------------------------------------
# Oscilloscope Vocal Synth (True Stereo XY Oscilloscope Music WAV)
# ---------------------------------------------------------------------------


def _write_wav_stereo_16bit(
    left: np.ndarray,
    right: np.ndarray,
    out_path: Path,
    sample_rate: int = 44100,
) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    n = min(int(left.size), int(right.size))
    l_clamped = np.clip(left[:n], -0.98, 0.98)
    r_clamped = np.clip(right[:n], -0.98, 0.98)
    interleaved = np.empty(n * 2, dtype=np.int16)
    interleaved[0::2] = (l_clamped * 32767.0).astype(np.int16)
    interleaved[1::2] = (r_clamped * 32767.0).astype(np.int16)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(interleaved.tobytes())
    return out


def _resolve_osc_shape(shape_preset: str, mood: str) -> str:
    preset = str(shape_preset or "auto_mood").strip().lower()
    if preset in ("sphere", "lissajous", "starflower", "torus", "orbit"):
        return preset
    m = str(mood or "idle").strip().lower()
    if m == "thinking":
        return "lissajous"
    if m in ("excited",):
        return "starflower"
    if m == "alert":
        return "torus"
    if m in ("sleepy", "asleep"):
        return "orbit"
    return "sphere"


def render_oscilloscope_vocal_wav(
    text: str,
    out_path: Path,
    pitch: float = 1.0,
    speed: float = 1.0,
    mood: str = "idle",
    shape_preset: str = "auto_mood",
    carrier_hz: float = 165.0,
    modulation_depth: float = 0.65,
    harmonic_ratio: str = "auto",
    use_ipa: bool = False,
    sample_rate: int = 44100,
) -> Dict[str, Any]:
    """Synthesize true stereo XY Oscilloscope Music speech (L=X, R=Y) drawing spheres/knots/flowers."""
    clean = " ".join((text or "").split())
    if not clean:
        clean = "hello"
    sr = max(16000, int(sample_rate))
    pitch_f = max(0.5, min(2.2, float(pitch or 1.0)))
    speed_f = max(0.5, min(2.5, float(speed or 1.0)))
    base_f0 = max(65.0, min(520.0, float(carrier_hz or 165.0) * pitch_f))
    mod_d = max(0.1, min(1.0, float(modulation_depth if modulation_depth is not None else 0.65)))
    shape = _resolve_osc_shape(shape_preset, mood)

    from .voice_pipeline import text_to_phoneme_tokens

    toks = text_to_phoneme_tokens(clean) if use_ipa else []
    if not toks:
        for ch in clean.lower()[:72]:
            if ch in " ,.?!;:":
                toks.append({"ipa": ch, "kind": "pause", "duration_ms": 95 if ch in ".!?" else 55})
            elif ch in "aeiouy":
                toks.append({"ipa": ch, "kind": "vowel", "duration_ms": 82})
            elif "a" <= ch <= "z":
                toks.append({"ipa": ch, "kind": "consonant", "duration_ms": 50})
    toks = toks[:64] or [{"ipa": "o", "kind": "vowel", "duration_ms": 180}]

    ratio_map = {"3:2": (3.0, 2.0), "4:3": (4.0, 3.0), "5:4": (5.0, 4.0), "7:5": (7.0, 5.0)}
    fixed_ratio = ratio_map.get(str(harmonic_ratio or "auto").strip())

    l_chunks: List[np.ndarray] = []
    r_chunks: List[np.ndarray] = []
    phase_acc = 0.0
    lat_acc = 0.0

    for idx, tok in enumerate(toks):
        kind = str(tok.get("kind") or "consonant")
        sym = str(tok.get("ipa") or "a")
        dur_s = max(0.025, float(tok.get("duration_ms") or 65) / 1000.0 / speed_f)
        n_samp = max(64, int(round(dur_s * sr)))
        if kind == "pause":
            z = np.zeros(n_samp, dtype=np.float32)
            l_chunks.append(z)
            r_chunks.append(z)
            continue

        # Subtle vowel-driven harmonic pitch offset
        seed_val = (ord(sym[0]) if sym else 97) % 7
        vowel_mul = 1.0 + ((seed_val - 3) * 0.045 * mod_d if kind == "vowel" else -0.06 * mod_d)
        f0 = base_f0 * vowel_mul
        if fixed_ratio is not None:
            ra, rb = fixed_ratio
        else:
            auto_ratios = ((3.0, 2.0), (4.0, 3.0), (5.0, 4.0), (7.0, 5.0))
            ra, rb = auto_ratios[seed_val % len(auto_ratios)]

        t = np.arange(n_samp, dtype=np.float32) / float(sr)
        w = phase_acc + 2.0 * math.pi * f0 * t
        lat = lat_acc + 2.0 * math.pi * (f0 * 0.25) * t
        phase_acc = float(w[-1] % (2.0 * math.pi))
        lat_acc = float(lat[-1] % (2.0 * math.pi))

        rot = 0.35 * idx + 1.8 * t
        if shape == "sphere":
            # 3D latitude-swept sphere / ball projected onto X/Y stereo channels
            lon = w * (3.0 if kind == "vowel" else 2.0)
            rad = np.cos(lat * (1.0 + 0.3 * mod_d))
            tilt = 0.55 + 0.25 * math.sin(rot[0])
            x = rad * np.cos(lon)
            y = rad * np.sin(lon) * math.cos(tilt) + np.sin(lat * (1.0 + 0.3 * mod_d)) * math.sin(tilt)
        elif shape == "lissajous":
            x = np.sin(ra * w * 0.5 + 0.45 * np.sin(rot * 0.8))
            y = np.sin(rb * w * 0.5)
        elif shape == "starflower":
            petals = 5.0 if kind == "vowel" else 3.0
            rad = 0.56 + (0.38 * mod_d) * np.cos(petals * w * 0.25 + rot * 0.5)
            x = rad * np.cos(w)
            y = rad * np.sin(w)
        elif shape == "torus":
            v = w * 2.0
            u = lat
            rad = 0.58 + (0.30 * mod_d) * np.cos(v)
            x = rad * np.cos(u)
            y = rad * np.sin(u) * 0.72 + (0.28 * mod_d) * np.sin(v)
        else:  # orbit
            x = 0.68 * np.cos(w) + (0.26 * mod_d) * np.cos(3.0 * w + rot)
            y = 0.68 * np.sin(w) + (0.26 * mod_d) * np.sin(3.0 * w + rot)

        # Smooth raised-cosine envelope per syllable so transitions never click
        env = np.hanning(n_samp).astype(np.float32)
        env = np.clip(0.18 + 0.82 * env, 0.0, 1.0)
        amp = 0.78 if kind == "vowel" else 0.56
        l_chunks.append((x * env * amp).astype(np.float32))
        r_chunks.append((y * env * amp).astype(np.float32))

    left = np.concatenate(l_chunks) if l_chunks else np.zeros(1, dtype=np.float32)
    right = np.concatenate(r_chunks) if r_chunks else np.zeros(1, dtype=np.float32)
    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right)))) if left.size else 0.0
    if peak > 0.0:
        gain = 0.84 / peak
        left = left * gain
        right = right * gain

    wav_file = _write_wav_stereo_16bit(left, right, out_path, sample_rate=sr)
    return {
        "wav_path": wav_file,
        "duration_s": _read_wav_duration_s(wav_file),
        "engine": "oscilloscope_synth_ipa" if use_ipa else "oscilloscope_synth",
        "channels": 2,
        "shape": shape,
    }


# ---------------------------------------------------------------------------
# FM 2-Operator Chiptune Babble Synth
# ---------------------------------------------------------------------------


def render_fm_chiptune_sentence_wav(
    text: str,
    out_path: Path,
    pitch: float = 1.0,
    speed: float = 1.0,
    mood: str = "idle",
    mod_ratio: float = 2.0,
    mod_index: float = 2.4,
    use_ipa: bool = False,
    sample_rate: int = 22050,
) -> Dict[str, Any]:
    """Synthesize expressive Sega/Yamaha 2-op FM chiptune vocalizations tuned by mood."""
    clean = " ".join((text or "").split()) or "hello"
    sr = max(11025, int(sample_rate))
    pitch_f = max(0.5, min(2.2, float(pitch or 1.0)))
    speed_f = max(0.5, min(2.5, float(speed or 1.0)))
    mr = max(0.5, min(8.0, float(mod_ratio or 2.0)))
    mi = max(0.2, min(8.0, float(mod_index if mod_index is not None else 2.4)))
    m_low = str(mood or "idle").strip().lower()

    mood_base_hz = {
        "happy": 340.0,
        "thinking": 255.0,
        "alert": 410.0,
        "sleepy": 175.0,
        "asleep": 150.0,
    }.get(m_low, 290.0) * pitch_f

    from .voice_pipeline import text_to_phoneme_tokens

    toks = text_to_phoneme_tokens(clean) if use_ipa else []
    if not toks:
        for ch in clean.lower()[:72]:
            if ch in " ,.?!;:":
                toks.append({"ipa": ch, "kind": "pause", "duration_ms": 85 if ch in ".!?" else 45})
            elif ch in "aeiouy":
                toks.append({"ipa": ch, "kind": "vowel", "duration_ms": 74})
            elif "a" <= ch <= "z":
                toks.append({"ipa": ch, "kind": "consonant", "duration_ms": 42})
    toks = toks[:64] or [{"ipa": "a", "kind": "vowel", "duration_ms": 120}]

    # Pentatonic-ish scale steps for melodic chiptune phrasing
    semitone_steps = (0, 2, 4, 7, 9, 12, 14, 16)
    chunks: List[np.ndarray] = []
    for idx, tok in enumerate(toks):
        kind = str(tok.get("kind") or "consonant")
        sym = str(tok.get("ipa") or "a")
        dur_s = max(0.022, float(tok.get("duration_ms") or 60) / 1000.0 / speed_f)
        n_samp = max(64, int(round(dur_s * sr)))
        if kind == "pause":
            chunks.append(np.zeros(n_samp, dtype=np.float32))
            continue

        seed = (ord(sym[0]) if sym else 97) + idx
        step = semitone_steps[seed % len(semitone_steps)]
        fc = mood_base_hz * (2.0 ** (step / 12.0))
        if kind == "consonant":
            fc *= 0.88

        t = np.arange(n_samp, dtype=np.float32) / float(sr)
        u = t / max(1e-4, dur_s)
        if m_low == "happy":
            pitch_env = 1.0 + 0.14 * u
        elif m_low == "thinking":
            pitch_env = 1.0 + 0.08 * np.sin(2.0 * np.pi * 6.0 * t)
        elif m_low == "alert":
            pitch_env = 1.18 - 0.24 * u
        elif m_low in ("sleepy", "asleep"):
            pitch_env = 1.0 - 0.12 * u
        else:
            pitch_env = 1.0 + 0.05 * np.sin(np.pi * u)

        fc_inst = fc * pitch_env
        fm_inst = fc_inst * mr
        ph_c = np.cumsum(2.0 * np.pi * fc_inst / float(sr))
        ph_m = np.cumsum(2.0 * np.pi * fm_inst / float(sr))
        # Decaying FM index gives crisp synth pluck/vowel bite
        idx_env = mi * np.exp(-3.5 * u) + (0.35 * mi)
        sig = np.sin(ph_c + idx_env * np.sin(ph_m))
        # Crisp ADSR envelope
        attack = max(8, int(n_samp * 0.08))
        release = max(12, int(n_samp * 0.22))
        env = np.ones(n_samp, dtype=np.float32)
        env[:attack] = np.linspace(0.0, 1.0, attack, dtype=np.float32)
        env[-release:] = np.linspace(1.0, 0.0, release, dtype=np.float32)
        gain = 0.85 if kind == "vowel" else 0.52
        chunks.append((sig * env * gain).astype(np.float32))

    out = np.concatenate(chunks) if chunks else np.zeros(1, dtype=np.float32)
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 0.0:
        out = out * (0.82 / peak)
    wav_file = _write_wav_mono_16bit(out.astype(np.float32), out_path, sample_rate=sr)
    return {
        "wav_path": wav_file,
        "duration_s": _read_wav_duration_s(wav_file),
        "engine": "fm_chiptune_ipa" if use_ipa else "fm_chiptune",
    }


# ---------------------------------------------------------------------------
# Klatt Parallel Formant Vocoder Synth
# ---------------------------------------------------------------------------


def _biquad_bandpass_resonate(x: np.ndarray, freq_hz: float, bw_hz: float, sr: int) -> np.ndarray:
    """Apply a fast 2nd-order formant resonator via FFT frequency response (pure NumPy)."""
    n = int(x.size)
    if n < 8:
        return x.copy()
    freqs = np.fft.rfftfreq(n, d=1.0 / float(sr))
    f0 = max(80.0, min(float(sr) * 0.45, float(freq_hz)))
    bw = max(35.0, float(bw_hz))
    # Smooth Lorentzian resonator gain centered at f0
    h = 1.0 / np.sqrt(1.0 + ((freqs - f0) / (bw * 0.5)) ** 2)
    spec = np.fft.rfft(x) * h
    return np.fft.irfft(spec, n=n).astype(np.float32)


def render_klatt_vocoder_sentence_wav(
    text: str,
    out_path: Path,
    pitch: float = 1.0,
    speed: float = 1.0,
    mood: str = "idle",
    robot_mix: float = 0.75,
    carrier_hz: float = 135.0,
    use_ipa: bool = True,
    sample_rate: int = 22050,
) -> Dict[str, Any]:
    """Synthesize retro Klatt parallel-formant vocoder speech directly from IPA syllables."""
    clean = " ".join((text or "").split()) or "hello"
    sr = max(11025, int(sample_rate))
    pitch_f = max(0.5, min(2.2, float(pitch or 1.0)))
    speed_f = max(0.5, min(2.5, float(speed or 1.0)))
    rmix = max(0.0, min(1.0, float(robot_mix if robot_mix is not None else 0.75)))
    base_f0 = max(65.0, min(360.0, float(carrier_hz or 135.0) * pitch_f))
    m_low = str(mood or "idle").strip().lower()
    if m_low == "happy":
        base_f0 *= 1.12
    elif m_low in ("sleepy", "asleep"):
        base_f0 *= 0.82
    elif m_low == "alert":
        base_f0 *= 1.20

    from .voice_pipeline import ipa_to_samuel_frames

    frames = ipa_to_samuel_frames(clean, use_espeak=False)[:64]
    if not frames:
        frames = [(500.0, 1480.0, 2460.0, 0.95, 0.05, 0.08, 1.0)]

    rng = np.random.default_rng(1337)
    chunks: List[np.ndarray] = []
    phase_acc = 0.0

    for idx, (f1, f2, f3, voiced, noise, _nasal, dur_scale) in enumerate(frames):
        dur_s = max(0.025, (0.072 * float(dur_scale)) / speed_f)
        n_samp = max(64, int(round(dur_s * sr)))
        if voiced <= 0.01 and noise <= 0.01:
            chunks.append(np.zeros(n_samp, dtype=np.float32))
            continue

        t = np.arange(n_samp, dtype=np.float32) / float(sr)
        # Robot mix flattens pitch intonation toward steady monotone buzz
        natural_inflect = 1.0 + (0.08 * math.sin(idx * 0.7) * (1.0 - rmix))
        f0 = base_f0 * natural_inflect
        ph = (phase_acc + f0 * t) % 1.0
        phase_acc = float(ph[-1])

        # Rich harmonic buzz/sawtooth glottal excitation
        saw = (2.0 * ph - 1.0).astype(np.float32)
        pulse = np.where(ph < 0.14, 1.0, -0.16).astype(np.float32)
        src_v = (rmix * pulse + (1.0 - rmix) * saw) * float(voiced)
        src_n = rng.normal(0.0, 0.45, size=n_samp).astype(np.float32) * float(noise)
        exc = (src_v + src_n).astype(np.float32)

        r1 = _biquad_bandpass_resonate(exc, f1, 90.0, sr)
        r2 = _biquad_bandpass_resonate(exc, f2, 130.0, sr)
        r3 = _biquad_bandpass_resonate(exc, f3, 190.0, sr)
        seg = 0.56 * r1 + 0.34 * r2 + 0.18 * r3
        fade = min(n_samp // 5, int(sr * 0.008))
        if fade > 2:
            seg[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
            seg[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
        chunks.append(seg.astype(np.float32))

    out = np.concatenate(chunks) if chunks else np.zeros(1, dtype=np.float32)
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 0.0:
        out = out * (0.82 / peak)
    wav_file = _write_wav_mono_16bit(out.astype(np.float32), out_path, sample_rate=sr)
    return {
        "wav_path": wav_file,
        "duration_s": _read_wav_duration_s(wav_file),
        "engine": "klatt_vocoder_ipa" if use_ipa else "klatt_vocoder",
        "frames": len(frames),
    }


def render_purple_trombone_beatbox_wav(
    text: str,
    out_path: Path,
    pitch: float = 1.0,
    speed: float = 1.0,
    mood: str = "idle",
    tempo_bpm: float = 116.0,
    bass_depth: float = 0.85,
    tract_wobble: float = 0.65,
    groove_swing: float = 0.15,
    sample_rate: int = SAMPLE_RATE,
) -> Dict[str, Any]:
    """Synthesize a funky Pink/Purple-Trombone vocal-tract beatbox cadence mapped from text."""
    clean = " ".join((text or "").split())
    if not clean:
        clean = "boom tss kaa woo"
    sr = max(16000, int(sample_rate))
    pitch_f = max(0.55, min(2.0, float(pitch or 1.0)))
    speed_f = max(0.55, min(2.2, float(speed or 1.0)))
    bpm = max(70.0, min(185.0, float(tempo_bpm or 116.0)))
    b_depth = max(0.2, min(1.5, float(bass_depth if bass_depth is not None else 0.85)))
    wob = max(0.0, min(1.0, float(tract_wobble if tract_wobble is not None else 0.65)))
    swing = max(0.0, min(0.4, float(groove_swing if groove_swing is not None else 0.15)))

    # Convert text characters into compact beatbox tokens keeping strong rhythmic spacing
    tokens: List[Tuple[str, str]] = []
    low = clean.lower()[:72]
    for i, ch in enumerate(low):
        if ch in "bpd":
            tokens.append(("kick", ch))
        elif ch in "kfgxc":
            tokens.append(("snare", ch))
        elif ch in "stzh":
            is_open = ch == "z" or (i + 1 < len(low) and low[i + 1] == ch) or (i + 1 < len(low) and low[i + 1] in "!?.,")
            tokens.append(("open_hat" if is_open else "hat", ch))
        elif ch in "aeiouwrlmnvyjq":
            tokens.append(("wub", ch))
        elif ch in " ,.!?;:":
            tokens.append(("rest", ch))
    if not tokens:
        tokens = [("kick", "b"), ("hat", "t"), ("snare", "k"), ("wub", "o")]
    tokens = tokens[:36]

    eighth_s = (60.0 / bpm) * 0.5 / speed_f
    mood_mul = {"happy": 1.08, "excited": 1.15, "alert": 1.12, "sleepy": 0.82, "asleep": 0.78}.get(
        str(mood or "idle").lower(), 1.0
    )
    rng = np.random.default_rng(sum(ord(c) for c in low) % 65531 + 17)
    chunks: List[np.ndarray] = []

    for idx, (kind, ch) in enumerate(tokens):
        sw_mult = (1.0 + swing) if (idx % 2 == 0) else max(0.55, 1.0 - swing)
        step_s = max(0.065, min(0.28, eighth_s * sw_mult))
        n_samp = max(128, int(round(step_s * sr)))
        t = np.arange(n_samp, dtype=np.float32) / float(sr)

        if kind == "rest":
            chunks.append(np.zeros(max(96, int(n_samp * 0.65)), dtype=np.float32))
            continue

        if kind == "kick":
            # Bilabial 'B/P' lip thump + deep exponential sub-bass drop (155 -> 46 Hz)
            f_inst = 46.0 + 112.0 * np.exp(-t * 36.0) * pitch_f
            ph = np.cumsum(f_inst / float(sr))
            sub = np.sin(2.0 * math.pi * ph) * np.exp(-t * 14.0) * (0.95 * b_depth)
            lip_noise = rng.normal(0.0, 0.35, size=n_samp).astype(np.float32) * np.exp(-t * 95.0)
            seg = sub + _biquad_bandpass_resonate(lip_noise, 260.0, 180.0, sr) * 0.7
        elif kind == "snare":
            # Plosive crack + resonant mid-high vocal rimshot/snare burst
            nz = rng.normal(0.0, 0.85, size=n_samp).astype(np.float32)
            body = _biquad_bandpass_resonate(nz, 1450.0, 700.0, sr) * np.exp(-t * 28.0)
            snap = _biquad_bandpass_resonate(nz, 3400.0, 1500.0, sr) * np.exp(-t * 42.0)
            bark = np.sin(2.0 * math.pi * (195.0 * pitch_f) * t) * np.exp(-t * 36.0) * 0.42
            seg = 0.65 * body + 0.55 * snap + bark
        elif kind in ("hat", "open_hat"):
            decay = 16.0 if kind == "open_hat" else 58.0
            nz = rng.normal(0.0, 0.72, size=n_samp).astype(np.float32)
            hp = nz - np.convolve(nz, np.array([0.2, 0.6, 0.2], dtype=np.float32), mode="same")
            shimmer = _biquad_bandpass_resonate(hp, 5200.0 if kind == "open_hat" else 6400.0, 2600.0, sr)
            seg = shimmer * np.exp(-t * decay) * 0.85
        else:
            # Purple Trombone throat-bass FOF formant wobble ("wub / yoh / brr")
            base_notes = (82.41, 98.0, 110.0, 123.47, 130.81, 146.83)
            f0 = base_notes[(ord(ch) + idx) % len(base_notes)] * pitch_f * mood_mul
            f0_curve = f0 * (1.0 + (0.14 * wob) * np.sin(2.0 * math.pi * 6.5 * t))
            f0_curve = np.clip(f0_curve, 55.0, 420.0)
            glottal_phase = np.cumsum(f0_curve / float(sr)) % 1.0
            age = glottal_phase / np.maximum(40.0, f0_curve)

            tgt = _SAMUEL_TARGETS.get(ch, (460.0, 1280.0, 2400.0, 0.85, 0.08, 0.22))
            sweep = np.sin(math.pi * np.clip(t / max(step_s, 1e-4), 0.0, 1.0))
            f1 = np.clip(tgt[0] * (0.85 + 0.55 * wob * sweep), 220.0, 980.0)
            f2 = np.clip(tgt[1] * (0.72 + 0.85 * wob * sweep), 620.0, 3100.0)
            atk = 1.0 - np.exp(-age / 0.0014)
            w1 = np.exp(-math.pi * 72.0 * age) * np.sin(2.0 * math.pi * f1 * age) * atk
            w2 = np.exp(-math.pi * 105.0 * age) * np.sin(2.0 * math.pi * f2 * age) * atk
            sub_hum = np.sin(2.0 * math.pi * np.cumsum(f0_curve / float(sr))) * 0.34 * b_depth
            env = np.sin(math.pi * np.clip(t / max(step_s, 1e-4), 0.0, 1.0)) ** 0.55
            seg = (0.62 * w1 + 0.38 * w2 + sub_hum) * env

        # Soft purple-brass saturation + click-free fades
        seg = np.tanh(seg * 1.35).astype(np.float32)
        fade = min(n_samp // 6, int(sr * 0.006))
        if fade > 2:
            seg[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
            seg[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
        chunks.append(seg)

    out = np.concatenate(chunks) if chunks else np.zeros(1, dtype=np.float32)
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 0.0:
        out = out * (0.82 / peak)
    wav_file = _write_wav_mono_16bit(out.astype(np.float32), out_path, sample_rate=sr)
    return {
        "wav_path": wav_file,
        "duration_s": _read_wav_duration_s(wav_file),
        "engine": "purple_beatbox",
        "beats": len(tokens),
    }


from .chimera_voice import (  # noqa: E402, F401
    CHIMERA_BACKENDS,
    CHIMERA_BODIES,
    CHIMERA_CREATURES,
    CHIMERA_MODES,
    render_chimera_vocal_wav,
    resolve_chimera_creature,
)
