"""Additive meter groups: a meter such as 3+2+3/8 keeps its written beat grouping.

`Meter.groups` records the additive groups (empty for a meter of one group); the numerator is
their sum. The grouping survives clefcore/1, MusicXML and the review tools, and it drives the
printed beaming. Written and performed duration are unchanged: the bar is still `numerator`
beats long and the pulse is still the beat unit.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pytest

from clefcore.editing.cleftext import show
from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.review.compare import compare
from clefcore.review.describe import describe
from clefcore.score.model import from_dict, new_score, to_dict
from clefcore.score.pitch import MusicError, parse_key, parse_meter


def _score(meter="3+2+3/8", commands=("write b1 | 11: 1 C4 1/8; 2 D4 1/8; 3 E4 1/8; 4 F4 1/8; "
                                      "5 G4 1/8; 6 A4 1/8; 7 B4 1/8; 8 C5 1/8",), bars=1):
    return apply_batch(new_score(parse_meter(meter), parse_key("C"), bars, ("violin",)),
                       list(commands)).score


# ---- parsing -----------------------------------------------------------------------------------

def test_additive_meter_keeps_its_groups():
    m = parse_meter("3+2+3/8")
    assert (m.numerator, m.denominator, m.groups) == (8, 8, (3, 2, 3))
    assert m.text == "3+2+3/8"
    assert m.length == 4 and m.beat == m.pulse == 0.5


def test_two_group_additive_meter():
    m = parse_meter("3+2/8")
    assert (m.numerator, m.groups, m.text) == (5, (3, 2), "3+2/8")


@pytest.mark.parametrize("text,groups", [("4/4", ()), ("3/4", ()), ("6/8", ()), ("C", ()), ("C|", ())])
def test_a_meter_of_one_group_has_no_groups(text, groups):
    assert parse_meter(text).groups == groups


@pytest.mark.parametrize("text", ["0/4", "3+0/8", "x/4", "3++2/8", "3+2/3", "4/4/4"])
def test_bad_meters_are_refused(text):
    with pytest.raises(MusicError):
        parse_meter(text)


def test_additive_meter_text_round_trips_through_parse():
    assert parse_meter(parse_meter("3+2+3/8").text).groups == (3, 2, 3)


# ---- serialization -----------------------------------------------------------------------------

def test_groups_survive_clefcore_1():
    s = _score()
    back = from_dict(to_dict(s))
    assert back.meter_at(0).groups == (3, 2, 3)
    assert back.meter_at(0).text == "3+2+3/8"


def test_a_simple_meter_writes_no_groups_key():
    d = to_dict(_score(meter="4/4", commands=("write b1 | 11: 1 C4 1",)))
    assert "groups" not in d["meters"][0]


# ---- MusicXML ----------------------------------------------------------------------------------

def _export(tmp_path, s):
    out = tmp_path / "t.musicxml"
    out.write_text(to_musicxml(s), encoding="utf-8")
    return out


def test_musicxml_writes_the_additive_groups(tmp_path):
    xml = to_musicxml(_score())
    assert "<beats>3+2+3</beats>" in xml


def test_musicxml_round_trips_the_groups(tmp_path):
    back, report = read_musicxml(_export(tmp_path, _score()))
    assert report.not_represented == {}
    assert back.meter_at(0).groups == (3, 2, 3)
    assert back.meter_at(0).text == "3+2+3/8"
    assert back.quarters(back.bars[0].length) == 4


def test_musicxml_does_not_report_additive_beats_as_combined(tmp_path):
    _, report = read_musicxml(_export(tmp_path, _score()))
    assert not any("additive" in n for n in report.notes)


def test_musicxml_beams_by_the_additive_groups(tmp_path):
    root = ET.parse(_export(tmp_path, _score())).getroot()
    beams = [b.text for b in root.iter("beam")]
    # 3+2+3: a group of three (begin, continue, end), a group of two (begin, end), then three
    assert beams == ["begin", "continue", "end", "begin", "end", "begin", "continue", "end"]


# ---- the meter command -------------------------------------------------------------------------

def test_meter_command_accepts_an_additive_meter():
    s = new_score(parse_meter("4/4"), parse_key("C"), 1, ("violin",))
    s = apply_batch(s, ["meter b1 3+2/8"]).score
    assert s.meter_at(0).groups == (3, 2)
    assert s.quarters(s.bars[0].length) == 2.5


# ---- review tools ------------------------------------------------------------------------------

def test_describe_names_an_additive_meter():
    assert "3+2+3/8 time" in describe(_score())


def test_compare_sees_the_written_grouping():
    a = _score()
    b = _score(meter="8/8")  # the same bar, but without the additive grouping
    assert compare(a, b)["structure"]  # the meters differ in text


# ---- the bar is laid out and shown -------------------------------------------------------------

def test_show_lays_out_an_additive_bar():
    text = show(_score())
    assert "C4" in text and "C5" in text


def test_the_bar_is_as_long_as_the_sum_of_its_groups():
    s = _score()
    assert s.quarters(s.bars[0].length) == 8 * 0.5  # eight eighths

def test_mixed_beat_units_match_their_actual_duration(tmp_path):
    from clefcore.formats.midi import to_midi
    path = tmp_path / "mixed.musicxml"
    xml = to_musicxml(new_score(parse_meter("1+4/8"), parse_key("C"), 2, ("violin",)))
    path.write_text(xml.replace("<beats>1+4</beats><beat-type>8</beat-type>",
                                "<beats>1</beats><beat-type>8</beat-type>"
                                "<beats>2</beats><beat-type>4</beat-type>"), encoding="utf-8")
    score, report = read_musicxml(path)
    assert score.meter_at(0).text == "1+4/8" and score.quarters(score.end) == 5
    assert any("composite meter" in note for note in report.notes)
    path.write_text(to_musicxml(score), encoding="utf-8")
    assert to_midi(score) == to_midi(read_musicxml(path)[0])


def test_unpaired_beat_units_are_reported(tmp_path):
    path = tmp_path / "invalid.musicxml"
    path.write_text(to_musicxml(_score()).replace("<beat-type>8</beat-type>", ""), encoding="utf-8")
    _, report = read_musicxml(path)
    assert any("invalid meter" in x for x in report.altered)
