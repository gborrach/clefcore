"""When one score has a bar too few or too many, `compare` and `diff` name that bar, and look at the others where they belong."""
import shutil

import pytest
from clefcore.interface import ops
from clefcore.interface.cli import main

MUSIC = "11 b1: C5/4 D5 E5 F5 | G5/2 E5 | A5/4 G5 F5 E5 | D5/2 G5 | E5/4 F5 G5 A5 | C5/1"


@pytest.fixture
def scores(tmp_path):
    """A function from the music, commands before the copy and commands after it, to (changed project, its version before, original)."""
    def make(commands, music=MUSIC, before=(), parts="violin"):
        path, original = str(tmp_path / "a.clef"), str(tmp_path / "original.clef")
        ops.new(path, bars=6, parts=parts)
        for line in music.splitlines():
            ops.write(path, line)
        if before:
            ops.edit(path, list(before))
        version = ops.info(path)["version"]
        shutil.copy(path, original)
        for command in commands:
            ops.edit(path, [command])
        return path, version, original
    return make


CASES = [
    (["delete bars b3-b3"], [{"bars": "3", "after": 2}], [], 13),
    (["delete bars b1-b1"], [{"bars": "1"}], [], 13),
    (["delete bars b5-b6"], [{"bars": "5-6", "after": 4}], [], 12),
    (["delete bars b5-b5", "delete bars b2-b2"], [{"bars": "2", "after": 1}, {"bars": "5", "after": 3}], [], 11),
    (["insert bars 1 after b2"], [], [{"bars": "3", "after": 2}], 17),
    (["insert bars 2 at end"], [], [{"bars": "7-8", "after": 6}], 17),
]


@pytest.mark.parametrize("commands, missing, extra, matched", CASES, ids=[" ".join(c[0]) for c in CASES])
def test_a_bar_that_one_score_has_is_named_once(scores, commands, missing, extra, matched):
    path, before, original = scores(commands)
    r = ops.compare(path, original)
    assert (r["bars_missing"], r["bars_extra"], r["bars_unpaired"], r["bars"], r["signs"]) == (missing, extra, [], [], [])
    assert not r["same"] and r["matched"] == matched and r["reference_notes"] == 17
    d = ops.diff(path, before)
    assert (d["bars_removed"], d["bars_added"]) == ([x["bars"] for x in missing], [x["bars"] for x in extra])
    assert all(not (b["before"] and b["after"]) for b in d["bars"]) and d["marks_added"] == d["marks_removed"] == [] and not d["same"]
    back = ops.diff(path, ops.info(path)["version"], before)
    assert (back["bars_added"], back["bars_removed"]) == (d["bars_removed"], d["bars_added"])


def test_other_changes_are_listed_where_they_are(scores):
    path, before, original = scores(["insert bars 2 after b2", "pitch b7.1:E5 F#5", "dyn b7.1 ff"], before=["dyn b4.1 f", "slur 11/b5.1 b5.3"])
    r = ops.compare(path, original)
    assert r["bars"] == [{"bar": 7, "part": "violin", "missing": ["b7.1:E5 1/4"], "extra": ["b7.1:F#5"], "reference_bar": 5}]
    assert r["signs"] == [{"bar": 7, "part": "violin", "extra": ["dyn b7.1 ff"], "reference_bar": 5}]
    d = ops.diff(path, before)
    assert [(b["bar"], b.get("old_bar")) for b in d["bars"]] == [(3, None), (4, None), (7, 5)]
    assert d["bars"][2]["before"].startswith("11 b5: E5") and d["bars"][2]["after"].startswith("11 b7: F#5")
    assert d["marks_added"] == ["dyn b7.1 ff"] and d["marks_removed"] == []


@pytest.mark.parametrize("music", ["11 b1: C5/1 | D5/1 | D5/1 | D5/1 | E5/1 | F5/1", "11 b1: C5/1 | R | R | R | E5/1 | F5/1"], ids=["notes", "rests"])
def test_nobody_can_say_which_of_equal_bars_is_missing(scores, music, capsys):
    path, _, original = scores(["delete bars b3-b3"], music=music)
    assert ops.compare(path, original)["bars_missing"] == [{"bars": "2", "after": 1, "among": "2-4"}]
    capsys.readouterr()
    main(["compare", path, original])
    assert "missing: bar 2 of the reference, after b1 (or another of the equal bars 2-4)" in capsys.readouterr().out


def test_what_is_not_clear_is_named_and_not_guessed(scores, capsys):
    path, before, original = scores(["insert bars 1 after b2", "write b3 | 11: 1 B4 1", "write b4 | 11: 1 B4 1/2; 3 A4 1/2"])
    r = ops.compare(path, original)
    assert r["bars_unpaired"] == [{"bars": "3-4", "reference_bars": "3"}] and r["bars_missing"] == r["bars_extra"] == r["bars"] == []
    d = ops.diff(path, before)
    assert d["bars_removed"] == ["3"] and d["bars_added"] == ["3-4"]
    capsys.readouterr()
    main(["compare", path, original])
    assert "not paired: b3-4 with b3 of the reference" in capsys.readouterr().out


def test_what_the_missing_bar_changed_is_said_once(scores):
    """The key of the missing bar holds for the bars after it, which are right."""
    path, before, original = scores(["delete bars b3-b3"], before=["key b3 D"])
    assert ops.compare(path, original)["structure"] == ["the score has 5 bars, the reference 6"]
    ops.edit(path, ["remove key b3"])
    r = ops.compare(path, original)
    assert r["structure"][1:] == ["keys differ: score b1 C; reference b1 C, b4 D"] and r["bars"] == []
    assert ops.diff(path, before)["marks_removed"] == ["key b3 D"]


def test_a_missing_pickup_is_a_missing_bar(scores):
    path, _, original = scores(["delete bars b0-b0"], before=["add pickup 1/4"])
    r = ops.compare(path, original)
    assert r["bars_missing"] == [{"bars": "0"}] and r["bars"] == [] and r["matched"] == 17


def test_the_same_music_in_shorter_bars_still_matches(tmp_path):
    paths = [str(tmp_path / name) for name in ("two.clef", "four.clef")]
    for path, meter, bars, text in zip(paths, ("2/4", "4/4"), (4, 2), ("C5/4 D5 | E5/4 F5 | G5/4 A5 | B5/4 C6", "C5/4 D5 E5 F5 | G5/4 A5 B5 C6")):
        ops.new(path, bars=bars, parts="violin", meter=meter)
        ops.write(path, "11 b1: " + text)
    r = ops.compare(*paths)
    assert r["matched"] == 8 and r["bars"] == r["bars_missing"] == r["bars_extra"] == r["bars_unpaired"] == []


def test_scores_without_an_equal_bar_are_compared_from_the_start(scores, tmp_path):
    path, _, _ = scores([])
    other = str(tmp_path / "other.clef")
    ops.new(other, bars=2, parts="violin")
    ops.write(other, "11 b1: C4/2 D4 | E4/2 F4")
    r = ops.compare(path, other)
    assert r["bars_missing"] == r["bars_extra"] == r["bars_unpaired"] == [] and r["bars"]


def test_a_bar_missing_against_midi(scores, tmp_path):
    path, _, original = scores(["delete bars b3-b3"])
    ops.export(original, str(tmp_path / "a.mid"))
    r = ops.compare(path, str(tmp_path / "a.mid"))
    assert r["bars_missing"] == [{"bars": "3", "after": 2}] and r["bars"] == [] and r["matched"] == 13


def test_a_tie_over_the_missing_bar(scores):
    path, _, original = scores(["delete bars b2-b2"], music="11 b1: C5~/1 | C5~/1 | C5/1 | D5/1 | E5/1 | F5/1")
    r = ops.compare(path, original)
    assert not r["same"] and r["matched"] == 4 and {b["bar"] for b in r["bars"]} <= {1, 2}
