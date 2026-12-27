"""Unit tests for modular sprite/puppet engines (Wasu linkage, Souptoys physics) and desktop launcher."""

import json
import math
from pathlib import Path
import random
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SHARED_DIR = REPO_ROOT / "shared"
for p in (str(REPO_ROOT), str(SHARED_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from ai_lab.pngtuber import (  # noqa: E402
    MOTION_STYLES,
    PngTuberStateMachine,
    generate_starter_wilber_pack,
    load_paper_doll_rig,
    slice_sprite_into_paper_doll,
)
from ai_lab.sprite_engines import (  # noqa: E402
    SPRITE_ENGINE_REGISTRY,
    PosePuppetAnimationEngine,
    Puppet25DParallaxEngine,
    SouptoysPhysicsPuppetEngine,
    WasuLinkagePuppetEngine,
    create_sprite_engine,
    list_sprite_engines,
    load_custom_pack_engine,
)
from scripts.install_desktop_launcher import install_launcher, uninstall_launcher  # noqa: E402


def _make_sample_rig():
    return {
        "name": "Test Puppet",
        "joint_pin": "brass_brad",
        "canvas_size": (256.0, 256.0),
        "parts": [
            {
                "id": "torso",
                "file": "rig_parts/torso.png",
                "parent": None,
                "pivot": [0.5, 1.0],
                "attach": [0.5, 1.0],
                "z": 0,
                "motion": "breathe",
                "amp": 0.05,
                "freq": 2.0,
                "phase": 0.0,
                "base_w": 120.0,
                "base_h": 120.0,
                "joint_pin": "none",
            },
            {
                "id": "head",
                "file": "rig_parts/head_idle.png",
                "parent": "torso",
                "pivot": [0.5, 0.9],
                "attach": [0.5, 0.15],
                "z": 10,
                "motion": "head_bob",
                "amp": 0.10,
                "freq": 2.4,
                "phase": 0.0,
                "base_w": 110.0,
                "base_h": 110.0,
                "stiffness": 42.0,
                "damping": 5.5,
                "mass": 0.85,
                "gravity": 9.8,
                "joint_pin": "brass_brad",
            },
            {
                "id": "tail",
                "file": "rig_parts/tail.png",
                "parent": "torso",
                "pivot": [0.1, 0.5],
                "attach": [0.85, 0.7],
                "z": -5,
                "motion": "tail_wag",
                "amp": 0.14,
                "phase": -1.0,
                "base_w": 80.0,
                "base_h": 50.0,
                "stiffness": 30.0,
                "damping": 4.2,
                "mass": 0.5,
                "gravity": 12.0,
                "joint_pin": "brass_brad",
            },
        ],
    }


class TestSpriteEngines(unittest.TestCase):
    def test_all_seven_engines_registered_and_synced_with_motion_styles(self):
        expected = {
            "smooth",
            "paper_doll",
            "mechanical",
            "wasu_puppet",
            "wasu_physics",
            "souptoys_physics",
            "puppet_25d",
            "pose_puppet",
            "oscilloscope_crt",
            "mesh_3d",
            "still",
            "flipbook_cel",
            "comic_squash",
            "verlet_ribbon",
        }
        self.assertEqual(set(SPRITE_ENGINE_REGISTRY.keys()), expected)
        self.assertEqual(set(list_sprite_engines().keys()), expected)
        self.assertTrue(expected.issubset(set(MOTION_STYLES.keys())))

        rig = _make_sample_rig()
        sm = PngTuberStateMachine(rng=random.Random(3))
        for eid in expected:
            eng = create_sprite_engine(eid)
            self.assertEqual(eng.engine_id, eid)
            eng.step(0.033, sm, rig=rig)
            trs = eng.solve_rig(rig, sm, target_w=256, target_h=256, anchor_x=128, anchor_y=240)
            if eng.uses_rig:
                self.assertEqual(len(trs), 3)
            else:
                self.assertEqual(trs, [])

    def test_wasu_linkage_rigid_cardstock_and_pull_tab(self):
        rig = _make_sample_rig()
        sm = PngTuberStateMachine(rng=random.Random(11))
        eng = WasuLinkagePuppetEngine()

        # Idle baseline
        for _ in range(30):
            sm.tick(0.033)
            eng.step(0.033, sm, rig=rig)
        idle_tr = {t["id"]: t for t in eng.solve_rig(rig, sm, target_w=256, target_h=256, anchor_x=128, anchor_y=240)}
        for t in idle_tr.values():
            self.assertEqual(t["scale_x"], 1.0)
            self.assertEqual(t["scale_y"], 1.0)
            self.assertTrue(t["paper_shadow"])
        # Seamless PEPAKO front joints by default; paper_tab shown only when requested explicitly
        self.assertEqual(idle_tr["head"]["joint_pin"], "none")
        rig_tab = json.loads(json.dumps(rig))
        rig_tab["parts"][1]["joint_pin"] = "paper_tab"
        tab_tr = {t["id"]: t for t in eng.solve_rig(rig_tab, sm, target_w=256, target_h=256, anchor_x=128, anchor_y=240)}
        self.assertEqual(tab_tr["head"]["joint_pin"], "paper_tab")

        # Speaking drives pull-tab sharply upward & tilts cardstock head cleanly
        sm.say("Pull the tab!", duration_s=1.0)
        sm.talk_mouth_open = True
        for _ in range(15):
            eng.step(0.033, sm, rig=rig)
        talk_tr = {t["id"]: t for t in eng.solve_rig(rig, sm, target_w=256, target_h=256, anchor_x=128, anchor_y=240)}
        self.assertGreater(eng.pull_pos, 0.55)
        self.assertNotAlmostEqual(talk_tr["head"]["angle_rad"], idle_tr["head"]["angle_rad"], places=2)
        self.assertLess(talk_tr["head"]["y"], idle_tr["head"]["y"])

    def test_souptoys_physics_drag_inertia_poke_and_stability(self):
        rig = _make_sample_rig()
        sm = PngTuberStateMachine(rng=random.Random(19))
        eng = SouptoysPhysicsPuppetEngine()

        # Desktop drag motion swings head and tail without exploding
        eng.inject_motion(42.0, -18.0, dt=0.033)
        eng.step(0.033, sm, rig=rig)
        swung = {t["id"]: t for t in eng.solve_rig(rig, sm, target_w=256, target_h=256, anchor_x=128, anchor_y=240)}
        self.assertNotAlmostEqual(swung["head"]["angle_rad"], 0.0, places=2)
        peak_ang = abs(swung["head"]["angle_rad"])

        # Let damped spring settle over ~3 seconds
        for _ in range(100):
            eng.step(0.03, sm, rig=rig)
        settled = {t["id"]: t for t in eng.solve_rig(rig, sm, target_w=256, target_h=256, anchor_x=128, anchor_y=240)}
        self.assertFalse(math.isnan(settled["head"]["angle_rad"]))
        self.assertLess(abs(settled["head"]["angle_rad"]), peak_ang * 0.35)

        # Poke flicks parts and rebounds smoothly
        eng.poke(fx=120.0, fy=-150.0)
        eng.step(0.04, sm, rig=rig)
        poked = {t["id"]: t for t in eng.solve_rig(rig, sm, target_w=256, target_h=256, anchor_x=128, anchor_y=240)}
        self.assertGreater(abs(poked["head"]["angle_rad"]), 0.05)

    def test_custom_pack_engine_loader_and_opt_in_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "puppet_pack"
            pdir.mkdir()
            (pdir / "character.json").write_text(json.dumps({"sprite_engine": "wasu_puppet"}), encoding="utf-8")
            eid, inst = load_custom_pack_engine(pdir, allow_custom_code=False)
            self.assertEqual(eid, "wasu_puppet")
            self.assertIsInstance(inst, WasuLinkagePuppetEngine)

            # Custom sprite_engine.py ignored when allow_custom_code=False
            (pdir / "sprite_engine.py").write_text(
                "from ai_lab.sprite_engines import SpriteEngineBase\n"
                "class CustomTest(SpriteEngineBase):\n"
                "    engine_id = 'custom_test'\n"
                "    label = 'Custom'\n"
                "    uses_rig = True\n"
                "def create_engine():\n"
                "    return CustomTest()\n",
                encoding="utf-8",
            )
            eid_safe, _ = load_custom_pack_engine(pdir, allow_custom_code=False)
            self.assertEqual(eid_safe, "wasu_puppet")
            eid_opt, inst_opt = load_custom_pack_engine(pdir, allow_custom_code=True)
            self.assertEqual(eid_opt, "custom_test")
            self.assertTrue(inst_opt.uses_rig)

    def test_desktop_launcher_install_uninstall_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp) / "local"
            res_in = install_launcher(prefix=prefix)
            self.assertTrue(res_in["ok"])
            self.assertTrue(Path(res_in["bin"]).is_file())
            self.assertTrue(Path(res_in["desktop"]).is_file())
            self.assertIn("Name=Figures", Path(res_in["desktop"]).read_text(encoding="utf-8"))
            self.assertTrue(res_in["icons"])
            res_un = uninstall_launcher(prefix=prefix)
            self.assertGreaterEqual(len(res_un["removed"]), 4)
            self.assertFalse(Path(res_in["bin"]).exists())
            self.assertFalse(Path(res_in["legacy_bin"]).exists())
            self.assertFalse(Path(res_in["desktop"]).exists())

    def test_auto_sliced_pack_works_with_wasu_and_souptoys(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "wilber"
            generate_starter_wilber_pack(pdir, size=192)
            slice_sprite_into_paper_doll(pdir)
            rig = load_paper_doll_rig(pdir)
            sm = PngTuberStateMachine(rng=random.Random(5))
            for eid in ("wasu_puppet", "souptoys_physics"):
                eng = create_sprite_engine(eid)
                eng.poke(80.0, -100.0)
                eng.step(0.033, sm, rig=rig)
                trs = eng.solve_rig(rig, sm, target_w=192, target_h=192, anchor_x=96, anchor_y=184)
                self.assertEqual([t["id"] for t in trs], ["torso", "head"])

    def test_appendage_aware_slicer_keeps_tall_tail_on_torso(self):
        import numpy as np
        from PIL import Image
        from ai_lab.pngtuber import _detect_neck_cut, _slice_two_piece_rgba

        # Synthetic silhouette: central head + torso AND a tall detached tail on viewer-left rising above neck
        canvas = np.zeros((160, 160, 4), dtype=np.uint8)
        # Central torso (x=78..122, y=86..148)
        canvas[86:148, 78:122] = (230, 120, 40, 255)
        # Narrow neck bridge (x=92..108, y=70..86)
        canvas[70:86, 92:108] = (235, 130, 45, 255)
        # Head (x=76..124, y=24..70)
        canvas[24:70, 76:124] = (240, 140, 50, 255)
        # Tall detached left tail joining near hip (y=120..145) and rising up to y=35 across transparent gap x=48..77
        canvas[35:145, 24:48] = (255, 180, 30, 255)
        canvas[128:145, 48:80] = (245, 140, 40, 255)

        pil = Image.fromarray(canvas, mode="RGBA")
        bbox, neck_y, neck_x = _detect_neck_cut(canvas, neck_ratio=0.45)
        torso_im, head_im, _meta = _slice_two_piece_rgba(pil, bbox, neck_y, neck_x, overlap_px=8)
        # Head cutout must NOT contain the detached left tail tip at x=30, y=50
        head_a = np.asarray(head_im)[..., 3]
        torso_a = np.asarray(torso_im)[..., 3]
        self.assertGreater(int(torso_a.sum()), 0)
        self.assertEqual(int(head_a[30:55, 10:35].max()), 0)

        # Also smoke-test against real Kit idle.png if present
        kit_idle = REPO_ROOT / "assets" / "firefox_kit" / "idle.png"
        if kit_idle.is_file():
            with Image.open(kit_idle) as kim:
                k_rgba = kim.convert("RGBA")
                k_arr = np.asarray(k_rgba, dtype=np.uint8)
                kb, kny, knx = _detect_neck_cut(k_arr)
                kt, kh, _km = _slice_two_piece_rgba(k_rgba, kb, kny, knx, overlap_px=10)
                kh_arr = np.asarray(kh)
                # Far-left upper region where Kit's fluffy tail tip rises should remain transparent in head cutout
                self.assertEqual(int(kh_arr[200:260, 80:140, 3].max()), 0)
                self.assertGreater(int(np.asarray(kt)[..., 3].sum()), 5000)

    def test_puppet_25d_parallax_foreshortening_yaw_files_and_gaze(self):
        rig = _make_sample_rig()
        rig["parts"][1]["depth"] = 1.1
        rig["parts"][1]["parallax_px"] = 14.0
        rig["parts"][1]["yaw_files"] = {
            "left": "rig_parts/head_left.png",
            "center": "rig_parts/head_center.png",
            "right": "rig_parts/head_right.png",
        }
        rig["parts"][2]["depth"] = -0.8
        rig["parts"][2]["parallax_px"] = 14.0

        sm = PngTuberStateMachine(rng=random.Random(21))
        eng = Puppet25DParallaxEngine()
        base = {t["id"]: t for t in eng.solve_rig(rig, sm, target_w=256, target_h=256, anchor_x=128, anchor_y=240)}
        self.assertEqual(base["head"]["active_file"], "rig_parts/head_center.png")

        # Gaze target drives yaw positive and pitch negative smoothly over ticks
        eng.set_look_target(0.9, -0.4)
        for _ in range(20):
            eng.step(0.03, sm, rig=rig)
        self.assertGreater(eng.yaw, 0.5)
        self.assertLess(eng.pitch, -0.2)

        turned_r = {t["id"]: t for t in eng.solve_rig(rig, sm, target_w=256, target_h=256, anchor_x=128, anchor_y=240)}
        self.assertEqual(turned_r["head"]["active_file"], "rig_parts/head_right.png")
        self.assertLess(turned_r["head"]["scale_x"], 1.0)
        # Positive depth shifts right (+x) while negative depth shifts left (-x) relative to neutral yaw=0
        eng_zero = Puppet25DParallaxEngine()
        eng_zero._parts = json.loads(json.dumps(eng._parts))
        neutral = {t["id"]: t for t in eng_zero.solve_rig(rig, sm, target_w=256, target_h=256, anchor_x=128, anchor_y=240)}
        self.assertGreater(turned_r["head"]["x"], neutral["head"]["x"])
        self.assertLess(turned_r["tail"]["x"], neutral["tail"]["x"])

        # Negative yaw selects 'left' pose file
        eng.yaw = -0.75
        turned_l = {t["id"]: t for t in eng.solve_rig(rig, sm, target_w=256, target_h=256, anchor_x=128, anchor_y=240)}
        self.assertEqual(turned_l["head"]["active_file"], "rig_parts/head_left.png")

    def test_pose_puppet_mood_choreography_and_custom_overrides(self):
        rig = _make_sample_rig()
        rig["parts"].append(
            {
                "id": "arm_l",
                "file": "rig_parts/arm_l.png",
                "parent": "torso",
                "pivot": [0.5, 0.1],
                "attach": [0.1, 0.3],
                "z": 5,
                "motion": "arm_wave",
                "base_w": 40.0,
                "base_h": 60.0,
            }
        )
        rig["parts"].append(
            {
                "id": "arm_r",
                "file": "rig_parts/arm_r.png",
                "parent": "torso",
                "pivot": [0.5, 0.1],
                "attach": [0.9, 0.3],
                "z": 5,
                "motion": "arm_wave",
                "base_w": 40.0,
                "base_h": 60.0,
            }
        )
        sm = PngTuberStateMachine(rng=random.Random(31))
        eng = PosePuppetAnimationEngine()

        def _settle(mood_name):
            sm.set_mood(mood_name)
            for _ in range(30):
                sm.tick(0.03)
                eng.step(0.03, sm, rig=rig)
            return {
                t["id"]: t
                for t in eng.solve_rig(rig, sm, target_w=256, target_h=256, anchor_x=128, anchor_y=240)
            }

        happy_tr = _settle("happy")
        think_tr = _settle("thinking")
        sleepy_tr = _settle("sleepy")
        alert_tr = _settle("alert")

        self.assertLess(happy_tr["arm_l"]["angle_rad"], sleepy_tr["arm_l"]["angle_rad"])
        self.assertLess(think_tr["arm_r"]["angle_rad"], 0.0)
        self.assertGreater(alert_tr["arm_r"]["angle_rad"], think_tr["arm_r"]["angle_rad"])
        self.assertGreater(think_tr["head"]["angle_rad"], sleepy_tr["head"]["angle_rad"])

        # Custom declarative mood_poses override in rig.json
        rig["mood_poses"] = {"happy": {"arm_l": {"angle": 1.05, "dx": 8.0, "dy": -12.0}}}
        ovr_tr = _settle("happy")
        self.assertGreater(ovr_tr["arm_l"]["angle_rad"], 0.5)

    def test_pepako_svg_puppet_pack_and_all_engines(self):
        from ai_lab.pngtuber import load_character_pack

        pdir = REPO_ROOT / "assets" / "pepako_puppet"
        self.assertTrue(pdir.is_dir())
        pack = load_character_pack(pdir, auto_create_starter=False)
        self.assertEqual(
            set(pack["states"].keys()),
            {"idle", "blink", "talk", "thinking", "happy", "sleepy", "asleep", "alert"},
        )
        char_doc = json.loads((pdir / "character.json").read_text(encoding="utf-8"))
        self.assertEqual(char_doc.get("sprite_engine"), "puppet_25d")

        rig = load_paper_doll_rig(pdir)
        self.assertIsNotNone(rig)
        part_ids = {p["id"] for p in rig["parts"]}
        expected_ids = {"legs", "tail", "arm_l", "arm_r", "torso", "ear_l", "ear_r", "head", "face_features"}
        self.assertEqual(part_ids, expected_ids)
        face_part = next(p for p in rig["parts"] if p["id"] == "face_features")
        self.assertGreater(face_part["depth"], 0.5)
        self.assertFalse(face_part["paper_shadow"])

        sm = PngTuberStateMachine(rng=random.Random(13))
        for eid in ("puppet_25d", "wasu_puppet", "souptoys_physics", "paper_doll", "mechanical"):
            eng = create_sprite_engine(eid)
            sm.say("Testing Pepako!", duration_s=1.0)
            sm.talk_mouth_open = True
            eng.inject_motion(40.0, -15.0, dt=0.033)
            for _ in range(10):
                eng.step(0.033, sm, rig=rig)
            trs = {
                t["id"]: t
                for t in eng.solve_rig(rig, sm, target_w=220, target_h=220, anchor_x=110, anchor_y=210)
            }
            self.assertEqual(set(trs.keys()), part_ids)
            for t in trs.values():
                self.assertFalse(math.isnan(t["x"]) or math.isnan(t["y"]) or math.isnan(t["angle_rad"]))
            if eid == "wasu_puppet":
                # Boots stand remains solidly planted while torso slides upward
                self.assertAlmostEqual(trs["legs"]["y"], 210.0, places=3)
                self.assertEqual(trs["legs"]["angle_rad"], 0.0)


if __name__ == "__main__":
    unittest.main()
