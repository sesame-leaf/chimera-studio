"""Written notes → a one-part MusicXML score that tools/musicxml-to-notes.ts reads.

One voice per part (the converter refuses more), 4/4, a beat is a quarter note, and the grid is
`quantize.GRID` divisions per beat. A note across a barline is split and tied; gaps are rests.
"""

from __future__ import annotations

from collections.abc import Sequence
from xml.sax.saxutils import escape

from chimera_studio.transcribe.model import GridNote
from chimera_studio.transcribe.quantize import GRID

BEATS_PER_MEASURE = 4
MEASURE = GRID * BEATS_PER_MEASURE
SPELLING = [("C", 0), ("C", 1), ("D", 0), ("D", 1), ("E", 0), ("F", 0), ("F", 1), ("G", 0), ("G", 1), ("A", 0), ("A", 1), ("B", 0)]


def _tempo(bpm: float) -> str:
    return f"{round(bpm, 2):g}"


def _note(midi: int | None, duration: int, tie_stop: bool = False, tie_start: bool = False, lyric=None) -> str:
    if midi is None:
        return f"<note><rest/><duration>{duration}</duration></note>"
    step, alter = SPELLING[midi % 12]
    pitch = f"<step>{step}</step>{f'<alter>{alter}</alter>' if alter else ''}<octave>{midi // 12 - 1}</octave>"
    ties = ('<tie type="stop"/>' if tie_stop else "") + ('<tie type="start"/>' if tie_start else "")
    tied = ('<tied type="stop"/>' if tie_stop else "") + ('<tied type="start"/>' if tie_start else "")
    notations = f"<notations>{tied}</notations>" if tied else ""
    ly = f"<lyric number=\"1\"><syllabic>{lyric.syllabic}</syllabic><text>{escape(lyric.text)}</text></lyric>" if lyric else ""
    return f"<note><pitch>{pitch}</pitch><duration>{duration}</duration>{ties}<voice>1</voice>{notations}{ly}</note>"


def write_part(notes: Sequence[GridNote], tempos: Sequence[float], part_name: str = "Voice") -> str:
    """`notes` must be in time order, not overlapping, starting at grid 0 or later.

    `tempos[i]` is measure i+1's tempo in bpm; measures past the list keep the last tempo.
    """
    end = max((n.start + n.length for n in notes), default=0)
    count = max(1, -(-end // MEASURE))
    bodies: list[list[str]] = [[] for _ in range(count)]

    def put(start: int, length: int, midi: int | None, lyric=None) -> None:
        first = True
        while length > 0:
            m = start // MEASURE
            piece = min(length, (m + 1) * MEASURE - start)
            last = piece == length
            tied = midi is not None
            bodies[m].append(_note(midi, piece, tie_stop=tied and not first, tie_start=tied and not last, lyric=lyric if first else None))
            start, length, first = start + piece, length - piece, False

    t = 0
    for n in notes:
        if n.start > t:
            put(t, n.start - t, None)
        put(n.start, n.length, n.midi, n.lyric)
        t = n.start + n.length
    if count * MEASURE > t:
        put(t, count * MEASURE - t, None)

    out = []
    prev = None
    for i, body in enumerate(bodies):
        bpm = _tempo(tempos[min(i, len(tempos) - 1)])
        head = ""
        if i == 0:
            head += f"<attributes><divisions>{GRID}</divisions><time><beats>{BEATS_PER_MEASURE}</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"
        if bpm != prev:
            head += f'<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>{bpm}</per-minute></metronome></direction-type><sound tempo="{bpm}"/></direction>'
            prev = bpm
        out.append(f'<measure number="{i + 1}">{head}{"".join(body)}</measure>')

    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<score-partwise version="4.0">'
        f'<part-list><score-part id="P1"><part-name>{escape(part_name)}</part-name></score-part></part-list>'
        f'<part id="P1">{"".join(out)}</part>'
        "</score-partwise>\n"
    )
