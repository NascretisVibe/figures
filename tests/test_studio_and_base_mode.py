"""Tests for Companion Studio, Kami companion_studio tool, placeholder hats, spriteless mode, base sandbox, and Maker track."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED = REPO_ROOT / "shared"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

from ai_lab.pngtuber import ACCESSORY_CATALOG, DISPLAY_MODES  # noqa: E402
from companion.agent_tools import execute_agent_tool, get_gemini_tool_declarations  # noqa: E402
from companion.orchestrator import validate_kami_actions  # noqa: E402
from companion.practice import CURRICULA, FIGURES_MAKER_TRACK, TRACK_LABELS  # noqa: E402
from companion.profiles import list_profile_ids  # noqa: E402
from companion.rooms import default_decor_for  # noqa: E402
from companion.studio import (  # noqa: E402
    create_handcrafted_companion,
    list_managed_companions,
    load_companion_file,
    save_companion_file,
    set_companion_enabled,
    validate_companion,
)


class TestStudioAndBaseMode(unittest.TestCase):
    def test_placeholder_accessories_and_decor_defaults(self):
        self.assertIn("auto", DISPLAY_MODES)
        self.assertIn("placeholder", DISPLAY_MODES)
        self.assertIn("spriteless", DISPLAY_MODES)
        for acc in ("", "headphones", "hardhat", "wizard_hat", "visor", "palette_beret", "stopwatch", "clapperboard", "code_glasses", "fox_mask"):
            self.assertIn(acc, ACCESSORY_CATALOG)
        decor = default_decor_for("pepako_puppet")
        self.assertEqual(decor["display_mode"], "auto")
        self.assertEqual(decor["accessory_id"], "")

    def test_studio_crud_validation_and_custom_engine(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packs = root / "packs"
            rooms = root / "rooms"
            packs.mkdir()
            rooms.mkdir()

            # Base-only lists strictly Kami before adding external packs
            self.assertEqual(list_profile_ids(packs_dir=packs, base_only=True), ["pepako_puppet"])

            # Cannot overwrite core Kami
            refused = create_handcrafted_companion("pepako_puppet", "Nope", packs_dir=packs, rooms_dir=rooms)
            self.assertFalse(refused["ok"])

            # Hand-craft companion with custom sprite_engine.py, mini_app.json, interactions.json
            res = create_handcrafted_companion(
                app_id="godot_test",
                mascot_name="Gearhead",
                display_name="Godot 4",
                process_patterns=("godot", "godot4"),
                display_mode="placeholder",
                accessory_id="hardhat",
                include_custom_engine=True,
                include_mini_app=True,
                include_interactions=True,
                packs_dir=packs,
                rooms_dir=rooms,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(list_profile_ids(packs_dir=packs, base_only=True), ["pepako_puppet", "godot_test"])

            # Validate JSON + custom sprite_engine.py instantiation
            vr = validate_companion("godot_test", packs_dir=packs, rooms_dir=rooms)
            self.assertTrue(vr["ok"], vr)
            self.assertTrue(vr["checks"]["sprite_engine.py"].startswith("ok (godot_test_custom)"))

            # Read/write editable files with validation and traversal rejection
            loaded = load_companion_file("godot_test", "mini_app.json", packs_dir=packs, rooms_dir=rooms)
            self.assertTrue(loaded["exists"])
            bad_json = save_companion_file("godot_test", "mini_app.json", "{broken", packs_dir=packs, rooms_dir=rooms)
            self.assertFalse(bad_json["ok"])
            bad_py = save_companion_file("godot_test", "sprite_engine.py", "def oops(:\n", packs_dir=packs, rooms_dir=rooms)
            self.assertFalse(bad_py["ok"])
            with self.assertRaises(ValueError):
                load_companion_file("godot_test", "../config.json", packs_dir=packs, rooms_dir=rooms)

            ok_save = save_companion_file(
                "godot_test",
                "mini_app.json",
                json.dumps({"title": "Updated Godot Bar", "quick_actions": []}),
                packs_dir=packs,
                rooms_dir=rooms,
            )
            self.assertTrue(ok_save["ok"])

            # Manager listing and enable/disable guard
            cfg = {"disabled_companions": []}
            self.assertFalse(set_companion_enabled("pepako_puppet", False, cfg=cfg)["ok"])
            self.assertTrue(set_companion_enabled("godot_test", False, cfg=cfg)["ok"])
            items = list_managed_companions(
                packs_dir=packs,
                rooms_dir=rooms,
                base_only=True,
                disabled_ids=cfg["disabled_companions"],
            )
            by_id = {i["app_id"]: i for i in items}
            self.assertTrue(by_id["pepako_puppet"]["enabled"])
            self.assertFalse(by_id["godot_test"]["enabled"])
            self.assertTrue(by_id["godot_test"]["has_custom_engine"])

    def test_kami_companion_studio_tool_and_dialog_action(self):
        decls = get_gemini_tool_declarations("pepako_puppet")
        names = {d["name"] for d in decls}
        self.assertIn("companion_studio", names)

        acts = validate_kami_actions([{"type": "open_dialog", "dialog": "companion_studio"}])
        self.assertEqual(acts, [{"type": "open_dialog", "dialog": "companion_studio"}])

        with tempfile.TemporaryDirectory() as tmp:
            rooms = Path(tmp) / "rooms"
            # Blocked in cachyos read-only mode
            denied = execute_agent_tool("companion_studio", {"action": "list"}, app_id="cachyos", rooms_dir=rooms)
            self.assertFalse(denied["ok"])
            # Allowed for Kami
            listed = execute_agent_tool("companion_studio", {"action": "list"}, app_id="pepako_puppet", rooms_dir=rooms)
            self.assertTrue(listed["ok"])
            self.assertIn("companions", listed)

            styled = execute_agent_tool(
                "companion_studio",
                {"action": "set_appearance", "app_id": "pepako_puppet", "display_mode": "placeholder", "accessory_id": "visor"},
                app_id="pepako_puppet",
                rooms_dir=rooms,
            )
            self.assertTrue(styled["ok"])
            self.assertEqual(styled["display_mode"], "placeholder")
            self.assertEqual(styled["accessory_id"], "visor")

    def test_figures_maker_practice_track_and_base_script_check(self):
        track_ids = [tid for tid, _ in TRACK_LABELS]
        self.assertIn("pepako_puppet", track_ids)
        self.assertIs(CURRICULA["pepako_puppet"], FIGURES_MAKER_TRACK)
        self.assertEqual(len(FIGURES_MAKER_TRACK), 8)

        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "figures_base.py"), "--check"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertIn("OK:", proc.stdout)


if __name__ == "__main__":
    unittest.main()
