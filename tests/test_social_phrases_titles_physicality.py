"""Unit tests for living offline phrasebooks, thread auto-titles, passing handoffs, ambient banter & drop-to-storage."""

from __future__ import annotations

import json
from pathlib import Path
import random
import tempfile
import unittest

from companion.agent_tools import execute_agent_tool, get_gemini_tool_declarations
from companion.corridor import (
    CompanionMessageBus,
    post_passing_handoff,
    run_ambient_hallway_banter,
)
from companion.phrases import (
    append_room_phrases,
    load_room_phrases,
    pick_phrase,
    refresh_phrases_with_llm,
)
from companion.storage_room import stash_file_to_storage
from companion.threads import (
    create_thread,
    ensure_thread_registry,
    generate_local_thread_title,
    is_generic_thread_title,
    maybe_autotitle_thread,
)


class TestSocialPhrasesTitlesPhysicality(unittest.TestCase):
    def test_offline_phrasebooks_no_wilber_echo_and_refreshable(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            # Kit, CachyOS-tan, and Kami have distinct, Wilber-free phrases
            for aid in ("firefox", "cachyos", "pepako_puppet"):
                bank = load_room_phrases(aid, rooms_dir=rdir)
                joined = " ".join(" ".join(v) for v in bank.values()).lower()
                self.assertNotIn("wilber", joined)
                self.assertNotIn("melt my eyes", joined)

            p1 = pick_phrase("firefox", "greeting", rooms_dir=rdir, rng=random.Random(1))
            p2 = pick_phrase("firefox", "greeting", rooms_dir=rdir, rng=random.Random(1), exclude=p1)
            self.assertNotEqual(p1, p2)

            res = append_room_phrases("firefox", {"brb": ["Tail tucked, brb!"]}, rooms_dir=rdir)
            self.assertTrue(res["ok"])
            self.assertIn("Tail tucked, brb!", load_room_phrases("firefox", rooms_dir=rdir)["brb"])

            def _fake_chat(**_kw):
                return {"text": json.dumps({"idle": ["Checking tab vibes.", "Zero drama in Firefox right now."]})}

            ref = refresh_phrases_with_llm("firefox", categories=("idle",), rooms_dir=rdir, chat_fn=_fake_chat)
            self.assertTrue(ref["ok"])
            self.assertEqual(ref["added_count"], 2)
            self.assertIn("Checking tab vibes.", load_room_phrases("firefox", rooms_dir=rdir)["idle"])

            decls = get_gemini_tool_declarations("cachyos")
            self.assertTrue(any(d["name"] == "write_offline_phrases" for d in decls))
            tr = execute_agent_tool(
                "write_offline_phrases",
                {"phrases": {"thanks": ["Cache cleared, finally!"]}},
                app_id="cachyos",
                rooms_dir=rdir,
            )
            self.assertTrue(tr["ok"])
            self.assertIn("Cache cleared, finally!", load_room_phrases("cachyos", rooms_dir=rdir)["thanks"])

    def test_thread_auto_titles(self):
        self.assertFalse(is_generic_thread_title("Main Chat"))
        self.assertFalse(is_generic_thread_title("Memory Refactor"))
        self.assertTrue(is_generic_thread_title("New Thread"))
        self.assertTrue(is_generic_thread_title("thread 3"))
        self.assertTrue(is_generic_thread_title(""))

        t = generate_local_thread_title("Hey, can you please fix the Firefox visual mode screenshot bug?")
        self.assertTrue(t)
        self.assertIn("Firefox", t)
        self.assertNotIn("Please", t)

        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            # Never rename 'main'
            self.assertIsNone(maybe_autotitle_thread("firefox", "main", "Fix tabs please", rooms_dir=rdir))
            # Rename generic thread
            created = create_thread("firefox", "New Thread", rooms_dir=rdir)
            new_t = maybe_autotitle_thread(
                "firefox",
                created["id"],
                "Let's tune Kameleon blur themes",
                rooms_dir=rdir,
            )
            self.assertIsNotNone(new_t)
            self.assertIn("Kameleon", new_t)
            reg = ensure_thread_registry("firefox", rooms_dir=rdir)
            self.assertEqual(reg["threads"][created["id"]]["title"], new_t)
            # Second call does not overwrite already auto-titled thread
            self.assertIsNone(
                maybe_autotitle_thread("firefox", created["id"], "Something completely different", rooms_dir=rdir)
            )
            # Custom title is never touched
            custom = create_thread("firefox", "My Shader Notes", rooms_dir=rdir)
            self.assertIsNone(
                maybe_autotitle_thread("firefox", custom["id"], "Random first message", rooms_dir=rdir)
            )

    def test_passing_handoffs_and_ambient_banter(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            res = post_passing_handoff(
                "firefox",
                "krita",
                prev_state={"active_domain": "nnc.eeppy.me"},
                rooms_dir=rdir,
            )
            self.assertTrue(res["ok"])
            sigs = CompanionMessageBus(rooms_dir=rdir).peek_signals("krita")
            self.assertEqual(len(sigs), 1)
            self.assertEqual(sigs[0]["topic"], "handoff")
            self.assertIn("nnc.eeppy.me", sigs[0]["body"])

            replies_iter = iter(
                [
                    {"text": json.dumps({"mood": "happy", "text": "Kit left 40 tabs open again."})},
                    {"text": json.dumps({"mood": "idle", "text": "Standard Tuesday."})},
                ]
            )
            b_res = run_ambient_hallway_banter(
                "cachyos",
                "firefox",
                config={"api_keys": {"gemini": "fake"}},
                active_state={"active_domain": "example.org"},
                rooms_dir=rdir,
                chat_fn=lambda **_kw: next(replies_iter),
            )
            self.assertTrue(b_res["ok"])
            self.assertEqual(len(b_res["lines"]), 2)

    def test_stash_file_to_storage_deduplicates_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            st_root = root / "storage"
            src = root / "icon.png"
            src.write_bytes(b"PNG1")
            cfg = {"companion_storage_room_dir": str(st_root)}
            r1 = stash_file_to_storage(src, "firefox", config=cfg)
            r2 = stash_file_to_storage(src, "firefox", config=cfg)
            self.assertTrue(r1["ok"] and r2["ok"])
            self.assertNotEqual(r1["dest"], r2["dest"])
            self.assertTrue(Path(r1["dest"]).is_file())
            self.assertTrue(Path(r2["dest"]).name.startswith("icon_2"))


if __name__ == "__main__":
    unittest.main()
