"""Clean-repo-safe unit tests for Wave 1-3 core features: shaders, voices, motion engines, vision_opt, alive polish & new profiles."""

from __future__ import annotations

from pathlib import Path
import random
import sys
import tempfile
import unittest
import wave

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
SHARED_DIR = REPO_ROOT / "shared"
for _p in (str(REPO_ROOT), str(SHARED_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ai_lab.pngtuber import (  # noqa: E402
    MOTION_STYLES,
    SPRITE_FX_CATALOG,
    PngTuberStateMachine,
    apply_sprite_fx_rgba,
)
from ai_lab.sprite_engines import (  # noqa: E402
    ComicSquashEngine,
    FlipbookCelEngine,
    VerletRibbonEngine,
    create_sprite_engine,
)
from companion.agent_tools import execute_agent_tool  # noqa: E402
from companion.audio import SENTENCE_VOICE_MODES, SoundEngine  # noqa: E402
from companion.decor import FURNITURE_CATALOG, default_wallpaper_for_app, resolve_prop_for_tool  # noqa: E402
from companion.engine_settings import get_engine_settings_schema, resolve_engine_params  # noqa: E402
from companion.mini_apps import load_mini_app_manifest  # noqa: E402
from companion.practice import get_track_challenges  # noqa: E402
from companion.presence import (  # noqa: E402
    MicroReactionEngine,
    is_in_comfort_cooldown,
    probe_system_load_norm,
)
from companion.profiles import get_companion_category, get_profile, list_profile_ids  # noqa: E402
from companion.rooms import load_room_goal, save_room_goal  # noqa: E402
from companion.speech import VOICE_MODES  # noqa: E402
from companion.vision_opt import (  # noqa: E402
    VisionOptimizerSession,
    build_skim_overview,
    compute_tile_diff_boxes,
    crop_zoom_region,
    encode_image_b64,
    get_default_vision_session,
)
from companion.voice_engines import (  # noqa: E402
    render_fm_chiptune_sentence_wav,
    render_klatt_vocoder_sentence_wav,
)
from companion.voice_pipeline import (  # noqa: E402
    FX_LAYERS,
    apply_lofi_tape_fx_pcm,
    apply_lofi_tape_fx_wav,
    run_voice_pipeline,
)


def _wav_info(path: Path):
    with wave.open(str(path), "rb") as wf:
        return wf.getnchannels(), wf.getframerate(), wf.getnframes()


class TestWave1To3Core(unittest.TestCase):
    def test_new_rgba_shaders_preserve_alpha_and_transform_opaque_pixels(self):
        img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        dr = ImageDraw.Draw(img)
        dr.rectangle([6, 6, 25, 25], fill=(210, 120, 80, 255))
        dr.ellipse([10, 10, 20, 20], fill=(40, 190, 230, 255))
        base_arr = np.array(img)

        for fx_id in ("bayer_dither", "halftone_dots", "crt_phosphor", "pen_sketch", "posterize_dither", "datamosh_glitch"):
            self.assertIn(fx_id, SPRITE_FX_CATALOG)
            sc = get_engine_settings_schema("fx", fx_id)
            self.assertEqual(sc["engine_id"], fx_id)
            out = apply_sprite_fx_rgba(img, fx_id=fx_id, phase=0.25, intensity=1.0)
            arr = np.array(out)
            self.assertEqual(arr.shape, base_arr.shape)
            # Transparent border untouched
            self.assertTrue(np.all(arr[:5, :, 3] == 0))
            # Opaque region visibly transformed
            self.assertGreater(float(np.mean(np.abs(arr[6:26, 6:26, :3].astype(float) - base_arr[6:26, 6:26, :3].astype(float)))), 2.0)

    def test_fm_chiptune_klatt_vocoder_and_lofi_tape_pipeline(self):
        for vm in ("fm_chiptune", "klatt_vocoder"):
            self.assertIn(vm, VOICE_MODES)
            self.assertIn(vm, SENTENCE_VOICE_MODES)
            self.assertEqual(get_engine_settings_schema("voice", vm)["engine_id"], vm)

        self.assertIn("lofi_tape", FX_LAYERS)
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            fm_res = render_fm_chiptune_sentence_wav("Hello peer buddy!", tdir / "fm.wav", mood="happy", use_ipa=True)
            self.assertTrue(fm_res["wav_path"].is_file())
            self.assertGreater(fm_res["duration_s"], 0.1)
            _, _, fm_frames = _wav_info(fm_res["wav_path"])
            self.assertGreater(fm_frames, 500)

            kl_res = render_klatt_vocoder_sentence_wav("Systems nominal, knight!", tdir / "klatt.wav", robot_mix=0.8)
            self.assertTrue(kl_res["wav_path"].is_file())
            self.assertGreater(kl_res["duration_s"], 0.1)

            # Lo-Fi tape FX on PCM & WAV + voice pipeline
            pcm = np.sin(np.linspace(0, 80.0, 4410, dtype=np.float32)) * 0.5
            proc = apply_lofi_tape_fx_pcm(pcm, sample_rate=22050, warmth=0.6, flutter=0.4, crackle=0.2)
            self.assertEqual(proc.shape, pcm.shape)
            self.assertGreater(float(np.max(np.abs(proc - pcm))), 0.01)

            lofi_wav = apply_lofi_tape_fx_wav(fm_res["wav_path"], out_path=tdir / "fm_lofi.wav")
            self.assertTrue(lofi_wav.is_file())
            self.assertGreater(_wav_info(lofi_wav)[2], 500)

            pipe = run_voice_pipeline("hello bridge", phoneme_layer="ipa_basic", synth_layer="passthrough", fx_layer="lofi_tape")
            self.assertEqual(pipe["fx_applied"], "lofi_tape")
            self.assertTrue(pipe["synth_output"].get("lofi_tape"))

            # SoundEngine.play_sentence dispatches both new modes + lofi post-FX without spawning audio when disabled
            se = SoundEngine(enabled=False, cache_dir=tdir / "cache")
            _ok, dur, wp, lbl = se.play_sentence(
                "github_copilot",
                "Commit clean!",
                voice_mode="fm_chiptune",
                voice_opts={"voice_fx_layer": "lofi_tape"},
            )
            self.assertGreater(dur, 0.05)
            self.assertIsNotNone(wp)
            self.assertIn("+lofi", lbl)

    def test_flipbook_cel_and_comic_squash_motion_engines(self):
        for eid in ("flipbook_cel", "comic_squash"):
            self.assertIn(eid, MOTION_STYLES)
            self.assertEqual(get_engine_settings_schema("motion", eid)["engine_id"], eid)
            eng = create_sprite_engine(eid)
            self.assertEqual(eng.engine_id, eid)

        sm = PngTuberStateMachine(rng=random.Random(7))
        fb = FlipbookCelEngine()
        fb.configure({"fps": 10, "smear_strength": 1.0})
        idx0 = fb.get_cel_frame_index()
        for _ in range(3):
            fb.step(0.05, sm)
        self.assertNotEqual(fb.get_cel_frame_index(), idx0)
        pose_fb = fb.modify_pose({"bounce_y": 0.0, "tilt_rad": 0.0, "scale_x": 1.0, "scale_y": 1.0, "head_shear": 0.0}, sm)
        self.assertIn("bounce_y", pose_fb)

        cs = ComicSquashEngine()
        cs.configure({"anticipation_scale": 1.2, "follow_through": 1.1})
        sm.set_mood("happy")
        cs.step(0.04, sm)
        crouch_pose = cs.modify_pose({"bounce_y": 0.0, "tilt_rad": 0.0, "scale_x": 1.0, "scale_y": 1.0, "head_shear": 0.0}, sm)
        # During anticipation crouch (t < 0.11s), scale_x widens > 1 and scale_y squashes < 1
        self.assertGreater(crouch_pose["scale_x"], 1.02)
        self.assertLess(crouch_pose["scale_y"], 0.98)

        # Follow-through stretch after 0.14s
        for _ in range(4):
            cs.step(0.03, sm)
        stretch_pose = cs.modify_pose({"bounce_y": 0.0, "tilt_rad": 0.0, "scale_x": 1.0, "scale_y": 1.0, "head_shear": 0.0}, sm)
        self.assertGreater(stretch_pose["scale_y"], 1.0)

        self.assertEqual(resolve_engine_params("motion", "flipbook_cel", {"flipbook_cel": {"fps": 99}})["fps"], 24)

    def test_vision_optimizer_skim_diff_crop_zoom_and_tool(self):
        im1 = Image.new("RGB", (1280, 720), (24, 30, 44))
        dr1 = ImageDraw.Draw(im1)
        dr1.rectangle([40, 40, 260, 180], fill=(70, 120, 200))

        im2 = im1.copy()
        dr2 = ImageDraw.Draw(im2)
        # Change only 1 small corner region (~1-2 tiles out of 16)
        dr2.rectangle([980, 540, 1240, 700], fill=(250, 210, 60))

        diff = compute_tile_diff_boxes(im1, im2, grid=(4, 4), diff_threshold=8.0)
        self.assertFalse(diff["unchanged"])
        self.assertGreaterEqual(len(diff["changed_tiles"]), 1)
        self.assertLessEqual(diff["changed_ratio"], 0.25)

        skim = build_skim_overview(im1, max_dim=640)
        self.assertEqual(skim["width"], 640)
        self.assertEqual(skim["height"], 360)

        zoom = crop_zoom_region(im2, (0.75, 0.70, 1.0, 1.0), max_dim=512)
        self.assertGreater(zoom["width"], 50)
        self.assertTrue(len(zoom["b64"]) > 100)

        sess = VisionOptimizerSession()
        b1 = encode_image_b64(im1, fmt="PNG")
        b2 = encode_image_b64(im2, fmt="PNG")
        r1 = sess.optimize_snapshot("gimp", b1)
        self.assertEqual(r1["mode_used"], "skim_overview")
        self.assertEqual(r1["sent_size"][0], 640)

        r2 = sess.optimize_snapshot("gimp", b2)
        self.assertEqual(r2["mode_used"], "diff_crop")
        self.assertIn("diff-crop", r2["summary_note"])

        r3 = sess.optimize_snapshot("gimp", b2, force_full=True)
        self.assertEqual(r3["mode_used"], "raw")
        self.assertEqual(r3["snapshot_b64"], b2)

        zres = sess.zoom_last("gimp", 0.75, 0.70, 1.0, 1.0)
        self.assertTrue(zres["ok"])

        # Wire check with agent_tools zoom_vision_region
        get_default_vision_session().optimize_snapshot("godot", b2)
        tres = execute_agent_tool("zoom_vision_region", {"x0": 0.7, "y0": 0.7, "x1": 1.0, "y1": 1.0}, app_id="godot")
        self.assertTrue(tres.get("ok"))
        self.assertTrue(tres.get("has_crop_b64"))

    def test_room_goal_system_load_cooldown_and_new_micro_reactions(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            self.assertEqual(load_room_goal("github_copilot", rooms_dir=rdir), "")
            save_room_goal("github_copilot", "Line 1\n\nLine 2\nLine 3\nLine 4 ignored", rooms_dir=rdir)
            loaded = load_room_goal("github_copilot", rooms_dir=rdir)
            self.assertEqual(loaded.splitlines(), ["Line 1", "Line 2", "Line 3"])

        load_val = probe_system_load_norm()
        self.assertGreaterEqual(load_val, 0.0)
        self.assertLessEqual(load_val, 1.0)

        self.assertTrue(is_in_comfort_cooldown("gimp", 100.0, now=120.0, cooldown_s=45.0))
        self.assertFalse(is_in_comfort_cooldown("gimp", 100.0, now=160.0, cooldown_s=45.0))

        mre = MicroReactionEngine(cooldown_s=10.0)
        rx_git = mre.evaluate(
            "github_copilot",
            {"last_commit_sha": "aaa111", "dirty_count": 3},
            {"last_commit_sha": "bbb222", "dirty_count": 0},
            now=50.0,
        )
        self.assertIsNotNone(rx_git)
        self.assertEqual(rx_git["kind"], "git_commit_landed")
        self.assertTrue(rx_git.get("silent_only"))

        rx_kd = mre.evaluate("kdenlive", {"missing_clips": 2}, {"missing_clips": 0}, now=50.0)
        self.assertEqual(rx_kd["kind"], "kdenlive_media_fixed")

        rx_ob = mre.evaluate("obsidian", {"note_count": 10}, {"note_count": 11}, now=50.0)
        self.assertEqual(rx_ob["kind"], "obsidian_note_saved")

        rx_vid = mre.evaluate("video_player", {"bookmark_count": 1}, {"bookmark_count": 2}, now=50.0)
        self.assertEqual(rx_vid["kind"], "video_bookmark_added")

    def test_new_companions_core_registration_and_base_mode_invariant(self):
        self.assertEqual(list_profile_ids(include_external=False, base_only=True), ["pepako_puppet"])
        for aid, expected_cat, expected_wp, expected_prop in (
            ("github_copilot", "dev_code", "cyber_terminal", "git_terminal_desk"),
            ("obsidian", "os_web", "starlight_loft", "obsidian_crystal_shelf"),
            ("video_player", "creative", "retro_lab", "film_reel_rack"),
            ("libresprite", "creative", "pixel_arcade", "pixel_tablet"),
        ):
            prof = get_profile(aid)
            self.assertEqual(prof["app_id"], aid)
            if aid == "github_copilot":
                self.assertEqual(prof["mascot_name"], "Pearl Mona")
            self.assertEqual(get_companion_category(aid)[0], expected_cat)
            self.assertEqual(default_wallpaper_for_app(aid), expected_wp)
            self.assertEqual(resolve_prop_for_tool(aid, app_id=aid), expected_prop)
            self.assertGreaterEqual(len(get_track_challenges(aid)), 5)
            man = load_mini_app_manifest(aid)
            self.assertIsNotNone(man)
            self.assertGreaterEqual(len(man["quick_actions"]), 4)

        fids = {f["id"] for f in FURNITURE_CATALOG}
        for fid in (
            "git_terminal_desk",
            "obsidian_crystal_shelf",
            "film_reel_rack",
            "pixel_tablet",
            "octocat_plush",
            "kdenlive_clapper",
            "arcade_cabinet",
            "bonsai_tree",
            "vinyl_turntable",
        ):
            self.assertIn(fid, fids)

    def test_verlet_ribbon_and_fof_pink_trombone_ipa(self):
        import cairo
        from companion.voice_engines import render_samuel_sentence_wav
        from companion.voice_pipeline import ipa_to_samuel_frames

        self.assertIn("verlet_ribbon", MOTION_STYLES)
        vr = create_sprite_engine("verlet_ribbon")
        self.assertIsInstance(vr, VerletRibbonEngine)
        vr.configure({"stiffness": 0.85, "wind": 0.5, "length": 1.2, "ribbon_style": "pixel_scarf", "color_preset": "cyan"})
        sm = PngTuberStateMachine(rng=random.Random(9))
        sm.speaking = True
        before_tail = list(vr._nodes[-1])
        vr.poke(120.0, -40.0)
        for _ in range(8):
            vr.step(0.033, sm)
        self.assertNotEqual(vr._nodes[-1], before_tail)

        # Verify Cairo overlay renders cleanly onto an ARGB32 image surface
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 240, 240)
        ctx = cairo.Context(surf)
        vr.draw_overlay(ctx, sm, 120.0, 220.0, 200.0, 200.0)
        self.assertTrue(np.any(np.frombuffer(surf.get_data(), dtype=np.uint8) > 0))

        schema = get_engine_settings_schema("motion", "verlet_ribbon")
        self.assertIsNotNone(schema)

        # Diphthong glides + plosive closure/burst in deterministic offline mode
        frames = ipa_to_samuel_frames("play tight", use_espeak=False)
        self.assertGreaterEqual(len(frames), 8)
        durs = [f[6] for f in frames]
        self.assertIn(0.32, durs)  # plosive closure frame
        self.assertIn(0.48, durs)  # plosive release burst frame

        with tempfile.TemporaryDirectory() as tmp:
            out_wav = Path(tmp) / "samuel_fof.wav"
            res = render_samuel_sentence_wav(
                "Hello bright pixel world?",
                out_wav,
                pitch=1.1,
                speed=1.0,
                tract_scale=0.92,
                vibrato=0.35,
                use_ipa=True,
            )
            self.assertEqual(res["engine"], "samuel_ipa")
            self.assertGreater(res["duration_s"], 0.25)
            self.assertTrue(out_wav.is_file())
            with wave.open(str(out_wav), "rb") as wf:
                data = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2")
            self.assertGreater(int(np.max(np.abs(data))), 1000)

        mre = MicroReactionEngine(cooldown_s=10.0)
        rx_px = mre.evaluate("libresprite", {}, {"sheet_exported": True}, now=100.0)
        self.assertIsNotNone(rx_px)
        self.assertEqual(rx_px["kind"], "sheet_exported")


if __name__ == "__main__":
    unittest.main()
