"""Bars written from ABC."""
import pytest

from clefcore.editing.edit import apply_batch
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter

from helpers import score_of


def test_bars_are_written_from_abc():
    from clefcore.editing.cleftext import show
    pytest.importorskip("music21")
    s = score_of('write b1-b2 abc: "B2 d2 g2 | f4 d2"', meter="3/4", key="G", bars=2, parts=("flute",))
    assert show(s) == "b1 | 11: 1 B4 1/4; 2 D5 1/4; 3 G5 1/4\nb2 | 11: 1 F#5 1/2; 3 D5 1/4"


def test_abc_shorter_than_its_range_is_refused():
    pytest.importorskip("music21")
    from clefcore.editing.edit import EditError
    s = new_score(parse_meter("3/4"), parse_key("G"), 3, ("flute",))
    with pytest.raises(EditError):
        apply_batch(s, ['write b1-b3 abc: "B2 d2 g2 | f4 d2"'])
