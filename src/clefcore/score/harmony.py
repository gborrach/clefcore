"""Chord symbols and figured bass: the text an agent writes (`Dm7`, `Bb7/D`, `C7b9`, `6 #4`)
and MusicXML's <harmony> and <figured-bass>.

A chord symbol is a root (A-G with # or b), a suffix from SUFFIXES, any added or altered degrees
(`add9`, `b9`, `#11`, `no3`) and an optional bass after "/". Other common spellings, such as `Cmi7`,
`CM7` or `C7sus`, are read as the same chord, and the direction keeps how it was spelled (`read_symbol`). A degree is a number relative to the root,
so it survives transposition unchanged; only the root and bass move. A figured bass is a run of
figures (an optional accidental and a number) naming the intervals above the bass note.
"""
from __future__ import annotations

import re
from xml.sax.saxutils import escape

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
_DEGREE = re.compile(r"(add|no)?([b#]?)(\d+)")
_THIRDS = {**dict.fromkeys(("m", "dim", "m7", "dim7", "m7b5", "mMaj7", "m6", "m9", "m11", "m13"), {3: 3}), "sus2": {2: 2}, "sus4": {4: 5}, "5": {}}
_FIFTHS = {"aug": 8, "aug7": 8, "dim": 6, "dim7": 6, "m7b5": 6}
_SEVENTHS = {"7": 10, "maj7": 11, "m7": 10, "dim7": 9, "aug7": 10, "m7b5": 10, "mMaj7": 11, "9": 10, "maj9": 11, "m9": 10, "11": 10,
             "maj11": 11, "m11": 10, "13": 10, "maj13": 11, "m13": 10}


def _tones(suffix: str) -> dict[int, int]:
    """The notes of a chord over its root: degree -> semitones."""
    out = {**_THIRDS.get(suffix, {3: 4}), 5: _FIFTHS.get(suffix, 7)}
    if suffix in _SEVENTHS:
        out[7] = _SEVENTHS[suffix]
    if suffix in ("6", "m6"):
        out[6] = 9
    top = int(re.sub(r"\D", "", suffix) or 0) if suffix in _SEVENTHS else 0
    return out | {d: s for d, s in ((9, 2), (11, 5), (13, 9)) if d <= top}


TONES = {kind: _tones(suffix) for suffix, kind in SUFFIXES.items()}
_INVERSIONS = {2: 1, 3: 1, 4: 1, 5: 2, 6: 3, 7: 3, 9: 4, 11: 5, 13: 6}         # the degree in the bass -> which inversion
# longest suffix first, so m7b5 wins over m7 and a degree tail is never eaten as a suffix
_SUFFIXES_BY_LENGTH = sorted((s for s in SUFFIXES if s), key=len, reverse=True)


def _bad_symbol(text: str):
    raise MusicError(f"unknown chord symbol {text!r}: a root (C, F#, Bb), then one of "
                     f"{', '.join(repr(s) for s in SUFFIXES if s)} or nothing, then degrees "
                     f"(add9, b9, #11), then /BASS if any; or N.C.")


def parse_symbol(text: str) -> tuple[str, int, str, str | None, int, tuple]:
    """(root step, root alter, MusicXML kind, bass step or None, bass alter, degrees).

    Each degree is (value, alter, type) with type "add", "alter" or "subtract"."""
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
    tail = re.sub(r"[(),]", "", tail) if re.fullmatch(r"[^()]*(\([^()]+\))?", tail) else tail         # C(b5), C7(#9,b13)
    while tail:
        dm = _DEGREE.match(tail)
        if not dm or not (dm.group(1) or dm.group(2)):   # a bare number is not a degree
            _bad_symbol(text)
        degrees.append((int(dm.group(3)), _ALTER[dm.group(2)], {"add": "add", "no": "subtract"}.get(dm.group(1), "alter")))
        tail = tail[dm.end():]
    return root, _ALTER[rm.group(2)], SUFFIXES[suffix], bass, bass_alter, tuple(degrees)


def symbol_text(root: str, root_alter: int, kind: str, bass: str | None = None, bass_alter: int = 0,
                degrees: tuple = ()) -> str:
    if kind == "none":
        return NO_CHORD
    acc = {1: "#", -1: "b", 0: ""}
    text = root + acc[root_alter] + KINDS[kind]
    said = []
    for value, alter, dtype in degrees:
        if dtype == "add" and alter and KINDS[kind] and value not in TONES[kind]:
            dtype = "alter"                             # C7b9 for C7addb9
        said.append({"add": "add", "subtract": "no"}.get(dtype, "") + acc[alter] + str(value))
    if said and not KINDS[kind] and said[0][0] in "#b":            # C#5 would be a chord on C sharp
        text += f"({','.join(said)})"
    else:
        text += "".join(said)
    return text + (f"/{bass}{acc[bass_alter]}" if bass else "")


_MAJOR, _MINOR = r"(?:[Mm]aj|[Mm]a|MAJ|MA|M|Δ|△)", r"(?:[Mm]in|[Mm]i|MIN|MI|m|-)"
# other spellings -> Clefcore's own, tried in order until the symbol is known
_SPELLINGS = tuple((re.compile(pattern), own) for pattern, own in (
    (rf"^{_MINOR}\(?{_MAJOR}7?\)?", "mMaj7"), (rf"^{_MINOR}7(?:\(b5\)|b5|-5)", "m7b5"), (r"^[øØ]7?", "m7b5"),
    (r"^(?:Δ|△)(?!\d)", "maj7"), (rf"^{_MAJOR}(?=7|9|11|13)", "maj"), (rf"^{_MAJOR}(?=$|6|[(#b]|add|no)", ""), (rf"^{_MINOR}", "m"),
    (r"(?:omit|no )(?=\d)", "no"), (r"^(?:°|º|o)(7?)", r"dim\1"), (r"^(?:\+7|7\+)", "aug7"), (r"^\+", "aug"),
    (r"^(m?)6?/9|^(m?)69", r"\g<1>\g<2>6add9"), (r"^7sus4?", "sus4add7"), (r"^9sus4?", "sus4add7add9"), (r"^13sus4?", "sus4add7add9add13"), (r"^sus(?![24])", "sus4")))
SYMBOLS = {"minor": "-", "minor-seventh": "-7", "minor-sixth": "-6", "minor-ninth": "-9", "minor-11th": "-11", "minor-13th": "-13",
           "major-minor": "-△7", "augmented": "+", "augmented-seventh": "+7", "diminished": "°", "diminished-seventh": "°7",
           "half-diminished": "ø", "major-seventh": "△7", "major-ninth": "△9", "major-11th": "△11", "major-13th": "△13"}      # use-symbols="yes"


def read_symbol(text: str) -> tuple[str, str]:
    """(the chord symbol as Clefcore writes it, how the text spells what follows the root, "" when alike)."""
    if text.strip().rstrip(".").upper() in ("NC", "N.C"):
        return NO_CHORD, "" if text.strip() == NO_CHORD else text.strip()
    plain = text.strip().replace("♭", "b").replace("♯", "#")
    root = _ROOT.match(plain)
    if not root:
        _bad_symbol(text)
    bass = re.search(r"/[A-G][#b]?$", plain[root.end():])
    end = root.end() + bass.start() if bass else len(plain)
    head, spelled, tail = plain[:root.end()], plain[root.end():end], plain[end:]
    own = spelled
    for pattern, new in (None, None), *_SPELLINGS:
        if pattern:
            own = pattern.sub(new, own, count=1)
        try:
            r, alter, kind, b, b_alter, degrees = parse_symbol(head + own + tail)
        except MusicError:
            continue
        value = symbol_text(r, alter, kind, b, b_alter, degrees)
        usual = symbol_text(r, 0, kind, degrees=degrees)[1:]
        return value, "" if spelled == usual else spelled
    _bad_symbol(text)


def inversion(text: str) -> int:
    """Which inversion the bass of a symbol makes, 1 for the third in the bass; 0 when it has none or it is no note of the chord."""
    from .pitch import Pitch
    root, alter, kind, bass, bass_alter, _ = parse_symbol(text)
    if not bass or kind == "none":
        return 0
    away = (Pitch(bass, bass_alter, 4).midi - Pitch(root, alter, 4).midi) % 12
    steps = ("CDEFGAB".index(bass) - "CDEFGAB".index(root)) % 7 + 1
    return next((_INVERSIONS[d] for d, semitones in TONES[kind].items() if semitones % 12 == away and (d - 1) % 7 + 1 == steps), 0)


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


def harmony_xml(text: str, staff: int, spelling: str = "", inverted: bool = True) -> str:
    """The <harmony> of a symbol; `spelling` is what is printed after the root (" ": nothing), for N.C. in its place. Without
    `inverted` the inversion is left out."""
    root, alter, kind, bass, bass_alter, degrees = parse_symbol(text)
    shown = escape(spelling.strip() if spelling else NO_CHORD if kind == "none" else KINDS[kind], {'"': "&quot;"})
    said = False                                       # whether the spelling has the degrees too
    if spelling and degrees:
        try:
            _, _, k, _, _, found = parse_symbol(read_symbol("C" + spelling)[0])
            said = k == kind and [d[:2] for d in found] == [d[:2] for d in degrees]
        except MusicError:
            pass
    empty = ' text=""' if kind == "none" else ""        # a root is asked for, and would be printed
    out = f"<root><root-step{empty}>{root}</root-step>" + (f"<root-alter>{alter}</root-alter>" if alter else "") + "</root>"
    out += f'<kind text="{shown}">{kind}</kind>'
    if inverted and (number := inversion(text)):
        out += f"<inversion>{number}</inversion>"
    if bass:
        out += f"<bass><bass-step>{bass}</bass-step>" + (f"<bass-alter>{bass_alter}</bass-alter>" if bass_alter
                                                         else "") + "</bass>"
    for value, degree_alter, dtype in degrees:      # <harmony> orders degrees after the bass
        if dtype == "alter" and value not in TONES[kind]:
            dtype = "add"                               # only a note that the chord has can be altered
        out += (f"<degree{' print-object=' + chr(34) + 'no' + chr(34) if said else ''}><degree-value>{value}</degree-value><degree-alter>{degree_alter}</degree-alter>"
                f"<degree-type>{dtype}</degree-type></degree>")
    return f'<harmony placement="above">{out}<staff>{staff}</staff></harmony>'


# --- figured bass -------------------------------------------------------------
# A figured bass is a run of figures below the bass staff, each an optional accidental and a
# number: the interval to play above the bass note. `6 #4` is a sixth and a sharpened fourth. An accidental
# alone is about the third, and its number is 0.

_FIGURE = re.compile(r"(#|b|n)?(\d+)|(#|b|n)")
_PREFIX = {"": "", "#": "sharp", "b": "flat", "n": "natural"}
_PREFIX_OF = {"sharp": "#", "plus": "#", "flat": "b", "natural": "n"}


def parse_figures(text: str) -> tuple:
    """A figured bass as ((accidental, number), ...); accidental is "", "#", "b" or "n"."""
    figures = []
    for tok in text.split():
        m = _FIGURE.fullmatch(tok)
        if not m:
            raise MusicError(f"unknown figured bass {text!r}: space-separated numbers, each optionally "
                             f"prefixed with #, b or n, or one of these alone, e.g. 6 #4 or #")
        figures.append((m.group(1) or m.group(3) or "", int(m.group(2) or 0)))
    if not figures:
        raise MusicError(f"empty figured bass {text!r}: at least one figure is needed")
    return tuple(figures)


def figures_text(figures: tuple) -> str:
    return " ".join((acc or "") + (str(num) if num or not acc else "") for acc, num in figures)


def figured_bass_xml(text: str) -> str:
    """The <figured-bass> of some figures. It names no staff: it belongs to the note that follows it."""
    out = ""
    for acc, num in parse_figures(text):
        prefix = _PREFIX[acc]
        out += "<figure>" + (f"<prefix>{prefix}</prefix>" if prefix else "") + (f"<figure-number>{num}</figure-number>" if num or not acc else "") + "</figure>"
    return f'<figured-bass placement="below">{out}</figured-bass>'
