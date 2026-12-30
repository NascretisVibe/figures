"""Tests for Room Design Mode, furniture weights/nailing, hover tooltips, and theme contrast."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from companion.room_stage import (
    FURNITURE_WEIGHT_PRESETS,
    InteractiveRoomStage,
    resolve_prop_weight,
)
from companion.theming import build_gtk_theme_css, pick_contrasting_text_color, resolve_theme


class RoomDesignAndThemePolishTests(unittest.TestCase):
    def _make_stage(self, tmpdir: str, app_id: str = "gimp") -> InteractiveRoomStage:
        rooms_dir = Path(tmpdir) / "rooms"
        rooms_dir.mkdir(parents=True, exist_ok=True)
        stage = InteractiveRoomStage(app_id=app_id, rooms_dir=rooms_dir)
        stage.sync_from_decor(
            {
                "room_mode_enabled": True,
                "room_25d_enabled": True,
                "room_fore_props": ["coffee_mug", "arcade_cabinet", "beanbag_chair"],
                "room_back_decor": ["room_window"],
                "room_bond_xp": 200,
            }
        )
        stage.set_geometry(360.0, 260.0, 180.0, 240.0, 120.0, 140.0)
        return stage

    def test_weight_presets_and_override_reset(self) -> None:
        self.assertEqual(resolve_prop_weight("arcade_cabinet")[0], "heavy")
        self.assertEqual(resolve_prop_weight("corridor_card_table")[0], "heavy")
        self.assertEqual(resolve_prop_weight("beanbag_chair")[0], "plush")
        self.assertEqual(resolve_prop_weight("coffee_mug")[0], "light")
        self.assertEqual(resolve_prop_weight("nonexistent_prop")[0], "medium")

        with tempfile.TemporaryDirectory() as tmp:
            stage = self._make_stage(tmp)
            self.assertEqual(stage.set_prop_weight("coffee_mug", "heavy"), "heavy")
            self.assertEqual(resolve_prop_weight("coffee_mug", stage.prop_weights)[0], "heavy")
            self.assertEqual(stage.set_prop_weight("coffee_mug", "auto"), "light")
            self.assertNotIn("coffee_mug", stage.prop_weights)

    def test_toss_velocity_and_bounce_differ_by_weight(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage = self._make_stage(tmp)
            velocities = {}
            for pid in ("arcade_cabinet", "beanbag_chair", "coffee_mug"):
                body = stage.props[pid]
                body["x"] = 120.0
                body["y"] = 220.0
                self.assertTrue(stage.on_pointer_press(120.0, 200.0, shift_held=False))
                stage.step(0.05)
                stage.on_pointer_motion(160.0, 180.0)
                stage.step(0.05)
                stage.on_pointer_release(200.0, 160.0)
                velocities[pid] = abs(body["vx"])

            self.assertLess(velocities["arcade_cabinet"], velocities["coffee_mug"])
            self.assertLess(velocities["arcade_cabinet"], velocities["beanbag_chair"])
            self.assertGreater(
                FURNITURE_WEIGHT_PRESETS["plush"]["restitution"],
                FURNITURE_WEIGHT_PRESETS["heavy"]["restitution"],
            )

            # Heavy vs plush bounce height/speed after dropping from the same height.
            heavy_b = stage.props["arcade_cabinet"]
            plush_b = stage.props["beanbag_chair"]
            heavy_b.update({"x": 90.0, "y": 140.0, "vx": 0.0, "vy": 300.0})
            plush_b.update({"x": 270.0, "y": 140.0, "vx": 0.0, "vy": 300.0})
            heavy_rest, _ = stage._prop_rest_y_and_scale("arcade_cabinet")
            plush_rest, _ = stage._prop_rest_y_and_scale("beanbag_chair")
            heavy_b["y"] = heavy_rest - 2.0
            plush_b["y"] = plush_rest - 2.0
            stage.step(0.04)
            self.assertLess(abs(heavy_b["vy"]), abs(plush_b["vy"]))

    def test_design_mode_drag_midfloor_and_nail_toggle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage = self._make_stage(tmp)
            stage.design_mode = True
            mug = stage.props["coffee_mug"]
            mug["x"] = 180.0
            mug["y"] = 230.0
            top_y, bot_y = stage.floor_band()
            mid_y = (top_y + bot_y) * 0.5

            self.assertTrue(stage.on_pointer_press(180.0, 210.0))
            stage.step(0.04)
            stage.on_pointer_motion(110.0, mid_y)
            stage.step(0.04)
            stage.on_pointer_release(110.0, mid_y)

            self.assertIn("coffee_mug", stage.fore_positions)
            x_norm, z_norm = stage.fore_positions["coffee_mug"]
            self.assertGreater(x_norm, 0.05)
            self.assertLess(x_norm, 0.95)
            self.assertGreater(z_norm, 0.12)
            self.assertLess(z_norm, 0.98)
            self.assertEqual(mug["vx"], 0.0)
            self.assertEqual(mug["vy"], 0.0)

            # Double-click toggles nail in Design Mode only.
            stage.design_mode = False
            self.assertIsNone(stage.on_pointer_double_click(mug["x"], mug["y"] - 20.0))

            stage.design_mode = True
            res_on = stage.on_pointer_double_click(mug["x"], mug["y"] - 20.0)
            self.assertEqual(res_on, ("coffee_mug", True))
            self.assertTrue(stage.is_prop_nailed("coffee_mug"))

            res_off = stage.on_pointer_double_click(mug["x"], mug["y"] - 20.0)
            self.assertEqual(res_off, ("coffee_mug", False))
            self.assertFalse(stage.is_prop_nailed("coffee_mug"))

    def test_nailed_prop_resists_drag_but_fires_tap_in_play_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage = self._make_stage(tmp)
            activated: list[str] = []
            stage.on_prop_activated = activated.append
            mug = stage.props["coffee_mug"]
            mug["x"] = 180.0
            mug["y"] = 230.0
            self.assertTrue(stage.toggle_nail_prop("coffee_mug"))

            # Drag attempt should not move nailed prop in Play Mode.
            self.assertTrue(stage.on_pointer_press(180.0, 210.0, shift_held=False))
            stage.on_pointer_motion(260.0, 150.0)
            stage.on_pointer_release(260.0, 150.0)
            self.assertEqual(mug["x"], 180.0)
            self.assertEqual(activated, [])

            # Quick tap should still fire on_prop_activated.
            self.assertTrue(stage.on_pointer_press(180.0, 210.0, shift_held=False))
            stage.on_pointer_release(182.0, 211.0)
            self.assertEqual(activated, ["coffee_mug"])

    def test_decor_round_trip_persists_design_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage = self._make_stage(tmp)
            stage.design_mode = True
            stage.fore_positions["coffee_mug"] = [0.33, 0.54]
            stage.toggle_nail_prop("arcade_cabinet")
            stage.set_prop_weight("beanbag_chair", "heavy")
            exported = stage.export_to_decor()

            self.assertTrue(exported["room_design_mode"])
            self.assertEqual(exported["room_fore_positions"], {"coffee_mug": [0.33, 0.54]})
            self.assertEqual(exported["room_nailed_props"], ["arcade_cabinet"])
            self.assertEqual(exported["room_prop_weights"], {"beanbag_chair": "heavy"})

            restored = InteractiveRoomStage(app_id="gimp", rooms_dir=Path(tmp) / "rooms")
            restored.sync_from_decor(exported)
            self.assertTrue(restored.design_mode)
            self.assertEqual(restored.fore_positions["coffee_mug"], [0.33, 0.54])
            self.assertTrue(restored.is_prop_nailed("arcade_cabinet"))
            self.assertEqual(restored.prop_weights["beanbag_chair"], "heavy")

    def test_hover_tooltips_setup_warning_clear_and_empty_room(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage = self._make_stage(tmp, app_id="firefox")
            stage.sync_from_decor(
                {
                    "room_mode_enabled": True,
                    "room_25d_enabled": True,
                    "room_fore_props": ["mini_browser"],
                    "room_bond_xp": 200,
                }
            )
            mb = stage.props["mini_browser"]
            mb["x"] = 180.0
            mb["y"] = 230.0

            with patch(
                "companion.bridge_setup.inspect_bridge_setup",
                return_value={"has_bridge": True, "status": "missing"},
            ):
                rec = stage.on_hover(180.0, 210.0, live_states={})
            self.assertIsNotNone(rec)
            self.assertTrue(rec["needs_setup"])
            self.assertIn("firefox", rec["hint"].lower())

            # Providing live state clears setup warning.
            rec_live = stage.on_hover(180.0, 210.0, live_states={"firefox": {"url": "https://example.org"}})
            self.assertIsNotNone(rec_live)
            self.assertFalse(rec_live["needs_setup"])

            # Clear hover reports change once, then False.
            self.assertTrue(stage.clear_hover())
            self.assertIsNone(stage.hovered_prop)
            self.assertFalse(stage.clear_hover())

            # Hovering empty space in an empty room flags hovering_empty.
            stage.enter_empty_room(instant=True)
            self.assertIsNone(stage.on_hover(12.0, 12.0))
            self.assertTrue(stage.hovering_empty)

    def test_theme_contrast_and_dialog_css(self) -> None:
        for bright in ("#4cc9f0", "#ffb000", "#4af626"):
            self.assertEqual(pick_contrasting_text_color(bright), "#11141a")
        for dark in ("#306230", "#1e2430"):
            self.assertEqual(pick_contrasting_text_color(dark), "#ffffff")

        css = build_gtk_theme_css(resolve_theme("retro_crt"))
        self.assertIn(".figures-themed-dialog", css)
        self.assertIn("button.suggested-action", css)
        self.assertIn("#4af626", css)
        self.assertIn("#11141a", css)

        css_gb = build_gtk_theme_css(resolve_theme("gameboy_pocket"))
        self.assertIn(".figures-themed-dialog", css_gb)
        self.assertIn("#306230", css_gb)
        self.assertIn("color: #ffffff;", css_gb)


if __name__ == "__main__":
    unittest.main()
