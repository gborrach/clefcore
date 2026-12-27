"""The Python class offers every operation and option of the command line, with the same results."""
import inspect

import pytest

from clefcore import Project
from clefcore.interface import ops
from clefcore.interface.operations import OPERATIONS
from clefcore.formats.musicxml import to_musicxml

from helpers import piece, song

METHODS = {"import": "import_file"}
RENAMED = {("restore", "n"): "version"}


@pytest.mark.parametrize("operation", OPERATIONS, ids=lambda o: o.name)
def test_every_operation_and_option_is_available(operation):
    method = getattr(Project, METHODS.get(operation.name, operation.name.replace("-", "_")))
    accepted = inspect.signature(method).parameters
    if any(p.kind is p.VAR_KEYWORD for p in accepted.values()):
        return                                                       # passes every option on
    wanted = {RENAMED.get((operation.name, p.arg), p.arg) for p in operation.params}
    assert wanted <= set(accepted)
    if operation.author and not operation.project:                   # otherwise the project's own author
        assert "author" in accepted


def test_the_order_of_arguments_is_the_order_of_the_operation():
    """The class passes arguments by position: each default and name must meet its own."""
    for operation in OPERATIONS:
        method = getattr(Project, METHODS.get(operation.name, operation.name.replace("-", "_")))
        mine, theirs = inspect.signature(method).parameters, inspect.signature(operation.fn).parameters
        for name in mine.keys() & theirs.keys():
            if mine[name].default is not inspect.Parameter.empty and not (name == "path" and mine[name].default is None):       # None: in memory
                assert mine[name].default == theirs[name].default, (operation.name, name)


@pytest.fixture
def song(tmp_path):
    song = Project.new(tmp_path / "a.clef", bars=2, parts="violin", author="ann")
    song.write("b1 | 11: 1 C5 1")
    return song


def test_history(song, tmp_path):
    song.write("b1 | 11: 1 D5 1")
    before = song.show(long=True)["text"]
    song.undo()
    assert "C5" in song.show(long=True)["text"] and song.log()["versions"][0]["author"] == "ann"
    song.redo()
    assert song.show(long=True)["text"] == before
    song.revert(1, message="back")
    assert "C5" in song.show(long=True)["text"] and song.log()["versions"][0]["message"] == "back"
    assert song.revert(0, output=tmp_path / "b.clef", dry_run=True)["dry_run"] and not (tmp_path / "b.clef").exists()
    song.compact(keep_last=1)
    song.flatten(tmp_path / "flat.clef")
    assert len(Project.open(tmp_path / "flat.clef").log()["versions"]) == 1
    assert song.upgrade()["ok"] and song.summary("violin")["ok"]


def test_several_projects(song, tmp_path):
    other = Project.new(tmp_path / "other.clef", bars=3, parts="cello")
    Project.join(song, song.path, output=tmp_path / "joined.clef")
    assert Project.open(tmp_path / "joined.clef").info()["bar_count"] == 4
    Project.overlay(song, other, output=tmp_path / "both.clef", align="bar", message="two")
    both = Project.open(tmp_path / "both.clef")
    assert [p["id"] for p in both.info()["parts"]] == ["violin", "cello"] and both.log()["versions"][0]["message"] == "two"
    song.flatten(tmp_path / "copy.clef")
    copy = Project.open(tmp_path / "copy.clef", author="bob")
    copy.write("b2 | 11: 1 E5 1")
    result = Project.merge(song, song, copy, output=tmp_path / "merged.clef", strict=True)
    assert result["ok"] and "E5" in Project.open(tmp_path / "merged.clef").show()["text"]


def test_help_and_import_options(song, tmp_path):
    assert Project.guide() == ops.guide() and Project.guide("slur") == ops.guide("slur")
    assert Project.guide(list=True) == ops.guide("", True)
    assert Project.instruments() == ops.instruments()
    song.export(tmp_path / "a.mid")
    assert "C5" in Project.import_file(tmp_path / "a.mid", tmp_path / "off.clef", quantize="off").show()["text"]
    with pytest.raises(ops.ClefcoreError):
        Project.import_file(tmp_path / "a.mid", tmp_path / "bad.clef", quantize="nonsense")


def test_python_facade_concert_view_and_apply_structure(tmp_path):
    from clefcore import Project as Facade
    song = Facade.new(str(tmp_path / "a.clef"), meter="4/4", key="G", bars=2, parts="piano,clarinet-bb")
    song.write("b1 | clarinet.11: 1 D5 1\nb2 | clarinet.11: 1 E5 1")
    assert "1 C5 1" in song.show("b1", concert=True, long=True)["text"] and "1 D5 1" in song.show("b1", long=True)["text"]
    ref = tmp_path / "ref.musicxml"
    ref.write_text(to_musicxml(piece()), encoding="utf-8")
    other = Facade.new(str(tmp_path / "b.clef"), meter="4/4", key="C", bars=2, parts="piano,clarinet-bb")
    r = other.apply_structure(str(ref))
    assert {"keys", "tempo marks", "rehearsal marks", "bar lines and repeats"} <= set(r["changes"])
    assert other.info()["keys"] == ["b1 G"]
    with pytest.raises(ops.ClefcoreError):
        Facade.new(str(tmp_path / "c.clef"), bars=3).apply_structure(str(ref))
