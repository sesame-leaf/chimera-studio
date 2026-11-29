from pathlib import Path

import pytest

from chimera_studio.cli import main

STAGES = ["separate", "transcribe", "render", "video", "all"]
TOOLS = ["apply-patches", "evaluate"]
UNIMPLEMENTED = ["video", "all"]


def test_help_lists_every_stage(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        main(["--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    for stage in STAGES + TOOLS:
        assert stage in out


def test_no_command_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 2


@pytest.mark.parametrize("stage", UNIMPLEMENTED)
def test_unimplemented_stages_fail_clearly(stage: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([stage]) == 1
    assert "not implemented" in capsys.readouterr().err


def test_separate_command(tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch) -> None:
    calls = []

    def fake_separate(song, work):
        calls.append((song, work))
        return {"vocals": work / "stems" / "vocals.wav"}

    monkeypatch.setattr("chimera_studio.cli.separate", fake_separate)

    assert main(["separate", str(tmp_path / "a.mp3"), "--work", str(tmp_path / "w")]) == 0
    assert calls == [(tmp_path / "a.mp3", tmp_path / "w")]
    assert "vocals" in capsys.readouterr().out


def test_separate_work_dir_defaults_to_the_song_name(tmp_path, monkeypatch) -> None:
    calls = []
    monkeypatch.setattr("chimera_studio.cli.separate", lambda song, work: calls.append(work) or {})
    monkeypatch.chdir(tmp_path)

    main(["separate", "music/My Song.mp3"])

    assert calls == [Path("My Song")]


def test_separate_errors_are_reported(tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch) -> None:
    from chimera_studio.separate import SeparateError

    def boom(song, work):
        raise SeparateError("no such file: a.mp3")

    monkeypatch.setattr("chimera_studio.cli.separate", boom)

    assert main(["separate", "a.mp3"]) == 1
    assert "no such file: a.mp3" in capsys.readouterr().err


def test_apply_patches_command(tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch) -> None:
    calls = []

    class Result:
        applied = ["0001-x.patch"]
        skipped = ["0002-y.patch"]

    def fake_apply(repo, patches):
        calls.append((repo, patches))
        return Result()

    monkeypatch.setattr("chimera_studio.cli.apply_patches", fake_apply)

    assert main(["apply-patches", "--repo", str(tmp_path / "r"), "--patches", str(tmp_path / "p")]) == 0
    assert calls == [(tmp_path / "r", tmp_path / "p")]
    out = capsys.readouterr().out
    assert "applied 0001-x.patch" in out
    assert "skipped 0002-y.patch" in out


def test_transcribe_command_reads_the_lyrics_file(tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch) -> None:
    from chimera_studio.transcribe.model import Lyric
    from chimera_studio.transcribe.pipeline import TranscribeResult

    calls = []

    def fake(work, lyrics):
        calls.append((work, lyrics))
        return TranscribeResult(scores={"vocals": work / "scores" / "vocals.musicxml"}, skipped=["drums"], leftover=[Lyric("요")])

    monkeypatch.setattr("chimera_studio.cli.transcribe", fake)
    lyrics = tmp_path / "lyrics.txt"
    lyrics.write_text("사랑해요\n", encoding="utf-8")

    assert main(["transcribe", str(tmp_path / "w"), "--lyrics", str(lyrics)]) == 0
    assert calls == [(tmp_path / "w", "사랑해요\n")]
    out, err = capsys.readouterr()
    assert "vocals" in out
    assert "skipped: drums" in err
    assert "1 syllable(s) left over" in err and "요" in err


def test_transcribe_without_lyrics(tmp_path, monkeypatch) -> None:
    from chimera_studio.transcribe.pipeline import TranscribeResult

    calls = []
    monkeypatch.setattr("chimera_studio.cli.transcribe", lambda work, lyrics: calls.append(lyrics) or TranscribeResult())

    assert main(["transcribe", str(tmp_path)]) == 0
    assert calls == [None]


def test_transcribe_errors_are_reported(tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch) -> None:
    from chimera_studio.transcribe.pipeline import TranscribeError

    def boom(work, lyrics):
        raise TranscribeError("no drums.wav")

    monkeypatch.setattr("chimera_studio.cli.transcribe", boom)

    assert main(["transcribe", str(tmp_path)]) == 1
    assert "no drums.wav" in capsys.readouterr().err


def test_transcribe_with_a_missing_lyrics_file(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["transcribe", str(tmp_path), "--lyrics", str(tmp_path / "nope.txt")]) == 1
    assert "nope.txt" in capsys.readouterr().err


def test_evaluate_command_prints_a_table(tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch) -> None:
    from chimera_studio.evaluate import Metrics

    monkeypatch.setattr("chimera_studio.cli.evaluate", lambda work: {"vocals": Metrics(0.9, 0.1, 0.6, 0.7, 42)})

    assert main(["evaluate", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "vocals" in out and "60.0%" in out and "42" in out


def test_evaluate_without_analysis_is_an_error(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["evaluate", str(tmp_path)]) == 1
    assert "transcribe" in capsys.readouterr().err


def test_render_command_passes_bodies(tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch) -> None:
    from chimera_studio.render import RenderResult

    calls = []

    def fake(work, bodies):
        calls.append((work, bodies))
        return RenderResult(parts={"lead": (work / "parts/lead.wav", work / "parts/lead.tele")}, mix=work / "mix.wav", skipped=["kit"])

    monkeypatch.setattr("chimera_studio.cli.render", fake)

    assert main(["render", str(tmp_path), "--body", "bass=male", "--body", "lead=child"]) == 0
    assert calls == [(tmp_path, {"bass": "male", "lead": "child"})]
    out, err = capsys.readouterr()
    assert "lead" in out and "mix.wav" in out
    assert "kit" in err


def test_render_rejects_a_malformed_body(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["render", str(tmp_path), "--body", "bass"]) == 1
    assert "name=body" in capsys.readouterr().err


def test_render_errors_are_reported(tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch) -> None:
    from chimera_studio.render import RenderError

    def boom(work, bodies):
        raise RenderError("no voices: run split first")

    monkeypatch.setattr("chimera_studio.cli.render", boom)
    assert main(["render", str(tmp_path)]) == 1
    assert "run split first" in capsys.readouterr().err


def test_split_is_listed_in_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "split" in capsys.readouterr().out


def test_split_command(tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch) -> None:
    from chimera_studio.split import SplitResult

    calls = []

    def fake(scores, work):
        calls.append((scores, work))
        return SplitResult(voices={"piano-1": work / "voices" / "piano-1.musicxml"}, drums={"drums": work / "voices" / "drums.drums.json"})

    monkeypatch.setattr("chimera_studio.cli.split", fake)

    assert main(["split", str(tmp_path / "a.musicxml"), str(tmp_path / "b.mxl"), "--work", str(tmp_path / "w")]) == 0
    assert calls == [([tmp_path / "a.musicxml", tmp_path / "b.mxl"], tmp_path / "w")]
    out = capsys.readouterr().out
    assert "piano-1" in out and "drums" in out


def test_split_errors_are_reported(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["split", str(tmp_path / "missing.musicxml"), "--work", str(tmp_path / "w")]) == 1
    assert "missing.musicxml" in capsys.readouterr().err
