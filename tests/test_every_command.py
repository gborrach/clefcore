"""What holds for every edit command: the examples of the guide, one by one and in pairs.

A new command is tried here as soon as it has an example."""
import random
import re
import sys
from functools import cache
from pathlib import Path

import pytest

from clefcore.editing.edit import touched_bars
from clefcore.history.project import Project as Stored
from clefcore.interface import ops

sys.path.insert(0, str(Path(__file__).parent))

from test_guide_topics import EXAMPLES, SETUP, _project  # noqa: E402

COMMANDS = [example for _, example in EXAMPLES]
SAID = ("changed", "bars", "warnings", "dropped", "left_out", "notes")

# what MusicXML cannot say, so that the score read back differs
NOT_IN_MUSICXML = {
    "tuplet 3:2 b4.1 b4.1+1/3": "the lengths alone say the same tuplet",
    "tie R1/b1.4:C5 to R2": "a rest as long as its bar is read as a whole-bar rest",
    "tie b5.1:E5 from-before": "a tie from before is read only at a second ending",
    "jump b5 segno B": "one segno needs no name",
    'movement b5 "Adagio"': "a plain file has one movement",
}


@pytest.fixture
def before(tmp_path):
    """The project that an example needs, before the command."""
    def make(example: str, name: str = "p") -> str:
        folder = tmp_path / name
        folder.mkdir()
        path = _project(folder, example)
        if example in SETUP:
            ops.edit(path, SETUP[example])
        return path
    return make


def _score(path):
    return Stored.open(path).score


def _shown(path, bars="", ids=False):
    text = ops.show_text(path, bars=bars, marks=True, ids=ids)
    return text["text"], text.get("marks", "")


@pytest.mark.parametrize("command", COMMANDS)
def test_a_dry_run_says_what_the_edit_does(before, command):
    path = before(command)
    score = _score(path)
    said = ops.edit(path, [command], dry_run=True)
    assert _score(path) == score
    done = ops.edit(path, [command])
    assert {k: said.get(k) for k in SAID} == {k: done.get(k) for k in SAID}


@pytest.mark.parametrize("command", COMMANDS)
def test_undo_and_redo_are_exact(before, command):
    path = before(command)
    first = _score(path)
    if not ops.edit(path, [command])["changed"]:
        pytest.skip("the example changes nothing here")
    after = _score(path)
    ops.undo(path)
    assert _score(path) == first
    ops.redo(path)
    assert _score(path) == after and ops.check(path)["valid"]


@pytest.mark.parametrize("command", COMMANDS)
def test_only_the_bars_that_are_named_change(before, command):
    path = before(command)
    old = _score(path)
    shown = {b.number: _shown(path, f"b{b.number}", ids=True) for b in old.bars}
    named = ops.edit(path, [command])["bars"]
    new = _score(path)
    if [b.number for b in new.bars] != list(shown):
        pytest.skip("bars came or went")
    for number, text in shown.items():
        if number not in named:
            assert _shown(path, f"b{number}", ids=True) == text, f"bar {number} changed too; named {named}"
    assert named == touched_bars(old, new)


@pytest.mark.parametrize("command", COMMANDS)
def test_files_keep_what_a_command_wrote(before, tmp_path, command):
    path = before(command)
    ops.edit(path, [command])
    for name in ("a.cleft", "a.musicxml"):
        ops.export(path, str(tmp_path / name))
        ops.import_file(str(tmp_path / name), str(tmp_path / f"{name}.clef"))
        same = _shown(str(tmp_path / f"{name}.clef")) == _shown(path)
        assert same != (name == "a.musicxml" and command in NOT_IN_MUSICXML), name


@pytest.mark.parametrize("command", COMMANDS)
def test_everything_can_read_what_a_command_wrote(before, tmp_path, command):
    path = before(command)
    ops.edit(path, [command])
    assert ops.describe(path)["text"] and ops.view(path, "notation,graphics,playback") and ops.summary(path) and ops.find(path, kind="all")
    ops.export(path, str(tmp_path / "a.mid"))
    if "drums" not in command:                               # kern has no percussion here
        ops.export(path, str(tmp_path / "a.krn"))


@cache
def _pairs() -> list[tuple[str, str]]:
    """Pairs of commands that work on the same small score, the same ones each time."""
    alone = [x for x in COMMANDS if x not in SETUP and not re.search(r"piano|violin|drums|\b[RL]\d?\b", x)]
    return random.Random(1).sample([(a, b) for a in alone for b in alone], 150)


@pytest.mark.parametrize("part", range(5))
def test_two_commands_together_are_as_one_after_the_other(before, part):
    for k, (one, two) in enumerate(_pairs()[part::5]):
        together, apart = before("b1", f"t{k}"), before("b1", f"a{k}")

        def code(path, commands):
            try:
                ops.edit(path, commands)
            except ops.ClefcoreError as exc:
                return exc.code
            return 0
        whole, steps = code(together, [one, two]), code(apart, [one]) or code(apart, [two])
        assert bool(whole) == bool(steps), (one, two)
        if not whole:
            assert _shown(together) == _shown(apart), (one, two)


def test_the_list_of_exceptions_is_not_longer_than_needed():
    assert set(NOT_IN_MUSICXML) <= set(COMMANDS)
