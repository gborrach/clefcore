"""Saving: no process loses the changes of another, permissions stay, and nothing half written is left."""
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from clefcore import ClefcoreError, Project
from clefcore.history import project as history
from clefcore.interface import ops


@pytest.fixture
def song(tmp_path):
    made = Project.new(tmp_path / "a.clef", bars=8, parts="violin")
    made.write("\n".join(f"11 b{n}: C5/1" for n in range(1, 9)))
    return made


@pytest.mark.skipif(os.name == "nt", reason="Windows has no lock between the check and the replacement")
def test_processes_that_write_together_keep_every_change(song):
    code = "import sys; from clefcore import Project; Project.open(sys.argv[1]).edit([sys.argv[2]])"
    running = [subprocess.Popen([sys.executable, "-c", code, str(song.path), f"dyn b{n}.1 p"]) for n in range(1, 9)]
    assert [p.wait(60) for p in running] == [0] * 8
    assert [x["bar"] for x in song.find(kind="dyn")["found"]] == list(range(1, 9))
    assert song.info()["version"] == 9


def test_a_change_made_meanwhile_is_kept(song, monkeypatch):
    """Another program saves between the reading and the saving of an edit."""
    save, others = history.Project._save, [["dyn b2.1 f"]]

    def late(self, raw):
        if others:
            Project(song.path).edit(others.pop())
        save(self, raw)
    monkeypatch.setattr(history.Project, "_save", late)
    assert song.edit(["dyn b1.1 p"])["version"] == 3
    assert [x["bar"] for x in song.find(kind="dyn")["found"]] == [1, 2]


def test_a_file_that_never_rests_is_a_conflict(song, monkeypatch):
    monkeypatch.setattr(history.Project, "is_current", lambda self: False)
    before = Path(song.path).read_bytes()
    with pytest.raises(ClefcoreError, match="other programs keep changing") as error:
        song.edit(["dyn b1.1 p"])
    assert error.value.code == 5
    assert Path(song.path).read_bytes() == before


@pytest.mark.skipif(os.name == "nt", reason="permissions of POSIX")
def test_permissions_stay(song, tmp_path):
    os.chmod(song.path, 0o640)
    song.edit(["dyn b1.1 p"])
    assert stat.S_IMODE(os.stat(song.path).st_mode) == 0o640
    plain = tmp_path / "plain.txt"
    plain.write_text("", encoding="utf-8")
    for name in ("a.musicxml", "a.mxl", "a.mid", "a.cleft"):
        song.export(str(tmp_path / name))
        assert (tmp_path / name).stat().st_mode == plain.stat().st_mode, name


@pytest.mark.parametrize("name", ["a.clef", "a.mid", "a.musicxml"])
def test_a_file_that_may_not_be_written_is_refused(song, tmp_path, name):
    out = tmp_path / name
    if name != "a.clef":
        song.export(str(out))
    os.chmod(out, 0o444)
    if os.access(out, os.W_OK):
        pytest.skip("this user may write every file")
    before = out.read_bytes()
    with pytest.raises(ClefcoreError, match="read-only") as error:
        song.edit(["dyn b1.1 p"]) if name == "a.clef" else song.export(str(out))
    assert error.value.code == 6 and out.read_bytes() == before
    assert not list(tmp_path.glob(".clefcore-*"))
    os.chmod(out, 0o644)


def _link(target, name):
    name.parent.mkdir(exist_ok=True)
    try:
        os.symlink(target, name)
    except OSError:
        pytest.skip("this system makes no links")                # Windows asks for a right to make them
    return name


@pytest.mark.parametrize("relative", [False, True])
def test_a_project_is_saved_through_a_link(song, tmp_path, relative):
    first = _link(Path("..", "a.clef") if relative else song.path, tmp_path / "links" / "one.clef")
    link = _link(first.name if relative else first, tmp_path / "links" / "two.clef")
    assert Project(link).edit(["dyn b1.1 p"])["version"] == 2
    assert first.is_symlink() and link.is_symlink()
    assert song.info()["version"] == Project(link).info()["version"] == 2
    song.edit(["dyn b2.1 f"])
    assert [x["bar"] for x in Project(link).find(kind="dyn")["found"]] == [1, 2]
    assert not list(tmp_path.rglob("*.tmp"))


@pytest.mark.parametrize("name", ["a.musicxml", "a.mxl", "a.mid", "a.cleft"])
def test_an_export_through_a_link_changes_the_file_it_leads_to(song, tmp_path, name):
    target = tmp_path / name
    link = _link(target, tmp_path / "links" / name)
    song.export(link)                                            # the file is not there yet
    assert link.is_symlink() and target.stat().st_size
    target.write_bytes(b"")
    song.export(link)
    assert link.is_symlink() and target.stat().st_size


@pytest.mark.skipif(os.name == "nt", reason="Windows has no lock between the check and the replacement")
def test_processes_that_write_through_a_link_keep_every_change(song, tmp_path):
    link = _link(song.path, tmp_path / "links" / "a.clef")
    code = "import sys; from clefcore import Project; Project.open(sys.argv[1]).edit([sys.argv[2]])"
    running = [subprocess.Popen([sys.executable, "-c", code, str(link if n % 2 else song.path), f"dyn b{n}.1 p"]) for n in range(1, 9)]
    assert [p.wait(60) for p in running] == [0] * 8
    assert [x["bar"] for x in song.find(kind="dyn")["found"]] == list(range(1, 9))


def test_blame_names_a_bar_that_is_not_there(song):
    with pytest.raises(ClefcoreError, match="no bar 99; bars are 1-8"):
        ops.blame(song.path, "b99")
    assert [x["bar"] for x in ops.blame(song.path, "b7-b8")["bars"]] == [7, 8]


def test_each_movement_counts_its_bars_from_one(song):
    song.edit(['movement b4 "Adagio"', "bar b5 count off"])
    assert [b["printed_number"] for b in song.view("graphics")["graphics"]["bars"]] == [1, 2, 3, 1, None, 2, 3, 4]
