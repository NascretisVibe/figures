"""Zero-LLM natural presence helpers: micro-reactions, circadian arc, silent observations, two-beat bubbles & debounce."""

from __future__ import annotations

from collections import deque
from datetime import datetime
import re
import time
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

QUICK_GESTURES: Tuple[Tuple[str, str, str], ...] = (
    ("look", "👀 Look", "Ask companion to check current app/tab/screenshot"),
    ("thumbs", "👍", "Quick thumbs-up reaction (0 API tokens)"),
    ("quiet", "🤫 Quiet", "Toggle Hold / DND quiet mode (0 API tokens)"),
    ("brb", "☕ BRB", "Step away: enable Hold & sleepy pose (0 API tokens)"),
)

_CANVAS_APPS = frozenset({"gimp", "krita", "inkscape", "audacity"})
_SYS_WARN_TOKENS = ("failed", "error", "99%", "98%", "100%")
_SENTENCE_SPLIT_RE = re.compile(r"([.!?…]+)\s+")


def compute_circadian_profile(hour: Optional[int] = None) -> Dict[str, Any]:
    """Return subtle time-of-day energy, idle mood, and voice pacing multipliers."""
    h = int(datetime.now().hour if hour is None else hour) % 24
    if 0 <= h < 5:
        return {
            "phase": "late_night",
            "idle_mood": "sleepy",
            "voice_pitch_mult": 0.92,
            "voice_speed_mult": 0.90,
            "energy": "chill",
        }
    if 5 <= h < 12:
        return {
            "phase": "morning",
            "idle_mood": "happy",
            "voice_pitch_mult": 1.03,
            "voice_speed_mult": 1.03,
            "energy": "bright",
        }
    if 12 <= h < 22:
        return {
            "phase": "day",
            "idle_mood": "idle",
            "voice_pitch_mult": 1.0,
            "voice_speed_mult": 1.0,
            "energy": "normal",
        }
    return {
        "phase": "wind_down",
        "idle_mood": "idle",
        "voice_pitch_mult": 0.96,
        "voice_speed_mult": 0.95,
        "energy": "calm",
    }


class MicroReactionEngine:
    """Deterministic zero-LLM micro-reaction evaluator for live bridge state diffs."""

    def __init__(self, cooldown_s: float = 90.0):
        self.cooldown_s = max(5.0, float(cooldown_s))
        self._last_fired: Dict[Tuple[str, str], float] = {}
        self._churn_ts: Dict[str, Deque[float]] = {}

    def _can_fire(self, app_id: str, kind: str, now: float) -> bool:
        key = (app_id, kind)
        prev = self._last_fired.get(key)
        if prev is not None and (now - prev) < self.cooldown_s:
            return False
        self._last_fired[key] = now
        return True

    def evaluate(
        self,
        app_id: str,
        prev_state: Optional[Dict[str, Any]],
        new_state: Optional[Dict[str, Any]],
        now: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        """Inspect a state transition and return a lightweight micro-reaction dict (or None)."""
        if not isinstance(new_state, dict) or not new_state:
            return None
        aid = str(app_id or new_state.get("app") or "").strip().lower()
        if not aid:
            return None
        ts = time.monotonic() if now is None else float(now)
        prev = prev_state if isinstance(prev_state, dict) else {}

        # Firefox browser tells
        if aid == "firefox" or new_state.get("source") == "firefox_webext":
            tab_count = int(new_state.get("tab_count") or 0)
            prev_tabs = int(prev.get("tab_count") or 0)
            audible = int(new_state.get("audible_count") or 0)
            prev_audible = int(prev.get("audible_count") or 0)

            if prev_tabs > 0 and (prev_tabs - tab_count) >= 4 and self._can_fire(aid, "ff_tabs_cleared", ts):
                closed = prev_tabs - tab_count
                return {
                    "kind": "ff_tabs_cleared",
                    "mood": "happy",
                    "particle": "sparkle",
                    "motion_trigger": "happy_dance",
                    "play_blip": True,
                    "silent_note": f"Closed {closed} tabs in Firefox",
                    "is_transition_boundary": True,
                }
            if audible >= 2 and audible > prev_audible and self._can_fire(aid, "ff_audible", ts):
                return {
                    "kind": "ff_audible",
                    "mood": "alert",
                    "particle": "music",
                    "motion_trigger": "poke",
                    "play_blip": True,
                    "silent_note": f"{audible} audible Firefox tabs playing",
                    "is_transition_boundary": False,
                }
            if tab_count >= 25 and (prev_tabs < 25 or (tab_count - prev_tabs) >= 5):
                if self._can_fire(aid, "ff_many_tabs", ts):
                    return {
                        "kind": "ff_many_tabs",
                        "mood": "thinking",
                        "particle": "question",
                        "motion_trigger": "spin_gaze",
                        "play_blip": True,
                        "silent_note": f"Firefox has {tab_count} tabs open",
                        "is_transition_boundary": False,
                    }
            return None

        # Canvas/creative app tells
        if aid in _CANVAS_APPS:
            doc_name = str(new_state.get("image_name") or new_state.get("doc_name") or "document")
            if prev.get("dirty") is True and new_state.get("dirty") is False:
                if self._can_fire(aid, "doc_saved", ts):
                    return {
                        "kind": "doc_saved",
                        "mood": "happy",
                        "particle": "sparkle",
                        "motion_trigger": "happy_dance",
                        "play_blip": True,
                        "silent_note": f"Saved '{doc_name}' in {aid}",
                        "is_transition_boundary": True,
                    }
            dq = self._churn_ts.setdefault(aid, deque(maxlen=12))
            if prev:
                dq.append(ts)
                while dq and (ts - dq[0]) > 15.0:
                    dq.popleft()
                if len(dq) >= 4 and self._can_fire(aid, "rapid_churn", ts):
                    return {
                        "kind": "rapid_churn",
                        "mood": "thinking",
                        "particle": "question",
                        "motion_trigger": "spin_gaze",
                        "play_blip": True,
                        "silent_note": f"Rapid editing/undo streak in {aid}",
                        "is_transition_boundary": False,
                    }
            return None

        # System / KDE / Antigravity tells
        if aid == "cachyos" or aid.startswith("kde_") or aid.startswith("antigravity"):
            summ_low = str(new_state.get("summary") or "").lower()
            if summ_low and any(tok in summ_low for tok in _SYS_WARN_TOKENS):
                if self._can_fire(aid, "sys_alert", ts):
                    return {
                        "kind": "sys_alert",
                        "mood": "alert",
                        "particle": "sparkle",
                        "motion_trigger": "poke",
                        "play_blip": True,
                        "silent_note": f"Noticed warning/pressure in {aid}",
                        "is_transition_boundary": False,
                    }
        return None


class SilentObservationLog:
    """Bounded per-app ring buffer of quiet observations injected into the next user turn."""

    def __init__(self, max_items: int = 8, ttl_s: float = 2700.0):
        self.max_items = max(1, int(max_items))
        self.ttl_s = max(60.0, float(ttl_s))
        self._items: Dict[str, Deque[Tuple[float, str]]] = {}

    def _prune(self, aid: str, now: float) -> Deque[Tuple[float, str]]:
        dq = self._items.setdefault(aid, deque(maxlen=self.max_items))
        while dq and (now - dq[0][0]) > self.ttl_s:
            dq.popleft()
        return dq

    def add(self, app_id: str, note: str, now: Optional[float] = None) -> None:
        clean_note = " ".join(str(note or "").split())[:180]
        if not clean_note:
            return
        aid = str(app_id or "global").strip().lower()
        ts = time.monotonic() if now is None else float(now)
        dq = self._prune(aid, ts)
        if dq and dq[-1][1] == clean_note:
            dq[-1] = (ts, clean_note)
            return
        dq.append((ts, clean_note))

    def recent(self, app_id: str, now: Optional[float] = None, limit: int = 4) -> List[str]:
        aid = str(app_id or "global").strip().lower()
        ts = time.monotonic() if now is None else float(now)
        dq = self._prune(aid, ts)
        cap = max(1, int(limit))
        return [text for _t, text in list(dq)[-cap:]]

    def format_context_snippet(self, app_id: str, now: Optional[float] = None, limit: int = 4) -> str:
        notes = self.recent(app_id, now=now, limit=limit)
        if not notes:
            return ""
        lines = ["Recent Quiet Observations (noticed silently; reference naturally only if relevant):"]
        lines.extend(f"- {n}" for n in notes)
        return "\n".join(lines)


def split_two_beat_reply(text: str, mode: str = "buddy") -> Tuple[str, str, int]:
    """Split a short casual reply into two conversational beats (beat1, beat2, delay_ms)."""
    raw = str(text or "").strip()
    eff_mode = str(mode or "buddy").strip().lower()
    if eff_mode not in ("buddy", "auto", "roast"):
        return raw, "", 0
    if len(raw) < 40 or len(raw) > 260:
        return raw, "", 0
    if "```" in raw or "http://" in raw or "https://" in raw:
        return raw, "", 0
    if re.search(r"\n(?:\d+\.|-|\*)\s+", raw):
        return raw, "", 0
    m = _SENTENCE_SPLIT_RE.search(raw)
    if not m:
        return raw, "", 0
    beat1 = raw[: m.end(1)].strip()
    beat2 = raw[m.end() :].strip()
    if len(beat1) < 8 or len(beat1) > 95 or len(beat2) < 12:
        return raw, "", 0
    delay_ms = max(650, min(1400, 450 + len(beat1) * 14))
    return beat1, beat2, delay_ms


class TextingDebounceBuffer:
    """Combines rapid consecutive chat lines/attachments into one turn after a quiet pause."""

    def __init__(self, delay_ms: int = 1800):
        self.delay_ms = max(400, int(delay_ms))
        self.pending_texts: List[str] = []
        self.pending_media: List[Dict[str, Any]] = []

    def enqueue(self, text: str, media: Optional[Sequence[Dict[str, Any]]] = None) -> int:
        clean = str(text or "").strip()
        if clean:
            self.pending_texts.append(clean)
        for item in media or ():
            if isinstance(item, dict):
                self.pending_media.append(item)
        return len(self.pending_texts) + (1 if (not self.pending_texts and self.pending_media) else 0)

    def has_pending(self) -> bool:
        return bool(self.pending_texts or self.pending_media)

    def flush(self) -> Tuple[str, List[Dict[str, Any]]]:
        merged_text = "\n".join(self.pending_texts).strip()
        merged_media = list(self.pending_media)
        self.pending_texts.clear()
        self.pending_media.clear()
        return merged_text, merged_media
