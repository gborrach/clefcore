"""Lines: octave lines, tempo-change lines, glissando and trill lines."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from clefcore.interface import ops
from clefcore.history.project import Project
from clefcore.editing.cleftext import show_marks

from helpers import edited, empty


def _song(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=3, parts="piano")
    ops.write(path, "b1 | R1: 1 C6 1/4; 2 D6 1/4; 3 E6 1/2 | L1: 1 C3 1\n"
                    "b2 | R1: 1 G4 1/4; 2 C5 1/4; 3 E5 1/2 | L1: 1 G2 1\n"
                    "b3 | R1: 1 D5 1/2; 3 C5 1/2 | L1: 1 C3 1")
    ops.edit(path, ["ottava R1/b1.1 b1.3 8va", "octave line L1/b3.1 b3.1 8vb", "glissando R1/b2.1 b2.2",
                    "trill R1/b3.1 b3.3", "ornament R1/b3.1 trill", "rit R/b3.1 b3.3", "accel L/b1.1 b2.1"])
    return path


def _marks(path):
    return sorted(show_marks(Project.open(path).score).splitlines())


def test_commands_and_marks(tmp_path):
    path = _song(tmp_path)
    marks = _marks(path)
    for line in ("ottava R/b1.1 b1.3 8va", "ottava L/b3.1 b3.1 8vb", "gliss R1/b2.1 b2.2",
                 "trill R1/b3.1 b3.3", "rit R/b3.1 b3.3", "accel L/b1.1 b2.1"):
        assert line in marks, (line, marks)
    for bad in ("ottava R1/b1.1 b1.3 22ma", "glissando R1/b1.1 L1/b2.1", "glissando R1/b1.2 b1.2"):
        with pytest.raises(ops.ClefcoreError):
            ops.edit(path, [bad])


def test_musicxml_both_ways(tmp_path):
    path = _song(tmp_path)
    out = tmp_path / "s.musicxml"
    ops.export(path, str(out))
    root = ET.parse(out).getroot()
    shifts = [(x.get("type"), x.get("size")) for x in root.iter("octave-shift")]
    assert ("down", "8") in shifts and ("up", "8") in shifts and shifts.count(("stop", "8")) == 2
    assert len(list(root.iter("glissando"))) == 2 and len(list(root.iter("wavy-line"))) == 2
    assert {w.text for w in root.iter("words")} >= {"rit.", "accel."}
    back = str(tmp_path / "back.clef")
    r = ops.import_file(str(out), back)
    assert r["report"]["not_represented"] == {}
    assert _marks(back) == _marks(path)


def test_described(tmp_path):
    text = ops.describe(_song(tmp_path))["text"]
    for words in ("octave higher begins", "octave lower begins", "glissando begins", "trill line begins",
                  "ritardando begins", "accelerando ends"):
        assert words in text, words


def test_tempo_lines_change_the_tempo_beat_by_beat_between_two_marks(tmp_path):
    from fractions import Fraction as Q
    from clefcore.formats.midi import read_midi, tempo_points, to_midi
    path = str(tmp_path / "t.clef")
    ops.new(path, bars=6, parts="piano")
    ops.edit(path, ["tempo b1 120", "rit R/b2.1 b2.4", "tempo b3 60", "accel R/b4.1 b4.3"])
    ops.append(path, "R1", "C5 1; D5 1; E5 1; F5 1; G5 1; A5 1")
    score = Project.open(path).score
    points = tempo_points(score)
    # from 120 where the line starts to 60 on the beat of the next mark, one step a beat
    # the accel. has no tempo mark after it: it goes to four thirds of the tempo by its end
    expected = [(0, 120), (5, 105), (6, 90), (7, 75), (8, 60), (13, 70), (14, 80)]
    assert [(float(score.quarters(a)), float(v)) for a, v in points] == expected
    midi = tmp_path / "t.mid"
    midi.write_bytes(to_midi(score))
    played, _ = read_midi(str(midi))
    assert [(float(t.at), float(t.bpm * t.unit)) for t in played.tempos] == expected


def test_tempo_lines_count_dotted_beats_in_compound_meters(tmp_path):
    from fractions import Fraction as Q
    from clefcore.formats.midi import tempo_points
    path = str(tmp_path / "c.clef")
    ops.new(path, bars=3, parts="piano", meter="6/8")
    ops.edit(path, ["tempo b1 60 1/4.", "accel R/b1.1 b1.4", "tempo b2 90 1/4."])
    score = Project.open(path).score
    points = [(score.quarters(a), v) for a, v in tempo_points(score)]
    assert points == [(Q(0), Q(90)), (Q(3, 2), Q(225, 2)), (Q(3), Q(135))]   # quarters per minute


def test_hairpins_spread_the_change_over_the_notes_up_to_the_next_dynamic(tmp_path):
    from fractions import Fraction as Q
    from clefcore.formats.midi import dynamic_points, parse_smf, to_midi
    path = str(tmp_path / "d.clef")
    ops.new(path, bars=4, parts="piano")
    ops.append(path, "R1", "C5 1/8; D5 1/8; E5 1/8; F5 1/8; G5 1/4; A5 1/4; B5~ 1/2; B5 1/4; r 1/4; C6 1; D6 1")
    # the sign ends on beat 3 of bar 1; the first dynamic after it is the f of bar 2
    ops.edit(path, ["dyn R/b1.1 p", "cresc R/b1.1 b1.3", "dyn R/b2.1 f", "dim R/b3.1 b3.4"])
    score = Project.open(path).score
    onsets = [Q(0), Q(1, 2), Q(1), Q(3, 2), Q(2), Q(3)]
    expected = [(t, round(49 + 47 * t / 4)) for t in onsets]
    levels, accents = dynamic_points(score, score.parts[0], 1)
    assert ([(score.quarters(t), v) for t, v in levels], accents) == (expected + [(Q(4), 96), (Q(11), 80)], {})
    _, tracks, _ = parse_smf(to_midi(score))
    velocities = [v for _, _, _, _, v in sorted(tracks[1].notes)]
    # the tied B5 sounds once, at the velocity of its start; the dim. has no dynamic after it: the last note is one dynamic softer
    assert velocities == [v for _, v in expected] + [96, 96, 80]


def test_dynamics_per_instrument_and_per_staff(tmp_path):
    from clefcore.formats.midi import parse_smf, to_midi
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=2, parts="violin,piano")
    ops.write(path, "b1 | violin.11: 1 C5 1 | piano.R1: 1 E5 1/4; 2 F5 1/4; 3 G5 1/4; 4 A5 1/4 "
                    "| piano.L1: 1 C3 1/4; 2 D3 1/4; 3 E3 1/4; 4 F3 1/4")
    ops.edit(path, ["dyn violin/b1.1 pp", "dyn piano.R/b1.1 f", "dyn piano.L/b1.1 p", "dyn piano.L/b1.2 sfz",
                    "dyn piano.R/b1.3 fp", "cresc piano.L/b1.3 b1.4"])
    _, tracks, _ = parse_smf(to_midi(Project.open(path).score))
    violin, piano = (sorted(t.notes) for t in tracks[1:])
    assert [v for *_, v in violin] == [36]
    right = [v for _, _, pitch, _, v in piano if pitch >= 60]
    left = [v for _, _, pitch, _, v in piano if pitch < 60]
    assert right == [96, 96, 96, 49]          # fp: loud on its note, then p
    assert left == [49, 112, 49, 65]          # sfz on its note only; the cresc. has no dynamic after it: one dynamic louder


def test_a_staff_without_dynamics_follows_the_other(tmp_path):
    from clefcore.formats.midi import parse_smf, to_midi
    path = str(tmp_path / "f.clef")
    ops.new(path, bars=1, parts="piano")
    ops.write(path, "b1 | R1: 1 E5 1/2; 3 F5 1/2 | L1: 1 C3 1/2; 3 F2 1/2")
    ops.edit(path, ["dyn R/b1.1 pp", "dyn R/b1.3 ff"])
    _, tracks, _ = parse_smf(to_midi(Project.open(path).score))
    assert [v for *_, v in sorted(tracks[1].notes)] == [36, 36, 112, 112]


@pytest.mark.parametrize("kind, pitch", [("8va", "C5"), ("8vb", "C3"), ("15ma", "C6"), ("15mb", "C2")])
def test_keep_written_octave_line(tmp_path, kind, pitch):
    path = str(tmp_path / "octave.clef")
    ops.new(path, bars=1, parts="piano")
    ops.write(path, "b1 | R1: 1 C4 1/2; 3 E4 1/2 | L1: 1 C3 1")
    command = f"ottava R1/b1.1 b1.1 {kind} --keep-written"
    ops.edit(path, [command])
    part = Project.open(path).score.parts[0]
    assert [h.pitch.name for e in part.events for h in e.heads] == [pitch, "E4", "C3"]
    for bad in (command, "ottava R1/b1.1 L1/b1.1 8va", "ottava R1/b1.3 b1.3 8va --bad"):
        with pytest.raises(ops.ClefcoreError):
            ops.edit(path, [bad])


def test_slurs_never_end_on_rests():
    s = edited(empty(bars=3, parts=("piano",)), "append R1: C5 1/4; D5 1/4; E5 1/4; F5 1/4; G5 1; A5 1", "slur b1.1:C5 b3.1:A5")
    copied = edited(s, "insert bars 2 after b3", "copy b1-b2 to b4")
    assert show_marks(copied).count("slur") == 1          # the slur reaches b3, outside the copied bars
    deleted = edited(s, "delete b3.1:A5")
    assert "slur" not in show_marks(deleted)


@pytest.fixture
def path(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, parts="violin", bars=2)
    ops.write(path, "11 b1: C5/2 D5")
    return path


def test_an_octave_line_written_again(path):
    ops.edit(path, ["ottava 11/b1.1 b1.3 8va"])
    assert not ops.edit(path, ["ottava 11/b1.1 b1.3 8va"])["changed"]
    ops.edit(path, ["ottava 11/b1.1 b1.3 15ma"])
    assert [x["event"] for x in ops.find(path, kind="8va,15ma")["found"]] and len(ops.find(path, kind="8va,15ma")["found"]) == 1
