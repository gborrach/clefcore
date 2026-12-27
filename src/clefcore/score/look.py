"""Choices about how a score looks, where a file or the user makes them: the direction of a stem, the
side of a sign, the kind of a line, a tuplet's bracket and number, the font of words, the height of a rest, a colour.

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
PEDALS = ("line", "signs", "sign", "sign-line")        # a line, Ped. and a star, Ped. alone, Ped. and a line
CROSS = ("yes",)                                        # drawn on the other staff of its part, and still of its voice
SIZES = ("small",)                                      # smaller than usual, and played: a cadenza
BRACKETS = ("yes", "no")
TUPLET_NUMBERS = ("none", "actual", "both")            # nothing, 3, 3:2
TUPLET_NOTES = ("actual", "both")                      # the note value beside the number, or on both sides of the ratio
FONTS = ("bold", "italic", "bold-italic")
FRAMES = ("rectangle", "square", "circle", "oval", "bracket", "inverted-bracket", "triangle", "diamond", "pentagon", "hexagon",
          "heptagon", "octagon", "nonagon", "decagon")
_OVER = ("trill", "mordent", "upper-mordent", "turn", "inverted-turn", "fermata", "fermata-short", "fermata-long", "harmonic",
         "up-bow", "down-bow", "open-string", "stopped", "snap-pizzicato")
_AT_HEAD = ("staccato", "staccatissimo", "tenuto", "accent", "marcato", "soft-accent", "spiccato", "stress", "unstress")
SIDED_MARKS = (*_AT_HEAD, *_OVER)                      # marks that can be told which side to take
SIDED_SPANS = ("slur", "cresc", "dim", "pedal", "rit", "accel", "rall", "dashes")
LINED_SPANS = {"slur": "solid", "cresc": "solid", "dim": "solid", "gliss": "wavy", "slide": "solid", "pedal": "line"}      # and the usual line
WORDED = ("text", "rit", "accel", "rall", "dashes", "cresc", "dim")      # kinds with words, which have a font (a hairpin has none)
HEAD_SIDES = ("tie", "fingering")
ACCIDENTALS = {"double-flat": -2, "flat": -1, "natural": 0, "sharp": 1, "double-sharp": 2}
# the accidental of an ornament, for the note it plays above or below its own: the ornaments that play one
ORNAMENT_ACCIDENTALS = {"accidental-above": ("trill", "upper-mordent", "turn", "inverted-turn"), "accidental-below": ("mordent", "turn", "inverted-turn")}
TUPLET_LOOKS = ("bracket", "tuplet", "tuplet-number", "tuplet-note")

Look = tuple[tuple[str, str], ...]


def chosen(look: Look, name: str) -> str:
    """The value chosen for a name, "" when it is automatic."""
    return next((value for key, value in look if key == name), "") if look else ""


def choose(look: Look, name: str, value: str) -> Look:
    """The choices with one of them set, or automatic again with ""."""
    return tuple(sorted([row for row in look if row[0] != name] + ([(name, value)] if value else [])))


# "tuplet" is the side of its number; "point" is where a marcato points; "position" of a rest is in steps from the middle line
EVENT_LOOK = {"stem": STEMS, "bracket": BRACKETS, "tuplet": SIDES, "tuplet-number": TUPLET_NUMBERS, "tuplet-note": TUPLET_NOTES,
              "point": ("down",), **dict.fromkeys(ORNAMENT_ACCIDENTALS, tuple(ACCIDENTALS)), "size": SIZES, "cross-staff": CROSS, "position": (), **dict.fromkeys(SIDED_MARKS, SIDES)}
HIDDEN = ("yes",)                                       # not printed, and played: a note head
HEAD_LOOK: dict[str, tuple[str, ...]] = {"color": (), "hidden": HIDDEN, "position": (), **dict.fromkeys(HEAD_SIDES, SIDES)}      # position: of one percussion note
MARK_LOOK = {"color": (), "spelling": (), "placement": SIDES, "line": LINES, "font": FONTS, "frame": FRAMES}
PEDAL_LOOK = {**MARK_LOOK, "line": PEDALS}


def is_side(name: str) -> bool:
    """Whether a choice about a note is a side, which `place` sets; the others have a command of their name."""
    return name in SIDED_MARKS or name in HEAD_SIDES or name == "tuplet"


def unseen(x) -> bool:
    """Whether a note head, or every head of a chord, or a rest is there and not printed."""
    if hasattr(x, "heads"):
        return all(chosen(h.look, "hidden") for h in x.heads) if x.heads else x.hidden
    return bool(x.look and chosen(x.look, "hidden"))


def drawn_staff(part: Part, e) -> int:
    """The staff a note, chord or rest is drawn on: its own, or the other one of a part with two."""
    return 3 - e.staff if e.look and part.staves == 2 and chosen(e.look, "cross-staff") else e.staff


def head_look(h) -> Look:
    """The choices about a note head that show: the side of a tie waits, unseen, while an edit has taken the tie away."""
    return h.look if h.tie or not h.look else tuple(row for row in h.look if row[0] != "tie")


def height(steps: int) -> str:
    """The position of a rest as it is stored: +4 is two lines above the middle one."""
    return f"{steps:+d}" if steps else "0"


def look_problem(look: Look, known: dict[str, tuple[str, ...]]) -> str | None:
    """What is wrong with the choices of an object: every name and value must be known."""
    for name, value in look:
        if name == "position" and name in known and (_PLACE if known is HEAD_LOOK else _HEIGHT).fullmatch(value):
            continue
        if name == "spelling" and name in known and value and value == value.replace("\n", " ") and len(value) <= 60:
            continue            # of a chord symbol: what is printed after its root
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
_HEIGHT = re.compile(r"[+-][1-9]\d?|0")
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


def _ties(e, usual: str, by_voice: bool) -> tuple:
    """The heads of a note without the sides of ties that are the usual ones: away from the stem, by the voice where a staff
    has two, and in a chord up in its upper half and down in its lower one."""
    count, out = len(e.heads), []
    for k, h in enumerate(e.heads):
        expected = usual if by_voice or count == 1 else "above" if 2 * k + 1 > count else "below" if 2 * k + 1 < count else ""
        out.append(replace(h, look=choose(h.look, "tie", "")) if h.look and chosen(h.look, "tie") == expected != "" else h)
    return tuple(out)


def settle(part: Part, starts: list[int], stems: dict[int, str], sides: dict[int, Look],
           brackets: dict[int, tuple[Look, int]], beams, details: bool = True) -> Part:
    """The part with the choices of a file, given by event id, that differ from the usual look: files say the
    direction of every stem, and a stem that is only the usual one must follow its note when the note changes.
    `brackets` have the choices about a tuplet and the position of its last note. `details`: there are sides of ties or heights of rests. `starts` are the bar lines and `beams` the (position, begin|continue|end, staff, voice) of the beams."""
    slurs = any(s.kind == "slur" and chosen(s.look, "placement") for s in part.spans)
    if not (stems or sides or brackets or slurs or details):
        return part
    middle = _middle_lines(part)
    voices: dict[tuple[int, int], set[tuple[int, int]]] = defaultdict(set)      # (bar, staff) -> the lanes drawn there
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
        shown_on = drawn_staff(part, e)
        voices[bar, shown_on].add((e.staff, e.voice))
        if not e.grace:
            line = middle(shown_on, e.onset)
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
        if e.look and chosen(e.look, "cross-staff"):
            return "", False                         # programs differ, so the direction of the file is kept
        there = voices[bar, e.staff]
        if len(there) > 1:
            order = sorted(there).index((e.staff, e.voice))
            return ("up" if order == 0 else "down" if order == 1 else "up" if e.voice % 2 else "down"), True
        if e.grace:
            return "up", False
        key = e.staff, e.voice, e.onset
        balance = reach.get(key)
        if balance is None:
            balance = sum(ends[key])
        return ("down" if balance > 0 else "up" if balance < 0 else ""), False
    changed: dict[int, Look] = {}
    tied: dict[int, tuple] = {}
    drawn: dict[tuple[int, int, int], tuple[str, bool]] = {}
    for e, bar in zip(noted, bars):
        stem = stems.get(e.id, "")
        own = sides.get(e.id, ())
        ties = details and any(h.look and chosen(h.look, "tie") for h in e.heads)
        if not (stem or own or slurs or ties or brackets):
            continue
        normal, by_voice = usual(e, bar)
        look: Look = ()
        if stem and stem != normal and (normal or stem in ("none", "double") or e.look and chosen(e.look, "cross-staff")):
            look = (("stem", stem),)
        shown = stem if stem in ("up", "down") else normal
        if not e.grace:
            drawn[e.staff, e.voice, e.onset] = shown, by_voice
        if ties:
            tied[e.id] = _ties(e, ("above" if normal == "up" else "below") if by_voice else
                               {"up": "below", "down": "above"}.get(shown, ""), by_voice)
        for mark, side in own:
            if mark == "point" and "marcato" in e.marks or any(m in e.marks for m in ORNAMENT_ACCIDENTALS.get(mark, ())):
                look = choose(look, mark, side)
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
            given, last = brackets[e.id]
            stems_of = {direction for (staff, voice, at), (direction, _) in drawn.items()
                        if (staff, voice) == (e.staff, e.voice) and e.onset <= at <= last} if chosen(given, "tuplet") else ()
            for name, value in given:
                usual_one = {"tuplet-number": "actual", "tuplet": {"up": "above", "down": "below"}.get(*stems_of, "") if len(stems_of) == 1 else ""}
                if name != "bracket" and value != usual_one.get(name):
                    changed[e.id] = choose(changed.get(e.id, ()), name, value)
            value = chosen(given, "bracket")
            if not value:
                continue
            beam = beam_of.get((e.staff, e.voice, e.onset))
            whole = beam is not None and beam == beam_of.get((e.staff, e.voice, last))
            if value != ("no" if whole else "yes"):
                changed[e.id] = choose(changed.get(e.id, ()), "bracket", value)
    for e in part.events if details else ():
        if not e.heads and (place := chosen(e.look, "position")):
            steps = _STEP[place[0]] + 7 * int(place[1:]) - clef_place(part.clef_at(drawn_staff(part, e), e.onset)) - 4
            alone = not voices.get((bisect_right(starts, e.onset) - 1, drawn_staff(part, e)), set()) - {(e.staff, e.voice)}
            changed[e.id] = choose(changed.get(e.id, ()), "position", "" if alone and not steps or abs(steps) > 99 else height(steps))
    for e in part.events if changed else ():
        if e.id in changed and e.look:
            for name in ("size", "cross-staff"):
                if value := chosen(e.look, name):
                    changed[e.id] = choose(changed[e.id], name, value)
    if tied:
        part = replace(part, events=tuple(replace(e, heads=tied[e.id]) if e.id in tied else e for e in part.events))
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
