"""Unit tests for the 5 extra voice engines and live Sprite FX post-processing."""

import base64
import io
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
_SHARED_DIR = REPO_ROOT / "shared"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))

from ai_lab.pngtuber import SPRITE_FX_CATALOG, apply_sprite_fx_rgba  # noqa: E402
from ai_lab.providers import synthesize_gemini_tts  # noqa: E402
from companion.rooms import default_decor_for, load_room_decor, save_room_decor  # noqa: E402
from companion.speech import VOICE_MODES  # noqa: E402
from companion.voice_engines import (  # noqa: E402
    BYTEBEAT_PRESETS,
    TRACKER_FALLBACK_PRESET_ID,
    UTAU_FORMANT_PRESET_ID,
    discover_bytebeat_files,
    discover_tracker_modules,
    discover_utau_banks,
    encode_gibberlink_samples,
    eval_js_bytebeat_chunks,
    extract_mod_samples,
    extract_s3m_samples,
    get_tracker_channel_count,
    list_tracker_sample_names,
    parse_channel_spec,
    parse_oto_ini,
    render_animalese_js_sentence_wav,
    render_bytebeat_sentence_wav,
    render_gemini_tts_sentence_wav,
    render_gibberlink_sentence_wav,
    render_samuel_sentence_wav,
    render_tracker_sentence_wav,
    render_tracker_snippet_wav,
    render_utau_sentence_wav,
    resolve_voice_for_mood,
    text_to_cv_syllables,
    validate_bytebeat_formula,
)


def _make_sine_wav(path: Path, freq_hz: float = 440.0, dur_s: float = 0.2, sr: int = 22050) -> None:
    n = int(sr * dur_s)
    t = np.arange(n, dtype=np.float32) / float(sr)
    pcm = (np.sin(2.0 * math.pi * freq_hz * t) * 0.6 * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _build_synthetic_mod(path: Path, sample_bytes: bytes) -> None:
    """Build a minimal valid 4-channel ProTracker M.K. MOD with 1 sample."""
    buf = bytearray(1084 + 1024 + len(sample_bytes))
    buf[0:8] = b"TestMod\x00"
    # Sample 1 header at offset 20
    buf[20:26] = b"Lead01"
    length_words = len(sample_bytes) // 2
    buf[42:44] = struct.pack(">H", length_words)
    buf[45] = 64  # volume
    # Song length & order table
    buf[950] = 1
    buf[952] = 0
    buf[1080:1084] = b"M.K."
    # 1 empty pattern = 1024 bytes starting at 1084, PCM right after
    start = 1084 + 1024
    buf[start : start + len(sample_bytes)] = sample_bytes
    path.write_bytes(bytes(buf))


def _build_synthetic_s3m(path: Path, pcm_u8: bytes) -> None:
    """Build a minimal valid ScreamTracker 3 SCRM file with 1 unsigned 8-bit PCM sample."""
    ins_off = 128  # paragraph 8
    data_off = 256  # paragraph 16
    buf = bytearray(data_off + len(pcm_u8))
    buf[0:8] = b"TestS3M\x00"
    buf[28] = 0x1A
    buf[29] = 16
    buf[32:34] = struct.pack("<H", 2)  # ordNum = 2
    buf[34:36] = struct.pack("<H", 1)  # insNum = 1
    buf[44:48] = b"SCRM"
    # Order table starts at 96 (2 bytes), parapointer table starts at 98
    buf[98:100] = struct.pack("<H", ins_off // 16)
    # Instrument header at ins_off (80 bytes)
    buf[ins_off] = 1  # PCM type
    memseg = data_off // 16
    buf[ins_off + 13] = (memseg >> 16) & 0xFF
    buf[ins_off + 14 : ins_off + 16] = struct.pack("<H", memseg & 0xFFFF)
    buf[ins_off + 16 : ins_off + 20] = struct.pack("<I", len(pcm_u8))
    buf[ins_off + 31] = 0  # mono 8-bit
    buf[ins_off + 32 : ins_off + 36] = struct.pack("<I", 8363)
    buf[ins_off + 48 : ins_off + 54] = b"SynthA"
    buf[data_off : data_off + len(pcm_u8)] = pcm_u8
    path.write_bytes(bytes(buf))


class TestVoiceEnginesAndFX(unittest.TestCase):
    def test_voice_modes_registered(self):
        for mode in ("utau", "gibberlink", "bytebeat", "tracker_mod", "gemini_tts"):
            self.assertIn(mode, VOICE_MODES)

    def test_utau_oto_parsing_syllables_and_render(self):
        sylls = text_to_cv_syllables("konnichiwa! test")
        tokens = [s for s, _inf in sylls]
        self.assertIn("ko", tokens)
        self.assertIn("chi", tokens)
        self.assertIn("wa", tokens)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bank = root / "utau_bank"
            bank.mkdir()
            _make_sine_wav(bank / "a.wav", freq_hz=440.0, dur_s=0.25)
            _make_sine_wav(bank / "ka.wav", freq_hz=520.0, dur_s=0.25)
            (bank / "oto.ini").write_text(
                "a.wav=あ,10,40,-120,20,10\nka.wav=ka,5,30,40,15,10\n",
                encoding="utf-8",
            )
            oto = parse_oto_ini(bank)
            self.assertIn("a", oto)
            self.assertIn("ka", oto)
            self.assertEqual(oto["a"]["cutoff_ms"], -120.0)
            self.assertEqual(oto["ka"]["cutoff_ms"], 40.0)

            out_bank = root / "out_bank.wav"
            res = render_utau_sentence_wav("ka a!", out_bank, bank_dir=bank)
            self.assertIsNotNone(res)
            wpath, dur_s, src = res
            self.assertEqual(src, "utau_bank")
            self.assertGreater(dur_s, 0.1)
            self.assertTrue(wpath.is_file())

            out_fb = root / "out_formant.wav"
            res_fb = render_utau_sentence_wav("hello world", out_fb, bank_dir=None)
            self.assertIsNotNone(res_fb)
            self.assertEqual(res_fb[2], "utau_formant")
            self.assertGreater(res_fb[1], 0.1)

    def test_gibberlink_mfsk_render(self):
        samples, meta = encode_gibberlink_samples("hello agy")
        self.assertGreater(samples.size, 1000)
        self.assertIn(meta["protocol"], ("ggwave", "ggwave_cli", "mfsk16"))
        self.assertEqual(meta["byte_count"], 9)
        self.assertGreater(float(np.max(np.abs(samples))), 0.05)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "gl.wav"
            res = render_gibberlink_sentence_wav("ping!", out)
            self.assertIsNotNone(res)
            self.assertTrue(res[0].is_file())
            self.assertGreater(res[1], 0.1)

    def test_bytebeat_presets_and_ast_safety(self):
        for bad in (
            "__import__('os').system('id')",
            "(1).__class__.__bases__",
            "open('x')",
            "foo + 1",
        ):
            with self.assertRaises(ValueError):
                validate_bytebeat_formula(bad)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for pid in BYTEBEAT_PRESETS:
                res = render_bytebeat_sentence_wav("ok!", root / f"{pid}.wav", preset=pid)
                self.assertIsNotNone(res)
                self.assertTrue(res[0].is_file())
                self.assertGreater(res[1], 0.05)
            custom = render_bytebeat_sentence_wav(
                "hi there", root / "custom.wav", custom_formula="(t ^ (t >> 5)) + c"
            )
            self.assertIsNotNone(custom)
            self.assertGreater(custom[1], 0.05)

    def test_tracker_mod_and_s3m_extraction_and_render(self):
        raw_i8 = (np.sin(np.linspace(0, 16 * math.pi, 128)) * 90).astype(np.int8).tobytes()
        raw_u8 = (np.sin(np.linspace(0, 16 * math.pi, 128)) * 90 + 128).astype(np.uint8).tobytes()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mod_p = root / "song.mod"
            s3m_p = root / "song.s3m"
            _build_synthetic_mod(mod_p, raw_i8)
            _build_synthetic_s3m(s3m_p, raw_u8)

            mod_samps = extract_mod_samples(mod_p)
            self.assertEqual(len(mod_samps), 1)
            self.assertEqual(mod_samps[0]["name"], "Lead01")
            self.assertEqual(mod_samps[0]["samples_f32"].size, 128)

            s3m_samps = extract_s3m_samples(s3m_p)
            self.assertEqual(len(s3m_samps), 1)
            self.assertEqual(s3m_samps[0]["name"], "SynthA")
            self.assertEqual(s3m_samps[0]["samples_f32"].size, 128)

            r_mod = render_tracker_sentence_wav("amiga test!", root / "mod.wav", mod_path=mod_p)
            self.assertIsNotNone(r_mod)
            self.assertIn("song.mod", r_mod[2])
            self.assertGreater(r_mod[1], 0.1)

            r_fb = render_tracker_sentence_wav("fallback!", root / "fb.wav", mod_path=None)
            self.assertIsNotNone(r_fb)
            self.assertEqual(r_fb[2], "amiga_fallback")

    def test_gemini_tts_wav_l16_and_cache(self):
        # Build a valid small WAV payload
        wav_buf = io.BytesIO()
        with wave.open(wav_buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(b"\x00\x10" * 2400)
        wav_bytes = wav_buf.getvalue()
        l16_bytes = b"\x00\x08" * 1200

        call_count = {"n": 0}

        def _fake_http(url, method="POST", payload=None, timeout=25):
            call_count["n"] += 1
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "inlineData": {
                                        "mimeType": "audio/wav",
                                        "data": base64.b64encode(wav_bytes).decode("ascii"),
                                    }
                                }
                            ]
                        }
                    }
                ]
            }

        def _fake_http_l16(url, method="POST", payload=None, timeout=25):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "inlineData": {
                                        "mimeType": "audio/L16;rate=24000",
                                        "data": base64.b64encode(l16_bytes).decode("ascii"),
                                    }
                                }
                            ]
                        }
                    }
                ]
            }

        with patch("ai_lab.providers._http_json", side_effect=_fake_http_l16):
            wrapped, mime = synthesize_gemini_tts("fake-key", "hello")
            self.assertTrue(wrapped.startswith(b"RIFF"))
            self.assertEqual(mime, "audio/wav")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache_dir = root / "tts_cache"
            out_wav = root / "out.wav"
            with patch("ai_lab.providers._http_json", side_effect=_fake_http):
                p1, dur1, c1 = render_gemini_tts_sentence_wav(
                    "Hi Wilber!", out_wav, api_key="fake-key", cache_dir=cache_dir
                )
                p2, dur2, c2 = render_gemini_tts_sentence_wav(
                    "Hi Wilber!", root / "out2.wav", api_key="fake-key", cache_dir=cache_dir
                )
            self.assertFalse(c1)
            self.assertTrue(c2)
            self.assertEqual(call_count["n"], 1)
            self.assertTrue(p1.is_file())
            self.assertTrue(p2.is_file())
            self.assertAlmostEqual(dur1, 0.1, places=2)
            self.assertAlmostEqual(dur2, 0.1, places=2)

    def test_sprite_fx_alpha_and_hue_rotation_and_inkscape_default(self):
        self.assertEqual(default_decor_for("inkscape")["sprite_fx"], "hue_cycle")

        img = Image.new("RGBA", (12, 12), (0, 0, 0, 0))
        arr = np.array(img, dtype=np.uint8)
        arr[3:9, 3:9] = (255, 0, 0, 255)  # opaque pure red center
        src = Image.fromarray(arr, mode="RGBA")

        for fx_id in SPRITE_FX_CATALOG:
            out = apply_sprite_fx_rgba(src, fx_id=fx_id, phase=0.33)
            out_arr = np.array(out, dtype=np.uint8)
            self.assertEqual(out.size, src.size)
            # Transparent background corners must remain completely transparent
            self.assertEqual(int(out_arr[0, 0, 3]), 0, f"Alpha leaked for {fx_id}")
            self.assertEqual(int(out_arr[11, 11, 3]), 0, f"Alpha leaked for {fx_id}")

        shifted = np.array(apply_sprite_fx_rgba(src, fx_id="hue_cycle", phase=0.33), dtype=np.uint8)
        # Pure red rotated ~120° becomes strongly green
        r, g, b, a = [int(v) for v in shifted[6, 6]]
        self.assertEqual(a, 255)
        self.assertGreater(g, r + 150)
        self.assertGreater(g, b + 150)

        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            save_room_decor("gimp", {"sprite_fx": "vapor_duotone", "tts_voice": "Puck"}, rooms_dir=rdir)
            loaded = load_room_decor("gimp", rooms_dir=rdir)
            self.assertEqual(loaded["sprite_fx"], "vapor_duotone")
            self.assertEqual(loaded["tts_voice"], "Puck")

    def test_utau_nested_discovery_delta_x_sampa_and_formant_preset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            av_dir = root / "assets_voices"
            nested = av_dir / "utau" / "DemoBank" / "inner" / "voice"
            nested.mkdir(parents=True)
            _make_sine_wav(nested / "en_a.wav", freq_hz=440.0, dur_s=0.25)
            (nested / "oto.ini").write_text("en_a.wav=- A,10,40,-120,20,10\n", encoding="utf-8")

            banks = discover_utau_banks(
                rooms_dir=root / "rooms",
                external_root=root / "ext",
                assets_voices_dir=av_dir,
            )
            self.assertIn("DemoBank", banks)
            self.assertEqual(banks["DemoBank"], nested)

            # Explicit formant preset must override even when a bank directory is passed/discovered
            r_formant = render_utau_sentence_wav(
                "hello!", root / "f.wav", bank_dir=UTAU_FORMANT_PRESET_ID, pitch_mult=1.2, speed_mult=1.3
            )
            self.assertIsNotNone(r_formant)
            self.assertEqual(r_formant[2], "utau_formant")

            # Case-sensitive Delta X-SAMPA alias '- A' matches syllable 'a'
            r_delta = render_utau_sentence_wav("a a", root / "d.wav", bank_dir=nested)
            self.assertIsNotNone(r_delta)
            self.assertEqual(r_delta[2], "utau_bank")

    def test_gibberlink_handshake_and_ggwave_cli_attached_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            s_hs, m_hs = encode_gibberlink_samples("hi", handshake=True, external_root=root / "empty")
            s_no, m_no = encode_gibberlink_samples("hi", handshake=False, external_root=root / "empty")
            self.assertTrue(m_hs["handshake"])
            self.assertFalse(m_no["handshake"])
            self.assertGreater(s_hs.size, s_no.size + 4000)

            s_fast, _ = encode_gibberlink_samples(
                "hi", handshake=False, speed_mult=1.5, external_root=root / "empty"
            )
            self.assertLess(s_fast.size, s_no.size)

            fake_bin = root / "ggwave-to-file"
            fake_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            fake_bin.chmod(0o755)
            captured_cmds = []

            def _fake_run(cmd, input=None, **_kwargs):
                captured_cmds.append((cmd, input))
                for arg in cmd:
                    if arg.startswith("-f"):
                        _make_sine_wav(Path(arg[2:]), freq_hz=1200.0, dur_s=0.15)
                class _Res:
                    returncode = 0
                return _Res()

            with patch("companion.voice_engines.find_ggwave_binary", return_value=fake_bin), \
                 patch("companion.voice_engines.subprocess.run", side_effect=_fake_run):
                _s, meta = encode_gibberlink_samples("test msg", protocol_id=2, handshake=False)
            self.assertEqual(meta["protocol"], "ggwave_cli")
            self.assertTrue(captured_cmds)
            cmd = captured_cmds[0][0]
            self.assertTrue(any(a.startswith("-f") and len(a) > 2 for a in cmd))
            self.assertIn("-p2", cmd)
            self.assertIn("-v50", cmd)

    def test_bytebeat_js_discovery_and_sandboxed_node_runner(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bb_dir = root / "av" / "bytebeat"
            bb_dir.mkdir(parents=True)
            (bb_dir / "sine.txt").write_text("sin(t / 20) * 0.5", encoding="utf-8")
            (bb_dir / "func.txt").write_text("return t => Math.sin(t * 440 * Math.PI * 2) * 0.4", encoding="utf-8")
            found = discover_bytebeat_files(
                rooms_dir=root / "rooms",
                external_root=root / "ext",
                assets_voices_dir=root / "av",
            )
            self.assertIn("file:sine", found)
            self.assertIn("file:func", found)

            chunks = eval_js_bytebeat_chunks("sin(t / 16) * 0.5", [(0, 200, 65)], bb_rate=8000)
            if chunks is not None:  # node present
                self.assertEqual(len(chunks), 1)
                self.assertEqual(chunks[0].size, 200)
                self.assertGreater(float(np.max(np.abs(chunks[0]))), 0.1)
                # Sandbox must block require/process access
                blocked = eval_js_bytebeat_chunks("require('fs').readFileSync('/etc/passwd')", [(0, 16, 0)])
                # Returns silent zeros (caught inside vm loop) — never leaks data
                self.assertTrue(blocked is None or float(np.max(np.abs(blocked[0]))) == 0.0)
                r_js = render_bytebeat_sentence_wav(
                    "ok!", root / "js.wav", bytebeat_file=found["file:func"], bb_rate=8000
                )
                self.assertIsNotNone(r_js)
                self.assertGreater(r_js[1], 0.05)

    def test_tracker_recursive_discovery_sample_names_and_sound_decor_keys(self):
        raw_i8 = (np.sin(np.linspace(0, 16 * math.pi, 128)) * 90).astype(np.int8).tobytes()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mod_p = root / "av" / "amiga" / "Skaven252" / "track.mod"
            mod_p.parent.mkdir(parents=True)
            _build_synthetic_mod(mod_p, raw_i8)
            mods = discover_tracker_modules(
                rooms_dir=root / "rooms",
                external_root=root / "ext",
                assets_voices_dir=root / "av",
            )
            self.assertEqual(len(mods), 1)
            self.assertEqual(mods[0].name, "track.mod")
            names = list_tracker_sample_names(mods[0])
            self.assertEqual(names, [(0, "Lead01")])

            r_fb = render_tracker_sentence_wav("hi", root / "fb.wav", mod_path=TRACKER_FALLBACK_PRESET_ID)
            self.assertIsNotNone(r_fb)
            self.assertEqual(r_fb[2], "amiga_fallback")

            rdir = root / "rooms"
            save_room_decor(
                "antigravity_tan",
                {
                    "voice_pitch": 1.35,
                    "voice_speed": 1.25,
                    "gibberlink_handshake": False,
                    "gibberlink_protocol": 7,
                    "bytebeat_rate": 11025,
                },
                rooms_dir=rdir,
            )
            d = load_room_decor("antigravity_tan", rooms_dir=rdir)
            self.assertAlmostEqual(d["voice_pitch"], 1.35)
            self.assertAlmostEqual(d["voice_speed"], 1.25)
            self.assertIs(d["gibberlink_handshake"], False)
            self.assertEqual(d["gibberlink_protocol"], 7)
            self.assertEqual(d["bytebeat_rate"], 11025)

    def test_smooth_bytebeat_trailing_semicolon_channels_and_mood_overrides(self):
        self.assertEqual(parse_channel_spec("1,2", 4), [0, 1])
        self.assertEqual(parse_channel_spec("2-4", 6), [1, 2, 3])
        self.assertEqual(parse_channel_spec("all", 4), [0, 1, 2, 3])
        self.assertEqual(parse_channel_spec("", 4), [0, 1])
        self.assertEqual(parse_channel_spec("99", 4), [0, 1])

        base_opts = {
            "bytebeat_preset": "42_melody",
            "voice_pitch": 1.0,
            "mood_voice_map": {
                "happy": {"voice_mode": "bytebeat", "bytebeat_preset": "sierpinski", "voice_pitch": 1.25},
                "alert": {"voice_mode": "gibberlink"},
            },
        }
        m_idle, o_idle = resolve_voice_for_mood("utau", base_opts, mood="idle")
        self.assertEqual(m_idle, "utau")
        self.assertEqual(o_idle["bytebeat_preset"], "42_melody")
        m_hap, o_hap = resolve_voice_for_mood("utau", base_opts, mood="happy")
        self.assertEqual(m_hap, "bytebeat")
        self.assertEqual(o_hap["bytebeat_preset"], "sierpinski")
        self.assertAlmostEqual(o_hap["voice_pitch"], 1.25)
        self.assertEqual(base_opts["bytebeat_preset"], "42_melody")  # caller dict not mutated

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            r_smooth = render_bytebeat_sentence_wav("Hello bytebeat friend!", root / "smooth.wav", chopped=False)
            r_chop = render_bytebeat_sentence_wav("Hello bytebeat friend!", root / "chop.wav", chopped=True)
            self.assertIsNotNone(r_smooth)
            self.assertIsNotNone(r_chop)
            self.assertGreater(r_smooth[1], 0.7)

            # Trailing semicolon JS bytebeat (matches bloop factory style)
            js_file = root / "semi.txt"
            js_file.write_text("a = t >> 2, (a & (t >> 6)) + 128;\n", encoding="utf-8")
            r_semi = render_bytebeat_sentence_wav("hi!", root / "semi.wav", bytebeat_file=js_file, chopped=False)
            self.assertIsNotNone(r_semi)
            self.assertGreater(r_semi[1], 0.7)

            rdir = root / "rooms"
            save_room_decor(
                "gimp",
                {
                    "bytebeat_chopped": True,
                    "tracker_play_mode": "snippet",
                    "tracker_channels": "1,3",
                    "mood_voice_map": {"happy": {"voice_mode": "gibberlink"}},
                },
                rooms_dir=rdir,
            )
            d = load_room_decor("gimp", rooms_dir=rdir)
            self.assertIs(d["bytebeat_chopped"], True)
            self.assertEqual(d["tracker_play_mode"], "snippet")
            self.assertEqual(d["tracker_channels"], "1,3")
            self.assertEqual(d["mood_voice_map"]["happy"]["voice_mode"], "gibberlink")

            # Synthetic MOD channel count + live snippet render
            raw_i8 = (np.sin(np.linspace(0, 16 * math.pi, 128)) * 90).astype(np.int8).tobytes()
            mod_p = root / "snip.mod"
            _build_synthetic_mod(mod_p, raw_i8)
            n_ch = get_tracker_channel_count(mod_p)
            self.assertIn(n_ch, (0, 4))
            r_snip = render_tracker_snippet_wav("amiga!", root / "snip.wav", mod_path=mod_p, channels="1,2")
            self.assertIsNotNone(r_snip)
            self.assertTrue(r_snip[0].is_file())

    def test_smooth_continuous_wavetable_microchop_synth_and_chopped_toggle(self):
        from companion.audio import SoundEngine, render_synth_sentence_wav
        from companion.speech import render_microchop_sentence_wav, render_wavetable_sentence_wav

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rdir = root / "rooms"
            # Default chopped_speech is False (smooth continuous across engines)
            d_default = load_room_decor("gimp", rooms_dir=rdir)
            self.assertIs(d_default["chopped_speech"], False)
            save_room_decor("gimp", {"chopped_speech": True}, rooms_dir=rdir)
            self.assertIs(load_room_decor("gimp", rooms_dir=rdir)["chopped_speech"], True)

            t = np.linspace(0.0, 2.0 * math.pi, 64, endpoint=False)
            cycle = (0.7 * np.sin(t) + 0.3 * np.sin(2.0 * t)).astype(np.float32)
            wt_res = render_wavetable_sentence_wav("Hello world? Neat!", cycle, root / "wt.wav", style="gimp")
            self.assertIsNotNone(wt_res)
            self.assertGreater(wt_res[1], 0.3)
            with wave.open(str(wt_res[0]), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getsampwidth(), 2)

            sy_res = render_synth_sentence_wav("Smooth synth talk!", style="krita", out_path=root / "sy.wav")
            self.assertIsNotNone(sy_res)
            self.assertGreater(sy_res[1], 0.3)

            # Create two short WAV clips for microchop sentence rendering
            clip_paths = []
            for idx, freq in enumerate((380.0, 520.0)):
                cp = root / f"clip_{idx}.wav"
                ts = np.linspace(0.0, 0.08, int(22050 * 0.08), endpoint=False)
                pcm = (np.sin(2.0 * math.pi * freq * ts) * 14000.0).astype("<i2")
                with wave.open(str(cp), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(22050)
                    wf.writeframes(pcm.tobytes())
                clip_paths.append(cp)

            mc_res = render_microchop_sentence_wav("Chopped no more!", clip_paths, root / "mc.wav")
            self.assertIsNotNone(mc_res)
            self.assertGreater(mc_res[1], 0.3)

            eng = SoundEngine(cache_dir=root / "cache", rooms_dir=rdir, enabled=False)
            for vm in ("wavetable", "microchop", "synth", "auto"):
                _played, dur, wp, _lbl = eng.play_sentence("gimp", "Testing smooth flow!", voice_mode=vm)
                self.assertGreater(dur, 0.2, f"Failed for mode={vm}")
                self.assertIsNotNone(wp)
                self.assertTrue(wp.is_file())


if __name__ == "__main__":
    unittest.main()
