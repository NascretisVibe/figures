"""Unit tests for Storage Room, multi-instance IPC, DeepSeek native tool loop, mid-turn vision, and full-access guards."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.request

from companion.agent_tools import _resolve_safe_path, execute_agent_tool, get_gemini_tool_declarations
from companion.brain import ask_companion, format_app_state
from companion.server import CompanionIPCServer
from companion.storage_room import (
    discover_mounted_drives,
    ensure_storage_room,
    get_companion_download_dir,
    is_full_access_enabled,
    read_system_map_markdown,
)
from shared.ai_lab.providers import (
    _gemini_decls_to_openai_tools,
    openai_compatible_agent_turn,
)


class TestStorageAndAgentLoops(unittest.TestCase):
    def test_storage_room_and_drive_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            st_root = Path(tmp) / "big_drive" / "Figures_Storage"
            cfg = {"companion_storage_room_dir": str(st_root)}
            paths = ensure_storage_room("firefox", config=cfg)
            self.assertTrue(paths["root"].is_dir())
            self.assertTrue(paths["shared"].is_dir())
            self.assertTrue(paths["downloads_dir"].is_dir())
            self.assertEqual(get_companion_download_dir("firefox", config=cfg), paths["downloads_dir"])
            paths["system_map_md"].write_text("# Map\n- firefox\n- gimp\n", encoding="utf-8")
            self.assertIn("firefox", read_system_map_markdown(config=cfg))
            self.assertTrue(is_full_access_enabled({"companion_full_access_mode": True}))
            self.assertFalse(is_full_access_enabled({"companion_full_access_mode": False}))

        fake_df = (
            "Filesystem Type 1B-blocks Used Available Use% Mounted on\n"
            "tmpfs tmpfs 1000 0 1000 0% /tmp\n"
            "/dev/sda2 btrfs 100000000000 50000000000 50000000000 50% /\n"
            "/dev/sda2 btrfs 100000000000 50000000000 50000000000 50% /home\n"
            "/dev/sdb1 ext4 800000000000 700000000000 100000000000 88% /mnt/data\n"
        )
        drives = discover_mounted_drives(
            runner=lambda _cmd, **_kw: SimpleNamespace(returncode=0, stdout=fake_df)
        )
        mounts = [d["mount"] for d in drives]
        self.assertIn("/", mounts)
        self.assertIn("/mnt/data", mounts)
        self.assertNotIn("/tmp", mounts)
        self.assertNotIn("/home", mounts)

    def test_resolve_safe_path_storage_room_and_full_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            rooms = Path(tmp) / "rooms"
            st_root = Path(tmp) / "storage"
            other = Path(tmp) / "outside_file.txt"
            repo.mkdir()
            rooms.mkdir()
            st_root.mkdir()
            other.write_text("hi", encoding="utf-8")

            # Storage room allowed even without full_access
            p_ok, err = _resolve_safe_path(
                str(st_root / "note.txt"),
                "firefox",
                repo_root=repo,
                rooms_dir=rooms,
                write=True,
                config={"companion_storage_room_dir": str(st_root), "companion_full_access_mode": False},
            )
            self.assertIsNotNone(p_ok)
            self.assertIsNone(err)

            # Outside path blocked without full_access
            p_blk, err_blk = _resolve_safe_path(
                str(other),
                "firefox",
                repo_root=repo,
                rooms_dir=rooms,
                write=False,
                config={"companion_storage_room_dir": str(st_root), "companion_full_access_mode": False},
            )
            self.assertIsNone(p_blk)
            self.assertIn("outside", err_blk)

            # Outside path allowed WITH full_access
            p_full, err_full = _resolve_safe_path(
                str(other),
                "firefox",
                repo_root=repo,
                rooms_dir=rooms,
                write=False,
                config={"companion_storage_room_dir": str(st_root), "companion_full_access_mode": True},
            )
            self.assertEqual(p_full, other.resolve())
            self.assertIsNone(err_full)

            # Secrets STILL blocked even WITH full_access
            ssh_p, ssh_err = _resolve_safe_path(
                str(Path.home() / ".ssh" / "id_rsa"),
                "firefox",
                repo_root=repo,
                rooms_dir=rooms,
                write=False,
                config={"companion_full_access_mode": True},
            )
            self.assertIsNone(ssh_p)
            self.assertIsNotNone(ssh_err)

    def test_ipc_multi_instance_isolation_and_action_results(self):
        srv = CompanionIPCServer(host="127.0.0.1", port=0)
        port = srv.start()
        try:
            q_a = srv.queue_bridge_action("firefox", "capture_screenshot", instance_id="ff_dev_1")
            q_b = srv.queue_bridge_action("firefox", "reload_tab", instance_id="ff_rel_2")
            q_all = srv.queue_bridge_action("firefox", "mute_audible_tabs", instance_id="")
            self.assertTrue(q_a["action_id"])
            self.assertTrue(q_b["action_id"])

            # Release instance consumes ONLY its targeted action + broadcast
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/pending-actions?app=firefox&instance_id=ff_rel_2&consume=1",
                timeout=3,
            ) as resp:
                rel_data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(
                {a["action"] for a in rel_data["actions"]},
                {"reload_tab", "mute_audible_tabs"},
            )

            # Dev instance still receives its targeted screenshot action untouched
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/pending-actions?app=firefox&instance_id=ff_dev_1&consume=1",
                timeout=3,
            ) as resp:
                dev_data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual([a["action"] for a in dev_data["actions"]], ["capture_screenshot"])
            self.assertNotEqual(q_all["action_id"], q_a["action_id"])

            # Synchronous /action-result wakeup
            def _post_later():
                time.sleep(0.15)
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/action-result",
                    data=json.dumps(
                        {"action_id": q_a["action_id"], "ok": True, "result": {"url": "https://example.org"}}
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                urllib.request.urlopen(req, timeout=3).close()

            t = threading.Thread(target=_post_later, daemon=True)
            t.start()
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/action-result?action_id={q_a['action_id']}&wait_s=3.0",
                timeout=5,
            ) as resp:
                r_data = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(r_data["found"])
            self.assertTrue(r_data["result"]["ok"])
            self.assertEqual(r_data["result"]["result"]["url"], "https://example.org")
        finally:
            srv.stop()

    def test_deepseek_openai_tool_loop_and_mid_turn_screenshot(self):
        decls = [
            {
                "name": "take_shot",
                "description": "Capture tab screenshot",
                "parameters": {"type": "OBJECT", "properties": {"id": {"type": "STRING"}}},
            }
        ]
        oai_tools = _gemini_decls_to_openai_tools(decls)
        self.assertEqual(oai_tools[0]["function"]["parameters"]["type"], "object")
        self.assertEqual(oai_tools[0]["function"]["parameters"]["properties"]["id"]["type"], "string")

        calls_seen = []

        def _fake_http(_url, method="POST", payload=None, headers=None, timeout=60):
            calls_seen.append(payload)
            if len(calls_seen) == 1:
                return {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "tc_1",
                                        "type": "function",
                                        "function": {"name": "take_shot", "arguments": '{"id":"dev1"}'},
                                    }
                                ],
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
                }
            return {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": '{"mood":"happy","text":"Saw the icon!"}',
                        }
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28},
            }

        with patch("shared.ai_lab.providers._http_json", side_effect=_fake_http):
            res = openai_compatible_agent_turn(
                provider="deepseek",
                api_key="fake-key",
                model="deepseek-flash",
                system_prompt="You are Kit.",
                user_prompt="Look at the page.",
                tool_declarations=decls,
                tool_executor=lambda _n, _a: {
                    "ok": True,
                    "_attach_image_b64": "ZmFrZQ==",
                    "_attach_image_mime": "image/jpeg",
                },
            )
        self.assertIn("Saw the icon!", res["text"])
        self.assertEqual(len(res["tool_calls"]), 1)
        # Second request must carry stripped tool JSON + injected image_url block
        second_msgs = calls_seen[1]["messages"]
        tool_msg = next(m for m in second_msgs if m["role"] == "tool")
        self.assertNotIn("_attach_image_b64", tool_msg["content"])
        img_user_msg = second_msgs[-1]
        self.assertEqual(img_user_msg["role"], "user")
        self.assertEqual(img_user_msg["content"][0]["type"], "image_url")
        self.assertTrue(img_user_msg["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,"))

    def test_brain_routes_deepseek_to_tool_loop_and_formats_assets(self):
        ff_txt = format_app_state(
            {
                "app": "firefox",
                "instance_id": "ff_dev_1",
                "instance_label": "Firefox Dev Edition",
                "browser_edition": "dev_edition",
                "visual_mode": True,
                "allow_ui_actions": True,
                "tab_count": 4,
                "instances": [
                    {"instance_id": "ff_dev_1", "instance_label": "Firefox Dev Edition", "tab_count": 4},
                    {"instance_id": "ff_rel_2", "instance_label": "Firefox Release", "tab_count": 9},
                ],
                "page_assets": {
                    "images": [{"src": "https://example.org/logo.png", "alt": "Logo", "w": 128, "h": 128}],
                    "icons": ["https://example.org/favicon.ico"],
                    "svg_count": 3,
                    "media": [],
                    "downloadable_links": [],
                },
            },
            app_id="firefox",
        )
        self.assertIn("Firefox Dev Edition", ff_txt)
        self.assertIn("Connected Firefox Instances:", ff_txt)
        self.assertIn("Page Assets: images=1, icons=1, svgs=3", ff_txt)
        self.assertIn("logo.png", ff_txt)

        captured = {}

        def _fake_loop(**kwargs):
            captured.update(kwargs)
            return {"text": '{"mood":"happy","text":"Tool loop ran!"}', "tool_calls": []}

        with tempfile.TemporaryDirectory() as tmp:
            ask_companion(
                user_message="List downloads",
                app_id="pepako_puppet",
                use_orchestrator=False,
                allow_agent_tools=True,
                config={
                    "companion_provider": "deepseek",
                    "companion_general_model": "deepseek-flash",
                    "api_keys": {"deepseek": "fake-key"},
                },
                rooms_dir=Path(tmp) / "rooms",
                agent_loop_fn=_fake_loop,
            )
        self.assertEqual(captured.get("model"), "deepseek-flash")
        self.assertTrue(any(d["name"] == "storage_room_tool" for d in captured.get("tool_declarations", [])))

    def test_storage_room_tool_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            st_root = Path(tmp) / "st"
            rooms = Path(tmp) / "rooms"
            fake_cfg = {"companion_storage_room_dir": str(st_root)}
            with patch("companion.agent_tools._safe_load_config", return_value=fake_cfg):
                info = execute_agent_tool("storage_room_tool", {"action": "info"}, app_id="pepako_puppet", rooms_dir=rooms)
                self.assertTrue(info["ok"])
                self.assertIn("pepako_puppet", info["companion_downloads_dir"])
                self.assertIn("allowed_paths", info)
                decls = get_gemini_tool_declarations("pepako_puppet")
                self.assertTrue(any(d["name"] == "storage_room_tool" for d in decls))

    def test_per_companion_allowed_paths_folder_and_file(self):
        from companion.rooms import ensure_room, load_room_privacy, save_room_privacy

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            rooms = Path(tmp) / "rooms"
            st_root = Path(tmp) / "storage"
            extra_drive = Path(tmp) / "drive_b" / "web_refs"
            single_file = Path(tmp) / "drive_c" / "bookmarks_export.txt"
            secret_file = extra_drive / "logins.json"
            repo.mkdir()
            rooms.mkdir()
            st_root.mkdir()
            extra_drive.mkdir(parents=True)
            single_file.parent.mkdir(parents=True)
            (extra_drive / "notes.md").write_text("ref", encoding="utf-8")
            single_file.write_text("exported", encoding="utf-8")
            secret_file.write_text("nope", encoding="utf-8")

            ensure_room("firefox", rooms_dir=rooms)
            priv = load_room_privacy("firefox", rooms_dir=rooms)
            priv["allowed_paths"] = [str(extra_drive), str(single_file)]
            save_room_privacy("firefox", priv, rooms_dir=rooms)

            cfg = {"companion_storage_room_dir": str(st_root), "companion_full_access_mode": False}
            ok_dir, err_dir = _resolve_safe_path(
                str(extra_drive / "notes.md"), "firefox", repo_root=repo, rooms_dir=rooms, write=False, config=cfg
            )
            self.assertEqual(ok_dir, (extra_drive / "notes.md").resolve())
            self.assertIsNone(err_dir)

            ok_file, err_file = _resolve_safe_path(
                str(single_file), "firefox", repo_root=repo, rooms_dir=rooms, write=False, config=cfg
            )
            self.assertEqual(ok_file, single_file.resolve())
            self.assertIsNone(err_file)

            # Sensitive browser files stay blocked even inside an explicitly granted folder
            blk_login, err_login = _resolve_safe_path(
                str(secret_file), "firefox", repo_root=repo, rooms_dir=rooms, write=False, config=cfg
            )
            self.assertIsNone(blk_login)
            self.assertIsNotNone(err_login)

            # Another room does NOT inherit firefox's extra allowed paths
            blk_other, _ = _resolve_safe_path(
                str(single_file), "krita", repo_root=repo, rooms_dir=rooms, write=False, config=cfg
            )
            self.assertIsNone(blk_other)


if __name__ == "__main__":
    unittest.main()
