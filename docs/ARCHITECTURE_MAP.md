# AI Desktop Companion — Architecture Map

This document is indexed into Kami's scoped RAG (`pepako_puppet` only) so Kami and helper models can inspect, extend, and safely modify the codebase without guesswork.

## Module Map

- `companion/app.py`: GTK3 + Cairo desktop UI orchestrating the floating mascot window (with frameless corner/Alt+Right resize, scale controls, and direct drag-and-drop), chat window (Stop/Cancel, clickable choices bar, Rewind, Undo Edit), 3-bucket Settings window (**Global Core** / **Active Companion** / **Extensions & Bridges**), Safe Mode banner, inline media attachments, Clean vs. Workshop/Debug mode toggle, dynamic `mini_app_bar`, live `Fetch Models` + autocomplete, autonomy timer, Room Hub, Companion Studio, and IPC callbacks.
- `companion/extensions.py`: Unified extension loader (`CORE_API_VERSION`), permission manifest validation (`cosmetic`, `voice`, `fx`, `motion`, `bridge`, `ui_patch`, `tools`), Quarantine-on-Update gate, Safe Mode pause, compatibility check/approve, and scaffolding under `~/.config/figures/extensions/` (with legacy `~/.config/ai_gimp_addons` fallback via `resolve_figures_config_dir`).
- `companion/studio.py`: UI-agnostic Companion Studio & Manager backend (list, zero-AI handcrafted creation, syntax-validated manifest/engine editing, custom `sprite_engine.py` validation, enable/disable guard).
- `companion/proactive.py`: Opt-in `ProactiveController` (Hold/DND, typing grace, fullscreen check, cooldown) and cheap/free `run_screen_narrator`.
- `companion/corridor.py`: Bounded multi-companion collaboration (`call_companion_friend` depth 1 + `run_corridor_round` max 2 companions, silence token support).
- `companion/voice_pipeline.py`: Composable `[Text] -> [Phoneme/IPA] -> [Synth] -> [Audio FX]` pipeline with built-in deterministic rule-based `ipa_basic` decoder, lazy `ensure_builtin_voice_layers()`, and dynamic layer registration.
- `companion/engine_settings.py`: Declarative per-engine settings schema registry covering every Voice Engine, Sprite FX, and Motion Engine (plus dynamic extension registration) rendered by `_build_schema_grid()` in `companion/app.py`.
- `companion/bridge_setup.py`: Guided per-companion bridge discovery (full repo `bridges/` + clean-repo pack `extras/bridges/`), status inspection, safe auto-install, and companion/Kami walkthrough prompts.
- `companion/xeyes_context.py`: Opt-in global pointer tracker (`probe_global_pointer`, `compute_gaze_vector`, `InteractionContextTracker`) producing compact 1-line cursor-zone / click-pace cues to reduce LLM screenshot dependency.
- `companion/dandy_voice.py`: Dandy-Dungeon-style per-character filler-word WAV bank generator & utterance stitcher (`rooms/<app_id>/sounds/dandy_bank/`, supporting optional `tts_fn`, `espeak-ng`/`espeak`, and zero-dep NumPy formant fallback).
- `companion/music_snippets.py`: Multi-genre music-snippet voice layer (`jazz`, `synth`, `classic`, `metal`, `dnb`, `jungle`, `ambience`) prioritizing user-dropped files in `rooms/<app_id>/sounds/snippets/<genre>/` with NumPy procedural mini-riff fallback.
- `companion/theming.py`: 5 semantic GTK theme presets (`default`, `midnight_ink`, `warm_paper`, `retro_crt`, `cachy_cyan`) plus custom JSON loader and CSS generator.
- `companion/rooms.py`: Self-contained per-companion room storage under `~/.config/ai_gimp_addons/rooms/<app_id>/` plus `copy_pack_assets_to_room`, `summarize_room`, `export_room_bundle`, and zip-slip-safe `import_room_bundle`.
- `companion/profiles.py`: Built-in `APP_PROFILES`, `COMPANION_MODES`, `CHARACTER_DIR_CANDIDATES`, and `list_character_styles()` (discovers repo packs, subfolders, `rooms/<id>/assets/` as `room:assets`, and `rooms/<id>/styles/*`).
- `companion/rag.py`: Strictly app-scoped BM25 retrieval (`retrieve_scoped_context`). Reads profile `builtin_docs`, room `notes/`, pack `rag_docs/`, GIMP catalog/plugins (for `gimp`), Antigravity plugins (for `antigravity_tan`), and `docs/` architecture guides (for `pepako_puppet`).
- `companion/media.py`: Inline multimodal attachment helpers (`load_media_file`, `load_media_bytes`, `parse_file_uris`, `format_media_badges`) supporting images (auto-resized), audio, video, and PDF.
- `companion/brain.py`: Prompt assembly (prefix-cache-friendly static-first ordering), multi-provider routing (`gemini`, `deepseek`, `openrouter`, `groq`, `anthropic`, `openai_compat`) with `infer_provider_for_model()` and per-room `model_override`/`escalate_model_override` (including orchestrator rooms), optional `gemini-decision-2` auto-router (with opt-in mood/sprite_style/motion_trigger control), thinking-level resolution (clamping DeepSeek `"medium"` → `"low"`, auto `"medium"` on casual orchestrator banter), `format_usage_summary()` token telemetry, opt-in orchestrator routing (`use_orchestrator`), privacy `require_paid_model` lock, and JSON response parsing (`mood`, `text`, `memory_note`, `actions`).
- `companion/agent_tools.py`: Guarded local file/shell tools for Kami (`list_files`, `search_code`, `read_file` up to 450 lines, atomic single/multi-edit `edit_file(edits=[...])`, `write_file`, `search_threads`, `manage_threads`, `git_checkpoint`, `run_shell` blocking `git push` / `git reset --hard`) and strictly read-only diagnostics for CachyOS-tan.
- `companion/threads.py`: Split conversation threads (`threads.json`, `threads/<id>.jsonl`, `main` → `history.jsonl`), cycle-safe hierarchical group trees, three-tier medium-term memory (`medium_term.md` + group notes + thread note), cached `gemini-embedding-2` hybrid vectors (`thread_embeddings.json`), and optional `gemini-decision-2` cross-thread reranking.
- `companion/orchestrator.py`: **Kami** orchestrator — cross-room memory audits, `.bak`-backed local/LLM memory cleanups, deduplicated `requests_inbox.json`, safe declarative request apply (`new_interaction`, `memory_cleanup`), and prioritized triage digest.
- `companion/interactions.py`: Built-in and room-local special interactions (`interactions.json`) managed by `AutonomyScheduler` with intrusive-action opt-in gating.
- `companion/mini_apps.py`: Loads `mini_app.json` (room-local first, pack-local fallback) to mount per-companion quick-action buttons on `mini_app_bar`.
- `companion/server.py`: Localhost HTTP IPC server (`127.0.0.1:18421` by default, with CORS `OPTIONS` & `Access-Control-Allow-Origin: *` for WebExtensions) + `BridgeOverrideController` + Firefox private-window detector.
- `companion/firefox_tools.py` (app-specific, bundled in `firefox.companionpack.zip` extras): Kit's privacy-gated (`strict`/`domain_only`/`full`) read-only Firefox profile/extension/theme/history inspector, SSRF-guarded web reader, `yt-dlp` probe/download helper, JDownloader `.crawljob` helper, static theme `.xpi` generator, and WebExtension `.xpi` packager (`scripts/package_firefox_webext.py`).
- `companion/watcher.py`: `/proc`-based `AppAutoLinker` (with active-window focus switching via `detect_active_window_app` and `autostart_kami` background-app filtering) and KDE Spectacle visual-change watcher.
- `companion/practice.py`: Per-room `learning_progress.json`, XP rank ladder, GIMP/Godot/Krita/Inkscape/Audacity practice tracks, and procedural practice PNGs.
- `companion/forge.py` & `companion/pack_manager.py`: Scaffold new companion packs/bridges, install/export `.companionpack.zip` bundles, `export_clean_figures_repo()` (keeps only `pepako_puppet` + `icons`), and `export_private_pack_server()` (individual/grouped zips + `index.json`, CLI via `scripts/package_for_release.py`).
- `shared/ai_lab/pngtuber.py`: `PngTuberStateMachine`, `MOTION_STYLES`, `load_character_pack`, `load_paper_doll_rig`, connected-component slicer, and GTK3 Cairo canvas.
- `shared/ai_lab/sprite_engines.py`: Pluggable engine registry (`SPRITE_ENGINE_REGISTRY`) and `load_custom_pack_engine`.

## Modular Mini-App & Self-Contained Room Contract

Each companion room lives at `~/.config/ai_gimp_addons/rooms/<app_id>/`:

```
rooms/<app_id>/
├── assets/            # Optional editable sprites, character.json, rig.json, rig_parts/
├── engines/           # Optional opt-in custom sprite_engine.py
├── notes/             # Room-scoped .md / .txt RAG notes
├── sounds/            # Room-scoped custom .wav/.ogg/.flac/.mp3 blips & events
├── interactions.json  # Optional custom or overridden special interactions
├── mini_app.json      # Optional modular quick-action toolbar manifest
├── memory.md          # Durable room memory notes
├── history.jsonl      # Per-room chat history
├── room_decor.json    # Voice, style, FX, stage, motion, intrusive flags
└── privacy.json       # Allowed/blocked paths, allow_auto_watch, require_paid_model
```

Export/import any room cleanly via `export_room_bundle(app_id, out_zip)` and `import_room_bundle(zip_path)` (rejects absolute paths and `..` traversal).

## Sprite Engines & rig.json Schema

Registered engines in `SPRITE_ENGINE_REGISTRY`:
1. `smooth`: Single-sprite spring bounce / squash-stretch.
2. `paper_doll`: Stepped 8 Hz cutout rig with brass brad pins.
3. `mechanical`: Stepped 5 Hz escapement cutout rig with clockwork gear pins.
4. `wasu_puppet`: Rigid cardstock pull-tab linkage inspired by Wasu Art / PEPAKO (`stand`, `torso_slide`, seamless front joints by default).
5. `wasu_physics`: Hand-operated physics Wasu-Art paper doll with damped pull-tab slider, crank-rocker angular coupling, hard mechanical stop-pin bounce, organic hand-drift easing, wire control rods (`wire_rod`), mechanical sliding `eye_shutter` / `mouth_slider`, instant 0-frame `snap_files` hand swaps, secondary spring-pendulum dangle settle, and Paper Mario 3D Y-axis flip (`paper_edge` / `paper_backface`). Prototype SVG cutout style ships at `assets/pepako_puppet/paper_craft/` (built via `scripts/build_paper_craft_svg_puppet.py`).
6. `souptoys_physics`: Stateful damped spring-pendulum & gravity toy driven by drag inertia (`inject_motion`) and pokes.
7. `puppet_25d`: Depth-parallax (`depth`, `parallax_px`) + foreshortening + cursor-tracked `(yaw, pitch)` + optional directional `yaw_files` (`left`/`center`/`right`).
8. `pose_puppet`: Animation-driven mood choreography (`happy`, `thinking`, `sleepy`, `alert`, speech waves) layered over `puppet_25d`, honoring declarative `mood_poses` overrides in `rig.json`.

Custom engine seam: drop `sprite_engine.py` exposing `create_engine() -> SpriteEngineBase` inside `pack_dir` or `rooms/<app_id>/engines/` (loaded only when opt-in `allow_custom_code=True`).

## Special Interactions & Intrusive Gate

`interactions.json` accepts a JSON list (or `{"interactions": [...]}`) of entries with:
`id`, `app_ids`, `label`, `description`, `intrusive` (bool), `cooldown_s`, `mood`, `speech_lines`, `motion_trigger` (`poke`, `spin_gaze`, `happy_dance`, `walk_out`, `roam_zoomies`), `particles`, and `sound_event`.

- Non-intrusive interactions (`intrusive: false`) run unprompted on cooldown via `AutonomyScheduler.pick_unprompted()`.
- Intrusive interactions (`intrusive: true`, e.g., dramatic walkout, roam zoomies, loud soundboard riff) stay disabled unless `room_decor.json` sets `allow_intrusive_interactions: true` or lists the ID in `enabled_intrusive_ids`.

## HTTP IPC Endpoints

- `GET /health`: Server liveness & active port.
- `GET /linked-app`: Latest `/proc` auto-linker state and running companion apps.
- `POST /state`: Push active app metadata, snapshot path, or event notes.
- `POST /event`: Trigger heuristic/event reaction (`{"app": ..., "event": ...}`).
- `POST /override`: Apply temporary non-destructive bridge overrides (style/motion/FX, e.g. Firefox private windows -> Kit `incognito`).
- `POST /queue-action` & `GET /pending-actions?app=<id>&consume=1`: Generic per-app bidirectional action queue (used by Kit's optional Firefox WebExtension under `bridges/firefox_webext/`).
- `POST /say`: Display text in the mascot speech bubble.

## UI Architecture (Clean vs. Workshop / Debug)

- **Clean mode** (default, persisted as `companion_ui_mode: "clean"`): Keeps the chat window focused on conversation, app/mode selection, basic toggles, and the active companion's `mini_app_bar`.
- **Workshop / Debug mode** (`companion_ui_mode: "workshop"`): Reveals Bridge Auto-Overrides, Link Now, Auto-Watch, the Settings/Memory expander (Provider, Orchestrator Model, `Use Orchestrator`), and the `Workshop · Debug & Rig Lab` panel (mood triggers, 2.5D Yaw/Pitch sliders, Reset Physics, Interaction fire test, live state inspector, `Room Hub...`, and `Kami Hub...`).

## Safe Self-Modification Protocol

1. Keep edits scoped and reversible; avoid breaking existing room JSON schemas (always merge defaults).
2. Run `python3 -m py_compile` on modified Python files and `python3 -W default -m unittest discover -s tests -q`.
3. Never commit or stage gitignored `assets/voices/` files or temporary test caches.
4. Keep `ai_desktop_companion` and `ai_gimp_addons` commits strictly in their own repositories.

## Kami Live Control Actions & `/compact`

- `companion/orchestrator.py` exports `validate_kami_actions()` (strictly allowlisted, strips `api_keys`), `apply_config_update_action()` (non-secret config & `model_presets` updates), and `compact_chat_history_with_kami()` (summarizes `history.jsonl` with `.bak` backup + local fallback in `companion/history.py`).
- `companion/brain.py` exposes `"actions": []` when `app_id == "pepako_puppet"` or `use_orchestrator` is True, allowing Kami to hotswitch UI mode, companions, motion/sprite/FX, non-secret provider/model settings, memory cleanup, chat compaction, interactions, and dialogs live inside `companion/app.py`.

---

*Handed over cleanly to **Kami** & **Figures** by **Neon & Helium** (Antigravity).*
