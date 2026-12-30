"""Clean-core tests for the 6-item Cozy Polish Pack:
daily Game Night XP cap, soft-cap Threshold Exams, Kami Theme Studio unlock & CRUD,
IRC chat look formatting, non-per-letter speech cadence, and Kami Roster Meta-Talk.
"""

from __future__ import annotations

from pathlib import Path
import random
import tempfile
import time
import unittest

from companion.audio import SoundEngine
from companion.brain import ask_companion
from companion.commissions import (
    active_xp_cap_for,
    claim_daily_game_night_xp,
    complete_commission,
    is_theme_creator_unlocked,
    list_exams_for_app,
    pass_exam,
    set_sandbox_unlock_all,
)
from companion.interactions import (
    AutonomyScheduler,
    analyze_roster_pulse,
    format_kami_roster_pulse_snippet,
)
from companion.room_stage import InteractiveRoomStage
from companion.speech import (
    SPEECH_CADENCE_MODES,
    TypewriterSpeechController,
    apply_cadence_to_speech_text,
)
from companion.theming import (
    build_gtk_theme_css,
    build_irc_chat_css,
    delete_custom_theme,
    format_irc_line_parts,
    irc_nick_color,
    is_custom_theme,
    list_themes,
    resolve_theme,
    save_custom_theme,
)


class TestDailyCapAndThresholdExams(unittest.TestCase):
    def test_daily_game_night_xp_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp)
            first = claim_daily_game_night_xp(today_str="2026-12-30", xp=4, rooms_dir=rdir)
            self.assertTrue(first["awarded"])
            self.assertEqual(first["xp"], 4)
            second = claim_daily_game_night_xp(today_str="2026-12-30", xp=4, rooms_dir=rdir)
            self.assertFalse(second["awarded"])
            self.assertEqual(second["xp"], 0)
            self.assertTrue(second["already_claimed_today"])
            next_day = claim_daily_game_night_xp(today_str="2026-12-31", xp=4, rooms_dir=rdir)
            self.assertTrue(next_day["awarded"])
            self.assertEqual(next_day["xp"], 4)

    def test_soft_cap_exams_and_theme_creator_unlock(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp)
            self.assertFalse(is_theme_creator_unlocked(rooms_dir=rdir))

            stage = InteractiveRoomStage(app_id="gimp", rooms_dir=rdir)
            prog = stage.award_bond_xp(40, reason="commission_done", enforce_exam_cap=True)
            self.assertEqual(prog["bond_xp"], 25)
            self.assertTrue(prog["capped"])
            self.assertEqual(prog["exam_gate"]["id"], "tier_1_25")

            # Passing Tier 1 lifts cap to 60 XP
            ex_res = pass_exam("gimp", "tier_1_25", rooms_dir=rdir)
            self.assertTrue(ex_res["ok"])
            self.assertEqual(ex_res["bonus_xp"], 10)
            self.assertEqual(active_xp_cap_for("gimp", rooms_dir=rdir)["threshold"], 60)

            prog2 = stage.award_bond_xp(50, reason="commission_done", enforce_exam_cap=True)
            self.assertEqual(prog2["bond_xp"], 60)
            self.assertTrue(prog2["capped"])

            # Sandbox bypasses all exam caps & unlocks Theme Studio
            set_sandbox_unlock_all(True, rooms_dir=rdir)
            self.assertIsNone(active_xp_cap_for("gimp", rooms_dir=rdir))
            self.assertTrue(is_theme_creator_unlocked(rooms_dir=rdir))
            set_sandbox_unlock_all(False, rooms_dir=rdir)
            self.assertFalse(is_theme_creator_unlocked(rooms_dir=rdir))

            # Passing Kami Tier 1 Exam permanently unlocks Figures Theme Studio
            kami_ex = pass_exam("pepako_puppet", "tier_1_25", rooms_dir=rdir)
            self.assertEqual(kami_ex["unlocked_feature"], "figures_theme_creator")
            self.assertTrue(is_theme_creator_unlocked(rooms_dir=rdir))
            exams = list_exams_for_app("pepako_puppet", current_xp=30, rooms_dir=rdir)
            self.assertTrue(exams[0]["passed"])
            self.assertEqual(exams[1]["id"], "tier_2_60")

    def test_kami_theme_studio_commission_unlocks_feature(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp)
            self.assertFalse(is_theme_creator_unlocked(rooms_dir=rdir))
            res = complete_commission("kami_theme_studio", app_id="pepako_puppet", partial=False, rooms_dir=rdir)
            self.assertTrue(res["ok"])
            self.assertEqual(res["unlocked_feature"], "figures_theme_creator")
            self.assertTrue(is_theme_creator_unlocked(rooms_dir=rdir))


class TestCustomThemesAndIrcMode(unittest.TestCase):
    def test_custom_theme_crud_and_css(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            saved = save_custom_theme(
                {
                    "id": "rainy_teal",
                    "label": "Rainy Teal",
                    "bg": "rgba(18, 30, 38, 0.94)",
                    "surface": "rgba(10, 18, 24, 0.82)",
                    "accent": "#38bdf8",
                    "text": "#f1f5f9",
                    "radius": 20,
                    "custom_css": ".companion-bubble { letter-spacing: 0.2px; }",
                },
                themes_dir=tdir,
            )
            self.assertTrue(saved["ok"])
            tid = saved["theme"]["id"]
            self.assertTrue(is_custom_theme(tid, themes_dir=tdir))
            self.assertIn(tid, list_themes(themes_dir=tdir))
            loaded = resolve_theme(tid, themes_dir=tdir)
            self.assertEqual(loaded["radius"], 20)
            css = build_gtk_theme_css(loaded)
            self.assertIn("border-radius: 20px;", css)
            self.assertIn("letter-spacing: 0.2px;", css)

            # Built-in preset cannot be deleted
            refuse = delete_custom_theme("default", themes_dir=tdir)
            self.assertFalse(refuse["ok"])
            # Custom theme deletes cleanly
            deleted = delete_custom_theme(tid, themes_dir=tdir)
            self.assertTrue(deleted["ok"])
            self.assertFalse(is_custom_theme(tid, themes_dir=tdir))

    def test_irc_line_formatting_and_css(self):
        msg = format_irc_line_parts("Kit", "Ready to browse?", timestamp_hhmm="14:05")
        self.assertEqual(msg["kind"], "msg")
        self.assertEqual(msg["plain"], "[14:05] <Kit> Ready to browse?")
        self.assertEqual(irc_nick_color("Kit"), irc_nick_color("kit"))
        self.assertEqual(irc_nick_color("You"), "#ffffff")

        act1 = format_irc_line_parts("Kami", "*folds a crisp crease*", timestamp_hhmm="14:06")
        self.assertEqual(act1["kind"], "action")
        self.assertEqual(act1["plain"], "[14:06] * Kami folds a crisp crease")

        act2 = format_irc_line_parts("Wilber", "/me dips brush in cyan", timestamp_hhmm="14:07")
        self.assertEqual(act2["kind"], "action")
        self.assertEqual(act2["plain"], "[14:07] * Wilber dips brush in cyan")

        notice = format_irc_line_parts("System", "Turn cancelled.", timestamp_hhmm="14:08")
        self.assertEqual(notice["kind"], "notice")
        self.assertEqual(notice["plain"], "[14:08] -!- Turn cancelled.")

        irc_css = build_irc_chat_css()
        self.assertIn(".figures-chat-irc", irc_css)
        self.assertIn(".figures-irc-topic", irc_css)


class TestSpeechCadenceModes(unittest.TestCase):
    def test_cadence_text_condensation_and_typewriter_triggers(self):
        sample = "Hello there, friend! Ready to build something wonderful today?"
        self.assertEqual(SPEECH_CADENCE_MODES, ("letter", "syllable", "word", "stinger"))
        self.assertEqual(apply_cadence_to_speech_text(sample, "letter"), sample)
        syl = apply_cadence_to_speech_text(sample, "syllable")
        wrd = apply_cadence_to_speech_text(sample, "word")
        stg = apply_cadence_to_speech_text(sample, "stinger")
        self.assertLess(len(syl), len(sample))
        self.assertLess(len(wrd), len(syl))
        self.assertLessEqual(len(stg.replace(" ", "").rstrip("?!")), 3)
        self.assertTrue(stg.endswith("?"))

        def _collect(cad: str):
            ctrl = TypewriterSpeechController()
            ctrl.start(sample, chars_per_sec=80.0, blip_stride=2, cadence=cad)
            hits = []
            for _ in range(300):
                ev = ctrl.tick(0.025)
                if ev["trigger_char"] is not None:
                    hits.append(ev["trigger_char"])
                if not ctrl.revealing:
                    break
            return hits

        h_let = _collect("letter")
        h_syl = _collect("syllable")
        h_wrd = _collect("word")
        h_stg = _collect("stinger")
        self.assertGreater(len(h_let), len(h_wrd))
        self.assertGreater(len(h_syl), len(h_wrd))
        self.assertLessEqual(len(h_stg), 3)
        self.assertGreaterEqual(len(h_stg), 1)

    def test_sound_engine_stinger_shorter_than_letter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            se = SoundEngine(enabled=False, cache_dir=root / "cache", rooms_dir=root / "rooms")
            text = "Welcome back to the workshop, let us make a cool little sound today!"
            _p1, d_letter, _w1, _l1 = se.play_sentence(
                "gimp", text, voice_mode="synth", voice_opts={"voice_cadence": "letter"}
            )
            _p2, d_stinger, _w2, _l2 = se.play_sentence(
                "gimp", text, voice_mode="synth", voice_opts={"voice_cadence": "stinger"}
            )
            self.assertGreater(d_letter, 0.2)
            self.assertGreater(d_stinger, 0.05)
            self.assertLess(d_stinger, d_letter)


class TestKamiRosterMetaTalk(unittest.TestCase):
    def test_roster_pulse_states_interaction_and_prompt_injection(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp)
            now = time.time()

            # Solo mode
            solo = analyze_roster_pulse(rooms_dir=rdir, base_only=True, now_ts=now)
            self.assertEqual(solo["status"], "solo")
            self.assertIn("Solo mode", format_kami_roster_pulse_snippet(rooms_dir=rdir, base_only=True))

            # Crowded dusty house
            peers = ["gimp", "krita", "inkscape", "audacity", "lmms", "firefox", "steam", "cachyos"]
            crowded = analyze_roster_pulse(rooms_dir=rdir, installed_ids=["pepako_puppet"] + peers, now_ts=now)
            self.assertEqual(crowded["status"], "crowded_dusty")
            self.assertEqual(len(crowded["dusty_ids"]), 8)

            # Lively house (>=3 active rooms)
            for pid in ("gimp", "krita", "firefox"):
                d = rdir / pid
                d.mkdir(parents=True, exist_ok=True)
                (d / "chat_history.json").write_text('[{"role":"You","text":"hi"}]', encoding="utf-8")
            lively = analyze_roster_pulse(rooms_dir=rdir, installed_ids=["pepako_puppet", "gimp", "krita", "firefox"], now_ts=now)
            self.assertEqual(lively["status"], "lively")

            # AutonomyEngine triggers kami_roster_meta dynamically
            sched = AutonomyScheduler()
            ev = sched.trigger("kami_roster_meta", "pepako_puppet", now_s=100.0, decor={}, rooms_dir=rdir, base_only=True, force=True, rng=random.Random(1))
            self.assertIsNotNone(ev)
            self.assertIn("roster_pulse", ev)
            self.assertEqual(ev["roster_pulse"]["status"], "solo")

            # Prompt injects Roster Pulse ONLY for Kami, never for Firefox
            seen_kami = {}
            seen_kit = {}

            def _cap(target):
                def _fn(*args, **kwargs):
                    target["prompt"] = str(kwargs.get("user_prompt") or (args[0] if args else ""))
                    return {"text": '{"mood":"idle","text":"ok","memory_note":"","persona_note":"","choices":[]}'}
                return _fn

            ask_companion(
                user_message="hi",
                app_id="pepako_puppet",
                config={"companion_provider": "gemini", "gemini_api_key": "fake"},
                rooms_dir=rdir,
                allow_agent_tools=False,
                chat_fn=_cap(seen_kami),
            )
            ask_companion(
                user_message="hi",
                app_id="firefox",
                config={"companion_provider": "gemini", "gemini_api_key": "fake"},
                rooms_dir=rdir,
                allow_agent_tools=False,
                chat_fn=_cap(seen_kit),
            )
            self.assertIn("Roster Pulse:", seen_kami["prompt"])
            self.assertNotIn("Roster Pulse:", seen_kit["prompt"])


if __name__ == "__main__":
    unittest.main()
