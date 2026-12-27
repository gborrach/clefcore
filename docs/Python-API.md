# Python API

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · **Python API** · [MCP](MCP.md)
<!-- /nav -->

Write, edit, check and export scores from Python.

[Getting started](Getting-started.md) says how to install Clefcore. Import
`Project` from `clefcore` to work with a project, in a file or [in memory](#in-memory). Each operation reads
the project as needed. The constructors return a Project. Instance methods return JSON-ready dictionaries.
[Answers](Answers.md) lists the fields of each, and `clefcore.answers` has their types.

## Quick start

Run this script in an empty directory with clefcore installed.

```python
from clefcore import ClefcoreError, Project

try:
    song = Project.new("song.clef", bars=2, parts="piano", author="user")
    result = song.write("R1 b1: C5/4 D5", fill=True)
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

What a method works on can be given by position, and options are given by name, as in `write(text, fill=True)`. In the
[table](#project-methods) they stand after the `*`.

`write` accepts `fill`, `dry_run` and `message`. `edit` accepts a list of
commands with `dry_run` and `message`. `append` takes a lane and text, with
an optional starting address, or `bar="b5"` to go on inside that bar. `notes` in the answer says
where the next note goes. See [Bar text](Bar-text.md) and
[Commands](Commands.md) for syntax.

Read `info()`, `show()`, `describe()`, `log()` and `diff()` for score and
history information. `view()` returns what is written, seen and heard: see [Views](Views.md). `restore()` creates a version from an earlier state.
`find(kind="slur,dyn")` lists elements of any kind, `find(kind="key", value="D")` those that say something, and
`edit(["remove slur s000025"])` takes one away by the id or address that `find` gives.
Export format is inferred from the output extension unless `format` is given.
Rendering and performance analysis may require optional dependencies.

`Project` has every operation and option of the command line. `merge`, `join` and `overlay` work on
several projects, given as `Project` objects or paths, and write a new one when `output` is set.
Call them, `guide` and `instruments` on the class:

```python
from clefcore import Project

verse = Project.new("verse.clef", bars=2, parts="violin")
chorus = Project.new("chorus.clef", bars=2, parts="violin")
Project.join(verse, chorus, output="both.clef")
Project.join(verse, chorus, [verse, chorus], output="piece.clef")   # more scores, in their order

both = Project.open("both.clef")
both.edit(["dyn b1.1 p"])
print(both.find(kind="dyn")["found"])
both.undo()
both.export("first-bar.musicxml", bars="1-1")
```

## In memory

Without a path a project is in memory, and no file is made. It has the same methods, history and errors as one in a file. `from_bytes` makes one from the
content of a MusicXML, MXL, MIDI, `.cleft` or `.clef` file, and `to_bytes` gives the content of an export. `Project()` is an empty place in memory, for the
result of `join`, `merge`, `overlay` or `flatten`.

```python
from clefcore import Project

def with_a_dynamic(data: bytes) -> tuple[bytes, list[str]]:
    """The score with a new dynamic, and the signs that were added."""
    song = Project.from_bytes(data)
    song.edit(["dyn b1.1 p"])
    return song.to_bytes("musicxml"), song.diff(0)["marks_added"]

tune = Project.new(bars=2, parts="violin")
tune.write("11 b1: C5/4 D5 E5 F5")
print(with_a_dynamic(tune.to_bytes("musicxml"))[1])

twice = Project()
Project.join(tune, tune, output=twice)
print(twice.info()["bar_count"])
twice.save("twice.clef")                                  # with its history, when a file is wanted after all
```

- `imported` holds the answer of `import` for a project made by `from_bytes` or `import_file`: `song.imported["report"]` says what was lost.
- A score to compare with, a reference and a MIDI performance can be given as bytes too. A PDF, an image, a match file and the formats that music21 reads
  are given as files.
- Two projects never share anything. Several threads can edit one: each edit is applied whole, on the score as it is at that time.
- `export`, `render` and `proof` write the file that you name. With MuseScore, and for a scan, the program outside needs temporary files, which are removed
  after it, also when it fails.

## Types

`Project` and `ClefcoreError` declare the types of all their arguments and answers, and the package has a `py.typed` file, so a type checker
reports a wrong argument in the program that calls them: `song.show(bars=3)`, because `bars` is text. Files and projects are given as text or as
a `pathlib.Path`. An answer is a dictionary, and its type
says which fields it has: see [Answers](Answers.md#in-a-program).

## Errors

Operations raise `ClefcoreError` on reported failures. Its `code` is the
corresponding CLI exit code, `message` describes the failure, `details` names the command of a
batch that caused it, and `to_dict()` returns the JSON error response. The text of the exception
holds the message, the command and the suggestion. An argument of the wrong type is bad input.
[Exit codes](CLI.md#exit-codes) lists the codes.

See [CLI](CLI.md) and [Files](Files.md).

## Project methods

<!-- reference:start -->

<div align="center">

| Method | Purpose |
|:---|:---|
| `new(path=None, *, meter='4/4', key='C', bars=4, parts='piano', pickup='', tempo='', title='', subtitle='', composer='', arranger='', lyricist='', poet='', translator='', copyright='', author='user')` | create a project file (.clef) with empty bars |
| `open(path, *, author='user')` | open an existing project |
| `import_file(source, path=None, *, strict=False, quantize='auto', author='user')` | create a project by importing a score |
| `from_bytes(data, *, strict=False, quantize='auto', author='user')` | create a project in memory from the content of a file: MusicXML, MXL, MIDI, .cleft, or .clef with its history |
| `to_bytes(format='clef', *, parts='', unfold=False, as_written=False, without_ornaments=False, without_fermatas=False, bars='', ties=False)` | the content of the file that `export` would write, or with `clef` of the project with its history |
| `save(path)` | write the project with its history to a new file, and return the project in that file |
| `merge(base, a, b, *, output='', dry_run=False, strict=False, keep_signs=False, message='', author='user')` | merge two descendants of one score bar by bar, reporting conflicts |
| `compare_files(score, reference, *, kind='notation')` | what is missing or extra in a score against a reference, both files of any kind that `import` reads or .clef projects |
| `join(a, b, more=None, *, output='', dry_run=False, keep_signs=False, message='', author='user')` | join independent scores end to end, each following the one before |
| `overlay(a, b, *, output='', align='downbeat', dry_run=False, message='', author='user')` | overlay two independent scores as separate parts on one shared timeline |
| `guide(topic='', *, list=False)` | workflow and syntax for agents, or one command or topic |
| `instruments()` | list instrument names for --parts and `add instrument` |
| `info()` | inspect parts, bars, meters, keys and tempos |
| `show(bars='', *, part='', ids=False, marks=False, version=None, concert=False, long=False)` | read bars as text |
| `summary(part='')` | range, note counts, empty bars and dynamics per part |
| `find(pattern='', *, kind='', value='', pitch='', mark='', lyrics='', out_of_range=False, text='', bpm='', tempo='', range='')` | find any element: every kind by its name, such as slur, dyn or key, or notes by a pattern such as "C5 1/4; D5 1/4" (a pitch without octave matches every octave), pitch, mark, lyrics, range violations, text, BPM or tempo labels |
| `describe(bars='', *, part='', version=None, concert=False)` | the score in full sentences, one paragraph a bar, for screen readers |
| `view(kind, bars='', *, part='', version=None, as_written=False, without_ornaments=False, without_fermatas=False, written_pitch=False)` | the score's information by kind, as JSON: notation (what is written), graphics (what is seen), playback (what is heard) |
| `write(text, *, fill=False, dry_run=False, message='', diff=False, only_bars='', only_parts='')` | replace voices in bars, with a line for each voice or for each bar |
| `append(lane, text, *, start='', bar='', dry_run=False, message='', diff=False, only_bars='', only_parts='')` | continue a voice; notes are split and tied across bar lines, bars are added |
| `edit(commands, *, dry_run=False, message='', diff=False, only_bars='', only_parts='')` | apply edit commands as one atomic batch |
| `unfold(*, dry_run=False, message='')` | write the repeats, voltas and jumps out in the order they are played |
| `check()` | validate the score |
| `repair(codes='', *, dry_run=False, message='')` | preview or apply targeted repairs for score diagnostics |
| `align(performance='', *, parts='', version=None, match='', unfold=False)` | align a performance (MIDI; default: the stored one) with the score: notes paired, missing and extra, bar by bar, with tempo (the [align] extra) |
| `fit(performance='', *, parts='', version=None, unfold=False)` | how well each bar's written rhythm explains the performance (default: the stored one); 1.0 is exact at a steady tempo (the [align] extra) |
| `performance(source='', *, clear=False)` | store or inspect a performance, or remove it with clear=True |
| `reference(source='', *, clear=False)` | store or inspect a reference score, or remove it with clear=True |
| `compare(reference='', *, version=None, kind='notation')` | what is missing or extra against a reference (MusicXML, MXL, notated MIDI, .cleft or a .clef project; default: the stored reference); the score can be such a file as well |
| `apply_structure(reference='', *, dry_run=False)` | copy keys, meters, tempo and rehearsal marks, repeats, voltas, jumps and part groups from a reference with the same bars (default: the stored reference) |
| `export(output, *, format='', parts='', each=False, unfold=False, as_written=False, without_ornaments=False, without_fermatas=False, bars='', ties=False)` | write the score to a file, inferring the format unless format is set |
| `render(output, *, bars='', parts='', version=None, engine='verovio', staff_size=None)` | draw bars as SVG or PNG with Verovio (the [render] extra), where note heads keep their ids in SVG, or with MuseScore |
| `proof(output, *, parts='', version=None, engine='verovio', staff_size=None)` | the whole score as A4 pages: one PDF, or one PNG or SVG a page, with Verovio (the [render] extra) or MuseScore |
| `log(*, limit=20)` | list versions, newest first |
| `diff(a, b=None, *, kind='all')` | bars and marks that differ between versions a and b (default: current) |
| `restore(version)` | make an earlier version current (as a new version) |
| `undo()` | go back one step (as a new version); repeat to go further back |
| `redo()` | go forward again after undo |
| `revert(version, *, output='', dry_run=False, message='')` | undo every change made after a version, here or in another project |
| `tag(name, version=None)` | name a version (default: the current one) |
| `blame(bars='')` | the last version that changed each bar |
| `compact(*, keep_last=20)` | merge old versions; keeps version 0, tagged versions and the last N |
| `upgrade()` | rewrite the history of an older project in clefcore/2, keeping every version |
| `flatten(output)` | write a new project with the current score as version 0, without the history |

</div>

<!-- reference:end -->

<!-- pages -->

---

← [CLI](CLI.md) · [Documentation](Home.md) · [MCP](MCP.md) →
