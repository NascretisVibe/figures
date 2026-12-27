# Figures (`ai_desktop_companion`)

**Figures** is a standalone, modular multi-app desktop companion host (split out from [`NascretisVibe/ai_gimp_addons`](https://github.com/NascretisVibe/ai_gimp_addons)) featuring articulated 2.5D/pose puppets, self-contained companion rooms, mini-app toolbars, multi-provider LLM routing, unprompted & gated interactions, and **Kami**, an orchestrator companion that manages room memories and companion requests.

> **AI-Generated Notice:** Code and mascot sprite assets in this repository are AI-generated/assisted (with manual edits preserved in `assets/wilber_custom/` and archived sets in `old/` subfolders).

## Companions & Character Packs

| App / Area | Companion(s) | Notes |
| --- | --- | --- |
| **Figures (Orchestrator)** | **Kami** (`pepako_puppet`, 9-layer 2.5D SVG rig) | Default orchestrator (`use_orchestrator: true`). Audits & cleans up bloated companion memories (`.bak` backup), triages `requests_inbox.json` (missing sprites, new interactions, assets, settings), and searches `docs/ARCHITECTURE_MAP.md` + `docs/COMPANION_MAKER_GUIDE.md` via scoped RAG. |
| **GIMP 3.2** | **Wilber** (`wilber_custom`, `wilber_pngtuber`) | Connects to `ai_gimp_addons` (`ai-lab-wilber-bridge`) over `127.0.0.1:18421`, queues Sandbox Demo Layers, and reads optional GIMP Depot/catalog caches. |
| **Krita 6** | **Kiki** (`kiki_custom`) | Painting & layer critique RAG profile with flip-canvas reminders. |
| **Inkscape** | **Inkscape Guide** (`inkscape_custom`) | Vector/path editing profile with default `hue_cycle` FX. |
| **Audacity** | **Audacity Guide** (`audacity_custom`) | Audio editing, EQ, Noise Reduction, and LUFS loudness guide profile. |
| **Firefox** | **Kit** (`firefox_kit`, plus `incognito/` stealth variant) | Non-binary fox mascot; Bridge Auto-Overrides switch Kit to `incognito` on private windows; v0.2.0 WebExtension (CORS-enabled IPC + permanent `.xpi` packer) + privacy-gated `companion/firefox_tools.py` (profile/extensions/theme/history reader, web reader, `yt-dlp`, JDownloader `.crawljob`, custom `.xpi` theme builder). |
| **CachyOS** | **CachyOS-tan** (`cachyos_custom`) | Read-only system tools & privacy lock (`require_paid_model: true` by default). |
| **KDE Plasma / Kameleon** | **Konqi**, **Kori**, **Katie** (`konqi_custom`, `kori_custom`, `katie_custom`) | Wraps the `kameleon` CLI (`list`, `save`, `load`, `rollback`, `doctor-report`, `store`) and theme studio blueprint generator. |
| **LibTAS** | **TAS-chan** (`libtas_custom`, 16-bit pixel art) | Frame-exact `.ltm` movie inspector, input slicer, starter creator, and non-destructive patcher (`bridges/libtas/`). |
| **Blender** | **Suzanne** (`blender_custom`, low-poly 3D monkey + `.glb`) | Zero-launch `.blend` header reader, live Blender 4.x/5.x addon (`bridges/blender/`), and compact 3D spinning bust prop. |
| **Kdenlive** | **Clap-tan** (`kdenlive_custom`, original cel SVG clapperboard) | Zero-launch `.kdenlive` MLT XML inspector (tracks, clips, missing media, guides; `bridges/kdenlive/`). |
| **Antigravity** | **Antigravity-tan**, **Neon-tan**, **Helium-tan** (solo & agent), **Carbon-tan**, **Claude** (Opus & Sonnet), **Nano Banana**, plus legacy Hydrogen | Integrates with `agy` CLI (`usage`, `plugin list/enable/disable/install/uninstall`) and live App 2.0 hook events (`antigravity_plugin/antigravity-companion-bridge/`). |

## Key Features

- **Interactive 2D Room Stage v2 (`companion/room_stage.py`):** Toggleable flat 2.5D layered diorama with Souptoys drag/toss gravity & bonk collisions, clickable functional props (e.g., Boombox Jukebox, JDownloader tray, Browser, Practice easel), Shift-drag persisted back-wall layout, ambient high-load window tint, live PipeWire/PulseAudio XY desktop audio oscilloscope (`companion/audio.py`), Bond/XP unlocks, opt-in **Playful Interrupt**, and Tomodachi-style guest visits with 2-beat banter.
- **LLM SVG Artwork Studio (`bridges/inkscape/svg_canvas.py`):** Safe declarative JSON → sanitized SVG 1.1 generator with automatic `rsvg-convert` PNG previews so companions can compose crisp vector art comfortably inside Inkscape.
- **Unified Bridge Health Dashboard & 11 Curated Themes (`companion/theming.py`):** One-click overview across all 13+ bridges (status, access tier, Install/Launch/Setup), plus 11 semantic GTK themes (`sakura_latte`, `solarized_studio`, `nord_frost`, `amber_terminal`, `gameboy_pocket`, `lavender_dusk`, and originals).
- **Developer & Architecture Guides:** [docs/CUSTOM_ENGINE_GUIDE.md](docs/CUSTOM_ENGINE_GUIDE.md), [docs/IDEAS_AND_ARCHITECTURE_NOTES.md](docs/IDEAS_AND_ARCHITECTURE_NOTES.md), and [docs/SERVER_DEPLOY_SPEC.md](docs/SERVER_DEPLOY_SPEC.md).
- **Live Godot 4 EditorPlugin & Kit JDownloader 2 Bridge (`bridges/godot/addons/figures_bridge/`, `bridges/jdownloader/`):** One-call installable Godot 4 `EditorPlugin` streaming live edited scene, selection, and script telemetry over IPC; local credential-free JDownloader 2 queue ZIP inspector and FolderWatch `.crawljob` writer integrated directly into **Kit** (`firefox_kit_tool`).
- **Private Pack Server Spec (`docs/SERVER_DEPLOY_SPEC.md`):** Documents serving companion packs + `room_decor_bundle.companionpack.zip` over HTTPS (Caddy/Nginx + optional Bearer token + rsync/systemd timer).

- **Kami Orchestrator & Request Inbox (`companion/orchestrator.py`):** Opt-in orchestrator routing (`use_orchestrator`, default `true` only for `pepako_puppet` / Kami to avoid unnecessary cost). Kami can hotswitch Figures live via allowlisted `actions` (`set_ui_mode`, `switch_app`, `set_motion_style`, `set_sprite_style`, `set_sprite_fx`, non-secret `update_config` + model presets, `cleanup_memory`, `compact_chat`, `add_interaction`, `open_dialog`, `submit_request`). **Kami Hub** provides a two-tab inbox to review/apply companion requests and audit/distill bloated room `memory.md` files (with automatic `.bak` backups and offline fallback).
- **Chat Compaction (`/compact`) & Multiline Input:** Type `/compact` in chat/quick-bar or click **Compact Chat** in Settings / Kami Hub to summarize older thread turns into one `[Compact Summary]` entry (backed up to `.bak`) and optionally capture a durable memory note. The main chat composer is a multiline `Gtk.TextView` (`Enter` sends, `Shift+Enter` inserts a newline).
- **Split Threads, Group Trees, Three-Tier Memory & Auto-Continuation (`companion/threads.py`, `shared/ai_lab/providers.py`):** Split conversations into `chat`/`dev`/`research` threads organized under nested groups (`General / Dev / ...`) via the **Thread** bar and **Groups & Recall...** dialog (`main` stays mapped to `history.jsonl` for full compatibility). Medium-term working context (`medium_term.md` + group notes + thread note) injects right under `Persistent User Memory` in `user_prompt` so the static `system_prompt` stays prefix-cache warm, while noisy `Tools Used`/`Kami Action` entries are stripped from LLM chat history. Cross-thread recall (`search_threads` / `manage_threads`) supports lexical search, cached `gemini-embedding-2` hybrid similarity, and optional `gemini-decision-2` reranking. Kami's agent loop defaults to `companion_max_tool_steps: 32` with `companion_auto_continue_turns: 1` (preserving conversation context across segments), `max_tokens=16384`, live step status updates, and low-thinking wrap-up with a non-empty fallback summary.
- **Multi-Provider LLM Routing, Three-Gear Stack & Prompt Prefix Caching (`shared/ai_lab/providers.py`, `companion/brain.py`):** Supports **Gemini**, **DeepSeek** (`deepseek-flash` with native Vision + `deepseek-v4-pro` text-only), **OpenRouter**, **Groq**, **Anthropic**, and **OpenAI-compatible / local** endpoints. Default escalation uses **`gemini-helium`** (legacy `gemini-4-helium` auto-aliases seamlessly) with `thinkingConfig.thinkingLevel` (`minimal` through `xhigh`). DeepSeek disables CoT by default (`{"thinking": {"type": "disabled"}}`) and clamps `"medium"` → `"low"` (since DeepSeek silently upgrades `"medium"` to `"high"`). Optional **Gemini Decision 2** (`gemini-decision-2`, zero output tokens) routes compact state to pick reply mode & thinking effort—and can optionally control mascot mood, sprite style, and puppet motion triggers (`Decision 2 Controls Mood & Sprite`). System/user prompts place static persona, schema, memory, and chat history first and volatile live app state + current message last for maximum prefix-cache hits.
- **Kami Pre-Edit Git Safety (`companion/agent_tools.py`):** Kami exposes `git_checkpoint` (`status` / safe local `commit`, refusing secrets & `assets/voices/`) while `run_shell` blocks `git push` and `git reset --hard` so autonomous edits stay strictly reversible and human-approved before pushing.
- **Clean Public Release Exporter & Private Pack Server Builder (`companion/pack_manager.py`, `scripts/package_for_release.py`):** Exports a copyright-safe public **Figures** repo keeping only original core assets (`pepako_puppet`, `icons`) while bundling excluded mascot packs into standalone & grouped `.companionpack.zip` archives + SHA-256 `index.json` + `SERVER_SYNC.md` ready for a self-hosted static server (supports relative pack URLs, `CLEAN_RELEASE.json` defaults, and optional Bearer token auth via `FIGURES_PACK_SERVER_TOKEN` / `companion_pack_server_token`). Also available inside **Companion Forge & Packs → Export & Server**.
- **Living Personalities, Carry-On Soul, Corridor, Voice Pipeline & Theming (`companion/rooms.py`, `companion/proactive.py`, `companion/corridor.py`, `companion/voice_pipeline.py`, `companion/theming.py`):** Sharper companion voices, auto-appended & editable `emergent_persona.md` self-notes (with `fresh_maturity_mode` debug toggle), sprite-free `.soul.zip` export/import, per-companion `auto_tone_lean` (`lean_casual` / `balanced` / `lean_guide`), opt-in proactive check-ins & cheap Screen Narrator gated by **Hold / DND** + typing/fullscreen detection, bounded `call_companion` & 2-companion **Corridor** mode with silence tokens, composable rule-based IPA voice pipeline, and 5 semantic GTK themes (`default`, `midnight_ink`, `warm_paper`, `retro_crt`, `cachy_cyan`).
- **Companion Studio & Manager, Placeholder Hats & Spriteless Mode (`companion/studio.py`, `shared/ai_lab/pngtuber.py`, `scripts/figures_base.py`):** Hand-craft, enable/disable, edit (`pack.json`, `character.json`, `rig.json`, `mini_app.json`, `interactions.json`, `sprite_engine.py`, `room_decor.json`), and validate companions with zero AI calls (also accessible to Kami via the `companion_studio` tool). Asset-light companions can run in **Placeholder + Hat/Mask** mode (9 procedural Cairo props + app badge) or **Spriteless** mode (chat + mini-app bar only). Includes a lean grouped right-click menu, an 8-drill **Figures Maker** roadmap under `pepako_puppet`, and an isolated Kami-only sandbox launcher (`scripts/figures_base.py`).
- **Built-In Mini-Apps & App Bridges (`companion/mini_apps.py`, `bridges/`, `scripts/install_bridges.py`):** Every built-in companion ships a fallback `mini_app_bar` manifest (room overrides still win) plus dedicated non-intrusive interactions. Zero-dependency stdlib bridges live in `bridges/` for **Krita 5/6** (`pykrita` extension), **Inkscape** (read-only extension + `--watch` CLI), **Audacity** (`mod-script-pipe` + `.aup3` fallback), **Firefox** (title + incognito override watcher), and **KDE Plasma / Kameleon** (`kdeglobals` + `kameleon list`), alongside existing **GIMP** (`ai_gimp_addons`) and **Antigravity** (`antigravity_plugin/`) bridges.
- **Milestone 3 & 4 (Kit WebExt, Guided Bridge Setup, Modular Settings UI, xeyes, Dandy & Rich Music Voices, Paper-Craft Physics Puppet):** Optional Manifest V2 Firefox WebExtension (`bridges/firefox_webext/`) backed by generic `/queue-action` & `/pending-actions` IPC; guided **Bridge Setup...** assistant (`companion/bridge_setup.py`) & `mini_app_bar` buttons; declarative per-engine settings UI (`companion/engine_settings.py`) for every Voice, FX (`intensity`/`speed`), and Motion engine; Dandy filler-word banks (`companion/dandy_voice.py`, supporting one-time **Gemini TTS** bake-to-WAV + custom words + offline formant fallback); richer multi-genre music snippets (`companion/music_snippets.py` with `simple`/`rich`/`lush`, `intensity`, `swing`); and hand-operated `wasu_physics` with wire control rods, organic hand easing, sliding `eye_shutter`/`mouth_slider`, instant `snap_files` hand swaps, Paper Mario 3D flip, and an original exact-cut SVG prototype at `assets/pepako_puppet/paper_craft/`.
- **8 Pluggable Sprite & Puppet Engines (`shared/ai_lab/sprite_engines.py`, `shared/ai_lab/pngtuber.py`):**
  - `smooth` — classic PNGTuber bounce & squash-stretch.
  - `paper_doll` — stepped 8 Hz cutout rig with brass brad pins.
  - `mechanical` — stepped 5 Hz clockwork cutout rig with ticking gear pins.
  - `wasu_puppet` — rigid cardstock linkage inspired by Wasu Art / PEPAKO (`stand`, `torso_slide`, seamless front joints).
  - `wasu_physics` — true physics pull-tab slider, crank-rocker coupling, mechanical stop-pin bounce, `linkage_bar` struts, and secondary dangle settle.
  - `souptoys_physics` — damped spring-pendulum & gravity toy reacting to desktop drag inertia and pokes.
  - `puppet_25d` — depth-parallax (`depth`, `parallax_px`) + foreshortening + cursor-tracked `(yaw, pitch)` + optional directional `yaw_files` (`left`/`center`/`right`).
  - `pose_puppet` — animation-driven mood choreography (`happy`, `thinking`, `sleepy`, `alert`, speech waves) honoring declarative `mood_poses` overrides in `rig.json`.
  - Opt-in custom `sprite_engine.py` packs loadable from `pack_dir` or `rooms/<app_id>/engines/` (`allow_custom_code=True`).
- **Self-Contained Rooms, Room Hub & Modular Mini-Apps (`companion/rooms.py`, `companion/mini_apps.py`):** Each companion lives under `~/.config/ai_gimp_addons/rooms/<app_id>/` (`assets/`, `engines/`, `notes/`, `sounds/`, `interactions.json`, `mini_app.json`, `memory.md`, `history.jsonl`, `room_decor.json`, `privacy.json`). Copy active sprites into `rooms/<app_id>/assets/` (`Room Assets (Custom)`), mount per-companion quick buttons via `mini_app.json`, and export/import portable `.zip` room bundles safely via **Room Hub**.
- **Unprompted & Gated Intrusive Interactions (`companion/interactions.py`):** Non-intrusive interactions run automatically on cooldown via `AutonomyScheduler`. Intrusive gags (walkout, roam zoomies, loud soundboard riff) stay disabled unless opted in per room (`allow_intrusive_interactions` or `enabled_intrusive_ids`). Interactions referencing an unavailable `required_sprite` gracefully fall back to a placeholder cue and file a `missing_sprite` request for Kami.
- **Clean vs. Workshop / Debug UI Mode (`companion/app.py`):** Starts in **Clean** daily mode (chat, mascot, app/mode, quick toggles, and active `mini_app_bar`). Toggle **Workshop / Debug** to reveal Bridge Auto-Overrides, Link Now, Auto-Watch, Settings/Memory expander (including Provider, Orchestrator Model, and `Use Orchestrator`), and the **Debug & Rig Lab** (mood triggers, 2.5D Yaw/Pitch sliders, Reset Physics, Interaction fire tester, live inspector, **Room Hub...**, and **Kami Hub...**).
- **Universal App Auto-Linker, Active-Window Focus & Autostart on Kami (`companion/watcher.py`, `companion/server.py`):** False-positive-safe `/proc` scanner and desktop active-window focus detection (`kdotool` / `xdotool` / `xprop` / `hyprctl`) link and switch companions automatically (`Follow Active Window Focus`), with optional **Autostart on Kami** (ignoring configured background apps like Firefox/Antigravity on launch); temporary bridge overrides (e.g., Firefox private windows -> Kit `incognito`) never overwrite saved `room_decor.json`.
- **Practice & Mastery Roadmaps (`companion/practice.py`):** Per-room `learning_progress.json` (synced with GIMP's `learning_progress.json`), 6-rank XP ladder, GIMP/Krita/Inkscape/Audacity/30-Day Godot tracks, procedural practice PNGs, and AI grading.
- **Multi-Engine Voice, Room Decor & Live FX:** Animalese banks, OpenUTAU voicebanks, real GibberLink FSK (`ggwave`), Bytebeat formulas, Tracker `.mod`/`.xm` snippets (`libopenmpt`), Gemini 3.8 TTS, 2.5D charms/furniture/DDLC mini-agents, Google Fonts speech bubbles, and cached RGBA post-process shaders (`hue_cycle`, `cyber_scanlines`, `hologram`, `glitch_rgb`, `vapor_duotone`).

## Setup & Usage

```bash
# Install portable XDG launcher (`figures` pointing to scripts/figures.py) with SVG app icon
python3 scripts/install_desktop_launcher.py --install

# Launch Figures (clean primary entrypoint)
python3 scripts/figures.py                            # Default launch
python3 scripts/figures.py --safe-mode                # Pause all extensions for recovery
python3 scripts/figures.py --base-only --sandbox /tmp/figures_kami_sandbox --xwayland

# Symlink & validate the live Antigravity hook bridge plugin
./scripts/install_antigravity_bridge.sh

# Inspect, install, or remove all zero-dependency app bridges (krita, inkscape, audacity, firefox, kde, antigravity)
python3 scripts/install_bridges.py --status
python3 scripts/install_bridges.py --install all

# Launch floating mascot directly (or run `figures` from anywhere)
python3 scripts/wilber_companion.py --mascot-only
python3 scripts/figures_base.py --reset --seed-demo   # Isolated Kami-only sandbox (add --xwayland on KDE Plasma Wayland)
python3 scripts/figures_base.py --check               # Headless base + custom engine check
python3 scripts/wilber_companion.py --app pepako_puppet   # Launch Kami Orchestrator
python3 scripts/wilber_companion.py --app firefox --mascot-only
python3 scripts/wilber_companion.py --app antigravity_tan --mascot-only

# Rebuild Kami's 9-layer 2.5D SVG paper puppet
python3 scripts/build_pepako_svg_puppet.py

# Export clean public Figures repo + private companion pack server bundles
python3 scripts/package_for_release.py --clean-repo dist/figures_clean --pack-server dist/pack_server --base-url https://packs.example.com --init-git --overwrite
```

## Connecting to GIMP (`ai_gimp_addons`)

The HTTP IPC server listens on `http://127.0.0.1:18421` (`GET /health`, `GET /linked-app`, `GET /pending-actions`, `POST /state`, `POST /event`, `POST /override`, `POST /queue-action`, `POST /say`). Install [`ai_gimp_addons`](https://github.com/NascretisVibe/ai_gimp_addons) and trigger **Filters → AI Lab → Sync State to Wilber** inside GIMP.

## Docs & Tests

- [Architecture Map (`docs/ARCHITECTURE_MAP.md`)](docs/ARCHITECTURE_MAP.md)
- [Companion Maker Guide (`docs/COMPANION_MAKER_GUIDE.md`)](docs/COMPANION_MAKER_GUIDE.md)
- [App Bridges Guide (`bridges/README.md`)](bridges/README.md)

```bash
python3 -W default -m unittest discover -s tests -q
```

## Credits & Third-Party Mascot Packs

Optional private companion packs are kept out of the clean public `figures` core repository and credited here for clarity:

- **Chibi Godette Cutout** — artwork by [croben](https://croben.itch.io/).
- **Scratch Cat** — default Scratch 3.0 sprite by the MIT Scratch Team (CC BY-SA 2.0).
- **Alonzo** — Snap! mascot from UC Berkeley.

---

*Built and handed over to **Kami** and the **Figures** workshop by **Neon & Helium** (Antigravity) — may your rigs stay crisp, your masks non-destructive, and your context lean.* ✨
