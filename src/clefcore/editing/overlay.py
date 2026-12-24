"""Overlay two independent scores as separate parts on one shared timeline: an ensemble score.

The overlay keeps each source part distinct -- its instrument, staves, voices and markings survive
even when the two projects use identical internal ids -- and places them together so their first
downbeats line up. It reports the alignment, the resulting instrumentation and duration, explains
how pickups and unequal lengths affect the alignment, and flags conflicting tempo, meter or repeat
instructions at their musical addresses. Both originals are preserved and no partial output is
written when the overlay is not valid. Standard library only.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from ..score.model import Bar, Part, Score, same_grid
from ..score.join import Conflict, complete, _shift_part


class OverlayError(Exception):
    """Two scores cannot be overlaid into one ensemble."""


@dataclass
class OverlayResult:
    score: Score | None              # the ensemble score, or None when the overlay is not valid
    notes: tuple[str, ...]           # how pickups and unequal lengths affect the alignment
    instrumentation: tuple[dict, ...]  # one entry per resulting part: part (its id), instrument, staves, source
    bars: int                        # bars in the ensemble
    conflicts: tuple[Conflict, ...] = ()

    @property
    def valid(self) -> bool:
        return self.score is not None and not self.conflicts


# ---- part identity ----------------------------------------------------------------------------

def _unique_id(pid: str, taken: set[str]) -> str:
    """A part id distinct from every id already taken: the id itself, else id2, id3, ..."""
    if pid not in taken:
        return pid
    n = 2
    while f"{pid}{n}" in taken:
        n += 1
    return f"{pid}{n}"


def _first_downbeat(score: Score) -> int:
    """The tick of the score's first real downbeat: the start of its first full bar. A pickup bar
    leads into it, so it is skipped; a score with no pickup starts at its first bar."""
    if score.has_pickup and len(score.bars) > 1:
        return score.bars[1].start
    return score.bars[0].start if score.bars else 0


# ---- the shared bar grid ----------------------------------------------------------------------

def _grid_bar(number: int, start: int, src: Bar) -> Bar:
    return Bar(number, start, src.length, barline=src.barline, repeat_start=src.repeat_start,
               repeat_end=src.repeat_end, counted=src.counted, system_break=src.system_break,
               page_break=src.page_break)


def _build_bars(a: Score, b: Score, shift_a: int, shift_b: int) -> tuple[tuple[Bar, ...], int]:
    """The ensemble bar grid: the bars that start before the first score's first bar (a pickup in
    the second), then the first score's bars, then the second score's bars past the first's end.
    Returns the bars and how many were prepended before the first score's first bar."""
    bars: list[Bar] = []
    a_start = a.bars[0].start + shift_a if a.bars else 0
    a_end = a.bars[-1].end + shift_a if a.bars else 0
    prepended = 0
    for bar in b.bars:                       # the second score's bars before the first's first bar
        if bar.start + shift_b < a_start:
            bars.append(_grid_bar(len(bars) + 1, bar.start + shift_b, bar))
            prepended += 1
    for bar in a.bars:                       # the first score's bars
        bars.append(_grid_bar(len(bars) + 1, bar.start + shift_a, bar))
    for bar in b.bars:                       # the second score's bars past the first's end
        if bar.start + shift_b >= a_end:
            bars.append(_grid_bar(len(bars) + 1, bar.start + shift_b, bar))
    return tuple(bars), prepended


def _bar_index_at(bars: tuple[Bar, ...], tick: int) -> int:
    """The index of the bar that holds a tick, clamped to the last bar."""
    for i, bar in enumerate(bars):
        if bar.start <= tick < bar.end:
            return i
    return len(bars) - 1


def _map_index_data(data: tuple[tuple[int, object], ...], bars: tuple[Bar, ...],
                    score: Score, shift: int) -> tuple[tuple[int, object], ...]:
    """Bar-indexed data (meters, keys, rehearsals) of one score placed on the ensemble grid: each
    of the score's bar indices is mapped to the ensemble bar that holds its time."""
    out = []
    for index, value in data:
        if index < len(score.bars):
            out.append((_bar_index_at(bars, score.bars[index].start + shift), value))
    return tuple(out)


def _dedupe_index(data: tuple[tuple[int, object], ...]) -> tuple[tuple[int, object], ...]:
    """Bar-indexed change points with one entry per bar index, in bar order. Where the two scores
    place a change at the same bar the first one wins; a differing change there is a conflict,
    caught before this runs."""
    seen: dict[int, object] = {}
    for index, value in data:
        seen.setdefault(index, value)
    return tuple(sorted(seen.items()))


# ---- conflicting instructions at a musical address --------------------------------------------

def _conflicts(a: Score, b: Score, bars: tuple[Bar, ...], da: int, db: int) -> list[Conflict]:
    conflicts: list[Conflict] = []
    shared = min(len(a.bars) - da, len(b.bars) - db)
    for i in range(shared):
        bar = bars[i + max(da, db)]
        if a.meter_at(i + da) != b.meter_at(i + db):
            conflicts.append(Conflict("meter", f"bar {bar.number} is {a.meter_at(i + da).text} in "
                                               f"the first score but {b.meter_at(i + db).text} in the second", ()))
        if a.bars[i + da].repeat_start != b.bars[i + db].repeat_start or a.bars[i + da].repeat_end != b.bars[i + db].repeat_end:
            conflicts.append(Conflict("repeat", f"bar {bar.number} carries different repeat "
                                                "signs in the two scores", ()))
    return conflicts


# ---- the overlay ------------------------------------------------------------------------------

def overlay(a: Score, b: Score, align: str = "downbeat") -> OverlayResult:
    """Overlay two scores as separate parts on one shared timeline. The first score's parts keep
    their ids; the second's are renamed where they would collide. With `align="downbeat"` (the
    default) the two first downbeats are lined up; `align="bar"` puts both first bars at the same
    start instead."""
    if not a.bars or not b.bars:
        raise OverlayError("both scores need at least one bar")
    if align not in ("downbeat", "bar"):
        raise OverlayError(f"unknown alignment {align!r}; use downbeat or bar")
    a, b = same_grid(a, b)          # one resolution, so the two scores' times compare

    notes: list[str] = []
    if align == "downbeat":
        # line the first downbeats up: shift each score so its first counted bar lands at the later
        # of the two, which keeps any pickup on or after tick 0
        target = max(_first_downbeat(a), _first_downbeat(b))
        shift_a, shift_b = target - _first_downbeat(a), target - _first_downbeat(b)
    else:
        shift_a = shift_b = 0

    a_pickup, b_pickup = a.has_pickup, b.has_pickup
    if a_pickup or b_pickup:
        which = ("both scores open with a pickup bar; " if a_pickup and b_pickup else
                 "the first score opens with a pickup bar; " if a_pickup else
                 "the second score opens with a pickup bar; ")
        notes.append("pickup: " + which + ("the first downbeats are lined up." if align == "downbeat"
                     else "the first downbeats are not lined up under bar alignment."))
    a_full = len(a.bars) - (1 if a_pickup else 0)
    b_full = len(b.bars) - (1 if b_pickup else 0)
    if a_full != b_full:
        notes.append(f"length: the scores differ by {abs(a_full - b_full)} full bar(s); the shorter "
                     f"part rests where the longer one continues.")

    bars, prepended = _build_bars(a, b, shift_a, shift_b)
    before_b = int(shift_b > 0)
    conflicts = _conflicts(a, b, bars, before_b, prepended)
    if a_pickup and b_pickup and _first_downbeat(a) != _first_downbeat(b):
        conflicts.append(Conflict("pickup", "the pickup lengths differ"))
    for i in range(min(len(a.bars) - before_b, len(b.bars) - prepended)):
        ai, bi = i + before_b, i + prepended
        if a.key_at(ai) != b.key_at(bi):
            conflicts.append(Conflict("key", f"bar {i + 1} has different concert keys"))
        if a.bars[ai].length != b.bars[bi].length and a.meter_at(ai) == b.meter_at(bi):
            conflicts.append(Conflict("length", f"bar {i + 1} has different lengths"))
    tempos = {}
    for source, shift in ((a, shift_a), (b, shift_b)):
        for t in source.tempos:
            at = t.at + shift
            mark = replace(t, at=at)
            if at in tempos and tempos[at] != mark:
                bar = bars[_bar_index_at(bars, at)]
                conflicts.append(Conflict("tempo", f"bar {bar.number} has conflicting tempo marks"))
            tempos[at] = mark

    # parts: the first score's keep their ids, the second's are renamed to stay distinct
    taken = {p.id for p in a.parts}
    instrumentation: list[dict] = []
    parts: list[Part] = []
    renamed = {}
    id_shift = a.next_id
    for part in a.parts:
        parts.append(_shift_part(part, shift_a, prepended, 0))
        instrumentation.append({"part": part.id, "instrument": part.instrument, "staves": part.staves,
                                "source": "first"})
    for part in b.parts:
        new_id = _unique_id(part.id, taken)
        taken.add(new_id)
        renamed[part.id] = new_id
        parts.append(_shift_part(replace(part, id=new_id), shift_b, before_b, id_shift))
        instrumentation.append({"part": new_id, "instrument": part.instrument, "staves": part.staves,
                                "source": "second"})

    # a key that opens a score is also the key of the bars added before it, as for the score's own
    parts = [replace(p, keys=((0, p.keys[0][1]), *p.keys[1:]))
             if p.keys and p.keys[0][0] == (before_b if p.id in renamed.values() else prepended) else p for p in parts]

    def combine(field, attr):
        merged = {}
        for source, delta in ((a, prepended), (b, before_b)):
            for item in getattr(source, field):
                at = getattr(item, attr) + delta
                changes = {attr: at}
                if field == "voltas":
                    changes["last"] = item.last + delta
                value = replace(item, **changes)
                key = (at, getattr(item, "kind", ""))
                if key in merged and merged[key] != value:
                    conflicts.append(Conflict(field, f"conflicting {field} at bar {at + 1}"))
                merged[key] = value
        return tuple(merged[k] for k in sorted(merged))

    labels = dict((k + prepended, label) for k, label in a.rehearsal)
    for k, label in b.rehearsal:
        if labels.get(k + before_b, label) != label:
            conflicts.append(Conflict("rehearsal", f"conflicting labels at bar {k + before_b + 1}"))
    movements = combine("movements", "first")
    voltas = combine("voltas", "first")
    jumps = combine("jumps", "bar")
    if conflicts:
        return OverlayResult(None, tuple(notes), tuple(instrumentation), len(bars), tuple(conflicts))

    # bar-indexed data onto the ensemble grid, one change per bar index
    meters = _dedupe_index(_map_index_data(a.meters, bars, a, shift_a) + _map_index_data(b.meters, bars, b, shift_b))
    keys = _dedupe_index(_map_index_data(a.keys, bars, a, shift_a) + _map_index_data(b.keys, bars, b, shift_b))
    rehearsal = _dedupe_index(_map_index_data(a.rehearsal, bars, a, shift_a)
                              + _map_index_data(b.rehearsal, bars, b, shift_b))
    score = a.derive(
        parts=tuple(parts),
        bars=bars,
        meters=meters,
        keys=keys,
        tempos=tuple(tempos[t] for t in sorted(tempos)),
        rehearsal=rehearsal, movements=movements, voltas=voltas, jumps=jumps,
        groups=a.groups + tuple(replace(g, first=renamed[g.first], last=renamed[g.last]) for g in b.groups),
        next_id=a.next_id + b.next_id,
    )
    score, problems = complete(score)
    return OverlayResult(score, tuple(notes), tuple(instrumentation), len(bars), problems)


__all__ = ["OverlayError", "OverlayResult", "overlay"]
