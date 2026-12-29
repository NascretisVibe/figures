"""Clean-core tests for Corridor Game Night (UNO, Poker Night Hold'em & companion banter)."""

from __future__ import annotations

import json
from pathlib import Path
import random
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.game_night import (  # noqa: E402
    CorridorPokerGame,
    CorridorUnoGame,
    build_uno_deck,
    evaluate_poker_hand,
    generate_llm_table_banter,
    get_table_persona,
    pick_table_banter,
)


class TestCorridorUno(unittest.TestCase):
    def test_standard_108_card_deck(self):
        deck = build_uno_deck(random.Random(1))
        self.assertEqual(len(deck), 108)
        self.assertEqual(sum(1 for c in deck if c["value"] == "wild"), 4)
        self.assertEqual(sum(1 for c in deck if c["value"] == "wild4"), 4)
        self.assertEqual(sum(1 for c in deck if c["value"] == "0"), 4)

    def test_uno_special_rules_and_reshuffle(self):
        g = CorridorUnoGame(["cachyos", "steam", "firefox"], seed=42)
        g.discard = [{"color": "red", "value": "5"}]
        g.active_color = "red"
        g.current_seat = 0

        # Illegal card rejected
        g.hands[0] = [{"color": "blue", "value": "9"}, {"color": "red", "value": "skip"}]
        bad = g.play_card(0, 0)
        self.assertFalse(bad["ok"])

        # Skip jumps seat 1 -> seat 2
        res_skip = g.play_card(0, 1)
        self.assertTrue(res_skip["ok"])
        self.assertEqual(g.current_seat, 2)

        # Reverse flips direction (2 -> 1)
        g.hands[2] = [{"color": "red", "value": "reverse"}, {"color": "green", "value": "1"}]
        res_rev = g.play_card(2, 0)
        self.assertTrue(res_rev["ok"])
        self.assertEqual(g.direction, -1)
        self.assertEqual(g.current_seat, 1)

        # Draw2 gives seat 0 two cards and skips to seat 3
        before_0 = len(g.hands[0])
        g.hands[1] = [{"color": "red", "value": "draw2"}, {"color": "blue", "value": "2"}]
        res_d2 = g.play_card(1, 0)
        self.assertTrue(res_d2["ok"])
        self.assertEqual(len(g.hands[0]), before_0 + 2)
        self.assertEqual(g.current_seat, 3)

        # Wild4 sets chosen color & gives seat 2 four cards (direction is -1)
        before_2 = len(g.hands[2])
        g.hands[3] = [{"color": "wild", "value": "wild4"}, {"color": "yellow", "value": "7"}]
        res_w4 = g.play_card(3, 0, chosen_color="green")
        self.assertTrue(res_w4["ok"])
        self.assertEqual(g.active_color, "green")
        self.assertEqual(len(g.hands[2]), before_2 + 4)

        # Reshuffle kicks in seamlessly when deck is empty
        g.deck = []
        g.discard = [{"color": "blue", "value": "1"}, {"color": "blue", "value": "2"}, {"color": "green", "value": "3"}]
        popped = g._pop_deck()
        self.assertIn(popped["color"], ("blue", "green"))
        self.assertEqual(g.discard, [{"color": "green", "value": "3"}])

    def test_full_4_player_uno_finishes_cleanly(self):
        g = CorridorUnoGame(["cachyos", "steam", "obsidian"], seed=99)
        for _ in range(400):
            if g.winner_seat is not None:
                break
            if g.current_seat == 0:
                legal = g.legal_indices(0)
                if legal:
                    g.play_card(0, legal[0], chosen_color="red")
                else:
                    g.draw_card(0)
            else:
                res = g.step_companion_turn()
                self.assertTrue(res["ok"])
        self.assertIsNotNone(g.winner_seat)
        snap = g.snapshot()
        self.assertIn("human_hand", snap)
        self.assertEqual(len(snap["seats"]), 4)


class TestCorridorPokerAndBanter(unittest.TestCase):
    def test_all_10_poker_rankings_and_wheel_straights(self):
        hands = [
            ([(14, "S"), (13, "S"), (12, "S"), (11, "S"), (10, "S"), (2, "C"), (3, "D")], 9, "Royal Flush"),
            ([(5, "H"), (4, "H"), (3, "H"), (2, "H"), (14, "H"), (9, "C"), (9, "D")], 8, "Straight Flush"),
            ([(9, "S"), (9, "H"), (9, "D"), (9, "C"), (14, "S"), (2, "D"), (3, "C")], 7, "Four of a Kind"),
            ([(13, "S"), (13, "H"), (13, "D"), (7, "C"), (7, "S"), (2, "D"), (3, "C")], 6, "Full House"),
            ([(14, "D"), (10, "D"), (8, "D"), (4, "D"), (2, "D"), (13, "S"), (13, "C")], 5, "Flush"),
            ([(14, "S"), (2, "H"), (3, "D"), (4, "C"), (5, "S"), (9, "D"), (12, "C")], 4, "Straight"),
            ([(8, "S"), (8, "H"), (8, "D"), (14, "C"), (11, "S"), (2, "D"), (3, "C")], 3, "Three of a Kind"),
            ([(13, "S"), (13, "H"), (9, "D"), (9, "C"), (11, "S"), (2, "D"), (3, "C")], 2, "Two Pair"),
            ([(12, "S"), (12, "H"), (14, "D"), (10, "C"), (4, "S"), (2, "D"), (3, "C")], 1, "Pair of"),
            ([(14, "S"), (11, "H"), (9, "D"), (6, "C"), (3, "S"), (2, "D"), (4, "C")], 0, "High Card"),
        ]
        prev_sc = (99,)
        for cards, exp_cat, exp_label in hands:
            sc, lbl = evaluate_poker_hand(cards)
            self.assertEqual(sc[0], exp_cat, f"Failed for {exp_label}: got {sc} ({lbl})")
            self.assertIn(exp_label, lbl)
            self.assertLess(sc, prev_sc)
            prev_sc = sc

    def test_poker_tournament_chip_conservation_and_split_pot(self):
        g = CorridorPokerGame(["cachyos", "steam", "firefox"], starting_chips=500, seed=123)
        total_start = sum(s["chips"] for s in g.seats) + g.pot
        self.assertEqual(total_start, 2000)

        for _hand in range(6):
            for _step in range(80):
                if g.stage == "showdown":
                    break
                if g.current_seat == 0:
                    leg = g.legal_actions(0)
                    act = "check" if leg["can_check"] else "call"
                    self.assertTrue(g.act(0, act)["ok"])
                else:
                    self.assertTrue(g.step_companion_turn()["ok"])
            self.assertEqual(g.stage, "showdown")
            expected_total = 2000 + g.rebuy_count * g.starting_chips
            self.assertEqual(sum(s["chips"] for s in g.seats) + g.pot, expected_total)
            g.start_hand()

        # Verify split pot awards evenly
        g.community = [(14, "S"), (13, "H"), (12, "D"), (11, "C"), (10, "S")]
        g.hole_cards = [[(2, "C"), (3, "D")], [(2, "H"), (3, "C")], [(4, "H"), (5, "C")], [(6, "H"), (7, "C")]]
        g.folded = [False, False, True, True]
        g.pot = 200
        g.seats[0]["chips"] = 100
        g.seats[1]["chips"] = 100
        msg = g._finish_showdown()
        self.assertIn("Showdown!", msg)
        self.assertEqual(g.seats[0]["chips"], 200)
        self.assertEqual(g.seats[1]["chips"], 200)

    def test_poker_no_tofu_card_back_and_all_in(self):
        g = CorridorPokerGame(["cachyos", "steam", "firefox"], starting_chips=500, seed=7)
        snap = g.snapshot()
        # Ensure U+1F0A0 tofu card-back glyph never appears
        for s in snap["seats"][1:]:
            for hc in s.get("hole_cards") or []:
                self.assertNotEqual(hc, "🂠")
                self.assertEqual(hc, "??")
        # Advance to human turn if needed
        for _ in range(6):
            if g.current_seat == 0 or g.stage == "showdown":
                break
            g.step_companion_turn()
        self.assertEqual(g.current_seat, 0)
        leg = g.legal_actions(0)
        self.assertTrue(leg["can_all_in"])
        self.assertEqual(leg["all_in_amount"], g.seats[0]["chips"])
        res = g.act(0, "all_in")
        self.assertTrue(res["ok"])
        self.assertEqual(g.seats[0]["chips"], 0)
        self.assertIn("ALL-IN", res["message"])
        expected_total = 4 * g.starting_chips + g.rebuy_count * g.starting_chips
        self.assertEqual(sum(s["chips"] for s in g.seats) + g.pot, expected_total)

    def test_personas_and_llm_banter_fallback(self):
        p = get_table_persona("cachyos")
        self.assertEqual(p["style_label"], "Aggressive Shark")
        self.assertTrue(pick_table_banter("steam", "uno_win"))
        # Fallback works without API key
        line = generate_llm_table_banter("steam", "Won UNO!", config={}, chat_fn=None)
        self.assertTrue(isinstance(line, str) and len(line) > 0)
        # Live mocked LLM banter
        with tempfile.TemporaryDirectory() as tmp:
            def _fake_chat(**_kw):
                return {"text": json.dumps({"mood": "happy", "text": "Special delivery win!", "memory_note": "", "persona_note": "", "choices": []}), "latency_ms": 1}

            live = generate_llm_table_banter(
                "steam",
                "Won UNO!",
                config={"companion_provider": "gemini", "gemini_api_key": "fake"},
                rooms_dir=Path(tmp) / "rooms",
                chat_fn=_fake_chat,
            )
            self.assertEqual(live, "Special delivery win!")


if __name__ == "__main__":
    unittest.main()
