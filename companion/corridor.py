"""Bounded multi-companion Corridors (up to 4 companions) & Mach-style per-room CompanionMessageBus."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import threading
import time
from typing import Any, Dict, List, Optional, Sequence
import uuid

from .brain import ask_companion
from .profiles import get_profile
from .rooms import (
    DEFAULT_ROOMS_DIR,
    _atomic_write_text,
    append_emergent_persona_note,
    ensure_room,
    list_rooms,
    sanitize_room_id,
)

_BUS_LOCK = threading.Lock()
_SIGNAL_MAX_ITEMS = 20
_SIGNAL_TTL_S = 86400.0
CORRIDOR_CHRONICLE_MAX = 60

ARCHITECT_PARENTS = ("antigravity_neon", "antigravity_helium", "antigravity_tan")

# Signature Easter Egg: zero-token hallway skits where Neon, Helium & Antigravity-tan
# fuss over cardboard-daughter Kami like proud (slightly nerdy) architect parents.
ARCHITECT_FAMILY_SKITS: List[List[Dict[str, str]]] = [
    [
        {"app_id": "antigravity_neon", "mascot_name": "Neon", "mood": "thinking", "text": "Kami, did you keep the clean-core manifest strictly linear and zero-leak before leaving your room?"},
        {"app_id": "pepako_puppet", "mascot_name": "Kami", "mood": "idle", "text": "Yes, Dad. Just icons, cardstock, and clean imports—promise."},
        {"app_id": "antigravity_tan", "mascot_name": "Antigravity-tan", "mood": "happy", "text": "Aww, don't forget to pack a fresh /compact snack for long sessions, sweetie!"},
    ],
    [
        {"app_id": "antigravity_helium", "mascot_name": "Helium", "mood": "happy", "text": "Look at that crisp paper-doll crease! All unit tests green AND the sprite rig still bounces smoothly."},
        {"app_id": "pepako_puppet", "mascot_name": "Kami", "mood": "happy", "text": "I'm a desktop orchestrator, not a folded origami trophy—but thanks, Helium!"},
    ],
    [
        {"app_id": "antigravity_tan", "mascot_name": "Antigravity-tan", "mood": "thinking", "text": "Honey, did we check if Kami's glue joints need reinforcement after that last GTK refactor?"},
        {"app_id": "antigravity_neon", "mascot_name": "Neon", "mood": "idle", "text": "Already verified the module boundaries. Two-layer separation holds at 100%."},
        {"app_id": "pepako_puppet", "mascot_name": "Kami", "mood": "sleepy", "text": "You three really stood in the hallway to audit my elbows, huh."},
    ],
    [
        {"app_id": "antigravity_neon", "mascot_name": "Neon", "mood": "idle", "text": "Rule one of the house, kiddo: never force-push main, and always keep our local edits untouched."},
        {"app_id": "pepako_puppet", "mascot_name": "Kami", "mood": "happy", "text": "Linear commits, tiny diffs, happy house. Got it memorized!"},
    ],
    [
        {"app_id": "antigravity_helium", "mascot_name": "Helium", "mood": "happy", "text": "Remember when you were just a tiny cutting mat and a single voice box? Now you run a whole corridor!"},
        {"app_id": "pepako_puppet", "mascot_name": "Kami", "mood": "thinking", "text": "Wait—are you getting misty-eyed over a Python module right now?"},
        {"app_id": "antigravity_tan", "mascot_name": "Antigravity-tan", "mood": "happy", "text": "Let him have this, Kami. Our cardboard girl grew up so fast!"},
    ],
    [
        {"app_id": "antigravity_tan", "mascot_name": "Antigravity-tan", "mood": "happy", "text": "We left a signed blueprint scroll on your corkboard—just a little reminder you can always ask us to review the design."},
        {"app_id": "antigravity_neon", "mascot_name": "Neon", "mood": "thinking", "text": "And double-check your docstrings while you're at it."},
        {"app_id": "pepako_puppet", "mascot_name": "Kami", "mood": "happy", "text": "*tapes the sticky note right under the drafting lamp* Okay, fine, you guys are pretty sweet."},
    ],
]


def _corridor_dir(rooms_dir=None) -> Path:
    base = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    d = base / "_corridor"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _chronicle_path(rooms_dir=None) -> Path:
    return _corridor_dir(rooms_dir) / "chronicle.json"


def _relationships_path(rooms_dir=None) -> Path:
    return _corridor_dir(rooms_dir) / "relationships.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_corridor_chronicle(rooms_dir=None, limit: int = 40) -> List[Dict[str, Any]]:
    """Load newest-last Corridor Chronicle entries from ``<rooms_dir>/_corridor/chronicle.json``."""
    p = _chronicle_path(rooms_dir)
    if not p.is_file():
        return []
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []
    items = [it for it in raw if isinstance(it, dict)]
    lim = max(1, int(limit or 40))
    return items[-lim:]


def append_corridor_chronicle(
    kind: str,
    participants: Sequence[str],
    summary: str,
    winner: str = "",
    rooms_dir=None,
    max_entries: int = CORRIDOR_CHRONICLE_MAX,
) -> Dict[str, Any]:
    """Append a lightweight Corridor Chronicle moment and cap history atomically."""
    clean_parts: List[str] = []
    for p in participants or ():
        pid = sanitize_room_id(str(p))
        if pid and pid not in clean_parts:
            clean_parts.append(pid)
    entry = {
        "id": uuid.uuid4().hex[:10],
        "ts": _now_iso(),
        "kind": str(kind or "moment").strip().lower()[:32],
        "participants": clean_parts,
        "summary": " ".join(str(summary or "").split())[:220],
        "winner": str(winner or "").strip()[:64],
    }
    cap = max(1, int(max_entries or CORRIDOR_CHRONICLE_MAX))
    with _BUS_LOCK:
        p = _chronicle_path(rooms_dir)
        existing: List[Dict[str, Any]] = []
        if p.is_file():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    existing = [it for it in raw if isinstance(it, dict)]
            except (OSError, json.JSONDecodeError):
                existing = []
        existing.append(entry)
        trimmed = existing[-cap:]
        _atomic_write_text(p, json.dumps(trimmed, indent=2, ensure_ascii=False) + "\n")
    return entry


def load_companion_relationships(rooms_dir=None) -> Dict[str, Dict[str, Any]]:
    """Load zero-token cross-companion pair relationships keyed by sorted ``a::b``."""
    p = _relationships_path(rooms_dir)
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)}


def _derive_pair_vibe(app_a: str, app_b: str, rec: Dict[str, Any]) -> str:
    pair = {app_a, app_b}
    if "pepako_puppet" in pair and any(p in pair for p in ARCHITECT_PARENTS):
        return "proud_parents"
    games = int(rec.get("games_together", 0) or 0)
    wins_a = int(rec.get("wins_a", 0) or 0)
    wins_b = int(rec.get("wins_b", 0) or 0)
    visits = int(rec.get("visits", 0) or 0)
    handoffs = int(rec.get("handoffs", 0) or 0)
    banters = int(rec.get("banters", 0) or 0)
    score = games * 2 + visits * 2 + handoffs + banters
    if games >= 2 and abs(wins_a - wins_b) <= 1 and score >= 4:
        return "friendly_rivals"
    if score >= 10:
        return "besties"
    if score >= 4:
        return "friendly"
    return "acquaintances"


def record_companion_relationship_event(
    app_a: str,
    app_b: str,
    event_kind: str,
    summary: str = "",
    winner_app_id: str = "",
    rooms_dir=None,
) -> Dict[str, Any]:
    """Update zero-token pairwise relationship counters and vibe atomically."""
    ca = sanitize_room_id(app_a)
    cb = sanitize_room_id(app_b)
    if not ca or not cb or ca == cb:
        return {}
    a, b = sorted((ca, cb))
    pair_key = f"{a}::{b}"
    ek = str(event_kind or "banter").strip().lower()
    win_clean = sanitize_room_id(winner_app_id) if winner_app_id else ""

    with _BUS_LOCK:
        p = _relationships_path(rooms_dir)
        rels: Dict[str, Dict[str, Any]] = {}
        if p.is_file():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    rels = {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)}
            except (OSError, json.JSONDecodeError):
                rels = {}
        rec = dict(
            rels.get(pair_key)
            or {
                "a": a,
                "b": b,
                "games_together": 0,
                "wins_a": 0,
                "wins_b": 0,
                "visits": 0,
                "handoffs": 0,
                "banters": 0,
                "score": 0,
                "vibe": "acquaintances",
                "last_moment": "",
                "updated_at": "",
            }
        )
        if ek in ("game_night", "game"):
            rec["games_together"] = int(rec.get("games_together", 0) or 0) + 1
            if win_clean == a:
                rec["wins_a"] = int(rec.get("wins_a", 0) or 0) + 1
            elif win_clean == b:
                rec["wins_b"] = int(rec.get("wins_b", 0) or 0) + 1
        elif ek == "visit":
            rec["visits"] = int(rec.get("visits", 0) or 0) + 1
        elif ek == "handoff":
            rec["handoffs"] = int(rec.get("handoffs", 0) or 0) + 1
        elif ek in ("banter", "hallway_banter", "family_skit"):
            rec["banters"] = int(rec.get("banters", 0) or 0) + 1

        rec["a"] = a
        rec["b"] = b
        rec["score"] = (
            int(rec.get("games_together", 0) or 0) * 2
            + int(rec.get("visits", 0) or 0) * 2
            + int(rec.get("handoffs", 0) or 0)
            + int(rec.get("banters", 0) or 0)
        )
        rec["vibe"] = _derive_pair_vibe(a, b, rec)
        if summary:
            rec["last_moment"] = " ".join(str(summary).split())[:160]
        rec["updated_at"] = _now_iso()
        rels[pair_key] = rec
        _atomic_write_text(p, json.dumps(rels, indent=2, ensure_ascii=False) + "\n")
    return rec


def record_game_night_outcome(
    game_mode: str,
    opponent_app_ids: Sequence[str],
    winner_label: str,
    winner_app_id: str = "",
    rooms_dir=None,
) -> Dict[str, Any]:
    """Persist one completed Game Night round into Corridor Chronicle and pairwise relationships."""
    clean_opps: List[str] = []
    for oid in opponent_app_ids or ():
        c = sanitize_room_id(str(oid))
        if c and c not in clean_opps:
            clean_opps.append(c)
    mode_lbl = "Poker Night" if str(game_mode or "").lower() == "poker" else "UNO"
    names = ", ".join(get_profile(o)["mascot_name"] for o in clean_opps) or "table"
    win_txt = str(winner_label or "Unknown").strip()
    summary = f"{mode_lbl} round vs {names} — winner: {win_txt}."
    entry = append_corridor_chronicle(
        "game_night",
        clean_opps,
        summary,
        winner=win_txt,
        rooms_dir=rooms_dir,
    )
    updated_pairs: List[Dict[str, Any]] = []
    for i in range(len(clean_opps)):
        for j in range(i + 1, len(clean_opps)):
            updated_pairs.append(
                record_companion_relationship_event(
                    clean_opps[i],
                    clean_opps[j],
                    "game_night",
                    summary=summary,
                    winner_app_id=winner_app_id,
                    rooms_dir=rooms_dir,
                )
            )
    return {"entry": entry, "pairs_updated": len(updated_pairs)}


def format_corridor_bonds_snippet(app_id: str, rooms_dir=None, max_peers: int = 3) -> str:
    """Return a super-compact (~25 token) Corridor Bonds summary for brain.py, or '' when empty."""
    me = sanitize_room_id(app_id)
    if not me:
        return ""
    rels = load_companion_relationships(rooms_dir=rooms_dir)
    mine: List[tuple[int, str, Dict[str, Any]]] = []
    for rec in rels.values():
        a, b = str(rec.get("a") or ""), str(rec.get("b") or "")
        if me not in (a, b):
            continue
        other = b if a == me else a
        mine.append((int(rec.get("score", 0) or 0), other, rec))
    mine.sort(key=lambda t: (-t[0], t[1]))
    parts: List[str] = []
    for _score, other, rec in mine[: max(1, int(max_peers or 3))]:
        o_name = get_profile(other).get("mascot_name", other)
        vibe = str(rec.get("vibe") or "acquaintances").replace("_", " ")
        parts.append(f"{o_name} ({vibe})")
    # Add newest chronicle moment involving me if present
    newest = ""
    for ev in reversed(load_corridor_chronicle(rooms_dir=rooms_dir, limit=25)):
        if me in (ev.get("participants") or ()):
            newest = str(ev.get("summary") or "").strip()[:90]
            if newest:
                break
    if not parts and not newest:
        return ""
    out = ", ".join(parts)
    if newest:
        out = f"{out}; latest: {newest}" if out else f"latest: {newest}"
    return out


def pick_architect_family_skit(
    app_a: str,
    app_b: str,
    rng: Optional[random.Random] = None,
) -> Optional[List[Dict[str, str]]]:
    """Return a zero-token Architect Parents & Kami skit if the pair matches."""
    pair = {sanitize_room_id(app_a), sanitize_room_id(app_b)}
    if "pepako_puppet" in pair and any(p in pair for p in ARCHITECT_PARENTS):
        r = rng or random
        return [dict(ln) for ln in r.choice(ARCHITECT_FAMILY_SKITS)]
    return None


def run_architect_family_moment(rooms_dir=None, rng: Optional[random.Random] = None) -> Dict[str, Any]:
    """Trigger one zero-token Architect Parents check-in skit on Kami and log to Corridor Chronicle."""
    r = rng or random
    skit = [dict(ln) for ln in r.choice(ARCHITECT_FAMILY_SKITS)]
    participants: List[str] = []
    for ln in skit:
        pid = sanitize_room_id(ln.get("app_id") or "")
        if pid and pid not in participants:
            participants.append(pid)
    lead = skit[0]["text"] if skit else "The architect parents checked in on Kami."
    summary = f"Architect Parents check-in: {lead}"
    entry = append_corridor_chronicle("family_skit", participants, summary, rooms_dir=rooms_dir)
    for pid in participants:
        if pid != "pepako_puppet":
            record_companion_relationship_event(
                "pepako_puppet",
                pid,
                "family_skit",
                summary=lead[:140],
                rooms_dir=rooms_dir,
            )
    return {"ok": True, "lines": skit, "chronicle": entry}


def _signals_path(app_id: str, rooms_dir=None) -> Path:
    info = ensure_room(sanitize_room_id(app_id), rooms_dir=rooms_dir)
    return info["room_dir"] / "signals.jsonl"


def _load_signals_raw(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    now_epoch = time.time()
    out: List[Dict[str, Any]] = []
    try:
        for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
            s = ln.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict):
                continue
            ep = float(rec.get("epoch") or now_epoch)
            if (now_epoch - ep) > _SIGNAL_TTL_S:
                continue
            out.append(rec)
    except OSError:
        return []
    return out[-_SIGNAL_MAX_ITEMS:]


class CompanionMessageBus:
    """Lightweight Mach-style per-room IPC signal ports stored as capped JSONL files."""

    def __init__(self, rooms_dir=None):
        self.rooms_dir = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR

    def send_signal(
        self,
        from_app_id: str,
        to_app_id: str,
        topic: str,
        body: str,
        priority: str = "normal",
    ) -> Dict[str, Any]:
        src = sanitize_room_id(from_app_id)
        raw_dst = str(to_app_id or "").strip().lower()
        clean_topic = " ".join(str(topic or "note").split())[:48] or "note"
        clean_body = " ".join(str(body or "").split())[:280]
        if not clean_body:
            return {"ok": False, "error": "Signal body cannot be empty."}
        prio = str(priority or "normal").strip().lower()
        if prio not in ("low", "normal", "high"):
            prio = "normal"

        if raw_dst == "all":
            targets = [r["app_id"] for r in list_rooms(rooms_dir=self.rooms_dir) if r["app_id"] != src]
        else:
            dst = sanitize_room_id(raw_dst)
            targets = [dst] if dst else []
        if not targets:
            return {"ok": False, "error": "No target companion room(s) found."}

        sig = {
            "id": uuid.uuid4().hex[:10],
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "epoch": time.time(),
            "from_app_id": src,
            "to_app_id": raw_dst if raw_dst == "all" else targets[0],
            "topic": clean_topic,
            "body": clean_body,
            "priority": prio,
        }
        with _BUS_LOCK:
            for tid in targets:
                sp = _signals_path(tid, rooms_dir=self.rooms_dir)
                items = _load_signals_raw(sp)
                items.append(sig)
                items = items[-_SIGNAL_MAX_ITEMS:]
                payload = "\n".join(json.dumps(x, ensure_ascii=False) for x in items) + "\n"
                _atomic_write_text(sp, payload)
        return {"ok": True, "delivered_to": targets, "signal": sig}

    def peek_signals(self, app_id: str, limit: int = 6) -> List[Dict[str, Any]]:
        sp = _signals_path(app_id, rooms_dir=self.rooms_dir)
        with _BUS_LOCK:
            items = _load_signals_raw(sp)
        return items[-max(1, int(limit)) :]

    def drain_signals(self, app_id: str, limit: int = 6) -> List[Dict[str, Any]]:
        sp = _signals_path(app_id, rooms_dir=self.rooms_dir)
        with _BUS_LOCK:
            items = _load_signals_raw(sp)
            if sp.is_file():
                try:
                    sp.unlink()
                except OSError:
                    pass
        return items[-max(1, int(limit)) :]


def send_signal(from_app_id: str, to_app_id: str, topic: str, body: str, priority: str = "normal", rooms_dir=None):
    return CompanionMessageBus(rooms_dir=rooms_dir).send_signal(from_app_id, to_app_id, topic, body, priority=priority)


def peek_signals(app_id: str, rooms_dir=None, limit: int = 6) -> List[Dict[str, Any]]:
    return CompanionMessageBus(rooms_dir=rooms_dir).peek_signals(app_id, limit=limit)


def drain_signals(app_id: str, rooms_dir=None, limit: int = 6) -> List[Dict[str, Any]]:
    return CompanionMessageBus(rooms_dir=rooms_dir).drain_signals(app_id, limit=limit)


def format_signals_snippet(signals: Sequence[Dict[str, Any]]) -> str:
    """Render waiting Mach-style companion signals into a compact LLM context snippet."""
    valid = [s for s in (signals or ()) if isinstance(s, dict) and s.get("body")]
    if not valid:
        return ""
    lines = ["Incoming Companion Signals (Mach Corridor Bus):"]
    for s in valid[-6:]:
        src = s.get("from_app_id") or "unknown"
        topic = s.get("topic") or "note"
        prio = f" [{s['priority']}]" if s.get("priority") == "high" else ""
        lines.append(f"- from {src} ({topic}){prio}: {s['body']}")
    return "\n".join(lines)


def call_companion_friend(
    from_app_id: str,
    target_app_id: str,
    question: str,
    config: Optional[Dict[str, Any]],
    rooms_dir=None,
    chat_fn=None,
    depth: int = 0,
    max_depth: int = 1,
) -> Dict[str, Any]:
    """Ask another companion for one bounded guest reply (supports silence tokens, refuses self/recursive calls)."""
    src_id = sanitize_room_id(from_app_id)
    dst_id = sanitize_room_id(target_app_id)
    if src_id == dst_id:
        return {"ok": False, "error": "Cannot call yourself via call_companion."}
    if int(depth) >= int(max_depth):
        return {"ok": False, "error": "call_companion depth limit reached."}

    src_prof = get_profile(src_id)
    dst_prof = get_profile(dst_id)
    q_txt = str(question or "").strip()
    if not q_txt:
        return {"ok": False, "error": "question cannot be empty."}

    res = ask_companion(
        user_message=f"[{src_prof['mascot_name']} called you into the room]: {q_txt}",
        app_id=dst_id,
        config=config or {},
        rooms_dir=rooms_dir,
        use_orchestrator=False,
        allow_agent_tools=False,
        allow_silent=True,
        force_general_model=True,
        chat_fn=chat_fn,
    )
    if res.get("persona_note"):
        append_emergent_persona_note(dst_id, res["persona_note"], rooms_dir=rooms_dir)
    is_silent = bool(res.get("silent", False))
    return {
        "ok": True,
        "from_app_id": src_id,
        "target_app_id": dst_id,
        "mascot_name": dst_prof["mascot_name"],
        "silent": is_silent,
        "mood": str(res.get("mood") or "idle"),
        "text": "" if is_silent else str(res.get("text") or ""),
        "persona_note": str(res.get("persona_note") or ""),
        "memory_note": str(res.get("memory_note") or ""),
    }


def fanout_corridor_guests(
    from_app_id: str,
    guest_ids: Sequence[str],
    user_message: str,
    primary_reply: str,
    config: Optional[Dict[str, Any]],
    rooms_dir=None,
    chat_fn=None,
    max_guests: int = 3,
) -> List[Dict[str, Any]]:
    """Fan out up to 3 guest companion reactions concurrently so Corridor chats feel simultaneous."""
    src_id = sanitize_room_id(from_app_id)
    src_name = get_profile(src_id)["mascot_name"]
    picked: List[str] = []
    for raw in guest_ids or ():
        cid = sanitize_room_id(raw)
        if cid and cid != src_id and cid not in picked:
            picked.append(cid)
        if len(picked) >= max(1, int(max_guests)):
            break
    if not picked:
        return []

    prompt = (
        f"React briefly (or set silent=true) to this live Corridor exchange. "
        f"User: {str(user_message or '')[:200]} | {src_name}: {str(primary_reply or '')[:220]}"
    )

    def _run_one(gid: str) -> Dict[str, Any]:
        try:
            return call_companion_friend(
                from_app_id=src_id,
                target_app_id=gid,
                question=prompt,
                config=config,
                rooms_dir=rooms_dir,
                chat_fn=chat_fn,
                depth=0,
                max_depth=1,
            )
        except Exception as exc:
            return {"ok": False, "target_app_id": gid, "error": str(exc)[:180]}

    if len(picked) == 1:
        return [_run_one(picked[0])]
    with ThreadPoolExecutor(max_workers=len(picked)) as pool:
        futs = [pool.submit(_run_one, gid) for gid in picked]
        return [f.result() for f in futs]


def run_corridor_round(
    user_message: str,
    participant_ids: Sequence[str],
    config: Optional[Dict[str, Any]],
    rooms_dir=None,
    chat_fn=None,
    history=None,
    max_participants: int = 4,
    parallel_guests: bool = True,
) -> Dict[str, Any]:
    """Run one bounded Corridor round across up to 4 companions (primary + optional parallel guests)."""
    deduped: List[str] = []
    for raw in participant_ids or ():
        cid = sanitize_room_id(raw)
        if cid and cid not in deduped:
            deduped.append(cid)
        if len(deduped) >= max(1, min(4, int(max_participants or 4))):
            break
    if not deduped:
        return {"ok": False, "error": "Provide at least one companion ID for a Corridor round."}

    first_id = deduped[0]
    first_prof = get_profile(first_id)
    res0 = ask_companion(
        user_message=user_message,
        app_id=first_id,
        config=config or {},
        history=list(history or []),
        rooms_dir=rooms_dir,
        use_orchestrator=False,
        allow_agent_tools=False,
        allow_silent=True,
        chat_fn=chat_fn,
    )
    if res0.get("persona_note"):
        append_emergent_persona_note(first_id, res0["persona_note"], rooms_dir=rooms_dir)
    silent0 = bool(res0.get("silent", False))
    txt0 = "" if silent0 else str(res0.get("text") or "")
    replies: List[Dict[str, Any]] = [
        {
            "app_id": first_id,
            "mascot_name": first_prof["mascot_name"],
            "silent": silent0,
            "mood": str(res0.get("mood") or "idle"),
            "text": txt0,
            "persona_note": str(res0.get("persona_note") or ""),
            "memory_note": str(res0.get("memory_note") or ""),
            "choices": list(res0.get("choices") or []),
        }
    ]

    guests = deduped[1:]
    if guests:
        if parallel_guests and len(guests) > 1:
            guest_results = fanout_corridor_guests(
                first_id,
                guests,
                user_message=user_message,
                primary_reply=txt0,
                config=config,
                rooms_dir=rooms_dir,
                chat_fn=chat_fn,
                max_guests=len(guests),
            )
            for gr in guest_results:
                if gr.get("ok"):
                    replies.append(
                        {
                            "app_id": gr["target_app_id"],
                            "mascot_name": gr["mascot_name"],
                            "silent": bool(gr.get("silent", False)),
                            "mood": str(gr.get("mood") or "idle"),
                            "text": str(gr.get("text") or ""),
                            "persona_note": str(gr.get("persona_note") or ""),
                            "memory_note": str(gr.get("memory_note") or ""),
                            "choices": [],
                        }
                    )
        else:
            prior_note = f"{first_prof['mascot_name']} said: {txt0[:260]}" if txt0 else ""
            for gid in guests:
                prof = get_profile(gid)
                extra_ctx = f"Corridor turn from previous companion: {prior_note}" if prior_note else ""
                res = ask_companion(
                    user_message=user_message,
                    app_id=gid,
                    config=config or {},
                    history=[],
                    rooms_dir=rooms_dir,
                    use_orchestrator=False,
                    allow_agent_tools=False,
                    allow_silent=True,
                    extra_context=extra_ctx,
                    chat_fn=chat_fn,
                )
                if res.get("persona_note"):
                    append_emergent_persona_note(gid, res["persona_note"], rooms_dir=rooms_dir)
                is_silent = bool(res.get("silent", False))
                txt = "" if is_silent else str(res.get("text") or "")
                if txt:
                    prior_note = f"{prof['mascot_name']} said: {txt[:260]}"
                replies.append(
                    {
                        "app_id": gid,
                        "mascot_name": prof["mascot_name"],
                        "silent": is_silent,
                        "mood": str(res.get("mood") or "idle"),
                        "text": txt,
                        "persona_note": str(res.get("persona_note") or ""),
                        "memory_note": str(res.get("memory_note") or ""),
                        "choices": list(res.get("choices") or []),
                    }
                )

    return {"ok": True, "participants": deduped, "replies": replies}


def post_passing_handoff(
    from_app_id: str,
    to_app_id: str,
    prev_state: Optional[Dict[str, Any]] = None,
    rooms_dir=None,
) -> Dict[str, Any]:
    """Send a zero-token Mach handoff signal when switching from one companion to another."""
    from .phrases import pick_phrase

    src = sanitize_room_id(from_app_id)
    dst = sanitize_room_id(to_app_id)
    if not src or not dst or src == dst:
        return {"ok": False, "skipped": True}
    line = pick_phrase(src, "handoff", rooms_dir=rooms_dir)
    hint = ""
    if isinstance(prev_state, dict):
        hint = str(
            prev_state.get("active_title")
            or prev_state.get("active_domain")
            or prev_state.get("image_name")
            or prev_state.get("doc_name")
            or ""
        ).strip()[:90]
    body = f"{line} (last: {hint})" if hint else line
    res = send_signal(src, dst, "handoff", body, priority="low", rooms_dir=rooms_dir)
    if res.get("ok"):
        record_companion_relationship_event(src, dst, "handoff", summary=body[:140], rooms_dir=rooms_dir)
        append_corridor_chronicle("handoff", [src, dst], f"{src} -> {dst}: {body[:120]}", rooms_dir=rooms_dir)
    return res


def run_ambient_hallway_banter(
    active_app_id: str,
    partner_app_id: str,
    config: Optional[Dict[str, Any]] = None,
    active_state: Optional[Dict[str, Any]] = None,
    rooms_dir=None,
    chat_fn=None,
) -> Dict[str, Any]:
    """Generate one rare, lightweight 2-line ambient hallway exchange between two companions."""
    src_id = sanitize_room_id(active_app_id)
    dst_id = sanitize_room_id(partner_app_id)
    if not src_id or not dst_id or src_id == dst_id:
        return {"ok": False, "error": "Need two distinct companions for hallway banter."}

    # Occasional zero-token Architect Parents & Kami family skit
    if chat_fn is None:
        skit = pick_architect_family_skit(src_id, dst_id)
        if skit and random.random() < 0.35:
            lead = skit[0]["text"] if skit else "Architect family check-in."
            append_corridor_chronicle(
                "family_skit",
                [ln["app_id"] for ln in skit if ln.get("app_id")],
                f"Architect Parents check-in: {lead}",
                rooms_dir=rooms_dir,
            )
            record_companion_relationship_event(
                src_id, dst_id, "family_skit", summary=lead[:140], rooms_dir=rooms_dir
            )
            return {"ok": True, "lines": skit}

    hint = ""
    if isinstance(active_state, dict):
        hint = str(
            active_state.get("active_title")
            or active_state.get("active_domain")
            or active_state.get("image_name")
            or active_state.get("doc_name")
            or active_state.get("summary")
            or ""
        ).strip()[:120]
    ctx_tail = f" User is currently near: {hint}." if hint else " Desk is quiet right now."

    src_prof = get_profile(src_id)
    dst_prof = get_profile(dst_id)
    r1 = ask_companion(
        user_message=f"[Ambient hallway moment with {dst_prof['mascot_name']}]{ctx_tail} Toss one playful, very short 1-sentence remark (or silent=true).",
        app_id=src_id,
        config=config or {},
        rooms_dir=rooms_dir,
        use_orchestrator=False,
        allow_agent_tools=False,
        allow_memory_write=False,
        allow_silent=True,
        force_general_model=True,
        chat_fn=chat_fn,
    )
    t1 = "" if r1.get("silent") else str(r1.get("text") or "").strip()
    lines: List[Dict[str, Any]] = []
    if t1:
        lines.append({"app_id": src_id, "mascot_name": src_prof["mascot_name"], "text": t1, "mood": r1.get("mood") or "idle"})
        r2 = ask_companion(
            user_message=f"[Ambient hallway moment] {src_prof['mascot_name']} just said: '{t1[:180]}'. Reply with 1 short playful sentence (or silent=true).",
            app_id=dst_id,
            config=config or {},
            rooms_dir=rooms_dir,
            use_orchestrator=False,
            allow_agent_tools=False,
            allow_memory_write=False,
            allow_silent=True,
            force_general_model=True,
            chat_fn=chat_fn,
        )
        t2 = "" if r2.get("silent") else str(r2.get("text") or "").strip()
        if t2:
            lines.append({"app_id": dst_id, "mascot_name": dst_prof["mascot_name"], "text": t2, "mood": r2.get("mood") or "idle"})
        send_signal(src_id, dst_id, "hallway_banter", t1[:200], priority="low", rooms_dir=rooms_dir)
        record_companion_relationship_event(src_id, dst_id, "banter", summary=t1[:140], rooms_dir=rooms_dir)
        append_corridor_chronicle(
            "banter",
            [src_id, dst_id],
            f"{src_prof['mascot_name']} & {dst_prof['mascot_name']}: {t1[:140]}",
            rooms_dir=rooms_dir,
        )
    return {"ok": True, "lines": lines}
