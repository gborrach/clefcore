# CLI

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · **CLI** · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

Write, edit, check and export scores from a terminal or a script.

[Getting started](Getting-started.md) says how to install Clefcore. The
`clefcore` command and `python -m clefcore` share the same interface.

## Quick start

Start in an empty directory with Clefcore installed.

```sh
clefcore new song.clef --bars 2 --parts piano
clefcore write song.clef 'R1 b1: C5/4 D5' --fill
clefcore show song.clef b1 --marks
clefcore check song.clef
clefcore export song.clef song.musicxml
```

Use `clefcore guide --list` to see every operation and edit command in one line each, and
`clefcore guide NAME` for the options, accepted values and examples of one of them, such as
`clefcore guide export` or `clefcore guide slur`. A word for what you want works too: `clefcore guide staccato` explains
`mark`, and `clefcore guide hairpin` lists the entries that speak of hairpins. Add `--json` for structured data.
`clefcore help COMMAND` shows the same page as `clefcore COMMAND --help`. `clefcore guide`
prints everything, including [bar text](Bar-text.md) and [edit commands](Commands.md). A
misspelled name returns the closest matches and the query to run next. Project commands
usually take the .clef path first. `show --ids` includes identifiers, `--marks`
includes separate directions and spans, and `--concert` displays sounding pitch.
Write using written pitch.

## Editing and output

`write` replaces the specified voices in each bar. Supply lines as arguments,
through standard input, or with `-`. A bar after the last one is added, with the bars before it. Piped text and redirected output are UTF-8 on every system. `--fill` fills gaps with rests.
`edit` accepts one command per line, also from a file with `--file` (`-` is standard input), in place of the commands given as words. A batch is applied
atomically. Use `--dry-run` to preview supported edits, `--diff` to see what `edit`, `write` or `append` changed, before and after, and `--message` to
annotate a version. Set `--author` on editing commands or use
`CLEFCORE_AUTHOR` (default `user`).

Add `--json` to a project command for a JSON response with `schema` and `ok`.
Successful responses contain the fields of the operation. These mean the same in all of them:

- `changed`: whether the score changed; `reason` says why it did not. `bars` lists the bars that changed, with all those that a changed line, repeat or ending covers.
- `left_out`: signs that were not written, because they repeat what is in force already, such as a second `4/4`. `dropped`: what went from the
  elements that Clefcore keeps from a MusicXML file without understanding them.
- `warnings`: problems in the score after the change. `notes`: what else is good to know.
- `dry_run`: nothing was written. `preview` is the bar text that the real run would give. `valid` is false when the real run would be refused.

Failures contain
`error` and `exit_code`. A failed batch adds `command_index` and `command`, the command that failed
or that made the result invalid, and `suggestion` or `errors` when they help. [All the mistakes of a batch](#mistakes-in-a-batch) are in `failed`. When the command line
itself is not valid, standard error explains it and the exit code is 2.

## Mistakes in a batch

A batch with a mistake changes nothing, and the commands after the mistake are still tried, so that all of them can be corrected at once:

```text
$ clefcore edit song.clef "slurr b1.1 b1.2" "dyn b99.1 f" "dyn b1.1 mf"
error: unknown command 'slurr'; did you mean slur, as in `slur R1/b1.1 b2.1`? `clefcore guide slur` explains it
  command 1: slurr b1.1 b1.2
command 2 failed too: no bar 99; bars are 1-2
  dyn b99.1 f
```

With `--json`, `failed` lists them when there are more than one: `command_index`, `command`, `error` and, when there is one, `suggestion`, the first one included. `may_follow` is true for
an error that may be there only because an earlier command failed, such as a note for a part that could not be added: it names the same bars or the same
part, or the earlier command could have added parts or bars or changed a meter. The list has at most 20, and `failed_left_out` says how many more there are.
The limit of `--only-bars` and the rules of the whole score are checked when every command can be applied. `write` lists its lines in the same way.

## Exit codes

<div align="center">

| Code | Meaning |
|:---|:---|
| 0 | Success |
| 1 | Invalid score |
| 2 | Bad input |
| 3 | A defect of Clefcore: please report it |
| 4 | Missing optional component |
| 5 | Conflict |
| 6 | File error |
| 7 | There are differences: only from `compare` and `diff` with `--exit-code` |

</div>

See [Files](Files.md) for storage and [Python API](Python-API.md) for programmatic use.

## CLI operations

Use `--json` with every operation except `mcp`, which uses JSON-RPC. Square brackets
mark optional positional arguments. Use `clefcore --version` to check the installed version.

<!-- reference:start -->

<div align="center">

| Command | Arguments and options | Purpose |
|:---|:---|:---|
| `guide` | `[topic]` `--list` | workflow and syntax for agents, or one command or topic |
| `new` | `file` `--meter` `--key` `--bars` `--parts` `--pickup` `--tempo` `--title` `--subtitle` `--composer` `--arranger` `--lyricist` `--poet` `--translator` `--copyright` `--author` | create a project file (.clef) with empty bars |
| `import` | `source` `file` `--strict` `--quantize` `--author` | create a project from a MusicXML, MXL or MIDI file (a performance is quantised) |
| `info` | `file` | parts, bars, meters, keys and tempos |
| `show` | `file` `[bars]` `--part` `--ids` `--marks` `--at` `--concert` `--long` | print bars as text, a line for each voice (the format `write` reads) |
| `describe` | `file` `[bars]` `--part` `--at` `--concert` | the score in full sentences, one paragraph a bar, for screen readers |
| `view` | `file` `kind` `[bars]` `--part` `--at` `--as-written` `--without-ornaments` `--without-fermatas` `--written-pitch` | the score's information by kind, as JSON: notation (what is written), graphics (what is seen), playback (what is heard) |
| `write` | `file` `text...` `--fill` `--dry-run` `--message` `-m` `--diff` `--only-bars` `--only-parts` `--author` | replace voices in bars, with a line for each voice or for each bar |
| `append` | `file` `lane` `text...` `--from` `--in` `--dry-run` `--message` `-m` `--diff` `--only-bars` `--only-parts` `--author` | continue a voice; notes are split and tied across bar lines, bars are added |
| `edit` | `file` `commands...` `--dry-run` `--message` `-m` `--diff` `--only-bars` `--only-parts` `--file` `--author` | apply edit commands as one atomic batch |
| `unfold` | `file` `--dry-run` `--message` `-m` `--author` | write the repeats, voltas and jumps out in the order they are played |
| `performance` | `file` `[source]` `--clear` | store a performance (MIDI) in the project, show it, or remove it with --clear |
| `align` | `file` `[performance]` `--parts` `--at` `--match` `--unfold` | align a performance (MIDI; default: the stored one) with the score: notes paired, missing and extra, bar by bar, with tempo (the [align] extra) |
| `fit` | `file` `[performance]` `--parts` `--at` `--unfold` | how well each bar's written rhythm explains the performance (default: the stored one); 1.0 is exact at a steady tempo (the [align] extra) |
| `reference` | `file` `[source]` `--clear` | store a reference in the project (MusicXML, MXL, notated MIDI or a .clef project), show it, or remove it with --clear |
| `compare` | `file` `[reference]` `--at` `--kind` | what is missing or extra against a reference (MusicXML, MXL, notated MIDI, .cleft or a .clef project; default: the stored reference); the score can be such a file as well |
| `apply-structure` | `file` `[reference]` `--dry-run` `--author` | copy keys, meters, tempo and rehearsal marks, repeats, voltas, jumps and part groups from a reference with the same bars (default: the stored reference) |
| `check` | `file` | validate the score |
| `repair` | `file` `[codes]` `--dry-run` `--message` `-m` `--author` | preview or apply targeted repairs for score diagnostics |
| `render` | `file` `output` `--bars` `--parts` `--at` `--engine` `--staff-size` | draw bars as SVG or PNG with Verovio (the [render] extra), where note heads keep their ids in SVG, or with MuseScore |
| `proof` | `file` `output` `--parts` `--at` `--engine` `--staff-size` | the whole score as A4 pages: one PDF, or one PNG or SVG a page, with Verovio (the [render] extra) or MuseScore |
| `export` | `file` `output` `--format` `--parts` `--each` `--unfold` `--as-written` `--without-ornaments` `--without-fermatas` `--bars` `--ties` | export the score or some of its parts; formats: musicxml, mxl, midi, kern, cleft, mei (by extension or --format) |
| `log` | `file` `--limit` | list versions, newest first |
| `diff` | `file` `a` `[b]` `--kind` | bars and marks that differ between versions a and b (default: current) |
| `restore` | `file` `version` `--author` | make an earlier version current (as a new version) |
| `undo` | `file` `--author` | go back one step (as a new version); repeat to go further back |
| `redo` | `file` `--author` | go forward again after undo |
| `merge` | `base` `a` `b` `--output` `--dry-run` `--strict` `--keep-signs` `--message` `-m` `--author` | merge two descendants of one score bar by bar, reporting conflicts |
| `revert` | `file` `version` `--output` `--dry-run` `--message` `-m` `--author` | undo every change made after a version, here or in another project |
| `join` | `a` `b` `[more]` `--output` `--dry-run` `--keep-signs` `--message` `-m` `--author` | join independent scores end to end, each following the one before |
| `overlay` | `a` `b` `--output` `--align` `--dry-run` `--message` `-m` `--author` | overlay two independent scores as separate parts on one shared timeline |
| `find` | `file` `[pattern]` `--kind` `--value` `--pitch` `--mark` `--lyrics` `--out-of-range` `--text` `--bpm` `--tempo` `--in` | find any element: every kind by its name, such as slur, dyn or key, or notes by a pattern such as "C5 1/4; D5 1/4" (a pitch without octave matches every octave), pitch, mark, lyrics, range violations, text, BPM or tempo labels |
| `summary` | `file` `[part]` | range, note counts, empty bars and dynamics per part |
| `tag` | `file` `name` `[version]` | name a version (default: the current one) |
| `blame` | `file` `[bars]` | the last version that changed each bar |
| `compact` | `file` `--keep-last` | merge old versions; keeps version 0, tagged versions and the last N |
| `upgrade` | `file` | rewrite the history of an older project in clefcore/2, keeping every version |
| `flatten` | `file` `output` `--author` | write a new project with the current score as version 0, without the history |
| `instruments` | — | list instrument names for --parts and `add instrument` |
| `help` | `[topic]` | Show the options of a command, or the syntax of an edit command |
| `mcp` | `--all-tools` `--folder` | Start the [MCP server](MCP.md) over stdio; with `--all-tools` it lists every tool from the start, and with `--folder` it uses the files of one folder only |

</div>

<!-- reference:end -->

After compaction, undo and redo move to the adjacent retained version. Compaction preserves the active undo target and redo endpoint.

<!-- pages -->

---

← [Views](Views.md) · [Documentation](Home.md) · [Python API](Python-API.md) →
