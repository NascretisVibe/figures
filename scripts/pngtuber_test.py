#!/usr/bin/env python3
"""Standalone GTK3 + Cairo PNGTuber test app for Wilber and custom character packs."""

import argparse
from pathlib import Path
import random
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[1]
SHARED_DIR = REPO_ROOT / "shared"
if str(SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_DIR))

from ai_lab.pngtuber import (  # noqa: E402
    PngTuberStateMachine,
    create_pngtuber_canvas,
    load_character_pack,
)

WILBER_TIPS = [
    ("idle", "Tip: Use Layer Masks instead of Eraser so you can bring back edges anytime!"),
    ("happy", "Try Black Magic Select with a rough lasso + a green '+' click for crisp cutouts!"),
    ("thinking", "Too much contrast? Open Colors -> Curves and lift the black point just a tiny bit."),
    ("alert", "Hey! When did you last save your .xcf file? Ctrl+S before experimenting!"),
    ("idle", "Press Shift+Q in GIMP to toggle Quick Mask and paint selection edges with any brush."),
    ("sleepy", "Late-night editing? Remember to rest your eyes—and save a backup layer!"),
]


def _run_app(character_dir, windowed=False):
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    pack = load_character_pack(character_dir, auto_create_starter=True)
    sm = PngTuberStateMachine(
        talk_cycle_ms=pack["talk_cycle_ms"],
        blink_min_s=pack["blink_min_s"],
        blink_max_s=pack["blink_max_s"],
        blink_duration_s=pack["blink_duration_s"],
    )

    state = {
        "pack": pack,
        "transparent": not windowed,
        "always_on_top": True,
        "tip_idx": 0,
    }

    # --- CSS styling for the speech bubble ---
    css = Gtk.CssProvider()
    css.load_from_data(
        b"""
        .wilber-bubble {
            background-color: rgba(28, 32, 40, 0.92);
            color: #f4f6fa;
            border: 2px solid #4cc9f0;
            border-radius: 12px;
            padding: 8px 12px;
        }
        """
    )
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )

    # --- Floating Mascot Window ---
    mascot_win = Gtk.Window(title=f"{pack['name']} PNGTuber Test")
    mascot_win.set_decorated(windowed)
    mascot_win.set_keep_above(True)
    mascot_win.set_resizable(False)
    mascot_win.set_app_paintable(True)

    screen = mascot_win.get_screen()
    rgba_visual = screen.get_rgba_visual() if screen else None
    if rgba_visual is not None and screen.is_composited():
        mascot_win.set_visual(rgba_visual)

    def _on_mascot_draw(_widget, cr):
        if state["transparent"] and rgba_visual is not None and screen.is_composited():
            cr.set_source_rgba(0.0, 0.0, 0.0, 0.0)
        else:
            cr.set_source_rgba(0.14, 0.16, 0.20, 0.95)
        cr.set_operator(1)  # cairo.OPERATOR_SOURCE
        cr.paint()
        cr.set_operator(2)  # cairo.OPERATOR_OVER
        return False

    mascot_win.connect("draw", _on_mascot_draw)

    mascot_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    mascot_vbox.set_border_width(8)

    bubble_box = Gtk.Box()
    bubble_box.get_style_context().add_class("wilber-bubble")
    bubble_lbl = Gtk.Label(xalign=0.5)
    bubble_lbl.set_line_wrap(True)
    bubble_lbl.set_max_width_chars(30)
    bubble_box.pack_start(bubble_lbl, True, True, 0)
    bubble_box.set_no_show_all(True)
    bubble_box.hide()

    canvas = create_pngtuber_canvas(pack, sm)
    mascot_vbox.pack_start(bubble_box, False, False, 0)
    mascot_vbox.pack_start(canvas, True, True, 0)

    event_box = Gtk.EventBox()
    event_box.set_visible_window(False)
    event_box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
    event_box.add(mascot_vbox)
    mascot_win.add(event_box)

    # --- Compact Control Panel Window ---
    ctrl_win = Gtk.Window(title="PNGTuber Test Controls")
    ctrl_win.set_default_size(420, 260)
    ctrl_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    ctrl_vbox.set_border_width(10)

    pack_lbl = Gtk.Label(xalign=0.0)
    pack_lbl.set_line_wrap(True)
    pack_lbl.set_text(f"Character: {pack['name']} ({pack['pack_dir']})")
    ctrl_vbox.pack_start(pack_lbl, False, False, 0)

    # Mood buttons
    mood_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    mood_buttons = [
        ("idle", "Idle"),
        ("thinking", "Thinking"),
        ("happy", "Happy"),
        ("sleepy", "Sleepy"),
        ("alert", "Alert (Save!)"),
    ]
    for m_id, m_lbl in mood_buttons:
        btn = Gtk.Button(label=m_lbl)

        def _on_mood(_b, mood_name=m_id):
            sm.set_mood(mood_name)
            canvas.queue_draw()

        btn.connect("clicked", _on_mood)
        mood_box.pack_start(btn, True, True, 0)
    ctrl_vbox.pack_start(mood_box, False, False, 0)

    # Speech input row
    speak_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    speak_entry = Gtk.Entry()
    speak_entry.set_placeholder_text("Type something for Wilber to say...")
    speak_entry.set_hexpand(True)
    speak_btn = Gtk.Button(label="Speak")
    speak_btn.get_style_context().add_class("suggested-action")
    tip_btn = Gtk.Button(label="Random Tip")
    speak_box.pack_start(speak_entry, True, True, 0)
    speak_box.pack_start(speak_btn, False, False, 0)
    speak_box.pack_start(tip_btn, False, False, 0)
    ctrl_vbox.pack_start(speak_box, False, False, 0)

    # Pack reload / folder picker row
    pack_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    reload_btn = Gtk.Button(label="Reload Sprites")
    choose_btn = Gtk.Button(label="Load Character Folder...")
    pack_box.pack_start(reload_btn, False, False, 0)
    pack_box.pack_start(choose_btn, False, False, 0)
    ctrl_vbox.pack_start(pack_box, False, False, 0)

    # Window toggles
    toggles_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    top_check = Gtk.CheckButton(label="Always on Top")
    top_check.set_active(True)
    trans_check = Gtk.CheckButton(label="Transparent Backdrop")
    trans_check.set_active(state["transparent"])
    toggles_box.pack_start(top_check, False, False, 0)
    toggles_box.pack_start(trans_check, False, False, 0)
    ctrl_vbox.pack_start(toggles_box, False, False, 0)

    status_lbl = Gtk.Label(
        label="Drag the mascot to move it · Right-click mascot for quick menu.",
        xalign=0.0,
    )
    status_lbl.set_line_wrap(True)
    ctrl_vbox.pack_start(status_lbl, False, False, 0)
    ctrl_win.add(ctrl_vbox)

    def _speak_text(text, mood=None):
        clean = (text or "").strip()
        if not clean:
            return
        if mood:
            sm.set_mood(mood)
        sm.say(clean)
        bubble_lbl.set_text(clean)
        bubble_box.show_all()

    def _on_speak(*_args):
        _speak_text(speak_entry.get_text())

    def _on_random_tip(_btn):
        idx = state["tip_idx"] % len(WILBER_TIPS)
        state["tip_idx"] += 1
        mood, line = WILBER_TIPS[idx]
        _speak_text(line, mood=mood)

    def _reload_current_pack(new_dir=None):
        target_dir = new_dir or state["pack"]["pack_dir"]
        try:
            new_pack = load_character_pack(target_dir, auto_create_starter=False)
        except Exception as exc:
            status_lbl.set_text(f"Reload failed: {exc}")
            return
        state["pack"] = new_pack
        canvas.reload_pack(new_pack)
        mascot_win.set_title(f"{new_pack['name']} PNGTuber Test")
        pack_lbl.set_text(f"Character: {new_pack['name']} ({new_pack['pack_dir']})")
        status_lbl.set_text(f"Loaded sprites for '{new_pack['name']}'.")

    def _on_choose_folder(_btn):
        chooser = Gtk.FileChooserDialog(
            title="Select PNGTuber Character Folder (containing character.json)",
            parent=ctrl_win,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        chooser.add_button("_Cancel", Gtk.ResponseType.CANCEL)
        chooser.add_button("_Open", Gtk.ResponseType.OK)
        if chooser.run() == Gtk.ResponseType.OK:
            folder = chooser.get_filename()
            chooser.destroy()
            _reload_current_pack(folder)
        else:
            chooser.destroy()

    def _on_top_toggled(cb):
        val = cb.get_active()
        state["always_on_top"] = val
        mascot_win.set_keep_above(val)

    def _on_trans_toggled(cb):
        state["transparent"] = cb.get_active()
        mascot_win.queue_draw()

    def _toggle_controls(*_args):
        if ctrl_win.get_visible():
            ctrl_win.hide()
        else:
            ctrl_win.show_all()

    def _on_mascot_click(_widget, event):
        if event.button == 1:
            mascot_win.begin_move_drag(
                event.button, int(event.x_root), int(event.y_root), event.time
            )
            return True
        if event.button == 3:
            menu = Gtk.Menu()
            m_ctrl = Gtk.MenuItem(label="Toggle Controls")
            m_ctrl.connect("activate", _toggle_controls)
            m_top = Gtk.MenuItem(label="Toggle Always on Top")
            m_top.connect("activate", lambda _i: top_check.set_active(not top_check.get_active()))
            m_reload = Gtk.MenuItem(label="Reload Sprites")
            m_reload.connect("activate", lambda _i: _reload_current_pack())
            m_quit = Gtk.MenuItem(label="Quit")
            m_quit.connect("activate", lambda _i: Gtk.main_quit())
            for item in (m_ctrl, m_top, m_reload, Gtk.SeparatorMenuItem(), m_quit):
                menu.append(item)
            menu.show_all()
            menu.popup_at_pointer(event)
            return True
        return False

    speak_btn.connect("clicked", _on_speak)
    speak_entry.connect("activate", _on_speak)
    tip_btn.connect("clicked", _on_random_tip)
    reload_btn.connect("clicked", lambda _b: _reload_current_pack())
    choose_btn.connect("clicked", _on_choose_folder)
    top_check.connect("toggled", _on_top_toggled)
    trans_check.connect("toggled", _on_trans_toggled)
    event_box.connect("button-press-event", _on_mascot_click)
    mascot_win.connect("destroy", Gtk.main_quit)
    ctrl_win.connect("delete-event", lambda w, _e: (w.hide(), True)[1])

    last_t = [time.monotonic()]

    def _tick():
        now = time.monotonic()
        dt = now - last_t[0]
        last_t[0] = now
        was_speaking = sm.speaking
        sm.tick(dt)
        if was_speaking and not sm.speaking:
            bubble_box.hide()
        canvas.queue_draw()
        return True

    GLib.timeout_add(33, _tick)

    ctrl_win.show_all()
    mascot_win.show_all()
    _speak_text("Hi! I'm Wilber. Drag me around or test my moods below!", mood="happy")
    Gtk.main()


def main():
    parser = argparse.ArgumentParser(
        description="Launch the standalone Wilber / custom-pack PNGTuber test window."
    )
    parser.add_argument(
        "--character",
        default=str(REPO_ROOT / "assets" / "wilber_pngtuber"),
        help="Path to character pack directory containing character.json",
    )
    parser.add_argument(
        "--windowed",
        action="store_true",
        help="Show normal window decorations instead of transparent floating mode",
    )
    args = parser.parse_args()
    _run_app(args.character, windowed=args.windowed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
