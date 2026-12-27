# Build on Clefcore

<!-- nav -->
[Home](Home.md) · [Getting started](Getting-started.md) · [Bar text](Bar-text.md) · [Commands](Commands.md) · [CLI](CLI.md) · [Python API](Python-API.md) · [MCP](MCP.md)
<!-- /nav -->

How to use Clefcore inside another program: a complete example, what happens when several programs work on one score, and what may still change.

## Which interface

<div align="center">

| Your program | Use |
|:---|:---|
| Is written in Python | [`Project`](Python-API.md): the answers are dictionaries with [types](Answers.md#in-a-program), and a score can be in memory |
| Is written in another language, or is a script | The [command line](CLI.md) with `--json`: one answer a call, and an exit code that says what kind of error it was |
| Is an agent, or a client that speaks MCP | The [MCP server](MCP.md): one project stays open between the calls. [Agents](Agents.md) has the steps for each client |
| Calls a model itself | [`Tools`](Tool-calling.md): the functions for the model, and the code that runs them |

</div>

All of them do the same work, with the same checks and the same messages. A project made with one opens with the others.

## A complete program

It receives a MusicXML file and a list of edits, and returns the new file and the bars that changed. The first function imports a score and keeps it as a project. The second tries the
edits, applies them, and goes back when the result is not accepted.

```python
from pathlib import Path

from clefcore import ClefcoreError, Project

FOLDER = Path("projects")                                # one .clef file for each score, with its history


def receive(name: str, data: bytes) -> dict:
    """Keep a score, and say what of the file could not be kept."""
    FOLDER.mkdir(exist_ok=True)
    song = Project.from_bytes(data, author="service")
    song.save(FOLDER / f"{name}.clef")
    assert song.imported                                 # always there after from_bytes
    report = song.imported["report"]
    return {"bars": song.info()["bar_count"], "lost": report["not_represented"], "notes": report["notes"]}


def change(name: str, edits: list[str], author: str, accept=lambda diff: True) -> dict:
    """Apply edits, all or none. `accept` looks at what changed: a person, or a rule of your own."""
    song = Project(FOLDER / f"{name}.clef", author=author)
    try:
        preview = song.edit(edits, dry_run=True, diff=True)
        if not preview["changed"]:
            return {"ok": True, "bars": [], "file": song.to_bytes("musicxml")}
        expected = preview.get("diff")
        if not accept(expected):
            return {"ok": False, "mistakes": [], "refused": expected}
        done = song.edit(edits, message=f"{len(edits)} edits", diff=True)
    except ClefcoreError as error:
        return {"ok": False, "mistakes": mistakes(error)}
    if done.get("diff") != expected:                     # another program changed the same bars after the preview
        song.undo()
        return {"ok": False, "mistakes": [], "refused": done.get("diff")}
    return {"ok": True, "bars": done["bars"], "file": song.to_bytes("musicxml")}


def mistakes(error: ClefcoreError) -> list[dict]:
    """Each command that failed, in a form that a person or an agent can correct."""
    first = {"command_index": None, "command": "", "error": error.message, **error.details}
    return [{"number": x["command_index"], "command": x["command"], "error": x["error"], "try": x.get("suggestion", ""),
             "after_another": x.get("may_follow", False)} for x in error.details.get("failed", [first])]


def differences(name: str, original: bytes) -> dict:
    """What is different now from the file that was received, bar by bar."""
    found = Project(FOLDER / f"{name}.clef").compare(original, kind="notation")
    return {"same": found["same"], "bars": [row["bar"] for row in found["bars"]]}


# try it with a short score
tune = Project.new(bars=2, parts="violin")
tune.write("11 b1: C5/4 D5 E5 F5 | G5/1")
original = tune.to_bytes("musicxml")

print(receive("tune", original))
print(change("tune", ["ptch b1.2:D5 A4", "dyn b9.1 p"], "anna")["mistakes"])
answer = change("tune", ["pitch b1.2:D5 A4", "dyn b1.1 p"], "anna")
print(answer["bars"], len(answer["file"]))
print(differences("tune", original))
```

- **What was lost.** `not_represented` names the elements of the file that a project cannot hold, with their bars. To refuse such a file, give `strict=True`.
- **Preview.** `dry_run=True` checks the edits and saves nothing. With `diff=True` the answer has each bar before and after.
- **Errors.** `error.code` is the kind of error, the same number as the [exit code](CLI.md#exit-codes) of the command line: 2 for a mistake in the request, 6 for a file. `details` has the command and
  the suggestion, and `failed` has [every command that failed](CLI.md#mistakes-in-a-batch) when there are several.
- **Going back.** `undo` adds a version with the music of the one before, so what was refused stays in the history. It takes back the last version, whoever made it. `restore` goes back to any version, or to a tag.
- **Not trusted input.** Do not take a file name from a request: `name` above should come from your program. For a model, [`Tools`](Tool-calling.md#which-files-a-model-can-use) holds the calls to one folder.

`compare` looks at two scores, such as the result and the original, and `diff` at two versions of one project.

## Several programs and one project

Give each program, or each person, a name with `author`. `log` and `blame` then say who made each version and who last changed each bar.

```python
from clefcore import Project

Project.new("shared.clef", bars=2, parts="violin", author="importer")
Project("shared.clef", author="anna").write("11 b1: C5/4 D5 E5 F5")
Project("shared.clef", author="agent:reviewer").edit(["dyn b1.1 p"])
print([version["author"] for version in Project("shared.clef").log()["versions"]])
print(Project("shared.clef").blame()["bars"])
```

Two programs can write to one project on the same computer. Each edit is applied to the score as it is at that moment and becomes a version of its own, so none is lost. But a preview can be
old when the edit comes, so the program above compares what the edit did with what was accepted, and takes it back when they differ. [`only_bars`](CLI.md) refuses an edit that would change other bars. When each works for a long
time, give each a copy of the project and join the results with [`merge`](History.md).

Keep the projects on a local disk. They are ordinary files: copy them for a backup, and see [Files](Files.md) for what is inside.

## What may change

Clefcore is in beta. Until version 1.0:

- a new version opens the projects of the earlier ones. An earlier version may not open those of a later one, and says so;
- names of operations and arguments, and the words of messages, may change. The [changelog](../CHANGELOG.md) names every change. Do not take a message apart in a program: use `code`,
  `command_index` and the other fields;
- answers may get new fields, so ignore those that you do not know. [Answers](Answers.md) lists them all.

Fix the version that your program uses, with `clefcore==VERSION`, and read the changelog before you change it. The program above needs a version after 0.4.0b1.

## Names of the operations

Python and MCP call every argument by the same name. The command line writes the options with dashes, such as `--dry-run` for `dry_run`, and the last column has those with another word.

<!-- reference:start -->

<div align="center">

| Python | Command line | MCP | Another name on the command line |
|:---|:---|:---|:---|
| `guide` | `guide` | `guide` | — |
| `new` | `new` | `new` | `path`: `file` |
| `open` | each command names the project | `open` | — |
| `import_file` | `import` | `import` | `path`: `file` |
| `info` | `info` | `info` | — |
| `show` | `show` | `show` | `version`: `--at` |
| `describe` | `describe` | `describe` | `version`: `--at` |
| `view` | `view` | `view` | `version`: `--at` |
| `write` | `write` | `write` | — |
| `append` | `append` | `append` | `start`: `--from`, `bar`: `--in` |
| `edit` | `edit` | `edit` | — |
| `unfold` | `unfold` | `unfold` | — |
| `performance` | `performance` | `performance` | — |
| `align` | `align` | `align` | `version`: `--at` |
| `fit` | `fit` | `fit` | `version`: `--at` |
| `reference` | `reference` | `reference` | — |
| `compare` | `compare` | `compare` | `version`: `--at` |
| `compare_files` | `compare`, with two files | `compare_files` | — |
| `apply_structure` | `apply-structure` | `apply_structure` | — |
| `check` | `check` | `check` | — |
| `repair` | `repair` | `repair` | — |
| `render` | `render` | `render` | `version`: `--at` |
| `proof` | `proof` | `proof` | `version`: `--at` |
| `export` | `export` | `export` | — |
| `log` | `log` | `log` | — |
| `diff` | `diff` | `diff` | — |
| `restore` | `restore` | `restore` | — |
| `undo` | `undo` | `undo` | — |
| `redo` | `redo` | `redo` | — |
| `merge` | `merge` | `merge` | — |
| `revert` | `revert` | `revert` | — |
| `join` | `join` | `join` | — |
| `overlay` | `overlay` | `overlay` | — |
| `find` | `find` | `find` | `range`: `--in` |
| `summary` | `summary` | `summary` | — |
| `tag` | `tag` | `tag` | — |
| `blame` | `blame` | `blame` | — |
| `compact` | `compact` | `compact` | — |
| `upgrade` | `upgrade` | — | — |
| `flatten` | `flatten` | — | — |
| `instruments` | `instruments` | `instruments` | — |
| `from_bytes` | — | — | — |
| `to_bytes` | — | — | — |
| `save` | — | — | — |
| — | `help` | — | — |
| — | `mcp` | — | — |
| `Tools` calls every tool | — | `run_read`, `run_write` | — |

</div>

<!-- reference:end -->

<!-- pages -->

---

← [Answers](Answers.md) · [Documentation](Home.md) · [Import and export](Import-export.md) →
