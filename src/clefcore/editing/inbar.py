"""Changes inside one bar: going on after the notes of a voice. A bar with a meter keeps its
length; a bar without one becomes as long as its notes."""
from __future__ import annotations

from dataclasses import replace

from ..score.change import set_events
from ..score.model import Score, main_at, tie_target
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


def without_rests_from(score: Score, key: Key, index: int, at: int) -> Score:
    """The voice without the rests of the bar that reach past a position, after its last note."""
    lane = _in_bar(score, key, index)
    last = max((e.onset for e in lane if e.heads), default=-1)
    gone = {e.id for e in lane if e.is_rest and e.onset > last and e.end > at}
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
