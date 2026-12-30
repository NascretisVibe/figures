"""Clean-core unit tests for Corridor Chronicle, Bonds, Architect Family Skits, Commissions & Gifts."""

from __future__ import annotations

from pathlib import Path
import random
import tempfile
import unittest

from companion.brain import ask_companion
from companion.commissions import (
    FULL_COMMISSION_XP,
    PARTIAL_CREDIT_XP,
    complete_commission,
    list_commissions,
    load_player_sanctuary,
    reset_commission,
    set_sandbox_unlock_all,
    toggle_sanctuary_gift,
)
from companion.corridor import (
    ARCHITECT_FAMILY_SKITS,
    append_corridor_chronicle,
    format_corridor_bonds_snippet,
    load_companion_relationships,
    load_corridor_chronicle,
    pick_architect_family_skit,
    post_passing_handoff,
    record_companion_relationship_event,
    record_game_night_outcome,
    run_architect_family_moment,
)
from companion.decor import FURNITURE_CATALOG, get_unlocked_room_items
from companion.interactions import BUILTIN_INTERACTIONS
from companion.room_stage import InteractiveRoomStage


class TestCorridorChronicleAndBonds(unittest.TestCase):
    def test_chronicle_append_cap_and_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp)
            for i in range(8):
                append_corridor_chronicle(
                    "banter",
                    ["gimp", "krita"],
                    f"Moment #{i}",
                    rooms_dir=rdir,
                    max_entries=5,
                )
            items = load_corridor_chronicle(rooms_dir=rdir, limit=20)
            self.assertEqual(len(items), 5)
            self.assertEqual([e["summary"] for e in items], [f"Moment #{i}" for i in range(3, 8)])

    def test_relationships_vibes_and_game_night(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp)
            # Two close games -> friendly_rivals
            record_game_night_outcome("uno", ["firefox", "cachyos"], "Kit", winner_app_id="firefox", rooms_dir=rdir)
            record_game_night_outcome("poker", ["firefox", "cachyos"], "CachyOS-tan", winner_app_id="cachyos", rooms_dir=rdir)
            rels = load_companion_relationships(rooms_dir=rdir)
            rec = rels["cachyos::firefox"]
            self.assertEqual(rec["games_together"], 2)
            self.assertEqual(rec["wins_a"], 1)
            self.assertEqual(rec["wins_b"], 1)
            self.assertEqual(rec["vibe"], "friendly_rivals")

            # Push score >= 10 with visits/handoffs (unbalanced wins) -> besties
            record_companion_relationship_event("gimp", "krita", "visit", summary="Dropped by", rooms_dir=rdir)
            record_companion_relationship_event("gimp", "krita", "visit", summary="Tea break", rooms_dir=rdir)
            record_companion_relationship_event("gimp", "krita", "visit", summary="Mask review", rooms_dir=rdir)
            record_companion_relationship_event("gimp", "krita", "handoff", summary="Passed PSD", rooms_dir=rdir)
            record_companion_relationship_event("gimp", "krita", "handoff", summary="Passed brush", rooms_dir=rdir)
            record_companion_relationship_event("gimp", "krita", "banter", summary="Nice flip!", rooms_dir=rdir)
            record_companion_relationship_event("gimp", "krita", "banter", summary="Always!", rooms_dir=rdir)
            rels = load_companion_relationships(rooms_dir=rdir)
            self.assertEqual(rels["gimp::krita"]["vibe"], "besties")

            # Passing handoff writes chronicle & relationship
            res = post_passing_handoff("lmms", "audacity", rooms_dir=rdir)
            self.assertTrue(res.get("ok"))
            rels = load_companion_relationships(rooms_dir=rdir)
            self.assertEqual(rels["audacity::lmms"]["handoffs"], 1)

    def test_architect_family_skits_and_interaction(self):
        self.assertGreaterEqual(len(ARCHITECT_FAMILY_SKITS), 4)
        self.assertIsNone(pick_architect_family_skit("gimp", "krita"))
        skit = pick_architect_family_skit("pepako_puppet", "antigravity_neon", rng=random.Random(1))
        self.assertIsNotNone(skit)
        self.assertGreaterEqual(len(skit), 2)

        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp)
            res = run_architect_family_moment(rooms_dir=rdir, rng=random.Random(2))
            self.assertTrue(res["ok"])
            self.assertTrue(res["lines"])
            chron = load_corridor_chronicle(rooms_dir=rdir)
            self.assertEqual(chron[-1]["kind"], "family_skit")
            rels = load_companion_relationships(rooms_dir=rdir)
            self.assertTrue(any(r["vibe"] == "proud_parents" for r in rels.values()))

        ids = {it["id"] for it in BUILTIN_INTERACTIONS}
        self.assertIn("kami_parent_note", ids)
        note_it = next(it for it in BUILTIN_INTERACTIONS if it["id"] == "kami_parent_note")
        self.assertFalse(note_it["intrusive"])
        self.assertEqual(note_it["app_ids"], ["pepako_puppet"])

    def test_bonds_snippet_injected_into_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp)
            self.assertEqual(format_corridor_bonds_snippet("firefox", rooms_dir=rdir), "")
            record_game_night_outcome("uno", ["firefox", "steam"], "Kit", winner_app_id="firefox", rooms_dir=rdir)
            snip = format_corridor_bonds_snippet("firefox", rooms_dir=rdir)
            self.assertIn("Delivery Girl", snip)
            self.assertIn("UNO", snip)
            captured = {}

            def _fake_chat(*args, **kwargs):
                captured["args"] = args
                captured["kwargs"] = kwargs
                return {"text": '{"mood":"happy","text":"Nice round!","memory_note":"","persona_note":"","choices":[]}'}

            ask_companion(
                user_message="hi",
                app_id="firefox",
                config={"companion_provider": "gemini", "gemini_api_key": "fake"},
                rooms_dir=rdir,
                allow_agent_tools=False,
                chat_fn=_fake_chat,
            )
            prompt_txt = str(captured.get("kwargs", {}).get("user_prompt") or "")
            if not prompt_txt:
                prompt_txt = " ".join(str(a) for a in captured.get("args", ()))
            self.assertIn("Corridor Bonds:", prompt_txt)
            self.assertIn("Delivery Girl", prompt_txt)


class TestCommissionsGiftsAndSanctuary(unittest.TestCase):
    def test_clickable_furniture_catalog_entries(self):
        by_id = {f["id"]: f for f in FURNITURE_CATALOG}
        for fid, target in (
            ("corridor_card_table", "game_night"),
            ("commission_board", "commissions"),
            ("architect_blueprint_scroll", "commissions"),
        ):
            self.assertIn(fid, by_id)
            act = by_id[fid].get("default_action") or {}
            self.assertEqual(act.get("kind"), "open_dialog")
            self.assertEqual(act.get("target"), target)
        self.assertTrue(by_id["architect_blueprint_scroll"].get("gift_only"))

    def test_partial_full_reset_and_sandbox_unlock(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp)
            # Gift-only item locked at 0 XP
            base_u = get_unlocked_room_items(0)
            self.assertNotIn("architect_blueprint_scroll", base_u["furniture"])
            self.assertNotIn("corridor_card_table", base_u["furniture"])
            self.assertIn("commission_board", base_u["furniture"])

            # Partial credit gives +5 XP, keeps commission open, increments partial_checkins
            p_res = complete_commission("kami_architect_blueprint", app_id="pepako_puppet", partial=True, rooms_dir=rdir)
            self.assertTrue(p_res["ok"])
            self.assertEqual(p_res["xp_awarded"], PARTIAL_CREDIT_XP)
            sanc = load_player_sanctuary(rooms_dir=rdir)
            self.assertEqual(sanc["partial_checkins"], 1)
            self.assertNotIn("kami_architect_blueprint", sanc["completed_commissions"])

            # Full completion awards +15 XP, unlocks gift_prop_id, logs chronicle
            f_res = complete_commission("kami_architect_blueprint", app_id="pepako_puppet", partial=False, rooms_dir=rdir)
            self.assertTrue(f_res["ok"])
            self.assertEqual(f_res["xp_awarded"], FULL_COMMISSION_XP)
            self.assertEqual(f_res["unlocked_gift"], "architect_blueprint_scroll")
            sanc = load_player_sanctuary(rooms_dir=rdir)
            self.assertIn("architect_blueprint_scroll", sanc["unlocked_gifts"])
            self.assertIn("architect_blueprint_scroll", sanc["placed_gifts"])

            # Idempotent second claim gives 0 XP
            again = complete_commission("kami_architect_blueprint", app_id="pepako_puppet", partial=False, rooms_dir=rdir)
            self.assertTrue(again["already_completed"])
            self.assertEqual(again["xp_awarded"], 0)

            # Toggle shelf placement
            toggle_sanctuary_gift("architect_blueprint_scroll", False, rooms_dir=rdir)
            self.assertNotIn("architect_blueprint_scroll", load_player_sanctuary(rooms_dir=rdir)["placed_gifts"])

            # Reset keeps unlocked gift
            reset_commission("kami_architect_blueprint", rooms_dir=rdir)
            sanc = load_player_sanctuary(rooms_dir=rdir)
            self.assertNotIn("kami_architect_blueprint", sanc["completed_commissions"])
            self.assertIn("architect_blueprint_scroll", sanc["unlocked_gifts"])

            # RoomStage renders gift-unlocked prop even at 0 XP
            stage = InteractiveRoomStage(app_id="pepako_puppet", rooms_dir=rdir)
            stage.enabled = True
            stage.bond_xp = 0
            stage.back_decor_ids = ["architect_blueprint_scroll"]
            plan = stage.compute_room_plan(340, 290, 170, 278, 180, 190)
            self.assertIn("architect_blueprint_scroll", [b["id"] for b in plan["back_furniture"]])

            # Sandbox unlock-all unlocks everything including high-XP wallpapers
            set_sandbox_unlock_all(True, rooms_dir=rdir)
            all_u = get_unlocked_room_items(0, sandbox_unlock_all=True)
            self.assertIn("pixel_arcade", all_u["wallpapers"])
            self.assertIn("rank_trophy", all_u["furniture"])

            # list_commissions filters by app + includes universal fallback
            kami_reqs = list_commissions("pepako_puppet", rooms_dir=rdir)
            self.assertTrue(any(r["id"] == "kami_architect_blueprint" for r in kami_reqs))
            self.assertTrue(any(r["app_id"] == "*" for r in kami_reqs))


if __name__ == "__main__":
    unittest.main()
