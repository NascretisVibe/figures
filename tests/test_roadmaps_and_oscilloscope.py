"""Clean-repo-safe tests for App-Fit roadmaps, post-grad tiers, prestige ranks, and Oscilloscope CRT engine."""

from __future__ import annotations

import math
from pathlib import Path
import random
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED = REPO_ROOT / "shared"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

from ai_lab.pngtuber import PngTuberStateMachine  # noqa: E402
from ai_lab.sprite_engines import (  # noqa: E402
    OscilloscopeCrtEngine,
    compute_trace_points,
    create_sprite_engine,
)
from companion.agent_tools import execute_agent_tool, get_gemini_tool_declarations  # noqa: E402
from companion.bridge_setup import resolve_bridge_script_cmd  # noqa: E402
from companion.engine_settings import get_engine_settings_schema, resolve_engine_params  # noqa: E402
from companion.practice import (  # noqa: E402
    GIMP_MASTERY_TRACK,
    POST_GRAD_CURRICULA,
    append_generated_tier_challenges,
    build_next_tier_prompt,
    compute_skill_rank,
    format_practice_context_snippet,
    generate_offline_next_tier,
    get_practice_mode,
    get_practice_mode_label,
    get_track_challenges,
    load_companion_progress,
    parse_next_tier_response,
    set_post_grad_unlocked,
    summarize_companion_progress,
    toggle_challenge_done,
)


class TestAppFitRoadmapsAndPrestige(unittest.TestCase):
    def test_practice_modes_and_labels(self):
        for craft_id in ("gimp", "krita", "inkscape", "audacity", "godot", "pepako_puppet", "my_custom_bot"):
            self.assertEqual(get_practice_mode(craft_id), "craft")
            self.assertEqual(get_practice_mode_label("craft"), "Practice & Roadmap...")
        for quest_id in ("antigravity_tan", "kde_konqi", "kde_kori", "kde_katie", "cachyos", "firefox"):
            self.assertEqual(get_practice_mode(quest_id), "quests")
            self.assertEqual(get_practice_mode_label("quests"), "Workflow Quests...")
        for hidden_id in ("antigravity", "antigravity_neon_agent", "antigravity_helium", "antigravity_opus", "neon"):
            self.assertEqual(get_practice_mode(hidden_id), "hidden")
            self.assertEqual(get_practice_mode_label("hidden"), "")

    def test_quest_tracks_and_post_grad_unlock(self):
        self.assertGreaterEqual(len(get_track_challenges("antigravity_tan")), 5)
        self.assertGreaterEqual(len(get_track_challenges("kde_kori")), 5)
        self.assertGreaterEqual(len(get_track_challenges("cachyos")), 5)
        self.assertGreaterEqual(len(get_track_challenges("firefox")), 5)

        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            gimp_shared = Path(tmp) / "gimp_shared.json"

            # Default keeps exact base track counts intact
            self.assertEqual(len(get_track_challenges("krita")), 6)
            self.assertEqual(len(get_track_challenges("gimp")), 18)

            # Explicit toggle unlocks post-grad Studio tiers
            set_post_grad_unlocked("krita", True, rooms_dir=rooms_dir)
            kr_doc = load_companion_progress("krita", rooms_dir=rooms_dir)
            self.assertEqual(
                len(get_track_challenges("krita", progress=kr_doc)),
                6 + len(POST_GRAD_CURRICULA["krita"]),
            )

            # Auto-unlock when all 18 GIMP base drills are completed
            for ch in GIMP_MASTERY_TRACK:
                toggle_challenge_done("gimp", ch["id"], True, rooms_dir=rooms_dir, gimp_progress_path=gimp_shared)
            g_summ = summarize_companion_progress("gimp", rooms_dir=rooms_dir, gimp_progress_path=gimp_shared)
            self.assertTrue(g_summ["base_completed"])
            self.assertTrue(g_summ["post_grad_unlocked"])
            self.assertEqual(g_summ["total_count"], 18 + len(POST_GRAD_CURRICULA["gimp"]))
            self.assertEqual(g_summ["highest_tier"], 8)

            # Hidden persona context snippet is always empty
            self.assertEqual(format_practice_context_snippet("antigravity_neon_agent", rooms_dir=rooms_dir), "")

    def test_prestige_ranks_and_uncapped_next_tier_generation(self):
        self.assertEqual(compute_skill_rank(1050)["rank"], "Grandmaster")
        self.assertEqual(compute_skill_rank(1050)["next_xp"], 1400)
        self.assertEqual(compute_skill_rank(1400)["rank"], "Grandmaster I")
        self.assertEqual(compute_skill_rank(1400)["tier"], 7)
        self.assertEqual(compute_skill_rank(1900)["rank"], "Grandmaster II")
        self.assertEqual(compute_skill_rank(2900)["rank"], "Grandmaster IV")

        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            prompt = build_next_tier_prompt(
                "audacity",
                {"mode": "craft", "rank": "Grandmaster I", "xp": 1450},
                completed_titles=["Clean Noise Reduction"],
                next_tier=9,
            )
            self.assertIn("Tier 9", prompt)
            parsed = parse_next_tier_response(
                '```json\n{"drills":[{"title":"Dynamic Tape Loop","goal":"Build a stereo loop","hint":"Delay+Sat","tier":9}]}\n```',
                default_tier=9,
            )
            self.assertEqual(len(parsed), 1)
            self.assertEqual(parsed[0]["tier"], 9)

            offline = generate_offline_next_tier("audacity", 9, existing_titles=["Tier 9: One-Mic Dramatic Scene"])
            self.assertEqual(len(offline), 3)
            added = append_generated_tier_challenges("audacity", offline, tier=9, rooms_dir=rooms_dir)
            self.assertEqual(len(added), 3)
            # Duplicate push adds zero
            self.assertEqual(len(append_generated_tier_challenges("audacity", offline, tier=9, rooms_dir=rooms_dir)), 0)

            doc = load_companion_progress("audacity", rooms_dir=rooms_dir)
            self.assertEqual(max(c["tier"] for c in get_track_challenges("audacity", progress=doc)), 9)

            # Agent tool exposure & execution
            hidden_tools = [d["name"] for d in get_gemini_tool_declarations("antigravity_neon_agent")]
            self.assertNotIn("propose_next_tier_drills", hidden_tools)
            gimp_tools = [d["name"] for d in get_gemini_tool_declarations("gimp")]
            self.assertIn("propose_next_tier_drills", gimp_tools)
            res = execute_agent_tool(
                "propose_next_tier_drills",
                {"tier": 10, "drills": [{"title": "Tier 10 Hero", "goal": "Ship it"}]},
                app_id="gimp",
                rooms_dir=rooms_dir,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["added_count"], 1)

    def test_bridge_script_cmd_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            kde_dir = root / "bridges" / "kde"
            aud_dir = root / "bridges" / "audacity"
            kde_dir.mkdir(parents=True)
            aud_dir.mkdir(parents=True)
            (kde_dir / "figures_kde_bridge.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            (aud_dir / "figures_audacity_bridge.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")

            kde_cmd = resolve_bridge_script_cmd("kde_kori", repo_root=root, home=home, once=True, port=18421)
            self.assertIsNotNone(kde_cmd)
            self.assertIn("--app", kde_cmd)
            self.assertIn("all", kde_cmd)
            self.assertIn("--once", kde_cmd)
            self.assertIn("18421", kde_cmd)

            aud_cmd = resolve_bridge_script_cmd("audacity", repo_root=root, home=home, once=False, port=18422)
            self.assertIsNotNone(aud_cmd)
            self.assertNotIn("--once", aud_cmd)
            self.assertIn("18422", aud_cmd)

            self.assertIsNone(resolve_bridge_script_cmd("firefox", repo_root=root, home=home))


class TestOscilloscopeCrtEngine(unittest.TestCase):
    def test_registration_schema_and_trace_modes(self):
        eng = create_sprite_engine("oscilloscope_crt")
        self.assertIsInstance(eng, OscilloscopeCrtEngine)
        self.assertTrue(eng.renders_procedural)
        self.assertFalse(eng.uses_rig)

        schema = get_engine_settings_schema("motion", "oscilloscope_crt")
        keys = {f["key"] for f in schema["fields"]}
        self.assertEqual(keys, {"phosphor_theme", "trace_mode", "bezel_style", "glow_intensity", "scanlines", "show_grid"})
        params = resolve_engine_params("motion", "oscilloscope_crt", {"oscilloscope_crt": {"phosphor_theme": "amber", "glow_intensity": 9.9}})
        self.assertEqual(params["phosphor_theme"], "amber")
        self.assertLessEqual(params["glow_intensity"], 1.8)
        eng.configure(params)

        for mood in ("idle", "talk", "thinking", "happy", "alert", "sleepy", "asleep"):
            for mode in ("waveform", "lissajous"):
                pts = compute_trace_points(1.2, mood=mood, talking=(mood == "talk"), mode=mode, count=48)
                self.assertEqual(len(pts), 48)
                for nx, ny in pts:
                    self.assertFalse(math.isnan(nx) or math.isnan(ny))
                    self.assertGreaterEqual(nx, -1.0)
                    self.assertLessEqual(nx, 1.0)
                    self.assertGreaterEqual(ny, -1.0)
                    self.assertLessEqual(ny, 1.0)

        sm = PngTuberStateMachine(rng=random.Random(7))
        sm.set_mood("thinking")
        sm.say("Testing waveform!", duration_s=1.0)
        eng.poke()
        eng.set_look_target(0.4, -0.2)
        eng.step(0.05, sm)
        self.assertGreater(eng.talk_env, 0.0)
        self.assertGreater(eng.poke_impulse, 0.0)

    def test_cairo_offscreen_render_produces_pixels(self):
        import cairo

        eng = OscilloscopeCrtEngine()
        sm = PngTuberStateMachine(rng=random.Random(5))
        for mood, bezel in (("idle", "crt_chassis"), ("asleep", "floating_glass"), ("alert", "minimal")):
            sm.set_mood(mood)
            eng.configure({"bezel_style": bezel, "trace_mode": "auto_mood"})
            eng.step(0.08, sm)
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 240, 240)
            cr = cairo.Context(surf)
            eng.draw_procedural(cr, sm, 120.0, 224.0, 220.0, 220.0)
            surf.flush()
            self.assertTrue(any(surf.get_data()), f"Expected rendered pixels for mood={mood} bezel={bezel}")


if __name__ == "__main__":
    unittest.main()
