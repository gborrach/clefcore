# Invariants

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

What Clefcore checks before it saves an edit, and why it refuses one.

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
- bars are contiguous and fit their meter; short bars may occur anywhere, and a bar without a meter has any length;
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

## Repairs

`--only-bars` and `--only-parts` say what may change. If anything else would, nothing is written, and the message names the command and the first place:

```bash
clefcore new longer.clef --parts violin --bars 4
```

```bash
clefcore edit longer.clef 'dyn b2.1 p' 'dyn b4.1 f' --only-bars b1-b2
```

```
error: b4 of violin (a sign or a text) is outside bars b1-b2 and would change, so nothing was applied
  command 2: dyn b4.1 f
  suggestion: keep to the limit, or give a wider one with `--only-bars` and `--only-parts`
```

A sign counts where it stands and as far as it goes. A meter, a key, a clef or an instrument counts as long as it holds, and a bar that comes or goes moves the
later ones. A tempo and a dynamic count where they stand. A text of the score, or a bar line when parts are given, belongs to no single part and is refused.

`clefcore repair song.clef --dry-run` lists the problems that have one safe correction, and `clefcore repair song.clef`
makes them. Name some to make only those: `clefcore repair song.clef open-tie,overlap`.

<div align="center">

| Name | Problem | Correction |
|:---|:---|:---|
| `open-tie` | a tie does not reach the same pitch in the next chord | the tie goes |
| `empty-voice` | a voice does not fill its bar | rests fill the gap |
| `overlap` | a note runs past the next one of its voice | it ends where the next begins |
| `overlapping-mark` | a hairpin runs past the next hairpin | it ends where the next begins |
| `repeat-start` | an end repeat has no start sign after an earlier repeat | the sign is added where the repeat goes back to |
| `loose-mark` | a line has no note at one of its ends, or a mark is outside the score | the mark goes |
| `double-note` | a chord holds one pitch twice | the first one stays |
| `repeated-sign` | a meter, key, tempo, clef or instrument change is in force already, printed or not | the sign goes, only when you name this repair |

</div>

The other problems have more than one possible correction, so `check` names them and you choose.

Related: [Model](Model.md), [Bar text](Bar-text.md), [Commands](Commands.md).

<!-- pages -->

---

← [Commands](Commands.md) · [Documentation](Home.md) · [Workflows](Workflows.md) →
