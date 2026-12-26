"""Unit tests for asleep auto-progression, companion variants/siblings, and Godette plushie furniture entry."""

from __future__ import annotations

import unittest

from companion.decor import FURNITURE_CATALOG
from companion.practice import SNAP_TRACK, _resolve_base_track
from companion.presence import evaluate_sleep_condition
from companion.profiles import (
    get_companion_category,
    get_companion_parent,
    get_companion_siblings,
    get_companion_variants,
    get_profile,
    is_variant_companion,
)
from shared.ai_lab.pngtuber import PngTuberStateMachine


class TestAsleepProgression(unittest.TestCase):
    def test_idle_to_sleepy_to_asleep_and_no_blink(self):
        sm = PngTuberStateMachine(
            sleepy_after_s=1.0,
            asleep_after_s=2.0,
            blink_min_s=0.1,
            blink_max_s=0.1,
            blink_duration_s=0.05,
        )
        self.assertEqual(sm.mood, "idle")

        for _ in range(12):
            sm.tick(0.1)
        self.assertEqual(sm.mood, "sleepy")

        for _ in range(12):
            sm.tick(0.1)
        self.assertEqual(sm.mood, "asleep")
        self.assertFalse(sm.is_blinking)

        # Blink timer stays paused while asleep.
        for _ in range(10):
            sm.tick(0.1)
            self.assertEqual(sm.mood, "asleep")
            self.assertFalse(sm.is_blinking)

    def test_post_speak_mood_restores_asleep(self):
        sm = PngTuberStateMachine(sleepy_after_s=100.0, asleep_after_s=200.0)
        sm.post_speak_mood = "asleep"
        sm.say("Going back to nap...", duration_s=1.0)
        self.assertTrue(sm.speaking)
        sm.stop_speaking()
        self.assertFalse(sm.speaking)
        self.assertEqual(sm.mood, "asleep")
        self.assertFalse(sm.is_blinking)
        self.assertIsNone(sm.post_speak_mood)

    def test_evaluate_sleep_condition_default_420s(self):
        res_ff = evaluate_sleep_condition(
            "firefox",
            idle_s=450.0,
            hour=14,
            circadian_enabled=False,
        )
        self.assertTrue(res_ff["should_sleep"])
        self.assertEqual(res_ff["mood"], "asleep")

        res_cachy_awake = evaluate_sleep_condition(
            "cachyos",
            idle_s=450.0,
            hour=14,
            circadian_enabled=False,
        )
        self.assertFalse(res_cachy_awake["should_sleep"])

        res_cachy_sleep = evaluate_sleep_condition(
            "cachyos",
            idle_s=650.0,
            hour=14,
            circadian_enabled=False,
        )
        self.assertTrue(res_cachy_sleep["should_sleep"])
        self.assertEqual(res_cachy_sleep["mood"], "asleep")


class TestVariantsSiblingsAndPlush(unittest.TestCase):
    def test_scratch_and_turbowarp_profiles_and_track(self):
        for app_id in ("scratch", "turbowarp"):
            prof = get_profile(app_id)
            self.assertEqual(prof["app_id"], app_id)
            self.assertEqual(get_companion_category(app_id)[0], "dev_code")
            self.assertIs(_resolve_base_track(app_id), SNAP_TRACK)

    def test_variant_and_sibling_helpers(self):
        self.assertEqual(get_companion_parent("antigravity_opus"), "antigravity_tan")
        self.assertEqual(get_companion_parent("scratch"), "snap")
        self.assertEqual(get_companion_parent("turbowarp"), "snap")
        self.assertTrue(is_variant_companion("scratch"))
        self.assertFalse(is_variant_companion("snap"))
        self.assertEqual(get_companion_variants("snap"), ["scratch", "turbowarp"])
        self.assertEqual(len(get_companion_variants("antigravity_tan")), 11)
        self.assertEqual(get_companion_siblings("scratch"), ["snap", "turbowarp"])

    def test_godette_plush_furniture_entry(self):
        matches = [item for item in FURNITURE_CATALOG if item.get("id") == "godette_plush"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].get("slot"), "right")


if __name__ == "__main__":
    unittest.main()
