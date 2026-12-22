"""Padding preserves written positions and inserts real silence."""
from fractions import Fraction

import pytest

from clefcore.editing.edit import EditError, apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate


def base(pickup=None):
    return new_score(parse_meter("2/4"), parse_key("C"), 3, ("piano",), pickup=pickup)


def edit(score, *lines):
    result = apply_batch(score, list(lines)).score
    assert not errors(validate(result))
    return result


def test_pad_stops_at_meter_change_and_moves_following_marks(tmp_path):
    s = edit(base(), "meter b3 4/4", "write b1 R1: 1 C5 1/2", "write b2 R1: 1 D5 1/2",
             "write b3 R1: 1 E5 1", "tempo b3 120", 'text L/b2.2 "dolce"',
             "cresc R/b1.1 b2.1", "slur R1/b1.1 b2.1", "bar b2 page-break on")
    padded = edit(s, "meter b1 3/4 --pad-bars")
    assert [b.length for b in padded.bars] == [3, 3, 4]
    assert padded.bars[1].page_break and padded.tempos[0].at == 6
    p = padded.parts[0]
    assert p.directions[0].at == 4
    assert {x.kind: x.end for x in p.spans} == {"cresc": 2, "slur": 3}
    assert [e.onset for e in p.lane(1, 1) if e.heads] == [0, 3, 6]
    assert [e.onset for e in p.lane(1, 1) if e.is_rest] == [2, 5]
    assert all(e.whole_bar for e in p.lane(2, 1))
    assert edit(padded, "meter b1 3/4 --pad-bars") == padded
    path = tmp_path / "pad.musicxml"
    path.write_text(to_musicxml(padded), encoding="utf-8")
    again, _ = read_musicxml(path)
    assert [again.quarters(b.length) for b in again.bars] == [3, 3, 4]
    assert {x.kind: again.quarters(x.end) for x in again.parts[0].spans} == {"cresc": 2, "slur": 3}


def test_pad_cuts_only_ties_crossing_new_rests_and_fills_active_voices():
    s = edit(base(), "write b1 | R1: 1 C5~ 1/4; 2 C5~ 1/4 | R2: 1 E4 1/2",
             "write b2 R1: 1 C5 1/2")
    padded = edit(s, "meter b1 5/8 --pad-bars")
    p = padded.parts[0]
    assert [e.heads[0].tie for e in p.lane(1, 1) if e.heads] == [True, False, False]
    assert [(padded.quarters(e.onset), padded.quarters(e.duration)) for e in p.lane(1, 2) if e.is_rest] == [
        (2, Fraction(1, 2))]


def test_pad_pickup_and_invalid_options():
    s = base(Fraction(1))
    padded = edit(s, "meter b0 3/4 --pad-bars")
    assert [b.length for b in padded.bars] == [1, 3, 3, 3]
    assert padded.has_pickup
    same = edit(s, "meter b1 4/8 --pad-bars")
    assert same.quarters(same.end) == s.quarters(s.end)
    for args in ("1/4 --pad-bars", "3/4 --pad-bars --keep-bars", "3/4 --pad-bars extra"):
        with pytest.raises(EditError):
            edit(s, "meter b1 " + args)


def test_tuplet_ending_at_barline_does_not_absorb_padding():
    s = edit(base(), "write b1 R1: 1 C5 1/4; 2 D5 1/12; 2+1/12 E5 1/12; 2+1/6 F5 1/12",
             "tuplet 3:2 R1/b1.2 b1.2+1/6")
    padded = edit(s, "meter b1 3/4 --pad-bars")
    assert padded.quarters(padded.parts[0].tuplets[0].end) == 2
