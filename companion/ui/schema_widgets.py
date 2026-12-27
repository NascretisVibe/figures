"""Declarative GTK3 parameter grid builder for Voice, Sprite FX, and Motion engines."""

from __future__ import annotations

from companion.engine_settings import get_engine_settings_schema, resolve_engine_params


def build_schema_grid(category, engine_id, values_dict, on_change, Gtk=None):
    """Build a Gtk.Grid of live-bound controls from an engine_settings declarative schema."""
    if Gtk is None:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk as _Gtk

        Gtk = _Gtk

    schema = get_engine_settings_schema(category, engine_id)
    grid = Gtk.Grid(column_spacing=10, row_spacing=8)
    grid.set_border_width(10)
    desc_txt = schema.get("description") or ""
    row_idx = 0
    if desc_txt:
        desc_lbl = Gtk.Label(label=desc_txt, xalign=0.0)
        desc_lbl.set_line_wrap(True)
        grid.attach(desc_lbl, 0, row_idx, 2, 1)
        row_idx += 1
    fields = schema.get("fields") or []
    if not fields:
        none_lbl = Gtk.Label(label="No extra parameters for this engine yet.", xalign=0.0)
        grid.attach(none_lbl, 0, row_idx, 2, 1)
        return grid

    resolved = resolve_engine_params(category, engine_id, {engine_id: dict(values_dict or {})})
    for field in fields:
        key = str(field["key"])
        lbl_txt = str(field.get("label") or key)
        kind = str(field.get("kind") or "text")
        val = resolved.get(key, field.get("default"))
        tip = str(field.get("tooltip") or "")

        def _emit(new_val, k=key):
            values_dict[k] = new_val
            if callable(on_change):
                on_change(k, new_val)

        if kind == "bool":
            w = Gtk.CheckButton(label=lbl_txt)
            w.set_active(bool(val))
            if tip:
                w.set_tooltip_text(tip)
            w.connect("toggled", lambda btn, _cb=_emit: _cb(bool(btn.get_active())))
            grid.attach(w, 0, row_idx, 2, 1)
        elif kind == "choice":
            w = Gtk.ComboBoxText()
            for cid, clbl in field.get("choices") or ():
                w.append(str(cid), str(clbl))
            w.set_active_id(str(val))
            if tip:
                w.set_tooltip_text(tip)
            w.connect("changed", lambda cmb, _cb=_emit: _cb(cmb.get_active_id() or ""))
            grid.attach(Gtk.Label(label=f"{lbl_txt}:", xalign=1.0), 0, row_idx, 1, 1)
            grid.attach(w, 1, row_idx, 1, 1)
        elif kind == "float":
            lo = float(field.get("min", 0.0))
            hi = float(field.get("max", 2.0))
            step = float(field.get("step", 0.05))
            w = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
            w.set_hexpand(True)
            w.set_digits(2)
            w.set_value(max(lo, min(hi, float(val or 0.0))))
            if tip:
                w.set_tooltip_text(tip)
            w.connect("value-changed", lambda sc, _cb=_emit: _cb(round(float(sc.get_value()), 3)))
            grid.attach(Gtk.Label(label=f"{lbl_txt}:", xalign=1.0), 0, row_idx, 1, 1)
            grid.attach(w, 1, row_idx, 1, 1)
        elif kind == "int":
            lo = int(field.get("min", 0))
            hi = int(field.get("max", 100))
            step = max(1, int(field.get("step", 1)))
            w = Gtk.SpinButton.new_with_range(lo, hi, step)
            w.set_value(max(lo, min(hi, int(val or 0))))
            if tip:
                w.set_tooltip_text(tip)
            w.connect("value-changed", lambda sp, _cb=_emit: _cb(int(sp.get_value())))
            grid.attach(Gtk.Label(label=f"{lbl_txt}:", xalign=1.0), 0, row_idx, 1, 1)
            grid.attach(w, 1, row_idx, 1, 1)
        else:
            w = Gtk.Entry()
            w.set_hexpand(True)
            w.set_text(str(val or ""))
            if tip:
                w.set_tooltip_text(tip)
            w.connect("changed", lambda en, _cb=_emit: _cb(en.get_text()))
            grid.attach(Gtk.Label(label=f"{lbl_txt}:", xalign=1.0), 0, row_idx, 1, 1)
            grid.attach(w, 1, row_idx, 1, 1)
        row_idx += 1
    return grid
