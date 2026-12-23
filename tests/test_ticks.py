"""Times as integer ticks and ids as integers: exact conversions at the edges, a resolution that
grows when a length needs it, shared values, and ids written as before."""
from __future__ import annotations

import json
from fractions import Fraction as Q

import pytest

from clefcore.editing.cleftext import show
from clefcore.editing.edit import apply_batch
from clefcore.formats.musicxml import to_musicxml
from clefcore.formats.musicxml_reader import read_musicxml
from clefcore.formats.textformat import dumps, loads, to_document
from clefcore.score.model import (check_ticks, event_id, from_dict, id_number, id_text, new_score, rescale,
                                  to_dict)
from clefcore.score.pitch import MusicError, parse_key, parse_meter
from clefcore.score.validate import errors, validate


def _score(meter="4/4", bars=2):
    return new_score(parse_meter(meter), parse_key("C"), bars=bars, instruments=("piano",))


def _times(s):
    out = [x for b in s.bars for x in (b.start, b.length)] + [t.at for t in s.tempos]
    for p in s.parts:
        out += [x for e in p.events for x in (e.onset, e.duration, e.end)]
        out += [x for t in p.tuplets for x in (t.start, t.end)]
    return out


def test_a_new_score_has_the_coarsest_grid_its_meter_needs():
    assert _score("4/4").tpq == 1 and _score("6/8").tpq == 2 and _score("7/16").tpq == 4
    s = _score("4/4")
    assert all(type(x) is int for x in _times(s)) and not check_ticks(s)


def test_a_finer_length_rescales_the_score_exactly():
    s = apply_batch(_score(), ["write b1 | R1: 1 C5 1/4; 2 C5 1/12; 2+1/12 D5 1/12; 2+1/6 E5 1/12; 3 F5 1/2"]).score
    assert s.tpq == 3 and not check_ticks(s) and not errors(validate(s))
    assert [s.quarters(e.duration) for e in s.parts[0].lane(1, 1)][:5] == [1, Q(1, 3), Q(1, 3), Q(1, 3), 2]
    assert show(s).splitlines()[0].startswith("b1 | R1: 1 C5 1/4; 2 C5 1/12")


def test_rescale_multiplies_every_time_and_keeps_the_music():
    s = apply_batch(_score(), ["write b1 | R1: 1 C5 1/4; 2 D5 3/4"]).score
    finer = rescale(s, 7)
    assert finer.tpq == 7 * s.tpq and _times(finer) == [x * 7 for x in _times(s)]
    assert to_dict(finer) == to_dict(s) and show(finer) == show(s)


def test_conversions_are_exact_or_refused():
    s = _score()
    assert s.ticks(Q(3, 1)) == 3 and s.quarters(3) == 3
    with pytest.raises(Exception) as exc:
        s.ticks(Q(1, 3))
    assert getattr(exc.value, "factor", None) == 3          # the edit runs again on a grid three times finer
    d = to_dict(s)
    d["parts"][0]["events"][0]["onset"] = "1/3"          # a time the grid of the file holds: read exactly
    assert from_dict(d).tpq % 3 == 0


def test_files_keep_quarters_and_read_back_to_the_same_score():
    s = apply_batch(_score(), ["write b1 | R1: 1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/12; 2 F5 3/4"]).score
    d = to_dict(s)
    assert d["parts"][0]["events"][1]["onset"] == "1/3" and "tpq" not in json.dumps(d)
    assert to_dict(from_dict(d)) == d
    assert to_dict(loads(dumps(to_document(s)))) == d


def test_imported_scores_hold_only_ints_and_share_equal_times(tmp_path):
    s = apply_batch(_score(bars=4), ["write b1 | R1: 1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/12; 2 F5 3/4",
                                     "write b2 | R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2"]).score
    path = tmp_path / "s.musicxml"
    path.write_text(to_musicxml(s), encoding="utf-8")
    for _ in range(2):                                    # twice: values left from one read stay ints
        back, _ = read_musicxml(path)
        assert not check_ticks(back) and not errors(validate(back))
    ends = {}
    for e in back.parts[0].events:
        assert ends.setdefault(e.end, e.end) is e.end       # one object for each time value
    assert show(back) == show(s)                         # the same music (the reader numbers ids anew)


def test_ids_are_ints_written_with_the_letter_of_their_kind():
    s = apply_batch(_score(), ["write b1 | R1: 1 C5+E5 1/2; 3 r 1/2"]).score
    chord, rest = s.parts[0].lane(1, 1)[:2]
    assert type(chord.id) is int and type(chord.heads[0].id) is int
    assert event_id(chord).startswith("e") and event_id(rest).startswith("r")
    assert id_text("n", 123) == "n000123" and id_number("n000123") == 123
    assert {h["id"] for h in to_dict(s)["parts"][0]["events"][0]["heads"]} == {
        id_text("n", h.id) for h in chord.heads}
    with pytest.raises(MusicError):
        id_number("123")


def test_delete_judges_the_length_in_quarters(tmp_path):
    from clefcore.interface import ops
    """A half note in a score whose tick is a quintuplet sixteenth (10 ticks) still becomes a half rest."""
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=1, parts="violin")
    ops.write(path, "b1 | 11: 1 C5 1/2; 3 D5 1/20; 3+1/20 E5 1/20; 3+1/10 F5 1/20; 3+3/20 G5 1/20; "
                    "3+1/5 A5 1/20; 4 B5 1/4")
    ops.edit(path, ["delete b1.1"])
    assert ops.show_text(path, long=True)["text"].startswith("b1 | 11: 1 r 1/2; 3 D5 1/20")


def test_exact_conversion_preserves_reduced_retry_factor_and_large_signed_times():
    from clefcore.score.model import Resolution, ticks_of

    s = rescale(_score(), 12)
    for value in (Q(-1, 6), Q(0), Q(2**70 + 1, 3), Q(5, 12)):
        assert s.quarters(s.ticks(value)) == value
        assert ticks_of(str(value), s.tpq) == s.ticks(value)
    with pytest.raises(Resolution) as exc:
        s.ticks(Q(-5, 18))
    assert exc.value.factor == 3
    with pytest.raises(MusicError, match="whole number"):
        ticks_of("-5/18", 12)
