# Files

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

What a `.clef` file holds and how it is saved.

## Project file (`.clef`)

The project is a ZIP archive written atomically. A batch that changes the score creates one
version. Copying to the clipboard can save the project without creating a version. A dry run
leaves the file untouched. Programs that change the same project at the same moment do not lose each other's changes: an operation that
finds the file changed since it read it starts again from the new state. On Windows a very small interval remains in which this is not seen. A read-only file is refused.
Through a symbolic link the file that it leads to is saved, and the link stays. See `src/clefcore/history/project.py`.

```text
song.clef
├── manifest.json
├── score.json
├── clipboard.json       (optional)
├── reference.json       (optional)
├── performance.json     (optional)
└── history/
    ├── index.json
    ├── chunk-0000.json
    └── tags.json        (optional)
```

<div align="center">

| Entry | Holds |
|:---|:---|
| `manifest.json` | the format, the clefcore version that wrote it, and `needs`, the first version that can open it, when an earlier one cannot |
| `score.json` | the current score, clefcore/1 |
| `history/index.json` | one record per version: number, time, author (`user`, `agent:NAME`), message, touched bars, the commands, the score's hash |
| `history/chunk-NNNN.json` | up to 50 versions each: the full score at the first one, then one RFC 6902 patch per version, in clefcore/2 |
| `history/tags.json` | tag names and their versions (when there are tags) |
| `clipboard.json` | the project clipboard from the last `copy` or `cut` (optional) |
| `reference.json` | a reference score stored with `clefcore reference` (optional) |
| `performance.json` | a performance stored with `clefcore performance` (optional) |

</div>

A project holds at most 10,000 versions and 64 MiB; `clefcore compact` keeps version 0, the tagged
versions and the latest ones. `clefcore upgrade` rewrites the history chunks of older projects
in clefcore/2.

## Recovering a version

```mermaid
flowchart LR
    A[Chunk snapshot] --> B[Apply patches up to the requested version]
    B --> C[Check score hash against index]
    C --> D[Read historical score]
    D -->|restore| E[Append a new version]
```

Opening a project normally reads the latest score directly. Older projects can still
contain clefcore/1 history chunks. The current writer starts new chunks in clefcore/2.
Keep the original project to retain its history when exchanging scores.

## clefcore/1

The score as canonical JSON (`score/model.py`): sorted keys, times as strings in quarter notes (e.g. `"4"` or `"1/3"`), no
floats. Clefcore hashes the canonical UTF-8 bytes with SHA-256 and records the digest with every version. The MCP server and
`--json` outputs use response objects containing operation results; they can include text or metadata instead of the score document.

## clefcore/2 (`.cleft`, history)

The same score, lossless, with the music as text (`formats/textformat.py`): the structure as
indented JSON, bars as runs of equal length, and each part's events as `music`, one cleftext line
per bar and lane:

```text
b1 R1: 1 E4 1/2 #e001601; 3 E5 1/2
b1 L1: 1 C3+G3 1/2 #e001633; 3 G2+D3 1/2
```

An item is written as `clefcore write` reads it, plus:

- ids: an event's (`#e…`, `#r…` for a rest) and a head's (`C4@n…`), written only where they do
  not follow the previous id of the line, and always at the start of a line, so every line reads
  on its own. A part whose notes were numbered before their event (by import) says
  `"ids": "event-last"`;
- `!whole` (a note that fills its bar), `!hidden`, and `!lyric:VERSE:SYLLABIC[:extend]:"text"`.

Explicit ties at imported excerpt boundaries are retained in project history.
The optional head properties `tie_stop` and `tie_open` record incoming and
outgoing endpoints. Cleftext history items use `!tie-stop:N` and
`!tie-open:N`, where N is the one-based head position in the chord.
An outgoing endpoint without a destination is valid only at the score end.

Spans, directions, tuplets, clefs and bar layout flags stay in the JSON structure. clefcore/1 and clefcore/2 convert into
each other exactly. `clefcore export song.clef song.cleft` writes a `.cleft` file, and
`clefcore import song.cleft new.clef` reads it back identically.

What an import keeps without understanding it is under `kept` in each part, apart from the music: `notes` gives the
elements of notes, rests and chord symbols by id, and `places` those between the notes.

## Compatibility

Back up projects before upgrading.

**Supported files.** Each version reads the projects and `.cleft` files written by every version
published on PyPI since 0.1.0a1, with the same notes, ids, history and tags. Files from
unpublished builds are outside this guarantee. The test suite keeps projects written by each
published version, together with the notes and ids that version read from them.

**Newer files.** A project from a later version opens as long as this version knows everything in its score. Otherwise it
is refused, because the next save would lose what is not known. The message says which version to install, and
the file does not change. A later version can also write `needs` in the manifest, the first version that can open the project.
Versions up to 0.3.0a1 do not check this: they may refuse to open or to edit such a file, or leave out what they do not know when they
save. A project whose format number is unknown is refused before anything is written.

**Migration.** Opening a project never rewrites it. The next saved version uses the current format
and keeps earlier history as it was. `clefcore upgrade` rewrites older history chunks on request. It
checks every version against its hash, keeps ids and tags, and changes nothing when repeated.
A change that needs any other migration gets a new format number and an explicit command.

**Deprecation.** Commands, options and Python or MCP names may change. The changelog
lists each removal or rename with its replacement.

Related: [Model](Model.md), [Bar text](Bar-text.md).

<!-- pages -->

---

← [Model](Model.md) · [Documentation](Home.md) · [Performance](Performance.md) →
