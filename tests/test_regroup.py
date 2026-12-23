"""regroup: durations notated along the meter, what sounds unchanged."""
from __future__ import annotations

from fractions import Fraction as Q

import pytest

from clefcore.interface import ops
from clefcore.score.notation import split
from clefcore.score.pitch import parse_meter
from clefcore.editing.regroup import levels, pieces


def _cut(meter: str, start, length):
    lv, beat = levels(parse_meter(meter))
    return [str(x) for x in pieces(Q(start), Q(start) + Q(length), Q(0), 0, lv, beat)]


@pytest.mark.parametrize("meter,start,length,expected", [
    ("4/4", 0, 3, ["3"]),                      # dotted half on beat 1
    ("4/4", 1, 3, ["1", "2"]),                 # beat 2 to the end: quarter + half
    ("4/4", 1, 2, ["1", "1"]),                 # the middle of the bar shows
    ("4/4", 2, 2, ["2"]),
    ("4/4", Q(1, 2), Q(3, 2), ["1/2", "1"]),   # off-beat: the beat shows
    ("4/4", 0, Q(5, 2), ["2", "1/2"]),
    ("3/4", 1, 2, ["2"]),                      # starts a beat, fits: one value
    ("3/4", Q(1, 2), 1, ["1/2", "1/2"]),
    ("4/4", 3, 1, ["1"]),
    ("4/4", Q(7, 2), Q(1, 2), ["1/2"]),
    ("6/8", 0, 1, ["1"]),                      # quarter-eighth inside a beat
    ("6/8", Q(1, 2), 1, ["1"]),                # eighth-quarter inside a beat
    ("6/8", 1, 1, ["1/2", "1/2"]),             # across the two beats
    ("6/8", 0, 3, ["3"]),
    ("2/4", Q(1, 4), Q(1, 2), ["1/2"]),        # sixteenth-eighth-sixteenth
    ("12/8", 0, Q(9, 2), ["3", "3/2"]),
    ("C|", 1, 2, ["1", "1"]),                  # in cut time the half shows
])
def test_cut_along_the_meter(meter, start, length, expected):
    assert _cut(meter, start, length) == expected


def test_every_cut_adds_up_and_can_be_written():
    for meter in ("4/4", "3/4", "2/4", "6/8", "9/8", "12/8", "5/4", "7/8", "3/8", "2/2"):
        m = parse_meter(meter)
        step = Q(1, 8)
        n = int(m.length / step)
        for a in range(n):
            for b in range(a + 1, n + 1):
                got = [Q(x) for x in _cut(meter, a * step, (b - a) * step)]
                assert sum(got) == (b - a) * step
                assert all(split(x) == [x] for x in got), (meter, a, b, got)


def _sounding(path):
    from clefcore.performance.perform import written_notes
    from clefcore.history.project import Project
    return [(w.onset, w.pitch) for w in written_notes(Project.open(path).score)]


def test_regroup_rewrites_the_notation_not_the_music(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=2, parts="piano")
    ops.write(path, "b1 | R1: 1 C5 1/8; 1+1/8 D5 1/4; 2+1/8 E5~ 1/8; 3 E5~ 1/8; 3+1/8 E5 1/8; 4 F5 1/4 acc | "
                    "L1: 1 C3 1/4; 2 r 1/2; 4 G2 1/4\n"
                    "b2 | R1: 1 G5 3/4 stacc; 4 r 1/4 | L1: 1 C3 1")
    before = _sounding(path)
    ops.edit(path, ["regroup b1-b2"])
    text = ops.show_text(path, "b1-b2", long=True)["text"]
    assert "1+1/8 D5~ 1/8; 2 D5 1/8; 2+1/8 E5~ 1/8; 3 E5 1/4; 4 F5 1/4 acc" in text   # beat 2 shows; ties joined
    assert "2 r 1/4; 3 r 1/4" in text                                                    # the middle of the bar
    assert "1 G5 1/2. stacc" in text                                                      # already right
    assert _sounding(path) == before
    assert ops.edit(path, ["regroup b1-b2"])["changed"] is False                          # a second time: nothing


def test_regroup_leaves_tuplets_and_marked_pieces(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=1, parts="piano")
    ops.write(path, "b1 | R1: 1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/12; 2 F5~ 1/4; 3 F5 1/2 acc | L1: 1 C3 1")
    assert ops.edit(path, ["regroup b1"])["changed"] is False
