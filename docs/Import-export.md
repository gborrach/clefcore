# Import and export

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Create a project with `clefcore import SOURCE PROJECT`. MusicXML, compressed
MusicXML (MXL), MIDI and cleftext (`.cleft`) are handled by the core.
Other notation formats use the optional music21 import adapter. Printed
scores in supported image or PDF formats require an installed Audiveris 5.4 or later.

The MusicXML reader limits the input file, the uncompressed MXL container
and the root XML document to 32 MiB each. For multi-movement MXL files,
the combined score members also have a 32 MiB limit. Use self-contained
packages. External links and nested opus documents are unsupported.

MusicXML playback tempos (`<sound tempo="…"/>`) retain their timing without adding a printed
metronome mark. Accompanying words remain visible. Single words elements retain their spacing,
including the original spelling of recognized dashed tempo lines such as `ritard.`.

## Choose a format

| Format | Read | Write | What to expect |
|---|---|---|---|
| MusicXML | Core | Core | Exchange notation with an editor. Review the import report. |
| MXL | Core | Core | Compressed MusicXML. Keeps the boundaries between movements. |
| MIDI | Core | Core | Performance and timing. Spelling, slurs and page layout cannot be recovered reliably. |
| `.cleft` | Core | Core | Preserve the score and IDs without project history. |
| Humdrum `**kern` | `[import]` | Core | Use `.krn` or `.kern` for export. |
| MEI | `[import]` | `[render]` | Read through music21 and write through Verovio. |
| ABC | `[import]` | — | Import a file or write a voice from ABC. |

```mermaid
flowchart LR
    A[Source file] --> B[Read and report losses]
    B --> C{Valid and accepted?}
    C -->|Yes| D[New project]
    C -->|No| E[Return diagnostics]
    D --> F[Export selected parts]
```

MusicXML import keeps textual dynamic indications such as *sempre* and *sotto voce*
as separate `other-dynamics` directions on their original staff. MusicXML export
retains their text, including spaces, but may split a combined marking into
separate directions. They affect MIDI velocity only when they have
[a loudness of their own](Playback.md#dynamics-by-staff).
`remove dyn` removes both kinds at the selected location.

## Workflow

With clefcore installed, run in an empty directory.

```bash
clefcore new original.clef --bars 2
clefcore write original.clef 'b1 | R1: 1 C5 1/4; 2 E5 1/4; 3 G5 1/2'
clefcore export original.clef score.musicxml
clefcore import score.musicxml imported.clef
clefcore check imported.clef
clefcore compare original.clef score.musicxml --json
clefcore export imported.clef score.mid
```

Check the note F1 and the per-bar differences. A perfect note match alone cannot verify marks or layout.
Simultaneous unisons in different voices or staves count as separate notes. MIDI import merges
unisons that start and end together, so a comparison with MIDI counts those once. `compare` reads
written notes: a MIDI file that plays trills or grace notes differs from the score that holds the signs.
Export with `--without-ornaments` a MIDI file to compare, or to read back as notation.
Inspect the import report for elements the score model cannot represent. Those that Clefcore can write back are
under `kept` (see [below](#what-clefcore-does-not-understand)), and the lost ones under `not_represented`. These include
details of a sign that is read, such as `wedge niente`, pitches rounded to a quarter tone (`microtone`), accidental signs of other
microtonal systems, and the bars where one staff of a part has a key of its own. Bar lines inside a bar or at its start, pedal signs of other kinds, tempo ranges, modes other than major and minor, and hidden or small notes
are named too, and so is what a file plays without a sign: `sound dynamics without a sign`, `swing` and
`note time-only`. So are signs that are there but not printed, such as `hidden tempo`, and what the file
says about the work and has no field in the score, such as its rights. A note with a triple sharp or flat keeps its sound and takes a simpler spelling.

Import keeps the [choices about the look](Model.md#choices-about-the-look) that differ from the usual one, and
MusicXML export writes them: the direction of a stem, the side of dynamics, words, hairpins, slurs and signs,
dashed and dotted lines, tuplet brackets, and the colour of notes, words and lines. A file gives a direction to
every stem. Import keeps it only where it differs from what the pitches and the voices give, so that the other
stems follow their notes when you edit. Fonts, positions and page layout are left out without naming them.

### What Clefcore does not understand

A MusicXML file can hold elements that the score has no place for: bowings, strings, bracket lines, fret diagrams, a
delayed turn, the slash of a turn, or elements of a later version of the format. Import keeps them beside the notes,
rests, chord symbols and places they stand at, and MusicXML export writes them back. They are not music to
Clefcore: `view FILE text` and `describe` give their names, playback ignores them, and MIDI and kern do not have them.

They move with their notes in edits, copies, merges and joins. Some no longer make sense after a change, and are dropped:

- what depends on the pitch, such as a string, a fret or a harmonic, when the note gets another sounding pitch, and a fret
  diagram when its chord symbol changes. A new spelling of the same pitch keeps them;
- a line, such as a bracket or a hammer-on, when one of its ends goes. Half a line is not copied;
- the details of a sign, when you remove the sign, and a sign on a bar line, when the bar line goes.

A note split into tied notes keeps them once. The answer to an edit names what was dropped, for example
`violin/b1: string: it does not fit the new pitch`. An excerpt and written-out repeats leave out lines that they cut,
without naming them. `remove kept violin/b1.1` removes what is kept at an address.

Notes without a pitch, keys written as single steps, bars without a meter, bookmarks and the page positions of elements are not kept.

Use `--strict` to refuse an import that loses something; what is kept is not lost. MIDI import defaults to
`--quantize auto` to distinguish notated MIDI from a performance. Use
`off` to disable performance quantization or a grid such as `1/16` to quantize a performance.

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

Humdrum `**kern` export writes lyrics in a `**text` spine per voice and verse;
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
`proof --engine musescore` requires an installed MuseScore 4.

## Multiple movements in compressed MusicXML

Export to `.mxl` to keep movement boundaries. Each movement has its own file
and local numbering. Bars preceding the first heading travel in a separate
unnumbered prelude. Import reads the archive in manifest order and restores
global bar addresses. Only score files inside the archive are supported.
Missing members, external links, nested opuses and ambiguous joins are refused.

<!-- pages -->

---

← [MCP](MCP.md) · [Documentation](Home.md) · [Work with music21, Verovio and partitura](Other-libraries.md) →
