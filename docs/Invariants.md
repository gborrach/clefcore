# Invariants

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

[Validation](../src/clefcore/score/validate.py) runs on the proposed score before a batch
is committed. A warning lets the edit proceed. An error rejects the whole batch.

```mermaid
flowchart LR
    A[Current score] --> B[Apply commands in order]
    B --> C{Valid result?}
    C -->|No| D[Report errors and keep original]
    C -->|Yes| E{Changed and saving?}
    E -->|Yes| F[Commit one version]
    E -->|No| G[No new version]
```

## Musical checks

- every time is an `int` number of ticks, and a beat of every meter is whole ticks;
- bars are contiguous and fit their meter; short bars may occur anywhere;
- voice 1 fills every bar, and any other voice fills the bars it appears in, without gaps or
  overlaps;
- every length can be written as one note value, with dots and nested tuplets to any depth,
  and no event crosses a bar line;
- a tie reaches the same pitch at the source event's end in the selected staff and voice.
  A tie can cross staves or voices when its destination is explicit;
- spans start before they end, on existing staves, and slurs, glissandos and trill lines start
  and end on notes. A slur starting on a grace group may end on the principal note at the same onset;
- ids are unique; marks, dynamics, chord symbols, bar lines, groups, voltas and jumps are known
  values.

## Example of a rejected batch

The second command writes a whole note and then a quarter note on beat 2, inside it.

```bash
clefcore new song.clef --parts violin --bars 1
```

```bash
clefcore edit song.clef 'dyn b1.1 p' 'write b1 | 11: 1 C5 1; 2 D5 1/4'
```

```
error: the result is not valid: violin.11 b1: the note at beat 2 overlaps the note before it
  command 2: write b1 | 11: 1 C5 1; 2 D5 1/4
  suggestion: start it where the previous note ends, shorten that note, or write another voice
```

Nothing is written, not even the dynamic. A quarter note and a dotted half fill the bar. `--dry-run` shows the result
without saving it.

```bash
clefcore edit song.clef 'dyn b1.1 p' 'write b1 | 11: 1 C5 1/4; 2 D5 1/2.' --dry-run
```

Related: [Model](Model.md), [Bar text](Bar-text.md), [Commands](Commands.md).

<!-- pages -->

---

← [Commands](Commands.md) · [Documentation](Home.md) · [Workflows](Workflows.md) →
