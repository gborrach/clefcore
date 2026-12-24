"""Bars: inserting anywhere, bars left out of the count, changes that happen at bar lines."""
from __future__ import annotations

from pathlib import Path

import pytest

from clefcore.editing.cleftext import show_marks
from clefcore.editing.edit import EditError, apply_batch, same_music
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import dumps, loads, to_document
from clefcore.score.model import from_dict, to_dict

from helpers import MELODY, edited, empty, song


def _score(bars=4):
    s = empty(bars=bars, parts=("piano",))
    return apply_batch(s, ["write b1 | R1: 1 C5 1", "write b2 | R1: 1 D5 1"]).score


def test_insert_bars_anywhere():
    s = _score()
    first = apply_batch(s, ["insert bars 1 before b1"]).score
    assert len(first.bars) == 5 and first.parts[0].events[0].heads == () and any(
        e.heads and e.heads[0].pitch.name == "C5" and first.bar_of(e.onset) == 1 for e in first.parts[0].events)
    end = apply_batch(s, ["insert bars 3 at end"]).score
    assert len(end.bars) == 7 and [b.number for b in end.bars] == list(range(1, 8))
    assert same_music(apply_batch(s, ["insert bars 3 after b4"]).score, end)


def test_changes_at_bar_lines_refuse_a_beat():
    s = _score()
    for command in ("key b2.3 D", "meter b2.1 3/4", "rehearsal b2.2 A", "barline b2.4 double"):
        with pytest.raises(EditError, match="at a bar line"):
            apply_batch(s, [command])


def test_a_bar_left_out_of_the_count(tmp_path):
    s = apply_batch(_score(6), ["bar b3 length 1/2", "bar b3 count off"]).score
    assert [b.counted for b in s.bars] == [True, True, False, True, True, True]
    assert s.printed_numbers() == [1, 2, None, 3, 4, 5]
    assert "bar b3 count off" in show_marks(s)
    xml = to_musicxml(s)
    assert '<measure number="3" implicit="yes"' in xml and '<measure number="4" text="3"' in xml
    path = tmp_path / "count.musicxml"
    path.write_text(xml, encoding="utf-8")
    again, _ = read_musicxml(path)
    assert same_music(s, again)
    assert same_music(s, from_dict(to_dict(s))) and same_music(s, loads(dumps(to_document(s))))
    back = apply_batch(s, ["bar b3 count on"]).score
    assert back.printed_numbers() == [1, 2, 3, 4, 5, 6]
    with pytest.raises(EditError):
        apply_batch(s, ["bar b3 count maybe"])


def test_part_extraction(tmp_path):
    from clefcore.interface import ops
    path = str(tmp_path / "q.clef")
    ops.new(path, bars=2, parts="violin,clarinet-bb,cello")
    ops.edit(path, ["group violin cello bracket", "write b1 | clarinet.11: 1 D5 1"])
    out = tmp_path / "two.musicxml"
    ops.export(path, str(out), parts="clarinet,cello")
    two, _ = read_musicxml(out)
    assert [p.id for p in two.parts] == ["clarinet", "cello"] and two.groups == ()
    assert two.parts[0].instrument == "clarinet-bb"
    files = ops.export(path, str(tmp_path / "part.mid"), each=True)["files"]
    assert [Path(f).name for f in files] == ["part-violin.mid", "part-clarinet.mid", "part-cello.mid"]
    with pytest.raises(ops.ClefcoreError, match="no part 'viola'"):
        ops.export(path, str(out), parts="viola")


def test_structure_round_trips_as_commands():
    s = song()
    marks = show_marks(s).splitlines()
    assert marks[:6] == ['group soprano piano bracket "Choir"', "repeat b1-b2 3", "volta b2 1", "volta b3 2 --open",
                         "jump b1 segno", "jump b2 fine"]
    again = edited(empty(meter="3/4", key="F", parts=("soprano", "piano")), MELODY, *marks)
    assert show_marks(again) == show_marks(s) and from_dict(to_dict(again)) == again


def test_structure_follows_inserted_and_deleted_bars():
    s = edited(song(), "insert bars 1 after b1")
    assert "repeat b1-b3 3" in show_marks(s) and "volta b3 1" in show_marks(s) and "jump b5 dc-al-fine" in show_marks(s)
    s2 = edited(s, "delete bars b2")
    assert show_marks(s2) == show_marks(song())


def test_bad_structure_is_rejected():
    for cmd in ("lyrics soprano/b1.1 " + " ".join(["la"] * 20), "group piano soprano", "jump b1 dalsegno",
                "repeat b1-b2 1", "volta b9 1"):
        with pytest.raises(EditError):
            apply_batch(song(), [cmd])
