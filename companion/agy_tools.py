"""Safe `/usr/bin/agy` CLI helpers for Antigravity-tan (quota, plugins, slash hints, launcher)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

DEFAULT_AGY_PLUGINS_DIR = Path.home() / ".gemini" / "config" / "plugins"
RESERVED_THEME_LABELS = frozenset(
    {
        "default",
        "catppuccin",
        "everforest",
        "gruvbox material",
        "default light",
        "legacy light",
        "one light",
        "solarized light",
        "default dark",
        "legacy dark",
        "dracula",
        "monokai",
        "nord",
        "one dark pro",
        "solarized dark",
        "tokyo night",
        "vesper",
    }
)
_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")

ALLOWED_PLUGIN_ACTIONS = ("enable", "disable", "install", "uninstall")
_SAFE_TARGET_RE = re.compile(r"^[A-Za-z0-9._/@:-]+$")
_ANSI_RE = re.compile(r"\x1B\[[0-?]*[ -/]*[@-~]")
_SPINNER_RE = re.compile(r"[\u2800-\u28ff]+")
_QUOTA_LINE_RE = re.compile(
    r"(?P<group>Gemini Models|Claude and GPT models)\s+"
    r"(?P<window>Weekly Limit Remaining|Five Hour Limit Remaining)\s+"
    r"(?P<pct>\d+)%(?:\s+(?P<reset>.+))?$",
    re.IGNORECASE,
)


def _clean_cli_text(raw: str) -> str:
    no_ansi = _ANSI_RE.sub("", raw or "")
    # Replace \r segments and spinner frames
    lines = []
    for chunk in no_ansi.replace("\r", "\n").splitlines():
        cleaned = _SPINNER_RE.sub("", chunk).strip()
        if not cleaned or cleaned.lower() == "fetching usage...":
            continue
        lines.append(cleaned)
    return "\n".join(lines)


def parse_agy_usage_output(raw_text: str) -> Dict[str, Any]:
    """Parse ``agy usage`` terminal output into structured quota fields and warning tier."""
    cleaned = _clean_cli_text(raw_text)
    gemini = {"weekly_pct": None, "weekly_reset": "", "five_hour_pct": None, "five_hour_reset": ""}
    claude_gpt = {"weekly_pct": None, "weekly_reset": "", "five_hour_pct": None, "five_hour_reset": ""}

    for line in cleaned.splitlines():
        m = _QUOTA_LINE_RE.search(line)
        if not m:
            continue
        grp = m.group("group").lower()
        win = m.group("window").lower()
        pct = int(m.group("pct"))
        reset = (m.group("reset") or "").strip()
        bucket = gemini if "gemini" in grp else claude_gpt
        if "weekly" in win:
            bucket["weekly_pct"] = pct
            bucket["weekly_reset"] = reset
        else:
            bucket["five_hour_pct"] = pct
            bucket["five_hour_reset"] = reset

    parsed_any = any(
        val is not None
        for val in (
            gemini["weekly_pct"],
            gemini["five_hour_pct"],
            claude_gpt["weekly_pct"],
            claude_gpt["five_hour_pct"],
        )
    )
    if not parsed_any:
        return {
            "ok": False,
            "gemini": gemini,
            "claude_gpt": claude_gpt,
            "warning_level": "ok",
            "summary": cleaned or "Could not parse agy usage output.",
            "raw": cleaned,
        }

    w_pct = gemini["weekly_pct"]
    fh_pct = gemini["five_hour_pct"]
    warning_level = "ok"
    if w_pct is not None and w_pct <= 5:
        warning_level = "critical"
    elif (w_pct is not None and w_pct <= 15) or (fh_pct is not None and fh_pct <= 10):
        warning_level = "low"

    g_parts = []
    if fh_pct is not None:
        g_parts.append(f"{fh_pct}% 5h")
    if w_pct is not None:
        rs = f" (resets {gemini['weekly_reset']})" if gemini["weekly_reset"] else ""
        g_parts.append(f"{w_pct}% weekly{rs}")

    c_parts = []
    if claude_gpt["five_hour_pct"] is not None:
        c_parts.append(f"{claude_gpt['five_hour_pct']}% 5h")
    if claude_gpt["weekly_pct"] is not None:
        c_parts.append(f"{claude_gpt['weekly_pct']}% weekly")

    summary_pieces = []
    if g_parts:
        summary_pieces.append(f"Gemini: {' / '.join(g_parts)}")
    if c_parts:
        summary_pieces.append(f"Claude/GPT: {' / '.join(c_parts)}")
    summary = " · ".join(summary_pieces)
    if warning_level == "critical":
        summary += " — Near your 3% safety buffer—good moment to wrap up or switch accounts!"
    elif warning_level == "low":
        summary += " — Quota is getting low; keep tasks focused or /compact."

    return {
        "ok": True,
        "gemini": gemini,
        "claude_gpt": claude_gpt,
        "warning_level": warning_level,
        "summary": summary,
        "raw": cleaned,
    }


def _find_agy_bin(runner: Optional[Callable[..., Any]]) -> Optional[str]:
    if runner is not None:
        return "agy"
    return shutil.which("agy")


def fetch_agy_usage(runner: Optional[Callable[..., Any]] = None, timeout: int = 15) -> Dict[str, Any]:
    """Run ``agy usage`` and return parsed quota details."""
    agy_bin = _find_agy_bin(runner)
    if not agy_bin:
        return {
            "ok": False,
            "gemini": {},
            "claude_gpt": {},
            "warning_level": "ok",
            "summary": "Antigravity CLI ('agy') was not found on PATH.",
            "raw": "",
        }
    exec_fn = runner or subprocess.run
    try:
        proc = exec_fn(
            [agy_bin, "usage"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        combined = f"{proc.stdout or ''}\n{proc.stderr or ''}"
        parsed = parse_agy_usage_output(combined)
        if proc.returncode != 0 and not parsed["ok"]:
            parsed["summary"] = _clean_cli_text(combined) or f"agy usage exited {proc.returncode}"
        return parsed
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "ok": False,
            "gemini": {},
            "claude_gpt": {},
            "warning_level": "ok",
            "summary": f"Failed to run agy usage: {exc}",
            "raw": "",
        }


def fetch_agy_plugins(runner: Optional[Callable[..., Any]] = None, timeout: int = 12) -> Dict[str, Any]:
    """Run ``agy plugin list --json`` and summarize enabled/disabled plugins."""
    agy_bin = _find_agy_bin(runner)
    if not agy_bin:
        return {
            "ok": False,
            "plugins": [],
            "enabled_count": 0,
            "disabled_count": 0,
            "summary": "Antigravity CLI ('agy') was not found on PATH.",
        }
    exec_fn = runner or subprocess.run
    try:
        proc = exec_fn(
            [agy_bin, "plugin", "list", "--json"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        raw_out = (proc.stdout or "").strip()
        if proc.returncode != 0 and not raw_out:
            return {
                "ok": False,
                "plugins": [],
                "enabled_count": 0,
                "disabled_count": 0,
                "summary": _clean_cli_text(proc.stderr or "") or f"agy plugin list exited {proc.returncode}",
            }
        data = json.loads(raw_out)
        if not isinstance(data, list):
            raise ValueError("Expected JSON list from agy plugin list --json")
    except (OSError, subprocess.SubprocessError, ValueError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "plugins": [],
            "enabled_count": 0,
            "disabled_count": 0,
            "summary": f"Could not inspect agy plugins: {exc}",
        }

    plugins: List[Dict[str, Any]] = []
    enabled_names: List[str] = []
    disabled_count = 0
    for item in data:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or Path(str(item.get("path") or "")).name or "?").strip()
        enabled = bool(item.get("enabled", True))
        if enabled:
            enabled_names.append(name)
        else:
            disabled_count += 1
        plugins.append(
            {
                "name": name,
                "enabled": enabled,
                "version": str(item.get("version") or ""),
                "source": str(item.get("source") or "local"),
                "skills_count": len(item.get("skills") or []),
                "agents_count": len(item.get("agents") or []),
            }
        )

    enabled_count = len(enabled_names)
    preview = ", ".join(enabled_names[:8])
    if len(enabled_names) > 8:
        preview += f", +{len(enabled_names) - 8} more"
    summary = f"{enabled_count} enabled, {disabled_count} disabled"
    if preview:
        summary += f" ({preview})"

    return {
        "ok": True,
        "plugins": plugins,
        "enabled_count": enabled_count,
        "disabled_count": disabled_count,
        "summary": summary,
    }


def manage_agy_plugin(
    action: str,
    target: str,
    runner: Optional[Callable[..., Any]] = None,
    timeout: int = 40,
) -> Dict[str, Any]:
    """Run a validated ``agy plugin <action> <target>`` command (no shell)."""
    act = (action or "").strip().lower()
    tgt = (target or "").strip()
    if act not in ALLOWED_PLUGIN_ACTIONS:
        return {
            "ok": False,
            "command": f"agy plugin {act} {tgt}".strip(),
            "output": f"Disallowed plugin action '{act}'. Allowed: {', '.join(ALLOWED_PLUGIN_ACTIONS)}.",
        }
    if not tgt or not _SAFE_TARGET_RE.match(tgt):
        return {
            "ok": False,
            "command": f"agy plugin {act} {tgt}".strip(),
            "output": "Invalid plugin name/target (letters, digits, '.', '_', '/', '@', ':', '-' only).",
        }

    agy_bin = _find_agy_bin(runner)
    cmd_str = f"agy plugin {act} {tgt}"
    if not agy_bin:
        return {"ok": False, "command": cmd_str, "output": "Antigravity CLI ('agy') was not found on PATH."}

    exec_fn = runner or subprocess.run
    try:
        proc = exec_fn(
            [agy_bin, "plugin", act, tgt],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        out = _clean_cli_text(f"{proc.stdout or ''}\n{proc.stderr or ''}")
        return {
            "ok": proc.returncode == 0,
            "command": cmd_str,
            "output": out or ("Success." if proc.returncode == 0 else f"Exited with code {proc.returncode}."),
        }
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "command": cmd_str, "output": f"Command error: {exc}"}


def recommend_slash_commands(prompt_text: str, conversation_turns: int = 0) -> List[Dict[str, str]]:
    """Suggest helpful Antigravity slash commands based on prompt intent & turn depth."""
    low = f" {' '.join((prompt_text or '').lower().split())} "
    recs: List[Dict[str, str]] = []
    seen = set()

    def _add(cmd: str, reason: str) -> None:
        if cmd not in seen:
            seen.add(cmd)
            recs.append({"command": cmd, "reason": reason})

    if conversation_turns >= 18 or any(
        kw in low for kw in ("switch project", "switching topic", "long thread", "context full", "compact")
    ):
        _add("/compact", "Summarize older context before pivoting or continuing a long session.")
    if any(kw in low for kw in ("unsure", "not sure", "options", "tradeoff", "design", "decide", "ambiguous", "grill")):
        _add("/grill-me", "Run a short Q&A interview to lock down choices before coding.")
    if any(kw in low for kw in ("multi-file", "multifile", "refactor", "architecture", "step by step", "implement", "build")):
        _add("/plan", "Have the orchestrator draft a concrete plan before execution starts.")
    if any(kw in low for kw in ("overnight", "until done", "long-running", "long running", "thorough")):
        _add("/goal", "Keep the agent iterating until the whole goal is verified.")
    if any(kw in low for kw in ("parallel", "swarm", "multiple agents", "team")):
        _add("/teamwork", "Spin up cooperating swarm workers for independent slices.")
    if any(kw in low for kw in ("website", "browser", "webpage", "ui test", "localhost:", "click")):
        _add("/browser", "Delegate interactive web browsing or localhost UI verification.")

    return recs


def copy_to_clipboard(text: str, runner: Optional[Callable[..., Any]] = None) -> bool:
    """Copy ``text`` to the desktop clipboard cleanly via Wayland/X11 clipboard helpers."""
    content = str(text or "")
    if not content:
        return False
    exec_fn = runner or subprocess.run
    for args in (
        ["wl-copy"],
        ["xclip", "-selection", "clipboard"],
        ["xsel", "--clipboard", "--input"],
    ):
        exe = args[0] if runner is not None else shutil.which(args[0])
        if not exe:
            continue
        try:
            proc = exec_fn(
                [exe] + args[1:],
                input=content,
                text=True,
                capture_output=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False


def launch_agy_in_terminal(
    prompt_text: str,
    project: str = "",
    mode: str = "",
    new_project: bool = False,
    popen_fn: Optional[Callable[..., Any]] = None,
) -> Tuple[bool, str]:
    """Launch an interactive ``agy`` session in Konsole without shell interpolation."""
    agy_bin = "agy" if popen_fn is not None else shutil.which("agy")
    if not agy_bin:
        return False, "Antigravity CLI ('agy') was not found on PATH."
    konsole_bin = "konsole" if popen_fn is not None else shutil.which("konsole")
    if not konsole_bin:
        return False, "KDE Konsole terminal was not found on PATH."

    argv: List[str] = [agy_bin]
    clean_mode = (mode or "").strip().lower()
    if clean_mode in ("plan", "auto", "accept-edits"):
        argv.extend(["--mode", clean_mode])
    if new_project:
        argv.append("--new-project")
    elif (project or "").strip():
        argv.extend(["--project", project.strip()])
    if (prompt_text or "").strip():
        argv.extend(["-i", prompt_text.strip()])

    spawner = popen_fn or subprocess.Popen
    try:
        spawner(
            [konsole_bin, "--hold", "-e", *argv],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True, "Launched interactive agy session in Konsole."
    except OSError as exc:
        return False, f"Failed to launch Konsole/agy: {exc}"


def format_agy_live_state(
    usage: Optional[Dict[str, Any]] = None,
    plugins: Optional[Dict[str, Any]] = None,
    live_hook: Optional[Dict[str, Any]] = None,
) -> str:
    """Format live Antigravity telemetry + cached quota/plugins into a compact context string."""
    parts = []
    if isinstance(live_hook, dict):
        ws = (live_hook.get("workspace_name") or "").strip()
        if ws:
            parts.append(f"Workspace: {ws}")
        model = (live_hook.get("model_name") or "").strip()
        if model:
            parts.append(f"Model: {model}")
        op_mode = (live_hook.get("operation_mode") or "").strip()
        turn_state = (live_hook.get("turn_state") or "").strip()
        steps = live_hook.get("step_count")
        state_bits = []
        if op_mode:
            state_bits.append(f"Mode: {op_mode}")
        if turn_state:
            state_bits.append(f"Turn: {turn_state}")
        if steps is not None:
            state_bits.append(f"Steps: {steps}")
        if state_bits:
            parts.append(" · ".join(state_bits))
    if isinstance(usage, dict) and usage.get("summary"):
        parts.append(f"Quota: {usage['summary']}")
    if isinstance(plugins, dict) and plugins.get("summary"):
        parts.append(f"Plugins: {plugins['summary']}")
    return " | ".join(parts)


def _derive_workspace_name(workspace_paths: Sequence[str], cwd: str, fallback: str = "") -> str:
    for raw in list(workspace_paths or []) + ([cwd] if cwd else []):
        text = str(raw or "").strip()
        if text:
            name = Path(text).name
            if name:
                return name
            return text
    return fallback or "Antigravity"


def merge_antigravity_hook_event(
    prev_state: Optional[Dict[str, Any]],
    event_payload: Dict[str, Any],
    usage: Optional[Dict[str, Any]] = None,
    plugins: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """Merge an Antigravity App 2.0 hook event into companion state and emit UI reactions."""
    prev = dict(prev_state) if isinstance(prev_state, dict) else {}
    ev = event_payload if isinstance(event_payload, dict) else {}

    hook_event = str(ev.get("hookEventName") or prev.get("hook_event") or "")
    conv_id = str(ev.get("conversationId") or prev.get("conversation_id") or "")
    prev_conv_id = str(prev.get("conversation_id") or "")
    is_new_conv = bool(conv_id and conv_id != prev_conv_id)

    raw_ws = ev.get("workspacePaths")
    workspace_paths = (
        [str(p) for p in raw_ws if p]
        if isinstance(raw_ws, list) and raw_ws
        else list(prev.get("workspace_paths") or [])
    )
    cwd = str(ev.get("cwd") or prev.get("cwd") or "")
    workspace_name = _derive_workspace_name(
        workspace_paths,
        cwd,
        fallback=str(prev.get("workspace_name") or ""),
    )

    prev_model = str(prev.get("model_name") or "")
    model_name = str(ev.get("modelName") or prev_model or "")

    raw_steps = ev.get("initialNumSteps")
    try:
        step_count = int(raw_steps) if raw_steps is not None else int(prev.get("step_count") or 0)
    except (TypeError, ValueError):
        step_count = int(prev.get("step_count") or 0)

    tool_name = str(ev.get("toolName") or "")
    tool_role = str(ev.get("toolRole") or "")
    last_user_input = str(ev.get("lastUserInput") or prev.get("last_user_input") or "")[:120]
    termination_reason = str(ev.get("terminationReason") or "")
    error_text = str(ev.get("error") or "")

    if tool_name == "enter_plan_mode":
        operation_mode = "plan"
    elif tool_name == "exit_plan_mode":
        operation_mode = "execution"
    elif is_new_conv or hook_event == "SessionStart":
        operation_mode = "ready" if hook_event == "SessionStart" else "execution"
    else:
        operation_mode = str(prev.get("operation_mode") or "execution")
        if operation_mode == "ready" and hook_event == "PreInvocation":
            operation_mode = "execution"

    if hook_event == "SessionStart":
        turn_state = "idle"
    elif hook_event in ("PreInvocation", "PostToolUse"):
        turn_state = "working"
    elif hook_event == "Stop":
        if error_text or termination_reason.lower() in ("error", "failed"):
            turn_state = "error"
        else:
            turn_state = "idle"
    else:
        turn_state = str(prev.get("turn_state") or "idle")

    next_state: Dict[str, Any] = {
        "app": "antigravity_tan",
        "source": "antigravity_hook",
        "image_name": f"{workspace_name} ({model_name})" if model_name else workspace_name,
        "workspace_name": workspace_name,
        "workspace_paths": workspace_paths,
        "cwd": cwd,
        "conversation_id": conv_id,
        "model_name": model_name,
        "operation_mode": operation_mode,
        "turn_state": turn_state,
        "step_count": step_count,
        "last_tool": tool_name or str(prev.get("last_tool") or ""),
        "last_user_input": last_user_input,
        "hook_event": hook_event,
        "termination_reason": termination_reason,
        "error": error_text,
        "updated_at": ev.get("timestamp"),
    }
    next_state["summary"] = format_agy_live_state(
        usage=usage,
        plugins=plugins,
        live_hook=next_state,
    )

    reaction: Dict[str, str] = {
        "mood": "idle",
        "bubble": "",
        "status": f"Live Antigravity: {workspace_name} · {model_name or 'model'} ({operation_mode})",
        "history_event": "",
        "compact_hint": "",
    }

    if hook_event == "SessionStart":
        reaction["mood"] = "happy"
        if is_new_conv or not prev.get("conversation_id"):
            reaction["bubble"] = f"Antigravity session opened on {workspace_name}."
            reaction["history_event"] = f"Session opened ({workspace_name})"
    elif hook_event == "PreInvocation":
        reaction["mood"] = "thinking"
        if model_name and prev_model and model_name != prev_model and not is_new_conv:
            reaction["bubble"] = f"Switched to {model_name} on {workspace_name}."
            reaction["history_event"] = f"Model -> {model_name}"
        else:
            model_lbl = model_name or "Antigravity"
            reaction["bubble"] = f"Turn started with {model_lbl} ({operation_mode})."
            reaction["history_event"] = f"Turn started ({model_lbl}, {operation_mode})"
    elif hook_event == "PostToolUse":
        reaction["mood"] = "thinking"
        if tool_name == "enter_plan_mode":
            reaction["bubble"] = "Switching to Plan Mode."
            reaction["history_event"] = "Entered Plan Mode"
        elif tool_name == "exit_plan_mode":
            reaction["mood"] = "happy"
            reaction["bubble"] = "Plan ready — switching to Execution Mode."
            reaction["history_event"] = "Exited Plan Mode -> Execution"
        elif tool_name == "invoke_subagent":
            role_txt = f" ({tool_role})" if tool_role else ""
            reaction["bubble"] = f"Delegating to subagent{role_txt}."
            reaction["history_event"] = f"Subagent{role_txt}"
        elif tool_name:
            reaction["status"] = f"Antigravity running {tool_name} on {workspace_name}"
    elif hook_event == "Stop":
        if turn_state == "error":
            reaction["mood"] = "alert"
            err_msg = error_text or termination_reason or "unknown error"
            reaction["bubble"] = f"Turn stopped with issue: {err_msg}"
            reaction["history_event"] = f"Turn error ({err_msg})"
        else:
            reaction["mood"] = "happy"
            reaction["bubble"] = f"Turn finished ({model_name or 'Antigravity'}, {step_count} steps)."
            reaction["history_event"] = f"Turn complete ({step_count} steps)"

    if step_count >= 45:
        reaction["compact_hint"] = (
            f"Context reached {step_count} steps — /compact can free headroom when ready."
        )

    return next_state, reaction


# ---------------------------------------------------------------------------
# Antigravity UI Theme Plugin Lister & Schema-Valid Creator
# ---------------------------------------------------------------------------


def _strip_jsonc(text: str) -> str:
    """Strip // line comments, /* */ block comments (preserving strings), and trailing commas."""
    out: List[str] = []
    i = 0
    n = len(text)
    in_str = False
    esc = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    no_comments = "".join(out)
    # Remove trailing commas before } or ]
    return re.sub(r",(\s*[}\]])", r"\1", no_comments)


def _normalize_opaque_hex(color: str, fallback: str = "#808080") -> str:
    raw = str(color or "").strip()
    if not _HEX_RE.match(raw):
        return fallback
    h = raw[1:].lower()
    if len(h) == 3:
        return f"#{h[0]*2}{h[1]*2}{h[2]*2}"
    if len(h) == 8:
        return f"#{h[:6]}"
    return f"#{h}"


def _hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    norm = _normalize_opaque_hex(hex_color, "#000000")
    return int(norm[1:3], 16), int(norm[3:5], 16), int(norm[5:7], 16)


def _rgb_to_hex(rgb: Tuple[float, float, float]) -> str:
    r, g, b = (max(0, min(255, int(round(c)))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _relative_luminance(hex_color: str) -> float:
    def _lin(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _hex_to_rgb(hex_color)
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def wcag_contrast_ratio(hex_a: str, hex_b: str) -> float:
    """Compute exact WCAG 2.1 contrast ratio between two hex colors."""
    la = _relative_luminance(hex_a)
    lb = _relative_luminance(hex_b)
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 3)


def _ensure_contrast(fg_hex: str, bg_hex: str, min_ratio: float = 4.5) -> str:
    fg = _normalize_opaque_hex(fg_hex, "#f0f4ff")
    bg = _normalize_opaque_hex(bg_hex, "#141824")
    if wcag_contrast_ratio(fg, bg) >= min_ratio:
        return fg
    target = (246, 249, 255) if _relative_luminance(bg) < 0.35 else (18, 22, 32)
    fr, fg_g, fb = _hex_to_rgb(fg)
    for step in range(1, 21):
        t = step / 20.0
        cand = _rgb_to_hex((fr + (target[0] - fr) * t, fg_g + (target[1] - fg_g) * t, fb + (target[2] - fb) * t))
        if wcag_contrast_ratio(cand, bg) >= min_ratio:
            return cand
    return _rgb_to_hex(target)


def list_agy_themes(plugins_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    """Scan installed Antigravity UI theme plugins (<plugins_dir>/*/themes/*.json)."""
    root = Path(plugins_dir).expanduser() if plugins_dir is not None else DEFAULT_AGY_PLUGINS_DIR
    if not root.is_dir():
        return {"ok": True, "themes": [], "count": 0, "summary": f"No plugins folder found at {root}."}

    themes: List[Dict[str, Any]] = []
    for pdir in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not pdir.is_dir() or pdir.name.startswith("."):
            continue
        tdir = pdir / "themes"
        if not tdir.is_dir():
            continue
        plugin_name = pdir.name
        pjson = pdir / "plugin.json"
        if pjson.is_file():
            try:
                pdoc = json.loads(_strip_jsonc(pjson.read_text(encoding="utf-8")))
                if isinstance(pdoc, dict) and pdoc.get("name"):
                    plugin_name = str(pdoc["name"])
            except Exception:
                pass
        for tfile in sorted(tdir.glob("*.json"), key=lambda p: p.name.lower()):
            try:
                doc = json.loads(_strip_jsonc(tfile.read_text(encoding="utf-8")))
                if not isinstance(doc, dict):
                    continue
            except Exception:
                continue
            seeds = doc.get("seeds") if isinstance(doc.get("seeds"), dict) else {}
            themes.append(
                {
                    "plugin_dir": str(pdir),
                    "plugin_name": plugin_name,
                    "id": str(doc.get("id") or tfile.stem),
                    "label": str(doc.get("label") or tfile.stem),
                    "mode": str(doc.get("mode") or "dark"),
                    "path": str(tfile),
                    "has_wallpapers": bool(doc.get("wallpapers")),
                    "primary": str(seeds.get("primary") or ""),
                    "background": str(seeds.get("background") or ""),
                }
            )

    if themes:
        names = ", ".join(f"{t['label']} ({t['mode']})" for t in themes[:8])
        if len(themes) > 8:
            names += f", +{len(themes) - 8} more"
        summary = f"Found {len(themes)} installed UI theme(s): {names}"
    else:
        summary = "No custom Antigravity UI theme plugins installed yet."
    return {"ok": True, "themes": themes, "count": len(themes), "summary": summary}


def _curated_theme_palette(mode: str, vibe: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    v = (vibe or "").lower()
    if mode == "light":
        if any(k in v for k in ("sakura", "pink", "pastel", "peach", "rose")):
            seeds = {
                "background": "#fcf4f7", "foreground": "#2f2029", "primary": "#c74477",
                "primaryForeground": "#fff7fa", "codeForeground": "#8c2c52",
                "sidebar": "#f5e8ee", "card": "#ffffff", "border": "#e3ccd6",
                "link": "#a83364", "success": "#2c7a57", "warning": "#9f6416", "error": "#b52d3c",
                "homeGlow": "#f6c6d9",
            }
        elif any(k in v for k in ("matcha", "forest", "green", "sage", "tea")):
            seeds = {
                "background": "#f4f7f2", "foreground": "#1e2c22", "primary": "#387852",
                "primaryForeground": "#f4fcf7", "codeForeground": "#275e3e",
                "sidebar": "#e9f0e6", "card": "#ffffff", "border": "#c9dac5",
                "link": "#2c6b4d", "success": "#2c7a57", "warning": "#9a6818", "error": "#b53636",
                "homeGlow": "#c4e0cb",
            }
        elif any(k in v for k in ("sunset", "amber", "warm", "paper", "crt")):
            seeds = {
                "background": "#faf5ec", "foreground": "#2b2118", "primary": "#b85c1b",
                "primaryForeground": "#fffaf2", "codeForeground": "#8a4112",
                "sidebar": "#f2e9da", "card": "#fffdf9", "border": "#dfd0b8",
                "link": "#9c4d14", "success": "#2f744c", "warning": "#995c0f", "error": "#b0322b",
                "homeGlow": "#f0d3a8",
            }
        else:
            seeds = {
                "background": "#f5f7fb", "foreground": "#1d2433", "primary": "#2e64c4",
                "primaryForeground": "#f7faff", "codeForeground": "#1f4ea0",
                "sidebar": "#ebf0f8", "card": "#ffffff", "border": "#ced7e6",
                "link": "#2658b3", "success": "#247350", "warning": "#9b640f", "error": "#b8333a",
                "homeGlow": "#c9dcff",
            }
        syntax = {
            "comment": "#5e6a7a", "keyword": "#7c329e", "string": "#266e46",
            "number": "#a34d12", "function": "#2557ad", "type": "#166b78",
            "variable": "#1d2433", "operator": "#5b6475",
        }
        return seeds, syntax

    # Dark presets
    if any(k in v for k in ("sunset", "amber", "warm", "crt", "retro", "copper")):
        seeds = {
            "background": "#181312", "foreground": "#f4e6d8", "primary": "#e88a3c",
            "primaryForeground": "#1c120b", "codeForeground": "#f2b872",
            "sidebar": "#130f0e", "card": "#231b19", "border": "#3c2f2b",
            "link": "#f0a459", "success": "#6ec282", "warning": "#e8b44c", "error": "#ef6b63",
            "homeGlow": "#4e2a18",
        }
        syntax = {
            "comment": "#9c8578", "keyword": "#f29d52", "string": "#a6cc7a",
            "number": "#f0c969", "function": "#e8a87c", "type": "#7ec4c4",
            "variable": "#f4e6d8", "operator": "#cfa895",
        }
    elif any(k in v for k in ("sakura", "pink", "pastel", "lavender", "fairy")):
        seeds = {
            "background": "#181421", "foreground": "#f3e9fa", "primary": "#e68ac2",
            "primaryForeground": "#1c1020", "codeForeground": "#b5e0ff",
            "sidebar": "#13101b", "card": "#231d30", "border": "#3a304d",
            "link": "#9cd4ff", "success": "#7ed9ad", "warning": "#f2c679", "error": "#f07a8a",
            "homeGlow": "#492954",
        }
        syntax = {
            "comment": "#998bb0", "keyword": "#f09cd0", "string": "#9be0be",
            "number": "#f7cb88", "function": "#9bcaff", "type": "#8de0e8",
            "variable": "#f3e9fa", "operator": "#c4b0de",
        }
    elif any(k in v for k in ("matcha", "forest", "green", "sage", "matrix")):
        seeds = {
            "background": "#121a16", "foreground": "#e4f0e7", "primary": "#62c48c",
            "primaryForeground": "#0d1b13", "codeForeground": "#8ce0b3",
            "sidebar": "#0e1512", "card": "#1b2620", "border": "#2d4035",
            "link": "#7cd4b0", "success": "#6bd18f", "warning": "#e0bb63", "error": "#e87670",
            "homeGlow": "#1e4733",
        }
        syntax = {
            "comment": "#7f998a", "keyword": "#7ed49b", "string": "#c4db84",
            "number": "#e8bf6f", "function": "#75d4cb", "type": "#92c4f0",
            "variable": "#e4f0e7", "operator": "#9bc4aa",
        }
    else:
        # Crisp midnight / ocean / neon default
        seeds = {
            "background": "#121624", "foreground": "#e7edf8", "primary": "#5ab0ff",
            "primaryForeground": "#0c1624", "codeForeground": "#8ed8ff",
            "sidebar": "#0e111d", "card": "#1a2033", "border": "#2b3552",
            "link": "#75c4ff", "success": "#67d49a", "warning": "#f0c25d", "error": "#f07178",
            "homeGlow": "#1c365c",
        }
        syntax = {
            "comment": "#7f90b0", "keyword": "#82aaff", "string": "#8fe0a9",
            "number": "#f2be6b", "function": "#79d2ff", "type": "#c792ea",
            "variable": "#e7edf8", "operator": "#9cb0d4",
        }
    return seeds, syntax


def _slugify_theme_id(label: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", (label or "").strip().lower()).strip("-")
    return slug[:40] or "custom-theme"


def create_agy_theme_plugin(
    label: str,
    mode: str = "dark",
    vibe: str = "",
    seeds_override: Optional[Dict[str, str]] = None,
    plugins_dir: Optional[Path | str] = None,
    api_key: str = "",
    model: str = "gemini-helium",
    chat_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Create a schema-valid Antigravity UI theme plugin (never auto-switches active theme)."""
    clean_mode = (mode or "dark").strip().lower()
    if clean_mode not in ("dark", "light"):
        clean_mode = "dark"
    raw_label = " ".join((label or "Custom Theme").split()).strip() or "Custom Theme"
    renamed_from = ""
    final_label = raw_label
    if raw_label.lower() in RESERVED_THEME_LABELS:
        renamed_from = raw_label
        final_label = f"{raw_label} Custom"

    seeds, syntax = _curated_theme_palette(clean_mode, vibe)

    if api_key or chat_fn is not None:
        caller = chat_fn
        if caller is None:
            import sys

            shared_dir = Path(__file__).resolve().parents[1] / "shared"
            if str(shared_dir) not in sys.path:
                sys.path.insert(0, str(shared_dir))
            from ai_lab.providers import chat_complete  # noqa: E402

            caller = chat_complete
        try:
            resp = caller(
                provider="gemini",
                api_key=api_key,
                model=model,
                system_prompt=(
                    "Design an Antigravity IDE color theme as strict JSON only. "
                    "Return an object with 'seeds' (opaque #rrggbb keys: background, foreground, primary, "
                    "primaryForeground, codeForeground, sidebar, card, border, link, success, warning, error, homeGlow) "
                    "and 'syntax' (comment, keyword, string, number, function, type, variable, operator). "
                    "Ensure >=4.5:1 contrast for foreground/background and primaryForeground/primary."
                ),
                user_prompt=f"Label: {final_label}\nMode: {clean_mode}\nVibe: {vibe or 'clean modern contrast'}",
                temperature=0.6,
                max_tokens=900,
            )
            raw_text = resp.get("text", "") if isinstance(resp, dict) else str(resp)
            # Extract JSON block safely without extra hard dependency
            m = re.search(r"\{.*\}", raw_text, flags=re.DOTALL)
            if m:
                parsed = json.loads(m.group(0))
                if isinstance(parsed, dict):
                    if isinstance(parsed.get("seeds"), dict):
                        for k, v in parsed["seeds"].items():
                            if k in seeds and _HEX_RE.match(str(v or "").strip()):
                                seeds[k] = _normalize_opaque_hex(str(v))
                    if isinstance(parsed.get("syntax"), dict):
                        for k, v in parsed["syntax"].items():
                            if k in syntax and _HEX_RE.match(str(v or "").strip()):
                                syntax[k] = _normalize_opaque_hex(str(v))
        except Exception:
            pass

    if isinstance(seeds_override, dict):
        for k, v in seeds_override.items():
            if v and _HEX_RE.match(str(v).strip()):
                seeds[k] = _normalize_opaque_hex(str(v))

    # Enforce strict opaque #rrggbb on all core seeds + WCAG AA readability
    for k in list(seeds.keys()):
        seeds[k] = _normalize_opaque_hex(seeds[k])
    for k in list(syntax.keys()):
        syntax[k] = _normalize_opaque_hex(syntax[k])

    seeds["foreground"] = _ensure_contrast(seeds["foreground"], seeds["background"], 4.5)
    seeds["foreground"] = _ensure_contrast(seeds["foreground"], seeds["card"], 4.5)
    seeds["primaryForeground"] = _ensure_contrast(seeds["primaryForeground"], seeds["primary"], 4.5)
    seeds["codeForeground"] = _ensure_contrast(seeds["codeForeground"], seeds["background"], 3.0)
    seeds["link"] = _ensure_contrast(seeds["link"], seeds["background"], 3.0)
    syntax["comment"] = _ensure_contrast(syntax["comment"], seeds["background"], 3.0)

    slug = _slugify_theme_id(final_label)
    root = Path(plugins_dir).expanduser() if plugins_dir is not None else DEFAULT_AGY_PLUGINS_DIR
    plugin_dir = root / f"{slug}-theme"
    themes_dir = plugin_dir / "themes"
    themes_dir.mkdir(parents=True, exist_ok=True)

    plugin_meta = {
        "name": f"{slug}-theme",
        "description": f"{final_label} ({clean_mode}) UI theme generated by Antigravity-tan.",
    }
    theme_doc = {
        "id": slug,
        "label": final_label,
        "mode": clean_mode,
        "seeds": seeds,
        "syntax": syntax,
    }

    p_tmp = plugin_dir / ".plugin.json.tmp"
    p_tmp.write_text(json.dumps(plugin_meta, indent=2) + "\n", encoding="utf-8")
    os.replace(p_tmp, plugin_dir / "plugin.json")

    theme_path = themes_dir / f"{slug}.json"
    t_tmp = themes_dir / f".{slug}.json.tmp"
    t_tmp.write_text(json.dumps(theme_doc, indent=2) + "\n", encoding="utf-8")
    os.replace(t_tmp, theme_path)

    contrast = {
        "fg_bg": wcag_contrast_ratio(seeds["foreground"], seeds["background"]),
        "fg_card": wcag_contrast_ratio(seeds["foreground"], seeds["card"]),
        "primary_fg_bg": wcag_contrast_ratio(seeds["primaryForeground"], seeds["primary"]),
        "code_bg": wcag_contrast_ratio(seeds["codeForeground"], seeds["background"]),
        "link_bg": wcag_contrast_ratio(seeds["link"], seeds["background"]),
    }
    summary = (
        f"Created theme '{final_label}' ({clean_mode}) at {theme_path}. "
        "Open Settings → Appearance → Preset in Antigravity to apply it."
    )
    if renamed_from:
        summary = f"'{renamed_from}' is a reserved built-in name, so saved as '{final_label}'. " + summary
    return {
        "ok": True,
        "plugin_dir": str(plugin_dir),
        "theme_path": str(theme_path),
        "id": slug,
        "label": final_label,
        "renamed_from": renamed_from,
        "mode": clean_mode,
        "contrast": contrast,
        "summary": summary,
    }
