"""Fermatas: their shapes, and the tempo under them."""
from fractions import Fraction as F

import pytest

from clefcore import Project
from clefcore.formats.midi import tempo_points
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.history.project import Project as Stored
from clefcore.interface.ops import ClefcoreError


def song(tmp_path, upper, lower="", tempo="60", bars=1, extra=()):
    s = Project.new(tmp_path / "a.clef", bars=bars, parts="violin,cello", tempo=tempo)
    s.write(f"b1 | violin.11: {upper}" + (f"\nb1 | cello.11: {lower}" if lower else ""))
    if extra:
        s.edit(list(extra))
    return s


def tempos(s, **options):
    score = Stored.open(s.path).score
    return [(str(F(at) / score.tpq), float(v)) for at, v in tempo_points(score, **options)]


@pytest.mark.parametrize("upper, lower, expected", [
    ("1 G4 1/2 ferm; 3 E5 1/2", "", [("0", 30), ("2", 60)]),
    ("1 G4 1/2 ferm-short; 3 E5 1/2", "", [("0", 40), ("2", 60)]),
    ("1 G4 1/2 ferm-long; 3 E5 1/2", "", [("0", 20), ("2", 60)]),
    ("1 G4 1/2 ferm; 3 E5 1/2", "1 C3 1/4; 2 C3 1/4; 3 C3 1/4; 4 C3 1/4", [("0", 30), ("1", 60)]),   # to the next note
    ("1 G4 1/4; 2 G4 1/4 ferm; 3 E5 1/2", "1 C3 1", [("0", 60), ("1", 30), ("2", 60)]),
    ("1 G4 1/2 ferm-short; 3 E5 1/2", "1 C3 1/2 ferm-long; 3 C3 1/2", [("0", 20), ("2", 60)]),       # the longest
    ("1 G4 1/2 ferm; 3 E5 1/2", "1 C3 1/4; 2 C3 1/4 ferm; 3 C3 1/2", [("0", 30), ("2", 60)]),
    ("1 G4 1/2; 3 r 1/2 ferm", "", [("0", 60), ("2", 30)]),                                          # a rest, to the end
    ("1 G4 1/4 ferm; 2 E5 1/4 ferm; 3 E5 1/2", "", [("0", 30), ("2", 60)]),
])
def test_the_tempo_under_fermatas(tmp_path, upper, lower, expected):
    s = song(tmp_path, upper, lower)
    points = [p for k, p in enumerate(tempos(s)) if not k or p[1] != tempos(s)[k - 1][1]]
    assert points == expected
    assert tempos(s, fermatas=False) == [("0", 60)]


def test_tempo_marks_and_lines_go_on_under_a_fermata(tmp_path):
    s = song(tmp_path, "1 G4 1/2 ferm; 3 E5 1/2", extra=["tempo b1.3 90"])
    assert tempos(s) == [("0", 30), ("2", 90)]
    (tmp_path / "x").mkdir()
    s = Project.new(tmp_path / "x/a.clef", bars=1, parts="violin")                      # no tempo mark: 120
    s.write("b1 | 11: 1 G4 1/2 ferm; 3 E5 1/2")
    assert tempos(s) == [("0", 60), ("2", 120)]


def test_the_audio_view_lasts_longer(tmp_path):
    s = song(tmp_path, "1 G4 1/2 ferm; 3 E5 1/2")
    notes = s.view("playback")["playback"]["parts"][0]["notes"]
    assert [(n["start"], n["length"], n["seconds"], n["duration"]) for n in notes] == [("0", "2", 0, 4), ("2", "2", 4, 2)]
    plain = s.view("playback", without_fermatas=True)["playback"]["parts"][0]["notes"]
    assert [n["duration"] for n in plain] == [2, 2]
    s.export(tmp_path / "a.mid")
    s.export(tmp_path / "b.mid", without_fermatas=True)
    assert (tmp_path / "a.mid").read_bytes().count(b"\xff\x51\x03") == 2
    assert (tmp_path / "b.mid").read_bytes().count(b"\xff\x51\x03") == 1


@pytest.mark.parametrize("sign, held", [("ferm", 32), ("ferm-short", 24), ("ferm-long", 48)])
def test_a_trill_goes_on_at_its_speed_through_a_fermata(tmp_path, sign, held):
    s = song(tmp_path, f"1 G4 1/2 tr {sign}; 3 E5 1/2 tr", tempo="120")
    notes = s.view("playback")["playback"]["parts"][0]["notes"]
    assert len([n for n in notes if F(n["start"]) < 2]) == held and len([n for n in notes if F(n["start"]) >= 2]) == 16
    assert len({round(n["duration"], 6) for n in notes}) == 1
    plain = s.view("playback", without_fermatas=True)["playback"]["parts"][0]["notes"]
    assert len(plain) == 32


def test_shapes_survive_every_format(tmp_path):
    bar = "1 G4 1/4 ferm-short; 2 A4 1/4 ferm; 3 r 1/2 ferm-long"
    s = song(tmp_path, bar)
    s.export(tmp_path / "a.musicxml")
    assert "<fermata type=\"upright\">angled</fermata>" in (tmp_path / "a.musicxml").read_text(encoding="utf-8")
    again, report = read_musicxml(tmp_path / "a.musicxml")
    assert report.lossless
    assert [e.marks for e in again.parts[0].events] == [("fermata-short",), ("fermata",), ("fermata-long",)]
    s.export(tmp_path / "a.cleft")
    copy = Project.import_file(tmp_path / "a.cleft", tmp_path / "b.clef")
    assert bar in copy.show(long=True)["text"] and copy.check()["ok"]
    s.export(tmp_path / "a.krn", parts="violin")
    assert (tmp_path / "a.krn").read_text(encoding="utf-8").count(";") == 3
    assert "short fermata" in s.describe()["text"]


def test_one_fermata_at_a_time(tmp_path):
    s = song(tmp_path, "1 G4 1/2 ferm stacc; 3 E5 1/2")
    s.edit(["mark violin.11/b1.1 ferm-long"])
    assert "1 G4 1/2 stacc ferm-long" in s.show("b1", part="violin", long=True)["text"]
    s.edit(["unmark violin.11/b1.1 ferm-long"])
    assert "ferm" not in s.show("b1", part="violin", long=True)["text"]
    with pytest.raises(ClefcoreError):
        s.edit(["mark violin.11/b1.1 ferm-huge"])
