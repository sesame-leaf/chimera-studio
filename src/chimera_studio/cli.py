"""The chimera-studio command line."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from chimera_studio.separate import SeparateError, separate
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
    stages = {name: sub.add_parser(name, help=help) for name, help in STAGES.items()}
    sp = stages["separate"]
    sp.add_argument("song", type=Path)
    sp.add_argument("--work", type=Path, help="work directory (default: the song's name)")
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
    if args.command == "separate":
        try:
            stems = separate(args.song, args.work or Path(args.song.stem))
        except SeparateError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        for name, path in stems.items():
            print(f"{name}\t{path}")
        return 0
    print(f"{args.command}: not implemented yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
