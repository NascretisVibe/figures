#!/usr/bin/env python3
"""Build a clean public-safe Figures repo export and/or private companion pack server folder."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SHARED_DIR = REPO_ROOT / "shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))

from companion.pack_manager import (  # noqa: E402
    export_clean_figures_repo,
    export_private_pack_server,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Export a clean copyright-safe Figures repository (keeping only original Kami/Pepako SVG "
            "and app icon) and/or package excluded mascot packs for a private static server. "
            "Never pushes or uploads anything remotely."
        )
    )
    parser.add_argument("--clean-repo", type=str, default="", help="Output directory for clean public Figures repo.")
    parser.add_argument("--pack-server", type=str, default="", help="Output directory for .companionpack.zip + index.json.")
    parser.add_argument("--base-url", type=str, default="", help="Public/private server base URL for index.json links.")
    parser.add_argument("--init-git", action="store_true", help="Initialize a local git repo + initial commit inside --clean-repo.")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing non-empty --clean-repo directory.")
    parser.add_argument("--no-groups", action="store_true", help="Skip grouped bundle_*.companionpack.zip files.")
    parser.add_argument("--no-individuals", action="store_true", help="Skip individual <app_id>.companionpack.zip files.")
    args = parser.parse_args()

    if not args.clean_repo and not args.pack_server:
        parser.error("Specify at least one of --clean-repo or --pack-server.")

    if args.clean_repo:
        res = export_clean_figures_repo(
            out_dir=args.clean_repo,
            repo_root=REPO_ROOT,
            init_git=bool(args.init_git),
            pack_server_url=args.base_url,
            overwrite=bool(args.overwrite),
        )
        print(f"Clean repo exported -> {res['out_dir']}")
        print(f"  Files copied:    {res['files_copied']}")
        print(f"  Included assets: {', '.join(res['included_assets']) or '(none)'}")
        print(f"  Excluded assets: {', '.join(res['excluded_assets']) or '(none)'}")
        print(f"  Git initialized: {res['git_initialized']}")

    if args.pack_server:
        res = export_private_pack_server(
            out_dir=args.pack_server,
            base_url=args.base_url,
            include_individuals=not args.no_individuals,
            include_groups=not args.no_groups,
        )
        print(f"Pack server built -> {res['out_dir']}")
        print(f"  Index JSON:      {res['index_path']}")
        print(f"  Pack archives:   {res['pack_count']}")
        for zp in res["zips"]:
            print(f"    - {zp.name}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
