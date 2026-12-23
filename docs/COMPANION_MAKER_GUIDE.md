# Companion Maker Guide (Kami Modding Manual)

Build custom desktop companions, articulated Wasu-Art paper puppets, Souptoys-style spring-gravity toys, and app bridges without repacking a giant AppImage.

---

## 1. Modular Companion Pack Layout

Drop any folder into `~/.config/ai_gimp_addons/packs/<app_id>/` (or export it with **Companion Forge & Packs...** as a portable `.companionpack.zip`):

```text
my_companion/
├── pack.json              # Name, category, process_patterns, optional sprite_engine
├── character.json         # Display size, moods, optional sprite_engine
├── idle.png               # Required base sprite (transparent RGBA)
├── blink.png talk.png thinking.png happy.png sleepy.png alert.png
├── rig.json               # Optional multi-part articulated cutout rig
├── rig_parts/             # torso.png, head_idle.png, arm_l.png, tail.png...
├── bridge/                # Optional app-side plugin/watcher pushing IPC JSON
├── rag/                   # Scoped markdown/txt cheat-sheets
└── sprite_engine.py       # Optional opt-in custom motion engine
```

Per-user mutable state always lives separately inside each companion's **Room**:
`~/.config/ai_gimp_addons/rooms/<app_id>/`
(`memory.md`, `decor.json`, `privacy.json`, `learning_progress.json`, `sounds/`).

---

## 2. Built-in Sprite & Puppet Engines

Set `"sprite_engine"` in `character.json` / `pack.json`, or switch live from the mascot right-click menu (**Motion Style**):

| Engine ID | Style | Notes |
| --- | --- | --- |
| `smooth` | Smooth Spring | Classic single-sprite PNGTuber bounce & squash-stretch |
| `paper_doll` | Paper-Doll Cutout | Stepped 8 Hz cutout motion with brass brad pins |
| `mechanical` | Clockwork Mechanical | Stepped 5 Hz escapement recoil + ticking gears |
| `wasu_puppet` | **Wasu-Art Paper Puppet** | Rigid cardstock pull-tab linkage (`@Cermrnl`-inspired) with slotted vertical travel, lever counter-pivots, paper-tab pins & subtle cardstock drop shadows |
| `souptoys_physics` | **Souptoys Spring-Gravity Toy** | Semi-implicit Euler 2D pendulum + gravity springs; dragging the window or poking the mascot swings & rebounds parts physically |

Any single-image sprite pack automatically gets an in-memory **torso + head** cutout slice, so all 5 engines work immediately — or click **Build Editable Paper-Doll Cutout Rig...** to save editable PNGs under `rig_parts/`.

---

## 3. Authoring Wasu-Art & Souptoys `rig.json` Parts

Example `rig.json` with a cardstock head, swinging tail, and tuned Souptoys physics:

```json
{
  "name": "My Articulated Puppet",
  "joint_pin": "brass_brad",
  "canvas_size": [512, 512],
  "parts": [
    {
      "id": "torso",
      "file": "rig_parts/torso.png",
      "parent": null,
      "pivot": [0.5, 1.0],
      "attach": [0.5, 1.0],
      "z": 0,
      "motion": "breathe",
      "stiffness": 70.0,
      "damping": 9.0,
      "mass": 1.4,
      "gravity": 9.8
    },
    {
      "id": "head",
      "file": "rig_parts/head_idle.png",
      "state_files": {
        "idle": "rig_parts/head_idle.png",
        "talk": "rig_parts/head_talk.png",
        "happy": "rig_parts/head_happy.png"
      },
      "parent": "torso",
      "pivot": [0.5, 0.90],
      "attach": [0.5, 0.14],
      "z": 10,
      "motion": "head_bob",
      "amp": 0.10,
      "stiffness": 42.0,
      "damping": 5.8,
      "mass": 0.85,
      "max_angle": 0.60,
      "joint_pin": "paper_tab"
    },
    {
      "id": "tail",
      "file": "rig_parts/tail.png",
      "parent": "torso",
      "pivot": [0.15, 0.50],
      "attach": [0.85, 0.72],
      "z": -5,
      "motion": "tail_wag",
      "amp": 0.16,
      "phase": -1.0,
      "stiffness": 28.0,
      "damping": 4.0,
      "mass": 0.45,
      "gravity": 12.0
    }
  ]
}
```

### Tuning Tips
- **Wasu-Art snappy cardstock feel:** keep parts rigid (`amp` around `0.08–0.16`), flip `phase` negative on opposing limbs/ears so they counter-pivot through the pull-tab linkage, and add a `jaw_flap` part if you want a hinged mouth!
- **Souptoys floppy plush feel:** lower `stiffness` (`20–38`), lower `damping` (`3.5–5.5`), raise `gravity` (`12–18`).
- **Souptoys snappy bobblehead:** raise `stiffness` (`60–90`), moderate `damping` (`6–8`).
- **Live 8-part SVG Reference Puppet:** inspect `assets/pepako_puppet/rig_parts_svg/` and rerun `python3 scripts/build_pepako_svg_puppet.py` to see a complete `legs` (`stand`) + `torso` (`torso_slide`) + `arm_l/r` + `tail` + `ear_l/r` + 7-expression `head` PEPAKO rig built purely from SVG!

---

## 4. Writing a Custom `sprite_engine.py`

Custom engines are **opt-in** (`allow_custom_code=True` when loading untrusted packs). Place `sprite_engine.py` in your pack folder implementing `create_engine()`:

```python
from shared.ai_lab.sprite_engines import SpriteEngineBase

class PendulumEngine(SpriteEngineBase):
    engine_id = "my_pendulum"
    label = "Custom Pendulum"
    uses_rig = True

    def step(self, dt, state_machine, rig=None):
        ...

    def inject_motion(self, dx, dy, dt=0.033):
        ...

    def poke(self, fx=0.0, fy=-120.0):
        ...

    def solve_rig(self, rig, state_machine, target_w=None, target_h=None, anchor_x=0.0, anchor_y=0.0):
        return [...]  # same dict fields as compute_rig_transforms

def create_engine():
    return PendulumEngine()
```

---

## 5. Custom App Bridges & Auto-Linking

The companion exposes a local HTTP IPC server on **`http://127.0.0.1:18421`**:
- `GET /health` -> `{"ok": true, "service": "ai-lab-companion"}`
- `GET /linked-app` -> `{"ok": true, "linked_app": "gimp", "running": ["gimp"], "auto_link": true}`
- `POST /state` -> send JSON `{ "app": "my_app", "image_name": "doc.proj", "layers": [...], "summary": "...", "snapshot_b64": "..." }`
- `POST /event` -> push discrete triggers (save, build finished, error toast)
- `POST /override` -> temporarily override companion runtime settings **without mutating saved `decor.json`**!

### Bridge-Driven Runtime Overrides

Send either an explicit `"bridge_overrides"` dict or app shorthand flags to `/state`, `/event`, or `/override`:

```json
{"app": "firefox", "incognito": true}
{"app": "cachyos", "goblin_mode": true}
{"app": "my_app", "bridge_overrides": {"sprite_style": "night", "motion_style": "wasu_puppet", "sprite_fx": "hologram", "mode_id": "roast"}}
{"app": "firefox", "clear_overrides": true}
```

Clearing an override (or passing `false`) restores the user's original style/motion/FX/mode cleanly.

To enable **Auto-Link Open Apps**, declare `"process_patterns": ["my-app-bin"]` in `pack.json`. Matching checks `/proc/<pid>/comm` and executable basename (never arbitrary path substrings).

---

## 6. Lightweight Distribution (Instead of Heavy AppImages)

Install a clean desktop launcher entry + `~/.local/bin/ai-companion` command pointing straight at your checkout:

```bash
python3 scripts/install_desktop_launcher.py --install
```

Uninstall anytime with `--uninstall`. Share individual companions as small **`.companionpack.zip`** files rather than bundling Python/GTK/1GB voice libraries.

---

## 7. Companion Studio, Placeholder Hats & Kami-Only Sandbox

- **Companion Studio & Manager (`companion/studio.py`):** Open via right-click **Companions → Companion Studio & Manager...** (or Kami's mini-app bar button **Companion Studio**). Manage enabled/disabled companions, hand-craft new placeholder/spriteless companions (with optional `mini_app.json`, `interactions.json`, and starter `sprite_engine.py`), edit manifests/engines directly with syntax validation, and verify custom engines load cleanly.
- **Placeholder + Hats/Masks & Spriteless Modes:** Any companion can switch between `auto` (sprites if installed, else placeholder), `placeholder` (avatar + procedural Cairo hat/mask overlay + badge pill), and `spriteless` (chat + mini-app bar only, mascot window hidden) via **Appearance & Rig → Display Mode / Hats & Masks**.
- **Available Hats & Masks:** `headphones`, `hardhat`, `wizard_hat`, `visor`, `palette_beret`, `stopwatch`, `clapperboard`, `code_glasses`, `fox_mask`.
- **Figures Maker Practice Roadmap:** Open **Practice & Roadmap...** while on Kami (`pepako_puppet`) to follow the 8-drill **Figures Maker: Build Your Own Companion** track (desk/motion → placeholder → `mini_app.json` → `interactions.json` → `rig.json` → custom `sprite_engine.py` → HTTP bridge → `.companionpack.zip`).
- **Kami-Only Base Sandbox (`scripts/figures_base.py`):** Test adding companions and custom engines cleanly without touching `~/.config/ai_gimp_addons`:

```bash
# Headless self-check (Kami-only -> handcraft demo_bot -> validate custom sprite_engine.py)
python3 scripts/figures_base.py --check

# Launch clean Kami-only sandbox with a demo custom-engine companion
python3 scripts/figures_base.py --reset --seed-demo

# KDE Plasma 6 Wayland tip: force XWayland for always-on-top & roaming window moves
python3 scripts/figures_base.py --xwayland
```
