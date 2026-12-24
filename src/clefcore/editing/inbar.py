"""Changes inside one bar: going on after the notes of a voice, and moving its later notes. A bar with a meter keeps its
length; a bar without one becomes as long as its notes."""
from __future__ import annotations

from dataclasses import replace

from ..score.change import fill_rests, set_events
from ..score.kept import home
from ..score.model import NOTE_SPANS, Event, Score, main_at, tie_target
from ..score.pitch import MusicError
from ..score.text import format_beat
from .cleftext import Address, Item, Lane
from .edit import _lane, _put, _set_bar_length, extend_bars, say

Key = tuple[str, int, int]           # part id, staff, voice


def _whole(score: Score, ticks: int) -> str:
    return str(score.quarters(ticks) / 4)


def _no_room(score: Score, index: int, wanted: int, room: int) -> str:
    number = score.bars[index].number
    return f"{_whole(score, wanted)} does not fit in b{number}, which " + (f"has room for {_whole(score, room)}" if room > 0 else "is full")


def _name(score: Score, key: Key) -> str:
    part = score.part(key[0])
    lane = f"{'RL'[key[1] - 1] if part.keyboard else key[1]}{key[2]}"
    return f"{part.id}.{lane}" if len(score.parts) > 1 else lane


def _in_bar(score: Score, key: Key, index: int) -> list:
    bar = score.bars[index]
    return [e for e in score.part(key[0]).window(key[1], key[2], bar.start, bar.end) if not e.grace]


def _notes_end(score: Score, key: Key, index: int) -> int:
    """Where the last note of a voice ends in a bar; the start of the bar without notes."""
    return max((e.end for e in _in_bar(score, key, index) if e.heads), default=score.bars[index].start)


def _others_end(score: Score, key: Key, index: int) -> int:
    """Where the last note of every other voice ends in a bar."""
    bar = score.bars[index]
    return max((e.end for p in score.parts for e in p.events if e.heads and bar.start <= e.onset < bar.end
                and (p.id, e.staff, e.voice) != key), default=bar.start)


def written_end(score: Score, key: Key, index: int) -> int:
    """Where a voice goes on in a bar: after its last note. Without a meter, rests after it count as written when no other
    voice has notes up to there, because nothing else can have made the bar that long."""
    notes = _notes_end(score, key, index)
    if not score.meter_at(index).free:
        return notes
    written = max((e.end for e in _in_bar(score, key, index) if not e.whole_bar), default=notes)
    others = _others_end(score, key, index)
    return written if others < written or others <= notes else notes


def without_rests_from(score: Score, key: Key, index: int, at: int, plain: bool = False) -> Score:
    """The voice without the rests of the bar that reach past a position, after its last note; `plain`: and without every
    other rest there that says nothing more, so that they are laid out again."""
    lane = _in_bar(score, key, index)
    last = max((e.onset for e in lane if e.heads), default=-1)
    gone = {e.id for e in lane if e.is_rest and e.onset > last
            and (e.end > at or plain and not (e.marks or e.look or e.kept))}
    part = score.part(key[0])
    return set_events(score, part, [e for e in part.events if e.id not in gone]) if gone else score


def tell_end(score: Score, key: Key, index: int) -> None:
    """Say where the voice goes on, so that whoever writes need not read the bar again."""
    bar, at = score.bars[index], written_end(score, key, index)
    free = score.meter_at(index).free
    if at >= bar.end and not free:
        text = f"b{bar.number} is full"
    else:
        text = f"the next note goes at b{bar.number}.{format_beat(score, index, at - bar.start)}"
        if free:
            text = f"b{bar.number} is {_whole(score, bar.length)} long; {text}"
    say(("end", key), f"{_name(score, key)}: {text}")


def bar_named(score: Score, number: int) -> tuple[Score, int]:
    """The index of a bar; the one after the last is added."""
    last = score.bars[-1].number
    if number == last + 1:
        score = extend_bars(score, 1)
    elif number > last:
        raise MusicError(f"the last bar is b{last}: go on in it, or in b{last + 1}, which is then added")
    return score, score.bar_index(number)


def append_in(score: Score, lane: Lane, items: list[Item], index: int, start: Address | None = None) -> Score:
    """Add notes in one bar, never past it: after the last note of the voice, or from a position that holds rests."""
    part, staff, voice = _lane(score, lane)
    key = (part.id, staff, voice)
    score.ticks(sum(i.duration for i in items))
    bar, free = score.bars[index], score.meter_at(index).free
    at = written_end(score, key, index)
    if start is not None and start.beat is not None:
        at = bar.start + score.ticks((start.beat - 1) * score.meter_at(index).beat + start.frac * 4)
        if not bar.start <= at <= bar.end:
            raise MusicError(f"b{bar.number} is {_whole(score, bar.length)} long; the next note goes at "
                             f"b{bar.number}.{format_beat(score, index, written_end(score, key, index) - bar.start)}")
    end = at + score.ticks(sum(i.duration for i in items))
    if not free and end > bar.end:
        raise MusicError(_no_room(score, index, end - at, bar.end - at))
    tied = _tied(score, index)
    if free:
        length = max(end, _notes_end(score, key, index), _others_end(score, key, index)) - bar.start
        score = _set_bar_length(without_rests_from(score, key, index, at), index, length or bar.length, key)
    return _drop_broken_ties(_put(score, score.part(part.id), staff, voice, items, at), tied)


# ---- moving the later notes of a bar -----------------------------------------------------------

def _alone(score: Score, key: Key, index: int) -> tuple[bool, bool, bool]:
    """Whether no other voice has notes in a bar: on the staff, in the part, in the score. What stands over the staff moves
    with the notes then, because it can only be about them."""
    bar = score.bars[index]
    others = {(p.id, e.staff) for p in score.parts for e in p.events if e.heads and bar.start <= e.onset < bar.end
              and (p.id, e.staff, e.voice) != key}
    return key[:2] not in others, not any(pid == key[0] for pid, _ in others), not others


def _tied(score: Score, index: int) -> set[tuple[str, int, int]]:
    """The ties that reach their note, in a bar and the one before it: (part id, event id, head id)."""
    first, end = score.bars[max(0, index - 1)].start, score.bars[index].end
    out = set()
    for p in score.parts:
        ties = [(e, h) for e in p.events if first <= e.onset < end for h in e.heads if h.tie]
        at = main_at(p) if ties else {}
        out |= {(p.id, e.id, h.id) for e, h in ties if tie_target(at, e, h)}
    return out


def _drop_broken_ties(score: Score, tied: set[tuple[str, int, int]]) -> Score:
    """Without the ties, in any voice, that something now separates from their note; and say which."""
    for pid in sorted({pid for pid, _, _ in tied}):
        part = score.part(pid)
        at = main_at(part)
        broken = {(e.id, h.id) for e in part.events for h in e.heads if h.tie and (pid, e.id, h.id) in tied and not tie_target(at, e, h)}
        if not broken:
            continue
        for e in part.events:
            for h in e.heads:
                if (e.id, h.id) in broken:
                    k = score.bar_of(e.onset)
                    say(("tie", h.id), f"{_name(score, (pid, e.staff, e.voice))}: the tie on {h.pitch.name} at b{score.bars[k].number}."
                                       f"{format_beat(score, k, e.onset - score.bars[k].start)} is gone, because its next note no longer follows")
        score = set_events(score, part, [e if not any((e.id, h.id) in broken for h in e.heads) else replace(e, heads=tuple(
            replace(h, tie=False, tie_staff=0, tie_voice=0) if (e.id, h.id) in broken else h for h in e.heads)) for e in part.events])
    return score


def _moved(score: Score, key: Key, index: int, at: int, delta: int, stretch: bool) -> Score:
    """What the voice has in the bar from `at` on, moved by `delta` ticks. `stretch`: a line that ends there follows the note
    that ends there; without it, the line ends where it did."""
    pid, staff, voice = key
    bar, part = score.bars[index], score.part(pid)
    on_staff, in_part, in_score = _alone(score, key, index)

    def to(x: int) -> int:                  # what stood over time that is gone goes to where it was
        if at <= x < bar.end:
            return x + delta if x + delta < bar.end else x           # over the last rests, which gave way
        return max(at + delta, bar.start) if at + delta < x < at else x

    def end(x: int) -> int:                 # of a line that covers [start, end)
        return x if x == at and not stretch else x + delta if at <= x < bar.end and x + delta == bar.end else to(x)
    events = [replace(e, onset=e.onset + delta) if (e.staff, e.voice) == (staff, voice) and at <= e.onset < bar.end else e
              for e in part.events]
    spans = []
    for x in part.spans:
        if x.kind in NOTE_SPANS:
            if x.kind == "beam" and not stretch and (x.staff, x.voice) == (staff, voice) and x.start < at <= x.end and at < bar.end:
                continue                    # notes come between: the beam is made again as usual
            x = replace(x, start=to(x.start) if (x.staff, x.voice) == (staff, voice) else x.start,
                        end=to(x.end) if x.end_lane == (staff, voice) else x.end)
        elif on_staff and x.staff == staff:
            x = replace(x, start=to(x.start), end=end(x.end))
            if x.end <= x.start:
                continue
        spans.append(x)
    left = [d for d in part.directions if d.staff == staff and at <= home(d) < bar.end]
    if left and not on_staff:
        say(("stay", key, index), f"the signs over staff {staff} of {pid} stay where they are in b{bar.number}: another voice has notes there")
    part = replace(
        part, spans=tuple(spans),
        directions=tuple(replace(d, at=d.at + to(home(d)) - home(d)) if on_staff and d.staff == staff else d for d in part.directions),
        tuplets=tuple(replace(t, start=to(t.start), end=t.end + to(t.start) - t.start) if (t.staff, t.voice) == (staff, voice) else t
                      for t in part.tuplets),
        clefs=tuple((x, st, c) for (x, st), c in sorted(
            {(to(x) if on_staff and st == staff else x, st): c for x, st, c in part.clefs}.items())))
    if in_part:
        part = replace(part, **{name: tuple(sorted({to(x): v for x, v in getattr(part, name)}.items(), key=lambda r: r[0]))
                                for name in ("changes", "transpositions", "sounds")})
    score = set_events(score, part, events)
    if in_score:
        score = replace(score, tempos=tuple(replace(t, at=to(t.at)) for t in score.tempos))
    return score


def shift(before: Score, score: Score, key: Key, index: int, at: int, delta: int, stretch: bool) -> Score:
    """Move the later notes of a voice in its bar. With a meter they must stay in the bar; without one the bar changes.
    `before` is the score as the command found it."""
    bar, free = score.bars[index], score.meter_at(index).free
    if not free:
        music = max([e.end for e in _in_bar(score, key, index) if e.onset >= at and e.heads] + [at])
        if music + delta > bar.end:
            raise MusicError(_no_room(score, index, delta, bar.end - music))
        score = without_rests_from(score, key, index, bar.end - max(delta, 0), True)
        return _moved(score, key, index, at, delta, stretch)
    others = _others_end(score, key, index)
    if written_end(before, key, index) == _notes_end(before, key, index):
        score = without_rests_from(score, key, index, bar.start)         # they only fill the bar
    ends = [e.end + delta for e in _in_bar(score, key, index) if e.onset >= at]
    length = max([*ends, at + delta, others]) - bar.start or bar.length
    if length > bar.length:
        score = _set_bar_length(score, index, length, key)
    score = _moved(score, key, index, at, delta, stretch)
    return _set_bar_length(score, index, length, key) if length < bar.length else score


def finish(score: Score, key: Key, index: int, tied: set[tuple[str, int, int]]) -> Score:
    score = _drop_broken_ties(fill_rests(score, *key, index, index), tied)
    tell_end(score, key, index)
    return score


def _not_in_tuplet(score: Score, key: Key, start: int, end: int, what: str) -> None:
    for t in score.part(key[0]).tuplets:
        if (t.staff, t.voice) == key[1:] and t.start < end and start < t.end:
            raise MusicError(f"{what} is inside a tuplet; write the tuplet again")


def set_length_and_shift(score: Score, pid: str, e: Event, length: int) -> Score:
    """A note with a new length; the later notes of its voice in the bar follow it."""
    key, index = (pid, e.staff, e.voice), score.bar_of(e.onset)
    _check_event(e)
    _not_in_tuplet(score, key, e.onset, e.end, "the note")
    tied, part = _tied(score, index), score.part(pid)
    changed = set_events(score, part, [replace(x, duration=length) if x.id == e.id else x for x in part.events])
    return finish(shift(score, changed, key, index, e.end, length - e.duration, True), key, index, tied)


def delete_and_shift(score: Score, pid: str, e: Event) -> Score:
    """Take a note, chord or rest out of its bar; the later notes of its voice move into its place."""
    from .edit import _untie_into
    key, index = (pid, e.staff, e.voice), score.bar_of(e.onset)
    _check_event(e)
    _not_in_tuplet(score, key, e.onset, e.end, "the note" if e.heads else "the rest")
    tied, part, before = _tied(score, index), score.part(pid), score
    lane = e.staff, e.voice
    part = replace(part, spans=tuple(s for s in part.spans if not (s.kind in NOTE_SPANS and (
        (s.staff, s.voice) == lane and s.start == e.onset or s.end_lane == lane and s.end == e.onset))))
    score = set_events(score, part, [x for x in part.events if x.id != e.id and not (
        x.grace and (x.staff, x.voice) == lane and x.onset == e.onset)])
    for h in e.heads:
        score = _untie_into(score, pid, e, h.pitch)
    return finish(shift(before, score, key, index, e.end, -e.duration, True), key, index, tied)


def _check_event(e: Event) -> None:
    if e.grace:
        raise MusicError("a grace note takes no time in the bar, so nothing moves; leave out --shift")
    if e.whole_bar:
        raise MusicError("a whole-bar rest is as long as its bar; `append VOICE in bN: ...` writes notes there")


def insert_notes(score: Score, pid: str, e: Event, items: list[Item], after: bool) -> Score:
    """Put notes before or after an event; the later notes of its voice in the bar move."""
    key, index = (pid, e.staff, e.voice), score.bar_of(e.onset)
    _check_event(e)
    at = e.end if after else e.onset
    if any((t.staff, t.voice) == key[1:] and t.start < at < t.end for t in score.part(pid).tuplets):
        raise MusicError("notes cannot go inside a tuplet; write the tuplet again")
    delta = score.ticks(sum(i.duration for i in items))
    if delta <= 0:
        raise MusicError("grace notes alone take no time; add them with `grace`")
    tied = _tied(score, index)
    score = shift(score, score, key, index, at, delta, False)
    score = _put(score, score.part(pid), e.staff, e.voice, items, at)
    return finish(score, key, index, tied)
