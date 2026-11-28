import importlib.util
import math
import struct
import wave
from pathlib import Path

import pytest

from chimera_studio.transcribe.model import Note
from chimera_studio.transcribe.pitch import GATES, RANGES, gate, segment

HOP = 0.01
N = None


def test_steady_pitch_is_one_note() -> None:
    assert segment([60.1, 59.9, 60.2, 60.0], HOP) == [Note(0.0, 0.04, 60)]


def test_a_pitch_change_starts_a_new_note() -> None:
    notes = segment([60.0] * 5 + [62.0] * 5, HOP)
    assert [(n.midi, round(n.start, 2), round(n.end, 2)) for n in notes] == [(60, 0.0, 0.05), (62, 0.05, 0.1)]


def test_silence_ends_a_note() -> None:
    notes = segment([60.0] * 5 + [N] * 3 + [60.0] * 5, HOP)
    assert [(n.midi, round(n.start, 2), round(n.end, 2)) for n in notes] == [(60, 0.0, 0.05), (60, 0.08, 0.13)]


def test_a_short_wobble_is_merged_into_the_note_before() -> None:
    notes = segment([60.0] * 6 + [61.0] * 2 + [60.0] * 6, HOP, min_frames=3)
    assert [(n.midi, round(n.end, 2)) for n in notes] == [(60, 0.14)]


def test_a_short_blip_alone_in_silence_is_dropped() -> None:
    assert segment([N] * 4 + [60.0] * 2 + [N] * 4, HOP, min_frames=3) == []


def test_vibrato_within_a_semitone_stays_one_note() -> None:
    vibrato = [60 + 0.7 * math.sin(2 * math.pi * i / 12) for i in range(60)]  # ±0.7 semitone
    assert [n.midi for n in segment(vibrato, HOP)] == [60]


def test_a_pitch_crossing_halfway_between_semitones_does_not_flip_back_and_forth() -> None:
    wavering = [60.4, 60.6] * 20  # rounds to 60, 61, 60, 61... frame by frame
    assert len(segment(wavering, HOP)) == 1


def test_a_slide_then_a_held_note_is_two_notes() -> None:
    slide = [60.0] * 20 + [60 + 0.2 * i for i in range(1, 10)] + [62.0] * 20
    notes = segment(slide, HOP, min_frames=6)  # the passing 61 is shorter than a note
    assert [n.midi for n in notes] == [60, 62]
    assert 0.2 < notes[1].start < 0.3


def test_a_short_gap_is_bridged() -> None:
    notes = segment([60.0] * 10 + [N] * 3 + [60.0] * 10, HOP, gap_frames=4)
    assert [(n.midi, round(n.start, 2), round(n.end, 2)) for n in notes] == [(60, 0.0, 0.23)]


def test_a_longer_gap_is_kept() -> None:
    notes = segment([60.0] * 10 + [N] * 5 + [60.0] * 10, HOP, gap_frames=4)
    assert len(notes) == 2


def test_a_short_note_joins_the_neighbour_closer_in_pitch() -> None:
    notes = segment([60.0] * 10 + [64.0] * 4 + [65.0] * 10, HOP, min_frames=6)
    assert [(n.midi, round(n.start, 2), round(n.end, 2)) for n in notes] == [(60, 0.0, 0.1), (65, 0.1, 0.24)]


def test_smoothing_removes_single_frame_spikes() -> None:
    spiky = [60.0] * 10 + [72.0] + [60.0] * 10 + [48.0] + [60.0] * 10
    assert [n.midi for n in segment(spiky, HOP, smooth=5, change_frames=1, min_frames=1)] == [60]


def test_gate_drops_unsure_frames() -> None:
    assert gate([60.0, 60.0, 60.0], [0.9, 0.2, 0.9], [1.0, 1.0, 1.0], min_prob=0.5) == [60.0, None, 60.0]


def test_gate_drops_quiet_frames() -> None:
    rms = [1.0] * 8 + [0.001, 0.02]  # -60 dB and -34 dB below the loud part
    assert gate([60.0] * 10, [0.9] * 10, rms, floor_db=-40)[-2:] == [None, 60.0]


def test_gate_keeps_unvoiced_frames_unvoiced() -> None:
    assert gate([None, 60.0], [0.9, 0.9], [1.0, 1.0]) == [None, 60.0]


def test_bass_is_not_gated_by_voicing_probability() -> None:
    # pYIN scores bass as barely voiced (~0.01 on the first test song); a probability gate
    # removed 87% of its notes there
    assert GATES["bass"][0] == 0.0
    assert 0.0 < GATES["vocals"][0] <= 0.1


def test_a_fall_at_the_end_of_a_phrase_is_dropped() -> None:
    notes = segment([60.0] * 30 + [48.0] * 15 + [N] * 10 + [62.0] * 30, HOP, min_frames=6, fall_frames=20)
    assert [n.midi for n in notes] == [60, 62]


def test_a_long_low_note_at_the_end_of_a_phrase_is_kept() -> None:
    notes = segment([60.0] * 30 + [48.0] * 40, HOP, min_frames=6, fall_frames=20)
    assert [n.midi for n in notes] == [60, 48]


def test_a_leap_down_inside_a_phrase_is_kept() -> None:
    notes = segment([60.0] * 30 + [48.0] * 15 + [50.0] * 30, HOP, min_frames=6, fall_frames=20)
    assert [n.midi for n in notes] == [60, 48, 50]


def test_a_small_step_down_at_the_end_is_kept() -> None:
    notes = segment([60.0] * 30 + [57.0] * 15, HOP, min_frames=6, fall_frames=20)
    assert [n.midi for n in notes] == [60, 57]


def test_pitch_ranges_cover_the_monophonic_stems() -> None:
    assert set(RANGES) == {"vocals", "bass"}
    lo, hi = RANGES["bass"]
    assert lo < 41.3 and hi > 300  # E1 to about D4


def write_melody(path: Path, freqs: list[float], seconds_each: float = 0.5, rate: int = 22050) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = bytearray()
        for f in freqs:
            for i in range(int(seconds_each * rate)):
                frames += struct.pack("<h", int(10000 * math.sin(2 * math.pi * f * i / rate)))
        w.writeframes(bytes(frames))


def write_clicks(path: Path, bpm: float, seconds: float = 8.0, rate: int = 22050) -> None:
    period = 60 / bpm
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = bytearray()
        for i in range(int(seconds * rate)):
            t = (i / rate) % period
            v = int(20000 * math.exp(-t * 60) * math.sin(2 * math.pi * 1000 * t)) if t < 0.05 else 0
            frames += struct.pack("<h", v)
        w.writeframes(bytes(frames))


needs_librosa = pytest.mark.skipif(importlib.util.find_spec("librosa") is None, reason="librosa is not installed")


@pytest.mark.integration
@needs_librosa
def test_tracks_a_sung_like_melody(tmp_path: Path) -> None:
    from chimera_studio.transcribe.pitch import track

    wav = tmp_path / "v.wav"
    write_melody(wav, [440.0, 523.25, 392.0])  # A4, C5, G4

    notes = track(wav, "vocals")

    assert [n.midi for n in notes] == [69, 72, 67]
    assert notes[1].start == pytest.approx(0.5, abs=0.05)


@pytest.mark.integration
@needs_librosa
def test_beats_of_a_click_track(tmp_path: Path) -> None:
    from chimera_studio.transcribe.beats import track_beats

    wav = tmp_path / "d.wav"
    write_clicks(wav, 120)

    tempo = track_beats(wav)

    assert tempo.bpm(1, 9) == pytest.approx(120, rel=0.03)
