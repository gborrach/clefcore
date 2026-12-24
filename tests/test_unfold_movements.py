"""D.C., Fine and `unfold` in a score of several movements, and what a part keeps when it is unfolded."""
import pytest

from clefcore.editing.edit import apply_batch
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.unfold import playing_order, unfold


def score(*commands, bars=8, parts=("violin",)):
    return apply_batch(new_score(parse_meter("4/4"), parse_key("C"), bars, parts), list(commands)).score


FINALE = ['movement b1 "Minuet"', 'movement b7 "Finale"']


@pytest.mark.parametrize("commands, bars", [
    ([*FINALE, "jump b2 fine", "jump b6 dc-al-fine"], "1 2 3 4 5 6 1 2 7 8"),
    ([*FINALE, "jump b2 fine", "jump b6 dc"], "1 2 3 4 5 6 1 2 7 8"),
    ([*FINALE, "jump b3 segno", "jump b4 fine", "jump b6 ds-al-fine"], "1 2 3 4 5 6 3 4 7 8"),
    ([*FINALE, 'movement b4 "Trio"', "jump b2 fine", "jump b6 dc-al-fine"], "1 2 3 4 5 6 1 2 7 8"),       # the trio goes back to the minuet
    (['movement b3 "Second"', "jump b4 fine", "jump b6 dc-al-fine"], "1 2 3 4 5 6 3 4"),
    (['movement b3 "Second"', "jump b1 fine", "jump b4 fine", "jump b6 dc-al-fine"], "1 2 3 4 5 6 3 4"),
    ([*FINALE, "jump b2 tocoda", "jump b4 dc-al-coda", "jump b5 coda"], "1 2 3 4 1 2 5 6 7 8"),
    ([*FINALE, "jump b2 fine", "jump b6 dc-al-fine", "repeat b7-b8"], "1 2 3 4 5 6 1 2 7 8 7 8"),
    ([*FINALE, "jump b6 dc", "jump b8 fine"], "1 2 3 4 5 6 1 2 3 4 5 6 7 8"),                    # that Fine is of the finale
    (["jump b2 fine", "jump b6 dc-al-fine"], "1 2 3 4 5 6 1 2"),
])
def test_order_of_the_bars(commands, bars):
    assert [k + 1 for k in playing_order(score(*commands))] == [int(x) for x in bars.split()]


def test_the_finale_keeps_its_notes_and_heading():
    out, _ = unfold(score("write b7 | 11: 1 G5 1", *FINALE, "jump b2 fine", "jump b6 dc-al-fine"))
    assert [(m.first, m.title) for m in out.movements] == [(0, "Minuet"), (8, "Finale")]
    assert [out.bar_of(e.onset) for e in out.parts[0].events if e.heads] == [8]


def test_a_part_keeps_its_own_settings():
    before = score("write b1 | drums.11: 1 snare 1", "kit drums snare E5 x", "staff-lines drums 3", "key b1 B", "written-key clarinet Db",
                   "repeat b1-b1", bars=2, parts=("drums", "clarinet-bb"))
    after, _ = unfold(before)
    assert len(after.bars) == 3
    for old, new in zip(before.parts, after.parts):
        assert (new.kit, new.lines, new.written_keys) == (old.kit, old.lines, old.written_keys)
    assert before.parts[0].kit and before.parts[0].lines == 3 and before.parts[1].written_keys
