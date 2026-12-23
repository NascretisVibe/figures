"""Unit tests for special interactions, room zip bundles, mini-app manifests, and architecture RAG."""

import json
from pathlib import Path
import random
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.interactions import AutonomyScheduler  # noqa: E402
from companion.mini_apps import load_mini_app_manifest  # noqa: E402
from companion.rag import retrieve_scoped_context  # noqa: E402
from companion.rooms import (  # noqa: E402
    ensure_room,
    export_room_bundle,
    import_room_bundle,
    summarize_room,
)


class TestInteractionsAndMiniApps(unittest.TestCase):
    def test_autonomy_intrusive_gate_cooldown_and_room_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            info = ensure_room("pepako_puppet", rooms_dir=rooms_dir)
            (info["room_dir"] / "interactions.json").write_text(
                json.dumps(
                    [
                        {
                            "id": "custom_wave",
                            "label": "Custom Wave",
                            "intrusive": False,
                            "cooldown_s": 20,
                            "mood": "happy",
                            "speech_lines": ["Wave from room JSON!"],
                            "motion_trigger": "happy_dance",
                        },
                        {
                            "id": "custom_scare",
                            "label": "Custom Scare",
                            "intrusive": True,
                            "cooldown_s": 20,
                            "mood": "alert",
                            "speech_lines": ["Boo!"],
                            "motion_trigger": "poke",
                        },
                    ]
                ),
                encoding="utf-8",
            )

            sched = AutonomyScheduler()
            rng = random.Random(7)
            decor_safe = {"allow_intrusive_interactions": False, "enabled_intrusive_ids": []}
            decor_all = {"allow_intrusive_interactions": True, "enabled_intrusive_ids": []}
            decor_one = {"allow_intrusive_interactions": False, "enabled_intrusive_ids": ["custom_scare"]}

            # Intrusive blocked by default
            self.assertIsNone(
                sched.trigger("dramatic_walkout", "pepako_puppet", 100.0, decor_safe, rooms_dir=rooms_dir)
            )
            self.assertIsNone(
                sched.trigger("custom_scare", "pepako_puppet", 100.0, decor_safe, rooms_dir=rooms_dir)
            )
            # Non-intrusive custom works immediately
            w = sched.trigger("custom_wave", "pepako_puppet", 100.0, decor_safe, rooms_dir=rooms_dir, rng=rng)
            self.assertIsNotNone(w)
            self.assertEqual(w["speech"], "Wave from room JSON!")
            # Cooldown blocks immediate re-trigger unless force=True
            self.assertIsNone(
                sched.trigger("custom_wave", "pepako_puppet", 105.0, decor_safe, rooms_dir=rooms_dir)
            )
            self.assertIsNotNone(
                sched.trigger("custom_wave", "pepako_puppet", 105.0, decor_safe, rooms_dir=rooms_dir, force=True)
            )
            # Global cooldown blocks unprompted immediately after
            self.assertIsNone(
                sched.pick_unprompted("pepako_puppet", 120.0, decor_safe, rooms_dir=rooms_dir, rng=rng)
            )
            # Unprompted picks non-intrusive once cooldown expires
            picked = sched.pick_unprompted("pepako_puppet", 500.0, decor_safe, rooms_dir=rooms_dir, rng=rng)
            self.assertIsNotNone(picked)
            self.assertFalse(picked["intrusive"])
            # Intrusive allowed via per-ID allowlist or room toggle
            self.assertIsNotNone(
                sched.trigger("custom_scare", "pepako_puppet", 600.0, decor_one, rooms_dir=rooms_dir, rng=rng)
            )
            self.assertIsNotNone(
                sched.trigger("dramatic_walkout", "pepako_puppet", 600.0, decor_all, rooms_dir=rooms_dir, rng=rng)
            )

    def test_room_summary_export_import_and_zip_slip_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rooms_src = root / "rooms_src"
            rooms_dst = root / "rooms_dst"
            info = ensure_room("demo_app", rooms_dir=rooms_src)
            (info["assets_dir"] / "idle.png").write_bytes(b"\x89PNGfake")
            (info["assets_dir"] / "rig.json").write_text('{"parts":[]}\n', encoding="utf-8")
            (info["engines_dir"] / "sprite_engine.py").write_text("# stub\n", encoding="utf-8")
            (info["notes_dir"] / "tips.md").write_text("tip\n", encoding="utf-8")
            (info["room_dir"] / "mini_app.json").write_text('{"title":"Demo"}\n', encoding="utf-8")
            (info["room_dir"] / "interactions.json").write_text('[{"id":"hi"}]\n', encoding="utf-8")

            summary = summarize_room("demo_app", rooms_dir=rooms_src)
            self.assertEqual(summary["assets"], 1)
            self.assertEqual(summary["engines"], 1)
            self.assertEqual(summary["notes"], 1)
            self.assertEqual(summary["custom_interactions"], 1)
            self.assertTrue(summary["has_rig"])
            self.assertTrue(summary["has_mini_app"])

            bundle_zip = root / "demo_bundle.zip"
            export_room_bundle("demo_app", bundle_zip, rooms_dir=rooms_src)
            self.assertTrue(bundle_zip.is_file())

            imp = import_room_bundle(bundle_zip, rooms_dir=rooms_dst)
            self.assertEqual(imp["app_id"], "demo_app")
            self.assertGreaterEqual(imp["files_extracted"], 5)
            self.assertTrue((rooms_dst / "demo_app" / "assets" / "idle.png").is_file())

            # Zip-slip malicious archive must be rejected cleanly
            bad_zip = root / "bad.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("../../evil.txt", "nope")
            with self.assertRaises(ValueError):
                import_room_bundle(bad_zip, rooms_dir=rooms_dst)

    def test_architecture_rag_scoped_to_wingman_only(self):
        pep_ctx = "\n".join(
            retrieve_scoped_context("pepako_puppet", "AutonomyScheduler interactions.json mini_app.json", top_k=6)
        )
        self.assertIn("ARCHITECTURE_MAP.md", pep_ctx)

        gimp_ctx = "\n".join(
            retrieve_scoped_context("gimp", "AutonomyScheduler interactions.json mini_app.json", top_k=6)
        )
        self.assertNotIn("ARCHITECTURE_MAP.md", gimp_ctx)

    def test_mini_app_manifest_pack_and_room_override(self):
        pack_dir = REPO_ROOT / "assets" / "pepako_puppet"
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            man = load_mini_app_manifest("pepako_puppet", pack_dir=pack_dir, rooms_dir=rooms_dir)
            self.assertIsNotNone(man)
            self.assertEqual(man["default_engine"], "puppet_25d")
            self.assertGreaterEqual(len(man["quick_actions"]), 4)

            info = ensure_room("pepako_puppet", rooms_dir=rooms_dir)
            (info["room_dir"] / "mini_app.json").write_text(
                json.dumps(
                    {
                        "title": "Custom Wingman Lab",
                        "default_engine": "pose_puppet",
                        "quick_actions": [{"id": "hi", "label": "Say Hi", "kind": "say", "payload": {"text": "yo"}}],
                    }
                ),
                encoding="utf-8",
            )
            ovr = load_mini_app_manifest("pepako_puppet", pack_dir=pack_dir, rooms_dir=rooms_dir)
            self.assertEqual(ovr["title"], "Custom Wingman Lab")
            self.assertEqual(ovr["default_engine"], "pose_puppet")
            self.assertEqual(len(ovr["quick_actions"]), 1)

    def test_kami_native_interactions_and_clean_metadata(self):
        pack_dir = REPO_ROOT / "assets" / "pepako_puppet"
        char_doc = json.loads((pack_dir / "character.json").read_text(encoding="utf-8"))
        rig_doc = json.loads((pack_dir / "rig.json").read_text(encoding="utf-8"))
        self.assertEqual(char_doc["name"], "Kami")
        self.assertIn("Kami", rig_doc["name"])
        self.assertNotIn("Wingman", char_doc["name"])
        self.assertNotIn("Wingman", rig_doc["name"])

        sched = AutonomyScheduler()
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            ids = {it["id"] for it in sched.list_interactions("pepako_puppet", rooms_dir=rooms_dir)}
            self.assertTrue({"kami_paper_fold", "kami_hallway_check", "kami_scissors_snip", "kami_desk_audit"}.issubset(ids))
            self.assertNotIn("pepako_pose_practice", ids)

            decor_safe = {"allow_intrusive_interactions": False, "enabled_intrusive_ids": []}
            decor_all = {"allow_intrusive_interactions": True, "enabled_intrusive_ids": []}
            self.assertIsNone(sched.trigger("kami_desk_audit", "pepako_puppet", 100.0, decor_safe, rooms_dir=rooms_dir))
            self.assertIsNotNone(sched.trigger("kami_desk_audit", "pepako_puppet", 100.0, decor_all, rooms_dir=rooms_dir))
            fold = sched.trigger("kami_paper_fold", "pepako_puppet", 100.0, decor_safe, rooms_dir=rooms_dir)
            self.assertIsNotNone(fold)
            self.assertEqual(fold["label"], "Cardstock Flex")


if __name__ == "__main__":
    unittest.main()
