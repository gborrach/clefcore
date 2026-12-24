"""Pitches, intervals, keys, meters and note values."""
from fractions import Fraction as F

import pytest

from clefcore.score.pitch import MusicError, parse_interval, parse_key, parse_meter, parse_pitch
from clefcore.score.notation import notate, split


def test_pitch_spelling_midi_and_transposition():
    assert parse_pitch("C4").midi == 60 and parse_pitch("B#3").midi == 60 and parse_pitch("Cb4").midi == 59
    assert parse_pitch("E##4").name == "E##4"
    assert parse_pitch("F#4").transpose(*parse_interval("M2")).name == "G#4"
    assert parse_pitch("Bb3").transpose(*parse_interval("m3")).name == "Db4"
    assert parse_pitch("C4").transpose(*map(lambda x: -x, parse_interval("P8"))).name == "C3"
    for bad in ("H4", "C", "c4", "C#"):
        with pytest.raises(MusicError):
            parse_pitch(bad)


def test_keys_meters_intervals():
    assert parse_key("D").fifths == 2 and parse_key("Bbm").fifths == -5 and parse_key("-3").fifths == -3
    assert parse_key("F#m").name == "F#m"
    assert parse_meter("6/8").beat == F(1, 2) and parse_meter("C").symbol == "common"
    assert parse_interval("P5") == (4, 7) and parse_interval("M9") == (8, 14) and parse_interval("A4") == (3, 6)
    with pytest.raises(MusicError):
        parse_interval("M5")


def test_notated_values_and_tuplets():
    assert notate(F(3, 2)).dots == 1 and notate(F(1, 3)).actual == 3 and notate(F(1, 3)).type == "eighth"
    assert notate(F(1, 5)).actual == 5 and notate(F(1, 5)).normal == 4
    assert notate(F(5, 4)) is None
    assert split(F(5, 4)) == [F(1), F(1, 4)]


def test_a_tuplet_must_add_up_to_a_plain_value():
    from clefcore.score.notation import tuplet_groups
    assert tuplet_groups([F(1, 3), F(7, 6)])[1]           # 3:2 over a dotted quarter: rejected
    assert tuplet_groups([F(1, 3)] * 3)[1] is None
    assert tuplet_groups([F(2, 3), F(1, 3)])[1] is None
