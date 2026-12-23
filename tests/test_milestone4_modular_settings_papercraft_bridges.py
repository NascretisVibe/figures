"""Unit tests for Milestone 4: modular engine settings, upgraded Dandy & music voices, paper-craft physics & SVG rig, FX intensity, and guided bridge setup."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
import warnings
import wave

from PIL import Image

from companion.bridge_setup import (
    build_bridge_guidance_prompt,
    inspect_bridge_setup,
    list_all_bridge_setups,
    run_auto_bridge_install,
)
from companion.dandy_voice import (
    build_dandy_wav_bank,
    make_gemini_dandy_tts_fn,
    select_dandy_clips_for_text,
    synthesize_dandy_utterance,
)
from companion.engine_settings import (
    get_engine_settings_schema,
    list_engine_settings_schemas,
    register_engine_settings,
    resolve_engine_params,
)
from companion.music_snippets import MUSIC_GENRES, synthesize_genre_snippet_wav
from companion.profiles import list_character_styles
from companion.speech import VOICE_MODES
from shared.ai_lab.pngtuber import (
    MOTION_STYLES,
    SPRITE_FX_CATALOG,
    apply_sprite_fx_rgba,
    load_paper_doll_rig,
)
from shared.ai_lab.sprite_engines import create_sprite_engine


class _FakeSM:
    def __init__(self, mood="idle", speaking=False, talk_mouth_open=False, state_key=None, elapsed_s=0.0):
        self.mood = mood
        self.speaking = speaking
        self.talk_mouth_open = talk_mouth_open
        self._state_key = state_key
        self.elapsed_s = elapsed_s
        self.shake_x = 0.0
        self.bounce_y = 0.0

    def current_frame_key(self):
        if self._state_key is not None:
            return self._state_key
        return "talk" if (self.speaking and self.talk_mouth_open) else self.mood


def _wav_frames(path: Path) -> int:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes()


class TestMilestone4(unittest.TestCase):
    def test_modular_engine_settings_cover_all_engines_and_clamp(self):
        for vm in VOICE_MODES:
            sc = get_engine_settings_schema("voice", vm)
            self.assertEqual(sc["engine_id"], vm)
            self.assertIn("fields", sc)
        for fx in SPRITE_FX_CATALOG:
            sc = get_engine_settings_schema("fx", fx)
            self.assertEqual(sc["engine_id"], fx)
        for ms in MOTION_STYLES:
            sc = get_engine_settings_schema("motion", ms)
            self.assertEqual(sc["engine_id"], ms)

        wp = resolve_engine_params("motion", "wasu_physics", {"wasu_physics": {"stiffness": 999.0, "stop_bounce": -1.0, "wire_rods": False}})
        self.assertEqual(wp["stiffness"], 160.0)
        self.assertEqual(wp["stop_bounce"], 0.0)
        self.assertFalse(wp["wire_rods"])
        self.assertTrue(wp["paper_mario_flip"])

        # Custom extension registration works dynamically
        register_engine_settings(
            "voice",
            "ext_demo_voice",
            "Demo Extension Voice",
            [{"key": "gain", "label": "Gain", "kind": "float", "default": 1.0, "min": 0.2, "max": 2.0}],
        )
        self.assertIn("ext_demo_voice", list_engine_settings_schemas("voice"))
        self.assertEqual(resolve_engine_params("voice", "ext_demo_voice", {"ext_demo_voice": {"gain": 5.0}})["gain"], 2.0)

    def test_dandy_custom_words_source_and_gemini_helper(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            cf = ["blip", "bop"]
            ce = ["yep", "hmm?"]
            bank = build_dandy_wav_bank(
                "firefox",
                rooms_dir=rooms_dir,
                source="formant",
                custom_fillers=cf,
                custom_endings=ce,
                overwrite=True,
            )
            self.assertEqual(set(bank.keys()), {"blip", "bop", "yep", "hmm?"})
            for p in bank.values():
                self.assertGreater(_wav_frames(p), 50)

            toks, _inf = select_dandy_clips_for_text("firefox", "Wait what?", custom_fillers=cf, custom_endings=ce)
            self.assertIn(toks[-1], ce)
            self.assertTrue(all(t in cf for t in toks[:-1]))

            out = Path(tmp) / "dandy_custom.wav"
            res = synthesize_dandy_utterance(
                "firefox",
                "Wait what?",
                out,
                rooms_dir=rooms_dir,
                source="formant",
                custom_fillers=cf,
                custom_endings=ce,
                pitch_jitter=0.05,
            )
            self.assertIsNotNone(res)
            self.assertGreater(_wav_frames(res[0]), 200)

            helper = make_gemini_dandy_tts_fn("fake-key", voice_name="Kore")
            self.assertTrue(callable(helper))

    def test_music_snippets_richness_and_swing_zero_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                for genre in MUSIC_GENRES:
                    for rich in ("simple", "rich", "lush"):
                        dest = tmp_p / f"{genre}_{rich}.wav"
                        wp, dur_s = synthesize_genre_snippet_wav(
                            genre,
                            dest,
                            mood="happy",
                            text="Rich arrangement test",
                            richness=rich,
                            intensity=1.15,
                            swing=0.22,
                        )
                        self.assertGreater(dur_s, 0.4)
                        self.assertGreater(_wav_frames(wp), 2000)
                runtime_warns = [w for w in caught if issubclass(w.category, RuntimeWarning)]
                self.assertEqual(runtime_warns, [])

    def test_wasu_physics_hand_craft_flip_shutters_and_svg_prototype(self):
        eng = create_sprite_engine("wasu_physics")
        eng.configure({
            "stiffness": 90.0,
            "stop_bounce": 0.4,
            "hand_drift": 0.8,
            "wire_rods": True,
            "paper_mario_flip": True,
            "snap_hands": True,
        })
        rig = {
            "canvas_size": [512, 512],
            "parts": [
                {"id": "legs", "file": "legs.png", "parent": None, "pivot": [0.5, 1.0], "attach": [0.5, 1.0], "motion": "stand", "z": 0, "base_w": 120, "base_h": 140},
                {"id": "torso", "file": "torso.png", "parent": "legs", "pivot": [0.5, 0.9], "attach": [0.5, 0.1], "motion": "torso_slide", "z": 2, "base_w": 140, "base_h": 100},
                {"id": "head", "file": "head.png", "parent": "torso", "pivot": [0.5, 0.9], "attach": [0.5, 0.1], "motion": "head_bob", "z": 5, "base_w": 140, "base_h": 140},
                {"id": "eye_shutter", "file": "eye.png", "parent": "head", "pivot": [0.5, 0.5], "attach": [0.5, 0.4], "motion": "eye_shutter", "z": 6, "base_w": 80, "base_h": 32},
                {"id": "mouth_slider", "file": "mouth.png", "parent": "head", "pivot": [0.5, 0.5], "attach": [0.5, 0.7], "motion": "mouth_slider", "z": 6, "base_w": 44, "base_h": 22},
                {
                    "id": "arm_r",
                    "file": "arm_closed.png",
                    "snap_files": {"closed": "arm_closed.png", "open": "arm_open.png", "point": "arm_point.png"},
                    "parent": "torso",
                    "pivot": [0.1, 0.1],
                    "attach": [0.9, 0.2],
                    "motion": "arm_wave",
                    "z": 4,
                    "base_w": 80,
                    "base_h": 90,
                },
            ],
        }
        sm_idle = _FakeSM(mood="idle", state_key="idle", elapsed_s=0.1)
        sm_blink = _FakeSM(mood="idle", state_key="blink", elapsed_s=0.1)
        sm_talk = _FakeSM(mood="idle", speaking=True, talk_mouth_open=True, state_key="talk", elapsed_s=0.2)
        sm_think = _FakeSM(mood="thinking", state_key="thinking", elapsed_s=0.3)

        eng.step(0.033, sm_idle, rig=rig)
        d_idle = {t["id"]: t for t in eng.solve_rig(rig, sm_idle, 256, 256, 128, 240)}
        d_blink = {t["id"]: t for t in eng.solve_rig(rig, sm_blink, 256, 256, 128, 240)}
        self.assertGreater(d_blink["eye_shutter"]["y"], d_idle["eye_shutter"]["y"])
        self.assertEqual(d_idle["arm_r"]["active_file"], "arm_closed.png")
        self.assertIsNotNone(d_idle["arm_r"]["wire_rod"])

        d_talk = {t["id"]: t for t in eng.solve_rig(rig, sm_talk, 256, 256, 128, 240)}
        self.assertGreater(d_talk["mouth_slider"]["y"], d_idle["mouth_slider"]["y"])
        self.assertEqual(d_talk["arm_r"]["active_file"], "arm_open.png")

        d_think = {t["id"]: t for t in eng.solve_rig(rig, sm_think, 256, 256, 128, 240)}
        self.assertEqual(d_think["arm_r"]["active_file"], "arm_point.png")

        # Paper Mario 3D flip produces edge/backface and foreshortened scale_x
        eng.trigger_spin(1.0)
        saw_backface = False
        saw_edge = False
        for i in range(40):
            sm_idle.elapsed_s += 0.016
            eng.step(0.016, sm_idle, rig=rig)
            tr = eng.solve_rig(rig, sm_idle, 256, 256, 128, 240)[0]
            if tr["paper_backface"]:
                saw_backface = True
            if tr["paper_edge"]:
                saw_edge = True
        self.assertTrue(saw_backface or saw_edge)

        # Verify generated original paper_craft SVG prototype exists and loads cleanly
        styles = {s["id"] for s in list_character_styles("pepako_puppet")}
        self.assertIn("paper_craft", styles)
        pc_dir = Path(__file__).resolve().parents[1] / "assets" / "pepako_puppet" / "paper_craft"
        rig_loaded = load_paper_doll_rig(pc_dir)
        self.assertIsNotNone(rig_loaded)
        arm_parts = [p for p in rig_loaded["parts"] if p["id"] == "arm_r"]
        self.assertEqual(len(arm_parts), 1)
        self.assertIn("open", arm_parts[0]["snap_files"])
        self.assertIn("point", arm_parts[0]["snap_files"])

    def test_sprite_fx_intensity_preserves_alpha(self):
        img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        for x in range(4, 12):
            for y in range(4, 12):
                img.putpixel((x, y), (200, 80, 40, 255))
        half = apply_sprite_fx_rgba(img, "vapor_duotone", phase=0.25, intensity=0.5)
        full = apply_sprite_fx_rgba(img, "vapor_duotone", phase=0.25, intensity=1.0)
        self.assertEqual(half.getpixel((0, 0))[3], 0)
        self.assertEqual(half.getpixel((8, 8))[3], 255)
        self.assertNotEqual(half.getpixel((8, 8))[:3], full.getpixel((8, 8))[:3])

    def test_guided_bridge_setup_full_and_clean_pack_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_repo = Path(tmp) / "clean_repo"
            fake_repo.mkdir()
            fake_packs = Path(tmp) / "packs"
            webext = fake_packs / "firefox" / "extras" / "bridges" / "firefox_webext"
            webext.mkdir(parents=True)
            (webext / "manifest.json").write_text('{"manifest_version": 2}', encoding="utf-8")

            info = inspect_bridge_setup("firefox", repo_root=fake_repo, packs_dir=fake_packs, home=Path(tmp))
            self.assertEqual(info["status"], "manual_required")
            self.assertTrue(info["manifest_path"].endswith("firefox_webext/manifest.json"))
            prompt = build_bridge_guidance_prompt(info)
            self.assertIn("about:debugging", prompt)

            ok, msg = run_auto_bridge_install("firefox", repo_root=fake_repo, packs_dir=fake_packs, home=Path(tmp))
            self.assertFalse(ok)
            self.assertIn("about:debugging", msg)

            all_info = list_all_bridge_setups(repo_root=fake_repo, packs_dir=fake_packs, home=Path(tmp))
            self.assertGreaterEqual(len(all_info), 6)

            # In full repo, real bridges/firefox_webext is discovered directly
            repo_root = Path(__file__).resolve().parents[1]
            if (repo_root / "bridges" / "firefox_webext" / "manifest.json").is_file():
                real_info = inspect_bridge_setup("firefox", repo_root=repo_root, packs_dir=fake_packs, home=Path(tmp))
                self.assertEqual(real_info["status"], "manual_required")
                self.assertIn("bridges/firefox_webext/manifest.json", real_info["manifest_path"])


if __name__ == "__main__":
    unittest.main()
