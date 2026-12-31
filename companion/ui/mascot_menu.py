"""Streamlined mascot right-click context menu with 1-click Quick Look presets."""

from __future__ import annotations

from ai_lab.pngtuber import (
    ACCESSORY_CATALOG,
    DISPLAY_MODES,
    MOTION_STYLES,
    SPRITE_FX_CATALOG,
    STAGE_FRAMES,
    load_character_pack,
    slice_sprite_into_paper_doll,
)
from companion.bridge_setup import inspect_bridge_setup
from companion.practice import get_practice_mode, get_practice_mode_label
from companion.profiles import (
    COMPANION_MODES,
    get_companion_siblings,
    get_companion_variants,
    get_profile,
    group_profile_ids,
    is_variant_companion,
    list_character_styles,
    list_mode_ids,
    list_profile_ids,
)
from companion.rooms import load_room_decor, save_room_decor
from companion.speech import VOICE_MODE_LABELS, VOICE_MODES

QUICK_LOOK_PRESETS = (
    ("clean_default", "Clean Default", "none", "smooth"),
    ("comic_bounce", "Comic Bounce", "none", "comic_squash"),
    ("pen_sketch", "Pen & Ink Sketch", "pen_sketch", "smooth"),
    ("pixel_flipbook", "Pixel Dither + Flipbook", "posterize_dither", "flipbook_cel"),
    ("crt_datamosh", "CRT Datamosh", "datamosh_glitch", "smooth"),
    ("verlet_scarf", "Verlet Scarf Physics", "none", "verlet_ribbon"),
)


def visible_workshop_features(
    app_id: str,
    ui_mode: str = "clean",
    room_enabled: bool = False,
    has_bridge: bool = False,
) -> dict:
    """Return visibility flags so Workshops & Rooms stays lean per companion (Kami keeps all)."""
    clean_app = str(app_id or "").strip().lower()
    is_kami = clean_app == "pepako_puppet"
    is_ws = str(ui_mode or "clean").strip().lower() == "workshop"
    return {
        "show_room_design": bool(room_enabled or is_kami or is_ws),
        "show_step_out": bool(room_enabled or is_kami or is_ws),
        "show_bridge_setup": bool(has_bridge or is_kami or is_ws),
        "show_jdownloader": bool(
            clean_app in ("firefox", "steam", "video_player", "cachyos", "pepako_puppet") or is_ws
        ),
        "show_peer_hub": bool(
            clean_app in ("github_copilot", "pepako_puppet")
            or clean_app.startswith("antigravity")
            or is_ws
        ),
        "show_kami_hub": bool(is_kami or is_ws),
        "show_studio": bool(is_kami or is_ws),
    }


def build_mascot_context_menu(ctx: dict):
    """Build and return the mascot Gtk.Menu (compact top-level + Quick Look presets)."""
    Gtk = ctx["Gtk"]
    cfg = ctx["cfg"]
    state = ctx["state"]
    sm = ctx["sm"]
    canvas = ctx["canvas"]
    mascot_win = ctx["mascot_win"]
    chat_win = ctx["chat_win"]
    status_lbl = ctx["status_lbl"]
    room_stage = ctx["room_stage"]
    ipc_server = ctx["ipc_server"]

    menu = Gtk.Menu()

    # 1. Chat toggle
    m_chat = Gtk.MenuItem(label="Hide Chat Window" if chat_win.get_visible() else "Show Chat Window")
    m_chat.connect("activate", ctx["toggle_chat"])
    menu.append(m_chat)

    # 2. Contextual App Tools (only when module is installed and active)
    if state["app_id"].startswith("antigravity") and ctx["has_agy_tools"]:
        agy_sub = Gtk.Menu()
        for alabel, acb in ctx["agy_menu_items"]:
            ai = Gtk.MenuItem(label=alabel)
            ai.connect("activate", acb)
            agy_sub.append(ai)
        m_agy = Gtk.MenuItem(label="Antigravity Tools")
        m_agy.set_submenu(agy_sub)
        menu.append(m_agy)
    elif state["app_id"] == "cachyos" and ctx["has_cachyos_tools"]:
        c_sub = Gtk.Menu()
        for clabel, ccb in ctx["cachyos_menu_items"]:
            ci = Gtk.MenuItem(label=clabel)
            ci.connect("activate", ccb)
            c_sub.append(ci)
        m_cachy = Gtk.MenuItem(label="CachyOS System Tools")
        m_cachy.set_submenu(c_sub)
        menu.append(m_cachy)
    elif state["app_id"] == "github_copilot":
        gh_sub = Gtk.Menu()
        m_gh_hub = Gtk.MenuItem(label="Peer Handoff & GitHub Hub...")
        m_gh_hub.connect("activate", lambda _i: ctx["open_peer_hub"]())
        gh_sub.append(m_gh_hub)
        m_gh = Gtk.MenuItem(label="GitHub & Peer Tools")
        m_gh.set_submenu(gh_sub)
        menu.append(m_gh)
    elif state["app_id"].startswith("kde_") and ctx["has_kameleon_tools"]:
        kde_sub = Gtk.Menu()
        for klabel, kcb in ctx["kde_menu_items"]:
            ki = Gtk.MenuItem(label=klabel)
            ki.connect("activate", kcb)
            kde_sub.append(ki)
        m_kde = Gtk.MenuItem(label="KDE / Kameleon Tools")
        m_kde.set_submenu(kde_sub)
        menu.append(m_kde)

    menu.append(Gtk.SeparatorMenuItem())

    # 3. Companions submenu
    comp_sub = Gtk.Menu()
    disabled_set = {str(x).strip().lower() for x in (cfg.get("disabled_companions") or []) if str(x).strip()}
    visible_ids = [
        pid
        for pid in list_profile_ids(base_only=bool(state.get("base_only")))
        if pid == "pepako_puppet" or pid == state["app_id"] or pid not in disabled_set
    ]
    vis_set = set(visible_ids)
    top_ids = [pid for pid in visible_ids if not is_variant_companion(pid)]
    for cid, clabel, ids in group_profile_ids(top_ids):
        if cid == "core":
            for pid in ids:
                p_info = get_profile(pid)
                dot = "● " if state["app_id"] == pid else "   "
                mi_k = Gtk.MenuItem(label=f"{dot}{p_info['mascot_name']} — {p_info['display_name']} (Core)")
                mi_k.connect("activate", lambda _i, target=pid: ctx["switch_app"](target, sync_combo=True))
                comp_sub.append(mi_k)
            comp_sub.append(Gtk.SeparatorMenuItem())
        else:
            cat_menu = Gtk.Menu()
            for pid in ids:
                p_info = get_profile(pid)
                prefix = "● " if state["app_id"] == pid else "   "
                sub_i = Gtk.MenuItem(label=f"{prefix}{p_info['mascot_name']} — {p_info['display_name']}")
                sub_i.connect("activate", lambda _i, target=pid: ctx["switch_app"](target, sync_combo=True))
                cat_menu.append(sub_i)
                v_kids = [vid for vid in get_companion_variants(pid) if vid in vis_set]
                if v_kids:
                    v_menu = Gtk.Menu()
                    for vid in v_kids:
                        v_info = get_profile(vid)
                        v_dot = "● " if state["app_id"] == vid else "   "
                        vi = Gtk.MenuItem(label=f"{v_dot}{v_info['mascot_name']} — {v_info['display_name']}")
                        vi.connect("activate", lambda _i, target=vid: ctx["switch_app"](target, sync_combo=True))
                        v_menu.append(vi)
                    v_lbl = (
                        f"{p_info['mascot_name']} Models / Crew ({len(v_kids)})"
                        if pid == "antigravity_tan"
                        else f"{p_info['mascot_name']} Alternates ({len(v_kids)})"
                    )
                    v_item = Gtk.MenuItem(label=v_lbl)
                    v_item.set_submenu(v_menu)
                    cat_menu.append(v_item)
            cat_item = Gtk.MenuItem(label=f"{clabel} ({len(ids)})")
            cat_item.set_submenu(cat_menu)
            comp_sub.append(cat_item)

    sibs = [s for s in get_companion_siblings(state["app_id"], limit=3) if s in vis_set]
    if sibs:
        comp_sub.append(Gtk.SeparatorMenuItem())
        sib_names = ", ".join(get_profile(s)["mascot_name"] for s in sibs)
        m_sib_corr = Gtk.MenuItem(label=f"Open Sibling Corridor ({sib_names})")

        def _open_sib_corr(_i, _sibs=sibs):
            cur_a = state["app_id"]
            d_cur = load_room_decor(cur_a)
            d_cur["corridor_partners"] = list(_sibs)
            d_cur["corridor_partner"] = _sibs[0]
            save_room_decor(cur_a, d_cur)
            state["syncing_ui"] = True
            try:
                ctx["corridor_combo"].set_active_id(_sibs[0])
            finally:
                state["syncing_ui"] = False
            status_lbl.set_text(
                f"Sibling Corridor active with: {', '.join(get_profile(s)['mascot_name'] for s in _sibs)}"
            )

        m_sib_corr.connect("activate", _open_sib_corr)
        comp_sub.append(m_sib_corr)

    comp_sub.append(Gtk.SeparatorMenuItem())
    m_studio_q = Gtk.MenuItem(label="Companion Studio & Manager...")
    m_studio_q.connect("activate", lambda _i: ctx["open_studio"]())
    m_forge_q = Gtk.MenuItem(label="Companion Forge & Packs...")
    m_forge_q.connect("activate", lambda _i: ctx["open_forge_packs"]())
    comp_sub.append(m_studio_q)
    comp_sub.append(m_forge_q)
    m_comps = Gtk.MenuItem(label="Companions")
    m_comps.set_submenu(comp_sub)
    menu.append(m_comps)

    # 4. Quick Looks & Rig submenu (with 1-click presets!)
    app_sub = Gtk.Menu()
    presets_sub = Gtk.Menu()
    cur_fx = str(state.get("sprite_fx") or "none")
    cur_mot = str(state.get("motion_style") or "smooth")

    def _apply_preset(_i, fx_id, mot_id, label):
        ctx["set_sprite_fx"](fx_id)
        ctx["set_motion_style"](mot_id)
        status_lbl.set_text(f"Look preset -> {label}")

    for _pid, p_label, p_fx, p_mot in QUICK_LOOK_PRESETS:
        dot = "● " if (cur_fx == p_fx and cur_mot == p_mot) else "   "
        pi = Gtk.MenuItem(label=f"{dot}{p_label}")
        pi.connect("activate", _apply_preset, p_fx, p_mot, p_label)
        presets_sub.append(pi)
    m_presets = Gtk.MenuItem(label="Quick Look Presets")
    m_presets.set_submenu(presets_sub)
    app_sub.append(m_presets)
    app_sub.append(Gtk.SeparatorMenuItem())

    dm_sub = Gtk.Menu()
    cur_dm = str(state.get("display_mode") or "auto")
    for dm_id, dm_label in DISPLAY_MODES.items():
        di = Gtk.MenuItem(label=f"{'● ' if cur_dm == dm_id else '   '}{dm_label}")
        di.connect("activate", lambda _i, mid=dm_id: ctx["set_display_mode"](mid))
        dm_sub.append(di)
    m_dm = Gtk.MenuItem(label="Display Mode")
    m_dm.set_submenu(dm_sub)
    app_sub.append(m_dm)

    acc_sub = Gtk.Menu()
    cur_acc = str(state.get("accessory_id") or "")
    for acc_id, acc_label in ACCESSORY_CATALOG.items():
        aci = Gtk.MenuItem(label=f"{'● ' if cur_acc == acc_id else '   '}{acc_label}")
        aci.connect("activate", lambda _i, aid=acc_id: ctx["set_accessory"](aid))
        acc_sub.append(aci)
    m_acc = Gtk.MenuItem(label="Hats & Masks")
    m_acc.set_submenu(acc_sub)
    app_sub.append(m_acc)

    styles = list_character_styles(state["app_id"])
    if len(styles) > 1:
        style_sub = Gtk.Menu()
        active_sid = str(state.get("sprite_style") or "")
        if active_sid not in {s["id"] for s in styles}:
            active_sid = styles[0]["id"]
        for st in styles:
            si = Gtk.MenuItem(label=f"{'● ' if st['id'] == active_sid else '   '}{st['label']}")
            si.connect("activate", lambda _i, sid=st["id"]: ctx["set_sprite_style"](sid))
            style_sub.append(si)
        m_style = Gtk.MenuItem(label="Sprite Style")
        m_style.set_submenu(style_sub)
        app_sub.append(m_style)

    fx_sub = Gtk.Menu()
    for fx_id, fx_label in SPRITE_FX_CATALOG.items():
        fi = Gtk.MenuItem(label=f"{'● ' if cur_fx == fx_id else '   '}{fx_label}")
        fi.connect("activate", lambda _i, fid=fx_id: ctx["set_sprite_fx"](fid))
        fx_sub.append(fi)
    m_fx = Gtk.MenuItem(label="Sprite FX")
    m_fx.set_submenu(fx_sub)
    app_sub.append(m_fx)

    stage_sub = Gtk.Menu()
    cur_frame = str(state.get("stage_frame") or "none")
    for sf_id, sf_label in STAGE_FRAMES.items():
        sfi = Gtk.MenuItem(label=f"{'● ' if cur_frame == sf_id else '   '}{sf_label}")
        sfi.connect("activate", lambda _i, fid=sf_id: ctx["set_stage_frame"](fid))
        stage_sub.append(sfi)
    m_stage = Gtk.MenuItem(label="Stage Frame")
    m_stage.set_submenu(stage_sub)
    app_sub.append(m_stage)

    motion_sub = Gtk.Menu()
    for ms_id, ms_label in MOTION_STYLES.items():
        msi = Gtk.MenuItem(label=f"{'● ' if cur_mot == ms_id else '   '}{ms_label}")
        msi.connect("activate", lambda _i, mid=ms_id: ctx["set_motion_style"](mid))
        motion_sub.append(msi)
    motion_sub.append(Gtk.SeparatorMenuItem())
    m_build_rig = Gtk.MenuItem(label="Build Editable Paper-Doll Cutout Rig...")

    def _on_build_rig(_i):
        pdir = state["pack"].get("pack_dir")
        if not pdir:
            status_lbl.set_text("No sprite pack directory loaded.")
            return
        try:
            pin = "clockwork_gear" if state.get("motion_style") == "mechanical" else "brass_brad"
            res = slice_sprite_into_paper_doll(pdir, joint_pin=pin)
            new_pack = load_character_pack(pdir, auto_create_starter=False)
            state["pack"] = new_pack
            canvas.reload_pack(new_pack)
            if state.get("motion_style") == "smooth":
                ctx["set_motion_style"]("paper_doll")
            msg = (
                f"Built editable cutout rig ({len(res['states_sliced'])} head state(s)) at "
                f"{res['rig_path']} — tweak parts in {res['parts_dir']} with GIMP!"
            )
            status_lbl.set_text(msg)
            ctx["append_chat"]("Paper-Doll Rig", msg)
        except Exception as exc:
            status_lbl.set_text(f"Rig build failed: {exc}")

    m_build_rig.connect("activate", _on_build_rig)
    motion_sub.append(m_build_rig)
    m_motion = Gtk.MenuItem(label="Motion Style")
    m_motion.set_submenu(motion_sub)
    app_sub.append(m_motion)
    m_fx_mot_dlg = Gtk.MenuItem(label="FX & Motion Settings...")
    m_fx_mot_dlg.connect("activate", lambda _i: ctx["open_fx_motion_opts"]())
    app_sub.append(m_fx_mot_dlg)

    app_sub.append(Gtk.SeparatorMenuItem())
    m_reload = Gtk.MenuItem(label="Reload Sprites")
    m_reload.connect("activate", lambda _i: ctx["reload_current_sprites"]())
    app_sub.append(m_reload)
    m_appearance = Gtk.MenuItem(label="Quick Looks & Rig")
    m_appearance.set_submenu(app_sub)
    menu.append(m_appearance)

    # 5. Voice & Mode submenu
    vm_sub = Gtk.Menu()
    mode_sub = Gtk.Menu()
    for mid in list_mode_ids():
        mi = Gtk.MenuItem(label=f"{'● ' if state['mode_id'] == mid else '   '}{COMPANION_MODES[mid]['label']}")
        mi.connect(
            "activate",
            lambda _i, m=mid: (state.__setitem__("mode_id", m), ctx["mode_combo"].set_active_id(m)),
        )
        mode_sub.append(mi)
    m_tone = Gtk.MenuItem(label="Tone Mode")
    m_tone.set_submenu(mode_sub)
    vm_sub.append(m_tone)

    voice_sub = Gtk.Menu()
    for vm in VOICE_MODES:
        vi = Gtk.MenuItem(label=f"{'● ' if state['voice_mode'] == vm else '   '}{VOICE_MODE_LABELS.get(vm, vm)}")
        vi.connect("activate", lambda _i, mode_name=vm: ctx["set_voice_mode"](mode_name))
        voice_sub.append(vi)
    m_voice = Gtk.MenuItem(label="Voice Mode")
    m_voice.set_submenu(voice_sub)
    vm_sub.append(m_voice)

    m_snd_dlg = Gtk.MenuItem(label="Sound Settings...")
    m_snd_dlg.connect("activate", lambda _i: ctx["open_voice_opts"]())
    m_test_v = Gtk.MenuItem(label="Test Gibberish Voice")
    m_test_v.connect("activate", lambda _i: ctx["test_voice"]())
    vm_sub.append(m_snd_dlg)
    vm_sub.append(m_test_v)
    m_vm = Gtk.MenuItem(label="Voice & Mode")
    m_vm.set_submenu(vm_sub)
    menu.append(m_vm)

    # 6. Window & Behavior submenu
    beh_sub = Gtk.Menu()
    m_top = Gtk.MenuItem(label="Always on Top: On" if state["always_on_top"] else "Always on Top: Off")
    m_top.connect(
        "activate",
        lambda _i: (
            state.__setitem__("always_on_top", not state["always_on_top"]),
            mascot_win.set_keep_above(state["always_on_top"]),
        ),
    )
    m_roam = Gtk.MenuItem(label="Roam Around: On" if state["roam_enabled"] else "Roam Around: Off")
    m_roam.connect("activate", lambda _i: ctx["set_roam_enabled"](not state["roam_enabled"]))
    ov_st = ctx.get("overlay_state")
    ov_on = bool(ov_st.enabled) if ov_st is not None else False
    ov_sub = Gtk.Menu()
    m_ov_toggle = Gtk.MenuItem(
        label="Enable On-Screen Overlay: On" if ov_on else "Enable On-Screen Overlay: Off"
    )
    m_ov_toggle.connect("activate", lambda _i: ctx["toggle_screen_overlay"]())
    m_ov_test = Gtk.MenuItem(label="Test On-Screen Pointer")
    m_ov_test.connect("activate", lambda _i: ctx["test_screen_overlay"]())
    m_ov_clear = Gtk.MenuItem(label="Clear On-Screen Overlay")
    m_ov_clear.connect("activate", lambda _i: ctx["clear_screen_overlay"]())
    ov_sub.append(m_ov_toggle)
    ov_sub.append(m_ov_test)
    ov_sub.append(m_ov_clear)
    m_ov_root = Gtk.MenuItem(label="On-Screen Pointer")
    m_ov_root.set_submenu(ov_sub)
    m_auto_link = Gtk.MenuItem(
        label="Auto-Link Open Apps: On" if ctx["auto_link_check"].get_active() else "Auto-Link Open Apps: Off"
    )
    m_auto_link.connect("activate", lambda _i: ctx["auto_link_check"].set_active(not ctx["auto_link_check"].get_active()))
    m_bridge_ovr = Gtk.MenuItem(
        label="Bridge Auto-Overrides: On" if ctx["bridge_override_check"].get_active() else "Bridge Auto-Overrides: Off"
    )
    m_bridge_ovr.connect(
        "activate",
        lambda _i: ctx["bridge_override_check"].set_active(not ctx["bridge_override_check"].get_active()),
    )
    m_qbar = Gtk.MenuItem(label="Hide Quick Input Bar" if state["show_quick_input"] else "Show Quick Input Bar")
    m_qbar.connect(
        "activate",
        lambda _i: (
            state.__setitem__("show_quick_input", not state["show_quick_input"]),
            ctx["refresh_mascot_visibility"](),
            mascot_win.resize(1, 1),
        ),
    )
    m_ws = Gtk.MenuItem(
        label="Switch to Clean UI Mode" if state.get("ui_mode") == "workshop" else "Switch to Workshop / Debug UI"
    )
    m_ws.connect("activate", lambda _i: ctx["apply_ui_mode"]("clean" if state.get("ui_mode") == "workshop" else "workshop"))
    m_sz_up = Gtk.MenuItem(label="Size: Larger (+15%)")
    m_sz_up.connect("activate", lambda _i: ctx["adjust_mascot_scale"](delta=0.15))
    m_sz_dn = Gtk.MenuItem(label="Size: Smaller (-15%)")
    m_sz_dn.connect("activate", lambda _i: ctx["adjust_mascot_scale"](delta=-0.15))
    m_sz_rst = Gtk.MenuItem(label="Size: Reset (100%)")
    m_sz_rst.connect("activate", lambda _i: ctx["adjust_mascot_scale"](reset=True))
    is_napping = sm.mood in ("sleepy", "asleep")
    m_nap = Gtk.MenuItem(label="Wake Up" if is_napping else "Take a Nap (Asleep)")

    def _toggle_nap(_i, _nap=is_napping):
        if _nap:
            sm.set_mood("idle")
            status_lbl.set_text(f"{get_profile(state['app_id'])['mascot_name']} woke up.")
        else:
            sm.set_mood("asleep")
            status_lbl.set_text(f"{get_profile(state['app_id'])['mascot_name']} is taking a nap (asleep).")

    m_nap.connect("activate", _toggle_nap)
    for bi in (
        m_top, m_roam, m_ov_root, m_auto_link, m_bridge_ovr, m_qbar, m_nap,
        Gtk.SeparatorMenuItem(), m_sz_up, m_sz_dn, m_sz_rst,
        Gtk.SeparatorMenuItem(), m_ws,
    ):
        beh_sub.append(bi)
    m_beh = Gtk.MenuItem(label="Window & Behavior")
    m_beh.set_submenu(beh_sub)
    menu.append(m_beh)

    # 7. Workshops & Rooms submenu (context-aware & lean; Kami keeps all tester tools)
    ws_sub = Gtk.Menu()
    try:
        has_br = bool(inspect_bridge_setup(state["app_id"]).get("has_bridge", False))
    except Exception:
        has_br = False
    feats = visible_workshop_features(
        state["app_id"],
        ui_mode=str(state.get("ui_mode") or "clean"),
        room_enabled=bool(room_stage.enabled),
        has_bridge=has_br,
    )

    m_commissions = Gtk.MenuItem(label="Commissions, Gifts & Corridor...")
    m_commissions.connect("activate", lambda _i: ctx["open_commissions"]())
    m_game_night = Gtk.MenuItem(label="Game Night Table (UNO & Poker)...")
    m_game_night.connect("activate", lambda _i: ctx["open_game_night"]())
    ws_items = [m_commissions, m_game_night]
    _pmode_menu = get_practice_mode(state["app_id"])
    if _pmode_menu != "hidden":
        m_practice = Gtk.MenuItem(label=get_practice_mode_label(_pmode_menu))
        m_practice.connect("activate", lambda _i: ctx["open_practice"]())
        ws_items.append(m_practice)

    ws_items.append(Gtk.SeparatorMenuItem())
    m_room_mode = Gtk.CheckMenuItem(label="Interactive 2D Room Mode")
    m_room_mode.set_active(bool(room_stage.enabled))

    def _on_quick_room_toggle(item):
        room_stage.enabled = bool(item.get_active())
        ctx["save_voice_decor"]()
        if callable(ctx.get("sync_bubble_host")):
            ctx["sync_bubble_host"]()
        if canvas.refresh_canvas_size():
            state["last_mascot_h"] = None
            mascot_win.resize(1, 1)
        canvas.queue_draw()

    m_room_mode.connect("toggled", _on_quick_room_toggle)
    ws_items.append(m_room_mode)

    if feats["show_room_design"]:
        m_design_mode = Gtk.CheckMenuItem(label="Room Design Mode (Drag & Nail)")
        m_design_mode.set_active(bool(getattr(room_stage, "design_mode", False)))

        def _on_design_toggle(item):
            if item.get_active() and not room_stage.enabled:
                room_stage.enabled = True
                if callable(ctx.get("sync_bubble_host")):
                    ctx["sync_bubble_host"]()
            room_stage.design_mode = bool(item.get_active())
            ctx["save_voice_decor"]()
            status_lbl.set_text(
                "Room Design Mode ON — drag props in 2.5D, double-click to nail!"
                if room_stage.design_mode
                else "Room Design Mode OFF — Play physics active."
            )
            canvas.queue_draw()

        m_design_mode.connect("toggled", _on_design_toggle)
        ws_items.append(m_design_mode)

    if feats["show_step_out"]:
        m_step_out = Gtk.MenuItem(
            label="Invite Companion Into Room" if room_stage.presence_phase in ("empty", "leaving") else "Step Out (Empty Room)"
        )

        def _on_step_out_menu(_i):
            if not room_stage.enabled:
                room_stage.enabled = True
                if callable(ctx.get("sync_bubble_host")):
                    ctx["sync_bubble_host"]()
            if room_stage.presence_phase in ("empty", "leaving"):
                room_stage.walk_in_companion()
                status_lbl.set_text(f"{get_profile(state['app_id'])['mascot_name']} is walking in!")
            else:
                room_stage.enter_empty_room(instant=False)
                status_lbl.set_text(f"{get_profile(state['app_id'])['mascot_name']} stepped out (Empty Room).")
            canvas.queue_draw()

        m_step_out.connect("activate", _on_step_out_menu)
        ws_items.append(m_step_out)

    rf_sub = Gtk.Menu()
    m_decor = Gtk.MenuItem(label="Room Decor & Mini-Agents...")
    m_decor.connect("activate", lambda _i: ctx["open_decor"]())
    m_hub = Gtk.MenuItem(label="Room Hub & Bundles...")
    m_hub.connect("activate", lambda _i: ctx["open_room_hub"]())
    m_copy_assets = Gtk.MenuItem(label="Copy Sprites to Room Assets")
    m_copy_assets.connect("activate", ctx["copy_sprites_to_room"])
    m_room = Gtk.MenuItem(label="Open Room Folder")
    m_room.connect("activate", ctx["open_room_folder"])
    for rfi in (m_decor, m_hub, Gtk.SeparatorMenuItem(), m_copy_assets, m_room):
        rf_sub.append(rfi)
    m_rf_root = Gtk.MenuItem(label="Room & Files")
    m_rf_root.set_submenu(rf_sub)
    ws_items.append(m_rf_root)

    ctx_items = []
    if feats["show_bridge_setup"]:
        m_bridge_q = Gtk.MenuItem(label="Bridge Setup...")
        m_bridge_q.connect("activate", lambda _i: ctx["open_bridge_setup"](state["app_id"]))
        ctx_items.append(m_bridge_q)
    if feats["show_jdownloader"]:
        m_jd_q = Gtk.MenuItem(label="JDownloader Queue & Drop...")
        m_jd_q.connect("activate", lambda _i: ctx["open_jdownloader"]())
        ctx_items.append(m_jd_q)
    if feats["show_peer_hub"]:
        m_peer_hub = Gtk.MenuItem(label="Peer Handoff & GitHub Hub...")
        m_peer_hub.connect("activate", lambda _i: ctx["open_peer_hub"]())
        ctx_items.append(m_peer_hub)
    if feats["show_kami_hub"]:
        m_kami = Gtk.MenuItem(label="Kami Orchestrator & Inbox...")
        m_kami.connect("activate", lambda _i: ctx["open_kami_hub"]())
        ctx_items.append(m_kami)
    if feats["show_studio"]:
        m_studio = Gtk.MenuItem(label="Companion Studio & Editor...")
        m_studio.connect("activate", lambda _i: ctx["open_studio"]())
        ctx_items.append(m_studio)
    if ctx_items:
        ws_items.append(Gtk.SeparatorMenuItem())
        ws_items.extend(ctx_items)

    for wi in ws_items:
        ws_sub.append(wi)

    if state["app_id"] == "firefox":
        ws_sub.append(Gtk.SeparatorMenuItem())
        m_kit_mute = Gtk.MenuItem(label="Kit: Mute Audible Tabs")
        m_kit_mute.connect(
            "activate",
            lambda _i: (
                ipc_server.queue_bridge_action("firefox", "mute_audible_tabs"),
                status_lbl.set_text("Queued Kit action: mute audible tabs"),
            ),
        )
        m_kit_dupes = Gtk.MenuItem(label="Kit: Close Duplicate Tabs")
        m_kit_dupes.connect(
            "activate",
            lambda _i: (
                ipc_server.queue_bridge_action("firefox", "close_duplicate_tabs"),
                status_lbl.set_text("Queued Kit action: close duplicate tabs"),
            ),
        )
        ws_sub.append(m_kit_mute)
        ws_sub.append(m_kit_dupes)

    m_ws_root = Gtk.MenuItem(label="Workshops & Rooms")
    m_ws_root.set_submenu(ws_sub)
    menu.append(m_ws_root)

    # 8. Settings & Quit
    m_settings = Gtk.MenuItem(label="Settings...")
    m_settings.connect("activate", ctx["open_settings"])
    menu.append(m_settings)
    menu.append(Gtk.SeparatorMenuItem())
    m_quit = Gtk.MenuItem(label="Quit Figures")
    m_quit.connect("activate", ctx["quit"])
    menu.append(m_quit)

    menu.attach_to_widget(mascot_win, None)
    menu.show_all()
    state["active_menu"] = menu
    return menu
