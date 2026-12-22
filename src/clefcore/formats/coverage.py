"""MusicXML elements the native reader reads.

Elements in "read" are read into the score; layout and meta elements are skipped without loss of
music; containers only hold other elements. Known elements the score cannot hold are "other";
those and unknown elements are reported as "not represented", and so are the details that
SIMPLIFIED finds in elements that are read.
"""
from __future__ import annotations

CLASS: dict[str, str] = {}


def _put(cls: str, names: str) -> None:
    for n in names.split():
        CLASS[n] = cls


_put("read", """accent accidental actual-notes alter arpeggiate backup bar-style barline bass bass-alter bass-step beam
 beat-type beat-unit beat-unit-dot beats breath-mark caesura chord chromatic clef clef-octave-change coda
 creator cue dashes degree degree-alter degree-type degree-value detached-legato diatonic divisions dot duration elision ending extend f fermata ff fff
 ffff fffff ffffff fifths figure figure-number figured-bass fingering forward fp fz glissando grace group-abbreviation group-name group-symbol
 harmony instrument-name inverted-mordent inverted-turn key kind line lyric measure measure-repeat metronome mf mode mordent
 movement-title mp normal-notes normal-type note notehead octave octave-change octave-shift offset p part
 part-abbreviation part-group part-list part-name pedal per-minute pitch pp ppp pppp ppppp pppppp prefix rehearsal
 repeat rest rf rfz root root-alter root-step score-instrument score-part score-partwise segno sf sffz sfp
 sfpp sfz sign slur sound@dacapo sound@dalsegno sound@fine sound@segno staccatissimo staccato staff staves
 step strong-accent suffix syllabic tenuto text tie tied time time-modification transpose tremolo trill-mark tuplet
 turn type voice wavy-line wedge words work work-title""")
_put("other", """accidental-mark accord accordion-high accordion-low accordion-middle accordion-registration artificial
 base-pitch bend bend-alter damp damp-all delayed-turn
 display-octave display-step doit double-tongue down-bow falloff fingernails
 first-fret frame frame-frets frame-note frame-strings fret group grouping hammer-on harmonic harp-pedals heel
 instrument inversion key-alter key-octave key-step natural non-arpeggiate open-string
 other-articulation other-direction other-dynamics pedal-alter pedal-step pedal-tuning plop pluck pre-bend
 pull-off release schleifer scoop scordatura senza-misura shake slash slide snap-pizzicato
 sounding-pitch spiccato staff-lines staff-tuning stopped stress string tap thumb-position toe
 touching-pitch triple-tongue tuning-alter tuning-octave tuning-step unpitched unstress up-bow with-bar""")
_put("layout", """appearance bottom-margin bracket cancel credit credit-type credit-words defaults display-text distance
 eyeglasses glyph group-barline left-margin line-width lyric-font lyric-language measure-numbering millimeters
 multiple-rest music-font normal-dot note-size page-height page-layout page-margins page-width
 part-abbreviation-display part-name-display print right-margin scaling staff-distance staff-layout staff-size
 stem system-distance system-layout system-margins tenths top-margin top-system-distance tuplet-actual
 tuplet-dot tuplet-normal tuplet-number tuplet-type word-font""")
_put("meta", """encoder encoding encoding-date encoding-description ensemble identification instrument-abbreviation
 instrument-sound instruments midi-bank midi-channel midi-device midi-instrument midi-program midi-unpitched
 miscellaneous miscellaneous-field movement-number pan rights software solo source straight supports swing
 virtual-instrument virtual-library virtual-name volume work-number""")
_put("container", """(chord) articulations attributes direction direction-type dynamics measure-style notations ornaments sound
 staff-details technical""")


# attributes of elements that are read, which the score cannot hold; "no" means the plain sign
_TRILL = ("start-note", "trill-step", "two-note-turn", "accelerate", "beats", "second-beat", "last-beat")
_MORDENT = ("long", "approach", "departure", *_TRILL)
_DETAILS = {"trill-mark": _TRILL, "wavy-line": _TRILL, "turn": ("slash", *_TRILL), "inverted-turn": ("slash", *_TRILL),
            "mordent": _MORDENT, "inverted-mordent": _MORDENT, "grace": ("steal-time-following", "make-time")}


_ACCIDENTALS = {"", "sharp", "natural", "flat", "double-sharp", "sharp-sharp", "flat-flat", "double-flat", "natural-sharp",
                "natural-flat", "quarter-flat", "quarter-sharp", "three-quarters-flat", "three-quarters-sharp"}


def _simplified(e) -> list[str]:
    """What is dropped from an element that is read, or read in a simpler form."""
    tag = e.tag
    if tag == "fermata":
        shape = (e.text or "").strip()
        return [f"fermata {shape}"] if shape not in ("", "normal", "angled", "square") else []
    if tag == "glissando":                         # the score holds one kind of line, the wavy one
        line = e.get("line-type", "wavy")
        return [f"glissando line-type {line}"] if line != "wavy" and e.get("type") == "start" else []
    if tag == "accidental":                        # signs of other microtonal systems: the pitch is read
        name = (e.text or "").strip()
        return [f"accidental {name}"] if name not in _ACCIDENTALS else []
    if tag == "barline":
        return [f"{x.tag} on a bar line" for x in e if x.tag in ("fermata", "segno", "coda")]
    if tag == "attributes":
        fifths = {k.findtext("fifths") for k in e.findall("key") if k.get("number")}
        return ["key of one staff"] if len(fifths) > 1 else []
    return [f"{tag} {name}" for name in _DETAILS[tag] if e.get(name, "no") != "no"]


SIMPLIFIED = {tag: _simplified for tag in ("fermata", "glissando", "accidental", "barline", "attributes", *_DETAILS)}


def element_class(tag: str) -> str:
    return CLASS.get(tag, "unknown")


def represented(tag: str) -> bool:
    """True when the reader reads the element, or when it carries no music."""
    return element_class(tag) in ("read", "layout", "meta", "container")
