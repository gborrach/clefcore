"""Measure-repeat signs: a visual repeat of one or more measures within a part.

`Part.repeats` records `(bar index, number of bars)` for each measure-repeat sign. The sign is
purely visual: the music stays written out in full, so written and performed duration are
unchanged. It survives clefcore/1, MusicXML and excerpts, and it is distinct from the score-wide
playback repeats (`Bar.repeat_start`/`repeat_end`), which expand on playback.
"""
from __future__ import annotations

import re
from dataclasses import replace

import pytest

from clefcore.editing.cleftext import show
from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.model import excerpt, from_dict, new_score, to_dict
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate


def _score(bars=4):
    s = new_score(parse_meter("4/4"), parse_key("C"), bars, ("flute",))
    return apply_batch(s, [f"write b{b} | 11: 1 C4 1/4; 2 D4 1/4; 3 E4 1/4; 4 F4 1/4"
                           for b in range(1, bars + 1)]).score


def _with_repeat(s, repeats):
    return s.with_part(replace(s.parts[0], repeats=repeats))


def _export(tmp_path, s):
    out = tmp_path / "t.musicxml"
    out.write_text(to_musicxml(s), encoding="utf-8")
    return out


# ---- the model ----------------------------------------------------------------------------------

def test_a_new_part_has_no_measure_repeats():
    assert _score().parts[0].repeats == ()


def test_a_measure_repeat_records_its_bar_and_span():
    s = _with_repeat(_score(), ((1, 2),))
    assert s.parts[0].repeats == ((1, 2),)
    assert not errors(validate(s))


# ---- MusicXML ----------------------------------------------------------------------------------

def test_musicxml_writes_a_start_and_a_stop(tmp_path):
    xml = to_musicxml(_with_repeat(_score(), ((1, 2),)))
    # the repeat covers bars 2-3: a start of 2 at bar 2, a stop at bar 4
    assert '<measure-style><measure-repeat type="start">2</measure-repeat></measure-style>' in xml
    assert '<measure-style><measure-repeat type="stop"/></measure-style>' in xml


def test_a_repeat_to_the_end_of_the_part_writes_no_stop(tmp_path):
    xml = to_musicxml(_with_repeat(_score(), ((2, 2),)))   # bars 3-4, the last two
    assert xml.count('type="start"') == 1
    assert 'type="stop"' not in xml


def test_musicxml_round_trips_a_measure_repeat(tmp_path):
    s = _with_repeat(_score(), ((1, 2),))
    back, report = read_musicxml(_export(tmp_path, s))
    assert report.lossless
    assert back.parts[0].repeats == ((1, 2),)


def test_musicxml_round_trips_a_repeat_to_the_end(tmp_path):
    s = _with_repeat(_score(), ((2, 2),))
    back, report = read_musicxml(_export(tmp_path, s))
    assert report.lossless
    assert back.parts[0].repeats == ((2, 2),)


def test_musicxml_round_trips_two_repeats(tmp_path):
    s = _with_repeat(_score(), ((0, 2), (2, 2)))
    back, report = read_musicxml(_export(tmp_path, s))
    assert report.lossless
    assert back.parts[0].repeats == ((0, 2), (2, 2))


def _raw(measures):
    return ('<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1">'
            '<part-name>Flute</part-name></score-part></part-list><part id="P1">' + measures +
            '</part></score-partwise>')


def _measure(n, style=""):
    return (f'<measure number="{n}"><attributes><divisions>1</divisions>'
            f'<time><beats>4</beats><beat-type>4</beat-type></time>'
            f'<clef><sign>G</sign><line>2</line></clef>{style}</attributes>'
            f'<note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration>'
            f'<voice>1</voice><type>whole</type></note></measure>')


_START = '<measure-style><measure-repeat type="start">{}</measure-repeat></measure-style>'
_STOP = '<measure-style><measure-repeat type="stop"/></measure-style>'


def test_an_empty_start_text_takes_its_span_from_the_stop(tmp_path):
    xml = _raw(_measure(1, _START.format("")) + _measure(2) + _measure(3, _STOP))
    path = tmp_path / "t.musicxml"
    path.write_text(xml, encoding="utf-8")
    s, report = read_musicxml(path)
    assert report.lossless
    assert s.parts[0].repeats == ((0, 2),)


def test_a_stop_truncates_a_longer_declared_span(tmp_path):
    xml = _raw(_measure(1, _START.format("4")) + _measure(2) + _measure(3, _STOP))
    path = tmp_path / "t.musicxml"
    path.write_text(xml, encoding="utf-8")
    s, _ = read_musicxml(path)
    assert s.parts[0].repeats == ((0, 2),)


def test_a_start_with_no_stop_runs_to_the_end_of_the_part(tmp_path):
    xml = _raw(_measure(1, _START.format("")) + _measure(2) + _measure(3) + _measure(4))
    path = tmp_path / "t.musicxml"
    path.write_text(xml, encoding="utf-8")
    s, _ = read_musicxml(path)
    assert s.parts[0].repeats == ((0, 4),)


# ---- serialization ----------------------------------------------------------------------------

def test_measure_repeats_survive_clefcore_1():
    s = _with_repeat(_score(), ((1, 2),))
    assert from_dict(to_dict(s)).parts[0].repeats == ((1, 2),)


def test_a_part_without_repeats_writes_no_key():
    assert "repeats" not in to_dict(_score())["parts"][0]


# ---- excerpts ----------------------------------------------------------------------------------

def test_an_excerpt_re_indexes_a_measure_repeat():
    s = _with_repeat(_score(), ((1, 2),))          # bars 2-3
    assert excerpt(s, 2, 3).parts[0].repeats == ((0, 2),)   # the whole excerpt


def test_an_excerpt_clips_a_measure_repeat_to_its_range():
    s = _with_repeat(_score(), ((1, 2),))          # bars 2-3
    assert excerpt(s, 3, 4).parts[0].repeats == ((0, 1),)   # only bar 3 is inside


def test_an_excerpt_drops_a_measure_repeat_outside_its_range():
    s = _with_repeat(_score(), ((0, 1),))          # bar 1
    assert excerpt(s, 2, 4).parts[0].repeats == ()


# ---- the sign is visual only --------------------------------------------------------------------

def test_a_measure_repeat_leaves_the_written_music_alone():
    plain, marked = _score(), _with_repeat(_score(), ((1, 2),))
    assert show(plain) == show(marked)
    assert [e.onset for e in plain.parts[0].events] == [e.onset for e in marked.parts[0].events]
    assert plain.quarters(plain.bars[0].length) == marked.quarters(marked.bars[0].length) == 4


def test_a_measure_repeat_is_kept_by_a_later_edit():
    s = apply_batch(_with_repeat(_score(), ((1, 2),)), ["pitch b1.1:C4 D4"]).score
    assert s.parts[0].repeats == ((1, 2),)


# ---- the acceptance case ------------------------------------------------------------------------

def test_a_repeated_measure_round_trips_in_its_original_position(tmp_path):
    # a 3+2+3/8 bar repeated twice, as the issue asks: the grouping, the durations and the repeat
    # sign all survive, and the sign stays where it was
    from clefcore.score.pitch import parse_meter
    s = apply_batch(new_score(parse_meter("3+2+3/8"), parse_key("C"), 2, ("violin",)),
                    ["write b1 | 11: 1 C4 1/8; 2 D4 1/8; 3 E4 1/8; 4 F4 1/8; 5 G4 1/8; 6 A4 1/8; "
                     "7 B4 1/8; 8 C5 1/8",
                     "write b2 | 11: 1 D4 1/8; 2 E4 1/8; 3 F4 1/8; 4 G4 1/8; 5 A4 1/8; 6 B4 1/8; "
                     "7 C5 1/8; 8 D5 1/8"]).score
    s = s.with_part(replace(s.parts[0], repeats=((0, 2),)))
    back, report = read_musicxml(_export(tmp_path, s))
    assert report.lossless
    assert back.meter_at(0).text == "3+2+3/8"
    assert back.parts[0].repeats == ((0, 2),)
    assert show(back) == show(s)
    assert back.quarters(back.bars[0].length) == s.quarters(s.bars[0].length) == 4