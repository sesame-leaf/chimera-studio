import importlib.util
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path

import pytest

from chimera_studio.separate import MODEL, STEMS, SeparateError, separate


def fake_demucs(produce: list[str]):
    """A runner standing in for demucs: records its command and writes the stems it is told to."""
    calls: list[list[str]] = []

    def run(cmd: list[str]) -> None:
        calls.append(cmd)
        out = Path(cmd[cmd.index("-o") + 1]) / MODEL
        out.mkdir(parents=True)
        for stem in produce:
            (out / f"{stem}.wav").write_bytes(b"RIFF" + stem.encode())

    return run, calls


@pytest.fixture
def song(tmp_path: Path) -> Path:
    p = tmp_path / "song.mp3"
    p.write_bytes(b"ID3")
    return p


def test_six_stems_of_the_6s_model() -> None:
    assert MODEL == "htdemucs_6s"
    assert STEMS == ("vocals", "drums", "bass", "guitar", "piano", "other")


def test_writes_every_stem_into_work_stems(song: Path, tmp_path: Path) -> None:
    run, calls = fake_demucs(list(STEMS))
    work = tmp_path / "work"

    stems = separate(song, work, run=run)

    assert stems == {s: work / "stems" / f"{s}.wav" for s in STEMS}
    for s in STEMS:
        assert stems[s].read_bytes() == b"RIFF" + s.encode()
    assert len(calls) == 1


def test_runs_demucs_with_the_model_and_one_file_per_stem(song: Path, tmp_path: Path) -> None:
    run, calls = fake_demucs(list(STEMS))

    separate(song, tmp_path / "work", run=run)

    cmd = calls[0]
    assert cmd[cmd.index("-n") + 1] == MODEL
    assert cmd[cmd.index("--filename") + 1] == "{stem}.{ext}"
    assert cmd[-1] == str(song)


def test_leaves_no_demucs_scratch_in_work(song: Path, tmp_path: Path) -> None:
    run, _ = fake_demucs(list(STEMS))
    work = tmp_path / "work"

    separate(song, work, run=run)

    assert sorted(p.name for p in work.iterdir()) == ["stems"]


def test_a_missing_song_fails_before_running_demucs(tmp_path: Path) -> None:
    run, calls = fake_demucs(list(STEMS))

    with pytest.raises(SeparateError, match="no such file"):
        separate(tmp_path / "missing.mp3", tmp_path / "work", run=run)

    assert calls == []


def test_a_missing_stem_is_an_error(song: Path, tmp_path: Path) -> None:
    run, _ = fake_demucs([s for s in STEMS if s != "piano"])

    with pytest.raises(SeparateError, match="piano"):
        separate(song, tmp_path / "work", run=run)


def test_stems_from_an_earlier_run_are_replaced(song: Path, tmp_path: Path) -> None:
    work = tmp_path / "work"
    (work / "stems").mkdir(parents=True)
    (work / "stems" / "vocals.wav").write_bytes(b"old")
    run, _ = fake_demucs(list(STEMS))

    separate(song, work, run=run)

    assert (work / "stems" / "vocals.wav").read_bytes() == b"RIFFvocals"


def write_tone(path: Path, seconds: float = 4.0, rate: int = 44100) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = bytearray()
        for i in range(int(seconds * rate)):
            v = int(8000 * math.sin(2 * math.pi * 220 * i / rate))
            frames += struct.pack("<hh", v, v)
        w.writeframes(bytes(frames))


@pytest.mark.integration
@pytest.mark.skipif(importlib.util.find_spec("demucs") is None, reason="demucs is not installed")
def test_real_demucs_separates_a_short_clip(tmp_path: Path) -> None:
    song = tmp_path / "tone.wav"
    write_tone(song)

    stems = separate(song, tmp_path / "work")

    for s in STEMS:
        with wave.open(str(stems[s])) as w:
            assert w.getnframes() > 0


@pytest.mark.integration
@pytest.mark.skipif(importlib.util.find_spec("demucs") is None, reason="demucs is not installed")
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_real_demucs_separates_an_mp3(tmp_path: Path) -> None:
    tone = tmp_path / "tone.wav"
    write_tone(tone)
    song = tmp_path / "tone.mp3"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(tone), str(song)], check=True)

    stems = separate(song, tmp_path / "work")

    with wave.open(str(stems["vocals"])) as w:
        assert w.getnframes() / w.getframerate() == pytest.approx(4.0, abs=0.1)
