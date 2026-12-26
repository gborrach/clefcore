"""`diff` and `compare` are twins: they take the same kinds, put each change in the same one, and end with the same exit code."""
import shutil

import pytest
from clefcore.history.project import Project
from clefcore.interface import ops
from clefcore.interface.cli import main
from clefcore.review.kinds import GRAPHICS

from helpers import piece

KINDS = ("notes", "notation", "playback", "graphics")
# a command, the kinds in which it shows, and what `diff` prints of it: the older line, then the newer one
CHANGES = [
    ("pitch b1.1:D5 E5", {*KINDS}, None),
    ("remove slur piano.R1/b1.1", {"notation"}, (["slur piano.R1/b1.1 b1.3"], [])),
    ("mark piano.R1/b1.1 marcato", {"notation"}, None),
    ("fingering piano.R1/b1.1:D5 2", {"notation"}, None),
    ("grace piano.R1/b1.1 C5", {"notation"}, None),
    ("dyn piano.R/b1.1 f", {"notation"}, (["dyn piano.R/b1.1 p"], ["dyn piano.R/b1.1 f"])),
    ("dyn piano.R/b1.1 p=60", {"playback"}, (["dyn piano.R/b1.1 p"], ["dyn piano.R/b1.1 p=60"])),
    ("tempo b1.1 90 1/4", {"notation", "playback"}, (['tempo b1.1 96 1/4 "Andante"'], ["tempo b1.1 90 1/4"])),
    ("sound piano volume 40", {"playback"}, ([], ["sound piano/b1 volume 40"])),
    ("stem piano.R1/b1.1 up", {"graphics"}, ([], ["stem piano.R1/b1.1 up"])),
    ("place dyn piano.R/b1.1 above", {"graphics"}, ([], ["place dyn piano.R/b1.1 above"])),
    ("bar b2 system-break on", {"graphics"}, ([], ["bar b2 system-break on"])),
    ('meta title "Other"', {"notation"}, (['meta title "Test"'], ['meta title "Other"'])),
]
# a command, the kind of a sign that it adds, and how `compare` lists it: in the bars of a part, or of the whole score
SIGNS = [
    ('text piano.R/b1.1 "dolce"', "notation", 'text R/b1.1 "dolce"'),
    ("rehearsal b1 B", "notation", 'rehearsal b1 "B"'),
    ("volta b2 1", "notation", "volta b2 to b2 1"),
    ("jump b2 segno", "notation", "jump b2 segno"),
    ('movement b2 "Second"', "notation", 'movement b2 "Second"'),
    ("barline b1 double", "notation", "barline b1 double"),
    ("clef piano.L/b2.1 treble", "notation", "clef L/b2.1 treble"),
    ("courtesy piano.R1/b1.1:D5", "notation", "R/b1.1:D5? cautionary accidental"),
    ("notehead piano.R1/b1.1:D5 diamond", "notation", "notehead R/b1.1:D5 diamond"),
    ("figured-bass piano.L/b2.1 6", "notation", "figured-bass L/b2.1 6"),
    ("chord symbol piano.R/b2.1 Cm7", "notation", "chord symbol R/b2.1 Cm7"),
    ('lyrics piano.R1/b1.1 "la"', "notation", 'lyrics R/b1.1 "la"'),
    ("cresc piano.R/b2.1 b2.3", "notation", "cresc R/b2.1 to b2.3"),
    ("dim piano.R/b2.1 b2.3", "notation", "dim R/b2.1 to b2.3"),
    ("pedal piano.L/b2.1 b2.3", "notation", "pedal L/b2.1 to b2.3"),
    ("gliss piano.R1/b1.1:D5 b1.3", "notation", "gliss R/b1.1 to b1.3"),
    ('rit piano.R/b1.1 b1.3 "rit."', "notation", "rit R/b1.1 to b1.3"),
    ('accel piano.R/b1.1 b1.3 "accel."', "notation", "accel R/b1.1 to b1.3"),
    ('dashes piano.R/b1.1 b1.3 "cresc"', "notation", 'dashes R/b1.1 to b1.3 "cresc"'),
    ("tremolo piano.R1/b2.1 2", "notation", "tremolo2 R/b2.1"),
    ("arpeggio b1.2", "notation", "arpeggio R/b1.2"),
    ("velocity piano.R1/b1.1:D5 90", "playback", "velocity R/b1.1:D5 90"),
    ("sound piano pan 30", "playback", "sound b1.1 pan 30"),
    ("sound piano program 5", "playback", "sound b1.1 program 5"),
    ("rest piano.L/b2.1 hidden", "graphics", "rest L/b2.1 hidden"),
    ("color piano.R1/b1.1:D5 #C00000", "graphics", "color R/b1.1:D5 #C00000"),
    ("bracket piano.R1/b2.1 no", "graphics", "bracket R/b2.1 no"),
    ("beam piano.R1/b1.1 b1.3", "graphics", "beam R/b1.1 to R/b1.3"),
    ("written-key piano Db", "graphics", "written-key Db"),
    ("cross-staff piano.L/b1.1 yes", "graphics", "cross-staff L/b1.1 yes"),
    ("size piano.R1/b2.1 small", "graphics", "size R/b2.1 small"),
    ("bar b2 page-break on", "graphics", "bar b2 page-break on"),
    ("bar b2 count off", "graphics", "bar b2 count off"),
]


@pytest.fixture
def pair(tmp_path):
    """A project, and a copy of it that no edit changes."""
    path, copy = str(tmp_path / "a.clef"), str(tmp_path / "copy.clef")
    Project.create(path, piece())
    shutil.copy(path, copy)
    return path, copy


@pytest.mark.parametrize("command, shows, lines", CHANGES, ids=[c[0] for c in CHANGES])
def test_a_change_is_in_the_same_kinds_for_both(pair, command, shows, lines):
    path, copy = pair
    assert ops.edit(path, [command])["changed"]
    for kind in KINDS:
        d, c = ops.diff(path, 0, kind=kind), ops.compare(path, copy, kind=kind)
        assert d["same"] is c["same"] is (kind not in shows), kind
        named = {x.split(":")[0] for x in d["not_compared"]}
        assert named == {x.split(":")[0] for x in c["not_compared"]}, kind
        if kind not in shows:                                  # never silent about a change that it does not show
            assert named and named <= shows
    whole, compared = ops.diff(path, 0), ops.compare(path, copy, kind="all")
    assert not whole["same"] and not compared["same"] and whole["not_compared"] == compared["not_compared"] == []
    if lines:
        assert (whole["marks_removed"], whole["marks_added"]) == lines
        assert {tuple(ops.diff(path, 0, kind=k)["marks_added"]) for k in shows} == {tuple(lines[1])}


@pytest.mark.parametrize("command, kind, text", SIGNS, ids=[c[0] for c in SIGNS])
def test_each_sign_is_in_one_kind_for_both(pair, command, kind, text):
    path, copy = pair
    assert ops.edit(path, [command])["changed"]
    for asked in KINDS:
        d, c = ops.diff(path, 0, kind=asked), ops.compare(path, copy, kind=asked)
        assert d["same"] is c["same"] is (asked != kind), asked
        for r in (d, c):
            assert [x.split(":")[0] for x in r["not_compared"]] == ([] if asked == kind else [kind]), asked
    row, = ops.compare(path, copy, kind="all")["signs"]
    assert row["extra"] == [text] and "missing" not in row


@pytest.mark.parametrize("command, line", [
    ("staff-lines piano 1", "staff lines of piano: score 1, reference 5"),
    ('group piano cl bracket "Winds"', 'part groups: score bracket over parts 1 to 2 "Winds", reference none'),
    ('rename instrument piano "Klavier"', 'name of piano: score "Klavier", reference "Piano"'),
])
def test_names_staves_and_groups_are_notation_for_both(pair, command, line):
    path, copy = pair
    assert ops.edit(path, [command])["changed"]
    assert ops.compare(path, copy)["structure"] == [line] and not ops.diff(path, 0, kind="notation")["same"]
    for r in (ops.compare(path, copy, kind="notes"), ops.diff(path, 0, kind="notes")):
        assert r["same"] and [x.split(":")[0] for x in r["not_compared"]] == ["notation"]


@pytest.mark.parametrize("command", ["pitch b1.1:D5 E5", "key b2 D", "key piano/b2 D", "meter b2 2/2", "repeat b1-b2 3"])
def test_what_changes_the_music_is_seen_by_both(pair, command):
    """A meter and a key, of one part too, are looked at with every kind, and a repeat with the signs."""
    path, copy = pair
    assert ops.edit(path, [command])["changed"]
    assert not ops.diff(path, 0)["same"] and not ops.compare(path, copy, kind="all")["same"]
    for asked in KINDS:
        assert ops.diff(path, 0, kind=asked)["same"] is ops.compare(path, copy, kind=asked)["same"], asked


def test_the_sounds_of_a_percussion_part_are_notation_for_both(tmp_path):
    path, copy = str(tmp_path / "a.clef"), str(tmp_path / "copy.clef")
    ops.new(path, bars=1, parts="drums")
    shutil.copy(path, copy)
    ops.edit(path, ["kit drums snare G5 x"])
    assert not ops.compare(path, copy)["same"] and not ops.diff(path, 0, kind="notation")["same"]
    assert ops.compare(path, copy, kind="notes")["same"] and ops.diff(path, 0, kind="notes")["same"]


def test_a_hidden_rest_is_still_a_rest(pair):
    """It changes how the score looks, not its notes nor how they are written."""
    path, copy = pair
    ops.edit(path, ["rest piano.L/b2.1 hidden"])
    assert ops.diff(path, 0, kind="notes")["bars"] == []
    assert ops.compare(path, copy)["not_compared"] == ops.diff(path, 0, kind="notation")["not_compared"] == [GRAPHICS]
    assert [b["bar"] for b in ops.diff(path, 0, kind="graphics")["bars"]] == [2]


def test_diff_leaves_out_what_was_not_asked_for(pair, capsys):
    path, _ = pair
    ops.edit(path, ["pitch b1.1:D5 E5", "mark piano.R1/b2.1 marcato", "dyn piano.R/b2.1 f", "stem piano.R1/b2.1 up"])
    r = ops.diff(path, 0, kind="notes")
    assert [b["bar"] for b in r["bars"]] == [1] and r["marks_added"] == [] and not r["same"]
    assert [x.split(":")[0] for x in r["not_compared"]] == ["notation", "graphics"]
    assert [b["bar"] for b in ops.diff(path, 0, kind="notation")["bars"]] == [1, 2]
    assert ops.diff(path, 0, kind="notation,graphics")["marks_added"] == ["dyn piano.R/b2.1 f", "stem piano.R1/b2.1 up"]
    capsys.readouterr()
    assert main(["diff", path, "0", "--kind", "playback"]) == 0
    assert "not compared: notation: signs and texts\n" in capsys.readouterr().out


def test_a_signs_change_is_not_a_change_of_notes(pair, capsys):
    path, _ = pair
    ops.edit(path, ["mark piano.R1/b2.1 marcato"])
    capsys.readouterr()
    assert main(["diff", path, "0", "--kind", "notes"]) == 0
    assert capsys.readouterr().out == "no differences in what was compared\nnot compared: notation: signs and texts\n"


def test_the_same_notes_written_in_another_way(tmp_path):
    """`diff` shows them as notes, since the bar was edited. `compare` names them, and lists them with `all`."""
    path, copy = str(tmp_path / "a.clef"), str(tmp_path / "copy.clef")
    ops.new(path, bars=1, parts="violin")
    ops.write(path, "11 b1: C5/1")
    shutil.copy(path, copy)
    ops.write(path, "11 b1: C5~/2 C5")
    assert [b["bar"] for b in ops.diff(path, 1, kind="notes")["bars"]] == [1]
    assert ops.compare(path, copy)["same"] and not ops.compare(path, copy, kind="all")["same"]


@pytest.mark.parametrize("words, code", [(["--exit-code"], 7), ([], 0), (["--exit-code", "--kind", "graphics"], 0), (["--exit-code", "--json"], 7)])
def test_the_exit_code_of_both(pair, words, code):
    path, copy = pair
    ops.edit(path, ["dyn piano.R/b1.1 f"])
    assert main(["diff", path, "0", *words]) == main(["compare", path, copy, *words]) == code
    assert main(["diff", path, "1", "--exit-code"]) == main(["compare", copy, copy, "--exit-code"]) == 0


@pytest.mark.parametrize("words, code", [(["compare", "{path}", "none.musicxml"], 6), (["compare", "{path}", "{copy}", "--kind", "sound"], 2),
                                         (["diff", "{path}", "9"], 2), (["diff", "{path}", "0", "--kind", "sound"], 2)])
def test_an_error_keeps_its_own_exit_code(pair, words, code):
    path, copy = pair
    ops.edit(path, ["dyn piano.R/b1.1 f"])
    assert main([w.format(path=path, copy=copy) for w in words] + ["--exit-code"]) == code


def test_both_have_the_same_options():
    from clefcore.interface.operations import BY_NAME
    mine, theirs = (BY_NAME[name] for name in ("diff", "compare"))
    options = [{p.arg: p.help for p in op.params if not p.positional and p.arg != "version"} for op in (mine, theirs)]
    assert options[0] == options[1] and "kind" in options[0] and mine.extra["exit_code"] and theirs.extra["exit_code"]
