"""Clean-repo-safe tests for companion grouping, audible IPA layer, oscilloscope synth & live scope tap."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import time
import unittest
import wave

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED = REPO_ROOT / "shared"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

from ai_lab.sprite_engines import OscilloscopeCrtEngine  # noqa: E402
from companion.audio import AudioScopeMonitor, SENTENCE_VOICE_MODES, SoundEngine  # noqa: E402
from companion.engine_settings import get_engine_settings_schema  # noqa: E402
from companion.profiles import get_companion_category, group_profile_ids  # noqa: E402
from companion.speech import VOICE_MODE_LABELS, VOICE_MODES  # noqa: E402
from companion.voice_engines import (  # noqa: E402
    render_animalese_js_sentence_wav,
    render_oscilloscope_vocal_wav,
    render_samuel_sentence_wav,
    render_utau_sentence_wav,
)
from companion.voice_pipeline import (  # noqa: E402
    get_ipa_backend_name,
    ipa_to_animalese_letters,
    ipa_to_samuel_frames,
    ipa_to_utau_syllables,
    text_to_ipa,
)


class TestCompanionGrouping(unittest.TestCase):
    def test_categories_and_grouped_ordering(self):
        self.assertEqual(get_companion_category("pepako_puppet")[0], "core")
        self.assertEqual(get_companion_category("gimp")[0], "creative")
        self.assertEqual(get_companion_category("krita")[0], "creative")
        self.assertEqual(get_companion_category("kde_kori")[0], "kde")
        self.assertEqual(get_companion_category("cachyos")[0], "os_web")
        self.assertEqual(get_companion_category("firefox")[0], "os_web")
        self.assertEqual(get_companion_category("antigravity_tan")[0], "antigravity")
        self.assertEqual(get_companion_category("antigravity_opus")[0], "models")
        self.assertEqual(get_companion_category("my_forged_bot")[0], "custom")

        groups = group_profile_ids(
            [
                "my_forged_bot",
                "antigravity_opus",
                "firefox",
                "gimp",
                "pepako_puppet",
                "kde_konqi",
                "antigravity_tan",
            ]
        )
        cat_ids = [cid for cid, _lbl, _ids in groups]
        self.assertEqual(
            cat_ids,
            ["core", "creative", "kde", "os_web", "antigravity", "models", "custom"],
        )


class TestAudibleIPALayer(unittest.TestCase):
    def test_dictionary_and_silent_e_rules(self):
        self.assertIn(get_ipa_backend_name(), ("espeak-ng", "builtin-dict"))
        self.assertEqual(text_to_ipa("knight"), "naɪt")
        self.assertEqual(text_to_ipa("through"), "θruː")
        self.assertEqual(text_to_ipa("bridge"), "brɪdʒ")
        self.assertEqual(text_to_ipa("hello"), "həloʊ")
        # Silent trailing -e rule for unlisted words (e.g., "gaze", "mute")
        self.assertIn("eɪ", text_to_ipa("gaze"))
        self.assertIn("juː", text_to_ipa("mute"))

    def test_ipa_acoustic_bridges_and_audible_diff(self):
        phrase = "knight through psychology"
        anim = ipa_to_animalese_letters(phrase)
        self.assertNotIn("kn", anim)
        self.assertNotIn("ps", anim)
        self.assertIn("nait", anim)
        self.assertIn("throo", anim)
        self.assertIn("saikoleji", anim)
        utau = ipa_to_utau_syllables(phrase)
        self.assertTrue(len(utau) >= 3)
        frames = ipa_to_samuel_frames(phrase)
        self.assertTrue(len(frames) >= 6)

        with tempfile.TemporaryDirectory() as tmp:
            p_raw = Path(tmp) / "raw_js.wav"
            p_ipa = Path(tmp) / "ipa_js.wav"
            r_raw = render_animalese_js_sentence_wav(phrase, p_raw, use_ipa=False)
            r_ipa = render_animalese_js_sentence_wav(phrase, p_ipa, use_ipa=True)
            self.assertEqual(r_ipa["engine"], "animalese_js_ipa")
            self.assertNotEqual(p_raw.read_bytes(), p_ipa.read_bytes())

            s_raw = Path(tmp) / "raw_sam.wav"
            s_ipa = Path(tmp) / "ipa_sam.wav"
            res_sr = render_samuel_sentence_wav(phrase, s_raw, use_ipa=False)
            res_si = render_samuel_sentence_wav(phrase, s_ipa, use_ipa=True)
            self.assertEqual(res_si["engine"], "samuel_ipa")
            self.assertNotEqual(s_raw.read_bytes(), s_ipa.read_bytes())
            self.assertGreater(res_sr["duration_s"], 0.1)
            self.assertGreater(res_si["duration_s"], 0.1)

            u_ipa = Path(tmp) / "ipa_utau.wav"
            u_res = render_utau_sentence_wav(phrase, u_ipa, use_ipa=True)
            self.assertIsNotNone(u_res)
            self.assertTrue(u_res[2].endswith("_ipa"))

            eng = SoundEngine(enabled=False, cache_dir=tmp)
            _ok, dur, wp, lbl = eng.play_sentence(
                "pepako_puppet",
                phrase,
                voice_mode="samuel",
                voice_opts={"voice_ipa_enabled": True},
            )
            self.assertEqual(lbl, "samuel_ipa")
            self.assertGreater(dur, 0.1)
            self.assertIsNotNone(wp)


class TestOscilloscopeSynthAndLiveScope(unittest.TestCase):
    def test_registered_and_stereo_xy_shapes(self):
        self.assertIn("oscilloscope_synth", VOICE_MODES)
        self.assertIn("oscilloscope_synth", VOICE_MODE_LABELS)
        self.assertIn("oscilloscope_synth", SENTENCE_VOICE_MODES)
        schema = get_engine_settings_schema("voice", "oscilloscope_synth")
        self.assertIsNotNone(schema)
        keys = [f["key"] for f in schema["fields"]]
        self.assertIn("shape_preset", keys)

        with tempfile.TemporaryDirectory() as tmp:
            for shape in ("sphere", "lissajous", "starflower", "torus", "orbit"):
                out_wav = Path(tmp) / f"{shape}.wav"
                res = render_oscilloscope_vocal_wav(
                    "hello world",
                    out_wav,
                    shape_preset=shape,
                    use_ipa=True,
                )
                self.assertEqual(res["channels"], 2)
                self.assertEqual(res["shape"], shape)
                with wave.open(str(out_wav), "rb") as wf:
                    self.assertEqual(wf.getnchannels(), 2)
                    raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
                left, right = raw[0::2], raw[1::2]
                self.assertGreater(float(np.abs(left).max()), 0.1)
                self.assertGreater(float(np.abs(right).max()), 0.1)
                self.assertFalse(np.allclose(left, right))

    def test_scope_monitor_xy_waveform_and_cairo_render(self):
        import cairo

        with tempfile.TemporaryDirectory() as tmp:
            stereo_wav = Path(tmp) / "xy.wav"
            render_oscilloscope_vocal_wav("audio sphere", stereo_wav, shape_preset="sphere")
            mono_wav = Path(tmp) / "mono.wav"
            render_samuel_sentence_wav("hello world", mono_wav, use_ipa=True)

            mon = AudioScopeMonitor()
            t0 = time.monotonic()
            self.assertTrue(mon.load_wav_playback(stereo_wav, start_ts=t0))
            xy_win = mon.sample_window(now_ts=t0 + 0.08, max_points=120)
            self.assertIsNotNone(xy_win)
            self.assertEqual(xy_win["mode"], "xy")
            self.assertGreater(len(xy_win["points"]), 20)
            self.assertTrue(all(-1.01 <= x <= 1.01 and -1.01 <= y <= 1.01 for x, y in xy_win["points"]))
            # Expired window returns None
            self.assertIsNone(mon.sample_window(now_ts=t0 + 30.0))

            # Render Cairo CRT surface with live XY audio monitor attached
            class _FakeSM:
                mood = "happy"
                speaking = True
                is_talking = True
                talk_mouth_open = True
                tilt_rad = 0.0

            eng = OscilloscopeCrtEngine()
            eng.set_audio_monitor(mon)
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 220, 220)
            cr = cairo.Context(surf)
            eng.draw_procedural(cr, _FakeSM(), 110.0, 190.0, 200.0, 200.0)

            # Mono waveform window + Cairo render
            self.assertTrue(mon.load_wav_playback(mono_wav, start_ts=t0))
            wf_win = mon.sample_window(now_ts=t0 + 0.08, max_points=120)
            self.assertIsNotNone(wf_win)
            self.assertEqual(wf_win["mode"], "waveform")
            eng.draw_procedural(cr, _FakeSM(), 110.0, 190.0, 200.0, 200.0)

            mon.clear()
            self.assertIsNone(mon.sample_window(now_ts=t0 + 0.08))


if __name__ == "__main__":
    unittest.main()
