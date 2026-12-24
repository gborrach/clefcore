"""Words with a dashed line, one arpeggio over several voices, and the bracket that says not to roll."""
import re

import pytest

from clefcore.formats.musicxml import write_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.history.project import Project
from clefcore.interface import ops
from clefcore.interface.ops import ClefcoreError


@pytest.fixture
def path(tmp_path):
    out = str(tmp_path / "p.clef")
    ops.new(out, bars=3, parts="piano")
    ops.edit(out, ["write b1 | R1: 1 E4 1/4; 2 F4 1/4; 3 G4 1/4; 4 A4 1/4 | L1: 1 C3 1/1",
                   "write b2 | R1: 1 E4+G4+C5 1/1 | L1: 1 C3+G3 1/1", "dyn b1.1 p", "dyn b2.1 f"])
    return out


def spans(score):
    return [(s.kind, s.staff, float(score.quarters(s.start)), float(score.quarters(s.end)), s.text) for s in score.parts[0].spans]


def marks(score):
    return [next((m for m in e.marks if m.startswith("arpeggio")), "") for e in score.parts[0].events if len(e.heads) > 1]


def again(path, tmp_path, change=lambda text: text):
    file = tmp_path / "t.musicxml"
    write_musicxml(Project.open(path).score, file)
    file.write_text(change(file.read_text(encoding="utf-8")), encoding="utf-8")
    return file.read_text(encoding="utf-8"), *read_musicxml(file)


# ---- words with a dashed line -------------------------------------------------------------------

@pytest.mark.parametrize("command, kind, text", [
    ('cresc b1.1 b2.1 "poco cresc."', "cresc", "poco cresc."), ('dim b1.1 b2.1 "decresc."', "dim", "decresc."),
    ('rit b1.1 b2.1 "poco rit."', "rit", "poco rit."), ('rall b1.1 b2.1 "rall."', "rall", ""), ('accel b1.1 b2.1', "accel", ""),
    ('dashes b1.1 b2.1 "sul G"', "dashes", "sul G"), ("cresc b1.1 b2.1", "cresc", ""),
])
def test_words_and_their_line_come_back_from_musicxml(path, tmp_path, command, kind, text):
    ops.edit(path, [command])
    score = Project.open(path).score
    assert spans(score) == [(kind, 1, 0, 4, text)]
    xml, back, report = again(path, tmp_path)
    assert spans(back) == spans(score) and ("<dashes" in xml) == (command != "cresc b1.1 b2.1")
    assert "dashes" not in str(report.not_represented if hasattr(report, "not_represented") else report)


def test_a_crescendo_in_words_is_played_as_a_hairpin(path):
    def heard():
        return [n["velocity"] for n in ops.view(path, "playback", "b1")["playback"]["parts"][0]["notes"]]
    plain = heard()
    ops.edit(path, ['dashes b1.1 b2.1 "espress."'])
    assert heard() == plain
    ops.edit(path, ['cresc b1.1 b2.1 "cresc."'])
    worded = heard()
    ops.edit(path, ["remove cresc b1.1", "cresc b1.1 b2.1"])
    assert worded == heard() != plain


def test_the_words_have_a_font_and_a_side_but_no_other_line(path, tmp_path):
    ops.edit(path, ['cresc b1.1 b2.1 "cresc."', "font cresc b1.1 italic", "place cresc b1.1 above"])
    xml, back, _ = again(path, tmp_path)
    assert back.parts[0].spans[0].look == (("font", "italic"), ("placement", "above")) and 'font-style="italic"' in xml
    with pytest.raises(ClefcoreError, match="one kind of line only"):
        ops.edit(path, ["line cresc b1.1 dotted"])
    ops.edit(path, ["remove cresc b1.1", "cresc b1.1 b2.1"])
    with pytest.raises(ClefcoreError, match="has no words"):
        ops.edit(path, ["font cresc b1.1 italic"])
    with pytest.raises(ClefcoreError, match="WORDS"):
        ops.edit(path, ["dashes b1.1 b2.1"])


def test_other_words_are_the_same_line_with_another_text(path):
    ops.edit(path, ['rit b1.1 b2.1 "poco rit."'])
    assert ops.edit(path, ["remove rit b1.1", 'rit b1.1 b2.1 "molto rit."'])["changed"]
    assert 'rit R/b1.1 b2.1 "molto rit."' in str(ops.show_text(path, marks=True, long=True))


@pytest.mark.parametrize("change, kind, words", [
    (lambda t: re.sub(r'<direction[^>]*><direction-type><dashes type="stop".*?</direction>', "", t), "", ["cresc."]),
    (lambda t: t.replace('<words>cresc.</words></direction-type><direction-type>', '<words>cresc.</words></direction-type><staff>1</staff></direction><direction><direction-type>'), "cresc", []),
    (lambda t: t.replace("<words>cresc.</words>", "<words>animando e crescendo</words>"), "cresc", []),
    (lambda t: t.replace("<words>cresc.</words>", "<words>dimenticando</words>"), "dashes", []),
])
def test_what_files_do_with_dashes(path, tmp_path, change, kind, words):
    ops.edit(path, ['cresc b1.1 b2.1 "cresc."'])
    _, back, report = again(path, tmp_path, change)
    assert [s.kind for s in back.parts[0].spans] == ([kind] if kind else [])
    assert [d.value for d in back.parts[0].directions if d.kind == "text"] == words
    assert not words or "its words stay" in str(vars(report))


# ---- arpeggios ----------------------------------------------------------------------------------

@pytest.mark.parametrize("commands, there", [
    (["arpeggio b2.1 across"], ["arpeggio-across"] * 2), (["arpeggio b2.1 across down"], ["arpeggio-across-down"] * 2),
    (["arpeggio b2.1 bracket across"], ["arpeggio-bracket-across"] * 2), (["arpeggio R/b2.1 bracket"], ["arpeggio-bracket", ""]),
    (["arpeggio R/b2.1", "arpeggio L/b2.1 up"], ["arpeggio", "arpeggio-up"]), (["arpeggio L/b2.1"], ["", "arpeggio"]),
    (["arpeggio b2.1 across", "arpeggio R/b2.1 bracket", "arpeggio L/b2.1"], ["arpeggio-bracket", "arpeggio"]),
])
def test_one_sign_or_one_for_each_staff(path, tmp_path, commands, there):
    ops.edit(path, commands)
    assert marks(Project.open(path).score) == there
    xml, back, _ = again(path, tmp_path)
    assert marks(back) == there
    if commands == ["arpeggio R/b2.1", "arpeggio L/b2.1 up"]:                 # programs draw equal numbers as one sign
        assert {'number="1"', 'number="2"'} == set(re.findall(r'number="\d"', "".join(re.findall("<arpeggiate[^>]*>", xml))))


def test_an_arpeggio_across_rolls_both_hands_as_one_chord(path):
    def starts():
        return sorted((n["seconds"], n["midi"] if "midi" in n else n["pitch"]) for n in
                      ops.view(path, "playback", "b2")["playback"]["parts"][0]["notes"])
    ops.edit(path, ["arpeggio b2.1 across"])
    up = [p for _, p in starts()]
    assert len({t for t, _ in starts()}) == 5
    ops.edit(path, ["arpeggio b2.1 across down"])
    assert [p for _, p in starts()] == up[::-1]
    ops.edit(path, ["arpeggio b2.1 bracket across"])
    assert len({t for t, _ in starts()}) == 1


def test_a_single_note_can_be_part_of_an_arpeggio_across(path):
    ops.edit(path, ["write b3 | R1: 1 E4+G4 1/1 | L1: 1 C3 1/1", "arpeggio b3.1 across"])
    with pytest.raises(ClefcoreError, match="needs a chord"):
        ops.edit(path, ["arpeggio L/b3.1"])
    with pytest.raises(ClefcoreError, match="only one voice"):
        ops.edit(path, ["arpeggio b1.2 across"])
    ops.edit(path, ["write b3 | R1: 1 E4+G4 1/1 arp-across | L1: 1 C3 1/1 arp-across"])


def test_a_voice_inside_the_bracket_belongs_to_it(path, tmp_path):
    ops.edit(path, ["write b3 | R1: 1 C5 1/1 | R2: 1 E4+G4 1/1 | L1: 1 C3 1/1", "arpeggio b3.1 bracket across"])
    xml, back, _ = again(path, tmp_path)
    assert xml.count("<non-arpeggiate") == 2
    assert [e.marks for e in back.parts[0].events if "arpeggio-bracket-across" in e.marks] == [("arpeggio-bracket-across",)] * 3
