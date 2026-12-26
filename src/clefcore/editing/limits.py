"""An edit limited to some bars and parts: what it would change outside them.

A sign counts where it stands and as far as it goes, so a slur that ends outside is a change there. So is a meter, key, clef or instrument that
goes on holding after the bars, and a bar that moves the later ones. A tempo, a dynamic or a sound counts where it stands.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, replace

from ..score.model import NOTE_SPANS, Event, Part, Score, same_grid
from ..score.pitch import MusicError
from .cleftext import parse_range, parse_ranges


@dataclass(frozen=True)
class Limit:
    bars: frozenset[int] | None          # indices in the score before the edit; None: every bar
    parts: frozenset[str] | None         # None: every part
    text: str                            # how it was given, for messages

    @classmethod
    def of(cls, score: Score, bars: str, parts: str) -> Limit | None:
        if not bars.strip() and not parts.strip():
            return None
        found, names = None, None
        if bars.strip():
            if any(parse_range(word)[0] or parse_range(word)[1] for word in bars.replace(",", " ").split()):
                raise MusicError(f"{bars}: give the bars alone, e.g. b5-b8, and the parts with `--only-parts`")
            found = frozenset(i for a, b in parse_ranges(score, bars) for i in range(score.bar_index(a), score.bar_index(b) + 1))
        if parts.strip():
            names = frozenset(x.strip() for x in parts.split(","))
            for name in names:
                score.part(name)
        return cls(found, names, " of ".join(([f"bars {bars.strip()}"] if found is not None else []) + ([parts.strip()] if names else [])))


Change = tuple[int, int, str, str]       # index of the bar (-1: none), place of the part (-1: the whole score), its id, what


def outside(before: Score, after: Score, limit: Limit) -> str:
    """The first place outside the limit that differs between two scores, in words; "" when there is none."""
    a, b = same_grid(before, after)
    last = len(a.bars) - 1
    open_end = limit.bars is None or last in limit.bars

    def inside(i: int) -> bool:
        return limit.bars is None or i in limit.bars or open_end and i > last
    if len(a.bars) != len(b.bars) and not open_end and limit.bars and len(limit.bars) <= last:      # a bar came or went before others
        moved = next(i for i in range(min(limit.bars), last + 1) if i not in limit.bars)
        return f"b{a.bars[moved].number} (the bar moves)"
    found: list[Change] = [x for x in _score_changes(a, b) if limit.parts is not None or x[0] < 0 or not inside(x[0])]
    if not any(x[0] >= 0 for x in found):                        # else every later position moves
        found += [x for x in _part_changes(a, b, limit) if x[2] not in (limit.parts or (x[2],)) or (x[0] < 0 and limit.bars is not None) or x[0] >= 0 and not inside(x[0])]
    if not found:
        return ""
    i, _, part, what = min(found, key=lambda x: x[:2])
    bars = a.bars if i <= last else b.bars
    place = " of ".join(([f"b{bars[i].number}"] if i >= 0 else []) + ([part] if part else [])) or "the whole score"
    return f"{place} ({what})"


def _score_changes(a: Score, b: Score) -> Iterator[Change]:
    for i, (x, y) in enumerate(zip(a.bars, b.bars)):
        if (x.start, x.end) != (y.start, y.end):
            yield i, -1, "", "the bar moves" if x.start != y.start else "the length of the bar"
            break
        if x != y:
            yield i, -1, "", "the bar line, a repeat or a break"
    if len(a.bars) != len(b.bars):
        yield min(len(a.bars), len(b.bars)), -1, "", "a bar comes or goes"
    for i in range(min(len(a.bars), len(b.bars))):
        if a.meter_at(i) != b.meter_at(i):
            yield i, -1, "", "the meter"
        if a.key_at(i) != b.key_at(i):
            yield i, -1, "", "the key"
    for what, rows in (("the meter", [[(i, i, (m, m.forced)) for i, m in s.meters] for s in (a, b)]),
                       ("the key", [[(i, i, (k, k.forced)) for i, k in s.keys] for s in (a, b)]),
                       ("a tempo", [[(s.bar_of(t.at), s.bar_of(t.at), replace(t, bpm=0 if t.old_unit and not t.own else t.bpm)) for t in s.tempos] for s in (a, b)]),
                       ("a rehearsal mark", [[(i, i, x) for i, x in s.rehearsal] for s in (a, b)]),
                       ("a volta", [[(v.first, v.last, v) for v in s.voltas] for s in (a, b)]),
                       ("a jump", [[(j.bar, j.bar, j) for j in s.jumps] for s in (a, b)]),
                       ("a movement", [[(m.first, m.first, m) for m in s.movements] for s in (a, b)])):
        yield from ((i, -1, "", what) for i in _touched(*rows))
    if a.meta != b.meta:
        yield -1, -1, "", "a text of the score"
    if a.concert != b.concert:
        yield -1, -1, "", "the pitch the score is drawn at"
    if a.groups != b.groups:
        yield -1, -1, "", "a group of parts"


def _touched(old: list[tuple], new: list[tuple]) -> set[int]:
    """The bars of what only one of two lists has, from (first bar, last bar, anything)."""
    x, y = Counter(old), Counter(new)
    return {i for first, last, _ in ((x - y) + (y - x)) for i in range(first, last + 1)}


def _part_changes(a: Score, b: Score, limit: Limit) -> Iterator[Change]:
    mine, theirs = {p.id: p for p in a.parts}, {p.id: p for p in b.parts}
    for k, pid in enumerate(dict.fromkeys((*mine, *theirs))):
        p, q = mine.get(pid), theirs.get(pid)
        if p is q:
            continue
        if p is None or q is None:
            yield -1, k, pid, "a part comes or goes" if limit.parts is None or pid not in limit.parts else "the part itself"
            continue
        if _whole(p) != _whole(q):
            yield -1, k, pid, "its name, instrument or staves"
        for i in range(min(len(a.bars), len(b.bars))):
            at = a.bars[i].start
            for what, x, y in (("the clef in force", [p.clef_at(s, at) for s in range(1, p.staves + 1)], [q.clef_at(s, at) for s in range(1, q.staves + 1)]),
                               ("the instrument in force", (p.instrument_at(at), p.transposition_at(at)), (q.instrument_at(at), q.transposition_at(at))),
                               ("the key in force", a.key_of(p, i), b.key_of(q, i))):
                if x != y:
                    yield i, k, pid, what
        for what, old, new in zip(("a note or a rest", "a tie", "a line", "a sign or a text", "a tuplet", "a clef", "an instrument", "a transposition", "a sound",
                                   "a key", "a measure repeat"), _rows(a, p, q), _rows(b, q, p)):
            yield from ((i, k, pid, what) for i in _touched(old, new))


def _whole(p: Part) -> tuple:
    return p.name, p.abbreviation, p.instrument, p.staves, p.kit, p.lines, p.written_keys


def _rows(score: Score, p: Part, other: Part) -> tuple[list[tuple], ...]:
    """What a part holds, as (first bar, last bar, itself without its id); events that the other part has as the same objects are left out."""
    shared = {id(e) for e in other.events}
    events: list[Event] = [e for e in p.events if id(e) not in shared]

    def bar(at: int) -> int:
        return score.bar_of(min(at, score.end))

    def rows(changes) -> list[tuple]:
        return [(bar(at), bar(at), (at, *rest)) for at, *rest in changes]
    plain = [replace(e, id=0, heads=tuple(replace(h, id=0) for h in e.heads)) for e in events]
    return ([(bar(e.onset), bar(max(e.onset, e.end - 1)), e) for e in plain],
            [(bar(e.end), bar(e.end), (e.staff, e.voice, e.end, h.pitch)) for e in events for h in e.heads if h.tie],
            [(bar(x.start), bar(x.end if x.kind in NOTE_SPANS or x.kind == "beam" else max(x.start, x.end - 1)), replace(x, id=0)) for x in p.spans],
            [(bar(d.at), bar(d.at), replace(d, id=0)) for d in p.directions],
            [(bar(t.start), bar(max(t.start, t.end - 1)), replace(t, id=0)) for t in p.tuplets],
            rows(p.clefs), rows(p.changes), rows(p.transpositions), rows(p.sounds),
            [(i, i, k) for i, k in p.keys], [(i, i + n - 1, n) for i, n in p.repeats])


def first_outside(before: Score, states: Iterator[Score], limit: Limit) -> tuple[int | None, str]:
    """(the command, from 1, after which something outside differs, that place)."""
    for k, state in enumerate(states, 1):
        if place := outside(before, state, limit):
            return k, place
    return None, ""

