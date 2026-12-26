"""`compare` takes two files of any kind that Clefcore reads, and makes no project."""
from pathlib import Path

import pytest
from clefcore import ClefcoreError, Project
from clefcore.interface.cli import main


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """The same score as a project and as files, and `other.musicxml` with one other note and no slur."""
    monkeypatch.chdir(tmp_path)
    song = Project.new("a.clef", bars=2, parts="violin")
    song.write("11 b1: C5/4 D5 E5 F5\n11 b2: G5/2(stacc) A5")
    song.edit(["slur 11/b1.1 b1.4"])
    for name in ("a.musicxml", "a.mxl", "a.mid", "a.cleft"):
        song.export(name)
    song.edit(["pitch b2.3:A5 B5", "remove slur 11/b1.1"])
    song.export("other.musicxml")
    song.undo()
    return tmp_path


SPELLED = ("a.clef", "a.musicxml", "a.mxl", "a.cleft")


@pytest.mark.parametrize("score", SPELLED)
@pytest.mark.parametrize("reference", SPELLED)
def test_two_files_of_one_score_are_the_same(folder, score, reference):
    before = sorted(folder.iterdir())
    r = Project.compare_files(score, reference)
    assert r["same"] and r["not_compared"] == [] and (r["score_name"], r["reference_name"]) == (score, reference)
    assert sorted(folder.iterdir()) == before


def test_the_second_file_is_the_reference(folder):
    r = Project.compare_files("other.musicxml", "a.musicxml")
    assert r["bars"] == [{"bar": 2, "part": "violin", "missing": ["b2.3:A5 1/2"], "extra": ["b2.3:B5"]}]
    assert r["signs"] == [{"bar": 1, "part": "violin", "missing": ["slur b1.1 to b1.4"]}]
    turned = Project.compare_files("a.musicxml", "other.musicxml")
    assert turned["bars"] == [{"bar": 2, "part": "violin", "missing": ["b2.3:B5 1/2"], "extra": ["b2.3:A5"]}]
    assert turned["signs"] == [{"bar": 1, "part": "violin", "extra": ["slur b1.1 to b1.4"]}]


@pytest.mark.parametrize("pair", [("a.mid", "a.musicxml"), ("a.musicxml", "a.mid")])
def test_midi_on_either_side_has_no_signs(folder, pair):
    """It plays the staccato short, which is not another length, and what the other file has is named."""
    r = Project.compare_files(*pair)
    assert r["same"] and r["not_compared"] == ["notation: articulations, slurs"]


def test_what_a_file_loses_is_said(folder, capsys):
    text = Path("a.musicxml").read_text(encoding="utf-8")
    first = text[text.index("<note"):text.index("</note>") + 7]              # a chord of one note twice
    Path("lossy.musicxml").write_text(text.replace(first, first + first.replace("<pitch>", "<chord/><pitch>"), 1), encoding="utf-8")
    r = Project.compare_files("lossy.musicxml", "a.musicxml")
    assert r["not_read"][0] == "score lossy.musicxml: note repeated in a chord (bars 1)"
    assert main(["compare", "lossy.musicxml", "a.musicxml"]) == 0
    assert "not read from the score lossy.musicxml: note repeated in a chord (bars 1)" in capsys.readouterr().out


def test_the_command_line_takes_a_file_in_place_of_a_project(folder, capsys):
    assert main(["compare", "other.musicxml", "a.cleft"]) == 0
    out = capsys.readouterr().out
    assert "b2 violin: missing: b2.3:A5 1/2 | extra: b2.3:B5" in out and "b1 violin: missing: slur b1.1 to b1.4" in out


@pytest.mark.parametrize("words, code", [(["other.musicxml", "a.musicxml", "--exit-code"], 7), (["other.musicxml", "a.musicxml"], 0),
                                         (["a.mxl", "a.musicxml", "--exit-code"], 0), (["a.clef", "other.musicxml", "--exit-code", "--json"], 7),
                                         (["none.xml", "a.musicxml", "--exit-code"], 6)])
def test_an_exit_code_for_scripts(folder, words, code):
    assert main(["compare", *words]) == code


@pytest.mark.parametrize("call, code, said", [
    (lambda: Project("a.musicxml").compare(), 2, "give a second file"),
    (lambda: Project("a.musicxml").compare("a.mid", version=1), 2, "is not a project, so it has no versions"),
    (lambda: Project.compare_files("a.musicxml", "none.mid"), 6, "no file none.mid"),
    (lambda: Project.compare_files("none.cleft", "a.mid"), 6, "no file none.cleft")])
def test_refusals(folder, call, code, said):
    with pytest.raises(ClefcoreError, match=said) as error:
        call()
    assert error.value.code == code
