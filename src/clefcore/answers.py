"""The answers of Clefcore as types: `EditAnswer` for `Project.edit`, `CompareAnswer` for `Project.compare`, and so on.

    from clefcore.answers import CompareAnswer

An answer is a plain dictionary. Later versions may add fields. Written by tools/generate_answers.py from answers.schema.json, which other
languages can read: change that file, and run the tool.
"""
from __future__ import annotations

from typing import Any, Literal, TypedDict


class _EditAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project now
    changed: bool  # whether the score is another one than before
    bars: list[int]  # the bars that changed
    warnings: list[str]  # what `check` would warn of
    dropped: list[str]  # what the edit took away without being asked, such as a slur whose note is gone
    left_out: list[str]  # signs that say what is in force already, and so were not written
    notes: list[str]  # what else is good to know, such as where the next note goes


class EditAnswer(_EditAnswer, total=False):
    """What an edit did. `write` and `append` answer in the same way."""
    reason: str  # why nothing changed
    preview: str  # with dry_run: the bars as they would be, as bar text
    diff: Changes  # with diff: what changed
    dry_run: bool  # true when nothing was saved


WriteAnswer = EditAnswer


AppendAnswer = EditAnswer


class Changes(TypedDict):
    """What changed, before and after."""
    bars: list[ChangedBar]  # the bars whose notes differ
    marks_added: list[str]  # the signs that are new, as edit commands
    marks_removed: list[str]  # the signs that are gone, as edit commands
    bars_added: list[str]  # bars that only the later version has, such as 5 or 5-8
    bars_removed: list[str]  # bars that only the earlier version has, with their numbers there


class _ChangedBar(TypedDict):
    bar: int  # its number
    before: str  # its voices before, as bar text
    after: str  # its voices after, as bar text


class ChangedBar(_ChangedBar, total=False):
    """A bar before and after."""
    old_bar: int  # its number before, where that was another one


class _BarsAlone(TypedDict):
    bars: str  # their numbers, such as 5 or 5-8


class BarsAlone(_BarsAlone, total=False):
    """Bars that only one of two scores has."""
    after: int  # the bar of the other score that they follow
    among: str  # the equal bars around them, any of which can be the one meant


class DiffAnswer(TypedDict):
    """What changed between two versions."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    a: int  # the earlier version
    b: int  # the later version
    bars: list[ChangedBar]  # the bars whose notes differ
    marks_added: list[str]  # the signs that are new, as edit commands
    marks_removed: list[str]  # the signs that are gone, as edit commands
    bars_added: list[str]  # bars that only the later version has, such as 5 or 5-8
    bars_removed: list[str]  # bars that only the earlier version has, with their numbers there
    same: bool  # whether nothing that was asked for differs
    not_compared: list[str]  # what differs, or may differ, and was not asked for


class NewAnswer(TypedDict):
    """A project that was created."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    file: str  # the project
    version: int  # its version, 0
    parts: list[str]  # the ids of its parts
    bar_count: int  # how many bars it has
    show: str  # the bars, as bar text


class ImportAnswer(TypedDict):
    """A project made from a file."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    file: str  # the project
    version: int  # its version, 0
    parts: list[str]  # the ids of its parts
    bar_count: int  # how many bars it has
    lossless: bool  # whether everything in the file was read
    report: ImportReport  # what was not read, or not as it was
    warnings: list[str]  # what `check` warns of


class ImportReport(TypedDict):
    """What import did with the file."""
    not_represented: dict[str, list[int]]  # what is lost: its name, and the numbers of the bars that had it
    altered: list[str]  # what was changed or left out, in words
    kept: dict[str, list[int]]  # what is not understood, and is written back on export: its name, and the bars
    notes: list[str]  # everything said in words, `altered` too


class _InfoAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project
    meta: dict[str, str]  # the texts of the score: title, composer and so on
    parts: list[PartInfo]  # its parts, from the top
    bar_count: int  # how many bars it has
    first_bar: int  # the number of the first bar, 0 for a pickup
    last_bar: int  # the number of the last bar
    pickup: bool  # whether it starts with a pickup
    not_counted: list[int]  # the bars that are left out of the printed numbers
    meters: list[str]  # the meters and where they start, such as b1 4/4
    keys: list[str]  # the keys and where they start, such as b1 D
    tempos: list[str]  # the tempo marks and where they stand


class InfoAnswer(_InfoAnswer, total=False):
    """The parts, bars, meters, keys and tempos of a score."""
    concert_pitch: bool  # true for a score drawn at concert pitch


OpenAnswer = InfoAnswer


class _PartInfo(TypedDict):
    id: str  # its id, used in addresses
    name: str  # its printed name
    instrument: str  # its instrument, as `instruments` names it
    staves: int  # how many staves it has
    clefs: list[str]  # its clefs, such as staff 1 treble


class PartInfo(_PartInfo, total=False):
    """A part."""
    keys: list[str]  # the keys of its own, and where they start
    written_keys: list[str]  # which of two keys that sound alike it is written in
    transposition: list[str]  # how it sounds, and from where
    sound: list[SoundAt]  # how it is played, where that is not the usual way of its instrument


class _SoundAt(TypedDict):
    bar: int  # the bar


class SoundAt(_SoundAt, total=False):
    """How a part is played from a bar on."""
    program: int  # the General MIDI program, from 1
    volume: float  # the volume, 0 to 100
    pan: float  # the place from left to right, -90 to 90


class _ShowAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version shown
    text: str  # the bars, a line for each voice


class ShowAnswer(_ShowAnswer, total=False):
    """Bars as text."""
    marks: str  # with marks: the signs, as edit commands


class DescribeAnswer(TypedDict):
    """The score in full sentences."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version described
    text: str  # a paragraph for each bar


class _ViewAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version looked at


class ViewAnswer(_ViewAnswer, total=False):
    """The information of a score by kind. Each kind that was asked for has a field."""
    notation: NotationView  # what is written
    graphics: GraphicsView  # what is seen
    playback: PlaybackView  # what is heard


class _NotationView(TypedDict):
    meta: dict[str, str]  # the texts of the score
    pitch: str  # sounding or written: how the pitches are given
    bars: list[NotationBar]  # the bars
    meters: list[MeterAt]  # the meter in force, then its changes
    tempos: list[TempoAt]  # the tempo in force, then its changes
    rehearsal: list[RehearsalAt]  # the rehearsal marks
    voltas: list[NotationVolta]  # the first and second endings
    jumps: list[JumpAt]  # the signs such as D.C. and the segno
    movements: list[MovementAt]  # the movements that start here
    parts: list[NotationPart]  # the parts


class NotationView(_NotationView, total=False):
    """What is written, also where it is not printed. Times are in quarters from the start, as exact text such as 1/3."""
    keys: list[KeyAt]  # the key in force, then its changes; not with written_pitch


class _NotationBar(TypedDict):
    bar: int  # its number
    start: str  # where it starts, in quarters
    length: str  # how long it lasts, in quarters


class NotationBar(_NotationBar, total=False):
    """A bar."""
    repeat_start: bool  # true where a repeat starts
    repeat_end: int  # how many times the repeat that ends here is played


class _MeterAt(TypedDict):
    bar: int  # the bar
    meter: str  # the meter, such as 6/8


class MeterAt(_MeterAt, total=False):
    """A meter from a bar on."""
    hidden: bool  # true when it is not printed


class _KeyAt(TypedDict):
    bar: int  # the bar
    key: str  # the key, such as F#m


class KeyAt(_KeyAt, total=False):
    """A key from a bar on."""
    hidden: bool  # true when it is not printed


class _TempoAt(TypedDict):
    at: str  # where it stands, such as b1.1
    bpm: float  # beats a minute
    unit: str  # the note value of the beat, such as 1/4.


class TempoAt(_TempoAt, total=False):
    """A tempo mark."""
    old_unit: str  # the old note value of a metric modulation
    own: bool  # true for a metric modulation with a tempo of its own
    text: str  # its words
    shown: str  # what is printed, where that is something else
    not_printed: bool  # true when it is only played


class RehearsalAt(TypedDict):
    """A rehearsal mark."""
    bar: int  # the bar
    text: str  # the mark


class _NotationVolta(TypedDict):
    first: int  # its first bar
    last: int  # its last bar
    numbers: list[int]  # the times it is played


class NotationVolta(_NotationVolta, total=False):
    """An ending that is played some times only."""
    open: bool  # true when its bracket has no end
    text: str  # what is printed, where that is not the numbers


class _JumpAt(TypedDict):
    bar: int  # the bar
    kind: str  # the sign, such as segno, coda or ds-al-coda


class JumpAt(_JumpAt, total=False):
    """A jump, or the sign it goes to."""
    name: str  # which segno or coda it is, or goes to


class MovementAt(TypedDict):
    """The start of a movement."""
    bar: int  # the bar
    title: str  # its title


class _NotationPart(TypedDict):
    id: str  # its id
    name: str  # its name
    instrument: str  # its instrument
    notes: list[NotationNote]  # its notes, one for each head
    rests: list[NotationRest]  # its rests
    directions: list[NotationDirection]  # dynamics, words, chord symbols and other signs at a place
    spans: list[LineFromTo]  # slurs, hairpins and other lines
    tuplets: list[TupletFromTo]  # its tuplets


class NotationPart(_NotationPart, total=False):
    """A part as it is written."""
    instrument_changes: list[InstrumentAt]  # where the instrument changes
    transposition: list[TranspositionAt]  # how it sounds, and from where
    keys: list[KeyAt]  # the keys of its own
    kept: list[KeptElement]  # what import did not understand and export writes back


class InstrumentAt(TypedDict):
    """A change of instrument."""
    address: str  # where it is
    instrument: str  # the new instrument


class TranspositionAt(TypedDict):
    """How a part sounds from a place on."""
    address: str  # where it starts
    written: str  # a written pitch, C4
    sounding: str  # the pitch that sounds


class _NotationNote(TypedDict):
    id: str  # its id, the same in every view and in the exported files
    event: str  # the id of the chord it is in
    bar: int  # its bar
    beat: str  # its beat, such as 2+1/8
    staff: int  # its staff, from 1
    voice: int  # its voice, from 1
    start: str  # where it starts, in quarters
    value: str  # its written length, such as 1/8.
    pitch: str  # its pitch, or its sound for percussion


class NotationNote(_NotationNote, total=False):
    """A note head."""
    tie: bool  # true when a tie starts here
    tie_to: str  # where the tie goes, if to another voice or staff
    tie_from_before: bool  # true when a tie comes from before the excerpt
    tie_past_end: bool  # true when the tie goes on after the excerpt
    hidden: bool  # true when it is played and not printed
    grace: str  # the kind of grace note
    marks: list[str]  # articulations, ornaments and other marks
    lyrics: list[Lyric]  # its syllables
    ornament_accidentals: dict[str, str]  # the accidentals above and below its ornament


class _Lyric(TypedDict):
    verse: int  # its verse
    text: str  # the syllable


class Lyric(_Lyric, total=False):
    """A syllable."""
    syllabic: str  # its place in the word: single, begin, middle or end
    extend: bool  # true when a line follows it
    line: bool  # true when a line is drawn after it, in graphics


class _NotationRest(TypedDict):
    id: str  # its id
    bar: int  # its bar
    beat: str  # its beat
    staff: int  # its staff
    voice: int  # its voice
    start: str  # where it starts, in quarters
    value: str  # its written length


class NotationRest(_NotationRest, total=False):
    """A rest."""
    whole_bar: bool  # true for the rest of a whole bar
    hidden: bool  # true when it is not printed
    marks: list[str]  # its marks, such as a fermata


class _NotationDirection(TypedDict):
    id: str  # its id
    kind: str  # its kind, such as dynamic or text
    address: str  # where it stands
    value: str  # what it says


class NotationDirection(_NotationDirection, total=False):
    """A sign at a place."""
    velocity: int  # the velocity it is given
    spelling: str  # how a chord symbol is spelled
    inversion: int  # the inversion of a chord symbol


_LineFromTo = TypedDict("_LineFromTo", {
    "id": "str",  # its id
    "kind": "str",  # its kind, such as slur or cresc
    "from": "str",  # where it starts
    "to": "str",  # where it ends
})


class LineFromTo(_LineFromTo, total=False):
    """A line from one place to another. In graphics it can have other fields, for how it is drawn."""
    text: str  # its words
    from_grace: bool  # true when it starts on a grace note
    to_grace: bool  # true when it ends on a grace note


TupletFromTo = TypedDict("TupletFromTo", {
    "id": "str",  # its id
    "from": "str",  # its first note
    "to": "str",  # its last note
    "ratio": "str",  # how many notes in the time of how many, such as 3:2
})


class KeptElement(TypedDict):
    """An element of a file that is only kept."""
    id: str  # the id of what it belongs to
    element: str  # its name in the file
    address: str  # where it stands


class _GraphicsView(TypedDict):
    heading: dict[str, str]  # the texts printed at the top
    bars: list[GraphicsBar]  # the bars
    meters: list[MeterAt]  # the meter in force, then its changes
    tempos: list[TempoAt]  # the tempo marks that are printed
    above: list[SignAbove]  # rehearsal marks, jumps and titles of movements
    voltas: list[GraphicsVolta]  # the brackets of the endings
    groups: list[PartGroup]  # the brackets and braces that join parts
    parts: list[GraphicsPart]  # the parts


class GraphicsView(_GraphicsView, total=False):
    """What is seen, at the pitch that each player reads."""
    concert_pitch: bool  # true for a score drawn at concert pitch


class _GraphicsBar(TypedDict):
    bar: int  # its number
    printed_number: int | None  # the number printed, null when it has none
    barline: str  # the bar line at its end


class GraphicsBar(_GraphicsBar, total=False):
    """A bar as it is drawn."""
    repeat_start: bool  # true where a repeat starts
    repeat_end: int  # how many times the repeat that ends here is played
    system_break: bool  # true when a new line starts after it
    page_break: bool  # true when a new page starts after it


class _SignAbove(TypedDict):
    bar: int  # the bar


class SignAbove(_SignAbove, total=False):
    """A sign above the score: one of the last three fields."""
    rehearsal: str  # a rehearsal mark
    sign: str  # a jump, or the sign it goes to
    movement: str  # the title of a movement


class _GraphicsVolta(TypedDict):
    first: int  # its first bar
    last: int  # its last bar
    text: str  # what is printed


class GraphicsVolta(_GraphicsVolta, total=False):
    """The bracket of an ending."""
    open: bool  # true when it has no end


class _PartGroup(TypedDict):
    first: str  # the first part
    last: str  # the last part
    symbol: str  # the bracket or brace
    barline: bool  # whether the bar lines go through


class PartGroup(_PartGroup, total=False):
    """Parts that are joined."""
    name: str  # the name of the group
    short: str  # its short name


class _GraphicsPart(TypedDict):
    id: str  # its id
    label: str  # the printed name
    abbreviation: str  # the short name of the later lines
    staves: int  # how many staves it has
    clefs: list[ClefAt]  # the clefs in force, then their changes
    keys: list[SignatureAt]  # the key signatures
    notes: list[GraphicsNote]  # the note heads
    rests: list[GraphicsRest]  # the rests that are printed
    words_and_signs: list[SignAt]  # dynamics, words, chord symbols and other signs
    lines: list[LineFromTo]  # slurs, hairpins and other lines
    set_beams: list[BeamFromTo]  # the beams that were set by hand
    octave_lines: list[LineFromTo]  # the lines such as 8va
    measure_repeats: list[MeasureRepeat]  # the signs that repeat the bars before


class GraphicsPart(_GraphicsPart, total=False):
    """A part as it is drawn. Some of its signs have other fields, for how they are drawn."""
    staff_lines: int  # how many lines a staff has, if not five


class ClefAt(TypedDict):
    """A clef."""
    address: str  # where it stands
    staff: int  # the staff
    clef: str  # the clef, such as treble


class _SignatureAt(TypedDict):
    bar: int  # the bar


class SignatureAt(_SignatureAt, total=False):
    """A key signature: sharps or flats."""
    sharps: int  # how many sharps
    flats: int  # how many flats
    hidden: bool  # true when it is not printed


class _GraphicsNote(TypedDict):
    id: str  # its id, the same in every view
    bar: int  # its bar
    beat: str  # its beat
    staff: int  # its staff
    voice: int  # its voice
    pitch: str  # the pitch that is read
    staff_position: int  # its place: 0 on the bottom line, 1 in the space above


class GraphicsNote(_GraphicsNote, total=False):
    """A note head as it is drawn."""
    drawn_on_staff: int  # the staff it is drawn on, if another
    type: str  # the note value, such as quarter
    dots: int  # how many dots
    tuplet: str  # the ratio of its tuplet
    beam: str  # whether a beam starts, goes on or ends here
    small: bool  # true for a small head
    slash: bool  # true for a grace note with a slash
    tie: bool  # true when a tie starts here
    signs: list[str]  # the marks drawn with it
    lyrics: list[Lyric]  # its syllables
    accidental: str  # the accidental that is drawn
    courtesy: str  # how a reminding accidental is drawn
    notehead: str  # the shape of the head
    fingering: str  # its fingering
    stem: str  # the side of the stem, where it was set
    color: str  # its colour
    bracket: str  # whether the bracket of its tuplet is drawn
    tuplet_number: str  # how the number of its tuplet is drawn
    tuplet_note: str  # which note value the number of its tuplet shows
    point: str  # which way its marcato points
    ornament_accidentals: dict[str, str]  # the accidentals above and below its ornament
    sides: dict[str, str]  # the side of each mark that was set


class _GraphicsRest(TypedDict):
    id: str  # its id
    bar: int  # its bar
    beat: str  # its beat
    staff: int  # its staff
    voice: int  # its voice


class GraphicsRest(_GraphicsRest, total=False):
    """A rest as it is drawn."""
    drawn_on_staff: int  # the staff it is drawn on, if another
    type: str  # the note value
    dots: int  # how many dots
    tuplet: str  # the ratio of its tuplet
    whole_bar: bool  # true for the rest of a whole bar
    signs: list[str]  # the marks drawn with it
    position: str  # its place, where it was set
    small: bool  # true for a small rest


class SignAt(TypedDict):
    """A sign at a place, with other fields for how it is drawn."""
    id: str  # its id
    kind: str  # its kind
    address: str  # where it stands
    value: str  # what is printed


BeamFromTo = TypedDict("BeamFromTo", {
    "id": "str",  # its id
    "from": "str",  # its first note
    "to": "str",  # its last note
})


class MeasureRepeat(TypedDict):
    """A sign that repeats the bars before it."""
    bar: int  # the bar
    bars: int  # how many bars it repeats


class PlaybackView(TypedDict):
    """What is heard, with the repeats played unless as_written."""
    played: bool  # whether repeats and jumps are played
    tempos: list[TempoPoint]  # the tempo as played
    parts: list[PlaybackPart]  # the parts


class TempoPoint(TypedDict):
    """A tempo as it is played."""
    start: str  # where it starts, in quarters
    seconds: float  # when it starts
    quarters_per_minute: float  # the tempo


class _PlaybackPart(TypedDict):
    id: str  # its id
    program: int  # the General MIDI program, from 1
    notes: list[PlaybackNote]  # the notes that sound
    pedal: list[PedalDown]  # when the pedal is down


class PlaybackPart(_PlaybackPart, total=False):
    """A part as it is heard."""
    volume: float  # the volume, 0 to 100
    pan: float  # the place from left to right, -90 to 90
    programs: list[SoundFrom]  # the later changes of sound


class _PlaybackNote(TypedDict):
    id: str  # its id
    bar: int  # its written bar
    start: str  # where it starts, in quarters
    length: str  # how long it lasts, in quarters
    seconds: float  # when it starts
    duration: float  # how many seconds it lasts
    pitch: float  # the MIDI pitch, with a half for a quarter tone
    velocity: int  # the MIDI velocity


class PlaybackNote(_PlaybackNote, total=False):
    """A note that sounds. One that is played twice is there twice."""
    tied: list[str]  # the ids of the notes tied to it
    sound: str  # the percussion sound
    ornament: str  # the sign it is a note of
    own_velocity: bool  # true when the note was given a velocity


class _SoundFrom(TypedDict):
    start: str  # where it starts, in quarters
    program: int  # the General MIDI program, from 1


class SoundFrom(_SoundFrom, total=False):
    """How a part is played from a place on."""
    volume: float  # the volume, 0 to 100
    pan: float  # the place from left to right, -90 to 90


class PedalDown(TypedDict):
    """A time with the pedal down."""
    start: str  # where it starts, in quarters
    end: str  # where it ends, in quarters
    seconds: float  # when it starts
    duration: float  # how many seconds it lasts


class FindAnswer(TypedDict):
    """The elements that were found."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project
    found: list[Found]  # the elements, in order
    count: int  # how many there are


class _Found(TypedDict):
    address: str  # where it is
    part: str  # its part, empty for the whole score
    event: str  # what it is, as text
    kind: str  # its kind, as `find` names it
    matched_by: list[str]  # which arguments it answers to


class Found(_Found, total=False):
    """An element of the score."""
    bar: int  # its bar; what belongs to the whole score has none
    id: str  # its id
    notes: list[str]  # the ids of its note heads
    verse: int  # its verse


class SummaryAnswer(TypedDict):
    """Figures about each part."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project
    parts: list[PartSummary]  # the parts


class _PartSummary(TypedDict):
    id: str  # its id
    instrument: str  # its instrument
    note_count: int  # how many notes and chords it has
    grace_note_count: int  # how many grace notes
    rest_count: int  # how many rests
    lowest: str | None  # its lowest pitch, null without notes
    highest: str | None  # its highest pitch
    lowest_sounding: str | None  # the lowest pitch that sounds
    highest_sounding: str | None  # the highest pitch that sounds
    out_of_range: int  # how many notes its instrument cannot play
    empty_bars: list[int]  # the bars without a note
    notes_per_bar: dict[str, int]  # how many notes each bar has, by its number
    dynamics: list[str]  # the dynamics it uses


class PartSummary(_PartSummary, total=False):
    """Figures about a part."""
    sounds: dict[str, int]  # how many times each percussion sound is played


class CheckAnswer(TypedDict):
    """A score without errors. One with errors gives an error answer."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project
    valid: bool  # true
    warnings: list[str]  # what may be a mistake


class _RepairAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project now
    changed: bool  # whether there is something to correct


class RepairAnswer(_RepairAnswer, total=False):
    """The problems that were corrected, or could be."""
    reason: str  # why nothing changed
    repairs: list[Repair]  # the corrections
    dry_run: bool  # true when nothing was saved


class Repair(TypedDict):
    """A correction."""
    code: str  # the name of the problem
    where: str  # where it is
    problem: str  # what is wrong
    fix: str  # what was done, or would be


class _UnfoldAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project now
    changed: bool  # whether there was something to write out


class UnfoldAnswer(_UnfoldAnswer, total=False):
    """The score with its repeats written out."""
    reason: str  # why nothing changed
    bar_count: int  # how many bars it has now
    preview: str  # with dry_run: the bars as they would be
    dry_run: bool  # true when nothing was saved


class _CompareAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    same: bool  # whether nothing that was asked for differs
    structure: list[str]  # differences of the whole score, such as another number of bars
    bars: list[ComparedBar]  # the bars whose notes differ
    signs: list[ComparedSigns]  # the bars whose signs differ
    matched: int  # how many notes are in both
    reference_notes: int  # how many notes the reference has
    score_notes: int  # how many notes the score has
    note_f1: float  # how well the notes agree, from 0 to 1
    not_compared: list[str]  # what may still differ
    bars_missing: list[BarsAlone]  # bars that only the reference has
    bars_extra: list[BarsAlone]  # bars that only the score has
    bars_unpaired: list[BarsUnpaired]  # places where it is not clear which bars go together
    score_name: str  # the file of the score
    reference_name: str  # the file of the reference
    not_read: list[str]  # what the files hold and Clefcore could not read


class CompareAnswer(_CompareAnswer, total=False):
    """What is missing or extra against a reference."""
    version: int  # the version that was compared; two files have none
    notes: list[str]  # what the program that read a file said


CompareFilesAnswer = CompareAnswer


class _ComparedBar(TypedDict):
    bar: int  # its number
    part: str  # the part


class ComparedBar(_ComparedBar, total=False):
    """A bar whose notes differ. A list that would be empty is not there."""
    reference_bar: int  # its number in the reference, where that is another one
    missing: list[str]  # the notes that only the reference has
    extra: list[str]  # the notes that only the score has
    lengths: list[str]  # the notes with another length
    spelling: list[str]  # the notes with another spelling


class _ComparedSigns(TypedDict):
    bar: int  # its number
    part: str  # the part


class ComparedSigns(_ComparedSigns, total=False):
    """A bar whose signs differ. A list that would be empty is not there."""
    reference_bar: int  # its number in the reference, where that is another one
    missing: list[str]  # the signs that only the reference has
    extra: list[str]  # the signs that only the score has


class BarsUnpaired(TypedDict):
    """Bars of the two scores that do not go together clearly."""
    bars: str  # the bars of the score
    reference_bars: str  # the bars of the reference


class _ReferenceAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project
    reference: StoredReference | None  # the reference, null when there is none


class ReferenceAnswer(_ReferenceAnswer, total=False):
    """The reference stored in a project."""
    notes: list[str]  # what the program that read the file said


class StoredReference(TypedDict):
    """A score kept in a project to compare it with."""
    name: str  # its file
    sha256: str  # the sum of the file, to know it again
    bar_count: int  # how many bars it has
    parts: list[str]  # the ids of its parts


class _ApplyStructureAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project now
    changed: bool  # whether something differed
    changes: list[str]  # what was copied, such as keys


class ApplyStructureAnswer(_ApplyStructureAnswer, total=False):
    """What was copied from the reference."""
    notes: list[str]  # what the program that read the file said
    dry_run: bool  # true when nothing was saved


class ExportAnswer(TypedDict):
    """The files that were written."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project
    files: list[str]  # the files
    format: str  # their format


class _RenderAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version that was drawn
    files: list[str]  # the files


class RenderAnswer(_RenderAnswer, total=False):
    """The images that were written."""
    warnings: list[str]  # what the drawing leaves out


ProofAnswer = RenderAnswer


class LogAnswer(TypedDict):
    """The versions of a project."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project now
    versions: list[VersionRow]  # the versions, the latest first


class VersionRow(TypedDict):
    """A version."""
    version: int  # its number
    time: str  # when it was made, in UTC
    author: str  # who made it
    message: str  # what was done
    bars: list[int]  # the bars it changed


class BlameAnswer(TypedDict):
    """The last version that changed each bar."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project
    bars: list[BlamedBar]  # the bars


class _BlamedBar(TypedDict):
    bar: int  # its number
    version: int  # the version, 0 for the first
    message: str  # what was done


class BlamedBar(_BlamedBar, total=False):
    """A bar and the version that changed it last."""
    time: str  # when, in UTC; a bar that never changed has none
    author: str  # who did it


class TagAnswer(TypedDict):
    """A name for a version."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project
    tag: str  # the name
    tagged: int  # the version it names
    tags: dict[str, int]  # all the names and their versions


class RestoreAnswer(TypedDict):
    """An earlier version, made the current one again."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the new version
    restored: int  # the version that it equals


class UndoAnswer(TypedDict):
    """A step back or forward, as a new version."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the new version
    state_of: int  # the version that it equals


RedoAnswer = UndoAnswer


class _RevertAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    state_of: int  # the version whose bars are back
    bars: list[int]  # the bars that changed


class RevertAnswer(_RevertAnswer, total=False):
    """The changes since a version, taken back."""
    file: str  # the new project, with output
    version: int  # the version now; not with dry_run
    preview: str  # with dry_run: the bars as they would be
    dry_run: bool  # true when nothing was saved


class _MergeAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    clean: bool  # whether there is no conflict
    conflicts: list[MergeConflict]  # the bars that both sides changed
    bars: list[int]  # the bars that changed
    dropped: list[str]  # what the merge took away without being asked
    left_out: list[str]  # signs that say what is in force already


class MergeAnswer(_MergeAnswer, total=False):
    """Two scores that come from one, merged."""
    file: str  # the new project; not with dry_run
    version: int  # its version, 0; not with dry_run
    preview: str  # with dry_run: the bars as they would be
    dry_run: bool  # true when nothing was saved


class MergeConflict(TypedDict):
    """A bar that both sides changed in different ways."""
    bar: int  # the bar
    parts: list[str]  # the parts
    detail: str  # what each side did


class _JoinAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    valid: bool  # whether they can be joined
    join_bar: int  # where the second score starts
    mapping: list[JoinedPart]  # which parts go on
    changes: list[SignChange]  # the changes of meter, key and tempo where the scores meet
    left_out: list[str]  # signs that say what is in force already


class JoinAnswer(_JoinAnswer, total=False):
    """Scores put one after the other."""
    file: str  # the new project; not with dry_run
    version: int  # its version, 0; not with dry_run
    more: list[JoinedScore]  # the third score and the later ones
    bar_count: int  # how many bars there are; not with dry_run
    conflicts: list[ScoreConflict]  # with dry_run: why they cannot be joined
    preview: str  # with dry_run: the bars from the second score on
    dry_run: bool  # true when nothing was saved


class JoinedPart(TypedDict):
    """A part of the later score."""
    part: str  # its id there
    joins: str  # the part of the earlier score that it goes on


class JoinedScore(TypedDict):
    """One of the later scores."""
    file: str  # its file
    join_bar: int  # where it starts
    mapping: list[JoinedPart]  # which parts go on


class _SignChange(TypedDict):
    kind: str  # meter, key or tempo
    bar: int  # the bar


_SignChangeMore = TypedDict("_SignChangeMore", {
    "from": "str",  # the meter or the key before
    "to": "str",  # the meter or the key after
    "bpm": "float",  # the new tempo
    "text": "str",  # the words of the new tempo
}, total=False)


class SignChange(_SignChange, _SignChangeMore):
    """A sign that changes where two scores meet."""


class ScoreConflict(TypedDict):
    """Why two scores do not go together."""
    kind: str  # the kind of the conflict
    parts: list[str]  # the parts
    detail: str  # what does not agree


class _OverlayAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    valid: bool  # whether they go together
    bar_count: int  # how many bars there are
    notes: list[str]  # how pickups and other lengths change the alignment
    instrumentation: list[OverlaidPart]  # the parts of the new score


class OverlayAnswer(_OverlayAnswer, total=False):
    """Two scores on one timeline."""
    file: str  # the new project; not with dry_run
    version: int  # its version, 0; not with dry_run
    align: str  # with dry_run: how they are lined up
    conflicts: list[ScoreConflict]  # with dry_run: why they do not go together
    preview: str  # with dry_run: the bars as they would be
    dry_run: bool  # true when nothing was saved


class OverlaidPart(TypedDict):
    """A part of the new score."""
    part: str  # its id
    instrument: str  # its instrument
    staves: int  # how many staves it has
    source: str  # first or second: the score it comes from


class PerformanceAnswer(TypedDict):
    """The performance stored in a project."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project
    performance: StoredPerformance | None  # the performance, null when there is none


class StoredPerformance(TypedDict):
    """A MIDI performance kept in a project."""
    name: str  # its file
    sha256: str  # the sum of the file, to know it again
    note_count: int  # how many notes it has
    seconds: float  # how long it lasts


class _AlignAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version that was used
    written_notes: int  # how many notes the score has
    played_notes: int  # how many notes were played
    paired: int  # how many go together
    recall: float  # the share of the written notes that were played
    precision: float  # the share of the played notes that are written
    missing_count: int  # how many written notes were not played
    extra_count: int  # how many played notes are not written
    bars: list[AlignedBar]  # the bars


class AlignAnswer(_AlignAnswer, total=False):
    """A performance compared with the score, note by note."""
    match: str  # the match file that was written
    agreement: MatchAgreement  # how well it agrees with a match file that was given


class _AlignedBar(TypedDict):
    bar: int  # its number
    written: int  # how many notes are written
    paired: int  # how many were played
    missing: list[MissingNote]  # the notes that were not played
    extra: list[ExtraNote]  # the notes that are not written


class AlignedBar(_AlignedBar, total=False):
    """A bar of the performance."""
    written_bar: int  # with unfold: the written bar that it plays
    start_s: float  # when it starts, in seconds
    tempo: float  # its tempo, in quarters a minute


class MissingNote(TypedDict):
    """A written note that was not played."""
    id: str  # its id
    part: str  # its part
    name: str  # its pitch


class ExtraNote(TypedDict):
    """A played note that is not written."""
    id: str  # its id in the performance
    name: str  # its pitch
    time: float  # when it was played, in seconds


class MatchAgreement(TypedDict):
    """How many pairs of a match file were found again."""
    pairs_in_file: int  # the pairs of the file
    found_again: int  # those that were found
    share: float  # the share, from 0 to 1


class FitAnswer(TypedDict):
    """How well the written rhythm explains a performance."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version that was used
    bars: list[FittedBar]  # the bars
    mean_fit: float | None  # the mean of all bars, null when none has a fit
    paired: int  # how many notes go together
    written_notes: int  # how many notes the score has
    played_notes: int  # how many notes were played


class _FittedBar(TypedDict):
    bar: int  # its number
    positions: int  # how many different times it has


class FittedBar(_FittedBar, total=False):
    """A bar. One with fewer than three notes at different times has no fit."""
    written_bar: int  # with unfold: the written bar that it plays
    fit: float  # how well it fits, 1 when it is played as written
    mean_dev: float  # the mean distance from a steady beat, in beats
    max_dev: float  # the largest distance, in beats
    tempo: float  # its tempo, in quarters a minute


class CompactAnswer(TypedDict):
    """A shorter history."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project
    merged: int  # how many versions were joined with others
    kept_versions: list[int]  # the versions that are left


class UpgradeAnswer(TypedDict):
    """A history written in the format of today."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    version: int  # the version of the project
    upgraded_chunks: int  # how many pieces were written again


class FlattenAnswer(TypedDict):
    """A new project without the history."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    file: str  # the new project
    version: int  # its version, 0
    from_version: int  # the version it was made from


class InstrumentsAnswer(TypedDict):
    """The instruments that a part can have."""
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    instruments: list[Instrument]  # the instruments


class Instrument(TypedDict):
    """An instrument."""
    key: str  # the name to use in commands
    name: str  # its printed name
    staves: int  # how many staves it has
    clefs: list[str]  # its clefs
    transposition_semitones: int  # how many semitones away from the written pitch it sounds


class _GuideAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[True]  # true, always
    clefcore: str  # the version of Clefcore
    text: str  # the text to read


class GuideAnswer(_GuideAnswer, total=False):
    """The guide, a list of what it explains, or some entries of it."""
    topic: str  # the topic that was asked for
    entries: list[GuideEntry]  # the entries with that name
    matches: list[GuideMatch]  # the entries that speak of it, when none has that name
    topics: list[GuideTopic]  # with list: everything that it explains


class _GuideEntry(TypedDict):
    kind: str  # which of the three it is
    name: str  # its name
    summary: str  # what it does


class GuideEntry(_GuideEntry, total=False):
    """An entry: a chapter, an operation or an edit command."""
    text: str  # the text of a chapter
    usage: str | None  # an operation on the command line, null when it is not there
    tool: str | None  # the MCP tool, null when there is none
    arguments: list[GuideArgument]  # the arguments of an operation
    answer: list[GuideField]  # the fields of the answer of an operation
    examples: list[str]  # examples
    syntax: list[GuideForm]  # the forms of an edit command
    options: list[GuideOption]  # its options
    values: list[GuideValue]  # what its words stand for
    notes: str  # what else to know about it


class _GuideArgument(TypedDict):
    cli: str | None  # its name on the command line, null when it is not there
    mcp: str | None  # its name in Python and over MCP, null when it is not there
    type: str  # what it takes
    help: str  # what it does
    required: bool  # whether it must be given


class GuideArgument(_GuideArgument, total=False):
    """An argument of an operation."""
    values: list[str]  # the values it accepts
    default: Any  # what it is when it is not given


class GuideField(TypedDict):
    """A field of an answer."""
    name: str  # its name
    type: str  # what it holds
    help: str  # what it says
    required: bool  # whether it is always there


class GuideForm(TypedDict):
    """A form of a command."""
    form: str  # the form
    help: str  # what it does


class GuideOption(TypedDict):
    """An option of a command."""
    option: str  # the option
    help: str  # what it does


class GuideValue(TypedDict):
    """What a word of the syntax stands for."""
    name: str  # the word
    help: str  # what it can be


class _GuideMatch(TypedDict):
    kind: str  # its kind
    name: str  # its name
    summary: str  # what it does


class GuideMatch(_GuideMatch, total=False):
    """An entry that speaks of the words that were asked for."""
    line: str  # the line that speaks of them


class GuideTopic(TypedDict):
    """Something that the guide explains."""
    kind: str  # its kind
    name: str  # its name
    summary: str  # what it does


class _FailedCommand(TypedDict):
    command_index: int  # which command it was, from 1
    command: str  # the command
    error: str  # what went wrong


class FailedCommand(_FailedCommand, total=False):
    """A command of a batch that failed."""
    suggestion: str  # what to do
    may_follow: Literal[True]  # true when the error may be there only because an earlier command failed


class _ErrorAnswer(TypedDict):
    schema: Literal['clefcore-answer/1']  # the name of this format
    ok: Literal[False]  # false, always
    error: str  # what went wrong
    exit_code: int  # the kind of error, as the command line ends with it


class ErrorAnswer(_ErrorAnswer, total=False):
    """An operation that failed. Nothing was changed."""
    suggestion: str  # what to do
    command: str  # the command that failed
    command_index: int | None  # which command it was, from 1; null when it was none of them alone
    failed: list[FailedCommand]  # when more than one command failed: each of them, in order and with the first one, at most 20
    failed_left_out: int  # how many more commands failed
    errors: list[str]  # the errors of the score
    warnings: list[str]  # what may be a mistake as well
    conflicts: list[ScoreConflict | MergeConflict]  # what does not agree
    report: ImportReport  # what import could not read
    closest: list[str]  # the names that are close to the one given
    query: str  # the command that explains them
