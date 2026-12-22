# Python API

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Commands](Commands.md) · [CLI](CLI.md) · **Python API** · [MCP](MCP.md)
<!-- /nav -->

Install with `python -m pip install .` from the repository root. Import
`Project` from `clefcore` to work with a project file. Each operation reads
the project as needed. The constructors return a Project. Instance methods return JSON-ready dictionaries.

## Quick start

Run this script in an empty directory with clefcore installed.

```python
from clefcore import ClefcoreError, Project

try:
    song = Project.new("song.clef", bars=2, parts="piano", author="user")
    result = song.write("b1 | R1: 1 C5 1/4; 2 D5 1/4", fill=True)
    song.edit(["dyn R1/b1.1 p"], message="Add dynamic")
    print(song.show("b1", marks=True)["text"])
    song.check()
    song.export("song.musicxml")
except ClefcoreError as exc:
    print(exc.to_dict())
    raise SystemExit(exc.code)
```

## Workflow

Use `Project.open(path)` for an existing project or
`Project.import_file(source, path)` to import notation or MIDI.
`Project.new` accepts meter, key, bars, parts, pickup, tempo and metadata
options. An author can be supplied when opening or creating a project.

`write` accepts `fill`, `dry_run` and `message`. `edit` accepts a list of
commands with `dry_run` and `message`. `append` takes a lane and text, with
an optional starting address. See [Bar text](Bar-text.md) and
[Commands](Commands.md) for syntax.

Read `info()`, `show()`, `describe()`, `log()` and `diff()` for score and
history information. `view()` returns the score's information by kind. `restore()` creates a version from an earlier state.
Export format is inferred from the output extension unless `fmt` is given.
Rendering and performance analysis may require optional dependencies.

`Project` has every operation and option of the command line. `merge`, `join` and `overlay` work on
several projects, given as `Project` objects or paths, and write a new one when `output` is set.
Call them, `guide` and `instruments` on the class:

```python
from clefcore import Project

verse = Project.new("verse.clef", bars=2, parts="violin")
chorus = Project.new("chorus.clef", bars=2, parts="violin")
Project.join(verse, chorus, output="both.clef")

both = Project.open("both.clef")
both.edit(["dyn b1.1 p"])
both.undo()
both.export("first-bar.musicxml", bars="1-1")
```

## Information by kind

A project keeps one score. `view` computes from it the kinds of information you ask for:

| Kind | Holds |
|---|---|
| text | what is written, also when it is not printed, at sounding pitch: pitches and values, grace notes, rests, ties, marks, lyrics, dynamics, words, slurs, tuplets, keys, meters, tempos, repeats |
| graphics | what is seen, at the pitch each player reads: note types and dots, places on the staff, accidentals, note heads, beams, signs, lyrics, words, slurs and other lines, clefs, key signatures as printed, bar lines, brackets, breaks, and the choices made for stems, sides, lines and colours |
| audio | what is heard: MIDI pitches, start and length in quarters and seconds, velocities, the notes of grace notes and ornaments, tempo, pedal, the program of each part (1 to 128), and its volume and pan when they are given |

A horn in F that plays the D above middle C, in a piece in D major, reads an A with three sharps:

| | Pitch | Key |
|---|---|---|
| text | `D4` | `D` |
| audio | 62 (D4) | |
| graphics | `A4` | 3 sharps |

`written_pitch=True` (`--written-pitch`) gives text the pitches, keys and chord symbols that each player
reads. Edit commands and bar text always take these written pitches, so take a pitch to type from
graphics or from text with this option.

A trill on G4 is one note with the mark `trill` in text, the same note with the sign `trill` in graphics, and
G4 A4 G4 A4… in audio, where each sound has the id of the written note and `"ornament": "trill"`. In graphics,
`staff_position` is 0 on the bottom line, 1 in the space above it, and 8 on the top line.

```python
from clefcore import Project

song = Project.new("waltz.clef", meter="3/4", bars=4)
song.write("b1 | R1: 1 G4 1/4; 2 B4 1/4; 3 D5 1/4 | L1: 1 G2 1/2.")
found = song.view("graphics,audio", "b1-b4", part="piano")
heard = {note["id"]: note["seconds"] for note in found["audio"]["parts"][0]["notes"]}

first = found["graphics"]["parts"][0]["notes"][0]["id"]       # change that note alone
song.edit([f"pitch {first} A4", f"velocity {first} 90"])
```

A note has the same `id` in every kind, and in the MusicXML and SVG files Clefcore writes. Tied notes
sound as one: `audio` gives the first id and the others in `tied`. Repeats are played, so a note can
appear twice, unless `as_written=True`. Cue notes are not in `audio`, as in MIDI export, and
`without_ornaments=True` leaves out what [grace notes and ornaments](Playback.md#grace-notes-and-ornaments) add. `start` and `length` are in quarters, and `value` is a note value as in [bar text](Bar-text.md).
Positions on the page are in the SVG that `render` draws.

`graphics` was called `image` before 0.3. That name works until 1.0, and the answer then uses it too.

After an import or an edit, `view` shows what the project holds, and an id from it names what to
change. `clefcore guide view-and-change` lists the command for each kind of information. The command line and MCP have the same
operation, `view`.

## Errors

Operations raise `ClefcoreError` on reported failures. Its `code` is the
corresponding CLI exit code, `message` describes the failure, `details` names the command of a
batch that caused it, and `to_dict()` returns the JSON error response. The text of the exception
holds the message, the command and the suggestion. An argument of the wrong type is bad input. Codes are 1 for invalid scores,
2 for bad input, 3 for internal failure, 4 for missing components, 5 for
conflicts and 6 for file errors.

See [CLI](CLI.md) and [Files](Files.md).

## Project methods

<!-- reference:start -->

| Method | Purpose |
|---|---|
| `new(path, author='user', **options)` | create a project file (.clef) with empty bars |
| `open(path, author='user')` | open an existing project |
| `import_file(source, path, author='user', strict=False, quantize='auto')` | create a project by importing a score |
| `merge(base, a, b, output='', dry_run=False, strict=False, author='user', message='')` | merge two descendants of one score bar by bar, reporting conflicts |
| `join(a, b, output='', dry_run=False, author='user', message='')` | join two independent scores end to end, the second following the first |
| `overlay(a, b, output='', dry_run=False, align='downbeat', author='user', message='')` | overlay two independent scores as separate parts on one shared timeline |
| `guide(topic='', topics=False)` | workflow and syntax for agents, or one command or topic |
| `instruments()` | list instrument names for --parts and `add instrument` |
| `info()` | inspect parts, bars, meters, keys and tempos |
| `show(bars='', **options)` | read bars as text |
| `summary(part='')` | range, note counts, empty bars and dynamics per part |
| `find(pattern='', **options)` | find notes: a pattern such as "C5 1/4; D5 1/4" (a pitch without octave matches every octave), pitch, mark, lyrics, range violations, text, BPM or tempo labels |
| `describe(bars='', **options)` | the score in full sentences, one paragraph a bar, for screen readers |
| `view(kinds, bars='', **options)` | the score's information by kind, as JSON: text (notation), graphics (drawing), audio (sound) |
| `write(text, fill=False, dry_run=False, message='')` | replace voices in bars with cleftext lines (one bar per line) |
| `append(lane, text, start='', dry_run=False, message='')` | continue a voice; notes are split and tied across bar lines, bars are added |
| `edit(commands, dry_run=False, message='')` | apply edit commands as one atomic batch |
| `unfold(dry_run=False, message='')` | write the repeats, voltas and jumps out in the order they are played |
| `check()` | validate the score |
| `repair(codes='', dry_run=False, message='')` | preview or apply targeted repairs for score diagnostics |
| `align(performance='', parts='', version=None, match='', unfold=False)` | align a performance (MIDI; default: the stored one) with the score: notes paired, missing and extra, bar by bar, with tempo (the [align] extra) |
| `fit(performance='', parts='', version=None, unfold=False)` | how well each bar's written rhythm explains the performance (default: the stored one); 1.0 is exact at a steady tempo (the [align] extra) |
| `performance(source='', clear=False)` | store or inspect a performance, or remove it with clear=True |
| `reference(source='', clear=False)` | store or inspect a reference score, or remove it with clear=True |
| `compare(reference='', version=None)` | differences from a reference (MusicXML, MXL, notated MIDI or a .clef project; default: the stored reference) |
| `apply_structure(reference='', dry_run=False)` | copy keys, meters, tempo and rehearsal marks, repeats, voltas, jumps and part groups from a reference with the same bars (default: the stored reference) |
| `export(out, fmt='', **options)` | write the score to a file, inferring the format unless fmt is set |
| `render(out, bars='', parts='', version=None)` | draw bars as SVG or PNG with Verovio (the [render] extra); in SVG note heads keep their ids |
| `proof(out, parts='', version=None, engine='verovio')` | the whole score as A4 pages: one PDF, or one PNG or SVG a page (the [render] extra) |
| `log(limit=20)` | list versions, newest first |
| `diff(a, b=None)` | bars and marks that differ between versions a and b (default: current) |
| `restore(version)` | make an earlier version current (as a new version) |
| `undo()` | go back one step (as a new version); repeat to go further back |
| `redo()` | go forward again after undo |
| `invert(to, output='', dry_run=False, message='')` | undo a batch from the scores: apply the inverse of the changes since a version |
| `tag(name, version=None)` | name a version (default: the current one) |
| `blame(bars='')` | the last version that changed each bar |
| `compact(keep_last=20)` | merge old versions; keeps version 0, tagged versions and the last N |
| `upgrade()` | rewrite the history of an older project in clefcore/2, keeping every version |
| `flatten(out)` | write a new project with the current score as version 0, without the history |

<!-- reference:end -->

<!-- pages -->

---

← [CLI](CLI.md) · [Documentation](Home.md) · [MCP](MCP.md) →
