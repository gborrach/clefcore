# Import and export

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Bring a score in from another program and take it out again. The import report names the notes and signs that were changed or left out.

Create a project with `clefcore import SOURCE PROJECT`. MusicXML, compressed
MusicXML (MXL), MIDI and cleftext (`.cleft`) are handled by the core.
Other notation formats use the optional music21 import adapter. Printed
scores in supported image or PDF formats require an installed Audiveris 5.4 or later.

## Choose a format

<div align="center">

| Format | Read | Write | What to expect |
|:---|:---|:---|:---|
| MusicXML | Core | Core | Exchange notation with an editor. Review the import report. |
| MXL | Core | Core | Compressed MusicXML. Each movement has a file of its own. |
| MIDI | Core | Core | Performance and timing. Spelling, slurs and page layout cannot be recovered reliably. |
| `.cleft` | Core | Core | Preserve the score and IDs without project history. |
| Humdrum `**kern` | `[import]` | Core | Use `.krn` or `.kern` for export. |
| MEI | `[import]` | `[render]` | Read through music21 and write through Verovio. |
| ABC | `[import]` | — | Import a file or write a voice from ABC. |

</div>

## Workflow

With clefcore installed, run in an empty directory.

```bash
clefcore new original.clef --bars 2
clefcore write original.clef 'R1 b1: C5/4 E5 G5/2'
clefcore export original.clef score.musicxml
clefcore import score.musicxml imported.clef
clefcore check imported.clef
clefcore compare original.clef score.musicxml --json
clefcore export imported.clef score.mid
```

`diff` shows what changed between two versions of a project. `compare` shows what is missing or extra against another score:

- `bars` has the notes, in the bars whose written notes differ, and `note_f1` how well the notes match.
- `signs` has the slurs, dynamics, articulations, lyrics, chord symbols, grace notes, tempos, clefs and other signs, each with its address.
- `structure` has the bars, meters, keys, texts of the score, instruments and names.
- `bars_missing` and `bars_extra` have the bars that only one score has, and `bars_unpaired` those that could not be placed.
- `same` is true when nothing that was compared differs, and `not_compared` names what else does.

`--kind` says what to look at. `compare` and `diff` take the same kinds, and several can be joined by commas:

<div align="center">

| Kind | What it looks at |
|:---|:---|
| `notes` | notes, bars, meters and keys: for a transcription or a scan |
| `notation` | also signs, texts, names and instruments |
| `playback` | notes, and programs, volume, pan, velocities and tempos |
| `graphics` | notes, and stems, sides, beams, colours, fonts and line breaks |
| `all` | all of these; `compare` also lists the same notes written in another way: voices, staves, rests and tied values |

</div>

`compare` starts from `notation`, because two programs seldom agree on the look, and `diff` from `all`, because every difference between two
versions is an edit. With `--exit-code` both end with 7 when they find a difference, so that a script can stop there.

A MIDI file holds no signs, so only the notes are compared with it, and `not_compared` names the signs of the score.

Neither score has to be a project. The second file is always the reference:

```bash
clefcore compare score.musicxml original.clef --json
```

Either file can be MusicXML, MXL, notated MIDI, `.cleft` or a project, and nothing is written. `not_read` names what a file holds
and Clefcore could not read. In Python it is `Project.compare_files(score, reference)`, over MCP the tool
`compare_files`.

When the numbers of bars differ, the bars that are equal in both scores show where the others belong. A bar that is missing or extra is named
once, and the bars after it are compared with the right ones: `reference_bar` gives the number of the bar in the reference where it is another. Of equal
bars in a row, such as rests, nobody can say which one is missing, and `among` names them all. Where different bars stand beside the missing one, the answer
names the two ranges and does not guess. `diff` does the same for bars that came or went, with `bars_added`, `bars_removed` and `old_bar`. Without an equal bar, and
when the numbers are the same, bars are compared by their place in time.

Simultaneous unisons in different voices or staves count as separate notes. MIDI import merges
unisons that start and end together, so a comparison with MIDI counts those once. `compare` reads
written notes: a MIDI file that plays trills or grace notes differs from the score that holds the signs.
Export with `--without-ornaments` a MIDI file to compare, or to read back as notation.

A MIDI file does not say how many empty bars follow its last note. They are not read, and the report names a tempo, a key or a meter that
stands there.

MIDI import defaults to
`--quantize auto` to distinguish notated MIDI from a performance. Use
`off` to disable performance quantization or a grid such as `1/16` to quantize a performance.

## What an import keeps

Import keeps the [choices about the look](Model.md#choices-about-the-look) that differ from the usual one, and
MusicXML export writes them: the direction of a stem, the side of dynamics, words, hairpins, slurs and signs,
dashed and dotted lines, tuplet brackets, and the colour of notes, words and lines. A file gives a direction to
every stem. Import keeps it only where it differs from what the pitches and the voices give, so that the other
stems follow their notes when you edit.

A part keeps the key it is written in when another one sounds alike: D flat for a clarinet in B flat in B major, where Clefcore
would write C sharp. When every part transposes, the file does not say whether the music is in F# or in Gb; `key b1 F#` corrects it.

A score at concert pitch stays one (`concert-score`): it is drawn and exported as it sounds, and each part is read back as its
player reads it, with the transposition and the clef that the file gives for the part (`for-part`). Parts that sound whole octaves
away, such as a double bass, are written as usual, as MusicXML says. Many files do not give the transposition of the
parts. Then a part stays as it sounds: the name of an instrument, such as *Clarinet in B♭*, is not taken for a transposition. The report names
those parts, and `transposition clarinet Bb` gives it to one: its sound stays the same. A file at concert pitch has no place for `written-key`, the choice between two keys that sound alike in a part.
`concert-pitch off` gives the transposed score. An instrument that sounds more than an octave lower,
such as a bass clarinet, is drawn in the bass clef at concert pitch when its notes lie below middle C on average.

A chord symbol keeps its spelling: *Cmi7*, *C-7* and *Cm7* are the same chord, printed as in the file. The number of an
inversion is written when the bass is a note of the chord; another number of a file is kept as it is.

A meter or a key that a file prints again where it is in force already stays, as if written with `--force`.

Tuplets in tuplets come in from their brackets, to any depth. Where a file does not write the ratios, those of the notes and the length of the inner tuplets
give them: nine 16ths of 9:4, with a bracket over all and one over each three, are 3:2 in 3:2. Brackets that the notes contradict are left out, and the
report counts them.

A voice of a piano that goes from one staff to the other stays one voice, with its beams, tuplets and slurs: its notes on the other
staff have the look `cross-staff`. The staff of a voice comes from its number, 1 to 4 for the first staff and 5 to 8 for the second, or
in files that number otherwise from where most of its notes are. A number that sounds on both staves at once is a voice of each. A
chord with notes on both staves goes to the staff of its first note, and the report says so. Kern export writes such notes on the
staff of their voice.

A dashed line after words comes in with its words: *cresc.*, *poco dim.* and the like as `cresc` and `dim`, *rit.*, *accel.*
and *rall.* as tempo lines, any others as `dashes`. Arpeggios at one place with the same number, or without one, are one sign across the
voices and staves of a part, as notation programs draw them.

MusicXML import keeps dynamics in words, such as *sempre* and *sotto voce*, on their staff, apart from
the signs beside them. MusicXML export retains their text, including spaces, but may split a combined
marking into separate directions. `find --kind dyn` finds both. They affect MIDI velocity only when they have
[a loudness of their own](Playback.md#dynamics-by-staff).
`remove dyn` removes both kinds at the selected location.

A metronome mark keeps what it prints and what the file plays: *c. 96*, *60-72*, a mark in parentheses, or 92 where the playback has 112.
Clefcore plays the tempo of the file, and the number of the mark when the file has none. A key signature or a metronome mark that a
file does not print stays in force and hidden.

MusicXML playback tempos (`<sound tempo="…"/>`) retain their timing without adding a printed
metronome mark. Accompanying words remain visible. Single words elements retain their spacing,
including the original spelling of recognized dashed tempo lines such as `ritard.`.

### Percussion

An unpitched note is read as the sound that its instrument has in the file, such as `snare`. The places and note heads of the
file become the kit of the part. A note that names no sound is read by its place on the staff, and the report says so.
Export writes unpitched notes, with the sound of each on MIDI channel 10. MIDI import makes a part `drums` of the notes on
channel 10. Humdrum export refuses percussion.

### What Clefcore does not understand

A MusicXML file can hold elements that the score has no place for: string and fret numbers, bracket lines, fret diagrams, a
delayed turn, the slash of a turn, a slur that starts or ends on a rest, or elements of a later version of the format. Import keeps them beside the notes,
rests, chord symbols and places they stand at, and MusicXML export writes them back. They are not music to
Clefcore: `view FILE notation` and `describe` give their names, playback ignores them, and MIDI and kern do not have them.

They move with their notes in edits, copies, merges and joins. Some no longer make sense after a change, and are dropped:

- what depends on the pitch, such as a string, a fret or the touching pitch of a harmonic, when the note gets another sounding pitch, and a fret
  diagram when its chord symbol changes. A new spelling of the same pitch keeps them;
- a line, such as a bracket or a hammer-on, when one of its ends goes. Half a line is not copied;
- the details of a sign, when you remove the sign, and a sign on a bar line, when the bar line goes.

A note split into tied notes keeps them once. The answer to an edit names what was dropped, for example
`violin/b1: string: it does not fit the new pitch`. An excerpt and written-out repeats leave out lines that they cut,
without naming them. `remove kept violin/b1.1` removes what is kept at an address.

## What an import loses

The report names, under `not_represented`, what the score cannot hold, with the bars where it was. What Clefcore can write back
is under `kept` (see [above](#what-clefcore-does-not-understand)) and is not lost. `--strict` refuses an import that loses something.

<div align="center">

| Group | Named in the report |
|:---|:---|
| Notes | Notes with neither a pitch nor a percussion sound, pitches rounded to a quarter tone (`microtone`), accidental signs of other microtonal systems, notes larger than usual, note heads that are open or filled against the usual |
| Keys and meters | Keys written as single steps, modes other than major and minor, bars where one staff of a part has a key of its own |
| Bars and lines | A rest that counts several bars in one sign, which is written out bar by bar, repeats with wings, bar lines inside a bar or at its start, pedal signs of other kinds, details of a sign that is read, such as `wedge niente` |
| Playback without a sign | `sound dynamics without a sign`, `swing`, `note time-only` |
| Texts and marks | The name of a verse, such as `verse named Chorus`, lyrics in italics, a rehearsal mark with another frame than a square or a rectangle, and a segno or a coda in another drawing, such as `segno drawn as segnoSerpent1` |
| Tempo | A metronome mark without a number, the parentheses around two note values, swing marks with notes, and signs that are there but not printed, such as `hidden clef` |
| The work | What the file says about the work and the score has no field for, such as its editor |

</div>

Grace notes that the file gives another voice than their note go to the voice of the note.

A second staff in tablature is left out when it has the notes of the first, which is the same music drawn twice. When the file
names neither a title nor an author, the largest text in the middle of the first page is taken as the title and the one at the right
as the composer. The report names both choices.

Where a file leaves a gap in a voice it prints nothing there, so the rest that fills it is hidden (`s` in bar text). An `<offset>` moves a tempo mark
and not the tempo, as MusicXML says; in files of MuseScore it is the place of the tempo, since MuseScore writes a tempo that
changes inside a long note this way.
A note with a triple sharp or flat keeps its sound and takes a simpler spelling. Bookmarks and the page positions of elements
are not kept.

These differences change neither what is read nor what is played, and are left out without naming them: fonts, sizes, positions and page layout, the direction in
which a fermata opens, natural signs that cancel an old key, a text of an ending that says only its numbers, and the names of verses that are numbers.

## Output

`export`, `render`, `proof` and `align --match` replace an existing file of the same name, but
never a project: a name ending in `.clef`, or a file that holds a project, is refused.

Export supports MusicXML, MXL, MIDI, kern, MEI and cleft. Use `--format` to
select the format explicitly when needed. `--parts` selects comma-separated
part IDs and `--each` writes a file per part. `--unfold` writes repeat and
jump order out. MIDI unfolds by default; `--as-written` plays the score
once. See [Playback](Playback.md).

`--bars 5-8` exports just those bars as an excerpt: the bars keep their
numbers but the excerpt starts at tick 0, and the clef, meter, key and tempo
in force at the opening are carried in. Ties are cut at the excerpt's edges by
default; `--ties` keeps them open instead, so a note the excerpt opens on, tied
from an earlier bar, is marked as receiving a tie and a tie running past the
last bar keeps its start. An open tie still sounds its full length in MIDI.

Humdrum `**kern` export writes sounding pitches, as Humdrum asks, also for a transposing
instrument: `*ITr` says how far away the player reads them. Keys and chord symbols are at
concert pitch as well. A grace note with a slash is `q` and one without is `qq`.

It writes lyrics in a `**text` spine per voice and verse;
a melisma is a `__` under each note the syllable covers. Text directions, chord
symbols, rehearsal marks, voltas and jumps have no encoding that renderers
share, so they are kept as readable layout text (`!LO:TX`) above the staff
rather than a token no renderer agrees on.

`.cleft` is the lossless score text format and preserves IDs. Project history
remains in the .clef project file. See [Files](Files.md).

## Visual output

`render` draws a range of up to 64 bars to SVG or PNG. SVG note heads retain
IDs. `proof` produces A4 pages in PDF, SVG or PNG. Multiple SVG or PNG pages
receive numbered filenames. Install the `render` extra for Verovio rendering.
With `--engine musescore` both use an installed MuseScore 4 instead, without opening a window.

The title of each movement stands over its first bar. A percussion staff has no key signature. A
key signature that takes sharps or flats away starts with their naturals. MuseScore draws a range as
music of its own, without the title and the tempo in force, and without the ties and slurs from outside it, whose open ends
Verovio draws.

To start a new line of music at a bar, use `bar b5 system-break on`, and `bar b9 page-break on`
for a new page. The `graphics` view lists these breaks, and MusicXML keeps them. MuseScore draws
them. Verovio fills each line with as many bars as fit, and the answer says how many breaks it did
not draw:

```bash
clefcore new lines.clef --bars 8 --parts violin
clefcore edit lines.clef 'bar b5 system-break on'
clefcore view lines.clef graphics b5-b5
```

Then `clefcore proof lines.clef lines.pdf --engine musescore` draws two lines of four bars.

When a line has more music than fits, the program starts another line. `--staff-size 5.5` draws smaller staves, so that more bars fit: it is
the height of a staff in millimetres, from 4 to 9.5, for `render` and `proof` with both programs. Without it a staff is about 7 mm high.
It belongs to the drawing and not to the score: the exported MusicXML does not have it.

## Movements

A plain MusicXML file holds all the bars as one piece, with the title of each movement as words over its first bar. Import reads these titles
back as movements while the words keep the `id` that Clefcore gives them; a program that writes the file again may drop it, and then they are a text.

Export to `.mxl` to give each movement a file of its own, as other programs expect. Each one has its
local numbering. Bars preceding the first heading travel in a separate
unnumbered prelude. Import reads the archive in manifest order and restores
global bar addresses. Only score files inside the archive are supported.
Missing members, external links, nested opuses and ambiguous joins are refused.

## Limits

The MusicXML reader limits the input file, the uncompressed MXL container
and the root XML document to 32 MiB each. For multi-movement MXL files,
the combined score members also have a 32 MiB limit. Use self-contained
packages. External links and nested opus documents are unsupported.

<!-- pages -->

---

← [Build on Clefcore](Embedding.md) · [Documentation](Home.md) · [Playback](Playback.md) →
