"""Tests for inline media attachments (image/audio/video/PDF) and multimodal tool-loop wiring."""

import base64
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
SHARED_DIR = REPO_ROOT / "shared"
if str(SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_DIR))

from ai_lab import providers  # noqa: E402
from companion.brain import ask_companion  # noqa: E402
from companion.media import (  # noqa: E402
    MediaAttachmentError,
    format_media_badges,
    load_media_bytes,
    load_media_file,
    parse_file_uris,
)


def _make_png_bytes(size=(64, 48), color=(40, 120, 220)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


class MediaAttachmentsTests(unittest.TestCase):
    def test_load_image_audio_video_bmp_and_resize(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # Oversized PNG gets resized to max_image_dim
            big_png = root / "window_shot.png"
            Image.new("RGB", (2400, 1200), (20, 40, 80)).save(big_png, format="PNG")
            item_img = load_media_file(big_png, max_image_dim=800)
            self.assertEqual(item_img["kind"], "image")
            self.assertEqual(item_img["mime_type"], "image/png")
            raw_out = base64.b64decode(item_img["data"])
            with Image.open(io.BytesIO(raw_out)) as resized:
                self.assertLessEqual(max(resized.size), 800)

            # BMP is converted to Gemini-compatible PNG
            bmp_path = root / "capture.bmp"
            Image.new("RGB", (32, 32), (200, 100, 50)).save(bmp_path, format="BMP")
            item_bmp = load_media_file(bmp_path)
            self.assertEqual(item_bmp["mime_type"], "image/png")
            self.assertEqual(item_bmp["kind"], "image")

            # Audio & Video
            mp3_path = root / "voice_note.mp3"
            mp3_path.write_bytes(b"ID3" + b"\x00" * 128)
            item_aud = load_media_file(mp3_path)
            self.assertEqual(item_aud["kind"], "audio")
            self.assertEqual(item_aud["mime_type"], "audio/mpeg")

            mp4_path = root / "clip.mp4"
            mp4_path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)
            item_vid = load_media_file(mp4_path)
            self.assertEqual(item_vid["kind"], "video")
            self.assertEqual(item_vid["mime_type"], "video/mp4")

            # Unsupported extension raises MediaAttachmentError
            bad_path = root / "notes.xyz"
            bad_path.write_text("nope", encoding="utf-8")
            with self.assertRaises(MediaAttachmentError):
                load_media_file(bad_path)

            # Size limit raises MediaAttachmentError
            with self.assertRaises(MediaAttachmentError):
                load_media_file(mp4_path, max_bytes=10)

            badges = format_media_badges([item_img, item_aud])
            self.assertIn("window_shot.png", badges)
            self.assertIn("voice_note.mp3", badges)
            self.assertNotIn(item_img["data"], badges)

    def test_clipboard_bytes_and_file_uri_parsing(self):
        png_bytes = _make_png_bytes((40, 40))
        item = load_media_bytes(png_bytes, name="clipboard_1.png", mime_type="image/png")
        self.assertEqual(item["name"], "clipboard_1.png")
        self.assertEqual(item["kind"], "image")
        self.assertGreater(item["size_bytes"], 0)

        uris = ["file:///tmp/my%20screenshot.png", "file:///home/user/clip.mp4"]
        parsed = parse_file_uris(uris)
        self.assertEqual(parsed, ["/tmp/my screenshot.png", "/home/user/clip.mp4"])

    def test_gemini_agent_turn_sends_inline_media_and_calls_tools(self):
        seen_payloads = []

        def fake_http_json(_url, method="POST", payload=None, **_kwargs):
            seen_payloads.append(json.loads(json.dumps(payload)))
            if len(seen_payloads) == 1:
                return {
                    "candidates": [
                        {
                            "content": {
                                "role": "model",
                                "parts": [
                                    {
                                        "functionCall": {
                                            "name": "list_files",
                                            "args": {"path": "."},
                                        }
                                    }
                                ],
                            }
                        }
                    ]
                }
            return {
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"text": '{"mood":"happy","text":"Nice puppet!"}'}],
                        }
                    }
                ]
            }

        with patch.object(providers, "_http_json", side_effect=fake_http_json):
            res = providers.gemini_agent_turn(
                api_key="fake-key",
                model="gemini-4-neon",
                system_prompt="You are Kami.",
                user_prompt="Check my window size.",
                tool_declarations=[{"name": "list_files", "description": "list", "parameters": {"type": "object"}}],
                tool_executor=lambda n, a: {"ok": True, "entries": ["companion/"]},
                media_items=[{"mime_type": "image/png", "data": "ZmFrZQ=="}],
            )

        self.assertEqual(len(seen_payloads), 2)
        first_parts = seen_payloads[0]["contents"][0]["parts"]
        self.assertEqual(first_parts[0]["inlineData"]["mimeType"], "image/png")
        self.assertEqual(first_parts[0]["inlineData"]["data"], "ZmFrZQ==")
        self.assertIn("Check my window size.", first_parts[1]["text"])
        self.assertEqual(len(res["tool_calls"]), 1)
        self.assertIn("Nice puppet!", res["text"])

    def test_ask_companion_kami_tool_loop_gets_media_and_audio_falls_back_from_deepseek(self):
        cfg = {
            "companion_provider": "deepseek",
            "companion_general_model": "deepseek-flash",
            "companion_escalate_model": "gemini-4-helium",
            "companion_orchestrator_provider": "gemini",
            "companion_orchestrator_model": "gemini-4-neon",
            "api_keys": {"gemini": "fake-key", "deepseek": "fake-ds"},
        }
        seen_agent = {}

        def fake_agent_loop(**kwargs):
            seen_agent.update(kwargs)
            return {
                "text": '{"mood":"happy","text":"Saw the screenshot and checked code.","memory_note":"","actions":[]}',
                "thinking": "",
                "tool_calls": [],
                "latency_ms": 50,
            }

        img_item = load_media_bytes(_make_png_bytes(), name="kami_win.png", mime_type="image/png")
        res_kami = ask_companion(
            user_message="",
            app_id="pepako_puppet",
            config=cfg,
            media_attachments=[img_item],
            use_orchestrator=True,
            allow_agent_tools=True,
            memory_text="# Mem\n",
            agent_loop_fn=fake_agent_loop,
        )
        self.assertEqual(seen_agent["model"], "gemini-4-neon")
        self.assertEqual(len(seen_agent["media_items"]), 1)
        self.assertEqual(seen_agent["media_items"][0]["mime_type"], "image/png")
        self.assertIn("kami_win.png", seen_agent["user_prompt"])
        self.assertTrue(res_kami["meta"]["used_vision"])
        self.assertEqual(res_kami["meta"]["media_count"], 1)

        # Audio attachment on DeepSeek companion falls back to Gemini multimodal
        seen_mm = {}

        def fake_mm(**kwargs):
            seen_mm.update(kwargs)
            return {
                "text": '{"mood":"idle","text":"Heard the clip.","memory_note":""}',
                "thinking": "",
                "latency_ms": 40,
            }

        aud_item = load_media_bytes(b"RIFF\x00\x00\x00\x00WAVE", name="test.wav", mime_type="audio/wav")
        res_aud = ask_companion(
            user_message="listen to this",
            app_id="audacity",
            config=cfg,
            media_attachments=[aud_item],
            use_orchestrator=False,
            allow_agent_tools=False,
            memory_text="# Mem\n",
            multimodal_fn=fake_mm,
        )
        self.assertEqual(seen_mm["provider"], "gemini")
        self.assertEqual(seen_mm["model"], "gemini-4-helium")
        self.assertEqual(seen_mm["images"][0]["mime_type"], "audio/wav")
        self.assertEqual(res_aud["text"], "Heard the clip.")


if __name__ == "__main__":
    unittest.main()
