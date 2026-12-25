"""Bounded multi-companion Corridors (up to 4 companions) & Mach-style per-room CompanionMessageBus."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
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
    return send_signal(src, dst, "handoff", body, priority="low", rooms_dir=rooms_dir)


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
    return {"ok": True, "lines": lines}
