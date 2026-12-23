"""Unit tests for Kami Orchestrator, multi-provider LLM routing, request inbox, and memory cleanup."""

import json
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SHARED_DIR = REPO_ROOT / "shared"
for p in (str(REPO_ROOT), str(SHARED_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from ai_lab.providers import chat_complete  # noqa: E402
from companion.brain import ask_companion  # noqa: E402
from companion.history import append_chat_turn, compact_chat_history_local, load_recent_chat  # noqa: E402
from companion.interactions import AutonomyScheduler  # noqa: E402
from companion.orchestrator import (  # noqa: E402
    apply_approved_request,
    apply_config_update_action,
    audit_all_rooms_memory,
    cleanup_room_memory_local,
    compact_chat_history_with_kami,
    list_companion_requests,
    orchestrate_room_memory_cleanup,
    submit_companion_request,
    triage_requests_with_kami,
    validate_kami_actions,
)
from companion.rooms import ensure_room, load_room_memory, save_room_memory  # noqa: E402


class TestProvidersAndOrchestratorRouting(unittest.TestCase):
    def test_anthropic_and_openai_compat_chat_complete(self):
        captured = {}

        def fake_http(url, method="GET", payload=None, headers=None, timeout=45):
            captured["url"] = url
            captured["headers"] = headers or {}
            captured["payload"] = payload or {}
            if "anthropic.com" in url:
                return {
                    "content": [
                        {"type": "thinking", "thinking": "hmm"},
                        {"type": "text", "text": "Hello from Claude!"},
                    ],
                    "usage": {"output_tokens": 5},
                }
            return {
                "choices": [{"message": {"content": "Hello from local Ollama!"}}],
                "usage": {"total_tokens": 12},
            }

        with patch("ai_lab.providers._http_json", side_effect=fake_http):
            res_a = chat_complete(
                "anthropic", "sk-ant-test", "claude-sonnet-4-6", "sys", "hi"
            )
            self.assertEqual(res_a["provider"], "anthropic")
            self.assertEqual(res_a["text"], "Hello from Claude!")
            self.assertEqual(res_a["thinking"], "hmm")
            self.assertEqual(captured["headers"].get("x-api-key"), "sk-ant-test")

            res_o = chat_complete(
                "openai_compat",
                "",
                "qwen2.5:14b",
                "sys",
                "hi",
                base_url="http://127.0.0.1:11434/v1/",
            )
            self.assertEqual(res_o["provider"], "openai_compat")
            self.assertEqual(res_o["text"], "Hello from local Ollama!")
            self.assertEqual(captured["url"], "http://127.0.0.1:11434/v1/chat/completions")
            self.assertNotIn("Authorization", captured["headers"])

    def test_brain_routes_kami_to_orchestrator_by_default_and_others_opt_in(self):
        seen_models = []

        def fake_chat(**kwargs):
            seen_models.append((kwargs["provider"], kwargs["model"]))
            return {"text": '{"mood":"happy","text":"Ok!","memory_note":""}', "latency_ms": 5}

        cfg = {
            "companion_provider": "gemini",
            "companion_general_model": "gemma-4-31b-it",
            "companion_escalate_model": "gemini-4-helium",
            "companion_orchestrator_provider": "anthropic",
            "companion_orchestrator_model": "claude-opus-4-6",
            "api_keys": {"gemini": "fake", "anthropic": "fake-ant"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            r_kami = ask_companion(
                "audit rooms", "pepako_puppet", cfg, rooms_dir=rooms_dir, chat_fn=fake_chat
            )
            self.assertTrue(r_kami["meta"]["used_orchestrator"])
            self.assertEqual(r_kami["meta"]["provider"], "anthropic")
            self.assertEqual(r_kami["meta"]["model"], "claude-opus-4-6")

            r_gimp = ask_companion(
                "hi", "gimp", cfg, rooms_dir=rooms_dir, chat_fn=fake_chat
            )
            self.assertFalse(r_gimp["meta"]["used_orchestrator"])
            self.assertEqual(r_gimp["meta"]["model"], "gemma-4-31b-it")

            r_gimp_orch = ask_companion(
                "deep cleanup",
                "gimp",
                cfg,
                use_orchestrator=True,
                rooms_dir=rooms_dir,
                chat_fn=fake_chat,
            )
            self.assertTrue(r_gimp_orch["meta"]["used_orchestrator"])
            self.assertEqual(r_gimp_orch["meta"]["model"], "claude-opus-4-6")


class TestKamiOrchestratorInboxAndMemory(unittest.TestCase):
    def test_request_inbox_dedupe_and_apply_new_interaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            r1 = submit_companion_request(
                "gimp", "missing_sprite", "Need sleepy pose", details="Missing sleepy.png", rooms_dir=rooms_dir
            )
            r2 = submit_companion_request(
                "gimp", "missing_sprite", "need sleepy pose", details="Dup", rooms_dir=rooms_dir
            )
            self.assertEqual(r1["id"], r2["id"])
            self.assertEqual(len(list_companion_requests(status="pending", rooms_dir=rooms_dir)), 1)

            r_int = submit_companion_request(
                "gimp",
                "new_interaction",
                "Brush Flip Gag",
                details="Do a tiny flip",
                payload={"id": "brush_flip", "mood": "happy", "motion_trigger": "happy_dance"},
                rooms_dir=rooms_dir,
            )
            applied = apply_approved_request(r_int["id"], rooms_dir=rooms_dir)
            self.assertTrue(applied["ok"])
            inter_file = rooms_dir / "gimp" / "interactions.json"
            self.assertTrue(inter_file.is_file())
            self.assertIn("brush_flip", inter_file.read_text(encoding="utf-8"))

    def test_memory_audit_local_and_orchestrated_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            noisy = "# GIMP\n" + "\n".join(
                ["- Prefers dark UI", "- prefers dark ui"] + [f"- Note {i}" for i in range(20)]
            )
            save_room_memory("gimp", noisy, rooms_dir=rooms_dir)
            audits = audit_all_rooms_memory(rooms_dir=rooms_dir)
            gimp_audit = next(a for a in audits if a["app_id"] == "gimp")
            self.assertTrue(gimp_audit["needs_cleanup"])
            self.assertEqual(gimp_audit["duplicate_count"], 1)

            local_res = cleanup_room_memory_local("gimp", rooms_dir=rooms_dir, max_bullets=10)
            self.assertEqual(local_res["after_bullets"], 10)
            self.assertTrue(Path(local_res["backup_path"]).is_file())

            def fake_orch(**_kw):
                return {"text": '{"bullets":["Prefers dark UI","Uses layer masks"],"summary":"Distilled 2 facts"}'}

            orch_res = orchestrate_room_memory_cleanup(
                "gimp",
                {"companion_orchestrator_provider": "gemini", "api_keys": {"gemini": "fake"}},
                rooms_dir=rooms_dir,
                chat_fn=fake_orch,
            )
            self.assertEqual(orch_res["mode"], "orchestrator")
            self.assertEqual(orch_res["after_bullets"], 2)
            self.assertIn("Uses layer masks", load_room_memory("gimp", rooms_dir=rooms_dir))

            digest = triage_requests_with_kami({}, rooms_dir=rooms_dir)
            self.assertIn("Kami Orchestrator Digest", digest)

    def test_missing_sprite_placeholder_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            info = ensure_room("firefox", rooms_dir=rooms_dir)
            (info["room_dir"] / "interactions.json").write_text(
                json.dumps(
                    [
                        {
                            "id": "sleepy_stealth",
                            "label": "Sleepy Stealth",
                            "intrusive": False,
                            "cooldown_s": 10,
                            "mood": "sleepy",
                            "required_sprite": "sleepy",
                            "speech_lines": ["Zzz..."],
                        }
                    ]
                ),
                encoding="utf-8",
            )
            sched = AutonomyScheduler()
            res = sched.trigger(
                "sleepy_stealth",
                "firefox",
                100.0,
                {},
                rooms_dir=rooms_dir,
                rng=random.Random(1),
                available_states=["idle", "blink", "talk"],
            )
            self.assertIsNotNone(res)
            self.assertEqual(res["missing_sprite"], "sleepy")

    def test_chat_compaction_local_and_kami(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            for i in range(8):
                append_chat_turn("gimp", "You" if i % 2 == 0 else "Wilber", f"Turn message {i}", rooms_dir=rooms_dir)

            loc = compact_chat_history_local("gimp", keep_recent=3, rooms_dir=rooms_dir)
            self.assertTrue(loc["compacted"])
            self.assertEqual(loc["before_turns"], 8)
            self.assertEqual(loc["after_turns"], 4)
            self.assertTrue(Path(loc["backup_path"]).is_file())
            turns = load_recent_chat("gimp", limit=0, rooms_dir=rooms_dir)
            self.assertEqual(turns[0]["role"], "Compact Summary")
            self.assertEqual(turns[-1]["text"], "Turn message 7")

            for i in range(5):
                append_chat_turn("krita", "You", f"Krita turn {i}", rooms_dir=rooms_dir)

            def fake_compact(**_kw):
                return {"text": '{"summary":"Discussed alpha lock and flip canvas.","durable_memory":"Always flips canvas with M"}'}

            kr = compact_chat_history_with_kami(
                "krita",
                {"companion_orchestrator_provider": "gemini", "api_keys": {"gemini": "fake"}},
                keep_recent=2,
                rooms_dir=rooms_dir,
                chat_fn=fake_compact,
            )
            self.assertTrue(kr["compacted"])
            self.assertEqual(kr["mode"], "orchestrator")
            self.assertIn("Always flips canvas with M", load_room_memory("krita", rooms_dir=rooms_dir))

    def test_kami_live_actions_validation_config_update_and_brain(self):
        raw = [
            {"type": "set_ui_mode", "mode": "clean"},
            {"type": "bad_shell_exec", "cmd": "rm -rf /"},
            {
                "type": "update_config",
                "updates": {
                    "companion_provider": "groq",
                    "api_keys": {"groq": "evil-overwrite"},
                    "add_model_preset": {"provider": "groq", "model": "llama-3.3-70b-specdec"},
                },
            },
            {"type": "compact_chat", "app_id": "gimp"},
            {"type": "open_dialog", "dialog": "settings"},
            {"type": "open_dialog", "dialog": "evil_dialog"},
        ]
        cleaned = validate_kami_actions(raw)
        self.assertEqual([a["type"] for a in cleaned], ["set_ui_mode", "update_config", "compact_chat", "open_dialog"])
        self.assertEqual(cleaned[3]["dialog"], "settings")
        self.assertNotIn("api_keys", cleaned[1]["updates"])

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            base_cfg = {"api_keys": {"groq": "keep-me"}, "model_presets": {"groq": []}}
            updated, summary = apply_config_update_action(base_cfg, cleaned[1], config_path=cfg_path)
            self.assertEqual(updated["companion_provider"], "groq")
            self.assertEqual(updated["api_keys"]["groq"], "keep-me")
            self.assertIn("llama-3.3-70b-specdec", updated["model_presets"]["groq"])
            self.assertIn("companion_provider=groq", summary)

            def fake_kami(**_kw):
                return {
                    "text": json.dumps(
                        {
                            "mood": "happy",
                            "text": "Switching to Clean mode now!",
                            "memory_note": "",
                            "actions": [{"type": "set_ui_mode", "mode": "clean"}],
                        }
                    ),
                    "latency_ms": 9,
                }

            res = ask_companion(
                "switch to simple ui",
                "pepako_puppet",
                {"api_keys": {"gemini": "fake"}},
                rooms_dir=Path(tmp) / "rooms",
                chat_fn=fake_kami,
            )
            self.assertEqual(res["actions"], [{"type": "set_ui_mode", "mode": "clean"}])


if __name__ == "__main__":
    unittest.main()
