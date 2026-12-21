# Files

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

## Project file (`.clef`)

The project is a ZIP archive written atomically. A batch that changes the score creates one
version. Copying to the clipboard can save the project without creating a version. A dry run
leaves the file untouched. See `src/clefcore/history/project.py`.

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

| Entry | Holds |
|---|---|
| `manifest.json` | the format and the clefcore version that wrote it |
| `score.json` | the current score, clefcore/1 |
| `history/index.json` | one record per version: number, time, author (`user`, `agent:NAME`), message, touched bars, the commands, the score's hash |
| `history/chunk-NNNN.json` | up to 50 versions each: the full score at the first one, then one RFC 6902 patch per version, in clefcore/2 |
| `history/tags.json` | tag names and their versions (when there are tags) |
| `clipboard.json` | the project clipboard from the last `copy` or `cut` (optional) |
| `reference.json` | a reference score stored with `clefcore reference` (optional) |
| `performance.json` | a performance stored with `clefcore performance` (optional) |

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

Spans, directions, tuplets, clefs and bar layout flags stay in the JSON structure. clefcore/1 and clefcore/2 convert into
each other exactly. `clefcore export song.clef song.cleft` writes a `.cleft` file, and
`clefcore import song.cleft new.clef` reads it back identically.

Related: [Model](Model.md), [Bar text](Bar-text.md).

<!-- pages -->

---

← [Playback](Playback.md) · [Documentation](Home.md) · [Performance](Performance.md) →

## Compatibility during alpha

Published alpha project fixtures are kept in the test suite. New versions
should read earlier supported projects and preserve musical event identities,
history and tags. Back up files before upgrading. An explicit history upgrade
must retain every version and be safe to repeat. Unsupported project format
versions are rejected before writing. File and interface contracts may still
evolve during the alpha series. Deprecations and required migrations will be
described in the changelog.

Explicit ties at imported excerpt boundaries are retained in project history.
The optional head properties `tie_stop` and `tie_open` record incoming and
outgoing endpoints. Cleftext history items use `!tie-stop:N` and
`!tie-open:N`, where N is the one-based head position in the chord.
An outgoing endpoint without a destination is valid only at the score end.
