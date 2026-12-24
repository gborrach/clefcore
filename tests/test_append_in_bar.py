"""Going on inside one bar, with and without a meter."""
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
    line = ops.show_text(path, f"b{number}")["text"]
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


def test_a_longer_bar_says_which_ties_of_other_voices_it_ends(path, meter):
    ops.edit(path, ["write b1 | piano.R1: 1 C4~ 1/1", "write b2 | piano.R1: 1 C4 1/1"])
    if meter == "free":
        said = ops.append(path, "violin.11", "A5 1/2", bar="b1")
        assert "piano.R1: the tie on C4 at b1.1 is gone, because its next note no longer follows" in said["notes"]
        assert bar(path, voice="piano.R1") == "1 C4 1; 5 r 1/4" and length(path) == 5
    else:
        ops.append(path, "violin.11", "A5 1/4", bar="b1")
        assert bar(path, voice="piano.R1") == "1 C4~ 1"
