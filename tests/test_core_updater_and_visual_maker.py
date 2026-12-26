"""Unit tests for Mesh3DEngine smooth gaze, safe core updater, and Visual Sprite Maker helpers."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from PIL import Image

from companion.core_updater import (
    apply_safe_core_update,
    create_core_rollback_snapshot,
    inspect_core_update_status,
    rollback_core_update,
)
from companion.studio import (
    attach_companion_mesh,
    auto_align_sprite_to_idle,
    import_companion_sprite,
    inspect_companion_sprites,
    update_companion_character_meta,
)
from shared.ai_lab.pngtuber import PngTuberStateMachine
from shared.ai_lab.sprite_engines import create_sprite_engine


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )


def _init_temp_repo_pair(base: Path) -> tuple[Path, Path]:
    upstream = base / "upstream.git"
    upstream.mkdir()
    _git(upstream, "init", "--bare", "-b", "main")

    seed = base / "seed"
    seed.mkdir()
    _git(seed, "init", "-b", "main")
    _git(seed, "config", "user.name", "Test")
    _git(seed, "config", "user.email", "test@example.com")
    (seed / "core.py").write_text("VALUE = 1\n", encoding="utf-8")
    (seed / "local_mod.py").write_text("LOCAL = 1\n", encoding="utf-8")
    _git(seed, "add", "-A")
    _git(seed, "commit", "-m", "initial")
    _git(seed, "remote", "add", "origin", str(upstream))
    _git(seed, "push", "-u", "origin", "main")

    local = base / "local"
    _git(base, "clone", str(upstream), str(local))
    _git(local, "config", "user.name", "Test")
    _git(local, "config", "user.email", "test@example.com")
    return upstream, local


class TestMesh3DSmoothGaze(unittest.TestCase):
    def test_look_target_damps_smoothly_and_spin_clamps(self):
        eng = create_sprite_engine("mesh_3d")
        sm = PngTuberStateMachine()
        eng.set_look_target(1.0, 0.5)
        self.assertEqual(eng.look_x, 0.0)
        eng.step(0.05, sm)
        self.assertGreater(eng.look_x, 0.05)
        self.assertLess(eng.look_x, 0.95)
        for _ in range(40):
            eng.step(0.05, sm)
        self.assertAlmostEqual(eng.look_x, 1.0, places=2)
        self.assertAlmostEqual(eng.look_y, 0.5, places=2)

        for _ in range(10):
            eng.poke(fx=100.0)
        self.assertLessEqual(abs(eng.spin_boost), 6.0)
        eng.reset()
        self.assertEqual(eng.look_x, 0.0)
        self.assertEqual(eng.target_look_x, 0.0)


class TestSafeCoreUpdater(unittest.TestCase):
    def test_safe_fast_forward_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            upstream, local = _init_temp_repo_pair(base)

            # Advance upstream
            adv = base / "adv"
            _git(base, "clone", str(upstream), str(adv))
            _git(adv, "config", "user.name", "Up")
            _git(adv, "config", "user.email", "up@example.com")
            (adv / "core.py").write_text("VALUE = 2\n", encoding="utf-8")
            _git(adv, "add", "-A")
            _git(adv, "commit", "-m", "upstream bump")
            _git(adv, "push", "origin", "main")

            ext_dir = base / "exts"
            st = inspect_core_update_status(repo_root=local, fetch=True, extensions_dir=ext_dir)
            self.assertTrue(st["ok"])
            self.assertEqual(st["recommendation"], "safe_fast_forward")
            self.assertEqual(st["behind_commits"], 1)
            self.assertEqual(st["overlapping_files"], [])

            upd = apply_safe_core_update(repo_root=local, extensions_dir=ext_dir)
            self.assertTrue(upd["ok"])
            self.assertTrue(upd["snapshot_tag"].startswith("figures-backup-"))
            self.assertEqual((local / "core.py").read_text(encoding="utf-8"), "VALUE = 2\n")

            rb = rollback_core_update(repo_root=local, tag_name=upd["snapshot_tag"])
            self.assertTrue(rb["ok"])
            self.assertEqual((local / "core.py").read_text(encoding="utf-8"), "VALUE = 1\n")

    def test_overlapping_local_edit_blocks_auto_merge(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            upstream, local = _init_temp_repo_pair(base)

            # Local committed change on local_mod.py
            (local / "local_mod.py").write_text("LOCAL = 99\n", encoding="utf-8")
            _git(local, "add", "local_mod.py")
            _git(local, "commit", "-m", "kami edit")

            # Upstream also touches local_mod.py
            adv = base / "adv"
            _git(base, "clone", str(upstream), str(adv))
            _git(adv, "config", "user.name", "Up")
            _git(adv, "config", "user.email", "up@example.com")
            (adv / "local_mod.py").write_text("LOCAL = 2\n", encoding="utf-8")
            _git(adv, "add", "local_mod.py")
            _git(adv, "commit", "-m", "upstream edit")
            _git(adv, "push", "origin", "main")

            ext_dir = base / "exts"
            st = inspect_core_update_status(repo_root=local, fetch=True, extensions_dir=ext_dir)
            self.assertEqual(st["recommendation"], "needs_kami_merge")
            self.assertEqual(st["overlapping_files"], ["local_mod.py"])

            upd = apply_safe_core_update(repo_root=local, extensions_dir=ext_dir)
            self.assertFalse(upd["ok"])
            self.assertEqual(upd["blocked_reason"], "needs_kami_merge")
            self.assertEqual((local / "local_mod.py").read_text(encoding="utf-8"), "LOCAL = 99\n")

    def test_manual_snapshot_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _upstream, local = _init_temp_repo_pair(base)
            snap = create_core_rollback_snapshot(repo_root=local, label="test snap")
            self.assertTrue(snap["ok"])
            self.assertTrue(snap["tag"].startswith("figures-backup-test-snap-"))
            self.assertEqual(snap["kami_local_ref"], "refs/heads/kami-local")


class TestVisualSpriteMakerHelpers(unittest.TestCase):
    def test_import_inspect_align_meta_and_attach_mesh(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            packs = base / "packs"
            src_idle = base / "src_idle.png"
            src_blink = base / "src_blink.png"

            # Idle: 200x300 solid red rectangle
            Image.new("RGBA", (200, 300), (220, 60, 60, 255)).save(src_idle)
            # Blink: smaller 120x180 blue rectangle shifted inside a 512x512 canvas
            b_im = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
            b_im.paste(Image.new("RGBA", (120, 180), (60, 90, 220, 255)), (100, 50))
            b_im.save(src_blink)

            res_i = import_companion_sprite("demo_bot", "idle", src_idle, normalize_512=True, packs_dir=packs)
            self.assertTrue(res_i["ok"])
            self.assertEqual((res_i["width"], res_i["height"]), (512, 512))

            res_b = import_companion_sprite("demo_bot", "blink", src_blink, normalize_512=False, packs_dir=packs)
            self.assertTrue(res_b["ok"])

            aligned = auto_align_sprite_to_idle("demo_bot", "blink", packs_dir=packs)
            self.assertTrue(aligned["ok"])
            info = inspect_companion_sprites("demo_bot", packs_dir=packs)
            i_bb = info["states"]["idle"]["bbox"]
            b_bb = info["states"]["blink"]["bbox"]
            self.assertEqual(i_bb[3], b_bb[3])  # Bottom edges flush!
            self.assertAlmostEqual(i_bb[3] - i_bb[1], b_bb[3] - b_bb[1], delta=2)

            meta = update_companion_character_meta(
                "demo_bot",
                sprite_engine="mesh_3d",
                display_size=260,
                credits="Unit test artist",
                packs_dir=packs,
            )
            self.assertTrue(meta["ok"])
            self.assertEqual(meta["manifest"]["sprite_engine"], "mesh_3d")
            self.assertEqual(meta["manifest"]["display_size"], [260, 260])
            self.assertEqual(meta["manifest"]["credits"], "Unit test artist")

            obj = base / "tri.obj"
            obj.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="utf-8")
            m_res = attach_companion_mesh("demo_bot", obj, compact_glb=False, packs_dir=packs)
            self.assertTrue(m_res["ok"])
            self.assertEqual(m_res["model_file"], "model.obj")
            self.assertTrue(Path(m_res["path"]).is_file())


if __name__ == "__main__":
    unittest.main()
