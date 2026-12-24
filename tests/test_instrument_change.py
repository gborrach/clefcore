"""An instrument change within a part: the written notes stay, the instrument in effect changes."""
from __future__ import annotations

import tempfile
from fractions import Fraction as Q
from pathlib import Path

import pytest

from clefcore.editing.edit import EditError, apply_batch
from clefcore.formats.midi import parse_smf, to_midi
from clefcore.score.sound import GM_PROGRAM
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.performance.perform import written_notes
from clefcore.review.compare import sounding_notes
from clefcore.score.model import from_dict, new_score, to_dict
from clefcore.score.pitch import parse_key, parse_meter
from clefcore.score.validate import errors, validate
from clefcore.editing.cleftext import show

from helpers import edited, empty


def piece():
    s = empty(bars=2)
    return apply_batch(s, ["write b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2",
                           "write b2 | 11: 1 F5 1/4; 2 E5 1/4; 3 D5 1/2",
                           "change instrument violin/b2 clarinet-bb"]).score


# ---- the model -----------------------------------------------------------------------------------

def test_instrument_at_picks_the_last_change_at_or_before():
    p = piece().part("violin")
    assert p.changes == ((4, "clarinet-bb"),)
    assert p.instrument_at(0) == "violin"        # before the change
    assert p.instrument_at(3) == "violin"        # still before
    assert p.instrument_at(4) == "clarinet-bb"   # exactly at the change
    assert p.instrument_at(100) == "clarinet-bb"


def test_a_part_without_changes_is_its_own_instrument_everywhere():
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",))
    p = s.part("violin")
    assert p.changes == ()
    assert p.instrument_at(0) == p.instrument_at(999) == "violin"


def test_changes_survive_the_dict_round_trip():
    s = piece()
    assert from_dict(to_dict(s)) == s
    assert to_dict(s)["parts"][0]["changes"] == [{"at": "4", "instrument": "clarinet-bb"}]


def test_the_changes_key_is_absent_when_there_are_none():
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",))
    assert "changes" not in to_dict(s)["parts"][0]


# ---- the consumers ------------------------------------------------------------------------------

def test_written_notes_use_the_instrument_in_effect():
    s = piece()
    sounding = {w.onset: w.pitch for w in written_notes(s)}
    assert sounding[Q(0)] == 72          # C5, violin: sounds as written
    assert sounding[Q(4)] == 75          # F5, clarinet-bb: sounds a whole step down


def test_sounding_notes_use_the_instrument_in_effect():
    s = piece()
    notes = sounding_notes(s, 0)
    by_onset = {onset: midi for onset, midi, _, _ in notes}
    assert by_onset[Q(0)] == 72          # violin
    assert by_onset[Q(4)] == 75          # clarinet-bb


def test_midi_switches_program_at_the_change():
    s = piece()
    data = to_midi(s)
    assert bytes([0xC0, GM_PROGRAM["clarinet-bb"]]) in data   # a program change to clarinet is present
    assert bytes([0xC0, GM_PROGRAM["violin"]]) in data        # and the opening violin program


def test_midi_notes_transpose_from_the_change_onward():
    s = piece()
    _, tracks, _ = parse_smf(to_midi(s))
    track = next(t for t in tracks if t.name == "Violin")
    pitches = {start: pitch for start, _, pitch, _, _ in track.notes}
    tpq = parse_smf(to_midi(s))[0]
    assert pitches[0] == 72                       # C5, violin: sounds as written
    assert pitches[4 * tpq] == 75                 # F5, clarinet-bb: sounds a whole step down


# ---- MusicXML ------------------------------------------------------------------------------------

def _roundtrip(s):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "p.musicxml"
        path.write_text(to_musicxml(s), encoding="utf-8")
        return read_musicxml(path)


def test_musicxml_writes_a_transpose_at_the_change_bar():
    xml = to_musicxml(piece())
    assert xml.count("<transpose>") == 1          # only the change bar, not bar 1
    second = xml.split('number="2"', 1)[1]
    assert "<transpose>" in second.split("</measure>", 1)[0]


def test_musicxml_round_trip_keeps_the_change():
    s = piece()
    restored, report = _roundtrip(s)
    assert not report.altered
    p = restored.parts[0]
    assert p.instrument == "violin"
    assert p.changes == ((4, "clarinet-bb"),)
    assert p.instrument_at(0) == "violin"
    assert p.instrument_at(4) == "clarinet-bb"


def test_musicxml_round_trip_keeps_the_written_notes():
    s = piece()
    restored, _ = _roundtrip(s)
    before = [(w.onset, w.pitch, w.name) for w in written_notes(s)]
    after = [(w.onset, w.pitch, w.name) for w in written_notes(restored)]
    assert before == after


def test_a_score_without_changes_has_no_transpose_and_no_changes():
    s = new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",))
    s = apply_batch(s, ["write b1 | 11: 1 C5 1"]).score
    xml = to_musicxml(s)
    assert "<transpose>" not in xml
    restored, report = _roundtrip(s)
    assert not report.altered
    assert restored.parts[0].changes == ()


def test_validate_is_clean_with_a_change():
    assert not errors(validate(piece()))


# ---- the range warning --------------------------------------------------------------------------

def test_the_range_warning_uses_the_instrument_in_effect():
    # A3 (midi 57) is within the violin's range but below the flute's, so it warns only after the change
    s = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",)),
                    ["change instrument violin/b2 flute", "write b2 | 11: 1 A3 1"]).score
    assert [i.message for i in validate(s) if "practical range" in i.message] == \
        ["A3 is outside the practical range of Flute (C4-C7)"]


def test_a_note_before_the_change_is_checked_against_the_old_instrument():
    # the same A3 before the change is within the violin's range, so it does not warn
    s = apply_batch(new_score(parse_meter("4/4"), parse_key("C"), 2, ("violin",)),
                    ["change instrument violin/b2 flute", "write b1 | 11: 1 A3 1"]).score
    assert not [i for i in validate(s) if "practical range" in i.message]

def test_return_to_violin_and_equal_transpositions_survive():
    for instrument in ("clarinet-bb", "flute"):
        s = new_score(parse_meter("4/4"), parse_key("G"), 3, ("violin",))
        s = apply_batch(s, [f"change instrument violin/b2 {instrument}",
                            "change instrument violin/b3 violin"]).score
        restored, _ = _roundtrip(s)
        assert restored.parts[0].changes == s.parts[0].changes
        assert restored.keys == s.keys
        assert to_midi(restored) == to_midi(s)


def test_repeat_restarts_the_instrument_in_effect():
    from clefcore.score.unfold import unfold
    score, _ = unfold(apply_batch(piece(), ["repeat b1-b2"]).score)
    assert [score.parts[0].instrument_at(b.start) for b in score.bars] == ["violin", "clarinet-bb"] * 2


def test_new_change_invalidates_cached_range_checks():
    from dataclasses import replace
    s = new_score(parse_meter("4/4"), parse_key("C"), 3, ("violin",))
    s = apply_batch(s, ["write b2 | 11: 1 A3 1"]).score
    assert not validate(s)
    part = replace(s.parts[0], changes=((4, "flute"), (8, "violin")))
    changed = s.with_part(part)
    assert [part.instrument_at(i) for i in [8, 3, 7, 4]] == ["violin", "violin", "flute", "flute"]
    assert any("Flute" in i.message for i in validate(changed))


@pytest.mark.parametrize("key, instrument, written", [("F#", "clarinet-bb", "Ab"), ("B", "clarinet-bb", "C#"), ("Gb", "clarinet-bb", "Ab"),
                                                      ("F#", "alto-sax", "Eb"), ("D#m", "clarinet-bb", "Fm"), ("Cb", "horn", "Gb")])
def test_a_key_of_too_many_sharps_is_written_as_the_one_that_sounds_alike(key, instrument, written):
    from clefcore.score.pitch import written_key
    s = new_score(parse_meter("4/4"), parse_key(key), 2, ("violin", instrument))
    part = s.parts[1]
    assert written_key(s.key_of(part, 0), part.transposition_at(0)).name == written
    restored, _ = _roundtrip(s)
    assert restored.keys == s.keys and not restored.parts[1].keys


def _two_bars(parts=("violin",)):
    s = empty(bars=2, parts=parts)
    return edited(s, "write b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2",
                  "write b2 | 11: 1 F5 1/4; 2 E5 1/4; 3 D5 1/2")


def test_change_instrument_within_a_part_keeps_the_written_notes():
    s = edited(_two_bars(), "change instrument violin/b2 clarinet-bb")
    p = s.part("violin")
    assert p.changes == ((4, "clarinet-bb"),)          # bar 2 starts at tick 4 (tpq 2)
    assert p.instrument == "violin"                    # the part's own instrument is unchanged
    assert p.instrument_at(0) == "violin"
    assert p.instrument_at(4) == "clarinet-bb"
    assert p.instrument_at(8) == "clarinet-bb"
    # the written notes are untouched: a mid-part change does not transpose them
    assert show(s, 1, 2, part="violin") == "b1 | 11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2\n" \
                                           "b2 | 11: 1 F5 1/4; 2 E5 1/4; 3 D5 1/2"


def test_change_instrument_within_a_part_replaces_and_sorts():
    s = edited(_two_bars(), "change instrument violin/b2 clarinet-bb", "change instrument violin/b2 oboe")
    assert s.part("violin").changes == ((4, "oboe"),)          # a second change at the same bar replaces it
    s = edited(_two_bars(), "change instrument violin/b2 clarinet-bb", "change instrument violin/b1 flute")
    assert s.part("violin").changes == ((0, "flute"), (4, "clarinet-bb"))   # kept sorted by position


def test_change_instrument_within_a_part_refuses_bad_input():
    s = _two_bars()
    for bad in ("change instrument violin/x clarinet-bb", "change instrument violin/b9 clarinet-bb",
                "change instrument violin/b2 nosuchinst", "change instrument violin/b2.1 clarinet-bb"):
        with pytest.raises(EditError):
            edited(s, bad)


def test_change_instrument_within_a_part_changes_the_sounding_pitch():
    from clefcore.performance.perform import written_notes
    s = edited(_two_bars(), "change instrument violin/b2 clarinet-bb")
    # violin sounds as written; clarinet-bb sounds a whole step below what is written
    sounding = {w.onset: w.pitch for w in written_notes(s)}
    assert sounding[Q(0)] == 72          # C5 written, violin: sounds C5
    assert sounding[Q(4)] == 75          # F5 written, clarinet-bb: sounds D5 (75)
