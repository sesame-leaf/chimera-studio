"""How well a score matches the stem it was transcribed from.

The score is played back as a pitch per frame (a perfect instrument) and compared, frame by frame,
with the pitch contour tracked from the stem. The measures are the usual melody-extraction ones:

- voicing recall: of the frames where the stem sounds, the share where the score has a note
- voicing false alarm: of the frames where the stem is silent, the share where the score has a note
- raw pitch accuracy: of the frames where the stem sounds, the share where the score's pitch is
  within half a semitone
- raw chroma accuracy: the same, with octave errors forgiven
"""

from __future__ import annotations

import bisect
import json
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


@dataclass
class Metrics:
    voicing_recall: float
    voicing_false_alarm: float
    raw_pitch_accuracy: float
    raw_chroma_accuracy: float
    notes: int = 0


def score_timeline(path: Path) -> list[tuple[float, float, int]]:
    """A one-part MusicXML score → (start, end, midi) in seconds from the score's start.

    Tied pieces are one note. Tempo comes from each `<sound tempo>`.
    """
    root = ET.parse(path).getroot()
    divisions, bpm, t = 1, 120.0, 0.0
    out: list[list] = []
    tie_open = False
    for m in root.iter("measure"):
        for e in m:
            if e.tag == "attributes" and e.findtext("divisions"):
                divisions = int(e.findtext("divisions"))
            for s in e.iter("sound"):
                if s.get("tempo"):
                    bpm = float(s.get("tempo"))
            if e.tag != "note" or e.find("chord") is not None:
                continue
            seconds = int(e.findtext("duration")) / divisions * 60 / bpm
            if e.find("rest") is not None:
                tie_open = False
            else:
                p = e.find("pitch")
                midi = 12 * (int(p.findtext("octave")) + 1) + STEP[p.findtext("step")] + round(float(p.findtext("alter") or 0))
                ties = {x.get("type") for x in e.findall("tie")}
                if tie_open and "stop" in ties and out and out[-1][2] == midi:
                    out[-1][1] = t + seconds
                else:
                    out.append([t, t + seconds, midi])
                tie_open = "start" in ties
            t += seconds
    return [tuple(n) for n in out]


def frame_metrics(midi: Sequence[float | None], hop: float, timeline: Sequence[tuple[float, float, int]], score_start: float = 0.0) -> Metrics:
    starts = [s for s, _, _ in timeline]

    def score_pitch(t: float) -> int | None:
        i = bisect.bisect_right(starts, t) - 1
        if i >= 0 and t < timeline[i][1]:
            return timeline[i][2]
        return None

    voiced = unvoiced = hit = false_alarm = pitch_ok = chroma_ok = 0
    for i, ref in enumerate(midi):
        est = score_pitch(i * hop - score_start)
        if ref is None:
            unvoiced += 1
            false_alarm += est is not None
            continue
        voiced += 1
        if est is None:
            continue
        hit += 1
        d = abs(est - ref)
        pitch_ok += d <= 0.5
        c = d % 12
        chroma_ok += min(c, 12 - c) <= 0.5

    def share(a: int, b: int) -> float:
        return a / b if b else 0.0

    return Metrics(share(hit, voiced), share(false_alarm, unvoiced), share(pitch_ok, voiced), share(chroma_ok, voiced), len(timeline))


def evaluate(work: Path) -> dict[str, Metrics]:
    """Score every `<work>/scores/<stem>.musicxml` against `<work>/analysis/<stem>.f0.json`, and
    write `<work>/analysis/report.json`."""
    work = Path(work)
    analysis = work / "analysis"
    score_start = json.loads((analysis / "timing.json").read_text())["score_start"]
    report = {}
    for score in sorted((work / "scores").glob("*.musicxml")):
        f0 = analysis / f"{score.stem}.f0.json"
        if not f0.is_file():
            continue
        c = json.loads(f0.read_text())
        report[score.stem] = frame_metrics(c["midi"], c["hop"], score_timeline(score), score_start)
    (analysis / "report.json").write_text(json.dumps({k: asdict(v) for k, v in report.items()}, indent=2))
    return report
