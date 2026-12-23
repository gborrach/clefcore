"""The `[import]` extra: ABC, Humdrum **kern and other formats through
music21. music21 converts the file to MusicXML, and the native reader takes it from there, so the
"not represented" report is the same as for MusicXML. music21 is imported only here, when needed.
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from ..collector import resume
from ..score.model import Score, sorted_events
from ..score.pitch import MusicError

Q = Fraction
FORMATS = {".abc": "abc", ".krn": "humdrum", ".kern": "humdrum", ".mei": "mei", ".cap": "capella",
           ".capx": "capella", ".nwc": "noteworthy", ".rntxt": "romantext"}


class MissingComponent(Exception):
    """An optional dependency is not installed."""


def _music21():
    resume()
    try:
        import music21  # noqa: PLC0415
    except ImportError:
        raise MissingComponent("this needs music21: pip install 'clefcore[import]'") from None
    return music21


def _via_musicxml(stream):
    from ..formats.musicxml_reader import read_musicxml
    fd, tmp = tempfile.mkstemp(suffix=".musicxml")
    os.close(fd)
    try:
        stream.write("musicxml", fp=tmp)
        return read_musicxml(tmp)
    finally:
        os.unlink(tmp)


def read_other(path: str | Path):
    """(Score, ImportReport) from ABC, **kern, MEI and the other formats music21 reads."""
    music21 = _music21()
    fmt = FORMATS.get(Path(path).suffix.lower())
    if fmt is None:
        raise MusicError(f"unknown format {Path(path).suffix!r}; clefcore reads MusicXML, MXL and MIDI itself, "
                         f"and {', '.join(sorted(FORMATS))} through music21")
    open(path, "rb").close()                    # a missing file or a folder is not an error of music21
    try:
        stream = music21.converter.parse(str(path), format=fmt)
    except Exception as exc:  # music21 raises many kinds
        raise MusicError(f"music21 cannot read {Path(path).name}: {exc}") from None
    score, report = _via_musicxml(stream)
    report.notes.insert(0, f"read through music21 {music21.__version__} ({fmt})")
    return score, report


def abc_events(score: Score, pid: str, staff: int, voice: int, first: int, last: int, body: str) -> Score:
    """Replace one voice in bars first..last (indices) with ABC; meter and key come from the score,
    the unit length is an eighth unless the ABC says otherwise (L:)."""
    music21 = _music21()
    meter = score.meter_at(first)
    key = score.key_of(score.part(pid), first)
    header = f"X:1\nM:{meter.numerator}/{meter.denominator}\n"
    if "L:" not in body:
        header += "L:1/8\n"
    header += f"K:{key.name}\n"
    try:
        stream = music21.converter.parse(header + body.strip() + "\n", format="abc")
    except Exception as exc:
        raise MusicError(f"music21 cannot read the ABC: {exc}") from None
    fragment, _ = _via_musicxml(stream)
    if not fragment.parts:
        raise MusicError("the ABC has no notes")
    from ..score.model import same_grid
    score, fragment = same_grid(score, fragment)     # one time grid for both
    start = score.bars[first].start
    end = score.bars[last].end
    src = fragment.parts[0]
    shift = start - fragment.bars[0].start
    if fragment.has_pickup:
        raise MusicError("the ABC starts with a pickup; write it into the pickup bar of the score instead")
    events = list(src.lane(1, 1))
    if any(e.onset + shift >= end for e in events if not e.is_rest):
        raise MusicError(f"the ABC is longer than bars {score.bars[first].number}-{score.bars[last].number}")
    filled = max((e.onset + shift + e.duration for e in events if not e.is_rest), default=start)
    if score.bar_of(filled - 1) < last if filled > start else last > first:
        raise MusicError(f"the ABC ends before bar {score.bars[last].number}; give the bars it fills, "
                         f"e.g. b{score.bars[first].number}-b{score.bars[score.bar_of(max(start, filled - 1))].number}")
    part = score.part(pid)
    keep = [e for e in part.events if not (e.staff == staff and e.voice == voice and start <= e.onset < end)]
    new = []
    for e in events:
        at = e.onset + shift
        if at >= end:
            continue
        score, (eid,) = score.new_ids("e" if e.heads else "r")
        score, hids = score.new_ids("n", len(e.heads))
        new.append(replace(e, id=eid, staff=staff, voice=voice, onset=at,
                           heads=tuple(replace(h, id=x) for h, x in zip(e.heads, hids))))
    part = score.part(pid)
    score = score.with_part(replace(part, events=sorted_events(keep + new)))
    from ..score.change import fill_rests
    return fill_rests(score, pid, staff, voice, first, last)
