"""Clean-core tests for 2.5D rooms, empty-room walk-in, setup warning badges,
transient mood decay, tactile petting, chat GUI theming & collapsible bubbles.
"""

from __future__ import annotations

from pathlib import Path
import random
import tempfile
import unittest

from ai_lab.pngtuber import PngTuberStateMachine
from companion.commissions import claim_daily_pet_xp
from companion.interactions import PettingGestureTracker, pick_pet_reaction
from companion.room_stage import InteractiveRoomStage, prop_needs_setup
from companion.speech import format_collapsible_bubble_text
from companion.theming import THEME_PRESETS, build_gtk_theme_css


class TestMoodDecayAndPetting(unittest.TestCase):
    def test_transient_mood_auto_decays_while_default_stays(self):
        sm = PngTuberStateMachine()
        # Default duration_s=None keeps legacy indefinite mood
        sm.set_mood("alert")
        for _ in range(40):
            sm.tick(0.1)
        self.assertEqual(sm.mood, "alert")

        # Transient duration_s decays back to idle
        sm.set_mood("alert", duration_s=3.0)
        self.assertEqual(sm.mood, "alert")
        for _ in range(32):
            sm.tick(0.1)
        self.assertEqual(sm.mood, "idle")

    def test_petting_gesture_tracker_and_daily_xp(self):
        tr = PettingGestureTracker(min_stroke_px=80.0, min_reversals=2, window_s=2.0, cooldown_s=4.0)
        head = (100.0, 40.0, 220.0, 140.0)

        # Outside head rect -> never triggers
        self.assertFalse(tr.feed(50.0, 80.0, 1.0, head)["triggered"])
        self.assertFalse(tr.feed(10.0, 80.0, 1.1, head)["triggered"])

        # Back-and-forth head strokes across >= 2 reversals & >= 80px travel -> triggers
        tr.feed(120.0, 80.0, 2.0, head)
        tr.feed(165.0, 80.0, 2.1, head)
        tr.feed(125.0, 80.0, 2.2, head)
        res = tr.feed(170.0, 80.0, 2.3, head)
        self.assertTrue(res["triggered"])

        # Cooldown blocks immediate re-trigger
        tr.feed(120.0, 80.0, 2.5, head)
        tr.feed(165.0, 80.0, 2.6, head)
        tr.feed(125.0, 80.0, 2.7, head)
        self.assertFalse(tr.feed(170.0, 80.0, 2.8, head)["triggered"])

        # Bonk forgiveness line differs from normal reaction
        forgive = pick_pet_reaction("firefox", was_bonked=True, rng=random.Random(1))
        self.assertTrue(any(w in forgive.lower() for w in ("forgive", "bonk", "truce", "head")))
        normal = pick_pet_reaction("firefox", was_bonked=False, rng=random.Random(1))
        self.assertTrue(len(normal) > 5)

        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp)
            p1 = claim_daily_pet_xp(today_str="2026-12-31", xp=1, rooms_dir=rdir)
            p2 = claim_daily_pet_xp(today_str="2026-12-31", xp=1, rooms_dir=rdir)
            self.assertTrue(p1["awarded"])
            self.assertFalse(p2["awarded"])


class TestRoom25DWalkInAndBadges(unittest.TestCase):
    def test_25d_depth_projection_and_walkin_state_machine(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = InteractiveRoomStage(app_id="firefox", rooms_dir=Path(tmp))
            stage.enabled = True
            stage.room_25d_enabled = True
            stage.set_geometry(400, 320, 200, 310, 180, 190)

            y_back, s_back = stage.project_floor_depth(0.15)
            y_front, s_front = stage.project_floor_depth(0.90)
            self.assertLess(y_back, y_front)
            self.assertLess(s_back, s_front)

            # Instant empty room hides mascot cleanly
            stage.enter_empty_room(instant=True)
            plan_empty = stage.compute_room_plan(400, 320, 200, 310, 180, 190)
            self.assertFalse(plan_empty["mascot_25d"]["visible"])

            # Walk in transitions entering -> present
            stage.walk_in_companion(side=-1)
            self.assertEqual(stage.presence_phase, "entering")
            for _ in range(15):
                stage.step(0.08)
            self.assertEqual(stage.presence_phase, "present")

            # Walk out invokes callback once offscreen
            switched = []
            stage.walk_out_and_then(lambda: switched.append(True), side=1)
            self.assertEqual(stage.presence_phase, "leaving")
            for _ in range(15):
                stage.step(0.08)
            self.assertEqual(stage.presence_phase, "empty")
            self.assertEqual(switched, [True])

            # Y-sort metadata is attached on props & back furniture
            stage.pinned_fore_prop_ids = ["mini_browser"]
            stage._ensure_prop_body("mini_browser", temporary=False)
            plan = stage.compute_room_plan(400, 320, 200, 310, 180, 190)
            self.assertIn("sort_y", plan["back_furniture"][0])
            self.assertIn("sort_y", plan["fore_props"][0])
            self.assertIn("floor_band", plan)

    def test_prop_needs_setup_badge_respects_live_state(self):
        cache = {}
        # Without live state, mini_browser reflects bridge readiness; with live state, never needs setup
        need_live, st_live = prop_needs_setup(
            "mini_browser",
            live_states={"firefox": {"active_url": "https://example.org"}},
            cache=cache,
            now_s=1.0,
        )
        self.assertFalse(need_live)
        self.assertEqual(st_live, "live")

        # Non-bridge decor prop never asks for setup
        need_plant, _ = prop_needs_setup("desk_plant", live_states={}, cache=cache, now_s=1.0)
        self.assertFalse(need_plant)


class TestChatThemeAndCollapsibleBubble(unittest.TestCase):
    def test_chat_window_theme_css_rules(self):
        css = build_gtk_theme_css(THEME_PRESETS["warm_paper"])
        self.assertIn("window.figures-chat-window", css)
        self.assertIn(".figures-chat-window textview", css)
        self.assertIn(".figures-chat-window button", css)
        self.assertIn(".figures-chat-window entry", css)
        self.assertIn(".figures-chat-window notebook", css)

    def test_collapsible_bubble_formatting(self):
        short = format_collapsible_bubble_text("Quick hello!")
        self.assertFalse(short["collapsible"])
        self.assertEqual(short["preview"], "Quick hello!")

        long_list = "1. First step\n2. Second step\n3. Third step\n4. Fourth step\n5. Fifth step"
        meta = format_collapsible_bubble_text(long_list)
        self.assertTrue(meta["collapsible"])
        self.assertEqual(meta["hidden_lines"], 2)
        self.assertTrue(str(meta["preview"]).endswith("…"))
        self.assertEqual(meta["full"], long_list)


if __name__ == "__main__":
    unittest.main()
