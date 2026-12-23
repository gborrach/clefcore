"""`shift` and the lines and words it meets; bar text written back into bars without a meter."""
import random

import pytest

from clefcore.editing.compact import show_compact
from clefcore.editing.edit import apply_batch
from clefcore.editing.cleftext import show_marks
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate


def score(*commands, bars=4, parts=("violin",), meter="4/4"):
    return apply_batch(new_score(parse_meter(meter), parse_key("C"), bars, parts), list(commands)).score


def kinds(result):
    return [(s.kind, float(result.score.quarters(s.start)), float(result.score.quarters(s.end))) for s in result.score.parts[0].spans]


HALVES = "write 11 b1: C5/1 | D5/1 | E5/4 F5/2."


def test_a_tremolo_over_a_bar_line_that_does_not_move():
    after = apply_batch(score(HALVES, "tremolo b1.1 b2.1 3"), ["shift b3.2 right 1/4"])
    assert kinds(after) == [("tremolo", 0, 4)] and not any("tremolo" in x for x in after.notes)


def test_a_tremolo_that_moves_whole_or_in_pieces():
    before = score("write 11 b1: C5/2 D5", "tremolo b1.1 b1.3 3")
    assert kinds(apply_batch(before, ["shift b1 right 1/2"])) == [("tremolo", 2, 4)]
    after = apply_batch(before, ["shift b1 right 1/4"])
    assert not kinds(after) and any("tremolo" in x for x in after.notes) and not errors(validate(after.score))


def test_words_over_the_time_that_is_taken_are_named():
    after = apply_batch(score("write 11 b1: C5/4 D5 E5 F5 | G5/1", 'text b1.4 "arco"', "chord symbol b1.4 Dm7"), ["shift b2 left 1/4"])
    said = " ".join(after.notes)
    assert "arco at b1.4" in said and "Dm7 at b1.4" in said and not after.score.parts[0].directions


def written_back(before):
    return apply_batch(before, [f"write {line}" for line in show_compact(before).splitlines() if line and not line.startswith("#")]).score


@pytest.mark.parametrize("lines", [["b1 | R1: 1 C5 1/2; 3 r 1/2 | L1: 1 R 1"], ["b1 | R1: 1 C5 1/2; 3 r 1/2 | R2: 1 E4 1/4; 2 r 3/4 | L1: 1 C3 1/4; 2 r 3/4"],
                                   ["b1 | R1: 1 C5 1/4; 2 D5 1/1; 6 r 1/4 | L1: 1 R 1", "b2 | L1: 1 C3 1/8; 1+1/8 r 1/8"]])
def test_a_bar_without_a_meter_written_back(lines):
    before = score(*[f"write {x}" for x in lines], parts=("piano",), meter="free")
    after = written_back(before)
    assert show_compact(after) == show_compact(before) and [b.length for b in after.bars] == [b.length for b in before.bars]


def test_random_bars_without_a_meter_written_back():
    rng = random.Random(9)
    for _ in range(60):
        lines = []
        for n in range(1, 4):
            beats = rng.randint(1, 6)                       # each voice fills the bar, some with rests only
            for lane in ("R1", "R2", "L1"):
                kind = rng.choice(("notes", "rest", "none"))
                if kind == "notes" or lane == "R1":
                    items = [rng.choice(("C5/4", "D5/4", "r/4", "E5/4(stacc)", "C5+E5/4", "D5/8 E5/8", "r/8 G5/8")) for _ in range(beats)]
                    lines.append(f"write {lane} b{n}: " + " ".join(items))
                elif kind == "rest" and lane == "L1":
                    lines.append(f"write L1 b{n}: R")
        before = score(*lines, parts=("piano",), meter="free")
        after = written_back(before)
        assert show_compact(after) == show_compact(before) and show_marks(after) == show_marks(before)


def test_a_new_line_still_sets_the_length_of_its_bar():
    before = score("write R1 b1: C5/4 D5 E5 F5 G5", parts=("piano",), meter="free")
    assert before.quarters(before.bars[0].length) == 5
    after = apply_batch(before, ["write R1 b1: C5/4 D5"]).score
    assert after.quarters(after.bars[0].length) == 2
