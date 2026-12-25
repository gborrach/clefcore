"""Tuplets that the lengths alone do not say, and the rests that complete one."""
from fractions import Fraction

import pytest

from clefcore.editing.cleftext import show, show_marks
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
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


def _tuplet_file(path, notes, actual, normal, brackets, meter):
    """A MusicXML file of one bar: notes as (type, dots, quarters), brackets as {index: "start" or "stop"}."""
    body = ""
    for i, (kind, dots, length) in enumerate(notes):
        mark = f'<notations><tuplet type="{brackets[i]}"/></notations>' if i in brackets else ""
        body += (f"<note><pitch><step>{'CDEFGAB'[i % 7]}</step><octave>5</octave></pitch><duration>{length * 840}</duration><voice>1</voice>"
                 f"<type>{kind}</type>{'<dot/>' * dots}<time-modification><actual-notes>{actual}</actual-notes>"
                 f"<normal-notes>{normal}</normal-notes></time-modification>{mark}</note>")
    path.write_text('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Violin</part-name></score-part></part-list>'
                    '<part id="P1"><measure number="1"><attributes><divisions>840</divisions><time>'
                    f"<beats>{meter[0]}</beats><beat-type>{meter[1]}</beat-type></time></attributes>{body}</measure></part></score-partwise>",
                    encoding="utf-8")


DOTTED = ("16th", 1, Fraction(3, 10))
TRIPLET = [("half", 0, Fraction(4, 3)), ("eighth", 0, Fraction(1, 3)), ("half", 0, Fraction(4, 3))]


@pytest.mark.parametrize("notes, ratio, brackets, meter, lengths", [
    ([DOTTED] * 5, (5, 4), {0: "start", 4: "stop"}, (3, 8), [Fraction(3, 2)]),
    ([DOTTED] * 5, (5, 4), {}, (3, 8), [Fraction(3, 2)]),
    ([DOTTED] * 10, (5, 4), {0: "start", 9: "stop"}, (3, 4), [3]),
    ([DOTTED] * 10, (5, 4), {0: "start", 4: "stop", 5: "start", 9: "stop"}, (3, 4), [Fraction(3, 2)] * 2),
    ([("16th", 1, Fraction(3, 14))] * 7, (7, 4), {0: "start", 6: "stop"}, (3, 8), [Fraction(3, 2)]),
    (TRIPLET, (3, 2), {0: "start", 2: "stop"}, (3, 4), [3]),
    ([("16th", 0, Fraction(1, 5))] * 5, (5, 4), {0: "start", 4: "stop"}, (1, 4), []),       # told from the lengths alone
])
def test_a_tuplet_that_does_not_last_a_power_of_two_is_read_from_a_file(tmp_path, notes, ratio, brackets, meter, lengths):
    source, again = tmp_path / "source.musicxml", tmp_path / "again.musicxml"
    _tuplet_file(source, notes, *ratio, brackets, meter)
    score, report = read_musicxml(source)
    part = score.parts[0]
    assert [score.quarters(e.duration) for e in part.events] == [length for *_, length in notes]
    assert [(t.actual, t.normal, score.quarters(t.end - t.start)) for t in part.tuplets] == [(*ratio, length) for length in lengths]
    assert not report.altered and not errors(validate(score))
    again.write_text(to_musicxml(score), encoding="utf-8")
    copy, report = read_musicxml(again)
    assert not report.altered
    assert show(copy) == show(score)

