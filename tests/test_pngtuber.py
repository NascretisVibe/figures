"""Unit tests for the reusable PNGTuber state machine and Wilber sprite pack."""

import json
from pathlib import Path
import random
import sys
import tempfile
import unittest

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SHARED_DIR = REPO_ROOT / "shared"
if str(SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_DIR))

from ai_lab.pngtuber import (  # noqa: E402
    ALL_SPRITE_STATES,
    MOTION_STYLES,
    STAGE_FRAMES,
    PngTuberStateMachine,
    generate_starter_wilber_pack,
    load_character_pack,
)


class TestPngTuberEngine(unittest.TestCase):
    def test_generate_and_load_starter_wilber_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            pack_dir = Path(tmp) / "wilber"
            manifest_path = generate_starter_wilber_pack(pack_dir)
            self.assertTrue(manifest_path.exists())
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["name"], "Wilber")

            pack = load_character_pack(pack_dir, auto_create_starter=False)
            self.assertEqual(pack["name"], "Wilber")
            for state_name in ALL_SPRITE_STATES:
                img_path = pack["states"][state_name]
                self.assertTrue(img_path.exists(), f"Missing {state_name}.png")
                with Image.open(img_path) as im:
                    self.assertEqual(im.size, (256, 256))
                    self.assertEqual(im.mode, "RGBA")
                    # Corners should be transparent
                    self.assertEqual(im.getpixel((0, 0))[3], 0)

    def test_state_machine_blink_and_mood(self):
        sm = PngTuberStateMachine(
            blink_min_s=1.0,
            blink_max_s=1.0,
            blink_duration_s=0.15,
            rng=random.Random(42),
        )
        self.assertEqual(sm.current_frame_key(), "idle")

        # Tick past blink interval
        for _ in range(11):
            sm.tick(0.1)
        self.assertTrue(sm.is_blinking)
        self.assertEqual(sm.current_frame_key(), "blink")

        # Tick past blink duration
        sm.tick(0.2)
        self.assertFalse(sm.is_blinking)
        self.assertEqual(sm.current_frame_key(), "idle")

        # Mood switch + fallback for unknown mood
        sm.set_mood("thinking")
        self.assertEqual(sm.current_frame_key(), "thinking")
        self.assertLess(sm.bounce_vel, 0.0)
        sm.set_mood("nonexistent_mood")
        self.assertEqual(sm.current_frame_key(), "idle")

    def test_state_machine_speaking_mouth_flap_and_bounce(self):
        sm = PngTuberStateMachine(talk_cycle_ms=100, rng=random.Random(7))
        sm.say("Hello GIMP!", duration_s=0.5)
        self.assertTrue(sm.speaking)
        self.assertEqual(sm.current_frame_key(), "talk")

        seen_frames = {sm.current_frame_key()}
        for _ in range(6):
            sm.tick(0.06)
            seen_frames.add(sm.current_frame_key())

        self.assertIn("talk", seen_frames)
        self.assertIn("idle", seen_frames)
        self.assertNotEqual(round(sm.bounce_y, 3), 0.0)

        # Finish remaining speech duration
        for _ in range(5):
            sm.tick(0.1)
        self.assertFalse(sm.speaking)
        self.assertEqual(sm.current_frame_key(), "idle")

    def test_particles_shake_tilt_and_auto_sleepy_wake(self):
        sm = PngTuberStateMachine(sleepy_after_s=1.0, rng=random.Random(11))
        sm.set_mood("happy")
        self.assertGreater(len(sm.particles), 0)
        sm.set_mood("alert")
        self.assertNotEqual(sm.shake_vel, 0.0)

        sm.set_mood("idle")
        for _ in range(12):
            sm.tick(0.1)
        self.assertEqual(sm.mood, "sleepy")
        self.assertTrue(sm.auto_sleepy)

        sm.touch()
        self.assertEqual(sm.mood, "idle")
        self.assertFalse(sm.auto_sleepy)
        sm.set_mood("thinking")
        sm.tick(0.05)
        self.assertNotEqual(sm.tilt_rad, 0.0)

    def test_hybrid_pose_shifted_moods_no_strobe_and_mood_talk_override(self):
        sm = PngTuberStateMachine(
            talk_cycle_ms=100,
            blink_min_s=0.2,
            blink_max_s=0.2,
            blink_duration_s=0.1,
            pose_shifted_moods=["thinking", "happy"],
            available_states=["idle", "blink", "talk", "thinking", "happy"],
            rng=random.Random(3),
        )
        sm.set_mood("happy")
        sm.say("Nice cutout!", duration_s=0.5)
        self.assertEqual(sm.current_frame_key(), "happy")

        frames = {sm.current_frame_key()}
        # Tick to closed mouth phase, clear spring, then cross next open-mouth impulse at 50fps dt
        sm.tick(0.11)
        self.assertFalse(sm.talk_mouth_open)
        sm.bounce_y = 0.0
        sm.bounce_vel = 0.0
        sm.talk_phase_s = 0.09
        sm.tick(0.02)
        self.assertTrue(sm.talk_mouth_open)
        self.assertLess(sm.bounce_vel, 0.0)
        for _ in range(4):
            sm.tick(0.05)
            frames.add(sm.current_frame_key())
        # Must never strobe back to idle's talk.png
        self.assertEqual(frames, {"happy"})

        # Blinking in a pose-shifted thinking mood stays on thinking
        sm2 = PngTuberStateMachine(
            blink_min_s=0.1,
            blink_max_s=0.1,
            blink_duration_s=0.2,
            pose_shifted_moods=["thinking"],
            rng=random.Random(4),
        )
        sm2.set_mood("thinking")
        sm2.tick(0.15)
        self.assertTrue(sm2.is_blinking)
        self.assertEqual(sm2.current_frame_key(), "thinking")

        # Optional happy_talk frame overrides happy during speech open phase
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "hybrid_pack"
            pdir.mkdir()
            for st in ("idle", "happy", "happy_talk"):
                Image.new("RGBA", (32, 32), (10, 20, 30, 255)).save(pdir / f"{st}.png")
            (pdir / "character.json").write_text(
                json.dumps(
                    {
                        "name": "Custom",
                        "pose_shifted_moods": ["happy"],
                        "states": {
                            "idle": "idle.png",
                            "happy": "happy.png",
                            "happy_talk": "happy_talk.png",
                        },
                    }
                ),
                encoding="utf-8",
            )
            pack = load_character_pack(pdir, auto_create_starter=False)
            self.assertEqual(pack["pose_shifted_moods"], ["happy"])
            self.assertEqual(set(pack["available_states"]), {"happy", "happy_talk", "idle"})
            sm3 = PngTuberStateMachine(rng=random.Random(5))
            sm3.apply_pack(pack)
            sm3.set_mood("happy")
            sm3.say("Yay!", duration_s=0.3)
            self.assertEqual(sm3.current_frame_key(), "happy_talk")

    def test_thinking_effort_and_elapsed_ramp(self):
        sm = PngTuberStateMachine(rng=random.Random(9))
        self.assertEqual(sm.thinking_intensity(), 0.0)

        self.assertEqual(sm.set_thinking_effort("low"), 0.25)
        self.assertAlmostEqual(sm.set_thinking_effort("high"), 0.85)
        # Outside thinking mood, intensity remains 0
        self.assertEqual(sm.thinking_intensity(), 0.0)

        sm.set_thinking_effort(0.0)
        sm.set_mood("thinking")
        self.assertEqual(sm.thinking_elapsed_s, 0.0)
        for _ in range(24):
            sm.tick(0.25)
        self.assertAlmostEqual(sm.thinking_elapsed_s, 6.0, places=3)
        self.assertAlmostEqual(sm.thinking_intensity(), 0.5, places=3)

        # Explicit high effort overrides low elapsed time
        sm.set_thinking_effort("xhigh")
        self.assertEqual(sm.thinking_intensity(), 1.0)

        # Leaving thinking resets elapsed timer
        sm.set_mood("idle")
        self.assertEqual(sm.thinking_elapsed_s, 0.0)
        self.assertEqual(sm.thinking_intensity(), 0.0)

    def test_stage_frames_paper_doll_motion_and_rich_particles(self):
        self.assertEqual(set(STAGE_FRAMES.keys()), {"none", "desk", "line", "portal"})
        self.assertEqual(
            set(MOTION_STYLES.keys()),
            {
                "smooth",
                "paper_doll",
                "mechanical",
                "wasu_puppet",
                "wasu_physics",
                "souptoys_physics",
                "puppet_25d",
                "pose_puppet",
                "oscilloscope_crt",
                "mesh_3d",
                "still",
                "flipbook_cel",
                "comic_squash",
                "verlet_ribbon",
            },
        )

        sm = PngTuberStateMachine(rng=random.Random(12))
        self.assertEqual(sm.get_render_pose()["head_shear"], 0.0)
        self.assertEqual(sm.set_motion_style("paper_doll"), "paper_doll")
        sm.set_mood("alert")
        kinds_alert = {p["kind"] for p in sm.particles}
        self.assertIn("bonk_star", kinds_alert)
        self.assertIn("dust_puff", kinds_alert)

        sm.set_mood("happy")
        kinds_happy = {p["kind"] for p in sm.particles}
        self.assertIn("heart", kinds_happy)

        sm.say("Hi!", duration_s=0.4)
        kinds_say = {p["kind"] for p in sm.particles}
        self.assertIn("pixel_note", kinds_say)

        sm.tick(0.03)
        p1 = sm.get_render_pose()
        sm.tick(0.03)
        p2 = sm.get_render_pose()
        # Stepped 9 Hz paper-doll holds same step_tick across small sub-frame ticks
        self.assertEqual(p1["step_tick"], p2["step_tick"])
        # Advance past step boundary
        sm.tick(0.15)
        p3 = sm.get_render_pose()
        self.assertGreater(p3["step_tick"], p1["step_tick"])

    def test_multipart_paper_doll_slicer_loader_and_mechanical_rig(self):
        from ai_lab.pngtuber import (
            compute_rig_transforms,
            load_paper_doll_rig,
            slice_sprite_into_paper_doll,
        )

        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "wilber_rig"
            generate_starter_wilber_pack(pdir, size=192)
            sliced = slice_sprite_into_paper_doll(pdir, joint_pin="brass_brad")
            self.assertTrue(sliced["rig_path"].is_file())
            self.assertTrue((pdir / "rig_parts" / "torso.png").is_file())
            self.assertTrue((pdir / "rig_parts" / "head_idle.png").is_file())
            self.assertIn("talk", sliced["states_sliced"])

            rig = load_paper_doll_rig(pdir)
            self.assertIsNotNone(rig)
            self.assertEqual(len(rig["parts"]), 2)

            # Verify load_character_pack automatically attaches rig
            pack = load_character_pack(pdir, auto_create_starter=False)
            self.assertIsNotNone(pack.get("rig"))

            # Verify path traversal inside rig.json is rejected safely
            bad_dir = Path(tmp) / "bad_rig"
            bad_dir.mkdir()
            (bad_dir / "rig.json").write_text(
                json.dumps(
                    {
                        "name": "Evil",
                        "parts": [
                            {"id": "x", "file": "../../etc/passwd", "pivot": [0.5, 0.5], "attach": [0.5, 0.5]},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            self.assertIsNone(load_paper_doll_rig(bad_dir))

            sm = PngTuberStateMachine(rng=random.Random(7))
            sm.set_motion_style("paper_doll")
            tr_pd = compute_rig_transforms(rig, sm, elapsed_s=0.4, mechanical=False, target_w=200, target_h=200, anchor_x=100, anchor_y=190)
            self.assertEqual([t["id"] for t in tr_pd], ["torso", "head"])
            self.assertEqual(tr_pd[1]["joint_pin"], "brass_brad")

            # Mechanical mode switches neck hinge to clockwork gear and applies escapement timing
            sm.set_motion_style("mechanical")
            sm.say("Tick tock!", duration_s=1.0)
            sm.talk_mouth_open = True
            tr_mech = compute_rig_transforms(rig, sm, elapsed_s=0.4, mechanical=True, target_w=200, target_h=200, anchor_x=100, anchor_y=190)
            self.assertEqual(tr_mech[1]["joint_pin"], "clockwork_gear")
            self.assertNotEqual(tr_mech[1]["angle_rad"], tr_pd[1]["angle_rad"])


if __name__ == "__main__":
    unittest.main()
