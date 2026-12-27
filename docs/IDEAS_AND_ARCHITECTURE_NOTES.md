# Figures Ideas, Peer Bridges & Architecture Notes

Collected brainstorming and concrete technical designs for the next evolution of **Figures**.

---

## 1. Making Companion Interactions Feel Naturally Alive

- **Silence discipline over chatter:** Give every companion a small "comfort cooldown" after replying and allow *silent reactions* (blink, tilt, tiny icon puff, subtle prop glow) instead of spending tokens on text every time an app state shifts.
- **Shared project arcs:** Store a tiny 3-line `current_goal.txt` per room so companions notice continuity across sessions (*"Still polishing that jump arc?"* instead of cold generic greetings).
- **Earned micro-reactions:** Trigger subtle happy hops or trophy sparkles when a real milestone lands (git commit, clean `.kdenlive` check with 0 missing clips, passed Godot `--check-only`, completed practice drill).
- **Respectful pacing:** Pair Hold/DND + Edge Peek with ambient visual cues (e.g., sleepy droop during idle overnight server hours or high-RAM warm window tint in Room Mode).

---

## 2. Bidirectional GitHub Copilot / IDE Peer-Companion Bridge

Can **GitHub Copilot** (AppImage / VS Code extension) and **Figures** work together as *peers*? Yes — without fragile GUI scraping:

1. **Figures → Copilot (MCP Server):** Expose a tiny read/write local MCP server (`figures_mcp.py`, stdio or HTTP) wrapping Figures IPC:
   - `figures_get_room_state(app_id)` — lets Copilot read live GIMP/Godot/Kdenlive/Scratch context or room memory.
   - `figures_send_note(app_id, message)` — lets Copilot whisper a status update or hand a task to a Figures mascot (e.g., *"Hey Suzanne, I exported `chair.glb`, can you inspect?"*).
   - `figures_request_kami(title, details)` — queues requests into Kami's inbox directly from the IDE.
2. **Copilot → Figures (Workspace Bridge):** A lightweight `bridges/ide_git/` watcher monitoring active git branch, dirty diff counts, last commit message, and test runner output, giving a peer mascot ("Octo-buddy" / IDE companion) live coding awareness.
3. **Peer Handoff Protocol:** Both tools share structured JSON envelopes over `127.0.0.1:18421` (`from`, `to`, `summary`, `artifacts`, `next_step`) — zero screen-scraping and zero risk of hijacking mouse/keyboard.

---

## 3. Best Next Target Apps vs. Overkill

### Great Hobby & Fun Targets (High Value, Clean File Formats)
- **Obsidian / Markdown vaults** — Plain `.md` + YAML frontmatter; a librarian companion organizing daily notes, backlinks, and stray ideas.
- **Aseprite / LibreSprite** — Sprite-sheet dimensions, palette counts, animation frame tags, Lua plugin live IPC.
- **Tiled / LDtk** — Pure JSON/XML tilemaps & entity layouts; instant companion QA for missing tilesets or colliding spawns.
- **Pico-8 / TIC-80** — Tiny self-contained Lua/cartridge text formats; joyful game-jam pairing alongside Scratch/Godot.
- **MuseScore / Sonic Pi** — Score XML / live Ruby OSC messages (`127.0.0.1:4560`) — pairs brilliantly with Room Boombox!
- **Anki** — Local SQLite/AnkiConnect HTTP bridge for spaced-repetition nudges without nagging.
- **mpv** — Built-in JSON IPC Unix socket for timestamped video study notes and clip bookmarks.
- **OpenSCAD** — Pure code-to-STL/3MF parametric 3D modeling (an LLM's native playground, like the new SVG Studio!).

### Lower Priority / Often Overkill
- **Steam / game launchers:** Mostly passive storefront metadata; low creative leverage.
- **Wine / PortProton / Bottles:** Fragile per-game prefix configs; better kept as a narrow troubleshooting doc or CachyOS-tan helper rather than a dedicated mascot.
- **EasyEffects:** Deep real-time DSP graphs; easier to keep as an occasional guide/preset generator than an always-on watcher.

---

## 4. Optimizing LLM Vision & Visual Skimming

LLMs burn tokens fast and struggle to "skim" full 1080p screenshots. A 4-tier funnel solves most of this:

1. **Structured-first digest (0 image tokens):** Always send the DOM/XML/scene/layer tree first (Godot `.tscn`, Kdenlive MLT, SVG layers, Scratch `.sb3` pseudocode, Firefox accessibility tree).
2. **Perceptual diff-gated crop patches:** Split captures into a coarse grid (e.g., 4×4 tiles), hash/diff against the previous frame, and send **only changed regions** cropped tight at readable resolution.
3. **Two-stage skim → zoom:** Use a tiny/cheap vision pass (or local captioner/OCR) to find the region of interest on a downscaled `640px` overview, then request a single crisp high-res crop of *only* that box for the reasoning model.
4. **Vector round-trip preview (`svg_canvas.py`):** Let models *draw in coordinates* (declarative JSON → SVG → `rsvg-convert` 512px preview) rather than guessing pixels blindly.

---

## 5. Next-Gen Sound, Motion & Shader Ideas

- **Sound & Voice Engines:**
  - *LPC / Klatt Formant Vocoder:* Retro robotic speech with vowel morphing straight from text syllables (zero external weights).
  - *FM 2-Operator Chiptune Babble:* Sega Genesis / Yamaha-style expressive pitch-bent vocalizations tuned per mood.
  - *Lo-Fi Vinyl / Tape Flutter Layer:* Composable post-FX stage inside `voice_pipeline.py` adding subtle warmth, wow/flutter, and soft saturation.
- **Motion Engines:**
  - *Flipbook Cel Loop:* Support 2–4 numbered frame cycles (`idle_0.png..idle_3.png`) with adjustable smear/FPS (pairs nicely with Aseprite).
  - *Verlet Ribbon / Scarf Physics:* 4-node point-mass chain attached to anchor points for lively capes, hair, or controller-cord scarves.
  - *Comic Anticipation & Follow-Through:* 3-frame squash anticipation before hops and mood swaps.
- **Sprite FX Shaders:**
  - *Ordered Bayer Dither (1-bit / 4-color DMG GameBoy palette).*
  - *Halftone Comic Dots* (great for Inkscape/GIMP studio vibes).
  - *CRT Aperture Grille + Bloom* (pairs with `oscilloscope_crt` and `amber_terminal` / `retro_crt` themes).
