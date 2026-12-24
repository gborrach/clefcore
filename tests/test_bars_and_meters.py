"""Bars that come and go, pickups, and changes of meter."""
import pytest

from clefcore.interface import ops
from clefcore.editing.cleftext import show
from clefcore.editing.edit import EditError, apply_batch
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate

from helpers import edited, empty, melody


def test_bars_extend_on_write(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=1, parts="flute")
    ops.write(path, "b3 | 11: 1 C5 1")
    assert ops.info(path)["bar_count"] == 3


def test_add_pickup():
    s = edited(melody(), "tempo b1 100", "add pickup 1/4")
    assert s.bars[0].number == 0 and s.bars[0].length == 1 and s.bars[1].number == 1
    assert show(s, 0, 1).splitlines() == ["b0 | 11: 4 R 1/4", "b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2"]
    assert s.tempos[0].at == 0
    with pytest.raises(EditError):
        apply_batch(s, ["add pickup 1/4"])


def test_a_pickup_is_deleted_and_added_again():
    p = edited(new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",)), "add pickup 1/4", "delete bars b0")
    assert p.bars[0].number == 1
    edited(p, "add pickup 1/4")


def test_short_bars_anywhere():
    from clefcore.editing.edit import EditError, apply_batch
    from clefcore.score.model import new_score
    from clefcore.score.pitch import parse_key, parse_meter
    from clefcore.score.validate import errors, validate
    s = new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin",))
    s = apply_batch(s, ["write b2 11: 1 C5 1/2; 3 D5 1/4", "write b3 11: 1 E5 1", "bar b2 length 3/4"]).score
    assert not errors(validate(s)) and [b.length for b in s.bars] == [4, 3, 4]
    assert s.parts[0].events[-1].onset == 7                      # bar 3 moved back a quarter
    try:
        apply_batch(s, ["bar b2 length 1/4"])
    except EditError as exc:
        assert "holds notes" in str(exc)
    else:
        raise AssertionError("cutting a note should be refused")
    back = apply_batch(s, ["bar b2 length full"]).score
    assert [b.length for b in back.bars] == [4, 4, 4] and not errors(validate(back))


def _refusal(score, command):
    try:
        apply_batch(score, [command])
    except EditError as exc:
        return str(exc)
    raise AssertionError(f"{command} should be refused")


def test_meter_change_rebars_written_bars():
    base = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 3, ("piano",)),
                       ["write b1 R1: 1 C5 1/2; 3 D5 1/2", "write b2 R1: 1 E5 1", "write b3 L1: 1 C3 1",
                        'lyrics R1/b1.1 "one two three"']).score
    s3 = apply_batch(base, ["meter b1 3/4"]).score
    assert not errors(validate(s3))
    assert [b.length for b in s3.bars] == [3, 3, 3, 3]                 # 12 quarters, no pad
    text = show(s3)
    assert "b1 | R1: 1 C5 1/2; 3 D5~ 1/4" in text and "b2 | R1: 1 D5 1/4; 2 E5~ 1/2" in text, text
    assert [x.text for e in s3.parts[0].events for x in e.lyrics] == ["one", "two", "three"]
    # back to 4/4: the notes keep their times (the ties stay)
    s4 = apply_batch(s3, ["meter b1 4/4"]).score
    assert not errors(validate(s4)) and [b.length for b in s4.bars] == [4, 4, 4]
    # a pad: 12 quarters in 5/4 make three bars, the last filled with rests
    s5 = apply_batch(base, ["meter b1 5/4"]).score
    assert not errors(validate(s5)) and [b.length for b in s5.bars] == [5, 5, 5]
    # what is attached to a bar moves with its time; in 3/4 quarter 8 is no bar line
    marked = apply_batch(base, ["key b3 G", "barline b2 double"]).score
    assert "of b2" in _refusal(marked, "meter b1 3/4")
    s2 = apply_batch(marked, ["meter b1 2/4"]).score
    assert not errors(validate(s2)) and len(s2.bars) == 6
    assert dict(s2.keys)[4] == parse_key("G") and s2.bars[3].barline == "double"


def test_meter_change_refuses_what_would_fall_inside_a_bar():
    from clefcore.editing.edit import EditError, apply_batch
    from clefcore.score.model import new_score
    from clefcore.score.pitch import parse_key, parse_meter
    s = new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1", "repeat b2-b3"]).score
    assert "start repeat of b2" in _refusal(s, "meter b1 3/4")
    t = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",)),
                    ["write b1 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/4; 4 F5 1/12; 4+1/12 G5 1/12; 4+1/6 A5 1/12"]).score
    assert "tuplet in b1" in _refusal(t, "meter b1 7/8")


def test_meter_keep_bars_preserves_layout_and_boundaries():
    s = edited(melody(), "bar b2 page-break on", "barline b2 double", "meter b3 5/4")
    changed = edited(s, "meter b1 6/4 --keep-bars")
    assert changed.bars == s.bars and changed.parts == s.parts
    assert [changed.meter_at(i).text for i in range(4)] == ["6/4", "6/4", "5/4", "5/4"]
    for bad in ("meter b1 3/4 --keep-bars", "meter b1 6/4 --unknown"):
        with pytest.raises(EditError):
            edited(s, bad)


def test_keep_bars_coalesces_only_the_edited_meter_boundaries(tmp_path):
    from clefcore.formats.musicxml import to_musicxml
    from clefcore.formats.musicxml_reader import read_musicxml

    s = edited(melody(), "meter b2 3/4", "meter b4 4/4")
    for start, expected in [(2, [0]), (3, [0, 1, 2])]:
        changed = edited(s, f"meter b{start} 4/4 --keep-bars")
        assert [i for i, _ in changed.meters] == expected
        path = tmp_path / "meters.musicxml"
        path.write_text(to_musicxml(changed), encoding="utf-8")
        restored, _ = read_musicxml(path)
        assert restored.meters == changed.meters
        assert [restored.quarters(b.start) for b in restored.bars] == [s.quarters(b.start) for b in s.bars]


def test_insert_shifts_note_anchors_but_not_exclusive_ends():
    s = edited(melody(), "write b2 | 11: 1 F5 1", "cresc b1.2 b2.1", "dim b2.1 b3.1",
               "slur b1.2 b2.1")
    changed = edited(s, "insert bars 1 before b2")
    spans = {x.kind: (x.start, x.end) for x in changed.parts[0].spans}
    assert spans["cresc"][1] == changed.bars[1].start
    assert spans["slur"][1] == changed.bars[2].start
    assert spans["dim"] == (changed.bars[2].start, changed.bars[3].start)
    restored = edited(changed, "delete bars b2")
    assert restored.parts[0].spans == s.parts[0].spans
    crossing = edited(melody(), "cresc b1.1 b3.1", "insert bars 1 before b2")
    assert crossing.parts[0].spans[0].end == crossing.bars[3].start


def test_shortening_a_bar_still_moves_its_end():
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",))
    s = edited(s, "dim b1.1 b2.1", "bar b1 length 1/2")
    assert s.parts[0].spans[0].end == s.bars[1].start


def test_bars_insert_delete_copy_and_meter():
    s = edited(empty(bars=2), "write b1 | 11: 1 C5 1", "write b2 | 11: 1 D5 1", "rehearsal b2 A")
    s1 = edited(s, "insert bars 1 after b1")
    assert [line.split(" | ")[1] for line in show(s1).splitlines()] == ["11: 1 C5 1", "11: 1 R 1", "11: 1 D5 1"]
    assert s1.rehearsal == ((2, "A"),)
    s2 = edited(s1, "delete bars b2")
    assert show(s2) == show(s)
    s3 = edited(s, "copy b1 to b4")
    assert show(s3).splitlines()[3] == "b4 | 11: 1 C5 1"
    s4 = edited(s, "insert bars 1 after b2", "meter b3 3/4", "write b3 | 11: 1 E5 1/2.")
    assert s4.bars[2].length == 3 and not errors(validate(s4))
    with pytest.raises(EditError):
        apply_batch(s, ["meter b1 3/4"])
