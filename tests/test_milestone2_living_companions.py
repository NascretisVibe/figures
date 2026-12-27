"""Milestone 2 tests: emergent personas, Carry-On Soul, tone lean, proactive/narrator/Hold, Corridor, voice pipeline, theming."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED = REPO_ROOT / "shared"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

from companion.agent_tools import execute_agent_tool, get_gemini_tool_declarations  # noqa: E402
from companion.brain import ask_companion  # noqa: E402
from companion.corridor import call_companion_friend, run_corridor_round  # noqa: E402
from companion.orchestrator import validate_kami_actions  # noqa: E402
from companion.proactive import ProactiveController, build_narrator_digest_prompt, run_screen_narrator  # noqa: E402
from companion.profiles import classify_auto_mode  # noqa: E402
from companion.rooms import (  # noqa: E402
    append_emergent_persona_note,
    export_companion_soul,
    import_companion_soul,
    load_emergent_persona,
    reset_emergent_persona,
    save_room_memory,
)
from companion.theming import THEME_PRESETS, build_gtk_theme_css, list_themes, resolve_theme  # noqa: E402
from companion.voice_pipeline import (  # noqa: E402
    list_voice_pipeline_layers,
    register_fx_layer,
    register_synth_layer,
    run_voice_pipeline,
    text_to_ipa,
    text_to_phoneme_tokens,
)


class TestEmergentPersonaAndSoul(unittest.TestCase):
    def test_emergent_persona_dedupe_cap_reset_and_soul_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rooms = root / "rooms"
            for i in range(6):
                self.assertTrue(append_emergent_persona_note("krita", f"Quirk #{i}", max_notes=4, rooms_dir=rooms))
            # Duplicate ignored case-insensitively
            self.assertFalse(append_emergent_persona_note("krita", "quirk #5", max_notes=4, rooms_dir=rooms))
            txt = load_emergent_persona("krita", rooms_dir=rooms)
            self.assertNotIn("Quirk #0", txt)
            self.assertIn("Quirk #5", txt)

            # Soul export excludes binary sprite assets
            save_room_memory("krita", "Prefers hard round brush.", rooms_dir=rooms)
            assets_dir = rooms / "krita" / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            (assets_dir / "idle.png").write_bytes(b"\x89PNG\r\n\x1a\n")

            soul_zip = root / "krita.soul.zip"
            exp = export_companion_soul("krita", soul_zip, rooms_dir=rooms)
            self.assertTrue(soul_zip.is_file())
            self.assertIn("emergent_persona.md", exp["files"])
            with zipfile.ZipFile(soul_zip, "r") as zf:
                self.assertFalse(any(n.endswith(".png") for n in zf.namelist()))

            # Import into another room
            imp = import_companion_soul(soul_zip, rooms_dir=rooms, target_app_id="krita_copy")
            self.assertEqual(imp["app_id"], "krita_copy")
            self.assertIn("Quirk #5", load_emergent_persona("krita_copy", rooms_dir=rooms))

            # Reject soul zip containing sprites or traversal
            bad_zip = root / "bad.soul.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("assets/evil.png", b"png")
            with self.assertRaises(ValueError):
                import_companion_soul(bad_zip, rooms_dir=rooms)

            reset_emergent_persona("krita", rooms_dir=rooms)
            self.assertNotIn("Quirk #5", load_emergent_persona("krita", rooms_dir=rooms))

    def test_auto_tone_lean_and_brain_persona_note_silence(self):
        self.assertEqual(classify_auto_mode("cool tab?", has_snapshot=True, tone_lean="balanced"), "critic")
        self.assertEqual(classify_auto_mode("cool tab?", has_snapshot=True, tone_lean="lean_casual"), "buddy")
        self.assertEqual(classify_auto_mode("why is this broken", has_snapshot=False, tone_lean="lean_guide"), "guide")
        self.assertEqual(classify_auto_mode("how do I export?", has_snapshot=False, tone_lean="lean_casual"), "guide")

        with tempfile.TemporaryDirectory() as tmp:
            rooms = Path(tmp) / "rooms"
            cfg = {
                "companion_provider": "gemini",
                "companion_general_model": "gemma-4-31b-it",
                "api_keys": {"gemini": "fake"},
            }
            seen = {}

            def _fake_chat(**kw):
                seen["user_prompt"] = kw["user_prompt"]
                return {
                    "text": json.dumps(
                        {
                            "mood": "happy",
                            "text": "[SILENT]",
                            "memory_note": "",
                            "persona_note": "Loves midnight tabs",
                            "silent": True,
                        }
                    ),
                    "latency_ms": 9,
                }

            append_emergent_persona_note("firefox", "Already chill at 3am", rooms_dir=rooms)
            res = ask_companion(
                user_message="just vibing",
                app_id="firefox",
                config=cfg,
                rooms_dir=rooms,
                use_orchestrator=False,
                allow_agent_tools=False,
                allow_silent=True,
                chat_fn=_fake_chat,
            )
            self.assertIn("Already chill at 3am", seen["user_prompt"])
            self.assertTrue(res["silent"])
            self.assertEqual(res["text"], "")
            self.assertEqual(res["persona_note"], "Loves midnight tabs")


class TestProactiveAndCorridor(unittest.TestCase):
    def test_proactive_controller_gates_and_narrator(self):
        pc = ProactiveController(typing_grace_s=10.0)
        self.assertEqual(pc.should_trigger(100.0, 200.0, False)[1], "disabled")
        pc.set_hold(True)
        self.assertEqual(pc.should_trigger(100.0, 200.0, True)[1], "hold")
        pc.set_hold(False)
        pc.note_user_typing(95.0)
        self.assertEqual(pc.should_trigger(100.0, 200.0, True)[1], "typing")
        self.assertEqual(pc.should_trigger(120.0, 200.0, True, fullscreen_active=True)[1], "fullscreen")
        self.assertEqual(pc.should_trigger(120.0, 50.0, True, cooldown_s=180.0)[1], "cooldown")
        self.assertEqual(pc.should_trigger(120.0, 200.0, True, cooldown_s=180.0), (True, "ready"))

        prompt = build_narrator_digest_prompt("gimp", ["Added layer mask"], {"summary": "test.xcf"})
        self.assertIn("Added layer mask", prompt)
        nr = run_screen_narrator(
            "gimp",
            {"companion_provider": "gemini", "companion_general_model": "gemma-4-31b-it"},
            ["Saved"],
            chat_fn=lambda **_kw: {
                "text": json.dumps({"speak": True, "digest": "Saved file", "opener": "Nice save!", "mood": "happy"})
            },
        )
        self.assertTrue(nr["speak"])
        self.assertEqual(nr["opener"], "Nice save!")

    def test_corridor_and_call_companion_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms = Path(tmp) / "rooms"
            cfg = {"companion_provider": "gemini", "companion_general_model": "gemma-4-31b-it", "api_keys": {"gemini": "fake"}}
            self.assertFalse(call_companion_friend("gimp", "gimp", "hi?", cfg, rooms_dir=rooms)["ok"])
            self.assertFalse(call_companion_friend("gimp", "krita", "hi?", cfg, rooms_dir=rooms, depth=1, max_depth=1)["ok"])

            gr = call_companion_friend(
                "gimp",
                "krita",
                "check values?",
                cfg,
                rooms_dir=rooms,
                chat_fn=lambda **_kw: {"text": json.dumps({"mood": "thinking", "text": "Flip with M!", "silent": False})},
            )
            self.assertTrue(gr["ok"])
            self.assertEqual(gr["mascot_name"], "Kiki")
            self.assertEqual(gr["text"], "Flip with M!")

            rnd = run_corridor_round(
                "working on a sprite",
                ["gimp", "krita", "inkscape"],
                cfg,
                rooms_dir=rooms,
                chat_fn=lambda **_kw: {"text": json.dumps({"mood": "idle", "text": "[SILENT]", "silent": True})},
                max_participants=2,
            )
            self.assertEqual(len(rnd["participants"]), 2)
            self.assertTrue(all(r["silent"] for r in rnd["replies"]))

            self.assertIn("call_companion", {d["name"] for d in get_gemini_tool_declarations("pepako_puppet")})
            denied = execute_agent_tool("call_companion", {"target_app_id": "gimp", "question": "hi"}, app_id="cachyos", rooms_dir=rooms)
            self.assertFalse(denied["ok"])


class TestVoicePipelineAndTheming(unittest.TestCase):
    def test_ipa_voice_pipeline_and_custom_layers(self):
        ipa = text_to_ipa("chat motion")
        self.assertIn("tʃ", ipa)
        self.assertIn("ʃən", ipa)
        tokens = text_to_phoneme_tokens("hi!")
        self.assertTrue(any(t["kind"] == "pause" for t in tokens))

        register_synth_layer("test_synth", lambda p, _c: f"synth:{len(p['tokens'])}")
        register_fx_layer("test_fx", lambda s, _c: f"{s}+fx")
        layers = list_voice_pipeline_layers()
        self.assertIn("ipa_basic", layers["phoneme"])
        self.assertIn("test_synth", layers["synth"])
        out = run_voice_pipeline("hello", phoneme_layer="ipa_basic", synth_layer="test_synth", fx_layer="test_fx")
        self.assertTrue(out["synth_output"].endswith("+fx"))
        self.assertEqual(out["fx_applied"], "test_fx")

    def test_semantic_theming_presets_custom_and_kami_action(self):
        self.assertEqual(len(THEME_PRESETS), 11)
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp) / "themes"
            tdir.mkdir()
            (tdir / "peach.json").write_text(
                json.dumps({"id": "peach", "label": "Peach Test", "accent": "#ff9966"}),
                encoding="utf-8",
            )
            labels = list_themes(themes_dir=tdir)
            self.assertIn("peach", labels)
            peach = resolve_theme("peach", themes_dir=tdir)
            css = build_gtk_theme_css(peach)
            self.assertIn("#ff9966", css)
            self.assertIn(".companion-bubble", css)

        acts = validate_kami_actions([{"type": "update_config", "updates": {"figures_theme": "warm_paper"}}])
        self.assertEqual(acts, [{"type": "update_config", "updates": {"figures_theme": "warm_paper"}}])


if __name__ == "__main__":
    unittest.main()
