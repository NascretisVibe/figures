"""Unit tests for DeepSeek, Gemini Helium thinkingConfig, Decision 2 routing,
prompt prefix caching, Kami git_checkpoint safety, and clean release packaging.
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED_DIR = REPO_ROOT / "shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))

from ai_lab import providers  # noqa: E402
from companion.agent_tools import execute_agent_tool, get_gemini_tool_declarations  # noqa: E402
from companion.brain import ask_companion, route_turn_with_decision_model  # noqa: E402
from companion.orchestrator import apply_config_update_action, validate_kami_actions  # noqa: E402
from companion.pack_manager import (  # noqa: E402
    CORE_ORIGINAL_ASSET_DIRS,
    export_clean_figures_repo,
    export_private_pack_server,
    install_companion_pack_zip,
)
from companion import profiles  # noqa: E402


class TestDeepSeekAndHeliumProviders(unittest.TestCase):
    def test_normalize_deepseek_thinking_payload(self):
        self.assertEqual(
            providers.normalize_deepseek_thinking_payload(None),
            {"thinking": {"type": "disabled"}},
        )
        self.assertEqual(
            providers.normalize_deepseek_thinking_payload("none"),
            {"thinking": {"type": "disabled"}},
        )
        self.assertEqual(
            providers.normalize_deepseek_thinking_payload("minimal"),
            {"thinking": {"type": "disabled"}},
        )
        # Critical guard: DeepSeek silently upgrades 'medium' -> 'high'
        self.assertEqual(
            providers.normalize_deepseek_thinking_payload("medium"),
            {"thinking": {"type": "enabled"}, "reasoning_effort": "low"},
        )
        self.assertEqual(
            providers.normalize_deepseek_thinking_payload("low"),
            {"thinking": {"type": "enabled"}, "reasoning_effort": "low"},
        )
        self.assertEqual(
            providers.normalize_deepseek_thinking_payload("high"),
            {"thinking": {"type": "enabled"}, "reasoning_effort": "high"},
        )
        self.assertEqual(
            providers.normalize_deepseek_thinking_payload("xhigh"),
            {"thinking": {"type": "enabled"}, "reasoning_effort": "max"},
        )
        self.assertNotIn("reasoning_effort", providers.normalize_deepseek_thinking_payload("none"))

    def test_deepseek_chat_and_multimodal_and_v4_pro_guard(self):
        captured = []

        def fake_http(url, method="GET", payload=None, headers=None, timeout=45):
            captured.append((url, method, payload, headers))
            return {
                "choices": [{"message": {"content": "hello", "reasoning_content": ""}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            }

        with patch.object(providers, "_http_json", side_effect=fake_http):
            r = providers.chat_complete(
                "deepseek",
                "sk-ds-fake",
                "deepseek-flash",
                "sys",
                "hi",
                thinking_level="none",
            )
            self.assertEqual(r["provider"], "deepseek")
            self.assertEqual(r["text"], "hello")
            url, _m, payload, headers = captured[-1]
            self.assertEqual(url, "https://api.deepseek.com/v1/chat/completions")
            self.assertEqual(headers["Authorization"], "Bearer sk-ds-fake")
            self.assertEqual(payload["thinking"], {"type": "disabled"})
            self.assertNotIn("reasoning_effort", payload)

            rm = providers.chat_complete_multimodal(
                "deepseek",
                "sk-ds-fake",
                "deepseek-flash",
                "sys",
                "describe",
                [{"mime_type": "image/png", "data": "QUJD"}],
                thinking_level="medium",
            )
            self.assertEqual(rm["provider"], "deepseek")
            _url2, _m2, pl2, _h2 = captured[-1]
            self.assertEqual(pl2["thinking"], {"type": "enabled"})
            self.assertEqual(pl2["reasoning_effort"], "low")
            user_blocks = pl2["messages"][-1]["content"]
            self.assertEqual(user_blocks[0]["type"], "image_url")
            self.assertEqual(user_blocks[0]["image_url"]["url"], "data:image/png;base64,QUJD")
            self.assertEqual(user_blocks[1], {"type": "text", "text": "describe"})

            with self.assertRaises(providers.ProviderError):
                providers.chat_complete_multimodal(
                    "deepseek",
                    "sk-ds-fake",
                    "deepseek-v4-pro",
                    "sys",
                    "describe",
                    [{"mime_type": "image/png", "data": "QUJD"}],
                )

    def test_gemini_helium_alias_and_thinking_config_retry(self):
        self.assertEqual(providers._gemini_model_path("gemini-4-helium"), "models/gemini-helium")
        self.assertEqual(providers._gemini_model_path("models/gemini-4-helium"), "models/gemini-helium")
        self.assertEqual(providers._gemini_model_path("gemini-helium"), "models/gemini-helium")

        calls = []

        def fake_http(url, method="GET", payload=None, headers=None, timeout=45):
            calls.append((url, json.loads(json.dumps(payload))))
            if len(calls) == 1:
                raise providers.ProviderError("HTTP 400: thinkingConfig is not supported")
            return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

        with patch.object(providers, "_http_json", side_effect=fake_http):
            res = providers._gemini_generate_content(
                api_key="fake-key",
                model="gemini-4-helium",
                system_prompt="sys",
                parts=[{"text": "hi"}],
                thinking_level="minimal",
            )
        self.assertEqual(res["text"], "ok")
        self.assertEqual(len(calls), 2)
        self.assertIn("/models/gemini-helium:generateContent", calls[0][0])
        self.assertEqual(calls[0][1]["generationConfig"]["thinkingConfig"], {"thinkingLevel": "minimal"})
        self.assertNotIn("thinkingConfig", calls[1][1]["generationConfig"])


class TestDecisionRouterAndPrefixCaching(unittest.TestCase):
    def test_gemini_decide_endpoint_and_router(self):
        captured = {}

        def fake_http(url, method="GET", payload=None, headers=None, timeout=15):
            captured["url"] = url
            captured["payload"] = payload
            return {
                "answers": {
                    "thinking_effort": {"type": "choice", "choice": "low"},
                    "reply_mode": {"type": "choice", "choice": "guide"},
                    "should_interrupt": {"type": "noul", "noul": 0.82},
                },
                "usageMetadata": {"promptTokenCount": 90, "candidatesTokenCount": 0},
            }

        with patch.object(providers, "_http_json", side_effect=fake_http):
            d = providers.gemini_decide(
                api_key="gem-key",
                input_data="short state",
                questions={"q": {"type": "noul", "instructions": "yes?"}},
            )
        self.assertIn("/v1beta/decisions?key=gem-key", captured["url"])
        self.assertEqual(captured["payload"]["model"], "gemini-decision-2")
        self.assertEqual(d["usage"]["candidatesTokenCount"], 0)

        cfg = {
            "companion_provider": "deepseek",
            "companion_general_model": "deepseek-flash",
            "companion_escalate_model": "gemini-helium",
            "companion_use_decision_router": True,
            "api_keys": {"deepseek": "sk-ds", "gemini": "sk-gem"},
        }
        seen = {}

        def fake_decide(**kwargs):
            seen["decide_input"] = kwargs["input_data"]
            return {
                "answers": {
                    "thinking_effort": {"choice": "none"},
                    "reply_mode": {"choice": "buddy"},
                    "should_interrupt": {"noul": 0.2},
                },
                "latency_ms": 120,
            }

        def fake_chat(**kwargs):
            seen["chat"] = kwargs
            return {"text": '{"mood":"happy","text":"Yo!","memory_note":""}', "latency_ms": 50}

        res = ask_companion(
            "hey there",
            "gimp",
            cfg,
            memory_text="# Prefs\n- Keep replies crisp",
            chat_fn=fake_chat,
            decide_fn=fake_decide,
        )
        self.assertTrue(res["meta"]["decision_routed"])
        self.assertEqual(res["meta"]["thinking_level"], "none")
        self.assertEqual(seen["chat"]["thinking_level"], "none")
        # Compact input never embeds full persona prompt
        self.assertNotIn("workshop tinkerer mascot", seen["decide_input"])

        # Fail-open offline fallback when no Gemini key and decide raises
        def broken_decide(**_kw):
            raise RuntimeError("offline")

        fo = route_turn_with_decision_model("hi", "gimp", {"api_keys": {"gemini": "k"}}, decide_fn=broken_decide)
        self.assertFalse(fo["used"])
        self.assertTrue(fo["should_interrupt"])

    def test_prompt_prefix_cache_ordering_and_kami_deepseek_config(self):
        prompts = []

        def fake_chat(**kwargs):
            prompts.append((kwargs["system_prompt"], kwargs["user_prompt"]))
            return {"text": '{"mood":"idle","text":"ok","memory_note":""}', "latency_ms": 20}

        cfg = {
            "companion_provider": "deepseek",
            "companion_general_model": "deepseek-flash",
            "api_keys": {"deepseek": "sk-ds"},
        }
        ask_companion(
            "first message",
            "gimp",
            cfg,
            app_state={"app": "gimp", "image_name": "a.xcf", "width": 100, "height": 100},
            memory_text="# Stable Memory\n- Prefers dark UI",
            mode_id="buddy",
            chat_fn=fake_chat,
        )
        ask_companion(
            "second completely different message",
            "gimp",
            cfg,
            app_state={"app": "gimp", "image_name": "b.xcf", "width": 800, "height": 600},
            memory_text="# Stable Memory\n- Prefers dark UI",
            mode_id="buddy",
            chat_fn=fake_chat,
        )
        # Persona & schema prefix identical across turns; changing state/message sit at the bottom
        self.assertEqual(prompts[0][0], prompts[1][0])
        u0, u1 = prompts[0][1], prompts[1][1]
        prefix0 = u0.split("Live App State:")[0]
        prefix1 = u1.split("Live App State:")[0]
        self.assertEqual(prefix0, prefix1)
        self.assertTrue(u0.endswith("User message: first message"))

        # Kami allowlists deepseek + thinking level + decision router + pack server URL
        acts = validate_kami_actions(
            [
                {
                    "type": "update_config",
                    "updates": {
                        "companion_provider": "deepseek",
                        "companion_thinking_level": "low",
                        "companion_use_decision_router": True,
                        "companion_pack_server_url": "https://packs.example.com/index.json",
                    },
                }
            ]
        )
        self.assertEqual(len(acts), 1)
        with tempfile.TemporaryDirectory() as tmp:
            updated, _msg = apply_config_update_action({}, acts[0], config_path=Path(tmp) / "cfg.json")
        self.assertEqual(updated["companion_provider"], "deepseek")
        self.assertEqual(updated["companion_thinking_level"], "low")
        self.assertTrue(updated["companion_use_decision_router"])
        self.assertEqual(updated["companion_pack_server_url"], "https://packs.example.com/index.json")


class TestGitCheckpointAndCleanRelease(unittest.TestCase):
    def test_git_checkpoint_and_git_push_blocked(self):
        names = {d["name"] for d in get_gemini_tool_declarations("pepako_puppet")}
        self.assertIn("git_checkpoint", names)
        cachy_names = {d["name"] for d in get_gemini_tool_declarations("cachyos")}
        self.assertNotIn("git_checkpoint", cachy_names)

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=str(repo), check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "t@local"], cwd=str(repo), check=True, capture_output=True)
            (repo / "hello.py").write_text("x = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "hello.py"], cwd=str(repo), check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)

            (repo / "hello.py").write_text("x = 2\n", encoding="utf-8")
            st = execute_agent_tool("git_checkpoint", {"action": "status"}, "pepako_puppet", repo_root=repo)
            self.assertTrue(st["ok"])
            self.assertIn("hello.py", st["status"])

            # Forbidden file rejected
            (repo / "config.json").write_text('{"secret":true}\n', encoding="utf-8")
            bad = execute_agent_tool(
                "git_checkpoint",
                {"action": "commit", "paths": ["config.json"], "message": "oops"},
                "pepako_puppet",
                repo_root=repo,
            )
            self.assertFalse(bad["ok"])

            # Safe tracked checkpoint succeeds
            cm = execute_agent_tool(
                "git_checkpoint",
                {"action": "commit", "message": "Before UI tweak"},
                "pepako_puppet",
                repo_root=repo,
            )
            self.assertTrue(cm["ok"])
            self.assertTrue(cm["committed"])
            self.assertTrue(cm["commit_hash"])

            # git push strictly blocked in run_shell and disabled by default in git_checkpoint
            push = execute_agent_tool(
                "run_shell",
                {"command": "git push origin main"},
                "pepako_puppet",
                repo_root=repo,
            )
            self.assertFalse(push["ok"])
            self.assertIn("git push", push["error"].lower())

            chk_push = execute_agent_tool(
                "git_checkpoint",
                {"action": "push"},
                "pepako_puppet",
                repo_root=repo,
            )
            self.assertFalse(chk_push["ok"])
            self.assertIn("disabled", chk_push["error"].lower())

    def test_clean_repo_export_and_private_pack_server_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_dir = root / "figures_clean"
            srv_dir = root / "pack_server"
            ext_packs = root / "ext_packs"

            c_res = export_clean_figures_repo(
                out_dir=clean_dir,
                repo_root=REPO_ROOT,
                init_git=False,
                pack_server_url="https://packs.example.com/index.json",
                overwrite=True,
            )
            self.assertTrue((clean_dir / "CLEAN_RELEASE.json").is_file())
            asset_children = {p.name for p in (clean_dir / "assets").iterdir()}
            self.assertTrue(asset_children.issubset(CORE_ORIGINAL_ASSET_DIRS))
            self.assertIn("pepako_puppet", asset_children)
            self.assertNotIn("voices", asset_children)
            self.assertNotIn("firefox_kit", asset_children)
            self.assertNotIn("wilber_custom", asset_children)
            self.assertGreater(c_res["files_copied"], 20)

            src_packs = None
            if profiles.get_effective_character_dir("firefox") is None:
                src_packs = root / "src_packs"
                ff_src = src_packs / "firefox"
                ff_src.mkdir(parents=True)
                (ff_src / "pack.json").write_text(
                    json.dumps({"app_id": "firefox", "mascot_name": "Kit"}),
                    encoding="utf-8",
                )
                (ff_src / "character.json").write_text(
                    json.dumps({"name": "Kit", "states": {"idle": "idle.png"}}),
                    encoding="utf-8",
                )
                (ff_src / "idle.png").write_bytes(b"\x89PNG\r\n\x1a\n")

            p_res = export_private_pack_server(
                out_dir=srv_dir,
                base_url="https://packs.example.com",
                include_individuals=True,
                include_groups=False,
                app_ids=["firefox"],
                packs_dir=src_packs,
            )
            self.assertEqual(p_res["pack_count"], 1)
            self.assertTrue((srv_dir / "index.json").is_file())
            self.assertTrue((srv_dir / "README_SERVER.txt").is_file())
            ff_zip = srv_dir / "firefox.companionpack.zip"
            self.assertTrue(ff_zip.is_file())
            with zipfile.ZipFile(ff_zip, "r") as zf:
                self.assertIn("firefox/pack.json", zf.namelist())

            # Install into isolated packs_dir and verify discovery even when built-in assets/firefox_kit is absent
            install_companion_pack_zip(ff_zip, packs_dir=ext_packs, overwrite=True)
            fake_cands = dict(profiles.CHARACTER_DIR_CANDIDATES)
            fake_cands["firefox"] = [root / "missing_firefox_dir"]
            fake_cands["gimp"] = [root / "missing_gimp_dir"]
            with (
                patch.object(profiles, "CHARACTER_DIR_CANDIDATES", fake_cands),
                patch.object(profiles, "_WILBER_DIR", root / "missing_wilber_starter"),
            ):
                eff_ff = profiles.get_effective_character_dir("firefox", packs_dir=ext_packs)
                self.assertIsNotNone(eff_ff)
                self.assertEqual(eff_ff.resolve(), (ext_packs / "firefox").resolve())
                styles_ff = profiles.list_character_styles("firefox", packs_dir=ext_packs)
                self.assertTrue(any(s["path"].resolve() == (ext_packs / "firefox").resolve() for s in styles_ff))
                self.assertEqual(profiles.get_default_app_id(packs_dir=ext_packs), "pepako_puppet")

    def test_provider_auto_infer_and_per_room_model_overrides(self):
        self.assertEqual(providers.infer_provider_for_model("deepseek-flash-1214", fallback="gemini"), "deepseek")
        self.assertEqual(providers.infer_provider_for_model("gemini-helium", fallback="deepseek"), "gemini")
        self.assertEqual(providers.infer_provider_for_model("gemini-4-neon", fallback="deepseek"), "gemini")
        self.assertEqual(providers.infer_provider_for_model("gemma-4-31b-it", fallback="deepseek"), "gemini")
        self.assertEqual(providers.infer_provider_for_model("claude-sonnet-4-6", fallback="deepseek"), "anthropic")
        self.assertEqual(
            providers.infer_provider_for_model("google/gemma-4-26b-a4b-it:free", fallback="deepseek"),
            "openrouter",
        )
        self.assertEqual(
            providers.infer_provider_for_model(
                "custom-local-7b",
                fallback="openai_compat",
                cfg={"model_presets": {"groq": ["qwen/qwen3-32b"]}},
            ),
            "openai_compat",
        )
        self.assertEqual(
            providers.infer_provider_for_model(
                "qwen/qwen3-32b",
                fallback="deepseek",
                cfg={"model_presets": {"groq": ["qwen/qwen3-32b"]}},
            ),
            "groq",
        )

        # list_models supports anthropic and openai_compat (no key needed for local)
        captured = []

        def fake_http(url, method="GET", payload=None, headers=None, timeout=20):
            captured.append((url, headers))
            return {"data": [{"id": "m-b"}, {"id": "m-a"}]}

        with patch.object(providers, "_http_json", side_effect=fake_http):
            ant_m = providers.list_models("anthropic", "sk-ant")
            loc_m = providers.list_models("openai_compat", "", base_url="http://127.0.0.1:11434/v1/")
        self.assertEqual(ant_m, ["m-a", "m-b"])
        self.assertEqual(loc_m, ["m-a", "m-b"])
        self.assertEqual(captured[0][0], "https://api.anthropic.com/v1/models")
        self.assertEqual(captured[0][1]["x-api-key"], "sk-ant")
        self.assertEqual(captured[1][0], "http://127.0.0.1:11434/v1/models")

        # Per-room override routing: global DeepSeek, CachyOS-tan defaults to Helium / Neon on Gemini
        calls = []

        def fake_chat(**kwargs):
            calls.append((kwargs["provider"], kwargs["model"]))
            return {"text": '{"mood":"happy","text":"ok","memory_note":""}', "latency_ms": 15}

        cfg = {
            "companion_provider": "deepseek",
            "companion_general_model": "deepseek-flash-1214",
            "companion_escalate_model": "deepseek-flash-1214",
            "api_keys": {"deepseek": "sk-ds", "gemini": "sk-gem"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            from companion.rooms import save_room_decor

            save_room_decor(
                "cachyos",
                {"model_override": "gemini-helium", "escalate_model_override": "gemini-4-neon"},
                rooms_dir=rooms_dir,
            )
            # Firefox inherits global DeepSeek
            ask_companion(
                "hi kit",
                "firefox",
                cfg,
                rooms_dir=rooms_dir,
                chat_fn=fake_chat,
            )
            # CachyOS-tan uses per-room override (gemini-helium normal, gemini-4-neon escalated)
            ask_companion(
                "check pacman",
                "cachyos",
                cfg,
                rooms_dir=rooms_dir,
                allow_agent_tools=False,
                chat_fn=fake_chat,
            )
            ask_companion(
                "deep kernel debug",
                "cachyos",
                cfg,
                rooms_dir=rooms_dir,
                allow_agent_tools=False,
                escalate=True,
                chat_fn=fake_chat,
            )
        self.assertEqual(
            calls,
            [
                ("deepseek", "deepseek-flash-1214"),
                ("gemini", "gemini-helium"),
                ("gemini", "gemini-4-neon"),
            ],
        )

    def test_orchestrator_room_overrides_auto_thinking_and_usage_summary(self):
        from companion.brain import _resolve_thinking_level, format_usage_summary

        # Auto thinking: casual orchestrator banter avoids forced high reasoning tokens
        self.assertEqual(
            _resolve_thinking_level("gemini", "gemini-helium", "auto", "buddy", False, True, False),
            "medium",
        )
        self.assertEqual(
            _resolve_thinking_level("deepseek", "deepseek-flash", "auto", "buddy", False, True, False),
            "low",
        )
        self.assertEqual(
            _resolve_thinking_level("gemini", "gemini-4-neon", "auto", "guide", False, True, False),
            "high",
        )
        self.assertEqual(
            _resolve_thinking_level("gemini", "gemini-4-neon", "auto", "buddy", True, True, False),
            "high",
        )

        # Normalized usage summaries for Gemini & DeepSeek
        g_norm, g_str = format_usage_summary(
            {
                "promptTokenCount": 12400,
                "cachedContentTokenCount": 9100,
                "candidatesTokenCount": 1400,
                "thoughtsTokenCount": 250,
            }
        )
        self.assertEqual(g_norm["cached_tokens"], 9100)
        self.assertEqual(g_norm["thought_tokens"], 250)
        self.assertIn("12.4k in (9.1k cached)", g_str)
        self.assertIn("1.4k out (+250 think)", g_str)

        d_norm, d_str = format_usage_summary(
            {
                "prompt_tokens": 2100,
                "prompt_cache_hit_tokens": 1500,
                "completion_tokens": 140,
            }
        )
        self.assertEqual(d_norm["in_tokens"], 2100)
        self.assertEqual(d_norm["cached_tokens"], 1500)
        self.assertEqual(d_str, "2.1k in (1.5k cached) / 140 out")

        # Orchestrator honors per-room overrides and falls back to orch_model when unset
        seen = []

        def fake_chat(**kwargs):
            seen.append((kwargs["provider"], kwargs["model"], kwargs.get("thinking_level")))
            return {
                "text": '{"mood":"happy","text":"ok","memory_note":"","actions":[]}',
                "latency_ms": 12,
                "usage": {"prompt_tokens": 2000, "prompt_cache_hit_tokens": 1200, "completion_tokens": 90},
            }

        cfg = {
            "companion_orchestrator_provider": "gemini",
            "companion_orchestrator_model": "gemini-4-neon",
            "api_keys": {"gemini": "sk-gem", "deepseek": "sk-ds"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            from companion.rooms import save_room_decor

            # No room override -> falls back to orch_model
            res_default = ask_companion(
                "hi",
                "pepako_puppet",
                cfg,
                rooms_dir=rdir,
                mode_id="buddy",
                use_orchestrator=True,
                allow_agent_tools=False,
                chat_fn=fake_chat,
            )
            # Room override set -> normal uses model_override, escalated uses escalate_model_override
            save_room_decor(
                "pepako_puppet",
                {"model_override": "gemini-helium", "escalate_model_override": "gemini-4-neon"},
                rooms_dir=rdir,
            )
            res_ov = ask_companion(
                "quick check",
                "pepako_puppet",
                cfg,
                rooms_dir=rdir,
                mode_id="buddy",
                use_orchestrator=True,
                allow_agent_tools=False,
                chat_fn=fake_chat,
            )
            res_esc = ask_companion(
                "deep audit",
                "pepako_puppet",
                cfg,
                rooms_dir=rdir,
                mode_id="buddy",
                escalate=True,
                use_orchestrator=True,
                allow_agent_tools=False,
                chat_fn=fake_chat,
            )
            # Vision fallback from non-Gemini orchestrator override checks room_escalate_model first
            save_room_decor(
                "pepako_puppet",
                {"model_override": "claude-sonnet-4-6", "escalate_model_override": "gemini-helium"},
                rooms_dir=rdir,
            )
            res_vis = ask_companion(
                "look at this",
                "pepako_puppet",
                cfg,
                rooms_dir=rdir,
                snapshot_b64="aGVsbG8=",
                use_orchestrator=True,
                allow_agent_tools=False,
                multimodal_fn=fake_chat,
            )

        self.assertEqual(
            seen,
            [
                ("gemini", "gemini-4-neon", "medium"),
                ("gemini", "gemini-helium", "medium"),
                ("gemini", "gemini-4-neon", "high"),
                ("gemini", "gemini-helium", "high"),
            ],
        )
        self.assertEqual(res_default["meta"]["usage_summary"], "2.0k in (1.2k cached) / 90 out")
        self.assertEqual(res_ov["meta"]["model"], "gemini-helium")
        self.assertEqual(res_esc["meta"]["model"], "gemini-4-neon")
        self.assertEqual(res_vis["meta"]["model"], "gemini-helium")


if __name__ == "__main__":
    unittest.main()
