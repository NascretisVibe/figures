"""Clean-core unit tests for Peer Broker, Mail-Order Furniture Desk, and Live Furniture Art Styles."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
SHARED_DIR = REPO_ROOT / "shared"
for _p in (str(REPO_ROOT), str(SHARED_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ai_lab.pngtuber import apply_furniture_style_pil  # noqa: E402
from companion.decor import (  # noqa: E402
    FURNITURE_STYLE_CATALOG,
    get_effective_furniture_catalog,
    list_custom_furniture,
    resolve_furniture_style,
)
from companion.furniture_orders import (  # noqa: E402
    ORDER_STYLE_PRESETS,
    cancel_furniture_order,
    deliver_furniture_image,
    list_furniture_orders,
    place_furniture_order,
    sanitize_furniture_id,
    try_express_gemini_delivery,
)
from companion.peer_broker import (  # noqa: E402
    build_agy_wake_command,
    cancel_task,
    claim_task,
    complete_task,
    delegate_task,
    format_handoff_prompt,
    list_projects,
    list_tasks,
    register_project,
    resolve_project,
    unregister_project,
    wake_antigravity_for_task,
)
from companion.room_stage import InteractiveRoomStage  # noqa: E402
from companion.rooms import load_room_decor  # noqa: E402


class TestPeerBrokerAndFurnitureOrders(unittest.TestCase):
    def test_project_registry_crawl_and_resolve(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rooms = root / "rooms"
            scan_base = root / "repos"
            fake_repo = scan_base / "awesome_game"
            (fake_repo / ".git").mkdir(parents=True)
            (fake_repo / ".git" / "HEAD").write_text("ref: refs/heads/dev\n", encoding="utf-8")

            custom_dir = root / "custom_proj"
            custom_dir.mkdir()

            reg = register_project("my_godot_app", custom_dir, tags=("godot", "game"), notes="Main game", rooms_dir=rooms)
            self.assertTrue(reg["ok"])
            self.assertTrue(reg["project"]["exists"])

            projs = list_projects(rooms_dir=rooms, scan_roots=[scan_base], include_discovered=True)
            names = {p["name"] for p in projs}
            self.assertIn("my_godot_app", names)
            self.assertIn("awesome_game", names)
            ag = next(p for p in projs if p["name"] == "awesome_game")
            self.assertEqual(ag["branch"], "dev")

            res = resolve_project("godot", rooms_dir=rooms, scan_roots=[scan_base])
            self.assertTrue(res["ok"])
            self.assertIsNotNone(res["best"])
            self.assertEqual(res["best"]["name"], "my_godot_app")

            unreg = unregister_project("my_godot_app", rooms_dir=rooms)
            self.assertTrue(unreg["ok"])
            self.assertFalse(unregister_project("missing_one", rooms_dir=rooms)["ok"])

    def test_task_queue_lifecycle_and_safe_agy_wake(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rooms = root / "rooms"
            proj = root / "proj_alpha"
            proj.mkdir()
            register_project("proj_alpha", proj, rooms_dir=rooms)

            res = delegate_task(
                title="Fix parser bug",
                prompt="Check edge cases in tokenizer.",
                to_agent="antigravity",
                from_agent="github_copilot",
                project_name="proj_alpha",
                acceptance="All unit tests pass.",
                rooms_dir=rooms,
            )
            self.assertTrue(res["ok"])
            task = res["task"]
            self.assertEqual(task["status"], "open")
            self.assertEqual(Path(task["project_path"]).resolve(), proj.resolve())

            prompt_txt = format_handoff_prompt(task)
            self.assertIn(task["id"], prompt_txt)
            self.assertIn("figures_complete_task", prompt_txt)
            self.assertIn("All unit tests pass.", prompt_txt)

            cmd = build_agy_wake_command(task, interactive=False)
            self.assertNotIn("--dangerously-skip-permissions", cmd)
            self.assertIn("--add-dir", cmd)
            self.assertIn("-p", cmd)

            dry = wake_antigravity_for_task(task["id"], rooms_dir=rooms, interactive=True, dry_run=True)
            self.assertTrue(dry["ok"])
            self.assertTrue(dry["dry_run"])
            self.assertIn("-i", dry["command"])
            self.assertNotIn("--dangerously-skip-permissions", dry["command"])

            self.assertEqual(len(list_tasks(to_agent="antigravity", status="open", rooms_dir=rooms)), 1)
            cl = claim_task(task["id"], "antigravity", rooms_dir=rooms)
            self.assertEqual(cl["task"]["status"], "claimed")
            cp = complete_task(task["id"], "Fixed!", changed_files=("parser.py",), rooms_dir=rooms)
            self.assertEqual(cp["task"]["status"], "done")
            self.assertEqual(cp["task"]["changed_files"], ["parser.py"])

            t2 = delegate_task("Cancel me", "Nope", rooms_dir=rooms)["task"]
            cn = cancel_task(t2["id"], "Not needed", rooms_dir=rooms)
            self.assertEqual(cn["task"]["status"], "cancelled")

    def test_furniture_orders_chroma_key_delivery_and_room_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rooms = root / "rooms"

            self.assertTrue(sanitize_furniture_id("easel").startswith("custom_"))
            ord_res = place_furniture_order(
                app_id="obsidian",
                item_name="Brass Reading Lamp",
                description="Warm vintage desk lamp",
                style_preset="pen_ink",
                layer="back",
                slot="left",
                rooms_dir=rooms,
            )
            self.assertTrue(ord_res["ok"])
            order = ord_res["order"]
            self.assertEqual(order["status"], "ordered")
            self.assertIn("#00FF00", order["nb3_prompt"])
            self.assertIn(ORDER_STYLE_PRESETS["pen_ink"]["prompt_hint"], order["nb3_prompt"])

            # Synthetic neon-green background prop
            src_png = root / "lamp_raw.png"
            raw = Image.new("RGBA", (256, 256), (0, 255, 0, 255))
            ImageDraw.Draw(raw).rectangle((80, 60, 176, 210), fill=(196, 152, 72, 255))
            raw.save(src_png, format="PNG")

            deliv = deliver_furniture_image(
                order["id"],
                src_png,
                auto_chroma_key=True,
                pin_to_room=True,
                rooms_dir=rooms,
            )
            self.assertTrue(deliv["ok"], deliv)
            self.assertEqual(deliv["order"]["status"], "delivered")

            dst_png = Path(deliv["delivered_path"])
            self.assertTrue(dst_png.is_file())
            with Image.open(dst_png) as out_im:
                arr = np.array(out_im.convert("RGBA"))
                # Corners keyed to transparent
                self.assertEqual(int(arr[0, 0, 3]), 0)
                self.assertEqual(int(arr[0, -1, 3]), 0)
                # Opaque center preserved
                self.assertGreater(int(arr[out_im.height // 2, out_im.width // 2, 3]), 200)

            custom_list = list_custom_furniture("obsidian", rooms_dir=rooms)
            self.assertEqual(len(custom_list), 1)
            cid = custom_list[0]["id"]
            eff = get_effective_furniture_catalog("obsidian", rooms_dir=rooms)
            self.assertTrue(any(it["id"] == cid for it in eff))

            decor = load_room_decor("obsidian", rooms_dir=rooms)
            self.assertIn(cid, decor["room_back_decor"])

            stage = InteractiveRoomStage(app_id="obsidian", rooms_dir=rooms)
            stage.sync_from_decor(decor, app_id="obsidian")
            self.assertIn(cid, stage.back_decor_ids)
            plan = stage.compute_room_plan(340, 290, 170, 278, 180, 190)
            self.assertTrue(any(b["id"] == cid for b in plan["back_furniture"]))
            self.assertEqual(plan["back_furniture"][0]["furniture_style"], "pen_ink")

            # Test cancel on separate order
            o2 = place_furniture_order("gimp", "Tiny Mug", rooms_dir=rooms)["order"]
            self.assertEqual(cancel_furniture_order(o2["id"], rooms_dir=rooms)["order"]["status"], "cancelled")
            self.assertEqual(len(list_furniture_orders(app_id="gimp", rooms_dir=rooms)), 1)

    def test_express_gemini_delivery_zero_retry_on_429_and_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms = Path(tmp) / "rooms"
            o_429 = place_furniture_order("gimp", "Quota Mug", rooms_dir=rooms)["order"]
            calls = {"n": 0}

            def _mock_429(_url, _payload):
                calls["n"] += 1
                return 429, '{"error": "rate limit exceeded"}'

            res_429 = try_express_gemini_delivery(
                o_429["id"],
                config={"gemini_api_key": "fake-test-key"},
                rooms_dir=rooms,
                http_fn=_mock_429,
            )
            self.assertFalse(res_429["ok"])
            self.assertEqual(res_429["status"], "quota_paused")
            self.assertEqual(calls["n"], 1)  # Strictly zero auto-retries!

            o_ok = place_furniture_order("gimp", "Star Mug", style_preset="cel_flat", rooms_dir=rooms)["order"]
            buf = io.BytesIO()
            img = Image.new("RGBA", (128, 128), (0, 255, 0, 255))
            ImageDraw.Draw(img).ellipse((32, 32, 96, 96), fill=(255, 220, 60, 255))
            img.save(buf, format="PNG")
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")

            def _mock_ok(_url, _payload):
                return 200, json.dumps({"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": b64}}]}}]})

            res_ok = try_express_gemini_delivery(
                o_ok["id"],
                config={"gemini_api_key": "fake-test-key"},
                rooms_dir=rooms,
                http_fn=_mock_ok,
            )
            self.assertTrue(res_ok["ok"], res_ok)
            self.assertEqual(res_ok["order"]["status"], "delivered")

    def test_apply_furniture_style_pil_all_modes_and_ui_exports(self):
        base = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(base)
        d.rectangle((14, 14, 50, 50), fill=(210, 95, 70, 255))
        d.ellipse((22, 22, 42, 42), fill=(80, 180, 220, 255))
        base_arr = np.array(base)

        style_ids = [s["id"] for s in FURNITURE_STYLE_CATALOG]
        for expected in ("auto", "clean", "sticker_cutout", "pen_ink", "pixel_dither", "cel_flat", "blueprint", "woodcut_cozy"):
            self.assertIn(expected, style_ids)
        self.assertEqual(resolve_furniture_style("auto", "obsidian"), "pen_ink")
        self.assertEqual(resolve_furniture_style("auto", "libresprite"), "pixel_dither")
        self.assertEqual(resolve_furniture_style("blueprint", "obsidian"), "blueprint")

        clean_out = apply_furniture_style_pil(base, "clean")
        self.assertTrue(np.array_equal(np.array(clean_out), base_arr))

        for sid in ("sticker_cutout", "pen_ink", "pixel_dither", "cel_flat", "blueprint", "woodcut_cozy"):
            styled = apply_furniture_style_pil(base, sid)
            self.assertEqual(styled.mode, "RGBA")
            sarr = np.array(styled)
            if sid == "sticker_cutout":
                self.assertGreater(styled.width, base.width)
            else:
                self.assertEqual(styled.size, base.size)
                self.assertFalse(np.array_equal(sarr, base_arr), f"{sid} did not modify pixels")

        import companion.ui as ui_pkg

        self.assertIn("open_peer_hub_dialog", ui_pkg.__all__)
        self.assertTrue(callable(ui_pkg.open_peer_hub_dialog))


if __name__ == "__main__":
    unittest.main()
