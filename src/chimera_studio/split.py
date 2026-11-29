"""Stage 2b: scores → one singer per file.

A score (MusicXML `.musicxml`/`.xml`, or compressed `.mxl`) may hold several parts, several voices
in a part (`<backup>`/`<voice>`) and chords. The upstream converter (tools/musicxml-to-notes.ts)
takes one part, one voice, and sings only a chord's first note. So every score is split into
`<work>/voices/<name>.musicxml` files, each a one-part (`P1`), one-voice, chord-free score:

- one file per part; per voice when a part has several (`<part>-v<N>`, N the MusicXML voice);
  per chord line when a voice has chords (`<part>-<k>`, k=1 the top line). Both combine:
  `piano-v1-2`. `<part>` is the part name as a lowercase ASCII slug, or the part id when the
  name has no ASCII letters; a name taken by an earlier part gets `-<part id>` (same file) or
  `-<file stem>` (another file).
- chords: a voice gets as many lines as its largest chord. Each chord's notes go top-down to
  lines 1, 2, …; a line with no note in a chord rests for it. A tie is kept only where the same
  line holds the same pitch.
- lyrics: line 1 keeps the voice's lyrics; the other lines sing `CHORD_SYLLABLE` on each note
  they start (not on tied continuations), and so does every line of a voice with no lyrics at
  all. A line whose first note has no lyric gets `CHORD_SYLLABLE` there (the converter needs one).
- kept in every file: each measure's number, attributes (divisions, key, time, the voice's own
  clef), directions (tempo, dynamics, words) and barlines (repeats, endings) at their places.
  Grace and cue notes, beams, staves and `<harmony>` are dropped. Gaps in a voice are filled
  with rests written as plain or dotted note values.

Drum parts (unpitched notes, or a percussion clef) are not written as MusicXML but as
`<work>/voices/<name>.drums.json`, for the beatbox:

    {
      "source": "song.musicxml", "part": "Drums",
      "tempos": [[beat, bpm], ...],             # every <sound tempo>; beats are quarter notes from the score's start
      "beats_per_measure": [[beat, beats], ...],  # quarter notes per measure, from each time signature change
      "hits": [[beat, instrument], ...]          # instrument: the score-instrument's name, else the display pitch ("E5")
    }

Repeats are not expanded in drum hits (the pitched parts get theirs expanded by the converter).
"""

from __future__ import annotations

import copy
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

CHORD_SYLLABLE = "u"
STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
KEEP = {"attributes", "direction", "barline", "sound"}
# (length in quarter notes, type, dots), longest first
VALUES = [(4, "whole", 0), (3, "half", 1), (2, "half", 0), (1.5, "quarter", 1), (1, "quarter", 0), (0.75, "eighth", 1), (0.5, "eighth", 0), (0.375, "16th", 1), (0.25, "16th", 0), (0.125, "32nd", 0)]


class SplitError(RuntimeError):
    pass


@dataclass
class SplitResult:
    voices: dict[str, Path] = field(default_factory=dict)
    drums: dict[str, Path] = field(default_factory=dict)


def slug(name: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_).strip("-")


def read_score(path: Path) -> ET.Element:
    path = Path(path)
    if path.suffix.lower() == ".mxl":
        with zipfile.ZipFile(path) as z:
            container = ET.fromstring(z.read("META-INF/container.xml"))
            rootfile = next((e.get("full-path") for e in container.iter() if e.tag.endswith("rootfile")), None)
            if not rootfile:
                raise SplitError(f"{path}: no rootfile in META-INF/container.xml")
            root = ET.fromstring(z.read(rootfile))
    else:
        root = ET.parse(path).getroot()
    if root.tag == "score-timewise":
        raise SplitError(f"{path}: only partwise scores are supported (this one is timewise); re-export it as partwise MusicXML")
    if root.tag != "score-partwise":
        raise SplitError(f"{path}: not a MusicXML score (<{root.tag}>)")
    return root


# ---------------------------------------------------------------- reading a part


@dataclass
class Event:
    pos: int  # onset in the measure, in divisions
    dur: int
    voice: str
    staff: str | None
    chord: bool
    el: ET.Element

    @property
    def midi(self) -> int | None:
        p = self.el.find("pitch")
        if p is None:
            return None
        return 12 * (int(p.findtext("octave")) + 1) + STEPS[p.findtext("step")] + round(float(p.findtext("alter") or 0))

    @property
    def unpitched(self) -> bool:
        return self.el.find("unpitched") is not None


@dataclass
class Measure:
    el: ET.Element
    length: int
    divisions: int
    events: list[Event]
    furniture: list[tuple[int, ET.Element]]


def read_part(part: ET.Element) -> list[Measure]:
    measures = []
    divisions = 1
    for m in part.findall("measure"):
        pos = last_onset = length = 0
        events, furniture = [], []
        for child in m:
            if child.tag == "note":
                if child.find("grace") is not None or child.find("cue") is not None:
                    continue
                dur = int(child.findtext("duration") or 0)
                chord = child.find("chord") is not None
                if not chord:
                    last_onset = pos
                    pos += dur
                events.append(Event(last_onset, dur, child.findtext("voice") or "1", child.findtext("staff"), chord, child))
            elif child.tag == "backup":
                pos -= int(child.findtext("duration") or 0)
            elif child.tag == "forward":
                pos += int(child.findtext("duration") or 0)
            elif child.tag in KEEP:
                if child.tag == "attributes" and child.findtext("divisions"):
                    divisions = int(child.findtext("divisions"))
                furniture.append((pos, child))
            length = max(length, pos)
        measures.append(Measure(m, length, divisions, events, furniture))
    return measures


def is_drum_part(measures: list[Measure]) -> bool:
    for m in measures:
        if any(e.unpitched for e in m.events):
            return True
        for _, f in m.furniture:
            if f.tag == "attributes" and any(c.findtext("sign") == "percussion" for c in f.iter("clef")):
                return True
    return False


# ---------------------------------------------------------------- writing lines


def _rests(length: int, divisions: int) -> list[ET.Element]:
    """Rests filling `length` divisions, as plain or dotted values where they fit."""
    out = []
    for quarters, kind, dots in VALUES:
        d = quarters * divisions
        if d != int(d) or d <= 0:
            continue
        while length >= d:
            out.append(_rest(int(d), kind, dots))
            length -= int(d)
    if length > 0:
        out.append(_rest(length, None, 0))
    return out


def _rest(duration: int, kind: str | None, dots: int) -> ET.Element:
    n = ET.Element("note")
    ET.SubElement(n, "rest")
    ET.SubElement(n, "duration").text = str(duration)
    ET.SubElement(n, "voice").text = "1"
    if kind:
        ET.SubElement(n, "type").text = kind
        for _ in range(dots):
            ET.SubElement(n, "dot")
    return n


def _rest_like(note: ET.Element) -> ET.Element:
    """A rest as long as `note`, keeping its written shape (type, dots, tuplet)."""
    n = ET.Element("note")
    ET.SubElement(n, "rest")
    n.append(copy.deepcopy(note.find("duration")))
    ET.SubElement(n, "voice").text = "1"
    for tag in ("type", "dot", "time-modification"):
        for e in note.findall(tag):
            n.append(copy.deepcopy(e))
    return n


def _clean(note: ET.Element) -> ET.Element:
    n = copy.deepcopy(note)
    for tag in ("chord", "staff", "beam", "lyric", "tie"):
        for e in n.findall(tag):
            n.remove(e)
    v = n.find("voice")
    if v is None:
        v = ET.Element("voice")
        n.insert(list(n).index(n.find("duration")) + 1, v)
    v.text = "1"
    for nots in n.findall("notations"):
        for t in nots.findall("tied"):
            nots.remove(t)
        if not len(nots):
            n.remove(nots)
    return n


def _tie_types(note: ET.Element) -> set[str]:
    return {t.get("type") for t in note.findall("tie")}


def _set_ties(note: ET.Element, types: set[str]) -> None:
    if not types:
        return
    at = list(note).index(note.find("duration")) + 1
    for t in sorted(types, key=lambda x: x != "stop"):  # stop before start
        note.insert(at, ET.Element("tie", type=t))
        at += 1
    nots = note.find("notations")
    if nots is None:
        nots = ET.Element("notations")
        lyric = note.find("lyric")
        note.insert(list(note).index(lyric) if lyric is not None else len(note), nots)
    for t in sorted(types, key=lambda x: x != "stop"):
        nots.insert(0 if t == "stop" else len(nots), ET.Element("tied", type=t))


def _lyric(text: str) -> ET.Element:
    ly = ET.Element("lyric", number="1")
    ET.SubElement(ly, "syllabic").text = "single"
    ET.SubElement(ly, "text").text = text
    return ly


@dataclass
class Line:
    """One singer's notes, measure by measure: (onset, element to write, the note whose lyrics it
    takes, the source's tie types, MIDI pitch or None for a rest)."""

    measures: list[list[tuple[int, ET.Element, ET.Element | None, set[str], int | None]]]


def build_lines(measures: list[Measure], voice: str, staff: str | None) -> list[Line]:
    slots_per_measure = []
    widest = 1
    for m in measures:
        slots: list[list[Event]] = []
        for e in m.events:
            if e.voice != voice:
                continue
            if e.chord and slots:
                slots[-1].append(e)
            else:
                slots.append([e])
        slots_per_measure.append(slots)
        widest = max([widest] + [sum(e.midi is not None for e in s) for s in slots])

    has_lyrics = any(e.el.find("lyric") is not None for m in measures for e in m.events if e.voice == voice)
    lines = []
    for k in range(widest):
        out = []
        for m, slots in zip(measures, slots_per_measure):
            row = []
            cursor = 0
            for slot in slots:
                first = slot[0]
                if first.pos < cursor:  # overlapping notes in one voice: keep the earlier
                    continue
                if first.pos > cursor:
                    row += [(cursor, r, None, set(), None) for r in _rests(first.pos - cursor, m.divisions)]
                pitched = sorted((e for e in slot if e.midi is not None), key=lambda e: -e.midi)
                if k < len(pitched):
                    src = pitched[k]
                    el = _clean(src.el)
                    lyric_src = src.el if src.el.find("lyric") is not None else next((e.el for e in pitched if e.el.find("lyric") is not None), None)
                    row.append((first.pos, el, lyric_src, _tie_types(src.el), src.midi))
                else:
                    row.append((first.pos, _rest_like(first.el), None, set(), None))
                cursor = first.pos + first.dur
            if cursor < m.length:
                row += [(cursor, r, None, set(), None) for r in _rests(m.length - cursor, m.divisions)]
            out.append(row)
        lines.append(_finish(Line(out), keep_lyrics=k == 0 and has_lyrics))
    return lines


def _finish(line: Line, keep_lyrics: bool) -> Line:
    flat = [item for row in line.measures for item in row]
    sung = [i for i, (_, el, _, _, midi) in enumerate(flat) if midi is not None]
    ties: dict[int, set[str]] = {i: set(flat[i][3]) for i in sung}
    for i in sung:
        nxt = i + 1
        if "start" in ties[i] and not (nxt in ties and flat[nxt][4] == flat[i][4] and "stop" in flat[nxt][3]):
            ties[i].discard("start")
    for i in sung:
        prv = i - 1
        if "stop" in ties[i] and not (prv in ties and flat[prv][4] == flat[i][4] and "start" in ties[prv]):
            ties[i].discard("stop")

    first_sung = True
    for i in sung:
        _, el, lyric_src, _, _ = flat[i]
        _set_ties(el, ties[i])
        continuation = "stop" in ties[i]
        if keep_lyrics and lyric_src is not None and not continuation:
            for ly in lyric_src.findall("lyric"):
                el.append(copy.deepcopy(ly))
        elif not keep_lyrics and not continuation:
            el.append(_lyric(CHORD_SYLLABLE))
        if first_sung and el.find("lyric") is None:
            el.append(_lyric(CHORD_SYLLABLE))
        first_sung = False
    return line


def _furniture_copy(el: ET.Element, staff: str | None) -> ET.Element | None:
    e = copy.deepcopy(el)
    for s in e.findall("staff"):
        e.remove(s)
    if e.tag == "attributes":
        for tag in ("staves", "part-symbol"):
            for x in e.findall(tag):
                e.remove(x)
        clefs = e.findall("clef")
        if len(clefs) > 1 or any(c.get("number") for c in clefs):
            want = staff or "1"
            keep = next((c for c in clefs if (c.get("number") or "1") == want), None)
            for c in clefs:
                if c is not keep:
                    e.remove(c)
            if keep is not None and "number" in keep.attrib:
                del keep.attrib["number"]
        if not len(e):
            return None
    return e


def write_line(measures: list[Measure], line: Line, staff: str | None, name: str) -> str:
    root = ET.Element("score-partwise", version="4.0")
    sp = ET.SubElement(ET.SubElement(root, "part-list"), "score-part", id="P1")
    ET.SubElement(sp, "part-name").text = name
    part = ET.SubElement(root, "part", id="P1")
    for m, row in zip(measures, line.measures):
        out = ET.SubElement(part, "measure", {k: v for k, v in m.el.attrib.items() if k in ("number", "implicit")})
        furniture = [(pos, f) for pos, f in m.furniture]
        fi = 0
        for pos, el, *_ in row:
            while fi < len(furniture) and furniture[fi][0] <= pos:
                f = _furniture_copy(furniture[fi][1], staff)
                if f is not None:
                    out.append(f)
                fi += 1
            out.append(el)
        for _, f in furniture[fi:]:
            f = _furniture_copy(f, staff)
            if f is not None:
                out.append(f)
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


# ---------------------------------------------------------------- drums


def drum_hits(measures: list[Measure], instruments: dict[str, str]) -> dict:
    tempos, meters, hits = [], [], []
    start = 0.0
    for m in measures:
        for pos, f in m.furniture:
            for s in f.iter("sound"):
                if s.get("tempo"):
                    tempos.append([start + pos / m.divisions, float(s.get("tempo"))])
            if f.tag == "attributes":
                t = f.find("time")
                if t is not None and t.findtext("beats"):
                    beats = float(t.findtext("beats")) * 4 / float(t.findtext("beat-type") or 4)
                    if not meters or meters[-1][1] != beats:
                        meters.append([start + pos / m.divisions, beats])
        for e in m.events:
            if e.el.find("rest") is not None or "stop" in _tie_types(e.el):
                continue
            inst = e.el.find("instrument")
            if inst is not None and inst.get("id") in instruments:
                name = instruments[inst.get("id")]
            else:
                p = e.el.find("unpitched")
                if p is not None:
                    name = f"{p.findtext('display-step')}{p.findtext('display-octave')}"
                else:
                    name = f"{e.el.findtext('pitch/step')}{e.el.findtext('pitch/octave')}"
            hits.append([start + e.pos / m.divisions, name])
        length = m.length
        if not length and meters:
            length = int(meters[-1][1] * m.divisions)
        start += length / m.divisions
    hits.sort(key=lambda h: h[0])
    return {"tempos": tempos, "beats_per_measure": meters, "hits": hits}


# ---------------------------------------------------------------- the stage


def split(scores: Sequence[Path], work: Path) -> SplitResult:
    work = Path(work)
    voices_dir = work / "voices"
    voices_dir.mkdir(parents=True, exist_ok=True)
    for old in list(voices_dir.glob("*.musicxml")) + list(voices_dir.glob("*.drums.json")):
        old.unlink()

    result = SplitResult()
    taken: dict[str, str] = {}  # part base name → the file it came from
    for path in scores:
        path = Path(path)
        if not path.is_file():
            raise SplitError(f"no such file: {path}")
        root = read_score(path)
        parts = {p.get("id"): p for p in root.findall("part-list/score-part")}
        part_els = root.findall("part")
        if not part_els:
            raise SplitError(f"{path}: the score has no parts")
        for part_el in part_els:
            pid = part_el.get("id") or "p"
            sp = parts.get(pid)
            display = (sp.findtext("part-name") if sp is not None else None) or pid
            base = slug(display) or slug(pid) or "part"
            if base in taken:
                base = f"{base}-{slug(pid) if taken[base] == str(path) else slug(path.stem)}"
                n = 2
                while base in taken:
                    base, n = f"{base}-{n}", n + 1
            taken[base] = str(path)

            measures = read_part(part_el)
            if is_drum_part(measures):
                instruments = {i.get("id"): i.findtext("instrument-name") for i in (sp.findall("score-instrument") if sp is not None else [])}
                data = {"source": path.name, "part": display, **drum_hits(measures, instruments)}
                out = voices_dir / f"{base}.drums.json"
                out.write_text(json.dumps(data, ensure_ascii=False, indent=1))
                result.drums[base] = out
                continue

            voice_ids = sorted({e.voice for m in measures for e in m.events if e.midi is not None}, key=lambda v: (len(v), v))
            for voice in voice_ids:
                staffs = Counter(e.staff for m in measures for e in m.events if e.voice == voice and e.staff)
                staff = staffs.most_common(1)[0][0] if staffs else None
                lines = build_lines(measures, voice, staff)
                for k, line in enumerate(lines):
                    name = base + (f"-v{voice}" if len(voice_ids) > 1 else "") + (f"-{k + 1}" if len(lines) > 1 else "")
                    out = voices_dir / f"{name}.musicxml"
                    out.write_text(write_line(measures, line, staff, name), encoding="utf-8")
                    result.voices[name] = out
    return result
