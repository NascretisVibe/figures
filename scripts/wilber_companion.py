#!/usr/bin/env python3
"""Launch the standalone X-tan / Wilber multi-app Companion."""

import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from companion.app import run_companion_app  # noqa: E402
from companion.profiles import list_profile_ids  # noqa: E402


def main():
    parser = argparse.ArgumentParser(
        description="Launch the X-tan / Wilber Companion overlay and chat window."
    )
    parser.add_argument(
        "--app",
        choices=list_profile_ids(),
        default=None,
        help="Initial active app profile (default: auto from config)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Localhost IPC port (default from config: 18421)",
    )
    parser.add_argument(
        "--windowed",
        action="store_true",
        help="Use normal window decorations on the mascot overlay",
    )
    parser.add_argument(
        "--no-mascot",
        action="store_true",
        help="Start in chat-only mode without the floating mascot window",
    )
    parser.add_argument(
        "--mascot-only",
        action="store_true",
        help="Start mascot-first with Chat window hidden (reopen via double-click or right-click)",
    )
    parser.add_argument(
        "--character-dir",
        default=None,
        help="Override character pack directory containing character.json",
    )
    args = parser.parse_args()
    run_companion_app(
        initial_app=args.app,
        port=args.port,
        windowed=args.windowed,
        show_mascot=not args.no_mascot,
        show_chat=not args.mascot_only,
        character_dir=args.character_dir,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
