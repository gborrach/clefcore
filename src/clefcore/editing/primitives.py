"""Shared primitives of the edit commands.

Commands are written from these small functions instead of repeating loops over events: select
what a range names, rebuild a part once for a set of changes, map pitches, copy events with new
ids, and keep ties consistent. Each primitive rebuilds a part at most once per call.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Callable, Iterable

from ..score.model import Event, Key, Part, Score, sorted_events
from ..score.notation import chain, explicit, nesting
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
    if text:
        pid, staff, voice, i, j = bar_range(score, text)
    else:
        pid, staff, voice, i, j = None, None, None, 0, len(score.bars) - 1
    found = tuple((p.id, s, v) for p, s, v in lanes(score, pid, staff, voice))
    return Selection(found, i, j, score.bars[i].start, score.bars[j].end, pid, staff, voice)


# ---- rebuilding parts --------------------------------------------------------------------------

def set_events(score: Score, part: Part, events: Iterable[Event]) -> Score:
    """A part with these events, sorted, and the explicit tuplets that still fit them."""
    return score.with_part(prune_tuplets(replace(part, events=sorted_events(events)), score.tpq))


def prune_tuplets(part: Part, tpq: int) -> Part:
    """Drop explicit tuplets whose notes were rewritten: a tuplet stays while it still starts on an
    event, ends where one ends, and every event inside fits its ratio, times that of its outer
    tuplet when nested. Dropping an outer tuplet can leave its inner ones unfit: repeat."""
    if not part.tuplets:
        return part
    keep = list(part.tuplets)
    while True:
        lanes = defaultdict(list)
        for t in keep:
            lanes[(t.staff, t.voice)].append(t)
        parents = {}
        for key, ts in lanes.items():
            parent, problem = nesting(ts)
            parents.update(parent if not problem else {t.id: None for t in ts})
        kept = []
        for t in keep:
            members = [e for e in part.lane(t.staff, t.voice) if not e.grace
                       and t.start <= e.onset < t.end]
            inner = [x for x in keep if parents.get(x.id) is t]

            def fits(e):
                deepest = next((x for x in inner if x.start <= e.onset < x.end), t)
                return not e.whole_bar and explicit(Fraction(e.duration, tpq), *chain(deepest, parents)) is not None
            if len(members) >= 2 and members[0].onset == t.start and max(e.end for e in members) == t.end and \
                    all(fits(e) for e in members):
                kept.append(t)
        if len(kept) == len(keep):
            break
        keep = kept
    return replace(part, tuplets=tuple(keep)) if len(keep) != len(part.tuplets) else part


def splice_lane(score: Score, part: Part, staff: int, voice: int, start: Q, end: Q,
                new: Iterable[Event]) -> Score:
    """Replace the events of one lane with start <= onset < end by new ones, without sorting the
    part again: the lane's events in that span are one run of the sorted events."""
    new = sorted_events(new)
    if any(not (start <= e.onset < end) or (e.staff, e.voice) != (staff, voice) for e in new):
        keep = [e for e in part.events if not (e.staff == staff and e.voice == voice and start <= e.onset < end)]
        return set_events(score, part, keep + list(new))
    events = part.events
    key = lambda e: (e.staff, e.voice, e.onset)  # noqa: E731
    i = bisect_left(events, (staff, voice, start), key=key)
    j = bisect_left(events, (staff, voice, end), key=key, lo=i)
    return score.with_part(prune_tuplets(replace(part, events=events[:i] + new + events[j:]), score.tpq))


def change_events(score: Score, pid: str, changes: dict[str, Event | None], added: Iterable[Event] = ()) -> Score:
    """Replace events by id (None removes them) and add new ones, rebuilding the part once."""
    part = score.part(pid)
    events = []
    for e in part.events:
        if e.id in changes:
            if changes[e.id] is not None:
                events.append(changes[e.id])
        else:
            events.append(e)
    return set_events(score, part, events + list(added))


def fresh(score: Score, e: Event, **changes) -> tuple[Score, Event]:
    """A copy of an event with new ids for it and its heads (in that order), and the given field
    changes; `heads` in changes are re-identified too."""
    score, (eid,) = score.new_ids()
    heads = changes.pop("heads", e.heads)
    score, hids = score.new_ids("n", len(heads))
    return score, replace(e, id=eid, heads=tuple(replace(h, id=x) for h, x in zip(heads, hids)), **changes)


# ---- ties --------------------------------------------------------------------------------------

def untie(score: Score, pid: str, ties: Iterable[tuple[str, Pitch]]) -> Score:
    """Clear the ties of (event id, pitch) pairs, rebuilding the part once."""
    wanted: dict[str, set] = {}
    for eid, pitch in ties:
        wanted.setdefault(eid, set()).add(pitch)
    if not wanted:
        return score
    part = score.part(pid)
    changes = {e.id: replace(e, heads=tuple(replace(h, tie=False, tie_staff=0, tie_voice=0) if h.pitch in wanted[e.id] else h
                                            for h in e.heads))
               for e in part.events if e.id in wanted}
    return change_events(score, pid, changes)


def untie_into(score: Score, pid: str, e: Event, pitch: Pitch) -> Score:
    """Clear a tie on the chord before `e` that points at a pitch `e` no longer has."""
    part = score.part(pid)
    prev = ((x.id, h.pitch) for x in part.events if x.end == e.onset and x.grace != "after"
            for h in x.heads if h.tie and h.pitch.midi == pitch.midi and h.tie_lane(x) == (e.staff, e.voice))
    return untie(score, pid, prev)


def broken_ties(part: Part, end: int | None = None) -> list[tuple[str, Pitch]]:
    """(event id, pitch) of ties that do not reach the same pitch in the next chord of their voice
    (or of the staff and voice they name)."""
    from ..score.model import main_at, tie_target
    index = main_at(part)
    return [(a.id, h.pitch) for a in part.events if not a.grace for h in a.heads
            if h.tie and tie_target(index, a, h) is None and not (h.tie_open and a.end == end)]


def fix_ties(score: Score) -> Score:
    """Drop every tie that no longer reaches the same pitch (after a range edit cut through it)."""
    for p in score.parts:
        broken = broken_ties(p, score.end)
        if broken:
            score = untie(score, p.id, broken)
    return score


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
            new = fn(tuple(h.pitch for h in e.heads), score.key_at(score.bar_of(e.onset)))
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
