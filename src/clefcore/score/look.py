"""Choices about how a score looks, where a file or the user makes them: the direction of a stem, the
side of a sign, the kind of a line, a tuplet's bracket, a colour.

An object keeps its choices in `look`, pairs of a name and a value sorted by name. A choice that is
not there is automatic: the program that draws the score decides, as for most notes. The names and
values are those of MusicXML."""
from __future__ import annotations

import re
from bisect import bisect_right
from collections import defaultdict
from dataclasses import replace

from .model import OCTAVE_LINES, Part
from .pitch import STEPS, clef_place

STEMS = ("up", "down", "none", "double")
SIDES = ("above", "below")
LINES = ("solid", "dashed", "dotted", "wavy")
BRACKETS = ("yes", "no")
_OVER = ("trill", "mordent", "upper-mordent", "turn", "inverted-turn", "fermata", "fermata-short", "fermata-long")
_AT_HEAD = ("staccato", "staccatissimo", "tenuto", "accent", "marcato")
SIDED_MARKS = (*_AT_HEAD, *_OVER)                      # marks that can be told which side to take
SIDED_SPANS = ("slur", "cresc", "dim", "pedal", "rit", "accel", "rall")
LINED_SPANS = {"slur": "solid", "cresc": "solid", "dim": "solid", "gliss": "wavy"}      # and the usual line

Look = tuple[tuple[str, str], ...]


def chosen(look: Look, name: str) -> str:
    """The value chosen for a name, "" when it is automatic."""
    return next((value for key, value in look if key == name), "") if look else ""


def choose(look: Look, name: str, value: str) -> Look:
    """The choices with one of them set, or automatic again with ""."""
    return tuple(sorted([row for row in look if row[0] != name] + ([(name, value)] if value else [])))


EVENT_LOOK = {"stem": STEMS, "bracket": BRACKETS, **dict.fromkeys(SIDED_MARKS, SIDES)}
HEAD_LOOK: dict[str, tuple[str, ...]] = {"color": (), "position": ()}      # position: of one percussion note
MARK_LOOK = {"color": (), "placement": SIDES, "line": LINES}


def look_problem(look: Look, known: dict[str, tuple[str, ...]]) -> str | None:
    """What is wrong with the choices of an object: every name and value must be known."""
    for name, value in look:
        if name == "position" and name in known and _PLACE.fullmatch(value):
            continue
        if name not in known or (value not in known[name] if known[name] else colour(value) != value or not value):
            return f"unknown look {name} {value!r}"
    return None


def usual_side(kind: str) -> str:
    """Where a direction or a line is written when nothing says otherwise ("" for a slur: it depends on the stems)."""
    if kind == "slur":
        return ""
    return "below" if kind in ("dynamic", "other-dynamics", "figured-bass", "cresc", "dim", "pedal") else "above"


def colour(text: str | None) -> str:
    """A colour as #RRGGBB, "" for black (the usual one) and for what is not a colour. MusicXML may put
    the opacity first (#AARRGGBB); it is left out."""
    text = (text or "").strip().upper()
    if len(text) == 9:
        text = "#" + text[3:]
    if len(text) != 7 or text[0] != "#" or any(c not in "0123456789ABCDEF" for c in text[1:]):
        return ""
    return "" if text == "#000000" else text


_PLACE = re.compile(r"[A-G]-?\d")
_SHIFT = {"8va": -7, "8vb": 7, "15ma": -14, "15mb": 14}
_STEP = {step: i for i, step in enumerate(STEPS)}


def _middle_lines(part: Part):
    """A function from a staff and a position to the place of the middle line, counted in steps from C0."""
    rows: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for at, staff, clef in part.clefs:
        rows[staff].append((at, clef_place(clef) + 4))
    lines = [s for s in part.spans if s.kind in OCTAVE_LINES]

    def middle(staff: int, at: int) -> int:
        own = rows[staff]
        place = own[max(0, bisect_right(own, (at, 1 << 60)) - 1)][1] if own else 34
        for s in lines:
            if s.staff == staff and s.start <= at < s.end:
                place -= _SHIFT[s.kind]
        return place
    return middle


def settle(part: Part, starts: list[int], stems: dict[int, str], sides: dict[int, Look],
           brackets: dict[int, tuple[str, int]], beams) -> Part:
    """The part with the choices of a file, given by event id, that differ from the usual look: files say the
    direction of every stem, and a stem that is only the usual one must follow its note when the note changes.
    `brackets` also have the position of the last note of their tuplet. `starts` are the bar lines and `beams` the (position, begin|continue|end, staff, voice) of the beams."""
    slurs = any(s.kind == "slur" and chosen(s.look, "placement") for s in part.spans)
    if not (stems or sides or brackets or slurs):
        return part
    middle = _middle_lines(part)
    voices: dict[tuple[int, int], set[int]] = defaultdict(set)
    reach: dict[tuple[int, int, int], int] = {}      # how far a chord goes above the middle line, less how far below
    ends: dict[tuple[int, int, int], tuple[int, int]] = {}
    bar, count = 0, len(starts)
    noted = [e for e in part.events if e.heads]
    bars = []
    for e in noted:                                  # sorted by staff, voice and onset
        if starts[bar] > e.onset:
            bar = 0
        while bar + 1 < count and starts[bar + 1] <= e.onset:
            bar += 1
        bars.append(bar)
        voices[bar, e.staff].add(e.voice)
        if not e.grace:
            line = middle(e.staff, e.onset)
            low, high = part.place(e.heads[0]), part.place(e.heads[-1])
            ends[e.staff, e.voice, e.onset] = (_STEP[high.step] + 7 * high.octave - line, _STEP[low.step] + 7 * low.octave - line)
    groups: dict[tuple[int, int], list] = {}
    beam_of: dict[tuple[int, int, int], int] = {}      # the first position of the beam that holds a note

    def close(key) -> None:
        members = [(*key, at) for at in groups.pop(key, ()) if (*key, at) in ends]
        if members:
            beam_of.update((m, members[0][2]) for m in members)
            both = max(ends[m][0] for m in members), min(ends[m][1] for m in members)
            reach.update((m, both[0] + both[1]) for m in members)
    for at, kind, staff, voice in beams:
        if kind == "begin":
            close((staff, voice))
        groups.setdefault((staff, voice), []).append(at)
        if kind == "end":
            close((staff, voice))
    for key in list(groups):
        close(key)

    def usual(e, bar: int) -> tuple[str, bool]:
        """(the usual direction of a stem, "" when both are; whether the voice decides it)."""
        there = voices[bar, e.staff]
        if len(there) > 1:
            order = sorted(there).index(e.voice)
            return ("up" if order == 0 else "down" if order == 1 else "up" if e.voice % 2 else "down"), True
        if e.grace:
            return "up", False
        key = e.staff, e.voice, e.onset
        balance = reach.get(key)
        if balance is None:
            balance = sum(ends[key])
        return ("down" if balance > 0 else "up" if balance < 0 else ""), False
    changed: dict[int, Look] = {}
    drawn: dict[tuple[int, int, int], tuple[str, bool]] = {}
    for e, bar in zip(noted, bars):
        stem = stems.get(e.id, "")
        own = sides.get(e.id, ())
        if not (stem or own or slurs):
            continue
        normal, by_voice = usual(e, bar)
        look: Look = ()
        if stem and stem != normal and (normal or stem in ("none", "double")):
            look = (("stem", stem),)
        shown = stem if stem in ("up", "down") else normal
        if not e.grace:
            drawn[e.staff, e.voice, e.onset] = shown, by_voice
        for mark, side in own:
            if mark not in e.marks:
                continue
            if by_voice:
                expected = "above" if normal == "up" else "below"
            elif mark in _OVER:
                expected = "above"
            else:
                expected = "" if not shown else "below" if shown == "up" else "above"
            if side != expected:
                look = choose(look, mark, side)
        if look:
            changed[e.id] = look
    for e in part.events if brackets else ():
        if e.id in brackets:                         # one beam over the whole tuplet needs no bracket
            value, last = brackets[e.id]
            beam = beam_of.get((e.staff, e.voice, e.onset))
            whole = beam is not None and beam == beam_of.get((e.staff, e.voice, last))
            if value != ("no" if whole else "yes"):
                changed[e.id] = choose(changed.get(e.id, ()), "bracket", value)
    if changed:
        part = replace(part, events=tuple(replace(e, look=changed[e.id]) if e.id in changed else e for e in part.events))
    if slurs:
        spans = []
        for s in part.spans:
            side = chosen(s.look, "placement") if s.kind == "slur" else ""
            if side:
                (first, by_voice), (last, _) = (drawn.get(k, ("", False)) for k in (
                    (s.staff, s.voice, s.start), (*s.end_lane, s.end)))
                expected = ("above" if first == "up" else "below") if by_voice else \
                    "" if not (first and last) else "below" if first == last == "up" else "above"
                if side == expected:
                    s = replace(s, look=choose(s.look, "placement", ""))
            spans.append(s)
        part = replace(part, spans=tuple(spans))
    return part
