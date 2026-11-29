"""Stage 3: `<work>/voices/*.musicxml` (one singer each, from split) → CHIMERA sings each part.

Each voice goes through the upstream converter (`musicxml-to-notes.ts`) to a notes JSON, then
`chimera render notes ... --tele` writes `<work>/parts/<name>.wav` and `.tele`. The parts are
added into `<work>/mix.wav`, scaled down if the sum would clip. Every voice's score starts at the
same place (split keeps the scores aligned), so the parts line up sample for sample.

Drum parts (`<name>.drums.json`) are not rendered yet: they need the beatbox patch.
"""

from __future__ import annotations

import subprocess
import wave
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from chimera_studio.upstream import CHIMERA, MUSICXML_TO_NOTES

BODIES = ("male", "female", "child")
DEFAULT_BODY = "female"
PEAK = 0.99


class RenderError(RuntimeError):
    pass


@dataclass
class RenderResult:
    parts: dict[str, tuple[Path, Path]] = field(default_factory=dict)
    mix: Path | None = None
    skipped: list[str] = field(default_factory=list)


def _run(cmd: list[str]) -> None:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RenderError(f"{Path(cmd[1]).name if cmd[0] == 'bun' else 'chimera'} failed: {p.stderr.strip() or p.stdout.strip()}")


def _read(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path)) as w:
        if w.getsampwidth() != 2:
            raise RenderError(f"{path}: expected 16-bit PCM")
        data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32767
        return data.reshape(-1, w.getnchannels()), w.getframerate()


def _write(path: Path, samples: np.ndarray, rate: int) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(samples.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.round(np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


def mix(wavs: list[Path], out: Path) -> Path:
    tracks = [_read(p) for p in wavs]
    rates = {r for _, r in tracks}
    channels = {t.shape[1] for t, _ in tracks}
    if len(rates) != 1 or len(channels) != 1:
        raise RenderError(f"parts differ in sample rate or channels: {rates}, {channels}")
    total = np.zeros((max(len(t) for t, _ in tracks), channels.pop()))
    for t, _ in tracks:
        total[: len(t)] += t
    peak = np.abs(total).max(initial=0.0)
    if peak > PEAK:
        total *= PEAK / peak
    _write(out, total, rates.pop())
    return out


def render(work: Path, bodies: dict[str, str] | None = None, *, run: Callable[[list[str]], None] = _run) -> RenderResult:
    work = Path(work)
    bodies = bodies or {}
    voices = sorted((work / "voices").glob("*.musicxml"))
    drums = sorted(p.name.removesuffix(".drums.json") for p in (work / "voices").glob("*.drums.json"))
    if not voices:
        raise RenderError(f"no {work / 'voices'}/*.musicxml: run split first")
    names = {v.stem for v in voices}
    for name, body in bodies.items():
        if name not in names:
            raise RenderError(f"--body {name}={body}: there is no voice {name} (voices: {', '.join(sorted(names))})")
        if body not in BODIES:
            raise RenderError(f"--body {name}={body}: the body is one of {', '.join(BODIES)}")

    parts = work / "parts"
    parts.mkdir(parents=True, exist_ok=True)
    result = RenderResult(skipped=drums)
    for v in voices:
        name = v.stem
        notes, stem = parts / f"{name}.json", parts / name
        try:
            run(["bun", str(MUSICXML_TO_NOTES), str(v), "P1", "--out", str(notes)])
            run([str(CHIMERA), "render", "notes", str(notes), str(stem), bodies.get(name, DEFAULT_BODY), "--tele", str(parts / f"{name}.tele")])
        except RenderError as e:
            raise RenderError(f"{name}: {e}") from e
        result.parts[name] = (stem.with_suffix(".wav"), parts / f"{name}.tele")
    result.mix = mix([w for w, _ in result.parts.values()], work / "mix.wav")
    return result
