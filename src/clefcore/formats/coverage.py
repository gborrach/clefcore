"""MusicXML elements the native reader reads.

Elements in "read" are read into the score; layout and meta elements are skipped without loss of
music; containers only hold other elements. Known elements the score cannot hold are "other";
those and unknown elements are reported as "not represented", and so are the details that
SIMPLIFIED finds in elements that are read.
"""
from __future__ import annotations

import re
from fractions import Fraction

CLASS: dict[str, str] = {}


def _put(cls: str, names: str) -> None:
    for n in names.split():
        CLASS[n] = cls


_put("read", """accent accidental actual-notes alter arpeggiate non-arpeggiate backup bar-style barline bass bass-alter bass-step beam
 beat-type beat-unit beat-unit-dot beats concert-score for-part part-clef part-transpose breath-mark caesura chord chromatic clef clef-octave-change coda
 creator cue dashes degree degree-alter degree-type degree-value detached-legato diatonic divisions dot duration elision ending extend f fermata ff fff
 ffff fffff ffffff fifths figure figure-number figured-bass fingering forward fp fz glissando grace group-name group-symbol
 harmony instrument-name inverted-mordent inverted-turn key kind line lyric measure measure-repeat metronome multiple-rest mf mode mordent
 movement-title mp normal-notes normal-type note notehead octave octave-change octave-shift offset other-dynamics p part
 group-abbreviation part-abbreviation part-group part-list part-name pedal per-minute pitch pp ppp pppp ppppp pppppp prefix rehearsal
 repeat rest rf rfz rights source movement-number work-number root root-alter root-step score-instrument score-part score-partwise segno stem sf sffz sfp
 midi-unpitched sfpp sfz sign slur sound@dacapo sound@dalsegno sound@fine sound@segno staccatissimo staccato staff staves
 senza-misura step strong-accent suffix syllabic tenuto text tie tied time time-modification transpose tremolo trill-mark tuplet
 turn type up-bow down-bow open-string stopped snap-pizzicato soft-accent spiccato stress unstress n pf sfzp harmonic natural artificial base-pitch touching-pitch sounding-pitch unpitched display-step display-octave voice wavy-line wedge words work work-title""")
_put("other", """accidental-mark accord accordion-high accordion-low accordion-middle accordion-registration
 bend bend-alter bracket damp damp-all delayed-turn
 doit double-tongue falloff fingernails
 first-fret frame frame-frets frame-note frame-strings fret group grouping hammer-on harp-pedals heel
 instrument inversion key-alter key-octave key-step
 other-articulation other-direction pedal-alter pedal-step pedal-tuning plop pluck pre-bend
 pull-off release schleifer scoop scordatura shake slash slide
 staff-lines staff-tuning string tap thumb-position toe
 triple-tongue tuning-alter tuning-octave tuning-step with-bar""")
_put("layout", """appearance bottom-margin cancel credit credit-type credit-words defaults display-text distance
 eyeglasses glyph group-barline left-margin line-width lyric-font lyric-language measure-numbering millimeters
 music-font normal-dot note-size page-height page-layout page-margins page-width
 part-abbreviation-display part-name-display print right-margin scaling staff-distance staff-layout staff-size
 system-distance system-layout system-margins tenths top-margin top-system-distance tuplet-actual
 tuplet-dot tuplet-normal tuplet-number tuplet-type word-font""")
_put("meta", """encoder encoding encoding-date encoding-description ensemble identification instrument-abbreviation
 instrument-sound instruments midi-bank midi-channel midi-device midi-instrument midi-program
 miscellaneous miscellaneous-field pan software solo straight first second swing-type swing-style supports swing
 virtual-instrument virtual-library virtual-name volume""")
_put("container", """(chord) articulations attributes direction direction-type dynamics measure-style notations ornaments sound
 staff-details technical""")


# attributes of elements that are read, which the score cannot hold; "no" means the plain sign
_TRILL = ("start-note", "trill-step", "two-note-turn", "accelerate", "beats", "second-beat", "last-beat")
_MORDENT = ("long", "approach", "departure", *_TRILL)
_DETAILS = {"trill-mark": _TRILL, "wavy-line": _TRILL, "turn": ("slash", *_TRILL), "inverted-turn": ("slash", *_TRILL),
            "mordent": _MORDENT, "inverted-mordent": _MORDENT, "grace": ("steal-time-following", "make-time")}


_ACCIDENTALS = {"", "sharp", "natural", "flat", "double-sharp", "sharp-sharp", "flat-flat", "double-flat", "natural-sharp",
                "natural-flat", "quarter-flat", "quarter-sharp", "three-quarters-flat", "three-quarters-sharp",
                "triple-sharp", "triple-flat"}      # the last two are reported with the pitch


def _text(e) -> str:
    return (e.text or "").strip()


def _starts_line(e) -> list[str]:
    """A tie drawn with another line than a solid one, and a hairpin from or to silence."""
    line = e.get("line-type", "solid") if e.tag == "tied" else "solid"
    lost = [f"{e.tag} line-type {line}"] if line != "solid" and e.get("type") not in ("stop", "continue") else []
    return lost + (["wedge niente"] if e.get("niente") == "yes" else [])


def _bar_line(e) -> list[str]:
    lost = [f"{x.tag} on a bar line" for x in e if x.tag in ("fermata", "segno", "coda", "wavy-line")]
    where, style = e.get("location", "right"), (e.findtext("bar-style") or "regular").strip()
    if where == "middle":
        return lost + ["bar line inside a bar"]
    if where != "right" and style != "regular" and e.find("repeat") is None:
        lost.append(f"bar line {style} at the start of a bar")
    return lost


_TYPES = ("breve", "whole", "half", "quarter", "eighth", "16th", "32nd", "64th", "128th")   # those that a tempo mark can print


def note_values(metronome) -> tuple[Fraction, ...]:
    """The two note values, in quarters, of a mark that says old = new; () when it says something else."""
    rows = []
    for x in metronome:
        if x.tag == "beat-unit":
            rows.append((_text(x), 0))
        elif x.tag == "beat-unit-dot" and rows:
            rows[-1] = rows[-1][0], rows[-1][1] + 1
        else:
            return ()
    if len(rows) != 2 or metronome.get("print-object") == "no" or any(kind not in _TYPES or dots > 2 for kind, dots in rows):
        return ()
    old, new = (Fraction(8) / 2 ** _TYPES.index(kind) * (2 - Fraction(1, 2 ** dots)) for kind, dots in rows)
    return old, new


def _metronome(e) -> list[str]:
    if note_values(e):
        return ["note values of a metronome mark in parentheses"] if e.get("parentheses") == "yes" else []
    if len(e.findall("beat-unit")) > 1:
        return ["metronome with two note values"]
    speed = (e.findtext("per-minute") or "").strip()
    return [] if not speed or any(c.isdigit() for c in speed) else [f"metronome {speed}"]


def _attributes(e) -> list[str]:
    """What applies to one staff only, and keys that have no name."""
    lost = []
    for tag, name, inside in (("key", "key", ("fifths",)), ("time", "meter", ("beats",)),
                              ("transpose", "transposition", ("chromatic", "octave-change", "diatonic"))):
        if len({tuple(x.findtext(y) for y in inside) for x in e.findall(tag) if x.get("number")}) > 1:
            lost.append(f"{name} of one staff")
    for fifths in {x.findtext("fifths") or "0" for x in e.findall("key")}:
        if fifths.strip().lstrip("-").isdigit() and abs(int(fifths)) > 7:
            lost.append(f"key of {abs(int(fifths))} {'sharps' if int(fifths) > 0 else 'flats'}")
    return lost


def _value(name: str, plain):
    """Report the text of an element unless it is one of the plain values."""
    return lambda e: () if (e.text or "") in plain or _text(e) in plain else (f"{name} {_text(e)}",)


def _hidden(name: str):
    """Report an element that is there but not printed."""
    return lambda e: (f"hidden {name}",) if e.get("print-object") == "no" else ()


def _played(e) -> list[str]:
    """What a <sound> asks for that the score does not hold."""
    lost = [f"sound {name}" for name in ("pizzicato", "damper-pedal", "soft-pedal", "sostenuto-pedal", "pan", "elevation", "time-only")
            if e.get(name, "no") != "no"]
    return lost + (["sound offset"] if e.find("offset") is not None else [])


def _time(e) -> list[str]:
    symbol = e.get("symbol", "normal")
    free = _text(e.find("senza-misura")) if e.find("senza-misura") is not None else ""
    return [*([f"senza-misura {free}"] if free not in ("", "X", "x") else []), *([f"meter written as {symbol}"] if symbol not in ("normal", "common", "cut") else [])]


def _lyric(e) -> list[str]:
    given = ((e.get("name") or "").strip(), (e.get("number") or "").strip())
    names = [x for x in given if not re.fullmatch(r"(?i)(part\s*\d+)?\s*(verse)?\s*\d*", x)]
    return [*_hidden("lyric")(e), *(["lyric time-only"] if e.get("time-only") else []),
            *(f"verse named {x}" for x in dict.fromkeys(names)),
            *(["lyric in italics"] if any(x.get("font-style") == "italic" for x in e.findall("text")) else [])]


def _rehearsal(e) -> list[str]:
    frame = e.get("enclosure", "square")
    return [] if frame in ("square", "rectangle") else ["rehearsal mark without a frame" if frame == "none" else f"rehearsal mark with the frame {frame}"]


def _repeat(e) -> list[str]:
    return (["repeat after-jump"] if e.get("after-jump") == "yes" else []) + (["repeat with wings"] if e.get("winged", "none") != "none" else [])


def _drawn(e) -> list[str]:
    """A segno or a coda with another drawing than the usual one."""
    return [f"{e.tag} drawn as {e.get('smufl')}"] if e.get("smufl", e.tag) != e.tag else []


def _beam(e) -> list[str]:
    fan = e.get("fan", "none")
    return ([f"beam fan {fan}"] if fan != "none" else []) + (["beam repeater"] if e.get("repeater") == "yes" else [])


def _figured_bass(e) -> list[str]:
    return [*_hidden("figured bass")(e), *(["figured bass in parentheses"] if e.get("parentheses") == "yes" else [])]


def _bank(e) -> list[str]:
    return [f"midi-bank {_text(e)}"] if _text(e) not in ("", "1") else []


def _details(e) -> list[str]:
    return [f"{e.tag} {name}" for name in _DETAILS[e.tag] if e.get(name, "no") != "no"]


# what is dropped from an element that is read, or read in a simpler form
SIMPLIFIED = {
    **dict.fromkeys(_DETAILS, _details), **dict.fromkeys(("slur", "tied", "wedge"), _starts_line),
    "accidental": _value("accidental", _ACCIDENTALS),                  # signs of other microtonal systems: the pitch is read
    "attributes": _attributes,
    "barline": _bar_line,
    "bracket": lambda e: ("bracket",) if e.get("type") == "start" else (),
    "beam": _beam,
    "breath-mark": _value("breath-mark", ("", "comma", "tick", "upbow", "salzedo")),
    "caesura": _value("caesura", ("", "normal", "thick", "short", "curved", "single")),
    "fermata": _value("fermata", ("", "normal", "angled", "square")),
    "clef": _hidden("clef"),
    "ending": _hidden("ending"),
    "figured-bass": _figured_bass,
    "fingering": lambda e: [f"fingering {x}" for x in ("substitution", "alternate") if e.get(x) == "yes"],
    "harmonic": lambda e: [*_hidden("harmonic")(e), *(f"harmonic {x.tag}" for x in e if x.tag != "natural")],
    "harmony": _hidden("chord symbol"),
    "lyric": _lyric,
    "lyric-font": lambda e: ("lyric in italics",) if e.get("font-style") == "italic" else (),
    "metronome": _metronome,
    "midi-bank": _bank,
    "multiple-rest": lambda e: ("rest of several bars in one sign",) if _text(e) not in ("", "1") else (),
    "mode": _value("mode", ("", "major", "minor")),
    "notehead": lambda e: (f"notehead {_text(e)} in parentheses",)        # a normal one is kept
    if e.get("parentheses") == "yes" and _text(e) not in ("", "normal") else (),
    "other-dynamics": lambda e: () if _text(e) else ("other-dynamics",),        # a sign that has no name
    "pedal": lambda e: ("pedal abbreviated",) if e.get("abbreviated") == "yes" else () if e.get("type") in ("start", "stop", "continue") or e.get("line") == "no" and e.get("type") in ("resume", "discontinue") else (f"pedal {e.get('type')}",),
    "rehearsal": _rehearsal,
    "repeat": _repeat,
    **dict.fromkeys(("segno", "coda"), _drawn),
    "sound": _played,
    "staff-details": _hidden("staff"),
    "swing": lambda e: () if e.find("straight") is not None else ("swing",),
    "tie": lambda e: ("tie time-only",) if e.get("time-only") else (),
    "time": _time,
}


def element_class(tag: str) -> str:
    return CLASS.get(tag, "unknown")


def represented(tag: str) -> bool:
    """True when the reader reads the element, or when it carries no music."""
    return element_class(tag) in ("read", "layout", "meta", "container")
