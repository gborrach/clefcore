"""Notated form of durations: base value, dots and tuplet ratio.

A duration whose length in quarters has an odd factor p in its denominator belongs to a p:n
tuplet, where n is the largest power of two below p (3:2, 5:4, 7:4, 9:8). Tuplet groups are
inferred from consecutive events of a voice: a group closes when its total length no longer
has the factor p.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache

Q = Fraction
BASES = [(Q(8), "breve"), (Q(4), "whole"), (Q(2), "half"), (Q(1), "quarter"), (Q(1, 2), "eighth"),
         (Q(1, 4), "16th"), (Q(1, 8), "32nd"), (Q(1, 16), "64th"), (Q(1, 32), "128th")]


@dataclass(frozen=True)
class Notated:
    type: str
    dots: int
    actual: int = 1
    normal: int = 1

    @property
    def tuplet(self) -> bool:
        return self.actual != 1


def odd_part(n: int) -> int:
    while n % 2 == 0:
        n //= 2
    return n


def ratio(d: Q) -> tuple[int, int]:
    p = odd_part(d.denominator)
    if p == 1:
        return 1, 1
    n = 1
    while n * 2 < p:
        n *= 2
    return p, n


@lru_cache(maxsize=4096)
def plain(d: Q) -> Notated | None:
    for base, name in BASES:
        for dots in range(3):
            if base * (2 - Q(1, 2 ** dots)) == d:
                return Notated(name, dots)
    return None


@lru_cache(maxsize=4096)
def notate(d: Q) -> Notated | None:
    """The notated form of a sounding duration in quarters, or None if it needs ties."""
    if d <= 0:
        return None
    a, n = ratio(d)
    shown = plain(d * a / n)
    if shown is None:
        return None
    return Notated(shown.type, shown.dots, a, n)


@lru_cache(maxsize=4096)
def notate_ticks(d: int, tpq: int) -> Notated | None:
    """`notate` for a length in ticks. Two ints are found in the cache much faster than a Fraction."""
    return notate(Q(d, tpq))


@lru_cache(maxsize=4096)
def _in_tuplet(d: int, tpq: int) -> bool:
    return ratio(Q(d, tpq)) != (1, 1)


PLAIN_VALUES = sorted({base * (2 - Q(1, 2 ** dots)) for base, _ in BASES for dots in range(3)}, reverse=True)


def split(d: Q) -> list[Q]:
    """Split a length into notatable values, longest first; tuplet lengths are kept whole when
    possible. Raises ValueError when it cannot be written with ties."""
    if notate(d):
        return [d]
    out, rest = [], d
    a, _ = ratio(d)
    if a != 1:
        # keep the tuplet remainder as one piece: d = plain part + tuplet part
        for v in PLAIN_VALUES:
            if v < rest and notate(rest - v):
                return [v, rest - v]
        raise ValueError(f"cannot notate a length of {d} quarters")
    for v in PLAIN_VALUES:
        while v <= rest and plain(v):
            out.append(v)
            rest -= v
    if rest:
        raise ValueError(f"cannot notate a length of {d} quarters")
    return out


def tuplet_groups(durations: list, tpq: int = 1) -> tuple[list[tuple[int, int, int, int]], str | None]:
    """Groups (first, last, actual, normal) over a voice's non-grace durations in one bar, in
    ticks at `tpq` to the quarter. Returns an error message when a group is incomplete."""
    if not any(_in_tuplet(d, tpq) for d in durations):
        return [], None
    durations = [Q(d, tpq) for d in durations]
    groups, i = [], 0
    while i < len(durations):
        a, n = ratio(durations[i])
        if a == 1:
            i += 1
            continue
        total, j = Q(0), i
        while j < len(durations) and ratio(durations[j]) == (a, n):
            total += durations[j]
            j += 1
            if total.denominator % a != 0:
                break
        if total.denominator % a == 0 or total.numerator & (total.numerator - 1):
            return groups, f"incomplete {a}:{n} tuplet (its notes add up to {total} quarters)"
        groups.append((i, j - 1, a, n))
        i = j
    return groups, None


@lru_cache(maxsize=4096)
def explicit(d: Q, actual: int, normal: int) -> Notated | None:
    """The notated form of a duration inside an explicit actual:normal tuplet."""
    shown = plain(d * actual / normal)
    return Notated(shown.type, shown.dots, actual, normal) if shown else None


def nesting(tuplets) -> tuple[dict[str, object], str | None]:
    """Parent of each explicit tuplet of one voice (None at the top), or an error. Tuplets are
    disjoint or nested: an inner tuplet lies inside its outer one, which it may share a start or
    an end with but not both; nesting may go any number of levels deep."""
    parent: dict[str, object] = {}
    stack: list = []                           # the open tuplets, outermost first
    for t in sorted(tuplets, key=lambda t: (t.start, -t.end)):
        while stack and stack[-1].end <= t.start:
            stack.pop()
        if not stack:
            parent[t.id] = None
            stack.append(t)
            continue
        inner = stack[-1]                      # the innermost open tuplet containing t
        if (t.start, t.end) == (inner.start, inner.end):
            return parent, f"two tuplets cover the same notes ({inner.actual}:{inner.normal} and {t.actual}:{t.normal})"
        if t.end > inner.end:
            return parent, "two tuplets overlap"
        parent[t.id] = inner
        stack.append(t)
    return parent, None


def depth(t, parent) -> int:
    """1 for a tuplet at the top of a voice, 2 for one nested in it, and so on."""
    d = 1
    up = parent.get(t.id)
    while up is not None:
        d += 1
        up = parent.get(up.id)
    return d


def chain(t, parent) -> tuple[int, int]:
    """actual:normal of a tuplet times that of each of its outer tuplets, if any."""
    a, n = t.actual, t.normal
    up = parent.get(t.id)
    while up is not None:
        a, n = a * up.actual, n * up.normal
        up = parent.get(up.id)
    return (a, n)


def unit(t, parent, tpq: int = 1) -> Q:
    """The written value a tuplet counts in (the 8th of a 3:2 of eighths), in quarters: its
    length, written inside its outer tuplets, over its normal number. Must be a plain value (MODEL
    invariant 5). Tuplet times are ticks at `tpq` to the quarter."""
    r = Q(1)
    up = parent.get(t.id)
    while up is not None:
        r *= Q(up.actual, up.normal)
        up = parent.get(up.id)
    span = Q(t.end - t.start, tpq) * r
    return span / t.normal


def lane_groups(events, tuplets, tpq: int = 1) -> tuple[dict[str, tuple[int, int, tuple]], str | None]:
    """Tuplet of each event of one voice in one bar: event id -> (actual, normal, marks), the ratio
    being the product over nested tuplets and marks the (role, number, tuplet, unit) of each
    bracket that starts or stops on the event, outer first (tuplet and unit, the Notated value
    it counts in, are None for inferred tuplets). Explicit tuplets first; the rest is
    inferred from lengths, segment by segment. In a voice with nested tuplets, the outer ones are
    number 1, the ones inside them number 2, and so on."""
    main = [e for e in events if not e.grace and not e.whole_bar]
    out: dict[str, tuple[int, int, tuple]] = {}
    inside = set()
    parent, problem = nesting(tuplets)
    if problem:
        return out, problem
    nested = any(p is not None for p in parent.values())
    members = {t.id: [e for e in main if t.start <= e.onset < t.end] for t in tuplets}
    for e in main:
        around = [t for t in tuplets if t.start <= e.onset < t.end]
        if not around:
            continue
        around.sort(key=lambda t: depth(t, parent))                      # outer first
        a, n = chain(around[-1], parent)
        marks = []
        for t in around:
            group = members[t.id]
            role = "start" if e is group[0] else "stop" if e is group[-1] else ""
            if role:
                marks.append((role, depth(t, parent) if nested else 0, t,
                              plain(unit(t, parent, tpq))))
        out[e.id] = (a, n, tuple(marks))
        inside.add(e.id)
    segment: list = []
    for e in main + [None]:
        if e is None or e.id in inside:
            groups, problem = tuplet_groups([x.duration for x in segment], tpq)
            if problem:
                return out, problem
            for first, last, a, n in groups:
                for k in range(first, last + 1):
                    role = "start" if k == first else "stop" if k == last else ""
                    out[segment[k].id] = (a, n, ((role, 0, None, None),) if role else ())
            segment = []
        else:
            segment.append(e)
    return out, None
