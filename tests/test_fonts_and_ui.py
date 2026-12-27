"""Unit tests for custom Google Fonts loader, bubble font resolution, and GTK3 widget visibility helper."""

from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion import (  # noqa: E402
    DEFAULT_COMPANION_FONTS,
    discover_external_fonts,
    install_font_symlinks,
    prune_broken_font_symlinks,
    resolve_bubble_font,
    resolve_external_audio_root,
)
import companion.speech as speech_mod  # noqa: E402


class TestFontsAndGtkHelpers(unittest.TestCase):
    def test_discover_and_symlink_fonts_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ext = root / "other"
            (ext / "Coiny").mkdir(parents=True)
            (ext / "Playpen_Sans" / "static").mkdir(parents=True)
            f_coiny = ext / "Coiny" / "Coiny-Regular.ttf"
            f_play = ext / "Playpen_Sans" / "PlaypenSans-VariableFont_wght.ttf"
            f_static = ext / "Playpen_Sans" / "static" / "PlaypenSans-Bold.ttf"
            f_coiny.write_bytes(b"\x00\x01\x00\x00")
            f_play.write_bytes(b"\x00\x01\x00\x00")
            f_static.write_bytes(b"\x00\x01\x00\x00")

            found = discover_external_fonts(external_root=ext)
            self.assertIn("Coiny", found)
            # Prefers top-level variable font over static/ duplicate
            self.assertTrue(any("Playpen" in k for k in found))

            dest = root / "fonts_install"
            n1 = install_font_symlinks(found, target_dir=dest, run_fc_cache=False)
            self.assertGreaterEqual(n1, 2)
            self.assertTrue((dest / "Coiny-Regular.ttf").is_symlink())
            self.assertEqual((dest / "Coiny-Regular.ttf").resolve(), f_coiny.resolve())

            # Second run is idempotent (0 new changes)
            n2 = install_font_symlinks(found, target_dir=dest, run_fc_cache=False)
            self.assertEqual(n2, 0)

    def test_resolve_bubble_font_defaults_and_overrides(self):
        avail = {"Coiny", "Playpen Sans", "Offside", "Major Mono Display"}
        self.assertEqual(resolve_bubble_font("gimp", {}, avail), DEFAULT_COMPANION_FONTS["gimp"])
        self.assertEqual(resolve_bubble_font("krita", {}, avail), ("Playpen Sans", 11))
        self.assertEqual(resolve_bubble_font("antigravity_tan", {}, avail), ("Offside", 11))
        self.assertEqual(resolve_bubble_font("antigravity_carbon", {}, avail), ("Major Mono Display", 10))

        # Explicit room_decor override wins
        self.assertEqual(
            resolve_bubble_font("gimp", {"bubble_font": "Permanent Marker", "bubble_font_size": 12}, avail),
            ("Permanent Marker", 12),
        )

    def test_prune_broken_font_symlinks_and_resolve_external_audio_root(self):
        import json
        import os

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / "fonts_install"
            dest.mkdir()
            good_font = root / "GoodFont-Regular.ttf"
            good_font.write_bytes(b"\x00\x01\x00\x00")
            good_link = dest / "GoodFont-Regular.ttf"
            bad_link = dest / "MissingFont-Regular.ttf"
            os.symlink(str(good_font), str(good_link))
            os.symlink(str(root / "does_not_exist.ttf"), str(bad_link))

            removed = prune_broken_font_symlinks(target_dir=dest, run_fc_cache=False)
            self.assertEqual(removed, 1)
            self.assertFalse(bad_link.is_symlink())
            self.assertTrue(good_link.is_symlink())

            # Test resolve_external_audio_root fallback to Storage Room
            storage = root / "storage_room"
            nested = storage / "other stuff"
            nested.mkdir(parents=True)
            cfg_file = root / "config.json"
            cfg_file.write_text(
                json.dumps({"companion_storage_room_dir": str(storage)}),
                encoding="utf-8",
            )
            explicit = root / "explicit_audio"
            old_default = speech_mod.DEFAULT_EXTERNAL_AUDIO_ROOT
            try:
                speech_mod.DEFAULT_EXTERNAL_AUDIO_ROOT = root / "moved_desktop_other_stuff"
                self.assertEqual(resolve_external_audio_root(explicit_root=explicit, config_path=cfg_file), explicit)
                self.assertEqual(resolve_external_audio_root(config_path=cfg_file), nested)
                nested.rmdir()
                self.assertEqual(resolve_external_audio_root(config_path=cfg_file), storage)
            finally:
                speech_mod.DEFAULT_EXTERNAL_AUDIO_ROOT = old_default

    def test_gtk3_no_show_all_visibility_and_menu_attach(self):
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk

        win = Gtk.Window()
        box = Gtk.Box()
        lbl = Gtk.Label(label="hello")
        box.pack_start(lbl, True, True, 0)
        box.set_no_show_all(True)
        win.add(box)
        win.show_all()
        self.assertFalse(box.get_visible())

        # Replicate _show_widget_tree
        box.set_no_show_all(False)
        box.show_all()
        box.set_no_show_all(True)
        self.assertTrue(box.get_visible())
        self.assertTrue(lbl.get_visible())

        menu = Gtk.Menu()
        menu.append(Gtk.MenuItem(label="Test"))
        menu.attach_to_widget(win, None)
        menu.show_all()
        menu.destroy()
        win.destroy()


if __name__ == "__main__":
    unittest.main()
