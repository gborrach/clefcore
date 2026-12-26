"""What changed from one version of a score to another: voices as bar text, the rest as edit commands."""
from __future__ import annotations

from dataclasses import replace

from ..editing.cleftext import lane_text, show_marks, show_settings
from ..editing.compact import bar_voices
from ..score.model import Score
from .compare import bar_keys
from .kinds import besides, changed_lines, changed_voices
from .pairing import Pairing, bar_range, pair_bars


def _lines(score: Score) -> list[str]:
    return [*show_marks(score).splitlines(), *show_settings(score).splitlines()]


def _rows(a: Score, b: Score, kinds: tuple[str, ...], numbers: dict[int, int]) -> tuple[list[dict], set[str]]:
    """The voices that differ, by bar, and the kinds that differ. `numbers` gives the numbers of the earlier bars where they are others."""
    va, vb = bar_voices(a), bar_voices(b)
    keys, differing = {k for k in va.keys() | vb.keys() if va.get(k) != vb.get(k)}, set()
    if "all" not in kinds:
        keys, differing = changed_voices(a, b, keys, kinds)
    changed: dict[int, tuple[list[str], list[str]]] = {}
    place = {p.id: k for s in (a, b) for k, p in enumerate(s.parts)}
    for key in sorted(keys, key=lambda k: (k[0], place[k[1]], k[1:])):
        old, new = changed.setdefault(key[0], ([], []))
        if key in va:
            old.append(f"{lane_text(a, *key[1:])} b{numbers.get(key[0], key[0])}: {va[key]}")
        if key in vb:
            new.append(f"{lane_text(b, *key[1:])} b{key[0]}: {vb[key]}")
    return [{"bar": n, **({"old_bar": numbers[n]} if numbers.get(n, n) != n else {}), "before": "\n".join(old), "after": "\n".join(new)}
            for n, (old, new) in changed.items()], differing


def _same_bars(a: Score, b: Score, kinds: tuple[str, ...]) -> dict:
    rows, in_voices = _rows(a, b, kinds, {})
    before, after = _lines(a), _lines(b)
    if "all" in kinds:
        added, removed, more = sorted(set(after) - set(before)), sorted(set(before) - set(after)), []
    else:
        added, removed, differing = changed_lines(before, after, kinds)
        more = besides(in_voices | differing, kinds)
    return {"bars": rows, "marks_added": added, "marks_removed": removed, "bars_added": [], "bars_removed": [], "not_compared": more}


def _whole_bars(score: Score, alone: frozenset[int], side: str) -> list[tuple[int, dict]]:
    voices: dict[int, list[str]] = {}
    for (number, *lane), text in bar_voices(score).items():
        voices.setdefault(number, []).append(f"{lane_text(score, *lane)} b{number}: {text}")
    return [(i, {"bar": score.bars[i].number, "before": "", "after": "", side: "\n".join(voices.get(score.bars[i].number, []))}) for i in sorted(alone)]


def _spans(score: Score, alone: frozenset[int]) -> list[str]:
    out: list[list[int]] = []
    for i in sorted(alone):
        if out and out[-1][1] == i:
            out[-1][1] = i + 1
        else:
            out.append([i, i + 1])
    return [bar_range(score, *span) for span in out]


def _in_force(lines: list[str]) -> set[str]:
    """The lines that say what holds from a bar on: when they are the same in both versions, the bar that came or went changed nothing."""
    return {x for x in lines if x.startswith(("meter ", "key ", "clef "))}


def _with_pairs(a: Score, b: Score, kinds: tuple[str, ...], pairs: Pairing) -> dict:
    """The changes when bars came or went: those bars, and what changed in the others."""
    b_index = {n: i for i, n in enumerate(x.number for x in b.bars)}
    numbers = dict(zip(pairs.score_numbers, pairs.ref_numbers))
    rows, in_voices = _rows(pairs.ref, pairs.score, kinds, numbers)
    places = {n: b_index[m] for n, m in zip(pairs.ref_numbers, pairs.score_numbers)}
    at = [(b_index[row["bar"]], 1, 0, row) for row in rows] + [(i, 1, 0, row) for i, row in _whole_bars(b, pairs.score_alone, "after")]
    for i, row in _whole_bars(a, pairs.ref_alone, "before"):
        before = next((places[x.number] for x in reversed(a.bars[:i]) if x.number in places), -1)      # a bar that went stood after this one
        at.append((before, 2, i, row))
    # lines of the signs: with the numbers that each version has, and compared with the numbers of the later one
    old, new = _lines(pairs.ref), _lines(pairs.score)
    names = dict(zip(old, _lines(replace(pairs.ref, bars=tuple(replace(x, number=n) for x, n in zip(pairs.ref.bars, pairs.ref_numbers))))))
    added, removed, differing = changed_lines(old, new, kinds) if "all" not in kinds else (set(new) - set(old), set(old) - set(new), set())
    full_old, full_new = _lines(a), _lines(b)
    gone = changed_lines(full_old, list(names.values()), kinds)[1]
    came = changed_lines(new, full_new, kinds)[0]
    return {"bars": [row for *_, row in sorted(at, key=lambda x: x[:3])],
            "marks_added": sorted(((set(added) | set(came)) & set(full_new)) - _in_force(full_old)),
            "marks_removed": sorted((({names[x] for x in removed} | set(gone)) & set(full_old)) - _in_force(full_new)),
            "bars_added": _spans(b, pairs.score_alone), "bars_removed": _spans(a, pairs.ref_alone),
            "not_compared": besides(in_voices | differing, kinds) if "all" not in kinds else []}


def changes(a: Score, b: Score, kinds: tuple[str, ...] = ("all",)) -> dict:
    """What changed from a to b, before and after. When bars came or went, the bars that are equal show where the others belong, if that
    explains the difference with fewer bars."""
    out = _same_bars(a, b, kinds)
    if len(a.bars) != len(b.bars) and (pairs := pair_bars(b, a, *bar_keys(b, a))):
        paired = _with_pairs(a, b, kinds, pairs)
        if len(paired["bars"]) <= len(out["bars"]):
            out = paired
    return {**out, "same": not (out["bars"] or out["marks_added"] or out["marks_removed"])}
