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
# segmentation, picked on the first test song with scratch sweeps (`evaluate` measures)
MIN_NOTE_SECONDS = 0.12
CHANGE_SECONDS = 0.06
GAP_SECONDS = 0.06
SMOOTH_FRAMES = 5


CHANGE_SEMITONES = 0.8  # how far the pitch must move from the note's to start a new one


def _smooth(midi: Sequence[float | None], width: int) -> list[float | None]:
    """A running median over the voiced frames; unvoiced frames stay unvoiced."""
    if width <= 1:
        return list(midi)
    half = width // 2
    out: list[float | None] = []
    for i, m in enumerate(midi):
        if m is None:
            out.append(None)
            continue
        window = sorted(v for v in midi[max(0, i - half) : i + half + 1] if v is not None)
        out.append(window[len(window) // 2])
    return out


def _bridge(midi: list[float | None], gap_frames: int) -> list[float | None]:
    """Fill unvoiced runs of up to `gap_frames` between voiced frames with the pitch before them."""
    out = list(midi)
    i = 0
    while i < len(out):
        if out[i] is None and i > 0 and out[i - 1] is not None:
            j = i
            while j < len(out) and out[j] is None:
                j += 1
            if j < len(out) and j - i <= gap_frames:
                out[i:j] = [out[i - 1]] * (j - i)
            i = j
        else:
            i += 1
    return out


def segment(
    midi: Sequence[float | None],
    hop: float,
    min_frames: int = 3,
    change_frames: int = 3,
    gap_frames: int = 0,
    smooth: int = 1,
) -> list[Note]:
    """Frame pitches (MIDI, None when unvoiced) → notes.

    The contour is median-smoothed over `smooth` frames, and silences of up to `gap_frames` between
    sung frames are bridged. A note holds while the pitch stays within `CHANGE_SEMITONES` of it
    (vibrato, pitch crossing half a semitone); a new note starts where the pitch has moved further
    for `change_frames` frames in a row. A note shorter than `min_frames` joins the neighbour it
    touches that is closer in pitch, or is dropped when it touches none. A note's pitch is the
    median of its frames, rounded to a semitone.
    """
    frames = _bridge(_smooth(midi, smooth), gap_frames)

    spans: list[list[int]] = []  # [first frame, end frame]
    center: int | None = None
    away = 0  # frames in a row far from the note's pitch
    for i, m in enumerate(frames):
        if m is None:
            center, away = None, 0
            continue
        if center is None:
            spans.append([i, i + 1])
            center = round(m)
            continue
        spans[-1][1] = i + 1
        away = away + 1 if abs(m - center) > CHANGE_SEMITONES else 0
        if away >= change_frames:
            split = i - away + 1
            spans[-1][1] = split
            spans.append([split, i + 1])
            center = round(sorted(frames[split : i + 1])[away // 2])
            away = 0

    def pitch(first: int, end: int) -> int:
        values = sorted(frames[first:end])
        return round(values[len(values) // 2])

    notes = [[first, end, pitch(first, end)] for first, end in spans]
    while True:
        short = [k for k, n in enumerate(notes) if n[1] - n[0] < min_frames]
        if not short:
            break
        k = min(short, key=lambda k: notes[k][1] - notes[k][0])
        first, end, p = notes[k]
        touching = [j for j in (k - 1, k + 1) if 0 <= j < len(notes) and (notes[j][1] == first or notes[j][0] == end)]
        if touching:
            j = min(touching, key=lambda j: abs(notes[j][2] - p))
            notes[j][0], notes[j][1] = min(notes[j][0], first), max(notes[j][1], end)
        del notes[k]

    return [Note(first * hop, end * hop, p) for first, end, p in notes]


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
    def frames(seconds: float) -> int:
        return max(1, round(seconds / hop))

    return segment(midi, hop, min_frames=frames(MIN_NOTE_SECONDS), change_frames=frames(CHANGE_SECONDS), gap_frames=round(GAP_SECONDS / hop), smooth=SMOOTH_FRAMES)


def track(wav: Path, stem: str) -> list[Note]:
    """The notes of a monophonic stem ("vocals" or "bass")."""
    return notes_from_contour(*contour(wav, stem))
