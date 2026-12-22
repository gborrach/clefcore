"""Tuplets nested to any depth: the `tuplet` command, validation, pruning, `show --marks`,
and MusicXML in both directions."""
from __future__ import annotations

from fractions import Fraction as Q

import pytest

from clefcore.editing.cleftext import show, show_marks
from clefcore.editing.edit import EditError, apply_batch
from clefcore.score.model import new_score
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate

# Finale's test bar: an eighth triplet whose last two eighths hold a triplet, a quarter, then a
# triplet whose first two eighths hold a triplet, and a quarter
BAR = ("write b1 | 11: 1 E5 1/12; 1+1/12 D5 1/18; 1+5/36 C5 1/18; 1+7/36 B4 1/18; 2 C5 1/4; "
       "3 D5 1/18; 3+1/18 C5 1/18; 3+1/9 B4 1/18; 3+1/6 A4 1/12; 4 G4 1/4")
TUPLETS = ["tuplet 3:2 b1.1 b1.1+7/36 3:2 b1.1+1/12 b1.1+7/36",
           "tuplet 3:2 b1.3 b1.3+1/6 3:2 b1.3 b1.3+1/9"]
# the same bar with a third tuplet nested inside the first region's inner one
DEEP = ["tuplet 3:2 b1.1 b1.1+7/36 3:2 b1.1+1/12 b1.1+7/36 3:2 b1.1+5/36 b1.1+7/36",
        "tuplet 3:2 b1.3 b1.3+1/6 3:2 b1.3 b1.3+1/9"]


def flute():
    return new_score(parse_meter("4/4"), parse_key("C"), 1, ("flute",))


def nested():
    return apply_batch(flute(), [BAR] + TUPLETS).score


def test_the_tuplet_command_nests_one_level():
    s = nested()
    assert not errors(validate(s))
    assert sorted((s.quarters(t.start), s.quarters(t.end), t.actual, t.normal) for t in s.parts[0].tuplets) == [
        (0, 1, 3, 2), (Q(1, 3), 1, 3, 2), (2, Q(8, 3), 3, 2), (2, 3, 3, 2)]
    marks = show_marks(s).splitlines()
    assert marks == ["tuplet 3:2 11/b1.1 b1.1+7/36 3:2 b1.1+1/12 b1.1+7/36",
                     "tuplet 3:2 11/b1.3 b1.3+1/6 3:2 b1.3 b1.3+1/9"]
    again = apply_batch(flute(), ["write " + line for line in show(s).splitlines()] + marks).score
    assert show(again) == show(s) and show_marks(again) == show_marks(s)


def test_the_tuplet_command_nests_three_levels_deep():
    s = apply_batch(flute(), [BAR] + DEEP).score
    assert not errors(validate(s))
    # the first region holds a 3:2 inside a 3:2 inside a 3:2; the second region one level
    assert sorted((s.quarters(t.start), s.quarters(t.end), t.actual, t.normal) for t in s.parts[0].tuplets) == [
        (0, 1, 3, 2), (Q(1, 3), 1, 3, 2), (Q(5, 9), 1, 3, 2), (2, Q(8, 3), 3, 2), (2, 3, 3, 2)]
    marks = show_marks(s).splitlines()
    assert marks == ["tuplet 3:2 11/b1.1 b1.1+7/36 3:2 b1.1+1/12 b1.1+7/36 3:2 b1.1+5/36 b1.1+7/36",
                     "tuplet 3:2 11/b1.3 b1.3+1/6 3:2 b1.3 b1.3+1/9"]
    again = apply_batch(flute(), ["write " + line for line in show(s).splitlines()] + marks).score
    assert show(again) == show(s) and show_marks(again) == show_marks(s)


def test_a_three_level_bar_round_trips_through_musicxml(tmp_path):
    s = apply_batch(flute(), [BAR] + DEEP).score
    xml = to_musicxml(s)
    # the three brackets are numbered 1, 2, 3; the innermost notes carry the product 3*3*3 : 2*2*2
    assert xml.count('<tuplet type="start" number="3" bracket="yes">') == 1
    assert xml.count("<actual-notes>27</actual-notes><normal-notes>8</normal-notes>") == 2
    path = tmp_path / "deep.musicxml"
    path.write_text(xml, encoding="utf-8")
    again, report = read_musicxml(path)
    assert report.lossless and show(again) == show(s) and show_marks(again) == show_marks(s)


def test_without_its_inner_tuplet_a_nested_bar_is_refused():
    with pytest.raises(EditError, match="does not fit a 3:2 tuplet"):
        apply_batch(flute(), [BAR, "tuplet 3:2 b1.1 b1.1+7/36"])
    with pytest.raises(EditError, match="incomplete"):
        apply_batch(flute(), [BAR])


@pytest.mark.parametrize("command, message", [
    ("tuplet 3:2 b1.1 b1.1+7/36 3:2 b1.1 b1.1+7/36", "cover the same notes"),
    ("tuplet 3:2 b1.1 b1.1+7/36 3:2 b1.3 b1.3+1/9", "inside the first tuplet"),
    # the second and third tuplets both lie inside the first but cut across each other
    ("tuplet 3:2 b1.1 b1.1+7/36 3:2 b1.1+1/12 b1.1+5/36 3:2 b1.1+5/36 b1.1+7/36", "overlap"),
])
def test_bad_nesting_is_refused(command, message):
    with pytest.raises(EditError, match=message):
        apply_batch(flute(), [BAR, command])


def test_rewriting_the_inner_notes_drops_both_tuplets():
    s = apply_batch(nested(), ["write b1 | 11: 1 C5 1/4; 2 C5 1/4; 3 C5 1/4; 4 C5 1/4"]).score
    assert not s.parts[0].tuplets and not errors(validate(s))


def test_a_nested_bar_round_trips_through_musicxml(tmp_path):
    s = nested()
    xml = to_musicxml(s)
    # the inner notes carry the product of the ratios; each bracket says its own ratio
    assert xml.count("<actual-notes>9</actual-notes><normal-notes>4</normal-notes>") == 6
    assert xml.count('<tuplet type="start" number="2" bracket="yes">') == 2
    path = tmp_path / "n.musicxml"
    path.write_text(xml, encoding="utf-8")
    again, report = read_musicxml(path)
    assert report.lossless and show(again) == show(s) and show_marks(again) == show_marks(s)


def test_finale_numbering_is_read_by_time_not_by_number(tmp_path):
    # Finale may number the inner bracket 1 and the outer 2: 5:4 sixteenths inside a 3:2 of eighths
    def n(step, type_, actual, normal, tuplets=""):
        dur = {"16th": 8, "eighth": 20}[type_]
        return (f"<note><pitch><step>{step}</step><octave>5</octave></pitch><duration>{dur}</duration>"
                f"<voice>1</voice><type>{type_}</type><time-modification><actual-notes>{actual}</actual-notes>"
                f"<normal-notes>{normal}</normal-notes></time-modification>"
                + (f"<notations>{tuplets}</notations>" if tuplets else "") + "</note>")
    start = lambda num, a, ta, b, tb: (  # noqa: E731
        f'<tuplet type="start" number="{num}"><tuplet-actual><tuplet-number>{a}</tuplet-number>'
        f"<tuplet-type>{ta}</tuplet-type></tuplet-actual><tuplet-normal><tuplet-number>{b}</tuplet-number>"
        f"<tuplet-type>{tb}</tuplet-type></tuplet-normal></tuplet>")
    notes = (n("E", "16th", 15, 8, start(1, 5, "16th", 4, "16th") + start(2, 3, "eighth", 2, "eighth"))
             + n("D", "16th", 15, 8) + n("C", "16th", 15, 8) + n("B", "16th", 15, 8)
             + n("A", "16th", 15, 8, '<tuplet type="stop" number="1"/>')
             + n("G", "eighth", 3, 2, '<tuplet type="stop" number="2"/>'))
    rest = '<note><rest/><duration>180</duration><voice>1</voice><type>half</type><dot/></note>'
    xml = ('<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Flute'
           '</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>60'
           '</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>'
           + notes + rest + "</measure></part></score-partwise>")
    path = tmp_path / "finale.musicxml"
    path.write_text(xml, encoding="utf-8")
    s, report = read_musicxml(path)
    assert not errors(validate(s)) and report.lossless
    assert sorted((s.quarters(t.start), s.quarters(t.end), t.actual, t.normal) for t in s.parts[0].tuplets) == [
        (0, Q(2, 3), 5, 4), (0, 1, 3, 2)]


def test_augment_refuses_to_carry_a_tuplet_across_a_bar_line():
    # review of 5824dcc: the explicit tuplet was dropped silently
    import pytest
    from clefcore.editing.edit import EditError, apply_batch
    from clefcore.score.model import new_score
    from clefcore.score.pitch import parse_key, parse_meter
    s = new_score(parse_meter("4/4"), parse_key("C"), 4, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1/4; 2 D5 1/6; 2+1/6 E5 1/9; 2+5/18 F5 1/9; 2+7/18 G5 1/9; 4 A5 1/4",
                        "tuplet 3:2 b1.2 b1.2+7/18 3:2 b1.2+1/6 b1.2+7/18"]).score
    with pytest.raises(EditError, match="across the bar line"):
        apply_batch(s, ["augment b1"])
    assert apply_batch(s, ["diminish b1"]).score.parts[0].tuplets
