"""Changes to a score that every layer needs: rebuild a part, fill gaps with rests and keep ties and
tuplets consistent. They know the model only, so files, edits and repairs can all use them."""
from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from dataclasses import replace
from fractions import Fraction
from typing import Iterable

from .model import Event, Part, Resolution, Score, main_at, sorted_events, tie_target
from .notation import chain, explicit, nesting, notate, odd_part, plain, split, unit
from .pitch import Pitch
from .text import bar_shift

Q = Fraction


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
                    plain(unit(t, parents, tpq)) is not None and \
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


# ---- rests -------------------------------------------------------------------------------------

def fill_rests(score: Score, pid: str, staff: int, voice: int, first: int, last: int, hidden: bool = False) -> Score:
    """Fill the gaps of a voice with rests in bars first..last (indices). An empty bar of voice 1
    gets a whole-bar rest; other voices are filled only in bars where they have events."""
    part = score.part(pid)
    events = list(part.events)
    new = []
    for index in range(first, last + 1):
        bar = score.bars[index]
        lane = [e for e in part.window(staff, voice, bar.start, bar.end) if not e.grace]
        if not lane:
            if voice == 1:
                new.append(("r", bar.start, bar.length, True))
            continue
        t = bar.start
        for e in lane + [None]:
            stop = e.onset if e else bar.end
            if stop > t:
                for d in rest_pieces(score, index, t, stop, lane):
                    new.append(("r", t, d, False))
                    t += d
            if e:
                t = max(t, e.end)
    if not new:
        return score
    score, ids = score.new_ids("r", len(new))
    events += [Event(i, staff, voice, at, d, whole_bar=whole, hidden=hidden) for i, (_, at, d, whole) in zip(ids, new)]
    return set_events(score, score.part(pid), events)


def rest_pieces(score: Score, index: int, start: int, stop: int, lane=()) -> list[int]:
    """Rests aligned to the meter: each rest is the longest value that fits and starts on a
    multiple of itself (dotted beat rests in compound meters). Times in the score's units (ticks;
    quarters for the importer's view of a score not yet built)."""
    meter = score.meter_at(index)
    shift = bar_shift(score, index) - score.bars[index].start
    # In a cross-staff tuplet the missing member can be a single rest.
    # Do not consume a binary prefix and round away the residual fraction.
    gap = stop - start
    if (gap > 0 and in_tuplet(score, gap) and (start + shift) % gap == 0 and _writable(score.quarters(gap))
            and any(e.duration == gap and (e.onset == stop or e.end == start) for e in lane)):
        return [gap]
    values = [Q(4, 2 ** k) for k in range(8)]
    if meter.denominator >= 8 and meter.numerator % 3 == 0 and meter.numerator > 3:
        values.append(meter.beat * 3)
    candidates = sorted((x for x in (units_of(score, c) for c in values if c <= meter.length) if x is not None),
                        reverse=True)        # a value finer than the grid cannot fill a gap of whole ticks
    out, t = [], start
    if in_tuplet(score, start + shift):
        # the gap starts inside a tuplet: complete the group to a plain total first
        bounds = [e.onset for e in lane] + [e.end for e in lane]
        group = max((b for b in bounds if b <= start and not in_tuplet(score, b + shift)), default=score.bars[index].start)
        so_far = start - group
        for k in range(-5, 4):
            total = units_of(score, Q(2) ** k)
            if total is None:
                continue
            rest = total - so_far
            if total >= so_far and 0 < rest <= stop - start and _writable(score.quarters(rest)):
                out.append(rest)
                t = start + rest
                break
    while t < stop:
        printed = t + shift
        piece = next((c for c in candidates if c <= stop - t and printed % c == 0), None)
        if piece is None:
            out += [score.ticks(v) for v in split(score.quarters(stop - t))]
            break
        out.append(piece)
        t += piece
    return out


def units_of(score, quarters):
    """A length in quarters in the score's units, or None if the grid is too coarse for it."""
    try:
        return score.ticks(quarters)
    except Resolution:
        return None


def in_tuplet(score, x) -> bool:
    """A time that falls inside a tuplet: its quarters have an odd factor below."""
    return odd_part(score.quarters(x).denominator) != 1


def _writable(d: Q) -> bool:
    return notate(d) is not None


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
