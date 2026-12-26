"""Three-way merge of two descendants of one score, and a reversible per-bar diff. Standard library only.

A merge works bar by bar: a bar one side changed takes that side, a bar both changed the same way
takes either, and a bar both changed differently is a conflict left at the base (the unresolved edit
is not applied). The diff is the same comparison in one direction: the per-bar changes that turn one
score into another, applicable forward or back, so a batch can be undone from the scores alone,
without the stored history.

Both need the same bars and the same parts: inserting or deleting bars, or adding or removing a
part, is a structural change a bar-level merge cannot place, and is refused.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace

from math import lcm
from ..score.kept import home, open_ends, settle
from ..score.model import Score, follow_tempos, rescale, sorted_events
from ..score.signs import describe, leave_out, repeated
from ..score.validate import errors, validate
from .edit import _ev_music


class MergeError(Exception):
    """Two scores cannot be merged bar by bar."""


@dataclass(frozen=True)
class Conflict:
    bar: int                        # the bar number
    parts: tuple[str, ...]          # part ids whose contents differ on both sides
    detail: str


@dataclass
class MergeResult:
    score: Score
    conflicts: tuple[Conflict, ...] = ()
    changed: tuple[int, ...] = ()
    dropped: tuple[str, ...] = ()    # kept elements that no longer make sense together
    left_out: tuple[str, ...] = ()   # signs that the merge made repeat the one in force

    @property
    def clean(self) -> bool:
        return not self.conflicts


@dataclass
class Patch:
    grid: tuple
    tpq: int
    changes: dict  # (bar index, part id, field) -> (before, after)
    alone: Counter = field(default_factory=Counter)       # lines with one end in either score (kept.py)


def _grid(score):
    return (tuple((b.number, b.start, b.end) for b in score.bars), tuple(p.id for p in score.parts))


def _first_difference(a, b) -> str:
    """Where the bars of two scores begin to differ, with the reason when it is a meter."""
    if len(a.bars) != len(b.bars):
        return f": {min(len(a.bars), len(b.bars))} and {max(len(a.bars), len(b.bars))}"
    k = next(k for k, (x, y) in enumerate(zip(a.bars, b.bars)) if (x.number, x.start, x.end) != (y.number, y.start, y.end))
    one, other = b.meter_at(k).text, a.meter_at(k).text
    return f", from b{b.bars[k].number}" + (f": {one} and {other}. Make the same change of meter in each first" if one != other else "")


def _common(*scores):
    tpq = lcm(*(s.tpq for s in scores))
    result = [rescale(s, tpq // s.tpq) for s in scores]
    for s in result[1:]:
        if s.bars != result[0].bars and _grid(s)[0] != _grid(result[0])[0]:
            raise MergeError("the scores have different bars" + _first_difference(s, result[0]))
        if _grid(s)[1] != _grid(result[0])[1]:
            raise MergeError("the scores have different parts")
    return result


def _sections(score):
    """Keep global instructions separate from the contents of each part."""
    out = {(0, "", name): getattr(score, name) for name in ("meta", "groups", "concert")}
    def buckets(values, position):
        rows = [[] for _ in score.bars]
        for x in values:
            rows[position(x)].append(x)
        return tuple(map(tuple, rows))

    for k, bar in enumerate(score.bars):
        out[k, "", "bars"] = (bar,)
    for name in ("keys", "meters", "rehearsal", "movements", "voltas", "jumps", "tempos"):
        position = {"movements": lambda x: x.first, "voltas": lambda x: x.first,
                    "jumps": lambda x: x.bar, "tempos": lambda x: score.bar_of(x.at)}.get(name, lambda x: x[0])
        for k, values in enumerate(buckets(getattr(score, name), position)):
            out[k, "", name] = values
    for part in score.parts:
        for name in ("name", "abbreviation", "instrument", "staves", "kit", "lines", "written_keys"):
            out[0, part.id, name] = getattr(part, name)
        columns = (
            map(tuple, score.bar_events(part.id)),
            buckets(part.spans, lambda x: score.bar_of(x.start)),
            buckets(part.directions, lambda x: score.bar_of(home(x))),
            buckets(part.tuplets, lambda x: score.bar_of(x.start)),
            buckets(part.clefs, lambda x: score.bar_of(x[0])),
            buckets(part.changes, lambda x: score.bar_of(x[0])),
            buckets(part.repeats, lambda x: x[0]),
            buckets(part.keys, lambda x: x[0]),
            buckets(part.transpositions, lambda x: score.bar_of(x[0])),
            buckets(part.sounds, lambda x: score.bar_of(x[0])),
        )
        for k, music in enumerate(zip(*columns)):
            out[k, part.id, "music"] = music
    return out


def _equal(key, x, y):
    if x == y:
        return True
    if key[2] != "music" or x[4:] != y[4:]:
        return False
    return (tuple(map(_ev_music, x[0])) == tuple(map(_ev_music, y[0]))
            and all(tuple(replace(v, id=0) for v in a) == tuple(replace(v, id=0) for v in b)
                    for a, b in zip(x[1:4], y[1:4])))


def _assemble(score, sections):
    used = set()
    counter = score.next_id

    def unique(x):
        nonlocal counter
        if x.id in used:
            x = replace(x, id=counter)
        used.add(x.id)
        counter = max(counter, x.id + 1)
        return x

    def event(e):
        e = unique(e)
        if any(h.id in used for h in e.heads):
            return replace(e, heads=tuple(unique(h) for h in e.heads))
        for h in e.heads:
            unique(h)
        return e

    indices = range(len(score.bars))
    parts = []
    for part in score.parts:
        data = [sections[k, part.id, "music"] for k in indices]
        attrs = {name: sections[0, part.id, name] for name in ("name", "abbreviation", "instrument", "staves", "kit", "lines", "written_keys")}
        for i, name in enumerate(("events", "spans", "directions", "tuplets", "clefs", "changes", "repeats", "keys", "transpositions", "sounds")):
            values = (v for items in data for v in items[i])
            attrs[name] = tuple(map(event if i == 0 else unique, values)) if i < 4 else tuple(values)
        attrs["events"] = sorted_events(attrs["events"])        # voice by voice, as everywhere, and no longer bar by bar
        parts.append(replace(part, **attrs))
    global_fields = {name: tuple(v for k in indices for v in sections[k, "", name])
                     for name in ("bars", "meters", "keys", "tempos", "rehearsal", "movements", "voltas", "jumps")}
    global_fields["tempos"] = follow_tempos(global_fields["tempos"])
    result = score.derive(parts=tuple(parts), next_id=counter, meta=sections[0, "", "meta"],
                          groups=sections[0, "", "groups"], concert=sections[0, "", "concert"], **global_fields)
    problems = errors(validate(result))
    if problems:
        raise MergeError(str(problems[0]))
    return result


def three_way(base: Score, a: Score, b: Score, keep_signs: bool = False) -> MergeResult:
    """Conflicting sections stay at the base. Other parts in that bar still merge. A sign of one side that says what
    a sign of the other has put in force is left out, unless `keep_signs`."""
    base, a, b = _common(base, a, b)
    result, left, right = map(_sections, (base, a, b))
    conflicts = {}
    changed = set()
    for key, original in result.items():
        x, y = left[key], right[key]
        if _equal(key, original, x):
            result[key] = y
        elif _equal(key, original, y) or _equal(key, x, y):
            result[key] = x
        else:
            k, pid, name = key
            conflicts.setdefault(k, set()).add(pid or name)
        if not _equal(key, original, result[key]):
            changed.add(base.bars[key[0]].number)
    score, dropped = settle(base, _assemble(base, result), removed=False, alone=open_ends(a, b))
    known = {s for x in (base, a, b) for s in repeated(x)} if not keep_signs else ()
    left_out = () if keep_signs else tuple(s for s in repeated(score) if s not in known)
    said = tuple(describe(score, s) for s in left_out)
    score = leave_out(score, left_out)
    return MergeResult(score, tuple(
        Conflict(base.bars[k].number, tuple(sorted(conflicts[k])), "both sides changed this section differently")
        for k in sorted(conflicts)), tuple(sorted(changed)), tuple(dropped), said)


def diff(a: Score, b: Score) -> Patch:
    a, b = _common(a, b)
    x, y = _sections(a), _sections(b)
    return Patch(_grid(a), a.tpq, {k: (v, y[k]) for k, v in x.items() if not _equal(k, v, y[k])}, open_ends(a, b))


def apply_patch(score: Score, patch: Patch, reverse: bool = False) -> Score:
    if patch.tpq % score.tpq:
        raise MergeError("the patch does not fit this time grid")
    score = rescale(score, patch.tpq // score.tpq)
    if _grid(score) != patch.grid:
        raise MergeError("the patch does not fit this score")
    sections = _sections(score)
    for key, pair in patch.changes.items():
        if not _equal(key, sections[key], pair[int(reverse)]):
            raise MergeError(f"the patch conflicts at bar {score.bars[key[0]].number}")
        sections[key] = pair[int(not reverse)]
    return settle(score, _assemble(score, sections), alone=patch.alone)[0]
