import shutil
import wave
from pathlib import Path

import numpy as np
import pytest

from chimera_studio.render import DEFAULT_BODY, RenderError, render
from chimera_studio.transcribe.model import GridNote, Lyric
from chimera_studio.transcribe.musicxml import write_part
from chimera_studio.upstream import CHIMERA, MUSICXML_TO_NOTES, VENDOR

RATE = 48000


def write_wav(path: Path, samples: np.ndarray, rate: int = RATE) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float) / 32767


@pytest.fixture
def work(tmp_path: Path) -> Path:
    voices = tmp_path / "work" / "voices"
    voices.mkdir(parents=True)
    for name in ["lead", "bass"]:
        (voices / f"{name}.musicxml").write_text("<score-partwise/>")
    return tmp_path / "work"


def fake_tools(levels: dict[str, tuple[float, int]] | None = None, fail: str | None = None):
    """Stand-ins for musicxml-to-notes and chimera: each part sings a constant `level` for `n` samples."""
    levels = levels or {"lead": (0.25, 100), "bass": (0.5, 50)}
    calls: list[list[str]] = []

    def run(cmd: list[str]) -> None:
        calls.append(cmd)
        if cmd[0] == "bun":
            name = Path(cmd[2]).stem
            if name == fail:
                raise RenderError(f"musicxml-to-notes failed on {name}")
            Path(cmd[cmd.index("--out") + 1]).write_text("{}")
        else:
            out = Path(cmd[4])
            level, n = levels[out.name]
            write_wav(out.with_suffix(".wav"), np.full(n, level))
            Path(cmd[cmd.index("--tele") + 1]).write_bytes(b"CHTL")

    return run, calls


def test_renders_every_voice_to_a_wav_and_tele(work: Path) -> None:
    run, calls = fake_tools()

    result = render(work, run=run)

    parts = work / "parts"
    assert result.parts == {n: (parts / f"{n}.wav", parts / f"{n}.tele") for n in ["bass", "lead"]}
    assert ["bun", str(MUSICXML_TO_NOTES), str(work / "voices" / "lead.musicxml"), "P1", "--out", str(parts / "lead.json")] in calls
    assert [str(CHIMERA), "render", "notes", str(parts / "lead.json"), str(parts / "lead"), DEFAULT_BODY, "--tele", str(parts / "lead.tele")] in calls


def test_a_part_can_have_its_own_body(work: Path) -> None:
    run, calls = fake_tools()
    render(work, bodies={"bass": "male"}, run=run)
    bodies = {Path(c[4]).name: c[5] for c in calls if c[0] != "bun"}
    assert bodies == {"bass": "male", "lead": DEFAULT_BODY}


def test_an_unknown_body_is_an_error(work: Path) -> None:
    run, _ = fake_tools()
    with pytest.raises(RenderError, match="robot"):
        render(work, bodies={"bass": "robot"}, run=run)


def test_a_body_for_a_part_that_is_not_there_is_an_error(work: Path) -> None:
    run, _ = fake_tools()
    with pytest.raises(RenderError, match="tenor"):
        render(work, bodies={"tenor": "male"}, run=run)


def test_the_mix_adds_every_part_padded_to_the_longest(work: Path) -> None:
    run, _ = fake_tools()

    result = render(work, run=run)

    mix = read_wav(result.mix)
    assert len(mix) == 100
    assert mix[:50] == pytest.approx(0.75, abs=1e-3)
    assert mix[50:] == pytest.approx(0.25, abs=1e-3)


def test_a_mix_that_would_clip_is_scaled_down(work: Path) -> None:
    run, _ = fake_tools({"lead": (0.8, 10), "bass": (0.8, 10)})

    mix = read_wav(render(work, run=run).mix)

    assert mix.max() == pytest.approx(0.99, abs=1e-3)


def test_drum_parts_are_reported_not_rendered_yet(work: Path) -> None:
    (work / "voices" / "kit.drums.json").write_text("{}")
    run, calls = fake_tools()

    result = render(work, run=run)

    assert result.skipped == ["kit"]
    assert not any("kit" in " ".join(c) for c in calls)


def test_no_voices_is_an_error(tmp_path: Path) -> None:
    run, _ = fake_tools()
    with pytest.raises(RenderError, match="split"):
        render(tmp_path, run=run)


def test_a_failing_part_names_itself(work: Path) -> None:
    run, _ = fake_tools(fail="lead")
    with pytest.raises(RenderError, match="lead"):
        render(work, run=run)


@pytest.mark.integration
@pytest.mark.skipif(not CHIMERA.exists() or shutil.which("bun") is None or not (VENDOR / "src/wasm/chimera.wasm").exists(), reason="needs the upstream builds and bun")
def test_renders_with_the_real_tools(tmp_path: Path) -> None:
    voices = tmp_path / "voices"
    voices.mkdir()
    notes = [GridNote(0, 4, 60, Lyric("사", "begin")), GridNote(4, 4, 62, Lyric("랑", "end")), GridNote(8, 8, 64, Lyric("해"))]
    (voices / "lead.musicxml").write_text(write_part(notes, [120]), encoding="utf-8")
    (voices / "low.musicxml").write_text(write_part([GridNote(0, 16, 48, Lyric("du"))], [120]), encoding="utf-8")

    result = render(tmp_path, bodies={"low": "male"})

    for wav, tele in result.parts.values():
        assert tele.read_bytes()[:4] == b"CHTL"
        with wave.open(str(wav)) as w:
            # 4 beats at 120 bpm are 2 s; CHIMERA lets the last note ring out (~0.7 s)
            assert 2.0 <= w.getnframes() / w.getframerate() <= 3.0
    with wave.open(str(result.mix)) as w:
        assert w.getnframes() > 0
