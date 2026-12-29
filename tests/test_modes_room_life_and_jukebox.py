"""Clean-core tests for watcher MCP guard, custom modes, room awareness, jukebox & room_life doodles."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.agent_tools import execute_agent_tool, get_gemini_tool_declarations  # noqa: E402
from companion.audio import RoomJukebox, default_radio_for_app, discover_local_music_files  # noqa: E402
from companion.brain import ask_companion  # noqa: E402
from companion.decor import (  # noqa: E402
    bind_custom_furniture_action,
    format_room_context_snippet,
    list_custom_furniture,
)
from companion.modes import (  # noqa: E402
    delete_room_mode,
    list_effective_modes,
    load_room_modes,
    resolve_effective_mode,
    save_room_mode,
)
from companion.room_life import (  # noqa: E402
    generate_companion_doodle_svg,
    list_room_doodles,
    load_room_life,
    simulate_offscreen_activity,
)
from companion.rooms import load_room_decor, save_room_decor  # noqa: E402
from companion.watcher import AppAutoLinker, detect_running_companion_apps, scan_running_processes  # noqa: E402


class TestWatcherMcpGuard(unittest.TestCase):
    def test_mcp_bridge_and_server_helpers_never_match_gui_apps(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc_root = Path(tmp)
            cases = [
                (10, "python", "/home/u/.cache/uv/bin/python\x00/home/u/.cache/uv/bin/blender-mcp\x00--transport\x00stdio\x00"),
                (11, "figures-blender", "/bin/bash\x00/home/u/.local/bin/figures-blender-bridge\x00"),
                (12, "godot-mcp", "/usr/bin/godot-mcp\x00"),
                (13, "copilot-languag", "/opt/copilot/copilot-language-server\x00"),
                (14, "blender", "/usr/bin/blender\x00"),
                (15, "blender-4.3", "/opt/blender/blender-4.3\x00"),
                (16, "steam", "/usr/bin/steam\x00"),
                (17, "github-copilot", "/opt/GitHub-Copilot\x00"),
            ]
            for pid, comm, cmd in cases:
                d = proc_root / str(pid)
                d.mkdir()
                (d / "comm").write_text(comm + "\n", encoding="utf-8")
                (d / "cmdline").write_bytes(cmd.encode("utf-8"))

            entries = scan_running_processes(proc_root=proc_root, exclude_pids={999})
            running = detect_running_companion_apps(
                available_app_ids=["blender", "godot", "github_copilot", "steam"],
                proc_entries=entries,
            )
            self.assertEqual(running["blender"], [14, 15])
            self.assertNotIn("godot", running)
            self.assertEqual(running["steam"], [16])
            self.assertEqual(running["github_copilot"], [17])

    def test_steam_in_background_apps_does_not_hijack_kami_startup(self):
        res = AppAutoLinker().poll(
            available_app_ids=["pepako_puppet", "steam", "firefox"],
            current_app_id="pepako_puppet",
            proc_entries=[(200, "steam", "/usr/bin/steam")],
            force_link=False,
            active_app_id=None,
            follow_focus=True,
            autostart_kami=True,
            background_apps=("firefox", "antigravity_tan", "steam"),
        )
        self.assertEqual(res["event"], "autostart_kami_idle")
        self.assertIsNone(res["switch_to"])


class TestModesRoomAwarenessJukeboxAndDoodles(unittest.TestCase):
    def test_custom_modes_crud_flavors_and_brain_rag(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            # Core modes receive per-companion flavor text
            g_steam = resolve_effective_mode("steam", "guide", rooms_dir=rdir)
            self.assertIn("parcel", g_steam["prompt"].lower())
            self.assertTrue(g_steam["use_rag"])
            # Signature modes are listed & resolved
            eff = list_effective_modes("steam", rooms_dir=rdir)
            eff_ids = {m["mode_id"] for m in eff}
            for want in ("backlog_coach", "portproton_ops", "deck_desktop", "peggle_coop"):
                self.assertIn(want, eff_ids)
                self.assertTrue(resolve_effective_mode("steam", want, rooms_dir=rdir)["is_custom"])
            # Core mode ID protection
            bad = save_room_mode("steam", "guide", "Fake Guide", "Nope", rooms_dir=rdir)
            self.assertFalse(bad["ok"])
            # Save, list, resolve, delete custom mode
            saved = save_room_mode(
                "steam", "cozy_lab", "Cozy Lab", "Give warm bite-sized troubleshooting tips.", use_rag=True, rooms_dir=rdir
            )
            self.assertTrue(saved["ok"])
            self.assertEqual(len(load_room_modes("steam", rooms_dir=rdir)), 1)
            resolved = resolve_effective_mode("steam", "cozy_lab", rooms_dir=rdir)
            self.assertTrue(resolved["is_custom"])
            self.assertTrue(resolved["use_rag"])
            self.assertEqual(resolved["label"], "Cozy Lab")

            captured = {}

            def _fake_chat(**kwargs):
                captured.update(kwargs)
                return {
                    "text": json.dumps(
                        {"mood": "happy", "text": "Ready!", "memory_note": "", "persona_note": "", "choices": []}
                    ),
                    "latency_ms": 1,
                }

            ask_companion(
                "How do I enable Wayland?",
                app_id="steam",
                config={"companion_provider": "gemini", "gemini_api_key": "fake"},
                mode_id="cozy_lab",
                rooms_dir=rdir,
                chat_fn=_fake_chat,
            )
            self.assertIn("warm bite-sized troubleshooting tips", captured["system_prompt"])
            self.assertIn("Scoped Reference", captured["user_prompt"])

            self.assertTrue(delete_room_mode("steam", "cozy_lab", rooms_dir=rdir))
            self.assertEqual(load_room_modes("steam", rooms_dir=rdir), [])

    def test_room_awareness_action_binding_and_redecorate_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            decor = load_room_decor("gimp", rooms_dir=rdir)
            decor["room_mode_enabled"] = True
            decor["room_back_decor"] = ["desk_lamp", "custom_neon_sign"]
            save_room_decor("gimp", decor, rooms_dir=rdir)

            res = bind_custom_furniture_action(
                "gimp",
                "custom_neon_sign",
                {"kind": "open_url", "target": "https://example.com", "label": "Open Ref"},
                rooms_dir=rdir,
            )
            self.assertTrue(res["ok"])
            bad = bind_custom_furniture_action(
                "gimp",
                "custom_neon_sign",
                {"kind": "open_url", "target": "javascript:alert(1)"},
                rooms_dir=rdir,
            )
            self.assertFalse(bad["ok"])

            customs = list_custom_furniture("gimp", rooms_dir=rdir)
            self.assertEqual(customs[0]["action"]["kind"], "open_url")
            snip = format_room_context_snippet("gimp", decor, rooms_dir=rdir)
            self.assertIn("Room=ON", snip)
            self.assertIn("★⚡", snip)

            decl_names = {d["name"] for d in get_gemini_tool_declarations("gimp")}
            self.assertIn("redecorate_room", decl_names)
            insp = execute_agent_tool("redecorate_room", {"action": "inspect"}, app_id="gimp", rooms_dir=rdir)
            self.assertTrue(insp["ok"])
            upd = execute_agent_tool(
                "redecorate_room", {"action": "set_style", "value": "blueprint"}, app_id="gimp", rooms_dir=rdir
            )
            self.assertTrue(upd["ok"])
            self.assertEqual(upd["furniture_style"], "blueprint")
            placed = execute_agent_tool(
                "redecorate_room", {"action": "place", "value": "easel"}, app_id="gimp", rooms_dir=rdir
            )
            self.assertTrue(placed["ok"])
            self.assertIn("easel", placed["fore_props"])

    def test_jukebox_local_discovery_and_radio_station_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            mdir = rdir / "steam" / "music"
            mdir.mkdir(parents=True)
            (mdir / "theme.ogg").write_bytes(b"fake")
            (mdir / "notes.txt").write_text("ignore", encoding="utf-8")
            tracks = discover_local_music_files("steam", rooms_dir=rdir)
            self.assertEqual([t.name for t in tracks], ["theme.ogg"])
            self.assertEqual(default_radio_for_app("steam"), "fluid")

            jb = RoomJukebox(cache_dir=Path(tmp) / "cache")
            jb._mpv = "/usr/bin/mpv"
            with patch("companion.audio.subprocess.Popen") as popen:
                popen.return_value.poll.return_value = None
                ok, msg = jb.toggle("steam", source="radio", station="auto", rooms_dir=rdir)
                self.assertTrue(ok)
                self.assertIn("Fluid", msg)
                cmd = popen.call_args[0][0]
                self.assertEqual(cmd[:3], ["/usr/bin/mpv", "--no-video", "--really-quiet"])
                self.assertTrue(cmd[3].startswith("https://"))
                jb.stop()

    def test_room_life_simulation_and_svg_doodle_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            # First visit records timestamp quietly
            r0 = simulate_offscreen_activity("steam", rooms_dir=rdir, now=1000.0)
            self.assertEqual(r0["events"], [])
            self.assertEqual(r0["whisper"], "")
            # Short absence (<20 min) stays quiet
            r1 = simulate_offscreen_activity("steam", rooms_dir=rdir, now=1500.0)
            self.assertEqual(r1["events"], [])
            # 30-min absence logs activity without doodle
            r2 = simulate_offscreen_activity("steam", rooms_dir=rdir, now=3300.0)
            self.assertTrue(r2["events"])
            self.assertIsNone(r2["doodle"])
            # 2-hour absence logs activity AND sketches a valid SVG doodle
            r3 = simulate_offscreen_activity("steam", rooms_dir=rdir, now=10500.0)
            self.assertIsNotNone(r3["doodle"])
            svg_path = Path(r3["doodle"]["path"])
            self.assertTrue(svg_path.is_file())
            ET.parse(svg_path)  # valid XML!

            # Enforce 20-file cap
            for i in range(25):
                generate_companion_doodle_svg("steam", seed=i, rooms_dir=rdir)
            self.assertLessEqual(len(list_room_doodles("steam", rooms_dir=rdir)), 20)
            self.assertGreaterEqual(load_room_life("steam", rooms_dir=rdir)["doodle_count"], 26)


if __name__ == "__main__":
    unittest.main()
