"""Going on inside one bar, and moving its later notes, with and without a meter."""
import pytest

from clefcore.history.project import Project
from clefcore.interface import ops
from clefcore.interface.ops import ClefcoreError
from clefcore.score.validate import errors, validate

BAR = "write b1 | violin.11: 1 C5 1/4; 2 D5 1/4 stacc; 3 E5 1/8; 3+1/8 F5 1/8; 4 r 1/4"


@pytest.fixture(params=["4/4", "free"])
def meter(request):
    return request.param


@pytest.fixture
def path(tmp_path, meter):
    out = str(tmp_path / "a.clef")
    ops.new(out, bars=2, parts="violin,piano", meter=meter)
    ops.edit(out, [BAR, "write b2 | violin.11: 1 G5 1/1"])
    return out


def bar(path, number=1, voice="violin.11"):
    line = ops.show_text(path, f"b{number}", long=True)["text"]
    return next(b.split(": ", 1)[1] for b in line.strip().split(" | ") if b.startswith(voice))


def length(path, number=1):
    score = Project.open(path).score
    assert not errors(validate(score))
    return float(score.quarters(score.bars[score.bar_index(number)].length))


def test_append_goes_on_in_a_bar_that_is_not_the_last_with_notes(path, meter):
    said = ops.append(path, "violin.11", "A5 1/4" if meter == "4/4" else "A5 1/2", bar="b1")
    if meter == "4/4":
        assert bar(path).endswith("4 A5 1/4") and said["notes"] == ["violin.11: b1 is full"]
    else:                                                             # the written rest stays, and the bar grows
        assert bar(path).endswith("4 r 1/4; 5 A5 1/2") and length(path) == 6
        assert said["notes"] == ["violin.11: b1 is 3/2 long; the next note goes at b1.7"]
    assert bar(path, 2) == "1 G5 1"


def test_append_never_goes_past_a_bar_with_a_meter(path, meter):
    if meter == "free":
        ops.append(path, "violin.11", "A5 1/1; B5 1/1", bar="1")
        assert length(path) == 12 and bar(path, voice="piano.L1").startswith("1 R")
        return
    with pytest.raises(ClefcoreError, match="1/2 does not fit in b1, which has room for 1/4"):
        ops.append(path, "violin.11", "A5 1/2", bar="b1")
    with pytest.raises(ClefcoreError, match="b2, which is full"):
        ops.append(path, "violin.11", "A5 1/2", bar="b2")


def test_append_adds_the_bar_after_the_last_and_no_other(path):
    ops.append(path, "violin.11", "A5 1/8", bar="b3")
    assert bar(path, 3).startswith("1 A5 1/8")
    with pytest.raises(ClefcoreError, match="the last bar is b3"):
        ops.append(path, "violin.11", "A5 1/8", bar="b5")


def test_many_calls_write_a_bar_without_a_meter(tmp_path):
    out = str(tmp_path / "f.clef")
    ops.new(out, bars=1, parts="flute", meter="free")
    for _ in range(40):
        said = ops.append(out, "11", "C5 1/16; D5 1/16; r 1/8; E5 1/12; F5 1/12; G5 1/12")
    assert length(out) == 80 and said["notes"] == ["11: b1 is 20 long; the next note goes at b1.81"]
    assert len(Project.open(out).score.bars) == 1 and bar(out, voice="11").count(" r 1/8") == 40


def test_append_from_an_address_in_a_bar_without_a_meter(tmp_path):
    out = str(tmp_path / "f.clef")
    ops.new(out, bars=1, parts="violin,piano", meter="free")
    ops.edit(out, ["append piano.R1: C4 1/1", "append violin.11: C5 1/4", "append violin.11 from b1.3: D5 1/4"])
    assert bar(out) == "1 C5 1/4; 2 r 1/4; 3 D5 1/4; 4 r 1/4" and length(out) == 4
    ops.edit(out, ["append violin.11 from b1.5: E5 1/4"])                # right at the end
    assert length(out) == 5
    with pytest.raises(ClefcoreError, match="the next note goes at b1.6"):
        ops.edit(out, ["append violin.11 from b1.9: E5 1/4"])
    with pytest.raises(ClefcoreError, match="overwrite"):
        ops.edit(out, ["append violin.11 from b1.1: E5 1/4"])


@pytest.mark.parametrize("command, metered, free", [
    ("insert notes before violin/b1.2: E6 1/8; D6 1/8",
     "1 C5 1/4; 2 E6 1/8; 2+1/8 D6 1/8; 3 D5 1/4 stacc; 4 E5 1/8; 4+1/8 F5 1/8",
     "1 C5 1/4; 2 E6 1/8; 2+1/8 D6 1/8; 3 D5 1/4 stacc; 4 E5 1/8; 4+1/8 F5 1/8; 5 r 1/4"),
    ("insert notes violin.11 after b1.3+1/8: A5 1/4",
     "1 C5 1/4; 2 D5 1/4 stacc; 3 E5 1/8; 3+1/8 F5 1/8; 4 A5 1/4",
     "1 C5 1/4; 2 D5 1/4 stacc; 3 E5 1/8; 3+1/8 F5 1/8; 4 A5 1/4; 5 r 1/4"),
    ("set length violin/b1.2 1/2 --shift",
     "1 C5 1/4; 2 D5 1/2 stacc; 4 E5 1/8; 4+1/8 F5 1/8",
     "1 C5 1/4; 2 D5 1/2 stacc; 4 E5 1/8; 4+1/8 F5 1/8; 5 r 1/4"),
    ("delete violin/b1.2 --shift",
     "1 C5 1/4; 2 E5 1/8; 2+1/8 F5 1/8; 3 r 1/2",
     "1 C5 1/4; 2 E5 1/8; 2+1/8 F5 1/8; 3 r 1/4"),
])
def test_the_later_notes_move(path, meter, command, metered, free):
    ops.edit(path, ["dyn violin/b1.3 p", "slur violin/b1.1 b1.3", "cresc violin/b1.2 b1.3+1/8"])
    ops.edit(path, [command])
    assert bar(path) == (metered if meter == "4/4" else free)
    assert bar(path, 2) == "1 G5 1" and length(path, 2) == 4
    assert length(path) == (4 if meter == "4/4" else 3 if "delete" in command else 5)
    score = Project.open(path).score
    part = score.part("violin")
    third = next(e.onset for e in part.events if e.heads and e.heads[0].pitch.name == "E5")
    assert [d.at for d in part.directions] == [third]                   # the dynamic stays with its note
    assert [(s.start, s.end) for s in part.spans if s.kind == "slur"] == [(0, third)]


@pytest.mark.parametrize("command", ["insert notes before violin/b1.1: A5 1/1", "set length violin/b1.2 1/1 --shift"])
def test_notes_do_not_leave_a_bar_with_a_meter(path, meter, command):
    if meter == "free":
        ops.edit(path, [command])
        assert length(path) == (8 if "insert" in command else 7)
    else:
        with pytest.raises(ClefcoreError, match="has room for 1/4"):
            ops.edit(path, [command])


def test_the_last_note_grows_over_the_rests_after_it(path, meter):
    ops.edit(path, ["set length violin/b1.3+1/8 3/8 --shift"])
    assert bar(path).endswith("3+1/8 F5 1/4." if meter == "4/4" else "3+1/8 F5 1/4.; 5 r 1/4")


def test_an_id_names_the_place(path):
    note = Project.open(path).score.part("violin").events[1].heads[0].id
    ops.edit(path, [f"insert notes before n{note:06d}: A5 1/8"])
    assert "2 A5 1/8; 2+1/8 D5 1/4 stacc" in bar(path)
    with pytest.raises(ClefcoreError, match="is not in piano.R1"):
        ops.edit(path, [f"insert notes piano.R1 before n{note:06d}: A5 1/8"])


def test_signs_stay_when_another_voice_has_notes(path):
    ops.edit(path, ["write --fill b1 | violin.12: 1 C4 1/1", "dyn violin/b1.3 p"])
    at = Project.open(path).score.part("violin").directions[0].at
    said = ops.edit(path, ["set length violin.11/b1.2 1/8 --shift"])
    assert Project.open(path).score.part("violin").directions[0].at == at
    assert any("stay where they are" in n for n in said["notes"]) and "C4 1" in bar(path, voice="violin.12")


def test_a_tie_that_no_longer_reaches_its_note_goes(path):
    ops.edit(path, ["write --fill b1 | violin.11: 1 C5~ 1/4; 2 C5 1/4", "insert notes after violin/b1.1: D5 1/8"])
    assert bar(path).startswith("1 C5 1/4; 2 D5 1/8; 2+1/8 C5 1/4")


def test_a_longer_bar_says_which_ties_of_other_voices_it_ends(path, meter):
    ops.edit(path, ["write b1 | piano.R1: 1 C4~ 1/1", "write b2 | piano.R1: 1 C4 1/1"])
    if meter == "free":
        said = ops.append(path, "violin.11", "A5 1/2", bar="b1")
        assert "piano.R1: the tie on C4 at b1.1 is gone, because its next note no longer follows" in said["notes"]
        assert bar(path, voice="piano.R1") == "1 C4 1; 5 r 1/4" and length(path) == 5
    else:
        ops.append(path, "violin.11", "A5 1/4", bar="b1")
        assert bar(path, voice="piano.R1") == "1 C4~ 1"


def test_a_bar_does_not_leave_a_sign_behind(path, meter):
    ops.edit(path, ["tempo b1.4 90 1/4."])
    with pytest.raises(ClefcoreError, match="holds marks after the new bar line"):
        ops.edit(path, ["bar b1 length 3/4"] if meter == "4/4" else ["delete violin/b1.4 --shift"])


def test_a_sign_over_the_last_rest_stays_in_its_bar(path, meter):
    ops.edit(path, ["dyn violin/b1.4 p", "insert notes before violin/b1.1: A5 1/4"])
    score = Project.open(path).score
    assert score.bar_of(score.part("violin").directions[0].at) == 0


@pytest.mark.parametrize("command, words", [
    ("insert notes before violin/b1.2+1/12: A5 1/8", "no event"),
    ("delete piano.L1/b1.1 --shift", "whole-bar rest"),
    ("insert notes before violin/b1.1: gA5 1/16", "take no time"),
    ("insert notes before violin/b1.1:", "insert notes before"),
    ("set voice violin/b1.1 2 --shift", r"set length ADDRESS LENGTH \[--shift\]"),
    ("delete violin/b1.1 --move", "--shift"),
])
def test_what_cannot_move_is_refused(path, command, words):
    with pytest.raises(ClefcoreError, match=words):
        ops.edit(path, [command])


def test_nothing_goes_inside_a_tuplet(tmp_path):
    out = str(tmp_path / "t.clef")
    ops.new(out, bars=1, parts="violin", meter="6/8")
    ops.edit(out, ["write b1 | 11: 1 C5 3/16; 2+1/16 D5 3/16; 4 E5 3/8", "tuplet 2:3 11/b1.1 11/b1.2+1/16"])
    for command in ("insert notes before b1.2+1/16: A5 1/8", "delete b1.1 --shift", "set length b1.1 1/8 --shift"):
        with pytest.raises(ClefcoreError, match="tuplet"):
            ops.edit(out, [command])


def test_set_length_names_the_notes_that_give_way(path):
    said = ops.edit(path, ["set length violin/b1.2 1/2"])
    assert said["notes"] == ["the new length took the place of E5 at b1.3, F5 at b1.3+1/8; --shift moves the later notes instead"]
