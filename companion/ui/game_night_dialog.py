"""Cozy GTK3 Game Night Table dialog: Corridor UNO & Poker Night (mini Texas Hold'em)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional

from companion.commissions import claim_daily_game_night_xp
from companion.corridor import record_game_night_outcome
from companion.game_night import (
    UNO_COLORS,
    CorridorPokerGame,
    CorridorUnoGame,
    format_uno_card,
    generate_llm_table_banter,
    get_table_persona,
)
from companion.profiles import get_profile, list_profile_ids

_TABLE_CSS = b"""
.gn-felt {
    background-color: #1c4d3a;
    border-radius: 14px;
    border: 3px solid #5e3d24;
    padding: 12px;
}
.gn-seat {
    background-color: rgba(18, 26, 22, 0.88);
    color: #f4f7f5;
    border-radius: 10px;
    border: 1px solid rgba(255, 255, 255, 0.18);
    padding: 8px;
}
.gn-seat label {
    color: #f4f7f5;
}
.gn-active-seat {
    border: 2px solid #ffd166;
    background-color: rgba(34, 58, 44, 0.94);
}
.gn-card-red {
    background-color: #fffaf5;
    color: #c92a2a;
    font-weight: bold;
    border: 1px solid #8c6d62;
    border-radius: 6px;
    padding: 6px 10px;
}
.gn-card-black {
    background-color: #fffaf5;
    color: #1b2230;
    font-weight: bold;
    border: 1px solid #5a6370;
    border-radius: 6px;
    padding: 6px 10px;
}
.gn-card-back {
    background-color: #2b3a67;
    color: #e8edf8;
    font-weight: bold;
    border: 1px solid #9db4e0;
    border-radius: 6px;
    padding: 6px 10px;
}
.gn-card-back-sm {
    padding: 1px 6px;
    border-radius: 4px;
}
.gn-card-sm {
    padding: 1px 6px;
    border-radius: 4px;
}
.gn-uno-red { background-color: #d94848; color: #ffffff; font-weight: bold; border-radius: 6px; }
.gn-uno-yellow { background-color: #e6b800; color: #1b1d24; font-weight: bold; border-radius: 6px; }
.gn-uno-green { background-color: #2f9e44; color: #ffffff; font-weight: bold; border-radius: 6px; }
.gn-uno-blue { background-color: #228be6; color: #ffffff; font-weight: bold; border-radius: 6px; }
.gn-uno-wild { background-color: #343a40; color: #ffe066; font-weight: bold; border-radius: 6px; }
"""


def _default_opponents(active_app: str, avail: List[str]) -> List[str]:
    preferred = [active_app, "steam", "cachyos", "firefox", "gimp", "obsidian", "pepako_puppet"]
    out: List[str] = []
    for pid in preferred + avail:
        if pid in avail and pid not in out:
            out.append(pid)
        if len(out) >= 3:
            break
    while len(out) < 3 and avail:
        out.append(avail[len(out) % len(avail)])
    return out[:3]


_REPO_ROOT = Path(__file__).resolve().parents[2]
_CC0_AUDIO_DIR = _REPO_ROOT / "assets" / "decor" / "cc0" / "audio"
_LAST_SFX_TS = 0.0


def _card_css_class(card_txt: str) -> str:
    if card_txt in ("??", "🂠", "?"):
        return "gn-card-back"
    return "gn-card-red" if ("♥" in card_txt or "♦" in card_txt) else "gn-card-black"


def _play_table_sfx(kind: str, state: dict) -> None:
    """Non-blocking, debounced CC0 card SFX playback via mpv (silent no-op if absent)."""
    global _LAST_SFX_TS
    if not state.get("sound_enabled", True):
        return
    now = time.monotonic()
    if now - _LAST_SFX_TS < 0.18:
        return
    mpv_bin = shutil.which("mpv")
    if not mpv_bin or not _CC0_AUDIO_DIR.is_dir():
        return
    files = sorted(p for p in _CC0_AUDIO_DIR.iterdir() if p.is_file() and p.suffix.lower() in (".mp3", ".wav", ".ogg", ".flac"))
    if not files:
        return
    target = None
    if kind == "shuffle":
        target = next((p for p in files if "shuff" in p.name.lower() or "256508" in p.name), files[0])
    else:
        target = next((p for p in files if "card" in p.name.lower() or "place" in p.name.lower() or "108395" in p.name), files[0])
    if target is None:
        return
    _LAST_SFX_TS = now
    try:
        subprocess.Popen(
            [mpv_bin, "--no-video", "--really-quiet", "--volume=45", "--end=1.1", str(target)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        pass


def open_game_night_dialog(ctx: dict) -> None:
    """Open the interactive Corridor Game Night Table (UNO & Poker Night)."""
    Gtk = ctx["Gtk"]
    GLib = ctx["GLib"]
    GdkPixbuf = ctx["GdkPixbuf"]
    cfg = ctx["cfg"]
    state = ctx["state"]
    chat_win = ctx["chat_win"]
    room_stage = ctx.get("room_stage")

    # Apply CSS once safely
    try:
        from gi.repository import Gdk

        screen = Gdk.Screen.get_default()
        if screen is not None:
            provider = Gtk.CssProvider()
            provider.load_from_data(_TABLE_CSS)
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 3
            )
    except Exception:
        pass

    avail_ids = list_profile_ids(base_only=bool(state.get("base_only")))
    defaults = _default_opponents(state.get("app_id") or "pepako_puppet", avail_ids)

    dlg = Gtk.Dialog(
        title="Corridor Game Night — UNO & Poker Night",
        transient_for=chat_win,
        flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
    )
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.set_default_size(940, 640)
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)

    area = dlg.get_content_area()
    area.set_spacing(8)
    area.set_border_width(10)

    # Top controls
    top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    game_combo = Gtk.ComboBoxText()
    game_combo.append("uno", "Corridor UNO")
    game_combo.append("poker", "Poker Night (Hold'em)")
    game_combo.set_active_id("uno")
    game_combo.set_size_request(155, -1)
    top_row.pack_start(Gtk.Label(label="Game:"), False, False, 0)
    top_row.pack_start(game_combo, False, False, 0)

    seat_combos: List[Any] = []
    for s_idx in range(3):
        cb = Gtk.ComboBoxText()
        cb.set_size_request(115, -1)
        for pid in avail_ids:
            cb.append(pid, get_profile(pid)["mascot_name"])
        if s_idx < len(defaults):
            cb.set_active_id(defaults[s_idx])
        top_row.pack_start(cb, True, True, 0)
        seat_combos.append(cb)

    deal_btn = Gtk.Button(label="New Game / Deal")
    deal_btn.get_style_context().add_class("suggested-action")
    llm_banter_cb = Gtk.CheckButton(label="LLM Banter")
    llm_banter_cb.set_tooltip_text("Off by default (0 API tokens). When on, calls your general model for occasional dramatic quips.")
    top_row.pack_start(deal_btn, False, False, 0)
    top_row.pack_start(llm_banter_cb, False, False, 0)
    area.pack_start(top_row, False, False, 0)

    # Felt Table Surface
    felt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    felt.get_style_context().add_class("gn-felt")
    area.pack_start(felt, True, True, 0)

    seats_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, homogeneous=True)
    felt.pack_start(seats_box, False, False, 0)

    center_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    center_box.set_halign(Gtk.Align.CENTER)
    felt.pack_start(center_box, True, True, 0)

    human_status_lbl = Gtk.Label(xalign=0.5)
    felt.pack_start(human_status_lbl, False, False, 0)

    hand_scroll = Gtk.ScrolledWindow()
    hand_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
    hand_scroll.set_min_content_height(64)
    hand_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    hand_box.set_halign(Gtk.Align.CENTER)
    hand_scroll.add(hand_box)
    felt.pack_start(hand_scroll, False, False, 0)

    wild_picker_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    wild_picker_box.set_halign(Gtk.Align.CENTER)
    felt.pack_start(wild_picker_box, False, False, 0)

    action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    action_row.set_halign(Gtk.Align.CENTER)
    felt.pack_start(action_row, False, False, 0)

    # Log pane
    log_view = Gtk.TextView()
    log_view.set_editable(False)
    log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    log_scroll = Gtk.ScrolledWindow()
    log_scroll.set_min_content_height(92)
    log_scroll.add(log_view)
    log_frame = Gtk.Frame(label="Table Banter & Action Log")
    log_frame.add(log_scroll)
    area.pack_start(log_frame, False, False, 0)

    rt: Dict[str, Any] = {
        "game": None,
        "mode": "uno",
        "timer_id": 0,
        "alive": True,
        "pending_wild_idx": None,
        "awarded_round": False,
        "last_xp_note": "",
        "banter_overrides": {},
        "llm_busy": False,
    }

    def _clear(box):
        for ch in list(box.get_children()):
            box.remove(ch)

    def _stop_timer():
        if rt["timer_id"]:
            try:
                GLib.source_remove(rt["timer_id"])
            except Exception:
                pass
            rt["timer_id"] = 0

    def _maybe_llm_banter(app_id: str, seat_idx: int, summary: str):
        if not llm_banter_cb.get_active() or rt["llm_busy"]:
            return
        rt["llm_busy"] = True

        def _worker():
            line = generate_llm_table_banter(app_id, summary, config=cfg)

            def _apply():
                rt["llm_busy"] = False
                if rt["alive"] and line:
                    rt["banter_overrides"][seat_idx] = line
                    _render()
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_worker, daemon=True).start()

    def _award_bond_once(winner_label: str = "", winner_app_id: str = "") -> str:
        if rt["awarded_round"]:
            return str(rt.get("last_xp_note") or "")
        rt["awarded_round"] = True
        try:
            record_game_night_outcome(
                rt["mode"],
                _selected_opps(),
                winner_label or "Table",
                winner_app_id=winner_app_id,
            )
        except Exception:
            pass
        note = "Daily XP already claimed — pure fun!"
        try:
            daily = claim_daily_game_night_xp(xp=4)
            if daily.get("awarded"):
                note = f"+{daily['xp']} Daily Bond XP"
                if room_stage is not None:
                    prog = room_stage.award_bond_xp(int(daily["xp"]), reason="game_night", enforce_exam_cap=True)
                    if prog.get("capped"):
                        note += " · Exam Ready!"
                    if callable(ctx.get("save_voice_decor")):
                        ctx["save_voice_decor"]()
        except Exception:
            pass
        rt["last_xp_note"] = note
        return note

    def _make_avatar(app_id: str) -> Optional[Any]:
        try:
            cdir = get_profile(app_id).get("character_dir")
            if cdir:
                idle_p = Path(cdir) / "idle.png"
                if idle_p.is_file():
                    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(idle_p), 44, 44, True)
                    return Gtk.Image.new_from_pixbuf(pb)
        except Exception:
            pass
        return None

    def _render():
        game = rt["game"]
        if game is None:
            return
        snap = game.snapshot()
        _clear(seats_box)
        _clear(center_box)
        _clear(hand_box)
        _clear(wild_picker_box)
        _clear(action_row)

        # Opponents (seats 1..3)
        for s in snap["seats"][1:]:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            card.get_style_context().add_class("gn-seat")
            if snap["current_seat"] == s["seat"] and snap.get("winner_seat") is None and snap.get("stage") != "showdown":
                card.get_style_context().add_class("gn-active-seat")
            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            av = _make_avatar(s["app_id"])
            if av is not None:
                hdr.pack_start(av, False, False, 0)
            name_txt = f"<b>{GLib.markup_escape_text(s['name'])}</b>"
            if s.get("is_dealer"):
                name_txt += " <span color='#ffd166'>[D]</span>"
            nlbl = Gtk.Label(xalign=0.0)
            nlbl.set_markup(
                f"{name_txt}\n<span color='#b8cfc2'><small>{GLib.markup_escape_text(s.get('style_label', ''))}</small></span>"
            )
            hdr.pack_start(nlbl, True, True, 0)
            card.pack_start(hdr, False, False, 0)

            if snap["game"] == "uno":
                stat_lbl = Gtk.Label(label=f"{s['card_count']} card(s)", xalign=0.0)
                card.pack_start(stat_lbl, False, False, 0)
            else:
                stat_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
                chip_txt = f"{s['chips']} chips"
                if s.get("bet_round", 0) > 0:
                    chip_txt += f" · <span color='#ffd166'>Bet {int(s['bet_round'])}</span>"
                if s.get("folded"):
                    chip_txt += " · <span color='#f59f9f'>FOLDED</span>"
                cl_info = Gtk.Label(xalign=0.0)
                cl_info.set_markup(chip_txt)
                stat_row.pack_start(cl_info, False, False, 0)
                if not s.get("folded"):
                    for sc_txt in s.get("hole_cards") or []:
                        is_hidden = sc_txt in ("??", "🂠", "?")
                        bdg = Gtk.Label(label="?" if is_hidden else sc_txt)
                        bdg.get_style_context().add_class(_card_css_class(sc_txt))
                        bdg.get_style_context().add_class("gn-card-back-sm" if is_hidden else "gn-card-sm")
                        stat_row.pack_start(bdg, False, False, 0)
                card.pack_start(stat_row, False, False, 0)
                if s.get("hand_label"):
                    hlbl = Gtk.Label(xalign=0.0)
                    hlbl.set_markup(f"<span color='#ffe066'><small>{GLib.markup_escape_text(s['hand_label'])}</small></span>")
                    hlbl.set_line_wrap(True)
                    card.pack_start(hlbl, False, False, 0)

            quip = rt["banter_overrides"].get(s["seat"]) or s.get("banter") or ""
            if quip:
                qlbl = Gtk.Label(xalign=0.0)
                qlbl.set_markup(f"<span color='#d8e6de'><small><i>“{GLib.markup_escape_text(quip[:90])}”</i></small></span>")
                qlbl.set_line_wrap(True)
                card.pack_start(qlbl, False, False, 0)
            seats_box.pack_start(card, True, True, 0)

        # Center Felt & Human Hand
        human_seat = snap["seats"][0]
        if snap["game"] == "uno":
            top = snap["top_card"]
            top_btn = Gtk.Button(label=f"  {format_uno_card(top)}  ")
            top_btn.set_sensitive(False)
            top_btn.get_style_context().add_class(f"gn-uno-{top['color'] if top['color'] in UNO_COLORS else 'wild'}")
            arrow = "↻ Clockwise" if snap["direction"] == 1 else "↺ Counter"
            info_lbl = Gtk.Label()
            info_lbl.set_markup(
                f"<span color='#ffffff'><b>Active Color: {snap['active_color'].upper()}</b>  ·  {arrow}  ·  Deck: {snap['deck_count']}</span>"
            )
            center_box.pack_start(info_lbl, False, False, 0)
            center_box.pack_start(top_btn, False, False, 0)

            if snap["winner_seat"] is not None:
                win_seat_obj = snap["seats"][snap["winner_seat"]]
                wname = win_seat_obj["name"]
                wapp = "" if snap["winner_seat"] == 0 else str(win_seat_obj.get("app_id") or "")
                xp_note = _award_bond_once(winner_label=wname, winner_app_id=wapp)
                wlbl = Gtk.Label()
                wlbl.set_markup(
                    f"<span color='#ffe066'><b>{GLib.markup_escape_text(wname)} wins UNO! ({GLib.markup_escape_text(xp_note)})</b></span>"
                )
                center_box.pack_start(wlbl, False, False, 0)

            my_turn = snap["current_seat"] == 0 and snap["winner_seat"] is None
            human_status_lbl.set_markup(
                "<span color='#ffe066'><b>Your turn! Pick a highlighted card or Draw.</b></span>"
                if my_turn
                else f"<span color='#e9ecef'>Waiting for {GLib.markup_escape_text(snap['seats'][snap['current_seat']]['name'])}...</span>"
            )

            for card_doc in snap["human_hand"]:
                lbl = format_uno_card(card_doc)
                btn = Gtk.Button(label=lbl)
                btn.get_style_context().add_class(f"gn-uno-{card_doc['color'] if card_doc['color'] in UNO_COLORS else 'wild'}")
                btn.set_sensitive(bool(my_turn and card_doc["legal"]))

                def _on_play(_b, cidx=card_doc["index"], col=card_doc["color"]):
                    if col == "wild":
                        rt["pending_wild_idx"] = cidx
                        _render()
                        return
                    rt["pending_wild_idx"] = None
                    res = game.play_card(0, cidx)
                    if res.get("ok"):
                        _play_table_sfx("deal", state)
                        _render()
                        _schedule_ai()

                btn.connect("clicked", _on_play)
                hand_box.pack_start(btn, False, False, 0)

            if rt["pending_wild_idx"] is not None and my_turn:
                wild_picker_box.pack_start(Gtk.Label(label="Pick Wild color:"), False, False, 0)
                for wc in UNO_COLORS:
                    wb = Gtk.Button(label=wc.upper())
                    wb.get_style_context().add_class(f"gn-uno-{wc}")

                    def _on_wc(_b, picked=wc):
                        widx = rt["pending_wild_idx"]
                        rt["pending_wild_idx"] = None
                        if widx is not None:
                            res = game.play_card(0, widx, chosen_color=picked)
                            if res.get("ok"):
                                _render()
                                _schedule_ai()

                    wb.connect("clicked", _on_wc)
                    wild_picker_box.pack_start(wb, False, False, 0)

            draw_btn = Gtk.Button(label="Draw 1 Card")
            draw_btn.set_sensitive(my_turn)
            draw_btn.connect("clicked", lambda _b: (rt.__setitem__("pending_wild_idx", None), game.draw_card(0), _render(), _schedule_ai()))
            action_row.pack_start(draw_btn, False, False, 0)
        else:
            # Poker Night (Hold'em)
            pot_lbl = Gtk.Label()
            pot_lbl.set_markup(
                f"<span color='#ffffff'><b>Hand #{snap['hand_number']} · {snap['stage'].upper()} · Pot: {snap['pot']} chips</b></span>"
            )
            center_box.pack_start(pot_lbl, False, False, 0)
            comm_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            comm_row.set_halign(Gtk.Align.CENTER)
            for c_txt in snap["community"] or ["??", "??", "??"]:
                is_hidden = c_txt in ("??", "🂠", "?")
                cl = Gtk.Label(label=" ? " if is_hidden else f" {c_txt} ")
                cl.get_style_context().add_class(_card_css_class(c_txt))
                comm_row.pack_start(cl, False, False, 0)
            center_box.pack_start(comm_row, False, False, 0)

            if snap["last_result"]:
                xp_note = _award_bond_once(winner_label=str(snap["last_result"])[:64])
                rlbl = Gtk.Label()
                rlbl.set_markup(
                    f"<span color='#ffe066'><b>{GLib.markup_escape_text(snap['last_result'])} ({GLib.markup_escape_text(xp_note)})</b></span>"
                )
                rlbl.set_line_wrap(True)
                center_box.pack_start(rlbl, False, False, 0)

            my_hand_lbl = human_seat.get("hand_label") or ""
            human_status_lbl.set_markup(
                f"<span color='#ffe066'><b>You: {human_seat['chips']} chips</b></span>  "
                f"<span color='#e9ecef'>{GLib.markup_escape_text(my_hand_lbl)}</span>"
            )
            for hc in human_seat.get("hole_cards") or []:
                hl = Gtk.Label(label=f"  {hc}  ")
                hl.get_style_context().add_class(_card_css_class(hc))
                hand_box.pack_start(hl, False, False, 0)

            leg = snap["human_legal"]
            if snap["stage"] == "showdown":
                next_btn = Gtk.Button(label="Deal Next Hand")
                next_btn.get_style_context().add_class("suggested-action")
                next_btn.connect("clicked", lambda _b: _next_poker_hand())
                action_row.pack_start(next_btn, False, False, 0)
            else:
                def _do_act(act_name: str, r_by: int = 20):
                    res = game.act(0, act_name, raise_by=r_by)
                    if res.get("ok"):
                        _play_table_sfx("deal", state)
                        _render()
                        _schedule_ai()

                b_fold = Gtk.Button(label="Fold")
                b_fold.set_sensitive(bool(leg["can_fold"]))
                b_fold.connect("clicked", lambda _b: _do_act("fold"))
                call_txt = "Check" if leg["can_check"] else f"Call {leg['call_amount']}"
                b_call = Gtk.Button(label=call_txt)
                b_call.set_sensitive(bool(leg["can_check"] or leg["call_amount"] > 0))
                b_call.connect("clicked", lambda _b: _do_act("check" if leg["can_check"] else "call"))
                b_r20 = Gtk.Button(label="Raise +20")
                b_r20.set_sensitive(bool(leg["can_raise"]))
                b_r20.connect("clicked", lambda _b: _do_act("raise", 20))
                b_r50 = Gtk.Button(label="Raise +50")
                b_r50.set_sensitive(bool(leg["can_raise"] and leg["max_raise_by"] >= 50))
                b_r50.connect("clicked", lambda _b: _do_act("raise", 50))
                all_in_amt = int(leg.get("all_in_amount") or 0)
                b_allin = Gtk.Button(label=f"All-In ({all_in_amt})" if leg.get("can_all_in") else "All-In")
                b_allin.set_sensitive(bool(leg.get("can_all_in")))
                b_allin.connect("clicked", lambda _b: _do_act("all_in"))
                for ab in (b_fold, b_call, b_r20, b_r50, b_allin):
                    action_row.pack_start(ab, False, False, 0)

        log_view.get_buffer().set_text("\n".join(snap.get("log") or []))
        felt.show_all()

    def _schedule_ai():
        _stop_timer()
        game = rt["game"]
        if not rt["alive"] or game is None:
            return
        snap = game.snapshot()
        if snap.get("winner_seat") is not None or snap.get("stage") == "showdown":
            return
        if snap["current_seat"] == 0:
            return

        def _tick():
            rt["timer_id"] = 0
            if not rt["alive"] or rt["game"] is None:
                return False
            res = rt["game"].step_companion_turn()
            if res.get("ok"):
                _play_table_sfx("deal", state)
                if res.get("dramatic"):
                    cur_snap = rt["game"].snapshot()
                    s_idx = int(res.get("seat", 1) if "seat" in res else 1)
                    if 1 <= s_idx < len(cur_snap["seats"]):
                        _maybe_llm_banter(cur_snap["seats"][s_idx]["app_id"], s_idx, res.get("message", ""))
                _render()
                _schedule_ai()
            return False

        rt["timer_id"] = GLib.timeout_add(650, _tick)

    def _selected_opps() -> List[str]:
        picks = [cb.get_active_id() for cb in seat_combos if cb.get_active_id()]
        return picks[:3] or defaults[:1]

    def _start_new_game(*_w):
        _stop_timer()
        rt["pending_wild_idx"] = None
        rt["awarded_round"] = False
        rt["banter_overrides"] = {}
        mode = game_combo.get_active_id() or "uno"
        rt["mode"] = mode
        opps = _selected_opps()
        if mode == "poker":
            rt["game"] = CorridorPokerGame(opps, human_name="You")
        else:
            rt["game"] = CorridorUnoGame(opps, human_name="You")
        _play_table_sfx("shuffle", state)
        _render()
        _schedule_ai()

    def _next_poker_hand():
        _stop_timer()
        rt["awarded_round"] = False
        rt["banter_overrides"] = {}
        if isinstance(rt["game"], CorridorPokerGame):
            rt["game"].start_hand()
            _play_table_sfx("shuffle", state)
            _render()
            _schedule_ai()

    deal_btn.connect("clicked", _start_new_game)
    game_combo.connect("changed", _start_new_game)

    def _on_destroy(_w):
        rt["alive"] = False
        _stop_timer()

    dlg.connect("destroy", _on_destroy)
    dlg.connect("response", lambda d, _r: d.destroy())
    _start_new_game()
    dlg.show_all()
