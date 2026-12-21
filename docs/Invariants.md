# Invariants

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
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

Suppose a violin part has one bar in 4/4. The batch `dyn b1.1 p` followed by
`write b1 | 11: 1 C5 1; 2 D5 1/4` overlaps a whole note with a quarter note.
The dynamic is discarded too. Replace the second command with
`write b1 | 11: 1 C5 1/4; 2 D5 1/2.` to fill the bar exactly.
Use `clefcore edit FILE --dry-run` with the commands to preview the result.

Related: [Model](Model.md), [Bar text](Bar-text.md), [Commands](Commands.md).

<!-- pages -->

---

← [Model](Model.md) · [Documentation](Home.md) · [Playback](Playback.md) →
