# Figures Advanced Custom Engine & Extension Guide

This guide covers building custom motion/sprite engines, voice synthesis layers, RGBA post-process shaders, interactive room props, and zero-dependency app bridges for **Figures**.

> All extension folders live under your Figures config directory (`rooms/<app_id>/engines/` or `extensions/`), so core updates can never silently clobber custom work.

---

## 1. Custom Motion & Sprite Engines (`sprite_engine.py`)

Figures loads motion engines from `shared/ai_lab/sprite_engines.py` (built-ins) and optionally from a companion's `pack_dir` or `rooms/<app_id>/engines/sprite_engine.py` when `allow_custom_code: true` is opted in.

### Core Interface

Subclass `BaseSpriteEngine` (or match its duck-typed contract):

```python
from shared.ai_lab.sprite_engines import BaseSpriteEngine


class ElasticCardEngine(BaseSpriteEngine):
    engine_id = "elastic_card"
    label = "Elastic Card"
    uses_rig = False
    renders_procedural = False

    def __init__(self):
        super().__init__()
        self._squash = 1.0
        self._vel = 0.0
        self._stiffness = 140.0
        self._damping = 12.0

    def configure(self, params: dict):
        self._stiffness = float(params.get("stiffness", self._stiffness))
        self._damping = float(params.get("damping", self._damping))

    def poke(self, fx: float = 0.0, fy: float = -110.0):
        self._vel += fy * 0.015

    def step(self, dt: float, state_machine, rig=None):
        dt = max(0.0, min(0.05, float(dt)))
        force = (1.0 - self._squash) * self._stiffness - self._vel * self._damping
        self._vel += force * dt
        self._squash = max(0.75, min(1.28, self._squash + self._vel * dt))
        state_machine.scale_y = self._squash
        state_machine.scale_x = 1.0 / max(0.75, self._squash)
```

### Three Rendering Modes
1. **Pose-only (`uses_rig=False`, `renders_procedural=False`):** Drive `state_machine.tilt_rad`, `scale_x`, `scale_y`, `bounce_y`, `shake_x`, and `head_shear`.
2. **Articulated Cutout Rig (`uses_rig=True`):** Implement `solve_rig(rig, sm, target_w, target_h, anchor_x, anchor_y)` returning part transform dicts (`id`, `x`, `y`, `pivot_x`, `pivot_y`, `w`, `h`, `angle_rad`, `scale_x`, `scale_y`, `state_key`, `joint_pin`, optional `wire_rod` / `linkage_bar` / `paper_shadow`).
3. **Procedural Cairo Canvas (`renders_procedural=True`):** Implement `draw_procedural(cr, sm, anchor_x, anchor_y, pw, ph)` (used by `oscilloscope_crt` and `mesh_3d`).

### Declarative Settings Schema
Add an entry inside `companion/engine_settings.py` so Figures auto-generates sliders, toggles, and dropdowns inside the modular Settings UI with zero manual GTK boilerplate.

---

## 2. Custom Voice Engines & Pipeline Layers

Voice synthesis uses two composable layers:
- **Pre-processor / Translator Layer (`companion/voice_pipeline.py`):** Transforms raw text before synthesis (e.g., rule-based IPA / phonemizer stage, stutter/emphasis tagging, Dandy filler-word injection).
- **Audio Renderer (`companion/voice_engines.py`):** Converts processed text into a mono 16-bit PCM WAV file and returns `(wav_path, duration_s)`.

Register a new voice mode schema in `companion/engine_settings.py` (keys must match `VOICE_MODES`), and remember to honor `voice_pitch`, `voice_speed`, and `mood` so pitch shifting and sleepy cadence stay consistent across engines.

---

## 3. Custom RGBA Sprite FX Shaders

Sprite post-processing runs on cached Pillow RGBA frames inside `shared/ai_lab/pngtuber.py`:
- Function: `apply_sprite_fx_rgba(pil_img, fx_id, phase=0.0, intensity=1.0) -> PIL.Image`
- `phase` cycles in `[0.0, 1.0)` across 24 quantized cache buckets so shaders animate smoothly on low-power CPUs without recomputing every frame.
- Always preserve alpha (`arr[:, :, 3]`) untouched (or mask glow additions by alpha) so floating transparent mascots never pick up rectangular boxes.

---

## 4. Custom Interactive Room Props & 3D Meshes

- **2D Props:** Drop `<prop_id>.png` (256×256 transparent, bottom-aligned with ~7% padding) into `assets/decor/furniture/` or `rooms/<app_id>/decor/furniture/` to override the built-in Cairo fallback.
- **Live Spinning 3D Props:** Drop `<prop_id>.glb` or `<prop_id>.obj` alongside the same stem — `resolve_decor_mesh_path()` auto-upgrades it to live Cairo 3D rendering! Keep meshes compact (`<250 KB`) using `shared.ai_lab.mesh3d.repack_glb_compact(src, dst)`.
- **Wallpapers:** Drop flat 2.5D side-view backdrops (`~76%` wall, `~24%` floor) into `assets/decor/wallpapers/<wp_id>.png`.

---

## 5. Zero-Dependency App Bridges

Figures listens on `http://127.0.0.1:18421` (configurable via `FIGURES_PORT` or `companion_port`):

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/state` | `POST` | Push live app telemetry (`app`, `summary`, `image_name`, plus app-specific fields). |
| `/actions/pending?app_id=<id>` | `GET` | Poll queued safe actions for your live plugin/editor. |
| `/actions/result` | `POST` | Report `{"action_id": "...", "result": {...}}` back to Figures. |
| `/event` | `POST` | Trigger discrete hook events (used by Antigravity hooks & mini-agents). |

### Security Rules for Bridges
- Never touch credentials, cookies, browser passwords, or captcha endpoints inside default read-only bridges.
- Gate every write/launch action through `check_bridge_action_allowed(app_id, required_level)` (`off` < `read_only` < `assisted` < `user_mode`).
- Validate every output file path against forbidden system prefixes and user-approved `allowed_roots`.
- Always import private `bridges.*` lazily (`try: ... except ImportError:`) inside core `companion/` modules so the clean public Figures repo runs cleanly without them.
