"""Opt-in proactive check-ins, Hold/DND gating, fullscreen detection, and cheap Screen Narrator."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
import time
from typing import Any, Dict, Optional, Sequence, Tuple

from ai_lab.config import get_api_key
from ai_lab.providers import chat_complete, extract_json_block
from shared.ai_lab.pngtuber import VALID_MOODS


def is_fullscreen_window_active(runner=None) -> bool:
    """Best-effort check whether the active desktop window is fullscreen (always fails open False)."""
    exec_fn = runner or subprocess.run
    use_which = runner is None

    if (not use_which) or shutil.which("hyprctl"):
        try:
            proc = exec_fn(
                ["hyprctl", "activewindow", "-j"],
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            if proc.returncode == 0 and (proc.stdout or "").strip():
                doc = json.loads(proc.stdout)
                if isinstance(doc, dict) and bool(doc.get("fullscreen")):
                    return True
        except Exception:
            pass

    if (not use_which) or shutil.which("xprop"):
        try:
            root_p = exec_fn(
                ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            if root_p.returncode == 0 and "0x" in (root_p.stdout or ""):
                wid = root_p.stdout.strip().split()[-1].rstrip(",")
                if wid.startswith("0x") and wid != "0x0":
                    st_p = exec_fn(
                        ["xprop", "-id", wid, "_NET_WM_STATE"],
                        capture_output=True,
                        text=True,
                        timeout=1.0,
                        check=False,
                    )
                    if st_p.returncode == 0 and "_NET_WM_STATE_FULLSCREEN" in (st_p.stdout or ""):
                        return True
        except Exception:
            pass

    return False


class ProactiveController:
    """Gates opt-in proactive companion check-ins and rolling Screen Narrator pings."""

    def __init__(
        self,
        typing_grace_s: float = 12.0,
        random_min_s: float = 300.0,
        random_max_s: float = 1080.0,
        boundary_ttl_s: float = 45.0,
        rng: Optional[random.Random] = None,
    ):
        self.hold_enabled: bool = False
        self.last_typing_ts: float = 0.0
        self.last_proactive_ts: float = 0.0
        self.last_narrator_ts: float = 0.0
        self.typing_grace_s: float = max(1.0, float(typing_grace_s))
        self.random_min_s: float = max(10.0, float(random_min_s))
        self.random_max_s: float = max(self.random_min_s, float(random_max_s))
        self.boundary_ttl_s: float = max(5.0, float(boundary_ttl_s))
        self._rng: random.Random = rng or random.Random()
        self.last_boundary_ts: float = 0.0
        self.last_boundary_reason: str = ""
        self.next_random_check_ts: float = 0.0
        self.snooze_until_ts: float = 0.0

    def snooze(self, seconds: float = 300.0, now: Optional[float] = None) -> float:
        ts = time.monotonic() if now is None else float(now)
        self.snooze_until_ts = ts + max(5.0, float(seconds or 300.0))
        return self.snooze_until_ts

    def schedule_next_random_check(self, now: float) -> float:
        self.next_random_check_ts = float(now) + self._rng.uniform(self.random_min_s, self.random_max_s)
        return self.next_random_check_ts

    def note_transition_boundary(self, reason: str = "pause", now: Optional[float] = None) -> None:
        self.last_boundary_ts = time.monotonic() if now is None else float(now)
        self.last_boundary_reason = str(reason or "pause")[:48]

    def has_recent_boundary(self, now: float) -> bool:
        return self.last_boundary_ts > 0.0 and (float(now) - self.last_boundary_ts) <= self.boundary_ttl_s

    def should_trigger_random_check(
        self,
        now: float,
        random_checks_enabled: bool,
        fullscreen_active: bool = False,
        require_boundary: bool = True,
    ) -> Tuple[bool, str]:
        """Gate jittered random checks on Hold, typing grace, fullscreen, and natural transition boundaries."""
        if not random_checks_enabled:
            return False, "disabled"
        if self.hold_enabled:
            return False, "hold"
        if self.snooze_until_ts > 0.0 and now < self.snooze_until_ts:
            return False, "snoozed"
        if self.last_typing_ts > 0.0 and (now - self.last_typing_ts) < self.typing_grace_s:
            return False, "typing"
        if fullscreen_active:
            return False, "fullscreen"
        if self.next_random_check_ts <= 0.0:
            self.schedule_next_random_check(now)
            return False, "scheduled"
        if now < self.next_random_check_ts:
            return False, "waiting"
        if require_boundary and (not self.has_recent_boundary(now)) and (now - self.next_random_check_ts) < 120.0:
            return False, "awaiting_boundary"
        return True, self.last_boundary_reason or "fallback_idle"

    def note_random_check_fired(self, now: Optional[float] = None) -> None:
        ts = time.monotonic() if now is None else float(now)
        self.last_boundary_ts = 0.0
        self.last_boundary_reason = ""
        self.schedule_next_random_check(ts)

    def set_hold(self, enabled: bool) -> None:
        self.hold_enabled = bool(enabled)

    def note_user_typing(self, now: Optional[float] = None) -> None:
        self.last_typing_ts = time.monotonic() if now is None else float(now)

    def note_proactive_fired(self, now: Optional[float] = None) -> None:
        self.last_proactive_ts = time.monotonic() if now is None else float(now)

    def note_narrator_fired(self, now: Optional[float] = None) -> None:
        self.last_narrator_ts = time.monotonic() if now is None else float(now)

    def should_trigger(
        self,
        now: float,
        idle_s: float,
        proactive_enabled: bool,
        cooldown_s: float = 180.0,
        fullscreen_active: bool = False,
    ) -> Tuple[bool, str]:
        """Return (allowed, reason) checking enable flag, Hold/DND, typing grace, fullscreen, and cooldown."""
        if not proactive_enabled:
            return False, "disabled"
        if self.hold_enabled:
            return False, "hold"
        if self.snooze_until_ts > 0.0 and now < self.snooze_until_ts:
            return False, "snoozed"
        if self.last_typing_ts > 0.0 and (now - self.last_typing_ts) < self.typing_grace_s:
            return False, "typing"
        if fullscreen_active:
            return False, "fullscreen"
        cd = max(10.0, float(cooldown_s))
        if idle_s < cd or (self.last_proactive_ts > 0.0 and (now - self.last_proactive_ts) < cd):
            return False, "cooldown"
        return True, "ready"


def build_narrator_digest_prompt(
    app_id: str,
    recent_actions: Optional[Sequence[str]] = None,
    app_state: Optional[Dict[str, Any]] = None,
    interval_s: int = 60,
) -> str:
    """Build a compact prompt summarizing recent activity for a cheap/free Narrator model."""
    actions = [str(a).strip() for a in (recent_actions or ()) if str(a).strip()][-8:]
    state_summary = ""
    if isinstance(app_state, dict):
        state_summary = str(app_state.get("summary") or app_state.get("image_name") or "").strip()[:240]
    parts = [
        f"App: {app_id}",
        f"Window: last {int(interval_s)}s",
        f"State: {state_summary or '(none)'}",
        "Recent actions:\n" + ("\n".join(f"- {a}" for a in actions) if actions else "- (quiet)"),
        "Decide if it is genuinely worth starting a brief 1-sentence casual check-in. "
        'Reply JSON ONLY: {"speak":false,"digest":"1 short sentence","opener":"","mood":"idle|happy|thinking|sleepy|alert"}',
    ]
    return "\n\n".join(parts)


def run_screen_narrator(
    app_id: str,
    config: Optional[Dict[str, Any]],
    recent_actions: Optional[Sequence[str]] = None,
    app_state: Optional[Dict[str, Any]] = None,
    chat_fn=None,
    interval_s: int = 60,
) -> Dict[str, Any]:
    """Run a tiny low-cost Screen Narrator check returning speak/digest/opener/mood."""
    cfg = config or {}
    provider = str(cfg.get("companion_provider") or "gemini").strip().lower()
    model = str(cfg.get("companion_general_model") or "gemma-4-31b-it").strip()
    api_key = get_api_key(cfg, provider) if chat_fn is None else "test-key"
    prompt = build_narrator_digest_prompt(
        app_id=app_id,
        recent_actions=recent_actions,
        app_state=app_state,
        interval_s=interval_s,
    )
    call_fn = chat_fn or chat_complete
    try:
        resp = call_fn(
            provider=provider,
            api_key=api_key,
            model=model,
            system_prompt="You are a concise background activity narrator. Output JSON only.",
            user_prompt=prompt,
            temperature=0.2,
            max_tokens=256,
            timeout=20,
            thinking_level="none",
        )
    except Exception as exc:
        return {"ok": False, "speak": False, "digest": "", "opener": "", "mood": "idle", "error": str(exc)[:200]}

    raw = str((resp or {}).get("text") or "").strip()
    try:
        parsed = extract_json_block(raw)
    except ValueError:
        parsed = None
    if not isinstance(parsed, dict):
        return {"ok": True, "speak": False, "digest": raw[:140], "opener": "", "mood": "idle"}
    mood = str(parsed.get("mood") or "idle").strip().lower()
    if mood not in VALID_MOODS:
        mood = "idle"
    opener = str(parsed.get("opener") or "").strip()[:220]
    speak = bool(parsed.get("speak", False)) and bool(opener)
    return {
        "ok": True,
        "speak": speak,
        "digest": str(parsed.get("digest") or "").strip()[:220],
        "opener": opener,
        "mood": mood,
    }


def run_gemma_passive_reporter(
    app_id: str,
    config: Optional[Dict[str, Any]] = None,
    recent_actions: Optional[Sequence[str]] = None,
    app_state: Optional[Dict[str, Any]] = None,
    require_paid_model: bool = False,
    chat_fn=None,
) -> Dict[str, Any]:
    """Low-cost passive reporter pinned to Gemma 4 (skips rooms locked to require_paid_model)."""
    if require_paid_model:
        return {"ok": False, "skipped": True, "reason": "require_paid_model"}
    cfg = config or {}
    model = str(cfg.get("companion_passive_reporter_model") or "gemma-4-31b-it").strip() or "gemma-4-31b-it"
    api_key = get_api_key(cfg, "gemini") if chat_fn is None else "test-key"
    if not api_key and chat_fn is None:
        return {"ok": False, "skipped": True, "reason": "missing_gemini_key"}
    actions = [str(a).strip() for a in (recent_actions or ()) if str(a).strip()][-6:]
    state_hint = ""
    if isinstance(app_state, dict):
        state_hint = str(
            app_state.get("active_title")
            or app_state.get("active_domain")
            or app_state.get("image_name")
            or app_state.get("doc_name")
            or app_state.get("summary")
            or ""
        )[:200]
    prompt = (
        f"App: {app_id}\n"
        f"Current focus: {state_hint or '(quiet)'}\n"
        f"Recent actions: {', '.join(actions) if actions else '(none)'}\n"
        "Write ONE short passive observation note (do NOT interrupt chat unless genuinely urgent). "
        'Reply JSON ONLY: {"note":"1 short sentence","mood":"idle|happy|thinking|sleepy|alert","urgent":false}'
    )
    call_fn = chat_fn or chat_complete
    try:
        resp = call_fn(
            provider="gemini",
            api_key=api_key,
            model=model,
            system_prompt="You are a quiet background observer for desktop companions. Output JSON only.",
            user_prompt=prompt,
            temperature=0.2,
            max_tokens=140,
            timeout=18,
            thinking_level="none",
        )
    except Exception as exc:
        return {"ok": False, "skipped": False, "error": str(exc)[:200], "model": model}
    raw = str((resp or {}).get("text") or "").strip()
    try:
        parsed = extract_json_block(raw)
    except ValueError:
        parsed = None
    if not isinstance(parsed, dict):
        return {"ok": True, "note": raw[:140], "mood": "idle", "urgent": False, "model": model}
    mood = str(parsed.get("mood") or "idle").strip().lower()
    if mood not in VALID_MOODS:
        mood = "idle"
    return {
        "ok": True,
        "note": str(parsed.get("note") or "").strip()[:180],
        "mood": mood,
        "urgent": bool(parsed.get("urgent", False)),
        "model": model,
    }
