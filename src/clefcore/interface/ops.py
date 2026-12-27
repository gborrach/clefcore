"""One semantics for the Python API, the CLI and the MCP server.

Every operation returns a JSON-ready dict with "schema": "clefcore-answer/1"; failures raise ClefcoreError with
an exit code: 1 invalid score, 2 bad input, 3 a defect of clefcore, 4 missing component, 5 conflict, 6 file error.
"""
from __future__ import annotations

import functools
import inspect
import os
import re
from collections.abc import Iterable
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import __version__
from .. import files as disk
from ..files import Folder, InMemory
from ..editing.edit import EditError, apply_batch, apply_command
from ..adapters.extras import MissingComponent
from ..score.instruments import TABLE as INSTRUMENTS
from ..score.model import excerpt, new_score, only_parts
from ..score.pitch import Key, MusicError, parse_key, parse_meter
from ..history.project import Changed, Project, ProjectError, is_project
from ..editing.limits import Limit
from ..editing.compact import expand, grouped, show_compact
from ..editing.cleftext import _bare, address_text, format_whole, lane_text, parse_range, parse_ranges, parse_whole, show, show_marks, show_settings, tempo_mark
from ..score.validate import errors, validate

if TYPE_CHECKING:
    from .. import answers
    from ..review.compare import Source

SHOWN = 20                       # how many errors an answer lists
SCHEMA = "clefcore-answer/1"         # of every answer; the score itself is clefcore/1


class ClefcoreError(Exception):
    def __init__(self, code: int, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code: int = code
        self.message: str = message
        self.details: dict[str, Any] = details

    def __str__(self) -> str:
        """The message with the command that failed and the suggestion, as a traceback shows it."""
        lines = [self.message]
        if self.details.get("command"):
            lines.append(f"command {self.details.get('command_index') or 1}: {self.details['command']}")
        if self.details.get("suggestion"):
            lines.append(f"suggestion: {self.details['suggestion']}")
        text = "\n  ".join(lines)
        for x in self.details.get("failed", [])[1:]:
            text += f"\ncommand {x['command_index']} failed too: {x['error']}\n  " + "\n  ".join(
                [x["command"]] + ([f"suggestion: {x['suggestion']}"] if "suggestion" in x else [])
                + (["it may be right once the earlier ones are corrected"] if "may_follow" in x else []))
        if more := self.details.get("failed_left_out"):
            text += f"\nand {more} more command{'s' if more > 1 else ''} failed"
        return text

    def to_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "ok": False, "error": self.message, "exit_code": self.code, **self.details}


class Session:
    """The project that a server goes on using, kept in memory between its calls while the file stays the same."""

    def __init__(self) -> None:
        self.path, self.project = "", None
        self.found: tuple | None = None                     # the stamp of the project as the operation got it

    def open(self, path: str) -> Project:
        if self.project is None or not self.project.is_current():
            self.project = None                             # freed before the next one is read
            self.project = Project.open(path)
        self.found = self.project.stamp
        return self.project

    @contextmanager
    def call(self, path: str, reads: bool):
        """Use the project at a path during one operation. One that may change it leaves it here only if it saved it: after an
        error, or a change that was not saved, the next call reads the file again."""
        if not path:                                        # it works on files of its own, as `merge` does
            yield
            return
        if path != self.path:
            self.path, self.project = path, None
        self.found = None
        token = SESSION.set(self)
        done = False
        try:
            yield
            done = reads or self.found is None or self.project is not None and self.project.stamp != self.found
        finally:
            SESSION.reset(token)
            if not done:
                self.project = None


SESSION: ContextVar[Session | None] = ContextVar("session", default=None)


def folder(path: str | os.PathLike[str]) -> Folder:
    """The only folder whose files a model may use."""
    if not Path(path).is_dir():
        raise ClefcoreError(6, f"no folder {path}")
    return Folder(path)


def places(only: Folder, names: dict[str, Any]) -> dict[str, Any]:
    """The full path of each file that a call names, or of each in a list, when all are in the folder."""
    try:
        return {k: [only.place(x) for x in v] if isinstance(v, list) else only.place(v) for k, v in names.items()}
    except disk.Outside as exc:
        raise ClefcoreError(6, str(exc)) from None


@contextmanager
def only_in(only: Folder | None):
    """Hold the operations inside to the files of a folder."""
    token = disk.ONLY_IN.set(only)
    try:
        yield
    finally:
        disk.ONLY_IN.reset(token)


def _open(path: str) -> Project:
    session = SESSION.get()
    try:
        return session.open(path) if session is not None and path == session.path else Project.open(path)
    except ProjectError as exc:
        raise ClefcoreError(6, _file_error(exc)) from None


def _file_error(exc: Exception) -> str:
    """What went wrong with a file, named as the caller named it and not as a temporary file."""
    if not isinstance(exc, OSError) or not exc.filename:
        return str(exc)
    if exc.filename2 and Path(os.fsdecode(exc.filename2)).is_dir():       # the destination of the temporary file
        return f"{os.fsdecode(exc.filename2)} is a folder, not a file"
    path = Path(os.fsdecode(exc.filename))
    folder = path.parent
    if path.name.startswith(".clefcore-"):                  # a file is written beside its destination first
        path = folder
        if not folder.is_dir():
            return f"cannot write there: the folder {folder} does not exist"
        if isinstance(exc, PermissionError):
            return f"cannot write in the folder {folder}: permission denied"
        return f"cannot write in the folder {folder}: {exc.strerror}"
    if isinstance(exc, FileNotFoundError):
        return f"no file {path}" if folder.is_dir() else f"cannot use {path}: the folder {folder} does not exist"
    if path.is_dir():
        return f"{path} is a folder, not a file"
    return f"cannot use {path}: {exc.strerror}"


def _checked(name: str, kind: str, value):
    """An argument as its annotation says, or a ClefcoreError that names it."""
    def wrong(expected: str) -> ClefcoreError:
        return ClefcoreError(2, f"{name} must be {expected}, not {type(value).__name__} {value!r:.60}")
    if kind == "str":
        if isinstance(value, os.PathLike):
            value = os.fspath(value)
        if not isinstance(value, str):
            raise wrong("a string")
    elif kind in ("int", "int | None"):
        if isinstance(value, str) and value.strip().lstrip("-").isdigit():
            value = int(value)
        if not isinstance(value, int) or isinstance(value, bool):
            raise wrong("a whole number")
    elif kind == "float | None":
        try:
            number = float("nan" if isinstance(value, bool) else value)
        except (TypeError, ValueError):
            number = float("nan")
        if number != number:
            raise wrong("a number")
        value = number
    elif kind == "int | str" and (not isinstance(value, (int, str)) or isinstance(value, bool)):
        raise wrong("a version number or a tag")
    elif kind == "bool" and not isinstance(value, int):
        raise wrong("True or False")
    elif kind in ("list[str]", "list[str] | None"):
        items = list(value) if isinstance(value, Iterable) and not isinstance(value, str) else [None]
        if not all(isinstance(x, str) for x in items):
            raise wrong("a list of strings, one command each" if name == "commands" else "a list of strings")
        value = items
    return value


TRIES = 50


def _operation(fn):
    """An operation whose arguments are checked before it runs. It runs again when another process changed the project meanwhile."""
    signature = inspect.signature(fn)

    @functools.wraps(fn)
    def run(*args, **kwargs):
        try:
            bound = signature.bind(*args, **kwargs)
        except TypeError:
            return fn(*args, **kwargs)                      # Python names the function and a close argument
        for name, value in bound.arguments.items():
            p = signature.parameters[name]
            if value is None and p.default is not p.empty:
                bound.arguments[name] = p.default           # None asks for the default
            else:
                bound.arguments[name] = _checked(name, str(p.annotation), value)
        for left in reversed(range(TRIES)):
            try:
                answer = fn(*bound.args, **bound.kwargs)
                break
            except Changed as exc:                          # the same operation, on the project as it is now
                if not left:
                    raise ClefcoreError(5, f"other programs keep changing {exc}; nothing was written, try again") from None
        return {**answer, "dry_run": True} if bound.arguments.get("dry_run") else answer
    return run


def _allowed(name: str) -> None:
    """Refuse a name that the operation made up, such as that of a page, when a model may not use that file."""
    try:
        disk.allow(name)
    except disk.Outside as exc:
        raise ClefcoreError(6, str(exc)) from None


def _protect(*files: str) -> None:
    """Refuse to write an exported, drawn or aligned file over a project, whose history would be lost."""
    for name in files:
        _allowed(name)
        if name.lower().endswith(".clef"):
            raise ClefcoreError(6, f"{name} names a project (.clef), which only project operations write; "
                                   "choose another file name, or copy the .clef file to keep a duplicate")
        if is_project(name):
            raise ClefcoreError(6, f"{name} holds a clefcore project and would be overwritten; choose another file name")


def _ok(**data) -> Any:                             # each operation says which answer it is
    return {"schema": SCHEMA, "ok": True, **data}


@_operation
def new(path: str, meter: str = "4/4", key: str = "C", bars: int = 4, parts: str = "piano", pickup: str = "",
        title: str = "", composer: str = "", subtitle: str = "", arranger: str = "", lyricist: str = "",
        poet: str = "", translator: str = "", copyright: str = "",
        tempo: str = "", author: str = "user") -> answers.NewAnswer:
    try:
        meta = {"title": title, "composer": composer, "subtitle": subtitle, "arranger": arranger, "lyricist": lyricist, "poet": poet,
                "translator": translator, "copyright": copyright}
        score = new_score(parse_meter(meter), parse_key(key), int(bars),
                          tuple(p.strip() for p in parts.split(",") if p.strip()),
                          parse_whole(pickup) if pickup else None, meta)
        if tempo:
            score = apply_command(score, f"tempo b{score.bars[0].number} {tempo}")
    except (MusicError, ValueError) as exc:
        raise ClefcoreError(2, str(exc)) from None
    try:
        project = Project.create(path, score, author)
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(file=str(path), version=project.version, parts=[p.id for p in score.parts],
               bar_count=len(score.bars), show=show_compact(score))


@_operation
def import_file(source: str, path: str, strict: bool = False, author: str = "user", quantize: str = "auto") -> answers.ImportAnswer:
    """Create a project from MusicXML, MXL, MIDI, a .cleft text file (clefcore/2, lossless, ids kept),
    or a PDF or image of printed music (through an installed Audiveris);
    the report lists what the model does not represent, and what it only keeps to write it back.
    `quantize` applies to MIDI: auto, off, or a grid such as 1/16."""
    from ..adapters.extras import FORMATS, MissingComponent, read_other
    from ..formats.midi import read_midi
    from ..formats.musicxml_reader import read_musicxml
    low = source.lower()
    if is_project(source):
        raise ClefcoreError(2, f"{source} is a clefcore project already and needs no import",
                            suggestion="use it as it is, or copy the file to keep a duplicate")

    def read_cleft(name):
        from ..formats.musicxml_reader import ImportReport
        from ..formats.textformat import loads
        return loads(disk.text_of(name)), ImportReport()
    from ..adapters.omr import is_scan, read_scan
    reader = read_midi if low.endswith((".mid", ".midi")) else read_cleft if low.endswith(".cleft") \
        else read_scan if is_scan(low) else read_other if Path(low).suffix in FORMATS else read_musicxml
    try:
        score, report = reader(source, quantize) if reader is read_midi else reader(source)
    except MissingComponent as exc:
        raise ClefcoreError(4, str(exc)) from None
    except FileNotFoundError:
        raise ClefcoreError(6, f"no file {source}") from None
    except (MusicError, ValueError) as exc:
        raise ClefcoreError(2, str(exc)) from None
    except OSError as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    issues = validate(score)
    bad = [str(i) for i in issues if i.level == "error"]
    if bad:
        raise ClefcoreError(1, f"the imported score is not valid ({len(bad)} error(s))", errors=bad[:50],
                      report=report.to_dict())
    if strict and not report.lossless:
        raise ClefcoreError(1, "the file holds elements this version does not represent (strict mode)",
                      report=report.to_dict())
    try:
        project = Project.create(path, score, author, f"import {Path(source).name}")
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(file=str(path), version=project.version, parts=[p.id for p in score.parts], bar_count=len(score.bars),
               lossless=report.lossless, report=report.to_dict(),
               warnings=[str(i) for i in issues if i.level == "warning"][:50])


@_operation
def show_text(path: str, bars: str = "", part: str = "", ids: bool = False, marks: bool = False,
              version: int | None = None, concert: bool = False, long: bool = False) -> answers.ShowAnswer:
    project = _open(path)
    try:
        score = project.state(version) if version is not None else project.score
    except ProjectError as exc:
        raise ClefcoreError(2, str(exc)) from None
    try:
        ranges: list = parse_ranges(score, bars) if bars.strip(", ") else [(None, None)]
        if part:
            score.part(part)
        text = "\n".join((show if long else show_compact)(score, a, b, part or None, ids, concert) for a, b in ranges)
        signs = list(dict.fromkeys(x for a, b in ranges for x in show_marks(score, part or None, a, b).splitlines())) if marks else []
        marks_text = "\n".join(signs if long else grouped(signs))
    except MusicError as exc:
        raise ClefcoreError(2, str(exc)) from None
    return _ok(version=project.version if version is None else version, text=text,
               **({"marks": marks_text} if marks else {}))


@_operation
def describe(path: str, bars: str = "", part: str = "", version: int | None = None, concert: bool = False) -> answers.DescribeAnswer:
    """The score in full sentences, one paragraph a bar, for screen readers."""
    from ..review.describe import describe as describe_text
    project = _open(path)
    try:
        score = project.state(version) if version is not None else project.score
        first = last = None
        if bars:
            _, _, _, first, last = parse_range(bars)
            score.bar_index(first), score.bar_index(last)
        if part:
            score.part(part)
        text = describe_text(score, first, last, part or None, concert)
    except (ProjectError, MusicError) as exc:
        raise ClefcoreError(2, str(exc)) from None
    return _ok(version=project.version if version is None else version, text=text)


@_operation
def view(path: str, kind: str, bars: str = "", part: str = "", version: int | None = None,
         as_written: bool = False, without_ornaments: bool = False, without_fermatas: bool = False,
         written_pitch: bool = False) -> answers.ViewAnswer:
    """The score's information of one kind or several: notation, graphics, playback. Notation is at sounding pitch, as playback, unless `written_pitch`."""
    from ..review.views import views
    project = _open(path)
    try:
        score = project.state(version) if version is not None else project.score
        first = last = None
        if bars:
            _, _, _, first, last = parse_range(bars)
        found = views(score, tuple(k.strip() for k in kind.split(",")), first, last, part or None, as_written,
                      not without_ornaments, not without_fermatas, written_pitch)
    except (ProjectError, MusicError) as exc:
        raise ClefcoreError(2, str(exc)) from None
    return _ok(version=project.version if version is None else version, **found)


@_operation
def info(path: str) -> answers.InfoAnswer:
    from ..review.views import transposition_rows
    from ..score.model import sound_dict
    project = _open(path)
    s = project.score
    return _ok(version=project.version, meta=dict(s.meta), **({"concert_pitch": True} if s.concert else {}),
               parts=[{"id": p.id, "name": p.name, "instrument": p.instrument, "staves": p.staves,
                       "clefs": [f"staff {st} {c}" for _, st, c in p.clefs],
                       **({"keys": [f"b{s.bars[i].number} {k.name if k else 'off'}" for i, k in p.keys]} if p.keys else {}),
                       **({"written_keys": [Key(x).name for x in p.written_keys]} if p.written_keys else {}),
                       **({"transposition": [f"b{s.bars[s.bar_of(at)].number} C4 sounds {sound}" for at, sound in rows]}
                          if (rows := transposition_rows(p)) else {}),
                       **({"sound": [{"bar": s.bars[s.bar_of(at)].number, **sound_dict(x)} for at, x in p.sounds]} if p.sounds else {})}
                      for p in s.parts],
               bar_count=len(s.bars), first_bar=s.bars[0].number, last_bar=s.bars[-1].number,
               pickup=s.has_pickup, not_counted=[b.number for b in s.bars if not b.counted],
               meters=[f"b{s.bars[i].number} {m.text}" + (" (not printed)" if m.hidden else "") for i, m in s.meters],
               keys=[f"b{s.bars[i].number} {k.name}" + (" (not printed)" if k.hidden else "") for i, k in s.keys],
               tempos=[f"{_bare(address_text(s, s.parts[0].id, 1, t.at))} {tempo_mark(t, ' per ')}"
                       + (f" {t.text}" if t.text else "") + (f" (printed {t.shown})" if t.shown else " (not printed)" if t.playback_only else "")
                       for t in s.tempos])


@_operation
def write(path: str, text: str, fill: bool = False, dry_run: bool = False, author: str = "user",
          message: str = "", diff: bool = False,
          only_bars: str = "", only_parts: str = "") -> answers.WriteAnswer:
    lines = score_bars(text)
    if not lines:
        raise ClefcoreError(2, "give a line for each voice, e.g. `11 b1: C4/4 D4 E4/2 | F4/1`")
    prefix = "write --fill " if fill else "write "
    return edit(path, [prefix + line for line in lines], dry_run, author, message, diff, only_bars, only_parts)


@_operation
def append(path: str, lane: str, text: str, start: str = "", dry_run: bool = False, author: str = "user",
           message: str = "", bar: str = "", diff: bool = False,
           only_bars: str = "", only_parts: str = "") -> answers.AppendAnswer:
    if start and bar:
        raise ClefcoreError(2, "give `from` an address or `in` a bar, not both: an address names its bar")
    where = f" from {start}" if start else f" in b{str(bar).removeprefix('b')}" if bar else ""
    items = " ".join(score_bars(text))
    if not items:
        raise ClefcoreError(2, "give notes one after the other, e.g. `C4/4 D4/8 E4`")
    return edit(path, [f"append {lane}{where}: {items}"], dry_run, author, message, diff, only_bars, only_parts)


@_operation
def edit(path: str, commands: list[str], dry_run: bool = False, author: str = "user", message: str = "", diff: bool = False,
         only_bars: str = "", only_parts: str = "") -> answers.EditAnswer:
    # a string of several lines holds a command on each, as a file does; a text in double quotes may have lines of its own
    commands = [c.strip() for text in commands for c in re.findall(r'(?:"(?:\\.|[^"\\])*"|[^\r\n])+', text)]
    commands = [c for c in commands if c and not c.startswith("#")]
    if not commands:
        raise ClefcoreError(2, "give at least one command, e.g. `dyn b1.1 p`")
    given, commands, owner = commands, [], []             # a command may hold several, for one voice
    for k, text in enumerate(given, 1):
        try:
            found = expand(text)
        except MusicError:
            found = [text]                                # it fails in the batch, with the same words
        commands += found
        owner += [k] * len(found)
    project = _open(path)
    from ..adapters.extras import MissingComponent
    try:
        limit = Limit.of(project.score, only_bars, only_parts)
    except MusicError as exc:
        raise ClefcoreError(2, str(exc)) from None
    try:
        result = apply_batch(project.score, commands, project.clipboard, limit)
    except MissingComponent as exc:
        raise ClefcoreError(4, str(exc)) from None
    except EditError as exc:
        details = {"command_index": owner[exc.index - 1] if exc.index else exc.index, "command": exc.command}
        if exc.suggestion:
            details["suggestion"] = exc.suggestion
        if exc.problems:
            details["errors"] = exc.problems[:SHOWN]
        if len(exc.failures) > 1:
            details["failed"] = [{"command_index": owner[x.index - 1], "command": x.command, "error": x.error,
                                  **({"suggestion": x.suggestion} if x.suggestion else {}), **({"may_follow": True} if x.may_follow else {})}
                                 for x in exc.failures[:SHOWN]]
            if len(exc.failures) > SHOWN:
                details["failed_left_out"] = len(exc.failures) - SHOWN
        raise ClefcoreError(1 if exc.invalid else 2, str(exc), **details) from None
    data = {"changed": result.changed, "bars": result.bars, "warnings": [str(w) for w in result.warnings],
            "dropped": list(result.dropped), "left_out": list(result.left_out),
            "notes": list(result.notes) + [f"to print it all the same: {x} --force" for x in result.left_out if x.startswith(("meter ", "key "))]}
    if diff:
        from ..review.changes import changes
        data["diff"] = {k: v for k, v in changes(project.score, result.score).items() if k not in ("same", "not_compared")}
    clip_changed = result.clipboard != project.clipboard
    if clip_changed and not dry_run:
        project.clipboard = result.clipboard
    if not result.changed:
        if clip_changed and not dry_run:
            try:
                project.save()
            except (ProjectError, OSError) as exc:
                raise ClefcoreError(6, _file_error(exc)) from None
            return _ok(version=project.version, reason="copied to the clipboard", **data)
        return _ok(version=project.version, reason="the commands changed nothing", **data)
    if dry_run:
        return _ok(version=project.version,
                   preview=show_compact(result.score, min(result.bars), max(result.bars)) if result.bars else "", **data)
    msg = message or "; ".join(given)[:200]
    try:
        n = project.commit(result.score, author, msg, [c for c in commands if c.strip()], result.bars)
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(version=n, **data)


def _reference(project: Project, reference: str) -> Source:
    """The reference: a file, or the one stored in the project."""
    from ..review.compare import Source, read_source
    if reference:
        return read_source(reference)
    stored = project.reference_score()
    if stored is None:
        raise ClefcoreError(2, "no reference: give a file, or store one with `clefcore reference PROJECT FILE`")
    return Source(*stored, project.reference["name"])


@_operation
def reference(path: str, source: str = "", clear: bool = False) -> answers.ReferenceAnswer:
    """Store a reference in the project (MusicXML, MXL, notated MIDI or a .clef project), show the
    stored one, or remove it. compare and apply-structure use it when they are given no file."""
    import hashlib

    from ..review.compare import load_reference
    from ..adapters.extras import MissingComponent
    project = _open(path)
    notes: list[str] = []                              # of a scan: what the program that read it said
    try:
        if clear:
            project.set_reference(None)
        elif source:
            score, spelled = load_reference(source, notes)
            project.set_reference(score, Path(source).name, hashlib.sha256(disk.read_bytes(source)).hexdigest(), spelled)
    except MissingComponent as exc:
        raise ClefcoreError(4, str(exc)) from None
    except FileNotFoundError:
        raise ClefcoreError(6, f"no file {source}") from None
    except (MusicError, ProjectError, ValueError) as exc:
        raise ClefcoreError(2, str(exc)) from None
    except OSError as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    r = project.reference
    if not r:
        return _ok(version=project.version, reference=None)
    ref = project.reference_score()[0]
    return _ok(version=project.version, reference={"name": r["name"], "sha256": r["sha256"], "bar_count": len(ref.bars),
                                                   "parts": [p.id for p in ref.parts]}, **({"notes": notes} if notes else {}))


@contextmanager
def _reading(source: str):
    """The errors of reading a score from a file, as those of an operation."""
    try:
        yield
    except MissingComponent as exc:
        raise ClefcoreError(4, str(exc)) from None
    except FileNotFoundError:
        raise ClefcoreError(6, f"no file {source}") from None
    except (ProjectError, MusicError, ValueError) as exc:
        raise ClefcoreError(2, str(exc)) from None
    except OSError as exc:
        raise ClefcoreError(6, _file_error(exc)) from None


def _kinds(kind: str) -> tuple[str, ...]:
    from ..review.kinds import kinds_of
    try:
        return kinds_of(kind)
    except MusicError as exc:
        raise ClefcoreError(2, str(exc)) from None


def _compared(score: Source, ref: Source, kinds: tuple[str, ...]) -> dict:
    from ..review.compare import compare as compare_scores
    not_read = [f"{which} {x.name}: {what}" for which, x in (("score", score), ("reference", ref)) for what in x.not_read]
    notes = [*score.notes, *ref.notes]
    return {**compare_scores(score.score, ref.score, ref.spelled, kinds, score.spelled), "score_name": score.name,
            "reference_name": ref.name, "not_read": not_read, **({"notes": notes} if notes else {})}


@_operation
def compare(path: str, reference: str = "", version: int | None = None, kind: str = "notation") -> answers.CompareAnswer:
    """What is missing or extra against a reference: MusicXML, MXL, notated MIDI, .cleft or another project; without a
    file, the reference stored in the project. `kind` says what is compared beside the notes.
    The score can be such a file as well, and then no project is needed."""
    from ..review.compare import Source
    if disk.is_file(path) and not path.lower().endswith(".clef") and not is_project(path):
        if version is not None:
            raise ClefcoreError(2, f"{path} is not a project, so it has no versions")
        if not reference:
            raise ClefcoreError(2, f"no reference: give a second file to compare {path} with")
        return compare_files(path, reference, kind)
    kinds = _kinds(kind)
    project = _open(path)
    with _reading(reference):
        score = project.state(version) if version is not None else project.score
        result = _compared(Source(score, True, Path(path).name), _reference(project, reference), kinds)
    return _ok(version=project.version if version is None else version, **result)


@_operation
def compare_files(score: str, reference: str, kind: str = "notation") -> answers.CompareFilesAnswer:
    """`compare` for two files of any kind that it reads. Nothing is written."""
    from ..review.compare import read_source
    kinds = _kinds(kind)
    with _reading(score):
        mine = read_source(score)
    with _reading(reference):
        theirs = read_source(reference)
    return _ok(**_compared(mine, theirs, kinds))


@_operation
def apply_structure(path: str, reference: str = "", dry_run: bool = False, author: str = "user") -> answers.ApplyStructureAnswer:
    """Copy keys, tempo marks, rehearsal marks, repeats, voltas, jumps, part groups and missing score
    text from a reference with the same bars. Meters are copied only where bar lengths agree."""
    from dataclasses import replace as _replace

    project = _open(path)
    with _reading(reference):
        source = _reference(project, reference)
    ref, name, notes = source.score, source.name, {"notes": list(source.notes)} if source.notes else {}
    from ..score.model import same_grid
    score, ref = same_grid(project.score, ref)
    if [b.length for b in score.bars] != [b.length for b in ref.bars]:
        raise ClefcoreError(5, "the reference has different bars (count, pickup or lengths); apply-structure needs the "
                         "same bars. Change the meter or insert bars first")
    ids = {p.id for p in score.parts}
    groups = tuple(g for g in ref.groups if g.first in ids and g.last in ids) or score.groups
    bars = tuple(_replace(b, barline=r.barline, repeat_start=r.repeat_start, repeat_end=r.repeat_end,
                          counted=r.counted)
                 for b, r in zip(score.bars, ref.bars))
    meta = dict(ref.meta)
    meta.update(dict(score.meta))
    of_ref = {p.id: p for p in ref.parts}
    parts = tuple(_replace(p, keys=q.keys, written_keys=q.written_keys) if (q := of_ref.get(p.id)) else p for p in score.parts)
    new = _replace(score, parts=parts, keys=ref.keys, meters=ref.meters, tempos=ref.tempos, rehearsal=ref.rehearsal, bars=bars,
                   voltas=ref.voltas, jumps=ref.jumps, groups=groups, meta=tuple(sorted(meta.items())))
    issues = validate(new)
    bad = [str(i) for i in issues if i.level == "error"]
    if bad:
        raise ClefcoreError(1, "the structure of the reference does not fit this score", errors=bad[:20])
    changes = [name for name, a, b in (("keys", (score.keys, [p.keys for p in score.parts]), (new.keys, [p.keys for p in new.parts])), ("meters", score.meters, new.meters),
                                       ("tempo marks", score.tempos, new.tempos),
                                       ("rehearsal marks", score.rehearsal, new.rehearsal),
                                       ("bar lines and repeats", score.bars, new.bars), ("voltas", score.voltas, new.voltas),
                                       ("jumps", score.jumps, new.jumps), ("part groups", score.groups, new.groups),
                                       ("score text", score.meta, new.meta)) if a != b]
    if not changes or dry_run:
        return _ok(version=project.version, changed=bool(changes), changes=changes, **notes)
    try:
        n = project.commit(new, author, f"apply structure from {name}", [f"# apply-structure {name}"], [])
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(version=n, changed=True, changes=changes, **notes)


@_operation
def unfold(path: str, dry_run: bool = False, author: str = "user", message: str = "") -> answers.UnfoldAnswer:
    """Write the repeats, voltas and jumps out in the order they are played, as a new version.
    Bars are numbered from 1 as played and notes get new ids."""
    from ..score.unfold import unfold as unfold_score
    project = _open(path)
    before = project.score
    try:
        score, _ = unfold_score(before)
    except MusicError as exc:
        raise ClefcoreError(1, str(exc)) from None
    if score is before:
        return _ok(version=project.version, changed=False,
                   reason="the score has no repeats, voltas or jumps to unfold")
    if dry_run:
        return _ok(version=project.version, changed=True, bar_count=len(score.bars),
                   preview=show_compact(score, score.bars[0].number, score.bars[-1].number))
    msg = message or "unfold: repeats, voltas and jumps written out as played"
    from ..editing.edit import touched_bars
    try:
        n = project.commit(score, author, msg, ["# unfold"], touched_bars(before, score))
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(version=n, changed=True, bar_count=len(score.bars))


@_operation
def check(path: str) -> answers.CheckAnswer:
    project = _open(path)
    issues = validate(project.score)
    errors = [str(i) for i in issues if i.level == "error"]
    if errors:
        raise ClefcoreError(1, f"{len(errors)} error(s)", errors=errors,
                      warnings=[str(i) for i in issues if i.level == "warning"])
    return _ok(version=project.version, valid=True, warnings=[str(i) for i in issues])


@_operation
def repair(path: str, codes: str = "", dry_run: bool = False, author: str = "user", message: str = "") -> answers.RepairAnswer:
    """Preview or apply targeted repairs for score diagnostics: empty voices, open ties and
    overlapping events or hairpins, repeats with no start sign, marks without their notes, a pitch twice in a chord, and, only when named, signs that say what is in
    force already. Each repair names the problem and the proposed change; only the selected ones are
    made, and the repaired score must be valid to be committed as a new version."""
    from ..score.repair import CODES, ON_REQUEST, apply, find
    project = _open(path)
    before = project.score
    selected = tuple(dict.fromkeys(c.strip() for c in codes.split(",") if c.strip()))
    for c in selected:
        if c not in CODES:
            raise ClefcoreError(2, f"unknown repair {c!r}; choose from: {', '.join(CODES)}")
    chosen = find(before, selected)
    if not chosen:
        more = {} if selected else {r.code: 0 for r in find(before, ON_REQUEST)}
        reason = "none of the selected repairs apply" if selected and find(before) else "the score has no repairable diagnostics"
        return _ok(version=project.version, changed=False,
                   reason=reason + "".join(f"; `repair {code}` removes signs that say what is in force already" for code in more))
    shown = [{"code": r.code, "where": r.where, "problem": r.problem, "fix": r.fix} for r in chosen]
    if dry_run:
        return _ok(version=project.version, changed=True, repairs=shown)
    new = apply(before, selected or None)
    bad = [str(i) for i in errors(validate(new))]
    if bad:
        raise ClefcoreError(1, f"the repairs left {len(bad)} error(s)", errors=bad[:20])
    msg = message or "repair: " + ", ".join(dict.fromkeys(r.code for r in chosen))
    from ..editing.edit import touched_bars
    try:
        n = project.commit(new, author, msg, ["# repair"], touched_bars(before, new))
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(version=n, changed=True, repairs=shown)


def _parse_bars(text: str) -> tuple[int, int]:
    """A bar range like 5-8 or 5 (an optional b prefix is allowed), as (first, last)."""
    text = text.strip()
    if text[:1] in ("b", "B"):
        text = text[1:]
    if "-" in text:
        a, b = text.split("-", 1)
        try:
            return int(a), int(b)
        except ValueError:
            raise ClefcoreError(2, f"bad bar range {text!r}: use e.g. 5-8") from None
    try:
        n = int(text)
    except ValueError:
        raise ClefcoreError(2, f"bad bar range {text!r}: use e.g. 5-8") from None
    return n, n


@_operation
def export(path: str, output: str, format: str = "", parts: str = "", each: bool = False, unfold: bool = False,
           as_written: bool = False, bars: str = "", ties: bool = False, without_ornaments: bool = False,
           without_fermatas: bool = False) -> answers.ExportAnswer:
    """Export the score, or the parts named (part extraction); with `each`, one file a part,
    named OUTPUT with the part id before the extension; with `unfold`, the repeats, voltas and jumps
    written out as they are played (the project is not changed). MIDI plays the repeats unless
    `as_written`, and grace notes and ornaments as heard, unless `without_ornaments`;
    fermatas slow the tempo, unless `without_fermatas`. With `bars` (a range like 5-8), only those bars are exported as an excerpt; with
    `ties`, ties across the excerpt's edges stay open instead of being cut. A `.mxl` output is a zip
    package; a score with movements becomes an opus, one file a movement."""
    project = _open(path)
    names = [p.strip() for p in parts.split(",") if p.strip()]
    try:
        only_parts(project.score, names)
    except MusicError as exc:
        raise ClefcoreError(2, str(exc)) from None
    if each:
        stem, dot, ext = output.rpartition(".")
        if not dot:
            raise ClefcoreError(2, "give the output an extension, e.g. parts.musicxml")
        ids = names or [p.id for p in project.score.parts]
        _protect(*(f"{stem}-{pid}.{ext}" for pid in ids))         # before the first file is written
        files = []
        for pid in ids:
            made = export(path, f"{stem}-{pid}.{ext}", format, pid, unfold=unfold, as_written=as_written,
                                bars=bars, ties=ties, without_ornaments=without_ornaments,
                                without_fermatas=without_fermatas)
            files += made["files"]
        return _ok(version=project.version, files=files, format=made["format"])
    _protect(output)
    score = only_parts(project.score, names)
    if bars:
        first, last = _parse_bars(bars)
        try:
            score = excerpt(score, first, last, ties)
        except MusicError as exc:
            raise ClefcoreError(2, str(exc)) from None
    if unfold:
        from ..score.unfold import unfold as unfolded
        try:
            score, _ = unfolded(score)
        except MusicError as exc:
            raise ClefcoreError(2, str(exc)) from None
    format = format or ("mxl" if output.endswith(".mxl") else "musicxml" if output.endswith((".musicxml", ".xml"))
                  else "midi" if output.endswith((".mid", ".midi"))
                  else "kern" if output.endswith((".krn", ".kern")) else "mei" if output.endswith(".mei")
                  else "cleft" if output.endswith(".cleft") else "")
    if format not in ("musicxml", "mxl", "midi", "kern", "mei", "cleft"):
        raise ClefcoreError(2, "export formats: musicxml (.musicxml or .xml), mxl (.mxl, a zip package; a score "
                               "with movements becomes an opus), midi (.mid), kern (.krn), "
                               "cleft (.cleft, clefcore's lossless text) and mei (.mei, with Verovio)")
    from ..adapters.extras import MissingComponent
    try:
        if format == "cleft":
            from ..formats.textformat import dumps, to_document
            disk.put_text(output, dumps(to_document(score)))
        elif format == "mei":
            from ..review.render import to_mei
            disk.put_text(output, to_mei(score))
        elif format == "kern":
            from ..formats.kern import to_kern
            disk.put_text(output, to_kern(score))
        elif format == "midi":
            from ..formats.midi import write_midi
            write_midi(score, output, unfold=not as_written, ornaments=not without_ornaments,
                       fermatas=not without_fermatas)
        elif format == "mxl":
            from ..formats.musicxml import write_mxl
            write_mxl(score, output)
        else:
            from ..formats.musicxml import write_musicxml
            write_musicxml(score, output)
    except MissingComponent as exc:
        raise ClefcoreError(4, str(exc)) from None
    except MusicError as exc:
        raise ClefcoreError(2, str(exc)) from None
    except OSError as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(version=project.version, files=[str(output)], format=format)


EXTENSIONS = {"musicxml": ".musicxml", "mxl": ".mxl", "midi": ".mid", "kern": ".krn", "mei": ".mei", "cleft": ".cleft"}


def content(data: bytes) -> InMemory:
    """The content of a file, in memory under a name that says what it is."""
    if not isinstance(data, bytes):
        raise ClefcoreError(2, f"the content of a file is bytes, not {type(data).__name__}")
    place = InMemory("in-memory", data)
    start = data[:512].lstrip(b"\xef\xbb\xbf \r\n\t")
    if is_project(place):
        return InMemory("in-memory.clef", data)
    if data[:4] == b"MThd":
        return InMemory("in-memory.mid", data)
    if data[:2] == b"PK" and b"manifest.json" in data:
        return InMemory("in-memory.clef", data)          # a damaged project: opening it says so
    if data[:2] == b"PK":
        return InMemory("in-memory.mxl", data)
    if start[:1] == b"<" or data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return InMemory("in-memory.musicxml", data)
    if start[:1] == b"{":
        return InMemory("in-memory.cleft", data)
    raise ClefcoreError(2, "these bytes are not a score that is read from memory: MusicXML, MXL, MIDI, .cleft or .clef",
                        suggestion="give any other kind as a file")


def place(given: Any, content_too: bool = True) -> str:
    """Where a score is, or goes: a path, the content of a file, or None for an empty place in memory. Anything else is refused by the operation."""
    if given is None:
        return InMemory()
    if isinstance(given, (bytes, bytearray, memoryview)):
        if not content_too:
            raise ClefcoreError(2, "a project is named here; `Project.from_bytes(data)` makes one from the content of a file")
        return content(bytes(given))
    return str(given) if isinstance(given, os.PathLike) else given


def from_bytes(data: bytes, strict: bool = False, quantize: str = "auto", author: str = "user") -> tuple[str, answers.ImportAnswer | None]:
    """A project in memory from the content of a file, and what import said. A .clef needs no import, and keeps its history."""
    found = content(data)
    if found.endswith(".clef"):
        info(found)                                     # a damaged project is refused here
        return found, None
    made = InMemory()
    return made, import_file(found, made, strict=strict, quantize=quantize, author=author)


def to_bytes(path: str, format: str = "clef", **options: Any) -> bytes:
    """The content of the file that `export` would write, or of the project itself."""
    if format == "clef":
        if given := [name for name, value in options.items() if value]:
            raise ClefcoreError(2, f"a project is given whole: {', '.join(given)} belongs to the other formats")
        _open(path)                                     # a damaged one is an error, as anywhere
        return disk.read_bytes(path)
    if format not in EXTENSIONS:
        raise ClefcoreError(2, f"unknown format {format!r}; choose from: clef, {', '.join(EXTENSIONS)}")
    place = InMemory("in-memory" + EXTENSIONS[format])
    export(path, place, format=format, **options)
    return place.data or b""


def save(path: str, output: str | os.PathLike[str]) -> None:
    """The project with its history in a new file."""
    data, target = to_bytes(path), os.fspath(output)
    if disk.exists(target):
        raise ClefcoreError(6, f"{target} exists already; choose another name or remove it")
    try:
        with disk.writing(target) as f:
            f.write(data)
    except OSError as exc:
        raise ClefcoreError(6, _file_error(exc)) from None


def _pages_out(out: str, pages: list[str]) -> list[str]:
    """Write SVG pages, or PNG when OUT ends in .png: OUT, or OUT-1, OUT-2... for several pages."""
    from ..review.render import to_png
    stem, ext = out[:-4], out[-4:]
    files = [out] if len(pages) == 1 else [f"{stem}-{k}{ext}" for k in range(1, len(pages) + 1)]
    _protect(*files)
    for name, svg in zip(files, pages):
        if ext == ".png":
            Path(name).write_bytes(to_png(svg))
        else:
            Path(name).write_text(svg, encoding="utf-8")
    return files


def _drawing(path: str, out: str, version: int | None, draw, pdf: bool = False) -> Any:
    from ..adapters.extras import MissingComponent
    if not out.endswith((".svg", ".png", ".pdf") if pdf else (".svg", ".png")):
        raise ClefcoreError(2, "give a file name ending in .svg or .png" + (", or .pdf" if pdf else
                                                                             " (`proof` also writes .pdf)"))
    project = _open(path)
    try:
        score = project.state(version) if version is not None else project.score
        pages = draw(score)
        if out.endswith(".pdf"):
            from ..review.render import to_pdf
            _protect(out)
            Path(out).write_bytes(to_pdf(pages))
            files = [out]
        else:
            files = _pages_out(out, pages)
    except MissingComponent as exc:
        raise ClefcoreError(4, str(exc)) from None
    except (ProjectError, MusicError) as exc:
        raise ClefcoreError(2, str(exc)) from None
    except OSError as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(version=project.version if version is None else version, files=files)


ENGINES = ("verovio", "musescore")


def _engine(name: str) -> None:
    if name not in ENGINES:
        raise ClefcoreError(2, "the engine is verovio (default) or musescore")


def _by_musescore(path: str, out: str, version: int | None, parts: str, kinds: tuple[str, ...], bars=None, size: float | None = None) -> Any:
    from ..adapters.extras import MissingComponent
    from ..review.render import MAX_BARS, bars_of, musescore_drawing
    if not out.endswith(kinds):
        raise ClefcoreError(2, "give a file name ending in " + ", ".join(kinds[:-1]) + f" or {kinds[-1]}")
    project = _open(path)
    _protect(out)
    try:
        score = project.state(version) if version is not None else project.score
        if bars is not None:
            score = bars_of(score, *bars, limit=MAX_BARS)
        files = musescore_drawing(score, out, [p for p in parts.split(",") if p] or None, trim=bars is not None, protect=_protect, size=size)
    except MissingComponent as exc:
        raise ClefcoreError(4, str(exc)) from None
    except (ProjectError, MusicError) as exc:
        raise ClefcoreError(2, str(exc)) from None
    except OSError as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(version=project.version if version is None else version, files=files)


def _not_broken(result: dict, count: int) -> Any:
    """Verovio fills each line: say so when the score asks for breaks of its own."""
    if count:
        result["warnings"] = [f"{count} system or page {'break is' if count == 1 else 'breaks are'} not drawn by Verovio; "
                              f"engine musescore draws {'it' if count == 1 else 'them'}"]
    return result


@_operation
def render(path: str, output: str, bars: str = "", parts: str = "", version: int | None = None,
           engine: str = "verovio", staff_size: float | None = None) -> answers.RenderAnswer:
    """SVG or PNG of bars (at most 64 at a time): OUTPUT, or OUTPUT-1, OUTPUT-2... for several pages. With
    Verovio, note heads keep their ids in SVG; engine musescore draws the system and page breaks. `staff_size` is the
    height of a staff in millimetres: a smaller one puts more bars on a line."""
    from ..review.render import breaks_in, render_svg
    _engine(engine)
    first = last = None
    if bars:
        try:
            _, _, _, first, last = parse_range(bars)
        except MusicError as exc:
            raise ClefcoreError(2, str(exc)) from None
    if engine == "musescore":
        return _by_musescore(path, output, version, parts, (".svg", ".png"), (first, last), staff_size)
    count = 0

    def draw(score):
        nonlocal count
        pages = render_svg(score, first, last, [p for p in parts.split(",") if p] or None, staff_size)
        count = breaks_in(score, first, last)
        return pages
    return _not_broken(_drawing(path, output, version, draw), count)


@_operation
def proof(path: str, output: str, parts: str = "", version: int | None = None, engine: str = "verovio",
          staff_size: float | None = None) -> answers.ProofAnswer:
    """The whole score as A4 pages: one PDF, or one PNG or SVG a page, to read what was written. `staff_size` is the
    height of a staff in millimetres: a smaller one puts more bars on a line and more lines on a page.
    engine musescore engraves it with an installed MuseScore instead of Verovio, with its system and page breaks."""
    from ..review.render import breaks_in, proof_svg
    _engine(engine)
    if engine == "musescore":
        return _by_musescore(path, output, version, parts, (".pdf", ".png", ".svg"), size=staff_size)
    count = 0

    def draw(score):
        nonlocal count
        pages = proof_svg(score, [p for p in parts.split(",") if p] or None, staff_size)
        count = breaks_in(score)
        return pages
    return _not_broken(_drawing(path, output, version, draw, pdf=True), count)


@_operation
def log(path: str, limit: int = 20) -> answers.LogAnswer:
    project = _open(path)
    if limit < 0:
        raise ClefcoreError(2, "the limit must be 0 (all versions) or more")
    rows = project.index[-limit:] if limit else project.index
    return _ok(version=project.version, versions=[{"version": r["n"], **{k: r[k] for k in ("time", "author", "message", "bars")}}
                                                  for r in reversed(rows)])


@_operation
def diff(path: str, a: int, b: int | None = None, kind: str = "all") -> answers.DiffAnswer:
    """What changed between two versions, before and after: voices as bar text, the rest as edit commands. `kind` says what is looked
    at, as in `compare`."""
    from ..review.changes import changes
    kinds, project = _kinds(kind), _open(path)
    try:
        sa = project.state(a)
        sb = project.state(project.version if b is None else b)
    except ProjectError as exc:
        raise ClefcoreError(2, str(exc)) from None
    return _ok(a=a, b=project.version if b is None else b, **changes(sa, sb, kinds))


@_operation
def merge(base: str, a: str, b: str, output: str = "", dry_run: bool = False, strict: bool = False,
          author: str = "user", message: str = "", keep_signs: bool = False) -> answers.MergeAnswer:
    """Merge two descendants of one score bar by bar. A bar only one side changed takes that side; a
    bar both changed the same way takes either; a bar both changed differently is a conflict, left at
    the base so the unresolved edit is not applied. Writes the merged score to OUTPUT."""
    from ..editing.merge import MergeError, three_way
    base_score = _open(base).score
    a_score = _open(a).score
    b_score = _open(b).score
    try:
        result = three_way(base_score, a_score, b_score, keep_signs)
    except MergeError as exc:
        raise ClefcoreError(2, str(exc)) from None
    conflicts = [{"bar": c.bar, "parts": list(c.parts), "detail": c.detail} for c in result.conflicts]
    bars = list(result.changed)
    if dry_run:
        return _ok(clean=result.clean, conflicts=conflicts, bars=bars, dropped=list(result.dropped),
                   left_out=list(result.left_out),
                   preview=show_compact(result.score, min(bars), max(bars)) if bars else "")
    if strict and result.conflicts:
        raise ClefcoreError(5, f"{len(result.conflicts)} bar(s) changed on both sides; resolve them by hand "
                               "or merge without --strict", conflicts=conflicts)
    if not output:
        raise ClefcoreError(2, "give an output project to write the merged score to, e.g. --output merged.clef")
    try:
        project = Project.create(output, result.score, author, message or "merge")
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(file=str(output), version=project.version, clean=result.clean, conflicts=conflicts, bars=bars,
               dropped=list(result.dropped), left_out=list(result.left_out))


@_operation
def revert(path: str, version: int, output: str = "", dry_run: bool = False, author: str = "user",
           message: str = "") -> answers.RevertAnswer:
    """Undo a batch from the scores alone: apply the inverse of the changes since a version, as a new
    version or to a fresh project. The diff is computed from the two scores, not the command history,
    so it fits any copy of the score; it needs the same bars, so a batch that inserted or deleted bars
    cannot be reverted this way."""
    from ..editing.merge import MergeError, apply_patch, diff
    project = _open(path)
    try:
        target = project.state(version)
    except ProjectError as exc:
        raise ClefcoreError(2, str(exc)) from None
    try:
        patch = diff(project.score, target)
        reverted = apply_patch(project.score, patch)
    except MergeError as exc:
        raise ClefcoreError(2, str(exc)) from None
    bars = sorted({project.score.bars[k].number for k, _, _ in patch.changes})
    if dry_run:
        return _ok(state_of=version, bars=bars,
                   preview=show_compact(reverted, min(bars), max(bars)) if bars else "")
    msg = message or f"revert to version {version}"
    if output:
        try:
            new = Project.create(output, reverted, author, msg)
        except (ProjectError, OSError) as exc:
            raise ClefcoreError(6, _file_error(exc)) from None
        return _ok(file=str(output), version=new.version, state_of=version, bars=bars)
    try:
        n = project.commit(reverted, author, msg, [f"# revert to {version}"], bars)
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(version=n, state_of=version, bars=bars)


@_operation
def join(a: str, b: str, more: list[str] | None = None, output: str = "", dry_run: bool = False, author: str = "user",
         message: str = "", keep_signs: bool = False) -> answers.JoinAnswer:
    """Join two independent scores, or more, end to end: each follows the one before as one continuous piece.
    Reports the proposed part mapping, the join location and any key, meter or tempo change at the
    boundaries, and writes a new project only when the join is valid. No input is changed."""
    from ..score.join import JoinError, join_all
    paths = [a, b, *(more or ())]
    try:
        results = join_all([_open(path).score for path in paths], keep_signs)
    except JoinError as exc:
        raise ClefcoreError(2, str(exc)) from None
    last, place = results[-1], paths[len(results)]                    # a conflict stops the join at this score
    conflicts = [{"kind": c.kind, "parts": list(c.parts), "detail": c.detail} for c in last.conflicts]
    rows = [{"join_bar": r.join_bar, "mapping": [{"part": pid, "joins": first} for pid, first in r.mapping]} for r in results]
    said = {**rows[0], **({"more": [{"file": path, **row} for path, row in zip(more, rows[1:])]} if more else {}),
            "changes": [x for r in results for x in r.changes], "left_out": [x for r in results for x in r.left_out]}
    if dry_run:
        preview = show_compact(last.score, results[0].join_bar, last.score.bars[-1].number) if last.score else ""
        return _ok(valid=last.valid, **said, conflicts=conflicts, preview=preview)
    if not last.valid:
        raise ClefcoreError(5, f"the join is not valid{f' at {place}' if more else ''} ({len(conflicts)} conflict(s)); resolve them "
                               "and join again", conflicts=conflicts)
    if not output:
        raise ClefcoreError(2, "give an output project to write the joined score to, e.g. --output piece.clef")
    try:
        project = Project.create(output, last.score, author, message or "join " + ", ".join(Path(x).name for x in paths[1:]))
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(file=str(output), version=project.version, valid=True, **said, bar_count=len(last.score.bars))


@_operation
def overlay(a: str, b: str, output: str = "", dry_run: bool = False, align: str = "downbeat",
            author: str = "user", message: str = "") -> answers.OverlayAnswer:
    """Overlay two independent scores as separate parts on one shared timeline: an ensemble score.
    Keeps each instrument, staff group, voice and marking distinct even when the sources use
    identical ids, lines the first downbeats up, and reports the alignment, instrumentation and
    duration. Conflicting tempo, meter or repeat instructions are flagged at their addresses and
    block the write. Both originals are preserved and no partial output is left on failure."""
    from ..editing.overlay import OverlayError, overlay as do_overlay
    a_score = _open(a).score
    b_score = _open(b).score
    try:
        result = do_overlay(a_score, b_score, align)
    except OverlayError as exc:
        raise ClefcoreError(2, str(exc)) from None
    conflicts = [{"kind": c.kind, "parts": list(c.parts), "detail": c.detail} for c in result.conflicts]
    instrumentation = [dict(entry) for entry in result.instrumentation]
    if dry_run:
        preview = show_compact(result.score, 1, result.score.bars[-1].number) if result.score else ""
        return _ok(valid=result.valid, align=align, bar_count=result.bars, notes=list(result.notes),
                   instrumentation=instrumentation, conflicts=conflicts, preview=preview)
    if not result.valid:
        raise ClefcoreError(5, f"the overlay is not valid ({len(result.conflicts)} conflict(s)); resolve them "
                               "and overlay again", conflicts=conflicts)
    if not output:
        raise ClefcoreError(2, "give an output project to write the ensemble to, e.g. --output duo.clef")
    try:
        project = Project.create(output, result.score, author, message or f"overlay {Path(b).name}")
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(file=str(output), version=project.version, valid=True, bar_count=result.bars, notes=list(result.notes),
               instrumentation=instrumentation)


@_operation
def tag(path: str, name: str, version: int | None = None) -> answers.TagAnswer:
    project = _open(path)
    try:
        n = project.tag(name, version)
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6 if isinstance(exc, OSError) else 2, _file_error(exc)) from None
    return _ok(version=project.version, tag=name, tagged=n, tags=project.tags)


def _blamed(bar: int, record: dict) -> dict:
    return {"bar": bar, "version": record["n"], **{k: v for k, v in record.items() if k != "n"}}


@_operation
def blame(path: str, bars: str = "") -> answers.BlameAnswer:
    project = _open(path)
    rows = project.blame()
    first = last = None
    if bars:
        try:
            _, _, _, first, last = parse_range(bars)
            for number in {first, last} - {None}:
                project.score.bar_index(number)              # a bar that is not there is an error
        except MusicError as exc:
            raise ClefcoreError(2, str(exc)) from None
    numbers = [b.number for b in project.score.bars
               if (first is None or b.number >= first) and (last is None or b.number <= last)]
    return _ok(version=project.version, bars=[_blamed(n, rows.get(n, {"n": 0, "message": "new score"}))
                                              for n in numbers])


@_operation
def compact(path: str, keep_last: int = 20) -> answers.CompactAnswer:
    project = _open(path)
    try:
        merged = project.compact(keep_last)
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6 if isinstance(exc, OSError) else 2, _file_error(exc)) from None
    return _ok(version=project.version, merged=merged, kept_versions=[r["n"] for r in project.index])


def _played(project: Project, performance: str):
    """Played notes from a MIDI or match file, or from the performance stored in the project, and
    the match file's alignment (None otherwise)."""
    from ..performance.perform import from_stored, load_performance
    if performance:
        return load_performance(performance)
    if not project.performance:
        raise ClefcoreError(2, "no performance: give a MIDI or match file, or store one with "
                               "`clefcore performance PROJECT FILE`")
    return from_stored(project.performance["notes"]), None


def _performance_op(path: str, performance: str, parts: str, version: int | None, run, unfold: bool = False) -> Any:
    from ..adapters.extras import MissingComponent
    project = _open(path)
    try:
        score = project.state(version) if version is not None else project.score
        names = [p for p in parts.split(",") if p]
        for name in names:
            score.part(name)
        order = None
        if unfold:                                # a performance that plays the repeats
            from ..score.unfold import unfold as unfolded
            written = score
            score, order = unfolded(score)
        played, given = _played(project, performance)
        result = run(score, played, names or None, given)
        if order is not None:                     # each bar also says which written bar it plays
            for row in result.get("bars", []):
                row["written_bar"] = written.bars[order[row["bar"] - 1]].number
    except MissingComponent as exc:
        raise ClefcoreError(4, str(exc)) from None
    except FileNotFoundError as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    except (ProjectError, MusicError, ValueError) as exc:
        raise ClefcoreError(2, str(exc)) from None
    except OSError as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(version=project.version if version is None else version, **result)


@_operation
def align(path: str, performance: str = "", parts: str = "", version: int | None = None, match: str = "",
          unfold: bool = False) -> answers.AlignAnswer:
    """Align a performance (MIDI or match file, or the stored one) with the score: notes paired,
    missing and extra, bar by bar, with each bar's start in seconds and its tempo (the [align]
    extra). match writes the alignment as a match file ([match]). Given a match file made for this
    score, `agreement` says how many of its pairs the alignment found again. With `unfold`, the
    score is aligned as it is played (repeats and jumps written out); bars are numbered in that
    order and each names its `written_bar`."""
    if match and not match.endswith(".match"):
        raise ClefcoreError(2, "give a match file name ending in .match")
    if match:
        _protect(match)

    def run(score, played, names, given):
        from ..performance.perform import align as pair, report, written_notes
        written = written_notes(score, names)
        result = pair(written, played)
        out = report(score, written, played, result)
        if match:
            from ..performance.matchfile import write_match
            write_match(score, played, result, match, names, Path(path).stem)
            out["match"] = match
        if given:
            ids = {w.id for w in written}
            truth = {(w, p) for w, p in given["pairs"] if w in ids and p}
            if truth:
                found = truth & set(result.pairs)
                out["agreement"] = {"pairs_in_file": len(truth), "found_again": len(found),
                                    "share": round(len(found) / len(truth), 4)}
        return out
    return _performance_op(path, performance, parts, version, run, unfold)


@_operation
def fit(path: str, performance: str = "", parts: str = "", version: int | None = None, unfold: bool = False) -> answers.FitAnswer:
    """How well each bar's written rhythm explains the performance (the [align] extra); with
    `unfold`, as for align."""
    from ..performance.perform import fit as bar_fit
    return _performance_op(path, performance, parts, version,
                           lambda score, played, names, _: bar_fit(score, played, names), unfold)


@_operation
def performance(path: str, source: str = "", clear: bool = False) -> answers.PerformanceAnswer:
    """Store a performance (MIDI) in the project, show the stored one, or remove it. align and fit
    use it when they are given no file."""
    import hashlib

    from ..adapters.extras import MissingComponent
    from ..performance.perform import load_performance, to_stored
    project = _open(path)
    try:
        if clear:
            project.set_performance(None)
        elif source:
            notes = to_stored(load_performance(source)[0])
            project.set_performance(notes, Path(source).name, hashlib.sha256(disk.read_bytes(source)).hexdigest())
    except MissingComponent as exc:
        raise ClefcoreError(4, str(exc)) from None
    except FileNotFoundError:
        raise ClefcoreError(6, f"no file {source}") from None
    except (MusicError, ProjectError, ValueError) as exc:
        raise ClefcoreError(2, str(exc)) from None
    except OSError as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    p = project.performance
    if not p:
        return _ok(version=project.version, performance=None)
    notes = p["notes"]
    return _ok(version=project.version, performance={"name": p["name"], "sha256": p["sha256"], "note_count": len(notes),
                                                     "seconds": round(max((n[1] for n in notes), default=0), 3)})


@_operation
def upgrade(path: str) -> answers.UpgradeAnswer:
    """Rewrite a project's history in clefcore/2, keeping every version."""
    project = _open(path)
    try:
        old = project.upgrade()
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6 if isinstance(exc, OSError) else 2, _file_error(exc)) from None
    return _ok(version=project.version, upgraded_chunks=old)


@_operation
def flatten(path: str, output: str, author: str = "user") -> answers.FlattenAnswer:
    """A new project whose version 0 is the current score, without the history."""
    project = _open(path)
    try:
        copy = Project.create(output, project.score, author, f"clean copy of {Path(path).name} version {project.version}")
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(file=str(output), version=copy.version, from_version=project.version)


@_operation
def restore(path: str, version: int | str, author: str = "user") -> answers.RestoreAnswer:
    project = _open(path)
    try:
        n = project.resolve(version)
        score = project.state(n)
    except ProjectError as exc:
        raise ClefcoreError(2, str(exc)) from None
    before = project.score
    from ..editing.edit import touched_bars
    try:
        v = project.commit(score, author, f"restore version {n}", [f"# restore {n}"], touched_bars(before, score))
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(version=v, restored=n)


@_operation
def undo(path: str, author: str = "user") -> answers.UndoAnswer:
    """Go back one step, as a new version; repeated undos keep going back."""
    project = _open(path)
    target = project.history_target("undo")
    if target is None:
        raise ClefcoreError(2, "nothing to undo: this is the first retained version")
    return _step(project, *target, author, "undo")


@_operation
def redo(path: str, author: str = "user") -> answers.RedoAnswer:
    """Go forward again after `undo`, while nothing else changed since."""
    project = _open(path)
    target = project.history_target("redo")
    if target is None:
        raise ClefcoreError(2, "nothing to redo: redo follows undo, before any other change")
    return _step(project, *target, author, "redo")


def _step(project, to: int, top: int, author: str, verb: str) -> Any:
    try:
        score = project.state(to)
    except ProjectError as exc:
        raise ClefcoreError(2, f"cannot {verb}: {exc}") from None
    from ..editing.edit import touched_bars
    try:
        n = project.commit(score, author, f"{verb} (back to the state of version {to})", [f"# {verb}"],
                           touched_bars(project.score, score), {"undo": {"to": to, "top": top}})
    except (ProjectError, OSError) as exc:
        raise ClefcoreError(6, _file_error(exc)) from None
    return _ok(version=n, state_of=to)


@_operation
def find(path: str, pattern: str = "", pitch: str = "", mark: str = "", lyrics: str = "",
         out_of_range: bool = False, range: str = "", text: str = "", bpm: str | int | float = "",
         tempo: str = "", kind: str = "", value: str = "") -> answers.FindAnswer:
    from ..editing.query import find as query
    project = _open(path)
    try:
        hits = query(project.score, pattern, pitch, mark, lyrics, out_of_range, range, text, bpm, tempo, kind, value)
    except MusicError as exc:
        raise ClefcoreError(2, str(exc)) from None
    return _ok(version=project.version, found=hits, count=len(hits))


@_operation
def summary(path: str, part: str = "") -> answers.SummaryAnswer:
    from ..editing.query import summary as query
    project = _open(path)
    try:
        return _ok(version=project.version, parts=query(project.score, part))
    except MusicError as exc:
        raise ClefcoreError(2, str(exc)) from None


@_operation
def instruments() -> answers.InstrumentsAnswer:
    return _ok(instruments=[{"key": i.key, "name": i.name, "staves": i.staves, "clefs": list(i.clefs),
                             "transposition_semitones": i.transposition[1]} for i in INSTRUMENTS.values()])


@_operation
def guide(topic: str = "", list: bool = False) -> answers.GuideAnswer:
    """The whole guide; with `list` a list of everything it explains; with `topic` one entry."""
    from importlib.resources import files
    if list or topic:
        from .topics import explain, listing
        return _ok(clefcore=__version__, **(listing() if list else explain(topic)))

    from ..editing.catalog import table
    text = files("clefcore.interface").joinpath("guide.md").read_text(encoding="utf-8")
    return _ok(clefcore=__version__, text=text.replace("<!-- edit-commands -->", table().rstrip()))


def score_bars(text: str) -> list[str]:
    """Split a cleftext document into bar lines (blank lines and # comments are skipped)."""
    return [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]

