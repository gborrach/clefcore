"""Grace notes that are added, found and removed, and their slurs."""
import pytest

from clefcore.interface import ops
from clefcore.editing.cleftext import show
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.editing.edit import EditError, apply_batch

from helpers import edited, empty, melody


def test_grace_notes_are_added_and_removed_one_by_one(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=1, parts="flute")
    ops.write(path, "b1 | 11: 1 C5 1/4; 2 gA5 1/8; 2 B5 1/4; 3 D5 1/2")
    ops.edit(path, ["grace b1.2 G5 1/16 appoggiatura", "grace b1.3 E5 after", "grace b1.1 D5 1/32"])
    assert ops.show_text(path, long=True)["text"] == \
        "b1 | 11: 1 gD5 1/32; 1 C5 1/4; 2 gA5 1/8; 2 GG5 1/16; 2 B5 1/4; 3 D5 1/2; 3 aE5 1/8"
    ops.edit(path, ["remove grace b1.2:A5", "remove grace b1.3 after", "remove grace b1.1"])
    assert ops.show_text(path, long=True)["text"] == "b1 | 11: 1 C5 1/4; 2 GG5 1/16; 2 B5 1/4; 3 D5 1/2"


def test_grace_slurs_follow_the_preceding_group_and_end_lane():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("piano",))
    s = edited(s, "write b1 | R1: 1 C5 1 | L1: 1 C3 1/2; 3 gD3+F3 1/8; 3 E3 1/2",
               "grace L1/b1.3 D3 after", "slur R1/b1.1 L1/b1.3 to-grace",
               "slur L1/b1.3 L1/b1.3 from-grace")
    s = edited(s, "remove grace L1/b1.3:D3 after", "remove grace L1/b1.3:D3")
    assert len(s.parts[0].spans) == 2
    assert "3 gF3 1/8" in show(s) and "aD3" not in show(s)
    assert not edited(s, "remove grace L1/b1.3").parts[0].spans


@pytest.mark.parametrize("command", [
    "grace b1.1 D5 after appoggiatura", "grace b1.1 D5 1/12", "grace b2.1 D5",
    "remove grace b1.1 typo", "remove grace b1.1 after", "remove grace b1.1:F5",
])
def test_grace_refusals(command):
    s = edited(melody(), "grace b1.1 D5")
    with pytest.raises(EditError):
        apply_batch(s, [command])


def test_delete_principal_removes_graces_and_cross_staff_slur():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("piano",))
    s = edited(s, "write b1 | R1: 1 C5 1 | L1: 1 C3 1/2; 3 gD3 1/8; 3 E3 1/2",
               "slur R1/b1.1 L1/b1.3 to-grace", "delete L1/b1.3")
    assert not s.parts[0].spans and "gD3" not in show(s)


@pytest.fixture
def path(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, parts="violin", bars=2)
    ops.write(path, "11 b1: C5/2 D5")
    return path


def test_find_and_remove_a_grace_note_after_its_note(path):
    ops.edit(path, ["grace 11/b1.1 D4 1/8 after"])
    hit, = ops.find(path, kind="grace")["found"]
    ops.edit(path, [f"remove grace {hit['address']}"])
    assert not ops.find(path, kind="grace")["found"]
    ops.edit(path, ["grace 11/b1.1 D4 1/8 after", "grace 11/b1.1 D4 1/8", "remove grace 11/b1.1:D4"])       # the one before, as always
    assert "after" in ops.find(path, kind="grace")["found"][0]["event"]
