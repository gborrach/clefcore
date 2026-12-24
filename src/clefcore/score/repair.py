"""Targeted repairs for score diagnostics: named problems and the changes that fix them.

These diagnostics are named and repairable:
- open-tie: a tie that does not reach the same pitch in the next chord; the repair drops the tie.
- empty-voice: a voice that leaves a gap or an empty bar; the repair fills it with rests.
- overlapping-mark: shorten a hairpin at the next hairpin in the same lane.
- repeat-start: an end repeat with no start sign after an earlier repeat; the repair adds the sign
  where the repeat goes back to, so that every program plays the same bars.
- overlap: an event that runs past the next one; the repair trims it to end where the next begins.
- loose-mark: a line without a note at one of its ends, or a sign or a line outside the score or its staves; the
  repair removes it.
- double-note: a chord that holds one pitch twice; the repair keeps one, with the ties and signs of both.
- repeated-sign: a meter, key, tempo, clef or instrument change equal to the one in force, printed or not; the repair
  takes the sign out. An edition may print one on purpose, so it is made only when it is asked for.

What else `check` reports has no repair, because more than one correction is possible: a length that cannot be
written, an incomplete tuplet, endings that overlap, a note out of the range of its instrument.

Repairs are optional and previewable: `find` lists each with the affected note and the proposed
change, and `apply` makes the selected ones and nothing else.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace

from .change import broken_ties, change_events, fill_rests, untie
from .model import NOTE_SPAN_NAMES, Head, Score, event_id, id_text, span_order
from .notation import notate
from . import signs
from .pitch import MusicError
from .unfold import missing_starts
from .validate import lane_name


OPEN_TIE = "open-tie"
EMPTY_VOICE = "empty-voice"
OVERLAP = "overlap"
MARK = "overlapping-mark"
REPEAT = "repeat-start"
LOOSE = "loose-mark"
DOUBLE = "double-note"
SIGN = "repeated-sign"
CODES = (OPEN_TIE, EMPTY_VOICE, OVERLAP, MARK, REPEAT, LOOSE, DOUBLE, SIGN)
ON_REQUEST = (SIGN,)                 # not a mistake: found and repaired only when named


@dataclass(frozen=True, slots=True)
class Repair:
    """A named diagnostic and the change that repairs it."""
    code: str        # one of CODES
    where: str       # e.g. "piano.R1 b4"
    problem: str     # what is wrong
    fix: str         # the proposed change


@dataclass(frozen=True, slots=True)
class _Plan:
    """A Repair plus the data needed to apply it."""
    repair: Repair
    pid: str = ""
    eid: int = 0
    staff: int = 0
    voice: int = 0
    first: int = 0
    last: int = 0
    duration: int = 0
    span_index: int = 0


def find(score: Score, codes: tuple[str, ...] = ()) -> list[Repair]:
    """The named diagnostics that have a proposed repair, in score order. Without `codes`, those that are mistakes."""
    return [p.repair for p in _plans(score) if (p.repair.code in codes if codes else p.repair.code not in ON_REQUEST)]


def apply(score: Score, codes: tuple[str, ...] | None = None) -> Score:
    """Repair the selected diagnostics (None: all that are mistakes) and return the new score."""
    plans = [p for p in _plans(score) if (p.repair.code in codes if codes else p.repair.code not in ON_REQUEST)]
    if not plans:
        return score
    # open ties: drop every tie that does not reach, once per part
    for pid in dict.fromkeys(p.pid for p in plans if p.repair.code == OPEN_TIE):
        broken = broken_ties(score.part(pid), score.end)
        if broken:
            score = untie(score, pid, broken)

    # empty voices: fill the gaps with rests
    for p in plans:
        if p.repair.code == EMPTY_VOICE:
            score = fill_rests(score, p.pid, p.staff, p.voice, p.first, p.last)

    # overlaps: trim the event that runs past the next, one rebuild per part
    by_part = defaultdict(dict)
    for p in plans:
        if p.repair.code == OVERLAP:
            e = _event(score, p.pid, p.eid)
            if e is not None:
                by_part[p.pid][e.id] = replace(e, duration=p.duration)
    for pid, changes in by_part.items():
        score = change_events(score, pid, changes)
    ends = defaultdict(dict)
    for plan in plans:
        if plan.repair.code == MARK:
            ends[plan.pid][plan.span_index] = plan.last
    for pid, changes in ends.items():
        part = score.part(pid)
        spans = tuple(replace(span, end=changes[i]) if i in changes else span
                      for i, span in enumerate(part.spans))
        score = score.with_part(replace(part, spans=tuple(sorted(spans, key=span_order))))
    for pid in dict.fromkeys(p.pid for p in plans if p.repair.code == DOUBLE):
        score = change_events(score, pid, {e.id: replace(e, heads=_single(e.heads)) for e in score.part(pid).events
                                           if len(_single(e.heads)) != len(e.heads)})
    for pid in dict.fromkeys(p.pid for p in plans if p.repair.code == LOOSE):
        part, gone = score.part(pid), {p.eid for p in plans if p.repair.code == LOOSE and p.pid == pid}
        score = score.with_part(replace(part, spans=tuple(s for s in part.spans if s.id not in gone),
                                        directions=tuple(d for d in part.directions if d.id not in gone)))
    if any(p.repair.code == SIGN for p in plans):
        score = signs.leave_out(score, signs.repeated(score))
    starts = {p.first for p in plans if p.repair.code == REPEAT}
    if starts:
        score = score.derive(bars=tuple(replace(b, repeat_start=True) if i in starts else b
                                        for i, b in enumerate(score.bars)))
    return score


def _plans(score: Score) -> list[_Plan]:
    out: list[_Plan] = []
    out.extend(_open_tie_plans(score))
    out.extend(_empty_voice_plans(score))
    out.extend(_overlap_plans(score))
    out.extend(_mark_plans(score))
    out.extend(_repeat_plans(score))
    out.extend(_loose_plans(score))
    out.extend(_double_plans(score))
    out.extend(_sign_plans(score))
    return out


def _single(heads: tuple) -> tuple:
    """The heads of a chord with each sounding pitch once. The one that stays takes what only the others say, such as a
    tie or a fingering."""
    one: dict[int, Head] = {}
    for h in heads:
        a = one.setdefault(h.pitch.midi, h)
        if a is not h:
            said = {n: getattr(h, n) for n in ("courtesy", "notehead", "fingering", "velocity", "look", "kept")
                    if getattr(h, n) and not getattr(a, n)}
            if h.tie and not a.tie:
                said |= {"tie": True, "tie_staff": h.tie_staff, "tie_voice": h.tie_voice, "tie_open": h.tie_open}
            one[h.pitch.midi] = replace(a, tie_stop=a.tie_stop or h.tie_stop, **said)
    return tuple(one.values())


def _double_plans(score: Score) -> list[_Plan]:
    return [_Plan(Repair(DOUBLE, f"{lane_name(score, p.id, e.staff, e.voice)} b{score.bars[score.bar_of(e.onset)].number}",
                         "a chord holds the same pitch twice", "keep one, with the ties and signs of both"), pid=p.id, eid=e.id)
            for p in score.parts for e in p.events if len(e.heads) > 1 and len(_single(e.heads)) != len(e.heads)]


def _loose_plans(score: Score) -> list[_Plan]:
    out = []
    for p in score.parts:
        if not p.spans and not p.directions:
            continue
        notes = {(e.staff, e.voice, e.onset) for e in p.events if e.heads and not e.grace}
        graces = {(e.staff, e.voice, e.onset) for e in p.events if e.grace and e.grace != "after"}
        for s in p.spans:
            name = NOTE_SPAN_NAMES.get(s.kind, s.kind)
            inside = 1 <= s.staff <= p.staves and 0 <= s.start <= s.end <= score.end and (s.start < s.end or s.from_grace)
            if not inside:
                problem = f"the {name} has no length, or lies outside the score or its staves"
            elif s.kind in ("slur", "gliss", "slide", "trill", "tremolo") and not ((s.staff, s.voice, s.start) in (graces if s.from_grace else notes)
                                               and (*s.end_lane, s.end) in (graces if s.to_grace else notes)):
                problem = f"the {name} has no note at one of its ends"
            else:
                continue
            out.append(_Plan(Repair(LOOSE, f"{p.id} {id_text('s', s.id)}", problem, f"remove the {name}"), pid=p.id, eid=s.id))
        for d in p.directions:
            if not 1 <= d.staff <= p.staves or not 0 <= d.at <= score.end:
                out.append(_Plan(Repair(LOOSE, f"{p.id} {id_text('d', d.id)}", f"the {d.kind} lies outside the score or its staves",
                                        "remove it"), pid=p.id, eid=d.id))
    return out


def _sign_plans(score: Score) -> list[_Plan]:
    out = []
    for sign in signs.repeated(score):
        kind = "instrument change" if sign.kind == signs.INSTRUMENT else sign.kind
        bar = score.bars[sign.at if sign.kind in (signs.METER, signs.KEY) else score.bar_of(sign.at)]
        out.append(_Plan(Repair(SIGN, f"{sign.part + ' ' if sign.part else ''}b{bar.number}",
                                f"the {kind} says what is in force already", f"take out {signs.describe(score, sign)}")))
    return out


def _repeat_plans(score: Score) -> list[_Plan]:
    try:
        found = missing_starts(score)
    except MusicError:                                        # jumps with no place to go to
        return []
    return [_Plan(Repair(REPEAT, f"b{score.bars[end].number}",
                         f"the repeat has no start sign and goes back to b{score.bars[start].number}",
                         f"add a start sign at b{score.bars[start].number}"), first=start)
            for start, end in found]


def _open_tie_plans(score: Score) -> list[_Plan]:
    out = []
    for p in score.parts:
        for eid, pitch in broken_ties(p, score.end):
            e = _event(score, p.id, eid)
            if e is None:
                continue
            bar = score.bars[score.bar_of(e.onset)]
            lane = lane_name(score, p.id, e.staff, e.voice)
            out.append(_Plan(
                Repair(OPEN_TIE, f"{lane} b{bar.number}",
                       f"the tie on {pitch.name} does not reach the same pitch in the next chord",
                       f"drop the tie on {pitch.name}"),
                pid=p.id, eid=eid))
    return out


def _empty_voice_plans(score: Score) -> list[_Plan]:
    out = []
    for p in score.parts:
        for staff in range(1, p.staves + 1):
            for voice in range(1, 5):
                lane = [e for e in p.events if e.staff == staff and e.voice == voice and not e.grace]
                if voice > 1 and not lane:
                    continue                                  # an unused voice is left alone
                need = []
                for i, bar in enumerate(score.bars):
                    evs = sorted((e for e in lane if bar.start <= e.onset < bar.end), key=lambda e: e.onset)
                    if voice > 1 and not evs:
                        continue                              # only bars the voice touches are filled
                    t, fills = bar.start, False
                    for e in evs:
                        fills = fills or e.onset > t
                        t = max(t, e.end)
                    if t < bar.end:
                        fills = True
                    if fills:
                        need.append(i)
                if need:
                    lane_name_str = lane_name(score, p.id, staff, voice)
                    bars = _ranges([score.bars[i].number for i in need])
                    out.append(_Plan(
                        Repair(EMPTY_VOICE, f"{lane_name_str} b{bars}",
                               f"the voice does not fill bar{'' if len(need) == 1 else 's'} {bars}",
                               "fill the gaps with rests"),
                        pid=p.id, staff=staff, voice=voice, first=min(need), last=max(need)))
    return out


def _overlap_plans(score: Score) -> list[_Plan]:
    out = []
    for p in score.parts:
        lanes = defaultdict(list)
        for e in p.events:
            if not e.grace:
                lanes[(e.staff, e.voice)].append(e)
        for (staff, voice), evs in sorted(lanes.items()):
            evs.sort(key=lambda e: e.onset)
            for k, a in enumerate(evs):
                later = [b.onset for b in evs[k + 1:] if b.onset > a.onset]
                if not later or a.end <= min(later):
                    continue
                duration = min(later) - a.onset
                if duration <= 0 or notate(score.quarters(duration)) is None:
                    continue                                  # not writable as one note; left to the user
                bar = score.bars[score.bar_of(a.onset)]
                lane = lane_name(score, p.id, staff, voice)
                out.append(_Plan(
                    Repair(OVERLAP, f"{lane} b{bar.number}",
                           f"event {event_id(a)} runs past the next event",
                           f"shorten {event_id(a)} to end where the next event begins"),
                    pid=p.id, eid=a.id, duration=duration))
    return out


def _mark_plans(score: Score) -> list[_Plan]:
    """Only trim unambiguous hairpin transitions. Equal starts may represent separate readings."""
    out = []
    for part in score.parts:
        lanes = defaultdict(list)
        for index, span in enumerate(part.spans):
            if span.kind in ("cresc", "dim"):
                lanes[span.staff, span.voice].append((index, span))
        for lane, marks in lanes.items():
            marks.sort(key=lambda pair: pair[1].start)
            for k, (index, span) in enumerate(marks[:-1]):
                following = marks[k + 1][1]
                if k and marks[k - 1][1].start == span.start:
                    continue
                if not 0 <= span.start < following.start < span.end <= score.end:
                    continue
                bar = score.bars[score.bar_of(span.start)]
                where = f"{lane_name(score, part.id, *lane)} b{bar.number}"
                repair = Repair(MARK, where, f"{span.kind} {span.id} overlaps {following.kind} {following.id}",
                                f"end {span.kind} {span.id} at tick {following.start}")
                out.append(_Plan(repair, pid=part.id, span_index=index, last=following.start))
    return out


def _event(score: Score, pid: str, eid: int):
    return next((e for e in score.part(pid).events if e.id == eid), None)


def _ranges(numbers: list[int]) -> str:
    out, start = [], None
    for k, n in enumerate(numbers):
        if start is None:
            start = n
        if k + 1 == len(numbers) or numbers[k + 1] != n + 1:
            out.append(str(start) if start == n else f"{start}-{n}")
            start = None
    return ", ".join(out)