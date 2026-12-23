"""Bounded multi-companion collaboration: call_companion (max depth 1) & 2-companion Corridor rounds."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from .brain import ask_companion
from .profiles import get_profile
from .rooms import append_emergent_persona_note, sanitize_room_id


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


def run_corridor_round(
    user_message: str,
    participant_ids: Sequence[str],
    config: Optional[Dict[str, Any]],
    rooms_dir=None,
    chat_fn=None,
    history=None,
) -> Dict[str, Any]:
    """Run one bounded sequential Corridor round across at most 2 distinct companions."""
    deduped: List[str] = []
    for raw in participant_ids or ():
        cid = sanitize_room_id(raw)
        if cid and cid not in deduped:
            deduped.append(cid)
        if len(deduped) >= 2:
            break
    if not deduped:
        return {"ok": False, "error": "Provide at least one companion ID for a Corridor round."}

    replies: List[Dict[str, Any]] = []
    prior_note = ""
    for idx, cid in enumerate(deduped):
        prof = get_profile(cid)
        extra_ctx = f"Corridor turn from previous companion: {prior_note}" if prior_note else ""
        res = ask_companion(
            user_message=user_message,
            app_id=cid,
            config=config or {},
            history=list(history or []) if idx == 0 else [],
            rooms_dir=rooms_dir,
            use_orchestrator=False,
            allow_agent_tools=False,
            allow_silent=True,
            extra_context=extra_ctx,
            chat_fn=chat_fn,
        )
        if res.get("persona_note"):
            append_emergent_persona_note(cid, res["persona_note"], rooms_dir=rooms_dir)
        is_silent = bool(res.get("silent", False))
        txt = "" if is_silent else str(res.get("text") or "")
        if txt:
            prior_note = f"{prof['mascot_name']} said: {txt[:260]}"
        replies.append(
            {
                "app_id": cid,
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
