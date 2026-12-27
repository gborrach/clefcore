"""Every kind of element that a score holds, under one name for `find` and `remove`.

`elements` lists them in score order. Each says its kind, what it is, and where: `remove KIND ADDRESS` takes the
kind and the address as they are, or the id in place of the address. A test goes through the model, so that a new
field of a score cannot be left out of the table.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Iterator

from ..score.drums import drum_name
from ..score.kept import KEPT, facts, items_of, without
from ..score.look import ORNAMENT_ACCIDENTALS, head_look, is_side
from ..score.model import (AUTOMATIC, MARKS, META_FIELDS, OCTAVE_LINES, SPAN_KINDS, Score, event_id, id_text)
from ..score.pitch import Key, MusicError
from .cleftext import MARK_ALIASES, _bare, address_text, format_whole, kept_address, parse_address, parse_range, tempo_mark

FAMILIES = ("fermata", "breath", "caesura", "arpeggio", "tremolo")    # marks with several shapes under one name


def _family(mark: str) -> str:
    plain = mark.rstrip("1234").split("-")[0]
    return plain if plain in FAMILIES else mark


MARK_KINDS = tuple(dict.fromkeys(_family(m) for m in MARKS))
LOOKS = ("color", "hidden", "stem", "place", "line", "bracket", "font", "frame", "point", "position", "size", "cross-staff", "tuplet-number", "tuplet-note", "ornament-accidental", "spelling")

# kind: what it is
KINDS: dict[str, str] = {
    "note": "a note, also of a chord", "rest": "a rest", "grace": "a grace note", "voice": "a second, third or fourth voice in a bar",
    "tie": "a tie to the next note", "fingering": "a finger number", "notehead": "a note head of another shape",
    "velocity": "how loud one note is played", "courtesy": "an accidental shown although not needed",
    "lyric": "a syllable",
    **{m: ("lets the note ring" if m == "lv" else "a small note" if m == "cue" else f"{'an' if m[0] in 'aeiou' else 'a'} {m} sign")
       for m in MARK_KINDS},
    "dyn": "a dynamic, as a sign or in words", "text": "words", "expression": "words of expression from a file",
    "chord": "a chord symbol", "figured-bass": "figures", KEPT: "an element kept from a file",
    **{k: {"slur": "a slur", "cresc": "a crescendo, as a hairpin or in words", "dim": "a diminuendo, as a hairpin or in words",
           "dashes": "words that a dashed line follows", "pedal": "a pedal line",
           "gliss": "a glissando", "slide": "a slide", "beam": "a beam chosen by hand", "trill": "a trill sign or line",
           "tremolo": "a tremolo of one or two notes"}.get(k, f"an {k} line" if k in OCTAVE_LINES else f"a {k}. line")
       for k in SPAN_KINDS},
    "tuplet": "a tuplet written with its ratio",
    "color": "a colour", "hidden": "a note that is played and not printed", "stem": "a stem direction", "place": "a side chosen for a sign", "line": "a dashed, dotted or other line",
    "bracket": "a tuplet bracket shown or hidden", "tuplet-number": "a tuplet number hidden, or shown as a ratio",
    "tuplet-note": "a note value shown with a tuplet number", "font": "words in bold or italic", "frame": "a frame around words",
    "ornament-accidental": "the accidental of the note that an ornament adds", "spelling": "how a chord symbol is spelled after its root", "point": "a marcato that points down", "size": "a small note that is played",
    "cross-staff": "a note drawn on the other staff",
    "bar": "a bar", "meter": "a meter", "key": "a key, of the score or of one part", "clef": "a clef", "tempo": "a tempo mark",
    "barline": "a bar line other than the regular one", "repeat": "repeat signs", "volta": "an ending",
    "jump": "a segno, a coda, Fine, D.C. and the others", "rehearsal": "a rehearsal mark", "movement": "a movement heading",
    "system-break": "a new system", "page-break": "a new page", "uncounted": "a bar left out of the bar numbers",
    "measure-repeat": "a sign that repeats the bars before it",
    "instrument": "a part, or a change of its instrument", "transposition": "a transposition set by hand",
    "sound": "a program, volume or pan set by hand", "group": "a bracket or brace over parts",
    "kit": "where a percussion sound of a part is written, and its note head", "staff-lines": "staves with another number of lines",
    "concert-pitch": "a score that is drawn as it sounds",
    "written-key": "the keys a part is written in where two sound alike",
    "position": "a place on the staff chosen for one percussion note, or for a rest",
    **dict.fromkeys(META_FIELDS, "a text of the title page or about the work"),
}
ALIASES = {"glissando": "gliss", "dynamic": "dyn", "dynamics": "dyn", "other-dynamics": "dyn", "colour": "color", "let-ring": "lv", "lyrics": "lyric"}


@dataclass(frozen=True, slots=True)
class Element:
    kind: str                        # one of KINDS
    address: str                     # what `remove KIND` and the commands of the kind take
    value: str
    id: str = ""                     # its own id, or that of the note, sign or line it belongs to
    part: str = ""                   # "": of the whole score
    at: int | None = None            # ticks; None: it has no place in time
    staff: int = 0
    voice: int = 0
    verse: int = 0                   # of a syllable


def kind_of(name: str) -> tuple[str, str]:
    """(kind, exact mark or "") for a name as the user writes it, e.g. `stacc` or `fermata-short`."""
    name = ALIASES.get(name, name)
    if name in KINDS:
        return name, ""
    if name in MARK_ALIASES:
        mark = MARK_ALIASES[name]
        return _family(mark), mark if mark not in MARK_KINDS else ""
    raise MusicError(f"unknown kind {name!r}: use {', '.join(KINDS)}")


def elements(score: Score, part: str = "", within: tuple[int, int] | None = None) -> list[Element]:
    """The elements of a score: those with no place in time, then the others in order. With `part`, the elements of the other
    parts are left out. With `within` (the ticks where whole bars start and end, both included), so are the notes, signs and
    lines of the parts outside it; the few elements of other kinds are always there."""
    out = [Element(name, "", value) for name, value in score.meta if name in KINDS]
    out += [Element("group", g.first, f"{g.symbol} to {g.last}" + (f" {g.name}" if g.name else "")) for g in score.groups]
    out += [Element("concert-pitch", "", "on")] * score.concert
    out += list(_of_score(score))
    for p in score.parts:
        if not part or p.id == part:
            out += list(_of_part(score, p, within))
    return sorted(out, key=lambda x: (-1 if x.at is None else x.at))


def _of_score(score: Score) -> Iterator[Element]:
    bars = score.bars
    name = lambda i: f"b{bars[i].number}"  # noqa: E731
    row = lambda kind, i, value, last=None: Element(  # noqa: E731
        kind, name(i) + (f"-{name(last)}" if last not in (None, i) else ""), value, at=bars[i].start)
    opened = None
    for i, b in enumerate(bars):
        yield row("bar", i, format_whole(score.quarters(b.length)))
        if b.barline != "regular":
            yield row("barline", i, b.barline)
        if b.system_break:
            yield row("system-break", i, "on")
        if b.page_break:
            yield row("page-break", i, "on")
        if not b.counted:
            yield row("uncounted", i, "on")
        if b.repeat_start:
            if opened is not None:
                yield row("repeat", opened, "start")
            opened = i
        if b.repeat_end:
            yield row("repeat", i if opened is None else opened, f"{b.repeat_end} times" + (", no start sign" if opened is None else ""), i)
            opened = None
    if opened is not None:
        yield row("repeat", opened, "start")
    yield from (row("meter", i, m.text + (" hidden" if m.hidden else "")) for i, m in score.meters)
    yield from (row("key", i, k.name + (" hidden" if k.hidden else "")) for i, k in score.keys)
    yield from (row("rehearsal", i, text) for i, text in score.rehearsal)
    yield from (row("volta", v.first, f"{','.join(map(str, v.numbers))} {v.text}".rstrip(), v.last) for v in score.voltas)
    yield from (row("jump", j.bar, f"{j.kind} {j.name}".rstrip()) for j in score.jumps)
    yield from (row("movement", m.first, m.title) for m in score.movements)
    for t in score.tempos:
        yield Element("tempo", _bare(address_text(score, score.parts[0].id, 1, t.at)),
                      f"{tempo_mark(t, ' per ')} {t.text}".rstrip() + (f", printed {t.shown}" if t.shown else ", not printed" if t.playback_only else ""), at=t.at)


def _of_part(score: Score, p, within: tuple[int, int] | None = None) -> Iterator[Element]:
    bars = score.bars
    first, last = within or (0, score.end)
    near = lambda rows, at: rows if within is None else [x for x in rows if first <= at(x) <= last]  # noqa: E731
    bar = lambda at: f"{p.id}/b{bars[score.bar_of(at)].number}"  # noqa: E731
    at_note = lambda e, pitch="": address_text(score, p.id, e.staff, e.onset, e.voice, pitch)  # noqa: E731
    at_staff = lambda staff, at: address_text(score, p.id, staff, at)  # noqa: E731
    yield Element("instrument", p.id, p.instrument, part=p.id, at=0)
    yield from (Element("instrument", bar(at), name, part=p.id, at=at) for at, name in p.changes)
    yield from (Element("clef", at_staff(staff, at), clef, part=p.id, at=at, staff=staff) for at, staff, clef in p.clefs)
    yield from (Element("key", f"{p.id}/b{bars[i].number}", k.name if k else "as the score", part=p.id, at=bars[i].start)
                for i, k in p.keys)
    yield from (Element("transposition", bar(at) if at else p.id, f"{semis:+d} semitones", part=p.id, at=at)
                for at, (_, semis) in p.transpositions)
    for at, s in p.sounds:
        said = " ".join(f"{n} {v}" for n, v in (("program", s.program or None), ("volume", s.volume), ("pan", s.pan)) if v is not None)
        yield Element("sound", bar(at) if at else p.id, said or "auto", part=p.id, at=at)
    yield from (Element("kit", f"{p.id} {drum_name(key)}", f"{place} {head}".rstrip(), part=p.id, at=0) for key, place, head in p.kit)
    if p.lines:
        yield Element("staff-lines", p.id, str(p.lines), part=p.id, at=0)
    if p.written_keys:
        yield Element("written-key", p.id, ", ".join(Key(x).name for x in p.written_keys), part=p.id, at=0)
    yield from (Element("measure-repeat", f"{p.id}/b{bars[i].number}", f"{n} bar{'s' if n > 1 else ''}", part=p.id, at=bars[i].start)
                for i, n in p.repeats)
    voices = set()
    for e in near(p.events, lambda e: e.onset):
        eid, where = event_id(e), dict(part=p.id, at=e.onset, staff=e.staff, voice=e.voice)
        length = format_whole(score.quarters(e.display if e.grace else e.duration))
        index = score.bar_of(e.onset)
        if e.voice > 1 and (index, e.staff, e.voice) not in voices:
            voices.add((index, e.staff, e.voice))
            lane = at_note(e).rpartition("/b")[0]
            yield Element("voice", f"{lane}/b{bars[index].number}", str(e.voice), part=p.id, at=bars[index].start, staff=e.staff, voice=e.voice)
        if e.is_rest:
            yield Element("rest", at_note(e), ("hidden " if e.hidden else "") + length, eid, **where)
        for h in e.heads:
            address, nid = at_note(e, h.pitch.name), id_text("n", h.id)
            yield Element("grace" if e.grace else "note", address, f"{h.pitch.name} {length}" + (f" {e.grace}" if e.grace else ""), nid, **where)
            if h.tie:
                yield Element("tie", address, f"{h.pitch.name}", nid, **where)
            if h.tie_stop:
                yield Element("tie", address, f"{h.pitch.name} from before", nid, **where)
            for kind, value in (("fingering", h.fingering), ("notehead", h.notehead), ("velocity", str(h.velocity or "")),
                                ("courtesy", h.courtesy), *(("place", f"{k} {v}") if is_side(k) else (k, v) for k, v in head_look(h))):
                if value:
                    yield Element(kind, address, value, nid, **where)
        for mark in e.marks:
            yield Element(_family(mark), at_note(e), mark, eid, **where)
        for x in e.lyrics:
            yield Element("lyric", at_note(e), x.text + ("-" if x.syllabic in ("begin", "middle") else ""), eid, verse=x.verse, **where)
        if given := [f"{value} {name[11:]}" for name, value in e.look if name in ORNAMENT_ACCIDENTALS]:
            yield Element("ornament-accidental", at_note(e), ", ".join(given), eid, **where)
        for name, value in e.look:
            if name in ORNAMENT_ACCIDENTALS:
                continue
            yield Element("place" if is_side(name) else name, at_note(e), f"{name} {value}" if is_side(name) else value, eid, **where)
    for d in near(p.directions, lambda d: d.at):
        if d.kind != KEPT:
            kind = "dyn" if d.kind in ("dynamic", "other-dynamics") else d.kind
            value = d.value + (f"={d.velocity}" if d.velocity else "")
            address = at_staff(d.staff, d.at)
            yield Element(kind, address, value, id_text("d", d.id), part=p.id, at=d.at, staff=d.staff)
            yield from _looks(d, kind, address, id_text("d", d.id), p.id, d.at, d.staff)
    for s in near(p.spans, lambda s: s.start):
        address = address_text(score, p.id, s.staff, s.start, s.voice or None)
        end = _bare(address_text(score, p.id, s.end_lane[0], s.end))
        yield Element(s.kind, address, f"to {end}" + (f" {s.text}" if s.text else ""), id_text("s", s.id), part=p.id, at=s.start,
                      staff=s.staff, voice=s.voice)
        yield from _looks(s, s.kind, address, id_text("s", s.id), p.id, s.start, s.staff)
    for t in near(p.tuplets, lambda t: t.start):
        yield Element("tuplet", address_text(score, p.id, t.staff, t.start, t.voice), f"{t.actual}:{t.normal}", id_text("t", t.id),
                      part=p.id, at=t.start, staff=t.staff, voice=t.voice)
    for x in near(items_of(p), lambda x: x.at):
        staff, voice = x.lane or (x.direction.staff, 0)
        yield Element(KEPT, kept_address(score, x), facts(x.value).name, id_text(*x.holder), part=p.id, at=x.at, staff=staff, voice=voice)


def _looks(x, kind: str, address: str, name: str, part: str, at: int, staff: int) -> Iterator[Element]:
    for look, value in x.look:
        yield Element("place" if look == "placement" else look, f"{kind} {address}", value, name, part=part, at=at, staff=staff)


# ---- remove -----------------------------------------------------------------------------------

_ID = re.compile(r"^[dst]\d{6,}$")
# the command that takes each kind away, around its address
_WORDS = {"tie": ("untie", ""), "fingering": ("fingering", "off"), "notehead": ("notehead", "off"), "velocity": ("velocity", "off"),
          "courtesy": ("courtesy", "off"), "color": ("color", "auto"), "hidden": ("hide", "off"), "stem": ("stem", "auto"), "line": ("line", "auto"),
          **{k: (k, "auto") for k in ("bracket", "font", "frame", "point", "size", "cross-staff", "tuplet-number", "tuplet-note", "spelling")}, "barline": ("barline", "regular"), "bar": ("delete bars", ""),
          "system-break": ("bar", "system-break off"), "page-break": ("bar", "page-break off"), "uncounted": ("bar", "count on"),
          "kit": ("kit", "auto"), "staff-lines": ("staff-lines", "auto"), "written-key": ("written-key", "auto"), "position": ("position", "auto")}


def remove(score: Score, args: list[str]) -> Score:
    """remove KIND ADDRESS for the kinds that another command takes away; the others go on to edit.cmd_remove."""
    from .edit import COMMANDS, STRUCTURE_REMOVERS, _events_at, cmd_delete, cmd_remove
    if len(args) == 1 and re.search(r"b\d+\.", args[0]):               # remove n000012, which is an address by now
        rests = [e.is_rest for _, e in _events_at(score, parse_address(args[0]), need_notes=False)]
        return remove(score, ["rest" if all(rests) else "note", *args])
    if args and args[0] in META_FIELDS:
        if len(args) > 1:
            raise MusicError(f"usage: remove {args[0]}")
        if not score.meta_value(args[0]):
            raise MusicError(f"the score has no {args[0]}")
        return COMMANDS["meta"](score, args)
    if args == ["concert-pitch"]:
        if not score.concert:
            raise MusicError("the score is not at concert pitch")
        return COMMANDS["concert-pitch"](score, ["off"])
    if len(args) < 2:
        return cmd_remove(score, args)
    name, rest = args[0], args[1:]
    if [name, rest[0]] == ["chord", "symbol"]:
        rest = rest[1:]
    if not rest or name in STRUCTURE_REMOVERS and name != "repeat" and not _ID.match(rest[0]):
        return cmd_remove(score, args)
    kind, exact = kind_of(name)
    if kind in _WORDS:
        verb, after = _WORDS[kind]
        new = COMMANDS[verb.split()[0]](score, [*verb.split()[1:], *rest, *after.split()])
    elif kind == "repeat":
        new = cmd_remove(score, args)
    elif kind == "note":
        return cmd_delete(score, rest)
    elif kind == "rest":
        raise MusicError("a rest fills the time of its voice and cannot go; write notes in its place, hide it, e.g. "
                         "`rest R2/b3.2 hidden`, or take the whole voice away, e.g. `remove voice R2/b3`")
    elif kind == "voice":
        return _remove_voice(score, rest)
    elif kind == "place":
        new = _remove_place(score, rest)
    elif kind == "ornament-accidental":
        new = _remove_accidental(score, rest)
    elif kind in ("transposition", "sound", "measure-repeat"):
        new = _remove_row(score, kind, rest)
    elif kind in MARK_KINDS and not _line_there(score, kind, rest[0]):
        new = _remove_mark(score, kind, exact, rest)
    else:
        if kind == KEPT and _ID.match(rest[0]):
            keys = {x.key for p in score.parts for x in items_of(p) if id_text(*x.holder) == rest[0]}
            if not keys:
                raise MusicError(f"nothing is kept from a file at {rest[0]}; `clefcore view FILE notation` lists it")
            return without(score, keys)
        if len(rest) == 1 and _ID.match(rest[0]):
            _same_kind(score, kind, rest[0])
            return cmd_remove(score, rest)
        return cmd_remove(score, [kind, *rest])
    if new == score:
        raise MusicError(f"no {name} at {' '.join(rest)}; `clefcore find FILE --kind {kind}` lists them")
    return new


def _same_kind(score: Score, kind: str, name: str) -> None:
    found = next((x for x in elements(score) if x.id == name and x.kind not in (*LOOKS, KEPT)), None)
    if found is None:
        raise MusicError(f"no mark {name}; `clefcore view FILE notation,graphics` lists the ids")
    if found.kind != kind:
        raise MusicError(f"{name} is of the kind {found.kind}, not {kind}")


def _line_there(score: Score, kind: str, address: str) -> bool:
    """A trill or a tremolo of two notes that starts there, or the id of one."""
    if kind not in SPAN_KINDS:
        return False
    if _ID.match(address):
        return True
    from .edit import position
    a = parse_address(address)
    at = position(score, a)
    return any(s.kind == kind and s.start == at and (not a.lane or s.staff == a.lane.staff and a.lane.voice in (None, s.voice))
               for p in score.parts if a.part in (None, p.id) for s in p.spans)


def _remove_mark(score: Score, kind: str, exact: str, rest: list[str]) -> Score:
    from .edit import _marked, change_notes
    if len(rest) != 1:
        raise MusicError(f"usage: remove {exact or kind} ADDRESS")

    def change(part, e, pitch):
        marks = [m for m in e.marks if (m == exact if exact else _family(m) == kind)]
        return _marked(part, e, marks, True) if marks else e
    return change_notes(score, rest[0], change, rests=True)


def _remove_accidental(score: Score, rest: list[str]) -> Score:
    from .edit import change_notes
    if len(rest) != 1:
        raise MusicError("usage: remove ornament-accidental ADDRESS|PASSAGE")
    return change_notes(score, rest[0], lambda part, e, pitch: replace(
        e, look=tuple(row for row in e.look if row[0] not in ORNAMENT_ACCIDENTALS)), rests=True)


def _remove_place(score: Score, rest: list[str]) -> Score:
    from .edit import LOOK_KINDS, change_notes, cmd_place
    if len(rest) > 1 or _ID.match(rest[0]) or rest[0] in LOOK_KINDS:
        return cmd_place(score, [*rest, "auto"])

    def change(part, e, pitch):
        heads = tuple(replace(h, look=tuple(row for row in h.look if not is_side(row[0]))) if h.look and pitch in (None, h.pitch) else h
                      for h in e.heads)
        return replace(e, look=e.look if pitch else tuple(row for row in e.look if not is_side(row[0])), heads=heads)
    return change_notes(score, rest[0], change, rests=True)


def _remove_row(score: Score, kind: str, rest: list[str]) -> Score:
    """A transposition, a sound or a measure-repeat sign that starts at a bar of a part: what was there before holds on."""
    from .edit import COMMANDS, _bar_of
    if len(rest) != 1:
        raise MusicError(f"usage: remove {kind} PART/bN")
    pid, _, bar = rest[0].partition("/")
    part = score.part(pid)
    index = _bar_of(score, bar, f"a {kind} starts") if bar else 0
    if kind == "measure-repeat":
        return score.with_part(replace(part, repeats=tuple(x for x in part.repeats if x[0] != index)))
    if not index:
        return COMMANDS[kind](score, [pid, "off"]) if kind == "transposition" or part.sound_at(0) != AUTOMATIC else score
    from ..score.model import tidy_part
    field, at = f"{kind}s", score.bars[index].start
    return score.with_part(tidy_part(replace(part, **{field: tuple(x for x in getattr(part, field) if x[0] != at)})))


def _remove_voice(score: Score, rest: list[str]) -> Score:
    from .commands import clear
    pid, staff, voice, a, b = parse_range(rest[0]) if len(rest) == 1 else ("", None, None, 0, 0)
    if not voice:
        raise MusicError("usage: remove voice LANE/bA[-bB], e.g. remove voice R2/b3-b4")
    if voice == 1:
        raise MusicError("the first voice is always there; `delete` empties it")
    i, j = score.bar_index(a), score.bar_index(b)
    part = score.part(pid)
    if not part.window(staff or 1, voice, score.bars[i].start, score.bars[j].end):
        raise MusicError(f"no voice {voice} in {rest[0]}")
    return clear(score, pid, staff or 1, voice, i, j)


__all__ = ["KINDS", "Element", "elements", "kind_of", "remove"]
