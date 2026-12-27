# Getting started

<!-- nav -->
[Home](Home.md) · **Getting started** · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Write a short piano score, check it and open it in your notation editor.

Clefcore needs Python 3.10 or later. It is in beta.

```bash
python -m pip install clefcore
clefcore --version
```

Open an empty working directory and create a two-bar piano project.

```bash
clefcore new song.clef --bars 2 --parts piano --meter 4/4
```

Write the right hand in the first bar and fill the remaining beats with rests.

```bash
clefcore write song.clef 'R1 b1: C5/4 D5 E5' --fill
```

`R1` means the first voice in the right hand, and `b1` the bar where the line starts. A length follows its note: `/4` is a
quarter, and it holds until the next length in the bar. `--fill` supplies the last quarter rest.

Add a dynamic and a slur as one edit batch.

```bash
clefcore edit song.clef 'dyn R1/b1.1 p' 'slur R1/b1.1 b1.3'
```

Read the bar back, with a line for each voice. The last lines list the dynamic and the slur.

```bash
clefcore show song.clef b1 --marks
```

```
R1 b1: C5/4 D5 E5 r
L1 b1: R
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
