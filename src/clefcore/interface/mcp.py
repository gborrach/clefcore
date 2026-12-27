"""MCP server over stdio: JSON-RPC 2.0, one UTF-8 message per line, no SDK and no
network listener. Each tool calls the same operation as the matching `clefcore` command with --json.
One project per session: `new` or `open` chooses it. It stays in memory while its file does not change (ops.Session).
"""
from __future__ import annotations

import json
import os
import re
import sys
from typing import Any

from .. import __version__
from . import ops
from .mcp_text import THROUGH, caller, dump, for_mcp, for_mcp_error, guide, lean, shorten
from .operations import BY_TOOL, DIFF, LISTED, ONLY, OPERATIONS, TITLES, Operation, call

# What an agent gets as it connects. Some clients cut it at 2,000 characters, so it stays below; the rest is in `guide`.
INSTRUCTIONS = """\
clefcore writes, edits and checks music scores kept in project files (.clef) with a history.

Look up what is not below, do not guess: `guide` with `topic` takes any English word, such as staccato, hairpin, triplet, \
"first ending" or "copy to another part". It answers with the syntax, accepted values and examples, or with the few entries that \
speak of that word. Names work too: slur, bar-text, export. Only the common tools are listed: `guide` finds the others, such as merge or "page images", and `run_read` or `run_write` calls them. Nothing found: try another word. `list` is long: ask for it last.

Workflow
1. First `open` a project, or make one with `new` or `import` (MusicXML, MIDI): the other tools work on it. Then `info` gives the parts, whose ids go in addresses.
2. `write` replaces bars, `append` goes on after the last note, `edit` changes the rest. A call is applied whole or not at all, and an error says what to correct or look up.
3. Read back with `show`, or with `diff` for what changed, then `check`. `compare` checks against another score. `render` draws the bars.
4. `export` to .musicxml or .mid. `undo` takes back a step.

Bar text, as `show` prints it and `write` reads it, a line for each voice: `R1 b1: C5/4 E5+G5(stacc) r/2 | D5/1`
- A voice is staff and digit: R1 and L1 on a piano, 11 on one staff; with several parts, violin.11.
- A length follows its note, /4 a quarter, /4. dotted, /1 whole, /12 a triplet eighth, and holds until the next one in the bar. C4 is middle C, R a whole-bar rest, s and S rests that are not printed.
- `|` divides bars, `-` leaves one as it is. Notes must fill the bar.

Commands, for `edit`: `dyn b1.1 p`, `slur R1/b1.1 b1.2`, `mark R1/b1.1 stacc`, `transpose b1-b2 up M2`
- An address is bar and beat, b1.1, with the part and voice before it where needed, violin/b1.1 or piano.R1/b1.1, and a pitch after it for one note of \
a chord, b1.1:E5. An id such as n000012 names one note exactly.
- Pitches are those the player reads."""

FINDS_TOOLS = ' Only the common tools are listed: `guide` finds the others, such as merge or "page images", and `run_read` or `run_write` calls them.'
PROTOCOL_VERSION = "2025-06-18"
S = {"type": "string"}
I = {"type": "integer"}  # noqa: E741
B = {"type": "boolean"}
A = {"type": "array", "items": {"type": "string"}}


SCHEMA_TYPES = {"str": S, "text": S, "ranges": S, "int": I, "number": {"type": "number"}, "bool": B, "commands": A, "paths": A, "version": {"type": ["integer", "string"]}}


def _brief(text: str) -> str:
    """The help of an optional argument up to the first semicolon or bracket: an agent reads the tool list at every
    turn, and `guide` with the name of the tool gives the help in full, with the defaults."""
    return re.match(r'(?:"[^"]*"|(?!; | \().)+', text, re.S)[0]


def _tool(op: Operation) -> dict:
    """An MCP tool from an operation of operations.py."""
    props, required = {}, []
    for p in op.params:
        name = p.arg
        text = p.mcp_help or p.help
        if op.name in ("write", "append") and p in (DIFF, *ONLY):    # an agent reads the whole list as it connects
            text = "as in edit"
        props[name] = {**SCHEMA_TYPES[p.kind], "description": for_mcp(text if p.required else _brief(text), op)}
        if p.values:
            props[name]["enum"] = list(p.values)
        if p.required:
            required.append(name)
    summary = op.tool_summary or op.summary[:1].upper() + op.summary[1:] + "."
    return {"name": op.tool_name, "title": TITLES[op.tool_name], "description": for_mcp(summary, op),
            "annotations": {"readOnlyHint": op.effect == "reads", "destructiveHint": op.effect == "replaces",
                            "openWorldHint": False},
            "inputSchema": {"type": "object", "properties": props, "required": required,
                            "additionalProperties": False}}


TOOLS = [_tool(op) for op in OPERATIONS if op.tool_name]           # every tool that can be called
RUN = {"name": "run_read", "title": "Call another tool that only reads",
       "description": "Call another tool of clefcore, and no other program, that is not in this list and only reads: diff, compare, log and so on. "
                      "Call guide with a word for what you want as topic: it gives the tool and its arguments.",
       "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
       "inputSchema": {"type": "object", "properties": {
           "tool": {"type": "string", "description": "the name of the tool, e.g. diff"},
           "arguments": {"type": "object", "description": 'its arguments, e.g. {"a": 1}'}}, "required": ["tool"], "additionalProperties": False}}
RUN_WRITE = {"name": "run_write", "title": "Call another tool that can write",
             "description": "The same for tools that can write: merge, join, repair, restore, proof and so on.",
             "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": False},
             "inputSchema": {"type": "object", "properties": {
                 "tool": {"type": "string"}, "arguments": {"type": "object"}}, "required": ["tool"], "additionalProperties": False}}
SHOWN = [*(t for t in TOOLS if t["name"] in LISTED), RUN, RUN_WRITE]         # the answer to tools/list
_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "object": dict}


def _type_errors(schema: dict, arguments: dict) -> list[str]:
    errors = []
    for key, value in arguments.items():
        spec = schema["properties"].get(key)
        if spec is None:
            errors.append(f"unknown argument {key}; the arguments are {', '.join(schema['properties']) or 'none'}")
        elif isinstance(spec["type"], list):
            if not isinstance(value, (int, str)) or isinstance(value, bool):
                errors.append(f"{key} must be an integer or a string")
        elif "enum" in spec and value and value not in spec["enum"]:
            errors.append(f"{key} must be one of: {', '.join(spec['enum'])}")
        elif spec["type"] == "array":
            if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                errors.append(f"{key} must be an array of strings")
        elif spec["type"] == "integer":
            if not isinstance(value, int) or isinstance(value, bool):
                errors.append(f"{key} must be an integer")
        elif not isinstance(value, _TYPES[spec["type"]]) or spec["type"] == "number" and isinstance(value, bool):
            errors.append(f"{key} must be {'an' if spec['type'] == 'object' else 'a'} {spec['type']}")
    for key in schema["required"]:
        if key not in arguments:
            errors.append(f"{key} is required: {_brief(schema['properties'][key]['description'])}")
    return errors


def _error(mid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def instructions(all_tools: bool = False, folder: ops.Folder | None = None, opened: bool = False) -> str:
    """What an agent should read before its first call; `opened`: the project is chosen already."""
    text = INSTRUCTIONS.replace(FINDS_TOOLS, "") if all_tools else INSTRUCTIONS
    if opened:
        text = re.sub(r"1\. First .*? work on it\. Then `info`", "1. The project is open already. `info`", text)
    if folder is not None and folder.root is None:
        text = re.sub(r"\n4\. `export` to \S+ or \S+\. ", "\n4. ", text).replace(" `render` draws the bars.", "")
    elif folder is not None:
        text = text.replace("(MusicXML, MIDI): the other tools work on it.", "(MusicXML, MIDI), all in one folder.")
    return text


class NotCalled(Exception):
    """A call that names no tool."""


class Server:
    def __init__(self, author: str = "", all_tools: bool = False, folder: ops.Folder | None = None) -> None:
        self.folder = folder                                     # the only one whose files the calls may use; None: any
        self.all_tools = all_tools                               # list them all; otherwise two tools call those that are not listed
        self.project: str | None = None
        self.session = ops.Session()
        self.author = author or os.environ.get("CLEFCORE_AUTHOR", "agent:mcp")

    def _need(self) -> str:
        if not self.project:
            raise ops.ClefcoreError(2, "no project in this session; call `new`, `open` or `import` first")
        return self.project

    def call(self, name: str, a: dict) -> dict:
        op = BY_TOOL.get(name)
        if op is None:
            raise ops.ClefcoreError(2, f"unknown tool {name}")
        values = {p.arg: a[p.arg] for p in op.params if p.arg in a}
        if self.folder is not None:
            values.update(ops.places(self.folder, {p.arg: values[p.arg] for p in op.params if p.file and values.get(p.arg)}))
        if op.name == "guide":
            return guide(**values, all_tools=self.all_tools)
        path = self._need() if op.project else None
        # reading never changes a project, not even when it fails; `export` and the images write other files
        reads = op.effect == "reads" or op.name in ("export", "render", "proof")
        with ops.only_in(self.folder), self.session.call(path or str(values.get(op.opens) or ""), reads):
            result = call(op, path, values, self.author)
        if op.opens:
            self.project = values[op.opens]
        return result

    def answer(self, name: Any, args: dict) -> tuple[str, bool]:
        """The answer of a tool as text, and whether it is an error."""
        problems = []
        if isinstance(name, str) and name in THROUGH:
            problems, through = _type_errors(RUN["inputSchema"], args), name
            if not problems:
                name, args = args["tool"], args.get("arguments", {})
                if name not in BY_TOOL:
                    problems = [f"no tool is called {name}; call `guide` with a word for what you want as `topic`"]
                elif caller(BY_TOOL[name]) != through:       # a client may allow every call that only reads
                    what = "only reads" if through == "run_write" else "can write"
                    problems = [f"{name} {what}, so {through} does not call it; call it with `{caller(BY_TOOL[name])}`"]
        elif name == "run":                                  # its name until 0.4.0b1
            raise NotCalled("run is now two tools: run_read for those that only read, such as diff, and run_write for the others")
        elif not isinstance(name, str) or name not in BY_TOOL:
            raise NotCalled(f"unknown tool {name}")
        tool = next((t for t in TOOLS if t["name"] == name), None)
        problems = problems or _type_errors(tool["inputSchema"], args)
        if problems:
            data, is_error = ops.ClefcoreError(2, "; ".join(problems)).to_dict(), True
        else:
            try:
                data, is_error = shorten(self._named(lean(self.call(name, args), BY_TOOL[name])), BY_TOOL[name]), False
            except ops.ClefcoreError as exc:
                data, is_error = self._named(for_mcp_error(exc.to_dict(), BY_TOOL[name])), True
            except Exception as exc:  # a server must survive a failing call
                data, is_error = ops.ClefcoreError(3, f"internal error: {type(exc).__name__}: {exc}").to_dict(), True
        text = dump(data)
        for way in THROUGH.values() if self.all_tools else ():
            text = text.replace(way, "")
        return text, is_error

    def _named(self, value: Any) -> Any:
        """An answer with the files named as the calls name them, relative to the folder."""
        if self.folder is None:
            return value
        if isinstance(value, dict):
            return {k: self._named(v) for k, v in value.items()}
        return [self._named(v) for v in value] if isinstance(value, list) else self.folder.short(value) if isinstance(value, str) else value

    def handle(self, msg: dict) -> dict | None:
        method, mid = msg.get("method"), msg.get("id")
        if mid is None or "method" not in msg and ("result" in msg or "error" in msg):
            return None  # a notification, or a reply to a request this server never makes
        if not isinstance(method, str):
            return _error(mid, -32600, "invalid request: method must be a string")
        if method == "initialize":
            result: Any = {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
                           "serverInfo": {"name": "clefcore", "version": __version__},
                           "instructions": instructions(self.all_tools, self.folder)}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS if self.all_tools else SHOWN}
        elif method == "tools/call":
            params = msg.get("params")
            if not isinstance(params, dict):
                return _error(mid, -32602, "params must be an object with name and arguments")
            name, args = params.get("name"), params.get("arguments")
            args = {} if args is None else args
            if not isinstance(args, dict):
                return _error(mid, -32602, "arguments must be an object")
            try:
                text, is_error = self.answer(name, args)
            except NotCalled as exc:
                return _error(mid, -32602, str(exc))
            result = {"content": [{"type": "text", "text": text}], "isError": is_error}
        else:
            return _error(mid, -32601, f"unknown method {method}")
        return {"jsonrpc": "2.0", "id": mid, "result": result}


def _answer(server: Server, line: str | bytes) -> dict | None:
    """The reply to one line; whatever the line holds, the server goes on with the next."""
    try:
        msg = json.loads(line.decode("utf-8") if isinstance(line, bytes) else line)
        json.dumps(msg, ensure_ascii=False, allow_nan=False).encode("utf-8")      # half of a surrogate pair is not text, NaN is not JSON
    except (ValueError, RecursionError):
        return _error(None, -32700, "parse error: send one JSON object per line, in UTF-8")
    if not isinstance(msg, dict):
        return _error(None, -32600, "invalid request")
    try:
        return server.handle(msg)
    except Exception as exc:
        return _error(msg.get("id"), -32603, f"internal error: {exc}")


def _run(lines, send, all_tools: bool = False, folder: ops.Folder | None = None) -> None:
    server = Server(all_tools=all_tools, folder=folder)
    for line in lines:
        line = line.strip()
        reply = _answer(server, line) if line else None
        if reply is not None:
            send(dump(reply) + "\n")


def serve(stdin=None, stdout=None, all_tools: bool = False, folder: str = "") -> int:
    """Answer the messages of standard input until it ends. The protocol uses the streams' bytes, in
    UTF-8 whatever the locale, and keeps standard output for itself: anything a library prints
    goes to standard error."""
    only = ops.folder(folder) if folder else None
    if stdin is not None or stdout is not None:                  # streams of text, for embedding
        target = stdout or sys.stdout

        def send_text(text: str) -> None:
            target.write(text)
            target.flush()
        _run(stdin or sys.stdin, send_text, all_tools, only)
        return 0
    sys.stdout.flush()
    protocol = os.dup(1)
    os.dup2(2, 1)

    def send(text: str) -> None:
        data = memoryview(text.encode("utf-8"))
        while data:
            data = data[os.write(protocol, data):]
    try:
        _run(sys.stdin.buffer, send, all_tools, only)
    except (BrokenPipeError, KeyboardInterrupt):
        pass                                                     # the client has gone
    finally:
        sys.stdout.flush()
        os.dup2(protocol, 1)
        os.close(protocol)
    return 0
