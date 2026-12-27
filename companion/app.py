"""Standalone multi-app X-tan / Wilber Companion GTK3 + Cairo application."""

import base64
import io
from pathlib import Path
import random
import subprocess
import sys
import threading
import time

from PIL import Image

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SHARED_DIR = _REPO_ROOT / "shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))

from ai_lab.config import get_api_key, get_key_source, load_config, save_config  # noqa: E402
from ai_lab.pngtuber import (  # noqa: E402
    ACCESSORY_CATALOG,
    DISPLAY_MODES,
    MOTION_STYLES,
    SPRITE_FX_CATALOG,
    STAGE_FRAMES,
    PngTuberStateMachine,
    create_pngtuber_canvas,
    load_character_pack,
    slice_sprite_into_paper_doll,
)
from ai_lab.providers import GEMINI_TTS_MODELS, GEMINI_TTS_VOICES, ProviderError, list_models  # noqa: E402
from ai_lab.segmentation import prepare_image_for_api  # noqa: E402
from ai_lab.sprite_engines import load_custom_pack_engine  # noqa: E402

try:
    from .agy_tools import (  # noqa: E402
        ALLOWED_PLUGIN_ACTIONS,
        copy_to_clipboard,
        create_agy_theme_plugin,
        fetch_agy_plugins,
        fetch_agy_usage,
        format_agy_live_state,
        launch_agy_in_terminal,
        list_agy_themes,
        manage_agy_plugin,
        merge_antigravity_hook_event,
        recommend_slash_commands,
    )
    _HAS_AGY_TOOLS = True
except ImportError:
    _HAS_AGY_TOOLS = False
    ALLOWED_PLUGIN_ACTIONS = ()
    copy_to_clipboard = create_agy_theme_plugin = fetch_agy_plugins = None
    fetch_agy_usage = format_agy_live_state = launch_agy_in_terminal = None
    list_agy_themes = manage_agy_plugin = merge_antigravity_hook_event = None
    recommend_slash_commands = None
from .agent_tools import rollback_edit_snapshots  # noqa: E402
from .audio import RoomJukebox, SoundEngine  # noqa: E402
from .brain import ask_companion  # noqa: E402
try:
    from .cachyos_tools import (  # noqa: E402
        BUILTIN_SENSITIVE_PATHS,
        collect_disk_usage,
        collect_failed_services,
        collect_pending_updates,
        collect_system_summary,
        crawl_system_and_programs,
    )
    _HAS_CACHYOS_TOOLS = True
except ImportError:
    _HAS_CACHYOS_TOOLS = False
    BUILTIN_SENSITIVE_PATHS = ()
    collect_disk_usage = collect_failed_services = collect_pending_updates = collect_system_summary = None
    crawl_system_and_programs = None
from .storage_room import (  # noqa: E402
    discover_mounted_drives,
    ensure_storage_room,
    get_storage_root,
    stash_file_to_storage,
)
from .phrases import pick_phrase, refresh_phrases_with_llm  # noqa: E402
from .presence import (  # noqa: E402
    MicroReactionEngine,
    QUICK_GESTURES,
    SilentObservationLog,
    TextingDebounceBuffer,
    compute_circadian_profile,
    detect_system_resume,
    evaluate_sleep_condition,
    is_in_comfort_cooldown,
    probe_system_fatigue_metrics,
    probe_system_load_norm,
    split_two_beat_reply,
)
from .vision_opt import get_default_vision_session  # noqa: E402
from .extensions import (  # noqa: E402
    CORE_API_VERSION,
    approve_extension_for_core,
    discover_extensions,
)
from .decor import (  # noqa: E402
    CHARM_CATALOG,
    FURNITURE_CATALOG,
    MINI_AGENT_CATALOG,
    WALLPAPER_CATALOG,
    RoomDecorStage,
    get_unlocked_room_items,
)
from .room_stage import InteractiveRoomStage, pick_visit_candidate  # noqa: E402
from .forge import BRIDGE_KINDS, forge_companion_pack, install_forged_bridge  # noqa: E402
from .pack_manager import (  # noqa: E402
    build_pack_server_index,
    discover_external_packs,
    export_clean_figures_repo,
    export_companion_pack,
    export_private_pack_server,
    fetch_remote_pack_index,
    install_companion_pack_zip,
    install_remote_pack,
    load_clean_release_defaults,
    uninstall_external_pack,
)
from .studio import (  # noqa: E402
    EDITABLE_FILES as STUDIO_EDITABLE_FILES,
    STANDARD_SPRITE_STATES as STUDIO_SPRITE_STATES,
    attach_companion_mesh,
    auto_align_sprite_to_idle,
    create_handcrafted_companion,
    import_companion_sprite,
    inspect_companion_sprites,
    list_managed_companions,
    load_companion_file,
    save_companion_file,
    set_companion_enabled,
    update_companion_character_meta,
    validate_companion,
)
from .core_updater import (  # noqa: E402
    apply_safe_core_update,
    create_core_rollback_snapshot,
    inspect_core_update_status,
)
from .fonts import resolve_bubble_font, sync_companion_fonts  # noqa: E402
from .heuristics import HeuristicEngine  # noqa: E402
from .history import (  # noqa: E402
    append_chat_turn,
    clear_chat_history,
    compact_chat_history_local,
    has_chat_rollforward,
    load_recent_chat,
    rewind_chat_history,
    rollforward_chat_history,
)
from .interactions import AutonomyScheduler  # noqa: E402
from .media import (  # noqa: E402
    AUDIO_MIME_MAP,
    IMAGE_MIME_MAP,
    MAX_ATTACHMENTS_PER_TURN,
    MAX_TOTAL_MEDIA_BYTES,
    MediaAttachmentError,
    SUPPORTED_MIME_MAP,
    VIDEO_MIME_MAP,
    format_byte_size,
    format_media_badges,
    load_media_bytes,
    load_media_file,
    media_kind_icon,
    parse_file_uris,
)
from .mini_apps import load_mini_app_manifest  # noqa: E402
from .orchestrator import (  # noqa: E402
    apply_approved_request,
    apply_config_update_action,
    audit_all_rooms_memory,
    cleanup_room_memory_local,
    compact_chat_history_with_kami,
    list_companion_requests,
    orchestrate_room_memory_cleanup,
    resolve_companion_request,
    submit_companion_request,
    triage_requests_with_kami,
)
try:
    from .kameleon_tools import (  # noqa: E402
        fetch_kameleon_doctor,
        fetch_kameleon_kde_context,
        fetch_kameleon_profiles,
        format_kameleon_live_state,
        install_kameleon_store_addon,
        launch_kameleon_gui,
        load_kameleon_profile,
        rollback_kameleon_latest,
        save_kameleon_profile,
    )
    _HAS_KAMELEON_TOOLS = True
except ImportError:
    _HAS_KAMELEON_TOOLS = False
    fetch_kameleon_doctor = fetch_kameleon_kde_context = fetch_kameleon_profiles = None
    format_kameleon_live_state = None
    install_kameleon_store_addon = launch_kameleon_gui = load_kameleon_profile = None
    rollback_kameleon_latest = save_kameleon_profile = None
try:
    from .theme_generator import (  # noqa: E402
        DEFAULT_WALLPAPER_MODEL,
        generate_theme_set_blueprint,
        generate_wallpaper_with_nano_banana,
        materialize_theme_set_in_kameleon,
        search_store_for_blueprint,
    )
    _HAS_THEME_GENERATOR = True
except ImportError:
    _HAS_THEME_GENERATOR = False
    DEFAULT_WALLPAPER_MODEL = ""
    generate_theme_set_blueprint = generate_wallpaper_with_nano_banana = None
    materialize_theme_set_in_kameleon = search_store_for_blueprint = None
from .profiles import (  # noqa: E402
    APP_PROFILES,
    COMPANION_MODES,
    get_companion_category,
    get_companion_parent,
    get_companion_siblings,
    get_companion_variants,
    get_default_app_id,
    get_mode,
    get_profile,
    group_profile_ids,
    is_variant_companion,
    list_character_styles,
    list_mode_ids,
    list_profile_ids,
    resolve_character_style_dir,
)
from .voice_pipeline import get_ipa_backend_name, text_to_ipa  # noqa: E402
from .practice import (  # noqa: E402
    GIMP_PRACTICE_CANVASES,
    add_custom_challenge,
    append_generated_tier_challenges,
    build_next_tier_prompt,
    build_practice_grade_prompt,
    delete_custom_challenge,
    generate_gimp_practice_image,
    generate_offline_next_tier,
    get_practice_mode,
    get_practice_mode_label,
    get_room_progress_path,
    get_track_challenges,
    list_available_tracks,
    load_companion_progress,
    parse_next_tier_response,
    parse_practice_grade_response,
    record_practice_grade,
    set_post_grad_unlocked,
    summarize_companion_progress,
    toggle_challenge_done,
)
from .rooms import (  # noqa: E402
    append_emergent_persona_note,
    append_room_memory_note,
    copy_pack_assets_to_room,
    ensure_room,
    export_companion_soul,
    export_room_bundle,
    import_companion_soul,
    import_room_bundle,
    list_rooms,
    load_emergent_persona,
    load_room_decor,
    load_room_goal,
    load_room_memory,
    load_room_privacy,
    load_shared_memory,
    reset_emergent_persona,
    save_emergent_persona,
    save_room_decor,
    save_room_goal,
    save_room_memory,
    save_room_privacy,
    save_shared_memory,
    summarize_room,
)
from .corridor import (  # noqa: E402
    call_companion_friend,
    drain_signals,
    fanout_corridor_guests,
    format_signals_snippet,
    post_passing_handoff,
    run_ambient_hallway_banter,
    send_signal,
)
from .proactive import (  # noqa: E402
    ProactiveController,
    is_fullscreen_window_active,
    run_gemma_passive_reporter,
    run_screen_narrator,
)
try:
    from .firefox_tools import package_kit_webext_xpi  # noqa: E402
except ImportError:
    package_kit_webext_xpi = None
from .bridge_setup import (  # noqa: E402
    BRIDGE_ACCESS_LABELS,
    BRIDGE_ACCESS_LEVELS,
    build_bridge_guidance_prompt,
    get_bridge_access_level,
    inspect_bridge_setup,
    launch_companion_app,
    list_all_bridge_setups,
    resolve_app_launch_spec,
    resolve_bridge_script_cmd,
    run_auto_bridge_install,
    run_bridge_sync_once,
    set_bridge_access_level,
)
from .dandy_voice import (  # noqa: E402
    build_dandy_wav_bank,
    dandy_bank_dir,
    make_gemini_dandy_tts_fn,
)
from .engine_settings import (  # noqa: E402
    get_engine_settings_schema,
    resolve_engine_params,
)
from .music_snippets import MUSIC_GENRE_LABELS  # noqa: E402
from .theming import build_gtk_theme_css, list_themes, resolve_theme  # noqa: E402
from .xeyes_context import (  # noqa: E402
    InteractionContextTracker,
    compute_gaze_vector,
    probe_global_pointer,
)
from .server import CompanionIPCServer  # noqa: E402
from .roaming import MascotRoamer  # noqa: E402
from .threads import (  # noqa: E402
    VALID_LANES,
    create_group,
    create_thread,
    maybe_autotitle_thread,
    get_active_thread_id,
    list_groups,
    list_threads,
    load_room_medium_term_memory,
    move_thread_to_group,
    save_room_medium_term_memory,
    search_threads,
    set_active_thread,
)
from .speech import (  # noqa: E402
    VOICE_MODE_LABELS,
    VOICE_MODES,
    TypewriterSpeechController,
    list_animalese_banks,
)
from .voice_engines import (  # noqa: E402
    BYTEBEAT_PRESETS,
    GIBBERLINK_PROTOCOLS,
    TRACKER_FALLBACK_PRESET_ID,
    UTAU_FORMANT_PRESET_ID,
    VOICE_OVERRIDE_MOODS,
    discover_bytebeat_files,
    discover_tracker_modules,
    discover_utau_banks,
    find_ggwave_binary,
    gemini_tts_cache_path,
    get_tracker_channel_count,
    list_tracker_sample_names,
    render_gemini_tts_sentence_wav,
    resolve_voice_for_mood,
    validate_bytebeat_formula,
)
from .watcher import (  # noqa: E402
    ActionHistory,
    AppAutoLinker,
    BridgeOverrideController,
    VisualChangeWatcher,
    analyze_image_heuristics,
    build_process_patterns,
    capture_active_window_image,
    detect_active_window_app,
    detect_firefox_private_window,
    is_target_app_running,
)


CANVAS_APPS = ("gimp", "krita", "inkscape")


def run_companion_app(
    initial_app=None,
    port=None,
    windowed=False,
    show_mascot=True,
    show_chat=True,
    character_dir=None,
    base_only=False,
    sandbox_dir=None,
    safe_mode=False,
):
    """Launch the GTK3 Companion chat window, PNGTuber overlay, and IPC server."""
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango

    try:
        GLib.set_prgname("figures")
        GLib.set_application_name("Figures")
    except Exception:
        pass

    sb_root = None
    if sandbox_dir:
        sb_root = Path(sandbox_dir).expanduser().resolve()
        sb_rooms = sb_root / "rooms"
        sb_packs = sb_root / "packs"
        sb_rooms.mkdir(parents=True, exist_ok=True)
        sb_packs.mkdir(parents=True, exist_ok=True)
        from . import decor as _decor_mod, pack_manager as _pm_mod, practice as _prac_mod, rooms as _rooms_mod, studio as _studio_mod

        _rooms_mod.DEFAULT_ROOMS_DIR = sb_rooms
        _pm_mod.DEFAULT_PACKS_DIR = sb_packs
        _decor_mod.DEFAULT_ROOMS_DIR = sb_rooms
        _prac_mod.DEFAULT_ROOMS_DIR = sb_rooms
        _studio_mod.DEFAULT_ROOMS_DIR = sb_rooms
        _studio_mod.DEFAULT_PACKS_DIR = sb_packs

    cfg = load_config()
    ipc_port = int(port if port is not None else cfg.get("companion_port", 18421))

    if initial_app is None:
        initial_app = "pepako_puppet" if base_only else get_default_app_id(cfg=cfg)
    profile = get_profile(initial_app)
    initial_room = ensure_room(profile["app_id"])
    if base_only and not (initial_room["room_dir"] / "room_decor.json").is_file():
        seed_d = load_room_decor("pepako_puppet")
        seed_d["stage_frame"] = "desk"
        seed_d["voice_mode"] = "auto"
        seed_d["motion_style"] = "smooth"
        save_room_decor("pepako_puppet", seed_d)
    saved_mode = get_mode(cfg.get("companion_mode") or "auto")["mode_id"]
    initial_decor = load_room_decor(profile["app_id"])
    initial_priv = load_room_privacy(profile["app_id"])
    initial_style = str(initial_decor.get("sprite_style") or "")
    _wilber_starter = _REPO_ROOT / "assets" / "wilber_pngtuber"
    default_pack_dir = (
        _wilber_starter
        if (_wilber_starter / "character.json").exists()
        else (_REPO_ROOT / "assets" / "pepako_puppet")
    )
    if character_dir:
        initial_pack_dir = Path(character_dir)
    else:
        initial_pack_dir = (
            resolve_character_style_dir(profile["app_id"], initial_style)
            or profile["character_dir"]
            or default_pack_dir
        )
    pack = load_character_pack(
        initial_pack_dir, auto_create_starter=not bool(character_dir)
    )
    sm = PngTuberStateMachine(
        talk_cycle_ms=pack["talk_cycle_ms"],
        blink_min_s=pack["blink_min_s"],
        blink_max_s=pack["blink_max_s"],
        blink_duration_s=pack["blink_duration_s"],
    )
    heuristics = HeuristicEngine()
    action_history = ActionHistory(max_entries=25)
    app_linker = AppAutoLinker()
    bridge_overrides = BridgeOverrideController()
    autonomy = AutonomyScheduler()
    proactive_ctrl = ProactiveController()
    micro_rx = MicroReactionEngine()
    _obs_rooms_dir = (sb_root / "rooms") if sb_root is not None else None
    if _obs_rooms_dir is None:
        from . import rooms as _obs_rooms_mod

        _obs_rooms_dir = _obs_rooms_mod.DEFAULT_ROOMS_DIR
    silent_obs = SilentObservationLog(max_items=12, ttl_s=21600.0, rooms_dir=_obs_rooms_dir)
    debounce_buf = TextingDebounceBuffer(delay_ms=1800)
    interaction_tracker = InteractionContextTracker()
    watcher = VisualChangeWatcher(
        threshold_pct=float(cfg.get("companion_watch_threshold_pct", 6.0)),
        min_cooldown_s=45.0,
    )
    sound_engine = SoundEngine(enabled=bool(cfg.get("companion_sound_enabled", True)))
    room_jukebox = RoomJukebox()

    available_fonts = sync_companion_fonts()
    initial_voice_mode = str(initial_decor.get("voice_mode") or "auto").lower()
    if initial_voice_mode not in VOICE_MODES:
        initial_voice_mode = "auto"

    roamer = MascotRoamer(
        enabled=bool(initial_decor.get("roam_enabled", False)),
        fairy_mode=(profile["app_id"] == "antigravity_tan"),
    )
    decor_stage = RoomDecorStage(app_id=profile["app_id"])
    decor_stage.sync_from_decor(initial_decor, app_id=profile["app_id"])
    room_stage = InteractiveRoomStage(app_id=profile["app_id"])
    room_stage.sync_from_decor(initial_decor, app_id=profile["app_id"])

    state = {
        "app_id": profile["app_id"],
        "thread_id": get_active_thread_id(profile["app_id"]),
        "mode_id": saved_mode,
        "pack": pack,
        "transparent": not windowed,
        "always_on_top": True,
        "show_mascot": bool(show_mascot),
        "show_quick_input": True,
        "walked_out": False,
        "require_paid_model": bool(initial_priv.get("require_paid_model", False)),
        "agy_usage": None,
        "agy_plugins": None,
        "available_fonts": available_fonts,
        "bubble_font": str(initial_decor.get("bubble_font") or ""),
        "sprite_style": initial_style,
        "active_menu": None,
        "sentence_audio_active": False,
        "voice_mode": initial_voice_mode,
        "voice_fx_layer": str(initial_decor.get("voice_fx_layer") or "none"),
        "last_reply_ts": 0.0,
        "compact_warned_convs": set(),
        "last_mascot_h": None,
        "suppress_anchor": False,
        "roam_enabled": roamer.enabled,
        "pointer_over_mascot": False,
        "roam_pause_until": 0.0,
        "roam_synced": False,
        "animalese_bank": str(initial_decor.get("animalese_bank") or "default"),
        "voice_stride": max(1, min(4, int(initial_decor.get("voice_stride") or 2))),
        "utau_bank": str(initial_decor.get("utau_bank") or ""),
        "bytebeat_preset": str(initial_decor.get("bytebeat_preset") or "42_melody"),
        "bytebeat_formula": str(initial_decor.get("bytebeat_formula") or ""),
        "tracker_mod_file": str(initial_decor.get("tracker_mod_file") or ""),
        "tracker_sample_idx": int(initial_decor.get("tracker_sample_idx", -1)),
        "tts_model": str(initial_decor.get("tts_model") or "gemini-3.8-flash-lite-tts"),
        "tts_voice": str(initial_decor.get("tts_voice") or "Kore"),
        "voice_pitch": float(initial_decor.get("voice_pitch", 1.0) or 1.0),
        "voice_speed": float(initial_decor.get("voice_speed", 1.0) or 1.0),
        "gibberlink_handshake": bool(initial_decor.get("gibberlink_handshake", True)),
        "gibberlink_protocol": int(initial_decor.get("gibberlink_protocol", 1)),
        "bytebeat_rate": int(initial_decor.get("bytebeat_rate", 8000) or 8000),
        "bytebeat_chopped": bool(initial_decor.get("bytebeat_chopped", False)),
        "chopped_speech": bool(initial_decor.get("chopped_speech", False)),
        "tracker_play_mode": str(initial_decor.get("tracker_play_mode") or "blips"),
        "tracker_channels": str(initial_decor.get("tracker_channels") or "1,2"),
        "mood_voice_map": dict(initial_decor.get("mood_voice_map") or {}),
        "sprite_fx": str(initial_decor.get("sprite_fx") or "none"),
        "sprite_fx_speed": float(initial_decor.get("sprite_fx_speed", 1.0) or 1.0),
        "stage_frame": str(initial_decor.get("stage_frame") or "none"),
        "motion_style": str(
            initial_decor.get("motion_style")
            or (
                "oscilloscope_crt"
                if profile["app_id"] in ("audacity", "lmms")
                else ("still" if profile["app_id"] in ("scratch", "snap", "turbowarp") else "smooth")
            )
        ),
        "display_mode": str(initial_decor.get("display_mode") or "auto"),
        "accessory_id": str(initial_decor.get("accessory_id") or ""),
        "music_genre": str(initial_decor.get("music_genre") or "auto"),
        "voice_params": dict(initial_decor.get("voice_params") or {}),
        "fx_params": dict(initial_decor.get("fx_params") or {}),
        "motion_params": dict(initial_decor.get("motion_params") or {}),
        "bridge_watchers": {},
        "auto_bridge_watcher_key": "",
        "xeyes_digest": "",
        "base_only": bool(base_only),
        "sandbox_dir": str(sb_root) if sb_root is not None else "",
        "safe_mode": bool(safe_mode),
        "cancel_event": None,
        "last_edit_journal": [],
        "last_redo_edit_journal": [],
        "mascot_scale": 1.0,
        "tts_req_seq": 0,
        "app_states": {},
        "snapshots": {},
        "firefox_instances": {},
        "firefox_target_instance": "auto",
        "debounce_timer_id": None,
        "beat2_timer_id": None,
        "beat_seq": 0,
        "last_wall_ts": time.time(),
        "last_mono_ts": time.monotonic(),
        "last_activity_ts": time.monotonic(),
        "pre_peek_pos": None,
        "last_banter_ts": 0.0,
        "pending_media": [],
        "clipboard_seq": 0,
        "history": [],
        "busy": False,
        "syncing_ui": False,
        "last_watch_ts": 0.0,
        "ui_mode": cfg.get("companion_ui_mode") if cfg.get("companion_ui_mode") in ("clean", "workshop") else "clean",
        "last_interaction": "(none)",
    }
    typewriter = TypewriterSpeechController()

    # --- CSS for mascot speech bubble & inline quick-chat bar (semantic theming) ---
    css = Gtk.CssProvider()

    def _apply_theme(theme_id="default", persist=False):
        theme_doc = resolve_theme(theme_id)
        css.load_from_data(build_gtk_theme_css(theme_doc).encode("utf-8"))
        state["figures_theme"] = theme_doc["id"]
        if persist:
            cfg["figures_theme"] = theme_doc["id"]
            try:
                save_config(cfg)
            except Exception:
                pass

    state["figures_theme"] = str(cfg.get("figures_theme") or "default").strip().lower()
    _apply_theme(state["figures_theme"], persist=False)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER
    )

    bubble_font_css = Gtk.CssProvider()
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(),
        bubble_font_css,
        Gtk.STYLE_PROVIDER_PRIORITY_USER + 1,
    )

    def _apply_bubble_font(app_id, decor=None):
        fam, size = resolve_bubble_font(app_id, decor, state["available_fonts"].keys())
        if fam:
            safe_fam = fam.replace('"', "")
            rule = f'.companion-bubble label {{ font-family: "{safe_fam}"; font-size: {int(size)}pt; }}'
        else:
            rule = f".companion-bubble label {{ font-size: {int(size)}pt; }}"
        bubble_font_css.load_from_data(rule.encode("utf-8"))

    _apply_bubble_font(profile["app_id"], initial_decor)

    def _show_widget_tree(widget):
        widget.set_no_show_all(False)
        widget.show_all()
        widget.set_no_show_all(True)

    # --- Floating Mascot Window ---
    app_icon_path = _REPO_ROOT / "assets" / "icons" / "ai-desktop-companion.svg"
    if app_icon_path.is_file():
        try:
            Gtk.Window.set_default_icon_from_file(str(app_icon_path))
        except Exception:
            pass
    mascot_win = Gtk.Window(title=f"{profile['mascot_name']} Companion")
    if app_icon_path.is_file():
        try:
            mascot_win.set_icon_from_file(str(app_icon_path))
        except Exception:
            pass
    mascot_win.set_decorated(windowed)
    mascot_win.set_keep_above(True)
    mascot_win.set_resizable(False)
    mascot_win.set_accept_focus(True)
    mascot_win.set_app_paintable(True)
    mascot_win.add_events(
        Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK
    )

    screen = mascot_win.get_screen()
    rgba_visual = screen.get_rgba_visual() if screen else None
    if rgba_visual is not None and screen.is_composited():
        mascot_win.set_visual(rgba_visual)

    def _on_mascot_draw(_widget, cr):
        if state["transparent"] and rgba_visual is not None and screen.is_composited():
            cr.set_source_rgba(0.0, 0.0, 0.0, 0.0)
        else:
            cr.set_source_rgba(0.14, 0.16, 0.20, 0.95)
        cr.set_operator(1)
        cr.paint()
        cr.set_operator(2)
        return False

    mascot_win.connect("draw", _on_mascot_draw)

    mascot_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    mascot_vbox.set_border_width(8)

    bubble_box = Gtk.Box()
    bubble_box.get_style_context().add_class("companion-bubble")
    bubble_scroll = Gtk.ScrolledWindow()
    bubble_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    bubble_scroll.set_propagate_natural_height(True)
    bubble_scroll.set_max_content_height(180)
    bubble_scroll.set_shadow_type(Gtk.ShadowType.NONE)
    bubble_lbl = Gtk.Label(xalign=0.5)
    bubble_lbl.set_line_wrap(True)
    bubble_lbl.set_width_chars(28)
    bubble_lbl.set_max_width_chars(28)
    bubble_scroll.add(bubble_lbl)
    bubble_box.pack_start(bubble_scroll, True, True, 0)
    bubble_event_box = Gtk.EventBox()
    bubble_event_box.set_visible_window(False)
    bubble_event_box.set_above_child(False)
    bubble_event_box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
    bubble_event_box.add(bubble_box)
    bubble_box.set_no_show_all(True)
    bubble_box.hide()

    canvas = create_pngtuber_canvas(pack, sm, decor_stage=decor_stage, room_stage=room_stage)
    _init_fx_p = resolve_engine_params("fx", state["sprite_fx"], state.get("fx_params"))
    canvas.set_sprite_fx(
        state["sprite_fx"],
        float(_init_fx_p.get("speed", state["sprite_fx_speed"]) or state["sprite_fx_speed"]),
        float(_init_fx_p.get("intensity", 1.0) or 1.0),
    )
    canvas.set_stage_frame(state["stage_frame"])
    canvas.set_motion_style(state["motion_style"])
    canvas.configure_motion_engine(resolve_engine_params("motion", state["motion_style"], state.get("motion_params")))
    if hasattr(canvas, "set_audio_monitor"):
        canvas.set_audio_monitor(sound_engine.scope_monitor)
    canvas.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)

    quick_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    quick_box.get_style_context().add_class("companion-quickbar")
    quick_entry = Gtk.Entry()
    quick_entry.get_style_context().add_class("companion-quick-entry")
    quick_entry.set_placeholder_text(f"Ask {profile['mascot_name']}...")
    quick_entry.set_width_chars(17)
    quick_entry.set_hexpand(True)
    quick_send_btn = Gtk.Button(label="➤")
    quick_send_btn.set_tooltip_text("Send message")
    quick_send_btn.get_style_context().add_class("companion-quick-btn")
    quick_chat_btn = Gtk.Button(label="↗")
    quick_chat_btn.set_tooltip_text("Toggle full Chat window")
    quick_chat_btn.get_style_context().add_class("companion-quick-btn")
    quick_menu_btn = Gtk.Button(label="☰")
    quick_menu_btn.set_tooltip_text("Companion Menu")
    quick_menu_btn.get_style_context().add_class("companion-quick-btn")
    quick_box.pack_start(quick_entry, True, True, 0)
    quick_box.pack_start(quick_send_btn, False, False, 0)
    quick_box.pack_start(quick_chat_btn, False, False, 0)
    quick_box.pack_start(quick_menu_btn, False, False, 0)
    quick_box.set_no_show_all(True)

    mascot_vbox.pack_start(bubble_event_box, False, False, 0)
    mascot_vbox.pack_start(canvas, True, True, 0)
    mascot_vbox.pack_start(quick_box, False, False, 0)

    mascot_win.add(mascot_vbox)

    # --- Companion Chat & Control Window ---
    chat_win = Gtk.Window(
        title="Figures — AI Desktop Companion [SAFE MODE]" if safe_mode else "Figures — AI Desktop Companion"
    )
    chat_win.set_default_size(780, 640)
    chat_win.set_size_request(440, 360)
    if app_icon_path.is_file():
        try:
            chat_win.set_icon_from_file(str(app_icon_path))
        except Exception:
            pass

    def _shrinkable_combo(cmb, min_w=85):
        try:
            for cell in cmb.get_cells():
                cell.set_property("ellipsize", 3)
        except Exception:
            pass
        cmb.set_size_request(min_w, -1)
        return cmb

    def _wrap_hstrip(inner_box):
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        sc.set_shadow_type(Gtk.ShadowType.NONE)
        sc.set_propagate_natural_height(True)
        sc.set_propagate_natural_width(False)
        sc.set_min_content_width(120)
        sc.add(inner_box)
        return sc

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    root.set_border_width(10)

    # Top bar: Grouped Companion Picker + Mode + Settings + Workshop + Mascot toggle
    top_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    app_combo = Gtk.ComboBoxText()
    app_combo.set_no_show_all(True)
    app_combo.hide()

    app_picker_btn = Gtk.MenuButton()
    app_picker_lbl = Gtk.Label(xalign=0.0)
    app_picker_lbl.set_ellipsize(3)
    app_picker_btn.add(app_picker_lbl)
    app_picker_btn.set_tooltip_text("Switch active companion (grouped by category)")

    picker_pop = Gtk.Popover.new(app_picker_btn)
    picker_pop.set_border_width(8)
    picker_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    picker_vbox.set_size_request(310, 390)
    picker_search = Gtk.SearchEntry()
    picker_search.set_placeholder_text("Filter companions...")
    picker_vbox.pack_start(picker_search, False, False, 0)
    picker_scroll = Gtk.ScrolledWindow()
    picker_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    picker_scroll.set_vexpand(True)
    picker_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    picker_scroll.add(picker_list_box)
    picker_vbox.pack_start(picker_scroll, True, True, 0)
    picker_pop.add(picker_vbox)
    picker_vbox.show_all()
    app_picker_btn.set_popover(picker_pop)

    def _update_picker_button_label(active_id):
        prof = get_profile(active_id)
        suffix = "" if prof["character_dir"] else " (placeholder)"
        app_picker_lbl.set_text(f"{prof['mascot_name']}{suffix} ▾")
        app_picker_btn.set_tooltip_text(f"{prof['display_name']} — {prof['mascot_name']}")

    def _rebuild_picker_list(filter_text=""):
        for ch in list(picker_list_box.get_children()):
            picker_list_box.remove(ch)
        q = str(filter_text or "").strip().lower()
        cur_id = state.get("app_id") or profile["app_id"]
        cur_parent = get_companion_parent(cur_id)
        disabled_set = {str(x).strip().lower() for x in (cfg.get("disabled_companions") or []) if str(x).strip()}
        vis_ids = [
            pid for pid in list_profile_ids(base_only=bool(state.get("base_only")))
            if pid == "pepako_puppet" or pid == cur_id or pid not in disabled_set
        ]
        vis_set = set(vis_ids)
        if q:
            vis_ids = [
                pid for pid in vis_ids
                if q in pid.lower()
                or q in get_profile(pid)["display_name"].lower()
                or q in get_profile(pid)["mascot_name"].lower()
            ]
            top_ids = vis_ids
        else:
            top_ids = [pid for pid in vis_ids if not is_variant_companion(pid)]
        groups = group_profile_ids(top_ids)
        if not groups:
            picker_list_box.pack_start(Gtk.Label(label="No matching companions.", xalign=0.0), False, False, 4)
            picker_vbox.show_all()
            return
        for cid, clabel, ids in groups:
            def _make_btn(pid, indent=0):
                prof = get_profile(pid)
                dot = "● " if pid == cur_id else "   "
                suffix = "" if prof["character_dir"] else " (placeholder)"
                btn = Gtk.Button(label=f"{dot}{prof['mascot_name']}  ·  {prof['display_name']}{suffix}")
                btn.set_relief(Gtk.ReliefStyle.NONE)
                if indent:
                    btn.set_margin_start(indent)
                try:
                    btn.get_child().set_xalign(0.0)
                    btn.get_child().set_ellipsize(3)
                except Exception:
                    pass

                def _pick(_b, target=pid):
                    picker_pop.popdown()
                    app_linker.note_manual_switch(target)
                    _switch_app(target, sync_combo=True)

                btn.connect("clicked", _pick)
                return btn

            hdr = Gtk.Label(xalign=0.0)
            hdr.set_markup(f"<small><b>{GLib.markup_escape_text(clabel)}</b></small>")
            hdr.set_margin_top(4)
            picker_list_box.pack_start(hdr, False, False, 0)
            for pid in ids:
                picker_list_box.pack_start(_make_btn(pid), False, False, 0)
                if not q:
                    v_kids = [vid for vid in get_companion_variants(pid) if vid in vis_set]
                    if v_kids:
                        v_lbl = "Models / Crew" if pid == "antigravity_tan" else "Alternates"
                        exp = Gtk.Expander(label=f"{v_lbl} ({len(v_kids)})")
                        exp.set_margin_start(14)
                        exp.set_expanded(cur_parent == pid or cur_id in v_kids)
                        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                        for vid in v_kids:
                            inner.pack_start(_make_btn(vid, indent=6), False, False, 0)
                        exp.add(inner)
                        picker_list_box.pack_start(exp, False, False, 1)
        picker_vbox.show_all()

    picker_search.connect("search-changed", lambda e: _rebuild_picker_list(e.get_text()))
    app_picker_btn.connect("clicked", lambda _b: _rebuild_picker_list(picker_search.get_text()))

    def _populate_app_combo(select_id=None):
        prev_sync = state.get("syncing_ui", False)
        state["syncing_ui"] = True
        try:
            app_combo.remove_all()
            disabled_set = {str(x).strip().lower() for x in (cfg.get("disabled_companions") or []) if str(x).strip()}
            target = select_id or state.get("app_id") or profile["app_id"]
            for pid in list_profile_ids(base_only=bool(state.get("base_only"))):
                if pid != "pepako_puppet" and pid != target and pid in disabled_set:
                    continue
                prof = get_profile(pid)
                suffix = "" if prof["character_dir"] else " (placeholder)"
                app_combo.append(pid, f"{prof['display_name']} — {prof['mascot_name']}{suffix}")
            app_combo.set_active_id(target)
            _update_picker_button_label(target)
        finally:
            state["syncing_ui"] = prev_sync

    _populate_app_combo(profile["app_id"])

    mode_combo = _shrinkable_combo(Gtk.ComboBoxText(), 85)
    for mid in list_mode_ids():
        mode_combo.append(mid, COMPANION_MODES[mid]["label"])
    mode_combo.set_active_id(state["mode_id"])

    ipc_lbl = Gtk.Label(xalign=1.0)
    ipc_lbl.set_ellipsize(3)
    ipc_lbl.set_max_width_chars(38)
    _shrinkable_combo(app_combo, 120)

    mascot_check = Gtk.CheckButton(label="Show Mascot")
    mascot_check.set_active(state["show_mascot"])

    settings_btn = Gtk.Button(label="Settings...")
    settings_btn.set_tooltip_text("Open Memory, Models & Sensor Settings in a separate window")

    ui_mode_btn = Gtk.ToggleButton(label="Workshop / Debug")
    ui_mode_btn.set_active(state["ui_mode"] == "workshop")
    ui_mode_btn.set_tooltip_text("Toggle between Clean daily mode and Workshop / Debug lab")

    top_box.pack_start(Gtk.Label(label="App:"), False, False, 0)
    top_box.pack_start(app_picker_btn, False, False, 0)
    top_box.pack_start(Gtk.Label(label="Mode:"), False, False, 0)
    top_box.pack_start(mode_combo, False, False, 0)
    top_spacer = Gtk.Box()
    top_box.pack_start(top_spacer, True, True, 0)
    top_box.pack_start(settings_btn, False, False, 0)
    top_box.pack_start(ui_mode_btn, False, False, 0)
    top_box.pack_start(mascot_check, False, False, 0)
    root.pack_start(top_box, False, False, 0)

    # Thread bar: split chat/dev/research threads, nested groups, medium-term memory & cross-thread recall
    thread_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    thread_combo = _shrinkable_combo(Gtk.ComboBoxText(), 95)
    thread_combo.set_hexpand(True)
    new_thread_btn = Gtk.Button(label="+ Thread")
    new_thread_btn.set_tooltip_text("Start a new split conversation thread (chat/dev/research)")
    groups_recall_btn = Gtk.Button(label="Groups & Recall...")
    groups_recall_btn.set_tooltip_text("Manage thread groups, edit medium-term memory, and search past threads")
    corridor_combo = _shrinkable_combo(Gtk.ComboBoxText(), 80)
    corridor_combo.append("", "Solo")
    corridor_combo.set_active_id("")
    corridor_combo.set_tooltip_text("Optional primary Corridor partner")
    crew_btn = Gtk.Button(label="Crew...")
    crew_btn.set_tooltip_text("Pick up to 3 extra companions for simultaneous Corridor replies")
    thread_bar.pack_start(Gtk.Label(label="Thread:"), False, False, 0)
    thread_bar.pack_start(thread_combo, True, True, 0)
    thread_bar.pack_start(Gtk.Label(label="Corridor:"), False, False, 0)
    thread_bar.pack_start(corridor_combo, False, False, 0)
    thread_bar.pack_start(crew_btn, False, False, 0)
    thread_bar.pack_start(new_thread_btn, False, False, 0)
    thread_bar.pack_start(groups_recall_btn, False, False, 0)
    root.pack_start(thread_bar, False, False, 0)

    # Chat transcript
    chat_scroll = Gtk.ScrolledWindow()
    chat_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    chat_scroll.set_min_content_height(155)
    chat_scroll.set_vexpand(True)
    chat_view = Gtk.TextView()
    chat_view.set_editable(False)
    chat_view.set_cursor_visible(False)
    chat_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    chat_view.set_left_margin(8)
    chat_view.set_right_margin(8)
    chat_view.set_top_margin(6)
    chat_view.set_bottom_margin(6)
    chat_buf = chat_view.get_buffer()
    chat_scroll.add(chat_view)
    root.pack_start(chat_scroll, True, True, 0)

    # Collapsible attachment preview strip (shown when 1+ media files are queued)
    attach_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    attach_scroll = Gtk.ScrolledWindow()
    attach_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
    attach_scroll.set_hexpand(True)
    attach_chips_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    attach_scroll.add(attach_chips_box)
    attach_clear_btn = Gtk.Button(label="Clear")
    attach_clear_btn.set_tooltip_text("Remove all queued media attachments")
    attach_bar.pack_start(attach_scroll, True, True, 0)
    attach_bar.pack_start(attach_clear_btn, False, False, 0)
    attach_bar.set_no_show_all(True)
    attach_bar.hide()
    root.pack_start(attach_bar, False, False, 0)

    # Clickable follow-up choices bar (hidden unless companion emits choices)
    choices_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    choices_bar.set_no_show_all(True)
    choices_bar.hide()
    root.pack_start(choices_bar, False, False, 0)

    # Compact quick-gesture chips + opt-in texting debounce toggle
    gesture_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    gesture_bar.set_margin_top(1)
    gesture_btns = {}
    for _gid, _glabel, _gtip in QUICK_GESTURES:
        _gb = Gtk.ToggleButton(label=_glabel) if _gid == "quiet" else Gtk.Button(label=_glabel)
        _gb.set_tooltip_text(_gtip)
        _gb.set_relief(Gtk.ReliefStyle.NONE)
        gesture_bar.pack_start(_gb, False, False, 0)
        gesture_btns[_gid] = _gb
    debounce_toggle = Gtk.ToggleButton(label="Debounce 1.8s")
    debounce_toggle.set_active(bool(initial_decor.get("texting_debounce_enabled", False)))
    debounce_toggle.set_relief(Gtk.ReliefStyle.NONE)
    debounce_toggle.set_tooltip_text(
        "Combine rapid short messages sent within 1.8s into one companion turn (opt-in)"
    )
    gesture_bar.pack_end(debounce_toggle, False, False, 0)
    root.pack_start(_wrap_hstrip(gesture_bar), False, False, 0)

    # Multiline Input bar (Enter to send, Shift+Enter for newline, Ctrl+V paste image)
    input_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    msg_scroll = Gtk.ScrolledWindow()
    msg_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    msg_scroll.set_min_content_height(40)
    msg_scroll.set_max_content_height(110)
    msg_scroll.set_shadow_type(Gtk.ShadowType.IN)
    msg_scroll.set_hexpand(True)
    msg_view = Gtk.TextView()
    msg_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    msg_view.set_left_margin(6)
    msg_view.set_right_margin(6)
    msg_view.set_top_margin(5)
    msg_view.set_bottom_margin(5)
    msg_view.set_tooltip_text("Enter to send · Shift+Enter for newline · Ctrl+V to paste image")
    msg_buf = msg_view.get_buffer()
    msg_scroll.add(msg_view)
    attach_btn = Gtk.Button(label="📎")
    attach_btn.set_tooltip_text("Attach image, audio, video, or PDF (or Ctrl+V paste image)")
    attach_btn.set_valign(Gtk.Align.END)
    send_btn = Gtk.Button(label="Send")
    send_btn.get_style_context().add_class("suggested-action")
    send_btn.set_valign(Gtk.Align.END)
    stop_btn = Gtk.Button(label="Stop")
    stop_btn.get_style_context().add_class("destructive-action")
    stop_btn.set_valign(Gtk.Align.END)
    stop_btn.set_tooltip_text("Cancel the active companion turn")
    stop_btn.set_no_show_all(True)
    stop_btn.hide()
    input_box.pack_start(msg_scroll, True, True, 0)
    input_box.pack_start(attach_btn, False, False, 0)
    input_box.pack_start(send_btn, False, False, 0)
    input_box.pack_start(stop_btn, False, False, 0)
    root.pack_start(input_box, False, False, 0)

    def _get_msg_text():
        s_it, e_it = msg_buf.get_bounds()
        return msg_buf.get_text(s_it, e_it, False)

    def _clear_msg_text():
        msg_buf.set_text("")

    def _set_msg_sensitive(flag):
        msg_view.set_sensitive(bool(flag))

    opts_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    escalate_check = Gtk.CheckButton(label="Escalate (Helium)")
    attach_snap_check = Gtk.CheckButton(label="Attach Canvas Snapshot (none)")
    attach_snap_check.set_sensitive(False)
    attach_snap_check.set_no_show_all(True)
    clear_snap_btn = Gtk.Button(label="Clear Snapshot")
    clear_snap_btn.set_sensitive(False)
    clear_snap_btn.set_no_show_all(True)
    sound_check = Gtk.CheckButton(label="Sound Blips")
    sound_check.set_active(bool(cfg.get("companion_sound_enabled", True)))
    call_back_btn = Gtk.Button(label="Call Mascot Back")
    call_back_btn.set_no_show_all(True)
    call_back_btn.hide()
    opts_box.pack_start(escalate_check, False, False, 0)
    auto_link_check = Gtk.CheckButton(label="Auto-Link Open Apps")
    auto_link_check.set_active(bool(cfg.get("companion_auto_link", True)))
    auto_link_check.set_tooltip_text(
        "Automatically switch companion when GIMP, Krita, Inkscape, Audacity, Firefox, or Antigravity is open or launched"
    )
    link_now_btn = Gtk.Button(label="Link Now")
    link_now_btn.set_tooltip_text("Scan running apps now and link to the active one")
    link_now_btn.set_no_show_all(True)
    bridge_override_check = Gtk.CheckButton(label="Bridge Auto-Overrides")
    bridge_override_check.set_active(bool(cfg.get("companion_bridge_overrides", True)))
    bridge_override_check.set_tooltip_text(
        "Allow bridges (e.g. Firefox private windows, CachyOS goblin mode, POST /override) to temporarily switch style/motion/FX without modifying saved decor"
    )
    bridge_override_check.set_no_show_all(True)

    opts_box.pack_start(attach_snap_check, False, False, 0)
    opts_box.pack_start(clear_snap_btn, False, False, 0)
    opts_box.pack_start(sound_check, False, False, 0)
    opts_box.pack_start(auto_link_check, False, False, 0)
    opts_box.pack_start(bridge_override_check, False, False, 0)
    opts_box.pack_start(link_now_btn, False, False, 0)
    rewind_btn = Gtk.Button(label="Rewind")
    rewind_btn.set_tooltip_text("Undo the last user/companion exchange (saved to .rewind.bak & redo stack)")
    rollforward_btn = Gtk.Button(label="Rollforward")
    rollforward_btn.set_tooltip_text("Redo / restore the last rewound chat exchange")
    rollforward_btn.set_sensitive(has_chat_rollforward(state["app_id"], thread_id=state.get("thread_id")))
    undo_edit_btn = Gtk.Button(label="Undo Edit")
    undo_edit_btn.set_tooltip_text("Restore files touched during the last Kami turn (toggles to Redo Edit after rollback)")
    undo_edit_btn.set_sensitive(False)
    opts_box.pack_start(rewind_btn, False, False, 0)
    opts_box.pack_start(rollforward_btn, False, False, 0)
    opts_box.pack_start(undo_edit_btn, False, False, 0)
    hold_btn = Gtk.ToggleButton(label="Hold")
    hold_btn.set_tooltip_text("DND / Hold: pause unprompted interactions & proactive check-ins while typing or busy")
    opts_box.pack_start(hold_btn, False, False, 0)
    opts_box.pack_start(call_back_btn, False, False, 0)
    root.pack_start(_wrap_hstrip(opts_box), False, False, 0)

    # Opt-in Auto-Watch bar (free Gemma 4 periodic visual check via KDE spectacle)
    watch_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    watch_box.set_no_show_all(True)
    auto_watch_check = Gtk.CheckButton(label="Auto-Watch (Gemma 4)")
    auto_watch_check.set_active(False)

    watch_interval_spin = Gtk.SpinButton.new_with_range(20, 300, 10)
    watch_interval_spin.set_value(int(cfg.get("companion_watch_interval_s", 60)))

    watch_thresh_spin = Gtk.SpinButton.new_with_range(2, 40, 1)
    watch_thresh_spin.set_value(float(cfg.get("companion_watch_threshold_pct", 6.0)))

    check_now_btn = Gtk.Button(label="Check Now")
    watch_box.pack_start(auto_watch_check, False, False, 0)
    watch_box.pack_start(Gtk.Label(label="Every (s):"), False, False, 0)
    watch_box.pack_start(watch_interval_spin, False, False, 0)
    watch_box.pack_start(Gtk.Label(label="Min change (%):"), False, False, 0)
    watch_box.pack_start(watch_thresh_spin, False, False, 0)
    watch_box.pack_start(check_now_btn, False, False, 0)
    root.pack_start(watch_box, False, False, 0)

    # Antigravity-tan quick CLI action bar (shown only for antigravity_tan)
    agy_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    agy_bar.set_no_show_all(True)
    agy_quota_btn = Gtk.Button(label="Check Quota")
    agy_plugins_btn = Gtk.Button(label="Plugins")
    agy_manage_btn = Gtk.Button(label="Manage Plugin...")
    agy_themes_btn = Gtk.Button(label="Themes")
    agy_make_theme_btn = Gtk.Button(label="Make Theme...")
    agy_rephrase_btn = Gtk.Button(label="Rephrase for Antigravity...")
    for _ab in (
        agy_quota_btn,
        agy_plugins_btn,
        agy_manage_btn,
        agy_themes_btn,
        agy_make_theme_btn,
        agy_rephrase_btn,
    ):
        agy_bar.pack_start(_ab, False, False, 0)
    agy_bar_wrap = _wrap_hstrip(agy_bar)
    agy_bar_wrap.set_no_show_all(True)
    agy_bar_wrap.hide()
    root.pack_start(agy_bar_wrap, False, False, 0)

    # KDE / Kameleon quick CLI action bar (shown only for kde_* dragon Kompanions)
    kde_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    kde_bar.set_no_show_all(True)
    kde_profiles_btn = Gtk.Button(label="Profiles")
    kde_load_btn = Gtk.Button(label="Apply Profile...")
    kde_save_btn = Gtk.Button(label="Save Live...")
    kde_doctor_btn = Gtk.Button(label="Doctor")
    kde_studio_btn = Gtk.Button(label="Theme Studio...")
    kde_gui_btn = Gtk.Button(label="Open Kameleon")
    for _kb in (kde_profiles_btn, kde_load_btn, kde_save_btn, kde_doctor_btn, kde_studio_btn, kde_gui_btn):
        kde_bar.pack_start(_kb, False, False, 0)
    kde_bar_wrap = _wrap_hstrip(kde_bar)
    kde_bar_wrap.set_no_show_all(True)
    kde_bar_wrap.hide()
    root.pack_start(kde_bar_wrap, False, False, 0)

    # GIMP Wilber Sandbox Demo quick bar (shown only for gimp)
    _WILBER_DEMO_CHOICES = [
        ("multiply_shadow", "Cast Shadow (Multiply 35%)"),
        ("dodge_burn", "Dodge & Burn (50% Gray Overlay)"),
        ("color_match", "Atmosphere Match (Soft Light 25%)"),
        ("vignette_focus", "Soft Vignette (Multiply + Mask)"),
        ("rim_light", "Edge Rim Light (Screen 45%)"),
        ("contrast_highpass", "Texture Pop (High-Pass Overlay)"),
    ]
    gimp_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    gimp_bar.set_no_show_all(True)
    gimp_bar.pack_start(Gtk.Label(label="Sandbox Demo:"), False, False, 0)
    gimp_demo_combo = Gtk.ComboBoxText()
    for _d_id, _d_lbl in _WILBER_DEMO_CHOICES:
        gimp_demo_combo.append(_d_id, _d_lbl)
    gimp_demo_combo.set_active(0)
    gimp_send_demo_btn = Gtk.Button(label="Queue Demo for GIMP")
    gimp_bar.pack_start(gimp_demo_combo, True, True, 0)
    gimp_bar.pack_start(gimp_send_demo_btn, False, False, 0)
    gimp_bar_wrap = _wrap_hstrip(gimp_bar)
    gimp_bar_wrap.set_no_show_all(True)
    gimp_bar_wrap.hide()
    root.pack_start(gimp_bar_wrap, False, False, 0)

    # CachyOS-tan read-only system tools & privacy blocklist bar (shown only for cachyos)
    cachyos_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    cachyos_bar.set_no_show_all(True)
    cachy_sys_btn = Gtk.Button(label="Sys Info")
    cachy_disk_btn = Gtk.Button(label="Disk & RAM")
    cachy_upd_btn = Gtk.Button(label="Updates")
    cachy_svc_btn = Gtk.Button(label="Services")
    cachy_crawl_btn = Gtk.Button(label="Crawl System Map")
    cachy_priv_btn = Gtk.Button(label="Privacy Blocklist...")
    for _cb in (cachy_sys_btn, cachy_disk_btn, cachy_upd_btn, cachy_svc_btn, cachy_crawl_btn, cachy_priv_btn):
        cachyos_bar.pack_start(_cb, False, False, 0)
    cachyos_bar_wrap = _wrap_hstrip(cachyos_bar)
    cachyos_bar_wrap.set_no_show_all(True)
    cachyos_bar_wrap.hide()
    root.pack_start(cachyos_bar_wrap, False, False, 0)

    # Dynamic modular mini-app quick-action bar (loaded from mini_app.json per room/pack)
    mini_app_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    mini_app_bar.set_no_show_all(True)
    mini_app_bar_wrap = _wrap_hstrip(mini_app_bar)
    mini_app_bar_wrap.set_no_show_all(True)
    mini_app_bar_wrap.hide()
    root.pack_start(mini_app_bar_wrap, False, False, 0)

    # Separate scrollable Memory, Models & Sensor Settings window (keeps chat_win compact on FHD monitors)
    settings_win = Gtk.Window(title="Figures — Memory, Models & Sensor Settings")
    settings_win.set_default_size(1040, 740)
    if app_icon_path.is_file():
        try:
            settings_win.set_icon_from_file(str(app_icon_path))
        except Exception:
            pass
    exp_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    exp_vbox.set_border_width(10)

    def _compact_combo(combo):
        combo.set_hexpand(True)
        try:
            for _cell in combo.get_cells():
                _cell.set_property("ellipsize", 3)  # Pango.EllipsizeMode.END
        except Exception:
            pass
        return combo

    sgrid = Gtk.Grid(column_spacing=10, row_spacing=6)
    gen_model_entry = Gtk.Entry()
    gen_model_entry.set_text(cfg.get("companion_general_model") or "gemma-4-31b-it")
    gen_model_entry.set_hexpand(True)

    esc_model_entry = Gtk.Entry()
    esc_model_entry.set_text(cfg.get("companion_escalate_model") or "gemini-helium")
    esc_model_entry.set_hexpand(True)

    api_key_lbl = Gtk.Label(label="Provider API Key:", xalign=1.0)
    api_key_entry = Gtk.Entry()
    api_key_entry.set_visibility(False)
    init_prov = cfg.get("companion_provider") or "gemini"
    api_key_entry.set_text(((cfg.get("api_keys") or {}).get(init_prov)) or "")
    api_key_entry.set_hexpand(True)
    key_src_lbl = Gtk.Label(xalign=0.0)
    key_src_lbl.set_ellipsize(3)

    def _active_settings_provider():
        return (provider_combo.get_active_id() if "provider_combo" in locals() else None) or init_prov

    def _refresh_key_lbl(prov=None):
        pv = prov or _active_settings_provider()
        api_key_lbl.set_text(f"{pv.title()} API Key:")
        src = get_key_source(cfg, pv)
        if src == "saved":
            key_src_lbl.set_text("Key saved (~/.config/ai_gimp_addons)")
        elif src:
            key_src_lbl.set_text(f"Using env var: {src}")
        elif pv == "openai_compat":
            key_src_lbl.set_text("Optional for local endpoints")
        else:
            key_src_lbl.set_text(f"No {pv} key set")

    _refresh_key_lbl(init_prov)

    auto_react_check = Gtk.CheckButton(label="Auto-react on local heuristics (hidden layer, etc.)")
    auto_react_check.set_active(bool(cfg.get("companion_auto_react", True)))
    walkout_check = Gtk.CheckButton(label="Allow 'Session Terminated' Walkout (Roast Mode)")
    walkout_check.set_active(bool(cfg.get("companion_allow_walkout", False)))
    walkout_check.set_no_show_all(True)
    test_walkout_btn = Gtk.Button(label="Test Walkout")
    test_walkout_btn.set_no_show_all(True)
    compact_hist_btn = Gtk.Button(label="Compact Chat")
    clear_hist_btn = Gtk.Button(label="Clear Chat History")
    save_cfg_btn = Gtk.Button(label="Save Settings")

    sgrid.attach(Gtk.Label(label="General Model:", xalign=1.0), 0, 0, 1, 1)
    sgrid.attach(gen_model_entry, 1, 0, 2, 1)
    sgrid.attach(Gtk.Label(label="Escalate / Vision Model:", xalign=1.0), 0, 1, 1, 1)
    sgrid.attach(esc_model_entry, 1, 1, 2, 1)
    sgrid.attach(api_key_lbl, 0, 2, 1, 1)
    sgrid.attach(api_key_entry, 1, 2, 1, 1)
    sgrid.attach(key_src_lbl, 2, 2, 1, 1)
    sgrid.attach(auto_react_check, 1, 3, 1, 1)
    sgrid.attach(save_cfg_btn, 2, 3, 1, 1)
    sgrid.attach(walkout_check, 1, 4, 1, 1)
    sgrid_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    sgrid_btns.pack_start(test_walkout_btn, False, False, 0)
    sgrid_btns.pack_start(compact_hist_btn, False, False, 0)
    sgrid_btns.pack_start(clear_hist_btn, False, False, 0)
    sgrid.attach(sgrid_btns, 2, 4, 1, 1)

    voice_mode_combo = _compact_combo(Gtk.ComboBoxText())
    for vm in VOICE_MODES:
        voice_mode_combo.append(vm, VOICE_MODE_LABELS.get(vm, vm))
    voice_mode_combo.set_active_id(state["voice_mode"])

    bank_combo = _compact_combo(Gtk.ComboBoxText())
    discovered_banks = list_animalese_banks(app_id=state["app_id"])
    bank_names = list(discovered_banks.keys()) or ["default"]
    for bname in bank_names:
        bank_combo.append(bname, bname)
    if state["animalese_bank"] not in bank_names:
        state["animalese_bank"] = bank_names[0]
    bank_combo.set_active_id(state["animalese_bank"])

    stride_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    stride_spin = Gtk.SpinButton.new_with_range(1, 4, 1)
    stride_spin.set_value(state["voice_stride"])
    stride_box.pack_start(Gtk.Label(label="Stride (every Nth letter):"), False, False, 0)
    stride_box.pack_start(stride_spin, False, False, 0)

    voice_opts_btn = Gtk.Button(label="Sound Settings...")
    sgrid.attach(Gtk.Label(label="Voice Mode:", xalign=1.0), 0, 5, 1, 1)
    sgrid.attach(voice_mode_combo, 1, 5, 1, 1)
    sgrid.attach(stride_box, 2, 5, 1, 1)
    sgrid.attach(Gtk.Label(label="Animalese Bank:", xalign=1.0), 0, 6, 1, 1)
    sgrid.attach(bank_combo, 1, 6, 1, 1)
    sgrid.attach(voice_opts_btn, 2, 6, 1, 1)

    font_combo = _compact_combo(Gtk.ComboBoxText())
    font_combo.append("", "(Companion Auto Font)")
    for fam in sorted(available_fonts.keys(), key=str.lower):
        font_combo.append(fam, fam)
    if state["bubble_font"] and state["bubble_font"] not in available_fonts:
        font_combo.append(state["bubble_font"], state["bubble_font"])
    font_combo.set_active_id(state["bubble_font"])

    sgrid.attach(Gtk.Label(label="Bubble Font:", xalign=1.0), 0, 7, 1, 1)
    sgrid.attach(font_combo, 1, 7, 1, 1)

    style_combo = _compact_combo(Gtk.ComboBoxText())
    fx_combo = _compact_combo(Gtk.ComboBoxText())
    for fx_id, fx_label in SPRITE_FX_CATALOG.items():
        fx_combo.append(fx_id, fx_label)
    fx_combo.set_active_id(state["sprite_fx"] if state["sprite_fx"] in SPRITE_FX_CATALOG else "none")
    fx_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    fx_box.pack_start(Gtk.Label(label="FX:"), False, False, 0)
    fx_box.pack_start(fx_combo, True, True, 0)

    sgrid.attach(Gtk.Label(label="Sprite Style:", xalign=1.0), 0, 8, 1, 1)
    sgrid.attach(style_combo, 1, 8, 1, 1)
    sgrid.attach(fx_box, 2, 8, 1, 1)

    paid_only_check = Gtk.CheckButton(label="Paid Model Only (skip free Gemma 4)")
    paid_only_check.set_active(state["require_paid_model"])
    roam_check = Gtk.CheckButton(label="Roam around screen when idle")
    roam_check.set_active(state["roam_enabled"])
    sgrid.attach(paid_only_check, 1, 9, 1, 1)
    sgrid.attach(roam_check, 2, 9, 1, 1)

    provider_combo = _compact_combo(Gtk.ComboBoxText())
    for _pv_id, _pv_lbl in (
        ("gemini", "Gemini"),
        ("deepseek", "DeepSeek (Flash / V4)"),
        ("openrouter", "OpenRouter"),
        ("groq", "Groq"),
        ("anthropic", "Anthropic (Claude)"),
        ("openai_compat", "OpenAI-Compat / Local"),
    ):
        provider_combo.append(_pv_id, _pv_lbl)
    provider_combo.set_active_id(cfg.get("companion_provider") or "gemini")
    provider_combo.set_tooltip_text(
        "Tip: Provider auto-infers from model name (e.g. deepseek-*, gemini-*, claude-*); this sets the default fallback."
    )
    fetch_models_btn = Gtk.Button(label="Fetch Models")
    fetch_models_btn.set_tooltip_text(
        "Fetch live model IDs from the selected provider API and add them to model autocomplete presets"
    )
    provider_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    provider_row.pack_start(provider_combo, True, True, 0)
    provider_row.pack_start(fetch_models_btn, False, False, 0)

    orch_model_entry = Gtk.Entry()
    orch_model_entry.set_text(cfg.get("companion_orchestrator_model") or "gemini-4-neon")
    orch_model_entry.set_hexpand(True)
    orch_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    orch_box.pack_start(Gtk.Label(label="Orch Model:"), False, False, 0)
    orch_box.pack_start(orch_model_entry, True, True, 0)

    room_model_entry = Gtk.Entry()
    room_model_entry.set_placeholder_text("Global default (e.g. gemini-helium)")
    room_model_entry.set_text(str(initial_decor.get("model_override") or ""))
    room_model_entry.set_hexpand(True)
    room_model_entry.set_tooltip_text(
        "Optional per-room model override for this companion (provider auto-infers from model name)"
    )

    room_esc_model_entry = Gtk.Entry()
    room_esc_model_entry.set_placeholder_text("Escalate override (e.g. gemini-4-neon)")
    room_esc_model_entry.set_text(str(initial_decor.get("escalate_model_override") or ""))
    room_esc_model_entry.set_hexpand(True)
    room_esc_model_entry.set_tooltip_text(
        "Optional per-room escalate/vision model override for this companion"
    )

    model_completion_store = Gtk.ListStore(str)

    def _rebuild_model_completions():
        model_completion_store.clear()
        seen = set()
        presets = cfg.get("model_presets") or {}
        active_pv = provider_combo.get_active_id() or init_prov
        ordered_pvs = [active_pv] + [pv for pv in presets.keys() if pv != active_pv]
        for pv in ordered_pvs:
            for mid in presets.get(pv) or ():
                s = str(mid or "").strip()
                if s and s not in seen:
                    seen.add(s)
                    model_completion_store.append([s])

    def _attach_model_completion(entry_widget):
        comp = Gtk.EntryCompletion()
        comp.set_model(model_completion_store)
        comp.set_text_column(0)
        comp.set_minimum_key_length(1)
        comp.set_inline_completion(False)
        comp.set_popup_completion(True)
        entry_widget.set_completion(comp)

    for _me in (gen_model_entry, esc_model_entry, orch_model_entry, room_model_entry, room_esc_model_entry):
        _attach_model_completion(_me)
    _rebuild_model_completions()

    use_orch_check = Gtk.CheckButton(label="Use Orchestrator (Expensive — Context Cleanup)")
    use_orch_check.set_active(bool(initial_decor.get("use_orchestrator", False)))

    agent_tools_check = Gtk.CheckButton(label="Allow Local File & Shell Tools (Agent Access)")
    agent_tools_check.set_active(bool(initial_decor.get("allow_agent_tools", False)))
    agent_tools_check.set_tooltip_text(
        "Allows Kami (repo read/edit/test) or CachyOS-tan (read-only system diagnostics) to run guarded local tools"
    )

    base_url_entry = Gtk.Entry()
    base_url_entry.set_text(cfg.get("openai_compat_base_url") or "http://127.0.0.1:11434/v1")
    base_url_entry.set_hexpand(True)

    thinking_combo = _compact_combo(Gtk.ComboBoxText())
    for _tk_id, _tk_lbl in (
        ("auto", "Auto (smart / cheap)"),
        ("none", "None (off / minimal)"),
        ("minimal", "Minimal"),
        ("low", "Low"),
        ("medium", "Medium (DeepSeek->Low)"),
        ("high", "High"),
        ("xhigh", "Max / XHigh"),
    ):
        thinking_combo.append(_tk_id, _tk_lbl)
    thinking_combo.set_active_id(str(cfg.get("companion_thinking_level") or "auto").lower())

    decision_router_check = Gtk.CheckButton(label="Decision 2 Auto-Router")
    decision_router_check.set_active(bool(cfg.get("companion_use_decision_router", False)))
    decision_router_check.set_tooltip_text(
        "Uses gemini-decision-2 (zero output tokens) to pick mode & thinking effort on compact state"
    )

    decision_mood_check = Gtk.CheckButton(label="Decision 2 Controls Mood & Sprite")
    decision_mood_check.set_active(bool(cfg.get("companion_decision_controls_mood", False)))
    decision_mood_check.set_tooltip_text(
        "When Decision 2 Auto-Router is enabled, also let gemini-decision-2 pick mood, sprite style, and puppet motion"
    )

    autostart_kami_check = Gtk.CheckButton(label="Autostart on Kami")
    autostart_kami_check.set_active(bool(cfg.get("companion_autostart_kami", False)))
    autostart_kami_check.set_tooltip_text(
        "Launch Figures on Kami (Orchestrator) by default instead of GIMP, ignoring background apps on startup"
    )

    follow_focus_check = Gtk.CheckButton(label="Follow Active Window Focus")
    follow_focus_check.set_active(bool(cfg.get("companion_autolink_follow_focus", True)))
    follow_focus_check.set_tooltip_text(
        "Automatically switch companion when you focus another open supported app window"
    )

    steps_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    max_steps_spin = Gtk.SpinButton.new_with_range(4, 120, 1)
    max_steps_spin.set_value(max(4, min(120, int(cfg.get("companion_max_tool_steps", 32) or 32))))
    auto_cont_spin = Gtk.SpinButton.new_with_range(0, 3, 1)
    auto_cont_spin.set_value(max(0, min(3, int(cfg.get("companion_auto_continue_turns", 1)))))
    steps_box.pack_start(max_steps_spin, False, False, 0)
    steps_box.pack_start(Gtk.Label(label="Auto-Cont:"), False, False, 0)
    steps_box.pack_start(auto_cont_spin, False, False, 0)

    thread_emb_check = Gtk.CheckButton(label="Thread Embeddings (gemini-embedding-2)")
    thread_emb_check.set_active(bool(cfg.get("companion_use_thread_embeddings", False)))
    thread_emb_check.set_tooltip_text("Cache semantic vectors for cross-thread search and recall")

    vision_opt_check = Gtk.CheckButton(label="Vision Optimizer (diff-crop & 640px skim)")
    vision_opt_check.set_active(bool(cfg.get("companion_vision_optimizer", True)))
    vision_opt_check.set_tooltip_text("Send compact 640px skims or tight changed-tile crops (uncheck for raw full-res screenshots)")

    sgrid.attach(Gtk.Label(label="Provider:", xalign=1.0), 0, 10, 1, 1)
    sgrid.attach(provider_row, 1, 10, 1, 1)
    sgrid.attach(orch_box, 2, 10, 1, 1)
    sgrid.attach(Gtk.Label(label="Custom Base URL:", xalign=1.0), 0, 11, 1, 1)
    sgrid.attach(base_url_entry, 1, 11, 1, 1)
    sgrid.attach(use_orch_check, 2, 11, 1, 1)
    sgrid.attach(Gtk.Label(label="Room Model Override:", xalign=1.0), 0, 12, 1, 1)
    sgrid.attach(room_model_entry, 1, 12, 1, 1)
    sgrid.attach(room_esc_model_entry, 2, 12, 1, 1)
    sgrid.attach(Gtk.Label(label="Thinking:", xalign=1.0), 0, 13, 1, 1)
    sgrid.attach(thinking_combo, 1, 13, 1, 1)
    sgrid.attach(decision_router_check, 2, 13, 1, 1)
    sgrid.attach(decision_mood_check, 1, 14, 1, 1)
    sgrid.attach(autostart_kami_check, 2, 14, 1, 1)
    sgrid.attach(follow_focus_check, 1, 15, 1, 1)
    sgrid.attach(agent_tools_check, 2, 15, 1, 1)
    sgrid.attach(Gtk.Label(label="Max Tool Steps:", xalign=1.0), 0, 16, 1, 1)
    sgrid.attach(steps_box, 1, 16, 1, 1)
    sgrid.attach(thread_emb_check, 2, 16, 1, 1)
    sgrid.attach(vision_opt_check, 1, 17, 2, 1)

    state["active_key_provider"] = init_prov

    def _on_provider_combo_changed(_combo):
        prev_pv = state.get("active_key_provider") or "gemini"
        cfg.setdefault("api_keys", {})
        cfg["api_keys"][prev_pv] = api_key_entry.get_text().strip()
        new_pv = provider_combo.get_active_id() or "gemini"
        state["active_key_provider"] = new_pv
        api_key_entry.set_text((cfg.get("api_keys") or {}).get(new_pv) or "")
        _refresh_key_lbl(new_pv)
        _rebuild_model_completions()

    provider_combo.connect("changed", _on_provider_combo_changed)

    def _on_fetch_models(_btn):
        cur_cfg = dict(_sync_cfg_from_ui())
        pv = provider_combo.get_active_id() or "gemini"
        key = get_api_key(cur_cfg, pv)
        base_url = cur_cfg.get("openai_compat_base_url") or "http://127.0.0.1:11434/v1"
        fetch_models_btn.set_sensitive(False)
        msg = f"Fetching models for {pv}..."
        status_lbl.set_text(msg)
        settings_status_lbl.set_text(msg)

        def _worker():
            try:
                models = list_models(pv, key, timeout=20, base_url=base_url)
                err = None
            except Exception as exc:
                models = []
                err = str(exc)

            def _finish():
                fetch_models_btn.set_sensitive(True)
                if err:
                    m = f"Model fetch ({pv}) failed: {err}"
                    status_lbl.set_text(m)
                    settings_status_lbl.set_text(m)
                    return False
                presets = dict(cfg.get("model_presets") or {})
                existing = list(presets.get(pv) or [])
                merged = list(dict.fromkeys(list(models) + existing))
                presets[pv] = merged
                cfg["model_presets"] = presets
                save_config(cfg)
                _rebuild_model_completions()
                sample = ", ".join(models[:4]) + ("..." if len(models) > 4 else "")
                m = f"Fetched {len(models)} models for {pv} ({sample}) — autocomplete updated."
                status_lbl.set_text(m)
                settings_status_lbl.set_text(m)
                return False

            GLib.idle_add(_finish)

        threading.Thread(target=_worker, daemon=True).start()

    fetch_models_btn.connect("clicked", _on_fetch_models)

    # Organize Settings into 3 crisp buckets: Global Core | Active Companion | Extensions & Bridges
    global_grid = Gtk.Grid(column_spacing=10, row_spacing=6)
    global_grid.set_border_width(8)
    comp_grid = Gtk.Grid(column_spacing=10, row_spacing=6)
    comp_grid.set_border_width(8)

    # Global Core theme selector + Active Companion Milestone 2 controls
    theme_combo = _compact_combo(Gtk.ComboBoxText())
    for _th_id, _th_lbl in list_themes().items():
        theme_combo.append(_th_id, _th_lbl)
    theme_combo.set_active_id(state["figures_theme"])
    theme_combo.connect(
        "changed",
        lambda c: (
            None if state.get("syncing_ui") else (
                _apply_theme(c.get_active_id() or "default", persist=True),
                status_lbl.set_text(f"Theme -> {c.get_active_id() or 'default'}"),
            )
        ),
    )

    tone_lean_combo = _compact_combo(Gtk.ComboBoxText())
    for _tl_id, _tl_lbl in (
        ("lean_casual", "Lean Casual"),
        ("balanced", "Balanced"),
        ("lean_guide", "Lean Guide"),
    ):
        tone_lean_combo.append(_tl_id, _tl_lbl)
    tone_lean_combo.set_active_id(str(initial_decor.get("auto_tone_lean") or "balanced"))
    tone_lean_combo.set_tooltip_text("Bias Auto mode toward casual banter or guiding answers for this companion")

    proactive_check = Gtk.CheckButton(label="Proactive Check-Ins")
    proactive_check.set_active(bool(initial_decor.get("proactive_enabled", False)))
    proactive_check.set_tooltip_text("Allow this companion to start a conversation when idle (pauses on Hold, typing, or fullscreen)")

    narrator_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    narrator_spin = Gtk.SpinButton.new_with_range(0, 300, 15)
    narrator_spin.set_value(int(initial_decor.get("narrator_interval_s", 0) or 0))
    narrator_box.pack_start(Gtk.Label(label="Narrator (s):"), False, False, 0)
    narrator_box.pack_start(narrator_spin, False, False, 0)

    ipa_check = Gtk.CheckButton(label="IPA Phoneme Layer")
    ipa_check.set_active(bool(initial_decor.get("voice_ipa_enabled", False)))
    ipa_check.set_tooltip_text("Run speech text through the composable rule-based IPA/phoneme front-end layer")

    fresh_maturity_check = Gtk.CheckButton(label="Fresh Maturity Mode")
    fresh_maturity_check.set_active(bool(initial_decor.get("fresh_maturity_mode", False)))
    fresh_maturity_check.set_tooltip_text("Start from a minimal neutral persona to test emergent self-notes growth")

    xeyes_gaze_check = Gtk.CheckButton(label="xeyes Global Gaze")
    xeyes_gaze_check.set_active(bool(initial_decor.get("xeyes_gaze_enabled", False)))
    xeyes_gaze_check.set_tooltip_text("Opt-in cursor tracking so eyes/head gently follow the global pointer (X11/xdotool; no-op on pure Wayland)")

    xeyes_ctx_check = Gtk.CheckButton(label="Pointer Context Cue")
    xeyes_ctx_check.set_active(bool(initial_decor.get("xeyes_context_digest", False)))
    xeyes_ctx_check.set_tooltip_text("Include a compact 1-line cursor zone / click pace cue in Live App State to save screenshot tokens")

    music_genre_combo = _compact_combo(Gtk.ComboBoxText())
    for _mg_id, _mg_lbl in MUSIC_GENRE_LABELS.items():
        music_genre_combo.append(_mg_id, _mg_lbl)
    music_genre_combo.set_active_id(str(initial_decor.get("music_genre") or "auto"))
    music_genre_combo.set_tooltip_text("Genre used by the Music Snippets voice mode (user files in rooms/<id>/sounds/snippets/<genre>/ take priority)")

    build_dandy_btn = Gtk.Button(label="Build Dandy WAV Bank")
    build_dandy_btn.set_tooltip_text("Generate/cache offline filler-word WAV clips for this companion under rooms/<id>/sounds/dandy_bank/")
    fx_motion_opts_btn = Gtk.Button(label="FX & Motion...")
    fx_motion_opts_btn.set_tooltip_text("Open modular settings for the active Sprite FX shader and Motion Engine")
    bridge_setup_btn = Gtk.Button(label="Bridge Setup...")
    bridge_setup_btn.set_tooltip_text("Inspect, auto-install, or get step-by-step setup guidance for this companion's app bridge")

    def _detach(widget):
        par = widget.get_parent()
        if par is not None:
            par.remove(widget)
        return widget

    def _make_section(title, inner):
        frame = Gtk.Frame(label=title)
        frame.set_border_width(2)
        if hasattr(inner, "set_border_width"):
            inner.set_border_width(8)
        frame.add(inner)
        return frame

    # Detach voice-only widgets that now live inside Sound Settings (kept alive for decor sync)
    for _detached_w in (bank_combo, stride_box, ipa_check, music_genre_combo, build_dandy_btn):
        _detach(_detached_w)

    g_models_grid = Gtk.Grid(column_spacing=10, row_spacing=6)
    g_beh_grid = Gtk.Grid(column_spacing=10, row_spacing=6)
    for _row_widgets, _target_grid, _ridx in (
        ([(Gtk.Label(label="Provider:", xalign=1.0), 0, 1), (provider_row, 1, 1), (orch_box, 2, 1)], g_models_grid, 0),
        ([(api_key_lbl, 0, 1), (api_key_entry, 1, 1), (key_src_lbl, 2, 1)], g_models_grid, 1),
        ([(Gtk.Label(label="General Model:", xalign=1.0), 0, 1), (gen_model_entry, 1, 2)], g_models_grid, 2),
        ([(Gtk.Label(label="Escalate / Vision Model:", xalign=1.0), 0, 1), (esc_model_entry, 1, 2)], g_models_grid, 3),
        ([(Gtk.Label(label="Custom Base URL:", xalign=1.0), 0, 1), (base_url_entry, 1, 2)], g_models_grid, 4),
        ([(Gtk.Label(label="Max Tool Steps:", xalign=1.0), 0, 1), (steps_box, 1, 1), (save_cfg_btn, 2, 1)], g_models_grid, 5),
        ([(Gtk.Label(label="Thinking:", xalign=1.0), 0, 1), (thinking_combo, 1, 1), (decision_router_check, 2, 1)], g_beh_grid, 0),
        ([(decision_mood_check, 1, 1), (autostart_kami_check, 2, 1)], g_beh_grid, 1),
        ([(follow_focus_check, 1, 1), (thread_emb_check, 2, 1)], g_beh_grid, 2),
        ([(Gtk.Label(label="Theme:", xalign=1.0), 0, 1), (theme_combo, 1, 2)], g_beh_grid, 3),
        ([(vision_opt_check, 1, 2)], g_beh_grid, 4),
    ):
        for _w, _col, _span in _row_widgets:
            _detach(_w)
            _target_grid.attach(_w, _col, _ridx, _span, 1)

    settings_nb = Gtk.Notebook()

    tab_global = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    tab_global.set_border_width(10)
    if state.get("safe_mode"):
        _sm_lbl = Gtk.Label(
            label="SAFE MODE ACTIVE — all extensions paused until relaunched without --safe-mode.",
            xalign=0.0,
        )
        tab_global.pack_start(_sm_lbl, False, False, 0)
    tab_global.pack_start(_make_section("Provider & Models", g_models_grid), False, False, 0)
    tab_global.pack_start(_make_section("Routing, Behavior & Theme", g_beh_grid), False, False, 0)

    # Storage Room & opt-in full-access section (auto-discovers mounted drives; zero hardcoded paths)
    storage_grid = Gtk.Grid(column_spacing=10, row_spacing=6)
    storage_dir_entry = Gtk.Entry()
    storage_dir_entry.set_placeholder_text(str(Path.home() / "Downloads" / "Figures_Storage"))
    storage_dir_entry.set_text(str(cfg.get("companion_storage_room_dir") or ""))
    storage_dir_entry.set_hexpand(True)
    storage_drive_combo = _compact_combo(Gtk.ComboBoxText())
    storage_drive_combo.append("", "Pick mounted drive...")
    try:
        for _drv in discover_mounted_drives():
            _tag = f"{_drv['mount']} ({_drv['total_gb']:.0f} GB · {_drv['avail_gb']:.0f} GB free)"
            if not _drv["writable"]:
                _tag += " [ro]"
            storage_drive_combo.append(_drv["suggested_storage_dir"], _tag)
    except Exception:
        pass
    storage_drive_combo.set_active(0)

    def _on_storage_drive_picked(cmb):
        picked = cmb.get_active_id() or ""
        if picked:
            storage_dir_entry.set_text(picked)

    storage_drive_combo.connect("changed", _on_storage_drive_picked)
    storage_browse_btn = Gtk.Button(label="Browse...")

    def _on_storage_browse(_b):
        fc = Gtk.FileChooserDialog(
            title="Select Companion Storage Room Folder",
            parent=settings_win,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Select", Gtk.ResponseType.OK)
        if fc.run() == Gtk.ResponseType.OK and fc.get_filename():
            storage_dir_entry.set_text(fc.get_filename())
        fc.destroy()

    storage_browse_btn.connect("clicked", _on_storage_browse)
    storage_open_btn = Gtk.Button(label="Open Storage")

    def _on_storage_open(_b):
        cur_p = ensure_storage_room(config={"companion_storage_room_dir": storage_dir_entry.get_text().strip()})["root"]
        try:
            subprocess.Popen(["xdg-open", str(cur_p)])
        except Exception as exc:
            settings_status_lbl.set_text(f"Could not open storage dir: {exc}")

    storage_open_btn.connect("clicked", _on_storage_open)
    full_access_check = Gtk.CheckButton(label="Full Filesystem Access Mode (opt-in; secrets/keys still blocked)")
    full_access_check.set_active(bool(cfg.get("companion_full_access_mode", False)))
    full_access_check.set_tooltip_text(
        "Allows tool-enabled companions to inspect/save outside the Figures repo & Storage Room. "
        "Always blocks ~/.ssh, ~/.gnupg, ~/.aws, ~/.netrc, config.json, /etc/shadow, and Firefox logins/cookies."
    )
    storage_grid.attach(Gtk.Label(label="Storage Room Dir:", xalign=1.0), 0, 0, 1, 1)
    storage_grid.attach(storage_dir_entry, 1, 0, 1, 1)
    storage_grid.attach(storage_browse_btn, 2, 0, 1, 1)
    storage_grid.attach(Gtk.Label(label="Mounted Drives:", xalign=1.0), 0, 1, 1, 1)
    storage_grid.attach(storage_drive_combo, 1, 1, 1, 1)
    storage_grid.attach(storage_open_btn, 2, 1, 1, 1)
    storage_grid.attach(full_access_check, 1, 2, 2, 1)
    tab_global.pack_start(_make_section("Storage Room & File Access", storage_grid), False, False, 0)
    settings_nb.append_page(tab_global, Gtk.Label(label="Global Core"))

    # Reusable widgets for Active Companion sub-tabs
    room_path_lbl = Gtk.Label(
        label=f"Room: {initial_room['room_dir']}/",
        xalign=0.0,
    )
    room_path_lbl.set_ellipsize(2)
    room_path_lbl.set_hexpand(True)
    open_room_btn = Gtk.Button(label="Open Room Folder")
    save_mem_btn = Gtk.Button(label="Save Memory")
    test_voice_btn = Gtk.Button(label="Test Voice")
    practice_btn = Gtk.Button(label="Practice & Roadmap...")
    decor_btn = Gtk.Button(label="Decor & Mini-Agents...")
    copy_room_assets_btn = Gtk.Button(label="Copy Sprites to Room")
    copy_room_assets_btn.set_tooltip_text(
        "Copy the active sprite pack into rooms/<app_id>/assets/ and switch to 'Room Assets (Custom)' for isolated editing"
    )
    export_soul_btn = Gtk.Button(label="Export Soul...")
    export_soul_btn.set_tooltip_text("Export portable memories, emergent self-notes, decor, and mini-app (zero sprites)")
    import_soul_btn = Gtk.Button(label="Import Soul...")
    import_soul_btn.set_tooltip_text("Import a .soul.zip bundle into this companion's room")

    mem_nb = Gtk.Notebook()

    room_mem_scroll = Gtk.ScrolledWindow()
    room_mem_scroll.set_min_content_height(150)
    room_mem_view = Gtk.TextView()
    room_mem_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    room_mem_buf = room_mem_view.get_buffer()
    room_mem_buf.set_text(load_room_memory(profile["app_id"]))
    room_mem_scroll.add(room_mem_view)
    mem_nb.append_page(room_mem_scroll, Gtk.Label(label="Room Memory"))

    shared_mem_scroll = Gtk.ScrolledWindow()
    shared_mem_scroll.set_min_content_height(150)
    shared_mem_view = Gtk.TextView()
    shared_mem_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    shared_mem_buf = shared_mem_view.get_buffer()
    shared_mem_buf.set_text(load_shared_memory())
    shared_mem_scroll.add(shared_mem_view)
    mem_nb.append_page(shared_mem_scroll, Gtk.Label(label="Shared Hallway"))

    emg_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    emg_scroll = Gtk.ScrolledWindow()
    emg_scroll.set_min_content_height(130)
    emg_view = Gtk.TextView()
    emg_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    emg_buf = emg_view.get_buffer()
    emg_buf.set_text(load_emergent_persona(profile["app_id"]))
    emg_scroll.add(emg_view)
    emg_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    save_emg_btn = Gtk.Button(label="Save Self-Notes")
    reset_emg_btn = Gtk.Button(label="Reset Self-Notes")
    emg_btns.pack_end(save_emg_btn, False, False, 0)
    emg_btns.pack_end(reset_emg_btn, False, False, 0)
    emg_box.pack_start(emg_scroll, True, True, 0)
    emg_box.pack_start(emg_btns, False, False, 0)
    mem_nb.append_page(emg_box, Gtk.Label(label="Emergent Self-Notes"))

    hist_scroll = Gtk.ScrolledWindow()
    hist_scroll.set_min_content_height(180)
    hist_view = Gtk.TextView()
    hist_view.set_editable(False)
    hist_view.set_cursor_visible(False)
    hist_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    hist_buf = hist_view.get_buffer()
    hist_buf.set_text("(no synced actions yet)")
    hist_scroll.add(hist_view)

    # Sub-tab 1: Look & Voice
    lv_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    lv_box.set_border_width(8)
    look_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
    for _w, _col, _r, _span in (
        (Gtk.Label(label="Sprite Style:", xalign=1.0), 0, 0, 1),
        (style_combo, 1, 0, 1),
        (roam_check, 2, 0, 1),
        (Gtk.Label(label="Bubble Font:", xalign=1.0), 0, 1, 1),
        (font_combo, 1, 1, 1),
        (fx_box, 2, 1, 1),
    ):
        _detach(_w)
        look_grid.attach(_w, _col, _r, _span, 1)
    look_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    for _b in (fx_motion_opts_btn, decor_btn, copy_room_assets_btn):
        _detach(_b)
        look_btns.pack_start(_b, False, False, 0)
    look_sec_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    look_sec_box.pack_start(look_grid, False, False, 0)
    look_sec_box.pack_start(look_btns, False, False, 0)
    lv_box.pack_start(_make_section("Appearance & Stage", look_sec_box), False, False, 0)

    voice_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    _detach(voice_mode_combo)
    voice_mode_combo.set_hexpand(True)
    for _w, _exp in (
        (Gtk.Label(label="Voice Mode:", xalign=1.0), False),
        (voice_mode_combo, True),
        (_detach(voice_opts_btn), False),
        (_detach(test_voice_btn), False),
    ):
        voice_row.pack_start(_w, _exp, _exp, 0)
    lv_box.pack_start(_make_section("Voice (Open Sound Settings for per-engine options, IPA & Dandy/Music)", voice_row), False, False, 0)

    room_sec_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    room_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    room_top.pack_start(room_path_lbl, True, True, 0)
    room_top.pack_start(open_room_btn, False, False, 0)
    room_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    for _b in (bridge_setup_btn, practice_btn):
        _detach(_b)
        room_btns.pack_start(_b, False, False, 0)
    extra_paths_combo = _shrinkable_combo(Gtk.ComboBoxText())
    extra_paths_combo.set_hexpand(True)
    extra_paths_combo.set_tooltip_text("Extra folders or single files granted to this companion (across any drive; secrets stay blocked)")
    add_extra_dir_btn = Gtk.Button(label="+ Folder...")
    add_extra_file_btn = Gtk.Button(label="+ File...")
    rm_extra_path_btn = Gtk.Button(label="Remove")
    extra_paths_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    extra_paths_row.pack_start(Gtk.Label(label="Extra Access:", xalign=1.0), False, False, 0)
    extra_paths_row.pack_start(extra_paths_combo, True, True, 0)
    extra_paths_row.pack_start(add_extra_dir_btn, False, False, 0)
    extra_paths_row.pack_start(add_extra_file_btn, False, False, 0)
    extra_paths_row.pack_start(rm_extra_path_btn, False, False, 0)
    room_sec_box.pack_start(room_top, False, False, 0)
    room_sec_box.pack_start(room_btns, False, False, 0)
    room_sec_box.pack_start(extra_paths_row, False, False, 0)
    lv_box.pack_start(_make_section("Room, Bridge & Practice", room_sec_box), False, False, 0)

    # Sub-tab 2: Brain & Behavior
    bb_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    bb_box.set_border_width(8)
    brain_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
    for _w, _col, _r, _span in (
        (Gtk.Label(label="Room Model Override:", xalign=1.0), 0, 0, 1),
        (room_model_entry, 1, 0, 1),
        (room_esc_model_entry, 2, 0, 1),
        (use_orch_check, 1, 1, 1),
        (agent_tools_check, 2, 1, 1),
        (paid_only_check, 1, 2, 2),
    ):
        _detach(_w)
        brain_grid.attach(_w, _col, _r, _span, 1)
    bb_box.pack_start(_make_section("Models & Autonomy", brain_grid), False, False, 0)

    react_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
    for _w, _col, _r, _span in (
        (Gtk.Label(label="Auto-Tone Lean:", xalign=1.0), 0, 0, 1),
        (tone_lean_combo, 1, 0, 1),
        (fresh_maturity_check, 2, 0, 1),
        (auto_react_check, 1, 1, 1),
        (walkout_check, 2, 1, 1),
        (test_walkout_btn, 1, 2, 1),
    ):
        _detach(_w)
        react_grid.attach(_w, _col, _r, _span, 1)
    bb_box.pack_start(_make_section("Personality & Reactions", react_grid), False, False, 0)

    micro_rx_check = Gtk.CheckButton(label="Micro-Reactions (0-LLM)")
    micro_rx_check.set_active(bool(initial_decor.get("micro_reactions_enabled", True)))
    micro_rx_check.set_tooltip_text("Subtle poses, particles & quiet 0.25s audio blips on live bridge tells (0 API cost)")
    random_checks_check = Gtk.CheckButton(label="Random Checks (Boundary)")
    random_checks_check.set_active(bool(initial_decor.get("random_checks_enabled", True)))
    random_checks_check.set_tooltip_text("Jittered transition-boundary checks logging silent notes (+ rare opener when Proactive is ON)")
    circadian_check = Gtk.CheckButton(label="Late-Night Arc")
    circadian_check.set_active(bool(initial_decor.get("circadian_arc_enabled", True)))
    circadian_check.set_tooltip_text("Gentle sleepy posture & calmer voice pacing between 00:00 and 05:00")
    two_beat_check = Gtk.CheckButton(label="Two-Beat Bubbles")
    two_beat_check.set_active(bool(initial_decor.get("two_beat_bubbles_enabled", True)))
    two_beat_check.set_tooltip_text("Split short casual replies into two conversational bubble beats")

    gemma_reporter_check = Gtk.CheckButton(label="Gemma 4 Passive Reporter")
    gemma_reporter_check.set_active(bool(initial_decor.get("gemma_passive_reporter", False)))
    gemma_reporter_check.set_tooltip_text(
        "Use free Gemma 4 for quiet 1-line background status notes (auto-skipped on require_paid_model rooms like CachyOS-tan)"
    )
    auto_title_check = Gtk.CheckButton(label="Auto-Title Threads")
    auto_title_check.set_active(bool(initial_decor.get("auto_title_threads", True)))
    auto_title_check.set_tooltip_text("Automatically name new generic threads from the first user message (never renames Main Chat)")
    ambient_banter_check = Gtk.CheckButton(label="Ambient Hallway Banter")
    ambient_banter_check.set_active(bool(initial_decor.get("ambient_hallway_banter", False)))
    ambient_banter_check.set_tooltip_text("Rare (~15-30m idle) playful 2-line hallway banter with a sibling companion (opt-in)")
    edge_peek_check = Gtk.CheckButton(label="Edge-Peek on Hold / BRB")
    edge_peek_check.set_active(bool(initial_decor.get("edge_peek_on_hold", True)))
    edge_peek_check.set_tooltip_text("Tuck mascot halfway off the screen edge during Hold / BRB; click or unhold to pop back")
    refresh_phrases_btn = Gtk.Button(label="Refresh Offline Phrases")
    refresh_phrases_btn.set_tooltip_text("Ask the active companion to write fresh offline lines into rooms/<id>/phrases.json")

    sensor_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
    for _w, _col, _r, _span in (
        (proactive_check, 0, 0, 1),
        (narrator_box, 1, 0, 1),
        (xeyes_gaze_check, 0, 1, 1),
        (xeyes_ctx_check, 1, 1, 1),
        (micro_rx_check, 0, 2, 1),
        (random_checks_check, 1, 2, 1),
        (circadian_check, 0, 3, 1),
        (two_beat_check, 1, 3, 1),
        (gemma_reporter_check, 0, 4, 1),
        (auto_title_check, 1, 4, 1),
        (ambient_banter_check, 0, 5, 1),
        (edge_peek_check, 1, 5, 1),
        (refresh_phrases_btn, 0, 6, 2),
    ):
        _detach(_w)
        sensor_grid.attach(_w, _col, _r, _span, 1)
    bb_box.pack_start(_make_section("Proactive & Sensors", sensor_grid), False, False, 0)

    # Sub-tab 3: Memory & Soul
    soul_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    soul_page.set_border_width(8)
    soul_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    for _b in (save_mem_btn, export_soul_btn, import_soul_btn, compact_hist_btn, clear_hist_btn):
        _detach(_b)
        soul_bar.pack_start(_b, False, False, 0)
    soul_page.pack_start(soul_bar, False, False, 0)
    soul_page.pack_start(mem_nb, True, True, 0)

    # Sub-tab 4: Action History
    hist_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    hist_page.set_border_width(8)
    hist_page.pack_start(
        Gtk.Label(label="Action History (recent state diffs & visual milestones):", xalign=0.0),
        False,
        False,
        0,
    )
    hist_page.pack_start(hist_scroll, True, True, 0)

    comp_sub_nb = Gtk.Notebook()
    comp_sub_nb.append_page(lv_box, Gtk.Label(label="Look & Voice"))
    comp_sub_nb.append_page(bb_box, Gtk.Label(label="Brain & Behavior"))
    comp_sub_nb.append_page(soul_page, Gtk.Label(label="Memory & Soul"))
    comp_sub_nb.append_page(hist_page, Gtk.Label(label="Action History"))

    tab_companion = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    tab_companion.set_border_width(6)
    tab_companion.pack_start(comp_sub_nb, True, True, 0)
    settings_nb.append_page(tab_companion, Gtk.Label(label="Active Companion"))

    tab_ext = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    tab_ext.set_border_width(10)
    ext_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    ext_hdr.pack_start(
        Gtk.Label(
            label=f"Installed extensions (Core API v{CORE_API_VERSION}; quarantined on version mismatch):",
            xalign=0.0,
        ),
        True,
        True,
        0,
    )
    ext_refresh_btn = Gtk.Button(label="Refresh")
    ext_bridges_btn = Gtk.Button(label="Bridge Setup...")
    ext_studio_btn = Gtk.Button(label="Companion Studio...")
    ext_forge_btn = Gtk.Button(label="Forge & Packs...")
    ext_hdr.pack_start(ext_refresh_btn, False, False, 0)
    ext_hdr.pack_start(ext_bridges_btn, False, False, 0)
    ext_hdr.pack_start(ext_studio_btn, False, False, 0)
    ext_hdr.pack_start(ext_forge_btn, False, False, 0)
    tab_ext.pack_start(ext_hdr, False, False, 0)
    auto_watch_bridge_check = Gtk.CheckButton(label="Auto-watch active companion bridge")
    auto_watch_bridge_check.set_active(bool(cfg.get("companion_auto_watch_active_bridge", False)))
    auto_watch_bridge_check.set_tooltip_text(
        "Automatically start the active companion's bridge watcher when switching (never starts if Bridge Access is Off)."
    )
    tab_ext.pack_start(auto_watch_bridge_check, False, False, 0)
    core_upd_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    core_upd_lbl = Gtk.Label(label="Core Updates (kami-local guard): click Check Updates.", xalign=0.0)
    core_upd_lbl.set_ellipsize(Pango.EllipsizeMode.END)
    core_upd_check_btn = Gtk.Button(label="Check Updates")
    core_upd_snap_btn = Gtk.Button(label="Snapshot kami-local")
    core_upd_apply_btn = Gtk.Button(label="Safe Apply")
    core_upd_row.pack_start(core_upd_lbl, True, True, 0)
    core_upd_row.pack_start(core_upd_check_btn, False, False, 0)
    core_upd_row.pack_start(core_upd_snap_btn, False, False, 0)
    core_upd_row.pack_start(core_upd_apply_btn, False, False, 0)
    tab_ext.pack_start(core_upd_row, False, False, 0)

    def _on_core_upd_check(_b=None):
        core_upd_check_btn.set_sensitive(False)
        core_upd_lbl.set_text("Checking upstream core updates...")

        def _worker():
            res = inspect_core_update_status(fetch=True)

            def _done():
                core_upd_check_btn.set_sensitive(True)
                core_upd_lbl.set_text(res.get("summary") or str(res.get("recommendation")))
                ov = res.get("overlapping_files") or []
                if ov:
                    core_upd_lbl.set_tooltip_text("Overlapping files:\n" + "\n".join(ov))
                else:
                    core_upd_lbl.set_tooltip_text(res.get("summary") or "")
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_core_upd_snap(_b=None):
        res = create_core_rollback_snapshot(label="manual")
        core_upd_lbl.set_text(res.get("summary") or "Snapshot failed.")
        settings_status_lbl.set_text(res.get("summary") or "Snapshot failed.")

    def _on_core_upd_apply(_b=None):
        core_upd_apply_btn.set_sensitive(False)
        core_upd_lbl.set_text("Checking overlap & applying safe update...")

        def _worker():
            res = apply_safe_core_update()

            def _done():
                core_upd_apply_btn.set_sensitive(True)
                core_upd_lbl.set_text(res.get("summary") or "Safe apply stopped.")
                settings_status_lbl.set_text(res.get("summary") or "Safe apply stopped.")
                if res.get("ok"):
                    _refresh_extensions_list()
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    core_upd_check_btn.connect("clicked", _on_core_upd_check)
    core_upd_snap_btn.connect("clicked", _on_core_upd_snap)
    core_upd_apply_btn.connect("clicked", _on_core_upd_apply)
    ext_list = Gtk.ListBox()
    ext_scroll = Gtk.ScrolledWindow()
    ext_scroll.set_vexpand(False)
    ext_scroll.set_min_content_height(90)
    ext_scroll.add(ext_list)
    tab_ext.pack_start(ext_scroll, False, True, 0)
    ext_bridges_lbl = Gtk.Label(label="App Bridges (status, access level & live watchers):", xalign=0.0)
    tab_ext.pack_start(ext_bridges_lbl, False, False, 0)
    bridges_list = Gtk.ListBox()
    bridges_scroll = Gtk.ScrolledWindow()
    bridges_scroll.set_vexpand(True)
    bridges_scroll.set_min_content_height(220)
    bridges_scroll.add(bridges_list)
    tab_ext.pack_start(bridges_scroll, True, True, 0)
    settings_nb.append_page(tab_ext, Gtk.Label(label="Extensions & Bridges"))

    def _bridge_watcher_running(bkey):
        proc = (state.get("bridge_watchers") or {}).get(bkey)
        return proc is not None and proc.poll() is None

    def _stop_bridge_watcher(bkey):
        watchers = state.setdefault("bridge_watchers", {})
        proc = watchers.pop(bkey, None)
        if state.get("auto_bridge_watcher_key") == bkey:
            state["auto_bridge_watcher_key"] = ""
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=1.5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
            except Exception:
                pass
            return True
        return False

    def _start_bridge_watcher(bkey, target_app, auto=False):
        if not bkey:
            return False, "Unknown bridge key."
        if get_bridge_access_level(target_app) == "off":
            return False, f"Bridge access for {target_app} is Off."
        if _bridge_watcher_running(bkey):
            return True, f"Watcher already running for {bkey}."
        cmd = resolve_bridge_script_cmd(target_app, once=False, port=ipc_server.bound_port)
        if not cmd:
            return False, f"No watcher script available for {target_app}."
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            state.setdefault("bridge_watchers", {})[bkey] = proc
            if auto:
                state["auto_bridge_watcher_key"] = bkey
            return True, f"Started live watcher (PID {proc.pid}) -> 127.0.0.1:{ipc_server.bound_port}."
        except OSError as exc:
            return False, f"Could not start watcher: {exc}"

    def _auto_sync_bridge_watcher(new_app_id):
        if not auto_watch_bridge_check.get_active():
            return
        info = inspect_bridge_setup(new_app_id)
        new_bkey = str(info.get("bridge_key") or "")
        prev_auto = str(state.get("auto_bridge_watcher_key") or "")
        if prev_auto and prev_auto != new_bkey:
            _stop_bridge_watcher(prev_auto)
        if (
            info.get("can_watch")
            and new_bkey
            and info.get("access_level") != "off"
            and not _bridge_watcher_running(new_bkey)
        ):
            _start_bridge_watcher(new_bkey, new_app_id, auto=True)

    def _refresh_extensions_list(_btn=None):
        for ch in list(ext_list.get_children()):
            ext_list.remove(ch)
        exts = discover_extensions(
            safe_mode=bool(state.get("safe_mode")),
            force_enabled_ids=cfg.get("force_enabled_extensions") or [],
        )
        if not exts:
            empty_row = Gtk.ListBoxRow()
            empty_row.add(
                Gtk.Label(
                    label="No external extensions installed yet. Create or install extensions under ~/.config/figures/extensions/ (or legacy ~/.config/ai_gimp_addons/extensions/).",
                    xalign=0.0,
                )
            )
            ext_list.add(empty_row)
            ext_list.show_all()
        else:
            for ex in exts:
                row = Gtk.ListBoxRow()
                hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                perms_txt = ",".join(ex.get("permissions") or ()) or "none"
                lbl = Gtk.Label(
                    label=f"{ex['name']} ({ex['id']}) · slot={ex['slot']} · perms=[{perms_txt}] · status={ex['status']}",
                    xalign=0.0,
                )
                lbl.set_hexpand(True)
                lbl.set_tooltip_text(ex.get("reason") or ex.get("description") or "")
                hb.pack_start(lbl, True, True, 0)
                if ex["status"] == "quarantined":
                    app_b = Gtk.Button(label="Check & Approve")
                    frc_b = Gtk.Button(label="Force Apply")

                    def _do_approve(_b, eid=ex["id"]):
                        res = approve_extension_for_core(eid)
                        settings_status_lbl.set_text(res.get("summary") or str(res))
                        _refresh_extensions_list()

                    def _do_force(_b, eid=ex["id"]):
                        cur_f = list(cfg.get("force_enabled_extensions") or [])
                        if eid not in cur_f:
                            cur_f.append(eid)
                        cfg["force_enabled_extensions"] = cur_f
                        try:
                            save_config(cfg)
                        except Exception:
                            pass
                        settings_status_lbl.set_text(f"Force-enabled '{eid}' for this core version.")
                        _refresh_extensions_list()

                    app_b.connect("clicked", _do_approve)
                    frc_b.connect("clicked", _do_force)
                    hb.pack_start(app_b, False, False, 0)
                    hb.pack_start(frc_b, False, False, 0)
                row.add(hb)
                ext_list.add(row)
            ext_list.show_all()

        for ch in list(bridges_list.get_children()):
            bridges_list.remove(ch)
        for binfo in list_all_bridge_setups(app_states=state.get("app_states")):
            aid = binfo["app_id"]
            bkey = str(binfo.get("bridge_key") or "")
            watching = bool(bkey and _bridge_watcher_running(bkey))
            acc_lvl = str(binfo.get("access_level") or "read_only")
            brow = Gtk.ListBoxRow()
            bhb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            bhb.set_margin_top(2)
            bhb.set_margin_bottom(2)
            tag_parts = [f"[{binfo['status']}]", binfo["title"], f"· [{acc_lvl}]"]
            if watching:
                tag_parts.append("· [watching]")
            blbl = Gtk.Label(label=" ".join(tag_parts), xalign=0.0)
            blbl.set_tooltip_text(binfo.get("diagnostic") or binfo.get("summary") or "")
            bhb.pack_start(blbl, True, True, 0)
            b_btn = Gtk.Button(label="Setup...")
            b_btn.connect("clicked", lambda _b, a=aid: _open_bridge_setup_dialog(a))
            bhb.pack_end(b_btn, False, False, 0)
            if binfo.get("can_watch"):
                w_btn = Gtk.Button(label="Stop" if watching else "Watch")
                w_btn.set_sensitive(watching or acc_lvl != "off")

                def _toggle_row_watch(_b, bk=bkey, a=aid, t=binfo["title"]):
                    if _bridge_watcher_running(bk):
                        _stop_bridge_watcher(bk)
                        settings_status_lbl.set_text(f"Stopped watcher for {t}.")
                    else:
                        _ok, msg = _start_bridge_watcher(bk, a, auto=False)
                        settings_status_lbl.set_text(msg)
                    _refresh_extensions_list()

                w_btn.connect("clicked", _toggle_row_watch)
                bhb.pack_end(w_btn, False, False, 0)

                s_btn = Gtk.Button(label="Sync")
                s_btn.set_sensitive(acc_lvl != "off")

                def _sync_row(_b, a=aid, t=binfo["title"], btn_ref=s_btn):
                    btn_ref.set_sensitive(False)
                    settings_status_lbl.set_text(f"Syncing {t}...")

                    def _worker():
                        ok, msg = run_bridge_sync_once(a, port=ipc_server.bound_port)

                        def _done():
                            btn_ref.set_sensitive(True)
                            settings_status_lbl.set_text(("OK: " if ok else "") + msg)
                            _refresh_extensions_list()
                            return False

                        GLib.idle_add(_done)

                    threading.Thread(target=_worker, daemon=True).start()

                s_btn.connect("clicked", _sync_row)
                bhb.pack_end(s_btn, False, False, 0)
            brow.add(bhb)
            bridges_list.add(brow)
        bridges_list.show_all()

    ext_refresh_btn.connect("clicked", _refresh_extensions_list)
    ext_bridges_btn.connect("clicked", lambda _b: _open_bridge_setup_dialog(state["app_id"]))
    ext_studio_btn.connect("clicked", lambda _b: _open_companion_studio_dialog())
    ext_forge_btn.connect("clicked", lambda _b: _open_forge_packs_dialog())

    settings_root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    settings_scroll = Gtk.ScrolledWindow()
    settings_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    settings_scroll.set_hexpand(True)
    settings_scroll.set_vexpand(True)
    settings_scroll.add(settings_nb)
    settings_root.pack_start(settings_scroll, True, True, 0)

    settings_footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    settings_footer.set_border_width(8)
    settings_status_lbl = Gtk.Label(xalign=0.0)
    settings_status_lbl.set_ellipsize(2)
    settings_status_lbl.set_hexpand(True)
    settings_close_btn = Gtk.Button(label="Close")
    settings_footer.pack_start(settings_status_lbl, True, True, 0)
    settings_footer.pack_end(settings_close_btn, False, False, 0)
    settings_root.pack_start(settings_footer, False, False, 0)
    settings_win.add(settings_root)

    # --- Workshop / Debug & Rig Lab Panel (hidden in Clean mode) ---
    debug_panel = Gtk.Frame(label="Workshop · Debug & Rig Lab")
    debug_panel.set_no_show_all(True)
    dbg_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    dbg_vbox.set_border_width(6)

    dbg_row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    dbg_mood_btns = {}
    for _m_lbl, _m_id in (
        ("Idle", "idle"),
        ("Blink", "blink"),
        ("Talk", "talk"),
        ("Thinking", "thinking"),
        ("Happy", "happy"),
        ("Sleepy", "sleepy"),
        ("Asleep", "asleep"),
        ("Alert", "alert"),
    ):
        _mb = Gtk.Button(label=_m_lbl)
        dbg_mood_btns[_m_id] = _mb
        dbg_row1.pack_start(_mb, False, False, 0)
    dbg_poke_btn = Gtk.Button(label="Poke")
    dbg_shake_btn = Gtk.Button(label="Shake")
    dbg_kami_hub_btn = Gtk.Button(label="Kami Hub...")
    dbg_room_hub_btn = Gtk.Button(label="Room Hub...")
    dbg_row1.pack_start(dbg_poke_btn, False, False, 0)
    dbg_row1.pack_start(dbg_shake_btn, False, False, 0)
    dbg_row1.pack_end(dbg_room_hub_btn, False, False, 0)
    dbg_row1.pack_end(dbg_kami_hub_btn, False, False, 0)
    dbg_vbox.pack_start(dbg_row1, False, False, 0)

    dbg_row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    dbg_yaw_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -1.0, 1.0, 0.05)
    dbg_yaw_scale.set_value(0.0)
    dbg_yaw_scale.set_size_request(95, -1)
    dbg_yaw_scale.set_draw_value(False)
    dbg_pitch_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -1.0, 1.0, 0.05)
    dbg_pitch_scale.set_value(0.0)
    dbg_pitch_scale.set_size_request(95, -1)
    dbg_pitch_scale.set_draw_value(False)
    dbg_reset_phys_btn = Gtk.Button(label="Reset Physics")
    dbg_inter_combo = Gtk.ComboBoxText()
    dbg_inter_fire_btn = Gtk.Button(label="Fire Now")
    dbg_row2.pack_start(Gtk.Label(label="Yaw:"), False, False, 0)
    dbg_row2.pack_start(dbg_yaw_scale, False, False, 0)
    dbg_row2.pack_start(Gtk.Label(label="Pitch:"), False, False, 0)
    dbg_row2.pack_start(dbg_pitch_scale, False, False, 0)
    dbg_row2.pack_start(dbg_reset_phys_btn, False, False, 0)
    dbg_row2.pack_start(Gtk.Label(label="Interaction:"), False, False, 0)
    dbg_row2.pack_start(dbg_inter_combo, True, True, 0)
    dbg_row2.pack_start(dbg_inter_fire_btn, False, False, 0)
    dbg_vbox.pack_start(dbg_row2, False, False, 0)

    debug_info_lbl = Gtk.Label(xalign=0.0)
    debug_info_lbl.set_line_wrap(True)
    dbg_vbox.pack_start(debug_info_lbl, False, False, 0)
    debug_panel.add(dbg_vbox)
    root.pack_start(debug_panel, False, False, 0)

    status_lbl = Gtk.Label(xalign=0.0)
    status_lbl.set_ellipsize(3)
    status_lbl.set_max_width_chars(38)
    footer_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    footer_bar.pack_start(status_lbl, True, True, 0)
    footer_bar.pack_end(ipc_lbl, False, False, 0)
    root.pack_start(footer_bar, False, False, 0)

    chat_win.add(root)

    # --- Helpers ---
    def _scroll_chat_to_bottom():
        try:
            mark = chat_buf.create_mark(None, chat_buf.get_end_iter(), False)
            chat_view.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)
            vadj = chat_scroll.get_vadjustment()
            if vadj is not None:
                vadj.set_value(max(vadj.get_lower(), vadj.get_upper() - vadj.get_page_size()))
        except Exception:
            pass
        return False

    def _append_chat(speaker, text):
        end_iter = chat_buf.get_end_iter()
        prefix = "\n" if chat_buf.get_char_count() > 0 else ""
        chat_buf.insert(end_iter, f"{prefix}[{speaker}] {text}\n")
        GLib.idle_add(_scroll_chat_to_bottom)

    def _voice_opts_from_state():
        circ = compute_circadian_profile() if circadian_check.get_active() else None
        p_mult = float(circ["voice_pitch_mult"]) if circ else 1.0
        s_mult = float(circ["voice_speed_mult"]) if circ else 1.0
        base_pitch = float(state.get("voice_pitch", 1.0) or 1.0)
        base_speed = float(state.get("voice_speed", 1.0) or 1.0)
        return {
            "utau_bank": state.get("utau_bank", ""),
            "bytebeat_preset": state.get("bytebeat_preset", "42_melody"),
            "bytebeat_formula": state.get("bytebeat_formula", ""),
            "bytebeat_rate": int(state.get("bytebeat_rate", 8000) or 8000),
            "bytebeat_chopped": bool(state.get("bytebeat_chopped", False)),
            "chopped_speech": bool(state.get("chopped_speech", False)),
            "tracker_mod_file": state.get("tracker_mod_file", ""),
            "tracker_sample_idx": int(state.get("tracker_sample_idx", -1)),
            "tracker_play_mode": str(state.get("tracker_play_mode") or "blips"),
            "tracker_channels": str(state.get("tracker_channels") or "1,2"),
            "mood_voice_map": dict(state.get("mood_voice_map") or {}),
            "tts_model": state.get("tts_model", "gemini-3.8-flash-lite-tts"),
            "tts_voice": state.get("tts_voice", "Kore"),
            "voice_pitch": max(0.5, min(2.0, base_pitch * p_mult)),
            "voice_speed": max(0.5, min(2.2, base_speed * s_mult)),
            "gibberlink_handshake": bool(state.get("gibberlink_handshake", True)),
            "gibberlink_protocol": int(state.get("gibberlink_protocol", 1)),
            "voice_ipa_enabled": bool(ipa_check.get_active()),
            "voice_fx_layer": str(state.get("voice_fx_layer") or "none"),
            "music_genre": str(state.get("music_genre") or "auto"),
            "voice_params": dict(state.get("voice_params") or {}),
        }

    def _effective_sentence_mode(app_id, voice_mode):
        vm = (voice_mode or "auto").strip().lower()
        chopped = bool(state.get("chopped_speech", False))
        if chopped and vm in ("auto", "wavetable", "microchop", "synth"):
            return ""
        if vm in (
            "animalese",
            "animalese_js",
            "samuel",
            "utau",
            "gibberlink",
            "bytebeat",
            "tracker_mod",
            "gemini_tts",
            "dandy",
            "music_snippets",
            "oscilloscope_synth",
            "fm_chiptune",
            "klatt_vocoder",
            "wavetable",
            "microchop",
            "synth",
        ):
            return vm
        if vm == "auto":
            if app_id in ("krita", "antigravity_tan"):
                return "animalese"
            if str(app_id or "").startswith("kde_"):
                return "microchop"
            return "wavetable"
        return ""

    def _is_animalese_effective(app_id, voice_mode):
        return _effective_sentence_mode(app_id, voice_mode) == "animalese"

    def _speak_in_bubble(text, mood="idle", *, thinking_glow=False):
        sm.set_mood(mood, thinking_glow=thinking_glow)
        state["sentence_audio_active"] = False
        state["tts_req_seq"] += 1
        req_seq = state["tts_req_seq"]
        raw_opts = _voice_opts_from_state()
        resolved_mode, resolved_opts = resolve_voice_for_mood(
            state["voice_mode"], raw_opts, mood=mood
        )
        eff_mode = _effective_sentence_mode(state["app_id"], resolved_mode)
        eff_speed = max(0.5, min(2.2, float(resolved_opts.get("voice_speed", 1.0) or 1.0)))

        if sound_engine.enabled and eff_mode == "gemini_tts":
            tts_model = resolved_opts.get("tts_model", state["tts_model"])
            tts_voice = resolved_opts.get("tts_voice", state["tts_voice"])
            api_key = get_api_key(cfg, "gemini")
            cache_file = gemini_tts_cache_path(text, voice_name=tts_voice, model=tts_model)
            tts_cached_started = False
            if cache_file.is_file() and cache_file.stat().st_size > 44:
                _played, dur_s, _p, _lbl = sound_engine.play_sentence(
                    state["app_id"],
                    text,
                    voice_mode="gemini_tts",
                    voice_opts=resolved_opts,
                    api_key=api_key,
                    mood=mood,
                )
                if dur_s > 0.05:
                    cps = max(12.0, min(65.0, len((text or "").strip()) / dur_s))
                    typewriter.start(text, chars_per_sec=cps, blip_stride=state["voice_stride"])
                    state["sentence_audio_active"] = True
                    tts_cached_started = True
            elif api_key:
                state["sentence_audio_active"] = True
                cur_app = state["app_id"]

                def _tts_worker():
                    try:
                        out_p = sound_engine.cache_dir / f"utterance_gemini_tts_{cur_app}.wav"
                        wav_p, dur_s, _cached = render_gemini_tts_sentence_wav(
                            text,
                            out_p,
                            api_key=api_key,
                            voice_name=tts_voice,
                            model=tts_model,
                        )
                        def _play_cb():
                            if state["tts_req_seq"] != req_seq:
                                return False
                            if sound_engine.enabled and wav_p.is_file():
                                sound_engine._spawn_file(wav_p, steal_voice=True)
                            if dur_s > 0.05:
                                cps = max(12.0, min(65.0, len((text or "").strip()) / dur_s))
                                typewriter.chars_per_sec = cps
                            return False
                        GLib.idle_add(_play_cb)
                    except Exception as exc:
                        def _err_cb(err=str(exc)):
                            if state["tts_req_seq"] == req_seq:
                                state["sentence_audio_active"] = False
                                status_lbl.set_text(f"Gemini TTS failed (fallback blips): {err[:80]}")
                            return False
                        GLib.idle_add(_err_cb)

                threading.Thread(target=_tts_worker, daemon=True).start()
            else:
                status_lbl.set_text("Gemini TTS needs a Gemini API key in Settings (falling back to blips).")

            if not tts_cached_started:
                typewriter.start(text, chars_per_sec=34.0 * eff_speed, blip_stride=state["voice_stride"])

        elif sound_engine.enabled and eff_mode == "animalese":
            started_sync = False
            try:
                _played, dur_s, _p, _lbl = sound_engine.play_sentence(
                    state["app_id"],
                    text,
                    voice_mode=eff_mode,
                    animalese_bank=state["animalese_bank"],
                    voice_opts=resolved_opts,
                    mood=mood,
                )
                if dur_s > 0.05:
                    cps = max(12.0, min(65.0, len((text or "").strip()) / dur_s))
                    typewriter.start(text, chars_per_sec=cps, blip_stride=state["voice_stride"])
                    state["sentence_audio_active"] = True
                    started_sync = True
            except Exception as exc:
                status_lbl.set_text(f"Voice engine '{eff_mode}' error: {str(exc)[:80]}")
            if not started_sync:
                typewriter.start(text, chars_per_sec=34.0 * eff_speed, blip_stride=state["voice_stride"])

        elif sound_engine.enabled and eff_mode:
            # Render bytebeat, tracker_mod, gibberlink, and utau asynchronously to keep GTK lag-free
            state["sentence_audio_active"] = True
            typewriter.start(text, chars_per_sec=34.0 * eff_speed, blip_stride=state["voice_stride"])
            cur_app = state["app_id"]
            cur_bank = state["animalese_bank"]
            opts_snap = dict(resolved_opts)

            def _async_engine_worker():
                try:
                    _played, dur_s, _p, _lbl = sound_engine.play_sentence(
                        cur_app,
                        text,
                        voice_mode=eff_mode,
                        animalese_bank=cur_bank,
                        voice_opts=opts_snap,
                        mood=mood,
                    )
                    def _done_cb():
                        if state["tts_req_seq"] != req_seq:
                            return False
                        if dur_s > 0.05:
                            cps = max(12.0, min(65.0, len((text or "").strip()) / dur_s))
                            typewriter.chars_per_sec = cps
                        return False
                    GLib.idle_add(_done_cb)
                except Exception as exc:
                    err_s = str(exc)[:80]
                    def _err_cb():
                        if state["tts_req_seq"] == req_seq:
                            state["sentence_audio_active"] = False
                            status_lbl.set_text(f"Voice engine '{eff_mode}' error: {err_s}")
                        return False
                    GLib.idle_add(_err_cb)

            threading.Thread(target=_async_engine_worker, daemon=True).start()
        else:
            typewriter.start(text, chars_per_sec=34.0 * eff_speed, blip_stride=state["voice_stride"])
        sm.say(text, duration_s=99.0)
        if mascot_win.get_visible():
            bubble_lbl.set_text("")
            _show_widget_tree(bubble_box)

    def _on_bubble_click(_widget, _event):
        sound_engine.stop_voice()
        if typewriter.active and typewriter.revealing:
            full = typewriter.skip_to_end()
            bubble_lbl.set_text(full)
            sm.stop_speaking()
        else:
            typewriter.stop()
            sm.stop_speaking()
            bubble_box.hide()
        return True

    def _on_room_keepaway(_prop_id, line):
        sm.set_mood("alert")
        if mascot_win.get_visible():
            _speak_in_bubble(line, mood="alert")

    def _on_room_interrupt(_prop_id, _tool_name, line):
        cancel_ev = state.get("cancel_event")
        if cancel_ev is not None:
            cancel_ev.set()
        if mascot_win.get_visible():
            _speak_in_bubble(line, mood="alert")
        status_lbl.set_text(line[:110])

    def _on_room_prop_activated(prop_id):
        if prop_id in ("mini_boombox", "synth_deck"):
            _playing, msg = room_jukebox.toggle(
                app_id=state["app_id"],
                genre=str(state.get("music_genre") or "auto"),
                scope_monitor=sound_engine.scope_monitor,
            )
            status_lbl.set_text(msg)
            if mascot_win.get_visible():
                _speak_in_bubble(msg, mood="happy" if _playing else "idle")
        elif prop_id == "mini_browser":
            _open_bridge_setup_dialog("firefox")
        elif prop_id == "jd_tray":
            status_lbl.set_text("JDownloader tray clicked — ask Kit to inspect queues or launch JDownloader.")
            if mascot_win.get_visible():
                _speak_in_bubble("Need me to check the JDownloader tray or send a .crawljob?", mood="thinking")
        elif prop_id in ("easel", "palette_tray"):
            _open_practice_dialog()
        elif prop_id == "cutting_mat":
            _open_companion_studio_dialog()
        elif prop_id in ("bookshelf_rag", "pinboard_mem"):
            _open_room_hub_dialog()
        else:
            _open_bridge_setup_dialog(state["app_id"])

    def _on_room_prop_bonk(_target, _prop_id, line):
        canvas.poke_puppet(fx=42.0, fy=-115.0)
        sm.set_mood("alert")
        if mascot_win.get_visible():
            _speak_in_bubble(line, mood="alert")

    def _on_room_guest_clicked(_guest_app_id, line):
        room_stage.award_bond_xp(3, reason="guest_banter")
        _save_voice_decor()
        if mascot_win.get_visible():
            _speak_in_bubble(line, mood="happy")

    room_stage.on_keepaway_complaint = _on_room_keepaway
    room_stage.on_playful_interrupt = _on_room_interrupt
    room_stage.on_prop_activated = _on_room_prop_activated
    room_stage.on_prop_bonk = _on_room_prop_bonk
    room_stage.on_guest_clicked = _on_room_guest_clicked

    def _save_voice_decor():
        decor = load_room_decor(state["app_id"])
        decor["voice_mode"] = state["voice_mode"]
        decor["animalese_bank"] = state["animalese_bank"]
        decor["voice_stride"] = int(state["voice_stride"])
        decor["bubble_font"] = state["bubble_font"]
        decor["roam_enabled"] = bool(state["roam_enabled"])
        decor["sprite_style"] = str(state.get("sprite_style") or "")
        decor["utau_bank"] = str(state.get("utau_bank") or "")
        decor["bytebeat_preset"] = str(state.get("bytebeat_preset") or "42_melody")
        decor["bytebeat_formula"] = str(state.get("bytebeat_formula") or "")
        decor["tracker_mod_file"] = str(state.get("tracker_mod_file") or "")
        decor["tracker_sample_idx"] = int(state.get("tracker_sample_idx", -1))
        decor["tts_model"] = str(state.get("tts_model") or "gemini-3.8-flash-lite-tts")
        decor["tts_voice"] = str(state.get("tts_voice") or "Kore")
        decor["voice_pitch"] = float(state.get("voice_pitch", 1.0) or 1.0)
        decor["voice_speed"] = float(state.get("voice_speed", 1.0) or 1.0)
        decor["gibberlink_handshake"] = bool(state.get("gibberlink_handshake", True))
        decor["gibberlink_protocol"] = int(state.get("gibberlink_protocol", 1))
        decor["bytebeat_rate"] = int(state.get("bytebeat_rate", 8000) or 8000)
        decor["bytebeat_chopped"] = bool(state.get("bytebeat_chopped", False))
        decor["chopped_speech"] = bool(state.get("chopped_speech", False))
        decor["tracker_play_mode"] = str(state.get("tracker_play_mode") or "blips")
        decor["tracker_channels"] = str(state.get("tracker_channels") or "1,2")
        decor["mood_voice_map"] = dict(state.get("mood_voice_map") or {})
        decor["sprite_fx"] = str(state.get("sprite_fx") or "none")
        decor["sprite_fx_speed"] = float(state.get("sprite_fx_speed", 1.0) or 1.0)
        decor["stage_frame"] = str(state.get("stage_frame") or "none")
        decor["motion_style"] = str(state.get("motion_style") or "smooth")
        decor["display_mode"] = str(state.get("display_mode") or "auto")
        decor["accessory_id"] = str(state.get("accessory_id") or "")
        decor["auto_tone_lean"] = str(tone_lean_combo.get_active_id() or "balanced")
        decor["proactive_enabled"] = bool(proactive_check.get_active())
        decor["narrator_interval_s"] = int(narrator_spin.get_value())
        decor["voice_ipa_enabled"] = bool(ipa_check.get_active())
        decor["voice_fx_layer"] = str(state.get("voice_fx_layer") or "none")
        decor["fresh_maturity_mode"] = bool(fresh_maturity_check.get_active())
        decor["xeyes_gaze_enabled"] = bool(xeyes_gaze_check.get_active())
        decor["xeyes_context_digest"] = bool(xeyes_ctx_check.get_active())
        decor["micro_reactions_enabled"] = bool(micro_rx_check.get_active())
        decor["random_checks_enabled"] = bool(random_checks_check.get_active())
        decor["circadian_arc_enabled"] = bool(circadian_check.get_active())
        decor["texting_debounce_enabled"] = bool(debounce_toggle.get_active())
        decor["two_beat_bubbles_enabled"] = bool(two_beat_check.get_active())
        decor["gemma_passive_reporter"] = bool(gemma_reporter_check.get_active())
        decor["auto_title_threads"] = bool(auto_title_check.get_active())
        decor["ambient_hallway_banter"] = bool(ambient_banter_check.get_active())
        decor["edge_peek_on_hold"] = bool(edge_peek_check.get_active())
        decor["music_genre"] = str(music_genre_combo.get_active_id() or "auto")
        state["music_genre"] = decor["music_genre"]
        decor["voice_params"] = dict(state.get("voice_params") or {})
        decor["fx_params"] = dict(state.get("fx_params") or {})
        decor["motion_params"] = dict(state.get("motion_params") or {})
        decor["corridor_partner"] = str(corridor_combo.get_active_id() or "")
        decor["charms"] = list(decor_stage.pinned_charms)
        decor["furniture"] = list(decor_stage.pinned_furniture)
        decor["orbiting_helpers"] = list(decor_stage.pinned_agents)
        decor["auto_hook_agents"] = bool(decor_stage.auto_hook_agents)
        decor.update(room_stage.export_to_decor())
        decor["use_orchestrator"] = bool(use_orch_check.get_active())
        decor["allow_agent_tools"] = bool(agent_tools_check.get_active())
        decor["model_override"] = room_model_entry.get_text().strip()
        decor["escalate_model_override"] = room_esc_model_entry.get_text().strip()
        save_room_decor(state["app_id"], decor)

    def _refresh_style_combo(app_id, active_style_id=""):
        styles = list_character_styles(app_id)
        valid_ids = {s["id"] for s in styles}
        chosen = active_style_id if active_style_id in valid_ids else ""
        prev_sync = state["syncing_ui"]
        state["syncing_ui"] = True
        try:
            style_combo.remove_all()
            if styles:
                for st in styles:
                    style_combo.append(st["id"], st["label"])
                style_combo.set_active_id(chosen if chosen in valid_ids else styles[0]["id"])
                style_combo.set_sensitive(len(styles) > 1)
            else:
                style_combo.append("", "(text-only)")
                style_combo.set_active_id("")
                style_combo.set_sensitive(False)
        finally:
            state["syncing_ui"] = prev_sync

    def _set_sprite_style(style_id, persist=True):
        app_id = state["app_id"]
        styles = list_character_styles(app_id)
        matched = next((s for s in styles if s["id"] == str(style_id or "")), None)
        resolved_id = matched["id"] if matched else ""
        resolved_label = matched["label"] if matched else "Default"
        target_dir = resolve_character_style_dir(app_id, resolved_id)
        state["sprite_style"] = resolved_id
        if target_dir is not None:
            try:
                new_pack = load_character_pack(target_dir, auto_create_starter=False)
                state["pack"] = new_pack
                canvas.reload_pack(new_pack)
                state["last_mascot_h"] = None
                mascot_win.resize(1, 1)
            except Exception as exc:
                status_lbl.set_text(f"Failed to load style '{resolved_label}': {exc}")
                return
        _refresh_style_combo(app_id, resolved_id)
        if persist:
            _save_voice_decor()
        status_lbl.set_text(f"Switched sprite style to {resolved_label}.")

    _refresh_style_combo(profile["app_id"], initial_style)

    def _set_roam_enabled(enabled, persist=True):
        en = bool(enabled)
        state["roam_enabled"] = en
        roamer.set_enabled(en)
        roamer.set_fairy_mode(state["app_id"] == "antigravity_tan")
        if mascot_win.get_visible():
            try:
                roamer.sync_position(*mascot_win.get_position(), pause_s=1.0)
                state["roam_synced"] = True
            except Exception:
                state["roam_synced"] = False
        else:
            state["roam_synced"] = False
        state["syncing_ui"] = True
        try:
            roam_check.set_active(en)
        finally:
            state["syncing_ui"] = False
        if persist:
            _save_voice_decor()
        status_lbl.set_text(
            "Idle screen roaming enabled." if en else "Idle screen roaming disabled."
        )

    def _sync_voice_ui_from_room(app_id):
        decor = load_room_decor(app_id)
        vm = str(decor.get("voice_mode") or "auto").lower()
        if vm not in VOICE_MODES:
            vm = "auto"
        state["voice_mode"] = vm
        state["voice_stride"] = max(1, min(4, int(decor.get("voice_stride") or 2)))
        state["bubble_font"] = str(decor.get("bubble_font") or "")
        desired_style = str(decor.get("sprite_style") or "")
        state["sprite_style"] = desired_style
        state["utau_bank"] = str(decor.get("utau_bank") or "")
        state["bytebeat_preset"] = str(decor.get("bytebeat_preset") or "42_melody")
        state["bytebeat_formula"] = str(decor.get("bytebeat_formula") or "")
        state["tracker_mod_file"] = str(decor.get("tracker_mod_file") or "")
        state["tracker_sample_idx"] = int(decor.get("tracker_sample_idx", -1))
        state["tts_model"] = str(decor.get("tts_model") or "gemini-3.8-flash-lite-tts")
        state["tts_voice"] = str(decor.get("tts_voice") or "Kore")
        state["voice_pitch"] = float(decor.get("voice_pitch", 1.0) or 1.0)
        state["voice_speed"] = float(decor.get("voice_speed", 1.0) or 1.0)
        state["gibberlink_handshake"] = bool(decor.get("gibberlink_handshake", True))
        state["gibberlink_protocol"] = int(decor.get("gibberlink_protocol", 1))
        state["bytebeat_rate"] = int(decor.get("bytebeat_rate", 8000) or 8000)
        state["bytebeat_chopped"] = bool(decor.get("bytebeat_chopped", False))
        state["chopped_speech"] = bool(decor.get("chopped_speech", False))
        state["tracker_play_mode"] = str(decor.get("tracker_play_mode") or "blips")
        state["tracker_channels"] = str(decor.get("tracker_channels") or "1,2")
        state["mood_voice_map"] = dict(decor.get("mood_voice_map") or {})
        use_orch_val = bool(decor.get("use_orchestrator", False))
        allow_tools_val = bool(decor.get("allow_agent_tools", False))
        room_model_val = str(decor.get("model_override") or "")
        room_esc_val = str(decor.get("escalate_model_override") or "")
        state["syncing_ui"] = True
        try:
            use_orch_check.set_active(use_orch_val)
            agent_tools_check.set_active(allow_tools_val)
            room_model_entry.set_text(room_model_val)
            room_esc_model_entry.set_text(room_esc_val)
        finally:
            state["syncing_ui"] = False
        desired_fx = str(decor.get("sprite_fx") or "none").lower()
        if desired_fx not in SPRITE_FX_CATALOG:
            desired_fx = "none"
        state["sprite_fx"] = desired_fx
        state["sprite_fx_speed"] = float(decor.get("sprite_fx_speed", 1.0) or 1.0)
        state["voice_params"] = dict(decor.get("voice_params") or {})
        state["fx_params"] = dict(decor.get("fx_params") or {})
        state["motion_params"] = dict(decor.get("motion_params") or {})
        _fx_p = resolve_engine_params("fx", desired_fx, state["fx_params"])
        canvas.set_sprite_fx(
            desired_fx,
            float(_fx_p.get("speed", state["sprite_fx_speed"]) or state["sprite_fx_speed"]),
            float(_fx_p.get("intensity", 1.0) or 1.0),
        )
        desired_frame = str(decor.get("stage_frame") or "none").lower()
        if desired_frame not in STAGE_FRAMES:
            desired_frame = "none"
        state["stage_frame"] = desired_frame
        canvas.set_stage_frame(desired_frame)
        raw_mot = str(decor.get("motion_style") or "").strip().lower()
        if raw_mot in MOTION_STYLES:
            desired_motion = raw_mot
        else:
            pack_dir = (state.get("pack") or {}).get("pack_dir")
            decl_id = load_custom_pack_engine(pack_dir, allow_custom_code=False)[0] if pack_dir else None
            if not decl_id:
                mini_man = load_mini_app_manifest(app_id, pack_dir=pack_dir)
                if mini_man and mini_man.get("default_engine") in MOTION_STYLES:
                    decl_id = mini_man["default_engine"]
            if not decl_id and app_id in ("audacity", "lmms"):
                decl_id = "oscilloscope_crt"
            elif not decl_id and app_id in ("scratch", "snap", "turbowarp"):
                decl_id = "still"
            desired_motion = decl_id if decl_id in MOTION_STYLES else "smooth"
        state["motion_style"] = desired_motion
        canvas.set_motion_style(desired_motion)
        canvas.configure_motion_engine(resolve_engine_params("motion", desired_motion, state["motion_params"]))
        dmode = str(decor.get("display_mode") or "auto").strip().lower()
        if dmode not in DISPLAY_MODES:
            dmode = "auto"
        state["display_mode"] = dmode
        acc_id = str(decor.get("accessory_id") or "").strip().lower()
        if acc_id not in ACCESSORY_CATALOG:
            acc_id = ""
        state["accessory_id"] = acc_id
        _prof_here = get_profile(app_id)
        _badge_lbl = (
            app_id.upper()[:10]
            if (app_id != "pepako_puppet" and (_prof_here.get("character_dir") is None or dmode == "placeholder"))
            else ""
        )
        canvas.set_accessory(acc_id, badge_label=_badge_lbl)
        state["syncing_ui"] = True
        try:
            tone_lean_combo.set_active_id(str(decor.get("auto_tone_lean") or "balanced"))
            proactive_check.set_active(bool(decor.get("proactive_enabled", False)))
            narrator_spin.set_value(int(decor.get("narrator_interval_s", 0) or 0))
            ipa_check.set_active(bool(decor.get("voice_ipa_enabled", False)))
            state["voice_fx_layer"] = str(decor.get("voice_fx_layer") or "none")
            fresh_maturity_check.set_active(bool(decor.get("fresh_maturity_mode", False)))
            xeyes_gaze_check.set_active(bool(decor.get("xeyes_gaze_enabled", False)))
            xeyes_ctx_check.set_active(bool(decor.get("xeyes_context_digest", False)))
            micro_rx_check.set_active(bool(decor.get("micro_reactions_enabled", True)))
            random_checks_check.set_active(bool(decor.get("random_checks_enabled", True)))
            circadian_check.set_active(bool(decor.get("circadian_arc_enabled", True)))
            debounce_toggle.set_active(bool(decor.get("texting_debounce_enabled", False)))
            two_beat_check.set_active(bool(decor.get("two_beat_bubbles_enabled", True)))
            gemma_reporter_check.set_active(bool(decor.get("gemma_passive_reporter", False)))
            auto_title_check.set_active(bool(decor.get("auto_title_threads", True)))
            ambient_banter_check.set_active(bool(decor.get("ambient_hallway_banter", False)))
            edge_peek_check.set_active(bool(decor.get("edge_peek_on_hold", True)))
            mg_val = str(decor.get("music_genre") or "auto")
            state["music_genre"] = mg_val if mg_val in MUSIC_GENRE_LABELS else "auto"
            music_genre_combo.set_active_id(state["music_genre"])
            corridor_combo.remove_all()
            corridor_combo.append("", "Solo")
            for _cp in list_profile_ids(base_only=bool(state.get("base_only"))):
                if _cp != app_id:
                    corridor_combo.append(_cp, get_profile(_cp)["mascot_name"])
            corridor_combo.set_active_id(str(decor.get("corridor_partner") or ""))
        finally:
            state["syncing_ui"] = False
        roam_en = bool(decor.get("roam_enabled", False))
        state["roam_enabled"] = roam_en
        roamer.set_enabled(roam_en)
        roamer.set_fairy_mode(app_id == "antigravity_tan")
        state["roam_synced"] = False

        state["syncing_ui"] = True
        try:
            roam_check.set_active(roam_en)
            voice_mode_combo.set_active_id(vm)
            stride_spin.set_value(state["voice_stride"])
            font_combo.set_active_id(state["bubble_font"])
            fx_combo.set_active_id(desired_fx)
            banks = list_animalese_banks(app_id=app_id)
            b_names = list(banks.keys()) or ["default"]
            bank_combo.remove_all()
            for bn in b_names:
                bank_combo.append(bn, bn)
            desired_bank = str(decor.get("animalese_bank") or "default")
            if desired_bank not in b_names:
                desired_bank = b_names[0]
            state["animalese_bank"] = desired_bank
            bank_combo.set_active_id(desired_bank)
        finally:
            state["syncing_ui"] = False
        _apply_bubble_font(app_id, decor)
        _refresh_style_combo(app_id, desired_style)
        decor_stage.sync_from_decor(decor, app_id=app_id)
        room_stage.sync_from_decor(decor, app_id=app_id)
        if canvas.refresh_canvas_size():
            state["last_mascot_h"] = None
            mascot_win.resize(1, 1)
        if vm == "microchop":
            sound_engine.prewarm_microchops_async(app_id)

    def _refresh_extra_paths_combo(app_id, priv=None):
        p_doc = priv if isinstance(priv, dict) else load_room_privacy(app_id)
        allowed = [str(p) for p in (p_doc.get("allowed_paths") or ()) if str(p).strip()]
        extra_paths_combo.remove_all()
        if not allowed:
            extra_paths_combo.append("__none__", "(none — Storage Room & room folder only)")
            extra_paths_combo.set_active_id("__none__")
            rm_extra_path_btn.set_sensitive(False)
        else:
            for ap in allowed:
                extra_paths_combo.append(ap, ap)
            extra_paths_combo.set_active(0)
            rm_extra_path_btn.set_sensitive(True)

    def _on_add_extra_path(action_kind):
        cur_app = state["app_id"]
        is_dir = action_kind == "folder"
        dlg = Gtk.FileChooserDialog(
            title=f"Grant {'Folder' if is_dir else 'File'} Access to {get_profile(cur_app)['mascot_name']}",
            parent=settings_win,
            action=Gtk.FileChooserAction.SELECT_FOLDER if is_dir else Gtk.FileChooserAction.OPEN,
        )
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Grant Access", Gtk.ResponseType.OK)
        if dlg.run() == Gtk.ResponseType.OK:
            picked = dlg.get_filename()
            if picked:
                priv = load_room_privacy(cur_app)
                cur_list = [str(p) for p in (priv.get("allowed_paths") or ()) if str(p).strip()]
                if picked not in cur_list:
                    cur_list.append(picked)
                    priv["allowed_paths"] = cur_list
                    save_room_privacy(cur_app, priv)
                _refresh_extra_paths_combo(cur_app, priv)
                status_lbl.set_text(f"Granted {cur_app} extra access -> {picked}")
        dlg.destroy()

    def _on_rm_extra_path(_btn):
        cur_app = state["app_id"]
        sel = extra_paths_combo.get_active_id()
        if not sel or sel == "__none__":
            return
        priv = load_room_privacy(cur_app)
        priv["allowed_paths"] = [str(p) for p in (priv.get("allowed_paths") or ()) if str(p) != sel]
        save_room_privacy(cur_app, priv)
        _refresh_extra_paths_combo(cur_app, priv)
        status_lbl.set_text(f"Removed extra access from {cur_app}: {sel}")

    add_extra_dir_btn.connect("clicked", lambda _b: _on_add_extra_path("folder"))
    add_extra_file_btn.connect("clicked", lambda _b: _on_add_extra_path("file"))
    rm_extra_path_btn.connect("clicked", _on_rm_extra_path)
    _refresh_extra_paths_combo(profile["app_id"], initial_priv)

    def _sync_room_privacy_ui(app_id):
        priv = load_room_privacy(app_id)
        req_paid = bool(priv.get("require_paid_model", False))
        state["require_paid_model"] = req_paid
        state["syncing_ui"] = True
        try:
            paid_only_check.set_active(req_paid)
            _refresh_extra_paths_combo(app_id, priv)
        finally:
            state["syncing_ui"] = False

    def _refresh_debug_inspector():
        cur_app = state["app_id"]
        rig = (state.get("pack") or {}).get("rig")
        part_count = len((rig or {}).get("parts") or [])
        ovr_txt = "none"
        try:
            ovr = bridge_overrides.get_active_override(cur_app)
            if ovr:
                ovr_txt = ", ".join(f"{k}={v}" for k, v in ovr.items())
        except Exception:
            pass
        room_dir = ensure_room(cur_app)["room_dir"]
        debug_info_lbl.set_text(
            f"app={cur_app} | style={state.get('sprite_style') or 'default'} | "
            f"motion={state.get('motion_style')} | rig_parts={part_count} | "
            f"overrides={ovr_txt} | last_interaction={state.get('last_interaction')} | room={room_dir}"
        )

    def _refresh_debug_interactions():
        cur_app = state["app_id"]
        prev_id = dbg_inter_combo.get_active_id()
        dbg_inter_combo.remove_all()
        items = autonomy.list_interactions(cur_app)
        for it in items:
            tag = " [intrusive]" if it.get("intrusive") else ""
            dbg_inter_combo.append(it["id"], f"{it['label']}{tag}")
        if items:
            ids = {it["id"] for it in items}
            dbg_inter_combo.set_active_id(prev_id if prev_id in ids else items[0]["id"])

    def _execute_special_interaction(payload):
        if not isinstance(payload, dict):
            return
        mood = payload.get("mood") or "idle"
        speech = (payload.get("speech") or "").strip()
        particles = (payload.get("particles") or "").strip()
        trigger = (payload.get("motion_trigger") or "").strip().lower()
        snd_ev = (payload.get("sound_event") or "").strip()
        state["last_interaction"] = str(payload.get("id") or "custom")
        if trigger == "walk_out":
            _trigger_walkout(speech or "Session terminated!")
            _refresh_debug_inspector()
            return
        missing_sp = (payload.get("missing_sprite") or "").strip()
        if missing_sp:
            submit_companion_request(
                state["app_id"],
                "missing_sprite",
                f"Missing sprite '{missing_sp}' for {payload.get('label') or state['last_interaction']}",
                details=f"Interaction '{state['last_interaction']}' wants state '{missing_sp}.png' (using placeholder cue).",
                payload={"state": missing_sp, "interaction_id": state["last_interaction"]},
            )
            sm.emit_particles("question", count=2)
        if trigger == "spin_gaze":
            canvas.set_look_target(0.85, -0.35)
        elif trigger == "happy_dance":
            canvas.poke_puppet(fx=30.0, fy=-135.0)
        elif trigger == "roam_zoomies":
            canvas.poke_puppet(fx=90.0, fy=-145.0)
            sm.trigger_shake(10.0)
            if not state["roam_enabled"]:
                state["roam_pause_until"] = 0.0
        else:
            canvas.poke_puppet(fx=25.0, fy=-90.0)
        if particles:
            sm.emit_particles(particles, count=3)
        if snd_ev and sound_engine.enabled:
            try:
                sound_engine.play_event(state["app_id"], snd_ev)
            except Exception:
                pass
        if speech:
            _speak_in_bubble(speech, mood=mood, thinking_glow=False)
        else:
            sm.set_mood(mood, thinking_glow=False)
        status_lbl.set_text(f"Interaction: {payload.get('label') or state['last_interaction']}")
        _refresh_debug_inspector()

    def _on_mini_app_action(action):
        kind = action.get("kind")
        pl = action.get("payload") or {}
        if kind == "interaction":
            iid = pl.get("interaction_id") or ""
            res = autonomy.trigger(
                iid,
                state["app_id"],
                time.monotonic(),
                load_room_decor(state["app_id"]),
                force=True,
                available_states=(state.get("pack") or {}).get("available_states"),
            )
            if res:
                _execute_special_interaction(res)
            else:
                status_lbl.set_text(f"Interaction '{iid}' not found for {state['app_id']}.")
        elif kind == "prompt":
            txt = (pl.get("text") or "").strip()
            if txt:
                _run_llm_turn(
                    txt,
                    escalate=escalate_check.get_active(),
                    use_snapshot=attach_snap_check.get_active(),
                )
        elif kind == "say":
            _speak_in_bubble(str(pl.get("text") or ""), mood=str(pl.get("mood") or "idle"))
        elif kind == "mood":
            sm.set_mood(str(pl.get("mood") or "idle"))
        elif kind == "launch_app":
            l_res = launch_companion_app(str(pl.get("app_id") or state["app_id"]), config=cfg)
            status_lbl.set_text(str(l_res.get("message") or l_res.get("error") or "Launch completed."))
        elif kind == "open_dialog":
            dlg_name = str(pl.get("dialog") or "").strip().lower()
            if dlg_name == "settings":
                _open_settings_window()
            elif dlg_name == "room_hub":
                _open_room_hub_dialog()
            elif dlg_name == "kami_hub":
                _open_kami_hub_dialog()
            elif dlg_name == "decor":
                _open_decor_dialog()
            elif dlg_name == "practice":
                _open_practice_dialog()
            elif dlg_name == "forge":
                _open_forge_packs_dialog()
            elif dlg_name == "companion_studio":
                _open_companion_studio_dialog()
            elif dlg_name == "bridge_setup":
                _open_bridge_setup_dialog(state["app_id"])
            elif dlg_name == "fx_motion":
                _open_fx_motion_opts_dialog()

    def _refresh_mini_app_bar():
        for child in list(mini_app_bar.get_children()):
            mini_app_bar.remove(child)
        pack_dir = (state.get("pack") or {}).get("pack_dir")
        manifest = load_mini_app_manifest(state["app_id"], pack_dir=pack_dir)
        actions = (manifest or {}).get("quick_actions") or []
        if not actions:
            mini_app_bar.hide()
            mini_app_bar_wrap.hide()
            return
        title = manifest.get("title") or "Mini-App"
        lbl = Gtk.Label(label=f"{title}:")
        mini_app_bar.pack_start(lbl, False, False, 0)
        for act in actions:
            btn = Gtk.Button(label=act["label"])
            btn.connect("clicked", lambda _b, a=act: _on_mini_app_action(a))
            mini_app_bar.pack_start(btn, False, False, 0)
        _show_widget_tree(mini_app_bar)
        mini_app_bar_wrap.show()

    def _open_settings_window(*_args):
        settings_win.show_all()
        _refresh_app_specific_ui()
        _refresh_extensions_list()
        settings_win.present()

    def _hide_settings_window(*_args):
        settings_win.hide()
        return True

    def _on_settings_key_press(_widget, event):
        if event.keyval == Gdk.KEY_Escape:
            settings_win.hide()
            return True
        return False

    def _apply_ui_mode(mode_id, persist=True):
        clean = "workshop" if str(mode_id).lower() == "workshop" else "clean"
        state["ui_mode"] = clean
        is_ws = clean == "workshop"
        prev_sync = state["syncing_ui"]
        state["syncing_ui"] = True
        try:
            ui_mode_btn.set_active(is_ws)
        finally:
            state["syncing_ui"] = False
        if is_ws:
            _show_widget_tree(bridge_override_check)
            _show_widget_tree(link_now_btn)
            _show_widget_tree(debug_panel)
            _refresh_debug_interactions()
            _refresh_debug_inspector()
        else:
            bridge_override_check.hide()
            link_now_btn.hide()
            watch_box.hide()
            debug_panel.hide()
        _refresh_app_specific_ui()
        if persist:
            cfg["companion_ui_mode"] = clean
            try:
                save_config(cfg)
            except Exception:
                pass
        status_lbl.set_text(
            "Switched to Workshop / Debug mode." if is_ws else "Switched to Clean daily UI mode."
        )

    def _open_kami_hub_dialog():
        dlg = Gtk.Dialog(
            title="Kami Orchestrator — Inbox & Memory Audit",
            transient_for=chat_win,
            flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        dlg.set_default_size(680, 470)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)
        box = dlg.get_content_area()
        box.set_spacing(8)
        box.set_border_width(10)

        nb = Gtk.Notebook()

        # Tab 1: Requests Inbox
        tab_req = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        tab_req.set_border_width(8)
        triage_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        triage_btn = Gtk.Button(label="Ask Kami to Triage")
        triage_bar.pack_end(triage_btn, False, False, 0)
        triage_bar.pack_start(
            Gtk.Label(label="Pending & resolved requests from companions:", xalign=0.0), True, True, 0
        )
        tab_req.pack_start(triage_bar, False, False, 0)

        req_scroll = Gtk.ScrolledWindow()
        req_scroll.set_vexpand(True)
        req_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        req_scroll.add(req_list_box)
        tab_req.pack_start(req_scroll, True, True, 0)

        triage_view = Gtk.TextView()
        triage_view.set_editable(False)
        triage_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        triage_scroll = Gtk.ScrolledWindow()
        triage_scroll.set_min_content_height(90)
        triage_scroll.add(triage_view)
        tab_req.pack_start(triage_scroll, False, False, 0)

        def _rebuild_req_rows():
            for ch in list(req_list_box.get_children()):
                req_list_box.remove(ch)
            reqs = list_companion_requests()
            if not reqs:
                req_list_box.pack_start(
                    Gtk.Label(label="(no companion requests in inbox yet)", xalign=0.0), False, False, 0
                )
            for rec in reversed(reqs[-40:]):
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                lbl = Gtk.Label(
                    label=f"[{rec['status']}] ({rec['kind']}) {rec['from_app_id']}: {rec['title']}",
                    xalign=0.0,
                )
                lbl.set_ellipsize(2)
                row.pack_start(lbl, True, True, 0)
                if rec.get("status") == "pending":
                    app_b = Gtk.Button(label="Approve / Apply")
                    dis_b = Gtk.Button(label="Dismiss")

                    def _on_app(_b, rid=rec["id"]):
                        res = apply_approved_request(rid, cfg=_sync_cfg_from_ui())
                        status_lbl.set_text(res.get("message") or "Applied.")
                        _rebuild_req_rows()

                    def _on_dis(_b, rid=rec["id"]):
                        resolve_companion_request(rid, status="dismissed", note="Dismissed by user.")
                        _rebuild_req_rows()

                    app_b.connect("clicked", _on_app)
                    dis_b.connect("clicked", _on_dis)
                    row.pack_end(dis_b, False, False, 0)
                    row.pack_end(app_b, False, False, 0)
                req_list_box.pack_start(row, False, False, 0)
            req_list_box.show_all()

        def _on_triage(_b):
            triage_view.get_buffer().set_text("Kami is reviewing rooms & inbox...")
            cur_cfg = dict(_sync_cfg_from_ui())

            def _worker():
                out = triage_requests_with_kami(cur_cfg)
                GLib.idle_add(lambda: (triage_view.get_buffer().set_text(out), False)[1])

            threading.Thread(target=_worker, daemon=True).start()

        triage_btn.connect("clicked", _on_triage)
        nb.append_page(tab_req, Gtk.Label(label="Requests Inbox"))

        # Tab 2: Memory Audit & Cleanup
        tab_mem = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        tab_mem.set_border_width(8)
        mem_scroll = Gtk.ScrolledWindow()
        mem_scroll.set_vexpand(True)
        mem_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        mem_scroll.add(mem_list_box)
        tab_mem.pack_start(mem_scroll, True, True, 0)

        def _rebuild_mem_rows():
            for ch in list(mem_list_box.get_children()):
                mem_list_box.remove(ch)
            audits = audit_all_rooms_memory()
            if not audits:
                mem_list_box.pack_start(Gtk.Label(label="(no rooms yet)", xalign=0.0), False, False, 0)
            for a in audits:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                flag = " [BLOATED]" if a["needs_cleanup"] else ""
                lbl = Gtk.Label(
                    label=(
                        f"{a['app_id']}{flag} — {a['bullet_count']} bullets, "
                        f"{a['duplicate_count']} dupes, {a['memory_bytes']} B, hist:{a['history_count']}"
                    ),
                    xalign=0.0,
                )
                lbl.set_ellipsize(2)
                row.pack_start(lbl, True, True, 0)
                q_btn = Gtk.Button(label="Quick Clean")
                k_btn = Gtk.Button(label="Kami Clean")
                c_btn = Gtk.Button(label="Compact Chat")

                def _on_c(_b, aid=a["app_id"]):
                    _run_compact_chat(aid, on_done=lambda: _rebuild_mem_rows())

                def _on_q(_b, aid=a["app_id"]):
                    res = cleanup_room_memory_local(aid)
                    status_lbl.set_text(
                        f"Quick-cleaned {aid}: {res['before_bullets']} -> {res['after_bullets']} bullets (.bak saved)."
                    )
                    if aid == state["app_id"]:
                        _load_app_room_memory(aid)
                    _rebuild_mem_rows()

                def _on_k(_b, aid=a["app_id"]):
                    cur_cfg = dict(_sync_cfg_from_ui())
                    status_lbl.set_text(f"Kami is distilling {aid} memory...")

                    def _w():
                        res = orchestrate_room_memory_cleanup(aid, cur_cfg)
                        def _done():
                            status_lbl.set_text(
                                f"Kami cleaned {aid}: {res['before_bullets']} -> {res['after_bullets']} ({res['mode']})."
                            )
                            if aid == state["app_id"]:
                                _load_app_room_memory(aid)
                            _rebuild_mem_rows()
                            return False
                        GLib.idle_add(_done)

                    threading.Thread(target=_w, daemon=True).start()

                c_btn.connect("clicked", _on_c)
                q_btn.connect("clicked", _on_q)
                k_btn.connect("clicked", _on_k)
                row.pack_end(k_btn, False, False, 0)
                row.pack_end(q_btn, False, False, 0)
                row.pack_end(c_btn, False, False, 0)
                mem_list_box.pack_start(row, False, False, 0)
            mem_list_box.show_all()

        nb.append_page(tab_mem, Gtk.Label(label="Memory Audit & Cleanup"))
        box.pack_start(nb, True, True, 0)
        _rebuild_req_rows()
        _rebuild_mem_rows()
        dlg.show_all()
        dlg.run()
        dlg.destroy()

    def _open_room_hub_dialog():
        cur_app = state["app_id"]
        dlg = Gtk.Dialog(
            title="Room Hub & Bundle Manager",
            transient_for=chat_win,
            flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        dlg.set_default_size(620, 440)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)
        box = dlg.get_content_area()
        box.set_spacing(8)
        box.set_border_width(10)

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top_row.pack_start(
            Gtk.Label(label=f"Active room: {cur_app}", xalign=0.0), True, True, 0
        )
        import_btn = Gtk.Button(label="Import Room .zip...")
        top_row.pack_end(import_btn, False, False, 0)
        box.pack_start(top_row, False, False, 0)

        goal_frame = Gtk.Frame(label="Current Goal (3-line project continuity note)")
        goal_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        goal_box.set_border_width(6)
        goal_tv = Gtk.TextView()
        goal_tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        goal_tv.set_size_request(-1, 56)
        goal_buf = goal_tv.get_buffer()
        goal_buf.set_text(load_room_goal(cur_app))
        goal_sc = Gtk.ScrolledWindow()
        goal_sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        goal_sc.add(goal_tv)
        goal_save_btn = Gtk.Button(label="Save Goal")

        def _on_save_goal(_b):
            s_i, e_i = goal_buf.get_bounds()
            save_room_goal(cur_app, goal_buf.get_text(s_i, e_i, True))
            goal_buf.set_text(load_room_goal(cur_app))
            status_lbl.set_text(f"Saved current_goal.txt for {cur_app}.")

        goal_save_btn.connect("clicked", _on_save_goal)
        goal_box.pack_start(goal_sc, True, True, 0)
        goal_box.pack_end(goal_save_btn, False, False, 0)
        goal_frame.add(goal_box)
        box.pack_start(goal_frame, False, False, 0)

        cur_decor = load_room_decor(cur_app)
        intrusive_cb = Gtk.CheckButton(
            label="Allow Intrusive Interactions for active room (walkouts, roam zoomies, loud soundboard)"
        )
        intrusive_cb.set_active(bool(cur_decor.get("allow_intrusive_interactions", False)))

        def _on_intrusive_toggled(cb):
            d = load_room_decor(state["app_id"])
            d["allow_intrusive_interactions"] = bool(cb.get_active())
            save_room_decor(state["app_id"], d)
            status_lbl.set_text(
                f"Intrusive interactions {'enabled' if cb.get_active() else 'disabled'} for {state['app_id']}."
            )

        intrusive_cb.connect("toggled", _on_intrusive_toggled)
        box.pack_start(intrusive_cb, False, False, 0)

        inter_items = autonomy.list_interactions(cur_app)
        calm_ids = [it["id"] for it in inter_items if not it.get("intrusive")]
        intr_ids = [it["id"] for it in inter_items if it.get("intrusive")]
        inter_lbl = Gtk.Label(
            label=(
                f"Auto interactions (non-intrusive): {', '.join(calm_ids) or 'none'}\n"
                f"Gated interactions (opt-in intrusive): {', '.join(intr_ids) or 'none'}"
            ),
            xalign=0.0,
        )
        inter_lbl.set_line_wrap(True)
        box.pack_start(inter_lbl, False, False, 0)

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        def _rebuild_room_rows():
            for ch in list(list_box.get_children()):
                list_box.remove(ch)
            entries = list_rooms()
            if not entries:
                list_box.pack_start(Gtk.Label(label="(no rooms yet)", xalign=0.0), False, False, 0)
            for ent in entries:
                rid = ent["app_id"]
                s = summarize_room(rid)
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                meta = (
                    f"{rid} — assets:{s['assets']} sounds:{s['sounds']} notes:{s['notes']} "
                    f"engines:{s['engines']} custom_inter:{s['custom_interactions']} hist:{s['history']}"
                )
                if s["has_rig"]:
                    meta += " [rig]"
                if s["has_mini_app"]:
                    meta += " [mini-app]"
                lbl = Gtk.Label(label=meta, xalign=0.0)
                lbl.set_ellipsize(2)
                row.pack_start(lbl, True, True, 0)
                open_b = Gtk.Button(label="Open")
                exp_b = Gtk.Button(label="Export .zip")

                def _open_this(_b, target_dir=s["room_dir"]):
                    try:
                        subprocess.Popen(
                            ["xdg-open", str(target_dir)],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                    except OSError as exc:
                        status_lbl.set_text(f"Open room failed: {exc}")

                def _export_this(_b, target_id=rid):
                    fc = Gtk.FileChooserDialog(
                        title=f"Export Room Bundle — {target_id}",
                        parent=dlg,
                        action=Gtk.FileChooserAction.SAVE,
                    )
                    fc.add_buttons(
                        Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
                        Gtk.STOCK_SAVE, Gtk.ResponseType.OK,
                    )
                    fc.set_current_name(f"{target_id}_room_bundle.zip")
                    if fc.run() == Gtk.ResponseType.OK:
                        out_p = fc.get_filename()
                        if out_p:
                            try:
                                saved = export_room_bundle(target_id, out_p)
                                status_lbl.set_text(f"Exported room bundle to {saved}")
                            except Exception as exc:
                                status_lbl.set_text(f"Export failed: {exc}")
                    fc.destroy()

                open_b.connect("clicked", _open_this)
                exp_b.connect("clicked", _export_this)
                row.pack_end(exp_b, False, False, 0)
                row.pack_end(open_b, False, False, 0)
                list_box.pack_start(row, False, False, 0)
            list_box.show_all()

        def _on_import_clicked(_b):
            fc = Gtk.FileChooserDialog(
                title="Import Room Bundle (.zip)",
                parent=dlg,
                action=Gtk.FileChooserAction.OPEN,
            )
            fc.add_buttons(
                Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
                Gtk.STOCK_OPEN, Gtk.ResponseType.OK,
            )
            flt = Gtk.FileFilter()
            flt.set_name("Room Bundle Zip (*.zip)")
            flt.add_pattern("*.zip")
            fc.add_filter(flt)
            if fc.run() == Gtk.ResponseType.OK:
                zp = fc.get_filename()
                if zp:
                    try:
                        res = import_room_bundle(zp, overwrite=False)
                        status_lbl.set_text(
                            f"Imported room '{res['app_id']}' ({res['files_extracted']} file(s)) to {res['room_dir']}"
                        )
                        _rebuild_room_rows()
                        _refresh_style_combo(state["app_id"], state.get("sprite_style") or "")
                        _refresh_mini_app_bar()
                    except Exception as exc:
                        status_lbl.set_text(f"Import failed: {exc}")
            fc.destroy()

        import_btn.connect("clicked", _on_import_clicked)
        scroll.add(list_box)
        box.pack_start(scroll, True, True, 0)
        _rebuild_room_rows()
        dlg.show_all()
        dlg.run()
        dlg.destroy()

    def _refresh_app_specific_ui():
        clean_app = state["app_id"]
        prof = get_profile(clean_app)
        is_agy = clean_app.startswith("antigravity")
        is_canvas = clean_app in CANVAS_APPS
        is_ws = state.get("ui_mode") == "workshop"
        allow_watch = is_canvas and bool(
            load_room_privacy(clean_app).get("allow_auto_watch", True)
        )
        msg_view.set_tooltip_text(
            f"Ask {prof['mascot_name']} (Enter to send · Shift+Enter for newline · Ctrl+V to paste image)"
        )

        if is_agy:
            _show_widget_tree(agy_bar)
            agy_bar_wrap.show()
        else:
            agy_bar.hide()
            agy_bar_wrap.hide()

        if clean_app.startswith("kde_"):
            _show_widget_tree(kde_bar)
            kde_bar_wrap.show()
        else:
            kde_bar.hide()
            kde_bar_wrap.hide()

        if clean_app == "gimp":
            _show_widget_tree(gimp_bar)
            gimp_bar_wrap.show()
        else:
            gimp_bar.hide()
            gimp_bar_wrap.hide()

        if clean_app == "cachyos":
            _show_widget_tree(cachyos_bar)
            cachyos_bar_wrap.show()
        else:
            cachyos_bar.hide()
            cachyos_bar_wrap.hide()

        if is_canvas or clean_app == "firefox":
            _show_widget_tree(attach_snap_check)
            _show_widget_tree(clear_snap_btn)
        else:
            attach_snap_check.set_active(False)
            attach_snap_check.hide()
            clear_snap_btn.hide()

        if allow_watch and is_ws:
            _show_widget_tree(watch_box)
        else:
            auto_watch_check.set_active(False)
            watch_box.hide()

        if is_agy:
            walkout_check.hide()
            test_walkout_btn.hide()
            auto_react_check.set_label(
                "Auto-react on live Antigravity events (turn, mode, model)"
            )
        else:
            _show_widget_tree(walkout_check)
            _show_widget_tree(test_walkout_btn)
            auto_react_check.set_label(
                "Auto-react on local heuristics (hidden layer, etc.)"
                if is_canvas
                else "Auto-react on synced app events"
            )
        _refresh_mini_app_bar()
        pmode = get_practice_mode(clean_app)
        if pmode == "hidden":
            practice_btn.hide()
        else:
            practice_btn.set_label(get_practice_mode_label(pmode))
            _show_widget_tree(practice_btn)
        if is_ws:
            _refresh_debug_interactions()
            _refresh_debug_inspector()

    def _refresh_mascot_visibility():
        dmode = str(state.get("display_mode") or "auto").strip().lower()
        is_spriteless = dmode == "spriteless"
        mascot_check.set_sensitive(not is_spriteless)
        if not is_spriteless and state["show_mascot"] and not state["walked_out"]:
            mascot_win.show_all()
            if state["show_quick_input"]:
                _show_widget_tree(quick_box)
            else:
                quick_box.hide()
            if typewriter.active:
                _show_widget_tree(bubble_box)
            elif not sm.speaking:
                bubble_box.hide()
        else:
            mascot_win.hide()

    def _load_app_room_memory(app_id):
        info = ensure_room(app_id)
        room_path_lbl.set_text(f"Room: {info['room_dir']}/")
        room_mem_buf.set_text(load_room_memory(app_id))
        emg_buf.set_text(load_emergent_persona(app_id))

    def _refresh_thread_combo(app_id, select_tid=None):
        prev_sync = state.get("syncing_ui", False)
        state["syncing_ui"] = True
        try:
            thread_combo.remove_all()
            threads = list_threads(app_id)
            target = select_tid or state.get("thread_id") or get_active_thread_id(app_id)
            valid_ids = []
            for t in threads:
                tid = t["id"]
                valid_ids.append(tid)
                gpath = t.get("group_path") or "General"
                lane = t.get("lane") or "chat"
                thread_combo.append(tid, f"[{gpath}] {t['title']} ({lane})")
            if target not in valid_ids:
                target = "main"
            thread_combo.set_active_id(target)
            state["thread_id"] = target
        finally:
            state["syncing_ui"] = prev_sync

    def _load_app_chat_history(app_id, thread_id=None):
        tid = thread_id or get_active_thread_id(app_id)
        state["thread_id"] = tid
        _refresh_thread_combo(app_id, select_tid=tid)
        chat_buf.set_text("")
        recent = load_recent_chat(app_id, limit=16, thread_id=tid)
        state["history"] = [{"role": t["role"], "text": t["text"]} for t in recent]
        if recent:
            for t in recent:
                _append_chat(t["role"], t["text"])
        else:
            prof = get_profile(app_id)
            _append_chat(prof["mascot_name"], prof["greeting"])
        rollforward_btn.set_sensitive(has_chat_rollforward(app_id, thread_id=tid))
        GLib.idle_add(_scroll_chat_to_bottom)

    def _trigger_walkout(reason_text=""):
        sound_engine.play_crash(state["app_id"])
        sm.set_mood("alert")
        sm.trigger_shake(16.0)
        prof = get_profile(state["app_id"])

        dlg = Gtk.MessageDialog(
            transient_for=chat_win,
            flags=0,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK,
            text=pick_phrase(state["app_id"], "walkout"),
        )
        dlg.set_title(f"{prof['mascot_name']} Companion")
        if reason_text:
            dlg.format_secondary_text(reason_text)
        alert_png = state["pack"]["states"].get("alert")
        if alert_png and Path(alert_png).exists():
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(alert_png), 64, 64, True)
                dlg.set_image(Gtk.Image.new_from_pixbuf(pb))
                dlg.get_image().show()
            except Exception:
                pass
        dlg.run()
        dlg.destroy()

        state["walked_out"] = True
        call_back_btn.show()
        _append_chat("System", f"{prof['mascot_name']} walked out ('Session Terminated'). Click 'Call Mascot Back' to resume.")

        if mascot_win.get_visible():
            pos_x, pos_y = mascot_win.get_position()
            steps = [0]

            def _slide():
                steps[0] += 1
                mascot_win.move(pos_x + steps[0] * 26, pos_y)
                if steps[0] >= 18:
                    mascot_win.hide()
                    mascot_win.move(pos_x, pos_y)
                    return False
                return True

            GLib.timeout_add(20, _slide)

    def _on_call_back(_btn):
        state["walked_out"] = False
        call_back_btn.hide()
        _refresh_mascot_visibility()
        _speak_in_bubble(pick_phrase(state["app_id"], "return"), mood="idle")

    def _refresh_snapshot_controls():
        snap = state["snapshots"].get(state["app_id"])
        has_snap = bool(snap)
        attach_snap_check.set_sensitive(has_snap)
        clear_snap_btn.set_sensitive(has_snap)
        kind_lbl = "Tab Screenshot" if state["app_id"] == "firefox" else "Canvas Snapshot"
        if has_snap:
            attach_snap_check.set_label(f"Attach {kind_lbl} (ready)")
        else:
            attach_snap_check.set_active(False)
            attach_snap_check.set_label(f"Attach {kind_lbl} (none)")

    def _refresh_history_view():
        lines = action_history.recent(15)
        hist_buf.set_text("\n".join(lines) if lines else "(no synced actions yet)")

    def _sync_cfg_from_ui():
        cfg["companion_general_model"] = (
            gen_model_entry.get_text().strip() or "gemma-4-31b-it"
        )
        cfg["companion_escalate_model"] = (
            esc_model_entry.get_text().strip() or "gemini-helium"
        )
        cfg["companion_mode"] = mode_combo.get_active_id() or "auto"
        cfg["companion_auto_react"] = auto_react_check.get_active()
        cfg["companion_auto_link"] = auto_link_check.get_active()
        cfg["companion_bridge_overrides"] = bridge_override_check.get_active()
        cfg["companion_auto_watch_active_bridge"] = auto_watch_bridge_check.get_active()
        cfg["companion_sound_enabled"] = sound_check.get_active()
        cfg["companion_allow_walkout"] = walkout_check.get_active()
        cfg["companion_watch_interval_s"] = int(watch_interval_spin.get_value())
        cfg["companion_watch_threshold_pct"] = float(watch_thresh_spin.get_value())
        cfg["companion_ui_mode"] = state.get("ui_mode") or "clean"
        active_pv = provider_combo.get_active_id() or "gemini"
        cfg["companion_provider"] = active_pv
        cfg["companion_thinking_level"] = thinking_combo.get_active_id() or "auto"
        cfg["companion_use_decision_router"] = decision_router_check.get_active()
        cfg["companion_decision_controls_mood"] = decision_mood_check.get_active()
        cfg["companion_autostart_kami"] = autostart_kami_check.get_active()
        cfg["companion_autolink_follow_focus"] = follow_focus_check.get_active()
        cfg["companion_max_tool_steps"] = int(max_steps_spin.get_value())
        cfg["companion_auto_continue_turns"] = int(auto_cont_spin.get_value())
        cfg["companion_use_thread_embeddings"] = thread_emb_check.get_active()
        cfg["companion_vision_optimizer"] = bool(vision_opt_check.get_active())
        cfg["companion_storage_room_dir"] = storage_dir_entry.get_text().strip()
        cfg["companion_full_access_mode"] = bool(full_access_check.get_active())
        cfg["companion_orchestrator_model"] = orch_model_entry.get_text().strip() or "gemini-4-neon"
        cfg["openai_compat_base_url"] = base_url_entry.get_text().strip() or "http://127.0.0.1:11434/v1"
        cfg.setdefault("api_keys", {})
        cfg["api_keys"][state.get("active_key_provider") or active_pv] = api_key_entry.get_text().strip()
        return cfg

    def _run_compact_chat(target_app=None, on_done=None, target_thread=None):
        aid = target_app or state["app_id"]
        tid = target_thread or (state.get("thread_id") if aid == state["app_id"] else get_active_thread_id(aid))
        cur_cfg = dict(_sync_cfg_from_ui())
        status_lbl.set_text(f"Compacting chat history for {aid} [{tid}]...")

        def _worker():
            res = compact_chat_history_with_kami(aid, cfg=cur_cfg, keep_recent=4, thread_id=tid)

            def _finish():
                if res.get("compacted"):
                    msg = (
                        f"Compacted {aid} [{tid}] chat: {res['before_turns']} -> {res['after_turns']} turns "
                        f"({res.get('mode', 'local')}, backup saved)."
                    )
                else:
                    msg = f"Chat for {aid} [{tid}] is already compact ({res['before_turns']} turns)."
                if state["app_id"] == aid and state.get("thread_id") == tid:
                    _load_app_chat_history(aid, thread_id=tid)
                    _load_app_room_memory(aid)
                status_lbl.set_text(msg)
                _speak_in_bubble(msg, mood="happy" if res.get("compacted") else "idle")
                if on_done:
                    on_done()
                return False

            GLib.idle_add(_finish)

        threading.Thread(target=_worker, daemon=True).start()

    def _execute_kami_actions(actions):
        for act in actions or ():
            atype = act.get("type")
            note = ""
            if atype == "set_ui_mode":
                _apply_ui_mode(act["mode"])
                note = f"UI mode -> {act['mode']}"
            elif atype == "switch_app":
                _switch_app(act["app_id"], sync_combo=True)
                note = f"Switched app -> {act['app_id']}"
            elif atype == "set_motion_style":
                _set_motion_style(act["motion_style"])
                note = f"Motion style -> {act['motion_style']}"
            elif atype == "set_sprite_style":
                _set_sprite_style(act["style_id"])
                note = f"Sprite style -> {act['style_id'] or 'default'}"
            elif atype == "set_sprite_fx":
                _set_sprite_fx(act["fx_id"])
                note = f"Sprite FX -> {act['fx_id']}"
            elif atype == "update_config":
                updated_cfg, summary = apply_config_update_action(_sync_cfg_from_ui(), act)
                cfg.update(updated_cfg)
                state["syncing_ui"] = True
                try:
                    pv = cfg.get("companion_provider") or "gemini"
                    provider_combo.set_active_id(pv)
                    state["active_key_provider"] = pv
                    gen_model_entry.set_text(cfg.get("companion_general_model") or "gemma-4-31b-it")
                    esc_model_entry.set_text(cfg.get("companion_escalate_model") or "gemini-helium")
                    orch_model_entry.set_text(cfg.get("companion_orchestrator_model") or "gemini-4-neon")
                    thinking_combo.set_active_id(str(cfg.get("companion_thinking_level") or "auto").lower())
                    decision_router_check.set_active(bool(cfg.get("companion_use_decision_router", False)))
                    decision_mood_check.set_active(bool(cfg.get("companion_decision_controls_mood", False)))
                    autostart_kami_check.set_active(bool(cfg.get("companion_autostart_kami", False)))
                    follow_focus_check.set_active(bool(cfg.get("companion_autolink_follow_focus", True)))
                    max_steps_spin.set_value(max(4, min(120, int(cfg.get("companion_max_tool_steps", 32) or 32))))
                    auto_cont_spin.set_value(max(0, min(3, int(cfg.get("companion_auto_continue_turns", 1)))))
                    thread_emb_check.set_active(bool(cfg.get("companion_use_thread_embeddings", False)))
                    vision_opt_check.set_active(bool(cfg.get("companion_vision_optimizer", True)))
                    base_url_entry.set_text(cfg.get("openai_compat_base_url") or "http://127.0.0.1:11434/v1")
                    api_key_entry.set_text((cfg.get("api_keys") or {}).get(pv) or "")
                    _refresh_key_lbl(pv)
                finally:
                    state["syncing_ui"] = False
                note = f"Updated config: {summary}"
            elif atype == "cleanup_memory":
                r = cleanup_room_memory_local(act["app_id"])
                if state["app_id"] == act["app_id"]:
                    _load_app_room_memory(act["app_id"])
                note = f"Cleaned {act['app_id']} memory ({r['before_bullets']} -> {r['after_bullets']} bullets)"
            elif atype == "compact_chat":
                _run_compact_chat(act["app_id"])
                note = f"Compacting chat for {act['app_id']}"
            elif atype == "add_interaction":
                req = submit_companion_request(
                    act["app_id"],
                    "new_interaction",
                    act["interaction"].get("label") or act["interaction"].get("id"),
                    payload={"interaction": act["interaction"]},
                )
                r = apply_approved_request(req["id"])
                note = r.get("message") or "Added interaction"
                _refresh_debug_interactions()
            elif atype == "open_dialog":
                dn = act["dialog"]
                if dn == "settings":
                    _open_settings_window()
                elif dn == "kami_hub":
                    _open_kami_hub_dialog()
                elif dn == "room_hub":
                    _open_room_hub_dialog()
                elif dn == "decor":
                    _open_decor_dialog()
                elif dn == "practice":
                    _open_practice_dialog()
                elif dn == "forge":
                    _open_forge_packs_dialog()
                elif dn == "companion_studio":
                    _open_companion_studio_dialog()
                elif dn == "bridge_setup":
                    _open_bridge_setup_dialog(state["app_id"])
                elif dn == "fx_motion":
                    _open_fx_motion_opts_dialog()
                note = f"Opened {dn}"
            elif atype == "submit_request":
                req = submit_companion_request(
                    act["from_app_id"],
                    act["kind"],
                    act["title"],
                    details=act.get("details", ""),
                    payload=act.get("payload"),
                )
                note = f"Logged request #{req['id']}: {req['title']}"
            if note:
                _append_chat("Kami Action", note)
                status_lbl.set_text(f"Kami executed: {note}")

    def _run_llm_turn(
        user_text,
        escalate=False,
        use_snapshot=False,
        override_snap_b64=None,
        media_attachments=None,
        force_general_model=False,
        record_user_chat=True,
        allow_memory_write=True,
    ):
        if state["busy"]:
            status_lbl.set_text("Companion is already thinking—one moment!")
            return
        cur_cfg = dict(_sync_cfg_from_ui())
        cur_app = state["app_id"]
        cur_thread = state.get("thread_id") or get_active_thread_id(cur_app)
        cur_mode = state["mode_id"]
        allow_walk = walkout_check.get_active()
        prof = get_profile(cur_app)
        app_state = state["app_states"].get(cur_app)
        if xeyes_ctx_check.get_active() and state.get("xeyes_digest"):
            app_state = dict(app_state) if isinstance(app_state, dict) else {}
            app_state["interaction_cue"] = state["xeyes_digest"]
        snap_b64 = (
            override_snap_b64
            if override_snap_b64 is not None
            else (state["snapshots"].get(cur_app) if use_snapshot else None)
        )
        vision_note = ""
        if snap_b64:
            try:
                use_vopt = bool(cur_cfg.get("companion_vision_optimizer", True))
                vopt_res = get_default_vision_session().optimize_snapshot(
                    cur_app,
                    snap_b64,
                    force_full=(not use_vopt),
                )
                if vopt_res.get("ok") and vopt_res.get("snapshot_b64"):
                    snap_b64 = vopt_res["snapshot_b64"]
                    vision_note = str(vopt_res.get("summary_note") or "")
            except Exception:
                pass
        media_list = list(media_attachments or [])
        has_media = bool(snap_b64 or media_list)
        recent_actions = action_history.recent(12)

        r_s, r_e = room_mem_buf.get_bounds()
        room_mem_txt = room_mem_buf.get_text(r_s, r_e, False).strip()
        sh_s, sh_e = shared_mem_buf.get_bounds()
        shared_mem_txt = shared_mem_buf.get_text(sh_s, sh_e, False).strip()
        cur_mem = (
            f"## Shared Hallway Memory\n{shared_mem_txt}\n\n"
            f"## Room Memory ({cur_app})\n{room_mem_txt}\n"
        )

        if record_user_chat:
            badge_line = format_media_badges(media_list)
            user_display = f"{user_text}\n{badge_line}" if badge_line else user_text
            _append_chat("You", user_display)
            state["history"].append({"role": "user", "text": user_display})
            append_chat_turn(cur_app, "You", user_display, thread_id=cur_thread)
            rollforward_btn.set_sensitive(False)
            if auto_title_check.get_active() and cur_thread != "main":
                _new_tt = maybe_autotitle_thread(
                    cur_app,
                    cur_thread,
                    user_text,
                    config=cur_cfg,
                    use_llm=False,
                    require_paid_model=bool(state.get("require_paid_model", False)),
                )
                if _new_tt:
                    _refresh_thread_combo(cur_app, select_tid=cur_thread)
                    status_lbl.set_text(f"Auto-titled thread -> '{_new_tt}'")
        state["busy"] = True
        cancel_ev = threading.Event()
        turn_journal = []
        state["cancel_event"] = cancel_ev
        _set_choices([])
        _set_msg_sensitive(False)
        attach_btn.set_sensitive(False)
        send_btn.set_sensitive(False)
        send_btn.hide()
        stop_btn.show()
        check_now_btn.set_sensitive(False)
        quick_entry.set_sensitive(False)
        quick_send_btn.set_sensitive(False)
        sm.set_mood("thinking")
        if mascot_win.get_visible() and not chat_win.get_visible():
            typewriter.stop()
            bubble_lbl.set_text("...")
            _show_widget_tree(bubble_box)
        chosen_model = (
            cur_cfg["companion_escalate_model"]
            if (state["require_paid_model"] or escalate or (has_media and not force_general_model))
            else cur_cfg["companion_general_model"]
        )
        media_note = (
            f" + {len(media_list)} media"
            if media_list
            else (" + vision" if snap_b64 else "")
        )
        status_lbl.set_text(
            f"{prof['mascot_name']} is thinking via {chosen_model}{media_note}..."
        )

        def _worker():
            def _on_tool_ev(ev):
                st_n = ev.get("step", "?")
                nm = ev.get("name", "tool")
                ok_s = "ok" if ev.get("ok") else "err"
                def _ui_tool_step():
                    status_lbl.set_text(f"{prof['mascot_name']} [{st_n}]: {nm} ({ok_s})...")
                    room_stage.notify_tool_start(nm, cur_app)
                    if room_stage.enabled:
                        canvas.queue_draw()
                    return False
                GLib.idle_add(_ui_tool_step)

            try:
                state["last_activity_ts"] = time.monotonic()
                obs_parts = []
                cur_goal_txt = load_room_goal(cur_app)
                if cur_goal_txt:
                    obs_parts.append(f"## Current Project Goal\n{cur_goal_txt}")
                if vision_note:
                    obs_parts.append(vision_note)
                obs_ctx = silent_obs.format_context_snippet(cur_app)
                if obs_ctx:
                    obs_parts.append(obs_ctx)
                waiting_sigs = drain_signals(cur_app)
                sig_ctx = format_signals_snippet(waiting_sigs)
                if sig_ctx:
                    obs_parts.append(sig_ctx)
                merged_extra_ctx = "\n\n".join(obs_parts)
                res = ask_companion(
                    user_message=user_text,
                    app_id=cur_app,
                    config=cur_cfg,
                    app_state=app_state,
                    snapshot_b64=snap_b64,
                    media_attachments=media_list,
                    escalate=escalate,
                    history=list(state["history"][:-1]) if record_user_chat else list(state["history"]),
                    memory_text=cur_mem,
                    thread_id=cur_thread,
                    mode_id=cur_mode,
                    action_history=recent_actions,
                    force_general_model=force_general_model,
                    allow_walkout=allow_walk,
                    allow_memory_write=allow_memory_write,
                    require_paid_model=state["require_paid_model"],
                    extra_context=merged_extra_ctx,
                    on_tool_event=_on_tool_ev,
                    cancel_event=cancel_ev,
                    edit_journal=turn_journal,
                )
                err = ""
            except ProviderError as exc:
                res = None
                err = str(exc)

            def _done():
                state["busy"] = False
                state["cancel_event"] = None
                room_stage.notify_tool_end()
                stop_btn.hide()
                send_btn.show()
                if turn_journal:
                    state["last_edit_journal"] = list(turn_journal)
                    state["last_redo_edit_journal"] = []
                    undo_edit_btn.set_label("Undo Edit")
                    undo_edit_btn.set_sensitive(True)
                _set_msg_sensitive(True)
                attach_btn.set_sensitive(True)
                send_btn.set_sensitive(True)
                check_now_btn.set_sensitive(True)
                quick_entry.set_sensitive(True)
                quick_send_btn.set_sensitive(True)
                if err:
                    status_lbl.set_text(f"Error: {err}")
                    _append_chat("System", f"API error: {err}")
                    sm.set_mood("alert")
                    if mascot_win.get_visible():
                        _speak_in_bubble(f"Error: {err[:120]}", mood="alert")
                    return False

                if res.get("cancelled"):
                    status_lbl.set_text("Turn cancelled.")
                    _append_chat("System", "Turn cancelled.")
                    sm.set_mood("idle")
                    return False

                meta = res["meta"]
                t_calls = meta.get("tool_calls") or []
                if t_calls:
                    t_sum = ", ".join(
                        f"{tc['name']}({'ok' if tc.get('ok') else 'err'})"
                        for tc in t_calls[:10]
                    )
                    if len(t_calls) > 10:
                        t_sum += f", +{len(t_calls) - 10} more"
                    _append_chat("Tools Used", t_sum)
                    append_chat_turn(cur_app, "Tools Used", t_sum, thread_id=cur_thread)
                tag = f"{prof['mascot_name']} · {meta['model']}"
                if meta.get("used_vision"):
                    tag += f" + {len(media_list)} media" if media_list else " + vision"
                if res.get("silent"):
                    status_lbl.set_text(f"{prof['mascot_name']} listened quietly.")
                    sm.set_mood(res.get("mood") or "idle")
                    canvas.poke_puppet(fx=12.0, fy=-40.0)
                else:
                    state["last_reply_ts"] = time.monotonic()
                    _append_chat(tag, res["text"])
                    state["history"].append({"role": prof["mascot_name"], "text": res["text"]})
                    append_chat_turn(cur_app, prof["mascot_name"], res["text"], thread_id=cur_thread)
                    _speak_reply_with_rhythm(
                        res["text"],
                        mood=res["mood"],
                        effective_mode=meta.get("effective_mode") or state["mode_id"],
                    )
                for tc in t_calls:
                    if tc.get("name") == "call_companion" and isinstance(tc.get("result"), dict):
                        gr = tc["result"]
                        if gr.get("ok") and not gr.get("silent") and gr.get("text"):
                            _append_chat(f"Guest · {gr.get('mascot_name')}", gr["text"])
                            append_chat_turn(cur_app, f"Guest · {gr.get('mascot_name')}", gr["text"], thread_id=cur_thread)
                dec_style = meta.get("decision_sprite_style")
                if dec_style is not None and state["app_id"] == cur_app:
                    _set_sprite_style(dec_style, persist=False)
                dec_trig = meta.get("decision_motion_trigger")
                if dec_trig == "spin_gaze":
                    canvas.set_look_target(0.85, -0.35)
                elif dec_trig == "happy_dance":
                    canvas.poke_puppet(fx=30.0, fy=-135.0)
                elif dec_trig == "poke":
                    canvas.poke_puppet(fx=25.0, fy=-90.0)

                if res.get("memory_note"):
                    if append_room_memory_note(cur_app, res["memory_note"]):
                        if state["app_id"] == cur_app:
                            room_mem_buf.set_text(load_room_memory(cur_app))
                if res.get("persona_note"):
                    if append_emergent_persona_note(cur_app, res["persona_note"]):
                        if state["app_id"] == cur_app:
                            emg_buf.set_text(load_emergent_persona(cur_app))

                if res.get("kami_request") and isinstance(res["kami_request"], dict) and res["kami_request"].get("title"):
                    try:
                        kr = res["kami_request"]
                        submit_companion_request(
                            from_app_id=cur_app,
                            kind=kr.get("kind") or "asset_needed",
                            title=kr["title"],
                            details=kr.get("details") or "",
                        )
                        send_signal(
                            cur_app,
                            "pepako_puppet",
                            "feature_request",
                            f"[{kr.get('kind') or 'asset_needed'}] {kr['title']}",
                        )
                        _append_chat("Kami Inbox", f"{prof['mascot_name']} requested: {kr['title']}")
                    except Exception:
                        pass

                decor_now = load_room_decor(cur_app)
                guest_pool = []
                partner_id = str(corridor_combo.get_active_id() or "").strip()
                if partner_id and partner_id != cur_app:
                    guest_pool.append(partner_id)
                for extra_pid in (decor_now.get("corridor_partners") or ()):
                    ep = str(extra_pid or "").strip()
                    if ep and ep != cur_app and ep not in guest_pool:
                        guest_pool.append(ep)
                guest_pool = guest_pool[:3]
                if guest_pool and not res.get("silent") and res.get("text"):
                    _prim_txt = res["text"]

                    def _corridor_worker():
                        try:
                            g_results = fanout_corridor_guests(
                                from_app_id=cur_app,
                                guest_ids=guest_pool,
                                user_message=user_text,
                                primary_reply=_prim_txt,
                                config=cur_cfg,
                                max_guests=3,
                            )
                        except Exception:
                            g_results = []

                        def _corridor_done():
                            silent_names = []
                            for gr in g_results:
                                if not gr.get("ok"):
                                    continue
                                if gr.get("silent"):
                                    silent_names.append(gr.get("mascot_name") or gr.get("target_app_id"))
                                elif gr.get("text"):
                                    _append_chat(f"Corridor · {gr['mascot_name']}", gr["text"])
                                    append_chat_turn(cur_app, f"Corridor · {gr['mascot_name']}", gr["text"], thread_id=cur_thread)
                            if silent_names:
                                status_lbl.set_text(f"Listened quietly in Corridor: {', '.join(silent_names)}.")
                            return False

                        GLib.idle_add(_corridor_done)

                    threading.Thread(target=_corridor_worker, daemon=True).start()

                eff_lbl = get_mode(meta.get("effective_mode", cur_mode))["label"]
                status_parts = [
                    f"Replied in {meta.get('latency_ms', 0)}ms",
                    f"mode={eff_lbl}",
                    f"mood={res['mood']}",
                    f"rag={meta.get('rag_count', 0)}",
                ]
                if meta.get("thinking_level"):
                    status_parts.append(f"think={meta['thinking_level']}")
                if meta.get("usage_summary"):
                    status_parts.append(meta["usage_summary"])
                status_lbl.set_text(" · ".join(status_parts))
                if res.get("actions"):
                    _execute_kami_actions(res["actions"])
                if res.get("choices"):
                    _set_choices(res["choices"])
                if res.get("terminate_session") and walkout_check.get_active():
                    _trigger_walkout(res["text"])
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _set_choices(choices):
        for ch in list(choices_bar.get_children()):
            choices_bar.remove(ch)
        items = list(choices or ())
        if not items:
            choices_bar.hide()
            return
        for item in items[:4]:
            lbl = str(item.get("label") or "").strip()
            cb_fn = item.get("callback")
            rep = str(item.get("reply") or lbl).strip()
            if not lbl or (not callable(cb_fn) and not rep):
                continue
            cb = Gtk.Button(label=lbl)
            if callable(cb_fn):
                cb.connect("clicked", lambda _b, fn=cb_fn: (_set_choices([]), fn()))
            else:
                cb.connect(
                    "clicked",
                    lambda _b, reply_text=rep: (
                        _set_choices([]),
                        _run_llm_turn(
                            reply_text,
                            escalate=escalate_check.get_active(),
                            use_snapshot=attach_snap_check.get_active(),
                        ),
                    ),
                )
            choices_bar.pack_start(cb, False, False, 0)
        _show_widget_tree(choices_bar)

    def _on_stop_clicked(_btn=None):
        ev = state.get("cancel_event")
        if ev is not None:
            ev.set()
            status_lbl.set_text("Cancelling active turn...")

    def _refresh_rollforward_btn():
        rollforward_btn.set_sensitive(has_chat_rollforward(state["app_id"], thread_id=state.get("thread_id")))

    def _on_rewind_clicked(_btn=None):
        res = rewind_chat_history(state["app_id"], drop_turns=2, thread_id=state.get("thread_id"))
        if res.get("rewound"):
            _load_app_chat_history(state["app_id"])
            status_lbl.set_text(
                f"Rewound {res['removed_turns']} message(s) (redo stack: {res.get('redo_depth', 1)})."
            )
        else:
            status_lbl.set_text("Nothing to rewind in this thread.")
        _refresh_rollforward_btn()

    def _on_rollforward_clicked(_btn=None):
        res = rollforward_chat_history(state["app_id"], thread_id=state.get("thread_id"))
        if res.get("rolled_forward"):
            _load_app_chat_history(state["app_id"])
            status_lbl.set_text(
                f"Rolled forward {res['restored_turns']} message(s) (remaining redo: {res.get('remaining_redo', 0)})."
            )
        else:
            status_lbl.set_text("Nothing to roll forward in this thread.")
        _refresh_rollforward_btn()

    def _on_undo_edit_clicked(_btn=None):
        journal = list(state.get("last_edit_journal") or ())
        redo_j = list(state.get("last_redo_edit_journal") or ())
        if journal:
            res = rollback_edit_snapshots(journal)
            state["last_edit_journal"] = []
            state["last_redo_edit_journal"] = list(res.get("redo_journal") or ())
            if state["last_redo_edit_journal"]:
                undo_edit_btn.set_label("Redo Edit")
                undo_edit_btn.set_sensitive(True)
            else:
                undo_edit_btn.set_sensitive(False)
            n = len(res.get("restored_files") or ())
            msg = f"Rolled back {n} file edit(s) from the last Kami turn."
        elif redo_j:
            res = rollback_edit_snapshots(redo_j)
            state["last_redo_edit_journal"] = []
            state["last_edit_journal"] = list(res.get("redo_journal") or ())
            undo_edit_btn.set_label("Undo Edit")
            undo_edit_btn.set_sensitive(bool(state["last_edit_journal"]))
            n = len(res.get("restored_files") or ())
            msg = f"Redid {n} file edit(s) from the last Kami turn."
        else:
            undo_edit_btn.set_sensitive(False)
            return
        if res.get("errors"):
            msg += f" ({len(res['errors'])} error(s))"
        status_lbl.set_text(msg)
        _append_chat("System", msg)

    def _adjust_mascot_scale(delta=0.0, reset=False):
        cur = 1.0 if reset else max(0.55, min(2.0, float(state.get("mascot_scale", 1.0)) + float(delta)))
        state["mascot_scale"] = cur
        base_w, base_h = (state["pack"] or {}).get("display_size") or (240, 240)
        target_w = max(96, int(round(base_w * cur)))
        target_h = max(96, int(round(base_h * cur)))
        canvas.set_size_request(target_w, target_h)
        mascot_win.resize(target_w, target_h)
        status_lbl.set_text(f"Mascot size: {int(round(cur * 100))}%")

    def _refresh_attach_bar():
        for child in list(attach_chips_box.get_children()):
            attach_chips_box.remove(child)
        items = state["pending_media"]
        if not items:
            attach_bar.hide()
            return
        for idx, item in enumerate(items):
            chip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
            raw_name = str(item.get("name") or "media")
            short_name = raw_name if len(raw_name) <= 22 else f"{raw_name[:19]}…"
            icon = media_kind_icon(item.get("kind"))
            sz = format_byte_size(item.get("size_bytes") or 0)
            lbl = Gtk.Label(label=f"{icon} {short_name} ({sz})")
            lbl.set_tooltip_text(
                f"{item.get('path') or raw_name}\n{item.get('mime_type')} · {sz}"
            )
            rm_btn = Gtk.Button(label="×")
            rm_btn.set_relief(Gtk.ReliefStyle.NONE)
            rm_btn.set_tooltip_text(f"Remove {raw_name}")

            def _make_rm(i):
                def _cb(_b):
                    if 0 <= i < len(state["pending_media"]):
                        removed = state["pending_media"].pop(i)
                        _refresh_attach_bar()
                        status_lbl.set_text(f"Removed attachment: {removed.get('name', 'media')}")
                return _cb

            rm_btn.connect("clicked", _make_rm(idx))
            chip.pack_start(lbl, False, False, 2)
            chip.pack_start(rm_btn, False, False, 0)
            attach_chips_box.pack_start(chip, False, False, 0)
        attach_clear_btn.set_visible(len(items) > 1)
        _show_widget_tree(attach_bar)
        if len(items) <= 1:
            attach_clear_btn.hide()

    def _clear_pending_media(_btn=None):
        state["pending_media"].clear()
        _refresh_attach_bar()
        status_lbl.set_text("Cleared media attachments.")

    def _add_media_item(item):
        if len(state["pending_media"]) >= MAX_ATTACHMENTS_PER_TURN:
            raise MediaAttachmentError(
                f"Maximum {MAX_ATTACHMENTS_PER_TURN} attachments per message reached."
            )
        cur_total = sum(int(x.get("size_bytes") or 0) for x in state["pending_media"])
        new_sz = int(item.get("size_bytes") or 0)
        if cur_total + new_sz > MAX_TOTAL_MEDIA_BYTES:
            raise MediaAttachmentError(
                f"Total attachment size exceeds {format_byte_size(MAX_TOTAL_MEDIA_BYTES)} limit."
            )
        state["pending_media"].append(item)
        _refresh_attach_bar()

    def _attach_media_paths(paths):
        added = []
        errors = []
        for p in paths or []:
            try:
                item = load_media_file(p)
                _add_media_item(item)
                added.append(item["name"])
            except MediaAttachmentError as exc:
                errors.append(str(exc))
        if added and not errors:
            status_lbl.set_text(f"Attached: {', '.join(added)}")
        elif added and errors:
            status_lbl.set_text(f"Attached {', '.join(added)}; skipped: {errors[0]}")
        elif errors:
            status_lbl.set_text(f"Attach failed: {errors[0]}")
        return bool(added)

    def _on_attach_media(_btn=None):
        if state["busy"]:
            return
        dlg = Gtk.FileChooserDialog(
            title="Attach Media (Image, Audio, Video, or PDF)",
            parent=chat_win,
            action=Gtk.FileChooserAction.OPEN,
        )
        dlg.add_buttons(
            Gtk.STOCK_CANCEL,
            Gtk.ResponseType.CANCEL,
            "Attach",
            Gtk.ResponseType.OK,
        )
        dlg.set_select_multiple(True)

        def _add_ext_filter(title, ext_map):
            flt = Gtk.FileFilter()
            flt.set_name(title)
            for ext in sorted(ext_map.keys()):
                flt.add_pattern(f"*{ext}")
                flt.add_pattern(f"*{ext.upper()}")
            dlg.add_filter(flt)

        _add_ext_filter("Supported Media (Image, Audio, Video, PDF)", SUPPORTED_MIME_MAP)
        _add_ext_filter("Images (PNG, JPG, WEBP, GIF, BMP)", IMAGE_MIME_MAP)
        _add_ext_filter("Audio (MP3, WAV, OGG, FLAC, M4A, AAC)", AUDIO_MIME_MAP)
        _add_ext_filter("Video (MP4, WEBM, MOV, MKV, AVI)", VIDEO_MIME_MAP)
        all_flt = Gtk.FileFilter()
        all_flt.set_name("All Files")
        all_flt.add_pattern("*")
        dlg.add_filter(all_flt)

        resp = dlg.run()
        chosen = list(dlg.get_filenames() or []) if resp == Gtk.ResponseType.OK else []
        dlg.destroy()
        if chosen:
            _attach_media_paths(chosen)

    def _try_paste_clipboard_media():
        try:
            clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            if clipboard.wait_is_image_available():
                pixbuf = clipboard.wait_for_image()
                if pixbuf is not None:
                    ok, png_bytes = pixbuf.save_to_bufferv("png", [], [])
                    if ok and png_bytes:
                        state["clipboard_seq"] = int(state.get("clipboard_seq") or 0) + 1
                        fname = f"clipboard_{state['clipboard_seq']}.png"
                        item = load_media_bytes(
                            bytes(png_bytes),
                            name=fname,
                            mime_type="image/png",
                        )
                        _add_media_item(item)
                        status_lbl.set_text(
                            f"Pasted image: {fname} ({format_byte_size(item['size_bytes'])})"
                        )
                        return True
            if clipboard.wait_is_uris_available():
                uris = clipboard.wait_for_uris()
                media_paths = [
                    p for p in parse_file_uris(uris)
                    if Path(p).suffix.lower() in SUPPORTED_MIME_MAP
                ]
                if media_paths:
                    _attach_media_paths(media_paths)
                    return True
        except MediaAttachmentError as exc:
            status_lbl.set_text(f"Paste failed: {exc}")
            return True
        except Exception:
            pass
        return False

    def _on_media_drag_data_received(_widget, _drag_ctx, _x, _y, selection, _info, _time):
        uris = selection.get_uris() if selection else []
        paths = parse_file_uris(uris)
        if paths:
            _attach_media_paths(paths)

    def _speak_reply_with_rhythm(text, mood="idle", effective_mode="buddy"):
        old_tid = state.get("beat2_timer_id")
        if old_tid:
            try:
                GLib.source_remove(old_tid)
            except Exception:
                pass
            state["beat2_timer_id"] = None
        state["beat_seq"] = int(state.get("beat_seq") or 0) + 1
        my_seq = state["beat_seq"]
        if two_beat_check.get_active():
            b1, b2, delay_ms = split_two_beat_reply(text, mode=effective_mode)
            if b2 and delay_ms > 0:
                _speak_in_bubble(b1, mood=mood)

                def _fire_beat2():
                    state["beat2_timer_id"] = None
                    if state.get("beat_seq") == my_seq and not state["busy"]:
                        _speak_in_bubble(b2, mood=mood)
                    return False

                state["beat2_timer_id"] = GLib.timeout_add(int(delay_ms), _fire_beat2)
                return
        _speak_in_bubble(text, mood=mood)

    def _trigger_micro_reaction(rx):
        if not isinstance(rx, dict):
            return
        if rx.get("silent_note"):
            silent_obs.add(state["app_id"], rx["silent_note"])
        if rx.get("is_transition_boundary"):
            proactive_ctrl.note_transition_boundary(rx.get("kind") or "bridge_boundary")
        if not micro_rx_check.get_active():
            return
        if proactive_ctrl.hold_enabled or state["busy"] or sm.speaking or typewriter.active:
            return
        sm.set_mood(rx.get("mood") or "idle")
        trig = rx.get("motion_trigger") or ""
        if trig == "spin_gaze":
            canvas.set_look_target(0.85, -0.35)
        elif trig == "happy_dance":
            canvas.poke_puppet(fx=24.0, fy=-110.0)
        elif trig == "poke":
            canvas.poke_puppet(fx=18.0, fy=-75.0)
        if rx.get("particle") and hasattr(canvas, "spawn_particles"):
            try:
                canvas.spawn_particles(rx["particle"])
            except Exception:
                pass
        if rx.get("play_blip") and sound_engine.enabled:
            try:
                sound_engine.play_blip(state["app_id"])
            except Exception:
                pass

    def _flush_debounced_send():
        state["debounce_timer_id"] = None
        if state["busy"] or not debounce_buf.has_pending():
            return False
        merged_txt, merged_media = debounce_buf.flush()
        if not merged_txt and not merged_media:
            return False
        _run_llm_turn(
            merged_txt or "Check out the attached media.",
            escalate=escalate_check.get_active(),
            use_snapshot=attach_snap_check.get_active(),
            media_attachments=merged_media,
        )
        return False

    def _reschedule_debounce_if_pending():
        if not debounce_buf.has_pending():
            return
        old_id = state.get("debounce_timer_id")
        if old_id:
            try:
                GLib.source_remove(old_id)
            except Exception:
                pass
        state["debounce_timer_id"] = GLib.timeout_add(debounce_buf.delay_ms, _flush_debounced_send)

    def _on_send(*_args):
        if state["busy"]:
            status_lbl.set_text("Companion is already thinking—one moment!")
            return
        text = _get_msg_text().strip()
        pending_media = list(state["pending_media"])
        if not text and not pending_media:
            return
        _clear_msg_text()
        if pending_media:
            state["pending_media"].clear()
            _refresh_attach_bar()
        if text.lower() in ("/compact", "/compact chat") and not pending_media:
            _run_compact_chat(state["app_id"], target_thread=state.get("thread_id"))
            return
        if not text and pending_media:
            text = "Check out the attached media."
        if debounce_toggle.get_active():
            cnt = debounce_buf.enqueue(text, pending_media)
            _reschedule_debounce_if_pending()
            status_lbl.set_text(f"Queued {cnt} line(s) — sending in 1.8s (keep typing to combine)...")
            return
        _run_llm_turn(
            text,
            escalate=escalate_check.get_active(),
            use_snapshot=attach_snap_check.get_active(),
            media_attachments=pending_media,
        )

    def _on_msg_key_press(_widget, event):
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            mods = event.state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK)
            if not mods:
                _on_send()
                return True
        if event.keyval in (Gdk.KEY_v, Gdk.KEY_V):
            has_ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
            has_other = bool(
                event.state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.MOD1_MASK)
            )
            if has_ctrl and not has_other:
                if _try_paste_clipboard_media():
                    return True
        return False

    def _on_thread_changed(_combo):
        if state["syncing_ui"]:
            return
        tid = thread_combo.get_active_id() or "main"
        try:
            set_active_thread(state["app_id"], tid)
        except Exception:
            return
        _load_app_chat_history(state["app_id"], thread_id=tid)
        status_lbl.set_text(f"Switched thread to '{tid}'.")

    def _open_new_thread_dialog(_btn=None):
        dlg = Gtk.Dialog(title=f"New Thread — {state['app_id']}", transient_for=chat_win, flags=0)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Create", Gtk.ResponseType.OK)
        box = dlg.get_content_area()
        box.set_border_width(10)
        box.set_spacing(8)
        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        title_ent = Gtk.Entry()
        title_ent.set_placeholder_text("e.g. Memory Architecture")
        title_ent.set_hexpand(True)
        grp_combo = Gtk.ComboBoxText()
        for g in list_groups(state["app_id"]):
            grp_combo.append(g["id"], g["group_path"])
        grp_combo.set_active_id("root")
        lane_combo = Gtk.ComboBoxText()
        for ln in VALID_LANES:
            lane_combo.append(ln, ln.title())
        lane_combo.set_active_id("chat")
        grid.attach(Gtk.Label(label="Title:", xalign=1.0), 0, 0, 1, 1)
        grid.attach(title_ent, 1, 0, 1, 1)
        grid.attach(Gtk.Label(label="Group:", xalign=1.0), 0, 1, 1, 1)
        grid.attach(grp_combo, 1, 1, 1, 1)
        grid.attach(Gtk.Label(label="Lane:", xalign=1.0), 0, 2, 1, 1)
        grid.attach(lane_combo, 1, 2, 1, 1)
        box.pack_start(grid, True, True, 0)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            t_title = title_ent.get_text().strip() or "New Thread"
            created = create_thread(
                state["app_id"],
                t_title,
                group_id=grp_combo.get_active_id() or "root",
                lane=lane_combo.get_active_id() or "chat",
                activate=True,
            )
            _load_app_chat_history(state["app_id"], thread_id=created["id"])
            status_lbl.set_text(f"Created thread '{created['title']}' in {created['group_path']}.")
        dlg.destroy()

    def _open_threads_dialog(_btn=None):
        dlg = Gtk.Dialog(title=f"Groups, Medium-Term Memory & Recall — {state['app_id']}", transient_for=chat_win, flags=0)
        dlg.set_default_size(680, 480)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)
        area = dlg.get_content_area()
        area.set_border_width(8)
        nb = Gtk.Notebook()
        dlg_status = Gtk.Label(xalign=0.0)

        # Tab 1: Threads & Group Tree
        t1 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        t1.set_border_width(8)
        g_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        g_name_ent = Gtk.Entry()
        g_name_ent.set_placeholder_text("New group name (e.g. Dev)")
        g_name_ent.set_hexpand(True)
        g_parent_combo = Gtk.ComboBoxText()
        g_add_btn = Gtk.Button(label="Create Group")
        g_row.pack_start(g_name_ent, True, True, 0)
        g_row.pack_start(Gtk.Label(label="under"), False, False, 0)
        g_row.pack_start(g_parent_combo, False, False, 0)
        g_row.pack_start(g_add_btn, False, False, 0)
        t1.pack_start(g_row, False, False, 0)

        th_scroll = Gtk.ScrolledWindow()
        th_scroll.set_vexpand(True)
        th_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        th_scroll.add(th_list)
        t1.pack_start(th_scroll, True, True, 0)

        s_grp_combo = Gtk.ComboBoxText()

        def _refresh_groups_ui():
            groups = list_groups(state["app_id"])
            prev_p = g_parent_combo.get_active_id() or "root"
            g_parent_combo.remove_all()
            s_grp_combo.remove_all()
            s_grp_combo.append("", "(All Groups)")
            for g in groups:
                g_parent_combo.append(g["id"], g["group_path"])
                s_grp_combo.append(g["id"], g["group_path"])
            g_parent_combo.set_active_id(prev_p if any(g["id"] == prev_p for g in groups) else "root")
            s_grp_combo.set_active_id("")

            for ch in th_list.get_children():
                th_list.remove(ch)
            for th in list_threads(state["app_id"]):
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                lbl = Gtk.Label(
                    label=f"[{th['group_path']}] {th['title']} ({th['lane']}, {th['turn_count']} turns)",
                    xalign=0.0,
                )
                lbl.set_hexpand(True)
                mv_combo = Gtk.ComboBoxText()
                for g in groups:
                    mv_combo.append(g["id"], g["group_path"])
                mv_combo.set_active_id(th["group_id"])
                mv_btn = Gtk.Button(label="Move")
                open_btn = Gtk.Button(label="Open")
                tid_val = th["id"]
                mv_btn.connect(
                    "clicked",
                    lambda _b, tid=tid_val, mc=mv_combo: (
                        move_thread_to_group(state["app_id"], tid, mc.get_active_id() or "root"),
                        _refresh_groups_ui(),
                        _refresh_thread_combo(state["app_id"], select_tid=state.get("thread_id")),
                        dlg_status.set_text(f"Moved thread '{tid}'."),
                    ),
                )
                open_btn.connect(
                    "clicked",
                    lambda _b, tid=tid_val: (
                        set_active_thread(state["app_id"], tid),
                        _load_app_chat_history(state["app_id"], thread_id=tid),
                        dlg_status.set_text(f"Opened thread '{tid}'."),
                    ),
                )
                row.pack_start(lbl, True, True, 0)
                row.pack_start(mv_combo, False, False, 0)
                row.pack_start(mv_btn, False, False, 0)
                row.pack_start(open_btn, False, False, 0)
                th_list.pack_start(row, False, False, 0)
            th_list.show_all()

        def _on_add_group(_b):
            nm = g_name_ent.get_text().strip()
            if not nm:
                dlg_status.set_text("Enter a group name first.")
                return
            g = create_group(state["app_id"], nm, parent_id=g_parent_combo.get_active_id() or "root")
            g_name_ent.set_text("")
            _refresh_groups_ui()
            dlg_status.set_text(f"Created group '{g['group_path']}'.")

        g_add_btn.connect("clicked", _on_add_group)
        nb.append_page(t1, Gtk.Label(label="Threads & Groups"))

        # Tab 2: Medium-Term Memory
        t2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        t2.set_border_width(8)
        t2.pack_start(
            Gtk.Label(
                label="Working context injected right under Persistent User Memory (keeps static system prompt cache-warm):",
                xalign=0.0,
                wrap=True,
            ),
            False,
            False,
            0,
        )
        med_scroll = Gtk.ScrolledWindow()
        med_scroll.set_vexpand(True)
        med_view = Gtk.TextView()
        med_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        med_buf = med_view.get_buffer()
        med_buf.set_text(load_room_medium_term_memory(state["app_id"]))
        med_scroll.add(med_view)
        t2.pack_start(med_scroll, True, True, 0)
        med_save_btn = Gtk.Button(label="Save Medium-Term Memory")

        def _on_save_med(_b):
            ms, me = med_buf.get_bounds()
            p = save_room_medium_term_memory(state["app_id"], med_buf.get_text(ms, me, False))
            dlg_status.set_text(f"Saved {p.name}.")

        med_save_btn.connect("clicked", _on_save_med)
        t2.pack_start(med_save_btn, False, False, 0)
        nb.append_page(t2, Gtk.Label(label="Medium-Term Memory"))

        # Tab 3: Cross-Thread Search
        t3 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        t3.set_border_width(8)
        s_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        s_ent = Gtk.Entry()
        s_ent.set_placeholder_text("Search past threads...")
        s_ent.set_hexpand(True)
        s_all_cb = Gtk.CheckButton(label="All Rooms")
        s_emb_cb = Gtk.CheckButton(label="Embeddings")
        s_emb_cb.set_active(thread_emb_check.get_active())
        s_go_btn = Gtk.Button(label="Search")
        s_row.pack_start(s_ent, True, True, 0)
        s_row.pack_start(s_grp_combo, False, False, 0)
        s_row.pack_start(s_all_cb, False, False, 0)
        s_row.pack_start(s_emb_cb, False, False, 0)
        s_row.pack_start(s_go_btn, False, False, 0)
        t3.pack_start(s_row, False, False, 0)
        res_scroll = Gtk.ScrolledWindow()
        res_scroll.set_vexpand(True)
        res_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        res_scroll.add(res_list)
        t3.pack_start(res_scroll, True, True, 0)

        def _do_search(_b=None):
            q = s_ent.get_text().strip()
            if not q:
                dlg_status.set_text("Enter a search query.")
                return
            for ch in res_list.get_children():
                res_list.remove(ch)
            cur_cfg = dict(_sync_cfg_from_ui())
            want_all = s_all_cb.get_active()
            want_emb = s_emb_cb.get_active()
            gid_filter = s_grp_combo.get_active_id() or None
            dlg_status.set_text("Searching threads...")

            def _sw():
                hits = search_threads(
                    query=q,
                    app_id=state["app_id"],
                    group_id=(None if want_all else gid_filter),
                    all_rooms=want_all,
                    use_embeddings=want_emb,
                    cfg=cur_cfg,
                    top_k=10,
                )

                def _show():
                    for h in hits:
                        hrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                        hlbl = Gtk.Label(
                            label=f"[{h['app_id']}/{h['group_path']}] {h['thread_title']} ({h['role']}, {h['method']} {h['score']}): {h['snippet']}",
                            xalign=0.0,
                            wrap=True,
                        )
                        hlbl.set_hexpand(True)
                        jbtn = Gtk.Button(label="Jump")

                        def _jump(_jb, ra=h["app_id"], rt=h["thread_id"]):
                            set_active_thread(ra, rt)
                            if state["app_id"] != ra:
                                _switch_app(ra, sync_combo=True)
                            else:
                                _load_app_chat_history(ra, thread_id=rt)
                            dlg.destroy()

                        jbtn.connect("clicked", _jump)
                        hrow.pack_start(hlbl, True, True, 0)
                        hrow.pack_end(jbtn, False, False, 0)
                        res_list.pack_start(hrow, False, False, 0)
                    res_list.show_all()
                    dlg_status.set_text(f"Found {len(hits)} match(es).")
                    return False

                GLib.idle_add(_show)

            threading.Thread(target=_sw, daemon=True).start()

        s_go_btn.connect("clicked", _do_search)
        s_ent.connect("activate", _do_search)
        nb.append_page(t3, Gtk.Label(label="Cross-Thread Search"))

        _refresh_groups_ui()
        area.pack_start(nb, True, True, 0)
        area.pack_start(dlg_status, False, False, 0)
        dlg.show_all()
        dlg.run()
        dlg.destroy()

    def _on_quick_send(*_args):
        text = quick_entry.get_text().strip()
        if not text or state["busy"]:
            return
        quick_entry.set_text("")
        if text.lower() in ("/compact", "/compact chat"):
            _run_compact_chat(state["app_id"])
            return
        _run_llm_turn(
            text,
            escalate=escalate_check.get_active(),
            use_snapshot=attach_snap_check.get_active(),
        )

    def _switch_app(app_id, sync_combo=True):
        prev_app = state.get("app_id")
        clean_app = get_profile(app_id)["app_id"]
        if prev_app and prev_app != clean_app:
            silent_obs.add(clean_app, f"User just switched over from {prev_app}")
            proactive_ctrl.note_transition_boundary("app_switch")
            try:
                post_passing_handoff(prev_app, clean_app, prev_state=state["app_states"].get(prev_app))
            except Exception:
                pass
        state["app_id"] = clean_app
        prof = get_profile(clean_app)
        if sync_combo:
            state["syncing_ui"] = True
            app_combo.set_active_id(clean_app)
            state["syncing_ui"] = False
        _update_picker_button_label(clean_app)
        decor = load_room_decor(clean_app)
        desired_style = str(decor.get("sprite_style") or "")
        style_dir = resolve_character_style_dir(clean_app, desired_style)
        used_fallback_avatar = False
        target_dir = style_dir
        if not target_dir and default_pack_dir.is_dir():
            target_dir = default_pack_dir
            used_fallback_avatar = True
        if target_dir:
            try:
                new_pack = load_character_pack(target_dir, auto_create_starter=False)
                state["pack"] = new_pack
                canvas.reload_pack(new_pack)
            except Exception:
                pass
        mascot_win.set_title(f"{prof['mascot_name']} Companion")
        quick_entry.set_placeholder_text(f"Ask {prof['mascot_name']}...")
        state["last_mascot_h"] = None
        state["roam_synced"] = False
        mascot_win.resize(1, 1)
        _load_app_room_memory(clean_app)
        _load_app_chat_history(clean_app)
        _sync_voice_ui_from_room(clean_app)
        _sync_room_privacy_ui(clean_app)
        _refresh_app_specific_ui()
        _refresh_mascot_visibility()
        _refresh_snapshot_controls()
        if clean_app == "antigravity_tan" and state.get("agy_plugins") is None:
            _prefetch_agy_plugins_silent()
        if clean_app.startswith("kde_") and state.get("kameleon_profiles") is None:
            _prefetch_kameleon_silent()
        if clean_app.startswith("kde_") and mascot_win.get_visible():
            _speak_in_bubble(prof["greeting"], mood="happy")
        _auto_sync_bridge_watcher(clean_app)
        status_msg = f"Switched to {prof['display_name']} ({prof['mascot_name']})."
        if used_fallback_avatar:
            status_msg += " (using fallback avatar — install pack in Companion Forge & Packs)"
        status_lbl.set_text(status_msg)

    def _on_app_changed(_combo):
        if state["syncing_ui"]:
            return
        app_id = app_combo.get_active_id() or "gimp"
        app_linker.note_manual_switch(app_id)
        _switch_app(app_id, sync_combo=False)

    def _on_mascot_toggled(cb):
        state["show_mascot"] = cb.get_active()
        _refresh_mascot_visibility()

    def _on_save_cfg(_btn):
        path = save_config(_sync_cfg_from_ui())
        _save_voice_decor()
        _refresh_key_lbl()
        msg = f"Saved settings to {path}"
        status_lbl.set_text(msg)
        settings_status_lbl.set_text(msg)

    def _on_save_mem(_btn):
        r_it, r_end = room_mem_buf.get_bounds()
        room_path = save_room_memory(
            state["app_id"], room_mem_buf.get_text(r_it, r_end, False)
        )
        s_it, s_end = shared_mem_buf.get_bounds()
        shared_path = save_shared_memory(shared_mem_buf.get_text(s_it, s_end, False))
        msg = f"Saved room memory ({room_path.parent.name}/memory.md) & {shared_path.name}"
        status_lbl.set_text(msg)
        settings_status_lbl.set_text(msg)

    def _on_open_room(_btn):
        info = ensure_room(state["app_id"])
        try:
            subprocess.Popen(
                ["xdg-open", str(info["room_dir"])],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            status_lbl.set_text(f"Opened room folder: {info['room_dir']}")
        except OSError as exc:
            status_lbl.set_text(f"Room folder: {info['room_dir']} (xdg-open failed: {exc})")

    def _on_copy_sprites_to_room(_btn):
        src_dir = (state.get("pack") or {}).get("pack_dir")
        if not src_dir:
            status_lbl.set_text("No active sprite pack loaded to copy.")
            return
        try:
            dst_dir = copy_pack_assets_to_room(state["app_id"], src_dir)
            _refresh_style_combo(state["app_id"], "room:assets")
            _set_sprite_style("room:assets")
            status_lbl.set_text(f"Copied sprites into room assets: {dst_dir}")
        except Exception as exc:
            status_lbl.set_text(f"Copy to room assets failed: {exc}")

    def _on_test_voice(_btn, mood="happy"):
        cur_app = state["app_id"]
        if not sound_engine.enabled:
            status_lbl.set_text("Sound Blips is unchecked — enable it to hear Test Voice.")
            return
        sample_line = "Hey! Want to check the values or try a weird filter?"
        if mascot_win.get_visible():
            _speak_in_bubble(sample_line, mood=mood)
            status_lbl.set_text(
                f"Speaking typewriter test [{state['voice_mode']}, mood={mood}, stride={state['voice_stride']}] for {cur_app}."
            )
            return

        # Chat-only fallback when mascot window is hidden
        raw_opts = _voice_opts_from_state()
        res_mode, res_opts = resolve_voice_for_mood(state["voice_mode"], raw_opts, mood=mood)
        eff_mode = _effective_sentence_mode(cur_app, res_mode)
        if eff_mode:
            api_key = get_api_key(cfg, "gemini") if eff_mode == "gemini_tts" else ""
            if eff_mode == "gemini_tts" and not api_key:
                status_lbl.set_text("Gemini TTS needs a Gemini API key in Settings.")
                return
            status_lbl.set_text(f"Rendering {cur_app} [{eff_mode}, mood={mood}]...")

            def _chat_eng_worker():
                try:
                    ok, dur_s, _path, lbl = sound_engine.play_sentence(
                        cur_app,
                        sample_line,
                        voice_mode=eff_mode,
                        animalese_bank=state["animalese_bank"],
                        voice_opts=res_opts,
                        api_key=api_key,
                        mood=mood,
                    )
                    GLib.idle_add(
                        lambda: (
                            status_lbl.set_text(
                                f"Playing {cur_app} [{eff_mode}:{lbl}] ({dur_s:.2f}s)"
                                if ok
                                else f"No audio player ({sound_engine.get_player_name()})"
                            ),
                            False,
                        )[1]
                    )
                except Exception as exc:
                    err_s = str(exc)[:90]
                    GLib.idle_add(lambda: (status_lbl.set_text(f"Voice engine '{eff_mode}' error: {err_s}"), False)[1])

            threading.Thread(target=_chat_eng_worker, daemon=True).start()
            return
        sample_chars = [c for c in sample_line if c.isalnum()][:: state["voice_stride"]][:8]
        idx_ref = [0]

        def _next_char():
            if idx_ref[0] >= len(sample_chars):
                return False
            ch = sample_chars[idx_ref[0]]
            idx_ref[0] += 1
            sound_engine.play_speech_char(
                cur_app,
                ch,
                inflection="question" if idx_ref[0] > 4 else "statement",
                voice_mode=state["voice_mode"],
                animalese_bank=state["animalese_bank"],
                bypass_rate_limit=True,
            )
            return idx_ref[0] < len(sample_chars)

        _next_char()
        GLib.timeout_add(75, _next_char)
        status_lbl.set_text(f"Playing {cur_app} [{state['voice_mode']}] cadence test.")

    def _update_agy_live_state():
        prev_live = state["app_states"].get("antigravity_tan")
        has_hook = isinstance(prev_live, dict) and prev_live.get("source") == "antigravity_hook"
        summary = format_agy_live_state(
            usage=state.get("agy_usage"),
            plugins=state.get("agy_plugins"),
            live_hook=prev_live if has_hook else None,
        )
        if has_hook:
            updated = dict(prev_live)
            updated["summary"] = summary
            state["app_states"]["antigravity_tan"] = updated
            state["app_states"]["antigravity"] = {**updated, "app": "antigravity"}
        elif summary:
            base = {
                "app": "antigravity_tan",
                "image_name": "Antigravity CLI",
                "summary": summary,
            }
            state["app_states"]["antigravity_tan"] = base
            state["app_states"]["antigravity"] = {**base, "app": "antigravity"}

    def _prefetch_agy_plugins_silent():
        if not _HAS_AGY_TOOLS or fetch_agy_plugins is None:
            return
        def _worker():
            res = fetch_agy_plugins()

            def _done():
                if res.get("ok"):
                    state["agy_plugins"] = res
                    _update_agy_live_state()
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    # --- KDE / Kameleon Kompanion Tooling ---
    def _update_kameleon_live_state():
        summary = format_kameleon_live_state(
            profiles=state.get("kameleon_profiles"),
            doctor=state.get("kameleon_doctor"),
            kde_context=state.get("kameleon_kde_context"),
        )
        if not summary:
            return
        for kde_id in ("kde_kori", "kde_konqi", "kde_katie"):
            state["app_states"][kde_id] = {
                "app": kde_id,
                "image_name": "Kameleon CLI",
                "summary": summary,
            }

    def _prefetch_kameleon_silent():
        if not _HAS_KAMELEON_TOOLS or fetch_kameleon_profiles is None:
            return
        def _worker():
            res = fetch_kameleon_profiles()
            kctx = fetch_kameleon_kde_context() if fetch_kameleon_kde_context is not None else None

            def _done():
                updated = False
                if res.get("ok"):
                    state["kameleon_profiles"] = res
                    updated = True
                if isinstance(kctx, dict) and kctx.get("ok"):
                    state["kameleon_kde_context"] = kctx
                    updated = True
                if updated:
                    _update_kameleon_live_state()
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_kde_list_profiles(*_args):
        status_lbl.set_text("Listing Kameleon profiles...")

        def _worker():
            res = fetch_kameleon_profiles()

            def _done():
                state["kameleon_profiles"] = res
                _update_kameleon_live_state()
                msg = res.get("summary") or "Could not list Kameleon profiles."
                _append_chat("kameleon", msg)
                if mascot_win.get_visible():
                    _speak_in_bubble(msg, mood="happy" if res.get("ok") else "alert")
                status_lbl.set_text(msg)
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_kde_doctor(*_args):
        status_lbl.set_text("Running Kameleon doctor-report...")

        def _worker():
            res = fetch_kameleon_doctor()
            kctx = fetch_kameleon_kde_context() if fetch_kameleon_kde_context is not None else None

            def _done():
                state["kameleon_doctor"] = res
                if isinstance(kctx, dict) and kctx.get("ok"):
                    state["kameleon_kde_context"] = kctx
                _update_kameleon_live_state()
                warns = int(res.get("warning_count") or 0)
                mood = "alert" if (not res.get("ok") or warns > 0) else "happy"
                msg = res.get("summary") or "Doctor report unavailable."
                _append_chat("kameleon doctor", msg)
                if mascot_win.get_visible():
                    _speak_in_bubble(msg, mood=mood)
                status_lbl.set_text(msg)
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_kde_save_profile(*_args):
        dlg = Gtk.Dialog(
            title="Save Live KDE Desktop as Kameleon Profile",
            transient_for=chat_win if chat_win.get_visible() else None,
            flags=Gtk.DialogFlags.MODAL,
        )
        dlg.add_buttons(
            Gtk.STOCK_CANCEL,
            Gtk.ResponseType.CANCEL,
            "Save Profile",
            Gtk.ResponseType.OK,
        )
        area = dlg.get_content_area()
        area.set_border_width(10)
        area.set_spacing(8)
        area.pack_start(Gtk.Label(label="Profile name:", xalign=0.0), False, False, 0)
        name_ent = Gtk.Entry()
        name_ent.set_placeholder_text("e.g. Haiku Kori Night")
        area.pack_start(name_ent, False, False, 0)
        dlg.show_all()
        resp = dlg.run()
        chosen_name = name_ent.get_text().strip()
        dlg.destroy()
        if resp != Gtk.ResponseType.OK or not chosen_name:
            return
        status_lbl.set_text(f"Saving live desktop as '{chosen_name}'...")

        def _worker():
            res = save_kameleon_profile(chosen_name)

            def _done():
                msg = res.get("summary") or "Save finished."
                _append_chat("kameleon save", msg)
                if mascot_win.get_visible():
                    _speak_in_bubble(msg, mood="happy" if res.get("ok") else "alert")
                status_lbl.set_text(msg)
                if res.get("ok"):
                    _prefetch_kameleon_silent()
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_kde_apply_profile(*_args):
        cached = state.get("kameleon_profiles")
        if not (isinstance(cached, dict) and cached.get("ok") and cached.get("profiles")):
            cached = fetch_kameleon_profiles()
            state["kameleon_profiles"] = cached
            _update_kameleon_live_state()
        plist = (cached.get("profiles") or []) if isinstance(cached, dict) else []
        if not plist:
            msg = (cached.get("summary") if isinstance(cached, dict) else None) or "No saved Kameleon profiles found."
            _append_chat("kameleon", msg)
            status_lbl.set_text(msg)
            return

        dlg = Gtk.Dialog(
            title="Apply Kameleon Profile",
            transient_for=chat_win if chat_win.get_visible() else None,
            flags=Gtk.DialogFlags.MODAL,
        )
        dlg.add_buttons(
            Gtk.STOCK_CANCEL,
            Gtk.ResponseType.CANCEL,
            "Apply",
            Gtk.ResponseType.OK,
        )
        area = dlg.get_content_area()
        area.set_border_width(10)
        area.set_spacing(8)
        combo = Gtk.ComboBoxText()
        for p in plist:
            slug = str(p.get("slug") or "")
            label = f"{p.get('name') or slug} ({slug})"
            combo.append(slug, label)
        combo.set_active(0)
        dry_cb = Gtk.CheckButton(label="Dry-run preview only (do not modify desktop)")
        dry_cb.set_active(True)
        area.pack_start(Gtk.Label(label="Choose profile:", xalign=0.0), False, False, 0)
        area.pack_start(combo, False, False, 0)
        area.pack_start(dry_cb, False, False, 0)
        dlg.show_all()
        resp = dlg.run()
        chosen_slug = combo.get_active_id() or ""
        dry_only = dry_cb.get_active()
        dlg.destroy()
        if resp != Gtk.ResponseType.OK or not chosen_slug:
            return
        status_lbl.set_text(
            f"{'Dry-running' if dry_only else 'Applying'} Kameleon profile '{chosen_slug}'..."
        )

        def _worker():
            res = load_kameleon_profile(chosen_slug, dry_run=dry_only)

            def _done():
                msg = res.get("summary") or "Load finished."
                _append_chat("kameleon load", msg)
                if mascot_win.get_visible():
                    _speak_in_bubble(msg, mood="happy" if res.get("ok") else "alert")
                status_lbl.set_text(msg)
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_kde_rollback(*_args):
        status_lbl.set_text("Rolling back to latest Kameleon backup...")

        def _worker():
            res = rollback_kameleon_latest()

            def _done():
                msg = res.get("summary") or "Rollback finished."
                _append_chat("kameleon rollback", msg)
                if mascot_win.get_visible():
                    _speak_in_bubble(msg, mood="happy" if res.get("ok") else "alert")
                status_lbl.set_text(msg)
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_kde_open_gui(*_args):
        res = launch_kameleon_gui()
        msg = res.get("summary") or "Launched Kameleon GUI."
        _append_chat("kameleon gui", msg)
        status_lbl.set_text(msg)

    def _on_kde_theme_generator(*_args):
        api_key = get_api_key(cfg, "gemini")
        if not api_key:
            msg = "Missing Gemini API key. Add it in Memory, Models & Sensor Settings first."
            _append_chat("theme studio", msg)
            status_lbl.set_text(msg)
            return

        dlg = Gtk.Dialog(
            title="Kompanion Theme Set Generator",
            transient_for=chat_win if chat_win.get_visible() else None,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        dlg.set_default_size(640, 620)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)
        area = dlg.get_content_area()
        area.set_border_width(10)
        area.set_spacing(8)

        area.pack_start(
            Gtk.Label(label="Describe a KDE Plasma 6 theme set (palette, mood, icons, wallpaper):", xalign=0.0),
            False,
            False,
            0,
        )
        prompt_ent = Gtk.Entry()
        prompt_ent.set_placeholder_text("e.g. Frutiger Aero emerald glass, cozy rainy ocean night, retro 98 teal...")
        area.pack_start(prompt_ent, False, False, 0)

        opts_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        search_ground_cb = Gtk.CheckButton(label="Google Search Grounding")
        search_ground_cb.set_active(True)
        store_cb = Gtk.CheckButton(label="Search KDE Store")
        store_cb.set_active(True)
        wp_cb = Gtk.CheckButton(label="Generate 16:9 Wallpaper (Nano Banana 3)")
        wp_cb.set_active(False)
        for _cb in (search_ground_cb, store_cb, wp_cb):
            opts_box.pack_start(_cb, False, False, 0)
        area.pack_start(opts_box, False, False, 0)

        design_btn = Gtk.Button(label="Design Theme Set")
        gen_status_lbl = Gtk.Label(label="Ready.", xalign=0.0)
        gen_status_lbl.set_line_wrap(True)
        top_act = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top_act.pack_start(design_btn, False, False, 0)
        top_act.pack_start(gen_status_lbl, True, True, 0)
        area.pack_start(top_act, False, False, 0)

        swatch_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        area.pack_start(swatch_box, False, False, 0)

        wp_img = Gtk.Image()
        wp_img.set_no_show_all(True)
        area.pack_start(wp_img, False, False, 0)

        out_buf = Gtk.TextBuffer()
        out_view = Gtk.TextView(buffer=out_buf)
        out_view.set_editable(False)
        out_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        out_scroll = Gtk.ScrolledWindow()
        out_scroll.set_min_content_height(150)
        out_scroll.add(out_view)
        area.pack_start(out_scroll, True, True, 0)

        area.pack_start(Gtk.Label(label="Matched KDE Store Addons:", xalign=0.0), False, False, 0)
        store_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        store_scroll = Gtk.ScrolledWindow()
        store_scroll.set_min_content_height(120)
        store_scroll.add(store_list_box)
        area.pack_start(store_scroll, True, True, 0)

        bottom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        save_colors_btn = Gtk.Button(label="Save Plasma 6 Color Scheme (.colors)")
        save_colors_btn.set_sensitive(False)
        install_store_btn = Gtk.Button(label="Install Checked Store Addons")
        install_store_btn.set_sensitive(False)
        open_kam_btn = Gtk.Button(label="Open Kameleon GUI")
        bottom_box.pack_start(save_colors_btn, False, False, 0)
        bottom_box.pack_start(install_store_btn, False, False, 0)
        bottom_box.pack_start(open_kam_btn, False, False, 0)
        area.pack_start(bottom_box, False, False, 0)

        dlg_state: dict = {
            "blueprint": None,
            "store_items": [],
            "store_checks": [],
            "wallpaper_path": None,
        }

        def _clear_box(bx):
            for ch in list(bx.get_children()):
                bx.remove(ch)

        def _render_swatches(palette: dict):
            _clear_box(swatch_box)
            for key_name in ("window_bg", "view_bg", "button_bg", "accent", "header_bg", "window_fg"):
                hx = str(palette.get(key_name) or "")
                if not hx:
                    continue
                chip = Gtk.Label(label=f" {key_name}: {hx} ")
                css_prov = Gtk.CssProvider()
                css_prov.load_from_data(
                    f"label {{ background-color: {hx}; color: {'#ffffff' if key_name != 'window_fg' else '#111111'}; "
                    f"border-radius: 4px; padding: 3px 5px; font-size: 10px; }}".encode("utf-8")
                )
                chip.get_style_context().add_provider(css_prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
                swatch_box.pack_start(chip, False, False, 0)
            swatch_box.show_all()

        def _on_design_clicked(*_a):
            user_prompt = prompt_ent.get_text().strip()
            if not user_prompt:
                gen_status_lbl.set_text("Enter a theme description first.")
                return
            design_btn.set_sensitive(False)
            save_colors_btn.set_sensitive(False)
            install_store_btn.set_sensitive(False)
            use_search = search_ground_cb.get_active()
            do_store = store_cb.get_active()
            do_wp = wp_cb.get_active()
            model_id = cfg.get("companion_escalate_model") or "gemini-helium"
            live_ctx = format_kameleon_live_state(
                profiles=state.get("kameleon_profiles"),
                doctor=state.get("kameleon_doctor"),
                kde_context=state.get("kameleon_kde_context"),
            )
            gen_status_lbl.set_text("Designing theme blueprint...")

            def _worker():
                try:
                    bp = generate_theme_set_blueprint(
                        user_prompt,
                        api_key,
                        model=model_id,
                        use_google_search=use_search,
                        live_state=live_ctx,
                    )
                    items = search_store_for_blueprint(bp) if do_store else []
                    wp_res = None
                    if do_wp and bp.get("wallpaper_prompt"):
                        wp_out = (
                            Path.home()
                            / ".local"
                            / "share"
                            / "kameleon"
                            / "kompanion-themes"
                            / bp["slug"]
                            / "wallpaper.png"
                        )
                        wp_res = generate_wallpaper_with_nano_banana(
                            bp["wallpaper_prompt"],
                            api_key,
                            wp_out,
                            model=DEFAULT_WALLPAPER_MODEL,
                        )
                    err = ""
                except Exception as exc:
                    bp, items, wp_res, err = None, [], None, str(exc)

                def _done():
                    design_btn.set_sensitive(True)
                    if err or bp is None:
                        gen_status_lbl.set_text(f"Failed: {err}")
                        return False
                    dlg_state["blueprint"] = bp
                    dlg_state["store_items"] = items
                    dlg_state["wallpaper_path"] = (
                        Path(wp_res["path"]) if (wp_res and wp_res.get("ok")) else None
                    )
                    _render_swatches(bp.get("palette") or {})

                    lines = [
                        f"Theme: {bp['theme_name']} ({bp['slug']}) | {'Dark' if bp['is_dark'] else 'Light'}",
                        f"Summary: {bp.get('vibe_summary') or ''}",
                        "",
                        f"Icon Style Prompt: {bp.get('icon_style_prompt') or ''}",
                        f"Wallpaper Prompt: {bp.get('wallpaper_prompt') or ''}",
                    ]
                    if bp.get("kconfig_notes"):
                        lines.append("")
                        lines.append("Setup Tips:")
                        for n in bp["kconfig_notes"]:
                            lines.append(f"  - {n}")
                    if bp.get("grounding_sources"):
                        lines.append("")
                        lines.append("Google Search Sources:")
                        for src in bp["grounding_sources"][:8]:
                            lines.append(f"  - {src['title']}: {src['url']}")
                    if wp_res and not wp_res.get("ok"):
                        lines.append(f"\nWallpaper warning: {wp_res.get('error')}")
                    out_buf.set_text("\n".join(lines))

                    if dlg_state["wallpaper_path"] and dlg_state["wallpaper_path"].is_file():
                        try:
                            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                                str(dlg_state["wallpaper_path"]), 420, 236, True
                            )
                            wp_img.set_from_pixbuf(pb)
                            wp_img.show()
                        except Exception:
                            wp_img.hide()
                    else:
                        wp_img.hide()

                    _clear_box(store_list_box)
                    dlg_state["store_checks"] = []
                    for it in items:
                        cb = Gtk.CheckButton(
                            label=f"[{it['category']}] {it['name']} by {it['author']} (ID {it['content_id']})"
                        )
                        store_list_box.pack_start(cb, False, False, 0)
                        dlg_state["store_checks"].append((cb, it))
                    if not items:
                        store_list_box.pack_start(
                            Gtk.Label(label="(No KDE Store items matched or search skipped.)", xalign=0.0),
                            False,
                            False,
                            0,
                        )
                    store_list_box.show_all()

                    save_colors_btn.set_sensitive(True)
                    install_store_btn.set_sensitive(bool(items))
                    summary_msg = f"Designed '{bp['theme_name']}' ({len(items)} Store match(es))."
                    gen_status_lbl.set_text(summary_msg)
                    _append_chat("theme studio", summary_msg)
                    if mascot_win.get_visible():
                        _speak_in_bubble(summary_msg, mood="happy")
                    return False

                GLib.idle_add(_done)

            threading.Thread(target=_worker, daemon=True).start()

        def _on_save_colors(*_a):
            bp = dlg_state.get("blueprint")
            if not bp:
                return
            res = materialize_theme_set_in_kameleon(
                bp,
                wallpaper_path=dlg_state.get("wallpaper_path"),
                store_items=dlg_state.get("store_items"),
            )
            msg = f"Saved Plasma 6 ColorScheme '{res['scheme_id']}' -> {res['colors_path']}"
            gen_status_lbl.set_text(msg)
            _append_chat("theme studio", msg)

        def _on_install_store(*_a):
            checked = [it for cb, it in dlg_state["store_checks"] if cb.get_active()]
            if not checked:
                gen_status_lbl.set_text("Check one or more KDE Store items to install.")
                return
            install_store_btn.set_sensitive(False)
            gen_status_lbl.set_text(f"Installing {len(checked)} Store addon(s)...")

            def _worker():
                ok_cnt = 0
                errs = []
                for it in checked:
                    r = install_kameleon_store_addon(it["content_id"], category=it["category"])
                    if r.get("ok"):
                        ok_cnt += 1
                    else:
                        errs.append(r.get("summary") or it["content_id"])

                def _done():
                    install_store_btn.set_sensitive(True)
                    msg = f"Installed {ok_cnt}/{len(checked)} KDE Store addon(s)."
                    if errs:
                        msg += f" First error: {errs[0]}"
                    gen_status_lbl.set_text(msg)
                    _append_chat("theme studio", msg)
                    return False

                GLib.idle_add(_done)

            threading.Thread(target=_worker, daemon=True).start()

        design_btn.connect("clicked", _on_design_clicked)
        save_colors_btn.connect("clicked", _on_save_colors)
        install_store_btn.connect("clicked", _on_install_store)
        open_kam_btn.connect("clicked", _on_kde_open_gui)
        dlg.connect("response", lambda d, r: d.destroy() if r != Gtk.ResponseType.HELP else None)
        dlg.show_all()

    def _on_check_agy_quota(*_args):
        status_lbl.set_text("Checking Antigravity quota via agy usage...")
        if mascot_win.get_visible() and not chat_win.get_visible():
            typewriter.stop()
            bubble_lbl.set_text("Checking agy quota...")
            _show_widget_tree(bubble_box)

        def _worker():
            res = fetch_agy_usage()

            def _done():
                state["agy_usage"] = res
                _update_agy_live_state()
                mood = "alert" if res.get("warning_level") != "ok" else "happy"
                msg = res.get("summary") or "Could not fetch quota."
                _append_chat("agy usage", msg)
                if mascot_win.get_visible():
                    _speak_in_bubble(msg, mood=mood)
                status_lbl.set_text(msg)
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_check_agy_plugins(*_args):
        status_lbl.set_text("Checking installed plugins via agy plugin list...")

        def _worker():
            res = fetch_agy_plugins()

            def _done():
                state["agy_plugins"] = res
                _update_agy_live_state()
                msg = res.get("summary") or "Could not list plugins."
                _append_chat("agy plugins", msg)
                if res.get("ok") and res.get("plugins"):
                    disabled = [p["name"] for p in res["plugins"] if not p.get("enabled", True)]
                    if disabled:
                        _append_chat("agy disabled", ", ".join(disabled))
                if mascot_win.get_visible():
                    _speak_in_bubble(msg, mood="happy" if res.get("ok") else "alert")
                status_lbl.set_text(msg)
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_manage_agy_plugin(*_args):
        dlg = Gtk.Dialog(
            title="Antigravity-tan — Manage Plugin",
            transient_for=chat_win if chat_win.get_visible() else mascot_win,
            flags=Gtk.DialogFlags.MODAL,
        )
        dlg.set_default_size(460, 220)
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        run_btn = dlg.add_button("Run Command", Gtk.ResponseType.OK)
        run_btn.get_style_context().add_class("suggested-action")

        area = dlg.get_content_area()
        area.set_spacing(8)
        area.set_border_width(10)

        grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        act_combo = Gtk.ComboBoxText()
        for act in ALLOWED_PLUGIN_ACTIONS:
            act_combo.append(act, act)
        act_combo.set_active_id("enable")

        target_combo = Gtk.ComboBoxText.new_with_entry()
        target_combo.set_hexpand(True)
        known = (state.get("agy_plugins") or {}).get("plugins") or []
        for p in known:
            if p.get("name"):
                target_combo.append_text(p["name"])
        target_entry = target_combo.get_child()
        target_entry.set_placeholder_text("plugin name or plugin@marketplace")

        cmd_preview = Gtk.Label(xalign=0.0)
        cmd_preview.set_selectable(True)

        def _refresh_preview(*_a):
            act_s = act_combo.get_active_id() or "enable"
            tgt_s = target_entry.get_text().strip() or "<target>"
            cmd_preview.set_text(f"Command preview: agy plugin {act_s} {tgt_s}")

        act_combo.connect("changed", _refresh_preview)
        target_entry.connect("changed", _refresh_preview)
        _refresh_preview()

        grid.attach(Gtk.Label(label="Action:", xalign=1.0), 0, 0, 1, 1)
        grid.attach(act_combo, 1, 0, 1, 1)
        grid.attach(Gtk.Label(label="Target:", xalign=1.0), 0, 1, 1, 1)
        grid.attach(target_combo, 1, 1, 1, 1)
        area.pack_start(grid, False, False, 0)
        area.pack_start(cmd_preview, False, False, 0)
        area.pack_start(
            Gtk.Label(
                label="Tip: Click 'Plugins' first if you want the dropdown prefilled with installed names.",
                xalign=0.0,
            ),
            False,
            False,
            0,
        )
        dlg.show_all()
        resp = dlg.run()
        chosen_act = act_combo.get_active_id() or "enable"
        chosen_tgt = target_entry.get_text().strip()
        dlg.destroy()

        if resp != Gtk.ResponseType.OK or not chosen_tgt:
            return

        status_lbl.set_text(f"Running: agy plugin {chosen_act} {chosen_tgt}...")

        def _worker():
            res = manage_agy_plugin(chosen_act, chosen_tgt)

            def _done():
                out = res.get("output") or ""
                _append_chat(res.get("command") or "agy plugin", out)
                if res.get("ok"):
                    if mascot_win.get_visible():
                        _speak_in_bubble(f"Done: {chosen_act} {chosen_tgt}.", mood="happy")
                    status_lbl.set_text(f"Succeeded: {res['command']}")
                    _on_check_agy_plugins()
                else:
                    if mascot_win.get_visible():
                        _speak_in_bubble(out[:120], mood="alert")
                    status_lbl.set_text(f"Failed: {out}")
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_rephrase_for_agy(*_args):
        dlg = Gtk.Dialog(
            title="Antigravity-tan — Rephrase Prompt & Slash Hints",
            transient_for=chat_win if chat_win.get_visible() else mascot_win,
            flags=Gtk.DialogFlags.MODAL,
        )
        dlg.set_default_size(560, 440)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)

        area = dlg.get_content_area()
        area.set_spacing(8)
        area.set_border_width(10)

        area.pack_start(Gtk.Label(label="Rough thought or goal:", xalign=0.0), False, False, 0)
        in_scroll = Gtk.ScrolledWindow()
        in_scroll.set_min_content_height(90)
        in_view = Gtk.TextView()
        in_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        in_buf = in_view.get_buffer()
        in_scroll.add(in_view)
        area.pack_start(in_scroll, True, True, 0)

        polish_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        polish_btn = Gtk.Button(label="Polish with Antigravity-tan")
        polish_btn.get_style_context().add_class("suggested-action")
        polish_status = Gtk.Label(label="", xalign=0.0)
        polish_row.pack_start(polish_btn, False, False, 0)
        polish_row.pack_start(polish_status, True, True, 0)
        area.pack_start(polish_row, False, False, 0)

        slash_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        slash_lbl = Gtk.Label(label="Suggested slash commands: (type above & click Polish)", xalign=0.0)
        slash_lbl.set_line_wrap(True)
        slash_box.pack_start(slash_lbl, True, True, 0)
        area.pack_start(slash_box, False, False, 0)

        area.pack_start(Gtk.Label(label="Polished prompt (editable):", xalign=0.0), False, False, 0)
        out_scroll = Gtk.ScrolledWindow()
        out_scroll.set_min_content_height(120)
        out_view = Gtk.TextView()
        out_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        out_buf = out_view.get_buffer()
        out_scroll.add(out_view)
        area.pack_start(out_scroll, True, True, 0)

        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        copy_btn = Gtk.Button(label="Copy to Clipboard")
        launch_btn = Gtk.Button(label="Launch in agy Terminal...")
        act_row.pack_start(copy_btn, False, False, 0)
        act_row.pack_start(launch_btn, False, False, 0)
        area.pack_start(act_row, False, False, 0)

        def _do_polish(_b):
            s_i, e_i = in_buf.get_bounds()
            raw = in_buf.get_text(s_i, e_i, False).strip()
            if not raw:
                polish_status.set_text("Write a rough thought first.")
                return
            recs = recommend_slash_commands(raw, conversation_turns=len(state["history"]))
            if recs:
                slash_lbl.set_text(
                    "Suggested: " + " | ".join(f"{r['command']} ({r['reason']})" for r in recs)
                )
            else:
                slash_lbl.set_text("Suggested: Direct prompt is already concise.")

            cur_cfg = dict(_sync_cfg_from_ui())
            polish_btn.set_sensitive(False)
            polish_status.set_text("Polishing prompt...")
            rewrite_ask = (
                "Rewrite the user's rough idea below into ONE clear, direct, copy-ready prompt for an Antigravity "
                "agent (include scope, constraints, and verification check if relevant; keep your answer ONLY as the "
                "rewritten prompt text inside JSON 'text' with no extra chatter):\n\n"
                f"{raw}"
            )

            def _worker():
                try:
                    res = ask_companion(
                        user_message=rewrite_ask,
                        app_id="antigravity_tan",
                        config=cur_cfg,
                        app_state=state["app_states"].get("antigravity_tan"),
                        escalate=False,
                        mode_id="buddy",
                        allow_memory_write=False,
                        require_paid_model=state["require_paid_model"],
                    )
                    err = ""
                except ProviderError as exc:
                    res = None
                    err = str(exc)

                def _done():
                    polish_btn.set_sensitive(True)
                    if err:
                        polish_status.set_text(f"Error: {err}")
                        return False
                    out_buf.set_text(res["text"])
                    polish_status.set_text(f"Ready via {res['meta']['model']}.")
                    return False

                GLib.idle_add(_done)

            threading.Thread(target=_worker, daemon=True).start()

        def _do_copy(_b):
            s_o, e_o = out_buf.get_bounds()
            txt = out_buf.get_text(s_o, e_o, False).strip()
            if not txt:
                polish_status.set_text("Nothing to copy yet.")
                return
            ok = copy_to_clipboard(txt)
            polish_status.set_text("Copied to clipboard!" if ok else "No clipboard helper found (wl-copy/xclip).")

        def _do_launch(_b):
            s_o, e_o = out_buf.get_bounds()
            txt = out_buf.get_text(s_o, e_o, False).strip()
            if not txt:
                polish_status.set_text("Write or polish a prompt first.")
                return
            confirm = Gtk.MessageDialog(
                transient_for=dlg,
                flags=0,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.YES_NO,
                text="Open a new Konsole terminal running `agy -i` with this prompt?",
            )
            confirm.format_secondary_text(txt[:280])
            c_resp = confirm.run()
            confirm.destroy()
            if c_resp == Gtk.ResponseType.YES:
                ok, info_msg = launch_agy_in_terminal(txt)
                polish_status.set_text(info_msg)

        polish_btn.connect("clicked", _do_polish)
        copy_btn.connect("clicked", _do_copy)
        launch_btn.connect("clicked", _do_launch)

        dlg.show_all()
        dlg.run()
        dlg.destroy()

    def _on_list_agy_themes(*_args):
        res = list_agy_themes()
        summary = res.get("summary") or "No themes found."
        _append_chat("Antigravity Themes", summary)
        if mascot_win.get_visible():
            _speak_in_bubble(summary[:180], mood="happy" if res.get("count") else "idle")
        status_lbl.set_text(summary)

    def _on_make_agy_theme(*_args):
        dlg = Gtk.Dialog(
            title="Antigravity-tan — Create UI Theme Plugin",
            transient_for=chat_win if chat_win.get_visible() else mascot_win,
            modal=False,
        )
        dlg.set_default_size(480, 310)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)
        area = dlg.get_content_area()
        area.set_border_width(12)
        area.set_spacing(8)

        grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        t_label = Gtk.Entry()
        t_label.set_placeholder_text("e.g. Twilight CRT")
        t_label.set_hexpand(True)
        t_mode = Gtk.ComboBoxText()
        t_mode.append("dark", "Dark")
        t_mode.append("light", "Light")
        t_mode.set_active_id("dark")
        t_vibe = Gtk.Entry()
        t_vibe.set_placeholder_text("e.g. warm amber CRT glow, cozy retro")
        t_bg = Gtk.Entry()
        t_bg.set_placeholder_text("Optional #rrggbb (e.g. #16141a)")
        t_fg = Gtk.Entry()
        t_fg.set_placeholder_text("Optional #rrggbb")
        t_pri = Gtk.Entry()
        t_pri.set_placeholder_text("Optional #rrggbb")
        grid.attach(Gtk.Label(label="Theme Label:", xalign=1.0), 0, 0, 1, 1)
        grid.attach(t_label, 1, 0, 1, 1)
        grid.attach(Gtk.Label(label="Mode:", xalign=1.0), 0, 1, 1, 1)
        grid.attach(t_mode, 1, 1, 1, 1)
        grid.attach(Gtk.Label(label="Vibe / Aesthetic:", xalign=1.0), 0, 2, 1, 1)
        grid.attach(t_vibe, 1, 2, 1, 1)
        grid.attach(Gtk.Label(label="Background Hex:", xalign=1.0), 0, 3, 1, 1)
        grid.attach(t_bg, 1, 3, 1, 1)
        grid.attach(Gtk.Label(label="Foreground Hex:", xalign=1.0), 0, 4, 1, 1)
        grid.attach(t_fg, 1, 4, 1, 1)
        grid.attach(Gtk.Label(label="Primary Accent Hex:", xalign=1.0), 0, 5, 1, 1)
        grid.attach(t_pri, 1, 5, 1, 1)
        area.pack_start(grid, False, False, 0)

        mk_btn = Gtk.Button(label="Create Theme Plugin")
        mk_btn.get_style_context().add_class("suggested-action")
        mk_status = Gtk.Label(
            label="Creates a schema-valid plugin under ~/.gemini/config/plugins/ (never auto-switches).",
            xalign=0.0,
        )
        mk_status.set_line_wrap(True)
        area.pack_start(mk_btn, False, False, 0)
        area.pack_start(mk_status, False, False, 0)

        def _do_make(_b):
            lbl = t_label.get_text().strip()
            if not lbl:
                mk_status.set_text("Enter a theme label first.")
                return
            mk_btn.set_sensitive(False)
            mk_status.set_text(f"Creating '{lbl}'...")
            overrides = {}
            if t_bg.get_text().strip():
                overrides["background"] = t_bg.get_text().strip()
            if t_fg.get_text().strip():
                overrides["foreground"] = t_fg.get_text().strip()
            if t_pri.get_text().strip():
                overrides["primary"] = t_pri.get_text().strip()
            mode_val = t_mode.get_active_id() or "dark"
            vibe_val = t_vibe.get_text().strip()
            api_key = get_api_key(cfg, "gemini") or ""
            esc_model = esc_model_entry.get_text().strip() or "gemini-helium"

            def _worker():
                try:
                    res = create_agy_theme_plugin(
                        label=lbl,
                        mode=mode_val,
                        vibe=vibe_val,
                        seeds_override=overrides or None,
                        api_key=api_key,
                        model=esc_model,
                    )
                    err = ""
                except Exception as exc:
                    res = None
                    err = str(exc)

                def _done():
                    mk_btn.set_sensitive(True)
                    if err:
                        mk_status.set_text(f"Failed: {err}")
                        return False
                    summary = res["summary"]
                    mk_status.set_text(summary)
                    _append_chat("Antigravity Theme Maker", summary)
                    status_lbl.set_text(summary)
                    if mascot_win.get_visible():
                        _speak_in_bubble(f"Theme '{res['label']}' ready! Pick it in Settings -> Appearance.", mood="happy")
                    return False

                GLib.idle_add(_done)

            threading.Thread(target=_worker, daemon=True).start()

        mk_btn.connect("clicked", _do_make)
        dlg.connect("response", lambda d, r: d.destroy() if r != Gtk.ResponseType.HELP else None)
        dlg.show_all()

    def _on_paid_only_toggled(cb):
        if state["syncing_ui"]:
            return
        req_paid = cb.get_active()
        state["require_paid_model"] = req_paid
        priv = load_room_privacy(state["app_id"])
        priv["require_paid_model"] = req_paid
        save_room_privacy(state["app_id"], priv)
        status_lbl.set_text(
            f"Privacy lock for {state['app_id']}: "
            + ("Paid model only (Gemma 4 skipped)." if req_paid else "Standard two-tier routing.")
        )

    def _on_clear_snap(_btn):
        state["snapshots"].pop(state["app_id"], None)
        _refresh_snapshot_controls()
        status_lbl.set_text("Cleared cached canvas snapshot.")

    def _on_mode_changed(_combo):
        mid = mode_combo.get_active_id() or "auto"
        state["mode_id"] = mid
        status_lbl.set_text(f"Switched tone mode to {get_mode(mid)['label']}.")

    def _run_local_image_checks(pil_rgb, app_id=None):
        target_app = str(app_id or state["app_id"]).strip().lower()
        if target_app not in CANVAS_APPS:
            return False
        vis_alerts = analyze_image_heuristics(pil_rgb)
        if not vis_alerts:
            return False
        first = vis_alerts[0]
        _append_chat("Local Check", first["hint"])
        _speak_in_bubble(first["hint"], mood=first["mood"])
        if (
            first.get("rule") == "retina_burn"
            and first.get("severity") == "extreme"
            and state["mode_id"] == "roast"
            and walkout_check.get_active()
        ):
            _trigger_walkout(first["hint"])
            return True
        return False

    def _run_visual_watch_check(manual=False):
        if state["busy"]:
            return
        if not manual and (chat_win.is_active() or mascot_win.is_active()):
            return
        if not manual:
            if not load_room_privacy(state["app_id"]).get("allow_auto_watch", True):
                return
            if not is_target_app_running(state["app_id"]):
                return
        watcher.threshold_pct = float(watch_thresh_spin.get_value())
        state["last_watch_ts"] = time.monotonic()

        if manual:
            status_lbl.set_text("Capturing active window for Gemma 4 check...")

        def _cap_worker():
            pil_rgb = capture_active_window_image()

            def _after_cap():
                if pil_rgb is None:
                    if manual:
                        status_lbl.set_text("Could not capture active window (spectacle unavailable?).")
                    return False
                if manual:
                    _, pct = watcher.check_frame(pil_rgb)
                    should_trigger = True
                    note = f"Manual active-window check ({pct:.1f}% changed)"
                else:
                    should_trigger, pct = watcher.check_frame(pil_rgb)
                    note = f"Visual change detected (~{pct:.1f}% shifted)"

                if not should_trigger:
                    return False

                action_history.record_event(note)
                _refresh_history_view()
                if _run_local_image_checks(pil_rgb, app_id=state["app_id"]):
                    return False

                b64, _mime, _sz = prepare_image_for_api(pil_rgb, max_dim=512)
                prompt = (
                    "Briefly comment on what changed or looks good/off on the actual artwork/canvas right now "
                    "(ignore filenames, UI chrome, or repeating old jokes). Be honest and concise."
                )
                _run_llm_turn(
                    prompt,
                    escalate=False,
                    override_snap_b64=b64,
                    force_general_model=True,
                    record_user_chat=False,
                    allow_memory_write=False,
                )
                return False

            GLib.idle_add(_after_cap)

        threading.Thread(target=_cap_worker, daemon=True).start()

    def _handle_ipc_payload(payload):
        if not isinstance(payload, dict):
            return
        if payload.get("type") == "antigravity_hook":
            prev_agy = state["app_states"].get("antigravity_tan")
            merged, reaction = merge_antigravity_hook_event(
                prev_agy,
                payload,
                usage=state.get("agy_usage"),
                plugins=state.get("agy_plugins"),
            )
            state["app_states"]["antigravity_tan"] = merged
            state["app_states"]["antigravity"] = {**merged, "app": "antigravity"}
            decor_stage.trigger_hook_event(payload)
            if canvas.refresh_canvas_size():
                state["last_mascot_h"] = None
                mascot_win.resize(1, 1)

            if reaction.get("history_event"):
                action_history.record_event(f"[Antigravity] {reaction['history_event']}")
                _refresh_history_view()

            if state["app_id"].startswith("antigravity"):
                _refresh_snapshot_controls()
                ipc_lbl.set_text(f"IPC 127.0.0.1:{ipc_server.bound_port} · {reaction['status']}")
                status_lbl.set_text(reaction["status"])
                if auto_react_check.get_active():
                    bubble_txt = reaction.get("bubble") or ""
                    mood = reaction.get("mood") or "idle"
                    active_work = bool(
                        mood == "thinking"
                        and merged.get("event") in ("PreInvocation", "PreToolUse", "PostToolUse")
                    )
                    if bubble_txt:
                        _speak_in_bubble(bubble_txt, mood=mood, thinking_glow=active_work)
                    else:
                        sm.set_mood(mood, thinking_glow=active_work)
                else:
                    mood = reaction.get("mood") or "idle"
                    active_work = bool(
                        mood == "thinking"
                        and merged.get("event") in ("PreInvocation", "PreToolUse", "PostToolUse")
                    )
                    sm.set_mood(mood, thinking_glow=active_work)
                conv_id = merged.get("conversation_id") or ""
                if (
                    reaction.get("compact_hint")
                    and conv_id
                    and conv_id not in state["compact_warned_convs"]
                ):
                    state["compact_warned_convs"].add(conv_id)
                    _append_chat("Antigravity Watch", reaction["compact_hint"])
            return

        def _apply_bridge_override_payload(app_id, payload):
            if not bridge_override_check.get_active():
                return False
            if app_id != state["app_id"]:
                return False
            avail_styles = [s["id"] for s in list_character_styles(app_id)]
            desired = bridge_overrides.resolve_payload_overrides(
                app_id, payload, available_styles=avail_styles
            )
            if not desired:
                return False
            cur_settings = {
                "sprite_style": str(state.get("sprite_style") or ""),
                "motion_style": str(state.get("motion_style") or "smooth"),
                "sprite_fx": str(state.get("sprite_fx") or "none"),
                "mode_id": str(state.get("mode_id") or "auto"),
                "mood": str(sm.mood or "idle"),
            }
            res = bridge_overrides.apply(app_id, desired, cur_settings)
            for key, val in res["apply"].items():
                if key == "sprite_style":
                    _set_sprite_style(val, persist=False)
                elif key == "motion_style":
                    _set_motion_style(val, persist=False)
                elif key == "sprite_fx":
                    _set_sprite_fx(val, persist=False)
                elif key == "mode_id" and val in COMPANION_MODES:
                    state["mode_id"] = val
                    prev_s = state["syncing_ui"]
                    state["syncing_ui"] = True
                    try:
                        mode_combo.set_active_id(val)
                    finally:
                        state["syncing_ui"] = prev_s
                elif key == "mood":
                    sm.set_mood(val)
            if res["changed"]:
                verb = "restored" if res["restored"] and not bridge_overrides.active_for(app_id) else "applied"
                status_lbl.set_text(
                    f"Bridge override {verb} for {app_id}: {', '.join(f'{k}={v}' for k, v in res['apply'].items())}"
                )
            return res["changed"]

        app_id = (payload.get("app") or "gimp").strip().lower()
        if app_id not in APP_PROFILES:
            app_id = "gimp"
        if payload.get("event") == "bridge_override":
            if app_id != state["app_id"] and app_id in list_profile_ids():
                _switch_app(app_id, sync_combo=True)
            _apply_bridge_override_payload(app_id, payload)
            return
        if payload.get("event") == "action_snapshot":
            if payload.get("snapshot_b64"):
                state["snapshots"][app_id] = payload["snapshot_b64"]
                if app_id == state["app_id"]:
                    _refresh_snapshot_controls()
                    attach_snap_check.set_active(True)
                    status_lbl.set_text(f"Captured live {app_id} screenshot (attached).")
            return
        if payload.get("event") == "os_action_request":
            _show_os_action_confirmation_dialog(
                summary=str(payload.get("summary") or "Proposed system command plan"),
                commands=list(payload.get("commands") or ()),
                needs_elevation=bool(payload.get("needs_elevation", False)),
            )
            return
        if payload.get("event") == "wilber_demo_applied":
            layer_name = payload.get("layer_name") or "[Wilber Demo] Layer"
            lesson_note = (payload.get("lesson_note") or "").strip()
            msg = f"Dropped {layer_name}. {lesson_note}".strip()
            _append_chat("Wilber Demo", msg)
            _speak_in_bubble(lesson_note or f"Added {layer_name}!", mood="happy")
            return
        if payload.get("event") == "peer_handoff":
            peer_from = str(payload.get("from") or "peer").strip()[:40]
            peer_msg = str(payload.get("message") or "").strip()[:600]
            peer_mood = str(payload.get("mood") or "happy").strip().lower()
            if peer_mood not in ("idle", "happy", "thinking", "alert", "sleepy"):
                peer_mood = "happy"
            if peer_msg:
                silent_obs.add(app_id, f"Peer note from {peer_from}: {peer_msg[:140]}", kind="peer_handoff")
                _append_chat(f"Peer ({peer_from})", peer_msg)
                if app_id != state["app_id"] and app_id in list_profile_ids():
                    _switch_app(app_id, sync_combo=True)
                sm.set_mood(peer_mood)
                canvas.poke_puppet(fx=20.0, fy=-85.0)
                status_lbl.set_text(f"Peer handoff from {peer_from} -> {app_id}.")
                if bool(payload.get("trigger_reply", False)):
                    _run_llm_turn(f"[Peer handoff from {peer_from}] {peer_msg}", escalate=False, use_snapshot=False)
                else:
                    _speak_in_bubble(peer_msg[:140], mood=peer_mood)
            return
        prev_state = state["app_states"].get(app_id)
        effective_payload = dict(payload)
        if app_id == "firefox":
            inst_id = str(payload.get("instance_id") or "default").strip()
            inst_entry = dict(payload)
            inst_entry["last_seen"] = time.time()
            state["firefox_instances"][inst_id] = inst_entry
            target_id = str(state.get("firefox_target_instance") or "auto").strip()
            if target_id != "auto" and target_id in state["firefox_instances"]:
                chosen = dict(state["firefox_instances"][target_id])
            else:
                chosen = dict(
                    max(
                        state["firefox_instances"].values(),
                        key=lambda x: float(x.get("last_seen") or 0.0),
                    )
                )
            chosen["instances"] = [
                {
                    "instance_id": k,
                    "instance_label": v.get("instance_label") or k,
                    "browser_edition": v.get("browser_edition") or "unknown",
                    "tab_count": v.get("tab_count", 0),
                    "active_title": v.get("active_title") or "",
                }
                for k, v in state["firefox_instances"].items()
            ]
            effective_payload = chosen
        state["app_states"][app_id] = effective_payload
        if effective_payload.get("snapshot_b64"):
            state["snapshots"][app_id] = effective_payload["snapshot_b64"]

        action_history.record_state_diff(prev_state, effective_payload)
        _refresh_history_view()

        rx = micro_rx.evaluate(app_id, prev_state, effective_payload)
        if rx and app_id == state["app_id"]:
            _trigger_micro_reaction(rx)
        elif rx and rx.get("silent_note"):
            silent_obs.add(app_id, rx["silent_note"])

        if app_id != state["app_id"]:
            _switch_app(app_id, sync_combo=True)

        _apply_bridge_override_payload(app_id, effective_payload)

        if app_id == "video_player" and app_id == state["app_id"] and hasattr(canvas, "set_context_variant"):
            raw_v = str(effective_payload.get("active_tool") or effective_payload.get("player") or "").strip().lower()
            chosen_v = next((k for k in ("handbrake", "vlc", "haruna", "ffmpeg") if k in raw_v), "")
            canvas.set_context_variant(chosen_v)

        _refresh_snapshot_controls()
        if app_id == "firefox":
            if effective_payload.get("visual_mode") and effective_payload.get("snapshot_b64"):
                attach_snap_check.set_active(True)
            ff_lbl = effective_payload.get("instance_label") or "Firefox"
            ff_tab = (
                effective_payload.get("active_title")
                or effective_payload.get("active_domain")
                or f"{effective_payload.get('tab_count', '?')} tabs"
            )
            ipc_lbl.set_text(f"IPC 127.0.0.1:{ipc_server.bound_port} · Live {ff_lbl}: '{ff_tab[:42]}'")
        else:
            doc_name = effective_payload.get("image_name") or effective_payload.get("doc_name") or "[Untitled]"
            ipc_lbl.set_text(f"IPC 127.0.0.1:{ipc_server.bound_port} · Live {app_id}: '{doc_name}'")

        if payload.get("snapshot_b64") and app_id in CANVAS_APPS:
            try:
                raw_snap = base64.b64decode(payload["snapshot_b64"])
                with Image.open(io.BytesIO(raw_snap)) as snap_im:
                    if _run_local_image_checks(snap_im.convert("RGB"), app_id=app_id):
                        return
            except Exception:
                pass

        question = (payload.get("question") or "").strip()
        if question:
            use_snap = bool(payload.get("snapshot_b64"))
            if use_snap:
                attach_snap_check.set_active(True)
            _run_llm_turn(question, escalate=True, use_snapshot=use_snap)
            return

        if auto_react_check.get_active():
            alerts = heuristics.evaluate_state(payload)
            if alerts:
                first = alerts[0]
                if is_in_comfort_cooldown(app_id, float(state.get("last_reply_ts", 0.0) or 0.0)):
                    silent_obs.add(app_id, first["hint"])
                    sm.set_mood(first["mood"])
                    canvas.poke_puppet(fx=14.0, fy=-45.0)
                else:
                    _append_chat(f"{get_profile(app_id)['mascot_name']} Watch", first["hint"])
                    _speak_in_bubble(first["hint"], mood=first["mood"])

    # --- Start IPC Server ---
    ipc_server = CompanionIPCServer(
        host="127.0.0.1",
        port=ipc_port,
        on_state=lambda p: GLib.idle_add(lambda: (_handle_ipc_payload(p), False)[1]),
        on_event=lambda p: GLib.idle_add(lambda: (_handle_ipc_payload(p), False)[1]),
        get_link_status=lambda: {
            "linked_app": app_linker.linked_app,
            "running": sorted(app_linker.known_running),
            "auto_link": bool(auto_link_check.get_active()),
        },
    )

    def _on_queue_gimp_demo(_btn):
        demo_id = gimp_demo_combo.get_active_id() or "multiply_shadow"
        demo_lbl = gimp_demo_combo.get_active_text() or demo_id
        ipc_server.queue_demo(demo_id, note=demo_lbl)
        tip = (
            f"Queued '{demo_lbl}'. In GIMP run Filters -> AI Lab -> "
            "Wilber Sandbox Demo Layer... to drop it on your canvas (0 API cost)."
        )
        _append_chat("Wilber Demo", tip)
        _speak_in_bubble(tip, mood="thinking")

    def _run_cachyos_action(title, fn, mood_fn=None):
        status_lbl.set_text(f"Running {title}...")

        def _worker():
            res = fn()

            def _done():
                summary = res.get("summary") or str(res)
                _append_chat(f"CachyOS {title}", summary)
                first_line = summary.splitlines()[0] if summary else title
                mood = mood_fn(res) if mood_fn else "idle"
                _speak_in_bubble(first_line, mood=mood)
                status_lbl.set_text(f"{title} updated (read-only, 0 API cost).")
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_cachy_sys(*_a):
        _run_cachyos_action("Sys Info", collect_system_summary, mood_fn=lambda _r: "happy")

    def _on_cachy_disk(*_a):
        def _run():
            priv = load_room_privacy("cachyos")
            du = collect_disk_usage(blocked_paths=priv.get("blocked_paths", []))
            sys_info = collect_system_summary()
            ram_line = sys_info["summary"].splitlines()[-1]
            return {"summary": du["summary"] + "\n" + ram_line}

        _run_cachyos_action("Disk & RAM", _run)

    def _on_cachy_updates(*_a):
        _run_cachyos_action(
            "Updates",
            collect_pending_updates,
            mood_fn=lambda r: "alert" if int(r.get("pending_count", 0)) > 50 else "idle",
        )

    def _on_cachy_services(*_a):
        _run_cachyos_action(
            "Services",
            collect_failed_services,
            mood_fn=lambda r: "alert" if (r.get("system_failed") or r.get("user_failed")) else "happy",
        )

    def _on_cachy_crawl(*_a):
        def _run():
            priv = load_room_privacy("cachyos")
            return crawl_system_and_programs(
                blocked_paths=priv.get("blocked_paths", []),
                config=_sync_cfg_from_ui(),
                save_to_storage=True,
            )

        _run_cachyos_action("System Map Crawl", _run, mood_fn=lambda _r: "happy")

    def _on_cachy_privacy_dialog(*_a):
        priv = load_room_privacy("cachyos")
        dlg = Gtk.Dialog(
            title="CachyOS-tan Privacy Blocklist",
            transient_for=chat_win if chat_win.get_visible() else mascot_win,
            modal=True,
        )
        dlg.set_default_size(500, 340)
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dlg.add_button("Save Blocklist", Gtk.ResponseType.OK)
        area = dlg.get_content_area()
        area.set_border_width(10)
        area.set_spacing(8)
        note = Gtk.Label(
            label="Always blocked by default: " + ", ".join(BUILTIN_SENSITIVE_PATHS),
            xalign=0.0,
        )
        note.set_line_wrap(True)
        area.pack_start(note, False, False, 0)

        store = Gtk.ListStore(str)
        for bp in priv.get("blocked_paths") or []:
            store.append([str(bp)])
        tv = Gtk.TreeView(model=store)
        tv.append_column(Gtk.TreeViewColumn("Blocked Folders / Paths", Gtk.CellRendererText(), text=0))
        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.add(tv)
        area.pack_start(scroll, True, True, 0)

        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        path_entry = Gtk.Entry()
        path_entry.set_placeholder_text("/path/to/private/folder")
        path_entry.set_hexpand(True)
        browse_btn = Gtk.Button(label="Browse...")
        add_btn = Gtk.Button(label="Add")
        rem_btn = Gtk.Button(label="Remove Selected")
        for _w in (path_entry, browse_btn, add_btn, rem_btn):
            add_row.pack_start(_w, _w is path_entry, _w is path_entry, 0)
        area.pack_start(add_row, False, False, 0)

        def _on_browse(_b):
            fc = Gtk.FileChooserDialog(
                title="Select Folder to Hide from CachyOS-tan",
                parent=dlg,
                action=Gtk.FileChooserAction.SELECT_FOLDER,
            )
            fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Select", Gtk.ResponseType.OK)
            if fc.run() == Gtk.ResponseType.OK:
                folder = fc.get_filename()
                if folder:
                    path_entry.set_text(folder)
            fc.destroy()

        def _on_add(_b):
            val = path_entry.get_text().strip()
            if val:
                existing = {row[0] for row in store}
                if val not in existing:
                    store.append([val])
                path_entry.set_text("")

        def _on_rem(_b):
            sel = tv.get_selection()
            _m, it = sel.get_selected()
            if it is not None:
                store.remove(it)

        browse_btn.connect("clicked", _on_browse)
        add_btn.connect("clicked", _on_add)
        rem_btn.connect("clicked", _on_rem)

        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            priv["blocked_paths"] = [row[0] for row in store]
            save_room_privacy("cachyos", priv)
            status_lbl.set_text(f"Saved {len(priv['blocked_paths'])} blocked path(s) for CachyOS-tan.")
        dlg.destroy()

    cachy_sys_btn.connect("clicked", _on_cachy_sys)
    cachy_disk_btn.connect("clicked", _on_cachy_disk)
    cachy_upd_btn.connect("clicked", _on_cachy_updates)
    cachy_svc_btn.connect("clicked", _on_cachy_services)
    cachy_crawl_btn.connect("clicked", _on_cachy_crawl)
    cachy_priv_btn.connect("clicked", _on_cachy_privacy_dialog)

    gimp_send_demo_btn.connect("clicked", _on_queue_gimp_demo)
    try:
        bound_port = ipc_server.start()
        ipc_lbl.set_text(f"IPC listening on 127.0.0.1:{bound_port}")
    except OSError as exc:
        ipc_lbl.set_text(f"IPC offline ({exc})")

    # --- Mascot Mouse Drag & Context Menu ---
    def _toggle_chat(*_args):
        if chat_win.get_visible():
            chat_win.hide()
        else:
            chat_win.show_all()
            _refresh_app_specific_ui()
            chat_win.present()

    def _stop_all_bridge_watchers():
        watchers = state.get("bridge_watchers") or {}
        for wk in list(watchers.keys()):
            _stop_bridge_watcher(wk)

    def _show_os_action_confirmation_dialog(summary, commands, needs_elevation=False):
        cmd_list = [str(c).strip() for c in (commands or ()) if str(c).strip()]
        if not cmd_list:
            return
        dlg = Gtk.Dialog(
            title="Cachy-tan — Confirm System Command Plan",
            transient_for=chat_win,
            flags=0,
        )
        dlg.set_default_size(600, 340)
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        copy_btn = dlg.add_button("Copy Commands", 10)
        has_pkexec = bool(needs_elevation and shutil.which("pkexec"))
        if has_pkexec:
            dlg.add_button("Run via PolicyKit (pkexec)", 20)
        run_btn = dlg.add_button("Run in Terminal", Gtk.ResponseType.OK)
        area = dlg.get_content_area()
        area.set_border_width(12)
        area.set_spacing(8)

        hdr = Gtk.Label(xalign=0.0)
        hdr.set_line_wrap(True)
        hdr.set_markup(f"<b>{GLib.markup_escape_text(str(summary or 'Proposed OS commands'))}</b>")
        area.pack_start(hdr, False, False, 0)

        if needs_elevation:
            warn = Gtk.Label(xalign=0.0)
            warn.set_line_wrap(True)
            warn.set_markup(
                "<span foreground='#c0392b'><b>Elevation required:</b> choose PolicyKit (native OS password dialog) "
                "or Run in Terminal (visible sudo prompt). Figures never runs elevated commands silently.</span>"
            )
            area.pack_start(warn, False, False, 0)

        buf = Gtk.TextBuffer()
        buf.set_text("\n".join(f"{i}. {c}" for i, c in enumerate(cmd_list, start=1)))
        tv = Gtk.TextView(buffer=buf)
        tv.set_editable(False)
        tv.set_monospace(True)
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        sc = Gtk.ScrolledWindow()
        sc.set_vexpand(True)
        sc.add(tv)
        area.pack_start(sc, True, True, 0)

        raw_joined = " && ".join(cmd_list)

        def _on_resp(_d, resp):
            if resp == 10:
                clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
                clip.set_text("\n".join(cmd_list), -1)
                status_lbl.set_text("Copied proposed OS commands to clipboard.")
                return
            if resp == 20 and has_pkexec:
                stripped = []
                for c in cmd_list:
                    scmd = c.strip()
                    if scmd.startswith("sudo "):
                        scmd = scmd[5:].strip()
                    elif scmd.startswith("pkexec "):
                        scmd = scmd[7:].strip()
                    if scmd:
                        stripped.append(scmd)
                pk_script = " && ".join(stripped)
                status_lbl.set_text("Awaiting PolicyKit authentication...")

                def _pk_worker():
                    try:
                        proc = subprocess.run(
                            ["pkexec", "bash", "-c", pk_script],
                            capture_output=True,
                            text=True,
                            timeout=180,
                            check=False,
                        )
                        rc = proc.returncode
                        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[:1200]
                    except Exception as exc:
                        rc = -1
                        out = str(exc)

                    def _pk_done():
                        note = f"PolicyKit finished (exit {rc})." + (f"\n{out}" if out else "")
                        _append_chat("CachyOS PolicyKit", note)
                        status_lbl.set_text(f"PolicyKit finished (exit {rc}).")
                        return False

                    GLib.idle_add(_pk_done)

                threading.Thread(target=_pk_worker, daemon=True).start()
                dlg.destroy()
                return
            if resp == Gtk.ResponseType.OK:
                shell_script = (
                    f"{raw_joined}; rc=$?; echo; "
                    'echo "[Finished with exit code $rc]"; '
                    'read -r -p "Press Enter to close..." _'
                )
                term_cmds = (
                    (["konsole", "-e", "bash", "-lc", shell_script]),
                    (["kitty", "bash", "-lc", shell_script]),
                    (["alacritty", "-e", "bash", "-lc", shell_script]),
                    (["wezterm", "start", "--", "bash", "-lc", shell_script]),
                    (["gnome-terminal", "--", "bash", "-lc", shell_script]),
                    (["xterm", "-e", "bash", "-lc", shell_script]),
                )
                launched = False
                for tcmd in term_cmds:
                    if shutil.which(tcmd[0]):
                        try:
                            subprocess.Popen(tcmd)
                            launched = True
                            status_lbl.set_text(f"Opened command plan in {tcmd[0]}.")
                            break
                        except OSError:
                            continue
                if not launched:
                    clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
                    clip.set_text("\n".join(cmd_list), -1)
                    status_lbl.set_text("No terminal emulator found; copied commands to clipboard.")
            dlg.destroy()

        dlg.connect("response", _on_resp)
        dlg.show_all()

    def _quit(*_args):
        _stop_all_bridge_watchers()
        try:
            sound_engine.scope_monitor.stop_desktop_tap()
            room_jukebox.stop()
        except Exception:
            pass
        settings_win.hide()
        ipc_server.stop()
        Gtk.main_quit()

    def _on_chat_delete(_widget, _event):
        if state["show_mascot"] and mascot_win.get_visible():
            chat_win.hide()
            return True
        _quit()
        return False

    def _set_voice_mode(vm):
        if vm in VOICE_MODES:
            state["voice_mode"] = vm
            state["syncing_ui"] = True
            voice_mode_combo.set_active_id(vm)
            state["syncing_ui"] = False
            _save_voice_decor()
            if vm == "microchop":
                sound_engine.prewarm_microchops_async(state["app_id"])
            status_lbl.set_text(f"Voice mode -> {VOICE_MODE_LABELS.get(vm, vm)}")

    def _build_mascot_menu():
        menu = Gtk.Menu()

        # 1. Chat toggle
        m_chat = Gtk.MenuItem(
            label="Hide Chat Window" if chat_win.get_visible() else "Show Chat Window"
        )
        m_chat.connect("activate", _toggle_chat)
        menu.append(m_chat)

        # 2. Contextual App Tools (only when module is installed and active)
        if state["app_id"].startswith("antigravity") and _HAS_AGY_TOOLS:
            agy_sub = Gtk.Menu()
            for alabel, acb in (
                ("Check Quota (agy usage)", _on_check_agy_quota),
                ("Check Enabled Plugins", _on_check_agy_plugins),
                ("Manage Plugin (Install/Toggle)...", _on_manage_agy_plugin),
                ("List Installed UI Themes", _on_list_agy_themes),
                ("Make UI Theme Plugin...", _on_make_agy_theme),
                ("Rephrase Prompt for Antigravity...", _on_rephrase_for_agy),
            ):
                ai = Gtk.MenuItem(label=alabel)
                ai.connect("activate", acb)
                agy_sub.append(ai)
            m_agy = Gtk.MenuItem(label="Antigravity Tools")
            m_agy.set_submenu(agy_sub)
            menu.append(m_agy)
        elif state["app_id"] == "cachyos" and _HAS_CACHYOS_TOOLS:
            c_sub = Gtk.Menu()
            for clabel, ccb in (
                ("Sys Info (OS / Kernel / RAM)", _on_cachy_sys),
                ("Disk & RAM Usage", _on_cachy_disk),
                ("Pending Updates (pacman)", _on_cachy_updates),
                ("Failed Services (systemd)", _on_cachy_services),
                ("Privacy Blocklist...", _on_cachy_privacy_dialog),
            ):
                ci = Gtk.MenuItem(label=clabel)
                ci.connect("activate", ccb)
                c_sub.append(ci)
            m_cachy = Gtk.MenuItem(label="CachyOS System Tools")
            m_cachy.set_submenu(c_sub)
            menu.append(m_cachy)
        elif state["app_id"].startswith("kde_") and _HAS_KAMELEON_TOOLS:
            kde_sub = Gtk.Menu()
            for klabel, kcb in (
                ("List Kameleon Profiles", _on_kde_list_profiles),
                ("Apply Profile...", _on_kde_apply_profile),
                ("Save Live Profile...", _on_kde_save_profile),
                ("Rollback Latest Snapshot", _on_kde_rollback),
                ("Run Theme Doctor", _on_kde_doctor),
                ("Theme Set Generator...", _on_kde_theme_generator),
                ("Launch Kameleon GUI", _on_kde_open_gui),
            ):
                ki = Gtk.MenuItem(label=klabel)
                ki.connect("activate", kcb)
                kde_sub.append(ki)
            m_kde = Gtk.MenuItem(label="KDE / Kameleon Tools")
            m_kde.set_submenu(kde_sub)
            menu.append(m_kde)

        menu.append(Gtk.SeparatorMenuItem())

        # 3. Companions submenu (Core at top + category submenus with nested variants + Sibling Corridor + Studio/Forge)
        comp_sub = Gtk.Menu()
        disabled_set = {str(x).strip().lower() for x in (cfg.get("disabled_companions") or []) if str(x).strip()}
        visible_ids = [
            pid for pid in list_profile_ids(base_only=bool(state.get("base_only")))
            if pid == "pepako_puppet" or pid == state["app_id"] or pid not in disabled_set
        ]
        vis_set = set(visible_ids)
        top_ids = [pid for pid in visible_ids if not is_variant_companion(pid)]
        grouped = group_profile_ids(top_ids)
        for cid, clabel, ids in grouped:
            if cid == "core":
                for pid in ids:
                    p_info = get_profile(pid)
                    dot = "● " if state["app_id"] == pid else "   "
                    mi_k = Gtk.MenuItem(label=f"{dot}{p_info['mascot_name']} — {p_info['display_name']} (Core)")
                    mi_k.connect("activate", lambda _i, target=pid: _switch_app(target, sync_combo=True))
                    comp_sub.append(mi_k)
                comp_sub.append(Gtk.SeparatorMenuItem())
            else:
                cat_menu = Gtk.Menu()
                for pid in ids:
                    p_info = get_profile(pid)
                    prefix = "● " if state["app_id"] == pid else "   "
                    sub_i = Gtk.MenuItem(label=f"{prefix}{p_info['mascot_name']} — {p_info['display_name']}")
                    sub_i.connect("activate", lambda _i, target=pid: _switch_app(target, sync_combo=True))
                    cat_menu.append(sub_i)
                    v_kids = [vid for vid in get_companion_variants(pid) if vid in vis_set]
                    if v_kids:
                        v_menu = Gtk.Menu()
                        for vid in v_kids:
                            v_info = get_profile(vid)
                            v_dot = "● " if state["app_id"] == vid else "   "
                            vi = Gtk.MenuItem(label=f"{v_dot}{v_info['mascot_name']} — {v_info['display_name']}")
                            vi.connect("activate", lambda _i, target=vid: _switch_app(target, sync_combo=True))
                            v_menu.append(vi)
                        v_lbl = f"{p_info['mascot_name']} Models / Crew ({len(v_kids)})" if pid == "antigravity_tan" else f"{p_info['mascot_name']} Alternates ({len(v_kids)})"
                        v_item = Gtk.MenuItem(label=v_lbl)
                        v_item.set_submenu(v_menu)
                        cat_menu.append(v_item)
                cat_item = Gtk.MenuItem(label=f"{clabel} ({len(ids)})")
                cat_item.set_submenu(cat_menu)
                comp_sub.append(cat_item)
        sibs = [s for s in get_companion_siblings(state["app_id"], limit=3) if s in vis_set]
        if sibs:
            comp_sub.append(Gtk.SeparatorMenuItem())
            sib_names = ", ".join(get_profile(s)["mascot_name"] for s in sibs)
            m_sib_corr = Gtk.MenuItem(label=f"Open Sibling Corridor ({sib_names})")

            def _open_sib_corr(_i, _sibs=sibs):
                cur_a = state["app_id"]
                d_cur = load_room_decor(cur_a)
                d_cur["corridor_partners"] = list(_sibs)
                d_cur["corridor_partner"] = _sibs[0]
                save_room_decor(cur_a, d_cur)
                state["syncing_ui"] = True
                try:
                    corridor_combo.set_active_id(_sibs[0])
                finally:
                    state["syncing_ui"] = False
                status_lbl.set_text(
                    f"Sibling Corridor active with: {', '.join(get_profile(s)['mascot_name'] for s in _sibs)}"
                )

            m_sib_corr.connect("activate", _open_sib_corr)
            comp_sub.append(m_sib_corr)
        comp_sub.append(Gtk.SeparatorMenuItem())
        m_studio_q = Gtk.MenuItem(label="Companion Studio & Manager...")
        m_studio_q.connect("activate", lambda _i: _open_companion_studio_dialog())
        m_forge_q = Gtk.MenuItem(label="Companion Forge & Packs...")
        m_forge_q.connect("activate", lambda _i: _open_forge_packs_dialog())
        comp_sub.append(m_studio_q)
        comp_sub.append(m_forge_q)
        m_comps = Gtk.MenuItem(label="Companions")
        m_comps.set_submenu(comp_sub)
        menu.append(m_comps)

        # 4. Appearance & Rig submenu
        app_sub = Gtk.Menu()
        dm_sub = Gtk.Menu()
        cur_dm = str(state.get("display_mode") or "auto")
        for dm_id, dm_label in DISPLAY_MODES.items():
            dot = "● " if cur_dm == dm_id else "   "
            di = Gtk.MenuItem(label=f"{dot}{dm_label}")
            di.connect("activate", lambda _i, mid=dm_id: _set_display_mode(mid))
            dm_sub.append(di)
        m_dm = Gtk.MenuItem(label="Display Mode")
        m_dm.set_submenu(dm_sub)
        app_sub.append(m_dm)

        acc_sub = Gtk.Menu()
        cur_acc = str(state.get("accessory_id") or "")
        for acc_id, acc_label in ACCESSORY_CATALOG.items():
            dot = "● " if cur_acc == acc_id else "   "
            aci = Gtk.MenuItem(label=f"{dot}{acc_label}")
            aci.connect("activate", lambda _i, aid=acc_id: _set_accessory(aid))
            acc_sub.append(aci)
        m_acc = Gtk.MenuItem(label="Hats & Masks")
        m_acc.set_submenu(acc_sub)
        app_sub.append(m_acc)

        styles = list_character_styles(state["app_id"])
        if len(styles) > 1:
            style_sub = Gtk.Menu()
            active_sid = str(state.get("sprite_style") or "")
            valid_sids = {s["id"] for s in styles}
            if active_sid not in valid_sids:
                active_sid = styles[0]["id"]
            for st in styles:
                dot = "● " if st["id"] == active_sid else "   "
                si = Gtk.MenuItem(label=f"{dot}{st['label']}")
                si.connect("activate", lambda _i, sid=st["id"]: _set_sprite_style(sid))
                style_sub.append(si)
            m_style = Gtk.MenuItem(label="Sprite Style")
            m_style.set_submenu(style_sub)
            app_sub.append(m_style)

        fx_sub = Gtk.Menu()
        cur_fx = str(state.get("sprite_fx") or "none")
        for fx_id, fx_label in SPRITE_FX_CATALOG.items():
            dot = "● " if cur_fx == fx_id else "   "
            fi = Gtk.MenuItem(label=f"{dot}{fx_label}")
            fi.connect("activate", lambda _i, fid=fx_id: _set_sprite_fx(fid))
            fx_sub.append(fi)
        m_fx = Gtk.MenuItem(label="Sprite FX")
        m_fx.set_submenu(fx_sub)
        app_sub.append(m_fx)

        stage_sub = Gtk.Menu()
        cur_frame = str(state.get("stage_frame") or "none")
        for sf_id, sf_label in STAGE_FRAMES.items():
            dot = "● " if cur_frame == sf_id else "   "
            sfi = Gtk.MenuItem(label=f"{dot}{sf_label}")
            sfi.connect("activate", lambda _i, fid=sf_id: _set_stage_frame(fid))
            stage_sub.append(sfi)
        m_stage = Gtk.MenuItem(label="Stage Frame")
        m_stage.set_submenu(stage_sub)
        app_sub.append(m_stage)

        motion_sub = Gtk.Menu()
        cur_mot = str(state.get("motion_style") or "smooth")
        for ms_id, ms_label in MOTION_STYLES.items():
            dot = "● " if cur_mot == ms_id else "   "
            msi = Gtk.MenuItem(label=f"{dot}{ms_label}")
            msi.connect("activate", lambda _i, mid=ms_id: _set_motion_style(mid))
            motion_sub.append(msi)
        motion_sub.append(Gtk.SeparatorMenuItem())
        m_build_rig = Gtk.MenuItem(label="Build Editable Paper-Doll Cutout Rig...")

        def _on_build_rig(_i):
            pdir = state["pack"].get("pack_dir")
            if not pdir:
                status_lbl.set_text("No sprite pack directory loaded.")
                return
            try:
                pin = "clockwork_gear" if state.get("motion_style") == "mechanical" else "brass_brad"
                res = slice_sprite_into_paper_doll(pdir, joint_pin=pin)
                new_pack = load_character_pack(pdir, auto_create_starter=False)
                state["pack"] = new_pack
                canvas.reload_pack(new_pack)
                if state.get("motion_style") == "smooth":
                    _set_motion_style("paper_doll")
                msg = (
                    f"Built editable cutout rig ({len(res['states_sliced'])} head state(s)) at "
                    f"{res['rig_path']} — tweak parts in {res['parts_dir']} with GIMP!"
                )
                status_lbl.set_text(msg)
                _append_chat("Paper-Doll Rig", msg)
            except Exception as exc:
                status_lbl.set_text(f"Rig build failed: {exc}")

        m_build_rig.connect("activate", _on_build_rig)
        motion_sub.append(m_build_rig)
        m_motion = Gtk.MenuItem(label="Motion Style")
        m_motion.set_submenu(motion_sub)
        app_sub.append(m_motion)
        m_fx_mot_dlg = Gtk.MenuItem(label="FX & Motion Settings...")
        m_fx_mot_dlg.connect("activate", lambda _i: _open_fx_motion_opts_dialog())
        app_sub.append(m_fx_mot_dlg)

        app_sub.append(Gtk.SeparatorMenuItem())
        m_reload = Gtk.MenuItem(label="Reload Sprites")
        m_reload.connect(
            "activate",
            lambda _i: canvas.reload_pack(
                load_character_pack(state["pack"]["pack_dir"], auto_create_starter=False)
            ),
        )
        app_sub.append(m_reload)
        m_appearance = Gtk.MenuItem(label="Appearance & Rig")
        m_appearance.set_submenu(app_sub)
        menu.append(m_appearance)

        # 5. Voice & Mode submenu
        vm_sub = Gtk.Menu()
        mode_sub = Gtk.Menu()
        for mid in list_mode_ids():
            prefix = "● " if state["mode_id"] == mid else "   "
            mi = Gtk.MenuItem(label=f"{prefix}{COMPANION_MODES[mid]['label']}")
            mi.connect(
                "activate",
                lambda _i, m=mid: (
                    state.__setitem__("mode_id", m),
                    mode_combo.set_active_id(m),
                ),
            )
            mode_sub.append(mi)
        m_tone = Gtk.MenuItem(label="Tone Mode")
        m_tone.set_submenu(mode_sub)
        vm_sub.append(m_tone)

        voice_sub = Gtk.Menu()
        for vm in VOICE_MODES:
            prefix = "● " if state["voice_mode"] == vm else "   "
            vi = Gtk.MenuItem(label=f"{prefix}{VOICE_MODE_LABELS.get(vm, vm)}")
            vi.connect("activate", lambda _i, mode_name=vm: _set_voice_mode(mode_name))
            voice_sub.append(vi)
        m_voice = Gtk.MenuItem(label="Voice Mode")
        m_voice.set_submenu(voice_sub)
        vm_sub.append(m_voice)

        m_snd_dlg = Gtk.MenuItem(label="Sound Settings...")
        m_snd_dlg.connect("activate", lambda _i: _open_voice_opts_dialog())
        m_test_v = Gtk.MenuItem(label="Test Gibberish Voice")
        m_test_v.connect("activate", _on_test_voice)
        vm_sub.append(m_snd_dlg)
        vm_sub.append(m_test_v)
        m_vm = Gtk.MenuItem(label="Voice & Mode")
        m_vm.set_submenu(vm_sub)
        menu.append(m_vm)

        # 6. Behavior & Window submenu
        beh_sub = Gtk.Menu()
        m_top = Gtk.MenuItem(label="Always on Top: On" if state["always_on_top"] else "Always on Top: Off")
        m_top.connect(
            "activate",
            lambda _i: (
                state.__setitem__("always_on_top", not state["always_on_top"]),
                mascot_win.set_keep_above(state["always_on_top"]),
            ),
        )
        m_roam = Gtk.MenuItem(label="Roam Around: On" if state["roam_enabled"] else "Roam Around: Off")
        m_roam.connect("activate", lambda _i: _set_roam_enabled(not state["roam_enabled"]))
        m_auto_link = Gtk.MenuItem(
            label="Auto-Link Open Apps: On" if auto_link_check.get_active() else "Auto-Link Open Apps: Off"
        )
        m_auto_link.connect("activate", lambda _i: auto_link_check.set_active(not auto_link_check.get_active()))
        m_bridge_ovr = Gtk.MenuItem(
            label="Bridge Auto-Overrides: On" if bridge_override_check.get_active() else "Bridge Auto-Overrides: Off"
        )
        m_bridge_ovr.connect(
            "activate",
            lambda _i: bridge_override_check.set_active(not bridge_override_check.get_active()),
        )
        m_qbar = Gtk.MenuItem(
            label="Hide Quick Input Bar" if state["show_quick_input"] else "Show Quick Input Bar"
        )
        m_qbar.connect(
            "activate",
            lambda _i: (
                state.__setitem__("show_quick_input", not state["show_quick_input"]),
                _refresh_mascot_visibility(),
                mascot_win.resize(1, 1),
            ),
        )
        m_ws = Gtk.MenuItem(
            label="Switch to Clean UI Mode" if state.get("ui_mode") == "workshop" else "Switch to Workshop / Debug UI"
        )
        m_ws.connect(
            "activate",
            lambda _i: _apply_ui_mode("clean" if state.get("ui_mode") == "workshop" else "workshop"),
        )
        m_sz_up = Gtk.MenuItem(label="Size: Larger (+15%)")
        m_sz_up.connect("activate", lambda _i: _adjust_mascot_scale(delta=0.15))
        m_sz_dn = Gtk.MenuItem(label="Size: Smaller (-15%)")
        m_sz_dn.connect("activate", lambda _i: _adjust_mascot_scale(delta=-0.15))
        m_sz_rst = Gtk.MenuItem(label="Size: Reset (100%)")
        m_sz_rst.connect("activate", lambda _i: _adjust_mascot_scale(reset=True))
        is_napping = sm.mood in ("sleepy", "asleep")
        m_nap = Gtk.MenuItem(label="Wake Up" if is_napping else "Take a Nap (Asleep)")

        def _toggle_nap(_i, _nap=is_napping):
            if _nap:
                sm.set_mood("idle")
                status_lbl.set_text(f"{get_profile(state['app_id'])['mascot_name']} woke up.")
            else:
                sm.set_mood("asleep")
                status_lbl.set_text(f"{get_profile(state['app_id'])['mascot_name']} is taking a nap (asleep).")

        m_nap.connect("activate", _toggle_nap)
        for bi in (m_top, m_roam, m_auto_link, m_bridge_ovr, m_qbar, m_nap, Gtk.SeparatorMenuItem(), m_sz_up, m_sz_dn, m_sz_rst, Gtk.SeparatorMenuItem(), m_ws):
            beh_sub.append(bi)
        m_beh = Gtk.MenuItem(label="Behavior & Window")
        m_beh.set_submenu(beh_sub)
        menu.append(m_beh)

        # 7. Workshops & Rooms submenu
        ws_sub = Gtk.Menu()
        m_studio = Gtk.MenuItem(label="Companion Studio & Editor...")
        m_studio.connect("activate", lambda _i: _open_companion_studio_dialog())
        m_kami = Gtk.MenuItem(label="Kami Orchestrator & Inbox...")
        m_kami.connect("activate", lambda _i: _open_kami_hub_dialog())
        m_hub = Gtk.MenuItem(label="Room Hub & Bundles...")
        m_hub.connect("activate", lambda _i: _open_room_hub_dialog())
        m_room_mode = Gtk.CheckMenuItem(label="Interactive 2D Room Mode")
        m_room_mode.set_active(bool(room_stage.enabled))
        def _on_quick_room_toggle(item):
            room_stage.enabled = bool(item.get_active())
            _save_voice_decor()
            if canvas.refresh_canvas_size():
                state["last_mascot_h"] = None
                mascot_win.resize(1, 1)
            canvas.queue_draw()
        m_room_mode.connect("toggled", _on_quick_room_toggle)
        m_decor = Gtk.MenuItem(label="Room Decor & Mini-Agents...")
        m_decor.connect("activate", lambda _i: _open_decor_dialog())
        _pmode_menu = get_practice_mode(state["app_id"])
        m_practice = None
        if _pmode_menu != "hidden":
            m_practice = Gtk.MenuItem(label=get_practice_mode_label(_pmode_menu))
            m_practice.connect("activate", lambda _i: _open_practice_dialog())
        m_copy_assets = Gtk.MenuItem(label="Copy Sprites to Room Assets")
        m_copy_assets.connect("activate", _on_copy_sprites_to_room)
        m_room = Gtk.MenuItem(label="Open Room Folder")
        m_room.connect("activate", _on_open_room)
        m_bridge_q = Gtk.MenuItem(label="Bridge Setup...")
        m_bridge_q.connect("activate", lambda _i: _open_bridge_setup_dialog(state["app_id"]))
        ws_items = [m_studio, m_kami, m_hub, m_room_mode, m_decor]
        if m_practice is not None:
            ws_items.append(m_practice)
        ws_items.extend([m_bridge_q, Gtk.SeparatorMenuItem(), m_copy_assets, m_room])
        for wi in ws_items:
            ws_sub.append(wi)
        if state["app_id"] == "firefox":
            ws_sub.append(Gtk.SeparatorMenuItem())
            m_kit_mute = Gtk.MenuItem(label="Kit: Mute Audible Tabs")
            m_kit_mute.connect(
                "activate",
                lambda _i: (
                    ipc_server.queue_bridge_action("firefox", "mute_audible_tabs"),
                    status_lbl.set_text("Queued Kit action: mute audible tabs"),
                ),
            )
            m_kit_dupes = Gtk.MenuItem(label="Kit: Close Duplicate Tabs")
            m_kit_dupes.connect(
                "activate",
                lambda _i: (
                    ipc_server.queue_bridge_action("firefox", "close_duplicate_tabs"),
                    status_lbl.set_text("Queued Kit action: close duplicate tabs"),
                ),
            )
            ws_sub.append(m_kit_mute)
            ws_sub.append(m_kit_dupes)
        m_ws_root = Gtk.MenuItem(label="Workshops & Rooms")
        m_ws_root.set_submenu(ws_sub)
        menu.append(m_ws_root)

        # 8. Settings & Quit
        m_settings = Gtk.MenuItem(label="Settings...")
        m_settings.connect("activate", _open_settings_window)
        menu.append(m_settings)
        menu.append(Gtk.SeparatorMenuItem())
        m_quit = Gtk.MenuItem(label="Quit Figures")
        m_quit.connect("activate", _quit)
        menu.append(m_quit)

        menu.attach_to_widget(mascot_win, None)
        menu.show_all()
        state["active_menu"] = menu
        return menu

    def _on_quick_menu_clicked(btn):
        menu = _build_mascot_menu()
        menu.popup_at_widget(
            btn, Gdk.Gravity.NORTH_WEST, Gdk.Gravity.SOUTH_WEST, None
        )

    def _on_mascot_click(_widget, event):
        if xeyes_ctx_check.get_active():
            interaction_tracker.note_click(button=int(event.button), x=event.x_root, y=event.y_root)
        alloc = canvas.get_allocation()
        in_resize_corner = event.x >= max(0, alloc.width - 24) and event.y >= max(0, alloc.height - 24)
        alt_held = bool(event.state & Gdk.ModifierType.MOD1_MASK)
        if (alt_held and event.button == 3) or (event.button == 1 and in_resize_corner):
            mascot_win.begin_resize_drag(
                Gdk.WindowEdge.SOUTH_EAST,
                event.button,
                int(event.x_root),
                int(event.y_root),
                event.time,
            )
            return True
        if event.button == 1:
            if state.get("pre_peek_pos") is not None:
                _set_edge_peek(False)
                if hold_btn.get_active():
                    hold_btn.set_active(False)
                return True
            if event.type == Gdk.EventType._2BUTTON_PRESS:
                _toggle_chat()
                return True
            shift_held = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
            if canvas.handle_room_press(event.x, event.y, shift_held=shift_held):
                state["roam_pause_until"] = time.monotonic() + 8.0
                return True
            state["roam_pause_until"] = time.monotonic() + 8.0
            state["roam_synced"] = False
            canvas.poke_puppet(fx=35.0 if event.x > 80 else -35.0, fy=-95.0)
            mascot_win.begin_move_drag(
                event.button, int(event.x_root), int(event.y_root), event.time
            )
            return True
        if event.button == 3:
            menu = _build_mascot_menu()
            menu.popup_at_pointer(event)
            return True
        return False

    def _on_mascot_drag_data(_widget, _ctx, _x, _y, sel_data, _info, _time):
        raw_uris = sel_data.get_uris() or []
        paths = [Path(p) for p in parse_file_uris("\n".join(raw_uris))]
        if not paths:
            return
        canvas.poke_puppet(fx=16.0, fy=-125.0)
        if sound_engine.enabled:
            try:
                sound_engine.play_blip(state["app_id"])
            except Exception:
                pass
        handled_msgs = []
        stashable = [p for p in paths if p.is_file() and not p.name.lower().endswith(".companionpack.zip")]

        def _make_stash_choice(target_paths):
            def _do_stash():
                ok_names = []
                last_dir = ""
                cur_cfg_s = _sync_cfg_from_ui()
                for tp in target_paths[:8]:
                    sr = stash_file_to_storage(tp, state["app_id"], config=cur_cfg_s)
                    if sr.get("ok"):
                        ok_names.append(Path(sr["dest"]).name)
                        last_dir = sr["downloads_dir"]
                if ok_names:
                    msg_s = f"Stashed {', '.join(ok_names)} -> {last_dir}"
                    status_lbl.set_text(msg_s)
                    _speak_in_bubble(pick_phrase(state["app_id"], "thanks"), mood="happy")
                else:
                    status_lbl.set_text("Stash failed — check Storage Room permissions.")

            return {"label": f"Stash to Storage ({len(target_paths)})", "callback": _do_stash}

        for p in paths:
            low_name = p.name.lower()
            if low_name.endswith(".companionpack.zip") or low_name.endswith(".zip"):
                try:
                    res = install_companion_pack_zip(p)
                    inst = res.get("installed") or []
                    if inst:
                        _populate_app_combo(inst[0])
                        _switch_app(inst[0], sync_combo=True)
                        handled_msgs.append(f"Installed pack(s): {', '.join(inst)}")
                except Exception as exc:
                    handled_msgs.append(f"Pack install failed: {exc}")
                continue
            if p.suffix.lower() in SUPPORTED_MIME_MAP:
                try:
                    item = load_media_file(str(p))
                    state["pending_media"].append(item)
                    _refresh_attach_bar()
                    chat_win.show_all()
                    chat_win.present()
                    ch_list = [{"label": f"Inspect {p.name}", "reply": f"Please inspect the attached file: {p.name}"}]
                    if stashable:
                        ch_list.append(_make_stash_choice(stashable))
                    _set_choices(ch_list)
                    handled_msgs.append(f"Attached {p.name}")
                except Exception as exc:
                    handled_msgs.append(f"Attach failed: {exc}")
                continue
            if p.suffix.lower() in (".py", ".json", ".svg", ".md", ".txt", ".gd", ".xml"):
                msg_buf.set_text(f"Inspect this file: {p}")
                chat_win.show_all()
                chat_win.present()
                msg_view.grab_focus()
                ch_list = [{"label": f"Inspect {p.name}", "reply": f"Inspect this file: {p}"}]
                if stashable:
                    ch_list.append(_make_stash_choice(stashable))
                _set_choices(ch_list)
                handled_msgs.append(f"Ready to inspect {p.name}")
        if not handled_msgs and stashable:
            chat_win.show_all()
            chat_win.present()
            _set_choices([_make_stash_choice(stashable)])
            handled_msgs.append(f"Caught {len(stashable)} file(s)")
        if handled_msgs:
            summary = " · ".join(handled_msgs)
            status_lbl.set_text(summary)
            _speak_in_bubble(summary[:140], mood="happy")

    def _on_sound_toggled(cb):
        sound_engine.enabled = cb.get_active()

    def _on_clear_hist(_btn):
        clear_chat_history(state["app_id"])
        _load_app_chat_history(state["app_id"])
        status_lbl.set_text(f"Cleared saved chat history for {state['app_id']}.")

    def _on_voice_mode_changed(_combo):
        if state["syncing_ui"]:
            return
        vm = voice_mode_combo.get_active_id() or "auto"
        _set_voice_mode(vm)

    def _on_bank_changed(_combo):
        if state["syncing_ui"]:
            return
        state["animalese_bank"] = bank_combo.get_active_id() or "default"
        _save_voice_decor()

    def _on_stride_changed(_spin):
        if state["syncing_ui"]:
            return
        state["voice_stride"] = max(1, min(4, int(stride_spin.get_value())))
        _save_voice_decor()

    def _on_font_changed(_combo):
        if state["syncing_ui"]:
            return
        state["bubble_font"] = font_combo.get_active_id() or ""
        _save_voice_decor()
        _apply_bubble_font(state["app_id"], {"bubble_font": state["bubble_font"]})

    def _set_sprite_fx(fx_id, persist=True):
        clean_fx = fx_id if fx_id in SPRITE_FX_CATALOG else "none"
        state["sprite_fx"] = clean_fx
        _fx_p = resolve_engine_params("fx", clean_fx, state.get("fx_params"))
        canvas.set_sprite_fx(
            clean_fx,
            float(_fx_p.get("speed", state["sprite_fx_speed"]) or state["sprite_fx_speed"]),
            float(_fx_p.get("intensity", 1.0) or 1.0),
        )
        prev_sync = state["syncing_ui"]
        state["syncing_ui"] = True
        try:
            fx_combo.set_active_id(clean_fx)
        finally:
            state["syncing_ui"] = prev_sync
        if persist:
            _save_voice_decor()
        status_lbl.set_text(f"Sprite FX: {SPRITE_FX_CATALOG.get(clean_fx, clean_fx)}")

    def _set_stage_frame(frame_id, persist=True):
        clean = frame_id if frame_id in STAGE_FRAMES else "none"
        state["stage_frame"] = clean
        canvas.set_stage_frame(clean)
        state["last_mascot_h"] = None
        mascot_win.resize(1, 1)
        if persist:
            _save_voice_decor()
        status_lbl.set_text(f"Stage frame: {STAGE_FRAMES.get(clean, clean)}")

    def _set_motion_style(style_id, persist=True):
        clean = style_id if style_id in MOTION_STYLES else "smooth"
        state["motion_style"] = clean
        canvas.set_motion_style(clean)
        canvas.configure_motion_engine(resolve_engine_params("motion", clean, state.get("motion_params")))
        if persist:
            _save_voice_decor()
        status_lbl.set_text(f"Motion style: {MOTION_STYLES.get(clean, clean)}")

    def _set_display_mode(mode_id, persist=True):
        clean = str(mode_id or "auto").strip().lower()
        if clean not in DISPLAY_MODES:
            clean = "auto"
        state["display_mode"] = clean
        prof_here = get_profile(state["app_id"])
        badge_lbl = (
            state["app_id"].upper()[:10]
            if (state["app_id"] != "pepako_puppet" and (prof_here.get("character_dir") is None or clean == "placeholder"))
            else ""
        )
        canvas.set_accessory(state.get("accessory_id", ""), badge_label=badge_lbl)
        _refresh_mascot_visibility()
        if persist:
            _save_voice_decor()
        status_lbl.set_text(f"Display mode: {DISPLAY_MODES.get(clean, clean)}")

    def _set_accessory(acc_id, persist=True):
        clean = str(acc_id or "").strip().lower()
        if clean not in ACCESSORY_CATALOG:
            clean = ""
        state["accessory_id"] = clean
        prof_here = get_profile(state["app_id"])
        badge_lbl = (
            state["app_id"].upper()[:10]
            if (
                state["app_id"] != "pepako_puppet"
                and (prof_here.get("character_dir") is None or state.get("display_mode") == "placeholder")
            )
            else ""
        )
        canvas.set_accessory(clean, badge_label=badge_lbl)
        if persist:
            _save_voice_decor()
        status_lbl.set_text(f"Hat / Mask: {ACCESSORY_CATALOG.get(clean, clean or 'None')}")

    def _open_companion_studio_dialog(_btn=None):
        dlg = Gtk.Dialog(
            title="Companion Studio & Manager",
            transient_for=chat_win,
            flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
        )
        dlg.set_default_size(760, 520)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)
        area = dlg.get_content_area()
        area.set_spacing(8)
        area.set_border_width(10)
        dlg_status = Gtk.Label(label="Manage, hand-craft, edit, and validate companions (zero AI calls required).", xalign=0.0)
        dlg_status.set_line_wrap(True)
        nb = Gtk.Notebook()

        # Tab 1: Manager
        m_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        m_box.set_border_width(8)
        mgr_list = Gtk.ListBox()
        mgr_scroll = Gtk.ScrolledWindow()
        mgr_scroll.set_vexpand(True)
        mgr_scroll.add(mgr_list)
        m_box.pack_start(mgr_scroll, True, True, 0)

        def _refresh_manager():
            for ch in list(mgr_list.get_children()):
                mgr_list.remove(ch)
            items = list_managed_companions(
                base_only=bool(state.get("base_only")),
                disabled_ids=cfg.get("disabled_companions") or [],
            )
            for item in items:
                row = Gtk.ListBoxRow()
                hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                tags = [item["source"]]
                if item["has_rig"]:
                    tags.append("rig")
                if item["has_custom_engine"]:
                    tags.append("engine")
                if not item["has_sprites"]:
                    tags.append("placeholder")
                lbl = Gtk.Label(
                    label=f"{item['mascot_name']} ({item['app_id']})  [{', '.join(tags)}] · mode={item['display_mode']}",
                    xalign=0.0,
                )
                lbl.set_hexpand(True)
                hb.pack_start(lbl, True, True, 0)
                if item["app_id"] != "pepako_puppet":
                    en_cb = Gtk.CheckButton(label="Enabled")
                    en_cb.set_active(bool(item["enabled"]))

                    def _on_en_toggled(cb, aid=item["app_id"]):
                        res = set_companion_enabled(aid, cb.get_active(), cfg=cfg)
                        if res.get("ok"):
                            try:
                                save_config(cfg)
                            except Exception:
                                pass
                            _populate_app_combo(state["app_id"])
                            dlg_status.set_text(f"{aid}: {'enabled' if cb.get_active() else 'disabled'}.")
                        else:
                            dlg_status.set_text(str(res.get("error") or "Toggle failed."))

                    en_cb.connect("toggled", _on_en_toggled)
                    hb.pack_start(en_cb, False, False, 0)
                val_b = Gtk.Button(label="Validate")

                def _on_val(_b, aid=item["app_id"]):
                    vr = validate_companion(aid)
                    dlg_status.set_text(vr["summary"])

                val_b.connect("clicked", _on_val)
                use_b = Gtk.Button(label="Switch")
                use_b.connect("clicked", lambda _b, aid=item["app_id"]: _switch_app(aid, sync_combo=True))
                hb.pack_start(val_b, False, False, 0)
                hb.pack_start(use_b, False, False, 0)
                row.add(hb)
                mgr_list.add(row)
            mgr_list.show_all()

        _refresh_manager()
        nb.append_page(m_box, Gtk.Label(label="Manager"))

        # Tab 2: Create by Hand
        c_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        c_box.set_border_width(8)
        id_entry = Gtk.Entry()
        id_entry.set_placeholder_text("app_id (e.g. godot, blender, libtas, my_bot)")
        name_entry = Gtk.Entry()
        name_entry.set_placeholder_text("Mascot name (e.g. Gearhead)")
        disp_entry = Gtk.Entry()
        disp_entry.set_placeholder_text("Display label (optional, e.g. Godot 4)")
        pats_entry = Gtk.Entry()
        pats_entry.set_placeholder_text("Process patterns comma-separated (optional, e.g. godot,godot4)")
        dm_combo = Gtk.ComboBoxText()
        for did, dlbl in DISPLAY_MODES.items():
            dm_combo.append(did, dlbl)
        dm_combo.set_active_id("placeholder")
        acc_combo = Gtk.ComboBoxText()
        for aid, albl in ACCESSORY_CATALOG.items():
            acc_combo.append(aid, albl)
        acc_combo.set_active_id("hardhat")
        eng_cb = Gtk.CheckButton(label="Include starter custom sprite_engine.py")
        mini_cb = Gtk.CheckButton(label="Include starter mini_app.json")
        mini_cb.set_active(True)
        inter_cb = Gtk.CheckButton(label="Include starter interactions.json")
        inter_cb.set_active(True)
        create_btn = Gtk.Button(label="Create Companion Pack & Room")
        for lbl_txt, widget in (
            ("App ID:", id_entry),
            ("Mascot Name:", name_entry),
            ("Display Name:", disp_entry),
            ("Process Patterns:", pats_entry),
            ("Display Mode:", dm_combo),
            ("Hat / Mask:", acc_combo),
        ):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            l = Gtk.Label(label=lbl_txt, xalign=0.0)
            l.set_width_chars(16)
            r.pack_start(l, False, False, 0)
            r.pack_start(widget, True, True, 0)
            c_box.pack_start(r, False, False, 0)
        for cb_w in (eng_cb, mini_cb, inter_cb, create_btn):
            c_box.pack_start(cb_w, False, False, 0)

        def _on_create(_b):
            raw_id = id_entry.get_text().strip()
            raw_name = name_entry.get_text().strip()
            if not raw_id:
                dlg_status.set_text("Enter an app_id first.")
                return
            pats = [p.strip() for p in pats_entry.get_text().split(",") if p.strip()]
            res = create_handcrafted_companion(
                app_id=raw_id,
                mascot_name=raw_name or raw_id.replace("_", " ").title(),
                display_name=disp_entry.get_text().strip(),
                process_patterns=pats,
                display_mode=dm_combo.get_active_id() or "placeholder",
                accessory_id=acc_combo.get_active_id() or "",
                include_custom_engine=eng_cb.get_active(),
                include_mini_app=mini_cb.get_active(),
                include_interactions=inter_cb.get_active(),
            )
            if res.get("ok"):
                _populate_app_combo(res["app_id"])
                _refresh_manager()
                _refresh_editor_apps(res["app_id"])
                _switch_app(res["app_id"], sync_combo=True)
                dlg_status.set_text(f"Created '{res['app_id']}' ({len(res['files'])} files) in {res['pack_dir']}")
            else:
                dlg_status.set_text(str(res.get("error") or "Create failed."))

        create_btn.connect("clicked", _on_create)
        nb.append_page(c_box, Gtk.Label(label="Create by Hand"))

        # Tab 3: Hand Editor
        e_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        e_box.set_border_width(8)
        top_ed = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ed_app_combo = Gtk.ComboBoxText()
        ed_file_combo = Gtk.ComboBoxText()
        for fn in STUDIO_EDITABLE_FILES:
            ed_file_combo.append(fn, fn)
        ed_file_combo.set_active_id("mini_app.json")
        ed_load_btn = Gtk.Button(label="Load")
        ed_save_btn = Gtk.Button(label="Save")
        ed_val_btn = Gtk.Button(label="Validate")
        for w in (ed_app_combo, ed_file_combo, ed_load_btn, ed_save_btn, ed_val_btn):
            top_ed.pack_start(w, w is ed_app_combo, w is ed_app_combo, 0)
        e_box.pack_start(top_ed, False, False, 0)
        ed_buf = Gtk.TextBuffer()
        ed_view = Gtk.TextView(buffer=ed_buf)
        ed_view.set_monospace(True)
        ed_scroll = Gtk.ScrolledWindow()
        ed_scroll.set_vexpand(True)
        ed_scroll.add(ed_view)
        e_box.pack_start(ed_scroll, True, True, 0)

        def _refresh_editor_apps(select_id=None):
            ed_app_combo.remove_all()
            for pid in list_profile_ids(base_only=bool(state.get("base_only"))):
                ed_app_combo.append(pid, pid)
            ed_app_combo.set_active_id(select_id or state["app_id"])

        def _load_editor_file(_w=None):
            aid = ed_app_combo.get_active_id() or state["app_id"]
            fn = ed_file_combo.get_active_id() or "mini_app.json"
            res = load_companion_file(aid, fn)
            ed_buf.set_text(res.get("content") or "")
            dlg_status.set_text(f"{'Loaded' if res.get('exists') else 'New file'}: {res.get('path')}")

        def _save_editor_file(_b=None):
            aid = ed_app_combo.get_active_id() or state["app_id"]
            fn = ed_file_combo.get_active_id() or "mini_app.json"
            start, end = ed_buf.get_bounds()
            txt = ed_buf.get_text(start, end, True)
            res = save_companion_file(aid, fn, txt)
            if res.get("ok"):
                _refresh_mini_app_bar()
                if aid == state["app_id"]:
                    _sync_voice_ui_from_room(aid)
                    _refresh_mascot_visibility()
                dlg_status.set_text(f"Saved {fn} ({res['bytes']} bytes) -> {res['path']}")
            else:
                dlg_status.set_text(str(res.get("error") or "Save failed."))

        def _validate_editor_app(_b=None):
            aid = ed_app_combo.get_active_id() or state["app_id"]
            vr = validate_companion(aid)
            dlg_status.set_text(vr["summary"])

        _refresh_editor_apps(state["app_id"])
        ed_load_btn.connect("clicked", _load_editor_file)
        ed_save_btn.connect("clicked", _save_editor_file)
        ed_val_btn.connect("clicked", _validate_editor_app)
        _load_editor_file()
        nb.append_page(e_box, Gtk.Label(label="Hand Editor"))

        # Tab 4: Visual Sprite Maker
        v_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        v_box.set_border_width(8)
        v_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        vis_app_combo = Gtk.ComboBoxText()
        for pid in list_profile_ids(base_only=bool(state.get("base_only"))):
            vis_app_combo.append(pid, pid)
        vis_app_combo.set_active_id(state["app_id"])
        vis_state_combo = Gtk.ComboBoxText()
        for st_key in STUDIO_SPRITE_STATES:
            vis_state_combo.append(st_key, st_key)
        vis_state_combo.set_active_id("idle")
        vis_onion_cb = Gtk.CheckButton(label="Onion-Skin idle")
        vis_blink_cb = Gtk.CheckButton(label="Preview Blink/Talk")
        for w in (vis_app_combo, vis_state_combo, vis_onion_cb, vis_blink_cb):
            v_top.pack_start(w, w is vis_app_combo, w is vis_app_combo, 0)
        v_box.pack_start(v_top, False, False, 0)

        v_main = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        v_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        vis_preview = Gtk.Image()
        vis_preview.set_size_request(220, 220)
        vis_dim_lbl = Gtk.Label(label="No sprite loaded", xalign=0.5)
        vis_dim_lbl.set_line_wrap(True)
        v_left.pack_start(vis_preview, False, False, 0)
        v_left.pack_start(vis_dim_lbl, False, False, 0)
        v_main.pack_start(v_left, False, False, 0)

        v_right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        vis_norm_cb = Gtk.CheckButton(label="Normalize imported sprite to 512×512 (bottom-aligned)")
        vis_norm_cb.set_active(True)
        vis_imp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        vis_replace_btn = Gtk.Button(label="Replace State Image...")
        vis_align_btn = Gtk.Button(label="Auto-Align to Idle")
        vis_imp_row.pack_start(vis_replace_btn, True, True, 0)
        vis_imp_row.pack_start(vis_align_btn, True, True, 0)
        v_right.pack_start(vis_norm_cb, False, False, 0)
        v_right.pack_start(vis_imp_row, False, False, 0)

        vis_eng_combo = Gtk.ComboBoxText()
        vis_eng_combo.append("", "(Default / Auto)")
        for mid, mlbl in MOTION_STYLES.items():
            vis_eng_combo.append(mid, mlbl)
        vis_size_spin = Gtk.SpinButton.new_with_range(96, 480, 10)
        vis_size_spin.set_value(220)
        vis_credits_entry = Gtk.Entry()
        vis_credits_entry.set_placeholder_text("Artist / source credits (optional)")
        for lbl_txt, widget in (
            ("Motion Engine:", vis_eng_combo),
            ("Display Size (px):", vis_size_spin),
            ("Credits:", vis_credits_entry),
        ):
            rr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            ll = Gtk.Label(label=lbl_txt, xalign=0.0)
            ll.set_width_chars(16)
            rr.pack_start(ll, False, False, 0)
            rr.pack_start(widget, True, True, 0)
            v_right.pack_start(rr, False, False, 0)

        vis_mesh_btn = Gtk.Button(label="Attach 3D Mesh (.glb/.obj)...")
        vis_save_meta_btn = Gtk.Button(label="Save Metadata & Reload Mascot")
        vis_export_btn = Gtk.Button(label="Export .companionpack.zip...")
        vis_act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        vis_act_row.pack_start(vis_save_meta_btn, True, True, 0)
        vis_act_row.pack_start(vis_export_btn, True, True, 0)
        v_right.pack_start(vis_mesh_btn, False, False, 0)
        v_right.pack_start(vis_act_row, False, False, 0)
        v_main.pack_start(v_right, True, True, 0)
        v_box.pack_start(v_main, True, True, 0)

        vis_state = {"timer_id": 0, "cycle_idx": 0}

        def _make_checkerboard(sz=220, tile=16):
            from PIL import Image as _PILImage

            im = _PILImage.new("RGBA", (sz, sz), (218, 222, 228, 255))
            px = im.load()
            for yy in range(sz):
                for xx in range(sz):
                    if ((xx // tile) + (yy // tile)) % 2 == 1:
                        px[xx, yy] = (186, 192, 200, 255)
            return im

        _checker_base = _make_checkerboard(220, 16)

        def _pil_to_pixbuf(pil_img):
            raw = pil_img.convert("RGBA").tobytes()
            return GdkPixbuf.Pixbuf.new_from_bytes(
                GLib.Bytes.new(raw),
                GdkPixbuf.Colorspace.RGB,
                True,
                8,
                pil_img.width,
                pil_img.height,
                pil_img.width * 4,
            )

        def _refresh_vis_preview(override_state=None):
            from PIL import Image as _PILImage

            aid = vis_app_combo.get_active_id() or state["app_id"]
            st_k = override_state or vis_state_combo.get_active_id() or "idle"
            info = inspect_companion_sprites(aid)
            st_info = (info.get("states") or {}).get(st_k) or {}
            idle_info = (info.get("states") or {}).get("idle") or {}
            comp = _checker_base.copy()
            if vis_onion_cb.get_active() and st_k != "idle" and idle_info.get("exists"):
                try:
                    with _PILImage.open(idle_info["path"]) as im_idle:
                        oi = im_idle.convert("RGBA").resize((220, 220), _PILImage.Resampling.LANCZOS)
                        alpha = oi.getchannel("A").point(lambda v: int(v * 0.45))
                        oi.putalpha(alpha)
                        comp.alpha_composite(oi)
                except Exception:
                    pass
            if st_info.get("exists"):
                try:
                    with _PILImage.open(st_info["path"]) as im_st:
                        fg = im_st.convert("RGBA").resize((220, 220), _PILImage.Resampling.LANCZOS)
                        comp.alpha_composite(fg)
                    bb = st_info.get("bbox")
                    vis_dim_lbl.set_text(
                        f"{st_k}.png · {st_info['width']}×{st_info['height']}"
                        + (f" · bbox={bb}" if bb else "")
                    )
                except Exception:
                    vis_dim_lbl.set_text(f"{st_k}.png (unreadable)")
            else:
                vis_dim_lbl.set_text(f"{st_k}.png missing (click Replace State Image...)")
            vis_preview.set_from_pixbuf(_pil_to_pixbuf(comp))

        def _load_vis_meta(_w=None):
            aid = vis_app_combo.get_active_id() or state["app_id"]
            info = inspect_companion_sprites(aid)
            vis_eng_combo.set_active_id(info.get("sprite_engine") or "")
            ds = info.get("display_size") or [220, 220]
            vis_size_spin.set_value(int(ds[0]))
            vis_credits_entry.set_text(info.get("credits") or "")
            _refresh_vis_preview()

        def _vis_cycle_tick():
            seq = ("idle", "blink", "idle", "talk")
            st_now = seq[vis_state["cycle_idx"] % len(seq)]
            vis_state["cycle_idx"] += 1
            _refresh_vis_preview(override_state=st_now)
            return True

        def _on_vis_blink_toggled(cb):
            if vis_state["timer_id"]:
                GLib.source_remove(vis_state["timer_id"])
                vis_state["timer_id"] = 0
            if cb.get_active():
                vis_state["cycle_idx"] = 0
                vis_state["timer_id"] = GLib.timeout_add(400, _vis_cycle_tick)
            else:
                _refresh_vis_preview()

        def _on_vis_replace(_b):
            aid = vis_app_combo.get_active_id() or state["app_id"]
            st_k = vis_state_combo.get_active_id() or "idle"
            fc = Gtk.FileChooserDialog(
                title=f"Choose image for {aid}/{st_k}.png",
                transient_for=dlg,
                action=Gtk.FileChooserAction.OPEN,
            )
            fc.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
            flt = Gtk.FileFilter()
            flt.set_name("Images (PNG, JPG, WebP)")
            for pat in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
                flt.add_pattern(pat)
            fc.add_filter(flt)
            if fc.run() == Gtk.ResponseType.OK:
                res = import_companion_sprite(
                    aid,
                    st_k,
                    fc.get_filename(),
                    normalize_512=vis_norm_cb.get_active(),
                    bottom_align=True,
                )
                if res.get("ok"):
                    _refresh_vis_preview()
                    dlg_status.set_text(f"Imported {aid}/{st_k}.png ({res['width']}×{res['height']})")
                else:
                    dlg_status.set_text(str(res.get("error") or "Import failed."))
            fc.destroy()

        def _on_vis_align(_b):
            aid = vis_app_combo.get_active_id() or state["app_id"]
            st_k = vis_state_combo.get_active_id() or "blink"
            res = auto_align_sprite_to_idle(aid, st_k)
            if res.get("ok"):
                _refresh_vis_preview()
                dlg_status.set_text(f"Aligned {st_k}.png to idle.png (scale={res['scale']})")
            else:
                dlg_status.set_text(str(res.get("error") or "Align failed."))

        def _on_vis_attach_mesh(_b):
            aid = vis_app_combo.get_active_id() or state["app_id"]
            fc = Gtk.FileChooserDialog(
                title=f"Attach 3D mesh for {aid}",
                transient_for=dlg,
                action=Gtk.FileChooserAction.OPEN,
            )
            fc.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
            flt = Gtk.FileFilter()
            flt.set_name("3D Meshes (.glb, .obj)")
            flt.add_pattern("*.glb")
            flt.add_pattern("*.obj")
            fc.add_filter(flt)
            if fc.run() == Gtk.ResponseType.OK:
                res = attach_companion_mesh(aid, fc.get_filename(), compact_glb=True)
                if res.get("ok"):
                    dlg_status.set_text(f"Attached {res['model_file']} ({res['bytes'] // 1024} KB) to {aid}.")
                else:
                    dlg_status.set_text(str(res.get("error") or "Mesh attach failed."))
            fc.destroy()

        def _on_vis_save_meta(_b):
            aid = vis_app_combo.get_active_id() or state["app_id"]
            res = update_companion_character_meta(
                aid,
                sprite_engine=vis_eng_combo.get_active_id() or "",
                display_size=int(vis_size_spin.get_value()),
                credits=vis_credits_entry.get_text().strip(),
            )
            if res.get("ok"):
                if aid == state["app_id"]:
                    _switch_app(aid, sync_combo=True)
                dlg_status.set_text(f"Saved character.json metadata for '{aid}'.")
            else:
                dlg_status.set_text(str(res.get("error") or "Save failed."))

        def _on_vis_export_pack(_b):
            aid = vis_app_combo.get_active_id() or state["app_id"]
            fc = Gtk.FileChooserDialog(
                title=f"Export {aid}.companionpack.zip",
                transient_for=dlg,
                action=Gtk.FileChooserAction.SAVE,
            )
            fc.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
            fc.set_current_name(f"{aid}.companionpack.zip")
            if fc.run() == Gtk.ResponseType.OK:
                try:
                    out_p = export_companion_pack([aid], Path(fc.get_filename()))
                    dlg_status.set_text(f"Exported pack -> {out_p.get('path') or fc.get_filename()}")
                except Exception as exc:
                    dlg_status.set_text(f"Export failed: {exc}")
            fc.destroy()

        vis_app_combo.connect("changed", _load_vis_meta)
        vis_state_combo.connect("changed", lambda _w: _refresh_vis_preview())
        vis_onion_cb.connect("toggled", lambda _w: _refresh_vis_preview())
        vis_blink_cb.connect("toggled", _on_vis_blink_toggled)
        vis_replace_btn.connect("clicked", _on_vis_replace)
        vis_align_btn.connect("clicked", _on_vis_align)
        vis_mesh_btn.connect("clicked", _on_vis_attach_mesh)
        vis_save_meta_btn.connect("clicked", _on_vis_save_meta)
        vis_export_btn.connect("clicked", _on_vis_export_pack)
        _load_vis_meta()
        nb.append_page(v_box, Gtk.Label(label="Visual Sprite Maker"))

        def _cleanup_studio_dlg(d, _r):
            if vis_state["timer_id"]:
                GLib.source_remove(vis_state["timer_id"])
                vis_state["timer_id"] = 0
            d.destroy()

        area.pack_start(nb, True, True, 0)
        area.pack_start(dlg_status, False, False, 0)
        dlg.connect("response", _cleanup_studio_dlg)
        dlg.show_all()

    def _on_style_changed(_combo):
        if state["syncing_ui"]:
            return
        _set_sprite_style(style_combo.get_active_id() or "")

    def _on_fx_changed(_combo):
        if state["syncing_ui"]:
            return
        _set_sprite_fx(fx_combo.get_active_id() or "none")

    attach_btn.connect("clicked", _on_attach_media)
    attach_clear_btn.connect("clicked", _clear_pending_media)
    _uri_targets = [Gtk.TargetEntry.new("text/uri-list", 0, 0)]
    for _drop_w in (attach_btn, attach_bar):
        _drop_w.drag_dest_set(Gtk.DestDefaults.ALL, _uri_targets, Gdk.DragAction.COPY)
        _drop_w.connect("drag-data-received", _on_media_drag_data_received)
    send_btn.connect("clicked", _on_send)
    msg_view.connect("key-press-event", _on_msg_key_press)
    thread_combo.connect("changed", _on_thread_changed)
    new_thread_btn.connect("clicked", _open_new_thread_dialog)
    groups_recall_btn.connect("clicked", _open_threads_dialog)
    quick_send_btn.connect("clicked", _on_quick_send)
    quick_entry.connect("activate", _on_quick_send)
    quick_chat_btn.connect("clicked", _toggle_chat)
    quick_menu_btn.connect("clicked", _on_quick_menu_clicked)
    app_combo.connect("changed", _on_app_changed)
    mode_combo.connect("changed", _on_mode_changed)
    voice_mode_combo.connect("changed", _on_voice_mode_changed)
    bank_combo.connect("changed", _on_bank_changed)
    stride_spin.connect("value-changed", _on_stride_changed)
    font_combo.connect("changed", _on_font_changed)
    style_combo.connect("changed", _on_style_changed)
    fx_combo.connect("changed", _on_fx_changed)
    check_now_btn.connect("clicked", lambda _b: _run_visual_watch_check(manual=True))
    mascot_check.connect("toggled", _on_mascot_toggled)
    sound_check.connect("toggled", _on_sound_toggled)
    def _on_roam_toggled(cb):
        if state["syncing_ui"]:
            return
        _set_roam_enabled(cb.get_active())

    def _on_mascot_enter(_widget, _event):
        state["pointer_over_mascot"] = True
        return False

    def _on_mascot_leave(_widget, event):
        if getattr(event, "detail", None) != Gdk.NotifyType.INFERIOR:
            state["pointer_over_mascot"] = False
        return False

    def _on_mascot_size_allocate(_widget, alloc):
        new_h = int(alloc.height)
        old_h = state["last_mascot_h"]
        if (
            old_h is not None
            and new_h != old_h
            and mascot_win.get_visible()
            and not state["walked_out"]
            and not state["suppress_anchor"]
        ):
            try:
                dh = new_h - old_h
                cur_x, cur_y = mascot_win.get_position()
                mascot_win.move(cur_x, max(0, cur_y - dh))
            except Exception:
                pass
        state["last_mascot_h"] = new_h

    paid_only_check.connect("toggled", _on_paid_only_toggled)
    roam_check.connect("toggled", _on_roam_toggled)
    mascot_win.connect("enter-notify-event", _on_mascot_enter)
    mascot_win.connect("leave-notify-event", _on_mascot_leave)
    mascot_win.connect("size-allocate", _on_mascot_size_allocate)
    agy_quota_btn.connect("clicked", _on_check_agy_quota)
    agy_plugins_btn.connect("clicked", _on_check_agy_plugins)
    agy_manage_btn.connect("clicked", _on_manage_agy_plugin)
    agy_themes_btn.connect("clicked", _on_list_agy_themes)
    agy_make_theme_btn.connect("clicked", _on_make_agy_theme)
    agy_rephrase_btn.connect("clicked", _on_rephrase_for_agy)
    call_back_btn.connect("clicked", _on_call_back)
    kde_profiles_btn.connect("clicked", _on_kde_list_profiles)
    kde_load_btn.connect("clicked", _on_kde_apply_profile)
    kde_save_btn.connect("clicked", _on_kde_save_profile)
    kde_doctor_btn.connect("clicked", _on_kde_doctor)
    kde_studio_btn.connect("clicked", _on_kde_theme_generator)
    kde_gui_btn.connect("clicked", _on_kde_open_gui)
    test_walkout_btn.connect("clicked", lambda _b: _trigger_walkout("Manual walkout test."))
    compact_hist_btn.connect("clicked", lambda _b: _run_compact_chat(state["app_id"]))
    clear_hist_btn.connect("clicked", _on_clear_hist)
    save_cfg_btn.connect("clicked", _on_save_cfg)
    def _open_decor_dialog(*_a):
        dlg = Gtk.Dialog(
            title=f"Room Decor & Mini-Agents — {get_profile(state['app_id'])['mascot_name']}",
            transient_for=chat_win if chat_win.get_visible() else mascot_win,
            modal=False,
        )
        dlg.set_default_size(700, 560)
        dlg.add_button("Invite Friend", 2)
        dlg.add_button("Test Hop / Orbit", 1)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)

        area = dlg.get_content_area()
        area.set_border_width(12)
        area.set_spacing(10)

        # Interactive 2D Room Mode header controls
        room_frame = Gtk.Frame(label="Interactive 2D Room Mode (Flat 2.5D Diorama)")
        room_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        room_box.set_border_width(8)
        r_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        room_en_cb = Gtk.CheckButton(label="Enable Room Mode")
        room_en_cb.set_active(bool(room_stage.enabled))
        r_top.pack_start(room_en_cb, False, False, 0)
        r_top.pack_start(Gtk.Label(label="Wallpaper:"), False, False, 0)
        wp_combo = Gtk.ComboBoxText()
        unlocked_now = get_unlocked_room_items(room_stage.bond_xp)
        for wp_it in WALLPAPER_CATALOG:
            need = int(wp_it.get("unlock_xp", 0))
            if need <= room_stage.bond_xp:
                wp_combo.append(wp_it["id"], wp_it["label"])
            else:
                wp_combo.append(wp_it["id"], f"{wp_it['label']} (Bond {need} XP)")
        wp_combo.set_active_id(room_stage.wallpaper_id if room_stage.wallpaper_id in unlocked_now["wallpapers"] else "auto")
        r_top.pack_start(wp_combo, True, True, 0)
        bond_lbl = Gtk.Label(xalign=1.0)
        bond_info = room_stage.compute_room_plan(320, 260, 160, 240, 160, 160)["bond"]
        bond_lbl.set_markup(f"<b>Bond Lv.{bond_info['level']}</b> ({bond_info['xp']} XP)")
        r_top.pack_start(bond_lbl, False, False, 0)
        room_box.pack_start(r_top, False, False, 0)

        r_opts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        pi_cb = Gtk.CheckButton(label="Playful Interrupt (snatching active tool prop pauses action)")
        pi_cb.set_active(bool(room_stage.playful_interrupt))
        r_opts.pack_start(pi_cb, False, False, 0)
        gv_cb = Gtk.CheckButton(label="Allow guest visits")
        gv_cb.set_active(bool(room_stage.guest_visits_enabled))
        r_opts.pack_start(gv_cb, False, False, 0)
        scope_tap_cb = Gtk.CheckButton(label="Live desktop audio scope (PipeWire/Pulse)")
        scope_tap_cb.set_active(bool(sound_engine.scope_monitor.desktop_tap_active))
        def _on_scope_tap_toggled(cb):
            if cb.get_active():
                ok_t, msg_t = sound_engine.scope_monitor.start_desktop_tap()
                status_lbl.set_text(msg_t)
                if not ok_t:
                    cb.set_active(False)
            else:
                sound_engine.scope_monitor.stop_desktop_tap()
                status_lbl.set_text("Live desktop audio scope stopped.")
        scope_tap_cb.connect("toggled", _on_scope_tap_toggled)
        r_opts.pack_start(scope_tap_cb, False, False, 0)
        jukebox_btn = Gtk.Button(label="Boombox: Play/Pause")
        def _on_jukebox_btn(_b):
            _pl, msg_j = room_jukebox.toggle(
                app_id=state["app_id"],
                genre=str(state.get("music_genre") or "auto"),
                scope_monitor=sound_engine.scope_monitor,
            )
            status_lbl.set_text(msg_j)
        jukebox_btn.connect("clicked", _on_jukebox_btn)
        r_opts.pack_start(jukebox_btn, False, False, 0)
        room_box.pack_start(r_opts, False, False, 0)
        room_frame.add(room_box)
        area.pack_start(room_frame, False, False, 0)

        scroll_cols = Gtk.ScrolledWindow()
        scroll_cols.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll_cols.set_min_content_height(220)
        cols = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        charm_checks = {}
        furn_checks = {}
        back_checks = {}
        fore_checks = {}
        agent_checks = {}

        def _make_col(title, catalog, active_ids, out_map, check_xp=False):
            vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            lbl = Gtk.Label(xalign=0.0)
            lbl.set_markup(f"<b>{title}</b>")
            vbox.pack_start(lbl, False, False, 2)
            for item in catalog:
                need = int(item.get("unlock_xp", 0)) if check_xp else 0
                txt = item["label"] if need <= room_stage.bond_xp else f"{item['label']} ({need} XP)"
                cb = Gtk.CheckButton(label=txt)
                cb.set_active(item["id"] in active_ids)
                if need > room_stage.bond_xp:
                    cb.set_sensitive(False)
                out_map[item["id"]] = cb
                vbox.pack_start(cb, False, False, 0)
            return vbox

        tool_items = [f for f in FURNITURE_CATALOG if f.get("category") == "tool"]
        cozy_items = [f for f in FURNITURE_CATALOG if f.get("category") == "cozy"]
        bridge_items = [f for f in FURNITURE_CATALOG if f.get("category") == "bridge"]

        cols.pack_start(_make_col("Charms (2.5D)", CHARM_CATALOG, decor_stage.pinned_charms, charm_checks), True, True, 0)
        cols.pack_start(_make_col("Room Tool Props", tool_items, room_stage.pinned_fore_prop_ids, fore_checks), True, True, 0)
        cols.pack_start(_make_col("Cozy Back Decor", cozy_items, room_stage.back_decor_ids, back_checks, check_xp=True), True, True, 0)
        cols.pack_start(_make_col("Bridge Gadgets", bridge_items, decor_stage.pinned_furniture, furn_checks), True, True, 0)
        cols.pack_start(_make_col("Mini-Agents", MINI_AGENT_CATALOG, decor_stage.pinned_agents, agent_checks), True, True, 0)
        scroll_cols.add(cols)
        area.pack_start(scroll_cols, True, True, 0)

        auto_cb = Gtk.CheckButton(label="Auto-spawn bouncy Mini-Agents on live Antigravity hooks")
        auto_cb.set_active(decor_stage.auto_hook_agents)
        area.pack_start(auto_cb, False, False, 2)

        stage_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        stage_row.pack_start(Gtk.Label(label="Stage Frame:"), False, False, 0)
        stage_combo = Gtk.ComboBoxText()
        for sf_id, sf_lbl in STAGE_FRAMES.items():
            stage_combo.append(sf_id, sf_lbl)
        stage_combo.set_active_id(state.get("stage_frame") or "none")
        stage_row.pack_start(stage_combo, True, True, 0)

        stage_row.pack_start(Gtk.Label(label="Motion:"), False, False, 0)
        motion_combo = Gtk.ComboBoxText()
        for ms_id, ms_lbl in MOTION_STYLES.items():
            motion_combo.append(ms_id, ms_lbl)
        motion_combo.set_active_id(state.get("motion_style") or "smooth")
        stage_row.pack_start(motion_combo, True, True, 0)
        area.pack_start(stage_row, False, False, 2)

        hint = Gtk.Label(
            label="Room tip: Enable Room Mode, then grab & toss foreground Tool Props! Custom PNGs in assets/decor/{furniture,wallpapers}/ override defaults.",
            xalign=0.0,
        )
        hint.set_line_wrap(True)
        area.pack_start(hint, False, False, 0)

        def _apply_decor_changes(*_w):
            decor_stage.pinned_charms = [cid for cid, cb in charm_checks.items() if cb.get_active()]
            decor_stage.pinned_furniture = [fid for fid, cb in furn_checks.items() if cb.get_active()]
            decor_stage.pinned_agents = [aid for aid, cb in agent_checks.items() if cb.get_active()]
            decor_stage.auto_hook_agents = auto_cb.get_active()
            room_stage.enabled = room_en_cb.get_active()
            sel_wp = wp_combo.get_active_id() or "auto"
            if sel_wp in unlocked_now["wallpapers"]:
                room_stage.wallpaper_id = sel_wp
            room_stage.playful_interrupt = pi_cb.get_active()
            room_stage.guest_visits_enabled = gv_cb.get_active()
            room_stage.back_decor_ids = [fid for fid, cb in back_checks.items() if cb.get_active()]
            room_stage.pinned_fore_prop_ids = [fid for fid, cb in fore_checks.items() if cb.get_active()]
            for fid in room_stage.pinned_fore_prop_ids:
                room_stage._ensure_prop_body(fid, temporary=False)
            for fid in list(room_stage.props.keys()):
                if fid not in room_stage.pinned_fore_prop_ids and not room_stage.props[fid].get("temporary"):
                    del room_stage.props[fid]
            _save_voice_decor()
            if canvas.refresh_canvas_size():
                state["last_mascot_h"] = None
                mascot_win.resize(1, 1)
            canvas.queue_draw()

        all_cbs = (
            list(charm_checks.values())
            + list(furn_checks.values())
            + list(back_checks.values())
            + list(fore_checks.values())
            + list(agent_checks.values())
            + [auto_cb, room_en_cb, pi_cb, gv_cb]
        )
        for cb in all_cbs:
            cb.connect("toggled", _apply_decor_changes)
        wp_combo.connect("changed", _apply_decor_changes)
        stage_combo.connect("changed", lambda _c: _set_stage_frame(stage_combo.get_active_id() or "none"))
        motion_combo.connect("changed", lambda _c: _set_motion_style(motion_combo.get_active_id() or "smooth"))

        def _on_resp(_d, resp_id):
            if resp_id == 1:
                decor_stage.trigger_demo_hop()
                if canvas.refresh_canvas_size():
                    state["last_mascot_h"] = None
                    mascot_win.resize(1, 1)
                canvas.queue_draw()
            elif resp_id == 2:
                room_stage.enabled = True
                room_en_cb.set_active(True)
                cand = pick_visit_candidate(state["app_id"])
                room_stage.invite_guest(cand, duration_s=50.0)
                prog = room_stage.award_bond_xp(5, reason="guest_visit")
                bond_lbl.set_markup(f"<b>Bond Lv.{prog['level']}</b> ({prog['xp_in_level']}/{prog['xp_span']} · {prog['bond_xp']} XP)")
                _save_voice_decor()
                if canvas.refresh_canvas_size():
                    state["last_mascot_h"] = None
                    mascot_win.resize(1, 1)
                canvas.queue_draw()
            else:
                dlg.destroy()

        dlg.connect("response", _on_resp)
        dlg.show_all()

    def _open_forge_packs_dialog(*_a):
        dlg = Gtk.Dialog(
            title="Companion Forge & Modular Packs",
            transient_for=chat_win if chat_win.get_visible() else mascot_win,
            modal=False,
        )
        dlg.set_default_size(640, 440)
        guide_btn = dlg.add_button("Maker Guide...", Gtk.ResponseType.HELP)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)

        def _on_open_maker_guide(_b):
            guide_path = _REPO_ROOT / "docs" / "COMPANION_MAKER_GUIDE.md"
            if guide_path.is_file():
                try:
                    subprocess.Popen(["xdg-open", str(guide_path)])
                except OSError as exc:
                    dlg_status.set_text(f"Guide: {guide_path} ({exc})")

        guide_btn.connect("clicked", _on_open_maker_guide)
        area = dlg.get_content_area()
        area.set_border_width(10)
        area.set_spacing(8)

        nb = Gtk.Notebook()
        dlg_status = Gtk.Label(label="Forge new companions (Helium AI or 0-cost starter), export bundles, or install from your server.", xalign=0.0)
        dlg_status.set_line_wrap(True)

        # Tab 1: Forge New Companion
        t1 = Gtk.Grid(column_spacing=8, row_spacing=8)
        t1.set_border_width(10)
        f_name = Gtk.Entry()
        f_name.set_placeholder_text("e.g. Hermes-tan")
        f_name.set_hexpand(True)
        f_subj = Gtk.Entry()
        f_subj.set_placeholder_text("e.g. Hermes Agent")
        f_vibe = Gtk.Entry()
        f_vibe.set_placeholder_text("e.g. dry-humored messenger fox, concise")
        f_voice = Gtk.ComboBoxText()
        for vm in VOICE_MODES:
            f_voice.append(vm, VOICE_MODE_LABELS.get(vm, vm))
        f_voice.set_active_id("auto")
        f_rag = Gtk.Entry()
        f_rag.set_placeholder_text("Optional comma-separated files, https:// docs URLs, or cmd:<tool> --help")
        f_rag.set_hexpand(True)
        f_bridge_check = Gtk.CheckButton(label="Generate app state bridge (<pack>/bridge/)")
        f_bridge_kind = Gtk.ComboBoxText()
        for bk in BRIDGE_KINDS:
            f_bridge_kind.append(bk, bk)
        f_bridge_kind.set_active_id("auto")
        f_pkg_check = Gtk.CheckButton(label="Auto-export .companionpack.zip (to ~/.config/ai_gimp_addons/exports/)")
        f_ai_sprites = Gtk.CheckButton(label="Generate Nano Banana 3 base sprite (uses Gemini API; unchecked = 0-cost starter)")
        f_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        f_btn = Gtk.Button(label="Forge & Install Companion")
        f_btn.get_style_context().add_class("suggested-action")
        f_inst_bridge_btn = Gtk.Button(label="Install Forged Bridge")
        f_inst_bridge_btn.set_sensitive(False)
        last_forged_pack_dir = [None]
        f_btn_row.pack_start(f_btn, True, True, 0)
        f_btn_row.pack_start(f_inst_bridge_btn, False, False, 0)

        t1.attach(Gtk.Label(label="Mascot Name:", xalign=1.0), 0, 0, 1, 1)
        t1.attach(f_name, 1, 0, 2, 1)
        t1.attach(Gtk.Label(label="App / Subject:", xalign=1.0), 0, 1, 1, 1)
        t1.attach(f_subj, 1, 1, 2, 1)
        t1.attach(Gtk.Label(label="Personality Vibe:", xalign=1.0), 0, 2, 1, 1)
        t1.attach(f_vibe, 1, 2, 2, 1)
        t1.attach(Gtk.Label(label="Voice Engine:", xalign=1.0), 0, 3, 1, 1)
        t1.attach(f_voice, 1, 3, 2, 1)
        t1.attach(Gtk.Label(label="RAG Sources:", xalign=1.0), 0, 4, 1, 1)
        t1.attach(f_rag, 1, 4, 2, 1)
        t1.attach(f_bridge_check, 0, 5, 2, 1)
        t1.attach(f_bridge_kind, 2, 5, 1, 1)
        t1.attach(f_pkg_check, 0, 6, 3, 1)
        t1.attach(f_ai_sprites, 0, 7, 3, 1)
        t1.attach(f_btn_row, 0, 8, 3, 1)

        def _do_install_bridge(_b):
            pdir = last_forged_pack_dir[0]
            if not pdir:
                return
            try:
                ires = install_forged_bridge(pdir)
                dlg_status.set_text(f"Installed bridge -> {ires['target_dir']} ({len(ires['installed_files'])} file(s))")
            except Exception as exc:
                dlg_status.set_text(f"Bridge install failed: {exc}")

        f_inst_bridge_btn.connect("clicked", _do_install_bridge)

        def _do_forge(_b):
            nm = f_name.get_text().strip()
            if not nm:
                dlg_status.set_text("Enter a mascot name first.")
                return
            f_btn.set_sensitive(False)
            f_inst_bridge_btn.set_sensitive(False)
            dlg_status.set_text(f"Forging '{nm}'...")
            api_key = get_api_key(cfg, "gemini") or ""
            subj = f_subj.get_text().strip()
            vibe = f_vibe.get_text().strip()
            vm = f_voice.get_active_id() or "auto"
            raw_rag = f_rag.get_text().strip()
            rag_list = [s.strip() for s in raw_rag.replace("\n", ",").split(",") if s.strip()] or None
            want_bridge = f_bridge_check.get_active()
            bk = f_bridge_kind.get_active_id() or "auto"
            want_pkg = f_pkg_check.get_active()
            want_ai = f_ai_sprites.get_active()
            esc_model = (esc_model_entry.get_text().strip() or "gemini-helium")
            from .pack_manager import sanitize_pack_id as _spid
            pkg_out = (
                Path.home() / ".config" / "ai_gimp_addons" / "exports" / f"{_spid(nm)}.companionpack.zip"
                if want_pkg
                else None
            )

            def _worker():
                try:
                    res = forge_companion_pack(
                        name=nm,
                        subject=subj,
                        vibe=vibe,
                        voice_mode=vm,
                        api_key=api_key,
                        model=esc_model,
                        generate_ai_sprites=want_ai,
                        rag_sources=rag_list,
                        include_bridge=want_bridge,
                        bridge_kind=bk,
                        package_zip_path=pkg_out,
                    )
                    err = ""
                except Exception as exc:
                    res = None
                    err = str(exc)

                def _done():
                    f_btn.set_sensitive(True)
                    if err:
                        dlg_status.set_text(f"Forge failed: {err}")
                        return False
                    _populate_app_combo(res["app_id"])
                    _refresh_export_checks()
                    _switch_app(res["app_id"], sync_combo=True)
                    parts_msg = [f"Forged '{res['app_id']}' ({res['sprites_source']})"]
                    if res.get("rag_result"):
                        parts_msg.append(f"RAG: {len(res['rag_result']['files'])} doc(s)")
                    if res.get("bridge_result"):
                        last_forged_pack_dir[0] = res["pack_dir"]
                        f_inst_bridge_btn.set_sensitive(True)
                        parts_msg.append(f"Bridge: {res['bridge_result']['bridge_kind']}")
                    if res.get("package_zip"):
                        parts_msg.append(f"Zip: {res['package_zip']['zip_path']}")
                    dlg_status.set_text(" · ".join(parts_msg))
                    return False

                GLib.idle_add(_done)

            threading.Thread(target=_worker, daemon=True).start()

        f_btn.connect("clicked", _do_forge)
        nb.append_page(t1, Gtk.Label(label="Forge (Helium AI)"))

        # Tab 2: Export Bundles & Server index.json
        t2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        t2.set_border_width(10)
        b_name_entry = Gtk.Entry()
        b_name_entry.set_placeholder_text("Optional bundle name (e.g. my_crew)")
        t2.pack_start(b_name_entry, False, False, 0)
        exp_scroll = Gtk.ScrolledWindow()
        exp_scroll.set_vexpand(True)
        exp_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        exp_scroll.add(exp_box)
        t2.pack_start(exp_scroll, True, True, 0)
        exp_checks = {}

        def _refresh_export_checks():
            for ch in exp_box.get_children():
                exp_box.remove(ch)
            exp_checks.clear()
            ext_map = discover_external_packs()
            for pid in list_profile_ids():
                prof = get_profile(pid)
                tag = " [external]" if pid in ext_map else ""
                cb = Gtk.CheckButton(label=f"{prof['display_name']} — {prof['mascot_name']} ({pid}){tag}")
                exp_checks[pid] = cb
                exp_box.pack_start(cb, False, False, 0)
            exp_box.show_all()

        _refresh_export_checks()
        t2_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        exp_zip_btn = Gtk.Button(label="Export .companionpack.zip...")
        build_idx_btn = Gtk.Button(label="Build Server index.json...")
        pkg_release_btn = Gtk.Button(label="Package Clean Repo + Pack Server...")
        rem_ext_btn = Gtk.Button(label="Remove Selected External")
        for _wb in (exp_zip_btn, build_idx_btn, pkg_release_btn, rem_ext_btn):
            t2_btns.pack_start(_wb, True, True, 0)
        t2.pack_start(t2_btns, False, False, 0)

        def _on_export_zip(_b):
            chosen = [pid for pid, cb in exp_checks.items() if cb.get_active()]
            if not chosen:
                dlg_status.set_text("Check at least one companion to export.")
                return
            fc = Gtk.FileChooserDialog(title="Export Companion Pack (.zip)", parent=dlg, action=Gtk.FileChooserAction.SAVE)
            fc.set_current_name((b_name_entry.get_text().strip() or chosen[0]) + ".companionpack.zip")
            fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Export", Gtk.ResponseType.OK)
            if fc.run() == Gtk.ResponseType.OK and fc.get_filename():
                try:
                    res = export_companion_pack(chosen, fc.get_filename(), bundle_name=b_name_entry.get_text().strip())
                    dlg_status.set_text(f"Exported {len(res['companions'])} companion(s) -> {res['zip_path']} ({res['size_bytes']} bytes)")
                except Exception as exc:
                    dlg_status.set_text(f"Export failed: {exc}")
            fc.destroy()

        def _on_build_idx(_b):
            fc = Gtk.FileChooserDialog(title="Pick Folder Containing .companionpack.zip Files", parent=dlg, action=Gtk.FileChooserAction.SELECT_FOLDER)
            fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Build index.json", Gtk.ResponseType.OK)
            if fc.run() == Gtk.ResponseType.OK and fc.get_filename():
                folder = Path(fc.get_filename())
                zips = sorted(folder.glob("*.zip"))
                out = folder / "index.json"
                doc = build_pack_server_index(zips, out_path=out)
                dlg_status.set_text(f"Built {out} with {len(doc['packs'])} pack(s) ready for your server!")
            fc.destroy()

        def _on_remove_ext(_b):
            chosen = [pid for pid, cb in exp_checks.items() if cb.get_active()]
            removed = [pid for pid in chosen if uninstall_external_pack(pid).get("removed")]
            _populate_app_combo("gimp" if state["app_id"] in removed else state["app_id"])
            _refresh_export_checks()
            dlg_status.set_text(f"Removed external pack(s): {', '.join(removed)}" if removed else "Select an [external] pack to remove.")

        def _on_pkg_release(_b):
            fc = Gtk.FileChooserDialog(
                title="Pick Output Folder for Clean Repo + Pack Server",
                parent=dlg,
                action=Gtk.FileChooserAction.SELECT_FOLDER,
            )
            fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Package", Gtk.ResponseType.OK)
            if fc.run() == Gtk.ResponseType.OK and fc.get_filename():
                out_root = Path(fc.get_filename())
                pkg_release_btn.set_sensitive(False)
                dlg_status.set_text(f"Packaging clean Figures repo + pack server into {out_root}...")

                def _worker():
                    try:
                        c_res = export_clean_figures_repo(out_root / "figures_clean", overwrite=True)
                        p_res = export_private_pack_server(out_root / "pack_server")
                        err = ""
                    except Exception as exc:
                        c_res, p_res, err = None, None, str(exc)

                    def _done():
                        pkg_release_btn.set_sensitive(True)
                        if err:
                            dlg_status.set_text(f"Package failed: {err}")
                        else:
                            dlg_status.set_text(
                                f"Packaged clean repo ({c_res['files_copied']} files, "
                                f"assets: {', '.join(c_res['included_assets'])}) + "
                                f"{p_res['pack_count']} pack(s) in {out_root}"
                            )
                        return False

                    GLib.idle_add(_done)

                threading.Thread(target=_worker, daemon=True).start()
            fc.destroy()

        exp_zip_btn.connect("clicked", _on_export_zip)
        build_idx_btn.connect("clicked", _on_build_idx)
        pkg_release_btn.connect("clicked", _on_pkg_release)
        rem_ext_btn.connect("clicked", _on_remove_ext)
        nb.append_page(t2, Gtk.Label(label="Export & Server"))

        # Tab 3: Install from Zip / Remote Server URL
        t3 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        t3.set_border_width(10)
        zip_btn = Gtk.Button(label="Install Local .companionpack.zip...")
        t3.pack_start(zip_btn, False, False, 0)
        url_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        url_entry = Gtk.Entry()
        url_entry.set_placeholder_text("https://your-server.example/companions/index.json")
        release_defaults = load_clean_release_defaults()
        default_server_url = (
            str(cfg.get("companion_pack_server_url") or "").strip()
            or str(release_defaults.get("pack_index_url") or "").strip()
            or str(release_defaults.get("pack_server_url") or "").strip()
        )
        url_entry.set_text(default_server_url)
        url_entry.set_hexpand(True)
        fetch_btn = Gtk.Button(label="Fetch Catalog")
        url_row.pack_start(url_entry, True, True, 0)
        url_row.pack_start(fetch_btn, False, False, 0)
        t3.pack_start(url_row, False, False, 0)
        rem_list = Gtk.ListBox()
        rem_scroll = Gtk.ScrolledWindow()
        rem_scroll.set_vexpand(True)
        rem_scroll.add(rem_list)
        t3.pack_start(rem_scroll, True, True, 0)

        def _on_install_zip(_b):
            fc = Gtk.FileChooserDialog(title="Install .companionpack.zip", parent=dlg, action=Gtk.FileChooserAction.OPEN)
            fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Install", Gtk.ResponseType.OK)
            if fc.run() == Gtk.ResponseType.OK and fc.get_filename():
                try:
                    res = install_companion_pack_zip(fc.get_filename())
                    _populate_app_combo(res["installed"][0] if res["installed"] else state["app_id"])
                    _refresh_export_checks()
                    dlg_status.set_text(f"Installed pack(s): {', '.join(res['installed'])}")
                except Exception as exc:
                    dlg_status.set_text(f"Install failed: {exc}")
            fc.destroy()

        def _on_fetch(_b):
            idx_url = url_entry.get_text().strip()
            if not idx_url:
                dlg_status.set_text("Enter an http(s) registry index.json URL.")
                return
            dlg_status.set_text(f"Fetching {idx_url}...")

            def _worker():
                try:
                    auth_tok = str(cfg.get("companion_pack_server_token") or "")
                    doc = fetch_remote_pack_index(idx_url, auth_token=auth_tok)
                    err = ""
                except Exception as exc:
                    doc = None
                    err = str(exc)

                def _done():
                    for ch in rem_list.get_children():
                        rem_list.remove(ch)
                    if err:
                        dlg_status.set_text(f"Fetch failed: {err}")
                        return False
                    for entry in doc.get("packs") or []:
                        row = Gtk.ListBoxRow()
                        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                        lbl = Gtk.Label(
                            label=f"{entry.get('name')} v{entry.get('version', '1.0.0')} ({', '.join(entry.get('companions') or [])})",
                            xalign=0.0,
                        )
                        ib = Gtk.Button(label="Install")
                        p_url = entry.get("url") or ""
                        p_sha = entry.get("sha256") or ""

                        def _do_inst(_btn, u=p_url, s=p_sha, base=idx_url):
                            def _iw():
                                try:
                                    auth_tok = str(cfg.get("companion_pack_server_token") or "")
                                    r = install_remote_pack(
                                        u,
                                        expected_sha256=s,
                                        auth_token=auth_tok,
                                        base_index_url=base,
                                    )
                                    e2 = ""
                                except Exception as ex2:
                                    r, e2 = None, str(ex2)
                                GLib.idle_add(lambda: (
                                    dlg_status.set_text(f"Remote install failed: {e2}" if e2 else f"Installed: {', '.join(r['installed'])}"),
                                    _populate_app_combo(r["installed"][0]) if (not e2 and r["installed"]) else None,
                                    _refresh_export_checks() if not e2 else None,
                                    False,
                                )[-1])
                            threading.Thread(target=_iw, daemon=True).start()

                        ib.connect("clicked", _do_inst)
                        hbox.pack_start(lbl, True, True, 0)
                        hbox.pack_end(ib, False, False, 0)
                        row.add(hbox)
                        rem_list.add(row)
                    rem_list.show_all()
                    cfg["companion_pack_server_url"] = idx_url
                    try:
                        save_config(cfg)
                    except Exception:
                        pass
                    dlg_status.set_text(f"Loaded {len(doc.get('packs') or [])} pack(s) from server.")
                    return False

                GLib.idle_add(_done)

            threading.Thread(target=_worker, daemon=True).start()

        zip_btn.connect("clicked", _on_install_zip)
        fetch_btn.connect("clicked", _on_fetch)
        nb.append_page(t3, Gtk.Label(label="Install / Server"))

        area.pack_start(nb, True, True, 0)
        area.pack_start(dlg_status, False, False, 0)
        dlg.connect("response", lambda d, r: d.destroy() if r != Gtk.ResponseType.HELP else None)
        dlg.show_all()

    def _build_schema_grid(category, engine_id, values_dict, on_change):
        schema = get_engine_settings_schema(category, engine_id)
        grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        grid.set_border_width(10)
        desc_txt = schema.get("description") or ""
        row_idx = 0
        if desc_txt:
            desc_lbl = Gtk.Label(label=desc_txt, xalign=0.0)
            desc_lbl.set_line_wrap(True)
            grid.attach(desc_lbl, 0, row_idx, 2, 1)
            row_idx += 1
        fields = schema.get("fields") or []
        if not fields:
            none_lbl = Gtk.Label(label="No extra parameters for this engine yet.", xalign=0.0)
            grid.attach(none_lbl, 0, row_idx, 2, 1)
            return grid
        resolved = resolve_engine_params(category, engine_id, {engine_id: dict(values_dict or {})})
        for field in fields:
            key = str(field["key"])
            lbl_txt = str(field.get("label") or key)
            kind = str(field.get("kind") or "text")
            val = resolved.get(key, field.get("default"))
            tip = str(field.get("tooltip") or "")

            def _emit(new_val, k=key):
                values_dict[k] = new_val
                if callable(on_change):
                    on_change(k, new_val)

            if kind == "bool":
                w = Gtk.CheckButton(label=lbl_txt)
                w.set_active(bool(val))
                if tip:
                    w.set_tooltip_text(tip)
                w.connect("toggled", lambda btn, _cb=_emit: _cb(bool(btn.get_active())))
                grid.attach(w, 0, row_idx, 2, 1)
            elif kind == "choice":
                w = Gtk.ComboBoxText()
                for cid, clbl in field.get("choices") or ():
                    w.append(str(cid), str(clbl))
                w.set_active_id(str(val))
                if tip:
                    w.set_tooltip_text(tip)
                w.connect("changed", lambda cmb, _cb=_emit: _cb(cmb.get_active_id() or ""))
                grid.attach(Gtk.Label(label=f"{lbl_txt}:", xalign=1.0), 0, row_idx, 1, 1)
                grid.attach(w, 1, row_idx, 1, 1)
            elif kind == "float":
                lo = float(field.get("min", 0.0))
                hi = float(field.get("max", 2.0))
                step = float(field.get("step", 0.05))
                w = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
                w.set_hexpand(True)
                w.set_digits(2)
                w.set_value(max(lo, min(hi, float(val or 0.0))))
                if tip:
                    w.set_tooltip_text(tip)
                w.connect("value-changed", lambda sc, _cb=_emit: _cb(round(float(sc.get_value()), 3)))
                grid.attach(Gtk.Label(label=f"{lbl_txt}:", xalign=1.0), 0, row_idx, 1, 1)
                grid.attach(w, 1, row_idx, 1, 1)
            elif kind == "int":
                lo = int(field.get("min", 0))
                hi = int(field.get("max", 100))
                step = max(1, int(field.get("step", 1)))
                w = Gtk.SpinButton.new_with_range(lo, hi, step)
                w.set_value(max(lo, min(hi, int(val or 0))))
                if tip:
                    w.set_tooltip_text(tip)
                w.connect("value-changed", lambda sp, _cb=_emit: _cb(int(sp.get_value())))
                grid.attach(Gtk.Label(label=f"{lbl_txt}:", xalign=1.0), 0, row_idx, 1, 1)
                grid.attach(w, 1, row_idx, 1, 1)
            else:
                w = Gtk.Entry()
                w.set_hexpand(True)
                w.set_text(str(val or ""))
                if tip:
                    w.set_tooltip_text(tip)
                w.connect("changed", lambda en, _cb=_emit: _cb(en.get_text()))
                grid.attach(Gtk.Label(label=f"{lbl_txt}:", xalign=1.0), 0, row_idx, 1, 1)
                grid.attach(w, 1, row_idx, 1, 1)
            row_idx += 1
        return grid

    def _open_fx_motion_opts_dialog(_btn=None):
        dlg = Gtk.Dialog(
            title=f"FX & Motion Settings — {get_profile(state['app_id'])['mascot_name']}",
            transient_for=chat_win,
            flags=0,
        )
        dlg.set_default_size(520, 420)
        dlg.add_button("Trigger 3D Paper Flip", 2)
        dlg.add_button("Save & Close", Gtk.ResponseType.OK)
        area = dlg.get_content_area()
        area.set_border_width(10)
        area.set_spacing(8)
        nb = Gtk.Notebook()

        fx_map = {k: dict(v) for k, v in (state.get("fx_params") or {}).items() if isinstance(v, dict)}
        mot_map = {k: dict(v) for k, v in (state.get("motion_params") or {}).items() if isinstance(v, dict)}

        # Tab 1: Sprite FX
        fx_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        fx_page.set_border_width(8)
        fx_sel = Gtk.ComboBoxText()
        for fid, flbl in SPRITE_FX_CATALOG.items():
            fx_sel.append(fid, flbl)
        fx_sel.set_active_id(str(state.get("sprite_fx") or "none"))
        fx_page.pack_start(fx_sel, False, False, 0)
        fx_slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        fx_page.pack_start(fx_slot, True, True, 0)

        def _rebuild_fx_slot():
            for ch in list(fx_slot.get_children()):
                fx_slot.remove(ch)
            fid = fx_sel.get_active_id() or "none"
            bucket = fx_map.setdefault(fid, resolve_engine_params("fx", fid, fx_map))

            def _apply_fx_live(_k=None, _v=None):
                state["sprite_fx"] = fid
                state["fx_params"] = {k: dict(v) for k, v in fx_map.items()}
                state["sprite_fx_speed"] = float(bucket.get("speed", state["sprite_fx_speed"]) or 1.0)
                canvas.set_sprite_fx(fid, state["sprite_fx_speed"], float(bucket.get("intensity", 1.0) or 1.0))

            fx_slot.pack_start(_build_schema_grid("fx", fid, bucket, _apply_fx_live), True, True, 0)
            fx_slot.show_all()

        fx_sel.connect("changed", lambda _c: (_rebuild_fx_slot(), _set_sprite_fx(fx_sel.get_active_id() or "none", persist=False)))
        _rebuild_fx_slot()
        nb.append_page(fx_page, Gtk.Label(label="Sprite FX"))

        # Tab 2: Motion Engine
        mot_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        mot_page.set_border_width(8)
        mot_sel = Gtk.ComboBoxText()
        for mid, mlbl in MOTION_STYLES.items():
            mot_sel.append(mid, mlbl)
        mot_sel.set_active_id(str(state.get("motion_style") or "smooth"))
        mot_page.pack_start(mot_sel, False, False, 0)
        mot_slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        mot_page.pack_start(mot_slot, True, True, 0)

        def _rebuild_mot_slot():
            for ch in list(mot_slot.get_children()):
                mot_slot.remove(ch)
            mid = mot_sel.get_active_id() or "smooth"
            bucket = mot_map.setdefault(mid, resolve_engine_params("motion", mid, mot_map))

            def _apply_mot_live(_k=None, _v=None):
                state["motion_style"] = mid
                state["motion_params"] = {k: dict(v) for k, v in mot_map.items()}
                canvas.configure_motion_engine(bucket)

            mot_slot.pack_start(_build_schema_grid("motion", mid, bucket, _apply_mot_live), True, True, 0)
            mot_slot.show_all()

        mot_sel.connect("changed", lambda _c: (_set_motion_style(mot_sel.get_active_id() or "smooth", persist=False), _rebuild_mot_slot()))
        _rebuild_mot_slot()
        nb.append_page(mot_page, Gtk.Label(label="Motion Engine"))

        area.pack_start(nb, True, True, 0)

        def _on_fm_resp(d, resp_id):
            if resp_id == 2:
                canvas.trigger_paper_flip(1.0)
                return
            if resp_id == Gtk.ResponseType.OK:
                state["fx_params"] = {k: dict(v) for k, v in fx_map.items()}
                state["motion_params"] = {k: dict(v) for k, v in mot_map.items()}
                fid = fx_sel.get_active_id() or "none"
                mid = mot_sel.get_active_id() or "smooth"
                fb = resolve_engine_params("fx", fid, state["fx_params"])
                state["sprite_fx_speed"] = float(fb.get("speed", state["sprite_fx_speed"]) or 1.0)
                _set_sprite_fx(fid, persist=False)
                _set_motion_style(mid, persist=False)
                _save_voice_decor()
            d.destroy()

        dlg.connect("response", _on_fm_resp)
        dlg.show_all()

    def _open_bridge_setup_dialog(app_id=None):
        target_app = str(app_id or state["app_id"]).strip().lower()
        info = inspect_bridge_setup(
            target_app,
            live_state=(state.get("app_states") or {}).get(target_app),
        )
        dlg = Gtk.Dialog(
            title=f"Bridge Setup — {info['title']}",
            transient_for=chat_win,
            flags=0,
        )
        dlg.set_default_size(560, 390)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)
        area = dlg.get_content_area()
        area.set_border_width(12)
        area.set_spacing(8)

        status_line = Gtk.Label(xalign=0.0)
        status_line.set_markup(f"<b>{GLib.markup_escape_text(info['title'])}</b>  —  status: <b>{info['status']}</b>")
        area.pack_start(status_line, False, False, 0)
        sum_lbl = Gtk.Label(label=info.get("summary") or "", xalign=0.0)
        sum_lbl.set_line_wrap(True)
        area.pack_start(sum_lbl, False, False, 0)

        diag_txt = str(info.get("diagnostic") or "").strip()
        if diag_txt:
            diag_lbl = Gtk.Label(xalign=0.0)
            diag_lbl.set_line_wrap(True)
            diag_lbl.set_markup(f"<small><b>Check:</b> {GLib.markup_escape_text(diag_txt)}</small>")
            area.pack_start(diag_lbl, False, False, 0)

        has_br = bool(info.get("has_bridge"))
        acc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        acc_row.pack_start(Gtk.Label(label="Bridge Access Level:", xalign=1.0), False, False, 0)
        acc_combo = Gtk.ComboBoxText()
        for lvl in BRIDGE_ACCESS_LEVELS:
            acc_combo.append(lvl, BRIDGE_ACCESS_LABELS.get(lvl, lvl))
        acc_combo.set_active_id(str(info.get("access_level") or get_bridge_access_level(target_app)))
        acc_row.pack_start(acc_combo, True, True, 0)
        if has_br:
            area.pack_start(acc_row, False, False, 0)

        def _open_bridge_health_dashboard(_b=None):
            h_dlg = Gtk.Dialog(
                title="All Bridges Health & Launch Dashboard",
                transient_for=dlg,
                flags=0,
            )
            h_dlg.set_default_size(680, 440)
            h_dlg.add_button("Close", Gtk.ResponseType.CLOSE)
            h_area = h_dlg.get_content_area()
            h_area.set_border_width(10)
            h_area.set_spacing(6)
            h_sw = Gtk.ScrolledWindow()
            h_sw.set_vexpand(True)
            h_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            h_status = Gtk.Label(label="Showing live/installed status across all known bridges.", xalign=0.0)
            for b_info in list_all_bridge_setups(app_states=state.get("app_states") or {}):
                aid = b_info.get("app_id") or ""
                st = str(b_info.get("status") or "unknown")
                dot = "●" if st in ("live", "installed", "connected") else "○"
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                txt_lbl = Gtk.Label(xalign=0.0)
                txt_lbl.set_markup(
                    f"<b>{dot} {GLib.markup_escape_text(b_info.get('title') or aid)}</b> "
                    f"<small>[{GLib.markup_escape_text(st)} · {GLib.markup_escape_text(str(b_info.get('access_level') or 'read_only'))}]</small>"
                )
                row.pack_start(txt_lbl, True, True, 0)
                if b_info.get("auto_installable"):
                    ib = Gtk.Button(label="Install")
                    def _do_inst(_btn, a_id=aid):
                        ok_i, msg_i = run_auto_bridge_install(a_id)
                        h_status.set_text(f"{a_id}: {'OK' if ok_i else 'ERR'} — {msg_i}")
                    ib.connect("clicked", _do_inst)
                    row.pack_start(ib, False, False, 0)
                lspec = resolve_app_launch_spec(aid, config=cfg)
                if lspec is not None:
                    lb = Gtk.Button(label="Launch")
                    def _do_ln(_btn, a_id=aid):
                        lr = launch_companion_app(a_id, config=cfg)
                        h_status.set_text(str(lr.get("message") or lr.get("error") or ""))
                    lb.connect("clicked", _do_ln)
                    row.pack_start(lb, False, False, 0)
                ob = Gtk.Button(label="Setup")
                def _do_op(_btn, a_id=aid):
                    h_dlg.destroy()
                    dlg.destroy()
                    _open_bridge_setup_dialog(a_id)
                ob.connect("clicked", _do_op)
                row.pack_start(ob, False, False, 0)
                h_list.pack_start(row, False, False, 0)
            h_sw.add(h_list)
            h_area.pack_start(h_sw, True, True, 0)
            h_area.pack_start(h_status, False, False, 0)
            h_dlg.connect("response", lambda d, _r: d.destroy())
            h_dlg.show_all()

        dash_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dash_btn = Gtk.Button(label="All Bridges Health Dashboard...")
        dash_btn.connect("clicked", _open_bridge_health_dashboard)
        dash_row.pack_start(dash_btn, False, False, 0)
        area.pack_start(dash_row, False, False, 0)

        launch_spec = resolve_app_launch_spec(target_app, config=cfg)
        if launch_spec is not None:
            l_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            l_btn = Gtk.Button(label=f"▶ Launch App ({launch_spec['label']})")

            def _do_launch_from_bridge(_b, t=target_app):
                l_res = launch_companion_app(t, config=cfg)
                feedback_lbl.set_text(str(l_res.get("message") or l_res.get("error") or ""))

            l_btn.connect("clicked", _do_launch_from_bridge)
            l_row.pack_start(l_btn, False, False, 0)
            area.pack_start(l_row, False, False, 0)

        path_txt = info.get("manifest_path") or info.get("source_dir") or info.get("helper_url") or "(not found locally)"
        path_entry = Gtk.Entry()
        path_entry.set_editable(False)
        path_entry.set_text(path_txt)
        if has_br:
            area.pack_start(path_entry, False, False, 0)

        steps_buf = Gtk.TextBuffer()
        steps_lines = [f"{i}. {s}" for i, s in enumerate(info.get("manual_steps") or (), start=1)]
        steps_buf.set_text("\n".join(steps_lines) if steps_lines else "No manual steps needed.")
        steps_view = Gtk.TextView(buffer=steps_buf)
        steps_view.set_editable(False)
        steps_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        sc = Gtk.ScrolledWindow()
        sc.set_vexpand(True)
        sc.add(steps_view)
        area.pack_start(sc, True, True, 0)

        feedback_lbl = Gtk.Label(label="", xalign=0.0)
        feedback_lbl.set_line_wrap(True)
        area.pack_start(feedback_lbl, False, False, 0)

        if target_app == "firefox":
            ff_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            ff_row.pack_start(Gtk.Label(label="Kit Privacy Mode:", xalign=1.0), False, False, 0)
            pm_combo = Gtk.ComboBoxText()
            pm_combo.append("strict", "Strict (No History/URLs)")
            pm_combo.append("domain_only", "Domain Only (Title + Host)")
            pm_combo.append("full", "Full History & URLs")
            pm_combo.append("naked", "Naked / Show Everything (Full + Page Text)")
            ff_decor = load_room_decor("firefox")
            cur_pm = str(ff_decor.get("kit_privacy_mode") or "strict").strip().lower()
            pm_combo.set_active_id(cur_pm if cur_pm in ("strict", "domain_only", "full", "naked") else "strict")

            def _on_pm_changed(cmb):
                new_pm = cmb.get_active_id() or "strict"
                d_now = load_room_decor("firefox")
                d_now["kit_privacy_mode"] = new_pm
                save_room_decor("firefox", d_now)
                feedback_lbl.set_text(f"Saved Kit Privacy Mode: {new_pm}")

            pm_combo.connect("changed", _on_pm_changed)
            ff_row.pack_start(pm_combo, True, True, 0)

            if package_kit_webext_xpi is not None and info.get("source_dir"):
                pack_xpi_btn = Gtk.Button(label="Pack Permanent .xpi")

                def _do_pack_xpi(_b):
                    res = package_kit_webext_xpi(src_dir=info["source_dir"])
                    if res.get("ok"):
                        feedback_lbl.set_text(f"Packed {res['files']} files -> {res['xpi_path']}")
                    else:
                        feedback_lbl.set_text(f"Pack failed: {res.get('error')}")

                pack_xpi_btn.connect("clicked", _do_pack_xpi)
                ff_row.pack_start(pack_xpi_btn, False, False, 0)
            area.pack_start(ff_row, False, False, 0)

            inst_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            inst_row.pack_start(Gtk.Label(label="Target Firefox Instance:", xalign=1.0), False, False, 0)
            inst_combo = Gtk.ComboBoxText()
            inst_combo.append("auto", "Auto (most recent)")
            for iid, idata in (state.get("firefox_instances") or {}).items():
                ilbl = idata.get("instance_label") or iid
                itabs = idata.get("tab_count", "?")
                inst_combo.append(iid, f"{ilbl} ({itabs} tabs)")
            cur_target = str(state.get("firefox_target_instance") or "auto")
            inst_combo.set_active_id(cur_target)
            if inst_combo.get_active_id() is None:
                inst_combo.set_active_id("auto")

            def _on_inst_changed(cmb):
                picked_i = cmb.get_active_id() or "auto"
                state["firefox_target_instance"] = picked_i
                if picked_i != "auto" and picked_i in (state.get("firefox_instances") or {}):
                    chosen_i = dict(state["firefox_instances"][picked_i])
                    chosen_i["instances"] = [
                        {
                            "instance_id": k,
                            "instance_label": v.get("instance_label") or k,
                            "browser_edition": v.get("browser_edition") or "unknown",
                            "tab_count": v.get("tab_count", 0),
                        }
                        for k, v in state["firefox_instances"].items()
                    ]
                    state["app_states"]["firefox"] = chosen_i
                    if chosen_i.get("snapshot_b64"):
                        state["snapshots"]["firefox"] = chosen_i["snapshot_b64"]
                        _refresh_snapshot_controls()
                feedback_lbl.set_text(f"Target Firefox instance -> {picked_i}")

            inst_combo.connect("changed", _on_inst_changed)
            inst_row.pack_start(inst_combo, True, True, 0)

            cap_shot_btn = Gtk.Button(label="Capture Tab Screenshot")

            def _do_cap_shot(_b):
                tgt = state.get("firefox_target_instance") or "auto"
                ipc_server.queue_bridge_action(
                    "firefox",
                    "capture_screenshot",
                    instance_id="" if tgt == "auto" else tgt,
                )
                feedback_lbl.set_text(
                    "Queued capture_screenshot (requires 'Allow safe actions' enabled in Kit Bridge popup)."
                )

            cap_shot_btn.connect("clicked", _do_cap_shot)
            inst_row.pack_start(cap_shot_btn, False, False, 0)
            area.pack_start(inst_row, False, False, 0)

        bkey = info.get("bridge_key") or ""
        sync_now_btn = None
        watch_btn = None
        if info.get("can_watch"):
            watch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            watch_row.pack_start(Gtk.Label(label="Live Watcher & Sync:", xalign=1.0), False, False, 0)
            sync_now_btn = Gtk.Button(label="Sync Now")
            watch_btn = Gtk.Button()

            def _refresh_watch_btn():
                cur_lvl = get_bridge_access_level(target_app)
                running = _bridge_watcher_running(bkey)
                watch_btn.set_label("Stop Live Watcher" if running else "Start Live Watcher")
                watch_btn.set_sensitive(running or cur_lvl != "off")
                sync_now_btn.set_sensitive(cur_lvl != "off")

            def _do_sync_now(_b):
                sync_now_btn.set_sensitive(False)
                feedback_lbl.set_text(f"Syncing {info['title']}...")

                def _sync_worker():
                    ok, msg = run_bridge_sync_once(target_app, port=ipc_server.bound_port)

                    def _sync_done():
                        sync_now_btn.set_sensitive(get_bridge_access_level(target_app) != "off")
                        fresh = inspect_bridge_setup(
                            target_app,
                            live_state=(state.get("app_states") or {}).get(target_app),
                        )
                        status_line.set_markup(
                            f"<b>{GLib.markup_escape_text(fresh['title'])}</b>  —  status: <b>{fresh['status']}</b>"
                        )
                        feedback_lbl.set_text(("OK: " if ok else "") + msg)
                        _refresh_extensions_list()
                        return False

                    GLib.idle_add(_sync_done)

                threading.Thread(target=_sync_worker, daemon=True).start()

            def _do_toggle_watch(_b):
                if _bridge_watcher_running(bkey):
                    _stop_bridge_watcher(bkey)
                    feedback_lbl.set_text(f"Stopped live watcher for {info['title']}.")
                else:
                    _ok, msg = _start_bridge_watcher(bkey, target_app, auto=False)
                    feedback_lbl.set_text(msg)
                _refresh_watch_btn()
                _refresh_extensions_list()

            _refresh_watch_btn()
            sync_now_btn.connect("clicked", _do_sync_now)
            watch_btn.connect("clicked", _do_toggle_watch)
            watch_row.pack_start(sync_now_btn, False, False, 0)
            watch_row.pack_start(watch_btn, False, False, 0)
            area.pack_start(watch_row, False, False, 0)

        def _on_acc_changed(cmb):
            picked = cmb.get_active_id() or "read_only"
            saved_lvl = set_bridge_access_level(target_app, picked)
            if saved_lvl == "off" and bkey and _bridge_watcher_running(bkey):
                _stop_bridge_watcher(bkey)
                feedback_lbl.set_text(f"Bridge access -> {saved_lvl} (stopped running watcher).")
            else:
                feedback_lbl.set_text(f"Saved Bridge Access Level: {BRIDGE_ACCESS_LABELS.get(saved_lvl, saved_lvl)}")
            if watch_btn is not None and sync_now_btn is not None:
                running = _bridge_watcher_running(bkey)
                watch_btn.set_label("Stop Live Watcher" if running else "Start Live Watcher")
                watch_btn.set_sensitive(running or saved_lvl != "off")
                sync_now_btn.set_sensitive(saved_lvl != "off")
            _refresh_extensions_list()

        acc_combo.connect("changed", _on_acc_changed)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        inst_btn = Gtk.Button(label="Auto-Install Bridge")
        inst_btn.set_sensitive(bool(info.get("auto_installable")))
        open_btn = Gtk.Button(label="Open Folder")
        open_btn.set_sensitive(bool(info.get("source_dir")))
        copy_btn = Gtk.Button(label="Copy Setup URL / Path")
        check_btn = Gtk.Button(label="Test Status")
        ask_btn = Gtk.Button(label="Ask Companion / Kami")

        def _do_inst(_b):
            ok, msg = run_auto_bridge_install(target_app)
            feedback_lbl.set_text(("OK: " if ok else "") + msg)
            _refresh_extensions_list()

        def _do_open(_b):
            src = info.get("source_dir")
            if src:
                try:
                    subprocess.Popen(["xdg-open", src])
                except Exception as exc:
                    feedback_lbl.set_text(f"Could not open folder: {exc}")

        def _do_copy(_b):
            clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            to_copy = info.get("helper_url") or path_txt
            clip.set_text(to_copy, -1)
            feedback_lbl.set_text(f"Copied: {to_copy}")

        def _do_check(_b):
            fresh = inspect_bridge_setup(
                target_app,
                live_state=(state.get("app_states") or {}).get(target_app),
            )
            status_line.set_markup(
                f"<b>{GLib.markup_escape_text(fresh['title'])}</b>  —  status: <b>{fresh['status']}</b>"
            )
            feedback_lbl.set_text(f"Checked live state: status={fresh['status']}")

        def _do_ask(_b):
            prompt = build_bridge_guidance_prompt(info)
            dlg.destroy()
            chat_win.show_all()
            _run_llm_turn(prompt, escalate=False, use_snapshot=False)

        inst_btn.connect("clicked", _do_inst)
        open_btn.connect("clicked", _do_open)
        copy_btn.connect("clicked", _do_copy)
        check_btn.connect("clicked", _do_check)
        ask_btn.connect("clicked", _do_ask)
        buttons_to_pack = (inst_btn, open_btn, copy_btn, check_btn, ask_btn) if has_br else (ask_btn,)
        for b in buttons_to_pack:
            btn_row.pack_start(b, False, False, 0)
        area.pack_start(btn_row, False, False, 0)
        dlg.connect("response", lambda d, _r: d.destroy())
        dlg.show_all()

    def _open_voice_opts_dialog(_btn=None):
        dlg = Gtk.Dialog(
            title=f"Sound Settings — {get_profile(state['app_id'])['mascot_name']}",
            transient_for=chat_win,
            flags=0,
        )
        dlg.set_default_size(580, 440)
        dlg.add_button("Test Voice", 1)
        dlg.add_button("Save & Close", Gtk.ResponseType.OK)

        box = dlg.get_content_area()
        box.set_border_width(10)
        box.set_spacing(10)

        # --- Top Global Controls ---
        top_grid = Gtk.Grid(column_spacing=10, row_spacing=6)
        vm_combo = Gtk.ComboBoxText()
        for vm in VOICE_MODES:
            vm_combo.append(vm, VOICE_MODE_LABELS.get(vm, vm))
        vm_combo.set_active_id(state["voice_mode"])

        pitch_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.50, 2.00, 0.05)
        pitch_scale.set_value(max(0.5, min(2.0, float(state.get("voice_pitch", 1.0) or 1.0))))
        pitch_scale.set_hexpand(True)
        pitch_scale.set_digits(2)

        speed_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.50, 2.00, 0.05)
        speed_scale.set_value(max(0.5, min(2.0, float(state.get("voice_speed", 1.0) or 1.0))))
        speed_scale.set_hexpand(True)
        speed_scale.set_digits(2)

        s_stride_spin = Gtk.SpinButton.new_with_range(1, 4, 1)
        s_stride_spin.set_value(int(state.get("voice_stride", 2) or 2))

        chopped_global_check = Gtk.CheckButton(
            label="Chop speech per-letter (legacy typewriter blips; unchecked = smooth continuous)"
        )
        chopped_global_check.set_active(bool(state.get("chopped_speech", False)))

        s_ipa_check = Gtk.CheckButton(label="IPA Phoneme Layer")
        s_ipa_check.set_active(bool(ipa_check.get_active()))
        s_ipa_check.set_tooltip_text("Run speech text through the composable rule-based IPA/phoneme front-end layer")

        vfx_combo = _compact_combo(Gtk.ComboBoxText())
        vfx_combo.append("none", "None (Clean)")
        vfx_combo.append("lofi_tape", "Lo-Fi Vinyl / Tape Flutter")
        vfx_combo.set_active_id(str(state.get("voice_fx_layer") or "none"))
        vfx_combo.set_tooltip_text("Composable post-FX layer applied to rendered speech WAVs")

        top_mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top_mode_row.pack_start(Gtk.Label(label="Voice Mode:", xalign=1.0), False, False, 0)
        vm_combo.set_hexpand(True)
        top_mode_row.pack_start(vm_combo, True, True, 0)
        top_mode_row.pack_start(Gtk.Label(label="Voice FX:", xalign=1.0), False, False, 0)
        top_mode_row.pack_start(vfx_combo, False, False, 0)
        box.pack_start(top_mode_row, False, False, 0)

        cadence_grid = Gtk.Grid(column_spacing=10, row_spacing=6)
        cadence_grid.set_border_width(8)
        cadence_grid.attach(Gtk.Label(label="Pitch (x):", xalign=1.0), 0, 0, 1, 1)
        cadence_grid.attach(pitch_scale, 1, 0, 2, 1)
        cadence_grid.attach(Gtk.Label(label="Stride:", xalign=1.0), 3, 0, 1, 1)
        cadence_grid.attach(s_stride_spin, 4, 0, 1, 1)
        cadence_grid.attach(Gtk.Label(label="Speed (x):", xalign=1.0), 0, 1, 1, 1)
        cadence_grid.attach(speed_scale, 1, 1, 4, 1)
        cadence_grid.attach(chopped_global_check, 0, 2, 3, 1)
        cadence_grid.attach(s_ipa_check, 3, 2, 2, 1)
        ipa_preview_lbl = Gtk.Label(xalign=0.0)
        ipa_preview_lbl.set_ellipsize(3)
        _sample_ipa = text_to_ipa("hello knight through bridge")
        ipa_preview_lbl.set_markup(
            f'<small>IPA [{get_ipa_backend_name()}]: "hello knight through bridge" → /{GLib.markup_escape_text(_sample_ipa)}/</small>'
        )
        cadence_grid.attach(ipa_preview_lbl, 0, 3, 5, 1)
        cadence_frame = Gtk.Frame(label="Playback & Cadence")
        cadence_frame.add(cadence_grid)
        box.pack_start(cadence_frame, False, False, 0)

        nb = Gtk.Notebook()
        engine_stack = Gtk.Stack()
        engine_stack.set_vhomogeneous(False)
        engine_stack.set_border_width(8)
        vparams_draft = {k: dict(v) for k, v in (state.get("voice_params") or {}).items() if isinstance(v, dict)}
        eng_tab_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        eng_tab_box.set_border_width(8)
        eng_status_lbl = Gtk.Label(label="", xalign=0.0)
        eng_status_lbl.set_line_wrap(True)

        def _rebuild_voice_engine_tab():
            for ch in list(eng_tab_box.get_children()):
                eng_tab_box.remove(ch)
            cur_vm = vm_combo.get_active_id() or "auto"
            bucket = vparams_draft.setdefault(cur_vm, resolve_engine_params("voice", cur_vm, vparams_draft))
            eng_tab_box.pack_start(
                _build_schema_grid("voice", cur_vm, bucket, None),
                False,
                False,
                0,
            )
            if cur_vm == "dandy":
                d_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                rb_btn = Gtk.Button(label="Rebuild Dandy Bank Now")
                op_btn = Gtk.Button(label="Open Bank Folder")

                def _rb_click(_b):
                    rb_btn.set_sensitive(False)
                    eng_status_lbl.set_text("Building Dandy WAV bank...")
                    raw_cf = str(bucket.get("custom_fillers") or "")
                    raw_ce = str(bucket.get("custom_endings") or "")
                    cf = [x.strip() for x in raw_cf.split(",") if x.strip()] or None
                    ce = [x.strip() for x in raw_ce.split(",") if x.strip()] or None
                    src_m = str(bucket.get("source") or "auto")
                    ak = get_api_key(cfg, "gemini") or ""
                    t_voice = tts_voice_combo.get_child().get_text().strip() or "Kore"
                    t_model = tts_model_combo.get_active_id() or GEMINI_TTS_MODELS[0]
                    app_here = state["app_id"]

                    def _w():
                        try:
                            fn = make_gemini_dandy_tts_fn(ak, t_voice, t_model) if (src_m == "gemini_tts" and ak) else None
                            clips = build_dandy_wav_bank(
                                app_here,
                                overwrite=True,
                                source=src_m,
                                custom_fillers=cf,
                                custom_endings=ce,
                                tts_fn=fn,
                                api_key=ak,
                                tts_voice=t_voice,
                                tts_model=t_model,
                            )
                            note = f"Rebuilt {len(clips)} Dandy clips ({src_m}) in {dandy_bank_dir(app_here)}."
                        except Exception as exc:
                            note = f"Rebuild failed: {exc}"
                        GLib.idle_add(lambda: (rb_btn.set_sensitive(True), eng_status_lbl.set_text(note), False)[-1])

                    threading.Thread(target=_w, daemon=True).start()

                def _op_click(_b):
                    folder = dandy_bank_dir(state["app_id"])
                    folder.mkdir(parents=True, exist_ok=True)
                    subprocess.Popen(["xdg-open", str(folder)])

                rb_btn.connect("clicked", _rb_click)
                op_btn.connect("clicked", _op_click)
                d_row.pack_start(rb_btn, False, False, 0)
                d_row.pack_start(op_btn, False, False, 0)
                eng_tab_box.pack_start(d_row, False, False, 0)
            elif cur_vm == "music_snippets":
                m_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                op_sn = Gtk.Button(label="Open Snippets Folder")
                tst_sn = Gtk.Button(label="Test Riff Now")

                def _op_sn(_b):
                    sdir = ensure_room(state["app_id"])["room_dir"] / "sounds" / "snippets"
                    sdir.mkdir(parents=True, exist_ok=True)
                    subprocess.Popen(["xdg-open", str(sdir)])

                op_sn.connect("clicked", _op_sn)
                tst_sn.connect("clicked", lambda _b: (_commit_voice_opts() and _on_test_voice(None)))
                m_row.pack_start(op_sn, False, False, 0)
                m_row.pack_start(tst_sn, False, False, 0)
                eng_tab_box.pack_start(m_row, False, False, 0)
            eng_tab_box.pack_start(eng_status_lbl, False, False, 0)
            eng_tab_box.show_all()

        engine_stack.add_named(eng_tab_box, "schema")
        nb.append_page(engine_stack, Gtk.Label(label="Voice Engine"))

        # --- Tab 1: GibberLink ---
        gl_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        gl_grid.set_border_width(12)
        gg_bin = find_ggwave_binary()
        gl_backend_txt = (
            f"Backend: Real ggwave-to-file ({gg_bin})"
            if gg_bin is not None
            else "Backend: Built-in MFSK-16 (ggwave-to-file not found)"
        )
        gl_backend_lbl = Gtk.Label(label=gl_backend_txt, xalign=0.0)
        gl_backend_lbl.set_line_wrap(True)
        gl_proto_combo = Gtk.ComboBoxText()
        for pid, plabel in GIBBERLINK_PROTOCOLS.items():
            gl_proto_combo.append(str(pid), f"{pid} — {plabel}")
        cur_proto = str(int(state.get("gibberlink_protocol", 1)))
        if cur_proto not in {str(k) for k in GIBBERLINK_PROTOCOLS}:
            cur_proto = "1"
        gl_proto_combo.set_active_id(cur_proto)
        gl_hs_check = Gtk.CheckButton(label="Enable dual-agent handshake sound before message")
        gl_hs_check.set_active(bool(state.get("gibberlink_handshake", True)))
        gl_grid.attach(gl_backend_lbl, 0, 0, 2, 1)
        gl_grid.attach(Gtk.Label(label="Protocol:", xalign=1.0), 0, 1, 1, 1)
        gl_grid.attach(gl_proto_combo, 1, 1, 1, 1)
        gl_grid.attach(gl_hs_check, 0, 2, 2, 1)
        engine_stack.add_named(gl_grid, "gibberlink")

        # --- Tab 2: UTAU / Vocaloid ---
        ut_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        ut_grid.set_border_width(12)
        utau_combo = Gtk.ComboBoxText()
        utau_combo.append(UTAU_FORMANT_PRESET_ID, "Built-in Formant Synth (Weird Retro)")
        utau_combo.append("", "(Auto — First Installed Bank or Formant)")
        utau_banks = discover_utau_banks(app_id=state["app_id"])
        for bname in sorted(utau_banks.keys()):
            utau_combo.append(bname, bname)
        cur_ut = str(state.get("utau_bank") or "")
        if cur_ut and cur_ut != UTAU_FORMANT_PRESET_ID and cur_ut not in utau_banks:
            cur_ut = ""
        utau_combo.set_active_id(cur_ut)
        ut_hint = Gtk.Label(
            label=(
                f"Found {len(utau_banks)} voicebank(s). Drop extracted folders into "
                f"assets/voices/utau/, rooms/{state['app_id']}/sounds/utau/, or ~/Desktop/other stuff/utau/."
            ),
            xalign=0.0,
        )
        ut_hint.set_line_wrap(True)
        ut_grid.attach(Gtk.Label(label="Voicebank / Preset:", xalign=1.0), 0, 0, 1, 1)
        ut_grid.attach(utau_combo, 1, 0, 1, 1)
        ut_grid.attach(ut_hint, 0, 1, 2, 1)
        engine_stack.add_named(ut_grid, "utau")

        # --- Tab 3: Bytebeat ---
        bb_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        bb_grid.set_border_width(12)
        bb_combo = Gtk.ComboBoxText()
        for pid, info in BYTEBEAT_PRESETS.items():
            bb_combo.append(pid, f"[AST] {info['label']}")
        bb_files = discover_bytebeat_files(app_id=state["app_id"])
        for fkey in sorted(bb_files.keys()):
            bb_combo.append(fkey, f"[JS] {fkey.replace('file:', '')}")
        cur_bb = str(state.get("bytebeat_preset") or "42_melody")
        if cur_bb not in BYTEBEAT_PRESETS and cur_bb not in bb_files:
            cur_bb = "42_melody"
        bb_combo.set_active_id(cur_bb)

        bb_rate_combo = Gtk.ComboBoxText()
        for rval in (8000, 11025, 22050, 32000, 44100, 48000):
            bb_rate_combo.append(str(rval), f"{rval} Hz")
        cur_rate = str(int(state.get("bytebeat_rate", 8000) or 8000))
        if cur_rate not in ("8000", "11025", "22050", "32000", "44100", "48000"):
            cur_rate = "8000"
        bb_rate_combo.set_active_id(cur_rate)

        bb_entry = Gtk.Entry()
        bb_entry.set_placeholder_text("Optional custom AST formula using t and c (overrides preset)")
        bb_entry.set_text(state["bytebeat_formula"])
        bb_entry.set_hexpand(True)
        bb_err_lbl = Gtk.Label(xalign=0.0)

        def _validate_bb_live(_entry=None):
            raw = bb_entry.get_text().strip()
            if not raw:
                bb_err_lbl.set_text("")
                return True
            try:
                validate_bytebeat_formula(raw)
                bb_err_lbl.set_text("Formula OK")
                return True
            except ValueError as exc:
                bb_err_lbl.set_text(f"Error: {exc}")
                return False

        bb_entry.connect("changed", _validate_bb_live)
        bb_chop_check = Gtk.CheckButton(
            label="Chopped per-letter cadence (unchecked = smooth continuous flow)"
        )
        bb_chop_check.set_active(bool(state.get("bytebeat_chopped", False)))
        bb_hint = Gtk.Label(
            label=(
                f"Found {len(bb_files)} .txt/.js bytebeat file(s) in assets/voices/bytebeat/ & "
                "~/Desktop/other stuff/bytebeat/ (run async via isolated Node VM)."
            ),
            xalign=0.0,
        )
        bb_hint.set_line_wrap(True)
        bb_grid.attach(Gtk.Label(label="Preset / File:", xalign=1.0), 0, 0, 1, 1)
        bb_grid.attach(bb_combo, 1, 0, 1, 1)
        bb_grid.attach(Gtk.Label(label="Sample Rate:", xalign=1.0), 0, 1, 1, 1)
        bb_grid.attach(bb_rate_combo, 1, 1, 1, 1)
        bb_grid.attach(Gtk.Label(label="Custom Formula:", xalign=1.0), 0, 2, 1, 1)
        bb_grid.attach(bb_entry, 1, 2, 1, 1)
        bb_grid.attach(bb_err_lbl, 1, 3, 1, 1)
        bb_grid.attach(bb_chop_check, 0, 4, 2, 1)
        bb_grid.attach(bb_hint, 0, 5, 2, 1)
        engine_stack.add_named(bb_grid, "bytebeat")

        # --- Tab 4: Amiga / Tracker ---
        tr_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        tr_grid.set_border_width(12)
        all_mods = discover_tracker_modules(app_id=state["app_id"])
        composers = sorted({m.parent.name for m in all_mods}, key=str.lower)

        comp_combo = Gtk.ComboBoxText()
        comp_combo.append("__all__", f"(All Composers — {len(all_mods)} tracks)")
        comp_combo.append(TRACKER_FALLBACK_PRESET_ID, "Built-in Amiga Paula Synth")
        for cname in composers:
            comp_combo.append(cname, cname)

        mod_combo = Gtk.ComboBoxText()
        mod_combo.set_hexpand(True)
        samp_combo = Gtk.ComboBoxText()
        samp_combo.set_hexpand(True)

        cur_mod = str(state.get("tracker_mod_file") or "")
        initial_comp = "__all__"
        if cur_mod == TRACKER_FALLBACK_PRESET_ID:
            initial_comp = TRACKER_FALLBACK_PRESET_ID
        elif cur_mod:
            for mp in all_mods:
                if str(mp) == cur_mod or mp.name == cur_mod:
                    initial_comp = mp.parent.name
                    cur_mod = str(mp)
                    break
        comp_combo.set_active_id(initial_comp)

        tr_play_combo = Gtk.ComboBoxText()
        tr_play_combo.append("blips", "Sample Blips (Instrument Pitch-Shift)")
        tr_play_combo.append("snippet", "Live Channel Snippet (libopenmpt)")
        cur_tpm = str(state.get("tracker_play_mode") or "blips")
        tr_play_combo.set_active_id(cur_tpm if cur_tpm in ("blips", "snippet") else "blips")

        tr_ch_entry = Gtk.Entry()
        tr_ch_entry.set_placeholder_text("e.g. 1,2 or 1-3 or all")
        tr_ch_entry.set_text(str(state.get("tracker_channels") or "1,2"))
        tr_ch_lbl = Gtk.Label(label="", xalign=0.0)

        def _populate_samples(_c=None, keep_idx=None):
            selected_mod = mod_combo.get_active_id() or ""
            samp_combo.remove_all()
            samp_combo.append("-1", "Auto (Best Melodic Sample)")
            if selected_mod and selected_mod != TRACKER_FALLBACK_PRESET_ID and Path(selected_mod).is_file():
                for s_idx, s_name in list_tracker_sample_names(Path(selected_mod))[:64]:
                    samp_combo.append(str(s_idx), f"#{s_idx}: {s_name}")
                n_ch = get_tracker_channel_count(Path(selected_mod))
                tr_ch_lbl.set_text(f"Track has {n_ch} channel(s)." if n_ch > 0 else "")
            else:
                tr_ch_lbl.set_text("")
            target_idx = str(int(state.get("tracker_sample_idx", -1) if keep_idx is None else keep_idx))
            if not samp_combo.set_active_id(target_idx):
                samp_combo.set_active_id("-1")

        def _populate_mods(_c=None, select_path=None):
            chosen_comp = comp_combo.get_active_id() or "__all__"
            mod_combo.remove_all()
            if chosen_comp == TRACKER_FALLBACK_PRESET_ID:
                mod_combo.append(TRACKER_FALLBACK_PRESET_ID, "Built-in Amiga Paula Synth")
                mod_combo.set_active_id(TRACKER_FALLBACK_PRESET_ID)
                _populate_samples(keep_idx=-1)
                return
            mod_combo.append("", "(Auto — First Track)")
            mod_combo.append(TRACKER_FALLBACK_PRESET_ID, "Built-in Amiga Paula Synth")
            filtered = all_mods if chosen_comp == "__all__" else [m for m in all_mods if m.parent.name == chosen_comp]
            for mp in filtered:
                mod_combo.append(str(mp), f"{mp.parent.name} / {mp.name}" if chosen_comp == "__all__" else mp.name)
            target = cur_mod if select_path is None else select_path
            if not mod_combo.set_active_id(target):
                mod_combo.set_active_id("")
            _populate_samples()

        comp_combo.connect("changed", lambda _c: _populate_mods(select_path=""))
        mod_combo.connect("changed", lambda _c: _populate_samples(keep_idx=-1))
        _populate_mods(select_path=cur_mod)

        tr_grid.attach(Gtk.Label(label="Composer / Preset:", xalign=1.0), 0, 0, 1, 1)
        tr_grid.attach(comp_combo, 1, 0, 1, 1)
        tr_grid.attach(Gtk.Label(label="Module File:", xalign=1.0), 0, 1, 1, 1)
        tr_grid.attach(mod_combo, 1, 1, 1, 1)
        tr_grid.attach(Gtk.Label(label="Playback Mode:", xalign=1.0), 0, 2, 1, 1)
        tr_grid.attach(tr_play_combo, 1, 2, 1, 1)
        tr_grid.attach(Gtk.Label(label="Active Channels:", xalign=1.0), 0, 3, 1, 1)
        tr_ch_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        tr_ch_box.pack_start(tr_ch_entry, True, True, 0)
        tr_ch_box.pack_start(tr_ch_lbl, False, False, 0)
        tr_grid.attach(tr_ch_box, 1, 3, 1, 1)
        tr_grid.attach(Gtk.Label(label="Instrument Sample:", xalign=1.0), 0, 4, 1, 1)
        tr_grid.attach(samp_combo, 1, 4, 1, 1)
        tr_hint = Gtk.Label(
            label="Scans assets/voices/amiga/, ~/Desktop/other stuff/mods/, and rooms/<app>/sounds/mods/ recursively.",
            xalign=0.0,
        )
        tr_hint.set_line_wrap(True)
        tr_grid.attach(tr_hint, 0, 5, 2, 1)
        engine_stack.add_named(tr_grid, "tracker_mod")

        # --- Tab 5: Animalese & Gemini TTS ---
        at_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        at_grid.set_border_width(12)
        at_bank_combo = Gtk.ComboBoxText()
        at_banks = list_animalese_banks(app_id=state["app_id"])
        for bn in sorted(at_banks.keys()) or ["default"]:
            at_bank_combo.append(bn, bn)
        at_bank_combo.set_active_id(state["animalese_bank"] if state["animalese_bank"] in at_banks else (next(iter(at_banks.keys()), "default")))

        tts_model_combo = Gtk.ComboBoxText()
        for tm in GEMINI_TTS_MODELS:
            tts_model_combo.append(tm, tm)
        tts_model_combo.set_active_id(state["tts_model"] if state["tts_model"] in GEMINI_TTS_MODELS else GEMINI_TTS_MODELS[0])

        tts_voice_combo = Gtk.ComboBoxText.new_with_entry()
        for tv in GEMINI_TTS_VOICES:
            tts_voice_combo.append(tv, tv)
        tts_voice_combo.get_child().set_text(state["tts_voice"] or "Kore")

        anim_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        anim_grid.set_border_width(12)
        anim_grid.attach(Gtk.Label(label="Animalese Bank:", xalign=1.0), 0, 0, 1, 1)
        anim_grid.attach(at_bank_combo, 1, 0, 1, 1)
        engine_stack.add_named(anim_grid, "animalese")

        tts_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        tts_grid.set_border_width(12)
        tts_grid.attach(Gtk.Label(label="Gemini TTS Model:", xalign=1.0), 0, 0, 1, 1)
        tts_grid.attach(tts_model_combo, 1, 0, 1, 1)
        tts_grid.attach(Gtk.Label(label="Gemini TTS Voice:", xalign=1.0), 0, 1, 1, 1)
        tts_grid.attach(tts_voice_combo, 1, 1, 1, 1)
        engine_stack.add_named(tts_grid, "gemini_tts")

        # --- Tab 6: Mood Overrides ---
        mood_grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        mood_grid.set_border_width(12)
        mood_grid.attach(Gtk.Label(label="Mood", xalign=0.0), 0, 0, 1, 1)
        mood_grid.attach(Gtk.Label(label="Voice Mode", xalign=0.0), 1, 0, 1, 1)
        mood_grid.attach(Gtk.Label(label="Preset / Override", xalign=0.0), 2, 0, 1, 1)
        mood_grid.attach(Gtk.Label(label="Pitch (0=Def)", xalign=0.0), 3, 0, 1, 1)
        mood_widgets = {}
        cur_mood_map = state.get("mood_voice_map") or {}
        for r_idx, m_name in enumerate(VOICE_OVERRIDE_MOODS, start=1):
            ov = cur_mood_map.get(m_name) or {}
            m_vm = Gtk.ComboBoxText()
            m_vm.append("", "(Default)")
            for vm in VOICE_MODES:
                m_vm.append(vm, vm)
            m_vm.set_active_id(str(ov.get("voice_mode") or ""))

            m_pre = Gtk.ComboBoxText()
            m_pre.append("", "(Default)")
            for pid, info in BYTEBEAT_PRESETS.items():
                m_pre.append(f"bb:{pid}", f"BB: {info['label']}")
            for fkey in sorted(bb_files.keys()):
                m_pre.append(f"bb:{fkey}", f"JS: {fkey.replace('file:', '')}")
            m_pre.append(f"utau:{UTAU_FORMANT_PRESET_ID}", "UTAU: Formant Synth")
            m_pre.append(f"mod:{TRACKER_FALLBACK_PRESET_ID}", "MOD: Amiga Paula Synth")
            pre_sel = ""
            if ov.get("bytebeat_preset"):
                pre_sel = f"bb:{ov['bytebeat_preset']}"
            elif ov.get("utau_bank") == UTAU_FORMANT_PRESET_ID:
                pre_sel = f"utau:{UTAU_FORMANT_PRESET_ID}"
            elif ov.get("tracker_mod_file") == TRACKER_FALLBACK_PRESET_ID:
                pre_sel = f"mod:{TRACKER_FALLBACK_PRESET_ID}"
            if not m_pre.set_active_id(pre_sel):
                m_pre.set_active_id("")

            m_pitch = Gtk.SpinButton.new_with_range(0.0, 2.0, 0.05)
            m_pitch.set_digits(2)
            m_pitch.set_value(float(ov.get("voice_pitch") or 0.0))

            m_test_btn = Gtk.Button(label="Test")
            m_test_btn.connect(
                "clicked",
                lambda _b, mn=m_name: (_commit_voice_opts() and _on_test_voice(None, mood=mn)),
            )

            mood_grid.attach(Gtk.Label(label=m_name.capitalize(), xalign=0.0), 0, r_idx, 1, 1)
            mood_grid.attach(m_vm, 1, r_idx, 1, 1)
            mood_grid.attach(m_pre, 2, r_idx, 1, 1)
            mood_grid.attach(m_pitch, 3, r_idx, 1, 1)
            mood_grid.attach(m_test_btn, 4, r_idx, 1, 1)
            mood_widgets[m_name] = (m_vm, m_pre, m_pitch)
        mood_scroll = Gtk.ScrolledWindow()
        mood_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        mood_scroll.add(mood_grid)
        nb.append_page(mood_scroll, Gtk.Label(label="Mood Overrides"))

        _dedicated_stack_modes = ("gibberlink", "utau", "bytebeat", "tracker_mod", "animalese", "gemini_tts")

        def _sync_voice_engine_stack():
            cur_vm = vm_combo.get_active_id() or "auto"
            if cur_vm in _dedicated_stack_modes:
                engine_stack.set_visible_child_name(cur_vm)
            else:
                _rebuild_voice_engine_tab()
                engine_stack.set_visible_child_name("schema")

        vm_combo.connect("changed", lambda _c: _sync_voice_engine_stack())
        _sync_voice_engine_stack()
        box.pack_start(nb, True, True, 0)

        def _commit_voice_opts():
            cur_vm_chk = vm_combo.get_active_id() or "auto"
            if cur_vm_chk == "bytebeat" and not _validate_bb_live():
                nb.set_current_page(0)
                engine_stack.set_visible_child_name("bytebeat")
                return False
            chosen_vm = cur_vm_chk
            state["voice_mode"] = chosen_vm
            state["voice_params"] = {k: dict(v) for k, v in vparams_draft.items()}
            state["voice_fx_layer"] = str(vfx_combo.get_active_id() or "none")
            ipa_check.set_active(bool(s_ipa_check.get_active()))
            ms_p = state["voice_params"].get("music_snippets")
            if isinstance(ms_p, dict) and ms_p.get("music_genre"):
                state["music_genre"] = str(ms_p["music_genre"])
                music_genre_combo.set_active_id(state["music_genre"])
            state["voice_pitch"] = round(float(pitch_scale.get_value()), 2)
            state["voice_speed"] = round(float(speed_scale.get_value()), 2)
            state["voice_stride"] = max(1, min(4, int(s_stride_spin.get_value())))
            state["gibberlink_protocol"] = int(gl_proto_combo.get_active_id() or "1")
            state["gibberlink_handshake"] = bool(gl_hs_check.get_active())
            state["utau_bank"] = utau_combo.get_active_id() or ""
            state["bytebeat_preset"] = bb_combo.get_active_id() or "42_melody"
            state["bytebeat_rate"] = int(bb_rate_combo.get_active_id() or "8000")
            state["bytebeat_chopped"] = bool(bb_chop_check.get_active())
            state["chopped_speech"] = bool(chopped_global_check.get_active())
            state["bytebeat_formula"] = bb_entry.get_text().strip()
            chosen_mod = mod_combo.get_active_id()
            if chosen_mod is None:
                chosen_mod = ""
            state["tracker_mod_file"] = chosen_mod
            state["tracker_play_mode"] = tr_play_combo.get_active_id() or "blips"
            state["tracker_channels"] = tr_ch_entry.get_text().strip() or "1,2"
            state["tracker_sample_idx"] = int(samp_combo.get_active_id() or "-1")
            state["animalese_bank"] = at_bank_combo.get_active_id() or state["animalese_bank"]
            state["tts_model"] = tts_model_combo.get_active_id() or GEMINI_TTS_MODELS[0]
            state["tts_voice"] = tts_voice_combo.get_child().get_text().strip() or "Kore"

            new_mood_map = {}
            for m_name, (m_vm, m_pre, m_pitch) in mood_widgets.items():
                entry = {}
                mv = m_vm.get_active_id() or ""
                if mv:
                    entry["voice_mode"] = mv
                mp = m_pre.get_active_id() or ""
                if mp.startswith("bb:"):
                    entry["bytebeat_preset"] = mp[3:]
                elif mp.startswith("utau:"):
                    entry["utau_bank"] = mp[5:]
                elif mp.startswith("mod:"):
                    entry["tracker_mod_file"] = mp[4:]
                pv = round(float(m_pitch.get_value()), 2)
                if pv > 0.0:
                    entry["voice_pitch"] = pv
                if entry:
                    new_mood_map[m_name] = entry
            state["mood_voice_map"] = new_mood_map

            prev_sync = state["syncing_ui"]
            state["syncing_ui"] = True
            try:
                voice_mode_combo.set_active_id(chosen_vm)
                stride_spin.set_value(state["voice_stride"])
                bank_combo.set_active_id(state["animalese_bank"])
            finally:
                state["syncing_ui"] = prev_sync
            _save_voice_decor()
            return True

        def _on_vo_resp(_d, resp_id):
            if resp_id == 1:
                if _commit_voice_opts():
                    _on_test_voice(None)
            elif resp_id == Gtk.ResponseType.OK:
                if _commit_voice_opts():
                    dlg.destroy()
            else:
                dlg.destroy()

        dlg.connect("response", _on_vo_resp)
        dlg.show_all()
        _sync_voice_engine_stack()

    def _open_practice_dialog(*_args):
        cur_pmode = get_practice_mode(state["app_id"])
        p_state = {
            "track_id": state["app_id"],
            "selected_cid": None,
            "last_generated_png": None,
            "syncing": False,
        }
        dlg_title = (
            "Workflow Quests & Checklist"
            if cur_pmode == "quests"
            else "Practice Roadmap & Adaptive Mastery Rank"
        )
        dlg = Gtk.Dialog(title=dlg_title, transient_for=chat_win)
        dlg.set_default_size(820, 640)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)
        body = dlg.get_content_area()
        body.set_spacing(8)
        body.set_border_width(10)

        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top_bar.pack_start(Gtk.Label(label="Track:"), False, False, 0)
        track_combo = Gtk.ComboBoxText()
        built_in_tracks = list_available_tracks()
        known_ids = {tid for tid, _lbl in built_in_tracks}
        for tid, tlbl in built_in_tracks:
            track_combo.append(tid, tlbl)
        if state["app_id"] not in known_ids:
            prof = get_profile(state["app_id"])
            suffix = "Workflow Quests" if cur_pmode == "quests" else "Custom Room"
            track_combo.append(state["app_id"], f"{prof['display_name']} ({suffix})")
        track_combo.set_active_id(state["app_id"])
        top_bar.pack_start(track_combo, False, False, 0)

        rank_lbl = Gtk.Label(label="", xalign=0.0)
        rank_lbl.set_hexpand(True)
        top_bar.pack_start(rank_lbl, True, True, 0)

        open_json_btn = Gtk.Button(label="Open JSON")
        top_bar.pack_start(open_json_btn, False, False, 0)
        body.pack_start(top_bar, False, False, 0)

        tier_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        post_grad_check = Gtk.CheckButton(label="Studio / Post-Grad Tiers")
        post_grad_check.set_no_show_all(True)
        next_tier_btn = Gtk.Button(label="Generate Next Tier")
        next_tier_btn.set_tooltip_text("Ask the companion to design 3 harder Tier N+1 drills/quests (falls back offline automatically)")
        offline_tier_btn = Gtk.Button(label="Offline Tier")
        offline_tier_btn.set_tooltip_text("Append 3 zero-token offline Tier N+1 drills/quests immediately")
        tier_bar.pack_start(post_grad_check, False, False, 0)
        tier_spacer = Gtk.Label(label="")
        tier_spacer.set_hexpand(True)
        tier_bar.pack_start(tier_spacer, True, True, 0)
        tier_bar.pack_start(offline_tier_btn, False, False, 0)
        tier_bar.pack_start(next_tier_btn, False, False, 0)
        body.pack_start(tier_bar, False, False, 0)

        active_drill_lbl = Gtk.Label(label="", xalign=0.0)
        active_drill_lbl.set_line_wrap(True)
        body.pack_start(active_drill_lbl, False, False, 0)

        # Scrollable checklist
        list_store = Gtk.ListStore(bool, str, str, str, str, bool)  # done, id, tier, title, goal+hint, is_custom
        tree = Gtk.TreeView(model=list_store)
        tog_r = Gtk.CellRendererToggle()
        tree.append_column(Gtk.TreeViewColumn("Done", tog_r, active=0))
        tree.append_column(Gtk.TreeViewColumn("Tier", Gtk.CellRendererText(), text=2))
        tree.append_column(Gtk.TreeViewColumn("Challenge", Gtk.CellRendererText(), text=3))
        goal_r = Gtk.CellRendererText()
        goal_r.set_property("wrap-mode", 2)  # Pango.WrapMode.WORD_CHAR
        goal_r.set_property("wrap-width", 420)
        col_g = Gtk.TreeViewColumn("Goal / Tip", goal_r, text=4)
        col_g.set_expand(True)
        tree.append_column(col_g)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        scroll.add(tree)
        body.pack_start(scroll, True, True, 0)

        # Add/Delete custom challenge row
        custom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        c_title_entry = Gtk.Entry()
        c_title_entry.set_placeholder_text("Custom drill or quest title...")
        c_goal_entry = Gtk.Entry()
        c_goal_entry.set_placeholder_text("Concrete goal or constraint...")
        c_tier_spin = Gtk.SpinButton.new_with_range(1, 99, 1)
        c_tier_spin.set_value(1)
        c_add_btn = Gtk.Button(label="Add Custom")
        c_del_btn = Gtk.Button(label="Delete Selected Custom")
        c_del_btn.set_sensitive(False)
        custom_box.pack_start(c_title_entry, True, True, 0)
        custom_box.pack_start(c_goal_entry, True, True, 0)
        custom_box.pack_start(Gtk.Label(label="Tier:"), False, False, 0)
        custom_box.pack_start(c_tier_spin, False, False, 0)
        custom_box.pack_start(c_add_btn, False, False, 0)
        custom_box.pack_start(c_del_btn, False, False, 0)
        body.pack_start(custom_box, False, False, 0)

        # GIMP procedural practice image bar
        gimp_prac_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        gimp_prac_bar.set_no_show_all(True)
        gimp_prac_bar.pack_start(Gtk.Label(label="Practice Canvas:"), False, False, 0)
        prac_combo = Gtk.ComboBoxText()
        for pid, plbl, _pdesc in GIMP_PRACTICE_CANVASES:
            prac_combo.append(pid, plbl)
        prac_combo.set_active(0)
        gen_png_btn = Gtk.Button(label="Generate Practice PNG")
        open_gimp_btn = Gtk.Button(label="Open in GIMP")
        open_gimp_btn.set_sensitive(False)
        gimp_prac_bar.pack_start(prac_combo, True, True, 0)
        gimp_prac_bar.pack_start(gen_png_btn, False, False, 0)
        gimp_prac_bar.pack_start(open_gimp_btn, False, False, 0)
        body.pack_start(gimp_prac_bar, False, False, 0)

        # Grade & Assign Next Task bar (shown for craft tracks; hidden for lightweight utility quests)
        grade_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        grade_box.set_no_show_all(True)
        grade_notes_entry = Gtk.Entry()
        grade_notes_entry.set_placeholder_text("Optional notes on what you tried (uses canvas snapshot if ready)...")
        grade_btn = Gtk.Button(label="Grade My Work (AI Rank & Next Drill)")
        grade_btn.get_style_context().add_class("suggested-action")
        grade_box.pack_start(grade_notes_entry, True, True, 0)
        grade_box.pack_start(grade_btn, False, False, 0)
        body.pack_start(grade_box, False, False, 0)

        p_status = Gtk.Label(label="Each companion room keeps its own editable learning_progress.json.", xalign=0.0)
        p_status.set_line_wrap(True)
        body.pack_start(p_status, False, False, 0)

        def _refresh_practice_view():
            tid = p_state["track_id"]
            doc = load_companion_progress(tid)
            summ = summarize_companion_progress(tid, progress=doc)
            is_quest = summ.get("mode") == "quests"
            if is_quest:
                rank_lbl.set_markup(
                    f"<b>Workflow Quests</b> · {summ['completed_count']}/{summ['total_count']} ({summ['pct']:.0f}%)"
                )
            else:
                nxt_xp = f"/{summ['next_xp']}" if summ.get("next_xp") else " (MAX)"
                rank_lbl.set_markup(
                    f"<b>{summ['rank']}</b> ({summ['xp']}{nxt_xp} XP) · "
                    f"{summ['completed_count']}/{summ['total_count']} ({summ['pct']:.0f}%)"
                )
            ad = summ.get("active_drill")
            if is_quest:
                active_drill_lbl.set_text("Practical checklist for this tool — click 'Generate Next Tier' or 'Offline Tier' anytime to add more.")
            elif isinstance(ad, dict) and ad.get("title"):
                active_drill_lbl.set_markup(
                    f"<b>Assigned Drill:</b> {ad['title']} — {ad.get('goal', '')} "
                    f"<i>({ad.get('hint', '')})</i>"
                )
            else:
                active_drill_lbl.set_text("No AI-assigned drill yet — click 'Grade My Work' or 'Generate Next Tier' for tailored tasks.")

            p_state["syncing"] = True
            try:
                if summ.get("post_grad_available"):
                    post_grad_check.set_active(bool(summ.get("post_grad_unlocked")))
                    _show_widget_tree(post_grad_check)
                else:
                    post_grad_check.hide()
                list_store.clear()
                comp = doc.get("completed") or {}
                for ch in get_track_challenges(tid, progress=doc, track_override=tid):
                    gtxt = ch.get("goal", "")
                    if ch.get("hint"):
                        gtxt = f"{gtxt} [{ch['hint']}]"
                    tag_sfx = "*" if ch.get("custom") else ("+" if ch.get("post_grad") else "")
                    tag = f"T{ch['tier']}{tag_sfx}"
                    list_store.append([ch["id"] in comp, ch["id"], tag, ch["title"], gtxt, bool(ch.get("custom"))])
            finally:
                p_state["syncing"] = False

            dlg.set_title("Workflow Quests & Checklist" if is_quest else "Practice Roadmap & Adaptive Mastery Rank")
            next_tier_num = int(summ.get("highest_tier", 1) or 1) + 1
            next_tier_btn.set_label(f"Generate Tier {next_tier_num}")
            offline_tier_btn.set_label(f"Offline Tier {next_tier_num}")

            if tid == "gimp":
                _show_widget_tree(gimp_prac_bar)
            else:
                gimp_prac_bar.hide()

            if is_quest:
                grade_box.hide()
            else:
                _show_widget_tree(grade_box)

        def _on_post_grad_toggled(cb):
            if p_state["syncing"]:
                return
            set_post_grad_unlocked(p_state["track_id"], unlocked=bool(cb.get_active()))
            _refresh_practice_view()

        def _on_offline_tier(_btn):
            tid = p_state["track_id"]
            doc = load_companion_progress(tid)
            summ = summarize_companion_progress(tid, progress=doc)
            existing_titles = [
                c["title"] for c in get_track_challenges(tid, progress=doc, include_post_grad=True)
            ]
            nt = int(summ.get("highest_tier", 1) or 1) + 1
            drills = generate_offline_next_tier(tid, nt, existing_titles=existing_titles)
            added = append_generated_tier_challenges(tid, drills, tier=nt)
            _refresh_practice_view()
            p_status.set_text(f"Added {len(added)} offline Tier {nt} item(s) to {tid}/learning_progress.json.")

        def _on_generate_next_tier(_btn):
            tid = p_state["track_id"]
            doc = load_companion_progress(tid)
            summ = summarize_companion_progress(tid, progress=doc)
            all_ch = get_track_challenges(tid, progress=doc, include_post_grad=True)
            comp = doc.get("completed") or {}
            done_titles = [c["title"] for c in all_ch if c["id"] in comp]
            existing_titles = [c["title"] for c in all_ch]
            nt = int(summ.get("highest_tier", 1) or 1) + 1
            prompt = build_next_tier_prompt(
                tid,
                summ,
                completed_titles=done_titles,
                next_tier=nt,
                room_memory=load_room_memory(tid),
                app_state_summary=str((state.get("app_states") or {}).get(tid, {}).get("summary") or ""),
            )
            cur_cfg = dict(_sync_cfg_from_ui())
            next_tier_btn.set_sensitive(False)
            offline_tier_btn.set_sensitive(False)
            p_status.set_text(f"Generating Tier {nt} challenges for {tid}...")

            def _gen_worker():
                source = "AI"
                try:
                    res = ask_companion(
                        user_message=prompt,
                        app_id=state["app_id"],
                        config=cur_cfg,
                        app_state=state["app_states"].get(state["app_id"]),
                        allow_memory_write=False,
                    )
                    drills = parse_next_tier_response(res.get("text") or "", default_tier=nt)
                    if not drills:
                        source = "offline fallback"
                        drills = generate_offline_next_tier(tid, nt, existing_titles=existing_titles)
                except Exception:
                    source = "offline fallback"
                    drills = generate_offline_next_tier(tid, nt, existing_titles=existing_titles)

                def _gen_done():
                    next_tier_btn.set_sensitive(True)
                    offline_tier_btn.set_sensitive(True)
                    added = append_generated_tier_challenges(tid, drills, tier=nt)
                    msg = f"Added {len(added)} Tier {nt} item(s) ({source}): " + ", ".join(a["title"] for a in added)
                    p_status.set_text(msg)
                    _append_chat("Roadmap", msg)
                    _refresh_practice_view()
                    return False

                GLib.idle_add(_gen_done)

            threading.Thread(target=_gen_worker, daemon=True).start()

        def _on_track_changed(_combo):
            nid = track_combo.get_active_id()
            if nid:
                p_state["track_id"] = nid
                p_state["selected_cid"] = None
                c_del_btn.set_sensitive(False)
                _refresh_practice_view()

        def _on_row_toggled(_r, path_str):
            if p_state["syncing"]:
                return
            itr = list_store.get_iter(path_str)
            cur = bool(list_store.get_value(itr, 0))
            cid = list_store.get_value(itr, 1)
            toggle_challenge_done(p_state["track_id"], cid, done=not cur)
            _refresh_practice_view()

        def _on_sel_changed(sel):
            model, itr = sel.get_selected()
            if itr is None:
                p_state["selected_cid"] = None
                c_del_btn.set_sensitive(False)
                return
            p_state["selected_cid"] = model.get_value(itr, 1)
            c_del_btn.set_sensitive(bool(model.get_value(itr, 5)))

        def _on_add_custom(_btn):
            title = c_title_entry.get_text().strip()
            if not title:
                p_status.set_text("Enter a custom drill title first.")
                return
            add_custom_challenge(
                p_state["track_id"],
                title=title,
                goal=c_goal_entry.get_text().strip(),
                tier=int(c_tier_spin.get_value()),
            )
            c_title_entry.set_text("")
            c_goal_entry.set_text("")
            _refresh_practice_view()
            p_status.set_text(f"Added custom drill '{title}' to {p_state['track_id']}/learning_progress.json.")

        def _on_del_custom(_btn):
            cid = p_state["selected_cid"]
            if cid and delete_custom_challenge(p_state["track_id"], cid):
                p_state["selected_cid"] = None
                c_del_btn.set_sensitive(False)
                _refresh_practice_view()
                p_status.set_text("Deleted custom drill.")

        def _on_open_json(_btn):
            jp = get_room_progress_path(p_state["track_id"])
            if not jp.is_file():
                save_doc = load_companion_progress(p_state["track_id"])
                from .practice import save_companion_progress

                save_companion_progress(p_state["track_id"], save_doc)
            try:
                subprocess.Popen(["xdg-open", str(jp)])
            except OSError as exc:
                p_status.set_text(f"JSON path: {jp} ({exc})")

        def _on_gen_png(_btn):
            pid = prac_combo.get_active_id() or "muddy_landscape"
            try:
                out_p = generate_gimp_practice_image(pid)
                p_state["last_generated_png"] = out_p
                open_gimp_btn.set_sensitive(True)
                p_status.set_text(f"Generated practice PNG: {out_p}")
            except Exception as exc:
                p_status.set_text(f"Practice PNG generation failed: {exc}")

        def _on_open_gimp(_btn):
            p = p_state.get("last_generated_png")
            if p and Path(p).is_file():
                try:
                    subprocess.Popen(["gimp", str(p)])
                except OSError as exc:
                    p_status.set_text(f"Could not launch GIMP: {exc}")

        def _on_grade_work(_btn):
            tid = p_state["track_id"]
            doc = load_companion_progress(tid)
            summ = summarize_companion_progress(tid, progress=doc)
            sel_ch = None
            if p_state["selected_cid"]:
                for ch in get_track_challenges(tid, progress=doc, track_override=tid):
                    if ch["id"] == p_state["selected_cid"]:
                        sel_ch = ch
                        break
            if sel_ch is None:
                sel_ch = summ.get("active_drill") or summ.get("next_challenge")
            prompt = build_practice_grade_prompt(
                tid, summ, active_challenge=sel_ch, user_notes=grade_notes_entry.get_text()
            )
            cur_cfg = dict(_sync_cfg_from_ui())
            snap_b64 = state["snapshots"].get(state["app_id"])
            grade_btn.set_sensitive(False)
            p_status.set_text(f"Grading '{(sel_ch or {}).get('title', 'free practice')}'...")

            def _grade_worker():
                try:
                    res = ask_companion(
                        user_message=prompt,
                        app_id=state["app_id"],
                        config=cur_cfg,
                        app_state=state["app_states"].get(state["app_id"]),
                        snapshot_b64=snap_b64,
                        escalate=bool(snap_b64),
                        mode_id="roast",
                        allow_memory_write=False,
                    )
                    parsed = parse_practice_grade_response(res.get("text") or "")
                    err = ""
                except Exception as exc:
                    parsed = None
                    err = str(exc)

                def _grade_done():
                    grade_btn.set_sensitive(True)
                    if err or parsed is None:
                        p_status.set_text(f"Grading failed: {err}")
                        return False
                    rec = record_practice_grade(
                        tid,
                        task_id=(sel_ch or {}).get("id", "free_drill"),
                        grade=parsed["grade"],
                        score=parsed["score"],
                        feedback=parsed["feedback"],
                        next_task=parsed.get("next_task"),
                    )
                    rk = rec["rank"]
                    nt_txt = f" Next: {parsed['next_task']['title']}." if parsed.get("next_task") else ""
                    summary_msg = (
                        f"[{parsed['grade']} · {parsed['score']}/100 · +{rec['grade_entry']['xp_gain']} XP -> {rk['rank']}] "
                        f"{parsed['feedback']}{nt_txt}"
                    )
                    p_status.set_text(summary_msg)
                    _append_chat("Practice Rank", summary_msg)
                    _speak_in_bubble(summary_msg, mood="happy" if parsed["score"] >= 70 else "thinking")
                    _refresh_practice_view()
                    return False

                GLib.idle_add(_grade_done)

            threading.Thread(target=_grade_worker, daemon=True).start()

        track_combo.connect("changed", _on_track_changed)
        post_grad_check.connect("toggled", _on_post_grad_toggled)
        offline_tier_btn.connect("clicked", _on_offline_tier)
        next_tier_btn.connect("clicked", _on_generate_next_tier)
        tog_r.connect("toggled", _on_row_toggled)
        tree.get_selection().connect("changed", _on_sel_changed)
        c_add_btn.connect("clicked", _on_add_custom)
        c_del_btn.connect("clicked", _on_del_custom)
        open_json_btn.connect("clicked", _on_open_json)
        gen_png_btn.connect("clicked", _on_gen_png)
        open_gimp_btn.connect("clicked", _on_open_gimp)
        grade_btn.connect("clicked", _on_grade_work)

        _refresh_practice_view()
        dlg.show_all()
        if p_state["track_id"] != "gimp":
            gimp_prac_bar.hide()
        dlg.run()
        dlg.destroy()

    test_voice_btn.connect("clicked", _on_test_voice)
    voice_opts_btn.connect("clicked", _open_voice_opts_dialog)
    practice_btn.connect("clicked", _open_practice_dialog)
    decor_btn.connect("clicked", _open_decor_dialog)
    copy_room_assets_btn.connect("clicked", _on_copy_sprites_to_room)
    open_room_btn.connect("clicked", _on_open_room)
    save_mem_btn.connect("clicked", _on_save_mem)
    clear_snap_btn.connect("clicked", _on_clear_snap)
    bubble_event_box.connect("button-press-event", _on_bubble_click)
    canvas.connect("button-press-event", _on_mascot_click)
    canvas.drag_dest_set(Gtk.DestDefaults.ALL, _uri_targets, Gdk.DragAction.COPY)
    canvas.connect("drag-data-received", _on_mascot_drag_data)
    stop_btn.connect("clicked", _on_stop_clicked)
    rewind_btn.connect("clicked", _on_rewind_clicked)
    rollforward_btn.connect("clicked", _on_rollforward_clicked)
    undo_edit_btn.connect("clicked", _on_undo_edit_clicked)
    def _set_edge_peek(enable):
        try:
            if enable:
                if not edge_peek_check.get_active() or state.get("pre_peek_pos") is not None:
                    return
                wx, wy = mascot_win.get_position()
                ww, _wh = mascot_win.get_size()
                state["pre_peek_pos"] = (wx, wy)
                mon_x, mon_w = 0, 1920
                disp = Gdk.Display.get_default()
                gdk_w = mascot_win.get_window()
                if disp is not None and gdk_w is not None:
                    mon = disp.get_monitor_at_window(gdk_w)
                    if mon is not None:
                        geo = mon.get_geometry()
                        mon_x, mon_w = geo.x, geo.width
                center_x = wx + ww * 0.5
                edge_x = (mon_x + mon_w - int(ww * 0.48)) if center_x >= (mon_x + mon_w * 0.5) else (mon_x - int(ww * 0.52))
                mascot_win.move(int(edge_x), int(wy))
                state["roam_pause_until"] = time.monotonic() + 86400.0
            else:
                prev_pos = state.get("pre_peek_pos")
                state["pre_peek_pos"] = None
                if prev_pos is not None:
                    mascot_win.move(int(prev_pos[0]), int(prev_pos[1]))
                    state["roam_pause_until"] = time.monotonic() + 2.0
        except Exception:
            pass

    def _on_refresh_phrases_btn(_b=None):
        cur_app = state["app_id"]
        cur_cfg = dict(_sync_cfg_from_ui())
        req_paid = bool(state.get("require_paid_model", False))
        refresh_phrases_btn.set_sensitive(False)
        settings_status_lbl.set_text(f"Writing fresh offline phrases for {cur_app}...")

        def _worker():
            res = refresh_phrases_with_llm(cur_app, config=cur_cfg, require_paid_model=req_paid)

            def _done():
                refresh_phrases_btn.set_sensitive(True)
                if res.get("ok"):
                    settings_status_lbl.set_text(
                        f"Added {res.get('added_count', 0)} fresh offline phrase(s) -> {res.get('path')}"
                    )
                else:
                    settings_status_lbl.set_text(f"Phrase refresh failed: {res.get('error')}")
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    refresh_phrases_btn.connect("clicked", _on_refresh_phrases_btn)

    hold_btn.connect(
        "toggled",
        lambda b: (
            proactive_ctrl.set_hold(b.get_active()),
            _set_edge_peek(b.get_active()),
            gesture_btns["quiet"].set_active(b.get_active())
            if gesture_btns["quiet"].get_active() != b.get_active()
            else None,
            status_lbl.set_text("Hold / DND ON (proactive check-ins paused)." if b.get_active() else "Hold / DND OFF."),
        ),
    )
    def _on_crew_picker(_b=None):
        cur_app = state["app_id"]
        decor_c = load_room_decor(cur_app)
        cur_set = set(decor_c.get("corridor_partners") or ())
        dlg = Gtk.Dialog(title="Corridor Crew (up to 3 extra companions)", transient_for=chat_win, modal=True)
        dlg.set_default_size(340, 380)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save Crew", Gtk.ResponseType.OK)
        box = dlg.get_content_area()
        box.set_border_width(10)
        box.set_spacing(6)
        sibs_here = get_companion_siblings(cur_app, limit=3)
        if sibs_here:
            sib_btn = Gtk.Button(
                label=f"Select Siblings ({', '.join(get_profile(s)['mascot_name'] for s in sibs_here)})"
            )
            box.pack_start(sib_btn, False, False, 0)
        sc = Gtk.ScrolledWindow()
        sc.set_vexpand(True)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        checks = {}
        for pid in list_profile_ids(base_only=bool(state.get("base_only"))):
            if pid == cur_app:
                continue
            cb = Gtk.CheckButton(label=f"{get_profile(pid)['mascot_name']} ({pid})")
            cb.set_active(pid in cur_set)
            inner.pack_start(cb, False, False, 0)
            checks[pid] = cb
        if sibs_here:
            def _pick_sibs(_b):
                for _k, _cb in checks.items():
                    _cb.set_active(_k in sibs_here)
            sib_btn.connect("clicked", _pick_sibs)
        sc.add(inner)
        box.pack_start(sc, True, True, 0)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            chosen = [pid for pid, cb in checks.items() if cb.get_active()][:3]
            decor_c["corridor_partners"] = chosen
            save_room_decor(cur_app, decor_c)
            status_lbl.set_text(f"Corridor Crew updated ({len(chosen)} extra partner(s)).")
        dlg.destroy()

    crew_btn.connect("clicked", _on_crew_picker)

    def _on_peek_gesture(_b=None):
        cur_app = state["app_id"]
        silent_obs.add(cur_app, "User tapped 👀 Peek", kind="gesture")
        if cur_app == "firefox":
            tgt = state.get("firefox_target_instance") or "auto"
            ipc_server.queue_bridge_action(
                "firefox",
                "capture_screenshot",
                instance_id="" if tgt == "auto" else tgt,
            )
            status_lbl.set_text("Peeking — capturing live Firefox screenshot...")

            def _wait_and_peek():
                time.sleep(2.4)
                GLib.idle_add(
                    lambda: (
                        _run_llm_turn(
                            "Take a quick peek at what's on my tab right now.",
                            escalate=escalate_check.get_active(),
                            use_snapshot=bool(state["snapshots"].get(cur_app)),
                        ),
                        False,
                    )[1]
                )

            threading.Thread(target=_wait_and_peek, daemon=True).start()
            return
        _run_llm_turn(
            "Take a quick peek at what I have open right now.",
            escalate=escalate_check.get_active(),
            use_snapshot=bool(state["snapshots"].get(cur_app)),
        )

    def _on_interact_gesture(_b=None):
        silent_obs.add(state["app_id"], "User tapped 🤝 Interact / poked companion", kind="gesture")
        res_i = autonomy.pick_unprompted(
            state["app_id"],
            time.monotonic(),
            load_room_decor(state["app_id"]),
            force=True,
            available_states=(state.get("pack") or {}).get("available_states"),
        )
        if res_i:
            _execute_special_interaction(res_i)
            status_lbl.set_text("Triggered companion interaction (0 API cost).")
        else:
            canvas.poke_puppet(fx=24.0, fy=-115.0)
            sm.set_mood("happy")
            status_lbl.set_text("Poked companion (0 API cost).")

    gesture_btns["peek"].connect("clicked", _on_peek_gesture)
    gesture_btns["interact"].connect("clicked", _on_interact_gesture)
    gesture_btns["thanks"].connect(
        "clicked",
        lambda _b: (
            sm.set_mood("happy"),
            canvas.poke_puppet(fx=24.0, fy=-115.0),
            sound_engine.play_blip(state["app_id"]) if sound_engine.enabled else None,
            silent_obs.add(state["app_id"], "User tapped 👍 Thanks", kind="gesture"),
            _append_chat("Gesture", "👍 Thanks logged (companion will remember on next reply)."),
            status_lbl.set_text("Sent 👍 Thanks (logged, 0 API cost)."),
        ),
    )
    gesture_btns["wait"].connect(
        "clicked",
        lambda _b: (
            proactive_ctrl.snooze(300.0),
            silent_obs.add(state["app_id"], "User tapped ⏳ Wait (snoozed check-ins 5 min)", kind="gesture"),
            _append_chat("Gesture", "⏳ Wait 5m logged."),
            _speak_in_bubble(pick_phrase(state["app_id"], "wait"), mood="thinking"),
            status_lbl.set_text("Snoozed check-ins for 5 min (logged, 0 API cost)."),
        ),
    )
    gesture_btns["quiet"].connect(
        "toggled",
        lambda b: (
            hold_btn.set_active(b.get_active()) if hold_btn.get_active() != b.get_active() else None,
            silent_obs.add(
                state["app_id"],
                "User turned Quiet/Hold ON" if b.get_active() else "User turned Quiet/Hold OFF",
                kind="gesture",
            ) if not state.get("syncing_ui") else None,
            sm.set_mood("sleepy") if (b.get_active() and not state["busy"]) else None,
        ),
    )
    gesture_btns["brb"].connect(
        "clicked",
        lambda _b: (
            hold_btn.set_active(True),
            silent_obs.add(state["app_id"], "User stepped away (☕ BRB)", kind="gesture"),
            _append_chat("Gesture", "☕ BRB logged."),
            _speak_in_bubble(pick_phrase(state["app_id"], "brb"), mood="asleep"),
            setattr(sm, "post_speak_mood", "asleep"),
            status_lbl.set_text("BRB mode ON (logged, Hold enabled, 0 API cost)."),
        ),
    )
    msg_buf.connect(
        "changed",
        lambda _b: (
            proactive_ctrl.note_user_typing(),
            state.__setitem__("last_activity_ts", time.monotonic()),
            _reschedule_debounce_if_pending(),
        ),
    )
    for _m2_cb in (
        proactive_check,
        ipa_check,
        fresh_maturity_check,
        xeyes_gaze_check,
        xeyes_ctx_check,
        micro_rx_check,
        random_checks_check,
        circadian_check,
        debounce_toggle,
        two_beat_check,
        gemma_reporter_check,
        auto_title_check,
        ambient_banter_check,
        edge_peek_check,
    ):
        _m2_cb.connect("toggled", lambda _c: None if state.get("syncing_ui") else _save_voice_decor())
    tone_lean_combo.connect("changed", lambda _c: None if state.get("syncing_ui") else _save_voice_decor())
    music_genre_combo.connect("changed", lambda _c: None if state.get("syncing_ui") else _save_voice_decor())
    corridor_combo.connect("changed", lambda _c: None if state.get("syncing_ui") else _save_voice_decor())
    narrator_spin.connect("value-changed", lambda _s: None if state.get("syncing_ui") else _save_voice_decor())

    def _on_build_dandy_bank(_b=None):
        cur_app = state["app_id"]
        build_dandy_btn.set_sensitive(False)
        settings_status_lbl.set_text(f"Building Dandy WAV bank for {cur_app}...")

        def _dandy_worker():
            try:
                clips = build_dandy_wav_bank(cur_app, overwrite=False)
                sample_dir = str(next(iter(clips.values())).parent) if clips else ""
                msg = f"Built {len(clips)} Dandy WAV clips for {cur_app} ({sample_dir})."
            except Exception as exc:
                msg = f"Dandy WAV bank failed: {exc}"

            def _dandy_done():
                build_dandy_btn.set_sensitive(True)
                settings_status_lbl.set_text(msg)
                status_lbl.set_text(msg)
                return False

            GLib.idle_add(_dandy_done)

        threading.Thread(target=_dandy_worker, daemon=True).start()

    build_dandy_btn.connect("clicked", _on_build_dandy_bank)
    fx_motion_opts_btn.connect("clicked", _open_fx_motion_opts_dialog)
    bridge_setup_btn.connect("clicked", lambda _b: _open_bridge_setup_dialog(state["app_id"]))

    def _on_save_emg(_b=None):
        s_it, e_it = emg_buf.get_bounds()
        save_emergent_persona(state["app_id"], emg_buf.get_text(s_it, e_it, True))
        settings_status_lbl.set_text(f"Saved emergent self-notes for {state['app_id']}.")

    def _on_reset_emg(_b=None):
        reset_emergent_persona(state["app_id"])
        emg_buf.set_text(load_emergent_persona(state["app_id"]))
        settings_status_lbl.set_text(f"Reset emergent self-notes for {state['app_id']}.")

    def _on_export_soul(_b=None):
        fc = Gtk.FileChooserDialog(title="Export Companion Soul (.soul.zip)", parent=settings_win, action=Gtk.FileChooserAction.SAVE)
        fc.set_current_name(f"{state['app_id']}.soul.zip")
        fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Export", Gtk.ResponseType.OK)
        if fc.run() == Gtk.ResponseType.OK and fc.get_filename():
            try:
                res = export_companion_soul(state["app_id"], fc.get_filename())
                settings_status_lbl.set_text(f"Exported soul ({len(res['files'])} files, zero sprites) -> {res['zip_path']}")
            except Exception as exc:
                settings_status_lbl.set_text(f"Soul export failed: {exc}")
        fc.destroy()

    def _on_import_soul(_b=None):
        fc = Gtk.FileChooserDialog(title="Import Companion Soul (.soul.zip)", parent=settings_win, action=Gtk.FileChooserAction.OPEN)
        fc.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Import", Gtk.ResponseType.OK)
        if fc.run() == Gtk.ResponseType.OK and fc.get_filename():
            try:
                res = import_companion_soul(fc.get_filename(), target_app_id=state["app_id"])
                _load_app_room_memory(state["app_id"])
                _sync_voice_ui_from_room(state["app_id"])
                settings_status_lbl.set_text(f"Imported soul ({res['files_extracted']} files) into {res['app_id']}.")
            except Exception as exc:
                settings_status_lbl.set_text(f"Soul import failed: {exc}")
        fc.destroy()

    save_emg_btn.connect("clicked", _on_save_emg)
    reset_emg_btn.connect("clicked", _on_reset_emg)
    export_soul_btn.connect("clicked", _on_export_soul)
    import_soul_btn.connect("clicked", _on_import_soul)

    settings_btn.connect("clicked", _open_settings_window)
    settings_close_btn.connect("clicked", _hide_settings_window)
    settings_win.connect("delete-event", _hide_settings_window)
    settings_win.connect("key-press-event", _on_settings_key_press)
    chat_win.connect("delete-event", _on_chat_delete)
    mascot_win.connect("destroy", _quit)

    last_t = [time.monotonic()]

    def _tick():
        now = time.monotonic()
        dt = now - last_t[0]
        last_t[0] = now

        ev = typewriter.tick(dt)
        if ev["changed"]:
            bubble_lbl.set_text(ev["visible_text"])
        if ev["trigger_char"] and sound_engine.enabled and not state["sentence_audio_active"]:
            sound_engine.play_speech_char(
                state["app_id"],
                ev["trigger_char"],
                inflection=ev["inflection"],
                voice_mode=state["voice_mode"],
                animalese_bank=state["animalese_bank"],
            )
        if not typewriter.revealing and sm.speaking:
            sm.stop_speaking()
        if not typewriter.active and bubble_box.get_visible():
            bubble_box.hide()

        sm.tick(dt)
        try:
            wx_now, wy_now = mascot_win.get_position()
            prev_wp = state.get("_last_win_pos")
            if prev_wp is not None:
                dx_w = float(wx_now - prev_wp[0])
                dy_w = float(wy_now - prev_wp[1])
                if abs(dx_w) > 0.5 or abs(dy_w) > 0.5:
                    canvas.inject_window_motion(dx_w, dy_w, dt=dt)
            state["_last_win_pos"] = (wx_now, wy_now)
        except Exception:
            pass
        canvas.step_engine(dt)
        decor_stage.step(dt)
        room_stage.step(dt)
        if room_stage.enabled and room_stage.gaze_target_norm is not None:
            canvas.set_look_target(*room_stage.gaze_target_norm)
        if canvas.refresh_canvas_size():
            state["last_mascot_h"] = None
            mascot_win.resize(1, 1)
        if roamer.enabled and mascot_win.get_visible() and not state["walked_out"]:
            active_menu = state.get("active_menu")
            menu_open = active_menu is not None and active_menu.get_visible()
            paused = (
                state["pointer_over_mascot"]
                or quick_entry.has_focus()
                or state["busy"]
                or sm.speaking
                or typewriter.active
                or (now < state["roam_pause_until"])
                or menu_open
            )
            if not paused:
                if not state["roam_synced"]:
                    try:
                        roamer.sync_position(*mascot_win.get_position(), pause_s=0.0)
                    except Exception:
                        pass
                    state["roam_synced"] = True
                try:
                    display = mascot_win.get_display()
                    gdk_win = mascot_win.get_window()
                    mon = (
                        display.get_monitor_at_window(gdk_win)
                        if (display and gdk_win)
                        else (display.get_primary_monitor() if display else None)
                    )
                    wa = mon.get_workarea() if mon else None
                    bounds = (wa.x, wa.y, wa.width, wa.height) if wa else (0, 0, 1920, 1080)
                    win_size = mascot_win.get_size()
                except Exception:
                    bounds = (0, 0, 1920, 1080)
                    win_size = (220, 260)
                pos = roamer.tick(dt, bounds, win_size, paused=False)
                if pos is not None:
                    state["suppress_anchor"] = True
                    try:
                        mascot_win.move(pos[0], pos[1])
                    finally:
                        state["suppress_anchor"] = False
        canvas.queue_draw()
        return True

    def _run_auto_link_poll(force=False):
        if not force and not auto_link_check.get_active():
            return True
        if state["busy"] and not force:
            return True
        try:
            patterns = build_process_patterns(discover_external_packs())
            avail_ids = list_profile_ids()
            follow_focus = follow_focus_check.get_active()
            autostart_kami = autostart_kami_check.get_active()
            bg_apps = cfg.get("companion_autolink_background_apps") or ("firefox", "antigravity_tan")
            active_app = (
                detect_active_window_app(available_app_ids=avail_ids, patterns=patterns)
                if follow_focus
                else None
            )
            res = app_linker.poll(
                available_app_ids=avail_ids,
                current_app_id=state["app_id"],
                patterns=patterns,
                force_link=force,
                active_app_id=active_app,
                follow_focus=follow_focus,
                autostart_kami=autostart_kami,
                background_apps=bg_apps,
            )
        except Exception:
            return True

        linked = res.get("linked_app")
        running_keys = sorted((res.get("running") or {}).keys())
        others = [k for k in running_keys if k != linked]
        if linked:
            extra_txt = f" ({', '.join(others)})" if others else ""
            ipc_lbl.set_text(f"IPC 127.0.0.1:{ipc_server.bound_port} · Linked: {linked}{extra_txt}")
        elif force:
            status_lbl.set_text("No supported companion app process detected running.")

        target = res.get("switch_to")
        if target and target in APP_PROFILES or (target and target in list_profile_ids()):
            _switch_app(target, sync_combo=True)
            t_prof = get_profile(target)
            action_history.record_event(f"Auto-linked to {t_prof['display_name']}")
            _refresh_history_view()
            _speak_in_bubble(f"Linked to {t_prof['display_name']}!", mood="happy")
        elif res.get("event") == "app_closed" and res.get("closed"):
            closed_lbl = ", ".join(res["closed"])
            action_history.record_event(f"App closed: {closed_lbl}")
            _refresh_history_view()
            status_lbl.set_text(f"Linked app closed ({closed_lbl}).")
        elif force and linked:
            l_prof = get_profile(linked)
            status_lbl.set_text(f"Linked to running {l_prof['display_name']}.")
        if state["app_id"] == "firefox" and bridge_override_check.get_active():
            try:
                is_priv = detect_firefox_private_window()
                _handle_ipc_payload({"app": "firefox", "event": "bridge_override", "incognito": is_priv})
            except Exception:
                pass
        return True

    link_now_btn.connect("clicked", lambda _b: _run_auto_link_poll(force=True))

    def _watch_poll():
        if auto_watch_check.get_active() and not state["busy"]:
            interval_s = float(watch_interval_spin.get_value())
            if (time.monotonic() - state["last_watch_ts"]) >= interval_s:
                _run_visual_watch_check(manual=False)
        return True

    def _on_ui_mode_toggled(btn):
        if state["syncing_ui"]:
            return
        _apply_ui_mode("workshop" if btn.get_active() else "clean")

    ui_mode_btn.connect("toggled", _on_ui_mode_toggled)

    for _mid_k, _mb_w in dbg_mood_btns.items():
        def _dbg_trigger(_b, mk=_mid_k):
            if mk == "blink":
                sm.is_blinking = True
                sm.blink_elapsed_s = 0.0
            elif mk == "talk":
                _speak_in_bubble("Debug talk lip-sync test!", mood="idle")
            else:
                sm.set_mood(mk)
            _refresh_debug_inspector()
        _mb_w.connect("clicked", _dbg_trigger)

    dbg_poke_btn.connect("clicked", lambda _b: canvas.poke_puppet(fx=45.0, fy=-120.0))
    dbg_shake_btn.connect("clicked", lambda _b: sm.trigger_shake(12.0))
    dbg_kami_hub_btn.connect("clicked", lambda _b: _open_kami_hub_dialog())
    dbg_room_hub_btn.connect("clicked", lambda _b: _open_room_hub_dialog())
    use_orch_check.connect("toggled", lambda _cb: (None if state["syncing_ui"] else _save_voice_decor()))
    agent_tools_check.connect("toggled", lambda _cb: (None if state["syncing_ui"] else _save_voice_decor()))
    room_model_entry.connect("activate", lambda _e: (None if state["syncing_ui"] else _save_voice_decor()))
    room_esc_model_entry.connect("activate", lambda _e: (None if state["syncing_ui"] else _save_voice_decor()))
    room_model_entry.connect("focus-out-event", lambda _e, _ev: ((None if state["syncing_ui"] else _save_voice_decor()) and False) or False)
    room_esc_model_entry.connect("focus-out-event", lambda _e, _ev: ((None if state["syncing_ui"] else _save_voice_decor()) and False) or False)
    dbg_yaw_scale.connect(
        "value-changed",
        lambda _s: canvas.set_look_target(dbg_yaw_scale.get_value(), dbg_pitch_scale.get_value()),
    )
    dbg_pitch_scale.connect(
        "value-changed",
        lambda _s: canvas.set_look_target(dbg_yaw_scale.get_value(), dbg_pitch_scale.get_value()),
    )

    def _on_dbg_reset_phys(_b):
        dbg_yaw_scale.set_value(0.0)
        dbg_pitch_scale.set_value(0.0)
        canvas.set_look_target(0.0, 0.0)
        canvas.set_motion_style(state.get("motion_style") or "smooth")
        _refresh_debug_inspector()

    dbg_reset_phys_btn.connect("clicked", _on_dbg_reset_phys)

    def _on_dbg_fire_interaction(_b):
        iid = dbg_inter_combo.get_active_id()
        if not iid:
            return
        res = autonomy.trigger(
            iid,
            state["app_id"],
            time.monotonic(),
            load_room_decor(state["app_id"]),
            force=True,
            available_states=(state.get("pack") or {}).get("available_states"),
        )
        if res:
            _execute_special_interaction(res)

    dbg_inter_fire_btn.connect("clicked", _on_dbg_fire_interaction)

    def _autonomy_poll():
        if (
            not mascot_win.get_visible()
            or state["busy"]
            or sm.speaking
            or typewriter.active
            or state["walked_out"]
            or proactive_ctrl.hold_enabled
            or _get_msg_text().strip()
            or quick_entry.get_text().strip()
        ):
            return True
        now_m = time.monotonic()
        now_w = time.time()
        jumped, _gap_s = detect_system_resume(
            state.get("last_wall_ts", now_w),
            state.get("last_mono_ts", now_m),
            now_w,
            now_m,
        )
        state["last_wall_ts"] = now_w
        state["last_mono_ts"] = now_m
        try:
            decor = load_room_decor(state["app_id"])
            cur_app = state["app_id"]
            if room_stage.enabled and bool(decor.get("circadian_arc_enabled", True)):
                room_stage.set_system_load(probe_system_load_norm())
            if cur_app == "video_player" and hasattr(canvas, "set_context_variant"):
                try:
                    from bridges.video_player.figures_video_bridge import detect_active_video_tool

                    act_vt = detect_active_video_tool()
                    chosen_vt = act_vt if act_vt in ("handbrake", "vlc", "haruna", "ffmpeg") else ""
                    canvas.set_context_variant(chosen_vt)
                except Exception:
                    pass
            idle_now = max(0.0, now_m - float(state.get("last_activity_ts", now_m)))
            f_metrics = probe_system_fatigue_metrics() if cur_app == "cachyos" else None
            slp = evaluate_sleep_condition(
                cur_app,
                idle_s=idle_now,
                circadian_enabled=bool(decor.get("circadian_arc_enabled", True)),
                just_resumed=jumped,
                metrics=f_metrics,
            )
            if slp.get("should_sleep"):
                target_sleep_mood = slp.get("mood") or "sleepy"
                if (target_sleep_mood == "asleep" and sm.mood in ("idle", "sleepy")) or (
                    target_sleep_mood == "sleepy" and sm.mood == "idle"
                ):
                    sm.set_mood(target_sleep_mood)
                    if slp.get("note"):
                        silent_obs.add(cur_app, f"{target_sleep_mood.title()} ({slp['reason']}): {slp['note']}")

            rc_ok, _rc_reason = proactive_ctrl.should_trigger_random_check(
                now_m,
                random_checks_enabled=bool(decor.get("random_checks_enabled", True)),
                fullscreen_active=is_fullscreen_window_active(),
            )
            if rc_ok:
                proactive_ctrl.note_random_check_fired(now_m)
                astate = state["app_states"].get(cur_app)
                if isinstance(astate, dict):
                    focus_hint = (
                        astate.get("active_title")
                        or astate.get("active_domain")
                        or astate.get("image_name")
                        or astate.get("doc_name")
                        or astate.get("summary")
                        or ""
                    )
                    if focus_hint:
                        silent_obs.add(cur_app, f"Quiet check-in: active on {str(focus_hint)[:90]}")
                if decor.get("gemma_passive_reporter", False):
                    cur_cfg = dict(cfg)
                    acts = action_history.recent(6)
                    req_paid = bool(state.get("require_paid_model", False))

                    def _gemma_rep_worker():
                        gr = run_gemma_passive_reporter(
                            cur_app,
                            cur_cfg,
                            recent_actions=acts,
                            app_state=astate,
                            require_paid_model=req_paid,
                        )
                        if gr.get("ok") and gr.get("note"):
                            silent_obs.add(cur_app, gr["note"])
                            if gr.get("urgent"):
                                GLib.idle_add(
                                    lambda: (
                                        _speak_in_bubble(gr["note"], mood=gr.get("mood") or "alert"),
                                        status_lbl.set_text(f"Gemma reporter: {gr['note'][:80]}"),
                                        False,
                                    )[-1]
                                )

                    threading.Thread(target=_gemma_rep_worker, daemon=True).start()
                    return True
                if decor.get("proactive_enabled") and random.random() < 0.35:
                    cur_cfg = dict(cfg)
                    acts = action_history.recent(8)

                    def _rand_narr_worker():
                        nr = run_screen_narrator(cur_app, cur_cfg, acts, app_state=astate, interval_s=300)
                        if nr.get("speak") and nr.get("opener"):
                            proactive_ctrl.note_proactive_fired()
                            GLib.idle_add(
                                lambda: (
                                    _speak_reply_with_rhythm(nr["opener"], mood=nr.get("mood") or "idle", effective_mode="buddy"),
                                    _append_chat(get_profile(cur_app)["mascot_name"], nr["opener"]),
                                    False,
                                )[-1]
                            )
                        elif nr.get("digest"):
                            silent_obs.add(cur_app, nr["digest"])

                    threading.Thread(target=_rand_narr_worker, daemon=True).start()
                    return True

            if decor.get("ambient_hallway_banter", False) and (now_m - float(state.get("last_banter_ts", 0.0))) >= 900.0:
                partner_b = str(decor.get("corridor_partner") or "").strip()
                if not partner_b or partner_b == cur_app:
                    cands = [p for p in ("pepako_puppet", "firefox", "cachyos") if p != cur_app and p in APP_PROFILES]
                    partner_b = cands[0] if cands else ""
                if partner_b:
                    state["last_banter_ts"] = now_m
                    cur_cfg_b = dict(cfg)
                    astate_b = state["app_states"].get(cur_app)

                    def _banter_worker():
                        br = run_ambient_hallway_banter(cur_app, partner_b, config=cur_cfg_b, active_state=astate_b)
                        blines = br.get("lines") or []
                        if blines:
                            def _post_banter():
                                for bl in blines:
                                    _append_chat(f"Hallway · {bl['mascot_name']}", bl["text"])
                                return False

                            GLib.idle_add(_post_banter)

                    threading.Thread(target=_banter_worker, daemon=True).start()
                    return True

            if decor.get("proactive_enabled"):
                idle_s = (now_m - proactive_ctrl.last_typing_ts) if proactive_ctrl.last_typing_ts > 0 else float(decor.get("proactive_idle_s", 180))
                ok_p, _reason = proactive_ctrl.should_trigger(
                    now_m,
                    idle_s=idle_s,
                    proactive_enabled=True,
                    cooldown_s=float(decor.get("proactive_idle_s", 180) or 180),
                    fullscreen_active=is_fullscreen_window_active(),
                )
                narr_iv = int(decor.get("narrator_interval_s", 0) or 0)
                if ok_p and narr_iv > 0 and (now_m - proactive_ctrl.last_narrator_ts) >= narr_iv:
                    proactive_ctrl.note_narrator_fired(now_m)
                    cur_app = state["app_id"]
                    cur_cfg = dict(cfg)
                    acts = action_history.recent(8)
                    astate = state["app_states"].get(cur_app)

                    def _narr_worker():
                        nr = run_screen_narrator(cur_app, cur_cfg, acts, app_state=astate, interval_s=narr_iv)
                        if nr.get("speak") and nr.get("opener"):
                            proactive_ctrl.note_proactive_fired()
                            GLib.idle_add(lambda: (_speak_in_bubble(nr["opener"], mood=nr.get("mood") or "idle"), _append_chat(get_profile(cur_app)["mascot_name"], nr["opener"]), False)[-1])

                    threading.Thread(target=_narr_worker, daemon=True).start()
                    return True
            picked = autonomy.pick_unprompted(
                state["app_id"],
                now_m,
                decor,
                available_states=(state.get("pack") or {}).get("available_states"),
            )
            if picked:
                _execute_special_interaction(picked)
        except Exception:
            pass
        return True

    def _xeyes_poll():
        if not mascot_win.get_visible():
            return True
        want_gaze = xeyes_gaze_check.get_active()
        want_ctx = xeyes_ctx_check.get_active()
        if not want_gaze and not want_ctx:
            return True
        pos = probe_global_pointer()
        if pos is None:
            return True
        px, py = pos
        if want_gaze:
            wx, wy = mascot_win.get_position()
            ww, wh = mascot_win.get_size()
            nx, ny = compute_gaze_vector(px, py, wx, wy, ww, wh)
            canvas.set_look_target(nx, ny)
        if want_ctx:
            interaction_tracker.update_pointer(px, py)
            state["xeyes_digest"] = interaction_tracker.format_context_digest()
        return True

    GLib.timeout_add(33, _tick)
    GLib.timeout_add(160, _xeyes_poll)
    GLib.timeout_add_seconds(5, _watch_poll)
    GLib.timeout_add_seconds(15, _autonomy_poll)
    GLib.timeout_add_seconds(3, lambda: _run_auto_link_poll(force=False))
    GLib.idle_add(lambda: (_run_auto_link_poll(force=False), False)[1])

    if show_chat or not state["show_mascot"]:
        chat_win.show_all()
        GLib.idle_add(_scroll_chat_to_bottom)
    else:
        chat_win.hide()
    _load_app_chat_history(profile["app_id"])
    _apply_ui_mode(state["ui_mode"], persist=False)
    _refresh_mascot_visibility()
    if profile["app_id"] == "antigravity_tan":
        _prefetch_agy_plugins_silent()
    if profile["app_id"].startswith("kde_"):
        _prefetch_kameleon_silent()
    _speak_in_bubble(
        pick_phrase(profile["app_id"], "greeting"),
        mood="happy" if profile["app_id"].startswith("kde_") else "idle",
    )
    Gtk.main()
