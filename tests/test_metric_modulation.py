"""Metric modulations: `tempo b9 1/4.=1/4` prints two note values, and its tempo is worked out from the mark before."""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from fractions import Fraction as Q

import pytest

from clefcore.editing.cleftext import show_settings
from clefcore.editing.edit import EditError, apply_batch
from clefcore.editing.merge import three_way
from clefcore.formats.kern import to_kern
from clefcore.formats.midi import read_midi, to_midi
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops
from clefcore.review.describe import describe
from clefcore.review.views import views
from clefcore.score.join import join
from clefcore.score.model import excerpt, from_dict, to_dict
from clefcore.score.unfold import unfold
from clefcore.score.validate import errors, validate

from helpers import empty


def make(*commands, bars=12):
    return apply_batch(empty(bars=bars, parts=("violin",)), commands).score


def marks(score):
    """(bar, beats a minute, unit, old unit, own) of each mark."""
    return [(score.bars[score.bar_of(t.at)].number, t.bpm, t.unit, t.old_unit, t.own) for t in score.tempos]


START = "tempo b1 60 1/4."


@pytest.mark.parametrize("first, command, bpm, unit", [
    ("tempo b1 60 1/4.", "tempo b9 1/4.=1/4", 60, 1), ("tempo b1 90 1/4", "tempo b9 1/4.=1/4", 60, 1), ("tempo b1 60 1/4", "tempo b9 1/4=1/4.", 60, Q(3, 2)),
    ("tempo b1 120 1/4", "tempo b9 1/8=1/8", 240, Q(1, 2)), ("tempo b1 100 1/2", "tempo b9 1/4=1/2", 200, 2), ("tempo b1 77 1/4", "tempo b9 1/4..=1/4", 44, 1),
    ("rehearsal b1 A", "tempo b9 1/4.=1/4", 80, 1)])
def test_the_new_tempo_comes_from_the_old_one(first, command, bpm, unit):
    score = make(first, command)
    assert (score.tempos[-1].bpm, score.tempos[-1].unit) == (bpm, unit) and not errors(validate(score))


def test_it_follows_the_marks_before_it():
    score = make(START, "tempo b5 1/4.=1/4", "tempo b9 1/4=1/8")
    assert [m[1] for m in marks(score)] == [60, 60, 60]
    assert [m[1] for m in marks(apply_batch(score, ["tempo b1 80 1/4."]).score)] == [80, 80, 80]
    assert [m[1] for m in marks(apply_batch(score, ["remove tempo b5"]).score)] == [60, 90]
    assert [m[1] for m in marks(apply_batch(score, ["tempo b3 30"]).score)] == [60, 30, 20, 20]
    assert [(m[0], m[1]) for m in marks(apply_batch(score, ["delete bars b2-b5"]).score)] == [(1, 60), (5, 90)]
    assert [m[1] for m in marks(apply_batch(score, ["remove tempo b1"]).score)] == [80, 80]


def test_a_tempo_of_its_own_stays():
    score = make("tempo b1 72", 'tempo b9 1/4=1/8 144 "Presto"')
    assert marks(score)[1] == (9, 144, Q(1, 2), 1, True) and score.tempos[1].text == "Presto"
    assert marks(apply_batch(score, ["tempo b1 80"]).score)[1][1:] == (144, Q(1, 2), 1, True)
    assert marks(make("tempo b1 72", "tempo b9 1/4=1/8 72"))[1][4] is False              # it says what is worked out


@pytest.mark.parametrize("command", ['tempo b9 1/4.=1/4', 'tempo b9 1/4.=1/4 "L\'istesso tempo"', "tempo b9.3 1/2=1/4.", 'tempo b9 1/4=1/8 144 "Vivo"'])
def test_it_is_written_and_read_everywhere(tmp_path, command):
    score = make(START, command)
    assert from_dict(to_dict(score)) == score
    assert make(*(x for x in show_settings(score).split("\n") if x.startswith("tempo"))).tempos == score.tempos
    xml = to_musicxml(score)
    metronome = list(ET.fromstring(xml).iter("metronome"))[1]
    assert {x.tag for x in metronome} <= {"beat-unit", "beat-unit-dot"} and len(metronome.findall("beat-unit")) == 2
    path = tmp_path / "a.musicxml"
    path.write_text(xml, encoding="utf-8")
    again, report = read_musicxml(path)
    assert report.lossless and again.tempos == score.tempos


def test_playback_and_midi_change_the_tempo(tmp_path):
    notes = "write violin.11 b1: " + " | ".join(["C5/1"] * 12)
    score = make(notes, START, "tempo b9 1/4.=1/4")
    plain = make(notes, START, "tempo b9 60 1/4")
    assert to_midi(score) == to_midi(plain) != to_midi(make(notes, START))
    path = tmp_path / "a.mid"
    path.write_bytes(to_midi(score))
    assert [round(float(t.bpm * t.unit)) for t in read_midi(path)[0].tempos] == [90, 60]
    assert to_kern(score) == to_kern(plain)


def test_the_views_name_both_values():
    score = make(START, "tempo b9 1/4.=1/4")
    assert "Tempo dotted quarter of before equals quarter, played at 60" in describe(score)
    for view in ("notation", "graphics"):
        found = views(score, (view,))[view]
        assert '"old_unit": "1/4."' in json.dumps(found)


def test_an_excerpt_starts_with_an_ordinary_mark():
    score = make(START, "tempo b5 1/4.=1/4", "tempo b9 1/4=1/8", "tempo b11 1/8=1/4 100")
    assert marks(excerpt(score, 6, 9)) == [(6, 60, 1, None, False), (9, 60, Q(1, 2), 1, False)]
    assert marks(excerpt(score, 9, 12)) == [(9, 60, Q(1, 2), None, False), (11, 100, 1, Q(1, 2), True)]


def test_repeats_written_out_play_the_same_tempo_again():
    score = make(START, "tempo b3 1/4.=1/4", "repeat b2-b4", bars=5)
    long = unfold(score)[0]
    assert [t.bpm * t.unit for t in long.tempos] == [90, 60, 60] and not errors(validate(long))
    assert [t.old_unit for t in long.tempos] == [None, Q(3, 2), None]


def test_join_and_merge_work_the_tempo_out_again():
    a, b = make(START, bars=2), make("tempo b2 1/4.=1/4", bars=2)
    assert marks(join(a, b).score) == [(1, 60, Q(3, 2), None, False), (4, 60, 1, Q(3, 2), False)]
    base = make(START, "tempo b9 1/4.=1/4")
    mine, yours = apply_batch(base, ["tempo b5 90 1/4."]).score, apply_batch(base, ["dyn b9.1 p"]).score
    merged = three_way(base, mine, yours).score
    assert [m[1] for m in marks(merged)] == [60, 90, 90] and not errors(validate(merged))


def test_a_sign_that_repeats_the_tempo_stays():
    """1/4=1/4 changes nothing in the tempo, and tells the player so."""
    score = make("tempo b1 60", "tempo b5 1/4=1/4", "tempo b9 1/4=1/4")
    assert len(score.tempos) == 3


def test_find_and_diff_name_it(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=10, parts="violin", tempo="60 1/4.")
    assert ops.edit(path, ["tempo b9 1/4.=1/4"], diff=True)["diff"]["marks_added"] == ["tempo b9.1 1/4.=1/4"]
    assert "1/4.=1/4 (60 per 1/4)" in str(ops.find(path, kind="tempo")) and "1/4.=1/4 (60 per 1/4)" in str(ops.info(path)["tempos"])
    answer = ops.edit(path, ["tempo b1 80 1/4."], diff=True, only_bars="b1")
    assert answer["bars"] == [1] and answer["diff"]["marks_added"] == ["tempo b1.1 80 1/4."]


@pytest.mark.parametrize("command, says", [
    ("tempo b9 1/4.=1/5", "bad metric modulation"), ("tempo b9 =1/4", "bad metric modulation"), ("tempo b9 1/4=", "bad metric modulation"),
    ("tempo b9 1/4=1/4=1/4", "bad metric modulation"), ("tempo b9 1/4=x", "bad metric modulation"), ("tempo b9 5/16=1/4", "bad metric modulation"),
    ("tempo b9 1/4=1/8 --hidden", "prints two note values"), ('tempo b9 1/4=1/8 --shown "c. 60"', "prints two note values"),
    ("tempo b9 1/4=1/8 0", "from 1 to 10000"), ("tempo b9 1/64=1", "from 1 to 10000")])
def test_refusals(command, says):
    with pytest.raises(EditError, match=says):
        make("tempo b1 400 1/2", command)


def file(second, sound="", first="<per-minute>60</per-minute>", before="", after=""):
    words = lambda x: f"<direction-type><words>{x}</words></direction-type>" if x else ""  # noqa: E731
    bar = "<note><rest/><duration>4</duration></note></measure>"
    return ("<score-partwise><part-list><score-part id='P1'><part-name>Violin</part-name></score-part></part-list><part id='P1'><measure number='1'>"
            "<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes><direction><direction-type><metronome>"
            f"<beat-unit>quarter</beat-unit>{first}</metronome></direction-type></direction>{bar}<measure number='2'><direction>{words(before)}<direction-type>{second}"
            f"</direction-type>{words(after)}" + (f"<sound tempo='{sound}'/>" if sound else "") + f"</direction>{bar}</part></score-partwise>")


TWO = "<metronome{}><beat-unit>quarter</beat-unit><beat-unit>eighth</beat-unit></metronome>"
PARENTHESES = {"note values of a metronome mark in parentheses": [2]}


@pytest.mark.parametrize("text, expected, label, lost, notes", [
    (file(TWO.format("")), (60, False), "", {}, 0), (file(TWO.format(""), "30"), (60, False), "", {}, 0), (file(TWO.format(""), "30.4"), (60, False), "", {}, 0),
    (file(TWO.format(""), "120"), (240, True), "", {}, 1), (file(TWO.format(""), "0"), (60, False), "", {}, 0),
    (file(TWO.format(""), before="Lento"), (60, False), "Lento", {}, 0),
    (file(TWO.format(" parentheses='yes'")), (60, False), "", PARENTHESES, 0), (file(TWO.format(""), before="Tempo I (", after=")"), (60, False), "Tempo I", PARENTHESES, 0),
    (file(TWO.format(""), before="[", after="]"), (60, False), "", PARENTHESES, 0)])
def test_marks_of_files(tmp_path, text, expected, label, lost, notes):
    path = tmp_path / "a.musicxml"
    path.write_text(text, encoding="utf-8")
    score, report = read_musicxml(path)
    assert marks(score)[1] == (2, expected[0], Q(1, 2), 1, expected[1]) and score.tempos[1].text == label
    assert report.not_represented == lost and sum("metric modulation" in x for x in report.notes) == notes and not errors(validate(score))


def test_what_is_no_modulation_is_reported(tmp_path):
    path = tmp_path / "a.musicxml"
    for inside, name in (("<beat-unit>quarter</beat-unit><beat-unit-tied><beat-unit>eighth</beat-unit></beat-unit-tied><beat-unit>half</beat-unit>", "metronome with two note values"),
                         ("<beat-unit>long</beat-unit><beat-unit>32nd</beat-unit><beat-unit-dot/>", "metronome with two note values"),
                         ("<beat-unit>quarter</beat-unit><beat-unit>256th</beat-unit>", "metronome with two note values"),
                         ("<metronome-note><metronome-type>eighth</metronome-type></metronome-note>", "metronome-note (unknown)")):
        path.write_text(file(f"<metronome>{inside}</metronome>"), encoding="utf-8")
        score, report = read_musicxml(path)
        assert len(score.tempos) == 1 and name in report.not_represented and not errors(validate(score))
