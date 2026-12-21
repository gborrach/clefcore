# Getting started

<!-- nav -->
[Home](Home.md) · **Getting started** · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Install Clefcore from the repository root in a Python environment.

```bash
python -m pip install .
```

For a published alpha, use `python -m pip install --pre clefcore` in a fresh environment.
Check the installed version with `clefcore --version`.

Open an empty working directory and create a two-bar piano project.

```bash
clefcore new song.clef --bars 2 --parts piano --meter 4/4
```

Write the right hand in the first bar and fill the remaining beats with rests.

```bash
clefcore write song.clef 'b1 | R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4' --fill
```

The first number is the beat, followed by a pitch and the length as a fraction of a whole note.
Here `R1` means the first voice in the right hand. `--fill` supplies the last quarter rest.

Add a dynamic and a slur as one edit batch.

```bash
clefcore edit song.clef 'dyn R1/b1.1 p' 'slur R1/b1.1 b1.3'
```

Inspect the bar, validate the score and export MusicXML. The first line of `show`
contains the three notes and a rest. The following lines list the dynamic and slur.

```bash
clefcore show song.clef b1 --marks
clefcore check song.clef
clefcore export song.clef song.musicxml
```

Open `song.musicxml` in your notation editor and keep `song.clef` for the history.
Try the [illustrated examples](Examples.md) next.

Use `clefcore guide` for syntax. See [CLI](CLI.md), [Bar text](Bar-text.md)
and [Commands](Commands.md) for details.

<!-- pages -->

---

← [Home](Home.md) · [Documentation](Home.md) · [Examples](Examples.md) →
