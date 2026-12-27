"""Clean-repo safe core registration tests for LibTAS (TAS-chan) and Blender (Suzanne)."""

import unittest

from companion.bridge_setup import resolve_app_launch_spec
from companion.mini_apps import load_mini_app_manifest
from companion.practice import CURRICULA, TRACK_LABELS
from companion.profiles import get_companion_category, get_profile, list_profile_ids
from companion.rooms import default_decor_for
from companion.watcher import APP_PROCESS_PATTERNS


class TestNewCompanionsCore(unittest.TestCase):
    def test_libtas_and_blender_registered(self):
        ids = list_profile_ids(include_external=False)
        self.assertIn("libtas", ids)
        self.assertIn("blender", ids)
        self.assertIn("kdenlive", ids)
        # Preserve base_only invariant
        self.assertEqual(list_profile_ids(include_external=False, base_only=True), ["pepako_puppet"])
        self.assertEqual(get_companion_category("antigravity_opus")[0], "models")

        tas = get_profile("libtas")
        self.assertEqual(tas["mascot_name"], "TAS-chan")
        self.assertEqual(get_companion_category("libtas")[0], "dev_code")

        bl = get_profile("blender")
        self.assertEqual(bl["mascot_name"], "Suzanne")
        self.assertEqual(get_companion_category("blender")[0], "creative")

        kd = get_profile("kdenlive")
        self.assertEqual(kd["mascot_name"], "Clap-tan")
        self.assertEqual(get_companion_category("kdenlive")[0], "creative")

        self.assertEqual(default_decor_for("libtas")["voice_mode"], "bytebeat")
        self.assertEqual(default_decor_for("libtas")["room_wallpaper"], "pixel_arcade")
        self.assertEqual(default_decor_for("blender")["room_wallpaper"], "cyber_terminal")
        self.assertEqual(default_decor_for("kdenlive")["room_wallpaper"], "studio_loft")

    def test_tracks_quick_actions_watcher_and_launch_specs(self):
        track_ids = {t[0] for t in TRACK_LABELS}
        self.assertIn("libtas", track_ids)
        self.assertIn("blender", track_ids)
        self.assertGreaterEqual(len(CURRICULA["libtas"]), 6)
        self.assertGreaterEqual(len(CURRICULA["blender"]), 6)
        self.assertGreaterEqual(len(CURRICULA["kdenlive"]), 6)

        tas_app = load_mini_app_manifest("libtas")
        bl_app = load_mini_app_manifest("blender")
        kd_app = load_mini_app_manifest("kdenlive")
        self.assertIsNotNone(tas_app)
        self.assertIsNotNone(bl_app)
        self.assertIsNotNone(kd_app)
        self.assertIn("launch_app", [a["kind"] for a in kd_app["quick_actions"]])
        self.assertIn("kdenlive", APP_PROCESS_PATTERNS)
        self.assertIn("launch_app", [a["kind"] for a in tas_app["quick_actions"]])
        self.assertIn("launch_app", [a["kind"] for a in bl_app["quick_actions"]])

        self.assertIn("libtas", APP_PROCESS_PATTERNS)
        self.assertIn("blender", APP_PROCESS_PATTERNS)

        # Call safely (may return None on CI machines without binaries)
        _ = resolve_app_launch_spec("libtas")
        _ = resolve_app_launch_spec("blender")


if __name__ == "__main__":
    unittest.main()
