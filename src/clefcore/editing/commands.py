"""Edit commands of docs/Commands.md: clipboard, notes and chords, instruments, pickup and
composition aids. They share the helpers of edit.py and are registered in its COMMANDS table.
"""
from __future__ import annotations

import contextvars
import re
from dataclasses import replace
from fractions import Fraction

from . import edit as _edit
from .edit import (cmd_ottava as _ottava, NotHere, _bar_number, change_notes, _events_at, _lane, _need, _options, _replace_event, _set_events, _shift_all,
                   append, change_parts, cmd_transpose, extend_bars, fill_rests, move_part_bars, say)
from ..score.text import format_beat
from ..score.kept import home
from ..score.instruments import TABLE as INSTRUMENTS, transposed_name
from ..score.model import NOTE_SPANS, NOTE_SPAN_NAMES, main_at, tie_target, AUTOMATIC, NOTEHEADS, ordered_marks, same_grid, span_order, Bar, Event, Head, Part, Score, from_dict, lane_rank, make_part, sorted_events, tidy_part, to_dict
from ..score.pitch import ACC_PATTERN, STEPS, MusicError, Pitch, clef_place, parse_interval, parse_key, parse_pitch, whole
from ..score.look import choose, height, unseen
from ..score.sound import own_sound
from ..score.harmony import transpose_symbol
from .primitives import alone, bar_range, change_events, fix_ties, fresh, lanes, map_chords, map_pitches, select, untie
from .cleftext import Item, Lane, parse_address, parse_lane, parse_whole

Q = Fraction
CLIPBOARD: contextvars.ContextVar[dict | None] = contextvars.ContextVar("clipboard", default=None)


# ---- selections ------------------------------------------------------------------------------

_lanes_of = lanes



def _slur_lane(x, staff: int, voice: int, end_staff: int, end_voice: int):
    """A slur in (staff, voice) that ends in (end_staff, end_voice), with the end lane stored
    only where it differs."""
    return replace(x, staff=staff, voice=voice, end_staff=end_staff if end_staff != staff else 0,
                   end_voice=end_voice if end_voice != voice else 0)

def _range(score: Score, text: str):
    return bar_range(score, text)


def clear(score: Score, pid, staff, voice, i: int, j: int) -> Score:
    """Empty the selected lanes in bars i..j: notes become rests, and marks of those lanes go."""
    start, end = score.bars[i].start, score.bars[j].end
    for p, s, v in _lanes_of(score, pid, staff, voice):
        part = score.part(p.id)
        inside = lambda e: e.staff == s and e.voice == v and start <= e.onset < end  # noqa: E731
        before = [e for e in part.lane(s, v) if e.end == start and not e.grace]
        events = [e for e in part.events if not inside(e)]
        whole_staff = voice is None

        def goes(x) -> bool:
            if x.kind in NOTE_SPANS:                        # its two notes are what holds it
                return (x.staff, x.voice) == (s, v) and start <= x.start < end or x.end_lane == (s, v) and start <= x.end < end
            return whole_staff and x.staff == s and (start <= x.start < end or start < x.end <= end)
        spans = tuple(x for x in part.spans if not goes(x))
        directions = tuple(d for d in part.directions if not (whole_staff and d.staff == s and start <= home(d) < end))
        tuplets = tuple(t for t in part.tuplets if not (t.staff == s and t.voice == v and start <= t.start < end))
        score = score.with_part(replace(part, spans=spans, directions=directions, tuplets=tuplets))
        score = _set_events(score, score.part(p.id), events)
        for e in before:
            for h in e.heads:
                if h.tie:
                    score = _untie(score, p.id, e, h.pitch)
        if v == 1:
            score = fill_rests(score, p.id, s, 1, i, j)
    return score


def _tie_safe(handler):
    def wrapped(score: Score, args: list[str]) -> Score:
        return fix_ties(handler(score, args))
    return wrapped


def _untie(score: Score, pid: str, e: Event, pitch: Pitch) -> Score:
    return untie(score, pid, [(e.id, pitch)])


# ---- clipboard: copy, cut, paste ---------------------------------------------------------------

def cmd_copy(score: Score, args: list[str]) -> Score:
    from .edit import cmd_copy as copy_to
    if len(args) >= 3 and args[1] == "to":
        return copy_to(score, args)
    _need(args, 1, "copy RANGE (to the clipboard), e.g. copy violin/b1-b4; or copy RANGE to bN")
    if len(args) > 1:
        raise MusicError("copy RANGE, or copy RANGE to bN")
    pid, staff, voice, i, j = _range(score, args[0])
    if pid:
        score.part(pid)
    CLIPBOARD.set({"score": to_dict(score), "part": pid, "staff": staff, "voice": voice, "first": i, "last": j})
    return score


def cmd_cut(score: Score, args: list[str]) -> Score:
    _need(args, 1, "cut RANGE, e.g. cut b3-b4 or cut violin/b3")
    cmd_copy(score, args[:1])
    pid, staff, voice, i, j = _range(score, args[0])
    return clear(score, pid, staff, voice, i, j)


def cmd_paste(score: Score, args: list[str]) -> Score:
    _need(args, 1, "paste bN [--octave up|down], e.g. paste flute/b9")
    clip = CLIPBOARD.get()
    if not clip:
        raise MusicError("the clipboard is empty; `copy` or `cut` a range first")
    octave = 0
    if "--octave" in args:
        k = args.index("--octave")
        word = args[k + 1] if k + 1 < len(args) else ""
        octave = {"up": 1, "down": -1}.get(word)
        if octave is None:
            raise MusicError("--octave takes up or down")
        args = args[:k] + args[k + 2:]
        _need(args, 1, "paste bN [--octave up|down], e.g. paste flute/b9")
    return paste(score, from_dict(clip["score"]), clip, parse_address(args[0]), octave)


def paste(score: Score, src: Score, sel: dict, target, octave: int = 0) -> Score:
    if target.beat is not None or target.pitch is not None:
        raise MusicError("paste at the start of a bar, e.g. paste b9 or paste flute/b9")
    score, src = same_grid(score, src)            # one time grid for both: the finer of the two
    i, j = sel["first"], sel["last"]
    count = j - i + 1
    if target.bar + count - 1 > score.bars[-1].number:
        score = extend_bars(score, target.bar + count - 1 - score.bars[-1].number)
    t = score.bar_index(target.bar)
    for k in range(count):
        if src.bars[i + k].length != score.bars[t + k].length:
            raise MusicError(f"bar {src.bars[i + k].number} of the clipboard and bar {score.bars[t + k].number} "
                             "differ in length")
    src_start, src_end = src.bars[i].start, src.bars[j].end
    dst_start, dst_end = score.bars[t].start, score.bars[t + count - 1].end
    delta = dst_start - src_start
    # which source lanes go to which target lanes
    if sel["part"] is None and target.part is None and target.lane is None:
        pairs = []
        for p in src.parts:
            if p.id not in {x.id for x in score.parts}:
                raise MusicError(f"the clipboard holds part {p.id}, which this score does not have")
            pairs.append((p, score.part(p.id)))
    else:
        if sel["part"] is None and len(src.parts) > 1:
            raise MusicError("the clipboard holds several parts; paste without a part, e.g. paste b9")
        source = src.part(sel["part"]) if sel["part"] else src.parts[0]
        dest = score.part(target.part or (target.lane.part if target.lane else None) or
                          (source.id if source.id in {x.id for x in score.parts} else None))
        pairs = [(source, dest)]
    for source, dest in pairs:
        lanes = []                                  # (source staff, voice) -> (target staff, voice)
        for e in source.events:
            if src_start <= e.onset < src_end and (not sel["staff"] or e.staff == sel["staff"]) and \
                    (not sel["voice"] or e.voice == sel["voice"]):
                if (e.staff, e.voice) not in [x[0] for x in lanes]:
                    staff = (target.lane.staff if target.lane and target.lane.staff else
                             e.staff if not sel["staff"] else 1 if dest.staves < sel["staff"] else sel["staff"])
                    voice = target.lane.voice if target.lane and target.lane.voice else e.voice
                    if staff > dest.staves:
                        raise MusicError(f"part {dest.id} has no staff {staff}; paste one staff at a time, "
                                         f"e.g. copy {source.id}.R/b1-b4")
                    lanes.append(((e.staff, e.voice), (staff, voice)))
        mapping = dict(lanes)
        if len(set(mapping.values())) != len(mapping):
            raise MusicError("two copied voices would land in one voice; paste a single voice")
        dest = score.part(dest.id)
        targets = set(mapping.values())
        keep = [e for e in dest.events if not ((e.staff, e.voice) in targets and dst_start <= e.onset < dst_end)]
        new = []
        for e in source.events:
            if (e.staff, e.voice) not in mapping or not src_start <= e.onset < src_end:
                continue
            staff, voice = mapping[(e.staff, e.voice)]
            s_steps, s_semis = source.transposition_at(e.onset)          # what sounds stays
            d_steps, d_semis = dest.transposition_at(e.onset + delta)
            steps, semis = s_steps - d_steps + 7 * octave, s_semis - d_semis + 12 * octave
            heads = tuple(replace(h, pitch=h.pitch.transpose(steps, semis) if (steps, semis) != (0, 0) else h.pitch,
                                  tie=h.tie and e.end != src_end, tie_stop=False) for h in e.heads)
            score, copy = fresh(score, e, staff=staff, voice=voice, onset=e.onset + delta, heads=heads)
            new.append(copy)
        dest = score.part(dest.id)
        staff_map = {k[0]: v[0] for k, v in mapping.items()}
        if sel["voice"] or target.lane and target.lane.voice:             # one voice: what belongs to its staff stays with the others
            staff_map = {s: d for s, d in staff_map.items() if alone(source, s, {v for x, v in mapping if x == s}, src_start, src_end)
                         and alone(dest, d, {v for x, v in targets if x == d}, dst_start, dst_end)}
        spans = [x for x in dest.spans if not (dst_start <= x.start < dst_end and (
            (x.staff, x.voice) in targets if x.kind in NOTE_SPANS else x.staff in staff_map.values()))]
        for x in source.spans:
            on_notes = x.kind in NOTE_SPANS
            key = (x.staff, x.voice) if on_notes else next((k for k in mapping if k[0] == x.staff and x.staff in staff_map), None)
            if key in mapping and src_start <= x.start and (x.end < src_end if on_notes else x.end <= src_end):
                score, (sid,) = score.new_ids("s")
                staff, voice = mapping[key]
                moved = replace(x, id=sid, staff=staff, voice=voice if on_notes else 0,
                                start=x.start + delta, end=x.end + delta)
                if x.end_staff or x.end_voice:          # the end lane follows its own mapping, when copied
                    end = mapping.get(x.end_lane)
                    if end is None:
                        continue
                    moved = _slur_lane(moved, staff, voice, *end)
                spans.append(moved)
        directions = [d for d in dest.directions if not (d.staff in staff_map.values() and dst_start <= home(d) < dst_end)]
        for d in source.directions:
            if d.staff in staff_map and src_start <= home(d) < src_end:
                score, (did,) = score.new_ids("d")
                directions.append(replace(d, id=did, staff=staff_map[d.staff], at=d.at + delta))
        tuplets = [x for x in dest.tuplets if not ((x.staff, x.voice) in targets and dst_start <= x.start < dst_end)]
        for x in source.tuplets:
            if (x.staff, x.voice) in mapping and src_start <= x.start < src_end:
                score, (tid,) = score.new_ids("t")
                staff, voice = mapping[(x.staff, x.voice)]
                tuplets.append(replace(x, id=tid, staff=staff, voice=voice, start=x.start + delta, end=x.end + delta))
        dest = score.part(dest.id)
        score = score.with_part(replace(dest, events=sorted_events(keep + new),
                                        spans=tuple(sorted(spans, key=span_order)),
                                        directions=tuple(sorted(directions, key=lambda d: (d.at, d.staff, d.id))),
                                        tuplets=tuple(sorted(tuplets, key=lambda x: (x.start, x.staff, x.voice)))))
        for staff in {s for s, _ in targets}:
            score = fill_rests(score, dest.id, staff, 1, t, t + count - 1)
        part = score.part(dest.id)
        for e in part.events:
            if (e.staff, e.voice) in targets and e.end == dst_start:
                for h in e.heads:
                    if h.tie:
                        score = _untie(score, dest.id, e, h.pitch)
    return score


def cmd_delete(score: Score, args: list[str]) -> Score:
    """`delete b3-b4`, `delete violin/b3`: empty whole bars; otherwise a note or chord."""
    from .edit import cmd_delete_dispatch
    if args and re.fullmatch(r"(?:[A-Za-z0-9.-]+/)?b\d+(?:-b?\d+)?", args[0]):
        pid, staff, voice, i, j = _range(score, args[0])
        return clear(score, pid, staff, voice, i, j)
    return cmd_delete_dispatch(score, args)


# ---- notes and chords --------------------------------------------------------------------------

def _one(score: Score, text: str, notes: bool = True) -> tuple[Part, Event]:
    (part, e), = _events_at(score, parse_address(text), need_notes=notes)
    return part, e


def cmd_add(score: Score, args: list[str]) -> Score:
    _need(args, 2, "add note ADDRESS PITCH..., add instrument NAME, add pickup LENGTH")
    what, rest = args[0], args[1:]
    if what == "instrument":
        return change_parts(score, ["add", *rest])
    if what == "pickup":
        return add_pickup(score, rest)
    if what != "note":
        raise MusicError("add note, add instrument or add pickup")
    _need(rest, 2, "add note ADDRESS PITCH [PITCH...], e.g. add note b3.1 G4")
    part, e = _one(score, rest[0], notes=False)
    if e.whole_bar:
        from ..score.notation import notate
        if notate(score.quarters(e.duration)) is None:
            raise MusicError("this whole-bar rest is not one note value long; write the bar with `write` instead")
        e2 = replace(e, whole_bar=False)
        score = _replace_event(score, part, e, e2)
        part, e = score.part(part.id), e2
    pitches = [parse_pitch(x) for x in rest[1:]]
    have = {h.pitch.midi for h in e.heads}
    if any(p.midi in have for p in pitches) or len({p.midi for p in pitches}) != len(pitches):
        raise MusicError("the chord already has that pitch")
    score, ids = score.new_ids("n", len(pitches))
    heads = tuple(sorted(e.heads + tuple(Head(x, p) for x, p in zip(ids, pitches)), key=lambda h: h.pitch.midi))
    new = replace(e, heads=heads)
    return _replace_event(score, part, e, new)


def cmd_harmonic(score: Score, args: list[str]) -> Score:
    """harmonic ADDRESS [natural|artificial|off]: the sign of a harmonic, or a diamond a fourth above the note."""
    usage = "harmonic ADDRESS [natural|artificial|off], e.g. harmonic b3.1, or harmonic b3.1 artificial"
    kind = args[1] if len(args) > 1 else "natural"
    if not 1 <= len(args) <= 2 or kind not in ("natural", "artificial", "off"):
        raise MusicError(usage)
    part, e = _one(score, args[0])
    if any(h.pitch.drum for h in e.heads):
        raise MusicError("a percussion sound has no harmonics")
    if kind == "natural":
        return _replace_event(score, part, e, replace(e, marks=ordered_marks((*e.marks, "harmonic")) if "harmonic" not in e.marks else e.marks))
    if kind == "artificial":
        if len(e.heads) != 1 or e.heads[0].notehead == "diamond":
            raise MusicError("an artificial harmonic needs one note, the one that is stopped; for others write the diamond, e.g. `A4+D5/diamond`")
        tied = _tied_on(part, e, e.heads[0].pitch)
        if any(len(x.heads) != 1 for x in tied):
            raise MusicError("the note is tied into a chord; write the diamonds by hand, e.g. `A4+D5/diamond`")
        score, ids = score.new_ids("n", len(tied))
        return change_events(score, part.id, {x.id: replace(x, heads=(*x.heads, Head(i, x.heads[0].pitch.transpose(3, 5), x.heads[0].tie, notehead="diamond")))
                                             for i, x in zip(ids, tied)})
    if "harmonic" not in e.marks and not any(h.notehead == "diamond" for h in e.heads):
        raise MusicError(f"no harmonic at {args[0]}")
    new = {}
    for x in _tied_on(part, e, e.heads[0].pitch):
        heads = tuple(h for h in x.heads if h.notehead != "diamond") or tuple(replace(h, notehead="") for h in x.heads)
        new[x.id] = replace(x, marks=tuple(m for m in x.marks if m != "harmonic"), heads=heads)
    return change_events(score, part.id, new)


def _tied_on(part: Part, e: Event, pitch: Pitch) -> list[Event]:
    """A note and those that it is tied on to."""
    index, out = main_at(part), [e]
    while (h := next((x for x in out[-1].heads if x.pitch.midi == pitch.midi and x.tie), None)) and (after := tie_target(index, out[-1], h)):
        out.append(after)
    return out


def cmd_set(score: Score, args: list[str]) -> Score:
    usage = "set length ADDRESS LENGTH [--shift] | set voice ADDRESS N | set staff ADDRESS R|L|N"
    _need(args, 3, usage)
    if args[3:] not in ([], ["--shift"]) or args[3:] and args[0] != "length":
        raise MusicError(usage)
    what, address, value = args[0], args[1], args[2]
    part, e = _one(score, address, notes=what != "length")
    if what == "length":
        if args[3:]:
            from ..score.notation import notate
            from .inbar import set_length_and_shift
            length = parse_whole(value)
            if length <= 0 or notate(length) is None:
                raise MusicError(f"a length of {value} cannot be written as one note")
            return set_length_and_shift(score, part.id, e, score.ticks(length))
        if e.grace:                       # its written value; it takes no time in the bar
            from ..score.notation import plain
            length = parse_whole(value)
            if length <= 0 or plain(length) is None:
                raise MusicError(f"a grace note cannot be written as {value}")
            return change_events(score, part.id, {e.id: replace(e, display=score.ticks(length))})
        return set_length(score, part, e, parse_whole(value))
    if what == "voice":
        if not value.isdigit() or not 1 <= int(value) <= 4:
            raise MusicError("voices are 1-4")
        return relane(score, part, e, e.staff, int(value))
    if what == "staff":
        staff = {"R": 1, "L": 2}.get(value.upper(), int(value) if value.isdigit() else 0)
        if not 1 <= staff <= part.staves:
            raise MusicError(f"part {part.id} has {part.staves} staff" + ("s" if part.staves > 1 else ""))
        return relane(score, part, e, staff, e.voice)
    raise MusicError("set length, set voice or set staff")


def set_length(score: Score, part: Part, e: Event, length: Q) -> Score:
    """A note's new length, given in quarters."""
    from ..score.notation import notate
    if length <= 0 or notate(length) is None:
        raise MusicError(f"a length of {length / 4} whole notes cannot be written as one note")
    length = score.ticks(length)
    index = score.bar_of(e.onset)
    bar = score.bars[index]
    if e.onset + length > bar.end:
        if score.meter_at(index).free:
            raise MusicError(f"the new length runs past the end of b{bar.number}, which has no meter; add --shift to make it longer")
        raise MusicError("the new length runs past the bar line; tie into the next bar with `append` or `tie`")
    end = e.onset + length
    lane = [x for x in part.lane(e.staff, e.voice) if x.id != e.id]
    gone = [x for x in lane if e.onset < x.onset < end or (x.is_rest and e.onset < x.onset < bar.end)]
    events = [x for x in part.events if x not in gone and x.id != e.id]
    heads = e.heads
    nxt = next((x for x in sorted(lane, key=lambda x: x.onset) if x not in gone and not x.grace and x.onset == end), None)
    heads = tuple(replace(h, tie=h.tie and nxt is not None and h.pitch in [y.pitch for y in nxt.heads]) for h in heads)
    events.append(replace(e, duration=length, heads=heads, whole_bar=False))
    gone_notes = {x.onset for x in gone if x.heads}
    if gone_notes:
        lost = ", ".join(f"{'+'.join(h.pitch.name for h in x.heads)} at b{bar.number}.{format_beat(score, index, x.onset - bar.start)}"
                         for x in sorted(gone, key=lambda x: x.onset) if x.heads)
        say(("lost", part.id, e.id), f"the new length took the place of {lost}; --shift moves the later notes instead")
    part = replace(part, spans=tuple(x for x in part.spans if not (
        x.kind in NOTE_SPANS and ((x.staff, x.voice) == (e.staff, e.voice) and x.start in gone_notes
                                  or x.end_lane == (e.staff, e.voice) and x.end in gone_notes))))
    score = _set_events(score, part, events)
    for x in gone:
        prev = [y for y in events if (y.staff, y.voice) == (e.staff, e.voice) and y.end == x.onset and y.id != e.id]
        for y in prev:
            for h in y.heads:
                if h.tie:
                    score = _untie(score, part.id, y, h.pitch)
    return fill_rests(score, part.id, e.staff, e.voice, index, index)


def relane(score: Score, part: Part, e: Event, staff: int, voice: int, heads=None) -> Score:
    """Move an event (or some of its heads) to another staff or voice; the target must be free
    (rests or nothing) for the event's whole length."""
    if (staff, voice) == (e.staff, e.voice) and heads is None:
        raise MusicError("the note is already there")
    if e.whole_bar or e.is_rest:
        raise MusicError("move notes, not rests")
    heads = heads if heads is not None else e.heads
    index = score.bar_of(e.onset)
    target = [x for x in part.lane(staff, voice) if not x.grace
              and x.onset < e.end and e.onset < x.end]
    if any(not x.is_rest for x in target):
        raise MusicError(f"voice {voice} of staff {staff} has notes there; empty it first")
    graces = [x for x in part.lane(e.staff, e.voice) if x.grace and x.onset == e.onset]
    moving_all = len(heads) == len(e.heads)
    bar = score.bars[index]
    in_bar = list(part.window(staff, voice, bar.start, bar.end))
    skeleton = all(x.is_rest for x in in_bar)
    if skeleton:
        # the target voice is free in this bar: give it the source voice's rhythm as rests, so that
        # tuplets stay complete
        target = in_bar
    events = [x for x in part.events if x not in target and x.id != e.id and not (moving_all and x in graces)]
    if skeleton:
        source = [x for x in part.lane(e.staff, e.voice) if not x.grace
                  and bar.start <= x.onset < bar.end and x.id != e.id]
        score, rids = score.new_ids("r", len(source))
        events += [Event(r, staff, voice, x.onset, x.duration, whole_bar=x.whole_bar) for r, x in zip(rids, source)]
        copies = []
        for t in part.tuplets:
            if (t.staff, t.voice) == (e.staff, e.voice) and bar.start <= t.start < bar.end:
                score, (tid,) = score.new_ids("t")
                copies.append(replace(t, id=tid, staff=staff, voice=voice))
        part = replace(part, tuplets=tuple(x for x in part.tuplets if not ((x.staff, x.voice) == (staff, voice) and
                                                                        bar.start <= x.start < bar.end)) + tuple(copies))
    score, (eid,) = score.new_ids("e")
    # a tie on a moved note follows it: re-point it at the lane its target stayed in, so the tie
    # survives the move as a cross-staff or cross-voice tie instead of being dropped
    def _follow(h: Head) -> Head:
        if not h.tie:
            return replace(h, tie_staff=0, tie_voice=0)
        t_staff, t_voice = h.tie_lane(e)
        return replace(h, tie_staff=t_staff if t_staff != staff else 0,
                       tie_voice=t_voice if t_voice != voice else 0)
    moved = replace(e, id=eid, staff=staff, voice=voice, heads=tuple(_follow(h) for h in heads),
                    lyrics=e.lyrics if moving_all else ())
    events.append(moved)
    if moving_all:
        events += [replace(g, staff=staff, voice=voice) for g in graces]
        events.append(Event(e.id, e.staff, e.voice, e.onset, e.duration))
    else:
        events.append(replace(e, heads=tuple(h for h in e.heads if h not in heads)))
    score = _set_events(score, part, events)
    part = score.part(part.id)
    lane = (e.staff, e.voice)
    left = [x for x in part.spans if moving_all and x.kind in NOTE_SPANS
            and ((x.staff, x.voice) == lane and x.start == e.onset or x.end_lane == lane and x.end == e.onset)]
    if left:
        say(("line", part.id, e.id), f"{part.id}: the {', '.join(dict.fromkeys(NOTE_SPAN_NAMES.get(x.kind, x.kind) for x in left))} of the note that "
            "moved to another voice is gone; write it again if it is still wanted")
    score = score.with_part(replace(part, spans=tuple(x for x in part.spans if x not in left)))
    # a tie that led into the moved note follows it too: re-point it at the note's new lane
    moved_pitches = {h.pitch for h in heads}
    changes = {}
    for y in part.events:
        if y.end != e.onset:
            continue
        heads2 = tuple(replace(z, tie_staff=staff if staff != y.staff else 0,
                               tie_voice=voice if voice != y.voice else 0)
                       if z.tie and z.tie_lane(y) == (e.staff, e.voice) and z.pitch in moved_pitches else z
                       for z in y.heads)
        if heads2 != y.heads:
            changes[y.id] = replace(y, heads=heads2)
    if changes:
        score = change_events(score, part.id, changes)
    if moving_all and e.voice > 1:
        part = score.part(part.id)
        bar = score.bars[index]
        lane = list(part.window(e.staff, e.voice, bar.start, bar.end))
        if all(x.is_rest for x in lane):
            score = _set_events(score, part, [x for x in part.events if x not in lane])
    score = fill_rests(score, part.id, staff, voice, index, index)
    return fill_rests(score, part.id, e.staff, e.voice, index, index)


def cmd_split(score: Score, args: list[str]) -> Score:
    _need(args, 2, "split chord ADDRESS [--voice N]: the top note stays, the rest go to the next voice")
    if args[0] != "chord":
        raise MusicError("split chord ADDRESS")
    opts = _options(args[2:], ("--voice",))
    part, e = _one(score, args[1])
    if len(e.heads) < 2:
        raise MusicError("that is a single note, not a chord")
    voice = int(opts.get("--voice", e.voice + 1))
    if not 1 <= voice <= 4 or voice == e.voice:
        raise MusicError("give another voice, 1-4")
    return relane(score, part, e, e.staff, voice, heads=e.heads[:-1])


def _two_lanes(score: Score, args: list[str], usage: str):
    _need(args, 3, usage)
    a, b = parse_lane(args[1]), parse_lane(args[2])
    if a.part != b.part or a.staff != b.staff or a.voice == b.voice:
        raise MusicError("give two voices of one staff, e.g. R1 R2")
    part, staff, _ = _lane(score, a)
    first, last = (0, len(score.bars) - 1)
    if len(args) > 3:
        words = args[4:] if args[3] == "in" else args[3:]
        if len(words) != 1:
            raise MusicError(f"usage: {usage}")
        _, _, _, first, last = _range(score, words[0])
    return part, staff, a.voice, b.voice, first, last


def cmd_swap(score: Score, args: list[str]) -> Score:
    part, staff, v1, v2, i, j = _two_lanes(score, args, "swap voices R1 R2 [in b1-b8]")
    if args[0] != "voices":
        raise MusicError("swap voices R1 R2")
    start, end = score.bars[i].start, score.bars[j].end
    other = {v1: v2, v2: v1}
    inside = lambda staff_, voice_, at: staff_ == staff and voice_ in other and start <= at < end  # noqa: E731
    events = [replace(e, voice=other[e.voice], hidden=False) if inside(e.staff, e.voice, e.onset) else e
              for e in part.events]
    def swapped(x):
        if x.kind not in NOTE_SPANS or not inside(x.staff, x.voice, x.start):
            return x
        end_staff, end_voice = x.end_lane
        if inside(end_staff, end_voice, x.end):
            end_voice = other[end_voice]
        return _slur_lane(x, x.staff, other[x.voice], end_staff, end_voice)
    spans = tuple(swapped(x) for x in part.spans)
    tuplets = tuple(replace(x, voice=other[x.voice]) if inside(x.staff, x.voice, x.start) else x for x in part.tuplets)
    score = score.with_part(replace(part, spans=spans, tuplets=tuplets))
    score = _set_events(score, score.part(part.id), events)
    return fill_rests(score, part.id, staff, 1, i, j)


def cmd_join(score: Score, args: list[str]) -> Score:
    part, staff, keep_v, from_v, i, j = _two_lanes(score, args, "join voices R1 R2 [in b1-b8]")
    if args[0] != "voices":
        raise MusicError("join voices R1 R2")
    start, end = score.bars[i].start, score.bars[j].end
    lane = lambda v: {e.onset: e for e in part.events if (e.staff, e.voice) == (staff, v)  # noqa: E731
                      and not e.grace and start <= e.onset < end}
    keep, take = lane(keep_v), lane(from_v)
    events = list(part.events)
    for at, x in sorted(take.items()):
        if x.is_rest:
            continue
        y = keep.get(at)
        if y is None or y.duration != x.duration:
            bar = score.bars[score.bar_of(at)].number
            raise MusicError(f"in bar {bar} the voices do not have the same rhythm; join them where they do")
        have = {h.pitch.midi for h in y.heads}
        added = tuple(h for h in x.heads if h.pitch.midi not in have)
        verses = {l.verse for l in y.lyrics}
        merged = replace(y, heads=tuple(sorted(y.heads + added, key=lambda h: h.pitch.midi)),
                         whole_bar=False,
                         marks=y.marks + tuple(m for m in x.marks if m not in y.marks),
                         lyrics=y.lyrics + tuple(l for l in x.lyrics if l.verse not in verses))
        events[events.index(y)] = merged
    events = [e for e in events if not ((e.staff, e.voice) == (staff, from_v) and start <= e.onset < end)]
    kept_lines = {(x.kind, x.start, x.end) for x in part.spans if x.kind in NOTE_SPANS and (x.staff, x.voice) == (staff, keep_v)}
    spans = []
    for x in part.spans:
        if x.kind in NOTE_SPANS and (x.staff, x.voice) == (staff, from_v) and start <= x.start < end:
            if (x.kind, x.start, x.end) not in kept_lines and x.end < end:
                end_staff, end_voice = x.end_lane
                if (end_staff, end_voice) == (staff, from_v):
                    end_voice = keep_v
                spans.append(_slur_lane(x, staff, keep_v, end_staff, end_voice))
            continue
        spans.append(x)
    part = replace(part, spans=tuple(spans),
                   tuplets=tuple(x for x in part.tuplets if not ((x.staff, x.voice) == (staff, from_v)
                                                                 and start <= x.start < end)))
    score = score.with_part(part)
    return _set_events(score, score.part(part.id), events)


def respell(p: Pitch, prefer: str | None = None) -> Pitch:
    """Another spelling of the same sound. prefer: 'flats' or 'sharps'; None toggles."""
    if p.drum:
        raise MusicError(f"{p.name} is a percussion sound and has no other spelling")
    options = []
    for step_shift in (-2, -1, 1, 2):
        index = STEPS.index(p.step) + 7 * p.octave + step_shift
        step, octave = STEPS[index % 7], index // 7
        candidate = Pitch(step, 0, octave)
        alter = p.midi - candidate.midi
        if abs(alter) <= 2:
            options.append(Pitch(step, alter, octave))
    if prefer == "flats":
        best = [x for x in options + [p] if x.alter <= 0]
        return min(best, key=lambda x: (abs(x.alter), x.alter != -1)) if best else p
    if prefer == "sharps":
        best = [x for x in options + [p] if x.alter >= 0]
        return min(best, key=lambda x: (abs(x.alter), x.alter != 1)) if best else p
    single = [x for x in options if abs(x.alter) <= (1.5 if p.quarter_tone else max(1, abs(p.alter)))]
    if not single:
        raise MusicError(f"{p.name} has no other spelling without a double accidental; use `pitch` to choose one")
    return min(single, key=lambda x: (abs(x.alter), x.alter * p.alter > 0))


def cmd_enharmonic(score: Score, args: list[str]) -> Score:
    _need(args, 1, "enharmonic ADDRESS[:PITCH] or enharmonic RANGE flats|sharps")
    if len(args) > 1 and args[1] in ("flats", "sharps"):
        prefer = args[1]
        score, _ = map_pitches(score, select(score, args[0]),
                               lambda p, key: respell(p, prefer) if p.alter or p.step in tuple("EBCF") else None)
        return score
    if len(args) > 1:
        raise MusicError("usage: enharmonic ADDRESS[:PITCH] or enharmonic RANGE flats|sharps")
    a = parse_address(args[0])
    part, e = _one(score, args[0])
    targets = [h for h in e.heads if a.pitch is None or h.pitch == a.pitch]
    if not targets:
        raise MusicError("no such note")
    mapping = {h.pitch: respell(h.pitch) for h in targets}
    lane = sorted((x for x in part.lane(e.staff, e.voice) if not x.grace),
                  key=lambda x: x.onset)
    k = lane.index(e)
    chain = [e]
    back, pitches = k, set(mapping)
    while pitches and back > 0 and lane[back - 1].end == lane[back].onset and \
            any(h.tie and h.pitch in pitches for h in lane[back - 1].heads):
        back -= 1
        pitches = {h.pitch for h in lane[back].heads if h.tie and h.pitch in pitches}
        chain.insert(0, lane[back])
    pitches = set(mapping)
    while pitches and k + 1 < len(lane) and any(h.tie and h.pitch in pitches for h in lane[k].heads):
        pitches = {h.pitch for h in lane[k].heads if h.tie and h.pitch in pitches}
        k += 1
        chain.append(lane[k])
    for x in chain:
        if x is not e and not any(h.pitch in mapping for h in x.heads):
            continue
        score = _replace_event(score, score.part(part.id), next(y for y in score.part(part.id).events if y.id == x.id),
                               replace(x, heads=tuple(replace(h, pitch=mapping.get(h.pitch, h.pitch)) for h in x.heads)))
    return score


def cmd_octave(score: Score, args: list[str]) -> Score:
    _need(args, 2, "octave up|down RANGE, e.g. octave up R1/b1-b4")
    if args[0] not in ("up", "down"):
        raise MusicError("octave up or octave down")
    return cmd_transpose(score, [args[1], args[0], "P8"])


def cmd_replace(score: Score, args: list[str]) -> Score:
    _need(args, 2, "replace PITCH PITCH [in RANGE], e.g. replace B4 Bb4 in b1-b8, or replace B Bb (every octave)")
    old, new = args[0], args[1]
    where = args[3:] if args[2:3] == ["in"] else args[2:]
    if len(where) > 1 or len(args) > 2 and not where:         # not the whole score, when the range cannot be read
        raise MusicError("usage: replace PITCH PITCH [in RANGE], e.g. replace B4 Bb4 in b1-b8")
    rng = where[0] if where else None
    octave_free = re.fullmatch(rf"[A-G]({ACC_PATTERN})?", old) is not None
    if octave_free != (re.fullmatch(rf"[A-G]({ACC_PATTERN})?", new) is not None):
        raise MusicError("give both pitches with an octave (B4 Bb4) or both without (B Bb)")

    def swap(p: Pitch) -> Pitch | None:
        if octave_free:
            a, b = parse_pitch(old + "4"), parse_pitch(new + "4")
            if (p.step, p.alter) != (a.step, a.alter):
                return None
            return min((Pitch(b.step, b.alter, p.octave + k) for k in (-1, 0, 1)),
                       key=lambda q: abs(q.midi - p.midi))
        return parse_pitch(new) if p == parse_pitch(old) else None
    score, found = map_pitches(score, select(score, rng), lambda p, key: swap(p), "the replacement")
    if not found:
        raise MusicError(f"no {old} in that range")
    return score


# ---- instruments -------------------------------------------------------------------------------

def cmd_instrument(verb: str):
    def handler(score: Score, args: list[str]) -> Score:
        if not args or args[0] != "instrument":
            raise MusicError(f"{verb} instrument ..." if verb != "remove" else "remove instrument ID")
        rest = args[1:]
        if verb == "remove":
            return remove_instrument(score, rest)
        if verb == "rename":
            return change_parts(score, [verb, *rest])
        if verb == "change":
            return change_instrument(score, rest)
        if verb == "move":
            return move_instrument(score, rest)
        if verb == "duplicate":
            return duplicate_instrument(score, rest)
        raise MusicError(f"unknown: {verb} instrument")
    return handler


def change_instrument(score: Score, args: list[str]) -> Score:
    _need(args, 2, "change instrument ID[/bN] INSTRUMENT, e.g. change instrument violin viola "
                   "or change instrument violin/b3 clarinet-bb")
    if "/" in args[0]:
        return _change_instrument_at(score, args[0], args[1])
    part = score.part(args[0])
    # its own transposition goes with the old instrument, up to the first change within the part
    first_change = part.changes[0][0] if part.changes else score.end
    # so does its program; the volume and the pan belong to the player
    sound = replace(part.sound_at(0), program=0) if part.sounds and args[1] != "concert" else part.sound_at(0)
    plain = tidy_part(replace(part, transpositions=tuple(row for row in part.transpositions if row[0] >= first_change),
                              sounds=((0, sound), *((at, x) for at, x in part.sounds if at > 0))))
    if args[1] == "concert":
        if len(args) != 2:
            raise MusicError("change instrument ID concert")
        if INSTRUMENTS[part.instrument].transposition == (0, 0):
            return score.with_part(keep_sound(part, plain)) if plain != part else score
        args = [part.id, part.instrument + "-concert"]
    if args[1] not in INSTRUMENTS:
        raise MusicError(f"unknown instrument {args[1]!r}; `clefcore instruments` lists them")
    old, new = INSTRUMENTS[part.instrument], INSTRUMENTS[args[1]]
    _same_notes(part, new)
    if old.staves != new.staves:
        raise MusicError(f"{new.name} has {new.staves} staff(s) and {part.id} has {part.staves}; "
                         "add the new instrument and paste the music instead")
    if new.key == old.key + "-concert" or old.key == new.key + "-concert":
        return score.with_part(keep_sound(part, replace(plain, instrument=new.key)))
    fresh = make_part((), args[1])
    clefs = tuple((at, s, fresh.clefs[s - 1][2] if at == 0 else c) for at, s, c in part.clefs)
    name = new.name if part.name in (old.name, transposed_name(old.name, part.transposition_at(0))) else part.name
    return score.with_part(keep_sound(part, replace(plain, instrument=args[1], name=name, abbreviation=new.abbreviation,
                                                    clefs=clefs)))


def _same_notes(part: Part, new, start: int = 0) -> None:
    """Refuse an instrument that cannot play the kind of notes that the part has."""
    found = next((h.pitch for e in part.events if e.onset >= start for h in e.heads if bool(h.pitch.drum) != new.percussion), None)
    if found is not None:
        raise MusicError(f"{part.id} has {found.name}, and {new.name} plays {'percussion sounds such as snare' if new.percussion else 'pitches'}: "
                         "change the notes first, e.g. `replace`, or add the new instrument")


def cmd_kit(score: Score, args: list[str]) -> Score:
    """kit PART SOUND PLACE [HEAD] | auto: where a percussion sound of a part is written, and its note head."""
    usage = "kit PART SOUND PLACE [HEAD], e.g. kit drums hihat G5 x, or kit drums hihat auto"
    _need(args, 3, usage)
    part, stroke = score.part(args[0]), parse_pitch(args[1])
    if not stroke.drum:
        raise MusicError(f"{args[1]} is a pitch: name a percussion sound such as snare; usage: {usage}")
    rows = tuple(row for row in part.kit if row[0] != stroke.midi)
    if args[2:] not in (["auto"], ["off"]):
        head = args[3] if len(args) == 4 else part.written_as(stroke)[1]
        if len(args) > 4 or not re.fullmatch(r"[A-G]-?\d", args[2]) or head and head not in NOTEHEADS:
            raise MusicError(f"usage: {usage}; the place is named as in the treble clef, the head is one of {', '.join(NOTEHEADS)}")
        row = args[2], "" if head == "normal" else head
        rows += ((stroke.midi, *row),) if row != replace(part, kit=()).written_as(stroke) else ()
    return score.with_part(replace(part, kit=tuple(sorted(rows))))


def cmd_position(score: Score, args: list[str]) -> Score:
    """position ADDRESS[:SOUND] PLACE | auto: where one percussion note is written, apart from the kit, or a rest."""
    usage = "position ADDRESS[:SOUND] PLACE or auto, e.g. position drums/b1.1:snare E5, or position b1.2 +4 for a rest"
    if len(args) != 2 or args[1] not in ("auto", "off") and not re.fullmatch(r"[A-G]-?\d|[+-]?\d\d?", args[1]):
        raise MusicError(usage)

    def change(part: Part, e: Event, pitch) -> Event:
        value = "" if args[1] in ("auto", "off") else args[1]
        if e.is_rest:
            if value:
                value = height(STEPS.index(value[0]) + 7 * int(value[1:]) - clef_place(part.clef_at(e.staff, e.onset)) - 4
                               if value[0] in STEPS else int(value))
            return replace(e, look=choose(e.look, "position", value))
        if value and value[0] not in STEPS:
            raise NotHere(usage)
        if not any(h.pitch.drum and pitch in (None, h.pitch) for h in e.heads):
            raise NotHere(f"no percussion note or rest at {args[0]}; only these have a place apart from their sound")
        return replace(e, heads=tuple(replace(h, look=choose(h.look, "position", "" if value == part.written_as(h.pitch)[0] else value))
                                      if h.pitch.drum and pitch in (None, h.pitch) else h for h in e.heads))
    return change_notes(score, args[0], change, rests=True)


def cmd_staff_lines(score: Score, args: list[str]) -> Score:
    """staff-lines PART N | auto: the number of lines of the staves of a part."""
    if len(args) != 2 or args[1] not in ("auto", "off", *"123456789"):
        raise MusicError("staff-lines PART N (1 to 9) or auto, e.g. staff-lines drums 1")
    part = score.part(args[0])
    lines = 0 if args[1] in ("auto", "off") else int(args[1])
    return score.with_part(replace(part, lines=0 if lines == replace(part, lines=0).staff_lines else lines))


def cmd_written_key(score: Score, args: list[str]) -> Score:
    """written-key PART KEY|flats|sharps|auto: which of two keys that sound alike a part is written in."""
    usage = "written-key PART KEY|flats|sharps|auto, e.g. written-key clarinet Db (D flat where it would have C sharp)"
    if len(args) != 2:
        raise MusicError(usage)
    part = score.part(args[0])
    groups = {"auto": (), "flats": (-6, -5), "sharps": (5, 6)}
    if args[1] in groups:
        return score.with_part(replace(part, written_keys=groups[args[1]]))
    key = parse_key(args[1])
    if abs(key.fifths) < 5:
        raise MusicError(f"{key.name} is written in one way only; choose between Db and C#, Gb and F#, B and Cb")
    others = [x for x in part.written_keys if (x - key.fifths) % 12]
    return score.with_part(replace(part, written_keys=tuple(sorted((*others, key.fifths)))))


def keep_sound(old: Part, new: Part) -> Part:
    """The part `new` with the notes and chord symbols of `old` written so that they sound as before."""
    def interval(at: int) -> tuple[int, int]:
        a, b = old.transposition_at(at), new.transposition_at(at)
        return a[0] - b[0], a[1] - b[1]
    events = tuple(replace(e, heads=tuple(replace(h, pitch=h.pitch.transpose(*interval(e.onset))) for h in e.heads))
                   if e.heads and interval(e.onset) != (0, 0) else e for e in old.events)
    directions = tuple(replace(d, value=transpose_symbol(d.value, *interval(d.at)))
                       if d.kind == "chord" and interval(d.at) != (0, 0) else d for d in old.directions)
    return replace(new, events=events, directions=directions)


def cmd_transposition(score: Score, args: list[str]) -> Score:
    """transposition PART[/bN] PITCH: how the part sounds, where its instrument table does not say it."""
    usage = ("transposition PART[/bN] PITCH, up|down INTERVAL, sounding or off, e.g. transposition trumpet Eb, "
             "transposition horn down M9 or transposition clarinet/b9 A")
    _need(args, 2, usage)
    pid, _, bar = args[0].partition("/")
    if bar and not re.fullmatch(r"b[0-9]+", bar):
        raise MusicError(f"a transposition changes at a bar line: name the bar only, e.g. {pid}/b3")
    part = score.part(pid)
    at = score.bars[score.bar_index(int(bar[1:]))].start if bar else 0
    usual = INSTRUMENTS[part.instrument_at(at)].transposition
    if args[1:] == ["off"]:
        new = usual
    elif args[1:] == ["sounding"]:
        new = (0, 0)
    elif len(args) == 3 and args[1] in ("up", "down"):
        sign = 1 if args[1] == "up" else -1
        steps, semis = parse_interval(args[2])
        new = (sign * steps, sign * semis)
    elif len(args) == 2 and re.fullmatch(r"[A-G][#b]?", args[1]):
        # a written C sounds this pitch, in the octave nearest to the usual sound of the instrument
        p = parse_pitch(args[1] + "4")
        new = min(((STEPS.index(p.step) + 7 * k, p.midi - 60 + 12 * k) for k in range(-3, 3)),
                  key=lambda t: (abs(t[1] - usual[1]), -t[1]))
    else:
        raise MusicError(usage)
    if abs(new[1]) > 48:
        raise MusicError("a transposition is at most four octaves")
    if bar:                                          # from a bar on: the written notes stay
        return score.with_part(tidy_part(replace(part, transpositions=(*part.transpositions, (at, new)))))
    first_change = part.changes[0][0] if part.changes else score.end
    rows = ((0, new), *(row for row in part.transpositions if row[0] >= first_change))
    name = INSTRUMENTS[part.instrument].name
    if part.name in (name, transposed_name(name, part.transposition_at(0))):
        name = name if new in (usual, (0, 0)) else transposed_name(name, new)
    else:
        name = part.name
    return score.with_part(keep_sound(part, tidy_part(replace(part, transpositions=rows, name=name))))


def cmd_sound(score: Score, args: list[str]) -> Score:
    """sound PART[/bN] [program N] [volume N] [pan N]: how the part is played, where its instrument does not say it."""
    usage = ("sound PART[/bN] program N, volume N, pan N or auto, e.g. sound violin program 49 volume 80 pan -30, "
             "sound violin volume auto or sound violin/b9 program 46")
    _need(args, 2, usage)
    pid, _, bar = args[0].partition("/")
    if bar and not re.fullmatch(r"b[0-9]+", bar):
        raise MusicError(f"a sound changes at a bar line: name the bar only, e.g. {pid}/b3")
    part = score.part(pid)
    at = score.bars[score.bar_index(int(bar[1:]))].start if bar else 0
    if args[1:] in (["auto"], ["off"]):
        sound = AUTOMATIC
    else:
        limits = {"program": (1, 128), "volume": (0, 100), "pan": (-180, 180)}
        if len(args) % 2 == 0 or any(x not in limits for x in args[1::2]):
            raise MusicError(usage)
        sound = part.sound_at(at)
        for name, text in zip(args[1::2], args[2::2]):
            if text in ("auto", "off"):
                sound = replace(sound, **{name: 0 if name == "program" else None})
                continue
            low, high = limits[name]
            if not re.fullmatch(r"\d+" if name == "program" else r"-?\d+(\.\d+)?", text) or not low <= float(text) <= high:
                raise MusicError(f"bad {name} {text!r}: use {low} to {high}, or auto")
            sound = replace(sound, **{name: int(text) if name == "program" else whole(float(text))})
        sound = own_sound(part.instrument_at(at), sound.program, sound.volume, sound.pan)
    return score.with_part(tidy_part(replace(part, sounds=(*(row for row in part.sounds if row[0] != at), (at, sound)))))


def _change_instrument_at(score: Score, target: str, instrument: str) -> Score:
    """An instrument change within a part, from a bar onward: the written notes stay, and the
    instrument in effect (so the transposition, the sounding pitch and the label) changes there."""
    pid, _, qual = target.partition("/")
    if not re.fullmatch(r"b[0-9]+", qual):
        raise MusicError(f"bad instrument address {target!r}: name the bar only, e.g. violin/b3")
    part = score.part(pid)
    if instrument not in INSTRUMENTS:
        raise MusicError(f"unknown instrument {instrument!r}; `clefcore instruments` lists them")
    at = score.bars[score.bar_index(int(qual[1:]))].start
    _same_notes(part, INSTRUMENTS[instrument], at)
    changes = tuple(c for c in part.changes if c[0] != at) + ((at, instrument),)
    own = tuple(row for row in part.transpositions if row[0] != at)
    sounds = tuple(row for row in part.sounds if row[0] != at)
    return score.with_part(tidy_part(replace(part, changes=tuple(sorted(changes)), transpositions=own, sounds=sounds)))


def move_instrument(score: Score, args: list[str]) -> Score:
    _need(args, 3, "move instrument ID before|after OTHER")
    part, where, other = score.part(args[0]), args[1], score.part(args[2])
    if where not in ("before", "after") or part.id == other.id:
        raise MusicError("move instrument ID before|after OTHER")
    rest = [p for p in score.parts if p.id != part.id]
    k = rest.index(other) + (where == "after")
    parts = tuple(rest[:k] + [part] + rest[k:])
    return replace(score, parts=parts, groups=regroup(score, [p.id for p in parts]))


def regroup(score: Score, order: list[str]) -> tuple:
    """Part groups after the parts are reordered or removed: each group keeps its members, which
    must stay next to each other."""
    old = [p.id for p in score.parts]
    groups = []
    for g in score.groups:
        members = [x for x in old[old.index(g.first):old.index(g.last) + 1] if x in order]
        if not members:
            continue
        places = sorted(order.index(x) for x in members)
        if places != list(range(places[0], places[0] + len(places))):
            raise MusicError(f"the move would split the group {g.first}-{g.last} or put another instrument "
                             f"inside it; remove the group first (`remove group {g.first}`)")
        groups.append(replace(g, first=order[places[0]], last=order[places[-1]]))
    return tuple(groups)


def duplicate_instrument(score: Score, args: list[str]) -> Score:
    _need(args, 1, 'duplicate instrument ID [--id NEW] [--name "NAME"]')
    part = score.part(args[0])
    opts = _options(args[1:], ("--id", "--name"))
    named = make_part(score.parts, part.instrument, opts.get("--name", part.name + " 2"), opts.get("--id", ""))
    copy = replace(part, id=named.id, name=named.name)
    events, spans, directions, tuplets = [], [], [], []
    for e in part.events:
        score, twin = fresh(score, e)
        events.append(twin)
    for items, out, prefix in ((part.spans, spans, "s"), (part.directions, directions, "d"),
                               (part.tuplets, tuplets, "t")):
        for x in items:
            score, (xid,) = score.new_ids(prefix)
            out.append(replace(x, id=xid))
    copy = replace(copy, events=sorted_events(events), spans=tuple(spans), directions=tuple(directions),
                   tuplets=tuple(tuplets))
    k = [p.id for p in score.parts].index(part.id) + 1
    return replace(score, parts=score.parts[:k] + (copy,) + score.parts[k:])


# ---- pickup ------------------------------------------------------------------------------------

def add_pickup(score: Score, args: list[str]) -> Score:
    _need(args, 1, "add pickup LENGTH, e.g. add pickup 1/4 (a quarter-note upbeat)")
    if score.has_pickup:
        raise MusicError(f"the score has a pickup already; change it with `delete bars b{score.bars[0].number}` "
                         "and `add pickup`")
    length = parse_whole(args[0])
    meter = score.meter_at(0)
    if meter.free:
        raise MusicError("without a meter the first bar can have any length: `bar b1 length 1/4`")
    if not 0 < length < meter.length:
        raise MusicError(f"a pickup is shorter than a full bar of {meter.text}")
    length = score.ticks(length)
    clefs0 = {p.id: {(s, c) for at, s, c in p.clefs if at == 0} for p in score.parts}
    tempo0 = {t.at for t in score.tempos if t.at == 0}
    score = _shift_all(score, 0, length)
    parts = []
    for p in score.parts:
        clefs = tuple((0, s, c) if (s, c) in clefs0[p.id] and at == length else (at, s, c) for at, s, c in p.clefs)
        clefs = tuple(sorted(set(clefs), key=lambda x: (x[0], x[1])))
        parts.append(replace(p, clefs=tuple(x for x in clefs if not (x[0] == length and (x[1], x[2]) in clefs0[p.id])),
                             changes=tuple((0 if at == length else at, name) for at, name in p.changes),
                             transpositions=tuple((0 if at == length else at, t) for at, t in p.transpositions),
                             sounds=tuple((0 if at == length else at, x) for at, x in p.sounds)))
    tempos = tuple(replace(t, at=0) if t.at == length and tempo0 else t for t in score.tempos)
    up = lambda items: tuple((i + 1 if i > 0 else 0, v) for i, v in items)  # noqa: E731
    bars = (Bar(0, 0, length),) + tuple(replace(b, start=b.start + length) for b in score.bars)
    score = replace(score, parts=tuple(parts), tempos=tempos, bars=bars, meters=up(score.meters), keys=up(score.keys),
                    rehearsal=tuple((i + 1, v) for i, v in score.rehearsal),
                    voltas=tuple(replace(v, first=v.first + 1, last=v.last + 1) for v in score.voltas),
                    jumps=tuple(replace(x, bar=x.bar + 1) for x in score.jumps),
                    movements=tuple(replace(m, first=m.first + 1 if m.first > 0 else 0) for m in score.movements))
    score = move_part_bars(score, lambda k: k + 1, len(score.bars) - 1)
    for p in score.parts:
        for s in range(1, p.staves + 1):
            score = fill_rests(score, p.id, s, 1, 0, 0)
    return score


# ---- composition aids --------------------------------------------------------------------------

def _scale(score: Score, args: list[str], factor: Q, name: str) -> Score:
    """Lengths times `factor` (2: augment, 1/2: diminish); times in ticks, items in quarters."""
    _need(args, 1, f"{name} RANGE [to bN], e.g. {name} violin/b1-b2 to b5")
    pid, staff, voice, i, j = _range(score, args[0])
    target = i
    if len(args) > 1 and (len(args) != 3 or args[1] != "to"):
        raise MusicError(f"{name} RANGE, or {name} RANGE to bN")
    if len(args) == 3:
        number = _bar_number(args[2])
        if number > score.bars[-1].number:
            score = extend_bars(score, number - score.bars[-1].number)
        target = score.bar_index(number)
    start, end = score.bars[i].start, score.bars[j].end
    plans = []
    for p, s, v in _lanes_of(score, pid, staff, voice):
        evs = sorted(p.window(s, v, start, end),
                     key=lambda e: (e.onset, lane_rank(e)))
        items = [Item(None, tuple((h.pitch, h.tie) for h in e.heads), e.is_rest, False, e.grace,
                      score.quarters(e.duration) * factor,
                      None if e.display is None else score.quarters(e.display), e.marks,
                      tuple((h.courtesy, h.notehead, h.fingering, h.velocity, unseen(h)) for h in e.heads), e.hidden) for e in evs]
        plans.append((p.id, s, v, items))
    scaled = lambda x: score.ticks(score.quarters(x) * factor)  # noqa: E731  (refused unless whole ticks)
    total = scaled(end - start)
    t0 = score.bars[target].start
    stop = t0 + total
    while stop > score.end:
        score = extend_bars(score, 1)
    last = score.bar_of(stop - 1)
    first_clear, last_clear = (min(i, target), max(j, last)) if target == i else (target, last)
    where = lambda x: t0 + scaled(x - start)  # noqa: E731
    carried = []          # (part id, staff, voice, lyrics by new onset, spans, directions, tuplets)
    seen_staves = set()
    for pid_, s, v, _ in plans:
        part = score.part(pid_)
        lyr = {where(e.onset): e.lyrics for e in part.events
               if (e.staff, e.voice) == (s, v) and start <= e.onset < end and e.lyrics and not e.grace}
        spans = [x for x in part.spans if x.staff == s and x.voice in (0, v) and start <= x.start and x.end <= end
                 and (x.kind in NOTE_SPANS or voice is None and (pid_, s) not in seen_staves)]
        dirs = [d for d in part.directions if d.staff == s and start <= home(d) < end and (pid_, s) not in seen_staves
                and voice is None]
        tups = [t for t in part.tuplets if (t.staff, t.voice) == (s, v) and start <= t.start and t.end <= end]
        for t in tups:        # a tuplet stays inside one bar: refuse rather than lose its bracket
            a, b = score.bar_of(where(t.start)), score.bar_of(where(t.end) - 1)
            if a != b:
                from .cleftext import address_text
                raise MusicError(f"{name} would carry the {t.actual}:{t.normal} tuplet at "
                                 f"{address_text(score, pid_, s, t.start)} across the bar line after "
                                 f"b{score.bars[a].number}; a tuplet stays inside one bar. Remove the tuplet "
                                 f"first (remove tuplet), or {name} a range where it lands inside a bar")
        seen_staves.add((pid_, s))
        looks = {where(e.onset): (e.look, {h.pitch: (h.look, h.kept) for h in e.heads}) for e in part.events
                 if (e.staff, e.voice) == (s, v) and start <= e.onset < end and not e.grace
                 and (e.look or any(h.look or h.kept for h in e.heads))}
        carried.append((pid_, s, v, lyr, spans, dirs, tups, looks))
    for pid_, s, v, _ in plans:
        score = clear(score, pid_, s, v, first_clear, last_clear)
    for pid_, s, v, lyr, spans, dirs, *_ in carried:      # moved marks leave their old places
        part = score.part(pid_)
        ids, lo, hi = {d.id for d in dirs}, score.bars[first_clear].start, score.bars[last_clear].end
        score = score.with_part(replace(part, directions=tuple(d for d in part.directions if d.id not in ids), spans=tuple(
            x for x in part.spans if voice or x.staff != s or x.kind in NOTE_SPANS or not (lo <= x.start < hi or lo < x.end <= hi))))
    for pid_, s, v, items in plans:
        notes = [x for x in items]
        if not any(not x.rest for x in notes):
            continue
        while notes and notes[-1].rest:
            notes.pop()
        score = append(score, Lane(pid_, s, v), notes, _address_at(score, t0))
    for pid_, s, v, lyr, spans, dirs, tups, looks in carried:
        part = score.part(pid_)
        events = [replace(e, lyrics=lyr[e.onset]) if (e.staff, e.voice) == (s, v) and e.onset in lyr and e.heads
                  and not e.grace else e for e in part.events]
        events = [replace(e, look=looks[e.onset][0], heads=tuple(replace(h, look=look, kept=kept) for h in e.heads
                                                                  for look, kept in [looks[e.onset][1].get(h.pitch, ((), ()))]))
                  if (e.staff, e.voice) == (s, v) and e.onset in looks and e.heads and not e.grace else e for e in events]
        new_spans, new_dirs = list(part.spans), list(part.directions)
        onsets = {e.onset for e in events if (e.staff, e.voice) == (s, v) and e.heads and not e.grace}
        for x in spans:
            if x.kind in NOTE_SPANS and not {where(x.start), where(x.end)} <= onsets:
                continue          # its notes were merged into ties; the slur cannot be placed
            score, (sid,) = score.new_ids("s")
            new_spans.append(replace(x, id=sid, start=where(x.start), end=where(x.end)))
        for d in dirs:
            score, (did,) = score.new_ids("d")
            new_dirs.append(replace(d, id=did, at=where(d.at)))
        new_tuplets = list(score.part(pid_).tuplets)
        for t in tups:        # explicit tuplets keep their ratio (each stays in one bar, checked above)
            score, (tid,) = score.new_ids("t")
            new_tuplets.append(replace(t, id=tid, start=where(t.start), end=where(t.end)))
        part = score.part(pid_)
        score = score.with_part(replace(part, spans=tuple(sorted(new_spans, key=span_order)),
                                        directions=tuple(sorted(new_dirs, key=lambda d: (d.at, d.staff, d.id))),
                                        tuplets=tuple(sorted(new_tuplets, key=lambda x: (x.start, x.staff, x.voice)))))
        score = _set_events(score, score.part(pid_), events)
    return score


def _address_at(score: Score, at: int):
    from .cleftext import _bare, address_text
    return parse_address(_bare(address_text(score, score.parts[0].id, 1, at)))


def cmd_augment(score: Score, args: list[str]) -> Score:
    return _scale(score, args, Q(2), "augment")


def cmd_diminish(score: Score, args: list[str]) -> Score:
    return _scale(score, args, Q(1, 2), "diminish")


def _diatonic(p: Pitch) -> int:
    return 7 * p.octave + STEPS.index(p.step)


def cmd_invert(score: Score, args: list[str]) -> Score:
    _need(args, 1, "invert RANGE [around PITCH], e.g. invert b1-b4 around E4 (diatonic, in the key)")
    if len(args) > 1 and (args[1] != "around" or len(args) != 3):
        raise MusicError("usage: invert RANGE [around PITCH], e.g. invert b1-b4 around E4")
    axis = parse_pitch(args[2]) if len(args) > 1 else None
    sel = select(score, args[0])
    if axis is None:     # one axis for every voice: the first note of the range (top part first)
        firsts = [min((e for e in score.part(pid_).events if (e.staff, e.voice) == (s_, v) and sel.start <= e.onset
                       < sel.end and e.heads), key=lambda e: e.onset, default=None) for pid_, s_, v in sel.lanes]
        firsts = [e for e in firsts if e is not None]
        if not firsts:
            raise MusicError("no notes in that range")
        axis = next((e.heads[-1].pitch for e in sorted(firsts, key=lambda e: e.onset) if not e.heads[-1].pitch.drum), None)
    if axis is None or axis.drum:
        raise MusicError("percussion sounds have no pitch to invert")

    def mirror(pitches: tuple[Pitch, ...], key) -> tuple[Pitch, ...]:
        out = []
        for p in pitches:
            if p.drum:
                out.append(p)
                continue
            d = 2 * _diatonic(axis) - _diatonic(p)
            step, octave = STEPS[d % 7], d // 7
            alter = key.alter_of(step) - (p.alter - key.alter_of(p.step))
            if abs(alter) > 2:
                raise MusicError(f"inverting {p.name} needs a triple accidental")
            out.append(Pitch(step, alter, octave))
        if len({q.midi for q in out}) != len(out):          # a chromatic chord: mirror the sounds
            from ..formats.midi import spell
            out = [spell(2 * axis.midi - p.midi, key) for p in pitches]
        return tuple(out)
    score, _ = map_chords(score, sel, mirror, "inverting")
    return score


def cmd_retrograde(score: Score, args: list[str]) -> Score:
    _need(args, 1, "retrograde RANGE, e.g. retrograde b1-b4")
    pid, staff, voice, i, j = _range(score, args[0])
    if len({b.length for b in score.bars[i:j + 1]}) != 1:
        raise MusicError("retrograde needs bars of one length")
    start, end = score.bars[i].start, score.bars[j].end
    mirror = lambda a, b: (start + end - b, start + end - a)  # noqa: E731
    for p, s, v in _lanes_of(score, pid, staff, voice):
        part = score.part(p.id)
        inside = list(part.window(s, v, start, end))
        if not inside:
            continue
        main = sorted((e for e in inside if not e.grace), key=lambda e: e.onset)
        links = set()                                   # (event id, pitch) ties after reversal
        for a, b in zip(main, main[1:]):
            for h in a.heads:
                if h.tie and h.pitch in [x.pitch for x in b.heads]:
                    links.add((b.id, h.pitch))
        new_onset = {e.id: mirror(e.onset, e.end)[0] for e in main}
        moved = []
        for e in inside:
            if e.grace:
                owner = next((m for m in main if m.onset == e.onset), None)
                at = new_onset[owner.id] if owner else start + end - e.onset
                moved.append(replace(e, onset=at))
            else:
                moved.append(replace(e, onset=new_onset[e.id], heads=tuple(
                    replace(h, tie=(e.id, h.pitch) in links) for h in e.heads)))
        moved = _lyrics_to_chain_starts(moved)
        events = [e for e in part.events if e not in inside] + moved
        spans = tuple(x for x in part.spans if not (x.staff == s and x.voice in (0, v) and start <= x.start < end))
        tuplets = tuple(replace(x, start=mirror(x.start, x.end)[0], end=mirror(x.start, x.end)[1])
                        if (x.staff, x.voice) == (s, v) and start <= x.start < end else x for x in part.tuplets)
        score = score.with_part(replace(part, spans=spans, tuplets=tuplets))
        score = _set_events(score, score.part(p.id), events)
        part = score.part(p.id)
        for e in part.events:
            if (e.staff, e.voice) == (s, v) and e.end == start:
                for h in e.heads:
                    if h.tie:
                        score = _untie(score, p.id, e, h.pitch)
        last = max(moved, key=lambda e: e.onset)
        if any(h.tie for h in last.heads) and last.end == end:
            score = _untie(score, p.id, last, next(h.pitch for h in last.heads if h.tie))
    return score


def _lyrics_to_chain_starts(events: list[Event]) -> list[Event]:
    """Move syllables from notes that are tied into (which take none, as in lyric_notes) to the
    first note of their tie chain; a verse the first note already has stays where it is."""
    main = sorted((e for e in events if not e.grace), key=lambda e: e.onset)
    lyrics = {e.id: list(e.lyrics) for e in main}
    first, tied = None, set()
    for e in main:
        continues = bool(e.heads) and bool(tied) and {h.pitch for h in e.heads} <= tied
        if not continues:
            first = e if e.heads else None
        elif lyrics[e.id] and first is not None:
            have = {x.verse for x in lyrics[first.id]}
            move = [x for x in lyrics[e.id] if x.verse not in have]
            lyrics[first.id] = sorted(lyrics[first.id] + move, key=lambda x: x.verse)
            lyrics[e.id] = [x for x in lyrics[e.id] if x not in move]
        tied = {h.pitch for h in e.heads if h.tie}
    return [replace(e, lyrics=tuple(lyrics[e.id])) if e.id in lyrics and tuple(lyrics[e.id]) != e.lyrics else e
            for e in events]


def cmd_remove(score: Score, args: list[str]) -> Score:
    from .elements import remove
    if args and args[0] == "instrument":
        return remove_instrument(score, args[1:])
    return remove(score, args)


def remove_instrument(score: Score, args: list[str]) -> Score:
    """remove instrument ID: a part and its music; remove instrument ID/bN: the change of instrument there."""
    _need(args, 1, "remove instrument ID or ID/bN")
    if "/" in args[0]:
        pid, _, bar = args[0].partition("/")
        part, at = score.part(pid), score.bars[_edit._bar_of(score, bar, "an instrument changes")].start
        if at not in dict(part.changes):
            raise MusicError(f"no instrument change at {args[0]}; {part.instrument_at(at)} plays there")
        changes = tuple(c for c in part.changes if c[0] != at)
        return score.with_part(tidy_part(replace(part, changes=changes)))
    part = score.part(args[0])
    order = [p.id for p in score.parts if p.id != part.id]
    groups = regroup(score, order)
    return change_parts(replace(score, groups=groups), ["remove", part.id])


def cmd_regroup(score: Score, args: list[str]) -> Score:
    """regroup RANGE: notate the durations along the meter (regroup.py); what sounds is unchanged."""
    from .regroup import regroup
    _need(args, 1, "regroup RANGE, e.g. regroup b5-b8 or regroup piano.R1/b1-b4")
    if len(args) > 1:
        raise MusicError("regroup RANGE, e.g. regroup b5-b8")
    score, _ = regroup(score, select(score, args[0]))
    return score


def cmd_unfold(score: Score, args: list[str]) -> Score:
    """unfold: write the repeats, voltas and jumps out, in the order they are played (unfold.py)."""
    from ..score.unfold import unfold
    if args:
        raise MusicError("unfold takes no arguments: it writes out the whole score as it is played")
    score, _ = unfold(score)
    return score


def cmd_shift(score: Score, args: list[str]) -> Score:
    from .shift import cmd_shift
    return cmd_shift(score, args)


COMMANDS = {
    "remove": cmd_remove, "shift": _tie_safe(cmd_shift), "regroup": cmd_regroup, "unfold": cmd_unfold,
    "copy": cmd_copy, "cut": cmd_cut, "paste": cmd_paste, "delete": cmd_delete,
    "add": cmd_add, "set": cmd_set, "split": cmd_split, "swap": _tie_safe(cmd_swap), "join": cmd_join,
    "enharmonic": _tie_safe(cmd_enharmonic), "octave": lambda s, a: _ottava(s, a[1:]) if a[:1] == ["line"] else _tie_safe(cmd_octave)(s, a), "replace": _tie_safe(cmd_replace),
    "transpose": _tie_safe(cmd_transpose),    "transposition": cmd_transposition, "sound": cmd_sound, "kit": cmd_kit, "harmonic": cmd_harmonic, "staff-lines": cmd_staff_lines, "written-key": cmd_written_key, "position": cmd_position, "change": cmd_instrument("change"), "move": cmd_instrument("move"), "duplicate": cmd_instrument("duplicate"),
    "rename": cmd_instrument("rename"),
    "augment": _tie_safe(cmd_augment), "diminish": _tie_safe(cmd_diminish), "invert": _tie_safe(cmd_invert),
    "retrograde": cmd_retrograde,
}

_edit.COMMANDS.update(COMMANDS)
