"""Notes that stay in their voice and are drawn on the other staff of a piano."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from clefcore.editing.cleftext import show_settings
from clefcore.editing.edit import EditError, apply_batch
from clefcore.formats.midi import to_midi
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.review.describe import describe
from clefcore.review.views import views
from clefcore.score.look import chosen
from clefcore.score.model import from_dict, new_score, to_dict
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate

MUSIC = ["write b1 | L1: 1 C3 1/8; 1+1/8 G3 1/8; 2 E4 1/8; 2+1/8 G4 1/8; 3 C3 1/2 | R1: 1 C5 1", "write b2 | L1: 1 C3 1 | R1: 1 C5 1"]


def piano(*commands, bars=2):
    return apply_batch(new_score(parse_meter("4/4"), parse_key("C"), bars, ("piano",)), [*MUSIC, *commands]).score


def back(score, tmp_path):
    path = tmp_path / "a.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    again, report = read_musicxml(path)
    assert not errors(validate(again)) and report.lossless
    return again


def rows(score):
    return [(e.staff, e.voice, score.quarters(e.onset), "+".join(h.pitch.name for h in e.heads), bool(chosen(e.look, "cross-staff")))
            for e in score.parts[0].events if e.heads]


def crossed(score):
    return [x[3] for x in rows(score) if x[4]]


def test_a_note_is_drawn_on_the_other_staff_and_keeps_its_voice(tmp_path):
    score = piano("cross-staff L/b1.2 yes", "cross-staff L/b1.2+1/8 yes")
    assert crossed(score) == ["E4", "G4"] and all(x[0] == 2 for x in rows(score) if x[4])
    drawn = [(n.findtext("voice"), n.findtext("staff"), n.findtext("beam") or "") for n in ET.fromstring(to_musicxml(score)).iter("note")
             if n.findtext("voice") == "5"][:5]
    assert [x[:2] for x in drawn] == [("5", "2"), ("5", "2"), ("5", "1"), ("5", "1"), ("5", "2")]
    assert rows(back(score, tmp_path)) == rows(score) and to_midi(score) == to_midi(piano())
    assert from_dict(to_dict(score)) == score and "cross-staff L/b1.2 yes" in show_settings(score).replace("L1/", "L/").replace("piano.", "")
    assert not crossed(apply_batch(score, ["cross-staff L/b1 auto"]).score) and "drawn on the other staff" in describe(score)


def test_the_view_says_where_a_note_is_drawn():
    notes = {n["pitch"]: n for n in views(piano("cross-staff L/b1.2 yes"), ("graphics",))["graphics"]["parts"][0]["notes"] if n["bar"] == 1}
    assert notes["E4"]["staff"] == 2 and notes["E4"]["drawn_on_staff"] == 1 and "drawn_on_staff" not in notes["G4"]
    usual = {n["pitch"]: n for n in views(piano(), ("graphics",))["graphics"]["parts"][0]["notes"] if n["bar"] == 1}
    assert notes["E4"]["staff_position"] != usual["E4"]["staff_position"]


def test_a_range_names_the_staff():
    assert crossed(piano("cross-staff L/b1 yes")) == ["C3", "G3", "E4", "G4", "C3"]


@pytest.mark.parametrize("command, words", [
    ("cross-staff b1 yes", "name the staff"), ("cross-staff L/b1.1 no", "cross-staff ADDRESS"), ("cross-staff L/b1.1", "cross-staff ADDRESS")])
def test_refusals(command, words):
    with pytest.raises(EditError, match=words):
        piano(command)
    with pytest.raises(EditError, match="one staff"):
        apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 1, ("flute",)), ["write b1 | 11: 1 C5 1", "cross-staff b1.1 yes"])


def test_an_accidental_is_shown_again_on_the_other_staff(tmp_path):
    score = piano("write b2 | L1: 1 F#4 1/2; 3 F#4 1/2", "cross-staff L/b2.3 yes")
    signs = [n.findtext("accidental") for n in ET.fromstring(to_musicxml(score)).iter("note") if n.findtext("pitch/step") == "F"]
    assert signs == ["sharp", "sharp"] and not any(h.courtesy for e in back(score, tmp_path).parts[0].events for h in e.heads)


def test_a_stem_of_such_a_note_stays(tmp_path):
    score = piano("cross-staff L/b1.2 yes", "stem L/b1.2 down")
    assert [chosen(e.look, "stem") for e in back(score, tmp_path).parts[0].events if e.heads and e.heads[0].pitch.name == "E4"] == ["down"]


# ---- files ---------------------------------------------------------------------------------------

def note(step, duration, voice, staff, octave=4, more="", chord=False):
    return (f"<note>{'<chord/>' if chord else ''}<pitch><step>{step}</step><octave>{octave}</octave></pitch><duration>{duration}</duration>"
            f"<voice>{voice}</voice><staff>{staff}</staff>{more}</note>")


BACK = "<backup><duration>4</duration></backup>"


def read(tmp_path, *bars):
    first = ("<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><staves>2</staves>"
             "<clef number='1'><sign>G</sign><line>2</line></clef><clef number='2'><sign>F</sign><line>4</line></clef></attributes>")
    path = tmp_path / "f.musicxml"
    path.write_text("<score-partwise><part-list><score-part id='P1'><part-name>Piano</part-name></score-part></part-list><part id='P1'>"
                    + "".join(f"<measure number='{i + 1}'>{first if not i else ''}{b}</measure>" for i, b in enumerate(bars))
                    + "</part></score-partwise>", encoding="utf-8")
    score, report = read_musicxml(path)
    assert not errors(validate(score))
    assert rows(back(score, tmp_path)) == rows(score)
    return score, report


def test_a_voice_that_goes_to_the_other_staff_stays_one(tmp_path):
    score, report = read(tmp_path, note("C", 4, 1, 1, 5) + BACK + note("C", 2, 5, 2, 3) + note("E", 2, 5, 1))
    assert rows(score) == [(1, 1, 0, "C5", False), (2, 1, 0, "C3", False), (2, 1, 2, "E4", True)]
    assert not any(e.is_rest for e in score.parts[0].events) and report.lossless


def test_a_whole_bar_on_the_other_staff(tmp_path):
    score, _ = read(tmp_path, note("C", 4, 1, 1, 5) + BACK + note("C", 2, 5, 2, 3) + note("E", 2, 5, 1),
                    note("C", 4, 1, 1, 5) + BACK + note("G", 4, 5, 1))
    assert crossed(score) == ["E4", "G4"] and {e.staff for e in score.parts[0].events if e.voice == 1 and e.onset >= 4} == {1, 2}


def test_one_number_for_a_voice_on_each_staff_is_two_voices(tmp_path):
    both = note("C", 4, 1, 1, 5) + BACK + note("C", 4, 1, 2, 3)
    score, _ = read(tmp_path, both, both, note("C", 2, 1, 1, 5) + note("C", 2, 1, 2, 3))
    assert not crossed(score)


def test_a_file_with_its_own_numbers(tmp_path):
    bar = note("C", 4, 1, 1, 5) + BACK + note("C", 4, 2, 2, 3)
    score, _ = read(tmp_path, bar, bar, note("C", 4, 1, 1, 5) + BACK + note("C", 2, 2, 2, 3) + note("E", 2, 2, 1))
    assert crossed(score) == ["E4"] and [x[:2] for x in rows(score) if x[4]] == [(2, 1)]


def test_a_chord_goes_as_a_whole(tmp_path):
    score, report = read(tmp_path, note("C", 4, 1, 1, 5) + BACK + note("C", 2, 5, 2, 3) + note("E", 2, 5, 1) + note("G", 2, 5, 1, chord=True))
    assert crossed(score) == ["E4+G4"] and report.lossless
    _, report = read(tmp_path, note("C", 4, 1, 1, 5) + BACK + note("C", 2, 5, 2, 3) + note("E", 2, 5, 2) + note("G", 2, 5, 1, chord=True))
    assert report.not_represented == {"chord across staves": [1]}


def test_a_command_takes_an_address_with_an_offset():
    score = piano("size L/b1.2+1/8 small")
    assert [e.heads[0].pitch.name for e in score.parts[0].events if e.look] == ["G4"]
