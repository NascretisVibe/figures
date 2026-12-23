"""Milestone 1 tests: config resolver, extension quarantine/safe-mode, Stop/Choices/Rewind/Rollback, and clean split."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED = REPO_ROOT / "shared"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

from ai_lab.config import resolve_figures_config_dir  # noqa: E402
from companion.agent_tools import execute_agent_tool, rollback_edit_snapshots  # noqa: E402
from companion.brain import ask_companion, sanitize_companion_choices  # noqa: E402
from companion.extensions import (  # noqa: E402
    CORE_API_VERSION,
    approve_extension_for_core,
    check_extension_compatibility,
    discover_extensions,
    scaffold_extension,
)
from companion.history import (  # noqa: E402
    append_chat_turn,
    has_chat_rollforward,
    load_recent_chat,
    restore_chat_rewind_backup,
    rewind_chat_history,
    rollforward_chat_history,
)
from companion.pack_manager import export_clean_figures_repo, export_companion_pack  # noqa: E402


class TestConfigAndExtensions(unittest.TestCase):
    def test_resolve_figures_config_dir_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_dir = root / "custom_env"
            fake_home = root / "home"
            legacy_dir = fake_home / ".config" / "ai_gimp_addons"
            fig_dir = fake_home / ".config" / "figures"

            with patch.dict(os.environ, {"FIGURES_CONFIG_DIR": str(env_dir)}, clear=False):
                self.assertEqual(resolve_figures_config_dir(home=fake_home), env_dir.resolve())

            with patch.dict(os.environ, {"FIGURES_CONFIG_DIR": ""}, clear=False):
                # Fallback to legacy ~/.config/ai_gimp_addons when ~/.config/figures does not exist
                self.assertEqual(resolve_figures_config_dir(home=fake_home), legacy_dir.resolve())
                fig_dir.mkdir(parents=True)
                self.assertEqual(resolve_figures_config_dir(home=fake_home), fig_dir.resolve())

    def test_extension_lifecycle_quarantine_and_safe_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            ext_dir = Path(tmp) / "extensions"
            res = scaffold_extension(
                "xeyes_gaze",
                "Cursor Gaze (xeyes)",
                "cosmetic",
                permissions=["cosmetic"],
                extensions_dir=ext_dir,
                core_version=CORE_API_VERSION,
            )
            self.assertTrue(res["ok"])

            # Active on matching core version
            active = discover_extensions(extensions_dir=ext_dir, core_version=CORE_API_VERSION)
            self.assertEqual(len(active), 1)
            self.assertEqual(active[0]["status"], "active")
            self.assertTrue(active[0]["loadable"])

            # Quarantined on newer core version unless force-enabled
            quarantined = discover_extensions(extensions_dir=ext_dir, core_version="2.0.0")
            self.assertEqual(quarantined[0]["status"], "quarantined")
            self.assertFalse(quarantined[0]["loadable"])

            forced = discover_extensions(
                extensions_dir=ext_dir,
                core_version="2.0.0",
                force_enabled_ids=["xeyes_gaze"],
            )
            self.assertEqual(forced[0]["status"], "active")
            self.assertTrue(forced[0]["loadable"])

            # Safe Mode pauses everything
            safe = discover_extensions(
                extensions_dir=ext_dir,
                core_version=CORE_API_VERSION,
                safe_mode=True,
                force_enabled_ids=["xeyes_gaze"],
            )
            self.assertEqual(safe[0]["status"], "disabled_safe_mode")
            self.assertFalse(safe[0]["loadable"])

            # Compatibility check + approve releases from quarantine
            chk = check_extension_compatibility("xeyes_gaze", extensions_dir=ext_dir, core_version="2.0.0")
            self.assertTrue(chk["ok"])
            self.assertTrue(chk["needs_approval"])
            app = approve_extension_for_core("xeyes_gaze", core_version="2.0.0", extensions_dir=ext_dir)
            self.assertTrue(app["ok"])
            after = discover_extensions(extensions_dir=ext_dir, core_version="2.0.0")
            self.assertEqual(after[0]["status"], "active")


class TestCoreControlTrio(unittest.TestCase):
    def test_choices_parsing_and_cancel_event(self):
        norm = sanitize_companion_choices(
            [
                "Go ahead",
                {"label": "Keep lean", "reply": "Let's keep this minimal"},
                {"label": "", "reply": ""},
                "Three",
                "Four",
                "Five (capped)",
            ]
        )
        self.assertEqual(len(norm), 4)
        self.assertEqual(norm[1]["reply"], "Let's keep this minimal")

        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            cfg = {
                "companion_provider": "gemini",
                "companion_general_model": "gemma-4-31b-it",
                "companion_escalate_model": "gemini-helium",
                "api_keys": {"gemini": "fake-key"},
            }
            ev = threading.Event()
            ev.set()
            cancelled = ask_companion(
                user_message="hi",
                app_id="pepako_puppet",
                config=cfg,
                cancel_event=ev,
                rooms_dir=rdir,
                use_orchestrator=False,
                allow_agent_tools=False,
                chat_fn=lambda **_kw: (_ for _ in ()).throw(AssertionError("Should not call provider when cancelled")),
            )
            self.assertTrue(cancelled["cancelled"])
            self.assertEqual(cancelled["choices"], [])

            reply = ask_companion(
                user_message="options?",
                app_id="pepako_puppet",
                config=cfg,
                rooms_dir=rdir,
                use_orchestrator=False,
                allow_agent_tools=False,
                chat_fn=lambda **_kw: {
                    "text": json.dumps(
                        {
                            "mood": "happy",
                            "text": "Pick a lane!",
                            "memory_note": "",
                            "choices": [{"label": "Ship it", "reply": "Proceed with shipping"}],
                        }
                    ),
                    "latency_ms": 12,
                },
            )
            self.assertFalse(reply["cancelled"])
            self.assertEqual(reply["choices"], [{"label": "Ship it", "reply": "Proceed with shipping"}])

    def test_chat_rewind_and_restore_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            for role, text in (("You", "one"), ("Kami", "two"), ("You", "three"), ("Kami", "four")):
                append_chat_turn("pepako_puppet", role, text, rooms_dir=rdir)
            rew = rewind_chat_history("pepako_puppet", drop_turns=2, rooms_dir=rdir)
            self.assertTrue(rew["rewound"])
            self.assertEqual(rew["after_turns"], 2)
            self.assertEqual([t["text"] for t in load_recent_chat("pepako_puppet", rooms_dir=rdir)], ["one", "two"])

            rest = restore_chat_rewind_backup("pepako_puppet", rooms_dir=rdir)
            self.assertTrue(rest["restored"])
            self.assertEqual(len(load_recent_chat("pepako_puppet", rooms_dir=rdir)), 4)

    def test_edit_journal_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            rooms = root / "rooms"
            repo.mkdir()
            existing = repo / "hello.txt"
            existing.write_text("alpha beta\n", encoding="utf-8")

            journal = []
            r1 = execute_agent_tool(
                "edit_file",
                {"path": "hello.txt", "target": "beta", "replacement": "gamma"},
                app_id="pepako_puppet",
                repo_root=repo,
                rooms_dir=rooms,
                edit_journal=journal,
            )
            self.assertTrue(r1["ok"])
            r2 = execute_agent_tool(
                "write_file",
                {"path": "created.txt", "content": "temp file\n", "overwrite": True},
                app_id="pepako_puppet",
                repo_root=repo,
                rooms_dir=rooms,
                edit_journal=journal,
            )
            self.assertTrue(r2["ok"])
            self.assertEqual(existing.read_text(encoding="utf-8"), "alpha gamma\n")
            self.assertTrue((repo / "created.txt").is_file())

            rb = rollback_edit_snapshots(journal)
            self.assertTrue(rb["ok"])
            self.assertEqual(existing.read_text(encoding="utf-8"), "alpha beta\n")
            self.assertFalse((repo / "created.txt").exists())

            # Redo edit via returned redo_journal restores the reverted changes cleanly
            redo = rollback_edit_snapshots(rb["redo_journal"])
            self.assertTrue(redo["ok"])
            self.assertEqual(existing.read_text(encoding="utf-8"), "alpha gamma\n")
            self.assertTrue((repo / "created.txt").is_file())

            # Multi-step chat rewind -> rollforward -> fork clears redo
            hist_dir = Path(tmp) / "hist"
            for i in range(1, 5):
                append_chat_turn("pepako_puppet", "You" if i % 2 else "Kami", f"msg {i}", history_dir=hist_dir)
            self.assertFalse(has_chat_rollforward("pepako_puppet", history_dir=hist_dir))
            rw1 = rewind_chat_history("pepako_puppet", drop_turns=2, history_dir=hist_dir)
            self.assertEqual(rw1["redo_depth"], 1)
            rw2 = rewind_chat_history("pepako_puppet", drop_turns=2, history_dir=hist_dir)
            self.assertEqual(rw2["redo_depth"], 2)
            self.assertTrue(has_chat_rollforward("pepako_puppet", history_dir=hist_dir))
            self.assertEqual(load_recent_chat("pepako_puppet", history_dir=hist_dir), [])

            rf1 = rollforward_chat_history("pepako_puppet", history_dir=hist_dir)
            self.assertTrue(rf1["rolled_forward"])
            self.assertEqual([t["text"] for t in load_recent_chat("pepako_puppet", history_dir=hist_dir)], ["msg 1", "msg 2"])
            self.assertEqual(rf1["remaining_redo"], 1)

            rf2 = rollforward_chat_history("pepako_puppet", history_dir=hist_dir)
            self.assertTrue(rf2["rolled_forward"])
            self.assertEqual(
                [t["text"] for t in load_recent_chat("pepako_puppet", history_dir=hist_dir)],
                ["msg 1", "msg 2", "msg 3", "msg 4"],
            )
            self.assertFalse(has_chat_rollforward("pepako_puppet", history_dir=hist_dir))

            # New turn after rewind clears pending redo stack
            rewind_chat_history("pepako_puppet", drop_turns=2, history_dir=hist_dir)
            self.assertTrue(has_chat_rollforward("pepako_puppet", history_dir=hist_dir))
            append_chat_turn("pepako_puppet", "You", "branch msg", history_dir=hist_dir)
            self.assertFalse(has_chat_rollforward("pepako_puppet", history_dir=hist_dir))

            # companion_studio extension actions are accessible to Kami
            ext_list = execute_agent_tool(
                "companion_studio",
                {"action": "extensions_list"},
                app_id="pepako_puppet",
                repo_root=repo,
                rooms_dir=rooms,
            )
            self.assertTrue(ext_list["ok"])
            self.assertIn("extensions", ext_list)


class TestCleanPublicSplit(unittest.TestCase):
    def test_clean_export_excludes_app_modules_and_keeps_core(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_dir = root / "figures_clean"
            export_clean_figures_repo(out_dir=clean_dir, repo_root=REPO_ROOT, overwrite=True)

            self.assertTrue((clean_dir / "scripts" / "figures.py").is_file())
            self.assertTrue((clean_dir / "companion" / "extensions.py").is_file())
            for forbidden in (
                "companion/cachyos_tools.py",
                "companion/kameleon_tools.py",
                "companion/theme_generator.py",
                "companion/agy_tools.py",
                "scripts/wilber_companion.py",
                "scripts/install_antigravity_bridge.sh",
                "scripts/install_bridges.py",
                "antigravity_plugin",
                "bridges",
                "HANDOFF.md",
            ):
                self.assertFalse((clean_dir / forbidden).exists(), f"Should be excluded: {forbidden}")

            # Verify companion pack export bundles extras when running in full repo
            if (REPO_ROOT / "companion" / "cachyos_tools.py").is_file():
                zpath = root / "cachyos.companionpack.zip"
                export_companion_pack(["cachyos"], zpath)
                with zipfile.ZipFile(zpath, "r") as zf:
                    self.assertIn("cachyos/extras/companion/cachyos_tools.py", zf.namelist())


if __name__ == "__main__":
    unittest.main()
