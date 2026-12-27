<h1 align="center"><img src="docs/assets/figures/logo-card.png" alt="clefcore" width="480"></h1>

<p align="center"><strong>Edit music scores from code, see what changed in each bar, and check the result.</strong><br>
An engine for any program or agent, not a notation application.</p>

<p align="center">
  <a href="https://pypi.org/project/clefcore/"><img src="https://img.shields.io/pypi/v/clefcore" alt="PyPI version"></a>
  <a href="https://github.com/gborrach/clefcore/actions/workflows/ci.yml"><img src="https://github.com/gborrach/clefcore/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/pypi/l/clefcore" alt="MIT licence"></a>
  <a href="https://pypi.org/project/clefcore/"><img src="https://img.shields.io/pypi/pyversions/clefcore" alt="Python versions"></a>
</p>

<p align="center"><kbd>Zero core dependencies</kbd> <kbd>MusicXML 4.0</kbd> <kbd>MCP</kbd></p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#features">Features</a> ·
  <a href="#ways-to-use-it">Ways to use it</a> ·
  <a href="#performance">Performance</a> ·
  <a href="#mcp-server">MCP</a> ·
  <a href="#scope">Scope</a> ·
  <a href="#documentation">Docs</a>
</p>

- **Atomic edits.** Clefcore validates each batch. If a command fails or the result breaks a rule of notation, the score stays unchanged.
- **History and differences.** Every batch is a version in one `.clef` file. `diff` shows what your edits changed, bar by bar, and `undo` takes them back.
- **Verification.** `compare` checks the score against another one, such as the original or a second source, in its notes, signs and texts.
- **Zero core dependencies.** Reading, editing and writing MusicXML and MIDI need only the Python standard library.

<p align="center"><img src="docs/assets/figures/demo.gif" alt="Demo without sound, in five requests to an agent that runs clefcore. It writes the opening theme of Haydn's Trumpet Concerto, adds the string parts on a piano, then dynamics, slurs and staccato, and changes the trumpet in C into a trumpet in E flat. Each command prints the version it made, and the score below changes. At the end clefcore exports a MusicXML and a MIDI file, which other applications draw and play." width="700"></p>

### An edit, and what it changed

The first two lines make a score with two bars. To edit a score of yours, write `clefcore import FILE.musicxml minuet.clef` in their place.

```bash
clefcore new minuet.clef --parts violin --meter 3/4 --key G --bars 2
clefcore write minuet.clef '11 b1: D5/4 G4/8 A4 B4 C5 | D5/4 G4 G4'
clefcore edit minuet.clef 'pitch b2.3:G4 A4' 'dyn b2.1 f'
```

```bash
clefcore diff minuet.clef 1 2
```

```
- 11 b2: D5/4 G4 G4
+ 11 b2: D5/4 G4 A4
+ dyn b2.1 f
```

An edit that breaks the score is refused as a whole, and the error says which command to correct:

```bash
clefcore edit minuet.clef 'dyn b1.1 p' 'tie b2.2'
```

```
error: the result is not valid: violin.11 b2: the tie on G4 does not reach the same pitch in the next chord: A4 follows in b2
  command 2: tie b2.2
  suggestion: write both notes in one call, e.g. `write R1 b1: C5/2 D5~ | D5/2 r`, or add `tie R1/b1.3:D5` when the next note is there
```

## Install

Python 3.10 or later. The project is in beta.

```bash
python -m pip install clefcore
```

Files, commands and APIs may change during the beta series. Keep a copy of your original scores.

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

<p align="center"><img src="docs/assets/figures/violin.png" alt="Two violin bars in 4/4. G4, A4, B4 followed by C5, D5, E5. Each bar has two quarter notes and a half note." width="700"></p>

The violin has one staff, so its first voice is `11`: staff 1, voice 1.

### From the command line

The command line has the same operations. Write a four-bar waltz for piano.

```bash
clefcore new waltz.clef --parts piano --meter 3/4 --key D --bars 4 --title "Waltz" --tempo "120"
clefcore write waltz.clef 'R1 b1: F#5/4 A5 D6' 'L1 b1: D3/4 A3+D4+F#4/2'
```

A line is a voice from a bar on. A length follows its note, `/4` for a quarter, and holds until the next one in the bar.

<p align="center"><img src="docs/assets/figures/bar-text.png" alt="Bar 1 of the waltz, with the name and length of each note at its beat. Right hand: F sharp 5, A5 and D6, a quarter note each. Left hand: D3, a quarter note, and the chord A3, D4, F sharp 4, a half note." width="700"></p>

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

<p align="center"><img src="docs/assets/figures/score-diff.png" alt="Bar 2 of the waltz before and after the edit. Before, the right hand has G5, in orange. After, it has E5 and the dynamic mf, in teal." width="700"></p>

```bash
clefcore undo waltz.clef
clefcore log waltz.clef
clefcore export waltz.clef waltz.musicxml
```

Undo adds version 6 with the music of version 4, and version 5 stays in the history. Open the MusicXML file in a
notation program to finish the engraving.

### Rejected edits

Take `song.clef`, the violin score of the [Python example](#from-python). Send a valid dynamic and a broken tie, from a B to a C, in the same batch.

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
| Editing | A batch applies whole or not at all, and can be tried first. Transpose, copy between instruments, replace pitches, regroup durations and unfold repeats |
| History | `diff` shows what changed between two versions of a project. Blame, tags, restore, undo, redo, revert and merge |
| Verification | `compare` shows where two scores differ, bar by bar: notes, signs and texts. `check` lists what breaks a rule of notation |
| Notation | Multiple parts, up to four voices per staff, chords, tuplets, grace notes, ties and slurs |
| Expression | Dynamics, hairpins, ornaments, articulations, bowings, pedal, fingering, chord symbols, figured bass and lyrics |
| Look | Sides of signs, stems, lines, colours, small notes, hidden rests, notes on the other staff, bold, italic and framed words, tuplet numbers, title-page texts |
| Structure | Pickups, meter and key changes, music without a meter and cadenzas, repeats, voltas, jumps, system and page breaks |
| Views | What is written, seen and heard, as JSON with shared note ids that edit commands accept |
| Playback | Repeats, dynamics, tempo lines, fermatas, grace notes, trills, mordents, turns, tremolos, arpeggios, glissandos and harmonics in MIDI |
| Combining | Join scores end to end or overlay them as separate parts |
| Percussion | Drum sets and single instruments, written by the name of each sound |
| Formats | MusicXML and MXL, MIDI, Humdrum `**kern` export and lossless `.cleft` text |

</div>

## Ways to use it

The same operations, checks and messages in each of them. [Build on Clefcore](docs/Embedding.md) helps you choose, with a complete program.

<div align="center">

| From | With |
|:---|:---|
| A Python program | [`Project`](docs/Python-API.md), with the score in a file or in memory |
| A terminal, a script or another language | The [command line](docs/CLI.md), with `--json` for answers in a fixed format |
| An agent | The [MCP server](docs/MCP.md) and a skill. [Agents](docs/Agents.md) has the steps for each client and says which were tried: so far, Claude Code |
| A program that calls a model itself | [`Tools`](docs/Tool-calling.md), the functions for the model in the forms of the usual APIs |
| A desktop application | [One file](docs/MCP.md#desktop-applications) to open, where the application supports it |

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
| Give an agent a score to edit | [MCP](docs/MCP.md) or the CLI with `--json`. An error names the command that failed, so the agent can correct it and retry |
| [Correct a score](docs/Workflows.md#correct-a-score) | Import MusicXML, find the place, preview the edit, read the diff, export |
| [Review a scan](docs/Workflows.md#review-a-scan) | Import what Audiveris read, compare it with a second source, fix it and keep the diff |
| [Edit many files](docs/Workflows.md#edit-many-files) | Run one batch over a folder. A file that rejects it is reported and the loop goes on |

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

The list has the 14 common tools, and `run_read` and `run_write`, which call any other: a client can allow the first without asking. `guide` with `topic` explains a command or a tool, by its name or
by a word such as `staccato`, and `list` names them all. Use `new`, `open` or `import` to select a project. Tools return JSON using the `clefcore-answer/1` schema.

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
string numbers, and MusicXML export writes them back. Its report names the notes and signs that it changed or left out, and `--strict`
refuses a file that loses any of them. Fonts and page positions are left out without a mention. [Import and export](docs/Import-export.md) has the details.

## Documentation

<div align="center">

| For | Pages |
|:---|:---|
| Learning | [Getting started](docs/Getting-started.md) · [Bar text](docs/Bar-text.md) · [Illustrated examples](docs/Examples.md) · [Workflows](docs/Workflows.md) |
| Looking things up | [Commands](docs/Commands.md) · [Invariants](docs/Invariants.md) · [Playback](docs/Playback.md) · [History](docs/History.md) · [Views](docs/Views.md) |
| Interfaces | [CLI](docs/CLI.md) · [Python API](docs/Python-API.md) · [MCP](docs/MCP.md) · [Agents](docs/Agents.md) · [Tool calling](docs/Tool-calling.md) · [Answers](docs/Answers.md) · [Build on Clefcore](docs/Embedding.md) |
| Exchanging scores | [Import and export](docs/Import-export.md) · [music21, Verovio and partitura](docs/Other-libraries.md) |
| Internals | [Model](docs/Model.md) · [Files](docs/Files.md) · [Performance](docs/Performance.md) |

</div>

The [documentation home](docs/Home.md) says what each page is for. `docs/` also opens as an Obsidian vault.

## Contributing

Issues and pull requests are welcome, from people and from agents. [Contributing](CONTRIBUTING.md) covers the package layout, the
tests and the benchmarks.

```bash
python -m pip install -e ".[test]"
python -m pytest -q
```

## Licence

MIT. See [LICENSE](LICENSE), the [distribution notices](NOTICE.md) and
[security and private reporting](SECURITY.md).
