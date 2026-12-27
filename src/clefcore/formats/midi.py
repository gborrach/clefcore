"""Native Standard MIDI File writer and reader.

The writer plays the score as heard: sounding pitch, grace notes and ornaments (ornaments.py), one track per part, tempo, meter and key
in the first track, lyrics as lyric events. Repeats, voltas and jumps are played out
(score/unfold.py), unless the music is asked for once, as written.

The reader takes MIDI that a notation program exported, already on a rhythmic grid: times are
read exactly as fractions of a quarter note, and only rough note ends are repaired. A
performance (onsets off the notated grids) is quantised first, by quantize.py.
"""
from __future__ import annotations

import struct
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from math import gcd, lcm
from operator import itemgetter
from pathlib import Path

from ..files import replacing
from .ornaments import Ornaments, has_ornaments
from ..score.harmonics import has_harmonics, sounds
from ..score.instruments import TABLE as INSTRUMENTS
from ..score.model import Bar, Direction, Event, Head, Key, Lyric, Meter, Part, Score, Span, Tempo, from_quarters, make_part, sorted_events, tidy_part
from ..score.pitch import BASE, MusicError, Pitch, Stroke, whole
from ..score.sound import ACCENT, ATTACK, USUAL_CONTROL, VELOCITY, own_sound, pan_control, sounds_of, volume_control

SLOWEST = 0xFFFFFF                    # microseconds a quarter that three bytes can say: about 3.6 quarters a minute
Q = Fraction
PROGRAM_INSTRUMENT = {0: "piano", 1: "piano", 2: "piano", 3: "piano", 4: "piano", 5: "piano", 6: "harpsichord",
                      8: "celesta", 9: "glockenspiel", 11: "vibraphone", 12: "marimba", 13: "xylophone",
                      16: "organ", 17: "organ", 18: "organ", 19: "organ", 20: "organ", 24: "guitar", 25: "guitar",
                      32: "bass-guitar", 33: "bass-guitar", 34: "bass-guitar", 40: "violin", 41: "viola",
                      42: "cello", 43: "double-bass", 46: "harp", 47: "timpani", 52: "voice", 53: "voice",
                      56: "trumpet-c", 57: "trombone", 58: "tuba", 60: "horn", 64: "soprano-sax", 65: "alto-sax",
                      66: "tenor-sax", 67: "baritone-sax", 68: "oboe", 69: "english-horn", 70: "bassoon",
                      71: "clarinet-bb", 72: "piccolo", 73: "flute", 74: "recorder"}
# articulations as played: added velocity, and the part of the written length that sounds
ARTICULATION_VELOCITY = {"accent": 16, "marcato": 24, "soft-accent": 8, "stress": 8}
ARTICULATION_LENGTH = {"staccato": Q(1, 2), "staccatissimo": Q(1, 4), "spiccato": Q(1, 2)}
MAX_TPQ = 32767
# a pitch bend of 50 cents up: the range set to 2 semitones (RPN 0, then none), and a quarter of it
BEND_RANGE = ((101, 0), (100, 0), (6, 2), (38, 0), (101, 127), (100, 127))
QUARTER_UP = (10240 & 0x7F, 10240 >> 7)


# ---- writing ---------------------------------------------------------------------------------

ONE_BYTE = [bytes([n]) for n in range(128)]


def _var(n: int) -> bytes:
    if 0 <= n < 128:                     # most of the times between two events
        return ONE_BYTE[n]
    if not 0 <= n < 1 << 28:             # a variable-length quantity holds 28 bits
        raise ValueError(f"MIDI time out of range: {n}")
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def _track(events: list[tuple[int, int, bytes]]) -> bytes:
    """events: (tick, order, bytes without delta time)."""
    chunks, last = [], 0
    for tick, _, body in sorted(events, key=itemgetter(0, 1)):
        chunks += (_var(tick - last), body)
        last = tick
    chunks.append(_var(0) + b"\xff\x2f\x00")
    data = b"".join(chunks)       # joining once: adding to bytes copies them every time
    return b"MTrk" + struct.pack(">I", len(data)) + data


def _meta(kind: int, payload: bytes) -> bytes:
    return bytes([0xFF, kind]) + _var(len(payload)) + payload


def _ticks_per_quarter(score: Score) -> int:
    """MIDI ticks per quarter: 480, or a multiple that holds every note's start and length
    exactly (other times, such as a pedal mark, are rounded to it)."""
    g = score.tpq
    for p in score.parts:
        for e in p.events:
            g = gcd(g, e.onset, e.duration)
            if g == 1:
                break
    tpq = lcm(480, score.tpq // g)          # the denominators of the notes' times in quarters
    return tpq if tpq <= MAX_TPQ else 480


def _to_ticks(tpq: int, score_tpq: int):
    """A function from score ticks (`t`, or `t / d`) to MIDI ticks, rounded to the nearest and to even
    at a half. It computes with integers, which is much faster than with Fractions."""
    common = gcd(tpq, score_tpq)
    num, den = tpq // common, score_tpq // common

    def tick(t, d: int = 1) -> int:
        if type(t) is not int:                      # a beat that falls between two ticks
            t, d = t.numerator, d * t.denominator
        d *= den
        if d == 1:
            return t * num
        whole, rest = divmod(t * num, d)
        return whole + (2 * rest > d or (2 * rest == d and whole & 1))
    return tick


TEMPO_LINES = ("rit", "rall", "accel")
OPEN_TEMPO = {"rit": Q(3, 4), "rall": Q(3, 4), "accel": Q(4, 3)}         # what a line with no tempo mark after it makes of the tempo
OPEN_HAIRPIN = {"cresc": 16, "dim": -16}                                 # and a hairpin with no dynamic after it of the velocity: one dynamic
FERMATA_LENGTH = {"fermata-short": Q(3, 2), "fermata": Q(2), "fermata-long": Q(3)}


def tempo_points(score: Score, fermatas: bool = True) -> list[tuple[Q, Q]]:
    """(position, quarters per minute) as played: the tempo marks, the rit., rall. and accel.
    lines, and the fermatas, unless they are left out. A line changes the tempo from the one where it starts to the
    first tempo mark after its start, by even steps on every beat, and reaches it on that mark's
    beat. With no tempo mark after it, it reaches three quarters of the last mark (four thirds for accel.) at its end, and stays there."""
    marks = sorted((t.at, t.bpm * t.unit) for t in (score.tempos or (Tempo(0, Q(120)),)))
    lines = sorted({(s.start, s.end, OPEN_TEMPO[s.kind]) for p in score.parts for s in p.spans if s.kind in TEMPO_LINES})
    points, given = dict(marks), dict(marks)
    led, alone = _targets(score, lines, marks, lambda t, start, end: t > start)
    after = _back_to_the_marks(points, score, alone, Q(120))
    for start, end, (arrive, goal, factor) in sorted(led + alone, key=lambda x: x[:2]):
        after(start)
        begin = _at(points, start, Q(120))
        if factor is not None:                      # no mark after it
            arrive, goal = end, _at(given, start, Q(120)) * factor        # of the mark: one rit. after another does not add up
            if end < score.end and end not in given:
                points[end] = goal
        for pos in _beats(score, start, arrive):
            points[pos] = begin + (goal - begin) * (pos - start) / (arrive - start)
    after(score.end)
    return _hold(score, sorted(points.items())) if fermatas else sorted(points.items())


def _at(points: dict, at, default):
    """The value in force at a position."""
    return max(((t, v) for t, v in points.items() if t <= at), default=(0, default))[1]


def _targets(score: Score, lines: list[tuple], marks: list[tuple], follows) -> tuple[list[tuple], list[tuple]]:
    """The lines (start, end, change) that lead to a mark, as (start, end, (position, value, None)), and those with no mark after them, as (start, end,
    (None, None, change)). The mark after a place where a repeat goes back stands before the line in the score, and is not its end. Open lines of
    one kind that overlap, as the same rit. written in two parts, are one."""
    led: list[tuple] = []
    alone: list[tuple] = []
    for start, end, change in lines:
        back = next((at for at, _ in score.returns if at > start), None)
        found = next(((t, v) for t, v in marks if follows(t, start, end) and (back is None or t < back)), None)
        if found:
            led.append((start, end, (*found, None)))
            continue
        k = next((k for k, x in enumerate(alone) if x[2][2] == change and start < x[1]), None)
        if k is None:
            alone.append((start, end, (None, None, change)))
        else:
            alone[k] = (alone[k][0], max(alone[k][1], end), alone[k][2])
    return led, alone


def _back_to_the_marks(points: dict, score: Score, lines: list[tuple], default):
    """A function that takes the places up to a position where a repeat or a jump goes back. After an open line the music goes on there
    as it did the first time, so that a repeated rit. does not start from the end of the one before."""
    marks, begins = dict(points), min((x[0] for x in lines), default=None)
    waiting = [x for x in score.returns if begins is not None and x[0] > begins]

    def up_to(position) -> None:
        while waiting and waiting[0][0] <= position:
            at, first = waiting.pop(0)
            if at not in marks:
                changed = any(first < t < at for t in marks)             # a mark in between holds on, as it does without open lines
                points[at] = _at(marks, at, default) if changed else _at(points, first, default)
    return up_to


def _hold(score: Score, points: list[tuple[Q, Q]]) -> list[tuple[Q, Q]]:
    """The tempo slowed down under the fermatas of any part, from each to the next note or rest of any
    part. Where several meet, the longest counts."""
    held: dict[int, Q] = {}
    for part in score.parts:
        for e in part.events:
            if e.marks and not e.grace:
                for m in e.marks:
                    if m in FERMATA_LENGTH:
                        held[e.onset] = max(held.get(e.onset, Q(1)), FERMATA_LENGTH[m])
    if not held:
        return points
    onsets = sorted({e.onset for part in score.parts for e in part.events if not e.grace})
    out, starts = dict(points), [at for at, _ in points]
    for at, times in held.items():
        k = bisect_right(onsets, at)
        stop = onsets[k] if k < len(onsets) else score.end
        first, last = bisect_right(starts, at), bisect_left(starts, stop)
        before = points[first - 1][1] if first else Q(120)      # before the first mark, as MIDI players do
        out[at] = before / times
        for pos, value in points[first:last]:
            out[pos] = value / times
        if stop < score.end and stop not in held and (last == len(starts) or starts[last] != stop):
            out[stop] = points[last - 1][1] if last else before
    return sorted(out.items())


def _loud(d: Direction) -> bool:
    return d.kind == "dynamic" or d.kind == "other-dynamics" and d.velocity > 0      # words alone say no loudness


def dynamic_points(score: Score, part: Part, staff: int) -> tuple[list[tuple[Q, int]], dict[Q, int]]:
    """How loud the notes of one staff are played: (position, velocity) of the dynamic as it goes
    on, and the velocity of accented positions (sf, sfz, fz…; the first, loud part of fp, sfp,
    sfpp), which hold for the notes there only.

    A staff follows its own dynamics and hairpins; a staff with none follows those of the part's
    other staves. A hairpin changes the velocity from the dynamic where it starts to the first
    dynamic at or after its end (accents left aside), spread evenly over the notes in between by
    their position, and reaches it there. A dynamic inside the hairpin takes over from where it
    stands. A hairpin with no dynamic after it goes one dynamic louder or softer up to its end, and the notes stay there; with no
    dynamic before it either, it changes nothing."""
    own = [d for d in part.directions if _loud(d) and d.staff == staff]
    own_hairpins = [x for x in part.spans if x.kind in ("cresc", "dim") and x.staff == staff]
    dynamics = own if own or own_hairpins else [d for d in part.directions if _loud(d)]
    hairpins = own_hairpins if own or own_hairpins else [x for x in part.spans if x.kind in ("cresc", "dim")]
    levels: list[tuple[Q, Q]] = []                  # the dynamic from a position on
    accents: dict[Q, int] = {}
    arrivals: list[tuple[Q, Q]] = []                # what a hairpin may end on: (position, velocity there)
    for d in sorted(dynamics, key=lambda d: d.at):
        if d.value in ACCENT:
            accents[d.at] = d.velocity or ACCENT[d.value]
        elif d.value in ATTACK:
            accents[d.at] = d.velocity or ATTACK[d.value][0]
            levels.append((d.at, Q(ATTACK[d.value][1])))
            arrivals.append((d.at, Q(accents[d.at])))
        else:
            levels.append((d.at, Q(d.velocity or VELOCITY.get(d.value, 80))))
            arrivals.append(levels[-1])
    onsets = sorted({e.onset for e in part.events if e.heads and not e.grace and e.staff == staff})
    points = dict(levels)
    lines = sorted({(x.start, x.end, OPEN_HAIRPIN[x.kind]) for x in hairpins})
    led, alone = _targets(score, lines, arrivals, lambda t, start, end: t >= end and t > start)
    alone = [x for x in alone if any(t <= x[0] for t, _ in levels)]
    after = _back_to_the_marks(points, score, alone, Q(80))
    for start, end, (arrive, goal, change) in sorted(led + alone, key=lambda x: x[:2]):
        after(start)
        begin = _at(points, start, Q(80))
        places = onsets[bisect_right(onsets, start):bisect_left(onsets, end if arrive is None else arrive)]
        if change is not None:                      # no dynamic after it
            arrive, goal = end, min(Q(127), max(Q(1), begin + change))
            places.append(end)
        for pos in places:
            if not any(start < t <= pos for t, _ in levels):      # a dynamic inside the hairpin takes over
                points[pos] = begin + (goal - begin) * Q(pos - start) / (arrive - start)
    after(score.end)
    return [(t, int(round(v))) for t, v in sorted(points.items())], accents


def _velocity(loudness, level_at, e: Event, h: Head) -> int:
    """How loud a note is played: its own velocity, if it has one; else the accent where it starts
    (sf, sfz…) or the dynamic in force, raised by an accent or marcato on the note."""
    if h.velocity:
        return h.velocity
    levels, accents = loudness[e.staff]
    k = bisect_right(level_at[e.staff], e.onset)          # the last dynamic at or before the note
    velocity = accents.get(e.onset, levels[k - 1][1] if k else 80)
    if not e.marks:
        return min(127, velocity)
    return min(127, velocity + max((ARTICULATION_VELOCITY.get(m, 0) for m in e.marks), default=0))


def _length(e: Event) -> Q | None:
    """The part of its written length a staccato or staccatissimo note sounds for."""
    if not e.marks:
        return None
    return min((ARTICULATION_LENGTH[m] for m in e.marks if m in ARTICULATION_LENGTH), default=None)


def _release(e: Event) -> tuple[int, int]:
    """Where a note (or the last note of a tie chain) stops sounding, as a numerator in ticks and a
    denominator: a staccato or staccatissimo on it shortens its written length."""
    part = _length(e)
    if part is None:
        return e.end, 1
    return e.onset * part.denominator + e.duration * part.numerator, part.denominator


def _beats(score: Score, start: int, stop: int) -> list:
    """The beats (as counted: dotted in compound meters) after `start` and before `stop`, in
    ticks (a Fraction where a beat falls between ticks)."""
    out = []
    for index in range(score.bar_of(start), score.bar_of(stop) + 1):
        bar = score.bars[index]
        meter = score.meter_at(index)
        full = score.full_bar(index)
        shift = full - bar.length if index == 0 and bar.length < full else 0   # a pickup
        pulse = meter.pulse * score.tpq
        k = 0
        while (pos := bar.start - shift + k * pulse) < bar.end:
            if start < pos < stop:
                out.append(pos)
            k += 1
    return out


def sounding(score: Score, part: Part, ornaments: bool = True, tempo: list[tuple[Q, Q]] | None = None):
    """The notes of a part as they sound: (start in ticks, end as a numerator in ticks and a
    denominator, MIDI pitch, velocity, note heads, ornament). Tied notes sound as one, with all their
    heads; when two voices tie into one note, each starts a sound that lasts to its end. The notes heard for grace notes and ornament signs (ornaments.py) carry the written head
    and the name of the ornament; without `ornaments`, grace notes are silent and signs change nothing.
    Cue notes and pitches outside MIDI's range are not played. `tempo` is tempo_points(score), when
    the caller has it."""
    loudness = {st: dynamic_points(score, part, st) for st in range(1, part.staves + 1)}
    level_at = {st: [at for at, _ in levels] for st, (levels, _) in loudness.items()}
    played = sorted((e for e in part.events if e.heads and not e.grace and "cue" not in e.marks), key=lambda e: e.onset)
    # (staff, voice, MIDI pitch) -> [(first event, last event, heads)]: two voices may tie into one note
    tied_from: dict[tuple[int, int, int], list[tuple]] = {}
    extra = Ornaments(score, part, tempo_points(score) if tempo is None else tempo, tempo_points(score, fermatas=False)) \
        if ornaments and has_ornaments(part) else None

    def sound(first: Event, last: Event, pitch: int, heads):
        velocity = _velocity(loudness, level_at, first, heads[0])
        start = first.onset + extra.delay.get(first.id, 0)
        end = last.end - extra.cut.get(last.id, 0)
        part_held = _length(last)
        name, notes = extra.play(first, heads[0], start, end, 1 if part_held is None else part_held, last)
        if notes is None:
            begin = start if first is last else last.onset
            notes = [(start, end if part_held is None else begin + (end - begin) * part_held, 0)]
        grace = extra.joined.get((first.id, heads[0].pitch.midi))
        if grace:                                       # a grace note tied to the note starts it
            heads, notes = (grace[0], *heads), [(grace[1], *notes[0][1:]), *notes[1:]]
        for begin, stop, semis in notes:
            if 0 <= pitch + semis <= 127:
                yield _whole(begin), (stop.numerator, stop.denominator), whole(pitch + semis), velocity, heads, name

    if extra is not None:
        for e, h, start, end in extra.graces:
            pitch = h.pitch.midi + (0 if h.pitch.drum else part.transposition_at(e.onset)[1])
            if 0 <= pitch <= 127:
                yield (_whole(start), (end.numerator, end.denominator), pitch, _velocity(loudness, level_at, e, h), (h,),
                       e.grace if e.grace != "after" else "grace-after")
    base = part.transposition_at(0)[1]
    harmonics = has_harmonics(part)
    for e in played:
        semis = part.transposition_at(e.onset)[1] if part.changes or part.transpositions else base
        pitches = [h.pitch.midi + (0 if not semis or h.pitch.drum else semis) for h in e.heads]
        if harmonics:
            pitches = sounds(part.instrument_at(e.onset), e.marks, [(p, h.notehead == "diamond") for p, h in zip(pitches, e.heads)])
        for h, pitch in zip(e.heads, pitches):
            if pitch is None or not 0 <= pitch <= 127:
                continue
            chains = tied_from.pop((e.staff, e.voice, pitch), None)
            started = [(first, e, (*heads, h)) for first, _, heads in chains] if chains else [(e, e, (h,))]
            if h.tie:
                tied_from.setdefault((*h.tie_lane(e), pitch), []).extend(started)
                continue
            for first, _, heads in started:
                if extra is None:
                    yield first.onset, _release(e), pitch, _velocity(loudness, level_at, first, heads[0]), heads, ""
                else:
                    yield from sound(first, e, pitch, heads)
    for (_, _, pitch), (first, last, heads) in ((key, chain) for key, chains in tied_from.items() for chain in chains):       # a tie still open at the end sounds its last note
        if extra is None:
            yield first.onset, _release(last), pitch, _velocity(loudness, level_at, first, heads[0]), heads, ""
        else:
            yield from sound(first, last, pitch, heads)


def _whole(x):
    """An int where a time falls on a tick."""
    return x if type(x) is int else x.numerator if x.denominator == 1 else x


DRUM_CHANNEL = 9                    # channel 10 for those who count from 1


def _is_percussion(instrument: str) -> bool:
    return instrument in INSTRUMENTS and INSTRUMENTS[instrument].percussion


def _percussion(part: Part) -> bool:
    return _is_percussion(part.instrument)


def _written_meters(score: Score):
    """The meters for the time signatures of the file: where there is none, one for each length of a bar."""
    before = None
    for i, bar in enumerate(score.bars):
        meter = score.meter_at(i)
        if meter.free:
            beats = Q(bar.length, score.tpq)
            meter = next((Meter(int(beats * d / 4), d) for d in (4, 8, 16, 32) if (beats * d / 4).denominator == 1), Meter(4, 4))
        if before is None or meter != before or any(k == i for k, _ in score.meters):
            yield i, meter
        before = meter


def to_midi(score: Score, unfold: bool = True, ornaments: bool = True, fermatas: bool = True) -> bytes:
    """The score as a Standard MIDI File. Repeats, voltas and jumps are played as a performer
    plays them (score/unfold.py); with unfold=False, the music once, as written. Without `ornaments`,
    grace notes and ornament signs are not played; without `fermatas`, they do not slow the tempo."""
    if unfold:
        from ..score.unfold import unfold as unfolded
        score, _ = unfolded(score)
    tpq = _ticks_per_quarter(score)
    tick = _to_ticks(tpq, score.tpq)
    conductor: list[tuple[int, int, bytes]] = []
    title = dict(score.meta).get("title", "")
    if title:
        conductor.append((0, 0, _meta(0x03, title.encode("utf-8"))))
    if rights := dict(score.meta).get("copyright"):
        conductor.append((0, 0, _meta(0x02, rights.encode("utf-8"))))
    for i, m in _written_meters(score):
        den = m.denominator.bit_length() - 1
        # MIDI counts at most 255 beats in a bar: a longer one is written as shorter equal bars
        beats = next(n for n in range(min(m.numerator, 255), 0, -1) if m.numerator % n == 0)
        conductor.append((tick(score.bars[i].start), 1, _meta(0x58, bytes([beats, den, 24, 8]))))
    for i, k in score.keys:
        conductor.append((tick(score.bars[i].start), 2, _meta(0x59, struct.pack(">bB", k.fifths, k.mode == "minor"))))
    tempo = tempo_points(score, fermatas)
    for at, per_quarter in tempo:
        conductor.append((tick(at), 3, _meta(0x51, min(SLOWEST, max(1, round(60_000_000 / per_quarter))).to_bytes(3, "big"))))
    tracks = [_track(conductor)]
    channels = [c for c in range(16) if c != 9]
    # A quarter tone is the semitone below it on a second channel of its part, which a pitch bend
    # raises by 50 cents throughout: other notes of the part, held or released, stay in tune.
    bent_parts = [p.id for p in score.parts if any(type(h.pitch.alter) is float for e in p.events for h in e.heads)]
    spare = channels[len(score.parts):] or channels[-1:] if bent_parts else []
    if bent_parts:
        channels = [c for c in channels if c not in spare]
    bent = {pid: spare[k % len(spare)] for k, pid in enumerate(bent_parts)}
    crowded = len(bent_parts) > len(spare)          # parts that share such a channel name their sound at each note
    for k, part in enumerate(score.parts):
        # strokes always go to the drum channel, and notes with a pitch never do, also where a part has both
        ch = channels[k % len(channels)] if not _percussion(part) or any(not h.pitch.drum for e in part.events for h in e.heads) else DRUM_CHANNEL
        ev: list[tuple[int, int, bytes]] = [(0, 0, _meta(0x03, part.name.encode("utf-8")))]
        programs, sent = sounds_of(part), {}
        for at, program, own in programs:          # a change of instrument or sound within the part switches it there
            to = DRUM_CHANNEL if _is_percussion(part.instrument_at(at)) else ch
            given = sent.get(to, {7: None, 10: None})
            ev.append((tick(at), 1, bytes([0xC0 | to, program - 1])))
            now = {7: None if own.volume is None else volume_control(own.volume),
                   10: None if own.pan is None else pan_control(own.pan)}
            ev += [(tick(at), 1, bytes([0xB0 | to, control, USUAL_CONTROL[control] if value is None else value]))
                   for control, value in now.items() if value != given[control]]
            sent[to] = now
        for e in part.events:
            if e.lyrics and not e.grace and "cue" not in e.marks:
                ev.append((tick(e.onset), 2, _meta(0x05, e.lyrics[0].text.encode("utf-8"))))
        both = [ch]
        if part.id in bent:
            up = bent[part.id]
            both.append(up)
            ev += [(at, order, bytes([x[0] & 0xF0 | up, *x[1:]])) for at, order, x in ev if x[0] in (0xC0 | ch, 0xB0 | ch)]
            ev += [(0, 2, bytes([0xB0 | up, control, value])) for control, value in BEND_RANGE]
            ev.append((0, 2, bytes([0xE0 | up, *QUARTER_UP])))
        for start, end, pitch, velocity, heads, _ in sounding(score, part, ornaments, tempo):
            channel = DRUM_CHANNEL if type(heads[0].pitch) is Stroke else ch
            if type(pitch) is float:
                pitch, channel = int(pitch), up
                if crowded:
                    program = next(x for at, x, _ in reversed(programs) if at <= start)
                    ev.append((tick(start), 4, bytes([0xC0 | up, program - 1])))
            ev.append((tick(start), 4, bytes([0x90 | channel, pitch, velocity])))
            ev.append((tick(*end), 3, bytes([0x80 | channel, pitch, 0])))
        for x in part.spans:                 # the sustain pedal: down at its start, up at its end
            if x.kind == "pedal":
                for channel in both:
                    ev.append((tick(x.start), 4, bytes([0xB0 | channel, 64, 127])))
                    ev.append((tick(x.end), 2, bytes([0xB0 | channel, 64, 0])))
        tracks.append(_track(ev))
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), tpq)
    return header + b"".join(tracks)


def write_midi(score: Score, path: str | Path, unfold: bool = True, ornaments: bool = True,
               fermatas: bool = True) -> None:
    data = to_midi(score, unfold, ornaments, fermatas)
    path = Path(path)
    with replacing(path) as new, open(new, "wb") as f:
        f.write(data)


# ---- reading ---------------------------------------------------------------------------------

@dataclass
class _Track:
    name: str = ""
    program: int | None = None
    notes: list[tuple[int, int, int, int, int]] = None      # (start tick, end tick, pitch, channel, velocity)
    lyrics: list[tuple[int, str]] = None
    percussion: int = 0
    pedal: list[tuple[int, bool]] = None               # (tick, down) of the sustain pedal (CC 64)
    volume: int | None = None                          # the first of CC 7 and of CC 10, before the notes
    pan: int | None = None


def _read_var(data: bytes, i: int) -> tuple[int, int]:
    n = 0
    while True:
        b = data[i]
        i += 1
        n = (n << 7) | (b & 0x7F)
        if not b & 0x80:
            return n, i


def _strokes(notes: list, tpq: int) -> list:
    """Percussion notes, whose length says nothing: each lasts until the next one, and at most until the next beat. A note
    played just before a beat belongs to it, and lasts until the one after."""
    def most(s: int) -> int:
        left = tpq - s % tpq
        return s + (left if 8 * left >= tpq else left + tpq)
    onsets = sorted({n[0] for n in notes})
    until = dict(zip(onsets, onsets[1:]))
    return [(s, min(until.get(s, most(s)), most(s)), *rest) for s, _, *rest in notes]


def _quarter_tone(bends: list[tuple[int, float]], start: int, end: int) -> int | float:
    """The semitones, an odd number of quarter tones, that a pitch bend adds to a note, or 0. The bend
    is within 5 cents of them for three quarters of the note: a slide or a vibrato adds nothing."""
    held: dict[int, int] = defaultdict(int)
    until = end
    for at, semitones in reversed(bends):
        if at < until:
            halves = round(2 * semitones)
            if halves % 2 and abs(2 * semitones - halves) <= 0.1:
                held[halves] += until - max(at, start)
            until = max(at, start)
        if at <= start:
            break
    return next((halves / 2 for halves, ticks in held.items() if 4 * ticks >= 3 * (end - start)), 0)


def parse_smf(data: bytes) -> tuple[int, list[_Track], list[tuple[int, str, tuple]]]:
    """(ticks per quarter, tracks, meta events (tick, kind, values)) of a Standard MIDI File."""
    try:
        return _parse_smf(data)
    except (struct.error, IndexError):
        raise MusicError("damaged MIDI file: it ends before its last event, or an event is incomplete") from None


def _parse_smf(data: bytes) -> tuple[int, list[_Track], list[tuple[int, str, tuple]]]:
    if data[:4] != b"MThd":
        raise MusicError("not a Standard MIDI File")
    length, fmt, ntracks, division = struct.unpack(">IHHH", data[4:14])
    if division & 0x8000:
        raise MusicError("SMPTE time division is not supported; export the MIDI with ticks per quarter")
    i = 8 + length
    tracks, metas = [], []
    for _ in range(ntracks):
        if data[i:i + 4] != b"MTrk":
            raise MusicError("damaged MIDI file: a track header is missing")
        size = struct.unpack(">I", data[i + 4:i + 8])[0]
        j, end = i + 8, i + 8 + size
        i = end
        track, strokes = _Track(notes=[], lyrics=[], pedal=[]), []
        tick, status = 0, 0
        # pitch bend by channel: (tick, semitones) at each move, and the semitones of a full bend
        bends: dict[int, list[tuple[int, float]]] = {}
        ranges: dict[int, int] = {}
        selected: dict[tuple[int, int], int] = {}
        on: dict[tuple[int, int], list[tuple]] = defaultdict(list)
        while j < end:
            delta, j = _read_var(data, j)
            tick += delta
            b = data[j]
            if b == 0xFF:
                kind = data[j + 1]
                n, j = _read_var(data, j + 2)
                payload = data[j:j + n]
                j += n
                if kind == 0x03 and not track.name:
                    track.name = payload.decode("utf-8", "replace").strip()
                elif kind in (0x05,):
                    track.lyrics.append((tick, payload.decode("utf-8", "replace").strip()))
                elif kind == 0x51:
                    metas.append((tick, "tempo", (int.from_bytes(payload, "big"),)))
                elif kind == 0x58:
                    metas.append((tick, "meter", (payload[0], 2 ** payload[1])))
                elif kind == 0x59:
                    metas.append((tick, "key", struct.unpack(">bB", payload[:2])))
                elif kind == 0x2F:
                    break
                continue
            if b in (0xF0, 0xF7):
                n, j = _read_var(data, j + 1)
                j += n
                continue
            if b & 0x80:
                status = b
                j += 1
            kind, ch = status & 0xF0, status & 0x0F
            size_ = 1 if kind in (0xC0, 0xD0) else 2
            args = data[j:j + size_]
            j += size_
            if kind == 0x90 and args[1] > 0:
                on[(ch, args[0])].append((tick, args[1]))
            elif kind == 0x80 or (kind == 0x90 and args[1] == 0):
                starts = on.get((ch, args[0]))
                if starts:
                    start, velocity = starts.pop(0)
                    if ch == DRUM_CHANNEL:
                        strokes.append((start, tick, args[0], ch, velocity))
                    elif tick > start:
                        pitch = args[0] + _quarter_tone(bends[ch], start, tick) if ch in bends else args[0]
                        track.notes.append((start, tick, pitch, ch, velocity))
            elif kind == 0xE0:
                bends.setdefault(ch, []).append((tick, (((args[1] << 7) | args[0]) - 8192) / 8192 * ranges.get(ch, 2)))
            elif kind == 0xB0 and args[0] in (100, 101):
                selected[ch, args[0]] = args[1]
            elif kind == 0xB0 and args[0] == 6 and selected.get((ch, 101)) == selected.get((ch, 100)) == 0:
                ranges[ch] = args[1]                    # semitones of a full bend
            elif kind == 0xB0 and args[0] == 7 and track.volume is None and not track.notes and ch != 9:
                track.volume = args[1]
            elif kind == 0xB0 and args[0] == 10 and track.pan is None and not track.notes and ch != 9:
                track.pan = args[1]
            elif kind == 0xB0 and args[0] == 64 and ch != 9:
                down = args[1] >= 64
                if not track.pedal or track.pedal[-1][1] != down:
                    track.pedal.append((tick, down))
            elif kind == 0xC0 and track.program is None:
                track.program = args[0]
        if track.notes or not strokes:
            tracks.append(track)
        if strokes:                                 # percussion is a part of its own
            tracks.append(_Track(track.name, None, _strokes(strokes, division), [], len(strokes), []))
    return division, tracks, metas


def sounding_pitch(score: Score, part: Part, at: int, pitch: Pitch) -> Pitch:
    """The pitch heard for a written one, spelled at the interval of the instrument, or by the key where that spelling would
    need more than a double sharp or flat. A percussion sound stays as it is."""
    steps, semitones = part.transposition_at(at)
    if not steps and not semitones:
        return pitch
    try:
        return pitch.transpose(steps, semitones)
    except MusicError:
        return spell(pitch.midi + semitones, score.key_of(part, score.bar_of(min(at, score.end - 1))))


def spell(midi: int, key: Key) -> Pitch:
    """A spelling for a sounding pitch in a key: the key's own notes first, then sharps in sharp keys
    and flats in flat keys."""
    if midi != int(midi):                    # a quarter tone: next to a natural note
        near = [Pitch(step, midi - base - 12 * octave, octave - 1) for octave in (int(midi) // 12, int(midi) // 12 + 1)
                for step, base in BASE.items() if abs(midi - base - 12 * octave) == 0.5]
        return min(near, key=lambda p: p.alter * (1 if key.fifths < 0 else -1))
    midi, names = int(midi), []
    for step, base in (("C", 0), ("D", 2), ("E", 4), ("F", 5), ("G", 7), ("A", 9), ("B", 11)):
        for alter in (-1, 0, 1):
            if (base + alter) % 12 == midi % 12:
                octave = (midi - alter - base) // 12 - 1
                names.append(Pitch(step, alter, octave))
    in_key = [p for p in names if p.alter == key.alter_of(p.step)]
    if in_key:
        return in_key[0]
    natural = [p for p in names if p.alter == 0]
    if natural:
        return natural[0]
    want = 1 if key.fifths >= 0 else -1
    return next((p for p in names if p.alter == want), names[0])


def _grid_step(quantize: str) -> Q | None:
    """The binary grid in quarters of a --quantize value in whole notes (1/16: sixteenths)."""
    try:
        value = Q(quantize)
    except (ValueError, ZeroDivisionError):
        raise MusicError(f"bad quantize value {quantize!r}: auto, off, or a note value such as 1/16") from None
    if value not in (Q(1, 4), Q(1, 8), Q(1, 16), Q(1, 32), Q(1, 64)):
        raise MusicError("quantize to 1/4, 1/8, 1/16, 1/32 or 1/64 (whole notes), or auto, or off")
    return value * 4


def _performance(tpq: int, tracks: list[_Track], metas, step: Q, report,
                 ends_only: bool = False) -> tuple[int, list[_Track], list]:
    """The tracks quantised (quantize.py), at ticks that hold the result exactly. With `ends_only`,
    notated MIDI keeps its onsets and only rough note ends are quantised."""
    from .quantize import NOTATED_GRIDS, exact, quantise, snap_times
    new = lcm(tpq, *NOTATED_GRIDS) if ends_only else 48
    tick = Q(1, tpq)
    near = (lambda x: exact(x, tick)) if ends_only else (lambda x: x)  # noqa: E731
    scale = lambda t: round(Q(t, tpq) * new)  # noqa: E731
    out = []
    moved = 0
    lost_lyrics = 0
    end = max((Q(b, tpq) for tr in tracks for _, b, *_ in tr.notes), default=Q(0))
    meters = sorted((Q(t, tpq), Q(4 * v[0], v[1])) for t, kind, v in metas
                    if kind == "meter" and v[0] > 0 and v[1] > 0) or [(Q(0), Q(4))]
    barlines, at, length, i = [], Q(0), meters[0][1] if meters[0][0] == 0 else Q(4), 0
    while at <= end + length:
        while i < len(meters) and meters[i][0] <= at:
            length = meters[i][1]
            i += 1
        at += length
        barlines.append(at)
    for tr in tracks:
        if not tr.notes:
            out.append(tr)
            continue
        keyboard = PROGRAM_INSTRUMENT.get(tr.program if tr.program is not None else 0, "staff")
        split_at = 60 if INSTRUMENTS[keyboard].staves == 2 else None
        given = [(near(Q(a, tpq)), near(Q(b, tpq)), p, v) for a, b, p, _, v in tr.notes]
        notes = quantise(given, step, split_at, ends_only=ends_only, barlines=barlines)
        moved += len(set(notes) - {(Q(a, tpq), Q(b, tpq), p, v) for a, b, p, _, v in tr.notes})
        # a lyric goes to the quantised onset nearest to it, within half a beat
        onsets = sorted({a for a, *_ in notes})
        lyrics = []
        for t, text in tr.lyrics:
            x = Q(t, tpq)
            k = bisect_right(onsets, x)
            near_onset = min(onsets[max(0, k - 1):k + 1], key=lambda y: abs(y - x), default=None)
            if near_onset is None or abs(near_onset - x) > Q(1, 2):
                lost_lyrics += 1
            else:
                lyrics.append((int(near_onset * new), text))
        pedal_at = [Q(t, tpq) for t, _ in tr.pedal] if ends_only else \
            snap_times([Q(t, tpq) for t, _ in tr.pedal], [Q(a, tpq) for a, *_ in tr.notes], step)
        pedal = []                           # lifting and pressing at one time (re-pedalling) stays two changes
        for t, (_, down) in zip(pedal_at, tr.pedal):
            if not pedal or pedal[-1][1] != down:
                pedal.append((int(t * new), down))
        out.append(_Track(tr.name, tr.program, [(int(a * new), int(b * new), p, 0, v) for a, b, p, v in notes],
                          lyrics, tr.percussion, pedal, tr.volume, tr.pan))
    if lost_lyrics:
        report.alter(f"{lost_lyrics} lyrics far from any note are left out")
    if ends_only:
        if moved:
            report.alter(f"{moved} notes whose ends miss the written lengths (some programs shorten notes by a "
                         "few ticks or for staccato, or round triplets to whole ticks) are moved to the nearest "
                         "written length")
    else:
        report.notes.append(f"the MIDI file is read as a performance: onsets and lengths are quantised to "
                            f"{'sixteenths' if step == Q(1, 4) else f'{step / 4} notes'} or triplets, beat by "
                            "beat, and dynamics come from velocities")
    return new, out, [(scale(t), kind, v) for t, kind, v in metas]


def _pedal_spans(pedal: list[tuple[int, bool]], q, bars: list[Bar], staves: int, counter) -> tuple[Span, ...]:
    """Sustain pedal spans, on the lower staff of a keyboard; a pedal still down at the end
    lifts with the last bar."""
    from .musicxml_reader import _id
    spans, down = [], None
    end = bars[-1].end
    for t, is_down in pedal + [(None, False)]:
        at = end if t is None else min(q(t), end)
        if is_down and down is None:
            down = at
        elif not is_down and down is not None:
            if at > down:
                spans.append(Span(_id(counter, "s"), "pedal", staves, 0, down, at))
            down = None
    return tuple(spans)


def _dynamics(notes, q, bars: list[Bar], counter) -> tuple[Direction, ...]:
    """Dynamics of a performance, from its velocities: the median velocity of the notes that
    start in each bar, as a level from pp to ff, written where the level changes."""
    from statistics import median
    from .musicxml_reader import _id
    from .quantize import dynamic_of
    by_bar: dict[int, list[int]] = defaultdict(list)
    index = 0
    for s, _, _, _, v in sorted(notes):
        while index < len(bars) - 1 and bars[index].end <= q(s):
            index += 1
        by_bar[index].append(v)
    out, last = [], None
    for i in sorted(by_bar):
        level = dynamic_of(median(by_bar[i]))
        if level != last:
            out.append(Direction(_id(counter, "d"), "dynamic", 1, bars[i].start, level))
            last = level
    return tuple(out)


def read_midi(path: str | Path, quantize: str = "auto"):
    """A score from a MIDI file, and an ImportReport. Notated MIDI (exact ticks, as notation
    programs export it) is read as it is; a performance is quantised first. `quantize` is auto
    (decide from the onsets), off, or the binary grid as a note value (1/16)."""
    from .musicxml_reader import ImportReport, _fill, _normalise, _ScoreView
    from .quantize import looks_performed
    report = ImportReport()
    data = Path(path).read_bytes()
    tpq, tracks, metas = parse_smf(data)
    played = [len(tr.notes) for tr in tracks]
    performed = quantised = False
    if quantize != "off":
        if quantize == "auto":
            performed, share = looks_performed([n[0] for tr in tracks for n in tr.notes], tpq)
            step = Q(1, 4)
        else:
            performed, step = True, _grid_step(quantize)
        if performed:
            tpq, tracks, metas = _performance(tpq, tracks, metas, step, report)
            quantised = True
        elif quantize == "auto":
            from ..score.notation import plain
            from .quantize import on_notated_grid
            if any(not on_notated_grid(Q(a, tpq)) or not on_notated_grid(Q(b, tpq))
                   or not (plain(Q(b - a, tpq)) or plain(Q(b - a, tpq) * Q(3, 2)))
                   for tr in tracks for a, b, *_ in tr.notes):
                tpq, tracks, metas = _performance(tpq, tracks, metas, Q(1, 8), report, ends_only=True)
                quantised = True
    q = lambda t: Q(t, tpq)  # noqa: E731
    end_tick = max((n[1] for tr in tracks for n in tr.notes), default=0)
    if not end_tick:
        raise MusicError("the MIDI file has no notes")
    for n, (tr, before) in enumerate(zip(tracks, played)):
        if quantised:                        # quantise keeps one note per pitch and start
            lost = before - len(tr.notes)
            what = "start together with a note of the same pitch"
        else:                                # notes with the same pitch, start and end make one head
            lost = before - len({(x[0], x[1], x[2]) for x in tr.notes})
            what = "start and end together with a note of the same pitch"
        if lost:
            report.alter(f"track {n + 1}: {lost} notes that {what} are kept once")
    meters_t = sorted((t, Meter(v[0], v[1] if v[1] in (1, 2, 4, 8, 16, 32) else 4)) for t, k, v in metas
                      if k == "meter") or [(0, Meter(4, 4))]
    keys_t = sorted((t, Key(max(-7, min(7, v[0])), "minor" if v[1] else "major")) for t, k, v in metas if k == "key")
    tempos_t = sorted((t, v[0]) for t, k, v in metas if k == "tempo")
    # bars from the meter changes
    bars: list[Bar] = []
    meters: list[tuple[int, Meter]] = []
    start, k = Q(0), 0
    current = meters_t[0][1] if meters_t[0][0] == 0 else Meter(4, 4)
    while start < q(end_tick):
        while k < len(meters_t) and q(meters_t[k][0]) <= start:
            current = meters_t[k][1]
            k += 1
        if not meters or meters[-1][1] != current:
            meters.append((len(bars), current))
        bars.append(Bar(len(bars) + 1, start, current.length))
        start += current.length
        if len(bars) > 10000:
            raise MusicError("the MIDI file is longer than 10000 bars")
    for what, changes in (("meter", meters_t), ("key", keys_t), ("tempo", tempos_t)):
        if late := sum(q(t) >= start for t, _ in changes):
            report.alter(f"{what} changes after the last note: {late} left out, because no bar is there")
    keys = [(0, keys_t[0][1] if keys_t and keys_t[0][0] == 0 else Key(0))]
    for t, key in keys_t:
        index = next((i for i, b in enumerate(bars) if b.start <= q(t) < b.end), None)
        if index is not None and t and keys[-1][1] != key:
            keys.append((index, key))
    view = _ScoreView(bars, meters)
    parts: tuple[Part, ...] = ()
    counter = [1]
    from .musicxml_reader import _id
    for n, tr in enumerate(tracks):
        if not tr.notes:
            continue
        inst = "drums" if tr.percussion else PROGRAM_INSTRUMENT.get(tr.program if tr.program is not None else 0, "staff")
        if tr.program is not None and tr.program not in PROGRAM_INSTRUMENT:
            report.notes.append(f"track {n + 1}: General MIDI program {tr.program + 1} has no instrument here; "
                                "read as a staff that plays it")
        part = make_part(parts, inst, tr.name or INSTRUMENTS[inst].name)
        steps, semis = INSTRUMENTS[inst].transposition
        events: list[Event] = []
        # chords: same start and end; voices: greedy, at most four per staff
        groups: dict[tuple[int, int], list[int]] = defaultdict(list)
        for s, e, pitch, *_ in tr.notes:
            if tr.percussion:                       # a stroke does not run into the next bar
                e = min([e, *(int(x) for b in bars if b.start <= q(s) < b.end and (x := s + (b.end - q(s)) * tpq) == int(x))])
            groups[(s, e)].append(pitch)
        lane_end: dict[tuple[int, int], int] = {}
        lyrics = dict(tr.lyrics)
        split_groups = []
        for (s, e), pitches in sorted(groups.items()):
            if part.staves == 2:
                for staff, chosen in ((1, [p for p in pitches if p >= 60]), (2, [p for p in pitches if p < 60])):
                    if chosen:
                        split_groups.append((s, e, staff, chosen))
            else:
                split_groups.append((s, e, 1, pitches))
        for s, e, staff, pitches in split_groups:
            voice = next((v for v in range(1, 5) if lane_end.get((staff, v), -1) <= s), None)
            if voice is None:
                report.alter(f"track {n + 1}: more than four overlapping voices at tick {s}; a chord is dropped")
                continue
            lane_end[(staff, voice)] = e
            key = keys[0][1]
            for i, kk in keys:
                if bars[i].start <= q(s):
                    key = kk
            heads = []
            for p in sorted(set(pitches)):
                written = Stroke(p) if tr.percussion else spell(p, key)
                if (steps, semis) != (0, 0):
                    written = written.transpose(-steps, -semis)
                heads.append(Head(_id(counter, "n"), written))
            lyr = (Lyric(1, lyrics[s]),) if s in lyrics and lyrics[s] and staff == 1 else ()
            events.append(Event(_id(counter, "e"), staff, voice, q(s), q(e - s), tuple(heads), lyrics=lyr))
        events = _normalise(events, bars, counter, report, part.name)
        events = _fill(events, view, part.staves, counter, report, part.name)
        spans = _pedal_spans(tr.pedal, q, bars, part.staves, counter)
        directions = _dynamics(tr.notes, q, bars, counter) if performed else ()
        sound = own_sound(inst, 0 if tr.percussion else (tr.program or 0) + 1, None if tr.volume is None else round(tr.volume * 100 / 127, 4),
                          None if tr.pan is None else round(tr.pan * 180 / 127 - 90, 4))
        part = tidy_part(replace(part, events=sorted_events(events), spans=spans, directions=directions, sounds=((0, sound),)))
        from .musicxml_reader import _snap, _unwritable  # last resort, as for MusicXML
        bad = _unwritable(part, bars)
        if bad:
            part = _snap(part, bars, bad, counter, report, part.name)
        parts += (part,)
    if not parts:
        raise MusicError("the MIDI file has no notes")
    tempos = tuple(Tempo(q(t), (Q(60_000_000) / us).limit_denominator(100), Q(1)) for t, us in tempos_t if q(t) < start)
    if any(t.at % 1 for t in tempos):
        report.notes.append("tempo changes inside beats are kept at their exact positions")
    score = from_quarters(Score((), parts, tuple(bars), tuple(meters), tuple(keys), tempos, (), counter[0]))
    from .musicxml_reader import _INDEXES
    _INDEXES.clear()
    return score, report
