"""The chimera-studio command line."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from chimera_studio.vendor import PatchError, apply_patches

ROOT = Path(__file__).resolve().parents[2]
VENDOR = ROOT / "vendor" / "chimera-vocal-synth"
PATCHES = ROOT / "patches"

STAGES = {
    "separate": "split a song into stems",
    "transcribe": "turn stems into MusicXML scores",
    "render": "sing every score with CHIMERA (WAV and .tele per part, and the mix)",
    "video": "render .tele files as alpha-channel video",
    "all": "run every stage on a song",
}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="chimera-studio", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True, metavar="command")
    for name, help in STAGES.items():
        sub.add_parser(name, help=help)
    ap = sub.add_parser("apply-patches", help="apply patches/ to the upstream submodule")
    ap.add_argument("--repo", type=Path, default=VENDOR)
    ap.add_argument("--patches", type=Path, default=PATCHES)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "apply-patches":
        try:
            result = apply_patches(args.repo, args.patches)
        except PatchError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        for name in result.applied:
            print(f"applied {name}")
        for name in result.skipped:
            print(f"skipped {name} (already applied)")
        return 0
    print(f"{args.command}: not implemented yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
