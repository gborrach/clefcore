"""Hairpins and tempo lines with no mark after them: how they are played, measured against common notation programs."""
from __future__ import annotations

from fractions import Fraction as Q

import pytest

from clefcore.editing.edit import apply_batch
from clefcore.formats.midi import dynamic_points, parse_smf, tempo_points, to_midi
from clefcore.interface import ops
from clefcore.score.unfold import unfold

from helpers import empty

NOTES = "write {}.11 b1: " + " | ".join(["C5/4 D5 E5 F5"] * 6)


def make(*commands, parts=("violin",), meter="4/4"):
    score = empty(bars=6, parts=parts, meter=meter)
    return apply_batch(score, [*(NOTES.format(p) for p in parts if meter == "4/4"), *commands]).score


def heard(score, part=0, **options):
    """The velocities of the notes of a part, in order."""
    return [note[4] for note in sorted(parse_smf(to_midi(score, **options))[1][part + 1].notes)]


def pace(score):
    return [(score.quarters(at), round(float(v), 2)) for at, v in tempo_points(score)]


@pytest.mark.parametrize("dynamic, line, start, end", [
    ("p", "cresc", 49, 65), ("mf", "cresc", 80, 96), ("f", "dim", 96, 80), ("ff", "cresc", 112, 127), ("p=10", "dim", 10, 1), ("p=40", "cresc", 40, 56),
    ("p", 'cresc "cresc."', 49, 65), ("f", 'dim "dim."', 96, 80)])
def test_an_open_hairpin_goes_one_dynamic_further_and_stays(dynamic, line, start, end):
    kind, _, words = line.partition(" ")
    found = heard(make(f"dyn b1.1 {dynamic}", f"{kind} b2.1 b3.1 {words}".strip()))
    assert found[:5] == [start] * 5 and found[8:] == [end] * 16
    assert found[4:9] == [round(start + Q(end - start) * k / 4) for k in range(5)]


def test_an_open_hairpin_needs_a_dynamic_before_it():
    assert heard(make("cresc b1.1 b2.1")) == [80] * 24
    assert heard(make("cresc b1.1 b2.1", "dyn b3.1 p"))[:5] == heard(make("cresc b1.1 b2.1", "dyn b3.1 p"))[:5]
    accent = heard(make("dyn b1.1 sfz", "cresc b1.1 b2.1"))
    assert accent[1:] == [80] * 23                       # an accent is not a dynamic that goes on


def test_a_dynamic_at_the_end_is_followed_as_before():
    assert heard(make("dyn b1.1 p", "cresc b1.1 b2.1", "dyn b2.1 f"))[:5] == [49, 61, 72, 84, 96]
    assert heard(make("dyn b1.1 p", "cresc b1.1 b2.1", "dyn b3.1 f"))[8] == 96


def test_a_dynamic_inside_an_open_hairpin_takes_over():
    found = heard(make("dyn b1.1 p", "cresc b1.1 b2.1", "dyn b1.3 mf"))
    assert found == [49, 53, *[80] * 22]


def test_open_hairpins_follow_each_other():
    found = heard(make("dyn b1.1 p", "cresc b1.1 b2.1", "dim b2.1 b3.1"))
    assert (found[4], found[8], found[-1]) == (65, 49, 49)


def test_the_same_hairpin_in_two_voices_counts_once():
    score = make("write violin.12 b1: C4/1 | C4/1", "dyn b1.1 p", "cresc violin.11/b1.1 b2.1", "cresc violin.12/b1.3 b2.1")
    assert max(heard(score)) == 65


def test_each_staff_and_part_has_its_own():
    score = make("dyn violin/b1.1 p", "dyn cello/b1.1 p", "cresc violin/b1.1 b2.1", parts=("violin", "cello"))
    assert (heard(score)[-1], heard(score, 1)[-1]) == (65, 49)


@pytest.mark.parametrize("line, share", [("rit", 0.75), ("rall", 0.75), ("accel", 4 / 3), ('rit b2.1 b3.1 "allarg."', 0.75)])
def test_an_open_tempo_line_changes_the_tempo_by_even_steps_and_stays(line, share):
    command = line if " " in line else f"{line} b2.1 b3.1"
    end = round(120 * share, 2)
    steps = [(4 + k, round(120 + (120 * share - 120) * k / 4, 2)) for k in range(1, 4)]
    assert pace(make("tempo b1 120", command)) == [(0, 120), *steps, (8, end)]
    assert pace(make(command)) == [(0, 120), *steps, (8, end)]              # without a mark, from the usual 120


def test_an_open_tempo_line_in_a_compound_meter():
    score = make("tempo b1 60 1/4.", "rit b2.1 b3.1", meter="6/8")
    assert pace(score) == [(0, 90), (Q(9, 2), 78.75), (6, 67.5)]


def test_an_open_tempo_line_up_to_the_end_of_the_score():
    score = make("tempo b1 100", "rit b6.1 b6.end")
    assert [v for _, v in pace(score)][-1] > 75 and all(at < 24 for at, _ in pace(score))
    to_midi(score)


def test_a_mark_after_a_tempo_line_is_followed_as_before():
    assert pace(make("tempo b1 120", "rit b2.1 b3.1", "tempo b3 60")) == [(0, 120), (5, 105), (6, 90), (7, 75), (8, 60)]
    assert pace(make("tempo b1 120", "rit b2.1 b3.1", "tempo b4 60"))[-1] == (12, 60)


def test_the_same_line_in_two_parts_counts_once():
    score = make("tempo b1 100", "rit violin/b2.1 b3.1", "rit cello/b2.3 b3.1", parts=("violin", "cello"))
    assert pace(score)[-1] == (8, 75)
    assert pace(make("tempo b1 100", "rit b2.1 b3.1", "rit b4.1 b5.1"))[-1] == (16, 75)            # a part of the mark, and not of the line before
    assert pace(make("tempo b1 90", "rit b2.1 b3.1", "accel b4.1 b5.1"))[-1] == (16, 120)


def test_a_repeat_goes_on_as_the_first_time():
    """The repeat starts after the marks, so nothing but the first pass says how loud and how fast it goes on."""
    score = make("dyn b1.1 p", "tempo b1 100", "cresc b3.1 b4.1", "rit b3.1 b4.1", "repeat b2-b4")
    found, points = heard(score), pace(unfold(score)[0])
    assert found[4:16] == found[16:28] and found[16] == 49 and found[12:16] == [65] * 4
    assert (16, 100) in points and points[-1] == (24, 75)
    again = make("dyn b1.1 p", "tempo b1 100", "cresc b1.1 b2.1", "rit b1.1 b2.1", "repeat b2-b4")
    assert heard(again)[4:] == [65] * 32 and pace(unfold(again)[0])[-1] == (16, 75)


def test_a_second_ending_goes_on_from_the_bar_before_it():
    score = make("dyn b1.1 p", "cresc b1.1 b2.1", "repeat b1-b3", "volta b3 1", "volta b4 2")
    found = heard(score)
    assert found[12:16] == found[:4] and found[20:24] == [65] * 4


def test_a_line_before_a_repeat_does_not_lead_to_the_mark_that_the_repeat_goes_back_to():
    score = make("dyn b1.1 p", "tempo b1 100", "cresc b3.1 b4.1", "rit b3.1 b4.1", "repeat b1-b3")
    found, points = heard(score), pace(unfold(score)[0])
    assert found[8:12] == [49, 53, 57, 61] and found[12] == 49 and found[:12] == found[12:24] and found[24:] == [65] * 12
    assert [v for at, v in points if 8 <= at <= 12] == [93.75, 87.5, 81.25, 100] and points[-1] == (24, 75)


def test_exports_with_repeats_written_out_sound_the_same(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=4, parts="violin", tempo="100")
    ops.edit(path, ["write 11 b1: C5/4 D5 E5 F5 | C5/4 D5 E5 F5 | C5/4 D5 E5 F5 | C5/4 D5 E5 F5", "dyn b1.1 p", "cresc b2.1 b3.1", "rit b2.1 b3.1", "repeat b2-b3"])
    for name, options in (("a", {}), ("b", {"unfold": True})):
        ops.export(path, str(tmp_path / f"{name}.mid"), **options)
    assert (tmp_path / "a.mid").read_bytes() == (tmp_path / "b.mid").read_bytes()


def test_dynamic_points_without_a_change():
    score = make("dyn b1.1 mf")
    assert dynamic_points(score, score.parts[0], 1) == ([(0, 80)], {})
