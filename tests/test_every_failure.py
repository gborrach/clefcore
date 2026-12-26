"""A batch that fails says every command that failed, and which errors may only follow from an earlier one."""
import pytest

from clefcore import ClefcoreError, Project
from clefcore.editing.failures import Failure, may_follow
from clefcore.interface import cli, ops


def failed(commands, parts="violin", bars=2, **given) -> list[tuple[int, bool]]:
    """The number of each command that failed, and whether it may follow from an earlier one."""
    song = Project.new(bars=bars, parts=parts)
    before = song.to_bytes()
    with pytest.raises(ClefcoreError) as error:
        song.edit(commands, **given)
    assert song.to_bytes() == before
    details = error.value.details
    rows = details.get("failed", [{"command_index": details["command_index"], "command": details["command"], "error": error.value.message}])
    first = {**{"suggestion": None}, **rows[0]}
    assert (error.value.code, first["command_index"], first["command"], first["error"], first["suggestion"]) == (
        2, details["command_index"], details["command"], error.value.message, details.get("suggestion"))
    return [(x["command_index"], x.get("may_follow", False)) for x in rows]


@pytest.mark.parametrize("dry_run", [False, True])
def test_the_batch_of_the_issue(dry_run):
    batch = ["slurr b1.1 b1.2", "dyn b99.1 f", "dyn b1.1 mf"]
    assert failed(batch, dry_run=dry_run) == [(1, False), (2, False)]
    with pytest.raises(ClefcoreError) as error:
        Project.new(bars=2, parts="violin").edit(batch, dry_run=dry_run)
    assert "did you mean slur" in error.value.message and "no bar 99" in error.value.details["failed"][1]["error"]


def test_one_mistake_is_told_as_before():
    with pytest.raises(ClefcoreError) as error:
        Project.new(bars=2, parts="violin").edit(["dyn b1.1 p", "dyn b9.1 f"])
    assert error.value.details == {"command_index": 2, "command": "dyn b9.1 f"}


@pytest.mark.parametrize("commands, found", [
    (["add instrument flutte --id fl", "dyn fl/b1.1 p", "dinn b1.1 p"], [(1, False), (2, True), (3, False)]),      # no part; an unknown command never follows
    (["insert bars x after b2", "dyn b3.1 p"], [(1, False), (2, True)]),                                               # no bar
    (["insrt bars 2 after b2", "dyn b3.1 p"], [(1, False), (2, True)]),                                                # it was meant to add them
    (["meter b1 5/x", "write 11 b2: C5/4 D5 E5 F5 G5"], [(1, False), (2, True)]),                                      # the bar is not longer
    (["copy b9", "paste b1"], [(1, False), (2, True)]),                                                                # nothing is copied
    (["mark b1.1 zz", "dyn b2.1 zz"], [(1, False), (2, False)]),
    (["mark b1.1 zz", "dyn b1.1 zz"], [(1, False), (2, True)]),                                                        # the same bar
    (["slur b1.1 zz", "slur b1.1 b7.1", "dyn b5.1 p"], [(1, False), (2, True), (3, True)]),                          # inside the bars of the second
    (["write 11 b1: C5/1 | D5/1 | X", "dyn b3.1 p", "dyn b4.1 p"], [(1, False), (2, True), (3, False)]),              # it goes on to b3
    (["tempo b99.1 96", "dyn b99.1 f", "slur b99.1 b99.2"], [(1, False), (2, False), (3, False)]),                      # no bar 99, three times
    (["add instrument flutte --id fl", "dyn fl/b1.1 p", "mark fl/b1.1 stacc"], [(1, False), (2, True), (3, True)]),
    (['text b8.1 "add b9 --shift"', "dyn b9.1 p"], [(1, False), (2, False)]),
])
def test_what_may_follow_from_an_earlier_error(commands, found):
    assert failed(commands) == found


def test_a_part_that_both_name():
    assert failed(["sound violin zz", "dyn violin/b2.1 zz", "dyn piano.R/b2.1 p", "dyn piano.R/b1.1 zz"], "violin,piano") == [
        (1, False), (2, True), (4, False)]


def test_a_command_for_one_voice_holds_several():
    """It keeps its number, also when it cannot be read or another one fails before it."""
    assert failed(["violin.11: dyn b9.1 p; dyn b1.1 p; dyn b8.1 p", "violin.11: write b1: C5"]) == [(1, False), (1, True), (2, True)]
    assert failed(["dyn b9.1 p", "violin.11: write b1: C5"]) == [(1, False), (2, False)]


def test_write_says_every_line_that_failed():
    song = Project.new(bars=2)
    with pytest.raises(ClefcoreError) as error:
        song.write("R1 b1: C5/4 X\nL1 b1: C3/1\nL1 b2: C3/3 Y\nR1 b1: C5/2")
    rows = error.value.details["failed"]
    assert [x["command_index"] for x in rows] == [1, 3] and not any("may_follow" in x for x in rows)      # notes do not depend on other notes
    assert song.info()["version"] == 0


def test_a_long_list_is_cut():
    with pytest.raises(ClefcoreError) as error:
        Project.new(bars=2, parts="violin").edit([f"dyn b{n}.1 p" for n in range(3, 28)])
    assert len(error.value.details["failed"]) == ops.SHOWN == 20 and error.value.details["failed_left_out"] == 5
    assert str(error.value).endswith("and 5 more commands failed")


def test_the_rules_of_the_score_and_the_limit_wait_for_the_mistakes():
    song = Project.new(bars=2, parts="violin")
    song.write("11 b1: C5/4 D5 E5 F5")
    with pytest.raises(ClefcoreError) as error:
        song.edit(["dyn b9.1 p", "dyn b2.1 p"], only_bars="b1")
    assert "no bar 9" in error.value.message and "failed" not in error.value.details


def test_something_missing_after_a_mistake_does_not_hide_it(monkeypatch):
    from clefcore.adapters import extras

    def missing(*a):
        raise extras.MissingComponent("music21 is not installed")
    monkeypatch.setattr(extras, "abc_events", missing)
    song = Project.new(bars=2, parts="violin")
    for batch, code in ((["dyn b9.1 p", "write 11/b1 abc: CDEF"], 2), (["write 11/b1 abc: CDEF", "dyn b9.1 p"], 4)):
        with pytest.raises(ClefcoreError) as error:
            song.edit(batch)
        assert error.value.code == code


def test_the_clipboard_is_as_it_was():
    song = Project.new(bars=2, parts="violin")
    with pytest.raises(ClefcoreError):
        song.edit(["copy b1", "dyn b9.1 p"])
    with pytest.raises(ClefcoreError):
        song.edit(["paste b2"])


def test_the_command_line_shows_them(tmp_path, capsys):
    song = Project.new(tmp_path / "a.clef", bars=2, parts="violin")
    assert cli.main(["edit", song.path, "slurr b1.1 b1.2", "dyn b99.1 f"]) == 2
    assert capsys.readouterr().err.splitlines()[-2:] == ["command 2 failed too: no bar 99; bars are 1-2", "  dyn b99.1 f"]


def test_unknown_words_are_no_part():
    assert not may_follow(Failure(2, "dyn b2.1 zz", ""), [Failure(1, "dyn b1.1 zz", "first")])
    assert may_follow(Failure(2, "dyn b12.1 zz", ""), [Failure(1, "swap voices 11 12", "first")])
    assert may_follow(Failure(2, "dyn b1.1", ""), [Failure(1, "delete b1.1 --shift", "first")])
