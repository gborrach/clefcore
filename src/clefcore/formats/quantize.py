"""Quantisation of performed MIDI: notes played against a beat, with onsets and lengths that miss
the grid by a few milliseconds, become notated values.

The file's own beat is taken as the beat (ticks per quarter, tempo map): a performance recorded
to a click, or exported from a sequencer, keeps it. A free performance needs beat tracking
first, which is the job of a transcription program, not of this module.

Onsets of the two hands closer than 3/5 of a step are one event (the hands of a chord rarely
start together).
Each beat chooses its grid: the binary grid (sixteenths by default) or a triplet grid, the one
that fits its onsets best, with triplets chosen only when they fit clearly better. Then:
- ends snap to the grid of their own beat, and a note keeps at least one step;
- notes that start together in one hand end together when their ends are within a beat;
- an end that overlaps the next onset of its hand a little (legato) is cut there, and a gap
  before the next onset no longer than the note nor than a beat (a detached note) is closed,
  so that voices stay few and rests mean something;
- equal pitches never overlap.
Pure functions on (start, end, pitch, velocity) in quarters.
"""
from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from math import floor

Q = Fraction


NOTATED_GRIDS = (48, 20, 28)    # per quarter: 64ths and triplet 32nds; quintuplet and septuplet 16ths


def on_notated_grid(x: Q) -> bool:
    return any((x * g).denominator == 1 for g in NOTATED_GRIDS)


def exact(x: Q, tolerance: Q) -> Q:
    """x moved to the nearest point of the notated grids, if one is within the tolerance (one
    tick: exporters round triplets to whole ticks)."""
    if on_notated_grid(x):
        return x
    best = min((Q(round(x * g), g) for g in NOTATED_GRIDS), key=lambda y: abs(y - x))
    return best if abs(best - x) <= tolerance else x


def looks_performed(onsets_ticks: list[int], tpq: int) -> tuple[bool, float]:
    """Whether onsets miss the fine grids of notated music, and the share that misses them.
    Notation programs export exact ticks; players do not. A file of very few ticks per quarter
    (48 or less) lands on these grids anyway: quantise it with an explicit grid."""
    if not onsets_ticks:
        return False, 0.0
    off = sum(1 for t in onsets_ticks if not on_notated_grid(Q(t, tpq)))
    share = off / len(onsets_ticks)
    return share > 0.1, share


def _grids(step: Q) -> tuple[Q, Q, Q]:
    """Binary step and the two triplet steps around it: for sixteenths, triplet eighths and
    triplet sixteenths."""
    return step, step * 4 / 3, step * 2 / 3


EARLY = Q(1, 8)       # an onset this much (of a beat) before a beat belongs to that beat


def _beat(x: Q, beat: Q) -> int:
    return floor(x / beat + EARLY)


def beat_grids(onsets: list[Q], step: Q, beat: Q = Q(1)) -> dict[int, Q]:
    """The grid of each beat that holds onsets: beat index -> step. A beat with two onsets or
    more takes the grid with the least squared miss plus a cost for its rarity: nothing for the
    binary grid, a little for triplets of the binary step's double (triplet eighths, for
    sixteenths), more for the fine triplets. A triplet grid must also put an onset on a point
    that the binary grid lacks."""
    by_beat: dict[int, list[Q]] = defaultdict(list)
    for x in onsets:
        by_beat[_beat(x, beat)].append(x)
    chosen = {}
    binary, coarse, fine = _grids(step)
    costs = ((binary, Q(0)), (coarse, step * step / 32), (fine, step * step * 3 / 32))
    for k, xs in by_beat.items():
        w = k * beat
        best, best_cost = binary, None
        for g, rarity in costs if len(xs) >= 2 else costs[:1]:
            if g is not binary and (beat / g).denominator != 1:
                continue                         # a triplet grid must fit the beat (not with a grid of quarters)
            snapped = [round((x - w) / g) * g for x in xs]
            if g is not binary and all((y / binary).denominator == 1 for y in snapped):
                continue
            cost = sum((x - w - y) ** 2 for x, y in zip(xs, snapped)) + rarity
            if best_cost is None or cost < best_cost:
                best, best_cost = g, cost
        chosen[k] = best
    return chosen


def _snap(x: Q, grids: dict[int, Q], step: Q, beat: Q) -> Q:
    k = _beat(x, beat)
    g = grids.get(k, step)
    w = k * beat
    return w + round((x - w) / g) * g


def quantise(notes: list[tuple[Q, Q, int, int]], step: Q = Q(1, 4), split_at: int | None = None,
             beat: Q = Q(1), ends_only: bool = False, barlines: list[Q] = ()) -> list[tuple[Q, Q, int, int]]:
    """Notes (start, end, pitch, velocity) in quarters, quantised as the module says. `step` is
    the binary grid in quarters (1/4: sixteenths); `split_at` splits the hands of a keyboard
    (notes at or above it are the right hand) for the legato and chord rules; `barlines` (bar
    starts) let the last note of a hand in a bar reach the bar line as it would the next note. With `ends_only`
    (notated MIDI whose exporter shortened some notes, by a few ticks or to play them detached)
    onsets stay, and only the ends that are off the notated grids, that give a length that is
    neither plain, nor in a triplet, nor on the grid of 64ths (tied values), that miss the
    triplets of a beat in triplets, or that run a little into the next note of the hand, are
    quantised; the other notes are left exactly as they are."""
    if not notes:
        return []
    from bisect import bisect_right
    # a left-hand onset closer than 3/5 of a step to a right-hand onset is the same event (the
    # hands of a chord rarely start together): both move to their middle
    together: dict[tuple[Q, int], Q] = {}
    if split_at is not None and not ends_only:
        right = sorted({n[0] for n in notes if n[2] >= split_at})
        for x in sorted({n[0] for n in notes if n[2] < split_at}):
            k = bisect_right(right, x)
            near = min(right[max(0, k - 1):k + 1], key=lambda y: abs(y - x), default=None)
            if near is not None and near != x and abs(near - x) <= step * Q(3, 5):
                together[(x, 1)] = together[(near, 0)] = (x + near) / 2
    hand_of = (lambda p: 0 if split_at is None or p >= split_at else 1)  # noqa: E731

    def onset(s, p):
        return together.get((s, hand_of(p)), s)
    grids = beat_grids([onset(n[0], n[2]) for n in notes], step, beat)
    out = []
    from ..score.notation import plain
    hand_starts = defaultdict(set)
    for s, _, p, _ in notes:
        hand_starts[hand_of(p)].add(s)
    hand_starts = {h: sorted(xs) for h, xs in hand_starts.items()}

    def overlaps_a_little(s, e, p):              # a legato end, a few ticks into the next note
        xs = hand_starts[hand_of(p)]
        k = bisect_right(xs, s)
        return k < len(xs) and xs[k] < e and e - xs[k] <= min((e - s) / 4, step)
    for s, e, p, v in notes:
        g = grids.get(_beat(s, beat), step)
        in_triplets = g != step and (e / g).denominator != 1      # an end off the triplets of its beat
        written = plain(e - s) or plain((e - s) * Q(3, 2)) or (e * 16).denominator == 1   # 64ths: tied values
        if ends_only and on_notated_grid(e) and written and not in_triplets and not overlaps_a_little(s, e, p):
            out.append([s, e, p, v, False])
            continue
        a = s if ends_only else _snap(onset(s, p), grids, step, beat)
        b = _snap(e, grids, step, beat)
        if b <= a:
            b = a + grids.get(_beat(a, beat), step)
            if ends_only:
                b = min(b, a + step) if on_notated_grid(a + step) else b
        out.append([a, b, p, v, True])
    hands: dict[int, list[list]] = defaultdict(list)
    for n in out:
        hands[hand_of(n[2])].append(n)
    for hand in hands.values():
        hand.sort(key=lambda n: (n[0], n[2]))
        # chords: notes that start together end together when their ends are close
        by_start: dict[Q, list[list]] = defaultdict(list)
        for n in hand:
            by_start[n[0]].append(n)
        for group in by_start.values():
            ends = [n[1] for n in group]
            if len(group) > 1 and max(ends) - min(ends) <= beat and any(n[4] for n in group):
                exact = [n[1] for n in group if not n[4]]
                target = max(exact) if exact else max(ends)
                for n in group:
                    if n[4]:
                        n[1] = target
        starts = sorted(by_start)
        for n in hand:
            if not n[4]:
                continue
            j = bisect_right(starts, n[0])
            k = bisect_right(barlines, n[0])                     # the bar line after the start
            line = barlines[k] if k < len(barlines) else None
            if j < len(starts) and (line is None or starts[j] <= line):
                nxt = starts[j]
            elif line is not None:
                nxt = line
            else:
                continue
            length = n[1] - n[0]
            if n[1] > nxt and n[1] - nxt <= min(beat / 2, length / 2):
                n[1] = nxt                                   # legato overlap
            elif n[1] < nxt and nxt - n[1] <= min(beat, length):
                n[1] = nxt                                   # a detached note is written to the next one
    # equal pitches never overlap
    by_pitch: dict[int, list[list]] = defaultdict(list)
    for n in out:
        by_pitch[n[2]].append(n)
    keep = []
    for same in by_pitch.values():
        same.sort(key=lambda n: n[0])
        for a, b in zip(same, same[1:]):
            if b[0] < a[1]:
                a[1] = b[0]
        keep += [n for n in same if n[1] > n[0]]
    # one note per pitch and start
    seen, result = set(), []
    for n in sorted(keep, key=lambda n: (n[0], n[2], -n[1])):
        if (n[0], n[2]) not in seen:
            seen.add((n[0], n[2]))
            result.append((n[0], n[1], n[2], n[3]))
    return result


def snap_times(times: list[Q], onsets: list[Q], step: Q = Q(1, 4), beat: Q = Q(1)) -> list[Q]:
    """Other times (pedal changes) on the grids chosen for these onsets."""
    grids = beat_grids(onsets, step, beat)
    return [_snap(t, grids, step, beat) for t in times]


DYNAMIC_LEVELS = ((40, "pp"), (56, "p"), (72, "mp"), (88, "mf"), (104, "f"), (128, "ff"))


def dynamic_of(velocity: float) -> str:
    return next(name for top, name in DYNAMIC_LEVELS if velocity < top)
