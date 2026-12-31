"""Tests for on-screen pointer overlay, JDownloader 2 helper, and grounded web search."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.request
import zipfile

from companion.agent_tools import execute_agent_tool, get_gemini_tool_declarations
from companion.grounded_search import (
    GROUNDING_NOTE,
    grounded_web_search,
    search_duckduckgo_html,
    search_wikipedia_api,
)
from companion.jdownloader_tool import (
    delete_crawljob,
    diagnose_jdownloader_setup,
    execute_jdownloader_action,
    extract_supported_urls,
    find_jdownloader_dir,
    queue_crawljob,
)
from companion.screen_overlay import (
    MAX_OVERLAY_ANNOTATIONS,
    ScreenOverlayState,
    get_default_overlay_state,
    render_coordinate_grid_jpeg,
    resolve_overlay_color,
)
from companion.server import CompanionIPCServer
from companion.ui.mascot_menu import visible_workshop_features


class _FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


class _FakeHTTPResp:
    def __init__(self, body: str) -> None:
        self._bytes = body.encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self) -> "_FakeHTTPResp":
        return self

    def __exit__(self, *_exc) -> None:
        return None


class ScreenOverlayTests(unittest.TestCase):
    def test_clamping_aliases_colors_and_cap(self) -> None:
        clk = _FakeClock()
        ov = ScreenOverlayState(clock=clk)
        self.assertEqual(resolve_overlay_color("amber"), (1.0, 0xB0 / 255.0, 0.0))
        self.assertEqual(resolve_overlay_color("#0f0"), (0.0, 1.0, 0.0))

        r1 = ov.add_annotation("highlight", x=-0.5, y=1.8, duration_s=0.1, color="cyan", label="btn")
        self.assertTrue(r1["ok"])
        ann = r1["annotation"]
        self.assertEqual(ann["kind"], "circle")
        self.assertEqual((ann["x"], ann["y"]), (0.0, 1.0))
        self.assertEqual(ann["duration_s"], 1.0)

        r2 = ov.add_annotation("rect", x=0.2, y=0.2, x2=0.8, y2=0.7, duration_s=999.0)
        self.assertEqual(r2["annotation"]["kind"], "box")
        self.assertEqual(r2["annotation"]["duration_s"], 30.0)

        for i in range(MAX_OVERLAY_ANNOTATIONS + 5):
            ov.add_annotation("point", x=0.1 * (i % 9), y=0.5, label=f"p{i}")
        self.assertEqual(len(ov.active_annotations()), MAX_OVERLAY_ANNOTATIONS)

    def test_fade_expiry_clear_and_disable(self) -> None:
        clk = _FakeClock(10.0)
        ov = ScreenOverlayState(clock=clk)
        a = ov.add_annotation("point", 0.5, 0.5, duration_s=4.0)["annotation"]
        b = ov.add_annotation("label", 0.2, 0.3, label="keep", duration_s=4.0)["annotation"]

        # At t=0: fade-in alpha is 0.0
        cur0 = ov.active_annotations()
        self.assertAlmostEqual(cur0[0]["alpha"], 0.0, places=3)

        # Mid-life: alpha is 1.0
        clk.advance(1.5)
        cur_mid = ov.active_annotations()
        self.assertAlmostEqual(cur_mid[0]["alpha"], 1.0, places=3)

        # Fade-out near end (0.6s remaining < 1.2s fade-out)
        clk.advance(1.9)
        cur_end = ov.active_annotations()
        self.assertAlmostEqual(cur_end[0]["alpha"], 0.5, places=2)

        # Clear single item
        res_one = ov.clear(a["id"])
        self.assertEqual(res_one["cleared"], 1)
        self.assertEqual(len(ov.active_annotations()), 1)
        self.assertEqual(ov.active_annotations()[0]["id"], b["id"])

        # Advance past expiry
        clk.advance(2.0)
        self.assertFalse(ov.has_active())

        # Disabled state blocks new entries and clears existing ones
        ov.add_annotation("point", 0.5, 0.5, duration_s=5.0)
        ov.set_enabled(False)
        self.assertFalse(ov.has_active())
        self.assertFalse(ov.add_annotation("point", 0.5, 0.5)["ok"])

    def test_agent_tool_and_ipc_overlay_endpoint(self) -> None:
        ov = get_default_overlay_state()
        ov.set_enabled(True)
        ov.clear()
        try:
            res_pt = execute_agent_tool(
                "screen_overlay",
                {"action": "point", "x": 0.4, "y": 0.6, "label": "Click here", "color": "amber"},
                app_id="pepako_puppet",
            )
            self.assertTrue(res_pt["ok"])
            self.assertEqual(res_pt["annotation"]["kind"], "point")

            res_st = execute_agent_tool("screen_overlay", {"action": "status"}, app_id="pepako_puppet")
            self.assertEqual(res_st["active_count"], 1)

            res_clr = execute_agent_tool("screen_overlay", {"action": "clear"}, app_id="pepako_puppet")
            self.assertEqual(res_clr["cleared"], 1)

            srv = CompanionIPCServer(host="127.0.0.1", port=0)
            port = srv.start()
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/overlay",
                    data=json.dumps({"kind": "circle", "x": 0.3, "y": 0.4, "label": "IPC ping"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3.0) as resp:
                    doc = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(doc["ok"])
                self.assertEqual(doc["active_count"], 1)

                clr_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/overlay",
                    data=json.dumps({"action": "clear"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(clr_req, timeout=3.0) as resp:
                    clr_doc = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(clr_doc["cleared"], 1)
            finally:
                srv.stop()
        finally:
            ov.clear()
            ov.set_enabled(True)

    def test_render_coordinate_grid_and_capture_screen_tool(self) -> None:
        import base64
        import io
        from PIL import Image

        sample = Image.new("RGB", (640, 360), (40, 50, 70))
        for grid_flag in (True, False):
            b64, ow, oh = render_coordinate_grid_jpeg(sample, max_edge=480, draw_grid=grid_flag)
            self.assertEqual((ow, oh), (640, 360))
            raw = base64.b64decode(b64)
            with Image.open(io.BytesIO(raw)) as dec:
                self.assertEqual(dec.format, "JPEG")
                self.assertLessEqual(max(dec.size), 480)

        with patch("companion.watcher.capture_desktop_screen_image", return_value=sample):
            res_ok = execute_agent_tool("screen_overlay", {"action": "capture_screen"}, app_id="pepako_puppet")
        self.assertTrue(res_ok["ok"])
        self.assertEqual((res_ok["width"], res_ok["height"]), (640, 360))
        self.assertEqual(res_ok["_attach_image_mime"], "image/jpeg")
        self.assertTrue(res_ok["_attach_image_b64"])

        with patch("companion.watcher.capture_desktop_screen_image", return_value=None):
            res_fail = execute_agent_tool("screen_overlay", {"action": "capture_screen"}, app_id="pepako_puppet")
        self.assertFalse(res_fail["ok"])

    def test_visible_workshop_features_context_aware(self) -> None:
        # Standalone clean-mode companion without bridge stays lean
        plain = visible_workshop_features("gimp", ui_mode="clean", room_enabled=False, has_bridge=False)
        for key in (
            "show_jdownloader",
            "show_peer_hub",
            "show_kami_hub",
            "show_studio",
            "show_bridge_setup",
            "show_room_design",
        ):
            self.assertFalse(plain[key], f"Expected {key}=False for plain clean gimp")

        # Kit (firefox with bridge) shows JDownloader & Bridge Setup, hides Kami/Peer hubs
        kit = visible_workshop_features("firefox", ui_mode="clean", room_enabled=False, has_bridge=True)
        self.assertTrue(kit["show_jdownloader"])
        self.assertTrue(kit["show_bridge_setup"])
        self.assertFalse(kit["show_kami_hub"])
        self.assertFalse(kit["show_peer_hub"])

        # Kami (pepako_puppet) keeps all tester & orchestrator tools
        kami = visible_workshop_features("pepako_puppet", ui_mode="clean", room_enabled=False, has_bridge=False)
        for key in kami:
            self.assertTrue(kami[key], f"Expected {key}=True for Kami")

        # Workshop mode reveals all tools for any companion
        ws = visible_workshop_features("gimp", ui_mode="workshop", room_enabled=False, has_bridge=False)
        for key in ws:
            self.assertTrue(ws[key], f"Expected {key}=True in workshop mode")


class JDownloaderToolTests(unittest.TestCase):
    def _make_jd(self, root: Path, name: str = ".jd", with_fw: bool = False) -> Path:
        jd = root / name
        (jd / "cfg").mkdir(parents=True)
        (jd / "extensions").mkdir(parents=True)
        (jd / "JDownloader.jar").write_bytes(b"jar")
        if with_fw:
            (jd / "extensions" / "JD2FolderWatch.jar").write_bytes(b"fw")
        with zipfile.ZipFile(jd / "cfg" / "downloadList.zip", "w") as zf:
            zf.writestr("00", json.dumps({"name": "Assets", "downloadFolder": str(root / "dl"), "enabled": True}))
            zf.writestr("00_00", json.dumps({"name": "pack.zip", "host": "example.org", "size": 2048}))
        return jd

    def test_extract_supported_urls_messy_text_and_rejections(self) -> None:
        raw = """
        Check out [this zip](https://example.com/archive.zip), and also https://example.com/archive.zip!
        Mirror: (ftp://files.example.org/pack.tar.gz).
        Magnet: magnet:?xt=urn:btih:ABCDEF123456
        Bad: javascript:alert(1)
        Local: file:///etc/passwd
        Short: https://bit.ly/abc123
        """
        res = extract_supported_urls(raw)
        self.assertTrue(res["ok"])
        self.assertEqual(
            res["urls"],
            [
                "https://example.com/archive.zip",
                "ftp://files.example.org/pack.tar.gz",
                "magnet:?xt=urn:btih:ABCDEF123456",
                "https://bit.ly/abc123",
            ],
        )
        self.assertEqual(len(res["rejected"]), 2)
        self.assertTrue(any("shortened" in w.lower() for w in res["warnings"]))

    def test_find_diagnose_security_and_delete_crawljob(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            jd_native = self._make_jd(root, ".jd", with_fw=False)
            self.assertEqual(find_jdownloader_dir(jd_native), jd_native)

            jd_flatpak = self._make_jd(root / "fp", "jd2", with_fw=True)
            self.assertEqual(find_jdownloader_dir(jd_flatpak), jd_flatpak)

            with patch("companion.jdownloader_tool.has_flatpak_jdownloader", return_value=False):
                diag = diagnose_jdownloader_setup(jd_dir=jd_native)
            self.assertFalse(diag["ready_for_folderwatch"])
            self.assertTrue(any("FolderWatch" in t for t in diag["fix_tips"]))

            with patch("companion.jdownloader_tool.has_flatpak_jdownloader", return_value=False):
                diag_fw = diagnose_jdownloader_setup(jd_dir=jd_flatpak)
            self.assertTrue(diag_fw["ready_for_folderwatch"])

            allowed = root / "storage"
            allowed.mkdir()
            self.assertFalse(queue_crawljob(["https://example.com/a.zip"], download_folder="/etc/evil", jd_dir=jd_flatpak)["ok"])
            self.assertFalse(
                queue_crawljob(
                    ["https://example.com/a.zip"],
                    download_folder=str(root / "outside"),
                    jd_dir=jd_flatpak,
                    allowed_roots=[allowed],
                )["ok"]
            )
            ok = queue_crawljob(
                ["https://example.com/a.zip"],
                package_name="TestPkg",
                download_folder=str(allowed),
                jd_dir=jd_flatpak,
                allowed_roots=[allowed],
            )
            self.assertTrue(ok["ok"])
            job_name = Path(ok["crawljob_path"]).name

            # Traversal rejected
            self.assertFalse(delete_crawljob("../evil.crawljob", jd_dir=jd_flatpak)["ok"])
            self.assertFalse(delete_crawljob("notes.txt", jd_dir=jd_flatpak)["ok"])
            self.assertTrue(delete_crawljob(job_name, jd_dir=jd_flatpak)["ok"])

            # Action dispatch extract_urls
            ext = execute_jdownloader_action("jdownloader_extract_urls", {"text": "See https://example.org/file.7z."})
            self.assertEqual(ext["urls"], ["https://example.org/file.7z"])

            # Agent tool dispatch works for Kami & Kit
            t_res = execute_agent_tool(
                "jdownloader_tool",
                {"action": "extract_urls", "text": "Grab https://example.org/demo.zip!"},
                app_id="pepako_puppet",
            )
            self.assertEqual(t_res["urls"], ["https://example.org/demo.zip"])


class GroundedWebSearchTests(unittest.TestCase):
    def test_auto_prefers_gemini_grounding_when_key_present(self) -> None:
        def _fake_gem(query: str, api_key: str, model: str):
            self.assertEqual(api_key, "fake-key")
            return {
                "ok": True,
                "backend": "gemini_google_search",
                "query": query,
                "summary": "Python 3.13 released.",
                "results": [],
                "sources": [{"title": "python.org", "url": "https://www.python.org/"}],
                "search_queries": [query],
                "grounding_note": GROUNDING_NOTE,
            }

        res = grounded_web_search(
            "python 3.13",
            mode="auto",
            config={"gemini_api_key": "fake-key"},
            gemini_fn=_fake_gem,
            ddg_fn=lambda **_k: self.fail("DDG should not be called when Gemini grounding succeeds"),
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["backend"], "gemini_google_search")
        self.assertEqual(res["sources"][0]["url"], "https://www.python.org/")
        self.assertEqual(res["grounding_note"], GROUNDING_NOTE)

    def test_ddg_html_parser_decodes_uddg_and_wiki_fallback(self) -> None:
        sample_html = """
        <div class="result">
          <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.python.org%2F3%2F&amp;rut=abc">Python 3 Docs</a>
          <a class="result__snippet">Official <b>Python</b> documentation.</a>
        </div>
        """
        ddg = search_duckduckgo_html("python docs", opener=lambda *_a, **_k: _FakeHTTPResp(sample_html))
        self.assertTrue(ddg["ok"])
        self.assertEqual(ddg["sources"][0]["url"], "https://docs.python.org/3/")
        self.assertIn("Official Python documentation", ddg["results"][0]["snippet"])

        wiki_json = json.dumps(
            {
                "query": {
                    "search": [
                        {"title": "GTK", "snippet": "A <span>cross-platform</span> widget toolkit."}
                    ]
                }
            }
        )
        wiki = search_wikipedia_api("GTK", opener=lambda *_a, **_k: _FakeHTTPResp(wiki_json))
        self.assertTrue(wiki["ok"])
        self.assertEqual(wiki["sources"][0]["url"], "https://en.wikipedia.org/wiki/GTK")
        self.assertEqual(wiki["results"][0]["snippet"], "A cross-platform widget toolkit.")

        # Auto mode falls back Gemini -> DDG -> Wikipedia
        fb = grounded_web_search(
            "GTK toolkit",
            mode="auto",
            config={"gemini_api_key": "bad-key"},
            gemini_fn=lambda **_k: {"ok": False, "error": "quota"},
            ddg_fn=lambda **_k: {"ok": False, "error": "blocked"},
            wiki_fn=lambda query, max_results: wiki,
        )
        self.assertTrue(fb["ok"])
        self.assertEqual(fb["backend"], "wikipedia_api")

    def test_universal_tool_declarations_and_agent_dispatch(self) -> None:
        for aid in ("gimp", "pepako_puppet", "firefox"):
            names = {d["name"] for d in get_gemini_tool_declarations(aid)}
            self.assertIn("screen_overlay", names)
            self.assertIn("grounded_web_search", names)
        with patch(
            "companion.grounded_search.grounded_web_search",
            return_value={
                "ok": True,
                "backend": "wikipedia_api",
                "query": "Cairo",
                "summary": "Cairo 2D graphics library.",
                "results": [],
                "sources": [{"title": "Cairo", "url": "https://en.wikipedia.org/wiki/Cairo_(graphics)"}],
                "search_queries": ["Cairo"],
                "grounding_note": GROUNDING_NOTE,
            },
        ):
            res = execute_agent_tool("grounded_web_search", {"query": "Cairo"}, app_id="gimp")
        self.assertTrue(res["ok"])
        self.assertEqual(res["backend"], "wikipedia_api")


if __name__ == "__main__":
    unittest.main()
