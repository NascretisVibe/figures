"""Extracted Companion Studio & Visual Sprite Maker dialog with Align-All & Live Preview Strip."""

from __future__ import annotations

from pathlib import Path

from ai_lab.pngtuber import ACCESSORY_CATALOG, DISPLAY_MODES, MOTION_STYLES, SPRITE_FX_CATALOG
from companion.pack_manager import export_companion_pack
from companion.profiles import list_profile_ids
from companion.studio import (
    EDITABLE_FILES as STUDIO_EDITABLE_FILES,
    STANDARD_SPRITE_STATES as STUDIO_SPRITE_STATES,
    attach_companion_mesh,
    auto_align_all_sprites_to_idle,
    auto_align_sprite_to_idle,
    create_handcrafted_companion,
    import_companion_sprite,
    inspect_companion_sprites,
    list_managed_companions,
    load_companion_file,
    save_companion_file,
    set_companion_enabled,
    update_companion_character_meta,
    validate_companion,
)


def open_companion_studio_dialog(ctx: dict) -> None:
    Gtk = ctx["Gtk"]
    GLib = ctx["GLib"]
    GdkPixbuf = ctx["GdkPixbuf"]
    cfg = ctx["cfg"]
    state = ctx["state"]
    chat_win = ctx["chat_win"]
    canvas = ctx["canvas"]
    save_config = ctx["save_config"]

    dlg = Gtk.Dialog(
        title="Companion Studio & Manager",
        transient_for=chat_win,
        flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
    )
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.set_default_size(780, 560)
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)
    area = dlg.get_content_area()
    area.set_spacing(8)
    area.set_border_width(10)
    dlg_status = Gtk.Label(
        label="Manage, hand-craft, edit, align, and preview companions (zero AI calls required).",
        xalign=0.0,
    )
    dlg_status.set_line_wrap(True)
    nb = Gtk.Notebook()

    # Tab 1: Manager
    m_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    m_box.set_border_width(8)
    mgr_list = Gtk.ListBox()
    mgr_scroll = Gtk.ScrolledWindow()
    mgr_scroll.set_vexpand(True)
    mgr_scroll.add(mgr_list)
    m_box.pack_start(mgr_scroll, True, True, 0)

    def _refresh_manager():
        for ch in list(mgr_list.get_children()):
            mgr_list.remove(ch)
        items = list_managed_companions(
            base_only=bool(state.get("base_only")),
            disabled_ids=cfg.get("disabled_companions") or [],
        )
        for item in items:
            row = Gtk.ListBoxRow()
            hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            tags = [item["source"]]
            if item["has_rig"]:
                tags.append("rig")
            if item["has_custom_engine"]:
                tags.append("engine")
            if not item["has_sprites"]:
                tags.append("placeholder")
            lbl = Gtk.Label(
                label=f"{item['mascot_name']} ({item['app_id']})  [{', '.join(tags)}] · mode={item['display_mode']}",
                xalign=0.0,
            )
            lbl.set_hexpand(True)
            hb.pack_start(lbl, True, True, 0)
            if item["app_id"] != "pepako_puppet":
                en_cb = Gtk.CheckButton(label="Enabled")
                en_cb.set_active(bool(item["enabled"]))

                def _on_en_toggled(cb, aid=item["app_id"]):
                    res = set_companion_enabled(aid, cb.get_active(), cfg=cfg)
                    if res.get("ok"):
                        try:
                            save_config(cfg)
                        except Exception:
                            pass
                        ctx["populate_app_combo"](state["app_id"])
                        dlg_status.set_text(f"{aid}: {'enabled' if cb.get_active() else 'disabled'}.")
                    else:
                        dlg_status.set_text(str(res.get("error") or "Toggle failed."))

                en_cb.connect("toggled", _on_en_toggled)
                hb.pack_start(en_cb, False, False, 0)
            val_b = Gtk.Button(label="Validate")
            val_b.connect("clicked", lambda _b, aid=item["app_id"]: dlg_status.set_text(validate_companion(aid)["summary"]))
            use_b = Gtk.Button(label="Switch")
            use_b.connect("clicked", lambda _b, aid=item["app_id"]: ctx["switch_app"](aid, sync_combo=True))
            hb.pack_start(val_b, False, False, 0)
            hb.pack_start(use_b, False, False, 0)
            row.add(hb)
            mgr_list.add(row)
        mgr_list.show_all()

    _refresh_manager()
    nb.append_page(m_box, Gtk.Label(label="Manager"))

    # Tab 2: Create by Hand
    c_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    c_box.set_border_width(8)
    id_entry = Gtk.Entry()
    id_entry.set_placeholder_text("app_id (e.g. godot, blender, libtas, my_bot)")
    name_entry = Gtk.Entry()
    name_entry.set_placeholder_text("Mascot name (e.g. Gearhead)")
    disp_entry = Gtk.Entry()
    disp_entry.set_placeholder_text("Display label (optional, e.g. Godot 4)")
    pats_entry = Gtk.Entry()
    pats_entry.set_placeholder_text("Process patterns comma-separated (optional, e.g. godot,godot4)")
    dm_combo = Gtk.ComboBoxText()
    for did, dlbl in DISPLAY_MODES.items():
        dm_combo.append(did, dlbl)
    dm_combo.set_active_id("placeholder")
    acc_combo = Gtk.ComboBoxText()
    for aid, albl in ACCESSORY_CATALOG.items():
        acc_combo.append(aid, albl)
    acc_combo.set_active_id("hardhat")
    eng_cb = Gtk.CheckButton(label="Include starter custom sprite_engine.py")
    mini_cb = Gtk.CheckButton(label="Include starter mini_app.json")
    mini_cb.set_active(True)
    inter_cb = Gtk.CheckButton(label="Include starter interactions.json")
    inter_cb.set_active(True)
    create_btn = Gtk.Button(label="Create Companion Pack & Room")
    for lbl_txt, widget in (
        ("App ID:", id_entry),
        ("Mascot Name:", name_entry),
        ("Display Name:", disp_entry),
        ("Process Patterns:", pats_entry),
        ("Display Mode:", dm_combo),
        ("Hat / Mask:", acc_combo),
    ):
        r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        l = Gtk.Label(label=lbl_txt, xalign=0.0)
        l.set_width_chars(16)
        r.pack_start(l, False, False, 0)
        r.pack_start(widget, True, True, 0)
        c_box.pack_start(r, False, False, 0)
    for cb_w in (eng_cb, mini_cb, inter_cb, create_btn):
        c_box.pack_start(cb_w, False, False, 0)

    def _on_create(_b):
        raw_id = id_entry.get_text().strip()
        raw_name = name_entry.get_text().strip()
        if not raw_id:
            dlg_status.set_text("Enter an app_id first.")
            return
        pats = [p.strip() for p in pats_entry.get_text().split(",") if p.strip()]
        res = create_handcrafted_companion(
            app_id=raw_id,
            mascot_name=raw_name or raw_id.replace("_", " ").title(),
            display_name=disp_entry.get_text().strip(),
            process_patterns=pats,
            display_mode=dm_combo.get_active_id() or "placeholder",
            accessory_id=acc_combo.get_active_id() or "",
            include_custom_engine=eng_cb.get_active(),
            include_mini_app=mini_cb.get_active(),
            include_interactions=inter_cb.get_active(),
        )
        if res.get("ok"):
            ctx["populate_app_combo"](res["app_id"])
            _refresh_manager()
            _refresh_editor_apps(res["app_id"])
            ctx["switch_app"](res["app_id"], sync_combo=True)
            dlg_status.set_text(f"Created '{res['app_id']}' ({len(res['files'])} files) in {res['pack_dir']}")
        else:
            dlg_status.set_text(str(res.get("error") or "Create failed."))

    create_btn.connect("clicked", _on_create)
    nb.append_page(c_box, Gtk.Label(label="Create by Hand"))

    # Tab 3: Hand Editor
    e_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    e_box.set_border_width(8)
    top_ed = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    ed_app_combo = Gtk.ComboBoxText()
    ed_file_combo = Gtk.ComboBoxText()
    for fn in STUDIO_EDITABLE_FILES:
        ed_file_combo.append(fn, fn)
    ed_file_combo.set_active_id("mini_app.json")
    ed_load_btn = Gtk.Button(label="Load")
    ed_save_btn = Gtk.Button(label="Save")
    ed_val_btn = Gtk.Button(label="Validate")
    for w in (ed_app_combo, ed_file_combo, ed_load_btn, ed_save_btn, ed_val_btn):
        top_ed.pack_start(w, w is ed_app_combo, w is ed_app_combo, 0)
    e_box.pack_start(top_ed, False, False, 0)
    ed_buf = Gtk.TextBuffer()
    ed_view = Gtk.TextView(buffer=ed_buf)
    ed_view.set_monospace(True)
    ed_scroll = Gtk.ScrolledWindow()
    ed_scroll.set_vexpand(True)
    ed_scroll.add(ed_view)
    e_box.pack_start(ed_scroll, True, True, 0)

    def _refresh_editor_apps(select_id=None):
        ed_app_combo.remove_all()
        for pid in list_profile_ids(base_only=bool(state.get("base_only"))):
            ed_app_combo.append(pid, pid)
        ed_app_combo.set_active_id(select_id or state["app_id"])

    def _load_editor_file(_w=None):
        aid = ed_app_combo.get_active_id() or state["app_id"]
        fn = ed_file_combo.get_active_id() or "mini_app.json"
        res = load_companion_file(aid, fn)
        ed_buf.set_text(res.get("content") or "")
        dlg_status.set_text(f"{'Loaded' if res.get('exists') else 'New file'}: {res.get('path')}")

    def _save_editor_file(_b=None):
        aid = ed_app_combo.get_active_id() or state["app_id"]
        fn = ed_file_combo.get_active_id() or "mini_app.json"
        start, end = ed_buf.get_bounds()
        txt = ed_buf.get_text(start, end, True)
        res = save_companion_file(aid, fn, txt)
        if res.get("ok"):
            ctx["refresh_mini_app_bar"]()
            if aid == state["app_id"]:
                ctx["sync_voice_ui_from_room"](aid)
                ctx["refresh_mascot_visibility"]()
            dlg_status.set_text(f"Saved {fn} ({res['bytes']} bytes) -> {res['path']}")
        else:
            dlg_status.set_text(str(res.get("error") or "Save failed."))

    _refresh_editor_apps(state["app_id"])
    ed_load_btn.connect("clicked", _load_editor_file)
    ed_save_btn.connect("clicked", _save_editor_file)
    ed_val_btn.connect(
        "clicked",
        lambda _b: dlg_status.set_text(validate_companion(ed_app_combo.get_active_id() or state["app_id"])["summary"]),
    )
    _load_editor_file()
    nb.append_page(e_box, Gtk.Label(label="Hand Editor"))

    # Tab 4: Visual Sprite Maker + Align All + Live Preview Strip
    v_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    v_box.set_border_width(8)
    v_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    vis_app_combo = Gtk.ComboBoxText()
    for pid in list_profile_ids(base_only=bool(state.get("base_only"))):
        vis_app_combo.append(pid, pid)
    vis_app_combo.set_active_id(state["app_id"])
    vis_state_combo = Gtk.ComboBoxText()
    for st_key in STUDIO_SPRITE_STATES:
        vis_state_combo.append(st_key, st_key)
    vis_state_combo.set_active_id("idle")
    vis_onion_cb = Gtk.CheckButton(label="Onion-Skin idle")
    vis_blink_cb = Gtk.CheckButton(label="Preview Blink/Talk")
    for w in (vis_app_combo, vis_state_combo, vis_onion_cb, vis_blink_cb):
        v_top.pack_start(w, w is vis_app_combo, w is vis_app_combo, 0)
    v_box.pack_start(v_top, False, False, 0)

    v_main = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    v_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    vis_preview = Gtk.Image()
    vis_preview.set_size_request(220, 220)
    vis_dim_lbl = Gtk.Label(label="No sprite loaded", xalign=0.5)
    vis_dim_lbl.set_line_wrap(True)
    v_left.pack_start(vis_preview, False, False, 0)
    v_left.pack_start(vis_dim_lbl, False, False, 0)
    v_main.pack_start(v_left, False, False, 0)

    v_right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    vis_norm_cb = Gtk.CheckButton(label="Normalize imported sprite to 512×512 (bottom-aligned)")
    vis_norm_cb.set_active(True)
    vis_imp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    vis_replace_btn = Gtk.Button(label="Replace State...")
    vis_align_btn = Gtk.Button(label="Align State to Idle")
    vis_align_all_btn = Gtk.Button(label="Align All States to Idle")
    vis_align_all_btn.set_tooltip_text("Scales every state's body core to match idle.png (ignoring floating ?, !, Zzz emotes)")
    vis_imp_row.pack_start(vis_replace_btn, True, True, 0)
    vis_imp_row.pack_start(vis_align_btn, True, True, 0)
    vis_imp_row.pack_start(vis_align_all_btn, True, True, 0)
    v_right.pack_start(vis_norm_cb, False, False, 0)
    v_right.pack_start(vis_imp_row, False, False, 0)

    vis_eng_combo = Gtk.ComboBoxText()
    vis_eng_combo.append("", "(Default / Auto)")
    for mid, mlbl in MOTION_STYLES.items():
        vis_eng_combo.append(mid, mlbl)
    vis_size_spin = Gtk.SpinButton.new_with_range(96, 480, 10)
    vis_size_spin.set_value(220)
    vis_credits_entry = Gtk.Entry()
    vis_credits_entry.set_placeholder_text("Artist / source credits (optional)")
    for lbl_txt, widget in (
        ("Motion Engine:", vis_eng_combo),
        ("Display Size (px):", vis_size_spin),
        ("Credits:", vis_credits_entry),
    ):
        rr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ll = Gtk.Label(label=lbl_txt, xalign=0.0)
        ll.set_width_chars(16)
        rr.pack_start(ll, False, False, 0)
        rr.pack_start(widget, True, True, 0)
        v_right.pack_start(rr, False, False, 0)

    vis_mesh_btn = Gtk.Button(label="Attach 3D Mesh (.glb/.obj)...")
    vis_save_meta_btn = Gtk.Button(label="Save Metadata & Reload Mascot")
    vis_export_btn = Gtk.Button(label="Export .companionpack.zip...")
    vis_act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    vis_act_row.pack_start(vis_save_meta_btn, True, True, 0)
    vis_act_row.pack_start(vis_export_btn, True, True, 0)
    v_right.pack_start(vis_mesh_btn, False, False, 0)
    v_right.pack_start(vis_act_row, False, False, 0)

    # Quick Live Preview Strip (test FX, Motion, and Voice without closing Studio)
    pv_frame = Gtk.Frame(label="Live Mascot Preview Strip")
    pv_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    pv_row.set_border_width(6)
    pv_fx_combo = Gtk.ComboBoxText()
    for fid, flbl in SPRITE_FX_CATALOG.items():
        pv_fx_combo.append(fid, flbl)
    pv_fx_combo.set_active_id(str(state.get("sprite_fx") or "none"))
    pv_mot_combo = Gtk.ComboBoxText()
    for mid, mlbl in MOTION_STYLES.items():
        pv_mot_combo.append(mid, mlbl)
    pv_mot_combo.set_active_id(str(state.get("motion_style") or "smooth"))
    pv_voice_btn = Gtk.Button(label="Test Voice")
    pv_fx_combo.connect("changed", lambda c: ctx["set_sprite_fx"](c.get_active_id() or "none"))
    pv_mot_combo.connect("changed", lambda c: ctx["set_motion_style"](c.get_active_id() or "smooth"))
    pv_voice_btn.connect("clicked", lambda _b: ctx["test_voice"]())
    pv_row.pack_start(pv_fx_combo, True, True, 0)
    pv_row.pack_start(pv_mot_combo, True, True, 0)
    pv_row.pack_start(pv_voice_btn, False, False, 0)
    pv_frame.add(pv_row)
    v_right.pack_start(pv_frame, False, False, 4)

    v_main.pack_start(v_right, True, True, 0)
    v_box.pack_start(v_main, True, True, 0)

    vis_state = {"timer_id": 0, "cycle_idx": 0}

    def _make_checkerboard(sz=220, tile=16):
        from PIL import Image as _PILImage

        im = _PILImage.new("RGBA", (sz, sz), (218, 222, 228, 255))
        px = im.load()
        for yy in range(sz):
            for xx in range(sz):
                if ((xx // tile) + (yy // tile)) % 2 == 1:
                    px[xx, yy] = (186, 192, 200, 255)
        return im

    _checker_base = _make_checkerboard(220, 16)

    def _pil_to_pixbuf(pil_img):
        raw = pil_img.convert("RGBA").tobytes()
        return GdkPixbuf.Pixbuf.new_from_bytes(
            GLib.Bytes.new(raw),
            GdkPixbuf.Colorspace.RGB,
            True,
            8,
            pil_img.width,
            pil_img.height,
            pil_img.width * 4,
        )

    def _refresh_vis_preview(override_state=None):
        from PIL import Image as _PILImage

        aid = vis_app_combo.get_active_id() or state["app_id"]
        st_k = override_state or vis_state_combo.get_active_id() or "idle"
        info = inspect_companion_sprites(aid)
        st_info = (info.get("states") or {}).get(st_k) or {}
        idle_info = (info.get("states") or {}).get("idle") or {}
        comp = _checker_base.copy()
        if vis_onion_cb.get_active() and st_k != "idle" and idle_info.get("exists"):
            try:
                with _PILImage.open(idle_info["path"]) as im_idle:
                    oi = im_idle.convert("RGBA").resize((220, 220), _PILImage.Resampling.LANCZOS)
                    oi.putalpha(oi.getchannel("A").point(lambda v: int(v * 0.45)))
                    comp.alpha_composite(oi)
            except Exception:
                pass
        if st_info.get("exists"):
            try:
                with _PILImage.open(st_info["path"]) as im_st:
                    fg = im_st.convert("RGBA").resize((220, 220), _PILImage.Resampling.LANCZOS)
                    comp.alpha_composite(fg)
                bb = st_info.get("bbox")
                vis_dim_lbl.set_text(
                    f"{st_k}.png · {st_info['width']}×{st_info['height']}" + (f" · bbox={bb}" if bb else "")
                )
            except Exception:
                vis_dim_lbl.set_text(f"{st_k}.png (unreadable)")
        else:
            vis_dim_lbl.set_text(f"{st_k}.png missing (click Replace State...)")
        vis_preview.set_from_pixbuf(_pil_to_pixbuf(comp))

    def _load_vis_meta(_w=None):
        aid = vis_app_combo.get_active_id() or state["app_id"]
        info = inspect_companion_sprites(aid)
        vis_eng_combo.set_active_id(info.get("sprite_engine") or "")
        ds = info.get("display_size") or [220, 220]
        vis_size_spin.set_value(int(ds[0]))
        vis_credits_entry.set_text(info.get("credits") or "")
        _refresh_vis_preview()

    def _vis_cycle_tick():
        seq = ("idle", "blink", "idle", "talk")
        st_now = seq[vis_state["cycle_idx"] % len(seq)]
        vis_state["cycle_idx"] += 1
        _refresh_vis_preview(override_state=st_now)
        return True

    def _on_vis_blink_toggled(cb):
        if vis_state["timer_id"]:
            GLib.source_remove(vis_state["timer_id"])
            vis_state["timer_id"] = 0
        if cb.get_active():
            vis_state["cycle_idx"] = 0
            vis_state["timer_id"] = GLib.timeout_add(400, _vis_cycle_tick)
        else:
            _refresh_vis_preview()

    def _on_vis_replace(_b):
        aid = vis_app_combo.get_active_id() or state["app_id"]
        st_k = vis_state_combo.get_active_id() or "idle"
        fc = Gtk.FileChooserDialog(
            title=f"Choose image for {aid}/{st_k}.png",
            transient_for=dlg,
            action=Gtk.FileChooserAction.OPEN,
        )
        fc.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name("Images (PNG, JPG, WebP)")
        for pat in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
            flt.add_pattern(pat)
        fc.add_filter(flt)
        if fc.run() == Gtk.ResponseType.OK:
            res = import_companion_sprite(aid, st_k, fc.get_filename(), normalize_512=vis_norm_cb.get_active(), bottom_align=True)
            if res.get("ok"):
                _refresh_vis_preview()
                dlg_status.set_text(f"Imported {aid}/{st_k}.png ({res['width']}×{res['height']})")
            else:
                dlg_status.set_text(str(res.get("error") or "Import failed."))
        fc.destroy()

    def _on_vis_align(_b):
        aid = vis_app_combo.get_active_id() or state["app_id"]
        st_k = vis_state_combo.get_active_id() or "blink"
        res = auto_align_sprite_to_idle(aid, st_k)
        if res.get("ok"):
            _refresh_vis_preview()
            dlg_status.set_text(f"Aligned {st_k}.png to idle.png (scale={res['scale']})")
        else:
            dlg_status.set_text(str(res.get("error") or "Align failed."))

    def _on_vis_align_all(_b):
        aid = vis_app_combo.get_active_id() or state["app_id"]
        res = auto_align_all_sprites_to_idle(aid, ignore_emotes=True)
        if res.get("ok"):
            _refresh_vis_preview()
            if aid == state["app_id"]:
                ctx["reload_current_sprites"]()
            cnt = len(res.get("aligned") or ())
            dlg_status.set_text(f"Aligned {cnt} state(s) for '{aid}' to idle body core (emotes ignored)!")
        else:
            dlg_status.set_text(str(res.get("error") or "Align-all failed."))

    def _on_vis_attach_mesh(_b):
        aid = vis_app_combo.get_active_id() or state["app_id"]
        fc = Gtk.FileChooserDialog(
            title=f"Attach 3D mesh for {aid}",
            transient_for=dlg,
            action=Gtk.FileChooserAction.OPEN,
        )
        fc.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name("3D Meshes (.glb, .obj)")
        flt.add_pattern("*.glb")
        flt.add_pattern("*.obj")
        fc.add_filter(flt)
        if fc.run() == Gtk.ResponseType.OK:
            res = attach_companion_mesh(aid, fc.get_filename(), compact_glb=True)
            if res.get("ok"):
                dlg_status.set_text(f"Attached {res['model_file']} ({res['bytes'] // 1024} KB) to {aid}.")
            else:
                dlg_status.set_text(str(res.get("error") or "Mesh attach failed."))
        fc.destroy()

    def _on_vis_save_meta(_b):
        aid = vis_app_combo.get_active_id() or state["app_id"]
        res = update_companion_character_meta(
            aid,
            sprite_engine=vis_eng_combo.get_active_id() or "",
            display_size=int(vis_size_spin.get_value()),
            credits=vis_credits_entry.get_text().strip(),
        )
        if res.get("ok"):
            if aid == state["app_id"]:
                ctx["switch_app"](aid, sync_combo=True)
            dlg_status.set_text(f"Saved character.json metadata for '{aid}'.")
        else:
            dlg_status.set_text(str(res.get("error") or "Save failed."))

    def _on_vis_export_pack(_b):
        aid = vis_app_combo.get_active_id() or state["app_id"]
        fc = Gtk.FileChooserDialog(
            title=f"Export {aid}.companionpack.zip",
            transient_for=dlg,
            action=Gtk.FileChooserAction.SAVE,
        )
        fc.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
        fc.set_current_name(f"{aid}.companionpack.zip")
        if fc.run() == Gtk.ResponseType.OK:
            try:
                out_p = export_companion_pack([aid], Path(fc.get_filename()))
                dlg_status.set_text(f"Exported pack -> {out_p.get('path') or fc.get_filename()}")
            except Exception as exc:
                dlg_status.set_text(f"Export failed: {exc}")
        fc.destroy()

    vis_app_combo.connect("changed", _load_vis_meta)
    vis_state_combo.connect("changed", lambda _w: _refresh_vis_preview())
    vis_onion_cb.connect("toggled", lambda _w: _refresh_vis_preview())
    vis_blink_cb.connect("toggled", _on_vis_blink_toggled)
    vis_replace_btn.connect("clicked", _on_vis_replace)
    vis_align_btn.connect("clicked", _on_vis_align)
    vis_align_all_btn.connect("clicked", _on_vis_align_all)
    vis_mesh_btn.connect("clicked", _on_vis_attach_mesh)
    vis_save_meta_btn.connect("clicked", _on_vis_save_meta)
    vis_export_btn.connect("clicked", _on_vis_export_pack)
    _load_vis_meta()
    nb.append_page(v_box, Gtk.Label(label="Visual Sprite Maker"))

    def _cleanup_studio_dlg(d, _r):
        if vis_state["timer_id"]:
            GLib.source_remove(vis_state["timer_id"])
            vis_state["timer_id"] = 0
        d.destroy()

    area.pack_start(nb, True, True, 0)
    area.pack_start(dlg_status, False, False, 0)
    dlg.connect("response", _cleanup_studio_dlg)
    dlg.show_all()
