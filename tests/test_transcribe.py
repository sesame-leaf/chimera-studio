import importlib.util
import json
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from chimera_studio.transcribe.model import Lyric, Note
from chimera_studio.transcribe.pipeline import INSTRUMENT_SYLLABLE, TranscribeError, transcribe
from chimera_studio.transcribe.tempo import TempoMap
from chimera_studio.upstream import CHIMERA, MUSICXML_TO_NOTES, VENDOR

STEADY = TempoMap([i * 0.5 for i in range(64)])  # 120 bpm, starting at 0 s


@pytest.fixture
def work(tmp_path: Path) -> Path:
    stems = tmp_path / "work" / "stems"
    stems.mkdir(parents=True)
    for s in ["vocals", "drums", "bass", "guitar", "piano", "other"]:
        (stems / f"{s}.wav").write_bytes(b"")
    return tmp_path / "work"


HOP = 0.01


def frames(notes: list[Note], hop: float = HOP) -> tuple[list[float | None], float]:
    """The pitch contour a tracker would hear for `notes`."""
    out: list[float | None] = [None] * round(max((n.end for n in notes), default=0) / hop)
    for n in notes:
        for i in range(round(n.start / hop), round(n.end / hop)):
            out[i] = float(n.midi)
    return out, hop


def fakes(tempo=STEADY, heard=None):
    heard = heard or {"vocals": [Note(0.0, 0.5, 60), Note(0.5, 1.0, 62), Note(1.0, 2.0, 64)], "bass": [Note(0.0, 2.0, 36)]}
    return {
        "contour": lambda wav, stem: frames(heard[stem]),
        "track_beats": lambda wav: tempo,
        "syllabify": lambda text: [Lyric(w) for w in text.split()],
    }


def lyrics_of(path: Path) -> list[str | None]:
    root = ET.parse(path).getroot()
    return [n.findtext("lyric/text") for n in root.iter("note") if n.find("rest") is None]


def test_writes_a_score_per_monophonic_stem_and_skips_the_rest(work: Path) -> None:
    result = transcribe(work, "가 나 다", **fakes())

    assert result.scores == {"vocals": work / "scores" / "vocals.musicxml", "bass": work / "scores" / "bass.musicxml"}
    assert all(p.is_file() for p in result.scores.values())
    assert result.skipped == ["drums", "guitar", "piano", "other"]


def test_vocals_sing_the_lyrics_and_instruments_a_syllable(work: Path) -> None:
    result = transcribe(work, "가 나 다", **fakes())

    assert lyrics_of(result.scores["vocals"]) == ["가", "나", "다"]
    assert lyrics_of(result.scores["bass"]) == [INSTRUMENT_SYLLABLE]


def test_vocals_without_lyrics_sing_la(work: Path) -> None:
    result = transcribe(work, None, **fakes())
    assert lyrics_of(result.scores["vocals"]) == ["la", "la", "la"]


def test_leftover_syllables_are_reported(work: Path) -> None:
    result = transcribe(work, "가 나 다 라 마", **fakes())
    assert result.leftover == [Lyric("라"), Lyric("마")]


def test_the_score_carries_the_tempo_map(work: Path) -> None:
    beats = [i * 0.5 for i in range(9)] + [4.0 + i * 0.6 for i in range(1, 30)]  # 8 beats at 120, then 100
    heard = {"vocals": [Note(0.0, 12.0, 60)], "bass": []}
    result = transcribe(work, "아", **fakes(tempo=TempoMap(beats), heard=heard))

    root = ET.parse(result.scores["vocals"]).getroot()
    tempos = [(m.get("number"), s.get("tempo")) for m in root.iter("measure") for s in m.iter("sound")]
    assert tempos == [("1", "120"), ("3", "100")]


def test_the_score_starts_on_the_beat_before_the_song_starts(work: Path) -> None:
    late = TempoMap([0.3 + i * 0.5 for i in range(64)])  # first beat at 0.3 s
    heard = {"vocals": [Note(0.3, 0.8, 60)], "bass": []}
    result = transcribe(work, "아", **fakes(tempo=late, heard=heard))

    first = next(ET.parse(result.scores["vocals"]).getroot().iter("note"))
    assert first.find("rest") is not None and first.findtext("duration") == "4"


def test_a_stem_with_no_notes_writes_no_score(work: Path) -> None:
    result = transcribe(work, "아", **fakes(heard={"vocals": [Note(0.0, 0.5, 60)], "bass": []}))
    assert "bass" not in result.scores
    assert "bass" in result.skipped


def test_missing_stems_are_an_error(tmp_path: Path) -> None:
    with pytest.raises(TranscribeError, match="stems"):
        transcribe(tmp_path, None, **fakes())


def tone(path: Path, notes: list[tuple[float, float]], seconds_each: float, rate: int = 22050) -> None:
    import numpy as np
    import soundfile as sf

    t = np.arange(int(seconds_each * rate)) / rate
    sf.write(path, np.concatenate([a * np.sin(2 * np.pi * f * t) for f, a in notes]), rate)


def clicks(path: Path, bpm: float, seconds: float, rate: int = 22050) -> None:
    import numpy as np
    import soundfile as sf

    t = (np.arange(int(seconds * rate)) / rate) % (60 / bpm)
    sf.write(path, np.where(t < 0.05, np.exp(-t * 60) * np.sin(2 * np.pi * 1000 * t), 0.0), rate)


@pytest.mark.integration
@pytest.mark.skipif(importlib.util.find_spec("librosa") is None, reason="librosa is not installed")
@pytest.mark.skipif(not CHIMERA.exists() or shutil.which("bun") is None or not (VENDOR / "src/wasm/chimera.wasm").exists(), reason="needs the upstream builds and bun")
def test_end_to_end_on_synthetic_stems(work: Path) -> None:
    stems = work / "stems"
    tone(stems / "vocals.wav", [(440.0, 0.5), (523.25, 0.5), (392.0, 0.5), (440.0, 0.5)], 0.5)
    tone(stems / "bass.wav", [(110.0, 0.5)], 2.0)
    clicks(stems / "drums.wav", 120, 8.0)

    result = transcribe(work, "사랑해요")

    p = subprocess.run(["bun", str(MUSICXML_TO_NOTES), str(result.scores["vocals"]), "P1"], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    assert out["lyrics"] == "사랑해요"
    assert [m for m, _ in out["notes"] if m > 0] == [69, 72, 67, 69]
    # a tracked tempo wavers measure to measure, so the converter writes seconds (60 bpm)
    sung_seconds = sum(b for m, b in out["notes"] if m > 0) * 60 / out["bpm"]
    assert sung_seconds == pytest.approx(2.0, abs=0.25)  # four 0.5 s tones


def test_saves_each_contour_and_where_the_score_starts(work: Path) -> None:
    late = TempoMap([0.3 + i * 0.5 for i in range(64)])
    transcribe(work, "가 나 다", **fakes(tempo=late))

    vocals = json.loads((work / "analysis" / "vocals.f0.json").read_text())
    assert vocals["hop"] == HOP and len(vocals["midi"]) == 200 and vocals["midi"][0] == 60.0
    timing = json.loads((work / "analysis" / "timing.json").read_text())
    assert timing["score_start"] == pytest.approx(-0.2)  # the beat before 0.3 s


def test_a_slow_tracked_tempo_is_doubled(work: Path) -> None:
    half = TempoMap([i * 1.0 for i in range(64)])  # 60 bpm: likely the real beat's half
    result = transcribe(work, "가 나 다", **fakes(tempo=half))
    tempos = [s.get("tempo") for s in ET.parse(result.scores["vocals"]).getroot().iter("sound")]
    assert tempos == ["120"]
