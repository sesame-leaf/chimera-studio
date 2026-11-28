"""Lyrics text → sung syllables (by the upstream front ends) → one per note."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import replace

from chimera_studio.transcribe.model import GridNote, Lyric
from chimera_studio.upstream import CHIMERA


def _run(cmd: list[str]) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def to_lyrics(syllables: Sequence[dict]) -> list[Lyric]:
    """`chimera syllables` output → lyrics marked with their place in the word."""
    out = []
    in_word = False
    for i, s in enumerate(syllables):
        ends = s["wordEnd"] or i == len(syllables) - 1
        syllabic = ("middle" if in_word else "begin") if not ends else ("end" if in_word else "single")
        out.append(Lyric(s["text"], syllabic))
        in_word = not ends
    return out


def syllabify(text: str, run: Callable[[list[str]], str] = _run) -> list[Lyric]:
    """Split lyrics into the syllables CHIMERA sings, one per note, as `render notes` will."""
    return to_lyrics(json.loads(run([str(CHIMERA), "syllables", " ".join(text.split())])))


def assign(notes: Sequence[GridNote], lyrics: Sequence[Lyric]) -> tuple[list[GridNote], list[Lyric]]:
    """Give each note the next syllable, in order.

    Notes after the last syllable get none (they hold its vowel). Syllables left over after the
    last note are returned.
    """
    out = [replace(n, lyric=lyrics[i] if i < len(lyrics) else None) for i, n in enumerate(notes)]
    return out, list(lyrics[len(notes):])
