#!/usr/bin/env python3
"""Launch Figures in clean Kami-only base/sandbox mode for testing companions & custom engines."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED_DIR = REPO_ROOT / "shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))


def _seed_demo_companion(sandbox_dir: Path) -> dict:
    from companion.studio import create_handcrafted_companion

    return create_handcrafted_companion(
        app_id="demo_bot",
        mascot_name="DemoBot",
        display_name="Demo Companion (Custom Engine)",
        process_patterns=("demo-bot",),
        display_mode="placeholder",
        accessory_id="hardhat",
        motion_style="smooth",
        stage_frame="desk",
        include_custom_engine=True,
        include_mini_app=True,
        include_interactions=True,
        packs_dir=sandbox_dir / "packs",
        rooms_dir=sandbox_dir / "rooms",
    )


def run_self_check() -> int:
    """Headless verification: base_only lists Kami, handcrafted companion + custom engine validates cleanly."""
    from companion.profiles import list_profile_ids
    from companion.studio import validate_companion

    with tempfile.TemporaryDirectory(prefix="figures_base_check_") as tmp:
        sb = Path(tmp)
        (sb / "packs").mkdir(parents=True, exist_ok=True)
        (sb / "rooms").mkdir(parents=True, exist_ok=True)

        before = list_profile_ids(include_external=True, packs_dir=sb / "packs", base_only=True)
        if before != ["pepako_puppet"]:
            print(f"FAIL: expected ['pepako_puppet'], got {before}", file=sys.stderr)
            return 1

        created = _seed_demo_companion(sb)
        if not created.get("ok"):
            print(f"FAIL: seed demo companion failed: {created}", file=sys.stderr)
            return 1

        vr = validate_companion("demo_bot", packs_dir=sb / "packs", rooms_dir=sb / "rooms")
        if not vr.get("ok"):
            print(f"FAIL: validate_companion failed: {vr}", file=sys.stderr)
            return 1

        after = list_profile_ids(include_external=True, packs_dir=sb / "packs", base_only=True)
        if after != ["pepako_puppet", "demo_bot"]:
            print(f"FAIL: expected ['pepako_puppet', 'demo_bot'], got {after}", file=sys.stderr)
            return 1

        print(f"OK: base={before} -> after={after} | {vr['summary']}")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Launch Figures with ONLY Kami pre-loaded inside an isolated sandbox directory."
    )
    parser.add_argument(
        "--sandbox",
        type=str,
        default="/tmp/figures_kami_sandbox",
        help="Isolated sandbox directory for rooms/ and packs/ (default: /tmp/figures_kami_sandbox).",
    )
    parser.add_argument("--reset", action="store_true", help="Wipe the sandbox directory before launching.")
    parser.add_argument(
        "--xwayland",
        action="store_true",
        help="Force GDK_BACKEND=x11 before importing GTK (improves always-on-top/roaming on KDE Plasma Wayland).",
    )
    parser.add_argument(
        "--seed-demo",
        action="store_true",
        help="Pre-create a demo_bot placeholder companion with hardhat + custom sprite_engine.py.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run a headless self-check verifying Kami-only listing, creation, and custom engine validation.",
    )
    parser.add_argument("--port", type=int, default=None, help="Override IPC port (default from config/18421).")
    parser.add_argument("--windowed", action="store_true", help="Use normal window decorations on the mascot.")
    parser.add_argument("--no-mascot", action="store_true", help="Start chat-only without floating mascot.")
    parser.add_argument("--mascot-only", action="store_true", help="Start mascot-first with chat hidden.")
    args = parser.parse_args(argv)

    if args.check:
        return run_self_check()

    if args.xwayland:
        os.environ["GDK_BACKEND"] = "x11"

    sb_path = Path(args.sandbox).expanduser().resolve()
    if args.reset and sb_path.exists():
        shutil.rmtree(sb_path)
    (sb_path / "rooms").mkdir(parents=True, exist_ok=True)
    (sb_path / "packs").mkdir(parents=True, exist_ok=True)

    if args.seed_demo:
        res = _seed_demo_companion(sb_path)
        print(f"Seeded demo companion: {res.get('app_id')} -> {res.get('pack_dir')}")

    from companion.app import run_companion_app

    run_companion_app(
        initial_app="pepako_puppet",
        port=args.port,
        windowed=args.windowed,
        show_mascot=not args.no_mascot,
        show_chat=not args.mascot_only,
        base_only=True,
        sandbox_dir=sb_path,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
