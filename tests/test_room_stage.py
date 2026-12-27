"""Tests for the modular Interactive 2D Room Stage plugin, decor catalog, and persistence."""

from pathlib import Path
import random
import tempfile
import unittest

from companion.decor import (
    FURNITURE_CATALOG,
    WALLPAPER_CATALOG,
    default_wallpaper_for_app,
    get_unlocked_room_items,
    resolve_prop_for_tool,
    resolve_wallpaper_path,
)
from companion.room_stage import (
    InteractiveRoomStage,
    circadian_phase_for_hour,
    pick_visit_candidate,
)
from companion.rooms import default_decor_for, load_room_decor, save_room_decor


class TestRoomStage(unittest.TestCase):
    def test_catalog_and_tool_prop_bindings(self):
        furn_ids = {f["id"] for f in FURNITURE_CATALOG}
        self.assertGreaterEqual(len(furn_ids), 28)
        for req in ("mini_browser", "easel", "jd_tray", "tas_stopwatch", "blender_monkey", "godot_gear", "scratch_blocks", "godette_plush"):
            self.assertIn(req, furn_ids)
        self.assertEqual(resolve_prop_for_tool("firefox_kit_tool", "firefox"), "mini_browser")
        self.assertEqual(resolve_prop_for_tool("jdownloader_queue_links", "firefox"), "jd_tray")
        self.assertEqual(resolve_prop_for_tool("libtas_bridge", "libtas"), "tas_stopwatch")
        self.assertEqual(resolve_prop_for_tool("blender_bridge", "blender"), "blender_monkey")
        self.assertEqual(resolve_prop_for_tool("godot_bridge", "godot"), "godot_gear")
        self.assertEqual(resolve_prop_for_tool("scratch_bridge", "scratch"), "scratch_blocks")
        self.assertEqual(resolve_prop_for_tool("companion_studio", "pepako_puppet"), "cutting_mat")

    def test_wallpapers_and_circadian_phases(self):
        wp_ids = {w["id"] for w in WALLPAPER_CATALOG}
        self.assertTrue({"auto", "none", "studio_loft", "cyber_terminal", "cozy_cafe", "pixel_arcade"}.issubset(wp_ids))
        self.assertEqual(default_wallpaper_for_app("gimp"), "studio_loft")
        self.assertEqual(default_wallpaper_for_app("cachyos"), "cyber_terminal")
        self.assertEqual(default_wallpaper_for_app("firefox"), "cozy_cafe")
        self.assertEqual(default_wallpaper_for_app("libtas"), "pixel_arcade")
        self.assertEqual(circadian_phase_for_hour(12)["phase"], "day")
        self.assertEqual(circadian_phase_for_hour(23)["phase"], "night")
        self.assertGreater(circadian_phase_for_hour(23)["lamp_glow"], 0.5)

    def test_four_layer_plan_and_procedural_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            empty_assets = Path(td) / "assets"
            empty_rooms = Path(td) / "rooms"
            stage = InteractiveRoomStage(app_id="gimp", assets_dir=empty_assets, rooms_dir=empty_rooms, rng=random.Random(1))
            stage.enabled = True
            stage.back_decor_ids = ["desk_plant", "desk_lamp", "rank_trophy"]
            stage.bond_xp = 0  # rank_trophy requires 50 XP
            stage.notify_tool_start("easel_draw", "gimp")
            stage.invite_guest("krita", bubble_text="Hi Wilber!", duration_s=30.0)
            plan = stage.compute_room_plan(380, 300, 190, 286, 190, 200, hour=22)
            self.assertTrue(plan["enabled"])
            self.assertIsNone(plan["backdrop"]["wallpaper_path"])  # fallback palette intact
            self.assertEqual(plan["backdrop"]["circadian"]["phase"], "night")
            back_ids = [b["id"] for b in plan["back_furniture"]]
            self.assertIn("desk_plant", back_ids)
            self.assertIn("desk_lamp", back_ids)
            self.assertNotIn("rank_trophy", back_ids)
            self.assertIsNotNone(plan["guest"])
            self.assertEqual(plan["guest"]["guest_app_id"], "krita")
            self.assertEqual(plan["fore_props"][0]["id"], "easel")
            self.assertTrue(plan["fore_props"][0]["active_tool"])

            self.assertIsNone(resolve_wallpaper_path("none", "gimp", assets_dir=empty_assets, rooms_dir=empty_rooms))

    def test_souptoys_drag_toss_gravity_and_bounce(self):
        stage = InteractiveRoomStage(app_id="firefox", rng=random.Random(2))
        stage.enabled = True
        stage.set_geometry(360, 290, 180, 278, 180, 190)
        stage.pinned_fore_prop_ids = ["mini_browser"]
        body = stage._ensure_prop_body("mini_browser", temporary=False)
        body["x"], body["y"] = 180.0, 250.0
        self.assertTrue(stage.on_pointer_press(180.0, 226.0))
        self.assertTrue(stage.on_pointer_motion(300.0, 120.0))
        self.assertIsNotNone(stage.gaze_target_norm)
        self.assertGreater(stage.gaze_target_norm[0], 0.2)
        self.assertTrue(stage.on_pointer_release(300.0, 120.0))
        self.assertIsNone(stage.dragging_prop_id)
        for _ in range(80):
            stage.step(0.03)
        self.assertLessEqual(body["y"], 280.5)
        self.assertGreaterEqual(body["x"], 10.0)
        self.assertLessEqual(body["x"], 350.0)

    def test_keepaway_complaint_and_opt_in_playful_interrupt(self):
        complaints = []
        interrupts = []
        stage = InteractiveRoomStage(
            app_id="firefox",
            rng=random.Random(3),
            on_keepaway_complaint=lambda pid, line: complaints.append((pid, line)),
            on_playful_interrupt=lambda pid, tn, line: interrupts.append((pid, tn, line)),
        )
        stage.enabled = True
        stage.playful_interrupt = False  # OFF by default
        stage.set_geometry(420, 300, 180, 286, 180, 200)
        pid = stage.notify_tool_start("firefox_kit_tool", "firefox", duration_s=30.0)
        self.assertEqual(pid, "mini_browser")
        body = stage.props[pid]
        stage.on_pointer_press(body["x"], body["y"] - body["size"] * 0.5)
        stage.on_pointer_motion(390.0, 140.0)
        for _ in range(30):
            stage.step(0.1)
        self.assertEqual(len(complaints), 1)
        self.assertEqual(len(interrupts), 0)  # must NOT interrupt when toggle is OFF

        # Now opt in to Playful Interrupt
        stage.playful_interrupt = True
        stage.step(0.1)
        self.assertEqual(len(interrupts), 1)
        self.assertEqual(interrupts[0][0], "mini_browser")

    def test_bond_xp_unlocks_guest_visits_and_persistence(self):
        stage = InteractiveRoomStage(app_id="scratch", rng=random.Random(4))
        self.assertEqual(get_unlocked_room_items(0)["wallpapers"].count("pixel_arcade"), 0)
        prog = stage.award_bond_xp(50, reason="practice")
        self.assertIn("rank_trophy", prog["unlocked_furniture"])
        self.assertIn("pixel_arcade", prog["unlocked_wallpapers"])
        self.assertGreaterEqual(prog["level"], 3)

        cand = pick_visit_candidate("scratch", rng=random.Random(4))
        self.assertIn(cand, ("snap", "turbowarp"))
        stage.invite_guest(cand, duration_s=10.0)
        self.assertIsNotNone(stage.guest)
        stage.dismiss_guest()
        self.assertIsNone(stage.guest)

        with tempfile.TemporaryDirectory() as td:
            rdir = Path(td)
            d = default_decor_for("scratch")
            self.assertFalse(d["room_mode_enabled"])
            self.assertFalse(d["room_playful_interrupt"])
            d.update(stage.export_to_decor())
            d["room_mode_enabled"] = True
            save_room_decor("scratch", d, rooms_dir=rdir)
            loaded = load_room_decor("scratch", rooms_dir=rdir)
            self.assertTrue(loaded["room_mode_enabled"])
            self.assertEqual(loaded["room_bond_xp"], 50)

    def test_room_v2_click_bonk_shift_drag_and_guest_banter(self):
        activated = []
        bonks = []
        guest_clicks = []
        stage = InteractiveRoomStage(
            app_id="gimp",
            rng=random.Random(7),
            on_prop_activated=lambda pid: activated.append(pid),
            on_prop_bonk=lambda tgt, pid, line: bonks.append((tgt, pid, line)),
            on_guest_clicked=lambda gid, line: guest_clicks.append((gid, line)),
        )
        stage.enabled = True
        stage.back_decor_ids = ["desk_plant", "desk_lamp", "pinboard_mem"]
        stage.set_system_load(0.9)
        stage.set_geometry(380, 300, 190, 286, 190, 200)
        plan0 = stage.compute_room_plan(380, 300, 190, 286, 190, 200)
        self.assertAlmostEqual(plan0["backdrop"]["system_load"], 0.9)

        # Quick tap (< 6 px drag) activates prop
        stage.pinned_fore_prop_ids = ["mini_boombox"]
        body = stage._ensure_prop_body("mini_boombox", temporary=False)
        body["x"], body["y"] = 100.0, 260.0
        self.assertTrue(stage.on_pointer_press(100.0, 236.0))
        self.assertTrue(stage.on_pointer_release(101.0, 236.0))
        self.assertEqual(activated, ["mini_boombox"])

        # Shift-drag repositions back-wall decor and persists in export_to_decor
        b0 = plan0["back_furniture"][0]
        self.assertTrue(stage.on_pointer_press(b0["x"], b0["y"] - b0["size"] * 0.42, shift_held=True))
        self.assertTrue(stage.on_pointer_motion(310.0, 120.0))
        self.assertTrue(stage.on_pointer_release(310.0, 120.0))
        self.assertIn(b0["id"], stage.export_to_decor()["room_back_positions"])

        # Toss collision bonks host
        body["x"], body["y"], body["vx"], body["vy"], body["bonk_cd_s"] = 190.0, 200.0, 240.0, 40.0, 0.0
        stage.step(0.02)
        self.assertGreaterEqual(len(bonks), 1)
        self.assertEqual(bonks[0][0], "host")

        # Clicking visiting guest triggers 2-beat banter
        stage.invite_guest("krita", duration_s=30.0)
        gx = max(38.0, stage.anchor_x - stage.mascot_w * 0.56)
        gsz = min(86.0, stage.mascot_h * 0.46)
        gy = stage._floor_y() - 4.0 - gsz * 0.45
        self.assertTrue(stage.on_pointer_press(gx, gy))
        self.assertEqual(len(guest_clicks), 1)
        self.assertEqual(guest_clicks[0][0], "krita")

    def test_live_audio_scope_and_jukebox_and_themes(self):
        import struct
        from companion.audio import AudioScopeMonitor, RoomJukebox
        from companion.theming import list_themes

        mon = AudioScopeMonitor()
        pcm = struct.pack("<" + "hh" * 64, *[v for i in range(64) for v in (i * 200, -i * 150)])
        self.assertTrue(mon.push_live_pcm(pcm, channels=2, sample_rate=22050))
        win = mon.sample_window(max_points=32)
        self.assertIsNotNone(win)
        self.assertEqual(win["mode"], "xy")
        self.assertEqual(win["source"], "desktop")
        self.assertGreater(win["rms"], 0.0)

        jb = RoomJukebox()
        self.assertFalse(jb.is_playing)
        jb.stop()

        themes = list_themes()
        for tid in (
            "default",
            "midnight_ink",
            "warm_paper",
            "retro_crt",
            "cachy_cyan",
            "sakura_latte",
            "solarized_studio",
            "nord_frost",
            "amber_terminal",
            "gameboy_pocket",
            "lavender_dusk",
        ):
            self.assertIn(tid, themes)


if __name__ == "__main__":
    unittest.main()
