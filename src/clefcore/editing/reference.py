"""What each edit command accepts: its forms, options, accepted values and examples.

`clefcore guide COMMAND` and the MCP `guide` tool show these entries. Lists of values come from
the constants the commands check against. Tests require an entry for every command and every
option in the code, and run every example.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache

from ..score.drums import DRUMS
from ..score.model import (BARLINES, DYNAMICS, GRACES, GROUP_SYMBOLS, JUMPS, MARKERS, MARKS, META_FIELDS, NOTEHEADS,
                           OCTAVE_LINES, REST_MARKS)
from ..score.look import ACCIDENTALS, BRACKETS, FONTS, FRAMES, HEAD_SIDES, LINES, PEDALS, SIDED_MARKS, SIDED_SPANS, SIDES, STEMS, TUPLET_NOTES, TUPLET_NUMBERS
from ..score.pitch import CLEFS
from .cleftext import MARK_ALIASES
from .elements import KINDS

Pairs = tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Command:
    """One edit command. `forms` and `options` pair the syntax with its meaning, `values` pairs a
    placeholder of the forms with what it accepts."""
    name: str
    summary: str
    forms: Pairs
    examples: tuple[str, ...]
    options: Pairs = ()
    values: Pairs = ()


@dataclass(frozen=True)
class Takes:
    """What the forms of a command have room for."""
    words: int | None                    # at most so many, without the options; None: any number
    options: dict[str, bool]             # the options, and whether a value follows


_OPTION = re.compile(r'(--[a-z][a-z-]*)( (?:"[^"]*"|[A-Z]+))?')


_OPTIONAL = re.compile(r"\[--[^\]]*\]")


def takes(name: str, first: str = "") -> Takes:
    """Read from the forms, so that what the guide shows and what a command accepts are the same. `first` is the first word
    after the command: `delete bars` has forms of its own. Without one that is known: what any form takes."""
    kinds = _takes(name)
    if first and (room := kinds.get(first) or kinds.get("")):
        return room
    most = [k.words for k in kinds.values()]
    return Takes(None if None in most else max(most), {f: v for k in kinds.values() for f, v in k.options.items()})


@cache
def _takes(name: str) -> dict[str, Takes]:
    kinds: dict[str, list[str]] = {}
    for form, _ in ENTRIES[name].forms:
        word = (form.split() + [""])[1]
        kinds.setdefault(word if re.fullmatch("[a-z]+", word) else "", []).append(form)
    return {word: _room(forms) for word, forms in kinds.items()}


def _room(forms: list[str]) -> Takes:
    most, options = 0, {}
    for form in forms:
        for m in _OPTION.finditer(form):
            options[m[1]] = bool(m[2])
        words = re.sub(r"\[[:/-][^\]]*\]|\[[^\]\s]*/\]", "", _OPTION.sub("", form))       # ADDRESS[:PITCH] and [ID/]bN are one word
        words = re.findall(r'"[^"]*"|[^\s\[\]]+', words)[1:]
        if any(w.endswith("...") for w in words[1:]) or '"' in _OPTIONAL.sub("", form):      # words without quotes are one text
            most = None
        elif most is not None:
            most = max(most, sum(w != "|" for w in words))
    return Takes(most, options)


ADDRESS = ("ADDRESS", "a beat, e.g. b3.1, b3.2+1/16, R/b3.1 or violin/b3.1; add :PITCH for one note of a chord")
NOTE = ("ADDRESS", "a note, e.g. b3.1, L2/b3.1 or violin/b3.1; add :PITCH for one note of a chord, e.g. b3.1:E4")
PASSAGE = ("PASSAGE", "notes from one place to another: whole bars, e.g. R1/b1-b4, or from a note to a note, e.g. R1/b1.3-b2.2; add :PITCH for the notes of one "
                  "pitch, e.g. b1-b4:F#5. Without a voice, all the voices; rests and grace notes are left out")
START_END = ("START, END", "beats, e.g. b1.1 and b2.3; END also takes the end of a bar, e.g. b4.end, for hairpins, "
                           "pedal and tempo lines")
RANGE = ("RANGE", "whole bars, e.g. b5, b5-b8, violin/b1-b4 or piano.R1/b1-b4")
PLAIN_RANGE = ("RANGE", "whole bars of every part, e.g. b5 or b5-b8")
BAR = ("bN", "a bar, e.g. b9")
PART = ("ID", "a part id, as listed by `clefcore info`")
INSTRUMENT = ("INSTRUMENT", "a name listed by `clefcore instruments`")
LENGTH = ("LENGTH", "a note value in whole notes, e.g. 1/4, 1/8 or 1/4.")
PITCH = ("PITCH", "a written pitch with its octave, e.g. C4, F#5, Bb3, or Gqs4 for a quarter tone")
VOICE = ("VOICE", "a staff and voice, e.g. R1, L2, 11 or violin.11")
VERSE = ("--verse N", "the verse, 1 to 10 (default 1)")


def _one_of(values) -> str:
    return ", ".join(values)


def _line(name: str, summary: str, *examples: str) -> Command:
    return Command(name, summary, ((f"{name} START END", summary),), examples, values=(START_END,))



def _words_line(name: str, summary: str, *examples: str, words: str = "these words and a dashed line, played alike") -> Command:
    return Command(name, summary, ((f"{name} START END", summary), (f'{name} START END "WORDS"', words)),
                   examples, values=(START_END, ("WORDS", "in quotes")))


_ALL = (
    # ---- notes and rhythm ----
    Command("write", "replace voices in bars with bar text", (
        ("write [--fill] VOICE bN: ITEMS [| ITEMS]", "write a voice from that bar on, with | between the bars and - for a bar to leave as it is"),
        ("write [--fill] bN | VOICE: LONG [| VOICE: LONG]", "write the voices named in that bar, with the beat of every item"),
        ('write RANGE abc: "ABC"', "write one voice from ABC notation (the [import] extra)")),
        ("write R1 b3: E5/2 D5(stacc) | C5/1", "write --fill R1 b4: E5/4", "write b4 | R1: 1 E5 1/2; 3 D5 1/2"),
        options=(("--fill", "fill gaps with rests"),),
        values=(BAR, VOICE, ("ITEMS", "NOTES[/LENGTH][(MARKS)], e.g. C5/4(stacc) D5 E5+G5/2; see `clefcore guide bar-text`"), ("LONG", "BEAT NOTES LENGTH [MARKS], separated by `;`"))),
    Command("append", "continue a voice across bar lines", (
        ("append VOICE: ITEMS", "continue after the last note of the voice"),
        ("append VOICE in bN: ITEMS", "after the last note of the voice in that bar, never past the bar; without a meter the bar grows"),
        ("append VOICE from ADDRESS: ITEMS", "start at a position that holds rests")),
        ("append R1: E5/4 D5", "append R1 in b5: E5/4 D5", "append R1 from b5.3: E5/4 D5"),
        values=(VOICE, ADDRESS, ("ITEMS", "as for write, without | and beats; or NOTES LENGTH [MARKS], separated by `;`"))),
    Command("pitch", "change the pitch of one note", (("pitch ADDRESS:OLD NEW", "replace the note OLD with NEW"),),
            ("pitch b1.1:E4 Eb4",), values=(ADDRESS, ("OLD, NEW", PITCH[1]))),
    Command("add", "add a note to a chord, an instrument or a pickup bar", (
        ("add note ADDRESS PITCH...", "add notes to the chord there; on a rest they become a note"),
        ('add instrument INSTRUMENT [--id ID] [--name "NAME"]', "add a part filled with rests"),
        ("add pickup LENGTH", "add an upbeat before bar 1")),
        ("add note b1.1 G4", 'add instrument clarinet-bb --name "Clarinet"', "add pickup 1/4"),
        options=(("--id ID", "the id of the new part"), ("--name NAME", "its printed name")),
        values=(ADDRESS, PITCH, INSTRUMENT, LENGTH)),
    Command("set", "change the length, voice or staff of a note", (
        ("set length ADDRESS LENGTH", "later notes in the bar give way; the note stays within the bar"),
        ("set length ADDRESS LENGTH --shift", "the later notes of the voice move instead; without a meter the bar changes its length"),
        ("set voice ADDRESS N", "move the note to another voice of its staff"),
        ("set staff ADDRESS STAFF", "move the note to another staff")),
        ("set length b1.1 1/2", "set length b1.1 1/8 --shift", "set voice b1.1 2", "set staff R1/b3.3 L"),
        options=(("--shift", "move the later notes of the voice in the bar"),),
        values=(NOTE, LENGTH, ("N", "1 to 4; the target must be free there"), ("STAFF", "R, L or a staff number"))),
    Command("delete", "delete notes or bars", (
        ("delete ADDRESS[:PITCH]", "one note, or the whole chord, which becomes a rest"),
        ("delete ADDRESS --shift", "the note, chord or rest goes, and the later notes of the voice in the bar take its place"),
        ("delete RANGE", "empty whole bars"),
        ("delete bars bA-bB", "remove bars from every part")),
        ("delete b1.1:E4", "delete b1.1 --shift", "delete b1-b2", "delete bars b3-b4"),
        options=(("--shift", "move the later notes of the voice in the bar"),), values=(NOTE, RANGE)),
    Command("tie", "tie notes to the same pitch in the next chord", (
        ("tie ADDRESS[:PITCH]", "tie within the voice"),
        ("tie ADDRESS[:PITCH] to VOICE", "tie into another staff or voice"),
        ("tie ADDRESS[:PITCH] from-before", "the first note of a second ending receives the tie from before the repeat")),
        ("tie b1.4:C5", "tie R1/b1.4:C5 to R2", "tie b5.1:E5 from-before"), values=(NOTE, VOICE)),
    Command("untie", "remove ties", (
        ("untie ADDRESS[:PITCH] [--chain]", "remove the tie that starts at the note"),),
        ("untie b1.4:C5", "untie b1.4:C5 --chain"),
        options=(("--chain", "remove every tie of the connected chain"),), values=(NOTE,)),
    Command("ottava", "draw an octave line", (
        ("ottava START END LINE [--keep-written]", "from a note to the last note under the line"),),
        ("ottava b1.1 b2.1 8va", "ottava b1.1 b2.1 8vb --keep-written"),
        options=(("--keep-written", "keep the written pitches and shift what sounds, in every voice of the staff "
                                    "(default: keep the sound)"),),
        values=(START_END, ("LINE", _one_of(OCTAVE_LINES)))),
    _words_line("glissando", "draw a glissando from a note to a later note of its voice", "glissando b1.1 b1.2", 'glissando b1.1 b1.2 "gliss."', words="with words along the line"),
    _words_line("gliss", "the short name of `glissando`", "gliss b1.1 b1.2", words="with words along the line"),
    _words_line("slide", "draw a slide, a straight line from a note to a later note of its voice", "slide b1.1 b1.2", words="with words along the line"),
    _line("trill", "draw a trill line over notes of one voice; `ornament ADDRESS trill` adds the sign",
          "trill b1.1 b2.1"),
    _words_line("rit", "slow down between two tempo marks", "rit b1.1 b2.4", 'rit b1.1 b2.4 "poco rit."'),
    _words_line("accel", "speed up between two tempo marks", "accel b1.1 b2.1"),
    _words_line("rall", "slow down between two tempo marks, printed as rall.", "rall b1.1 b2.1"),
    Command("dashes", "write words that a dashed line follows", (('dashes START END "WORDS"', "the line shows how long the words hold"),),
            ('dashes b1.1 b2.4 "espress."',), values=(START_END, ("WORDS", "in quotes"))),
    Command("ornament", "add an ornament to a note", (
        ("ornament ADDRESS NAME [ACCIDENTAL]", "add the sign, with the accidental of the note above or below that it plays"),
        ("ornament PASSAGE NAME", "every note there"),
        ("ornament ADDRESS turn ACCIDENTAL [ACCIDENTAL]", "of the note above, then of the note below; one alone can be followed by `above` or `below`")),
            ("ornament b1.1 trill", "ornament b1.1-b1.2 mordent", "ornament b1.1 trill flat", "ornament b1.1 turn flat sharp", "ornament b1.1 turn sharp below"),
            values=(NOTE, PASSAGE, ("NAME", "trill, mordent, upper-mordent (or prall), turn, inverted-turn"),
                    ("ACCIDENTAL", _one_of(ACCIDENTALS) + "; without one, the key and the bar decide"))),
    Command("arpeggio", "roll a chord", (
        ("arpeggio ADDRESS [SHAPE]", "add the sign to a chord"),
        ("arpeggio ADDRESS [SHAPE] across", "one sign over every note of the part at that place, such as both hands; they are rolled as one chord")),
            ("arpeggio L/b1.1", "arpeggio L/b1.1 up", "arpeggio b1.1 across", "arpeggio L/b1.1 bracket"),
            values=(NOTE, ("SHAPE", "up, down, or bracket: play the notes together (default: a wavy line)"))),
    Command("tremolo", "add tremolo strokes", (
        ("tremolo ADDRESS STROKES", "repeat one note"),
        ("tremolo START END [STROKES]", "alternate between two notes of one voice")),
        ("tremolo b1.1 3", "tremolo b1.1 b1.2 3"),
        values=(NOTE, START_END, ("STROKES", "1 to 4 (default 3 for two notes)"))),
    Command("beam", "beam notes together", (
        ("beam START END", "override the meter's grouping within one bar and voice; it replaces beams it overlaps"),),
        ("beam b3.1 b3.2",), values=(START_END,)),
    Command("breath", "add a breath mark", (("breath ADDRESS [SHAPE]", "after that note or rest"),), ("breath b1.4", "breath b1.4 tick"),
            values=(ADDRESS, ("SHAPE", "comma (the usual one), tick, upbow, salzedo"))),
    Command("caesura", "add a caesura", (("caesura ADDRESS [SHAPE]", "after that note or rest"),), ("caesura b1.4", "caesura b1.4 curved"),
            values=(ADDRESS, ("SHAPE", "normal (the usual one), thick, short, curved, single"))),
    Command("harmonic", "write a harmonic", (
        ("harmonic ADDRESS", "the small circle, on a note written where it sounds"),
        ("harmonic ADDRESS artificial", "a diamond a fourth above the note, which then sounds two octaves higher"),
        ("harmonic ADDRESS off", "take the circle and the diamond away")),
        ("harmonic b1.1", "harmonic b1.1 artificial"), values=(NOTE,)),
    Command("lv", "let a note ring", (("lv ADDRESS", "a tie into nothing"),), ("lv b1.1",), values=(NOTE,)),
    Command("let-ring", "the long name of `lv`", (("let-ring ADDRESS", "a tie into nothing"),), ("let-ring b1.1",), values=(NOTE,)),
    # ---- how it looks ----
    Command("stem", "choose the direction of a stem", (
        ("stem ADDRESS DIRECTION", "for the note or chord; it stays when the pitch changes"),
        ("stem PASSAGE DIRECTION", "every note there"),
        ("stem ADDRESS auto", "as the program that draws the score decides")),
        ("stem b1.1 up", "stem R1/b1-b2 up", "stem b1.1 none", "stem b1.1 auto"), values=(NOTE, PASSAGE, ("DIRECTION", _one_of(STEMS)))),
    Command("place", "choose the side of a sign, words or a line", (
        ("place ADDRESS MARK SIDE", "a sign on a note"),
        ("place PASSAGE MARK SIDE", "every note there that has the sign"),
        ("place ADDRESS[:PITCH] tie|fingering SIDE", "its ties or its finger numbers"),
        ("place ADDRESS tuplet SIDE", "the number of the tuplet of the note there"),
        ("place KIND ADDRESS SIDE", "words, a dynamic or a line that starts there"),
        ("place ID SIDE", "the same, by its id"),
        ("place ... auto", "the usual side again")),
        ("place b1.1 stacc below", "place dyn b1.1 above", "place slur b1.1 below"),
        values=(NOTE, PASSAGE, ("SIDE", _one_of(SIDES)), ("MARK", _one_of((*SIDED_MARKS, *HEAD_SIDES, "tuplet"))),
                ("KIND", "dyn, text, chord, figured-bass, " + _one_of(SIDED_SPANS)))),
    Command("line", "choose how a line is drawn", (
        ("line KIND ADDRESS LINE", "the line that starts there"),
        ("line ID LINE", "the same, by its id"),
        ("line pedal ADDRESS PEDAL", "how a pedal is drawn"),
        ("line ... auto", "the usual line again")),
        ("line slur b1.1 dashed", "line slur b1.1 auto", "line pedal b1.1 signs"),
        values=(NOTE, ("KIND", "slur, cresc, dim, glissando, slide"), ("LINE", _one_of(LINES)),
                ("PEDAL", "line (the usual one), signs (Ped. and a star), sign (Ped. alone) or sign-line (Ped. and a line)"))),
    Command("color", "colour a note, a sign or a line", (
        ("color ADDRESS[:PITCH] COLOR", "a note, or every note of a chord"),
        ("color PASSAGE COLOR", "every note there, or those of one pitch"),
        ("color KIND ADDRESS COLOR", "words, a dynamic or a line that starts there"),
        ("color ID COLOR", "the same, by its id"),
        ("color ... auto", "black again")),
        ("color b1.1 #C00000", "color b1-b2:E4 #C00000", "color dyn b1.1 #0000C0", "color b1.1 auto"),
        values=(NOTE, PASSAGE, ("COLOR", "#RRGGBB"), ("KIND", "dyn, text, slur, cresc, dim, pedal, glissando, slide, rit, accel, rall"))),
    Command("bracket", "show or hide the bracket of a tuplet", (
        ("bracket ADDRESS SWITCH", "the tuplet of the note there"),
        ("bracket ADDRESS auto", "a bracket where no beam joins the notes")),
        ("bracket b4.1 no", "bracket b4.1 auto"), values=(NOTE, ("SWITCH", _one_of(BRACKETS)))),
    Command("tuplet-number", "hide the number of a tuplet, or show the ratio", (
        ("tuplet-number ADDRESS SHOWN", "the tuplet of the note there"), ("tuplet-number ADDRESS auto", "one number, such as 3")),
        ("tuplet-number b4.1 none", "tuplet-number b4.1 both"), values=(NOTE, ("SHOWN", "none, actual (3) or both (3:2)"))),
    Command("tuplet-note", "show a note value with the number of a tuplet", (
        ("tuplet-note ADDRESS SHOWN", "the tuplet of the note there"), ("tuplet-note ADDRESS auto", "no note value")),
        ("tuplet-note b4.1 actual",), values=(NOTE, ("SHOWN", "actual (one note value) or both (one on each side of the ratio)"))),
    Command("font", "write words in bold or italic", (
        ("font KIND ADDRESS FONT", "the words that start there"), ("font ID FONT", "the same, by the id of the words"),
        ("font ... auto", "plain")),
        ("font text b1.1 italic", "font text b1.1 auto"), values=(NOTE, ("KIND", "text, rit, accel, rall"), ("FONT", _one_of(FONTS)))),
    Command("frame", "draw a frame around words", (
        ("frame KIND ADDRESS FRAME", "the words that start there"), ("frame ID FRAME", "the same, by the id of the words"),
        ("frame ... auto", "no frame")),
        ("frame text b1.1 rectangle", "frame text b1.1 auto"), values=(NOTE, ("KIND", "text, rit, accel, rall"), ("FRAME", _one_of(FRAMES)))),
    Command("point", "turn a marcato upside down", (
        ("point ADDRESS down", "the marcato on the note there"),
        ("point PASSAGE down", "every note there that has a marcato"), ("point ADDRESS auto", "pointing up")),
        ("point b1.1 down",), values=(NOTE, PASSAGE)),
    Command("size", "draw notes small, and play them", (
        ("size ADDRESS small", "one note, chord or rest"), ("size RANGE small", "all of a passage, such as a cadenza"),
        ("size PASSAGE small", "from a note to a note, rests too"),
        ("size ... auto", "the usual size")),
        ("size b1.1 small", "size b1-b2 small", "size b1.2-b2.1 small", "size b1-b2 auto"), values=(NOTE, RANGE, PASSAGE)),
    Command("hide", "hide notes that are played, or print them again", (
        ("hide ADDRESS[:PITCH]", "a note, a whole chord or one note of it; it is still played, checked and counted"),
        ("hide PASSAGE", "every note, grace note and rest there, such as a voice that holds a written-out ornament"), ("hide BAR", "all of the bar"),
        ("hide ... off", "printed again")),
        ("hide b1.1", "hide b1.1-b2.1", "hide R/b1", "hide b1-b2 off"), values=(NOTE, ("PASSAGE", PASSAGE[1].replace("; rests and grace notes are left out", "")), ("BAR", "e.g. R2/b3"))),
    Command("rest", "hide rests, or print them again", (
        ("rest ADDRESS hidden", "one rest is not printed; it still fills its time"), ("rest PASSAGE hidden", "every rest there, such as those that only fill a voice"),
        ("rest BAR hidden", "every rest of the bar"), ("rest ... shown", "printed again")),
        ("rest R/b1.2 hidden", "rest b1-b2 hidden", "rest b1-b2 shown"), values=(("ADDRESS", "a rest, e.g. R2/b3.2"), PASSAGE, ("BAR", "e.g. R2/b3"))),
    Command("cross-staff", "draw notes on the other staff, in their voice", (
        ("cross-staff ADDRESS yes", "one note, chord or rest"), ("cross-staff RANGE yes", "all notes of a staff or voice, whose name the range has"),
        ("cross-staff PASSAGE yes", "from a note to a note of a staff or voice"),
        ("cross-staff ... auto", "on its own staff")),
        ("cross-staff R/b1.2 yes", "cross-staff L/b1-b2 yes", "cross-staff R/b1.1-b1.2 yes", "cross-staff L/b1-b2 auto"), values=(NOTE, RANGE, PASSAGE)),
    Command("fingering", "set a finger number", (("fingering ADDRESS[:PITCH] FINGER", "set or remove it"),
        ("fingering PASSAGE FINGER", "every note there")),
            ("fingering b1.1:E4 2", "fingering b1.1 off", "fingering b1-b2 off"), values=(NOTE, PASSAGE, ("FINGER", "0 to 5, or off"))),
    Command("velocity", "set how loud a note is played", (
        ("velocity ADDRESS[:PITCH] N", "override the dynamics for that note"),
        ("velocity PASSAGE N", "every note there")),
        ("velocity b1.1:E4 100", "velocity b1.1 off", "velocity b1-b2 90"),
        values=(NOTE, PASSAGE, ("N", "1 to 127, or off to follow the dynamics"))),
    Command("notehead", "change a notehead", (("notehead ADDRESS[:PITCH] SHAPE", "set or remove the shape"),
        ("notehead PASSAGE SHAPE", "every note there, or those of one pitch")),
            ("notehead b1.1 diamond", "notehead b1.1 off", "notehead b1-b2 cross"), values=(NOTE, PASSAGE, ("SHAPE", _one_of(NOTEHEADS) + ", or off"))),
    Command("regroup", "notate rhythms along the meter", (
        ("regroup RANGE", "cut ties along the beats and join held notes; what sounds stays the same"),),
        ("regroup b1-b4",), values=(RANGE,)),
    Command("courtesy", "show an accidental that is already in force", (
        ("courtesy ADDRESS[:PITCH] [KIND]", "add or remove it"),
        ("courtesy PASSAGE [KIND]", "every note there")),
        ("courtesy b1.1:E4", "courtesy b1-b2 off", "courtesy b1.1:E4 editorial", "courtesy b1.1:E4 plain", "courtesy b1.1 off"),
        values=(NOTE, PASSAGE, ("KIND", "cautionary (in parentheses, default), editorial (in brackets), plain (without either) or off"))),
    Command("grace", "add a grace note", (
        ("grace ADDRESS PITCH [LENGTH] [KIND]", "before the note there, or after it"),),
        ("grace b1.2 A5", "grace b1.2 G5 1/16 appoggiatura", "grace b1.2 E5 after"),
        values=(NOTE, PITCH, ("LENGTH", "its printed value (default 1/8)"),
                ("KIND", _one_of(GRACES) + " (default acciaccatura)"))),
    Command("tuplet", "group notes as an explicit tuplet", (
        ("tuplet A:N START END", "write the notes at their sounding length, then group first to last"),
        ("tuplet A:N START END A:N START END ...", "the outer tuplet, then each tuplet inside it")),
        ("tuplet 3:2 b4.1 b4.1+1/3",),
        values=(START_END, ("A:N", "A notes in the time of N, e.g. 3:2 or 2:3"))),
    Command("enharmonic", "respell notes", (
        ("enharmonic ADDRESS[:PITCH]", "the other spelling; the whole tie chain follows"),
        ("enharmonic RANGE SIDE", "respell a range")),
        ("enharmonic b3.1", "enharmonic b1-b4 flats"), values=(NOTE, RANGE, ("SIDE", "flats or sharps"))),
    Command("replace", "replace one pitch with another", (
        ("replace OLD NEW [in RANGE]", "in the range, or in the whole score"),),
        ("replace E4 Eb4 in b1-b4", "replace F# F"),
        values=(RANGE, ("OLD, NEW", "both with an octave (B4 Bb4), or both without for every octave (B Bb)"))),
    Command("transpose", "transpose bars", (("transpose RANGE DIRECTION INTERVAL", "move notes and chord symbols"),),
            ("transpose b1-b4 up M2", "transpose piano/b1-b2 down P8"),
            values=(RANGE, ("DIRECTION", "up or down"),
                    ("INTERVAL", "P, M, m, A or d and a number, e.g. P4, m3; compound intervals are allowed"))),
    Command("octave", "move bars by an octave", (
        ("octave DIRECTION RANGE", "transpose by an octave"),
        ("octave line START END LINE [--keep-written]", "the same as `ottava`")),
        ("octave up R1/b1-b2", "octave line b1.1 b2.1 8va"),
        options=(("--keep-written", "as for `ottava`"),),
        values=(RANGE, ("DIRECTION", "up or down"), ("LINE", _one_of(OCTAVE_LINES)))),
    # ---- voices and chords ----
    Command("split", "move the lower notes of a chord to another voice", (
        ("split chord ADDRESS [--voice N]", "the top note stays"),), ("split chord L/b1.1 --voice 2",),
        options=(("--voice N", "the voice for the other notes, 1 to 4 (default: the next one)"),), values=(NOTE,)),
    Command("swap", "exchange two voices of a staff", (
        ("swap voices VOICE VOICE [in RANGE]", "in the range, or in the whole score"),),
        ("swap voices R1 R2 in b1-b4",), values=(VOICE, PLAIN_RANGE)),
    Command("join", "merge two voices with the same rhythm into chords", (
        ("join voices VOICE VOICE [in RANGE]", "the second voice joins the first"),),
        ("join voices R1 R2 in b5",), values=(VOICE, PLAIN_RANGE)),
    # ---- copy and paste ----
    Command("copy", "copy bars", (
        ("copy RANGE", "to the project's clipboard"),
        ("copy RANGE to bN", "over other bars of the same part and voice; for another part, `copy RANGE` and then `paste`")),
        ("copy b1-b2", "copy b1-b2 to b7"), values=(RANGE, BAR)),
    Command("cut", "move bars to the clipboard", (("cut RANGE", "leaves rests"),), ("cut b1-b2",), values=(RANGE,)),
    Command("paste", "paste the clipboard", (
        ("paste [ID/]bN [--octave DIRECTION]", "from that bar on; a transposing instrument keeps the sound"),),
        ("paste b7", "paste b7 --octave up"),
        options=(("--octave DIRECTION", "up or down: paste an octave higher or lower"),), values=(PART, BAR)),
    # ---- marks and text ----
    Command("dyn", "add a dynamic", (
        ("dyn ADDRESS VALUE", "replaces the dynamic there, on that staff"),
        ("dyn ADDRESS VALUE=N", "played at velocity N, 1 to 127, instead of the usual one"),
        ('dyn ADDRESS --text "WORDS" [--velocity N]', "a dynamic in words; it changes playback only with a velocity")),
        ("dyn b1.1 p", "dyn b1.1 p=40", "dyn piano.L/b3.1 sfz", 'dyn b1.1 --text "sotto voce"'),
        options=(("--text WORDS", "words instead of a dynamic sign"),
                 ("--velocity N", "how loud the words are played, 1 to 127")),
        values=(ADDRESS, ("VALUE", _one_of(DYNAMICS)))),
    _words_line("cresc", "draw a crescendo hairpin", "cresc b1.1 b2.3", 'cresc b1.1 b2.3 "cresc."'),
    _words_line("dim", "draw a diminuendo hairpin", "dim b3.1 b4.end", 'dim b3.1 b4.end "poco a poco dim."'),
    Command("mark", "add marks to a note", (("mark ADDRESS MARK...", "one or more marks"),
        ("mark PASSAGE MARK...", "every note there")),
            ("mark b1.1:E4 stacc acc", "mark b1.4 ferm", "mark R1/b1.1-b1.2 stacc"),
            values=(NOTE, PASSAGE, ("MARK", _one_of(MARKS) + "; short names: "
                           + ", ".join(f"{k} ({v})" for k, v in MARK_ALIASES.items() if k != v)
                           + "; a rest takes only " + _one_of(REST_MARKS)))),
    Command("unmark", "remove marks from a note", (("unmark ADDRESS MARK...", "one or more marks"),
        ("unmark PASSAGE MARK...", "every note there that has them")),
            ("unmark b1.1 stacc", "unmark b1-b2 stacc"), values=(NOTE, PASSAGE, ("MARK", "as for `mark`"))),
    Command("slur", "slur notes", (
        ("slur START END [from-grace] [to-grace]", "from the first to the last note, also across staves or voices"),),
        ("slur R1/b1.1 b2.1", "slur R1/b1.1 L1/b2.1"),
        options=(("from-grace", "start on the grace notes before START"),
                 ("to-grace", "end on the grace notes before END")), values=(START_END,)),
    Command("spelling", "choose how a chord symbol is spelled", (
        ('spelling chord ADDRESS TEXT', "what is printed after the root; `""` prints nothing there"),
        ("spelling chord ADDRESS auto", "the usual spelling again")),
            ('spelling chord b1.1 "mi7"',), values=(ADDRESS, ("TEXT", "e.g. mi7, M7 or +"))),
    Command("chord", "add a chord symbol", (("chord symbol ADDRESS SYMBOL", "above the staff; `Cmi7`, `CM7`, `C7sus` and other spellings are kept as you write them"),),
            ("chord symbol b1.1 Dm7", "chord symbol b2.3 Bb7/D", "chord symbol b3.1 N.C."),
            values=(ADDRESS, ("SYMBOL", "ROOT[KIND][DEGREES][/BASS] or N.C.; KIND: m, 7, maj7, m7, dim, dim7, m7b5, "
                              "aug, aug7, mMaj7, 6, m6, 9, maj9, m9, 11, maj11, m11, 13, maj13, m13, sus2, sus4, 5; "
                              "DEGREES such as add9, b9, #11"))),
    Command("figured-bass", "add figures below the staff", (("figured-bass ADDRESS FIGURE...", "top to bottom"),),
            ("figured-bass b1.1 6 #4",),
            values=(ADDRESS, ("FIGURE", "an interval above the bass, optionally prefixed with #, b or n"))),
    _line("pedal", "draw a sustain pedal line", "pedal L/b1.1 b1.4"),
    Command("text", "add words above a staff", (('text ADDRESS "WORDS"', "printed as written"),),
            ('text b1.1 "dolce"',), values=(ADDRESS,)),
    Command("lyrics", "put syllables on the notes of a voice", (
        ('lyrics ADDRESS "TEXT" [--verse N]', "from the address on, one syllable a note"),),
        ('lyrics R1/b1.1 "Sun- light on"', 'lyrics R1/b1.1 "la la" --verse 2'), options=(VERSE,),
        values=(ADDRESS, ("TEXT", "words separated by spaces; `-` joins a syllable to the next, `_` extends the "
                                  "previous one, `*` skips a note, `‿` joins two syllables"))),
    Command("remove", "remove any element: a mark, a line, a sign that holds, a structure", (
        ("remove dyn ADDRESS [--text]", "a dynamic"),
        ("remove KIND ADDRESS", "any element: a sign on a note, a line that starts there, a colour, a bar line and the others"),
        ("remove KIND ID", "the same, by the id in `clefcore view`"),
        ("remove line|color|place|font|frame KIND ADDRESS", "the look of a line, a dynamic or words, e.g. remove line slur b1.1"),
        ("remove kit PART SOUND", "the place of a percussion sound on the staff"),
        ("remove spelling chord ADDRESS", "the printed text of a chord symbol"),
        ("remove chord symbol ADDRESS", "a chord symbol"),
        ("remove kept ADDRESS", "what an import kept there without understanding it"),
        ("remove grace ADDRESS[:PITCH] [after]", "grace notes before the note, or after it"),
        ("remove tuplet ADDRESS", "an explicit tuplet that starts there"),
        ("remove lyrics ADDRESS [--verse N]", "syllables from there to the end of the voice"),
        ("remove lyric ADDRESS [--verse N]", "one syllable"),
        ("remove rehearsal bN", "a rehearsal mark"), ("remove movement bN", "a movement heading"),
        ("remove repeat RANGE", "the repeat signs of those bars"), ("remove volta bN", "the ending that starts there"),
        ("remove jump bN [KIND]", "jumps and markers of a bar"), ("remove group ID", "the group that starts with a part"),
        ("remove meter bN [--keep-bars | --pad-bars]", "a change of meter: the bars are laid out again in the one before"),
        ("remove key bN", "a change of key"), ("remove key PART/bN", "a key of that part alone"),
        ("remove clef ADDRESS", "a change of clef, with a staff if the part has two"),
        ("remove tempo ADDRESS", "a tempo mark"),
        ("remove instrument ID", "a part and its music"),
        ("remove instrument ID/bN", "the change of instrument at that bar"),
        ("remove voice LANE/bA[-bB]", "a second, third or fourth voice"),
        ("remove title", "a text of the title page, or information about the work: any field that `meta` takes"),
        ("remove ID", "the one note, mark, line or tuplet with that id in `clefcore view`, e.g. s000025")),
        ("remove dyn b1.1", "remove slur R1/b1.1", "remove rehearsal b3", "remove lyrics R1/b1.1 --verse 1",
         "remove key b3", "remove clef L/b3", "remove stacc b1.1", "remove barline b8"),
        options=(("--text", "with dyn: only a dynamic in words"), VERSE,
                 ("--keep-bars", "with meter: keep the length of every bar"), ("--pad-bars", "with meter: fill short bars with rests")),
        values=(ADDRESS, BAR, PART, ("KIND", _one_of(KINDS) + "; also the short names of marks, such as stacc; for a jump: "
                                     + _one_of(MARKERS + JUMPS)))),
    # ---- bars and structure ----
    Command("insert", "insert notes that move the later ones, or empty bars", (
        ("insert notes [VOICE] before|after ADDRESS: ITEMS", "the later notes of the voice move inside the bar; without a meter the bar grows"),
        ("insert bars COUNT after bN", ""), ("insert bars COUNT before bN", ""), ("insert bars COUNT at end", "")),
        ("insert bars 2 after b2", "insert bars 1 before b1", "insert bars 4 at end", "insert notes before b1.1: E5/8 D5"),
        values=(BAR, VOICE, ADDRESS, ("ITEMS", "as for write, without | and beats; or NOTES LENGTH [MARKS], separated by `;`"))),
    Command("meter", "change the meter from a bar on", (
        ("meter bN METER [--keep-bars | --pad-bars] [--hidden | --force]", "lays the notes out again up to the next meter change; bars without notes keep their number"),
        ("meter bN free", "no meter from there on: each bar becomes as long as the notes written in it"),
        ("meter bN X", "the same, with a large X printed in place of the meter"),),
        ("meter b1 2/4", "meter b1 5/4 --pad-bars", "meter b1 free", "meter b3 4/4 --force"),
        options=(("--keep-bars", "keep the length of every bar"),
                 ("--hidden", "in force, but not printed"),
                 ("--force", "printed also where it is in force already; such a sign is left out otherwise"), ("--pad-bars", "fill short bars with rests and keep the pickup")),
        values=(BAR, ("METER", "e.g. 3/4, 6/8, C, C|, additive groups such as 3+2/8, free or X"))),
    Command("key", "change the key from a bar on", (
        ("key bN KEY [--hidden | --force]", "for every part, at concert pitch"),
        ("key PART/bN KEY [--hidden | --force]", "for that part alone, at concert pitch, whatever the others change to"),
        ("key PART/bN off", "that part follows the others again")),
            ("key b1 D", "key b3 Bbm", "key b1 -3", "key violin/b2 F", "key violin/b3 off", "key b3 C --force", "key b1 D --hidden"),
            options=(("--force", "printed also where it is in force already; such a sign is left out otherwise"), ("--hidden", "in force, and not printed")),
            values=(BAR, ("KEY", "a major key (D), a minor key (Bbm) or a number of sharps, negative for flats"))),
    Command("written-key", "choose between two keys that sound alike", (
        ("written-key PART KEY", "this key wherever the part would have the other one: Db, not C#; the notes stay as they are"),
        ("written-key PART flats", "Db and Gb, not C# and F#"), ("written-key PART sharps", "B and F#, not Cb and Gb"),
        ("written-key PART auto", "the usual ones again")),
            ("written-key violin Db", "written-key violin flats", "written-key violin auto"),
            values=(PART, ("KEY", "a key with 5 to 7 sharps or flats, as the player reads it: Db or C#, Gb or F#, B or Cb"))),
    Command("clef", "change the clef of a staff", (("clef ADDRESS CLEF", "from that bar or beat on"),),
            ("clef L/b3 treble", "clef R/b3.3 bass"),
            values=(("ADDRESS", "a bar or beat, with a staff if the part has two, e.g. L/b5 or b3.3"),
                    ("CLEF", _one_of(CLEFS)))),
    Command("tempo", "add a tempo mark", (('tempo ADDRESS BPM [UNIT] ["TEXT"] [--shown "MARK" | --hidden]', "replaces the mark there; BPM is played"),
                                                 ('tempo ADDRESS OLD=NEW [BPM] ["TEXT"]', "a metric modulation: the old note value lasts as long as the new one, and the tempo is worked out")),
            ("tempo b1 96", "tempo b5 1/4.=1/4", 'tempo b1 60 1/4. "Andante"', "tempo b2.3 100", 'tempo b1 96 --shown "c. 96"', "tempo b1 112 --shown 92"),
            options=(("--shown", 'what the mark prints instead of BPM: "c. 96", "60-72", 92, or "(92)" for a mark in parentheses; auto for BPM itself'),
                     ("--hidden", "played, and not printed")),
            values=(("ADDRESS", "a bar or beat, e.g. b1 or b2.3"), ("BPM", "beats a minute, from 1 to 10000"),
                    ("UNIT", "the note value that beats, in whole notes (default 1/4)"),
                    ("OLD=NEW", "the note value before and after the mark, e.g. 1/4.=1/4; BPM then only for a tempo that does not follow from the one before"))),
    Command("rehearsal", "add a rehearsal mark", (('rehearsal bN "TEXT"', "at the start of the bar"),),
            ("rehearsal b3 A",), values=(BAR,)),
    Command("barline", "set the line at the end of a bar", (("barline bN STYLE", ""),),
            ("barline b2 double", "barline b8 final", "barline b3 dashed"), values=(BAR, ("STYLE", _one_of(BARLINES)))),
    Command("bar", "set the length, number or layout of a bar", (
        ("bar bN length LENGTH", "a short bar; what it cuts must be rests"),
        ("bar bN count SWITCH", "count the bar in the printed numbers"),
        ("bar bN system-break SWITCH", "start a new line of music (a system) at the bar"),
        ("bar bN page-break SWITCH", "start a new page at the bar")),
        ("bar b8 length 3/4", "bar b8 length full", "bar b8 count off", "bar b3 system-break on", "bar b5 page-break on"),
        values=(BAR, ("LENGTH", "in whole notes, at most a full bar, or full"), ("SWITCH", "on or off"))),
    Command("repeat", "repeat bars", (("repeat RANGE [TIMES]", "start and end repeat signs"),),
            ("repeat b1-b4", "repeat b1-b4 3"),
            values=(PLAIN_RANGE, ("TIMES", "how often the section is played, 2 to 10 (default 2)"))),
    Command("volta", "mark an ending", (('volta RANGE NUMBERS [--open] [--text "TEXT"]', "replaces endings it overlaps"),),
            ("volta b3-b4 1", "volta b5 2 --open", 'volta b3-b4 1 --text "First time only"'),
            options=(("--open", "leave the end of the bracket open"), ("--text", "print these words and not the numbers"),),
            values=(PLAIN_RANGE, ("NUMBERS", "the passes that play it, e.g. 1 or 1,2"))),
    Command("jump", "add a jump or its target", (("jump bN KIND [NAME]", "a D.S. or To Coda goes to the sign of its name, or else to the nearest"),),
            ("jump b1 segno", "jump b8 ds-al-coda", "jump b5 segno B"),
            values=(BAR, ("KIND", f"at the start of the bar: {_one_of(MARKERS)}; at its end: {_one_of(JUMPS)}"),
                    ("NAME", "one word, for a score with two segni or codas"))),
    Command("movement", "start a movement", (('movement bN "TITLE"', "printed bar numbers restart there"),),
            ('movement b5 "Adagio"',), values=(BAR,)),
    Command("concert-pitch", "draw the whole score as it sounds", (
        ("concert-pitch on", "for a conductor: the drawing and the exported score; the commands and every single part stay in written pitch"),
        ("concert-pitch off", "every part as its player reads it, as usual")), ("concert-pitch on", "concert-pitch off")),
    Command("unfold", "write repeats and jumps out as played", (("unfold", "the whole score, bars numbered from 1"),),
            ("unfold",)),
    Command("meta", "set a text of the score", (('meta FIELD ["TEXT"]', "without TEXT the field is removed"),),
            ('meta title "Waltz"', 'meta composer "A. Nonymous"', "meta composer"), values=(("FIELD", _one_of(META_FIELDS)),)),
    # ---- instruments ----
    Command("change", "change an instrument", (
        ("change instrument ID INSTRUMENT", "the whole part; the sound stays"),
        ("change instrument ID/bN INSTRUMENT", "from a bar on; the written notes stay"),
        ("change instrument ID concert", "write a transposing part at concert pitch")),
        ("change instrument violin viola", "change instrument violin/b3 clarinet-bb"),
        values=(PART, BAR, INSTRUMENT)),
    Command("transposition", "say how a part sounds, where its instrument does not", (
        ("transposition PART PITCH", "a written C sounds this pitch, as in Trumpet in Eb; what sounds stays"),
        ("transposition PART up|down INTERVAL", "with the octave, e.g. down M9 for a horn in Bb basso"),
        ("transposition PART sounding", "the part is written as it sounds"),
        ("transposition PART off", "the transposition of the instrument again"),
        ("transposition PART/bN ...", "any of these from a bar on; the written notes stay")),
        ("transposition violin Bb", "transposition violin down M9", "transposition violin/b3 A"),
        values=(PART, BAR, ("PITCH", "a step with # or b, no octave: the one nearest to the usual sound of the instrument"),
                ("INTERVAL", "e.g. m3, P5, M9"))),
    Command("sound", "say how a part is played, where its instrument does not", (
        ("sound PART program N", "the General MIDI program, from 1 to 128"),
        ("sound PART volume N", "from 0 to 100"),
        ("sound PART pan N", "in degrees: -90 is left, 0 the middle, 90 right"),
        ("sound PART auto", "as Clefcore plays the instrument; also for one value, as in volume auto"),
        ("sound PART/bN ...", "any of these from a bar on")),
        ("sound violin program 49 volume 80 pan -30", "sound violin volume auto", "sound violin/b3 program 46"),
        values=(PART, BAR)),
    Command("kit", "choose where a percussion sound is written", (
        ("kit PART SOUND PLACE [HEAD]", "for the whole part; the place is named as in the treble clef"),
        ("kit PART SOUND auto", "the usual place and note head again")),
        ("kit drums hihat G5 cross", "kit drums snare auto"),
        values=(PART, ("SOUND", _one_of(DRUMS) + "; or drumN for another MIDI key, such as drum97"), ("HEAD", _one_of(NOTEHEADS)))),
    Command("staff-lines", "set the number of staff lines", (
        ("staff-lines PART N", "from 1 to 9, for the whole part"), ("staff-lines PART auto", "as many as the instrument has")),
        ("staff-lines drums 1", "staff-lines violin auto"), values=(PART,)),
    Command("position", "move one percussion note, or a rest, on the staff", (
        ("position ADDRESS[:SOUND] PLACE", "apart from the others of its sound"),
        ("position PASSAGE PLACE", "every note there that can move"), ("position ADDRESS[:SOUND] auto", "where the kit writes it"),
        ("position REST PLACE", "a place such as G5, or steps from the middle line such as +4"),
        ("position REST auto", "where the drawing program puts it")),
        ("position drums/b1.1:snare E5", "position b1.2 +4"), values=(NOTE, PASSAGE, ("REST", "the address of a rest"))),
    Command("move", "reorder instruments", (
        ("move instrument ID before OTHER", ""), ("move instrument ID after OTHER", "")),
        ("move instrument violin after piano",), values=(PART, ("OTHER", "another part id"))),
    Command("duplicate", "copy an instrument and its music", (
        ('duplicate instrument ID [--id NEW] [--name "NAME"]', "below the original"),),
        ('duplicate instrument violin --id vl2 --name "Violin 2"',),
        options=(("--id NEW", "the id of the copy"), ("--name NAME", "its printed name")), values=(PART,)),
    Command("rename", "rename an instrument", (('rename instrument ID "NAME"', "the id stays the same"),),
            ('rename instrument violin "Violin I"',), values=(PART,)),
    Command("group", "join parts with a bracket", (
        ('group FIRST LAST [SYMBOL] ["NAME"] [--short "NAME"] [--no-barline]', "replaces a group that starts with FIRST"),),
        ('group violin piano bracket "All"', 'group violin piano bracket "Strings" --short "Str."', "group violin piano brace --no-barline"),
        options=(("--short NAME", "the name on the systems after the first"), ("--no-barline", "do not draw bar lines through the group")),
        values=(("FIRST, LAST", "part ids, top to bottom"), ("SYMBOL", _one_of(GROUP_SYMBOLS) + " (default bracket)"))),
    Command("shift", "move the music from a place on", (
        ("shift ADDRESS right LENGTH", "rests come in, and bars at the end when the notes need them"),
        ("shift ADDRESS left LENGTH", "it takes the place of what stood before the address for that length"),),
        ("shift b3 right 1/4", "shift b3 left 1/2", "shift violin/b2.3 right 1/2"),
        values=(("ADDRESS", "a bar or beat; with a part, a staff or a voice before it, only that moves"),
                ("LENGTH", "in whole notes: 1/4, 3/8, 1/4., 2"))),
    # ---- composition aids ----
    Command("augment", "double the lengths", (("augment RANGE [to bN]", "in place, or from another bar on"),),
            ("augment b1-b2 to b5",), values=(RANGE, BAR)),
    Command("diminish", "halve the lengths", (("diminish RANGE [to bN]", "in place, or from another bar on"),),
            ("diminish b1-b2 to b7",), values=(RANGE, BAR)),
    Command("invert", "mirror a melody in the key", (
        ("invert RANGE [around PITCH]", "one axis for every voice (default: the first note)"),),
        ("invert R1/b1-b2 around E4",), values=(RANGE, PITCH)),
    Command("retrograde", "reverse bars in time", (("retrograde RANGE", "bars of one length"),),
            ("retrograde R1/b1-b2",), values=(RANGE,)),
)

ENTRIES: dict[str, Command] = {c.name: c for c in _ALL}


def details(name: str) -> str:
    """The behaviour notes of the command table (catalog.py), without table escapes."""
    from .catalog import ROWS
    return "\n".join(text.replace("\\|", "|") for _, rows in ROWS for _, verbs, text in rows
                     if name in verbs or not verbs and text.startswith(f"`{name} "))
