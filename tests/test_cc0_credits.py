"""Clean-core tests for CC0 provenance/credits reading and room prop importing."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.cc0_credits import (  # noqa: E402
    format_cc0_credits_text,
    import_cc0_image_to_room,
    load_cc0_sources,
)
from companion.decor import list_custom_furniture  # noqa: E402


class TestCC0Credits(unittest.TestCase):
    def test_load_and_format_cc0_sources_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cc0_dir = root / "assets" / "decor" / "cc0"
            furn_dir = cc0_dir / "furniture"
            furn_dir.mkdir(parents=True)
            real_file = furn_dir / "Lamp.png"
            Image.new("RGBA", (32, 32), (240, 200, 80, 255)).save(real_file)

            manifest = [
                {
                    "local_path": str(real_file),
                    "asset_ref": "opengameart:test-lamp",
                    "title": "Test Lamp",
                    "provider": "opengameart",
                    "kind": "sprite",
                    "creator": "Snabisch",
                    "license": "CC0 1.0",
                    "source_url": "https://opengameart.org/content/test-lamp",
                    "sha256": "abcdef0123456789deadbeef",
                    "size_bytes": real_file.stat().st_size,
                },
                {
                    "local_path": str(furn_dir / "Missing.png"),
                    "asset_ref": "opengameart:missing",
                    "title": "Missing Asset",
                    "provider": "opengameart",
                    "kind": "sprite",
                    "creator": "Nobody",
                    "license": "CC0 1.0",
                    "source_url": "https://opengameart.org/content/missing",
                    "sha256": "0000000000000000",
                    "size_bytes": 0,
                },
            ]
            (cc0_dir / "sources.json").write_text(json.dumps(manifest), encoding="utf-8")

            entries = load_cc0_sources(assets_dir=root / "assets", rooms_dir=root / "rooms")
            self.assertEqual(len(entries), 2)
            self.assertTrue(entries[0]["exists_on_disk"])
            self.assertFalse(entries[1]["exists_on_disk"])

            txt = format_cc0_credits_text(entries)
            self.assertIn("Test Lamp", txt)
            self.assertIn("Snabisch", txt)
            self.assertIn("CC0 1.0", txt)
            self.assertIn("on disk", txt)
            self.assertIn("missing", txt)

            empty_txt = format_cc0_credits_text([])
            self.assertIn("No CC0 asset manifests found", empty_txt)

    def test_import_cc0_image_to_room_preserves_credit_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src_png = root / "cozy_chair.png"
            Image.new("RGBA", (48, 48), (60, 140, 220, 255)).save(src_png)
            rooms = root / "rooms"

            credit = {
                "title": "Cozy Chair",
                "creator": "Artist",
                "license": "CC0 1.0",
                "source_url": "https://opengameart.org/content/cozy-chair",
                "asset_ref": "opengameart:cozy-chair",
                "provider": "opengameart",
            }
            res = import_cc0_image_to_room(
                src_png,
                "pepako_puppet",
                label="Cozy CC0 Chair",
                layer="back",
                slot="left",
                rooms_dir=rooms,
                credit=credit,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["item"]["id"], "cc0_cozy_chair")
            self.assertTrue(Path(res["path"]).is_file())
            with Image.open(res["path"]) as im:
                self.assertEqual(im.size, (256, 256))
                self.assertEqual(im.mode, "RGBA")

            custom_list = list_custom_furniture("pepako_puppet", rooms_dir=rooms)
            self.assertEqual(len(custom_list), 1)
            self.assertEqual(custom_list[0]["id"], "cc0_cozy_chair")

            sj = rooms / "pepako_puppet" / "decor" / "cc0" / "sources.json"
            sm = rooms / "pepako_puppet" / "decor" / "cc0" / "SOURCES.md"
            self.assertTrue(sj.is_file())
            self.assertTrue(sm.is_file())
            loaded = load_cc0_sources(assets_dir=root / "no_assets", rooms_dir=rooms)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["creator"], "Artist")
            self.assertTrue(loaded[0]["exists_on_disk"])


if __name__ == "__main__":
    unittest.main()
