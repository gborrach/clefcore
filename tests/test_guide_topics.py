"""Agents reach every command and option by asking clefcore."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import clefcore.editing
from clefcore.editing.edit import COMMANDS
from clefcore.editing.reference import ENTRIES
from clefcore.interface import ops

BARS = """b1 | violin.11: 1 E4 1/4; 2 G5 1/4; 3 A5 1/4; 4 C5 1/4
b2 | violin.11: 1 C5 1/4; 2 E5 1/4; 3 F#5 1/4; 4 G5 1/4
b3 | violin.11: 1 F#5 1/8; 1+1/8 G5 1/8; 2 A5 1/8; 2+1/8 G5 1/8; 3 E5 1/2
b1 | piano.R1: 1 E4 1/4; 2 G5 1/4; 3 A5 1/4; 4 C5 1/4 | piano.L1: 1 C3+E3+G3 1
b2 | piano.R1: 1 C5 1/4; 2 E5 1/4; 3 F#5 1/4; 4 G5 1/4 | piano.L1: 1 C3 1
b4 | violin.11: 1 C5 1/6; 1+1/6 D5 1/6; 1+1/3 E5 1/6; 3 F5 1/2
b3 | piano.R1: 1 F#5 1/8; 1+1/8 G5 1/8; 2 A5 1/8; 2+1/8 G5 1/8; 3 E5 1/2
b4 | piano.R1: 1 C5 1/6; 1+1/6 D5 1/6; 1+1/3 E5 1/6; 3 F5 1/2
b5 | piano.R1: 1 E5 1/2; 3 F5 1/2 | piano.R2: 1 C5 1/2; 3 D5 1/2"""

# what an example needs first
SETUP = {
    "kit drums snare auto": ["kit drums snare E5"],
    "append R1: E5/4 D5": ["delete b5-b8"],
    "append R1 from b5.3: E5/4 D5": ["delete b5-b8"], "append R1 in b5: E5/4 D5": ["delete b5-b8"],
    "insert notes before b1.1: E5/8 D5": ["delete b1.2 --shift"],
    'spelling chord b1.1 "mi7"': ["chord symbol b1.1 Dm7"],
    "arpeggio b1.1 across": ["write --fill b1 | 12: 1 C4 1/2"],
    "untie b1.4:C5": ["tie b1.4:C5"], "untie b1.4:C5 --chain": ["tie b1.4:C5"],
    "tie b5.1:E5 from-before": ["write b5 | 11: 1 E5 1"],
    "tie R1/b1.4:C5 to R2": ["write b2 | R1: 1 r 1 | R2: 1 C5 1"],
    "unmark b1.1 stacc": ["mark b1.1 stacc"],
    "swap voices R1 R2 in b1-b4": ["write b1 | R2: 1 C4 1"],
    "paste b7": ["copy b1-b2"], "paste b7 --octave up": ["copy b1-b2"],
    "remove dyn b1.1": ["dyn b1.1 p"], "remove slur R1/b1.1": ["slur R1/b1.1 b2.1"],
    "remove rehearsal b3": ["rehearsal b3 A"], "remove key b3": ["key b3 G"], "remove stacc b1.1": ["mark b1.1 stacc"], "remove barline b8": ["barline b8 double"], "remove clef L/b3": ["clef L/b3 treble"],
    "remove lyrics R1/b1.1 --verse 1": ['lyrics R1/b1.1 "la la"'],
    "meta composer": ['meta composer "Anon."'],
    "jump b8 ds-al-coda": ["jump b1 segno"],
    "place b1.1 stacc below": ["mark b1.1 stacc"], "place dyn b1.1 above": ["dyn b1.1 p"], "color dyn b1.1 #0000C0": ["dyn b1.1 p"],
    **dict.fromkeys(("place slur b1.1 below", "line slur b1.1 dashed", "line slur b1.1 auto"), ["slur b1.1 b1.3"]),
    **dict.fromkeys(("font text b1.1 italic", "font text b1.1 auto", "frame text b1.1 rectangle", "frame text b1.1 auto"), ['text b1.1 "dolce"']),
    "line pedal b1.1 signs": ["pedal b1.1 b1.3"], "point b1.1 down": ["mark b1.1 marc"],
    "rest R/b1.2 hidden": ["delete R/b1.2"], "rest b1-b2 hidden": ["delete b1.2"], "rest b1-b2 shown": ["delete b1.2", "rest b1-b2 hidden"],
    "position b1.2 +4": ["write b1 | 11: 1 C5 1/4; 2 r 1/4; 3 D5 1/2"],
}
EXAMPLES = [(name, example) for name, entry in ENTRIES.items() for example in entry.examples]


def _project(tmp_path, example: str) -> str:
    """Eight bars for the parts an example names: both, a piano when it names a hand, else a violin."""
    path = str(tmp_path / "score.clef")
    hand = re.search(r"\b[RL]\d?\b", example)
    if "drums" in example:
        ops.new(path, parts="drums", bars=8)
        ops.write(path, "b1 | 11: 1 kick+snare 1/4; 2 hihat 1/4; 3 r 1/2", fill=True)
        return path
    parts = ["violin", "piano"] if re.search("violin|piano", example) else ["piano" if hand else "violin"]
    ops.new(path, parts=",".join(parts), bars=8)
    lines = [x for x in BARS.splitlines() if x.split(" | ")[1].split(".")[0] in parts]
    if len(parts) == 1:
        lines = [x.replace(f"{parts[0]}.", "") for x in lines]
    ops.write(path, "\n".join(lines), fill=True)
    return path


def test_a_topic_answers_to_other_words():
    from clefcore.interface.topics import SYNONYMS, names
    assert set(SYNONYMS.values()) <= set(names()) and not set(SYNONYMS) & set(names())
    for asked in ("system-break", "Line break", "page break", "breaks", "layout"):
        assert "system-break SWITCH" in ops.guide(topic=asked)["text"], asked
    assert "proof (operation)" in ops.guide(topic="musescore")["text"]
    assert ops.guide(topic="line")["text"].startswith("line (edit command)")


def test_every_edit_command_has_an_entry():
    assert set(ENTRIES) == set(COMMANDS) | {"write", "append"}
    for entry in ENTRIES.values():
        assert entry.summary and entry.forms and entry.examples, entry.name


def test_every_option_in_the_code_is_documented():
    source = "\n".join((Path(clefcore.editing.__file__).parent / f"{m}.py").read_text(encoding="utf-8")
                       for m in ("edit", "commands"))
    in_code = set(re.findall(r'"(--[a-z][a-z-]*)"', source)) | {"from-grace", "to-grace"}
    documented = {flag.split()[0] for entry in ENTRIES.values() for flag, _ in entry.options}
    assert documented == in_code
    for entry in ENTRIES.values():
        syntax = " ".join(form for form, _ in entry.forms)
        assert {flag.split()[0] for flag, _ in entry.options} == \
            set(re.findall(r"--[a-z][a-z-]*|(?:from|to)-grace", syntax)), entry.name


@pytest.mark.parametrize("name, example", EXAMPLES)
def test_documented_examples_are_accepted(tmp_path, name, example):
    path = _project(tmp_path, example)
    if example in SETUP:
        ops.edit(path, SETUP[example])
    before = ops.log(path)["version"]
    if ops.edit(path, [example])["changed"]:                 # and `diff` shows what each one changed
        found = ops.diff(path, before)
        assert found["bars"] or found["marks_added"] or found["marks_removed"]


# ---- operations, topics and errors ----------------------------------------------------------

def _run(capsys, *argv):
    from clefcore.interface.cli import main
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_every_argument_is_described():
    from clefcore.interface.cli import build_parser
    from clefcore.interface.mcp import TOOLS
    commands = next(a for a in build_parser()._actions if a.dest == "command").choices
    for name, parser in commands.items():
        for action in parser._actions:
            assert action.help, f"clefcore {name} {action.dest}"
    for tool in TOOLS:
        assert tool["description"]
        for name, schema in tool["inputSchema"]["properties"].items():
            assert schema["description"], f"{tool['name']} {name}"


def test_the_list_names_every_operation_command_and_chapter():
    from clefcore.interface.operations import OPERATIONS
    from clefcore.interface.topics import CHAPTERS
    r = ops.guide(list=True)
    names = {(t["kind"], t["name"]) for t in r["topics"]}
    assert names == {("operation", op.name) for op in OPERATIONS} | {("edit command", n) for n in ENTRIES} \
        | {("chapter", n) for n in CHAPTERS}
    assert all(t["summary"] and t["name"] in r["text"] for t in r["topics"])
    assert len(r["text"]) < len(ops.guide()["text"]) / 2
    for kind, name in names:
        entries = ops.guide(name)["entries"]
        assert kind in {e["kind"] for e in entries} and ops.guide(name)["text"].strip()


def test_operation_entries_match_both_interfaces():
    from clefcore.interface.cli import build_parser
    from clefcore.interface.mcp import TOOLS
    from clefcore.interface.operations import OPERATIONS
    commands = next(a for a in build_parser()._actions if a.dest == "command").choices
    schemas = {t["name"]: t["inputSchema"] for t in TOOLS}
    for op in OPERATIONS:
        entry = next(e for e in ops.guide(op.name)["entries"] if e["kind"] == "operation")
        assert all(a["help"] for a in entry["arguments"])
        if op.cli:
            assert entry["examples"], op.name
            flags = {f for a in entry["arguments"] if a["cli"] for f in a["cli"].split(", ")}
            parser = commands[op.name]
            assert flags == {f for a in parser._actions if a.dest != "help"
                             for f in (a.option_strings or [a.metavar or a.dest])}, op.name
        if op.tool_name:
            named = {a["mcp"]: a for a in entry["arguments"] if a["mcp"]}
            assert set(named) == set(schemas[op.tool_name]["properties"])
            assert {n for n, a in named.items() if a["required"]} == set(schemas[op.tool_name]["required"])


def test_an_edit_command_as_data():
    r = ops.guide("slur")
    (entry,) = r["entries"]
    assert entry["kind"] == "edit command" and entry["syntax"][0]["form"].startswith("slur START END")
    assert {o["option"] for o in entry["options"]} == {"from-grace", "to-grace"}
    dynamics = next(v for v in ops.guide("dyn")["entries"][0]["values"] if v["name"] == "VALUE")
    assert "sffz" in dynamics["help"]
    assert [e["kind"] for e in ops.guide("join")["entries"]] == ["operation", "edit command"]
    assert [e["kind"] for e in ops.guide("invert")["entries"]] == ["edit command"]
    assert [e["kind"] for e in ops.guide("revert")["entries"]] == ["operation"]


def test_the_whole_guide_is_unchanged_without_a_topic(capsys):
    text = ops.guide()["text"]
    assert text.startswith("# clefcore guide for agents") and "## Bar text" in text
    assert _run(capsys, "guide") == (0, text + "\n", "")


def test_help_reaches_operations_and_edit_commands(capsys):
    assert _run(capsys, "help", "slur")[1] == ops.guide("slur")["text"] + "\n"
    for argv, words in ((["help"], "every command and edit command"), (["help", "export"], "--as-written")):
        with pytest.raises(SystemExit) as exc:
            _run(capsys, *argv)
        assert exc.value.code == 0 and words in " ".join(capsys.readouterr().out.split())


@pytest.mark.parametrize("argv, query", [
    (["guide", "slurr"], "clefcore guide slur"), (["exprot", "a", "b"], "clefcore guide export"),
    (["slur", "b1.1", "b1.2"], "clefcore guide slur"), (["guide", "qqqq"], "clefcore guide --list"),
])
def test_an_unknown_name_says_what_to_ask_next(capsys, argv, query):
    import json
    code, out, _ = _run(capsys, *argv, "--json")
    error = json.loads(out)
    assert code == error["exit_code"] == 2 and not error["ok"] and error["query"] == query
    code, _, err = _run(capsys, *argv)
    assert code == 2 and query in err


def test_a_misspelled_edit_command_names_the_closest(tmp_path):
    path = _project(tmp_path, "")
    with pytest.raises(ops.ClefcoreError) as exc:
        ops.edit(path, ["slurr b1.1 b1.2"])
    assert "did you mean slur" in exc.value.message and "clefcore guide slur" in exc.value.message


def test_the_mcp_guide_tool_takes_a_topic():
    from clefcore.interface.mcp import Server
    server = Server()
    whole = server.call("guide", {})["text"]
    assert "Over MCP, `clefcore NAME FILE ...` is the tool NAME" in whole and "## Bar text" in whole
    listed = server.call("guide", {"list": True})["text"]
    assert len(listed) < len(whole) / 2
    for name in [t["name"] for t in ops.guide(list=True)["topics"]]:
        text = server.call("guide", {"topic": name})["text"]
        assert text.strip()
        assert f"- {name.replace('-', '_')}: " in listed or f"- {name}: " in listed or "no tool for it" in text


NEEDS_EXTRA = {"align", "fit", "render", "proof"}


def _operation_examples():
    from clefcore.interface.operations import OPERATIONS
    return [pytest.param(op.name, x, id=x) for op in OPERATIONS if op.cli for x in op.examples]


@pytest.mark.parametrize("name, example", _operation_examples())
def test_operation_examples_run(tmp_path, monkeypatch, capsys, name, example):
    import shlex
    from clefcore.interface.cli import build_parser
    argv = shlex.split(example)[1:]
    assert build_parser().parse_args(argv).command == name
    if name in NEEDS_EXTRA:
        return
    monkeypatch.chdir(tmp_path)
    ops.new("song.clef", parts="piano" if name in ("write", "append", "edit") else "violin,piano", bars=8)
    if name not in ("write", "append", "edit"):
        ops.edit("song.clef", ["write b1 | violin.11: 1 C5 1/4; 2 D5 1/4; 3 E5 1/2"])
        ops.edit("song.clef", ["dyn violin/b1.1 p"])
        ops.edit("song.clef", ["dyn violin/b2.1 f"])
        for v in (4, 5):
            ops.edit("song.clef", [f"rehearsal b{v} A"])
    if name == "redo":
        ops.undo("song.clef")
    for other in ("original.musicxml", "corrected.musicxml", "score.musicxml", "take.mid"):
        ops.export("song.clef", other)
    for other in ("base", "mine", "yours", "first", "second", "page-1", "page-2", "page-3", "violin", "piano"):
        ops.new(f"{other}.clef", parts="piano" if other != "violin" else "violin", bars=2)
    Path("commands.txt").write_text("dyn b1.1 mf\n", encoding="utf-8")
    if name in ("new", "import"):
        Path("song.clef").unlink()
    code, _, err = _run(capsys, *argv)
    assert code == 0, err
