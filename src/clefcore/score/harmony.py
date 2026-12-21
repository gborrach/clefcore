"""Chord symbols and figured bass: the text an agent writes (`Dm7`, `Bb7/D`, `C7b9`, `6 #4`)
and MusicXML's <harmony> and <figured-bass>.

A chord symbol is a root (A-G with # or b), a suffix from SUFFIXES, any added or altered degrees
(`add9`, `b9`, `#11`) and an optional bass after "/". A degree is a number relative to the root,
so it survives transposition unchanged; only the root and bass move. A figured bass is a run of
figures (an optional accidental and a number) naming the intervals above the bass note.
"""
from __future__ import annotations

import re

from .pitch import MusicError

# suffix -> MusicXML <kind> value
SUFFIXES = {
    "": "major", "m": "minor", "aug": "augmented", "dim": "diminished",
    "7": "dominant", "maj7": "major-seventh", "m7": "minor-seventh", "dim7": "diminished-seventh",
    "aug7": "augmented-seventh", "m7b5": "half-diminished", "mMaj7": "major-minor",
    "6": "major-sixth", "m6": "minor-sixth",
    "9": "dominant-ninth", "maj9": "major-ninth", "m9": "minor-ninth",
    "11": "dominant-11th", "maj11": "major-11th", "m11": "minor-11th",
    "13": "dominant-13th", "maj13": "major-13th", "m13": "minor-13th",
    "sus2": "suspended-second", "sus4": "suspended-fourth", "5": "power",
}
KINDS = {v: k for k, v in SUFFIXES.items()}
NO_CHORD = "N.C."
_ALTER = {"#": 1, "b": -1, None: 0, "": 0}
_ROOT = re.compile(r"^([A-G])(#|b)?")
_BASS = re.compile(r"([A-G])(#|b)?")
_DEGREE = re.compile(r"(add)?([b#]?)(\d+)")
# longest suffix first, so m7b5 wins over m7 and a degree tail is never eaten as a suffix
_SUFFIXES_BY_LENGTH = sorted((s for s in SUFFIXES if s), key=len, reverse=True)


def _bad_symbol(text: str):
    raise MusicError(f"unknown chord symbol {text!r}: a root (C, F#, Bb), then one of "
                     f"{', '.join(repr(s) for s in SUFFIXES if s)} or nothing, then degrees "
                     f"(add9, b9, #11), then /BASS if any; or N.C.")


def parse_symbol(text: str) -> tuple[str, int, str, str | None, int, tuple]:
    """(root step, root alter, MusicXML kind, bass step or None, bass alter, degrees).

    Each degree is (value, alter, type) with type "add" or "alter"."""
    if text == NO_CHORD:
        return "C", 0, "none", None, 0, ()
    body, slash, bass_part = text.partition("/")
    if slash:
        bm = _BASS.fullmatch(bass_part)
        if not bm:
            _bad_symbol(text)
        bass, bass_alter = bm.group(1), _ALTER[bm.group(2)]
    else:
        bass, bass_alter = None, 0
    rm = _ROOT.match(body)
    if not rm:
        _bad_symbol(text)
    root, rest = rm.group(1), body[rm.end():]
    suffix = next((s for s in _SUFFIXES_BY_LENGTH if rest.startswith(s)), "")
    degrees: list[tuple[int, int, str]] = []
    tail = rest[len(suffix):]
    while tail:
        dm = _DEGREE.match(tail)
        if not dm or not (dm.group(1) or dm.group(2)):   # a bare number is not a degree
            _bad_symbol(text)
        degrees.append((int(dm.group(3)), _ALTER[dm.group(2)], "add" if dm.group(1) else "alter"))
        tail = tail[dm.end():]
    return root, _ALTER[rm.group(2)], SUFFIXES[suffix], bass, bass_alter, tuple(degrees)


def symbol_text(root: str, root_alter: int, kind: str, bass: str | None = None, bass_alter: int = 0,
                degrees: tuple = ()) -> str:
    if kind == "none":
        return NO_CHORD
    acc = {1: "#", -1: "b", 0: ""}
    text = root + acc[root_alter] + KINDS[kind]
    for value, alter, dtype in degrees:
        text += (f"add{acc[alter]}{value}" if dtype == "add" else f"{acc[alter]}{value}")
    return text + (f"/{bass}{acc[bass_alter]}" if bass else "")


def transpose_symbol(text: str, steps: int, semitones: int) -> str:
    """A chord symbol moved by an interval (diatonic steps, semitones). A root or bass that would
    need a double sharp or flat takes its enharmonic name (F## is G). Degrees are relative to the
    root, so they carry over unchanged."""
    from .pitch import Pitch
    root, root_alter, kind, bass, bass_alter, degrees = parse_symbol(text)
    if kind == "none":
        return text

    def move(step: str, alter: int) -> tuple[str, int]:
        p = Pitch(step, alter, 4).transpose(steps, semitones)
        if abs(p.alter) > 1:             # respell by step: the neighbour that needs one accidental at most
            for d in (1, -1):
                q = p.transpose(d, 0)
                fix = p.midi - q.midi
                if abs(q.alter + fix) <= 1:
                    return q.step, q.alter + fix
        return p.step, p.alter
    r = move(root, root_alter)
    b = move(bass, bass_alter) if bass else (None, 0)
    return symbol_text(r[0], r[1], kind, b[0], b[1], degrees)


def harmony_xml(text: str, staff: int) -> str:
    root, alter, kind, bass, bass_alter, degrees = parse_symbol(text)
    shown = NO_CHORD if kind == "none" else KINDS[kind]
    out = f"<root><root-step>{root}</root-step>" + (f"<root-alter>{alter}</root-alter>" if alter else "") + "</root>"
    out += f'<kind text="{shown}">{kind}</kind>'
    if bass:
        out += f"<bass><bass-step>{bass}</bass-step>" + (f"<bass-alter>{bass_alter}</bass-alter>" if bass_alter
                                                         else "") + "</bass>"
    for value, degree_alter, dtype in degrees:      # <harmony> orders degrees after the bass
        out += (f"<degree><degree-value>{value}</degree-value><degree-alter>{degree_alter}</degree-alter>"
                f"<degree-type>{dtype}</degree-type></degree>")
    return f'<harmony placement="above">{out}<staff>{staff}</staff></harmony>'


# --- figured bass -------------------------------------------------------------
# A figured bass is a run of figures below the bass staff, each an optional accidental and a
# number: the interval to play above the bass note. `6 #4` is a sixth and a sharpened fourth.

_FIGURE = re.compile(r"(#|b|n)?(\d+)")
_PREFIX = {"": "", "#": "sharp", "b": "flat", "n": "natural"}
_PREFIX_OF = {"sharp": "#", "plus": "#", "flat": "b", "natural": "n"}


def parse_figures(text: str) -> tuple:
    """A figured bass as ((accidental, number), ...); accidental is "", "#", "b" or "n"."""
    figures = []
    for tok in text.split():
        m = _FIGURE.fullmatch(tok)
        if not m:
            raise MusicError(f"unknown figured bass {text!r}: space-separated numbers, each optionally "
                             f"prefixed with #, b or n, e.g. 6 #4")
        figures.append((m.group(1) or "", int(m.group(2))))
    if not figures:
        raise MusicError(f"empty figured bass {text!r}: at least one figure is needed")
    return tuple(figures)


def figures_text(figures: tuple) -> str:
    return " ".join((acc or "") + str(num) for acc, num in figures)


def figured_bass_xml(text: str, staff: int) -> str:
    out = ""
    for acc, num in parse_figures(text):
        prefix = _PREFIX[acc]
        out += "<figure>" + (f"<prefix>{prefix}</prefix>" if prefix else "") + f"<figure-number>{num}</figure-number></figure>"
    return f'<figured-bass placement="below">{out}<staff>{staff}</staff></figured-bass>'
