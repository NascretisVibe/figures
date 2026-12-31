"""Two-tier Companion LLM brain (Gemma 4 31B general + Helium escalation/vision)."""

import inspect
import json
from pathlib import Path
import re
import sys

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SHARED_DIR = _REPO_ROOT / "shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))

from ai_lab.config import get_api_key  # noqa: E402
from ai_lab.pngtuber import VALID_MOODS  # noqa: E402
from ai_lab.providers import (  # noqa: E402
    ProviderError,
    chat_complete,
    chat_complete_multimodal,
    extract_json_block,
    gemini_agent_turn,
    gemini_decide,
    infer_provider_for_model,
    openai_compatible_agent_turn,
    strip_thinking,
)

from .agent_tools import execute_agent_tool, get_gemini_tool_declarations  # noqa: E402

from .decor import format_room_context_snippet  # noqa: E402
from .media import format_media_badges  # noqa: E402
from .modes import list_effective_modes, resolve_effective_mode  # noqa: E402
from .profiles import classify_auto_mode, get_mode, get_profile, list_character_styles  # noqa: E402
from .practice import format_practice_context_snippet  # noqa: E402
from .rag import retrieve_scoped_context  # noqa: E402
from .rooms import (  # noqa: E402
    default_decor_for,
    default_privacy_for,
    get_room_dir,
    load_combined_memory,
    load_emergent_persona,
)
from .threads import load_effective_medium_term_memory  # noqa: E402

_NOISY_HISTORY_ROLES = frozenset({"tools used", "kami action"})


def _salvage_partial_json_text(raw_text):
    """Extract mood and text cleanly if JSON response was truncated mid-output."""
    clean, _ = strip_thinking(raw_text or "")
    mood = "idle"
    m_mood = re.search(r'"mood"\s*:\s*"([^"]+)"', clean)
    if m_mood:
        cand = m_mood.group(1).strip().lower()
        if cand in VALID_MOODS:
            mood = cand

    m_text = re.search(r'"text"\s*:\s*"((?:[^"\\]|\\.)*)', clean, re.DOTALL)
    if m_text:
        raw_val = m_text.group(1)
        try:
            text_val = json.loads(f'"{raw_val}"')
        except Exception:
            text_val = (
                raw_val.replace('\\"', '"')
                .replace("\\n", "\n")
                .replace("\\t", "\t")
                .replace("\\\\", "\\")
            )
        text_val = text_val.strip()
        if text_val:
            return mood, text_val
    return mood, clean.strip()


def format_app_state(state_dict, app_id=None):
    """Format a live structured app-state JSON snapshot into compact text."""
    if not isinstance(state_dict, dict) or not state_dict:
        clean_app = (app_id or "").strip().lower()
        if clean_app.startswith("antigravity"):
            return "Antigravity CLI tools ready (use ☰ -> Antigravity Tools for live quota, plugins & prompt polishing)."
        if clean_app.startswith("kde_"):
            return "Kameleon CLI ready (use ☰ -> KDE / Kameleon Tools to list, save, switch, or diagnose Plasma 6 themes)."
        return "No live app state connected yet."

    app_name = state_dict.get("app") or app_id or "unknown"
    app_name_low = str(app_name).strip().lower()
    is_browser = (
        app_name_low == "firefox"
        or state_dict.get("source") == "firefox_webext"
        or any(
            k in state_dict
            for k in ("active_domain", "active_url", "open_tabs", "tab_count", "top_domains")
        )
    )
    if is_browser:
        pm = state_dict.get("privacy_mode") or "unknown"
        tab_count = state_dict.get("tab_count", "?")
        audible_count = state_dict.get("audible_count", 0)
        head = f"App={app_name} | Privacy={pm} | Tabs={tab_count} (audible={audible_count})"
        if state_dict.get("window_count") is not None:
            head += f" | Windows={state_dict['window_count']}"
        if state_dict.get("visual_mode") is not None:
            head += f" | Visual={bool(state_dict.get('visual_mode'))}"
        if state_dict.get("allow_ui_actions") is not None:
            head += f" | UIActions={bool(state_dict.get('allow_ui_actions'))}"
        lines = [head]

        if state_dict.get("instance_label") or state_dict.get("browser_edition"):
            lines.append(
                f"Active Browser Instance: {state_dict.get('instance_label') or 'Firefox'} "
                f"(edition={state_dict.get('browser_edition') or 'unknown'}, id={state_dict.get('instance_id') or '?'})"
            )
        inst_list = state_dict.get("instances") or []
        if isinstance(inst_list, list) and len(inst_list) > 1:
            inst_bits = [
                f"{i.get('instance_label') or i.get('instance_id')} ({i.get('tab_count', '?')} tabs)"
                for i in inst_list[:6]
                if isinstance(i, dict)
            ]
            if inst_bits:
                lines.append("Connected Firefox Instances: " + ", ".join(inst_bits))

        active_parts = []
        if state_dict.get("active_title"):
            active_parts.append(f"title='{state_dict['active_title']}'")
        if state_dict.get("active_domain"):
            active_parts.append(f"domain={state_dict['active_domain']}")
        if state_dict.get("active_url"):
            active_parts.append(f"url={state_dict['active_url']}")
        if state_dict.get("active_incognito"):
            active_parts.append("incognito=True")
        if active_parts:
            lines.append("Active Tab: " + " | ".join(active_parts))
        else:
            lines.append("Active Tab: (none or hidden by strict privacy mode)")

        top_domains = state_dict.get("top_domains") or []
        if isinstance(top_domains, list) and top_domains:
            dom_bits = []
            for entry in top_domains[:8]:
                if isinstance(entry, dict) and entry.get("domain"):
                    dom_bits.append(f"{entry['domain']} ({entry.get('count', 1)})")
                elif isinstance(entry, str) and entry.strip():
                    dom_bits.append(entry.strip())
            if dom_bits:
                lines.append("Top Domains: " + ", ".join(dom_bits))

        open_tabs = state_dict.get("open_tabs") or []
        if isinstance(open_tabs, list) and open_tabs:
            shown = open_tabs[:30]
            lines.append(f"Open Tabs ({len(shown)} shown):")
            for tab in shown:
                if not isinstance(tab, dict):
                    continue
                tags = []
                if tab.get("focused"):
                    tags.append("FOCUSED")
                elif tab.get("active"):
                    tags.append("ACTIVE")
                if tab.get("audible"):
                    tags.append("audible")
                tag_s = f"[{'/'.join(tags)}] " if tags else ""
                t_title = str(tab.get("title") or "").strip()
                t_url = str(tab.get("url") or "").strip()
                if t_title and t_url:
                    lines.append(f"  - {tag_s}'{t_title}' — {t_url}")
                elif t_title:
                    lines.append(f"  - {tag_s}'{t_title}'")
                elif t_url:
                    lines.append(f"  - {tag_s}{t_url}")

        page_txt = str(state_dict.get("active_page_text") or "").strip()
        if page_txt:
            lines.append(f"Active Page Text:\n{page_txt[:3500]}")
        page_assets = state_dict.get("page_assets")
        if isinstance(page_assets, dict):
            imgs = page_assets.get("images") or []
            icons = page_assets.get("icons") or []
            meds = page_assets.get("media") or []
            dls = page_assets.get("downloadable_links") or []
            lines.append(
                f"Page Assets: images={len(imgs)}, icons={len(icons)}, "
                f"svgs={page_assets.get('svg_count', 0)}, media={len(meds)}, downloads={len(dls)}"
            )
            for im in imgs[:8]:
                if isinstance(im, dict) and im.get("src"):
                    dim = f"{im.get('w', 0)}x{im.get('h', 0)}" if im.get("w") else ""
                    alt = f" alt='{im['alt']}'" if im.get("alt") else ""
                    lines.append(f"  - [img {dim}]{alt} {im['src']}")
            for ic in icons[:4]:
                lines.append(f"  - [icon] {ic}")
            for mv in meds[:4]:
                if isinstance(mv, dict) and mv.get("src"):
                    lines.append(f"  - [{mv.get('tag', 'media')}] {mv['src']}")
        if state_dict.get("summary"):
            lines.append(f"Live Status: {state_dict['summary']}")
        if state_dict.get("interaction_cue"):
            lines.append(f"Interaction Cue: {state_dict['interaction_cue']}")
        return "\n".join(lines)

    has_canvas_keys = any(
        k in state_dict
        for k in ("image_name", "doc_name", "width", "height", "layers", "selected_layers")
    )
    if not has_canvas_keys and (state_dict.get("summary") or state_dict.get("window_title")):
        lines = [f"App={app_name}"]
        if state_dict.get("window_title"):
            lines.append(f"Window: {state_dict['window_title']}")
        if state_dict.get("summary"):
            lines.append(f"Live Status: {state_dict['summary']}")
        if state_dict.get("interaction_cue"):
            lines.append(f"Interaction Cue: {state_dict['interaction_cue']}")
        return "\n".join(lines)

    doc_name = state_dict.get("image_name") or state_dict.get("doc_name") or "[Untitled]"
    width = state_dict.get("width")
    height = state_dict.get("height")
    dims = f"{width}x{height}" if width and height else "unknown size"
    color_mode = state_dict.get("color_mode") or ""
    dirty = state_dict.get("dirty")
    sel = state_dict.get("selection")
    sel_txt = "none"
    if isinstance(sel, dict) and sel.get("has_selection"):
        sel_txt = f"bounds={sel.get('bounds')}"

    selected_layers = state_dict.get("selected_layers") or []
    lines = [
        f"App={app_name} | Document='{doc_name}' ({dims} {color_mode}) | dirty={dirty} | selection={sel_txt}",
        f"Selected layers: {', '.join(selected_names_str(selected_layers)) or '(none)'}",
    ]
    if state_dict.get("summary"):
        lines.append(f"Live Status: {state_dict['summary']}")

    layers = state_dict.get("layers") or []
    if layers:
        lines.append("Layer stack (top to bottom):")
        for ly in layers[:15]:
            if not isinstance(ly, dict):
                continue
            vis = "vis" if ly.get("visible", True) else "HIDDEN"
            mask_s = " +mask" if ly.get("has_mask") else ""
            flts = ly.get("filters") or []
            flt_s = f" fx=[{', '.join(flts[:4])}]" if flts else ""
            lines.append(
                f"  - '{ly.get('name', '?')}' [{ly.get('mode', 'normal')}, "
                f"{float(ly.get('opacity', 100.0)):.0f}%, {vis}{mask_s}{flt_s}]"
            )
    if state_dict.get("interaction_cue"):
        lines.append(f"Interaction Cue: {state_dict['interaction_cue']}")
    return "\n".join(lines)


def selected_names_str(selected_layers):
    out = []
    for item in selected_layers or []:
        if isinstance(item, dict):
            out.append(str(item.get("name", "?")))
        else:
            out.append(str(item))
    return out


def sanitize_companion_choices(raw_choices):
    """Normalize up to 4 optional clickable follow-up choice pills."""
    if not isinstance(raw_choices, list):
        return []
    out = []
    for item in raw_choices:
        if isinstance(item, str):
            lbl = item.strip()[:48]
            rep = item.strip()
        elif isinstance(item, dict):
            lbl = str(item.get("label") or item.get("text") or item.get("reply") or "").strip()[:48]
            rep = str(item.get("reply") or item.get("text") or item.get("label") or "").strip()
        else:
            continue
        if lbl and rep:
            out.append({"label": lbl, "reply": rep})
        if len(out) >= 4:
            break
    return out


def _accepts_kwarg(fn, name):
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    if name in sig.parameters:
        return True
    return any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())


def route_turn_with_decision_model(
    user_message,
    app_id,
    cfg,
    app_state=None,
    has_snapshot=False,
    is_unprompted=False,
    decide_fn=None,
    controls_mood=False,
    available_styles=None,
):
    """Run a compact zero-output-token Gemini Decision 2 pass for routing & gating."""
    fail_open = {
        "used": False,
        "thinking_effort": None,
        "reply_mode": None,
        "should_interrupt": True,
        "interrupt_prob": 1.0,
        "mood": None,
        "motion_trigger": None,
        "sprite_style": None,
        "latency_ms": 0,
    }
    api_key = get_api_key(cfg or {}, "gemini")
    if not api_key and decide_fn is None:
        return fail_open
    state_snip = format_app_state(app_state, app_id=app_id)[:400]
    msg_snip = " ".join(str(user_message or "").split())[:500]
    compact_input = (
        f"app={app_id} | has_snapshot={bool(has_snapshot)} | unprompted={bool(is_unprompted)}\n"
        f"state={state_snip}\n"
        f"message={msg_snip}"
    )
    questions = {
        "thinking_effort": {
            "type": "choice",
            "instructions": "Pick the lowest reasoning effort needed for a good companion reply.",
            "criteria": {
                "none": "Casual banter, short reaction, greeting, or simple quip.",
                "low": "Standard how-to steps, brief critique, or quick technical question.",
                "high": "Complex multi-file coding, root-cause debugging, or deep design critique.",
            },
        },
        "reply_mode": {
            "type": "choice",
            "instructions": "Pick the best reply mode for the user message.",
            "criteria": {
                "buddy": "Short casual chat or banter.",
                "critic": "Direct visual/art/config critique or feedback.",
                "guide": "Step-by-step instructions or troubleshooting.",
            },
        },
        "should_interrupt": {
            "type": "noul",
            "instructions": "Would an unprompted companion message right now be genuinely helpful instead of noisy?",
        },
    }
    style_key_to_id = {}
    if controls_mood:
        questions["mood"] = {
            "type": "choice",
            "instructions": "Pick the companion mascot's facial mood that best fits this user turn.",
            "criteria": {
                "idle": "Calm, neutral, or matter-of-fact conversation.",
                "happy": "Warm, playful, celebratory, or pleased reaction.",
                "thinking": "Analytical, troubleshooting, or focused problem-solving.",
                "sleepy": "Late-night, tired, cozy, or low-energy vibe.",
                "alert": "Urgent warning, error, surprise, or sharp attention.",
            },
        }
        questions["motion_trigger"] = {
            "type": "choice",
            "instructions": "Pick an optional playful puppet motion trigger (usually 'none').",
            "criteria": {
                "none": "Normal idle/talk motion without an extra physical trigger.",
                "spin_gaze": "Curious glance / side-look at the canvas or user.",
                "happy_dance": "Big cheerful bounce when celebrating a win or greeting.",
                "poke": "Light playful nudge or perk-up bounce.",
            },
        }
        styles_list = list(available_styles or ())
        if len(styles_list) >= 2:
            style_criteria = {}
            for st in styles_list:
                if not isinstance(st, dict):
                    continue
                raw_sid = str(st.get("id") or "")
                choice_key = raw_sid if raw_sid else "default"
                label = str(st.get("label") or choice_key).strip()
                style_key_to_id[choice_key.lower()] = raw_sid
                style_criteria[choice_key] = f"Use the '{label}' sprite style."
            if len(style_criteria) >= 2:
                questions["sprite_style"] = {
                    "type": "choice",
                    "instructions": "Pick the most fitting sprite style for the companion right now.",
                    "criteria": style_criteria,
                }
    fn = decide_fn or gemini_decide
    model = (cfg or {}).get("decision_model") or "gemini-decision-2"
    try:
        res = fn(api_key=api_key, input_data=compact_input, questions=questions, model=model, timeout=10)
        answers = (res or {}).get("answers") or {}
        eff = ((answers.get("thinking_effort") or {}).get("choice") or "").strip().lower()
        rmode = ((answers.get("reply_mode") or {}).get("choice") or "").strip().lower()
        prob_raw = (answers.get("should_interrupt") or {}).get("noul")
        try:
            prob = float(prob_raw) if prob_raw is not None else 1.0
        except (TypeError, ValueError):
            prob = 1.0
        picked_mood = None
        picked_motion = None
        picked_style = None
        if controls_mood:
            m_raw = ((answers.get("mood") or {}).get("choice") or "").strip().lower()
            if m_raw in VALID_MOODS:
                picked_mood = m_raw
            mt_raw = ((answers.get("motion_trigger") or {}).get("choice") or "").strip().lower()
            if mt_raw in ("spin_gaze", "happy_dance", "poke"):
                picked_motion = mt_raw
            if style_key_to_id:
                st_raw = ((answers.get("sprite_style") or {}).get("choice") or "").strip().lower()
                if st_raw in style_key_to_id:
                    picked_style = style_key_to_id[st_raw]
        return {
            "used": True,
            "thinking_effort": eff if eff in ("none", "low", "high") else None,
            "reply_mode": rmode if rmode in ("buddy", "critic", "guide") else None,
            "should_interrupt": prob >= 0.5,
            "interrupt_prob": max(0.0, min(1.0, prob)),
            "mood": picked_mood,
            "motion_trigger": picked_motion,
            "sprite_style": picked_style,
            "latency_ms": int((res or {}).get("latency_ms") or 0),
        }
    except Exception:
        return fail_open


def _fmt_tok_count(val: int) -> str:
    n = max(0, int(val or 0))
    if n >= 1000:
        return f"{n / 1000.0:.1f}k"
    return str(n)


def format_usage_summary(usage):
    """Normalize provider token usage metadata into a compact dict and status string."""
    raw = usage if isinstance(usage, dict) else {}
    if not raw:
        return {}, ""
    in_tok = int(
        raw.get("promptTokenCount")
        or raw.get("prompt_tokens")
        or raw.get("input_tokens")
        or 0
    )
    out_tok = int(
        raw.get("candidatesTokenCount")
        or raw.get("completion_tokens")
        or raw.get("output_tokens")
        or 0
    )
    thought_tok = int(raw.get("thoughtsTokenCount") or 0)
    pt_details = raw.get("prompt_tokens_details") if isinstance(raw.get("prompt_tokens_details"), dict) else {}
    cached_tok = int(
        raw.get("cachedContentTokenCount")
        or pt_details.get("cached_tokens")
        or raw.get("prompt_cache_hit_tokens")
        or raw.get("cache_read_input_tokens")
        or 0
    )
    if not (in_tok or out_tok or cached_tok or thought_tok):
        return {}, ""
    norm = {
        "in_tokens": in_tok,
        "cached_tokens": cached_tok,
        "out_tokens": out_tok,
        "thought_tokens": thought_tok,
    }
    in_part = f"{_fmt_tok_count(in_tok)} in"
    if cached_tok:
        in_part += f" ({_fmt_tok_count(cached_tok)} cached)"
    out_part = f"{_fmt_tok_count(out_tok)} out"
    if thought_tok:
        out_part += f" (+{_fmt_tok_count(thought_tok)} think)"
    return norm, f"{in_part} / {out_part}"


def _resolve_thinking_level(
    provider,
    model,
    configured_level,
    effective_mode,
    escalated,
    use_orch,
    use_tools,
    routed_effort=None,
):
    """Resolve effective thinking level (clamping DeepSeek 'medium' -> 'low')."""
    cfg_lvl = str(configured_level or "auto").strip().lower()
    if cfg_lvl and cfg_lvl != "auto":
        if provider == "deepseek" and cfg_lvl == "medium":
            return "low"
        return cfg_lvl

    if routed_effort in ("none", "low", "high"):
        if routed_effort == "none":
            return "none" if provider == "deepseek" else "minimal"
        if routed_effort == "low":
            return "low"
        return "high" if (provider == "deepseek" or use_orch) else "medium"

    if use_orch:
        if escalated or effective_mode in ("guide", "critic"):
            return "high"
        return "low" if provider == "deepseek" else "medium"
    if escalated or use_tools:
        return "low" if provider == "deepseek" else "medium"
    if effective_mode in ("guide", "critic"):
        return "low"
    return "none" if provider == "deepseek" else "minimal"


def ask_companion(
    user_message,
    app_id,
    config,
    app_state=None,
    snapshot_b64=None,
    media_attachments=None,
    escalate=False,
    history=None,
    memory_text=None,
    medium_term_memory=None,
    thread_id=None,
    mode_id="auto",
    action_history=None,
    force_general_model=False,
    allow_walkout=False,
    allow_memory_write=True,
    require_paid_model=None,
    use_orchestrator=None,
    allow_agent_tools=None,
    allow_git_push=False,
    agent_loop_fn=None,
    on_tool_event=None,
    auto_continue_segments=None,
    thinking_level=None,
    use_decision_router=None,
    decision_controls_mood=None,
    decide_fn=None,
    rooms_dir=None,
    shared_memory_path=None,
    chat_fn=None,
    multimodal_fn=None,
    max_tool_steps=None,
    cancel_event=None,
    edit_journal=None,
    tone_lean=None,
    allow_silent=False,
    extra_context="",
):
    """Ask the scoped Companion LLM, routing general chat, escalation/vision, or opt-in Orchestrator."""
    profile = get_profile(app_id)
    cfg = config or {}
    media_list = []
    for item in media_attachments or []:
        if not isinstance(item, dict) or not item.get("data"):
            continue
        media_list.append(
            {
                "mime_type": str(item.get("mime_type") or "image/png"),
                "data": str(item.get("data") or ""),
                "name": str(item.get("name") or ""),
                "size_bytes": int(item.get("size_bytes") or 0),
            }
        )
    if snapshot_b64:
        media_list.append(
            {
                "mime_type": "image/png",
                "data": str(snapshot_b64),
                "name": "canvas_snapshot.png",
                "size_bytes": 0,
            }
        )
    has_media = bool(media_list)
    has_non_image_media = any(
        not str(m.get("mime_type") or "").lower().startswith("image/")
        for m in media_list
    )
    use_vision = has_media
    is_escalated = bool(escalate or (use_vision and not force_general_model))

    _eff_modes_list = list_effective_modes(profile["app_id"], rooms_dir=rooms_dir)
    _custom_mode_ids = {m["mode_id"] for m in _eff_modes_list if m.get("is_custom")}
    _req_mode_str = str(mode_id or "auto").strip().lower()
    raw_mode = _req_mode_str if _req_mode_str in _custom_mode_ids else get_mode(mode_id)["mode_id"]
    router_enabled = (
        bool(cfg.get("companion_use_decision_router", False))
        if use_decision_router is None
        else bool(use_decision_router)
    )
    controls_mood = (
        bool(cfg.get("companion_decision_controls_mood", False))
        if decision_controls_mood is None
        else bool(decision_controls_mood)
    )
    avail_styles = (
        list_character_styles(profile["app_id"], rooms_dir=rooms_dir)
        if (router_enabled and controls_mood)
        else None
    )
    decision_res = (
        route_turn_with_decision_model(
            user_message=user_message,
            app_id=profile["app_id"],
            cfg=cfg,
            app_state=app_state,
            has_snapshot=use_vision,
            decide_fn=decide_fn,
            controls_mood=controls_mood,
            available_styles=avail_styles,
        )
        if router_enabled
        else {
            "used": False,
            "thinking_effort": None,
            "reply_mode": None,
            "mood": None,
            "motion_trigger": None,
            "sprite_style": None,
        }
    )

    decor_cfg = default_decor_for(profile["app_id"])
    dfile = get_room_dir(profile["app_id"], rooms_dir=rooms_dir) / "room_decor.json"
    if dfile.is_file():
        try:
            loaded_d = json.loads(dfile.read_text(encoding="utf-8"))
            if isinstance(loaded_d, dict):
                decor_cfg.update(loaded_d)
        except (OSError, json.JSONDecodeError):
            pass

    eff_tone_lean = str(tone_lean if tone_lean is not None else decor_cfg.get("auto_tone_lean", "balanced")).strip().lower()
    if raw_mode == "auto":
        if decision_res.get("used") and decision_res.get("reply_mode") in ("buddy", "critic", "guide"):
            effective_mode = decision_res["reply_mode"]
        else:
            effective_mode = classify_auto_mode(user_message, has_snapshot=use_vision, tone_lean=eff_tone_lean)
    else:
        effective_mode = raw_mode
    mode_info = resolve_effective_mode(profile["app_id"], effective_mode, rooms_dir=rooms_dir)

    general_model = cfg.get("companion_general_model") or "gemma-4-31b-it"
    escalate_model = cfg.get("companion_escalate_model") or "gemini-helium"
    orch_provider = cfg.get("companion_orchestrator_provider") or "gemini"
    orch_model = cfg.get("companion_orchestrator_model") or "gemini-4-neon"
    base_provider = cfg.get("companion_provider") or "gemini"

    if use_orchestrator is None:
        use_orch = bool(decor_cfg.get("use_orchestrator", False))
    else:
        use_orch = bool(use_orchestrator)

    if allow_agent_tools is None:
        allow_tools = bool(decor_cfg.get("allow_agent_tools", False))
    else:
        allow_tools = bool(allow_agent_tools)

    if require_paid_model is None:
        pfile = get_room_dir(profile["app_id"], rooms_dir=rooms_dir) / "privacy.json"
        priv = default_privacy_for(profile["app_id"])
        if pfile.is_file():
            try:
                loaded_p = json.loads(pfile.read_text(encoding="utf-8"))
                if isinstance(loaded_p, dict):
                    priv.update(loaded_p)
            except (OSError, json.JSONDecodeError):
                pass
        paid_only_enforced = bool(priv.get("require_paid_model", False))
    else:
        paid_only_enforced = bool(require_paid_model)

    room_model = str(decor_cfg.get("model_override") or "").strip()
    room_escalate_model = str(decor_cfg.get("escalate_model_override") or "").strip()

    def _is_free_model_id(mid):
        low = str(mid or "").strip().lower()
        return low.startswith("gemma") or ":free" in low

    if use_orch:
        model = (room_escalate_model or room_model or orch_model) if is_escalated else (room_model or orch_model)
        active_provider = infer_provider_for_model(model, fallback=orch_provider, cfg=cfg)
    elif is_escalated:
        model = room_escalate_model or room_model or escalate_model
        active_provider = infer_provider_for_model(model, fallback=base_provider, cfg=cfg)
    elif paid_only_enforced:
        if room_model and not _is_free_model_id(room_model):
            model = room_model
        else:
            model = room_escalate_model or escalate_model
        active_provider = infer_provider_for_model(model, fallback=base_provider, cfg=cfg)
    else:
        model = room_model or general_model
        active_provider = infer_provider_for_model(model, fallback=base_provider, cfg=cfg)

    if use_vision:
        deepseek_vision_ok = (
            active_provider == "deepseek"
            and "v4-pro" not in str(model or "").lower()
            and not has_non_image_media
        )
        if active_provider != "gemini" and not deepseek_vision_ok:
            if use_orch:
                vis_model = room_escalate_model or room_model or orch_model
                if infer_provider_for_model(vis_model, fallback=orch_provider, cfg=cfg) != "gemini":
                    vis_model = "gemini-helium"
            else:
                vis_model = room_escalate_model or escalate_model
                if infer_provider_for_model(vis_model, fallback="gemini", cfg=cfg) != "gemini":
                    vis_model = "gemini-helium"
            active_provider = "gemini"
            model = vis_model

    api_key = get_api_key(cfg, active_provider)
    if (
        not api_key
        and active_provider != "openai_compat"
        and chat_fn is None
        and multimodal_fn is None
        and agent_loop_fn is None
    ):
        raise ProviderError(
            f"Missing API key for provider '{active_provider}'. Open Settings or set its environment variable."
        )

    # Conditional RAG: inject full menu docs when user wants step-by-step guidance or custom RAG mode.
    if effective_mode == "guide" or bool(mode_info.get("use_rag")):
        rag_snippets = retrieve_scoped_context(
            profile["app_id"],
            user_message,
            top_k=6,
            rooms_dir=rooms_dir,
        )
        rag_block = "\n".join(f"- {s}" for s in rag_snippets) if rag_snippets else "(none)"
        rag_section = f"Scoped Reference ({profile['display_name']}):\n{rag_block}\n\n"
        length_rule = (
            "Give clear numbered steps grounded in the Scoped Reference when available."
            if effective_mode == "guide"
            else "Use the Scoped Reference when helpful; stay concise and true to the active mode."
        )
    else:
        rag_snippets = []
        rag_section = ""
        length_rule = (
            "STRICT BREVITY: Keep your reply to 1-2 short, punchy sentences with NO unsolicited tutorial essays or menu lists."
        )

    mem_block = (
        memory_text
        if memory_text is not None
        else load_combined_memory(
            profile["app_id"],
            rooms_dir=rooms_dir,
            shared_path=shared_memory_path,
        )
    ).strip()
    state_block = format_app_state(app_state, app_id=profile["app_id"])

    act_lines = [f"- {line}" for line in (action_history or [])[-12:] if str(line).strip()]
    act_block = "\n".join(act_lines) if act_lines else "(none recorded yet)"

    practice_snip = format_practice_context_snippet(profile["app_id"], rooms_dir=rooms_dir)
    practice_section = f"Practice & Skill Progress:\n{practice_snip}\n\n" if practice_snip else ""

    room_ctx_snip = format_room_context_snippet(profile["app_id"], decor_cfg, rooms_dir=rooms_dir)
    room_ctx_section = f"Room Stage:\n{room_ctx_snip}\n\n" if room_ctx_snip else ""

    from .corridor import format_corridor_bonds_snippet

    bonds_snip = format_corridor_bonds_snippet(profile["app_id"], rooms_dir=rooms_dir)
    bonds_section = f"Corridor Bonds:\n{bonds_snip}\n\n" if bonds_snip else ""

    roster_section = ""
    if profile["app_id"] == "pepako_puppet":
        try:
            from .interactions import format_kami_roster_pulse_snippet

            roster_snip = format_kami_roster_pulse_snippet(rooms_dir=rooms_dir)
            if roster_snip:
                roster_section = f"Roster Pulse:\n{roster_snip}\n\n"
        except Exception:
            roster_section = ""

    med_block = (
        str(medium_term_memory).strip()
        if medium_term_memory is not None
        else load_effective_medium_term_memory(
            profile["app_id"],
            thread_id=thread_id,
            rooms_dir=rooms_dir,
        )
    )
    med_section = f"Medium-Term Context:\n{med_block}\n\n" if med_block else ""

    hist_lines = []
    for turn in (history or [])[-8:]:
        role = str(turn.get("role", "user") or "user")
        if role.strip().lower() in _NOISY_HISTORY_ROLES:
            continue
        txt = " ".join(str(turn.get("text", "")).split())[:240]
        if txt:
            hist_lines.append(f"{role}: {txt}")
    hist_lines = hist_lines[-6:]
    hist_block = "\n".join(hist_lines) if hist_lines else "(new conversation)"

    mem_hint = (
        '"ONLY save a durable long-term preference/hardware/workflow fact; NEVER save one-off jokes, filenames, or current-canvas comments; leave empty string almost always"'
        if allow_memory_write
        else '"always empty string"'
    )
    can_emit_actions = bool(profile["app_id"] == "pepako_puppet" or use_orch)
    silent_hint = ',"silent":false' if allow_silent else ""
    silent_rule = (
        ' Set "silent":true (or text "[SILENT]") if you prefer to just listen quietly without chiming in.'
        if allow_silent
        else ""
    )
    if effective_mode == "roast" and allow_walkout:
        schema_line = (
            '{"mood":"idle|happy|thinking|sleepy|alert","text":"your reply",'
            f'"memory_note":{mem_hint},"persona_note":"rare short quirk/inside-joke self-note or empty","choices":[]'
            f'{silent_hint},"terminate_session":false}}'
        )
        walkout_rule = (
            " Set terminate_session=true ONLY if the canvas/edit is hilariously catastrophic or eye-bleeding."
            + silent_rule
        )
    elif can_emit_actions:
        schema_line = (
            '{"mood":"idle|happy|thinking|sleepy|alert","text":"your reply",'
            f'"memory_note":{mem_hint},"persona_note":"rare short quirk/inside-joke self-note or empty","choices":[]'
            f'{silent_hint},"actions":[]}}'
        )
        walkout_rule = (
            " Optionally include 0-4 clickable follow-up options in 'choices' as "
            '[{"label":"short button","reply":"message sent when clicked"}]. '
            + silent_rule
            + " When the user explicitly asks to change Figures settings/UI/companion/engine, add a provider preset, "
            "clean memory, compact chat, add an interaction, or open a tool, include allowlisted entries in 'actions' "
            "(types: set_ui_mode{mode:clean|workshop}, switch_app{app_id}, set_motion_style{motion_style}, "
            "set_sprite_style{style_id}, set_sprite_fx{fx_id}, update_config{updates:{companion_provider,"
            "companion_general_model,companion_escalate_model,companion_orchestrator_provider,"
            "companion_orchestrator_model,companion_thinking_level,companion_use_decision_router,"
            "companion_decision_controls_mood,companion_autostart_kami,companion_autolink_follow_focus,"
            "companion_max_tool_steps,companion_auto_continue_turns,companion_use_thread_embeddings,"
            "companion_pack_server_url,openai_compat_base_url,figures_theme,add_model_preset:{provider,model}}}, "
            "cleanup_memory{app_id}, compact_chat{app_id}, add_interaction{app_id,interaction}, "
            "open_dialog{dialog:settings|kami_hub|room_hub|decor|practice|forge|companion_studio}, "
            "submit_request{from_app_id,kind,title,details}). "
            "Never include secrets/api_keys. Leave actions=[] for normal chat."
        )
    else:
        schema_line = (
            '{"mood":"idle|happy|thinking|sleepy|alert","text":"your reply",'
            f'"memory_note":{mem_hint},"persona_note":"rare short quirk/inside-joke self-note or empty","choices":[],'
            f'"kami_request":null{silent_hint}}}'
        )
        walkout_rule = (
            " Optionally include 0-4 clickable follow-up options in 'choices' as "
            '[{"label":"short button","reply":"message sent when clicked"}]. '
            'Optionally set "kami_request":{"kind":"asset_needed|new_interaction|missing_sprite|model_or_setting|code_change","title":"...","details":"..."} '
            "ONLY when you genuinely need Kami to improve Figures or add something for you (normally null)."
            + silent_rule
        )

    can_use_tools_with_media = (not has_media) or (multimodal_fn is None)
    tool_decls = (
        get_gemini_tool_declarations(profile["app_id"], allow_git_push=bool(allow_git_push))
        if (
            allow_tools
            and active_provider in ("gemini", "deepseek")
            and can_use_tools_with_media
            and (chat_fn is None or agent_loop_fn is not None)
        )
        else []
    )
    tool_rule = ""
    if tool_decls:
        tool_names = ", ".join(t["name"] for t in tool_decls)
        push_note = (
            " You are explicitly authorized to push your clean committed changes using git_checkpoint(action='push') after tests pass."
            if allow_git_push
            else " Never push to git remotes without user approval."
        )
        tool_rule = (
            f" You have live local tools ({tool_names})—use them directly to inspect files, search code, "
            "apply exact edits, or run diagnostics/tests instead of asking the user to paste snippets. "
            "Batch independent read_file/search_code calls in parallel, group multiple edits to one file via edit_file(edits=[...]), and avoid re-reading files you already inspected; "
            "use search_threads/manage_threads for cross-thread recall and medium-term working context. "
            "Use screen_overlay(action='capture_screen') to view the full display with a 0..1 coordinate grid before pointing, circling, or boxing UI elements on screen, "
            "and use grounded_web_search to verify factual claims with cited sources instead of guessing. "
            "Before editing live Figures source files, run git_checkpoint(action='status' or 'commit') so changes are safely reversible."
            f"{push_note} "
            "When you edit code, verify with py_compile and unittest before answering."
        )

    eff_max_steps = (
        max(4, min(120, int(max_tool_steps)))
        if max_tool_steps is not None
        else max(4, min(120, int(cfg.get("companion_max_tool_steps", 32 if use_orch else 16))))
    )
    eff_auto_continue = (
        max(0, min(3, int(auto_continue_segments)))
        if auto_continue_segments is not None
        else max(0, min(3, int(cfg.get("companion_auto_continue_turns", 1))))
    )

    resolved_thinking = _resolve_thinking_level(
        provider=active_provider,
        model=model,
        configured_level=(thinking_level if thinking_level is not None else cfg.get("companion_thinking_level", "auto")),
        effective_mode=effective_mode,
        escalated=is_escalated,
        use_orch=use_orch,
        use_tools=bool(tool_decls),
        routed_effort=decision_res.get("thinking_effort"),
    )

    # Prefix-cache-friendly ordering: static persona & output contract FIRST, dynamic mode/state/message LAST.
    active_persona = (
        f"You are {profile['mascot_name']}, a freshly initialized desktop companion for {profile['display_name']} "
        "developing your own voice over time."
        if bool(decor_cfg.get("fresh_maturity_mode", False))
        else profile["persona_prompt"]
    )
    system_prompt = (
        f"{active_persona}\n"
        f"Output valid JSON ONLY (no markdown fences) matching:\n{schema_line}\n"
        f"{walkout_rule}{tool_rule}\n"
        f"{mode_info['prompt']}\n"
        f"{length_rule}"
    )

    emergent_txt = load_emergent_persona(profile["app_id"], rooms_dir=rooms_dir).strip()
    emergent_section = f"Emergent Self-Notes:\n{emergent_txt}\n\n" if emergent_txt else ""
    extra_ctx_clean = str(extra_context or "").strip()
    kit_auto_parts = []
    if profile["app_id"] == "firefox":
        try:
            from . import firefox_tools as _ff

            pm = _ff.normalize_kit_privacy_mode(decor_cfg.get("kit_privacy_mode", "strict"))
            ext_pm = (
                _ff.normalize_kit_privacy_mode(app_state.get("privacy_mode", "strict"))
                if isinstance(app_state, dict)
                else "strict"
            )
            msg_low = str(user_message or "").lower()
            urls_seen = []
            for m in re.findall(r"https?://[^\s<>\"'`]+", str(user_message or "")):
                cleaned_u = m.rstrip(".,;:!?)")
                if cleaned_u not in urls_seen:
                    urls_seen.append(cleaned_u)
            if (
                not urls_seen
                and (pm in ("full", "naked") or ext_pm in ("full", "naked"))
                and isinstance(app_state, dict)
                and app_state.get("active_url")
                and not app_state.get("active_page_text")
                and any(k in msg_low for k in ("page", "tab", "site", "this", "see", "read", "open", "what"))
            ):
                urls_seen.append(str(app_state["active_url"]))
            for target_u in urls_seen[:2]:
                pg = _ff.fetch_web_page(target_u, max_chars=3500, timeout=8)
                if pg.get("ok"):
                    snippet = [f"URL: {pg.get('url') or target_u}"]
                    if pg.get("title"):
                        snippet.append(f"Title: {pg['title']}")
                    if pg.get("text"):
                        snippet.append(f"Text: {pg['text']}")
                    if pg.get("media_urls"):
                        snippet.append("Media URLs: " + ", ".join(pg["media_urls"][:6]))
                    kit_auto_parts.append("\n".join(snippet))
                else:
                    kit_auto_parts.append(f"URL: {target_u} (fetch failed: {pg.get('error')})")
            if any(k in msg_low for k in ("extension", "addon", "add-on", "theme", "profile")):
                pinfo = _ff.inspect_firefox_profile(privacy_mode=pm)
                if pinfo.get("ok"):
                    ext_names = ", ".join(e["name"] for e in (pinfo.get("extensions") or ())[:15])
                    th_name = (pinfo.get("active_theme") or {}).get("name") or "default"
                    kit_auto_parts.append(
                        f"Firefox Profile ({pm}): theme={th_name}, extensions({pinfo.get('extension_count', 0)})={ext_names}, userChrome.css={pinfo.get('has_userchrome_css')}"
                    )
        except Exception:
            pass
    if kit_auto_parts:
        kit_blob = "Kit Live Web Reader Digest:\n" + "\n---\n".join(kit_auto_parts)
        extra_ctx_clean = f"{extra_ctx_clean}\n\n{kit_blob}".strip() if extra_ctx_clean else kit_blob
    extra_section = f"{extra_ctx_clean}\n\n" if extra_ctx_clean else ""

    media_badge_txt = format_media_badges(media_attachments)
    media_section = f"Attached Media:\n{media_badge_txt}\n\n" if media_badge_txt else ""
    clean_user_msg = (user_message or "").strip() or (
        "Please inspect the attached media." if has_media else ""
    )

    user_prompt = (
        f"Active App: {profile['display_name']} (Mascot: {profile['mascot_name']})\n\n"
        f"Persistent User Memory:\n{mem_block}\n\n"
        f"{emergent_section}"
        f"{med_section}"
        f"{practice_section}"
        f"{room_ctx_section}"
        f"{bonds_section}"
        f"{roster_section}"
        f"{rag_section}"
        f"Recent Chat:\n{hist_block}\n\n"
        f"Recent Action History:\n{act_block}\n\n"
        f"Mode: {mode_info['label']}\n\n"
        f"Live App State:\n{state_block}\n\n"
        f"{extra_section}"
        f"{media_section}"
        f"User message: {clean_user_msg}"
    )

    if cancel_event is not None and cancel_event.is_set():
        return {
            "mood": "idle",
            "text": "(Turn cancelled by user.)",
            "memory_note": "",
            "persona_note": "",
            "silent": False,
            "terminate_session": False,
            "actions": [],
            "choices": [],
            "cancelled": True,
            "meta": {
                "provider": active_provider,
                "model": model,
                "effective_mode": effective_mode,
                "escalated": is_escalated,
                "used_orchestrator": use_orch,
                "used_vision": use_vision,
                "media_count": len(media_list),
                "latency_ms": 0,
                "thinking_stripped": False,
                "rag_count": len(rag_snippets),
                "paid_only_enforced": paid_only_enforced,
                "thinking_level": resolved_thinking,
                "usage": {},
                "usage_summary": "",
                "decision_routed": bool(decision_res.get("used")),
                "decision_sprite_style": None,
                "decision_motion_trigger": None,
                "hit_step_limit": False,
                "tool_summary": "",
                "tool_calls": [],
                "cancelled": True,
            },
        }

    if tool_decls:
        if agent_loop_fn is not None:
            loop_fn = agent_loop_fn
            loop_kwargs = {}
        elif active_provider == "deepseek":
            loop_fn = openai_compatible_agent_turn
            loop_kwargs = {"provider": active_provider}
        else:
            loop_fn = gemini_agent_turn
            loop_kwargs = {}
        loop_kwargs.update(
            {
                "api_key": api_key,
                "model": model,
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "tool_declarations": tool_decls,
                "tool_executor": lambda n, a: execute_agent_tool(
                    n,
                    a,
                    app_id=profile["app_id"],
                    rooms_dir=rooms_dir,
                    allow_git_push=bool(allow_git_push),
                    edit_journal=edit_journal,
                ),
                "temperature": 0.25,
                "max_tokens": 16384 if active_provider == "gemini" else 8192,
                "timeout": 90,
                "max_steps": eff_max_steps,
            }
        )
        if has_media and (agent_loop_fn is None or _accepts_kwarg(loop_fn, "media_items")):
            loop_kwargs["media_items"] = media_list
        if agent_loop_fn is None or _accepts_kwarg(loop_fn, "thinking_level"):
            loop_kwargs["thinking_level"] = resolved_thinking
        if agent_loop_fn is None or _accepts_kwarg(loop_fn, "on_tool_event"):
            loop_kwargs["on_tool_event"] = on_tool_event
        if agent_loop_fn is None or _accepts_kwarg(loop_fn, "auto_continue_segments"):
            loop_kwargs["auto_continue_segments"] = eff_auto_continue
        if agent_loop_fn is None or _accepts_kwarg(loop_fn, "cancel_event"):
            loop_kwargs["cancel_event"] = cancel_event
        resp = loop_fn(**loop_kwargs)
    elif has_media:
        call_mm = multimodal_fn or chat_complete_multimodal
        mm_kwargs = {
            "provider": active_provider,
            "api_key": api_key,
            "model": model,
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "images": media_list,
            "temperature": 0.35,
            "max_tokens": 4096,
            "timeout": 90 if has_non_image_media else 60,
        }
        if multimodal_fn is None or _accepts_kwarg(call_mm, "thinking_level"):
            mm_kwargs["thinking_level"] = resolved_thinking
        resp = call_mm(**mm_kwargs)
    else:
        call_chat = chat_fn or chat_complete
        chat_kwargs = {
            "provider": active_provider,
            "api_key": api_key,
            "model": model,
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "temperature": 0.35,
            "max_tokens": 4096,
            "timeout": 45,
        }
        if active_provider == "openai_compat" and chat_fn is None:
            chat_kwargs["base_url"] = cfg.get("openai_compat_base_url") or "http://127.0.0.1:11434/v1"
        if chat_fn is None or _accepts_kwarg(call_chat, "thinking_level"):
            chat_kwargs["thinking_level"] = resolved_thinking
        resp = call_chat(**chat_kwargs)

    raw_text = resp.get("text") or ""
    mood = "idle"
    reply_text = raw_text.strip()
    memory_note = ""
    persona_note = ""
    is_silent = False
    terminate_session = False
    actions = []
    choices = []
    kami_request = None
    was_cancelled = bool(resp.get("cancelled", False) or (cancel_event is not None and cancel_event.is_set()))

    try:
        parsed = extract_json_block(raw_text)
        if isinstance(parsed, dict) and (parsed.get("text") is not None or parsed.get("silent")):
            cand_mood = str(parsed.get("mood") or "idle").strip().lower()
            mood = cand_mood if cand_mood in VALID_MOODS else "idle"
            reply_text = str(parsed.get("text") or "").strip()
            memory_note = str(parsed.get("memory_note") or "").strip()
            persona_note = str(parsed.get("persona_note") or "").strip()
            terminate_session = bool(parsed.get("terminate_session", False)) and allow_walkout
            choices = sanitize_companion_choices(parsed.get("choices"))
            raw_kr = parsed.get("kami_request")
            if isinstance(raw_kr, dict) and str(raw_kr.get("title") or "").strip():
                kami_request = {
                    "kind": str(raw_kr.get("kind") or "asset_needed").strip().lower(),
                    "title": str(raw_kr.get("title") or "").strip()[:120],
                    "details": str(raw_kr.get("details") or "").strip()[:400],
                }
            is_silent = bool(parsed.get("silent", False)) or (reply_text.upper() == "[SILENT]")
            if is_silent and reply_text.upper() == "[SILENT]":
                reply_text = ""
            if can_emit_actions and parsed.get("actions"):
                from .orchestrator import validate_kami_actions

                actions = validate_kami_actions(parsed.get("actions"))
        else:
            mood, reply_text = _salvage_partial_json_text(raw_text)
    except ValueError:
        mood, reply_text = _salvage_partial_json_text(raw_text)

    if allow_silent and reply_text.strip().upper() == "[SILENT]":
        is_silent = True
        reply_text = ""

    if decision_res.get("used") and controls_mood:
        dec_mood = decision_res.get("mood")
        if dec_mood in VALID_MOODS:
            mood = dec_mood

    if not allow_memory_write:
        memory_note = ""
        persona_note = ""

    norm_usage, usage_summary = format_usage_summary(resp.get("usage"))

    return {
        "mood": mood,
        "text": reply_text,
        "memory_note": memory_note,
        "persona_note": persona_note,
        "silent": is_silent,
        "terminate_session": terminate_session,
        "actions": actions,
        "choices": choices,
        "kami_request": kami_request,
        "cancelled": was_cancelled,
        "meta": {
            "provider": active_provider,
            "model": model,
            "effective_mode": effective_mode,
            "escalated": is_escalated,
            "used_orchestrator": use_orch,
            "used_vision": use_vision,
            "media_count": len(media_list),
            "latency_ms": resp.get("latency_ms", 0),
            "thinking_stripped": bool(resp.get("thinking")),
            "rag_count": len(rag_snippets),
            "paid_only_enforced": paid_only_enforced,
            "thinking_level": resolved_thinking,
            "usage": norm_usage,
            "usage_summary": usage_summary,
            "decision_routed": bool(decision_res.get("used")),
            "decision_sprite_style": (
                decision_res.get("sprite_style") if (decision_res.get("used") and controls_mood) else None
            ),
            "decision_motion_trigger": (
                decision_res.get("motion_trigger") if (decision_res.get("used") and controls_mood) else None
            ),
            "hit_step_limit": bool(resp.get("hit_step_limit", False)),
            "tool_summary": str(resp.get("tool_summary") or ""),
            "tool_calls": list(resp.get("tool_calls") or []),
            "cancelled": was_cancelled,
        },
    }
