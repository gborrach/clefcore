"""What an edit answers: with `diff`, the bars before and after and the signs that came and went, as the operation `diff` gives them."""
import json

import pytest
from clefcore.interface import ops
from clefcore.interface.cli import main
from clefcore.interface.mcp import Server


@pytest.fixture
def path(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=3, parts="violin")
    ops.write(path, "11 b1: C5/2 D5 | G5/2 E5 | F5/1")
    ops.edit(path, ["dyn b2.1 p"])
    return path


CALLS = [
    ("edit", {"commands": ["pitch b2.1:G5 E5", "dyn b2.1 f"]}),
    ("edit", {"commands": ["insert bars 1 after b1", "slur b3.1 b3.3"]}),
    ("write", {"text": "11 b1: C5/1"}),
    ("append", {"lane": "11", "text": "A5/2 B5"}),
]


@pytest.mark.parametrize("name, given", CALLS, ids=["edit", "insert", "write", "append"])
def test_an_edit_says_what_diff_says(path, name, given):
    before = ops.info(path)["version"]
    seen = getattr(ops, name)(path, dry_run=True, diff=True, **given)
    assert ops.info(path)["version"] == before
    done = getattr(ops, name)(path, diff=True, **given)
    said = ops.diff(path, before)
    assert seen["diff"] == done["diff"] == {k: said[k] for k in done["diff"]} and done["diff"]["bars"]


def test_the_short_answer_is_the_usual_one(path):
    assert "diff" not in ops.edit(path, ["dyn b2.1 f"])


def test_an_edit_that_changes_nothing_has_an_empty_diff(path):
    r = ops.edit(path, ["dyn b2.1 p"], diff=True)
    assert not r["changed"] and not any(r["diff"].values())


def test_the_command_line_prints_the_lines(path, capsys):
    capsys.readouterr()
    lines = "- 11 b2: G5/2 E5\n+ 11 b2: E5/2 E5\n+ dyn b2.1 f\n- dyn b2.1 p\n"
    assert main(["edit", path, "pitch b2.1:G5 E5", "dyn b2.1 f", "--diff", "--dry-run"]) == 0
    assert capsys.readouterr().out == "would change bars 2:\n" + lines
    assert main(["edit", path, "pitch b2.1:G5 E5", "dyn b2.1 f", "--diff"]) == 0
    assert capsys.readouterr().out == "version 3: changed bars 2\n" + lines


def test_a_long_answer_is_cut_and_says_so(tmp_path):
    server = Server()
    server.call("new", {"path": str(tmp_path / "long.clef"), "parts": "violin", "bars": 3000})
    text = "\n".join(f"11 b{n}: C5/4 D5 E5 F5" for n in range(1, 3001))
    reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "write", "arguments": {"text": text, "diff": True}}})
    data = json.loads(reply["result"]["content"][0]["text"])
    assert data["ok"] and data["truncated"]["fields"][0]["field"] == "diff.bars" and len(data["diff"]["bars"]) > 100
