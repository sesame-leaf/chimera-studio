import pytest

from chimera_studio.transcribe.tempo import TempoMap


def test_steady_beats_convert_both_ways() -> None:
    t = TempoMap([0.0, 0.5, 1.0, 1.5])  # 120 bpm
    assert t.to_beats(0.75) == pytest.approx(1.5)
    assert t.to_seconds(1.5) == pytest.approx(0.75)


def test_extrapolates_past_both_ends_with_the_edge_intervals() -> None:
    t = TempoMap([1.0, 1.5, 2.5])
    assert t.to_beats(0.0) == pytest.approx(-2.0)  # first interval 0.5 s
    assert t.to_beats(3.5) == pytest.approx(3.0)  # last interval 1.0 s
    assert t.to_seconds(-2.0) == pytest.approx(0.0)
    assert t.to_seconds(3.0) == pytest.approx(3.5)


def test_changing_tempo_is_kept_beat_by_beat() -> None:
    t = TempoMap([0.0, 0.5, 1.0, 2.0, 3.0])  # 120 bpm, then 60 bpm
    assert t.to_beats(1.5) == pytest.approx(2.5)
    assert t.bpm(0, 2) == pytest.approx(120)
    assert t.bpm(2, 4) == pytest.approx(60)
    assert t.bpm(1, 3) == pytest.approx(80)  # 2 beats in 1.5 s


def test_bpm_past_the_ends_uses_the_edge_intervals() -> None:
    t = TempoMap([0.0, 0.5, 1.0])
    assert t.bpm(-4, 0) == pytest.approx(120)
    assert t.bpm(2, 6) == pytest.approx(120)


@pytest.mark.parametrize("beats", [[], [1.0], [0.0, 0.0], [1.0, 0.5]])
def test_needs_two_or_more_rising_beats(beats: list[float]) -> None:
    with pytest.raises(ValueError):
        TempoMap(beats)
