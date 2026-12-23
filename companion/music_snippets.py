"""Multi-genre procedural music-snippet voice layer with user-dropped snippet overrides."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
import shutil
from typing import Any, Dict, List, Optional, Tuple
import wave

import numpy as np

from .rooms import AUDIO_EXTENSIONS, DEFAULT_ROOMS_DIR, sanitize_room_id
from .voice_pipeline import register_synth_layer

SAMPLE_RATE = 22050

MUSIC_GENRES = ("jazz", "synth", "classic", "metal", "dnb", "jungle", "ambience")

MUSIC_GENRE_LABELS: Dict[str, str] = {
    "auto": "Auto (Character Default)",
    "jazz": "Jazz (Rhodes / Maj7)",
    "synth": "Synth (Arp)",
    "classic": "Classic (Plucked Strings)",
    "metal": "Metal (Power Chug)",
    "dnb": "DnB (Fast Break)",
    "jungle": "Jungle (Syncopated Break)",
    "ambience": "Ambience (Warm Pad)",
}

DEFAULT_GENRE_BY_APP: Dict[str, str] = {
    "firefox": "jazz",
    "cachyos": "dnb",
    "pepako_puppet": "classic",
    "gimp": "synth",
    "krita": "ambience",
    "audacity": "jungle",
    "inkscape": "synth",
    "kde_konqi": "classic",
    "kde_kori": "classic",
    "kde_katie": "classic",
}


def resolve_music_genre(app_id: str, requested: str = "auto") -> str:
    """Resolve ``auto`` or validate a requested music-snippet genre."""
    req = str(requested or "auto").strip().lower()
    if req in MUSIC_GENRES:
        return req
    clean = sanitize_room_id(app_id)
    return DEFAULT_GENRE_BY_APP.get(clean, "jazz")


def discover_user_snippets(
    app_id: str,
    genre: str,
    rooms_dir: Optional[Path | str] = None,
) -> List[Path]:
    """Find user-dropped audio snippets under ``rooms/<app_id>/sounds/snippets/<genre>/``."""
    root = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    clean = sanitize_room_id(app_id)
    g = resolve_music_genre(clean, genre)
    base = root / clean / "sounds" / "snippets"
    exts = {e.lower() for e in AUDIO_EXTENSIONS}

    for folder in (base / g, base):
        if not folder.is_dir():
            continue
        files = sorted(
            p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts
        )
        if files:
            return files
    return []


def _write_wav_mono16(path: Path, samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(samples, dtype=np.float32)
    if arr.size == 0:
        arr = np.zeros(512, dtype=np.float32)
    peak = float(np.max(np.abs(arr)))
    if peak > 1e-5:
        arr = arr * (0.80 / peak)
    pcm = np.clip(arr * 32767.0, -32768.0, 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm.tobytes())
    return path


def _midi_hz(midi_note: float, pitch_mult: float = 1.0) -> float:
    return float(440.0 * (2.0 ** ((midi_note - 69.0) / 12.0)) * pitch_mult)


def _mood_params(mood: str) -> Tuple[float, int, float]:
    """Return ``(tempo_mult, semitone_shift, brightness)`` for ``mood``."""
    m = str(mood or "idle").strip().lower()
    if m == "happy":
        return (1.12, 2, 1.15)
    if m == "alert":
        return (1.28, 3, 1.25)
    if m == "thinking":
        return (0.90, -2, 0.82)
    if m == "sleepy":
        return (0.72, -5, 0.58)
    return (1.0, 0, 1.0)


def _add_tone(buf: np.ndarray, start: int, dur_n: int, wave_arr: np.ndarray) -> None:
    if start >= buf.size or dur_n <= 0:
        return
    end = min(buf.size, start + min(dur_n, wave_arr.size))
    seg = end - start
    if seg > 0:
        buf[start:end] += wave_arr[:seg]


def synthesize_genre_snippet_wav(
    genre: str,
    out_wav: Path | str,
    mood: str = "idle",
    text: str = "",
    pitch_mult: float = 1.0,
    speed_mult: float = 1.0,
    sample_rate: int = SAMPLE_RATE,
    richness: str = "rich",
    intensity: float = 1.0,
    swing: float = 0.14,
) -> Tuple[Path, float]:
    """Synthesize a rich multi-genre mini-riff modulated by mood, richness, intensity, and swing."""
    g = genre if genre in MUSIC_GENRES else "jazz"
    sr = max(8000, int(sample_rate))
    tempo_m, semi, bright = _mood_params(mood)
    s_mult = max(0.5, min(2.2, float(speed_mult or 1.0))) * tempo_m
    p_mult = max(0.5, min(2.0, float(pitch_mult or 1.0)))
    rich = str(richness or "rich").strip().lower()
    if rich not in ("simple", "rich", "lush"):
        rich = "rich"
    intens = max(0.3, min(1.5, float(intensity if intensity is not None else 1.0)))
    sw = max(0.0, min(0.35, float(swing if swing is not None else 0.14)))
    seed_bytes = f"{g}:{mood}:{str(text or '').lower()}".encode("utf-8")
    seed = int(hashlib.blake2b(seed_bytes, digest_size=4).hexdigest(), 16)
    rng = np.random.default_rng(seed)

    base_dur = 0.92 + min(0.95, len(str(text or "").strip()) * 0.013)
    dur_s = max(0.55, min(2.4, base_dur / max(0.55, s_mult)))
    n_total = max(512, int(sr * dur_s))
    buf = np.zeros(n_total, dtype=np.float32)

    if g == "jazz":
        # Walking bass + lush Rhodes 9th/13th chord stabs + swung ride + grace ping.
        bass_notes = [45 + semi, 48 + semi, 50 + semi, 52 + semi]
        if rich in ("rich", "lush"):
            bstep = max(64, n_total // len(bass_notes))
            for i, bm in enumerate(bass_notes):
                pos = i * bstep
                dn = min(int(bstep * 1.1), n_total - pos)
                if dn > 16:
                    t = np.arange(dn, dtype=np.float32) / sr
                    fb = _midi_hz(bm, p_mult)
                    bass = 0.42 * (np.sin(2.0 * math.pi * fb * t) + 0.25 * np.sin(4.0 * math.pi * fb * t))
                    bass *= (1.0 - np.exp(-t * 140.0)) * np.exp(-t * 5.2)
                    _add_tone(buf, pos, dn, bass.astype(np.float32))

        notes = [57 + semi, 61 + semi, 64 + semi, 68 + semi, 71 + semi]
        if mood == "thinking":
            notes = [57 + semi, 60 + semi, 64 + semi, 67 + semi, 71 + semi]
        if rich == "lush":
            notes.append(74 + semi)
        step = max(128, n_total // (len(notes) + 1))
        for i, midi in enumerate(notes):
            pos = int(i * step * (0.82 + (sw * 0.25 if i % 2 == 1 else 0.0)))
            t_len = n_total - pos
            if t_len <= 32:
                continue
            t = np.arange(t_len, dtype=np.float32) / sr
            f = _midi_hz(midi, p_mult)
            env = (1.0 - np.exp(-t * 95.0)) * np.exp(-t * 3.4)
            tone = (
                np.sin(2.0 * math.pi * f * t)
                + 0.34 * bright * np.sin(4.0 * math.pi * f * t) * np.exp(-t * 7.5)
                + (0.16 * np.sin(6.0 * math.pi * f * t) * np.exp(-t * 12.0) if rich != "simple" else 0.0)
            )
            _add_tone(buf, pos, t_len, (0.32 * tone * env).astype(np.float32))
        if rich == "lush":
            gp = int(n_total * 0.56)
            gn = min(int(sr * 0.22), n_total - gp)
            if gn > 16:
                gt = np.arange(gn, dtype=np.float32) / sr
                gf = _midi_hz(78 + semi, p_mult)
                _add_tone(buf, gp, gn, (0.20 * np.sin(2.0 * math.pi * gf * gt) * np.exp(-gt * 9.0)).astype(np.float32))
        ride_hits = (0.0, 0.33 + sw * 0.25, 0.50, 0.78 + sw * 0.20)
        for hit in ride_hits:
            pos = min(n_total - 16, max(0, int(n_total * hit)))
            hn = min(int(sr * 0.055), n_total - pos)
            if hn > 8:
                hat = np.diff(rng.normal(0.0, 0.14, size=hn).astype(np.float32), prepend=0.0)
                hat *= np.exp(-np.linspace(0.0, 4.8, hn, dtype=np.float32))
                _add_tone(buf, pos, hn, hat)

    elif g == "synth":
        # Pulsing octave sub-bass + detuned 16th arp + optional retro snare.
        if rich in ("rich", "lush"):
            sub_steps = 4
            ss = max(64, n_total // sub_steps)
            for i in range(sub_steps):
                pos = i * ss
                dn = min(ss, n_total - pos)
                if dn > 16:
                    t = np.arange(dn, dtype=np.float32) / sr
                    f0 = _midi_hz(36 + semi + (12 if i % 2 == 1 else 0), p_mult)
                    sb = 0.34 * np.sin(2.0 * math.pi * f0 * t) * (1.0 - np.exp(-t * 160.0)) * np.exp(-t * 7.5)
                    _add_tone(buf, pos, dn, sb.astype(np.float32))
        arp = [60 + semi, 64 + semi, 67 + semi, 72 + semi, 67 + semi, 71 + semi]
        if rich == "lush":
            arp = arp + [76 + semi, 72 + semi]
        step = max(64, n_total // len(arp))
        for i, midi in enumerate(arp):
            pos = i * step
            dn = min(int(step * 1.18), n_total - pos)
            if dn <= 16:
                continue
            t = np.arange(dn, dtype=np.float32) / sr
            f = _midi_hz(midi, p_mult)
            sweep = 0.5 + 0.9 * (i / max(1, len(arp) - 1))
            sig = np.zeros(dn, dtype=np.float32)
            max_h = 7 if rich == "lush" else (6 if rich == "rich" else 4)
            for h in range(1, max_h):
                sig += (1.0 / h) * np.sin(2.0 * math.pi * f * h * t) * math.exp(-h * (0.75 / max(0.3, bright * sweep)))
            sig += 0.28 * np.sin(2.0 * math.pi * (f * 1.007) * t)
            if rich == "lush":
                sig += 0.22 * np.sin(2.0 * math.pi * (f * 0.993) * t)
            env = np.minimum(1.0, t * 180.0) * np.exp(-t * 6.0)
            _add_tone(buf, pos, dn, (0.40 * sig * env).astype(np.float32))
        if rich in ("rich", "lush"):
            sp = int(n_total * 0.50)
            sn = min(int(sr * 0.08), n_total - sp)
            if sn > 10:
                st = np.arange(sn, dtype=np.float32) / sr
                snare = (0.28 * rng.normal(0.0, 1.0, size=sn).astype(np.float32) + 0.20 * np.sin(2.0 * math.pi * 180.0 * st)) * np.exp(-st * 28.0)
                _add_tone(buf, sp, sn, snare.astype(np.float32))

    elif g == "classic":
        # Warm cello root-fifth drone + harp/pizzicato triad + celesta bell shimmer.
        if rich in ("rich", "lush"):
            ct = np.arange(n_total, dtype=np.float32) / sr
            fc1 = _midi_hz(48 + semi, p_mult)
            fc2 = _midi_hz(55 + semi, p_mult)
            drone = (0.22 * np.sin(2.0 * math.pi * fc1 * ct) + 0.16 * np.sin(2.0 * math.pi * fc2 * ct))
            drone *= np.maximum(0.0, np.sin(np.linspace(0.0, math.pi, n_total, dtype=np.float32))) ** 0.85
            buf += drone.astype(np.float32)
        notes = [60 + semi, 64 + semi, 67 + semi, 72 + semi]
        if rich == "lush":
            notes = [60 + semi, 64 + semi, 67 + semi, 71 + semi, 72 + semi, 76 + semi]
        step = max(96, n_total // (len(notes) + 1))
        for i, midi in enumerate(notes):
            pos = i * step
            dn = max(64, n_total - pos)
            t = np.arange(dn, dtype=np.float32) / sr
            f = _midi_hz(midi, p_mult)
            tone = (
                np.sin(2.0 * math.pi * f * t)
                + 0.45 * np.sin(4.0 * math.pi * f * t) * np.exp(-t * 9.0)
                + 0.18 * np.sin(6.0 * math.pi * f * t) * np.exp(-t * 15.0)
            )
            env = (1.0 - np.exp(-t * 240.0)) * np.exp(-t * 4.2)
            _add_tone(buf, pos, dn, (0.40 * tone * env).astype(np.float32))
        if rich == "lush":
            cp = int(n_total * 0.45)
            cn = max(64, n_total - cp)
            t = np.arange(cn, dtype=np.float32) / sr
            fc = _midi_hz(84 + semi, p_mult)
            _add_tone(buf, cp, cn, (0.16 * np.sin(2.0 * math.pi * fc * t) * np.exp(-t * 6.5)).astype(np.float32))

    elif g == "metal":
        # Tight palm-muted chug power chords (root+5th+octave) + sub bass + double kick + crash tail.
        roots = [40 + semi, 40 + semi, 43 + semi, 40 + semi, 45 + semi]
        if rich == "lush":
            roots.append(47 + semi)
        step = max(64, n_total // len(roots))
        for i, midi in enumerate(roots):
            pos = i * step
            dn = min(int(step * 0.94), n_total - pos)
            if dn <= 16:
                continue
            t = np.arange(dn, dtype=np.float32) / sr
            f1 = _midi_hz(midi, p_mult)
            f2 = _midi_hz(midi + 7, p_mult)
            f3 = _midi_hz(midi + 12, p_mult)
            raw = 0.65 * np.sin(2.0 * math.pi * f1 * t) + 0.48 * np.sin(2.0 * math.pi * f2 * t)
            if rich != "simple":
                raw += 0.34 * np.sin(2.0 * math.pi * f3 * t)
            raw += 0.30 * np.sin(4.0 * math.pi * f1 * t)
            driven = np.tanh(raw * (3.6 * bright))
            env = (1.0 - np.exp(-t * 280.0)) * np.exp(-t * 8.5)
            _add_tone(buf, pos, dn, (0.50 * driven * env).astype(np.float32))
            if rich in ("rich", "lush"):
                kt = np.arange(min(int(sr * 0.065), dn), dtype=np.float32) / sr
                if kt.size > 8:
                    kf = 150.0 * np.exp(-kt * 32.0) + 52.0
                    kick = 0.38 * np.sin(2.0 * math.pi * np.cumsum(kf) / sr) * np.exp(-kt * 25.0)
                    _add_tone(buf, pos, kt.size, kick.astype(np.float32))
        if rich == "lush":
            cp = int(n_total * 0.72)
            cn = n_total - cp
            if cn > 16:
                ct = np.linspace(0.0, 3.8, cn, dtype=np.float32)
                crash = np.diff(rng.normal(0.0, 0.14, size=cn).astype(np.float32), prepend=0.0) * np.exp(-ct)
                _add_tone(buf, cp, cn, crash.astype(np.float32))

    elif g in ("dnb", "jungle"):
        # Reese/808 sub bass glide + crisp chopped breakbeat + jungle rave stab.
        sub_t = np.arange(n_total, dtype=np.float32) / sr
        sub_f = _midi_hz(33 + semi if g == "dnb" else 35 + semi, p_mult)
        if rich in ("rich", "lush"):
            glide = sub_f * (1.0 + 0.08 * np.sin(2.0 * math.pi * 1.4 * sub_t))
            sub_sig = (
                0.42 * np.sin(2.0 * math.pi * np.cumsum(glide) / sr)
                + 0.16 * np.sin(2.0 * math.pi * np.cumsum(glide * 1.01) / sr)
            )
            buf += (np.tanh(sub_sig * 1.4) * (1.0 - np.exp(-sub_t * 60.0)) * np.exp(-sub_t * 1.9)).astype(np.float32)
        else:
            sub_env = (1.0 - np.exp(-sub_t * 60.0)) * np.exp(-sub_t * 2.2)
            buf += (0.48 * np.sin(2.0 * math.pi * sub_f * sub_t) * sub_env).astype(np.float32)

        pattern = (
            ((0.0, "K"), (0.15, "H"), (0.28, "S"), (0.46, "H"), (0.56, "K"), (0.66, "H"), (0.78, "S"), (0.89, "H"))
            if g == "dnb"
            else ((0.0, "K"), (0.12, "H"), (0.22, "S"), (0.34, "H"), (0.41, "K"), (0.50, "S"), (0.60, "H"), (0.71, "K"), (0.81, "S"), (0.90, "H"))
        )
        for frac, kind in pattern:
            pos = int(n_total * frac)
            if kind == "K":
                kn = min(int(sr * 0.095), n_total - pos)
                if kn > 8:
                    kt = np.arange(kn, dtype=np.float32) / sr
                    freq = 148.0 * np.exp(-kt * 29.0) + 48.0
                    kick = np.sin(2.0 * math.pi * np.cumsum(freq) / sr) * np.exp(-kt * 21.0)
                    _add_tone(buf, pos, kn, (0.72 * kick).astype(np.float32))
            elif kind == "S":
                sn = min(int(sr * 0.080), n_total - pos)
                if sn > 8:
                    st = np.arange(sn, dtype=np.float32) / sr
                    body = 0.34 * np.sin(2.0 * math.pi * 205.0 * st) * np.exp(-st * 26.0)
                    noise = rng.normal(0.0, 0.38, size=sn).astype(np.float32) * np.exp(-st * 28.0)
                    _add_tone(buf, pos, sn, (body + noise).astype(np.float32))
            else:
                hn = min(int(sr * 0.032), n_total - pos)
                if hn > 6:
                    ht = np.linspace(0.0, 6.0, hn, dtype=np.float32)
                    hat = np.diff(rng.normal(0.0, 0.16, size=hn).astype(np.float32), prepend=0.0) * np.exp(-ht)
                    _add_tone(buf, pos, hn, hat.astype(np.float32))
        if g == "jungle" and rich in ("rich", "lush"):
            rp = int(n_total * 0.04)
            rn = min(int(sr * 0.24), n_total - rp)
            if rn > 16:
                rt = np.arange(rn, dtype=np.float32) / sr
                stab = sum(np.sin(2.0 * math.pi * _midi_hz(m + semi, p_mult) * rt) for m in (57, 60, 64, 67))
                _add_tone(buf, rp, rn, (0.14 * np.tanh(stab * 0.8) * np.exp(-rt * 7.5)).astype(np.float32))

    else:
        # ambience: lush fifth+ninth+eleventh shimmer pad + gentle breathing LFO + chime.
        t = np.arange(n_total, dtype=np.float32) / sr
        chord = [48 + semi, 55 + semi, 62 + semi, 64 + semi]
        if rich in ("rich", "lush"):
            chord.append(69 + semi)
        if rich == "lush":
            chord.append(74 + semi)
        pad = np.zeros(n_total, dtype=np.float32)
        for i, midi in enumerate(chord):
            f = _midi_hz(midi, p_mult)
            pad += 0.22 * np.sin(2.0 * math.pi * f * t + i * 0.4)
            if rich != "simple":
                pad += 0.11 * np.sin(2.0 * math.pi * (f * 1.005) * t)
        lfo = 0.86 + 0.14 * np.sin(2.0 * math.pi * 1.8 * t)
        env = np.maximum(0.0, np.sin(np.linspace(0.0, math.pi, n_total, dtype=np.float32))) ** 1.15
        buf += (pad * lfo * env).astype(np.float32)
        if rich in ("rich", "lush"):
            cp = int(n_total * 0.35)
            cn = max(64, n_total - cp)
            ct = np.arange(cn, dtype=np.float32) / sr
            fc = _midi_hz(84 + semi, p_mult)
            _add_tone(buf, cp, cn, (0.16 * np.sin(2.0 * math.pi * fc * ct) * np.exp(-ct * 4.5)).astype(np.float32))

    if intens != 1.0:
        buf = np.tanh(buf * intens) if intens > 1.05 else (buf * intens)

    fade = min(128, n_total // 8)
    if fade > 2:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        buf[:fade] *= ramp
        buf[-fade:] *= ramp[::-1]

    dest = _write_wav_mono16(Path(out_wav), buf, sample_rate=sr)
    return dest, float(n_total) / float(sr)


def _wav_duration_s(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as wf:
            sr = wf.getframerate()
            return float(wf.getnframes()) / float(sr) if sr > 0 else 0.75
    except Exception:
        return 0.75


def render_music_snippet_sentence_wav(
    app_id: str,
    text: str,
    out_wav: Path | str,
    genre: str = "auto",
    mood: str = "idle",
    rooms_dir: Optional[Path | str] = None,
    pitch_mult: float = 1.0,
    speed_mult: float = 1.0,
    richness: str = "rich",
    intensity: float = 1.0,
    swing: float = 0.14,
) -> Optional[Tuple[Path, float, str]]:
    """Return a user-dropped snippet if present, else synthesize a procedural genre riff."""
    resolved = resolve_music_genre(app_id, genre)
    user_clips = discover_user_snippets(app_id, resolved, rooms_dir=rooms_dir)
    if user_clips:
        seed = int(hashlib.blake2b(str(text or "").encode("utf-8"), digest_size=4).hexdigest(), 16)
        picked = user_clips[seed % len(user_clips)]
        dest = Path(out_wav)
        if picked.suffix.lower() == ".wav":
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(picked, dest)
            return dest, _wav_duration_s(dest), f"music_user:{resolved}"
        return picked, 0.9, f"music_user:{resolved}"

    dest, dur_s = synthesize_genre_snippet_wav(
        resolved,
        out_wav,
        mood=mood,
        text=text,
        pitch_mult=pitch_mult,
        speed_mult=speed_mult,
        richness=richness,
        intensity=intensity,
        swing=swing,
    )
    return dest, dur_s, f"music:{resolved}"


def _music_pipeline_synth(payload: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    app_id = str(ctx.get("app_id") or "default")
    req_genre = str(ctx.get("genre") or "auto")
    resolved = resolve_music_genre(app_id, req_genre)
    text = str(payload.get("text") or "")
    out_wav = ctx.get("out_wav")
    rendered = None
    label = f"music:{resolved}"
    if out_wav:
        res = render_music_snippet_sentence_wav(
            app_id,
            text,
            out_wav,
            genre=resolved,
            mood=str(ctx.get("mood") or "idle"),
            rooms_dir=ctx.get("rooms_dir"),
            pitch_mult=float(ctx.get("pitch_mult", 1.0) or 1.0),
            speed_mult=float(ctx.get("speed_mult", 1.0) or 1.0),
        )
        if res is not None:
            rendered, _dur, label = str(res[0]), res[1], res[2]
    return {
        "engine": "music_snippets",
        "genre": resolved,
        "label": label,
        "wav_path": rendered,
    }


register_synth_layer("music_snippets", _music_pipeline_synth)
