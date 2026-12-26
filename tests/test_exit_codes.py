"""Every way a command can fail: its exit code and what the message says.

CASES holds, for each `clefcore` command, command lines that fail in a folder prepared by `folder`. Each
runs through the CLI, and through MCP where the command is a tool, and must give the same code and words.
The last tests require a failing case for every command and for every place in ops.py that raises.
"""
from __future__ import annotations

import ast
import errno
import json
import os
import re
import sys
import traceback
import zipfile
from pathlib import Path

import pytest

import clefcore
from clefcore import ClefcoreError, Project
from clefcore.interface import cli, ops
from clefcore.interface.mcp import Server
from clefcore.interface.operations import BY_NAME, OPERATIONS

INVALID, INPUT, INTERNAL, MISSING, CONFLICT, FILE = 1, 2, 3, 4, 5, 6

# command line, exit code, words of the message; words after @ prepare the case (see `prepare`)
CASES = [
    ("guide slurr", INPUT, "unknown topic 'slurr'; did you mean slur"),
    ("new a.clef", FILE, "a.clef exists already; choose another name"),
    ("new n.clef --meter 4", INPUT, "bad meter '4': use e.g. 4/4"),
    ("new n.clef --key H", INPUT, "bad key 'H': use a name such as"),
    ("new n.clef --bars 0", INPUT, "the number of bars must be between"),
    ("new n.clef --parts violn", INPUT, "unknown instrument 'violn'"),
    ("new n.clef --tempo fast", INPUT, "bad tempo 'fast': give the beats a minute"),
    ("new none/n.clef", FILE, "none does not exist"),
    ("import none.xml n.clef", FILE, "no file none.xml"),
    ("import a.clef n.clef", INPUT, "a.clef is a clefcore project already"),
    ("import renamed.xml n.clef", INPUT, "renamed.xml is a clefcore project already"),
    ("import other.mxl n.clef", INPUT, "cannot read other.mxl as MusicXML: the archive holds no score"),
    ("import dir.xml n.clef", FILE, "dir.xml is a folder, not a file"),
    ("import dir.mid n.clef", FILE, "dir.mid is a folder, not a file"),
    ("import dir.cleft n.clef", FILE, "dir.cleft is a folder, not a file"),
    ("import dir.pdf n.clef", FILE, "dir.pdf is a folder, not a file"),
    ("import broken.xml n.clef", INPUT, "cannot read broken.xml as MusicXML"),
    ("import page.xml n.clef", INPUT, "page.xml is not a MusicXML score"),
    ("import broken.mid n.clef", INPUT, "damaged MIDI file"),
    ("import score.abc n.clef @without music21", MISSING, "pip install 'clefcore[import]'"),
    ("import lossy.xml n.clef --strict", INVALID, "elements this version does not represent"),
    ("import a.xml a.clef", FILE, "a.clef exists already"),
    ("import a.xml none/n.clef", FILE, "none does not exist"),
    ("import a.xml n.clef @import invalid", INVALID, "the imported score is not valid"),
    ("info none.clef", FILE, "no project file none.clef"),
    ("info dir.clef", FILE, "dir.clef is a folder, not a project file"),
    ("info text.clef", FILE, "text.clef is damaged"),
    ("show a.clef bar3", INPUT, "bad bar range 'bar3': use e.g. b5"),
    ("show a.clef --part viola", INPUT, "no part 'viola'; parts: violin, piano"),
    ("show a.clef --at 99", INPUT, "no version 99; versions are 0-"),
    ("describe a.clef b99", INPUT, "no bar 99"),
    ("view a.clef sound", INPUT, "no kind of information 'sound'; use notation, graphics, playback"),
    ("view a.clef notation b99", INPUT, "no bar 99"),
    ("write a.clef ''", INPUT, "give a line for each voice, e.g."),
    ("write a.clef 'b1 | violin.11: 1 H5 1'", INPUT, "bad notes 'H5'"),
    ("write a.clef 'b1 | violin.11: 1 C5 1/4 loud'", INPUT, "unknown mark 'loud': use stacc"),
    ("write a.clef 'b1 | violin.11: 1 C5 1/4'", INVALID, "violin.11 b1: the voice does not fill the bar"),
    ("write a.clef 'b1 | violin.11: 1 C5 1/2; 2 D5 1/2; 4 E5 1/4'", INVALID, "the note at beat 2 overlaps the note before"),
    ("write a.clef 'b1 | violin.11: 1 C5 1/4; 3 D5 1/2'", INVALID, "a gap at beat 2"),
    ("write a.clef 'b1 | violin.11: 1 C5 1' @disk full", FILE, "No space left"),
    ("append a.clef violin.11 ''", INPUT, "give notes one after the other"),
    ("edit a.clef 'violin.11: append C5/4'", INPUT, "names its own voice"),
    ("write a.clef 'violin.11 b1: C5 D5'", INPUT, "'C5' needs a length"),
    ("append a.clef violin.11 '1 C5 1/4'", INPUT, "`append` does not take: write `C5 1/4`"),
    ("append a.clef violin.11 'C5 1/4' --from b1.1 --in b1", INPUT, "not both"),
    ("append a.clef violin 'C5 1/4'", INPUT, "bad voice name 'violin'"),
    ("edit a.clef ''", INPUT, "give at least one command"),
    ("edit a.clef 'dyn violin/b1.1 loud'", INPUT, "unknown dynamic 'loud'"),
    ("edit a.clef 'mark violin/b1.1 loud'", INPUT, "unknown mark 'loud': use stacc"),
    ("edit a.clef 'tempo b1 fast'", INPUT, "e.g. tempo b1 96"),
    ("edit a.clef 'slurr b1.1 b1.2'", INPUT, "did you mean slur"),
    ("edit a.clef 'write violin/b1 abc: \"C2\"' @without music21", MISSING, "clefcore[import]"),
    ("edit a.clef 'copy violin/b1' @disk full", FILE, "No space left"),
    ("edit a.clef --file none.txt", FILE, "no file none.txt"),
    ("edit a.clef 'dyn violin/b1.1 p' --file none.txt", INPUT, "as words or in a --file, not both"),
    ("edit a.clef 'dyn violin/b1.1 p' @file keeps changing", CONFLICT, "other programs keep changing a.clef"),
    ("unfold none.clef", FILE, "no project file"),
    ("unfold jumps.clef", INVALID, "no segno to go back to"),
    ("unfold repeats.clef @disk full", FILE, "No space left"),
    ("performance a.clef none.mid", FILE, "no file none.mid"),
    ("performance a.clef broken.mid", INPUT, "damaged MIDI file"),
    ("performance a.clef take.match @without partitura", MISSING, "clefcore[match]"),
    ("performance a.clef a.mid @disk full", FILE, "No space left"),
    ("align a.clef", INPUT, "no performance: give a MIDI or match file"),
    ("align a.clef a.mid --match take.txt", INPUT, "ending in .match"),
    ("align a.clef none.mid", FILE, "no file none.mid"),
    ("align a.clef a.mid @without numpy", MISSING, "clefcore[align]"),
    ("align a.clef a.mid @unreadable", FILE, "a.mid"),
    ("fit a.clef a.mid --parts viola", INPUT, "no part 'viola'"),
    ("reference a.clef none.xml", FILE, "no file none.xml"),
    ("reference a.clef page.xml", INPUT, "not a MusicXML score"),
    ("reference a.clef scan.pdf @without audiveris", MISSING, "which is not a file"),
    ("reference a.clef a.xml @disk full", FILE, "No space left"),
    ("compare a.clef", INPUT, "no reference: give a file"),
    ("compare a.xml", INPUT, "give a second file"),
    ("compare a.xml a.clef --at 1", INPUT, "so it has no versions"),
    ("compare a.clef a.xml --kind sound", INPUT, "no kind of difference 'sound'; use notes, notation, playback, graphics, all"),
    ("edit a.clef 'dyn b1.1 p' --only-bars b99", INPUT, "no bar 99"),
    ("diff a.clef 0 --kind sound", INPUT, "no kind of difference 'sound'"),
    ("compare a.clef none.xml", FILE, "no file none.xml"),
    ("compare a.clef dir.xml", FILE, "dir.xml is a folder, not a file"),
    ("compare a.clef page.xml", INPUT, "not a MusicXML score"),
    ("compare a.clef scan.pdf @without audiveris", MISSING, "which is not a file"),
    ("apply-structure a.clef none.xml", FILE, "no file none.xml"),
    ("apply-structure a.clef dir.xml", FILE, "dir.xml is a folder, not a file"),
    ("apply-structure a.clef page.xml", INPUT, "not a MusicXML score"),
    ("apply-structure a.clef scan.pdf @without audiveris", MISSING, "which is not a file"),
    ("apply-structure a.clef b.xml", CONFLICT, "the reference has different bars"),
    ("apply-structure a.clef key.xml @disk full", FILE, "No space left"),
    ("apply-structure a.clef key.xml @result invalid", INVALID, "does not fit this score"),
    ("check invalid.clef", INVALID, "1 error(s)"),
    ("repair a.clef typo", INPUT, "unknown repair 'typo'; choose from: open-tie"),
    ("repair invalid.clef @result invalid", INVALID, "the repairs left"),
    ("repair invalid.clef @disk full", FILE, "No space left"),
    ("render a.clef a.jpg", INPUT, "ending in .svg or .png"),
    ("render a.clef a.svg --bars x", INPUT, "bad bar range 'x'"),
    ("render a.clef a.svg --at 99", INPUT, "no version 99"),
    ("render a.clef a.svg --engine other", INPUT, "verovio"),
    ("render a.clef a.pdf --engine musescore", INPUT, "ending in .svg or .png"),
    ("render a.clef a.svg --engine musescore @without musescore", MISSING, "MuseScore 4"),
    ("render a.clef a.svg @without verovio", MISSING, "clefcore[render]"),
    ("render a.clef none/a.svg @drawn", FILE, "none does not exist"),
    ("proof a.clef a.doc", INPUT, "ending in .svg or .png, or .pdf"),
    ("proof a.clef a.pdf --engine other", INPUT, "verovio"),
    ("proof a.clef a.doc --engine musescore", INPUT, "ending in .pdf, .png or .svg"),
    ("proof a.clef a.pdf --engine musescore --at 99", INPUT, "no version 99"),
    ("proof a.clef a.pdf --engine musescore @without musescore", MISSING, "MuseScore 4"),
    ("proof a.clef a.pdf --engine musescore @musescore fails", FILE, "cannot run"),
    ("export a.clef a", INPUT, "export formats: musicxml"),
    ("export a.clef a.clef --format midi", FILE, "names a project"),
    ("export a.clef renamed.xml", FILE, "holds a clefcore project"),
    ("export a.clef a.mid --parts viola", INPUT, "no part 'viola'"),
    ("export a.clef a --each", INPUT, "give the output an extension"),
    ("export a.clef a.mid --bars x", INPUT, "bad bar range 'x': use e.g. 5-8"),
    ("export a.clef a.mid --bars 2-1", INPUT, "bar"),
    ("export a.clef a.mid --bars 1-2-3", INPUT, "bad bar range '1-2-3'"),
    ("export a.clef a.mid --bars 90-99", INPUT, "bar"),
    ("export jumps.clef j.xml --unfold", INPUT, "no segno to go back to"),
    ("export a.clef a.mei @without verovio", MISSING, "clefcore[render]"),
    ("export jumps.clef j.mid", INPUT, "no segno to go back to"),
    ("export a.clef dir.xml", FILE, "dir.xml is a folder, not a file"),
    ("export a.clef dir.mid", FILE, "dir.mid is a folder, not a file"),
    ("export a.clef none/a.mid", FILE, "none does not exist"),
    ("log a.clef --limit -1", INPUT, "the limit must be 0"),
    ("diff a.clef 0 99", INPUT, "no version 99"),
    ("restore a.clef draft", INPUT, "no version or tag 'draft'; versions are 0-1, and there are no tags"),
    ("undo b.clef", INPUT, "nothing to undo"),
    ("undo a.clef @disk full", FILE, "No space left"),
    ("restore a.clef 0 @disk full", FILE, "No space left"),
    ("undo a.clef @history damaged", INPUT, "cannot undo"),
    ("redo a.clef", INPUT, "nothing to redo"),
    ("merge a.clef b.clef a.clef", INPUT, "bar"),
    ("merge base.clef mine.clef yours.clef --strict --output m.clef", CONFLICT, "1 bar(s) changed on both sides"),
    ("merge base.clef mine.clef base.clef", INPUT, "give an output project"),
    ("merge base.clef mine.clef base.clef --output a.clef", FILE, "a.clef exists already"),
    ("revert a.clef 99", INPUT, "no version 99"),
    ("revert grown.clef 0", INPUT, "the scores have different bars"),
    ("revert mine.clef 0 --output a.clef", FILE, "a.clef exists already"),
    ("revert mine.clef 0 @disk full", FILE, "No space left"),
    ("join a.clef b.clef --output a.clef", FILE, "a.clef exists already"),
    ("join a.clef b.clef", INPUT, "give an output project"),
    ("join a.clef b.clef --output j.clef @cannot join", INPUT, "cannot be joined"),
    ("join b.clef once.clef --output j.clef", CONFLICT, "the join is not valid"),
    ("overlay a.clef b.clef --output a.clef", FILE, "a.clef exists already"),
    ("overlay a.clef b.clef", INPUT, "give an output project"),
    ("overlay a.clef b.clef --align middle", INPUT, "downbeat"),
    ("overlay b.clef waltz.clef --output o.clef", CONFLICT, "the overlay is not valid"),
    ("find a.clef", INPUT, "give a pattern"),
    ("find a.clef --pitch Q", INPUT, "bad pitch 'Q'"),
    ("summary a.clef viola", INPUT, "no part 'viola'"),
    ("tag a.clef 12", INPUT, "a tag is one word"),
    ("blame a.clef x", INPUT, "bad bar range 'x'"),
    ("compact a.clef --keep-last -1", INPUT, "keep"),
    ("compact long.clef --keep-last 1 @disk full", FILE, "No space left"),
    ("upgrade none.clef", FILE, "no project file none.clef"),
    ("upgrade a.clef @upgrade fails", FILE, "No space left"),
    ("flatten a.clef b.clef", FILE, "b.clef exists already"),
    ("instruments @internal defect", INTERNAL, "internal error: ZeroDivisionError"),
]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """Projects and files, good and bad, that the cases name."""
    monkeypatch.chdir(tmp_path)
    ops.new("a.clef", parts="violin,piano", bars=2)
    ops.export("a.clef", "a.xml")
    ops.write("a.clef", "b1 | violin.11: 1 C5 1/2; 3 D5 1/2")
    ops.export("a.clef", "a.mid")
    ops.new("b.clef", parts="violin", bars=3)
    ops.export("b.clef", "b.xml")
    ops.new("k.clef", parts="violin,piano", bars=2, key="D")
    ops.export("k.clef", "key.xml")
    ops.new("repeats.clef", parts="violin", bars=2)
    ops.edit("repeats.clef", ["repeat b1-b2"])
    for name, note in (("base", ""), ("mine", "C5"), ("yours", "D5")):
        Path(f"{name}.clef").write_bytes(Path("b.clef").read_bytes())
        if note:
            ops.write(f"{name}.clef", f"b1 | 11: 1 {note} 1")
    ops.new("grown.clef", parts="violin", bars=1)
    ops.write("grown.clef", "b2 | 11: 1 C5 1")
    ops.new("once.clef", parts="violin", bars=1)
    ops.edit("once.clef", ["repeat b1"])
    ops.new("waltz.clef", parts="flute", bars=3, meter="3/4")
    ops.new("long.clef", parts="violin", bars=1)
    for value in ("p", "f", "mf"):
        ops.edit("long.clef", [f"dyn b1.1 {value}"])
    ops.new("jumps.clef", parts="violin", bars=4)
    ops.edit("jumps.clef", ["jump b3 ds"])
    Path("renamed.xml").write_bytes(Path("a.clef").read_bytes())
    texts = {"text.clef": "text", "broken.xml": "<score-partwise><part", "page.xml": "<html/>",
             "score.abc": "X:1\nK:C\nC4|", "take.match": "not a match file\n",
             "scan.pdf": "%PDF",
             "lossy.xml": re.sub("(<measure [^>]*>)", r"\1<sound time-only='1'/>", Path("a.xml").read_text(encoding="utf-8"), count=1)}
    for suffix in ("xml", "mid", "cleft", "pdf", "clef", "abc"):
        Path(f"dir.{suffix}").mkdir()
    for name, text in texts.items():
        Path(name).write_text(text, encoding="utf-8")
    with zipfile.ZipFile("other.mxl", "w") as z:
        z.writestr("a.txt", "text")
    Path("broken.mid").write_bytes(Path("a.mid").read_bytes()[:40])
    _invalid_project("invalid.clef")
    return tmp_path


def _invalid_project(path):
    """A project whose stored score has an open tie, as damage or another program could leave it."""
    from dataclasses import replace

    from clefcore.history.project import Project as History
    ops.new(path, parts="violin", bars=1)
    ops.write(path, "b1 | 11: 1 C5 1")
    project = History.open(path)
    part = project.score.parts[0]
    events = tuple(replace(e, heads=tuple(replace(h, tie=True) for h in e.heads)) for e in part.events)
    project.commit(project.score.derive(parts=(replace(part, events=events),)), "user", "damage", [], [1])


def _full(*_args, **_kwargs):
    raise OSError(errno.ENOSPC, "No space left on device", str(Path.cwd() / ".clefcore-x.tmp"))


def prepare(what, monkeypatch):
    """Failures that depend on the machine, on a missing extra or on a rare result."""
    def fail(exc):
        def run(*_args, **_kwargs):
            raise exc
        return run

    from clefcore.score import join
    from clefcore.score.validate import Issue
    if what.startswith("without "):
        name = what.split()[1]
        if name == "musescore":
            from clefcore.review import render
            monkeypatch.setattr(render, "find_musescore", fail(ops.MissingComponent("needs MuseScore 4")))
        elif name == "audiveris":
            monkeypatch.setenv("CLEFCORE_AUDIVERIS", "nowhere")
        else:
            monkeypatch.setitem(sys.modules, name, None)
    elif what == "disk full":
        monkeypatch.setattr(os, "replace", _full)
    elif what == "file keeps changing":
        monkeypatch.setattr("clefcore.history.project.Project.is_current", lambda self: False)
    elif what == "upgrade fails":
        monkeypatch.setattr("clefcore.history.project.Project.upgrade", _full)
    elif what in ("import invalid", "result invalid"):
        monkeypatch.setattr(ops, "validate", lambda score: [Issue("error", "violin.11 b1", "is wrong")])
    elif what == "unreadable":
        monkeypatch.setattr("clefcore.performance.perform.load_performance",
                            fail(PermissionError(errno.EACCES, "Permission denied", "a.mid")))
    elif what == "drawn":
        monkeypatch.setattr("clefcore.review.render.render_svg", lambda *a: ["<svg/>"])
    elif what == "musescore fails":
        monkeypatch.setattr("clefcore.review.render.musescore_drawing",
                            fail(OSError(errno.EIO, "cannot run", "mscore")))
    elif what == "history damaged":
        monkeypatch.setattr("clefcore.history.project.Project.state", fail(ops.ProjectError("a patch is damaged")))
    elif what == "cannot join":
        monkeypatch.setattr(join, "join_all", fail(join.JoinError("cannot be joined")))
    elif what == "internal defect":
        monkeypatch.setattr(cli, "run", lambda args: 1 / 0)
    else:
        raise AssertionError(what)


def _split(case):
    import shlex
    line, _, what = case.partition(" @")
    return shlex.split(line), what


@pytest.mark.parametrize("line, code, words", CASES, ids=[c[0] for c in CASES])
def test_exit(folder, monkeypatch, capsys, line, code, words):
    argv, what = _split(line)
    if what:
        prepare(what, monkeypatch)
    before = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file() and p.suffix == ".clef"}
    assert cli.main([*argv, "--json"]) == code
    data = json.loads(capsys.readouterr().out)
    assert data["schema"] == "clefcore-answer/1" and data["ok"] is False and data["exit_code"] == code
    assert words in data["error"] and ".clefcore-" not in data["error"]
    assert cli.main(argv) == code
    out, err = capsys.readouterr()
    assert out == "" and f"error: {data['error']}" in err
    op = BY_NAME[argv[0]]
    if op.tool_name and what != "internal defect" and "--file" not in argv:
        _same_through_mcp(op, argv, data)
    assert {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file() and p.suffix == ".clef"} == before


def _same_through_mcp(op, argv, data):
    args = cli.build_parser().parse_args(argv)
    given = {}
    for p in op.params:
        value = getattr(args, p.arg)
        value = "\n".join(value) if p.kind == "text" else ",".join(value) if p.kind == "ranges" else value
        if value != p.default:
            given[p.arg] = value
    server = Server()
    server.project = args.file if op.project else None
    reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": op.tool_name, "arguments": given}})["result"]
    said = json.loads(reply["content"][0]["text"])
    assert reply["isError"] and said["exit_code"] == data["exit_code"], said
    assert said.get("command") == data.get("command")
    if not any(p.values for p in op.params):                # the schema refuses other values in its own words
        from clefcore.interface.mcp_text import for_mcp
        assert said["error"] == for_mcp(data["error"], op)


# ---- which command of a batch ----------------------------------------------------------------

@pytest.mark.parametrize("commands, index", [
    (["dyn violin/b1.1 p", "write b1 | violin.11: 1 C5 1/4", "dyn violin/b2.1 f"], 2),
    (["write b1 | violin.11: 1 C5 1/4", "write b1 | violin.11: 1 C5 1", "write b2 | violin.11: 1 C5 1/4"], 3),
    (["write b1 | violin.11: 1 C5 1/4", "write b1 | violin.11: 1 C5 1", "dyn violin/b1.1 loud"], 3),
])
def test_the_command_that_breaks_a_batch_is_named(folder, commands, index):
    with pytest.raises(ClefcoreError) as exc:
        ops.edit("a.clef", commands)
    assert exc.value.details["command_index"] == index and exc.value.details["command"] == commands[index - 1]
    assert f"command {index}: {commands[index - 1]}" in str(exc.value)


def test_every_problem_of_an_invalid_result_is_listed(folder):
    with pytest.raises(ClefcoreError) as exc:
        ops.write("a.clef", "b1 | violin.11: 1 C5 1/4\nb2 | violin.11: 1 C5 1/4")
    assert exc.value.code == INVALID and "(and 1 more)" in exc.value.message
    assert [e.split(":")[0] for e in exc.value.details["errors"]] == ["violin.11 b1", "violin.11 b2"]


# ---- from Python -----------------------------------------------------------------------------

@pytest.mark.parametrize("call, words", [
    (lambda p: p.edit("dyn violin/b1.1 p"), "commands must be a list of strings, one command each, not str"),
    (lambda p: p.edit([1]), "commands must be a list of strings"), (lambda p: p.edit(None), "commands must be a list"),
    (lambda p: p.write(None), "text must be a string, not NoneType"), (lambda p: p.show(3), "bars must be a string, not int 3"),
    (lambda p: p.export(None), "output must be a string"), (lambda p: p.log(limit="x"), "limit must be a whole number, not str 'x'"),
    (lambda p: p.write("b1 | violin.11: 1 C5 1", fill="no"), "fill must be True or False"),
    (lambda p: p.restore(1.5), "version must be a version number or a tag"),
    (lambda p: Project.new("n.clef", bars="x"), "bars must be a whole number, not str 'x'"),
])
def test_wrong_types_are_named(folder, call, words):
    with pytest.raises(ClefcoreError) as exc:
        call(Project.open("a.clef"))
    assert exc.value.code == INPUT and words in exc.value.message


def test_an_unknown_argument_is_pythons_own_error(folder):
    with pytest.raises(TypeError, match=r"new\(\) got an unexpected keyword argument 'tempoo'"):
        Project.new("n.clef", tempoo=96)


def test_paths_and_default_values_are_accepted(folder):
    song = Project.open(folder / "a.clef")
    assert song.export(folder / "out.mid")["ok"] and song.edit(("dyn violin/b1.1 p",))["changed"]
    assert song.show(None, long=True)["text"] == song.show(long=True)["text"]
    assert Project.new(folder / "n.clef", bars="3").info()["bar_count"] == 3
    assert clefcore.ClefcoreError is ops.ClefcoreError


# ---- the command line itself -----------------------------------------------------------------

def test_a_misspelled_command_and_a_missing_argument(capsys):
    assert cli.main(["exprot", "--json"]) == INPUT
    assert json.loads(capsys.readouterr().out)["query"] == "clefcore guide export"
    for argv in (["export", "--json"], ["show", "a.clef", "--wrong", "--json"], ["log", "a.clef", "--limit", "x", "--json"]):
        with pytest.raises(SystemExit) as exc:
            cli.main(argv)
        out, err = capsys.readouterr()
        data = json.loads(out)
        assert exc.value.code == data["exit_code"] == INPUT and f"guide {argv[0]}" in data["suggestion"] and "usage:" in err


def test_folders_and_protected_files(folder):
    Path("dir").mkdir()
    assert "is a folder, not a file" in ops._file_error(IsADirectoryError(errno.EISDIR, "Is a directory", "dir"))
    denied = PermissionError(errno.EACCES, "Permission denied", str(Path("dir/.clefcore-1.tmp")))
    assert ops._file_error(denied) == "cannot write in the folder dir: permission denied"
    assert ops._file_error(PermissionError(errno.EACCES, "Permission denied", "a.mid")) == "cannot use a.mid: Permission denied"


def test_a_folder_or_a_missing_file_is_not_an_error_of_music21(folder):
    pytest.importorskip("music21")
    for name, words in (("dir.abc", "dir.abc is a folder, not a file"), ("none.abc", "no file none.abc")):
        with pytest.raises(ClefcoreError) as exc:
            ops.import_file(name, "n.clef")
        assert exc.value.code == FILE and exc.value.message == words


# ---- nothing is left out ---------------------------------------------------------------------

def test_every_command_has_a_failing_case():
    assert {op.name for op in OPERATIONS if op.cli} == {_split(c[0])[0][0] for c in CASES}
    assert {c[1] for c in CASES} == {INVALID, INPUT, INTERNAL, MISSING, CONFLICT, FILE}


def test_every_raise_of_an_operation_has_a_failing_case(folder, monkeypatch):
    """Each place in ops.py that raises ClefcoreError is reached by a case."""
    source = Path(ops.__file__)
    tree = ast.parse(source.read_text(encoding="utf-8"))
    skipped = {"_checked", "wrong",                          # argument types: test_wrong_types_are_named
               "content", "place", "to_bytes", "save",      # in Python only: tests/interfaces/test_in_memory.py
               "folder", "places", "_allowed"}              # for a model: tests/test_tools.py
    places = {n.lineno: f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and f.name not in skipped
              for n in ast.walk(f) if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call)
              and getattr(n.exc.func, "id", "") == "ClefcoreError"}
    reached = set()
    for line, _, _ in CASES:
        argv, what = _split(line)
        if what == "internal defect" or argv[0] == "guide" or "--file" in argv:
            continue
        with monkeypatch.context() as patch:
            if what:
                prepare(what, patch)
            try:
                cli.run(cli.build_parser().parse_args(argv))
            except ClefcoreError as exc:
                frames = [f for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename) == source]
                reached |= {n for f in frames for n in places if f.lineno <= n <= (getattr(f, "end_lineno", None) or f.lineno)
                            or n == f.lineno}
    missing = {n: places[n] for n in places if n not in reached}
    assert missing == {}, "raise without a failing case (line of ops.py: function)"


def test_a_tag_that_cannot_be_saved_says_why(tmp_path, monkeypatch):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=1)

    def fails(*a):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr("os.replace", fails)
    with pytest.raises(ops.ClefcoreError, match="No space left") as caught:
        ops.tag(path, "first")
    assert caught.value.code == 6
