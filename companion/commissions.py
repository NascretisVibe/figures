"""ADHD-friendly Companion Commissions, gift unlocks & Player Sanctuary room data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .corridor import append_corridor_chronicle
from .rooms import DEFAULT_ROOMS_DIR, _atomic_write_text, sanitize_room_id

PARTIAL_CREDIT_XP = 5
FULL_COMMISSION_XP = 15

# Zero streaks, zero expiry timers, zero guilt/failure states.
# Every request is a tiny 2-minute micro-favor with optional partial credit.
COMMISSION_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "kami_architect_blueprint",
        "app_id": "pepako_puppet",
        "title": "Sign the Architect Blueprint",
        "tiny_step": "Glance at your active room setup or toggle one cozy prop on/off — 20 seconds total.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "architect_blueprint_scroll",
        "gift_note": "A signed blueprint scroll left by Neon, Helium & Antigravity-tan.",
    },
    {
        "id": "kami_open_card_table",
        "app_id": "pepako_puppet",
        "title": "Set Out a Coaster & Check In",
        "tiny_step": "Say hi to any companion or glance at the Corridor Chronicle for 10 seconds.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "corridor_card_table",
        "gift_note": "Unlocks the clickable Corridor Card Table (launches Game Night!).",
    },
    {
        "id": "firefox_close_3_tabs",
        "app_id": "firefox",
        "title": "Close 3 Ancient Tabs",
        "tiny_step": "Close literally 3 browser tabs you forgot existed. Even 1 counts as partial credit!",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "corridor_card_table",
        "gift_note": "Kit cleared space on the desk for a clickable card table!",
    },
    {
        "id": "kdenlive_one_razor_cut",
        "app_id": "kdenlive",
        "title": "Make One Single Razor Cut",
        "tiny_step": "Open your timeline and drop just one cut (B) or marker. Stop right there if you want.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "corridor_card_table",
        "gift_note": "Reward for breaking timeline freeze: the Corridor Card Table!",
    },
    {
        "id": "lmms_four_step_kick",
        "app_id": "lmms",
        "title": "Tap a 4-Step Kick Pattern",
        "tiny_step": "Click 4 kick boxes in the Beat+Bassline editor and hit Play once. Doesn't need to be good!",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "vinyl_turntable",
        "gift_note": "Melodi gifts you the Lo-Fi Vinyl Turntable!",
    },
    {
        "id": "audacity_room_tone",
        "app_id": "audacity",
        "title": "Record 3 Seconds of Room Tone",
        "tiny_step": "Hit Record, sit quietly for 3 seconds, hit Stop. Boom, you touched audio today.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "mini_boombox",
        "gift_note": "Unlocks the clickable Retro Mini Boombox!",
    },
    {
        "id": "steam_boot_one_game",
        "app_id": "steam",
        "title": "Boot One Backlog Game to Title Screen",
        "tiny_step": "Just launch one dusty game until the title music plays — no pressure to play past it.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "arcade_cabinet",
        "gift_note": "Delivery Girl leaves a Mini Retro Arcade Cabinet at your door!",
    },
    {
        "id": "gimp_ugly_shape",
        "app_id": "gimp",
        "title": "Draw One Ugly 60-Second Shape",
        "tiny_step": "New canvas, scribble one silly blob with any brush, admire it for 2 seconds.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "bonsai_tree",
        "gift_note": "Wilber plants a calm Potted Studio Bonsai Tree for you.",
    },
    {
        "id": "krita_flip_canvas",
        "app_id": "krita",
        "title": "Press M and Flip One Sketch",
        "tiny_step": "Open any doodle and tap M to mirror it. If it looks goofy, laugh and celebrate.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "beanbag_chair",
        "gift_note": "Kiki tosses a Pastel Beanbag Cushion into the room!",
    },
    {
        "id": "inkscape_one_curve",
        "app_id": "inkscape",
        "title": "Drop Two Bezier Nodes",
        "tiny_step": "Open Inkscape and bend literally one curve. Vector momentum unlocked.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "desk_plant",
        "gift_note": "A crisp geometric Potted Succulent for your desk.",
    },
    {
        "id": "obsidian_one_line_dump",
        "app_id": "obsidian",
        "title": "Write One Messy 1-Line Brain-Dump",
        "tiny_step": "Type a single unstructured sentence in today's note. Spelling errors are bonus points.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "bookshelf_rag",
        "gift_note": "Onyx unlocks the Mini Bookshelf (RAG)!",
    },
    {
        "id": "cachyos_peek_cache",
        "app_id": "cachyos",
        "title": "Peek at One Disk/Cache Folder",
        "tiny_step": "Check disk space or glance at one cache folder — no need to clean it all right now.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "commission_board",
        "gift_note": "Cachy-tan pins up a tidy Commission Corkboard.",
    },
    {
        "id": "godot_nudge_node",
        "app_id": "godot",
        "title": "Nudge One Node 10 Pixels",
        "tiny_step": "Open your scene and shift literally one node or label, then save.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "arcade_cabinet",
        "gift_note": "Godette rewards your micro-edit with the Mini Retro Arcade Cabinet!",
    },
    {
        "id": "github_copilot_diff_peek",
        "app_id": "github_copilot",
        "title": "Skim One Small Diff or TODO",
        "tiny_step": "Pick a single tiny line to read or jot down one next action.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "octocat_plush",
        "gift_note": "Pearl Mona gifts you the Aviator Octopus Plush!",
    },
    {
        "id": "libresprite_tiny_dot",
        "app_id": "libresprite",
        "title": "Place 5 Pixels on a 16x16 Grid",
        "tiny_step": "Stamp 5 random pixels in any palette — tiny art totally counts.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "pixel_tablet",
        "gift_note": "Pixie brings over a cozy Pixel-Art Drawing Tablet!",
    },
    {
        "id": "scratch_one_block",
        "app_id": "scratch",
        "title": "Snap Two Blocks Together",
        "tiny_step": "Drag one event hat and one motion block together and click it.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "scratch_blocks",
        "gift_note": "A joyful pile of Scratch/Snap! blocks for your room.",
    },
    {
        "id": "video_player_trim_note",
        "app_id": "video_player",
        "title": "Bookmark One Timestamp",
        "tiny_step": "Pause a clip and jot down one moment you like or want to sample.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "film_reel_rack",
        "gift_note": "Reel-chan sets up her Cinema Film Reel Rack!",
    },
    {
        "id": "agy_check_on_kami",
        "app_id": "antigravity_tan",
        "title": "Check In on Kami's Cutting Mat",
        "tiny_step": "Switch to Kami for a wave or skim one note in the Corridor Chronicle.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "architect_blueprint_scroll",
        "gift_note": "Unlocks the triple-signed Architect Blueprint (N, H & Agy)!",
    },
    # Universal zero-pressure micro-requests shown for every companion
    {
        "id": "universal_water_stretch",
        "app_id": "*",
        "title": "Take a 30-Second Stretch & Water Sip",
        "tiny_step": "Drop your shoulders, take one slow sip of water, and breathe out. Zero screen work required.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "room_window",
        "gift_note": "Opens up the Starry Bedroom Window!",
    },
    {
        "id": "universal_open_60s",
        "app_id": "*",
        "title": "Open Your App for Just 60 Seconds",
        "tiny_step": "You don't have to finish anything. Just open the window, blink at it, and come back.",
        "reward_xp": FULL_COMMISSION_XP,
        "partial_xp": PARTIAL_CREDIT_XP,
        "gift_prop_id": "corridor_card_table",
        "gift_note": "Unlocks the clickable Corridor Card Table (UNO & Poker Night)!",
    },
]

_COMMISSION_MAP: Dict[str, Dict[str, Any]] = {c["id"]: c for c in COMMISSION_CATALOG}

DEFAULT_SANCTUARY: Dict[str, Any] = {
    "room_name": "My Sanctuary",
    "wallpaper": "cozy_cafe",
    "placed_gifts": ["commission_board"],
    "unlocked_gifts": ["commission_board"],
    "sandbox_unlock_all": False,
    "completed_commissions": [],
    "partial_checkins": 0,
    "total_commission_xp": 0,
}


def _sanctuary_path(rooms_dir=None) -> Path:
    base = Path(rooms_dir) if rooms_dir is not None else DEFAULT_ROOMS_DIR
    d = base / "player_room"
    d.mkdir(parents=True, exist_ok=True)
    return d / "sanctuary.json"


def _normalize_sanctuary(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT_SANCTUARY)
    rname = str(src.get("room_name") or DEFAULT_SANCTUARY["room_name"]).strip()[:64]
    out["room_name"] = rname or DEFAULT_SANCTUARY["room_name"]
    wp = str(src.get("wallpaper") or DEFAULT_SANCTUARY["wallpaper"]).strip().lower()
    out["wallpaper"] = wp or "cozy_cafe"

    unlocked: List[str] = ["commission_board"]
    for gid in src.get("unlocked_gifts") or ():
        s = str(gid).strip().lower()
        if s and s not in unlocked:
            unlocked.append(s)
    out["unlocked_gifts"] = unlocked

    placed: List[str] = []
    raw_placed = src.get("placed_gifts")
    if isinstance(raw_placed, list):
        for gid in raw_placed:
            s = str(gid).strip().lower()
            if s and s in unlocked and s not in placed:
                placed.append(s)
    else:
        placed = ["commission_board"]
    out["placed_gifts"] = placed

    out["sandbox_unlock_all"] = bool(src.get("sandbox_unlock_all", False))

    done: List[str] = []
    for cid in src.get("completed_commissions") or ():
        s = str(cid).strip()
        if s and s not in done:
            done.append(s)
    out["completed_commissions"] = done
    out["partial_checkins"] = max(0, int(src.get("partial_checkins", 0) or 0))
    out["total_commission_xp"] = max(0, int(src.get("total_commission_xp", 0) or 0))
    return out


def load_player_sanctuary(rooms_dir=None) -> Dict[str, Any]:
    """Load the player's own sanctuary room & gift shelf state."""
    p = _sanctuary_path(rooms_dir)
    if not p.is_file():
        return _normalize_sanctuary({})
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _normalize_sanctuary({})
    return _normalize_sanctuary(raw if isinstance(raw, dict) else {})


def save_player_sanctuary(data: Dict[str, Any], rooms_dir=None) -> Dict[str, Any]:
    """Normalize and atomically persist ``rooms/player_room/sanctuary.json``."""
    clean = _normalize_sanctuary(data)
    _atomic_write_text(_sanctuary_path(rooms_dir), json.dumps(clean, indent=2, ensure_ascii=False) + "\n")
    return clean


def set_sandbox_unlock_all(enabled: bool, rooms_dir=None) -> Dict[str, Any]:
    """Toggle testing/sandbox unlock override without erasing earned gifts."""
    sanc = load_player_sanctuary(rooms_dir=rooms_dir)
    sanc["sandbox_unlock_all"] = bool(enabled)
    return save_player_sanctuary(sanc, rooms_dir=rooms_dir)


def toggle_sanctuary_gift(prop_id: str, placed: bool, rooms_dir=None) -> Dict[str, Any]:
    """Display or store an unlocked gift prop inside the player's Sanctuary shelf."""
    clean_pid = str(prop_id or "").strip().lower()
    sanc = load_player_sanctuary(rooms_dir=rooms_dir)
    if not clean_pid or clean_pid not in sanc["unlocked_gifts"]:
        return sanc
    cur = list(sanc["placed_gifts"])
    if placed and clean_pid not in cur:
        cur.append(clean_pid)
    elif not placed and clean_pid in cur:
        cur.remove(clean_pid)
    sanc["placed_gifts"] = cur
    return save_player_sanctuary(sanc, rooms_dir=rooms_dir)


def list_commissions(
    app_id: Optional[str] = None,
    rooms_dir=None,
    include_all: bool = False,
) -> List[Dict[str, Any]]:
    """List micro-commissions enriched with completion & gift unlock flags."""
    sanc = load_player_sanctuary(rooms_dir=rooms_dir)
    done_set = set(sanc["completed_commissions"])
    gift_set = set(sanc["unlocked_gifts"])
    clean_app = sanitize_room_id(app_id) if app_id else ""

    out: List[Dict[str, Any]] = []
    for entry in COMMISSION_CATALOG:
        c_app = str(entry.get("app_id") or "*")
        if not include_all and clean_app and c_app not in (clean_app, "*"):
            continue
        item = dict(entry)
        item["completed"] = entry["id"] in done_set
        item["gift_unlocked"] = str(entry.get("gift_prop_id") or "") in gift_set
        out.append(item)
    return out


def complete_commission(
    commission_id: str,
    app_id: Optional[str] = None,
    partial: bool = False,
    rooms_dir=None,
) -> Dict[str, Any]:
    """Record zero-guilt partial progress (+5 XP) or full completion (+15 XP + Gift Unlock)."""
    cid = str(commission_id or "").strip()
    entry = _COMMISSION_MAP.get(cid)
    if entry is None:
        return {"ok": False, "error": f"Unknown commission: {cid!r}"}

    sanc = load_player_sanctuary(rooms_dir=rooms_dir)
    actor = sanitize_room_id(app_id) if app_id else sanitize_room_id(entry.get("app_id") or "pepako_puppet")
    if not actor or actor == "*":
        actor = "pepako_puppet"

    if partial:
        xp = int(entry.get("partial_xp", PARTIAL_CREDIT_XP) or PARTIAL_CREDIT_XP)
        sanc["partial_checkins"] = int(sanc.get("partial_checkins", 0) or 0) + 1
        sanc["total_commission_xp"] = int(sanc.get("total_commission_xp", 0) or 0) + xp
        saved = save_player_sanctuary(sanc, rooms_dir=rooms_dir)
        return {
            "ok": True,
            "commission_id": cid,
            "partial": True,
            "already_completed": False,
            "xp_awarded": xp,
            "unlocked_gift": "",
            "message": f"Opening the door is the hardest part — that genuinely counts! (+{xp} Bond XP)",
            "sanctuary": saved,
        }

    already_done = cid in sanc["completed_commissions"]
    if already_done:
        return {
            "ok": True,
            "commission_id": cid,
            "partial": False,
            "already_completed": True,
            "xp_awarded": 0,
            "unlocked_gift": "",
            "message": f"Already claimed '{entry['title']}' — re-open it anytime if you'd like another cozy pass.",
            "sanctuary": sanc,
        }

    xp = int(entry.get("reward_xp", FULL_COMMISSION_XP) or FULL_COMMISSION_XP)
    gift_id = str(entry.get("gift_prop_id") or "").strip().lower()
    new_gift = ""

    sanc["completed_commissions"].append(cid)
    sanc["total_commission_xp"] = int(sanc.get("total_commission_xp", 0) or 0) + xp
    if gift_id and gift_id not in sanc["unlocked_gifts"]:
        sanc["unlocked_gifts"].append(gift_id)
        if gift_id not in sanc["placed_gifts"]:
            sanc["placed_gifts"].append(gift_id)
        new_gift = gift_id

    saved = save_player_sanctuary(sanc, rooms_dir=rooms_dir)
    gift_txt = f" Gift unlocked: {gift_id.replace('_', ' ')}!" if new_gift else ""
    append_corridor_chronicle(
        "commission",
        [actor],
        f"Completed '{entry['title']}' (+{xp} XP).{gift_txt}",
        rooms_dir=rooms_dir,
    )
    return {
        "ok": True,
        "commission_id": cid,
        "partial": False,
        "already_completed": False,
        "xp_awarded": xp,
        "unlocked_gift": new_gift,
        "gift_prop_id": gift_id,
        "message": f"Nice! '{entry['title']}' done (+{xp} Bond XP).{gift_txt}",
        "sanctuary": saved,
    }


def reset_commission(commission_id: str, rooms_dir=None) -> Dict[str, Any]:
    """Re-open a completed commission for another round while keeping all earned gifts."""
    cid = str(commission_id or "").strip()
    sanc = load_player_sanctuary(rooms_dir=rooms_dir)
    if cid in sanc["completed_commissions"]:
        sanc["completed_commissions"] = [x for x in sanc["completed_commissions"] if x != cid]
    return save_player_sanctuary(sanc, rooms_dir=rooms_dir)
