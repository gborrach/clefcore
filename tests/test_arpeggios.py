"""One arpeggio over several voices, and the bracket that says not to roll."""
import re

import pytest

from clefcore.history.project import Project
from clefcore.interface import ops
from clefcore.interface.ops import ClefcoreError

from helpers import read_back, score_in


@pytest.fixture
def path(tmp_path):
    out = str(tmp_path / "p.clef")
    ops.new(out, bars=3, parts="piano")
    ops.edit(out, ["write b1 | R1: 1 E4 1/4; 2 F4 1/4; 3 G4 1/4; 4 A4 1/4 | L1: 1 C3 1/1",
                   "write b2 | R1: 1 E4+G4+C5 1/1 | L1: 1 C3+G3 1/1", "dyn b1.1 p", "dyn b2.1 f"])
    return out


def marks(score):
    return [next((m for m in e.marks if m.startswith("arpeggio")), "") for e in score.parts[0].events if len(e.heads) > 1]


def again(path, tmp_path, change=lambda text: text):
    return read_back(tmp_path, score_in(path), change)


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
