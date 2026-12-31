"""Tests for the lightweight Chimera-inspired vocal synth (beatbox, speak, sing, bestiary & CLI fallback)."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
import wave

import numpy as np

from companion.audio import SENTENCE_VOICE_MODES
from companion.chimera_voice import (
    CHIMERA_BODIES,
    CHIMERA_CREATURES,
    CHIMERA_MODES,
    render_chimera_vocal_wav,
    resolve_chimera_creature,
)
from companion.engine_settings import get_engine_settings_schema
from companion.speech import VOICE_MODE_LABELS, VOICE_MODES


def _read_pcm_float(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


class ChimeraVoiceTests(unittest.TestCase):
    def test_registration_and_settings_schema(self) -> None:
        self.assertIn("chimera", VOICE_MODES)
        self.assertIn("chimera", VOICE_MODE_LABELS)
        self.assertIn("chimera", SENTENCE_VOICE_MODES)
        schema = get_engine_settings_schema("voice", "chimera")
        keys = {f["key"] for f in schema["fields"]}
        self.assertTrue({"chimera_mode", "body", "creature", "tempo_bpm", "vibrato", "tract_scale", "backend"} <= keys)

    def test_all_four_modes_render_clean_wavs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            for mode in CHIMERA_MODES:
                out = Path(td) / f"{mode}.wav"
                res = render_chimera_vocal_wav(
                    "boots and cats hello world?",
                    out,
                    chimera_mode=mode,
                    body="female",
                    mood="happy",
                )
                self.assertEqual(res["engine"], f"chimera_{mode}")
                self.assertEqual(res["backend"], "builtin")
                self.assertGreater(res["duration_s"], 0.05)
                samples = _read_pcm_float(out)
                self.assertTrue(np.all(np.isfinite(samples)))
                rms = float(np.sqrt(np.mean(samples * samples)))
                self.assertGreater(rms, 0.01)

    def test_beatbox_produces_percussive_transients(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bb.wav"
            render_chimera_vocal_wav(
                "bptk fsb ktdw bpkf",
                out,
                chimera_mode="beatbox",
                tempo_bpm=120.0,
            )
            samples = _read_pcm_float(out)
            rms = float(np.sqrt(np.mean(samples * samples)))
            peak = float(np.max(np.abs(samples)))
            crest = peak / max(1e-6, rms)
            self.assertGreater(crest, 2.2)

    def test_all_creatures_and_auto_mapping(self) -> None:
        self.assertEqual(resolve_chimera_creature("auto", "scratch"), "cat")
        self.assertEqual(resolve_chimera_creature("auto", "firefox"), "cat")
        self.assertEqual(resolve_chimera_creature("auto", "pepako_puppet"), "songbird")
        self.assertEqual(resolve_chimera_creature("auto", "cachyos"), "seal")
        self.assertEqual(resolve_chimera_creature("auto", "kde_konqi"), "alligator")
        self.assertEqual(resolve_chimera_creature("auto", "lmms"), "whale")

        with tempfile.TemporaryDirectory() as td:
            for cr in CHIMERA_CREATURES:
                if cr == "auto":
                    continue
                out = Path(td) / f"cr_{cr}.wav"
                res = render_chimera_vocal_wav("hello creature friend", out, chimera_mode="creature", creature=cr)
                self.assertEqual(res["creature"], cr)
                self.assertGreater(res["duration_s"], 0.05)
                samples = _read_pcm_float(out)
                self.assertGreater(float(np.sqrt(np.mean(samples * samples))), 0.01)

    def test_bodies_and_ipa_flag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            for body in CHIMERA_BODIES:
                for use_ipa in (True, False):
                    out = Path(td) / f"spk_{body}_{use_ipa}.wav"
                    res = render_chimera_vocal_wav(
                        "testing chimera speech!",
                        out,
                        chimera_mode="speak",
                        body=body,
                        use_ipa=use_ipa,
                    )
                    self.assertEqual(res["body"], body)
                    self.assertGreater(res["duration_s"], 0.05)

    def test_cli_backend_uses_mock_and_falls_back_gracefully(self) -> None:
        class _FakeProc:
            def __init__(self, rc: int) -> None:
                self.returncode = rc

        with tempfile.TemporaryDirectory() as td:
            out_ok = Path(td) / "cli_ok.wav"

            def _mock_ok(cmd, **_kw):
                # Write a tiny valid WAV into the temp dir passed to `chimera render beatbox <outdir>`
                outdir = Path(cmd[3])
                wav_p = outdir / "beatbox.wav"
                with wave.open(str(wav_p), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(22050)
                    wf.writeframes(np.zeros(4000, dtype="<i2").tobytes())
                return _FakeProc(0)

            res_ok = render_chimera_vocal_wav(
                "boom tss",
                out_ok,
                chimera_mode="beatbox",
                backend="chimera_cli",
                chimera_bin="/usr/bin/chimera",
                cli_runner=_mock_ok,
            )
            self.assertEqual(res_ok["backend"], "chimera_cli")
            self.assertTrue(out_ok.is_file())

            # Failing CLI falls back seamlessly to built-in NumPy synth
            out_fb = Path(td) / "cli_fb.wav"
            res_fb = render_chimera_vocal_wav(
                "boom tss",
                out_fb,
                chimera_mode="beatbox",
                backend="chimera_cli",
                chimera_bin="/usr/bin/chimera",
                cli_runner=lambda *_a, **_kw: _FakeProc(1),
            )
            self.assertEqual(res_fb["backend"], "builtin")
            self.assertGreater(res_fb["duration_s"], 0.05)


if __name__ == "__main__":
    unittest.main()
