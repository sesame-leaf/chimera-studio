"""A stem (the drums, usually) → its tempo map, by librosa's beat tracker."""

from __future__ import annotations

from pathlib import Path

from chimera_studio.transcribe.tempo import TempoMap


class BeatError(RuntimeError):
    pass


def track_beats(wav: Path) -> TempoMap:
    import librosa

    y, sr = librosa.load(str(wav), sr=22050, mono=True)
    _, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
    if len(beats) < 2:
        raise BeatError(f"{wav}: found {len(beats)} beat(s); need at least two")
    return TempoMap([float(b) for b in beats])
