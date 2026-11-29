"""The chimera-studio command line."""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from chimera_studio.evaluate import evaluate
from chimera_studio.render import RenderError, render
from chimera_studio.separate import SeparateError, separate
from chimera_studio.split import SplitError, split
from chimera_studio.transcribe.pipeline import TranscribeError, transcribe
from chimera_studio.upstream import PATCHES, VENDOR
from chimera_studio.vendor import PatchError, apply_patches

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
    tp = stages["transcribe"]
    tp.add_argument("work", type=Path, help="work directory holding stems/")
    tp.add_argument("--lyrics", type=Path, help="lyrics text file (UTF-8); without it the vocals sing 'la'")
    rp = stages["render"]
    rp.add_argument("work", type=Path, help="work directory holding voices/")
    rp.add_argument("--body", action="append", default=[], metavar="NAME=BODY", help="a voice's body: male, female or child (default female)")
    sl = sub.add_parser("split", help="split scores into one singer per file (parts, voices, chord lines; drums to beatbox hits)")
    sl.add_argument("scores", type=Path, nargs="+", help="MusicXML scores (.musicxml, .xml or .mxl)")
    sl.add_argument("--work", type=Path, required=True, help="work directory; writes WORK/voices/")
    ev = sub.add_parser("evaluate", help="compare each score with the stem it came from")
    ev.add_argument("work", type=Path)
    ap = sub.add_parser("apply-patches", help="apply patches/ to the upstream submodule")
    ap.add_argument("--repo", type=Path, default=VENDOR)
    ap.add_argument("--patches", type=Path, default=PATCHES)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "split":
        try:
            result = split(args.scores, args.work)
        except (OSError, ET.ParseError, zipfile.BadZipFile, SplitError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        for name, path in result.voices.items():
            print(f"{name}\t{path}")
        for name, path in result.drums.items():
            print(f"{name} (drums)\t{path}")
        return 0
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
    if args.command == "render":
        if any("=" not in b for b in args.body):
            print("error: --body takes name=body, e.g. --body bass=male", file=sys.stderr)
            return 1
        try:
            result = render(args.work, dict(b.split("=", 1) for b in args.body))
        except RenderError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        for name, (wav, _) in result.parts.items():
            print(f"{name}\t{wav}")
        print(f"mix\t{result.mix}")
        if result.skipped:
            print(f"skipped (drums, not rendered yet): {', '.join(result.skipped)}", file=sys.stderr)
        return 0
    if args.command == "evaluate":
        try:
            report = evaluate(args.work)
        except FileNotFoundError as e:
            print(f"error: {e.filename}: missing; run transcribe first", file=sys.stderr)
            return 1
        print(f"{'stem':<8} {'notes':>6} {'recall':>8} {'false+':>8} {'pitch':>8} {'chroma':>8}")
        for name, m in report.items():
            cells = [m.voicing_recall, m.voicing_false_alarm, m.raw_pitch_accuracy, m.raw_chroma_accuracy]
            print(f"{name:<8} {m.notes:>6} " + " ".join(f"{c:>8.1%}" for c in cells))
        return 0
    if args.command == "transcribe":
        try:
            lyrics = args.lyrics.read_text(encoding="utf-8") if args.lyrics else None
            result = transcribe(args.work, lyrics)
        except (OSError, TranscribeError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        for name, path in result.scores.items():
            print(f"{name}\t{path}")
        if result.skipped:
            print(f"skipped: {', '.join(result.skipped)}", file=sys.stderr)
        if result.leftover:
            text = " ".join(s.text for s in result.leftover)
            print(f"warning: {len(result.leftover)} syllable(s) left over after the last note: {text}", file=sys.stderr)
        return 0
    print(f"{args.command}: not implemented yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
