"""Modular Peer Handoff, Project Directory Registry & Live GitHub Radar GTK3 dialog."""

from __future__ import annotations

import threading
from typing import Any, Dict, List

from ..peer_broker import (
    cancel_task,
    complete_task,
    delegate_task,
    format_handoff_prompt,
    list_projects,
    list_tasks,
    register_project,
    unregister_project,
    wake_antigravity_for_task,
)


def _try_ide_git_action(action: str, params: Dict[str, Any] | None = None) -> Dict[str, Any]:
    try:
        from bridges.ide_git.figures_ide_git_bridge import execute_ide_git_action
    except ImportError:
        return {"ok": False, "error": "bridges/ide_git is not installed in this clean core build."}
    try:
        return execute_ide_git_action(action, params=params or {})
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def open_peer_hub_dialog(ctx: dict) -> None:
    """Open the 3-tab Peer Handoff & GitHub Hub dialog."""
    Gtk = ctx["Gtk"]
    GLib = ctx["GLib"]
    chat_win = ctx["chat_win"]
    mascot_win = ctx["mascot_win"]
    status_lbl = ctx["status_lbl"]
    parent = chat_win if chat_win.get_visible() else mascot_win

    dlg = Gtk.Dialog(
        title="Peer Handoff & GitHub Hub (Antigravity <-> Copilot)",
        transient_for=parent,
        modal=False,
    )
    dlg.get_style_context().add_class("figures-themed-dialog")
    dlg.set_default_size(760, 560)
    dlg.add_button("Close", Gtk.ResponseType.CLOSE)

    area = dlg.get_content_area()
    area.set_border_width(10)
    nb = Gtk.Notebook()
    area.pack_start(nb, True, True, 0)

    # ── Tab 1: Cross-Agent Handoffs ───────────────────────────────────────────
    tab1 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    tab1.set_border_width(10)

    form_frame = Gtk.Frame(label="New Cross-Agent Handoff Task")
    form_grid = Gtk.Grid(column_spacing=8, row_spacing=6)
    form_grid.set_border_width(8)

    to_combo = Gtk.ComboBoxText()
    to_combo.append("github_copilot", "GitHub Copilot (Pearl Mona)")
    to_combo.append("antigravity", "Antigravity (agy)")
    to_combo.append("pepako_puppet", "Kami (Figures)")
    to_combo.set_active_id("github_copilot")

    proj_combo = Gtk.ComboBoxText()

    def _populate_proj_combo():
        prev = proj_combo.get_active_id() or ""
        proj_combo.remove_all()
        proj_combo.append("", "(No linked project)")
        for p in list_projects(include_discovered=True):
            label = f"{p['name']} [{p.get('branch') or p.get('source', '')}]"
            proj_combo.append(str(p.get("path") or p["name"]), label)
        proj_combo.set_active_id(prev if prev else "")

    _populate_proj_combo()

    title_entry = Gtk.Entry()
    title_entry.set_placeholder_text("Short task title (e.g. Refactor lexer tests)")
    prompt_entry = Gtk.Entry()
    prompt_entry.set_placeholder_text("Concise instructions / acceptance criteria for peer agent")
    queue_btn = Gtk.Button(label="Queue Handoff")
    copilot_btn = Gtk.Button(label="Launch Copilot")

    form_grid.attach(Gtk.Label(label="Target:", xalign=0.0), 0, 0, 1, 1)
    form_grid.attach(to_combo, 1, 0, 1, 1)
    form_grid.attach(Gtk.Label(label="Project:", xalign=0.0), 2, 0, 1, 1)
    form_grid.attach(proj_combo, 3, 0, 1, 1)
    form_grid.attach(Gtk.Label(label="Title:", xalign=0.0), 0, 1, 1)
    form_grid.attach(title_entry, 1, 1, 3, 1)
    form_grid.attach(Gtk.Label(label="Prompt:", xalign=0.0), 0, 2, 1, 1)
    form_grid.attach(prompt_entry, 1, 2, 3, 1)

    btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_row.pack_start(queue_btn, False, False, 0)
    btn_row.pack_start(copilot_btn, False, False, 0)
    form_grid.attach(btn_row, 1, 3, 3, 1)
    form_frame.add(form_grid)
    tab1.pack_start(form_frame, False, False, 0)

    tasks_scroll = Gtk.ScrolledWindow()
    tasks_scroll.set_vexpand(True)
    tasks_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    tasks_scroll.add(tasks_list)
    tab1.pack_start(tasks_scroll, True, True, 0)

    def _copy_text(txt: str, label: str = "prompt"):
        try:
            from gi.repository import Gdk

            cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            cb.set_text(txt, -1)
            cb.store()
            status_lbl.set_text(f"Copied {label} to clipboard.")
        except Exception as exc:
            status_lbl.set_text(f"Clipboard copy failed: {exc}")

    def _rebuild_tasks():
        for ch in list(tasks_list.get_children()):
            tasks_list.remove(ch)
        all_tasks = list_tasks()
        if not all_tasks:
            tasks_list.pack_start(Gtk.Label(label="(No peer handoff tasks queued yet.)", xalign=0.0), False, False, 4)
            tasks_list.show_all()
            return
        for t in all_tasks:
            card = Gtk.Frame()
            cbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            cbox.set_border_width(6)
            proj_tag = f" · {t['project_name']}" if t.get("project_name") else ""
            hdr = Gtk.Label(xalign=0.0)
            hdr.set_markup(
                f"<b>[{GLib.markup_escape_text(t.get('status', 'open').upper())}]</b> "
                f"{GLib.markup_escape_text(t.get('title', ''))} "
                f"<small>({GLib.markup_escape_text(t.get('from_agent', ''))} → "
                f"{GLib.markup_escape_text(t.get('to_agent', ''))}{GLib.markup_escape_text(proj_tag)})</small>"
            )
            cbox.pack_start(hdr, False, False, 0)
            body_lbl = Gtk.Label(label=(t.get("summary") or t.get("prompt") or "")[:240], xalign=0.0)
            body_lbl.set_line_wrap(True)
            cbox.pack_start(body_lbl, False, False, 0)

            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            cp_b = Gtk.Button(label="Copy Prompt")
            cp_b.connect("clicked", lambda _b, tk=t: _copy_text(format_handoff_prompt(tk), f"task {tk['id']}"))
            actions.pack_start(cp_b, False, False, 0)

            if t.get("to_agent") == "antigravity" and t.get("status") in ("open", "claimed"):
                wake_b = Gtk.Button(label="Wake Antigravity (agy)")

                def _on_wake(_b, tid=t["id"]):
                    res = wake_antigravity_for_task(tid, interactive=False, dry_run=False)
                    if res.get("ok"):
                        status_lbl.set_text(f"Dispatched {tid} to agy CLI (pid {res.get('pid')}).")
                    else:
                        status_lbl.set_text(f"Wake agy failed: {res.get('error')}")

                wake_b.connect("clicked", _on_wake)
                actions.pack_start(wake_b, False, False, 0)

            if t.get("status") in ("open", "claimed"):
                done_b = Gtk.Button(label="Mark Done")
                done_b.connect(
                    "clicked",
                    lambda _b, tid=t["id"]: (
                        complete_task(tid, "Marked done from Peer Hub UI."),
                        _rebuild_tasks(),
                    ),
                )
                actions.pack_start(done_b, False, False, 0)

                can_b = Gtk.Button(label="Cancel")
                can_b.connect(
                    "clicked",
                    lambda _b, tid=t["id"]: (cancel_task(tid), _rebuild_tasks()),
                )
                actions.pack_start(can_b, False, False, 0)

            cbox.pack_start(actions, False, False, 0)
            card.add(cbox)
            tasks_list.pack_start(card, False, False, 0)
        tasks_list.show_all()

    def _on_queue(_b):
        tt = title_entry.get_text().strip()
        pr = prompt_entry.get_text().strip()
        if not tt or not pr:
            status_lbl.set_text("Enter both a title and prompt to queue a handoff task.")
            return
        to_ag = to_combo.get_active_id() or "github_copilot"
        from_ag = "antigravity" if to_ag == "github_copilot" else "github_copilot"
        ppath = proj_combo.get_active_id() or ""
        res = delegate_task(
            title=tt,
            prompt=pr,
            to_agent=to_ag,
            from_agent=from_ag,
            project_path=ppath,
        )
        if res.get("ok"):
            title_entry.set_text("")
            prompt_entry.set_text("")
            status_lbl.set_text(f"Queued {res['task']['id']} -> {to_ag}.")
            _rebuild_tasks()
        else:
            status_lbl.set_text(f"Queue failed: {res.get('error')}")

    queue_btn.connect("clicked", _on_queue)
    copilot_btn.connect(
        "clicked",
        lambda _b: status_lbl.set_text(
            f"Launched: {r.get('launched')}" if (r := _try_ide_git_action("launch_copilot")).get("ok") else f"Copilot launch: {r.get('error')}"
        ),
    )
    _rebuild_tasks()
    nb.append_page(tab1, Gtk.Label(label="Cross-Agent Handoffs"))

    # ── Tab 2: Project Directory Registry ─────────────────────────────────────
    tab2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    tab2.set_border_width(10)

    p_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    add_dir_btn = Gtk.Button(label="Add Folder…")
    refresh_proj_btn = Gtk.Button(label="Refresh")
    p_top.pack_start(add_dir_btn, False, False, 0)
    p_top.pack_start(refresh_proj_btn, False, False, 0)
    tab2.pack_start(p_top, False, False, 0)

    p_scroll = Gtk.ScrolledWindow()
    p_scroll.set_vexpand(True)
    p_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    p_scroll.add(p_list)
    tab2.pack_start(p_scroll, True, True, 0)

    def _rebuild_projects():
        for ch in list(p_list.get_children()):
            p_list.remove(ch)
        projs = list_projects(include_discovered=True)
        if not projs:
            p_list.pack_start(Gtk.Label(label="(No projects found or registered yet.)", xalign=0.0), False, False, 4)
        for p in projs:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            tag = "registered" if p.get("source") == "registered" else "discovered"
            br = f" · {p['branch']}" if p.get("branch") else ""
            lbl = Gtk.Label(label=f"[{tag}] {p['name']}{br} — {p['path']}", xalign=0.0)
            lbl.set_ellipsize(2)
            row.pack_start(lbl, True, True, 0)
            cp_p = Gtk.Button(label="Copy Path")
            cp_p.connect("clicked", lambda _b, pv=p["path"]: _copy_text(pv, "project path"))
            row.pack_end(cp_p, False, False, 0)
            if p.get("source") == "registered":
                rm_b = Gtk.Button(label="Remove")
                rm_b.connect(
                    "clicked",
                    lambda _b, nm=p["name"]: (unregister_project(nm), _rebuild_projects(), _populate_proj_combo()),
                )
                row.pack_end(rm_b, False, False, 0)
            p_list.pack_start(row, False, False, 0)
        p_list.show_all()

    def _on_add_dir(_b):
        fc = Gtk.FileChooserDialog(
            title="Register Project Folder",
            parent=dlg,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        fc.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
        if fc.run() == Gtk.ResponseType.OK:
            chosen = fc.get_filename()
            if chosen:
                from pathlib import Path

                register_project(Path(chosen).name, chosen)
                status_lbl.set_text(f"Registered project folder: {chosen}")
                _rebuild_projects()
                _populate_proj_combo()
        fc.destroy()

    add_dir_btn.connect("clicked", _on_add_dir)
    refresh_proj_btn.connect("clicked", lambda _b: (_rebuild_projects(), _populate_proj_combo()))
    _rebuild_projects()
    nb.append_page(tab2, Gtk.Label(label="Project Registry"))

    # ── Tab 3: Live GitHub Radar (gh CLI) ─────────────────────────────────────
    tab3 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    tab3.set_border_width(10)

    gh_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    gh_refresh_btn = Gtk.Button(label="Refresh GitHub Radar")
    gh_top.pack_start(gh_refresh_btn, False, False, 0)
    gh_top.pack_start(
        Gtk.Label(label="Read-only `gh` CLI radar (PRs, issues, Actions runs) — no auto-push/merge.", xalign=0.0),
        True,
        True,
        0,
    )
    tab3.pack_start(gh_top, False, False, 0)

    gh_tv = Gtk.TextView()
    gh_tv.set_editable(False)
    gh_tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    gh_buf = gh_tv.get_buffer()
    gh_buf.set_text("Click 'Refresh GitHub Radar' to fetch open PRs, issues, and workflow runs via `gh` CLI.")
    gh_scroll = Gtk.ScrolledWindow()
    gh_scroll.set_vexpand(True)
    gh_scroll.add(gh_tv)
    tab3.pack_start(gh_scroll, True, True, 0)

    def _run_gh_radar(_b):
        gh_refresh_btn.set_sensitive(False)
        gh_buf.set_text("Querying GitHub via `gh` CLI…")

        def _worker():
            lines: List[str] = []
            prs = _try_ide_git_action("gh_list_prs", {"limit": 10})
            if not prs.get("ok"):
                lines.append(f"PRs unavailable: {prs.get('error')}")
            else:
                lines.append(f"=== Open Pull Requests ({prs.get('count', 0)}) ===")
                for pr in prs.get("prs") or []:
                    lines.append(f"  #{pr.get('number')} {pr.get('title')} [{pr.get('headRefName')} -> {pr.get('baseRefName')}]")
                if not (prs.get("prs") or []):
                    lines.append("  (none)")
            lines.append("")
            iss = _try_ide_git_action("gh_list_issues", {"limit": 10})
            if not iss.get("ok"):
                lines.append(f"Issues unavailable: {iss.get('error')}")
            else:
                lines.append(f"=== Open Issues ({iss.get('count', 0)}) ===")
                for it in iss.get("issues") or []:
                    lines.append(f"  #{it.get('number')} {it.get('title')}")
                if not (iss.get("issues") or []):
                    lines.append("  (none)")
            lines.append("")
            runs = _try_ide_git_action("gh_workflow_runs", {"limit": 8})
            if not runs.get("ok"):
                lines.append(f"Workflow runs unavailable: {runs.get('error')}")
            else:
                lines.append(f"=== Recent Workflow Runs ({runs.get('count', 0)}) ===")
                for rn in runs.get("runs") or []:
                    st = rn.get("conclusion") or rn.get("status") or "?"
                    lines.append(f"  [{st}] {rn.get('displayTitle')} ({rn.get('headBranch')}) id={rn.get('databaseId')}")
                if not (runs.get("runs") or []):
                    lines.append("  (none)")
            txt = "\n".join(lines)

            def _apply():
                gh_buf.set_text(txt)
                gh_refresh_btn.set_sensitive(True)
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_worker, daemon=True).start()

    gh_refresh_btn.connect("clicked", _run_gh_radar)
    nb.append_page(tab3, Gtk.Label(label="GitHub Radar"))

    dlg.connect("response", lambda d, _r: d.destroy())
    dlg.show_all()
