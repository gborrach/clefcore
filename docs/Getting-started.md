# Getting started

<!-- nav -->
[Home](Home.md) · **Getting started** · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Clefcore needs Python 3.10 or later. It is in alpha, so ask pip for prereleases.

```bash
python -m pip install --pre clefcore
clefcore --version
```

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

Read the bar back. The first line holds the three notes and a rest. The others list the dynamic and the slur.

```bash
clefcore show song.clef b1 --marks
```

```
b1 | R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 r 1/4 | L1: 1 R 1
dyn R/b1.1 p
slur R1/b1.1 b1.3
```

Validate the score and export MusicXML.

```bash
clefcore check song.clef
clefcore export song.clef song.musicxml
```

Open `song.musicxml` in your notation editor and keep `song.clef` for the history.
Read [Bar text](Bar-text.md) next, to write chords, ties and other rhythms.

`clefcore guide` prints the whole syntax. [Commands](Commands.md) lists every edit command and [CLI](CLI.md) every operation.

<!-- pages -->

---

[Documentation](Home.md) · [Bar text](Bar-text.md) →
