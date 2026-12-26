"""The tools for a program that calls a model itself, and the one folder that a model may use."""
import io
import json
import os
import re
from pathlib import Path

import pytest

import clefcore
from clefcore import ClefcoreError, Project, Tools
from clefcore.interface import cli, mcp, tools as module
from clefcore.interface.mcp import SHOWN, TOOLS, Server
from clefcore.interface.operations import OPERATIONS

SIGNED = [("new", {"path": "a.clef", "bars": 2, "parts": "violin"}), ("write", {"text": "11 b1: C5/4 D5 E5 F5 | G5/1"}),
          ("edit", {"commands": ["dyn b1.1 p"]}), ("edit", {"commands": ["slurr b1.1 b1.2", "dyn b99.1 f"]}), ("show", {}), ("show", {"bars": 3}),
          ("run_read", {"tool": "diff", "arguments": {"a": 1}}), ("run_read", {"tool": "merge"}), ("guide", {"topic": "slur"}), ("export", {"output": "a.mid"}),
          ("export", {"output": "a.clef"}), ("open", {"path": "none.clef"})]


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "scores").mkdir()
    return tmp_path / "scores"


def served(server: Server, name: str, arguments: dict) -> tuple[str, bool]:
    result = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})["result"]
    return result["content"][0]["text"], result["isError"]


@pytest.mark.parametrize("all_tools", [False, True])
def test_the_answers_are_those_of_the_server(folder, tmp_path, monkeypatch, all_tools):
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.chdir(other)                                     # the server without a folder works here, with the same names
    tools, server = Tools(folder, all_tools=all_tools, author="x"), Server("x", all_tools)
    for name, given in SIGNED:
        assert tools.call(name, given) == served(server, name, given) == served(Server("x", all_tools, module.ops.folder(folder)), name, given) if name == "guide" \
            else tools.call(name, given) == served(server, name, given), name
    assert sorted(p.name for p in folder.iterdir()) == sorted(p.name for p in other.iterdir()) == ["a.clef", "a.mid"]


def test_the_forms():
    tools = Tools(project=Project.new(bars=1), all_tools=True)
    names = [t["name"] for t in tools.definitions()]
    for form, inside in (("schema", None), ("openai", "function"), ("openai-responses", None), ("anthropic", None), ("mcp", None)):
        for t, name in zip(tools.definitions(form), names, strict=True):
            t = t[inside] if inside else t
            schema = t.get("parameters") or t.get("input_schema") or t.get("inputSchema")
            assert t["name"] == name and t["description"] and schema["type"] == "object" and schema["additionalProperties"] is False
            assert re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name)
    show = next(t for t in tools.definitions("openai") if t["function"]["name"] == "show")
    assert set(show) == {"type", "function"} and set(show["function"]) == {"name", "description", "parameters", "strict"} and show["function"]["strict"] is False
    assert {x: set(tools.definitions(x)[0]) for x in ("openai-responses", "anthropic")} == {
        "openai-responses": {"type", "name", "description", "parameters", "strict"}, "anthropic": {"name", "description", "input_schema"}}
    with pytest.raises(ClefcoreError, match="choose from: schema, openai"):
        tools.definitions("other")


def test_the_tools_are_those_of_the_server(folder):
    assert Tools(folder).definitions("mcp") == SHOWN and Tools(folder, all_tools=True).definitions("mcp") == TOOLS
    Tools(folder).definitions("mcp")[0]["name"] = "changed"                                                          # a copy
    assert SHOWN[0]["name"] == "guide"


def test_on_a_score_in_memory(folder, monkeypatch):
    monkeypatch.chdir(folder)
    song = Project.new(bars=1, parts="violin")
    tools = Tools(project=song)
    assert not {"new", "open", "import", "export", "render"} & {t["name"] for t in tools.definitions()}
    assert "`export`" not in tools.instructions and "is open already" in tools.instructions and "\n4. `undo`" in tools.instructions
    assert not tools.call("write", {"text": "11 b1: C5/1"}).is_error and song.show()["text"] == "11 b1: C5/1" and song.log()["versions"][0]["author"] == "agent"
    for name, given in (("export", {"output": "a.mid"}), ("run_read", {"tool": "compare", "arguments": {"reference": "a.mid"}}), ("new", {"path": "b.clef"})):
        text, failed = tools.call(name, given)
        assert failed and "no file can be read or written here" in text
    assert list(folder.iterdir()) == []


def test_a_project_and_a_folder(folder, tmp_path):
    Project.new(folder / "a.clef", bars=1)
    outside = Project.new(tmp_path / "b.clef", bars=3)
    assert json.loads(Tools(folder, project="a.clef").call("info").text)["bar_count"] == 1
    assert json.loads(Tools(folder, project=outside).call("info").text)["bar_count"] == 3                             # the program chose it
    assert json.loads(Tools(project=folder / "a.clef").call("info").text)["bar_count"] == 1
    for given, said in (((folder, "../b.clef"), "outside the folder"), ((folder, "c.clef"), "no project file"), ((None, None), "give the folder"),
                        ((folder / "none", None), "no folder")):
        with pytest.raises(ClefcoreError, match=said):
            Tools(given[0], project=given[1])


def test_arguments_as_text_and_mistakes(folder):
    tools = Tools(folder)
    assert not tools.call("new", '{"path": "a.clef"}').is_error and not tools.call("info").is_error and not tools.call("info", "").is_error
    for name, given, said in (("info", "{", "not valid JSON"), ("info", "[1]", "must be an object"), ("info", [1], "must be an object"),
                              ("none", {}, "unknown tool none"), ("run", {}, "run is now two tools"), ("show", {"bars": 1}, "bars must be a string")):
        text, failed = tools.call(name, given)
        assert failed and said in json.loads(text)["error"] and json.loads(text)["exit_code"] == 2


# ---- the folder ------------------------------------------------------------------------------

def test_every_name_of_a_file_is_marked():
    """A new argument that names a file must say so, or a model could leave the folder with it."""
    words = re.compile(r"\bfile\b|\.clef\b|\bpath\b|\.pdf\b|\bprojects?\b", re.I)
    assert {(op.name, p.arg) for op in OPERATIONS for p in op.params if words.search(p.help) and not p.file} == {("export", "each")}
    assert {(op.name, p.arg) for op in OPERATIONS for p in op.params if p.file and p.kind not in ("str", "paths")} == set()


@pytest.fixture
def around(folder, tmp_path):
    """The folder with a project, and a secret beside it that links lead to."""
    Project.new(folder / "a.clef", bars=200, parts="violin,cello")
    Project.new(tmp_path / "secret.clef", bars=2)
    Project.new(tmp_path / "secret.clef.x", bars=1).export(tmp_path / "secret.mid")
    try:
        os.symlink(tmp_path, folder / "up")
    except OSError:
        pytest.skip("this system makes no links")                # Windows asks for a right to make them
    for name in ("secret.clef", "secret.mid"):
        os.symlink(tmp_path / name, folder / f"link{Path(name).suffix}")
    return folder


def calls():
    """Each argument that names a file, with the other ones that its operation needs."""
    for op in OPERATIONS:
        for p in op.params:
            if p.file and op.tool_name:
                yield op, p


@pytest.mark.parametrize("op, p", list(calls()), ids=lambda x: getattr(x, "name", "") or x.arg)
def test_no_argument_leaves_the_folder(around, tmp_path, op, p):
    before = {x: x.read_bytes() for x in tmp_path.iterdir() if x.is_file()}
    tools = Tools(around, project="a.clef", all_tools=True)
    for name in (str(tmp_path / "secret.clef"), "../secret.clef", "up/secret.clef", "up/new.clef", "link.clef", "link.mid", "x/../../secret.mid", "bad\0name"):
        given = {q.arg: 1 if q.kind == "int" else "a.clef" for q in op.params if q.required} | {p.arg: ["a.clef", name] if p.kind == "paths" else name}
        text, failed = tools.call(op.tool_name, given)
        assert failed and "is outside the folder" in json.loads(text)["error"] and str(tmp_path) + os.sep + "scores" not in text, (name, text)
    assert {x: x.read_bytes() for x in tmp_path.iterdir() if x.is_file()} == before


def test_a_name_that_an_operation_makes_up_stays_inside(around, tmp_path):
    os.symlink(tmp_path / "out.mid", around / "p-violin.mid")
    text, failed = Tools(around, project="a.clef").call("export", {"output": "p.mid", "each": True})
    assert failed and "p-violin.mid is outside" in text and not (tmp_path / "out.mid").exists() and not (around / "p-cello.mid").exists()


def test_pages_stay_inside(around, tmp_path):
    pytest.importorskip("verovio")
    os.symlink(tmp_path / "page.svg", around / "p-1.svg")
    text, failed = Tools(around, project="a.clef").call("run_write", {"tool": "proof", "arguments": {"output": "p.svg", "staff_size": 9.5}})
    assert failed and "p-1.svg is outside" in text and not (tmp_path / "page.svg").exists()


def test_links_and_folders_inside_are_fine(around):
    (around / "more").mkdir()
    os.symlink(around / "a.clef", around / "more" / "same.clef")
    tools = Tools(around)
    assert not tools.call("open", {"path": "more/same.clef"}).is_error and not tools.call("open", {"path": str(around / "a.clef")}).is_error
    assert json.loads(tools.call("export", {"output": "more/a.mid"}).text)["files"] == [os.path.join("more", "a.mid")]
    assert "no file none.mid" in tools.call("import", {"source": "none.mid", "path": "b.clef"}).text


def test_the_limit_ends_with_the_call(around, tmp_path):
    Tools(around, project="a.clef").call("export", {"output": "a.mid"})
    Project(around / "a.clef").export(tmp_path / "free.mid")
    assert (tmp_path / "free.mid").exists()


def test_the_server_takes_the_folder(around, tmp_path, capsys):
    ask = "\n".join(json.dumps({"jsonrpc": "2.0", "id": k, "method": m, "params": p}) for k, (m, p) in enumerate([
        ("initialize", {}), ("tools/call", {"name": "open", "arguments": {"path": "a.clef"}}),
        ("tools/call", {"name": "open", "arguments": {"path": "../secret.clef"}})]))
    out = io.StringIO()
    mcp.serve(io.StringIO(ask), out, folder=str(around))
    first, second, third = (json.loads(x)["result"] for x in out.getvalue().splitlines())
    assert "all in one folder" in first["instructions"] and len(first["instructions"]) < 2000
    assert not second["isError"] and third["isError"] and "outside the folder" in third["content"][0]["text"]
    assert cli.main(["mcp", "--folder", str(tmp_path / "none")]) == 6 and "no folder" in capsys.readouterr().err


# ---- the documentation -----------------------------------------------------------------------

def test_the_program_of_the_documentation(tmp_path, monkeypatch):
    """The complete example, with the calls that a model made and no model."""
    page = (Path(clefcore.__file__).parents[2] / "docs/Tool-calling.md").read_text(encoding="utf-8")
    program = re.search(r"```python\n(# ask\.py.*?)```", page, re.S)[1]
    (tmp_path / "scores").mkdir()
    Project.new(tmp_path / "scores/song.clef", bars=2, parts="violin").write("11 b1: C5/4 D5 E5 F5")

    def asks(*made):
        return {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"call_{k}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for k, (n, a) in enumerate(made)]}
    recorded = iter([asks(("open", {"path": "song.clef"}), ("show", {})), asks(("edit", {"commands": ["dynn b1.1 p"]})), asks(("edit", {"commands": ["dyn b1.1 p"]})),
                     {"role": "assistant", "content": "The first note is now piano."}])
    sent = []

    def answer(request, **k):
        sent.append(json.loads(request.data))
        return io.BytesIO(json.dumps({"choices": [{"message": next(recorded)}]}).encode())
    monkeypatch.setattr("urllib.request.urlopen", answer)
    monkeypatch.chdir(tmp_path)
    space = {"__name__": "__main__"}
    exec(compile(program, "ask.py", "exec"), space)
    assert Project("scores/song.clef").show(marks=True)["marks"] == "dyn b1.1 p"
    assert [m["role"] for m in sent[-1]["messages"]] == ["system", "user", "assistant", "tool", "tool", "assistant", "tool", "assistant", "tool"]
    assert "did you mean dyn" in sent[-1]["messages"][6]["content"] and sent[0]["tools"] == Tools("scores").definitions("openai")
