"""Commands that write a file never replace a project, whose history would be lost."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from clefcore import Project
from clefcore.interface import ops
from clefcore.interface.cli import main
from clefcore.interface.mcp import Server


@pytest.fixture
def song(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    ops.new("song.clef", parts="violin,cello", bars=2)
    ops.edit("song.clef", ["dyn violin/b1.1 p"])
    ops.new("other.clef", bars=1)
    Path("plain").write_bytes(Path("other.clef").read_bytes())       # a project under another name
    return {name: Path(name).read_bytes() for name in ("song.clef", "other.clef", "plain")}


def _intact(files):
    assert {name: Path(name).read_bytes() for name in files} == files


@pytest.mark.parametrize("fmt", ["musicxml", "mxl", "midi", "kern", "cleft"])
@pytest.mark.parametrize("out", ["song.clef", "./song.clef", "other.clef", "plain", "new.clef", "NEW.CLEF"])
def test_export_refuses_a_project(song, out, fmt):
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.export("song.clef", out, fmt)
    assert exc.value.code == 6 and "choose another file name" in exc.value.message
    _intact(song)
    assert not Path("new.clef").exists()


def test_every_interface_refuses(song, capsys):
    assert main(["export", "song.clef", "song.clef", "--format", "musicxml", "--json"]) == 6
    assert not json.loads(capsys.readouterr().out)["ok"]
    server = Server()
    server.call("open", {"path": "song.clef"})
    with pytest.raises(ops.ClefcoreError):
        server.call("export", {"output": "song.clef", "format": "midi"})
    with pytest.raises(ops.ClefcoreError):
        Project.open("song.clef").export("song.clef", format="musicxml")
    _intact(song)


def test_one_file_a_part_is_checked_before_any_is_written(song):
    Path("out-cello.xml").write_bytes(song["other.clef"])
    with pytest.raises(ops.ClefcoreError):
        ops.export("song.clef", "out.xml", each=True)
    assert Path("out-cello.xml").read_bytes() == song["other.clef"] and not Path("out-violin.xml").exists()


def test_a_match_file_does_not_replace_a_project(song):
    Path("take.match").write_bytes(song["other.clef"])
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.align("song.clef", "take.mid", match="take.match")
    assert "holds a clefcore project" in exc.value.message


@pytest.mark.parametrize("name", ["page.svg", "page.png", "page.pdf"])
def test_drawings_do_not_replace_a_project(song, name):
    pytest.importorskip("verovio")
    pytest.importorskip("resvg_py")
    pytest.importorskip("PIL")
    Path(name).write_bytes(song["other.clef"])
    draw = ops.proof if name.endswith(".pdf") else ops.render
    with pytest.raises(ops.ClefcoreError) as exc:
        draw("song.clef", name)
    assert exc.value.code == 6 and Path(name).read_bytes() == song["other.clef"]


def test_other_files_are_still_replaced(song):
    Path("score.mxl").write_text("old", encoding="utf-8")
    assert ops.export("song.clef", "score.mxl")["ok"] and ops.export("song.clef", "score.mxl")["ok"]
    _intact(song)
