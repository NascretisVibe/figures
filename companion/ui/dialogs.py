"""Extracted GTK3 hub & customization dialogs (Kami Hub, Room Hub, Decor, FX/Motion)."""

from __future__ import annotations

import subprocess
import threading

from ai_lab.pngtuber import MOTION_STYLES, SPRITE_FX_CATALOG, STAGE_FRAMES
from companion.audio import COMPANION_RADIO_STATIONS
from companion.cc0_credits import (
    DEFAULT_ASSETS_DIR as _CC0_ASSETS_DIR,
    format_cc0_credits_text,
    import_cc0_image_to_room,
    load_cc0_sources,
)
from companion.commissions import (
    active_xp_cap_for,
    complete_commission,
    is_theme_creator_unlocked,
    list_commissions,
    list_exams_for_app,
    load_player_sanctuary,
    pass_exam,
    reset_commission,
    save_player_sanctuary,
    set_sandbox_unlock_all,
    toggle_sanctuary_gift,
)
from companion.theming import (
    THEME_PRESETS,
    delete_custom_theme,
    is_custom_theme,
    list_themes,
    resolve_theme,
    sanitize_theme_id,
    save_custom_theme,
)
from companion.corridor import (
    append_corridor_chronicle,
    load_companion_relationships,
    load_corridor_chronicle,
    record_companion_relationship_event,
    run_architect_family_moment,
)
from companion.decor import (
    CHARM_CATALOG,
    FURNITURE_CATALOG,
    FURNITURE_STYLE_CATALOG,
    MINI_AGENT_CATALOG,
    WALLPAPER_CATALOG,
    list_custom_furniture,
)
from companion.modes import delete_room_mode, list_effective_modes, load_room_modes, save_room_mode
from companion.room_life import generate_companion_doodle_svg, list_room_doodles, load_room_life
from companion.furniture_orders import (
    ORDER_STYLE_PRESETS,
    cancel_furniture_order,
    list_furniture_orders,
    place_furniture_order,
    try_express_gemini_delivery,
)
from companion.engine_settings import resolve_engine_params
from companion.orchestrator import (
    apply_approved_request,
    audit_all_rooms_memory,
    cleanup_room_memory_local,
    list_companion_requests,
    orchestrate_room_memory_cleanup,
    resolve_companion_request,
    triage_requests_with_kami,
)
from companion.profiles import get_profile
from companion.room_stage import FURNITURE_WEIGHT_PRESETS, get_unlocked_room_items, pick_visit_candidate
from companion.rooms import (
    export_room_bundle,
    import_room_bundle,
    list_rooms,
    load_room_decor,
    load_room_goal,
    save_room_decor,
    save_room_goal,
    summarize_room,
)
from .schema_widgets import build_schema_grid


def open_kami_hub_dialog(ctx: dict) -> None:
    Gtk = ctx["Gtk"]
    GLib = ctx["GLib"]
    chat_win = ctx["chat_win"]
    state = ctx["state"]
    status_lbl = ctx["status_lbl"]

    dlg = Gtk.Dialog(
        title="Kami Orchestrator — Inbox & Memory Audit",
        transient_for=chat_win,
        flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
    )
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.set_default_size(680, 470)
    dlg.add_button("Theme Studio...", 5)
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)
    box = dlg.get_content_area()
    box.set_spacing(8)
    box.set_border_width(10)

    nb = Gtk.Notebook()

    tab_req = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    tab_req.set_border_width(8)
    triage_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    theme_studio_btn = Gtk.Button(label="Theme Studio...")
    theme_studio_btn.connect("clicked", lambda _b: ctx["open_theme_creator"]() if callable(ctx.get("open_theme_creator")) else None)
    triage_btn = Gtk.Button(label="Ask Kami to Triage")
    triage_bar.pack_end(triage_btn, False, False, 0)
    triage_bar.pack_end(theme_studio_btn, False, False, 0)
    triage_bar.pack_start(Gtk.Label(label="Pending & resolved requests from companions:", xalign=0.0), True, True, 0)
    tab_req.pack_start(triage_bar, False, False, 0)

    req_scroll = Gtk.ScrolledWindow()
    req_scroll.set_vexpand(True)
    req_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    req_scroll.add(req_list_box)
    tab_req.pack_start(req_scroll, True, True, 0)

    triage_view = Gtk.TextView()
    triage_view.set_editable(False)
    triage_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    triage_scroll = Gtk.ScrolledWindow()
    triage_scroll.set_min_content_height(90)
    triage_scroll.add(triage_view)
    tab_req.pack_start(triage_scroll, False, False, 0)

    def _rebuild_req_rows():
        for ch in list(req_list_box.get_children()):
            req_list_box.remove(ch)
        reqs = list_companion_requests()
        if not reqs:
            req_list_box.pack_start(Gtk.Label(label="(no companion requests in inbox yet)", xalign=0.0), False, False, 0)
        for rec in reversed(reqs[-40:]):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(
                label=f"[{rec['status']}] ({rec['kind']}) {rec['from_app_id']}: {rec['title']}",
                xalign=0.0,
            )
            lbl.set_ellipsize(2)
            row.pack_start(lbl, True, True, 0)
            if rec.get("status") == "pending":
                app_b = Gtk.Button(label="Approve / Apply")
                dis_b = Gtk.Button(label="Dismiss")

                def _on_app(_b, rid=rec["id"]):
                    res = apply_approved_request(rid, cfg=ctx["sync_cfg_from_ui"]())
                    status_lbl.set_text(res.get("message") or "Applied.")
                    _rebuild_req_rows()

                def _on_dis(_b, rid=rec["id"]):
                    resolve_companion_request(rid, status="dismissed", note="Dismissed by user.")
                    _rebuild_req_rows()

                app_b.connect("clicked", _on_app)
                dis_b.connect("clicked", _on_dis)
                row.pack_end(dis_b, False, False, 0)
                row.pack_end(app_b, False, False, 0)
            req_list_box.pack_start(row, False, False, 0)
        req_list_box.show_all()

    def _on_triage(_b):
        triage_view.get_buffer().set_text("Kami is reviewing rooms & inbox...")
        cur_cfg = dict(ctx["sync_cfg_from_ui"]())

        def _worker():
            out = triage_requests_with_kami(cur_cfg)
            GLib.idle_add(lambda: (triage_view.get_buffer().set_text(out), False)[1])

        threading.Thread(target=_worker, daemon=True).start()

    triage_btn.connect("clicked", _on_triage)
    nb.append_page(tab_req, Gtk.Label(label="Requests Inbox"))

    tab_mem = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    tab_mem.set_border_width(8)
    mem_scroll = Gtk.ScrolledWindow()
    mem_scroll.set_vexpand(True)
    mem_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    mem_scroll.add(mem_list_box)
    tab_mem.pack_start(mem_scroll, True, True, 0)

    def _rebuild_mem_rows():
        for ch in list(mem_list_box.get_children()):
            mem_list_box.remove(ch)
        audits = audit_all_rooms_memory()
        if not audits:
            mem_list_box.pack_start(Gtk.Label(label="(no rooms yet)", xalign=0.0), False, False, 0)
        for a in audits:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            flag = " [BLOATED]" if a["needs_cleanup"] else ""
            lbl = Gtk.Label(
                label=(
                    f"{a['app_id']}{flag} — {a['bullet_count']} bullets, "
                    f"{a['duplicate_count']} dupes, {a['memory_bytes']} B, hist:{a['history_count']}"
                ),
                xalign=0.0,
            )
            lbl.set_ellipsize(2)
            row.pack_start(lbl, True, True, 0)
            q_btn = Gtk.Button(label="Quick Clean")
            k_btn = Gtk.Button(label="Kami Clean")
            c_btn = Gtk.Button(label="Compact Chat")

            def _on_c(_b, aid=a["app_id"]):
                ctx["run_compact_chat"](aid, on_done=lambda: _rebuild_mem_rows())

            def _on_q(_b, aid=a["app_id"]):
                res = cleanup_room_memory_local(aid)
                status_lbl.set_text(
                    f"Quick-cleaned {aid}: {res['before_bullets']} -> {res['after_bullets']} bullets (.bak saved)."
                )
                if aid == state["app_id"]:
                    ctx["load_app_room_memory"](aid)
                _rebuild_mem_rows()

            def _on_k(_b, aid=a["app_id"]):
                cur_cfg = dict(ctx["sync_cfg_from_ui"]())
                status_lbl.set_text(f"Kami is distilling {aid} memory...")

                def _w():
                    res = orchestrate_room_memory_cleanup(aid, cur_cfg)

                    def _done():
                        status_lbl.set_text(
                            f"Kami cleaned {aid}: {res['before_bullets']} -> {res['after_bullets']} ({res['mode']})."
                        )
                        if aid == state["app_id"]:
                            ctx["load_app_room_memory"](aid)
                        _rebuild_mem_rows()
                        return False

                    GLib.idle_add(_done)

                threading.Thread(target=_w, daemon=True).start()

            c_btn.connect("clicked", _on_c)
            q_btn.connect("clicked", _on_q)
            k_btn.connect("clicked", _on_k)
            row.pack_end(k_btn, False, False, 0)
            row.pack_end(q_btn, False, False, 0)
            row.pack_end(c_btn, False, False, 0)
            mem_list_box.pack_start(row, False, False, 0)
        mem_list_box.show_all()

    nb.append_page(tab_mem, Gtk.Label(label="Memory Audit & Cleanup"))
    box.pack_start(nb, True, True, 0)
    _rebuild_req_rows()
    _rebuild_mem_rows()
    dlg.show_all()
    dlg.run()
    dlg.destroy()


def open_room_hub_dialog(ctx: dict) -> None:
    Gtk = ctx["Gtk"]
    chat_win = ctx["chat_win"]
    state = ctx["state"]
    autonomy = ctx["autonomy"]
    status_lbl = ctx["status_lbl"]
    cur_app = state["app_id"]

    dlg = Gtk.Dialog(
        title="Room Hub & Bundle Manager",
        transient_for=chat_win,
        flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
    )
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.set_default_size(620, 440)
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)
    box = dlg.get_content_area()
    box.set_spacing(8)
    box.set_border_width(10)

    top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    top_row.pack_start(Gtk.Label(label=f"Active room: {cur_app}", xalign=0.0), True, True, 0)
    import_btn = Gtk.Button(label="Import Room .zip...")
    top_row.pack_end(import_btn, False, False, 0)
    box.pack_start(top_row, False, False, 0)

    goal_frame = Gtk.Frame(label="Current Goal (3-line project continuity note)")
    goal_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    goal_box.set_border_width(6)
    goal_tv = Gtk.TextView()
    goal_tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    goal_tv.set_size_request(-1, 56)
    goal_buf = goal_tv.get_buffer()
    goal_buf.set_text(load_room_goal(cur_app))
    goal_sc = Gtk.ScrolledWindow()
    goal_sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    goal_sc.add(goal_tv)
    goal_save_btn = Gtk.Button(label="Save Goal")

    def _on_save_goal(_b):
        s_i, e_i = goal_buf.get_bounds()
        save_room_goal(cur_app, goal_buf.get_text(s_i, e_i, True))
        goal_buf.set_text(load_room_goal(cur_app))
        status_lbl.set_text(f"Saved current_goal.txt for {cur_app}.")

    goal_save_btn.connect("clicked", _on_save_goal)
    goal_box.pack_start(goal_sc, True, True, 0)
    goal_box.pack_end(goal_save_btn, False, False, 0)
    goal_frame.add(goal_box)
    box.pack_start(goal_frame, False, False, 0)

    cur_decor = load_room_decor(cur_app)
    intrusive_cb = Gtk.CheckButton(
        label="Allow Intrusive Interactions for active room (walkouts, roam zoomies, loud soundboard)"
    )
    intrusive_cb.set_active(bool(cur_decor.get("allow_intrusive_interactions", False)))

    def _on_intrusive_toggled(cb):
        d = load_room_decor(state["app_id"])
        d["allow_intrusive_interactions"] = bool(cb.get_active())
        save_room_decor(state["app_id"], d)
        status_lbl.set_text(
            f"Intrusive interactions {'enabled' if cb.get_active() else 'disabled'} for {state['app_id']}."
        )

    intrusive_cb.connect("toggled", _on_intrusive_toggled)
    box.pack_start(intrusive_cb, False, False, 0)

    inter_items = autonomy.list_interactions(cur_app)
    calm_ids = [it["id"] for it in inter_items if not it.get("intrusive")]
    intr_ids = [it["id"] for it in inter_items if it.get("intrusive")]
    inter_lbl = Gtk.Label(
        label=(
            f"Auto interactions (non-intrusive): {', '.join(calm_ids) or 'none'}\n"
            f"Gated interactions (opt-in intrusive): {', '.join(intr_ids) or 'none'}"
        ),
        xalign=0.0,
    )
    inter_lbl.set_line_wrap(True)
    box.pack_start(inter_lbl, False, False, 0)

    scroll = Gtk.ScrolledWindow()
    scroll.set_vexpand(True)
    list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

    def _rebuild_room_rows():
        for ch in list(list_box.get_children()):
            list_box.remove(ch)
        entries = list_rooms()
        if not entries:
            list_box.pack_start(Gtk.Label(label="(no rooms yet)", xalign=0.0), False, False, 0)
        for ent in entries:
            rid = ent["app_id"]
            s = summarize_room(rid)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            meta = (
                f"{rid} — assets:{s['assets']} sounds:{s['sounds']} notes:{s['notes']} "
                f"engines:{s['engines']} custom_inter:{s['custom_interactions']} hist:{s['history']}"
            )
            if s["has_rig"]:
                meta += " [rig]"
            if s["has_mini_app"]:
                meta += " [mini-app]"
            lbl = Gtk.Label(label=meta, xalign=0.0)
            lbl.set_ellipsize(2)
            row.pack_start(lbl, True, True, 0)
            open_b = Gtk.Button(label="Open")
            exp_b = Gtk.Button(label="Export .zip")

            def _open_this(_b, target_dir=s["room_dir"]):
                try:
                    subprocess.Popen(["xdg-open", str(target_dir)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except OSError as exc:
                    status_lbl.set_text(f"Open room failed: {exc}")

            def _export_this(_b, target_id=rid):
                fc = Gtk.FileChooserDialog(
                    title=f"Export Room Bundle — {target_id}",
                    parent=dlg,
                    action=Gtk.FileChooserAction.SAVE,
                )
                fc.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
                fc.set_current_name(f"{target_id}_room_bundle.zip")
                if fc.run() == Gtk.ResponseType.OK:
                    out_p = fc.get_filename()
                    if out_p:
                        try:
                            saved = export_room_bundle(target_id, out_p)
                            status_lbl.set_text(f"Exported room bundle to {saved}")
                        except Exception as exc:
                            status_lbl.set_text(f"Export failed: {exc}")
                fc.destroy()

            open_b.connect("clicked", _open_this)
            exp_b.connect("clicked", _export_this)
            row.pack_end(exp_b, False, False, 0)
            row.pack_end(open_b, False, False, 0)
            list_box.pack_start(row, False, False, 0)
        list_box.show_all()

    def _on_import_clicked(_b):
        fc = Gtk.FileChooserDialog(
            title="Import Room Bundle (.zip)",
            parent=dlg,
            action=Gtk.FileChooserAction.OPEN,
        )
        fc.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name("Room Bundle Zip (*.zip)")
        flt.add_pattern("*.zip")
        fc.add_filter(flt)
        if fc.run() == Gtk.ResponseType.OK:
            zp = fc.get_filename()
            if zp:
                try:
                    res = import_room_bundle(zp, overwrite=False)
                    status_lbl.set_text(
                        f"Imported room '{res['app_id']}' ({res['files_extracted']} file(s)) to {res['room_dir']}"
                    )
                    _rebuild_room_rows()
                    ctx["refresh_style_combo"](state["app_id"], state.get("sprite_style") or "")
                    ctx["refresh_mini_app_bar"]()
                except Exception as exc:
                    status_lbl.set_text(f"Import failed: {exc}")
        fc.destroy()

    import_btn.connect("clicked", _on_import_clicked)
    scroll.add(list_box)
    box.pack_start(scroll, True, True, 0)

    # --- Custom Companion Modes (per-room modes.json) ---
    modes_exp = Gtk.Expander(label="Custom Companion Modes (Signature & Room modes.json)")
    modes_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
    modes_box.set_border_width(6)
    modes_list_lbl = Gtk.Label(xalign=0.0)
    modes_list_lbl.set_line_wrap(True)
    modes_box.pack_start(modes_list_lbl, False, False, 0)
    m_row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    m_label_ent = Gtk.Entry()
    m_label_ent.set_placeholder_text("Mode label (e.g. Cozy Pair Tutor)")
    m_rag_cb = Gtk.CheckButton(label="Use Scoped RAG")
    m_row1.pack_start(m_label_ent, True, True, 0)
    m_row1.pack_start(m_rag_cb, False, False, 0)
    modes_box.pack_start(m_row1, False, False, 0)
    m_prompt_ent = Gtk.Entry()
    m_prompt_ent.set_placeholder_text("Mode prompt instructions (1-2 sentences)...")
    modes_box.pack_start(m_prompt_ent, False, False, 0)
    m_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    m_save_btn = Gtk.Button(label="Save Custom Mode")
    m_del_combo = Gtk.ComboBoxText()
    m_del_btn = Gtk.Button(label="Delete Selected")
    m_btns.pack_start(m_save_btn, False, False, 0)
    m_btns.pack_start(m_del_combo, True, True, 0)
    m_btns.pack_start(m_del_btn, False, False, 0)
    modes_box.pack_start(m_btns, False, False, 0)

    def _refresh_modes_ui():
        eff = list_effective_modes(cur_app)
        sigs = [m["label"] for m in eff if m.get("is_custom") and m.get("builtin")]
        usrs = load_room_modes(cur_app)
        modes_list_lbl.set_text(
            f"Signature: {', '.join(sigs) or 'none'}  |  Room custom: {', '.join(u['label'] for u in usrs) or 'none'}"
        )
        m_del_combo.remove_all()
        for u in usrs:
            m_del_combo.append(u["mode_id"], u["label"])
        if usrs:
            m_del_combo.set_active(0)
        m_del_btn.set_sensitive(bool(usrs))

    def _on_save_mode(_b):
        lbl = m_label_ent.get_text().strip()
        prm = m_prompt_ent.get_text().strip()
        res = save_room_mode(cur_app, lbl, lbl, prm, use_rag=m_rag_cb.get_active())
        if res.get("ok"):
            m_label_ent.set_text("")
            m_prompt_ent.set_text("")
            _refresh_modes_ui()
            if callable(ctx.get("refresh_mode_combo")):
                ctx["refresh_mode_combo"]()
            status_lbl.set_text(f"Saved custom mode '{res['mode']['label']}'.")
        else:
            status_lbl.set_text(str(res.get("error") or "Could not save mode."))

    def _on_del_mode(_b):
        mid = m_del_combo.get_active_id()
        if mid and delete_room_mode(cur_app, mid):
            _refresh_modes_ui()
            if callable(ctx.get("refresh_mode_combo")):
                ctx["refresh_mode_combo"]()
            status_lbl.set_text(f"Deleted custom mode '{mid}'.")

    m_save_btn.connect("clicked", _on_save_mode)
    m_del_btn.connect("clicked", _on_del_mode)
    _refresh_modes_ui()
    modes_exp.add(modes_box)
    box.pack_start(modes_exp, False, False, 0)

    # --- Room Diary & Vector Doodles (zero-token off-screen life) ---
    diary_frame = Gtk.Frame(label=f"Room Diary & Vector Doodles ({cur_app})")
    diary_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    diary_box.set_border_width(6)
    diary_lbl = Gtk.Label(xalign=0.0)
    diary_lbl.set_line_wrap(True)
    diary_box.pack_start(diary_lbl, False, False, 0)
    diary_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    sketch_btn = Gtk.Button(label="Sketch Doodle (SVG)")
    open_doodles_btn = Gtk.Button(label="Open Doodles Folder")
    diary_btns.pack_start(sketch_btn, False, False, 0)
    diary_btns.pack_start(open_doodles_btn, False, False, 0)
    diary_box.pack_start(diary_btns, False, False, 0)

    def _refresh_diary():
        life = load_room_life(cur_app)
        doodles = list_room_doodles(cur_app)
        recent = list(life.get("away_log") or [])[-3:]
        lines = [f"Saved SVG doodles: {len(doodles)} (lifetime sketched: {life.get('doodle_count', 0)})"]
        for rec in reversed(recent):
            lines.append(f"• ({rec.get('away_min', 0)}m away) {rec.get('note', '')}")
        if not recent:
            lines.append("• No away-log entries yet (logs automatically after 20+ min away).")
        diary_lbl.set_text("\n".join(lines))

    def _on_sketch_doodle(_b):
        dres = generate_companion_doodle_svg(cur_app)
        _refresh_diary()
        status_lbl.set_text(f"Sketched '{dres['title']}' -> {dres['path']}")

    def _on_open_doodles(_b):
        from pathlib import Path
        info = summarize_room(cur_app)
        ddir = Path(info["room_dir"]) / "doodles"
        ddir.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen(["xdg-open", str(ddir)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            status_lbl.set_text(f"Open doodles failed: {exc}")

    sketch_btn.connect("clicked", _on_sketch_doodle)
    open_doodles_btn.connect("clicked", _on_open_doodles)
    _refresh_diary()
    diary_frame.add(diary_box)
    box.pack_start(diary_frame, False, False, 0)

    _rebuild_room_rows()
    dlg.show_all()
    dlg.run()
    dlg.destroy()


def open_decor_dialog(ctx: dict) -> None:
    Gtk = ctx["Gtk"]
    GLib = ctx["GLib"]
    cfg = ctx["cfg"]
    state = ctx["state"]
    chat_win = ctx["chat_win"]
    mascot_win = ctx["mascot_win"]
    canvas = ctx["canvas"]
    decor_stage = ctx["decor_stage"]
    room_stage = ctx["room_stage"]
    sound_engine = ctx["sound_engine"]
    room_jukebox = ctx["room_jukebox"]
    status_lbl = ctx["status_lbl"]

    dlg = Gtk.Dialog(
        title=f"Room Decor & Mini-Agents — {get_profile(state['app_id'])['mascot_name']}",
        transient_for=chat_win if chat_win.get_visible() else mascot_win,
        modal=False,
    )
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.set_default_size(700, 560)
    dlg.add_button("Commissions & Gifts", 4)
    dlg.add_button("CC0 Credits", 3)
    dlg.add_button("Invite Friend", 2)
    dlg.add_button("Test Hop / Orbit", 1)
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)

    area = dlg.get_content_area()
    area.set_border_width(12)
    area.set_spacing(10)

    room_frame = Gtk.Frame(label="Interactive 2D Room Mode (Flat 2.5D Diorama)")
    room_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    room_box.set_border_width(8)
    r_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    room_en_cb = Gtk.CheckButton(label="Enable Room Mode")
    room_en_cb.set_active(bool(room_stage.enabled))
    r_top.pack_start(room_en_cb, False, False, 0)
    r_top.pack_start(Gtk.Label(label="Wallpaper:"), False, False, 0)
    wp_combo = Gtk.ComboBoxText()
    sanc_now = load_player_sanctuary()
    unlocked_now = get_unlocked_room_items(
        room_stage.bond_xp,
        unlocked_gifts=sanc_now.get("unlocked_gifts"),
        sandbox_unlock_all=bool(sanc_now.get("sandbox_unlock_all")),
    )
    unlocked_furn_set = set(unlocked_now["furniture"])
    for wp_it in WALLPAPER_CATALOG:
        need = int(wp_it.get("unlock_xp", 0))
        wp_ok = wp_it["id"] in unlocked_now["wallpapers"]
        wp_combo.append(wp_it["id"], wp_it["label"] if wp_ok else f"{wp_it['label']} (Bond {need} XP)")
    wp_combo.set_active_id(room_stage.wallpaper_id if room_stage.wallpaper_id in unlocked_now["wallpapers"] else "auto")
    r_top.pack_start(wp_combo, True, True, 0)
    r_top.pack_start(Gtk.Label(label="Style:"), False, False, 0)
    fstyle_combo = Gtk.ComboBoxText()
    for fs_it in FURNITURE_STYLE_CATALOG:
        fstyle_combo.append(fs_it["id"], fs_it["label"])
    fstyle_combo.set_active_id(getattr(room_stage, "furniture_style", "auto") or "auto")
    r_top.pack_start(fstyle_combo, False, False, 0)
    bond_lbl = Gtk.Label(xalign=1.0)
    bond_info = room_stage.compute_room_plan(320, 260, 160, 240, 160, 160)["bond"]
    bond_lbl.set_markup(f"<b>Bond Lv.{bond_info['level']}</b> ({bond_info['xp']} XP)")
    r_top.pack_start(bond_lbl, False, False, 0)
    room_box.pack_start(r_top, False, False, 0)

    r_opts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    pi_cb = Gtk.CheckButton(label="Playful Interrupt (snatching active tool prop pauses action)")
    pi_cb.set_active(bool(room_stage.playful_interrupt))
    r_opts.pack_start(pi_cb, False, False, 0)
    gv_cb = Gtk.CheckButton(label="Allow guest visits")
    gv_cb.set_active(bool(room_stage.guest_visits_enabled))
    r_opts.pack_start(gv_cb, False, False, 0)
    room_25d_cb = Gtk.CheckButton(label="2.5D Depth Floor")
    room_25d_cb.set_active(bool(getattr(room_stage, "room_25d_enabled", True)))
    r_opts.pack_start(room_25d_cb, False, False, 0)
    design_mode_cb = Gtk.CheckButton(label="Room Design Mode")
    design_mode_cb.set_active(bool(getattr(room_stage, "design_mode", False)))
    design_mode_cb.set_tooltip_text("Drag any prop freely in 2.5D depth; double-click a prop to nail/un-nail it")
    r_opts.pack_start(design_mode_cb, False, False, 0)
    empty_walkin_cb = Gtk.CheckButton(label="Empty Room Walk-In")
    empty_walkin_cb.set_active(bool(getattr(room_stage, "empty_room_walkin", False)))
    empty_walkin_cb.set_tooltip_text("Keep the room cozy & empty until a companion gently walks in on cue")
    r_opts.pack_start(empty_walkin_cb, False, False, 0)
    step_out_btn = Gtk.Button(label="Step Out / Invite In")
    def _on_step_out(_b):
        if room_stage.presence_phase in ("empty", "leaving"):
            room_stage.walk_in_companion()
            status_lbl.set_text(f"{get_profile(state['app_id'])['mascot_name']} is walking in!")
        else:
            room_stage.enter_empty_room(instant=False)
            status_lbl.set_text(f"{get_profile(state['app_id'])['mascot_name']} stepped out (Empty Room).")
        canvas.queue_draw()
    step_out_btn.connect("clicked", _on_step_out)
    r_opts.pack_start(step_out_btn, False, False, 0)
    room_box.pack_start(r_opts, False, False, 0)

    r_opts2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    scope_tap_cb = Gtk.CheckButton(label="Live desktop audio scope (PipeWire/Pulse)")
    scope_tap_cb.set_active(bool(sound_engine.scope_monitor.desktop_tap_active))

    def _on_scope_tap_toggled(cb):
        if cb.get_active():
            ok_t, msg_t = sound_engine.scope_monitor.start_desktop_tap()
            status_lbl.set_text(msg_t)
            if not ok_t:
                cb.set_active(False)
        else:
            sound_engine.scope_monitor.stop_desktop_tap()
            status_lbl.set_text("Live desktop audio scope stopped.")

    scope_tap_cb.connect("toggled", _on_scope_tap_toggled)
    r_opts2.pack_start(scope_tap_cb, False, False, 0)
    jukebox_btn = Gtk.Button(label="Boombox: Play/Pause")
    jukebox_btn.connect(
        "clicked",
        lambda _b: status_lbl.set_text(
            room_jukebox.toggle(
                app_id=state["app_id"],
                genre=str(state.get("music_genre") or "auto"),
                scope_monitor=sound_engine.scope_monitor,
            )[1]
        ),
    )
    r_opts2.pack_start(jukebox_btn, False, False, 0)
    room_box.pack_start(r_opts2, False, False, 0)
    room_frame.add(room_box)
    area.pack_start(room_frame, False, False, 0)

    scroll_cols = Gtk.ScrolledWindow()
    scroll_cols.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll_cols.set_min_content_height(220)
    cols = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    charm_checks, furn_checks, back_checks, fore_checks, agent_checks = {}, {}, {}, {}, {}

    def _make_col(title, catalog, active_ids, out_map, check_xp=False):
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        lbl = Gtk.Label(xalign=0.0)
        lbl.set_markup(f"<b>{title}</b>")
        vbox.pack_start(lbl, False, False, 2)
        for item in catalog:
            is_unlocked = (not check_xp) or (item["id"] in unlocked_furn_set)
            if is_unlocked:
                txt = item["label"]
            elif item.get("gift_only"):
                txt = f"{item['label']} (Commission Gift)"
            else:
                need = int(item.get("unlock_xp", 0))
                txt = f"{item['label']} ({need} XP / Gift)"
            cb = Gtk.CheckButton(label=txt)
            cb.set_active(item["id"] in active_ids)
            if not is_unlocked:
                cb.set_sensitive(False)
            out_map[item["id"]] = cb
            vbox.pack_start(cb, False, False, 0)
        return vbox

    tool_items = [f for f in FURNITURE_CATALOG if f.get("category") == "tool"]
    cozy_items = [f for f in FURNITURE_CATALOG if f.get("category") == "cozy"]
    bridge_items = [f for f in FURNITURE_CATALOG if f.get("category") == "bridge"]
    custom_items = list_custom_furniture(state["app_id"])
    custom_back_checks, custom_fore_checks = {}, {}

    cols.pack_start(_make_col("Charms (2.5D)", CHARM_CATALOG, decor_stage.pinned_charms, charm_checks), True, True, 0)
    cols.pack_start(_make_col("Room Tool Props", tool_items, room_stage.pinned_fore_prop_ids, fore_checks, check_xp=True), True, True, 0)
    cols.pack_start(_make_col("Cozy Back Decor", cozy_items, room_stage.back_decor_ids, back_checks, check_xp=True), True, True, 0)
    cols.pack_start(_make_col("Bridge Gadgets", bridge_items, decor_stage.pinned_furniture, furn_checks), True, True, 0)
    if custom_items:
        cvbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        clbl = Gtk.Label(xalign=0.0)
        clbl.set_markup("<b>Custom / Delivered</b>")
        cvbox.pack_start(clbl, False, False, 2)
        for cit in custom_items:
            cid = cit["id"]
            is_fore = cit.get("layer") == "fore"
            cb = Gtk.CheckButton(label=f"{cit['label']} ({'prop' if is_fore else 'back'})")
            cb.set_active(cid in (room_stage.pinned_fore_prop_ids if is_fore else room_stage.back_decor_ids))
            if is_fore:
                custom_fore_checks[cid] = cb
            else:
                custom_back_checks[cid] = cb
            cvbox.pack_start(cb, False, False, 0)
        cols.pack_start(cvbox, True, True, 0)
    cols.pack_start(_make_col("Mini-Agents", MINI_AGENT_CATALOG, decor_stage.pinned_agents, agent_checks), True, True, 0)
    scroll_cols.add(cols)
    area.pack_start(scroll_cols, True, True, 0)

    # Mail-Order Furniture Desk (NB3 batch MCP queue + optional single-shot Gemini Express API)
    mo_exp = Gtk.Expander(label="Mail-Order Furniture Desk (NB3 Batch Queue & Express API)")
    mo_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    mo_box.set_border_width(6)
    mo_form = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    mo_name = Gtk.Entry()
    mo_name.set_placeholder_text("Item name (e.g. Retro Lamp)")
    mo_desc = Gtk.Entry()
    mo_desc.set_placeholder_text("Short description")
    mo_style = Gtk.ComboBoxText()
    for st_k, st_v in ORDER_STYLE_PRESETS.items():
        mo_style.append(st_k, st_v["label"])
    mo_style.set_active_id("sticker_cutout")
    mo_layer = Gtk.ComboBoxText()
    mo_layer.append("back", "Back Decor")
    mo_layer.append("fore", "Fore Prop")
    mo_layer.set_active_id("back")
    mo_order_btn = Gtk.Button(label="Order (NB3 MCP Queue)")
    mo_express_btn = Gtk.Button(label="Express (Gemini API)")
    mo_form.pack_start(mo_name, True, True, 0)
    mo_form.pack_start(mo_desc, True, True, 0)
    mo_form.pack_start(mo_style, False, False, 0)
    mo_form.pack_start(mo_layer, False, False, 0)
    mo_box.pack_start(mo_form, False, False, 0)
    mo_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    mo_btns.pack_start(mo_order_btn, False, False, 0)
    mo_btns.pack_start(mo_express_btn, False, False, 0)
    mo_box.pack_start(mo_btns, False, False, 0)

    mo_scroll = Gtk.ScrolledWindow()
    mo_scroll.set_min_content_height(78)
    mo_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    mo_scroll.add(mo_list)
    mo_box.pack_start(mo_scroll, True, True, 0)
    mo_exp.add(mo_box)
    area.pack_start(mo_exp, False, False, 0)

    def _run_express(oid: str):
        status_lbl.set_text(f"Requesting Express Gemini delivery for {oid}…")

        def _worker():
            res = try_express_gemini_delivery(oid, config=cfg)

            def _done():
                if res.get("ok"):
                    d_now = load_room_decor(state["app_id"])
                    room_stage.sync_from_decor(d_now, app_id=state["app_id"])
                    decor_stage.sync_from_decor(d_now, app_id=state["app_id"])
                    if hasattr(canvas, "clear_furniture_style_cache"):
                        canvas.clear_furniture_style_cache()
                    canvas.queue_draw()
                    status_lbl.set_text(f"Delivered custom prop: {res['order']['item_name']}!")
                else:
                    status_lbl.set_text(f"Express ({res.get('status')}): {res.get('error')}")
                _rebuild_orders()
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _rebuild_orders():
        for ch in list(mo_list.get_children()):
            mo_list.remove(ch)
        orders = list_furniture_orders(app_id=state["app_id"])
        if not orders:
            mo_list.pack_start(Gtk.Label(label="(No furniture orders for this room yet.)", xalign=0.0), False, False, 0)
        for o in orders[:12]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(
                label=f"[{o.get('status', 'ordered')}] {o.get('item_name')} ({o.get('style_preset')}, {o.get('layer')})",
                xalign=0.0,
            )
            lbl.set_ellipsize(2)
            row.pack_start(lbl, True, True, 0)
            if o.get("status") in ("ordered", "quota_paused"):
                rt_b = Gtk.Button(label="Retry Express")
                rt_b.connect("clicked", lambda _b, oid=o["id"]: _run_express(oid))
                row.pack_end(rt_b, False, False, 0)
                cn_b = Gtk.Button(label="Cancel")
                cn_b.connect("clicked", lambda _b, oid=o["id"]: (cancel_furniture_order(oid), _rebuild_orders()))
                row.pack_end(cn_b, False, False, 0)
            mo_list.pack_start(row, False, False, 0)
        mo_list.show_all()

    def _place_from_form(express: bool):
        nm = mo_name.get_text().strip()
        if not nm:
            status_lbl.set_text("Enter an item name to place a furniture order.")
            return
        res = place_furniture_order(
            app_id=state["app_id"],
            item_name=nm,
            description=mo_desc.get_text().strip(),
            style_preset=mo_style.get_active_id() or "sticker_cutout",
            layer=mo_layer.get_active_id() or "back",
        )
        if not res.get("ok"):
            status_lbl.set_text(f"Order failed: {res.get('error')}")
            return
        mo_name.set_text("")
        mo_desc.set_text("")
        _rebuild_orders()
        oid = res["order"]["id"]
        if express:
            _run_express(oid)
        else:
            status_lbl.set_text(f"Queued Mail-Order {oid} for NB3 batch delivery!")

    mo_order_btn.connect("clicked", lambda _b: _place_from_form(False))
    mo_express_btn.connect("clicked", lambda _b: _place_from_form(True))
    _rebuild_orders()

    auto_cb = Gtk.CheckButton(label="Auto-spawn bouncy Mini-Agents on live Antigravity hooks")
    auto_cb.set_active(decor_stage.auto_hook_agents)
    area.pack_start(auto_cb, False, False, 2)

    # --- Room Jukebox (Synth Snippets / Offline Music Folder / Companion Radio) ---
    jb_frame = Gtk.Frame(label="Room Boombox / Jukebox")
    jb_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    jb_row.set_border_width(6)
    jb_src_combo = Gtk.ComboBoxText()
    jb_src_combo.append("synth", "Synth Snippets")
    jb_src_combo.append("local", "Offline Music Folder")
    jb_src_combo.append("radio", "Companion Radio (mpv)")
    jb_src_combo.set_active_id(str(state.get("jukebox_source") or "synth"))
    jb_station_combo = Gtk.ComboBoxText()
    jb_station_combo.append("auto", "Auto (Match Companion)")
    for sid, sinfo in COMPANION_RADIO_STATIONS.items():
        jb_station_combo.append(sid, sinfo["label"])
    jb_station_combo.set_active_id(str(state.get("jukebox_station") or "auto"))
    jb_next_btn = Gtk.Button(label="Next Track")
    jb_dir_btn = Gtk.Button(label="Open Music Folder")
    jb_row.pack_start(jb_src_combo, False, False, 0)
    jb_row.pack_start(jb_station_combo, True, True, 0)
    jb_row.pack_start(jb_next_btn, False, False, 0)
    jb_row.pack_start(jb_dir_btn, False, False, 0)
    jb_frame.add(jb_row)
    area.pack_start(jb_frame, False, False, 2)

    def _on_jb_setting_changed(*_w):
        state["jukebox_source"] = jb_src_combo.get_active_id() or "synth"
        state["jukebox_station"] = jb_station_combo.get_active_id() or "auto"
        ctx["save_voice_decor"]()

    def _on_jb_next(_b):
        jbx = ctx.get("room_jukebox")
        if jbx is not None:
            _pl, msg = jbx.next_track(
                app_id=state["app_id"],
                genre=str(state.get("music_genre") or "auto"),
                scope_monitor=ctx["sound_engine"].scope_monitor,
                source=str(state.get("jukebox_source") or "synth"),
                station=str(state.get("jukebox_station") or "auto"),
                config=cfg,
            )
            status_lbl.set_text(msg)

    def _on_jb_open_dir(_b):
        from pathlib import Path
        sinfo = summarize_room(state["app_id"])
        mdir = Path(sinfo["room_dir"]) / "music"
        mdir.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen(["xdg-open", str(mdir)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            status_lbl.set_text(f"Open music folder failed: {exc}")

    jb_src_combo.connect("changed", _on_jb_setting_changed)
    jb_station_combo.connect("changed", _on_jb_setting_changed)
    jb_next_btn.connect("clicked", _on_jb_next)
    jb_dir_btn.connect("clicked", _on_jb_open_dir)

    stage_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    stage_row.pack_start(Gtk.Label(label="Stage Frame:"), False, False, 0)
    stage_combo = Gtk.ComboBoxText()
    for sf_id, sf_lbl in STAGE_FRAMES.items():
        stage_combo.append(sf_id, sf_lbl)
    stage_combo.set_active_id(state.get("stage_frame") or "none")
    stage_row.pack_start(stage_combo, True, True, 0)
    stage_row.pack_start(Gtk.Label(label="Motion:"), False, False, 0)
    motion_combo = Gtk.ComboBoxText()
    for ms_id, ms_lbl in MOTION_STYLES.items():
        motion_combo.append(ms_id, ms_lbl)
    motion_combo.set_active_id(state.get("motion_style") or "smooth")
    stage_row.pack_start(motion_combo, True, True, 0)
    area.pack_start(stage_row, False, False, 2)

    hint = Gtk.Label(
        label="Tip: Enable Room Design Mode (or hold Shift) to drag props in 2.5D; double-click to nail/lock them in place.",
        xalign=0.0,
    )
    hint.set_line_wrap(True)
    area.pack_start(hint, False, False, 0)

    # Prop Weight & Nail Tweaker row
    tweak_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    tweak_row.pack_start(Gtk.Label(label="Prop Physics:"), False, False, 0)
    tweak_prop_combo = Gtk.ComboBoxText()
    tweak_weight_combo = Gtk.ComboBoxText()
    tweak_weight_combo.append("auto", "Auto Weight")
    for _wt_id, _wt_meta in FURNITURE_WEIGHT_PRESETS.items():
        tweak_weight_combo.append(_wt_id, _wt_meta["label"])
    tweak_nail_cb = Gtk.CheckButton(label="Nailed (Lock in Place)")
    tweak_sync = {"busy": False}

    def _refresh_tweak_props():
        tweak_sync["busy"] = True
        try:
            prev_id = tweak_prop_combo.get_active_id() or ""
            tweak_prop_combo.remove_all()
            seen_t = set()
            all_placed = list(room_stage.pinned_fore_prop_ids) + list(room_stage.back_decor_ids)
            labels_m = {f["id"]: f["label"] for f in FURNITURE_CATALOG}
            for pid in all_placed:
                if pid in seen_t:
                    continue
                seen_t.add(pid)
                tweak_prop_combo.append(pid, labels_m.get(pid, pid.replace("_", " ").title()))
            if prev_id in seen_t:
                tweak_prop_combo.set_active_id(prev_id)
            elif all_placed:
                tweak_prop_combo.set_active_id(all_placed[0])
            cur_p = tweak_prop_combo.get_active_id() or ""
            if cur_p:
                tweak_weight_combo.set_active_id(room_stage.prop_weights.get(cur_p, "auto"))
                tweak_nail_cb.set_active(room_stage.is_prop_nailed(cur_p))
            tweak_weight_combo.set_sensitive(bool(cur_p))
            tweak_nail_cb.set_sensitive(bool(cur_p))
        finally:
            tweak_sync["busy"] = False

    def _on_tweak_prop_changed(_c):
        if tweak_sync["busy"]:
            return
        tweak_sync["busy"] = True
        try:
            cur_p = tweak_prop_combo.get_active_id() or ""
            if cur_p:
                tweak_weight_combo.set_active_id(room_stage.prop_weights.get(cur_p, "auto"))
                tweak_nail_cb.set_active(room_stage.is_prop_nailed(cur_p))
        finally:
            tweak_sync["busy"] = False

    def _on_tweak_weight_changed(_c):
        if tweak_sync["busy"]:
            return
        cur_p = tweak_prop_combo.get_active_id() or ""
        if not cur_p:
            return
        room_stage.set_prop_weight(cur_p, tweak_weight_combo.get_active_id() or "auto")
        ctx["save_voice_decor"]()
        canvas.queue_draw()

    def _on_tweak_nail_toggled(cb):
        if tweak_sync["busy"]:
            return
        cur_p = tweak_prop_combo.get_active_id() or ""
        if not cur_p:
            return
        want = bool(cb.get_active())
        if want != room_stage.is_prop_nailed(cur_p):
            room_stage.toggle_nail_prop(cur_p)
            ctx["save_voice_decor"]()
            canvas.queue_draw()

    tweak_prop_combo.connect("changed", _on_tweak_prop_changed)
    tweak_weight_combo.connect("changed", _on_tweak_weight_changed)
    tweak_nail_cb.connect("toggled", _on_tweak_nail_toggled)
    _refresh_tweak_props()
    tweak_row.pack_start(tweak_prop_combo, True, True, 0)
    tweak_row.pack_start(tweak_weight_combo, False, False, 0)
    tweak_row.pack_start(tweak_nail_cb, False, False, 0)
    area.pack_start(tweak_row, False, False, 0)

    def _apply_decor_changes(*_w):
        decor_stage.pinned_charms = [cid for cid, cb in charm_checks.items() if cb.get_active()]
        decor_stage.pinned_furniture = [fid for fid, cb in furn_checks.items() if cb.get_active()]
        decor_stage.pinned_agents = [aid for aid, cb in agent_checks.items() if cb.get_active()]
        decor_stage.auto_hook_agents = auto_cb.get_active()
        room_stage.enabled = room_en_cb.get_active()
        room_stage.room_25d_enabled = room_25d_cb.get_active()
        room_stage.design_mode = design_mode_cb.get_active()
        room_stage.empty_room_walkin = empty_walkin_cb.get_active()
        sel_wp = wp_combo.get_active_id() or "auto"
        if sel_wp in unlocked_now["wallpapers"]:
            room_stage.wallpaper_id = sel_wp
        sel_fs = fstyle_combo.get_active_id() or "auto"
        room_stage.furniture_style = sel_fs
        decor_stage.furniture_style = sel_fs
        room_stage.playful_interrupt = pi_cb.get_active()
        room_stage.guest_visits_enabled = gv_cb.get_active()
        room_stage.back_decor_ids = [
            fid for fid, cb in {**back_checks, **custom_back_checks}.items() if cb.get_active()
        ]
        room_stage.pinned_fore_prop_ids = [
            fid for fid, cb in {**fore_checks, **custom_fore_checks}.items() if cb.get_active()
        ]
        for fid in room_stage.pinned_fore_prop_ids:
            room_stage._ensure_prop_body(fid, temporary=False)
        for fid in list(room_stage.props.keys()):
            if fid not in room_stage.pinned_fore_prop_ids and not room_stage.props[fid].get("temporary"):
                del room_stage.props[fid]
        ctx["save_voice_decor"]()
        _refresh_tweak_props()
        if hasattr(canvas, "clear_furniture_style_cache"):
            canvas.clear_furniture_style_cache()
        if callable(ctx.get("sync_bubble_host")):
            ctx["sync_bubble_host"]()
        if canvas.refresh_canvas_size():
            state["last_mascot_h"] = None
            mascot_win.resize(1, 1)
        canvas.queue_draw()

    for cb in (
        list(charm_checks.values())
        + list(furn_checks.values())
        + list(back_checks.values())
        + list(fore_checks.values())
        + list(custom_back_checks.values())
        + list(custom_fore_checks.values())
        + list(agent_checks.values())
        + [auto_cb, room_en_cb, pi_cb, gv_cb, room_25d_cb, design_mode_cb, empty_walkin_cb]
    ):
        cb.connect("toggled", _apply_decor_changes)
    wp_combo.connect("changed", _apply_decor_changes)
    fstyle_combo.connect("changed", _apply_decor_changes)
    stage_combo.connect("changed", lambda _c: ctx["set_stage_frame"](stage_combo.get_active_id() or "none"))
    motion_combo.connect("changed", lambda _c: ctx["set_motion_style"](motion_combo.get_active_id() or "smooth"))

    def _open_cc0_credits_dialog():
        cdlg = Gtk.Dialog(
            title="CC0 Asset Credits & Room Prop Importer",
            transient_for=dlg,
            modal=False,
        )
        cdlg.set_default_size(640, 440)
        cdlg.add_button("Import CC0 Image to Room...", 10)
        cdlg.add_button("Close", Gtk.ResponseType.CLOSE)
        carea = cdlg.get_content_area()
        carea.set_border_width(10)
        carea.set_spacing(8)

        entries_box = Gtk.TextView()
        entries_box.set_editable(False)
        entries_box.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        cscroll = Gtk.ScrolledWindow()
        cscroll.add(entries_box)
        carea.pack_start(cscroll, True, True, 0)

        def _refresh_credits():
            srcs = load_cc0_sources()
            entries_box.get_buffer().set_text(format_cc0_credits_text(srcs))

        def _do_import():
            fc = Gtk.FileChooserDialog(
                title="Select CC0 Image or SVG to Import into Room",
                parent=cdlg,
                action=Gtk.FileChooserAction.OPEN,
            )
            fc.add_buttons(
                Gtk.STOCK_CANCEL,
                Gtk.ResponseType.CANCEL,
                Gtk.STOCK_OPEN,
                Gtk.ResponseType.OK,
            )
            flt = Gtk.FileFilter()
            flt.set_name("Images & SVG (*.png, *.svg, *.webp, *.jpg)")
            for pat in ("*.png", "*.svg", "*.webp", "*.jpg", "*.jpeg"):
                flt.add_pattern(pat)
            fc.add_filter(flt)
            cc0_furn_dir = _CC0_ASSETS_DIR / "decor" / "cc0" / "furniture"
            if cc0_furn_dir.is_dir():
                fc.set_current_folder(str(cc0_furn_dir))
            resp = fc.run()
            chosen = fc.get_filename()
            fc.destroy()
            if resp != Gtk.ResponseType.OK or not chosen:
                return
            matched_credit = None
            for rec in load_cc0_sources():
                if rec.get("local_path") == chosen:
                    matched_credit = rec
                    break
            res = import_cc0_image_to_room(
                chosen,
                state["app_id"],
                layer="back",
                slot="right",
                credit=matched_credit,
            )
            if res.get("ok"):
                new_id = res["item"]["id"]
                if new_id not in room_stage.back_decor_ids:
                    room_stage.back_decor_ids.append(new_id)
                ctx["save_voice_decor"]()
                if hasattr(canvas, "clear_furniture_style_cache"):
                    canvas.clear_furniture_style_cache()
                canvas.queue_draw()
                status_lbl.set_text(f"Imported CC0 prop '{res['item']['label']}' into {state['app_id']}'s room!")
                _refresh_credits()
            else:
                status_lbl.set_text(f"CC0 import failed: {res.get('error')}")

        def _on_cresp(_cd, rid):
            if rid == 10:
                _do_import()
            else:
                cdlg.destroy()

        _refresh_credits()
        cdlg.connect("response", _on_cresp)
        cdlg.show_all()

    def _on_resp(_d, resp_id):
        if resp_id == 4:
            if callable(ctx.get("open_commissions")):
                ctx["open_commissions"]()
        elif resp_id == 3:
            _open_cc0_credits_dialog()
        elif resp_id == 1:
            decor_stage.trigger_demo_hop()
            if canvas.refresh_canvas_size():
                state["last_mascot_h"] = None
                mascot_win.resize(1, 1)
            canvas.queue_draw()
        elif resp_id == 2:
            room_stage.enabled = True
            room_en_cb.set_active(True)
            cand = pick_visit_candidate(state["app_id"])
            room_stage.invite_guest(cand, duration_s=50.0)
            prog = room_stage.award_bond_xp(2, reason="guest_visit", enforce_exam_cap=True)
            v_summary = f"{get_profile(cand)['mascot_name']} visited {get_profile(state['app_id'])['mascot_name']}'s room"
            try:
                record_companion_relationship_event(state["app_id"], cand, "visit", summary=v_summary)
                append_corridor_chronicle("visit", [state["app_id"], cand], v_summary)
            except Exception:
                pass
            bond_lbl.set_markup(f"<b>Bond Lv.{prog['level']}</b> ({prog['xp_in_level']}/{prog['xp_span']} · {prog['bond_xp']} XP)")
            ctx["save_voice_decor"]()
            if canvas.refresh_canvas_size():
                state["last_mascot_h"] = None
                mascot_win.resize(1, 1)
            canvas.queue_draw()
        else:
            dlg.destroy()

    dlg.connect("response", _on_resp)
    dlg.show_all()


def open_fx_motion_opts_dialog(ctx: dict) -> None:
    Gtk = ctx["Gtk"]
    state = ctx["state"]
    chat_win = ctx["chat_win"]
    canvas = ctx["canvas"]

    dlg = Gtk.Dialog(
        title=f"FX & Motion Settings — {get_profile(state['app_id'])['mascot_name']}",
        transient_for=chat_win,
        flags=0,
    )
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.set_default_size(520, 420)
    dlg.add_button("Trigger 3D Paper Flip", 2)
    dlg.add_button("Save & Close", Gtk.ResponseType.OK)
    area = dlg.get_content_area()
    area.set_border_width(10)
    area.set_spacing(8)
    nb = Gtk.Notebook()

    fx_map = {k: dict(v) for k, v in (state.get("fx_params") or {}).items() if isinstance(v, dict)}
    mot_map = {k: dict(v) for k, v in (state.get("motion_params") or {}).items() if isinstance(v, dict)}

    fx_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    fx_page.set_border_width(8)
    fx_sel = Gtk.ComboBoxText()
    for fid, flbl in SPRITE_FX_CATALOG.items():
        fx_sel.append(fid, flbl)
    fx_sel.set_active_id(str(state.get("sprite_fx") or "none"))
    fx_page.pack_start(fx_sel, False, False, 0)
    fx_slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    fx_page.pack_start(fx_slot, True, True, 0)

    def _rebuild_fx_slot():
        for ch in list(fx_slot.get_children()):
            fx_slot.remove(ch)
        fid = fx_sel.get_active_id() or "none"
        bucket = fx_map.setdefault(fid, resolve_engine_params("fx", fid, fx_map))

        def _apply_fx_live(_k=None, _v=None):
            state["sprite_fx"] = fid
            state["fx_params"] = {k: dict(v) for k, v in fx_map.items()}
            state["sprite_fx_speed"] = float(bucket.get("speed", state["sprite_fx_speed"]) or 1.0)
            canvas.set_sprite_fx(fid, state["sprite_fx_speed"], float(bucket.get("intensity", 1.0) or 1.0))

        fx_slot.pack_start(build_schema_grid("fx", fid, bucket, _apply_fx_live, Gtk=Gtk), True, True, 0)
        fx_slot.show_all()

    fx_sel.connect("changed", lambda _c: (_rebuild_fx_slot(), ctx["set_sprite_fx"](fx_sel.get_active_id() or "none", persist=False)))
    _rebuild_fx_slot()
    nb.append_page(fx_page, Gtk.Label(label="Sprite FX"))

    mot_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    mot_page.set_border_width(8)
    mot_sel = Gtk.ComboBoxText()
    for mid, mlbl in MOTION_STYLES.items():
        mot_sel.append(mid, mlbl)
    mot_sel.set_active_id(str(state.get("motion_style") or "smooth"))
    mot_page.pack_start(mot_sel, False, False, 0)
    mot_slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    mot_page.pack_start(mot_slot, True, True, 0)

    def _rebuild_mot_slot():
        for ch in list(mot_slot.get_children()):
            mot_slot.remove(ch)
        mid = mot_sel.get_active_id() or "smooth"
        bucket = mot_map.setdefault(mid, resolve_engine_params("motion", mid, mot_map))

        def _apply_mot_live(_k=None, _v=None):
            state["motion_style"] = mid
            state["motion_params"] = {k: dict(v) for k, v in mot_map.items()}
            canvas.configure_motion_engine(bucket)

        mot_slot.pack_start(build_schema_grid("motion", mid, bucket, _apply_mot_live, Gtk=Gtk), True, True, 0)
        mot_slot.show_all()

    mot_sel.connect("changed", lambda _c: (ctx["set_motion_style"](mot_sel.get_active_id() or "smooth", persist=False), _rebuild_mot_slot()))
    _rebuild_mot_slot()
    nb.append_page(mot_page, Gtk.Label(label="Motion Engine"))

    area.pack_start(nb, True, True, 0)

    def _on_fm_resp(d, resp_id):
        if resp_id == 2:
            canvas.trigger_paper_flip(1.0)
            return
        if resp_id == Gtk.ResponseType.OK:
            state["fx_params"] = {k: dict(v) for k, v in fx_map.items()}
            state["motion_params"] = {k: dict(v) for k, v in mot_map.items()}
            fid = fx_sel.get_active_id() or "none"
            mid = mot_sel.get_active_id() or "smooth"
            fb = resolve_engine_params("fx", fid, state["fx_params"])
            state["sprite_fx_speed"] = float(fb.get("speed", state["sprite_fx_speed"]) or 1.0)
            ctx["set_sprite_fx"](fid, persist=False)
            ctx["set_motion_style"](mid, persist=False)
            ctx["save_voice_decor"]()
        d.destroy()

    dlg.connect("response", _on_fm_resp)
    dlg.show_all()


def open_kdenlive_effects_dialog(ctx: dict) -> None:
    """Offline Kdenlive Semantic Effect & Transition Finder + Starter Preset Installer."""
    Gtk = ctx["Gtk"]
    chat_win = ctx["chat_win"]
    try:
        from bridges.kdenlive.kdenlive_catalog import (
            create_effect_group_xml,
            create_kdenlive_title_xml,
            describe_kdenlive_effect,
            install_recipe_pack,
            search_kdenlive_effects,
        )
    except ImportError:
        msg = "Kdenlive Effect Finder requires the optional Kdenlive bridge/pack (not installed in this core-only build)."
        if ctx.get("status_lbl") is not None:
            ctx["status_lbl"].set_text(msg)
        md = Gtk.MessageDialog(
            transient_for=chat_win,
            flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.OK,
            text="Kdenlive Bridge Not Installed",
        )
        md.format_secondary_text(msg)
        md.run()
        md.destroy()
        return

    dlg = Gtk.Dialog(
        title="Clap-tan — Kdenlive Effect Finder & EAS/YTP Presets",
        transient_for=chat_win,
        flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
    )
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.set_default_size(760, 560)
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)

    area = dlg.get_content_area()
    area.set_spacing(8)
    area.set_border_width(10)

    # Search bar
    search_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    query_entry = Gtk.Entry()
    query_entry.set_placeholder_text("Describe what you want (e.g. 'crt scanline', 'radio voice', 'weegee zoom', 'phase blur')...")
    query_entry.set_hexpand(True)

    media_combo = Gtk.ComboBoxText()
    media_combo.append("all", "All")
    media_combo.append("video", "Video")
    media_combo.append("audio", "Audio")
    media_combo.set_active_id("all")

    search_btn = Gtk.Button(label="Search")
    search_btn.get_style_context().add_class("suggested-action")

    search_row.pack_start(query_entry, True, True, 0)
    search_row.pack_start(media_combo, False, False, 0)
    search_row.pack_start(search_btn, False, False, 0)
    area.pack_start(search_row, False, False, 0)

    # Split pane: results list + details/phasing coach pane
    paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
    paned.set_position(370)
    paned.set_vexpand(True)

    res_scroll = Gtk.ScrolledWindow()
    res_scroll.set_min_content_width(300)
    res_list = Gtk.ListBox()
    res_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
    res_scroll.add(res_list)
    paned.add1(res_scroll)

    detail_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    detail_box.set_border_width(4)
    detail_view = Gtk.TextView()
    detail_view.set_editable(False)
    detail_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    detail_scroll = Gtk.ScrolledWindow()
    detail_scroll.set_vexpand(True)
    detail_scroll.add(detail_view)
    detail_box.pack_start(detail_scroll, True, True, 0)

    ask_btn = Gtk.Button(label="Ask Clap-tan to Coach / Build")
    detail_box.pack_start(ask_btn, False, False, 0)
    paned.add2(detail_box)
    area.pack_start(paned, True, True, 0)

    # Starter presets bar
    preset_frame = Gtk.Frame(label="Starter Presets (Install XML to ~/.local/share/kdenlive/effects/)")
    preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    preset_row.set_border_width(6)
    status_lbl = Gtk.Label(label="Ready — offline search covers all installed Kdenlive effects & transitions.", xalign=0.0)
    status_lbl.set_ellipsize(2)

    eas_pack_btn = Gtk.Button(label="Install EAS Pack (4)")

    def _on_install_eas_pack(_btn):
        res = install_recipe_pack("eas_pack", overwrite=True)
        if res.get("ok"):
            paths = "\n".join(f"- {it['name']}: {it['path']}" for it in res.get("items") or [])
            status_lbl.set_text(f"Installed {res['installed_count']} EAS pack presets to ~/.local/share/kdenlive/effects/")
            detail_view.get_buffer().set_text(
                f"Installed {res.get('name')} ({res.get('installed_count')} presets):\n{paths}\n\n"
                f"{res.get('explanation') or ''}\n\n"
                "Restart Kdenlive (or refresh Effects) to find them under Custom!"
            )
        else:
            status_lbl.set_text(f"Could not install EAS Pack: {res.get('error')}")

    eas_pack_btn.connect("clicked", _on_install_eas_pack)
    preset_row.pack_start(eas_pack_btn, False, False, 0)

    sample_crawl_btn = Gtk.Button(label="Sample EAS Crawl")

    def _on_sample_crawl(_btn):
        res = create_kdenlive_title_xml(
            name="eas_sample_crawl",
            mode="crawl",
            body_text="THIS IS A FICTIONAL TEST ALERT - SAMPLE SCROLLING CRAWL FOR KDENLIVE PRACTICE - NO REAL EMERGENCY",
            duration_frames=300,
            overwrite=True,
        )
        if res.get("ok"):
            status_lbl.set_text(f"Saved sample crawl: {res['path']}")
            detail_view.get_buffer().set_text(
                f"{res.get('summary')}\nSaved to: {res.get('path')}\n\n"
                "Drop it into your Project Bin (transparent background) on V2 and edit the text in Title Editor!"
            )
        else:
            status_lbl.set_text(f"Could not create sample crawl: {res.get('error')}")

    sample_crawl_btn.connect("clicked", _on_sample_crawl)
    preset_row.pack_start(sample_crawl_btn, False, False, 0)

    starter_buttons = (
        ("ytp_weegee_zoom", "YTP Weegee Zoom"),
        ("ytp_abstract_melt", "YTP Abstract Melt"),
    )
    for recipe_id, label in starter_buttons:
        b = Gtk.Button(label=label)

        def _install_recipe(_btn, rid=recipe_id, rlbl=label):
            res = create_effect_group_xml(recipe=rid, overwrite=True)
            if res.get("ok"):
                status_lbl.set_text(f"Installed {rlbl}: {res['path']} (restart/refresh Kdenlive Effects panel)")
                detail_view.get_buffer().set_text(
                    f"Installed preset: {res.get('name')}\n"
                    f"Saved to: {res.get('path')}\n\n"
                    f"What's inside:\n{res.get('explanation') or ''}\n\n"
                    f"Restart Kdenlive (or refresh Effects) and drag it onto a clip to tweak every slider!"
                )
            else:
                status_lbl.set_text(f"Could not install {rlbl}: {res.get('error')}")

        b.connect("clicked", _install_recipe)
        preset_row.pack_start(b, False, False, 0)

    preset_frame.add(preset_row)
    area.pack_start(preset_frame, False, False, 0)
    area.pack_start(status_lbl, False, False, 0)

    selected_state = {"id": "", "name": ""}

    def _show_effect_detail(eid: str):
        info = describe_kdenlive_effect(eid)
        if not info.get("ok"):
            detail_view.get_buffer().set_text(str(info.get("error") or "No details."))
            return
        eff = info["effect"]
        selected_state["id"] = eff["id"]
        selected_state["name"] = eff["name"]
        lines = [
            f"{eff['name']}  ({eff['id']})",
            f"Type: {eff['media_type']} {eff['kind']}  |  Category: {eff['category']}",
        ]
        if eff.get("description"):
            lines.append(f"\n{eff['description']}")
        params = eff.get("parameters") or []
        if params:
            lines.append("\nParameters:")
            for p in params[:24]:
                kf_tag = " [keyframeable]" if p.get("keyframeable") else ""
                rng = ""
                if p.get("min") != "" or p.get("max") != "":
                    rng = f" ({p.get('min')}..{p.get('max')}{p.get('suffix', '')})"
                dflt = f" default={p['default']}" if p.get("default") != "" else ""
                lines.append(f"  • {p['label']} (`{p['name']}`){kf_tag}{rng}{dflt}")
        elif eff.get("child_effects"):
            lines.append("\nChild effects: " + ", ".join(eff["child_effects"]))
        if info.get("phase_tip"):
            lines.append(f"\nKeyframe / Phasing Tip:\n{info['phase_tip']}")
        detail_view.get_buffer().set_text("\n".join(lines))

    def _run_search(*_args):
        q = query_entry.get_text().strip()
        mtype = media_combo.get_active_id() or "all"
        out = search_kdenlive_effects(q, media_type=mtype, top_k=25)
        for ch in list(res_list.get_children()):
            res_list.remove(ch)
        results = out.get("results") or []
        status_lbl.set_text(
            f"Showing {len(results)} match(es) out of {out.get('total_indexed', 0)} indexed items."
        )
        if not results:
            row = Gtk.ListBoxRow()
            row.add(Gtk.Label(label="(No matches — try broader words like blur, warp, radio, fade)", xalign=0.0))
            row.set_selectable(False)
            res_list.add(row)
            detail_view.get_buffer().set_text(out.get("phase_tip") or "")
        else:
            for item in results:
                kf_mark = " ◆KF" if item.get("keyframeable_params") else ""
                tag_lbl = Gtk.Label(
                    label=f"{item['name']}\n[{item['media_type']} · {item['category']}{kf_mark}]",
                    xalign=0.0,
                )
                tag_lbl.set_margin_start(6)
                tag_lbl.set_margin_end(6)
                tag_lbl.set_margin_top(4)
                tag_lbl.set_margin_bottom(4)
                row = Gtk.ListBoxRow()
                row._effect_id = item["id"]  # type: ignore[attr-defined]
                row.add(tag_lbl)
                res_list.add(row)
        res_list.show_all()
        if results:
            first_row = res_list.get_row_at_index(0)
            if first_row is not None:
                res_list.select_row(first_row)

    def _on_row_selected(_lb, row):
        if row is None:
            return
        eid = getattr(row, "_effect_id", "")
        if eid:
            _show_effect_detail(eid)

    def _on_ask(_btn):
        send_fn = ctx.get("send_prompt")
        if not callable(send_fn):
            status_lbl.set_text("Chat prompt hook unavailable in this context.")
            return
        q = query_entry.get_text().strip()
        if selected_state["id"]:
            prompt = (
                f"Coach me on Kdenlive effect '{selected_state['name']}' ({selected_state['id']})"
                + (f" for '{q}'" if q else "")
                + ": explain the key sliders, how to phase/keyframe it cleanly, and offer a custom effect stack preset if helpful."
            )
        else:
            prompt = f"Help me pick and phase Kdenlive effects for: {q or 'an EAS CRT or YTP edit'}"
        send_fn(prompt)
        status_lbl.set_text("Sent coaching request to Clap-tan!")

    res_list.connect("row-selected", _on_row_selected)
    search_btn.connect("clicked", _run_search)
    query_entry.connect("activate", _run_search)
    media_combo.connect("changed", _run_search)
    ask_btn.connect("clicked", _on_ask)

    _run_search()
    dlg.connect("response", lambda d, _r: d.destroy())
    dlg.show_all()


def open_audacity_finder_dialog(ctx: dict) -> None:
    """Offline Audacity Plugin, Generator, Analyzer & Macro Finder + Starter Pack Installer."""
    try:
        from bridges.audacity.audacity_catalog import (
            describe_audacity_plugin,
            install_audacity_macro_pack,
            install_nyquist_pack,
            search_audacity_plugins,
        )
    except ImportError:
        status_lbl = ctx.get("status_lbl")
        if status_lbl is not None:
            status_lbl.set_text("Audacity Audio Finder requires the optional Audacity bridge pack.")
        return

    Gtk = ctx["Gtk"]
    chat_win = ctx["chat_win"]

    dlg = Gtk.Dialog(
        title="Audacity Guide — Audio Finder, Nyquist & Macro Packs",
        transient_for=chat_win,
        flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
    )
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.set_default_size(780, 560)
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)

    area = dlg.get_content_area()
    area.set_spacing(8)
    area.set_border_width(10)

    search_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    query_entry = Gtk.Entry()
    query_entry.set_placeholder_text("Describe what you want (e.g. 'weather radio', 'fix clipping', 'elemental sweep', 'stutter')...")
    query_entry.set_hexpand(True)

    type_combo = Gtk.ComboBoxText()
    for tid, tlbl in (("all", "All"), ("Process", "Process"), ("Generate", "Generate"), ("Analyze", "Analyze"), ("Tool", "Tool"), ("Macro", "Macro")):
        type_combo.append(tid, tlbl)
    type_combo.set_active_id("all")

    search_btn = Gtk.Button(label="Search")
    search_btn.get_style_context().add_class("suggested-action")
    search_row.pack_start(query_entry, True, True, 0)
    search_row.pack_start(type_combo, False, False, 0)
    search_row.pack_start(search_btn, False, False, 0)
    area.pack_start(search_row, False, False, 0)

    paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
    paned.set_position(370)
    paned.set_vexpand(True)

    res_scroll = Gtk.ScrolledWindow()
    res_scroll.set_min_content_width(300)
    res_list = Gtk.ListBox()
    res_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
    res_scroll.add(res_list)
    paned.add1(res_scroll)

    detail_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    detail_box.set_border_width(4)
    detail_view = Gtk.TextView()
    detail_view.set_editable(False)
    detail_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    detail_scroll = Gtk.ScrolledWindow()
    detail_scroll.set_vexpand(True)
    detail_scroll.add(detail_view)
    detail_box.pack_start(detail_scroll, True, True, 0)

    ask_btn = Gtk.Button(label="Ask Audacity Guide to Coach / Build")
    detail_box.pack_start(ask_btn, False, False, 0)
    paned.add2(detail_box)
    area.pack_start(paned, True, True, 0)

    pack_frame = Gtk.Frame(label="Starter Packs (Install to ~/.local/share/audacity/)")
    pack_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    pack_row.set_border_width(6)
    status_lbl = Gtk.Label(label="Ready — offline search covers installed Audacity plugins, Nyquist scripts & Macros.", xalign=0.0)
    status_lbl.set_ellipsize(2)

    ny_btn = Gtk.Button(label="Install Nyquist Pack (4)")
    eas_m_btn = Gtk.Button(label="Install EAS Macros (3)")
    voice_m_btn = Gtk.Button(label="Install Voice Macros (2)")

    def _on_install_ny(_btn):
        res = install_nyquist_pack(overwrite=True)
        if res.get("ok"):
            paths = "\n".join(f"- {it['name']} ({it['type']}): {it['path']}" for it in res.get("items") or [])
            status_lbl.set_text(f"Installed {res['installed_count']} Nyquist plugins! Enable once via Tools -> Plugin Manager.")
            detail_view.get_buffer().set_text(f"Installed Nyquist v4 Pack:\n{paths}\n\n{res.get('hint', '')}")
        else:
            status_lbl.set_text(f"Nyquist install failed: {res.get('error')}")

    def _install_macro_pack_ui(pack_id: str):
        res = install_audacity_macro_pack(pack_id, overwrite=True)
        if res.get("ok"):
            paths = "\n".join(f"- {it['name']}: {it['path']}" for it in res.get("items") or [])
            status_lbl.set_text(f"Installed {res['installed_count']} macros from {res['name']}.")
            detail_view.get_buffer().set_text(f"Installed {res['name']}:\n{paths}\n\n{res.get('hint', '')}")
        else:
            status_lbl.set_text(f"Macro install failed: {res.get('error')}")

    ny_btn.connect("clicked", _on_install_ny)
    eas_m_btn.connect("clicked", lambda _b: _install_macro_pack_ui("eas_audio_pack"))
    voice_m_btn.connect("clicked", lambda _b: _install_macro_pack_ui("voice_cleanup_pack"))
    for btn in (ny_btn, eas_m_btn, voice_m_btn):
        pack_row.pack_start(btn, False, False, 0)
    pack_frame.add(pack_row)
    area.pack_start(pack_frame, False, False, 0)
    area.pack_start(status_lbl, False, False, 0)

    selected_state = {"name": ""}

    def _show_detail(name: str):
        info = describe_audacity_plugin(name)
        if not info.get("ok"):
            detail_view.get_buffer().set_text(str(info.get("error") or "No details."))
            return
        pl = info["plugin"]
        selected_state["name"] = pl["name"]
        rt = "Yes" if pl.get("realtime") else "No"
        lines = [
            f"{pl['name']}  [{pl['effect_type']}]",
            f"Menu: {pl.get('menu_path')}",
            f"Realtime preview: {rt}  |  Provider: {pl.get('provider')}",
        ]
        if pl.get("description"):
            lines.append(f"\n{pl['description']}")
        ctrls = pl.get("controls") or []
        if ctrls:
            lines.append("\nControls / Steps:")
            for c in ctrls[:24]:
                rng = f" ({c['min']}..{c['max']})" if (c.get("min") != "" or c.get("max") != "") else ""
                dflt = f" default={c['default']}" if c.get("default") != "" else ""
                lines.append(f"  • {c['label']} [{c['type']}]{rng}{dflt}")
        if info.get("workflow_tip"):
            lines.append(f"\n{info['workflow_tip']}")
        detail_view.get_buffer().set_text("\n".join(lines))

    def _run_search(*_args):
        q = query_entry.get_text().strip()
        et = type_combo.get_active_id() or "all"
        out = search_audacity_plugins(q, effect_type=et, top_k=25)
        for ch in list(res_list.get_children()):
            res_list.remove(ch)
        results = out.get("results") or []
        status_lbl.set_text(f"Showing {len(results)} match(es) out of {out.get('total_indexed', 0)} indexed Audacity items.")
        if not results:
            row = Gtk.ListBoxRow()
            row.add(Gtk.Label(label="(No matches — try noise, radio, clip, sweep, stutter, lufs)", xalign=0.0))
            row.set_selectable(False)
            res_list.add(row)
            detail_view.get_buffer().set_text(out.get("workflow_tip") or "")
        else:
            for item in results:
                rt_mark = " ⚡RT" if item.get("realtime") else ""
                lbl = Gtk.Label(
                    label=f"{item['name']}\n[{item['effect_type']} · {item['category']}{rt_mark}]",
                    xalign=0.0,
                )
                lbl.set_margin_start(6)
                lbl.set_margin_end(6)
                lbl.set_margin_top(4)
                lbl.set_margin_bottom(4)
                row = Gtk.ListBoxRow()
                row._plugin_name = item["name"]  # type: ignore[attr-defined]
                row.add(lbl)
                res_list.add(row)
        res_list.show_all()
        if results:
            first_row = res_list.get_row_at_index(0)
            if first_row is not None:
                res_list.select_row(first_row)

    def _on_row_selected(_lb, row):
        if row is None:
            return
        pname = getattr(row, "_plugin_name", "")
        if pname:
            _show_detail(pname)

    def _on_ask(_btn):
        send_fn = ctx.get("send_prompt")
        if not callable(send_fn):
            status_lbl.set_text("Chat prompt hook unavailable in this context.")
            return
        q = query_entry.get_text().strip()
        if selected_state["name"]:
            prompt = (
                f"Coach me on Audacity tool '{selected_state['name']}'"
                + (f" for '{q}'" if q else "")
                + ": explain the key sliders, a safe effect order (with ear-safe limiting), and offer a custom Macro or Nyquist tweak if useful."
            )
        else:
            prompt = f"Help me design or pick Audacity effects/generators for: {q or 'radio/EAS voice and elemental sound effects'}"
        send_fn(prompt)
        status_lbl.set_text("Sent coaching request to Audacity Guide!")

    res_list.connect("row-selected", _on_row_selected)
    search_btn.connect("clicked", _run_search)
    query_entry.connect("activate", _run_search)
    type_combo.connect("changed", _run_search)
    ask_btn.connect("clicked", _on_ask)

    _run_search()
    dlg.connect("response", lambda d, _r: d.destroy())
    dlg.show_all()


def open_asset_finder_dialog(ctx: dict) -> None:
    """Shared offline cross-app Asset Finder (EASyKIT, Kdenlive titles/effects, Audacity macros/plugins & custom dirs)."""
    from companion.asset_finder import (
        add_asset_root,
        build_audio_preview_cmd,
        load_asset_roots,
        open_asset_in_app,
        search_assets,
    )

    Gtk = ctx["Gtk"]
    chat_win = ctx["chat_win"]
    proc_holder = {"proc": None}

    def _stop_preview():
        pr = proc_holder.get("proc")
        if pr is not None and pr.poll() is None:
            try:
                pr.terminate()
            except OSError:
                pass
        proc_holder["proc"] = None

    dlg = Gtk.Dialog(
        title="Figures — Shared Asset Finder (EASyKIT · Kdenlive · Audacity)",
        transient_for=chat_win,
        flags=Gtk.DialogFlags.DESTROY_WITH_PARENT,
    )
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.set_default_size(820, 560)
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)

    area = dlg.get_content_area()
    area.set_spacing(8)
    area.set_border_width(10)

    filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    query_entry = Gtk.Entry()
    query_entry.set_placeholder_text("Search assets (e.g. 'weather', 'hum', 'dasdec', 'crawl', 'emnet', 'vhs')...")
    query_entry.set_hexpand(True)

    cat_combo = Gtk.ComboBoxText()
    for cid, clbl in (
        ("all", "All"),
        ("audio", "Audio"),
        ("title", "Titles"),
        ("effect", "Effects"),
        ("image_psd", "Images/PSD"),
        ("macro", "Macros"),
        ("plugin", "Nyquist"),
        ("font", "Fonts"),
    ):
        cat_combo.append(cid, clbl)
    cat_combo.set_active_id("all")

    root_combo = Gtk.ComboBoxText()

    def _refresh_root_combo(keep_active="all"):
        root_combo.remove_all()
        root_combo.append("all", "All Roots")
        for rt in load_asset_roots():
            root_combo.append(rt["label"], rt["label"])
        if not root_combo.set_active_id(keep_active):
            root_combo.set_active_id("all")

    _refresh_root_combo()
    search_btn = Gtk.Button(label="Search")
    search_btn.get_style_context().add_class("suggested-action")

    filter_row.pack_start(query_entry, True, True, 0)
    filter_row.pack_start(cat_combo, False, False, 0)
    filter_row.pack_start(root_combo, False, False, 0)
    filter_row.pack_start(search_btn, False, False, 0)
    area.pack_start(filter_row, False, False, 0)

    scroll = Gtk.ScrolledWindow()
    scroll.set_vexpand(True)
    res_list = Gtk.ListBox()
    res_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
    scroll.add(res_list)
    area.pack_start(scroll, True, True, 0)

    btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    preview_btn = Gtk.Button(label="▶ Preview Audio")
    stop_btn = Gtk.Button(label="■ Stop")
    import_aud_btn = Gtk.Button(label="Import to Audacity")
    copy_btn = Gtk.Button(label="Copy Path")
    open_dir_btn = Gtk.Button(label="Open Folder")
    add_root_btn = Gtk.Button(label="Add Folder...")
    for b in (preview_btn, stop_btn, import_aud_btn, copy_btn, open_dir_btn):
        btn_row.pack_start(b, False, False, 0)
    btn_row.pack_end(add_root_btn, False, False, 0)
    area.pack_start(btn_row, False, False, 0)

    status_lbl = Gtk.Label(label="Ready.", xalign=0.0)
    status_lbl.set_ellipsize(2)
    area.pack_start(status_lbl, False, False, 0)

    selected_item = {"item": None}

    def _run_search(*_args):
        q = query_entry.get_text().strip()
        cat = cat_combo.get_active_id() or "all"
        rlbl = root_combo.get_active_id() or "all"
        out = search_assets(q, category=cat, root_label="" if rlbl == "all" else rlbl, limit=60)
        for ch in list(res_list.get_children()):
            res_list.remove(ch)
        results = out.get("results") or []
        status_lbl.set_text(f"Found {len(results)} shown / {out.get('total_indexed', 0)} indexed across {len(out.get('roots_checked', []))} root(s).")
        if not results:
            row = Gtk.ListBoxRow()
            row.add(Gtk.Label(label="(No matching assets found)", xalign=0.0))
            row.set_selectable(False)
            res_list.add(row)
        else:
            for item in results:
                lbl = Gtk.Label(
                    label=f"[{item['category']} · {item['root_label']}]  {item['name']}\n    {item['rel_path']}",
                    xalign=0.0,
                )
                lbl.set_margin_start(6)
                lbl.set_margin_end(6)
                lbl.set_margin_top(3)
                lbl.set_margin_bottom(3)
                row = Gtk.ListBoxRow()
                row._asset_item = item  # type: ignore[attr-defined]
                row.add(lbl)
                res_list.add(row)
        res_list.show_all()

    def _on_select(_lb, row):
        selected_item["item"] = getattr(row, "_asset_item", None) if row is not None else None
        it = selected_item["item"]
        if it:
            status_lbl.set_text(f"Selected: {it['path']}")

    def _on_preview(_btn):
        it = selected_item["item"]
        if not it or it.get("category") != "audio":
            status_lbl.set_text("Select an audio asset to preview.")
            return
        _stop_preview()
        cmd = build_audio_preview_cmd(it["path"])
        if not cmd:
            status_lbl.set_text("No audio preview player (ffplay/paplay/aplay) found on PATH.")
            return
        try:
            proc_holder["proc"] = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            status_lbl.set_text(f"Previewing: {it['name']}")
        except OSError as exc:
            status_lbl.set_text(f"Preview failed: {exc}")

    def _on_import_audacity(_btn):
        it = selected_item["item"]
        if not it or it.get("category") != "audio":
            status_lbl.set_text("Select an audio asset to import into Audacity.")
            return
        try:
            from bridges.audacity.figures_audacity_bridge import execute_audacity_action
            res = execute_audacity_action("import_audio", {"path": it["path"]})
            status_lbl.set_text(
                f"Imported to Audacity: {it['name']}" if res.get("ok") else f"Audacity import failed: {res.get('error')}"
            )
        except Exception as exc:
            status_lbl.set_text(f"Audacity import error: {exc}")

    def _on_copy(_btn):
        it = selected_item["item"]
        if not it:
            return
        try:
            from gi.repository import Gdk
            cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            cb.set_text(it["path"], -1)
            status_lbl.set_text(f"Copied path: {it['path']}")
        except Exception as exc:
            status_lbl.set_text(f"Copy failed: {exc}")

    def _on_open_folder(_btn):
        it = selected_item["item"]
        if not it:
            return
        res = open_asset_in_app(it["path"], mode="folder")
        status_lbl.set_text("Opened folder." if res.get("ok") else f"Open failed: {res.get('error')}")

    def _on_add_root(_btn):
        fc = Gtk.FileChooserDialog(
            title="Add Asset Folder",
            parent=dlg,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        fc.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        if fc.run() == Gtk.ResponseType.OK:
            chosen = fc.get_filename()
            if chosen:
                r = add_asset_root(chosen)
                if r.get("ok"):
                    _refresh_root_combo()
                    _run_search()
                    status_lbl.set_text(f"Added root: {chosen}")
                else:
                    status_lbl.set_text(f"Could not add root: {r.get('error')}")
        fc.destroy()

    res_list.connect("row-selected", _on_select)
    search_btn.connect("clicked", _run_search)
    query_entry.connect("activate", _run_search)
    cat_combo.connect("changed", _run_search)
    root_combo.connect("changed", _run_search)
    preview_btn.connect("clicked", _on_preview)
    stop_btn.connect("clicked", lambda _b: (_stop_preview(), status_lbl.set_text("Preview stopped.")))
    import_aud_btn.connect("clicked", _on_import_audacity)
    copy_btn.connect("clicked", _on_copy)
    open_dir_btn.connect("clicked", _on_open_folder)
    add_root_btn.connect("clicked", _on_add_root)

    _run_search()
    dlg.connect("response", lambda d, _r: (_stop_preview(), d.destroy()))
    dlg.connect("destroy", lambda _d: _stop_preview())
    dlg.show_all()


def open_commissions_dialog(ctx: dict) -> None:
    """ADHD-friendly Companion Commissions, Corridor Chronicle & Bonds, and My Room Sanctuary."""
    Gtk = ctx["Gtk"]
    GLib = ctx["GLib"]
    state = ctx["state"]
    chat_win = ctx["chat_win"]
    mascot_win = ctx["mascot_win"]
    canvas = ctx["canvas"]
    room_stage = ctx["room_stage"]
    status_lbl = ctx["status_lbl"]

    furn_labels = {f["id"]: f["label"] for f in FURNITURE_CATALOG}
    furn_meta = {f["id"]: f for f in FURNITURE_CATALOG}

    dlg = Gtk.Dialog(
        title="Commissions, Gifts & Corridor Chronicle",
        transient_for=chat_win if chat_win.get_visible() else mascot_win,
        modal=False,
    )
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.set_default_size(760, 560)
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)

    area = dlg.get_content_area()
    area.set_border_width(10)
    area.set_spacing(8)

    banner = Gtk.Label(xalign=0.0)
    banner.set_line_wrap(True)
    banner.set_markup(
        "<b>Zero streaks. Zero expiry timers. Zero guilt.</b>  "
        "Tiny 2-minute favors from your companions — partial credit always counts."
    )
    area.pack_start(banner, False, False, 0)

    nb = Gtk.Notebook()
    area.pack_start(nb, True, True, 0)

    # --- Tab 1: Companion Requests ---
    req_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    req_page.set_border_width(8)
    filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    show_all_cb = Gtk.CheckButton(label="Show requests from all companions")
    show_all_cb.set_active(False)
    stats_lbl = Gtk.Label(xalign=1.0)
    theme_open_btn = Gtk.Button(label="Open Theme Studio")
    theme_open_btn.set_tooltip_text("Create & live-preview custom Figures GTK themes")
    theme_open_btn.connect("clicked", lambda _b: ctx["open_theme_creator"]() if callable(ctx.get("open_theme_creator")) else None)
    filter_row.pack_start(show_all_cb, False, False, 0)
    filter_row.pack_start(stats_lbl, True, True, 0)
    filter_row.pack_end(theme_open_btn, False, False, 0)
    req_page.pack_start(filter_row, False, False, 0)

    req_scroll = Gtk.ScrolledWindow()
    req_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    req_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    req_scroll.add(req_list_box)
    req_page.pack_start(req_scroll, True, True, 0)

    sandbox_cb = Gtk.CheckButton(label="Sandbox: Unlock All Furniture & Wallpapers (testing override)")
    sandbox_cb.set_active(bool(load_player_sanctuary().get("sandbox_unlock_all", False)))
    req_page.pack_start(sandbox_cb, False, False, 0)
    nb.append_page(req_page, Gtk.Label(label="Companion Requests"))

    # --- Tab 2: Threshold Exams (25 / 60 / 120 XP Soft Caps) ---
    exam_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    exam_page.set_border_width(8)
    exam_status_lbl = Gtk.Label(xalign=0.0)
    exam_status_lbl.set_line_wrap(True)
    exam_page.pack_start(exam_status_lbl, False, False, 0)
    exam_scroll = Gtk.ScrolledWindow()
    exam_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    exam_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    exam_scroll.add(exam_box)
    exam_page.pack_start(exam_scroll, True, True, 0)
    nb.append_page(exam_page, Gtk.Label(label="Threshold Exams"))

    # --- Tab 2: Corridor Chronicle & Bonds ---
    chron_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    chron_page.set_border_width(8)
    chron_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    family_btn = Gtk.Button(label="Play Architect Parents Check-In (0 Tokens)")
    chron_refresh_btn = Gtk.Button(label="Refresh")
    chron_top.pack_start(family_btn, False, False, 0)
    chron_top.pack_end(chron_refresh_btn, False, False, 0)
    chron_page.pack_start(chron_top, False, False, 0)

    bonds_frame = Gtk.Frame(label="Cross-Companion Bonds (0 Tokens)")
    bonds_scroll = Gtk.ScrolledWindow()
    bonds_scroll.set_min_content_height(130)
    bonds_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    bonds_box.set_border_width(6)
    bonds_scroll.add(bonds_box)
    bonds_frame.add(bonds_scroll)
    chron_page.pack_start(bonds_frame, False, False, 0)

    chron_frame = Gtk.Frame(label="Recent Corridor Chronicle")
    chron_scroll = Gtk.ScrolledWindow()
    chron_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    chron_box.set_border_width(6)
    chron_scroll.add(chron_box)
    chron_frame.add(chron_scroll)
    chron_page.pack_start(chron_frame, True, True, 0)
    nb.append_page(chron_page, Gtk.Label(label="Corridor Chronicle & Bonds"))

    # --- Tab 3: My Room (Player Sanctuary) ---
    sanc_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    sanc_page.set_border_width(8)
    sanc_now = load_player_sanctuary()
    name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    name_row.pack_start(Gtk.Label(label="Sanctuary Name:"), False, False, 0)
    sanc_name_entry = Gtk.Entry()
    sanc_name_entry.set_text(str(sanc_now.get("room_name") or "My Sanctuary"))
    name_row.pack_start(sanc_name_entry, True, True, 0)
    name_row.pack_start(Gtk.Label(label="Wallpaper:"), False, False, 0)
    sanc_wp_combo = Gtk.ComboBoxText()
    for wp in WALLPAPER_CATALOG:
        sanc_wp_combo.append(wp["id"], wp["label"])
    sanc_wp_combo.set_active_id(str(sanc_now.get("wallpaper") or "cozy_cafe"))
    name_row.pack_start(sanc_wp_combo, False, False, 0)
    sanc_save_btn = Gtk.Button(label="Save")
    name_row.pack_start(sanc_save_btn, False, False, 0)
    sanc_page.pack_start(name_row, False, False, 0)

    gift_frame = Gtk.Frame(label="Earned Gift Shelf (Displayed in My Room Sanctuary)")
    gift_scroll = Gtk.ScrolledWindow()
    gift_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    gift_box.set_border_width(6)
    gift_scroll.add(gift_box)
    gift_frame.add(gift_scroll)
    sanc_page.pack_start(gift_frame, True, True, 0)
    nb.append_page(sanc_page, Gtk.Label(label="My Room Sanctuary"))

    def _clear(box):
        for ch in list(box.get_children()):
            box.remove(ch)

    def _announce(msg: str, mood: str = "happy"):
        status_lbl.set_text(msg)
        if callable(ctx.get("speak_in_bubble")):
            ctx["speak_in_bubble"](msg, mood=mood)

    def _refresh_requests():
        _clear(req_list_box)
        sanc = load_player_sanctuary()
        stats_lbl.set_markup(
            f"<small>Bond: <b>{room_stage.bond_xp} XP</b> · "
            f"Partial check-ins: {sanc.get('partial_checkins', 0)} · "
            f"Gifts unlocked: {len(sanc.get('unlocked_gifts', []))}</small>"
        )
        items = list_commissions(state["app_id"], include_all=show_all_cb.get_active())
        for it in items:
            fr = Gtk.Frame()
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            row.set_border_width(8)
            who = "Any Companion" if it["app_id"] == "*" else get_profile(it["app_id"])["mascot_name"]
            gname = furn_labels.get(it["gift_prop_id"], it["gift_prop_id"].replace("_", " ").title())
            done_tag = "  <span color='#2b8a3e'><b>[Done]</b></span>" if it["completed"] else ""
            hdr = Gtk.Label(xalign=0.0)
            hdr.set_markup(
                f"<b>{GLib.markup_escape_text(it['title'])}</b>  "
                f"<small>({GLib.markup_escape_text(who)})</small>{done_tag}"
            )
            row.pack_start(hdr, False, False, 0)
            step = Gtk.Label(label=it["tiny_step"], xalign=0.0)
            step.set_line_wrap(True)
            row.pack_start(step, False, False, 0)
            foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            rew = Gtk.Label(xalign=0.0)
            rew.set_markup(
                f"<small>Reward: +{it['reward_xp']} XP · Gift: <b>{GLib.markup_escape_text(gname)}</b></small>"
            )
            foot.pack_start(rew, True, True, 0)

            p_btn = Gtk.Button(label=f"Did a Tiny Bit (+{it['partial_xp']} XP)")
            def _on_partial(_b, cid=it["id"]):
                res = complete_commission(cid, app_id=state["app_id"], partial=True)
                if res.get("ok"):
                    prog = room_stage.award_bond_xp(int(res.get("xp_awarded", 0)), reason="commission_partial", enforce_exam_cap=True)
                    if callable(ctx.get("save_voice_decor")):
                        ctx["save_voice_decor"]()
                    msg = res["message"]
                    if prog.get("capped") and prog.get("exam_gate"):
                        msg += f" Reached {prog['exam_gate']['threshold']} XP cap — check the Threshold Exams tab!"
                    _announce(msg, mood="happy")
                    _refresh_all()
            p_btn.connect("clicked", _on_partial)
            foot.pack_start(p_btn, False, False, 0)

            if it["completed"]:
                r_btn = Gtk.Button(label="Re-open")
                def _on_reopen(_b, cid=it["id"]):
                    reset_commission(cid)
                    status_lbl.set_text("Commission re-opened — all earned gifts remain unlocked!")
                    _refresh_all()
                r_btn.connect("clicked", _on_reopen)
                foot.pack_start(r_btn, False, False, 0)
            else:
                c_btn = Gtk.Button(label=f"Complete & Claim Gift (+{it['reward_xp']} XP)")
                c_btn.get_style_context().add_class("suggested-action")
                def _on_complete(_b, cid=it["id"]):
                    res = complete_commission(cid, app_id=state["app_id"], partial=False)
                    if res.get("ok"):
                        msg = res["message"]
                        if res.get("xp_awarded", 0):
                            prog = room_stage.award_bond_xp(int(res["xp_awarded"]), reason="commission_done", enforce_exam_cap=True)
                            if prog.get("capped") and prog.get("exam_gate"):
                                msg += f" Reached {prog['exam_gate']['threshold']} XP cap — check the Threshold Exams tab!"
                        if callable(ctx.get("save_voice_decor")):
                            ctx["save_voice_decor"]()
                        canvas.queue_draw()
                        _announce(msg, mood="happy")
                        _refresh_all()
                c_btn.connect("clicked", _on_complete)
                foot.pack_start(c_btn, False, False, 0)

            row.pack_start(foot, False, False, 0)
            fr.add(row)
            req_list_box.pack_start(fr, False, False, 0)
        theme_open_btn.set_sensitive(is_theme_creator_unlocked())
        req_list_box.show_all()

    def _refresh_exams():
        _clear(exam_box)
        cur_app = state["app_id"]
        mascot_n = get_profile(cur_app)["mascot_name"]
        cap = active_xp_cap_for(cur_app)
        if cap is None:
            sanc = load_player_sanctuary()
            if sanc.get("sandbox_unlock_all"):
                exam_status_lbl.set_markup(f"<b>{GLib.markup_escape_text(mascot_n)}</b> · Bond: <b>{room_stage.bond_xp} XP</b> · <i>Sandbox: Exam caps bypassed.</i>")
            else:
                exam_status_lbl.set_markup(f"<b>{GLib.markup_escape_text(mascot_n)}</b> · Bond: <b>{room_stage.bond_xp} XP</b> · <b>All 3 Exam tiers passed!</b>")
        else:
            ready_txt = " (Exam Ready!)" if room_stage.bond_xp >= int(cap["threshold"]) else ""
            exam_status_lbl.set_markup(
                f"<b>{GLib.markup_escape_text(mascot_n)}</b> · Bond: <b>{room_stage.bond_xp} XP</b> · "
                f"Active soft cap: <b>{cap['threshold']} XP</b>{ready_txt}"
            )
        for ex in list_exams_for_app(cur_app, current_xp=room_stage.bond_xp):
            fr = Gtk.Frame()
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            row.set_border_width(8)
            badge = (
                "<span color='#2b8a3e'><b>[Passed]</b></span>"
                if ex["passed"]
                else ("<span color='#e67700'><b>[Ready]</b></span>" if ex["ready"] else f"<small>Unlocks at {ex['threshold']} XP</small>")
            )
            hdr = Gtk.Label(xalign=0.0)
            hdr.set_markup(
                f"<b>{GLib.markup_escape_text(ex['title'])}</b>  (Cap: {ex['threshold']} XP · +{ex['bonus_xp']} Bonus XP)  {badge}"
            )
            row.pack_start(hdr, False, False, 0)
            desc = Gtk.Label(label=ex["task_text"], xalign=0.0)
            desc.set_line_wrap(True)
            row.pack_start(desc, False, False, 0)
            if ex.get("reward_feature"):
                rl = Gtk.Label(xalign=0.0)
                rl.set_markup(f"<small><b>Bonus Unlock:</b> Figures Theme Studio</small>")
                row.pack_start(rl, False, False, 0)
            foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            rev_btn = Gtk.Button(label="Ask Companion to Review Live")
            def _on_review(_b, e=ex):
                if callable(ctx.get("send_prompt")):
                    ctx["send_prompt"](
                        f"I'm checking in for my {e['title']} ({e['threshold']} XP cap): {e['task_text']} Give me a tiny encouraging tip or review!"
                    )
                    status_lbl.set_text(f"Asked {mascot_n} for a live {e['title']} review!")
            rev_btn.connect("clicked", _on_review)
            foot.pack_start(rev_btn, False, False, 0)
            if not ex["passed"]:
                pass_btn = Gtk.Button(label=f"Pass Exam & Lift Cap (+{ex['bonus_xp']} XP)")
                pass_btn.get_style_context().add_class("suggested-action")
                pass_btn.set_sensitive(bool(ex["ready"]))
                def _on_pass(_b, eid=ex["id"]):
                    res = pass_exam(cur_app, eid)
                    if res.get("ok"):
                        if res.get("bonus_xp", 0):
                            room_stage.award_bond_xp(int(res["bonus_xp"]), reason="exam_pass", enforce_exam_cap=False)
                        if callable(ctx.get("save_voice_decor")):
                            ctx["save_voice_decor"]()
                        canvas.queue_draw()
                        _announce(res["message"], mood="happy")
                        _refresh_all()
                pass_btn.connect("clicked", _on_pass)
                foot.pack_end(pass_btn, False, False, 0)
            row.pack_start(foot, False, False, 0)
            fr.add(row)
            exam_box.pack_start(fr, False, False, 0)
        exam_box.show_all()

    def _refresh_chronicle():
        _clear(bonds_box)
        rels = load_companion_relationships()
        if not rels:
            bonds_box.pack_start(Gtk.Label(label="No shared corridor moments yet — play Game Night, visit a room, or trigger a check-in!", xalign=0.0), False, False, 0)
        else:
            sorted_rels = sorted(rels.values(), key=lambda r: -int(r.get("score", 0) or 0))
            for rec in sorted_rels[:12]:
                na = get_profile(rec.get("a", ""))["mascot_name"]
                nb_n = get_profile(rec.get("b", ""))["mascot_name"]
                vibe = str(rec.get("vibe") or "acquaintances").replace("_", " ")
                counts = (
                    f"games:{rec.get('games_together', 0)} · "
                    f"visits:{rec.get('visits', 0)} · "
                    f"handoffs:{rec.get('handoffs', 0)} · "
                    f"banter:{rec.get('banters', 0)}"
                )
                last_m = str(rec.get("last_moment") or "").strip()
                txt = f"<b>{GLib.markup_escape_text(na)} ↔ {GLib.markup_escape_text(nb_n)}</b> · <i>{GLib.markup_escape_text(vibe)}</i>  <small>({counts})</small>"
                if last_m:
                    txt += f"\n<small>Latest: {GLib.markup_escape_text(last_m[:110])}</small>"
                lbl = Gtk.Label(xalign=0.0)
                lbl.set_line_wrap(True)
                lbl.set_markup(txt)
                bonds_box.pack_start(lbl, False, False, 0)
        bonds_box.show_all()

        _clear(chron_box)
        events = list(reversed(load_corridor_chronicle(limit=35)))
        if not events:
            chron_box.pack_start(Gtk.Label(label="Chronicle is blank and cozy — memories will appear here automatically (0 tokens).", xalign=0.0), False, False, 0)
        else:
            for ev in events:
                ts_short = str(ev.get("ts") or "")[:16].replace("T", " ")
                kind = str(ev.get("kind") or "moment").replace("_", " ").upper()
                summ = str(ev.get("summary") or "")
                lbl = Gtk.Label(xalign=0.0)
                lbl.set_line_wrap(True)
                lbl.set_markup(
                    f"<small><b>[{GLib.markup_escape_text(kind)}]</b> {GLib.markup_escape_text(ts_short)}</small>  "
                    f"{GLib.markup_escape_text(summ)}"
                )
                chron_box.pack_start(lbl, False, False, 0)
        chron_box.show_all()

    def _refresh_sanctuary():
        _clear(gift_box)
        sanc = load_player_sanctuary()
        placed = set(sanc.get("placed_gifts") or ())
        for gid in sanc.get("unlocked_gifts") or ():
            g_lbl = furn_labels.get(gid, gid.replace("_", " ").title())
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            cb = Gtk.CheckButton(label=f"{g_lbl} (in Sanctuary)")
            cb.set_active(gid in placed)
            def _on_toggle(btn, prop_id=gid):
                toggle_sanctuary_gift(prop_id, btn.get_active())
            cb.connect("toggled", _on_toggle)
            row.pack_start(cb, True, True, 0)

            place_btn = Gtk.Button(label=f"Place in {get_profile(state['app_id'])['mascot_name']}'s Room")
            def _on_place(_b, prop_id=gid, label=g_lbl):
                meta = furn_meta.get(prop_id) or {}
                room_stage.enabled = True
                if meta.get("layer") == "fore":
                    if prop_id not in room_stage.pinned_fore_prop_ids:
                        room_stage.pinned_fore_prop_ids.append(prop_id)
                        room_stage.sync_from_decor(room_stage.export_to_decor(), app_id=state["app_id"])
                else:
                    if prop_id not in room_stage.back_decor_ids:
                        room_stage.back_decor_ids.append(prop_id)
                if callable(ctx.get("save_voice_decor")):
                    ctx["save_voice_decor"]()
                canvas.queue_draw()
                status_lbl.set_text(f"Placed '{label}' in {get_profile(state['app_id'])['mascot_name']}'s room!")
            place_btn.connect("clicked", _on_place)
            row.pack_start(place_btn, False, False, 0)
            gift_box.pack_start(row, False, False, 0)
        gift_box.show_all()

    def _refresh_all():
        _refresh_requests()
        _refresh_exams()
        _refresh_chronicle()
        _refresh_sanctuary()

    def _on_sandbox(cb):
        set_sandbox_unlock_all(cb.get_active())
        canvas.queue_draw()
        _refresh_all()
        status_lbl.set_text(
            "Sandbox unlock-all enabled (all furniture, wallpapers, exams & Theme Studio unlocked)."
            if cb.get_active()
            else "Sandbox unlock-all disabled (back to Bond XP, Exams & Commission Gifts)."
        )

    def _on_family_checkin(_b):
        res = run_architect_family_moment()
        for ln in res.get("lines") or ():
            if callable(ctx.get("append_chat")):
                ctx["append_chat"](f"Hallway · {ln['mascot_name']}", ln["text"])
        _refresh_chronicle()
        status_lbl.set_text("Architect Parents checked in on Kami! (0 tokens)")

    def _on_save_sanctuary(_b):
        cur = load_player_sanctuary()
        cur["room_name"] = sanc_name_entry.get_text().strip() or "My Sanctuary"
        cur["wallpaper"] = sanc_wp_combo.get_active_id() or "cozy_cafe"
        save_player_sanctuary(cur)
        status_lbl.set_text(f"Saved Sanctuary '{cur['room_name']}'!")

    show_all_cb.connect("toggled", lambda _c: _refresh_requests())
    sandbox_cb.connect("toggled", _on_sandbox)
    family_btn.connect("clicked", _on_family_checkin)
    chron_refresh_btn.connect("clicked", lambda _b: _refresh_chronicle())
    sanc_save_btn.connect("clicked", _on_save_sanctuary)
    dlg.connect("response", lambda d, _r: d.destroy())

    _refresh_all()
    dlg.show_all()


def open_theme_creator_dialog(ctx: dict) -> None:
    """Kami's unlockable Figures GTK Theme Studio (pickers, radius, optional CSS, live preview & CRUD)."""
    Gtk = ctx["Gtk"]
    state = ctx["state"]
    chat_win = ctx["chat_win"]
    mascot_win = ctx["mascot_win"]
    status_lbl = ctx["status_lbl"]

    parent = chat_win if chat_win.get_visible() else mascot_win
    if not is_theme_creator_unlocked():
        mdlg = Gtk.MessageDialog(
            transient_for=parent,
            flags=0,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.NONE,
            text="Kami's Figures Theme Studio is Locked",
        )
        mdlg.format_secondary_text(
            "Complete Kami's 'Paint Your Own Figures Theme' commission or pass Kami's Tier 1 Exam (25 XP) — "
            "or enable Sandbox: Unlock All inside Commissions — to unlock custom GTK themes!"
        )
        mdlg.add_button("Open Commissions & Exams", 1)
        mdlg.add_button("Close", Gtk.ResponseType.CLOSE)
        resp = mdlg.run()
        mdlg.destroy()
        if resp == 1 and callable(ctx.get("open_commissions")):
            ctx["open_commissions"]()
        return

    from gi.repository import Gdk  # local GTK import keeps headless tests clean

    def _parse_rgba(css_val: str, fallback: str = "#4cc9f0") -> Any:
        rgba = Gdk.RGBA()
        if not rgba.parse(str(css_val or fallback)):
            rgba.parse(fallback)
        return rgba

    def _rgba_to_css(rgba: Any, include_alpha: bool = False) -> str:
        r = max(0, min(255, int(round(rgba.red * 255))))
        g = max(0, min(255, int(round(rgba.green * 255))))
        b = max(0, min(255, int(round(rgba.blue * 255))))
        if include_alpha:
            return f"rgba({r}, {g}, {b}, {round(float(rgba.alpha), 2)})"
        return f"#{r:02x}{g:02x}{b:02x}"

    def _rgba_with_alpha(rgba: Any, alpha: float) -> str:
        r = max(0, min(255, int(round(rgba.red * 255))))
        g = max(0, min(255, int(round(rgba.green * 255))))
        b = max(0, min(255, int(round(rgba.blue * 255))))
        return f"rgba({r}, {g}, {b}, {round(float(alpha), 2)})"

    dlg = Gtk.Dialog(
        title="Kami's Figures Theme Studio",
        transient_for=parent,
        modal=False,
    )
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.set_default_size(560, 480)
    dlg.add_button("Delete Custom", 3)
    dlg.add_button("Live Preview", 2)
    dlg.add_button("Save & Apply", 1)
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)

    area = dlg.get_content_area()
    area.set_border_width(12)
    area.set_spacing(8)

    grid = Gtk.Grid(column_spacing=10, row_spacing=7)
    base_combo = Gtk.ComboBoxText()
    for tid, tlbl in list_themes().items():
        base_combo.append(tid, tlbl)
    base_combo.set_active_id(str(state.get("figures_theme") or "default"))
    grid.attach(Gtk.Label(label="Start From:", xalign=1.0), 0, 0, 1, 1)
    grid.attach(base_combo, 1, 0, 3, 1)

    label_entry = Gtk.Entry()
    label_entry.set_placeholder_text("Cozy Rainy Studio")
    id_entry = Gtk.Entry()
    id_entry.set_placeholder_text("cozy_rainy_studio (auto if blank)")
    grid.attach(Gtk.Label(label="Theme Name:", xalign=1.0), 0, 1, 1, 1)
    grid.attach(label_entry, 1, 1, 1, 1)
    grid.attach(Gtk.Label(label="ID Slug:", xalign=1.0), 2, 1, 1, 1)
    grid.attach(id_entry, 3, 1, 1, 1)

    bg_btn = Gtk.ColorButton()
    bg_btn.set_use_alpha(True)
    surf_btn = Gtk.ColorButton()
    surf_btn.set_use_alpha(True)
    acc_btn = Gtk.ColorButton()
    txt_btn = Gtk.ColorButton()
    grid.attach(Gtk.Label(label="Bubble BG:", xalign=1.0), 0, 2, 1, 1)
    grid.attach(bg_btn, 1, 2, 1, 1)
    grid.attach(Gtk.Label(label="Input Surface:", xalign=1.0), 2, 2, 1, 1)
    grid.attach(surf_btn, 3, 2, 1, 1)
    grid.attach(Gtk.Label(label="Accent:", xalign=1.0), 0, 3, 1, 1)
    grid.attach(acc_btn, 1, 3, 1, 1)
    grid.attach(Gtk.Label(label="Text Color:", xalign=1.0), 2, 3, 1, 1)
    grid.attach(txt_btn, 3, 3, 1, 1)

    radius_spin = Gtk.SpinButton.new_with_range(4, 24, 1)
    radius_spin.set_value(14)
    grid.attach(Gtk.Label(label="Corner Radius:", xalign=1.0), 0, 4, 1, 1)
    grid.attach(radius_spin, 1, 4, 1, 1)
    area.pack_start(grid, False, False, 0)

    css_frame = Gtk.Frame(label="Optional Custom GTK CSS (max 2000 chars)")
    css_scroll = Gtk.ScrolledWindow()
    css_scroll.set_min_content_height(105)
    css_view = Gtk.TextView()
    css_view.set_monospace(True)
    css_scroll.add(css_view)
    css_frame.add(css_scroll)
    area.pack_start(css_frame, True, True, 0)

    info_lbl = Gtk.Label(xalign=0.0)
    info_lbl.set_line_wrap(True)
    area.pack_start(info_lbl, False, False, 0)

    def _load_from_id(tid: str):
        doc = resolve_theme(tid)
        is_cust = is_custom_theme(tid)
        label_entry.set_text(str(doc.get("label") or "") if is_cust else f"{doc.get('label', 'Custom')} Copy")
        id_entry.set_text(tid if is_cust else "")
        bg_btn.set_rgba(_parse_rgba(doc.get("bg", ""), "rgba(20,24,34,0.94)"))
        surf_btn.set_rgba(_parse_rgba(doc.get("surface", ""), "rgba(12,15,22,0.70)"))
        acc_btn.set_rgba(_parse_rgba(doc.get("accent", ""), "#4cc9f0"))
        txt_btn.set_rgba(_parse_rgba(doc.get("text", ""), "#f4f6fa"))
        radius_spin.set_value(int(doc.get("radius", 14) or 14))
        css_view.get_buffer().set_text(str(doc.get("custom_css") or ""))
        dlg.set_response_sensitive(3, is_cust)
        info_lbl.set_text(
            "Editing saved custom theme." if is_cust else "Starting from built-in preset (saving creates a custom JSON copy)."
        )

    def _collect_draft() -> dict:
        acc_rgba = acc_btn.get_rgba()
        buf = css_view.get_buffer()
        s_it, e_it = buf.get_bounds()
        nm = label_entry.get_text().strip() or "My Custom Theme"
        slug = sanitize_theme_id(id_entry.get_text().strip() or nm)
        if slug in THEME_PRESETS:
            slug = sanitize_theme_id(f"{slug}_custom")
        return {
            "id": slug,
            "label": nm,
            "bg": _rgba_to_css(bg_btn.get_rgba(), include_alpha=True),
            "surface": _rgba_to_css(surf_btn.get_rgba(), include_alpha=True),
            "accent": _rgba_to_css(acc_rgba, include_alpha=False),
            "accent_soft": _rgba_with_alpha(acc_rgba, 0.20),
            "accent_border": _rgba_with_alpha(acc_rgba, 0.72),
            "text": _rgba_to_css(txt_btn.get_rgba(), include_alpha=False),
            "radius": int(radius_spin.get_value()),
            "custom_css": buf.get_text(s_it, e_it, False).strip()[:2000],
        }

    def _refresh_base_combo(select_id: str):
        base_combo.remove_all()
        for tid, tlbl in list_themes().items():
            base_combo.append(tid, tlbl)
        base_combo.set_active_id(select_id)

    base_combo.connect("changed", lambda c: _load_from_id(c.get_active_id() or "default") if c.get_active_id() else None)
    _load_from_id(str(state.get("figures_theme") or "default"))

    def _on_resp(_d, rid):
        if rid == 2:
            draft = _collect_draft()
            if callable(ctx.get("apply_theme_doc")):
                ctx["apply_theme_doc"](draft)
            info_lbl.set_text(f"Live previewing '{draft['label']}' (not saved yet).")
        elif rid == 1:
            draft = _collect_draft()
            res = save_custom_theme(draft)
            if res.get("ok"):
                saved_id = res["theme"]["id"]
                if callable(ctx.get("refresh_theme_combo")):
                    ctx["refresh_theme_combo"]()
                if callable(ctx.get("apply_theme")):
                    ctx["apply_theme"](saved_id, persist=True)
                _refresh_base_combo(saved_id)
                dlg.set_response_sensitive(3, True)
                info_lbl.set_text(f"Saved & applied '{res['theme']['label']}' ({res['path']}).")
                status_lbl.set_text(f"Theme saved -> {res['theme']['label']}")
            else:
                info_lbl.set_text(f"Save failed: {res.get('error')}")
        elif rid == 3:
            target = sanitize_theme_id(base_combo.get_active_id() or id_entry.get_text())
            res = delete_custom_theme(target)
            if res.get("ok"):
                if callable(ctx.get("refresh_theme_combo")):
                    ctx["refresh_theme_combo"]()
                if callable(ctx.get("apply_theme")):
                    ctx["apply_theme"]("default", persist=True)
                _refresh_base_combo("default")
                _load_from_id("default")
                status_lbl.set_text(f"Deleted custom theme '{target}'.")
            else:
                info_lbl.set_text(f"Delete failed: {res.get('error')}")
        else:
            dlg.destroy()

    dlg.connect("response", _on_resp)
    dlg.show_all()


def open_jdownloader_dialog(ctx: dict) -> None:
    """Open the local JDownloader 2 Queue, Diagnostics & FolderWatch .crawljob Drop dialog."""
    Gtk = ctx["Gtk"]
    status_lbl = ctx["status_lbl"]
    chat_win = ctx["chat_win"]

    from pathlib import Path
    import subprocess
    from companion.jdownloader_tool import (
        default_jdownloader_download_folder,
        delete_crawljob,
        diagnose_jdownloader_setup,
        extract_supported_urls,
        inspect_jdownloader_queues,
        launch_jdownloader,
        list_crawljobs,
        queue_crawljob,
    )
    from companion.storage_room import ensure_storage_room, get_extra_storage_dirs

    dlg = Gtk.Dialog(title="JDownloader 2 — Queue, Diagnostics & Drop", transient_for=chat_win, flags=0)
    dlg.set_default_size(640, 540)
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)

    content = dlg.get_content_area()
    content.set_spacing(8)
    content.set_border_width(10)

    # 1. Status & Diagnostics header
    diag_frame = Gtk.Frame(label="Status & Diagnostics")
    diag_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
    diag_box.set_border_width(8)
    top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    dir_entry = Gtk.Entry()
    dir_entry.set_placeholder_text("Optional custom JDownloader dir (auto-detects ~/.jd & Flatpak jd2)")
    dir_entry.set_hexpand(True)
    refresh_btn = Gtk.Button(label="Refresh")
    launch_btn = Gtk.Button(label="Launch JDownloader")
    top_row.pack_start(Gtk.Label(label="JD Dir:"), False, False, 0)
    top_row.pack_start(dir_entry, True, True, 0)
    top_row.pack_start(refresh_btn, False, False, 0)
    top_row.pack_start(launch_btn, False, False, 0)

    diag_summary_lbl = Gtk.Label(xalign=0.0)
    diag_summary_lbl.set_line_wrap(True)
    diag_tips_lbl = Gtk.Label(xalign=0.0)
    diag_tips_lbl.set_line_wrap(True)
    diag_box.pack_start(top_row, False, False, 0)
    diag_box.pack_start(diag_summary_lbl, False, False, 0)
    diag_box.pack_start(diag_tips_lbl, False, False, 0)
    diag_frame.add(diag_box)
    content.pack_start(diag_frame, False, False, 0)

    # 2. Paste & Queue Links
    drop_frame = Gtk.Frame(label="Paste & Queue Links (.crawljob or Clipboard)")
    drop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    drop_box.set_border_width(8)

    url_scroll = Gtk.ScrolledWindow()
    url_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    url_scroll.set_min_content_height(88)
    url_view = Gtk.TextView()
    url_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    url_buf = url_view.get_buffer()
    url_scroll.add(url_view)
    drop_box.pack_start(url_scroll, False, False, 0)

    preview_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    preview_btn = Gtk.Button(label="Extract & Preview URLs")
    preview_lbl = Gtk.Label(label="Paste raw links or messy text above.", xalign=0.0)
    preview_lbl.set_line_wrap(True)
    preview_row.pack_start(preview_btn, False, False, 0)
    preview_row.pack_start(preview_lbl, True, True, 0)
    drop_box.pack_start(preview_row, False, False, 0)

    meta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    pkg_entry = Gtk.Entry()
    pkg_entry.set_text("Figures Drop")
    pkg_entry.set_width_chars(16)
    dest_entry = Gtk.Entry()
    dest_entry.set_text(str(default_jdownloader_download_folder()))
    dest_entry.set_hexpand(True)
    browse_btn = Gtk.Button(label="Browse...")
    meta_row.pack_start(Gtk.Label(label="Package:"), False, False, 0)
    meta_row.pack_start(pkg_entry, False, False, 0)
    meta_row.pack_start(Gtk.Label(label="Folder:"), False, False, 0)
    meta_row.pack_start(dest_entry, True, True, 0)
    meta_row.pack_start(browse_btn, False, False, 0)
    drop_box.pack_start(meta_row, False, False, 0)

    flags_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    autostart_cb = Gtk.CheckButton(label="Auto-Start")
    autoconfirm_cb = Gtk.CheckButton(label="Auto-Confirm")
    extract_cb = Gtk.CheckButton(label="Extract Archives")
    flags_row.pack_start(autostart_cb, False, False, 0)
    flags_row.pack_start(autoconfirm_cb, False, False, 0)
    flags_row.pack_start(extract_cb, False, False, 0)
    drop_box.pack_start(flags_row, False, False, 0)

    action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    queue_btn = Gtk.Button(label="Queue .crawljob")
    queue_btn.get_style_context().add_class("suggested-action")
    copy_btn = Gtk.Button(label="Copy Clean Links (Clipboard)")
    action_lbl = Gtk.Label(xalign=0.0)
    action_lbl.set_line_wrap(True)
    action_row.pack_start(queue_btn, False, False, 0)
    action_row.pack_start(copy_btn, False, False, 0)
    action_row.pack_start(action_lbl, True, True, 0)
    drop_box.pack_start(action_row, False, False, 0)
    drop_frame.add(drop_box)
    content.pack_start(drop_frame, False, False, 0)

    # 3. Queues & Pending Jobs Notebook
    nb = Gtk.Notebook()
    queue_scroll = Gtk.ScrolledWindow()
    queue_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    queue_view = Gtk.TextView()
    queue_view.set_editable(False)
    queue_view.set_monospace(True)
    queue_buf = queue_view.get_buffer()
    queue_scroll.add(queue_view)
    nb.append_page(queue_scroll, Gtk.Label(label="Download List & LinkGrabber"))

    jobs_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    jobs_box.set_border_width(8)
    jobs_combo = Gtk.ComboBoxText()
    jobs_info_lbl = Gtk.Label(xalign=0.0)
    jobs_info_lbl.set_line_wrap(True)
    jobs_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    del_job_btn = Gtk.Button(label="Delete Selected Job")
    open_fw_btn = Gtk.Button(label="Open folderwatch/")
    jobs_btn_row.pack_start(del_job_btn, False, False, 0)
    jobs_btn_row.pack_start(open_fw_btn, False, False, 0)
    jobs_box.pack_start(jobs_combo, False, False, 0)
    jobs_box.pack_start(jobs_info_lbl, False, False, 0)
    jobs_box.pack_start(jobs_btn_row, False, False, 0)
    nb.append_page(jobs_box, Gtk.Label(label="FolderWatch Jobs"))
    content.pack_start(nb, True, True, 0)

    def _cur_dir_opt():
        val = dir_entry.get_text().strip()
        return val or None

    def _get_raw_paste() -> str:
        s_it, e_it = url_buf.get_bounds()
        return url_buf.get_text(s_it, e_it, False)

    def _refresh_all(*_a):
        eff = _cur_dir_opt()
        diag = diagnose_jdownloader_setup(jd_dir=eff)
        jd_dir_txt = diag.get("jd_dir") or "(not found)"
        fw_txt = "installed" if diag.get("folderwatch_jar") else "missing"
        run_txt = "running" if diag.get("running") else "stopped"
        diag_summary_lbl.set_text(
            f"Dir: {jd_dir_txt} | Status: {run_txt} | Launcher: {diag.get('launch_method')} | FolderWatch: {fw_txt}"
        )
        tips = diag.get("fix_tips") or []
        diag_tips_lbl.set_text(" • ".join(tips[:2]) if tips else "Ready for automatic .crawljob FolderWatch drops.")

        q_res = inspect_jdownloader_queues(jd_dir=eff, max_packages=25)
        if not q_res.get("ok"):
            queue_buf.set_text(str(q_res.get("error") or "Unable to inspect queues."))
        else:
            lines = []
            for label_sec, sec in (("DOWNLOAD LIST", q_res.get("downloads") or {}), ("LINKGRABBER", q_res.get("linkgrabber") or {})):
                lines.append(f"=== {label_sec} ({sec.get('total_packages', 0)} pkg / {sec.get('total_links', 0)} links) ===")
                pkgs = sec.get("packages") or []
                if not pkgs:
                    lines.append("  (empty)")
                for pkg in pkgs:
                    en = "on" if pkg.get("enabled", True) else "off"
                    lines.append(f"  [{en}] {pkg.get('name')} ({pkg.get('link_count', 0)} link(s)) -> {pkg.get('download_folder') or '-'}")
                    for ln in (pkg.get("sample_links") or ())[:3]:
                        lines.append(f"       - {ln.get('name') or '(link)'} [{ln.get('host') or '?'}]")
                lines.append("")
            queue_buf.set_text("\n".join(lines).strip())

        j_res = list_crawljobs(jd_dir=eff)
        jobs_combo.remove_all()
        if j_res.get("ok"):
            jobs = j_res.get("jobs") or []
            for jb in jobs:
                jobs_combo.append(jb["name"], f"{jb['name']} ({jb['size']} B)")
            if jobs:
                jobs_combo.set_active(0)
            jobs_info_lbl.set_text(f"{len(jobs)} pending file(s) in {j_res.get('folderwatch_dir')}")
        else:
            jobs_info_lbl.set_text(str(j_res.get("error") or "folderwatch/ unavailable."))

    def _on_preview(_b):
        res = extract_supported_urls(_get_raw_paste())
        msg = f"Valid URLs: {res['count']} | Rejected: {len(res['rejected'])}"
        if res["warnings"]:
            msg += f" — {res['warnings'][0]}"
        preview_lbl.set_text(msg)

    def _on_browse(_b):
        fc = Gtk.FileChooserDialog(
            title="Choose Download Folder",
            parent=dlg,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        fc.add_button("Cancel", Gtk.ResponseType.CANCEL)
        fc.add_button("Select", Gtk.ResponseType.OK)
        if fc.run() == Gtk.ResponseType.OK:
            chosen = fc.get_filename()
            if chosen:
                dest_entry.set_text(chosen)
        fc.destroy()

    def _on_queue(_b):
        ext = extract_supported_urls(_get_raw_paste())
        preview_lbl.set_text(f"Valid URLs: {ext['count']} | Rejected: {len(ext['rejected'])}")
        if not ext["urls"]:
            action_lbl.set_text("No supported URLs to queue.")
            return
        cfg_now = ctx.get("cfg") or {}
        st_root = ensure_storage_room(config=cfg_now).resolve()
        allowed_roots = [st_root, *get_extra_storage_dirs(config=cfg_now)]
        res = queue_crawljob(
            urls=ext["urls"],
            package_name=pkg_entry.get_text().strip() or "Figures Drop",
            download_folder=dest_entry.get_text().strip(),
            auto_start=autostart_cb.get_active(),
            auto_confirm=autoconfirm_cb.get_active(),
            extract_after=extract_cb.get_active(),
            jd_dir=_cur_dir_opt(),
            allowed_roots=allowed_roots,
        )
        if res.get("ok"):
            action_lbl.set_text(f"Queued {res['url_count']} link(s) -> {Path(res['crawljob_path']).name}")
            status_lbl.set_text(res.get("note") or "Queued .crawljob.")
            _refresh_all()
        else:
            action_lbl.set_text(str(res.get("error") or "Queue failed."))

    def _on_copy_clean(_b):
        ext = extract_supported_urls(_get_raw_paste())
        if not ext["urls"]:
            action_lbl.set_text("Nothing valid to copy.")
            return
        try:
            from gi.repository import Gdk

            clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            clip.set_text("\n".join(ext["urls"]), -1)
            action_lbl.set_text(f"Copied {len(ext['urls'])} clean link(s) to clipboard (JD2 Clipboard Observer).")
        except Exception as exc:
            action_lbl.set_text(f"Clipboard copy failed: {exc}")

    def _on_launch(_b):
        res = launch_jdownloader(jd_dir=_cur_dir_opt())
        if res.get("ok"):
            action_lbl.set_text(f"Launched JDownloader ({res.get('method')}).")
            status_lbl.set_text(f"Launched JDownloader via {res.get('method')}.")
        else:
            action_lbl.set_text(str(res.get("error") or "Launch failed."))

    def _on_del_job(_b):
        jname = str(jobs_combo.get_active_id() or "").strip()
        if not jname:
            return
        res = delete_crawljob(jname, jd_dir=_cur_dir_opt())
        if res.get("ok"):
            status_lbl.set_text(f"Deleted crawljob: {jname}")
            _refresh_all()
        else:
            jobs_info_lbl.set_text(str(res.get("error") or "Delete failed."))

    def _on_open_fw(_b):
        j_res = list_crawljobs(jd_dir=_cur_dir_opt())
        fw_path = str(j_res.get("folderwatch_dir") or "")
        if fw_path:
            Path(fw_path).mkdir(parents=True, exist_ok=True)
            try:
                subprocess.Popen(["xdg-open", fw_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass

    refresh_btn.connect("clicked", _refresh_all)
    launch_btn.connect("clicked", _on_launch)
    preview_btn.connect("clicked", _on_preview)
    browse_btn.connect("clicked", _on_browse)
    queue_btn.connect("clicked", _on_queue)
    copy_btn.connect("clicked", _on_copy_clean)
    del_job_btn.connect("clicked", _on_del_job)
    open_fw_btn.connect("clicked", _on_open_fw)
    dlg.connect("response", lambda d, _r: d.destroy())

    _refresh_all()
    dlg.show_all()
