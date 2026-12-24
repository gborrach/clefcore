"""Tuplets that the lengths alone do not say, and the rests that complete one."""
import pytest

from clefcore.editing.cleftext import show, show_marks
from clefcore.score.validate import errors, validate
from clefcore.editing.edit import EditError, apply_batch
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter

from helpers import edited, empty


def test_rests_complete_an_offbeat_tuplet():
    s = edited(empty(bars=2, parts=("piano",)), "append R1: C5 1/2; E5 1/8; G5 1/12")
    assert show(s, 1, 1).startswith("b1 | R1: 1 C5 1/2; 3 E5 1/8; 3+1/8 G5 1/12; 3+5/24 r 1/24; 4 r 1/4")
    assert not errors(validate(s))


def test_explicit_duplet_in_six_eight():
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.editing.cleftext import show_marks
    s = new_score(parse_meter("6/8"), parse_key("C"), 2, ("flute",))
    r = apply_batch(s, ["write b1 | 11: 1 C5 3/16; 2+1/16 D5 3/16; 4 E5 3/8",
                        "tuplet 2:3 b1.1 b1.2+1/16"])
    assert not errors(validate(r.score))
    marks = show_marks(r.score)
    assert "tuplet 2:3 11/b1.1 b1.2+1/16" in marks or "tuplet 2:3 b1.1 b1.2+1/16" in marks
    xml = to_musicxml(r.score)
    assert "<actual-notes>2</actual-notes><normal-notes>3</normal-notes>" in xml.replace("\n", "").replace(" ", "")
    assert xml.count("<type>eighth</type>") >= 2 and "<dot/>" not in xml.split("<measure")[2].split("D")[0][-400:]
    # rewriting the bar drops the tuplet; a wrong length is refused
    again = apply_batch(r.score, ["write b1 | 11: 1 C5 3/8; 4 E5 3/8"]).score
    assert again.parts[0].tuplets == ()
    with pytest.raises(EditError):
        apply_batch(s, ["write b1 | 11: 1 C5 1/8; 2 D5 1/8; 3 E5 1/8; 4 F5 3/8", "tuplet 5:4 b1.1 b1.2"])
