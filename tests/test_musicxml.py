import json
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from chimera_studio.transcribe.model import GridNote, Lyric
from chimera_studio.transcribe.musicxml import write_part

VENDOR = Path(__file__).resolve().parents[1] / "vendor" / "chimera-vocal-synth"


def measures(xml: str) -> list[ET.Element]:
    return ET.fromstring(xml).findall("./part/measure")


def notes_of(m: ET.Element) -> list[ET.Element]:
    return m.findall("note")


def test_one_note_then_a_rest_to_the_barline() -> None:
    xml = write_part([GridNote(0, 4, 60)], tempos=[120])
    [m] = measures(xml)
    assert m.findtext("attributes/divisions") == "4"
    assert m.findtext("attributes/time/beats") == "4"
    assert m.find("direction/sound").get("tempo") == "120"
    n, r = notes_of(m)
    assert (n.findtext("pitch/step"), n.findtext("pitch/octave"), n.findtext("duration")) == ("C", "4", "4")
    assert r.find("rest") is not None and r.findtext("duration") == "12"


def test_a_gap_before_a_note_is_a_rest() -> None:
    [m] = measures(write_part([GridNote(6, 2, 60)], tempos=[100]))
    assert [(n.find("rest") is not None, n.findtext("duration")) for n in notes_of(m)] == [(True, "6"), (False, "2"), (True, "8")]


def test_a_note_across_the_barline_is_split_and_tied() -> None:
    m1, m2 = measures(write_part([GridNote(12, 8, 62)], tempos=[100, 100]))
    a, b = notes_of(m1)[-1], notes_of(m2)[0]
    assert (a.findtext("duration"), b.findtext("duration")) == ("4", "4")
    assert [t.get("type") for t in a.findall("tie")] == ["start"]
    assert [t.get("type") for t in b.findall("tie")] == ["stop"]


@pytest.mark.parametrize(("midi", "step", "alter", "octave"), [(61, "C", "1", "4"), (59, "B", None, "3"), (70, "A", "1", "4")])
def test_pitches_are_spelled_with_sharps(midi: int, step: str, alter: str | None, octave: str) -> None:
    [m] = measures(write_part([GridNote(0, 16, midi)], tempos=[100]))
    n = notes_of(m)[0]
    assert (n.findtext("pitch/step"), n.findtext("pitch/alter"), n.findtext("pitch/octave")) == (step, alter, octave)


def test_a_lyric_goes_on_the_first_piece_of_a_tied_note_only() -> None:
    m1, m2 = measures(write_part([GridNote(12, 8, 60, Lyric("사", "begin"))], tempos=[100, 100]))
    a, b = notes_of(m1)[-1], notes_of(m2)[0]
    assert (a.findtext("lyric/syllabic"), a.findtext("lyric/text")) == ("begin", "사")
    assert b.find("lyric") is None


def test_a_tempo_is_written_where_it_changes() -> None:
    m1, m2, m3 = measures(write_part([GridNote(0, 48, 60)], tempos=[120, 120, 90]))
    assert m1.find("direction/sound").get("tempo") == "120"
    assert m2.find("direction") is None
    assert m3.find("direction/sound").get("tempo") == "90"


def test_tempo_is_rounded_to_hundredths() -> None:
    [m] = measures(write_part([GridNote(0, 4, 60)], tempos=[123.4567]))
    assert m.find("direction/sound").get("tempo") == "123.46"


def test_no_notes_is_one_measure_of_rest() -> None:
    [m] = measures(write_part([], tempos=[100]))
    [r] = notes_of(m)
    assert r.find("rest") is not None and r.findtext("duration") == "16"


def test_lyric_text_is_escaped() -> None:
    xml = write_part([GridNote(0, 4, 60, Lyric("<&>"))], tempos=[100])
    assert notes_of(measures(xml)[0])[0].findtext("lyric/text") == "<&>"


def test_a_missing_tempo_repeats_the_last_one() -> None:
    m1, m2 = measures(write_part([GridNote(0, 32, 60)], tempos=[100]))
    assert m2.find("direction") is None


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("bun") is None or not (VENDOR / "src/wasm/chimera.wasm").exists(), reason="needs bun and the wasm build")
def test_the_upstream_converter_reads_what_is_written(tmp_path: Path) -> None:
    notes = [
        GridNote(0, 4, 60, Lyric("사", "begin")),
        GridNote(4, 4, 62, Lyric("랑", "end")),
        GridNote(8, 2, 64),
        GridNote(12, 8, 65, Lyric("해")),
    ]
    path = tmp_path / "v.musicxml"
    path.write_text(write_part(notes, tempos=[100, 100]))

    p = subprocess.run(["bun", str(VENDOR / "tools/musicxml-to-notes.ts"), str(path), "P1"], capture_output=True, text=True)

    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout) == {"bpm": 100, "lyrics": "사랑 - 해", "notes": [[60, 1], [62, 1], [64, 0.5], [0, 0.5], [65, 2], [0, 3]]}
