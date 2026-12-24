"""Chord degrees and figured bass (#20).

A chord symbol may carry added or altered degrees (`Cadd9`, `C7b9`, `C7#9b13`). A degree is a
number relative to the root, so it survives transposition unchanged; only the root and bass move.
A figured bass is a run of figures below the staff, each an optional accidental and a number naming
the interval above the bass note; it round-trips through MusicXML and is left alone by transposition.
"""
from __future__ import annotations

import dataclasses

import pytest

from clefcore.editing.cleftext import show_marks
from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.score.harmony import (figured_bass_xml, figures_text, harmony_xml, parse_figures,
                                    parse_symbol, symbol_text, transpose_symbol)
from clefcore.score.model import Direction, new_score
from clefcore.score.pitch import MusicError, parse_key, parse_meter

from helpers import score_of


def _score(commands=("write b1 | R1: 1 C4 1 | L1: 1 C2 1",), parts=("piano",), bars=1):
    return score_of(*commands, bars=bars, parts=parts)


# ---- chord degrees: the grammar ------------------------------------------------------------------

@pytest.mark.parametrize("text", ["C", "Dm7", "Bb7/D", "C7b9", "Cadd9", "C7#9b13", "C6add9",
                                  "Cmaj7add11", "Cm7b9", "C7b5", "N.C."])
def test_symbol_round_trips(text):
    assert symbol_text(*parse_symbol(text)) == text


def test_parse_symbol_splits_degrees():
    assert parse_symbol("C7b9") == ("C", 0, "dominant", None, 0, ((9, -1, "alter"),))
    assert parse_symbol("Cadd9") == ("C", 0, "major", None, 0, ((9, 0, "add"),))
    assert parse_symbol("C7#9b13/G") == ("C", 0, "dominant", "G", 0, ((9, 1, "alter"), (13, -1, "alter")))


def test_a_bare_number_is_a_suffix_not_a_degree():
    assert parse_symbol("C9")[2] == "dominant-ninth"          # 9 alone is the ninth kind
    assert parse_symbol("Cadd9")[5] == ((9, 0, "add"),)       # add9 is an added degree


@pytest.mark.parametrize("text", ["C7x9", "C9b", "H7", "C7#"])
def test_unknown_symbol_rejected(text):
    with pytest.raises(MusicError):
        parse_symbol(text)


# ---- chord degrees: transposition ---------------------------------------------------------------

def test_degrees_survive_transposition():
    # a degree is relative to the root, so it carries over; only the root and bass move
    assert transpose_symbol("C7b9", 1, 2) == "D7b9"
    assert transpose_symbol("Cadd9", 1, 2) == "Dadd9"
    assert transpose_symbol("C7b9/G", 1, 2) == "D7b9/A"


# ---- chord degrees: MusicXML and the command ----------------------------------------------------

def test_harmony_xml_emits_degrees():
    xml = harmony_xml("C7b9", 1)
    assert "<degree><degree-value>9</degree-value><degree-alter>-1</degree-alter>" in xml
    assert "<degree-type>add</degree-type></degree>" in xml                  # a seventh chord has no ninth to alter
    assert "<degree-type>alter</degree-type></degree>" in harmony_xml("C9#5b9", 1)


def test_degree_round_trips_through_musicxml(tmp_path):
    s = _score(["chord symbol R/b1.1 C7b9"])
    path = tmp_path / "c.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    again, report = read_musicxml(path)
    assert report.lossless
    assert "chord symbol R/b1.1 C7b9" in show_marks(again)


def test_chord_command_accepts_and_rejects_degrees():
    s = _score(["chord symbol R/b1.1 C7b9"])
    assert "chord symbol R/b1.1 C7b9" in show_marks(s)
    with pytest.raises(MusicError):
        apply_batch(s, ["chord symbol R/b1.1 C7x9"])


# ---- figured bass: the grammar ------------------------------------------------------------------

@pytest.mark.parametrize("text", ["6", "6 #4", "b7 6 5", "n3 #4 6", "4 3 #2"])
def test_figures_round_trip(text):
    assert figures_text(parse_figures(text)) == text


@pytest.mark.parametrize("text", ["", "x4", "6 #x4"])
def test_bad_figures_rejected(text):
    with pytest.raises(MusicError):
        parse_figures(text)


# ---- figured bass: the command ------------------------------------------------------------------

def test_figured_bass_command():
    s = _score(["figured-bass R/b1.1 6 #4"])
    assert "figured-bass R/b1.1 6 #4" in show_marks(s)


def test_figured_bass_replaces_at_the_same_address():
    s = _score(["figured-bass R/b1.1 6 #4", "figured-bass R/b1.1 b7 6 5"])
    marks = show_marks(s)
    assert "figured-bass R/b1.1 b7 6 5" in marks
    assert "figured-bass R/b1.1 6 #4" not in marks


def test_figured_bass_removed():
    s = _score(["figured-bass R/b1.1 6 #4"])
    r = apply_batch(s, ["remove figured-bass R/b1.1"]).score
    assert "figured-bass" not in show_marks(r)


def test_figured_bass_command_rejects_a_bad_figure():
    s = _score()
    with pytest.raises(MusicError):
        apply_batch(s, ["figured-bass R/b1.1 x4"])


# ---- figured bass: MusicXML and transposition ---------------------------------------------------

def test_figured_bass_xml_emits_figures():
    xml = figured_bass_xml("6 #4")
    assert "<figure><figure-number>6</figure-number></figure>" in xml
    assert "<prefix>sharp</prefix><figure-number>4</figure-number>" in xml


def test_figured_bass_round_trips_through_musicxml(tmp_path):
    s = _score(["figured-bass R/b1.1 6 #4"])
    path = tmp_path / "f.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    again, report = read_musicxml(path)
    assert report.lossless
    assert "figured-bass R/b1.1 6 #4" in show_marks(again)


def test_figured_bass_is_left_alone_by_transposition():
    # figures name intervals above the bass, so they do not change when the music is transposed
    s = _score(["write b1 | R1: 1 C4 1 | L1: 1 C2 1", "write b2 | R1: 1 D4 1 | L1: 1 D2 1",
                "figured-bass R/b1.1 6 #4"], bars=2)
    r = apply_batch(s, ["transpose b1-b2 up M2"]).score
    assert "figured-bass R/b1.1 6 #4" in show_marks(r)


def test_degrees_and_figured_bass_survive_the_interchange_format():
    from clefcore.score.model import document, from_dict
    s = _score(["write b1 | R1: 1 C4 1 | L1: 1 C2 1", "chord symbol R/b1.1 C7b9",
                "figured-bass R/b1.1 6 #4"])
    assert show_marks(from_dict(document(s))) == show_marks(s)


# ---- validation ----------------------------------------------------------------------------------

def test_a_bad_figured_bass_fails_validation():
    from clefcore.score.validate import errors, validate
    s = _score()
    part = s.parts[0]
    bad = Direction(id=999, kind="figured-bass", staff=1, at=0, value="x4")
    s2 = s.with_part(dataclasses.replace(part, directions=part.directions + (bad,)))
    assert any("figured bass" in i.message for i in errors(validate(s2)))

def test_every_chord_reads_back_the_same_or_is_reported(tmp_path):
    """C major with a sharp fifth became the text C#5, a chord on C sharp."""
    from clefcore.formats.musicxml_reader import ImportReport, _Reader
    from clefcore.score.harmony import KINDS, TONES
    import xml.etree.ElementTree as ET
    same = {("minor-seventh", ((5, -1, "alter"),)): ("half-diminished", ()), ("major", ((5, 1, "alter"),)): ("augmented", ())}
    for kind in KINDS:
        for value in (2, 4, 5, 6, 7, 9, 11, 13):
            for alter in (-1, 0, 1):
                for how in ("add", "alter", "subtract"):
                    if how == "subtract" and alter:
                        continue
                    degrees = ((value, alter, how),) if alter or how != "alter" else ()       # an alteration by 0 changes nothing
                    report = ImportReport()
                    text, _ = _Reader(None, report)._harmony(ET.fromstring(
                        f"<harmony><root><root-step>C</root-step></root><kind>{kind}</kind><degree><degree-value>{value}"
                        f"</degree-value><degree-alter>{alter}</degree-alter><degree-type>{how}</degree-type></degree></harmony>"), 1)
                    root, root_alter, found, bass, _, back = parse_symbol(text)
                    assert (root, root_alter, bass) == ("C", 0, None)
                    if degrees and how == "add" and alter and KINDS[kind] and value not in TONES[kind]:
                        degrees = ((value, alter, "alter"),)                    # C7b9 says it
                    assert report.lossless and (found, back) == same.get((kind, degrees), (kind, degrees)), text


def test_transpose_moves_chord_symbols_with_their_staff():
    from clefcore.editing.edit import apply_batch
    from clefcore.score.harmony import transpose_symbol
    from clefcore.score.model import new_score
    from clefcore.score.pitch import parse_key, parse_meter
    assert transpose_symbol("Cmaj7/E", 1, 2) == "Dmaj7/F#"
    assert transpose_symbol("D#", 2, 4) == "G"            # F## is written G
    assert transpose_symbol("N.C.", 1, 2) == "N.C."
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",))
    s = apply_batch(s, ["write b1 11: 1 C5 1", "write b2 11: 1 C5 1", "chord symbol b1.1 C", "chord symbol b2.1 G7"]).score
    r = apply_batch(s, ["transpose b1 up M2"]).score
    assert [d.value for d in r.parts[0].directions if d.kind == "chord"] == ["D", "G7"]
    r = apply_batch(s, ["transpose violin.11/b1-b2 up M2"]).score    # one voice: symbols stay
    assert [d.value for d in r.parts[0].directions if d.kind == "chord"] == ["C", "G7"]
