import json
from pathlib import Path

import pytest

from chimera_studio.evaluate import evaluate, frame_metrics, score_timeline
from chimera_studio.transcribe.model import GridNote, Lyric, Note
from chimera_studio.transcribe.musicxml import write_part
from chimera_studio.transcribe.pipeline import transcribe
from test_transcribe import fakes, work  # noqa: F401  (the work fixture)

HOP = 0.01


def written(tmp_path: Path, notes: list[GridNote], tempos: list[float]) -> Path:
    p = tmp_path / "s.musicxml"
    p.write_text(write_part(notes, tempos), encoding="utf-8")
    return p


def test_timeline_in_seconds(tmp_path: Path) -> None:
    t = score_timeline(written(tmp_path, [GridNote(0, 4, 60), GridNote(8, 8, 62)], [120]))
    assert t == [pytest.approx((0.0, 0.5, 60)), pytest.approx((1.0, 2.0, 62))]


def test_timeline_joins_tied_pieces(tmp_path: Path) -> None:
    t = score_timeline(written(tmp_path, [GridNote(12, 9, 64)], [60]))
    assert t == [pytest.approx((3.0, 5.25, 64))]


def test_timeline_follows_tempo_changes(tmp_path: Path) -> None:
    t = score_timeline(written(tmp_path, [GridNote(0, 32, 60)], [120, 60]))
    assert t == [pytest.approx((0.0, 6.0, 60))]


def contour(*runs: tuple[float | None, int]) -> list[float | None]:
    return [m for m, n in runs for _ in range(n)]


def test_a_perfect_score() -> None:
    m = frame_metrics(contour((60.2, 100)), HOP, [(0.0, 1.0, 60)])
    assert (m.voicing_recall, m.voicing_false_alarm, m.raw_pitch_accuracy, m.raw_chroma_accuracy) == (1.0, 0.0, 1.0, 1.0)


def test_an_octave_off_score_is_right_only_in_chroma() -> None:
    m = frame_metrics(contour((60.0, 100)), HOP, [(0.0, 1.0, 72)])
    assert (m.raw_pitch_accuracy, m.raw_chroma_accuracy) == (0.0, 1.0)


def test_a_missing_half_lowers_recall() -> None:
    m = frame_metrics(contour((60.0, 100)), HOP, [(0.0, 0.5, 60)])
    assert m.voicing_recall == pytest.approx(0.5) and m.raw_pitch_accuracy == pytest.approx(0.5)


def test_a_note_in_silence_is_a_false_alarm() -> None:
    m = frame_metrics(contour((60.0, 50), (None, 50)), HOP, [(0.0, 1.0, 60)])
    assert m.voicing_recall == 1.0 and m.voicing_false_alarm == pytest.approx(1.0)


def test_the_score_start_shifts_the_timeline() -> None:
    m = frame_metrics(contour((None, 50), (60.0, 100)), HOP, [(0.0, 1.0, 60)], score_start=0.5)
    assert (m.voicing_recall, m.voicing_false_alarm, m.raw_pitch_accuracy) == (1.0, 0.0, 1.0)


def test_evaluates_what_transcribe_wrote(work: Path) -> None:  # noqa: F811
    transcribe(work, "가 나 다", **fakes())

    report = evaluate(work)

    assert set(report) == {"vocals", "bass"}
    assert report["vocals"].raw_pitch_accuracy == pytest.approx(1.0)
    assert report["vocals"].notes == 3
    assert json.loads((work / "analysis" / "report.json").read_text())["vocals"]["raw_pitch_accuracy"] == pytest.approx(1.0)
