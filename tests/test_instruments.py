"""Instruments that are added, moved, renamed and removed, their groups and their ranges."""
import pytest

from clefcore.editing.cleftext import show
from clefcore.editing.edit import EditError, apply_batch
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate

from helpers import edited, empty, melody


def test_instrument_commands():
    s = melody(parts=("violin", "flute"))
    s = edited(s, "change instrument violin clarinet-bb")
    assert show(s, 1, 1, part="violin") == "b1 | violin.11: 1 D5 1/4; 2 E5 1/4; 3 F#5 1/2"   # sounds the same
    s = edited(s, "move instrument flute before violin", 'duplicate instrument flute --name "Flute 2"',
               'rename instrument violin "Clarinet in Bb"', "add instrument cello", "remove instrument cello")
    assert [p.id for p in s.parts][0] == "flute" and len(s.parts) == 3 and s.parts[1].name == "Flute 2"


def test_groups_follow_the_instruments_that_move_or_go():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("flute", "violin", "cello", "piano"))
    s = edited(s, 'group violin cello bracket "S"')
    m = edited(s, "move instrument cello before violin")
    assert (m.groups[0].first, m.groups[0].last) == ("cello", "violin")
    with pytest.raises(EditError, match="group"):
        apply_batch(s, ["move instrument flute after violin"])
    r = edited(s, "remove instrument violin")
    assert (r.groups[0].first, r.groups[0].last) == ("cello", "cello")


def test_an_instrument_needs_a_name():
    with pytest.raises(EditError):
        apply_batch(empty(bars=1), ['rename instrument violin ""'])


def test_parts_and_transposing_instruments():
    s = edited(empty(bars=2, parts=("piano",)), "add instrument clarinet-bb --id cl", "write b1 | cl.11: 1 D5 1")
    assert [p.id for p in s.parts] == ["piano", "cl"]
    assert "cl.11: 1 D5 1" in show(s, 1, 1)
    with pytest.raises(EditError):
        apply_batch(s, ["write b1 | R1: 1 C4 1"])  # ambiguous: two parts, no prefix


def test_range_warning_is_not_an_error_and_names_the_range():
    s = edited(empty(bars=2, parts=("flute",)), "write b1 | 11: 1 C3 1")
    issues = validate(s)
    assert not errors(issues)
    msg = next(i.message for i in issues if "practical range" in i.message)
    assert msg == "C3 is outside the practical range of Flute (C4-C7)"   # the instrument's actual range


def test_range_warning_uses_the_in_effect_transposition():
    # a B-flat clarinet sounds a whole step down: written D#3 sounds as 49, below its range of 50
    s = edited(empty(bars=2, parts=("clarinet-bb",)), "write b1 | 11: 1 D#3 1")
    assert [i.message for i in validate(s) if "practical range" in i.message] == \
        ["D#3 is outside the practical range of Clarinet in B♭ (D3-G6)"]


def test_a_catch_all_instrument_never_warns_about_range():
    s = edited(empty(bars=2, parts=("staff",)), "write b1 | 11: 1 C1 1")
    assert not [i for i in validate(s) if "practical range" in i.message]
