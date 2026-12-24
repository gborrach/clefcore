"""One call made through Python, the command line and the MCP server, in three folders that start equal."""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import zipfile
from pathlib import Path

from clefcore import ClefcoreError, Project
from clefcore.interface import cli, ops
from clefcore.interface.mcp import Server
from clefcore.interface.mcp_text import lean
from clefcore.interface.operations import BY_NAME

METHODS = {"import": "import_file"}
AUTHOR = "ann"


@contextlib.contextmanager
def inside(folder):
    before = Path.cwd()
    os.chdir(folder)
    try:
        yield
    finally:
        os.chdir(before)


def python(name: str, project: str, given: dict) -> dict | None:
    """The answer of the method, or None where it gives a Project."""
    op = BY_NAME[name]
    method = METHODS.get(name, name.replace("-", "_"))
    author = {"author": AUTHOR} if op.author else {}
    try:
        if op.project:
            return getattr(Project(project, **author), method)(**given)
        answer = getattr(Project, method)(**given, **author)
    except ClefcoreError as exc:
        return exc.to_dict()
    return None if isinstance(answer, Project) else answer


def argv(name: str, project: str, given: dict) -> list[str]:
    """The command line for a call: the positional arguments in their order, then the options."""
    op = BY_NAME[name]
    words, options = [name, *([project] if op.project else [])], ["--json", *(["--author", AUTHOR] if op.author else [])]
    for p in op.params:
        if p.arg not in given:
            continue
        value = given[p.arg]
        if p.positional:
            words += value if isinstance(value, list) else [str(value)]
        elif p.kind != "bool":
            options.append(f"{p.cli or '--' + p.arg.replace('_', '-')}={value}")
        elif value:
            options.append(p.cli or "--" + p.arg.replace("_", "-"))
    return [*words, *options]


def command_line(name: str, project: str, given: dict) -> dict:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(argv(name, project, given))
        except SystemExit as exc:                              # argparse refused the words
            code = exc.code
    answer = json.loads(out.getvalue())
    assert code == (0 if answer["ok"] else answer["exit_code"]), (name, given, code)
    return answer


def mcp(name: str, project: str, given: dict) -> dict:
    op = BY_NAME[name]
    server = Server(AUTHOR)
    server.project = project if op.project else None
    reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": op.tool_name, "arguments": given}})
    answer = json.loads(reply["result"]["content"][0]["text"])
    assert reply["result"]["isError"] is not answer["ok"]
    return answer


def _timeless(value):
    """An answer without the times of the versions, which differ from call to call."""
    if isinstance(value, dict):
        return {k: _timeless(v) for k, v in value.items() if k != "time"}
    return [_timeless(v) for v in value] if isinstance(value, list) else value


def _content(path: Path):
    """What a file holds; of a project, everything but the times of its versions."""
    if path.suffix == ".svg":                                  # Verovio gives its own elements a new random id each time: the notes have ours
        return re.findall(r'id="([^"]+)" class="note"', path.read_text(encoding="utf-8"))
    if not zipfile.is_zipfile(path):
        return path.read_bytes()
    with zipfile.ZipFile(path) as z:
        return {name: _timeless(json.loads(z.read(name))) if name.endswith(".json") else z.read(name) for name in z.namelist()}


BY_DATA = {"meta", "heading", "tags", "notes_per_bar", "sounds", "not_represented", "kept"}      # objects whose names come from the score


def fields(value, where: str = "") -> dict[str, set[str]]:
    """Every field inside an answer, as bars[].bar, with the types of its values."""
    if isinstance(value, dict):
        out: dict[str, set[str]] = {where: {"object"}} if where else {}
        for k, v in value.items():
            name = "*" if where.rpartition(".")[2] in BY_DATA else k
            for path, types in fields(v, f"{where}.{name}" if where else name).items():
                out.setdefault(path, set()).update(types)
        return out
    if isinstance(value, list):
        out = {where: {"list"}}
        for v in value:
            for path, types in fields(v, where + "[]").items():
                out.setdefault(path, set()).update(types)
        return out
    return {where: {{"NoneType": "null", "int": "number", "float": "number"}.get(type(value).__name__, type(value).__name__)}}


class Three:
    """Three equal folders. `call` makes the same call in each and says where they part."""

    def __init__(self, root: Path) -> None:
        self.folders = {who: root / who for who in ("python", "command line", "mcp")}
        for folder in self.folders.values():
            folder.mkdir()

    def files(self, who: str) -> dict:
        folder = self.folders[who]
        return {p.name: _content(p) for p in sorted(folder.iterdir())}

    def call(self, name: str, project: str = "a.clef", /, **given) -> dict:
        op = BY_NAME[name]
        ways = {"python": python, "command line": command_line, "mcp": mcp}
        if not op.cli:
            del ways["command line"]
        if not op.tool_name:
            ways["mcp"] = python                               # there is no tool for it
        answers = {}
        for who, folder in self.folders.items():
            with inside(folder):
                answers[who] = _timeless(ways.get(who, python)(name, project, given))
        python_answer, line, tool = answers.values()
        what = f"{name} {given}"
        reference = next(a for a in (python_answer, line, tool) if a is not None)
        if op.cli:
            assert line == json.loads(json.dumps(reference)), what
        if op.tool_name and reference["ok"] and op.cli and name != "guide":        # the guide speaks of tools there
            assert tool == json.loads(json.dumps(lean(reference, op))), what
        elif op.tool_name:
            assert tool["ok"] is reference["ok"] and tool.get("exit_code") == reference.get("exit_code"), what
        assert reference.get("schema", ops.SCHEMA) == ops.SCHEMA, what
        files = {who: self.files(who) for who in self.folders}
        assert files["python"].keys() == files["command line"].keys() == files["mcp"].keys(), what
        for file, content in files["python"].items():
            assert content == files["command line"][file] == files["mcp"][file], f"{what}: {file} differs"
        return reference
