"""shift: move the music from a place on, to the right or to the left, through bars that stay where they are.

To the right, rests come in at the place; a note that sounds over it keeps its length. To the left, the music takes the place
of what stood just before: notes there go, one that starts there and lasts longer loses only that time, and one that started
earlier gives way where the next note comes. The bars keep their meters, keys, bar lines,
repeats, endings and rehearsal marks. What belongs to the notes goes with them: signs, lyrics, lines, tuplets, and the
dynamics, words and clefs of a staff all of whose voices move; instrument changes when the whole part moves, and tempo marks
when the whole score does. Notes that then cross a bar line are split and tied, and those that only the old bar line had cut
are joined."""
from __future__ import annotations

from dataclasses import replace

from ..score.change import fill_rests, set_events
from ..score.kept import KEPT, home
from ..score.model import NOTE_SPANS, NOTE_SPAN_NAMES, Event, Part, Score, main_at, span_order, tie_target
from ..score.notation import plain, split
from ..score.pitch import MusicError
from ..score.text import format_beat
from .cleftext import address_text, parse_address, parse_whole
from .edit import _lane_rests_hidden, _need, _set_bar_length, extend_bars, in_pieces, position, say
from .primitives import lanes as lanes_of
from .regroup import _joinable

USAGE = "shift ADDRESS right|left LENGTH, e.g. shift b5.3 right 1/4 or shift violin/b5 left 1/8"


class _Way:
    """Where a position goes. To the left, [low, at) is taken by the music that moves."""

    def __init__(self, at: int, delta: int):
        self.at, self.delta, self.low = at, delta, min(at, at + delta)

    def gone(self, x: int) -> bool:
        return self.low <= x < self.at

    def to(self, x: int) -> int:
        return x + self.delta if x >= self.at else min(x, self.low) if self.delta < 0 else x

    def end(self, x: int) -> int:
        """The end of what covers [start, x)."""
        return x if x == self.at and self.delta > 0 else self.to(x)

    def times(self, part: Part, lane: tuple[int, int], groups) -> dict[int, tuple[int, int] | None]:
        """Where each event of a voice then starts and ends, by its id; None for one that goes. A grace note goes with its note."""
        events = part.lane(*lane)
        comes = min((e.onset + self.delta for e in events if not e.grace and e.onset >= self.at and (
            e.heads or e.marks or e.look or e.kept or any(a <= e.onset < b for a, b in groups))), default=None)     # not a plain rest
        if self.delta < 0 and any(e.heads and not e.grace and self.low <= e.onset < self.at < e.end for e in events):
            comes = self.low
        out: dict[int, tuple[int, int] | None] = {}
        mains: dict[int, tuple[int, int] | None] = {}
        for e in events:
            if e.grace:
                continue
            if e.onset >= self.at:
                new = e.onset + self.delta, e.end + self.delta
            elif self.delta > 0 or e.end <= self.low:
                new = e.onset, e.end
            elif e.onset >= self.low:
                new = (self.low, e.end + self.delta) if e.end > self.at else None
            elif not e.heads:
                new = e.onset, self.to(e.end)
            else:
                new = e.onset, e.end if comes is None else min(e.end, comes)
            out[e.id] = mains[e.onset] = new
        for e in events:
            if e.grace:
                new = mains.get(e.onset, None if self.gone(e.onset) else (self.to(e.onset), 0))
                out[e.id] = new and (new[0], new[0])
        return out


def tuplet_groups(score: Score, part: Part, staff: int, voice: int) -> list[tuple[int, int]]:
    """The times of the tuplets of a voice: those written with a ratio, and each group that the lengths alone show."""
    groups = [(t.start, t.end) for t in part.tuplets if (t.staff, t.voice) == (staff, voice)]
    run = None
    for e in part.lane(staff, voice):
        if e.grace or e.whole_bar:
            continue
        if run is not None and run[1] != e.onset:
            groups.append(run)
            run = None
        if run is not None or plain(score.quarters(e.duration)) is None:
            run = (run[0] if run else e.onset, e.end)
            whole = score.quarters(run[1] - run[0]).denominator
            if not whole & (whole - 1):                       # the group is full
                groups.append(run)
                run = None
    return groups + ([run] if run else [])


def _place(score: Score, at: int) -> str:
    k = score.bar_of(min(at, score.end - 1))
    return f"b{score.bars[k].number}.{format_beat(score, k, at - score.bars[k].start)}"


def _check_tuplets(score: Score, part: Part, lane: tuple[int, int], way: _Way) -> list[tuple[int, int]]:
    groups = tuplet_groups(score, part, *lane)
    lines = [b.start for b in score.bars[1:]]
    for a, b in groups:
        where = address_text(score, part.id, lane[0], a, lane[1])
        if a < way.at < b or a < way.low < b:
            raise MusicError(f"the tuplet at {where} would be cut in two; shift from its start or its end, or write it again")
        if b <= way.low or way.gone(a):
            continue
        if any(way.to(a) < x < way.to(b) for x in lines):
            raise MusicError(f"the tuplet at {where} would cross a bar line; shift by another length, or write it again")
    return groups


def _on_bar_line(d) -> bool:
    return d.kind == KEPT and d.value.startswith("<barline")


def _needed(score: Score, moved: set, way: _Way, whole_staves: set) -> int:
    """How far the score must reach for the notes and signs that move."""
    ends = [0]
    for p in score.parts:
        ends += [e.end + way.delta for e in p.events if e.heads and not e.grace and e.onset >= way.at and (p.id, e.staff, e.voice) in moved]
        ends += [way.to(home(d)) + 1 for d in p.directions if (p.id, d.staff) in whole_staves and not _on_bar_line(d)]
    return max(ends)


def _with_room(score: Score, needed) -> Score:
    """Bars at the end for the music that moves there. The final bar line stays at the end."""
    k = len(score.bars) - 1
    if needed(score) <= score.end:
        return score
    full = score.ticks(score.meter_at(k).length)
    if score.bars[k].length < full:
        say(("last bar",), f"b{score.bars[k].number} was short and is now a full bar")
        score = _set_bar_length(score, k, full)
    count = max(0, -(-(needed(score) - score.end) // full))
    if not count:
        return score
    score = extend_bars(score, count)
    if score.bars[k].barline == "final" and not score.bars[k].repeat_end:
        bars = list(score.bars)
        bars[k], bars[-1] = replace(bars[k], barline="regular"), replace(bars[-1], barline="final")
        score = replace(score, bars=tuple(bars))
    say(("bars",), f"{count} bar{'s' if count > 1 else ''} added at the end")
    return score


def _without_ties(score: Score, part: Part, times: dict[int, tuple[int, int] | None]) -> Part:
    """The part without the ties that will not reach their note. `times`: of the events of the voices that move."""
    index, events, lost = main_at(part), [], []
    for e in part.events:
        if e.grace or not any(h.tie or h.tie_stop for h in e.heads):
            events.append(e)
            continue
        new, heads = times.get(e.id, (e.onset, e.end)), []
        for h in e.heads:
            if h.tie_stop and new != (e.onset, e.end):
                h = replace(h, tie_stop=False)
            if h.tie and new:
                b = tie_target(index, e, h)
                there = times.get(b.id, (b.onset, b.end)) if b is not None else (e.end, e.end) if h.tie_open else None
                if there is None or there[0] != new[1]:
                    h = replace(h, tie=False, tie_staff=0, tie_voice=0)
                    lost.append(_place(score, e.onset))
            heads.append(h)
        events.append(replace(e, heads=tuple(heads)))
    if lost:
        say(("ties", part.id), f"{part.id}: the tie at {', '.join(dict.fromkeys(lost))} is gone, because its next note no longer follows")
    return replace(part, events=tuple(events))


def _joined(score: Score, part: Part, lane: tuple[int, int], way: _Way, groups) -> dict[int, Event | None]:
    """The notes that only a bar line had cut, as one note where that line is no longer: event id -> its new value."""
    lines = {b.start for b in score.bars}
    fixed = {x for s in part.spans for x in (s.start, s.end)} | {d.at for d in part.directions if d.staff == lane[0]} | \
        {e.onset for e in part.events if e.grace and (e.staff, e.voice) == lane} | \
        {e.end for e in part.events for h in e.heads if h.tie and h.tie_lane(e) == lane != (e.staff, e.voice)}
    inside = lambda x: any(a <= x < b for a, b in groups)  # noqa: E731
    out: dict[int, Event | None] = {}
    before = None
    for e in part.lane(*lane):
        if e.grace:
            continue
        if before is not None and e.heads and before.heads and e.onset in lines and before.onset >= way.at and way.to(e.onset) not in lines \
                and not inside(before.onset) and not inside(e.onset) and _joinable(before, e, fixed):
            heads = tuple(replace(h, tie=x.tie, tie_staff=x.tie_staff, tie_voice=x.tie_voice) for h, x in zip(before.heads, e.heads))
            before = replace(before, duration=before.duration + e.duration, heads=heads)
            out[before.id], out[e.id] = before, None
        else:
            before = e
    return out


def _shift_lane(score: Score, pid: str, lane: tuple[int, int], way: _Way, times, groups) -> tuple[Score, dict[int, int], int]:
    """One voice. Returns the score, where the last tied piece of each split note starts, and how many notes went."""
    part = score.part(pid)
    lines = [b.start for b in score.bars[1:]]
    joined = _joined(score, part, lane, way, groups)
    in_group = lambda x: any(a <= x < b for a, b in groups)  # noqa: E731
    lane_hidden = _lane_rests_hidden(part, *lane, score.bars[score.bar_of(way.low)].start, score.end)
    events, hidden, later, lost, signs = [], [], {}, 0, []
    for e in part.events:
        if (e.staff, e.voice) != lane or e.onset < way.low and (e.grace or e.end <= way.low):
            events.append(e)
            continue
        there, cut = times[e.id], e.id in joined
        e = joined.get(e.id, e)
        if e is None:
            continue
        if e.heads or e.grace or in_group(e.onset):
            if there is None:
                lost += bool(e.heads) and not e.grace
                continue
            start, end = there[0], there[0] + e.duration if cut else there[1]
            new = replace(e, onset=start) if e.grace else replace(e, onset=start, duration=end - start)
            inner = [x for x in lines if new.onset < x < end]
            if e.grace or e.is_rest or not inner and not cut and new.duration == e.duration:
                events.append(new)
                continue
            try:
                edges = [new.onset, *inner, end]
                pieces = [score.ticks(v) for a, b in zip(edges, edges[1:]) for v in split(score.quarters(b - a))]
            except ValueError as exc:
                raise MusicError(str(exc)) from None
            score, tied = in_pieces(score, new, pieces)
            later[new.onset] = tied[-1].onset
            events += tied
            continue
        if there is None:
            continue
        start, stop = there
        if e.hidden and stop > start:
            hidden.append((start, stop))
        if not (e.marks or e.look or e.kept):
            continue
        k = score.bar_of(min(start, score.end - 1))                  # a rest with a sign, such as a fermata
        bar = score.bars[k]
        if stop <= bar.end and stop - start == e.duration and start < score.end and (not e.whole_bar or (start, stop) == (bar.start, bar.end)):
            events.append(replace(e, onset=start))
        elif e.marks or e.kept:
            signs.append(_place(score, e.onset))
    if signs:
        say(("rests", pid, lane), f"{pid}: the signs over the rest at {', '.join(signs)} are gone")
    old = {e.id for e in part.events}
    score = set_events(score, score.part(pid), events)
    first = score.bar_of(way.low)
    score = fill_rests(score, pid, *lane, first, len(score.bars) - 1, hidden=lane_hidden)
    hidden = [(a, b) for a, b in hidden if b > a]
    if hidden and not lane_hidden:
        spans = [list(hidden[0])]
        for a, b in sorted(hidden)[1:]:
            if a <= spans[-1][1]:
                spans[-1][1] = max(b, spans[-1][1])
            else:
                spans.append([a, b])
        part = score.part(pid)
        score = score.with_part(replace(part, events=tuple(
            replace(e, hidden=True) if e.is_rest and not e.hidden and e.id not in old and (e.staff, e.voice) == lane
            and any(a <= e.onset and e.end <= b for a, b in spans) else e for e in part.events)))
    return score, later, lost


def _rows(rows, way: _Way, end: int, key=lambda row: ()):
    """Changes that hold on until the next one. The one at the start of the score stays, and of those in the time that is
    taken the last one counts."""
    found = {}
    for at, *rest in sorted(rows, key=lambda row: row[0]):
        new = at if at == 0 else way.to(at)
        if new < end:
            found[new, key(rest)] = (new, *rest)
    return tuple(found[k] for k in sorted(found))


def _contents(score: Score, part: Part, index: int):
    bar = score.bars[index]
    return bar.length, [(e.staff, e.voice, e.onset - bar.start, e.duration, e.grace, [h.pitch for h in e.heads]) for e in part.events
                        if bar.start <= e.onset < bar.end and not (e.is_rest and e.hidden)]


def _same_as_before(score: Score, part: Part, first: int, count: int) -> bool:
    """Whether bars say what the same number of bars before them say, as a measure-repeat sign means."""
    return first >= count and all(_contents(score, part, k) == _contents(score, part, k - count) for k in range(first, first + count))


def cmd_shift(score: Score, args: list[str]) -> Score:
    _need(args, 3, USAGE)
    if len(args) != 3 or args[1] not in ("right", "left"):
        raise MusicError(f"usage: {USAGE}")
    a = parse_address(args[0])
    if a.pitch and not a.lane:
        raise MusicError("a whole voice moves, not one note of a chord; leave the pitch out")
    pid, staff, voice = a.part, a.lane.staff if a.lane else None, a.lane.voice if a.lane else None
    if pid is None and staff and len(score.parts) > 1:
        raise MusicError(f"name the part of that staff, e.g. shift {score.parts[0].id}.{args[0]} {args[1]} {args[2]}")
    at, length = position(score, a), score.ticks(parse_whole(args[2]))
    if length <= 0:
        raise MusicError("give a length above 0, e.g. 1/4")
    if args[1] == "left" and length > at:
        raise MusicError(f"there is only {score.quarters(at) / 4} before {args[0]}, less than {args[2]}")
    way = _Way(at, length if args[1] == "right" else -length)
    chosen = lanes_of(score, pid, staff, voice)
    moved = {(p.id, s, v) for p, s, v in chosen}
    if not any(e.heads and e.onset >= at and (p.id, e.staff, e.voice) in moved for p in score.parts for e in p.events):
        raise MusicError(f"no note of that music starts at {args[0]} or later, so nothing moves")
    if free := next((b.number for k, b in enumerate(score.bars) if b.end > way.low and score.meter_at(k).free), None):
        raise MusicError(f"b{free} has no meter, so its length follows its notes; there `insert notes`, or `delete` and `set length` with "
                         "--shift, move them")
    # a staff moves as a whole when no other voice has notes on it from there on; so do a part and the score
    others = {(p.id, e.staff) for p in score.parts for e in p.events if e.heads and e.end > way.low and (p.id, e.staff, e.voice) not in moved}
    staves = {(p, s) for p, s, _ in moved} - others
    full_parts = {p.id for p in score.parts if all((p.id, s) in staves for s in range(1, p.staves + 1))}
    score = _with_room(score, lambda x: _needed(x, moved, way, staves))
    lost, repeats = 0, {}
    for p in score.parts:
        mine = sorted((s, v) for q, s, v in moved if q == p.id)
        if not mine:
            continue
        repeats[p.id] = [(k, n) for k, n in p.repeats if _same_as_before(score, p, k, n)]
        groups = {lane: _check_tuplets(score, p, lane, way) for lane in mine}
        times = {k: x for lane in mine for k, x in way.times(p, lane, groups[lane]).items()}
        starts = {(e.staff, e.voice, e.onset): x and x[0] for e in p.events if not e.grace and e.id in times for x in [times[e.id]]}
        moves = lambda s, v, own=set(mine): (s, v) in own  # noqa: E731
        score = score.with_part(_without_ties(score, p, times))
        later = {}
        for lane in mine:
            score, pieces, n = _shift_lane(score, p.id, lane, way, times, groups[lane])
            later.update({(*lane, x): y for x, y in pieces.items()})
            lost += n
        score = _shift_signs(score, p, moves, starts, way, {s for q, s in staves if q == p.id}, p.id in full_parts, later)
    if len(full_parts) == len(score.parts):
        rows = _rows([(t.at, t) for t in score.tempos], way, score.end)
        score = replace(score, tempos=tuple(replace(t, at=at) for at, t in rows))
    parts = []
    for p in score.parts:
        keep = tuple((k, n) for k, n in p.repeats if (k, n) not in repeats.get(p.id, ()) or _same_as_before(score, p, k, n))
        if len(keep) < len(p.repeats):
            say(("repeat signs", p.id), f"{p.id}: a measure-repeat sign is gone, because its bar no longer says what the bar before says")
        parts.append(replace(p, repeats=keep) if len(keep) < len(p.repeats) else p)
    if lost:
        say(("lost",), f"{lost} note{'s' if lost > 1 else ''} or chord{'s' if lost > 1 else ''} before {args[0]} gave way")
    return replace(score, parts=tuple(parts))


def _shift_signs(score: Score, before: Part, moves, starts, way: _Way, staves: set[int], whole: bool, later: dict) -> Score:
    """The lines, directions, tuplets, clefs and changes of a part whose voices have moved."""
    part, spans = score.part(before.id), []

    def note(lane: tuple[int, int], x: int) -> int | None:
        """Where the note of a voice goes that starts at a place; None when it goes away."""
        return starts.get((*lane, x), None if way.gone(x) else way.to(x)) if moves(*lane) else x
    for s in before.spans:
        if s.kind in NOTE_SPANS:
            first, last = note((s.staff, s.voice), s.start), note(s.end_lane, s.end)
            if first is None or last is None or last < first or last == first and s.end > s.start:
                continue
            new = replace(s, start=first, end=last)
            in_pieces = (s.staff, s.voice, first) in later or (*s.end_lane, last) in later
            if new == s and not in_pieces:
                spans.append(s)                                 # where it was
                continue
            if s.kind in ("beam", "tremolo") and (new.end - new.start != s.end - s.start or (
                    in_pieces if s.kind == "tremolo" else score.bar_of(new.start) != score.bar_of(new.end))):
                if s.kind == "tremolo":
                    say(("tremolo", s.id), f"{part.id}: the {NOTE_SPAN_NAMES[s.kind]} at {_place(score, new.start)} is gone, because its notes are apart")
                continue
            if s.kind in ("gliss", "slide"):                      # they leave the last piece
                new = replace(new, start=later.get((s.staff, s.voice, new.start), new.start))
        elif s.staff in staves:
            new = replace(s, start=way.to(s.start), end=min(way.end(s.end), score.end))
            if new.end <= new.start:
                continue
        else:
            new = s
        spans.append(new)
    directions, stay = [], set()
    over: list[str] = []
    in_force = {}                                                # the last dynamic of the time that is taken holds for what comes
    for d in before.directions:
        if d.kind == "dynamic" and way.low <= d.at <= way.at and way.delta < 0:
            in_force[d.staff] = d
    for d in before.directions:
        at = home(d)
        if d.staff in staves and not _on_bar_line(d):
            if way.gone(at) and in_force.get(d.staff) is not d:
                over.append(f"{d.value} at {_place(score, at)}")
                continue
            d = replace(d, at=d.at + way.to(at) - at)
        elif at >= way.low and any(moves(d.staff, v) for v in range(1, 5)) and d.staff not in staves:
            stay.add(d.staff)
        directions.append(d)
    if over:
        say(("over", part.id), f"{part.id}: {', '.join(over)} went with the time that was taken")
    for staff in sorted(stay):
        say(("stay", part.id, staff), f"the signs over staff {staff} of {part.id} stay where they are: another voice has notes there")
    part = replace(
        part, spans=tuple(sorted(spans, key=span_order)), directions=tuple(sorted(directions, key=lambda d: (d.at, d.staff, d.id))),
        tuplets=tuple(replace(t, start=way.to(t.start), end=way.end(t.end)) if moves(t.staff, t.voice) else t for t in before.tuplets
                      if not (moves(t.staff, t.voice) and way.gone(t.start))),
        clefs=tuple(sorted((*(c for c in before.clefs if c[1] not in staves),
                            *_rows([c for c in before.clefs if c[1] in staves], way, score.end, lambda rest: rest[0])))))
    if whole:
        part = replace(part, **{name: _rows(getattr(part, name), way, score.end) for name in ("changes", "transpositions", "sounds")})
    return set_events(score, part, part.events)
