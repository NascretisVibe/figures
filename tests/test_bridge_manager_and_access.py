"""Clean-repo-safe tests for per-bridge access levels, dispatch IPC, diagnostics & agent tool gating."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED = REPO_ROOT / "shared"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

from companion.agent_tools import execute_agent_tool, get_gemini_tool_declarations  # noqa: E402
from companion.bridge_setup import (  # noqa: E402
    BRIDGE_ACCESS_LEVELS,
    check_bridge_action_allowed,
    dispatch_bridge_action,
    get_bridge_access_level,
    inspect_bridge_setup,
    list_all_bridge_setups,
    set_bridge_access_level,
)
from companion.server import CompanionIPCServer  # noqa: E402


class TestBridgeAccessAndManager(unittest.TestCase):
    def test_access_level_persistence_and_checks(self):
        self.assertEqual(BRIDGE_ACCESS_LEVELS, ("off", "read_only", "assisted", "user_mode"))
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            # Default is read_only
            self.assertEqual(get_bridge_access_level("krita", rooms_dir=rooms_dir), "read_only")
            ok_ro, _ = check_bridge_action_allowed("krita", "read_only", rooms_dir=rooms_dir)
            ok_as, err_as = check_bridge_action_allowed("krita", "assisted", rooms_dir=rooms_dir)
            self.assertTrue(ok_ro)
            self.assertFalse(ok_as)
            self.assertIn("Assisted", err_as)

            self.assertEqual(set_bridge_access_level("krita", "user_mode", rooms_dir=rooms_dir), "user_mode")
            self.assertEqual(get_bridge_access_level("krita", rooms_dir=rooms_dir), "user_mode")
            self.assertTrue(check_bridge_action_allowed("krita", "user_mode", rooms_dir=rooms_dir)[0])

            # Invalid level normalizes safely to read_only
            self.assertEqual(set_bridge_access_level("krita", "bogus", rooms_dir=rooms_dir), "read_only")
            set_bridge_access_level("krita", "off", rooms_dir=rooms_dir)
            self.assertFalse(check_bridge_action_allowed("krita", "read_only", rooms_dir=rooms_dir)[0])

    def test_dispatch_bridge_action_success_and_timeout(self):
        srv = CompanionIPCServer(host="127.0.0.1", port=0)
        port = srv.start()
        try:
            def _worker():
                import time

                for _ in range(30):
                    acts = srv.pop_bridge_actions("krita", consume=True)
                    if acts:
                        srv.record_action_result(acts[0]["action_id"], {"ok": True, "layer_count": 4})
                        return
                    time.sleep(0.03)

            t = threading.Thread(target=_worker, daemon=True)
            t.start()
            res = dispatch_bridge_action("krita", "get_document_tree", wait_for_result=True, timeout_s=2.0, port=port)
            t.join(timeout=2.0)
            self.assertTrue(res["ok"])
            self.assertEqual(res["layer_count"], 4)

            timeout_res = dispatch_bridge_action(
                "krita", "get_document_tree", wait_for_result=True, timeout_s=0.25, port=port
            )
            self.assertFalse(timeout_res["ok"])
            self.assertIn("timed out", timeout_res["error"].lower())
        finally:
            srv.stop()

    def test_inspect_and_list_all_bridge_setups_includes_cachyos(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            rooms_dir = Path(tmp) / "rooms"
            fake_home.mkdir()
            # GIMP plug-in detection
            gimp_dir = fake_home / ".config" / "GIMP" / "3.2" / "plug-ins" / "ai-lab-wilber"
            gimp_dir.mkdir(parents=True)
            gimp_info = inspect_bridge_setup("gimp", home=fake_home, rooms_dir=rooms_dir)
            self.assertEqual(gimp_info["status"], "installed")
            self.assertIn("Wilber", gimp_info["diagnostic"])

            # Audacity cfg diagnostic
            aud_cfg = fake_home / ".config" / "audacity" / "audacity.cfg"
            aud_cfg.parent.mkdir(parents=True)
            aud_cfg.write_text("[Module]\nmod-script-pipe=1\n", encoding="utf-8")
            aud_info = inspect_bridge_setup("audacity", home=fake_home, rooms_dir=rooms_dir)
            self.assertIn("enabled", aud_info["diagnostic"])

            all_items = list_all_bridge_setups(home=fake_home, rooms_dir=rooms_dir)
            ids = [x["app_id"] for x in all_items]
            self.assertIn("cachyos", ids)
            for item in all_items:
                self.assertIn("access_level", item)
                self.assertIn("diagnostic", item)
                self.assertIn("can_watch", item)

    def test_app_bridge_action_gating_and_cachyos_os_plan_event(self):
        events = []
        srv = CompanionIPCServer(host="127.0.0.1", port=0, on_event=events.append)
        port = srv.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                rooms_dir = Path(tmp) / "rooms"
                storage_dir = Path(tmp) / "storage"
                storage_dir.mkdir()
                fake_cfg = {"companion_port": port, "companion_storage_room_dir": str(storage_dir)}

                # Tool declared for bridged apps
                for aid in ("krita", "inkscape", "audacity", "cachyos", "kde_konqi"):
                    names = [d["name"] for d in get_gemini_tool_declarations(aid)]
                    self.assertIn("app_bridge_action", names)

                with mock.patch("companion.agent_tools._safe_load_config", return_value=fake_cfg), mock.patch.dict(
                    os.environ, {"FIGURES_PORT": str(port)}
                ):
                    # Off blocks read_only
                    set_bridge_access_level("krita", "off", rooms_dir=rooms_dir)
                    blocked_off = execute_agent_tool(
                        "app_bridge_action",
                        {"action": "get_document_tree"},
                        app_id="krita",
                        rooms_dir=rooms_dir,
                    )
                    self.assertFalse(blocked_off["ok"])
                    self.assertIn("Off", blocked_off["error"])

                    # Read-only blocks assisted & user_mode
                    set_bridge_access_level("krita", "read_only", rooms_dir=rooms_dir)
                    blocked_as = execute_agent_tool(
                        "app_bridge_action",
                        {"action": "add_paint_layer", "params": {"layer_name": "Lineart"}},
                        app_id="krita",
                        rooms_dir=rooms_dir,
                    )
                    self.assertFalse(blocked_as["ok"])
                    self.assertEqual(blocked_as["required_level"], "assisted")

                    # User mode still blocks forbidden paths & outside allowed folders
                    set_bridge_access_level("krita", "user_mode", rooms_dir=rooms_dir)
                    blocked_ssh = execute_agent_tool(
                        "app_bridge_action",
                        {"action": "save_copy", "params": {"save_path": str(Path.home() / ".ssh" / "evil.kra")}},
                        app_id="krita",
                        rooms_dir=rooms_dir,
                    )
                    self.assertFalse(blocked_ssh["ok"])
                    self.assertIn("blocked", blocked_ssh["error"].lower())

                    outside_p = Path(tmp) / "outside.kra"
                    blocked_out = execute_agent_tool(
                        "app_bridge_action",
                        {"action": "save_copy", "params": {"save_path": str(outside_p)}},
                        app_id="krita",
                        rooms_dir=rooms_dir,
                    )
                    self.assertFalse(blocked_out["ok"])
                    self.assertIn("outside allowed", blocked_out["error"].lower())

                    # CachyOS propose_os_plan NEVER executes commands — emits os_action_request
                    set_bridge_access_level("cachyos", "assisted", rooms_dir=rooms_dir)
                    sentinel = Path(tmp) / "should_not_exist.txt"
                    plan_res = execute_agent_tool(
                        "app_bridge_action",
                        {
                            "action": "propose_os_plan",
                            "params": {
                                "summary": "Update package cache",
                                "commands": [f"touch {sentinel}", "sudo pacman -Syu"],
                            },
                        },
                        app_id="cachyos",
                        rooms_dir=rooms_dir,
                    )
                    self.assertTrue(plan_res["ok"])
                    self.assertFalse(plan_res["executed"])
                    self.assertTrue(plan_res["needs_elevation"])
                    self.assertFalse(sentinel.exists())
                    self.assertEqual(len(events), 1)
                    self.assertEqual(events[0]["event"], "os_action_request")
                    self.assertEqual(events[0]["app"], "cachyos")
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main()
