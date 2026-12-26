"""Unit tests for lightweight 3D mesh renderer, thinking-glow gating, interaction lines, and mascot names."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import tempfile
import unittest

from companion.decor import RoomDecorStage, resolve_decor_mesh_path
from companion.engine_settings import get_engine_settings_schema
from companion.interactions import BUILTIN_INTERACTIONS
from companion.profiles import get_profile
from shared.ai_lab.mesh3d import (
    create_demo_prism_mesh,
    load_mesh_3d,
    render_mesh_pil,
    repack_glb_compact,
)
from shared.ai_lab.pngtuber import MOTION_STYLES, PngTuberStateMachine
from shared.ai_lab.sprite_engines import create_sprite_engine


def _write_minimal_triangle_glb(path: Path) -> Path:
    verts = struct.pack(
        "<9f",
        0.0, 1.0, 0.0,
        -1.0, -1.0, 0.0,
        1.0, -1.0, 0.0,
    )
    indices = struct.pack("<3H2x", 0, 1, 2)
    bin_data = verts + indices
    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [
            {
                "primitives": [
                    {
                        "attributes": {"POSITION": 0},
                        "indices": 1,
                        "material": 0,
                    }
                ]
            }
        ],
        "materials": [
            {
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.2, 0.8, 1.0, 1.0],
                    "metallicFactor": 0.0,
                }
            }
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(verts)},
            {"buffer": 0, "byteOffset": len(verts), "byteLength": len(indices)},
        ],
        "buffers": [{"byteLength": len(bin_data)}],
    }
    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    pad = (4 - (len(json_bytes) % 4)) % 4
    if pad:
        json_bytes += b" " * pad
    total = 12 + 8 + len(json_bytes) + 8 + len(bin_data)
    with path.open("wb") as fh:
        fh.write(struct.pack("<4sII", b"glTF", 2, total))
        fh.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        fh.write(json_bytes)
        fh.write(struct.pack("<II", len(bin_data), 0x004E4942))
        fh.write(bin_data)
    return path


class TestThinkingGlowAndPolish(unittest.TestCase):
    def test_thinking_glow_gating(self):
        sm = PngTuberStateMachine()
        sm.set_mood("thinking", thinking_glow=False)
        for _ in range(10):
            sm.tick(0.5)
        self.assertEqual(sm.mood, "thinking")
        self.assertEqual(sm.thinking_intensity(), 0.0)

        sm.set_mood("idle")
        sm.set_mood("thinking")
        for _ in range(10):
            sm.tick(0.5)
        self.assertEqual(sm.mood, "thinking")
        self.assertGreater(sm.thinking_intensity(), 0.0)

    def test_posture_check_removed_from_stretch_yawn(self):
        stretch = next(it for it in BUILTIN_INTERACTIONS if it["id"] == "stretch_yawn")
        joined = " ".join(stretch["speech_lines"]).lower()
        self.assertNotIn("quick posture check", joined)

    def test_snap_and_scratch_mascot_names(self):
        self.assertEqual(get_profile("snap")["mascot_name"], "Alonzo")
        self.assertEqual(get_profile("scratch")["mascot_name"], "Scratch Cat")


class TestMesh3DRendererAndDecor(unittest.TestCase):
    def test_demo_prism_and_pil_render(self):
        mesh = create_demo_prism_mesh()
        self.assertEqual(mesh.faces.shape[0], 16)
        im = render_mesh_pil(mesh, size=96, yaw=0.4, pitch=0.2)
        self.assertEqual(im.mode, "RGBA")
        self.assertIsNotNone(im.getbbox())

    def test_obj_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj_path = Path(tmp) / "quad.obj"
            obj_path.write_text(
                "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3 4\n",
                encoding="utf-8",
            )
            mesh = load_mesh_3d(obj_path)
            self.assertEqual(len(mesh.faces), 2)
            self.assertIsNotNone(render_mesh_pil(mesh, size=64).getbbox())

    def test_glb_compact_repack_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = _write_minimal_triangle_glb(Path(tmp) / "src.glb")
            dst = Path(tmp) / "compact.glb"
            repack_glb_compact(src, dst, max_tex_size=128)
            self.assertTrue(dst.is_file())
            mesh = load_mesh_3d(dst)
            self.assertEqual(len(mesh.faces), 1)

    def test_mesh3d_engine_registered_and_schema(self):
        self.assertIn("mesh_3d", MOTION_STYLES)
        eng = create_sprite_engine("mesh_3d")
        self.assertEqual(eng.engine_id, "mesh_3d")
        self.assertTrue(eng.renders_procedural)
        schema = get_engine_settings_schema("motion", "mesh_3d")
        keys = {f["key"] for f in schema["fields"]}
        self.assertTrue({"spin_speed", "pitch_deg", "look_tracking", "wireframe_edges", "model_path"}.issubset(keys))

    def test_decor_mesh_resolution_and_spin_angle(self):
        with tempfile.TemporaryDirectory() as tmp:
            assets_dir = Path(tmp) / "assets"
            furn_dir = assets_dir / "decor" / "furniture"
            furn_dir.mkdir(parents=True, exist_ok=True)
            glb = _write_minimal_triangle_glb(furn_dir / "godette_plush.glb")

            resolved = resolve_decor_mesh_path("furniture", "godette_plush", "godot", assets_dir=assets_dir, rooms_dir=Path(tmp) / "rooms")
            self.assertEqual(resolved, glb)

            stage = RoomDecorStage(app_id="godot", assets_dir=assets_dir, rooms_dir=Path(tmp) / "rooms")
            stage.sync_from_decor({"furniture": ["godette_plush"]}, app_id="godot")
            stage.step(0.1)
            plan = stage.compute_render_plan(120.0, 200.0, 180.0, 180.0)
            self.assertEqual(len(plan["furniture"]), 1)
            self.assertEqual(plan["furniture"][0]["mesh_path"], glb)
            self.assertGreater(plan["furniture"][0]["spin_angle"], 0.0)


if __name__ == "__main__":
    unittest.main()
