"""Two-note tremolos: a span that joins two notes of one voice and carries a stroke count.

`tremolo START END [STROKES]` joins two notes; `tremolo ADDRESS STROKES` stays the single-note
mark. Because the tremolo is a span, it survives unrelated edits the way slurs and glissandos do,
and it round-trips through clefcore/1, clefcore/2 and MusicXML.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from clefcore.editing.cleftext import show_marks
from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.interface import ops
from clefcore.score.model import canonical, document, from_dict, new_score
from clefcore.score.pitch import MusicError, parse_key, parse_meter


def _score(commands=("write b1 | 11: 1 C4 1/2; 3 D4 1/2",), parts=("violin",), bars=1):
    return apply_batch(new_score(parse_meter("4/4"), parse_key("C"), bars, parts), list(commands)).score


def _tremolos(s):
    """The two-note tremolo spans of the first part, as (staff, voice, start, end, strokes)."""
    return [(sp.staff, sp.voice, sp.start, sp.end, sp.text) for sp in s.parts[0].spans if sp.kind == "tremolo"]


# ---- the command ------------------------------------------------------------------------------

def test_two_note_tremolo_joins_two_notes():
    s = _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", "tremolo b1.1 b1.3 3"])
    assert _tremolos(s) == [(1, 1, 0, 2, "3")]


@pytest.mark.parametrize("strokes", ["1", "2", "3", "4"])
def test_two_note_tremolo_stroke_counts(strokes):
    s = _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", f"tremolo b1.1 b1.3 {strokes}"])
    assert _tremolos(s) == [(1, 1, 0, 2, strokes)]


def test_two_note_tremolo_defaults_to_three_strokes():
    s = _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", "tremolo b1.1 b1.3"])
    assert _tremolos(s) == [(1, 1, 0, 2, "3")]


def test_single_note_tremolo_is_still_a_mark():
    s = _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", "tremolo b1.1 3"])
    e = next(e for e in s.parts[0].events if e.onset == 0)
    assert "tremolo3" in e.marks
    assert _tremolos(s) == []


@pytest.mark.parametrize("bad", ["5", "0", "x"])
def test_two_note_tremolo_rejects_bad_strokes(bad):
    with pytest.raises(MusicError):
        _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", f"tremolo b1.1 b1.3 {bad}"])


def test_two_note_tremolo_must_end_after_it_starts():
    with pytest.raises(MusicError):
        _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", "tremolo b1.3 b1.1 3"])


def test_two_note_tremolo_rejects_a_non_address_end():
    # three arguments means START END STROKES; a bare "3" is not an address
    with pytest.raises(MusicError):
        _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", "tremolo b1.1 3 3"])


def test_two_note_tremolo_across_voices_is_refused():
    with pytest.raises(MusicError):
        _score(["write b1 | piano.R1: 1 C4 1/2; 3 D4 1/2 | piano.R2: 1 E4 1/2; 3 F4 1/2",
                "tremolo piano.R1/b1.1 piano.R2/b1.3 3"], parts=("piano",))


# ---- show -------------------------------------------------------------------------------------

def test_show_renders_the_command_with_strokes():
    s = _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", "tremolo b1.1 b1.3 2"])
    assert "tremolo 11/b1.1 b1.3 2" in show_marks(s).splitlines()


def test_show_round_trips():
    s = _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", "tremolo b1.1 b1.3 4"])
    line = next(x for x in show_marks(s).splitlines() if x.startswith("tremolo "))
    again = _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", line])
    assert _tremolos(again) == _tremolos(s)


# ---- text formats -----------------------------------------------------------------------------

def test_clefcore1_keeps_the_tremolo():
    s = _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", "tremolo b1.1 b1.3 3"])
    assert canonical(from_dict(document(s))) == canonical(s)
    assert _tremolos(from_dict(document(s))) == [(1, 1, 0, 2, "3")]


def test_clef2_file_round_trips(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=1, parts="violin")
    ops.write(path, "b1 | 11: 1 C4 1/2; 3 D4 1/2")
    ops.edit(path, ["tremolo b1.1 b1.3 3"])
    cleft = str(tmp_path / "s.cleft")
    assert ops.export(path, cleft)["format"] == "cleft"
    back = str(tmp_path / "t.clef")
    assert ops.import_file(cleft, back)["lossless"]
    assert "tremolo 11/b1.1 b1.3 3" in ops.show_text(back, marks=True, long=True)["marks"]


# ---- MusicXML ---------------------------------------------------------------------------------

def _export(tmp_path, s):
    out = tmp_path / "t.musicxml"
    out.write_text(to_musicxml(s), encoding="utf-8")
    return out


def test_musicxml_writes_start_and_stop(tmp_path):
    s = _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", "tremolo b1.1 b1.3 3"])
    root = ET.parse(_export(tmp_path, s)).getroot()
    assert [(t.get("type"), t.text) for t in root.iter("tremolo")] == [("start", "3"), ("stop", "3")]


def test_musicxml_round_trips(tmp_path):
    s = _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", "tremolo b1.1 b1.3 2"])
    back, report = read_musicxml(_export(tmp_path, s))
    assert report.not_represented == {}
    assert _tremolos(back) == [(1, 1, 0, 2, "2")]


def test_musicxml_keeps_the_stroke_count(tmp_path):
    for strokes in ("1", "2", "3", "4"):
        s = _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", f"tremolo b1.1 b1.3 {strokes}"])
        back, _ = read_musicxml(_export(tmp_path, s))
        assert _tremolos(back) == [(1, 1, 0, 2, strokes)]


def test_musicxml_reports_an_unpaired_start(tmp_path):
    s = _score(["write b1 | 11: 1 C4 1/2; 3 D4 1/2", "tremolo b1.1 b1.3 3"])
    xml = to_musicxml(s).replace('type="stop"', 'type="start"')
    (tmp_path / "bad.musicxml").write_text(xml, encoding="utf-8")
    _, report = read_musicxml(tmp_path / "bad.musicxml")
    assert "two-note tremolo without an end" in report.not_represented


# ---- surviving unrelated edits ----------------------------------------------------------------

def test_tremolo_survives_an_unrelated_edit(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=1, parts="violin")
    ops.write(path, "b1 | 11: 1 C4 1/2; 3 D4 1/2")
    ops.edit(path, ["tremolo b1.1 b1.3 3"])
    ops.edit(path, ["slur b1.1 b1.3", "dyn b1.1 p", "mark b1.3 fermata"])
    assert "tremolo 11/b1.1 b1.3 3" in ops.show_text(path, marks=True, long=True)["marks"]


def test_tremolo_moves_with_a_transpose(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=1, parts="violin")
    ops.write(path, "b1 | 11: 1 C4 1/2; 3 D4 1/2")
    ops.edit(path, ["tremolo b1.1 b1.3 3"])
    ops.edit(path, ["transpose b1 up M2"])
    assert "tremolo 11/b1.1 b1.3 3" in ops.show_text(path, marks=True, long=True)["marks"]


# ---- describe ---------------------------------------------------------------------------------

def test_describe_mentions_the_tremolo(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=1, parts="violin")
    ops.write(path, "b1 | 11: 1 C4 1/2; 3 D4 1/2")
    ops.edit(path, ["tremolo b1.1 b1.3 3"])
    assert "two-note tremolo" in ops.describe(path)["text"]