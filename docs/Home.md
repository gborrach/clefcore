# Clefcore documentation

<!-- nav -->
**Home** · [Getting started](Getting-started.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

<p align="center"><img src="assets/clefcore-logo.png" alt="clefcore" width="320"></p>

Write music in plain text, validate each change and keep the score and its history in one
`.clef` file. Use the same editing language from the command line, Python or an MCP client.

## Start with a score

Follow [Getting started](Getting-started.md) to create and export a piano score.
Try the [illustrated examples](Examples.md) for chords, ties, grace notes and repeats.
The [violin example](../README.md) shows how a single edit copies and transposes a melody.

<p align="center"><img src="assets/violin-example.png" width="480" alt="G4, A4, B4 followed by the same phrase a perfect fourth higher, C5, D5, E5."></p>

## Choose a path

| I want to… | Read |
|---|---|
| Write a melody | [Bar text](Bar-text.md) for beats, chords and durations |
| Change a score | [Commands](Commands.md) for selections, edits and marks |
| Understand a rejected edit | [Invariants](Invariants.md) for the checks on each batch |
| Predict what I will hear | [Playback](Playback.md) for repeats, dynamics and timing |
| Correct a score, review a scan or edit many files | [Workflows](Workflows.md) for each job from start to end |
| Exchange scores | [Import and export](Import-export.md) for formats and loss reports |
| Use a score in other Python libraries | [Work with music21, Verovio and partitura](Other-libraries.md) |
| Measure speed and memory | [Performance](Performance.md) for repeatable benchmarks |
| Inspect the data | [Model](Model.md) for events and [Files](Files.md) for history |

## Interfaces

- [Command line](CLI.md) for terminal use and JSON output
- [Python API](Python-API.md) for scripts that work with project files
- [MCP server](MCP.md) for a local session with an agent

## Work on Clefcore

Run `clefcore guide` for the editing syntax in your terminal. See
[Contributing](../CONTRIBUTING.md) for the package layout, tests and pull requests.

<!-- pages -->

---

[Documentation](Home.md) · [Getting started](Getting-started.md) →
