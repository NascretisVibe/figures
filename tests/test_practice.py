"""Unit tests for per-companion practice roadmaps, skill ranks, and GIMP drill canvas generator."""

from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.practice import (  # noqa: E402
    GIMP_MASTERY_TRACK,
    GIMP_PRACTICE_CANVASES,
    GODOT_30_DAY_TRACK,
    add_custom_challenge,
    build_practice_grade_prompt,
    compute_skill_rank,
    delete_custom_challenge,
    format_practice_context_snippet,
    generate_gimp_practice_image,
    get_track_challenges,
    load_companion_progress,
    parse_practice_grade_response,
    record_practice_grade,
    summarize_companion_progress,
    toggle_challenge_done,
)


class TestCompanionPractice(unittest.TestCase):
    def test_curricula_counts_and_godot_30_day_structure(self):
        self.assertEqual(len(GIMP_MASTERY_TRACK), 18)
        self.assertEqual(len(GODOT_30_DAY_TRACK), 30)
        tiers = {c["tier"] for c in GODOT_30_DAY_TRACK}
        self.assertEqual(tiers, {1, 2, 3, 4, 5, 6})
        ids = [c["id"] for c in GODOT_30_DAY_TRACK]
        self.assertEqual(len(ids), len(set(ids)))

        self.assertEqual(len(get_track_challenges("krita")), 6)
        self.assertEqual(len(get_track_challenges("inkscape")), 6)
        self.assertEqual(len(get_track_challenges("audacity")), 6)
        self.assertGreaterEqual(len(get_track_challenges("custom_forged_bot")), 1)

    def test_per_room_progress_custom_drills_and_gimp_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            gimp_shared = Path(tmp) / "gimp_shared_progress.json"

            # Fresh room returns empty snippet so existing prompts stay clean
            self.assertEqual(
                format_practice_context_snippet("gimp", rooms_dir=rooms_dir, gimp_progress_path=gimp_shared),
                "",
            )

            toggle_challenge_done(
                "gimp", "t1_layers", done=True, note="Done cleanly", rooms_dir=rooms_dir, gimp_progress_path=gimp_shared
            )
            self.assertTrue(gimp_shared.is_file())
            snip = format_practice_context_snippet("gimp", rooms_dir=rooms_dir, gimp_progress_path=gimp_shared)
            self.assertIn("1/18", snip)

            # Separate room for godot stays completely isolated
            added = add_custom_challenge(
                "godot",
                "Custom Boss Rush",
                "Beat 3 phases with zero damage",
                tier=6,
                hint="Practice dodge timing",
                rooms_dir=rooms_dir,
            )
            gd_doc = load_companion_progress("godot", rooms_dir=rooms_dir)
            self.assertEqual(len(gd_doc["custom_challenges"]), 1)
            self.assertEqual(len(get_track_challenges("godot", progress=gd_doc)), 31)
            self.assertTrue(delete_custom_challenge("godot", added["id"], rooms_dir=rooms_dir))
            self.assertEqual(len(load_companion_progress("godot", rooms_dir=rooms_dir)["custom_challenges"]), 0)

    def test_skill_rank_xp_grading_and_parser(self):
        self.assertEqual(compute_skill_rank(0)["rank"], "Novice")
        self.assertEqual(compute_skill_rank(120)["rank"], "Apprentice")
        self.assertEqual(compute_skill_rank(1050)["rank"], "Grandmaster")

        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            r1 = record_practice_grade(
                "krita",
                "kr_t1_thumb",
                "A",
                84,
                feedback="Clean massing; push darks slightly deeper.",
                next_task={"title": "Silhouette Push", "goal": "Create 4 readable silhouettes", "tier": 2, "hint": "Lasso tool"},
                rooms_dir=rooms_dir,
            )
            self.assertEqual(r1["rank"]["xp"], 75)
            self.assertIn("kr_t1_thumb", r1["progress"]["completed"])
            self.assertEqual(r1["progress"]["active_drill"]["title"], "Silhouette Push")

            r2 = record_practice_grade("krita", "kr_t2_alpha", "S", 95, rooms_dir=rooms_dir)
            self.assertEqual(r2["rank"]["rank"], "Apprentice")
            summ = summarize_companion_progress("krita", rooms_dir=rooms_dir)
            self.assertEqual(summ["completed_count"], 2)

        prompt = build_practice_grade_prompt("gimp", summ, active_challenge={"title": "Demo", "goal": "Fix mud"})
        self.assertIn("don't sugarcoat", prompt)
        parsed = parse_practice_grade_response(
            '```json\n{"grade":"A","score":88,"feedback":"Sharp contrast.","next_task":{"title":"Rim Light","goal":"Add thin cool rim","tier":3,"hint":"Soft Light"}}\n```'
        )
        self.assertEqual(parsed["grade"], "A")
        self.assertEqual(parsed["score"], 88)
        self.assertEqual(parsed["next_task"]["title"], "Rim Light")

        fallback = parse_practice_grade_response("Grade: C — flat midtones, try pushing Curves.")
        self.assertEqual(fallback["grade"], "C")

    def test_generate_all_gimp_practice_canvases(self):
        with tempfile.TemporaryDirectory() as tmp:
            for preset_id, _label, _desc in GIMP_PRACTICE_CANVASES:
                out = generate_gimp_practice_image(preset_id, out_path=Path(tmp) / f"{preset_id}.png", size=(160, 120))
                self.assertTrue(out.is_file())
                with Image.open(out) as im:
                    self.assertEqual(im.size, (160, 120))


if __name__ == "__main__":
    unittest.main()
