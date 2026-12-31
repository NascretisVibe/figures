"""Per-app procedural retro/mechanical/instrument & radio WAV voice blips + custom sound packs."""

import math
from pathlib import Path
import random
import shutil
import struct
import subprocess
import threading
import time
from typing import Dict
import wave

from .dandy_voice import synthesize_dandy_utterance
from .music_snippets import render_music_snippet_sentence_wav
from .rooms import pick_custom_sound, sanitize_room_id
from .speech import (
    DEFAULT_EXTERNAL_AUDIO_ROOT,
    resolve_external_audio_root,
    VOICE_MODES,
    apply_cadence_to_speech_text,
    build_microchop_bank,
    discover_letter_bank,
    find_akwf_waveform,
    find_microchop_sources,
    list_animalese_banks,
    load_akwf_cycle,
    render_animalese_sentence_wav,
    render_microchop_sentence_wav,
    render_wavetable_sentence_wav,
    synth_wavetable_blip,
)
from .voice_engines import (
    TRACKER_FALLBACK_PRESET_ID,
    UTAU_FORMANT_PRESET_ID,
    discover_bytebeat_files,
    discover_tracker_modules,
    discover_utau_banks,
    render_animalese_js_sentence_wav,
    render_bytebeat_sentence_wav,
    render_chimera_vocal_wav,
    render_fm_chiptune_sentence_wav,
    render_gemini_tts_sentence_wav,
    render_gibberlink_sentence_wav,
    render_klatt_vocoder_sentence_wav,
    render_oscilloscope_vocal_wav,
    render_purple_trombone_beatbox_wav,
    render_samuel_sentence_wav,
    render_tracker_sentence_wav,
    render_tracker_snippet_wav,
    render_utau_sentence_wav,
    resolve_voice_for_mood,
)

SAMPLE_RATE = 22050

SENTENCE_VOICE_MODES = (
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


class AudioScopeMonitor:
    """Thread-safe live PCM tap exposing real-time mono waveform or stereo XY points for CRT scopes."""

    def __init__(self):
        self._lock = threading.Lock()
        self._start_ts = 0.0
        self._duration_s = 0.0
        self._sr = SAMPLE_RATE
        self._left = None
        self._right = None
        self._is_stereo = False
        # Live desktop monitor tap (PipeWire / PulseAudio)
        self._live_left = None
        self._live_right = None
        self._live_sr = SAMPLE_RATE
        self._live_ts = 0.0
        self._tap_proc = None
        self._tap_stop = threading.Event()
        self._tap_thread = None

    @property
    def desktop_tap_active(self) -> bool:
        return bool(self._tap_proc is not None and self._tap_proc.poll() is None)

    def push_live_pcm(self, raw_int16_bytes, channels=2, sample_rate=SAMPLE_RATE):
        """Ingest raw signed 16-bit LE PCM samples into the live desktop oscilloscope ring."""
        try:
            import numpy as np

            if not raw_int16_bytes:
                return False
            arr = np.frombuffer(raw_int16_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            if int(channels) == 2 and arr.size >= 2:
                arr = arr[: (arr.size // 2) * 2]
                left = arr[0::2]
                right = arr[1::2]
            else:
                left = arr
                right = arr
            max_keep = max(512, int(sample_rate) // 8)
            if left.size > max_keep:
                left = left[-max_keep:]
                right = right[-max_keep:]
        except Exception:
            return False
        with self._lock:
            self._live_left = left.copy()
            self._live_right = right.copy()
            self._live_sr = max(1, int(sample_rate))
            self._live_ts = time.monotonic()
        return True

    def start_desktop_tap(self, sample_rate=SAMPLE_RATE):
        """Start an opt-in PipeWire/PulseAudio monitor tap feeding live XY Lissajous oscilloscope data."""
        if self.desktop_tap_active:
            return True, "Live desktop scope already running."
        sr = max(8000, int(sample_rate or SAMPLE_RATE))
        cmd = None
        if shutil.which("parec"):
            cmd = ["parec", "--format=s16le", "--channels=2", f"--rate={sr}", "--device=@DEFAULT_MONITOR@"]
        elif shutil.which("pw-record"):
            cmd = ["pw-record", "--format", "s16", "--channels", "2", "--rate", str(sr), "-"]
        if cmd is None:
            return False, "Neither parec nor pw-record found on PATH."
        self._tap_stop.clear()
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError as exc:
            return False, f"Could not start desktop audio tap: {exc}"
        self._tap_proc = proc

        def _reader():
            chunk_bytes = 2048
            try:
                while not self._tap_stop.is_set() and proc.poll() is None:
                    data = proc.stdout.read(chunk_bytes) if proc.stdout else b""
                    if not data:
                        break
                    self.push_live_pcm(data, channels=2, sample_rate=sr)
            except Exception:
                pass

        t = threading.Thread(target=_reader, daemon=True)
        self._tap_thread = t
        t.start()
        return True, f"Live desktop audio scope active ({cmd[0]})."

    def stop_desktop_tap(self):
        """Cleanly stop the background desktop audio monitor subprocess."""
        self._tap_stop.set()
        proc = self._tap_proc
        self._tap_proc = None
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
            except OSError:
                pass
        with self._lock:
            self._live_left = None
            self._live_right = None
            self._live_ts = 0.0

    def clear(self):
        with self._lock:
            self._left = None
            self._right = None
            self._duration_s = 0.0
            self._is_stereo = False

    def load_wav_playback(self, wav_path, start_ts=None):
        p = Path(wav_path)
        if not p.is_file() or p.suffix.lower() != ".wav":
            return False
        try:
            import numpy as np

            with wave.open(str(p), "rb") as wf:
                nch = wf.getnchannels()
                sw = wf.getsampwidth()
                sr = wf.getframerate()
                nframes = wf.getnframes()
                if sw != 2 or nframes <= 0 or nch not in (1, 2):
                    return False
                raw = wf.readframes(min(nframes, sr * 20))
            data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            if nch == 2:
                left = data[0::2]
                right = data[1::2]
                is_stereo = True
            else:
                left = data
                right = data
                is_stereo = False
            dur_s = float(left.size) / float(max(1, sr))
        except Exception:
            return False
        with self._lock:
            self._start_ts = float(start_ts) if start_ts is not None else time.monotonic()
            self._duration_s = dur_s
            self._sr = max(1, int(sr))
            self._left = left
            self._right = right
            self._is_stereo = is_stereo
        return True

    def sample_window(self, now_ts=None, max_points=160):
        cur_t = float(now_ts) if now_ts is not None else time.monotonic()
        # Prefer fresh live desktop monitor samples (stereo XY Lissajous) when active
        with self._lock:
            if self._live_left is not None and (cur_t - self._live_ts) <= 0.35 and self._live_left.size >= 8:
                seg_l = self._live_left
                seg_r = self._live_right
                rms = float((seg_l ** 2 + seg_r ** 2).mean() ** 0.5)
                n_pts = max(16, min(int(max_points), int(seg_l.size)))
                if seg_l.size > n_pts:
                    step = max(1, seg_l.size // n_pts)
                    seg_l = seg_l[::step][:n_pts]
                    seg_r = seg_r[::step][:n_pts]
                pts = [(float(max(-1.0, min(1.0, x))), float(max(-1.0, min(1.0, y)))) for x, y in zip(seg_l, seg_r)]
                return {"mode": "xy", "points": pts, "rms": rms, "source": "desktop"}
            if self._left is None or self._duration_s <= 0.0:
                return None
            elapsed = cur_t - self._start_ts
            if elapsed < -0.02 or elapsed > (self._duration_s + 0.05):
                return None
            sr = self._sr
            left = self._left
            right = self._right
            is_stereo = self._is_stereo

        win_n = max(64, int(sr * 0.032))
        start_idx = max(0, min(max(0, left.size - 1), int(max(0.0, elapsed) * sr)))
        end_idx = min(left.size, start_idx + win_n)
        if end_idx - start_idx < 8:
            return None
        seg_l = left[start_idx:end_idx]
        seg_r = right[start_idx:end_idx]
        rms = float((seg_l ** 2 + seg_r ** 2).mean() ** 0.5)
        n_pts = max(16, min(int(max_points), int(seg_l.size)))
        if seg_l.size > n_pts:
            step = max(1, seg_l.size // n_pts)
            seg_l = seg_l[::step][:n_pts]
            seg_r = seg_r[::step][:n_pts]
        if is_stereo:
            pts = [(float(max(-1.0, min(1.0, x))), float(max(-1.0, min(1.0, y)))) for x, y in zip(seg_l, seg_r)]
            return {"mode": "xy", "points": pts, "rms": rms}
        m = max(1, seg_l.size - 1)
        pts = [(float(-1.0 + 2.0 * (i / m)), float(max(-1.0, min(1.0, y)))) for i, y in enumerate(seg_l)]
        return {"mode": "waveform", "points": pts, "rms": rms}


def render_synth_sentence_wav(
    text,
    style="gimp",
    out_path=None,
    pitch_mult=1.0,
    speed_mult=1.0,
    sample_rate=SAMPLE_RATE,
):
    """Render procedural style blips into one smooth crossfaded continuous utterance WAV."""
    import numpy as np

    clean_text = " ".join((text or "").replace("\n", " \n ").split())[:220]
    if not clean_text or not any(ch.isalnum() for ch in clean_text):
        return None
    if out_path is None:
        raise ValueError("out_path is required for render_synth_sentence_wav")

    sr = max(8000, int(sample_rate))
    p_mult = max(0.45, min(2.2, float(pitch_mult or 1.0)))
    s_mult = max(0.4, min(2.5, float(speed_mult or 1.0)))
    inv_spd = 1.0 / s_mult
    xfade_n = max(8, int(sr * 0.011))
    space_gap = max(8, int(sr * 0.042 * inv_spd))
    comma_gap = max(12, int(sr * 0.100 * inv_spd))
    stop_gap = max(16, int(sr * 0.175 * inv_spd))

    base_cache = [np.asarray(_synth_samples(style, variant=v), dtype=np.float32) for v in range(4)]
    chunks = []
    cursor = 0
    alnum_idx = 0
    max_total = int(sr * 10.0)

    for pos, ch in enumerate(clean_text):
        if cursor >= max_total:
            break
        if ch.isalnum():
            raw = base_cache[(ord(ch.lower()) + alnum_idx) % 4]
            # Mild stride over long utterances keeps cadence lively without bogging down
            if len(raw) < 32:
                continue
            # Check clause inflection
            inf = "statement"
            alnum_after = 0
            for cj in clean_text[pos + 1 :]:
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
            semi = ((alnum_idx * 19 + ord(ch.lower())) % 5 - 2) * 0.4
            if inf == "question" and alnum_after <= 1:
                semi += 2.5
            elif inf == "exclaim" and alnum_after <= 1:
                semi += 1.2
            ratio = max(0.5, p_mult * (2.0 ** (semi / 12.0)))
            out_len = max(48, int(round((len(raw) * inv_spd) / ratio)))
            x_old = np.linspace(0.0, 1.0, len(raw), endpoint=False)
            x_new = np.linspace(0.0, 1.0, out_len, endpoint=False)
            seg = np.interp(x_new, x_old, raw).astype(np.float32)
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
        buf *= 0.50 / peak

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.rint(buf * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(target), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return target, round(total_len / float(sr), 3)

STYLE_CATALOG = [
    # App Companions
    {
        "id": "gimp",
        "label": "GIMP — Wilber",
        "group": "App Companions",
        "description": "Undertale-inspired retro square/triangle blip.",
    },
    {
        "id": "krita",
        "label": "Krita — Kiki",
        "group": "App Companions",
        "description": "Animal Crossing-inspired chirpy rising sine+harmonic syllable.",
    },
    {
        "id": "inkscape",
        "label": "Inkscape — Ink-tan",
        "group": "App Companions",
        "description": "Crisp plucked marimba/vector pentatonic ping.",
    },
    {
        "id": "audacity",
        "label": "Audacity — Audi-tan",
        "group": "App Companions",
        "description": "Chopped sentence-mixed multi-burst formant stutter.",
    },
    {
        "id": "cachyos",
        "label": "CachyOS — Cachy-tan",
        "group": "App Companions",
        "description": "Tactile mechanical keyboard switch click + low thock.",
    },
    {
        "id": "kde_kori",
        "label": "KDE — Kori",
        "group": "KDEvalley Dragons",
        "description": "Harmony 2 theme micro-chops (soft Ocean water-marimba fallback chime).",
    },
    {
        "id": "kde_konqi",
        "label": "KDE — Konqi",
        "group": "KDEvalley Dragons",
        "description": "KDE-for-GNOME classic piano micro-chops (bright chime fallback).",
    },
    {
        "id": "kde_katie",
        "label": "KDE — Katie",
        "group": "KDEvalley Dragons",
        "description": "KDE Ocean theme micro-chops (warm mellow chime fallback).",
    },
    # Antigravity Roster
    {
        "id": "antigravity_tan",
        "label": "Antigravity-tan (Fairy Chibi)",
        "group": "Antigravity Roster",
        "description": "Sparkly crystalline fairy-chibi bell chime.",
    },
    {
        "id": "antigravity",
        "label": "Antigravity Neon (Orchestrator)",
        "group": "Antigravity Roster",
        "description": "Clean glassy neon synth harmonic ping.",
    },
    {
        "id": "antigravity_helium",
        "label": "Helium Agent",
        "group": "Antigravity Roster",
        "description": "Buoyant airy solar-gold dual-bubble chime.",
    },
    {
        "id": "antigravity_helium_solo",
        "label": "Helium Solo",
        "group": "Antigravity Roster",
        "description": "Crisp radiant golden-sky harmonic bell ping.",
    },
    {
        "id": "antigravity_hydrogen",
        "label": "Hydrogen Agent (Legacy)",
        "group": "Antigravity Roster",
        "description": "Fast high-pitched nimble dual-pip chime.",
    },
    {
        "id": "antigravity_carbon",
        "label": "Carbon Architect (Orchestrator)",
        "group": "Antigravity Roster",
        "description": "Deep graphite bass-marimba thrum + crystal harmonic glint.",
    },
    {
        "id": "antigravity_neon_agent",
        "label": "Neon Worker (Chibi)",
        "group": "Antigravity Roster",
        "description": "Sparkly high-octave neon twin-harmonic ping.",
    },
    {
        "id": "antigravity_hydrogen_solo",
        "label": "Hydrogen Solo (Legacy)",
        "group": "Antigravity Roster",
        "description": "Crisp airy ice-blue wind-chime ping.",
    },
    {
        "id": "antigravity_opus",
        "label": "Claude Opus (Orchestrator)",
        "group": "Antigravity Roster",
        "description": "Warm classical harp-string / wooden fountain-pen pluck.",
    },
    {
        "id": "antigravity_sonnet_solo",
        "label": "Claude Sonnet (Solo)",
        "group": "Antigravity Roster",
        "description": "Cozy warm marimba workshop double-tap.",
    },
    {
        "id": "antigravity_sonnet",
        "label": "Claude Sonnet (Chibi)",
        "group": "Antigravity Roster",
        "description": "Bright workshop marimba double-tap.",
    },
    {
        "id": "antigravity_nanobanana",
        "label": "Nano Banana (Chibi)",
        "group": "Antigravity Roster",
        "description": "Playful bouncy arcade-synth pop-boop.",
    },
    # Radio & Mood SFX
    {
        "id": "gibberlink",
        "label": "GibberLink FSK Data Burst",
        "group": "Radio & Mood SFX",
        "description": "ggwave-inspired 7-tone FSK acoustic data chirp burst.",
    },
    {
        "id": "hellschreiber",
        "label": "Hellschreiber Radio Telemetry",
        "group": "Radio & Mood SFX",
        "description": "Feld-Hell 122.5-baud CW dot-matrix radio telemetry burst.",
    },
    {
        "id": "happy",
        "label": "Happy Mood Chime",
        "group": "Radio & Mood SFX",
        "description": "Cheerful 3-note rising triad chime.",
    },
    {
        "id": "alert",
        "label": "Alert Ping",
        "group": "Radio & Mood SFX",
        "description": "Snappy 2-tone attention ping.",
    },
    {
        "id": "crash",
        "label": "Session Terminated Crash",
        "group": "Radio & Mood SFX",
        "description": "Descending retro error / walkout chime.",
    },
]


def list_sound_styles():
    """Return metadata dicts for all supported companion voice and radio/mood SFX styles."""
    return [dict(item) for item in STYLE_CATALOG]


def _synth_samples(style, variant=0):
    rng = random.Random(100 + variant * 17)
    style = (style or "gimp").strip().lower()

    if style == "gimp":
        # Undertale-inspired retro square/triangle blip
        dur = 0.058
        n = int(SAMPLE_RATE * dur)
        freq = 250.0 + (variant % 4) * 26.0
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            env = min(1.0, i / 120.0) * max(0.0, 1.0 - (i / n) ** 1.3)
            sq = 1.0 if math.sin(2.0 * math.pi * freq * t) >= 0 else -1.0
            tri = 2.0 * abs(2.0 * ((freq * t) % 1.0) - 1.0) - 1.0
            val = (0.55 * sq + 0.45 * tri) * env * 0.28
            samples.append(val)
        return samples

    if style == "krita":
        # Animal Crossing-inspired chirpy rising sine+harmonic syllable
        dur = 0.068
        n = int(SAMPLE_RATE * dur)
        f0 = 510.0 + (variant % 4) * 58.0
        samples = []
        phase = 0.0
        for i in range(n):
            frac = i / n
            env = math.sin(math.pi * frac) ** 0.7
            freq = f0 * (1.0 + 0.28 * math.sin(math.pi * frac))
            phase += 2.0 * math.pi * freq / SAMPLE_RATE
            val = (0.75 * math.sin(phase) + 0.25 * math.sin(2.0 * phase)) * env * 0.30
            samples.append(val)
        return samples

    if style == "inkscape":
        # Crisp plucked marimba/vector pentatonic ping
        dur = 0.080
        n = int(SAMPLE_RATE * dur)
        pentatonic = (523.25, 587.33, 659.25, 783.99, 880.0)
        freq = pentatonic[variant % len(pentatonic)]
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            env = min(1.0, i / 50.0) * math.exp(-t * 36.0)
            val = (
                0.7 * math.sin(2.0 * math.pi * freq * t)
                + 0.3 * math.sin(4.0 * math.pi * freq * t) * math.exp(-t * 60.0)
            ) * env * 0.34
            samples.append(val)
        return samples

    if style == "audacity":
        # Chopped sentence-mixed multi-burst formant stutter
        dur = 0.078
        n = int(SAMPLE_RATE * dur)
        f_a = 180.0 + (variant % 3) * 45.0
        f_b = 420.0 + ((variant + 1) % 4) * 90.0
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            seg = (i * 3) // n
            freq = f_a if seg in (0, 2) else f_b
            gate = 1.0 if ((i % (n // 3)) < (n // 4)) else 0.1
            env = min(1.0, i / 40.0) * max(0.0, 1.0 - (i / n) * 0.5) * gate
            saw = 2.0 * ((freq * t) % 1.0) - 1.0
            formant = math.sin(2.0 * math.pi * (freq * 2.5) * t)
            samples.append((0.5 * saw + 0.5 * formant) * env * 0.25)
        return samples

    if style in ("kde_kori", "kde_konqi", "kde_katie"):
        # Gentle glassy KDE Ocean-inspired water-marimba harmonic blip
        dur = 0.068
        n = int(SAMPLE_RATE * dur)
        scale_map = {
            "kde_kori": (392.00, 440.00, 493.88, 587.33),
            "kde_konqi": (493.88, 587.33, 659.25, 783.99),
            "kde_katie": (329.63, 392.00, 440.00, 523.25),
        }
        f0 = scale_map[style][variant % 4]
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            env = min(1.0, i / 42.0) * math.exp(-t * 36.0)
            drop = 1.0 + 0.06 * math.exp(-t * 90.0)
            tone = (
                0.70 * math.sin(2.0 * math.pi * f0 * drop * t)
                + 0.22 * math.sin(2.0 * math.pi * (f0 * 2.0) * t) * math.exp(-t * 58.0)
                + 0.08 * math.sin(2.0 * math.pi * (f0 * 3.0) * t) * math.exp(-t * 82.0)
            )
            samples.append(tone * env * 0.29)
        return samples

    if style == "cachyos":
        # Tactile mechanical keyboard switch click + low thock
        dur = 0.048
        n = int(SAMPLE_RATE * dur)
        thock_f = 155.0 + (variant % 4) * 18.0
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            click_env = math.exp(-t * 260.0)
            thock_env = math.exp(-t * 85.0)
            noise = rng.uniform(-1.0, 1.0) * click_env * 0.55
            thock = math.sin(2.0 * math.pi * thock_f * t) * thock_env * 0.45
            samples.append((noise + thock) * 0.42)
        return samples

    if style == "antigravity_tan":
        # Sparkly crystalline fairy-chibi bell chime
        dur = 0.068
        n = int(SAMPLE_RATE * dur)
        chimes = (783.99, 880.0, 987.77, 1174.66)
        f0 = chimes[variant % len(chimes)]
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            env = min(1.0, i / 28.0) * math.exp(-t * 42.0)
            tone = (
                0.58 * math.sin(2.0 * math.pi * f0 * t)
                + 0.28 * math.sin(2.0 * math.pi * (f0 * 2.0) * t) * math.exp(-t * 55.0)
                + 0.14 * math.sin(2.0 * math.pi * (f0 * 3.0) * t) * math.exp(-t * 85.0)
            )
            samples.append(tone * env * 0.27)
        return samples

    if style == "antigravity":
        # Clean glassy neon synth harmonic ping (Neon Orchestrator)
        dur = 0.072
        n = int(SAMPLE_RATE * dur)
        f0 = 587.33 + (variant % 4) * 65.0
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            env = min(1.0, i / 70.0) * math.exp(-t * 32.0)
            tone = (
                0.68 * math.sin(2.0 * math.pi * f0 * t)
                + 0.32 * math.sin(2.0 * math.pi * (f0 * 1.5) * t) * math.exp(-t * 48.0)
            )
            samples.append(tone * env * 0.30)
        return samples

    if style == "antigravity_helium":
        # Buoyant airy solar-gold dual-bubble chime (Helium Worker)
        dur = 0.066
        n = int(SAMPLE_RATE * dur)
        notes = (698.46, 783.99, 880.00, 1046.50)
        f1 = notes[variant % len(notes)]
        f2 = f1 * 1.1892  # bright floating minor-third lift
        half = n // 2
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            frac = (i if i < half else (i - half)) / max(1, half)
            base_f = f1 if i < half else f2
            glide = 1.0 + 0.08 * frac
            li = i if i < half else (i - half)
            env = min(1.0, li / 32.0) * math.exp(-li / (SAMPLE_RATE * 0.022))
            tone = (
                0.72 * math.sin(2.0 * math.pi * base_f * glide * t)
                + 0.28 * math.sin(2.0 * math.pi * (base_f * 2.0) * glide * t) * math.exp(-frac * 2.2)
            )
            samples.append(tone * env * 0.28)
        return samples

    if style == "antigravity_helium_solo":
        # Crisp radiant golden-sky harmonic bell ping (Helium Solo)
        dur = 0.078
        n = int(SAMPLE_RATE * dur)
        chimes = (587.33, 659.25, 783.99, 880.00)
        f0 = chimes[variant % len(chimes)]
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            env = min(1.0, i / 42.0) * math.exp(-t * 30.0)
            tone = (
                0.66 * math.sin(2.0 * math.pi * f0 * t)
                + 0.24 * math.sin(2.0 * math.pi * (f0 * 1.5) * t) * math.exp(-t * 40.0)
                + 0.10 * math.sin(2.0 * math.pi * (f0 * 2.0) * t) * math.exp(-t * 58.0)
            )
            samples.append(tone * env * 0.29)
        return samples

    if style == "antigravity_hydrogen":
        # Fast high-pitched nimble dual-pip chime (Hydrogen Worker)
        dur = 0.062
        n = int(SAMPLE_RATE * dur)
        f1 = 783.99 + (variant % 4) * 55.0
        f2 = f1 * 1.25
        samples = []
        half = n // 2
        for i in range(n):
            t = i / SAMPLE_RATE
            freq = f1 if i < half else f2
            local_i = i if i < half else (i - half)
            env = min(1.0, local_i / 35.0) * math.exp(-local_i / (SAMPLE_RATE * 0.018))
            samples.append(math.sin(2.0 * math.pi * freq * t) * env * 0.28)
        return samples

    if style == "antigravity_carbon":
        # Deep warm graphite bass-marimba thrum + crisp high diamond crystal harmonic glint
        dur = 0.082
        n = int(SAMPLE_RATE * dur)
        notes = (220.0, 246.94, 261.63, 293.66)
        f0 = notes[variant % len(notes)]
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            body_env = min(1.0, i / 55.0) * math.exp(-t * 26.0)
            glint_env = min(1.0, i / 18.0) * math.exp(-t * 95.0)
            tri = 2.0 * abs(2.0 * ((f0 * t) % 1.0) - 1.0) - 1.0
            body = 0.62 * math.sin(2.0 * math.pi * f0 * t) + 0.22 * tri
            diamond_glint = 0.24 * math.sin(2.0 * math.pi * (f0 * 6.0) * t) * glint_env
            samples.append((body * body_env + diamond_glint) * 0.34)
        return samples

    if style == "antigravity_neon_agent":
        # Sparkly high-octave neon twin-harmonic ping
        dur = 0.064
        n = int(SAMPLE_RATE * dur)
        f0 = 783.99 + (variant % 4) * 70.0
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            env = min(1.0, i / 40.0) * math.exp(-t * 38.0)
            tone = (
                0.6 * math.sin(2.0 * math.pi * f0 * t)
                + 0.4 * math.sin(2.0 * math.pi * (f0 * 2.0) * t) * math.exp(-t * 55.0)
            )
            samples.append(tone * env * 0.27)
        return samples

    if style == "antigravity_hydrogen_solo":
        # Crisp airy ice-blue wind-chime ping
        dur = 0.075
        n = int(SAMPLE_RATE * dur)
        chimes = (659.25, 739.99, 880.0, 987.77)
        f0 = chimes[variant % len(chimes)]
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            env = min(1.0, i / 50.0) * math.exp(-t * 34.0)
            tone = (
                0.72 * math.sin(2.0 * math.pi * f0 * t)
                + 0.28 * math.sin(2.0 * math.pi * (f0 * 1.5) * t)
            )
            samples.append(tone * env * 0.28)
        return samples

    if style == "antigravity_opus":
        # Warm classical harp-string / wooden fountain-pen pluck
        dur = 0.088
        n = int(SAMPLE_RATE * dur)
        notes = (293.66, 329.63, 392.0, 440.0)
        f0 = notes[variant % len(notes)]
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            env = min(1.0, i / 65.0) * math.exp(-t * 24.0)
            tone = (
                0.65 * math.sin(2.0 * math.pi * f0 * t)
                + 0.25 * math.sin(2.0 * math.pi * (f0 * 2.0) * t) * math.exp(-t * 38.0)
                + 0.10 * math.sin(2.0 * math.pi * (f0 * 3.0) * t) * math.exp(-t * 60.0)
            )
            samples.append(tone * env * 0.34)
        return samples

    if style in ("antigravity_sonnet_solo", "antigravity_sonnet"):
        # Cozy warm marimba workshop double-tap
        dur = 0.072
        n = int(SAMPLE_RATE * dur)
        base = 392.0 + (variant % 4) * 35.0
        f1 = base * (1.25 if style == "antigravity_sonnet" else 1.0)
        f2 = f1 * 1.25
        half = n // 2
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            freq = f1 if i < half else f2
            li = i if i < half else (i - half)
            env = min(1.0, li / 40.0) * math.exp(-li / (SAMPLE_RATE * 0.022))
            tone = 0.78 * math.sin(2.0 * math.pi * freq * t) + 0.22 * math.sin(4.0 * math.pi * freq * t)
            samples.append(tone * env * 0.30)
        return samples

    if style == "antigravity_nanobanana":
        # Playful bouncy arcade-synth pop-boop
        dur = 0.066
        n = int(SAMPLE_RATE * dur)
        f0 = 460.0 + (variant % 4) * 55.0
        samples = []
        phase = 0.0
        for i in range(n):
            frac = i / n
            env = math.sin(math.pi * frac) ** 0.65
            freq = f0 * (1.0 + 0.38 * math.sin(math.pi * frac))
            phase += 2.0 * math.pi * freq / SAMPLE_RATE
            samples.append((0.7 * math.sin(phase) + 0.3 * math.sin(2.0 * phase)) * env * 0.31)
        return samples

    if style == "gibberlink":
        # ggwave-inspired acoustic FSK data burst (~0.30s, 7 frequency-hopped carriers)
        dur = 0.30
        n = int(SAMPLE_RATE * dur)
        carriers = (1500.0, 1720.0, 1950.0, 2180.0, 2410.0, 2630.0, 2850.0)
        seq = [(variant * 3 + k * 2) % len(carriers) for k in range(7)]
        tone_count = len(seq)
        tone_len = max(1, n // tone_count)
        samples = []
        phase = 0.0
        for i in range(n):
            idx = min(tone_count - 1, i // tone_len)
            local_i = i - idx * tone_len
            frac = local_i / max(1, tone_len)
            # Smooth raised-cosine envelope per FSK symbol
            env = 0.5 * (1.0 - math.cos(2.0 * math.pi * frac))
            freq = carriers[seq[idx]]
            phase += 2.0 * math.pi * freq / SAMPLE_RATE
            samples.append((0.86 * math.sin(phase) + 0.14 * math.sin(2.0 * phase)) * env * 0.28)
        return samples

    if style == "hellschreiber":
        # Feld-Hellschreiber facsimile telemetry (~0.32s, 980 Hz CW @ ~122.5 baud dot matrix)
        dur = 0.32
        n = int(SAMPLE_RATE * dur)
        baud = 122.5
        sp_sym = max(1, int(SAMPLE_RATE / baud))
        patterns = (
            "1101011100101101011100110101110010110101",
            "1011101011010011101011010111010011011011",
            "1110010110111010010111011010110011101010",
            "1010111011001101011101010110110100111011",
        )
        pat = patterns[variant % len(patterns)]
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            sym_idx = (i // sp_sym) % len(pat)
            local_i = i % sp_sym
            bit = 1.0 if pat[sym_idx] == "1" else 0.08
            edge = min(1.0, local_i / 18.0, max(0.0, (sp_sym - local_i) / 18.0))
            fade = min(1.0, i / 120.0, max(0.0, (n - i) / 220.0))
            cw = 0.80 * math.sin(2.0 * math.pi * 980.0 * t) + 0.20 * math.sin(2.0 * math.pi * 1960.0 * t)
            radio_floor = rng.uniform(-0.04, 0.04)
            samples.append((cw * bit * edge + radio_floor) * fade * 0.32)
        return samples

    if style == "happy":
        # Cheerful 3-note rising triangle/sine triad chime
        dur = 0.18
        n = int(SAMPLE_RATE * dur)
        base = 523.25 + (variant % 3) * 32.0
        notes = (base, base * 1.25, base * 1.5)
        seg_len = max(1, n // 3)
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            idx = min(2, i // seg_len)
            li = i - idx * seg_len
            freq = notes[idx]
            env = min(1.0, li / 45.0) * math.exp(-li / (SAMPLE_RATE * 0.045))
            tri = 2.0 * abs(2.0 * ((freq * t) % 1.0) - 1.0) - 1.0
            tone = 0.65 * math.sin(2.0 * math.pi * freq * t) + 0.35 * tri
            samples.append(tone * env * 0.28)
        return samples

    if style == "alert":
        # Snappy 2-tone attention ping
        dur = 0.16
        n = int(SAMPLE_RATE * dur)
        notes = (784.0 + (variant % 3) * 40.0, 988.0 + (variant % 3) * 40.0)
        half = max(1, n // 2)
        samples = []
        for i in range(n):
            t = i / SAMPLE_RATE
            idx = 0 if i < half else 1
            li = i if i < half else (i - half)
            freq = notes[idx]
            env = min(1.0, li / 30.0) * math.exp(-li / (SAMPLE_RATE * 0.032))
            tone = 0.72 * math.sin(2.0 * math.pi * freq * t) + 0.28 * math.sin(4.0 * math.pi * freq * t)
            samples.append(tone * env * 0.30)
        return samples

    # "crash" — descending retro error / Session Terminated chime
    dur = 0.24
    n = int(SAMPLE_RATE * dur)
    samples = []
    notes = (440.0, 330.0, 220.0)
    for i in range(n):
        t = i / SAMPLE_RATE
        idx = min(2, (i * 3) // n)
        freq = notes[idx]
        env = max(0.0, 1.0 - (i / n) * 0.7)
        sq = 1.0 if math.sin(2.0 * math.pi * freq * t) >= 0 else -1.0
        samples.append(sq * env * 0.26)
    return samples


def generate_blip_wav(style, variant=0, out_path=None):
    """Synthesize a mono 16-bit PCM WAV file and return its Path."""
    samples = _synth_samples(style, variant=variant)
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for s in samples:
            clamped = max(-1.0, min(1.0, s))
            frames.extend(struct.pack("<h", int(clamped * 32767)))
        wf.writeframes(bytes(frames))
    return path


class SoundEngine:
    """Rate-limited non-blocking per-app sound player with voice stealing, Animalese, AKWF, micro-chops & synth fallback."""

    def __init__(
        self,
        enabled=True,
        cache_dir=None,
        min_gap_s=0.14,
        rooms_dir=None,
        assets_sounds_dir=None,
        external_audio_root=None,
    ):
        self.enabled = bool(enabled)
        self.cache_dir = (
            Path(cache_dir)
            if cache_dir
            else (Path.home() / ".cache" / "ai_gimp_addons" / "sfx")
        )
        self.min_gap_s = float(min_gap_s)
        self.rooms_dir = Path(rooms_dir) if rooms_dir else None
        self.assets_sounds_dir = Path(assets_sounds_dir) if assets_sounds_dir else None
        self.external_audio_root = resolve_external_audio_root(external_audio_root)
        self.volume = 0.85
        self._last_play_ts = 0.0
        self._speech_last_ts = 0.0
        self._speech_min_gap_s = 0.065
        self._variant_idx = 0
        self._player = self._detect_player()
        self._active_voice_proc = None
        self._chop_cache = {}
        self._chop_threads = set()
        self._wt_cycles = {}
        self.scope_monitor = AudioScopeMonitor()

    @staticmethod
    def _detect_player():
        for cmd in ("pw-play", "paplay", "aplay"):
            found = shutil.which(cmd)
            if found:
                return found
        return None

    def get_player_name(self):
        """Return detected player basename or 'none'."""
        return Path(self._player).name if self._player else "none"

    def set_volume(self, vol):
        """Set playback volume multiplier clamped to 0.0..1.5."""
        try:
            self.volume = max(0.0, min(1.5, float(vol)))
        except (TypeError, ValueError):
            self.volume = 0.85
        return self.volume

    def _wav_for(self, style, variant=0):
        path = self.cache_dir / f"{style}_{variant}.wav"
        if not path.exists():
            generate_blip_wav(style, variant=variant, out_path=path)
        return path

    def resolve_sound(self, style, event=None, variant=0):
        """Resolve custom room/asset clip first, falling back cleanly to synthesized WAV."""
        custom = pick_custom_sound(
            style,
            event=event,
            variant=variant,
            rooms_dir=self.rooms_dir,
            assets_sounds_dir=self.assets_sounds_dir,
        )
        if custom is not None:
            return Path(custom), "custom"
        ev = (event or "").strip().lower()
        synth_style = ev if ev in ("crash", "happy", "alert") else style
        return self._wav_for(synth_style, variant=variant), "synth"

    def _try_animalese(self, style_id, ch, bank_name="default", room_only=False):
        banks = list_animalese_banks(
            external_root=self.external_audio_root,
            rooms_dir=self.rooms_dir,
            app_id=style_id,
        )
        if room_only:
            banks = {k: v for k, v in banks.items() if k.startswith("room:")}
        if not banks:
            return None
        folder = banks.get(bank_name) or banks.get(f"room:{style_id}") or banks.get("default")
        if folder is None:
            folder = next(iter(banks.values()))
        letter_map = discover_letter_bank(folder)
        if not letter_map:
            return None
        key = (ch or "a").lower()
        if key in letter_map:
            return letter_map[key], "animalese"
        keys = sorted(letter_map.keys())
        return letter_map[keys[ord(key) % len(keys)]], "animalese"

    def _try_wavetable(self, style_id, ch, inflection="statement"):
        wf_path = find_akwf_waveform(style_id, external_root=self.external_audio_root, variant=0)
        if wf_path is None:
            return None

        clean = sanitize_room_id(style_id)
        ch_ord = ord((ch or "a").lower())
        bucket = ch_ord % 6
        inf = inflection if inflection in ("question", "exclaim", "statement") else "statement"
        out_path = self.cache_dir / "wt" / f"{clean}_b{bucket}_{inf}.wav"
        if not out_path.exists():
            key = str(wf_path)
            if key not in self._wt_cycles:
                self._wt_cycles[key] = load_akwf_cycle(wf_path)
            base_map = {
                "gimp": 230.0,
                "krita": 335.0,
                "inkscape": 290.0,
                "audacity": 255.0,
                "cachyos": 205.0,
                "antigravity_tan": 435.0,
                "antigravity_helium": 415.0,
                "antigravity_helium_solo": 395.0,
                "antigravity_hydrogen": 370.0,
                "antigravity_hydrogen_solo": 370.0,
                "antigravity_carbon": 195.0,
                "kde_kori": 340.0,
                "kde_konqi": 385.0,
                "kde_katie": 310.0,
            }
            base_hz = base_map.get(clean, 315.0)
            semitone = (bucket - 2.5) * 1.15
            freq_hz = base_hz * (2.0 ** (semitone / 12.0))
            end_ratio = 1.22 if inf == "question" else (0.94 if inf == "exclaim" else 1.0)
            crush = 12 if clean == "gimp" else 0
            synth_wavetable_blip(
                self._wt_cycles[key],
                freq_hz=freq_hz,
                dur_s=0.068,
                pitch_end_ratio=end_ratio,
                bitcrush_steps=crush,
                out_path=out_path,
            )
        return out_path, "wavetable"

    def _try_microchop(self, style_id, ch, allow_build=True):
        clean = sanitize_room_id(style_id)
        chops = self._chop_cache.get(clean)
        if not chops:
            sources = find_microchop_sources(
                clean,
                external_root=self.external_audio_root,
                rooms_dir=self.rooms_dir,
            )
            if not sources:
                return None
            out_dir = self.cache_dir / "chops" / clean
            if not allow_build and not (out_dir / "manifest.json").is_file():
                return None
            chops = build_microchop_bank(sources, out_dir=out_dir)
            if chops:
                self._chop_cache[clean] = chops
        if not chops:
            return None
        idx = ord((ch or "a").lower()) % len(chops)
        return chops[idx], "microchop"

    def prewarm_microchops_async(self, app_id):
        """Pre-slice micro-chop WAV bank in a daemon thread so UI playback stays instant."""
        clean = sanitize_room_id(app_id)
        if clean in self._chop_threads or clean in self._chop_cache:
            return
        self._chop_threads.add(clean)

        def _worker():
            try:
                sources = find_microchop_sources(
                    clean,
                    external_root=self.external_audio_root,
                    rooms_dir=self.rooms_dir,
                )
                if sources:
                    chops = build_microchop_bank(sources, out_dir=self.cache_dir / "chops" / clean)
                    if chops:
                        self._chop_cache[clean] = chops
            finally:
                self._chop_threads.discard(clean)

        threading.Thread(target=_worker, daemon=True).start()

    def resolve_speech_char(
        self,
        app_id,
        char,
        inflection="statement",
        voice_mode="auto",
        animalese_bank="default",
        allow_build_chops=True,
    ):
        """Select a speech audio file + source kind for ``char`` under ``voice_mode``."""
        clean = sanitize_room_id(app_id)
        mode = (voice_mode or "auto").strip().lower()
        if mode not in VOICE_MODES:
            mode = "auto"
        ch = (char or "a").lower()
        var = (ord(ch) + (1 if inflection == "question" else 0)) % 4

        if mode == "animalese":
            hit = self._try_animalese(clean, ch, bank_name=animalese_bank)
            if hit is not None:
                return hit
            return self._wav_for(clean, variant=var), "synth"

        if mode in ("animalese_js", "samuel", "utau", "gibberlink", "bytebeat", "tracker_mod", "fm_chiptune", "klatt_vocoder", "purple_beatbox", "chimera"):
            out_path = self.cache_dir / f"char_{mode}_{clean}_{ord(ch) % 8}.wav"
            if not out_path.is_file():
                try:
                    if mode == "animalese_js":
                        render_animalese_js_sentence_wav(ch + "a", out_path)
                    elif mode == "samuel":
                        render_samuel_sentence_wav(ch + "a", out_path)
                    elif mode == "utau":
                        render_utau_sentence_wav(ch + "a", out_path)
                    elif mode == "gibberlink":
                        render_gibberlink_sentence_wav(ch, out_path)
                    elif mode == "bytebeat":
                        render_bytebeat_sentence_wav(ch, out_path)
                    elif mode == "tracker_mod":
                        render_tracker_sentence_wav(ch, out_path)
                    elif mode == "fm_chiptune":
                        render_fm_chiptune_sentence_wav(ch + "a", out_path)
                    elif mode == "klatt_vocoder":
                        render_klatt_vocoder_sentence_wav(ch + "a", out_path)
                    elif mode == "purple_beatbox":
                        render_purple_trombone_beatbox_wav(ch + "t", out_path)
                    elif mode == "chimera":
                        render_chimera_vocal_wav(ch + "t", out_path, chimera_mode="beatbox")
                except Exception:
                    pass
            if out_path.is_file():
                return out_path, mode
            return self._wav_for(clean, variant=var), "synth"

        if mode == "gemini_tts":
            return self._wav_for(clean, variant=var), "synth"

        if mode == "wavetable":
            hit = self._try_wavetable(clean, ch, inflection=inflection)
            if hit is not None:
                return hit
            return self._wav_for(clean, variant=var), "synth"

        if mode == "microchop":
            hit = self._try_microchop(clean, ch, allow_build=allow_build_chops)
            if hit is not None:
                return hit
            wt = self._try_wavetable(clean, ch, inflection=inflection)
            if wt is not None:
                return wt
            return self._wav_for(clean, variant=var), "synth"

        if mode == "synth":
            return self._wav_for(clean, variant=var), "synth"

        # "auto": room bank -> room custom clip -> krita Animalese -> AKWF wavetable -> synth
        room_bank = self._try_animalese(clean, ch, bank_name=animalese_bank, room_only=True)
        if room_bank is not None:
            return room_bank
        custom = pick_custom_sound(
            clean,
            event=None,
            variant=var,
            rooms_dir=self.rooms_dir,
            assets_sounds_dir=self.assets_sounds_dir,
        )
        if custom is not None:
            return Path(custom), "custom"
        if clean == "krita":
            hit = self._try_animalese(clean, ch, bank_name=animalese_bank)
            if hit is not None:
                return hit
        wt = self._try_wavetable(clean, ch, inflection=inflection)
        if wt is not None:
            return wt
        return self._wav_for(clean, variant=var), "synth"

    def _spawn_file(self, audio_path, steal_voice=False, volume=None):
        audio_path = Path(audio_path)
        try:
            vol = max(0.0, min(1.5, float(self.volume if volume is None else volume)))
        except (TypeError, ValueError):
            vol = self.volume
        if vol <= 0.005:
            return True

        play_path = audio_path
        ext = audio_path.suffix.lower()
        cmd = None
        if ext == ".mp3" or (ext != ".wav" and self._player and Path(self._player).name == "aplay"):
            ffplay = shutil.which("ffplay")
            mpv = shutil.which("mpv")
            if ffplay:
                cmd = [
                    ffplay,
                    "-nodisp",
                    "-autoexit",
                    "-loglevel",
                    "quiet",
                    "-volume",
                    str(int(round(min(1.0, vol) * 100))),
                    str(audio_path),
                ]
            elif mpv:
                cmd = [
                    mpv,
                    "--no-video",
                    "--really-quiet",
                    f"--volume={int(round(vol * 100))}",
                    str(audio_path),
                ]
        if cmd is None:
            if not self._player:
                return False
            pname = Path(self._player).name
            if pname == "pw-play":
                cmd = [self._player, "--volume", f"{vol:.3f}", str(audio_path)]
            elif pname == "paplay":
                cmd = [self._player, f"--volume={int(round(vol * 65536))}", str(audio_path)]
            elif pname == "aplay" and abs(vol - 1.0) > 0.04 and ext == ".wav":
                try:
                    import numpy as np

                    with wave.open(str(audio_path), "rb") as wf:
                        params = wf.getparams()
                        raw = wf.readframes(wf.getnframes())
                    if params.sampwidth == 2 and raw:
                        pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32)
                        scaled = np.clip(np.rint(pcm * vol), -32768, 32767).astype("<i2")
                        vol_tag = int(round(vol * 100))
                        scaled_p = self.cache_dir / f"vol_{vol_tag}_{audio_path.name}"
                        scaled_p.parent.mkdir(parents=True, exist_ok=True)
                        with wave.open(str(scaled_p), "wb") as owf:
                            owf.setparams(params)
                            owf.writeframes(scaled.tobytes())
                        play_path = scaled_p
                except Exception:
                    play_path = audio_path
                cmd = [self._player, str(play_path)]
            else:
                cmd = [self._player, str(play_path)]

        if steal_voice and self._active_voice_proc is not None:
            try:
                if self._active_voice_proc.poll() is None:
                    self._active_voice_proc.terminate()
            except OSError:
                pass
            self._active_voice_proc = None

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if steal_voice:
                self._active_voice_proc = proc
                if audio_path.suffix.lower() == ".wav":
                    self.scope_monitor.load_wav_playback(audio_path)
            return True
        except OSError:
            return False

    def stop_voice(self):
        """Immediately stop any active speech/utterance subprocess."""
        self.scope_monitor.clear()
        if self._active_voice_proc is not None:
            try:
                if self._active_voice_proc.poll() is None:
                    self._active_voice_proc.terminate()
            except OSError:
                pass
            self._active_voice_proc = None

    def play_animalese_sentence(
        self,
        app_id,
        text,
        animalese_bank="default",
        pitch_mult=1.0,
        speed_mult=1.0,
    ):
        """Render and play a smooth, crossfaded Animalese sentence WAV cleanly."""
        clean = sanitize_room_id(app_id)
        banks = list_animalese_banks(
            external_root=self.external_audio_root,
            rooms_dir=self.rooms_dir,
            app_id=clean,
        )
        folder = banks.get(animalese_bank) or banks.get(f"room:{clean}") or banks.get("default")
        if folder is None and banks:
            folder = next(iter(banks.values()))
        if folder is None:
            return False, 0.0, None

        out_path = self.cache_dir / f"utterance_{clean}.wav"
        rendered = render_animalese_sentence_wav(
            text,
            folder,
            out_path=out_path,
            pitch_mult=pitch_mult,
            speed_mult=speed_mult,
        )
        if rendered is None:
            return False, 0.0, None
        wav_path, dur_s = rendered

        if not self.enabled or not self._player:
            return False, dur_s, wav_path

        ok = self._spawn_file(wav_path, steal_voice=True)
        return ok, dur_s, wav_path

    def play_sentence(
        self,
        app_id,
        text,
        voice_mode="auto",
        animalese_bank="default",
        voice_opts=None,
        api_key="",
        mood="idle",
    ):
        """Render and play a full utterance using the selected sentence voice engine.

        Returns ``(played_bool, duration_s, wav_path, source_label)``.
        """
        clean = sanitize_room_id(app_id)
        mode, opts = resolve_voice_for_mood(voice_mode, voice_opts, mood=mood)
        pitch_mult = float(opts.get("voice_pitch", 1.0) or 1.0)
        speed_mult = float(opts.get("voice_speed", 1.0) or 1.0)
        use_ipa = bool(opts.get("voice_ipa_enabled", False))
        cadence = str(opts.get("voice_cadence") or "letter").strip().lower()
        paced_raw = text if mode in ("gemini_tts", "dandy", "music_snippets") else apply_cadence_to_speech_text(text, cadence)
        spoken_text = paced_raw
        if use_ipa and mode in ("animalese", "wavetable", "microchop", "synth"):
            from .voice_pipeline import ipa_to_animalese_letters

            spoken_text = apply_cadence_to_speech_text(ipa_to_animalese_letters(text), cadence)
        if mode == "auto":
            if clean in ("krita", "antigravity_tan"):
                mode = "animalese"
            elif clean.startswith("kde_"):
                mode = "microchop"
            elif find_akwf_waveform(clean, external_root=self.external_audio_root, variant=0) is not None:
                mode = "wavetable"
            else:
                mode = "synth"
            if use_ipa and mode in ("animalese", "wavetable", "microchop", "synth"):
                from .voice_pipeline import ipa_to_animalese_letters

                spoken_text = apply_cadence_to_speech_text(ipa_to_animalese_letters(text), cadence)
            else:
                spoken_text = apply_cadence_to_speech_text(text, cadence)
        text = paced_raw or text
        spoken_text = spoken_text or paced_raw or text

        if "voice_volume" in opts and opts.get("voice_volume") is not None:
            self.set_volume(opts.get("voice_volume"))
        if mode == "animalese":
            ok, dur_s, wav_path = self.play_animalese_sentence(
                clean,
                spoken_text,
                animalese_bank=animalese_bank,
                pitch_mult=pitch_mult,
                speed_mult=speed_mult,
            )
            lbl_a = "animalese_ipa" if use_ipa else "animalese"
            vfx = str(opts.get("voice_fx_layer") or "none").strip().lower()
            if vfx == "lofi_tape" and wav_path is not None and Path(wav_path).is_file():
                from .voice_pipeline import apply_lofi_tape_fx_wav

                wav_path = apply_lofi_tape_fx_wav(wav_path, out_path=Path(wav_path).with_name(f"{Path(wav_path).stem}_lofi.wav"))
                lbl_a = f"{lbl_a}+lofi"
                if self.enabled and self._player:
                    ok = self._spawn_file(wav_path, steal_voice=True)
            return ok, dur_s, wav_path, lbl_a

        out_path = self.cache_dir / f"utterance_{mode}_{clean}.wav"
        dur_s = 0.0
        wav_path = None
        label = mode

        if mode == "animalese_js":
            res = render_animalese_js_sentence_wav(
                text,
                out_path,
                pitch=pitch_mult,
                shorten=bool(opts.get("animalese_js_shorten", True)),
                speed=speed_mult,
                use_ipa=use_ipa,
            )
            wav_path, dur_s, label = res["wav_path"], res["duration_s"], res["engine"]

        elif mode == "samuel":
            res = render_samuel_sentence_wav(
                text,
                out_path,
                pitch=pitch_mult,
                speed=speed_mult,
                tract_scale=float(opts.get("tract_scale", 1.0)),
                vibrato=float(opts.get("vibrato", 0.25)),
                use_ipa=use_ipa,
            )
            wav_path, dur_s, label = res["wav_path"], res["duration_s"], res["engine"]

        elif mode == "utau":
            chosen_name = str(opts.get("utau_bank") or "")
            if chosen_name == UTAU_FORMANT_PRESET_ID:
                bank_dir = UTAU_FORMANT_PRESET_ID
            else:
                banks = discover_utau_banks(
                    app_id=clean,
                    rooms_dir=self.rooms_dir,
                    external_root=self.external_audio_root,
                )
                bank_dir = banks.get(chosen_name) if chosen_name else None
                if bank_dir is None and chosen_name and Path(chosen_name).is_dir():
                    bank_dir = Path(chosen_name)
                if bank_dir is None and banks:
                    bank_dir = next(iter(banks.values()))
            res = render_utau_sentence_wav(
                text,
                out_path,
                bank_dir=bank_dir,
                pitch_mult=pitch_mult,
                speed_mult=speed_mult,
                use_ipa=use_ipa,
            )
            if res is not None:
                wav_path, dur_s, label = res

        elif mode == "gibberlink":
            res = render_gibberlink_sentence_wav(
                text,
                out_path,
                protocol_id=int(opts.get("gibberlink_protocol", 1)),
                handshake=bool(opts.get("gibberlink_handshake", True)),
                pitch_mult=pitch_mult,
                speed_mult=speed_mult,
                external_root=self.external_audio_root,
            )
            if res is not None:
                wav_path, dur_s, meta = res
                label = str(meta.get("protocol") or "mfsk16")

        elif mode == "bytebeat":
            preset = str(opts.get("bytebeat_preset") or "42_melody")
            bb_file = None
            if preset.startswith("file:"):
                bb_files = discover_bytebeat_files(
                    app_id=clean,
                    rooms_dir=self.rooms_dir,
                    external_root=self.external_audio_root,
                )
                bb_file = bb_files.get(preset)
            res = render_bytebeat_sentence_wav(
                text,
                out_path,
                preset=preset,
                custom_formula=str(opts.get("bytebeat_formula") or ""),
                bb_rate=int(opts.get("bytebeat_rate", 8000) or 8000),
                pitch_mult=pitch_mult,
                speed_mult=speed_mult,
                bytebeat_file=bb_file,
                chopped=bool(opts.get("chopped_speech", False) or opts.get("bytebeat_chopped", False)),
            )
            if res is not None:
                wav_path, dur_s = res
                label = preset.replace("file:", "")

        elif mode == "wavetable":
            import numpy as np

            wf_path = find_akwf_waveform(clean, external_root=self.external_audio_root, variant=0)
            if wf_path is not None:
                cycle = load_akwf_cycle(wf_path)
                label = wf_path.stem
            else:
                t = np.linspace(0.0, 2.0 * math.pi, 64, endpoint=False)
                cycle = (0.7 * np.sin(t) + 0.3 * np.sin(2.0 * t)).astype(np.float32)
                label = "builtin_cycle"
            res = render_wavetable_sentence_wav(
                spoken_text,
                cycle,
                out_path,
                style=clean,
                pitch_mult=pitch_mult,
                speed_mult=speed_mult,
                bitcrush_steps=10 if clean in ("gimp", "cachyos") else 0,
            )
            if res is not None:
                wav_path, dur_s = res

        elif mode == "microchop":
            sources = find_microchop_sources(
                clean,
                external_root=self.external_audio_root,
                rooms_dir=self.rooms_dir,
            )
            clips = (
                build_microchop_bank(clean, sources, self.cache_dir / "microchops")
                if sources
                else []
            )
            res = (
                render_microchop_sentence_wav(
                    spoken_text,
                    clips,
                    out_path,
                    pitch_mult=pitch_mult,
                    speed_mult=speed_mult,
                )
                if clips
                else None
            )
            if res is not None:
                wav_path, dur_s = res
                label = "microchop_ipa" if use_ipa else "microchop"
            else:
                fb = render_synth_sentence_wav(
                    spoken_text,
                    style=clean,
                    out_path=out_path,
                    pitch_mult=pitch_mult,
                    speed_mult=speed_mult,
                )
                if fb is not None:
                    wav_path, dur_s = fb
                    label = "synth_ipa" if use_ipa else "synth_fallback"

        elif mode == "synth":
            res = render_synth_sentence_wav(
                spoken_text,
                style=clean,
                out_path=out_path,
                pitch_mult=pitch_mult,
                speed_mult=speed_mult,
            )
            if res is not None:
                wav_path, dur_s = res
                label = "synth_ipa" if use_ipa else "synth"

        elif mode == "tracker_mod":
            mod_ref = str(opts.get("tracker_mod_file") or "").strip()
            play_mode = str(opts.get("tracker_play_mode") or "blips").strip().lower()
            if mod_ref == TRACKER_FALLBACK_PRESET_ID:
                mod_path = TRACKER_FALLBACK_PRESET_ID
            else:
                mod_path = Path(mod_ref) if mod_ref and Path(mod_ref).is_file() else None
                if mod_path is None:
                    mods = discover_tracker_modules(
                        app_id=clean,
                        rooms_dir=self.rooms_dir,
                        external_root=self.external_audio_root,
                    )
                    if mod_ref:
                        for m in mods:
                            if m.name == mod_ref:
                                mod_path = m
                                break
                    if mod_path is None and mods:
                        mod_path = mods[0]
            if play_mode == "snippet" and mod_path and mod_path != TRACKER_FALLBACK_PRESET_ID:
                res = render_tracker_snippet_wav(
                    text,
                    out_path,
                    mod_path=mod_path,
                    channels=str(opts.get("tracker_channels") or "1,2"),
                    pitch_mult=pitch_mult,
                    speed_mult=speed_mult,
                )
            else:
                res = render_tracker_sentence_wav(
                    text,
                    out_path,
                    mod_path=mod_path,
                    sample_index=int(opts.get("tracker_sample_idx", -1)),
                    pitch_mult=pitch_mult,
                    speed_mult=speed_mult,
                )
            if res is not None:
                wav_path, dur_s, label = res

        elif mode == "gemini_tts":
            wav_path, dur_s, from_cache = render_gemini_tts_sentence_wav(
                text,
                out_path,
                api_key=api_key,
                voice_name=str(opts.get("tts_voice") or "Kore"),
                model=str(opts.get("tts_model") or "gemini-3.8-flash-lite-tts"),
            )
            label = "gemini_tts_cache" if from_cache else "gemini_tts"

        elif mode == "dandy":
            vparams = opts.get("voice_params") if isinstance(opts.get("voice_params"), dict) else {}
            d_cfg = vparams.get("dandy") if isinstance(vparams.get("dandy"), dict) else {}
            raw_cf = str(d_cfg.get("custom_fillers") or "")
            raw_ce = str(d_cfg.get("custom_endings") or "")
            cf = [x.strip() for x in raw_cf.split(",") if x.strip()] or None
            ce = [x.strip() for x in raw_ce.split(",") if x.strip()] or None
            res = synthesize_dandy_utterance(
                clean,
                text,
                out_path,
                rooms_dir=self.rooms_dir,
                pitch_mult=pitch_mult,
                speed_mult=speed_mult,
                source=str(d_cfg.get("source") or "auto"),
                custom_fillers=cf,
                custom_endings=ce,
                pitch_jitter=float(d_cfg.get("pitch_jitter", 0.03) if d_cfg.get("pitch_jitter") is not None else 0.03),
                api_key=api_key,
                tts_voice=str(opts.get("tts_voice") or "Kore"),
                tts_model=str(opts.get("tts_model") or "gemini-3.8-flash-lite-tts"),
            )
            if res is not None:
                wav_path, dur_s, label = res

        elif mode == "music_snippets":
            vparams = opts.get("voice_params") if isinstance(opts.get("voice_params"), dict) else {}
            m_cfg = vparams.get("music_snippets") if isinstance(vparams.get("music_snippets"), dict) else {}
            res = render_music_snippet_sentence_wav(
                clean,
                text,
                out_path,
                genre=str(m_cfg.get("music_genre") or opts.get("music_genre") or "auto"),
                mood=mood,
                rooms_dir=self.rooms_dir,
                pitch_mult=pitch_mult,
                speed_mult=speed_mult,
                richness=str(m_cfg.get("richness") or "rich"),
                intensity=float(m_cfg.get("intensity", 1.0) if m_cfg.get("intensity") is not None else 1.0),
                swing=float(m_cfg.get("swing", 0.14) if m_cfg.get("swing") is not None else 0.14),
            )
            if res is not None:
                wav_path, dur_s, label = res

        elif mode == "oscilloscope_synth":
            vparams = opts.get("voice_params") if isinstance(opts.get("voice_params"), dict) else {}
            o_cfg = vparams.get("oscilloscope_synth") if isinstance(vparams.get("oscilloscope_synth"), dict) else {}
            res = render_oscilloscope_vocal_wav(
                text,
                out_path,
                pitch=pitch_mult,
                speed=speed_mult,
                mood=mood,
                shape_preset=str(o_cfg.get("shape_preset") or "auto_mood"),
                carrier_hz=float(o_cfg.get("carrier_hz", 165.0) or 165.0),
                modulation_depth=float(o_cfg.get("modulation_depth", 0.65) or 0.65),
                harmonic_ratio=str(o_cfg.get("harmonic_ratio") or "auto"),
                use_ipa=use_ipa,
            )
            if res is not None:
                wav_path, dur_s, label = res["wav_path"], res["duration_s"], res["engine"]

        elif mode == "fm_chiptune":
            vparams = opts.get("voice_params") if isinstance(opts.get("voice_params"), dict) else {}
            f_cfg = vparams.get("fm_chiptune") if isinstance(vparams.get("fm_chiptune"), dict) else {}
            res = render_fm_chiptune_sentence_wav(
                text,
                out_path,
                pitch=pitch_mult,
                speed=speed_mult,
                mood=mood,
                mod_ratio=float(f_cfg.get("mod_ratio", 2.0) or 2.0),
                mod_index=float(f_cfg.get("mod_index", 2.4) if f_cfg.get("mod_index") is not None else 2.4),
                use_ipa=use_ipa,
            )
            if res is not None:
                wav_path, dur_s, label = res["wav_path"], res["duration_s"], res["engine"]

        elif mode == "klatt_vocoder":
            vparams = opts.get("voice_params") if isinstance(opts.get("voice_params"), dict) else {}
            k_cfg = vparams.get("klatt_vocoder") if isinstance(vparams.get("klatt_vocoder"), dict) else {}
            res = render_klatt_vocoder_sentence_wav(
                text,
                out_path,
                pitch=pitch_mult,
                speed=speed_mult,
                mood=mood,
                robot_mix=float(k_cfg.get("robot_mix", 0.75) if k_cfg.get("robot_mix") is not None else 0.75),
                carrier_hz=float(k_cfg.get("carrier_hz", 135.0) or 135.0),
                use_ipa=True if use_ipa else True,
            )
            if res is not None:
                wav_path, dur_s, label = res["wav_path"], res["duration_s"], res["engine"]

        elif mode == "purple_beatbox":
            vparams = opts.get("voice_params") if isinstance(opts.get("voice_params"), dict) else {}
            pb_cfg = vparams.get("purple_beatbox") if isinstance(vparams.get("purple_beatbox"), dict) else {}
            res = render_purple_trombone_beatbox_wav(
                text,
                out_path,
                pitch=pitch_mult,
                speed=speed_mult,
                mood=mood,
                tempo_bpm=float(pb_cfg.get("tempo_bpm", 116.0) or 116.0),
                bass_depth=float(pb_cfg.get("bass_depth", 0.85) if pb_cfg.get("bass_depth") is not None else 0.85),
                tract_wobble=float(pb_cfg.get("tract_wobble", 0.65) if pb_cfg.get("tract_wobble") is not None else 0.65),
                groove_swing=float(pb_cfg.get("groove_swing", 0.15) if pb_cfg.get("groove_swing") is not None else 0.15),
            )
            if res is not None:
                wav_path, dur_s, label = res["wav_path"], res["duration_s"], res["engine"]

        elif mode == "chimera":
            vparams = opts.get("voice_params") if isinstance(opts.get("voice_params"), dict) else {}
            ch_cfg = vparams.get("chimera") if isinstance(vparams.get("chimera"), dict) else {}
            res = render_chimera_vocal_wav(
                text,
                out_path,
                pitch=pitch_mult,
                speed=speed_mult,
                mood=mood,
                chimera_mode=str(ch_cfg.get("chimera_mode") or "beatbox"),
                body=str(ch_cfg.get("body") or "female"),
                creature=str(ch_cfg.get("creature") or "auto"),
                tempo_bpm=float(ch_cfg.get("tempo_bpm", 112.0) or 112.0),
                vibrato=float(ch_cfg.get("vibrato", 0.35) if ch_cfg.get("vibrato") is not None else 0.35),
                tract_scale=float(ch_cfg.get("tract_scale", 1.0) or 1.0),
                backend=str(ch_cfg.get("backend") or "builtin"),
                app_id=clean,
                use_ipa=use_ipa,
            )
            if res is not None:
                wav_path, dur_s, label = res["wav_path"], res["duration_s"], res["engine"]

        else:
            return False, 0.0, None, mode

        if wav_path is None or dur_s <= 0.0:
            return False, 0.0, None, label
        vfx_layer = str(opts.get("voice_fx_layer") or "none").strip().lower()
        if vfx_layer == "lofi_tape" and Path(wav_path).is_file():
            try:
                from .voice_pipeline import apply_lofi_tape_fx_wav

                wav_path = apply_lofi_tape_fx_wav(
                    wav_path,
                    out_path=Path(wav_path).with_name(f"{Path(wav_path).stem}_lofi.wav"),
                )
                label = f"{label}+lofi"
            except Exception:
                pass
        if not self.enabled or not self._player:
            return False, dur_s, wav_path, label
        ok = self._spawn_file(wav_path, steal_voice=True)
        return ok, dur_s, wav_path, label

    def play_speech_char(
        self,
        app_id,
        char,
        inflection="statement",
        voice_mode="auto",
        animalese_bank="default",
        bypass_rate_limit=False,
    ):
        """Play one cadence-gated gibberish speech unit with monophonic voice-stealing."""
        audio_path, source_kind = self.resolve_speech_char(
            app_id,
            char,
            inflection=inflection,
            voice_mode=voice_mode,
            animalese_bank=animalese_bank,
        )
        if not self.enabled or not self._player:
            return False, source_kind, audio_path

        if not bypass_rate_limit:
            now = time.monotonic()
            if (now - self._speech_last_ts) < self._speech_min_gap_s:
                return False, source_kind, audio_path
            self._speech_last_ts = now

        ok = self._spawn_file(audio_path, steal_voice=True)
        return ok, source_kind, audio_path

    def play_style(self, style, event=None, variant=None, bypass_rate_limit=False):
        """Play a style/event clip cleanly, returning (played_bool, source_kind, path)."""
        if variant is None:
            chosen_var = self._variant_idx % 4
            self._variant_idx += 1
        else:
            chosen_var = int(variant) % 4

        audio_path, source_kind = self.resolve_sound(style, event=event, variant=chosen_var)
        if not self.enabled or not self._player:
            return False, source_kind, audio_path

        if not bypass_rate_limit:
            now = time.monotonic()
            if (now - self._last_play_ts) < self.min_gap_s:
                return False, source_kind, audio_path
            self._last_play_ts = now

        ok = self._spawn_file(audio_path)
        return ok, source_kind, audio_path

    def play_blip(self, app_id):
        """Play a rate-limited voice blip styled for app_id."""
        ok, _src, _path = self.play_style(app_id, event=None, bypass_rate_limit=False)
        return ok

    def play_crash(self, app_id=None):
        """Play the descending Session Terminated chime (or room custom crash clip)."""
        ok, _src, _path = self.play_style(
            app_id or "crash",
            event="crash",
            variant=0,
            bypass_rate_limit=True,
        )
        return ok


COMPANION_RADIO_STATIONS: Dict[str, Dict[str, str]] = {
    "groove_salad": {
        "label": "SomaFM · Groove Salad (Chill Ambient)",
        "url": "https://ice1.somafm.com/groovesalad-128-mp3",
    },
    "defcon": {
        "label": "SomaFM · DEF CON Radio (Hacker/Synth)",
        "url": "https://ice1.somafm.com/defcon-128-mp3",
    },
    "space_station": {
        "label": "SomaFM · Space Station Soma (Downtempo)",
        "url": "https://ice1.somafm.com/spacestation-128-mp3",
    },
    "drone_zone": {
        "label": "SomaFM · Drone Zone (Focus Space)",
        "url": "https://ice1.somafm.com/dronezone-128-mp3",
    },
    "secret_agent": {
        "label": "SomaFM · Secret Agent (Spy Lounge)",
        "url": "https://ice1.somafm.com/secretagent-128-mp3",
    },
    "fluid": {
        "label": "SomaFM · Fluid (Instrumental Beats)",
        "url": "https://ice1.somafm.com/fluid-128-mp3",
    },
}

_LOCAL_MUSIC_EXTS = frozenset({".mp3", ".ogg", ".oga", ".flac", ".wav", ".opus", ".m4a"})


def default_radio_for_app(app_id: str) -> str:
    """Pick a fitting curated SomaFM station ID for each companion."""
    key = str(app_id or "gimp").strip().lower()
    if key in ("cachyos", "github_copilot", "libtas", "blender"):
        return "defcon"
    if key in ("obsidian", "kde_kori", "kde_konqi", "kde_katie"):
        return "drone_zone"
    if key in ("steam", "godot", "scratch", "snap", "turbowarp", "libresprite"):
        return "fluid"
    if key in ("kdenlive", "video_player"):
        return "secret_agent"
    if key in ("inkscape", "antigravity_tan") or key.startswith("antigravity_"):
        return "space_station"
    return "groove_salad"


def discover_local_music_files(
    app_id: str,
    rooms_dir=None,
    config=None,
) -> list:
    """Discover offline music tracks in ``rooms/<app_id>/music/`` and shared Storage Room ``music/``."""
    from .rooms import DEFAULT_ROOMS_DIR, sanitize_room_id

    roots = []
    r_base = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    roots.append(r_base / sanitize_room_id(app_id) / "music")
    try:
        from .storage_room import list_all_storage_dirs

        for sdir in list_all_storage_dirs(config=config):
            roots.append(Path(sdir) / "music")
    except Exception:
        pass
    found = []
    seen = set()
    for folder in roots:
        if not folder.is_dir():
            continue
        try:
            for item in sorted(folder.iterdir()):
                if item.is_file() and item.suffix.lower() in _LOCAL_MUSIC_EXTS:
                    rp = str(item.resolve())
                    if rp not in seen:
                        seen.add(rp)
                        found.append(item)
        except OSError:
            continue
    return found


class RoomJukebox:
    """Room boombox player supporting procedural synth snippets, offline music folders & HTTPS radio."""

    def __init__(self, cache_dir=None):
        self.cache_dir = Path(cache_dir) if cache_dir else (Path.home() / ".config" / "ai_gimp_addons" / "cache" / "jukebox")
        self._proc = None
        self._player = shutil.which("pw-play") or shutil.which("paplay") or shutil.which("aplay")
        self._mpv = shutil.which("mpv")
        self._track_idx = 0
        self.current_label = ""
        self.current_source = "synth"

    @property
    def is_playing(self) -> bool:
        return bool(self._proc is not None and self._proc.poll() is None)

    def stop(self):
        proc = self._proc
        self._proc = None
        self.current_label = ""
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
            except OSError:
                pass

    def _resolve_station(self, app_id: str, station: str) -> tuple:
        key = str(station or "auto").strip().lower()
        if key == "auto" or key not in COMPANION_RADIO_STATIONS:
            key = default_radio_for_app(app_id)
        info = COMPANION_RADIO_STATIONS[key]
        return key, info["label"], info["url"]

    def _play_local_file(self, track: Path, scope_monitor=None):
        if scope_monitor is not None and track.suffix.lower() == ".wav":
            try:
                scope_monitor.load_wav_playback(track)
            except Exception:
                pass
        if self._mpv:
            self._proc = subprocess.Popen(
                [self._mpv, "--no-video", "--really-quiet", str(track)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        if track.suffix.lower() == ".wav" and self._player:
            self._proc = subprocess.Popen(
                [self._player, str(track)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        return False

    def next_track(
        self,
        app_id="gimp",
        genre="auto",
        scope_monitor=None,
        source="synth",
        station="auto",
        rooms_dir=None,
        config=None,
    ):
        """Advance to the next local track or radio station and start playing."""
        self.stop()
        src = str(source or "synth").strip().lower()
        if src == "local":
            self._track_idx += 1
        elif src == "radio":
            keys = list(COMPANION_RADIO_STATIONS.keys())
            cur_k, _lbl, _url = self._resolve_station(app_id, station)
            nxt = keys[(keys.index(cur_k) + 1) % len(keys)] if cur_k in keys else keys[0]
            station = nxt
        return self.toggle(
            app_id=app_id,
            genre=genre,
            scope_monitor=scope_monitor,
            source=src,
            station=station,
            rooms_dir=rooms_dir,
            config=config,
        )

    def toggle(
        self,
        app_id="gimp",
        genre="auto",
        scope_monitor=None,
        source="synth",
        station="auto",
        rooms_dir=None,
        config=None,
    ):
        """Toggle boombox playback across 'synth', 'local', or 'radio'; returns (playing_bool, message)."""
        if self.is_playing:
            self.stop()
            return False, "Boombox paused."

        src = str(source or "synth").strip().lower()
        self.current_source = src if src in ("synth", "local", "radio") else "synth"

        if self.current_source == "radio":
            if not self._mpv:
                return False, "Companion Radio needs 'mpv' on PATH (try Synth Snippets or Offline Music Folder)."
            _sk, label, url = self._resolve_station(app_id, station)
            if not str(url).lower().startswith("https://"):
                return False, "Refusing non-HTTPS radio stream URL."
            try:
                self._proc = subprocess.Popen(
                    [self._mpv, "--no-video", "--really-quiet", url],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self.current_label = label
                return True, f"Streaming {label}."
            except OSError as exc:
                return False, f"Radio stream failed: {exc}"

        if self.current_source == "local":
            tracks = discover_local_music_files(app_id, rooms_dir=rooms_dir, config=config)
            if tracks:
                chosen = tracks[self._track_idx % len(tracks)]
                if self._play_local_file(chosen, scope_monitor=scope_monitor):
                    self.current_label = chosen.name
                    return True, f"Playing local track: {chosen.name} ({len(tracks)} found)."
                return False, f"Install 'mpv' to play {chosen.suffix} files from your music folder."
            # Graceful fallback to synth snippet with clear folder hint
            hint_dir = Path(rooms_dir) / str(app_id) / "music" if rooms_dir else Path.home() / ".config" / "ai_gimp_addons" / "rooms" / str(app_id) / "music"
            ok, msg = self._play_synth(app_id, genre=genre, scope_monitor=scope_monitor)
            return ok, f"No files in {hint_dir} yet — {msg}"

        return self._play_synth(app_id, genre=genre, scope_monitor=scope_monitor)

    def _play_synth(self, app_id="gimp", genre="auto", scope_monitor=None):
        try:
            from .music_snippets import resolve_music_genre, synthesize_genre_snippet_wav

            self.cache_dir.mkdir(parents=True, exist_ok=True)
            chosen_genre = resolve_music_genre(app_id, requested=genre)
            wav_path = self.cache_dir / f"room_{chosen_genre}.wav"
            synthesize_genre_snippet_wav(
                text=f"{app_id} cozy studio room vibes loop",
                genre=chosen_genre,
                out_path=wav_path,
                mood="happy",
                complexity="rich",
            )
            if scope_monitor is not None:
                scope_monitor.load_wav_playback(wav_path)
            if self._player:
                self._proc = subprocess.Popen([self._player, str(wav_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.current_label = f"{chosen_genre} synth"
                return True, f"Playing {chosen_genre} snippet on the Boombox."
            return False, f"Rendered {chosen_genre} snippet (no audio player on PATH)."
        except Exception as exc:
            return False, f"Boombox unavailable: {exc}"
