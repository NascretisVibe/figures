"""Clean-repo-safe tests for Scratch/TurboWarp bridge registration and tool declarations."""

from __future__ import annotations

import unittest

from companion.agent_tools import get_gemini_tool_declarations
from companion.bridge_setup import BRIDGE_GUIDES, _guide_key


class TestScratchBridgeSetup(unittest.TestCase):
    def test_scratch_and_turbowarp_share_bridge_guide(self):
        self.assertIn("scratch", BRIDGE_GUIDES)
        self.assertEqual(_guide_key("scratch"), "scratch")
        self.assertEqual(_guide_key("turbowarp"), "scratch")

    def test_tool_declarations_expose_sb3_and_cdp_actions(self):
        for aid in ("scratch", "turbowarp"):
            decls = get_gemini_tool_declarations(aid)
            bridge_decl = next((d for d in decls if d["name"] == "app_bridge_action"), None)
            self.assertIsNotNone(bridge_decl, msg=f"Missing app_bridge_action for {aid}")
            desc = bridge_decl["description"]
            for act in ("build_sb3", "cdp_status", "pick_library_sprite", "load_sb3_live"):
                self.assertIn(act, desc)


if __name__ == "__main__":
    unittest.main()
