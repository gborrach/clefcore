"""A command on one voice or staff leaves the lines, dynamics and words of the others where they are."""
from __future__ import annotations

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate
from clefcore.editing.cleftext import show_marks

HANDS = [f"write b{n} | R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4 | L1: 1 C3 1/4; 2 D3 1/4; 3 E3 1/4; 4 F3 1/4" for n in (1, 3)]
LEFT = ["dyn L/b3.1 p", "slur L1/b3.1 b3.3", "cresc L/b3.1 b3.4", 'text L/b3.2 "dolce"']


def score(*commands, parts=("piano",), bars=4):
    return apply_batch(new_score(parse_meter("4/4"), parse_key("C"), bars, parts), list(commands))


def edited(before, *commands):
    result = apply_batch(before.score, list(commands))
    assert not errors(validate(result.score))
    return result


def marks(result) -> list[str]:
    return show_marks(result.score).splitlines()


@pytest.mark.parametrize("commands", [["copy R1/b1 to b3"], ["copy R/b1 to b3"], ["copy R/b1", "paste R/b3"], ["copy R1/b1", "paste R1/b3"], ["cut R/b3"],
                                      ["delete R/b3"], ["delete R1/b3"], ["swap voices R1 R2 in b3"], ["augment R/b3"]])
def test_the_other_hand_keeps_its_signs(commands):
    before = score(*HANDS, *LEFT)
    left = [x for x in marks(before) if x.startswith("L") or " L" in x]
    after = edited(before, *commands)
    assert left and [x for x in marks(after) if x.startswith("L") or " L" in x] == left
    lane = lambda r: [(e.onset / r.score.tpq, [h.pitch.name for h in e.heads]) for e in r.score.parts[0].lane(2, 1)]  # noqa: E731
    assert lane(after)[:12] == lane(before)[:12]


TWO = ["write b1 | R1: 1 C5 1/2; 3 D5 1/2 | R2: 1 E4 1/2; 3 F4 1/2", "write b3 | R1: 1 C5 1/2; 3 D5 1/2 | R2: 1 E4 1/2; 3 F4 1/2"]


@pytest.mark.parametrize("commands", [["copy R2/b1 to b3"], ["copy R2/b1", "paste R2/b3"], ["delete R2/b3"], ["cut R2/b3"], ["remove voice R2/b3"]])
def test_the_other_voice_and_its_staff_keep_their_signs(commands):
    signs = ["slur R1/b3.1 b3.3", "dyn R/b3.1 p", "cresc R/b3.1 b3.3"]
    before = score(*TWO, "dyn R/b1.1 f", *signs)
    assert marks(edited(before, *commands)) == marks(before)


def test_the_only_voice_of_a_staff_takes_the_signs_along():
    before = score(HANDS[0], "dyn R/b1.1 f", "slur R1/b1.1 b1.2", "gliss R1/b1.3 b1.4", "cresc R/b1.1 b1.4")
    for commands in (["copy R1/b1 to b3"], ["copy R1/b1", "paste R1/b3"]):
        part = edited(before, *commands).score.parts[0]
        assert len(part.directions) == 2 and sorted(x.kind for x in part.spans) == ["cresc", "cresc", "gliss", "gliss", "slur", "slur"]


def test_copy_with_a_tuplet_written_with_its_ratio():
    before = score("write b1 | R1: 1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/12; 2 r 1/4; 3 r 1/2", "tuplet 3:2 R1/b1.1 b1.1+1/6")
    assert len(edited(before, "copy b2 to b3").score.parts[0].tuplets) == 1
    assert len(edited(before, "copy b1 to b3").score.parts[0].tuplets) == 2


def test_lines_after_a_beam():
    before = score("write b1 | R1: 1 C5 1/8; 1+1/8 D5 1/8; 2 E5 1/4; 3 r 1/2")
    after = edited(before, "beam R1/b1.1 b1.1+1/8", "slur R1/b1.1 b1.2")
    assert isinstance(edited(before, "beam R1/b1.1 b1.1+1/8").score.parts[0].spans, tuple) and len(after.score.parts[0].spans) == 2


@pytest.mark.parametrize("line", ["slur {} b1.3", "gliss {} b1.3", "slide {} b1.3", "trill {} b1.3"])
def test_lines_follow_the_voices_that_are_swapped(line):
    before = score("write b1 | R1: 1 C5 1/2; 3 D5 1/2 | R2: 1 E4 1/2; 3 F4 1/2", line.format("R1/b1.1"))
    x, = edited(before, "swap voices R1 R2 in b1").score.parts[0].spans
    assert x.voice == 2


@pytest.mark.parametrize("command", ["set voice R1/b1.1 2", "set staff R1/b1.1 L"])
@pytest.mark.parametrize("line", ["gliss R1/b1.1 b1.2", "slur R1/b1.1 b1.2"])
def test_a_line_of_a_note_that_moves_is_named(command, line):
    before = score("write b1 | R1: 1 C5 1/4; 2 D5 1/4; 3 r 1/2", line)
    after = edited(before, command)
    assert not after.score.parts[0].spans and any("is gone" in x for x in after.notes)


def test_emptying_bars_and_the_lines_around_them():
    before = score(*[f"write b{n} | R1: 1 C5 1" for n in (1, 2, 3)], "slur R1/b1.1 b2.1")
    assert not edited(before, "delete b2").score.parts[0].spans
    before = score(*[f"write b{n} | R1: 1 C5 1" for n in (1, 2, 3)], "slur R1/b1.1 b3.1")
    assert len(edited(before, "delete b2").score.parts[0].spans) == 1


@pytest.mark.parametrize("rest, meter, kept", [("1 C5 1/2; 3 r 1/2 ferm", "2/4", True), ("1 C5 1/4; 2 r 3/4 ferm", "2/4", False), ("1 C5 1/2; 3 r 1/2 ferm", "3/2", True)])
def test_a_fermata_on_a_rest_and_a_new_meter(rest, meter, kept):
    before = score(f"write b1 | R1: {rest}")
    after = edited(before, f"meter b1 {meter}")
    signs = [m for e in after.score.parts[0].events for m in e.marks]
    assert signs == (["fermata"] if kept else []) and any("signs over the rests" in x for x in after.notes) != kept
