"""Wrong input to every edit command and to every operation: it is refused with words that help, or it is right after all,
and nothing changes when it is refused.

The commands are the examples of the guide with one word left out, added or replaced, so a new command is tested as soon as it
has an example. The operations are those of the table, with each of their arguments."""
import re
import sys
import time
from pathlib import Path

import pytest

from clefcore import Project
from clefcore.editing.edit import COMMANDS
from clefcore.editing.reference import ENTRIES, takes
from clefcore.history.project import Project as Stored
from clefcore.interface import ops
from clefcore.interface.cli import main
from clefcore.interface.mcp import Server
from clefcore.interface.operations import OPERATIONS

sys.path.insert(0, str(Path(__file__).parent))

from test_guide_topics import EXAMPLES, SETUP, _project  # noqa: E402

WORD = re.compile(r'"[^"]*"|[^\s"]+')
WRONG = ("zzz", '""', "b99.1", "b1.99", "tuba/b1.1", "b4-b1", "b0", "-1", "0", "99999999999", "1/0", "nan", "♯é", "--zzz", "b1.1:H9", "n999999", "/", ":", "[")
# what only a programmer can read
INSIDE = re.compile(r"invalid literal|could not convert|NoneType|Traceback|index out of range|unpack|KeyError|Fraction\(|object has no|not subscriptable|bar index")
BY_VERB = {name: [x for n, x in EXAMPLES if n == name] for name in ENTRIES}


def _state(path: str) -> tuple:
    shown = ops.show_text(path, marks=True, ids=True)
    return shown["text"], shown.get("marks"), ops.log(path)["version"]


def _prepared(tmp_path, example: str, k: int) -> str:
    folder = tmp_path / str(k)
    folder.mkdir()
    path = _project(folder, example)
    if example in SETUP:
        ops.edit(path, SETUP[example])
    return path


def _try(path: str, command: str) -> dict | None:
    """The refusal of a command, after the checks that hold for each; None when it is accepted."""
    began = time.monotonic()
    try:
        ops.edit(path, [command], dry_run=True)
        said = None
    except ops.ClefcoreError as exc:                         # anything else is a defect, and fails the test
        said = exc
    assert time.monotonic() - began < 5, f"{command}: too slow"
    if said:
        assert said.code in (1, 2, 3) and said.message.strip(), command
        assert not INSIDE.search(said.message), f"{command}: {said.message}"
        assert said.to_dict().get("command") == command, said.to_dict()
    return said


@pytest.mark.parametrize("verb", BY_VERB)
def test_a_word_left_out_or_wrong(tmp_path, verb):
    for k, example in enumerate(BY_VERB[verb]):
        path, words = _prepared(tmp_path, example, k), WORD.findall(example)
        before = _state(path)
        for i in range(1, len(words)):
            for new in ([], *([w] for w in WRONG)):
                _try(path, " ".join([*words[:i], *new, *words[i + 1:]]))
        assert _state(path) == before


@pytest.mark.parametrize("verb", [v for v in BY_VERB if v not in ("write", "append")])
def test_a_word_too_many(tmp_path, verb):
    """A command has a use for each of its words: it refuses the others, or they are part of a text."""
    for k, example in enumerate(BY_VERB[verb]):
        path, first = _prepared(tmp_path, example, k), WORD.findall(example)[1:2]
        room = takes(verb, *first)
        for extra in ("zzz", "--zzz", "b1.1"):
            command = f"{example} {extra}"
            said = _try(path, command)
            if room.words is not None and len([w for w in WORD.findall(example)[1:] if not w.startswith("--")]) >= room.words:
                assert said, f"{command} is accepted"
            if extra == "--zzz":
                assert said and "--zzz" in said.message, command


@pytest.mark.parametrize("verb", BY_VERB)
def test_a_command_alone(tmp_path, verb):
    path = _prepared(tmp_path, BY_VERB[verb][0], 0)
    for command in (verb, f"{verb} zzz", f'{verb} ""', f"{verb} --zzz"):
        said = _try(path, command)
        if verb != "unfold" or command != verb:
            assert said, command


@pytest.mark.parametrize("command, says", [
    ("dyn b1.1 p dolce", '--text "sotto voce"'), ("copy b1 to b2 now", "unexpected 'now' after `copy b1 to b2`"),
    ("delete b1 --shfit", "unknown option '--shfit': delete takes --shift"), ("barline b2 double --force", "barline has no options"),
    ("tempo tuba/b1 90", "no part 'tuba'; parts: violin"), ("repeat tuba/b1-b2", "belong to all parts"),
    ("replace C5 D5 on b2", "replace PITCH PITCH [in RANGE]"), ("invert b1 about E4", "invert RANGE [around PITCH]"),
    ("swap voices 11 12 on b1", "swap voices"), ('transpose "" up M2', "bad bar range ''"), ("enharmonic b1.1 zzz", "enharmonic ADDRESS"),
    ("copy b1 to b2.3", "'b2.3' is not a bar"), ("insert bars 1 after violin/b2", "is not a bar"),
    ("insert bars 99999999999 at end", "at most 10000 bars"), ("insert bars 9999 at end", "at most 10000 bars"), ("copy b1 to b99999999999", "at most 10000 bars"),
    ("volta b1 0", "from 1 to 99"), ("volta b1 99999999999", "from 1 to 99"), ("volta b1 --open", "volta bA[-bB] NUMBERS"),
    ("tempo b1 0", "from 1 to 10000"), ("tempo b1 -5", "from 1 to 10000"), ("tempo b1 99999999999", "from 1 to 10000"), ("paste --octave up", "")])
def test_what_was_accepted_or_not_understood(tmp_path, command, says):
    path = _project(tmp_path, "b1")
    before = _state(path)
    said = _try(path, command)
    assert said and says in said.message, said
    assert _state(path) == before


def test_words_without_quotes_are_one_text(tmp_path):
    path = _project(tmp_path, "b1")
    ops.edit(path, ["text b1.1 dolce cantabile", "dyn b1.2 --text sotto voce", "meta title A little study", "rehearsal b2 Part two", "tempo b1 96 Allegro ma non troppo"])
    marks = ops.show_text(path, marks=True)["marks"]
    assert '"dolce cantabile"' in marks and '"sotto voce"' in marks
    assert "Part two" in str(ops.find(path, kind="rehearsal")) and "Allegro ma non troppo" in str(ops.find(path, kind="tempo"))
    assert ops.info(path)["meta"]["title"] == "A little study"


@pytest.mark.parametrize("bpm", [1, 3, 10000])
def test_every_tempo_can_be_played(tmp_path, bpm):
    path = _project(tmp_path, "b1")
    ops.edit(path, [f"tempo b1 {bpm}"])
    ops.export(path, str(tmp_path / "a.mid"))
    assert ops.import_file(str(tmp_path / "a.mid"), str(tmp_path / "b.clef"))["ok"]


def test_every_command_is_tried():
    assert set(BY_VERB) == {*COMMANDS, "write", "append"} and all(BY_VERB.values())
    for name in BY_VERB:
        assert takes(name).words is None or takes(name).words >= 0


# ---- each refusal with its reason ------------------------------------------------------------------

@pytest.fixture
def trio(tmp_path):
    score = Project.new(tmp_path / "trio.clef", parts="violin,piano,drums", bars=6)
    score.write("violin.11 b1: C5/4 D5 E5 F5 | G5/1\npiano.R1 b1: C5/4 E5+G5 r/2 | C5/1\npiano.R2 b1: r/4 r B4/2\npiano.L1 b1: C3/1\n"
                "drums.11 b1: kick/4 snare kick snare")
    return str(tmp_path / "trio.clef")


@pytest.mark.parametrize("first, command, says", [
    ([], "write a.b.c.d b1 | 11: 1 C4 1/4", "starts with its number"),
    ([], "write b1 |", "has no blocks"),
    ([], "dyn violin.X9/b1.1 p", "bad prefix"),
    ([], "add note violin/b1.1 C5", "already has that pitch"),
    ([], "harmonic drums/b1.1", "no harmonics"),
    ([], "harmonic piano.R1/b1.2 artificial", "needs one note"),
    ([], "set length violin/b1.4 1/2 --shift", "which is full"),
    ([], "set length violin/b1.4 1/2", "past the bar line"),
    ([], "set voice violin/b1.1 1", "already there"),
    ([], "set voice piano.R1/b1.3 2", "no note at that position"),
    ([], "split chord violin/b1.1", "single note"),
    ([], "swap voices piano.R1 piano.L1", "two voices of one staff"),
    ([], "enharmonic violin/b1.1:G4", "no note with G4"),
    ([], "move instrument violin", "usage"),
    ([], "change instrument violin piano", "staff"),
    (["delete b2", "bar b2 length 3/4"], "retrograde b1-b2", "bars of one length"),
    (["copy b1"], "paste violin/b3", "several parts"),
    ([], "add note piano.L1/b9.1 C3", "no bar 9"),
    (["meter b3 5/4"], "add note violin/b3.1 C5", "not one note value"),
    ([], "invert violin/b5", "no notes"),
    ([], "write 11 b1 C5/4", "starts with its number"),
    ([], "remove tuplet violin/b1.1", "no tuplet starts"),
    ([], 'regroup ""', "bad bar range ''"),
    ([], "ottava violin/b1.1 b5.1 8va", "ends on a note"),
    ([], "remove meter", "usage"),
    ([], "remove meter b2 --keep-bars --pad-bars", "usage"),
    ([], "remove tempo", "usage"),
    ([], "remove tempo b1 b2", "usage"),
    ([], "delete bars violin/b1", "every part"),
    ([], "delete bars b1-b6", "at least one bar"),
    ([], "copy b1 b2 b3", "copy RANGE to bN"),
    ([], "copy b1-b3 to b2", "overlaps"),
    ([], "remove lyric", "usage"),
    ([], "remove group drums", "no group starts"),
    ([], "remove volta b2", "no volta starts"),
    ([], "remove jump b2", "no jump"),
    ([], "tuplet 3:2 violin/b1.1 b1.1", "two or more"),
    ([], "tuplet 3:2 violin/b1.4 b2.1", "one bar"),
    ([], "tuplet 7:5 violin/b1.1 b1.2", "cannot span"),
    ([], "append violin.11: R", "whole-bar rest"),
    ([], "append violin.11: ;", "without beats"),
    ([], "slur violin/b1.1 b1.2 from-grace", "first note"),
    ([], "slur violin/b1.1 b1.2 to-grace", "last note"),
    ([], "cross-staff piano.L1/b5.1 yes", "stays on its staff"),
    ([], "arpeggio b1.1 across", "name the part"),
    ([], "tremolo violin/b1.1 piano.R1/b1.2 3", "one part"),
    ([], "beam violin/b1.1 piano.R1/b1.2", "one part"),
    ([], "beam piano.R1/b1.1 piano.L1/b1.1", "one voice"),
    ([], "beam violin/b1.2 b1.1", "end after it starts"),
    ([], "beam violin/b1.1 b2.1", "one bar"),
    ([], "pitch piano.R1/b1.2:E5 G5", "already holds"),
    ([], "delete piano.R1/b1.2:E5 --shift", "leave out --shift"),
    ([], "slur violin/b1.1 piano.R1/b1.2", "one part"),
    (["add pickup 3/4"], "meter b0 2/4", "longer than a bar"),
    (["remove instrument violin", "remove instrument piano"], "remove instrument drums", "at least one part"),
    (["delete b2", "bar b2 length 3/4"], "copy b1 to b2", "differ in length"),
    ([], "remove d999999", "no mark"),
    ([], "remove ornament-accidental", "usage"),
    ([], "remove staff-lines", "usage"),
    ([], "remove voice", "usage"),
    ([], "remove kept b1.1", "nothing is kept"),
    (["grace violin/b1.2 G5"], "delete violin/b1.2:G5 --shift", "is a grace note"),
    ([], "shift violin/b1.1:C5 right 1/4", "leave the pitch out"),
    ([], "shift violin/b1 right 0", "bad length '0'"),
    ([], "dyn violin.3/b1.1 p", "has 1 staff"),
    ([], "transpose violin.3/b1 up M2", "has 1 staff"),
    ([], "replace E5 G5 in piano/b1", "twice in a chord"),
    (["copy piano/b1"], "paste violin/b3", "has no staff 2"), (["copy piano.R/b1"], "paste piano.R2/b3", "two copied voices"),
    (["copy violin/b1", "remove instrument violin"], "paste b3", "name one: piano, drums"),
    (["meter b3 free", "write violin.11 b3: C5/4 D5"], "set length violin/b3.2 1/2", "add --shift"),
    (["add pickup 1/4", "bar b6 length 3/4"], "copy b1 to b9", "the last bar is short"),
    ([], "color tempo b1 #FF0000", "color KIND ADDRESS"), ([], "remove s999999", "no mark s999999"),
])
def test_what_music_does_not_allow(trio, first, command, says):
    if first:
        ops.edit(trio, first)
    before = _state(trio)
    said = _try(trio, command)
    assert said and says in said.message, said
    assert _state(trio) == before


@pytest.mark.parametrize("text, says", [
    ("violin.11 b1: C5/4 | b2: D5/1", ""), ("b1 | violin.11: C4 1/4", "needs a beat first"), ("b1 | violin.11: 1 C4", "needs a content and a length"),
    ("b1 | violin.11: 1 C4 0", "only grace notes"), ("b1 | violin.11 1 C4 1/4", "needs a voice and a colon"), ("b1 | violin.11: 9 C4 1/4", "outside bar 1"),
    ("b1 | violin.11: 1 C4 1/4 zzz", "unknown mark 'zzz'"), ("b1 | violin.11: 1 H4 1/4", "bad notes 'H4'"), ("violin.11 b1: C5/4(zzz)", "unknown mark 'zzz'"),
    ("violin.11 b1: C5=200/4", "use 1 to 127"), ("violin.11 b1: [x] C5/4", "bad beat [x]"), ("violin.11 b1: C5", "always has one"), ("violin.11 b1: 4", "stands alone"),
    ("violin.11 b1:", "the bar is empty"), ("violin.11 b1: s", "needs a length"), ("viola.11 b1: C5/4", "no part 'viola'"), ("violin.21 b1: C5/4", "has 1 staff")])
def test_wrong_bar_text(trio, text, says):
    before = _state(trio)
    with pytest.raises(ops.ClefcoreError) as said:
        ops.write(trio, text)
    assert says in said.value.message and said.value.code == 2 and not INSIDE.search(said.value.message)
    assert _state(trio) == before


@pytest.mark.parametrize("pattern, says", [("C5 1/4 x y", "bad pattern item"), ("H9", "bad pitch 'H9'"), ("C5 zz", "bad length 'zz'")])
def test_a_wrong_pattern(trio, pattern, says):
    with pytest.raises(ops.ClefcoreError, match=says):
        ops.find(trio, pattern)


# ---- operations ------------------------------------------------------------------------------------

TOOLS = [op for op in OPERATIONS if op.tool]
WRONG_TYPES = {"int": ["zzz", 1.5, True, [], None], "number": ["zzz", True, [], None], "bool": ["yes", 1, []], "commands": [7, [7], {}], "paths": [7, [7], {}],
               "str": [7, True, [], {}], "text": [7, True, []], "ranges": [7, True, {}], "version": [1.5, True, [], {}]}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _project(tmp_path, "b1")
    return tmp_path


def _files(folder) -> dict:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def _right(op) -> dict:
    """The arguments that an operation cannot do without; the call as a whole need not succeed."""
    some = {"int": 1, "number": 6, "bool": True, "commands": ["dyn b1.1 p"], "paths": ["b.clef"], "version": 0, "ranges": "b1"}
    return {**({"path": "score.clef"} if op.project else {}), **{p.arg: some.get(p.kind, "x.svg" if p.arg == "output" else "b1") for p in op.params if p.required}}


def _refused(answer) -> str:
    assert answer.get("isError") or answer.get("ok") is False or "error" in answer, answer
    text = str(answer)
    assert not INSIDE.search(text), text
    return text


@pytest.mark.parametrize("op", TOOLS, ids=lambda op: op.name)
def test_mcp_checks_every_argument(folder, op):
    server, before = Server(), _files(folder)

    def call(arguments):
        return server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": op.tool, "arguments": arguments}})["result"]
    right = _right(op)
    for name in right:
        assert name in _refused(call({k: v for k, v in right.items() if k != name})), name
    assert "zzz" in _refused(call({**right, "zzz": 1}))
    for p in op.params:
        name = p.arg
        if name not in server_schema(server, op.tool):
            continue
        for value in WRONG_TYPES[p.kind]:
            if value is not None or p.required:
                assert name in _refused(call({**right, name: value})), (name, value)
        if p.values and p.kind == "str":
            assert name in _refused(call({**right, name: "zzz"})) or "zzz" in _refused(call({**right, name: "zzz"})), name
    assert _files(folder) == before


def server_schema(server, tool: str) -> dict:
    listed = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
    return next((t["inputSchema"]["properties"] for t in listed if t["name"] == tool), {})


@pytest.mark.parametrize("op", [op for op in OPERATIONS if op.cli], ids=lambda op: op.name)
def test_the_command_line_checks_every_argument(folder, capsys, op):
    before = _files(folder)

    def call(*argv):
        try:
            code = main([op.name, *argv])
        except SystemExit as exc:
            code = exc.code
        said = capsys.readouterr()
        assert not INSIDE.search(said.err), said.err
        return code, said.err
    place = ["score.clef"] if op.project else []
    needed = [("dyn b1.1 p" if p.kind == "commands" else "1") for p in op.params if p.positional and p.required]
    if place or needed:
        assert call()[0] == 2
    code, said = call(*place, *needed, "--zzz")
    assert code == 2 and "--zzz" in said
    for p in op.params:
        flag = (p.cli or "--" + p.arg.replace("_", "-")).split(",")[0]
        if p.positional or p.kind == "bool" or not flag.startswith("-"):
            continue
        assert call(*place, *needed, flag)[0] == 2, flag                     # the value is missing
        if p.kind in ("int", "number") or p.values:
            assert call(*place, *needed, f"{flag}=zzz")[0] in (2, 6), flag   # 6: a file that is not there is told first
    assert _files(folder) == before


@pytest.mark.parametrize("op", [op for op in OPERATIONS if op.project], ids=lambda op: op.name)
def test_python_checks_every_argument(folder, op):
    before, method = _files(folder), getattr(Project("score.clef"), {"import": "import_file"}.get(op.name, op.name.replace("-", "_")), None)
    if method is None:
        pytest.skip("not a method of a project")
    right = {k: v for k, v in _right(op).items() if k != "path"}
    for p in op.params:
        for value in WRONG_TYPES[p.kind]:
            if value is None or p.kind == "bool" or value in ([], {}) or p.arg == "bpm":              # Python itself takes these for no, or none
                continue
            with pytest.raises(ops.ClefcoreError) as said:
                method(**{**right, p.arg: value})
            assert p.arg in said.value.message and said.value.code == 2, (p.arg, value, said.value.message)
    assert _files(folder) == before


# ---- a damaged file --------------------------------------------------------------------------------

def _leaves(node, way=()):
    """The way to every value of a JSON document, and to every list and object."""
    if way:
        yield way
    for key, child in (node.items() if isinstance(node, dict) else enumerate(node[:2]) if isinstance(node, list) else ()):
        yield from _leaves(child, (*way, key))


def test_a_damaged_score_is_called_damaged(tmp_path):
    """Whatever is wrong in it, in place of an error of Python."""
    import copy
    import json
    import zipfile
    path = _project(tmp_path, "violin and piano")
    ops.edit(path, ["dyn violin/b1.1 p", "slur violin/b1.1 b1.3", "tuplet 3:2 violin/b4.1 b4.1+1/3", "volta b5 1", "meter b3 4/4 --force", 'text violin/b1.1 "dolce"'])
    with zipfile.ZipFile(path) as z:
        files = {n: z.read(n) for n in z.namelist()}
    good, bad = json.loads(files["score.json"]), str(tmp_path / "bad.clef")
    tried = 0
    for way in _leaves(good):
        for wrong in (None, "9/0", -1, [], {}):
            score = copy.deepcopy(good)
            node = score
            for key in way[:-1]:
                node = node[key]
            if node[way[-1]] == wrong:
                continue
            node[way[-1]] = wrong
            with zipfile.ZipFile(bad, "w") as z:
                for name, data in files.items():
                    z.writestr(name, json.dumps(score) if name == "score.json" else data)
            tried += 1
            try:
                ops.check(bad)
            except ops.ClefcoreError as exc:
                assert exc.code == 6 and "damaged" in exc.message, (way, wrong, exc)
            else:
                assert Stored.open(bad).score == Stored.open(path).score, f"{way} = {wrong!r} is not seen"     # it says the same
    assert tried > 200
