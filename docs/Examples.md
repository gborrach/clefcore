# Examples

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Each example creates its own project. Run each Python block independently in
an empty directory with Clefcore installed. With the optional `[render]` extra,
call `score.render("example.png")` at the end of any example to draw the result.

## Chords and polyphony

A chord and a second voice share the right-hand staff.

```python
from clefcore import Project

score = Project.new("voices.clef", bars=1)
score.write("b1 | R1: 1 C5+E5+G5 1/2; 3 D5+F5 1/2 | R2: 1 G4 1/4; 2 A4 1/4; 3 B4 1/2")
```

![Piano chords above an independent lower voice](assets/examples/voices.png)

## Ties and slurs

A tied note crosses the bar line under a phrase slur.

```python
from clefcore import Project

score = Project.new("ties.clef", parts="violin", bars=2)
score.write("b1 | 11: 1 C5 1/2; 3 D5 1/2\nb2 | 11: 1 D5 1/4; 2 E5 1/4; 3 G5 1/2")
score.edit(["tie 11/b1.3:D5", "slur 11/b1.1 b2.3"])
```

![Tied D across the bar line and a slur over the phrase](assets/examples/ties.png)

## Grace notes

An acciaccatura leads into the second beat.

```python
from clefcore import Project

score = Project.new("grace.clef", parts="violin", bars=1)
score.write("b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2")
score.edit(["grace 11/b1.2 E5"])
```

![Small slashed grace note before D](assets/examples/grace.png)

## Tuplets

Three triplet eighths occupy the first beat.

```python
from clefcore import Project

score = Project.new("tuplets.clef", parts="violin", bars=1)
score.write("b1 | 11: 1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/12; 2 G5 1/4; 3 E5 1/2")
```

![Triplet eighth notes followed by longer notes](assets/examples/tuplets.png)

## Dynamics and hairpins

A crescendo connects piano to forte.

```python
from clefcore import Project

score = Project.new("dynamics.clef", parts="violin", bars=2)
score.write("b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4\nb2 | 11: 1 G5 1/1")
score.edit(["dyn 11/b1.1 p", "cresc 11/b1.1 b2.1", "dyn 11/b2.1 f"])
```

![Crescendo hairpin from piano to forte](assets/examples/dynamics.png)

## Transposition

Transpose a written melody up a major second.

```python
from clefcore import Project

score = Project.new("transpose.clef", parts="violin", bars=1)
score.write("b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2")
score.edit(["transpose 11/b1 up M2"])
```

![Melody transposed to D, E and F sharp](assets/examples/transpose.png)

## Repeat and volta

Play bars 1, 2, 1, 3. The second pass skips the first ending.

```python
from clefcore import Project

score = Project.new("repeat.clef", parts="violin", bars=3)
score.write("b1 | 11: 1 C5 1/1\nb2 | 11: 1 D5 1/1\nb3 | 11: 1 E5 1/1")
score.edit(["repeat b1-b2", "volta b2 1", "volta b3 2"])
```

![First and second endings over a repeated passage](assets/examples/repeat.png)

<!-- pages -->

---

← [Getting started](Getting-started.md) · [Documentation](Home.md) · [Workflows](Workflows.md) →
