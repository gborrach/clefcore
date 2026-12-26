"""Score invariants, checked after every accepted batch."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

from .harmony import parse_figures, parse_symbol
from .instruments import TABLE as INSTRUMENTS
from .model import (LONGEST_MARK, follow_tempos, mark_number, event_id, id_text, BARLINES, DYNAMICS, GRACES, GROUP_SYMBOLS, JUMPS, MARKERS, MARKS,
                    NOTEHEADS, NOTE_SPAN_NAMES, SPAN_KINDS, SYLLABIC, Event,
                    Score, lane_rank, main_at, tie_target)
from .notation import chain, explicit, lane_groups, nesting, notate_ticks, plain, tuplet_groups, unit
from .look import EVENT_LOOK, HEAD_LOOK, MARK_LOOK, PEDAL_LOOK, look_problem
from .pitch import MusicError, Pitch, Stroke
from .unfold import missing_starts


TICKS = "a time is not a whole number of ticks"


@dataclass(frozen=True)
class Issue:
    level: str        # error | warning
    where: str        # e.g. "piano.R1 b4"
    message: str

    def __str__(self) -> str:
        return f"{self.level}: {self.where}: {self.message}"


def _after(score: Score, e: Event | None, at: int) -> str:
    """What stands where a tie ends."""
    if at >= score.end:
        return "the score ends there"
    what = "nothing" if e is None else "a rest" if e.is_rest else "+".join(h.pitch.name for h in e.heads)
    return f"{what} follows in b{score.bars[score.bar_of(at)].number}"


def lane_name(score: Score, pid: str, staff: int, voice: int) -> str:
    part = score.part(pid)
    s = ("R" if staff == 1 else "L") if part.keyboard else str(staff)
    return f"{pid}.{s}{voice}"


_SHARP_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def _range_text(low: int, high: int) -> str:
    """An instrument's practical range (sounding MIDI numbers) as note names, e.g. 'C4-C7'."""
    return f"{_SHARP_NAMES[low % 12]}{low // 12 - 1}-{_SHARP_NAMES[high % 12]}{high // 12 - 1}"


def validate(score: Score) -> list[Issue]:
    issues: list[Issue] = []
    err = lambda where, msg: issues.append(Issue("error", where, msg))  # noqa: E731
    warn = lambda where, msg: issues.append(Issue("warning", where, msg))  # noqa: E731
    bars = score.bars
    if not bars:
        err("score", "the score has no bars")
        return issues
    if not score.parts:
        err("score", "the score has no parts")
    # every time is an int: ticks (MODEL invariant 0); bars and tempos here, the rest by part
    if type(score.tpq) is not int or score.tpq < 1:
        err("score", "ticks per quarter must be a positive int")
    for b in bars:
        if type(b.start) is not int or type(b.length) is not int:
            err(f"b{b.number}", TICKS)
    for t in score.tempos:
        if type(t.at) is not int:
            err("tempo", TICKS)
    for i, m in score.meters:
        if (m.beat * score.tpq).denominator != 1:
            err("meter", f"the beat of {m.text} is not a whole number of ticks")
    # 1. bars
    for i, b in enumerate(bars):
        nominal = score.full_bar(i)            # ticks (a Fraction if the grid is too coarse)
        if i and b.start != bars[i - 1].end:
            err(f"b{b.number}", "bars are not contiguous")
        if b.barline not in BARLINES:
            err(f"b{b.number}", f"unknown barline {b.barline!r}")
        if b.length <= 0 or b.length > nominal:            # a short bar may stand anywhere (split bars, repeats)
            err(f"b{b.number}", f"bar length {score.quarters(b.length)} quarters does not fit the meter")
    seen: dict[int, str] = {}                     # id -> the part that holds it
    for part in score.parts:
        part_issues, part_ids = part_checks(score, part)
        issues.extend(part_issues)
        for x in part_ids:
            if x in seen:
                err(part.id, f"duplicate id {_written_id(part, x)}")
            else:
                seen[x] = part.id
    ids_order = [p.id for p in score.parts]
    for g in score.groups:
        if g.first not in ids_order or g.last not in ids_order or ids_order.index(g.first) > ids_order.index(g.last) \
                or g.symbol not in GROUP_SYMBOLS:
            err("group", f"bad part group {g.first}-{g.last}")
    for i, b in enumerate(bars):
        if b.repeat_end and not 2 <= b.repeat_end <= 10:
            err(f"b{b.number}", "a repeat is played 2-10 times")
    if not any(i.level == "error" for i in issues):           # the order they play in needs a sound score
        try:
            for start, end in missing_starts(score):
                warn(f"b{bars[end].number}", f"the repeat has no start sign and goes back to b{bars[start].number}, after the "
                     "previous repeat; the notation leaves this open (`repair repeat-start` adds the sign)")
        except MusicError:
            pass                                              # jumps with no place to go to
    for v in score.voltas:
        if not 0 <= v.first <= v.last < len(bars) or not v.numbers or min(v.numbers) < 1:
            err("volta", f"bad volta at bar index {v.first}")
    for a, b in zip(score.voltas, score.voltas[1:]):
        if b.first <= a.last:
            err("volta", "voltas overlap")
    for j in score.jumps:
        if not 0 <= j.bar < len(bars) or j.kind not in MARKERS + JUMPS:
            err("jump", f"bad jump {j.kind!r}")
        elif j.name and (len(j.name.split()) != 1 or not (j.kind in ("segno", "coda", "tocoda") or j.kind.startswith("ds"))):
            err("jump", f"bad name {j.name!r} for {j.kind}")
    for t in score.tempos:
        if t.bpm <= 0 or not 0 <= t.at < score.end:
            err("tempo", "a tempo needs a positive value and a position inside the score")
        if t.own and not t.old_unit:
            err("tempo", "only a metric modulation has a tempo of its own")
        if t.old_unit and (t.shown or t.playback_only or plain(t.old_unit) is None or plain(t.unit) is None):
            err("tempo", "a metric modulation prints two note values, and no number")
        if t.shown and (t.playback_only or t.shown != " ".join(t.shown.split()) or len(t.shown) > LONGEST_MARK or mark_number(t.shown) is None):
            err("tempo", f"a mark that prints {t.shown!r}: it needs a number and at most {LONGEST_MARK} characters, and a tempo that is printed")
    if follow_tempos(score.tempos) != score.tempos:
        err("tempo", "the tempo of a metric modulation does not follow from the one before it")
    return issues


def part_checks(score: Score, part) -> tuple[list[Issue], tuple[str, ...]]:
    """The issues of one part and the ids it holds. The checks of its notes depend only on its
    events, tuplets, staves and instrument and on the bars: they are kept on the score and reused
    while those are the same objects (Score.derive), so that an edit of marks, dynamics or spans
    does not check the notes again."""
    cache = score.part_checks_
    found = cache.get(part.id)
    if found is not None and found[0] is part.events and found[1] is part.tuplets \
            and found[2] == (part.staves, part.instrument, part.changes, part.transpositions):
        note_issues, order, onsets, graces = found[3:]
    else:
        note_issues, order, onsets, graces = _note_checks(score, part)
        cache[part.id] = (part.events, part.tuplets, (part.staves, part.instrument, part.changes, part.transpositions), note_issues, order, onsets, graces)
    issues = list(note_issues)
    err = lambda where, msg: issues.append(Issue("error", where, msg))  # noqa: E731
    if any(not 0 <= i < len(score.bars) or k and not -7 <= k.fifths <= 7 for i, k in part.keys) \
            or any(a[0] >= b[0] for a, b in zip(part.keys, part.keys[1:])):
        err(part.id, "a key of one part needs a bar of the score, in order, and at most seven sharps or flats")
    if any(not 0 <= at < score.end for at, _ in part.transpositions) \
            or any(a[0] >= b[0] for a, b in zip(part.transpositions, part.transpositions[1:])):
        err(part.id, "a transposition needs a position inside the score, in order")
    if any(not 0 <= at < score.end for at, _ in part.sounds) or any(a[0] >= b[0] for a, b in zip(part.sounds, part.sounds[1:])):
        err(part.id, "a sound needs a position inside the score, in order")
    if any(not 0 <= x.program <= 128 or not 0 <= (x.volume or 0) <= 100 or not -180 <= (x.pan or 0) <= 180 for _, x in part.sounds):
        err(part.id, "a sound has a program from 1 to 128, a volume from 0 to 100 and a pan from -180 to 180")
    if part.kit and (any(a[0] >= b[0] for a, b in zip(part.kit, part.kit[1:]))
                     or any(not re.fullmatch(r"[A-G]-?\d", place) or head and head not in NOTEHEADS for _, place, head in part.kit)):
        err(part.id, "a kit gives each percussion sound once, with a place such as C5 and a note head")
    if not 0 <= part.lines <= 9:
        err(part.id, "a staff has from 1 to 9 lines")
    if any(type(x) is not int or not 5 <= abs(x) <= 7 for x in part.written_keys) \
            or any(a >= b or (b - a) % 12 == 0 for i, a in enumerate(part.written_keys) for b in part.written_keys[i + 1:]):
        err(part.id, "written keys have 5 to 7 sharps or flats, in order, and only one of two that sound alike")
    _mark_checks(score, part, onsets, graces, err)
    return issues, order


@lru_cache(maxsize=4096)
def _implicit_group_problem(durations: tuple[int, ...], tpq: int) -> str | None:
    """Cache only the diagnostic for a rhythm, independently of event identities."""
    return tuplet_groups(list(durations), tpq)[1]


@lru_cache(maxsize=4096)
def _plain_bar_valid(tpq, length, instrument, events) -> bool:
    """A local check for a lane without grace notes, ties or explicit tuplets.

    Position is relative to the bar and ids are checked separately, so a moved or
    copied section can reuse this result. Only success bypasses the detailed checks.
    """
    end = 0
    durations = []
    for onset, duration, whole_bar, pitches in events:
        if onset != end or duration <= 0:
            return False
        end = onset + duration
        if end > length:
            return False
        if whole_bar:
            if onset != 0 or duration != length:
                return False
        else:
            if notate_ticks(duration, tpq) is None:
                return False
            durations.append(duration)
        if len(set(pitches)) != len(pitches):
            return False
        for midi in pitches:
            if not 0 <= midi <= 127:
                return False
            if instrument and not instrument.low <= midi + instrument.transposition[1] <= instrument.high:
                return False
    return end == length and _implicit_group_problem(tuple(durations), tpq) is None


def _plain_lane_valid(score, part, voice, events) -> bool:
    """Reuse local checks across equal bars, falling back for complex or invalid lanes."""
    if part.changes or part.transpositions or type(score.tpq) is not int or score.tpq < 1:
        return False
    instrument = INSTRUMENTS.get(part.instrument)
    other = Pitch if instrument and instrument.percussion else Stroke       # a kind of note that it does not play
    by_bar = defaultdict(list)
    for e in events:
        if e.grace or e.marks or e.lyrics or any(h.tie or type(h.pitch) is other for h in e.heads):
            return False
        try:
            bi = score.bar_of(e.onset)
        except ValueError:
            return False
        by_bar[bi].append((e.onset - score.bars[bi].start, e.duration, e.whole_bar,
                           tuple(h.pitch.midi for h in e.heads)))
    if voice == 1 and len(by_bar) != len(score.bars):
        return False
    return all(_plain_bar_valid(score.tpq, score.bars[bi].length, instrument, tuple(pattern))
               for bi, pattern in by_bar.items())


def _note_checks(score: Score, part) -> tuple[list[Issue], tuple[str, ...], set, set]:
    """Events and tuplets of a part: (issues, ids, note onsets, onsets of grace notes before)."""
    issues: list[Issue] = []
    err = lambda where, msg: issues.append(Issue("error", where, msg))  # noqa: E731
    warn = lambda where, msg: issues.append(Issue("warning", where, msg))  # noqa: E731
    bars = score.bars
    ids: set[int] = set()
    order: list[int] = []
    starts = None
    lanes = defaultdict(list)
    for e in part.events:
        if type(e.onset) is not int or type(e.duration) is not int or not (e.display is None or type(e.display) is int):
            err(part.id, f"event {event_id(e)}: {TICKS}")
            continue
        for x in (e.id, *(h.id for h in e.heads)):
            if x in ids:
                err(part.id, f"duplicate id {_written_id(part, x)}")
            else:
                ids.add(x)
                order.append(x)
        if not 1 <= e.staff <= part.staves or not 1 <= e.voice <= 4:
            err(part.id, f"event {event_id(e)} has staff {e.staff} voice {e.voice}")
            continue
        lanes[(e.staff, e.voice)].append(e)
        for value in (*e.kept, *(v for h in e.heads for v in h.kept)):
            if problem := kept_problem(value, inside=True):
                err(part.id, f"event {event_id(e)}: {problem}")
        if e.look or any(h.look for h in e.heads):
            problem = look_problem(e.look, EVENT_LOOK) or next((x for h in e.heads if (x := look_problem(h.look, HEAD_LOOK))), None)
            if problem:
                err(part.id, f"event {event_id(e)}: {problem}")
    explicit_in: dict[tuple[int, int], list] = defaultdict(list)
    for t in part.tuplets:
        where = f"{part.id} tuplet {id_text('t', t.id)}"
        if type(t.start) is not int or type(t.end) is not int:
            err(where, TICKS)
            continue
        if t.id in ids:
            err(part.id, f"duplicate id {id_text('t', t.id)}")
        else:
            ids.add(t.id)
            order.append(t.id)
        if not (2 <= t.actual <= 32 and 1 <= t.normal <= 32) or t.actual == t.normal:
            err(where, f"a tuplet ratio of {t.actual}:{t.normal} is not allowed (2-32 : 1-32, unequal)")
            continue
        if not (1 <= t.staff <= part.staves and 1 <= t.voice <= 4) or t.end <= t.start:
            err(where, "a tuplet needs a staff, a voice and a positive length")
            continue
        try:
            bi = score.bar_of(t.start)
        except ValueError:
            err(where, "the tuplet lies outside the score")
            continue
        if t.end > bars[bi].end:
            err(where, "a tuplet cannot cross a bar line")
        explicit_in[(t.staff, t.voice)].append(t)
    parents: dict[tuple[int, int], dict] = {}
    for key, ts in explicit_in.items():
        ts.sort(key=lambda t: t.start)
        parent, problem = nesting(ts)
        if problem:
            err(f"{lane_name(score, part.id, *key)} tuplets", problem)
            parent = {t.id: None for t in ts}
        parents[key] = parent
        for t in ts:
            if plain(unit(t, parent, score.tpq)) is None:                 # its unit (MODEL invariant 5)
                inner = " inside its outer tuplet" if parent.get(t.id) is not None else ""
                err(f"{part.id} tuplet {t.id}", f"a {t.actual}:{t.normal} tuplet cannot span "
                                                f"{score.quarters(t.end - t.start)} quarters{inner}")
    for (staff, voice), events in sorted(lanes.items()):
        lane = lane_name(score, part.id, staff, voice)
        mine = explicit_in.get((staff, voice), [])
        for t in mine:
            members = [e for e in events if not e.grace and t.start <= e.onset < t.end]
            if len(members) < 2 or members[0].onset != t.start or max(e.end for e in members) != t.end:
                err(f"{lane} tuplet {id_text('t', t.id)}", "a tuplet holds two or more events, starting on one and ending where one ends")
        events.sort(key=lambda e: (e.onset, lane_rank(e)))
        if not mine and _plain_lane_valid(score, part, voice, events):
            continue
        # the next and the last main event around each position, without copying the list
        following: list[Event | None] = [None] * (len(events) + 1)
        for k in range(len(events) - 1, -1, -1):
            following[k] = events[k] if not events[k].grace else following[k + 1]
        preceding: list[Event | None] = [None] * (len(events) + 1)
        for k, e in enumerate(events):
            preceding[k + 1] = e if not e.grace else preceding[k]
        by_bar = defaultdict(list)
        inst_at = INSTRUMENTS.get(part.instrument)
        changes = iter(part.changes)
        change = next(changes, None)
        for k, e in enumerate(events):
            try:
                bi = score.bar_of(e.onset)
            except ValueError:
                err(lane, f"event {event_id(e)} lies outside the score")
                continue
            bar = bars[bi]
            where = f"{lane} b{bar.number}"
            by_bar[bi].append(e)
            for m in e.marks:
                if m not in MARKS:
                    err(where, f"unknown mark {m!r}")
            for x in e.lyrics:
                if e.is_rest or e.grace or not x.text or x.syllabic not in SYLLABIC or not 1 <= x.verse <= 10:
                    err(where, f"bad lyric {x.text!r} (verse {x.verse}, {x.syllabic}); lyrics go on notes")
            if len({x.verse for x in e.lyrics}) != len(e.lyrics):
                err(where, "two syllables of one verse on one note")
            if e.grace:
                if e.is_rest or e.duration != 0 or e.display is None or not plain(score.quarters(e.display)):
                    err(where, "a grace note needs pitches, no length in time and a plain notated value")
                if e.grace not in GRACES:
                    err(where, f"unknown grace kind {e.grace!r}")
                elif e.grace == "after":
                    before = preceding[k]
                    if before is None or before.onset != e.onset or before.is_rest:
                        err(where, "a grace note after a note must follow a note or chord at the same position")
                else:
                    nxt = following[k + 1]
                    if nxt is None or nxt.onset != e.onset or nxt.is_rest:
                        err(where, "a grace note must be followed by a note or chord at the same position")
            else:
                if e.end > bar.end:
                    err(where, f"event {event_id(e)} crosses the bar line; split it and tie the parts")
                if e.whole_bar:
                    if e.onset != bar.start or e.duration != bar.length:
                        err(where, "a whole-bar rest must fill the bar")
                elif any(t.start <= e.onset < t.end for t in mine):
                    parent = parents[(staff, voice)]
                    t = max((t for t in mine if t.start <= e.onset < t.end),
                            key=lambda t: parent.get(t.id) is not None)       # the innermost
                    a, n = chain(t, parent)
                    if e.whole_bar or explicit(score.quarters(e.duration), a, n) is None:
                        err(where, f"a length of {score.quarters(e.duration)} quarters cannot be written in a "
                                   f"{a}:{n} tuplet" + (" (nested)" if parent.get(t.id) is not None else ""))
                elif notate_ticks(e.duration, score.tpq) is None:
                    err(where, f"a length of {score.quarters(e.duration)} quarters cannot be written as one note; tie two")
            while change and change[0] <= e.onset:
                inst_at = INSTRUMENTS.get(change[1])
                change = next(changes, None)
            for h in e.heads:
                if not 0 <= h.pitch.midi <= 127:
                    err(where, f"{h.pitch.name} is outside MIDI 0-127")
                if h.tie and starts is None:
                    starts = main_at(part)
                if h.tie and tie_target(starts, e, h) is None and not (h.tie_open and e.end == score.end):
                    other = " of the voice it names" if h.tie_staff or h.tie_voice else ""
                    err(where, f"the tie on {h.pitch.name} does not reach the same pitch in the next chord{other}: "
                               + _after(score, starts.get((*h.tie_lane(e), e.end)), e.end))
                if inst_at and inst_at.percussion != bool(h.pitch.drum):
                    warn(where, f"{h.pitch.name} is a percussion sound, and {inst_at.name} plays pitches" if h.pitch.drum
                         else f"{h.pitch.name} is a pitch, and {inst_at.name} plays percussion sounds such as snare")
                elif inst_at and not h.pitch.drum:
                    sounding = h.pitch.midi + part.transposition_at(e.onset)[1]
                    if not inst_at.low <= sounding <= inst_at.high:
                        warn(where, f"{h.pitch.name} is outside the practical range of {inst_at.name} "
                                    f"({_range_text(inst_at.low, inst_at.high)})")
            if len({h.pitch.midi for h in e.heads}) != len(e.heads):
                err(where, "a chord holds the same pitch twice")
        # 2. no overlap, full bars, complete tuplets
        for bi, evs in sorted(by_bar.items()):
            bar = bars[bi]
            where = f"{lane} b{bar.number}"
            t = bar.start
            durations = []
            for e in evs:
                if e.grace:
                    continue
                if e.onset < t:
                    from .text import format_beat
                    beat = format_beat(score, bi, e.onset - bar.start)
                    err(where, f"the {'rest' if e.is_rest else 'note'} at beat {beat} overlaps the note before it")
                elif e.onset > t:
                    from .text import format_beat
                    err(where, f"the voice has a gap at beat {format_beat(score, bi, t - bar.start)}; "
                               "fill it with rests (or use --fill)")
                t = max(t, e.end)
                if not e.whole_bar:
                    durations.append(e.duration)
            if t < bar.end and evs:
                err(where, "the voice does not fill the bar; add notes or rests (or use --fill)")
            explicit_bar = [t for t in mine if bar.start <= t.start < bar.end]
            if explicit_bar:
                _, problem = lane_groups(evs, explicit_bar, score.tpq)
            else:
                problem = _implicit_group_problem(tuple(e.duration for e in evs if not e.grace and not e.whole_bar),
                                                  score.tpq)
            if problem:
                err(where, problem)
        # a voice used anywhere must fill every bar it touches; voice 1 must fill all bars
        if voice == 1:
            missing = [bars[i].number for i in range(len(bars)) if i not in by_bar]
            if missing:
                err(lane, f"voice 1 is empty in bars {_ranges(missing)}")
    onsets = {(e.staff, e.voice, e.onset) for e in part.events if e.heads and not e.grace}
    graces = {(e.staff, e.voice, e.onset) for e in part.events if e.grace and e.grace != "after"}
    return issues, tuple(order), onsets, graces


def _mark_checks(score: Score, part, onsets: set, graces: set, err) -> None:
    """Spans, directions and clefs of a part."""
    for a, _, _ in part.clefs:
        if type(a) is not int:
            err(f"{part.id} clef", TICKS)
    for x in (*part.spans, *part.directions):
        if any(type(v) is not int for v in ((x.start, x.end) if hasattr(x, "start") else (x.at,))):
            err(f"{part.id} {x.id}", TICKS)
            return
        if x.look and (problem := look_problem(x.look, PEDAL_LOOK if x.kind == "pedal" else MARK_LOOK)):
            err(f"{part.id} {x.id}", problem)
    for s in part.spans:
        where = f"{part.id} {s.kind} {s.id}"
        if s.kind == "slur" and not ((s.staff, s.voice, s.start) in (graces if s.from_grace else onsets)
                                     and (*s.end_lane, s.end) in (graces if s.to_grace else onsets)):
            err(where, "a slur must start and end on notes" + (" (it starts on grace notes)" if s.from_grace else ""))
        if (s.from_grace or s.to_grace) and s.kind != "slur":
            err(where, "only a slur may start on grace notes")
        if (s.end_staff or s.end_voice) and (s.kind != "slur" or not 1 <= s.end_lane[0] <= part.staves
                                             or not 1 <= s.end_lane[1] <= 4):
            err(where, "only a slur may end in another staff or voice, and on one that exists")
        if s.kind in ("gliss", "slide", "trill", "tremolo") and not ((s.staff, s.voice, s.start) in onsets
                                                           and (s.staff, s.voice, s.end) in onsets):
            err(where, f"a {NOTE_SPAN_NAMES[s.kind]} must start and end on notes of its voice")
        if s.kind == "tremolo" and s.text not in ("", "1", "2", "3", "4"):
            err(where, f"a two-note tremolo takes 1 to 4 strokes, not {s.text!r}")
        if s.kind not in SPAN_KINDS:
            err(where, f"unknown span kind {s.kind!r}")
        if not 1 <= s.staff <= part.staves or not (s.start < s.end or (s.from_grace and s.start == s.end)) \
                or s.end > score.end:
            err(where, "the span must start before it ends, inside the score and on an existing staff")
    for d in part.directions:
        if not 0 <= d.velocity <= 127:
            err(f"{part.id} {d.id}", f"velocity {d.velocity}: use 1 to 127")
        if d.kind == "dynamic" and d.value not in DYNAMICS:
            err(f"{part.id} {d.id}", f"unknown dynamic {d.value!r}")
        if d.kind == "chord":
            try:
                parse_symbol(d.value)
            except MusicError as exc:
                err(f"{part.id} {d.id}", str(exc))
        if d.kind == "figured-bass":
            try:
                parse_figures(d.value)
            except MusicError as exc:
                err(f"{part.id} {d.id}", str(exc))
        for value in (*([d.value] if d.kind == "kept" else ()), *d.kept):
            if problem := kept_problem(value, inside=value in d.kept):
                err(f"{part.id} {d.id}", problem)
        if not 1 <= d.staff <= part.staves or not 0 <= d.at <= score.end:
            err(f"{part.id} {d.id}", "the direction lies outside the score or on a missing staff")


def kept_problem(value: str, inside: bool) -> str | None:
    """What is wrong with the text of an element that is kept."""
    from .kept import facts
    if not isinstance(value, str):
        return "a kept element that is not text"
    if inside != (value[:1] != "<"):
        return "a kept element without the place it has inside a note" if inside else "a kept element with a place inside a note"
    try:
        facts(value)
    except ValueError as exc:
        return str(exc)
    return None


def errors(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.level == "error"]


def _ranges(numbers: list[int]) -> str:
    out, start = [], None
    for k, n in enumerate(numbers):
        if start is None:
            start = n
        if k + 1 == len(numbers) or numbers[k + 1] != n + 1:
            out.append(str(start) if start == n else f"{start}-{n}")
            start = None
    return ", ".join(out)


def _written_id(part, number: int) -> str:
    """An id of the part as text, with the letter of the object that holds it (for messages)."""
    for e in part.events:
        if e.id == number:
            return event_id(e)
        if any(h.id == number for h in e.heads):
            return id_text("n", number)
    return id_text("t", number) if any(t.id == number for t in part.tuplets) else str(number)
