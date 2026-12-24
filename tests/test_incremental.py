"""The incremental shortcuts give the answers of the full work."""
from __future__ import annotations

import pytest

from clefcore.editing.edit import _musical, _touched_all, apply_batch, same_music, touched_bars
from clefcore.score.model import BarIndex
from clefcore.formats.musicxml import to_musicxml

from helpers import edited, empty

def duo():
    s = empty(parts=("piano", "violin"))
    lines = [f"write b{n} | piano.R1: 1 E5 1/4; 2 G4 1/4; 3 C5 1/2 | piano.L1: 1 C3 1 | violin.11: 1 G5 1/2; 3 A5 1/2"
             for n in range(1, 5)]
    return apply_batch(s, lines + ["dyn piano.R/b1.1 p", "slur violin/b2.1 b2.3"]).score


COMMANDS = ["dyn piano.R/b2.1 f", "transpose piano/b2 up M2", "copy piano/b1 to b3", "insert bars 1 after b2",
            "delete bars b2", "write b2 | piano.R1: 1 C5 1/2; 3 D5 1/2", "slur piano.R1/b1.1 b1.3",
            "pitch piano.R1/b1.1:E5 F5", "octave up violin/b3", "retrograde piano/b2", "augment piano.R1/b1 to b3",
            "write b1 | violin.11: 1 R 1", "delete bars b4", "barline b2 double", "delete piano.R1/b1.1", "cresc violin/b1.1 b2.1",
            "remove dyn piano.R/b1.1", "add note piano.R1/b2.1 C6", "set length piano.R1/b1.1 1/2",
            "remove slur violin/b2.1", "text violin/b3.1 \"dolce\"", "dyn piano.R/b1.1 p", "transpose b1-b4 up P8",
            "slur piano.R1/b1.1 b3.1", "volta b2-b4 1", "repeat b2-b4", "ottava violin/b1.1 b3.1 8va"]


@pytest.mark.parametrize("command", COMMANDS)
def test_touched_bars_and_same_music_match_the_full_comparison(command):
    s = duo()
    t = apply_batch(s, [command]).score
    assert touched_bars(s, t) == _touched_all(s, t)
    assert same_music(s, t) == (_musical(s) == _musical(t))
    assert touched_bars(t, t) == [] and same_music(t, t)


@pytest.mark.parametrize("line, bars", [
    ("slur violin/b1.1 b3.1", [1, 2, 3]), ("cresc violin/b1.1 b2.3", [1, 2]), ("dim violin/b2.1 b3.end", [2, 3]), ("rit violin/b1.1 b3.1", [1, 2]),
    ("ottava violin/b1.1 b2.1 8va", [1, 2]), ("trill violin/b1.1 b2.1", [1, 2]), ("volta b2-b4 1", [2, 3, 4]), ("repeat b1-b3", [1, 2, 3]), ("repeat b2-b4 3", [2, 3, 4]), ("slur violin/b1.1 b1.3", [1])])
def test_a_line_changes_every_bar_that_it_covers(line, bars):
    from clefcore.editing.cleftext import show_marks
    s = apply_batch(duo(), ["remove slur violin/b2.1"]).score
    drawn = apply_batch(s, [line])
    assert drawn.bars == bars
    assert [n for n in range(1, 5) if show_marks(s, first=n, last=n) != show_marks(drawn.score, first=n, last=n)] == bars
    assert touched_bars(drawn.score, s) == bars                          # and so does taking it away


def test_bar_index_is_exact_near_float_ties():
    from fractions import Fraction as Q

    from clefcore.score.model import Bar
    eps = Q(1, 10 ** 20)
    bars = (Bar(1, Q(0), Q(1)), Bar(2, Q(1), Q(1) + eps), Bar(3, Q(2) + eps, Q(1)))
    index = BarIndex(bars)
    assert index.of(Q(1)) == 1 and index.of(Q(1) - eps) == 0 and index.of(Q(2)) == 1
    assert index.of(Q(2) + eps) == 2 and index.of(Q(-1)) is None and index.of(Q(4)) is None


def test_write_many_bars_matches_writing_them_one_by_one():
    s = duo()
    lines = [f"write b{n} | piano.R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2" for n in (1, 2, 3)]
    together = apply_batch(s, lines).score
    one = s
    for line in lines:
        one = apply_batch(one, [line]).score
    assert to_musicxml(together) == to_musicxml(one)


def test_every_version_rebuilds_across_chunks(tmp_path):
    from clefcore.interface import ops
    from clefcore.history.jsonpatch import apply_patch, make_patch
    from clefcore.score.model import score_hash, to_dict
    from clefcore.history.project import CHUNK, Project
    path = str(tmp_path / "h.clef")
    ops.new(path, bars=4, parts="piano,violin")
    ops.write(path, "\n".join(f"b{n} | piano.R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2 | violin.11: 1 G5 1" for n in range(1, 5)))
    edits = ["insert bars 2 after b1", "delete bars b2", "octave up piano/b1", "octave down piano/b1", "copy b1 to b3",
             "write b2 | violin.11: 1 A5 1/2; 3 B5 1/2", "dyn violin/b1.1 p", "remove dyn violin/b1.1"]
    for k in range(CHUNK + 5):
        ops.edit(path, [edits[k % len(edits)]])
    project = Project.open(path)
    assert project.version > CHUNK + 1  # some edits change nothing and make no version
    states = [project.state(n) for n in range(project.version + 1)]     # each is checked against its hash
    assert score_hash(states[-1]) == score_hash(project.score)
    for a, b in zip(states, states[1:]):
        assert apply_patch(to_dict(a), make_patch(to_dict(a), to_dict(b))) == to_dict(b)


LINES = [
    "b1 | R1: 1 D5 1/4 stacc; 2 B4+D5 1/8; 2+1/8 C5~ 1/8; 3 C5 1/4 acc ten; 4 r 1/4 | L1: 1 G2 1/2.; 4 r 1/4",
    "b2 | R1: 1 A4 1/12; 1+1/12 B4 1/12; 1+1/6 C5 1/12; 2 gC5 1/8; 2 Bb4 1/2.",
    "b2 | R2: 1 F4 1/2; 3 E4 1/2",
    "b2 | L1: 1 R 1",
]


def test_changing_nothing_is_reported():
    s = edited(empty(bars=2, parts=("piano",)), "write " + LINES[0])
    r = apply_batch(s, ["write " + LINES[0]])
    assert not r.changed and r.bars == [] and r.score is s
