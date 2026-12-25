<h1 align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/gborrach/clefcore/main/docs/assets/clefcore-logo-dark.png"><img src="https://raw.githubusercontent.com/gborrach/clefcore/main/docs/assets/clefcore-logo.png" alt="clefcore" width="480"></picture></h1>

<p align="center"><strong>Write, edit and verify music scores from code.</strong><br>
A lightweight music notation engine with version history for agents and programs.</p>

<p align="center">
  <a href="https://pypi.org/project/clefcore/"><img src="https://img.shields.io/pypi/v/clefcore" alt="PyPI version"></a>
  <a href="https://github.com/gborrach/clefcore/actions/workflows/ci.yml"><img src="https://github.com/gborrach/clefcore/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/gborrach/clefcore/blob/main/LICENSE"><img src="https://img.shields.io/pypi/l/clefcore" alt="MIT licence"></a>
  <a href="https://pypi.org/project/clefcore/"><img src="https://img.shields.io/pypi/pyversions/clefcore" alt="Python versions"></a>
</p>

<p align="center"><kbd>Zero core dependencies</kbd> <kbd>MusicXML 4.0</kbd> <kbd>MCP</kbd></p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#features">Features</a> ·
  <a href="#performance">Performance</a> ·
  <a href="#mcp-server">MCP</a> ·
  <a href="#scope">Scope</a> ·
  <a href="#documentation">Docs</a>
</p>

- **Zero core dependencies.** Write, edit and export scores using the Python standard library.
- **Atomic edits.** Clefcore validates each batch. If a command fails, the score stays unchanged.
- **Version history.** Inspect changes by bar, tag versions and undo edits in one `.clef` file.

<p align="center"><img src="https://raw.githubusercontent.com/gborrach/clefcore/main/docs/assets/figures/demo.gif" alt="Demo without sound, in five requests to an agent that runs clefcore. It writes the opening theme of Haydn's Trumpet Concerto, adds the string parts on a piano, then dynamics, slurs and staccato, and changes the trumpet in C into a trumpet in E flat. Each command prints the version it made, and the score below changes. At the end clefcore exports a MusicXML and a MIDI file, which other applications draw and play." width="700"></p>

## Install

Python 3.10 or later. The project is in alpha.

```bash
python -m pip install clefcore
```

Files, commands and APIs may change during the alpha series. Keep a copy of your original scores.

### Optional extras

Drawing, some file formats and performance alignment need other libraries, listed in [Scope](#scope). Install one extra or several.

```bash
python -m pip install "clefcore[render,import]"
```

With `[render]`, `score.render("violin-example.png")` draws the violin score of the [Quick start](#quick-start).
MuseScore and Audiveris are applications that you install yourself: `clefcore proof song.clef proof.pdf --engine musescore`,
`clefcore import scan.pdf scan.clef`.

## Quick start

### From Python

Write a bar of violin music, copy it and transpose the second bar up a perfect fourth.

```python
from clefcore import Project

score = Project.new("song.clef", parts="violin", bars=2)
score.write("11 b1: G4/4 A4 B4/2")
score.edit(["copy b1 to b2", "transpose b2 up P4"])
```

<p align="center"><img src="https://raw.githubusercontent.com/gborrach/clefcore/main/docs/assets/figures/violin.png" alt="Two violin bars in 4/4. G4, A4, B4 followed by C5, D5, E5. Each bar has two quarter notes and a half note." width="700"></p>

The violin has one staff, so its first voice is `11`: staff 1, voice 1.

### From the command line

The command line has the same operations. Write a four-bar waltz for piano.

```bash
clefcore new waltz.clef --parts piano --meter 3/4 --key D --bars 4 --title "Waltz" --tempo "120"
clefcore write waltz.clef 'R1 b1: F#5/4 A5 D6' 'L1 b1: D3/4 A3+D4+F#4/2'
```

A line is a voice from a bar on. A length follows its note, `/4` for a quarter, and holds until the next one in the bar.

<p align="center"><img src="https://raw.githubusercontent.com/gborrach/clefcore/main/docs/assets/figures/bar-text.png" alt="Bar 1 of the waltz, with the name and length of each note at its beat. Right hand: F sharp 5, A5 and D6, a quarter note each. Left hand: D3, a quarter note, and the chord A3, D4, F sharp 4, a half note." width="700"></p>

Continue both hands of the waltz. `append` finds the bar lines, and splits and ties the notes that cross them.

```bash
clefcore append waltz.clef R1 'G5/2. D5/4 C#5/8 B4 A4/2'
clefcore append waltz.clef L1 'A2/4 A3+C#4+G4/2 B2/4 B3+D4+F#4/2 D3/4 A3+D4+F#4/2'
clefcore edit waltz.clef 'dyn b1.1 p' 'slur R1/b1.1 b1.3' 'barline b4 final'
```

```bash
clefcore show waltz.clef --marks
```

```
R1 b1: F#5/4 A5 D6 | G5/2. | D5/4 C#5/8 B4 A4~/4 | A4/4 r r
L1 b1: D3/4 A3+D4+F#4/2 | A2/4 A3+C#4+G4/2 | B2/4 B3+D4+F#4/2 | D3/4 A3+D4+F#4/2
dyn R/b1.1 p
slur R1/b1.1 b1.3
```

`clefcore guide --list` names every command, `clefcore guide slur` explains one, and `--json` gives structured output.

### Diff and undo

Every batch that changes the score is a version. Change a note, add a dynamic and compare versions 4 and 5.

```bash
clefcore edit waltz.clef 'pitch R1/b2.1:G5 E5' 'dyn b2.1 mf' --message 'Lower bar 2'
clefcore diff waltz.clef 4 5
```

```
version 5: changed bars 2
- R1 b2: G5/2.
+ R1 b2: E5/2.
+ dyn R/b2.1 mf
```

<p align="center"><img src="https://raw.githubusercontent.com/gborrach/clefcore/main/docs/assets/figures/score-diff.png" alt="Bar 2 of the waltz before and after the edit. Before, the right hand has G5, in orange. After, it has E5 and the dynamic mf, in teal." width="700"></p>

```bash
clefcore undo waltz.clef
clefcore log waltz.clef
clefcore export waltz.clef waltz.musicxml
```

Undo adds version 6 with the music of version 4, and version 5 stays in the history. Open the MusicXML file in a
notation program to finish the engraving.

### Rejected edits

Take the violin score from the first example. Send a valid dynamic and a broken tie, from a B to a C, in the same batch.

```python
from clefcore import ClefcoreError, Project

score = Project.open("song.clef")
try:
    score.edit(["dyn b1.1 p", "tie b1.3:B4"])
except ClefcoreError as error:
    print(error)
print(score.show(marks=True)["text"])
```

```
the result is not valid: violin.11 b1: the tie on B4 does not reach the same pitch in the next chord: C5 follows in b2
  command 2: tie b1.3:B4
  suggestion: write both notes in one call, e.g. `write R1 b1: C5/2 D5~ | D5/2 r`, or add `tie R1/b1.3:D5` when the next note is there
11 b1: G4/4 A4 B4/2 | C5/4 D5 E5/2
```

The batch is rolled back, dynamic included. `error.to_dict()` gives the reason, the command and its index as JSON-ready
data.

## Features

<div align="center">

| Area | Capabilities |
|:---|:---|
| Notation | Multiple parts, up to four voices per staff, chords, tuplets, grace notes, ties and slurs |
| Expression | Dynamics, hairpins, ornaments, articulations, pedal, fingering and lyrics |
| Look | Sides of signs, stems, lines, colours, bold, italic and framed words, tuplet numbers, title-page texts |
| Structure | Pickups, meter and key changes, music without a meter and cadenzas, repeats, voltas, jumps, system and page breaks |
| Editing | Transpose, copy between instruments, replace pitches, regroup durations and unfold repeats |
| Views | What is written, seen and heard, as JSON with shared note ids that edit commands accept |
| Playback | Repeats, dynamics, tempo lines, grace notes, trills, mordents, turns, tremolos and arpeggios in MIDI |
| History | Diff, blame, tags, restore, undo, redo, revert and merge |
| Combining | Join scores end to end or overlay them as separate parts |
| Verification | Validate edits and compare notes and durations against a reference, bar by bar |
| Percussion | Drum sets and single instruments, written by the name of each sound |
| Formats | MusicXML and MXL, MIDI, Humdrum `**kern` export and lossless `.cleft` text |

</div>

## Performance

Pure Python, standard library only, no compiled extension.

- **Integer ticks.** Positions and lengths are `int`, on the coarsest grid that holds the score exactly: 1 tick to a quarter note for quarters, 2 with eighths, 3 with triplet eighths. No float positions, no rounding drift.
- **Immutable score.** Frozen dataclasses. An edit rebuilds what it touches and shares the rest with the previous version.
- **Memoised checks.** In a voice of plain notes, identical bars are checked once, through an LRU cache.
- **Streaming import.** Partwise MusicXML is read in blocks and one measure at a time, without holding the whole tree.
- **Delta history.** A snapshot every 50 versions, RFC 6902 patches in between, a SHA-256 digest for each version. Opening a project leaves the patches unparsed.

<!-- clefcore:performance:start -->
<div align="center">

| Operation | Time | Peak Python memory |
|:---|---:|---:|
| Open a project | 55 ms | 19 MB |
| Open, edit and save a new version | 134 ms | 22 MB |
| Write 800 bars to an empty project | 458 ms | 26 MB |
| Validate the score | 18 ms | 5 MB |
| Transpose the whole score | 146 ms | 22 MB |
| Merge two edited versions | 28 ms | 10 MB |
| Read a MusicXML file | 238 ms | 15 MB |
| Generate MusicXML | 46 ms | 9 MB |
| Generate MIDI | 18 ms | 11 MB |

</div>

A piano score of 800 bars and 14,400 events. Times are medians of 7 runs. The memory peak is what
Python allocates during the operation, measured in a separate run with `tracemalloc`.
<!-- clefcore:performance:end -->

Measured on an Apple M5 with 16 GB of RAM, macOS 27.3.1 and Python 3.15.3. Reproduce with
[`python benchmarks/readme_table.py`](https://github.com/gborrach/clefcore/blob/main/benchmarks/readme_table.py).

## Use cases

<div align="center">

| Job | With Clefcore |
|:---|:---|
| Give an agent a score to edit | [MCP](https://github.com/gborrach/clefcore/blob/main/docs/MCP.md) or the CLI with `--json`. An error names the command that failed, so the agent can correct it and retry |
| [Correct a score](https://github.com/gborrach/clefcore/blob/main/docs/Workflows.md#correct-a-score) | Import MusicXML, find the place, preview the edit, read the diff, export |
| [Review a scan](https://github.com/gborrach/clefcore/blob/main/docs/Workflows.md#review-a-scan) | Import what Audiveris read, compare it with a second source, fix it and keep the diff |
| [Edit many files](https://github.com/gborrach/clefcore/blob/main/docs/Workflows.md#edit-many-files) | Run one batch over a folder. A file that rejects it is reported and the loop goes on |

</div>

## MCP server

`clefcore mcp` runs locally over standard input and output. Add this entry to your MCP client.

```json
{
  "mcpServers": {
    "clefcore": { "command": "clefcore", "args": ["mcp"] }
  }
}
```

`guide` with `topic` explains a command or a tool, by its name or by a word such as `staccato`, and `list` names them all. Use
`new`, `open` or `import` to select a project. Tools return JSON using the `clefcore-answer/1` schema.

## Scope

<div align="center">

| Job | Done by | Needs |
|:---|:---|:---|
| Hold the score, edit it, check it, keep its history | Clefcore | |
| Read and write MusicXML, MIDI and `.cleft` text, write Humdrum `**kern` | Clefcore | |
| Command line, Python API and MCP server | Clefcore | |
| Align a MIDI performance with the score | Clefcore, with NumPy | `[align]` |
| Draw SVG, PNG and PDF, write MEI | Verovio, with resvg and Pillow | `[render]` |
| Draw with MuseScore's engraving, and with the line and page breaks of the score | MuseScore 4 | the application |
| Read ABC, `**kern`, MEI and other formats | music21 | `[import]` |
| Read a scan or a PDF of printed music | Audiveris 5.4 or later | the application |
| Read and write files of aligned performances | partitura | `[match]` |

</div>

The names in brackets are [optional extras](#optional-extras). Clefcore does not synthesise sound, compose music or offer a graphical editor.

### MusicXML round trips

MusicXML has more than a score in Clefcore can hold. Import keeps many elements that Clefcore does not understand, such as
bowings, and MusicXML export writes them back. Its report names the notes and signs that it changed or left out, and `--strict`
refuses a file that loses any of them. Fonts and page positions are left out without a mention. [Import and export](https://github.com/gborrach/clefcore/blob/main/docs/Import-export.md) has the details.

## Documentation

<div align="center">

| For | Pages |
|:---|:---|
| Learning | [Getting started](https://github.com/gborrach/clefcore/blob/main/docs/Getting-started.md) · [Bar text](https://github.com/gborrach/clefcore/blob/main/docs/Bar-text.md) · [Illustrated examples](https://github.com/gborrach/clefcore/blob/main/docs/Examples.md) · [Workflows](https://github.com/gborrach/clefcore/blob/main/docs/Workflows.md) |
| Looking things up | [Commands](https://github.com/gborrach/clefcore/blob/main/docs/Commands.md) · [Invariants](https://github.com/gborrach/clefcore/blob/main/docs/Invariants.md) · [Playback](https://github.com/gborrach/clefcore/blob/main/docs/Playback.md) · [History](https://github.com/gborrach/clefcore/blob/main/docs/History.md) · [Views](https://github.com/gborrach/clefcore/blob/main/docs/Views.md) |
| Interfaces | [CLI](https://github.com/gborrach/clefcore/blob/main/docs/CLI.md) · [Python API](https://github.com/gborrach/clefcore/blob/main/docs/Python-API.md) · [MCP](https://github.com/gborrach/clefcore/blob/main/docs/MCP.md) |
| Exchanging scores | [Import and export](https://github.com/gborrach/clefcore/blob/main/docs/Import-export.md) · [music21, Verovio and partitura](https://github.com/gborrach/clefcore/blob/main/docs/Other-libraries.md) |
| Internals | [Model](https://github.com/gborrach/clefcore/blob/main/docs/Model.md) · [Files](https://github.com/gborrach/clefcore/blob/main/docs/Files.md) · [Performance](https://github.com/gborrach/clefcore/blob/main/docs/Performance.md) |

</div>

The [documentation home](https://github.com/gborrach/clefcore/blob/main/docs/Home.md) says what each page is for. `docs/` also opens as an Obsidian vault.

## Contributing

Issues and pull requests are welcome, from people and from agents. [Contributing](https://github.com/gborrach/clefcore/blob/main/CONTRIBUTING.md) covers the package layout, the
tests and the benchmarks.

```bash
python -m pip install -e ".[test]"
python -m pytest -q
```

## Licence

MIT. See [LICENSE](https://github.com/gborrach/clefcore/blob/main/LICENSE), the [distribution notices](https://github.com/gborrach/clefcore/blob/main/NOTICE.md) and
[security and private reporting](https://github.com/gborrach/clefcore/blob/main/SECURITY.md).
