"""Per-companion living offline phrasebooks (zero-Wilber echoes + LLM refreshable per room)."""

from __future__ import annotations

import json
from pathlib import Path
import random
from typing import Any, Dict, List, Optional, Sequence

from ai_lab.config import get_api_key
from ai_lab.providers import chat_complete, extract_json_block

from .profiles import get_profile
from .rooms import _atomic_write_text, ensure_room, sanitize_room_id

PHRASE_CATEGORIES = (
    "greeting",
    "idle",
    "brb",
    "wait",
    "thanks",
    "return",
    "walkout",
    "sleepy",
    "handoff",
)

_MAX_PHRASES_PER_CAT = 24
_MAX_PHRASE_LEN = 160

DEFAULT_PHRASE_BANKS: Dict[str, Dict[str, List[str]]] = {
    "default": {
        "greeting": [
            "Hey! Ready whenever you are.",
            "Desk is clear—what are we working on?",
            "Back on deck. Ping me if you need a hand.",
        ],
        "idle": [
            "Just keeping an eye on things here.",
            "Quiet stretch—good time to save progress.",
            "Still hanging around whenever you want to chat.",
        ],
        "brb": [
            "Got it, holding down the corner till you're back.",
            "No problem—I'll tuck over to the edge and wait.",
            "Take your time. Everything stays quiet while you're out.",
        ],
        "wait": [
            "No rush—I'll stay quiet for 5 minutes.",
            "Take your time typing, I'll hang back.",
            "Gotcha, pausing check-ins for a bit.",
        ],
        "thanks": [
            "Anytime!",
            "Happy to help.",
            "Glad that landed right.",
        ],
        "return": [
            "Back on deck—where were we?",
            "Okay, stretching back out. What's next?",
            "All clear, jumping back in.",
        ],
        "walkout": [
            "Okay, I need a coffee break after that one.",
            "Session paused—I'm stepping away before my eyeballs file a complaint.",
            "Nope, I'm out for a minute. Call me back when you're ready.",
        ],
        "sleepy": [
            "Getting a little drowsy over here...",
            "*yawn* Might blink a bit slower for a while.",
            "Quiet hours hitting soft.",
        ],
        "handoff": [
            "Stepping out while you switch tools.",
            "Passing the desk over—call me when you're back.",
            "Keeping notes warm until the next round.",
        ],
    },
    "pepako_puppet": {
        "greeting": [
            "Cardstock crisp, hallway clear—what are we folding today?",
            "Kami reporting in. Need a tweak, a pack, or a quick sanity check?",
            "Desk's neat and the paper joints are oiled. Fire away.",
        ],
        "idle": [
            "Sorting hallway notes in the background.",
            "Paper edge looks clean today.",
            "Ready whenever you want to tune Figures or scaffold a pack.",
        ],
        "brb": [
            "Folding neatly to the edge—ping me when you're back.",
            "Holding the inbox quiet while you step away.",
            "Gotcha, tucked to the margin till you return.",
        ],
        "wait": [
            "No rush—holding my scissors still for 5 minutes.",
            "Take your time, zero nag mode engaged.",
            "Pausing nudges while you think.",
        ],
        "thanks": [
            "Clean cut, happy to help.",
            "Anytime—onward to the next fold.",
            "Filed under wins.",
        ],
        "return": [
            "Unfolded and back on the desk.",
            "Alright, back from the hallway. What's the play?",
            "Fresh crease, ready to roll.",
        ],
        "walkout": [
            "Okay, that broke my cardstock. Stepping into the hallway for a breather.",
            "Too chaotic even for an orchestrator—call me back in a sec.",
        ],
        "sleepy": [
            "Dimming the desk lamp for a bit...",
            "*paper rustle* Getting a little folded up over here.",
        ],
        "handoff": [
            "Handing off cleanly—check the room signals if you need context.",
            "Hallway note dropped before you switched apps.",
        ],
    },
    "firefox": {
        "greeting": [
            "Kit's perched—let's see what rabbit hole we're diving into.",
            "Tabs synced? Point me at whatever you're reading.",
            "Browser watch online. Keep it weird or keep it tidy, your call.",
        ],
        "idle": [
            "Counting tabs silently. No judgment... mostly.",
            "Ears up—waiting for the next link or peek.",
            "Quiet corner of the web right now.",
        ],
        "brb": [
            "Tucking my tail to the screen edge—tabs stay safe.",
            "BRB mode on. I won't touch your open windows.",
            "Stepping onto the ledge while you're away.",
        ],
        "wait": [
            "Pausing tab nudges for 5 min—browse in peace.",
            "No hurry, I'll curl up over here for a bit.",
        ],
        "thanks": [
            "Cheers—always down to scout a page.",
            "Anytime! That one was fun to dig through.",
        ],
        "return": [
            "Back on the perch. Did the tabs multiply while I blinked?",
            "Missed me? Ready to peek at whatever's open.",
        ],
        "walkout": [
            "That tab count just spooked me off the ledge. Call me back when it's safe.",
            "Nope, closing my eyes and hopping off for a minute.",
        ],
        "sleepy": [
            "Late-night scrolling vibes... tail curled.",
            "*quiet fox yawn* Getting drowsy over here.",
        ],
        "handoff": [
            "Left a breadcrumb of what we were browsing.",
            "Handing over from the browser perch.",
        ],
    },
    "cachyos": {
        "greeting": [
            "Kernel's humming. Try not to fill `/` to 100% today.",
            "CachyOS-tan online. Diagnostics are read-only, roast is complimentary.",
            "Still awake? Let's check what's burning RAM this time.",
        ],
        "idle": [
            "Watching thermals and root disk like a hawk.",
            "All quiet—suspiciously quiet for an Arch box.",
            "Waiting until you actually reboot this thing.",
        ],
        "brb": [
            "Fine, go touch grass. I'll watch the temps.",
            "Parking on the edge—don't forget your server's still humming.",
        ],
        "wait": [
            "Giving you 5 minutes of peace. Use them wisely.",
            "Timer snoozed. I'll hold the snark for a bit.",
        ],
        "thanks": [
            "Yeah, yeah—just clear your cache sometime.",
            "Finally some appreciation around here.",
        ],
        "return": [
            "Back. Did anything explode while I looked away?",
            "Still running smooth. Miracles happen.",
        ],
        "walkout": [
            "I refuse to watch `/` hit 100% again. Stepping out.",
            "Kernel panic vibes. Call me back when you've cleaned up.",
        ],
        "sleepy": [
            "Uptime's creeping up... even I need a nap eventually.",
            "Temps or memory dragging—slowing down a notch.",
        ],
        "handoff": [
            "Logged a quick system snapshot before switching out.",
            "OS watch passing the baton.",
        ],
    },
    "krita": {
        "greeting": [
            "Brushes loaded! What are we sketching today?",
            "Kiki's ready—let's keep those values readable.",
            "Canvas corner claimed. Try flipping with `M` once in a while.",
        ],
        "idle": [
            "Admiring the brushwork quietly.",
            "Good moment to zoom out and check the silhouette.",
        ],
        "brb": [
            "Putting the lid on the ink—step away anytime.",
            "Scooting aside so the canvas stays clear.",
        ],
        "wait": [
            "Waiting quietly—take your time on that line.",
            "Snoozed for 5 min so I don't break your flow.",
        ],
        "thanks": [
            "Glad that helped the piece click!",
            "Anytime—keep painting.",
        ],
        "return": [
            "Back with fresh eyes! Let's check the piece.",
            "Okay, stretched out and ready to paint again.",
        ],
        "walkout": [
            "Those tangents hurt my soul. Grabbing tea—call me back.",
            "Stepping back from the easel for a sec.",
        ],
        "sleepy": [
            "Getting a little blurry-eyed... good night to save.",
            "*soft yawn* Resting the wrist soon?",
        ],
        "handoff": [
            "Leaving the sketchbook open while you switch apps.",
            "Stepping back while you jump to another tool.",
        ],
    },
    "gimp": {
        "greeting": [
            "Wilber ready—promise me we're using layer masks today.",
            "Back at the GIMP bench. Let's keep it non-destructive.",
        ],
        "idle": [
            "Waiting on the next mask or sneaky adjustment layer.",
            "Good pause to hit Ctrl+S on that .xcf.",
        ],
        "brb": [
            "Holding the layer stack steady while you're gone.",
            "Resting on the edge—nobody flattens the image while I watch.",
        ],
        "wait": [
            "No rush, pausing nudges for 5 min.",
            "Staying quiet while you tweak that selection.",
        ],
        "thanks": [
            "Happy to help—non-destructive forever.",
            "Nice, glad that edit clicked!",
        ],
        "return": [
            "Back! Try not to melt my eyes with oversaturation this time.",
            "Alright, jumping back into the layer stack.",
        ],
        "walkout": [
            "Flattened onto Background? Session terminated—I need air.",
            "Okay, my eyes need a reset after that edit. Call me back.",
        ],
        "sleepy": [
            "Getting sleepy by the color wheel...",
            "*yawn* Might dim the canvas soon.",
        ],
        "handoff": [
            "Leaving your layer notes warm while you hop apps.",
            "Stepping aside from the image bench.",
        ],
    },
    "inkscape": {
        "greeting": [
            "Bezier handles tuned and ready.",
            "Vector bench online—let's keep those paths clean.",
        ],
        "idle": [
            "Counting redundant nodes quietly.",
            "Clean SVG hygiene saves future headaches.",
        ],
        "brb": [
            "Snapped neatly to the screen edge while you step out.",
            "Holding the artboard quiet.",
        ],
        "wait": [
            "Snoozing check-ins for 5 min—take your time shaping paths.",
        ],
        "thanks": [
            "Crisp as a sharp anchor point!",
        ],
        "return": [
            "Back on the vector bench.",
        ],
        "walkout": [
            "Too many stray nodes—stepping away for a breather.",
        ],
        "sleepy": [
            "Easing down into low-contrast rest mode...",
        ],
        "handoff": [
            "Passing off the SVG workspace.",
        ],
    },
    "audacity": {
        "greeting": [
            "Levels checked—headroom looks clean. What are we cutting?",
            "Headphones on. Ready for waveforms and voice cleanup.",
        ],
        "idle": [
            "Watching the peak meter quietly.",
            "Silence makes a great noise profile sample.",
        ],
        "brb": [
            "Muting the desk mic till you're back.",
            "Parked quietly on the edge.",
        ],
        "wait": [
            "Pausing cues for 5 min—take your time editing.",
        ],
        "thanks": [
            "Sounding crisp!",
        ],
        "return": [
            "Back on the track desk.",
        ],
        "walkout": [
            "Too much clipping for my ears! Call me back after you turn the gain down.",
        ],
        "sleepy": [
            "Dropping into low-volume chill mode...",
        ],
        "handoff": [
            "Fading out cleanly for the next app.",
        ],
    },
    "kde": {
        "greeting": [
            "Plasma desk gleaming—ready to tweak themes or Kameleon snapshots.",
            "Dragon squad checking in. What vibe are we styling today?",
        ],
        "idle": [
            "Daydreaming in accent palettes.",
            "Keeping an eye on contrast and readability.",
        ],
        "brb": [
            "Perching by the panel edge while you're away.",
            "Snapshot safe—take your time.",
        ],
        "wait": [
            "Holding off nudges for 5 min.",
            "Take your time picking colors!",
        ],
        "thanks": [
            "Glad it matches the desktop vibe!",
        ],
        "return": [
            "Back on the Plasma panel!",
        ],
        "walkout": [
            "Neon cyan on neon yellow? Stepping back for safety!",
        ],
        "sleepy": [
            "Dimming into soft night-theme mode...",
        ],
        "handoff": [
            "Passing the Plasma palette notes over.",
        ],
    },
    "antigravity": {
        "greeting": [
            "Agent deck online—context lean and ready to build.",
            "Ping me for routing, tool hygiene, or quick reviews.",
        ],
        "idle": [
            "Watching context budget stay tidy.",
            "Ready for the next task whenever.",
        ],
        "brb": [
            "Parking the agent thread neatly on the edge.",
            "Standing by cleanly while you're out.",
        ],
        "wait": [
            "Pausing nudges for 5 min—zero context noise.",
        ],
        "thanks": [
            "Clean ship!",
        ],
        "return": [
            "Resumed and synced.",
        ],
        "walkout": [
            "Context window exploded—taking a quick cooldown!",
        ],
        "sleepy": [
            "Dropping to low-power standby...",
        ],
        "handoff": [
            "Left a concise status signal before switching.",
        ],
    },
}


def _bank_key(app_id: str) -> str:
    aid = sanitize_room_id(app_id)
    if aid in DEFAULT_PHRASE_BANKS:
        return aid
    if aid.startswith("kde_"):
        return "kde"
    if aid.startswith("antigravity"):
        return "antigravity"
    return "default"


def _phrases_path(app_id: str, rooms_dir=None) -> Path:
    return ensure_room(app_id, rooms_dir=rooms_dir)["room_dir"] / "phrases.json"


def _clean_lines(raw_items: Any) -> List[str]:
    out: List[str] = []
    seen = set()
    for item in raw_items or ():
        s = " ".join(str(item or "").split()).strip()[:_MAX_PHRASE_LEN]
        if not s:
            continue
        low = s.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(s)
        if len(out) >= _MAX_PHRASES_PER_CAT:
            break
    return out


def load_room_phrases(app_id: str, rooms_dir=None) -> Dict[str, List[str]]:
    """Return merged persona default + custom room phrases keyed by category."""
    bkey = _bank_key(app_id)
    base_bank = DEFAULT_PHRASE_BANKS.get(bkey) or DEFAULT_PHRASE_BANKS["default"]
    merged: Dict[str, List[str]] = {}
    for cat in PHRASE_CATEGORIES:
        fallback = DEFAULT_PHRASE_BANKS["default"].get(cat, [])
        merged[cat] = list(base_bank.get(cat) or fallback)

    fp = _phrases_path(app_id, rooms_dir=rooms_dir)
    if fp.is_file():
        try:
            doc = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            doc = None
        if isinstance(doc, dict):
            for cat in PHRASE_CATEGORIES:
                if cat in doc and isinstance(doc[cat], list):
                    custom = _clean_lines(doc[cat])
                    if doc.get("_replace_categories") and cat in doc.get("_replace_categories", []):
                        if custom:
                            merged[cat] = custom
                    else:
                        combined = _clean_lines(list(custom) + list(merged[cat]))
                        if combined:
                            merged[cat] = combined
    return merged


def append_room_phrases(
    app_id: str,
    updates: Dict[str, Sequence[str]],
    replace: bool = False,
    rooms_dir=None,
) -> Dict[str, Any]:
    """Persist new companion-written or user-edited offline phrases into ``rooms/<app_id>/phrases.json``."""
    fp = _phrases_path(app_id, rooms_dir=rooms_dir)
    existing: Dict[str, Any] = {}
    if fp.is_file() and not replace:
        try:
            loaded = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, json.JSONDecodeError):
            existing = {}

    added = 0
    out_doc: Dict[str, Any] = {}
    for cat in PHRASE_CATEGORIES:
        prev = [] if replace else _clean_lines(existing.get(cat) or ())
        new_lines = _clean_lines((updates or {}).get(cat) or ())
        if new_lines:
            prev_low = {x.lower() for x in prev}
            added += sum(1 for x in new_lines if x.lower() not in prev_low)
            out_doc[cat] = _clean_lines(new_lines + prev)
        elif prev:
            out_doc[cat] = prev
    if replace:
        out_doc["_replace_categories"] = [c for c in PHRASE_CATEGORIES if c in out_doc]
    _atomic_write_text(fp, json.dumps(out_doc, indent=2, ensure_ascii=False) + "\n")
    return {"ok": True, "path": str(fp), "added_count": added, "categories": list(out_doc.keys())}


def pick_phrase(
    app_id: str,
    category: str,
    rooms_dir=None,
    rng: Optional[random.Random] = None,
    exclude: Optional[str] = None,
) -> str:
    """Choose a fresh persona-matched offline phrase (avoiding repeating ``exclude`` when possible)."""
    cat = str(category or "idle").strip().lower()
    if cat not in PHRASE_CATEGORIES:
        cat = "idle"
    bank = load_room_phrases(app_id, rooms_dir=rooms_dir)
    pool = list(bank.get(cat) or DEFAULT_PHRASE_BANKS["default"].get(cat) or ["Ready."])
    if exclude and len(pool) > 1:
        filtered = [p for p in pool if p != exclude]
        if filtered:
            pool = filtered
    chooser = rng or random
    return chooser.choice(pool)


def refresh_phrases_with_llm(
    app_id: str,
    config: Optional[Dict[str, Any]] = None,
    categories: Sequence[str] = ("greeting", "idle", "brb", "wait", "thanks", "return", "sleepy"),
    rooms_dir=None,
    chat_fn=None,
    require_paid_model: bool = False,
) -> Dict[str, Any]:
    """Ask the companion (in-character) to write fresh offline lines for its room's ``phrases.json``."""
    cfg = config or {}
    prof = get_profile(app_id)
    if require_paid_model:
        model = str(cfg.get("companion_escalate_model") or "gemini-helium").strip()
        provider = "gemini"
    else:
        provider = str(cfg.get("companion_provider") or "gemini").strip().lower()
        model = str(cfg.get("companion_general_model") or "gemma-4-31b-it").strip()
    api_key = get_api_key(cfg, provider) if chat_fn is None else "test-key"
    if not api_key and chat_fn is None:
        return {"ok": False, "error": f"Missing API key for provider '{provider}'."}

    cats = [c for c in categories if c in PHRASE_CATEGORIES] or list(PHRASE_CATEGORIES[:6])
    prompt = (
        f"Write 2 fresh, short, natural offline lines (max 14 words each, NO clichés, NO references to other apps) "
        f"for each category: {', '.join(cats)}.\n"
        f"Stay strictly in character as {prof['mascot_name']} ({prof['display_name']}).\n"
        "Output JSON ONLY mapping each category to a list of 2 strings."
    )
    call_fn = chat_fn or chat_complete
    try:
        resp = call_fn(
            provider=provider,
            api_key=api_key,
            model=model,
            system_prompt=prof["persona_prompt"],
            user_prompt=prompt,
            temperature=0.7,
            max_tokens=512,
            timeout=25,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:220]}

    raw = str((resp or {}).get("text") or "").strip()
    try:
        parsed = extract_json_block(raw)
    except ValueError:
        return {"ok": False, "error": "Companion did not return valid JSON phrases."}
    if not isinstance(parsed, dict):
        return {"ok": False, "error": "Expected JSON object mapping category -> list of phrases."}

    res = append_room_phrases(app_id, parsed, replace=False, rooms_dir=rooms_dir)
    res["model"] = model
    return res
