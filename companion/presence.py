"""Zero-LLM natural presence helpers: micro-reactions, circadian & sleep conditions, silent observations, two-beat bubbles & debounce."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import time
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

from .rooms import sanitize_room_id

QUICK_GESTURES: Tuple[Tuple[str, str, str], ...] = (
    ("peek", "👀 Peek", "Capture your actual desktop screen and narrate what's on display"),
    ("listen", "👂 Listen", "Listen to 3s of live desktop audio via Audio Narrator (DSP + optional audio model)"),
    ("interact", "🤝 Interact", "Trigger a fun companion interaction right now (0 API tokens)"),
    ("thanks", "👍 Thanks", "Quick thanks & happy reaction (0 API tokens)"),
    ("wait", "⏳ Wait", "Pause check-ins for 5 min while you work/type (0 API tokens)"),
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


def detect_system_resume(
    prev_wall_ts: float,
    prev_mono_ts: float,
    now_wall_ts: float,
    now_mono_ts: float,
    jump_threshold_s: float = 45.0,
) -> Tuple[bool, float]:
    """Detect wake-from-suspend when wall clock leaps far ahead of monotonic uptime delta."""
    wall_dt = float(now_wall_ts) - float(prev_wall_ts)
    mono_dt = float(now_mono_ts) - float(prev_mono_ts)
    gap = wall_dt - mono_dt
    return (gap >= float(jump_threshold_s), max(0.0, gap))


def probe_system_load_norm(proc_root: str | Path = "/proc") -> float:
    """Fast (<1ms), zero-subprocess normalized system load score in [0.0, 1.0] from /proc."""
    import os

    root = Path(proc_root)
    cpu_norm = 0.0
    try:
        raw_la = (root / "loadavg").read_text(encoding="utf-8", errors="replace").split()
        if raw_la:
            la1 = float(raw_la[0])
            ncpu = max(1, int(os.cpu_count() or 1))
            cpu_norm = max(0.0, min(1.0, la1 / float(ncpu)))
    except (OSError, ValueError):
        pass

    mem_norm = 0.0
    try:
        vals: Dict[str, int] = {}
        for ln in (root / "meminfo").read_text(encoding="utf-8", errors="replace").splitlines():
            parts = ln.split()
            if len(parts) >= 2 and parts[0].endswith(":"):
                try:
                    vals[parts[0][:-1]] = int(parts[1])
                except ValueError:
                    continue
        total_kb = vals.get("MemTotal", 0)
        avail_kb = vals.get("MemAvailable", vals.get("MemFree", 0))
        if total_kb > 0:
            used_frac = max(0.0, min(1.0, (total_kb - avail_kb) / float(total_kb)))
            # Only start ramping thermal/load warmth once RAM passes 50% used
            mem_norm = max(0.0, min(1.0, (used_frac - 0.50) / 0.45))
    except OSError:
        pass

    return round(max(0.0, min(1.0, max(cpu_norm, mem_norm))), 3)


def is_in_comfort_cooldown(
    app_id: str,
    last_reply_ts: float,
    now: Optional[float] = None,
    cooldown_s: float = 45.0,
) -> bool:
    """Return True if the companion replied recently and should prefer silent cues over chatter."""
    if not last_reply_ts or float(last_reply_ts) <= 0.0:
        return False
    cur = time.monotonic() if now is None else float(now)
    return (cur - float(last_reply_ts)) < max(1.0, float(cooldown_s))


def probe_system_fatigue_metrics() -> Dict[str, Any]:
    """Fast, zero-subprocess read-only probe of uptime, RAM headroom, CPU thermal zones, and / disk %."""
    uptime_hours: Optional[float] = None
    try:
        raw_up = Path("/proc/uptime").read_text(encoding="utf-8", errors="replace").split()
        if raw_up:
            uptime_hours = round(float(raw_up[0]) / 3600.0, 2)
    except (OSError, ValueError):
        pass

    ram_avail_gb: Optional[float] = None
    ram_used_pct: Optional[float] = None
    try:
        vals: Dict[str, int] = {}
        for ln in Path("/proc/meminfo").read_text(encoding="utf-8", errors="replace").splitlines():
            parts = ln.split()
            if len(parts) >= 2 and parts[0].endswith(":"):
                try:
                    vals[parts[0][:-1]] = int(parts[1])
                except ValueError:
                    continue
        total_kb = vals.get("MemTotal", 0)
        avail_kb = vals.get("MemAvailable", vals.get("MemFree", 0))
        if total_kb > 0:
            ram_avail_gb = round(avail_kb / (1024.0 * 1024.0), 2)
            ram_used_pct = round(((total_kb - avail_kb) / total_kb) * 100.0, 1)
    except OSError:
        pass

    max_temp_c: Optional[float] = None
    therm_root = Path("/sys/class/thermal")
    if therm_root.is_dir():
        try:
            for tz in therm_root.glob("thermal_zone*/temp"):
                try:
                    raw_t = float(tz.read_text(encoding="utf-8", errors="replace").strip())
                    temp_c = raw_t / 1000.0 if raw_t > 200.0 else raw_t
                    if 0.0 < temp_c < 140.0 and (max_temp_c is None or temp_c > max_temp_c):
                        max_temp_c = round(temp_c, 1)
                except (OSError, ValueError):
                    continue
        except OSError:
            pass

    root_use_pct: Optional[float] = None
    try:
        du = shutil.disk_usage("/")
        if du.total > 0:
            root_use_pct = round((du.used / du.total) * 100.0, 1)
    except OSError:
        pass

    return {
        "uptime_hours": uptime_hours,
        "ram_avail_gb": ram_avail_gb,
        "ram_used_pct": ram_used_pct,
        "max_temp_c": max_temp_c,
        "root_use_pct": root_use_pct,
    }


def evaluate_sleep_condition(
    app_id: str,
    idle_s: float = 0.0,
    hour: Optional[int] = None,
    circadian_enabled: bool = True,
    just_resumed: bool = False,
    metrics: Optional[Dict[str, Any]] = None,
    long_idle_s: float = 420.0,
) -> Dict[str, Any]:
    """Determine whether ``app_id`` should drift into sleepy/asleep mood (with special fatigue rules for CachyOS-tan)."""
    aid = str(app_id or "").strip().lower()
    if just_resumed:
        return {
            "should_sleep": True,
            "mood": "asleep",
            "reason": "system_resume",
            "note": "PC just woke from sleep mode",
        }

    eff_idle_limit = max(60.0, float(long_idle_s or 420.0))
    if aid == "cachyos":
        eff_idle_limit = max(eff_idle_limit, 600.0)
    if float(idle_s or 0.0) >= eff_idle_limit:
        return {
            "should_sleep": True,
            "mood": "asleep",
            "reason": "long_idle",
            "note": "Long quiet period (display off / AFK)",
        }

    if aid == "cachyos":
        m = metrics if isinstance(metrics, dict) else {}
        ram_avail = m.get("ram_avail_gb")
        if ram_avail is not None and float(ram_avail) < 2.0:
            return {
                "should_sleep": True,
                "mood": "asleep",
                "reason": "low_ram",
                "note": f"Low free RAM ({float(ram_avail):.1f} GiB)",
            }
        max_temp = m.get("max_temp_c")
        if max_temp is not None and float(max_temp) >= 80.0:
            return {
                "should_sleep": True,
                "mood": "asleep",
                "reason": "high_temp",
                "note": f"High system temp ({float(max_temp):.0f}°C)",
            }
        uptime_h = m.get("uptime_hours")
        if uptime_h is not None and float(uptime_h) >= 72.0:
            return {
                "should_sleep": True,
                "mood": "asleep",
                "reason": "long_uptime",
                "note": f"PC up for {float(uptime_h):.0f}h without reboot",
            }
        root_pct = m.get("root_use_pct")
        if root_pct is not None and float(root_pct) >= 96.0:
            return {
                "should_sleep": True,
                "mood": "asleep",
                "reason": "disk_pressure",
                "note": f"Root disk at {float(root_pct):.0f}% (cache/storage heavy)",
            }
        return {"should_sleep": False, "mood": "idle", "reason": "awake", "note": ""}

    if circadian_enabled:
        circ = compute_circadian_profile(hour=hour)
        if circ["phase"] == "late_night":
            return {
                "should_sleep": True,
                "mood": "sleepy",
                "reason": "late_night",
                "note": "Late-night hours",
            }
    return {"should_sleep": False, "mood": "idle", "reason": "awake", "note": ""}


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

        # Git / Copilot peer milestones
        if aid == "github_copilot":
            new_sha = str(new_state.get("last_commit_sha") or "").strip()
            prev_sha = str(prev.get("last_commit_sha") or "").strip()
            if new_sha and prev_sha and new_sha != prev_sha and self._can_fire(aid, "git_commit_landed", ts):
                return {
                    "kind": "git_commit_landed",
                    "mood": "happy",
                    "particle": "sparkle",
                    "motion_trigger": "happy_dance",
                    "play_blip": True,
                    "silent_only": True,
                    "silent_note": f"New git commit landed ({new_sha[:8]})",
                    "is_transition_boundary": True,
                }
            prev_dirty = int(prev.get("dirty_count") or 0)
            new_dirty = int(new_state.get("dirty_count") or 0)
            if prev_dirty > 0 and new_dirty == 0 and self._can_fire(aid, "git_tree_clean", ts):
                return {
                    "kind": "git_tree_clean",
                    "mood": "happy",
                    "particle": "sparkle",
                    "motion_trigger": "poke",
                    "play_blip": True,
                    "silent_only": True,
                    "silent_note": "Working tree is clean (0 dirty files)",
                    "is_transition_boundary": True,
                }
            if str(new_state.get("test_status") or "").lower() == "pass" and str(prev.get("test_status") or "").lower() != "pass":
                if self._can_fire(aid, "tests_passed", ts):
                    return {
                        "kind": "tests_passed",
                        "mood": "happy",
                        "particle": "sparkle",
                        "motion_trigger": "happy_dance",
                        "play_blip": True,
                        "silent_only": True,
                        "silent_note": "Test suite passed cleanly!",
                        "is_transition_boundary": True,
                    }
            return None

        # Kdenlive missing-media recovery
        if aid == "kdenlive":
            prev_miss = int(prev.get("missing_clips") or 0)
            new_miss = int(new_state.get("missing_clips") or 0)
            if prev_miss > 0 and new_miss == 0 and self._can_fire(aid, "kdenlive_media_fixed", ts):
                return {
                    "kind": "kdenlive_media_fixed",
                    "mood": "happy",
                    "particle": "sparkle",
                    "motion_trigger": "happy_dance",
                    "play_blip": True,
                    "silent_only": True,
                    "silent_note": "All Kdenlive timeline clips are online (0 missing)",
                    "is_transition_boundary": True,
                }
            return None

        # Obsidian vault note updates
        if aid == "obsidian":
            prev_cnt = int(prev.get("note_count") or 0)
            new_cnt = int(new_state.get("note_count") or 0)
            if ((prev_cnt > 0 and new_cnt > prev_cnt) or bool(new_state.get("daily_updated"))) and self._can_fire(aid, "obsidian_note_saved", ts):
                return {
                    "kind": "obsidian_note_saved",
                    "mood": "happy",
                    "particle": "sparkle",
                    "motion_trigger": "poke",
                    "play_blip": True,
                    "silent_only": True,
                    "silent_note": f"Obsidian vault updated ({new_cnt} notes)",
                    "is_transition_boundary": True,
                }
            return None

        # Video study player bookmarks
        if aid == "video_player":
            prev_bm = int(prev.get("bookmark_count") or 0)
            new_bm = int(new_state.get("bookmark_count") or 0)
            if new_bm > prev_bm and self._can_fire(aid, "video_bookmark_added", ts):
                return {
                    "kind": "video_bookmark_added",
                    "mood": "happy",
                    "particle": "sparkle",
                    "motion_trigger": "poke",
                    "play_blip": True,
                    "silent_only": True,
                    "silent_note": f"Saved video timestamp bookmark (#{new_bm})",
                    "is_transition_boundary": True,
                }
            return None

        # LibreSprite / Aseprite pixel-art milestones
        if aid == "libresprite":
            if bool(new_state.get("sheet_exported")) and self._can_fire(aid, "sheet_exported", ts):
                return {
                    "kind": "sheet_exported",
                    "mood": "happy",
                    "particle": "sparkle",
                    "motion_trigger": "happy_dance",
                    "play_blip": True,
                    "silent_only": True,
                    "silent_note": "Exported clean spritesheet from LibreSprite",
                    "is_transition_boundary": True,
                }
            if bool(new_state.get("pixel_clean")) and not bool(prev.get("pixel_clean")) and self._can_fire(aid, "pixel_clean", ts):
                return {
                    "kind": "pixel_clean",
                    "mood": "happy",
                    "particle": "sparkle",
                    "motion_trigger": "poke",
                    "play_blip": True,
                    "silent_only": True,
                    "silent_note": "Sprite passed pixel hygiene check!",
                    "is_transition_boundary": True,
                }
            return None
        return None


class SilentObservationLog:
    """Bounded per-app ring buffer of quiet observations & quick gestures (optionally persisted to observations.jsonl)."""

    def __init__(
        self,
        max_items: int = 8,
        ttl_s: float = 2700.0,
        rooms_dir: Optional[Path | str] = None,
        max_persisted: int = 40,
    ):
        self.max_items = max(1, int(max_items))
        self.ttl_s = max(60.0, float(ttl_s))
        self.rooms_dir = Path(rooms_dir) if rooms_dir is not None else None
        self.max_persisted = max(self.max_items, int(max_persisted))
        self._items: Dict[str, Deque[Tuple[float, str, str]]] = {}
        self._loaded_apps: set[str] = set()

    def _log_path(self, aid: str) -> Optional[Path]:
        if self.rooms_dir is None:
            return None
        return self.rooms_dir / sanitize_room_id(aid) / "observations.jsonl"

    def _ensure_loaded(self, aid: str) -> None:
        if self.rooms_dir is None or aid in self._loaded_apps:
            return
        self._loaded_apps.add(aid)
        p = self._log_path(aid)
        if p is None or not p.is_file():
            return
        wall_now = time.time()
        dq = self._items.setdefault(aid, deque(maxlen=self.max_items))
        try:
            lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            return
        for raw in lines[-self.max_persisted :]:
            raw = raw.strip()
            if not raw:
                continue
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict):
                continue
            note = " ".join(str(rec.get("note") or "").split())[:180]
            if not note:
                continue
            try:
                ts = float(rec.get("ts") or 0.0)
            except (TypeError, ValueError):
                continue
            if ts <= 0.0 or (wall_now - ts) > self.ttl_s:
                continue
            kind = str(rec.get("kind") or "observation").strip().lower()
            dq.append((ts, note, kind))

    def _persist_entry(self, aid: str, ts: float, note: str, kind: str) -> None:
        p = self._log_path(aid)
        if p is None:
            return
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            rec = {
                "ts": round(float(ts), 3),
                "iso": datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat(),
                "kind": kind,
                "note": note,
            }
            existing: List[str] = []
            if p.is_file():
                try:
                    existing = [ln for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
                except OSError:
                    existing = []
            existing.append(json.dumps(rec, ensure_ascii=False))
            trimmed = existing[-self.max_persisted :]
            tmp = p.with_name(f".{p.name}.tmp")
            tmp.write_text("\n".join(trimmed) + "\n", encoding="utf-8")
            tmp.replace(p)
        except OSError:
            pass

    def _now_ts(self, now: Optional[float]) -> float:
        if now is not None:
            return float(now)
        return time.time() if self.rooms_dir is not None else time.monotonic()

    def _prune(self, aid: str, now: float) -> Deque[Tuple[float, str, str]]:
        self._ensure_loaded(aid)
        dq = self._items.setdefault(aid, deque(maxlen=self.max_items))
        while dq and (now - dq[0][0]) > self.ttl_s:
            dq.popleft()
        return dq

    def add(self, app_id: str, note: str, now: Optional[float] = None, kind: str = "observation") -> None:
        clean_note = " ".join(str(note or "").split())[:180]
        if not clean_note:
            return
        clean_kind = str(kind or "observation").strip().lower()[:32]
        aid = sanitize_room_id(app_id or "global")
        ts = self._now_ts(now)
        dq = self._prune(aid, ts)
        if dq and dq[-1][1] == clean_note:
            dq[-1] = (ts, clean_note, clean_kind)
            self._persist_entry(aid, ts, clean_note, clean_kind)
            return
        dq.append((ts, clean_note, clean_kind))
        self._persist_entry(aid, ts, clean_note, clean_kind)

    def recent_entries(self, app_id: str, now: Optional[float] = None, limit: int = 8) -> List[Dict[str, Any]]:
        aid = sanitize_room_id(app_id or "global")
        ts = self._now_ts(now)
        dq = self._prune(aid, ts)
        cap = max(1, int(limit))
        return [{"ts": t, "note": text, "kind": kind} for t, text, kind in list(dq)[-cap:]]

    def recent(self, app_id: str, now: Optional[float] = None, limit: int = 4) -> List[str]:
        return [item["note"] for item in self.recent_entries(app_id, now=now, limit=limit)]

    def format_context_snippet(self, app_id: str, now: Optional[float] = None, limit: int = 4) -> str:
        notes = self.recent(app_id, now=now, limit=limit)
        if not notes:
            return ""
        lines = ["Recent Quiet Observations & Interactions (logged silently; reference naturally only if relevant):"]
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
