"""The edit language.

Each command is one line, e.g. `dyn b1.1 p` or `write b5 | R1: 1 E5 1/4; ...`. A batch is
applied in order and validated as a whole: it is accepted completely or not at all.
"""
from __future__ import annotations

import re
import shlex
from bisect import bisect_right
from contextvars import ContextVar
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import partial
from itertools import accumulate

from ..score.change import (change_events, fill_rests, prune_tuplets as _prune_tuplets, rest_pieces,
                            set_events as _set_events, splice_lane)
from ..score.harmony import parse_figures, read_symbol
from ..score.instruments import TABLE as INSTRUMENTS
from ..score.model import WRITTEN_ON, BOWINGS, TEMPO_LINES, WORD_LINES, BARLINES, BREATHS, CAESURAS, Resolution, follow_tempos, rescale, same_grid, span_order, DYNAMICS, GRACES, GROUP_SYMBOLS, JUMPS, MARKERS, META_FIELDS, NOTE_SPANS, NOTEHEADS, OCTAVE_LINES, REST_MARKS, ordered_marks, Bar, Group, Jump, Lyric, Movement, Volta, Direction, Event, Head, Part, Score, Span, Tempo, LONGEST_MARK, mark_number, Tuplet, make_part, sorted_events, tidy_keys, tidy_part
from ..score.notation import chain, depth, explicit, lane_groups, nesting, notate, plain, split, unit
from ..score.pitch import CLEFS, MusicError, parse_clef, parse_interval, parse_key, parse_meter, parse_pitch
from ..score.kept import KEPT, has_kept, home, settle
from ..score.look import (ACCIDENTALS, ORNAMENT_ACCIDENTALS, BRACKETS, FONTS, FRAMES, HEAD_SIDES, LINED_SPANS, LINES, PEDALS, SIDED_MARKS, SIDED_SPANS, SIDES, CROSS, SIZES, STEMS, TUPLET_NOTES,
                          TUPLET_NUMBERS, WORDED, choose, chosen, colour, usual_side)
from ..score.sound import usual_velocity
from ..score.signs import KEY, METER, Sign, Tidy, leave_out
from ..score.text import format_whole, fraction
from .cleftext import (Address, Item, Lane, MARK_ALIASES, address_text, beat_offset, parse_address, parse_lane,
                     parse_line, parse_range, parse_stretch, parse_whole, unknown_mark)
from .limits import Limit, first_outside, outside
from .compact import expand, is_compact, parse_compact, parse_sequence
from .failures import Failure, may_follow
from ..score.validate import Issue, errors, validate

Q = Fraction
MAX_BARS = 10000
MAX_ENDINGS = 99                   # the highest number of a volta
TEMPOS = (1, 10000)                # beats a minute
SAID: ContextVar = ContextVar("said", default=None)        # what the commands of a batch have to say, by subject
MOVED: ContextVar = ContextVar("moved", default=None)      # where the command that runs took the signs, when it says so


class EditError(MusicError):
    """Command `index` (from 1) failed; with `invalid`, every command ran but the result breaks a rule of
    the score, `index` is the command that broke it when one did, and `problems` lists them all."""

    def __init__(self, message: str, index: int | None = None, command: str = "", suggestion: str = "",
                 invalid: bool = False, problems: list[str] | None = None, failures: list[Failure] | None = None):
        super().__init__(message)
        self.failures = failures or []                   # every command that failed, this one first
        self.index, self.command, self.suggestion = index, command, suggestion
        self.invalid, self.problems = invalid, problems or []


@dataclass
class BatchResult:
    score: Score
    changed: bool
    bars: list[int]
    warnings: list[Issue]
    records: list[dict]
    clipboard: dict | None = None
    dropped: tuple[str, ...] = ()    # what the batch took from the elements that Clefcore keeps without understanding them
    left_out: tuple[str, ...] = ()   # signs that the batch made say what is in force already
    notes: tuple[str, ...] = ()      # what the commands say: where a voice goes on, the notes that gave way


def say(subject, text: str) -> None:
    """What a command tells about its result; a later word about the same subject takes its place."""
    said = SAID.get()
    if said is not None:
        said.pop(subject, None)
        said[subject] = text


# ---- helpers ---------------------------------------------------------------------------------

def _lane(score: Score, lane: Lane | None) -> tuple[Part, int, int]:
    part = score.part(lane.part if lane else None)
    staff = lane.staff if lane and lane.staff else 1
    voice = lane.voice if lane and lane.voice else 1
    if staff > part.staves:
        raise MusicError(f"part {part.id} has {part.staves} staff" + ("s" if part.staves > 1 else ""))
    return part, staff, voice


def cmd_tuplet(score: Score, args: list[str]) -> Score:
    """`tuplet A:N FIRST LAST [A:N FIRST LAST]...`: the events from FIRST to LAST (one voice) form an
    A:N tuplet; each further group is a tuplet nested inside the last, as deep as you like."""
    usage = ("tuplet A:N FIRST LAST, e.g. tuplet 2:3 R1/b1.1 b1.2+1/4 (a duplet in 6/8); nested: "
             "tuplet 3:2 R1/b1.1 b1.4 3:2 b1.2 b1.4 (the outer tuplet, then the inner ones)")
    groups, rest = [], list(args)
    while rest:
        if len(rest) >= 2 and "-b" in rest[1] and (len(rest) == 2 or re.fullmatch(r"\d+:\d+", rest[2])):
            first, _, last = rest[1].rpartition("-b")
            rest = [rest[0], first, "b" + last] + rest[2:]
        if len(rest) < 3:
            raise MusicError(f"each tuplet needs a ratio, a first and a last event: {usage}")
        m = re.fullmatch(r"(\d+):(\d+)", rest[0])
        if not m:
            raise MusicError(f"bad ratio {rest[0]!r}: {usage}")
        groups.append((int(m.group(1)), int(m.group(2)), rest[1], rest[2]))
        rest = rest[3:]
    if not groups:
        raise MusicError(f"usage: {usage}")
    lane, made = None, []
    for k, (actual, normal, first_text, last_text) in enumerate(groups):
        a, b = parse_address(first_text), parse_address(last_text)
        if lane is not None and a.lane is None and a.part is None:
            a = replace(a, lane=lane[0], part=lane[1])
        if b.lane is None and b.part is None:
            b = replace(b, lane=a.lane, part=a.part)
        (owner, first), = _events_at(score, a, need_notes=False)
        (_, last), = _events_at(score, b, need_notes=False)
        if (first.staff, first.voice) != (last.staff, last.voice) or last.onset <= first.onset:
            raise MusicError("a tuplet joins two or more events of one voice, first to last")
        if score.bar_of(first.onset) != score.bar_of(last.onset):
            raise MusicError("a tuplet stays in one bar")
        if made and ((owner.id, first.staff, first.voice) != (made[0][0], made[0][1].staff, made[0][1].voice)
                     or not made[0][1].start <= first.onset < last.end <= made[0][1].end):
            raise MusicError("a nested tuplet lies inside the first tuplet of the command, in its voice")
        lane = (a.lane, a.part)
        score, (tid,) = score.new_ids("t")
        made.append((owner.id, Tuplet(tid, first.staff, first.voice, first.onset, last.end, actual, normal)))
    pid, outer = made[0]
    part = score.part(pid)
    mine = [t for _, t in made]
    lo, hi = outer.start, outer.end
    # the new tuplets replace those they cut across; a tuplet that holds them all stays as their outer one
    others = tuple(t for t in part.tuplets if not ((t.staff, t.voice) == (outer.staff, outer.voice)
                                                   and t.start < hi and lo < t.end
                                                   and not (len(mine) == 1 and t.start <= lo and hi <= t.end
                                                            and (t.start, t.end) != (lo, hi))))
    lane_tuplets = [t for t in others if (t.staff, t.voice) == (outer.staff, outer.voice)] + mine
    parent, problem = nesting(lane_tuplets)
    if problem:
        raise MusicError(problem)
    for t in mine:
        if plain(unit(t, parent, score.tpq)) is None:
            raise MusicError(f"a {t.actual}:{t.normal} tuplet cannot span {score.quarters(t.end - t.start)} quarters"
                             + (" inside its outer tuplet" if parent.get(t.id) is not None else ""))
    for e in part.events:
        if (e.staff, e.voice) == (outer.staff, outer.voice) and not e.grace and lo <= e.onset < hi:
            deepest = max((t for t in lane_tuplets if t.start <= e.onset < t.end),
                          key=lambda t: depth(t, parent))
            ratio = chain(deepest, parent)
            if explicit(score.quarters(e.duration), *ratio) is None:
                raise MusicError(f"a length of {score.quarters(e.duration)} quarters does not fit a {ratio[0]}:{ratio[1]} tuplet "
                                 f"(written value × {ratio[0]}/{ratio[1]} must be a plain note value)")
    return score.with_part(replace(part, tuplets=tuple(sorted(others + tuple(mine),
                                                              key=lambda x: (x.start, x.staff, x.voice)))))


def remove_tuplet(score: Score, args: list[str]) -> Score:
    _need(args, 1, "remove tuplet FIRST, e.g. remove tuplet R1/b1.1")
    a = parse_address(args[0])
    at = position(score, a)
    changed = False
    for p in score.parts:
        if a.part and p.id != a.part:
            continue
        keep = tuple(t for t in p.tuplets if not (t.start == at and (not a.lane or (
            t.staff == a.lane.staff and (not a.lane.voice or t.voice == a.lane.voice)))))
        changed |= len(keep) != len(p.tuplets)
        score = score.with_part(replace(p, tuplets=keep))
    if not changed:
        raise MusicError(f"no tuplet starts at {args[0]}")
    return score


def position(score: Score, a: Address) -> int:
    index = score.bar_index(a.bar)
    bar = score.bars[index]
    if a.end:
        return bar.end
    if a.beat is None:
        return bar.start
    return bar.start + beat_offset(score, index, a.beat, a.frac)


def extend_bars(score: Score, count: int) -> Score:
    """Add bars at the end with the last meter; voice 1 of every staff gets whole-bar rests."""
    if count <= 0:
        return score
    if len(score.bars) + count > MAX_BARS:
        raise MusicError(f"a score has at most {MAX_BARS} bars")
    last = score.bars[-1]
    full = score.ticks(score.meter_at(len(score.bars) - 1).length)
    bars = list(score.bars)
    if last.length < full and len(bars) > 1 and not score.meter_at(len(bars) - 1).free:
        raise MusicError("the last bar is short (it balances the pickup); lengthen it before adding bars")
    first_new = len(bars)
    start = last.end
    for k in range(count):
        bars.append(Bar(last.number + 1 + k, start, full))
        start += full
    score = replace(score, bars=tuple(bars))
    for p in score.parts:
        # A previously explicit open endpoint must become an ordinary cut
        # when the score grows past it.
        for staff in range(1, p.staves + 1):
            for voice in range(1, 5):
                for event in p.window(staff, voice, last.start, last.end):
                    if event.end == last.end and any(h.tie_open for h in event.heads):
                        part = score.part(p.id)
                        score = _replace_event(score, part, event, replace(
                            event, heads=tuple(replace(h, tie=False) if h.tie_open else h for h in event.heads)))
            score = fill_rests(score, p.id, staff, 1, first_new, len(bars) - 1)
    return score


def _events_at(score: Score, a: Address, need_notes: bool = True) -> list[tuple[Part, Event]]:
    pos = position(score, a)
    parts = [score.part(a.part)] if a.part or len(score.parts) == 1 else list(score.parts)
    if a.id:
        named = next(((p, e) for p in parts for e in p.events if e.id == a.id or any(h.id == a.id for h in e.heads)), None)
        if named is None:
            raise MusicError(f"no note or chord with the id {a.id}; `show --ids` prints them")
        return [named]
    found = []
    for p in parts:
        groups = score.ready_bar_events(p.id)
        bar = score.bar_index_.of(pos) if groups is not None else None
        candidates = groups[bar] if bar is not None else p.events
        for e in candidates:
            if e.onset != pos or e.grace:
                continue
            if a.lane and a.lane.staff and e.staff != a.lane.staff:
                continue
            if a.lane and a.lane.voice and e.voice != a.lane.voice:
                continue
            if need_notes and e.is_rest:
                continue
            if a.pitch and a.pitch not in [h.pitch for h in e.heads]:
                continue
            found.append((p, e))
    if not found:
        what = f" with {a.pitch.name}" if a.pitch else ""
        if a.pitch and any(e.grace and e.onset == pos and a.pitch in [h.pitch for h in e.heads]
                           for p in parts for e in p.events):
            raise MusicError(f"{a.pitch.name} at that position is a grace note; name it by its id, which "
                             "`clefcore view FILE notation` lists")
        raise MusicError(f"no {'note' if need_notes else 'event'}{what} at that position; `clefcore show` lists bar {a.bar}")
    if len(found) > 1:
        lanes = ", ".join(f"{p.id} staff {e.staff} voice {e.voice}" for p, e in found)
        raise MusicError(f"the address matches several events ({lanes}); add a part, staff or voice prefix, "
                         f"e.g. piano.R1/b{a.bar}.1, or a pitch")
    return found


def _replace_event(score: Score, part: Part, old: Event, new: Event | None) -> Score:
    return change_events(score, part.id, {old.id: new})


class NotHere(MusicError):
    """This note cannot take the change. At an address it is the answer; in a stretch of music the note is passed over."""


def change_notes(score: Score, text: str, change, rests: bool = False, notes: bool = True, graces: bool = False) -> Score:
    """Change the note at an address, or every note of a stretch such as `R1/b1-b4`, `R1/b1.3-b2.2` or `b1-b4:F#5`, with
    change(part, event, pitch) -> event, in one pass. `rests` takes rests too, `notes=False` rests only. A stretch without a
    voice, staff or part takes them all, leaves grace notes out unless `graces`, and needs one note at least that takes the change."""
    ends = parse_stretch(text)
    if ends is None:
        a = parse_address(text)
        (part, e), = _events_at(score, a, need_notes=not rests or a.pitch is not None)
        if not notes and not e.is_rest:
            raise NotHere(f"no rest at {text}")
        return _replace_event(score, part, e, change(part, e, a.pitch))
    first, last = ends
    start = position(score, first)
    end = score.bars[score.bar_index(last.bar)].end - 1 if last.beat is None and not last.end else position(score, last)
    if end < start:
        raise MusicError(f"bad range {text!r}: the end comes before the start")
    lane, pitch, why, changed = first.lane, first.pitch, None, False
    for part in [score.part(first.part)] if first.part else score.parts:
        new = {}
        for e in part.events:
            if not start <= e.onset <= end or e.grace and not graces or (e.is_rest if not rests else not notes and not e.is_rest) \
                    or lane and (lane.staff not in (None, e.staff) or lane.voice not in (None, e.voice)) \
                    or pitch and all(h.pitch != pitch for h in e.heads):
                continue
            try:
                new[e.id] = change(part, e, pitch)
            except NotHere as exc:
                why = exc
        if new:
            score, changed = change_events(score, part.id, new), True
    if not changed:
        raise why or MusicError(f"no {'rest' if not notes else 'note or rest' if rests and not pitch else 'note'}{f' with {pitch.name}' if pitch else ''} in {text}")
    return score


def _on_heads(change):
    """A change of the note head whose pitch is given, or of all the heads of the note."""
    return lambda part, e, pitch: replace(e, heads=tuple(change(h) if pitch in (None, h.pitch) else h for h in e.heads))


# ---- write and append -----------------------------------------------------------------------

def _make_events(score: Score, staff: int, voice: int, specs: list[tuple[int, Item, int, bool]]) -> tuple[Score, list[Event]]:
    """specs: (onset, item, duration of this piece, tie to the next piece), times in ticks."""
    out = []
    for onset, item, d, tie_on in specs:
        if item.rest:
            score, (eid,) = score.new_ids("r")
            out.append(Event(eid, staff, voice, onset, d, marks=tuple(m for m in item.marks if m in REST_MARKS),
                             whole_bar=item.whole_bar, hidden=item.hidden))
            continue
        score, (eid,) = score.new_ids("e")
        score, hids = score.new_ids("n", len(item.pitches))
        decor = item.decor or (("", "", "", 0, False),) * len(item.pitches)
        heads = tuple(Head(h, p, bool(tie) or tie_on, *((0, 0) if tie_on or not isinstance(tie, tuple) else
                                                        (tie[0] if tie[0] != staff else 0, tie[1] if tie[1] != voice else 0)),
                           *c[:4], look=(("hidden", "yes"),) if c[4] else ())
                      for h, (p, tie), c in zip(hids, item.pitches, decor))
        out.append(Event(eid, staff, voice, onset, d if not item.grace else 0, heads, item.marks, item.grace,
                         None if item.display is None else score.ticks(item.display)))
    return score, out


def write_bar(score: Score, number: int, lane: Lane, items: list[tuple[tuple[int, Q] | None, Item]],
              fill: bool) -> Score:
    if not score.bars:
        raise MusicError("the score has no bars")
    if number > score.bars[-1].number:
        score = extend_bars(score, number - score.bars[-1].number)
    index = score.bar_index(number)
    bar = score.bars[index]
    part, staff, voice = _lane(score, lane)
    specs = []
    for beat, item in items:
        if item.whole_bar:
            specs.append((bar.start, item, bar.length, False))
            continue
        onset = bar.start + beat_offset(score, index, beat[0], beat[1])
        duration = score.ticks(item.duration)
        if not item.grace and onset + duration > bar.end:
            raise MusicError(f"in bar {number} an item at beat {beat[0]} runs past the bar line; "
                             f"check the lengths (a triplet eighth is /12, a triplet quarter /6), or use `append`, which splits and ties notes across bars")
        specs.append((onset, item, duration, False))
    score, new = _make_events(score, staff, voice, specs)
    part = score.part(part.id)
    part = replace(part, tuplets=tuple(t for t in part.tuplets if not ((t.staff, t.voice) == (staff, voice)
                                                                      and bar.start <= t.start < bar.end)))
    score = splice_lane(score, part, staff, voice, bar.start, bar.end, new)
    if fill:
        score = fill_rests(score, part.id, staff, voice, index, index)
    return score


def _fit_free_bar(score: Score, number: int, blocks) -> Score:
    """In a free meter, the bar made as long as the notes about to be written, or as the longest voice that stays, with its
    rests. Rests of a whole bar say nothing about its length."""
    if not score.bars or all(item.whole_bar for _, items in blocks for _, item in items):
        return score
    if number > score.bars[-1].number and score.meter_at(len(score.bars) - 1).free:
        score = extend_bars(score, number - score.bars[-1].number)
    if number > score.bars[-1].number or not score.meter_at(index := score.bar_index(number)).free:
        return score
    bar, unit = score.bars[index], score.meter_at(index).beat
    lanes = {(part.id, staff, voice) for lane, _ in blocks for part, staff, voice in [_lane(score, lane)]}
    ends = [score.ticks((beat[0] - 1) * unit + 4 * beat[1] + item.duration) for _, items in blocks for beat, item in items
            if beat is not None and not item.whole_bar and not item.grace]
    ends += [e.end - bar.start for p in score.parts for e in p.events
             if (e.heads or not e.whole_bar and not e.hidden) and bar.start <= e.onset < bar.end and (p.id, e.staff, e.voice) not in lanes]
    length = max(ends, default=bar.length)
    if length == bar.length:
        return score
    emptied = tuple(replace(p, events=tuple(e for e in p.events if not (bar.start <= e.onset < bar.end and (p.id, e.staff, e.voice) in lanes)))
                    for p in score.parts)
    return _set_bar_length(replace(score, parts=emptied), index, length)


def append(score: Score, lane: Lane, items: list[Item], start: Address | None = None, number: int | None = None) -> Score:
    """Continue a voice: after its last note, from a position that holds rests, or in the bar with a number."""
    from .inbar import append_in, bar_named, tell_end
    part, staff, voice = _lane(score, lane)
    key = part.id, staff, voice
    if number is not None:
        score, index = bar_named(score, number)
    elif start is not None:
        index = score.bar_index(start.bar)
    else:
        notes = [e for e in part.lane(staff, voice) if not e.is_rest]
        t = max((e.end for e in notes), default=score.bars[0].start if score.bars else 0)
        index = score.bar_of(max(e.onset for e in notes)) if notes else 0
        if not score.meter_at(index).free and t < score.end:
            index = score.bar_of(t)
    if number is not None or score.meter_at(index).free:
        score = append_in(score, lane, items, index, start)
    else:
        t = position(score, start) if start is not None else t
        score = _put(score, part, staff, voice, items, t)
        total = score.ticks(sum((i.duration for i in items), Q(0)))
        index = score.bar_of(max(score.bars[index].start, min(t + total, score.end) - 1))
    tell_end(score, key, index)
    return score


def _put(score: Score, part: Part, staff: int, voice: int, items: list[Item], t: int) -> Score:
    """Write items over the rests of a voice from a position on, split and tied at the bar lines."""
    lane_events = list(part.lane(staff, voice))
    for i in items:                                   # every length must be whole ticks before cutting
        score.ticks(i.duration)
        if i.display is not None:
            score.ticks(i.display)
    total = score.ticks(sum((i.duration for i in items), Q(0)))
    end = t + total
    first, last = score.bar_of(min(t, score.end - 1)), score.bar_of(max(min(end, score.end) - 1, 0))
    if free := next((score.bars[k].number for k in range(first, last + 1) if first != last and score.meter_at(k).free), None):
        raise MusicError(f"the notes run into b{free}, which has no meter; write those with `append VOICE in b{free}: ...`")
    if end > score.end:
        need, extra = end - score.end, 0
        meter = score.ticks(score.meter_at(len(score.bars) - 1).length)
        while need > 0:
            extra += 1
            need -= meter
        score = extend_bars(score, extra)
        part = score.part(part.id)
        lane_events = list(part.lane(staff, voice))
    blocking = [e for e in lane_events if not e.is_rest and not e.grace and e.onset < end and e.end > t]
    if blocking:
        raise MusicError(f"append would overwrite notes from {score.quarters(blocking[0].onset)} quarters; it writes over rests only. "
                         f"Use `write` to replace a bar")
    first, last = score.bar_of(t), score.bar_of(max(t, end - 1))
    # Refill only gaps created by the write. Rebuilding the whole bar would
    # silently regroup a dotted rest or discard marks on untouched rests.
    removed = {e.id for e in lane_events if e.is_rest and t < end and e.onset < end and t < e.end}
    keep = [e for e in part.events if e.id not in removed]
    specs = []
    before = [e for e in lane_events if e.heads and not e.grace and e.end == t]
    last_note = before[0].onset if before else None      # where grace notes after a note go
    for item in items:
        if item.whole_bar:
            raise MusicError("append takes notes and `r` rests; use `write` for a whole-bar rest R")
        if item.grace == "after":
            if last_note is None:
                raise MusicError("a grace note after a note (aD5) follows a note")
            specs.append((last_note, item, 0, False))
            continue
        if item.grace:
            specs.append((t, item, 0, False))
            continue
        last_note = None
        left = score.ticks(item.duration)
        first_piece = True
        while left > 0:
            bi = score.bar_of(t)
            room = score.bars[bi].end - t
            piece = min(left, room)
            pieces = _split_in_bar(score, bi, t, piece) if piece != left or not _ok(score.quarters(piece)) else [piece]
            for k, d in enumerate(pieces):
                last_piece = left - d == 0
                # a continuation keeps the notehead, not the courtesy accidental or the finger
                it = item if first_piece else replace(item, marks=(), decor=tuple(("", d[1], "", 0, d[4]) for d in item.decor))
                tie = not item.rest and not last_piece
                specs.append((t, replace(it, pitches=tuple((p, tie_flag if last_piece else False)
                                                            for p, tie_flag in item.pitches)), d, tie))
                if not item.rest:
                    last_note = t
                first_piece = False
                t += d
                left -= d
    score, new = _make_events(score, staff, voice, specs)
    score = _set_events(score, score.part(part.id), keep + new)
    return fill_rests(score, part.id, staff, voice, first, max(last, score.bar_of(max(t - 1, 0))))


def _ok(d: Q) -> bool:
    return notate(d) is not None


def _split_in_bar(score: Score, index: int, start: int, length: int) -> list[int]:
    """A length in ticks as notatable pieces, in ticks."""
    try:
        return [score.ticks(v) for v in split(score.quarters(length))]
    except ValueError as exc:
        raise MusicError(str(exc)) from None


# ---- the command language --------------------------------------------------------------------

def _fill_flag(args: list[str]) -> tuple[list[str], bool]:
    return [a for a in args if a != "--fill"], "--fill" in args


def apply_command(score: Score, line: str) -> Score:
    """Apply one command. A command that needs times finer than the score's ticks raises
    Resolution; the score is then rescaled (exactly) and the command runs again on it."""
    for _ in range(8):
        try:
            return _apply_command(score, line)
        except Resolution as need:
            score = rescale(score, need.factor)
    raise MusicError("these lengths need a finer time grid than clefcore allows")


class UnknownCommand(MusicError):
    """A command that does not exist; `close` are the names it may be meant for."""

    def __init__(self, verb: str):
        self.close = _close(verb)
        super().__init__(unknown_command(verb, self.close))


def _close(verb: str) -> list[str]:
    from difflib import get_close_matches
    from .lookup import commands, meant, search
    known = [*COMMANDS, "write", "append"]
    sure = [m.entry.name for m in search(meant(verb), commands()) if m.sure] if verb[:1].isalnum() else []
    return [n for n in sure if n in known] or get_close_matches(verb.lower(), known, 3, 0.7)


def unknown_command(verb: str, close: list[str]) -> str:
    """The message for a command that does not exist, with the closest names and what to ask next."""
    from .lookup import example
    from .reference import ENTRIES
    if close:
        return (f"unknown command {verb!r}; did you mean {' or '.join(close)}, as in `{example(ENTRIES[close[0]], verb)}`? "
                f"`clefcore guide {close[0]}` explains it")
    return f"unknown command {verb!r}; `clefcore guide WORD` finds the command for a word, and `clefcore guide --list` lists them all"


def _apply_command(score: Score, line: str) -> Score:
    line = line.strip()
    verb, _, rest = line.partition(" ")
    rest = rest.strip()
    if verb in ("write", "w") and re.match(r"^\S+?\s+abc:", rest):
        from ..adapters.extras import abc_events
        target, _, body = rest.partition("abc:")
        pid, staff, voice, a_bar, b_bar = parse_range(target.strip())
        part, staff, voice = _lane(score, Lane(pid, staff, voice))
        body = body.strip()
        if len(body) >= 2 and body[0] == body[-1] and body[0] in "\"'":
            body = body[1:-1]
        if b_bar > score.bars[-1].number:
            score = extend_bars(score, b_bar - score.bars[-1].number)
        return abc_events(score, part.id, staff, voice, score.bar_index(a_bar), score.bar_index(b_bar), body)
    if verb in ("write", "w"):
        fill = False
        if rest.startswith("--fill"):
            fill, rest = True, rest[6:].strip()
        if is_compact(rest):
            for number, lane, items in parse_compact(score, rest):
                score = write_bar(_fit_free_bar(score, number, [(lane, items)]), number, lane, items, fill)
            return score
        number, blocks = parse_line(rest)
        score = _fit_free_bar(score, number, blocks)
        for lane, items in blocks:
            score = write_bar(score, number, lane, items, fill)
        return score
    if verb == "append":
        m = re.match(r"^(\S+?)(?:\s+from\s+(\S+?)|\s+in\s+b(\d+))?\s*:\s*(.*)$", rest)
        if not m:
            raise MusicError("use `append R1: C4 1/4; D4 1/4`, `append R1 in b5: ...` or `append R1 from b5.3: ...`")
        lane = parse_lane(m.group(1))
        start = parse_address(m.group(2)) if m.group(2) else None
        items = parse_sequence(m.group(4))
        if not items:
            raise MusicError("give items without beats, e.g. `C4 1/4; D4 1/8; E4 1/8`")
        return append(score, lane, items, start, int(m.group(3)) if m.group(3) else None)
    if verb == "insert" and rest.split(None, 1)[:1] == ["notes"]:
        return _insert_notes(score, rest)
    args = shlex.split(rest)
    handler = COMMANDS.get(verb)
    if handler is None:
        expand(line)                                     # a line for one voice that cannot be read says why
        raise UnknownCommand(verb)
    from .reference import ENTRIES
    _known_options(verb, args)
    given, args = args, _ids_to_addresses(score, verb, args)
    try:
        changed = handler(score, args)
        _all_used(score, verb, given)
        return changed
    except Resolution:
        raise
    except ValueError as exc:
        if isinstance(exc, MusicError) and not str(exc).startswith(("bad address", "bad bar range")):
            raise
        if str(exc).startswith("bad address") and re.search(r"b\d+(\.\S+)?-b?\d", " ".join(args)):
            exc = MusicError(f"{exc}; a range is not accepted here, so give a command for each place")
        if str(exc).startswith("bad bar range") and verb == "transpose":
            exc = MusicError(f"{exc}; whole bars are transposed, and one note is changed with `{ENTRIES['pitch'].examples[0]}`")
        raise MusicError(f"{exc}; {_usage(verb)}" if isinstance(exc, MusicError) else _usage(verb)) from None


_PLACE_OF = re.compile(r"^([a-z][a-z0-9-]*)(?:\.(?:[RL]|[1-9])[1-4]?)?/b\d+")


def _known_options(verb: str, args: list[str]) -> None:
    from .reference import takes
    options = takes(verb).options
    for word in args:
        if re.match(r"--[a-z]", word) and word not in options:
            raise MusicError(f"unknown option {word!r}: {verb} {'takes ' + ', '.join(options) if options else 'has no options'}; {_usage(verb)}")


def _all_used(score: Score, verb: str, args: list[str]) -> None:
    """Refuse a word that the command left aside, and a part that is not there. It comes after the command, whose own messages
    say more."""
    from .reference import takes
    room, words, i = takes(verb, *args[:1]), [], 0
    while i < len(args):
        if args[i] in room.options:
            i += 1 + room.options[args[i]]
            continue
        words.append(args[i])
        i += 1
    if room.words is not None and len(words) > room.words:
        raise MusicError(f"unexpected {words[room.words]!r} after `{' '.join([verb, *words[:room.words]])}`; {_usage(verb)}")
    place = _PLACE_OF.match(words[0]) if words else None
    if place and place[1] not in {p.id for p in score.parts}:
        score.part(place[1])                                  # which says the parts that there are


def _bar_number(text: str) -> int:
    """The bar of `after b2` or `to b9`, where a beat or a part would have no meaning."""
    if not re.fullmatch(r"b\d+", text):
        raise MusicError(f"{text!r} is not a bar: use e.g. b9")
    return int(text[1:])


def _usage(verb: str) -> str:
    """The forms of a command and an example, for an argument that cannot be read."""
    from .reference import ENTRIES
    entry = ENTRIES[verb]
    if len(entry.forms) > 4:
        return f"e.g. `{entry.examples[0]}`; `clefcore guide {verb}` has its {len(entry.forms)} forms"
    return f"usage: {' | '.join(form for form, _ in entry.forms)}, e.g. {entry.examples[0]}"


def _insert_notes(score: Score, rest: str) -> Score:
    """insert notes [VOICE] before|after ADDRESS: ITEMS"""
    from .inbar import insert_notes
    m = re.match(r"^notes\s+(?:(\S+)\s+)?(before|after)\s+(\S+)\s*:\s*(.*)$", rest)
    if not m or not m.group(4).strip():
        raise MusicError("use `insert notes before b5.3: E6 1/8; D6 1/8` or `insert notes violin.11 after b5.3: ...`")
    lane = parse_lane(m.group(1)) if m.group(1) else None
    if _NOTE_ID.match(m.group(3)):
        part, e, _ = _by_id(score, m.group(3))
        if lane and _lane(score, lane) != (part, e.staff, e.voice):
            raise MusicError(f"{m.group(3)} is not in {m.group(1)}")
    else:
        a = parse_address(m.group(3))
        if lane:
            part, staff, voice = _lane(score, lane)
            a = replace(a, part=part.id, lane=Lane(part.id, staff, voice))
        (part, e), = _events_at(score, a, need_notes=False)
    return insert_notes(score, part.id, e, parse_sequence(m.group(4)), m.group(2) == "after")


_NOTE_ID = re.compile(r"^[ner]\d{6,}$")
_TEXT_VERBS = {"text", "lyrics", "meta", "rehearsal", "movement"}       # their later arguments are words
# what can be said of one grace note; other commands need the note it belongs to
GRACE_VERBS = ("pitch", "mark", "unmark", "notehead", "fingering", "courtesy", "velocity", "stem", "color", "hide", "place", "delete")


def _ids_to_addresses(score: Score, verb: str, args: list[str]) -> list[str]:
    """The arguments with every note, chord or rest named by its id (n000012, e000011, r000013) as an address."""
    out = []
    for k, arg in enumerate(args):
        if _NOTE_ID.match(arg) and not (k and verb in _TEXT_VERBS):
            part, e, head = _by_id(score, arg)
            address = address_text(score, part.id, e.staff, e.onset, e.voice, head.pitch.name if head else "")
            if e.grace:
                if verb not in (*GRACE_VERBS, "remove") and [verb, *args[:1]] != ["set", "length"]:
                    raise MusicError(f"{arg} is a grace note, which `{verb}` does not take; grace notes take "
                                     f"{', '.join(GRACE_VERBS)}, set length")
                address += f"@{arg}"
            arg = address
        out.append(arg)
    return out


def _by_id(score: Score, text: str) -> tuple[Part, Event, Head | None]:
    """The event an id names, or that holds the note head it names."""
    number = int(text[1:])
    for part in score.parts:
        for e in part.events:
            if text[0] == "n":
                head = next((h for h in e.heads if h.id == number), None)
                if head:
                    return part, e, head
            elif e.id == number and e.is_rest == (text[0] == "r"):
                return part, e, None
    raise MusicError(f"no {'rest' if text[0] == 'r' else 'note'} {text}; `clefcore view FILE notation` and "
                     "`clefcore show --ids` list the ids")


def _need(args: list[str], n: int, usage: str) -> None:
    if len(args) < n:
        raise MusicError(f"usage: {usage}")


def _loudness(text: str) -> tuple[str, int]:
    """A dynamic and the velocity after its =, as in p=54 (0 when there is none)."""
    m = re.fullmatch(r"(.*\S)=(\d+)", text, re.S)
    if not m:
        return text, 0
    if not 1 <= int(m.group(2)) <= 127:
        raise MusicError(f"velocity {m.group(2)} in {text!r}: use 1 to 127")
    return m.group(1), int(m.group(2))


def cmd_dyn(score: Score, args: list[str]) -> Score:
    _need(args, 2, "dyn ADDRESS VALUE[=N], e.g. dyn b1.1 p, or dyn b1.1 p=40 to play it at velocity 40")
    a = parse_address(args[0])
    if args[1] == "--text":
        words, velocity = args[2:], 0
        if len(words) > 1 and words[-2] == "--velocity":
            _, velocity = _loudness(f"--velocity={words[-1]}")
            if not velocity:
                raise MusicError(f"bad velocity {words[-1]!r}: use 1 to 127")
            words = words[:-2]
        value = " ".join(words)
        if not value.strip():
            raise MusicError("a textual dynamic needs words")
        return _direction(score, a, "other-dynamics", value, velocity)
    if len(args) > 2:
        raise MusicError(f"unexpected {args[2]!r} after `dyn {args[0]} {args[1]}`; a dynamic in words is `dyn {args[0]} --text \"sotto voce\"`")
    value, velocity = _loudness(args[1])
    if value not in DYNAMICS:
        raise MusicError(f"unknown dynamic {value!r}: {', '.join(DYNAMICS)}")
    return _direction(score, a, "dynamic", value, velocity if velocity != usual_velocity(value) else 0)


def cmd_text(score: Score, args: list[str]) -> Score:
    _need(args, 2, 'text ADDRESS "words", e.g. text b1.1 "dolce"')
    return _direction(score, parse_address(args[0]), "text", " ".join(args[1:]))


def _prune_slurs(part):
    """Drop slurs between two lanes whose end notes an edit removed (a slur within one voice is
    removed by the edit that clears its notes)."""
    cross = [x for x in part.spans if x.end_staff or x.end_voice]
    if not cross:
        return part
    onsets = {(e.staff, e.voice, e.onset) for e in part.events if e.heads and not e.grace}
    keep = tuple(x for x in part.spans if not (x.end_staff or x.end_voice)
                 or {(x.staff, x.voice, x.start), (*x.end_lane, x.end)} <= onsets)
    return replace(part, spans=keep) if len(keep) != len(part.spans) else part


def cmd_chord(score: Score, args: list[str]) -> Score:
    usage = "chord symbol ADDRESS SYMBOL, e.g. chord symbol b1.1 Dm7 (above the staff; N.C. for none)"
    _need(args, 3, usage)
    if args[0] != "symbol":
        raise MusicError(usage)
    value, spelling = read_symbol(args[2])
    return _direction(score, parse_address(args[1]), "chord", value, look=choose((), "spelling", spelling))


def cmd_figured_bass(score: Score, args: list[str]) -> Score:
    usage = "figured-bass ADDRESS FIGURES, e.g. figured-bass b1.1 6 #4 (below the staff; # b n prefixes)"
    _need(args, 2, usage)
    text = " ".join(args[1:])
    parse_figures(text)
    return _direction(score, parse_address(args[0]), "figured-bass", text)


def _direction(score: Score, a: Address, kind: str, value: str, velocity: int = 0, look=()) -> Score:
    part, staff, _ = _lane(score, a.lane or Lane(a.part, 1, None))
    at = position(score, a)
    score, (did,) = score.new_ids("d")
    part = score.part(part.id)
    directions = [d for d in part.directions if not (kind in ("dynamic", "chord", "figured-bass") and d.kind == kind
                                                     and d.at == at and d.staff == staff)]
    directions.append(Direction(did, kind, staff, at, value, velocity, look))
    directions.sort(key=lambda d: (d.at, d.staff, d.id))
    return score.with_part(replace(part, directions=tuple(directions)))


def _span(kind: str):
    def handler(score: Score, args: list[str]) -> Score:
        _need(args, 2, f"{kind} START END, e.g. {kind} b1.1 b2.3" + (
            " (or R1/b1.1 b2.3; add from-grace or to-grace for a slur that starts or ends on the grace "
            "notes before that note)" if kind == "slur" else ""))
        words = ""
        if kind in (*WORD_LINES, *WRITTEN_ON):
            words, args = " ".join(args[2:]).strip(), args[:2]
            if kind == "dashes" and not words:
                raise MusicError('dashes START END "WORDS", e.g. dashes b1.1 b2.4 "poco a poco"')
            words = "" if words == TEMPO_LINES.get(kind) else words
        flags = set(args[2:])
        if flags - {"from-grace", "to-grace"} or (flags and kind != "slur") or len(flags) != len(args) - 2:
            raise MusicError(f"{kind} START END" + (" [from-grace] [to-grace]" if kind == "slur" else ""))
        from_grace, to_grace = "from-grace" in flags, "to-grace" in flags
        a, b = parse_address(args[0]), parse_address(args[1])
        if b.lane is None and b.part is None:
            b = replace(b, lane=a.lane, part=a.part)
        part, staff, voice = _lane(score, a.lane or Lane(a.part, 1, None))
        start, end = position(score, a), position(score, b)
        end_lane = (0, 0)
        if kind in NOTE_SPANS:
            (_, first), = _events_at(score, a)
            (last_part, last), = _events_at(score, b)
            if last_part.id != part.id:
                raise MusicError(f"a {kind} joins notes of one part")
            staff, voice, start, end = first.staff, first.voice, first.onset, last.onset
            if (last.staff, last.voice) != (staff, voice):     # it ends in another staff or voice
                if kind != "slur":
                    raise MusicError(f"a {kind} joins notes of one voice")
                end_lane = (last.staff if last.staff != staff else 0, last.voice if last.voice != voice else 0)
        if from_grace and not any(e.grace in ("acciaccatura", "appoggiatura") and (e.staff, e.voice) == (staff, voice)
                                  and e.onset == start for e in part.events):
            raise MusicError("no grace notes before the slur's first note")
        last_lane = (end_lane[0] or staff, end_lane[1] or voice)
        if to_grace and not any(e.grace in ("acciaccatura", "appoggiatura") and (e.staff, e.voice) == last_lane
                                and e.onset == end for e in part.events):
            raise MusicError("no grace notes before the slur's last note")
        if end < start or (end == start and not from_grace):
            raise MusicError(f"the {kind} must end after it starts")
        lane = (staff, voice if kind in NOTE_SPANS else 0, start, end, *end_lane, from_grace, to_grace)
        alike = WRITTEN_ON if kind in WRITTEN_ON else (kind,)          # a gliss and a slide take each other's place
        for old in part.spans:
            if old.kind in alike and lane == (old.staff, old.voice, old.start, old.end, old.end_staff, old.end_voice,
                                              old.from_grace, old.to_grace):
                spans = [replace(old, kind=kind, text=words) if s is old else s for s in part.spans]
                return score.with_part(replace(part, spans=tuple(sorted(spans, key=span_order))))
        score, (sid,) = score.new_ids("s")
        part = score.part(part.id)
        spans = sorted(part.spans + (Span(sid, kind, staff, voice if kind in NOTE_SPANS else 0, start, end, *end_lane,
                                          from_grace, to_grace, words),),
                       key=span_order)
        return score.with_part(replace(part, spans=tuple(spans)))
    return handler


def cmd_ottava(score: Score, args: list[str]) -> Score:
    """ottava START END 8va|8vb|15ma|15mb: the notes from START to the note at END are played an
    octave (or two) higher or lower than written. Pitches stay as they sound; the line is how they
    are written."""
    usage = "ottava START END 8va|8vb|15ma|15mb [--keep-written], e.g. ottava b5.1 b8.4 8va"
    keep_written = args[3:] == ["--keep-written"]
    if (len(args) != 3 and not keep_written) or args[2] not in OCTAVE_LINES:
        raise MusicError(usage)
    a, b = parse_address(args[0]), parse_address(args[1])
    if b.lane is None and b.part is None:
        b = replace(b, lane=a.lane, part=a.part)
    part, staff, _ = _lane(score, a.lane or Lane(a.part, 1, None))
    target, st, _ = _lane(score, b.lane or Lane(b.part, 1, None))
    if (target.id, st) != (part.id, staff):
        raise MusicError("an octave line must stay on one staff")
    start, last = position(score, a), position(score, b)
    under = [e for e in part.events if e.staff == staff and e.onset == last and e.heads and not e.grace]
    if not under or last < start:
        raise MusicError(f"{args[1]} is not a note after {args[0]} on that staff: an octave line ends on a note")
    end = max(e.end for e in under)            # the line covers its last note
    score, (sid,) = score.new_ids("s")
    part = score.part(part.id)
    if keep_written:
        octaves = {"8va": 1, "8vb": -1, "15ma": 2, "15mb": -2}[args[2]]
        if any(s.kind in OCTAVE_LINES and s.staff == staff and s.start < end and start < s.end
               for s in part.spans):
            raise MusicError("cannot keep written pitches under overlapping octave lines")
        events = tuple(replace(e, heads=tuple(replace(h, pitch=h.pitch.transpose(7 * octaves, 12 * octaves))
                                              for h in e.heads))
                       if e.staff == staff and start <= e.onset < end else e for e in part.events)
        part = replace(part, events=events)
    same = [s for s in part.spans if s.kind in OCTAVE_LINES and (s.staff, s.start, s.end) == (staff, start, end)]     # written again
    spans = sorted((*(s for s in part.spans if s not in same), replace(same[0], kind=args[2]) if same else Span(sid, args[2], staff, 0, start, end)),
                   key=span_order)
    return score.with_part(replace(part, spans=tuple(spans)))


def cmd_mark(score: Score, args: list[str], remove: bool = False) -> Score:
    _need(args, 2, "mark ADDRESS|PASSAGE MARK..., e.g. mark b3.1:E5 stacc or mark R1/b1-b4 stacc")
    try:
        marks = [MARK_ALIASES[m] for m in args[1:]]
    except KeyError as exc:
        raise MusicError(unknown_mark(exc.args[0])) from None
    several = parse_stretch(args[0]) is not None              # a stretch gives its notes the mark, and not its rests
    return change_notes(score, args[0], lambda part, e, pitch: _marked(part, e, marks, remove), rests=remove or not several)


def _marked(part: Part, e: Event, marks: list[str], remove: bool) -> Event:
    """The note with these marks, or without them."""
    if e.is_rest and any(m not in REST_MARKS for m in marks):
        raise NotHere("a rest takes only a fermata, a breath mark or a caesura")
    if not remove and any(m.startswith("arpeggio") for m in marks):
        across = any(m.endswith("across") or "across-" in m for m in marks)
        if len(e.heads) < 2 and not (across and any(x.heads and not x.grace and x.onset == e.onset and x.id != e.id for x in part.events)):
            raise NotHere("an arpeggio needs a chord")
    if remove:
        shapes = [m for m in marks if m in ("fermata", "breath", "caesura")]          # the plain name takes any shape
        new = tuple(m for m in e.marks if m not in marks and m.split("-")[0] not in shapes)
    else:
        # one tremolo, arpeggio sign, fermata, breath mark and caesura at a time: a new one replaces the old
        families = {m.rstrip("1234").split("-")[0] for m in marks if m.startswith(("tremolo", "arpeggio", "fermata", "breath", "caesura"))}
        kept = tuple(m for m in e.marks if (m.rstrip("1234").split("-")[0] not in families
                                            and not (m in BOWINGS and any(x in BOWINGS for x in marks))) or m in marks)
        new = ordered_marks(kept + tuple(m for m in marks if m not in kept))
    look = tuple(row for row in e.look if (row[0] not in SIDED_MARKS or row[0] in new) and (row[0] != "point" or "marcato" in new)
                 and (row[0] not in ORNAMENT_ACCIDENTALS or any(m in new for m in ORNAMENT_ACCIDENTALS[row[0]])))
    return replace(e, marks=new, look=look)


LOOK_KINDS = {"dyn": ("dynamic", "other-dynamics"), "text": ("text",), "chord": ("chord",), "figured-bass": ("figured-bass",),
              "glissando": ("gliss",), **{k: (k,) for k in ("slur", "cresc", "dim", "pedal", "gliss", "slide", "rit", "accel", "rall", "dashes")}}


def _look_target(score: Score, args: list[str]):
    """((part, field, object), the other arguments) for the direction or line that the first arguments name, by its
    id or as `slur b1.1`; (None, args) when they name a note."""
    if re.fullmatch(r"[ds]\d{6,}", args[0]):
        number = int(args[0][1:])
        found = [(p, field, x) for p in score.parts for field in (("directions",) if args[0][0] == "d" else ("spans",))
                 for x in getattr(p, field) if x.id == number]
        if not found:
            raise MusicError(f"no mark {args[0]}; `clefcore view FILE notation,graphics` lists the ids")
        return found[0], args[1:]
    if args[0] not in LOOK_KINDS or len(args) < 2:
        return None, args
    kinds, a = LOOK_KINDS[args[0]], parse_address(args[1])
    at = position(score, a)
    lane = a.lane or Lane(None, None, None)
    found = [(p, field, x) for p in score.parts if not a.part or p.id == a.part
             for field in ("directions", "spans") for x in getattr(p, field)
             if x.kind in kinds and (x.at if field == "directions" else x.start) == at
             and (not lane.staff or x.staff == lane.staff)
             and (field == "directions" or not lane.voice or x.voice in (0, lane.voice))]
    if not found:
        raise MusicError(f"no {args[0]} starts at {args[1]}")
    if len(found) > 1:
        raise MusicError(f"{len(found)} of them start at {args[1]}; name one by its id, which `clefcore view FILE notation,graphics` lists")
    return found[0], args[2:]


def _with_look(score: Score, target, name: str, value: str) -> Score:
    part, field, x = target
    new = replace(x, look=choose(x.look, name, value))
    return score.with_part(replace(part, **{field: tuple(new if y is x else y for y in getattr(part, field))}))


def _choice(text: str, values: tuple[str, ...], usage: str) -> str:
    if text in ("auto", "off"):
        return ""
    if text not in values:
        raise MusicError(usage)
    return text


def cmd_stem(score: Score, args: list[str]) -> Score:
    """stem ADDRESS|PASSAGE up|down|none|double|auto."""
    usage = f"stem ADDRESS|PASSAGE {'|'.join(STEMS)}|auto, e.g. stem b3.1 up or stem R1/b1-b4 up"
    _need(args, 2, usage)
    value = _choice(args[1], STEMS, usage) if len(args) == 2 else _choice("", (), usage)
    whole = score.ticks(Q(4))

    def change(part: Part, e: Event, pitch) -> Event:
        if value and not e.grace and e.duration >= whole:
            raise NotHere("a whole note has no stem")
        return replace(e, look=choose(e.look, "stem", value))
    return change_notes(score, args[0], change)


def cmd_place(score: Score, args: list[str]) -> Score:
    """place d000024|s000025 above|below|auto; place ADDRESS MARK above|below|auto."""
    usage = ("place KIND ADDRESS above|below|auto for words, a dynamic or a line, e.g. place dyn b1.1 above; "
             "place ADDRESS|PASSAGE MARK above|below|auto for a sign on a note, e.g. place b3.1 stacc below")
    _need(args, 2, usage)
    named = args[0]
    target, args = _look_target(score, args)
    if target:
        x = target[2]
        if target[1] == "spans" and x.kind not in SIDED_SPANS:
            raise MusicError(f"{named} ({x.kind}) has no side to choose; these have: {', '.join(SIDED_SPANS)}")
        value = _choice(args[0], SIDES, usage) if len(args) == 1 else _choice("", (), usage)
        return _with_look(score, target, "placement", "" if value == usual_side(x.kind) else value)
    if len(args) != 3:
        raise MusicError(usage)
    if args[1] in HEAD_SIDES:
        return _place_on_heads(score, args[0], args[1], _choice(args[2], SIDES, usage))
    if args[1] == "tuplet":
        return _tuplet_look(score, args[0], "tuplet", _choice(args[2], SIDES, usage))
    mark, value = MARK_ALIASES.get(args[1]), _choice(args[2], SIDES, usage)
    if mark not in SIDED_MARKS:
        raise MusicError(f"{args[1]!r} has no side to choose; these have: {', '.join((*SIDED_MARKS, *HEAD_SIDES, 'tuplet'))}")

    def change(part: Part, e: Event, pitch) -> Event:
        if mark not in e.marks:
            raise NotHere(f"no {mark} there; `mark {args[0]} {args[1]}` adds it")
        return replace(e, look=choose(e.look, mark, value))
    return change_notes(score, args[0], change, rests=True)


def _place_on_heads(score: Score, address: str, name: str, value: str) -> Score:
    """The side of the ties or finger numbers of a note: of the one whose pitch is given, or of all."""
    def change(part: Part, e: Event, pitch) -> Event:
        have = [h for h in e.heads if (h.tie or h.tie_open if name == "tie" else h.fingering) and pitch in (None, h.pitch)]
        if not have:
            raise NotHere(f"no {name} at {address}")
        return replace(e, heads=tuple(replace(h, look=choose(h.look, name, value)) if h in have else h for h in e.heads))
    return change_notes(score, address, change)


def cmd_line(score: Score, args: list[str]) -> Score:
    """line slur ADDRESS|s000025 solid|dashed|dotted|wavy|auto; line pedal ADDRESS line|signs|sign|sign-line|auto."""
    usage = (f"line KIND ADDRESS {'|'.join(LINES)}|auto, e.g. line slur b1.1 dashed (a slur, a hairpin, a glissando or a slide), or "
             f"line pedal ADDRESS {'|'.join(PEDALS)}|auto")
    _need(args, 2, usage)
    named = args[0]
    target, args = _look_target(score, args)
    if not target or len(args) != 1:
        raise MusicError(usage)
    kind = target[2].kind
    value = _choice(args[0], PEDALS if kind == "pedal" else LINES, usage)
    if kind not in LINED_SPANS or kind in WORD_LINES and target[2].text:
        raise MusicError(f"{named} ({kind}) has one kind of line only; these can change: {', '.join(LINED_SPANS)}")
    return _with_look(score, target, "line", "" if value == LINED_SPANS[kind] else value)


def cmd_color(score: Score, args: list[str]) -> Score:
    """color ADDRESS[:PITCH]|PASSAGE|d000024|s000025 #RRGGBB|auto."""
    usage = "color ADDRESS[:PITCH]|PASSAGE #RRGGBB|auto, e.g. color b3.1:E5 #C00000, or color KIND ADDRESS, e.g. color dyn b1.1 #0000C0"
    _need(args, 2, usage)
    named = args[0]
    target, args = _look_target(score, args)
    args = [named, *args] if target else args
    if len(args) != 2 or not (args[1] in ("auto", "off") or re.fullmatch(r"#[0-9A-Fa-f]{6}", args[1])):
        raise MusicError(usage)
    value = colour(args[1])
    if target:
        if target[2].kind in ("chord", "figured-bass", "trill", "tremolo", "beam"):
            raise MusicError(f"{args[0]} ({target[2].kind}) cannot have a colour")
        return _with_look(score, target, "color", value)
    return change_notes(score, args[0], _on_heads(lambda h: replace(h, look=choose(h.look, "color", value))))


def cmd_words(score: Score, args: list[str], name: str) -> Score:
    """font KIND ADDRESS|ID bold|italic|bold-italic|auto; frame KIND ADDRESS|ID rectangle|circle|...|auto."""
    values = FONTS if name == "font" else FRAMES
    usage = f"{name} text ADDRESS {'|'.join(values)}|auto, e.g. {name} text b1.1 {values[0]} (words, or rit, accel, rall)"
    _need(args, 2, usage)
    named = args[0]
    target, args = _look_target(score, args)
    if not target or len(args) != 1:
        raise MusicError(usage)
    if target[2].kind not in WORDED or target[2].kind in ("cresc", "dim") and not target[2].text:
        raise MusicError(f"{named} ({target[2].kind}) has no words; these have: {', '.join(WORDED)}")
    return _with_look(score, target, name, _choice(args[0], values, usage))


def cmd_spelling(score: Score, args: list[str]) -> Score:
    """spelling chord ADDRESS TEXT|auto: what is printed after the root of a chord symbol."""
    usage = 'spelling chord ADDRESS TEXT|auto, e.g. spelling chord b1.1 "mi7" (after the root; "" prints nothing there)'
    _need(args, 2, usage)
    target, args = _look_target(score, args)
    if not target or len(args) != 1 or target[2].kind != "chord":
        raise MusicError(usage)
    return _with_look(score, target, "spelling", "" if args[0] == "auto" else args[0] or " ")


def cmd_point(score: Score, args: list[str]) -> Score:
    """point ADDRESS down|auto: where the marcato of a note points."""
    usage = "point ADDRESS down|auto, e.g. point b3.1 down (the marcato on the note there)"
    _need(args, 2, usage)
    value = "" if args[1:] == ["up"] else _choice(args[1], ("down",), usage) if len(args) == 2 else _choice("", (), usage)

    def change(part: Part, e: Event, pitch) -> Event:
        if "marcato" not in e.marks:
            raise NotHere(f"no marcato there; `mark {args[0]} marc` adds it")
        return replace(e, look=choose(e.look, "point", value))
    return change_notes(score, args[0], change)


def cmd_size(score: Score, args: list[str]) -> Score:
    """size ADDRESS|PASSAGE small|auto: small notes that are played, as in a cadenza."""
    usage = "size ADDRESS|PASSAGE small|auto, e.g. size violin/b5-b6 small (notes and rests drawn small, and played)"
    _need(args, 2, usage)
    value = _choice(args[1], SIZES, usage) if len(args) == 2 else _choice("", (), usage)
    where = _whole_bar(args[0])

    def change(part: Part, e: Event, pitch) -> Event:
        if e.whole_bar and parse_stretch(where):
            raise NotHere("a rest for the whole bar is never small")
        return replace(e, look=choose(e.look, "size", value))
    return change_notes(score, where, change, rests=True)


def _whole_bar(text: str) -> str:
    """`b5` as the stretch b5-b5, for the commands where a bar alone stands for all its notes."""
    m = re.fullmatch(r"((?:[A-Za-z0-9.-]+/)?b(\d+))", text)
    return f"{text}-b{m[2]}" if m else text


def cmd_hide(score: Score, args: list[str]) -> Score:
    """hide ADDRESS[:PITCH]|PASSAGE [off]: notes and rests that are not printed. The notes are still played, checked and counted."""
    usage = "hide ADDRESS[:PITCH]|PASSAGE [off], e.g. hide violin/b3.1, or hide R2/b1-b4 (a bar alone, such as R2/b3, is all it holds)"
    _need(args, 1, usage)
    if len(args) > 2 or args[1:] not in ([], ["off"]):
        raise MusicError(usage)
    value = "" if args[1:] else "yes"
    on_heads = _on_heads(lambda h: replace(h, look=choose(h.look, "hidden", value)))
    return change_notes(score, _whole_bar(args[0]), lambda part, e, pitch: on_heads(part, e, pitch) if e.heads else replace(e, hidden=bool(value)), rests=True,
                        graces=True)


def cmd_rest(score: Score, args: list[str]) -> Score:
    """rest ADDRESS|PASSAGE hidden|shown: whether rests are printed. The voice still fills its bar."""
    usage = "rest ADDRESS|PASSAGE hidden|shown, e.g. rest R2/b3.2 hidden or rest R2/b1-b4 hidden (a bar alone, such as R2/b3, is all its rests)"
    _need(args, 2, usage)
    if len(args) > 2 or args[1] not in ("hidden", "shown"):
        raise MusicError(usage)
    return change_notes(score, _whole_bar(args[0]), lambda part, e, pitch: replace(e, hidden=args[1] == "hidden"), rests=True, notes=False)


def cmd_cross_staff(score: Score, args: list[str]) -> Score:
    """cross-staff ADDRESS|PASSAGE yes|auto: notes that stay in their voice and are drawn on the other staff."""
    usage = "cross-staff ADDRESS|PASSAGE yes|auto, e.g. cross-staff L/b3.2 yes (the note stays in its voice and is drawn on the other staff)"
    _need(args, 2, usage)
    value = _choice(args[1], CROSS, usage) if len(args) == 2 else _choice("", (), usage)
    where = _whole_bar(args[0])
    ends = parse_stretch(where)
    if ends and any(p.staves == 2 and ends[0].part in (None, p.id) for p in score.parts) and ends[0].lane is None:
        raise MusicError("name the staff whose notes are drawn on the other one, e.g. cross-staff L/b3 yes")

    def change(part: Part, e: Event, pitch) -> Event:
        if part.staves != 2:
            raise NotHere(f"{part.id} has one staff; cross-staff is for a part with two staves, such as a piano")
        if e.whole_bar and value:
            raise NotHere("a rest for the whole bar stays on its staff")
        return replace(e, look=choose(e.look, "cross-staff", value))
    return change_notes(score, where, change, rests=ends is None)


def cmd_tuplet_look(score: Score, args: list[str], name: str) -> Score:
    """bracket ADDRESS yes|no|auto, tuplet-number ADDRESS none|actual|both|auto, tuplet-note ADDRESS actual|both|auto."""
    values = {"bracket": BRACKETS, "tuplet-number": TUPLET_NUMBERS, "tuplet-note": TUPLET_NOTES}[name]
    usage = f"{name} ADDRESS {'|'.join(values)}|auto, e.g. {name} b3.1 {values[-1]} (the tuplet of the note there)"
    _need(args, 2, usage)
    value = _choice(args[1], values, usage) if len(args) == 2 else _choice("", (), usage)
    return _tuplet_look(score, args[0], name, "" if (name, value) == ("tuplet-number", "actual") else value)


def _tuplet_look(score: Score, address: str, name: str, value: str) -> Score:
    """A choice about the tuplet that the note there belongs to, kept with its first note."""
    (part, e), = _events_at(score, parse_address(address), need_notes=False)
    index = score.bar_of(e.onset)
    bar = score.bars[index]
    lane = [x for x in part.lane(e.staff, e.voice) if bar.start <= x.onset < bar.end]
    tuplets, _ = lane_groups(lane, [t for t in part.tuplets if (t.staff, t.voice) == (e.staff, e.voice)
                                    and bar.start <= t.start < bar.end], score.tpq)
    if e.id not in tuplets:
        raise MusicError("no tuplet at that position")
    first = next(x for x in reversed(lane) if x.onset <= e.onset and any(row[0] == "start" for row in tuplets.get(x.id, ((), (), ()))[2]))
    return _replace_event(score, part, first, replace(first, look=choose(first.look, name, value)))


def cmd_head_detail(score: Score, args: list[str], field: str) -> Score:
    """fingering ADDRESS[:PITCH] N|off; notehead ADDRESS[:PITCH] NAME|off."""
    usage = {"fingering": "fingering ADDRESS[:PITCH]|PASSAGE FINGER|off, e.g. fingering b3.1:C5 2 (fingers 0 to 5)",
             "notehead": f"notehead ADDRESS[:PITCH]|PASSAGE NAME|off, e.g. notehead b3.1 diamond ({', '.join(NOTEHEADS)})"}[field]
    _need(args, 2, usage)
    value = "" if args[1] == "off" else args[1]
    if len(args) > 2 or (field == "fingering" and value not in ("", "0", "1", "2", "3", "4", "5")) or \
            (field == "notehead" and value and value not in NOTEHEADS):
        raise MusicError(usage)
    return change_notes(score, args[0], _on_heads(lambda h: replace(h, **{field: value}, look=h.look if value else choose(h.look, field, ""))))


def cmd_velocity(score: Score, args: list[str]) -> Score:
    """velocity ADDRESS[:PITCH] N|off: how loud a note (or one note of a chord) is played."""
    usage = "velocity ADDRESS[:PITCH]|PASSAGE N|off, e.g. velocity b3.1:E5 100 (1 to 127; off: from the dynamics)"
    _need(args, 2, usage)
    if len(args) > 2 or not (args[1] == "off" or (args[1].isdigit() and 1 <= int(args[1]) <= 127)):
        raise MusicError(usage)
    value = 0 if args[1] == "off" else int(args[1])
    return change_notes(score, args[0], _on_heads(lambda h: replace(h, velocity=value)))


def _mark_alias(mark: str, choices: dict | None = None, usage: str = ""):
    """A command that is a `mark`: ornament b3.1 trill, arpeggio b3.1 up, tremolo b3.1 3, breath b3.1..."""
    def run(score: Score, args: list[str]) -> Score:
        if choices is None:
            _need(args, 1, usage)
            if len(args) > 1:
                raise MusicError(usage)
            return cmd_mark(score, [args[0], mark])
        _need(args, 1, usage)
        key = args[1] if len(args) > 1 else ""
        if len(args) > 2 or key not in choices:
            raise MusicError(usage)
        return cmd_mark(score, [args[0], choices[key]])
    return run


_ACCIDENTAL_NAMES = {**{x: x for x in ACCIDENTALS}, "bb": "double-flat", "b": "flat", "n": "natural", "#": "sharp", "##": "double-sharp", "x": "double-sharp"}


def cmd_ornament(score: Score, args: list[str]) -> Score:
    """ornament ADDRESS NAME [ACCIDENTAL [ACCIDENTAL|above|below]]: a sign, with the accidentals of the notes it adds."""
    usage = ("ornament ADDRESS trill|mordent|upper-mordent|turn|inverted-turn [ACCIDENTAL], e.g. ornament b3.1 trill, ornament b3.1 trill flat, "
             "or ornament b3.1 turn flat sharp (above and below)")
    _need(args, 2, usage)
    name, rest = {"prall": "upper-mordent"}.get(args[1], args[1]), args[2:]
    sides = [side for side, names in ORNAMENT_ACCIDENTALS.items() if name in names]
    if not sides or len(rest) > 2:
        raise MusicError(usage)
    if len(rest) == 2 and rest[1] in ("above", "below"):
        if f"accidental-{rest[1]}" not in sides:
            raise MusicError(f"the {name} plays no note {rest[1]} its own")
        sides, rest = [f"accidental-{rest[1]}"], rest[:1]
    if len(rest) > len(sides) or any(x not in _ACCIDENTAL_NAMES for x in rest):
        raise MusicError(f"{usage}; accidentals: {', '.join(ACCIDENTALS)}")

    def change(part: Part, e: Event, pitch) -> Event:
        e = _marked(part, e, [name], False)
        look = e.look
        for side, names in ORNAMENT_ACCIDENTALS.items():
            if name in names:
                look = choose(look, side, _ACCIDENTAL_NAMES[rest[sides.index(side)]] if side in sides[:len(rest)] else "")
        return replace(e, look=look)
    return change_notes(score, args[0], change)


def cmd_arpeggio(score: Score, args: list[str]) -> Score:
    """arpeggio ADDRESS [up|down|bracket] [across]: across writes one sign over every note of the part at that place."""
    usage = "arpeggio ADDRESS [up|down|bracket] [across], e.g. arpeggio b3.1, or arpeggio piano/b3.1 across for one sign over both staves"
    _need(args, 1, usage)
    rest = list(args[1:])
    across = "across" in rest
    if across:
        rest.remove("across")
    if len(rest) > 1 or rest and rest[0] not in ("up", "down", "bracket"):
        raise MusicError(usage)
    shape = rest[0] if rest else ""
    mark = "arpeggio-bracket" + ("-across" if across else "") if shape == "bracket" else \
        "arpeggio" + ("-across" if across else "") + (f"-{shape}" if shape else "")
    if not across:
        return cmd_mark(score, [args[0], mark])
    a = parse_address(args[0])
    at = position(score, a)
    pid = a.part or (a.lane.part if a.lane else None)
    parts = [score.part(pid)] if pid or len(score.parts) == 1 else \
        [p for p in score.parts if any(e.heads and e.onset == at for e in p.events)]
    if len(parts) != 1:
        raise MusicError(f"name the part, e.g. arpeggio {score.parts[0].id}/{args[0]} across")
    notes = [e for e in parts[0].events if e.heads and not e.grace and e.onset == at and "cue" not in e.marks]
    if len(notes) < 2:
        raise MusicError("only one voice has notes there; leave out `across`")
    for e in notes:
        score = _replace_event(score, score.part(parts[0].id), e, replace(e, marks=ordered_marks(
            tuple(m for m in e.marks if not m.startswith("arpeggio")) + (mark,))))
    return score


def cmd_tremolo(score: Score, args: list[str]) -> Score:
    """tremolo ADDRESS STROKES: a single-note tremolo of STROKES (1 to 4) strokes on that note.
    tremolo START END [STROKES]: a two-note tremolo joining the notes at START and END, played as
    STROKES strokes (3 unless told otherwise)."""
    usage = ("tremolo ADDRESS STROKES, e.g. tremolo b3.1 3 (1 to 4 strokes); "
             "tremolo START END [STROKES], e.g. tremolo b3.1 b4.1 3 (two-note tremolo)")
    if len(args) == 2 and args[1] in ("1", "2", "3", "4"):
        return cmd_mark(score, [args[0], f"tremolo{args[1]}"])          # a single note
    if len(args) in (2, 3):
        strokes = args[2] if len(args) == 3 else "3"
        if strokes not in ("1", "2", "3", "4"):
            raise MusicError(usage)
        a, b = parse_address(args[0]), parse_address(args[1])
        if b.lane is None and b.part is None:
            b = replace(b, lane=a.lane, part=a.part)
        (first_part, first), = _events_at(score, a)
        (last_part, last), = _events_at(score, b)
        if last_part.id != first_part.id:
            raise MusicError("a two-note tremolo joins notes of one part")
        if (last.staff, last.voice) != (first.staff, first.voice):
            raise MusicError("a two-note tremolo joins notes of one voice")
        start, end = first.onset, last.onset
        if end <= start:
            raise MusicError("the tremolo must end after it starts")
        score, (sid,) = score.new_ids("s")
        part = score.part(first_part.id)
        spans = sorted(part.spans + (Span(sid, "tremolo", first.staff, first.voice, start, end, text=strokes),),
                       key=span_order)
        return score.with_part(replace(part, spans=tuple(spans)))
    raise MusicError(usage)


def cmd_beam(score: Score, args: list[str]) -> Score:
    """beam START END: beam the notes from START to END together, overriding the meter's grouping.
    A beam stays within one bar and joins notes of one voice; it replaces any beam it overlaps."""
    usage = "beam START END, e.g. beam b3.1 b3.4 (beam those notes together)"
    if len(args) != 2:
        raise MusicError(usage)
    a, b = parse_address(args[0]), parse_address(args[1])
    if b.lane is None and b.part is None:
        b = replace(b, lane=a.lane, part=a.part)
    (first_part, first), = _events_at(score, a)
    (last_part, last), = _events_at(score, b)
    if last_part.id != first_part.id:
        raise MusicError("a beam joins notes of one part")
    if (last.staff, last.voice) != (first.staff, first.voice):
        raise MusicError("a beam joins notes of one voice")
    start, end = first.onset, last.onset
    if end <= start:
        raise MusicError("the beam must end after it starts")
    if score.bar_of(start) != score.bar_of(end):
        raise MusicError("a beam stays within one bar")
    score, (sid,) = score.new_ids("s")
    part = score.part(first_part.id)
    lane = (first.staff, first.voice)
    # a new beam replaces the beams it overlaps, so two beams never share a note
    spans = tuple(s for s in part.spans if not (s.kind == "beam" and (s.staff, s.voice) == lane
                                                and s.start < end and start < s.end))
    spans = sorted(spans + (Span(sid, "beam", first.staff, first.voice, start, end),), key=span_order)
    return score.with_part(replace(part, spans=tuple(spans)))


def cmd_pitch(score: Score, args: list[str]) -> Score:
    _need(args, 2, "pitch ADDRESS:OLD NEW, e.g. pitch b4.2:E4 Eb4")
    a = parse_address(args[0])
    if not a.pitch:
        raise MusicError("name the note to change, e.g. b4.2:E4")
    new = parse_pitch(args[1])
    (part, e), = _events_at(score, a)
    if new in [h.pitch for h in e.heads] and new != a.pitch:
        raise MusicError(f"the chord already holds {new.name}")
    heads = tuple(sorted((replace(h, pitch=new, tie=False, tie_staff=0, tie_voice=0) if h.pitch == a.pitch and new != h.pitch else h for h in e.heads),
                         key=lambda h: h.pitch.midi))
    if new == a.pitch:
        return score
    score = _replace_event(score, part, e, replace(e, heads=heads))
    return score if e.grace else _untie_into(score, part.id, e, a.pitch)      # ties reach the main note


def _untie_into(score: Score, pid: str, e: Event, pitch) -> Score:
    """Clear a tie on the previous chord that pointed at a pitch that no longer exists."""
    from .primitives import untie_into
    return untie_into(score, pid, e, pitch)


def cmd_delete(score: Score, args: list[str]) -> Score:
    _need(args, 1, "delete ADDRESS[:PITCH] (a note of a chord, or the whole chord, becomes a rest)")
    a = parse_address(args[0])
    if args[1:] == ["--shift"]:
        from .inbar import delete_and_shift
        (part, e), = _events_at(score, a, need_notes=False)
        if a.pitch and len(e.heads) > 1:
            raise MusicError("the other notes of the chord stay, so nothing moves; leave out --shift")
        return delete_and_shift(score, part.id, e)
    if args[1:]:
        raise MusicError("delete ADDRESS[:PITCH] [--shift]")
    (part, e), = _events_at(score, a)
    if e.grace:
        heads = tuple(h for h in e.heads if a.pitch and h.pitch != a.pitch)
        score = _replace_event(score, part, e, replace(e, heads=heads) if heads else None)
        return score if heads or e.grace == "after" else _without_grace_slurs(score, part.id, e)
    if a.pitch and len(e.heads) > 1:
        new = replace(e, heads=tuple(h for h in e.heads if h.pitch != a.pitch))
    else:
        new = Event(e.id, e.staff, e.voice, e.onset, e.duration)
        if not _ok(score.quarters(e.duration)):
            raise MusicError("cannot turn this note into a rest")
    score = _replace_event(score, part, e, new)
    if new.is_rest:
        part = score.part(part.id)
        lane = (e.staff, e.voice)
        spans = tuple(s for s in part.spans if not (s.kind in NOTE_SPANS and (
            ((s.staff, s.voice) == lane and s.start == e.onset) or
            (s.end_lane == lane and s.end == e.onset))))
        events = tuple(x for x in part.events if not (x.grace and (x.staff, x.voice) == lane and x.onset == e.onset))
        score = score.with_part(replace(part, spans=spans, events=events))
    for h in e.heads:
        if not a.pitch or h.pitch == a.pitch:
            score = _untie_into(score, part.id, e, h.pitch)
    return score


def cmd_tie(score: Score, args: list[str], on: bool = True) -> Score:
    _need(args, 1, "tie ADDRESS[:PITCH] [to VOICE] (ties to the same pitch in the next chord, of its own "
                   "voice or of VOICE, e.g. tie b1.4:C5 to 12), or tie ADDRESS[:PITCH] from-before")
    a = parse_address(args[0])
    (part, e), = _events_at(score, a)
    if not on and args[1:] == ["--chain"]:
        from .primitives import untie
        from ..score.model import main_at, tie_target
        index = main_at(part)
        edges = []
        for source in part.events:
            if source.grace:
                continue
            for head in source.heads:
                if head.tie:
                    dest = tie_target(index, source, head)
                    if dest is not None:
                        pitch = next(h.pitch for h in dest.heads if h.pitch.midi == head.pitch.midi)
                        edges.append(((source.id, head.pitch), (dest.id, pitch)))
        adjacent = {}
        for x, y in edges:
            adjacent.setdefault(x, []).append(y)
            adjacent.setdefault(y, []).append(x)
        connected = {(e.id, h.pitch) for h in e.heads if not a.pitch or h.pitch == a.pitch}
        pending = list(connected)
        while pending:
            for node in adjacent.get(pending.pop(), ()):
                if node not in connected:
                    connected.add(node)
                    pending.append(node)
        return untie(score, part.id, (x for x, y in edges if x in connected))
    if on and args[1:] == ["from-before"]:
        if e.grace or e.onset not in {b.start for b in score.bars}:
            raise MusicError("only a note at the start of a bar can receive a tie over a repeat, as in a second ending")
        return _replace_event(score, part, e, replace(e, heads=tuple(replace(h, tie_stop=True) if a.pitch in (None, h.pitch) else h
                                                                     for h in e.heads)))
    target = (0, 0)
    if len(args) > 1:
        if not on or len(args) != 3 or args[1] != "to":
            raise MusicError("tie ADDRESS[:PITCH] to VOICE, e.g. tie b1.4:C5 to 12 or tie R/b2.3 to L1")
        lane = parse_lane(args[2])
        target = (lane.staff if lane.staff != e.staff else 0, lane.voice if lane.voice != e.voice else 0)
    heads = tuple(replace(h, tie=on, tie_staff=target[0] if on else 0, tie_voice=target[1] if on else 0, tie_open=False,
                          tie_stop=h.tie_stop and (on or h.tie or h.tie_open))
                  if not a.pitch or h.pitch == a.pitch else h for h in e.heads)
    return _replace_event(score, part, e, replace(e, heads=heads))


def cmd_courtesy(score: Score, args: list[str]) -> Score:
    """courtesy ADDRESS[:PITCH] [cautionary|editorial|plain|off]: show the accidental although the key or the
    bar already says it (cautionary: in parentheses; editorial: in brackets; plain: without either)."""
    _need(args, 1, "courtesy ADDRESS[:PITCH] [cautionary|editorial|plain|off], e.g. courtesy b5.1:F#5")
    kind = args[1] if len(args) > 1 else "cautionary"
    if len(args) > 2 or kind not in ("cautionary", "editorial", "plain", "off"):
        raise MusicError("courtesy ADDRESS[:PITCH] [cautionary|editorial|plain|off], e.g. courtesy b5.1:F#5 editorial")
    value = "" if kind == "off" else kind
    return change_notes(score, args[0], _on_heads(lambda h: replace(h, courtesy=value)))


def cmd_meter(score: Score, args: list[str]) -> Score:
    _need(args, 2, "meter bN METER, e.g. meter b1 3/4 (written bars are laid out again up to the next meter change)")
    a = parse_address(args[0])
    hidden, forced, flags = "--hidden" in args, "--force" in args, [x for x in args[2:] if x not in ("--hidden", "--force")]
    if hidden and forced:
        raise MusicError("--force prints a meter that is in force already, and --hidden prints none: use one of them")
    if flags not in ([], ["--keep-bars"], ["--pad-bars"]) or args[1].startswith("--"):
        raise MusicError("meter bN METER [--keep-bars | --pad-bars] [--hidden | --force]")
    index = _bar_of(score, args[0], "a meter changes")
    meter, now = replace(parse_meter(args[1]), hidden=hidden, forced=forced), score.meter_at(index)
    if meter.free and (hidden or flags):
        raise MusicError("without a meter every bar keeps its length and nothing is printed: use `free`, or `X` for a large X, alone")
    if not flags and (meter != now or forced or dict(score.meters).get(index, meter).forced) \
            and replace(meter, hidden=now.hidden, symbol=now.symbol) == now and meter.free == now.free:
        return replace(score, meters=tuple(sorted({**dict(score.meters), index: meter}.items())))      # only the sign changes
    return _set_meter(score, a, meter, flags)


def _set_meter(score: Score, a: Address, meter, flags: list[str]) -> Score:
    """The meter from a bar to the next meter change. The batch takes out the signs that then say what is in
    force already."""
    full = score.ticks(meter.length)
    score.ticks(meter.beat)                         # a beat of every meter is whole ticks
    index = score.bar_index(a.bar)
    if meter.free:                                  # the bars stay as they are
        return replace(score, meters=tuple(sorted({**dict(score.meters), index: meter}.items())))
    if score.has_pickup and index == 0:
        index = 1 if a.bar != score.bars[0].number else 0
    if flags:
        stop = next((i for i, _ in score.meters if i > index), len(score.bars))
        for bar in score.bars[index:stop]:
            if bar.length > full:
                raise MusicError(f"b{bar.number} is longer than {meter.text}; omit {flags[0]} to rebar")
        meters = dict(score.meters)
        meters[index] = meter
        changed = replace(score, meters=tuple(sorted(meters.items())))
        if flags[0] == "--pad-bars":
            return _pad_bars(changed, max(index, int(score.has_pickup)), stop, full)
        return changed
    stop = next((i for i, _ in score.meters if i > index), len(score.bars))
    start, end = score.bars[index].start, score.bars[stop - 1].end
    if any(not e.is_rest and start <= e.onset < end for p in score.parts for e in p.events):
        return _rebar(score, index, meter)
    # no notes in these bars: they keep their number and get the new length, and what follows moves
    bars, t = list(score.bars[:index]), start
    for k, b in enumerate(score.bars[index:], index):
        length = b.length if k >= stop else full if not (k == 0 and score.has_pickup) else min(b.length, full)
        bars.append(replace(b, start=t, length=length))
        t += length
    delta, beat = t - score.end, score.ticks(meter.beat)

    def moved(at: int, inside: bool = False) -> int:
        """The same place in the bar. When the bar is too short: the next bar line, or `inside` it the last beat."""
        if at >= end or at <= start:
            return at + delta if at >= end else at
        k = score.bar_of(at)
        off = at - score.bars[k].start
        if off < bars[k].length:
            return bars[k].start + off
        return bars[k].start + (max(0, bars[k].length - beat) if inside else bars[k].length)

    def put(d: Direction) -> Direction:
        return replace(d, at=moved(d.at, d.at != score.end) if home(d) == d.at else bars[score.bar_of(home(d))].end)

    def rows(changes):
        return tuple(sorted({moved(at): x for at, x in changes}.items()))
    parts = []
    for p in score.parts:
        if any(e.marks for e in p.events if start <= e.onset < end):
            say(("rests", p.id), f"the signs over the rests of {p.id} from b{score.bars[index].number} to b{score.bars[stop - 1].number} are gone")
        spans = (replace(s, start=moved(s.start), end=moved(s.end)) for s in p.spans)
        parts.append(replace(p, events=tuple(replace(e, onset=e.onset + delta) if e.onset >= end else e
                                             for e in p.events if not start <= e.onset < end),
                             spans=tuple(s for s in spans if s.start < s.end), directions=tuple(map(put, p.directions)),
                             tuplets=tuple(replace(x, start=moved(x.start), end=moved(x.end)) for x in p.tuplets if not start <= x.start < end),
                             clefs=tuple((at, st, clef) for (at, st), clef in sorted({(moved(at), st): c for at, st, c in p.clefs}.items())),
                             changes=rows(p.changes), transpositions=rows(p.transpositions), sounds=rows(p.sounds)))
    score = replace(score, bars=tuple(bars), parts=tuple(parts),
                    meters=tuple(sorted({**dict(score.meters), index: meter}.items())),
                    tempos=tuple(sorted({(x := replace(t, at=moved(t.at, True))).at: x for t in score.tempos}.values(), key=lambda t: t.at)))
    for p in score.parts:
        for staff in range(1, p.staves + 1):
            score = fill_rests(score, p.id, staff, 1, index, stop - 1)
    return score


def _pad_bars(score: Score, first: int, stop: int, full: int) -> Score:
    """Insert silence at short bar ends in one pass, keeping all bar indices."""
    bars, padding = [], {}
    shift = 0
    for i, bar in enumerate(score.bars):
        extra = full - bar.length if first <= i < stop else 0
        bars.append(replace(bar, start=bar.start + shift, length=bar.length + extra) if shift or extra else bar)
        if extra:
            padding[bar.end] = i
            shift += extra
    if not padding:
        return score
    layout = replace(score, bars=tuple(bars))

    def moved(at):
        if at == score.end:
            return layout.end
        i = score.bar_of(at)
        return bars[i].start + (at - score.bars[i].start)

    def exclusive(at):
        # A stop at a bar line precedes the new silence. A note at the
        # same tick belongs to the following bar and moves with it.
        if at in padding:
            i = padding[at]
            return bars[i].start + score.bars[i].length
        return moved(at)

    next_id = score.next_id
    parts = []
    pieces = {}
    for part in score.parts:
        events = []
        for e in part.events:
            onset = moved(e.onset)
            if e.grace or e.end not in padding:
                events.append(e if onset == e.onset else replace(e, onset=onset))
                continue
            i = padding[e.end]
            if e.whole_bar:
                events.append(replace(e, onset=onset, duration=full))
                continue
            heads = tuple(replace(h, tie=False, tie_staff=0, tie_voice=0) if h.tie else h for h in e.heads)
            events.append(replace(e, onset=onset, heads=heads))
            at = onset + e.duration
            if i not in pieces:
                pieces[i] = rest_pieces(layout, i, at, bars[i].end)
            hidden = _lane_rests_hidden(part, e.staff, e.voice, score.bars[i].start, e.end)
            for duration in pieces[i]:
                events.append(Event(next_id, e.staff, e.voice, at, duration, hidden=hidden))
                next_id += 1
                at += duration
        spans = tuple(replace(s, start=moved(s.start),
                              end=moved(s.end) if s.kind in NOTE_SPANS else exclusive(s.end))
                      for s in part.spans)
        parts.append(replace(part, events=sorted_events(events), spans=spans,
                             directions=tuple(replace(d, at=moved(d.at) if home(d) == d.at else exclusive(d.at)) for d in part.directions),
                             clefs=tuple((moved(at), st, clef) for at, st, clef in part.clefs),
                             changes=tuple((moved(at), name) for at, name in part.changes),
                             transpositions=tuple((moved(at), t) for at, t in part.transpositions),
                             sounds=tuple((moved(at), x) for at, x in part.sounds),
                             tuplets=tuple(replace(t, start=moved(t.start), end=exclusive(t.end)) for t in part.tuplets)))
    return replace(layout, parts=tuple(parts), next_id=next_id,
                   tempos=tuple(replace(t, at=moved(t.at)) for t in score.tempos))


def _lane_rests_hidden(part: Part, staff: int, voice: int, start: int, end: int) -> bool:
    rests = [e for e in part.window(staff, voice, start, end) if e.is_rest]
    return bool(rests) and all(e.hidden for e in rests) if voice > 1 else False


def _rebar(score: Score, index: int, meter) -> Score:
    """A meter change over bars that hold notes: the bars from `index` to the next meter change
    are laid out again in the new meter. Notes keep their times; a note that crosses a new bar
    line is split and tied; the last bar is filled to a full bar and what follows moves."""
    first = index
    full = score.ticks(meter.length)
    if index == 0 and score.has_pickup:
        if score.bars[0].length > full:
            raise MusicError(f"the pickup is longer than a bar of {meter.text}")
        first = 1
    j = min([i for i, _ in score.meters if i > index] + [len(score.bars)])
    if first >= j:
        return replace(score, meters=tuple(sorted({**dict(score.meters), index: meter}.items())))
    old = score.bars
    r_start, r_end = old[first].start, old[j - 1].end
    count = -(-(r_end - r_start) // full)
    pad = count * full - (r_end - r_start)
    lines = [r_start + full * k for k in range(count + 1)]         # the new bar lines
    inner = set(lines[1:-1])

    def new_index(t: int, what: str, bar: Bar) -> int:
        if t not in lines:
            raise MusicError(f"the {what} of b{bar.number} would fall inside a bar of {meter.text}; "
                             f"remove it, or change the meter where it falls on a bar line")
        return first + lines.index(t)
    for p in score.parts:
        groups = [(t.start, t.end) for t in p.tuplets]
        for lane in {(e.staff, e.voice) for e in p.events}:        # runs of triplets and other tuplet values
            run = None
            for e in sorted((e for e in p.lane(*lane) if not e.grace), key=lambda e: e.onset):
                if plain(score.quarters(e.duration)) is None and not e.whole_bar:
                    run = (run[0], e.end) if run and run[1] == e.onset else (e.onset, e.end)
                    groups.append(run)
                else:
                    run = None
        for g0, g1 in groups:
            if r_start <= g0 < r_end and any(g0 < x < g1 for x in inner):
                bar = old[score.bar_of(g0)]
                raise MusicError(f"a tuplet in b{bar.number} would cross a bar line of {meter.text}; "
                                 f"rewrite it, or change the meter where it fits")
    # bars, and what is attached to bars
    new_bars = [Bar(old[first].number + k, lines[k], full) for k in range(count)]
    for k in range(first, j):
        b = old[k]
        if b.system_break or b.page_break:
            i = new_index(b.start, "layout break", b) - first
            new_bars[i] = replace(new_bars[i], system_break=b.system_break, page_break=b.page_break)
        if b.repeat_start:
            i = new_index(b.start, "start repeat", b) - first
            new_bars[i] = replace(new_bars[i], repeat_start=True)
        if b.repeat_end or b.barline != "regular":
            t = b.end if k < j - 1 else lines[-1]
            i = new_index(t, "end repeat" if b.repeat_end else f"{b.barline} bar line", b) - first - 1
            new_bars[i] = replace(new_bars[i], repeat_end=b.repeat_end, barline=b.barline)
    dn = count - (j - first)

    def move(i: int, what: str) -> int:
        if i < first:
            return i
        if i >= j:
            return i + dn
        return new_index(old[i].start, what, old[i])
    starts = {b.start: b for b in old[first:j]}
    for p in score.parts:
        for what, rows in (("instrument change", p.changes), ("transposition", p.transpositions), ("sound", p.sounds)):
            for at, _ in rows:
                if at in starts:
                    new_index(at, what, starts[at])

    def moved_signs(signs):                 # a sign that no longer covers whole bars goes; its music stays
        for k, n in signs:
            if k + n <= first or k >= j:
                yield (k if k < first else k + dn), n
            elif k >= first and k + n <= j and old[k].start in lines and (
                    end := old[k + n - 1].end if k + n < j else lines[-1]) in lines:
                yield first + lines.index(old[k].start), lines.index(end) - lines.index(old[k].start)
    score = replace(score, parts=tuple(
        replace(p, repeats=tuple(moved_signs(p.repeats)), keys=tuple((move(i, "key change"), k) for i, k in p.keys))
        if p.repeats or p.keys else p for p in score.parts))
    keys = tuple((move(i, "key change"), k) for i, k in score.keys)
    rehearsal = tuple((move(i, "rehearsal mark"), v) for i, v in score.rehearsal)
    jumps = tuple(replace(x, bar=move(x.bar, "jump")) for x in score.jumps)
    movements = tuple(replace(m, first=move(m.first, "movement")) for m in score.movements)
    voltas = tuple(replace(v, first=move(v.first, "volta"),
                           last=v.last + dn if v.last >= j else
                           (v.last if v.last < first else
                            new_index(old[v.last].end if v.last < j - 1 else lines[-1], "volta", old[v.last]) - 1))
                   for v in score.voltas)
    meters = tuple((i + dn if i >= j else i, m) for i, m in score.meters if not index <= i < j) + ((index, meter),)
    later = tuple(replace(b, number=b.number + dn, start=b.start + pad) for b in old[j:])
    hidden = {(p.id, st, v): _lane_rests_hidden(p, st, v, r_start, r_end)
              for p in score.parts for st, v in {(e.staff, e.voice) for e in p.events}}
    if pad:
        tied = [e for p in score.parts for e in p.events if e.end == r_end and any(h.tie for h in e.heads)]
        if tied and j < len(old):
            raise MusicError(f"{meter.text} leaves the last bar before b{old[j].number} short of "
                             f"{score.quarters(pad)} quarters, and a tie crosses into b{old[j].number}; change the meter there "
                             f"too, or untie the note")
        score = _shift_all(score, r_end, pad)
    score = replace(score, bars=old[:first] + tuple(new_bars) + later, meters=tuple(sorted(meters)), keys=keys,
                    rehearsal=rehearsal, jumps=jumps, movements=movements, voltas=voltas)
    # notes across the new bar lines are split and tied; rests are laid out again
    for p in score.parts:
        part = score.part(p.id)
        events = []
        later: dict[tuple[int, int, int], int] = {}              # where the last piece of a split note starts
        for e in part.events:
            if not r_start <= e.onset < r_end + pad or e.grace:
                events.append(e)
                continue
            if e.is_rest:                                        # laid out again, but for one with a sign that still fits
                if e.marks and not any(e.onset < x < e.end for x in inner) and (not e.whole_bar or e.duration == full):
                    events.append(e)
                elif e.marks:
                    say(("rests", p.id), f"the signs over the rests of {p.id} that no longer fit a bar of {meter.text} are gone")
                continue
            cuts = sorted({e.onset, e.end} | {x for x in inner if e.onset < x < e.end})
            pieces = []
            for a, b in zip(cuts, cuts[1:]):
                try:
                    pieces += [score.ticks(v) for v in split(score.quarters(b - a))] if not any(t.start <= a < t.end for t in part.tuplets
                                                      if (t.staff, t.voice) == (e.staff, e.voice)) else [b - a]
                except ValueError as exc:
                    raise MusicError(str(exc)) from None
            if len(pieces) == 1:
                events.append(replace(e, whole_bar=False) if e.whole_bar else e)
                continue
            later[e.staff, e.voice, e.onset] = e.end - pieces[-1]
            score, tied = in_pieces(score, e, pieces)
            events += tied
        if any(s.kind in ("gliss", "slide") and (s.staff, s.voice, s.start) in later for s in part.spans):       # they leave the last piece
            part = replace(part, spans=tuple(sorted((replace(s, start=later.get((s.staff, s.voice, s.start), s.start))
                                                     if s.kind in ("gliss", "slide") else s for s in part.spans), key=span_order)))
            score = score.with_part(part)
        score = _set_events(score, part, events)
        part = score.part(p.id)
        lanes = {(e.staff, e.voice) for e in part.events if r_start <= e.onset < r_end + pad} | \
                {(st, 1) for st in range(1, part.staves + 1)}
        for st, v in sorted(lanes):
            score = fill_rests(score, p.id, st, v, first, first + count - 1, hidden=hidden.get((p.id, st, v), False))
    return score


def _bar_of(score: Score, text: str, what: str) -> int:
    """The bar index of an address that names a whole bar: `what` changes at a bar line."""
    a = parse_address(text)
    if a.beat is not None or a.frac or a.pitch is not None or a.lane is not None:
        raise MusicError(f"{what} at a bar line: name the bar only, e.g. b{a.bar}")
    return score.bar_index(a.bar)


def cmd_key(score: Score, args: list[str]) -> Score:
    usage = "key [PART/]bN KEY [--hidden | --force], e.g. key b1 D, key violin/b9 Bbm or key violin/b13 off"
    _need(args, 2, usage)
    forced, hidden = "--force" in args[2:], "--hidden" in args[2:]
    args = [*args[:2], *(x for x in args[2:] if x not in ("--force", "--hidden"))]
    if forced and hidden:
        raise MusicError("--force prints a key that is in force already, and --hidden prints none: use one of them")
    if len(args) != 2 or (forced or hidden) and args[1] == "off":
        raise MusicError(usage)
    pid, _, bar = args[0].rpartition("/")
    index = _bar_of(score, bar, "a key changes")
    if pid:                                         # a key of this part alone, until another one or `off`
        if pid not in {p.id for p in score.parts}:
            raise MusicError(f"a key belongs to a whole part: name one of {', '.join(p.id for p in score.parts)}, "
                             f"e.g. key {score.parts[0].id}/{bar} {args[1]}")
        part = score.part(pid)
        key = None if args[1] == "off" else replace(parse_key(args[1]), forced=forced, hidden=hidden)
        return score.with_part(replace(part, keys=tidy_keys([*part.keys, (index, key)])))
    if args[1] == "off":
        raise MusicError("`off` ends the key of one part: name the part, e.g. "
                         f"key {score.parts[0].id}/{bar} off")
    key = replace(parse_key(args[1]), forced=forced, hidden=hidden)
    keys = tuple((i, k) for i, k in score.keys if i != index) + ((index, key),)
    return replace(score, keys=tuple(sorted(keys, key=lambda x: x[0])))


def cmd_clef(score: Score, args: list[str]) -> Score:
    _need(args, 2, f"clef [PART.STAFF/]bN[.BEAT] CLEF, clefs: {', '.join(CLEFS)}")
    a = parse_address(args[0])
    clef = parse_clef(args[1])
    part, staff, _ = _lane(score, a.lane or Lane(a.part, 1, None))
    at = position(score, a)
    clefs = tuple(c for c in part.clefs if not (c[0] == at and c[1] == staff)) + ((at, staff, clef),)
    return score.with_part(replace(part, clefs=tuple(sorted(clefs))))


def cmd_tempo(score: Score, args: list[str]) -> Score:
    usage = 'tempo bN[.BEAT] BPM [UNIT] ["TEXT"] [--shown "MARK" | --hidden], e.g. tempo b1 96 1/4. "Andante" or tempo b1 96 --shown "c. 96"; or tempo bN[.BEAT] OLD=NEW [BPM] ["TEXT"], e.g. tempo b9 1/4.=1/4'
    shown, hidden, args = None, "--hidden" in args, [x for x in args if x != "--hidden"]
    if "--shown" in args:
        k = args.index("--shown")
        shown, args = " ".join(" ".join(args[k + 1:k + 2]).split()), [*args[:k], *args[k + 2:]]
        if not shown or hidden:
            raise MusicError(usage)
        if shown != "auto" and (mark_number(shown) is None or len(shown) > LONGEST_MARK):
            raise MusicError(f'--shown {shown!r} is what stands after the note value: a number, with words or parentheses if you want them, '
                             'e.g. --shown "c. 96", --shown "60-72" or --shown "(92)"')
    _need(args, 2, usage)
    a = parse_address(args[0])
    if "=" in args[1]:
        if shown or hidden:
            raise MusicError(f"{args[1]} prints two note values, and no number to show in another way or to hide")
        own = _beats(args[2]) if re.fullmatch(r"[\d./]+", "".join(args[2:3])) else None
        mark = _modulation(args[1], position(score, a), " ".join(args[2 if own is None else 3:]))
        return _put_tempo(score, mark if own is None else replace(mark, bpm=own, own=True))
    bpm = _beats(args[1])
    unit, text = Q(1), ""
    rest = args[2:]
    if rest and re.fullmatch(r"\d+(/\d+)?\.{0,2}", rest[0]):
        unit = parse_whole(rest.pop(0))
    text = " ".join(rest)
    at = position(score, a)
    # A label-only edit must not turn a playback cue into a printed metronome, nor change what the mark prints.
    old = next((t for t in score.tempos if t.at == at), None)
    mark = replace(old, text=text) if old and (old.bpm, old.unit) == (bpm, unit) else Tempo(at, bpm, unit, text)
    if shown:
        mark = replace(mark, shown="" if shown == "auto" or re.fullmatch(r"\d+(\.\d+)?", shown) and Q(shown) == bpm else shown, playback_only=False)
    if hidden:
        mark = replace(mark, shown="", playback_only=True)
    return _put_tempo(score, mark)


def _beats(text: str) -> Q:
    try:
        bpm = fraction(text)
    except ValueError:
        raise MusicError(f"bad tempo {text!r}: give the beats a minute, then a beat and a text if you want them, "
                         'e.g. tempo b1 96 or tempo b1 96 1/4. "Andante"') from None
    if not TEMPOS[0] <= bpm <= TEMPOS[1]:
        raise MusicError(f"bad tempo {text!r}: the beats a minute are from {TEMPOS[0]} to {TEMPOS[1]}")
    return bpm


def _put_tempo(score: Score, mark: Tempo) -> Score:
    tempos = follow_tempos(tuple(sorted((*(t for t in score.tempos if t.at != mark.at), mark), key=lambda t: t.at)))
    given = next(t for t in tempos if t.at == mark.at)
    if not TEMPOS[0] <= given.bpm <= TEMPOS[1]:
        raise MusicError(f"the tempo would be {float(given.bpm):g} for {format_whole(given.unit)}: the beats a minute are from {TEMPOS[0]} to {TEMPOS[1]}")
    return replace(score, tempos=tempos)


def _modulation(values: str, at: int, text: str) -> Tempo:
    """The mark for OLD=NEW, a note value before and after it; its tempo is worked out where the marks stand in order."""
    try:
        old, new = (parse_whole(x) for x in values.split("="))
        if plain(old) is None or plain(new) is None:
            raise MusicError("")
    except ValueError:                                       # a MusicError is one
        raise MusicError(f"bad metric modulation {values!r}: give the old note value and the new one, in whole notes, e.g. tempo b9 1/4.=1/4") from None
    return Tempo(at, Q(1), new, text, old_unit=old)


def remove_meter(score: Score, args: list[str]) -> Score:
    """remove meter bN: the meter before it holds on, and the bars are laid out again in it."""
    if not args or args[1:] not in ([], ["--keep-bars"], ["--pad-bars"]):
        raise MusicError("usage: remove meter bN [--keep-bars | --pad-bars]")
    index = _bar_of(score, args[0], "a meter changes")
    _sign_there([k for k, _ in score.meters], index, "meter", args[0], f"meter {args[0]} 4/4", score.meter_at(index).text)
    before = replace(score.meter_at(index - 1), forced=False)
    if score.meter_at(index) == before:
        return leave_out(score, [Sign(METER, index, before)])
    return _set_meter(score, parse_address(args[0]), before, args[1:])


def _sign_there(places, at: int, kind: str, address: str, instead: str, value: str) -> None:
    """Refuse to remove a sign that is not at a place, or the one that every score has at its start."""
    if at not in places:
        raise MusicError(f"no {kind} starts at {address}; {value} is in force there")
    if at == 0:
        raise MusicError(f"a score has a {kind} at its start; change it, e.g. `{instead}`")


def remove_key(score: Score, args: list[str]) -> Score:
    """remove key bN, or remove key PART/bN for a key of that part alone: the key before it holds on."""
    if len(args) != 1:
        raise MusicError("usage: remove key [PART/]bN")
    pid, _, bar = args[0].rpartition("/")
    index = _bar_of(score, bar, "a key changes")
    if pid:
        part = score.part(pid)
        if index not in dict(part.keys):
            raise MusicError(f"{part.id} has no key of its own that starts at {bar}")
        return score.with_part(replace(part, keys=tidy_keys(x for x in part.keys if x[0] != index)))
    _sign_there([k for k, _ in score.keys], index, "key", bar, f"key {bar} C", score.key_at(index).name)
    return replace(score, keys=tuple(x for x in score.keys if x[0] != index))


def remove_clef(score: Score, args: list[str]) -> Score:
    """remove clef [PART.STAFF/]bN[.BEAT]: the clef before it holds on."""
    if len(args) != 1:
        raise MusicError("usage: remove clef [PART.STAFF/]bN[.BEAT]")
    a = parse_address(args[0])
    part, staff, _ = _lane(score, a.lane or Lane(a.part, 1, None))
    at = position(score, a)
    _sign_there([x for x, s, _ in part.clefs if s == staff], at, "clef", args[0], f"clef {args[0]} treble", part.clef_at(staff, at))
    clefs = tuple(c for c in part.clefs if c[:2] != (at, staff))
    return score.with_part(replace(part, clefs=clefs))


def remove_tempo(score: Score, args: list[str]) -> Score:
    if len(args) != 1:
        raise MusicError("usage: remove tempo bN[.BEAT]")
    at = position(score, parse_address(args[0]))
    tempos = tuple(t for t in score.tempos if t.at != at)
    if len(tempos) == len(score.tempos):
        raise MusicError(f"no tempo mark at {args[0]}; `clefcore info` lists them")
    return replace(score, tempos=tempos)


def cmd_rehearsal(score: Score, args: list[str]) -> Score:
    _need(args, 2, "rehearsal bN TEXT, e.g. rehearsal b9 A")
    index = _bar_of(score, args[0], "a rehearsal mark stands")
    marks = tuple(r for r in score.rehearsal if r[0] != index) + ((index, " ".join(args[1:])),)
    return replace(score, rehearsal=tuple(sorted(marks)))


def cmd_movement(score: Score, args: list[str]) -> Score:
    _need(args, 2, 'movement bN "Title", e.g. movement b9 "Adagio" (a movement begins at bar N)')
    index = _bar_of(score, args[0], "a movement begins")
    title = " ".join(args[1:]).strip()
    if not title:
        raise MusicError("give the movement a title")
    movements = tuple(m for m in score.movements if m.first != index) + (Movement(title, index),)
    return replace(score, movements=tuple(sorted(movements, key=lambda m: m.first)))


def cmd_concert_pitch(score: Score, args: list[str]) -> Score:
    """concert-pitch on|off: whether the whole score is drawn and exported as it sounds. The parts stay as their players read them."""
    if args not in (["on"], ["off"]):
        raise MusicError("concert-pitch on or off; it is for the whole score")
    return replace(score, concert=args == ["on"])


def remove_movement(score: Score, args: list[str]) -> Score:
    _need(args, 1, "remove movement bN")
    i = _bar_of(score, args[0], "a movement begins")
    movements = tuple(m for m in score.movements if m.first != i)
    if len(movements) == len(score.movements):
        raise MusicError(f"no movement starts at {args[0]}")
    return replace(score, movements=movements)


def cmd_barline(score: Score, args: list[str]) -> Score:
    _need(args, 2, f"barline bN {'|'.join(BARLINES)} (the line at the end of bar N)")
    index = _bar_of(score, args[0], "a bar line stands")
    if args[1] not in BARLINES:
        raise MusicError(f"barline styles: {', '.join(BARLINES)}")
    bars = list(score.bars)
    bars[index] = replace(bars[index], barline=args[1])
    return replace(score, bars=tuple(bars))


def cmd_bar(score: Score, args: list[str]) -> Score:
    """bar bN length L: a short bar (a split bar, the bar before a repeat that balances a pickup),
    or back to a full one. What it cuts must be rests; what it adds is filled with rests.
    bar bN count off|on: leave the bar out of the printed bar numbers, or count it again."""
    _need(args, 3, "bar bN length LENGTH, e.g. bar b8 length 3/4 (a short bar of three quarters in 4/4), "
                   "or bar b8 length full; bar bN count off|on")
    if args[1] in ("system-break", "page-break"):
        if len(args) != 3 or args[2] not in ("off", "on"):
            raise MusicError("bar bN system-break|page-break on|off")
        index = _bar_of(score, args[0], "a layout break stands")
        bars = list(score.bars)
        bars[index] = replace(bars[index], **{args[1].replace("-", "_"): args[2] == "on"})
        return replace(score, bars=tuple(bars))
    if args[1] == "count":
        if len(args) != 3 or args[2] not in ("off", "on"):
            raise MusicError("bar bN count off|on")
        index = _bar_of(score, args[0], "a bar is counted")
        bars = list(score.bars)
        bars[index] = replace(bars[index], counted=args[2] == "on")
        return replace(score, bars=tuple(bars))
    if args[1] != "length":
        raise MusicError("bar bN length LENGTH, count off|on, or system-break|page-break on|off")
    index = _bar_of(score, args[0], "a bar's length is set")
    bar = score.bars[index]
    nominal = score.ticks(score.meter_at(index).length)
    length = nominal if args[2] == "full" else score.ticks(parse_whole(args[2]))
    if length <= 0 or length > nominal and not score.meter_at(index).free:
        raise MusicError(f"a bar is at most a full bar of {score.meter_at(index).text}")
    return _set_bar_length(score, index, length)


def _set_bar_length(score: Score, index: int, length: int, own: tuple[str, int, int] | None = None) -> Score:
    """A bar with another length in ticks. What it cuts must be rests; what it adds is filled with rests, except in the
    voice `own` (part, staff, voice), which the caller writes."""
    bar = score.bars[index]
    delta = length - bar.length
    if not delta:
        return score
    cut = bar.start + length
    for p in score.parts:
        if any(e.heads and bar.start <= e.onset < bar.end and (e.end > cut or e.onset >= cut) for e in p.events):
            raise MusicError(f"b{bar.number} holds notes after the new bar line; delete them first")
        if any(cut <= x.start < bar.end or cut < x.end < bar.end for x in p.spans) or \
                any(cut <= at < bar.end for at in (*(d.at for d in p.directions), *(t.at for t in score.tempos),
                                                   *(row[0] for row in (*p.clefs, *p.changes, *p.transpositions, *p.sounds)))):
            raise MusicError(f"b{bar.number} holds marks after the new bar line; remove them first")
    # the plain rests after the last note of each voice go, and those cut; the rest of the score moves; the bar is filled again
    parts = []
    for p in score.parts:
        last: dict = {}
        for e in p.events:
            if e.heads and bar.start <= e.onset < bar.end:
                last[e.staff, e.voice] = max(e.end, last.get((e.staff, e.voice), 0))
        parts.append(replace(p, events=tuple(
            replace(e, duration=length) if e.whole_bar and e.onset == bar.start else e for e in p.events
            if e.whole_bar or not (e.is_rest and bar.start <= e.onset < bar.end) or (p.id, e.staff, e.voice) == own
            or e.end <= cut and (e.marks or e.look or e.kept or e.onset < last.get((e.staff, e.voice), bar.start)))))
    parts = tuple(parts)
    score = _shift_all(replace(score, parts=parts), bar.end, delta)
    bars = score.bars[:index] + (replace(bar, length=length),) + tuple(
        replace(b, start=b.start + delta) for b in score.bars[index + 1:])
    score = replace(score, bars=bars)
    for p in score.parts:
        voices = {(e.staff, e.voice) for e in p.events if bar.start <= e.onset < bar.start + length}
        for s in range(1, p.staves + 1):
            for v in sorted({v for st, v in voices if st == s} | {1}):
                if (p.id, s, v) != own:
                    score = fill_rests(score, p.id, s, v, index, index, hidden=v > 1)
    return score


def cmd_meta(score: Score, args: list[str]) -> Score:
    _need(args, 1, "meta FIELD [VALUE]; fields: " + ", ".join(META_FIELDS))
    if args[0] not in META_FIELDS:
        raise MusicError(f"unknown field {args[0]!r}; fields: " + ", ".join(META_FIELDS))
    meta = dict(score.meta)
    value = " ".join(args[1:])
    if value:
        meta[args[0]] = value
    else:
        meta.pop(args[0], None)
    return replace(score, meta=tuple(sorted(meta.items())))


def change_parts(score: Score, args: list[str]) -> Score:
    """add INSTRUMENT, remove ID or rename ID "NAME": what `add instrument` and the others do to the list of parts."""
    _need(args, 2, 'add instrument INSTRUMENT [--id ID] [--name "NAME"] | remove instrument ID | rename instrument ID "NAME"')
    if args[0] == "add":
        opts = _options(args[2:], ("--id", "--name"))
        part = make_part(score.parts, args[1], opts.get("--name", ""), opts.get("--id", ""))
        score = replace(score, parts=score.parts + (part,))
        for staff in range(1, part.staves + 1):
            score = fill_rests(score, part.id, staff, 1, 0, len(score.bars) - 1)
        return score
    if args[0] == "remove":
        part = score.part(args[1])
        if len(score.parts) == 1:
            raise MusicError("a score needs at least one part")
        return replace(score, parts=tuple(p for p in score.parts if p.id != part.id))
    _need(args, 3, 'rename instrument ID "NAME"')
    part = score.part(args[1])
    name = " ".join(args[2:]).strip()
    if not name:
        raise MusicError("give a name")
    return score.with_part(replace(part, name=name))


def _options(args: list[str], names: tuple[str, ...]) -> dict[str, str]:
    out, i = {}, 0
    while i < len(args):
        if args[i] in names and i + 1 < len(args):
            out[args[i]] = args[i + 1]
            i += 2
        else:
            raise MusicError(f"unexpected argument {args[i]!r}")
    return out


def cmd_transpose(score: Score, args: list[str]) -> Score:
    from .primitives import map_pitches, select
    _need(args, 3, "transpose RANGE up|down INTERVAL, e.g. transpose b1-b8 up M2 or transpose violin/b1-b4 down P8")
    if args[1] not in ("up", "down"):
        raise MusicError("the direction is up or down")
    steps, semis = parse_interval(args[2])
    if args[1] == "down":
        steps, semis = -steps, -semis
    sel = select(score, args[0])
    before = score
    score, _ = map_pitches(score, sel, lambda p, key: p.transpose(steps, semis), "transposing")
    if score is before or score == before:
        heads = [h for pid, staff, voice in sel.lanes for e in score.part(pid).events
                 if (e.staff, e.voice) == (staff, voice) and sel.start <= e.onset < sel.end for h in e.heads]
        if heads and all(h.pitch.drum for h in heads):
            raise MusicError(f"only percussion sounds in {args[0]}, which have no pitch to transpose")
    if sel.voice is None:                # chord symbols belong to a staff: they move with the whole staff
        from ..score.harmony import transpose_symbol
        staves = {(pid, s) for pid, s, _ in sel.lanes}
        for part in score.parts:
            directions = tuple(replace(d, value=transpose_symbol(d.value, steps, semis))
                               if d.kind == "chord" and (part.id, d.staff) in staves and sel.start <= d.at < sel.end
                               else d for d in part.directions)
            if directions != part.directions:
                score = score.with_part(replace(part, directions=directions))
    return score


def in_pieces(score: Score, e: Event, pieces: list[int]) -> tuple[Score, list[Event]]:
    """A note or chord as tied notes of these lengths. The first keeps the ids, the signs and the lyrics, the last the note's own tie."""
    out, t = [], e.onset
    for k, d in enumerate(pieces):
        if k:
            score, (eid,) = score.new_ids("e")
            score, hids = score.new_ids("n", len(e.heads))
        else:
            eid, hids = e.id, [h.id for h in e.heads]
        own = {} if k == len(pieces) - 1 else {"tie": True, "tie_staff": 0, "tie_voice": 0}
        plain_head = {"courtesy": "", "fingering": "", "velocity": 0} if k else {}
        heads = tuple(replace(h, id=hid, **own, **plain_head) for h, hid in zip(e.heads, hids))
        out.append(replace(e, id=eid, onset=t, duration=d, heads=heads, whole_bar=False,
                           marks=() if k else e.marks, lyrics=() if k else e.lyrics))
        t += d
    return score, out


def _shift_all(score: Score, at: int, delta: int, drop: tuple[int, int] | None = None, *,
               inserting: bool = False) -> Score:
    """Move everything at or after `at` by delta ticks; drop what lies in [drop)."""
    def moved(x: int) -> int:
        return x + delta if x >= at else x

    def kept(x: int) -> bool:
        return not (drop and drop[0] <= x < drop[1])
    # Note spans end on the destination onset. Directions and tuplets
    # occupy [start, end), so insertion at their end is outside the span.
    def exclusive_end(t: int) -> int:
        return t if inserting and t == at else moved(t)

    def keep_end(s: Span) -> bool:
        return kept(s.end) or (drop is not None and s.end == drop[0] and s.kind not in NOTE_SPANS)

    parts = []
    for p in score.parts:
        events = tuple(replace(e, onset=moved(e.onset)) for e in p.events if kept(e.onset))
        spans = tuple(replace(s, start=moved(s.start),
                              end=moved(s.end) if s.kind in NOTE_SPANS else exclusive_end(s.end))
                      for s in p.spans if kept(s.start) and keep_end(s))
        directions = tuple(replace(d, at=moved(d.at) if home(d) == d.at else exclusive_end(d.at)) for d in p.directions if kept(home(d)))
        clefs = tuple((moved(c[0]), c[1], c[2]) for c in p.clefs if c[0] == 0 or kept(c[0]))
        tuplets = tuple(replace(t, start=moved(t.start), end=exclusive_end(t.end)) for t in p.tuplets if kept(t.start))
        changes = tuple((moved(x), name) for x, name in p.changes if kept(x))
        parts.append(replace(p, events=events, spans=spans, directions=directions, clefs=clefs, tuplets=tuplets,
                             changes=changes,
                             transpositions=tuple((moved(x), t) for x, t in p.transpositions if kept(x)),
                             sounds=tuple((moved(at), x) for at, x in p.sounds if kept(at))))
    tempos = tuple(replace(t, at=moved(t.at)) for t in score.tempos if kept(t.at))
    return replace(score, parts=tuple(parts), tempos=tempos)


def move_part_bars(score: Score, new_index, count: int) -> Score:
    """Keep the measure-repeat signs and the keys of every part on their bars. new_index(i) is the
    new index of bar i of the `count` bars there were, or None when the bar is gone. A sign whose
    bars are no longer next to each other is written as one sign for each run; a key in a bar that
    is gone holds from the next bar."""
    if not any(p.repeats or p.keys for p in score.parts):
        return score

    def key_bars(keys):
        for k, key in keys:
            at = 0 if k == 0 else next((x for x in map(new_index, range(k, count)) if x is not None), None)
            if at is not None:
                yield at, key
    parts = []
    for p in score.parts:
        signs: list[tuple[int, int]] = []
        for first, n in p.repeats:
            at = [k for k in map(new_index, range(first, first + n)) if k is not None]
            run = 0
            for k, index in enumerate(at):
                if k + 1 == len(at) or at[k + 1] != index + 1:
                    signs.append((at[run], k + 1 - run))
                    run = k + 1
        parts.append(replace(p, repeats=tuple(signs), keys=tidy_keys(key_bars(p.keys))))
    return replace(score, parts=tuple(parts))


def cmd_insert(score: Score, args: list[str]) -> Score:
    if args[2:] == ["at", "end"] and len(args) == 4 and args[0] == "bars":
        args = [args[0], args[1], "after", f"b{score.bars[-1].number}"]
    _need(args, 4, "insert bars COUNT after bN, before bN or at end")
    if args[0] != "bars" or args[2] not in ("after", "before"):
        raise MusicError("usage: insert bars COUNT after bN, before bN or at end; insert notes [VOICE] before|after ADDRESS: ITEMS")
    count = int(args[1])
    if count < 1:
        raise MusicError("insert at least one bar")
    if len(score.bars) + count > MAX_BARS:
        raise MusicError(f"a score has at most {MAX_BARS} bars")
    index = score.bar_index(_bar_number(args[3])) + (1 if args[2] == "after" else 0)
    if index == 0 and score.has_pickup:
        raise MusicError("bars cannot go before a pickup")
    meter = score.meter_at(max(0, index - 1))
    at = score.bars[index].start if index < len(score.bars) else score.end
    full = score.ticks(meter.length)
    delta = full * count
    score = _shift_all(score, at, delta, inserting=True)
    number0 = score.bars[index - 1].number + 1 if index else 1
    new = [Bar(number0 + k, at + full * k, full) for k in range(count)]
    later = [replace(b, number=b.number + count, start=b.start + delta) for b in score.bars[index:]]
    shift_index = lambda items: tuple((i + count if i >= index and i > 0 else i, v) for i, v in items)  # noqa: E731
    up = lambda i: i + count if i >= index else i  # noqa: E731
    score = replace(score, bars=score.bars[:index] + tuple(new) + tuple(later),
                    meters=shift_index(score.meters), keys=shift_index(score.keys),
                    rehearsal=shift_index(score.rehearsal),
                    voltas=tuple(replace(v, first=up(v.first), last=up(v.last) if v.first >= index or v.last < index
                                         else v.last + count) for v in score.voltas),
                    jumps=tuple(replace(x, bar=up(x.bar)) for x in score.jumps),
                    movements=tuple(replace(m, first=up(m.first)) for m in score.movements))
    score = move_part_bars(score, up, len(score.bars) - count)
    for p in score.parts:
        for staff in range(1, p.staves + 1):
            score = fill_rests(score, p.id, staff, 1, index, index + count - 1)
        # a tie across the insertion point no longer reaches its note
        part = score.part(p.id)
        for e in part.events:
            if e.end == at and any(h.tie for h in e.heads):
                score = _replace_event(score, part, e, replace(e, heads=tuple(replace(h, tie=False) for h in e.heads)))
                part = score.part(p.id)
            if index == 0 and e.onset == delta and any(h.tie_stop for h in e.heads):
                score = _replace_event(score, part, e, replace(e, heads=tuple(replace(h, tie_stop=False) for h in e.heads)))
                part = score.part(p.id)
    return score


def cmd_delete_bars(score: Score, args: list[str]) -> Score:
    pid, staff, voice, a, b = parse_range(args[0])
    if pid or staff:
        raise MusicError("deleting bars removes them from every part; give a plain range, e.g. b5-b6")
    i, j = score.bar_index(a), score.bar_index(b)
    if j - i + 1 >= len(score.bars):
        raise MusicError("a score keeps at least one bar")
    start, end = score.bars[i].start, score.bars[j].end
    delta = end - start
    after = {p.id: p.instrument_at(end) for p in score.parts if p.changes} if j + 1 < len(score.bars) else {}
    written = {p.id: p.transposition_at(end) for p in score.parts if p.transpositions} if j + 1 < len(score.bars) else {}
    sounds = {p.id: p.sound_at(end) for p in score.parts if p.sounds} if j + 1 < len(score.bars) else {}
    score = _shift_all(score, end, -delta, drop=(start, end))
    # an instrument change in the deleted bars still holds for the music after them
    score = replace(score, parts=tuple(
        replace(p, changes=tuple(sorted((*p.changes, (start, after[p.id])))))
        if p.id in after and p.instrument_at(start) != after[p.id] else p for p in score.parts))
    score = replace(score, parts=tuple(
        tidy_part(replace(p, transpositions=(*p.transpositions, *([(start, written[p.id])] if p.id in written else [])),
                          sounds=(*p.sounds, *([(start, sounds[p.id])] if p.id in sounds else []))))
        for p in score.parts))
    count = j - i + 1
    # deleting from the first bar: what remains starts at 1 (a pickup, whatever its number, is gone)
    renumber = score.bars[j + 1].number - 1 if i == 0 else count
    later = [replace(x, number=x.number - renumber, start=x.start - delta) for x in score.bars[j + 1:]]

    original = score

    def reindex(items):
        out = {k: v for k, v in items if k < i}
        out.update({k - count: v for k, v in items if k > j})
        if j + 1 < len(original.bars) and i not in out:
            lookup = original.meter_at if items is original.meters else original.key_at
            after = lookup(j + 1)
            if i == 0 or lookup(i - 1) != after:
                out[i] = after
        return tuple(sorted(out.items()))
    meters = reindex(score.meters) or ((0, score.meters[0][1]),)
    keys = reindex(score.keys) or ((0, score.keys[0][1]),)
    score = replace(score, bars=score.bars[:i] + tuple(later), meters=meters, keys=keys,
                    rehearsal=tuple((k if k < i else k - count, v) for k, v in score.rehearsal if not i <= k <= j),
                    jumps=tuple(replace(x, bar=x.bar if x.bar < i else x.bar - count) for x in score.jumps
                                if not i <= x.bar <= j),
                    voltas=tuple(_clip_volta(v, i, j, count) for v in score.voltas
                                 if not (i <= v.first and v.last <= j)),
                    movements=tuple(replace(m, first=m.first if m.first < i else m.first - count)
                                    for m in score.movements if not i <= m.first <= j))
    score = move_part_bars(score, lambda k: k if k < i else None if k <= j else k - count, len(score.bars) + count)
    for p in score.parts:
        part = score.part(p.id)
        for e in part.events:
            if e.end == start and any(h.tie for h in e.heads):
                score = _replace_event(score, part, e, replace(e, heads=tuple(replace(h, tie=False) for h in e.heads)))
                part = score.part(p.id)

    def moved(kind: str, at: int) -> int:
        bars = kind in (METER, KEY)
        return at - (count if bars else delta) if at > (j if bars else end - 1) else at
    MOVED.set(moved)
    return score


def cmd_copy(score: Score, args: list[str]) -> Score:
    from .primitives import alone, fresh
    _need(args, 3, "copy RANGE to bN, e.g. copy b1-b4 to b9 or copy violin/b1-b2 to b5")
    if args[1] != "to":
        raise MusicError("usage: copy RANGE to bN")
    pid, staff, voice, a, b = parse_range(args[0])
    to = parse_address(args[2])
    if (to.part or pid) != pid or to.lane and (to.lane.staff, to.lane.voice or voice) != (staff, voice):
        raise MusicError(f"`copy` stays in the same part and voice; to copy into another one: copy {args[0]}, then paste {args[2]}")
    if to.beat is not None or to.pitch is not None:
        raise MusicError(f"{args[2]!r} is not a bar: use e.g. b{to.bar}")
    target = to.bar
    i, j = score.bar_index(a), score.bar_index(b)
    count = j - i + 1
    last_needed = target + count - 1
    if last_needed > score.bars[-1].number:
        score = extend_bars(score, last_needed - score.bars[-1].number)
    t = score.bar_index(target)
    if t <= j and t + count - 1 >= i:
        raise MusicError("the target overlaps the source")
    for k in range(count):
        if score.bars[i + k].length != score.bars[t + k].length:
            raise MusicError(f"bar {score.bars[i + k].number} and bar {score.bars[t + k].number} differ in length")
    src_start, src_end = score.bars[i].start, score.bars[j].end
    dst_start, dst_end = score.bars[t].start, score.bars[t + count - 1].end
    delta = dst_start - src_start
    for p in score.parts:
        if pid and p.id != pid:
            continue
        sel = lambda e: (not staff or e.staff == staff) and (not voice or e.voice == voice)  # noqa: E731
        keep = [e for e in p.events if not (dst_start <= e.onset < dst_end and sel(e))]
        src = [e for e in p.events if src_start <= e.onset < src_end and sel(e)]
        new = []
        for e in src:
            heads = e.heads
            if e.end == src_end or any(h.tie_stop for h in heads):
                heads = tuple(replace(h, tie=h.tie and e.end != src_end, tie_stop=False) for h in heads)
            score, copy = fresh(score, e, onset=e.onset + delta, heads=heads)
            new.append(copy)
        part = score.part(p.id)
        # dynamics, words and hairpins belong to the staff; lines from a note to a note to its voice
        whole = {s for s in range(1, p.staves + 1) if (not staff or s == staff) and (not voice or (
            alone(p, s, (voice,), src_start, src_end) and alone(p, s, (voice,), dst_start, dst_end)))}
        chosen = lambda s: sel(s) if s.kind in NOTE_SPANS else s.staff in whole  # noqa: E731
        spans = [s for s in part.spans if not (dst_start <= s.start < dst_end and chosen(s))]
        directions = [d for d in part.directions if not (dst_start <= home(d) < dst_end and d.staff in whole)]
        for s in part.spans:
            if src_start <= s.start and chosen(s) and (s.end < src_end and (not staff or s.end_lane[0] == staff) and (
                    not voice or s.end_lane[1] == voice) if s.kind in NOTE_SPANS else s.end <= src_end):
                score, (sid,) = score.new_ids("s")
                spans.append(replace(s, id=sid, start=s.start + delta, end=s.end + delta))
        for d in part.directions:
            if src_start <= home(d) < src_end and d.staff in whole:
                score, (did,) = score.new_ids("d")
                directions.append(replace(d, id=did, at=d.at + delta))
        tuplets = [x for x in part.tuplets if not (dst_start <= x.start < dst_end and sel(x))]
        for x in part.tuplets:
            if src_start <= x.start < src_end and sel(x):
                score, (tid,) = score.new_ids("t")
                tuplets.append(replace(x, id=tid, start=x.start + delta, end=x.end + delta))
        part = score.part(p.id)
        score = score.with_part(replace(part, events=sorted_events(keep + new),
                                        tuplets=tuple(sorted(tuplets, key=lambda x: (x.start, x.staff, x.voice))),
                                        spans=tuple(sorted(spans, key=span_order)),
                                        directions=tuple(sorted(directions, key=lambda d: (d.at, d.staff, d.id)))))
        for st in range(1, p.staves + 1):
            score = fill_rests(score, p.id, st, 1, t, t + count - 1)
    return score


def cmd_delete_dispatch(score: Score, args: list[str]) -> Score:
    if args and args[0] == "bars":
        _need(args, 2, "delete bars bA-bB")
        return cmd_delete_bars(score, args[1:])
    return cmd_delete(score, args)


def _remove_by_id(score: Score, text: str) -> Score:
    """Remove a direction (d000024), a span (s000025) or an explicit tuplet (t000026)."""
    field = {"d": "directions", "s": "spans", "t": "tuplets"}[text[0]]
    for part in score.parts:
        keep = tuple(x for x in getattr(part, field) if x.id != int(text[1:]))
        if len(keep) != len(getattr(part, field)):
            return score.with_part(replace(part, **{field: keep}))
    raise MusicError(f"no mark {text}; `clefcore view FILE notation,graphics` lists the ids")


def _remove_kept(score: Score, a, text: str) -> Score:
    """Remove what was kept from a file without being understood: at a note, or at a place of a staff."""
    from ..score.kept import items, without
    at = position(score, a)
    keys = {x.key for x in items(score) if x.at == at and a.part in ("", None, x.part)
            and (not a.lane or not a.lane.staff or a.lane.staff == (x.lane[0] if x.lane else x.direction.staff))
            and (not a.lane or not a.lane.voice or not x.lane or a.lane.voice == x.lane[1])
            and (not a.pitch or x.head is not None and x.head.pitch == a.pitch)}
    if not keys:
        raise MusicError(f"nothing is kept from a file at {text}; `clefcore view FILE notation` lists it")
    return without(score, keys)


def cmd_remove(score: Score, args: list[str]) -> Score:
    """Remove dynamics, text or spans at an address, `remove dyn b1.1`, `remove slur b1.1`, or the one
    an id names, `remove s000025`."""
    if len(args) == 1 and re.match(r"^[dst]\d{6,}$", args[0]):
        return _remove_by_id(score, args[0])
    _need(args, 2, "remove KIND ADDRESS, e.g. remove slur b1.1; `clefcore guide remove` lists the kinds")
    if args[0] in STRUCTURE_REMOVERS:
        return STRUCTURE_REMOVERS[args[0]](score, args[1:])
    if args[:2] == ["chord", "symbol"]:                    # remove chord symbol b1.1
        args = ["chord"] + args[2:]
        _need(args, 2, "remove chord symbol ADDRESS")
    kind, a = {"glissando": "gliss"}.get(args[0], args[0]), parse_address(args[1])
    if kind == KEPT:
        return _remove_kept(score, a, args[1])
    want = (kind,)
    if kind == "dyn":
        if args[2:] not in ([], ["--text"]):
            raise MusicError("usage: remove dyn ADDRESS [--text]")
        want = ("other-dynamics",) if args[2:] else ("dynamic", "other-dynamics")
    elif args[2:]:
        raise MusicError(f"usage: remove {kind} ADDRESS")
    at = position(score, a)
    changed = False
    for p in score.parts:
        if a.part and p.id != a.part:
            continue
        if kind in ("dyn", "text", "expression", "chord", "figured-bass"):
            keep = tuple(d for d in p.directions if not (d.kind in want and d.at == at
                                                         and (not a.lane or d.staff == a.lane.staff)))
            changed |= len(keep) != len(p.directions)
            score = score.with_part(replace(p, directions=keep))
        else:
            keep = tuple(s for s in p.spans if not (s.kind == kind and s.start == at
                                                    and (not a.lane or ((not a.lane.staff or s.staff == a.lane.staff)
                                                                       and (not a.lane.voice or not s.voice or s.voice == a.lane.voice)))))
            changed |= len(keep) != len(p.spans)
            score = score.with_part(replace(p, spans=keep))
    if not changed:
        raise MusicError(f"no {kind} starts at {args[1]}")
    return score


COMMANDS = {
    "dyn": cmd_dyn, "text": cmd_text, "chord": cmd_chord, "figured-bass": cmd_figured_bass,
    "slur": _span("slur"), "cresc": _span("cresc"), "dim": _span("dim"), "pedal": _span("pedal"),
    "ottava": cmd_ottava, "glissando": _span("gliss"), "gliss": _span("gliss"), "slide": _span("slide"), "trill": _span("trill"),
    "rit": _span("rit"), "accel": _span("accel"), "rall": _span("rall"), "dashes": _span("dashes"),
    "mark": cmd_mark, "unmark": lambda s, a: cmd_mark(s, a, remove=True),
    "pitch": cmd_pitch, "delete": cmd_delete_dispatch, "tie": cmd_tie, "untie": lambda s, a: cmd_tie(s, a, on=False),
    "courtesy": cmd_courtesy,
    "fingering": lambda s, a: cmd_head_detail(s, a, "fingering"),
    "velocity": cmd_velocity,
    "notehead": lambda s, a: cmd_head_detail(s, a, "notehead"),
    "ornament": cmd_ornament,
    "arpeggio": cmd_arpeggio,
    "tremolo": cmd_tremolo,
    "stem": cmd_stem, "rest": cmd_rest, "hide": cmd_hide, "place": cmd_place, "line": cmd_line, "color": cmd_color, **{k: partial(cmd_tuplet_look, name=k) for k in ("bracket", "tuplet-number", "tuplet-note")},
    **{k: partial(cmd_words, name=k) for k in ("font", "frame")}, "point": cmd_point, "spelling": cmd_spelling, "size": cmd_size, "cross-staff": cmd_cross_staff,
    "beam": cmd_beam,
    "breath": _mark_alias("", {"": "breath", "comma": "breath", **{m.split("-")[1]: m for m in BREATHS[1:]}},
                          "breath ADDRESS [comma|tick|upbow|salzedo], e.g. breath b4.4 (after that note or rest)"),
    "caesura": _mark_alias("", {"": "caesura", "normal": "caesura", **{m.split("-")[1]: m for m in CAESURAS[1:]}},
                           "caesura ADDRESS [normal|thick|short|curved|single], e.g. caesura b8.4 (after that note or rest)"),
    "lv": _mark_alias("lv", usage="lv ADDRESS, e.g. lv b2.1 (let ring: a tie into nothing)"),
    "let-ring": _mark_alias("lv", usage="let-ring ADDRESS, e.g. let-ring b2.1 (a tie into nothing)"),
    "meter": cmd_meter, "key": cmd_key, "clef": cmd_clef, "tempo": cmd_tempo, "rehearsal": cmd_rehearsal,
    "movement": cmd_movement, "concert-pitch": cmd_concert_pitch,
    "barline": cmd_barline, "bar": cmd_bar, "meta": cmd_meta, "transpose": cmd_transpose,
    "insert": cmd_insert, "copy": cmd_copy, "remove": cmd_remove,
    "lyrics": lambda s, a: cmd_lyrics(s, a), "group": lambda s, a: cmd_group(s, a),
    "repeat": lambda s, a: cmd_repeat(s, a), "volta": lambda s, a: cmd_volta(s, a),
    "jump": lambda s, a: cmd_jump(s, a), "tuplet": lambda s, a: cmd_tuplet(s, a),
    "grace": lambda s, a: cmd_grace(s, a),
}

# ---- lyrics, part groups, repeats, voltas and jumps -----------------------------------------

def lyric_notes(part: Part, staff: int, voice: int, start: int = 0) -> list[Event]:
    """Notes that take a syllable: no rests, grace notes or tied-into notes."""
    events = sorted((e for e in part.lane(staff, voice) if not e.grace),
                    key=lambda e: e.onset)
    tied = {(e.end, h.pitch.midi) for e in part.events if not e.grace for h in e.heads
            if h.tie and h.tie_lane(e) == (staff, voice)}
    return [e for e in events if e.onset >= start and
            any((e.onset, h.pitch.midi) not in tied for h in e.heads)]


def _verse(args: list[str]) -> tuple[list[str], int]:
    if "--verse" in args:
        k = args.index("--verse")
        try:
            verse = int(args[k + 1])
        except (IndexError, ValueError):
            raise MusicError("--verse takes a number") from None
        if not 1 <= verse <= 10:
            raise MusicError("verses are 1-10")
        return args[:k] + args[k + 2:], verse
    return args, 1


def cmd_lyrics(score: Score, args: list[str]) -> Score:
    _need(args, 2, 'lyrics ADDRESS "Sun- light on the wa- ter" [--verse N] (- joins syllables, _ extends, '
                   '* skips a note)')
    args, verse = _verse(args)
    a = parse_address(args[0])
    part, staff, voice = _lane(score, a.lane or Lane(a.part, None, None))
    notes = lyric_notes(part, staff, voice, position(score, a))
    tokens = " ".join(args[1:]).split()
    updates: dict[str, Event] = {}
    k, in_word, prev = 0, False, None
    for tok in tokens:
        if k >= len(notes):
            raise MusicError(f"{len(tokens)} syllables but only {len(notes)} notes from {args[0]}")
        note = notes[k]
        k += 1
        if tok in ("_", "*"):
            if tok == "_" and prev is not None:
                prev_event, idx = prev
                lyr = list(prev_event.lyrics)
                lyr[idx] = replace(lyr[idx], extend=True)
                updates[prev_event.id] = replace(prev_event, lyrics=tuple(lyr))
                prev = (updates[prev_event.id], idx)
            continue
        continues = tok.endswith("-") and len(tok) > 1
        text = tok[:-1] if continues else tok
        syllabic = ("middle" if continues else "end") if in_word else ("begin" if continues else "single")
        in_word = continues
        current = updates.get(note.id, note)
        lyr = [x for x in current.lyrics if x.verse != verse] + [Lyric(verse, text, syllabic)]
        lyr.sort(key=lambda x: x.verse)
        updates[note.id] = replace(current, lyrics=tuple(lyr))
        prev = (updates[note.id], [x.verse for x in lyr].index(verse))
    events = [updates.get(e.id, e) for e in part.events]
    return _set_events(score, part, events)


def remove_lyrics(score: Score, args: list[str]) -> Score:
    args, verse = _verse(args)
    _need(args, 1, "remove lyrics ADDRESS [--verse N] (from that note to the end of the voice)")
    a = parse_address(args[0])
    part, staff, voice = _lane(score, a.lane or Lane(a.part, None, None))
    ids = {e.id for e in lyric_notes(part, staff, voice, position(score, a))}
    events = [replace(e, lyrics=tuple(x for x in e.lyrics if x.verse != verse)) if e.id in ids else e
              for e in part.events]
    return _set_events(score, part, events)


def cmd_grace(score: Score, args: list[str]) -> Score:
    """grace ADDRESS PITCH [LENGTH] [acciaccatura|appoggiatura|after]: a grace note just before the
    note at ADDRESS (after the grace notes already there), or after it."""
    usage = "grace ADDRESS PITCH [LENGTH] [acciaccatura|appoggiatura|after], e.g. grace b3.2 A5 1/8"
    _need(args, 2, usage)
    lengths = args[2:]
    kind = lengths.pop() if lengths and lengths[-1] in GRACES else "acciaccatura"
    if len(lengths) > 1 or any(x in GRACES for x in lengths):
        raise MusicError(f"usage: {usage}")
    display = parse_whole(lengths[0]) if lengths else Q(1, 2)
    if plain(display) is None:
        raise MusicError("a grace note needs a single plain or dotted note value")
    (part, e), = _events_at(score, parse_address(args[0]))
    pitch = parse_pitch(args[1])
    score, (eid,) = score.new_ids("e")
    score, (hid,) = score.new_ids("n")
    new = Event(eid, e.staff, e.voice, e.onset, 0, (Head(hid, pitch),), (), kind, score.ticks(display))
    # sorted_events orders each grace group by increasing event id.
    return change_events(score, part.id, {}, added=[new])


def remove_grace(score: Score, args: list[str]) -> Score:
    """Remove matching grace pitches on one side of the main note."""
    if not args or args[1:] not in ([], ["after"]):
        raise MusicError("usage: remove grace ADDRESS[:PITCH] [after]")
    after = len(args) == 2
    a = parse_address(args[0])
    if a.id:
        return cmd_delete(score, args)
    (part, e), = _events_at(score, replace(a, pitch=None))
    if a.pitch and not after:                               # `find` names a grace note after its note the same way
        sides = {x.grace == "after" for x in part.lane(e.staff, e.voice) if x.grace and x.onset == e.onset and a.pitch in {h.pitch for h in x.heads}}
        after = sides == {True}
    changes = {}
    remaining = False
    for x in part.lane(e.staff, e.voice):
        if x.onset != e.onset or not x.grace or (x.grace == "after") != after:
            continue
        heads = tuple(h for h in x.heads if a.pitch and h.pitch != a.pitch)
        if heads != x.heads:
            changes[x.id] = replace(x, heads=heads) if heads else None
        remaining |= bool(heads)
    if not changes:
        raise MusicError(f"no grace note {'after' if after else 'before'} the note at {args[0]}")
    score = change_events(score, part.id, changes)
    return score if after or remaining else _without_grace_slurs(score, part.id, e)


def _without_grace_slurs(score: Score, pid: str, e: Event) -> Score:
    """Drop the slurs that start or end on the grace notes before a position, once none is left there."""
    part, key = score.part(pid), (e.staff, e.voice, e.onset)
    if any(x.grace and x.grace != "after" and x.onset == e.onset for x in part.lane(e.staff, e.voice)):
        return score
    spans = tuple(s for s in part.spans if not (s.from_grace and (s.staff, s.voice, s.start) == key)
                  and not (s.to_grace and (*s.end_lane, s.end) == key))
    return score.with_part(replace(part, spans=spans)) if len(spans) != len(part.spans) else score


def remove_lyric(score: Score, args: list[str]) -> Score:
    """remove lyric ADDRESS [--verse N]: the syllable of that one note."""
    args, verse = _verse(args)
    if len(args) != 1:
        raise MusicError("usage: remove lyric ADDRESS [--verse N]")
    a = parse_address(args[0])
    part, staff, voice = _lane(score, a.lane or Lane(a.part, None, None))
    at = position(score, a)
    hit = [e for e in part.lane(staff, voice) if e.onset == at and not e.grace
           and (not a.pitch or any(h.pitch == a.pitch for h in e.heads)) and any(x.verse == verse for x in e.lyrics)]
    if not hit:
        raise MusicError(f"no syllable of verse {verse} on a note at {args[0]}")
    events = [replace(e, lyrics=tuple(x for x in e.lyrics if x.verse != verse)) if e is hit[0] else e
              for e in part.events]
    return _set_events(score, part, events)


def remove_rehearsal(score: Score, args: list[str]) -> Score:
    if len(args) != 1:
        raise MusicError("usage: remove rehearsal bN")
    index = _bar_of(score, args[0], "a rehearsal mark stands")
    marks = tuple(r for r in score.rehearsal if r[0] != index)
    if len(marks) == len(score.rehearsal):
        raise MusicError(f"no rehearsal mark at {args[0]}")
    return replace(score, rehearsal=marks)


def cmd_group(score: Score, args: list[str]) -> Score:
    _need(args, 2, 'group FIRST LAST [bracket|brace|line|square] ["NAME"] [--short "NAME"] [--no-barline]')
    barline, short = "--no-barline" not in args, ""
    if "--short" in args:
        at = args.index("--short")
        if len(args) == at + 1 or args[at + 1].startswith("--"):
            raise MusicError('--short needs the short name, e.g. --short "Str."')
        short = args[at + 1]
        args = args[:at] + args[at + 2:]
    args = [x for x in args if x != "--no-barline"]
    ids = [p.id for p in score.parts]
    first, last = score.part(args[0]).id, score.part(args[1]).id
    if ids.index(first) > ids.index(last):
        raise MusicError("the first part of a group comes before the last")
    symbol = args[2] if len(args) > 2 else "bracket"
    if symbol not in GROUP_SYMBOLS:
        raise MusicError(f"group symbols: {', '.join(GROUP_SYMBOLS)}")
    name = " ".join(args[3:])
    groups = tuple(g for g in score.groups if g.first != first) + (Group(first, last, symbol, name, barline, short),)
    return replace(score, groups=tuple(sorted(groups, key=lambda g: (ids.index(g.first), -ids.index(g.last)))))


def remove_group(score: Score, args: list[str]) -> Score:
    _need(args, 1, "remove group FIRST")
    groups = tuple(g for g in score.groups if g.first != args[0])
    if len(groups) == len(score.groups):
        raise MusicError(f"no group starts at part {args[0]}")
    return replace(score, groups=groups)


def _bar_range(score: Score, text: str) -> tuple[int, int]:
    pid, staff, _, a, b = parse_range(text)
    if pid or staff:
        raise MusicError("repeats, voltas and jumps belong to all parts; give a plain range, e.g. b5-b8")
    return score.bar_index(a), score.bar_index(b)


def cmd_repeat(score: Score, args: list[str], remove: bool = False) -> Score:
    _need(args, 1, "repeat bA-bB [TIMES] (start repeat at bA, end repeat at bB, played TIMES times, default 2)")
    i, j = _bar_range(score, args[0])
    times = int(args[1]) if len(args) > 1 else 2
    if not remove and not 2 <= times <= 10:
        raise MusicError("a repeat is played 2-10 times")
    bars = list(score.bars)
    bars[i] = replace(bars[i], repeat_start=not remove)
    bars[j] = replace(bars[j], repeat_end=0 if remove else times)
    return replace(score, bars=tuple(bars))


def cmd_volta(score: Score, args: list[str]) -> Score:
    usage = 'volta bA[-bB] NUMBERS [--open] [--text "TEXT"], e.g. volta b7-b8 1 or volta b9 2 --open'
    text = ""
    if "--text" in args:
        k = args.index("--text")
        if not "".join(args[k + 1:k + 2]).strip():
            raise MusicError(usage)
        text, args = " ".join(args[k + 1].split()), [*args[:k], *args[k + 2:]]
    _need(args, 2, usage)
    open_end = "--open" in args
    args = [x for x in args if x != "--open"]
    _need(args, 2, usage)
    i, j = _bar_range(score, args[0])
    try:
        numbers = tuple(int(x) for x in args[1].split(","))
    except ValueError:
        raise MusicError("volta numbers are like 1 or 1,2") from None
    if not all(1 <= n <= MAX_ENDINGS for n in numbers):
        raise MusicError(f"volta numbers are like 1 or 1,2, from 1 to {MAX_ENDINGS}")
    voltas = tuple(v for v in score.voltas if not (v.first <= j and i <= v.last)) + (Volta(i, j, numbers, open_end, text),)
    return replace(score, voltas=tuple(sorted(voltas, key=lambda v: v.first)))


def remove_volta(score: Score, args: list[str]) -> Score:
    _need(args, 1, "remove volta bN")
    i, _ = _bar_range(score, args[0])
    voltas = tuple(v for v in score.voltas if v.first != i)
    if len(voltas) == len(score.voltas):
        raise MusicError(f"no volta starts at {args[0]}")
    return replace(score, voltas=voltas)


def cmd_jump(score: Score, args: list[str]) -> Score:
    _need(args, 2, f"jump bN KIND [NAME]; markers at the bar start: {', '.join(MARKERS)}; jumps at its end: {', '.join(JUMPS)}")
    i, _ = _bar_range(score, args[0])
    if args[1] not in MARKERS + JUMPS:
        raise MusicError(f"jump kinds: {', '.join(MARKERS + JUMPS)}")
    name = args[2] if len(args) == 3 else ""
    if len(args) > 3 or name and (len(name.split()) != 1 or not (args[1] in ("segno", "coda", "tocoda") or args[1].startswith("ds"))):
        raise MusicError("a segno, a coda, a D.S. and a To Coda take one word as a name, e.g. jump b9 segno B and jump b16 ds B")
    jumps = tuple(x for x in score.jumps if not (x.bar == i and x.kind == args[1])) + (Jump(i, args[1], name),)
    return replace(score, jumps=tuple(sorted(jumps, key=lambda x: (x.bar, (MARKERS + JUMPS).index(x.kind)))))


def remove_jump(score: Score, args: list[str]) -> Score:
    _need(args, 1, "remove jump bN [KIND]")
    i, _ = _bar_range(score, args[0])
    jumps = tuple(x for x in score.jumps if not (x.bar == i and (len(args) < 2 or x.kind == args[1])))
    if len(jumps) == len(score.jumps):
        raise MusicError(f"no jump at {args[0]}")
    return replace(score, jumps=jumps)


def _clip_volta(v: Volta, i: int, j: int, count: int) -> Volta:
    """A volta that overlaps deleted bars i..j keeps its remaining bars."""
    first = v.first if v.first < i else (i if v.first <= j else v.first - count)
    last = v.last if v.last < i else (i - 1 if v.last <= j else v.last - count)
    return replace(v, first=first, last=max(first, last))


STRUCTURE_REMOVERS = {
    "lyrics": remove_lyrics, "lyric": remove_lyric, "grace": remove_grace, "rehearsal": remove_rehearsal, "group": remove_group, "repeat": lambda s, a: cmd_repeat(s, a, remove=True),
    "meter": remove_meter, "key": remove_key, "clef": remove_clef, "tempo": remove_tempo,
    "volta": remove_volta, "jump": remove_jump, "tuplet": remove_tuplet, "movement": remove_movement,
}


SUGGESTIONS = {
    "does not fill the bar": "write the missing beats, add rests, or repeat the write with --fill",
    "has a gap": "repeat the write with --fill, or add rests",
    "overlaps the note before it": "start it where the previous note ends, shorten that note, or write another voice",
    "crosses the bar line": "use append, which ties across bar lines",
    "incomplete": "complete the tuplet: three 1/12 make a beat of triplet eighths",
    "does not reach the same pitch": "write both notes in one call, e.g. `write R1 b1: C5/2 D5~ | D5/2 r`, or add "
                                     "`tie R1/b1.3:D5` when the next note is there",
    "cannot be written as one note": "split it into two tied notes, e.g. C4~ 1/4; C4 1/16",
}


def apply_batch(score: Score, commands: list[str], clipboard: dict | None = None, limit: Limit | None = None) -> BatchResult:
    """Apply every command, then validate; on any error nothing is applied. The commands after a mistake are tried on the score
    without it, and the error lists every one that failed; the rules of the whole score are checked when none did. `clipboard` is the
    project's clipboard; the result carries it as the commands left it. With a limit, a batch that changes something outside it is refused."""
    from .commands import CLIPBOARD
    token = CLIPBOARD.set(clipboard)
    try:
        result = _apply_batch(score, commands)
        if limit and result.changed and (place := outside(score, result.score, limit)):
            CLIPBOARD.set(clipboard)
            lines = [r["command"] for r in result.records]
            index, first = first_outside(score, accumulate(lines, _step, initial=score), limit)      # the first state is the score itself
            index = index - 1 if index else len(lines)
            raise EditError(f"{first or place} is outside {limit.text} and would change, so nothing was applied", index, lines[index - 1],
                            "keep to the limit, or give a wider one with `--only-bars` and `--only-parts`")
        return result
    finally:
        CLIPBOARD.reset(token)


def _step(score: Score, line: str) -> Score:
    score = apply_command(score, line)
    if (tempos := follow_tempos(score.tempos)) is not score.tempos:
        score = score.derive(tempos=tempos)
    pruned = tuple(_prune_slurs(_prune_tuplets(p, score.tpq)) for p in score.parts)
    return score.derive(parts=pruned) if any(a is not b for a, b in zip(pruned, score.parts)) else score


def _culprit(score: Score, lines: list[str], issue: Issue) -> int | None:
    """The command (from 1) after which the issue is there: the batch runs again and is searched by halves."""
    states = [score]
    for line in lines:
        states.append(_step(states[-1], line))

    def broken(k: int) -> bool:
        return any((i.where, i.message) == (issue.where, issue.message) for i in errors(validate(states[k])))
    low, high = 0, len(lines)
    if broken(low):
        return None                                      # it was there before the batch
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (low, middle) if broken(middle) else (middle, high)
    return high


def _apply_batch(score: Score, commands: list[str]) -> BatchResult:
    """Without anything kept from a file, the commands run without looking for it. If they brought some, as `paste` can
    from another score, they run again looking for it at each step."""
    from .commands import CLIPBOARD
    clipboard = CLIPBOARD.get()
    if any(has_kept(p) for p in score.parts):
        return _run_batch(score, commands, True)
    result = _run_batch(score, commands, False)
    if not any(has_kept(p) for p in result.score.parts):
        return result
    CLIPBOARD.set(clipboard)
    return _run_batch(score, commands, True)


def _run_batch(score: Score, commands: list[str], keeps: bool) -> BatchResult:
    from .commands import CLIPBOARD
    before, clipboard = score, CLIPBOARD.get()
    records, dropped, tidy = [], [], Tidy()
    said: dict = {}
    SAID.set(said)
    failures: list[Failure] = []
    for k, line in enumerate(c for c in commands if c.strip() and not c.strip().startswith("#")):
        try:
            MOVED.set(None)
            new = _step(score, line)
            if line.split(" ", 1)[0].lower() != "unfold":         # the signs of the bars played again
                tidy.step(score, new, MOVED.get())
            if keeps:
                new, lost = settle(score, new, removed=line.lower().split()[:2] != ["remove", "kept"])
                dropped += lost
            score = new
        except Exception as exc:
            if type(exc).__name__ == "MissingComponent" or not isinstance(exc, (MusicError, ValueError, IndexError)):
                if failures:
                    break                                # the first error is the one to correct; this one shows after it
                raise
            failure = Failure(k + 1, line, str(exc), _suggest(str(exc)), tuple(exc.close) if isinstance(exc, UnknownCommand) else None)
            failures.append(replace(failure, may_follow=may_follow(failure, failures)))
            continue
        records.append({"op": line.split(" ", 1)[0], "command": line})
    if failures:
        CLIPBOARD.set(clipboard)
        first = failures[0]
        raise EditError(first.error, first.index, first.command, first.suggestion, failures=failures)
    score, left_out = tidy.finish(score)
    issues = validate(score)
    bad = errors(issues)
    if bad:
        first = bad[0]
        lines = [r["command"] for r in records]
        CLIPBOARD.set(clipboard)
        index = _culprit(before, lines, first)
        raise EditError(f"the result is not valid: {first.where}: {first.message}"
                        + (f" (and {len(bad) - 1} more)" if len(bad) > 1 else ""), index,
                        lines[index - 1] if index else "", _suggest(first.message), True,
                        [f"{i.where}: {i.message}" for i in bad] if len(bad) > 1 else [])
    # a batch that needed finer ticks rescaled the score: compare at its resolution
    seen = before if before.tpq == score.tpq else rescale(before, score.tpq // before.tpq)
    changed = not same_music(seen, score)
    if not changed:
        score = before  # keep the ids and the resolution of the unchanged score
    return BatchResult(score, changed, touched_bars(seen, score) if changed else [],
                       [i for i in issues if i.level == "warning"], records, CLIPBOARD.get(),
                       tuple(dropped) if changed else (), left_out, tuple(said.values()) if changed else ())


def _ev_music(e: Event) -> tuple:
    return (e.staff, e.voice, e.onset, e.duration, tuple((h.pitch, h.tie, h.tie_staff, h.tie_voice, h.courtesy, h.notehead, h.fingering, h.velocity, h.tie_stop, h.tie_open, h.look, h.kept) for h in e.heads), e.marks, e.grace,
            e.display, e.whole_bar, e.hidden, e.lyrics, e.look, e.kept)


def _part_head(p: Part) -> tuple:
    return (p.id, p.name, p.abbreviation, p.instrument, p.staves, p.clefs,
            tuple((x.kind, x.staff, x.voice, x.start, x.end, x.text, x.look) for x in p.spans),
            tuple((d.kind, d.staff, d.at, d.value, d.velocity, d.look, d.kept) for d in p.directions),
            tuple((t.staff, t.voice, t.start, t.end, t.actual, t.normal) for t in p.tuplets),
            p.changes, p.repeats, p.keys, _forced(p.keys), p.transpositions, p.sounds, p.kit, p.lines, p.written_keys)


def _forced(rows) -> tuple[int, ...]:
    """The bars of the meters or keys printed also where they are in force: equality leaves this out."""
    return tuple(i for i, x in rows if x and x.forced)


def _score_head(s: Score) -> tuple:
    return (s.meta, s.bars, s.meters, s.keys, s.tempos, s.rehearsal, s.groups, s.voltas, s.jumps,
            s.movements, s.concert, len(s.parts), _forced(s.meters), _forced(s.keys))


def _musical(score: Score) -> tuple:
    """Everything musical about a score, without ids: equal for a rewrite that changes nothing."""
    return _score_head(score), tuple((_part_head(p), tuple(map(_ev_music, p.events))) for p in score.parts)


_same_grid = same_grid


def same_music(a: Score, b: Score) -> bool:
    """_musical(a) == _musical(b), skipping parts and events that are the same objects."""
    a, b = _same_grid(a, b)
    if _score_head(a) != _score_head(b):
        return False
    for p, q in zip(a.parts, b.parts):
        if p is q:
            continue
        if _part_head(p) != _part_head(q) or len(p.events) != len(q.events):
            return False
        if not all(x is y or _ev_music(x) == _ev_music(y) for x, y in zip(p.events, q.events)):
            return False
    return True


def _suggest(message: str) -> str:
    for key, hint in SUGGESTIONS.items():
        if key in message:
            return hint
    return ""


def bar_contents(score: Score) -> dict[int, tuple]:
    """Bar number -> what is written in the bar (notes, rests, marks and lyrics of every part,
    positions relative to the bar), without ids. One pass over the events."""
    out: dict[int, list] = {b.number: [] for b in score.bars}
    numbers = [b.number for b in score.bars]
    starts = [b.start for b in score.bars]

    def put(at: int, item: tuple) -> None:
        if not numbers:
            return
        k = max(0, min(len(numbers) - 1, bisect_right(starts, at) - 1))
        out[numbers[k]].append((at - starts[k], item))
    for p in score.parts:
        for e in p.events:
            put(e.onset, (p.id, "e", e.staff, e.voice, e.duration, tuple((h.pitch, h.tie, h.tie_staff, h.tie_voice, h.courtesy, h.notehead, h.fingering, h.velocity, h.tie_stop, h.tie_open, h.look, h.kept) for h in e.heads), e.marks,
                          e.grace, e.display, e.whole_bar, e.hidden, e.lyrics, e.look, e.kept))
        for x in p.spans:
            put(x.start, (p.id, "s", x.kind, x.staff, x.voice, x.end - x.start, x.text, x.look))
        for d in p.directions:
            put(home(d), (p.id, "d", d.kind, d.staff, d.value, d.velocity, d.look, d.kept))
        for t in p.tuplets:
            put(t.start, (p.id, "t", t.staff, t.voice, t.end - t.start, t.actual, t.normal))
    return {n: tuple(items) for n, items in out.items()}     # events are kept sorted, so order is stable


def _settings(score: Score) -> dict[int, list]:
    """Bar number -> what changes there for the whole score or for a part: its bar line and breaks, a meter, a key, a
    tempo, a clef and so on. Not the length, which the contents of the bar show."""
    bars = score.bars
    out: dict[int, list] = {b.number: [(b.barline, b.repeat_start, b.repeat_end, b.counted, b.system_break, b.page_break)] for b in bars}

    def put(kind: str, index: int, *item) -> None:
        out[bars[index].number].append((kind, *item))

    def at_tick(kind: str, at: int, *item) -> None:
        k = score.bar_of(at)
        put(kind, k, at - bars[k].start, *item)
    for name in ("meters", "keys", "rehearsal"):
        for i, x in getattr(score, name):
            put(name, i, x, getattr(x, "forced", False))
    for t in score.tempos:
        at_tick("tempo", t.at, None if t.old_unit and not t.own else t.bpm, t.unit, t.text, t.playback_only, t.shown, t.old_unit)
    for v in score.voltas:
        put("volta", v.first, v.last - v.first, v.numbers, v.open_end, v.text)
    for j in score.jumps:
        put("jump", j.bar, j.kind, j.name)
    for m in score.movements:
        put("movement", m.first, m.title)
    if score.concert:                                                # a setting of the whole score: said at its first bar
        put("concert-pitch", 0, "on")
    for p in score.parts:
        for at, *x in (*p.clefs, *p.changes, *p.transpositions, *p.sounds):
            at_tick(p.id, at, *x)
        for i, x in (*p.repeats, *p.keys):
            put(p.id, i, x, getattr(x, "forced", False))
        if p.kit or p.lines or p.written_keys:                       # a setting of the whole part: said at its first bar
            put(p.id, 0, p.kit, p.lines, p.written_keys)
    return out


def _touched_settings(a: Score, b: Score) -> set[int]:
    if a.bars is b.bars and _score_head(a) == _score_head(b) and all(
            p is q or (p.clefs, p.changes, p.transpositions, p.sounds, p.repeats, p.keys, _forced(p.keys), p.kit, p.lines, p.written_keys)
            == (q.clefs, q.changes, q.transpositions, q.sounds, q.repeats, q.keys, _forced(q.keys), q.kit, q.lines, q.written_keys) for p, q in zip(a.parts, b.parts)):
        return set()
    x, y = _settings(a), _settings(b)
    return {n for n in x.keys() | y.keys() if x.get(n) != y.get(n)}


def touched_bars(a: Score, b: Score) -> list[int]:
    """Bar numbers whose contents differ between two scores (bars that exist in one only count), with every bar that a line covers.

    With the same bars and parts, only the parts that changed are compared, and in them only the
    bars that hold an event, span, direction or tuplet present in one score and not the other
    (unchanged ones are the same objects); the answer is that of comparing every bar."""
    a, b = _same_grid(a, b)
    if (a.bars is not b.bars and a.bars != b.bars) or [p.id for p in a.parts] != [p.id for p in b.parts]:
        return _touched_all(a, b)
    index, n = a.bar_index_, len(a.bars)
    numbers = [x.number for x in a.bars]

    def bar(at: int) -> int:
        return max(0, min(n - 1, index._floor(at)))
    found = _touched_settings(a, b)
    for p, q in zip(a.parts, b.parts):
        if p is q:
            continue
        candidates: set[int] = set()
        for xs, ys, at in ((p.events, q.events, lambda e: e.onset), (p.spans, q.spans, lambda x: x.start),
                           (p.directions, q.directions, home), (p.tuplets, q.tuplets, lambda t: t.start)):
            ix, iy = {id(x) for x in xs}, {id(y) for y in ys}
            candidates |= {bar(at(x)) for x in xs if id(x) not in iy}
            candidates |= {bar(at(y)) for y in ys if id(y) not in ix}
        if not candidates:
            continue
        ca, cb = _part_contents(p, candidates, bar, index.starts), _part_contents(q, candidates, bar, index.starts)
        found |= {numbers[k] for k in candidates if ca.get(k) != cb.get(k)}
    return sorted(found | _covered(a, b))


def _lines(score: Score, part: Part | None, other: Part | None) -> dict[tuple, range]:
    """{what a line is and where: the indices of the bars that it covers}, for the lines of a part that the other one does not
    hold as the same objects; without a part, for the repeats and the endings."""
    bars, index = score.bars, score.bar_index_
    if part is None:
        out: dict[tuple, range] = {(bars[v.first].number, v.last - v.first, v.numbers, v.open_end, v.text): range(v.first, v.last + 1) for v in score.voltas}
        opens = 0
        for i, b in enumerate(bars):
            opens = i if b.repeat_start else opens
            if b.repeat_end:
                out["repeat", bars[opens].number, b.number, b.repeat_end] = range(opens, i + 1)
        return out
    same, out = {id(x) for x in other.spans} if other else (), {}
    for x in part.spans:
        if id(x) not in same:
            first = max(0, min(len(bars) - 1, index._floor(x.start)))
            last = max(first, min(len(bars) - 1, index._floor(x.end if x.kind in NOTE_SPANS else x.end - 1)))
            out[(bars[first].number, x.start - bars[first].start, x.kind, x.staff, x.voice, x.end - x.start, x.end_staff, x.end_voice,
                 x.from_grace, x.to_grace, x.text, x.look)] = range(first, last + 1)
    return out


def _covered(a: Score, b: Score) -> set[int]:
    """The numbers of the bars that a line, a repeat or an ending covers in one of the scores and not in the other: a slur is seen in all of
    them, and not only where it starts."""
    found: set[int] = set()
    theirs = {p.id: p for p in b.parts}
    pairs = [(p, theirs.pop(p.id, None)) for p in a.parts]
    for p, q in [*pairs, *((None, q) for q in theirs.values()), (None, None)]:
        if p is not None and p is q:
            continue
        x = _lines(a, p, q) if p or not q else {}
        y = _lines(b, q, p) if q or not p else {}
        for score, mine, others in ((a, x, y), (b, y, x)):
            found |= {score.bars[k].number for key, covered in mine.items() if key not in others for k in covered}
    return found


def _part_contents(p: Part, bars: set[int], bar, starts) -> dict[int, list]:
    """What bar_contents holds for one part, for some bar indices."""
    out: dict[int, list] = {}
    for e in p.events:
        k = bar(e.onset)
        if k in bars:
            out.setdefault(k, []).append((e.onset - starts[k], (p.id, "e", e.staff, e.voice, e.duration,
                                          tuple((h.pitch, h.tie, h.tie_staff, h.tie_voice, h.courtesy, h.notehead, h.fingering, h.velocity, h.tie_stop, h.tie_open, h.look, h.kept) for h in e.heads), e.marks, e.grace, e.display,
                                          e.whole_bar, e.hidden, e.lyrics, e.look, e.kept)))
    for x in p.spans:
        k = bar(x.start)
        if k in bars:
            out.setdefault(k, []).append((x.start - starts[k], (p.id, "s", x.kind, x.staff, x.voice, x.end - x.start, x.text, x.look)))
    for d in p.directions:
        k = bar(home(d))
        if k in bars:
            out.setdefault(k, []).append((home(d) - starts[k], (p.id, "d", d.kind, d.staff, d.value, d.velocity, d.look, d.kept)))
    for t in p.tuplets:
        k = bar(t.start)
        if k in bars:
            out.setdefault(k, []).append((t.start - starts[k], (p.id, "t", t.staff, t.voice, t.end - t.start,
                                                               t.actual, t.normal)))
    return out


def _touched_all(a: Score, b: Score) -> list[int]:
    ca, cb = bar_contents(a), bar_contents(b)
    lengths_a = {x.number: x.length for x in a.bars}
    lengths_b = {x.number: x.length for x in b.bars}
    sa, sb = _settings(a), _settings(b)
    return sorted({n for n in set(ca) | set(cb) if ca.get(n) != cb.get(n) or lengths_a.get(n) != lengths_b.get(n) or sa.get(n) != sb.get(n)}
                  | _covered(a, b))


__all__ = ["apply_batch", "apply_command", "EditError", "BatchResult", "fill_rests", "extend_bars", "INSTRUMENTS"]


from . import commands  # noqa: E402,F401  (its commands use the helpers above and join COMMANDS)
