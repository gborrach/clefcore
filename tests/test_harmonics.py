"""Harmonics: the sign, the diamonds, and what is heard."""
import pytest

from clefcore.formats.kern import to_kern
from clefcore.formats.musicxml import write_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import dumps, loads, to_document
from clefcore.history.project import Project
from clefcore.interface import ops
from clefcore.score.pitch import parse_pitch


def midi(*names):
    return [parse_pitch(x).midi for x in names]


def song(tmp_path, bar, *commands, parts="violin"):
    path = str(tmp_path / "h.clef")
    ops.new(path, bars=2, parts=parts)
    ops.write(path, f"b1 | {bar}")
    if commands:
        ops.edit(path, list(commands))
    return path


def heard(path):
    return [n["midi"] if "midi" in n else n["pitch"] for n in ops.view(path, "playback")["playback"]["parts"][0]["notes"]]


@pytest.mark.parametrize("part, bar, sound", [
    ("violin", "11: 1 A5 1 harm", ["A5"]), ("violin", "11: 1 G4/diamond 1", ["G4"]),
    ("violin", "11: 1 A4+D5/diamond 1", ["A6"]), ("violin", "11: 1 A4+E5/diamond 1", ["E6"]),
    ("violin", "11: 1 A4+D5/diamond+A6 1", ["A6"]), ("violin", "11: 1 A4+E5 1", ["A4", "E5"]), ("cello", "11: 1 G3/diamond 1", ["G3"]),
    ("double-bass", "11: 1 G3+C4/diamond 1", ["G4"]), ("harp", "R1: 1 C5 1 harm", ["C6"]), ("flute", "11: 1 G4/diamond 1", ["G4"]),
])
def test_what_is_heard(tmp_path, part, bar, sound):
    assert heard(song(tmp_path, bar, parts=part)) == midi(*sound)


def test_a_tied_harmonic_is_one_sound(tmp_path):
    assert heard(song(tmp_path, "11: 1 A4~+D5/diamond~ 1/2; 3 A4+D5/diamond 1/2")) == midi("A6")


def test_the_command(tmp_path):
    path = song(tmp_path, "11: 1 A4 1/2; 3 A5 1/2", "harmonic b1.1 artificial", "harmonic b1.3")
    assert "A4+D5/diamond 1/2; 3 A5 1/2 harm" in ops.show_text(path, "b1", long=True)["text"] and heard(path) == midi("A6", "A5")
    ops.edit(path, ["harmonic b1.1 off", "harmonic b1.3 off"])
    assert "1 A4 1/2; 3 A5 1/2" in ops.show_text(path, "b1", long=True)["text"]
    for bad in ("harmonic b1.1 off", "harmonic b2.1", "harmonic b1.1 loud"):
        with pytest.raises(ops.ClefcoreError):
            ops.edit(path, [bad])


def test_a_tied_note_becomes_one_harmonic(tmp_path):
    path = song(tmp_path, "11: 1 A4~ 1/2; 3 A4 1/2", "harmonic b1.1 artificial")
    assert heard(path) == midi("A6")
    ops.edit(path, ["harmonic b1.1 off"])
    assert "1 A4~ 1/2; 3 A4 1/2" in ops.show_text(path, "b1", long=True)["text"]


def test_the_sign_survives_every_format(tmp_path):
    score = Project.open(song(tmp_path, "11: 1 A5 1/2 harm; 3 A4+D5/diamond 1/2", "place b1.1 harmonic below")).score
    assert loads(dumps(to_document(score))) == score and "o" in to_kern(score)
    write_musicxml(score, tmp_path / "h.musicxml")
    back, report = read_musicxml(tmp_path / "h.musicxml")
    first = back.parts[0].events[0]
    assert first.marks == ("harmonic",) and dict(first.look) == {"harmonic": "below"} and report.lossless and not report.kept


def test_the_details_of_a_file_are_kept(tmp_path):
    write_musicxml(Project.open(song(tmp_path, "11: 1 A5 1 harm")).score, tmp_path / "h.musicxml")
    text = (tmp_path / "h.musicxml").read_text(encoding="utf-8").replace("<natural/>", "<artificial/><sounding-pitch/>")
    (tmp_path / "h.musicxml").write_text(text, encoding="utf-8")
    score, report = read_musicxml(tmp_path / "h.musicxml")
    assert score.parts[0].events[0].marks == ("harmonic",) and report.kept
    write_musicxml(score, tmp_path / "again.musicxml")
    again = (tmp_path / "again.musicxml").read_text(encoding="utf-8")
    assert again.count("<harmonic") == 1 and "<artificial/><sounding-pitch/>" in again
