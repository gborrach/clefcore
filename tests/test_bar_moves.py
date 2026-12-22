"""What a part holds by position follows its bars when bars are added, removed or laid out again."""
from __future__ import annotations

from dataclasses import replace

import pytest

from clefcore.editing.edit import EditError, apply_batch
from clefcore.score.model import excerpt, new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate


def run(score, *commands):
    result = apply_batch(score, list(commands)).score
    assert not errors(validate(result))
    return result


def score(*signs, change="b3", bars=6):
    """A violin that takes the clarinet at a bar, with the given measure-repeat signs."""
    s = new_score(parse_meter("4/4"), parse_key("C"), bars, ("violin",))
    s = run(s, f"change instrument violin/{change} clarinet-bb")
    return s.with_part(replace(s.parts[0], repeats=signs))


def changes(s):
    return [(s.bars[s.bar_of(at)].number, name) for at, name in s.parts[0].changes]


@pytest.mark.parametrize("command, bar, signs", [
    ("insert bars 2 before b2", 5, ((5, 2),)),
    ("insert bars 2 after b3", 3, ((5, 2),)),
    ("insert bars 1 after b4", 3, ((3, 1), (5, 1))),          # new bars inside a sign are not part of it
    ("insert bars 1 at end", 3, ((3, 2),)),
    ("delete bars b1", 2, ((2, 2),)),
    ("delete bars b3", 3, ((2, 2),)),                          # the change still holds for the bars after it
    ("delete bars b2-b4", 2, ((1, 1),)),
    ("delete bars b4-b5", 3, ()),
    ("delete bars b6", 3, ((3, 2),)),
    ("add pickup 1/4", 3, ((4, 2),)),
    ("meter b1 2/4", 3, ((3, 2),)),                            # empty bars keep their numbers in a new meter
])
def test_instrument_changes_and_measure_repeats_follow_their_bars(command, bar, signs):
    s = run(score((3, 2)), command)
    assert changes(s) == [(bar, "clarinet-bb")]
    assert s.parts[0].repeats == signs


def test_a_change_at_the_first_bar_covers_a_new_pickup():
    assert changes(run(score(change="b1"), "add pickup 1/4")) == [(0, "clarinet-bb")]


def test_deleting_the_last_bars_drops_the_change_in_them():
    assert changes(run(score(change="b5"), "delete bars b5-b6")) == []


def test_padded_bars_keep_the_change_on_its_bar():
    assert changes(run(score((3, 2)), "meter b1 5/4 --pad-bars")) == [(3, "clarinet-bb")]


def test_a_new_meter_lays_out_written_bars_with_their_change_and_signs():
    s = run(score((3, 2)), "write b1 | 11: 1 C5 1", "meter b1 2/4")
    assert changes(s) == [(5, "clarinet-bb")]
    assert s.parts[0].repeats == ((6, 4),)


def test_a_new_meter_keeps_a_clef_change_on_its_bar():
    s = run(score(), "clef b3 alto", "clef b4.4 bass", "meter b1 3/4")
    assert [(s.bars[s.bar_of(at)].number, at, clef) for at, _, clef in s.parts[0].clefs[1:]] \
        == [(3, s.bars[2].start, "alto"), (5, s.bars[4].start, "bass")]


def test_a_new_meter_cannot_put_a_change_inside_a_bar():
    with pytest.raises(EditError, match="the instrument change of b2 would fall inside a bar of 6/4"):
        apply_batch(score(change="b2"), ["write b1 | 11: 1 C5 1", "meter b1 6/4"])


def test_a_sign_that_no_longer_covers_whole_bars_goes():
    s = run(score((1, 1), (4, 2), change="b5"), "write b1 | 11: 1 C5 1", "meter b1 8/4")
    assert s.parts[0].repeats == ((2, 1),)


def test_movements_follow_a_new_meter_before_them():
    s = run(new_score(parse_meter("4/4"), parse_key("C"), 6, ("violin",)), "meter b4 3/4", 'movement b4 "Finale"')
    s = run(s, "write b1 | 11: 1 C5 1", "meter b1 2/4")
    assert [(s.bars[m.first].number, m.title) for m in s.movements] == [(7, "Finale")]


def test_an_excerpt_starts_with_the_instrument_in_effect():
    s = run(score(change="b2"), "change instrument violin/b5 violin")
    assert changes(excerpt(s, 3, 6)) == [(3, "clarinet-bb"), (5, "violin")]
    assert changes(excerpt(s, 1, 1)) == [] and changes(excerpt(s, 2, 4)) == [(2, "clarinet-bb")]
