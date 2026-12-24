"""The MCP server keeps the project of its session in memory. It must never answer from a project that the file no longer holds."""
from __future__ import annotations

import json
import os
import shutil

import pytest

from clefcore.history.project import Project
from clefcore.interface import ops
from clefcore.interface.mcp import Server


@pytest.fixture
def server(tmp_path):
    server = Server(author="agent:test")
    server.call("new", {"path": str(tmp_path / "a.clef"), "parts": "piano", "bars": 4})
    server.call("write", {"text": "R1 b1: C5/4 D5 E5/2 | F5/1\nL1 b1: C3/1 | F3/1"})
    return server


@pytest.fixture
def opened(monkeypatch):
    """The paths that were read from the disk."""
    paths, real = [], Project.open.__func__
    monkeypatch.setattr(Project, "open", classmethod(lambda cls, path: paths.append(str(path)) or real(cls, path)))
    return paths


def state(project: Project) -> tuple:
    chunks = [project._chunk(k) for k in range(len(project.chunks))]
    return project.score, project.index, chunks, project.tags or None, project.clipboard, project.reference, project.performance


def same_as_file(server) -> bool:
    held = server.session.project
    return held is None or held.is_current() and json.dumps(state(held)[1:], sort_keys=True) == json.dumps(state(Project.open(server.project))[1:], sort_keys=True) \
        and held.score == Project.open(server.project).score


def test_the_file_is_read_once(server, opened):
    for _ in range(3):
        assert "C5/4" in server.call("show", {})["text"]
        server.call("edit", {"commands": ["dyn b1.1 p"]}), server.call("undo", {})
        server.call("info", {}), server.call("check", {}), server.call("log", {})
    assert len(opened) <= 1


CALLS = [("edit", {"commands": ["dyn b1.1 p"]}), ("edit", {"commands": ["dyn b1.1 p"], "dry_run": True}), ("edit", {"commands": ["copy b1"]}),
         ("edit", {"commands": ["copy b2"], "dry_run": True}), ("edit", {"commands": ["paste b3"]}), ("edit", {"commands": ["slur b9.1 b9.2"]}),
         ("write", {"text": "R1 b3: G5/1"}), ("write", {"text": "R1 b3: G5/1"}), ("append", {"lane": "L1", "text": "G3/2 A3"}),
         ("tag", {"name": "first"}), ("tag", {"name": "two words"}), ("undo", {}), ("redo", {}), ("restore", {"version": 1}), ("restore", {"version": 99}),
         ("show", {"bars": "b40"}), ("show", {"version": 1}), ("diff", {"a": 0}), ("blame", {}), ("view", {"kind": "notation,graphics,playback"}),
         ("find", {"kind": "all"}), ("summary", {}), ("describe", {}), ("repair", {}), ("export", {"output": "out.musicxml"}), ("export", {"output": "out.mid"}),
         ("reference", {"source": "out.musicxml"}), ("compare", {}), ("apply_structure", {}), ("performance", {"source": "out.mid"}), ("performance", {}),
         ("reference", {"clear": True}), ("performance", {"clear": True}), ("unfold", {}), ("invert", {"version": 2}), ("compact", {"keep_last": 2}), ("log", {})]


def test_what_is_kept_is_what_the_file_holds(server, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    done = 0
    for name, arguments in CALLS:
        fresh = Server(author="agent:test")                 # the same call by a server that has nothing in memory
        shutil.copy(server.project, tmp_path / "copy.clef")
        fresh.project = str(tmp_path / "copy.clef")
        answers = []
        for each in (server, fresh):
            try:
                answers.append(each.call(name, arguments))
                done += 1
            except ops.ClefcoreError as error:
                answers.append(error.to_dict())
        assert same_as_file(server), (name, arguments)
        a, b = (json.dumps({k: v for k, v in x.items() if k not in ("versions", "bars", "file")}).replace("copy.clef", "a.clef") for x in answers)
        assert a == b, (name, arguments)
    assert done > 1.6 * len(CALLS)


def test_a_change_by_another_program_is_seen(server, opened):
    server.call("show", {})
    ops.edit(server.project, ["pitch R1/b1.1:C5 B4"])
    opened.clear()
    assert "B4/4" in server.call("show", {})["text"] and len(opened) == 1
    assert server.call("edit", {"commands": ["dyn b1.1 p"]})["version"] == 3


def test_a_file_written_in_place_or_replaced_is_seen(server, tmp_path):
    other = tmp_path / "b.clef"
    ops.new(str(other), bars=1, parts="piano")
    server.call("show", {})
    with open(server.project, "wb") as f:
        f.write(other.read_bytes())
    assert server.call("info", {})["bars"]["count"] == 1
    os.unlink(server.project)
    with pytest.raises(ops.ClefcoreError, match="no project file"):
        server.call("show", {})
    shutil.copy(other, server.project)
    assert server.call("info", {})["bars"]["count"] == 1


def test_a_damaged_file_is_not_hidden(server):
    server.call("show", {})
    with open(server.project, "r+b") as f:
        f.truncate(100)
    with pytest.raises(ops.ClefcoreError, match="damaged"):
        server.call("show", {})


@pytest.mark.parametrize("place", ["replace", "stat"])
def test_a_save_that_fails_leaves_nothing_behind(server, monkeypatch, place):
    before = server.call("show", {"marks": True})
    with monkeypatch.context() as patch:
        real = getattr(os, place)

        def fails(*a, **kw):
            if place == "replace" or str(a[0]).endswith(".tmp"):
                raise OSError(28, "No space left on device")
            return real(*a, **kw)
        patch.setattr(os, place, fails)
        for name, arguments in (("edit", {"commands": ["dyn b1.1 p"]}), ("tag", {"name": "x"}), ("edit", {"commands": ["copy b1"]})):
            with pytest.raises(ops.ClefcoreError, match="No space left"):
                server.call(name, arguments)
            assert server.session.project is None
    assert server.call("show", {"marks": True}) == before
    assert server.call("edit", {"commands": ["dyn b1.1 p"]})["version"] == before["version"] + 1 and same_as_file(server)


def test_one_project_at_a_time(server, tmp_path, opened):
    first = server.project
    ops.new(str(tmp_path / "b.clef"), bars=2, parts="violin")
    server.call("open", {"path": str(tmp_path / "b.clef")})
    assert server.session.project.path.name == "b.clef" and server.call("info", {})["parts"][0]["id"] == "violin"
    server.call("merge", {"base": first, "a": first, "b": first, "output": str(tmp_path / "m.clef")})
    assert server.session.project.path.name == "b.clef"
    server.call("open", {"path": first})
    assert server.call("info", {})["parts"][0]["id"] == "piano"


def test_the_functions_of_python_keep_nothing(server, opened):
    path = server.project
    ops.show_text(path), ops.show_text(path)
    assert len(opened) == 2
