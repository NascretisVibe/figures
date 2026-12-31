"""Gibberish text-to-cadence controller, Animalese banks, AKWF wavetable synth, and FFmpeg micro-chopper."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import shutil
import subprocess
from typing import Dict, List, Optional, Sequence, Tuple
import wave

import numpy as np

from .rooms import AUDIO_EXTENSIONS, DEFAULT_ROOMS_DIR, sanitize_room_id

SAMPLE_RATE = 22050

VOICE_MODES = (
    "auto",
    "animalese",
    "animalese_js",
    "samuel",
    "utau",
    "gibberlink",
    "bytebeat",
    "tracker_mod",
    "gemini_tts",
    "dandy",
    "music_snippets",
    "oscilloscope_synth",
    "fm_chiptune",
    "klatt_vocoder",
    "purple_beatbox",
    "chimera",
    "wavetable",
    "microchop",
    "synth",
)
VOICE_MODE_LABELS = {
    "auto": "Auto (Best Match)",
    "animalese": "Animalese (a-z Letter Bank)",
    "animalese_js": "Animalese.js (Classic Pitch Synth)",
    "samuel": "Samuel (Pink Trombone Tract)",
    "utau": "OpenUTAU / CV Voicebank",
    "gibberlink": "GibberLink (Real FSK)",
    "bytebeat": "Bytebeat Formula Synth",
    "tracker_mod": "Tracker MOD / XM / S3M",
    "gemini_tts": "Gemini 3.8 TTS (Cloud)",
    "dandy": "Dandy Filler-Word Bank",
    "music_snippets": "Music Snippets (Multi-Genre)",
    "oscilloscope_synth": "Oscilloscope Vocal Synth (XY Lissajous)",
    "fm_chiptune": "FM 2-Op Chiptune Babble",
    "klatt_vocoder": "Klatt Formant Vocoder",
    "purple_beatbox": "Purple Trombone Beatbox",
    "chimera": "Chimera Vocal Synth (Beatbox / Speak / Sing / Bestiary)",
    "wavetable": "AKWF Wavetable Cadence",
    "microchop": "Micro-Chop SFX Clips",
    "synth": "Procedural Synth Blips",
}

SPEECH_CADENCE_MODES = ("letter", "syllable", "word", "stinger")
SPEECH_CADENCE_LABELS = {
    "letter": "Classic Letter (Every Char / Stride)",
    "syllable": "Syllable Smooth (Default)",
    "word": "Word Beats (1 Chirp / Word)",
    "stinger": "Phrase Stinger (1-3 Chirps)",
}


def apply_cadence_to_speech_text(text: str, cadence: str = "syllable") -> str:
    """Condense text into syllable, word, or 1-3 chirp phrase stinger units for voice synths."""
    raw = str(text or "")
    cad = str(cadence or "letter").strip().lower()
    if cad == "letter" or cad not in SPEECH_CADENCE_MODES:
        return raw
    clean = " ".join(raw.split())
    if not clean:
        return ""
    tokens = re.findall(r"[A-Za-z0-9]+|[,.!?;:]+", clean)
    if not tokens:
        return ""

    if cad == "stinger":
        words = [t for t in tokens if t[0].isalnum()]
        if not words:
            return ""
        n = 1 if len(clean) <= 18 else (2 if len(clean) <= 55 else 3)
        picks: List[str] = []
        if len(words) <= n:
            chosen_words = words
        elif n == 2:
            chosen_words = [words[0], words[-1]]
        else:
            chosen_words = [words[0], words[len(words) // 2], words[-1]]
        for wd in chosen_words:
            v = re.search(r"[aeiouyAEIOUY]", wd)
            picks.append((v.group(0) if v else wd[0]).lower())
        tail = ""
        if "?" in clean[-6:]:
            tail = "?"
        elif "!" in clean[-6:]:
            tail = "!"
        return " ".join(picks) + tail

    out_parts: List[str] = []
    for tok in tokens:
        if not tok[0].isalnum():
            if out_parts:
                out_parts[-1] = out_parts[-1] + tok[0]
            continue
        if cad == "word":
            v = re.search(r"[aeiouyAEIOUY]", tok)
            out_parts.append((v.group(0) if v else tok[0]).lower())
        else:
            # syllable: vowel-cluster nuclei (max 3 per word to keep cadence crisp & bouncy)
            nuc = [m.group(0)[0].lower() for m in re.finditer(r"[aeiouyAEIOUY]+", tok)]
            if not nuc:
                nuc = [tok[0].lower()]
            out_parts.append("".join(nuc[:3]))
    return " ".join(out_parts)


def format_collapsible_bubble_text(
    text: str,
    max_chars: int = 160,
    max_lines: int = 3,
) -> Dict[str, object]:
    """Return preview & full text metadata so long bubbles stay compact & collapsible."""
    clean = str(text or "").strip()
    if not clean:
        return {"collapsible": False, "preview": "", "full": "", "hidden_lines": 0}
    lines = [ln for ln in clean.splitlines() if ln.strip()]
    too_many_lines = len(lines) > max(1, int(max_lines))
    too_long = len(clean) > max(40, int(max_chars))
    if not too_many_lines and not too_long:
        return {"collapsible": False, "preview": clean, "full": clean, "hidden_lines": 0}
    if too_many_lines:
        head_lines = lines[: max(1, int(max_lines))]
        preview = "\n".join(head_lines)
        if len(preview) > int(max_chars):
            preview = preview[: int(max_chars) - 1].rstrip() + "…"
        else:
            preview = preview + "…"
        hidden = max(1, len(lines) - len(head_lines))
    else:
        cut = clean[: int(max_chars) - 1]
        sp = cut.rfind(" ")
        if sp > int(max_chars) * 0.55:
            cut = cut[:sp]
        preview = cut.rstrip() + "…"
        hidden = 1
    return {
        "collapsible": True,
        "preview": preview,
        "full": clean,
        "hidden_lines": hidden,
    }

DEFAULT_EXTERNAL_AUDIO_ROOT = Path.home() / "Desktop" / "other stuff"
_DEFAULT_CONFIG_PATH = Path.home() / ".config" / "ai_gimp_addons" / "config.json"


def resolve_external_audio_root(
    explicit_root: Optional[Path] = None,
    config_path: Optional[Path] = None,
) -> Path:
    """Resolve external fonts/audio root, falling back to Storage Room ``other stuff`` if Desktop moved."""
    if explicit_root is not None:
        return Path(explicit_root)
    if DEFAULT_EXTERNAL_AUDIO_ROOT.is_dir():
        return DEFAULT_EXTERNAL_AUDIO_ROOT
    cfg_file = Path(config_path) if config_path is not None else _DEFAULT_CONFIG_PATH
    try:
        if cfg_file.is_file():
            import json

            doc = json.loads(cfg_file.read_text(encoding="utf-8"))
            raw = str((doc or {}).get("companion_storage_room_dir") or "").strip()
            if raw:
                sr = Path(raw).expanduser()
                nested = sr / "other stuff"
                if nested.is_dir():
                    return nested
                if sr.is_dir():
                    return sr
    except Exception:
        pass
    return DEFAULT_EXTERNAL_AUDIO_ROOT

_LETTER_STEM_RE = re.compile(r"(?:^|[_-])([a-z0-9])$", re.IGNORECASE)

_AKWF_PREFERRED_FOLDERS = {
    "gimp": ("AKWF_bitreduced", "AKWF_0001"),
    "krita": ("AKWF_birds", "AKWF_0003"),
    "inkscape": ("AKWF_aguitar", "AKWF_altosax"),
    "audacity": ("AKWF_bw_saw", "AKWF_bw_sawbright", "AKWF_0004"),
    "cachyos": ("AKWF_bitreduced", "AKWF_bw_sawgap", "AKWF_0005"),
    "antigravity": ("AKWF_bw_blended", "AKWF_0002", "AKWF_bw_perfectwaves"),
    "kde_kori": ("AKWF_sinharm", "AKWF_0001"),
    "kde_konqi": ("AKWF_sinharm", "AKWF_0001"),
    "kde_katie": ("AKWF_sinharm", "AKWF_0001"),
}

_KDE_OCEAN_SOUNDS_DIR = Path("/usr/share/sounds/ocean/stereo")
_KDE_OCEAN_PREFERRED_SOUNDS = (
    "message-new-instant.oga",
    "outcome-success.oga",
    "audio-volume-change.oga",
    "button-pressed.oga",
    "dialog-information.oga",
    "bell-window-system.oga",
)

_KDE_DRAGON_SOUND_THEMES = {
    "kde_kori": (
        (
            Path.home() / ".local" / "share" / "sounds" / "ds-harmony2-2" / "stereo",
            (
                "message-new-instant.ogg",
                "message-sent-instant.ogg",
                "dialog-information.ogg",
                "audio-volume-change.ogg",
                "button-pressed.ogg",
                "complete-copy.ogg",
            ),
        ),
        (_KDE_OCEAN_SOUNDS_DIR, _KDE_OCEAN_PREFERRED_SOUNDS),
    ),
    "kde_konqi": (
        (
            Path.home() / ".local" / "share" / "sounds" / "kde-for-gnome" / "stereo",
            (
                "message-new-instant.ogg",
                "dialog-information.ogg",
                "dialog-question.ogg",
                "bell.ogg",
                "button-pressed.ogg",
                "button-toggle-on.ogg",
            ),
        ),
        (_KDE_OCEAN_SOUNDS_DIR, _KDE_OCEAN_PREFERRED_SOUNDS),
    ),
    "kde_katie": (
        (_KDE_OCEAN_SOUNDS_DIR, _KDE_OCEAN_PREFERRED_SOUNDS),
    ),
}


# ---------------------------------------------------------------------------
# 1. Letter-bank Animalese discovery
# ---------------------------------------------------------------------------


def discover_letter_bank(folder: Path) -> Dict[str, Path]:
    """Scan ``folder`` for ``[a-z0-9]`` letter audio clips (e.g. ``snd_light_a.ogg``).

    Returns a mapping ``{char: Path}`` only when at least 10 distinct characters
    are matched, so ordinary unordered SFX folders are not misclassified.
    """
    target = Path(folder)
    if not target.is_dir():
        return {}
    mapping: Dict[str, Path] = {}
    for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
        if entry.name.startswith(".") or not entry.is_file():
            continue
        if entry.suffix.lower() not in AUDIO_EXTENSIONS:
            continue
        match = _LETTER_STEM_RE.search(entry.stem.strip())
        if not match:
            continue
        ch = match.group(1).lower()
        mapping.setdefault(ch, entry)
    return mapping if len(mapping) >= 10 else {}


def list_animalese_banks(
    external_root: Optional[Path] = None,
    rooms_dir: Optional[Path] = None,
    app_id: Optional[str] = None,
) -> Dict[str, Path]:
    """Discover available Animalese letter banks in room folders and external packs."""
    banks: Dict[str, Path] = {}
    ext_root = resolve_external_audio_root(external_root)
    r_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR

    if app_id:
        room_sounds = r_dir / sanitize_room_id(app_id) / "sounds"
        if room_sounds.is_dir():
            if discover_letter_bank(room_sounds):
                banks[f"room:{sanitize_room_id(app_id)}"] = room_sounds
            for sub in sorted(room_sounds.iterdir(), key=lambda p: p.name.lower()):
                if sub.is_dir() and not sub.name.startswith(".") and discover_letter_bank(sub):
                    banks[sub.name] = sub

    animaleze_root = ext_root / "kiki" / "animaleze"
    if animaleze_root.is_dir():
        if discover_letter_bank(animaleze_root):
            banks.setdefault("default", animaleze_root)
        for sub in sorted(animaleze_root.iterdir(), key=lambda p: p.name.lower()):
            if sub.is_dir() and not sub.name.startswith(".") and discover_letter_bank(sub):
                banks.setdefault(sub.name, sub)

    return banks


# ---------------------------------------------------------------------------
# 2. AKWF Single-Cycle Wavetable synthesis
# ---------------------------------------------------------------------------


def find_akwf_waveform(
    style: str,
    external_root: Optional[Path] = None,
    variant: int = 0,
) -> Optional[Path]:
    """Locate a signature single-cycle AKWF ``.wav`` for ``style`` without copying assets."""
    ext_root = resolve_external_audio_root(external_root)
    akwf_root = ext_root / "AKWF"
    if not akwf_root.is_dir():
        return None

    clean = (style or "gimp").strip().lower()
    lookup_key = "antigravity" if clean.startswith("antigravity") else clean
    preferred = _AKWF_PREFERRED_FOLDERS.get(lookup_key, ())

    for folder_name in preferred:
        sub = akwf_root / folder_name
        if sub.is_dir():
            wavs = sorted(
                p for p in sub.iterdir()
                if p.is_file() and not p.name.startswith(".") and p.suffix.lower() == ".wav"
            )
            if wavs:
                return wavs[int(variant) % len(wavs)]

    # Fallback: first AKWF_* subfolder containing any .wav
    for sub in sorted(akwf_root.iterdir(), key=lambda p: p.name.lower()):
        if not sub.is_dir() or sub.name.startswith("."):
            continue
        wavs = sorted(
            p for p in sub.iterdir()
            if p.is_file() and not p.name.startswith(".") and p.suffix.lower() == ".wav"
        )
        if wavs:
            return wavs[int(variant) % len(wavs)]
    return None


def _read_wav_mono_float(wav_path: Path, target_rate: Optional[int] = None) -> tuple[np.ndarray, int]:
    with wave.open(str(wav_path), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())

    if sampwidth == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sampwidth == 2:
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 4:
        data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth}")

    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)

    if target_rate is not None and rate > 0 and rate != target_rate and len(data) > 1:
        new_len = max(1, int(round(len(data) * (target_rate / float(rate)))))
        x_old = np.linspace(0.0, 1.0, len(data), endpoint=False)
        x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
        data = np.interp(x_new, x_old, data).astype(np.float32)
        rate = int(target_rate)

    return data.astype(np.float32), int(rate)


def _write_wav_mono_16bit(samples: np.ndarray, out_path: Path, sample_rate: int = SAMPLE_RATE) -> Path:
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.rint(np.asarray(samples, dtype=np.float32) * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm.tobytes())
    return path


def load_akwf_cycle(wav_path: Path) -> np.ndarray:
    """Load a single-cycle AKWF WAV file as normalized ``[-1.0, 1.0]`` float32 samples."""
    data, _rate = _read_wav_mono_float(Path(wav_path))
    if len(data) == 0:
        return np.zeros(64, dtype=np.float32)
    peak = float(np.max(np.abs(data)))
    if peak > 1e-6:
        data = data / peak
    return data.astype(np.float32)


def synth_wavetable_blip(
    cycle: np.ndarray,
    freq_hz: float,
    dur_s: float = 0.068,
    pitch_end_ratio: float = 1.0,
    bitcrush_steps: int = 0,
    out_path: Optional[Path] = None,
    sample_rate: int = SAMPLE_RATE,
) -> Path:
    """Synthesize a smooth or bitcrushed wavetable cadence blip from an AKWF cycle."""
    wav = np.asarray(cycle, dtype=np.float32).reshape(-1)
    if len(wav) < 2:
        wav = np.sin(np.linspace(0.0, 2.0 * math.pi, 64, endpoint=False)).astype(np.float32)

    sr = max(8000, int(sample_rate))
    n = max(64, int(round(sr * max(0.02, float(dur_s)))))
    c_len = len(wav)

    t_norm = np.linspace(0.0, 1.0, n, dtype=np.float64)
    freq_curve = float(freq_hz) * (1.0 + (float(pitch_end_ratio) - 1.0) * t_norm)
    phase_steps = (freq_curve / float(sr)) * float(c_len)
    phases = np.mod(np.cumsum(phase_steps), float(c_len))

    idx0 = phases.astype(np.int64) % c_len
    idx1 = (idx0 + 1) % c_len
    frac = (phases - np.floor(phases)).astype(np.float32)
    sig = wav[idx0] * (1.0 - frac) + wav[idx1] * frac

    # Smooth click-free envelope
    att_n = max(8, min(n // 3, int(sr * 0.005)))
    rel_n = max(16, min(n // 2, int(sr * 0.022)))
    env = np.ones(n, dtype=np.float32)
    env[:att_n] = np.linspace(0.0, 1.0, att_n, dtype=np.float32)
    env[-rel_n:] = np.linspace(1.0, 0.0, rel_n, dtype=np.float32)
    sig = sig * env

    steps = int(bitcrush_steps or 0)
    if steps > 1:
        sig = np.round(sig * float(steps)) / float(steps)

    sig = sig * 0.36
    if out_path is None:
        raise ValueError("out_path must be provided for synth_wavetable_blip")
    return _write_wav_mono_16bit(sig, Path(out_path), sample_rate=sr)


# ---------------------------------------------------------------------------
# 3. FFmpeg / WAV Micro-Chopper
# ---------------------------------------------------------------------------


def find_microchop_sources(
    style: str,
    external_root: Optional[Path] = None,
    rooms_dir: Optional[Path] = None,
) -> List[Path]:
    """Locate room and external reference audio files suitable for micro-chopping."""
    ext_root = resolve_external_audio_root(external_root)
    r_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    clean = sanitize_room_id(style)

    candidate_dirs: List[Path] = [r_dir / clean / "sounds"]
    ext_map = {
        "gimp": [ext_root / "wilber"],
        "krita": [ext_root / "kiki"],
        "antigravity_tan": [
            ext_root / "agy" / "neon",
            ext_root / "agy" / "helium",
            ext_root / "agy" / "hydrogen",
            ext_root / "agy" / "general",
        ],
        "antigravity": [ext_root / "agy" / "neon", ext_root / "agy" / "general"],
        "antigravity_neon_agent": [ext_root / "agy" / "neon"],
        "antigravity_helium": [ext_root / "agy" / "helium", ext_root / "agy" / "hydrogen"],
        "antigravity_helium_solo": [ext_root / "agy" / "helium", ext_root / "agy" / "hydrogen"],
        "antigravity_hydrogen": [ext_root / "agy" / "hydrogen"],
        "antigravity_hydrogen_solo": [ext_root / "agy" / "hydrogen"],
        "antigravity_carbon": [ext_root / "agy" / "carbon"],
        "audacity": [ext_root / "audacity"],
    }
    candidate_dirs.extend(ext_map.get(clean, []))

    found: List[Path] = []
    seen = set()
    for folder in candidate_dirs:
        if not folder.is_dir():
            continue
        for entry in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if entry.name.startswith(".") or not entry.is_file():
                continue
            if entry.suffix.lower() not in AUDIO_EXTENSIONS:
                continue
            key = str(entry.resolve())
            if key not in seen:
                seen.add(key)
                found.append(entry)

    tiers = _KDE_DRAGON_SOUND_THEMES.get(clean)
    if tiers:
        for sound_dir, pref_names in tiers:
            if not sound_dir.is_dir():
                continue
            tier_hits: List[Path] = []
            for fname in pref_names:
                cand = sound_dir / fname
                if cand.is_file():
                    key = str(cand.resolve())
                    if key not in seen:
                        seen.add(key)
                        tier_hits.append(cand)
            if tier_hits:
                found.extend(tier_hits)
                break
    return found


def _decode_audio_mono(src_path: Path, sample_rate: int = SAMPLE_RATE, max_s: float = 25.0) -> Optional[np.ndarray]:
    path = Path(src_path)
    if path.suffix.lower() == ".wav":
        try:
            data, _ = _read_wav_mono_float(path, target_rate=sample_rate)
            max_samples = int(sample_rate * max_s)
            return data[:max_samples]
        except Exception:
            pass

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return None
    cmd = [
        ffmpeg_bin,
        "-v",
        "error",
        "-y",
        "-i",
        str(path),
        "-t",
        str(float(max_s)),
        "-ac",
        "1",
        "-ar",
        str(int(sample_rate)),
        "-f",
        "s16le",
        "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, check=True, timeout=20)
        if not proc.stdout:
            return None
        return np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    except (OSError, subprocess.SubprocessError):
        return None


def _pitch_shift_slice(samples: np.ndarray, semitones: float) -> np.ndarray:
    if abs(semitones) < 1e-3 or len(samples) < 8:
        return samples
    ratio = 2.0 ** (float(semitones) / 12.0)
    new_len = max(16, int(round(len(samples) / ratio)))
    x_old = np.linspace(0.0, 1.0, len(samples), endpoint=False)
    x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
    return np.interp(x_new, x_old, samples).astype(np.float32)


def build_microchop_bank(
    source_files: Sequence[Path],
    out_dir: Path,
    num_chops: int = 8,
    slice_ms: int = 95,
    sample_rate: int = SAMPLE_RATE,
) -> List[Path]:
    """Slice peak-active 50-150ms micro-chops from ``source_files`` and cache WAVs."""
    sources = [Path(p) for p in source_files if Path(p).is_file()]
    if not sources:
        return []

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = target_dir / "manifest.json"

    fingerprint = []
    for p in sources:
        st = p.stat()
        fingerprint.append({"name": p.name, "size": st.st_size, "mtime_ns": st.st_mtime_ns})

    if manifest_path.is_file():
        try:
            saved = json.loads(manifest_path.read_text(encoding="utf-8"))
            if (
                saved.get("fingerprint") == fingerprint
                and int(saved.get("slice_ms", 0)) == int(slice_ms)
                and int(saved.get("num_chops", 0)) == int(num_chops)
            ):
                cached = [target_dir / fn for fn in (saved.get("files") or [])]
                if cached and all(c.is_file() and c.stat().st_size > 44 for c in cached):
                    return cached
        except (OSError, json.JSONDecodeError, ValueError):
            pass

    sr = max(8000, int(sample_rate))
    win_len = max(int(sr * 0.05), int(round(sr * (float(slice_ms) / 1000.0))))
    step = max(1, win_len // 2)

    candidates = []
    for src_idx, src in enumerate(sources):
        samples = _decode_audio_mono(src, sample_rate=sr)
        if samples is None or len(samples) < win_len:
            continue
        file_peaks = []
        for start in range(0, len(samples) - win_len + 1, step):
            seg = samples[start : start + win_len]
            rms = float(np.sqrt(np.mean(seg * seg)))
            if rms > 0.008:
                file_peaks.append((rms, src_idx, start, seg))
        # Keep non-overlapping highest-energy regions per file
        file_peaks.sort(key=lambda item: item[0], reverse=True)
        picked_starts: List[int] = []
        for rms, s_idx, start, seg in file_peaks:
            if any(abs(start - ps) < win_len for ps in picked_starts):
                continue
            picked_starts.append(start)
            candidates.append((rms, s_idx, start, seg))
            if len(picked_starts) >= max(4, num_chops):
                break

    if not candidates:
        return []

    candidates.sort(key=lambda item: item[0], reverse=True)
    chosen = candidates[: max(1, int(num_chops))]
    semitone_offsets = (-2.0, 0.0, 1.5, -1.0, 2.5, -1.5, 0.5, 3.0)

    written: List[Path] = []
    for idx, (_rms, _s_idx, _start, raw_seg) in enumerate(chosen):
        shifted = _pitch_shift_slice(raw_seg, semitone_offsets[idx % len(semitone_offsets)])
        peak = float(np.max(np.abs(shifted)))
        if peak > 1e-6:
            shifted = shifted * (0.62 / peak)

        att = max(8, min(len(shifted) // 4, int(sr * 0.008)))
        rel = max(12, min(len(shifted) // 2, int(sr * 0.018)))
        shifted = shifted.copy()
        shifted[:att] *= np.linspace(0.0, 1.0, att, dtype=np.float32)
        shifted[-rel:] *= np.linspace(1.0, 0.0, rel, dtype=np.float32)

        chop_path = target_dir / f"chop_{idx:02d}.wav"
        _write_wav_mono_16bit(shifted, chop_path, sample_rate=sr)
        written.append(chop_path)

    manifest_path.write_text(
        json.dumps(
            {
                "fingerprint": fingerprint,
                "slice_ms": int(slice_ms),
                "num_chops": int(num_chops),
                "files": [p.name for p in written],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return written


# ---------------------------------------------------------------------------
# 3b. Smooth Sentence-Stitched Animalese Synthesizer (animalese.js-style)
# ---------------------------------------------------------------------------

_LETTER_BANK_MEM_CACHE: Dict[Tuple[str, int], Dict[str, np.ndarray]] = {}


def _trim_active_audio(samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Trim leading/trailing silence from a letter clip, keeping a tiny 4ms margin."""
    arr = np.asarray(samples, dtype=np.float32)
    if len(arr) == 0:
        return arr
    active = np.where(np.abs(arr) > 0.015)[0]
    if len(active) == 0:
        return arr
    pad = max(4, int(sample_rate * 0.004))
    start = max(0, int(active[0]) - pad)
    end = min(len(arr), int(active[-1]) + pad)
    return arr[start:end].copy()


def _load_trimmed_letter_bank(
    folder: Path,
    sample_rate: int = SAMPLE_RATE,
    bank_cache_dir: Optional[Path] = None,
) -> Dict[str, np.ndarray]:
    """Decode & trim a letter bank once into memory + disk ``.npz`` cache."""
    resolved = str(Path(folder).resolve())
    cache_key = (resolved, int(sample_rate))
    if cache_key in _LETTER_BANK_MEM_CACHE:
        return _LETTER_BANK_MEM_CACHE[cache_key]

    raw_map = discover_letter_bank(Path(folder))
    if not raw_map:
        return {}

    import hashlib

    sig = json.dumps(
        [[k, p.name, p.stat().st_size, p.stat().st_mtime_ns] for k, p in sorted(raw_map.items())]
    )
    digest = hashlib.sha1(f"{resolved}:{sample_rate}:{sig}".encode("utf-8")).hexdigest()[:16]
    cdir = Path(bank_cache_dir) if bank_cache_dir is not None else (Path.home() / ".cache" / "ai_gimp_addons" / "sfx" / "banks")
    npz_path = cdir / f"bank_{digest}.npz"

    if npz_path.is_file():
        try:
            with np.load(npz_path, allow_pickle=False) as data:
                trimmed = {k: data[k].astype(np.float32) for k in data.files}
            if trimmed:
                _LETTER_BANK_MEM_CACHE[cache_key] = trimmed
                return trimmed
        except Exception:
            pass

    trimmed: Dict[str, np.ndarray] = {}
    for ch, path in raw_map.items():
        decoded = _decode_audio_mono(path, sample_rate=sample_rate, max_s=1.0)
        if decoded is not None and len(decoded) > 32:
            trimmed[ch] = _trim_active_audio(decoded, sample_rate=sample_rate)

    if trimmed:
        _LETTER_BANK_MEM_CACHE[cache_key] = trimmed
        try:
            cdir.mkdir(parents=True, exist_ok=True)
            np.savez(npz_path, **trimmed)
        except OSError:
            pass
    return trimmed


def _sentence_inflection_for_index(text: str, idx: int) -> Tuple[str, bool]:
    """Return (inflection, is_clause_tail) for position ``idx`` inside ``text``."""
    n = len(text)
    inf = "statement"
    alnum_after = 0
    for j in range(idx + 1, n):
        cj = text[j]
        if cj == "?":
            inf = "question"
            break
        if cj == "!":
            inf = "exclaim"
            break
        if cj in (".", "\n"):
            break
        if cj.isalnum():
            alnum_after += 1
    return inf, (alnum_after <= 1)


def render_animalese_sentence_wav(
    text: str,
    bank_folder: Path,
    out_path: Path,
    letter_ms: int = 72,
    crossfade_ms: int = 10,
    speed_scale: float = 1.18,
    sample_rate: int = SAMPLE_RATE,
    pitch_mult: float = 1.0,
    speed_mult: float = 1.0,
) -> Optional[Tuple[Path, float]]:
    """Stitch exact per-letter Animalese audio with crossfades and punctuation cadence."""
    trimmed = _load_trimmed_letter_bank(Path(bank_folder), sample_rate=sample_rate)
    if not trimmed:
        return None

    clean_text = " ".join((text or "").replace("\n", " \n ").split())[:220]
    if not clean_text:
        return None

    p_mult = max(0.45, min(2.2, float(pitch_mult or 1.0)))
    s_mult = max(0.4, min(2.5, float(speed_mult or 1.0)))
    inv_spd = 1.0 / s_mult

    sr = max(8000, int(sample_rate))
    max_letter_samples = max(int(sr * 0.03), int(round(sr * ((float(letter_ms) * inv_spd) / 1000.0))))
    xfade_n = max(8, min(max_letter_samples // 3, int(round(sr * (float(crossfade_ms) / 1000.0)))))
    att_n = max(8, int(sr * 0.005))

    space_gap = max(8, int(sr * 0.045 * inv_spd))
    comma_gap = max(12, int(sr * 0.110 * inv_spd))
    stop_gap = max(16, int(sr * 0.185 * inv_spd))

    fallback_keys = sorted(trimmed.keys())
    chunks: List[Tuple[int, np.ndarray]] = []
    cursor = 0
    alnum_idx = 0

    for pos, ch in enumerate(clean_text):
        if ch.isalnum():
            key = ch.lower()
            clip = trimmed.get(key)
            if clip is None:
                clip = trimmed[fallback_keys[ord(key) % len(fallback_keys)]]

            inf, is_tail = _sentence_inflection_for_index(clean_text, pos)
            jitter = ((alnum_idx * 37 + ord(key)) % 5 - 2) * 0.35
            semi = jitter
            if inf == "question" and is_tail:
                semi += 2.5
            elif inf == "exclaim" and is_tail:
                semi += 1.2

            rate_ratio = max(0.5, float(speed_scale) * p_mult * (2.0 ** (semi / 12.0)))
            out_len = max(32, min(max_letter_samples, int(round(len(clip) / rate_ratio))))
            x_old = np.linspace(0.0, 1.0, len(clip), endpoint=False)
            x_new = np.linspace(0.0, 1.0, out_len, endpoint=False)
            seg = np.interp(x_new, x_old, clip).astype(np.float32)

            if len(seg) > att_n + xfade_n + 4:
                seg[:att_n] *= np.linspace(0.0, 1.0, att_n, dtype=np.float32)
                seg[-xfade_n:] *= np.linspace(1.0, 0.0, xfade_n, dtype=np.float32)

            chunks.append((cursor, seg))
            step = max(16, len(seg) - xfade_n)
            cursor += step
            alnum_idx += 1
        elif ch == " ":
            cursor += space_gap
        elif ch in (",", ";", ":"):
            cursor += comma_gap
        elif ch in (".", "!", "?", "\n"):
            cursor += stop_gap

    if not chunks:
        return None

    total_len = max(end + len(seg) for end, seg in chunks)
    buf = np.zeros(total_len, dtype=np.float32)
    for start, seg in chunks:
        buf[start : start + len(seg)] += seg

    peak = float(np.max(np.abs(buf)))
    if peak > 1e-6:
        buf *= 0.55 / peak

    written = _write_wav_mono_16bit(buf, Path(out_path), sample_rate=sr)
    return written, round(total_len / float(sr), 3)


def _style_base_freq(style: str) -> float:
    clean = (style or "gimp").strip().lower()
    if clean == "krita":
        return 460.0
    if clean == "inkscape":
        return 523.25
    if clean == "audacity":
        return 210.0
    if clean == "cachyos":
        return 190.0
    if clean.startswith("kde_"):
        return 440.0
    if clean.startswith("antigravity"):
        return 540.0
    if clean == "firefox":
        return 360.0
    return 290.0


def render_wavetable_sentence_wav(
    text: str,
    cycle: np.ndarray,
    out_path: Path,
    style: str = "gimp",
    pitch_mult: float = 1.0,
    speed_mult: float = 1.0,
    bitcrush_steps: int = 0,
    letter_ms: int = 68,
    crossfade_ms: int = 12,
    sample_rate: int = SAMPLE_RATE,
) -> Optional[Tuple[Path, float]]:
    """Render a smooth continuous crossfaded AKWF wavetable sentence WAV."""
    clean_text = " ".join((text or "").replace("\n", " \n ").split())[:220]
    if not clean_text:
        return None
    if not any(ch.isalnum() for ch in clean_text):
        return None

    wav = np.asarray(cycle, dtype=np.float32).reshape(-1)
    if len(wav) < 2:
        t = np.linspace(0.0, 2.0 * math.pi, 64, endpoint=False)
        wav = (0.72 * np.sin(t) + 0.28 * np.sin(2.0 * t)).astype(np.float32)
    peak_c = float(np.max(np.abs(wav)))
    if peak_c > 1e-6:
        wav = wav / peak_c

    sr = max(8000, int(sample_rate))
    p_mult = max(0.45, min(2.2, float(pitch_mult or 1.0)))
    s_mult = max(0.4, min(2.5, float(speed_mult or 1.0)))
    inv_spd = 1.0 / s_mult
    base_hz = _style_base_freq(style) * p_mult

    dur_n = max(int(sr * 0.032), int(round(sr * (float(letter_ms) * inv_spd / 1000.0))))
    xfade_n = max(8, min(dur_n // 2, int(round(sr * (float(crossfade_ms) / 1000.0)))))
    space_gap = max(8, int(sr * 0.042 * inv_spd))
    comma_gap = max(12, int(sr * 0.105 * inv_spd))
    stop_gap = max(16, int(sr * 0.175 * inv_spd))

    c_len = float(len(wav))
    phase = 0.0
    chunks: List[Tuple[int, np.ndarray]] = []
    cursor = 0
    alnum_idx = 0
    vowels = set("aeiou")

    for pos, ch in enumerate(clean_text):
        if ch.isalnum():
            key = ch.lower()
            inf, is_tail = _sentence_inflection_for_index(clean_text, pos)
            # Smooth vowel-led melodic contour instead of jagged jumps
            semi = ((ord(key) * 7 + alnum_idx * 3) % 7 - 3) * 0.55
            if key in vowels:
                semi += 0.9
            end_ratio = 1.02
            if inf == "question" and is_tail:
                semi += 2.2
                end_ratio = 1.24
            elif inf == "exclaim" and is_tail:
                semi += 1.4
                end_ratio = 1.12
            elif inf == "statement" and is_tail:
                end_ratio = 0.92

            f0 = max(90.0, min(1800.0, base_hz * (2.0 ** (semi / 12.0))))
            seg_n = dur_n + (int(sr * 0.014 * inv_spd) if key in vowels else 0)
            t_norm = np.linspace(0.0, 1.0, seg_n, dtype=np.float64)
            freq_curve = f0 * (1.0 + (end_ratio - 1.0) * t_norm)
            phase_steps = (freq_curve / float(sr)) * c_len
            phases = np.mod(phase + np.cumsum(phase_steps), c_len)
            phase = float(phases[-1])

            idx0 = phases.astype(np.int64) % len(wav)
            idx1 = (idx0 + 1) % len(wav)
            frac = (phases - np.floor(phases)).astype(np.float32)
            seg = wav[idx0] * (1.0 - frac) + wav[idx1] * frac

            # Cosine attack/release crossfade for click-free continuous flow
            env = np.ones(seg_n, dtype=np.float32)
            fade = min(xfade_n, seg_n // 3)
            if fade > 2:
                ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, fade, dtype=np.float32))
                env[:fade] = ramp
                env[-fade:] = ramp[::-1]
            # Slight dip at end of syllable keeps words readable without chopping
            env *= 0.88 + 0.12 * np.sin(np.linspace(0.0, math.pi, seg_n, dtype=np.float32))
            seg = seg * env

            steps = int(bitcrush_steps or 0)
            if steps > 1:
                seg = np.round(seg * float(steps)) / float(steps)

            chunks.append((cursor, seg))
            cursor += max(16, seg_n - fade)
            alnum_idx += 1
        elif ch == " ":
            cursor += space_gap
        elif ch in (",", ";", ":"):
            cursor += comma_gap
        elif ch in (".", "!", "?", "\n"):
            cursor += stop_gap

    if not chunks:
        return None
    total_len = max(start + len(seg) for start, seg in chunks)
    buf = np.zeros(total_len, dtype=np.float32)
    for start, seg in chunks:
        buf[start : start + len(seg)] += seg
    peak = float(np.max(np.abs(buf)))
    if peak > 1e-6:
        buf *= 0.48 / peak
    written = _write_wav_mono_16bit(buf, Path(out_path), sample_rate=sr)
    return written, round(total_len / float(sr), 3)


def render_microchop_sentence_wav(
    text: str,
    clips: Sequence[Path],
    out_path: Path,
    letter_ms: int = 74,
    crossfade_ms: int = 12,
    pitch_mult: float = 1.0,
    speed_mult: float = 1.0,
    sample_rate: int = SAMPLE_RATE,
) -> Optional[Tuple[Path, float]]:
    """Stitch micro-chopped WAV clips into one smooth crossfaded continuous utterance."""
    clean_text = " ".join((text or "").replace("\n", " \n ").split())[:220]
    if not clean_text or not any(ch.isalnum() for ch in clean_text):
        return None
    if not clips:
        return None

    sr = max(8000, int(sample_rate))
    loaded: List[np.ndarray] = []
    for cp in clips:
        p = Path(cp)
        if not p.is_file():
            continue
        try:
            data, _r = _read_wav_mono_float(p, target_rate=sr)
            if len(data) > 32:
                peak = float(np.max(np.abs(data)))
                if peak > 1e-5:
                    data = data / peak
                loaded.append(data)
        except Exception:
            continue
    if not loaded:
        return None

    p_mult = max(0.45, min(2.2, float(pitch_mult or 1.0)))
    s_mult = max(0.4, min(2.5, float(speed_mult or 1.0)))
    inv_spd = 1.0 / s_mult
    max_seg = max(int(sr * 0.036), int(round(sr * (float(letter_ms) * inv_spd / 1000.0))))
    xfade_n = max(8, min(max_seg // 2, int(round(sr * (float(crossfade_ms) / 1000.0)))))
    space_gap = max(8, int(sr * 0.045 * inv_spd))
    comma_gap = max(12, int(sr * 0.110 * inv_spd))
    stop_gap = max(16, int(sr * 0.180 * inv_spd))

    chunks: List[Tuple[int, np.ndarray]] = []
    cursor = 0
    alnum_idx = 0

    for pos, ch in enumerate(clean_text):
        if ch.isalnum():
            key = ch.lower()
            clip = loaded[(ord(key) + alnum_idx) % len(loaded)]
            inf, is_tail = _sentence_inflection_for_index(clean_text, pos)
            semi = ((alnum_idx * 29 + ord(key)) % 5 - 2) * 0.45
            if inf == "question" and is_tail:
                semi += 2.4
            elif inf == "exclaim" and is_tail:
                semi += 1.2
            ratio = max(0.5, p_mult * (2.0 ** (semi / 12.0)))
            target_len = max(48, min(max_seg, int(round(len(clip) / ratio))))
            x_old = np.linspace(0.0, 1.0, len(clip), endpoint=False)
            x_new = np.linspace(0.0, 1.0, target_len, endpoint=False)
            seg = np.interp(x_new, x_old, clip).astype(np.float32)

            fade = min(xfade_n, len(seg) // 3)
            if fade > 2:
                ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, fade, dtype=np.float32))
                seg[:fade] *= ramp
                seg[-fade:] *= ramp[::-1]

            chunks.append((cursor, seg))
            cursor += max(16, len(seg) - fade)
            alnum_idx += 1
        elif ch == " ":
            cursor += space_gap
        elif ch in (",", ";", ":"):
            cursor += comma_gap
        elif ch in (".", "!", "?", "\n"):
            cursor += stop_gap

    if not chunks:
        return None
    total_len = max(start + len(seg) for start, seg in chunks)
    buf = np.zeros(total_len, dtype=np.float32)
    for start, seg in chunks:
        buf[start : start + len(seg)] += seg
    peak = float(np.max(np.abs(buf)))
    if peak > 1e-6:
        buf *= 0.55 / peak
    written = _write_wav_mono_16bit(buf, Path(out_path), sample_rate=sr)
    return written, round(total_len / float(sr), 3)


# ---------------------------------------------------------------------------
# 4. Typewriter Speech Bubble Controller (stride + punctuation cadence)
# ---------------------------------------------------------------------------


class TypewriterSpeechController:
    """Character-by-character speech reveal controller with stride, cadence & inflection."""

    def __init__(self):
        self.full_text = ""
        self.visible_text = ""
        self.active = False
        self.revealing = False
        self.chars_per_sec = 34.0
        self.blip_stride = 2
        self.cadence = "letter"
        self._cursor = 0
        self._accum_s = 0.0
        self._pause_s = 0.0
        self._linger_s = 0.0
        self._alnum_count = 0
        self._in_word = False
        self._in_vowel = False
        self._stinger_emitted = 0
        self._stinger_cap = 2

    def start(
        self,
        text: str,
        chars_per_sec: float = 34.0,
        blip_stride: int = 2,
        cadence: str = "letter",
    ) -> None:
        """Begin revealing ``text`` in the speech bubble."""
        self.full_text = (text or "").strip()
        self.chars_per_sec = max(8.0, float(chars_per_sec))
        self.blip_stride = max(1, int(blip_stride))
        cad_clean = str(cadence or "letter").strip().lower()
        self.cadence = cad_clean if cad_clean in SPEECH_CADENCE_MODES else "letter"
        self._cursor = 0
        self._accum_s = 0.0
        self._pause_s = 0.0
        self._alnum_count = 0
        self._in_word = False
        self._in_vowel = False
        self._stinger_emitted = 0
        flen = len(self.full_text)
        self._stinger_cap = 1 if flen <= 18 else (2 if flen <= 55 else 3)
        self.visible_text = ""
        if not self.full_text:
            self.active = False
            self.revealing = False
            self._linger_s = 0.0
            return
        self.active = True
        self.revealing = True
        self._linger_s = max(2.0, min(5.5, len(self.full_text) * 0.03))

    def stop(self) -> None:
        """Clear bubble immediately."""
        self.active = False
        self.revealing = False
        self.visible_text = ""
        self._cursor = len(self.full_text)

    def skip_to_end(self) -> str:
        """Jump straight to full revealed text (keeps linger active)."""
        self._cursor = len(self.full_text)
        self.visible_text = self.full_text
        self.revealing = False
        return self.visible_text

    def _current_inflection(self, pos: int) -> str:
        """Inspect the clause ending after ``pos`` for '?' or '!' intonation."""
        tail = self.full_text[pos:]
        for ch in tail:
            if ch == "?":
                return "question"
            if ch == "!":
                return "exclaim"
            if ch in (".", "\n"):
                return "statement"
        return "statement"

    def tick(self, dt: float) -> Dict[str, object]:
        """Advance reveal/linger timers and emit optional stride-gated speech character."""
        dt = max(0.0, min(0.25, float(dt)))
        if not self.active:
            return {
                "changed": False,
                "visible_text": self.visible_text,
                "trigger_char": None,
                "inflection": "statement",
                "done_revealing": False,
                "finished": False,
            }

        if not self.revealing:
            self._linger_s -= dt
            if self._linger_s <= 0.0:
                self.active = False
                return {
                    "changed": False,
                    "visible_text": self.visible_text,
                    "trigger_char": None,
                    "inflection": "statement",
                    "done_revealing": True,
                    "finished": True,
                }
            return {
                "changed": False,
                "visible_text": self.visible_text,
                "trigger_char": None,
                "inflection": "statement",
                "done_revealing": True,
                "finished": False,
            }

        if self._pause_s > 0.0:
            self._pause_s = max(0.0, self._pause_s - dt)
            if self._pause_s > 0.0:
                return {
                    "changed": False,
                    "visible_text": self.visible_text,
                    "trigger_char": None,
                    "inflection": "statement",
                    "done_revealing": False,
                    "finished": False,
                }

        step_s = 1.0 / self.chars_per_sec
        self._accum_s += dt
        trigger_char: Optional[str] = None
        inflection = "statement"
        prev_cursor = self._cursor

        while self._accum_s >= step_s and self._cursor < len(self.full_text):
            self._accum_s -= step_s
            ch = self.full_text[self._cursor]
            self._cursor += 1

            if ch.isalnum():
                low_ch = ch.lower()
                is_vowel = low_ch in "aeiouy"
                should_emit = False
                if self.cadence == "letter":
                    should_emit = (self._alnum_count % self.blip_stride == 0)
                elif self.cadence == "word":
                    should_emit = not self._in_word
                elif self.cadence == "syllable":
                    should_emit = (not self._in_word) or (is_vowel and not self._in_vowel)
                elif self.cadence == "stinger":
                    should_emit = (not self._in_word) and (self._stinger_emitted < self._stinger_cap)
                if should_emit and trigger_char is None:
                    trigger_char = low_ch
                    inflection = self._current_inflection(self._cursor - 1)
                    if self.cadence == "stinger":
                        self._stinger_emitted += 1
                self._alnum_count += 1
                self._in_word = True
                self._in_vowel = is_vowel
            else:
                self._in_word = False
                self._in_vowel = False

            if ch in (".", "!", "?"):
                self._pause_s = 0.20
                self._accum_s = 0.0
                break
            if ch in (",", ";", ":"):
                self._pause_s = 0.10
                self._accum_s = 0.0
                break
            if ch == "\n":
                self._pause_s = 0.18
                self._accum_s = 0.0
                break

        changed = self._cursor != prev_cursor
        if changed:
            self.visible_text = self.full_text[: self._cursor]

        done_now = self._cursor >= len(self.full_text)
        if done_now:
            self.revealing = False

        return {
            "changed": changed,
            "visible_text": self.visible_text,
            "trigger_char": trigger_char,
            "inflection": inflection,
            "done_revealing": done_now,
            "finished": False,
        }
