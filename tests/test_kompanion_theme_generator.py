"""Tests for Kompanion Theme Set Generator, Google Search Grounding, Nano Banana 3 & KDE Store helpers."""

from __future__ import annotations

import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
_SHARED_DIR = _REPO_ROOT / "shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))

from ai_lab.providers import ProviderError, _gemini_generate_content  # noqa: E402
from companion.kameleon_tools import (  # noqa: E402
    install_kameleon_store_addon,
    search_kameleon_store,
)
from companion.theme_generator import (  # noqa: E402
    _contrast_ratio,
    build_plasma6_colors_text,
    generate_theme_set_blueprint,
    generate_wallpaper_with_nano_banana,
    materialize_theme_set_in_kameleon,
    search_store_for_blueprint,
)


class KompanionThemeGeneratorTests(unittest.TestCase):
    def test_google_search_grounding_payload_extraction_and_retry(self) -> None:
        captured_payloads = []

        def fake_http(url, method="GET", payload=None, headers=None, timeout=45):
            captured_payloads.append(payload)
            return {
                "candidates": [
                    {
                        "content": {"parts": [{"text": '{"ok": true}'}]},
                        "groundingMetadata": {
                            "webSearchQueries": ["best plasma 6 glass themes"],
                            "groundingChunks": [
                                {"web": {"title": "KDE Store", "uri": "https://store.kde.org/p/123"}},
                                {"web": {"title": "KDE Store Dup", "uri": "https://store.kde.org/p/123"}},
                                {"web": {"title": "Plasma Docs", "uri": "https://develop.kde.org/docs/plasma"}},
                            ],
                        },
                    }
                ]
            }

        with patch("ai_lab.providers._http_json", side_effect=fake_http):
            res = _gemini_generate_content(
                api_key="test-key",
                model="gemini-4-helium",
                system_prompt="sys",
                parts=[{"text": "hi"}],
                enable_google_search=True,
            )
        self.assertEqual(captured_payloads[0].get("tools"), [{"google_search": {}}])
        self.assertEqual(res["search_queries"], ["best plasma 6 glass themes"])
        self.assertEqual(len(res["grounding_sources"]), 2)
        self.assertEqual(res["grounding_sources"][0]["url"], "https://store.kde.org/p/123")

        # Fallback retry when model rejects tools
        attempts = []

        def fake_http_reject_tools(url, method="GET", payload=None, headers=None, timeout=45):
            attempts.append("tools" in payload)
            if "tools" in payload:
                raise ProviderError("HTTP 400: google_search tool is not supported")
            return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

        with patch("ai_lab.providers._http_json", side_effect=fake_http_reject_tools):
            res2 = _gemini_generate_content(
                api_key="test-key",
                model="gemini-4-helium",
                system_prompt="",
                parts=[{"text": "hi"}],
                enable_google_search=True,
            )
        self.assertEqual(attempts, [True, False])
        self.assertEqual(res2["text"], "ok")
        self.assertEqual(res2["grounding_sources"], [])

    def test_blueprint_wcag_repair_store_helpers_wallpaper_and_materialize(self) -> None:
        bad_palette_reply = {
            "text": json.dumps(
                {
                    "theme_name": "Emerald Glass",
                    "slug": "Emerald Glass!!",
                    "vibe_summary": "Crisp frosted emerald Plasma 6 setup.",
                    "is_dark": True,
                    "palette": {
                        "window_bg": "#101418",
                        "window_fg": "#12161a",  # intentionally unreadable black-on-black
                        "accent": "#008f5a",
                        "selection_fg": "#008050",  # intentionally unreadable
                    },
                    "wallpaper_prompt": "Translucent emerald glass hills at twilight",
                    "icon_style_prompt": "Rounded frosted emerald glass icons",
                    "store_queries": [
                        {"category": "plasma_style", "query": "glass"},
                        {"category": "unsafe_cat", "query": "nope"},
                    ],
                    "kconfig_notes": ["Enable KWin Blur effect."],
                }
            ),
            "grounding_sources": [{"title": "KDE Store", "url": "https://store.kde.org/"}],
            "search_queries": ["emerald plasma 6 theme"],
            "model": "gemini-4-helium",
        }

        bp = generate_theme_set_blueprint(
            "emerald glass theme",
            api_key="dummy",
            chat_fn=lambda **_kw: bad_palette_reply,
        )
        self.assertEqual(bp["slug"], "emerald-glass")
        self.assertGreaterEqual(_contrast_ratio(bp["palette"]["window_fg"], bp["palette"]["window_bg"]), 4.5)
        self.assertGreaterEqual(_contrast_ratio(bp["palette"]["selection_fg"], bp["palette"]["accent"]), 4.5)
        self.assertEqual(len(bp["store_queries"]), 1)
        self.assertEqual(bp["store_queries"][0]["category"], "plasma_style")

        # Mocked kameleon store CLI search & install
        def fake_runner(cmd, **_kw):
            if "search" in cmd:
                return SimpleNamespace(
                    returncode=0,
                    stderr="",
                    stdout=json.dumps(
                        {
                            "items": [
                                {"content_id": "12345", "name": "Emerald Glass Plasma", "author": "alice"},
                                {"content_id": "12345", "name": "Duplicate Item", "author": "alice"},
                            ]
                        }
                    ),
                )
            if "install" in cmd:
                return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps({"installed": True}))
            return SimpleNamespace(returncode=1, stderr="unexpected", stdout="")

        sres = search_kameleon_store("plasma_style", "glass", runner=fake_runner)
        self.assertTrue(sres["ok"])
        found = search_store_for_blueprint(bp, runner=fake_runner)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["content_id"], "12345")

        bad_inst = install_kameleon_store_addon("not-a-number", runner=fake_runner)
        self.assertFalse(bad_inst["ok"])
        ok_inst = install_kameleon_store_addon("12345", category="plasma_style", runner=fake_runner)
        self.assertTrue(ok_inst["ok"])

        with tempfile.TemporaryDirectory() as tmp:
            fake_png = b"\x89PNG\r\n\x1a\nFAKEPNG"
            wp_path = Path(tmp) / "wall.png"
            wp_res = generate_wallpaper_with_nano_banana(
                bp["wallpaper_prompt"],
                api_key="dummy",
                output_path=wp_path,
                generate_fn=lambda **_kw: {"images": [{"data": base64.b64encode(fake_png).decode("ascii")}]},
            )
            self.assertTrue(wp_res["ok"])
            self.assertEqual(wp_path.read_bytes(), fake_png)

            colors_txt = build_plasma6_colors_text(bp)
            for grp in (
                "[Colors:Window]",
                "[Colors:View]",
                "[Colors:Button]",
                "[Colors:Selection]",
                "[Colors:Tooltip]",
                "[Colors:Complementary]",
                "[Colors:Header]",
            ):
                self.assertIn(grp, colors_txt)

            mat = materialize_theme_set_in_kameleon(
                bp,
                wallpaper_path=wp_path,
                store_items=found,
                data_home=Path(tmp) / "share",
            )
            self.assertTrue(mat["ok"])
            self.assertTrue(Path(mat["colors_path"]).is_file())
            self.assertTrue(Path(mat["blueprint_path"]).is_file())
            saved_bp = json.loads(Path(mat["blueprint_path"]).read_text(encoding="utf-8"))
            self.assertEqual(saved_bp["scheme_id"], "emerald_glass")
            self.assertEqual(len(saved_bp["store_items"]), 1)


if __name__ == "__main__":
    unittest.main()
