"""Rests that fill a voice and are not printed: `s` and `S` in bar text, and the command `rest`."""
import pytest

from clefcore import ClefcoreError, Project


@pytest.fixture
def piano(tmp_path):
    score = Project.new(tmp_path / "a.clef", parts="piano", bars=4)
    score.write("R1 b1: C5/4 r E5 r | R | C5/1 | r/2 C5\nR2 b1: G4/4 r r/2 | G4/2 r | R | r/4 G4 r/2")
    return score


def voice(score, name="R2"):
    return next(x.split(": ", 1)[1] for x in score.show()["text"].splitlines() if x.startswith(name))


@pytest.mark.parametrize("where, text", [
    ("R2/b1.2", "G4/4 s r/2 | G4/2 r | R | r/4 G4 r/2"),
    ("R2/b1", "G4/4 s s/2 | G4/2 r | R | r/4 G4 r/2"),
    ("R2/b1.3-b3", "G4/4 r s/2 | G4/2 s | S | r/4 G4 r/2"),
    ("R2/b1-b4", "G4/4 s s/2 | G4/2 s | S | s/4 G4 s/2"),
    ("R/b3", "G4/4 r r/2 | G4/2 r | S | r/4 G4 r/2"),
])
def test_rests_are_hidden_and_shown_again(piano, where, text):
    before = piano.show()["text"]
    piano.edit([f"rest {where} hidden"])
    assert voice(piano) == text
    assert voice(piano, "R1") == next(x for x in before.splitlines() if x.startswith("R1")).split(": ", 1)[1]
    piano.edit([f"rest {where} shown"])
    assert piano.show()["text"] == before


def test_bar_text_says_which_rests_are_printed(piano):
    piano.write("R2 b1: s/4 G4 s/2 | S | r/4 s G4/2")
    assert voice(piano).startswith("s/4 G4 s/2 | S | r/4 s G4/2")
    text = piano.show()["text"]
    piano.write(text)                                        # written back as it was read
    assert piano.show()["text"] == text
    piano.write("b1 | R2: 1 s 1/2; 3 G4 1/2")
    assert piano.show(bars="b1", long=True)["text"].split(" | ")[2] == "R2: 1 s 1/2; 3 G4 1/2"


def test_hidden_rests_are_found_and_kept_in_files(piano, tmp_path):
    piano.edit(["rest R2/b1-b4 hidden"])
    assert [x["address"] for x in piano.find("s 1/2")["found"]] == ["R2/b1.3", "R2/b2.3", "R2/b4.3"]
    assert {x["event"] for x in piano.find("s")["found"]} == {"s 1/4", "s 1/2", "s 1"}
    assert len(piano.find("r 1/2")["found"]) == 4
    for name in ("a.musicxml", "a.cleft"):
        piano.export(str(tmp_path / name))
        assert voice(Project.import_file(tmp_path / name, tmp_path / f"{name}.clef")) == voice(piano), name


def test_what_replaces_a_hidden_rest_is_printed(piano):
    piano.edit(["rest R2/b1-b4 hidden", "add note R2/b1.2 A4", "copy R2/b2 to b3"])
    assert voice(piano) == "G4/4 A4 s/2 | G4/2 s | G4/2 s | s/4 G4 s/2"
    image = piano.view("graphics")["graphics"]["parts"][0]
    assert not any(n.get("hidden") for n in image["notes"] if n.get("pitch"))


@pytest.mark.parametrize("command, says", [
    ("rest R2/b1.1 hidden", "no rest at R2/b1.1"), ("rest R1/b3 hidden", "no rest in"), ("rest R2/b1.2", "rest ADDRESS|PASSAGE hidden|shown"),
    ("rest R2/b1.2 off", "rest ADDRESS|PASSAGE hidden|shown"), ("rest R2/b9 hidden", "9")])
def test_a_rest_that_is_not_there(piano, command, says):
    before = piano.show()
    with pytest.raises(ClefcoreError) as error:
        piano.edit([command])
    assert says in error.value.message and piano.show() == before


def test_remove_rest_names_the_command(piano):
    with pytest.raises(ClefcoreError, match="hidden"):
        piano.edit(["remove rest R2/b1.2"])
