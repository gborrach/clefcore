"""An edit limited to some bars and parts: it is applied whole, or refused with the command and the first place outside."""
import json

import pytest
from clefcore.interface import ops
from clefcore.interface.cli import main


@pytest.fixture
def path(tmp_path):
    """Twelve bars for a violin and a cello, with a slur over the bar line after b8."""
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=12, parts="violin,cello")
    ops.write(path, "violin.11 b1: " + " | ".join(["C5/4 D5 E5 F5"] * 12) + "\ncello.11 b1: " + " | ".join(["C3/2 G3"] * 12))
    ops.edit(path, ["slur violin.11/b8.1 b9.1"])
    return path


INSIDE = ["pitch violin.11/b6.1:C5 G5", "transpose violin/b5-b8 up M2", "cresc violin/b7.1 b8.4", "dyn violin/b6.1 f", "tempo b6 90", "barline b8 double",
          "repeat b5-b8", "stem violin.11/b8.1 up", "slur violin.11/b5.1 b8.1", 'lyrics violin/b5.1 "la la"', "write violin.11 b5: C5/1",
          "cresc violin/b8.1 b8.end", "rall violin/b8.1 b8.end"]                         # to the bar line, which is where b9 begins


@pytest.mark.parametrize("command", INSIDE)
def test_an_edit_inside_the_bars_is_the_usual_one(path, command):
    limited = ops.edit(path, [command], dry_run=True, only_bars="b5-b8")
    assert limited["changed"] and limited == ops.edit(path, [command], dry_run=True)


OUTSIDE = [
    ("pitch violin.11/b9.1:C5 G5", "b9 of violin (a note or a rest)"),
    ("dyn violin/b9.1 f", "b9 of violin (a sign or a text)"),
    ("slur violin.11/b7.1 b9.3", "b9 of violin (a line)"),
    ("slur violin.11/b7.1 b8.end", "b9 of violin (a line)"),          # a slur ends on a note, here the first of b9
    ("cresc violin/b8.1 b9.2", "b9 of violin (a line)"),
    ("remove slur violin.11/b8.1", "b9 of violin (a line)"),
    ("key b5 D", "b9 (the key)"),
    ("key violin/b5 D", "b9 of violin (the key in force)"),
    ("meter b5 3/4", "b9 (the bar moves)"),
    ("clef cello/b6.1 treble", "b9 of cello (the clef in force)"),
    ("change instrument violin/b6 viola", "b9 of violin (the instrument in force)"),
    ("sound violin/b9 volume 40", "b9 of violin (a sound)"),
    ("insert bars 1 after b5", "b9 (the bar moves)"),
    ("delete bars b6-b6", "b9 (the bar moves)"),
    ("copy violin/b1-b3 to b7", "b9 of violin"),
    ("tempo b9 90", "b9 (a tempo)"),
    ("volta b8-b9 1", "b9 (a volta)"),
    ("repeat b5-b9", "b9 (the bar line, a repeat or a break)"),
    ("rehearsal b9 B", "b9 (a rehearsal mark)"),
    ("jump b9 segno", "b9 (a jump)"),
    ('movement b9 "Trio"', "b9 (a movement)"),
    ('meta title "Air"', "the whole score (a text of the score)"),
    ("group violin cello bracket", "the whole score (a group of parts)"),
    ('rename instrument violin "Fiddle"', "violin (its name, instrument or staves)"),
    ("add instrument viola", "viola (a part comes or goes)"),
]


@pytest.mark.parametrize("command, place", OUTSIDE, ids=[c[0] for c in OUTSIDE])
def test_what_would_change_outside_is_named(path, command, place):
    version = ops.info(path)["version"]
    assert ops.edit(path, [command], dry_run=True)["changed"]
    with pytest.raises(ops.ClefcoreError) as error:
        ops.edit(path, ["dyn violin/b5.1 p", command, "dyn violin/b6.1 f"], only_bars="b5-b8")
    assert error.value.message.startswith(f"{place}") and "outside bars b5-b8" in error.value.message
    assert (error.value.code, error.value.details["command_index"], error.value.details["command"]) == (2, 2, command)
    assert ops.info(path)["version"] == version


@pytest.mark.parametrize("command, applied", [("pitch violin.11/b9.1:C5 G5", True), ("clef violin/b3.1 alto", True), ('rename instrument violin "Fiddle"', True),
                                              ("dyn cello/b1.1 f", False), ("transpose b5-b8 up M2", False), ("tempo b6 90", False), ("barline b8 double", False),
                                              ("append violin.11: C5 1/1", False), ("add instrument viola", False)])
def test_an_edit_limited_to_a_part(path, command, applied):
    """What belongs to the whole score is outside every part, also the bar that `append` adds to all of them."""
    if applied:
        assert ops.edit(path, [command], only_parts="violin")["changed"]
    else:
        with pytest.raises(ops.ClefcoreError, match="is outside violin and would change"):
            ops.edit(path, [command], only_parts="violin")


def test_bars_and_parts_together(path):
    given = {"only_bars": "b5-b6, b8", "only_parts": "violin, cello"}
    assert ops.edit(path, ["dyn violin/b5.1 f", "dyn cello/b8.1 f"], **given)["bars"] == [5, 8]
    with pytest.raises(ops.ClefcoreError, match="b7 of cello .a sign or a text. is outside bars b5-b6, b8 of violin, cello"):
        ops.edit(path, ["dyn cello/b7.1 f"], **given)


def test_bars_up_to_the_end_may_grow_and_shrink(path):
    assert ops.append(path, "violin.11", "C5/1 D5", only_bars="b9-b12")["bars"] == [13, 14]
    assert ops.edit(path, ["delete bars b10-b10"], only_bars="b9-b14")["changed"]


@pytest.mark.parametrize("given, says", [({"only_bars": "violin/b5"}, "give the bars alone"), ({"only_bars": "b99"}, "no bar 99"), ({"only_bars": "five"}, "bad bar range"),
                                         ({"only_parts": "oboe"}, "no part 'oboe'")])
def test_a_limit_that_is_wrong_is_refused(path, given, says):
    with pytest.raises(ops.ClefcoreError, match=says) as error:
        ops.write(path, "violin.11 b5: C5/1", **given)
    assert error.value.code == 2


def test_the_command_line_names_the_command(path, capsys):
    capsys.readouterr()
    assert main(["edit", path, "dyn violin/b5.1 p", "dyn violin/b9.1 f", "--only-bars", "b5-b8", "--json"]) == 2
    answer = json.loads(capsys.readouterr().out)
    assert answer["command_index"] == 2 and "only-bars" in answer["suggestion"]
