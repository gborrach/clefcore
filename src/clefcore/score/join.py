"""Join two independent scores or more end to end: each follows the one before as one continuous piece.

The join appends the second score's bars after the first, shifting its times and continuing its bar
numbers, and matches the parts so a part present in both becomes one continuous part. It reports the
proposed part mapping, the join location and any key, meter or tempo change at the boundary, and
refuses to join when the parts cannot be matched reliably or a tie or repeat would run across the
boundary. Both inputs are left unchanged; a joined project is written only when the join is valid.
Standard library only.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from .model import (Event, Part, Score, follow_tempos, main_at, same_grid, sorted_events, span_order, tidy_keys, tidy_part, tie_target)
from .signs import INSTRUMENT, KEY, METER, TEMPO, describe, in_force, leave_out, repeated


class JoinError(Exception):
    """Two scores cannot be joined end to end."""


@dataclass(frozen=True)
class Conflict:
    kind: str                        # ambiguous-part | staves | open-tie | repeat
    detail: str
    parts: tuple[str, ...] = ()


@dataclass
class JoinResult:
    score: Score | None              # the joined score, or None when the join is not valid
    mapping: tuple[tuple[str, str | None], ...]   # (second part id, first part id or None if new)
    join_bar: int                    # the bar number the second score starts at
    changes: tuple[dict, ...]        # key, meter and tempo changes at the boundary
    conflicts: tuple[Conflict, ...] = ()
    left_out: tuple[str, ...] = ()   # signs of the second score that the first has in force already

    @property
    def valid(self) -> bool:
        return self.score is not None and not self.conflicts


# ---- part matching ----------------------------------------------------------------------------

def _match_parts(a_parts: tuple[Part, ...], b_parts: tuple[Part, ...]) -> tuple[dict, list[Conflict]]:
    """Map each second-score part to a first-score part: by id, else by instrument when that is
    unambiguous. A part that could match more than one first-score part is ambiguous; one that matches
    none is new. Returns the mapping and the conflicts it raises."""
    by_id = {p.id: p for p in a_parts}
    mapping: dict[str, str | None] = {}
    conflicts: list[Conflict] = []
    used: set[str] = set()
    for p in sorted(b_parts, key=lambda x: x.id not in by_id):
        if p.id in by_id:
            first = by_id[p.id]
            mapping[p.id] = p.id
            used.add(p.id)
            if first.staves != p.staves:
                conflicts.append(Conflict("staves", f"part {p.id!r} has {first.staves} staff in the first score "
                                                    f"but {p.staves} in the second", (p.id,)))
            continue
        candidates = [q for q in a_parts if q.instrument == p.instrument and q.id not in used]
        if len(candidates) == 1:
            mapping[p.id] = candidates[0].id
            used.add(candidates[0].id)
        elif candidates:
            mapping[p.id] = None
            names = ", ".join(q.id for q in candidates)
            conflicts.append(Conflict("ambiguous-part", f"part {p.id!r} could match any of {names}", (p.id,)))
        else:
            mapping[p.id] = None                      # a new part, added at the join
    return mapping, conflicts


# ---- shifting the second score ----------------------------------------------------------------

def _shift_part(part: Part, offset: int, index_shift: int, id_shift: int) -> Part:
    """A part's content moved to follow a first passage: times by `offset` ticks, bar indices by
    `index_shift`, and ids by `id_shift` so they do not collide with the first score's."""
    if offset == 0 and index_shift == 0 and id_shift == 0:
        return part
    return replace(
        part,
        events=tuple(replace(e, id=e.id + id_shift, onset=e.onset + offset,
                             heads=tuple(replace(h, id=h.id + id_shift) for h in e.heads)) for e in part.events),
        spans=tuple(replace(x, id=x.id + id_shift, start=x.start + offset, end=x.end + offset) for x in part.spans),
        directions=tuple(replace(d, id=d.id + id_shift, at=d.at + offset) for d in part.directions),
        tuplets=tuple(replace(t, id=t.id + id_shift, start=t.start + offset, end=t.end + offset) for t in part.tuplets),
        clefs=tuple((a + offset, s, c) for a, s, c in part.clefs),
        changes=tuple((a + offset, i) for a, i in part.changes),
        repeats=tuple((k + index_shift, n) for k, n in part.repeats),
        keys=tuple((k + index_shift, key) for k, key in part.keys),
        transpositions=tuple((a + offset, t) for a, t in part.transpositions),
        sounds=tuple((a + offset, x) for a, x in part.sounds),
    )


def _one_kit(first: Part, second: Part) -> Part:
    """The first part, whose kit also says how the sounds that only the second has are written."""
    own = {h.pitch.midi for e in first.events for h in e.heads if h.pitch.drum} | {row[0] for row in first.kit}
    rows = []
    for stroke in {h.pitch for e in second.events for h in e.heads if h.pitch.drum and h.pitch.midi not in own}:
        if second.written_as(stroke) != first.written_as(stroke):
            rows.append((stroke.midi, *second.written_as(stroke)))
    return replace(first, kit=tuple(sorted((*first.kit, *rows)))) if rows else first


def _one_way(first: Part, second: Part) -> Part:
    """The first part, which also writes keys as the second does where it makes no choice of its own."""
    more = [x for x in second.written_keys if all((x - y) % 12 for y in first.written_keys)]
    return replace(first, written_keys=tuple(sorted((*first.written_keys, *more)))) if more else first


def _merge_parts(a: Score, b: Score, offset: int, index_shift: int, id_shift: int,
                 mapping: dict[str, str | None]) -> tuple[Part, ...]:
    parts = []
    for first in a.parts:
        events, spans, directions, tuplets = list(first.events), list(first.spans), list(first.directions), list(first.tuplets)
        clefs, changes, repeats = list(first.clefs), list(first.changes), list(first.repeats)
        transpositions, sounds = list(first.transpositions), list(first.sounds)
        keys = [*first.keys, (index_shift, None)]     # its own key ends with the first score
        for second in b.parts:
            if mapping.get(second.id) != first.id:
                continue
            moved = _shift_part(second, offset, index_shift, id_shift)
            events += list(moved.events)
            spans += list(moved.spans)
            directions += list(moved.directions)
            tuplets += list(moved.tuplets)
            clefs += list(moved.clefs)
            if first.instrument_at(offset - 1) != second.instrument and not any(at == offset for at, _ in moved.changes):
                changes.append((offset, second.instrument))
            changes += list(moved.changes)
            repeats += list(moved.repeats)
            keys += moved.keys
            transpositions += [(offset, second.transposition_at(0)), *moved.transpositions]
            sounds += [(offset, second.sound_at(0)), *moved.sounds]
            first = _one_way(_one_kit(first, second), second)
        parts.append(tidy_part(replace(first, transpositions=tuple(transpositions), sounds=tuple(sounds), events=sorted_events(events), spans=tuple(sorted(spans, key=span_order)),
                              directions=tuple(sorted(directions, key=lambda d: (d.at, d.staff, d.id))),
                              tuplets=tuple(sorted(tuplets, key=lambda t: (t.start, t.staff, t.voice))),
                              clefs=tuple(sorted(clefs)), changes=tuple(sorted(changes)),
                              repeats=tuple(sorted(repeats)), keys=tidy_keys(keys))))
    for second in b.parts:                            # parts new in the second score, added at the join
        if mapping.get(second.id) is None:
            parts.append(_shift_part(second, offset, index_shift, id_shift))
    return tuple(parts)


# ---- what would run across the boundary ------------------------------------------------------

def _boundary_conflicts(a: Score, b: Score) -> list[Conflict]:
    conflicts: list[Conflict] = []
    if a.bars:
        last = a.bars[-1]
        for part in a.parts:
            index = main_at(part)
            for e in part.events:
                if last.start <= e.onset < last.end:
                    for h in e.heads:
                        if h.tie and tie_target(index, e, h) is None:
                            conflicts.append(Conflict("open-tie", f"a tie in {part.id!r} runs past the end of the "
                                                                  "first score; notes are not connected across the join",
                                                      (part.id,)))
    if b.bars:
        first = b.bars[0]
        for part in b.parts:
            for e in part.events:
                if first.start <= e.onset < first.end:
                    for h in e.heads:
                        if h.tie_stop:
                            conflicts.append(Conflict("open-tie", f"part {part.id!r} opens the second score with a "
                                                                  "tie from before; notes are not connected across the join",
                                                      (part.id,)))
    if a.bars and a.bars[-1].repeat_start:
        conflicts.append(Conflict("repeat", "the first score ends with a repeat start", ()))
    if b.bars and b.bars[0].repeat_end:
        conflicts.append(Conflict("repeat", "the second score opens with a repeat end", ()))
    return conflicts


def _boundary_changes(a: Score, b: Score, join_bar: int, left_out) -> tuple[dict, ...]:
    changes: list[dict] = []
    meter_a, meter_b = a.meter_at(len(a.bars) - 1), b.meter_at(0)
    if not in_force(meter_b, meter_a):
        changes.append({"kind": "meter", "bar": join_bar, "from": meter_a.text, "to": meter_b.text})
    key_a, key_b = a.key_at(len(a.bars) - 1), b.key_at(0)
    if not in_force(key_b, key_a):
        changes.append({"kind": "key", "bar": join_bar, "from": key_a.name, "to": key_b.name})
    for t in b.tempos:
        if t.at == 0 and not any(s.kind == TEMPO for s in left_out):
            changes.append({"kind": "tempo", "bar": join_bar, "bpm": float(t.bpm), "text": t.text})
            break
    return tuple(changes)


# ---- the join ---------------------------------------------------------------------------------

def join(a: Score, b: Score, keep_signs: bool = False) -> JoinResult:
    """Join two scores end to end: the second follows the first. The result carries the joined score
    when the join is valid, or None with the conflicts that block it. A meter, key, tempo or clef that opens
    the second score and is in force already is left out, unless `keep_signs`."""
    return join_all((a, b), keep_signs)[-1]


def join_all(scores, keep_signs: bool = False) -> list[JoinResult]:
    """Join two scores or more, each following the one before it. One result for each score after the first: its
    own mapping, join bar, changes and signs left out. Only the last carries the joined score. A conflict ends the
    list, because what comes after it has nowhere to go. The score is completed and checked once, at the end."""
    first, *others = scores
    results, whole = [], first
    for b in others:
        result = _append(whole, b, keep_signs)
        results.append(result)
        if result.conflicts:
            return results
        whole, result.score = result.score, None
    if results:
        results[-1].score, results[-1].conflicts = complete(whole)
    return results


def _append(a: Score, b: Score, keep_signs: bool) -> JoinResult:
    """The second score after the first, not yet completed nor checked."""
    if not a.bars or not b.bars:
        raise JoinError("both scores need at least one bar")
    a, b = same_grid(a, b)
    offset, index_shift = a.end, len(a.bars)
    mapping, conflicts = _match_parts(a.parts, b.parts)
    conflicts += _boundary_conflicts(a, b)
    join_bar = a.bars[-1].number + 1
    if conflicts:
        return JoinResult(None, tuple(mapping.items()), join_bar, (), tuple(conflicts))
    bar_shift = a.bars[-1].number - b.bars[0].number + 1
    bars = a.bars + tuple(replace(bar, number=bar.number + bar_shift, start=bar.start + offset) for bar in b.bars)
    groups = tuple(replace(g, first=mapping[g.first] or g.first, last=mapping[g.last] or g.last)
                   for g in b.groups)
    score = a.derive(
        groups=a.groups + tuple(g for g in groups if g not in a.groups),
        parts=_merge_parts(a, b, offset, index_shift, a.next_id, mapping),
        bars=bars,
        meters=a.meters + tuple((k + index_shift, m) for k, m in b.meters),
        keys=a.keys + tuple((k + index_shift, k2) for k, k2 in b.keys),
        tempos=a.tempos + tuple(replace(t, at=t.at + offset) for t in b.tempos),
        rehearsal=a.rehearsal + tuple((k + index_shift, r) for k, r in b.rehearsal),
        movements=a.movements + tuple(replace(m, first=m.first + index_shift) for m in b.movements),
        voltas=a.voltas + tuple(replace(v, first=v.first + index_shift, last=v.last + index_shift) for v in b.voltas),
        jumps=a.jumps + tuple(replace(j, bar=j.bar + index_shift) for j in b.jumps),
        next_id=a.next_id + b.next_id,
    )
    left_out = () if keep_signs else tuple(s for s in repeated(score) if s.at == (
        index_shift if s.kind in (METER, KEY) else offset) and s.kind != INSTRUMENT)
    said = tuple(describe(score, s) for s in left_out)
    return JoinResult(leave_out(score, left_out), tuple(mapping.items()), join_bar, _boundary_changes(a, b, join_bar, left_out), (), said)


def complete(score: Score) -> tuple[Score | None, tuple[Conflict, ...]]:
    """Cover missing primary voices in the combined grid and check before preview or save."""
    from .validate import validate, errors
    parts = []
    counter = score.next_id
    for part in score.parts:
        present = {(e.staff, e.onset) for e in part.events if e.voice == 1 and not e.grace}
        extra = []
        for staff in range(1, part.staves + 1):
            for bar in score.bars:
                if (staff, bar.start) not in present:
                    extra.append(Event(counter, staff, 1, bar.start, bar.length, whole_bar=True, hidden=True))
                    counter += 1
        parts.append(replace(part, events=sorted_events([*part.events, *extra])) if extra else part)
    result = score.derive(parts=tuple(parts), next_id=counter, tempos=follow_tempos(score.tempos))
    problems = tuple(Conflict("validation", str(e)) for e in errors(validate(result)))
    return (None if problems else result), problems


__all__ = ["JoinError", "Conflict", "JoinResult", "join", "join_all"]
