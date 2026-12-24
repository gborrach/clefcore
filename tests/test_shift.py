"""shift: the music from a place on moves right, with rests, or left, over what stood there."""
from __future__ import annotations

import pytest

from clefcore.editing.cleftext import show
from clefcore.editing.edit import EditError, apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate

from helpers import empty, score_of

FOUR = "write b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/4"
NEXT = "write b2 | 11: 1 G5 1/2; 3 A5 1/2"


def make(*commands, bars=3, parts=("violin",), meter="4/4"):
    return apply_batch(empty(meter=meter, bars=bars, parts=parts), commands).score


def after(score, *commands):
    return apply_batch(score, commands).score


def bars(score, part=None):
    return [line.split("| ", 1)[1] for line in show(score, part=part).split("\n")] if part else [
        line.split("| ", 1)[1] for line in show(score).split("\n")]


def test_right_brings_rests_and_splits_at_the_bar_lines():
    score = after(make(FOUR, NEXT), "shift b1.3 right 1/8")
    assert bars(score)[0] == "11: 1 C5 1/4; 2 D5 1/4; 3 r 1/8; 3+1/8 E5 1/4; 4+1/8 F5~ 1/8"
    assert bars(score)[1] == "11: 1 F5 1/8; 1+1/8 G5 1/2; 3+1/8 A5 1/4.~".replace("A5 1/4.~", "A5~ 1/4.")
    assert bars(score)[2].startswith("11: 1 A5 1/8; 1+1/8 r 1/8")


def test_left_takes_the_place_of_what_was_there():
    result = apply_batch(make(FOUR, NEXT), ["shift b1.3 left 1/4"])
    assert bars(result.score)[:2] == ["11: 1 C5 1/4; 2 E5 1/4; 3 F5 1/4; 4 G5~ 1/4", "11: 1 G5 1/4; 2 A5 1/2; 4 r 1/4"]
    assert result.notes == ("1 note or chord before b1.3 gave way",)


@pytest.mark.parametrize("place, back, length", [("b1.3", "b1.4", "1/4"), ("b1.2", "b1.2+1/8", "1/8"), ("b2", "b3.2", "5/4")])
def test_right_and_then_left_is_nothing(place, back, length):
    score = make(FOUR, NEXT, bars=4)
    assert show(after(score, f"shift {place} right {length}", f"shift {back} left {length}")) == show(score)


def test_a_held_note_keeps_its_length_and_gives_way_to_a_note():
    held = make("write b1 | 11: 1 C5 1", NEXT)
    assert bars(after(held, "shift b1.3 right 1/2"))[:2] == ["11: 1 C5 1", "11: 1 r 1/2; 3 G5 1/2"]
    assert bars(after(held, "shift b2 left 1/2"))[:2] == ["11: 1 C5 1/2; 3 G5 1/2", "11: 1 A5 1/2; 3 r 1/2"]


def test_a_note_that_starts_in_the_time_taken_loses_only_that_time():
    score = make("write b1 | 11: 1 C5 1/4; 2 D5 1/2.", NEXT)
    assert bars(after(score, "shift b1.3 left 1/4"))[0] == "11: 1 C5 1/4; 2 D5 1/2; 4 G5~ 1/4"


def test_bars_come_at_the_end_when_notes_need_them():
    result = apply_batch(make(FOUR, NEXT, "barline b2 final", bars=2), ["shift b2.3 right 1"])
    assert len(result.score.bars) == 3 and [b.barline for b in result.score.bars] == ["regular", "regular", "final"]
    assert "1 bar added at the end" in result.notes


def test_a_short_last_bar_becomes_full():
    score = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",)), [
        FOUR, NEXT, "add pickup 1/4", "write b2 | 11: 1 G5 1/2; 3 A5 1/4; 4 r 1/4", "bar b2 length 3/4"]).score
    assert bars(after(score, "shift b2.3 right 1/4"))[-1] == "11: 1 G5 1/2; 3 r 1/4; 4 A5 1/4"


def test_the_signs_of_the_notes_go_with_them():
    score = make(FOUR, NEXT, "slur b1.3 b2.1", "dyn b1.3 f", "cresc b1.3 b2.1", "text b2.3 dolce", "chord symbol b2 G", "mark b2.3 ferm",
                 'lyrics b1.1 "one two three four"')
    p = after(score, "shift b1.3 right 1/4").parts[0]
    q = score.quarters
    assert [(s.kind, q(s.start), q(s.end)) for s in p.spans if s.kind == "slur"] == [("slur", 3, 5)]
    assert {(d.kind, q(d.at)) for d in p.directions} == {("dynamic", 3), ("text", 7), ("chord", 5)}
    assert [q(e.onset) for e in p.events if e.marks] == [7] and [q(e.onset) for e in p.events if e.lyrics] == [0, 1, 3, 4]


def test_the_bars_keep_what_belongs_to_them():
    score = make(FOUR, NEXT, "key b2 D", "rehearsal b2 A", "repeat b1-b2")
    moved = after(score, "shift b1.2 right 1/4")
    assert (moved.keys, moved.rehearsal, [b.repeat_end for b in moved.bars]) == (score.keys, score.rehearsal, [b.repeat_end for b in score.bars])


def test_what_holds_on_still_holds():
    score = make(FOUR, NEXT, "dyn b1.1 p", "dyn b1.2 f", "clef b1.2 alto", "tempo b1 60", "tempo b2 90")
    left = after(score, "shift b2 left 1")
    q = score.quarters
    assert [(q(d.at), d.value) for d in left.parts[0].directions] == [(0, "f")]
    assert left.parts[0].clef_at(1, 0) == "alto" or left.parts[0].clefs[-1][2] == "alto"
    assert [(q(t.at), t.bpm) for t in left.tempos] == [(0, 90)]


def test_one_voice_alone():
    score = make("write b1 | R1: 1 C5 1/2; 3 D5 1/2 | R2: 1 E4 1/2; 3 F4 1/2 | L1: 1 C3 1/2; 3 D3 1/2", "dyn R/b1.3 f", "tempo b1.3 90", parts=("piano",))
    result = apply_batch(score, ["shift R2/b1.3 right 1/4"])
    assert bars(result.score)[0] == "R1: 1 C5 1/2; 3 D5 1/2 | R2: 1 E4 1/2; 3 r 1/4; 4 F4~ 1/4 | L1: 1 C3 1/2; 3 D3 1/2"
    assert result.score.parts[0].directions == score.parts[0].directions and result.score.tempos == score.tempos
    assert any("stay where they are" in x for x in result.notes)


def test_one_part_alone():
    score = make("write b1 | violin.11: 1 C5 1/2; 3 D5 1/2 | cello.11: 1 C3 1/2; 3 D3 1/2", "tempo b1.3 90", parts=("violin", "cello"))
    moved = after(score, "shift violin/b1.3 left 1/4")
    assert moved.part("cello") == score.part("cello") and moved.tempos == score.tempos
    assert [score.quarters(e.onset) for e in moved.part("violin").events if e.heads] == [0, 1]


def test_notes_that_a_bar_line_had_cut_are_one_again():
    score = make("write b1 | 11: 1 C5 1/2.; 4 D5~ 1/4", "write b2 | 11: 1 D5 1/4; 2 E5 1/2.")
    assert bars(after(score, "shift b1.4 left 1/4"))[:2] == ["11: 1 C5 1/2; 3 D5 1/2", "11: 1 E5 1/2.; 4 r 1/4"]


def test_tuplets_go_whole_or_not_at_all():
    score = make("write b1 | 11: 1 C5 1/4; 2 D5 1/12; 2+1/12 E5 1/12; 2+1/6 F5 1/12; 3 G5 1/2")
    assert "3 D5 1/12; 3+1/12 E5 1/12; 3+1/6 F5 1/12" in bars(after(score, "shift b1.2 right 1/4"))[0]
    with pytest.raises(EditError, match="would cross a bar line"):
        after(score, "shift b1.2 right 5/8")
    with pytest.raises(EditError, match="would be cut in two"):
        after(score, "shift b1.2+1/12 right 1/4")


def test_a_file_keeps_the_result(tmp_path):
    score = after(make(FOUR, NEXT, "slur b1.3 b2.1"), "shift b1.2 right 3/8")
    path = tmp_path / "a.musicxml"
    path.write_text(to_musicxml(score), encoding="utf-8")
    assert show(read_musicxml(path)[0]) == show(score)


@pytest.mark.parametrize("command, words", [
    ("shift b1.3 up 1/4", "right|left"), ("shift b1.3 right", "right|left"), ("shift b1.2 left 1/2", "only 1/4 before"),
    ("shift b3 right 1/4", "nothing moves"), ("shift b1.3 right 0/4", "above 0|bad length")])
def test_refusals(command, words):
    with pytest.raises(EditError, match=words):
        after(make(FOUR, NEXT), command)


def test_a_staff_needs_its_part():
    score = make("write b1 | piano.R1: 1 C5 1", parts=("piano", "violin"))
    with pytest.raises(EditError, match="name the part"):
        after(score, "shift R/b1 right 1/4")


def test_music_without_a_meter_is_refused():
    with pytest.raises(EditError, match="has no meter"):
        after(make(FOUR, NEXT, "meter b3 free"), "shift b1.3 right 1/4")


def kinds(result):
    return [(s.kind, float(result.score.quarters(s.start)), float(result.score.quarters(s.end))) for s in result.score.parts[0].spans]


HALVES = "write 11 b1: C5/1 | D5/1 | E5/4 F5/2."


def test_a_tremolo_over_a_bar_line_that_does_not_move():
    after = apply_batch(score_of(HALVES, "tremolo b1.1 b2.1 3"), ["shift b3.2 right 1/4"])
    assert kinds(after) == [("tremolo", 0, 4)] and not any("tremolo" in x for x in after.notes)


def test_a_tremolo_that_moves_whole_or_in_pieces():
    before = score_of("write 11 b1: C5/2 D5", "tremolo b1.1 b1.3 3")
    assert kinds(apply_batch(before, ["shift b1 right 1/2"])) == [("tremolo", 2, 4)]
    after = apply_batch(before, ["shift b1 right 1/4"])
    assert not kinds(after) and any("tremolo" in x for x in after.notes) and not errors(validate(after.score))


def test_words_over_the_time_that_is_taken_are_named():
    after = apply_batch(score_of("write 11 b1: C5/4 D5 E5 F5 | G5/1", 'text b1.4 "arco"', "chord symbol b1.4 Dm7"), ["shift b2 left 1/4"])
    said = " ".join(after.notes)
    assert "arco at b1.4" in said and "Dm7 at b1.4" in said and not after.score.parts[0].directions
