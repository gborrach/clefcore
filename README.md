<h1 align="center"><img src="https://raw.githubusercontent.com/gborrach/clefcore/main/docs/assets/clefcore-logo.png" alt="clefcore" width="480"></h1>

<p align="center"><strong>Write, edit and verify music scores from code.</strong><br>
A lightweight music notation engine with version history for agents and programs.</p>

<p align="center">
  <a href="https://pypi.org/project/clefcore/"><img src="https://img.shields.io/pypi/v/clefcore" alt="PyPI version"></a>
  <a href="https://github.com/gborrach/clefcore/actions/workflows/ci.yml"><img src="https://github.com/gborrach/clefcore/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/gborrach/clefcore/blob/main/LICENSE"><img src="https://img.shields.io/pypi/l/clefcore" alt="MIT licence"></a>
  <a href="https://pypi.org/project/clefcore/"><img src="https://img.shields.io/pypi/pyversions/clefcore" alt="Python versions"></a>
</p>

<p align="center"><kbd>Python 3.10+</kbd> <kbd>MIT</kbd> <kbd>Zero core dependencies</kbd> <kbd>MusicXML 4.0</kbd> <kbd>MCP</kbd></p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#highlights">Highlights</a> ·
  <a href="#install">Install</a> ·
  <a href="#features">Features</a> ·
  <a href="#python-api">Python API</a> ·
  <a href="#mcp-server">MCP</a> ·
  <a href="#documentation">Docs</a>
</p>

Write a bar of violin music, copy it and transpose the second bar up a perfect fourth.

```python
from clefcore import Project

score = Project.new("song.clef", parts="violin", bars=2)
score.write("b1 | 11: 1 G4 1/4; 2 A4 1/4; 3 B4 1/2")
score.edit(["copy b1 to b2", "transpose b2 up P4"])
```

<p align="center"><img src="https://raw.githubusercontent.com/gborrach/clefcore/main/docs/assets/violin-example.png" alt="Two violin bars in 4/4. G4, A4, B4 followed by C5, D5, E5. Each bar has two quarter notes and a half note." width="540"></p>

## Highlights

- **Zero core dependencies.** Write, edit and export scores using the Python standard library.
- **Atomic edits.** Clefcore validates each batch. If a command fails, the score stays unchanged.
- **Version history.** Inspect changes by bar, tag versions and undo edits in one `.clef` file.

<!-- clefcore:highlights:start -->
**Piano · 800 bars · 14,400 events per input score**

### Project operations

| Operation | Median time | Peak Python memory |
|:---|---:|---:|
| Open an existing project | 49.4 ms | 18.6 MB |
| Write 800 bars to an empty project | 433.6 ms | 25.6 MB |
| Validate the loaded score | 13.9 ms | 4.7 MB |
| Save the loaded project | 24.7 ms | 3.3 MB |
| Open, edit and save a new version | 125.7 ms | 21.4 MB |

### Score editing in memory

| Operation | Median time | Peak Python memory |
|:---|---:|---:|
| Change one dynamic and validate | 19.2 ms | 4.7 MB |
| Find all C4 notes | 8.5 ms | 0.6 MB |
| Transpose the whole score up a major second | 133.3 ms | 20.2 MB |
| Copy the first 8 bars over the last 8 | 24.7 ms | 5.3 MB |
| Compare two versions | 2.2 ms | 2.3 MB |
| Merge two independent edits against a common base | 22.7 ms | 10.2 MB |
| Join two scores end to end | 88.0 ms | 19.7 MB |
| Combine two scores as separate parts | 83.3 ms | 15.8 MB |

### Import and export

| Operation | Median time | Peak Python memory |
|:---|---:|---:|
| Read a MusicXML file | 299.8 ms | 25.1 MB |
| Generate MusicXML in memory | 41.2 ms | 9.4 MB |
| Generate MIDI in memory | 23.0 ms | 10.7 MB |

Times are medians of 7 runs. Each memory peak measures Python allocations
during that operation in a separate run with `tracemalloc`.
<!-- clefcore:highlights:end -->

Measured on an Apple M5 with 16 GB of RAM, macOS 27.3 and Python 3.15.3.

Reproduce these measurements with [`python benchmarks/highlights.py`](https://github.com/gborrach/clefcore/blob/main/benchmarks/highlights.py).

## Install

Install the latest prerelease from [PyPI](https://pypi.org/project/clefcore/) with Python 3.10 or later.

```bash
python -m pip install --pre clefcore
clefcore --version
```

To install the [first alpha](https://github.com/gborrach/clefcore/releases/tag/v0.1.0a1), run
`python -m pip install clefcore==0.1.0a1`. To install from a local checkout, run
`python -m pip install .` in the repository root.

Project files, commands and APIs may evolve during the alpha series.
Keep a copy of original scores and check import diagnostics before editing.

To reproduce the violin image, install the [render extra](#optional-extras) and run
`score.render("violin-example.png")` after the opening example.

```bash
python -m pip install --pre "clefcore[render]"
```

## Quick start

### Create a four-bar waltz

```bash
clefcore new waltz.clef --parts piano --meter 3/4 --key D --bars 4 --title "Waltz" --tempo "120"
```

### Write the first bar and continue the melody

`R1` and `L1` are the first voices of the right and left hands. Each item gives a beat,
a pitch or chord and a duration in whole notes. For example, `1 F#5 1/4` places a quarter
note on beat one.

```bash
clefcore write waltz.clef 'b1 | R1: 1 F#5 1/4; 2 A5 1/4; 3 D6 1/4 | L1: 1 D3 1/4; 2 A3+D4+F#4 1/2'
clefcore append waltz.clef R1 'E5 1/2.; D5 1/4; C#5 1/8; B4 1/8; A4 1/2'
```

### Add marks and inspect the score

```bash
clefcore edit waltz.clef 'dyn b1.1 p' 'slur R1/b1.1 b2.1' 'barline b4 final'
clefcore show waltz.clef --marks
```

```
b1 | R1: 1 F#5 1/4; 2 A5 1/4; 3 D6 1/4 | L1: 1 D3 1/4; 2 A3+D4+F#4 1/2
b2 | R1: 1 E5 1/2. | L1: 1 R 1/2.
b3 | R1: 1 D5 1/4; 2 C#5 1/8; 2+1/8 B4 1/8; 3 A4~ 1/4 | L1: 1 R 1/2.
b4 | R1: 1 A4 1/4; 2 r 1/4; 3 r 1/4 | L1: 1 R 1/2.
dyn R/b1.1 p
slur R1/b1.1 b2.1
```

`append` splits the final A4 across bars 3 and 4. The `~` shows the tie.

### Review a change and export

```bash
clefcore edit waltz.clef 'transpose b1-b4 up M2'
clefcore log waltz.clef
clefcore diff waltz.clef 3 4
clefcore undo waltz.clef
clefcore export waltz.clef waltz.musicxml
```

The transposition creates version 4. Undo restores the music from version 3 as a new
version. Open the exported MusicXML in a notation program to finish the engraving.

## Features

| Area | Capabilities |
|---|---|
| Notation | Multiple parts, up to four voices per staff, chords, tuplets, grace notes, ties and slurs |
| Expression | Dynamics, hairpins, ornaments, articulations, pedal, fingering and lyrics |
| Structure | Pickups, meter and key changes, repeats, voltas, jumps, system and page breaks |
| Editing | Transpose, copy between instruments, replace pitches, regroup durations and unfold repeats |
| Views | What is written, seen and heard, as JSON with shared note ids that edit commands accept |
| Playback | Repeats, dynamics, tempo lines, grace notes, trills, mordents, turns, tremolos and arpeggios in MIDI |
| History | Diff, blame, tags, restore, undo, redo and merge |
| Combining | Join scores end to end or overlay them as separate parts |
| Verification | Validate edits and compare notes and durations against a reference, bar by bar |
| Formats | MusicXML and MXL, MIDI, Humdrum `**kern` export and lossless `.cleft` text |

## Command line

Use `--json` on project commands for structured output and `clefcore guide` for the full command syntax.
`clefcore guide --list` names every command and `clefcore guide slur` explains one.
To check the waltz export, compare it with the original project. You can also import the file into a fresh project.

```bash
clefcore compare waltz.clef waltz.musicxml --json
clefcore import waltz.musicxml check.clef
```

## Python API

Open the project from the [quick start](#quick-start), inspect the first bar and export MIDI.
Instance methods return JSON-ready dictionaries.

```python
from clefcore import Project

waltz = Project.open("waltz.clef")
print(waltz.show("b1")["text"])
waltz.export("waltz.mid")
```

## MCP server

`clefcore mcp` runs locally over standard input and output. Add this entry to your MCP client.

```json
{
  "mcpServers": {
    "clefcore": { "command": "clefcore", "args": ["mcp"] }
  }
}
```

Start with `guide`: `list` names every tool and edit command, and `topic` explains one. Then use
`new`, `open` or `import` to select a project. Tools return JSON using the `clefcore/1` schema. Edit
errors identify the failing command and suggest a correction.

## Optional extras

Replace `[render]` in the [installation command](#install) with the extra you need.

| Extra | Adds |
|---|---|
| `[import]` | Import ABC, `**kern`, MEI and other formats through music21 |
| `[render]` | Render bars as SVG or PNG, create PDF proofs and export MEI with Verovio, resvg and Pillow |
| `[align]` | Align a MIDI performance to a score and inspect timing and note differences with NumPy |
| `[match]` | Read and write performance alignment files with partitura |

Two integrations use locally installed applications. MuseScore 4 can engrave a PDF with
`clefcore proof waltz.clef proof.pdf --engine musescore`. Audiveris 5.4 or later
can read scanned music with `clefcore import scan.pdf scan.clef`.

## Documentation

Browse the [documentation](https://github.com/gborrach/clefcore/blob/main/docs/Home.md) on GitHub or open `docs/` as an Obsidian vault.

| Goal | Guide |
|---|---|
| Create a first score | [Getting started](https://github.com/gborrach/clefcore/blob/main/docs/Getting-started.md) |
| See notation with its source code | [Illustrated examples](https://github.com/gborrach/clefcore/blob/main/docs/Examples.md) |
| Choose an interface | [CLI](https://github.com/gborrach/clefcore/blob/main/docs/CLI.md) · [Python API](https://github.com/gborrach/clefcore/blob/main/docs/Python-API.md) · [MCP](https://github.com/gborrach/clefcore/blob/main/docs/MCP.md) |
| Correct a score, review a scan or edit many files | [Workflows](https://github.com/gborrach/clefcore/blob/main/docs/Workflows.md) |
| Exchange scores | [Import and export](https://github.com/gborrach/clefcore/blob/main/docs/Import-export.md) |
| Use a score in other Python libraries | [Work with music21, Verovio and partitura](https://github.com/gborrach/clefcore/blob/main/docs/Other-libraries.md) |
| Understand the score model | [Model](https://github.com/gborrach/clefcore/blob/main/docs/Model.md) |
| Write notes and address a beat | [Bar text](https://github.com/gborrach/clefcore/blob/main/docs/Bar-text.md) |
| Find an edit command | [Commands](https://github.com/gborrach/clefcore/blob/main/docs/Commands.md) |
| Understand validation | [Invariants](https://github.com/gborrach/clefcore/blob/main/docs/Invariants.md) |
| Check MIDI playback | [Playback](https://github.com/gborrach/clefcore/blob/main/docs/Playback.md) |
| Inspect project and text formats | [Files](https://github.com/gborrach/clefcore/blob/main/docs/Files.md) |
| Measure time and memory | [Performance](https://github.com/gborrach/clefcore/blob/main/docs/Performance.md) |
| Explore the code or contribute | [Contributing](https://github.com/gborrach/clefcore/blob/main/CONTRIBUTING.md) |

## Development

From a local checkout, install the test dependencies and run the tests.

```bash
python -m pip install -e ".[test]"
python -m pytest -q
```

Optional checks use music21 for note comparisons and xmllint for MusicXML 4.0 validation.
Run `tools/fetch_musicxml_xsd.sh` once to download and verify the schema.

### Benchmarks

```bash
python benchmarks/run.py --check
python benchmarks/run.py --analysis
python benchmarks/highlights.py --update
```

`--check` compares synthetic piano and orchestra scores against the [performance targets](https://github.com/gborrach/clefcore/blob/main/benchmarks/targets.json).
`--analysis` reports per-operation timings and memory in JSON. The Highlights script prints
Markdown. With `--update`, it also refreshes the marked block above. Keep machine details
outside the markers.

## Licence

MIT. See [LICENSE](https://github.com/gborrach/clefcore/blob/main/LICENSE).

See [distribution notices](https://github.com/gborrach/clefcore/blob/main/NOTICE.md) and [security and private reporting](https://github.com/gborrach/clefcore/blob/main/SECURITY.md).
