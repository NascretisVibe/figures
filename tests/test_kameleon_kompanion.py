"""Tests for KDEvalley Kompanion (Kori/Konqi/Katie) & Kameleon CLI helpers."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.audio import generate_blip_wav
from companion.brain import format_app_state
from companion.fonts import DEFAULT_COMPANION_FONTS
from companion.kameleon_tools import (
    fetch_kameleon_doctor,
    fetch_kameleon_profiles,
    format_kameleon_live_state,
    launch_kameleon_gui,
    load_kameleon_profile,
    rollback_kameleon_latest,
    save_kameleon_profile,
)
from companion.profiles import get_profile, list_profile_ids
from companion.rooms import AUDIO_EXTENSIONS, default_decor_for
from companion.speech import find_microchop_sources
from scripts.generate_character_pack import CHARACTER_PRESETS


class TestKameleonKompanion(unittest.TestCase):
    def test_kameleon_tools_mocked_cli_and_validation(self) -> None:
        calls: list[list[str]] = []

        def _fake_runner(cmd, **_kwargs):
            calls.append(list(cmd))
            if cmd[2] == "list":
                payload = [
                    {"slug": "default", "name": "Default", "description": "", "enabled_modules": ["plasma_core"], "tags": []},
                    {"slug": "haiku-kori", "name": "Haiku Kori", "description": "", "enabled_modules": ["apps"], "tags": ["retro"]},
                ]
                return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")
            if cmd[2] == "doctor-report":
                payload = {
                    "version": "0.99.21",
                    "active_profile_slug": "haiku-kori",
                    "theme_health": {"warnings": [{"severity": "warning", "msg": "Blur off"}]},
                    "kwin_effects": {"issues": []},
                }
                return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")
            if cmd[2] == "save":
                return SimpleNamespace(returncode=0, stdout=json.dumps({"slug": "saved-one"}), stderr="")
            if cmd[2] == "load":
                return SimpleNamespace(returncode=0, stdout=json.dumps({"applied": True}), stderr="")
            if cmd[2] == "rollback":
                return SimpleNamespace(returncode=0, stdout=json.dumps({"rolled_back": True}), stderr="")
            return SimpleNamespace(returncode=1, stdout="", stderr="unknown")

        profs = fetch_kameleon_profiles(runner=_fake_runner)
        self.assertTrue(profs["ok"])
        self.assertEqual(profs["count"], 2)
        self.assertIn("haiku-kori", profs["summary"])

        doc = fetch_kameleon_doctor(runner=_fake_runner)
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["active_profile"], "haiku-kori")
        self.assertGreaterEqual(doc["warning_count"], 1)

        live = format_kameleon_live_state(profiles=profs, doctor=doc)
        self.assertIn("haiku-kori", live)
        self.assertIn("Available profiles (2)", live)

        saved = save_kameleon_profile("Haiku Night", description="Test desc", runner=_fake_runner)
        self.assertTrue(saved["ok"])
        bad_save = save_kameleon_profile("bad;rm -rf /", runner=_fake_runner)
        self.assertFalse(bad_save["ok"])

        loaded = load_kameleon_profile("haiku-kori", dry_run=True, runner=_fake_runner)
        self.assertTrue(loaded["ok"])
        self.assertTrue(loaded["dry_run"])
        self.assertIn("--dry-run", calls[-1])

        bad_load = load_kameleon_profile("../../etc/passwd", runner=_fake_runner)
        self.assertFalse(bad_load["ok"])

        rb = rollback_kameleon_latest(runner=_fake_runner)
        self.assertTrue(rb["ok"])

        spawned: list[list[str]] = []

        def _fake_popen(cmd, **_kwargs):
            spawned.append(list(cmd))
            return SimpleNamespace(pid=1234)

        lg = launch_kameleon_gui(popen_fn=_fake_popen)
        self.assertIn("ok", lg)

    def test_dragon_profiles_kori_sprites_fonts_and_presets(self) -> None:
        pids = list_profile_ids()
        for pid in ("kde_kori", "kde_konqi", "kde_katie"):
            self.assertIn(pid, pids)
            self.assertEqual(DEFAULT_COMPANION_FONTS[pid], ("Noto Sans", 11))
            self.assertEqual(default_decor_for(pid)["voice_mode"], "microchop")

        for pid, expected_dir, expected_name in (
            ("kde_kori", "kori_custom", "Kori"),
            ("kde_konqi", "konqi_custom", "Konqi"),
        ):
            prof = get_profile(pid)
            self.assertEqual(prof["mascot_name"], expected_name)
            if prof.get("character_dir") is not None:
                cdir = Path(prof["character_dir"])
                self.assertEqual(cdir.name, expected_dir)
                manifest = json.loads((cdir / "character.json").read_text(encoding="utf-8"))
                for st in ("idle", "blink", "talk", "thinking", "happy", "sleepy", "alert"):
                    self.assertIn(st, manifest["states"])
                    png_path = cdir / manifest["states"][st]
                    self.assertTrue(png_path.is_file())
                    self.assertEqual(png_path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

        self.assertIn("Kameleon CLI ready", format_app_state(None, app_id="kde_kori"))
        for preset in ("kde-kori", "kde-konqi", "kde-katie"):
            self.assertIn(preset, CHARACTER_PRESETS)

    def test_ocean_audio_extensions_microchop_and_procedural_fallback(self) -> None:
        self.assertIn(".oga", AUDIO_EXTENSIONS)
        kori_sources = find_microchop_sources("kde_kori")
        if (Path.home() / ".local/share/sounds/ds-harmony2-2/stereo/message-new-instant.ogg").is_file():
            self.assertTrue(any("ds-harmony2-2" in str(p) for p in kori_sources))
        konqi_sources = find_microchop_sources("kde_konqi")
        if (Path.home() / ".local/share/sounds/kde-for-gnome/stereo/message-new-instant.ogg").is_file():
            self.assertTrue(any("kde-for-gnome" in str(p) for p in konqi_sources))
        katie_sources = find_microchop_sources("kde_katie")
        if Path("/usr/share/sounds/ocean/stereo/message-new-instant.oga").is_file():
            self.assertTrue(any("/ocean/" in str(p) and p.name.endswith(".oga") for p in katie_sources))

        with tempfile.TemporaryDirectory() as tmp:
            for style_id in ("kde_kori", "kde_konqi", "kde_katie"):
                out_wav = Path(tmp) / f"{style_id}.wav"
                generate_blip_wav(style_id, variant=1, out_path=out_wav)
                data = out_wav.read_bytes()
                self.assertGreater(len(data), 44)
                self.assertEqual(data[:4], b"RIFF")


if __name__ == "__main__":
    unittest.main()
