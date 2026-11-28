"""A tempo map: the time of every beat, so seconds and beats convert both ways."""

from __future__ import annotations

import bisect
from collections.abc import Sequence


class TempoMap:
    """Beat `i` falls at `beats[i]` seconds; between beats time runs linearly.

    Before the first beat and after the last, the first and last intervals carry on.
    """

    def __init__(self, beats: Sequence[float]) -> None:
        self.beats = [float(b) for b in beats]
        if len(self.beats) < 2:
            raise ValueError("a tempo map needs at least two beats")
        if any(b >= a for a, b in zip(self.beats[1:], self.beats)):
            raise ValueError("beat times must rise")

    def to_beats(self, seconds: float) -> float:
        b = self.beats
        i = bisect.bisect_right(b, seconds) - 1
        i = min(max(i, 0), len(b) - 2)
        return i + (seconds - b[i]) / (b[i + 1] - b[i])

    def to_seconds(self, beat: float) -> float:
        b = self.beats
        i = min(max(int(beat // 1), 0), len(b) - 2)
        return b[i] + (beat - i) * (b[i + 1] - b[i])

    def bpm(self, start_beat: float, end_beat: float) -> float:
        """The average tempo from `start_beat` to `end_beat`."""
        return 60 * (end_beat - start_beat) / (self.to_seconds(end_beat) - self.to_seconds(start_beat))
