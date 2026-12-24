"""Shared primitives of the edit commands.

Commands are written from these small functions instead of repeating loops over events: select
what a range names, map pitches and copy events with new ids. Those that rebuild a part or keep ties
consistent are in score/change.py and can be imported from here. Each primitive rebuilds a part at
most once per call.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Callable, Iterable

from ..score.change import (broken_ties, change_events, fix_ties, prune_tuplets, set_events, splice_lane,  # noqa: F401
                            untie, untie_into)
from ..score.model import Event, Key, Part, Score
from ..score.pitch import MusicError, Pitch
from .cleftext import parse_range

Q = Fraction


# ---- selection ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Selection:
    """What a range names: lanes (part, staff, voice) and bars first..last (indices)."""
    lanes: tuple[tuple[str, int, int], ...]
    first: int
    last: int
    start: Q
    end: Q
    part: str | None = None
    staff: int | None = None
    voice: int | None = None

    def holds(self, e: Event, pid: str) -> bool:
        return (pid, e.staff, e.voice) in self.lanes and self.start <= e.onset < self.end


def lanes(score: Score, pid: str | None, staff: int | None, voice: int | None) -> list[tuple[Part, int, int]]:
    """(part, staff, voice) lanes a prefix selects; no voice means every voice in use, and voice 1."""
    parts = [score.part(pid)] if pid else list(score.parts)
    out = []
    for p in parts:
        staves = [staff] if staff else list(range(1, p.staves + 1))
        for s in staves:
            if s > p.staves:
                raise MusicError(f"part {p.id} has {p.staves} staff" + ("s" if p.staves > 1 else ""))
            voices = [voice] if voice else sorted({e.voice for e in p.events if e.staff == s} | {1})
            out += [(p, s, v) for v in voices]
    return out


def bar_range(score: Score, text: str) -> tuple[str | None, int | None, int | None, int, int]:
    """(part, staff, voice, first bar index, last bar index) of a range such as violin/b1-b4."""
    pid, staff, voice, a, b = parse_range(text)
    return pid, staff, voice, score.bar_index(a), score.bar_index(b)


def select(score: Score, text: str | None) -> Selection:
    """A range as a Selection; None selects the whole score."""
    if text is not None:
        pid, staff, voice, i, j = bar_range(score, text)
    else:
        pid, staff, voice, i, j = None, None, None, 0, len(score.bars) - 1
    found = tuple((p.id, s, v) for p, s, v in lanes(score, pid, staff, voice))
    return Selection(found, i, j, score.bars[i].start, score.bars[j].end, pid, staff, voice)


# ---- copies -------------------------------------------------------------------------------------

def alone(part: Part, staff: int, voices, start: int, end: int) -> bool:
    """Whether no other voice of a staff has notes between two places. Dynamics, words and hairpins belong to the staff: they go
    with a voice only where it is the only one."""
    return not any(e.heads and e.staff == staff and e.voice not in voices and start <= e.onset < end for e in part.events)


def fresh(score: Score, e: Event, **changes) -> tuple[Score, Event]:
    """A copy of an event with new ids for it and its heads (in that order), and the given field
    changes; `heads` in changes are re-identified too."""
    score, (eid,) = score.new_ids()
    heads = changes.pop("heads", e.heads)
    score, hids = score.new_ids("n", len(heads))
    return score, replace(e, id=eid, heads=tuple(replace(h, id=x) for h, x in zip(heads, hids)), **changes)


# ---- pitch maps --------------------------------------------------------------------------------

def map_chords(score: Score, sel: Selection, fn: Callable[[tuple[Pitch, ...], Key], tuple[Pitch, ...] | None],
               what: str = "the change") -> tuple[Score, int]:
    """Apply fn(pitches, key) to every chord (or single note) in the selection; None leaves it.
    Heads keep their ids and ties; ties cut by the edge of the selection are dropped. Returns the
    score and how many chords fn answered."""
    answered = 0
    for pid in dict.fromkeys(p for p, _, _ in sel.lanes):
        part = score.part(pid)
        changes = {}
        for e in part.events:
            if not e.heads or not sel.holds(e, pid):
                continue
            new = fn(tuple(h.pitch for h in e.heads), score.key_of(part, score.bar_of(e.onset)))
            if new is None:
                continue
            answered += 1
            heads = [replace(h, pitch=q) for h, q in zip(e.heads, new)]
            if len({h.pitch.midi for h in heads}) != len(heads):
                raise MusicError(f"{what} would put one pitch twice in a chord in bar "
                                 f"{score.bars[score.bar_of(e.onset)].number}")
            heads.sort(key=lambda h: h.pitch.midi)
            if tuple(heads) != e.heads:
                changes[e.id] = replace(e, heads=tuple(heads))
        if changes:
            score = change_events(score, pid, changes)
    return fix_ties(score), answered


def map_pitches(score: Score, sel: Selection, fn: Callable[[Pitch, Key], Pitch | None],
                what: str = "the change") -> tuple[Score, int]:
    """Apply fn(pitch, key) to every head in the selection (None keeps a pitch). Returns the
    score and how many heads fn answered."""
    count = [0]

    def chord(pitches, key):
        out = []
        for p in pitches:
            q = fn(p, key)
            count[0] += q is not None
            out.append(p if q is None else q)
        return tuple(out)
    score, _ = map_chords(score, sel, chord, what)
    return score, count[0]
