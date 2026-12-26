"""What stands in a score beside its notes, as lines that can be compared with those of another score.

`signs` lists the signs, lyrics, chord symbols, grace notes, tempos and clefs, each with its address. Voices are left out of the
addresses, because two programs number them in different ways. `score_texts` has what belongs to no bar. `look_signs` and `sound_signs` do
the same for the graphics and the playback of the score, the other two views. `writing` has the same notes written in another
way. `unlisted` says in which ways two scores differ that were not asked for, so that no answer is silent about them.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Iterator
from fractions import Fraction
from itertools import chain
from typing import NamedTuple

from ..editing.cleftext import _bare, _quote, address_text, format_whole, lane_events, lane_text, tempo_mark
from ..score.kept import KEPT, facts, has_kept, items_of
from ..score.look import ORNAMENT_ACCIDENTALS, chosen
from ..score.model import Event, Part, Score
from ..score.pitch import Key
from ..score.model import sound_dict
from ..score.text import COURTESY_TEXT
from .kinds import GRAPHICS, PLAYBACK, plain_text

Q = Fraction
NUMBER = re.compile(r'\snumber="\d+"')          # tells lines that overlap in a file from each other: another file may count them in another way
ARTICULATIONS = {"staccato", "staccatissimo", "tenuto", "accent", "marcato", "soft-accent", "spiccato", "stress", "unstress"}
LINES = {"slur": "slurs", "cresc": "hairpins", "dim": "hairpins", "pedal": "pedal marks", "gliss": "glissandos and slides",
         "slide": "glissandos and slides", "trill": "ornaments", "tremolo": "tremolos"}
DIRECTIONS = {"dynamic": ("dyn", "dynamics"), "other-dynamics": ("dyn", "dynamics"), "chord": ("chord symbol", "chord symbols"),
              "figured-bass": ("figured-bass", "figured bass")}


class Sign(NamedTuple):
    at: Fraction                     # quarters from the start of the score
    group: str                       # what it is, as `not_compared` says it
    text: str
    exact: str = ""                  # what the text leaves out, for an element that Clefcore does not understand


class Places:
    """Addresses in one score, for the signs of either: a missing sign is named where it would stand."""

    def __init__(self, score: Score):
        self.score = score

    def bar(self, index: int) -> str:
        bars = self.score.bars
        return f"b{bars[index].number}" if index < len(bars) else f"(bar {index - len(bars) + 1} after the end)"

    def bar_at(self, at: Fraction) -> tuple[int, int]:
        """The start and the number of the bar that holds a time; after the end, one more than the last."""
        t = at * self.score.tpq
        if t > self.score.end:
            return self.score.end + 1, self.score.bars[-1].number + 1
        bar = self.score.bars[self.score.bar_of(t)]
        return bar.start, bar.number

    def at(self, part: Part, staff: int, at: Fraction, pitch: str = "") -> str:
        """An address, with the staff where the part has more than one; staff 0 is the whole part."""
        t = at * self.score.tpq
        lane = "" if part.staves == 1 or not staff else ("R/" if staff == 1 else "L/") if part.keyboard else f"{staff}/"
        if t > self.score.end:
            return f"{lane}(after the end)" + (f":{pitch}" if pitch else "")
        return lane + _bare(address_text(self.score, self.score.parts[0].id, 1, t, None, pitch))


def _group_of(mark: str) -> str:
    return ("articulations" if mark in ARTICULATIONS else "fermatas" if mark.startswith("fermata")
            else "breath marks and caesuras" if mark.startswith(("breath", "caesura")) else "tremolos" if mark.startswith("tremolo")
            else "arpeggios" if mark.startswith("arpeggio") else "ornaments" if mark in ("trill", "mordent", "upper-mordent", "turn", "inverted-turn")
            else "playing techniques")


def score_signs(score: Score, places: Places) -> Iterator[Sign]:
    """The signs that belong to the whole score and stand in a bar."""
    def start(index: int) -> Fraction:
        return Q(score.bars[index].start, score.tpq)
    for i, b in enumerate(score.bars):
        at, name = start(i), places.bar(i)
        if b.barline != "regular":
            yield Sign(at, "bar lines", f"barline {name} {b.barline}")
        if b.repeat_start:
            yield Sign(at, "repeats", f"repeat start {name}")
        if b.repeat_end:
            yield Sign(at, "repeats", f"repeat end {name}" + (f" {b.repeat_end} times" if b.repeat_end != 2 else ""))
        meter = score.meter_at(i)
        if not meter.free and b.length != meter.length * score.tpq:
            yield Sign(at, "lengths of bars", f"bar {name} length {format_whole(score.quarters(b.length))}")
    for i, text in score.rehearsal:
        yield Sign(start(i), "rehearsal marks", f"rehearsal {places.bar(i)} {_quote(text)}")
    for v in score.voltas:
        yield Sign(start(v.first), "repeats", f"volta {places.bar(v.first)} to {places.bar(v.last)} {','.join(map(str, v.numbers))}"
                   + (" --open" if v.open_end else "") + (f" {_quote(v.text)}" if v.text else ""))
    for j in score.jumps:
        yield Sign(start(j.bar), "repeats", f"jump {places.bar(j.bar)} {j.kind}" + (f" {_quote(j.name)}" if j.name else ""))
    for m in score.movements:
        yield Sign(start(m.first), "movements", f"movement {places.bar(m.first)} {_quote(m.title)}")
    for t in score.tempos:
        at = Q(t.at, score.tpq)
        yield Sign(at, "tempos", f"tempo {places.at(places.score.parts[0], 0, at)} {tempo_mark(t)}"
                   + (f" {_quote(t.text)}" if t.text else "") + (f" shown {_quote(t.shown)}" if t.shown else "") + (" hidden" if t.playback_only else ""))


def part_signs(score: Score, part: Part, places: Places) -> Iterator[Sign]:
    """The signs of one part."""
    def time(ticks: int) -> Fraction:
        return Q(ticks, score.tpq)
    for t, staff, clef in part.clefs:
        yield Sign(time(t), "clefs", f"clef {places.at(part, staff, time(t))} {clef}")
    for t, name in part.changes:
        yield Sign(time(t), "changes of instrument", f"change instrument {places.at(part, 0, time(t))} {name}")
    for i, n in part.repeats:
        yield Sign(time(score.bars[i].start), "repeats", f"bar repeat {places.bar(i)}, bars: {n}")
    for t, (steps, semitones) in part.transpositions:
        yield Sign(time(t), "transpositions", f"transposition {places.at(part, 0, time(t))}, steps: {steps}, semitones: {semitones}")
    for e in part.events:
        at = time(e.onset)
        if e.grace or "cue" in e.marks:
            names = "+".join(h.pitch.name for h in e.heads) or "rest"
            yield Sign(at, "grace notes" if e.grace else "cue notes", f"{e.grace or 'cue'} {places.at(part, e.staff, at, names)} "
                       + format_whole(score.quarters((e.display or 0) if e.grace else e.duration)) + (" cue" if e.grace and "cue" in e.marks else ""))
        for mark in e.marks:
            if mark == "cue":
                continue
            given = [f" {side.removeprefix('accidental-')} {value}" for side, names in ORNAMENT_ACCIDENTALS.items()
                     if mark in names and (value := chosen(e.look, side))]
            yield Sign(at, _group_of(mark), f"{mark} {places.at(part, e.staff, at)}" + "".join(given) + (f" on a grace note {e.grace}" if e.grace else ""))
        for h in e.heads:
            if h.courtesy or h.notehead or h.fingering or h.tie_stop:
                place = places.at(part, e.staff, at, h.pitch.name)
                if h.courtesy:
                    yield Sign(at, "courtesy accidentals", f"{place}{COURTESY_TEXT[h.courtesy]} {h.courtesy} accidental")
                if h.notehead:
                    yield Sign(at, "note heads", f"notehead {place} {h.notehead}")
                if h.fingering:
                    yield Sign(at, "fingerings", f"fingering {place} {h.fingering}")
                if h.tie_stop:
                    yield Sign(at, "ties", f"tie {place} from-before")
        for x in e.lyrics:
            text = x.text + ("-" if x.syllabic in ("begin", "middle") else "")
            yield Sign(at, "lyrics", f"lyrics {places.at(part, e.staff, at)} {_quote(text)}" + (f" --verse {x.verse}" if x.verse > 1 else "")
                       + (" with a line" if x.extend else ""), x.syllabic)
    for d in part.directions:
        if d.kind != KEPT:
            verb, group = DIRECTIONS.get(d.kind, ("text", "words"))
            value = d.value if d.kind in ("dynamic", "chord", "figured-bass") else _quote(d.value)
            yield Sign(time(d.at), group, f"{verb} {places.at(part, d.staff, time(d.at))} {value}")
    for s in part.spans:
        if s.kind != "beam":
            end = places.at(part, s.end_lane[0], time(s.end))
            yield Sign(time(s.start), LINES.get(s.kind, "octave and tempo lines"), f"{s.kind} {places.at(part, s.staff, time(s.start))} to "
                       + (end if s.end_lane[0] != s.staff else end.split("/", 1)[1] if part.staves > 1 else end)
                       + (f" {_quote(s.text)}" if s.text else "") + (" from-grace" if s.from_grace else "") + (" to-grace" if s.to_grace else ""))
    for t in part.tuplets:
        yield Sign(time(t.start), "tuplets", f"tuplet {t.actual}:{t.normal} {places.at(part, t.staff, time(t.start))}, length {format_whole(score.quarters(t.end - t.start))}")
    for x in items_of(part) if has_kept(part) else ():
        yield Sign(time(x.at), "elements that Clefcore does not understand",
                   f"kept {places.at(part, (x.lane or (x.direction.staff,))[0], time(x.at))} {facts(x.value).name}", NUMBER.sub("", x.value))


def _uneven(score: Score, ref: Score, kinds: Collection[str]) -> Iterator[tuple[int, str, str, Sign]]:
    """(place of the part, its id, "missing" or "extra", sign) for each sign of some kinds that only one score has. Parts go together
    in their order. A tempo is written and heard, so it belongs to notation and to playback."""
    places = Places(score)

    def of(s: Score, part: Part | None) -> Iterator[Sign]:
        if "notation" in kinds:
            yield from part_signs(s, part, places) if part else score_signs(s, places)
        if "playback" in kinds:
            if part:
                yield from sound_signs(s, part, places)
            elif "notation" not in kinds:
                yield from (x for x in score_signs(s, places) if x.group == "tempos")
        if "graphics" in kinds:
            yield from look_signs(s, part, places)
    pairs = [("", of(score, None), of(ref, None))]
    pairs += [(p.id, of(score, p), of(ref, q)) for p, q in zip(score.parts, ref.parts)]
    for place, (pid, mine, theirs) in enumerate(pairs):
        here, there = Counter(mine), Counter(theirs)
        for side, left in (("missing", there - here), ("extra", here - there)):
            yield from ((place, pid, side, sign) for sign in sorted(left.elements()))


def differences(score: Score, ref: Score, kinds: Collection[str], others: Iterable[tuple[int, str, str, Sign]] = ()) -> list[dict]:
    """The signs of some kinds that the score lacks or has too many, and `others`, by bar and part."""
    places, rows = Places(score), {}
    for place, pid, side, sign in chain(_uneven(score, ref, kinds), others):
        start, number = places.bar_at(sign.at)
        rows.setdefault((start, place), {"bar": number, "part": pid}).setdefault(side, []).append(sign.text)
    return [rows[key] for key in sorted(rows)]


def not_held(scores: Collection[Score], kinds: Collection[str]) -> list[str]:
    """What is not compared with a MIDI file, in words: the signs, sounds and looks that the scores have, and the kinds asked for. Such a
    file has notes only. Every score has a clef where it starts, which says nothing."""
    found = {"texts of the score"} if any(s.meta for s in scores) else set()
    named = {k for k in kinds if k in ("playback", "graphics")}
    for s in scores:
        places = Places(s)
        found.update(x.group for x in score_signs(s, places))
        for p in s.parts:
            found.update(x.group for x in part_signs(s, p, places) if x.at or x.group != "clefs")
            named.update(x.group for x in chain(sound_signs(s, p, places), look_signs(s, p, places)))
        named.update(x.group for x in look_signs(s, None, places))
    return ([f"notation: {', '.join(sorted(found))}"] if found else []) + [text for k, text in (("playback", PLAYBACK), ("graphics", GRAPHICS)) if k in named]


def score_texts(score: Score, ref: Score) -> list[str]:
    """Differences that stand in no bar: texts, names, instruments, staves and groups of parts."""
    lines = []

    def differ(name: str, a, b) -> None:
        if a != b:
            lines.append(f"{name}: score {a or 'none'}, reference {b or 'none'}")
    mine, theirs = dict(score.meta), dict(ref.meta)
    for name in sorted({*mine, *theirs}):
        differ(name, _quote(mine[name]) if name in mine else "", _quote(theirs[name]) if name in theirs else "")
    for p, q in zip(score.parts, ref.parts):
        differ(f"name of {p.id}", _quote(p.name), _quote(q.name))
        differ(f"short name of {p.id}", _quote(p.abbreviation), _quote(q.abbreviation))
        differ(f"instrument of {p.id}", p.instrument, q.instrument)
        differ(f"staves of {p.id}", p.staves, q.staves)
        differ(f"staff lines of {p.id}", p.staff_lines, q.staff_lines)
        if p.kit != q.kit:
            lines.append(f"percussion sounds of {p.id} are written in other places or with other note heads")

    def of(s: Score) -> list[str]:
        order = [p.id for p in s.parts]
        return sorted(f"{g.symbol} over parts {order.index(g.first) + 1} to {order.index(g.last) + 1}" + (f" {_quote(g.name)}" if g.name else "")
                + (f" short {_quote(g.short)}" if g.short else "") + ("" if g.barline else " without bar lines") for g in s.groups)
    differ("part groups", "; ".join(of(score)), "; ".join(of(ref)))
    return lines


def look_signs(score: Score, part: Part | None, places: Places) -> Iterator[Sign]:
    """The choices about how a part looks; without a part, those of the whole score."""
    def of(at: int, staff: int, what: str, pitch: str = "") -> Sign:
        return Sign(Q(at, score.tpq), "graphics", f"{what} {places.at(part or score.parts[0], staff, Q(at, score.tpq), pitch)}")
    if part is None:
        if score.concert:
            yield Sign(Q(0), "graphics", "concert-pitch on")
        for i, b in enumerate(score.bars):
            for given, text in ((b.system_break, "system-break on"), (b.page_break, "page-break on"), (not b.counted, "count off")):
                if given:
                    yield Sign(Q(b.start, score.tpq), "graphics", f"bar {places.bar(i)} {text}")
        return
    for e in part.events:
        if e.hidden:
            yield _with(of(e.onset, e.staff, "rest"), "hidden")
        for name, value in e.look:
            if name not in ORNAMENT_ACCIDENTALS:
                yield _with(of(e.onset, e.staff, name), value)
        for h in e.heads:
            for name, value in h.look:
                yield _with(of(e.onset, e.staff, name, h.pitch.name), value)
    for d in part.directions:
        for name, value in d.look:
            yield _with(of(d.at, d.staff, f"{name} of {DIRECTIONS.get(d.kind, ('text', ''))[0]}"), value)
    for x in part.spans:
        if x.kind == "beam":
            yield _with(of(x.start, x.staff, "beam"), "to " + places.at(part, x.end_lane[0], Q(x.end, score.tpq)))
        for name, value in x.look:
            yield _with(of(x.start, x.staff, f"{name} of {x.kind}"), value)
    for fifths in part.written_keys:
        yield Sign(Q(0), "graphics", f"written-key {Key(fifths).name}")


def _with(sign: Sign, value: str) -> Sign:
    return sign._replace(text=f"{sign.text} {value}")


def sound_signs(score: Score, part: Part, places: Places) -> Iterator[Sign]:
    """What a part says of how it is played: program, volume, pan and velocities."""
    for t, sound in part.sounds:
        at = Q(t, score.tpq)
        yield Sign(at, "playback", f"sound {places.at(part, 0, at)} " + (" ".join(f"{k} {v}" for k, v in sound_dict(sound).items()) or "auto"))
    for d in part.directions:
        if d.velocity:
            at = Q(d.at, score.tpq)
            yield Sign(at, "playback", f"velocity of {DIRECTIONS[d.kind][0]} {places.at(part, d.staff, at)} {d.velocity}")
    for e in part.events:
        for h in e.heads:
            if h.velocity:
                at = Q(e.onset, score.tpq)
                yield Sign(at, "playback", f"velocity {places.at(part, e.staff, at, h.pitch.name)} {h.velocity}")


def writing(score: Score, ref: Score, skip: Collection[tuple[str, int]]) -> list[tuple[int, str, str, Sign]]:
    """The voices of bars whose notes sound the same and are written in another way, as `_uneven` gives signs: another voice or staff,
    other rests, or tied values. `skip` has the bars, by part and number, where the notes themselves differ."""
    def written(s: Score, events: list[Event], start: int) -> list[tuple]:
        return sorted((s.quarters(e.onset - start), e.staff, e.voice, s.quarters(e.duration), e.whole_bar, sorted((h.pitch.name, h.tie, h.tie_staff, h.tie_voice) for h in e.heads))
                      for e in events if not e.grace)

    def text(s: Score, p: Part, i: int) -> Counter:
        return Counter(f"{lane_text(s, p.id, *lane).rpartition('.')[2]} {places.bar(i)}: {plain_text(s, i, events, p.keyboard)}" for lane, events in lane_events(s, p, i))
    places, out = Places(score), []
    for place, (p, q) in enumerate(zip(score.parts, ref.parts), 1):
        for i, (mine, theirs) in enumerate(zip(score.bar_events(p.id), ref.bar_events(q.id))):
            if (p.id, score.bars[i].number) not in skip and written(score, mine, score.bars[i].start) != written(ref, theirs, ref.bars[i].start):
                here, there, at = text(score, p, i), text(ref, q, i), Q(score.bars[i].start, score.tpq)
                out += [(place, p.id, side, Sign(at, "writing", x)) for side, left in (("missing", there - here), ("extra", here - there)) for x in sorted(left.elements())]
    return out


def unlisted(score: Score, ref: Score, kinds: Collection[str]) -> list[str]:
    """In which ways two scores differ that were not asked for."""
    out = []
    if "notation" not in kinds:
        found = {sign.group for *_, sign in _uneven(score, ref, ("notation",)) if sign.group != "tempos" or "playback" not in kinds}
        if found := found | ({"texts of the score"} if score_texts(score, ref) else set()):
            out.append(f"notation: {', '.join(sorted(found))}")
    if "playback" not in kinds and any(sign.group != "tempos" for *_, sign in _uneven(score, ref, ("playback",))):
        out.append(PLAYBACK)
    if "graphics" not in kinds and any(_uneven(score, ref, ("graphics",))):
        out.append(GRAPHICS)
    return out
