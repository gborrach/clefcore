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

from helpers import empty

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
    return empty(bars=1, parts=("flute",))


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


# ---- a file where every note is in an inner tuplet -------------------------------------------

def triplets(outer: str = "", inner: str = "", groups: int = 3, tail: str = "") -> str:
    """A bar of 3/4 whose first quarter has groups of three 16ths, a bracket over all of them and one over each group."""
    notes = ""
    for k in range(3 * groups):
        marks = ((f'<tuplet type="start" number="1">{outer}</tuplet>' if k == 0 else "")
                 + (f'<tuplet type="start" number="2">{inner}</tuplet>' if k % 3 == 0 else "")
                 + ('<tuplet type="stop" number="2"/>' if k % 3 == 2 else "") + ('<tuplet type="stop" number="1"/>' if k == 3 * groups - 1 else ""))
        notes += ("<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>16th</type>"
                  "<time-modification><actual-notes>9</actual-notes><normal-notes>4</normal-notes></time-modification>"
                  + (f"<notations>{marks}</notations>" if marks else "") + "</note>")
    return score_of(notes + (tail or REST))


REST = "<note><rest/><duration>72</duration><voice>1</voice><type>half</type></note>"
RATIO = "<tuplet-actual><tuplet-number>3</tuplet-number></tuplet-actual><tuplet-normal><tuplet-number>2</tuplet-number></tuplet-normal>"


def score_of(notes: str) -> str:
    return ('<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Violin</part-name></score-part></part-list>'
            '<part id="P1"><measure number="1"><attributes><divisions>36</divisions><time><beats>3</beats><beat-type>4</beat-type></time></attributes>'
            + notes + "</measure></part></score-partwise>")


def read(tmp_path, xml: str):
    path = tmp_path / "in.musicxml"
    path.write_text(xml, encoding="utf-8")
    return read_musicxml(path)


def tuplets_of(s) -> list:
    return sorted((s.quarters(t.start), s.quarters(t.end), t.actual, t.normal) for t in s.parts[0].tuplets)


NINE = [(0, Q(1, 3), 3, 2), (0, 1, 3, 2), (Q(1, 3), Q(2, 3), 3, 2), (Q(2, 3), 1, 3, 2)]


@pytest.mark.parametrize("outer, inner", [("", ""), (RATIO, ""), ("", RATIO), (RATIO, RATIO)], ids=["no ratio", "outer", "inner", "both"])
def test_three_triplets_that_fill_a_triplet(tmp_path, outer, inner):
    s, report = read(tmp_path, triplets(outer, inner))
    assert report.lossless and not errors(validate(s))
    assert tuplets_of(s) == NINE
    xml = to_musicxml(s)
    assert xml.count("<actual-notes>9</actual-notes><normal-notes>4</normal-notes>") == 9
    assert xml.count('<tuplet type="start" number="1"') == 1 and xml.count('<tuplet type="start" number="2"') == 3
    again, report = read(tmp_path, xml)
    assert report.lossless and tuplets_of(again) == NINE and show(again) == show(s)


@pytest.mark.parametrize("ratio", ["", RATIO], ids=["no ratio", "both"])
def test_a_wrong_bracket_does_not_take_the_others_with_it(tmp_path, ratio):
    """After the nine 16ths, two brackets over plain quarters that no ratio explains."""
    def quarter(marks):
        return ("<note><pitch><step>D</step><octave>5</octave></pitch><duration>36</duration><voice>1</voice><type>quarter</type>"
                f"<notations>{marks}</notations></note>")
    wrong = (quarter(f'<tuplet type="start" number="1">{RATIO}</tuplet><tuplet type="start" number="2">{RATIO}</tuplet><tuplet type="stop" number="2"/>')
             + quarter('<tuplet type="stop" number="1"/>'))
    s, _ = read(tmp_path, triplets(ratio, ratio, tail=wrong))
    assert tuplets_of(s) == NINE and not errors(validate(s))


def bare(groups, actual: int, normal: int) -> str:
    """Notes under brackets without ratios: (type, number of notes, ticks of each note) of each inner bracket."""
    out, k, total = "", 0, sum(n for _, n, _ in groups)
    for kind, count, ticks in groups:
        for j in range(count):
            marks = (('<tuplet type="start" number="1"/>' if k == 0 else "") + ('<tuplet type="start" number="2"/>' if j == 0 else "")
                     + ('<tuplet type="stop" number="2"/>' if j == count - 1 else "") + ('<tuplet type="stop" number="1"/>' if k == total - 1 else ""))
            out += ("<note><pitch><step>C</step><octave>5</octave></pitch>" f"<duration>{ticks}</duration><voice>1</voice><type>{kind}</type>"
                    f"<time-modification><actual-notes>{actual}</actual-notes><normal-notes>{normal}</normal-notes></time-modification>"
                    + (f"<notations>{marks}</notations>" if marks else "") + "</note>")
            k += 1
    return out


@pytest.mark.parametrize("groups, actual, normal, spans", [
    ([("16th", 3, 4), ("eighth", 3, 8)], 9, 4, [(0, Q(1, 3), 3, 2), (0, 1, 3, 2), (Q(1, 3), 1, 3, 2)]),       # an inner tuplet twice as long
    ([("eighth", 3, 8), ("16th", 3, 4)], 9, 4, [(0, Q(2, 3), 3, 2), (0, 1, 3, 2), (Q(2, 3), 1, 3, 2)]),
], ids=["short first", "long first"])
def test_inner_tuplets_of_different_lengths_without_ratios(tmp_path, groups, actual, normal, spans):
    s, report = read(tmp_path, score_of(bare(groups, actual, normal) + REST))
    assert report.lossless and not errors(validate(s)) and tuplets_of(s) == spans


def test_triplets_that_fill_a_quintuplet_without_ratios(tmp_path):
    """Five groups of three 32nds in a quarter: 15:8 is 3:2 in 5:4, as the length of a group says."""
    xml = score_of(bare([("32nd", 3, 4)] * 5, 15, 8) + "<note><rest/><duration>120</duration><voice>1</voice><type>half</type></note>").replace(
        "<divisions>36<", "<divisions>60<")
    s, report = read(tmp_path, xml)
    assert report.lossless and not errors(validate(s))
    assert tuplets_of(s) == sorted([(0, 1, 5, 4)] + [(Q(k, 5), Q(k + 1, 5), 3, 2) for k in range(5)])


def test_brackets_that_the_notes_contradict_break_nothing(tmp_path):
    """Brackets of 3:2 in 3:2 on notes that say 9:5: the notes keep their number, and nothing breaks."""
    s, _ = read(tmp_path, triplets(RATIO, RATIO).replace("<actual-notes>9</actual-notes><normal-notes>4<", "<actual-notes>9</actual-notes><normal-notes>5<"))
    assert not errors(validate(s)) and len([e for e in s.parts[0].events if e.heads]) == 9


@pytest.mark.parametrize("second", ["same notes", "crossing"])
def test_brackets_that_cannot_nest_do_not_take_the_others_with_them(tmp_path, second):
    """After the nine 16ths, two brackets of 3:2 over the same three quarters of a triplet, or one that starts in the other."""
    def quarter(marks):
        return ("<note><pitch><step>D</step><octave>5</octave></pitch><duration>24</duration><voice>1</voice><type>quarter</type><time-modification><actual-notes>3"
                "</actual-notes><normal-notes>2</normal-notes></time-modification>" + (f"<notations>{marks}</notations>" if marks else "") + "</note>")
    a, b = '<tuplet type="start" number="1"/>', '<tuplet type="start" number="2"/>'
    first, middle = (a + b, "") if second == "same notes" else (a, b)
    wrong = quarter(first) + quarter(middle) + quarter('<tuplet type="stop" number="1"/><tuplet type="stop" number="2"/>')
    s, _ = read(tmp_path, triplets(tail=wrong))
    assert not errors(validate(s)) and set(NINE) <= set(tuplets_of(s))
    assert [s.quarters(e.duration) for e in s.parts[0].events][-3:] == [Q(2, 3)] * 3
