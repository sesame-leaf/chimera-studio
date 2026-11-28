import pytest

from chimera_studio.transcribe.lyrics import assign, syllabify, to_lyrics
from chimera_studio.transcribe.model import GridNote, Lyric
from chimera_studio.upstream import CHIMERA


def syl(text: str, word_end: bool) -> dict:
    return {"text": text, "wordEnd": word_end}


def test_one_syllable_words_are_single() -> None:
    assert to_lyrics([syl("love", True), syl("you", True)]) == [Lyric("love"), Lyric("you")]


def test_a_word_of_several_syllables_is_begin_middle_end() -> None:
    lyrics = to_lyrics([syl("to", False), syl("ge", False), syl("ther", True), syl("해", True)])
    assert lyrics == [Lyric("to", "begin"), Lyric("ge", "middle"), Lyric("ther", "end"), Lyric("해")]


def test_an_unfinished_last_word_still_ends() -> None:
    assert to_lyrics([syl("사", False), syl("랑", False)]) == [Lyric("사", "begin"), Lyric("랑", "end")]


NOTES = [GridNote(0, 4, 60), GridNote(4, 4, 62), GridNote(8, 4, 64)]


def test_assigns_one_syllable_per_note_in_order() -> None:
    notes, left = assign(NOTES, [Lyric("사", "begin"), Lyric("랑", "end"), Lyric("해")])
    assert [n.lyric for n in notes] == [Lyric("사", "begin"), Lyric("랑", "end"), Lyric("해")]
    assert left == []


def test_notes_past_the_last_syllable_hold_it() -> None:
    notes, left = assign(NOTES, [Lyric("아")])
    assert [n.lyric for n in notes] == [Lyric("아"), None, None]
    assert left == []


def test_syllables_past_the_last_note_are_returned() -> None:
    notes, left = assign(NOTES[:1], [Lyric("사", "begin"), Lyric("랑", "end")])
    assert [n.lyric for n in notes] == [Lyric("사", "begin")]
    assert left == [Lyric("랑", "end")]


def test_syllabify_reads_the_upstream_output() -> None:
    calls = []

    def run(cmd: list[str]) -> str:
        calls.append(cmd)
        return '[{"text":"사","wordEnd":false},{"text":"랑","wordEnd":true}]'

    assert syllabify("사랑\n", run=run) == [Lyric("사", "begin"), Lyric("랑", "end")]
    assert calls == [[str(CHIMERA), "syllables", "사랑"]]


@pytest.mark.integration
@pytest.mark.skipif(not CHIMERA.exists(), reason="needs the upstream CLI build")
def test_syllabify_with_the_real_cli() -> None:
    assert syllabify("사랑해 together") == [
        Lyric("사", "begin"),
        Lyric("랑", "middle"),
        Lyric("해", "end"),
        Lyric("to", "begin"),
        Lyric("ge", "middle"),
        Lyric("ther", "end"),
    ]
