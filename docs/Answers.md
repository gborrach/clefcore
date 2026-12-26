# Answers

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Every operation answers with an object of the format `clefcore-answer/1`: a dictionary in Python, and one line of JSON with `--json`. This page lists
its fields. Two of them are in every answer: `schema`, the name of the format, and `ok`, true when the operation did what was asked.

A later version may add a field, so a program goes on when it meets one that it does not know. *Not always* marks a field that can be missing.

## In a program

In Python, each answer has a type in `clefcore.answers`, named after its operation. An editor then offers the fields, and a type checker finds a misspelt one
before the program runs.

```python
from clefcore import Project
from clefcore.answers import CompareAnswer

song = Project.new("song.clef", bars=1, parts="violin")
song.write("11 b1: C5/4 D5 E5 F5")
song.export("original.musicxml")
song.edit(["dyn b1.1 p"])
answer: CompareAnswer = song.compare("original.musicxml")
print(answer["same"], answer["signs"][0]["extra"])
```

For other languages, the package holds the same description as a JSON Schema, `clefcore/answers.schema.json`. This command prints where it is:

```sh
python -c "from importlib.resources import files; print(files('clefcore') / 'answers.schema.json')"
```

`clefcore guide edit` names the fields of the answer of `edit`, and so for every operation.

Over [MCP](MCP.md#results-and-errors) the answer has the same fields in a shorter form, for a model to read: `schema` and empty fields are left out, and long lists in
`view` and `find` are written as tables.

## Fields

<!-- reference:start -->

### EditAnswer

What an edit did. `write` and `append` answer in the same way.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project now |
| `changed` | true or false | whether the score is another one than before |
| `bars` | list of whole number | the bars that changed |
| `warnings` | list of text | what `check` would warn of |
| `dropped` | list of text | what the edit took away without being asked, such as a slur whose note is gone |
| `left_out` | list of text | signs that say what is in force already, and so were not written |
| `notes` | list of text | what else is good to know, such as where the next note goes |
| `reason` (not always) | text | why nothing changed |
| `preview` (not always) | text | with dry_run: the bars as they would be, as bar text |
| `diff` (not always) | [Changes](#changes) | with diff: what changed |
| `dry_run` (not always) | true or false | true when nothing was saved |

</div>

### WriteAnswer

The same as [EditAnswer](#editanswer).

### AppendAnswer

The same as [EditAnswer](#editanswer).

### Changes

What changed, before and after.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bars` | list of [ChangedBar](#changedbar) | the bars whose notes differ |
| `marks_added` | list of text | the signs that are new, as edit commands |
| `marks_removed` | list of text | the signs that are gone, as edit commands |
| `bars_added` | list of text | bars that only the later version has, such as 5 or 5-8 |
| `bars_removed` | list of text | bars that only the earlier version has, with their numbers there |

</div>

### ChangedBar

A bar before and after.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | its number |
| `old_bar` (not always) | whole number | its number before, where that was another one |
| `before` | text | its voices before, as bar text |
| `after` | text | its voices after, as bar text |

</div>

### BarsAlone

Bars that only one of two scores has.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bars` | text | their numbers, such as 5 or 5-8 |
| `after` (not always) | whole number | the bar of the other score that they follow |
| `among` (not always) | text | the equal bars around them, any of which can be the one meant |

</div>

### DiffAnswer

What changed between two versions.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `a` | whole number | the earlier version |
| `b` | whole number | the later version |
| `bars` | list of [ChangedBar](#changedbar) | the bars whose notes differ |
| `marks_added` | list of text | the signs that are new, as edit commands |
| `marks_removed` | list of text | the signs that are gone, as edit commands |
| `bars_added` | list of text | bars that only the later version has, such as 5 or 5-8 |
| `bars_removed` | list of text | bars that only the earlier version has, with their numbers there |
| `same` | true or false | whether nothing that was asked for differs |
| `not_compared` | list of text | what differs, or may differ, and was not asked for |

</div>

### NewAnswer

A project that was created.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `file` | text | the project |
| `version` | whole number | its version, 0 |
| `parts` | list of text | the ids of its parts |
| `bar_count` | whole number | how many bars it has |
| `show` | text | the bars, as bar text |

</div>

### ImportAnswer

A project made from a file.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `file` | text | the project |
| `version` | whole number | its version, 0 |
| `parts` | list of text | the ids of its parts |
| `bar_count` | whole number | how many bars it has |
| `lossless` | true or false | whether everything in the file was read |
| `report` | [ImportReport](#importreport) | what was not read, or not as it was |
| `warnings` | list of text | what `check` warns of |

</div>

### ImportReport

What import did with the file.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `not_represented` | object of list of whole number | what is lost: its name, and the numbers of the bars that had it |
| `altered` | list of text | what was changed or left out, in words |
| `kept` | object of list of whole number | what is not understood, and is written back on export: its name, and the bars |
| `notes` | list of text | everything said in words, `altered` too |

</div>

### InfoAnswer

The parts, bars, meters, keys and tempos of a score.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project |
| `meta` | object of text | the texts of the score: title, composer and so on |
| `concert_pitch` (not always) | true or false | true for a score drawn at concert pitch |
| `parts` | list of [PartInfo](#partinfo) | its parts, from the top |
| `bar_count` | whole number | how many bars it has |
| `first_bar` | whole number | the number of the first bar, 0 for a pickup |
| `last_bar` | whole number | the number of the last bar |
| `pickup` | true or false | whether it starts with a pickup |
| `not_counted` | list of whole number | the bars that are left out of the printed numbers |
| `meters` | list of text | the meters and where they start, such as b1 4/4 |
| `keys` | list of text | the keys and where they start, such as b1 D |
| `tempos` | list of text | the tempo marks and where they stand |

</div>

### OpenAnswer

The same as [InfoAnswer](#infoanswer).

### PartInfo

A part.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id, used in addresses |
| `name` | text | its printed name |
| `instrument` | text | its instrument, as `instruments` names it |
| `staves` | whole number | how many staves it has |
| `clefs` | list of text | its clefs, such as staff 1 treble |
| `keys` (not always) | list of text | the keys of its own, and where they start |
| `written_keys` (not always) | list of text | which of two keys that sound alike it is written in |
| `transposition` (not always) | list of text | how it sounds, and from where |
| `sound` (not always) | list of [SoundAt](#soundat) | how it is played, where that is not the usual way of its instrument |

</div>

### SoundAt

How a part is played from a bar on.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | the bar |
| `program` (not always) | whole number | the General MIDI program, from 1 |
| `volume` (not always) | number | the volume, 0 to 100 |
| `pan` (not always) | number | the place from left to right, -90 to 90 |

</div>

### ShowAnswer

Bars as text.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version shown |
| `text` | text | the bars, a line for each voice |
| `marks` (not always) | text | with marks: the signs, as edit commands |

</div>

### DescribeAnswer

The score in full sentences.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version described |
| `text` | text | a paragraph for each bar |

</div>

### ViewAnswer

The information of a score by kind. Each kind that was asked for has a field.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version looked at |
| `notation` (not always) | [NotationView](#notationview) | what is written |
| `graphics` (not always) | [GraphicsView](#graphicsview) | what is seen |
| `playback` (not always) | [PlaybackView](#playbackview) | what is heard |

</div>

### NotationView

What is written, also where it is not printed. Times are in quarters from the start, as exact text such as 1/3.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `meta` | object of text | the texts of the score |
| `pitch` | text | sounding or written: how the pitches are given |
| `bars` | list of [NotationBar](#notationbar) | the bars |
| `meters` | list of [MeterAt](#meterat) | the meter in force, then its changes |
| `keys` (not always) | list of [KeyAt](#keyat) | the key in force, then its changes; not with written_pitch |
| `tempos` | list of [TempoAt](#tempoat) | the tempo in force, then its changes |
| `rehearsal` | list of [RehearsalAt](#rehearsalat) | the rehearsal marks |
| `voltas` | list of [NotationVolta](#notationvolta) | the first and second endings |
| `jumps` | list of [JumpAt](#jumpat) | the signs such as D.C. and the segno |
| `movements` | list of [MovementAt](#movementat) | the movements that start here |
| `parts` | list of [NotationPart](#notationpart) | the parts |

</div>

### NotationBar

A bar.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | its number |
| `start` | text | where it starts, in quarters |
| `length` | text | how long it lasts, in quarters |
| `repeat_start` (not always) | true or false | true where a repeat starts |
| `repeat_end` (not always) | whole number | how many times the repeat that ends here is played |

</div>

### MeterAt

A meter from a bar on.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | the bar |
| `meter` | text | the meter, such as 6/8 |
| `hidden` (not always) | true or false | true when it is not printed |

</div>

### KeyAt

A key from a bar on.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | the bar |
| `key` | text | the key, such as F#m |
| `hidden` (not always) | true or false | true when it is not printed |

</div>

### TempoAt

A tempo mark.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `at` | text | where it stands, such as b1.1 |
| `bpm` | number | beats a minute |
| `unit` | text | the note value of the beat, such as 1/4. |
| `old_unit` (not always) | text | the old note value of a metric modulation |
| `own` (not always) | true or false | true for a metric modulation with a tempo of its own |
| `text` (not always) | text | its words |
| `shown` (not always) | text | what is printed, where that is something else |
| `not_printed` (not always) | true or false | true when it is only played |

</div>

### RehearsalAt

A rehearsal mark.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | the bar |
| `text` | text | the mark |

</div>

### NotationVolta

An ending that is played some times only.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `first` | whole number | its first bar |
| `last` | whole number | its last bar |
| `numbers` | list of whole number | the times it is played |
| `open` (not always) | true or false | true when its bracket has no end |
| `text` (not always) | text | what is printed, where that is not the numbers |

</div>

### JumpAt

A jump, or the sign it goes to.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | the bar |
| `kind` | text | the sign, such as segno, coda or ds-al-coda |
| `name` (not always) | text | which segno or coda it is, or goes to |

</div>

### MovementAt

The start of a movement.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | the bar |
| `title` | text | its title |

</div>

### NotationPart

A part as it is written.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `name` | text | its name |
| `instrument` | text | its instrument |
| `instrument_changes` (not always) | list of [InstrumentAt](#instrumentat) | where the instrument changes |
| `transposition` (not always) | list of [TranspositionAt](#transpositionat) | how it sounds, and from where |
| `keys` (not always) | list of [KeyAt](#keyat) | the keys of its own |
| `notes` | list of [NotationNote](#notationnote) | its notes, one for each head |
| `rests` | list of [NotationRest](#notationrest) | its rests |
| `directions` | list of [NotationDirection](#notationdirection) | dynamics, words, chord symbols and other signs at a place |
| `spans` | list of [LineFromTo](#linefromto) | slurs, hairpins and other lines |
| `tuplets` | list of [TupletFromTo](#tupletfromto) | its tuplets |
| `kept` (not always) | list of [KeptElement](#keptelement) | what import did not understand and export writes back |

</div>

### InstrumentAt

A change of instrument.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `address` | text | where it is |
| `instrument` | text | the new instrument |

</div>

### TranspositionAt

How a part sounds from a place on.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `address` | text | where it starts |
| `written` | text | a written pitch, C4 |
| `sounding` | text | the pitch that sounds |

</div>

### NotationNote

A note head.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id, the same in every view and in the exported files |
| `event` | text | the id of the chord it is in |
| `bar` | whole number | its bar |
| `beat` | text | its beat, such as 2+1/8 |
| `staff` | whole number | its staff, from 1 |
| `voice` | whole number | its voice, from 1 |
| `start` | text | where it starts, in quarters |
| `value` | text | its written length, such as 1/8. |
| `pitch` | text | its pitch, or its sound for percussion |
| `tie` (not always) | true or false | true when a tie starts here |
| `tie_to` (not always) | text | where the tie goes, if to another voice or staff |
| `tie_from_before` (not always) | true or false | true when a tie comes from before the excerpt |
| `tie_past_end` (not always) | true or false | true when the tie goes on after the excerpt |
| `hidden` (not always) | true or false | true when it is played and not printed |
| `grace` (not always) | text | the kind of grace note |
| `marks` (not always) | list of text | articulations, ornaments and other marks |
| `lyrics` (not always) | list of [Lyric](#lyric) | its syllables |
| `ornament_accidentals` (not always) | object of text | the accidentals above and below its ornament |

</div>

### Lyric

A syllable.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `verse` | whole number | its verse |
| `text` | text | the syllable |
| `syllabic` (not always) | text | its place in the word: single, begin, middle or end |
| `extend` (not always) | true or false | true when a line follows it |
| `line` (not always) | true or false | true when a line is drawn after it, in graphics |

</div>

### NotationRest

A rest.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `bar` | whole number | its bar |
| `beat` | text | its beat |
| `staff` | whole number | its staff |
| `voice` | whole number | its voice |
| `start` | text | where it starts, in quarters |
| `value` | text | its written length |
| `whole_bar` (not always) | true or false | true for the rest of a whole bar |
| `hidden` (not always) | true or false | true when it is not printed |
| `marks` (not always) | list of text | its marks, such as a fermata |

</div>

### NotationDirection

A sign at a place.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `kind` | text | its kind, such as dynamic or text |
| `address` | text | where it stands |
| `value` | text | what it says |
| `velocity` (not always) | whole number | the velocity it is given |
| `spelling` (not always) | text | how a chord symbol is spelled |
| `inversion` (not always) | whole number | the inversion of a chord symbol |

</div>

### LineFromTo

A line from one place to another. In graphics it can have other fields, for how it is drawn.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `kind` | text | its kind, such as slur or cresc |
| `from` | text | where it starts |
| `to` | text | where it ends |
| `text` (not always) | text | its words |
| `from_grace` (not always) | true or false | true when it starts on a grace note |
| `to_grace` (not always) | true or false | true when it ends on a grace note |

</div>

### TupletFromTo

A tuplet.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `from` | text | its first note |
| `to` | text | its last note |
| `ratio` | text | how many notes in the time of how many, such as 3:2 |

</div>

### KeptElement

An element of a file that is only kept.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | the id of what it belongs to |
| `element` | text | its name in the file |
| `address` | text | where it stands |

</div>

### GraphicsView

What is seen, at the pitch that each player reads.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `heading` | object of text | the texts printed at the top |
| `concert_pitch` (not always) | true or false | true for a score drawn at concert pitch |
| `bars` | list of [GraphicsBar](#graphicsbar) | the bars |
| `meters` | list of [MeterAt](#meterat) | the meter in force, then its changes |
| `tempos` | list of [TempoAt](#tempoat) | the tempo marks that are printed |
| `above` | list of [SignAbove](#signabove) | rehearsal marks, jumps and titles of movements |
| `voltas` | list of [GraphicsVolta](#graphicsvolta) | the brackets of the endings |
| `groups` | list of [PartGroup](#partgroup) | the brackets and braces that join parts |
| `parts` | list of [GraphicsPart](#graphicspart) | the parts |

</div>

### GraphicsBar

A bar as it is drawn.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | its number |
| `printed_number` | whole number or null | the number printed, null when it has none |
| `barline` | text | the bar line at its end |
| `repeat_start` (not always) | true or false | true where a repeat starts |
| `repeat_end` (not always) | whole number | how many times the repeat that ends here is played |
| `system_break` (not always) | true or false | true when a new line starts after it |
| `page_break` (not always) | true or false | true when a new page starts after it |

</div>

### SignAbove

A sign above the score: one of the last three fields.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | the bar |
| `rehearsal` (not always) | text | a rehearsal mark |
| `sign` (not always) | text | a jump, or the sign it goes to |
| `movement` (not always) | text | the title of a movement |

</div>

### GraphicsVolta

The bracket of an ending.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `first` | whole number | its first bar |
| `last` | whole number | its last bar |
| `text` | text | what is printed |
| `open` (not always) | true or false | true when it has no end |

</div>

### PartGroup

Parts that are joined.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `first` | text | the first part |
| `last` | text | the last part |
| `symbol` | text | the bracket or brace |
| `barline` | true or false | whether the bar lines go through |
| `name` (not always) | text | the name of the group |
| `short` (not always) | text | its short name |

</div>

### GraphicsPart

A part as it is drawn. Some of its signs have other fields, for how they are drawn.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `label` | text | the printed name |
| `abbreviation` | text | the short name of the later lines |
| `staves` | whole number | how many staves it has |
| `staff_lines` (not always) | whole number | how many lines a staff has, if not five |
| `clefs` | list of [ClefAt](#clefat) | the clefs in force, then their changes |
| `keys` | list of [SignatureAt](#signatureat) | the key signatures |
| `notes` | list of [GraphicsNote](#graphicsnote) | the note heads |
| `rests` | list of [GraphicsRest](#graphicsrest) | the rests that are printed |
| `words_and_signs` | list of [SignAt](#signat) | dynamics, words, chord symbols and other signs |
| `lines` | list of [LineFromTo](#linefromto) | slurs, hairpins and other lines |
| `set_beams` | list of [BeamFromTo](#beamfromto) | the beams that were set by hand |
| `octave_lines` | list of [LineFromTo](#linefromto) | the lines such as 8va |
| `measure_repeats` | list of [MeasureRepeat](#measurerepeat) | the signs that repeat the bars before |

</div>

### ClefAt

A clef.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `address` | text | where it stands |
| `staff` | whole number | the staff |
| `clef` | text | the clef, such as treble |

</div>

### SignatureAt

A key signature: sharps or flats.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | the bar |
| `sharps` (not always) | whole number | how many sharps |
| `flats` (not always) | whole number | how many flats |
| `hidden` (not always) | true or false | true when it is not printed |

</div>

### GraphicsNote

A note head as it is drawn.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id, the same in every view |
| `bar` | whole number | its bar |
| `beat` | text | its beat |
| `staff` | whole number | its staff |
| `voice` | whole number | its voice |
| `drawn_on_staff` (not always) | whole number | the staff it is drawn on, if another |
| `type` (not always) | text | the note value, such as quarter |
| `dots` (not always) | whole number | how many dots |
| `tuplet` (not always) | text | the ratio of its tuplet |
| `pitch` | text | the pitch that is read |
| `staff_position` | whole number | its place: 0 on the bottom line, 1 in the space above |
| `beam` (not always) | text | whether a beam starts, goes on or ends here |
| `small` (not always) | true or false | true for a small head |
| `slash` (not always) | true or false | true for a grace note with a slash |
| `tie` (not always) | true or false | true when a tie starts here |
| `signs` (not always) | list of text | the marks drawn with it |
| `lyrics` (not always) | list of [Lyric](#lyric) | its syllables |
| `accidental` (not always) | text | the accidental that is drawn |
| `courtesy` (not always) | text | how a reminding accidental is drawn |
| `notehead` (not always) | text | the shape of the head |
| `fingering` (not always) | text | its fingering |
| `stem` (not always) | text | the side of the stem, where it was set |
| `color` (not always) | text | its colour |
| `bracket` (not always) | text | whether the bracket of its tuplet is drawn |
| `tuplet_number` (not always) | text | how the number of its tuplet is drawn |
| `tuplet_note` (not always) | text | which note value the number of its tuplet shows |
| `point` (not always) | text | which way its marcato points |
| `ornament_accidentals` (not always) | object of text | the accidentals above and below its ornament |
| `sides` (not always) | object of text | the side of each mark that was set |

</div>

### GraphicsRest

A rest as it is drawn.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `bar` | whole number | its bar |
| `beat` | text | its beat |
| `staff` | whole number | its staff |
| `voice` | whole number | its voice |
| `drawn_on_staff` (not always) | whole number | the staff it is drawn on, if another |
| `type` (not always) | text | the note value |
| `dots` (not always) | whole number | how many dots |
| `tuplet` (not always) | text | the ratio of its tuplet |
| `whole_bar` (not always) | true or false | true for the rest of a whole bar |
| `signs` (not always) | list of text | the marks drawn with it |
| `position` (not always) | text | its place, where it was set |
| `small` (not always) | true or false | true for a small rest |

</div>

### SignAt

A sign at a place, with other fields for how it is drawn.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `kind` | text | its kind |
| `address` | text | where it stands |
| `value` | text | what is printed |

</div>

### BeamFromTo

A beam.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `from` | text | its first note |
| `to` | text | its last note |

</div>

### MeasureRepeat

A sign that repeats the bars before it.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | the bar |
| `bars` | whole number | how many bars it repeats |

</div>

### PlaybackView

What is heard, with the repeats played unless as_written.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `played` | true or false | whether repeats and jumps are played |
| `tempos` | list of [TempoPoint](#tempopoint) | the tempo as played |
| `parts` | list of [PlaybackPart](#playbackpart) | the parts |

</div>

### TempoPoint

A tempo as it is played.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `start` | text | where it starts, in quarters |
| `seconds` | number | when it starts |
| `quarters_per_minute` | number | the tempo |

</div>

### PlaybackPart

A part as it is heard.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `program` | whole number | the General MIDI program, from 1 |
| `volume` (not always) | number | the volume, 0 to 100 |
| `pan` (not always) | number | the place from left to right, -90 to 90 |
| `notes` | list of [PlaybackNote](#playbacknote) | the notes that sound |
| `programs` (not always) | list of [SoundFrom](#soundfrom) | the later changes of sound |
| `pedal` | list of [PedalDown](#pedaldown) | when the pedal is down |

</div>

### PlaybackNote

A note that sounds. One that is played twice is there twice.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `tied` (not always) | list of text | the ids of the notes tied to it |
| `bar` | whole number | its written bar |
| `start` | text | where it starts, in quarters |
| `length` | text | how long it lasts, in quarters |
| `seconds` | number | when it starts |
| `duration` | number | how many seconds it lasts |
| `pitch` | number | the MIDI pitch, with a half for a quarter tone |
| `velocity` | whole number | the MIDI velocity |
| `sound` (not always) | text | the percussion sound |
| `ornament` (not always) | text | the sign it is a note of |
| `own_velocity` (not always) | true or false | true when the note was given a velocity |

</div>

### SoundFrom

How a part is played from a place on.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `start` | text | where it starts, in quarters |
| `program` | whole number | the General MIDI program, from 1 |
| `volume` (not always) | number | the volume, 0 to 100 |
| `pan` (not always) | number | the place from left to right, -90 to 90 |

</div>

### PedalDown

A time with the pedal down.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `start` | text | where it starts, in quarters |
| `end` | text | where it ends, in quarters |
| `seconds` | number | when it starts |
| `duration` | number | how many seconds it lasts |

</div>

### FindAnswer

The elements that were found.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project |
| `found` | list of [Found](#found) | the elements, in order |
| `count` | whole number | how many there are |

</div>

### Found

An element of the score.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `address` | text | where it is |
| `bar` (not always) | whole number | its bar; what belongs to the whole score has none |
| `part` | text | its part, empty for the whole score |
| `event` | text | what it is, as text |
| `kind` | text | its kind, as `find` names it |
| `matched_by` | list of text | which arguments it answers to |
| `id` (not always) | text | its id |
| `notes` (not always) | list of text | the ids of its note heads |
| `verse` (not always) | whole number | its verse |

</div>

### SummaryAnswer

Figures about each part.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project |
| `parts` | list of [PartSummary](#partsummary) | the parts |

</div>

### PartSummary

Figures about a part.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `instrument` | text | its instrument |
| `note_count` | whole number | how many notes and chords it has |
| `grace_note_count` | whole number | how many grace notes |
| `rest_count` | whole number | how many rests |
| `lowest` | text or null | its lowest pitch, null without notes |
| `highest` | text or null | its highest pitch |
| `lowest_sounding` | text or null | the lowest pitch that sounds |
| `highest_sounding` | text or null | the highest pitch that sounds |
| `sounds` (not always) | object of whole number | how many times each percussion sound is played |
| `out_of_range` | whole number | how many notes its instrument cannot play |
| `empty_bars` | list of whole number | the bars without a note |
| `notes_per_bar` | object of whole number | how many notes each bar has, by its number |
| `dynamics` | list of text | the dynamics it uses |

</div>

### CheckAnswer

A score without errors. One with errors gives an error answer.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project |
| `valid` | true or false | true |
| `warnings` | list of text | what may be a mistake |

</div>

### RepairAnswer

The problems that were corrected, or could be.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project now |
| `changed` | true or false | whether there is something to correct |
| `reason` (not always) | text | why nothing changed |
| `repairs` (not always) | list of [Repair](#repair) | the corrections |
| `dry_run` (not always) | true or false | true when nothing was saved |

</div>

### Repair

A correction.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `code` | text | the name of the problem |
| `where` | text | where it is |
| `problem` | text | what is wrong |
| `fix` | text | what was done, or would be |

</div>

### UnfoldAnswer

The score with its repeats written out.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project now |
| `changed` | true or false | whether there was something to write out |
| `reason` (not always) | text | why nothing changed |
| `bar_count` (not always) | whole number | how many bars it has now |
| `preview` (not always) | text | with dry_run: the bars as they would be |
| `dry_run` (not always) | true or false | true when nothing was saved |

</div>

### CompareAnswer

What is missing or extra against a reference.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` (not always) | whole number | the version that was compared; two files have none |
| `same` | true or false | whether nothing that was asked for differs |
| `structure` | list of text | differences of the whole score, such as another number of bars |
| `bars` | list of [ComparedBar](#comparedbar) | the bars whose notes differ |
| `signs` | list of [ComparedSigns](#comparedsigns) | the bars whose signs differ |
| `matched` | whole number | how many notes are in both |
| `reference_notes` | whole number | how many notes the reference has |
| `score_notes` | whole number | how many notes the score has |
| `note_f1` | number | how well the notes agree, from 0 to 1 |
| `not_compared` | list of text | what may still differ |
| `bars_missing` | list of [BarsAlone](#barsalone) | bars that only the reference has |
| `bars_extra` | list of [BarsAlone](#barsalone) | bars that only the score has |
| `bars_unpaired` | list of [BarsUnpaired](#barsunpaired) | places where it is not clear which bars go together |
| `score_name` | text | the file of the score |
| `reference_name` | text | the file of the reference |
| `not_read` | list of text | what the files hold and Clefcore could not read |
| `notes` (not always) | list of text | what the program that read a file said |

</div>

### CompareFilesAnswer

The same as [CompareAnswer](#compareanswer).

### ComparedBar

A bar whose notes differ. A list that would be empty is not there.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | its number |
| `reference_bar` (not always) | whole number | its number in the reference, where that is another one |
| `part` | text | the part |
| `missing` (not always) | list of text | the notes that only the reference has |
| `extra` (not always) | list of text | the notes that only the score has |
| `lengths` (not always) | list of text | the notes with another length |
| `spelling` (not always) | list of text | the notes with another spelling |

</div>

### ComparedSigns

A bar whose signs differ. A list that would be empty is not there.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | its number |
| `reference_bar` (not always) | whole number | its number in the reference, where that is another one |
| `part` | text | the part |
| `missing` (not always) | list of text | the signs that only the reference has |
| `extra` (not always) | list of text | the signs that only the score has |

</div>

### BarsUnpaired

Bars of the two scores that do not go together clearly.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bars` | text | the bars of the score |
| `reference_bars` | text | the bars of the reference |

</div>

### ReferenceAnswer

The reference stored in a project.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project |
| `reference` | [StoredReference](#storedreference) or null | the reference, null when there is none |
| `notes` (not always) | list of text | what the program that read the file said |

</div>

### StoredReference

A score kept in a project to compare it with.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `name` | text | its file |
| `sha256` | text | the sum of the file, to know it again |
| `bar_count` | whole number | how many bars it has |
| `parts` | list of text | the ids of its parts |

</div>

### ApplyStructureAnswer

What was copied from the reference.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project now |
| `changed` | true or false | whether something differed |
| `changes` | list of text | what was copied, such as keys |
| `notes` (not always) | list of text | what the program that read the file said |
| `dry_run` (not always) | true or false | true when nothing was saved |

</div>

### ExportAnswer

The files that were written.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project |
| `files` | list of text | the files |
| `format` | text | their format |

</div>

### RenderAnswer

The images that were written.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version that was drawn |
| `files` | list of text | the files |
| `warnings` (not always) | list of text | what the drawing leaves out |

</div>

### ProofAnswer

The same as [RenderAnswer](#renderanswer).

### LogAnswer

The versions of a project.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project now |
| `versions` | list of [VersionRow](#versionrow) | the versions, the latest first |

</div>

### VersionRow

A version.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | its number |
| `time` | text | when it was made, in UTC |
| `author` | text | who made it |
| `message` | text | what was done |
| `bars` | list of whole number | the bars it changed |

</div>

### BlameAnswer

The last version that changed each bar.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project |
| `bars` | list of [BlamedBar](#blamedbar) | the bars |

</div>

### BlamedBar

A bar and the version that changed it last.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | its number |
| `version` | whole number | the version, 0 for the first |
| `message` | text | what was done |
| `time` (not always) | text | when, in UTC; a bar that never changed has none |
| `author` (not always) | text | who did it |

</div>

### TagAnswer

A name for a version.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project |
| `tag` | text | the name |
| `tagged` | whole number | the version it names |
| `tags` | object of whole number | all the names and their versions |

</div>

### RestoreAnswer

An earlier version, made the current one again.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the new version |
| `restored` | whole number | the version that it equals |

</div>

### UndoAnswer

A step back or forward, as a new version.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the new version |
| `state_of` | whole number | the version that it equals |

</div>

### RedoAnswer

The same as [UndoAnswer](#undoanswer).

### RevertAnswer

The changes since a version, taken back.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `file` (not always) | text | the new project, with output |
| `version` (not always) | whole number | the version now; not with dry_run |
| `state_of` | whole number | the version whose bars are back |
| `bars` | list of whole number | the bars that changed |
| `preview` (not always) | text | with dry_run: the bars as they would be |
| `dry_run` (not always) | true or false | true when nothing was saved |

</div>

### MergeAnswer

Two scores that come from one, merged.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `file` (not always) | text | the new project; not with dry_run |
| `version` (not always) | whole number | its version, 0; not with dry_run |
| `clean` | true or false | whether there is no conflict |
| `conflicts` | list of [MergeConflict](#mergeconflict) | the bars that both sides changed |
| `bars` | list of whole number | the bars that changed |
| `dropped` | list of text | what the merge took away without being asked |
| `left_out` | list of text | signs that say what is in force already |
| `preview` (not always) | text | with dry_run: the bars as they would be |
| `dry_run` (not always) | true or false | true when nothing was saved |

</div>

### MergeConflict

A bar that both sides changed in different ways.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | the bar |
| `parts` | list of text | the parts |
| `detail` | text | what each side did |

</div>

### JoinAnswer

Scores put one after the other.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `file` (not always) | text | the new project; not with dry_run |
| `version` (not always) | whole number | its version, 0; not with dry_run |
| `valid` | true or false | whether they can be joined |
| `join_bar` | whole number | where the second score starts |
| `mapping` | list of [JoinedPart](#joinedpart) | which parts go on |
| `more` (not always) | list of [JoinedScore](#joinedscore) | the third score and the later ones |
| `changes` | list of [SignChange](#signchange) | the changes of meter, key and tempo where the scores meet |
| `left_out` | list of text | signs that say what is in force already |
| `bar_count` (not always) | whole number | how many bars there are; not with dry_run |
| `conflicts` (not always) | list of [ScoreConflict](#scoreconflict) | with dry_run: why they cannot be joined |
| `preview` (not always) | text | with dry_run: the bars from the second score on |
| `dry_run` (not always) | true or false | true when nothing was saved |

</div>

### JoinedPart

A part of the later score.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `part` | text | its id there |
| `joins` | text | the part of the earlier score that it goes on |

</div>

### JoinedScore

One of the later scores.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `file` | text | its file |
| `join_bar` | whole number | where it starts |
| `mapping` | list of [JoinedPart](#joinedpart) | which parts go on |

</div>

### SignChange

A sign that changes where two scores meet.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `kind` | text | meter, key or tempo |
| `bar` | whole number | the bar |
| `from` (not always) | text | the meter or the key before |
| `to` (not always) | text | the meter or the key after |
| `bpm` (not always) | number | the new tempo |
| `text` (not always) | text | the words of the new tempo |

</div>

### ScoreConflict

Why two scores do not go together.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `kind` | text | the kind of the conflict |
| `parts` | list of text | the parts |
| `detail` | text | what does not agree |

</div>

### OverlayAnswer

Two scores on one timeline.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `file` (not always) | text | the new project; not with dry_run |
| `version` (not always) | whole number | its version, 0; not with dry_run |
| `valid` | true or false | whether they go together |
| `align` (not always) | text | with dry_run: how they are lined up |
| `bar_count` | whole number | how many bars there are |
| `notes` | list of text | how pickups and other lengths change the alignment |
| `instrumentation` | list of [OverlaidPart](#overlaidpart) | the parts of the new score |
| `conflicts` (not always) | list of [ScoreConflict](#scoreconflict) | with dry_run: why they do not go together |
| `preview` (not always) | text | with dry_run: the bars as they would be |
| `dry_run` (not always) | true or false | true when nothing was saved |

</div>

### OverlaidPart

A part of the new score.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `part` | text | its id |
| `instrument` | text | its instrument |
| `staves` | whole number | how many staves it has |
| `source` | text | first or second: the score it comes from |

</div>

### PerformanceAnswer

The performance stored in a project.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project |
| `performance` | [StoredPerformance](#storedperformance) or null | the performance, null when there is none |

</div>

### StoredPerformance

A MIDI performance kept in a project.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `name` | text | its file |
| `sha256` | text | the sum of the file, to know it again |
| `note_count` | whole number | how many notes it has |
| `seconds` | number | how long it lasts |

</div>

### AlignAnswer

A performance compared with the score, note by note.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version that was used |
| `written_notes` | whole number | how many notes the score has |
| `played_notes` | whole number | how many notes were played |
| `paired` | whole number | how many go together |
| `recall` | number | the share of the written notes that were played |
| `precision` | number | the share of the played notes that are written |
| `missing_count` | whole number | how many written notes were not played |
| `extra_count` | whole number | how many played notes are not written |
| `bars` | list of [AlignedBar](#alignedbar) | the bars |
| `match` (not always) | text | the match file that was written |
| `agreement` (not always) | [MatchAgreement](#matchagreement) | how well it agrees with a match file that was given |

</div>

### AlignedBar

A bar of the performance.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | its number |
| `written_bar` (not always) | whole number | with unfold: the written bar that it plays |
| `written` | whole number | how many notes are written |
| `paired` | whole number | how many were played |
| `missing` | list of [MissingNote](#missingnote) | the notes that were not played |
| `extra` | list of [ExtraNote](#extranote) | the notes that are not written |
| `start_s` (not always) | number | when it starts, in seconds |
| `tempo` (not always) | number | its tempo, in quarters a minute |

</div>

### MissingNote

A written note that was not played.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id |
| `part` | text | its part |
| `name` | text | its pitch |

</div>

### ExtraNote

A played note that is not written.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `id` | text | its id in the performance |
| `name` | text | its pitch |
| `time` | number | when it was played, in seconds |

</div>

### MatchAgreement

How many pairs of a match file were found again.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `pairs_in_file` | whole number | the pairs of the file |
| `found_again` | whole number | those that were found |
| `share` | number | the share, from 0 to 1 |

</div>

### FitAnswer

How well the written rhythm explains a performance.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version that was used |
| `bars` | list of [FittedBar](#fittedbar) | the bars |
| `mean_fit` | number or null | the mean of all bars, null when none has a fit |
| `paired` | whole number | how many notes go together |
| `written_notes` | whole number | how many notes the score has |
| `played_notes` | whole number | how many notes were played |

</div>

### FittedBar

A bar. One with fewer than three notes at different times has no fit.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `bar` | whole number | its number |
| `written_bar` (not always) | whole number | with unfold: the written bar that it plays |
| `positions` | whole number | how many different times it has |
| `fit` (not always) | number | how well it fits, 1 when it is played as written |
| `mean_dev` (not always) | number | the mean distance from a steady beat, in beats |
| `max_dev` (not always) | number | the largest distance, in beats |
| `tempo` (not always) | number | its tempo, in quarters a minute |

</div>

### CompactAnswer

A shorter history.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project |
| `merged` | whole number | how many versions were joined with others |
| `kept_versions` | list of whole number | the versions that are left |

</div>

### UpgradeAnswer

A history written in the format of today.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `version` | whole number | the version of the project |
| `upgraded_chunks` | whole number | how many pieces were written again |

</div>

### FlattenAnswer

A new project without the history.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `file` | text | the new project |
| `version` | whole number | its version, 0 |
| `from_version` | whole number | the version it was made from |

</div>

### InstrumentsAnswer

The instruments that a part can have.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `instruments` | list of [Instrument](#instrument) | the instruments |

</div>

### Instrument

An instrument.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `key` | text | the name to use in commands |
| `name` | text | its printed name |
| `staves` | whole number | how many staves it has |
| `clefs` | list of text | its clefs |
| `transposition_semitones` | whole number | how many semitones away from the written pitch it sounds |

</div>

### GuideAnswer

The guide, a list of what it explains, or some entries of it.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `clefcore` | text | the version of Clefcore |
| `text` | text | the text to read |
| `topic` (not always) | text | the topic that was asked for |
| `entries` (not always) | list of [GuideEntry](#guideentry) | the entries with that name |
| `matches` (not always) | list of [GuideMatch](#guidematch) | the entries that speak of it, when none has that name |
| `topics` (not always) | list of [GuideTopic](#guidetopic) | with list: everything that it explains |

</div>

### GuideEntry

An entry: a chapter, an operation or an edit command.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `kind` | text | which of the three it is |
| `name` | text | its name |
| `summary` | text | what it does |
| `text` (not always) | text | the text of a chapter |
| `usage` (not always) | text or null | an operation on the command line, null when it is not there |
| `tool` (not always) | text or null | the MCP tool, null when there is none |
| `arguments` (not always) | list of [GuideArgument](#guideargument) | the arguments of an operation |
| `answer` (not always) | list of [GuideField](#guidefield) | the fields of the answer of an operation |
| `examples` (not always) | list of text | examples |
| `syntax` (not always) | list of [GuideForm](#guideform) | the forms of an edit command |
| `options` (not always) | list of [GuideOption](#guideoption) | its options |
| `values` (not always) | list of [GuideValue](#guidevalue) | what its words stand for |
| `notes` (not always) | text | what else to know about it |

</div>

### GuideArgument

An argument of an operation.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `cli` | text or null | its name on the command line, null when it is not there |
| `mcp` | text or null | its name in Python and over MCP, null when it is not there |
| `type` | text | what it takes |
| `help` | text | what it does |
| `required` | true or false | whether it must be given |
| `values` (not always) | list of text | the values it accepts |
| `default` (not always) | any value | what it is when it is not given |

</div>

### GuideField

A field of an answer.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `name` | text | its name |
| `type` | text | what it holds |
| `help` | text | what it says |
| `required` | true or false | whether it is always there |

</div>

### GuideForm

A form of a command.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `form` | text | the form |
| `help` | text | what it does |

</div>

### GuideOption

An option of a command.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `option` | text | the option |
| `help` | text | what it does |

</div>

### GuideValue

What a word of the syntax stands for.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `name` | text | the word |
| `help` | text | what it can be |

</div>

### GuideMatch

An entry that speaks of the words that were asked for.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `kind` | text | its kind |
| `name` | text | its name |
| `summary` | text | what it does |
| `line` (not always) | text | the line that speaks of them |

</div>

### GuideTopic

Something that the guide explains.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `kind` | text | its kind |
| `name` | text | its name |
| `summary` | text | what it does |

</div>

### FailedCommand

A command of a batch that failed.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `command_index` | whole number | which command it was, from 1 |
| `command` | text | the command |
| `error` | text | what went wrong |
| `suggestion` (not always) | text | what to do |
| `may_follow` (not always) | `true` | true when the error may be there only because an earlier command failed |

</div>

### ErrorAnswer

An operation that failed. Nothing was changed.

<div align="center">

| Field | Holds | Meaning |
|:---|:---|:---|
| `error` | text | what went wrong |
| `exit_code` | whole number | the kind of error, as the command line ends with it |
| `suggestion` (not always) | text | what to do |
| `command` (not always) | text | the command that failed |
| `command_index` (not always) | whole number or null | which command it was, from 1; null when it was none of them alone |
| `failed` (not always) | list of [FailedCommand](#failedcommand) | when more than one command failed: each of them, in order and with the first one, at most 20 |
| `failed_left_out` (not always) | whole number | how many more commands failed |
| `errors` (not always) | list of text | the errors of the score |
| `warnings` (not always) | list of text | what may be a mistake as well |
| `conflicts` (not always) | list of [ScoreConflict](#scoreconflict) or [MergeConflict](#mergeconflict) | what does not agree |
| `report` (not always) | [ImportReport](#importreport) | what import could not read |
| `closest` (not always) | list of text | the names that are close to the one given |
| `query` (not always) | text | the command that explains them |

</div>

<!-- reference:end -->

<!-- pages -->

---

← [Tool calling](Tool-calling.md) · [Documentation](Home.md) · [Import and export](Import-export.md) →
