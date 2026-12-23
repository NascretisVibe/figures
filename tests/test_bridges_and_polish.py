"""Tests for Figures app bridges, installer, built-in mini-apps, and pack server polish."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED = REPO_ROOT / "shared"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

from bridges.audacity.figures_audacity_bridge import parse_audacity_tracks_info  # noqa: E402
from bridges.common import check_health, push_event, push_override, push_state, resolve_ipc_port  # noqa: E402
from bridges.firefox.figures_firefox_bridge import build_firefox_payload  # noqa: E402
from bridges.inkscape.figures_inkscape_sync import inspect_svg_file  # noqa: E402
from bridges.kde.figures_kde_bridge import parse_kdeglobals  # noqa: E402
from bridges.krita.figures_krita_bridge import summarize_krita_document  # noqa: E402
from companion.interactions import AutonomyScheduler  # noqa: E402
from companion.mini_apps import BUILTIN_MINI_APPS, load_mini_app_manifest  # noqa: E402
from companion.pack_manager import (  # noqa: E402
    export_clean_figures_repo,
    export_private_pack_server,
    fetch_remote_pack_index,
    install_remote_pack,
    load_clean_release_defaults,
)
from companion.rooms import ensure_room  # noqa: E402
from companion.server import CompanionIPCServer  # noqa: E402
from scripts import install_bridges  # noqa: E402


class TestBridgesAndCommonIPC(unittest.TestCase):
    def test_common_ipc_roundtrip_against_server(self):
        states = []
        events = []
        srv = CompanionIPCServer(
            host="127.0.0.1",
            port=0,
            on_state=states.append,
            on_event=events.append,
        )
        port = srv.start()
        try:
            self.assertTrue(check_health(port=port))
            self.assertTrue(push_state("krita", "2048x2048 RGBA", image_name="hero.kra", port=port))
            self.assertTrue(push_event("krita", "document_saved", detail="hero.kra", port=port))
            self.assertTrue(push_override("firefox", overrides={"sprite_style": "incognito"}, port=port))

            self.assertEqual(len(states), 1)
            self.assertEqual(states[0]["app"], "krita")
            self.assertEqual(states[0]["image_name"], "hero.kra")

            self.assertEqual(len(events), 2)
            self.assertEqual(events[0]["event"], "document_saved")
            self.assertEqual(events[1]["event"], "bridge_override")
            self.assertEqual(events[1]["bridge_overrides"]["sprite_style"], "incognito")
        finally:
            srv.stop()

        self.assertFalse(check_health(port=port, timeout=0.2))

    def test_resolve_ipc_port_from_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.json"
            cfg.write_text(json.dumps({"companion_port": 19123}), encoding="utf-8")
            self.assertEqual(resolve_ipc_port(config_path=cfg), 19123)

    def test_bridge_parsers_and_helpers(self):
        # Krita
        k = summarize_krita_document(
            "dragon.kra",
            1920,
            1080,
            "RGBA",
            "U8",
            7,
            active_layer_name="Lineart",
            active_layer_type="paintlayer",
            active_layer_opacity=128,
        )
        self.assertEqual(k["app"], "krita")
        self.assertEqual(k["image_name"], "dragon.kra")
        self.assertIn("1920x1080px", k["summary"])
        self.assertIn("7 layer(s)", k["summary"])
        self.assertIn("Lineart", k["summary"])
        self.assertIn("50%", k["summary"])

        # Inkscape
        svg_text = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" '
            'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
            'width="512" height="512" viewBox="0 0 512 512">\n'
            '  <g inkscape:groupmode="layer" inkscape:label="Background">\n'
            '    <rect x="0" y="0" width="512" height="512"/>\n'
            '  </g>\n'
            '  <g inkscape:groupmode="layer" inkscape:label="Ink">\n'
            '    <path d="M0 0 L10 10"/>\n'
            '    <path d="M10 0 L20 20"/>\n'
            '    <text>Hi</text>\n'
            '  </g>\n'
            '</svg>\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            svg_path = Path(tmp) / "test.svg"
            svg_path.write_text(svg_text, encoding="utf-8")
            info = inspect_svg_file(svg_path)
            self.assertEqual(info["app"], "inkscape")
            self.assertEqual(info["layer_count"], 2)
            self.assertEqual(info["layers"], ["Background", "Ink"])
            self.assertEqual(info["paths"], 2)
            self.assertEqual(info["shapes"], 1)
            self.assertEqual(info["texts"], 1)
            self.assertEqual(info["viewBox"], "0 0 512 512")

        # Audacity
        aud_raw = (
            '[\n'
            '  {"name": "Vocals", "kind": "wave", "rate": 48000, "channels": 1, "end": 42.5},\n'
            '  {"name": "Bed", "kind": "wave", "rate": 48000, "channels": 2, "end": 60.0}\n'
            ']\nBatchCommand finished: OK\n'
        )
        aud = parse_audacity_tracks_info(aud_raw)
        self.assertEqual(aud["track_count"], 2)
        self.assertAlmostEqual(aud["max_duration_s"], 60.0)
        self.assertIn("Vocals", aud["summary"])
        self.assertIn("60.0s", aud["summary"])

        # Firefox
        ff_norm = build_firefox_payload(["Docs — Mozilla Firefox"], is_private=False)
        self.assertFalse(ff_norm["incognito"])
        self.assertTrue(ff_norm["override_payload"]["clear_overrides"])
        ff_priv = build_firefox_payload(["Mozilla Firefox Private Browsing"], is_private=False)
        self.assertTrue(ff_priv["incognito"])
        self.assertTrue(ff_priv["override_payload"]["incognito"])
        self.assertFalse(ff_priv["override_payload"]["clear_overrides"])

        # KDE Plasma
        kde_txt = (
            "[General]\nColorScheme=BreezeDark\n"
            "[Icons]\nTheme=Papirus-Dark\n"
            "[KDE]\nLookAndFeelPackage=org.kde.breezedark.desktop\nwidgetStyle=breeze\n"
        )
        kde = parse_kdeglobals(kde_txt)
        self.assertEqual(kde["color_scheme"], "BreezeDark")
        self.assertEqual(kde["icon_theme"], "Papirus-Dark")
        self.assertEqual(kde["look_and_feel"], "org.kde.breezedark.desktop")
        self.assertEqual(kde["widget_style"], "breeze")
        self.assertIn("BreezeDark", kde["summary"])

    def test_install_bridges_lifecycle_in_temp_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_home.mkdir()
            for target in install_bridges.TARGETS:
                written = install_bridges.install_bridge(target, home=fake_home)
                self.assertTrue(written)
            st = install_bridges.get_bridge_status(home=fake_home)
            self.assertTrue(all(st.values()), f"Expected all installed: {st}")
            for target in install_bridges.TARGETS:
                install_bridges.uninstall_bridge(target, home=fake_home)
            st_after = install_bridges.get_bridge_status(home=fake_home)
            self.assertFalse(any(st_after.values()), f"Expected all removed: {st_after}")


class TestPackServerAuthAndMiniApps(unittest.TestCase):
    def test_relative_url_and_bearer_auth_on_pack_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            srv_dir = root / "srv"
            ext_packs = root / "packs"
            srv_dir.mkdir()

            # Build a tiny valid pack zip with relative filename in index.json
            zip_path = srv_dir / "tiny.companionpack.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("manifest.json", json.dumps({"id": "tiny", "name": "Tiny", "companions": ["tiny_bot"]}))
                zf.writestr("tiny_bot/pack.json", json.dumps({"app_id": "tiny_bot", "mascot_name": "Tiny"}))
            index_doc = {
                "schema": "ai-companion-registry/v1",
                "packs": [{"id": "tiny", "name": "Tiny", "filename": zip_path.name, "url": zip_path.name}],
            }
            (srv_dir / "index.json").write_text(json.dumps(index_doc), encoding="utf-8")

            seen_auth = []
            secret = "test-secret-token"

            class _AuthHandler(BaseHTTPRequestHandler):
                def log_message(self, format, *args):  # noqa: A002
                    return

                def do_GET(self):  # noqa: N802
                    auth = self.headers.get("Authorization", "")
                    seen_auth.append(auth)
                    if auth != f"Bearer {secret}":
                        self.send_response(401)
                        self.end_headers()
                        return
                    rel = self.path.lstrip("/")
                    fpath = srv_dir / rel
                    if not fpath.is_file():
                        self.send_response(404)
                        self.end_headers()
                        return
                    data = fpath.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)

            httpd = ThreadingHTTPServer(("127.0.0.1", 0), _AuthHandler)
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                idx_url = f"http://127.0.0.1:{port}/index.json"
                doc = fetch_remote_pack_index(idx_url, auth_token=secret)
                self.assertEqual(len(doc["packs"]), 1)
                res = install_remote_pack(
                    doc["packs"][0]["url"],
                    packs_dir=ext_packs,
                    auth_token=secret,
                    base_index_url=idx_url,
                )
                self.assertEqual(res["installed"], ["tiny_bot"])
                self.assertEqual(seen_auth, [f"Bearer {secret}", f"Bearer {secret}"])
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_clean_release_defaults_and_server_sync_md(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_dir = root / "clean"
            srv_dir = root / "pack_srv"

            export_clean_figures_repo(
                out_dir=clean_dir,
                repo_root=REPO_ROOT,
                pack_server_url="https://nnc.eeppy.me/figures-packs",
                overwrite=True,
            )
            self.assertFalse((clean_dir / "HANDOFF.md").exists())
            defaults = load_clean_release_defaults(repo_root=clean_dir)
            self.assertEqual(defaults["pack_index_url"], "https://nnc.eeppy.me/figures-packs/index.json")

            p_res = export_private_pack_server(
                out_dir=srv_dir,
                base_url="https://nnc.eeppy.me/figures-packs",
                include_individuals=False,
                include_groups=False,
                app_ids=[],
            )
            sync_md = p_res["server_sync_path"]
            self.assertTrue(sync_md.is_file())
            txt = sync_md.read_text(encoding="utf-8")
            self.assertIn("nnc.eeppy.me", txt)
            self.assertIn("rsync", txt)
            self.assertIn("FIGURES_PACK_SERVER_TOKEN", txt)

    def test_builtin_mini_apps_and_new_interactions(self):
        expected_ids = (
            "gimp",
            "krita",
            "inkscape",
            "audacity",
            "firefox",
            "cachyos",
            "kde_konqi",
            "kde_kori",
            "kde_katie",
            "antigravity_tan",
        )
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            for app_id in expected_ids:
                self.assertIn(app_id, BUILTIN_MINI_APPS)
                man = load_mini_app_manifest(app_id, rooms_dir=rooms_dir)
                self.assertIsNotNone(man)
                self.assertEqual(man["source_path"], f"builtin:{app_id}")
                self.assertGreaterEqual(len(man["quick_actions"]), 3)

            # Room override still wins over built-in default
            info = ensure_room("krita", rooms_dir=rooms_dir)
            (info["room_dir"] / "mini_app.json").write_text(
                json.dumps(
                    {
                        "title": "My Krita Bar",
                        "quick_actions": [{"id": "hi", "label": "Hi", "kind": "say", "payload": {"text": "hi"}}],
                    }
                ),
                encoding="utf-8",
            )
            ovr = load_mini_app_manifest("krita", rooms_dir=rooms_dir)
            self.assertEqual(ovr["title"], "My Krita Bar")
            self.assertEqual(len(ovr["quick_actions"]), 1)

            sched = AutonomyScheduler()
            decor_safe = {"allow_intrusive_interactions": False, "enabled_intrusive_ids": []}
            for app_id, iid in (
                ("krita", "kiki_canvas_flip"),
                ("inkscape", "inkscape_node_check"),
                ("audacity", "audacity_lufs_check"),
                ("kde_konqi", "kde_theme_spark"),
            ):
                res = sched.trigger(iid, app_id, 100.0, decor_safe, rooms_dir=rooms_dir)
                self.assertIsNotNone(res, f"Expected interaction {iid} for {app_id}")


if __name__ == "__main__":
    unittest.main()
