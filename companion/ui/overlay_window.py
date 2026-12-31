"""Click-through GTK3 + Cairo full-screen overlay controller for Figures."""

from __future__ import annotations

import math
from typing import Any, List, Optional, Tuple

from companion.screen_overlay import ScreenOverlayState


def _try_import_layer_shell() -> Any:
    """Return the optional ``GtkLayerShell`` gi module if supported on Wayland, else None."""
    try:
        import gi

        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell

        if hasattr(GtkLayerShell, "is_supported") and not GtkLayerShell.is_supported():
            return None
        return GtkLayerShell
    except Exception:
        return None


def _draw_rounded_rect(cr: Any, x: float, y: float, w: float, h: float, r: float) -> None:
    rad = max(0.0, min(r, w * 0.5, h * 0.5))
    cr.new_sub_path()
    cr.arc(x + w - rad, y + rad, rad, -math.pi * 0.5, 0.0)
    cr.arc(x + w - rad, y + h - rad, rad, 0.0, math.pi * 0.5)
    cr.arc(x + rad, y + h - rad, rad, math.pi * 0.5, math.pi)
    cr.arc(x + rad, y + rad, rad, math.pi, math.pi * 1.5)
    cr.close_path()


class ScreenOverlayController:
    """Manages a lazy, click-through transparent overlay window driven by ``ScreenOverlayState``."""

    def __init__(
        self,
        Gtk: Any,
        Gdk: Any,
        GLib: Any,
        cairo_mod: Any,
        overlay_state: ScreenOverlayState,
        is_wayland: bool = False,
    ) -> None:
        self._Gtk = Gtk
        self._Gdk = Gdk
        self._GLib = GLib
        self._cairo = cairo_mod
        self._state = overlay_state
        self._is_wayland = bool(is_wayland)
        self._win: Any = None
        self._darea: Any = None
        self._layer_shell: Any = None
        self._using_layer_shell: bool = False
        self._timer_id: Optional[int] = None
        self._destroyed = False
        self._state.subscribe(self._on_state_changed)

    def _on_state_changed(self) -> None:
        if self._destroyed:
            return
        self._GLib.idle_add(self._sync_visibility)

    def _apply_click_through(self, widget: Any) -> None:
        try:
            gdk_win = widget.get_window()
            if gdk_win is not None and hasattr(gdk_win, "input_shape_combine_region"):
                empty_region = self._cairo.Region()
                gdk_win.input_shape_combine_region(empty_region, 0, 0)
        except Exception:
            pass

    def _ensure_window(self) -> Any:
        if self._win is not None:
            return self._win
        Gtk = self._Gtk
        win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        win.set_title("Figures Screen Overlay")
        win.set_decorated(False)
        win.set_keep_above(True)
        win.set_skip_taskbar_hint(True)
        win.set_skip_pager_hint(True)
        win.set_accept_focus(False)
        win.set_focus_on_map(False)
        win.set_app_paintable(True)
        win.set_resizable(True)

        self._using_layer_shell = False
        if self._is_wayland:
            ls = _try_import_layer_shell()
            if ls is not None:
                try:
                    ls.init_for_window(win)
                    ls.set_namespace(win, "figures-screen-overlay")
                    ls.set_layer(win, ls.Layer.OVERLAY)
                    ls.set_exclusive_zone(win, -1)
                    ls.set_keyboard_mode(win, ls.KeyboardMode.NONE)
                    for edge in (ls.Edge.TOP, ls.Edge.BOTTOM, ls.Edge.LEFT, ls.Edge.RIGHT):
                        ls.set_anchor(win, edge, True)
                        ls.set_margin(win, edge, 0)
                    self._layer_shell = ls
                    self._using_layer_shell = True
                except Exception:
                    self._layer_shell = None
                    self._using_layer_shell = False

        screen = win.get_screen()
        if screen is not None:
            rgba_visual = screen.get_rgba_visual()
            if rgba_visual is not None and screen.is_composited():
                win.set_visual(rgba_visual)

        darea = Gtk.DrawingArea()
        darea.set_app_paintable(True)
        darea.connect("draw", self._on_draw)
        win.add(darea)

        win.connect("realize", self._on_window_realize)
        win.connect("map-event", self._on_window_map)
        win.connect("size-allocate", lambda w, _a: self._apply_click_through(w))
        win.connect("delete-event", lambda w, _e: (w.hide(), True)[1])

        self._win = win
        self._darea = darea
        self._size_to_primary_monitor(win)
        return win

    def _size_to_primary_monitor(self, win: Any) -> None:
        try:
            disp = self._Gdk.Display.get_default()
            mon = None
            if disp is not None:
                mon = disp.get_primary_monitor() or (
                    disp.get_monitor(0) if disp.get_n_monitors() > 0 else None
                )
            if mon is not None:
                geo = mon.get_geometry()
                mw = max(200, int(geo.width))
                mh = max(200, int(geo.height))
                if self._using_layer_shell and self._layer_shell is not None:
                    try:
                        self._layer_shell.set_monitor(win, mon)
                    except Exception:
                        pass
                    win.set_default_size(mw, mh)
                else:
                    win.set_default_size(mw, mh)
                    win.resize(mw, mh)
                    if self._darea is not None:
                        self._darea.set_size_request(mw, mh)
                    if not self._is_wayland:
                        win.move(int(geo.x), int(geo.y))
                return
        except Exception:
            pass
        win.set_default_size(1280, 720)
        if not self._using_layer_shell:
            win.resize(1280, 720)

    def _on_window_realize(self, widget: Any) -> None:
        self._apply_click_through(widget)
        try:
            gdk_win = widget.get_window()
            if gdk_win is not None and hasattr(gdk_win, "set_pass_through"):
                gdk_win.set_pass_through(True)
        except Exception:
            pass

    def _on_window_map(self, widget: Any, _event: Any) -> bool:
        self._apply_click_through(widget)
        return False

    def _stop_timer(self) -> None:
        if self._timer_id is not None:
            try:
                self._GLib.source_remove(self._timer_id)
            except Exception:
                pass
            self._timer_id = None

    def _sync_visibility(self) -> bool:
        if self._destroyed:
            return False
        if not self._state.enabled or not self._state.has_active():
            self._stop_timer()
            if self._win is not None:
                self._win.hide()
            return False
        win = self._ensure_window()
        if not win.get_visible():
            self._size_to_primary_monitor(win)
            win.show_all()
            self._apply_click_through(win)
            if self._is_wayland and not self._using_layer_shell:
                try:
                    win.fullscreen()
                except Exception:
                    pass
        if self._timer_id is None:
            self._timer_id = self._GLib.timeout_add(33, self._on_tick)
        if self._darea is not None:
            self._darea.queue_draw()
        return False

    def _on_tick(self) -> bool:
        if self._destroyed or not self._state.enabled or not self._state.has_active():
            self._timer_id = None
            if self._win is not None:
                self._win.hide()
            return False
        if self._darea is not None:
            self._darea.queue_draw()
        return True

    def _draw_callout_pill(
        self,
        cr: Any,
        text: str,
        anchor_x: float,
        anchor_y: float,
        rgb: Tuple[float, float, float],
        alpha: float,
        canvas_w: float,
        canvas_h: float,
    ) -> None:
        clean = str(text or "").strip()
        if not clean:
            return
        cr.save()
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(13.0)
        ext = cr.text_extents(clean)
        pad_x, pad_y = 9.0, 5.0
        pill_w = max(36.0, float(ext.width) + pad_x * 2.0)
        pill_h = max(24.0, float(ext.height) + pad_y * 2.0)
        px = max(8.0, min(canvas_w - pill_w - 8.0, anchor_x - pill_w * 0.5))
        py = anchor_y - pill_h - 10.0
        if py < 8.0:
            py = min(canvas_h - pill_h - 8.0, anchor_y + 14.0)
        py = max(8.0, min(canvas_h - pill_h - 8.0, py))

        _draw_rounded_rect(cr, px, py, pill_w, pill_h, 8.0)
        cr.set_source_rgba(0.06, 0.08, 0.12, 0.88 * alpha)
        cr.fill_preserve()
        cr.set_line_width(1.8)
        cr.set_source_rgba(rgb[0], rgb[1], rgb[2], 0.95 * alpha)
        cr.stroke()

        tx = px + pad_x - float(ext.x_bearing)
        ty = py + (pill_h - float(ext.height)) * 0.5 - float(ext.y_bearing)
        cr.set_source_rgba(0.96, 0.98, 1.0, 0.98 * alpha)
        cr.move_to(tx, ty)
        cr.show_text(clean)
        cr.restore()

    def _draw_arrowhead(
        self,
        cr: Any,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        head_len: float,
        rgb: Tuple[float, float, float],
        alpha: float,
    ) -> None:
        ang = math.atan2(y1 - y0, x1 - x0)
        wing = 0.45
        p1x = x1 - head_len * math.cos(ang - wing)
        p1y = y1 - head_len * math.sin(ang - wing)
        p2x = x1 - head_len * math.cos(ang + wing)
        p2y = y1 - head_len * math.sin(ang + wing)
        cr.new_path()
        cr.move_to(x1, y1)
        cr.line_to(p1x, p1y)
        cr.line_to(p2x, p2y)
        cr.close_path()
        cr.set_source_rgba(0.05, 0.07, 0.10, 0.72 * alpha)
        cr.set_line_width(4.0)
        cr.stroke_preserve()
        cr.set_source_rgba(rgb[0], rgb[1], rgb[2], 0.98 * alpha)
        cr.fill()

    def _on_draw(self, widget: Any, cr: Any) -> bool:
        cr.save()
        cr.set_operator(self._cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.0)
        cr.paint()
        cr.set_operator(self._cairo.OPERATOR_OVER)

        alloc = widget.get_allocation()
        w = max(1.0, float(alloc.width))
        h = max(1.0, float(alloc.height))
        min_dim = min(w, h)
        items = self._state.active_annotations()

        for ann in items:
            kind = ann["kind"]
            r, g, b = ann["rgb"]
            alpha = float(ann["alpha"])
            pulse = float(ann["pulse"])
            px = float(ann["x"]) * w
            py = float(ann["y"]) * h
            px2 = float(ann["x2"]) * w if ann["x2"] is not None else px
            py2 = float(ann["y2"]) * h if ann["y2"] is not None else py
            rad_px = float(ann["radius"]) * min_dim
            speaker = str(ann.get("speaker") or "").strip()
            raw_lbl = str(ann.get("label") or "").strip()
            full_lbl = f"{speaker}: {raw_lbl}" if (speaker and raw_lbl) else (raw_lbl or "")

            if kind == "point":
                outer_r = rad_px * (0.82 + 0.34 * pulse)
                inner_r = max(7.0, rad_px * 0.30)
                cr.new_path()
                cr.arc(px, py, outer_r, 0.0, math.tau)
                cr.set_source_rgba(0.04, 0.06, 0.10, 0.55 * alpha)
                cr.set_line_width(6.0)
                cr.stroke_preserve()
                cr.set_source_rgba(r, g, b, (0.72 + 0.25 * pulse) * alpha)
                cr.set_line_width(3.0)
                cr.stroke()

                cr.new_path()
                cr.arc(px, py, inner_r, 0.0, math.tau)
                cr.set_source_rgba(r, g, b, 0.28 * alpha)
                cr.fill_preserve()
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.92 * alpha)
                cr.set_line_width(1.6)
                cr.stroke()

                # Diagonal pointer arrow aimed at (px, py)
                tail_x = px + 34.0 + 5.0 * pulse
                tail_y = py + 34.0 + 5.0 * pulse
                cr.new_path()
                cr.move_to(tail_x, tail_y)
                cr.line_to(px + 6.0, py + 6.0)
                cr.set_source_rgba(0.04, 0.06, 0.10, 0.72 * alpha)
                cr.set_line_width(6.0)
                cr.set_line_cap(1)
                cr.stroke_preserve()
                cr.set_source_rgba(r, g, b, 0.98 * alpha)
                cr.set_line_width(3.2)
                cr.stroke()
                self._draw_arrowhead(cr, tail_x, tail_y, px + 3.0, py + 3.0, 14.0, (r, g, b), alpha)
                self._draw_callout_pill(cr, full_lbl, px, py - outer_r, (r, g, b), alpha, w, h)

            elif kind == "circle":
                ring_r = rad_px * (0.94 + 0.12 * pulse)
                cr.new_path()
                cr.arc(px, py, ring_r, 0.0, math.tau)
                cr.set_source_rgba(r, g, b, (0.08 + 0.07 * pulse) * alpha)
                cr.fill_preserve()
                cr.set_source_rgba(0.04, 0.06, 0.10, 0.60 * alpha)
                cr.set_line_width(6.5)
                cr.stroke_preserve()
                cr.set_source_rgba(r, g, b, 0.95 * alpha)
                cr.set_line_width(3.0)
                cr.stroke()
                self._draw_callout_pill(cr, full_lbl, px, py - ring_r, (r, g, b), alpha, w, h)

            elif kind == "box":
                rx = min(px, px2)
                ry = min(py, py2)
                rw = max(24.0, abs(px2 - px))
                rh = max(24.0, abs(py2 - py))
                _draw_rounded_rect(cr, rx, ry, rw, rh, 10.0)
                cr.set_source_rgba(r, g, b, (0.08 + 0.05 * pulse) * alpha)
                cr.fill_preserve()
                cr.set_source_rgba(0.04, 0.06, 0.10, 0.58 * alpha)
                cr.set_line_width(5.5)
                cr.stroke_preserve()
                cr.set_dash([10.0, 6.0], pulse * 8.0)
                cr.set_source_rgba(r, g, b, 0.96 * alpha)
                cr.set_line_width(2.8)
                cr.stroke()
                cr.set_dash([])
                self._draw_callout_pill(cr, full_lbl, rx + rw * 0.5, ry, (r, g, b), alpha, w, h)

            elif kind in ("arrow", "line"):
                pts: List[Tuple[float, float]] = []
                if ann.get("points"):
                    pts = [(float(p[0]) * w, float(p[1]) * h) for p in ann["points"]]
                else:
                    pts = [(px, py), (px2, py2)]
                if len(pts) >= 2:
                    cr.new_path()
                    cr.move_to(pts[0][0], pts[0][1])
                    for pt in pts[1:]:
                        cr.line_to(pt[0], pt[1])
                    cr.set_line_cap(1)
                    cr.set_line_join(1)
                    cr.set_source_rgba(0.04, 0.06, 0.10, 0.65 * alpha)
                    cr.set_line_width(6.5)
                    cr.stroke_preserve()
                    cr.set_source_rgba(r, g, b, 0.96 * alpha)
                    cr.set_line_width(3.2)
                    cr.stroke()
                    if kind == "arrow":
                        self._draw_arrowhead(
                            cr, pts[-2][0], pts[-2][1], pts[-1][0], pts[-1][1], 15.0, (r, g, b), alpha
                        )
                    mid = pts[len(pts) // 2]
                    self._draw_callout_pill(cr, full_lbl, mid[0], mid[1] - 8.0, (r, g, b), alpha, w, h)

            elif kind == "label":
                pill_text = full_lbl or speaker or "Note"
                self._draw_callout_pill(cr, pill_text, px, py + 12.0, (r, g, b), alpha, w, h)

        cr.restore()
        return False

    def sync(self) -> None:
        self._GLib.idle_add(self._sync_visibility)

    def clear(self) -> Dict[str, Any]:
        return self._state.clear()

    def demo_ping(self, speaker: str = "Figures") -> Dict[str, Any]:
        if not self._state.enabled:
            self._state.set_enabled(True)
        r1 = self._state.add_annotation(
            kind="box",
            x=0.40,
            y=0.38,
            x2=0.60,
            y2=0.56,
            label="Overlay demo region",
            color="cyan",
            duration_s=4.5,
            speaker=speaker,
        )
        self._state.add_annotation(
            kind="point",
            x=0.50,
            y=0.47,
            radius=0.045,
            label="Click-through pointer!",
            color="amber",
            duration_s=4.5,
            speaker=speaker,
        )
        return r1

    def destroy(self) -> None:
        self._destroyed = True
        self._state.unsubscribe(self._on_state_changed)
        self._stop_timer()
        if self._win is not None:
            try:
                self._win.destroy()
            except Exception:
                pass
            self._win = None
            self._darea = None
