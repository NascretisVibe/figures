"""Clean-core tests for dual Visual/Audio Narrators and contextual idle chatter gating."""

from __future__ import annotations

import json
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import wave

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.interactions import AutonomyScheduler  # noqa: E402
from companion.narrators import (  # noqa: E402
    analyze_audio_dsp,
    run_audio_narrator,
    run_visual_narrator,
)
from companion.presence import QUICK_GESTURES  # noqa: E402


def _write_wav(path: Path, samples: list[int], sr: int = 16000) -> Path:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return path


class TestNarratorsAndIdleGating(unittest.TestCase):
    def test_visual_narrator_offline_and_mocked_llm(self):
        img = Image.new("RGB", (320, 200), (24, 30, 48))
        off = run_visual_narrator(img, app_id="gimp", config={"companion_visual_narrator_model": "local_only"})
        self.assertTrue(off["ok"])
        self.assertFalse(off["used_llm"])
        self.assertIn("320x200", off["scene"])

        seen_imgs = []

        def _fake_chat(**kw):
            seen_imgs.extend(kw.get("images") or [])
            return {
                "text": json.dumps(
                    {"scene": "Dark code editor beside a canvas.", "app_hint": "GIMP", "notable": "blue brush"}
                ),
                "latency_ms": 1,
            }

        on = run_visual_narrator(
            img,
            app_id="gimp",
            config={"companion_visual_narrator_model": "gemma-4-31b-it"},
            chat_fn=_fake_chat,
        )
        self.assertTrue(on["ok"])
        self.assertTrue(on["used_llm"])
        self.assertEqual(on["scene"], "Dark code editor beside a canvas.")
        self.assertEqual(len(seen_imgs), 1)
        self.assertTrue(seen_imgs[0]["mime_type"].startswith("image/"))

    def test_audio_narrator_dsp_silence_rhythm_clipping_and_llm(self):
        sr = 16000
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1) Silence skips LLM cleanly
            sil_wav = _write_wav(root / "silence.wav", [0] * (sr * 2), sr=sr)
            dsp_sil = analyze_audio_dsp(sil_wav)
            self.assertEqual(dsp_sil["activity"], "silent")
            res_sil = run_audio_narrator(
                wav_path=sil_wav,
                config={"companion_audio_narrator_model": "gemini-2.5-flash"},
                chat_fn=lambda **_k: (_ for _ in ()).throw(AssertionError("Should not call LLM on silence")),
            )
            self.assertTrue(res_sil["ok"])
            self.assertFalse(res_sil["used_llm"])

            # 2) Rhythmic ~120 BPM kick pulse
            rhythm_samples: list[int] = []
            beat_len = sr // 2  # 0.5s = 120 BPM
            for i in range(sr * 3):
                pos = i % beat_len
                env = math.exp(-pos / (sr * 0.04))
                val = int(18000 * env * math.sin(2.0 * math.pi * 110.0 * pos / sr))
                rhythm_samples.append(val)
            rhy_wav = _write_wav(root / "rhythm.wav", rhythm_samples, sr=sr)
            dsp_rhy = analyze_audio_dsp(rhy_wav)
            self.assertEqual(dsp_rhy["activity"], "rhythmic_music")
            self.assertTrue(110 <= dsp_rhy["estimated_bpm"] <= 130, f"got BPM={dsp_rhy['estimated_bpm']}")

            # 3) Clipping burst detected
            clip_wav = _write_wav(root / "clip.wav", ([32767, -32767] * 500) + ([0] * (sr - 1000)), sr=sr)
            dsp_clip = analyze_audio_dsp(clip_wav)
            self.assertGreater(dsp_clip["clipping_pct"], 0.05)

            # 4) Mocked multimodal WAV LLM call
            seen_audio = []

            def _fake_aud_chat(**kw):
                seen_audio.extend(kw.get("images") or [])
                return {
                    "text": json.dumps(
                        {"description": "Punchy four-on-the-floor kick loop.", "mix_tip": "Add subtle hi-hat swing.", "mood": "happy"}
                    ),
                    "latency_ms": 1,
                }

            res_llm = run_audio_narrator(
                wav_path=rhy_wav,
                app_id="lmms",
                config={"companion_audio_narrator_model": "gemini-2.5-flash"},
                chat_fn=_fake_aud_chat,
            )
            self.assertTrue(res_llm["ok"])
            self.assertTrue(res_llm["used_llm"])
            self.assertEqual(res_llm["mood"], "happy")
            self.assertEqual(seen_audio[0]["mime_type"], "audio/wav")

    def test_quick_gestures_include_listen_and_contextual_idle_gating(self):
        ids = [g[0] for g in QUICK_GESTURES]
        self.assertIn("peek", ids)
        self.assertIn("listen", ids)

        sched = AutonomyScheduler()
        # Contextual skips when companion app is inactive
        self.assertIsNone(sched.pick_unprompted("lmms", 100.0, {"idle_chatter_mode": "contextual"}, app_active=False))
        # Contextual fires when app is active
        picked = sched.pick_unprompted("lmms", 100.0, {"idle_chatter_mode": "contextual"}, app_active=True)
        self.assertIsNotNone(picked)
        # Quiet always skips unless forced
        self.assertIsNone(sched.pick_unprompted("lmms", 9999.0, {"idle_chatter_mode": "quiet"}, app_active=True))
        self.assertIsNotNone(sched.pick_unprompted("lmms", 9999.0, {"idle_chatter_mode": "quiet"}, app_active=False, force=True))

    def test_dynamic_narrator_afk_backoff_change_gate_and_agent_tool(self):
        from companion.agent_tools import execute_agent_tool
        from companion.narrators import (
            DynamicNarratorController,
            load_narrator_config,
            save_narrator_config,
        )

        with tempfile.TemporaryDirectory() as tmp:
            rooms = Path(tmp) / "rooms"
            # Defaults match companion archetype
            agy_def = load_narrator_config("antigravity_tan", rooms_dir=rooms)
            self.assertEqual(agy_def["sensors"], ["bridge"])
            lmms_def = load_narrator_config("lmms", rooms_dir=rooms)
            self.assertIn("audio", lmms_def["sensors"])

            # Agent tool can read and update narrator sensing config
            upd = execute_agent_tool(
                "configure_narrator",
                {
                    "action": "update",
                    "sensors": ["visual", "bridge"],
                    "visual_focus": "Watch the brush canvas only.",
                    "min_visual_change_pct": 8,
                    "speak_mode": "quiet_bubble",
                },
                app_id="krita",
                rooms_dir=rooms,
            )
            self.assertTrue(upd["ok"])
            reloaded = load_narrator_config("krita", rooms_dir=rooms)
            self.assertEqual(reloaded["visual_focus"], "Watch the brush canvas only.")
            self.assertEqual(reloaded["min_visual_change_pct"], 8.0)
            self.assertEqual(reloaded["speak_mode"], "quiet_bubble")

            cfg = save_narrator_config(
                "gimp",
                {"sensors": ["visual", "audio", "bridge"], "min_interval_s": 30.0, "afk_pause_s": 120.0, "min_visual_change_pct": 5.0},
                rooms_dir=rooms,
            )
            ctrl = DynamicNarratorController()
            img_a = Image.new("RGB", (64, 64), (20, 20, 20))
            img_b = Image.new("RGB", (64, 64), (220, 220, 220))

            # AFK pauses narration
            afk = ctrl.evaluate_tick(100.0, cfg=cfg, user_idle_s=300.0, pil_rgb=img_a)
            self.assertFalse(afk["should_narrate"])
            self.assertEqual(afk["reason"], "afk_paused")

            # Seed baseline (no change yet -> backoff increments)
            t1 = ctrl.evaluate_tick(110.0, cfg=cfg, user_idle_s=10.0, bridge_state={"summary": "idle"}, pil_rgb=img_a, audio_dsp={"ok": True, "activity": "silent"})
            self.assertFalse(t1["should_narrate"])
            self.assertEqual(ctrl.quiet_streak, 1)

            # Real visual change + bridge change triggers immediately
            t2 = ctrl.evaluate_tick(120.0, cfg=cfg, user_idle_s=5.0, bridge_state={"summary": "brush"}, pil_rgb=img_b, audio_dsp={"ok": True, "activity": "silent"})
            self.assertTrue(t2["should_narrate"])
            self.assertIn("visual", t2["triggers"])
            self.assertIn("bridge", t2["triggers"])
            self.assertEqual(ctrl.quiet_streak, 0)

            # Immediate re-poll hits cooldown
            t3 = ctrl.evaluate_tick(125.0, cfg=cfg, user_idle_s=5.0, bridge_state={"summary": "new"}, pil_rgb=img_a)
            self.assertFalse(t3["should_narrate"])
            self.assertEqual(t3["reason"], "cooldown")


if __name__ == "__main__":
    unittest.main()
