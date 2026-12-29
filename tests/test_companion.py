"""Unit tests for the multi-app X-tan / Wilber Companion core modules."""

import json
from pathlib import Path
import random
import sys
import tempfile
import unittest
import urllib.request

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.audio import generate_blip_wav  # noqa: E402
from companion.brain import _salvage_partial_json_text, ask_companion, format_app_state  # noqa: E402
from companion.heuristics import HeuristicEngine  # noqa: E402
from companion.history import append_chat_turn, clear_chat_history, load_recent_chat  # noqa: E402
from companion.memory import append_memory_note, load_memory, save_memory  # noqa: E402
from companion.profiles import (  # noqa: E402
    COMPANION_MODES,
    classify_auto_mode,
    get_mode,
    get_profile,
    list_profile_ids,
)
from companion.rag import retrieve_scoped_context  # noqa: E402
from companion.roaming import MascotRoamer  # noqa: E402
from companion.rooms import append_room_memory_note, default_decor_for, load_room_memory  # noqa: E402
from companion.server import CompanionIPCServer  # noqa: E402
from companion.watcher import (  # noqa: E402
    ActionHistory,
    VisualChangeWatcher,
    analyze_image_heuristics,
    compute_image_change_pct,
    is_target_app_running,
)


class TestCompanionProfilesAndRag(unittest.TestCase):
    def test_profiles_and_text_only_fallbacks(self):
        ids = list_profile_ids()
        self.assertEqual(
            ids,
            [
                "gimp",
                "krita",
                "inkscape",
                "audacity",
                "lmms",
                "godot",
                "snap",
                "scratch",
                "turbowarp",
                "cachyos",
                "kde_kori",
                "kde_konqi",
                "kde_katie",
                "firefox",
                "antigravity_tan",
                "antigravity",
                "antigravity_helium",
                "antigravity_helium_solo",
                "antigravity_hydrogen",
                "antigravity_carbon",
                "antigravity_neon_agent",
                "antigravity_hydrogen_solo",
                "antigravity_opus",
                "antigravity_sonnet_solo",
                "antigravity_sonnet",
                "antigravity_nanobanana",
                "pepako_puppet",
                "libtas",
                "blender",
                "kdenlive",
                "github_copilot",
                "obsidian",
                "video_player",
                "libresprite",
                "steam",
            ],
        )
        kami_dir = get_profile("pepako_puppet")["character_dir"]
        self.assertIsNotNone(kami_dir)
        self.assertTrue((Path(kami_dir) / "character.json").exists())
        gimp_dir = get_profile("gimp")["character_dir"]
        if gimp_dir is not None:
            self.assertTrue((Path(gimp_dir) / "character.json").exists() or Path(gimp_dir).name == "wilber_pngtuber")
        # All core & custom packs have character.json now
        for app_id in (
            "krita",
            "inkscape",
            "audacity",
            "cachyos",
            "firefox",
            "kde_katie",
            "antigravity_tan",
            "antigravity",
            "antigravity_helium",
            "antigravity_helium_solo",
            "antigravity_hydrogen",
            "antigravity_carbon",
            "antigravity_neon_agent",
            "antigravity_hydrogen_solo",
            "antigravity_opus",
            "antigravity_sonnet_solo",
            "antigravity_sonnet",
            "antigravity_nanobanana",
        ):
            cdir = get_profile(app_id)["character_dir"]
            if cdir is not None:
                self.assertTrue((Path(cdir) / "character.json").exists())

    def test_scoped_rag_isolation(self):
        gimp_ctx = "\n".join(retrieve_scoped_context("gimp", "mask edges quick mask", top_k=4))
        self.assertIn("GIMP", gimp_ctx)
        self.assertNotIn("Audacity", gimp_ctx)
        self.assertNotIn("Inkscape", gimp_ctx)

        ink_ctx = "\n".join(retrieve_scoped_context("inkscape", "bezier node path", top_k=4))
        self.assertIn("Inkscape", ink_ctx)
        self.assertNotIn("GIMP", ink_ctx)

        aud_ctx = "\n".join(retrieve_scoped_context("audacity", "background noise reduction loudness", top_k=4))
        self.assertIn("Audacity", aud_ctx)
        self.assertNotIn("Krita", aud_ctx)


class TestCompanionMemory(unittest.TestCase):
    def test_memory_load_save_and_dedupe(self):
        with tempfile.TemporaryDirectory() as tmp:
            mem_path = Path(tmp) / "companion_memory.md"
            starter = load_memory(path=mem_path)
            self.assertIn("Companion Memory", starter)

            save_memory("# Notes\n- Prefers Layer Masks\n", path=mem_path)
            self.assertTrue(append_memory_note("Uses Shift+Q Quick Mask", path=mem_path))
            # Duplicate (case-insensitive) should be skipped
            self.assertFalse(append_memory_note("uses shift+q quick mask", path=mem_path))

            final_text = load_memory(path=mem_path)
            self.assertEqual(final_text.lower().count("shift+q quick mask"), 1)


class TestCompanionHeuristics(unittest.TestCase):
    def test_rules_and_cooldowns(self):
        now = [1000.0]
        eng = HeuristicEngine(clock_fn=lambda: now[0])

        state = {
            "app": "gimp",
            "image_name": "wallpaper.xcf",
            "dirty": True,
            "unsaved_minutes": 20,
            "selected_layers": ["Shadow"],
            "layers": [
                {"name": "Shadow", "mode": "normal", "opacity": 100.0, "visible": False}
            ],
        }
        alerts = eng.evaluate_state(state)
        rules = {a["rule"] for a in alerts}
        self.assertIn("hidden_active_layer", rules)
        self.assertIn("shadow_normal_mode", rules)
        self.assertIn("unsaved_dirty", rules)

        # Immediately re-evaluating should be suppressed by cooldowns
        now[0] += 10.0
        self.assertEqual(eng.evaluate_state(state), [])

        # Undo burst rule
        undo_state = {"app": "krita", "event_type": "undo_burst", "undo_count": 6}
        undo_alerts = eng.evaluate_state(undo_state)
        self.assertEqual(len(undo_alerts), 1)
        self.assertEqual(undo_alerts[0]["rule"], "undo_burst")

        # After 95s, hidden_active_layer cooldown (90s) expires while others remain gated
        now[0] += 95.0
        later_rules = {a["rule"] for a in eng.evaluate_state(state)}
        self.assertEqual(later_rules, {"hidden_active_layer"})


class TestCompanionBrainRouting(unittest.TestCase):
    def test_general_routes_to_gemma_and_escalate_or_vision_to_helium(self):
        cfg = {
            "companion_general_model": "gemma-4-31b-it",
            "companion_escalate_model": "gemini-4-helium",
            "api_keys": {"gemini": "fake-key"},
        }
        app_state = {
            "app": "gimp",
            "image_name": "test.xcf",
            "width": 1920,
            "height": 1200,
            "color_mode": "rgb",
            "dirty": True,
            "selected_layers": ["Cutout"],
            "layers": [{"name": "Cutout", "mode": "normal", "opacity": 100.0, "visible": True, "has_mask": True}],
        }
        self.assertIn("Cutout", format_app_state(app_state))

        seen_models = []

        def fake_chat(**kwargs):
            seen_models.append(kwargs["model"])
            return {
                "text": '{"mood":"happy","text":"Try Colors -> Curves on your cutout.","memory_note":"Uses 1920x1200 wallpapers"}',
                "thinking": "Thinking...",
                "latency_ms": 40,
            }

        def fake_mm(**kwargs):
            seen_models.append(kwargs["model"])
            return {
                "text": '{"mood":"thinking","text":"Your shadow edge looks slightly sharp—feather the mask by 1px.","memory_note":""}',
                "thinking": "",
                "latency_ms": 110,
            }

        # General chat -> gemma-4-31b-it
        r1 = ask_companion(
            "how do I match cutout contrast?",
            "gimp",
            cfg,
            app_state=app_state,
            memory_text="# Mem\n",
            chat_fn=fake_chat,
            multimodal_fn=fake_mm,
        )
        self.assertEqual(seen_models[-1], "gemma-4-31b-it")
        self.assertEqual(r1["mood"], "happy")
        self.assertFalse(r1["meta"]["used_vision"])

        # Escalate -> gemini-4-helium
        r2 = ask_companion(
            "why is my blend off?",
            "gimp",
            cfg,
            app_state=app_state,
            escalate=True,
            memory_text="# Mem\n",
            chat_fn=fake_chat,
            multimodal_fn=fake_mm,
        )
        self.assertEqual(seen_models[-1], "gemini-4-helium")
        self.assertTrue(r2["meta"]["escalated"])

        # Snapshot -> gemini-4-helium multimodal
        r3 = ask_companion(
            "check my canvas",
            "gimp",
            cfg,
            app_state=app_state,
            snapshot_b64="ZmFrZQ==",
            memory_text="# Mem\n",
            chat_fn=fake_chat,
            multimodal_fn=fake_mm,
        )
        self.assertEqual(seen_models[-1], "gemini-4-helium")
        self.assertTrue(r3["meta"]["used_vision"])
        self.assertEqual(r3["mood"], "thinking")

    def test_modes_truncated_salvage_and_force_general_vision(self):
        self.assertEqual(set(COMPANION_MODES.keys()), {"auto", "buddy", "critic", "guide", "roast"})
        self.assertEqual(get_mode("critic")["mode_id"], "critic")
        self.assertEqual(get_mode("kudos")["mode_id"], "roast")
        self.assertEqual(get_mode("unknown")["mode_id"], "auto")

        self.assertEqual(classify_auto_mode("how do I use curves?"), "guide")
        self.assertEqual(classify_auto_mode("what do you think?", has_snapshot=True), "critic")
        self.assertEqual(classify_auto_mode("hey wilber"), "buddy")

        truncated = '{"mood":"happy","text":"That cosmic swirl looks electric—those green and blue strands really pop,'
        mood, txt = _salvage_partial_json_text(truncated)
        self.assertEqual(mood, "happy")
        self.assertTrue(txt.startswith("That cosmic swirl"))
        self.assertNotIn("{", txt)

        cfg = {
            "companion_general_model": "gemma-4-31b-it",
            "companion_escalate_model": "gemini-4-helium",
            "api_keys": {"gemini": "fake-key"},
        }
        seen = {}

        def fake_mm(**kwargs):
            seen["model"] = kwargs["model"]
            seen["max_tokens"] = kwargs["max_tokens"]
            seen["sys"] = kwargs["system_prompt"]
            seen["user"] = kwargs["user_prompt"]
            return {"text": truncated, "thinking": "", "latency_ms": 90}

        res = ask_companion(
            "check canvas",
            "gimp",
            cfg,
            snapshot_b64="ZmFrZQ==",
            mode_id="critic",
            action_history=["16:10 — Added layer 'Shadow'"],
            force_general_model=True,
            memory_text="# Mem\n",
            multimodal_fn=fake_mm,
        )
        self.assertEqual(seen["model"], "gemma-4-31b-it")
        self.assertGreaterEqual(seen["max_tokens"], 4096)
        self.assertIn("Honest Critic", seen["sys"])
        self.assertIn("Added layer 'Shadow'", seen["user"])
        self.assertEqual(res["meta"]["rag_count"], 0)
        self.assertEqual(res["mood"], "happy")
        self.assertFalse(res["meta"]["escalated"])

        # Roast mode with allow_walkout=True parses terminate_session
        def fake_roast(**_kwargs):
            return {
                "text": '{"mood":"alert","text":"My eyes hurt.","memory_note":"","terminate_session":true}',
                "thinking": "",
                "latency_ms": 40,
            }

        roast_res = ask_companion(
            "rate this",
            "gimp",
            cfg,
            mode_id="roast",
            allow_walkout=True,
            memory_text="# Mem\n",
            chat_fn=fake_roast,
        )
        self.assertTrue(roast_res["terminate_session"])
        self.assertEqual(roast_res["meta"]["effective_mode"], "roast")


class TestCompanionActionHistoryAndWatcher(unittest.TestCase):
    def test_action_history_state_diffs(self):
        hist = ActionHistory(max_entries=20)
        s1 = {
            "app": "gimp",
            "image_name": "art.xcf",
            "width": 800,
            "height": 600,
            "selection": {"has_selection": False},
            "layers": [
                {"name": "BG", "mode": "normal", "opacity": 100.0, "visible": True, "has_mask": False, "filters": []}
            ],
        }
        s2 = {
            "app": "gimp",
            "image_name": "art.xcf",
            "width": 800,
            "height": 600,
            "selection": {"has_selection": True},
            "layers": [
                {"name": "Shadow", "mode": "multiply", "opacity": 40.0, "visible": True, "has_mask": False, "filters": []},
                {"name": "BG", "mode": "normal", "opacity": 100.0, "visible": False, "has_mask": True, "filters": ["gegl:gaussian-blur"]},
            ],
        }
        r1 = hist.record_state_diff(None, s1, timestamp="16:00")
        self.assertEqual(len(r1), 1)
        r2 = hist.record_state_diff(s1, s2, timestamp="16:01")
        joined = "\n".join(r2)
        self.assertIn("Added layer 'Shadow'", joined)
        self.assertIn("Layer 'BG' hidden", joined)
        self.assertIn("Added mask to 'BG'", joined)
        self.assertIn("gegl:gaussian-blur", joined)
        self.assertIn("Selection created", joined)

    def test_visual_change_watcher_threshold_and_cooldown(self):
        now = [100.0]
        watcher = VisualChangeWatcher(threshold_pct=6.0, min_cooldown_s=45.0, clock_fn=lambda: now[0])

        img_dark = Image.new("RGB", (64, 64), (20, 20, 20))
        img_same = Image.new("RGB", (64, 64), (20, 20, 20))
        img_bright = Image.new("RGB", (64, 64), (220, 220, 220))

        self.assertEqual(compute_image_change_pct(img_dark, img_same), 0.0)
        self.assertGreater(compute_image_change_pct(img_dark, img_bright), 50.0)

        # Baseline establishes thumb -> False
        trig0, _ = watcher.check_frame(img_dark)
        self.assertFalse(trig0)

        # Identical -> False
        trig1, pct1 = watcher.check_frame(img_same)
        self.assertFalse(trig1)
        self.assertEqual(pct1, 0.0)

        # Significant change -> True
        now[0] += 10.0
        trig2, pct2 = watcher.check_frame(img_bright)
        self.assertTrue(trig2)
        self.assertGreater(pct2, 50.0)

        # Immediate change within 45s cooldown -> False
        now[0] += 15.0
        trig3, _ = watcher.check_frame(img_dark)
        self.assertFalse(trig3)

        # After cooldown expires -> True
        now[0] += 40.0
        trig4, _ = watcher.check_frame(img_dark)
        self.assertTrue(trig4)

    def test_analyze_image_heuristics(self):
        neon = Image.new("RGB", (64, 64), (255, 0, 204))
        neon_alerts = analyze_image_heuristics(neon)
        self.assertTrue(any(a["rule"] == "retina_burn" and a["severity"] == "extreme" for a in neon_alerts))

        flat = Image.new("RGB", (64, 64), (120, 120, 120))
        flat_alerts = analyze_image_heuristics(flat)
        self.assertTrue(any(a["rule"] == "flat_values" for a in flat_alerts))

        # Balanced soft grayscale-to-slate gradient -> no alerts
        grad = np.zeros((64, 64, 3), dtype=np.uint8)
        for x in range(64):
            val = 30 + x * 3
            grad[:, x] = (val, int(val * 0.9), int(val * 0.8))
        bal_alerts = analyze_image_heuristics(Image.fromarray(grad, mode="RGB"))
        self.assertEqual(bal_alerts, [])


class TestCompanionAudioAndHistory(unittest.TestCase):
    def test_wav_synthesis_all_styles(self):
        with tempfile.TemporaryDirectory() as tmp:
            for style in (
                "gimp",
                "krita",
                "inkscape",
                "audacity",
                "cachyos",
                "kde_kori",
                "kde_konqi",
                "kde_katie",
                "firefox",
                "antigravity_tan",
                "antigravity",
                "antigravity_helium",
                "antigravity_helium_solo",
                "antigravity_hydrogen",
                "antigravity_carbon",
                "antigravity_neon_agent",
                "antigravity_hydrogen_solo",
                "antigravity_opus",
                "antigravity_sonnet_solo",
                "antigravity_sonnet",
                "antigravity_nanobanana",
                "crash",
            ):
                out_wav = Path(tmp) / f"{style}.wav"
                generate_blip_wav(style, variant=0, out_path=out_wav)
                self.assertTrue(out_wav.exists())
                raw = out_wav.read_bytes()
                self.assertEqual(raw[:4], b"RIFF")
                self.assertGreater(len(raw), 100)

    def test_cross_chat_history_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            hdir = Path(tmp) / "history"
            append_chat_turn("gimp", "You", "Hello Wilber", history_dir=hdir)
            append_chat_turn("gimp", "Wilber", "Hey.", history_dir=hdir)
            append_chat_turn("krita", "You", "Hello Kiki", history_dir=hdir)

            g_turns = load_recent_chat("gimp", limit=10, history_dir=hdir)
            self.assertEqual(len(g_turns), 2)
            self.assertEqual(g_turns[1]["text"], "Hey.")

            k_turns = load_recent_chat("krita", limit=10, history_dir=hdir)
            self.assertEqual(len(k_turns), 1)

            self.assertTrue(clear_chat_history("gimp", history_dir=hdir))
            self.assertEqual(load_recent_chat("gimp", limit=10, history_dir=hdir), [])


class TestCompanionIPCServer(unittest.TestCase):
    def test_health_and_state_post(self):
        received = []
        srv = CompanionIPCServer(host="127.0.0.1", port=0, on_state=received.append)
        port = srv.start()
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"http://127.0.0.1:{port}/health", timeout=3) as resp:
                health = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(health["ok"])

            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/state",
                data=json.dumps({"app": "gimp", "image_name": "demo.xcf"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(req, timeout=3) as resp2:
                ack = json.loads(resp2.read().decode("utf-8"))
            self.assertTrue(ack["ok"])
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0]["image_name"], "demo.xcf")
        finally:
            srv.stop()

    def test_memory_write_suppression_cap_and_app_process_gate(self):
        cfg = {
            "companion_general_model": "gemma-4-31b-it",
            "companion_escalate_model": "gemini-4-helium",
            "api_keys": {"gemini": "fake-key"},
        }

        def fake_chat(**_kwargs):
            return {
                "text": '{"mood":"idle","text":"Looks crisp.","memory_note":"Should be ignored"}',
                "thinking": "",
                "latency_ms": 20,
            }

        res = ask_companion(
            "check frame",
            "gimp",
            cfg,
            memory_text="# Mem\n",
            allow_memory_write=False,
            chat_fn=fake_chat,
        )
        self.assertEqual(res["text"], "Looks crisp.")
        self.assertEqual(res["memory_note"], "")

        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            for i in range(6):
                append_room_memory_note("gimp", f"Durable note {i}", rooms_dir=rooms_dir, max_notes=4)
            text = load_room_memory("gimp", rooms_dir=rooms_dir)
            self.assertIn("# GIMP 3.2", text)
            self.assertNotIn("Durable note 0", text)
            self.assertNotIn("Durable note 1", text)
            for idx in range(2, 6):
                self.assertIn(f"Durable note {idx}", text)

        class _Proc:
            def __init__(self, rc):
                self.returncode = rc

        self.assertTrue(is_target_app_running("cachyos", runner=lambda *_a, **_k: _Proc(1)))
        self.assertTrue(is_target_app_running("antigravity", runner=lambda *_a, **_k: _Proc(1)))
        self.assertTrue(is_target_app_running("gimp", runner=lambda *_a, **_k: _Proc(0)))
        self.assertFalse(is_target_app_running("gimp", runner=lambda *_a, **_k: _Proc(1)))

    def test_fairy_hover_physics_and_antigravity_tan_rag(self):
        from ai_lab.pngtuber import PngTuberStateMachine

        sm_static = PngTuberStateMachine(float_amplitude=0.0)
        sm_static.tick(0.25)
        self.assertEqual(sm_static.hover_offset_y(), 0.0)

        sm_fairy = PngTuberStateMachine(float_amplitude=7.5, float_speed=2.4)
        sm_fairy.tick(0.25)
        sm_fairy.tick(0.25)
        self.assertNotEqual(sm_fairy.hover_offset_y(), 0.0)
        self.assertLessEqual(abs(sm_fairy.hover_offset_y()), 7.51)

        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "plugins"
            (pdir / "gemini-api").mkdir(parents=True)
            (pdir / "universal-modder").mkdir(parents=True)
            snippets = retrieve_scoped_context(
                "antigravity_tan",
                "which plugins and slash commands are available?",
                top_k=5,
                antigravity_plugins_dir=pdir,
                rooms_dir=Path(tmp) / "rooms",
            )
            joined = "\n".join(snippets)
            self.assertIn("Installed Antigravity Plugins (2)", joined)
            self.assertIn("gemini-api", joined)
            self.assertIn("universal-modder", joined)
            self.assertIn("/plan", joined)


class TestMascotRoamer(unittest.TestCase):
    def test_disabled_paused_and_default_decor(self):
        self.assertIs(default_decor_for("antigravity_tan")["roam_enabled"], False)
        self.assertIs(default_decor_for("gimp")["roam_enabled"], False)

        roamer = MascotRoamer(enabled=False, rng=random.Random(1))
        self.assertIsNone(roamer.tick(0.2, (0, 0, 1280, 720), (200, 220)))

        roamer.set_enabled(True)
        roamer.wait_timer = 0.0
        self.assertIsNone(roamer.tick(0.2, (0, 0, 1280, 720), (200, 220), paused=True))

    def test_grounded_and_fairy_bounds_and_drag_pause(self):
        bounds = (100, 40, 1000, 700)
        win_size = (200, 220)
        margin = 24
        min_x = bounds[0] + margin
        max_x = bounds[0] + bounds[2] - win_size[0] - margin
        min_y = bounds[1] + margin
        max_y = bounds[1] + bounds[3] - win_size[1] - margin

        # Grounded mascot keeps Y movement within +/-35 px band per leg
        grounded = MascotRoamer(enabled=True, fairy_mode=False, margin=margin, rng=random.Random(7))
        grounded.sync_position(400, 450, pause_s=0.0)
        grounded.wait_timer = 0.0
        moved = []
        for _ in range(80):
            pos = grounded.tick(0.1, bounds, win_size)
            if pos is not None:
                moved.append(pos)
                self.assertGreaterEqual(pos[0], min_x)
                self.assertLessEqual(pos[0], max_x)
                self.assertGreaterEqual(pos[1], min_y)
                self.assertLessEqual(pos[1], max_y)
        self.assertGreater(len(moved), 5)

        # Fairy mascot roams more freely vertically while still staying inside safe workarea
        fairy = MascotRoamer(enabled=True, fairy_mode=True, margin=margin, rng=random.Random(99))
        fairy.sync_position(500, 350, pause_s=5.0)
        self.assertIsNone(fairy.target)
        # Stays paused until 5s elapses
        for _ in range(20):
            self.assertIsNone(fairy.tick(0.2, bounds, win_size))
        fairy_moves = []
        for _ in range(120):
            pos = fairy.tick(0.15, bounds, win_size)
            if pos is not None:
                fairy_moves.append(pos)
                self.assertGreaterEqual(pos[0], min_x)
                self.assertLessEqual(pos[0], max_x)
                self.assertGreaterEqual(pos[1], min_y)
                self.assertLessEqual(pos[1], max_y)
        self.assertGreater(len(fairy_moves), 5)


class TestSpriteStyles(unittest.TestCase):
    def test_png_only_style_subfolder_inherits_parent_manifest(self):
        from PIL import Image
        from ai_lab.pngtuber import load_character_pack

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "char"
            sub = root / "old"
            sub.mkdir(parents=True)
            (root / "character.json").write_text(
                json.dumps(
                    {
                        "name": "Test Mascot",
                        "display_size": [180, 180],
                        "float_amplitude": 4.0,
                        "states": {"idle": "idle.png"},
                    }
                ),
                encoding="utf-8",
            )
            for s in ("idle", "blink", "talk", "happy"):
                Image.new("RGBA", (16, 16), (10, 20, 30, 255)).save(sub / f"{s}.png")

            pack = load_character_pack(sub, auto_create_starter=False)
            self.assertEqual(pack["name"], "Test Mascot")
            self.assertEqual(pack["display_size"], (180, 180))
            self.assertEqual(pack["states"]["happy"].parent, sub.resolve())
            # Missing state falls back to idle
            self.assertEqual(pack["states"]["sleepy"], pack["states"]["idle"])
            self.assertIn("happy", pack["pose_shifted_moods"])

    def test_list_and_resolve_character_styles_and_room_persistence(self):
        from companion.profiles import list_character_styles, resolve_character_style_dir
        from companion.rooms import load_room_decor, save_room_decor
        from ai_lab.pngtuber import load_character_pack

        kami_styles = list_character_styles("pepako_puppet")
        self.assertIn("", [s["id"] for s in kami_styles])
        kami_default = resolve_character_style_dir("pepako_puppet", "does_not_exist")
        self.assertEqual(kami_default.name, "pepako_puppet")

        if get_profile("gimp").get("character_dir") is not None:
            gimp_styles = list_character_styles("gimp")
            gimp_ids = [s["id"] for s in gimp_styles]
            self.assertIn("", gimp_ids)
            self.assertIn("wilber_pngtuber", gimp_ids)

        if get_profile("kde_katie").get("character_dir") is not None:
            katie_styles = list_character_styles("kde_katie")
            katie_ids = [s["id"] for s in katie_styles]
            self.assertIn("", katie_ids)
            self.assertIn("old", katie_ids)
            old_dir = resolve_character_style_dir("kde_katie", "old")
            self.assertEqual(old_dir.name, "old")
            pack = load_character_pack(old_dir, auto_create_starter=False)
            self.assertTrue(pack["states"]["idle"].is_file())

            # Unknown style falls back to primary default pack
            default_dir = resolve_character_style_dir("kde_katie", "does_not_exist")
            self.assertEqual(default_dir.name, "katie_custom")

        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            save_room_decor("kde_katie", {"sprite_style": "old"}, rooms_dir=rdir)
            decor = load_room_decor("kde_katie", rooms_dir=rdir)
            self.assertEqual(decor["sprite_style"], "old")

    def test_carbon_orchestrator_profile_resolves(self):
        prof = get_profile("antigravity_carbon")
        self.assertTrue(prof.get("mascot_name"))
        if prof.get("character_dir") is not None:
            cdir = Path(prof["character_dir"])
            self.assertEqual(cdir.name, "carbon_orchestrator")
            self.assertTrue((cdir / "character.json").is_file())

    def test_gimp_depot_metadata_rag_scoping(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gimp_user_dir = root / "gimp"
            plugin_dir = gimp_user_dir / "plug-ins" / "pl_stroke_arrows"
            plugin_dir.mkdir(parents=True)
            manifest_path = root / "installed_plugins.json"
            meta_cache_path = root / "metadata_cache.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "plugins": {
                            "pl_stroke_arrows": {
                                "name": "pl_stroke_arrows",
                                "origin": "GitHub",
                                "menu_paths": ["Filters/Render/Stroke Arrows"],
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            meta_cache_path.write_text(
                json.dumps(
                    {
                        "addons": {
                            "pl_stroke_arrows": {
                                "ai_description": "Draw crisp diagram arrowheads and callout arrows along paths.",
                                "tags": ["arrows", "diagram"],
                                "use_cases": ["add red callout arrow"],
                                "menu_paths": ["Filters/Render/Stroke Arrows"],
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            gimp_snippets = "\n".join(
                retrieve_scoped_context(
                    "gimp",
                    "how do I draw diagram arrowheads?",
                    top_k=5,
                    gimp_user_dir=gimp_user_dir,
                    manifest_path=manifest_path,
                    metadata_cache_path=meta_cache_path,
                )
            )
            self.assertIn("Installed Plug-in", gimp_snippets)
            self.assertIn("pl_stroke_arrows", gimp_snippets)

            krita_snippets = "\n".join(
                retrieve_scoped_context(
                    "krita",
                    "how do I draw diagram arrowheads?",
                    top_k=5,
                    gimp_user_dir=gimp_user_dir,
                    manifest_path=manifest_path,
                    metadata_cache_path=meta_cache_path,
                )
            )
            self.assertNotIn("pl_stroke_arrows", krita_snippets)


class TestAppAutoLinker(unittest.TestCase):
    def test_scan_running_processes_and_false_positive_guard(self):
        from companion.watcher import (
            build_process_patterns,
            detect_running_companion_apps,
            scan_running_processes,
        )

        with tempfile.TemporaryDirectory() as tmp:
            proc_root = Path(tmp)
            # Real GIMP process
            p1 = proc_root / "101"
            p1.mkdir()
            (p1 / "comm").write_text("gimp-3.2\n", encoding="utf-8")
            (p1 / "cmdline").write_bytes(b"/usr/bin/gimp-3.2\x00--new-instance\x00")

            # Unrelated python process living in ai_gimp_addons path (must NOT match gimp!)
            p2 = proc_root / "102"
            p2.mkdir()
            (p2 / "comm").write_text("python3\n", encoding="utf-8")
            (p2 / "cmdline").write_bytes(b"python3\x00/home/u/ai_gimp_addons/tests/run.py\x00")

            # Companion process itself (must be skipped)
            p3 = proc_root / "103"
            p3.mkdir()
            (p3 / "comm").write_text("python3\n", encoding="utf-8")
            (p3 / "cmdline").write_bytes(b"python3\x00/home/u/ai_desktop_companion/companion/app.py\x00")

            # Antigravity + forged pack process
            p4 = proc_root / "104"
            p4.mkdir()
            (p4 / "comm").write_text("antigravity-app\n", encoding="utf-8")
            (p4 / "cmdline").write_bytes(b"/opt/antigravity/antigravity-app\x00")

            p5 = proc_root / "105"
            p5.mkdir()
            (p5 / "comm").write_text("blender\n", encoding="utf-8")
            (p5 / "cmdline").write_bytes(b"/usr/bin/blender\x00")

            entries = scan_running_processes(proc_root=proc_root, exclude_pids={999})
            pids = {e[0] for e in entries}
            self.assertEqual(pids, {101, 102, 104, 105})

            pats = build_process_patterns({"blender": {"category": "creative", "process_patterns": ["blender"]}})
            running = detect_running_companion_apps(
                available_app_ids=["gimp", "krita", "antigravity_tan", "blender"],
                patterns=pats,
                proc_entries=entries,
            )
            self.assertEqual(running, {"gimp": [101], "antigravity_tan": [104], "blender": [105]})

    def test_auto_linker_state_machine_and_ipc_endpoint(self):
        import urllib.request
        from companion.server import CompanionIPCServer
        from companion.watcher import AppAutoLinker

        linker = AppAutoLinker()
        # First poll with no running apps
        r0 = linker.poll(available_app_ids=["gimp", "krita", "firefox"], current_app_id="gimp", proc_entries=[])
        self.assertEqual(r0["event"], "none_running")
        self.assertIsNone(r0["switch_to"])

        # Launch Krita -> switches automatically
        r1 = linker.poll(
            available_app_ids=["gimp", "krita", "firefox"],
            current_app_id="gimp",
            proc_entries=[(201, "krita", "/usr/bin/krita")],
        )
        self.assertEqual(r1["event"], "auto_linked_launch")
        self.assertEqual(r1["switch_to"], "krita")
        self.assertEqual(r1["linked_app"], "krita")

        # User manually switches to firefox while krita stays open -> stays steady (no fight)
        linker.note_manual_switch("firefox")
        r2 = linker.poll(
            available_app_ids=["gimp", "krita", "firefox"],
            current_app_id="firefox",
            proc_entries=[(201, "krita", "/usr/bin/krita"), (202, "firefox", "/usr/bin/firefox")],
        )
        # Newly launched firefox triggers link to firefox cleanly
        self.assertEqual(r2["event"], "auto_linked_launch")
        self.assertEqual(r2["linked_app"], "firefox")

        # Closing firefox reports app_closed without thrashing
        r3 = linker.poll(
            available_app_ids=["gimp", "krita", "firefox"],
            current_app_id="firefox",
            proc_entries=[(201, "krita", "/usr/bin/krita")],
        )
        self.assertEqual(r3["event"], "app_closed")
        self.assertIsNone(r3["linked_app"])

        # Startup priority picks gimp over firefox when current is neither
        linker2 = AppAutoLinker()
        rs = linker2.poll(
            available_app_ids=["gimp", "krita", "firefox"],
            current_app_id="krita",
            proc_entries=[(301, "firefox", "/usr/bin/firefox"), (302, "gimp-3.2", "/usr/bin/gimp-3.2")],
        )
        self.assertEqual(rs["event"], "auto_linked_startup")
        self.assertEqual(rs["switch_to"], "gimp")

        # Force link picks highest-priority running app if current not running
        rf = linker.poll(
            available_app_ids=["gimp", "krita", "firefox"],
            current_app_id="gimp",
            proc_entries=[(201, "krita", "/usr/bin/krita")],
            force_link=True,
        )
        self.assertEqual(rf["switch_to"], "krita")

        # Verify GET /linked-app IPC endpoint
        srv = CompanionIPCServer(
            port=0,
            get_link_status=lambda: {"linked_app": "krita", "running": ["krita"], "auto_link": True},
        )
        port = srv.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/linked-app", timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(data["ok"])
            self.assertEqual(data["linked_app"], "krita")
            self.assertEqual(data["running"], ["krita"])
        finally:
            srv.stop()

    def test_bridge_override_controller_firefox_private_and_override_ipc(self):
        import urllib.request
        from companion.server import CompanionIPCServer
        from companion.watcher import BridgeOverrideController, detect_firefox_private_window

        # Firefox private window detection via cmdline & window title
        self.assertFalse(
            detect_firefox_private_window(
                proc_entries=[(10, "firefox", "/usr/lib/firefox/firefox\x00https://example.com")],
                window_titles=["Mozilla Firefox"],
            )
        )
        self.assertTrue(
            detect_firefox_private_window(
                proc_entries=[(10, "firefox", "/usr/lib/firefox/firefox\x00--private-window")],
                window_titles=[],
            )
        )
        self.assertTrue(
            detect_firefox_private_window(
                proc_entries=[],
                window_titles=["New Tab — Mozilla Firefox Private Browsing"],
            )
        )

        # BridgeOverrideController apply & restore baseline cleanly
        ctrl = BridgeOverrideController()
        cur = {"sprite_style": "default", "motion_style": "smooth", "sprite_fx": "none", "mode_id": "auto", "mood": "idle"}

        d_on = ctrl.resolve_payload_overrides("firefox", {"incognito": True}, available_styles=["default", "incognito"])
        r_on = ctrl.apply("firefox", d_on, cur)
        self.assertTrue(r_on["changed"])
        self.assertEqual(r_on["apply"], {"sprite_style": "incognito"})
        cur["sprite_style"] = "incognito"

        d_off = ctrl.resolve_payload_overrides("firefox", {"incognito": False}, available_styles=["default", "incognito"])
        r_off = ctrl.apply("firefox", d_off, cur)
        self.assertTrue(r_off["restored"])
        self.assertEqual(r_off["apply"], {"sprite_style": "default"})
        cur["sprite_style"] = "default"

        # CachyOS goblin_mode shorthand + explicit bridge_overrides + clear_overrides
        d_gob = ctrl.resolve_payload_overrides("cachyos", {"goblin_mode": True}, available_styles=["default", "goblin"])
        self.assertEqual(d_gob, {"sprite_style": "goblin"})
        d_exp = ctrl.resolve_payload_overrides(
            "gimp",
            {"bridge_overrides": {"motion_style": "wasu_puppet", "sprite_fx": "hologram"}},
        )
        self.assertEqual(d_exp, {"motion_style": "wasu_puppet", "sprite_fx": "hologram"})
        r_exp = ctrl.apply("gimp", d_exp, cur)
        self.assertEqual(r_exp["apply"], {"motion_style": "wasu_puppet", "sprite_fx": "hologram"})
        d_clr = ctrl.resolve_payload_overrides("gimp", {"clear_overrides": True})
        r_clr = ctrl.apply("gimp", d_clr, {**cur, "motion_style": "wasu_puppet", "sprite_fx": "hologram"})
        self.assertTrue(r_clr["restored"])
        self.assertEqual(r_clr["apply"], {"motion_style": "smooth", "sprite_fx": "none"})

        # POST /override endpoint forwards cleanly to on_event with event='bridge_override'
        received = []
        srv = CompanionIPCServer(port=0, on_event=lambda p: received.append(p))
        port = srv.start()
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/override",
                data=json.dumps({"app": "firefox", "incognito": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(body["ok"])
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0]["event"], "bridge_override")
            self.assertTrue(received[0]["incognito"])
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main()
