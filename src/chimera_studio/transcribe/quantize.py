"""Heard notes (seconds) → written notes on a 16th-note grid, one note at a time."""

from __future__ import annotations

from collections.abc import Iterable

from chimera_studio.transcribe.model import GridNote, Note
from chimera_studio.transcribe.tempo import TempoMap

GRID = 4  # grid units per beat: a 16th note


def quantize(notes: Iterable[Note], tempo: TempoMap, origin: int = 0) -> list[GridNote]:
    """Snap each note's start and end to the nearest grid line, counted from beat `origin`.

    The result is monophonic: a note that starts before the previous one ends cuts the previous
    one short, and notes left with no length are dropped.
    """
    snapped = []
    for n in notes:
        start = round((tempo.to_beats(n.start) - origin) * GRID)
        end = round((tempo.to_beats(n.end) - origin) * GRID)
        if end > start:
            snapped.append(GridNote(start, end - start, n.midi))
    snapped.sort(key=lambda g: g.start)

    out: list[GridNote] = []
    for g in snapped:
        if out and out[-1].start + out[-1].length > g.start:
            prev = out.pop()
            if g.start > prev.start:
                out.append(GridNote(prev.start, g.start - prev.start, prev.midi, prev.lyric))
        out.append(g)
    return out
