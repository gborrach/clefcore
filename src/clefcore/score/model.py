"""Score model: immutable values, exact time in integer ticks.

Every position and length in the timeline is an int: ticks, of which a score has `tpq` to the
quarter note. `tpq` is the least common multiple of the denominators the score needs, so every
time is exact. Files, text and output show times as fractions of a quarter (or whole) note;
`Score.ticks` and `Score.quarters` convert between the two, and `ticks` refuses a value that is not
a whole number of ticks (`Resolution`): the edit that needs it rescales the score (`rescale`) and
runs again. Note values that are not positions (a meter's length, a metronome mark's unit) stay
Fractions of a quarter.

A chord and a rest share one ``Event`` type (a rest has no heads), which keeps edits and
serialisation uniform; docs/Model.md describes the model.
"""
from __future__ import annotations

import re
import hashlib
import json
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache
from itertools import chain, islice
from fractions import Fraction
from math import gcd, lcm
from operator import is_, le
from typing import Any

from .instruments import TABLE as INSTRUMENTS
from .drums import drum_name, usual
from .pitch import Key, Meter, MusicError, Pitch, parse_pitch_cached, written_key

Q = Fraction
MAX_TPQ = 1 << 62            # far beyond any score; a guard against runaway rescaling


class Resolution(Exception):
    """A time is not a whole number of ticks at the score's resolution. Not a user error: the
    edit that raises it rescales the score by `factor` and runs again."""

    def __init__(self, factor: int) -> None:
        super().__init__(f"the score needs {factor} times more ticks per quarter")
        self.factor = factor


_TICKS: dict[int, int] = {}


def tick(x: int) -> int:
    """One shared int object for each time value: equal times of many events point to one
    object instead of each holding its own (interning, as for pitches)."""
    if type(x) is not int:                          # an importer's time in quarters: not shared
        return x
    found = _TICKS.get(x)
    if found is None:
        if len(_TICKS) > 1 << 20:
            _TICKS.clear()
        found = _TICKS[x] = x
    return found


def needed_tpq(tpq: int, values) -> int:
    """The smallest multiple of `tpq` at which every value (in quarters) is a whole number of ticks."""
    for v in values:
        d = v.denominator if isinstance(v, Fraction) else Fraction(v).denominator
        if tpq % d:
            tpq = lcm(tpq, d)
    return tpq


META_FIELDS = ("title", "subtitle", "composer", "arranger", "lyricist", "poet", "translator", "copyright",
               "work-number", "movement-number", "movement-title", "source")
PRINTED_META = META_FIELDS[:8]                      # on the first page; the others are information about the work
MARKS = ("staccato", "staccatissimo", "tenuto", "accent", "marcato", "fermata", "fermata-short", "fermata-long",
         "cue",                                                                          # small, not played
         # ornaments, breath and caesura (after the note), arpeggio, single-note tremolo, let ring
         "trill", "mordent", "upper-mordent", "turn", "inverted-turn", "breath", "breath-tick", "breath-upbow", "breath-salzedo",
         "caesura", "caesura-thick", "caesura-short", "caesura-curved", "caesura-single",
         "arpeggio", "arpeggio-up", "arpeggio-down", "arpeggio-bracket", "arpeggio-across", "arpeggio-across-up", "arpeggio-across-down",
         "arpeggio-bracket-across", "tremolo1", "tremolo2", "tremolo3", "tremolo4", "lv",
         "up-bow", "down-bow", "open-string", "stopped", "snap-pizzicato", "soft-accent", "spiccato", "stress", "unstress",
         "harmonic")                                                                     # a small circle
BOWINGS = ("up-bow", "down-bow")
FERMATAS = ("fermata", "fermata-short", "fermata-long")       # normal, angled and square
BREATHS = tuple(m for m in MARKS if m.startswith("breath"))             # a comma, and the other shapes
CAESURAS = tuple(m for m in MARKS if m.startswith("caesura"))
REST_MARKS = (*FERMATAS, *BREATHS, *CAESURAS)
_MARK_ORDER = {m: k for k, m in enumerate(MARKS)}


def ordered_marks(marks) -> tuple[str, ...]:
    """Marks without repeats, in the order of MARKS: one order whoever wrote them (bar text,
    commands, MusicXML), so that a round trip does not reorder them."""
    return tuple(sorted(dict.fromkeys(marks), key=lambda m: _MARK_ORDER.get(m, len(_MARK_ORDER))))


GRACES = ("acciaccatura", "appoggiatura", "after")


def lane_rank(e: "Event") -> int:
    """Order at one onset of a voice: grace notes before the note, the note, grace notes after it."""
    return 1 if not e.grace else 2 if e.grace == "after" else 0


NOTEHEADS = ("diamond", "cross", "x", "slash", "triangle", "circle-x", "paren", "none", "normal")   # none: no head; paren: a normal head in parentheses; normal: for a percussion sound that has another
DYNAMICS = ("pppppp", "ppppp", "pppp", "ppp", "pp", "p", "mp", "mf", "f", "ff", "fff", "ffff", "fffff", "ffffff",
            "sf", "sfz", "sffz", "fp", "sfp", "sfpp", "rf", "rfz", "fz", "sfzp", "pf", "n")
SPAN_KINDS = ("slur", "cresc", "dim", "pedal",
              # octave lines and tempo-change lines (of a staff), glissando and trill line (note to note)
              "8va", "8vb", "15ma", "15mb", "rit", "accel", "rall", "dashes", "gliss", "slide", "trill", "tremolo", "beam")
NOTE_SPANS = ("slur", "gliss", "slide", "trill", "tremolo", "beam")      # in one voice, from a note to a note
NOTE_SPAN_NAMES = {"slur": "slur", "gliss": "glissando", "slide": "slide", "trill": "trill line", "tremolo": "two-note tremolo",
                   "beam": "beam"}
TEMPO_LINES = {"rit": "rit.", "accel": "accel.", "rall": "rall."}
WORD_LINES = ("cresc", "dim", *TEMPO_LINES, "dashes")      # can hold words that a dashed line follows; cresc and dim without words are hairpins
WRITTEN_ON = ("gliss", "slide")                           # can hold words written along the line
OCTAVE_LINES = ("8va", "8vb", "15ma", "15mb")   # their end is the end of their last note
BARLINES = ("regular", "double", "final", "dashed", "dotted", "heavy", "heavy-heavy", "heavy-light", "short", "tick", "none")
GROUP_SYMBOLS = ("bracket", "brace", "line", "square")
SYLLABIC = ("single", "begin", "middle", "end")
# markers sit at the start of a bar, jumps at its end
MARKERS = ("segno", "coda")
JUMPS = ("fine", "tocoda", "dc", "ds", "dc-al-fine", "dc-al-coda", "ds-al-fine", "ds-al-coda")
JUMP_TEXT = {"segno": "", "coda": "", "fine": "Fine", "tocoda": "To Coda", "dc": "D.C.", "ds": "D.S.",
             "dc-al-fine": "D.C. al Fine", "dc-al-coda": "D.C. al Coda", "ds-al-fine": "D.S. al Fine",
             "ds-al-coda": "D.S. al Coda"}


@dataclass(frozen=True, slots=True)
class Lyric:
    verse: int                       # 1-based
    text: str                        # an elision joins syllables with "‿"
    syllabic: str = "single"         # single | begin | middle | end
    extend: bool = False             # a melisma line follows


@dataclass(frozen=True, slots=True)
class Head:
    id: int                          # written n000123 (id_text)
    pitch: Pitch
    tie: bool = False
    tie_staff: int = 0               # a tie into another staff or voice; 0: the same
    tie_voice: int = 0
    courtesy: str = ""               # "" | cautionary | editorial | plain: an accidental shown although not needed
    notehead: str = ""               # "" (normal) or one of NOTEHEADS
    fingering: str = ""              # "" or a finger, 0 to 5
    velocity: int = 0                # how loud it is played, 1 to 127 as in MIDI; 0: from the dynamics
    tie_stop: bool = False           # an incoming tie from a note that is not the one before: at the opening of an excerpt, or over a repeat

    tie_open: bool = False           # an explicit outgoing tie at the end of an excerpt
    look: tuple[tuple[str, str], ...] = ()   # choices about how it looks, (name, value) sorted by name (look.py)
    kept: tuple[str, ...] = ()       # elements of a file that Clefcore does not understand (kept.py)

    def __post_init__(self):
        if self.tie_open and not self.tie:
            object.__setattr__(self, "tie_open", False)

    def tie_lane(self, e: "Event") -> tuple[int, int]:
        """The (staff, voice) where this head's tie lands (tie_staff and tie_voice count only
        while `tie` is set)."""
        return self.tie_staff or e.staff, self.tie_voice or e.voice


@dataclass(frozen=True, slots=True)
class Event:
    id: int                          # written e000123, or r000123 for a rest (id_text)
    staff: int
    voice: int
    onset: int                       # ticks
    duration: int                    # sounding length, ticks; 0 for a grace note
    heads: tuple[Head, ...] = ()     # empty: a rest
    marks: tuple[str, ...] = ()
    grace: str = ""                  # "" | acciaccatura | appoggiatura (before the note at `onset`)
                                     # | after (after the note at `onset`, at its end)
    display: int | None = None       # notated value of a grace note, ticks
    whole_bar: bool = False
    hidden: bool = False
    lyrics: tuple[Lyric, ...] = ()
    look: tuple[tuple[str, str], ...] = ()   # choices about how it looks, (name, value) sorted by name (look.py)
    kept: tuple[str, ...] = ()       # of a rest: elements of a file that Clefcore does not understand (kept.py)
    end: int = field(init=False, repr=False, compare=False)   # onset + duration, precomputed

    def __post_init__(self) -> None:
        object.__setattr__(self, "end", tick(self.onset + self.duration))

    @property
    def is_rest(self) -> bool:
        return not self.heads


def _lane_key(e: "Event") -> tuple:
    return e.onset, lane_rank(e), e.id


def span_order(s: "Span") -> tuple:
    """The order of a part's spans: by start and staff, then by what they are (ids only for equal spans)."""
    return (s.start, s.staff, s.kind, s.voice, s.end, s.end_lane, s.from_grace, s.to_grace, s.id)


@dataclass(frozen=True, slots=True)
class Span:
    id: int                          # written s000123
    kind: str                        # one of SPAN_KINDS
    staff: int
    voice: int
    start: int                       # ticks
    end: int
    end_staff: int = 0               # a slur that ends in another staff or voice; 0: the same
    end_voice: int = 0
    from_grace: bool = False         # a slur that starts on the grace notes before `start` (end may equal start)
    to_grace: bool = False           # a slur that ends on the grace notes before `end`
    text: str = ""                  # optional label: the words before a dashed line, or a two-note tremolo's strokes
    look: tuple[tuple[str, str], ...] = ()   # choices about how it looks, (name, value) sorted by name (look.py)

    @property
    def end_lane(self) -> tuple[int, int]:
        return self.end_staff or self.staff, self.end_voice or self.voice


@dataclass(frozen=True, slots=True)
class Tuplet:
    """An explicit tuplet: `actual` notes in the time of `normal` over [start, end) of one voice, for
    groupings that lengths cannot express (2:3 duplets, 4:3 in compound time, 3:2 over dotted values).
    Other tuplets are inferred from lengths."""
    id: int                          # written t000123
    staff: int
    voice: int
    start: int                       # ticks
    end: int
    actual: int
    normal: int


@dataclass(frozen=True, slots=True)
class Direction:
    id: int                          # written d000123
    kind: str                        # dynamic | other-dynamics | text | expression | chord (a chord symbol) | figured-bass
                                     # | kept (an element of a file that Clefcore does not understand: `value` is its XML)
    staff: int
    at: int                          # ticks
    value: str
    velocity: int = 0                # of a dynamic: how loud it is played, 1 to 127; 0: the usual loudness of the sign
    look: tuple[tuple[str, str], ...] = ()   # choices about how it looks, (name, value) sorted by name (look.py)
    kept: tuple[str, ...] = ()       # of a chord symbol: elements that Clefcore does not understand (kept.py)


@dataclass(frozen=True, slots=True)
class Sound:
    """How a part is played where a file or the user says so; None (0 for the program) leaves it to
    Clefcore: the program of the instrument, and the usual volume and pan of the player."""
    program: int = 0                 # General MIDI, counted from 1 to 128 as in MusicXML
    volume: int | float | None = None        # 0 to 100, a percentage of the full volume
    pan: int | float | None = None   # -90 (left) to 90 (right); 0 is the middle, up to 180 behind


AUTOMATIC = Sound()


@dataclass(frozen=True, slots=True)
class Part:
    id: str
    name: str
    abbreviation: str
    instrument: str
    staves: int
    clefs: tuple[tuple[int, int, str], ...]   # (position in ticks, staff, clef), sorted
    events: tuple[Event, ...] = ()
    spans: tuple[Span, ...] = ()
    directions: tuple[Direction, ...] = ()
    tuplets: tuple[Tuplet, ...] = ()
    changes: tuple[tuple[int, str], ...] = ()   # (position in ticks, instrument), sorted: an instrument change within the part
    repeats: tuple[tuple[int, int], ...] = ()   # (bar index, number of bars) of a measure-repeat sign, sorted: a visual repeat, the music stays written out
    keys: tuple[tuple[int, Key | None], ...] = ()   # (bar index, concert key), sorted: a key of this part alone from that bar on; None follows the score's keys again
    transpositions: tuple[tuple[int, tuple[int, int]], ...] = ()   # (position in ticks, (steps, semitones) from written to sounding), sorted: another transposition than the instrument's, until the next one or a change of instrument
    sounds: tuple[tuple[int, Sound], ...] = ()   # (position in ticks, sound), sorted: how the part is played, until the next one or a change of instrument
    kit: tuple[tuple[int, str, str], ...] = ()   # (MIDI key, place, note head) of percussion sounds that are not written as usual, sorted
    lines: int = 0                   # staff lines; 0: those of the instrument
    written_keys: tuple[int, ...] = ()   # keys in fifths, 5 to 7 either way, that are written instead of those that sound alike: -5 for D flat, not C sharp; sorted
    _lanes: dict | None = field(default=None, init=False, repr=False, compare=False)   # built on first use

    def lane(self, staff: int, voice: int) -> tuple[Event, ...]:
        """The events of one staff and voice, by onset (grace notes in their order at it). Built for
        every lane at the first call and kept: a Part is immutable, and a change makes a new one."""
        lanes = self._lanes
        if lanes is None:
            grouped: dict[tuple[int, int], list[Event]] = {}
            for e in self.events:
                grouped.setdefault((e.staff, e.voice), []).append(e)
            lanes = {}
            for key, evs in grouped.items():
                if any(_lane_key(a) > _lane_key(b) for a, b in zip(evs, evs[1:])):
                    evs.sort(key=_lane_key)
                lanes[key] = (tuple(evs), [e.onset for e in evs])
            object.__setattr__(self, "_lanes", lanes)
        found = lanes.get((staff, voice))
        return found[0] if found else ()

    def window(self, staff: int, voice: int, start: int, end: int) -> tuple[Event, ...]:
        """The events of one staff and voice with start <= onset < end."""
        events = self.lane(staff, voice)
        if not events:
            return ()
        onsets = self._lanes[(staff, voice)][1]
        i = bisect_left(onsets, start)
        return events[i:bisect_left(onsets, end, i)]

    @property
    def keyboard(self) -> bool:
        return self.staves == 2

    @property
    def staff_lines(self) -> int:
        if self.lines:
            return self.lines
        instrument = INSTRUMENTS.get(self.instrument)
        return instrument.lines if instrument else 5

    @property
    def unpitched(self) -> bool:
        """Whether the part has percussion instruments and sounds only: its staff has no key signature."""
        names = {self.instrument, *(name for _, name in self.changes)}
        return all(name in INSTRUMENTS and INSTRUMENTS[name].percussion for name in names) and all(h.pitch.drum for e in self.events for h in e.heads)

    def written_as(self, stroke: Pitch) -> tuple[str, str]:
        """(place, note head) of a percussion sound in this part."""
        return next(((place, head) for key, place, head in self.kit if key == stroke.midi), None) or usual(stroke.name, self.staff_lines)

    def place(self, h: Head) -> Pitch:
        """Where a note head stands: its pitch, or for a percussion sound the pitch of its place on the staff."""
        if not h.pitch.drum:
            return h.pitch
        own = next((v for k, v in h.look if k == "position"), "") if h.look else ""
        return parse_pitch_cached(own or self.written_as(h.pitch)[0])

    def shape(self, h: Head) -> str:
        """The note head drawn: its own, or the usual one of a percussion sound ("" for the normal one)."""
        if h.notehead or not h.pitch.drum:
            return "" if h.notehead == "normal" else h.notehead
        return self.written_as(h.pitch)[1]

    def clef_at(self, staff: int, pos: int) -> str:
        current = None
        for at, s, clef in self.clefs:
            if s == staff and at <= pos:
                current = clef
        return current or "treble"

    def instrument_at(self, pos: int) -> str:
        """The instrument in effect at a position: the last change at or before it, else the part's own."""
        if not self.changes:
            return self.instrument
        i = bisect_right(self.changes, pos, key=lambda row: row[0])
        return self.changes[i - 1][1] if i else self.instrument

    def transposition_at(self, pos: int) -> tuple[int, int]:
        """(steps, semitones) from written to sounding pitch at a position: the part's own, or that of
        the instrument in effect."""
        i = bisect_right(self.transpositions, pos, key=lambda row: row[0]) if self.transpositions else 0
        if i:
            j = bisect_right(self.changes, pos, key=lambda row: row[0])
            if not j or self.changes[j - 1][0] <= self.transpositions[i - 1][0]:
                return self.transpositions[i - 1][1]
        instrument = INSTRUMENTS.get(self.instrument_at(pos))
        return instrument.transposition if instrument else (0, 0)

    def sound_at(self, pos: int) -> Sound:
        """The sound the part has of its own at a position."""
        i = bisect_right(self.sounds, pos, key=lambda row: row[0]) if self.sounds else 0
        if not i:
            return AUTOMATIC
        j = bisect_right(self.changes, pos, key=lambda row: row[0])
        return self.sounds[i - 1][1] if not j or self.changes[j - 1][0] <= self.sounds[i - 1][0] else AUTOMATIC

    def own_key(self, index: int) -> Key | None:
        """The key this part alone has in a bar, or None when it follows the score's."""
        i = bisect_right(self.keys, index, key=lambda row: row[0])
        return self.keys[i - 1][1] if i else None


@dataclass(frozen=True, slots=True)
class Bar:
    number: int
    start: int                       # ticks
    length: int
    barline: str = "regular"
    repeat_start: bool = False
    repeat_end: int = 0              # times played; 0: no end repeat
    counted: bool = True             # False: left out of the printed bar numbers (addresses count it)
    system_break: bool = False       # a new system starts at this bar
    page_break: bool = False         # a new page starts at this bar
    end: int = field(init=False, repr=False, compare=False)   # start + length, precomputed

    def __post_init__(self) -> None:
        object.__setattr__(self, "end", self.start + self.length)


@dataclass(frozen=True, slots=True)
class Group:
    first: str                       # part ids, in score order
    last: str
    symbol: str = "bracket"          # bracket | brace | line | square
    name: str = ""
    barline: bool = True             # bar lines drawn through the group
    short: str = ""                  # the name on the systems after the first


@dataclass(frozen=True, slots=True)
class Volta:
    first: int                       # bar indices
    last: int
    numbers: tuple[int, ...]
    open_end: bool = False           # no hook at the end (usually the last ending)
    text: str = ""                   # what it says, when not its numbers


@dataclass(frozen=True, slots=True)
class Jump:
    bar: int                         # bar index
    kind: str                        # MARKERS at the bar start, JUMPS at its end
    name: str = ""                   # of a segno or coda where there are more, and of the one that a D.S. or To Coda goes to


@dataclass(frozen=True, slots=True)
class Movement:
    title: str
    first: int                       # bar index where the movement begins; numbering restarts here


@dataclass(frozen=True, slots=True)
class Tempo:
    at: int                          # ticks
    bpm: Fraction
    unit: Q = Q(1)                   # beat unit of the metronome mark, in quarters
    text: str = ""
    playback_only: bool = False  # no printed metronome
    shown: str = ""                  # what the mark prints instead of `bpm`, which is played: "c. 96", "60-72", "(92)"
    old_unit: Q | None = None        # a metric modulation prints `old_unit = unit`, the note value before and after it, and no
                                     # number: `bpm` follows from the tempo before (follow_tempos)
    own: bool = False                # of a metric modulation: `bpm` is its own, as a file plays it, and does not follow

    @property
    def printed(self) -> str:
        """What stands after the note value of the mark."""
        return self.shown or f"{float(self.bpm):g}"

    @property
    def plays_otherwise(self) -> bool:
        """Whether the number of the mark is not the tempo that is played."""
        return bool(self.shown) and mark_number(self.shown) != self.bpm


def follow_tempos(tempos: tuple[Tempo, ...]) -> tuple[Tempo, ...]:
    """The marks in order, each metric modulation with the tempo that the one before it gives: at 60 for a dotted quarter,
    1/4. = 1/4 goes on at 60 for a quarter. Without a mark before it, the tempo is the 120 quarters a minute that are played."""
    if not any(t.old_unit for t in tempos):
        return tempos
    out, pace = [], Q(120)                               # quarters a minute
    for t in tempos:
        if t.old_unit and t.bpm == pace / t.old_unit:
            t = replace(t, own=False) if t.own else t
        elif t.old_unit and not t.own:
            t = replace(t, bpm=pace / t.old_unit)
        pace = t.bpm * t.unit
        out.append(t)
    return tuple(out) if any(a is not b for a, b in zip(out, tempos)) else tempos


def plain_tempos(tempos) -> tuple[Tempo, ...]:
    """The marks, where a metric modulation that no longer follows from the one before it is a mark of the same tempo."""
    out, pace = [], None
    for t in tempos:
        if t.old_unit and (pace is None or not t.own and t.bpm * t.old_unit != pace):
            t = replace(t, old_unit=None, own=False)
        pace = t.bpm * t.unit
        out.append(t)
    return tuple(out)


LONGEST_MARK = 100                   # characters of `Tempo.shown`


def mark_number(text: str) -> Fraction | None:
    """The first number of a metronome mark in words: 96 in "c. 96"."""
    found = re.search(r"\d+([.,]\d+)?", text)
    return Fraction(found[0].replace(",", ".")) if found else None


class BarIndex:
    """Lookups over contiguous bars by binary search: which bar holds a position, and events
    grouped by bar. The shared kernel of show, validate, export and import.

    Bars of a score start at ticks (ints). The importers' bars, still in quarters (Fractions),
    are searched on floats first, which is much cheaper than comparing Fractions; exact
    comparisons then correct the answer."""
    __slots__ = ("bars", "starts", "floats")

    def __init__(self, bars):
        self.bars = bars
        self.starts = [b.start for b in bars]
        self.floats = None if all(type(x) is int for x in self.starts) else [float(x) for x in self.starts]

    def _floor(self, at) -> int:
        """The last k with starts[k] <= at, or -1."""
        if self.floats is None:
            return bisect_right(self.starts, at) - 1
        starts = self.starts
        k = bisect_right(self.floats, float(at)) - 1
        while k >= 0 and starts[k] > at:
            k -= 1
        while k + 1 < len(starts) and starts[k + 1] <= at:
            k += 1
        return k

    def of(self, at: int) -> int | None:
        """The index of the bar that holds a position, or None outside the bars."""
        k = self._floor(at)
        return k if k >= 0 and at < self.bars[k].end else None

    def bucket(self, items, at=lambda x: x.onset) -> list[list]:
        """Items grouped by the bar of `at(item)`, keeping their order; items outside are left out."""
        out: list[list] = [[] for _ in self.bars]
        for x in items:
            k = self.of(at(x))
            if k is not None:
                out[k].append(x)
        return out


def _change_positions(changes) -> tuple[int, ...] | None:
    positions = tuple(i for i, _ in changes)
    return positions if all(a <= b for a, b in zip(positions, positions[1:])) else None


@dataclass(frozen=True)
class Score:
    meta: tuple[tuple[str, str], ...]
    parts: tuple[Part, ...]
    bars: tuple[Bar, ...]
    meters: tuple[tuple[int, Meter], ...]       # (bar index, meter)
    keys: tuple[tuple[int, Key], ...]           # (bar index, concert key)
    tempos: tuple[Tempo, ...] = ()
    rehearsal: tuple[tuple[int, str], ...] = ()
    next_id: int = 1
    groups: tuple[Group, ...] = ()
    voltas: tuple[Volta, ...] = ()
    jumps: tuple[Jump, ...] = ()
    tpq: int = 1                                # ticks per quarter note
    movements: tuple[Movement, ...] = ()        # titled sections by bar index; bar numbering restarts
    concert: bool = False                       # drawn and exported at concert pitch; the parts stay as their players read them

    # ---- time ----
    def ticks(self, quarters) -> int:
        """A time in quarters (Fraction, int) as ticks. Exact or refused: a value that is not a
        whole number of ticks raises Resolution, and the edit runs again on a finer score."""
        if type(quarters) is int:
            return quarters * self.tpq
        # A reduced fraction fits exactly when its denominator divides tpq.
        scale, remainder = divmod(self.tpq, quarters.denominator)
        if remainder:
            raise Resolution(quarters.denominator // gcd(self.tpq, quarters.denominator))
        return quarters.numerator * scale

    def quarters(self, ticks: int) -> Fraction:
        """Ticks as an exact Fraction of a quarter note."""
        return Fraction(ticks, self.tpq)

    def fit(self, *quarters) -> "Score":
        """The score at a resolution where every value given (in quarters) is whole ticks."""
        need = needed_tpq(self.tpq, quarters)
        return self if need == self.tpq else rescale(self, need // self.tpq)

    # ---- lookups ----
    def meta_value(self, name: str) -> str:
        return dict(self.meta).get(name, "")

    @cached_property
    def returns(self) -> tuple[tuple[int, int], ...]:
        """In a score with its repeats written out by `unfold`, where the music goes back: (time, the time that bar was first played). Not saved."""
        return ()

    @cached_property
    def _meter_positions(self) -> tuple[int, ...] | None:
        return _change_positions(self.meters)

    @cached_property
    def _key_positions(self) -> tuple[int, ...] | None:
        return _change_positions(self.keys)

    def full_bar(self, index: int) -> Q:
        """The length of a full bar there in ticks (a Fraction if the grid is too coarse): in a free meter, of the bar itself."""
        meter = self.meter_at(index)
        return self.bars[index].length if meter.free else meter.length * self.tpq

    def meter_at(self, index: int) -> Meter:
        if len(self.meters) == 1:
            return self.meters[0][1]
        positions = self._meter_positions
        if positions is not None:
            return self.meters[max(0, bisect_right(positions, index) - 1)][1]
        current = self.meters[0][1]
        for i, m in self.meters:
            if i <= index:
                current = m
        return current

    def key_at(self, index: int) -> Key:
        if not self.keys:
            return Key(0)
        if len(self.keys) == 1:
            return self.keys[0][1]
        positions = self._key_positions
        if positions is not None:
            return self.keys[max(0, bisect_right(positions, index) - 1)][1]
        current = self.keys[0][1]
        for i, k in self.keys:
            if i <= index:
                current = k
        return current

    def key_of(self, part: Part, index: int) -> Key:
        """The concert key of a part in a bar: its own when it has one, else the score's."""
        return (part.own_key(index) if part.keys else None) or self.key_at(index)

    def written_key(self, part: Part, index: int) -> Key:
        """The key that is written for a part in a bar, for the instrument in effect where the bar starts."""
        return written_key(self.key_of(part, index), part.transposition_at(self.bars[index].start), part.written_keys)

    def keys_of(self, part: Part) -> tuple[tuple[int, Key], ...]:
        """The (bar index, concert key) changes of a part: the score's, and its own where it has them."""
        if not part.keys:
            return self.keys
        own = {i for i, _ in part.keys}
        at = own | {i for i, _ in self.keys if part.own_key(i) is None}
        return tuple((i, self.key_of(part, i)) for i in sorted(at))

    # Indexes, built on first use. A Score is immutable, so they never go stale: a change makes a
    # new Score, and derive() passes on only the indexes the change cannot affect.
    @cached_property
    def _parts_by_id(self) -> dict[str, Part]:
        return {p.id: p for p in self.parts}

    @cached_property
    def _bar_numbers(self) -> dict[int, int]:
        return {b.number: i for i, b in enumerate(self.bars)}

    @cached_property
    def bar_index_(self) -> BarIndex:
        return BarIndex(self.bars)

    @cached_property
    def _bar_events(self) -> dict[str, list[list[Event]]]:
        return {}

    @cached_property
    def part_checks_(self) -> dict[str, tuple]:
        """validate's results by part id: (part, issues, ids), valid while the part and the bars
        are the same objects."""
        return {}

    def ready_bar_events(self, pid: str) -> list[list[Event]] | None:
        """Return already grouped events without building the index. Treat as read-only."""
        return self.__dict__.get("_bar_events", {}).get(pid)

    def bar_events(self, pid: str) -> list[list[Event]]:
        """The events of a part grouped by bar index (computed once per score and part)."""
        found = self._bar_events.get(pid)
        if found is None:
            found = self._bar_events[pid] = self.bar_index_.bucket(self.part(pid).events)
        return found

    def part(self, pid: str | None) -> Part:
        if pid is None:
            if len(self.parts) != 1:
                raise MusicError(f"this score has {len(self.parts)} parts; name one: "
                                 + ", ".join(p.id for p in self.parts))
            return self.parts[0]
        found = self._parts_by_id.get(pid)
        if found is None:
            raise MusicError(f"no part {pid!r}; parts: {', '.join(p.id for p in self.parts) or 'none'}")
        return found

    @property
    def has_pickup(self) -> bool:
        """The first bar is shorter than its meter. It is usually numbered 0, but keeps the number
        its source printed (often 1)."""
        return len(self.bars) > 1 and self.bars[0].length < self.full_bar(0)

    def printed_numbers(self) -> list[int | None]:
        """The number printed over each bar: bars not counted print none, and the count goes on
        after them. Each movement after the first bar counts from 1."""
        out, n = [], self.bars[0].number if self.bars else 1
        firsts = {m.first for m in self.movements if m.first}
        for i, b in enumerate(self.bars):
            if i in firsts:
                n = 1
            out.append(n if b.counted else None)
            n += b.counted
        return out

    def movement_at(self, index: int) -> Movement | None:
        """The movement a bar index falls in: the one that begins at or before it, the latest.
        None before the first movement begins."""
        found = None
        for m in self.movements:
            if m.first <= index and (found is None or m.first > found.first):
                found = m
        return found

    def local_numbers(self) -> list[int | None]:
        """The number each bar carries within its movement: numbering restarts at each movement's
        first bar. Bars before the first movement carry none."""
        return [None if (m := self.movement_at(i)) is None else i - m.first + 1
                for i in range(len(self.bars))]

    def bar_index(self, number: int) -> int:
        found = self._bar_numbers.get(number)
        if found is None:
            raise MusicError(f"no bar {number}; bars are {self.bars[0].number}-{self.bars[-1].number}"
                             if self.bars else "the score has no bars")
        return found

    def bar_of(self, pos: int) -> int:
        """The index of the bar that holds a position (the last bar for the end of the score)."""
        k = self.bar_index_.of(pos)
        if k is not None:
            return k
        if self.bars and pos == self.bars[-1].end:
            return len(self.bars) - 1
        raise MusicError("position outside the score")

    @property
    def end(self) -> int:
        return self.bars[-1].end if self.bars else 0

    def derive(self, **changes) -> Score:
        """replace(self, **changes), keeping the indexes that do not depend on what changed: those
        of the bars while the bars are the same, and the per-bar events of parts that are the
        same objects."""
        new = replace(self, **changes)
        mine, theirs = self.__dict__, new.__dict__
        for name, old, updated in (("_meter_positions", self.meters, new.meters),
                                   ("_key_positions", self.keys, new.keys)):
            if old is updated and name in mine:
                theirs[name] = mine[name]
        same_bars = new.bars is self.bars
        if same_bars:
            for name in ("_bar_numbers", "bar_index_", *(("returns",) if new.tpq == self.tpq else ())):
                if name in mine:
                    theirs[name] = mine[name]
        if same_bars and new.tpq == self.tpq and mine.get("part_checks_"):
            theirs["part_checks_"] = dict(mine["part_checks_"])
        if new.parts is self.parts:
            if "_parts_by_id" in mine:
                theirs["_parts_by_id"] = mine["_parts_by_id"]
            if same_bars and "_bar_events" in mine:
                theirs["_bar_events"] = mine["_bar_events"]
        elif same_bars and mine.get("_bar_events"):
            kept = {p.id for p in new.parts
                    if p.id in mine["_bar_events"] and (old := self._parts_by_id.get(p.id)) is not None
                    and old.events is p.events}
            theirs["_bar_events"] = {k: v for k, v in mine["_bar_events"].items() if k in kept}
        return new

    def with_part(self, part: Part) -> Score:
        return self.derive(parts=tuple(part if p.id == part.id else p for p in self.parts))

    def new_ids(self, prefix: str = "", count: int = 1) -> tuple[Score, list[int]]:
        """`count` new ids from the score's counter. The prefix is only for the reader: an id is
        a number, and its letter in text comes from the kind of object (id_text)."""
        ids = list(range(self.next_id, self.next_id + count))
        return self.derive(next_id=self.next_id + count), ids


# ---- construction ---------------------------------------------------------------------------

def part_id(score_parts: tuple[Part, ...], instrument: str) -> str:
    base = instrument.split("-")[0]
    taken = {p.id for p in score_parts}
    if base not in taken:
        return base
    n = 2
    while f"{base}{n}" in taken:
        n += 1
    return f"{base}{n}"


def make_part(parts: tuple[Part, ...], instrument: str, name: str = "", pid: str = "") -> Part:
    if instrument not in INSTRUMENTS:
        raise MusicError(f"unknown instrument {instrument!r}; see `clefcore instruments`")
    inst = INSTRUMENTS[instrument]
    pid = pid or part_id(parts, instrument)
    if any(p.id == pid for p in parts):
        raise MusicError(f"a part {pid!r} exists already")
    if not pid.replace("-", "").isalnum() or not pid[0].isalpha() or "." in pid:
        raise MusicError(f"bad part id {pid!r}: use letters and digits, starting with a letter")
    clefs = tuple((0, s + 1, c) for s, c in enumerate(inst.clefs))
    return Part(pid, name or inst.name, inst.abbreviation, instrument, inst.staves, clefs)


def new_score(meter: Meter, key: Key, bars: int = 1, instruments: tuple[str, ...] = ("piano",),
              pickup: Q | None = None, meta: dict[str, str] | None = None) -> Score:
    if bars < 1 or bars > 10000:
        raise MusicError("the number of bars must be between 1 and 10000")
    layout = []
    tpq = needed_tpq(1, (meter.beat, pickup or Q(0)))
    start = 0
    if pickup:
        if not 0 < pickup < meter.length:
            raise MusicError("a pickup must be shorter than a full bar")
        layout.append(Bar(0, start, int(pickup * tpq)))
        start += int(pickup * tpq)
    full = int(meter.length * tpq)
    for n in range(1, bars + 1):
        layout.append(Bar(n, start, full))
        start += full
    parts: tuple[Part, ...] = ()
    for inst in instruments:
        parts += (make_part(parts, inst),)
    score = Score(tuple(sorted((k, v) for k, v in (meta or {}).items() if v)), parts, tuple(layout),
                  ((0, meter),), ((0, key),), tpq=tpq)
    from .change import fill_rests           # imported here: change depends on model
    for p in score.parts:
        for staff in range(1, p.staves + 1):
            score = fill_rests(score, p.id, staff, 1, 0, len(score.bars) - 1)
    return score


def rescale(score: Score, factor: int, convert: bool = False, divisor: int = 1) -> Score:
    """The same score with `factor` times more ticks per quarter: every time multiplied, exactly.
    With `convert`, also when factor is 1: times given as Fractions become ints.
    `divisor` divides every time after that, which must be exact (from_grid checks it)."""
    if factor == 1 and not convert:
        return score
    if score.tpq * factor // divisor > MAX_TPQ:
        raise MusicError("these lengths need a finer time grid than clefcore allows")
    memo: dict = {}

    def k(x) -> int:                                # x * factor as an int, exact or refused
        if type(x) is not int:                      # a Fraction: dividing is faster than finding it in memo
            y, rest = divmod(x.numerator * factor, x.denominator)
            if rest:
                raise MusicError(f"the time {x} is not a whole number of ticks at the new resolution")
            return tick(y)                          # equal times share one int object
        found = memo.get(x)
        if found is None:
            found = memo[x] = tick(x * factor // divisor)
        return found

    def event(e: Event) -> Event:                   # positional: much faster than replace()
        return Event(e.id, e.staff, e.voice, k(e.onset), k(e.duration), e.heads, e.marks, e.grace,
                     None if e.display is None else k(e.display), e.whole_bar, e.hidden, e.lyrics, e.look, e.kept)

    parts = tuple(replace(p, clefs=tuple((k(a), st, c) for a, st, c in p.clefs),
                          events=tuple(event(e) for e in p.events),
                          spans=tuple(replace(x, start=k(x.start), end=k(x.end)) for x in p.spans),
                          directions=tuple(replace(d, at=k(d.at)) for d in p.directions),
                          tuplets=tuple(replace(t, start=k(t.start), end=k(t.end)) for t in p.tuplets),
                          changes=tuple((k(a), i) for a, i in p.changes),
                          transpositions=tuple((k(a), t) for a, t in p.transpositions),
                          sounds=tuple((k(a), x) for a, x in p.sounds))
                  for p in score.parts)
    return replace(score, parts=parts, bars=tuple(replace(b, start=k(b.start), length=k(b.length)) for b in score.bars),
                   tempos=tuple(replace(t, at=k(t.at)) for t in score.tempos), tpq=score.tpq * factor // divisor)


def same_grid(a: Score, b: Score) -> tuple[Score, Score]:
    """Two scores at one resolution (ticks per quarter), so that their times compare."""
    if a.tpq == b.tpq:
        return a, b
    n = lcm(a.tpq, b.tpq)
    return rescale(a, n // a.tpq), rescale(b, n // b.tpq)


def from_quarters(score: Score) -> Score:
    """A score built with times in quarters (Fractions, tpq 1), as importers build it, in ticks:
    the resolution is the least common multiple of the denominators of its times, so the
    conversion is exact; check_ticks confirms it."""
    times = [b.start for b in score.bars] + [b.length for b in score.bars] + [t.at for t in score.tempos]
    for p in score.parts:
        times += [a for a, _, _ in p.clefs] + [x for e in p.events for x in (e.onset, e.duration)]
        times += [e.display for e in p.events if e.display is not None]
        times += [x for s in p.spans for x in (s.start, s.end)] + [d.at for d in p.directions]
        times += [x for t in p.tuplets for x in (t.start, t.end)]
        times += [a for a, _ in p.changes] + [a for a, _ in p.transpositions] + [a for a, _ in p.sounds]
    times += [m.beat for _, m in score.meters]      # a beat of every meter is whole ticks
    tpq = needed_tpq(1, times)
    out = rescale(replace(score, tpq=1), tpq, convert=True)
    bad = check_ticks(out)
    if bad:
        raise MusicError(f"times that are not whole ticks after conversion: {', '.join(bad[:3])}")
    return out


def from_grid(score: Score) -> Score:
    """A score built in whole ticks of a fine grid, at the coarsest resolution that holds its times."""
    times = {b.start for b in score.bars} | {b.length for b in score.bars} | {t.at for t in score.tempos}
    for p in score.parts:
        times.update(a for a, _, _ in p.clefs)
        times.update(e.onset for e in p.events)
        times.update(e.duration for e in p.events)
        times.update(e.display for e in p.events if e.display is not None)
        times.update(x for s in p.spans for x in (s.start, s.end))
        times.update(d.at for d in p.directions)
        times.update(x for t in p.tuplets for x in (t.start, t.end))
        times.update(a for a, _ in p.changes)
        times.update(a for a, _ in p.transpositions)
        times.update(a for a, _ in p.sounds)
    step = gcd(score.tpq, *times)
    tpq = needed_tpq(score.tpq // step, [m.beat for _, m in score.meters])      # a beat of every meter is whole ticks
    out = rescale(score, tpq, convert=True, divisor=score.tpq)
    bad = check_ticks(out)
    if bad:
        raise MusicError(f"times that are not whole ticks after conversion: {', '.join(bad[:3])}")
    return out


_ID_TEXT: dict[tuple[str, int], str] = {}


def id_text(prefix: str, number: int) -> str:
    """An id as files and messages write it: a letter for the kind of object and six or more
    digits (n000123). The letters: e an event with notes, r a rest, n a note head, s a span,
    d a direction, t a tuplet."""
    key = (prefix, number)
    found = _ID_TEXT.get(key)
    if found is None:
        if len(_ID_TEXT) > 1 << 18:
            _ID_TEXT.clear()
        found = _ID_TEXT[key] = f"{prefix}{number:06d}"
    return found


def event_id(e: "Event") -> str:
    return id_text("e" if e.heads else "r", e.id)


@lru_cache(maxsize=1 << 16)
def id_number(text: Any) -> int:
    """The number of an id written as text (n000123 -> 123); refused unless a letter and digits."""
    if isinstance(text, str) and len(text) > 1 and text[0].isalpha() and text[1:].isdigit():
        return int(text[1:])
    raise MusicError(f"bad id {text!r}: a letter and digits, e.g. n000123")


def check_ticks(score: Score) -> list[str]:
    """Every time of the score that is not an int (a Fraction or a float left by mistake): the
    invariant that keeps ticks and quarters from being mixed."""
    bad = []
    put = lambda where, x: bad.append(where) if type(x) is not int else None  # noqa: E731
    for b in score.bars:
        put(f"bar {b.number}", b.start), put(f"bar {b.number}", b.length)
    for t in score.tempos:
        put("tempo", t.at)
    for p in score.parts:
        for a, _, _ in p.clefs:
            put(f"{p.id} clef", a)
        for e in p.events:
            put(f"{p.id} {e.id}", e.onset), put(f"{p.id} {e.id}", e.duration)
            if e.display is not None:
                put(f"{p.id} {e.id}", e.display)
        for x in p.spans:
            put(f"{p.id} {x.id}", x.start), put(f"{p.id} {x.id}", x.end)
        for d in p.directions:
            put(f"{p.id} {d.id}", d.at)
        for a, _ in p.sounds:
            put(f"{p.id} sound", a)
        for t in p.tuplets:
            put(f"{p.id} {t.id}", t.start), put(f"{p.id} {t.id}", t.end)
    if type(score.tpq) is not int or score.tpq < 1:
        bad.append("ticks per quarter")
    return bad


# ---- canonical JSON -------------------------------------------------------------------

def _q(x: Q) -> str:
    return f"{x.numerator}/{x.denominator}" if x.denominator != 1 else str(x.numerator)


@lru_cache(maxsize=1 << 16)
def _t(ticks: int, tpq: int) -> str:
    """Ticks as the text of a fraction of a quarter, as files write times."""
    return _q(Fraction(ticks, tpq))


@lru_cache(maxsize=1 << 16)
def _fraction(s: Any) -> Q:
    """A Fraction from its JSON text, cached."""
    return Fraction(str(s))


_f = _fraction


def to_dict(score: Score) -> dict:
    """The score as a new clefcore/1 document (the caller may change it)."""
    return _to_dict(score, None)


def document(score: Score, previous: Score | None = None) -> dict:
    """The score's clefcore/1 document, built once per score and shared: never change it. With a
    previous score whose document exists, the parts and events that are the same objects reuse
    their dicts, so building is cheap after a small edit and make_patch skips them by identity."""
    found = score.__dict__.get("_doc")
    if found is None:
        found = score.__dict__["_doc"] = _to_dict(score, previous)
    return found


def _to_dict(score: Score, previous: Score | None) -> dict:
    old_parts: dict[int, dict] = {}
    old_events: dict[int, dict] = {}
    prev_doc = previous.__dict__.get("_doc") if previous is not None else None
    if prev_doc is not None:
        mine = {id(p) for p in score.parts}
        by_pid = {p.id: p for p in score.parts}
        for p, pd in zip(previous.parts, prev_doc["parts"]):
            if id(p) in mine:
                old_parts[id(p)] = pd
            elif p.id in by_pid:
                old_events.update((id(e), d) for e, d in zip(p.events, pd["events"]))

    if previous is not None and previous.tpq != score.tpq:
        old_parts, old_events = {}, {}               # times of a rescaled score are other ints
    tpq = score.tpq

    def ev(e: Event) -> dict:
        found = old_events.get(id(e))
        if found is not None:
            return found
        return _event_dict(e, tpq)

    def part(p: Part) -> dict:
        found = old_parts.get(id(p))
        if found is not None:
            return found
        return _part_dict(p, ev, tpq)

    return _score_dict(score, part)


def look_of(d: dict) -> tuple[tuple[str, str], ...]:
    """The choices about the look of an object, from its JSON."""
    return tuple(sorted(d["look"].items())) if "look" in d else ()


def _event_dict(e: Event, tpq: int) -> dict:
    d: dict[str, Any] = {"id": event_id(e), "staff": e.staff, "voice": e.voice, "onset": _t(e.onset, tpq),
                         "duration": _t(e.duration, tpq)}
    if e.heads:
        d["heads"] = [{"id": id_text("n", h.id), "pitch": h.pitch.name, **({"tie": True} if h.tie else {}),
                       **({"tie_to": [h.tie_staff, h.tie_voice]} if h.tie and (h.tie_staff or h.tie_voice) else {}),
                       **({"courtesy": h.courtesy} if h.courtesy else {}),
                       **({"notehead": h.notehead} if h.notehead else {}),
                       **({"fingering": h.fingering} if h.fingering else {}),
                       **({"velocity": h.velocity} if h.velocity else {}),
                       **({"tie_stop": True} if h.tie_stop else {}),
                       **({"tie_open": True} if h.tie_open else {}),
                       **({"look": dict(h.look)} if h.look else {})}
                      for h in e.heads]
    if e.marks:
        d["marks"] = list(e.marks)
    if e.grace:
        d["grace"] = e.grace
    if e.display is not None:
        d["display"] = _t(e.display, tpq)
    if e.whole_bar:
        d["whole_bar"] = True
    if e.hidden:
        d["hidden"] = True
    if e.lyrics:
        d["lyrics"] = [{"verse": x.verse, "text": x.text, "syllabic": x.syllabic,
                        **({"extend": True} if x.extend else {})} for x in e.lyrics]
    if e.look:
        d["look"] = dict(e.look)
    return d


def _kept_dict(p: Part, tpq: int) -> dict:
    from .kept import has_kept, to_json
    return to_json(p, id_text, lambda t: _t(t, tpq)) if has_kept(p) else {}


def _part_dict(p: Part, ev, tpq: int) -> dict:
    return {
        "id": p.id, "name": p.name, "abbreviation": p.abbreviation, "instrument": p.instrument,
        "staves": p.staves,
        "clefs": [{"at": _t(a, tpq), "staff": s, "clef": c} for a, s, c in p.clefs],
        "events": [ev(e) for e in p.events],
        "spans": [{"id": id_text("s", s.id), "kind": s.kind, "staff": s.staff, "voice": s.voice, "start": _t(s.start, tpq),
                   "end": _t(s.end, tpq), **({"end_staff": s.end_staff} if s.end_staff else {}),
                   **({"end_voice": s.end_voice} if s.end_voice else {}),
                   **({"from_grace": True} if s.from_grace else {}),
                   **({"to_grace": True} if s.to_grace else {}),
                   **({"text": s.text} if s.text else {}),
                   **({"look": dict(s.look)} if s.look else {})} for s in p.spans],
        "directions": [{"id": id_text("d", d.id), "kind": d.kind, "staff": d.staff, "at": _t(d.at, tpq), "value": d.value,
                        **({"velocity": d.velocity} if d.velocity else {}),
                        **({"look": dict(d.look)} if d.look else {})}
                       for d in p.directions if d.kind != "kept"],
        **({"kept": kept} if (kept := _kept_dict(p, tpq)) else {}),
        **({"tuplets": [{"id": id_text("t", t.id), "staff": t.staff, "voice": t.voice, "start": _t(t.start, tpq),
                         "end": _t(t.end, tpq),
                         "actual": t.actual, "normal": t.normal} for t in p.tuplets]} if p.tuplets else {}),
        **({"changes": [{"at": _t(a, tpq), "instrument": i} for a, i in p.changes]} if p.changes else {}),
        **({"repeats": [{"bar": i, "bars": n} for i, n in p.repeats]} if p.repeats else {}),
        **({"keys": [{"bar": i, **({"fifths": k.fifths, "mode": k.mode, **({"forced": True} if k.forced else {}), **({"hidden": True} if k.hidden else {})} if k else {})} for i, k in p.keys]} if p.keys else {}),
        **({"transpositions": [{"at": _t(a, tpq), "steps": steps, "semitones": semis} for a, (steps, semis) in p.transpositions]}
           if p.transpositions else {}),
        **({"sounds": [{"at": _t(a, tpq), **sound_dict(x)} for a, x in p.sounds]} if p.sounds else {}),
        **({"kit": [{"sound": drum_name(key), "place": place, **({"head": head} if head else {})} for key, place, head in p.kit]}
           if p.kit else {}),
        **({"lines": p.lines} if p.lines else {}),
        **({"written_keys": list(p.written_keys)} if p.written_keys else {}),
    }


def _score_dict(score: Score, part) -> dict:
    tpq = score.tpq
    return {
        "format": "clefcore/1",
        "meta": dict(score.meta),
        "bars": [{"number": b.number, "start": _t(b.start, tpq), "length": _t(b.length, tpq),
                  **({"barline": b.barline} if b.barline != "regular" else {}),
                  **({"repeat_start": True} if b.repeat_start else {}),
                  **({"repeat_end": b.repeat_end} if b.repeat_end else {}),
                  **({"counted": False} if not b.counted else {}),
                  **({"system_break": True} if b.system_break else {}),
                  **({"page_break": True} if b.page_break else {})} for b in score.bars],
        "groups": [{"first": g.first, "last": g.last, "symbol": g.symbol, "name": g.name, "barline": g.barline, **({"short": g.short} if g.short else {})}
                   for g in score.groups],
        "voltas": [{"first": v.first, "last": v.last, "numbers": list(v.numbers),
                    **({"open_end": True} if v.open_end else {}), **({"text": v.text} if v.text else {})} for v in score.voltas],
        "jumps": [{"bar": j.bar, "kind": j.kind, **({"name": j.name} if j.name else {})} for j in score.jumps],
        "meters": [{"bar": i, "meter": f"{m.numerator}/{m.denominator}", **({"symbol": m.symbol} if m.symbol else {}), **({"hidden": True} if m.hidden else {}), **({"forced": True} if m.forced else {}),
                    **({"groups": list(m.groups)} if len(m.groups) > 1 else {})}
                   for i, m in score.meters],
        "keys": [{"bar": i, "fifths": k.fifths, "mode": k.mode, **({"forced": True} if k.forced else {}), **({"hidden": True} if k.hidden else {})} for i, k in score.keys],
        "tempos": [{"at": _t(t.at, tpq), "bpm": _q(t.bpm), "unit": _q(t.unit), **({"text": t.text} if t.text else {}),
                    **({"playback_only": True} if t.playback_only else {}), **({"shown": t.shown} if t.shown else {}),
                    **({"old_unit": _q(t.old_unit)} if t.old_unit else {}), **({"own": True} if t.own else {})}
                   for t in score.tempos],
        "rehearsal": [{"bar": i, "text": t} for i, t in score.rehearsal],
        **({"movements": [{"title": m.title, "first": m.first} for m in score.movements]}
           if score.movements else {}),
        **({"concert": True} if score.concert else {}),
        "next_id": score.next_id,
        "parts": [part(p) for p in score.parts],
    }


def kept_notes(events: tuple[Event, ...], p: dict) -> tuple[Event, ...]:
    """The events with what the JSON of their part keeps for them."""
    notes = p.get("kept", {}).get("notes")
    if not notes or not events:
        return events
    from .kept import with_notes
    return with_notes(events, {id_number(k): tuple(v) for k, v in notes.items()})


def from_dict(d: dict) -> Score:
    from .pitch import parse_pitch_cached as parse_pitch

    if d.get("format") != "clefcore/1":
        raise MusicError(f"unsupported score format {d.get('format')!r}")
    num_den = lambda s: tuple(int(x) for x in s.split("/"))  # noqa: E731
    meters = tuple((m["bar"], Meter(*num_den(m["meter"]), m.get("symbol", ""), tuple(m.get("groups", ())), m.get("hidden", False), m.get("forced", False)))
                   for m in d["meters"])
    tpq = needed_tpq(1, chain((_fraction(x) for x in _time_texts(d)), (m.beat for _, m in meters)))

    def _f(text) -> int:                            # a time read as ticks, exact by construction of tpq
        return ticks_of(text, tpq)

    def ev(e: dict) -> Event:
        return Event(id_number(e["id"]), e["staff"], e["voice"], _f(e["onset"]), _f(e["duration"]),
                     tuple(Head(id_number(h["id"]), parse_pitch(h["pitch"]), h.get("tie", False), *h.get("tie_to", (0, 0)),
                                h.get("courtesy", ""), h.get("notehead", ""), h.get("fingering", ""),
                                h.get("velocity", 0), h.get("tie_stop", False), h.get("tie_open", False), look_of(h))
                           for h in e.get("heads", [])),
                     tuple(e.get("marks", [])), e.get("grace", ""),
                     _f(e["display"]) if "display" in e else None, e.get("whole_bar", False), e.get("hidden", False),
                     tuple(Lyric(x["verse"], x["text"], x.get("syllabic", "single"), x.get("extend", False))
                           for x in e.get("lyrics", [])), look_of(e))

    def directions(p: dict) -> tuple[Direction, ...]:
        kept = p.get("kept", {})
        notes = {k: tuple(v) for k, v in kept.get("notes", {}).items()}
        rows = [Direction(id_number(x["id"]), x["kind"], x["staff"], _f(x["at"]), x["value"], x.get("velocity", 0), look_of(x),
                          notes.get(x["id"], ())) for x in p["directions"]]
        if "places" in kept:
            rows += [Direction(id_number(x["id"]), "kept", x["staff"], _f(x["at"]), x["xml"]) for x in kept["places"]]
            rows.sort(key=lambda d: (d.at, d.staff, d.id))
        return tuple(rows)

    parts = tuple(Part(p["id"], p["name"], p["abbreviation"], p["instrument"], p["staves"],
                       tuple((_f(c["at"]), c["staff"], c["clef"]) for c in p["clefs"]),
                       kept_notes(tuple(ev(e) for e in p["events"]), p),
                       tuple(Span(id_number(s["id"]), s["kind"], s["staff"], s["voice"], _f(s["start"]), _f(s["end"]),
                                  s.get("end_staff", 0), s.get("end_voice", 0), s.get("from_grace", False),
                                  s.get("to_grace", False), s.get("text", ""), look_of(s))
                             for s in p["spans"]),
                       directions(p),
                       tuple(Tuplet(id_number(t["id"]), t["staff"], t["voice"], _f(t["start"]), _f(t["end"]), t["actual"],
                                    t["normal"]) for t in p.get("tuplets", [])),
                        tuple((_f(c["at"]), c["instrument"]) for c in p.get("changes", [])),
                        tuple((r["bar"], r["bars"]) for r in p.get("repeats", [])),
                       tuple((k["bar"], Key(k["fifths"], k["mode"], k.get("forced", False), k.get("hidden", False)) if "fifths" in k else None)
                             for k in p.get("keys", [])),
                       tuple((_f(t["at"]), (t["steps"], t["semitones"])) for t in p.get("transpositions", [])),
                       tuple((_f(x["at"]), Sound(x.get("program", 0), x.get("volume"), x.get("pan"))) for x in p.get("sounds", [])),
                       tuple(sorted((parse_pitch(x["sound"]).midi, x["place"], x.get("head", "")) for x in p.get("kit", []))),
                       p.get("lines", 0), tuple(p.get("written_keys", [])))
                  for p in d["parts"])
    return Score(
        tuple(sorted(d["meta"].items())), parts,
        tuple(Bar(b["number"], _f(b["start"]), _f(b["length"]), b.get("barline", "regular"),
                  b.get("repeat_start", False), b.get("repeat_end", 0), b.get("counted", True),
                  b.get("system_break", False), b.get("page_break", False)) for b in d["bars"]),
        meters,
        tuple((k["bar"], Key(k["fifths"], k["mode"], k.get("forced", False), k.get("hidden", False))) for k in d["keys"]),
        tuple(Tempo(_f(t["at"]), _fraction(t["bpm"]), _fraction(t["unit"]), t.get("text", ""),
                    t.get("playback_only", False), t.get("shown", ""), _fraction(t["old_unit"]) if "old_unit" in t else None, t.get("own", False)) for t in d["tempos"]),
        tuple((r["bar"], r["text"]) for r in d["rehearsal"]),
        d["next_id"],
        tuple(Group(g["first"], g["last"], g["symbol"], g.get("name", ""), g.get("barline", True), g.get("short", ""))
              for g in d.get("groups", [])),
        tuple(Volta(v["first"], v["last"], tuple(v["numbers"]), v.get("open_end", False), v.get("text", "")) for v in d.get("voltas", [])),
        tuple(Jump(j["bar"], j["kind"], j.get("name", "")) for j in d.get("jumps", [])), tpq,
        tuple(sorted((Movement(m["title"], m["first"]) for m in d.get("movements", [])),
                     key=lambda m: m.first)), d.get("concert", False))


def _time_texts(d: dict):
    """Every time of a clefcore/1 document, as written."""
    for b in d["bars"]:
        yield b["start"]
        yield b["length"]
    for t in d["tempos"]:
        yield t["at"]
    for p in d["parts"]:
        for c in p["clefs"]:
            yield c["at"]
        for e in p["events"]:
            yield e["onset"]
            yield e["duration"]
            if "display" in e:
                yield e["display"]
        for s in p["spans"]:
            yield s["start"]
            yield s["end"]
        for x in (*p["directions"], *p.get("kept", {}).get("places", ())):
            yield x["at"]
        for t in p.get("tuplets", []):
            yield t["start"]
            yield t["end"]


@lru_cache(maxsize=1 << 16)
def ticks_of(text: Any, tpq: int) -> int:
    """A time written as a fraction of a quarter, as ticks; refused unless exact."""
    x = _fraction(text)
    scale, remainder = divmod(tpq, x.denominator)
    if remainder:
        raise MusicError(f"the time {text} is not a whole number of ticks at {tpq} to the quarter")
    return tick(x.numerator * scale)


def canonical(score: Score) -> str:
    return json.dumps(document(score), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_bytes(score: Score) -> bytes:
    return canonical(score).encode("utf-8")


def score_hash(score: Score) -> str:
    return hashlib.sha256(canonical_bytes(score)).hexdigest()


def main_at(part: "Part") -> dict[tuple[int, int, int], "Event"]:
    """The main (non-grace) event of each lane at each onset: (staff, voice, onset) -> event."""
    return {(e.staff, e.voice, e.onset): e for e in part.events if not e.grace}


def tie_target(index: dict, e: "Event", h: "Head") -> "Event | None":
    """The event a tie lands on: the one that starts where `e` ends in the tie's lane (its own
    voice, or the staff and voice it names) and holds the same MIDI pitch; None if there is none."""
    staff, voice = h.tie_lane(e)
    b = index.get((staff, voice, e.end))
    return b if b is not None and any(x.pitch.midi == h.pitch.midi for x in b.heads) else None


def sorted_events(events) -> tuple[Event, ...]:
    # at one onset: grace notes before the note, the note, grace notes after it (lane_rank)
    return tuple(sorted(events, key=lambda e: (e.staff, e.voice, e.onset, lane_rank(e), e.id)))


def in_order(score: "Score") -> "Score":
    """The score with the events of each part voice by voice. Up to 0.3.0a1 `invert` and `merge` stored them bar by bar."""
    parts = []
    for p in score.parts:
        lanes = [(e.staff, e.voice) for e in p.events]
        parts.append(p if all(map(le, lanes, islice(lanes, 1, None))) else replace(p, events=sorted_events(p.events)))
    return score if all(map(is_, parts, score.parts)) else score.derive(parts=tuple(parts))


def only_parts(score: "Score", parts) -> "Score":
    """The score with the parts named only (all when none are named), and the part groups that
    still have both ends. One part taken out of a score at concert pitch is written for its player."""
    if not parts:
        return score
    unknown = [p for p in parts if p not in {x.id for x in score.parts}]
    if unknown:
        raise MusicError(f"no part {unknown[0]!r}; parts: {', '.join(p.id for p in score.parts)}")
    kept = tuple(p for p in score.parts if p.id in parts)
    ids = {p.id for p in kept}
    return replace(score, parts=kept, concert=score.concert and (len(kept) > 1 or len(score.parts) == 1), groups=tuple(g for g in score.groups if g.first in ids and g.last in ids))


def tidy_keys(keys) -> tuple[tuple[int, Key | None], ...]:
    """The keys of one part in order, the last one given for a bar counting, without the ones that
    change nothing."""
    out: list[tuple[int, Key | None]] = []
    for i, key in sorted(dict(keys).items()):
        if key != (out[-1][1] if out else None) or key and key.forced:
            out.append((i, key))
    return tuple(out)


def sound_dict(sound: Sound) -> dict:
    return {**({"program": sound.program} if sound.program else {}),
            **({"volume": sound.volume} if sound.volume is not None else {}),
            **({"pan": sound.pan} if sound.pan is not None else {})}


def tidy_part(part: Part) -> Part:
    """The part with its transpositions and sounds in order, the last one given for a position
    counting, without those that change nothing."""
    if part.sounds:
        rows, changed, now, kept = dict(part.sounds), {at for at, _ in part.changes}, AUTOMATIC, []
        for at in sorted(rows.keys() | changed):
            if at in changed:
                now = AUTOMATIC
            if at in rows and rows[at] != now:
                now = rows[at]
                kept.append((at, now))
        if tuple(kept) != part.sounds:
            part = replace(part, sounds=tuple(kept))
    if not part.transpositions:
        return part
    rows, changes = dict(part.transpositions), dict(part.changes)
    plain = lambda name: INSTRUMENTS[name].transposition if name in INSTRUMENTS else (0, 0)  # noqa: E731
    now, kept = plain(part.instrument), []
    for at in sorted(rows.keys() | changes.keys()):
        if at in changes:
            now = plain(changes[at])
        if at in rows and rows[at] != now:
            now = rows[at]
            kept.append((at, now))
    return replace(part, transpositions=tuple(kept))


def _excerpt_changes(changes, first: int, last: int):
    """The (bar index, value) changes inside bars first..last, re-indexed from 0, with the value
    in force at the first kept bar prepended when a change there does not already say it."""
    kept = [(k - first, v) for k, v in changes if first <= k <= last]
    before = [v for k, v in changes if k < first]
    if before and not (kept and kept[0][0] == 0):
        kept = [(0, before[-1])] + kept
    return tuple(kept)


def _excerpt_part(part: Part, start: int, end: int, first: int, last: int, ties: bool, whole: bool = False) -> Part:
    """One part's bars start..end, onsets shifted to the excerpt's start. With `ties`, a tie that
    ran into the excerpt from before it is marked on the note that receives it (tie_stop), and a
    tie that runs past the last bar keeps its start; without, ties are cut at the boundary. `whole`: the excerpt ends where the score does."""
    index = main_at(part)
    incoming: dict[tuple[int, int], bool] = {}
    if ties:
        for s in part.events:                      # a tie source before the excerpt, landing in it
            if s.onset < start:
                for hs in s.heads:
                    if hs.tie:
                        b = tie_target(index, s, hs)
                        if b is not None and start <= b.onset < end:
                            incoming[(b.id, hs.pitch.midi)] = True
    events = []
    for e in part.events:
        if start <= e.onset < end:
            heads = []
            for h in e.heads:
                if not ties and (h.tie_stop or h.tie_open):
                    h = replace(h, tie_stop=False, tie=h.tie and not h.tie_open, tie_open=False)
                if h.tie:
                    b = tie_target(index, e, h)
                    if b is not None and b.onset >= end:
                        h = replace(h, tie=ties, tie_open=ties)
                if (e.id, h.pitch.midi) in incoming:
                    h = replace(h, tie_stop=True)
                heads.append(h)
            events.append(replace(e, onset=e.onset - start, heads=tuple(heads)))
    clefs = [(a - start, s, c) for a, s, c in part.clefs if start <= a < end]
    for s in range(1, part.staves + 1):            # the clef in force where the excerpt opens
        if not any(a == 0 and cs == s for a, cs, _ in clefs):
            clefs.append((0, s, part.clef_at(s, start)))
    changes = [(at - start, name) for at, name in part.changes if start <= at < end]
    if part.instrument_at(start) != part.instrument and not (changes and changes[0][0] == 0):
        changes.insert(0, (0, part.instrument_at(start)))          # the instrument in effect where it opens
    from .kept import home
    spans = []
    for x in part.spans:                           # a span across the boundary is clipped to it; one from note to note is left out
        if x.kind in NOTE_SPANS and not (start <= x.start and x.end < end):
            continue
        a, b = max(x.start, start), min(x.end, end)
        if a < b:
            spans.append(replace(x, start=a - start, end=b - start))
    transpositions = [(max(at, start) - start, part.transposition_at(max(at, start))) for at, _ in part.transpositions if at < end]
    return tidy_part(replace(part,
                   transpositions=tuple(transpositions),
                   sounds=tuple((max(at, start) - start, part.sound_at(max(at, start))) for at, _ in part.sounds if at < end),
                   clefs=tuple(sorted(clefs)),
                   changes=tuple(changes),
                   events=tuple(events),
                   spans=tuple(spans),
                   directions=tuple(replace(d, at=d.at - start) for d in part.directions if start <= home(d) < end or whole and d.at == end),
                   tuplets=tuple(replace(t, start=t.start - start, end=t.end - start)
                                 for t in part.tuplets if start <= t.start < end),
                   repeats=tuple((max(a, first) - first, min(a + n, last + 1) - max(a, first))
                                 for a, n in part.repeats if a <= last and a + n > first),
                   keys=tidy_keys(_excerpt_changes(part.keys, first, last))))


def excerpt(score: Score, first: int, last: int, ties: bool = False) -> Score:
    """The bars `first` to `last` (bar numbers, both ends included) as a new score, starting at
    tick 0 and keeping the bars' numbers, so an excerpt still says which bars of the score it is.
    With `ties`, ties across the boundary stay open: a note the excerpt opens on, tied from an
    earlier bar, is marked as receiving a tie, and a tie that runs past the last bar keeps its
    start. Without `ties`, ties are cut at the boundary. A slur or another line between two notes stays only
    with both of them. Repeats, voltas, jumps and movements
    inside the range are kept; those outside are left out."""
    i, j = score.bar_index(first), score.bar_index(last)
    if j < i:
        raise MusicError(f"the excerpt's last bar {last} comes before its first {first}")
    start, end = score.bars[i].start, score.bars[j].end
    voltas = []
    for v in score.voltas:                         # a volta over the range keeps the bars inside it
        a, b = max(v.first, i), min(v.last, j)
        if a <= b:
            voltas.append(replace(v, first=a - i, last=b - i))
    tempos = []
    before = [t for t in score.tempos if t.at < start]
    inside = [t for t in score.tempos if start <= t.at < end]
    if before and not (inside and inside[0].at == start):   # the tempo in force where it opens
        tempos.append(replace(before[-1], at=0))
    tempos += [replace(t, at=t.at - start) for t in inside]
    from .kept import settle
    return settle(score, replace(score,
                   parts=tuple(_excerpt_part(p, start, end, i, j, ties, j == len(score.bars) - 1) for p in score.parts),
                   bars=tuple(replace(b, start=b.start - start) for b in score.bars[i:j + 1]),
                   meters=_excerpt_changes(score.meters, i, j),
                   keys=_excerpt_changes(score.keys, i, j),
                   tempos=plain_tempos(tempos),
                   voltas=tuple(sorted(voltas, key=lambda v: v.first)),
                   jumps=tuple(replace(x, bar=x.bar - i) for x in score.jumps if i <= x.bar <= j),
                   rehearsal=tuple((k - i, v) for k, v in score.rehearsal if i <= k <= j),
                   movements=tuple(replace(m, first=m.first - i) for m in score.movements
                                   if i <= m.first <= j)), pieces=False)[0]
