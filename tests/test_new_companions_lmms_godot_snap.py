"""Clean-repo-safe tests for LMMS, Godot 4, and Snap! profiles, roadmaps, watcher, and bridge gating."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED = REPO_ROOT / "shared"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

from companion.agent_tools import execute_agent_tool, get_gemini_tool_declarations  # noqa: E402
from companion.bridge_setup import inspect_bridge_setup, list_all_bridge_setups, set_bridge_access_level  # noqa: E402
from companion.practice import (  # noqa: E402
    CURRICULA,
    LMMS_TRACK,
    POST_GRAD_CURRICULA,
    SNAP_TRACK,
    get_practice_mode,
)
from companion.profiles import get_companion_category, get_profile, list_profile_ids  # noqa: E402
from companion.watcher import APP_LINK_PRIORITY, APP_PROCESS_PATTERNS  # noqa: E402


class TestNewCompanionsLmmsGodotSnap(unittest.TestCase):
    def test_profiles_categories_and_docs(self):
        pids = list_profile_ids()
        for aid in ("lmms", "godot", "snap"):
            self.assertIn(aid, pids)
            prof = get_profile(aid)
            self.assertGreaterEqual(len(prof["builtin_docs"]), 6)

        self.assertEqual(get_companion_category("lmms")[0], "creative")
        self.assertEqual(get_companion_category("godot")[0], "dev_code")
        self.assertEqual(get_companion_category("snap")[0], "dev_code")

    def test_practice_roadmaps_and_watcher(self):
        self.assertEqual(len(LMMS_TRACK), 8)
        self.assertEqual(len(SNAP_TRACK), 6)
        for aid in ("lmms", "godot", "snap"):
            self.assertEqual(get_practice_mode(aid), "craft")
            self.assertIn(aid, CURRICULA)
            self.assertIn(aid, POST_GRAD_CURRICULA)

        self.assertIn("lmms", APP_PROCESS_PATTERNS)
        self.assertIn("godot", APP_PROCESS_PATTERNS)
        self.assertIn("lmms", APP_LINK_PRIORITY)
        self.assertIn("godot", APP_LINK_PRIORITY)

    def test_bridge_setup_and_access_gating(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            rooms_dir = Path(tmp) / "rooms"
            fake_home.mkdir()
            all_ids = [x["app_id"] for x in list_all_bridge_setups(home=fake_home, rooms_dir=rooms_dir)]
            for aid in ("lmms", "godot", "snap"):
                self.assertIn(aid, all_ids)
                info = inspect_bridge_setup(aid, home=fake_home, rooms_dir=rooms_dir)
                self.assertTrue(info["has_bridge"])
                self.assertTrue(info["diagnostic"])
                decls = [d["name"] for d in get_gemini_tool_declarations(aid)]
                self.assertIn("app_bridge_action", decls)

                set_bridge_access_level(aid, "off", rooms_dir=rooms_dir)
                res = execute_agent_tool(
                    "app_bridge_action",
                    {"action": "inspect_project"},
                    app_id=aid,
                    rooms_dir=rooms_dir,
                )
                self.assertFalse(res["ok"])
                self.assertIn("Off", res["error"])

            set_bridge_access_level("lmms", "read_only", rooms_dir=rooms_dir)
            blocked = execute_agent_tool(
                "app_bridge_action",
                {"action": "set_bpm", "params": {"bpm": 120}},
                app_id="lmms",
                rooms_dir=rooms_dir,
            )
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["required_level"], "user_mode")


if __name__ == "__main__":
    unittest.main()
