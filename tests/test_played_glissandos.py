"""Glissandos and slides: what is heard, and slides from MusicXML."""
import re
from fractions import Fraction as Q

import pytest

from clefcore import Project
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops


def new(tmp_path, *commands, parts="violin"):
    p = Project.new(str(tmp_path / "s.clef"), bars=2, parts=parts)
    p.edit(list(commands))
    return p


def heard(p):
    return [(Q(n["start"]), Q(n["length"]), n["pitch"], n.get("ornament", "")) for n in p.view("playback")["playback"]["parts"][0]["notes"]]


@pytest.mark.parametrize("line", ["glissando", "slide"])
def test_a_run_takes_the_last_third_of_the_note(tmp_path, line):
    p = new(tmp_path, "write b1 | 11: 1 C5 1/2; 3 G5 1/2", f"{line} b1.1 b1.3")
    rows = heard(p)
    assert rows[0] == (0, Q(4, 3), 72, line) and rows[-1] == (2, 2, 79, "")
    assert [r[2] for r in rows] == [72, 73, 74, 75, 76, 77, 78, 79] and {r[1] for r in rows[1:-1]} == {Q(1, 9)}
    p.edit([f"remove {line} b1.1"])
    assert len(heard(p)) == 2


def test_down_a_step_and_from_tied_notes(tmp_path):
    p = new(tmp_path, "write b1 | 11: 1 G5 1/2; 3 E5 1/2", "gliss b1.1 b1.3")
    assert [r[:3] for r in heard(p)] == [(0, Q(4, 3), 79), (Q(4, 3), Q(1, 3), 78), (Q(5, 3), Q(1, 3), 77), (2, 2, 76)]
    p = Project.new(str(tmp_path / "t.clef"), bars=2, parts="violin")
    p.edit(["write b1 | 11: 1 C5~ 1/1", "write b2 | 11: 1 C5 1/2; 3 D5 1/2", "slide b2.1 b2.3"])
    assert [r[:3] for r in heard(p)] == [(0, 5 + Q(1, 3), 72), (5 + Q(1, 3), Q(2, 3), 73), (6, 2, 74)]
    p.edit(["pitch b2.3:D5 C#5"])                              # nothing lies between
    assert [r[2] for r in heard(p)] == [72, 73]


def test_chords_go_from_the_lowest_note_up(tmp_path):
    p = new(tmp_path, "write b1 | R1: 1 C4+E4+G4 1/2; 3 D4+F#4 1/2", "slide R1/b1.1 b1.3", parts="piano")
    assert sorted((a, n) for a, _, n, _ in heard(p)) == [(0, 60), (0, 64), (0, 67), (Q(4, 3), 61), (Q(4, 3), 65), (2, 62), (2, 66)]


def test_a_slide_is_written_and_read_again(tmp_path):
    p = new(tmp_path, "write b1 | 11: 1 C5 1/2; 3 G5 1/2", "slide b1.1 b1.3", "line slide b1.1 dashed", "color slide b1.1 #C00000")
    xml = to_musicxml(ops._open(p.path).score)
    assert len(re.findall("<slide ", xml)) == 2
    file = tmp_path / "s.musicxml"
    file.write_text(xml, encoding="utf-8")
    back, report = read_musicxml(file)
    one, two = back.parts[0].spans[0], ops._open(p.path).score.parts[0].spans[0]
    assert (one.kind, one.start, one.end, one.look) == (two.kind, two.start, two.end, two.look) and not report.kept
    assert "slide begins" in str(p.describe()) and "slide 11/b1.1 b1.3" in str(p.show(marks=True))


@pytest.mark.parametrize("line, tag", [("gliss", "glissando"), ("slide", "slide")])
def test_words_along_the_line(tmp_path, line, tag):
    p = new(tmp_path, "write b1 | 11: 1 C5 1/2; 3 G5 1/2", f'{line} b1.1 b1.3 "gliss. & port."')
    xml = to_musicxml(ops._open(p.path).score)
    assert f">gliss. &amp; port.</{tag}>" in xml and f'{line} 11/b1.1 b1.3 "gliss. & port."' in str(p.show(marks=True))
    file = tmp_path / "s.musicxml"
    file.write_text(xml, encoding="utf-8")
    back, report = read_musicxml(file)
    assert [s.text for s in back.parts[0].spans] == ["gliss. & port."] and not report.kept and not report.not_represented


@pytest.mark.parametrize("change", [
    lambda t: re.sub('<slide type="stop"[^>]*/>', "", t), lambda t: re.sub(r'<slide type="start"', '<slide type="start" accelerate="yes"', t)])
def test_a_slide_to_no_note_or_told_how_to_play_is_kept(tmp_path, change):
    p = new(tmp_path, "write b1 | 11: 1 C5 1/2; 3 G5 1/2", "slide b1.1 b1.3")
    file = tmp_path / "s.musicxml"
    file.write_text(change(to_musicxml(ops._open(p.path).score)), encoding="utf-8")
    ends = file.read_text(encoding="utf-8").count("<slide ")
    back, report = read_musicxml(file)
    assert not back.parts[0].spans and "slide" in report.kept and to_musicxml(back).count("<slide ") == ends


@pytest.mark.parametrize("line", ["gliss", "slide"])
def test_a_note_split_by_a_new_meter_slides_from_its_last_piece(tmp_path, line):
    p = new(tmp_path, "write b1 | 11: 1 C5 1/4; 2 D5 1/2; 4 G5 1/4", f"{line} b1.2 b1.4", "meter b1 2/4")
    s = ops._open(p.path).score
    assert [(float(s.quarters(x.start)), float(s.quarters(x.end))) for x in s.parts[0].spans] == [(2, 3)] and p.check()["valid"]
    assert [r[:3] for r in heard(p)][1:4] == [(1, Q(5, 3), 74), (Q(8, 3), Q(1, 12), 75), (Q(11, 4), Q(1, 12), 76)]
