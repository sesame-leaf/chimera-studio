from chimera_studio.transcribe.model import GridNote, Note
from chimera_studio.transcribe.quantize import quantize
from chimera_studio.transcribe.tempo import TempoMap

STEADY = TempoMap([0.0, 0.5, 1.0, 1.5, 2.0])  # 120 bpm: a beat is 0.5 s, a 16th 0.125 s


def test_snaps_start_and_end_to_the_nearest_16th() -> None:
    notes = quantize([Note(0.13, 0.49, 60)], STEADY)
    assert notes == [GridNote(1, 3, 60)]


def test_follows_the_tempo_map() -> None:
    slow = TempoMap([0.0, 1.0, 2.0])  # 60 bpm: a 16th is 0.25 s
    assert quantize([Note(0.5, 1.0, 62)], slow) == [GridNote(2, 2, 62)]


def test_grid_is_counted_from_the_given_origin_beat() -> None:
    assert quantize([Note(1.0, 1.5, 60)], STEADY, origin=2) == [GridNote(0, 4, 60)]


def test_notes_shorter_than_a_16th_after_snapping_are_dropped() -> None:
    assert quantize([Note(0.0, 0.05, 60), Note(0.5, 1.0, 62)], STEADY) == [GridNote(4, 4, 62)]


def test_an_overlap_cuts_the_earlier_note_short() -> None:
    notes = quantize([Note(0.0, 1.0, 60), Note(0.5, 1.0, 64)], STEADY)
    assert notes == [GridNote(0, 4, 60), GridNote(4, 4, 64)]


def test_an_overlap_that_leaves_nothing_drops_the_earlier_note() -> None:
    notes = quantize([Note(0.0, 0.5, 60), Note(0.01, 0.5, 64)], STEADY)
    assert notes == [GridNote(0, 4, 64)]


def test_output_is_in_time_order() -> None:
    notes = quantize([Note(1.0, 1.5, 64), Note(0.0, 0.5, 60)], STEADY)
    assert [n.midi for n in notes] == [60, 64]
