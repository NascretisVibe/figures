"""Unit tests for read-only CachyOS-tan system tools and privacy blocklist."""

from pathlib import Path
import sys
import tempfile
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.cachyos_tools import (  # noqa: E402
    collect_disk_usage,
    collect_failed_services,
    collect_pending_updates,
    collect_system_summary,
    is_path_blocked,
    safe_list_directory,
)


def _fake_runner_map(mapping):
    def _run(cmd, **_kw):
        key = tuple(cmd)
        if key in mapping:
            code, out = mapping[key]
            return types.SimpleNamespace(returncode=code, stdout=out, stderr="")
        return types.SimpleNamespace(returncode=1, stdout="", stderr="")

    return _run


class TestCachyOSTools(unittest.TestCase):
    def test_privacy_blocklist_defaults_subdirs_and_symlinks(self):
        self.assertTrue(is_path_blocked("~/.ssh/id_ed25519"))
        self.assertTrue(is_path_blocked("~/.config/ai_gimp_addons/config.json"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secret = root / "private_drive"
            secret.mkdir()
            inner = secret / "stash"
            inner.mkdir()
            public = root / "public"
            public.mkdir()
            (public / "notes.txt").write_text("hi", encoding="utf-8")
            link = root / "innocent_link"
            link.symlink_to(secret)

            blocked = [str(secret)]
            self.assertTrue(is_path_blocked(secret, blocked))
            self.assertTrue(is_path_blocked(inner, blocked))
            self.assertTrue(is_path_blocked(link, blocked))
            self.assertFalse(is_path_blocked(public, blocked))

            res_blocked = safe_list_directory(link, blocked_paths=blocked)
            self.assertTrue(res_blocked["blocked"])
            self.assertEqual(res_blocked["entries"], [])

            res_ok = safe_list_directory(public, blocked_paths=blocked)
            self.assertFalse(res_ok["blocked"])
            self.assertIn("notes.txt", res_ok["entries"])

    def test_disk_usage_redacts_blocked_mounts(self):
        df_out = (
            "Filesystem Type Size Used Avail Use% Mounted on\n"
            "/dev/nvme0n1p2 ext4 200G 80G 110G 42% /\n"
            "/dev/sda1 ext4 2T 1.2T 800G 60% /mnt/big_secret\n"
            "tmpfs tmpfs 8G 1M 8G 1% /tmp\n"
        )
        runner = _fake_runner_map({("df", "-hPT"): (0, df_out)})
        res = collect_disk_usage(blocked_paths=["/mnt/big_secret"], runner=runner)
        self.assertEqual(res["hidden_count"], 1)
        self.assertEqual([m["mount"] for m in res["mounts"]], ["/"])
        self.assertNotIn("big_secret", res["summary"])
        self.assertIn("hidden by privacy blocklist", res["summary"])

    def test_system_summary_updates_and_services(self):
        runner = _fake_runner_map(
            {
                ("uname", "-r"): (0, "6.14.0-cachyos\n"),
                ("pacman", "-Q"): (0, "linux 1\ngimp 3\n"),
                ("checkupdates",): (0, "gimp 3.2.8 -> 3.2.9\nmesa 1 -> 2\n"),
                ("systemctl", "--failed", "--no-pager", "--plain", "--no-legend"): (0, ""),
                ("systemctl", "--user", "--failed", "--no-pager", "--plain", "--no-legend"): (
                    0,
                    "foo.service loaded failed failed Foo\n",
                ),
            }
        )
        sys_sum = collect_system_summary(runner=runner)
        self.assertEqual(sys_sum["kernel"], "6.14.0-cachyos")
        self.assertIn("RAM:", sys_sum["summary"])

        upd = collect_pending_updates(runner=runner)
        self.assertEqual(upd["installed_count"], 2)
        self.assertEqual(upd["pending_count"], 2)
        self.assertIn("gimp", upd["summary"])

        svc = collect_failed_services(runner=runner)
        self.assertEqual(svc["system_failed"], [])
        self.assertEqual(svc["user_failed"], ["foo.service"])
        self.assertIn("foo.service", svc["summary"])


if __name__ == "__main__":
    unittest.main()
