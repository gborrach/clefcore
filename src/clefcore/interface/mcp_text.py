"""What the operations say, in the terms of an MCP client: tools and arguments instead of commands and
options, the guide as one text, and results of a size a client can read.
"""
from __future__ import annotations

import json
import re
import shlex

from .. import __version__
from . import ops
from . import topics as _topics             # the name `topics` reads better in the code below
from .operations import BY_NAME, LISTED, OPERATIONS, Operation

THROUGH = {name: f" (through `{name}`)" for name in ("run_read", "run_write")}      # after the name of a tool that is not in the tool list
LIMIT = 50_000              # characters of a result, about as much as clients accept in one reply
NOTE = """Examples in this guide show the command line. Over MCP, `clefcore NAME FILE ...` is the tool NAME (`_`
for `-`) without FILE, because the session's project is used. An option such as `--fill` is the
argument `fill`: true. `--from` is `start`, `--at` is `version`, `--in` is `range` and an output file is
`output`. Edit commands are the items of `commands` in `edit` and keep their own options. `guide` with
`topic` gives the arguments of one tool."""


def caller(op: Operation) -> str:
    """The tool that calls an operation which is not in the tool list."""
    return "run_read" if op.effect == "reads" else "run_write"


def for_mcp(text: str, op: Operation | None = None) -> str:
    """A message or description with its commands and options named as tools and arguments."""
    def command(m: re.Match) -> str:
        words = m[1].split()
        if words[0] == "guide" and len(words) > 1:
            return "`guide` with `list`: true" if words[1] == "--list" else f"`guide` with `topic`: {words[1]}"
        found = BY_NAME.get(words[0])
        if not found or not found.tool_name:
            return m[0]
        return f"the `{found.tool_name}` tool" + ("" if found.tool_name in LISTED else THROUGH[caller(found)])
    text = re.sub(r"`clefcore ([^`]+)`", command, text)
    for p in op.params if op else ():
        flag = p.cli if p.cli.startswith("--") else "" if p.positional else "--" + p.arg.replace("_", "-")
        if flag:
            text = re.sub(rf"{flag}(?![\w-])( \S+\.\w+)?",
                          lambda m, name=p.arg: f"`{name}`" + (f":{m[1]}" if m[1] else ""), text)
    return text


def for_mcp_error(data: dict, op: Operation) -> dict:
    out = dict(data)
    for key in ("error", "suggestion"):
        if isinstance(out.get(key), str):
            out[key] = for_mcp(out[key], op)
    if isinstance(out.get("errors"), list):
        out["errors"] = [for_mcp(x, op) if isinstance(x, str) else x for x in out["errors"]]
    if "failed" in out:
        out["failed"] = [{k: for_mcp(v, op) if k in ("error", "suggestion") else v for k, v in x.items()} for x in out["failed"]]
    if "query" in out:
        word = out["query"].split()[-1]
        out["query"] = {"tool": "guide", "arguments": {"list": True} if word == "--list" else {"topic": word}}
    return out


def dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _size(value) -> int:
    return len(dump(value))


def _full(value) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def _cell(value) -> str:
    """A value of a table: a word as it is, a list of words with commas, anything else as JSON."""
    if isinstance(value, list) and value and all(isinstance(x, (str, int)) and re.fullmatch(r"[^\s,\"\[\]{}=]+", str(x)) for x in value):
        return ",".join(map(str, value))
    if isinstance(value, str) and re.fullmatch(r"[^\s\"\[{=][^\s\"=]*", value) and value != "-":
        return value
    return dump(value)


def _table(rows: list[dict]) -> str:
    """Objects as lines: first the names of the columns, then their values. What few of the rows have is written name=value."""
    count: dict[str, int] = {}
    for row in rows:
        for key in row:
            count[key] = count.get(key, 0) + 1
    columns = [key for key, n in count.items() if 2 * n > len(rows)]
    lines = [" ".join(columns)]
    for row in rows:
        lines.append(" ".join([_cell(row[k]) if k in row else "-" for k in columns] + [f"{k}={_cell(v)}" for k, v in row.items() if k not in columns]))
    return "\n".join(lines)


def lean(data: dict, op: Operation) -> dict:
    """A result without the name of the schema and what is empty; the lists of `view` and `find` as tables."""
    tables = op.name in ("view", "find")

    def walk(value):
        if isinstance(value, dict):
            return {k: new for k, v in value.items() if _full(new := walk(v))}
        if isinstance(value, list):
            items = [walk(x) for x in value]
            if tables and len(items) > 2 and all(isinstance(x, dict) and x and not any(isinstance(v, str) and "\n" in v for v in x.values()) for x in items):
                return _table(items)
            return items
        return value
    return walk({k: v for k, v in data.items() if k != "schema"})


def _longest(value) -> tuple:
    """The path of the text or list to cut: the longest one, looking inside an object, and inside a
    list when one of its items holds most of it (the notes of the only part, not the parts)."""
    if isinstance(value, dict):
        keys = [k for k, v in value.items() if isinstance(v, (str, list, dict)) and k != "truncated"]
        key = max(keys, key=lambda k: _size(value[k]), default=None)
        return () if key is None else (key, *_longest(value[key]))
    if isinstance(value, list) and value:
        k = max(range(len(value)), key=lambda k: _size(value[k]))
        inner = _longest(value[k]) if isinstance(value[k], dict) and 2 * _size(value[k]) > _size(value) else ()
        return (k, *inner) if inner else ()
    return ()


def _replaced(value, path: tuple, new):
    """A copy of nested objects and lists with the value at a path changed."""
    if not path:
        return new
    out = value.copy()
    out[path[0]] = _replaced(value[path[0]], path[1:], new)
    return out


def shorten(data: dict, op: Operation) -> dict:
    """A result over LIMIT with its longest text or list cut after a whole line or item, saying so."""
    out, cut = data, []
    while (total := _size(out)) > LIMIT:
        path = _longest(out)
        value = out
        for step in path:
            value = value[step]
        field, size = ".".join(map(str, path)), _size(value)
        if not isinstance(value, (str, list)) or size < 1000 or field in {c["field"] for c in cut}:
            break
        items = value.splitlines() if isinstance(value, str) else value
        room, kept = max(LIMIT - 600 - (total - size), LIMIT // 8), 0
        for item in items:
            room -= _size(item) + 2
            if room < 0:
                break
            kept += 1
        names = {p.arg for p in op.params}
        narrow = next((n for n in ("bars", "range", "limit", "parts", "part") if n in names), "")
        cut.append({"field": field, "kept": kept, "of": len(items), "unit": "lines" if isinstance(value, str) else "items"})
        hint = f"ask for less with `{narrow}`" if narrow else "`export` writes the whole score to a file"
        out = _replaced(out, path, "\n".join(items[:kept]) if isinstance(value, str) else items[:kept])
        head = {k: out[k] for k in ("schema", "ok") if k in out}
        out = {**head, "truncated": {"fields": cut, "hint": f"the result was too long; {hint}"},
               **{k: v for k, v in out.items() if k not in head and k != "truncated"}}
    return out


# ---- the guide -------------------------------------------------------------------------------

def guide(topic: str = "", list: bool = False, all_tools: bool = False) -> dict:
    """The guide as text alone: the whole of it, the list of topics, or one of them."""
    if list:
        text = _listing(all_tools)
    elif topic:
        found = _topics.explain(topic)
        text = "\n\n".join(_entry(e, all_tools) for e in found["entries"]) or for_mcp(found["text"])
    else:
        head, _, rest = ops.guide()["text"].partition("\n\n")
        text = f"{head}\n\n{NOTE}\n\n{rest}"
    return {"schema": ops.SCHEMA, "ok": True, "clefcore": __version__, "text": text}


def _listing(all_tools: bool = False) -> str:
    def rows(items):
        return [f"- {name}: {summary}" for name, summary in items]
    lines = ["`guide` with `topic` explains one of these.", "", "Chapters"]
    lines += rows((n, s) for n, (_, s) in _topics.CHAPTERS.items())
    tools = [op for op in OPERATIONS if op.tool_name]
    lines += ["", "Tools"] + rows((op.tool_name, for_mcp(op.summary, op)) for op in tools if all_tools or op.tool_name in LISTED)
    if not all_tools:
        for name, what in (("run_read", "only read"), ("run_write", "can write")):
            lines += ["", f"More tools that {what}, called with `{name}`"] + rows((op.tool_name, for_mcp(op.summary, op)) for op in tools
                                                                                  if op.tool_name not in LISTED and caller(op) == name)
    lines += ["", "Edit commands (items of `commands` in `edit`)"]
    return "\n".join(lines + rows((c.name, c.summary) for c in _topics.ENTRIES.values()))


def _entry(e: dict, all_tools: bool = False) -> str:
    if e["kind"] == "chapter":
        return f"{NOTE}\n\n{e['text']}" if "clefcore " in e["text"] else e["text"]
    if e["kind"] == "edit command":
        text = _topics._command_text(e)
        for x in e["examples"]:
            text = text.replace(f"clefcore edit FILE {_topics._quoted(x)}", x)
        return for_mcp(text.replace("examples:", "examples (items of `commands` in `edit`):", 1))
    op = BY_NAME[e["name"]]
    if not op.tool_name:
        return f"{op.name}: {op.summary}\nThere is no tool for it: run `{e['usage']}` on the command line."
    from .mcp import TOOLS
    schema = next(t for t in TOOLS if t["name"] == op.tool_name)
    listed = all_tools or op.tool_name in LISTED
    lines = [f"{op.tool_name} (tool{'' if listed else f', called with `{caller(op)}`'}): {schema['description']}"]
    fields = schema["inputSchema"]
    if fields["properties"]:
        lines.append("arguments:")
    for p in op.params:                                      # in full: the tool list has only the start of each help
        kind = fields["properties"][p.arg]["type"]
        kind = " or ".join(kind) if isinstance(kind, list) else kind
        lines.append(f"  {p.arg} ({kind}{', required' if p.required else ''}): {for_mcp(p.describe(p.mcp_help or p.help), op)}")
    lines.append(_topics.answer_line(e["answer"]))
    calls = [x for x in (_as_call(op, line) for line in op.examples) if x is not None]
    if calls:
        lines += ["examples:"] + [f"  {op.tool_name} {json.dumps(x, ensure_ascii=False)}" if listed else f"  {caller(op)} {json.dumps({'tool': op.tool_name, 'arguments': x}, ensure_ascii=False)}"
                                    for x in calls]
    return "\n".join(lines)


def _as_call(op: Operation, line: str) -> dict | None:
    """The arguments of a tool call that does what a command line does (None: it needs the command line)."""
    from .cli import build_parser
    if not op.cli:
        return None
    args = build_parser().parse_args(shlex.split(line)[1:])
    if getattr(args, "command_file", ""):
        return None
    out = {}
    for p in op.params:
        value = getattr(args, p.arg)
        if p.kind == "text":
            value = " ".join(value) if len(value) == 1 else "\n".join(value)
        elif p.kind == "ranges":
            value = ",".join(value)
        if value != p.default and value not in (None, "", []):
            out[p.arg] = value
    return out
