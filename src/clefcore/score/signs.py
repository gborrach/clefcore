"""Signs that hold until the next one: meters, keys, tempos, clefs and instrument changes.

A sign is repeated when it says what is in force already. It changes nothing, but it is printed. A join, a merge
and an edit can leave such signs behind, so they take out the ones they made (`leave_out`, `Tidy`). Those that were there
before stay, because an edition may print them on purpose, and `repair repeated-sign` takes them out on request.
A meter or a key with `forced` is printed on purpose, and never counts as repeated. One that is not printed counts when
it is in force already, printed or not.

A sign where a movement begins is never a repeated one. Nor is a tempo mark after words or a line that change the
pace, or in a score with repeats or jumps and several tempos, where the music can come to it from another place.
Standard library only.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .model import Score, rescale, tidy_part
from .text import format_whole

METER, KEY, TEMPO, CLEF, INSTRUMENT = KINDS = ("meter", "key", "tempo", "clef", "instrument")
_PACE = re.compile(r"\b(rit|rall|accel|allarg|slarg|string|stretto|calando|smorz|morendo|affrett|riten|ced|piu|più|meno)", re.I)


@dataclass(frozen=True, slots=True)
class Sign:
    kind: str                        # one of KINDS
    at: int                          # the bar index of a meter or a key; ticks for the others
    value: object
    part: str = ""                   # of a clef and an instrument change
    staff: int = 0                   # of a clef


def repeated(score: Score) -> tuple[Sign, ...]:
    """The signs that say what is in force already, in score order for each kind."""
    begins = {m.first for m in score.movements}
    starts = {score.bars[k].start for k in begins}
    out = []
    for kind, rows in ((METER, score.meters), (KEY, score.keys)):
        out += [Sign(kind, k, value) for (_, before), (k, value) in zip(rows, rows[1:])
                if in_force(value, before) and not value.forced and k not in begins]
    out += [Sign(TEMPO, t.at, t) for t in _tempos(score) if t.at not in starts]
    for p in score.parts:
        now: dict[int, str] = {}
        for at, staff, clef in p.clefs:
            if now.get(staff) == clef and at not in starts:
                out.append(Sign(CLEF, at, clef, p.id, staff))
            now[staff] = clef
        for k, (at, name) in enumerate(p.changes):
            # a change also ends a transposition and a sound of the part's own
            if at and at not in starts and name == (p.changes[k - 1][1] if k else p.instrument) \
                    and p.transposition_at(at) == p.transposition_at(at - 1) and p.sound_at(at) == p.sound_at(at - 1):
                out.append(Sign(INSTRUMENT, at, name, p.id))
    return tuple(out)


def in_force(sign, before) -> bool:
    """Whether a meter or a key says what the one before it says. One that is not printed says it whatever is printed
    before it, such as C before an unprinted 4/4. One that is printed after an unprinted one is there to be read."""
    return sign == before or sign.hidden and sign.same_as(before)


def _tempos(score: Score):
    """The tempo marks equal to the one before, when the pace cannot have changed between them."""
    same = lambda a, b: replace(a, at=b.at) == b and not b.old_unit  # noqa: E731
    rows = score.tempos
    if not any(same(a, b) for a, b in zip(rows, rows[1:])):
        return
    if (score.jumps or any(b.repeat_end for b in score.bars)) and not all(same(rows[0], t) for t in rows):
        return
    paced = [s.start for p in score.parts for s in p.spans if s.kind in ("rit", "accel", "rall")]
    paced += [d.at for p in score.parts for d in p.directions if d.kind in ("text", "expression", "kept") and _PACE.search(d.value)]
    for a, b in zip(rows, rows[1:]):
        if same(a, b) and not any(a.at <= at < b.at for at in paced):
            yield b


def leave_out(score: Score, signs) -> Score:
    """The score without these signs."""
    gone = {(s.kind, s.part, s.staff, s.at) for s in signs}
    if not gone:
        return score
    parts = []
    for p in score.parts:
        clefs = tuple(c for c in p.clefs if (CLEF, p.id, c[1], c[0]) not in gone)
        changes = tuple(c for c in p.changes if (INSTRUMENT, p.id, 0, c[0]) not in gone)
        if len(changes) != len(p.changes):
            p = tidy_part(replace(p, changes=changes))
        parts.append(replace(p, clefs=clefs) if len(clefs) != len(p.clefs) else p)
    return replace(score, parts=tuple(parts),
                   meters=tuple(m for m in score.meters if (METER, "", 0, m[0]) not in gone),
                   keys=tuple(k for k in score.keys if (KEY, "", 0, k[0]) not in gone),
                   tempos=tuple(t for t in score.tempos if (TEMPO, "", 0, t.at) not in gone))


Place = tuple[str, str, int, int]    # (kind, part, staff, at) of a sign


class Tidy:
    """The repeated signs that a batch of commands makes. They go at the end of the batch and not after each command,
    because a later command can make them count again: `key b5 D`, then `key b3 G`."""

    def __init__(self) -> None:
        self.made: set[Place] = set()

    def step(self, before: Score, after: Score, moved=None) -> None:
        """After one command. `moved(kind, at)` says where it took a sign; without it, the places are compared."""
        if before.tpq != after.tpq:
            factor = after.tpq // before.tpq
            before = rescale(before, factor)
            self.made = {(k, p, s, at if k in (METER, KEY) else at * factor) for k, p, s, at in self.made}
        was, now = _rows(before), _rows(after)
        if before.bars != after.bars:
            self.made = {x for y in self.made if (x := _follow(y, was, now, moved))}
        elif was == now:
            return
        found = repeated(after)
        if found:
            old = {_follow(_place(s), was, now, moved) if before.bars != after.bars else _place(s) for s in repeated(before)}
            parts = {"", *(p.id for p in before.parts)}
            self.made |= {_place(s) for s in found if s.part in parts} - old

    def finish(self, score: Score) -> tuple[Score, tuple[str, ...]]:
        """The score without the signs that still repeat, and what they were."""
        gone = [s for s in repeated(score) if _place(s) in self.made] if self.made else []
        return leave_out(score, gone), tuple(describe(score, s) for s in gone)


def _place(s: Sign) -> Place:
    return s.kind, s.part, s.staff, s.at


def _rows(score: Score) -> dict[tuple[str, str, int], list[tuple[int, object]]]:
    """(kind, part, staff) -> the places and values of its signs."""
    out: dict = {(METER, "", 0): [(k, (m, m.forced)) for k, m in score.meters], (KEY, "", 0): [(k, (x, x.forced)) for k, x in score.keys],
                 (TEMPO, "", 0): [(t.at, (t.bpm, t.unit, t.text, t.playback_only, t.shown, t.old_unit, t.own)) for t in score.tempos]}
    for p in score.parts:
        out[INSTRUMENT, p.id, 0] = list(p.changes)
        for at, staff, clef in p.clefs:
            out.setdefault((CLEF, p.id, staff), []).append((at, clef))
    return out


def _follow(place: Place, was: dict, now: dict, moved=None) -> Place | None:
    """Where a sign stands after a command that moved bars: counted from the end or from the start of its row, on the
    side where the row is as it was. None when neither side is."""
    kind, part, staff, at = place
    if moved is not None:
        return kind, part, staff, moved(kind, at)
    a, b = was.get(place[:3], []), now.get(place[:3], [])
    k = next((k for k, (x, _) in enumerate(a) if x == at), None)
    if k is None:
        return None
    values, others = [v for _, v in a], [v for _, v in b]
    if len(b) >= len(a) - k and others[len(b) - len(a) + k:] == values[k:]:
        return kind, part, staff, b[len(b) - len(a) + k][0]
    return (kind, part, staff, b[k][0]) if others[:k + 1] == values[:k + 1] else None


def describe(score: Score, sign: Sign) -> str:
    """A sign in the words of its edit command, with the bar it is in: `key b9 D`, `clef piano.2/b3 bass`."""
    index = sign.at if sign.kind in (METER, KEY) else score.bar_of(sign.at)
    place, value = f"b{score.bars[index].number}", sign.value
    if sign.kind == METER:
        value = value.text
    elif sign.kind == KEY:
        value = value.name
    elif sign.kind == TEMPO:
        value = f"{value.bpm}" + (f" {format_whole(value.unit)}" if value.unit != 1 else "") + (f' "{value.text}"' if value.text else "")
    else:
        staff = f".{sign.staff}" if sign.staff and score.part(sign.part).staves > 1 else ""
        place = f"{sign.part}{staff}/{place}"
    return f"{sign.kind} {place} {value}"


__all__ = ["KINDS", "Sign", "repeated", "in_force", "Tidy", "leave_out", "describe"]
