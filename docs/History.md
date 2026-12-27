# History

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

A `.clef` file keeps every version of the score. Each batch that changes it adds one version, with its author, its
message and the bars it changed. Nothing here removes a version, except `compact`.

Run the examples in order, in an empty directory.

## Versions

```bash
clefcore new song.clef --parts violin --bars 4
clefcore write song.clef '11 b1: C5/2 E5' '11 b2: G5/1' '11 b3: F5/2 D5' '11 b4: C5/1' --message 'Write the melody'
clefcore edit song.clef 'dyn b1.1 p' 'slur b1.1 b2.1' --message 'Add marks' --author agent:anna
clefcore edit song.clef 'pitch b2.1:G5 A5' 'key b3 F' 'barline b4 final' --message 'Second phrase in F'
```

```bash
clefcore log song.clef
```

```
   3  2026-12-23T01:38:54Z  user         Second phrase in F
   2  2026-12-23T01:38:54Z  agent:anna   Add marks
   1  2026-12-23T01:38:54Z  user         Write the melody
   0  2026-12-23T01:38:53Z  user         new score
```

`diff FILE A` compares version A with the current one, and `diff FILE A B` compares two versions. Only the voices that changed are shown, as bar text.
Marks, keys, bar lines and the rest are shown as edit commands.

```bash
clefcore diff song.clef 2
```

```
- 11 b2: G5/1
+ 11 b2: A5/1
+ barline b4 final
+ key b3 F
```

`--kind` shows only some of the changes: `notes`, `notation`, `playback` or `graphics`, or several joined by commas. What else changed is named in the
last line. `compare` takes the [same kinds](Import-export.md#workflow) for another score.

```bash
clefcore diff song.clef 2 --kind notes
```

```
- 11 b2: G5/1
+ 11 b2: A5/1
+ key b3 F
not compared: notation: signs and texts
```

`blame` names the last version that changed each bar.

```bash
clefcore blame song.clef
```

```
b1    v2    agent:anna   Add marks
b2    v3    user         Second phrase in F
b3    v3    user         Second phrase in F
b4    v3    user         Second phrase in F
```

## Go back

<div align="center">

| Command | What it does |
|:---|:---|
| `undo` | Goes back one step. Repeat it to go further back |
| `redo` | Goes forward again after `undo` |
| `restore N` | Makes version N current. `tag` gives a version a name that `restore` accepts |
| `revert N` | Undoes every change made after version N, and N itself stays. With `--output` it writes to another project |

</div>

Each adds a version, so going back can be undone too.

```bash
clefcore tag song.clef first-draft
clefcore undo song.clef
clefcore restore song.clef 1
clefcore restore song.clef first-draft
```

```
tagged version 3 as first-draft
version 4: back to the state of version 2
version 5: restored version 1
version 6: restored version 3
```

## Merge

Two people, or two agents, can edit copies of one score. `merge` takes the common ancestor and the two copies, and
combines them bar by bar. `flatten` writes a copy without the history.

```bash
clefcore flatten song.clef base.clef
clefcore flatten song.clef anna.clef
clefcore flatten song.clef ben.clef
clefcore edit anna.clef 'pitch b1.1:C5 D5' 'dyn b3.1 f'
clefcore edit ben.clef 'pitch b1.1:C5 B4' 'dyn b4.1 pp'
```

Both changed the first note of bar 1. That is a conflict: the merged score keeps the bar of the ancestor.

```bash
clefcore merge base.clef anna.clef ben.clef --output merged.clef
```

```
wrote merged.clef (version 0): changed bars 3-4
conflict at bar 1, left as it was: both sides changed this section differently
```

`--dry-run` shows the result without writing it. With `--strict`, a conflict stops the merge, and the exit code is 5.

```bash
clefcore merge base.clef anna.clef ben.clef --output strict.clef --strict
```

```
error: 1 bar(s) changed on both sides; resolve them by hand or merge without --strict
  bar 1: both sides changed this section differently
```

## Join and overlay

`join` puts one score after another. `overlay` puts two scores on one timeline, as separate parts. Neither needs a
common ancestor.

```bash
clefcore join song.clef merged.clef --output long.clef
clefcore overlay song.clef merged.clef --output together.clef
```

`join` takes as many scores as you name, in their order, such as the pages of a scan: `clefcore join page-1.clef page-2.clef
page-3.clef --output piece.clef`. The answer says where each one starts. A score that cannot follow the one before stops the join, the
message names it, and nothing is written.

When the second score opens with the meter, key, tempo or clef that is in force already, `join` leaves the sign out and
says so. A meter or a key that is not printed, as after an import, is left out too. `merge` does the same when the changes of the two sides repeat each other. `--keep-signs` keeps them. Signs
that were repeated inside a score before stay, because an edition may print them on purpose.
`clefcore repair long.clef repeated-sign` removes those too, but not a meter or a key written with `--force`.

A score at concert pitch (`concert-pitch on`) is a choice of the whole score: after a `join` or an `overlay`, that of the first score holds. No note
changes its sound.

## Make the file smaller

`compact` joins old versions into one record. It keeps version 0, the tagged versions and the latest ones, 20 unless
`--keep-last` says otherwise. The score does not change.

```bash
clefcore compact song.clef --keep-last 2
```

See [Files](Files.md) for how versions are stored, and [Invariants](Invariants.md) for what stops an edit.

<!-- pages -->

---

← [Workflows](Workflows.md) · [Documentation](Home.md) · [Views](Views.md) →
