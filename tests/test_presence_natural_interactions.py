"""Unit tests for zero-LLM micro-reactions, circadian arc, silent observations, two-beat bubbles, debounce, and boundary random checks."""

from __future__ import annotations

import random
import unittest

from companion.presence import (
    MicroReactionEngine,
    QUICK_GESTURES,
    SilentObservationLog,
    TextingDebounceBuffer,
    compute_circadian_profile,
    detect_system_resume,
    evaluate_sleep_condition,
    split_two_beat_reply,
)
from companion.proactive import ProactiveController, run_gemma_passive_reporter
from companion.corridor import (
    CompanionMessageBus,
    fanout_corridor_guests,
    format_signals_snippet,
    run_corridor_round,
)
from shared.ai_lab.pngtuber import _synthesize_drowsy_pil


class TestPresenceAndNaturalInteractions(unittest.TestCase):
    def test_micro_reactions_firefox_canvas_and_system(self):
        eng = MicroReactionEngine(cooldown_s=60.0)

        # Firefox tab spike
        rx = eng.evaluate(
            "firefox",
            {"app": "firefox", "tab_count": 20, "audible_count": 0},
            {"app": "firefox", "tab_count": 27, "audible_count": 0},
            now=100.0,
        )
        self.assertIsNotNone(rx)
        self.assertEqual(rx["kind"], "ff_many_tabs")
        self.assertTrue(rx["play_blip"])
        # Cooldown suppresses duplicate
        self.assertIsNone(
            eng.evaluate(
                "firefox",
                {"app": "firefox", "tab_count": 27},
                {"app": "firefox", "tab_count": 35},
                now=110.0,
            )
        )

        # Firefox tab cleanup triggers transition boundary
        rx_clear = eng.evaluate(
            "firefox",
            {"app": "firefox", "tab_count": 30},
            {"app": "firefox", "tab_count": 22},
            now=120.0,
        )
        self.assertIsNotNone(rx_clear)
        self.assertEqual(rx_clear["kind"], "ff_tabs_cleared")
        self.assertTrue(rx_clear["is_transition_boundary"])

        # Canvas save boundary
        rx_save = eng.evaluate(
            "gimp",
            {"app": "gimp", "dirty": True, "image_name": "art.xcf"},
            {"app": "gimp", "dirty": False, "image_name": "art.xcf"},
            now=100.0,
        )
        self.assertIsNotNone(rx_save)
        self.assertEqual(rx_save["kind"], "doc_saved")
        self.assertTrue(rx_save["is_transition_boundary"])

        # System warning (99% root disk pressure)
        rx_sys = eng.evaluate(
            "cachyos",
            {"app": "cachyos", "summary": "OK"},
            {"app": "cachyos", "summary": "/ is at 99% full"},
            now=100.0,
        )
        self.assertIsNotNone(rx_sys)
        self.assertEqual(rx_sys["kind"], "sys_alert")
        self.assertEqual(rx_sys["mood"], "alert")

    def test_circadian_profile_and_silent_observations(self):
        night = compute_circadian_profile(hour=2)
        self.assertEqual(night["phase"], "late_night")
        self.assertEqual(night["idle_mood"], "sleepy")
        self.assertLess(night["voice_speed_mult"], 1.0)

        morning = compute_circadian_profile(hour=8)
        self.assertEqual(morning["phase"], "morning")
        self.assertGreater(morning["voice_pitch_mult"], 1.0)

        log = SilentObservationLog(max_items=3, ttl_s=100.0)
        log.add("firefox", "Closed 6 tabs", now=10.0)
        log.add("firefox", "Closed 6 tabs", now=12.0)  # deduped
        log.add("firefox", "Active on nnc.eeppy.me", now=20.0)
        self.assertEqual(len(log.recent("firefox", now=25.0)), 2)
        snip = log.format_context_snippet("firefox", now=25.0)
        self.assertIn("Recent Quiet Observations", snip)
        self.assertIn("nnc.eeppy.me", snip)
        # Prunes expired entries
        self.assertEqual(log.recent("firefox", now=500.0), [])

    def test_two_beat_split_debounce_and_gestures(self):
        b1, b2, delay_ms = split_two_beat_reply(
            "Whoa, nice catch! That icon pack actually makes Dev Edition feel way cleaner.",
            mode="buddy",
        )
        self.assertEqual(b1, "Whoa, nice catch!")
        self.assertIn("icon pack", b2)
        self.assertGreaterEqual(delay_ms, 650)

        # Guide mode, code fences, and URLs should NOT split
        self.assertEqual(split_two_beat_reply("First step done. Second step is right here too.", mode="guide")[1], "")
        self.assertEqual(
            split_two_beat_reply("Check this out! Visit https://example.org/docs for more details.", mode="buddy")[1],
            "",
        )

        buf = TextingDebounceBuffer(delay_ms=1800)
        self.assertEqual(buf.enqueue("wait"), 1)
        self.assertEqual(buf.enqueue("look at this tab", media=[{"name": "shot.jpg"}]), 2)
        self.assertTrue(buf.has_pending())
        txt, media = buf.flush()
        self.assertEqual(txt, "wait\nlook at this tab")
        self.assertEqual(len(media), 1)
        self.assertFalse(buf.has_pending())

        gids = [g[0] for g in QUICK_GESTURES]
        self.assertEqual(gids, ["peek", "listen", "interact", "thanks", "wait", "quiet", "brb"])

    def test_sleep_conditions_cachyos_resume_and_drowsy_fallback(self):
        from PIL import Image

        jumped, gap = detect_system_resume(1000.0, 100.0, 1180.0, 115.0, jump_threshold_s=45.0)
        self.assertTrue(jumped)
        self.assertGreater(gap, 150.0)
        self.assertFalse(detect_system_resume(1000.0, 100.0, 1015.0, 115.0)[0])

        # CachyOS-tan stays awake during late-night circadian hours when healthy
        c_awake = evaluate_sleep_condition(
            "cachyos",
            idle_s=60.0,
            hour=2,
            circadian_enabled=True,
            metrics={"ram_avail_gb": 8.0, "max_temp_c": 52.0, "uptime_hours": 12.0, "root_use_pct": 60.0},
        )
        self.assertFalse(c_awake["should_sleep"])

        # CachyOS-tan gets sleepy on low RAM, high temp, long uptime, disk pressure, resume, or long idle
        self.assertEqual(
            evaluate_sleep_condition("cachyos", metrics={"ram_avail_gb": 1.2})["reason"],
            "low_ram",
        )
        self.assertEqual(
            evaluate_sleep_condition("cachyos", metrics={"max_temp_c": 85.0})["reason"],
            "high_temp",
        )
        self.assertEqual(
            evaluate_sleep_condition("cachyos", metrics={"uptime_hours": 96.0})["reason"],
            "long_uptime",
        )
        self.assertEqual(
            evaluate_sleep_condition("cachyos", metrics={"root_use_pct": 99.0})["reason"],
            "disk_pressure",
        )
        self.assertEqual(evaluate_sleep_condition("cachyos", just_resumed=True)["reason"], "system_resume")
        self.assertEqual(evaluate_sleep_condition("cachyos", idle_s=2000.0)["reason"], "long_idle")
        # Regular companions sleep at 2 AM
        late = evaluate_sleep_condition("firefox", hour=2, circadian_enabled=True)
        self.assertEqual(late["reason"], "late_night")
        self.assertEqual(late["mood"], "sleepy")
        self.assertEqual(evaluate_sleep_condition("cachyos", just_resumed=True)["mood"], "asleep")
        self.assertEqual(evaluate_sleep_condition("cachyos", idle_s=2000.0)["mood"], "asleep")
        self.assertEqual(evaluate_sleep_condition("cachyos", metrics={"ram_avail_gb": 1.2})["mood"], "asleep")

        from shared.ai_lab.pngtuber import ALL_SPRITE_STATES, VALID_MOODS
        from shared.ai_lab.sprite_engines import Puppet25DParallaxEngine

        self.assertIn("asleep", VALID_MOODS)
        self.assertIn("asleep", ALL_SPRITE_STATES)

        # Kami's 2.5D rig smoothly lies down sideways when asleep and stands back up when idle
        eng = Puppet25DParallaxEngine()
        rig = {
            "canvas_w": 220,
            "canvas_h": 220,
            "parts": [
                {"id": "body", "base_w": 80, "base_h": 110, "pivot": [0.5, 0.9], "attach": [0.5, 0.9], "motion": "torso_slide", "z": 1, "file": "body.png"},
                {"id": "head", "parent": "body", "base_w": 70, "base_h": 70, "pivot": [0.5, 0.8], "attach": [0.5, 0.2], "motion": "head_bob", "z": 2, "file": "head.png"},
            ],
        }

        class _SM:
            def __init__(self, mood):
                self.mood = mood
                self.speaking = False
                self.talk_mouth_open = False
                self.elapsed_s = 1.0
                self.bounce_y = 0.0
                self.shake_x = 0.0

            def current_frame_key(self):
                return self.mood

        sm_asleep = _SM("asleep")
        for _ in range(40):
            eng.step(0.05, sm_asleep, rig=rig)
        solved_asleep = eng.solve_rig(rig, sm_asleep, target_w=220, target_h=220, anchor_x=110, anchor_y=190)
        self.assertGreater(abs(solved_asleep[0]["angle_rad"]), 0.8)

        sm_idle = _SM("idle")
        for _ in range(50):
            eng.step(0.05, sm_idle, rig=rig)
        solved_idle = eng.solve_rig(rig, sm_idle, target_w=220, target_h=220, anchor_x=110, anchor_y=190)
        self.assertLess(abs(solved_idle[0]["angle_rad"]), 0.25)

        base_img = Image.new("RGBA", (96, 96), (220, 200, 180, 255))
        drowsy = _synthesize_drowsy_pil(base_img)
        self.assertEqual(drowsy.size, (96, 96))
        self.assertEqual(drowsy.mode, "RGBA")
        self.assertNotEqual(drowsy.tobytes(), base_img.tobytes())

    def test_gemma_passive_reporter_and_snooze(self):
        ctrl = ProactiveController()
        ctrl.snooze(300.0, now=100.0)
        ok, reason = ctrl.should_trigger_random_check(150.0, random_checks_enabled=True)
        self.assertFalse(ok)
        self.assertEqual(reason, "snoozed")

        skipped = run_gemma_passive_reporter("cachyos", require_paid_model=True)
        self.assertTrue(skipped["skipped"])

        seen = {}

        def _fake_chat(**kw):
            seen.update(kw)
            return {"text": '{"note":"Still browsing docs.","mood":"idle","urgent":false}'}

        res = run_gemma_passive_reporter(
            "firefox",
            config={},
            app_state={"active_domain": "docs.python.org"},
            chat_fn=_fake_chat,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(seen["model"], "gemma-4-31b-it")
        self.assertEqual(res["note"], "Still browsing docs.")

    def test_message_bus_4_companion_corridor_and_kami_request_tool(self):
        import json
        from pathlib import Path
        import tempfile
        from companion.agent_tools import execute_agent_tool, get_gemini_tool_declarations

        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            bus = CompanionMessageBus(rooms_dir=rdir)
            bus.send_signal("firefox", "pepako_puppet", "asset", "Grabbed icons!")
            self.assertEqual(len(bus.peek_signals("pepako_puppet")), 1)
            drained = bus.drain_signals("pepako_puppet")
            self.assertEqual(len(drained), 1)
            self.assertEqual(bus.peek_signals("pepako_puppet"), [])
            self.assertIn("Mach Corridor Bus", format_signals_snippet(drained))

            # Companion-to-Kami request tool creates inbox entry AND pings pepako_puppet
            decls = get_gemini_tool_declarations("cachyos")
            self.assertTrue(any(d["name"] == "request_kami_feature" for d in decls))
            self.assertTrue(any(d["name"] == "send_companion_signal" for d in decls))
            kr = execute_agent_tool(
                "request_kami_feature",
                {"kind": "missing_sprite", "title": "Need sleepy sprite"},
                app_id="cachyos",
                rooms_dir=rdir,
            )
            self.assertTrue(kr["ok"])
            self.assertEqual(len(bus.peek_signals("pepako_puppet")), 1)

            def _fake_chat(**_kw):
                return {"text": json.dumps({"mood": "happy", "text": "Chiming in!"})}

            g_res = fanout_corridor_guests(
                "pepako_puppet",
                ["gimp", "krita", "firefox", "cachyos"],
                user_message="Hi everyone!",
                primary_reply="Hello crew!",
                config={"api_keys": {"gemini": "fake"}},
                rooms_dir=rdir,
                chat_fn=_fake_chat,
                max_guests=3,
            )
            self.assertEqual(len(g_res), 3)
            self.assertTrue(all(r["ok"] for r in g_res))

            rnd = run_corridor_round(
                "Team check-in",
                ["pepako_puppet", "gimp", "krita", "firefox"],
                config={"api_keys": {"gemini": "fake"}},
                rooms_dir=rdir,
                chat_fn=_fake_chat,
            )
            self.assertTrue(rnd["ok"])
            self.assertEqual(len(rnd["replies"]), 4)

    def test_persistent_silent_observation_and_gesture_log(self):
        from pathlib import Path
        import tempfile
        from companion.presence import SilentObservationLog

        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            log1 = SilentObservationLog(max_items=8, ttl_s=3600.0, rooms_dir=rdir)
            log1.add("firefox", "User tapped 👍 Thanks", kind="gesture")
            log1.add("firefox", "User stepped away (☕ BRB)", kind="gesture")
            self.assertTrue((rdir / "firefox" / "observations.jsonl").is_file())

            # Fresh instance reloads persisted gestures cleanly
            log2 = SilentObservationLog(max_items=8, ttl_s=3600.0, rooms_dir=rdir)
            entries = log2.recent_entries("firefox")
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["kind"], "gesture")
            snip = log2.format_context_snippet("firefox")
            self.assertIn("Thanks", snip)
            self.assertIn("BRB", snip)

    def test_proactive_transition_boundary_random_checks(self):
        ctrl = ProactiveController(
            typing_grace_s=10.0,
            random_min_s=60.0,
            random_max_s=60.0,
            boundary_ttl_s=30.0,
            rng=random.Random(0),
        )
        ok, reason = ctrl.should_trigger_random_check(100.0, random_checks_enabled=True)
        self.assertFalse(ok)
        self.assertEqual(reason, "scheduled")

        ok, reason = ctrl.should_trigger_random_check(130.0, random_checks_enabled=True)
        self.assertFalse(ok)
        self.assertEqual(reason, "waiting")

        # Past interval, waiting for transition boundary
        ok, reason = ctrl.should_trigger_random_check(165.0, random_checks_enabled=True)
        self.assertFalse(ok)
        self.assertEqual(reason, "awaiting_boundary")

        # Boundary recorded -> triggers immediately
        ctrl.note_transition_boundary("doc_saved", now=166.0)
        ok, reason = ctrl.should_trigger_random_check(170.0, random_checks_enabled=True)
        self.assertTrue(ok)
        self.assertEqual(reason, "doc_saved")

        ctrl.note_random_check_fired(now=170.0)
        ok, reason = ctrl.should_trigger_random_check(180.0, random_checks_enabled=True)
        self.assertFalse(ok)
        self.assertEqual(reason, "waiting")

        # Hold blocks random checks
        ctrl.set_hold(True)
        ok, reason = ctrl.should_trigger_random_check(400.0, random_checks_enabled=True)
        self.assertFalse(ok)
        self.assertEqual(reason, "hold")


if __name__ == "__main__":
    unittest.main()
