"""Unit tests for Room 'Furnitures & Charms' and DDLC-style Mini-Agents."""

from pathlib import Path
import random
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.decor import (  # noqa: E402
    CHARM_CATALOG,
    FURNITURE_CATALOG,
    MINI_AGENT_CATALOG,
    RoomDecorStage,
    resolve_decor_asset_path,
    style_hint_for_app,
)
from companion.rooms import load_room_decor, save_room_decor  # noqa: E402


class TestRoomDecorAndMiniAgents(unittest.TestCase):
    def test_custom_png_override_priority_and_chibi_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            assets = root / "assets"
            rooms = root / "rooms"
            # Repo decor fallback
            global_charm = assets / "decor" / "charms" / "nano_banana.png"
            global_charm.parent.mkdir(parents=True)
            global_charm.write_bytes(b"global")

            self.assertEqual(
                resolve_decor_asset_path("charms", "nano_banana", app_id="gimp", assets_dir=assets, rooms_dir=rooms),
                global_charm,
            )
            # Room-specific override wins over global
            room_charm = rooms / "gimp" / "decor" / "charms" / "nano_banana.png"
            room_charm.parent.mkdir(parents=True)
            room_charm.write_bytes(b"room")
            self.assertEqual(
                resolve_decor_asset_path("charms", "nano_banana", app_id="gimp", assets_dir=assets, rooms_dir=rooms),
                room_charm,
            )
            # Missing furniture returns None (vector fallback)
            self.assertIsNone(
                resolve_decor_asset_path("furniture", "easel", app_id="gimp", assets_dir=assets, rooms_dir=rooms)
            )
            # Mini-agent resolves sprite packs in assets_dir (and real repo assets when present)
            syn_he = assets / "helium_agent" / "happy.png"
            syn_he.parent.mkdir(parents=True)
            syn_he.write_bytes(b"helium")
            self.assertEqual(
                resolve_decor_asset_path("mini_agents", "helium_agent", state="happy", assets_dir=assets, rooms_dir=rooms),
                syn_he,
            )
            if (REPO_ROOT / "assets" / "helium_agent").is_dir():
                he_idle = resolve_decor_asset_path("mini_agents", "helium_agent", state="happy")
                self.assertIsNotNone(he_idle)
                self.assertTrue(he_idle.is_file())

    def test_orbit_z_split_ddlc_hop_and_hook_events(self):
        stage = RoomDecorStage(app_id="antigravity_tan", rng=random.Random(42))
        self.assertFalse(stage.has_active_decor())

        stage.sync_from_decor(
            {
                "charms": ["nano_banana", "qbist_prism"],
                "furniture": ["easel", "coffee_mug"],
                "orbiting_helpers": ["helium_agent"],
                "auto_hook_agents": True,
            }
        )
        self.assertTrue(stage.has_active_decor())
        self.assertGreaterEqual(len(CHARM_CATALOG), 5)
        self.assertGreaterEqual(len(FURNITURE_CATALOG), 5)
        self.assertGreaterEqual(len(MINI_AGENT_CATALOG), 5)

        saw_behind = False
        saw_front = False
        saw_hop = False
        for _ in range(40):
            stage.step(0.08)
            plan = stage.compute_render_plan(160.0, 230.0, 200.0, 200.0)
            if plan["behind"]:
                saw_behind = True
            if plan["front"]:
                saw_front = True
            if any(ag["y"] < 225.0 for ag in plan["mini_agents"]):
                saw_hop = True
            for item in plan["behind"]:
                self.assertLess(item["z"], 0.0)
            for item in plan["front"]:
                self.assertGreaterEqual(item["z"], 0.0)
        self.assertTrue(saw_behind and saw_front)
        self.assertTrue(saw_hop)

        # Hook events spawn mini-agents & Nano Banana charm on image tools
        stage.trigger_hook_event(
            {"hookEventName": "PreInvocation", "modelName": "gemini-4-neon", "planMode": True}
        )
        self.assertEqual(stage.temp_agents["neon_agent"]["badge"], "Plan")

        stage.trigger_hook_event(
            {"hookEventName": "PostToolUse", "modelName": "gemini-4-helium", "toolName": "generate_image"}
        )
        self.assertIn("nano_banana", stage.temp_charms)
        self.assertEqual(stage.nano_banana_target_agent, "helium_agent")
        self.assertEqual(stage.temp_agents["helium_agent"]["badge"], "Art")
        plan_art = stage.compute_render_plan(160.0, 230.0, 200.0, 200.0)
        all_charms = plan_art["behind"] + plan_art["front"]
        nb_charms = [c for c in all_charms if c["id"] == "nano_banana"]
        self.assertEqual(nb_charms[0]["orbit_target"], "helium_agent")
        self.assertTrue(nb_charms[0]["is_chibi"])
        self.assertTrue(all("style_hint" in f for f in plan_art["furniture"]))

        stage.trigger_hook_event({"hookEventName": "Stop", "modelName": "gemini-4-helium"})
        self.assertEqual(stage.temp_agents["helium_agent"]["badge"], "Done!")
        self.assertEqual(stage.temp_agents["helium_agent"]["state"], "happy")

        # Expiration clears temporary entries while pinned items stay
        for _ in range(300):
            stage.step(0.1)
        self.assertEqual(stage.temp_charms, {})
        self.assertEqual(stage.temp_agents, {})
        self.assertIn("helium_agent", stage.pinned_agents)

    def test_room_decor_roundtrip_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            payload = {
                "charms": ["nano_banana"],
                "furniture": ["easel"],
                "orbiting_helpers": ["helium_agent", "neon_agent"],
                "auto_hook_agents": False,
            }
            save_room_decor("gimp", payload, rooms_dir=rdir)
            loaded = load_room_decor("gimp", rooms_dir=rdir)
            self.assertEqual(loaded["charms"], ["nano_banana"])
            self.assertEqual(loaded["furniture"], ["easel"])
            self.assertEqual(loaded["orbiting_helpers"], ["helium_agent", "neon_agent"])
            self.assertFalse(loaded["auto_hook_agents"])

            payload["stage_frame"] = "portal"
            payload["motion_style"] = "paper_doll"
            save_room_decor("gimp", payload, rooms_dir=rdir)
            loaded2 = load_room_decor("gimp", rooms_dir=rdir)
            self.assertEqual(loaded2["stage_frame"], "portal")
            self.assertEqual(loaded2["motion_style"], "paper_doll")

    def test_app_furniture_styles_camera_and_nano_banana_chibi_fallback(self):
        self.assertIn("photo_camera", [f["id"] for f in FURNITURE_CATALOG])
        self.assertEqual(style_hint_for_app("gimp"), "sticker_cutout")
        self.assertEqual(style_hint_for_app("krita"), "watercolor")
        self.assertEqual(style_hint_for_app("inkscape"), "vector")
        self.assertEqual(style_hint_for_app("audacity"), "retro_audio")
        self.assertEqual(style_hint_for_app("cachyos"), "cyber_neon")

        # nano_banana charm falls back to nano_banana_helper/idle.png chibi sprite
        with tempfile.TemporaryDirectory() as tmp:
            syn_assets = Path(tmp) / "assets"
            syn_nb = syn_assets / "nano_banana_helper" / "idle.png"
            syn_nb.parent.mkdir(parents=True)
            syn_nb.write_bytes(b"nb")
            syn_res = resolve_decor_asset_path(
                "charms",
                "nano_banana",
                app_id="gimp",
                assets_dir=syn_assets,
                rooms_dir=Path(tmp) / "rooms",
            )
            self.assertEqual(syn_res, syn_nb)
        if (REPO_ROOT / "assets" / "nano_banana_helper").is_dir():
            nb_path = resolve_decor_asset_path("charms", "nano_banana", app_id="gimp")
            self.assertIsNotNone(nb_path)
            self.assertIn("nano_banana_helper", str(nb_path))


if __name__ == "__main__":
    unittest.main()
