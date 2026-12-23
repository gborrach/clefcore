"""How loud each note is played: an explicit velocity, and articulations in MIDI."""
from clefcore.formats.midi import parse_smf, to_midi
from clefcore.formats.musicxml import write_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import dumps, loads, to_document
from clefcore.history.project import Project
from clefcore.interface import ops
from clefcore.score.model import from_dict, to_dict

import pytest


def _project(tmp_path):
    path = str(tmp_path / "v.clef")
    ops.new(path, bars=2, parts="piano")
    ops.write(path, "b1 | R1: 1 E5+G5=70 1/2; 3 F5=110~ 1/2 | L1: 1 C3 1\n"
                    "b2 | R1: 1 F5 1/4 stacc; 2 G5 1/4 marc; 3 A5 1/2 | L1: 1 R 1")
    ops.edit(path, ["velocity R/b1.1:E5 40", "mark L/b1.1 accent", "dyn R/b1.1 mf"])
    return path


def _played(score):
    _, tracks, _ = parse_smf(to_midi(score))
    return [(start, end, pitch, v) for start, end, pitch, _, v in sorted(tracks[1].notes)]


def test_velocity_in_bar_text_and_command(tmp_path):
    path = _project(tmp_path)
    score = Project.open(path).score
    heads = {h.pitch.name: h.velocity for e in score.parts[0].events if e.onset == 0 for h in e.heads}
    assert heads["E5"] == 40 and heads["G5"] == 70 and heads["C3"] == 0
    assert "E5=40+G5=70" in ops.show_text(path, bars="b1", long=True)["text"]
    ops.edit(path, ["velocity R/b1.1 off"])
    score = Project.open(path).score
    assert all(h.velocity == 0 for e in score.parts[0].events if e.onset == 0 for h in e.heads)


@pytest.mark.parametrize("bad", ["velocity R/b1.1 0", "velocity R/b1.1 128", "velocity R/b1.1 loud",
                                 "velocity L/b2.1 90"])
def test_velocity_refuses_what_it_cannot_set(tmp_path, bad):
    path = _project(tmp_path)
    with pytest.raises(ops.ClefcoreError):
        ops.edit(path, [bad])


def test_velocity_out_of_range_in_bar_text(tmp_path):
    path = _project(tmp_path)
    with pytest.raises(ops.ClefcoreError):
        ops.write(path, "b1 | R1: 1 E5=200 1")


def test_velocity_survives_every_format(tmp_path):
    score = Project.open(_project(tmp_path)).score
    assert from_dict(to_dict(score)) == score
    assert loads(dumps(to_document(score))) == score
    write_musicxml(score, tmp_path / "v.musicxml")
    back, _ = read_musicxml(tmp_path / "v.musicxml")
    assert sorted((h.pitch.name, h.velocity) for p in back.parts for e in p.events for h in e.heads) == \
        sorted((h.pitch.name, h.velocity) for p in score.parts for e in p.events for h in e.heads)


def test_midi_plays_velocities_and_articulations(tmp_path):
    played = _played(Project.open(_project(tmp_path)).score)
    assert played == [
        (0, 960, 76, 40),          # its own velocity
        (0, 960, 79, 70),
        (0, 1920, 48, 96),         # mf (80) and an accent (+16)
        (960, 2160, 77, 110),      # tied into bar 2, where its staccato quarter sounds half its length
        (2400, 2880, 79, 104),     # marcato (+24)
        (2880, 3840, 81, 80),
    ]
