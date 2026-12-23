"""Unit tests for the Nano Banana 3 character pack generator & style-steering tool."""

import base64
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
SHARED_DIR = REPO_ROOT / "shared"
for p in (SCRIPTS_DIR, SHARED_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from ai_lab.providers import ProviderError  # noqa: E402
from generate_character_pack import (  # noqa: E402
    CHARACTER_PRESETS,
    _call_nano_banana,
    apply_zine_postprocess,
    collect_reference_images,
    edit_base_sprite,
    ensure_transparent_rgba,
    generate_base_sprite,
    generate_pose_locked_expressions,
)


def _b64_png(pil_img):
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class TestCharacterPackGenerator(unittest.TestCase):
    def test_ensure_transparent_rgba_native_and_floodfill(self):
        # 1. Native RGBA with transparent corners is preserved
        native = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        native.paste((255, 255, 255, 255), (8, 8, 24, 24))
        out1 = ensure_transparent_rgba(native)
        self.assertEqual(out1.getpixel((0, 0))[3], 0)
        self.assertEqual(out1.getpixel((16, 16)), (255, 255, 255, 255))

        # 2. Solid white exterior backdrop gets flood-filled transparent,
        # while enclosed white pixels inside a dark border stay opaque!
        arr = np.full((32, 32, 3), 255, dtype=np.uint8)
        arr[6:26, 6:26] = (30, 30, 30)
        arr[10:22, 10:22] = (255, 255, 255)
        out2 = ensure_transparent_rgba(Image.fromarray(arr, mode="RGB"))
        self.assertEqual(out2.getpixel((0, 0))[3], 0)
        self.assertEqual(out2.getpixel((16, 16))[3], 255)

    def test_mocked_only_base_edit_and_expressions(self):
        dummy_rgb = Image.new("RGB", (64, 64), (255, 255, 255))
        # Draw a centered square mascot
        for y in range(16, 48):
            for x in range(16, 48):
                dummy_rgb.putpixel((x, y), (90, 75, 65))

        calls = []

        def fake_mm(**kwargs):
            calls.append(kwargs)
            return {
                "text": "",
                "images": [{"mime_type": "image/png", "data": _b64_png(dummy_rgb)}],
                "thinking": "",
                "latency_ms": 50,
            }

        with tempfile.TemporaryDirectory() as tmp:
            pack_dir = Path(tmp) / "wilber_custom"
            idle_path, manifest_path = generate_base_sprite(
                out_dir=pack_dir,
                prompt="test prompt",
                name="Wilber Custom",
                api_key="fake-key",
                size=128,
                multimodal_fn=fake_mm,
            )
            self.assertTrue(idle_path.exists())
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["name"], "Wilber Custom")
            self.assertEqual(manifest["states"], {"idle": "idle.png"})

            edited_path, backup_path = edit_base_sprite(
                base_path=idle_path,
                instruction="give him round glasses",
                api_key="fake-key",
                size=128,
                multimodal_fn=fake_mm,
            )
            self.assertTrue(edited_path.exists())
            self.assertTrue(backup_path.exists())

            generated, manifest_path2 = generate_pose_locked_expressions(
                base_path=idle_path,
                states=["blink", "talk", "alert"],
                api_key="fake-key",
                size=128,
                multimodal_fn=fake_mm,
            )
            self.assertEqual(len(generated), 3)
            manifest2 = json.loads(manifest_path2.read_text(encoding="utf-8"))
            self.assertEqual(set(manifest2["states"].keys()), {"idle", "blink", "talk", "alert"})
            self.assertEqual(manifest2["pose_shifted_moods"], [])
            self.assertEqual(len(calls), 5)

            gen_hybrid, manifest_path3 = generate_pose_locked_expressions(
                base_path=idle_path,
                states=["blink", "talk", "thinking", "happy"],
                api_key="fake-key",
                size=128,
                multimodal_fn=fake_mm,
                pose_mode="hybrid",
                extra_style_note="keep star pupils",
            )
            self.assertEqual(len(gen_hybrid), 4)
            manifest3 = json.loads(manifest_path3.read_text(encoding="utf-8"))
            self.assertEqual(manifest3["pose_shifted_moods"], ["thinking", "happy", "alert"])
            self.assertIn("keep star pupils", calls[-1]["user_prompt"])
            self.assertEqual(len(calls), 9)

            gen_custom, _ = generate_pose_locked_expressions(
                base_path=idle_path,
                states=["thinking", "alert"],
                api_key="fake-key",
                size=128,
                multimodal_fn=fake_mm,
                pose_mode="hybrid",
                extra_style_note="keep headset",
                state_prompts={
                    "thinking": "Tinkering with a floating holographic touchscreen.",
                    "alert": "Crystal turns bright warning red.",
                },
            )
            self.assertEqual(len(gen_custom), 2)
            self.assertIn("holographic touchscreen", calls[-2]["user_prompt"])
            self.assertIn("keep headset", calls[-2]["user_prompt"])
            self.assertIn("warning red", calls[-1]["user_prompt"])

    def test_expressions_preserve_manifest_fields_and_parallel_chibi(self):
        dummy_rgb = Image.new("RGB", (64, 64), (255, 255, 255))
        for y in range(16, 48):
            for x in range(16, 48):
                dummy_rgb.putpixel((x, y), (220, 190, 110))

        seen_prompts = {}

        def fake_mm(**kwargs):
            seen_prompts[kwargs["user_prompt"][:40]] = kwargs["user_prompt"]
            return {
                "text": "",
                "images": [{"mime_type": "image/png", "data": _b64_png(dummy_rgb)}],
                "thinking": "",
                "latency_ms": 10,
            }

        with tempfile.TemporaryDirectory() as tmp:
            pack_dir = Path(tmp) / "fairy_pack"
            pack_dir.mkdir()
            idle_path = pack_dir / "idle.png"
            dummy_rgb.save(idle_path, format="PNG")
            manifest_path = pack_dir / "character.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "name": "Custom Fairy",
                        "display_size": [156, 156],
                        "float_amplitude": 7.5,
                        "float_speed": 2.4,
                        "states": {"idle": "idle.png"},
                    }
                ),
                encoding="utf-8",
            )

            generated, out_manifest = generate_pose_locked_expressions(
                base_path=idle_path,
                states=["blink", "talk", "thinking", "happy", "sleepy", "alert"],
                api_key="fake-key",
                size=128,
                multimodal_fn=fake_mm,
                pose_mode="chibi",
                workers=2,
            )
            self.assertEqual(len(generated), 6)
            data = json.loads(out_manifest.read_text(encoding="utf-8"))
            self.assertEqual(data["name"], "Custom Fairy")
            self.assertEqual(data["display_size"], [156, 156])
            self.assertEqual(data["float_amplitude"], 7.5)
            self.assertEqual(data["float_speed"], 2.4)
            self.assertEqual(
                set(data["states"].keys()),
                {"idle", "blink", "talk", "thinking", "happy", "sleepy", "alert"},
            )
            self.assertEqual(
                data["pose_shifted_moods"],
                ["thinking", "happy", "sleepy", "alert"],
            )

    def test_collect_reference_images_filtering_sampling_and_nonrecursive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Non-image files & tiny icons should be skipped; subdir ignored
            (root / "style.css").write_text("body{}", encoding="utf-8")
            (root / "script.js").write_text("console.log(1)", encoding="utf-8")
            (root / "icon.svg").write_text("<svg/>", encoding="utf-8")
            Image.new("RGBA", (64, 64), (255, 0, 0, 255)).save(root / "social-tiny.png")

            for i in range(6):
                Image.new("RGBA", (200, 200), (20 * i, 100, 200, 255)).save(root / f"ref_{i:02d}.png")

            sub = root / "style"
            sub.mkdir()
            Image.new("RGB", (300, 300), (10, 20, 30)).save(sub / "nested_style.jpg")

            imgs, paths = collect_reference_images([root], max_images=3, min_dim=128)
            self.assertEqual(len(imgs), 3)
            names = [p.name for p in paths]
            self.assertEqual(names, ["ref_00.png", "ref_02.png", "ref_05.png"])
            self.assertTrue(all(img["mime_type"] == "image/png" and img["data"] for img in imgs))

    def test_call_nano_banana_cascade_and_max_tokens_none(self):
        dummy_rgb = Image.new("RGB", (32, 32), (255, 255, 255))
        seen_cfgs = []
        seen_max_tokens = []

        def flaky_mm(**kwargs):
            seen_cfgs.append(kwargs.get("extra_generation_config"))
            seen_max_tokens.append(kwargs.get("max_tokens"))
            if len(seen_cfgs) == 1:
                raise ProviderError("HTTP 400: background field is not supported")
            return {
                "text": "",
                "images": [{"mime_type": "image/png", "data": _b64_png(dummy_rgb)}],
            }

        out = _call_nano_banana(
            api_key="fake",
            model="gemini-nano-banana-3",
            prompt="test",
            want_transparent=True,
            multimodal_fn=flaky_mm,
        )
        self.assertEqual(out.mode, "RGBA")
        self.assertEqual(len(seen_cfgs), 2)
        self.assertIn("background", seen_cfgs[0]["imageConfig"])
        self.assertNotIn("background", seen_cfgs[1]["imageConfig"])
        self.assertEqual(seen_max_tokens, [None, None])

    def test_presets_and_base_generation_with_refs_and_style_refs(self):
        for key in (
            "wilber-photobash",
            "kiki-splash",
            "inkscape-vector",
            "audacity-wave",
            "kde-katie",
            "cachyos-chibi",
            "antigravity-neon",
            "antigravity-helium",
            "antigravity-helium-solo",
            "antigravity-hydrogen",
            "antigravity-carbon",
            "antigravity-neon-chibi",
            "antigravity-hydrogen-solo",
            "antigravity-opus",
            "antigravity-sonnet-solo",
            "antigravity-sonnet-chibi",
            "antigravity-nanobanana",
        ):
            self.assertIn(key, CHARACTER_PRESETS)

        dummy_rgb = Image.new("RGB", (64, 64), (255, 255, 255))
        captured = {}

        def fake_mm(**kwargs):
            captured["images"] = kwargs.get("images")
            captured["prompt"] = kwargs.get("user_prompt")
            return {"text": "", "images": [{"mime_type": "image/png", "data": _b64_png(dummy_rgb)}]}

        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            char_ref = tpath / "char.png"
            style_ref = tpath / "style.jpg"
            Image.new("RGB", (200, 200), (80, 90, 100)).save(char_ref)
            Image.new("RGB", (200, 200), (240, 200, 180)).save(style_ref)

            idle_path, _ = generate_base_sprite(
                out_dir=tpath / "out",
                prompt=CHARACTER_PRESETS["wilber-photobash"]["prompt"],
                name="Wilber",
                api_key="fake",
                ref_paths=[char_ref],
                style_ref_paths=[style_ref],
                multimodal_fn=fake_mm,
            )
            self.assertTrue(idle_path.exists())
            self.assertEqual(len(captured["images"]), 2)
            self.assertIn("CHARACTER IDENTITY references", captured["prompt"])
            self.assertIn("ART STYLE / MEDIUM references", captured["prompt"])

    def test_apply_zine_postprocess_preserves_alpha_and_adds_texture(self):
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        arr = np.asarray(img, dtype=np.uint8).copy()
        arr[16:48, 16:48] = (140, 140, 140, 255)
        src = Image.fromarray(arr, mode="RGBA")

        out = apply_zine_postprocess(src, seed=42)
        self.assertEqual(out.mode, "RGBA")
        out_arr = np.asarray(out, dtype=np.uint8)
        self.assertEqual(int(out_arr[0, 0, 3]), 0)
        self.assertEqual(int(out_arr[32, 32, 3]), 255)
        # Foreground RGB should now have subtle halftone + grain variation instead of flat 140
        center_rgb = out_arr[20:44, 20:44, :3]
        self.assertFalse(np.all(center_rgb == 140))


if __name__ == "__main__":
    unittest.main()
