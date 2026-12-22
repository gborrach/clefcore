"""Simultaneous unisons in independent voices or staves are compared one by one."""
from __future__ import annotations

import pytest

from clefcore import Project


def _score(tmp_path, name, bars, parts="piano"):
    project = Project.new(str(tmp_path / f"{name}.clef"), parts=parts, bars=1)
    project.write(bars, fill=True)
    return project


def _compare(tmp_path, a, b):
    """The comparison of bar texts a and b, and of b and a."""
    score, reference = _score(tmp_path, "a", a), _score(tmp_path, "b", b)
    return score.compare(str(tmp_path / "b.clef")), reference.compare(str(tmp_path / "a.clef"))


def _counts(result):
    return result["matched"], result["reference_notes"], result["score_notes"]


def test_a_missing_unison_is_reported_both_ways(tmp_path):
    there, back = _compare(tmp_path, "b1 | R1: 1 C4 1/4", "b1 | R1: 1 C4 1/4 | L1: 1 C4 1/4")
    assert _counts(there) == (1, 2, 1) and not there["same"]
    assert there["bars"] == [{"bar": 1, "part": "piano", "missing": ["b1.1:C4 1/4"]}]
    assert _counts(back) == (1, 1, 2) and not back["same"]
    assert back["bars"] == [{"bar": 1, "part": "piano", "extra": ["b1.1:C4"]}]
    assert there["note_f1"] == back["note_f1"] == 0.6667


@pytest.mark.parametrize("bars", [
    "b1 | R1: 1 C4 1/4 | L1: 1 C4 1/4",
    "b1 | R1: 1 C4 1/4 | L1: 1 C4 1/2",
    "b1 | R1: 1 C4 1/4 | R2: 1 C4 1/2 | L1: 1 C4 1/4 | L2: 1 C4 1",
    "b1 | R1: 1 C#4 1/4 | L1: 1 Db4 1/4",
])
def test_equal_unisons_match_completely(tmp_path, bars):
    for result in _compare(tmp_path, bars, bars):
        assert result["same"] and result["note_f1"] == 1.0
        assert result["matched"] == result["score_notes"] == result["reference_notes"]


def test_unisons_match_across_voices(tmp_path):
    for result in _compare(tmp_path, "b1 | R1: 1 C4 1/4 | L1: 1 C4 1/2", "b1 | R1: 1 C4 1/2 | L1: 1 C4 1/4"):
        assert result["same"] and result["matched"] == 2


def test_equal_lengths_are_paired_before_a_missing_note_is_reported(tmp_path):
    there, back = _compare(tmp_path, "b1 | R1: 1 C4 1/2", "b1 | R1: 1 C4 1/4 | L1: 1 C4 1/2")
    assert there["bars"] == [{"bar": 1, "part": "piano", "missing": ["b1.1:C4 1/4"]}]
    assert back["bars"] == [{"bar": 1, "part": "piano", "extra": ["b1.1:C4"]}]


def test_one_changed_length_among_unisons(tmp_path):
    there, back = _compare(tmp_path, "b1 | R1: 1 C4 1/4 | L1: 1 C4 1/2", "b1 | R1: 1 C4 1/4 | L1: 1 C4 1")
    assert there["bars"] == [{"bar": 1, "part": "piano", "lengths": ["b1.1:C4 is 1/2, reference 1"]}]
    assert back["bars"] == [{"bar": 1, "part": "piano", "lengths": ["b1.1:C4 is 1, reference 1/2"]}]
    assert there["matched"] == back["matched"] == 2


def test_spelling_is_paired_before_it_is_reported(tmp_path):
    there, _ = _compare(tmp_path, "b1 | R1: 1 C#4 1/4 | L1: 1 Db4 1/4", "b1 | R1: 1 Db4 1/4 | L1: 1 Db4 1/4")
    assert there["bars"] == [{"bar": 1, "part": "piano", "spelling": ["b1.1:C#4 is spelled C#4, reference Db4"]}]


def test_several_identical_attacks(tmp_path):
    three = "b1 | R1: 1 C4 1/4 | R2: 1 C4 1/4 | L1: 1 C4 1/4"
    there, back = _compare(tmp_path, "b1 | R1: 1 C4 1/4", three)
    assert _counts(there) == (1, 3, 1) and there["bars"][0]["missing"] == ["b1.1:C4 1/4"] * 2
    assert _counts(back) == (1, 1, 3) and back["bars"][0]["extra"] == ["b1.1:C4"] * 2


def test_unisons_tied_into_one_note_keep_both_attacks(tmp_path):
    both = "b1 | R1: 1 r 1/2; 3 C4~ 1/2 | R2: 1 r 1/2; 3 C4~R1 1/2\nb2 | R1: 1 C4 1/2"
    one = "b1 | R1: 1 r 1/2; 3 C4~ 1/2\nb2 | R1: 1 C4 1/2"
    there, back = _compare(tmp_path, one, both)
    assert _counts(there) == (1, 2, 1) and there["bars"][0]["missing"] == ["b1.3:C4 1"]
    assert _counts(back) == (1, 1, 2) and back["bars"][0]["extra"] == ["b1.3:C4"]


@pytest.mark.parametrize("bars", [
    "b1 | R1: 1 C4 1/4; 2 D4 1/4; 3 E4 1/2 | L1: 1 C4 1/4; 2 D4 1/2.",
    "b1 | R1: 1 C4 1/4 stacc; 2 E4 1/2. | L1: 1 C4 1",
])
def test_a_score_equals_its_own_midi(tmp_path, bars):
    """MIDI import merges unisons that start and end together."""
    project = _score(tmp_path, "m", bars)
    project.export(str(tmp_path / "m.mid"))
    result = project.compare(str(tmp_path / "m.mid"))
    assert result["same"] and result["note_f1"] == 1.0
