"""Grace notes after a note (Nachschlag): bar text, append, validation, files and description."""
from __future__ import annotations

import pytest

from clefcore.editing.cleftext import show
from clefcore.editing.edit import EditError, apply_batch, same_music
from clefcore.formats.kern import to_kern
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import dumps, loads, to_document
from clefcore.review.describe import describe
from clefcore.score.model import from_dict, new_score, to_dict
from clefcore.score.pitch import parse_key, parse_meter

BAR = "b1 | R1: 1 C5 1/2; 1 aD5 1/16; 1 aE5 1/16; 3 gF5 1/8; 3 G5 1/2; 3 aA5 1/16 | L1: 1 C3 1"


def _score(lines=("write " + BAR,)):
    s = new_score(parse_meter("4/4"), parse_key("C"), bars=2, instruments=("piano",))
    return apply_batch(s, list(lines)).score


def test_bar_text_round_trip():
    s = _score()
    assert show(s).splitlines()[0] == BAR
    graces = [(s.quarters(e.onset), e.grace) for e in s.parts[0].events if e.grace]
    assert graces == [(0, "after"), (0, "after"), (2, "acciaccatura"), (2, "after")]


def test_append_puts_them_after_the_last_note():
    s = _score(["append R1: C5 1/2; aD5 1/16; E5 3/4; aF5 1/16; r 3/4"])
    after = [e for e in s.parts[0].events if e.grace == "after"]
    assert [(s.quarters(e.onset), e.heads[0].pitch.name) for e in after] == [(0, "D5"), (4, "F5")]   # after the tied E5's last piece
    with pytest.raises(EditError):
        _score(["append R1: aD5 1/16; C5 1"])


def test_a_grace_note_after_needs_a_note_before_it():
    with pytest.raises(EditError, match="follow a note"):
        _score(["write b1 | R1: 1 r 1/2; 1 aD5 1/16; 3 C5 1/2"])


def test_files_keep_them(tmp_path):
    s = _score()
    xml = to_musicxml(s)
    assert xml.count('steal-time-previous="10"') == 3
    path = tmp_path / "after.musicxml"
    path.write_text(xml, encoding="utf-8")
    again, report = read_musicxml(path)
    assert same_music(s, again) and not report.altered
    assert same_music(s, from_dict(to_dict(s))) and same_music(s, loads(dumps(to_document(s))))
    assert "q" in to_kern(s)


def test_a_trailing_grace_note_is_read_as_after():
    xml = ('<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Flute'
           '</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions>'
           '<key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign>'
           '<line>2</line></clef></attributes><note><pitch><step>C</step><octave>5</octave></pitch><duration>4'
           '</duration><type>whole</type></note><note><grace/><pitch><step>D</step><octave>5</octave></pitch>'
           '<type>16th</type></note></measure></part></score-partwise>')
    path = __import__("pathlib").Path(__import__("tempfile").mkdtemp()) / "t.musicxml"
    path.write_text(xml, encoding="utf-8")
    s, _ = read_musicxml(path)
    assert [(e.onset, e.grace) for e in s.parts[0].events if e.grace] == [(0, "after")]


def test_described():
    assert "C 5, half note; grace note after it, D 5, sixteenth; grace note after it, E 5" in describe(_score())
