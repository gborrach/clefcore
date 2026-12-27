"""cleftext, the bar text: `show` prints it and `write`/`append` read it.

    b12 | piano.R1: 1 E5 1/4 stacc; 2 D5+F5 1/8; 2+1/8 C5~ 1/8; 3 C5 1/4 | piano.L1: 1 C3 1/2.

Durations are in whole notes (1/4 = a quarter); beats are counted as printed, with an offset
in whole notes after "+". Internally every time is in quarters.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction

from ..score.drums import drum_name
from ..score.look import ORNAMENT_ACCIDENTALS, chosen, is_side, unseen
from ..score.kept import KEPT, facts, has_kept, home, items_of
from ..score.model import id_text, ordered_marks, MARKS, NOTEHEADS, NOTE_SPANS, WORD_LINES, WRITTEN_ON, Event, Score, sound_dict
from ..score.notation import nesting
from ..score.pitch import PITCH_PATTERN, Key, MusicError, Pitch, parse_pitch
from ..score.text import (COURTESY, GRACE_PREFIX, GRACE_TEXT, MARK_ALIASES, MARK_SHORT, _frac, bar_shift, decor_text, format_beat, fraction,
                          format_whole, parse_whole, tempo_mark)

Q = Fraction
_LANE = re.compile(r"^(?:([a-z][a-z0-9-]*)\.)?(R|L|[1-9])([1-4])$")
_TIE = r"(~(?:[RL1-9][1-4])?)?"
# after the pitch: ? a cautionary accidental (?? editorial, ! plain), /HEAD a notehead, ^N a finger, =N a velocity
_COURTESY = rf"(?:\?\??|!)?(?:/(?:{'|'.join(NOTEHEADS)}))?(?:\^[0-5])?(?:=\d{{1,3}})?_?"
_PITCHES = re.compile(rf"^{PITCH_PATTERN}" + _COURTESY + _TIE + rf"(?:\+{PITCH_PATTERN}"
                      + _COURTESY + _TIE + r")*$")
_DECOR = re.compile(r"^([^?!/^=~_]+)(\?\??|!)?(?:/([a-z-]+))?(?:\^([0-5]))?(?:=(\d{1,3}))?(_)?(.*)$")
_BEAT = re.compile(r"^(\d+)(?:\+(\d+/\d+|\d+))?$")
_ADDRESS = re.compile(
    r"^(?:(?P<prefix>[A-Za-z0-9.-]+)/)?b(?P<bar>\d+)(?:\.(?P<beat>\d+|end)(?:\+(?P<frac>\d+/\d+|\d+))?)?"
    rf"(?::(?P<pitch>{PITCH_PATTERN}))?(?:@(?P<id>[ner]\d+))?$")
_RANGE = re.compile(r"^(?:(?P<prefix>[A-Za-z0-9.-]+)/)?b(?P<a>\d+)(?:-b?(?P<b>\d+))?$")
_PLACE = r"\.(?:\d+|end)(?:\+(?:\d+/\d+|\d+))?"
_STRETCH = re.compile(rf"^(?P<prefix>[A-Za-z0-9.-]+/)?b(?P<a>\d+(?:{_PLACE})?)-b?(?P<b>\d+(?:{_PLACE})?)(?::(?P<pitch>{PITCH_PATTERN}))?$")


RESTS = ("r", "R", "s", "S")         # a rest and a rest for the whole bar, printed and not printed


@dataclass(frozen=True)
class Lane:
    part: str | None
    staff: int
    voice: int | None


@dataclass(frozen=True)
class Item:
    offset: Q | None                 # from the bar start, in quarters (None in append)
    pitches: tuple[tuple[Pitch, bool], ...]
    rest: bool
    whole_bar: bool
    grace: str
    duration: Q                      # sounding, in quarters
    display: Q | None
    marks: tuple[str, ...]
    decor: tuple[tuple[str, str, str, int, bool], ...] = ()   # per pitch: (courtesy, notehead, fingering, velocity, hidden)
    hidden: bool = False             # a rest that is not printed


@dataclass(frozen=True)
class Block:
    lane: Lane
    items: tuple[Item, ...]


@dataclass(frozen=True)
class Address:
    lane: Lane | None
    part: str | None
    bar: int
    beat: int | None
    frac: Q
    pitch: Pitch | None
    end: bool = False
    id: int = 0                      # of a grace note or its chord, which a position alone cannot name


# ---- small parsers --------------------------------------------------------------------------

def parse_staff(token: str) -> int:
    return {"R": 1, "L": 2}.get(token) or int(token)


def parse_lane(text: str) -> Lane:
    m = _LANE.match(text.strip())
    if not m:
        raise MusicError(f"bad voice name {text!r}: use [part.]STAFF VOICE, e.g. R1, L2, 11 or violin.11")
    return Lane(m.group(1), parse_staff(m.group(2)), int(m.group(3)))


def parse_prefix(text: str | None) -> tuple[str | None, int | None, int | None]:
    """'piano.L' -> part, staff, None; 'R1' -> None, 1, 1; 'violin' -> part only."""
    if not text:
        return None, None, None
    part, _, lane = text.partition(".") if "." in text else ("", "", text)
    m = re.fullmatch(r"(R|L|[1-9])([1-4])?", lane)
    if m and (part or not re.fullmatch(r"[a-z][a-z0-9-]*", lane)):
        return part or None, parse_staff(m.group(1)), int(m.group(2)) if m.group(2) else None
    if not part and re.fullmatch(r"[a-z][a-z0-9-]*", text):
        return text, None, None
    raise MusicError(f"bad prefix {text!r}: use part, part.STAFF, part.STAFFVOICE or STAFFVOICE")


def beat_offset(score: Score, index: int, beat: int, frac: Q) -> int:
    """The offset in ticks from the bar's start of beat BEAT+FRAC (FRAC in whole notes)."""
    unit = score.meter_at(index).beat
    offset = score.ticks((beat - 1) * unit + frac * 4) - bar_shift(score, index)
    if beat < 1 or not 0 <= offset < score.bars[index].length:
        raise MusicError(f"beat {beat}{'+' + _frac(frac) if frac else ''} is outside bar {score.bars[index].number}")
    return offset


# ---- items and blocks -----------------------------------------------------------------------

def unknown_mark(name: str) -> str:
    return f"unknown mark {name!r}: use {', '.join(dict.fromkeys(MARK_SHORT.get(m, m) for m in MARKS))}"


def parse_item(text: str, with_beat: bool) -> tuple[tuple[int, Q] | None, Item]:
    tokens = text.split()
    beat = None
    if with_beat:
        if not tokens or not _BEAT.match(tokens[0]):
            raise MusicError(f"item {text!r} needs a beat first, e.g. `1 C4 1/4` or `2+1/8 r 1/8`")
        m = _BEAT.match(tokens.pop(0))
        beat = (int(m.group(1)), fraction(m.group(2)) if m.group(2) else Q(0))
    elif len(tokens) > 2 and _BEAT.match(tokens[0]):
        raise MusicError(f"item {text!r} starts with a beat, which `append` does not take: "
                         f"write `{' '.join(tokens[1:])}`")
    if len(tokens) < 2:
        raise MusicError(f"item {text!r} needs a content and a length, e.g. `C4 1/4`, `r 1/8` or `D4+F4 1/2`")
    content, length, marks = tokens[0], tokens[1], tokens[2:]
    try:
        marks_t = ordered_marks(MARK_ALIASES[m] for m in marks)
    except KeyError as exc:
        raise MusicError(unknown_mark(exc.args[0])) from None
    grace = ""
    if content in RESTS:
        rest, whole = True, content in "RS"
        pitches: tuple = ()
        decor = ()
    else:
        rest = whole = False
        if not _PITCHES.match(content) and content[:1] in GRACE_PREFIX and _PITCHES.match(content[1:]):
            grace = GRACE_PREFIX[content[0]]
            content = content[1:]
        if not _PITCHES.match(content):
            raise MusicError(f"bad notes {content!r}: use pitches joined by + (e.g. C4, D5+F5, Bb3~), percussion sounds such as snare+hihat (`clefcore guide kit` lists them), r or R (s or S: a rest that is not printed)")
        heads = sorted((_decorated(p) for p in content.split("+")), key=lambda x: x[0][0].midi)
        pitches = tuple(h for h, _ in heads)
        decor = tuple(c for _, c in heads) if any(any(c) for _, c in heads) else ()
    if grace:
        display = Q(1, 2) if length == "0" else parse_whole(length)
        duration = Q(0)
    else:
        if length == "0":
            raise MusicError(f"only grace notes (g or G before the pitch) have length 0: {text!r}")
        display, duration = None, parse_whole(length)
    return beat, Item(None, pitches, rest, whole, grace, duration, display, marks_t, decor, rest and content in "sS")


def _decorated(text: str) -> tuple:
    """'C#5?/diamond^2=100~' -> ((C#5, True), ('cautionary', 'diamond', '2', 100, False)); a _ hides the note."""
    m = _DECOR.match(text)
    courtesy = COURTESY[m.group(2) or ""]
    velocity = int(m.group(5) or 0)
    if m.group(5) and not 1 <= velocity <= 127:
        raise MusicError(f"velocity {velocity} in {text!r}: use 1 to 127")
    return _head(m.group(1) + m.group(7)), (courtesy, m.group(3) or "", m.group(4) or "", velocity, bool(m.group(6)))


def _head(text: str) -> tuple:
    """'C5' -> (C5, False); 'C5~' -> (C5, True); 'C5~12' -> (C5, (1, 2)): a tie into staff 1, voice 2."""
    pitch, tilde, lane = text.partition("~")
    if not tilde:
        return parse_pitch(pitch), False
    return parse_pitch(pitch), (parse_staff(lane[0]), int(lane[1])) if lane else True


def split_items(text: str) -> list[str]:
    return [t.strip() for t in text.split(";") if t.strip()]


def parse_line(text: str) -> tuple[int, list[tuple[Lane, list[tuple[tuple[int, Q] | None, Item]]]]]:
    """One bar line: 'b5 | R1: ... | L1: ...' (the bars after the first may also omit '|')."""
    m = re.match(r"^\s*b(\d+)\s*(.*)$", text)
    if not m and (voice := re.match(r"\s*(\S+)\s+b\d+\s*:", text)):
        raise MusicError(f"{voice[1]!r} is not a voice; name the staff and the voice, such as R1, L2 or 11, after the part if there are several: violin.11")
    if not m:
        raise MusicError(f"a bar line starts with its number, e.g. `b5 | R1: 1 C5 1/4; ...`: {text[:40]!r}")
    blocks = []
    for chunk in m.group(2).split("|"):
        chunk = chunk.strip()
        if not chunk:
            continue
        lane_text, sep, items = chunk.partition(":")
        if not sep:
            raise MusicError(f"block {chunk[:30]!r} needs a voice and a colon, e.g. `R1: 1 C5 1/4`")
        lane = parse_lane(lane_text)
        blocks.append((lane, [parse_item(t, True) for t in split_items(items)]))
    if not blocks:
        raise MusicError(f"bar line b{m.group(1)} has no blocks")
    return int(m.group(1)), blocks


def parse_address(text: str) -> Address:
    m = _ADDRESS.match(text.strip())
    if not m:
        raise MusicError(f"bad address {text!r}: use e.g. b12, b12.3, b12.3+1/16:E4, piano.L/b4.1, R2/b3.2:C4")
    part, staff, voice = parse_prefix(m.group("prefix"))
    lane = Lane(part, staff, voice) if staff else None
    beat = m.group("beat")
    return Address(lane, part, int(m.group("bar")), int(beat) if beat and beat != "end" else None,
                   fraction(m.group("frac")) if m.group("frac") else Q(0),
                   parse_pitch(m.group("pitch")) if m.group("pitch") else None, beat == "end",
                   int(m.group("id")[1:]) if m.group("id") else 0)


def parse_range(text: str) -> tuple[str | None, int | None, int | None, int, int]:
    m = _RANGE.match(text.strip())
    if not m:
        raise MusicError(f"bad bar range {text!r}: use e.g. b5, b5-b8, violin/b1-b4")
    part, staff, voice = parse_prefix(m.group("prefix"))
    a = int(m.group("a"))
    b = int(m.group("b")) if m.group("b") else a
    if b < a:
        raise MusicError(f"bad bar range {text!r}: the end comes before the start")
    return part, staff, voice, a, b


def parse_stretch(text: str) -> tuple[Address, Address] | None:
    """The first and the last place of `R1/b1-b4`, `R1/b1.3-b2.2` or `b1-b4:F#5`; None when it is not a stretch of music.
    An end without a beat is the end of its bar, and both have the voice and the pitch."""
    m = _STRETCH.match(text.strip())
    if not m:
        return None
    prefix, pitch = m.group("prefix") or "", f":{m.group('pitch')}" if m.group("pitch") else ""
    return parse_address(f"{prefix}b{m.group('a')}{pitch}"), parse_address(f"{prefix}b{m.group('b')}{pitch}")


def parse_ranges(score: Score, text: str) -> list[tuple[int, int]]:
    """'b4, b6-b8, b9' -> [(4, 4), (6, 9)]: the bars asked for, in order, each once."""
    wanted: set[int] = set()
    for word in re.split(r"[,\s]+", text.strip(", ")):
        _, _, _, a, b = parse_range(word)
        wanted |= set(range(score.bar_index(a), score.bar_index(b) + 1))
    runs: list[list[int]] = []
    for i in sorted(wanted):
        if runs and runs[-1][1] == i - 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return [(score.bars[a].number, score.bars[b].number) for a, b in runs]


# ---- formatting -----------------------------------------------------------------------------

def lane_text(score: Score, pid: str, staff: int, voice: int) -> str:
    part = score.part(pid)
    s = ("R" if staff == 1 else "L") if part.keyboard else str(staff)
    prefix = f"{pid}." if len(score.parts) > 1 else ""
    return f"{prefix}{s}{voice}"


def tie_text(e: Event, h, keyboard: bool) -> str:
    """'~' for a tie in the same voice; '~12' or '~L1' for a tie into another staff or voice."""
    if not h.tie:
        return ""
    if not (h.tie_staff or h.tie_voice):
        return "~"
    staff, voice = h.tie_lane(e)
    return "~" + (("R" if staff == 1 else "L") if keyboard else str(staff)) + str(voice)


def event_text(score: Score, e: Event, ids: bool = False, keyboard: bool = False) -> tuple[str, str, list[str]]:
    """The notes, the length and the marks of an event."""
    if e.is_rest:
        content = RESTS[2 * e.hidden + e.whole_bar]
    else:
        heads = []
        for h in e.heads:
            t = h.pitch.name + decor_text(h) + "_" * unseen(h) + tie_text(e, h, keyboard)
            heads.append(f"{t}@{id_text('n', h.id)}" if ids else t)
        content = GRACE_TEXT.get(e.grace, "") + "+".join(heads)
    length = format_whole(score.quarters(e.display if e.grace else e.duration))
    return content, length, [MARK_SHORT.get(m, m) for m in e.marks]


def format_event(score: Score, index: int, e: Event, ids: bool = False, keyboard: bool = False) -> str:
    content, length, marks = event_text(score, e, ids, keyboard)
    return " ".join([format_beat(score, index, e.onset - score.bars[index].start), content, length, *marks])


def lane_events(score: Score, p, index: int, concert: bool = False) -> list[tuple[tuple[int, int], list[Event]]]:
    """The voices of a part in a bar, (staff, voice) with their events; with concert=True at sounding pitch."""
    from dataclasses import replace
    lanes: dict[tuple[int, int], list[Event]] = {}
    for e in score.bar_events(p.id)[index]:
        lanes.setdefault((e.staff, e.voice), []).append(e)
    steps, semis = p.transposition_at(score.bars[index].start) if concert else (0, 0)
    if (steps, semis) != (0, 0):
        lanes = {lane: [replace(e, heads=tuple(replace(h, pitch=h.pitch.transpose(steps, semis)) for h in e.heads)) for e in evs]
                 for lane, evs in lanes.items()}
    return sorted(lanes.items())


def show(score: Score, first: int | None = None, last: int | None = None, part: str | None = None,
         ids: bool = False, concert: bool = False) -> str:
    """Bars as cleftext. With concert=True, pitches are shown as they sound (for reading only: `write`
    takes written pitch)."""
    lines = []
    for index, bar in enumerate(score.bars):
        if (first is not None and bar.number < first) or (last is not None and bar.number > last):
            continue
        blocks = []
        for p in score.parts:
            if part and p.id != part:
                continue
            for (staff, voice), evs in lane_events(score, p, index, concert):
                items = "; ".join(format_event(score, index, e, ids, p.keyboard) for e in evs)
                blocks.append(f"{lane_text(score, p.id, staff, voice)}: {items}")
        lines.append(f"b{bar.number} | " + " | ".join(blocks) if blocks else f"b{bar.number}")
    return "\n".join(lines)


def _bare(text: str) -> str:
    """An address without its part or lane prefix (fractions such as b1.2+1/16 keep their slash)."""
    return text[text.index("/b") + 1:] if "/b" in text else text


def address_text(score: Score, pid: str, staff: int, pos: int, voice: int | None = None, pitch: str = "") -> str:
    index = score.bar_of(pos)
    if pos == score.bars[index].end:
        return f"{_prefix(score, pid, staff, voice)}b{score.bars[index].number}.end"
    beat = format_beat(score, index, pos - score.bars[index].start)
    return f"{_prefix(score, pid, staff, voice)}b{score.bars[index].number}.{beat}" + (f":{pitch}" if pitch else "")


def kept_address(score: Score, x) -> str:
    """The address of a kept element (score.kept.Item); at the end of a bar, b2.end and not the start of the next one."""
    staff, voice = x.lane or (x.direction.staff, None)
    if x.direction is not None and home(x.direction) < x.at and score.bars[k := score.bar_of(x.at - 1)].end == x.at:
        return f"{_prefix(score, x.part, staff, None)}b{score.bars[k].number}.end"
    return address_text(score, x.part, staff, x.at, voice)


def _prefix(score: Score, pid: str, staff: int, voice: int | None) -> str:
    part = score.part(pid)
    s = ("R" if staff == 1 else "L") if part.keyboard else str(staff)
    lane = s + (str(voice) if voice else "")
    if len(score.parts) == 1:
        return f"{lane}/" if (part.staves > 1 or voice) else ""
    return f"{pid}.{lane}/"


def show_settings(score: Score) -> str:
    """What `show` and `show_marks` leave out: texts of the score, bar lines, meters, keys, tempos, rehearsal marks,
    clefs, instruments, sounds and choices about the look. As `clefcore edit` commands where one writes them, otherwise
    as comments. With the other two, a line changes whenever the music or its look does."""
    def bar(index: int) -> str:
        return f"b{score.bars[index].number}"
    lines = [f"meta {name} {_quote(value)}" for name, value in score.meta] + ["concert-pitch on"] * score.concert
    lines += [f"barline b{b.number} {b.barline}" for b in score.bars if b.barline != "regular"]
    lines += [f"meter {bar(i)} {m.command}" for i, m in score.meters] + [f"key {bar(i)} {k.command}" for i, k in score.keys]
    lines += [f"bar b{b.number} length {format_whole(score.quarters(b.length))}" for i, b in enumerate(score.bars)
              if not (m := score.meter_at(i)).free and b.length != score.ticks(m.length)]
    lines += ["# parts: " + ", ".join(p.id for p in score.parts)] if len(score.parts) > 1 else []
    lines += [f"rehearsal {bar(i)} {_quote(text)}" for i, text in score.rehearsal]
    for t in score.tempos:
        lines.append(f"tempo {_bare(address_text(score, score.parts[0].id, 1, t.at))} {tempo_mark(t)}"
                     + (f" {_quote(t.text)}" if t.text else "") + (f" --shown {_quote(t.shown)}" if t.shown else "") + (" --hidden" if t.playback_only else ""))
    for p in score.parts:
        lines.append(f"# part {p.id} {_quote(p.name)} {_quote(p.abbreviation)} {p.instrument}, staves: {p.staves}")
        lines += [f"clef {address_text(score, p.id, staff, at)} {clef}" for at, staff, clef in p.clefs]
        lines += [f"change instrument {p.id}/{bar(score.bar_of(at))} {name}" for at, name in p.changes]
        lines += [f"# bar repeat {p.id}/{bar(i)}, bars: {n}" for i, n in p.repeats]
        lines += [f"key {p.id}/{bar(i)} {k.command if k else 'off'}" for i, k in p.keys]
        for at, (steps, semitones) in p.transpositions:
            lines.append(f"# transposition {p.id}/{bar(score.bar_of(at))}, steps: {steps}, semitones: {semitones}")
        for at, sound in p.sounds:
            lines.append(f"sound {p.id}/{bar(score.bar_of(at))} " + (" ".join(f"{k} {v}" for k, v in sound_dict(sound).items()) or "auto"))
        lines += [f"kit {p.id} {drum_name(key)} {place} {head or 'normal'}" for key, place, head in p.kit]
        lines += [f"staff-lines {p.id} {p.lines}"] if p.lines else []
        lines += [f"written-key {p.id} {Key(x).name}" for x in p.written_keys]
        for e in p.events:
            for name, value in e.look:
                if name in ORNAMENT_ACCIDENTALS:
                    continue
                at = address_text(score, p.id, e.staff, e.onset, e.voice)
                lines.append(f"place {at} {name} {value}" if is_side(name) else f"{name} {at} {value}")
            for h in e.heads:
                at = address_text(score, p.id, e.staff, e.onset, e.voice, h.pitch.name) if h.look else ""
                lines += [f"place {at} {name} {value}" if is_side(name) else f"{name} {at} {value}" for name, value in h.look]
        for x, at, kind in [*((d, d.at, d.kind) for d in p.directions), *((s, s.start, s.kind) for s in p.spans)]:
            lines += [f"{'place' if name == 'placement' else name} {'dyn' if kind in ('dynamic', 'other-dynamics') else kind} {address_text(score, p.id, x.staff, at)} {_quote(value.strip()) if name == 'spelling' else value}" for name, value in x.look]
    return "\n".join(lines)


def _quote(text: str) -> str:
    return '"' + text.replace('\\', '\\\\').replace('"', '\\"') + '"'


def _lyric_lines(score: Score, p, start: int, end: int) -> list[str]:
    from .edit import lyric_notes
    lines = []
    lanes = sorted({(e.staff, e.voice) for e in p.events if e.lyrics})
    for staff, voice in lanes:
        notes = [e for e in lyric_notes(p, staff, voice) if start <= e.onset < end]
        verses = sorted({x.verse for e in notes for x in e.lyrics})
        for verse in verses:
            head, tokens, pending, extend = None, [], [], False
            for e in notes:
                lyr = next((x for x in e.lyrics if x.verse == verse), None)
                if lyr:
                    head = head or e
                    tokens += pending + [lyr.text + ("-" if lyr.syllabic in ("begin", "middle") else "")]
                    pending, extend = [], lyr.extend
                elif head is not None:
                    pending.append("_" if extend else "*")
            if pending and extend:
                # the model keeps that the last syllable is extended, not over how many notes:
                # one _ says it, where the remaining notes of the voice could be hundreds
                tokens.append("_")
            verse_opt = f" --verse {verse}" if verse > 1 else ""
            lines.append(f"lyrics {address_text(score, p.id, staff, head.onset, voice)} "
                         f"{_quote(' '.join(tokens))}{verse_opt}")
    return lines


def show_marks(score: Score, part: str | None = None, first: int | None = None, last: int | None = None) -> str:
    """Dynamics, text, hairpins, slurs, pedal, lyrics, part groups, repeats, voltas, jumps and
    movements, as `clefcore edit` commands. With bar numbers, those that stand or sound in the bars, without the part groups."""
    lines = []
    a = score.bar_index(first) if first is not None else 0
    z = score.bar_index(last) if last is not None else len(score.bars) - 1
    low, high = (score.bars[a].start, score.bars[z].end + (z == len(score.bars) - 1)) if first is not None or last is not None else (-1, float("inf"))
    if not part:
        for g in score.groups if high == float("inf") else ():
            lines.append(f"group {g.first} {g.last} {g.symbol}" + (f" {_quote(g.name)}" if g.name else "") + (f" --short {_quote(g.short)}" if g.short else "")
                         + ("" if g.barline else " --no-barline"))
        starts = [i for i, b in enumerate(score.bars) if b.repeat_start]
        for i, b in enumerate(score.bars):
            opens = max((k for k in starts if k <= i), default=0)
            if b.repeat_end and opens <= z and i >= a:
                times = f" {b.repeat_end}" if b.repeat_end != 2 else ""
                lines.append(f"repeat b{score.bars[opens].number}-b{b.number}{times}")
        for v in (v for v in score.voltas if v.first <= z and v.last >= a):
            span = f"b{score.bars[v.first].number}" + (f"-b{score.bars[v.last].number}" if v.last != v.first else "")
            lines.append(f"volta {span} {','.join(map(str, v.numbers))}" + (" --open" if v.open_end else "")
                         + (f" --text {_quote(v.text)}" if v.text else ""))
        for j in (j for j in score.jumps if a <= j.bar <= z):
            lines.append(f"jump b{score.bars[j.bar].number} {j.kind}" + (f" {_quote(j.name)}" if j.name else ""))
        for m in (m for m in score.movements if a <= m.first <= z):
            lines.append(f"movement b{score.bars[m.first].number} {_quote(m.title)}")
        lines += [f"bar b{b.number} count off" for b in score.bars[a:z + 1] if not b.counted]
        for b in score.bars[a:z + 1]:
            if b.system_break:
                lines.append(f"bar b{b.number} system-break on")
            if b.page_break:
                lines.append(f"bar b{b.number} page-break on")
    for p in score.parts:
        if part and p.id != part:
            continue
        for x in (x for x in items_of(p) if low <= x.at < high) if has_kept(p) else ():       # a comment, since no command writes them
            lines.append(f"# kept {kept_address(score, x)} {facts(x.value).name}")
        for d in p.directions:
            if d.kind == KEPT or not low <= d.at < high:
                continue
            verb = {"dynamic": "dyn", "other-dynamics": "dyn", "chord": "chord symbol",
                    "figured-bass": "figured-bass"}.get(d.kind, "text")
            value = d.value if d.kind in ("dynamic", "chord", "figured-bass") else _quote(d.value)
            if d.kind == "other-dynamics":
                value = "--text " + value
            if d.velocity:
                value += f" --velocity {d.velocity}" if d.kind == "other-dynamics" else f"={d.velocity}"
            lines.append(f"{verb} {address_text(score, p.id, d.staff, d.at)} {value}")
        events = [e for e in p.events if low <= e.onset < high]
        for e in events if any(e.look for e in events) else ():
            for mark in e.marks:              # the accidentals of an ornament: above, below, or one of them with its side
                given = [(side, value) for side, names in ORNAMENT_ACCIDENTALS.items() if (value := chosen(e.look, side))
                         and mark == next((m for m in e.marks if m in names), "")] if e.look else []
                if given:
                    tail = " ".join(v for _, v in given) + (f" {given[0][0][11:]}" if len(given) == 1 and "turn" in mark else "")
                    lines.append(f"ornament {address_text(score, p.id, e.staff, e.onset, e.voice)} {mark} {tail}")
        for e in events:
            for h in e.heads:
                if h.tie_stop:
                    lines.append(f"tie {address_text(score, p.id, e.staff, e.onset, e.voice, h.pitch.name)} from-before")
        for s in sorted((s for s in p.spans if s.start < high and (s.end > low or s.end == low and (s.kind in NOTE_SPANS or s.start == low))), key=lambda x: (x.start, x.staff, x.kind, x.end)):
            voice = s.voice if s.kind in ("slur", "gliss", "slide", "trill", "tremolo", "beam") else None
            end = address_text(score, p.id, s.end_lane[0], s.end, s.end_lane[1]) if s.end_staff or s.end_voice \
                else _bare(address_text(score, p.id, s.staff, s.end, voice))
            verb, tail = ("ottava", f" {s.kind}") if s.kind in ("8va", "8vb", "15ma", "15mb") else (s.kind, "")
            if s.kind == "tremolo":
                tail = f" {s.text or '3'}"        # a two-note tremolo keeps its stroke count
            if s.kind in (*WORD_LINES, *WRITTEN_ON) and s.text:
                tail = " " + _quote(s.text)
            if verb == "ottava":                  # named by its last note: the line ends where that note ends
                last = max((e.onset for e in p.events if e.staff == s.staff and s.start <= e.onset < s.end
                            and e.heads and not e.grace), default=s.start)
                end = _bare(address_text(score, p.id, s.staff, last))
            lines.append(f"{verb} {address_text(score, p.id, s.staff, s.start, voice)} {end}{tail}"
                         + (" from-grace" if s.from_grace else "") + (" to-grace" if s.to_grace else ""))
        lanes: dict = {}
        for t in p.tuplets:
            lanes.setdefault((t.staff, t.voice), []).append(t)
        parents = {}
        for ts in lanes.values():
            parents.update(nesting(ts)[0])

        def group(t, first_full):
            last = max((e for e in p.lane(t.staff, t.voice) if not e.grace
                        and t.start <= e.onset < t.end), key=lambda e: e.onset, default=None)
            if last is None:
                return None
            first = address_text(score, p.id, t.staff, t.start, t.voice)
            return (f"{t.actual}:{t.normal} {first if first_full else _bare(first)} "
                    f"{_bare(address_text(score, p.id, t.staff, last.onset, t.voice))}")

        def chain_parts(x, full, acc):
            """x and, depth first, each tuplet nested inside it, however deep."""
            acc.append(group(x, full))
            for c in p.tuplets:
                if parents.get(c.id) is x:
                    chain_parts(c, False, acc)
            return acc
        for t in p.tuplets:
            if parents.get(t.id) is not None or not (t.start < high and t.end > low):
                continue                       # written with its outer tuplet
            parts = chain_parts(t, True, [])
            if parts[0] is not None:
                lines.append("tuplet " + " ".join(x for x in parts if x is not None))
        lines += _lyric_lines(score, p, low, high)
    return "\n".join(lines)
