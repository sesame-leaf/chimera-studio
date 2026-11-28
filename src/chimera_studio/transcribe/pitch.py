"""Monophonic stems → heard notes: pYIN pitch per frame, then frames cut into notes."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from chimera_studio.transcribe.model import Note

# pYIN's search range per stem, in Hz
RANGES = {
    "vocals": (65.4, 1046.5),  # C2 to C6
    "bass": (38.9, 392.0),  # D#1 to G4
}
RATE = 22050
HOP = 256
MIN_NOTE_SECONDS = 0.06


def segment(midi: Sequence[float | None], hop: float, min_frames: int = 3) -> list[Note]:
    """Frame pitches (MIDI, None when unvoiced) → notes.

    Each frame's pitch is rounded to a semitone, and a note lasts while the rounded pitch holds.
    A run shorter than `min_frames` is a wobble: it joins the note before it, or is dropped when
    silence comes before it.
    """
    runs: list[list] = []  # [pitch or None, first frame, frames]
    for i, m in enumerate(midi):
        p = None if m is None else round(m)
        if runs and runs[-1][0] == p:
            runs[-1][2] += 1
        else:
            runs.append([p, i, 1])

    merged: list[list] = []
    for p, first, frames in runs:
        if p is not None and frames < min_frames:
            p = merged[-1][0] if merged and merged[-1][0] is not None else None
        if merged and merged[-1][0] == p:
            merged[-1][2] += frames
        else:
            merged.append([p, first, frames])

    return [Note(first * hop, (first + frames) * hop, p) for p, first, frames in merged if p is not None]


def contour(wav: Path, stem: str) -> tuple[list[float | None], float]:
    """A monophonic stem's pitch per frame (MIDI, None when unvoiced), and the frame hop in seconds."""
    import librosa
    import numpy as np

    fmin, fmax = RANGES[stem]
    y, sr = librosa.load(str(wav), sr=RATE, mono=True)
    f0, voiced, _ = librosa.pyin(y, fmin=fmin, fmax=fmax, sr=sr, hop_length=HOP)
    midi = [float(librosa.hz_to_midi(f)) if v and not np.isnan(f) else None for f, v in zip(f0, voiced)]
    return midi, HOP / sr


def notes_from_contour(midi: Sequence[float | None], hop: float) -> list[Note]:
    return segment(midi, hop, min_frames=max(1, round(MIN_NOTE_SECONDS / hop)))


def track(wav: Path, stem: str) -> list[Note]:
    """The notes of a monophonic stem ("vocals" or "bass")."""
    return notes_from_contour(*contour(wav, stem))
