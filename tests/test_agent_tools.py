"""Unit tests for guarded local agent tools and Gemini native function-calling loop."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SHARED_DIR = REPO_ROOT / "shared"
for p in (str(REPO_ROOT), str(SHARED_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from ai_lab.providers import gemini_agent_turn  # noqa: E402
from companion.agent_tools import execute_agent_tool, get_gemini_tool_declarations  # noqa: E402
from companion.brain import ask_companion  # noqa: E402


class TestAgentToolsAndSecurity(unittest.TestCase):
    def test_kami_repo_tools_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            rooms = Path(tmp) / "rooms"
            root.mkdir()
            rooms.mkdir()
            (root / "hello.py").write_text("GREETING = 'old'\nCOUNT = 1\n", encoding="utf-8")

            ls_res = execute_agent_tool("list_files", {"path": "."}, "pepako_puppet", repo_root=root, rooms_dir=rooms)
            self.assertTrue(ls_res["ok"])
            self.assertIn("hello.py", ls_res["entries"])

            sc_res = execute_agent_tool("search_code", {"query": "GREETING"}, "pepako_puppet", repo_root=root, rooms_dir=rooms)
            self.assertTrue(sc_res["ok"])
            self.assertEqual(sc_res["count"], 1)

            rd_res = execute_agent_tool("read_file", {"path": "hello.py", "start_line": 1, "end_line": 5}, "pepako_puppet", repo_root=root, rooms_dir=rooms)
            self.assertTrue(rd_res["ok"])
            self.assertIn("1: GREETING = 'old'", rd_res["content"])

            ed_res = execute_agent_tool(
                "edit_file",
                {"path": "hello.py", "target": "'old'", "replacement": "'new'"},
                "pepako_puppet",
                repo_root=root,
                rooms_dir=rooms,
            )
            self.assertTrue(ed_res["ok"])
            self.assertIn("GREETING = 'new'", (root / "hello.py").read_text(encoding="utf-8"))

            wr_res = execute_agent_tool(
                "write_file",
                {"path": "note.txt", "content": "ok"},
                "pepako_puppet",
                repo_root=root,
                rooms_dir=rooms,
            )
            self.assertTrue(wr_res["ok"])
            self.assertEqual((root / "note.txt").read_text(encoding="utf-8"), "ok")

            sh_res = execute_agent_tool(
                "run_shell",
                {"command": "python3 -m py_compile hello.py"},
                "pepako_puppet",
                repo_root=root,
                rooms_dir=rooms,
            )
            self.assertTrue(sh_res["ok"])

    def test_security_guardrails_and_cachyos_readonly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            rooms = Path(tmp) / "rooms"
            root.mkdir()
            rooms.mkdir()
            (root / "config.json").write_text('{"api_keys":{"gemini":"secret"}}', encoding="utf-8")
            (root / ".git").mkdir()
            (root / ".git" / "config").write_text("git", encoding="utf-8")
            (root / "safe.py").write_text("x = 1\n", encoding="utf-8")

            # Block secrets, .git, outside paths, sudo, rm -rf /
            self.assertFalse(execute_agent_tool("read_file", {"path": "config.json"}, "pepako_puppet", repo_root=root, rooms_dir=rooms)["ok"])
            self.assertFalse(execute_agent_tool("read_file", {"path": ".git/config"}, "pepako_puppet", repo_root=root, rooms_dir=rooms)["ok"])
            self.assertFalse(execute_agent_tool("read_file", {"path": "/etc/passwd"}, "pepako_puppet", repo_root=root, rooms_dir=rooms)["ok"])
            self.assertFalse(execute_agent_tool("run_shell", {"command": "sudo ls"}, "pepako_puppet", repo_root=root, rooms_dir=rooms)["ok"])
            self.assertFalse(execute_agent_tool("run_shell", {"command": "rm -rf /"}, "pepako_puppet", repo_root=root, rooms_dir=rooms)["ok"])
            self.assertFalse(execute_agent_tool("run_shell", {"command": "cat ~/.config/ai_gimp_addons/config.json"}, "pepako_puppet", repo_root=root, rooms_dir=rooms)["ok"])

            # CachyOS-tan is strictly read-only
            c_names = {t["name"] for t in get_gemini_tool_declarations("cachyos")}
            self.assertTrue({"list_files", "read_file", "run_shell", "storage_room_tool"}.issubset(c_names))
            self.assertTrue(c_names.isdisjoint({"edit_file", "write_file", "git_checkpoint", "search_code"}))
            self.assertFalse(execute_agent_tool("edit_file", {"path": "safe.py", "target": "1", "replacement": "2"}, "cachyos", repo_root=root, rooms_dir=rooms)["ok"])
            self.assertFalse(execute_agent_tool("run_shell", {"command": "ls; whoami"}, "cachyos", repo_root=root, rooms_dir=rooms)["ok"])
            self.assertFalse(execute_agent_tool("run_shell", {"command": "pacman -Syu"}, "cachyos", repo_root=root, rooms_dir=rooms)["ok"])
            self.assertTrue(execute_agent_tool("run_shell", {"command": "uname -s"}, "cachyos", repo_root=root, rooms_dir=rooms)["ok"])


class TestGeminiAgentLoopAndBrain(unittest.TestCase):
    def test_gemini_agent_turn_preserves_thought_signature_and_calls_tools(self):
        seen_payloads = []
        responses = [
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "functionCall": {"name": "read_file", "args": {"path": "foo.py"}},
                                    "thoughtSignature": "sig-abc-123",
                                }
                            ]
                        }
                    }
                ]
            },
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": '{"mood":"happy","text":"Done!","memory_note":"","actions":[]}'}]
                        }
                    }
                ]
            },
        ]

        def fake_http(_url, method="GET", payload=None, headers=None, timeout=45):
            seen_payloads.append(json.loads(json.dumps(payload)))
            return responses.pop(0)

        with patch("ai_lab.providers._http_json", side_effect=fake_http):
            res = gemini_agent_turn(
                api_key="fake",
                model="gemini-4-neon",
                system_prompt="sys",
                user_prompt="check foo",
                tool_declarations=get_gemini_tool_declarations("pepako_puppet"),
                tool_executor=lambda n, a: {"ok": True, "content": "1: print('hi')"},
                max_steps=4,
            )

        self.assertEqual(len(res["tool_calls"]), 1)
        self.assertEqual(res["tool_calls"][0]["name"], "read_file")
        self.assertTrue(res["tool_calls"][0]["ok"])
        # Second request must carry the raw model part including thoughtSignature!
        second_contents = seen_payloads[1]["contents"]
        self.assertEqual(second_contents[1]["parts"][0].get("thoughtSignature"), "sig-abc-123")
        self.assertEqual(second_contents[2]["parts"][0]["functionResponse"]["name"], "read_file")

    def test_ask_companion_dispatches_agent_loop_for_kami(self):
        captured = {}

        def fake_loop(**kwargs):
            captured["decl_names"] = [d["name"] for d in kwargs["tool_declarations"]]
            return {
                "text": '{"mood":"happy","text":"Fixed!","memory_note":"","actions":[]}',
                "tool_calls": [{"name": "edit_file", "args": {"path": "companion/app.py"}, "ok": True}],
                "latency_ms": 42,
            }

        with tempfile.TemporaryDirectory() as tmp:
            res = ask_companion(
                "fix the bug",
                "pepako_puppet",
                {"api_keys": {"gemini": "fake"}},
                rooms_dir=Path(tmp) / "rooms",
                agent_loop_fn=fake_loop,
            )
        self.assertIn("edit_file", captured["decl_names"])
        self.assertEqual(len(res["meta"]["tool_calls"]), 1)
        self.assertEqual(res["text"], "Fixed!")


if __name__ == "__main__":
    unittest.main()
