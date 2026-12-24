"""Bowings, open strings, stopped notes, snap pizzicato, soft accents, spiccato, stress, and the dynamics n, pf and sfzp."""
import pytest

from clefcore import Project
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops
from clefcore.interface.ops import ClefcoreError
from clefcore.score.model import DYNAMICS, MARKS

SIGNS = {"upbow": "up-bow", "downbow": "down-bow", "open": "open-string", "stopped": "stopped", "snap": "snap-pizzicato",
         "softacc": "soft-accent", "spicc": "spiccato", "stress": "stress", "unstress": "unstress"}


@pytest.fixture
def song(tmp_path):
    p = Project.new(str(tmp_path / "s.clef"), bars=2, parts="violin")
    p.write("b1 | 11: 1 D5 1/4; 2 E5 1/4; 3 F5 1/4; 4 G5 1/4")
    return p


def again(p, tmp_path):
    file = tmp_path / "t.musicxml"
    file.write_text(to_musicxml(ops._open(p.path).score), encoding="utf-8")
    return file.read_text(encoding="utf-8"), *read_musicxml(file)


@pytest.mark.parametrize("short, mark", SIGNS.items())
def test_a_sign_is_written_shown_and_read_again(song, tmp_path, short, mark):
    assert mark in MARKS
    song.edit([f"mark b1.1 {short}", f"mark b1.2 {mark}", f"place b1.1 {short} below"])
    assert f"D5 1/4 {short}" in str(song.show(long=True)) and f"E5 1/4 {short}" in str(song.show(long=True))
    xml, back, report = again(song, tmp_path)
    assert xml.count(f"<{mark}") == 2 and f'<{mark} placement="below"/>' in xml
    assert [(e.marks, e.look) for e in back.parts[0].events[:2]] == [((mark,), ((mark, "below"),)), ((mark,), ())] and not report.kept
    song.edit([f"unmark b1.1 {short}"])
    first = ops._open(song.path).score.parts[0].events[0]
    assert (first.marks, first.look) == ((), ())


def test_several_signs_on_one_note(song, tmp_path):
    song.edit(["mark b1.1 upbow harm softacc stacc", "mark b1.1 downbow"])
    xml, back, _ = again(song, tmp_path)
    assert back.parts[0].events[0].marks == ("staccato", "down-bow", "soft-accent", "harmonic") and xml.count("<technical>") == 1
    with pytest.raises(ClefcoreError):
        song.edit(["mark b2.1 upbow"])                   # a rest


@pytest.mark.parametrize("dynamic, first, later", [("sfzp", 112, 49), ("pf", 49, 96), ("n", 1, 1)])
def test_the_dynamics_are_heard_and_read_again(song, tmp_path, dynamic, first, later):
    assert dynamic in DYNAMICS
    song.edit([f"dyn b1.1 {dynamic}"])
    assert [n["velocity"] for n in song.view("playback")["playback"]["parts"][0]["notes"]] == [first] + [later] * 3
    xml, back, report = again(song, tmp_path)
    assert f"<dynamics><{dynamic}/></dynamics>" in xml.replace("\n", "") and [d.value for d in back.parts[0].directions] == [dynamic]


def test_how_the_marks_are_heard(song):
    song.edit(["dyn b1.1 mf", "mark b1.1 spicc", "mark b1.2 softacc", "mark b1.3 stress", "mark b1.4 upbow"])
    notes = song.view("playback")["playback"]["parts"][0]["notes"]
    assert [n["velocity"] for n in notes] == [80, 88, 88, 80]
    assert notes[0]["duration"] * 2 == notes[3]["duration"]


def test_a_kern_file_has_the_bowings(song, tmp_path):
    song.edit(["mark b1.1 upbow", "mark b1.2 downbow", "mark b1.3 spicc"])
    song.export(str(tmp_path / "s.krn"))
    text = (tmp_path / "s.krn").read_text(encoding="utf-8")
    assert "4ddv" in text and "4eeu" in text and "4ffs" in text
