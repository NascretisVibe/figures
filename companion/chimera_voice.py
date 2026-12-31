"""Lightweight Chimera-inspired physical-articulatory vocal synth (Beatbox, Speak, Sing & Bestiary).

Pure stdlib + NumPy implementation inspired by jamesondh/chimera-vocal-synth (MIT), with zero
WebGL/WASM overhead for low-end PCs, plus optional delegation to the native `chimera` Rust CLI
when installed on PATH.
"""

from __future__ import annotations

import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
import wave

import numpy as np

SAMPLE_RATE = 22050

CHIMERA_MODES: Tuple[str, ...] = ("beatbox", "speak", "sing", "creature")
CHIMERA_BODIES: Tuple[str, ...] = ("male", "female", "child")
CHIMERA_CREATURES: Tuple[str, ...] = (
    "auto",
    "songbird",
    "cat",
    "seal",
    "elephant",
    "alligator",
    "whale",
)
CHIMERA_BACKENDS: Tuple[str, ...] = ("builtin", "auto", "chimera_cli")

_BODY_PARAMS: Dict[str, Dict[str, float]] = {
    "male": {"f0_hz": 118.0, "tract_scale": 0.93},
    "female": {"f0_hz": 208.0, "tract_scale": 1.12},
    "child": {"f0_hz": 272.0, "tract_scale": 1.28},
}

_CREATURE_BY_APP: Dict[str, str] = {
    "scratch": "cat",
    "github_copilot": "cat",
    "firefox": "cat",
    "antigravity_tan": "songbird",
    "krita": "songbird",
    "pepako_puppet": "songbird",
    "gimp": "seal",
    "cachyos": "seal",
    "audacity": "whale",
    "lmms": "whale",
}

# Formant targets: (F1, F2, F3, nasal_mix)
_VOWEL_FORMANTS: Dict[str, Tuple[float, float, float, float]] = {
    "a": (730.0, 1180.0, 2500.0, 0.02),
    "ɑ": (700.0, 1100.0, 2450.0, 0.02),
    "æ": (660.0, 1720.0, 2410.0, 0.03),
    "ə": (500.0, 1500.0, 2500.0, 0.03),
    "e": (530.0, 1840.0, 2480.0, 0.02),
    "ɛ": (580.0, 1780.0, 2460.0, 0.02),
    "i": (290.0, 2290.0, 3010.0, 0.02),
    "ɪ": (390.0, 1990.0, 2550.0, 0.02),
    "o": (460.0, 880.0, 2400.0, 0.04),
    "ɔ": (570.0, 840.0, 2410.0, 0.03),
    "u": (310.0, 870.0, 2250.0, 0.04),
    "ʊ": (420.0, 1020.0, 2280.0, 0.03),
    "m": (260.0, 1100.0, 2200.0, 0.78),
    "n": (270.0, 1650.0, 2350.0, 0.75),
    "ŋ": (265.0, 1300.0, 2150.0, 0.80),
    "l": (380.0, 1250.0, 2600.0, 0.14),
    "r": (420.0, 1320.0, 1690.0, 0.06),
    "ɹ": (420.0, 1320.0, 1690.0, 0.06),
    "w": (300.0, 740.0, 2250.0, 0.05),
    "y": (280.0, 2200.0, 2980.0, 0.02),
    "j": (280.0, 2200.0, 2980.0, 0.02),
}

_MOOD_SCALES_SEMITONES: Dict[str, Tuple[int, ...]] = {
    "happy": (0, 2, 4, 7, 9, 12, 9, 7),
    "excited": (0, 4, 7, 11, 12, 14, 12, 7),
    "sleepy": (0, 2, 4, 7, 4, 2, 0, -5),
    "asleep": (0, -2, -5, -7, -5, -2, 0, 0),
    "thinking": (0, 2, 3, 7, 9, 7, 5, 2),
    "alert": (0, 3, 5, 7, 10, 7, 3, 0),
    "idle": (0, 2, 4, 7, 4, 7, 9, 7),
}


def resolve_chimera_creature(creature: str = "auto", app_id: str = "") -> str:
    """Resolve ``creature='auto'`` to a fitting Chimera Bestiary voice for ``app_id``."""
    clean_c = str(creature or "auto").strip().lower()
    if clean_c in CHIMERA_CREATURES and clean_c != "auto":
        return clean_c
    clean_a = str(app_id or "").strip().lower()
    if clean_a in _CREATURE_BY_APP:
        return _CREATURE_BY_APP[clean_a]
    if clean_a.startswith("kde_"):
        return "alligator"
    if clean_a.startswith("antigravity"):
        return "songbird"
    return "songbird"


def _fft_bandpass(x: np.ndarray, f_lo: float, f_hi: float, sr: int) -> np.ndarray:
    """Fast vectorized FFT-domain cosine-tapered bandpass filter (zero Python loops)."""
    n = int(x.size)
    if n < 8:
        return x.astype(np.float32)
    freqs = np.fft.rfftfreq(n, d=1.0 / float(sr))
    lo = max(20.0, float(f_lo))
    hi = min(sr * 0.48, max(lo + 30.0, float(f_hi)))
    edge = max(40.0, (hi - lo) * 0.20)
    mask = np.zeros_like(freqs, dtype=np.float32)
    in_pass = (freqs >= lo) & (freqs <= hi)
    mask[in_pass] = 1.0
    rise = (freqs >= max(0.0, lo - edge)) & (freqs < lo)
    if np.any(rise):
        mask[rise] = 0.5 * (1.0 - np.cos(math.pi * (freqs[rise] - (lo - edge)) / edge))
    fall = (freqs > hi) & (freqs <= min(sr * 0.5, hi + edge))
    if np.any(fall):
        mask[fall] = 0.5 * (1.0 + np.cos(math.pi * (freqs[fall] - hi) / edge))
    spec = np.fft.rfft(x.astype(np.float32))
    return np.fft.irfft(spec * mask, n=n).astype(np.float32)


def _fof_formants(
    f0_curve: np.ndarray,
    f1: np.ndarray,
    f2: np.ndarray,
    f3: np.ndarray,
    sr: int,
    nasal: Any = 0.0,
) -> np.ndarray:
    """Glottal-synchronous Formant-Wave-Function (FOF) vocal-tract synthesis."""
    safe_f0 = np.clip(f0_curve.astype(np.float32), 45.0, 900.0)
    phase = np.cumsum(safe_f0 / float(sr)) % 1.0
    age = phase / safe_f0
    atk = 1.0 - np.exp(-age / 0.0012)
    w1 = np.exp(-math.pi * 78.0 * age) * np.sin(2.0 * math.pi * f1 * age) * atk
    w2 = np.exp(-math.pi * 112.0 * age) * np.sin(2.0 * math.pi * f2 * age) * atk
    w3 = np.exp(-math.pi * 165.0 * age) * np.sin(2.0 * math.pi * f3 * age) * atk
    wn = np.exp(-math.pi * 88.0 * age) * np.sin(2.0 * math.pi * 265.0 * age) * atk
    return (0.54 * w1 + 0.30 * w2 + 0.14 * w3 + 0.28 * nasal * wn).astype(np.float32)


def _soft_clip_and_fade(sig: np.ndarray, sr: int, fade_ms: float = 6.0, drive: float = 1.15) -> np.ndarray:
    out = np.nan_to_num(sig.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0)
    if out.size == 0:
        return np.zeros(1, dtype=np.float32)
    out = np.tanh(out * float(drive)).astype(np.float32)
    fade = min(out.size // 6, max(2, int(round(sr * (fade_ms / 1000.0)))))
    if fade > 2:
        out[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        out[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return out


def _write_mono_wav16(sig: np.ndarray, out_path: Path, sr: int) -> Tuple[Path, float]:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    clean = np.nan_to_num(sig.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0)
    peak = float(np.max(np.abs(clean))) if clean.size else 0.0
    if peak > 1e-6:
        clean = clean * (0.84 / peak)
    pcm = np.clip(np.rint(clean * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sr))
        wf.writeframes(pcm.tobytes())
    return out, round(float(pcm.size) / float(sr), 4)


def _synth_chimera_beatbox(
    text: str,
    sr: int,
    pitch: float,
    speed: float,
    mood: str,
    body_cfg: Dict[str, float],
    tempo_bpm: float,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Articulatory mouth-drum beatbox: kicks, K/PF snares, hats, lip rolls, breath hums & chops."""
    clean = " ".join((text or "").split()).lower() or "boots and cats wub"
    bpm = max(70.0, min(180.0, float(tempo_bpm or 112.0)))
    step_base = max(0.065, min(0.24, (60.0 / bpm) * 0.5 / max(0.55, speed)))
    t_scale = float(body_cfg["tract_scale"])
    mood_mul = {"happy": 1.07, "alert": 1.12, "sleepy": 0.84, "asleep": 0.78}.get(mood, 1.0)
    rng = np.random.default_rng((sum(ord(c) for c in clean) % 65521) + 101)

    tokens: List[Tuple[str, str]] = []
    for ch in clean[:64]:
        if ch in "bp":
            tokens.append(("kick", ch))
        elif ch in "kcq":
            tokens.append(("k_snare", ch))
        elif ch in "fv":
            tokens.append(("pf_snare", ch))
        elif ch in "td":
            tokens.append(("hat_closed", ch))
        elif ch in "szx":
            tokens.append(("hat_open", ch))
        elif ch in "wrgl":
            tokens.append(("lip_roll", ch))
        elif ch in "hmn":
            tokens.append(("breath_hum", ch))
        elif ch in "aeiouyj":
            tokens.append(("vocal_chop", ch))
        elif ch in " ,.!?;:":
            tokens.append(("rest", ch))
    if not tokens:
        tokens = [("kick", "b"), ("hat_closed", "t"), ("k_snare", "k"), ("lip_roll", "w")]
    tokens = tokens[:36]

    segs: List[np.ndarray] = []
    for idx, (kind, ch) in enumerate(tokens):
        dur = step_base * (1.25 if kind in ("lip_roll", "hat_open") else (0.72 if kind == "rest" else 1.0))
        n = max(128, int(round(dur * sr)))
        t = np.arange(n, dtype=np.float32) / float(sr)

        if kind == "rest":
            segs.append(np.zeros(max(96, int(n * 0.58)), dtype=np.float32))
            continue
        if kind == "kick":
            # Bilabial pop transient + steep exponential sub drop (155 -> 44 Hz) + chest body
            f_inst = (44.0 + 114.0 * np.exp(-t * 38.0)) * max(0.75, min(1.35, pitch * 0.95))
            sub = np.sin(2.0 * math.pi * np.cumsum(f_inst / float(sr))) * np.exp(-t * 15.0)
            pop = _fft_bandpass(rng.normal(0.0, 0.95, n).astype(np.float32), 180.0, 560.0, sr) * np.exp(-t * 110.0)
            chest = np.sin(2.0 * math.pi * 92.0 * t) * np.exp(-t * 24.0) * 0.35
            seg = 0.92 * sub + 0.58 * pop + chest
        elif kind == "k_snare":
            # Velar rimshot click + dual palatal snap bursts (1.8 kHz & 3.6 kHz)
            nz = rng.normal(0.0, 1.0, n).astype(np.float32)
            rim = _fft_bandpass(nz, 1450.0, 2250.0, sr) * np.exp(-t * 48.0)
            snap = _fft_bandpass(nz, 3000.0, 4400.0, sr) * np.exp(-t * 62.0)
            click = np.sin(2.0 * math.pi * (240.0 * pitch) * np.exp(-t * 25.0) * t) * np.exp(-t * 80.0) * 0.5
            seg = 0.85 * rim + 0.72 * snap + click
        elif kind == "pf_snare":
            # Bilabial lip pop + tight labiodental fricative burst (2.4..5.5 kHz)
            nz = rng.normal(0.0, 0.95, n).astype(np.float32)
            pop = _fft_bandpass(nz, 220.0, 720.0, sr) * np.exp(-t * 120.0)
            burst = _fft_bandpass(nz, 2400.0, 5500.0, sr) * np.exp(-t * 34.0)
            seg = 0.65 * pop + 0.88 * burst
        elif kind == "hat_closed":
            # Crisp alveolar tongue-tip click + sharp 25ms high sibilance
            nz = rng.normal(0.0, 0.9, n).astype(np.float32)
            sib = _fft_bandpass(nz, 6200.0, 9500.0, sr) * np.exp(-t * 72.0)
            tick = _fft_bandpass(nz, 2800.0, 4800.0, sr) * np.exp(-t * 150.0) * 0.45
            seg = 0.95 * sib + tick
        elif kind == "hat_open":
            # Sustained dental fricative shimmer (~110 ms decay feel)
            nz = rng.normal(0.0, 0.85, n).astype(np.float32)
            seg = _fft_bandpass(nz, 5400.0, 9200.0, sr) * np.exp(-t * 16.0) * 0.82
        elif kind == "lip_roll":
            # Signature loose-lip sub-bass roll (24..30 Hz AM flutter on 60..82 Hz throat-bass)
            base_f0 = (62.0 + 18.0 * ((idx + ord(ch)) % 3) * 0.5) * max(0.75, min(1.3, pitch * 0.95))
            flutter_hz = 24.0 + 6.0 * (idx % 2)
            flutter = 0.42 + 0.58 * (0.5 + 0.5 * np.sin(2.0 * math.pi * flutter_hz * t))
            f0_c = np.full(n, base_f0, dtype=np.float32) * (1.0 + 0.09 * np.sin(2.0 * math.pi * 7.0 * t))
            sweep = np.sin(math.pi * np.linspace(0.0, 1.0, n, dtype=np.float32))
            f1 = np.full(n, 310.0 * t_scale, dtype=np.float32) + 280.0 * sweep
            f2 = np.full(n, 820.0 * t_scale, dtype=np.float32) + 640.0 * sweep
            f3 = np.full(n, 2300.0 * t_scale, dtype=np.float32)
            sub = np.sin(2.0 * math.pi * np.cumsum(f0_c / float(sr))) * 0.52
            seg = (_fof_formants(f0_c, f1, f2, f3, sr, nasal=0.1) * 0.72 + sub) * flutter
        elif kind == "breath_hum":
            nz = rng.normal(0.0, 0.35, n).astype(np.float32)
            air = _fft_bandpass(nz, 900.0, 3200.0, sr) * np.exp(-t * 20.0)
            hum = np.sin(2.0 * math.pi * (88.0 * pitch * mood_mul) * t) * np.exp(-t * 14.0) * 0.38
            seg = hum + air * 0.55
        else:
            # Crisp short vocal-tract formant stab synced to the pocket
            notes = (110.0, 130.81, 146.83, 164.81, 196.0)
            f0_v = notes[(ord(ch) + idx) % len(notes)] * max(0.7, min(1.5, pitch)) * mood_mul
            f1_t, f2_t, f3_t, nm = _VOWEL_FORMANTS.get(ch, (540.0, 1420.0, 2450.0, 0.05))
            f0_c = np.full(n, f0_v, dtype=np.float32)
            seg = _fof_formants(
                f0_c,
                np.full(n, f1_t * t_scale, dtype=np.float32),
                np.full(n, f2_t * t_scale, dtype=np.float32),
                np.full(n, f3_t * t_scale, dtype=np.float32),
                sr,
                nasal=nm,
            ) * np.exp(-t * 18.0)

        segs.append(_soft_clip_and_fade(seg, sr, fade_ms=3.0, drive=1.45))

    return np.concatenate(segs) if segs else np.zeros(1, dtype=np.float32), {"tokens": len(tokens)}


def _text_to_phone_stream(text: str, use_ipa: bool = True) -> List[str]:
    clean = " ".join((text or "").split())
    if not clean:
        return ["h", "a", "i"]
    if use_ipa:
        try:
            from companion.voice_engines import english_to_ipa

            ipa = str(english_to_ipa(clean) or "").strip()
            if ipa:
                out: List[str] = []
                for ch in ipa:
                    if ch in "ˈˌː͡‿":
                        continue
                    if ch == " ":
                        out.append("_")
                    else:
                        out.append(ch.lower())
                if out:
                    return out[:80]
        except Exception:
            pass
    # Compact digraph G2P fallback
    low = clean.lower()
    out = []
    i = 0
    digraphs = {"sh": "ʃ", "ch": "tʃ", "th": "θ", "ng": "ŋ", "ph": "f", "ee": "i", "oo": "u", "ai": "e", "ou": "o"}
    while i < len(low) and len(out) < 80:
        pair = low[i : i + 2]
        if pair in digraphs:
            tok = digraphs[pair]
            if tok == "tʃ":
                out.extend(["t", "ʃ"])
            else:
                out.append(tok)
            i += 2
            continue
        ch = low[i]
        if ch.isalpha():
            out.append(ch)
        elif ch in " ,.!?;:":
            out.append("_")
        i += 1
    return out or ["a"]


def _synth_chimera_speak(
    text: str,
    sr: int,
    pitch: float,
    speed: float,
    mood: str,
    body_cfg: Dict[str, float],
    tract_scale: float,
    vibrato: float,
    use_ipa: bool,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Articulatory phoneme synthesis: stop closures, release bursts, fricatives, nasals & FOF vowels."""
    is_q = "?" in (text or "")
    phones = _text_to_phone_stream(text, use_ipa=use_ipa)
    t_scale = float(body_cfg["tract_scale"]) * max(0.7, min(1.4, float(tract_scale or 1.0)))
    mood_mul = {"happy": 1.12, "alert": 1.15, "sleepy": 0.85, "asleep": 0.78}.get(mood, 1.0)
    base_f0_hz = float(body_cfg["f0_hz"]) * max(0.55, min(2.0, pitch)) * mood_mul
    rng = np.random.default_rng((sum(ord(p) for p in phones) % 65521) + 7)
    dur_scale = 1.0 / max(0.55, min(2.2, speed))

    segs: List[np.ndarray] = []
    stops = {"p": (600, 1400, False), "b": (400, 1200, True), "t": (2800, 4800, False), "d": (2200, 4200, True), "k": (1400, 2600, False), "g": (1200, 2400, True), "ɡ": (1200, 2400, True)}
    fric_bands = {"s": (4800, 8800, False), "z": (4200, 8200, True), "ʃ": (2200, 4600, False), "ʒ": (2000, 4200, True), "f": (2000, 6200, False), "v": (1800, 5600, True), "θ": (2800, 6800, False), "ð": (2400, 6000, True), "h": (800, 3200, False)}

    total_p = max(1, len(phones))
    for idx, ph in enumerate(phones):
        pos = idx / float(total_p)
        decl = 1.0 - 0.14 * pos + (0.28 * max(0.0, pos - 0.68) / 0.32 if is_q else 0.0)
        f0_loc = base_f0_hz * decl
        if ph == "_":
            segs.append(np.zeros(max(64, int(round(0.055 * dur_scale * sr))), dtype=np.float32))
            continue
        if ph in stops:
            lo, hi, voiced = stops[ph]
            gap_n = max(64, int(round(0.032 * dur_scale * sr)))
            burst_n = max(64, int(round(0.018 * dur_scale * sr)))
            gap = np.sin(2.0 * math.pi * f0_loc * (np.arange(gap_n) / float(sr))) * 0.08 if voiced else np.zeros(gap_n, dtype=np.float32)
            bt = np.arange(burst_n, dtype=np.float32) / float(sr)
            burst = _fft_bandpass(rng.normal(0.0, 0.9, burst_n).astype(np.float32), lo, hi, sr) * np.exp(-bt * 95.0)
            if voiced:
                burst += np.sin(2.0 * math.pi * f0_loc * bt) * 0.25
            segs.append(gap.astype(np.float32))
            segs.append(_soft_clip_and_fade(burst, sr, fade_ms=2.0))
        elif ph in fric_bands:
            lo, hi, voiced = fric_bands[ph]
            n = max(128, int(round(0.068 * dur_scale * sr)))
            t = np.arange(n, dtype=np.float32) / float(sr)
            env = np.maximum(0.0, np.sin(math.pi * np.linspace(0.0, 1.0, n, dtype=np.float32))) ** 0.5
            noise = _fft_bandpass(rng.normal(0.0, 0.72, n).astype(np.float32), lo, hi, sr) * env
            if voiced:
                noise += _fof_formants(
                    np.full(n, f0_loc, dtype=np.float32),
                    np.full(n, 320.0 * t_scale, dtype=np.float32),
                    np.full(n, 1500.0 * t_scale, dtype=np.float32),
                    np.full(n, 2400.0 * t_scale, dtype=np.float32),
                    sr,
                ) * 0.42 * env
            segs.append(_soft_clip_and_fade(noise, sr, fade_ms=4.0))
        else:
            f1_t, f2_t, f3_t, nm = _VOWEL_FORMANTS.get(ph, _VOWEL_FORMANTS["ə"])
            n = max(160, int(round(0.088 * dur_scale * sr)))
            t = np.arange(n, dtype=np.float32) / float(sr)
            f0_c = f0_loc * (1.0 + 0.035 * max(0.0, min(1.0, vibrato)) * np.sin(2.0 * math.pi * 5.3 * t))
            env = np.maximum(0.0, np.sin(math.pi * np.linspace(0.0, 1.0, n, dtype=np.float32))) ** 0.42
            seg = _fof_formants(
                f0_c,
                np.full(n, min(1250.0, f1_t * t_scale), dtype=np.float32),
                np.full(n, min(3600.0, f2_t * t_scale), dtype=np.float32),
                np.full(n, min(4600.0, f3_t * t_scale), dtype=np.float32),
                sr,
                nasal=nm,
            ) * env
            segs.append(_soft_clip_and_fade(seg, sr, fade_ms=5.0))

    return np.concatenate(segs) if segs else np.zeros(1, dtype=np.float32), {"phonemes": len(phones)}


def _split_syllables(text: str) -> List[str]:
    clean = " ".join((text or "").split())
    words = re.findall(r"[A-Za-z]+", clean)
    sylls: List[str] = []
    for wd in words:
        parts = re.findall(r"[^aeiouy]*[aeiouy]+(?:[^aeiouy](?![aeiouy]))?", wd.lower())
        sylls.extend(parts or [wd.lower()])
    return (sylls or ["la", "la", "la"])[:18]


def _synth_chimera_sing(
    text: str,
    sr: int,
    pitch: float,
    speed: float,
    mood: str,
    body_cfg: Dict[str, float],
    tract_scale: float,
    vibrato: float,
    tempo_bpm: float,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Sing syllables along a mood-picked musical contour with legato glides and vibrato."""
    sylls = _split_syllables(text)
    scale = _MOOD_SCALES_SEMITONES.get(mood, _MOOD_SCALES_SEMITONES["idle"])
    t_scale = float(body_cfg["tract_scale"]) * max(0.7, min(1.4, float(tract_scale or 1.0)))
    base_hz = float(body_cfg["f0_hz"]) * max(0.55, min(2.0, pitch))
    bpm = max(70.0, min(180.0, float(tempo_bpm or 112.0)))
    beat_s = max(0.14, min(0.55, (60.0 / bpm) * 0.75 / max(0.55, speed)))
    vib_depth = max(0.0, min(1.0, float(vibrato if vibrato is not None else 0.35)))
    rng = np.random.default_rng((sum(ord(c) for s in sylls for c in s) % 65521) + 33)

    segs: List[np.ndarray] = []
    prev_hz = base_hz
    for idx, syl in enumerate(sylls):
        semi = scale[idx % len(scale)]
        tgt_hz = base_hz * (2.0 ** (semi / 12.0))
        # Optional brief leading consonant burst before vowel nucleus
        m_v = re.search(r"[aeiouy]", syl)
        onset = syl[: m_v.start()] if m_v else ""
        vch = m_v.group(0) if m_v else "a"
        if onset:
            cn = max(64, int(round(0.032 * sr)))
            ct = np.arange(cn, dtype=np.float32) / float(sr)
            c_seg = _fft_bandpass(rng.normal(0.0, 0.55, cn).astype(np.float32), 1400.0, 5200.0, sr) * np.exp(-ct * 55.0)
            segs.append(c_seg.astype(np.float32))
        n = max(256, int(round(beat_s * sr)))
        t = np.arange(n, dtype=np.float32) / float(sr)
        glide = np.minimum(1.0, t / max(0.045, beat_s * 0.25))
        f0_c = (prev_hz + (tgt_hz - prev_hz) * glide) * (1.0 + 0.045 * vib_depth * np.sin(2.0 * math.pi * 5.5 * t) * glide)
        prev_hz = tgt_hz
        f1_t, f2_t, f3_t, nm = _VOWEL_FORMANTS.get(vch, _VOWEL_FORMANTS["a"])
        env = np.maximum(0.0, np.sin(math.pi * np.linspace(0.0, 1.0, n, dtype=np.float32))) ** 0.35
        seg = _fof_formants(
            f0_c,
            np.full(n, min(1250.0, f1_t * t_scale), dtype=np.float32),
            np.full(n, min(3600.0, f2_t * t_scale), dtype=np.float32),
            np.full(n, min(4600.0, f3_t * t_scale), dtype=np.float32),
            sr,
            nasal=nm,
        ) * env
        segs.append(_soft_clip_and_fade(seg, sr, fade_ms=8.0))

    return np.concatenate(segs) if segs else np.zeros(1, dtype=np.float32), {"syllables": len(sylls)}


def _synth_chimera_creature(
    text: str,
    sr: int,
    pitch: float,
    speed: float,
    mood: str,
    creature_id: str,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Synthesize Chimera Bestiary voices: songbird, cat, seal, elephant, alligator, whale."""
    clean = " ".join((text or "").split()) or "chirp"
    word_count = max(1, min(6, len(clean.split())))
    dur_mul = 1.0 / max(0.6, min(2.0, speed))
    rng = np.random.default_rng((sum(ord(c) for c in clean) % 65521) + 9)
    p_mul = max(0.55, min(1.9, pitch))
    segs: List[np.ndarray] = []

    if creature_id == "songbird":
        # Dual-voice syrinx: coupled FM/AM harmonic whistles & rapid trills
        for i in range(max(2, word_count + 1)):
            n = max(256, int(round((0.11 + 0.04 * (i % 2)) * dur_mul * sr)))
            t = np.arange(n, dtype=np.float32) / float(sr)
            u = t / max(1e-4, t[-1])
            f_a = (2100.0 + 1450.0 * np.sin(math.pi * u) + 320.0 * np.sin(2.0 * math.pi * 24.0 * t)) * p_mul
            f_b = (2950.0 - 980.0 * u + 260.0 * np.cos(2.0 * math.pi * 19.0 * t)) * p_mul
            va = np.sin(2.0 * math.pi * np.cumsum(f_a / float(sr)))
            vb = np.sin(2.0 * math.pi * np.cumsum(f_b / float(sr))) * 0.55
            env = np.maximum(0.0, np.sin(math.pi * u)) ** 0.7
            segs.append(_soft_clip_and_fade((va + vb) * env, sr, fade_ms=5.0))
            segs.append(np.zeros(int(0.04 * dur_mul * sr), dtype=np.float32))
    elif creature_id == "cat":
        # Arched pitch-gliding meow + 26 Hz pulse-modulated breathy purr
        n_m = max(512, int(round(0.42 * dur_mul * sr)))
        tm = np.arange(n_m, dtype=np.float32) / float(sr)
        um = tm / max(1e-4, tm[-1])
        f0_m = (320.0 + 360.0 * np.maximum(0.0, np.sin(math.pi * um)) ** 0.85) * p_mul
        f1 = 520.0 + 480.0 * np.sin(math.pi * um)
        f2 = 1650.0 + 620.0 * np.cos(math.pi * um * 0.8)
        env_m = np.maximum(0.0, np.sin(math.pi * um)) ** 0.55
        meow = _fof_formants(f0_m, f1, f2, np.full(n_m, 2900.0, dtype=np.float32), sr, nasal=0.18) * env_m
        segs.append(_soft_clip_and_fade(meow, sr, fade_ms=8.0))
        segs.append(np.zeros(int(0.05 * sr), dtype=np.float32))
        n_p = max(512, int(round(0.38 * dur_mul * sr)))
        tp = np.arange(n_p, dtype=np.float32) / float(sr)
        purr_mod = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(2.0 * math.pi * 26.0 * tp))
        purr_nz = _fft_bandpass(rng.normal(0.0, 0.5, n_p).astype(np.float32), 60.0, 320.0, sr)
        purr = (np.sin(2.0 * math.pi * (54.0 * p_mul) * tp) * 0.5 + purr_nz) * purr_mod * np.sin(math.pi * tp / max(1e-4, tp[-1]))
        segs.append(_soft_clip_and_fade(purr, sr, fade_ms=10.0))
    elif creature_id == "seal":
        # Nasalized low bark (110..175 Hz) with subharmonic vocal-fold wobble
        for i in range(max(2, min(4, word_count))):
            n = max(256, int(round(0.18 * dur_mul * sr)))
            t = np.arange(n, dtype=np.float32) / float(sr)
            u = t / max(1e-4, t[-1])
            f0 = (165.0 - 52.0 * u + 12.0 * np.sin(2.0 * math.pi * 16.0 * t)) * p_mul
            f1 = np.full(n, 480.0 + 180.0 * (1.0 - u), dtype=np.float32)
            f2 = np.full(n, 1180.0, dtype=np.float32)
            sub = np.sin(2.0 * math.pi * np.cumsum((f0 * 0.5) / float(sr))) * 0.4
            bark = (_fof_formants(f0, f1, f2, np.full(n, 2100.0, dtype=np.float32), sr, nasal=0.55) + sub)
            segs.append(_soft_clip_and_fade(bark * (np.maximum(0.0, np.sin(math.pi * u)) ** 0.5), sr, fade_ms=5.0, drive=1.5))
            segs.append(np.zeros(int(0.07 * dur_mul * sr), dtype=np.float32))
    elif creature_id == "elephant":
        # High-pressure brassy nasal trumpet sweep (280 -> 640 -> 340 Hz) + flutter
        n = max(512, int(round(0.68 * dur_mul * sr)))
        t = np.arange(n, dtype=np.float32) / float(sr)
        u = t / max(1e-4, t[-1])
        contour = np.interp(u, [0.0, 0.25, 0.65, 1.0], [280.0, 640.0, 560.0, 340.0]) * p_mul
        flutter = 1.0 + 0.08 * np.sin(2.0 * math.pi * 34.0 * t)
        f0 = contour * flutter
        ph = np.cumsum(f0 / float(sr))
        brass = (np.sin(2.0 * math.pi * ph) + 0.65 * np.sin(4.0 * math.pi * ph) + 0.42 * np.sin(6.0 * math.pi * ph))
        air = _fft_bandpass(rng.normal(0.0, 0.35, n).astype(np.float32), 600.0, 2600.0, sr)
        env = np.maximum(0.0, np.sin(math.pi * u)) ** 0.4
        segs.append(_soft_clip_and_fade((brass * 0.55 + air * 0.5) * env, sr, fade_ms=12.0, drive=1.8))
    elif creature_id == "alligator":
        # Deep 48..75 Hz resonant body bellow with low harmonic rasp
        n = max(512, int(round(0.76 * dur_mul * sr)))
        t = np.arange(n, dtype=np.float32) / float(sr)
        u = t / max(1e-4, t[-1])
        f0 = (68.0 - 19.0 * u + 4.0 * np.sin(2.0 * math.pi * 11.0 * t)) * max(0.7, min(1.3, p_mul))
        ph = np.cumsum(f0 / float(sr))
        bellow = np.sin(2.0 * math.pi * ph) + 0.55 * np.sin(4.0 * math.pi * ph)
        rasp = _fft_bandpass(rng.normal(0.0, 0.55, n).astype(np.float32), 90.0, 420.0, sr)
        env = np.maximum(0.0, np.sin(math.pi * u)) ** 0.45
        segs.append(_soft_clip_and_fade((bellow * 0.72 + rasp * 0.6) * env, sr, fade_ms=14.0, drive=1.7))
    else:
        # Sperm whale Dominica-style echolocation click coda (3+1 / 5R impulses) + creak
        coda_gaps = (0.14, 0.14, 0.24, 0.09, 0.09, 0.19)
        for gap_s in coda_gaps[: max(4, min(6, word_count + 2))]:
            n_c = max(64, int(round(0.032 * sr)))
            tc = np.arange(n_c, dtype=np.float32) / float(sr)
            imp = rng.normal(0.0, 1.0, n_c).astype(np.float32) * np.exp(-tc * 210.0)
            click = _fft_bandpass(imp, 1200.0, 7500.0, sr) + np.sin(2.0 * math.pi * 2400.0 * tc) * np.exp(-tc * 240.0) * 0.5
            segs.append(_soft_clip_and_fade(click, sr, fade_ms=1.5, drive=1.6))
            segs.append(np.zeros(int(gap_s * dur_mul * sr), dtype=np.float32))

    return np.concatenate(segs) if segs else np.zeros(1, dtype=np.float32), {"creature": creature_id}


def _try_render_via_chimera_cli(
    text: str,
    out_path: Path,
    chimera_mode: str,
    body: str,
    creature: str,
    tempo_bpm: float,
    chimera_bin: Optional[str] = None,
    timeout_s: float = 10.0,
    cli_runner: Optional[Callable[..., Any]] = None,
) -> Optional[Path]:
    """Optionally delegate synthesis to the native `chimera` Rust CLI if available."""
    exe = chimera_bin or shutil.which("chimera")
    if not exe:
        return None
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    run_fn = cli_runner or subprocess.run
    clean_text = " ".join((text or "").split()) or "hello"
    try:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            stem = str(td_path / "out")
            if chimera_mode == "speak":
                cmd = [exe, "render", "text", stem, clean_text, body]
            elif chimera_mode == "beatbox":
                cmd = [exe, "render", "beatbox", str(td_path), "boom-bap", body, str(int(round(tempo_bpm))), "1"]
            elif chimera_mode == "creature":
                cmd = [exe, "render", "creature", creature, str(td_path)]
            else:
                return None
            proc = run_fn(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
            if getattr(proc, "returncode", 1) != 0:
                return None
            wavs = sorted(td_path.glob("*.wav"), key=lambda p: p.stat().st_size, reverse=True)
            if not wavs or wavs[0].stat().st_size < 128:
                return None
            shutil.copy2(wavs[0], target)
            return target
    except (OSError, subprocess.SubprocessError):
        return None


def render_chimera_vocal_wav(
    text: str,
    out_path: Path | str,
    pitch: float = 1.0,
    speed: float = 1.0,
    mood: str = "idle",
    chimera_mode: str = "beatbox",
    body: str = "female",
    creature: str = "auto",
    tempo_bpm: float = 112.0,
    vibrato: float = 0.35,
    tract_scale: float = 1.0,
    backend: str = "builtin",
    app_id: str = "",
    use_ipa: bool = True,
    sample_rate: int = SAMPLE_RATE,
    cli_runner: Optional[Callable[..., Any]] = None,
    chimera_bin: Optional[str] = None,
) -> Dict[str, Any]:
    """Render a Chimera Vocal Synth WAV via lightweight built-in NumPy DSP or optional native CLI."""
    mode = str(chimera_mode or "beatbox").strip().lower()
    if mode not in CHIMERA_MODES:
        mode = "beatbox"
    body_id = str(body or "female").strip().lower()
    if body_id not in CHIMERA_BODIES:
        body_id = "female"
    body_cfg = _BODY_PARAMS[body_id]
    resolved_creature = resolve_chimera_creature(creature, app_id=app_id)
    req_backend = str(backend or "builtin").strip().lower()
    if req_backend not in CHIMERA_BACKENDS:
        req_backend = "builtin"
    out_file = Path(out_path)
    sr = max(16000, int(sample_rate or SAMPLE_RATE))

    if req_backend in ("auto", "chimera_cli"):
        cli_wav = _try_render_via_chimera_cli(
            text=text,
            out_path=out_file,
            chimera_mode=mode,
            body=body_id,
            creature=resolved_creature,
            tempo_bpm=tempo_bpm,
            chimera_bin=chimera_bin,
            cli_runner=cli_runner,
        )
        if cli_wav is not None and cli_wav.is_file():
            dur_s = 0.0
            try:
                with wave.open(str(cli_wav), "rb") as wf:
                    dur_s = round(wf.getnframes() / float(max(1, wf.getframerate())), 4)
            except (OSError, wave.Error):
                dur_s = 0.0
            return {
                "wav_path": cli_wav,
                "duration_s": dur_s,
                "engine": f"chimera_{mode}",
                "mode": mode,
                "body": body_id,
                "creature": resolved_creature,
                "backend": "chimera_cli",
            }

    if mode == "beatbox":
        sig, extra = _synth_chimera_beatbox(text, sr, pitch, speed, mood, body_cfg, tempo_bpm)
    elif mode == "speak":
        sig, extra = _synth_chimera_speak(text, sr, pitch, speed, mood, body_cfg, tract_scale, vibrato, use_ipa)
    elif mode == "sing":
        sig, extra = _synth_chimera_sing(text, sr, pitch, speed, mood, body_cfg, tract_scale, vibrato, tempo_bpm)
    else:
        sig, extra = _synth_chimera_creature(text, sr, pitch, speed, mood, resolved_creature)

    wav_path, dur_s = _write_mono_wav16(sig, out_file, sr)
    res: Dict[str, Any] = {
        "wav_path": wav_path,
        "duration_s": dur_s,
        "engine": f"chimera_{mode}",
        "mode": mode,
        "body": body_id,
        "creature": resolved_creature,
        "backend": "builtin",
    }
    res.update(extra)
    return res
