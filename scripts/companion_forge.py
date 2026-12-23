#!/usr/bin/env python3
"""CLI for Companion Forge, .companionpack.zip bundles, and self-hosted server index.json."""

import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
SHARED_DIR = REPO_ROOT / "shared"
if str(SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_DIR))

from ai_lab.config import get_api_key, load_config  # noqa: E402
from companion.forge import BRIDGE_KINDS, forge_companion_pack  # noqa: E402
from companion.pack_manager import (  # noqa: E402
    build_pack_server_index,
    discover_external_packs,
    export_companion_pack,
    install_companion_pack_zip,
    install_remote_pack,
)


def main():
    parser = argparse.ArgumentParser(description="Forge, bundle, and publish desktop companion packs.")
    parser.add_argument("--list", action="store_true", help="List installed external companion packs")
    parser.add_argument("--forge", metavar="NAME", help="Forge a new companion pack via Helium AI")
    parser.add_argument("--subject", default="", help="App/subject for --forge")
    parser.add_argument("--vibe", default="", help="Personality/vibe notes for --forge")
    parser.add_argument("--voice-mode", default="auto", help="Preferred voice mode for --forge")
    parser.add_argument("--offline", action="store_true", help="Use offline blueprint template (0 API cost)")
    parser.add_argument("--ai-sprites", action="store_true", help="Attempt Nano Banana base sprite generation")
    parser.add_argument(
        "--rag",
        action="append",
        default=[],
        metavar="SRC",
        help="Repeatable RAG source: local file/dir, http(s) URL, or 'cmd:<tool> --help'",
    )
    parser.add_argument("--bridge", action="store_true", help="Scaffold an app state bridge in <pack>/bridge/")
    parser.add_argument("--bridge-kind", choices=BRIDGE_KINDS, default="auto", help="Bridge template kind")
    parser.add_argument("--package-out", metavar="ZIP", help="Auto-export forged pack to .companionpack.zip")
    parser.add_argument("--export", metavar="IDS", help="Comma-separated companion IDs to export")
    parser.add_argument("--out", metavar="PATH", help="Output path for --export or --build-index")
    parser.add_argument("--bundle-name", default="", help="Bundle name for --export")
    parser.add_argument("--description", default="", help="Bundle description for --export")
    parser.add_argument("--build-index", metavar="DIR", help="Build static index.json for .companionpack.zip files in DIR")
    parser.add_argument("--base-url", default="", help="Public server/GitHub base URL for --build-index")
    parser.add_argument("--install", metavar="PATH_OR_URL", help="Install a local zip or http(s) companion pack URL")
    args = parser.parse_args()

    if args.list:
        packs = discover_external_packs()
        if not packs:
            print("No external companion packs installed.")
        for pid, prof in packs.items():
            print(f"- {pid}: {prof['display_name']} ({prof['pack_dir']})")
        return 0

    if args.forge:
        cfg = load_config()
        api_key = "" if args.offline else get_api_key(cfg, "gemini")
        res = forge_companion_pack(
            name=args.forge,
            subject=args.subject,
            vibe=args.vibe,
            voice_mode=args.voice_mode,
            api_key=api_key,
            model=cfg.get("companion_escalate_model") or "gemini-4-helium",
            generate_ai_sprites=args.ai_sprites,
            rag_sources=args.rag or None,
            include_bridge=args.bridge,
            bridge_kind=args.bridge_kind,
            package_zip_path=args.package_out,
        )
        print(f"Forged '{res['app_id']}' ({res['sprites_source']}) -> {res['pack_dir']}")
        if res.get("rag_result"):
            rr = res["rag_result"]
            print(f"  RAG docs: {len(rr['files'])} file(s), {len(rr['errors'])} error(s)")
        if res.get("bridge_result"):
            br = res["bridge_result"]
            print(f"  Bridge ({br['bridge_kind']}): {br['script_path']}")
        if res.get("package_zip"):
            pz = res["package_zip"]
            print(f"  Packaged: {pz['zip_path']} ({pz['size_bytes']} bytes)")
        return 0

    if args.export:
        if not args.out:
            parser.error("--export requires --out <file.companionpack.zip>")
        ids = [s.strip() for s in args.export.split(",") if s.strip()]
        res = export_companion_pack(
            app_ids=ids,
            out_zip_path=args.out,
            bundle_name=args.bundle_name,
            description=args.description,
        )
        print(f"Exported {len(res['companions'])} companion(s) -> {res['zip_path']} (sha256={res['sha256'][:12]}...)")
        return 0

    if args.build_index:
        if not args.out:
            parser.error("--build-index requires --out <index.json>")
        zips = sorted(Path(args.build_index).glob("*.zip"))
        doc = build_pack_server_index(zips, base_url=args.base_url, out_path=args.out)
        print(f"Wrote registry index with {len(doc['packs'])} pack(s) -> {args.out}")
        return 0

    if args.install:
        target = args.install.strip()
        if target.startswith(("http://", "https://")):
            res = install_remote_pack(target)
        else:
            res = install_companion_pack_zip(target)
        print(f"Installed companion pack(s): {', '.join(res['installed'])} -> {res['packs_dir']}")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
