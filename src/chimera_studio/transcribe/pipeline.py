"""Stage 2: `<work>/stems/*.wav` → `<work>/scores/<stem>.musicxml`.

The drums give the tempo map; the monophonic stems (vocals, bass) are tracked, snapped to the
grid and written one score each. The vocals sing the lyrics; instruments sing one syllable per
note. Chord instruments and the drums are not transcribed yet.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from chimera_studio.separate import STEMS
from chimera_studio.transcribe import beats as _beats
from chimera_studio.transcribe import lyrics as _lyrics
from chimera_studio.transcribe import pitch as _pitch
from chimera_studio.transcribe.lyrics import assign
from chimera_studio.transcribe.model import Lyric
from chimera_studio.transcribe.musicxml import BEATS_PER_MEASURE, MEASURE, write_part
from chimera_studio.transcribe.quantize import quantize

MONOPHONIC = ("vocals", "bass")
BEAT_SOURCE = "drums"
MIN_BPM = 90  # a slower tracked beat is taken as half the real one (first test song: 67.7 → 135)
VOCAL_DEFAULT_SYLLABLE = "la"
INSTRUMENT_SYLLABLE = "du"


class TranscribeError(RuntimeError):
    pass


@dataclass
class TranscribeResult:
    scores: dict[str, Path] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    leftover: list[Lyric] = field(default_factory=list)


def transcribe(
    work: Path,
    lyrics: str | None,
    *,
    contour=_pitch.contour,
    track_beats=_beats.track_beats,
    syllabify=_lyrics.syllabify,
) -> TranscribeResult:
    """Also writes `<work>/analysis/`: each stem's pitch contour (`<stem>.f0.json`) and where
    score time 0 falls in the song (`timing.json`), for `evaluate`."""
    work = Path(work)
    stems = work / "stems"
    if not (stems / f"{BEAT_SOURCE}.wav").is_file():
        raise TranscribeError(f"no {stems / BEAT_SOURCE}.wav: run separate first")
    tempo = track_beats(stems / f"{BEAT_SOURCE}.wav").at_least(MIN_BPM)
    origin = math.floor(tempo.to_beats(0.0))  # the score starts on the beat before the song
    analysis = work / "analysis"
    analysis.mkdir(parents=True, exist_ok=True)
    (analysis / "timing.json").write_text(json.dumps({"score_start": tempo.to_seconds(origin)}))

    result = TranscribeResult(skipped=[s for s in STEMS if s not in MONOPHONIC])
    scores = work / "scores"
    for stem in MONOPHONIC:
        wav = stems / f"{stem}.wav"
        notes = []
        if wav.is_file():
            midi, hop = contour(wav, stem)
            (analysis / f"{stem}.f0.json").write_text(json.dumps({"hop": hop, "midi": midi}))
            notes = quantize(_pitch.notes_from_contour(midi, hop), tempo, origin=origin)
        if not notes:
            result.skipped.append(stem)
            continue
        if stem == "vocals":
            syllables = syllabify(lyrics) if lyrics and lyrics.strip() else [Lyric(VOCAL_DEFAULT_SYLLABLE)] * len(notes)
            notes, result.leftover = assign(notes, syllables)
        else:
            notes, _ = assign(notes, [Lyric(INSTRUMENT_SYLLABLE)] * len(notes))

        count = max(1, -(-(notes[-1].start + notes[-1].length) // MEASURE))
        tempos = [tempo.bpm(origin + i * BEATS_PER_MEASURE, origin + (i + 1) * BEATS_PER_MEASURE) for i in range(count)]
        scores.mkdir(parents=True, exist_ok=True)
        path = scores / f"{stem}.musicxml"
        path.write_text(write_part(notes, tempos, part_name=stem), encoding="utf-8")
        result.scores[stem] = path
    return result
