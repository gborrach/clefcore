"""The compact bar text: a line for each voice. `show` prints it, `write` and `append` read it and the long form."""
import json

import pytest

from clefcore.editing.cleftext import show, show_marks
from clefcore.editing.compact import expand, grouped, show_compact
from clefcore.editing.edit import EditError, apply_batch
from clefcore.interface import ops
from clefcore.interface.mcp import Server
from clefcore.interface.mcp_text import lean
from clefcore.interface.operations import BY_NAME
from clefcore.score.model import new_score
from clefcore.score.pitch import parse_key, parse_meter


def make(*commands, bars=2, parts=("violin",), meter="4/4"):
    return apply_batch(new_score(parse_meter(meter), parse_key("C"), bars, parts), commands).score


@pytest.mark.parametrize("long, compact", [
    ("1 C5 1/4; 2 D5 1/4; 3 E5 1/2", "C5/4 D5 E5/2"),
    ("1 C5 1/4.; 2+1/8 D5 1/8; 3 r 1/4; 4 E5 1/4 stacc acc", "C5/4. D5/8 r/4 E5(stacc,acc)"),
    ("1 C5+E5~ 1/2; 3 C5?+E5^2=90 1/4; 4 F5/diamond 1/4", "C5+E5~/2 C5?+E5^2=90/4 F5/diamond"),
    ("1 gD5 1/8; 1 C5 1/2; 1 aD5 1/16; 3 GB4 1/4; 3 C5 1/2", "gD5 C5/2 aD5/16 GB4/4 C5"),
    ("1 C5 1/12; 1+1/12 D5 1/12; 1+1/6 E5 1/12; 2 F5 3/4", "C5/12 D5 E5 F5*3/4"),
    ("1 R 1", "R"), ("1 C5 1", "C5/1"),
    ("1 C5 1/2; 3 D5 1/20; 3+1/20 D5 1/20; 3+1/10 D5 1/20; 3+3/20 D5 1/20; 3+1/5 D5 1/20; 4 r 1/4", "C5/2 D5/20 D5 D5 D5 D5 r/4"),
])
def test_both_forms_say_the_same(long, compact):
    if "3/4" in long:
        compact = compact.replace("F5*3/4", "F5/2.")
    score = make(f"write b1 | 11: {long}")
    assert show_compact(score, 1, 1) == f"11 b1: {compact}"
    assert make(f"write 11 b1: {compact}") == score


def test_voices_bars_and_what_stays():
    score = make("write b1 | R1: 1 C5 1 | R2: 1 E4 1 | L1: 1 C3 1", "write b3 | R1: 1 D5 1 | R2: 1 F4 1", bars=3, parts=("piano",))
    text = show_compact(score)
    assert text == "R1 b1: C5/1 | R | D5/1\nR2 b1: E4/1 | - | F4/1\nL1 b1: C3/1 | R | R"
    assert show(apply_batch(score, [f"write {x}" for x in text.splitlines()]).score) == show(score)
    assert show_compact(apply_batch(score, ["write R1 b1: - | G5/1"]).score).startswith("R1 b1: C5/1 | G5/1 | D5/1")


def test_a_line_holds_eight_bars_and_writing_adds_bars():
    score = make("write 11 b1: " + " | ".join(["C5/1"] * 10), bars=1)
    assert len(score.bars) == 10 and [x[:7] for x in show_compact(score).splitlines()] == ["11 b1: ", "11 b9: "]


def test_a_beat_stands_in_brackets_after_a_gap():
    score = make("write --fill 11 b1: [2] C5/4 [4+1/8] D5/8")
    assert show(score, 1, 1) == show(make("write --fill b1 | 11: 2 C5 1/4; 4+1/8 D5 1/8"), 1, 1)


def test_a_pickup_and_music_without_a_meter():
    pickup = apply_batch(make("write 11 b1: C5/1"), ["add pickup 1/4"]).score
    first = pickup.bars[0].number
    assert show_compact(apply_batch(pickup, [f"write 11 b{first}: G4/8 A4"]).score).startswith(f"11 b{first}: G4/8 A4 | C5/1")
    free = make("meter b2 free", "write 11 b2: C5/4 D5/8 E5 F5/2.")
    assert show_compact(free, 2, 2) == "11 b2: C5/4 D5/8 E5 F5/2."


def test_append_and_insert_read_both_forms():
    score = make("write 11 b1: C5/1")
    assert apply_batch(score, ["append 11: D5/2 E5/2. F5/4"]).score == apply_batch(score, ["append 11: D5 1/2; E5 1/2.; F5 1/4"]).score
    free = make("meter b2 free", "write 11 b2: C5/4 D5")
    assert show_compact(apply_batch(free, ["insert notes before b2.2: E5/8 F5"]).score, 2, 2) == "11 b2: C5/4 E5/8 F5 D5/4"


@pytest.mark.parametrize("command, words", [
    ("write 11 b1: C5 D5/4", "11 b1: 'C5' needs a length"), ("write 11 b1: C5 1/4", "stands alone"), ("write 11 b1: C5/4; D5/4", "no beat"),
    ("write 11 b1: C5/1 D5", "the bar is full before its item 2"), ("write 11 b1: C5/1 |  | D5/1", "11 b2: the bar is empty"),
    ("write 11 b1: C5/1(loud)", "unknown mark 'loud'"), ("write 11 b1: [x] C5/1", "bad beat"), ("write 11 b1: C5/1 (stacc)", "bad item"),
    ("write 11 b1: C5/4", "does not fill the bar"), ("append 11: C5/4 | D5", "leave out the bar lines"), ("append 11: [2] C5/4", "leave out the beats")])
def test_refusals(command, words):
    with pytest.raises(EditError, match=words.replace("(", r"\(")):
        make(command)


def test_commands_of_one_voice():
    assert expand('violin.11: dyn b5.1 p; slur b5.1 b5.3; text b6.1 "a; \\"b5\\"";') == [
        "dyn violin.11/b5.1 p", "slur violin.11/b5.1 b5.3", 'text violin.11/b6.1 "a; \\"b5\\""']
    assert expand("append R1: C5/4 D5") == ["append R1: C5/4 D5"] and expand("R1: mark n000012 stacc") == ["mark n000012 stacc"]
    lines = ["repeat b1-b2", "dyn R/b1.1 p", 'text R/b1.2 "x; y"', "tuplet 3:2 R1/b1.1 b1.2", "# kept R/b1.1 other"]
    assert grouped(lines) == ["repeat b1-b2", 'R: dyn b1.1 p; text b1.2 "x; y"', "tuplet 3:2 R1/b1.1 b1.2", "# kept R/b1.1 other"]
    assert [y for x in grouped(lines) for y in expand(x)] == lines


def test_the_signs_of_the_bars_asked_for():
    score = make("write 11 b1: C5/4 D5 E5 F5 | C5/4 D5 E5 F5 | C5/4 D5 E5 F5", "dyn b1.1 p", "dyn b3.1 f", "slur b1.3 b2.2", "cresc b3.1 b3.4", "repeat b1-b3",
                 'lyrics b1.1 "one two three four five six"', bars=4)
    assert show_marks(score, None, 2, 2).splitlines() == ["repeat b1-b3", "slur 11/b1.3 b2.2", 'lyrics 11/b2.1 "five six"']
    assert "dyn b3.1 f" in show_marks(score, None, 3, 3) and "slur" not in show_marks(score, None, 3, 3)
    assert show_marks(score, None, 1, 4) == show_marks(score)


def test_an_error_names_the_command_that_was_given(tmp_path):
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=2, parts="violin")
    with pytest.raises(ops.ClefcoreError) as error:
        ops.edit(path, ["11: dyn b1.1 p; dyn b2.1 f", "dyn b9.1 p"])
    assert error.value.to_dict()["command_index"] == 2
    assert ops.edit(path, ["11: dyn b1.1 p; dyn b2.1 f"])["version"] == 1
    assert ops.log(path)["versions"][0]["message"] == "11: dyn b1.1 p; dyn b2.1 f"


def test_answers_over_mcp_leave_out_what_is_empty(tmp_path):
    server = Server()

    def call(name, **arguments):
        text = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})["result"]["content"][0]["text"]
        return json.loads(text)
    call("new", path=str(tmp_path / "a.clef"), parts="violin", bars=2)
    assert call("write", text="11 b1: C5/4(stacc) D5 E5 F5") == {"ok": True, "version": 1, "changed": True, "bars": [1]}
    assert call("check") == {"ok": True, "version": 1, "valid": True}
    rows = call("view", kind="notation", bars="b1")["notation"]["parts"][0]["notes"].splitlines()
    assert rows[0].startswith("id event bar beat") and len(rows) == 5 and rows[1].endswith("marks=staccato")
    whole = ops.view(str(tmp_path / "a.clef"), "notation", "b1")
    assert whole["schema"] and isinstance(whole["notation"]["parts"][0]["notes"], list)          # Python and --json keep every field


def test_a_table_keeps_values_apart():
    rows = [{"id": "a", "text": "two words", "n": 1}, {"id": "-", "n": 2, "ok": False}, {"id": "c", "text": "x=y", "n": [1, 2]}]
    table = lean({"schema": "x", "found": rows, "none": []}, BY_NAME["find"])
    assert table == {"found": 'id text n\na "two words" 1\n"-" - 2 ok=false\nc "x=y" 1,2'}


def test_bars_that_do_not_follow_each_other(tmp_path, capsys):
    from clefcore.interface.cli import main
    path = str(tmp_path / "a.clef")
    ops.new(path, bars=12, parts="violin")
    ops.write(path, "11 b1: " + " | ".join(f"{'CDEFGAB'[n % 7]}5/1" for n in range(12)))
    ops.edit(path, ["slur b2.1 b6.1", "dyn b4.1 p", "dyn b5.1 f"])
    text = "11 b2: D5/1\n11 b4: F5/1\n11 b6: A5/1 | B5/1 | C5/1"
    for bars in ("b2,b4,b6-b8", "b6-b7, b4, b2 b8", "b2,b2,b4,b6-b8,b7"):
        assert ops.show_text(path, bars)["text"] == text
    assert ops.show_text(path, "b2,b4", long=True)["text"] == "b2 | 11: 1 D5 1\nb4 | 11: 1 F5 1"
    assert ops.show_text(path, "b2,b4,b6", marks=True)["marks"].splitlines() == ["slur 11/b2.1 b6.1", "dyn b4.1 p"]
    for argv in (["b2", "b4", "b6-b8"], ["b2,b4", "--part", "violin", "b6-b8"], ["--part", "violin", "b2,b4,b6-b8"]):
        assert main(["show", path, *argv]) == 0 and capsys.readouterr().out.strip() == text
    assert main(["show", path]) == 0 and capsys.readouterr().out.count("\n") == 2
    for bars, words in (("b2,b40", "no bar 40"), ("b2,x", "bad bar range 'x'"), ("b5-b2", "the end comes before")):
        with pytest.raises(ops.ClefcoreError, match=words):
            ops.show_text(path, bars)
