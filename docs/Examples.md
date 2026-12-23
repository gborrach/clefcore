# Examples

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Each example creates its own project. Run each Python block independently in
an empty directory with Clefcore installed. With the optional `[render]` extra,
call `score.render("example.png")` at the end of any example to draw the result.

In the bars, `11` is staff 1, voice 1. A piano has `R1` and `R2` for the right hand and `L1` for the left.

## Chords and polyphony

A chord and a second voice share the right-hand staff.

```python
from clefcore import Project

score = Project.new("voices.clef", bars=1)
score.write("R1 b1: C5+E5+G5/2 D5+F5\nR2 b1: G4/4 A4 B4/2")
```

<p align="center"><img src="assets/examples/voices.png" width="376" alt="Piano chords above an independent lower voice"></p>

## Ties and slurs

A tied note crosses the bar line under a phrase slur.

```python
from clefcore import Project

score = Project.new("ties.clef", parts="violin", bars=2)
score.write("11 b1: C5/2 D5 | D5/4 E5 G5/2")
score.edit(["tie 11/b1.3:D5", "slur 11/b1.1 b2.3"])
```

<p align="center"><img src="assets/examples/ties.png" width="560" alt="Tied D across the bar line and a slur over the phrase"></p>

## Grace notes

An acciaccatura leads into the second beat.

```python
from clefcore import Project

score = Project.new("grace.clef", parts="violin", bars=1)
score.write("11 b1: C5/4 D5 E5/2")
score.edit(["grace 11/b1.2 E5"])
```

<p align="center"><img src="assets/examples/grace.png" width="354" alt="Small slashed grace note before D"></p>

## Tuplets

Three triplet eighths occupy the first beat.

```python
from clefcore import Project

score = Project.new("tuplets.clef", parts="violin", bars=1)
score.write("11 b1: C5/12 D5 E5 G5/4 E5/2")
```

<p align="center"><img src="assets/examples/tuplets.png" width="386" alt="Triplet eighth notes followed by longer notes"></p>

## Dynamics and hairpins

A crescendo connects piano to forte.

```python
from clefcore import Project

score = Project.new("dynamics.clef", parts="violin", bars=2)
score.write("11 b1: C5/4 D5 E5 F5 | G5/1")
score.edit(["dyn 11/b1.1 p", "cresc 11/b1.1 b2.1", "dyn 11/b2.1 f"])
```

<p align="center"><img src="assets/examples/dynamics.png" width="544" alt="Crescendo hairpin from piano to forte"></p>

## Transposition

Transpose a written melody up a major second.

```python
from clefcore import Project

score = Project.new("transpose.clef", parts="violin", bars=1)
score.write("11 b1: C5/4 D5 E5/2")
score.edit(["transpose 11/b1 up M2"])
```

<p align="center"><img src="assets/examples/transpose.png" width="354" alt="Melody transposed to D, E and F sharp"></p>

## Repeat and volta

Play bars 1, 2, 1, 3. The second pass skips the first ending.

```python
from clefcore import Project

score = Project.new("repeat.clef", parts="violin", bars=3)
score.write("11 b1: C5/1 | D5/1 | E5/1")
score.edit(["repeat b1-b2", "volta b2 1", "volta b3 2"])
```

<p align="center"><img src="assets/examples/repeat.png" width="640" alt="First and second endings over a repeated passage"></p>

<!-- pages -->

---

← [Bar text](Bar-text.md) · [Documentation](Home.md) · [Commands](Commands.md) →
