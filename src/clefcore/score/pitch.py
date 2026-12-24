"""Pitches with explicit spelling, intervals, keys, meters and clefs."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache

from .drums import DRUM_PATTERN, drum_key, drum_name

STEPS = "CDEFGAB"
BASE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
# qs, qf, tqs, tqf: a quarter sharp and flat, three quarters sharp and flat
ACCIDENTALS = {"bb": -2, "tqf": -1.5, "b": -1, "qf": -0.5, "n": 0, "": 0, "qs": 0.5, "#": 1, "tqs": 1.5, "##": 2}
ACC_TEXT = {-2: "bb", -1.5: "tqf", -1: "b", -0.5: "qf", 0: "", 0.5: "qs", 1: "#", 1.5: "tqs", 2: "##"}
ACC_PATTERN = "tqs|tqf|qs|qf|##|#|bb|b|n"
PITCH_PATTERN = rf"(?:[A-G](?:{ACC_PATTERN})?-?\d|{DRUM_PATTERN})"        # a pitch, or a sound without one: snare
_PITCH = re.compile(rf"^([A-G])({ACC_PATTERN})?(-?\d)$")


class MusicError(ValueError):
    """Invalid musical input; the message names the problem and, when possible, a fix."""


def whole(x: int | float) -> int | float:
    """A number of semitones as an int, unless it holds a quarter tone."""
    return int(x) if x == int(x) else x


@dataclass(frozen=True, order=True, slots=True)
class Pitch:
    step: str
    alter: int | float               # semitones: an int, or x.5 for a quarter tone, so equal sounds compare equal
    octave: int
    midi: int | float = field(init=False, repr=False, compare=False)    # precomputed: read on every comparison

    def __post_init__(self) -> None:
        if type(self.alter) is float:
            object.__setattr__(self, "alter", whole(self.alter))
        object.__setattr__(self, "midi", 12 * (self.octave + 1) + BASE[self.step] + self.alter)

    @property
    def drum(self) -> str:
        """The name of a percussion sound (see Stroke), "" for a pitch."""
        return ""

    @property
    def quarter_tone(self) -> bool:
        return type(self.alter) is float

    @property
    def name(self) -> str:
        return f"{self.step}{ACC_TEXT[self.alter]}{self.octave}"

    def __str__(self) -> str:
        return self.name

    def transpose(self, steps: int, semitones: int) -> Pitch:
        index = STEPS.index(self.step) + 7 * self.octave + steps
        step, octave = STEPS[index % 7], index // 7
        alter = self.midi + semitones - (12 * (octave + 1) + BASE[step])
        if abs(alter) > 2:
            raise MusicError(f"transposing {self.name} gives an alteration of {alter:+g}; use a different interval")
        return Pitch(step, alter, octave)


class Stroke(Pitch):
    """A sound of percussion, which has a name and no pitch: `snare`. It stands where a note has its pitch. Its
    `midi` is its key in the drum map, so sounds compare, tie and sort as pitches do. It has no step: the place on
    the staff comes from the kit of the part (Part.place)."""
    __slots__ = ()

    def __init__(self, key: int) -> None:
        if not 0 <= key <= 127:
            raise MusicError(f"percussion sound {key} is outside MIDI 0-127")
        for name, value in (("step", ""), ("alter", 0), ("octave", key), ("midi", key)):
            object.__setattr__(self, name, value)

    @property
    def drum(self) -> str:
        return drum_name(self.octave)

    @property
    def name(self) -> str:
        return drum_name(self.octave)

    def __repr__(self) -> str:
        return f"Stroke({self.name})"

    def __reduce__(self):
        return Stroke, (self.octave,)

    def transpose(self, steps: int, semitones: int) -> Pitch:
        return self


def parse_pitch(text: str) -> Pitch:
    key = drum_key(text)
    if key is not None:
        return Stroke(key)
    m = _PITCH.match(text)
    if not m:
        raise MusicError(f"bad pitch {text!r}: expected a step A-G, an optional accidental (#, ##, b, bb, n, "
                         f"or qs, qf, tqs, tqf for quarter tones) and an octave, e.g. C#4 or Bb3; or a percussion sound such as snare")
    pitch = Pitch(m.group(1), ACCIDENTALS[m.group(2) or ""], int(m.group(3)))
    if not 0 <= pitch.midi <= 127:
        raise MusicError(f"pitch {text} is outside MIDI 0-127")
    return pitch


# ---- intervals ------------------------------------------------------------------------------

_PERFECT = {1: 0, 4: 5, 5: 7, 8: 12}
_MAJOR = {2: 2, 3: 4, 6: 9, 7: 11}
_INTERVAL = re.compile(r"^(P|M|m|A|d)(\d{1,2})$")


@lru_cache(maxsize=4096)
def parse_pitch_cached(text: str) -> Pitch:
    """parse_pitch for reading documents: pitches are immutable, so equal ones share an object."""
    return parse_pitch(text)


def parse_interval(text: str) -> tuple[int, int]:
    """'M2' -> (1 step, 2 semitones). Compound intervals (M9, P12) are allowed."""
    m = _INTERVAL.match(text)
    if not m:
        raise MusicError(f"bad interval {text!r}: expected a quality P, M, m, A or d and a number, e.g. M2, P5, m3")
    quality, number = m.group(1), int(m.group(2))
    if number < 1:
        raise MusicError(f"bad interval {text!r}")
    octaves, simple = divmod(number - 1, 7)
    simple += 1
    if simple in _PERFECT:
        base = _PERFECT[simple]
        delta = {"P": 0, "A": 1, "d": -1}.get(quality)
    else:
        base = _MAJOR[simple]
        delta = {"M": 0, "m": -1, "A": 1, "d": -2}.get(quality)
    if delta is None:
        raise MusicError(f"bad interval {text!r}: {quality} does not apply to a {simple}")
    return number - 1, base + delta + 12 * octaves


# ---- keys ---------------------------------------------------------------------------------

MAJOR_KEYS = ["Cb", "Gb", "Db", "Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#"]
MINOR_KEYS = ["Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#", "G#", "D#", "A#"]
SHARP_ORDER = "FCGDAEB"


@dataclass(frozen=True)
class Key:
    fifths: int
    mode: str = "major"  # major | minor
    forced: bool = field(default=False, compare=False)  # printed also where it is in force already
    hidden: bool = False                                # in force, and not printed

    def same_as(self, other: "Key") -> bool:
        """The same key, printed or not."""
        return (self.fifths, self.mode) == (other.fifths, other.mode)

    @property
    def name(self) -> str:
        table = MAJOR_KEYS if self.mode == "major" else MINOR_KEYS
        return table[self.fifths + 7] + ("m" if self.mode == "minor" else "")

    @property
    def command(self) -> str:
        """The key as the command `key` takes it."""
        return self.name + (" --hidden" if self.hidden else "") + (" --force" if self.forced else "")

    def alter_of(self, step: str) -> int:
        if self.fifths > 0:
            return 1 if step in SHARP_ORDER[: self.fifths] else 0
        if self.fifths < 0:
            return -1 if step in SHARP_ORDER[::-1][: -self.fifths] else 0
        return 0


def parse_key(text: str) -> Key:
    """'D', 'Bbm', 'F#m', '-3', '2' (sharps)."""
    t = text.strip()
    if re.fullmatch(r"[+-]?\d", t):
        f = int(t)
        if -7 <= f <= 7:
            return Key(f)
    minor = t.endswith("m") and len(t) > 1
    root = t[:-1] if minor else t
    root = root[:1].upper() + root[1:]
    table = MINOR_KEYS if minor else MAJOR_KEYS
    if root in table:
        return Key(table.index(root) - 7, "minor" if minor else "major")
    raise MusicError(f"bad key {text!r}: use a name such as C, G, Bb, F#m, Ebm, or a number of sharps (-7..7)")


# ---- meters -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Meter:
    numerator: int
    denominator: int
    symbol: str = ""  # "" | common | cut | free (no meter: each bar lasts as long as its notes) | x (the same, printed as a large X)
    groups: tuple[int, ...] = ()  # additive beat groups (3+2+3/8); empty for a meter of one group
    hidden: bool = False  # in force, but not printed
    forced: bool = field(default=False, compare=False)  # printed also where it is in force already

    @property
    def free(self) -> bool:
        """Whether there is no meter. The numbers, 4/4, are then the beat of the addresses and the length of a new bar."""
        return self.symbol in ("free", "x")

    def same_as(self, other: "Meter") -> bool:
        """The same bars and beats, whatever is printed: C and 4/4, or a meter that is not printed."""
        return (self.numerator, self.denominator, self.groups, self.free) == (other.numerator, other.denominator, other.groups, other.free)

    @property
    def length(self) -> Fraction:  # in quarters
        return Fraction(4 * self.numerator, self.denominator)

    @property
    def beat(self) -> Fraction:  # the printed beat unit, in quarters
        return Fraction(4, self.denominator)

    @property
    def pulse(self) -> Fraction:
        """The beat as counted, in quarters: dotted in compound meters (6/8, 9/8, 12/8, 6/4),
        a half in cut time."""
        if self.symbol == "cut" or (self.numerator, self.denominator) == (2, 2):
            return Fraction(2)
        compound = self.numerator % 3 == 0 and self.numerator > 3
        return 3 * self.beat if compound else self.beat

    @property
    def text(self) -> str:
        if self.symbol in ("common", "cut"):
            return {"common": "C", "cut": "C|"}[self.symbol]
        if self.free:
            return "free" if self.symbol == "free" else "X"
        if len(self.groups) > 1:
            return "+".join(str(g) for g in self.groups) + f"/{self.denominator}"
        return f"{self.numerator}/{self.denominator}"

    @property
    def command(self) -> str:
        """The meter as the command `meter` takes it."""
        return self.text + (" --hidden" if self.hidden else "") + (" --force" if self.forced else "")


def parse_meter(text: str) -> Meter:
    t = text.strip()
    if t == "C":
        return Meter(4, 4, "common")
    if t == "C|":
        return Meter(2, 2, "cut")
    if t in ("free", "X"):
        return Meter(4, 4, "free" if t == "free" else "x")
    m = re.fullmatch(r"((?:\d{1,2}\+)*\d{1,2})/(1|2|4|8|16|32)", t)
    if m:
        groups = tuple(int(x) for x in m.group(1).split("+"))
        if min(groups) < 1:
            raise MusicError(f"bad meter {text!r}: beat groups must be positive")
        if len(groups) > 1:
            return Meter(sum(groups), int(m.group(2)), groups=groups)
        return Meter(groups[0], int(m.group(2)))
    raise MusicError(f"bad meter {text!r}: use e.g. 4/4, 3/4, 6/8, 3+2/8, C or C|; free or X for music without a meter")


# ---- clefs --------------------------------------------------------------------------------

CLEFS = {  # name -> (sign, line, octave change)
    "treble": ("G", 2, 0), "treble8vb": ("G", 2, -1), "treble8va": ("G", 2, 1),
    "bass": ("F", 4, 0), "bass8vb": ("F", 4, -1), "alto": ("C", 3, 0), "tenor": ("C", 4, 0),
    "soprano": ("C", 1, 0), "mezzo": ("C", 2, 0), "baritone": ("F", 3, 0),
    "bass8va": ("F", 4, 1), "treble15ma": ("G", 2, 2), "treble15mb": ("G", 2, -2),
    "bass15ma": ("F", 4, 2), "bass15mb": ("F", 4, -2),
    "french": ("G", 1, 0), "baritone-c": ("C", 5, 0), "subbass": ("F", 5, 0),
    "percussion": ("percussion", 2, 0),               # places are named as in the treble clef
}


def clef_place(clef: str) -> int:
    """The bottom line of a clef, counted in steps from C0."""
    sign, line, octaves = CLEFS[clef]
    step, octave = {"F": ("F", 3), "C": ("C", 4)}.get(sign, ("G", 4))
    return STEPS.index(step) + 7 * (octave + octaves) - 2 * (line - 1)


def parse_clef(text: str) -> str:
    if text not in CLEFS:
        raise MusicError(f"bad clef {text!r}: use one of {', '.join(CLEFS)}")
    return text


def written_key(key: Key, transposition: tuple[int, int], chosen: tuple[int, ...] = ()) -> Key:
    """The key written for an instrument that sounds `transposition` (steps, semitones) from its
    written notes; the concert key with the opposite transposition. A key of more than seven sharps or
    flats is written as the one that sounds alike: F# on a clarinet in B flat in A flat, not in G sharp.
    `chosen` are the keys, in fifths, that a part has instead of those that sound alike."""
    steps, semis = transposition
    fifths = key.fifths - 7 * semis + 12 * steps
    fifths = next((x for x in chosen if (x - fifths) % 12 == 0), (fifths + 7) % 12 - 7 if abs(fifths) > 7 else fifths)
    return key if fifths == key.fifths else Key(fifths, key.mode, hidden=key.hidden)
