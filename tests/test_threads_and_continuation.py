"""Unit tests for agent auto-continuation, split threads, nested group trees,
three-tier medium-term memory, cross-thread search/embeddings/rerank, and Kami thread tools.
"""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED_DIR = REPO_ROOT / "shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))

from ai_lab import providers  # noqa: E402
from companion.agent_tools import execute_agent_tool, get_gemini_tool_declarations  # noqa: E402
from companion.brain import ask_companion  # noqa: E402
from companion.history import append_chat_turn, load_recent_chat  # noqa: E402
from companion.orchestrator import (  # noqa: E402
    apply_config_update_action,
    compact_chat_history_with_kami,
    validate_kami_actions,
)
from companion.threads import (  # noqa: E402
    create_group,
    create_thread,
    delete_group,
    ensure_thread_registry,
    get_active_thread_id,
    get_group_descendants,
    get_thread_history_path,
    index_thread_embeddings,
    list_groups,
    list_threads,
    load_effective_medium_term_memory,
    move_thread_to_group,
    save_room_medium_term_memory,
    search_threads,
    set_active_thread,
    update_group,
    update_thread_metadata,
)


class TestAgentContinuationAndWrapUp(unittest.TestCase):
    def test_auto_continue_preserves_context_and_step_events(self):
        calls = []
        events = []

        def fake_http(_url, method="POST", payload=None, headers=None, timeout=60):
            calls.append(json.loads(json.dumps(payload)))
            if len(calls) <= 2:
                return {
                    "candidates": [
                        {
                            "content": {
                                "parts": [{"functionCall": {"name": "read_file", "args": {"path": "a.py"}}}]
                            }
                        }
                    ]
                }
            return {"candidates": [{"content": {"parts": [{"text": '{"mood":"happy","text":"Finished cleanly!","memory_note":""}'}]}}]}

        with patch.object(providers, "_http_json", side_effect=fake_http):
            res = providers.gemini_agent_turn(
                api_key="fake",
                model="gemini-4-neon",
                system_prompt="sys",
                user_prompt="do work",
                tool_declarations=[{"name": "read_file"}],
                tool_executor=lambda n, a: {"ok": True, "name": n},
                max_steps=1,
                auto_continue_segments=2,
                on_tool_event=lambda ev: events.append(ev),
                thinking_level="high",
            )
        self.assertFalse(res["hit_step_limit"])
        self.assertEqual(len(res["tool_calls"]), 2)
        self.assertEqual([e["step"] for e in events], [1, 2])
        self.assertIn("Finished cleanly!", res["text"])
        # Continuation nudge injected inside the same conversation without clearing earlier turns
        second_seg_contents = calls[1]["contents"]
        self.assertTrue(
            any("Continue directly from your current progress" in str(p.get("text", "")) for c in second_seg_contents for p in (c.get("parts") or []))
        )

    def test_step_limit_low_thinking_wrapup_and_nonempty_fallback(self):
        calls = []

        def fake_http(_url, method="POST", payload=None, headers=None, timeout=60):
            calls.append(json.loads(json.dumps(payload)))
            if payload.get("tools"):
                return {
                    "candidates": [
                        {"content": {"parts": [{"functionCall": {"name": "read_file", "args": {"path": "a.py"}}}]}}
                    ]
                }
            # Simulate thinking tokens starving wrap-up text
            return {"candidates": [{"content": {"parts": [{"thought": True, "text": "hmm"}]}}]}

        with patch.object(providers, "_http_json", side_effect=fake_http):
            res = providers.gemini_agent_turn(
                api_key="fake",
                model="gemini-4-neon",
                system_prompt="sys",
                user_prompt="do work",
                tool_declarations=[{"name": "read_file"}],
                tool_executor=lambda n, a: {"ok": True},
                max_steps=1,
                auto_continue_segments=0,
                thinking_level="high",
            )
        self.assertTrue(res["hit_step_limit"])
        # Wrap-up request forced low thinking so CoT doesn't starve output
        self.assertEqual(calls[-1]["generationConfig"]["thinkingConfig"], {"thinkingLevel": "low"})
        self.assertIn("Reached the tool step limit", res["text"])
        self.assertIn("1 total", res["tool_summary"])


class TestThreadsGroupsMemoryAndSearch(unittest.TestCase):
    def test_main_compat_group_tree_cycles_and_delete_reparent(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            ensure_thread_registry("pepako_puppet", rooms_dir=rdir)
            main_path = get_thread_history_path("pepako_puppet", "main", rooms_dir=rdir)
            self.assertEqual(main_path.name, "history.jsonl")

            g_dev = create_group("pepako_puppet", "Dev", parent_id="root", notes="Keep diffs small.", rooms_dir=rdir)
            g_mem = create_group("pepako_puppet", "Memory", parent_id=g_dev["id"], rooms_dir=rdir)
            self.assertEqual(g_mem["group_path"], "General / Dev / Memory")

            # Cycle protection: cannot reparent Dev under Memory
            with self.assertRaises(ValueError):
                update_group("pepako_puppet", g_dev["id"], parent_id=g_mem["id"], rooms_dir=rdir)

            self.assertEqual(
                get_group_descendants("pepako_puppet", g_dev["id"], rooms_dir=rdir),
                {g_dev["id"], g_mem["id"]},
            )

            t1 = create_thread(
                "pepako_puppet",
                "Embeddings Design",
                group_id=g_mem["id"],
                lane="dev",
                medium_term="Reuse gemini-embedding-2 helpers.",
                activate=True,
                rooms_dir=rdir,
            )
            self.assertEqual(get_active_thread_id("pepako_puppet", rooms_dir=rdir), t1["id"])
            self.assertNotEqual(
                get_thread_history_path("pepako_puppet", t1["id"], rooms_dir=rdir).name,
                "history.jsonl",
            )
            append_chat_turn("pepako_puppet", "You", "Test nested thread turn", rooms_dir=rdir, thread_id=t1["id"])
            self.assertEqual(len(load_recent_chat("pepako_puppet", rooms_dir=rdir, thread_id="main")), 0)
            self.assertEqual(len(load_recent_chat("pepako_puppet", rooms_dir=rdir, thread_id=t1["id"])), 1)

            # Deleting g_mem reparents thread to g_dev
            dres = delete_group("pepako_puppet", g_mem["id"], rooms_dir=rdir)
            self.assertTrue(dres["deleted"])
            self.assertEqual(dres["reparented_to"], g_dev["id"])
            listed = {t["id"]: t for t in list_threads("pepako_puppet", rooms_dir=rdir)}
            self.assertEqual(listed[t1["id"]]["group_id"], g_dev["id"])

            # Move back to root & set active
            move_thread_to_group("pepako_puppet", t1["id"], "root", rooms_dir=rdir)
            set_active_thread("pepako_puppet", "main", rooms_dir=rdir)
            self.assertEqual(get_active_thread_id("pepako_puppet", rooms_dir=rdir), "main")
            self.assertGreaterEqual(len(list_groups("pepako_puppet", rooms_dir=rdir)), 2)

    def test_medium_term_memory_prefix_cache_and_noisy_role_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            save_room_medium_term_memory("pepako_puppet", "Phase 1 active: split threads.", rooms_dir=rdir)
            g = create_group("pepako_puppet", "Dev", parent_id="root", notes="Use pytest or unittest.", rooms_dir=rdir)
            t = create_thread(
                "pepako_puppet",
                "Cache Test",
                group_id=g["id"],
                lane="dev",
                medium_term="Do not mutate static system_prompt.",
                rooms_dir=rdir,
            )
            eff = load_effective_medium_term_memory("pepako_puppet", thread_id=t["id"], rooms_dir=rdir)
            self.assertIn("Phase 1 active", eff)
            self.assertIn("Use pytest or unittest", eff)
            self.assertIn("Do not mutate static system_prompt", eff)

            seen = []

            def fake_chat(**kw):
                seen.append((kw["system_prompt"], kw["user_prompt"]))
                return {"text": '{"mood":"idle","text":"ok","memory_note":""}', "latency_ms": 10}

            cfg = {"api_keys": {"gemini": "fake-key"}}
            history = [
                {"role": "You", "text": "keep this"},
                {"role": "Tools Used", "text": "read_file(ok), list_files(ok)"},
                {"role": "Kami Action", "text": "Switched UI"},
                {"role": "Kami", "text": "and this"},
            ]
            ask_companion(
                "msg1",
                "pepako_puppet",
                cfg,
                history=history,
                memory_text="# Long-Term\n- Prefers concise answers",
                medium_term_memory="",
                mode_id="buddy",
                allow_agent_tools=False,
                use_orchestrator=False,
                rooms_dir=rdir,
                chat_fn=fake_chat,
            )
            ask_companion(
                "msg2",
                "pepako_puppet",
                cfg,
                history=history,
                memory_text="# Long-Term\n- Prefers concise answers",
                medium_term_memory="Fresh medium-term note",
                mode_id="buddy",
                allow_agent_tools=False,
                use_orchestrator=False,
                rooms_dir=rdir,
                chat_fn=fake_chat,
            )
            # Static system_prompt stays completely identical (prefix-cache safe)
            self.assertEqual(seen[0][0], seen[1][0])
            # Medium-Term Context appears right under Persistent User Memory inside user_prompt
            self.assertIn("Medium-Term Context:\nFresh medium-term note", seen[1][1])
            self.assertLess(
                seen[1][1].index("Persistent User Memory:"),
                seen[1][1].index("Medium-Term Context:"),
            )
            # Noisy tool roles stripped from Recent Chat
            self.assertNotIn("read_file(ok)", seen[1][1])
            self.assertNotIn("Switched UI", seen[1][1])
            self.assertIn("keep this", seen[1][1])
            self.assertIn("and this", seen[1][1])

    def test_cross_thread_search_embeddings_cache_and_decision_rerank(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            g_art = create_group("pepako_puppet", "Art", parent_id="root", rooms_dir=rdir)
            g_dev = create_group("pepako_puppet", "Dev", parent_id="root", rooms_dir=rdir)
            t_art = create_thread("pepako_puppet", "Color Grading", group_id=g_art["id"], rooms_dir=rdir)
            t_dev = create_thread("pepako_puppet", "Sqlite Index", group_id=g_dev["id"], rooms_dir=rdir)
            append_chat_turn("pepako_puppet", "You", "Magenta hue shift mask notes", rooms_dir=rdir, thread_id=t_art["id"])
            append_chat_turn("pepako_puppet", "Tools Used", "sqlite magenta decoy", rooms_dir=rdir, thread_id=t_art["id"])
            append_chat_turn("pepako_puppet", "You", "Vector cache schema for recall", rooms_dir=rdir, thread_id=t_dev["id"])
            append_chat_turn("gimp", "You", "Cyanotype filter settings in GIMP", rooms_dir=rdir, thread_id="main")
            update_thread_metadata("pepako_puppet", t_dev["id"], summary="Embeddings recall architecture", rooms_dir=rdir)

            # Lexical scoped to Dev excludes Art
            dev_hits = search_threads("magenta", app_id="pepako_puppet", group_id=g_dev["id"], rooms_dir=rdir)
            self.assertEqual(dev_hits, [])
            # Lexical across all rooms finds GIMP turn and ignores Tools Used decoy
            all_hits = search_threads("cyanotype", all_rooms=True, rooms_dir=rdir)
            self.assertEqual(len(all_hits), 1)
            self.assertEqual(all_hits[0]["app_id"], "gimp")
            art_hits = search_threads("magenta", app_id="pepako_puppet", rooms_dir=rdir)
            self.assertEqual(len(art_hits), 1)
            self.assertNotIn("decoy", art_hits[0]["snippet"])

            # Cached embedding hybrid search reuses cached vectors on 2nd call
            embed_calls = []

            def fake_embed_texts(api_key, model, texts):
                embed_calls.append(len(texts))
                return [[1.0, 0.0] if "vector" in t.lower() or "embeddings" in t.lower() else [0.0, 1.0] for t in texts]

            def fake_embed_query(api_key, model, query):
                return [1.0, 0.0]

            idx1 = index_thread_embeddings("pepako_puppet", "k", rooms_dir=rdir, embed_fn=fake_embed_texts)
            self.assertGreater(idx1["indexed"], 0)
            self.assertEqual(len(embed_calls), 1)
            idx2 = index_thread_embeddings("pepako_puppet", "k", rooms_dir=rdir, embed_fn=fake_embed_texts)
            self.assertEqual(idx2["indexed"], 0)
            self.assertEqual(idx2["cached"], idx1["total"])
            self.assertEqual(len(embed_calls), 1)

            def fake_decide(**kw):
                ans = {}
                for qid in kw["questions"]:
                    ans[qid] = {"type": "noul", "noul": 0.95 if qid == "rel_1" else 0.1}
                return {"answers": ans}

            h_hits = search_threads(
                "semantic memory",
                app_id="pepako_puppet",
                use_embeddings=True,
                use_decision_rerank=True,
                cfg={"api_keys": {"gemini": "k"}},
                rooms_dir=rdir,
                embed_texts_fn=fake_embed_texts,
                embed_query_fn=fake_embed_query,
                decide_fn=fake_decide,
            )
            self.assertGreaterEqual(len(h_hits), 1)
            self.assertEqual(h_hits[0]["method"], "hybrid_embedding+decision2")

    def test_kami_thread_tools_compact_and_orchestrator_config(self):
        kami_names = {d["name"] for d in get_gemini_tool_declarations("pepako_puppet")}
        self.assertIn("search_threads", kami_names)
        self.assertIn("manage_threads", kami_names)
        cachy_names = {d["name"] for d in get_gemini_tool_declarations("cachyos")}
        self.assertNotIn("manage_threads", cachy_names)
        self.assertNotIn("search_threads", cachy_names)

        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "rooms"
            g = execute_agent_tool("manage_threads", {"action": "create_group", "name": "Builds"}, "pepako_puppet", rooms_dir=rdir)
            self.assertTrue(g["ok"])
            t = execute_agent_tool(
                "manage_threads",
                {"action": "create_thread", "title": "Nightly", "group_id": g["group"]["id"], "lane": "dev"},
                "pepako_puppet",
                rooms_dir=rdir,
            )
            self.assertTrue(t["ok"])
            tid = t["thread"]["id"]
            for i in range(6):
                append_chat_turn("pepako_puppet", "You", f"dev turn {i} alpha", rooms_dir=rdir, thread_id=tid)
            append_chat_turn("pepako_puppet", "You", "main stays untouched", rooms_dir=rdir, thread_id="main")

            sr = execute_agent_tool("search_threads", {"query": "alpha"}, "pepako_puppet", rooms_dir=rdir)
            self.assertTrue(sr["ok"])
            self.assertGreaterEqual(sr["count"], 1)

            rd = execute_agent_tool("manage_threads", {"action": "read_thread", "thread_id": tid, "limit": 3}, "pepako_puppet", rooms_dir=rdir)
            self.assertEqual(len(rd["turns"]), 3)

            # Compact non-main thread without touching main
            cres = compact_chat_history_with_kami(
                "pepako_puppet",
                cfg={},
                keep_recent=2,
                rooms_dir=rdir,
                thread_id=tid,
                chat_fn=lambda **_kw: {"text": '{"summary":"Compacted dev turns","durable_memory":""}'},
            )
            self.assertTrue(cres["compacted"])
            self.assertEqual(cres["after_turns"], 3)
            self.assertEqual(len(load_recent_chat("pepako_puppet", rooms_dir=rdir, thread_id="main")), 1)
            self.assertEqual(load_recent_chat("pepako_puppet", rooms_dir=rdir, thread_id=tid)[0]["role"], "Compact Summary")

            # Orchestrator clamps new settings safely
            acts = validate_kami_actions(
                [
                    {
                        "type": "update_config",
                        "updates": {
                            "companion_max_tool_steps": 999,
                            "companion_auto_continue_turns": 9,
                            "companion_use_thread_embeddings": "true",
                        },
                    }
                ]
            )
            upd, _ = apply_config_update_action({}, acts[0], config_path=Path(tmp) / "cfg.json")
            self.assertEqual(upd["companion_max_tool_steps"], 120)
            self.assertEqual(upd["companion_auto_continue_turns"], 3)
            self.assertTrue(upd["companion_use_thread_embeddings"])

    def test_edit_file_atomic_multi_edit_read_window_and_usage_accum(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            sample = repo / "sample.py"
            lines = [f"line_{i} = {i}" for i in range(1, 501)]
            sample.write_text("\n".join(lines) + "\n", encoding="utf-8")

            # read_file supports up to 450 lines per call
            rd = execute_agent_tool(
                "read_file",
                {"path": "sample.py", "start_line": 1, "end_line": 500},
                "pepako_puppet",
                repo_root=repo,
                rooms_dir=repo / "rooms",
            )
            self.assertTrue(rd["ok"])
            self.assertEqual(rd["end_line"], 450)

            # Atomic multi-edit fails without partial write if any target fails
            bad = execute_agent_tool(
                "edit_file",
                {
                    "path": "sample.py",
                    "edits": [
                        {"target": "line_1 = 1", "replacement": "line_1 = 100"},
                        {"target": "DOES_NOT_EXIST", "replacement": "nope"},
                    ],
                },
                "pepako_puppet",
                repo_root=repo,
                rooms_dir=repo / "rooms",
            )
            self.assertFalse(bad["ok"])
            self.assertIn("line_1 = 1\n", sample.read_text(encoding="utf-8"))

            # Overlapping edit targets are also rejected atomically
            ov = execute_agent_tool(
                "edit_file",
                {
                    "path": "sample.py",
                    "edits": [
                        {"target": "line_2 = 2\nline_3 = 3", "replacement": "A"},
                        {"target": "line_3 = 3\nline_4 = 4", "replacement": "B"},
                    ],
                },
                "pepako_puppet",
                repo_root=repo,
                rooms_dir=repo / "rooms",
            )
            self.assertFalse(ov["ok"])
            self.assertIn("overlapping", ov["error"])

            # Valid batch edit applies all edits atomically
            good = execute_agent_tool(
                "edit_file",
                {
                    "path": "sample.py",
                    "edits": [
                        {"target": "line_1 = 1", "replacement": "line_1 = 11"},
                        {"target": "line_450 = 450", "replacement": "line_450 = 999"},
                    ],
                },
                "pepako_puppet",
                repo_root=repo,
                rooms_dir=repo / "rooms",
            )
            self.assertTrue(good["ok"])
            self.assertEqual(good["edits_applied"], 2)
            self.assertEqual(good["replacements"], 2)
            updated_txt = sample.read_text(encoding="utf-8")
            self.assertIn("line_1 = 11", updated_txt)
            self.assertIn("line_450 = 999", updated_txt)

        # gemini_agent_turn aggregates usageMetadata across tool + wrap-up calls
        seq = [
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [{"functionCall": {"name": "ping", "args": {}}}]
                        }
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 1000,
                    "cachedContentTokenCount": 600,
                    "candidatesTokenCount": 120,
                    "thoughtsTokenCount": 40,
                    "totalTokenCount": 1160,
                },
            },
            {
                "candidates": [
                    {"content": {"parts": [{"text": '{"mood":"happy","text":"done"}'}]}}
                ],
                "usageMetadata": {
                    "promptTokenCount": 1300,
                    "cachedContentTokenCount": 1000,
                    "candidatesTokenCount": 80,
                    "thoughtsTokenCount": 10,
                    "totalTokenCount": 1390,
                },
            },
        ]
        with patch.object(providers, "_http_json", side_effect=seq):
            res = providers.gemini_agent_turn(
                api_key="sk-test",
                model="gemini-helium",
                system_prompt="sys",
                user_prompt="usr",
                tool_declarations=[{"name": "ping", "description": "p", "parameters": {"type": "OBJECT", "properties": {}}}],
                tool_executor=lambda _n, _a: {"ok": True},
                max_steps=1,
            )
        self.assertEqual(res["usage"]["promptTokenCount"], 2300)
        self.assertEqual(res["usage"]["cachedContentTokenCount"], 1600)
        self.assertEqual(res["usage"]["candidatesTokenCount"], 200)
        self.assertEqual(res["usage"]["thoughtsTokenCount"], 50)
        self.assertEqual(res["usage"]["totalTokenCount"], 2550)


if __name__ == "__main__":
    unittest.main()
