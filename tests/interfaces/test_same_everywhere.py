"""A call gives the same answer and writes the same files through Python, the command line and MCP."""
import inspect
import json
import sys
from importlib.util import find_spec
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from three import METHODS, Three, argv, fields  # noqa: E402

from clefcore import Project  # noqa: E402
from clefcore.interface.operations import BY_NAME, OPERATIONS  # noqa: E402

MUSIC = "violin.11 b1: C5/4 D5 E5(tr) F5\nviolin.11 b2: gG5/8 G5/2(ferm) A5\nclarinet.11 b1: C5/1\nclarinet.11 b2: E5/1"
META = {f: f"the {f}" for f in ("title", "subtitle", "composer", "arranger", "lyricist", "poet", "translator", "copyright")}

# (operation, arguments), one after the other on the same project, "a.clef" unless a third item names another
CALLS = [
    ("new", {"path": "a.clef", "meter": "4/4", "key": "D", "bars": 3, "parts": "violin,clarinet-bb", "tempo": "96 1/4 Andante", **META}),
    ("new", {"path": "a.clef"}),
    ("new", {"path": "pickup.clef", "pickup": "1/4", "bars": 1}),
    ("write", {"text": MUSIC, "dry_run": True}), ("write", {"text": MUSIC, "message": "the tune", "diff": True}),
    ("write", {"text": "violin.11 b3: C5/4"}), ("write", {"text": "violin.11 b3: C5/4", "fill": True}),
    ("append", {"lane": "clarinet.11", "text": "C5/4", "start": "b3.1"}), ("append", {"lane": "clarinet.11", "text": "D5/4 E5", "bar": "b3", "message": "go on"}),
    ("append", {"lane": "clarinet.11", "text": "D5/4", "dry_run": True, "diff": True}), ("append", {"lane": "viola.11", "text": "D5/4"}),
    ("edit", {"commands": ["dyn violin/b1.1 p", "slur violin.11/b1.1 b1.3", "repeat b1-b2", 'text violin/b2.1 "dolce"', "lyrics violin/b1.1 \"la la\""], "message": "signs"}),
    ("edit", {"commands": ["dyn violin/b1.1 f"], "dry_run": True, "diff": True}), ("edit", {"commands": ["dyn violin/b1.1 f", "slur violin.11/b99.1 b99.2"]}),
    ("edit", {"commands": ["slurr violin.11/b1.1 b1.2", "set length violin.11/b2.1 5/16", *["dyn violin/b99.1 f"] * 20]}),
    ("edit", {"commands": ["dyn violin/b1.1 mf"], "only_bars": "b1", "only_parts": "violin"}), ("edit", {"commands": ["tempo b2 1/4=1/8 \"L'istesso\""], "dry_run": True, "diff": True}), ("edit", {"commands": ["dyn violin/b2.1 mf"], "only_bars": "b1"}),
    ("write", {"text": "violin.11 b3: C5/4", "fill": True, "only_bars": "b1-b2", "only_parts": "violin"}), ("append", {"lane": "viola.11", "text": "D5/4", "only_bars": "b1", "only_parts": "clarinet"}),
    ("edit", {"commands": ["hide violin/b1.2", "hide clarinet/b1"], "dry_run": True}), ("edit", {"commands": ["concert-pitch on"], "dry_run": True, "diff": True}), ("edit", {"commands": ["copy violin/b1"]}), ("edit", {"commands": ["paste b3"]}),
    ("info", {}), ("check", {}), ("instruments", {}),
    ("show", {}), ("show", {"bars": "b1,b3", "part": "violin", "ids": True, "marks": True}), ("show", {"version": 1, "concert": True, "long": True}),
    ("describe", {"bars": "b1-b2", "part": "clarinet", "concert": True}), ("describe", {"version": 1}),
    ("view", {"kind": "notation,graphics,playback"}), ("view", {"kind": "notation", "bars": "b1", "part": "clarinet", "written_pitch": True, "version": 2}),
    ("view", {"kind": "playback", "as_written": True, "without_ornaments": True, "without_fermatas": True}), ("view", {"kind": "text"}),
    ("find", {"pattern": "C5; D5"}), ("find", {"kind": "dyn", "value": "p", "range": "violin/b1-b2"}), ("find", {"kind": "all"}),
    ("find", {"pitch": "C5", "mark": "tr", "lyrics": "la", "out_of_range": True, "text": "dolce", "bpm": "96", "tempo": "Andante"}),
    ("summary", {}), ("summary", {"part": "violin"}), ("summary", {"part": "viola"}),
    ("export", {"output": "a.musicxml"}), ("export", {"output": "a.mid"}), ("export", {"output": "a.krn"}), ("export", {"output": "a.cleft"}),
    ("export", {"output": "part.xml", "parts": "violin,clarinet", "each": True, "bars": "1-2", "ties": True, "unfold": True}),
    ("export", {"output": "plain", "format": "midi", "as_written": True, "without_ornaments": True, "without_fermatas": True}), ("export", {"output": "a.doc"}),
    ("import", {"source": "a.musicxml", "path": "back.clef", "strict": True}), ("import", {"source": "a.mid", "path": "midi.clef", "quantize": "1/8"}),
    ("import", {"source": "none.xml", "path": "none.clef"}),
    ("reference", {"source": "a.musicxml"}), ("reference", {}), ("compare", {}), ("compare", {"reference": "a.mid", "version": 1}), ("compare", {"reference": "a.musicxml", "version": 1, "kind": "notes"}), ("compare", {"reference": "a.musicxml", "version": 1}),
    ("compare-files", {"score": "a.mid", "reference": "a.musicxml", "kind": "notes"}), ("compare-files", {"score": "a.cleft", "reference": "a.clef"}), ("compare-files", {"score": "none.xml", "reference": "a.mid"}),
    ("apply-structure", {"dry_run": True}), ("apply-structure", {"reference": "a.musicxml"}), ("apply-structure", {}, "pickup.clef"),
    ("reference", {"clear": True}), ("compare", {}),
    ("performance", {"source": "a.mid"}), ("performance", {}), ("align", {}), ("align", {"performance": "a.mid", "parts": "violin", "version": 2, "unfold": True}),
    ("align", {"match": "a.match"}), ("align", {"match": "a.txt"}), ("fit", {}), ("fit", {"performance": "a.mid", "parts": "violin", "version": 2, "unfold": True}), ("performance", {"clear": True}),
    ("render", {"output": "bars.svg", "bars": "b1-b2", "parts": "violin", "version": 2, "engine": "verovio", "staff_size": 6}), ("render", {"output": "bars.gif"}), ("render", {"output": "bars.svg", "staff_size": 1.5}),
    ("proof", {"output": "pages.svg", "parts": "violin", "version": 2, "engine": "verovio", "staff_size": 5.5}),
    ("repair", {}), ("repair", {"codes": "repeated-sign", "dry_run": True, "message": "tidy"}), ("repair", {"codes": "typo"}),
    ("unfold", {"dry_run": True}), ("unfold", {"message": "as played"}),
    ("tag", {"name": "draft"}), ("tag", {"name": "first", "version": 1}), ("log", {}), ("log", {"limit": 2}), ("blame", {}), ("blame", {"bars": "b1-b2"}),
    ("diff", {"a": 0}), ("diff", {"a": 1, "b": 2}), ("diff", {"a": 0, "kind": "notes"}), ("diff", {"a": 99}), ("undo", {}), ("redo", {}), ("restore", {"version": "first"}), ("restore", {"version": 2}),
    ("flatten", {"output": "base.clef"}), ("flatten", {"output": "mine.clef"}), ("flatten", {"output": "yours.clef"}), ("flatten", {"output": "base.clef"}),
    ("edit", {"commands": ["dyn violin/b1.1 ff"]}, "mine.clef"), ("edit", {"commands": ["dyn violin/b3.1 pp", "key b3 G"]}, "yours.clef"),
    ("revert", {"version": 0, "dry_run": True}, "mine.clef"), ("revert", {"version": 0, "output": "old.clef", "message": "back"}, "mine.clef"),
    ("merge", {"base": "base.clef", "a": "mine.clef", "b": "yours.clef", "dry_run": True}),
    ("merge", {"base": "base.clef", "a": "mine.clef", "b": "yours.clef", "output": "merged.clef", "strict": True, "keep_signs": True, "message": "both"}),
    ("revert", {"version": 0}, "mine.clef"),
    ("join", {"a": "base.clef", "b": "yours.clef", "dry_run": True}), ("join", {"a": "base.clef", "b": "yours.clef", "output": "long.clef", "keep_signs": True, "message": "one piece"}),
    ("join", {"a": "base.clef", "b": "yours.clef", "more": ["mine.clef", "base.clef"], "output": "longer.clef"}), ("join", {"a": "base.clef", "b": "yours.clef", "more": ["none.clef"], "output": "no.clef"}),
    ("overlay", {"a": "base.clef", "b": "yours.clef", "align": "bar", "dry_run": True, "message": "together"}), ("overlay", {"a": "base.clef", "b": "back.clef", "output": "duo.clef"}),
    ("compact", {"keep_last": 2}), ("upgrade", {}), ("open", {"path": "a.clef"}), ("guide", {}), ("guide", {"list": True}), ("guide", {"topic": "slur"}), ("guide", {"topic": "slurr"}), ("guide", {"topic": "hairpin"}),
]


def session(folder: Path, look=lambda name, answer: None) -> dict[str, dict[str, set[str]]]:
    """Make every call; the fields of the answers, by operation, and those of the errors. `look` sees each answer."""
    three, found, failed = Three(folder), {}, 0
    for name, given, *where in CALLS:
        answer = three.call(name, *where, **given)
        failed += not answer["ok"]
        look(name, answer)
        for path, types in fields(answer).items():
            found.setdefault(name if answer["ok"] else "errors", {}).setdefault(path, set()).update(types)
    assert failed >= 10                                          # calls that fail are part of the session
    return found


def test_a_whole_session_is_the_same_everywhere(tmp_path):
    recorded = json.loads(Path(__file__).with_name("interfaces.json").read_text(encoding="utf-8"))["answers"]
    found = session(tmp_path)
    for name, known in recorded.items():
        if name == "align" and not find_spec("partitura"):
            known = {path: types for path, types in known.items() if path != "match"}    # the file that partitura writes
        if name in found:                                        # `align` and the drawings need extras
            now = {path: " or ".join(sorted(types)) for path, types in found[name].items()}
            assert now == known, f"{name}: its fields are not those recorded (test_recorded.py says how to record them)"


def test_the_session_uses_every_operation_and_argument():
    used = {(name, arg) for name, given, *_ in CALLS for arg in given} | {(name, "") for name, *_ in CALLS}
    wanted = {(op.name, arg) for op in OPERATIONS for arg in ("", *(p.arg for p in op.params))}
    assert used == wanted


@pytest.mark.parametrize("op", OPERATIONS, ids=lambda op: op.name)
def test_python_has_the_arguments_and_the_defaults_of_the_table(op):
    method = inspect.signature(getattr(Project, METHODS.get(op.name, op.name.replace("-", "_")))).parameters
    mine = {n: p for n, p in method.items() if n not in ("self", "author")}
    assert list(mine) == [p.arg for p in op.params]
    for p in op.params:
        python = mine[p.arg]
        if p.arg == "path" and op.name in ("new", "import"):
            assert python.default is None                              # in Python a project can be in memory
            continue
        assert python.default is inspect.Parameter.empty if p.required else python.default == p.default, p.arg
        assert p.positional or python.kind is python.KEYWORD_ONLY, f"{p.arg} is an option: it is given by name"
    if op.author and not op.project:
        assert method["author"].default == "user"


@pytest.mark.parametrize("op", [op for op in OPERATIONS if op.cli], ids=lambda op: op.name)
def test_the_command_line_shows_the_names_of_the_table(op):
    """Where another word reads better, it is one of these and no other."""
    renamed = {p.cli.lstrip("-"): p.arg for p in op.params if p.cli and p.cli.lstrip("-").replace("-", "_") != p.arg}
    assert renamed.items() <= {"file": "path", "at": "version", "from": "start", "in": "bar" if op.name == "append" else "range"}.items()
    assert argv(op.name, "a.clef", {})[0] == op.name and BY_NAME[op.name] is op


def test_commands_from_a_file(tmp_path, capsys, monkeypatch):
    import io

    from clefcore.interface import cli
    monkeypatch.chdir(tmp_path)
    Project.new("a.clef", bars=1, parts="violin").write("11 b1: C5/1")
    Path("c.txt").write_bytes(b"\xef\xbb\xbfdyn b1.1 p\r\n")            # as some editors save it
    assert cli.main(["edit", "a.clef", "--file", "c.txt"]) == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO("\ufeffdyn b1.1 f\n"))
    assert cli.main(["edit", "a.clef", "--file", "-"]) == 0
    assert [x["event"] for x in Project("a.clef").find(kind="dyn")["found"]] == ["f"]


def test_a_string_of_several_lines_is_several_commands(tmp_path):
    three = Three(tmp_path)
    three.call("new", path="a.clef", bars=1, parts="violin")
    three.call("write", text="11 b1: C5/2 D5")
    three.call("edit", commands=["# signs\ndyn b1.1 f\r\ndyn b1.2 p\n", "slur b1.1 b1.3"])
    assert [x["event"] for x in three.call("find", kind="dyn")["found"]] == ["f", "p"]
    error = three.call("edit", commands=["dyn b1.1 mf\ndyn b1.2 loud"])
    assert not error["ok"] and error["command_index"] == 2


def test_a_text_in_quotes_keeps_its_lines(tmp_path):
    song = Project.new(tmp_path / "a.clef", bars=1, parts="violin")
    song.write("11 b1: C5/2 D5")
    song.edit(['text b1.1 "one\ntwo"\ndyn b1.1 p'])
    assert {x["event"] for x in song.find(kind="all")["found"]} >= {"one\ntwo", "p"}
