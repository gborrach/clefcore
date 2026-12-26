"""The program of the page on building a program: what it answers, and what it leaves behind."""
import re
from pathlib import Path

import pytest

from clefcore import Project
from clefcore.interface.operations import OPERATIONS

PAGE = (Path(__file__).resolve().parents[1] / "docs/Embedding.md").read_text(encoding="utf-8")


@pytest.fixture
def program(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    space = {}
    exec(compile(re.search(r"```python\n(.*?)```", PAGE, re.S)[1].split("# try it")[0], "Embedding.md", "exec"), space)
    tune = Project.new(bars=2, parts="violin")
    tune.write("11 b1: C5/4 D5 E5 F5 | G5/1")
    space["original"] = tune.to_bytes("musicxml")
    space["receive"]("tune", space["original"])
    return space


def versions() -> int:
    return Project("projects/tune.clef").info()["version"]


def test_the_new_file_and_the_bars(program):
    answer = program["change"]("tune", ["dyn b2.1 p"], "anna")
    assert (answer["ok"], answer["bars"]) == (True, [2]) and Project.from_bytes(answer["file"]).find(kind="dyn")["count"] == 1
    assert Project("projects/tune.clef").log()["versions"][0]["author"] == "anna"
    assert program["differences"]("tune", program["original"])["same"] is False


def test_what_is_lost(program):
    data = program["original"].replace(b"</measure>", b"<harmony><function>I</function><kind>major</kind></harmony></measure>", 1)
    assert program["receive"]("other", data) == {"bars": 2, "lost": {"function (unknown)": [1], "harmony major": [1]}, "notes": []}


@pytest.mark.parametrize("edits, numbers", [(["dyn b9.1 p"], [1]), (["ptch b1.1 C5", "dyn b1.1 p", "dyn b9.1 p"], [1, 3]), (["write 11 b1: C5/4 D5"], [1])])
def test_mistakes(program, edits, numbers):
    answer = program["change"]("tune", edits, "anna")
    assert not answer["ok"] and [x["number"] for x in answer["mistakes"]] == numbers and all(x["error"] and x["command"] for x in answer["mistakes"])
    assert versions() == 0


def test_a_missing_project(program):
    mistake, = program["change"]("none", ["dyn b1.1 p"], "anna")["mistakes"]
    assert mistake["number"] is None and "no project file" in mistake["error"]


def test_nothing_changed_and_not_accepted(program):
    assert program["change"]("tune", ["pitch b1.1:C5 C5"], "anna")["bars"] == [] and versions() == 0
    answer = program["change"]("tune", ["dyn b1.1 p"], "anna", accept=lambda diff: not diff["marks_added"])
    assert not answer["ok"] and answer["refused"]["marks_added"] == ["dyn b1.1 p"] and versions() == 0


def test_an_edit_that_is_not_the_one_accepted_is_taken_back(program):
    """Another program writes between the preview and the edit."""
    def accept(diff):
        Project("projects/tune.clef").edit(["pitch b1.1:C5 A4"])
        return True
    answer = program["change"]("tune", ["transpose b1 up M2"], "anna", accept)
    assert not answer["ok"] and "B4" in answer["refused"]["bars"][0]["after"]
    song = Project("projects/tune.clef")
    assert song.info()["version"] == 3 and song.show("b1")["text"].startswith("11 b1: A4")                 # the other one's change is still there


def test_the_table_has_every_operation():
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in PAGE.partition("<!-- reference:start -->")[2].splitlines() if line.startswith("| ")]
    python, line, mcp = ({c.strip("`") for c in column if c.startswith("`")} for column in list(zip(*rows))[:3])
    assert python >= {n for n in dir(Project) if not n.startswith("_")} and line >= {op.name for op in OPERATIONS if op.cli} and mcp >= {op.tool_name for op in OPERATIONS if op.tool_name}
    names = dict((r[0].strip("`"), r) for r in rows)
    assert names["import_file"][1:] == ["`import`", "`import`", "`path`: `file`"] and names["show"][3] == "`version`: `--at`"
