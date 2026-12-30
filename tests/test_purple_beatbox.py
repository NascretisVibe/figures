"""Clean-core tests for the Purple Trombone Beatbox voice engine."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
import wave

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.audio import SENTENCE_VOICE_MODES, SoundEngine  # noqa: E402
from companion.engine_settings import get_engine_settings_schema  # noqa: E402
from companion.speech import VOICE_MODE_LABELS, VOICE_MODES  # noqa: E402
from companion.voice_engines import render_purple_trombone_beatbox_wav  # noqa: E402


class TestPurpleTromboneBeatbox(unittest.TestCase):
    def test_registered_in_voice_catalog_and_settings(self):
        self.assertIn("purple_beatbox", VOICE_MODES)
        self.assertIn("purple_beatbox", VOICE_MODE_LABELS)
        self.assertIn("purple_beatbox", SENTENCE_VOICE_MODES)
        schema = get_engine_settings_schema("voice", "purple_beatbox")
        keys = {f["key"] for f in schema["fields"]}
        self.assertEqual(keys, {"tempo_bpm", "bass_depth", "tract_wobble", "groove_swing"})

    def test_renders_non_silent_wav_and_respects_tempo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p_fast = Path(tmp) / "fast.wav"
            p_slow = Path(tmp) / "slow.wav"
            r_fast = render_purple_trombone_beatbox_wav(
                "boom tss kaa woo bap zzz!",
                p_fast,
                tempo_bpm=160.0,
                bass_depth=1.1,
                tract_wobble=0.8,
                groove_swing=0.2,
            )
            r_slow = render_purple_trombone_beatbox_wav(
                "boom tss kaa woo bap zzz!",
                p_slow,
                tempo_bpm=84.0,
                bass_depth=0.7,
                tract_wobble=0.3,
                groove_swing=0.05,
            )
            self.assertEqual(r_fast["engine"], "purple_beatbox")
            self.assertTrue(p_fast.is_file() and p_slow.is_file())
            self.assertGreater(r_slow["duration_s"], r_fast["duration_s"])
            with wave.open(str(p_fast), "rb") as wf:
                raw = wf.readframes(wf.getnframes())
            pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
            self.assertGreater(float(np.sqrt(np.mean(pcm * pcm))), 0.05)

    def test_sound_engine_sentence_dispatch(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            se = SoundEngine(rooms_dir=Path(tmp) / "rooms")
            se.cache_dir = Path(tmp) / "cache"
            se.cache_dir.mkdir(parents=True, exist_ok=True)
            with patch.object(se, "_play_wav_async", return_value=True) if hasattr(se, "_play_wav_async") else patch("companion.audio.subprocess.Popen"):
                ok, dur, wav_p, label = se.play_sentence(
                    "lmms",
                    "bap tss woo!",
                    voice_mode="purple_beatbox",
                    voice_opts={"voice_params": {"purple_beatbox": {"tempo_bpm": 128.0, "bass_depth": 0.9}}},
                )
            self.assertTrue(ok)
            self.assertEqual(label, "purple_beatbox")
            self.assertGreater(dur, 0.2)
            self.assertTrue(Path(wav_p).is_file())


if __name__ == "__main__":
    unittest.main()
