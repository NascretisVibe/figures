"""Unit tests for Companion Forge, .companionpack.zip bundles, and HTTP registry client."""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import zipfile

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED_DIR = REPO_ROOT / "shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))

from companion.forge import forge_companion_pack, generate_starter_pack_sprites  # noqa: E402
from companion.pack_manager import (  # noqa: E402
    build_pack_server_index,
    discover_external_packs,
    export_companion_pack,
    fetch_remote_pack_index,
    install_companion_pack_zip,
    install_remote_pack,
    uninstall_external_pack,
)
from companion.profiles import (  # noqa: E402
    get_profile,
    list_character_styles,
    list_profile_ids,
)
from companion.speech import VOICE_MODE_LABELS, VOICE_MODES  # noqa: E402
from companion.voice_engines import (  # noqa: E402
    render_animalese_js_sentence_wav,
    render_samuel_sentence_wav,
)


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _fmt, *_args):
        return


class TestNewVoicesAndForgePacks(unittest.TestCase):
    def test_animalese_js_and_samuel_voice_engines(self):
        self.assertIn("animalese_js", VOICE_MODES)
        self.assertIn("samuel", VOICE_MODES)
        self.assertIn("animalese_js", VOICE_MODE_LABELS)
        self.assertIn("samuel", VOICE_MODE_LABELS)

        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "ajs.wav"
            r1 = render_animalese_js_sentence_wav("Hello world? Cool!", p1, pitch=1.15, shorten=True)
            self.assertTrue(p1.is_file() and r1["duration_s"] > 0.05)
            self.assertIn("animalese_js", r1["engine"])

            p2 = Path(tmp) / "sam.wav"
            r2 = render_samuel_sentence_wav("Testing pink trombone speech?", p2, pitch=1.05, speed=1.1)
            self.assertTrue(p2.is_file() and r2["duration_s"] > 0.1)
            self.assertIn("samuel", r2["engine"])

    def test_forge_export_zip_slip_guard_and_remote_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packs_dir = root / "packs"
            srv_dir = root / "server"
            srv_dir.mkdir()

            def _mock_helium(**_kw):
                return {
                    "text": json.dumps(
                        {
                            "app_id": "hermes_buddy",
                            "display_name": "Hermes Agent · Hermes-tan",
                            "mascot_name": "Hermes-tan",
                            "greeting": "Messenger online!",
                            "persona_prompt": "Dry-humored courier mascot.",
                            "builtin_docs": [{"title": "Speed", "text": "Stay nimble."}],
                            "voice_mode": "samuel",
                            "furniture_style": "cyber_neon",
                            "stage_accent_rgb": [0.95, 0.72, 0.25],
                            "visual_prompt": "Cute courier mascot",
                        }
                    )
                }

            forged = forge_companion_pack(
                name="Hermes-tan",
                subject="Hermes Agent",
                vibe="fast courier",
                packs_dir=packs_dir,
                api_key="fake",
                chat_fn=_mock_helium,
            )
            self.assertEqual(forged["app_id"], "hermes_buddy")
            self.assertEqual(forged["sprites_source"], "starter")
            with Image.open(forged["pack_dir"] / "idle.png") as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.getpixel((0, 0))[3], 0)

            # Drop a bogus voices/ file and *_prev.png to confirm export skips them
            (forged["pack_dir"] / "voices").mkdir()
            (forged["pack_dir"] / "voices" / "huge.wav").write_bytes(b"skipme")
            (forged["pack_dir"] / "idle_prev.png").write_bytes(b"skipme")

            # Verify dynamic discovery in profiles.py
            self.assertIn("hermes_buddy", list_profile_ids(include_external=True, packs_dir=packs_dir))
            prof = get_profile("hermes_buddy", packs_dir=packs_dir)
            self.assertEqual(prof["mascot_name"], "Hermes-tan")
            self.assertGreaterEqual(len(list_character_styles("hermes_buddy", packs_dir=packs_dir)), 1)

            # Export bundle (external + built-in firefox)
            zip_out = srv_dir / "crew.companionpack.zip"
            exp = export_companion_pack(
                app_ids=["hermes_buddy", "firefox"],
                out_zip_path=zip_out,
                bundle_name="My Crew",
                packs_dir=packs_dir,
            )
            self.assertEqual(exp["companions"], ["hermes_buddy", "firefox"])
            with zipfile.ZipFile(zip_out, "r") as zf:
                names = zf.namelist()
                self.assertIn("manifest.json", names)
                self.assertIn("hermes_buddy/pack.json", names)
                self.assertIn("firefox/pack.json", names)
                self.assertFalse(any("voices/" in n or n.endswith("_prev.png") for n in names))

            # Build server index.json & serve over localhost HTTP
            idx_path = srv_dir / "index.json"
            srv = ThreadingHTTPServer(
                ("127.0.0.1", 0),
                lambda *a, **kw: _QuietHandler(*a, directory=str(srv_dir), **kw),
            )
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                base_url = f"http://127.0.0.1:{port}"
                doc = build_pack_server_index([zip_out], base_url=base_url, out_path=idx_path)
                self.assertEqual(len(doc["packs"]), 1)

                remote_doc = fetch_remote_pack_index(f"{base_url}/index.json")
                entry = remote_doc["packs"][0]

                # SHA mismatch rejected
                dest_packs = root / "installed_packs"
                with self.assertRaises(ValueError):
                    install_remote_pack(entry["url"], expected_sha256="deadbeef", packs_dir=dest_packs)

                # Valid SHA installs cleanly
                inst = install_remote_pack(entry["url"], expected_sha256=entry["sha256"], packs_dir=dest_packs)
                self.assertEqual(sorted(inst["installed"]), ["firefox", "hermes_buddy"])
                self.assertIn("hermes_buddy", discover_external_packs(dest_packs))
                self.assertTrue(uninstall_external_pack("hermes_buddy", packs_dir=dest_packs)["removed"])
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=2)

            # Zip-slip traversal rejected
            evil_zip = root / "evil.zip"
            with zipfile.ZipFile(evil_zip, "w") as zf:
                zf.writestr("../escape/pack.json", "{}")
            with self.assertRaises(ValueError):
                install_companion_pack_zip(evil_zip, packs_dir=root / "safe_dest")

            # Offline starter sprites helper smoke check
            off_forged = forge_companion_pack(name="Offline Bot", subject="Notes", packs_dir=packs_dir)
            self.assertEqual(len(list(off_forged["pack_dir"].glob("*.png"))), 7)
            self.assertTrue(generate_starter_pack_sprites(root / "extra_sp", "EX"))

    def test_forge_bridge_rag_and_auto_package(self):
        import io
        from types import SimpleNamespace
        from companion.forge import (
            gather_rag_resources,
            generate_bridge_scaffold,
            install_forged_bridge,
        )

        class _FakeResp:
            def __init__(self, payload: bytes):
                self._buf = io.BytesIO(payload)

            def read(self, n=-1):
                return self._buf.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packs_dir = root / "packs"
            doc_file = root / "guide.md"
            doc_file.write_text("# Tips\nAlways keep layers organized and use non-destructive edits.\n", encoding="utf-8")

            # Bridge scaffolds + safe installer
            b_krita = generate_bridge_scaffold("krita_pal", "Krita", root / "bk", bridge_kind="auto")
            self.assertEqual(b_krita["bridge_kind"], "krita")
            self.assertTrue(b_krita["script_path"].is_file())
            self.assertTrue(b_krita["install_doc"].is_file())

            b_blender = generate_bridge_scaffold("blend_bot", "Blender 3D", root / "bb", bridge_kind="auto")
            self.assertEqual(b_blender["bridge_kind"], "blender")
            b_cli = generate_bridge_scaffold("watch_bot", "SomeCLI", root / "bc", bridge_kind="cli_watcher")
            self.assertEqual(b_cli["bridge_kind"], "cli_watcher")

            inst_res = install_forged_bridge(root / "bc", target_dir=root / "installed_bridge")
            self.assertTrue(inst_res["ok"])
            self.assertTrue(Path(inst_res["installed_files"][0]).is_file())

            # Traversal rejected in bridge manifest
            bad_bdir = root / "bad_pack" / "bridge"
            bad_bdir.mkdir(parents=True)
            (bad_bdir / "bridge_manifest.json").write_text(
                json.dumps({"bridge_kind": "cli_watcher", "script_file": "../escape.py", "target_install_dir": str(root / "x")}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                install_forged_bridge(root / "bad_pack", target_dir=root / "out_x")

            # RAG gatherer: local file + safe cmd: + mocked https + rejects unsafe cmd args & file:// URL
            def _fake_runner(cmd, **_kw):
                return SimpleNamespace(stdout="usage: mytool [--fast] help output", stderr="", returncode=0)

            def _fake_opener(url, **_kw):
                return _FakeResp(b"<html><body><h1>Docs</h1><script>bad()</script><p>Useful remote manual text here.</p></body></html>")

            rag_res = gather_rag_resources(
                [
                    str(doc_file),
                    "cmd:mytool --help",
                    "cmd:mytool --exec evil",
                    "https://example.test/docs.html",
                    "file:///etc/passwd",
                ],
                root / "rag_out",
                url_opener=_fake_opener,
                cmd_runner=_fake_runner,
            )
            self.assertEqual(len(rag_res["files"]), 3)
            self.assertEqual(len(rag_res["errors"]), 2)
            self.assertGreaterEqual(len(rag_res["builtin_docs"]), 2)

            # Full forge pipeline with RAG + bridge + auto-packaging .companionpack.zip
            zip_out = root / "hermes_full.companionpack.zip"
            forged = forge_companion_pack(
                name="Hermes Full",
                subject="Hermes Agent",
                packs_dir=packs_dir,
                rag_sources=[str(doc_file), "cmd:mytool --help"],
                include_bridge=True,
                bridge_kind="http_webhook",
                package_zip_path=zip_out,
                cmd_runner=_fake_runner,
            )
            self.assertTrue(zip_out.is_file())
            self.assertEqual(forged["bridge_result"]["bridge_kind"], "http_webhook")
            self.assertEqual(len(forged["rag_result"]["files"]), 2)

            # Re-install zip and confirm rag_docs/ and bridge/ are preserved
            re_dir = root / "reinstalled"
            inst_zip = install_companion_pack_zip(zip_out, packs_dir=re_dir)
            aid = inst_zip["installed"][0]
            self.assertTrue((re_dir / aid / "bridge" / "bridge_manifest.json").is_file())
            self.assertTrue(list((re_dir / aid / "rag_docs").glob("*.md")))


if __name__ == "__main__":
    unittest.main()
