"""Unit tests for Companion foldered Rooms, custom sound packs, and radio synths."""

from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.audio import SoundEngine, generate_blip_wav, list_sound_styles  # noqa: E402
from companion.brain import ask_companion  # noqa: E402
from companion.history import append_chat_turn, clear_chat_history, load_recent_chat  # noqa: E402
from companion.profiles import list_character_styles, resolve_character_style_dir  # noqa: E402
from companion.rag import retrieve_scoped_context  # noqa: E402
from companion.rooms import (  # noqa: E402
    append_room_memory_note,
    copy_pack_assets_to_room,
    ensure_room,
    list_custom_sounds,
    list_room_notes,
    list_rooms,
    load_combined_memory,
    load_room_decor,
    load_room_memory,
    load_room_privacy,
    load_shared_memory,
    pick_custom_sound,
    sanitize_room_id,
    save_room_decor,
    save_room_memory,
    save_room_privacy,
)


class TestCompanionRooms(unittest.TestCase):
    def test_sanitize_and_ensure_room_structure(self):
        self.assertEqual(sanitize_room_id("GIMP!! / 3.2"), "gimp32")
        self.assertEqual(sanitize_room_id("   "), "gimp")

        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            info = ensure_room("krita", rooms_dir=rooms_dir)
            self.assertTrue(info["room_dir"].is_dir())
            self.assertTrue(info["notes_dir"].is_dir())
            self.assertTrue(info["sounds_dir"].is_dir())
            self.assertTrue(info["assets_dir"].is_dir())
            self.assertTrue(info["memory_path"].is_file())
            self.assertTrue(info["privacy_path"].is_file())
            self.assertTrue(info["decor_path"].is_file())
            self.assertIn("Krita", info["memory_path"].read_text(encoding="utf-8"))

            listing = list_rooms(rooms_dir=rooms_dir)
            self.assertEqual(len(listing), 1)
            self.assertEqual(listing[0]["app_id"], "krita")
            self.assertEqual(listing[0]["asset_count"], 0)

    def test_room_assets_copy_and_style_discovery_and_app_icon(self):
        import xml.etree.ElementTree as ET
        from scripts.install_desktop_launcher import _pick_icon

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rooms_dir = root / "rooms"
            src_pack = REPO_ROOT / "assets" / "pepako_puppet"
            dst = copy_pack_assets_to_room("pepako_puppet", src_pack, rooms_dir=rooms_dir)
            self.assertTrue((dst / "idle.png").is_file())
            self.assertTrue((dst / "character.json").is_file())
            self.assertTrue((dst / "rig.json").is_file())
            self.assertTrue((dst / "rig_parts" / "face_idle.png").is_file())

            # Respect overwrite=False on custom edited room asset
            custom_char = dst / "character.json"
            custom_char.write_text('{"name":"Custom Edit"}\n', encoding="utf-8")
            copy_pack_assets_to_room("pepako_puppet", src_pack, rooms_dir=rooms_dir, overwrite=False)
            self.assertIn("Custom Edit", custom_char.read_text(encoding="utf-8"))

            styles = list_character_styles("pepako_puppet", rooms_dir=rooms_dir)
            style_ids = [s["id"] for s in styles]
            self.assertIn("room:assets", style_ids)
            resolved = resolve_character_style_dir("pepako_puppet", "room:assets", rooms_dir=rooms_dir)
            self.assertEqual(resolved.resolve(), dst.resolve())

            listing = list_rooms(rooms_dir=rooms_dir)
            self.assertGreaterEqual(listing[0]["asset_count"], 7)

        icon_path = REPO_ROOT / "assets" / "icons" / "ai-desktop-companion.svg"
        self.assertTrue(icon_path.is_file())
        tree = ET.parse(icon_path)
        self.assertTrue(tree.getroot().tag.endswith("svg"))
        self.assertEqual(Path(_pick_icon()).resolve(), icon_path.resolve())

    def test_non_destructive_legacy_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rooms_dir = root / "rooms"
            shared_path = root / "shared_memory.md"
            legacy_mem = root / "companion_memory.md"
            legacy_hist_dir = root / "history"
            legacy_hist_dir.mkdir(parents=True, exist_ok=True)

            legacy_mem.write_text("# Legacy Mem\n- Loves Qbist shaders\n", encoding="utf-8")
            legacy_gimp_hist = legacy_hist_dir / "gimp.jsonl"
            legacy_gimp_hist.write_text(
                '{"ts":"2026-01-01T00:00:00Z","role":"You","text":"Legacy turn"}\n',
                encoding="utf-8",
            )

            shared_text = load_shared_memory(path=shared_path, legacy_path=legacy_mem)
            self.assertIn("Loves Qbist shaders", shared_text)
            self.assertTrue(shared_path.is_file())
            # Legacy file must never be deleted
            self.assertTrue(legacy_mem.is_file())

            info = ensure_room(
                "gimp", rooms_dir=rooms_dir, legacy_history_dir=legacy_hist_dir
            )
            self.assertTrue(info["history_path"].is_file())
            self.assertIn("Legacy turn", info["history_path"].read_text(encoding="utf-8"))
            # Legacy history file must stay intact
            self.assertTrue(legacy_gimp_hist.is_file())

    def test_per_room_memory_isolation_and_history_routing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rooms_dir = root / "rooms"
            shared_path = root / "shared_memory.md"

            save_room_memory("gimp", "# GIMP Mem\n- Uses NoHalo\n", rooms_dir=rooms_dir)
            self.assertTrue(
                append_room_memory_note("gimp", "Prefers Shift+Q mask", rooms_dir=rooms_dir)
            )
            # Duplicate case-insensitive skip
            self.assertFalse(
                append_room_memory_note("gimp", "- prefers shift+q mask", rooms_dir=rooms_dir)
            )

            krita_mem = load_room_memory("krita", rooms_dir=rooms_dir)
            self.assertNotIn("Shift+Q mask", krita_mem)

            combined = load_combined_memory(
                "gimp", rooms_dir=rooms_dir, shared_path=shared_path
            )
            self.assertIn("Shared Hallway Memory", combined)
            self.assertIn("Room Memory (gimp)", combined)
            self.assertIn("Shift+Q mask", combined)

            # History routing through rooms_dir when history_dir is omitted
            append_chat_turn("gimp", "You", "Room hello", rooms_dir=rooms_dir)
            turns = load_recent_chat("gimp", limit=5, rooms_dir=rooms_dir)
            self.assertEqual(len(turns), 1)
            self.assertEqual(turns[0]["text"], "Room hello")
            self.assertTrue((rooms_dir / "gimp" / "history.jsonl").is_file())
            self.assertTrue(clear_chat_history("gimp", rooms_dir=rooms_dir))
            self.assertEqual(load_recent_chat("gimp", limit=5, rooms_dir=rooms_dir), [])

    def test_privacy_and_decor_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            priv = load_room_privacy("cachyos", rooms_dir=rooms_dir)
            self.assertTrue(priv["allow_auto_watch"])
            priv["allowed_paths"] = ["/home/user/Pictures"]
            priv["blocked_paths"] = ["/home/user/Private"]
            save_room_privacy("cachyos", priv, rooms_dir=rooms_dir)
            reloaded_priv = load_room_privacy("cachyos", rooms_dir=rooms_dir)
            self.assertEqual(reloaded_priv["allowed_paths"], ["/home/user/Pictures"])
            self.assertEqual(reloaded_priv["blocked_paths"], ["/home/user/Private"])

            decor = load_room_decor("antigravity", rooms_dir=rooms_dir)
            decor["orbiting_helpers"] = ["nanobanana_charm"]
            decor["bubble_font"] = "JetBrains Mono"
            decor["bubble_font_size"] = 11
            save_room_decor("antigravity", decor, rooms_dir=rooms_dir)
            reloaded_decor = load_room_decor("antigravity", rooms_dir=rooms_dir)
            self.assertEqual(reloaded_decor["orbiting_helpers"], ["nanobanana_charm"])
            self.assertEqual(reloaded_decor["bubble_font"], "JetBrains Mono")
            self.assertEqual(reloaded_decor["bubble_font_size"], 11)

    def test_room_notes_rag_strict_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            krita_info = ensure_room("krita", rooms_dir=rooms_dir)
            gimp_info = ensure_room("gimp", rooms_dir=rooms_dir)

            (krita_info["notes_dir"] / "brushes.md").write_text(
                "Secret Krita watercolor impasto brush recipe xyzzbrush",
                encoding="utf-8",
            )
            (gimp_info["notes_dir"] / "scripts.txt").write_text(
                "Custom GIMP luminosity mask dodge burn steps xyzzgimp",
                encoding="utf-8",
            )

            self.assertEqual(len(list_room_notes("krita", rooms_dir=rooms_dir)), 1)
            self.assertEqual(list_room_notes("inkscape", rooms_dir=rooms_dir), [])

            gimp_ctx = "\n".join(
                retrieve_scoped_context(
                    "gimp", "luminosity mask xyzzgimp", top_k=5, rooms_dir=rooms_dir
                )
            )
            self.assertIn("xyzzgimp", gimp_ctx)
            self.assertNotIn("xyzzbrush", gimp_ctx)

            krita_ctx = "\n".join(
                retrieve_scoped_context(
                    "krita", "watercolor brush xyzzbrush", top_k=5, rooms_dir=rooms_dir
                )
            )
            self.assertIn("xyzzbrush", krita_ctx)
            self.assertNotIn("xyzzgimp", krita_ctx)

    def test_brain_injects_combined_memory_when_memory_text_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rooms_dir = root / "rooms"
            shared_path = root / "shared_memory.md"
            shared_path.write_text("# Shared\n- Loves retro UI\n", encoding="utf-8")
            save_room_memory(
                "audacity", "# Audacity\n- Prefers -14 LUFS loudness\n", rooms_dir=rooms_dir
            )

            captured = {}

            def fake_chat(**kwargs):
                captured["user_prompt"] = kwargs["user_prompt"]
                return {"text": '{"mood":"happy","text":"Got it.","memory_note":""}', "latency_ms": 10}

            res = ask_companion(
                "loudness target?",
                "audacity",
                {"api_keys": {"gemini": "fake"}},
                memory_text=None,
                rooms_dir=rooms_dir,
                shared_memory_path=shared_path,
                chat_fn=fake_chat,
            )
            self.assertEqual(res["text"], "Got it.")
            self.assertIn("Loves retro UI", captured["user_prompt"])
            self.assertIn("-14 LUFS loudness", captured["user_prompt"])


class TestRadioSynthsAndCustomAudioPacks(unittest.TestCase):
    def test_new_radio_and_mood_synths_and_catalog(self):
        styles = {item["id"] for item in list_sound_styles()}
        for expected in ("gimp", "gibberlink", "hellschreiber", "happy", "alert", "crash"):
            self.assertIn(expected, styles)

        with tempfile.TemporaryDirectory() as tmp:
            for style in ("gibberlink", "hellschreiber", "happy", "alert"):
                out_wav = Path(tmp) / f"{style}.wav"
                generate_blip_wav(style, variant=1, out_path=out_wav)
                raw = out_wav.read_bytes()
                self.assertEqual(raw[:4], b"RIFF")
                self.assertGreater(len(raw), 400)

    def test_custom_sound_pack_discovery_and_event_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rooms_dir = root / "rooms"
            assets_sounds = root / "assets_sounds"
            cache_dir = root / "cache"

            info = ensure_room("cachyos", rooms_dir=rooms_dir)
            # Drop only crash.wav first: normal voice blips must still fall back to synth
            crash_wav = info["sounds_dir"] / "crash.wav"
            generate_blip_wav("crash", variant=0, out_path=crash_wav)

            eng = SoundEngine(
                enabled=False,
                cache_dir=cache_dir,
                rooms_dir=rooms_dir,
                assets_sounds_dir=assets_sounds,
            )
            blip_path, blip_src = eng.resolve_sound("cachyos", variant=0)
            self.assertEqual(blip_src, "synth")
            self.assertNotEqual(blip_path.resolve(), crash_wav.resolve())

            resolved_crash, crash_src = eng.resolve_sound("cachyos", event="crash", variant=0)
            self.assertEqual(crash_src, "custom")
            self.assertEqual(resolved_crash.resolve(), crash_wav.resolve())

            # Now add a custom blip clip -> custom blip wins over synth and never picks crash.wav
            custom_blip = info["sounds_dir"] / "key_01.wav"
            generate_blip_wav("cachyos", variant=2, out_path=custom_blip)
            all_cachy = list_custom_sounds(
                "cachyos", rooms_dir=rooms_dir, assets_sounds_dir=assets_sounds
            )
            self.assertEqual(len(all_cachy), 2)

            picked = pick_custom_sound(
                "cachyos", event=None, variant=0, rooms_dir=rooms_dir, assets_sounds_dir=assets_sounds
            )
            self.assertEqual(picked.resolve(), custom_blip.resolve())

            blip_path2, blip_src2 = eng.resolve_sound("cachyos", variant=0)
            self.assertEqual(blip_src2, "custom")
            self.assertEqual(blip_path2.resolve(), custom_blip.resolve())

            # Unknown/empty room falls back cleanly to synth
            ink_path, ink_src = eng.resolve_sound("inkscape", variant=0)
            self.assertEqual(ink_src, "synth")
            self.assertTrue(ink_path.is_file())


if __name__ == "__main__":
    unittest.main()
