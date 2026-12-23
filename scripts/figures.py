#!/usr/bin/env python3
"""Primary CLI launcher for Figures (modular desktop companion host)."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED_DIR = REPO_ROOT / "shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))


def main(argv: list[str] | None = None) -> int:
    from companion.profiles import list_profile_ids

    parser = argparse.ArgumentParser(
        description="Launch Figures — modular desktop companion overlay, chat window, and IPC server."
    )
    parser.add_argument(
        "--app",
        choices=list_profile_ids(),
        default=None,
        help="Initial active companion profile (default: auto from config).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Localhost IPC port (default from config: 18421).",
    )
    parser.add_argument(
        "--windowed",
        action="store_true",
        help="Use normal window decorations on the mascot overlay.",
    )
    parser.add_argument(
        "--no-mascot",
        action="store_true",
        help="Start in chat-only mode without the floating mascot window.",
    )
    parser.add_argument(
        "--mascot-only",
        action="store_true",
        help="Start mascot-first with chat window hidden.",
    )
    parser.add_argument(
        "--character-dir",
        default=None,
        help="Override character pack directory containing character.json.",
    )
    parser.add_argument(
        "--base-only",
        action="store_true",
        help="Load only core Kami plus installed external packs.",
    )
    parser.add_argument(
        "--sandbox",
        default=None,
        help="Run with isolated rooms/ and packs/ inside this directory.",
    )
    parser.add_argument(
        "--safe-mode",
        action="store_true",
        help="Start in Safe Mode with all extensions paused.",
    )
    parser.add_argument(
        "--xwayland",
        action="store_true",
        help="Force GDK_BACKEND=x11 before importing GTK (helps always-on-top/roaming on KDE Plasma Wayland).",
    )
    args = parser.parse_args(argv)

    if args.xwayland:
        os.environ["GDK_BACKEND"] = "x11"

    from companion.app import run_companion_app

    run_companion_app(
        initial_app=args.app,
        port=args.port,
        windowed=args.windowed,
        show_mascot=not args.no_mascot,
        show_chat=not args.mascot_only,
        character_dir=args.character_dir,
        base_only=bool(args.base_only),
        sandbox_dir=args.sandbox,
        safe_mode=bool(args.safe_mode),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
