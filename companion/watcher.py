"""Action history diffing and change-gated active-window watcher."""

from collections import deque
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

import numpy as np
from PIL import Image


APP_PROCESS_PATTERNS = {
    "gimp": ("gimp",),
    "krita": ("krita",),
    "inkscape": ("inkscape",),
    "audacity": ("audacity",),
    "lmms": ("lmms",),
    "godot": ("godot", "godot4"),
    "scratch": ("scratch-desktop", "edu.mit.scratch"),
    "turbowarp": ("turbowarp",),
    "libtas": ("libtas",),
    "blender": ("blender",),
    "kdenlive": ("kdenlive",),
    "github_copilot": ("github-copilot", "copilot"),
    "obsidian": ("obsidian",),
    "video_player": ("mpv", "haruna", "vlc", "ghb", "handbrake", "ffmpeg"),
    "libresprite": ("libresprite", "aseprite"),
    "steam": ("steam",),
    "firefox": ("firefox",),
    "antigravity_tan": ("antigravity-app", "antigravity"),
}

APP_LINK_PRIORITY = (
    "gimp",
    "krita",
    "inkscape",
    "audacity",
    "lmms",
    "godot",
    "scratch",
    "turbowarp",
    "libtas",
    "blender",
    "kdenlive",
    "github_copilot",
    "obsidian",
    "video_player",
    "libresprite",
    "steam",
    "firefox",
    "antigravity_tan",
)

_WRAPPER_BINARIES = frozenset(
    {"sh", "bash", "zsh", "fish", "dash", "env", "python", "python3", "flatpak", "snap"}
)
_SELF_CMD_MARKERS = ("companion/app.py", "wilber_companion")
_SELF_WINDOW_MARKERS = ("figures", "companion/app.py", "wilber_companion")
_NON_GUI_HELPER_CMD_MARKERS = (
    "--transport stdio",
    "--transport=stdio",
    "mcp_server",
    "mcp-server",
    "figures_mcp",
    "-bridge.py",
    "_bridge.py",
    "figures-",
    "language-server",
    "lsp-server",
)
_NON_GUI_EXE_SUFFIXES = (
    "-mcp",
    "_mcp",
    "-bridge",
    "_bridge",
    "-lsp",
    "_lsp",
    "-server",
    "_server",
    "-daemon",
    "_daemon",
    "-helper",
    "_helper",
    "-cli",
    "_cli",
)
_NON_GUI_SUBWORD_RE = re.compile(
    r"[-_](?:mcp|bridge|lsp|server|daemon|helper|cli)(?:$|[.\-_])"
)


def _normalize_patterns(raw):
    if isinstance(raw, str):
        return (raw.strip().lower(),) if raw.strip() else ()
    if isinstance(raw, (list, tuple, set)):
        return tuple(str(x).strip().lower() for x in raw if str(x).strip())
    return ()


def is_target_app_running(app_id, runner=None):
    """Return True if the target creative app process is running (always True for OS/shell profiles)."""
    clean = (app_id or "gimp").strip().lower()
    patterns = _normalize_patterns(APP_PROCESS_PATTERNS.get(clean))
    if not patterns:
        return True
    if runner is None:
        return bool(detect_running_companion_apps(available_app_ids=(clean,)).get(clean))
    exec_fn = runner
    for pattern in patterns:
        try:
            proc = exec_fn(
                ["pgrep", "-fi", pattern],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            if proc.returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            return True
    return False


def build_process_patterns(extra_packs=None):
    """Build {app_id: tuple[str, ...]} from built-ins plus any forged/external companion packs."""
    patterns = {k: _normalize_patterns(v) for k, v in APP_PROCESS_PATTERNS.items()}
    items = []
    if isinstance(extra_packs, dict):
        items = list(extra_packs.items())
    elif isinstance(extra_packs, (list, tuple)):
        for pack in extra_packs:
            if isinstance(pack, dict):
                pid = (pack.get("app_id") or pack.get("id") or "").strip().lower()
                if pid:
                    items.append((pid, pack))

    for app_id, pack in items:
        clean_id = str(app_id or "").strip().lower()
        if not clean_id or clean_id in patterns or not isinstance(pack, dict):
            continue
        custom = _normalize_patterns(pack.get("process_patterns"))
        if custom:
            patterns[clean_id] = custom
            continue
        # Only fall back to app_id slug for non-OS companion packs
        cat = str(pack.get("category") or "").strip().lower()
        if cat not in ("os", "desktop", "system") and len(clean_id) >= 3:
            slug = clean_id.replace("_", "-")
            patterns[clean_id] = (clean_id, slug) if slug != clean_id else (clean_id,)
    return patterns


def scan_running_processes(proc_root="/proc", exclude_pids=None):
    """Return list of (pid, comm, cmdline) tuples read safely from /proc."""
    root = Path(proc_root)
    if not root.is_dir():
        return []
    excluded = {os.getpid()} if exclude_pids is None else {int(p) for p in exclude_pids}
    entries = []
    try:
        children = list(root.iterdir())
    except OSError:
        return []

    for child in children:
        name = child.name
        if not name.isdigit():
            continue
        pid = int(name)
        if pid in excluded:
            continue
        try:
            comm = (child / "comm").read_text(encoding="utf-8", errors="ignore").strip()
            raw_cmd = (child / "cmdline").read_bytes()
            cmdline = raw_cmd.decode("utf-8", errors="ignore")
        except OSError:
            continue
        cmd_lower = cmdline.replace("\x00", " ").lower()
        if any(marker in cmd_lower for marker in _SELF_CMD_MARKERS):
            continue
        if any(marker in cmd_lower for marker in _NON_GUI_HELPER_CMD_MARKERS):
            continue
        entries.append((pid, comm, cmdline))
    return entries


def _is_non_gui_exe_name(name):
    return bool(name.endswith(_NON_GUI_EXE_SUFFIXES) or _NON_GUI_SUBWORD_RE.search(name))


def _extract_exe_basenames(comm, cmdline):
    names = []
    if comm:
        c = comm.strip().lower()
        if c and not _is_non_gui_exe_name(c):
            names.append(c)
    if cmdline:
        parts = cmdline.split("\x00") if "\x00" in cmdline else cmdline.split()
        argv = [p for p in parts if p]
        if argv:
            first_base = Path(argv[0]).name.lower()
            if not _is_non_gui_exe_name(first_base):
                names.append(first_base)
            if first_base in _WRAPPER_BINARIES or first_base.startswith("python"):
                for arg in argv[1:4]:
                    if arg.startswith("-"):
                        continue
                    cand = Path(arg).name.lower()
                    if not _is_non_gui_exe_name(cand):
                        names.append(cand)
                    break
    return names


def _token_matches_name(pattern, name):
    if not pattern or not name or _is_non_gui_exe_name(name):
        return False
    if name == pattern:
        return True
    return bool(re.match(rf"^{re.escape(pattern)}(?:[-._\d]|$)", name))


def detect_running_companion_apps(available_app_ids=None, patterns=None, proc_entries=None):
    """Return {app_id: [pids...]} for running apps matched strictly by executable/comm name."""
    pat_map = patterns if patterns is not None else APP_PROCESS_PATTERNS
    allowed = None
    if available_app_ids is not None:
        allowed = {str(a).strip().lower() for a in available_app_ids if str(a).strip()}
    entries = scan_running_processes() if proc_entries is None else list(proc_entries)
    running = {}

    for app_id, raw_pats in pat_map.items():
        clean_id = str(app_id or "").strip().lower()
        if allowed is not None and clean_id not in allowed:
            continue
        pats = _normalize_patterns(raw_pats)
        if not pats:
            continue
        pids = []
        for pid, comm, cmdline in entries:
            exe_names = _extract_exe_basenames(comm, cmdline)
            if any(_token_matches_name(pat, exe) for pat in pats for exe in exe_names):
                pids.append(int(pid))
        if pids:
            running[clean_id] = sorted(set(pids))
    return running


def _match_window_text_to_app(text, available_app_ids=None, patterns=None):
    """Map an active window class/title string to a matching companion app_id (ignoring Figures itself)."""
    raw = str(text or "").strip().lower()
    if not raw:
        return None
    if any(marker in raw for marker in _SELF_WINDOW_MARKERS):
        return None
    pat_map = patterns if patterns is not None else APP_PROCESS_PATTERNS
    allowed = None
    if available_app_ids is not None:
        allowed = {str(a).strip().lower() for a in available_app_ids if str(a).strip()}
    tokens = [t for t in re.split(r'[\s"\',:;()\[\]{}|/\\]+', raw) if t]
    for app_id, raw_pats in pat_map.items():
        clean_id = str(app_id or "").strip().lower()
        if allowed is not None and clean_id not in allowed:
            continue
        pats = _normalize_patterns(raw_pats)
        if not pats:
            continue
        for pat in pats:
            if any(_token_matches_name(pat, tok) for tok in tokens):
                return clean_id
    return None


def detect_active_window_app(available_app_ids=None, patterns=None, runner=None):
    """Best-effort detection of the currently focused desktop window's companion app_id.

    Tries kdotool -> xdotool -> xprop -> hyprctl activewindow -j, ignoring Figures itself,
    and returns None gracefully on headless environments or errors.
    """
    exec_fn = runner or subprocess.run
    use_which = runner is None

    def _run_cmd(cmd, timeout=1.2):
        if use_which and not shutil.which(cmd[0]):
            return None
        try:
            proc = exec_fn(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            if proc.returncode == 0 and (proc.stdout or "").strip():
                return proc.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None
        return None

    # 1. KDE Plasma (Wayland/X11) via kdotool
    kdo_cls = _run_cmd(["kdotool", "getactivewindow", "getwindowclassname"])
    if kdo_cls is not None:
        kdo_title = _run_cmd(["kdotool", "getactivewindow", "getwindowname"]) or ""
        return _match_window_text_to_app(f"{kdo_cls} {kdo_title}", available_app_ids, patterns)

    # 2. X11 via xdotool
    xdo_cls = _run_cmd(["xdotool", "getactivewindow", "getwindowclassname"])
    if xdo_cls is not None:
        xdo_title = _run_cmd(["xdotool", "getactivewindow", "getwindowname"]) or ""
        return _match_window_text_to_app(f"{xdo_cls} {xdo_title}", available_app_ids, patterns)

    # 3. X11 via xprop
    xprop_root = _run_cmd(["xprop", "-root", "_NET_ACTIVE_WINDOW"])
    if xprop_root is not None:
        m = re.search(r"0x[0-9a-fA-F]+", xprop_root)
        if m and m.group(0).lower() != "0x0":
            info = _run_cmd(["xprop", "-id", m.group(0), "WM_CLASS", "_NET_WM_NAME", "WM_NAME"])
            if info is not None:
                return _match_window_text_to_app(info, available_app_ids, patterns)

    # 4. Hyprland via hyprctl activewindow -j
    hypr_raw = _run_cmd(["hyprctl", "activewindow", "-j"])
    if hypr_raw is not None:
        try:
            data = json.loads(hypr_raw)
            if isinstance(data, dict):
                combined = " ".join(
                    str(data.get(k) or "") for k in ("class", "initialClass", "title", "initialTitle")
                )
                return _match_window_text_to_app(combined, available_app_ids, patterns)
        except (ValueError, TypeError):
            return None

    return None


class AppAutoLinker:
    """State machine linking the companion to already-open or newly launched apps."""

    def __init__(self, priority=APP_LINK_PRIORITY):
        self.priority = tuple(str(a).strip().lower() for a in priority)
        self.known_running = set()
        self.linked_app = None
        self.manual_pinned_app = None
        self.last_active_app_id = None
        self.initialized = False

    def note_manual_switch(self, app_id):
        clean = (app_id or "").strip().lower()
        self.manual_pinned_app = clean or None

    def _pick_preferred(self, candidates):
        cset = set(candidates)
        if not cset:
            return None
        for app_id in self.priority:
            if app_id in cset:
                return app_id
        return sorted(cset)[0]

    def poll(
        self,
        available_app_ids=None,
        current_app_id=None,
        patterns=None,
        proc_entries=None,
        force_link=False,
        active_app_id=None,
        follow_focus=False,
        autostart_kami=False,
        background_apps=(),
    ):
        running = detect_running_companion_apps(
            available_app_ids=available_app_ids,
            patterns=patterns,
            proc_entries=proc_entries,
        )
        running_set = set(running.keys())
        cur = (current_app_id or "").strip().lower() or None
        act = (active_app_id or "").strip().lower() or None
        bg_set = {str(a).strip().lower() for a in (background_apps or ()) if str(a).strip()}
        newly_opened = sorted(running_set - self.known_running) if self.initialized else sorted(running_set)
        closed = sorted(self.known_running - running_set) if self.initialized else []
        switch_to = None
        event = "steady"

        if not self.initialized or force_link:
            self.initialized = True
            if not running_set:
                self.linked_app = None
                event = "none_running"
            elif autostart_kami and not force_link:
                if follow_focus and act and act in running_set:
                    self.linked_app = act
                    switch_to = act if act != cur else None
                    event = "auto_linked_focus"
                else:
                    fg_running = running_set - bg_set
                    if not fg_running:
                        self.linked_app = None
                        switch_to = None
                        event = "autostart_kami_idle"
                    else:
                        target = self._pick_preferred(fg_running)
                        self.linked_app = target
                        switch_to = target if target != cur else None
                        event = "auto_linked_startup"
            elif follow_focus and act and act in running_set and not force_link:
                self.linked_app = act
                switch_to = act if act != cur else None
                event = "auto_linked_focus"
            elif cur and cur in running_set and not (force_link and self.linked_app == cur):
                self.linked_app = cur
                event = "linked_existing"
            elif force_link and cur and cur in running_set:
                self.linked_app = cur
                event = "linked_existing"
            else:
                target = self._pick_preferred(running_set)
                self.linked_app = target
                switch_to = target if target != cur else None
                event = "auto_linked_startup"
        elif follow_focus and act and act in running_set and act != self.last_active_app_id:
            self.manual_pinned_app = None
            self.linked_app = act
            switch_to = act if act != cur else None
            event = "auto_linked_focus"
        elif newly_opened:
            self.manual_pinned_app = None
            target = self._pick_preferred(newly_opened)
            self.linked_app = target
            switch_to = target if target != cur else None
            event = "auto_linked_launch"
        elif self.linked_app and self.linked_app not in running_set:
            self.linked_app = None
            event = "app_closed"
        elif self.linked_app is None and cur and cur in running_set:
            self.linked_app = cur
            event = "linked_existing"

        self.last_active_app_id = act
        self.known_running = running_set
        return {
            "running": running,
            "linked_app": self.linked_app,
            "active_app": act,
            "switch_to": switch_to,
            "event": event,
            "newly_opened": newly_opened,
            "closed": closed,
        }


_OVERRIDE_KEYS = ("sprite_style", "motion_style", "sprite_fx", "mode_id", "mood")


def _probe_window_titles():
    """Best-effort read of open window titles via xprop (empty list on pure Wayland)."""
    xprop = shutil.which("xprop")
    if not xprop:
        return []
    titles = []
    try:
        root = subprocess.run(
            [xprop, "-root", "_NET_CLIENT_LIST"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if root.returncode != 0:
            return []
        wids = re.findall(r"0x[0-9a-fA-F]+", root.stdout or "")
        for wid in wids[:40]:
            wproc = subprocess.run(
                [xprop, "-id", wid, "WM_NAME", "_NET_WM_NAME"],
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            if wproc.returncode == 0 and wproc.stdout:
                titles.append(wproc.stdout)
    except (OSError, subprocess.SubprocessError):
        return []
    return titles


def detect_firefox_private_window(proc_entries=None, window_titles=None):
    """Return True if Firefox appears to have a Private/Incognito window open."""
    entries = scan_running_processes() if proc_entries is None else list(proc_entries)
    for _pid, comm, cmdline in entries:
        exe_names = _extract_exe_basenames(comm, cmdline)
        if any(_token_matches_name("firefox", ex) for ex in exe_names):
            norm_cmd = (cmdline or "").replace("\x00", " ").lower()
            if "--private-window" in norm_cmd or " -private-window" in norm_cmd:
                return True
    titles = _probe_window_titles() if window_titles is None else list(window_titles)
    for title in titles:
        low = str(title or "").lower()
        if "private browsing" in low or "incognito" in low:
            return True
    return False


class BridgeOverrideController:
    """Apply temporary runtime companion setting overrides from bridges without mutating saved decor."""

    def __init__(self):
        self._baselines = {}
        self._active = {}

    def resolve_payload_overrides(self, app_id, payload, available_styles=None):
        """Translate a bridge IPC payload into desired overrides dict (value=None clears key)."""
        if not isinstance(payload, dict):
            return {}
        clean_app = (app_id or "gimp").strip().lower()
        if payload.get("clear_overrides") is True:
            return {k: None for k in _OVERRIDE_KEYS}

        desired = {}
        explicit = payload.get("bridge_overrides")
        if isinstance(explicit, dict):
            for k in _OVERRIDE_KEYS:
                if k in explicit:
                    val = explicit[k]
                    desired[k] = None if val is None else str(val).strip()

        def _has_style(sid):
            if available_styles is None:
                return True
            return sid in {str(s).strip().lower() for s in available_styles}

        if clean_app == "firefox":
            priv = payload.get("incognito")
            if priv is None:
                priv = payload.get("private_window")
            if priv is not None:
                if bool(priv) and _has_style("incognito"):
                    desired["sprite_style"] = "incognito"
                elif not bool(priv):
                    desired["sprite_style"] = None
        elif clean_app == "cachyos":
            gob = payload.get("goblin_mode")
            if gob is not None:
                if bool(gob) and _has_style("goblin"):
                    desired["sprite_style"] = "goblin"
                elif not bool(gob):
                    desired["sprite_style"] = None
        return desired

    def apply(self, app_id, desired_overrides, current_settings):
        """Return {apply: dict, changed: bool, restored: bool} keeping saved baselines intact."""
        clean_app = (app_id or "gimp").strip().lower()
        if not desired_overrides:
            return {"apply": {}, "changed": False, "restored": False}

        base = self._baselines.setdefault(clean_app, {})
        active = self._active.setdefault(clean_app, {})
        to_apply = {}
        restored = False

        for k, val in desired_overrides.items():
            if k not in _OVERRIDE_KEYS:
                continue
            cur_val = current_settings.get(k)
            if val is None:
                if k in active:
                    restore_val = base.pop(k, "")
                    active.pop(k, None)
                    if cur_val != restore_val:
                        to_apply[k] = restore_val
                    restored = True
            else:
                if k not in active:
                    base[k] = cur_val
                if active.get(k) != val or cur_val != val:
                    active[k] = val
                    to_apply[k] = val

        return {"apply": to_apply, "changed": bool(to_apply), "restored": restored}

    def clear_app(self, app_id):
        clean_app = (app_id or "gimp").strip().lower()
        self._baselines.pop(clean_app, None)
        self._active.pop(clean_app, None)

    def active_for(self, app_id):
        return dict(self._active.get((app_id or "gimp").strip().lower()) or {})


class ActionHistory:
    """Rolling log of structured app-state diffs and visual milestones."""

    def __init__(self, max_entries=25):
        self._entries = deque(maxlen=max(1, int(max_entries)))

    @staticmethod
    def _fmt_time(timestamp=None):
        if timestamp is None:
            return datetime.now().strftime("%H:%M")
        return str(timestamp)

    def record_event(self, summary, timestamp=None):
        """Append a single timestamped milestone entry."""
        clean = " ".join((summary or "").split())
        if not clean:
            return None
        entry = f"{self._fmt_time(timestamp)} — {clean}"
        self._entries.append(entry)
        return entry

    def record_state_diff(self, prev_state, new_state, timestamp=None):
        """Compare prev_state and new_state JSON and record meaningful edits."""
        if not isinstance(new_state, dict):
            return []

        ts = self._fmt_time(timestamp)
        changes = []

        if not isinstance(prev_state, dict) or not prev_state:
            doc = new_state.get("image_name") or new_state.get("doc_name") or "[Untitled]"
            n_layers = len(new_state.get("layers") or [])
            changes.append(f"Synced '{doc}' ({n_layers} layers)")
        else:
            prev_doc = prev_state.get("image_name") or prev_state.get("doc_name")
            new_doc = new_state.get("image_name") or new_state.get("doc_name")
            if new_doc != prev_doc:
                changes.append(f"Switched document to '{new_doc}'")
            elif (
                prev_state.get("width") != new_state.get("width")
                or prev_state.get("height") != new_state.get("height")
            ):
                changes.append(
                    f"Resized canvas to {new_state.get('width')}x{new_state.get('height')}"
                )

            prev_layers = {
                ly.get("name"): ly
                for ly in (prev_state.get("layers") or [])
                if isinstance(ly, dict) and ly.get("name")
            }
            new_layers = {
                ly.get("name"): ly
                for ly in (new_state.get("layers") or [])
                if isinstance(ly, dict) and ly.get("name")
            }

            added = [n for n in new_layers if n not in prev_layers]
            removed = [n for n in prev_layers if n not in new_layers]
            for name in added[:3]:
                changes.append(f"Added layer '{name}'")
            for name in removed[:3]:
                changes.append(f"Removed layer '{name}'")

            for name, cur in new_layers.items():
                old = prev_layers.get(name)
                if not old:
                    continue
                if bool(old.get("visible", True)) != bool(cur.get("visible", True)):
                    vis_lbl = "shown" if cur.get("visible", True) else "hidden"
                    changes.append(f"Layer '{name}' {vis_lbl}")
                if (old.get("mode") or "") != (cur.get("mode") or ""):
                    changes.append(
                        f"Layer '{name}' mode {old.get('mode')} -> {cur.get('mode')}"
                    )
                old_op = float(old.get("opacity", 100.0))
                cur_op = float(cur.get("opacity", 100.0))
                if abs(cur_op - old_op) >= 5.0:
                    changes.append(
                        f"Layer '{name}' opacity {old_op:.0f}% -> {cur_op:.0f}%"
                    )
                if bool(old.get("has_mask", False)) != bool(cur.get("has_mask", False)):
                    mask_lbl = "added mask to" if cur.get("has_mask") else "removed mask from"
                    changes.append(f"{mask_lbl.capitalize()} '{name}'")
                old_fx = list(old.get("filters") or [])
                cur_fx = list(cur.get("filters") or [])
                if cur_fx != old_fx:
                    added_fx = [f for f in cur_fx if f not in old_fx]
                    if added_fx:
                        changes.append(f"Added fx {', '.join(added_fx[:2])} to '{name}'")
                    else:
                        changes.append(f"Updated fx on '{name}'")

            prev_sel = bool((prev_state.get("selection") or {}).get("has_selection"))
            cur_sel = bool((new_state.get("selection") or {}).get("has_selection"))
            if cur_sel != prev_sel:
                changes.append("Selection created" if cur_sel else "Selection cleared")

        recorded = []
        for ch in changes[:6]:
            entry = f"{ts} — {ch}"
            self._entries.append(entry)
            recorded.append(entry)
        return recorded

    def recent(self, limit=12):
        """Return up to limit most recent action history strings."""
        items = list(self._entries)
        if limit and len(items) > limit:
            return items[-limit:]
        return items


def _to_thumb_array(pil_img):
    thumb = pil_img.convert("L").resize((64, 64), Image.Resampling.BILINEAR)
    return np.asarray(thumb, dtype=np.float32)


def compute_image_change_pct(img_a, img_b):
    """Compute mean absolute percentage pixel change (0..100) between two PIL images."""
    if img_b is None:
        return 0.0
    if img_a is None:
        return 100.0
    arr_a = _to_thumb_array(img_a)
    arr_b = _to_thumb_array(img_b)
    diff = np.abs(arr_a - arr_b)
    return round(float((diff.mean() / 255.0) * 100.0), 2)


def capture_active_window_image(tmp_dir=None, timeout=6):
    """Capture the currently focused desktop window silently via KDE spectacle or import."""
    spectacle_bin = shutil.which("spectacle")
    import_bin = shutil.which("import")
    if not spectacle_bin and not import_bin:
        return None

    base_dir = Path(tmp_dir) if tmp_dir else Path(tempfile.gettempdir())
    fd, tmp_path_str = tempfile.mkstemp(prefix="companion_watch_", suffix=".png", dir=str(base_dir))
    os.close(fd)
    tmp_path = Path(tmp_path_str)

    try:
        if spectacle_bin:
            cmd = [spectacle_bin, "-b", "-n", "-a", "-o", str(tmp_path)]
        else:
            cmd = [import_bin, "-window", "root", str(tmp_path)]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0 or not tmp_path.exists() or tmp_path.stat().st_size == 0:
            return None
        with Image.open(tmp_path) as im:
            return im.convert("RGB")
    except Exception:
        return None
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def capture_desktop_screen_image(tmp_dir=None, timeout=6):
    """Capture the full desktop screen silently via KDE spectacle (-f) or ImageMagick import."""
    spectacle_bin = shutil.which("spectacle")
    import_bin = shutil.which("import")
    if not spectacle_bin and not import_bin:
        return None

    base_dir = Path(tmp_dir) if tmp_dir else Path(tempfile.gettempdir())
    fd, tmp_path_str = tempfile.mkstemp(prefix="companion_peek_", suffix=".png", dir=str(base_dir))
    os.close(fd)
    tmp_path = Path(tmp_path_str)

    try:
        if spectacle_bin:
            cmd = [spectacle_bin, "-b", "-n", "-f", "-o", str(tmp_path)]
        else:
            cmd = [import_bin, "-window", "root", str(tmp_path)]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0 or not tmp_path.exists() or tmp_path.stat().st_size == 0:
            return None
        with Image.open(tmp_path) as im:
            return im.convert("RGB")
    except Exception:
        return None
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


class VisualChangeWatcher:
    """Gate periodic screenshots locally so vision LLM only fires on real changes."""

    def __init__(self, threshold_pct=6.0, min_cooldown_s=45.0, clock_fn=None):
        self.threshold_pct = float(threshold_pct)
        self.min_cooldown_s = float(min_cooldown_s)
        self._clock = clock_fn or time.monotonic
        self.last_thumb = None
        self.last_trigger_ts = None

    def reset(self):
        self.last_thumb = None
        self.last_trigger_ts = None

    def check_frame(self, pil_rgb, now=None):
        """Return (should_trigger, change_pct) for the latest captured frame."""
        if pil_rgb is None:
            return False, 0.0

        ts = self._clock() if now is None else float(now)
        thumb = pil_rgb.convert("L").resize((64, 64), Image.Resampling.BILINEAR)

        if self.last_thumb is None:
            self.last_thumb = thumb
            return False, 0.0

        change_pct = compute_image_change_pct(self.last_thumb, thumb)
        if change_pct < self.threshold_pct:
            return False, change_pct

        if self.last_trigger_ts is not None and (ts - self.last_trigger_ts) < self.min_cooldown_s:
            return False, change_pct

        self.last_thumb = thumb
        self.last_trigger_ts = ts
        return True, change_pct


def analyze_image_heuristics(pil_rgb):
    """Fast local CPU check for retina-burn neon saturation or flat/muddy values."""
    if pil_rgb is None:
        return []
    small = pil_rgb.convert("RGB").resize((96, 96), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.float32) / 255.0

    cmax = arr.max(axis=2)
    cmin = arr.min(axis=2)
    delta = cmax - cmin
    sat = np.where(cmax > 1e-5, delta / np.maximum(cmax, 1e-5), 0.0)
    val = cmax

    neon_frac = float(np.mean((sat > 0.88) & (val > 0.65)))
    luma = 0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2]
    luma_std = float(np.std(luma) * 255.0)

    alerts = []
    if neon_frac >= 0.38:
        pct = int(round(neon_frac * 100))
        severity = "extreme" if neon_frac >= 0.60 else "high"
        alerts.append(
            {
                "rule": "retina_burn",
                "mood": "alert",
                "severity": severity,
                "hint": (
                    f"Retina-burn alert: {pct}% of this image is cranked to neon saturation. "
                    "Drop saturation or blend a soft neutral layer over it."
                ),
            }
        )
    if luma_std < 20.0:
        alerts.append(
            {
                "rule": "flat_values",
                "mood": "thinking",
                "severity": "medium",
                "hint": (
                    f"Values look pretty flat (contrast spread={luma_std:.1f}). "
                    "Check grayscale or nudge black/white points in Levels/Curves."
                ),
            }
        )
    return alerts
