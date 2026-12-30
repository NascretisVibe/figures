"""Clean-core tests for Speech Volume playback scaling, grounded furniture/stage anchor, and in-stage roaming."""

from __future__ import annotations

from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.audio import SoundEngine  # noqa: E402
from companion.decor import RoomDecorStage  # noqa: E402
from companion.roaming import MascotRoamer  # noqa: E402


class TestVoiceVolumeAndGrounding(unittest.TestCase):
    def test_sound_engine_volume_flags_and_mute(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "t.wav"
            wav.write_bytes(b"RIFF" + b"\x00" * 64)
            mp3 = Path(tmp) / "t.mp3"
            mp3.write_bytes(b"ID3" + b"\x00" * 64)

            se = SoundEngine(rooms_dir=Path(tmp) / "rooms")
            self.assertEqual(se.set_volume(2.5), 1.5)
            self.assertEqual(se.set_volume(-1.0), 0.0)

            with patch("companion.audio.subprocess.Popen") as popen:
                self.assertTrue(se._spawn_file(wav))
                popen.assert_not_called()

                se.set_volume(0.5)
                se._player = "/usr/bin/pw-play"
                se._spawn_file(wav)
                cmd_pw = popen.call_args_list[-1].args[0]
                self.assertIn("--volume", cmd_pw)
                self.assertIn("0.500", cmd_pw)

                se._player = "/usr/bin/paplay"
                se._spawn_file(wav)
                cmd_pa = popen.call_args_list[-1].args[0]
                self.assertIn("--volume=32768", cmd_pa)

                with patch("companion.audio.shutil.which", side_effect=lambda n: "/usr/bin/mpv" if n == "mpv" else None):
                    se._spawn_file(mp3)
                    cmd_mpv = popen.call_args_list[-1].args[0]
                    self.assertIn("--volume=50", cmd_mpv)

    def test_grounded_furniture_ignores_mascot_hover(self):
        stage = RoomDecorStage(app_id="lmms")
        stage.pinned_furniture = ["synth_deck"]
        stage.pinned_charms = ["audio_note"]
        p1 = stage.compute_render_plan(160.0, 200.0, 180.0, 180.0, stage_anchor=(160.0, 220.0))
        p2 = stage.compute_render_plan(160.0, 172.0, 180.0, 180.0, stage_anchor=(160.0, 220.0))
        # Grounded furniture stays locked to stage_anchor y=220 - 4 = 216
        self.assertEqual(p1["furniture"][0]["y"], 216.0)
        self.assertEqual(p2["furniture"][0]["y"], 216.0)
        # Orbiting charm still follows mascot hover
        all_c1 = p1["behind"] + p1["front"]
        all_c2 = p2["behind"] + p2["front"]
        self.assertAlmostEqual(all_c1[0]["y"] - all_c2[0]["y"], 28.0, delta=0.5)

    def test_roamer_reports_direction_and_moving_in_stage_bounds(self):
        roamer = MascotRoamer(enabled=True, fairy_mode=False, margin=0, rng=random.Random(3))
        roamer.sync_position(0.0, 0.0, pause_s=0.0)
        roamer.wait_timer = 0.0
        moved = False
        for _ in range(15):
            pos = roamer.tick(0.1, (-140, 0, 280, 1), (0, 0), paused=False)
            if pos is not None and roamer.is_moving:
                moved = True
                self.assertNotEqual(roamer.last_dx, 0.0)
                self.assertTrue(-140.0 <= roamer.x <= 140.0)
                break
        self.assertTrue(moved)


if __name__ == "__main__":
    unittest.main()
