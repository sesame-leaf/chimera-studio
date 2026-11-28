"""Notes as heard (seconds) and as written (grid units)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Note:
    """A note heard in a stem: start and end in seconds, pitch as a MIDI number."""

    start: float
    end: float
    midi: int


@dataclass(frozen=True)
class Lyric:
    """A sung syllable. `syllabic` is MusicXML's: single, begin, middle or end."""

    text: str
    syllabic: str = "single"


@dataclass(frozen=True)
class GridNote:
    """A written note: start and length in grid units from the score's start."""

    start: int
    length: int
    midi: int
    lyric: Lyric | None = None
