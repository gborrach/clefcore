"""Wrong input and files that cannot be written get a message, not an internal error; and what one command prints another one reads."""
import pytest

from clefcore.interface import ops
from clefcore.editing.edit import EditError, apply_batch

from helpers import edited, empty, melody


@pytest.fixture
def path(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, parts="violin", bars=2)
    ops.write(path, "11 b1: C5/2 D5")
    return path


@pytest.mark.parametrize("command", ["write 11 b1: C4/0", "write 11 b1: C4*1/0", "write 11 b1: [1+1/0] C4/4", "write b1 | 11: 1 C4 1/0", "write b1 | 11: 1+1/0 C4 1/4",
                                     "tempo b1 1/0", "dyn b1.1+1/0 p", "tempo b1 96 1/0"])
def test_a_division_by_zero_is_bad_input(path, command):
    with pytest.raises(ops.ClefcoreError) as caught:
        ops.edit(path, [command])
    assert caught.value.code in (1, 2) and "Fraction" not in str(caught.value)


@pytest.mark.parametrize("command", ["delete violin.11/b1.1:C5@n999999", "pitch n999999 D5", "mark violin.11/b1.1@n999999 stacc"])
def test_an_id_that_is_not_there(path, command):
    with pytest.raises(ops.ClefcoreError, match="999999"):
        ops.edit(path, [command])


@pytest.mark.parametrize("change", [lambda p: ops.restore(p, 0), ops.undo, lambda p: ops.edit(p, ["dyn b1.1 p"])])
def test_a_version_that_cannot_be_saved(path, monkeypatch, change):
    def fails(*a):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr("os.replace", fails)
    with pytest.raises(ops.ClefcoreError, match="No space left") as caught:
        change(path)
    assert caught.value.code == 6


@pytest.mark.parametrize("bars, says", [
    ("b1: C5/2 D5~", "a rest follows in b2"), ("b1: C5/2 D5~ | E5+G5/1", "E5\\+G5 follows in b2"), ("b1: D5~/2 C5", "C5 follows in b1"),
    ("b2: C5/2 D5~", "the score ends there"),
])
def test_an_open_tie_is_told_with_what_follows_it(path, bars, says):
    with pytest.raises(ops.ClefcoreError, match=says) as caught:
        ops.write(path, f"11 {bars}")
    assert "tie R1/b1.3:D5" in caught.value.details["suggestion"]


def test_a_tie_into_a_voice_that_has_nothing_there(path):
    with pytest.raises(ops.ClefcoreError, match="of the voice it names: nothing follows in b2"):
        ops.edit(path, ["tie b1.3:D5 to 12"])


def test_the_two_ways_that_the_message_gives(tmp_path):
    import re
    from clefcore.editing.edit import SUGGESTIONS
    first, later, *_ = re.findall(r"`((?:write|tie) [^`]*)`", SUGGESTIONS["does not reach the same pitch"])
    a, b = (str(tmp_path / x) for x in ("a.clef", "b.clef"))
    for name in (a, b):
        ops.new(name, bars=2)
    ops.edit(a, [first])
    ops.edit(b, [first.replace("~", "").partition(" |")[0]])
    ops.edit(b, ["write R1 b2: D5/2 r", later])
    assert ops.show_text(a, long=True)["text"] == ops.show_text(b, long=True)["text"]


def test_range_with_an_unknown_part_is_refused():
    s = melody()
    for command in ("transpose flute/b1 up M2", "octave up flute/b1", "replace C5 D5 in flute/b1"):
        with pytest.raises(EditError, match="no part 'flute'"):
            apply_batch(s, [command])


@pytest.mark.parametrize("line, message", [
    ("write b1 | R1: 1 C5 1/4", "does not fill the bar"),
    ("write b1 | R1: 1 C5 1/2; 2 D5 1/2; 3 E5 1/2", "overlaps"),
    ("write b1 | R1: 1 C5~ 1/2; 3 D5 1/2", "tie"),
    ("write b1 | R1: 1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/4; 2+1/6 F5 1/12; 3 G5 1/2", "tuplet"),
    ("write b1 | R1: 1 C5 5/16; 2+1/16 D5 3/16; 3 E5 1/2", "cannot be written as one note"),
])
def test_invalid_batches_are_rejected_whole(line, message):
    s = empty(bars=2, parts=("piano",))
    with pytest.raises(EditError) as exc:
        apply_batch(s, ["dyn b1.1 p", line])
    assert message in str(exc.value)


def test_error_names_the_command():
    with pytest.raises(EditError) as exc:
        apply_batch(empty(bars=2, parts=("piano",)), ["dyn b1.1 p", "dyn b1.1 loud"])
    assert exc.value.index == 2 and exc.value.command == "dyn b1.1 loud"
