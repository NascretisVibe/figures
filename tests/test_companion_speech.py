"""Unit tests for Desktop Companion typewriter cadence, Animalese, AKWF, micro-chop & voice stealing."""

from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import wave

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion import (  # noqa: E402
    SoundEngine,
    TypewriterSpeechController,
    build_microchop_bank,
    discover_letter_bank,
    find_akwf_waveform,
    find_microchop_sources,
    format_app_state,
    get_profile,
    list_animalese_banks,
    load_akwf_cycle,
    load_room_decor,
    render_animalese_sentence_wav,
    save_room_decor,
    synth_wavetable_blip,
)


def _write_test_wav(path: Path, samples_f32: np.ndarray, sample_rate: int = 22050) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.rint(samples_f32 * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return path


class TestCompanionSpeech(unittest.TestCase):
    def test_typewriter_stride_pauses_inflection_and_skip(self):
        ctrl = TypewriterSpeechController()
        ctrl.start("Hi! Ready?", chars_per_sec=40.0, blip_stride=2)
        self.assertTrue(ctrl.active)
        self.assertTrue(ctrl.revealing)

        triggers = []
        inflections = []
        # Step cleanly at dt = 0.025s (1 char/tick) until reveal completes
        for _ in range(120):
            ev = ctrl.tick(0.025)
            if ev["trigger_char"] is not None:
                triggers.append(ev["trigger_char"])
                inflections.append(ev["inflection"])
            if not ctrl.revealing:
                break

        self.assertEqual(ctrl.visible_text, "Hi! Ready?")
        self.assertFalse(ctrl.revealing)
        self.assertTrue(ctrl.active)  # Still lingering before hiding
        # Alphanumeric chars: H, i, R, e, a, d, y (7 chars), stride=2 -> indices 0,2,4,6 => h, r, a, y
        self.assertEqual(triggers, ["h", "r", "a", "y"])
        self.assertEqual(inflections[0], "exclaim")
        self.assertEqual(inflections[-1], "question")

        # Linger until finished
        finished = False
        for _ in range(300):
            ev = ctrl.tick(0.05)
            if ev["finished"]:
                finished = True
                break
        self.assertTrue(finished)
        self.assertFalse(ctrl.active)

        # Skip to end
        ctrl.start("Testing skip.", blip_stride=2)
        full = ctrl.skip_to_end()
        self.assertEqual(full, "Testing skip.")
        self.assertFalse(ctrl.revealing)
        self.assertTrue(ctrl.active)

    def test_discover_letter_bank_and_list_banks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bank_dir = root / "kiki" / "animaleze" / "squeaky"
            bank_dir.mkdir(parents=True)
            for ch in "abcdefghijk":
                (bank_dir / f"snd_squeaky_{ch}.ogg").write_bytes(b"OggS")

            non_bank = root / "kiki" / "animaleze" / "tiny"
            non_bank.mkdir(parents=True)
            (non_bank / "snd_a.ogg").write_bytes(b"OggS")

            found = discover_letter_bank(bank_dir)
            self.assertEqual(len(found), 11)
            self.assertIn("k", found)
            self.assertEqual(discover_letter_bank(non_bank), {})

            banks = list_animalese_banks(external_root=root, rooms_dir=root / "rooms", app_id="krita")
            self.assertIn("squeaky", banks)
            self.assertNotIn("tiny", banks)

    def test_akwf_cycle_load_and_wavetable_synth(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            akwf_dir = root / "AKWF" / "AKWF_bitreduced"
            t = np.linspace(0.0, 2.0 * np.pi, 600, endpoint=False, dtype=np.float32)
            cycle_src = (0.7 * np.sin(t) + 0.3 * np.sin(3.0 * t)).astype(np.float32)
            wf = _write_test_wav(akwf_dir / "AKWF_0001.wav", cycle_src, sample_rate=44100)

            resolved = find_akwf_waveform("gimp", external_root=root)
            self.assertEqual(resolved, wf)

            loaded = load_akwf_cycle(resolved)
            self.assertEqual(len(loaded), 600)
            self.assertAlmostEqual(float(np.max(np.abs(loaded))), 1.0, places=3)

            out_wav = root / "out" / "blip.wav"
            res_path = synth_wavetable_blip(
                loaded,
                freq_hz=260.0,
                dur_s=0.07,
                pitch_end_ratio=1.22,
                bitcrush_steps=12,
                out_path=out_wav,
            )
            self.assertTrue(res_path.is_file())
            with wave.open(str(res_path), "rb") as w:
                self.assertEqual(w.getnchannels(), 1)
                self.assertEqual(w.getsampwidth(), 2)
                frames = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
                self.assertGreater(int(np.max(np.abs(frames))), 1000)

    def test_microchop_bank_slicing_and_manifest_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wilber_dir = root / "wilber"
            sr = 22050
            # Build 1.2s WAV: silence + loud tone bursts + silence
            sig = np.zeros(int(sr * 1.2), dtype=np.float32)
            burst_len = int(sr * 0.25)
            t_burst = np.linspace(0.0, 0.25, burst_len, endpoint=False, dtype=np.float32)
            s1, s2 = int(sr * 0.15), int(sr * 0.65)
            sig[s1 : s1 + burst_len] = 0.8 * np.sin(2.0 * np.pi * 440.0 * t_burst)
            sig[s2 : s2 + burst_len] = 0.75 * np.sin(2.0 * np.pi * 660.0 * t_burst)
            src_wav = _write_test_wav(wilber_dir / "shutter.wav", sig, sample_rate=sr)

            sources = find_microchop_sources("gimp", external_root=root, rooms_dir=root / "rooms")
            self.assertEqual(sources, [src_wav])

            out_dir = root / "cache" / "chops"
            chops = build_microchop_bank(sources, out_dir=out_dir, num_chops=4, slice_ms=90)
            self.assertGreaterEqual(len(chops), 2)
            self.assertTrue((out_dir / "manifest.json").is_file())
            mtime_before = chops[0].stat().st_mtime_ns

            # Second call hits manifest cache without rewriting slices
            chops_cached = build_microchop_bank(sources, out_dir=out_dir, num_chops=4, slice_ms=90)
            self.assertEqual(chops_cached, chops)
            self.assertEqual(chops_cached[0].stat().st_mtime_ns, mtime_before)

    def test_sound_engine_voice_stealing_and_mode_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bank_dir = root / "ext" / "kiki" / "animaleze" / "default"
            bank_dir.mkdir(parents=True)
            for ch in "abcdefghijkl":
                _write_test_wav(bank_dir / f"snd_{ch}.wav", np.ones(400, dtype=np.float32) * 0.2)

            engine = SoundEngine(
                enabled=True,
                cache_dir=root / "sfx_cache",
                rooms_dir=root / "rooms",
                external_audio_root=root / "ext",
            )
            engine._player = "/usr/bin/aplay"

            p_path, p_kind = engine.resolve_speech_char(
                "krita", "a", inflection="question", voice_mode="animalese", animalese_bank="default"
            )
            self.assertEqual(p_kind, "animalese")
            self.assertEqual(p_path.name, "snd_a.wav")

            proc1 = MagicMock()
            proc1.poll.return_value = None  # Still running
            proc2 = MagicMock()
            proc2.poll.return_value = None

            with patch("companion.audio.subprocess.Popen", side_effect=[proc1, proc2]) as popen_mock:
                ok1, _, _ = engine.play_speech_char("krita", "a", voice_mode="animalese", bypass_rate_limit=True)
                ok2, _, _ = engine.play_speech_char("krita", "b", voice_mode="animalese", bypass_rate_limit=True)
                self.assertTrue(ok1)
                self.assertTrue(ok2)
                self.assertEqual(popen_mock.call_count, 2)
                proc1.terminate.assert_called_once()

    def test_room_decor_voice_settings_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            decor = load_room_decor("gimp", rooms_dir=rooms_dir)
            self.assertEqual(decor["voice_mode"], "auto")
            self.assertEqual(decor["animalese_bank"], "default")
            self.assertEqual(decor["voice_stride"], 2)

            decor["voice_mode"] = "wavetable"
            decor["animalese_bank"] = "squeaky"
            decor["voice_stride"] = 3
            save_room_decor("gimp", decor, rooms_dir=rooms_dir)

            reloaded = load_room_decor("gimp", rooms_dir=rooms_dir)
            self.assertEqual(reloaded["voice_mode"], "wavetable")
            self.assertEqual(reloaded["animalese_bank"], "squeaky")
            self.assertEqual(reloaded["voice_stride"], 3)

    def test_sentence_stitched_animalese_decor_defaults_and_greetings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bank_dir = root / "squeaky"
            sr = 22050
            t = np.linspace(0.0, 0.12, int(sr * 0.12), endpoint=False, dtype=np.float32)
            for idx, ch in enumerate("abcdefghijklmno"):
                freq = 320.0 + idx * 18.0
                _write_test_wav(bank_dir / f"snd_squeaky_{ch}.wav", 0.5 * np.sin(2.0 * np.pi * freq * t), sample_rate=sr)

            out_wav = root / "stitched.wav"
            res = render_animalese_sentence_wav("Abc, def? Ghi!", bank_dir, out_wav)
            self.assertIsNotNone(res)
            wav_path, dur_s = res
            self.assertTrue(wav_path.is_file())
            self.assertGreater(dur_s, 0.6)
            self.assertLess(dur_s, 2.5)
            with wave.open(str(wav_path), "rb") as w:
                self.assertEqual(w.getnchannels(), 1)
                self.assertEqual(w.getsampwidth(), 2)
                pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
                self.assertGreater(int(np.max(np.abs(pcm))), 5000)

            ag_decor = load_room_decor("antigravity_tan", rooms_dir=root / "rooms")
            self.assertEqual(ag_decor["voice_mode"], "animalese")
            self.assertEqual(ag_decor["animalese_bank"], "squeaky")

        ag_greeting = get_profile("antigravity_tan")["greeting"]
        self.assertNotIn("GIMP", ag_greeting)
        ag_state_txt = format_app_state(None, app_id="antigravity_tan")
        self.assertNotIn("No live app state connected yet", ag_state_txt)
        self.assertIn("Antigravity", ag_state_txt)


if __name__ == "__main__":
    unittest.main()
