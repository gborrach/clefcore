"""`diff`, `blame` and `log` see what belongs to a bar and not to a note, and every command prints text."""
from __future__ import annotations

import pytest

from clefcore.interface import ops
from clefcore.interface.cli import main


@pytest.fixture
def score(tmp_path):
    path = str(tmp_path / "s.clef")
    ops.new(path, bars=4, parts="piano")
    ops.write(path, "b2 | R1: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2")
    return path


@pytest.mark.parametrize("command, bar, line", [
    ("barline b2 dashed", 2, "barline b2 dashed"),
    ("key b3 G", 3, "key b3 G"),
    ("key piano/b3 F", 3, "key piano/b3 F"),
    ("tempo b3.2 90", 3, "tempo b3.2 90 1/4"),
    ('rehearsal b3 "A"', 3, 'rehearsal b3 "A"'),
    ("clef L/b3.1 treble", 3, "clef L/b3.1 treble"),
    ("sound piano/b3 volume 80", 3, "sound piano/b3 volume 80"),
    ("change instrument piano/b3 harp", 3, "change instrument piano/b3 harp"),
    ("volta b2 1", 2, "volta b2 1"),
    ("stem R1/b2.1 up", 2, "stem R1/b2.1 up"),
    ("color R1/b2.1 #C00000", 2, "color R1/b2.1:C5 #C00000"),
])
def test_a_change_of_a_bar_is_shown_with_its_command(score, command, bar, line):
    assert ops.edit(score, [command])["bars"] == [bar]
    assert line in ops.diff(score, 1)["marks_added"]
    assert [b["bar"] for b in ops.blame(score)["bars"] if b["version"] == 2] == [bar]
    ops.undo(score)
    assert ops.diff(score, 1)["marks_added"] == ops.diff(score, 1)["marks_removed"] == []
    ops.edit(score, [line])                                     # the line of the diff is a command that does the same
    found = ops.diff(score, 2, 4)
    assert not found["bars"] and not found["marks_added"] and not found["marks_removed"]


def test_a_text_of_the_score_belongs_to_no_bar(score):
    assert ops.edit(score, ['meta title "Air"'])["bars"] == []
    assert ops.diff(score, 1)["marks_added"] == ['meta title "Air"']


def test_no_differences_after_the_same_edit(score, capsys):
    ops.edit(score, ["barline b2 double"])
    ops.edit(score, ["barline b2 regular"])
    assert main(["diff", score, "1", "3"]) == 0 and capsys.readouterr().out == "no differences\n"


def test_commands_on_whole_scores_print_text(score, tmp_path, capsys):
    a, b, other = (str(tmp_path / f"{n}.clef") for n in ("a", "b", "other"))
    for path, bar, command in ((a, 1, "dyn b1.1 p"), (b, 2, "dyn b2.1 f")):
        ops.flatten(score, path)
        ops.edit(path, [command])
    ops.new(other, bars=2, parts="violin")
    base = str(tmp_path / "base.clef")
    ops.flatten(score, base)

    def said(*words):
        assert main([str(w) for w in words]) == 0
        return capsys.readouterr().out.splitlines()
    out = str(tmp_path / "out")
    assert said("merge", base, a, b, "--output", out + "1.clef") == [f"wrote {out}1.clef (version 0): changed bars 1-2"]
    assert said("merge", base, a, b, "--dry-run")[0] == "would merge: changed bars 1-2"
    ops.edit(b, ["dyn b1.1 ff"])
    assert "conflict at bar 1, left as it was: " in said("merge", base, a, b, "--output", out + "2.clef")[1]
    assert said("revert", a, "0") == ["version 2: changed bars 1"]
    assert said("join", base, other, "--output", out + "3.clef") == \
        [f"wrote {out}3.clef (version 0): 6 bars", "the second score starts at b5", "part violin: new",
         "left out meter b5 4/4: already in force", "left out key b5 C: already in force"]
    assert said("overlay", base, other, "--output", out + "4.clef")[:3] == \
        [f"wrote {out}4.clef (version 0): 4 bars", "part piano: piano, from the first score", "part violin: violin, from the second score"]
    assert said("unfold", base)[0].startswith("nothing changed: the score has no repeats")
    ops.edit(base, ["repeat b1-b2"])
    assert said("unfold", base) == ["version 2: 6 bars"]
    capsys.readouterr()
    assert main(["merge", base, a, b, "--dry-run", "--json"]) in (0, 2) and capsys.readouterr().out.startswith("{")


def test_only_the_voices_that_changed_are_shown(score, capsys):
    ops.edit(score, ["pitch R1/b2.1:C5 B4", "append L1 in b3: C3/2 D3"])
    assert ops.diff(score, 1)["bars"] == [{"bar": 2, "before": "R1 b2: C5/4 D5 E5/2", "after": "R1 b2: B4/4 D5 E5/2"},
                                          {"bar": 3, "before": "L1 b3: R", "after": "L1 b3: C3/2 D3"}]
    assert main(["diff", score, "1"]) == 0
    assert capsys.readouterr().out.splitlines() == ["- R1 b2: C5/4 D5 E5/2", "+ R1 b2: B4/4 D5 E5/2", "- L1 b3: R", "+ L1 b3: C3/2 D3"]


def test_new_bars_and_instruments_differ_alone(score):
    ops.edit(score, ["insert bars 1 at end"])
    assert ops.diff(score, 1)["bars"] == [{"bar": 5, "before": "", "after": "R1 b5: R\nL1 b5: R"}]
    ops.edit(score, ["add instrument violin"])
    bars = ops.diff(score, 2)["bars"]
    assert len(bars) == 5 and bars[1] == {"bar": 2, "before": "", "after": "violin.11 b2: R"}


def test_the_length_of_a_bar_and_the_order_of_the_parts(score):
    ops.edit(score, ["bar b4 length 3/4"])
    assert ops.diff(score, 1)["marks_added"] == ["bar b4 length 1/2."]
    ops.undo(score)
    assert ops.edit(score, ["bar b4 length 1/2."])["bars"] == [4] and not ops.diff(score, 2)["marks_added"]
    ops.edit(score, ["add instrument violin"])
    ops.edit(score, ["move instrument violin before piano"])
    assert ops.diff(score, 5)["marks_added"] == ["# parts: violin, piano"]


@pytest.fixture
def path(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, parts="violin", bars=2)
    ops.write(path, "11 b1: C5/2 D5")
    return path


def test_diff_prints_commands_that_edit_reads(path):
    ops.edit(path, ["dyn b1.1 p"])
    ops.edit(path, ["place dyn b1.1 above"])
    line, = ops.diff(path, 2)["marks_added"]
    ops.undo(path)
    assert line.startswith("place dyn ") and ops.edit(path, [line])["changed"]
