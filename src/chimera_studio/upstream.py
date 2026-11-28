"""Where the upstream chimera-vocal-synth checkout and its builds live."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENDOR = ROOT / "vendor" / "chimera-vocal-synth"
PATCHES = ROOT / "patches"
CHIMERA = VENDOR / "target" / "release" / "chimera"
MUSICXML_TO_NOTES = VENDOR / "tools" / "musicxml-to-notes.ts"
