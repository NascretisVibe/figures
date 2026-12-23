"""Unit tests for Wilber Sandbox Demo IPC queue endpoints."""

import json
import sys
from pathlib import Path
import unittest
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.server import CompanionIPCServer  # noqa: E402


class TestWilberDemoIPCQueue(unittest.TestCase):
    def test_queue_peek_and_consume_demo(self):
        srv = CompanionIPCServer(host="127.0.0.1", port=0)
        port = srv.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            # Empty initially
            with opener.open(f"http://127.0.0.1:{port}/pending-demo?consume=1", timeout=2) as r:
                self.assertEqual(json.loads(r.read().decode("utf-8")), {"ok": True, "pending": None})

            # Queue via POST /queue-demo
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/queue-demo",
                data=json.dumps({"demo_id": "vignette_focus", "note": "soft corners"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(req, timeout=2) as r:
                body = json.loads(r.read().decode("utf-8"))
                self.assertTrue(body["ok"])
                self.assertEqual(body["pending"]["demo_id"], "vignette_focus")

            # Peek without consuming
            with opener.open(f"http://127.0.0.1:{port}/pending-demo?consume=0", timeout=2) as r:
                peek = json.loads(r.read().decode("utf-8"))
                self.assertEqual(peek["pending"]["demo_id"], "vignette_focus")

            # Consume clears queue
            with opener.open(f"http://127.0.0.1:{port}/pending-demo?consume=1", timeout=2) as r:
                got = json.loads(r.read().decode("utf-8"))
                self.assertEqual(got["pending"]["demo_id"], "vignette_focus")
                self.assertEqual(got["pending"]["note"], "soft corners")

            with opener.open(f"http://127.0.0.1:{port}/pending-demo?consume=1", timeout=2) as r:
                after = json.loads(r.read().decode("utf-8"))
                self.assertIsNone(after["pending"])
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main()
