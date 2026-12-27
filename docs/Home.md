# Clefcore documentation

<!-- nav -->
**Home** · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

<p align="center"><img src="assets/figures/logo-card.png" alt="clefcore" width="480"></p>

Clefcore is an engine for programs and agents, and not a notation application. It applies a batch of edits whole or not at all, shows
what changed in each bar with `diff`, and checks a score against another one with `compare`. The score and its history are in one
`.clef` file, or in memory. Music is written in plain text, in the same way from the command line, Python or an agent.

```
R1 b1: F#5/4 A5 D6
L1 b1: D3/4 A3+D4+F#4/2
```

<p align="center"><img src="assets/figures/bar-text.png" width="560" alt="A bar for piano, with the name and length of each note at its beat. Right hand: F sharp 5, A5 and D6, a quarter note each. Left hand: D3, a quarter note, and the chord A3, D4, F sharp 4, a half note."></p>

New here? Read [Getting started](Getting-started.md), then [Bar text](Bar-text.md), and keep [Commands](Commands.md) open
while you edit.

These pages describe the `main` branch. The [changelog](../CHANGELOG.md) lists under *Unreleased* what is not on PyPI yet.

## Learn

<div align="center">

| Page | What it gives you |
|:---|:---|
| [Getting started](Getting-started.md) | A first piano score, from an empty project to MusicXML |
| [Bar text](Bar-text.md) | How to write beats, chords and lengths, with the grammar |
| [Examples](Examples.md) | Chords, ties, grace notes, tuplets and repeats, each with its code and its engraving |
| [Workflows](Workflows.md) | Five jobs from start to end: correct a score, review a scan, write a cadenza, print a meter or a key again, edit many files |

</div>

## Look up

<div align="center">

| Page | What it answers |
|:---|:---|
| [Commands](Commands.md) | Which edit command do I need, and how is it written? |
| [Invariants](Invariants.md) | Why was my edit rejected? |
| [Playback](Playback.md) | What will MIDI play for a repeat, a trill or a fermata? |
| [History](History.md) | How do I compare, undo, restore and merge versions? |
| [Views](Views.md) | How do I read what is written, seen and heard, and change a note by its id? |
| [Import and export](Import-export.md) | Which formats are there, and what does an import lose? |
| [Other libraries](Other-libraries.md) | How does a score move to music21, Verovio or partitura and back? |

</div>

## Interfaces

<div align="center">

| Page | For |
|:---|:---|
| [CLI](CLI.md) | A terminal or a shell script, with JSON output and exit codes |
| [Python API](Python-API.md) | Scripts that work with project files |
| [Agents](Agents.md) | The agent that you use: the steps for each one, and which were tried |
| [MCP](MCP.md) | An agent, through a local server |
| [Tool calling](Tool-calling.md) | A program that calls a model through its API, without MCP |
| [Build on Clefcore](Embedding.md) | A program of your own: a complete example, several programs on one score, and the names in Python, the command line and MCP |
| [Answers](Answers.md) | The fields of every answer, for a program that reads them |

</div>

## Internals

<div align="center">

| Page | Holds |
|:---|:---|
| [Model](Model.md) | The immutable score: ticks, events, note heads, ids and indexes |
| [Files](Files.md) | The project archive, its history of patches and the compatibility rules |
| [Performance](Performance.md) | The benchmarks and how to repeat them |

</div>

## Built-in features and integrations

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

Clefcore does not synthesise sound, compose music or offer a graphical editor.

The names in brackets are [optional extras](../README.md#optional-extras).

## Contribute

[Contributing](../CONTRIBUTING.md) covers the package layout, the tests and pull requests.

<!-- pages -->

---

[Documentation](Home.md) · [Getting started](Getting-started.md) →
