"""regroup: rewrite how durations are notated so that the meter shows.

What sounds does not change: only how notes and rests are cut into tied pieces. In each bar of
each voice in the range, notes tied to the same pitches within the bar are first joined into one
length, then cut again along the bar's metric levels:

- the bar divides into its beats; in 4/4, 12/8 and other bars of four beats it divides first into
  halves, so that the middle of the bar shows; compound meters (6/8, 9/8, 12/8, 6/4 …) have
  dotted beats of three units; a beat divides into halves (simple) or three units (compound),
  and so on down;
- a note or rest that starts where a level starts is written as one value when it can be
  (a dotted half on beat 1 of 4/4; a quarter on the first eighth of 6/8), and so is one that
  starts on a part of a level and lasts to its end (a half on beat 2 of 3/4, a half on beat 3
  of 4/4; but not a dotted half on beat 2 of 4/4, which hides the middle of the bar);
- inside a beat, any value that can be written stays one value (eighth-quarter in 6/8);
- anything else is cut where it crosses the next boundary of the level it starts in.

Bars with tuplets (and runs too short to cut), grace notes between tied pieces, ties into another voice, and pieces that
carry their own marks, lyrics, courtesy accidentals, slur or hairpin ends or dynamics are kept as
they are: joining them would lose what is written on them.
"""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ..score.model import Event, Score
from ..score.notation import notate, ratio, split
from ..score.pitch import Meter

Q = Fraction


def levels(meter: Meter) -> tuple[list[Q], Q]:
    """The lengths of the metric levels, bar first, in quarters, and the beat's length."""
    unit = Q(4, meter.denominator)
    compound = meter.numerator % 3 == 0 and meter.numerator > 3
    beat = meter.pulse
    beats = meter.length / beat
    out = [meter.length]
    if beats == 4:
        out.append(2 * beat)
    if beats > 1:
        out.append(beat)
    if compound:
        out.append(unit)
    sub = out[-1]
    while sub > Q(1, 32):
        sub /= 2
        out.append(sub)
    return out, beat


def pieces(s: Q, e: Q, a: Q, k: int, lv: list[Q], beat: Q) -> list[Q]:
    """The lengths [s, e) is written in, inside the node [a, a + lv[k])."""
    d = e - s
    if notate(d) and (s == a or lv[k] <= beat):
        return [d]
    if k + 1 >= len(lv):
        return split(d)
    step = lv[k + 1]
    if notate(d) and (s - a) % step == 0 and e == a + lv[k]:
        return [d]                    # from one of its parts to its end: a half on beat 2 of 3/4
    c = (s - a) // step
    child = a + c * step
    bound = child + step
    if e <= bound:
        return pieces(s, e, child, k + 1, lv, beat)
    return pieces(s, bound, child, k + 1, lv, beat) + pieces(bound, e, a, k, lv, beat)


def _joinable(x: Event, y: Event, fixed: set[Q]) -> bool:
    """Whether y continues x as one held note (or rest) that only the notation cut."""
    if x.grace or y.grace or x.end != y.onset or x.whole_bar or y.whole_bar or y.marks or y.lyrics:
        return False
    if y.onset in fixed or x.hidden != y.hidden:
        return False
    if x.is_rest or y.is_rest:
        return x.is_rest and y.is_rest
    if [h.pitch for h in x.heads] != [h.pitch for h in y.heads]:
        return False
    if x.look != y.look or [h.look for h in x.heads] != [h.look for h in y.heads]:
        return False
    if y.kept or any(h.kept or h.courtesy or h.fingering or h.velocity or h.notehead != xh.notehead for h, xh in zip(y.heads, x.heads)):
        return False
    return all(h.tie and not h.tie_staff and not h.tie_voice for h in x.heads)


def regroup(score: Score, sel) -> tuple[Score, list[int]]:
    """Regroup the lanes and bars of a selection. Returns the score and the numbers of the bars
    left as they were (tuplets)."""
    skipped: set[int] = set()
    for pid in dict.fromkeys(p for p, _, _ in sel.lanes):
        part = score.part(pid)
        fixed = ({x.start for x in part.spans} | {x.end for x in part.spans} | {d.at for d in part.directions})
        events = list(part.events)
        new_events: list[Event] = []
        drop: set[str] = set()
        for _, staff, voice in [x for x in sel.lanes if x[0] == pid]:
            lane = [e for e in events if (e.staff, e.voice) == (staff, voice)]
            for i in range(sel.first, sel.last + 1):
                bar = score.bars[i]
                inside = [e for e in lane if bar.start <= e.onset < bar.start + bar.length]
                if not inside:
                    continue
                if any(ratio(score.quarters(e.duration)) != (1, 1) for e in inside if not e.grace) or any(
                        (t.staff, t.voice) == (staff, voice) and bar.start <= t.start < bar.start + bar.length
                        for t in part.tuplets):
                    skipped.add(bar.number)
                    continue
                meter = score.meter_at(i)
                lv, beat = levels(meter)
                full = score.ticks(meter.length)
                grid = bar.start + bar.length - full if i == 0 and bar.length < full else bar.start
                # join held notes, then cut them again
                runs: list[list[Event]] = []
                for e in inside:
                    if runs and _joinable(runs[-1][-1], e, fixed):
                        runs[-1].append(e)
                    else:
                        runs.append([e])
                for run in runs:
                    first, last = run[0], run[-1]
                    if first.grace or first.whole_bar:
                        continue
                    s, e = first.onset, last.end
                    try:
                        lengths = [score.ticks(x) for x in pieces(score.quarters(s - grid), score.quarters(e - grid),
                                                                  Q(0), 0, lv, beat)]
                    except ValueError:    # a value too short to cut (below a 128th): left as it is
                        skipped.add(bar.number)
                        continue
                    if lengths == [x.duration for x in run]:
                        continue
                    drop.update(x.id for x in run)
                    t = s
                    for k, d in enumerate(lengths):
                        final = k == len(lengths) - 1
                        if k == 0:
                            eid, hids = first.id, [h.id for h in first.heads]
                        else:
                            score, (eid,) = score.new_ids("r" if first.is_rest else "e")
                            score, hids = score.new_ids("n", len(first.heads))
                        heads = tuple(
                            replace(h, id=hid, courtesy=h.courtesy if k == 0 else "",
                                    fingering=h.fingering if k == 0 else "",
                                    velocity=h.velocity if k == 0 else 0,
                                    tie=lh.tie if final else True,
                                    tie_staff=lh.tie_staff if final else 0, tie_voice=lh.tie_voice if final else 0)
                            for h, lh, hid in zip(first.heads, last.heads, hids))
                        new_events.append(replace(first, id=eid, onset=t, duration=d, heads=heads,
                                                  marks=first.marks if k == 0 else (),
                                                  kept=first.kept if k == 0 else (),
                                                  look=first.look if k == 0 else tuple(row for row in first.look if row[0] == "stem"),
                                                  lyrics=first.lyrics if k == 0 else ()))
                        t += d
        if drop or new_events:
            kept = [e for e in events if e.id not in drop] + new_events
            from .primitives import set_events
            score = set_events(score, score.part(pid), kept)
    return score, sorted(skipped)
