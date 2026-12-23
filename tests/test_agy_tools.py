"""Unit tests for Antigravity CLI helpers (companion/agy_tools.py) and paid-model privacy lock."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion import (  # noqa: E402
    CompanionIPCServer,
    ask_companion,
    fetch_agy_plugins,
    format_agy_live_state,
    load_room_privacy,
    manage_agy_plugin,
    merge_antigravity_hook_event,
    parse_agy_usage_output,
    recommend_slash_commands,
)


class _DummyProc:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class TestAgyToolsAndPaidPrivacy(unittest.TestCase):
    def test_parse_agy_usage_output_normal_low_and_critical(self):
        normal_raw = (
            "\r\x1b[2K⠋ Fetching usage...\r\x1b[2K⠙ Fetching usage...\n"
            "Quota:\n"
            "Gemini Models          Weekly Limit Remaining     24%   2026-12-23 06:11 +03\n"
            "Gemini Models          Five Hour Limit Remaining  88%   2026-12-18 23:09 +03\n"
            "Claude and GPT models  Weekly Limit Remaining     89%   2026-12-24 19:08 +03\n"
            "Claude and GPT models  Five Hour Limit Remaining  100%  \n"
        )
        res = parse_agy_usage_output(normal_raw)
        self.assertTrue(res["ok"])
        self.assertEqual(res["gemini"]["weekly_pct"], 24)
        self.assertEqual(res["gemini"]["five_hour_pct"], 88)
        self.assertEqual(res["claude_gpt"]["weekly_pct"], 89)
        self.assertEqual(res["warning_level"], "ok")
        self.assertIn("24% weekly", res["summary"])

        low_raw = normal_raw.replace("24%", "12%")
        low_res = parse_agy_usage_output(low_raw)
        self.assertEqual(low_res["warning_level"], "low")
        self.assertIn("/compact", low_res["summary"])

        crit_raw = normal_raw.replace("24%", "3%")
        crit_res = parse_agy_usage_output(crit_raw)
        self.assertEqual(crit_res["warning_level"], "critical")
        self.assertIn("3% safety buffer", crit_res["summary"])

    def test_fetch_agy_plugins_parses_json(self):
        sample = json.dumps(
            [
                {
                    "name": "browse",
                    "enabled": True,
                    "version": "0.3.0",
                    "source": "antigravity-plugins-partners",
                    "skills": ["browse"],
                },
                {
                    "name": "universal-modder",
                    "enabled": False,
                    "version": "1.0.0",
                    "skills": ["mod-any-game", "fal-assets"],
                    "agents": ["mod-orchestrator"],
                },
            ]
        )
        res = fetch_agy_plugins(runner=lambda *_a, **_k: _DummyProc(0, stdout=sample))
        self.assertTrue(res["ok"])
        self.assertEqual(res["enabled_count"], 1)
        self.assertEqual(res["disabled_count"], 1)
        self.assertIn("browse", res["summary"])
        self.assertEqual(res["plugins"][1]["agents_count"], 1)

        live_str = format_agy_live_state(
            usage=parse_agy_usage_output("Gemini Models Weekly Limit Remaining 50%"),
            plugins=res,
        )
        self.assertIn("Quota:", live_str)
        self.assertIn("Plugins: 1 enabled, 1 disabled", live_str)

    def test_manage_agy_plugin_validation_and_runner(self):
        bad_action = manage_agy_plugin("rm", "browse", runner=lambda *_a, **_k: _DummyProc(0))
        self.assertFalse(bad_action["ok"])

        bad_target = manage_agy_plugin("enable", "browse; rm -rf /", runner=lambda *_a, **_k: _DummyProc(0))
        self.assertFalse(bad_target["ok"])

        seen_cmds = []

        def fake_run(cmd, **_kwargs):
            seen_cmds.append(cmd)
            return _DummyProc(0, stdout="Enabled browse.\n")

        good = manage_agy_plugin("enable", "browse", runner=fake_run)
        self.assertTrue(good["ok"])
        self.assertEqual(seen_cmds, [["agy", "plugin", "enable", "browse"]])
        self.assertIn("Enabled browse", good["output"])

    def test_recommend_slash_commands(self):
        recs = recommend_slash_commands(
            "I am unsure about the design for refactoring multiple files into a new plugin",
            conversation_turns=22,
        )
        cmds = [r["command"] for r in recs]
        self.assertIn("/compact", cmds)
        self.assertIn("/grill-me", cmds)
        self.assertIn("/plan", cmds)

    def test_paid_model_only_privacy_guard_cachyos_and_gimp(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            cachy_priv = load_room_privacy("cachyos", rooms_dir=rooms_dir)
            gimp_priv = load_room_privacy("gimp", rooms_dir=rooms_dir)
            self.assertTrue(cachy_priv["require_paid_model"])
            self.assertFalse(gimp_priv["require_paid_model"])

            cfg = {
                "companion_general_model": "gemma-4-31b-it",
                "companion_escalate_model": "gemini-4-helium",
                "api_keys": {"gemini": "fake-key"},
            }
            seen_models = []

            def fake_chat(**kwargs):
                seen_models.append(kwargs["model"])
                return {"text": '{"mood":"idle","text":"Checked."}', "thinking": "", "latency_ms": 15}

            # Even with escalate=False and force_general_model=True, cachyos enforces paid model
            res_cachy = ask_companion(
                "check disk usage",
                "cachyos",
                cfg,
                escalate=False,
                force_general_model=True,
                memory_text="# Mem\n",
                rooms_dir=rooms_dir,
                chat_fn=fake_chat,
            )
            self.assertEqual(seen_models[-1], "gemini-4-helium")
            self.assertTrue(res_cachy["meta"]["paid_only_enforced"])

            # Meanwhile gimp stays on free general model
            res_gimp = ask_companion(
                "hello wilber",
                "gimp",
                cfg,
                escalate=False,
                force_general_model=True,
                memory_text="# Mem\n",
                rooms_dir=rooms_dir,
                chat_fn=fake_chat,
            )
            self.assertEqual(seen_models[-1], "gemma-4-31b-it")
            self.assertFalse(res_gimp["meta"]["paid_only_enforced"])

    def test_merge_antigravity_hook_event_lifecycle(self):
        usage = {"summary": "Gemini weekly 82%"}
        plugins = {"summary": "21 enabled"}

        s1, r1 = merge_antigravity_hook_event(
            None,
            {
                "hookEventName": "SessionStart",
                "conversationId": "conv-1",
                "workspacePaths": ["/tmp/my_project"],
                "modelName": "gemini-4-neon",
                "initialNumSteps": 2,
            },
            usage=usage,
            plugins=plugins,
        )
        self.assertEqual(s1["workspace_name"], "my_project")
        self.assertEqual(s1["model_name"], "gemini-4-neon")
        self.assertEqual(s1["operation_mode"], "ready")
        self.assertEqual(s1["turn_state"], "idle")
        self.assertIn("Workspace: my_project", s1["summary"])
        self.assertIn("Model: gemini-4-neon", s1["summary"])
        self.assertEqual(r1["mood"], "happy")

        s2, r2 = merge_antigravity_hook_event(
            s1,
            {
                "hookEventName": "PostToolUse",
                "conversationId": "conv-1",
                "toolName": "enter_plan_mode",
            },
            usage=usage,
            plugins=plugins,
        )
        self.assertEqual(s2["operation_mode"], "plan")
        self.assertEqual(s2["turn_state"], "working")
        self.assertIn("Plan", r2["bubble"])

        s3, r3 = merge_antigravity_hook_event(
            s2,
            {
                "hookEventName": "PreInvocation",
                "conversationId": "conv-1",
                "modelName": "claude-opus-4-6",
                "initialNumSteps": 48,
            },
            usage=usage,
            plugins=plugins,
        )
        self.assertEqual(s3["model_name"], "claude-opus-4-6")
        self.assertEqual(s3["operation_mode"], "plan")
        self.assertIn("Switched to claude-opus-4-6", r3["bubble"])
        self.assertIn("/compact", r3["compact_hint"])

        s4, r4 = merge_antigravity_hook_event(
            s3,
            {
                "hookEventName": "PostToolUse",
                "conversationId": "conv-1",
                "toolName": "exit_plan_mode",
            },
        )
        self.assertEqual(s4["operation_mode"], "execution")
        self.assertIn("Execution", r4["bubble"])

        s5, r5 = merge_antigravity_hook_event(
            s4,
            {
                "hookEventName": "Stop",
                "conversationId": "conv-1",
                "terminationReason": "error",
                "error": "quota reached",
            },
        )
        self.assertEqual(s5["turn_state"], "error")
        self.assertEqual(r5["mood"], "alert")
        self.assertIn("quota reached", r5["bubble"])

    def test_companion_hook_script_ipc_and_debounce(self):
        hook_script = (
            REPO_ROOT
            / "antigravity_plugin"
            / "antigravity-companion-bridge"
            / "companion_hook.py"
        )
        received = []
        srv = CompanionIPCServer(host="127.0.0.1", port=0, on_event=received.append)
        bound_port = srv.start()
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                debounce_file = Path(tmpdir) / "debounce.json"
                env = {
                    "PATH": "/usr/bin:/bin",
                    "AGY_COMPANION_PORT": str(bound_port),
                    "AGY_COMPANION_HOOK_STATE": str(debounce_file),
                }

                def _invoke(payload):
                    return subprocess.run(
                        [sys.executable, str(hook_script)],
                        input=json.dumps(payload),
                        text=True,
                        capture_output=True,
                        env=env,
                        timeout=5,
                        check=False,
                    )

                p0 = _invoke(
                    {
                        "hookEventName": "PreInvocation",
                        "conversationId": "c1",
                        "workspacePaths": ["/home/test/ai_gimp_addons"],
                        "modelName": "gemini-4-neon",
                        "invocationNum": 0,
                        "initialNumSteps": 4,
                    }
                )
                self.assertEqual(p0.returncode, 0)
                self.assertEqual(json.loads(p0.stdout), {})

                # Same model & invocationNum=1 should be debounced
                p1 = _invoke(
                    {
                        "hookEventName": "PreInvocation",
                        "conversationId": "c1",
                        "modelName": "gemini-4-neon",
                        "invocationNum": 1,
                    }
                )
                self.assertEqual(p1.returncode, 0)
                self.assertEqual(json.loads(p1.stdout), {})

                # Model switch mid-turn should pass debounce
                p2 = _invoke(
                    {
                        "hookEventName": "PreInvocation",
                        "conversationId": "c1",
                        "modelName": "gemini-4-helium",
                        "invocationNum": 2,
                    }
                )
                self.assertEqual(p2.returncode, 0)
                self.assertEqual(json.loads(p2.stdout), {})

                # Stop must return {"decision": "allow"}
                p3 = _invoke(
                    {
                        "hookEventName": "Stop",
                        "conversationId": "c1",
                        "modelName": "gemini-4-helium",
                        "terminationReason": "completed",
                    }
                )
                self.assertEqual(p3.returncode, 0)
                self.assertEqual(json.loads(p3.stdout), {"decision": "allow"})

                deadline = time.time() + 1.0
                while len(received) < 3 and time.time() < deadline:
                    time.sleep(0.02)

                self.assertEqual(len(received), 3)
                self.assertEqual(received[0]["modelName"], "gemini-4-neon")
                self.assertEqual(received[1]["modelName"], "gemini-4-helium")
                self.assertEqual(received[2]["hookEventName"], "Stop")

                # Fail open when companion is unreachable
                down_env = dict(env, AGY_COMPANION_PORT="1")
                p_down = subprocess.run(
                    [sys.executable, str(hook_script)],
                    input=json.dumps({"hookEventName": "Stop", "conversationId": "c2"}),
                    text=True,
                    capture_output=True,
                    env=down_env,
                    timeout=5,
                    check=False,
                )
                self.assertEqual(p_down.returncode, 0)
                self.assertEqual(json.loads(p_down.stdout), {"decision": "allow"})
        finally:
            srv.stop()

    def test_theme_lister_jsonc_and_creator_wcag(self):
        from companion.agy_tools import (
            RESERVED_THEME_LABELS,
            create_agy_theme_plugin,
            list_agy_themes,
            wcag_contrast_ratio,
        )

        self.assertGreater(wcag_contrast_ratio("#ffffff", "#000000"), 20.0)
        self.assertAlmostEqual(wcag_contrast_ratio("#808080", "#808080"), 1.0, places=2)

        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "plugins"
            # JSONC theme with comments, URL string (must not strip // inside string!), and trailing comma
            sample_tdir = pdir / "demo-theme" / "themes"
            sample_tdir.mkdir(parents=True)
            (pdir / "demo-theme" / "plugin.json").write_text('{"name": "demo-theme"}\n', encoding="utf-8")
            (sample_tdir / "demo.json").write_text(
                """{
                  // Line comment
                  "id": "demo",
                  "label": "Demo Night",
                  "mode": "dark",
                  /* Block comment */
                  "url": "https://example.com/theme",
                  "seeds": {
                    "background": "#12141c",
                    "primary": "#5ab0ff",
                  },
                }""",
                encoding="utf-8",
            )
            listed = list_agy_themes(plugins_dir=pdir)
            self.assertEqual(listed["count"], 1)
            self.assertEqual(listed["themes"][0]["label"], "Demo Night")

            # Reserved built-in label gets renamed safely + enforces opaque #rrggbb & WCAG AA
            res_dark = create_agy_theme_plugin(
                label="Dracula",
                mode="dark",
                vibe="warm amber retro crt",
                seeds_override={"foreground": "#221818"},  # intentionally bad contrast -> auto-fixed
                plugins_dir=pdir,
            )
            self.assertNotIn(res_dark["label"].lower(), RESERVED_THEME_LABELS)
            self.assertEqual(res_dark["renamed_from"], "Dracula")
            doc = json.loads(Path(res_dark["theme_path"]).read_text(encoding="utf-8"))
            for key in ("background", "foreground", "primary", "primaryForeground", "codeForeground"):
                self.assertRegex(doc["seeds"][key], r"^#[0-9a-f]{6}$")
            self.assertGreaterEqual(wcag_contrast_ratio(doc["seeds"]["foreground"], doc["seeds"]["background"]), 4.5)
            self.assertGreaterEqual(wcag_contrast_ratio(doc["seeds"]["foreground"], doc["seeds"]["card"]), 4.5)
            self.assertGreaterEqual(wcag_contrast_ratio(doc["seeds"]["primaryForeground"], doc["seeds"]["primary"]), 4.5)

            # Light mode + mocked Helium response
            def _fake_chat(**_kw):
                return {
                    "text": json.dumps(
                        {
                            "seeds": {
                                "background": "#faf5f7",
                                "foreground": "#302028",
                                "primary": "#b84472",
                                "primaryForeground": "#b95079",  # bad contrast -> auto-fixed!
                                "codeForeground": "#882a4f",
                            }
                        }
                    )
                }

            res_light = create_agy_theme_plugin(
                label="Sakura Paper",
                mode="light",
                vibe="pastel sakura",
                plugins_dir=pdir,
                chat_fn=_fake_chat,
            )
            ldoc = json.loads(Path(res_light["theme_path"]).read_text(encoding="utf-8"))
            self.assertGreaterEqual(wcag_contrast_ratio(ldoc["seeds"]["primaryForeground"], ldoc["seeds"]["primary"]), 4.5)
            self.assertEqual(list_agy_themes(plugins_dir=pdir)["count"], 3)


if __name__ == "__main__":
    unittest.main()
