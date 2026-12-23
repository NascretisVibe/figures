"""Unit tests for Milestone 3: generic IPC bridge queue, Kit WebExt, xeyes context, Dandy & Music-Snippet voices, and wasu_physics."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
import urllib.error
import urllib.request
import wave

from companion.audio import SENTENCE_VOICE_MODES
from companion.dandy_voice import (
    build_dandy_wav_bank,
    select_dandy_clips_for_text,
    synthesize_dandy_utterance,
)
from companion.music_snippets import (
    MUSIC_GENRES,
    discover_user_snippets,
    render_music_snippet_sentence_wav,
    resolve_music_genre,
    synthesize_genre_snippet_wav,
)
from companion.server import CompanionIPCServer
from companion.speech import VOICE_MODES
from companion.voice_pipeline import ensure_builtin_voice_layers, run_voice_pipeline
from companion.xeyes_context import (
    InteractionContextTracker,
    classify_screen_zone,
    compute_gaze_vector,
    probe_global_pointer,
)
from shared.ai_lab.pngtuber import MOTION_STYLES
from shared.ai_lab.sprite_engines import SPRITE_ENGINE_REGISTRY, create_sprite_engine


class _FakeSM:
    def __init__(self, mood="idle", speaking=False, talk_mouth_open=False, elapsed_s=0.0):
        self.mood = mood
        self.speaking = speaking
        self.talk_mouth_open = talk_mouth_open
        self.elapsed_s = elapsed_s
        self.shake_x = 0.0
        self.bounce_y = 0.0

    def current_frame_key(self):
        return "talk" if (self.speaking and self.talk_mouth_open) else self.mood


def _read_wav_info(path: Path):
    with wave.open(str(path), "rb") as wf:
        return wf.getnchannels(), wf.getsampwidth(), wf.getframerate(), wf.getnframes()


class TestMilestone3(unittest.TestCase):
    def test_ipc_generic_bridge_queue_roundtrip(self):
        srv = CompanionIPCServer(host="127.0.0.1", port=0)
        port = srv.start()
        try:
            # Missing app/action -> 400
            req_bad = urllib.request.Request(
                f"http://127.0.0.1:{port}/queue-action",
                data=json.dumps({"app": "firefox"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_bad, timeout=3)
            self.assertEqual(ctx.exception.code, 400)
            ctx.exception.close()

            with self.assertRaises(urllib.error.HTTPError) as ctx_get:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/pending-actions", timeout=3)
            self.assertEqual(ctx_get.exception.code, 400)
            ctx_get.exception.close()

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as hresp:
                self.assertEqual(hresp.headers.get("Access-Control-Allow-Origin"), "*")

            # Queue action
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/queue-action",
                data=json.dumps(
                    {"app": "firefox", "action": "mute_audible_tabs", "params": {"only_bg": False}}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(body["ok"])
            self.assertEqual(body["queued"]["action"], "mute_audible_tabs")

            # Peek without consuming
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/pending-actions?app=firefox&consume=0", timeout=3
            ) as resp:
                peek = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(len(peek["actions"]), 1)

            # Consume
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/pending-actions?app=firefox&consume=1", timeout=3
            ) as resp:
                popped = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(len(popped["actions"]), 1)
            self.assertEqual(popped["actions"][0]["action"], "mute_audible_tabs")

            # Empty afterwards
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/pending-actions?app=firefox&consume=0", timeout=3
            ) as resp:
                empty = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(empty["actions"], [])
        finally:
            srv.stop()

    def test_firefox_webext_manifest_if_present(self):
        root = Path(__file__).resolve().parents[1] / "bridges" / "firefox_webext"
        if not root.is_dir():
            self.skipTest("bridges/firefox_webext excluded in clean core export")
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest.get("manifest_version"), 2)
        for fname in ("background.js", "popup.html", "popup.js", "README.md"):
            self.assertTrue((root / fname).is_file(), f"Missing {fname}")

    def test_xeyes_gaze_and_context_tracker(self):
        self.assertEqual(compute_gaze_vector(150, 150, 100, 100, 100, 100), (0.0, 0.0))
        nx, ny = compute_gaze_vector(9000, -9000, 100, 100, 100, 100)
        self.assertEqual((nx, ny), (1.0, -1.0))

        self.assertEqual(probe_global_pointer(runner=lambda _cmd: "X=412\nY=289\nSCREEN=0\n"), (412, 289))
        self.assertIsNone(probe_global_pointer(runner=lambda _cmd: "bad output"))

        self.assertEqual(classify_screen_zone(960, 540, 1920, 1080), "center")
        self.assertEqual(classify_screen_zone(1800, 540, 1920, 1080), "mid-right")

        tr = InteractionContextTracker()
        tr.note_active_window("Mozilla Firefox", wm_class="Firefox")
        tr.update_pointer(100, 100, 1920, 1080, now=1.0)
        tr.update_pointer(550, 400, 1920, 1080, now=2.0)
        tr.note_click(button=1, x=550, y=400, now=2.1)
        tr.note_click(button=1, x=550, y=400, now=2.5)
        self.assertEqual(tr.clicks_last_window(15.0, now=3.0), 2)
        digest = tr.format_context_digest(now=3.0)
        self.assertIn("Pointer:", digest)
        self.assertIn("2 clicks/15s", digest)
        self.assertIn("Window: Firefox", digest)

    def test_dandy_voice_bank_and_pipeline(self):
        self.assertIn("dandy", VOICE_MODES)
        self.assertIn("dandy", SENTENCE_VOICE_MODES)
        with tempfile.TemporaryDirectory() as tmp:
            rooms_dir = Path(tmp) / "rooms"
            bank = build_dandy_wav_bank("firefox", rooms_dir=rooms_dir, prefer_cli_tts=False)
            self.assertGreaterEqual(len(bank), 8)
            for path in bank.values():
                ch, sw, sr, frames = _read_wav_info(path)
                self.assertEqual((ch, sw), (1, 2))
                self.assertGreater(sr, 0)
                self.assertGreater(frames, 0)

            called_tokens = []

            def _fake_tts(tok, dest: Path):
                called_tokens.append(tok)
                synthesize_genre_snippet_wav("classic", dest, text=tok)

            build_dandy_wav_bank("gimp", rooms_dir=rooms_dir, tts_fn=_fake_tts, overwrite=True)
            self.assertGreaterEqual(len(called_tokens), 6)

            toks_q, inf_q = select_dandy_clips_for_text("krita", "Are you drawing me like that?")
            self.assertEqual(inf_q, "question")
            self.assertGreaterEqual(len(toks_q), 2)
            _toks_e, inf_e = select_dandy_clips_for_text("cachyos", "Nice work!")
            self.assertEqual(inf_e, "exclaim")

            out_wav = Path(tmp) / "dandy_out.wav"
            res = synthesize_dandy_utterance("firefox", "Wait, check this tab?", out_wav, rooms_dir=rooms_dir)
            self.assertIsNotNone(res)
            dest, dur_s, label = res
            self.assertEqual(label, "dandy_filler")
            self.assertGreater(dur_s, 0.1)
            self.assertGreater(_read_wav_info(dest)[3], 100)

            layers = ensure_builtin_voice_layers()
            self.assertIn("dandy_filler", layers["synth"])
            pipe = run_voice_pipeline(
                "Hello there!",
                phoneme_layer="ipa_basic",
                synth_layer="dandy_filler",
                context={"app_id": "firefox", "rooms_dir": rooms_dir, "out_wav": Path(tmp) / "pipe_dandy.wav"},
            )
            self.assertEqual(pipe["synth_output"]["engine"], "dandy_filler")
            self.assertTrue(Path(pipe["synth_output"]["wav_path"]).is_file())

    def test_music_snippets_all_genres_and_user_override(self):
        self.assertIn("music_snippets", VOICE_MODES)
        self.assertIn("music_snippets", SENTENCE_VOICE_MODES)
        self.assertEqual(resolve_music_genre("firefox", "auto"), "jazz")
        self.assertEqual(resolve_music_genre("cachyos", "auto"), "dnb")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            for genre in MUSIC_GENRES:
                dest = tmp_p / f"{genre}.wav"
                wav_p, dur_s = synthesize_genre_snippet_wav(genre, dest, mood="happy", text="Test riff")
                self.assertGreater(dur_s, 0.3)
                ch, sw, _sr, frames = _read_wav_info(wav_p)
                self.assertEqual((ch, sw), (1, 2))
                self.assertGreater(frames, 1000)

            rooms_dir = tmp_p / "rooms"
            custom_dir = rooms_dir / "firefox" / "sounds" / "snippets" / "jazz"
            custom_dir.mkdir(parents=True, exist_ok=True)
            custom_wav = custom_dir / "my_rhodes.wav"
            synthesize_genre_snippet_wav("jazz", custom_wav, mood="idle", text="custom")
            found = discover_user_snippets("firefox", "jazz", rooms_dir=rooms_dir)
            self.assertEqual(found, [custom_wav])

            out_u = tmp_p / "user_out.wav"
            res = render_music_snippet_sentence_wav(
                "firefox", "Check tabs", out_u, genre="auto", rooms_dir=rooms_dir
            )
            self.assertIsNotNone(res)
            self.assertEqual(res[2], "music_user:jazz")
            self.assertTrue(res[0].is_file())

            layers = ensure_builtin_voice_layers()
            self.assertIn("music_snippets", layers["synth"])
            pipe = run_voice_pipeline(
                "Groovy!",
                synth_layer="music_snippets",
                context={"app_id": "firefox", "genre": "synth", "out_wav": tmp_p / "pipe_m.wav"},
            )
            self.assertEqual(pipe["synth_output"]["engine"], "music_snippets")
            self.assertEqual(pipe["synth_output"]["genre"], "synth")

    def test_wasu_physics_paper_doll_engine(self):
        self.assertIn("wasu_physics", SPRITE_ENGINE_REGISTRY)
        self.assertIn("wasu_physics", MOTION_STYLES)
        eng = create_sprite_engine("wasu_physics")
        rig = {
            "canvas_w": 200,
            "canvas_h": 240,
            "parts": [
                {"id": "body", "base_w": 80, "base_h": 120, "pivot": [0.5, 0.9], "attach": [0.5, 0.9], "motion": "torso_slide", "z": 1, "file": "body.png"},
                {"id": "head", "parent": "body", "base_w": 64, "base_h": 64, "pivot": [0.5, 0.8], "attach": [0.5, 0.2], "motion": "head_bob", "z": 3, "joint_pin": "paper_tab", "file": "head.png"},
                {"id": "tail", "parent": "body", "base_w": 40, "base_h": 50, "pivot": [0.1, 0.5], "attach": [0.8, 0.7], "motion": "tail_wag", "z": 0, "joint_pin": "brass_brad", "file": "tail.png"},
            ],
        }
        sm = _FakeSM(mood="idle", speaking=True, talk_mouth_open=True, elapsed_s=0.1)
        for i in range(18):
            sm.elapsed_s += 0.02
            eng.step(0.02, sm, rig=rig)
        self.assertGreater(eng.pull_y, 0.2)

        # Hard poke triggers mechanical stop-pin clamp and bounce count
        eng.poke(fx=180.0, fy=-400.0)
        for _ in range(30):
            eng.step(0.016, sm, rig=rig)
            self.assertGreaterEqual(eng.pull_y, eng.stop_min)
            self.assertLessEqual(eng.pull_y, eng.stop_max)
        self.assertGreater(eng.stop_hits, 0)

        # Drag inertia excites dangling parts
        eng.inject_motion(160.0, -40.0, dt=0.033)
        eng.step(0.02, sm, rig=rig)
        eng.set_look_target(0.8, -0.3)
        eng.step(0.02, sm, rig=rig)

        solved = eng.solve_rig(rig, sm, target_w=200, target_h=240, anchor_x=100, anchor_y=210)
        by_id = {d["id"]: d for d in solved}
        self.assertEqual(set(by_id.keys()), {"body", "head", "tail"})
        for item in solved:
            self.assertTrue(item["paper_shadow"])
            self.assertLessEqual(abs(item["scale_x"]), 1.0)
            self.assertGreaterEqual(abs(item["scale_x"]), 0.06)
            self.assertEqual(item["scale_y"], 1.0)
        self.assertIsNotNone(by_id["tail"]["linkage_bar"])
        self.assertEqual(by_id["tail"]["joint_pin"], "brass_brad")
        self.assertEqual(by_id["head"]["joint_pin"], "paper_tab")

    def test_format_app_state_browser_and_generic(self):
        from companion.brain import format_app_state

        ff_state = {
            "app": "firefox",
            "source": "firefox_webext",
            "privacy_mode": "naked",
            "tab_count": 3,
            "window_count": 2,
            "audible_count": 1,
            "active_title": "Programs Index",
            "active_domain": "nnc.eeppy.me",
            "active_url": "https://nnc.eeppy.me/programs",
            "top_domains": [{"domain": "nnc.eeppy.me", "count": 2}],
            "open_tabs": [
                {
                    "title": "Programs Index",
                    "url": "https://nnc.eeppy.me/programs",
                    "active": True,
                    "focused": True,
                    "audible": False,
                },
                {
                    "title": "Radio Stream",
                    "url": "https://example.org/radio",
                    "active": False,
                    "audible": True,
                },
            ],
            "active_page_text": "Welcome to programs.",
            "interaction_cue": "Pointer: center | 1 click/15s",
        }
        ff_txt = format_app_state(ff_state, app_id="firefox")
        self.assertNotIn("[Untitled]", ff_txt)
        for expected in (
            "App=firefox",
            "Privacy=naked",
            "Tabs=3",
            "Windows=2",
            "Programs Index",
            "nnc.eeppy.me",
            "https://nnc.eeppy.me/programs",
            "[FOCUSED]",
            "[audible]",
            "Welcome to programs.",
            "Interaction Cue: Pointer: center | 1 click/15s",
        ):
            self.assertIn(expected, ff_txt)

        gen_txt = format_app_state(
            {"app": "audacity", "summary": "Recording track 1", "interaction_cue": "Pointer: left"},
            app_id="audacity",
        )
        self.assertNotIn("[Untitled]", gen_txt)
        self.assertIn("App=audacity", gen_txt)
        self.assertIn("Recording track 1", gen_txt)
        self.assertIn("Interaction Cue: Pointer: left", gen_txt)


if __name__ == "__main__":
    unittest.main()
