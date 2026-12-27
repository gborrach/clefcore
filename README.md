<h1 align="center"><img src="docs/assets/figures/logo-card.png" alt="clefcore" width="480"></h1>

<p align="center"><strong>Write, edit and verify music scores from code.</strong><br>
Sheet music as compact text, for AI agents and programs.</p>

<p align="center">
  <a href="https://pypi.org/project/clefcore/"><img src="https://img.shields.io/pypi/v/clefcore" alt="PyPI version"></a>
  <a href="https://github.com/gborrach/clefcore/actions/workflows/ci.yml"><img src="https://github.com/gborrach/clefcore/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/pypi/l/clefcore" alt="MIT licence"></a>
  <a href="https://pypi.org/project/clefcore/"><img src="https://img.shields.io/pypi/pyversions/clefcore" alt="Python versions"></a>
</p>

<p align="center">
  <a href="#why-clefcore">Why</a> ·
  <a href="#install">Install</a> ·
  <a href="#use-it-from">Use it from</a> ·
  <a href="#why-you-can-trust-an-edit">Trust</a> ·
  <a href="#what-it-covers-and-what-it-loses">Coverage</a> ·
  <a href="#documentation">Docs</a>
</p>

## Why Clefcore

Notation programs are made for a person at a screen. An agent or a script has only the file, and a MusicXML file spends thousands of characters on a few bars.
Clefcore turns the score into short lines of text that they can read and edit. It checks every edit and writes MusicXML that notation programs open.

<p align="center"><img src="docs/assets/figures/demo.gif" alt="Demo without sound, in five requests to an agent that runs clefcore. It writes the opening theme of Haydn's Trumpet Concerto, adds the string parts on a piano, then dynamics, slurs and staccato, and changes the trumpet in C into a trumpet in E flat. Each command prints the version it made, and the score below changes. At the end clefcore exports a MusicXML and a MIDI file, which other applications draw and play." width="700"></p>

## A score as text

Import [`waltz.musicxml`](docs/assets/examples/waltz.musicxml), four bars for piano, and read it:

```bash
clefcore import waltz.musicxml waltz.clef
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

A line is a hand, and `|` divides the bars. `F#5/4` is a quarter note, and the next notes keep its length. These notes and signs take 172 characters. The MusicXML
file, which also holds the title, the tempo, the key and the meter, takes 6,224.

Lower the note of bar 2, add a dynamic, and see what changed:

```bash
clefcore edit waltz.clef 'pitch R1/b2.1:G5 E5' 'dyn b2.1 mf' --diff
```

```
version 1: changed bars 2
- R1 b2: G5/2.
+ R1 b2: E5/2.
+ dyn R/b2.1 mf
```

<p align="center"><img src="docs/assets/figures/score-diff.png" alt="Bar 2 of the waltz before and after the edit. Before, the right hand has G5, in orange. After, it has E5 and the dynamic mf, in teal." width="700"></p>

## Install

```bash
python -m pip install clefcore
```

Python 3.10 or later, and no other library. Clefcore is in beta: files, commands and APIs may still change, so keep a copy of your original scores.

### Optional extras

Drawing, other file formats and performance alignment need the libraries listed in [integrations](#built-in-features-and-integrations), for example `python -m pip install "clefcore[render,import]"`.

## Use it from

### An agent

Add the local MCP server to your client. [Agents](docs/Agents.md) has the steps for each one.

```json
{
  "mcpServers": {
    "clefcore": { "command": "clefcore", "args": ["mcp"] }
  }
}
```

A program that calls a model itself can use the same tools [without MCP](docs/Tool-calling.md).

### Python

```python
from clefcore import Project

score = Project.import_file("waltz.musicxml", "higher.clef")
score.edit(["transpose b1-b4 up M2"])
print(score.show("b1")["text"])
```

```
R1 b1: G#5/4 B5 E6
L1 b1: E3/4 B3+E4+G#4/2
```

[Build on Clefcore](docs/Embedding.md) has a complete program.

### The command line

The commands above work in any terminal or script, and `--json` gives answers for a program. `clefcore guide slur` explains one command, and
`clefcore guide --list` names them all.

## Why you can trust an edit

- **Whole or nothing.** If one command fails or the result breaks a rule of notation, the score stays as it was.
- **Visible.** `--dry-run --diff` shows a change before it is saved, and `diff` shows it bar by bar afterwards.
- **Reversible.** Every edit is a version in the `.clef` file, and `undo` takes it back.
- **Comparable.** `compare` lists the notes, signs and texts that differ from another score, such as the original.
- **Limited, when you ask.** With `--only-bars`, an edit that would reach other bars is refused:

```bash
clefcore edit waltz.clef 'dyn b2.1 f' 'key b2 G' --only-bars b2
```

```
error: b3 (the key) is outside bars b2 and would change, so nothing was applied
  command 2: key b2 G
  suggestion: keep to the limit, or give a wider one with `--only-bars` and `--only-parts`
```

A key holds until the next one, so bar 3 would change too.

## What it covers and what it loses

<div align="center">

| Area | What there is |
|:---|:---|
| Notation | Any number of parts, up to four voices per staff, chords, tuplets, grace notes, ties, slurs, repeats and percussion |
| Expression | Dynamics, hairpins, articulations, ornaments, pedal, fingering, chord symbols, figured bass and lyrics |
| Editing | Transpose, copy between instruments, replace pitches, join scores and merge versions |
| Playback | MIDI with repeats, dynamics, tempo changes and ornaments |
| Speed | Opens, edits and saves an 800-bar piano score in under 0.2 seconds on an Apple M5 ([measurements](docs/Performance.md#results)) |

</div>

MusicXML has more than Clefcore can hold. Import keeps many elements that it does not understand, such as string numbers, and export writes them back. The report
names the notes and signs that were changed or left out, and `--strict` refuses a file that loses any of them. Fonts and page positions are left out without a
mention. [Import and export](docs/Import-export.md) has the details.

### Built-in features and integrations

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
