import json
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

from chimera_studio.split import CHORD_SYLLABLE, SplitError, read_score, slug, split
from chimera_studio.transcribe.model import GridNote, Lyric
from chimera_studio.transcribe.musicxml import write_part
from chimera_studio.upstream import MUSICXML_TO_NOTES, VENDOR

STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


# ---------------------------------------------------------------- building scores


def pitch(name: str) -> str:
    """'C4', 'F#4', 'Bb3' → a <pitch> element."""
    step, rest = name[0], name[1:]
    alter = 1 if rest.startswith("#") else -1 if rest.startswith("b") else 0
    octave = rest.lstrip("#b")
    return f"<pitch><step>{step}</step>{f'<alter>{alter}</alter>' if alter else ''}<octave>{octave}</octave></pitch>"


def n(name: str | None, dur: int, *, chord=False, voice=1, lyric=None, syllabic="single", tie=None, staff=None, kind="quarter") -> str:
    head = "<chord/>" if chord else ""
    body = "<rest/>" if name is None else pitch(name)
    ties = "".join(f'<tie type="{t}"/>' for t in (tie or []))
    tied = "".join(f'<tied type="{t}"/>' for t in (tie or []))
    st = f"<staff>{staff}</staff>" if staff else ""
    ly = f"<lyric number=\"1\"><syllabic>{syllabic}</syllabic><text>{lyric}</text></lyric>" if lyric else ""
    nots = f"<notations>{tied}</notations>" if tied else ""
    return f"<note>{head}{body}<duration>{dur}</duration>{ties}<voice>{voice}</voice><type>{kind}</type>{st}{nots}{ly}</note>"


ATTRS = '<attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>'
TEMPO = '<direction placement="above"><direction-type><words>Allegro</words></direction-type><sound tempo="{bpm}"/></direction>'


def part(pid: str, measures: list[str], attrs: str = ATTRS, bpm: int = 100) -> str:
    body = "".join(f'<measure number="{i + 1}">{(attrs + TEMPO.format(bpm=bpm)) if i == 0 else ""}{m}</measure>' for i, m in enumerate(measures))
    return f'<part id="{pid}">{body}</part>'


def score(parts: dict[str, tuple[str, list[str]]], instruments: str = "") -> str:
    plist = "".join(f'<score-part id="{pid}"><part-name>{name}</part-name>{instruments}</score-part>' for pid, (name, _) in parts.items())
    body = "".join(part(pid, ms) for pid, (_, ms) in parts.items())
    return f'<?xml version="1.0" encoding="UTF-8"?><score-partwise version="4.0"><part-list>{plist}</part-list>{body}</score-partwise>'


def write(tmp_path: Path, xml: str, name: str = "s.musicxml") -> Path:
    p = tmp_path / name
    p.write_text(xml, encoding="utf-8")
    return p


# ---------------------------------------------------------------- reading outputs


def midi_of(note: ET.Element) -> int | None:
    p = note.find("pitch")
    if p is None:
        return None
    return 12 * (int(p.findtext("octave")) + 1) + STEPS[p.findtext("step")] + int(p.findtext("alter") or 0)


def notes(path: Path) -> list[tuple[int | None, int, str | None]]:
    """(midi or None for a rest, duration, lyric text) per note."""
    root = ET.parse(path).getroot()
    return [(midi_of(x), int(x.findtext("duration")), x.findtext("lyric/text")) for x in root.iter("note")]


def measure_lengths(path: Path) -> list[int]:
    root = ET.parse(path).getroot()
    return [sum(int(x.findtext("duration")) for x in m.iter("note")) for m in root.iter("measure")]


def ties(path: Path) -> list[set[str]]:
    root = ET.parse(path).getroot()
    return [{t.get("type") for t in x.findall("tie")} for x in root.iter("note") if x.find("rest") is None]


# ---------------------------------------------------------------- tests


def test_slug() -> None:
    assert slug("Voice 1") == "voice-1"
    assert slug("  Piano (R.H.) ") == "piano-r-h"
    assert slug("보컬") == ""


def test_reads_mxl(tmp_path: Path) -> None:
    xml = score({"P1": ("Voice", [n("C4", 4, lyric="la")])})
    mxl = tmp_path / "s.mxl"
    with zipfile.ZipFile(mxl, "w") as z:
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="score.xml"/></rootfiles></container>')
        z.writestr("score.xml", xml)
    assert read_score(mxl).tag == "score-partwise"


def test_a_monophonic_score_passes_through(tmp_path: Path) -> None:
    src = write(tmp_path, write_part([GridNote(0, 4, 60, Lyric("사", "begin")), GridNote(4, 4, 62, Lyric("랑", "end")), GridNote(12, 8, 64, Lyric("해"))], [120, 120], part_name="vocals"), "vocals.musicxml")
    result = split([src], tmp_path / "w")
    assert list(result.voices) == ["vocals"]
    out = result.voices["vocals"]
    assert notes(out) == notes(src)
    assert ties(out) == ties(src)


def test_one_file_per_part_each_a_single_p1(tmp_path: Path) -> None:
    src = write(tmp_path, score({"P1": ("Soprano", [n("E5", 4, lyric="a")]), "P2": ("Alto", [n("C5", 4, lyric="a")])}))
    result = split([src], tmp_path / "w")
    assert sorted(result.voices) == ["alto", "soprano"]
    for name, path in result.voices.items():
        root = ET.parse(path).getroot()
        assert [p.get("id") for p in root.iter("part")] == ["P1"]
        assert root.findtext("part-list/score-part/part-name") == name
    assert notes(result.voices["alto"]) == [(72, 4, "a")]


def test_divisions_time_and_tempo_are_kept_in_every_output(tmp_path: Path) -> None:
    src = write(tmp_path, score({"P1": ("Piano", [n("E4", 4, lyric="a") + n("C4", 4, chord=True)])}))
    for path in split([src], tmp_path / "w").voices.values():
        root = ET.parse(path).getroot()
        assert root.findtext(".//attributes/divisions") == "1"
        assert root.findtext(".//attributes/time/beats") == "4"
        assert [s.get("tempo") for s in root.iter("sound")] == ["100"]


def test_two_voices_in_a_part_become_two_files_that_fill_each_measure(tmp_path: Path) -> None:
    m = n("E5", 2, lyric="a") + n("D5", 2, lyric="b") + "<backup><duration>4</duration></backup>" + n("C4", 4, voice=2, lyric="c")
    result = split([write(tmp_path, score({"P1": ("Choir", [m])}))], tmp_path / "w")
    assert sorted(result.voices) == ["choir-v1", "choir-v2"]
    assert notes(result.voices["choir-v1"]) == [(76, 2, "a"), (74, 2, "b")]
    assert notes(result.voices["choir-v2"]) == [(60, 4, "c")]


def test_a_voice_that_enters_late_gets_rests_before_it(tmp_path: Path) -> None:
    m = n("E5", 4, lyric="a") + "<backup><duration>2</duration></backup>" + n("C4", 2, voice=2, lyric="c")
    result = split([write(tmp_path, score({"P1": ("Choir", [m])}))], tmp_path / "w")
    assert notes(result.voices["choir-v2"]) == [(None, 2, None), (60, 2, "c")]
    assert measure_lengths(result.voices["choir-v2"]) == [4]


def test_chords_are_split_top_down_with_rests_where_a_chord_is_smaller(tmp_path: Path) -> None:
    m = (n("G4", 2, lyric="a") + n("E4", 2, chord=True) + n("C4", 2, chord=True)) + (n("F4", 2, lyric="b") + n("D4", 2, chord=True))
    result = split([write(tmp_path, score({"P1": ("Piano", [m])}))], tmp_path / "w")
    assert sorted(result.voices) == ["piano-1", "piano-2", "piano-3"]
    assert notes(result.voices["piano-1"]) == [(67, 2, "a"), (65, 2, "b")]
    assert notes(result.voices["piano-2"]) == [(64, 2, CHORD_SYLLABLE), (62, 2, CHORD_SYLLABLE)]
    assert notes(result.voices["piano-3"]) == [(60, 2, CHORD_SYLLABLE), (None, 2, None)]


def test_chord_notes_written_bottom_up_are_still_assigned_top_down(tmp_path: Path) -> None:
    m = n("C4", 4, lyric="a") + n("G4", 4, chord=True)
    result = split([write(tmp_path, score({"P1": ("Piano", [m])}))], tmp_path / "w")
    assert notes(result.voices["piano-1"]) == [(67, 4, "a")]
    assert notes(result.voices["piano-2"]) == [(60, 4, CHORD_SYLLABLE)]


def test_voices_and_chords_combine_in_the_name(tmp_path: Path) -> None:
    m = n("E5", 4, lyric="a") + n("C5", 4, chord=True) + "<backup><duration>4</duration></backup>" + n("C3", 4, voice=2)
    result = split([write(tmp_path, score({"P1": ("Piano", [m])}))], tmp_path / "w")
    assert sorted(result.voices) == ["piano-v1-1", "piano-v1-2", "piano-v2"]


def test_a_tie_stays_only_where_the_same_head_holds_the_same_pitch(tmp_path: Path) -> None:
    m1 = n("E4", 4, lyric="a", tie=["start"]) + n("C4", 4, chord=True, tie=["start"])
    m2 = n("F4", 4, tie=["stop"]) + n("C4", 4, chord=True, tie=["stop"])
    result = split([write(tmp_path, score({"P1": ("Piano", [m1, m2])}))], tmp_path / "w")
    assert ties(result.voices["piano-1"]) == [set(), set()]  # E4 → F4: not a tie
    assert ties(result.voices["piano-2"]) == [{"start"}, {"stop"}]  # C4 held
    # the tied continuation sings no new syllable; the untied one does
    assert [x[2] for x in notes(result.voices["piano-2"])] == [CHORD_SYLLABLE, None]
    assert [x[2] for x in notes(result.voices["piano-1"])] == ["a", None]


def test_a_part_with_no_lyrics_sings_a_syllable_on_every_note(tmp_path: Path) -> None:
    m = n("C4", 2, tie=["start"]) + n("C4", 1, tie=["stop"]) + n("D4", 1)
    result = split([write(tmp_path, score({"P1": ("Bass", [m])}))], tmp_path / "w")
    assert [x[2] for x in notes(result.voices["bass"])] == [CHORD_SYLLABLE, None, CHORD_SYLLABLE]


def test_a_lyric_part_whose_first_note_has_no_lyric_gets_one_there(tmp_path: Path) -> None:
    m = n("C4", 2) + n("D4", 2, lyric="la")
    result = split([write(tmp_path, score({"P1": ("Voice", [m])}))], tmp_path / "w")
    assert [x[2] for x in notes(result.voices["voice"])] == [CHORD_SYLLABLE, "la"]


def test_grace_notes_are_dropped(tmp_path: Path) -> None:
    grace = f"<note><grace/>{pitch('D4')}<voice>1</voice><type>eighth</type></note>"
    m = grace + n("C4", 4, lyric="a")
    result = split([write(tmp_path, score({"P1": ("Voice", [m])}))], tmp_path / "w")
    assert notes(result.voices["voice"]) == [(60, 4, "a")]


def test_a_grand_staff_part_keeps_one_clef_per_output(tmp_path: Path) -> None:
    attrs = '<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><staves>2</staves><clef number="1"><sign>G</sign><line>2</line></clef><clef number="2"><sign>F</sign><line>4</line></clef></attributes>'
    m = n("E5", 4, staff=1, lyric="a") + "<backup><duration>4</duration></backup>" + n("C3", 4, voice=5, staff=2)
    xml = f'<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>{part("P1", [m], attrs=attrs)}</score-partwise>'
    result = split([write(tmp_path, xml)], tmp_path / "w")
    assert sorted(result.voices) == ["piano-v1", "piano-v5"]
    low = ET.parse(result.voices["piano-v5"]).getroot()
    assert [c.findtext("sign") for c in low.iter("clef")] == ["F"]
    assert low.find(".//staves") is None and low.find(".//staff") is None


def test_every_measure_of_every_output_keeps_its_length(tmp_path: Path) -> None:
    m1 = n("G4", 1, lyric="a") + n("E4", 1, chord=True) + n(None, 1) + n("F4", 2) + n("D4", 2, chord=True) + n("B3", 2, chord=True)
    m2 = n("C4", 4) + "<backup><duration>4</duration></backup>" + n(None, 1, voice=2) + n("A3", 3, voice=2)
    result = split([write(tmp_path, score({"P1": ("Piano", [m1, m2])}))], tmp_path / "w")
    for path in result.voices.values():
        assert measure_lengths(path) == [4, 4], path.name


def test_names_that_collide_get_the_part_id(tmp_path: Path) -> None:
    src = write(tmp_path, score({"P1": ("Voice", [n("C4", 4, lyric="a")]), "P2": ("Voice", [n("D4", 4, lyric="a")])}))
    assert sorted(split([src], tmp_path / "w").voices) == ["voice", "voice-p2"]


def test_a_name_with_no_ascii_letters_uses_the_part_id(tmp_path: Path) -> None:
    src = write(tmp_path, score({"P1": ("보컬", [n("C4", 4, lyric="아")])}))
    assert list(split([src], tmp_path / "w").voices) == ["p1"]


def test_parts_from_two_files_with_the_same_name_are_told_apart_by_file(tmp_path: Path) -> None:
    a = write(tmp_path, score({"P1": ("Voice", [n("C4", 4, lyric="a")])}), "song-a.musicxml")
    b = write(tmp_path, score({"P1": ("Voice", [n("D4", 4, lyric="a")])}), "song-b.musicxml")
    assert sorted(split([a, b], tmp_path / "w").voices) == ["voice", "voice-song-b"]


DRUM_ATTRS = '<attributes><divisions>2</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>percussion</sign></clef></attributes>'
DRUM_INSTRUMENTS = '<score-instrument id="P1-I36"><instrument-name>Bass Drum 1</instrument-name></score-instrument><score-instrument id="P1-I39"><instrument-name>Acoustic Snare</instrument-name></score-instrument>'


def drum(step: str, octave: int, dur: int, inst: str | None, chord=False) -> str:
    i = f'<instrument id="{inst}"/>' if inst else ""
    return f"<note>{'<chord/>' if chord else ''}<unpitched><display-step>{step}</display-step><display-octave>{octave}</display-octave></unpitched><duration>{dur}</duration>{i}<voice>1</voice><type>eighth</type></note>"


def test_a_drum_part_becomes_beatbox_hits_not_musicxml(tmp_path: Path) -> None:
    m1 = drum("F", 4, 2, "P1-I36") + drum("C", 5, 2, "P1-I39") + drum("F", 4, 1, "P1-I36") + drum("C", 5, 1, "P1-I39", chord=True) + f"<note><rest/><duration>3</duration><voice>1</voice></note>"
    m2 = drum("E", 5, 8, None)
    xml = f'<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Drums</part-name>{DRUM_INSTRUMENTS}</score-part></part-list>{part("P1", [m1, m2], attrs=DRUM_ATTRS, bpm=90)}</score-partwise>'
    result = split([write(tmp_path, xml)], tmp_path / "w")
    assert result.voices == {}
    assert list(result.drums) == ["drums"]
    d = json.loads(result.drums["drums"].read_text())
    assert d["tempos"] == [[0.0, 90.0]]
    assert d["hits"] == [[0.0, "Bass Drum 1"], [1.0, "Acoustic Snare"], [2.0, "Bass Drum 1"], [2.0, "Acoustic Snare"], [4.0, "E5"]]
    assert d["beats_per_measure"] == [[0.0, 4.0]]


def test_a_score_with_no_parts_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(SplitError):
        split([write(tmp_path, '<score-partwise version="4.0"><part-list/></score-partwise>')], tmp_path / "w")


def test_timewise_scores_are_refused(tmp_path: Path) -> None:
    with pytest.raises(SplitError, match="partwise"):
        split([write(tmp_path, '<score-timewise version="4.0"/>')], tmp_path / "w")


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("bun") is None or not (VENDOR / "src/wasm/chimera.wasm").exists(), reason="needs bun and the wasm build")
def test_the_upstream_converter_reads_every_output(tmp_path: Path) -> None:
    m1 = n("G4", 2, lyric="사", syllabic="begin") + n("E4", 2, chord=True) + n("C4", 2, chord=True) + n("A4", 2, lyric="랑", syllabic="end") + n("F4", 2, chord=True)
    m2 = n("G4", 4, lyric="해", tie=["start"]) + n("C4", 4, chord=True) + "<backup><duration>4</duration></backup>" + n("C3", 4, voice=2)
    m3 = n("G4", 4, tie=["stop"]) + n("E4", 4, chord=True) + "<backup><duration>4</duration></backup>" + n("G2", 4, voice=2)
    result = split([write(tmp_path, score({"P1": ("Piano", [m1, m2, m3])}))], tmp_path / "w")
    assert len(result.voices) == 4
    for name, path in result.voices.items():
        p = subprocess.run(["bun", str(MUSICXML_TO_NOTES), str(path), "P1"], capture_output=True, text=True)
        assert p.returncode == 0, f"{name}: {p.stderr}"
        out = json.loads(p.stdout)
        assert out["bpm"] == 100
        assert sum(b for _, b in out["notes"]) == 12, name
    top = json.loads(subprocess.run(["bun", str(MUSICXML_TO_NOTES), str(result.voices["piano-v1-1"]), "P1"], capture_output=True, text=True).stdout)
    assert top["lyrics"].startswith("사랑 해")
