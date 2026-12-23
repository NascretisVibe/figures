#!/usr/bin/env python3
"""Standalone CLI & GTK3 Audio Testbed / Soundboard for Companion voices, custom packs, and radio SFX."""

import argparse
from pathlib import Path
import subprocess
import sys
import time

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from companion.audio import SoundEngine, generate_blip_wav, list_sound_styles  # noqa: E402
from companion.rooms import ensure_room, list_custom_sounds  # noqa: E402
from companion.speech import VOICE_MODES, TypewriterSpeechController  # noqa: E402


def _print_list(engine):
    styles = list_sound_styles()
    print(f"Audio player: {engine.get_player_name()}")
    current_group = None
    for item in styles:
        grp = item["group"]
        if grp != current_group:
            current_group = grp
            print(f"\n== {grp} ==")
        custom_files = list_custom_sounds(
            item["id"],
            rooms_dir=engine.rooms_dir,
            assets_sounds_dir=engine.assets_sounds_dir,
        )
        custom_note = f" [custom: {len(custom_files)}]" if custom_files else ""
        print(
            f"  {item['id']:<26} {item['label']}{custom_note}\n"
            f"      {item['description']}"
        )
    print(f"\nTotal styles: {len(styles)}")


def _play_cli(engine, style, variant=0, count=1, gap_ms=160):
    played_any = False
    for idx in range(max(1, int(count))):
        v = (int(variant) + idx) % 4
        ok, source, path = engine.play_style(
            style, variant=v, bypass_rate_limit=True
        )
        print(f"[{source}] {style} (variant={v}) -> {path.name} ({'played' if ok else 'not played'})")
        if ok:
            played_any = True
        if idx + 1 < count:
            time.sleep(max(0.0, float(gap_ms) / 1000.0))
    return 0 if played_any or engine.get_player_name() == "none" else 1


def _play_all_cli(engine):
    styles = list_sound_styles()
    for idx, item in enumerate(styles):
        ok, source, path = engine.play_style(
            item["id"], variant=0, bypass_rate_limit=True
        )
        print(
            f"[{source}] {item['id']:<26} ({item['label']}) -> {path.name} "
            f"({'played' if ok else 'no player'})"
        )
        if idx + 1 < len(styles):
            time.sleep(0.35)
    return 0


def _play_sentence_cli(
    engine,
    style,
    sentence,
    voice_mode="auto",
    bank="default",
    stride=2,
    bytebeat_preset="42_melody",
    bytebeat_formula="",
    mod_file="",
    tts_voice="Kore",
    pitch=1.0,
    speed=1.0,
    handshake=True,
    ggwave_protocol=1,
    chopped=False,
    tracker_mode="blips",
    tracker_channels="1,2",
    mood="idle",
):
    clean = (style or "gimp").strip().lower()
    if voice_mode in ("animalese", "utau", "gibberlink", "bytebeat", "tracker_mod", "gemini_tts") or (
        voice_mode == "auto" and clean in ("krita", "antigravity_tan")
    ):
        api_key = ""
        if voice_mode == "gemini_tts":
            import sys as _sys

            shared_dir = Path(__file__).resolve().parents[1] / "shared"
            if str(shared_dir) not in _sys.path:
                _sys.path.insert(0, str(shared_dir))
            from ai_lab.config import get_api_key, load_config

            api_key = get_api_key(load_config(), "gemini")
        print(f"Speaking [{style}] voice_mode={voice_mode}: {sentence!r}")
        ok, dur_s, path, lbl = engine.play_sentence(
            style,
            sentence,
            voice_mode=voice_mode,
            animalese_bank=bank,
            voice_opts={
                "bytebeat_preset": bytebeat_preset,
                "bytebeat_formula": bytebeat_formula,
                "bytebeat_chopped": chopped,
                "tracker_mod_file": mod_file,
                "tracker_play_mode": tracker_mode,
                "tracker_channels": tracker_channels,
                "tts_voice": tts_voice,
                "voice_pitch": pitch,
                "voice_speed": speed,
                "gibberlink_handshake": handshake,
                "gibberlink_protocol": ggwave_protocol,
            },
            api_key=api_key,
            mood=mood,
        )
        print(f"  [{lbl}] -> {path.name if path else 'none'} ({dur_s:.2f}s, {'ok' if ok else 'no player'})")
        if ok and dur_s > 0:
            time.sleep(dur_s + 0.05)
        return 0
    ctrl = TypewriterSpeechController()
    ctrl.start(sentence, chars_per_sec=34.0, blip_stride=stride)
    print(f"Speaking [{style}] voice_mode={voice_mode} bank={bank}: {sentence!r}")
    step = 0.02
    while ctrl.revealing:
        ev = ctrl.tick(step)
        if ev["trigger_char"]:
            ok, src, path = engine.play_speech_char(
                style,
                ev["trigger_char"],
                inflection=ev["inflection"],
                voice_mode=voice_mode,
                animalese_bank=bank,
                bypass_rate_limit=True,
            )
            print(f"  [{ev['trigger_char']}:{ev['inflection'][:3]}] ({src}) -> {path.name} ({'ok' if ok else 'no player'})")
        time.sleep(step)
    return 0


def _export_all_wavs(out_dir):
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    styles = list_sound_styles()
    for item in styles:
        target = out_path / f"{item['id']}.wav"
        generate_blip_wav(item["id"], variant=0, out_path=target)
    print(f"Exported {len(styles)} WAV files to {out_path}")
    return len(styles)


def _run_gtk_soundboard(engine):
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    styles = list_sound_styles()
    win = Gtk.Window(title="AI Lab — Companion Audio Testbed")
    win.set_default_size(760, 560)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    root.set_border_width(10)

    # Top bar
    top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    backend_lbl = Gtk.Label(
        label=f"Audio backend: {engine.get_player_name()}",
        xalign=0.0,
    )
    burst_check = Gtk.CheckButton(label="Speech Burst (5 blips)")
    burst_check.set_active(True)

    reload_btn = Gtk.Button(label="Reload Packs")
    export_btn = Gtk.Button(label="Export WAVs...")

    room_combo = Gtk.ComboBoxText()
    for item in styles:
        room_combo.append(item["id"], item["id"])
    room_combo.set_active_id("gimp")

    open_sounds_btn = Gtk.Button(label="Open Room sounds/")

    top_bar.pack_start(backend_lbl, False, False, 0)
    top_bar.pack_start(burst_check, False, False, 0)
    top_bar.pack_start(reload_btn, False, False, 0)
    top_bar.pack_start(export_btn, False, False, 0)
    top_bar.pack_end(open_sounds_btn, False, False, 0)
    top_bar.pack_end(room_combo, False, False, 0)
    root.pack_start(top_bar, False, False, 0)

    # Scrollable grouped grid
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_vexpand(True)
    groups_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    groups_box.set_border_width(4)
    scroll.add(groups_box)
    root.pack_start(scroll, True, True, 0)

    status_lbl = Gtk.Label(
        label="Click any style to audition. Drop .wav/.ogg/.mp3/.flac clips into a room's sounds/ folder to override synth.",
        xalign=0.0,
    )
    status_lbl.set_line_wrap(True)
    root.pack_start(status_lbl, False, False, 0)

    active_timers = []
    style_buttons = {}

    def _refresh_button_labels():
        for item in styles:
            btn = style_buttons.get(item["id"])
            if btn is None:
                continue
            custom_files = list_custom_sounds(
                item["id"],
                rooms_dir=engine.rooms_dir,
                assets_sounds_dir=engine.assets_sounds_dir,
            )
            lbl = item["label"]
            if custom_files:
                lbl = f"{lbl} (custom: {len(custom_files)})"
            btn.set_label(lbl)

    def _play_style_clicked(_btn, item):
        style_id = item["id"]
        is_sfx = item["group"] == "Radio & Mood SFX"
        if is_sfx or not burst_check.get_active():
            ok, src, path = engine.play_style(style_id, variant=0, bypass_rate_limit=True)
            status_lbl.set_text(
                f"{style_id} [{src}] -> {path} ({'playing' if ok else 'no audio player'})"
            )
            return

        # 5-blip talking burst cadence
        state = {"step": 0}

        def _fire():
            step = state["step"]
            state["step"] += 1
            ok, src, path = engine.play_style(
                style_id, variant=step % 4, bypass_rate_limit=True
            )
            if step == 0:
                status_lbl.set_text(
                    f"Speech burst: {style_id} [{src}] -> {path} ({'playing' if ok else 'no player'})"
                )
            return state["step"] < 5

        _fire()
        tid = GLib.timeout_add(145, _fire)
        active_timers.append(tid)

    grouped = {}
    group_order = []
    for item in styles:
        g = item["group"]
        if g not in grouped:
            grouped[g] = []
            group_order.append(g)
        grouped[g].append(item)

    for grp in group_order:
        frame = Gtk.Frame(label=f" {grp} ")
        flow = Gtk.FlowBox()
        flow.set_valign(Gtk.Align.START)
        flow.set_max_children_per_line(3)
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_row_spacing(6)
        flow.set_column_spacing(6)
        flow.set_border_width(8)
        for item in grouped[grp]:
            btn = Gtk.Button(label=item["label"])
            btn.set_tooltip_text(f"{item['id']} — {item['description']}")
            btn.connect("clicked", _play_style_clicked, item)
            style_buttons[item["id"]] = btn
            flow.add(btn)
        frame.add(flow)
        groups_box.pack_start(frame, False, False, 0)

    _refresh_button_labels()

    # Sentence Engine Audition Strip (UTAU, GibberLink, Bytebeat, Tracker MOD, Gemini TTS)
    sent_frame = Gtk.Frame(label=" Extra Voice Engines (Sentence Audition) ")
    sent_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    sent_box.set_border_width(8)
    sent_entry = Gtk.Entry()
    sent_entry.set_text("Hey! Testing extra voice engines.")
    sent_mode_combo = Gtk.ComboBoxText()
    for vm in VOICE_MODES:
        sent_mode_combo.append(vm, vm)
    sent_mode_combo.set_active_id("bytebeat")
    sent_play_btn = Gtk.Button(label="Speak")

    def _on_speak_sentence(_b):
        vm = sent_mode_combo.get_active_id() or "auto"
        txt = sent_entry.get_text().strip() or "Hello!"
        try:
            ok, dur_s, path, lbl = engine.play_sentence("gimp", txt, voice_mode=vm)
            status_lbl.set_text(
                f"Engine {vm} [{lbl}] -> {path.name if path else 'none'} ({dur_s:.2f}s, {'playing' if ok else 'no player'})"
            )
        except Exception as exc:
            status_lbl.set_text(f"Engine {vm} error: {exc}")

    sent_play_btn.connect("clicked", _on_speak_sentence)
    sent_box.pack_start(sent_entry, True, True, 0)
    sent_box.pack_start(sent_mode_combo, False, False, 0)
    sent_box.pack_start(sent_play_btn, False, False, 0)
    sent_frame.add(sent_box)
    groups_box.pack_start(sent_frame, False, False, 0)

    def _on_reload(_btn):
        _refresh_button_labels()
        status_lbl.set_text("Reloaded custom room & asset sound pack counts.")

    def _on_export(_btn):
        dlg = Gtk.FileChooserDialog(
            title="Select Folder to Export Sample WAVs",
            transient_for=win,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        dlg.add_buttons(
            Gtk.STOCK_CANCEL,
            Gtk.ResponseType.CANCEL,
            "Export",
            Gtk.ResponseType.OK,
        )
        if dlg.run() == Gtk.ResponseType.OK:
            chosen = dlg.get_filename()
            if chosen:
                cnt = _export_all_wavs(chosen)
                status_lbl.set_text(f"Exported {cnt} sample WAV files to {chosen}")
        dlg.destroy()

    def _on_open_room_sounds(_btn):
        rid = room_combo.get_active_id() or "gimp"
        info = ensure_room(rid)
        sounds_dir = info["sounds_dir"]
        try:
            subprocess.Popen(
                ["xdg-open", str(sounds_dir)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            status_lbl.set_text(f"Opened {sounds_dir}")
        except OSError as exc:
            status_lbl.set_text(f"Room sounds folder: {sounds_dir} (xdg-open failed: {exc})")

    reload_btn.connect("clicked", _on_reload)
    export_btn.connect("clicked", _on_export)
    open_sounds_btn.connect("clicked", _on_open_room_sounds)

    def _on_destroy(*_args):
        for tid in active_timers:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
        Gtk.main_quit()

    win.connect("destroy", _on_destroy)
    win.add(root)
    win.show_all()
    Gtk.main()
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Companion Audio Testbed — audition voice blips, custom packs, and radio SFX."
    )
    parser.add_argument("--list", action="store_true", help="List all supported audio styles and custom pack counts.")
    parser.add_argument("--play", metavar="STYLE", help="Play a specific style ID from CLI.")
    parser.add_argument("--variant", type=int, default=0, help="Synth/custom variant index (0-3).")
    parser.add_argument("--count", type=int, default=1, help="Number of times to play with --play.")
    parser.add_argument("--gap", type=int, default=160, help="Gap in ms between --play repeats.")
    parser.add_argument("--all", action="store_true", help="Play every style once from CLI.")
    parser.add_argument("--sentence", metavar="TEXT", help="Speak TEXT using typewriter gibberish cadence.")
    parser.add_argument(
        "--voice-mode",
        choices=VOICE_MODES,
        default="auto",
        help="Voice synthesis mode for --sentence (default: auto).",
    )
    parser.add_argument("--bank", default="default", help="Animalese letter bank name (default: default).")
    parser.add_argument("--stride", type=int, default=2, help="Trigger blip every Nth letter (default: 2).")
    parser.add_argument("--bytebeat-preset", default="42_melody", help="Bytebeat preset ID (default: 42_melody).")
    parser.add_argument("--bytebeat-formula", default="", help="Custom bytebeat formula using t and c.")
    parser.add_argument("--mod-file", default="", help="Path or filename of a .mod/.xm/.s3m/.it tracker module.")
    parser.add_argument("--tts-voice", default="Kore", help="Gemini TTS voice name (default: Kore).")
    parser.add_argument("--pitch", type=float, default=1.0, help="Voice pitch multiplier 0.5-2.0 (default: 1.0).")
    parser.add_argument("--speed", type=float, default=1.0, help="Voice speed multiplier 0.5-2.0 (default: 1.0).")
    parser.add_argument("--no-handshake", action="store_true", help="Disable GibberLink handshake chirp.")
    parser.add_argument("--ggwave-protocol", type=int, default=1, help="ggwave protocol ID 0-11 (default: 1 Fast).")
    parser.add_argument("--chopped", action="store_true", help="Use chopped per-letter cadence for bytebeat.")
    parser.add_argument("--tracker-mode", choices=("blips", "snippet"), default="blips", help="Tracker playback mode (default: blips).")
    parser.add_argument("--tracker-channels", default="1,2", help="1-based tracker channels for snippet mode (e.g. 1,2 or all).")
    parser.add_argument("--mood", default="idle", help="Mood tag for mood voice overrides (idle/happy/thinking/alert/sleepy).")
    parser.add_argument("--export-dir", metavar="DIR", help="Export variant-0 WAVs for all styles into DIR.")
    parser.add_argument("--no-gui", action="store_true", help="Do not launch GTK3 Soundboard window.")

    args = parser.parse_args(argv)
    engine = SoundEngine(enabled=True)

    did_cli = False
    exit_code = 0

    if args.list:
        _print_list(engine)
        did_cli = True

    if args.export_dir:
        _export_all_wavs(args.export_dir)
        did_cli = True

    if args.sentence:
        exit_code = _play_sentence_cli(
            engine,
            args.play or "gimp",
            args.sentence,
            voice_mode=args.voice_mode,
            bank=args.bank,
            stride=args.stride,
            bytebeat_preset=args.bytebeat_preset,
            bytebeat_formula=args.bytebeat_formula,
            mod_file=args.mod_file,
            tts_voice=args.tts_voice,
            pitch=args.pitch,
            speed=args.speed,
            handshake=not args.no_handshake,
            ggwave_protocol=args.ggwave_protocol,
            chopped=args.chopped,
            tracker_mode=args.tracker_mode,
            tracker_channels=args.tracker_channels,
            mood=args.mood,
        )
        did_cli = True
    elif args.play:
        exit_code = _play_cli(
            engine,
            args.play,
            variant=args.variant,
            count=args.count,
            gap_ms=args.gap,
        )
        did_cli = True

    if args.all:
        exit_code = _play_all_cli(engine)
        did_cli = True

    if did_cli:
        return exit_code

    if args.no_gui:
        _print_list(engine)
        return 0

    return _run_gtk_soundboard(engine)


if __name__ == "__main__":
    raise SystemExit(main())
