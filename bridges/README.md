# Figures App Bridges

Zero-dependency (stdlib-only) bridges that connect desktop and creative apps to **Figures** over localhost HTTP IPC (`http://127.0.0.1:18421` by default, configurable via `FIGURES_PORT`, `AGY_COMPANION_PORT`, or `companion_port` in `~/.config/ai_gimp_addons/config.json`). Every bridge fails open so host apps keep working cleanly if Figures is closed.

## Current Bridges

| App | Companion | Bridge Location | Mode |
| --- | --- | --- | --- |
| **GIMP 3.2** | Wilber | External repo (`ai_gimp_addons`, `ai-lab-wilber-bridge`) | Plugin IPC + sandbox demos |
| **Antigravity** | Antigravity-tan crew | `antigravity_plugin/antigravity-companion-bridge/` | Lifecycle hooks (`/event`) |
| **Krita 5/6** | Kiki | `bridges/krita/` (`figures_krita_bridge`) | `pykrita` extension + save hooks |
| **Inkscape** | Inkscape Guide | `bridges/inkscape/` (`figures_inkscape_sync.{inx,py}`) | Read-only extension + `--watch` CLI |
| **Audacity** | Audacity Guide | `bridges/audacity/figures_audacity_bridge.py` | `mod-script-pipe` + `.aup3` fallback |
| **Firefox** | Kit | `bridges/firefox/figures_firefox_bridge.py` | Title watcher + incognito `/override` |
| **KDE Plasma / Kameleon** | Konqi, Kori, Katie | `bridges/kde/figures_kde_bridge.py` | `kdeglobals` + `kameleon list` |

## Installing & Managing Bridges

```bash
# List available targets and current install status
python3 scripts/install_bridges.py --list
python3 scripts/install_bridges.py --status

# Install one bridge or all of them
python3 scripts/install_bridges.py --install krita
python3 scripts/install_bridges.py --install all

# Preview without touching disk
python3 scripts/install_bridges.py --install all --dry-run

# Remove cleanly
python3 scripts/install_bridges.py --uninstall inkscape
```

## Shared IPC Contract (`bridges/common.py`)

- `GET /health` — liveness check (`{"ok": true, "service": "ai-lab-companion"}`)
- `POST /state` — lightweight metadata (`app`, `image_name`, `summary`, plus optional fields)
- `POST /event` — discrete triggers (`app`, `event`, `detail`)
- `POST /override` — temporary non-destructive runtime overrides (e.g., Firefox incognito)

Quick smoke check:

```bash
python3 -m bridges.common --health
python3 -m bridges.common --state --app pepako_puppet --summary "Bridge test ping"
```

## Roadmap: Upcoming Asset-Light Bridges

These apps can ship **bridge-first** (using Kami or a lightweight procedural badge until custom mascot art exists):

- **Godot 4** — EditorPlugin watching active scene, script errors, run/play state, and FPS/node counts.
- **libTAS** — Frame counter, rerecord count, savestate slot, and movie playback/recording state watcher.
- **Kdenlive** — `.kdenlive` MLT XML read-only parser reporting tracks, duration, fps, resolution, and render queue status.
- **LMMS** — `.mmp` / `.mmpz` project reader reporting BPM, time signature, active channels, and automation tracks.
- **Blender** — Add-on (starter template already in `companion/forge.py`) streaming scene objects, active render engine, frame range, and render-complete events.
- **VS Code / VS-based IDEs** — Lightweight extension reporting active file, language, diagnostics error/warning count, debug state, and Git branch.
