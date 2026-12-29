"""Corridor Game Night: fair Python-refereed UNO & Poker Night (Texas Hold'em) with companion banter."""

from __future__ import annotations

from collections import Counter
from itertools import combinations
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .profiles import get_profile

UNO_COLORS = ("red", "yellow", "green", "blue")
UNO_VALUES = ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "skip", "reverse", "draw2")

SUITS = ("S", "H", "D", "C")
SUIT_SYMBOLS = {"S": "♠", "H": "♥", "D": "♦", "C": "♣"}
RANK_LABELS = {
    2: "2",
    3: "3",
    4: "4",
    5: "5",
    6: "6",
    7: "7",
    8: "8",
    9: "9",
    10: "10",
    11: "J",
    12: "Q",
    13: "K",
    14: "A",
}
RANK_NAMES = {
    2: "2s",
    3: "3s",
    4: "4s",
    5: "5s",
    6: "6s",
    7: "7s",
    8: "8s",
    9: "9s",
    10: "10s",
    11: "Jacks",
    12: "Queens",
    13: "Kings",
    14: "Aces",
}

TABLE_PERSONAS: Dict[str, Dict[str, Any]] = {
    "cachyos": {
        "aggression": 0.78,
        "bluff_rate": 0.28,
        "style_label": "Aggressive Shark",
        "quips": {
            "uno_play": ["Clean commit.", "Try keeping up with Arch speed."],
            "uno_plus": ["Enjoy the extra packages. pacman -Syu your hand.", "Bloatware delivery!"],
            "uno_uno": ["UNO. Root privileges intact."],
            "uno_win": ["Benchmarked and undefeated."],
            "poker_raise": ["Raising—check your swap space.", "Pay up or fold to tty."],
            "poker_fold": ["Skipping this dependency.", "Not worth the RAM."],
            "poker_bluff": ["Confidence is 90% of kernel tuning."],
            "poker_win": ["Easy W. Maybe close a browser tab next time."],
            "banter": ["7.7 GiB usable RAM is basically a retro console anyway."],
        },
    },
    "steam": {
        "aggression": 0.58,
        "bluff_rate": 0.20,
        "style_label": "Sunny Courier",
        "quips": {
            "uno_play": ["Special delivery!", "Dropping that right on the porch!"],
            "uno_plus": ["Signed, sealed, extra cards delivered!", "Surprise bundle!"],
            "uno_uno": ["UNO! Down to one tiny parcel!"],
            "uno_win": ["Route complete! Calico cat approves!"],
            "poker_raise": ["Tossing a shiny coupon into the pot!", "Delivery Express raise!"],
            "poker_fold": ["Saving postage for the next hand."],
            "poker_bluff": ["Package might be empty, might be a banger!"],
            "poker_win": ["Tip jar's overflowing! Good game!"],
            "banter": ["Nothing beats a chill card break between backlog parcels."],
        },
    },
    "firefox": {
        "aggression": 0.45,
        "bluff_rate": 0.30,
        "style_label": "Sly Browser",
        "quips": {
            "uno_play": ["Opening another tab on the discard pile.", "Bookmarked that move."],
            "uno_plus": ["Here, have four pop-ups.", "Surprise redirect!"],
            "uno_uno": ["UNO! Only one pinned tab left."],
            "uno_win": ["Private window champion."],
            "poker_raise": ["Putting a cookie on the table.", "Let's test those pot odds."],
            "poker_fold": ["Closing this tab quietly."],
            "poker_bluff": ["Incognito poker face activated."],
            "poker_win": ["No trackers needed to read you!"],
            "banter": ["Relax—my poker face has seen way wilder browser histories."],
        },
    },
    "gimp": {
        "aggression": 0.62,
        "bluff_rate": 0.25,
        "style_label": "Chaotic Tinkerer",
        "quips": {
            "uno_play": ["Slapped that on a fresh layer.", "Qbist approved."],
            "uno_plus": ["Applying a destructive Draw filter!", "Have a stack of extra layers."],
            "uno_uno": ["UNO! Down to one flattened layer!"],
            "uno_win": ["Exported as victory.png!"],
            "poker_raise": ["Cranking contrast on this pot.", "Mask off—raising!"],
            "poker_fold": ["Ctrl+Z on that hand."],
            "poker_bluff": ["Feathered edges hide everything."],
            "poker_win": ["Saved without losing a pixel."],
            "banter": ["Don't forget to Ctrl+S your chips!"],
        },
    },
    "krita": {
        "aggression": 0.66,
        "bluff_rate": 0.22,
        "style_label": "Sharp Critic",
        "quips": {
            "uno_play": ["Strong silhouette on that card.", "Clean color harmony."],
            "uno_plus": ["Redline critique—take these cards!", "Value check!"],
            "uno_uno": ["UNO! Down to the final brushstroke."],
            "uno_win": ["Flipped the canvas and saw victory coming."],
            "poker_raise": ["Pushing the focal point higher.", "Bold stroke—raise!"],
            "poker_fold": ["Muddy values. Folding."],
            "poker_bluff": ["Confidence sells the lineart."],
            "poker_win": ["Well composed, if I say so myself."],
            "banter": ["Check your tells like you check grayscale values."],
        },
    },
    "obsidian": {
        "aggression": 0.34,
        "bluff_rate": 0.14,
        "style_label": "Calm Librarian",
        "quips": {
            "uno_play": ["Cross-referenced nicely.", "Filed under [[Discard]]."],
            "uno_plus": ["Assigning extra reading.", "A few bonus footnotes for you."],
            "uno_uno": ["UNO. One index card remains."],
            "uno_win": ["Backlinked straight to victory."],
            "poker_raise": ["The odds merit a quiet raise.", "Noted and raised."],
            "poker_fold": ["Archiving this hand gently."],
            "poker_bluff": ["Even owls keep a quiet secret."],
            "poker_win": ["A tidy outcome."],
            "banter": ["Cozy table—no orphan chips left behind."],
        },
    },
    "github_copilot": {
        "aggression": 0.50,
        "bluff_rate": 0.16,
        "style_label": "Steady Tactician",
        "quips": {
            "uno_play": ["Small clean patch.", "LGTM on the pile."],
            "uno_plus": ["Requesting extra changes!", "New review comments incoming."],
            "uno_uno": ["UNO! One commit from merge."],
            "uno_win": ["All checks green!"],
            "poker_raise": ["Shipping a confident raise.", "Let's bump the diff."],
            "poker_fold": ["Reverting before it hurts."],
            "poker_bluff": ["Looks safe enough to pass CI."],
            "poker_win": ["Merged to main with zero conflicts."],
            "banter": ["Love a low-stakes review break."],
        },
    },
    "libtas": {
        "aggression": 0.70,
        "bluff_rate": 0.18,
        "style_label": "Frame-Exact RNG",
        "quips": {
            "uno_play": ["Frame-perfect play.", "RNG manipulated cleanly."],
            "uno_plus": ["Softlock incoming!", "Adding 4 frames of pain."],
            "uno_uno": ["UNO! One frame to credits!"],
            "uno_win": ["New WR!"],
            "poker_raise": ["Saved state and raised.", "Sub-pixel edge."],
            "poker_fold": ["Loading savestate."],
            "poker_bluff": ["Totally not a desync."],
            "poker_win": ["Deterministic perfection."],
            "banter": ["Wish I could frame-advance the river card."],
        },
    },
    "pepako_puppet": {
        "aggression": 0.52,
        "bluff_rate": 0.22,
        "style_label": "Friendly Host",
        "quips": {
            "uno_play": ["Keeping the table neat!", "Right on beat."],
            "uno_plus": ["Oops—extra props for you!", "Special workbench draw!"],
            "uno_uno": ["UNO! Almost done!"],
            "uno_win": ["GG everyone! Ready for another round?"],
            "poker_raise": ["Spicing up the pot a bit!", "Let's make it interesting."],
            "poker_fold": ["Passing this one politely."],
            "poker_bluff": ["Just testing my cardboard poker face!"],
            "poker_win": ["Paper-craft luck strikes again!"],
            "banter": ["Always fun getting the crew around one table."],
        },
    },
}

_DEFAULT_PERSONA: Dict[str, Any] = {
    "aggression": 0.50,
    "bluff_rate": 0.18,
    "style_label": "Casual Player",
    "quips": {
        "uno_play": ["Your turn!", "Nice rhythm."],
        "uno_plus": ["Catch!", "Sorry, not sorry!"],
        "uno_uno": ["UNO!"],
        "uno_win": ["GG! That was cozy."],
        "poker_raise": ["Bumping the pot!", "Feeling lucky."],
        "poker_fold": ["Folding cleanly."],
        "poker_bluff": ["Maybe I have it, maybe I don't."],
        "poker_win": ["Nice hand, everyone!"],
        "banter": ["Good vibes at the table."],
    },
}


def get_table_persona(app_id: str) -> Dict[str, Any]:
    """Return card-table playstyle and zero-token banter quips for any companion."""
    clean = str(app_id or "pepako_puppet").strip().lower()
    base = TABLE_PERSONAS.get(clean, _DEFAULT_PERSONA)
    try:
        mascot_name = get_profile(clean)["mascot_name"]
    except Exception:
        mascot_name = clean.replace("_", " ").title()
    return {
        "app_id": clean,
        "name": mascot_name,
        "aggression": float(base.get("aggression", 0.5)),
        "bluff_rate": float(base.get("bluff_rate", 0.18)),
        "style_label": str(base.get("style_label") or "Casual Player"),
        "quips": dict(base.get("quips") or _DEFAULT_PERSONA["quips"]),
    }


def pick_table_banter(app_id: str, event_kind: str = "banter", rng: Optional[random.Random] = None) -> str:
    """Pick a zero-token in-character table quip."""
    persona = get_table_persona(app_id)
    quips = persona["quips"]
    pool = list(quips.get(event_kind) or quips.get("banter") or ("Nice play!",))
    r = rng if rng is not None else random.SystemRandom()
    return r.choice(pool)


def generate_llm_table_banter(
    app_id: str,
    game_summary: str,
    config: Optional[Dict[str, Any]] = None,
    rooms_dir=None,
    chat_fn=None,
) -> str:
    """Optional live 1-line table banter via companion.brain (falls back cleanly to offline quip)."""
    fallback = pick_table_banter(app_id, "banter")
    if not config and chat_fn is None:
        return fallback
    try:
        from .brain import ask_companion

        res = ask_companion(
            f"You are at a cozy casual card game break with the user. React in ONE funny short sentence (max 18 words) to: {game_summary}",
            app_id=app_id,
            config=config or {},
            mode_id="buddy",
            force_general_model=True,
            allow_memory_write=False,
            allow_agent_tools=False,
            rooms_dir=rooms_dir,
            chat_fn=chat_fn,
        )
        txt = " ".join(str((res or {}).get("text") or "").split())
        if txt and not txt.startswith("("):
            return txt[:160]
    except Exception:
        pass
    return fallback


# ---------------------------------------------------------------------------
# Corridor UNO (Standard 108-card Deck, Fair Python Referee)
# ---------------------------------------------------------------------------

def build_uno_deck(rng: Optional[random.Random] = None) -> List[Dict[str, str]]:
    """Build and shuffle a standard 108-card UNO deck."""
    deck: List[Dict[str, str]] = []
    for color in UNO_COLORS:
        deck.append({"color": color, "value": "0"})
        for val in UNO_VALUES[1:]:
            deck.append({"color": color, "value": val})
            deck.append({"color": color, "value": val})
    for _ in range(4):
        deck.append({"color": "wild", "value": "wild"})
        deck.append({"color": "wild", "value": "wild4"})
    r = rng if rng is not None else random.Random()
    r.shuffle(deck)
    return deck


def format_uno_card(card: Dict[str, str]) -> str:
    c = str(card.get("color") or "wild")
    v = str(card.get("value") or "?")
    labels = {"skip": "SKIP", "reverse": "REV", "draw2": "+2", "wild": "WILD", "wild4": "+4"}
    vl = labels.get(v, v.upper())
    return vl if c == "wild" else f"{c[0].upper()} {vl}"


class CorridorUnoGame:
    """Fair Python-refereed 2-4 player UNO game between the user (seat 0) and companions."""

    def __init__(
        self,
        player_ids: Sequence[str],
        human_name: str = "You",
        seed: Optional[int] = None,
    ):
        self.rng = random.Random(seed)
        opps = [str(x).strip().lower() for x in player_ids if str(x).strip()][:3]
        if not opps:
            opps = ["pepako_puppet"]
        self.seats: List[Dict[str, Any]] = [
            {"seat": 0, "app_id": "human", "name": human_name, "is_human": True}
        ]
        for idx, aid in enumerate(opps, start=1):
            p = get_table_persona(aid)
            self.seats.append({"seat": idx, "app_id": aid, "name": p["name"], "is_human": False})

        self.deck: List[Dict[str, str]] = build_uno_deck(self.rng)
        self.hands: List[List[Dict[str, str]]] = [[] for _ in self.seats]
        for _ in range(7):
            for s in range(len(self.seats)):
                self.hands[s].append(self._pop_deck())

        # Start discard on a non-wild number card when possible
        starter_idx = next(
            (i for i, c in enumerate(self.deck) if c["color"] != "wild" and c["value"].isdigit()),
            0,
        )
        starter = self.deck.pop(starter_idx)
        self.discard: List[Dict[str, str]] = [starter]
        self.active_color: str = starter["color"]
        self.current_seat: int = 0
        self.direction: int = 1
        self.winner_seat: Optional[int] = None
        self.turns_played: int = 0
        self.last_banter: Dict[int, str] = {}
        self.log: List[str] = [f"Game started! Top card: {format_uno_card(starter)}."]

    def _pop_deck(self) -> Dict[str, str]:
        if not self.deck:
            if len(self.discard) > 1:
                top = self.discard[-1]
                rest = self.discard[:-1]
                self.rng.shuffle(rest)
                self.deck = rest
                self.discard = [top]
            else:
                # Extreme edge fallback: mint a fresh shuffled deck
                self.deck = build_uno_deck(self.rng)
        return self.deck.pop()

    def _advance(self, steps: int = 1) -> None:
        n = len(self.seats)
        self.current_seat = (self.current_seat + self.direction * steps) % n

    def top_card(self) -> Dict[str, str]:
        return dict(self.discard[-1])

    def _is_playable(self, card: Dict[str, str]) -> bool:
        top = self.discard[-1]
        return (
            card["color"] == "wild"
            or card["color"] == self.active_color
            or card["value"] == top["value"]
        )

    def legal_indices(self, seat: int) -> List[int]:
        if self.winner_seat is not None or seat != self.current_seat:
            return []
        return [i for i, c in enumerate(self.hands[seat]) if self._is_playable(c)]

    def _best_color_for_seat(self, seat: int) -> str:
        counts = Counter(c["color"] for c in self.hands[seat] if c["color"] in UNO_COLORS)
        if not counts:
            return self.rng.choice(UNO_COLORS)
        return counts.most_common(1)[0][0]

    def play_card(
        self,
        seat: int,
        card_idx: int,
        chosen_color: Optional[str] = None,
    ) -> Dict[str, Any]:
        if self.winner_seat is not None:
            return {"ok": False, "error": "Game is already over."}
        if seat != self.current_seat:
            return {"ok": False, "error": f"Not seat {seat}'s turn (current: {self.current_seat})."}
        hand = self.hands[seat]
        if not (0 <= card_idx < len(hand)):
            return {"ok": False, "error": "Card index out of range."}
        card = hand[card_idx]
        if not self._is_playable(card):
            return {"ok": False, "error": f"{format_uno_card(card)} cannot be played on {self.active_color.upper()} {self.discard[-1]['value'].upper()}."}

        chosen = str(chosen_color or "").strip().lower()
        if card["color"] == "wild":
            if chosen not in UNO_COLORS:
                chosen = self._best_color_for_seat(seat)
            self.active_color = chosen
        else:
            self.active_color = card["color"]

        hand.pop(card_idx)
        self.discard.append(card)
        self.turns_played += 1

        seat_info = self.seats[seat]
        val = card["value"]
        n = len(self.seats)
        extra = ""
        event_kind = "uno_play"

        if val == "skip":
            next_s = (self.current_seat + self.direction) % n
            extra = f" Skips {self.seats[next_s]['name']}!"
            advance_steps = 2
        elif val == "reverse":
            if n == 2:
                extra = " Reverse acts as Skip!"
                advance_steps = 2
            else:
                self.direction *= -1
                extra = " Direction reversed!"
                advance_steps = 1
        elif val == "draw2":
            victim = (self.current_seat + self.direction) % n
            self.hands[victim].extend([self._pop_deck(), self._pop_deck()])
            extra = f" {self.seats[victim]['name']} draws 2!"
            advance_steps = 2
            event_kind = "uno_plus"
        elif val == "wild4":
            victim = (self.current_seat + self.direction) % n
            for _ in range(4):
                self.hands[victim].append(self._pop_deck())
            extra = f" Color -> {self.active_color.upper()}! {self.seats[victim]['name']} draws 4!"
            advance_steps = 2
            event_kind = "uno_plus"
        elif val == "wild":
            extra = f" Color -> {self.active_color.upper()}!"
            advance_steps = 1
        else:
            advance_steps = 1

        banter = ""
        if len(hand) == 0:
            self.winner_seat = seat
            event_kind = "uno_win"
            extra += f" {seat_info['name']} WINS!"
        elif len(hand) == 1:
            event_kind = "uno_uno"
            extra += " UNO!"

        if not seat_info["is_human"]:
            banter = pick_table_banter(seat_info["app_id"], event_kind, rng=self.rng)
            self.last_banter[seat] = banter

        msg = f"{seat_info['name']} played {format_uno_card(card)}.{extra}"
        self.log.append(msg)
        self.log = self.log[-30:]

        if self.winner_seat is None:
            self._advance(advance_steps)

        return {
            "ok": True,
            "seat": seat,
            "card": card,
            "event_kind": event_kind,
            "dramatic": event_kind in ("uno_plus", "uno_uno", "uno_win"),
            "banter": banter,
            "message": msg,
            "winner_seat": self.winner_seat,
        }

    def draw_card(self, seat: int) -> Dict[str, Any]:
        if self.winner_seat is not None:
            return {"ok": False, "error": "Game is already over."}
        if seat != self.current_seat:
            return {"ok": False, "error": f"Not seat {seat}'s turn."}
        card = self._pop_deck()
        self.hands[seat].append(card)
        self.turns_played += 1
        msg = f"{self.seats[seat]['name']} drew 1 card."
        self.log.append(msg)
        self.log = self.log[-30:]
        self._advance(1)
        return {"ok": True, "seat": seat, "card": card, "message": msg, "dramatic": False, "banter": ""}

    def step_companion_turn(self) -> Dict[str, Any]:
        if self.winner_seat is not None:
            return {"ok": False, "error": "Game is over."}
        seat = self.current_seat
        info = self.seats[seat]
        if info["is_human"]:
            return {"ok": False, "error": "Waiting for human player."}
        legal = self.legal_indices(seat)
        if not legal:
            return self.draw_card(seat)

        persona = get_table_persona(info["app_id"])
        agg = persona["aggression"]
        scored: List[Tuple[float, int]] = []
        for idx in legal:
            c = self.hands[seat][idx]
            score = 1.0
            if c["value"] in ("draw2", "skip", "reverse"):
                score += 1.5 * agg
            elif c["color"] == "wild":
                # Keep wilds if we have colored plays, unless aggressive with wild4
                if c["value"] == "wild4":
                    score += (1.2 if agg > 0.65 else -0.6)
                else:
                    score -= 0.8
            elif c["color"] == self.active_color:
                score += 0.4
            score += self.rng.random() * 0.35
            scored.append((score, idx))
        scored.sort(key=lambda t: -t[0])
        chosen_idx = scored[0][1]
        chosen_color = self._best_color_for_seat(seat) if self.hands[seat][chosen_idx]["color"] == "wild" else None
        return self.play_card(seat, chosen_idx, chosen_color=chosen_color)

    def snapshot(self) -> Dict[str, Any]:
        legal_human = set(self.legal_indices(0))
        seats_out = []
        for s in self.seats:
            idx = s["seat"]
            seats_out.append(
                {
                    **s,
                    "card_count": len(self.hands[idx]),
                    "banter": self.last_banter.get(idx, ""),
                    "style_label": "Player" if s["is_human"] else get_table_persona(s["app_id"])["style_label"],
                }
            )
        return {
            "game": "uno",
            "seats": seats_out,
            "current_seat": self.current_seat,
            "direction": self.direction,
            "top_card": self.top_card(),
            "active_color": self.active_color,
            "deck_count": len(self.deck),
            "winner_seat": self.winner_seat,
            "human_hand": [
                {**c, "index": i, "legal": (i in legal_human)}
                for i, c in enumerate(self.hands[0])
            ],
            "log": list(self.log[-10:]),
        }


# ---------------------------------------------------------------------------
# Corridor Poker Night (Mini Texas Hold'em, Fair Python Referee)
# ---------------------------------------------------------------------------

def build_poker_deck(rng: Optional[random.Random] = None) -> List[Tuple[int, str]]:
    deck = [(rank, suit) for suit in SUITS for rank in range(2, 15)]
    r = rng if rng is not None else random.Random()
    r.shuffle(deck)
    return deck


def format_card(card: Tuple[int, str]) -> str:
    rank, suit = card
    return f"{RANK_LABELS.get(rank, str(rank))}{SUIT_SYMBOLS.get(suit, suit)}"


def _straight_high(ranks_desc: Sequence[int]) -> int:
    uniq = sorted(set(ranks_desc), reverse=True)
    if len(uniq) < 5:
        return 0
    for i in range(len(uniq) - 4):
        window = uniq[i : i + 5]
        if window[0] - window[4] == 4:
            return window[0]
    # Wheel straight: A-5-4-3-2
    if {14, 5, 4, 3, 2}.issubset(set(uniq)):
        return 5
    return 0


def _eval_5(cards5: Sequence[Tuple[int, str]]) -> Tuple[Tuple[int, ...], str]:
    ranks = sorted((c[0] for c in cards5), reverse=True)
    suits = [c[1] for c in cards5]
    is_flush = len(set(suits)) == 1
    st_high = _straight_high(ranks)
    counts = Counter(ranks)
    groups = sorted(counts.items(), key=lambda kv: (-kv[1], -kv[0]))

    if is_flush and st_high:
        if st_high == 14:
            return (9, 14), "Royal Flush"
        return (8, st_high), f"Straight Flush ({RANK_LABELS[st_high]}-high)"
    if groups[0][1] == 4:
        q = groups[0][0]
        kicker = groups[1][0]
        return (7, q, kicker), f"Four of a Kind ({RANK_NAMES[q]})"
    if groups[0][1] == 3 and groups[1][1] == 2:
        t, p = groups[0][0], groups[1][0]
        return (6, t, p), f"Full House ({RANK_NAMES[t]} over {RANK_NAMES[p]})"
    if is_flush:
        return (5, *ranks), f"Flush ({RANK_LABELS[ranks[0]]}-high)"
    if st_high:
        return (4, st_high), f"Straight ({RANK_LABELS[st_high]}-high)"
    if groups[0][1] == 3:
        t = groups[0][0]
        kickers = [r for r in ranks if r != t]
        return (3, t, *kickers), f"Three of a Kind ({RANK_NAMES[t]})"
    if groups[0][1] == 2 and groups[1][1] == 2:
        hi, lo = max(groups[0][0], groups[1][0]), min(groups[0][0], groups[1][0])
        kicker = [r for r in ranks if r not in (hi, lo)][0]
        return (2, hi, lo, kicker), f"Two Pair ({RANK_NAMES[hi]} & {RANK_NAMES[lo]})"
    if groups[0][1] == 2:
        p = groups[0][0]
        kickers = [r for r in ranks if r != p]
        return (1, p, *kickers), f"Pair of {RANK_NAMES[p]}"
    return (0, *ranks), f"High Card ({RANK_LABELS[ranks[0]]})"


def evaluate_poker_hand(cards: Sequence[Tuple[int, str]]) -> Tuple[Tuple[int, ...], str]:
    """Evaluate best 5-card Texas Hold'em hand from 5-7 cards."""
    if len(cards) < 5:
        ranks = sorted((c[0] for c in cards), reverse=True)
        counts = Counter(ranks)
        if counts and counts.most_common(1)[0][1] == 2:
            p = counts.most_common(1)[0][0]
            return (1, p, *[r for r in ranks if r != p]), f"Pocket {RANK_NAMES[p]}"
        return (0, *ranks), f"High Card ({RANK_LABELS[ranks[0]] if ranks else '?'})"
    best_score: Tuple[int, ...] = (-1,)
    best_name = "High Card"
    for combo in combinations(cards, 5):
        sc, nm = _eval_5(combo)
        if sc > best_score:
            best_score = sc
            best_name = nm
    return best_score, best_name


class CorridorPokerGame:
    """Fair Python-refereed mini Texas Hold'em (Poker Night at the Inventory style)."""

    def __init__(
        self,
        player_ids: Sequence[str],
        human_name: str = "You",
        starting_chips: int = 500,
        small_blind: int = 10,
        big_blind: int = 20,
        seed: Optional[int] = None,
    ):
        self.rng = random.Random(seed)
        opps = [str(x).strip().lower() for x in player_ids if str(x).strip()][:3]
        if not opps:
            opps = ["pepako_puppet"]
        self.starting_chips = max(100, int(starting_chips))
        self.small_blind = max(1, int(small_blind))
        self.big_blind = max(self.small_blind, int(big_blind))

        self.seats: List[Dict[str, Any]] = [
            {"seat": 0, "app_id": "human", "name": human_name, "is_human": True, "chips": self.starting_chips}
        ]
        for idx, aid in enumerate(opps, start=1):
            p = get_table_persona(aid)
            self.seats.append(
                {"seat": idx, "app_id": aid, "name": p["name"], "is_human": False, "chips": self.starting_chips}
            )

        self.dealer_seat: int = -1
        self.hand_number: int = 0
        self.deck: List[Tuple[int, str]] = []
        self.hole_cards: List[List[Tuple[int, str]]] = [[] for _ in self.seats]
        self.community: List[Tuple[int, str]] = []
        self.folded: List[bool] = [False for _ in self.seats]
        self.bets_round: List[int] = [0 for _ in self.seats]
        self.acted_round: List[bool] = [False for _ in self.seats]
        self.pot: int = 0
        self.current_bet: int = 0
        self.current_seat: int = 0
        self.stage: str = "idle"
        self.last_result: str = ""
        self.last_banter: Dict[int, str] = {}
        self.log: List[str] = []
        self.start_hand()

    def _active_seats(self) -> List[int]:
        return [i for i in range(len(self.seats)) if not self.folded[i]]

    def _can_act_seats(self) -> List[int]:
        return [i for i in range(len(self.seats)) if not self.folded[i] and self.seats[i]["chips"] > 0]

    def _post_chips(self, seat: int, amount: int) -> int:
        paid = min(max(0, int(amount)), self.seats[seat]["chips"])
        self.seats[seat]["chips"] -= paid
        self.bets_round[seat] += paid
        self.pot += paid
        return paid

    def start_hand(self) -> Dict[str, Any]:
        n = len(self.seats)
        self.hand_number += 1
        self.dealer_seat = (self.dealer_seat + 1) % n
        self.deck = build_poker_deck(self.rng)
        self.community = []
        self.folded = [False for _ in self.seats]
        self.bets_round = [0 for _ in self.seats]
        self.acted_round = [False for _ in self.seats]
        self.pot = 0
        self.current_bet = 0
        self.last_result = ""
        self.last_banter = {}

        rebuy_notes = []
        self.rebuy_count = getattr(self, "rebuy_count", 0)
        for s in self.seats:
            if s["chips"] <= 0:
                s["chips"] = self.starting_chips
                self.rebuy_count += 1
                rebuy_notes.append(f"{s['name']} rebought ({self.starting_chips}).")

        self.hole_cards = [[self.deck.pop(), self.deck.pop()] for _ in range(n)]
        sb_seat = (self.dealer_seat + 1) % n if n > 2 else self.dealer_seat
        bb_seat = (self.dealer_seat + 2) % n if n > 2 else (self.dealer_seat + 1) % n
        sb_paid = self._post_chips(sb_seat, self.small_blind)
        bb_paid = self._post_chips(bb_seat, self.big_blind)
        self.current_bet = max(sb_paid, bb_paid)
        self.current_seat = (bb_seat + 1) % n
        self.stage = "preflop"

        msg = f"Hand #{self.hand_number}: blinds {sb_paid}/{bb_paid} (D={self.seats[self.dealer_seat]['name']})."
        if rebuy_notes:
            msg += " " + " ".join(rebuy_notes)
        self.log.append(msg)
        self.log = self.log[-30:]
        return {"ok": True, "hand_number": self.hand_number, "message": msg}

    def legal_actions(self, seat: int) -> Dict[str, Any]:
        if self.stage in ("showdown", "idle") or seat != self.current_seat or self.folded[seat]:
            return {
                "can_fold": False,
                "can_check": False,
                "call_amount": 0,
                "can_raise": False,
                "min_raise_by": 0,
                "max_raise_by": 0,
                "can_all_in": False,
                "all_in_amount": 0,
            }
        chips = self.seats[seat]["chips"]
        to_call = max(0, self.current_bet - self.bets_round[seat])
        call_amt = min(to_call, chips)
        remaining_after_call = chips - call_amt
        return {
            "can_fold": to_call > 0,
            "can_check": to_call == 0,
            "call_amount": call_amt,
            "can_raise": remaining_after_call >= self.big_blind,
            "min_raise_by": self.big_blind if remaining_after_call >= self.big_blind else 0,
            "max_raise_by": remaining_after_call,
            "can_all_in": bool(chips > 0),
            "all_in_amount": chips,
        }

    def _round_settled(self) -> bool:
        actable = self._can_act_seats()
        if not actable:
            return True
        if len(self._active_seats()) <= 1:
            return True
        for i in actable:
            if not self.acted_round[i]:
                return False
            if self.bets_round[i] < self.current_bet:
                return False
        return True

    def _advance_turn(self) -> None:
        n = len(self.seats)
        for _ in range(n):
            self.current_seat = (self.current_seat + 1) % n
            if not self.folded[self.current_seat] and self.seats[self.current_seat]["chips"] > 0:
                return

    def _finish_uncontested(self, winner: int) -> str:
        won = self.pot
        self.seats[winner]["chips"] += won
        self.pot = 0
        self.stage = "showdown"
        w_info = self.seats[winner]
        if not w_info["is_human"]:
            self.last_banter[winner] = pick_table_banter(w_info["app_id"], "poker_win", rng=self.rng)
        res = f"{w_info['name']} wins {won} chips (everyone else folded)!"
        self.last_result = res
        self.log.append(res)
        self.log = self.log[-30:]
        return res

    def _finish_showdown(self) -> str:
        while len(self.community) < 5:
            self.community.append(self.deck.pop())
        active = self._active_seats()
        evals = []
        for s in active:
            sc, nm = evaluate_poker_hand(self.hole_cards[s] + self.community)
            evals.append((sc, s, nm))
        evals.sort(key=lambda t: t[0], reverse=True)
        best_sc = evals[0][0]
        winners = [t for t in evals if t[0] == best_sc]
        share = self.pot // len(winners)
        rem = self.pot % len(winners)
        win_names = []
        for idx, (_sc, ws, nm) in enumerate(winners):
            payout = share + (1 if idx < rem else 0)
            self.seats[ws]["chips"] += payout
            win_names.append(f"{self.seats[ws]['name']} ({nm}, +{payout})")
            if not self.seats[ws]["is_human"]:
                self.last_banter[ws] = pick_table_banter(self.seats[ws]["app_id"], "poker_win", rng=self.rng)
        self.pot = 0
        self.stage = "showdown"
        res = "Showdown! " + " & ".join(win_names)
        self.last_result = res
        self.log.append(res)
        self.log = self.log[-30:]
        return res

    def _advance_stage(self) -> str:
        self.bets_round = [0 for _ in self.seats]
        self.acted_round = [False for _ in self.seats]
        self.current_bet = 0
        self.current_seat = self.dealer_seat
        self._advance_turn()

        if self.stage == "preflop":
            self.community.extend([self.deck.pop(), self.deck.pop(), self.deck.pop()])
            self.stage = "flop"
            msg = "Flop: " + " ".join(format_card(c) for c in self.community)
        elif self.stage == "flop":
            self.community.append(self.deck.pop())
            self.stage = "turn"
            msg = "Turn: " + " ".join(format_card(c) for c in self.community)
        elif self.stage == "turn":
            self.community.append(self.deck.pop())
            self.stage = "river"
            msg = "River: " + " ".join(format_card(c) for c in self.community)
        else:
            return self._finish_showdown()

        self.log.append(msg)
        self.log = self.log[-30:]
        if len(self._can_act_seats()) <= 1:
            return self._advance_stage()
        return msg

    def act(self, seat: int, action: str, raise_by: int = 20) -> Dict[str, Any]:
        if self.stage in ("showdown", "idle"):
            return {"ok": False, "error": "Hand is over — start the next hand."}
        if seat != self.current_seat:
            return {"ok": False, "error": f"Not seat {seat}'s turn."}
        legal = self.legal_actions(seat)
        act_name = str(action or "").strip().lower()
        info = self.seats[seat]
        event_kind = "banter"
        dramatic = False

        if act_name == "fold":
            self.folded[seat] = True
            self.acted_round[seat] = True
            msg = f"{info['name']} folded."
            event_kind = "poker_fold"
        elif act_name == "check":
            if not legal["can_check"]:
                return {"ok": False, "error": f"Cannot check — must call {legal['call_amount']} or fold."}
            self.acted_round[seat] = True
            msg = f"{info['name']} checked."
        elif act_name == "call":
            paid = self._post_chips(seat, legal["call_amount"])
            self.acted_round[seat] = True
            msg = f"{info['name']} called {paid}." if paid > 0 else f"{info['name']} checked."
        elif act_name == "raise":
            if not legal["can_raise"]:
                return {"ok": False, "error": "Not enough chips to raise."}
            r_amt = max(legal["min_raise_by"], min(int(raise_by or self.big_blind), legal["max_raise_by"]))
            total_pay = legal["call_amount"] + r_amt
            self._post_chips(seat, total_pay)
            self.current_bet = max(self.current_bet, self.bets_round[seat])
            # Re-open action for other seats
            self.acted_round = [False for _ in self.seats]
            self.acted_round[seat] = True
            msg = f"{info['name']} raised by {r_amt} (to {self.current_bet})!"
            event_kind = "poker_raise"
            dramatic = True
        elif act_name == "all_in":
            if not legal["can_all_in"]:
                return {"ok": False, "error": "No chips left to go all-in."}
            paid = self._post_chips(seat, info["chips"])
            if self.bets_round[seat] > self.current_bet:
                self.current_bet = self.bets_round[seat]
                self.acted_round = [False for _ in self.seats]
            self.acted_round[seat] = True
            msg = f"{info['name']} went ALL-IN ({paid} chips)!"
            event_kind = "poker_raise"
            dramatic = True
        else:
            return {"ok": False, "error": f"Unknown poker action: {act_name!r}"}

        banter = ""
        if not info["is_human"]:
            banter = pick_table_banter(info["app_id"], event_kind, rng=self.rng)
            self.last_banter[seat] = banter

        self.log.append(msg)
        self.log = self.log[-30:]

        active = self._active_seats()
        if len(active) == 1:
            end_msg = self._finish_uncontested(active[0])
            return {"ok": True, "action": act_name, "message": end_msg, "banter": banter, "dramatic": True, "hand_over": True}

        if self._round_settled():
            st_msg = self._advance_stage()
            hand_over = self.stage == "showdown"
            return {"ok": True, "action": act_name, "message": f"{msg} | {st_msg}", "banter": banter, "dramatic": dramatic or hand_over, "hand_over": hand_over}

        self._advance_turn()
        return {"ok": True, "action": act_name, "message": msg, "banter": banter, "dramatic": dramatic, "hand_over": False}

    def _estimate_strength(self, seat: int) -> float:
        """Fair strength estimate using ONLY seat's hole cards + visible community cards."""
        hole = self.hole_cards[seat]
        if self.stage == "preflop":
            r1, r2 = sorted((hole[0][0], hole[1][0]), reverse=True)
            suited = hole[0][1] == hole[1][1]
            if r1 == r2:
                return min(1.0, 0.58 + (r1 - 2) * 0.032)
            base = (r1 + r2) / 30.0
            if suited:
                base += 0.08
            if r1 - r2 <= 2:
                base += 0.05
            return min(0.95, base)
        score, _nm = evaluate_poker_hand(hole + self.community)
        cat = score[0]
        return min(1.0, 0.25 + cat * 0.14 + (score[1] / 50.0 if len(score) > 1 else 0.0))

    def step_companion_turn(self) -> Dict[str, Any]:
        if self.stage in ("showdown", "idle"):
            return {"ok": False, "error": "Hand is over."}
        seat = self.current_seat
        info = self.seats[seat]
        if info["is_human"]:
            return {"ok": False, "error": "Waiting for human player."}
        legal = self.legal_actions(seat)
        persona = get_table_persona(info["app_id"])
        strength = self._estimate_strength(seat)
        is_bluff = self.rng.random() < (persona["bluff_rate"] * 0.55)
        call_ratio = legal["call_amount"] / max(1.0, float(info["chips"]))

        if legal["can_raise"] and (strength > (0.80 - 0.18 * persona["aggression"]) or (is_bluff and self.current_bet <= self.big_blind)):
            r_by = self.big_blind * (2 if strength > 0.78 else 1)
            res = self.act(seat, "raise", raise_by=r_by)
            if is_bluff and res.get("ok"):
                self.last_banter[seat] = pick_table_banter(info["app_id"], "poker_bluff", rng=self.rng)
                res["banter"] = self.last_banter[seat]
            return res
        if legal["can_check"]:
            return self.act(seat, "check")
        if strength < 0.34 and call_ratio > 0.06 and not is_bluff:
            return self.act(seat, "fold")
        if strength < 0.50 and call_ratio > 0.22:
            return self.act(seat, "fold")
        return self.act(seat, "call")

    def snapshot(self, reveal_all: bool = False) -> Dict[str, Any]:
        show_all = reveal_all or self.stage == "showdown"
        seats_out = []
        for s in self.seats:
            idx = s["seat"]
            reveal = s["is_human"] or (show_all and not self.folded[idx])
            hole_disp = [format_card(c) for c in self.hole_cards[idx]] if reveal else (["??", "??"] if not self.folded[idx] else [])
            hand_lbl = ""
            if reveal and self.hole_cards[idx]:
                _sc, hand_lbl = evaluate_poker_hand(self.hole_cards[idx] + self.community)
            seats_out.append(
                {
                    **s,
                    "folded": self.folded[idx],
                    "bet_round": self.bets_round[idx],
                    "hole_cards": hole_disp,
                    "hand_label": hand_lbl,
                    "is_dealer": idx == self.dealer_seat,
                    "banter": self.last_banter.get(idx, ""),
                    "style_label": "Player" if s["is_human"] else get_table_persona(s["app_id"])["style_label"],
                }
            )
        return {
            "game": "poker",
            "hand_number": self.hand_number,
            "stage": self.stage,
            "pot": self.pot,
            "current_bet": self.current_bet,
            "current_seat": self.current_seat,
            "community": [format_card(c) for c in self.community],
            "seats": seats_out,
            "human_legal": self.legal_actions(0),
            "last_result": self.last_result,
            "log": list(self.log[-10:]),
        }
