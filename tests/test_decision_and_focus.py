"""Unit tests for Decision 2 mood/sprite/motion control and Autostart-on-Kami + focus auto-link."""

import json
import subprocess
import unittest

from companion.brain import ask_companion, route_turn_with_decision_model
from companion.orchestrator import validate_kami_actions
from companion.profiles import get_default_app_id
from companion.watcher import AppAutoLinker, detect_active_window_app
from shared.ai_lab.config import DEFAULT_CONFIG


def _fake_completed(stdout="", returncode=0):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")


class DecisionMoodAndSpriteTests(unittest.TestCase):
    def test_config_defaults_and_orchestrator_allowlist(self):
        self.assertIn("companion_decision_controls_mood", DEFAULT_CONFIG)
        self.assertFalse(DEFAULT_CONFIG["companion_decision_controls_mood"])
        self.assertIn("companion_autostart_kami", DEFAULT_CONFIG)
        self.assertFalse(DEFAULT_CONFIG["companion_autostart_kami"])
        self.assertIn("companion_autolink_follow_focus", DEFAULT_CONFIG)
        self.assertTrue(DEFAULT_CONFIG["companion_autolink_follow_focus"])
        self.assertEqual(
            DEFAULT_CONFIG["companion_autolink_background_apps"],
            ["firefox", "antigravity_tan"],
        )

        acts = validate_kami_actions(
            [
                {
                    "type": "update_config",
                    "updates": {
                        "companion_decision_controls_mood": "true",
                        "companion_autostart_kami": True,
                        "companion_autolink_follow_focus": "off",
                    },
                }
            ]
        )
        self.assertEqual(len(acts), 1)
        upd = acts[0]["updates"]
        self.assertIs(upd["companion_decision_controls_mood"], True)
        self.assertIs(upd["companion_autostart_kami"], True)
        self.assertIs(upd["companion_autolink_follow_focus"], False)

    def test_route_turn_controls_mood_and_sprite_style(self):
        captured_questions = {}

        def fake_decide(api_key, input_data, questions, model, timeout):
            captured_questions.update(questions)
            return {
                "answers": {
                    "thinking_effort": {"choice": "low"},
                    "reply_mode": {"choice": "buddy"},
                    "should_interrupt": {"noul": 0.9},
                    "mood": {"choice": "happy"},
                    "motion_trigger": {"choice": "happy_dance"},
                    "sprite_style": {"choice": "alt_pack"},
                },
                "latency_ms": 12,
            }

        styles = [
            {"id": "", "label": "Default"},
            {"id": "alt_pack", "label": "Alt Pack"},
        ]
        res = route_turn_with_decision_model(
            user_message="Woohoo we fixed it!",
            app_id="pepako_puppet",
            cfg={"api_keys": {"gemini": "fake-key"}},
            decide_fn=fake_decide,
            controls_mood=True,
            available_styles=styles,
        )
        self.assertTrue(res["used"])
        self.assertIn("mood", captured_questions)
        self.assertIn("motion_trigger", captured_questions)
        self.assertIn("sprite_style", captured_questions)
        self.assertIn("default", captured_questions["sprite_style"]["criteria"])
        self.assertEqual(res["mood"], "happy")
        self.assertEqual(res["motion_trigger"], "happy_dance")
        self.assertEqual(res["sprite_style"], "alt_pack")

    def test_route_turn_default_style_maps_to_empty_and_single_style_omits_question(self):
        captured = {}

        def fake_decide_default(api_key, input_data, questions, model, timeout):
            captured["q"] = dict(questions)
            return {
                "answers": {
                    "thinking_effort": {"choice": "none"},
                    "reply_mode": {"choice": "buddy"},
                    "should_interrupt": {"noul": 0.8},
                    "mood": {"choice": "sleepy"},
                    "motion_trigger": {"choice": "none"},
                    "sprite_style": {"choice": "default"},
                },
                "latency_ms": 8,
            }

        res_two = route_turn_with_decision_model(
            user_message="Goodnight",
            app_id="pepako_puppet",
            cfg={"api_keys": {"gemini": "fake-key"}},
            decide_fn=fake_decide_default,
            controls_mood=True,
            available_styles=[{"id": "", "label": "Default"}, {"id": "pajama", "label": "Pajama"}],
        )
        self.assertEqual(res_two["sprite_style"], "")
        self.assertIsNone(res_two["motion_trigger"])

        res_one = route_turn_with_decision_model(
            user_message="Goodnight",
            app_id="pepako_puppet",
            cfg={"api_keys": {"gemini": "fake-key"}},
            decide_fn=fake_decide_default,
            controls_mood=True,
            available_styles=[{"id": "", "label": "Default"}],
        )
        self.assertNotIn("sprite_style", captured["q"])
        self.assertIsNone(res_one["sprite_style"])

    def test_ask_companion_overrides_mood_and_returns_decision_meta(self):
        def fake_decide(api_key, input_data, questions, model, timeout):
            return {
                "answers": {
                    "thinking_effort": {"choice": "none"},
                    "reply_mode": {"choice": "buddy"},
                    "should_interrupt": {"noul": 0.9},
                    "mood": {"choice": "alert"},
                    "motion_trigger": {"choice": "spin_gaze"},
                },
                "latency_ms": 9,
            }

        def fake_chat(**kwargs):
            return {
                "text": json.dumps({"mood": "idle", "text": "Heads up!", "memory_note": ""}),
                "latency_ms": 20,
            }

        res = ask_companion(
            user_message="Watch out!",
            app_id="pepako_puppet",
            config={
                "api_keys": {"gemini": "fake-key"},
                "companion_use_decision_router": True,
                "companion_decision_controls_mood": True,
            },
            use_orchestrator=False,
            allow_agent_tools=False,
            decide_fn=fake_decide,
            chat_fn=fake_chat,
        )
        self.assertEqual(res["mood"], "alert")
        self.assertEqual(res["meta"]["decision_motion_trigger"], "spin_gaze")


class AutostartKamiAndFocusTests(unittest.TestCase):
    def test_get_default_app_id_respects_autostart_kami(self):
        self.assertEqual(
            get_default_app_id(cfg={"companion_autostart_kami": True}),
            "pepako_puppet",
        )

    def test_detect_active_window_backends_and_self_ignore(self):
        # 1. kdotool match
        def runner_kdotool(cmd, **_kw):
            if cmd[0] == "kdotool" and cmd[-1] == "getwindowclassname":
                return _fake_completed("gimp-2.10\n")
            if cmd[0] == "kdotool" and cmd[-1] == "getwindowname":
                return _fake_completed("canvas.xcf - GIMP\n")
            return _fake_completed("", 1)

        self.assertEqual(detect_active_window_app(runner=runner_kdotool), "gimp")

        # 2. Ignore Figures itself
        def runner_self(cmd, **_kw):
            if cmd[0] == "kdotool" and cmd[-1] == "getwindowclassname":
                return _fake_completed("figures\n")
            if cmd[0] == "kdotool" and cmd[-1] == "getwindowname":
                return _fake_completed("Figures · GIMP\n")
            return _fake_completed("", 1)

        self.assertIsNone(detect_active_window_app(runner=runner_self))

        # 3. hyprctl fallback
        def runner_hypr(cmd, **_kw):
            if cmd[0] == "hyprctl":
                return _fake_completed(json.dumps({"class": "krita", "title": "Untitled - Krita"}))
            return _fake_completed("", 1)

        self.assertEqual(detect_active_window_app(runner=runner_hypr), "krita")

        # 4. Headless / all fail gracefully
        def runner_fail(cmd, **_kw):
            raise OSError("no display")

        self.assertIsNone(detect_active_window_app(runner=runner_fail))

    def test_autolinker_autostart_kami_and_follow_focus(self):
        linker = AppAutoLinker()
        bg_procs = [
            (101, "firefox", "/usr/bin/firefox"),
            (102, "antigravity", "/usr/bin/antigravity"),
        ]
        # Startup with autostart_kami=True and only background apps running -> stay on Kami
        r1 = linker.poll(
            available_app_ids=["gimp", "krita", "firefox", "antigravity_tan", "pepako_puppet"],
            current_app_id="pepako_puppet",
            proc_entries=bg_procs,
            active_app_id=None,
            follow_focus=True,
            autostart_kami=True,
            background_apps=("firefox", "antigravity_tan"),
        )
        self.assertIsNone(r1["switch_to"])
        self.assertEqual(r1["event"], "autostart_kami_idle")

        # Focus switches to firefox -> switches to firefox
        r2 = linker.poll(
            available_app_ids=["gimp", "krita", "firefox", "antigravity_tan", "pepako_puppet"],
            current_app_id="pepako_puppet",
            proc_entries=bg_procs,
            active_app_id="firefox",
            follow_focus=True,
            autostart_kami=True,
            background_apps=("firefox", "antigravity_tan"),
        )
        self.assertEqual(r2["switch_to"], "firefox")
        self.assertEqual(r2["event"], "auto_linked_focus")

        # Focus stays on firefox, user manually switches to Kami -> does not fight user
        r3 = linker.poll(
            available_app_ids=["gimp", "krita", "firefox", "antigravity_tan", "pepako_puppet"],
            current_app_id="pepako_puppet",
            proc_entries=bg_procs,
            active_app_id="firefox",
            follow_focus=True,
            autostart_kami=True,
            background_apps=("firefox", "antigravity_tan"),
        )
        self.assertIsNone(r3["switch_to"])

        # GIMP opens and is focused -> switches to gimp
        r4 = linker.poll(
            available_app_ids=["gimp", "krita", "firefox", "antigravity_tan", "pepako_puppet"],
            current_app_id="pepako_puppet",
            proc_entries=bg_procs + [(200, "gimp-2.10", "/usr/bin/gimp-2.10")],
            active_app_id="gimp",
            follow_focus=True,
            autostart_kami=True,
            background_apps=("firefox", "antigravity_tan"),
        )
        self.assertEqual(r4["switch_to"], "gimp")
        self.assertEqual(r4["event"], "auto_linked_focus")


if __name__ == "__main__":
    unittest.main()
