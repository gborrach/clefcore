"""How lengths, beats and marks are written: the vocabulary that bar text (editing/cleftext.py), files,
messages and the drawn score share."""
from __future__ import annotations

import re
from fractions import Fraction

from .model import MARKS, Score
from .notation import plain
from .pitch import MusicError

Q = Fraction
MARK_SHORT = {"staccato": "stacc", "staccatissimo": "staccatiss", "tenuto": "ten", "accent": "acc",
              "marcato": "marc", "fermata": "ferm", "fermata-short": "ferm-short", "fermata-long": "ferm-long",
              "trill": "tr", "mordent": "mord", "upper-mordent": "prall",
              "inverted-turn": "invturn", "caesura": "caes", "caesura-thick": "caes-thick",
              "caesura-short": "caes-short", "caesura-curved": "caes-curved", "caesura-single": "caes-single", "arpeggio": "arp", "arpeggio-up": "arp-up",
              "arpeggio-down": "arp-down",
              "arpeggio-bracket": "arp-bracket", "arpeggio-across": "arp-across", "arpeggio-across-up": "arp-across-up",
              "arpeggio-across-down": "arp-across-down", "arpeggio-bracket-across": "arp-bracket-across", "tremolo1": "trem1", "tremolo2": "trem2", "tremolo3": "trem3", "tremolo4": "trem4", "harmonic": "harm",
              "up-bow": "upbow", "down-bow": "downbow", "open-string": "open", "snap-pizzicato": "snap", "soft-accent": "softacc", "spiccato": "spicc"}
MARK_ALIASES = {**{short: m for m, short in MARK_SHORT.items()}, **{m: m for m in MARKS}, "let-ring": "lv"}
_DUR = re.compile(r"^(\d+(?:/\d+)?)(\.{0,2})$")
GRACE_PREFIX = {"g": "acciaccatura", "G": "appoggiatura", "a": "after"}   # before the pitches
GRACE_TEXT = {v: k for k, v in GRACE_PREFIX.items()}
COURTESY_TEXT = {"": "", "cautionary": "?", "editorial": "??", "plain": "!"}
COURTESY = {text: kind for kind, text in COURTESY_TEXT.items()}


def decor_text(h) -> str:
    """What follows a head's pitch in bar text: ?, ?? or ! courtesy, /notehead, ^finger, =velocity."""
    return (COURTESY_TEXT[h.courtesy] + (f"/{h.notehead}" if h.notehead else "") + (f"^{h.fingering}" if h.fingering else "")
            + (f"={h.velocity}" if h.velocity else ""))


def fraction(text: str) -> Q:
    """A number such as 3, 1/8 or 72.5."""
    try:
        return Q(text)
    except ZeroDivisionError:
        raise MusicError(f"bad number {text!r}: it divides by zero") from None


def parse_whole(text: str) -> Q:
    """A length in whole notes, as written in cleftext, to quarters."""
    m = _DUR.match(text)
    if not m:
        raise MusicError(f"bad length {text!r}: use a fraction of a whole note with optional dots, e.g. 1/4 or 1/8.")
    base = fraction(m.group(1))
    dots = len(m.group(2))
    if base <= 0:
        raise MusicError(f"bad length {text!r}")
    return base * (2 - Q(1, 2 ** dots)) * 4


def format_whole(q: Q) -> str:
    n = plain(q)
    if n and n.dots:
        base = q / (2 - Q(1, 2 ** n.dots))
        return f"{_frac(base / 4)}{'.' * n.dots}"
    return _frac(q / 4)


def tempo_mark(t, per: str = " ") -> str:
    """What a tempo mark says: 96 1/4, or 1/4.=1/4 for a metric modulation, and the tempo if it is its own."""
    if t.old_unit:
        values = f"{format_whole(t.old_unit)}={format_whole(t.unit)}"
        return f"{values} ({t.bpm}{per}{format_whole(t.unit)})" if per != " " else f"{values} {t.bpm}" if t.own else values
    return f"{t.bpm}{per}{format_whole(t.unit)}"


def _frac(x: Q) -> str:
    return str(x.numerator) if x.denominator == 1 else f"{x.numerator}/{x.denominator}"


def bar_shift(score: Score, index: int) -> int:
    """Printed beats of a pickup start late: the shift (ticks) is the missing part of the bar."""
    bar = score.bars[index]
    nominal = score.ticks(score.meter_at(index).length) if not score.meter_at(index).free else bar.length
    return nominal - bar.length if index == 0 and bar.length < nominal else 0


def format_beat(score: Score, index: int, offset: int) -> str:
    """An offset in ticks from the bar's start as a printed beat: 2, 2+1/8."""
    unit = score.ticks(score.meter_at(index).beat)
    printed = offset + bar_shift(score, index)
    beat = printed // unit + 1
    rest = printed - (beat - 1) * unit
    return f"{beat}+{_frac(Q(rest, 4 * score.tpq))}" if rest else str(beat)
