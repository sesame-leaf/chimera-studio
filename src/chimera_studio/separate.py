"""Stage 1: split a song into stems with Demucs."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

MODEL = "htdemucs_6s"
STEMS = ("vocals", "drums", "bass", "guitar", "piano", "other")


class SeparateError(RuntimeError):
    pass


def _run(cmd: list[str]) -> None:
    try:
        subprocess.run(cmd, check=True)
    except FileNotFoundError as e:
        raise SeparateError(f"cannot run demucs: {e}") from e
    except subprocess.CalledProcessError as e:
        raise SeparateError(f"demucs failed (exit {e.returncode})") from e


def separate(song: Path, work: Path, run: Callable[[list[str]], None] = _run) -> dict[str, Path]:
    """Split `song` into `<work>/stems/<stem>.wav`, one file per stem in `STEMS`.

    Stems from an earlier run are replaced. Demucs writes into a scratch directory inside `work`
    that is removed afterwards.
    """
    song, work = Path(song), Path(work)
    if not song.is_file():
        raise SeparateError(f"no such file: {song}")
    stems_dir = work / "stems"
    stems_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".demucs-", dir=work) as scratch:
        cmd = [sys.executable, "-m", "demucs", "-n", MODEL, "-o", scratch, "--filename", "{stem}.{ext}", str(song)]
        run(cmd)
        produced = Path(scratch) / MODEL
        missing = [s for s in STEMS if not (produced / f"{s}.wav").is_file()]
        if missing:
            raise SeparateError(f"demucs did not write the stem(s): {', '.join(missing)}")
        stems = {}
        for s in STEMS:
            stems[s] = stems_dir / f"{s}.wav"
            shutil.move(produced / f"{s}.wav", stems[s])
    return stems
