"""The bars that correspond in two scores with a different number of bars.

Bars that are equal in both are fixed points. Between two of them, a bar that only one score has is missing or extra, and as many bars on
both sides go together one by one. Other ranges are named and not paired: nothing is guessed. The two scores without the bars
that have no partner have the same number of bars, so everything that compares two such scores works on them.
"""
from __future__ import annotations

from contextvars import copy_context
from collections.abc import Hashable, Sequence
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

from ..editing.edit import cmd_delete_bars
from ..score.model import Score
from ..score.pitch import MusicError

Range = tuple[int, int]                  # bar indices, the end not included


@dataclass(frozen=True)
class Pairing:
    score: Score                         # without the bars that have no partner; the others keep their numbers
    ref: Score                           # the same, with the numbers of the bars of the score
    score_numbers: tuple[int, ...]       # the numbers of the bars that go together, in the score
    ref_numbers: tuple[int, ...]         # and in the reference
    missing: tuple[dict, ...]            # only in the reference: {"bars", "after": the bar of the score before them, "among"}
    extra: tuple[dict, ...]              # only in the score, in the same way
    unpaired: tuple[dict, ...]           # {"bars", "reference_bars"}: it is not clear which go together
    score_alone: frozenset[int]          # indices of the bars without a partner
    ref_alone: frozenset[int]


def bar_range(score: Score, first: int, end: int) -> str:
    a, b = score.bars[first].number, score.bars[end - 1].number
    return str(a) if a == b else f"{a}-{b}"


def _alone(score: Score, keys: Sequence[Hashable], span: Range, other: Score, before: int) -> dict:
    """The bars that only one score has. Where equal bars stand beside them, nobody can say which one it is, so all of them are named."""
    first, end = span
    low, high = first, end
    while low > 0 and keys[low - 1] == keys[low - 1 + end - first]:
        low -= 1
    while high < len(keys) and keys[high] == keys[high - end + first]:
        high += 1
    out: dict = {"bars": bar_range(score, first, end)}
    if before:
        out["after"] = other.bars[before - 1].number
    if (low, high) != span:
        out["among"] = bar_range(score, low, high)
    return out


def _without(score: Score, spans: Sequence[Range]) -> Score:
    """The score without some bars. What was in force after them stays in force, and a tie or a line that they cut ends there."""
    gone = {i for a, b in spans for i in range(a, b)}
    numbers = [b.number for i, b in enumerate(score.bars) if i not in gone]
    for a, b in reversed(spans):
        score = cmd_delete_bars(score, [f"b{score.bars[a].number}-b{score.bars[b - 1].number}"])
    return replace(score, bars=tuple(replace(b, number=n) for b, n in zip(score.bars, numbers)))


def pair_bars(score: Score, ref: Score, score_keys: Sequence[Hashable], ref_keys: Sequence[Hashable]) -> Pairing | None:
    """How the bars of two scores go together, from a key for each bar that is the same where the bars are; None when no bar is equal."""
    missing, extra, unpaired, score_spans, ref_spans, equal = [], [], [], [], [], 0
    for what, i, i2, j, j2 in SequenceMatcher(None, score_keys, ref_keys, autojunk=False).get_opcodes():
        if i2 - i == j2 - j:
            equal += (i2 - i) * (what == "equal")
            continue
        if i2 > i:
            score_spans.append((i, i2))
        if j2 > j:
            ref_spans.append((j, j2))
        if i2 > i and j2 > j:
            unpaired.append({"bars": bar_range(score, i, i2), "reference_bars": bar_range(ref, j, j2)})
        elif i2 > i:
            extra.append(_alone(score, score_keys, (i, i2), ref, j))
        else:
            missing.append(_alone(ref, ref_keys, (j, j2), score, i))
    if not equal:
        return None
    try:
        a, b = (copy_context().run(_without, s, spans) for s, spans in ((score, score_spans), (ref, ref_spans)))
    except MusicError:                       # a score that cannot do without them
        return None
    mine, theirs = (tuple(x.number for x in s.bars) for s in (a, b))
    b = replace(b, bars=tuple(replace(x, number=n) for x, n in zip(b.bars, mine)))
    return Pairing(a, b, mine, theirs, tuple(missing), tuple(extra), tuple(unpaired),
                   *(frozenset(i for x, y in spans for i in range(x, y)) for spans in (score_spans, ref_spans)))
