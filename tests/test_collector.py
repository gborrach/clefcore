"""The garbage collector rests during an operation of the command line or the server, and always comes back."""
from __future__ import annotations

import gc

import pytest

from clefcore import collector
from clefcore.interface import ops
from clefcore.interface.cli import main
from clefcore.interface.mcp import Server


@pytest.fixture
def seen(monkeypatch):
    """Whether the collector was on each time a project was opened."""
    states, real = [], ops._open
    monkeypatch.setattr(ops, "_open", lambda path: states.append(gc.isenabled()) or real(path))
    return states


@pytest.fixture
def path(tmp_path):
    ops.new(str(tmp_path / "a.clef"), bars=2, parts="piano")
    return str(tmp_path / "a.clef")


def test_it_rests_during_an_operation(path, seen, capsys):
    main(["show", path])
    server = Server()
    server.project = path
    server.call("show", {})
    assert seen == [False, False] and gc.isenabled()


def test_it_comes_back_after_an_error(path, seen):
    server = Server()
    server.project = path
    with pytest.raises(ops.ClefcoreError):
        server.call("edit", {"commands": ["slur b9.1 b9.2"]})
    assert seen == [False] and gc.isenabled()


def test_the_functions_of_python_leave_it_alone(path, seen):
    ops.show_text(path)
    assert seen == [True]


def test_a_collector_that_was_off_stays_off(path, seen):
    server = Server()
    server.project = path
    gc.disable()
    try:
        server.call("show", {})
        assert not gc.isenabled()
        collector.resume()
        assert not gc.isenabled()
    finally:
        gc.enable()


def test_other_libraries_run_with_it():
    with collector.paused():
        assert not gc.isenabled()
        with collector.paused():                            # one inside another ends with the outer one
            pass
        assert not gc.isenabled()
        collector.resume()
        assert gc.isenabled()
    assert gc.isenabled()


def test_drawing_turns_it_on(path, tmp_path, monkeypatch):
    verovio = pytest.importorskip("verovio")
    states, real = [], verovio.toolkit
    monkeypatch.setattr(verovio, "toolkit", lambda *a: states.append(gc.isenabled()) or real(*a))
    server = Server()
    server.project = path
    server.call("render", {"output": str(tmp_path / "a.svg")})
    assert states and all(states) and gc.isenabled()
