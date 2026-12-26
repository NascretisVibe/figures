"""Clean-repo-safe tests for still (No Motion) engine, Launch App specs, and multi-folder Storage Room."""

from __future__ import annotations

from pathlib import Path
import stat
import tempfile
import unittest

from companion.bridge_setup import resolve_app_launch_spec
from companion.engine_settings import get_engine_settings_schema
from companion.mini_apps import BUILTIN_MINI_APPS, VALID_ACTION_KINDS
from companion.storage_room import get_extra_storage_dirs, list_all_storage_dirs
from shared.ai_lab.pngtuber import MOTION_STYLES, PngTuberStateMachine
from shared.ai_lab.sprite_engines import create_sprite_engine


class TestStillMotionAndLaunchers(unittest.TestCase):
    def test_still_engine_zero_motion(self):
        self.assertIn("still", MOTION_STYLES)
        eng = create_sprite_engine("still")
        self.assertEqual(eng.engine_id, "still")
        self.assertFalse(eng.uses_rig)
        self.assertFalse(eng.renders_procedural)

        schema = get_engine_settings_schema("motion", "still")
        self.assertEqual(schema["engine_id"], "still")

        sm = PngTuberStateMachine(float_amplitude=12.0)
        sm.set_motion_style("still")
        sm.set_mood("alert")
        sm.poke_impulse(fx=80.0, fy=-150.0)
        sm.tick(0.05)
        pose = sm.get_render_pose()
        self.assertEqual(pose["bounce_y"], 0.0)
        self.assertEqual(pose["shake_x"], 0.0)
        self.assertEqual(pose["tilt_rad"], 0.0)
        self.assertEqual(pose["scale_x"], 1.0)
        self.assertEqual(pose["scale_y"], 1.0)
        self.assertEqual(sm.hover_offset_y(), 0.0)

    def test_launch_specs_for_scratch_and_local_snap(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_home = base / "home"
            launcher = fake_home / ".local" / "bin" / "figures-scratch-launch"
            launcher.parent.mkdir(parents=True, exist_ok=True)
            launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR)

            sc_spec = resolve_app_launch_spec("scratch", home=fake_home)
            self.assertIsNotNone(sc_spec)
            self.assertEqual(sc_spec["kind"], "cmd")
            self.assertEqual(sc_spec["cmd"], [str(launcher)])

            snap_dir = base / "Snap-12.4.6"
            snap_dir.mkdir()
            snap_html = snap_dir / "snap.html"
            snap_html.write_text("<html></html>", encoding="utf-8")
            sn_spec = resolve_app_launch_spec("snap", config={"companion_storage_room_dir": str(base)})
            self.assertIsNotNone(sn_spec)
            self.assertEqual(sn_spec["kind"], "static_html")
            self.assertEqual(sn_spec["html_path"], str(snap_html))

    def test_mini_apps_include_launch_app_actions(self):
        self.assertIn("launch_app", VALID_ACTION_KINDS)
        for aid in ("scratch", "snap", "turbowarp", "godot", "lmms", "gimp", "krita", "inkscape", "audacity", "firefox"):
            man = BUILTIN_MINI_APPS[aid]
            kinds = {a["kind"] for a in man["quick_actions"]}
            self.assertIn("launch_app", kinds, msg=f"Missing launch_app action for {aid}")

    def test_extra_storage_dirs_deduplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            d1 = base / "one"
            d2 = base / "two"
            d1.mkdir()
            d2.mkdir()
            cfg = {
                "companion_storage_room_dir": str(d1),
                "companion_extra_storage_dirs": [str(d2), str(d2), str(base / "missing")],
            }
            extras = get_extra_storage_dirs(cfg)
            self.assertEqual(extras, [d2.resolve()])
            all_dirs = list_all_storage_dirs(cfg)
            self.assertEqual(all_dirs, [d1.resolve(), d2.resolve()])


if __name__ == "__main__":
    unittest.main()
